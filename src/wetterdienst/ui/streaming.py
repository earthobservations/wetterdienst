# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Send a large answer as it is built instead of holding it: NDJSON and CSV, station by station (GH-3065).

`stations` and `values` stream `format=ndjson` and `format=csv`; the JSON formats are one body, as before.

**NDJSON** (`application/x-ndjson`) is one JSON object a line, UTF-8:

1. `{"metadata": {...}}`, the `metadata` block (and, for `values` with `with_metadata`, `"settings"` beside it).
   What is not known before the first reading is the first line's best knowledge: `counts.stations` is the
   stations selected (at most `rank` of them), `counts.rows` is 0, and `warnings` are those so far.
2. One line for each row, an item of the `values` (or `stations`) of the JSON answer. With `with_progress`, `values`
   also writes `{"progress": {"stations_done": 3, "stations_total": 12}}` before the first station is read and after
   each one, with rows or without (`model.values.StationsWalked`, GH-5219).
3. `{"end": {"counts": {...}, "warnings": [...]}}`, the counts of what was sent and every warning.
   A stream that ends without it was cut short. If a failure comes after the response began, whose status can no
   longer change, the last line is `{"error": <problem>}` instead.

`metadata`, `progress`, `end` and `error` are the keys of the lines that are no rows; no row has one.

**CSV** is the CSV of the JSON-less answer, a header row and the rows, sent in chunks. The metadata is in the
headers (`X-Wetterdienst-*`, `Link`), which are sent before any row: `X-Wetterdienst-Rows` is left out, and the
warnings are those known before the first reading. A failure after the response began cuts the connection, as CSV
has no place to say it; the server logs it.
A wide CSV has the columns of the request, in its order, as its header is written with the first station (GH-4432).

A station is one frame, which is written `ROWS_BATCH` rows at a time: a line costs about 1 KB as a dict, and held only
for the batch in hand it costs a stream no more for a long station than for a short one (GH-4940). The lines are
written by `json`, not by polars' `write_ndjson`, which writes some numbers in other text (`0.00005` for `5e-05`).

The first station is read before the response begins, so that a request that fails on it has the status of the
failure and not a 200. With progress lines the response begins before it, and a failure on it is the `error` line.
The timeout of the server holds between two chunks (`ui.middleware`): with progress lines a chunk reads no more than
one station.

The work of a stream ends when its answer does (GH-4429): a chunk that ran into the timeout, a client that has
gone, and a response that ends for any other reason set the `Cancellation` of the request (`util.cancellation`), and
the walk that produces the chunks stops at the next station or file instead of reading on for a client that is no
longer there. A server without a timeout (`WD_RESTAPI_TIMEOUT=0`) still holds no stream to one; its streams end when
they are read to the end, their client leaves or it stops reading (below). The thread that was producing a chunk when
the response ended goes on to the end of the station in hand: the response remembers it (`RUNNING_WORK`), and the
request's place of the cap and its rows of the budget are given back when it has ended (`ui.middleware`, GH-4962).

**A client that stops reading** would keep the request's place and rows for as long as it stays connected (GH-4947).
The body is handed to the server in pieces of `PIECE_BYTES`, and where the server takes none for
`WD_RESTAPI_STALL_TIMEOUT` seconds, the connection is cut: the client has not had the end of the body, so the
transfer is visibly broken, and an NDJSON answer has no `end` line. The clock starts with each piece, so a client
that reads slowly is not cut as long as it takes what the server holds for it (the buffers of the socket, a few
megabytes at most) once in that time. The server therefore holds no more of a chunk than that ahead of the client, and
the next one is made when the last is nearly taken.
"""

from __future__ import annotations

import asyncio
import traceback
from typing import TYPE_CHECKING, Any, cast

import polars as pl
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from wetterdienst.model.values import StationsWalked
from wetterdienst.ui.problems import current_request_id
from wetterdienst.ui.render import ndjson_line
from wetterdienst.util.cancellation import WorkAbandoned, current
from wetterdienst.util.logging import get_one_line_logger

if TYPE_CHECKING:
    import contextvars
    from collections.abc import AsyncIterator, Callable, Iterator, Mapping

    from starlette.types import Message, Receive, Scope, Send

    from wetterdienst.util.cancellation import Cancellation

log = get_one_line_logger(__name__)

#: the formats of `stations` and `values` that are streamed
STREAM_FORMATS = frozenset({"ndjson", "csv"})
NDJSON_MEDIA_TYPE = "application/x-ndjson"
#: how many rows of a frame, a station's values or a listing of stations, are written at once
ROWS_BATCH = 2_000
#: the pieces the body of a stream, and a large body of one answer (`ui.middleware`), is handed to the server in,
#: each held to the stall timeout: the chunk of one station, or one body, can be many megabytes, which the server
#: would take whole and a slow client could not be told from a stalled one by
PIECE_BYTES = 64 * 1024
#: the keys of `scope["state"]` through which a stream and the middleware speak: the threads that still produce a chunk
#: when the response ends, and how the middleware's server drops the connection
RUNNING_WORK = "wetterdienst_running_work"
ABORT_CONNECTION = "wetterdienst_abort_connection"

_DONE = object()


def ndjson_stream(
    head: Mapping[str, Any],
    frames: Iterator[pl.DataFrame | StationsWalked],
    to_rows: Callable[[pl.DataFrame], list[dict[str, Any]]],
    finish: Callable[[int, int], Mapping[str, Any]],
    fail: Callable[[Exception], Mapping[str, Any]],
) -> Iterator[bytes]:
    """Write the lines of an NDJSON answer: the head, a line for each row of every frame, then `end` or `error`.

    `finish` is given the stations and rows sent so far and answers the `end` line's content; `fail` the problem
    of an exception, which becomes the last line.
    """
    yield ndjson_line(head)
    rows, stations = 0, set()
    try:
        for frame in frames:
            if isinstance(frame, StationsWalked):
                yield ndjson_line({"progress": {"stations_done": frame.done, "stations_total": frame.total}})
                continue
            if "station_id" in frame.columns:
                stations.update(frame.get_column("station_id").unique().to_list())
            for part in frames_in_batches(frame):
                batch = to_rows(part)
                rows += len(batch)
                lines = b"".join(ndjson_line(row) for row in batch)
                # not held while the next station is read, nor while the client takes the lines
                del batch
                yield lines
        end = finish(len(stations), rows)
    except Exception as e:  # noqa: BLE001
        yield ndjson_line({"error": fail(e)})
        return
    yield ndjson_line({"end": end})


def csv_stream(
    frames: Iterator[pl.DataFrame],
    to_csv: Callable[..., str],
    empty: Callable[[], pl.DataFrame],
    fail: Callable[[Exception], object],
    schema: pl.Schema | None = None,
) -> Iterator[bytes]:
    """Write the chunks of a CSV answer: the header with the first frame, then the rows of each.

    A frame is written `ROWS_BATCH` rows at a time, so that the text of a long station is not held as a whole.

    The header is written before the other frames are read, so every frame is written with the columns of the
    header, in its order. They are `schema`'s where it is given, the columns of the first frame where not. A frame
    that lacks one has it empty: the wide frame of a station has the columns of the parameters it delivers only, so
    the stream of a wide answer is given the columns of the request (`TimeseriesValues._wide_schema`), and the CSV of
    a station that has no maximum still has the column of the maximum that a later station fills (GH-4432).

    A column that the header lacks cannot be added. It is not dropped without a word: it is logged, once for each
    column, at the point the stream has reached. It is no failure to cut the connection for, which would throw away
    what was sent already, and CSV has no place to say it. `empty` gives the frame whose header is written when there
    are no rows. `fail` is told of an exception, which is raised again so that the connection is cut: the status can
    no longer change and CSV has no place to say it.
    """
    columns = schema
    sent = False
    told: set[str] = set()
    try:
        for frame in frames:
            if columns is None:
                columns = frame.schema
            frame = _with_columns(frame, columns, told)  # noqa: PLW2901
            # a frame without rows is written too: the header, where it is the first
            for part in frames_in_batches(frame) if frame.height else (frame,):
                yield to_csv(part, header=not sent).encode()
                sent = True
        if not sent:
            yield to_csv(empty(), header=True).encode()
    except Exception as e:
        fail(e)
        raise


def _with_columns(frame: pl.DataFrame, columns: pl.Schema, told: set[str]) -> pl.DataFrame:
    """Give the frame the columns of the header, in its order: one it lacks is null, one the header lacks is logged."""
    for column in frame.columns:
        if column not in columns and column not in told:
            told.add(column)
            log.warning(
                f"The CSV has no column {column!r}, its header was written without it: the values of it are left out."
            )
    if frame.columns == list(columns):
        return frame
    return frame.select(
        [pl.col(c) if c in frame.columns else pl.lit(None, dtype).alias(c) for c, dtype in columns.items()]
    )


def frames_in_batches(frame: pl.DataFrame, size: int | None = None) -> Iterator[pl.DataFrame]:
    """Cut a frame into frames of `size` rows, for what is held already and only has to be written in pieces."""
    size = size or ROWS_BATCH
    for offset in range(0, frame.height, size):
        yield frame.slice(offset, size)


async def _drive(
    chunks: Iterator[bytes],
    context: contextvars.Context,
    seconds: float | None,
    on_timeout: Callable[[], bytes | None],
    cancellation: Cancellation | None = None,
    *,
    running: set[asyncio.Future] | None = None,
) -> AsyncIterator[bytes]:
    """Hand the chunks to the server, each produced in a thread of the pool in the context of the request.

    The timeout holds for every chunk. When one takes longer, `on_timeout` gives the bytes that end the answer, or
    None where there is nothing to say; the thread that was producing the chunk is left to finish, and is told to
    end its work when the response ends (`_EndsItsWork`, GH-4429). Its future is in `running` until it has, also
    where the response is cancelled (a client that left): a thread cannot be cancelled. No chunk is asked for once the
    work of the request is told to stop, which the client's leaving does (GH-4936): the middleware drops what is sent
    to a client that has gone, so a server that tells it by an error on the next write (ASGI 2.4) no longer ends the
    stream by that.
    """
    while True:
        if cancellation is not None and cancellation.is_set():
            return
        # a task that nothing cancels: it is done when its thread is
        step = asyncio.ensure_future(run_in_threadpool(_next_chunk, cancellation, context, chunks))
        if running is not None:
            running.add(step)
            # gone as soon as its thread is: a response that ended before it keeps no result of it, the chunk
            step.add_done_callback(running.discard)
        step.add_done_callback(_retrieve)
        try:
            done, pending = await asyncio.wait({step}, timeout=seconds or None)
        except asyncio.CancelledError as gone:
            step.add_done_callback(_forget_failure)
            # its traceback holds this frame, and through it the chunks and what they have read, in a cycle
            drop_tracebacks(gone)
            del chunks, step, running
            raise
        if not done:
            step.add_done_callback(_forget_failure)
            tail = on_timeout()
            if tail is not None:
                yield tail
                return
            # as above: the traceback of the error holds this frame, and a cycle would keep what the walk has read
            del chunks, step, running, pending
            raise _ChunkTimeoutError
        chunk: bytes | object = step.result()
        if chunk is _DONE:
            return
        yield cast("bytes", chunk)


def _next_chunk(
    cancellation: Cancellation | None,
    context: contextvars.Context,
    chunks: Iterator[bytes],
) -> object:
    """Produce the next chunk, in a thread of the pool: none where the work was told to stop while it waited for one.

    A step that waits for a thread is not cancelled with its response: cancelled as it is handed to a worker, anyio
    loses the worker, so it is left to be taken up and to make nothing.
    """
    if cancellation is not None and cancellation.is_set():
        return _DONE
    try:
        return context.run(next, chunks, _DONE)
    except WorkAbandoned:
        if cancellation is None or not cancellation.is_set():
            # nobody ended this work: it is a defect, not the end of an answer that is gone
            raise
        # the end of the work is the end of the chunks: an exception that crossed to the loop would take the frames
        # of the walk with it, and what they had read, into a cycle that only a full collection frees
        return _DONE


def _retrieve(step: asyncio.Future) -> None:
    """Take the exception of a chunk that may be left behind: the stream has logged it, and the loop must not again."""
    if not step.cancelled():
        step.exception()


def _forget_failure(step: asyncio.Future) -> None:
    """Take the traceback from the exception of a chunk that nobody waits for any more, which `fail` has logged.

    It holds the frames of the walk that raised it, in a cycle with the step that keeps the exception (GH-5068).
    """
    if not step.cancelled() and (error := step.exception()) is not None:
        drop_tracebacks(error)


def stream_response(
    chunks: Iterator[bytes],
    media_type: str,
    headers: Mapping[str, str],
    *,
    context: contextvars.Context,
    timeout: float | None,
    on_timeout: Callable[[], bytes | None],
    stall_timeout: float | None = None,
) -> StreamingResponse:
    """Answer with chunks as they are made. `context` is the request's, copied where its handler ran."""
    cancellation = context.run(current)
    running: set[asyncio.Future] = set()
    return _EndsItsWork(
        _drive(chunks, context, timeout, on_timeout, cancellation, running=running),
        cancellation=cancellation,
        running=running,
        stall_timeout=stall_timeout,
        media_type=media_type,
        headers=dict(headers),
    )


class _EndsItsWork(StreamingResponse):
    """A streamed response that ends the work of its request when its client leaves or it ends (GH-4429).

    A server that speaks ASGI before 2.4 (uvicorn does) reports the client's leaving through `receive`, which cancels
    the response: the work is told to stop where the client's leaving is heard. A server that speaks 2.4 learns of it
    by an error on the next write, and no thread is working then (the next chunk is not asked for until this one is
    written). Whatever ends the response sets it again, for a response that ended for another reason; after one that
    ended because the chunks did, there is no work left to end and it changes nothing.

    With a `stall_timeout`, a client that takes nothing of the body for that long is cut off (GH-4947).
    """

    def __init__(
        self,
        *args: Any,  # noqa: ANN401
        cancellation: Cancellation | None,
        running: set[asyncio.Future],
        stall_timeout: float | None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        """Make the response, remembering the cancellation to set and the threads that are producing."""
        super().__init__(*args, **kwargs)
        self._cancellation = cancellation
        self._running = running
        self._stall_timeout = stall_timeout

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Send the response; when the client leaves or it is over, end the work that made it."""
        cancellation = self._cancellation

        async def hear() -> Message:
            message = await receive()
            if cancellation is not None and message["type"] == "http.disconnect":
                cancellation.set("client-left")
            return message

        try:
            seconds = self._stall_timeout
            await super().__call__(scope, hear, held_to(send, seconds) if seconds else send)
        except Stalled as stalled:
            # its tracebacks hold the frames of the response, and through them the chunk in hand and what the walk
            # has read: a cycle that only a full collection frees, though the rows are given back now
            drop_tracebacks(stalled)
            cut_stalled(scope, self._cancellation, self._stall_timeout, "stream")
        except (_ChunkTimeoutError, ClientDisconnect) as gone:
            # its traceback holds the frames of the response, and through them the last chunk that was sent: the same
            # cycle (GH-5068). A server of ASGI 2.4 or later has the timeout, an `OSError`, raised from it as a
            # `ClientDisconnect`. Raised again, so that the server cuts the connection
            drop_tracebacks(gone)
            raise
        except Exception as failed:
            # a failure of the walk in a `csv`, raised to the server, which logs it with its traceback: the lines stay,
            # the locals of the frames that have ended are let go, the walk and what it read among them (GH-5134)
            clear_frames(failed)
            raise
        finally:
            if cancellation is not None:
                cancellation.set("response-ended")
            if working := {step for step in self._running if not step.done()}:
                scope.setdefault("state", {})[RUNNING_WORK] = working
                # the traceback of a stream that raised holds this frame, and the set with the steps in it
                del working


def cut_stalled(scope: Scope, cancellation: Cancellation | None, seconds: float | None, what: str) -> None:
    """Drop the connection of a client that takes nothing, so that the server does not wait to send what it has."""
    if cancellation is not None:
        cancellation.set("client-stalled")
    abort = scope.get("state", {}).get(ABORT_CONNECTION)
    outcome = "the connection is cut" if abort else "the response is given up unfinished"
    log.warning(
        f"Request {current_request_id()}: the client took nothing of the {what} for {seconds:g} seconds, {outcome}."
    )
    if abort is None:
        # a server, or a layer around the app, that gives no handle on the connection: the response ends
        # unfinished and the request gives its place and rows back, but the server may keep the socket and what
        # it has buffered until the client goes. Nothing is raised to it: a new traceback would hold the chunks
        return
    # over plain HTTP the server notes the connection as lost before the task of the request is done
    # (`ui.middleware`) and says nothing. Behind its own TLS, or with a request pipelined on the connection, it
    # may still log that the response was not completed or, for a response not yet started, a failed attempt at a 500
    abort()


def _raised_with(error: BaseException) -> Iterator[BaseException]:
    """Give an exception, every one it was raised from or during, and those of a group, each once.

    The links of one are read before it is given, so that the caller may take them from it.
    """
    pending: list[BaseException | None] = [error]
    seen: set[int] = set()
    while pending:
        current_ = pending.pop()
        if current_ is None or id(current_) in seen:
            continue
        seen.add(id(current_))
        pending += [current_.__context__, current_.__cause__, *getattr(current_, "exceptions", ())]
        yield current_


def drop_tracebacks(error: BaseException) -> None:
    """Take the traceback from an exception and from every one it was raised from or during."""
    for current_ in _raised_with(error):
        current_.__traceback__ = current_.__context__ = current_.__cause__ = None


def clear_frames(error: BaseException) -> None:
    """Let go of the locals of the frames in the tracebacks of an exception, keeping the tracebacks to be logged.

    A frame that is still running is left as it is.
    """
    for current_ in _raised_with(error):
        traceback.clear_frames(current_.__traceback__)


class _ChunkTimeoutError(TimeoutError):
    """A chunk of a stream ran into the timeout and there is nothing to end the answer with (CSV)."""


class Stalled(Exception):  # noqa: N818
    """The client took nothing of an answer for its stall timeout."""


def held_to(send: Send, seconds: float | None) -> Send:
    """Wrap `send` so that the body goes in pieces, each of which the client has `seconds` (None: ever) to take.

    A `send` of the server returns at once while its buffer has room and waits for the client where it has none, so
    the wait of a piece is the time the client took nothing: each piece that is taken starts the clock again.
    """

    async def held(message: Message) -> None:
        if message["type"] != "http.response.body":
            await within(send, message, seconds)
            return
        body = message.get("body", b"")
        more_body = message.get("more_body", False)
        for start in range(0, len(body) or 1, PIECE_BYTES):
            piece = body[start : start + PIECE_BYTES]
            last = start + PIECE_BYTES >= len(body)
            await within(send, {**message, "body": piece, "more_body": more_body or not last}, seconds)

    return held


async def within(send: Send, message: Message, seconds: float | None) -> None:
    """Send one message, and raise `Stalled` where the client has not made room for it in `seconds` (None: ever)."""
    if seconds is None:
        # no time of ours: a `TimeoutError` of the server's `send` is its own, and is left to be one
        await send(message)
        return
    try:
        async with asyncio.timeout(seconds):
            await send(message)
    except TimeoutError:
        raise Stalled from None
