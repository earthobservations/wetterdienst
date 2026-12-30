# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A stream gives its place and rows back where its client takes nothing (GH-4947) and when its thread ended (GH-4962).

A large body of one answer is held to the same: its place and rows are the request's until the client has taken it
(GH-5018).

Offline: a real `uvicorn` on the loopback interface, whose client is a socket that reads or does not, the slow provider
of `test_work_stops_at_timeout`, and `send` driven by hand where the wait of a single piece has to be told exactly.
"""

from __future__ import annotations

import asyncio
import contextvars
import gc
import logging
import threading
import time
import weakref
from typing import TYPE_CHECKING, Any

import pytest
from anyio import to_thread

from tests.ui.test_client_that_left import _Connection, _status_of, _target, _wait, live_port  # noqa: F401
from tests.ui.test_operations import _HANG
from tests.ui.test_row_budget import _middleware, _until_async
from tests.ui.test_work_stops_at_timeout import STATIONS, SlowProvider, slow, time_out_at  # noqa: F401
from wetterdienst.settings import Settings
from wetterdienst.ui import restapi, streaming
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.ui.middleware import _PACED_BODY_BYTES, RequestContextMiddleware
from wetterdienst.ui.row_budget import UNCOUNTED_ROWS, RowTicket
from wetterdienst.ui.streaming import PIECE_BYTES, stream_response
from wetterdienst.util.cancellation import Cancellation, cancellable, current

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from starlette.types import Message

    from wetterdienst.ui.limits import Limits

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: more than the buffers of a connection on the loopback take, on either system
_CHUNKS = 48
_CHUNK = b"x" * (1024 * 1024 - 1) + b"\n"
_END = b'{"end": {}}\n'
#: what the chunked transfer of a response that was sent whole ends with
_LAST_CHUNK = b"0\r\n\r\n"


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    for name in list(__import__("os").environ):
        if name.startswith("WD_"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def large_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the NDJSON of `values` far larger than a connection holds, whatever the stations give."""

    def lines(*_args: object, **_kwargs: object) -> Iterator[bytes]:
        for _ in range(_CHUNKS):
            yield _CHUNK
        yield _END

    monkeypatch.setattr(restapi, "ndjson_stream", lines)


def _stream_target() -> str:
    return _target(STATIONS[:2], format="ndjson", timestamp="2000-01-01/2000-12-31")


def _open_stream(port: int) -> _Connection:
    """Ask for the stream and read the head of the answer only."""
    connection = _Connection(port)
    connection.get(_stream_target())
    while b"\r\n\r\n" not in connection.buffer:
        connection._more()  # noqa: SLF001
    assert connection.buffer.startswith(b"HTTP/1.1 200")
    return connection


def _read_to_the_end(connection: _Connection) -> tuple[int, bytes]:
    """Read what is left until the last chunk or the end of the connection: the bytes, and the last of them."""
    received, tail = len(connection.buffer), connection.buffer[-200:]
    while not tail.endswith(_LAST_CHUNK):
        try:
            chunk = connection.socket.recv(1024 * 1024)
        except ConnectionResetError:
            break
        if not chunk:
            break
        received += len(chunk)
        tail = (tail + chunk)[-200:]
    return received, tail


def test_a_client_that_stops_reading_is_cut_off_and_gives_its_place_and_rows_back(
    slow: SlowProvider,  # noqa: F811
    large_stream: None,  # noqa: ARG001
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The reproduction of the issue: one place, one stalled client, and the next request is served once it is cut."""
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "1")
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "1")
    caplog.set_level(logging.INFO)

    with _open_stream(live_port) as stalled:
        assert _middleware().budget.held > 0
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        assert _middleware().budget.held == 0
        assert _status_of(live_port, "/api/version") == 200
        # what the client had not taken is gone with the connection: it cannot read the answer as a whole one
        received, tail = _read_to_the_end(stalled)

    walk = slow.cancellations[STATIONS[0]]
    assert walk is not None
    assert walk.reason == "client-stalled"
    assert received < _CHUNKS * len(_CHUNK)
    assert not tail.endswith(_LAST_CHUNK)
    assert _END not in tail
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    # once, by the stream: the middleware holds its messages to the same time, which began later
    assert [message for message in warnings if "took nothing" in message] == [
        message for message in warnings if "took nothing of the stream for 1 seconds" in message
    ]
    assert len([message for message in warnings if "took nothing" in message]) == 1
    # the cut is no failure of the server, neither its own nor one that uvicorn finds
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


@pytest.mark.usefixtures("slow", "large_stream")
def test_what_the_files_of_a_stalled_stream_hold_is_given_back_with_it(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ten days are asked for, but the station's files are read whole: they are what is reserved (GH-4946)."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000000")
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "1")
    reserved: list[int] = []
    reserve = RowTicket.reserve

    def record(ticket: RowTicket, rows: int, limits: Limits, *, read: int = 0) -> None:
        reserve(ticket, rows, limits, read=read)
        reserved.append(ticket.held)

    monkeypatch.setattr(RowTicket, "reserve", record)

    with _Connection(live_port) as stalled:
        stalled.get(_target(STATIONS[:2], format="ndjson"))
        stalled._more()  # noqa: SLF001
        _wait(lambda: _middleware().in_flight == 0, "the place given back")

    # more than the rows a request may have and not be counted: ten days of one parameter are far fewer
    assert reserved[0] > UNCOUNTED_ROWS
    assert _middleware().budget.held == 0


@pytest.mark.usefixtures("slow", "large_stream")
def test_a_client_that_reads_slowly_gets_the_whole_answer(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every piece that is taken starts the clock again: the answer takes far longer than the stall timeout."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "3")
    started = time.monotonic()
    with _open_stream(live_port) as reading:
        received, tail = len(reading.buffer), reading.buffer[-200:]
        since_pause = 0
        while not tail.endswith(_LAST_CHUNK):
            chunk = reading.socket.recv(1024 * 1024)
            assert chunk, f"cut after {received} bytes"
            received += len(chunk)
            since_pause += len(chunk)
            tail = (tail + chunk)[-200:]
            if since_pause >= 4 * len(_CHUNK):
                since_pause = 0
                # the client is busy with what it has: the behaviour under test, not a way to wait for the server
                time.sleep(0.4)
    took = time.monotonic() - started
    assert took > 3
    assert received > _CHUNKS * len(_CHUNK)
    assert _END in tail


@pytest.mark.usefixtures("slow", "large_stream")
def test_a_stalled_client_that_leaves_gives_its_place_back_at_once(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With a stall timeout longer than the test, only the client's leaving can end the stream."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "600")
    stalled = _open_stream(live_port)
    _wait(lambda: _middleware().in_flight == 1, "the request under way")
    stalled.close()
    _wait(lambda: _middleware().in_flight == 0, "the place given back")
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


@pytest.mark.usefixtures("slow", "large_stream")
def test_a_stream_that_is_read_ends_whole_and_the_connection_serves_the_next_request(
    live_port: int,  # noqa: F811
) -> None:
    """Nothing of the pieces shows: the bytes are those of the chunks, and the connection is kept."""
    with _open_stream(live_port) as connection:
        head, _, buffer = connection.buffer.partition(b"\r\n\r\n")
        assert b"transfer-encoding: chunked" in head.lower()
        data = bytearray(buffer)
        while not data.endswith(_LAST_CHUNK):
            data += connection.socket.recv(1024 * 1024)
        body = bytearray()
        offset = 0
        while (end := data.index(b"\r\n", offset)) and (size := int(data[offset:end], 16)):
            assert size <= PIECE_BYTES
            body += data[end + 2 : end + 2 + size]
            offset = end + 2 + size + 2
        assert bytes(body) == _CHUNK * _CHUNKS + _END
        connection.buffer = b""
        connection.get("/api/version")
        assert connection.response()[0] == 200


@pytest.mark.usefixtures("slow")
def test_a_stalled_stream_that_is_cut_frees_what_its_chunks_hold_without_a_collection(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rows are given back, so the memory of the station in hand must go with them, not at the next collection."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "1")

    class Station:
        pass

    held: list[weakref.ref] = []

    def lines(*_args: object, **_kwargs: object) -> Iterator[bytes]:
        station = Station()
        held.append(weakref.ref(station))
        for _ in range(_CHUNKS):
            yield _CHUNK
        del station

    monkeypatch.setattr(restapi, "ndjson_stream", lines)
    gc.disable()
    try:
        with _open_stream(live_port):
            _wait(lambda: _middleware().in_flight == 0, "the place given back")
            _wait(lambda: held[0]() is None, "what the chunks held freed")
    finally:
        gc.enable()


@pytest.mark.parametrize("given_up", [True, False], ids=["walk-stops", "walk-finishes-its-chunk"])
def test_a_client_that_leaves_mid_chunk_leaves_nothing_of_the_walk_to_be_collected(
    live_port: int,  # noqa: F811
    slow: SlowProvider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    *,
    given_up: bool,
) -> None:
    """Once the thread has ended, what it held is free without a garbage collection, however its chunk ended."""

    class Station:
        pass

    held: list[weakref.ref] = []
    reading, release = threading.Event(), threading.Event()

    def lines(*_args: object, **_kwargs: object) -> Iterator[bytes]:
        station = Station()
        held.append(weakref.ref(station))
        yield b"{}\n"
        reading.set()
        assert release.wait(_HANG)
        if given_up:
            current().check()
        yield b"{}\n"
        del station

    monkeypatch.setattr(restapi, "ndjson_stream", lines)
    gc.collect()
    gc.disable()
    try:
        leaving = _Connection(live_port)
        leaving.get(_stream_target())
        assert reading.wait(_HANG)
        leaving.close()
        cancellation = slow.cancellations[STATIONS[0]]
        assert cancellation is not None
        _wait(cancellation.is_set, "the work told to stop")
        release.set()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(lambda: held[0]() is None, "what the chunks held freed")
    finally:
        release.set()
        gc.enable()


def test_a_chunk_still_queued_for_a_thread_makes_nothing_once_its_client_has_left() -> None:
    """With the pool busy, the chunk is taken up after its response: it is waited for, not cancelled, and reads none."""
    pulled: list[bytes] = []

    def chunks() -> Iterator[bytes]:
        pulled.append(b"a")
        yield b"a"

    async def run() -> dict[str, Any]:
        limiter = to_thread.current_default_thread_limiter()
        limiter.total_tokens = 1
        release = threading.Event()
        busy = asyncio.ensure_future(to_thread.run_sync(release.wait, _HANG))
        await _until_async(lambda: limiter.borrowed_tokens == 1, "the one thread taken")
        with cancellable(Cancellation()):
            context = contextvars.copy_context()
        response = stream_response(chunks(), "text/csv", {}, context=context, timeout=None, on_timeout=lambda: None)

        async def receive() -> Message:
            # the client leaves once the chunk is waiting for the one thread
            await _until_async(lambda: limiter.statistics().tasks_waiting > 0, "the chunk queued")
            return {"type": "http.disconnect"}

        async def send(_message: Message) -> None:
            pass

        scope: dict[str, Any] = {"type": "http", "state": {}}
        await asyncio.wait_for(response(scope, receive, send), _HANG)
        working = scope["state"][streaming.RUNNING_WORK]
        assert not any(step.done() for step in working)
        release.set()
        await busy
        await asyncio.wait_for(asyncio.wait(working), _HANG)
        return len(working)

    assert asyncio.run(run()) == 1
    assert pulled == []


def test_a_thread_that_takes_up_a_chunk_after_the_work_was_told_to_stop_makes_none() -> None:
    """The thread looks at the cancellation before it asks the walk for anything."""
    cancellation = Cancellation()
    cancellation.set("response-ended")
    chunks = iter([b"a"])

    made = streaming._next_chunk(cancellation, contextvars.copy_context(), chunks)  # noqa: SLF001

    assert made is streaming._DONE  # noqa: SLF001
    assert next(chunks) == b"a"


def test_the_clock_starts_again_with_each_piece() -> None:
    """A client that takes each piece in less than the stall timeout is not cut, however long one chunk takes."""
    taken: list[Message] = []

    async def send(message: Message) -> None:
        await asyncio.sleep(0.2)
        taken.append(message)

    async def run() -> None:
        body = b"x" * (PIECE_BYTES * 6 + 1)
        await streaming.held_to(send, 1.0)({"type": "http.response.body", "body": body, "more_body": True})
        await streaming.held_to(send, 1.0)({"type": "http.response.body", "body": b"", "more_body": False})

    asyncio.run(run())

    # 7 pieces of 0.2 seconds are longer than the timeout together
    assert [len(m["body"]) for m in taken] == [PIECE_BYTES] * 6 + [1, 0]
    assert [m["more_body"] for m in taken] == [True] * 7 + [False]


def test_a_server_that_gives_no_hold_on_the_connection_gets_an_unfinished_response() -> None:
    """Without `abort` (another server than uvicorn), the response is left unfinished, and the place comes back."""
    sent: list[Message] = []

    def stream(_request: Any) -> Any:  # noqa: ANN401
        return stream_response(
            iter([b"a", b"b"]),
            "text/csv",
            {},
            context=contextvars.copy_context(),
            timeout=None,
            on_timeout=lambda: None,
            stall_timeout=0.1,
        )

    async def run() -> int:
        from starlette.applications import Starlette  # noqa: PLC0415
        from starlette.routing import Route  # noqa: PLC0415

        middleware = RequestContextMiddleware(Starlette(routes=[Route("/api/stream", stream)]))
        never: asyncio.Future[Message] = asyncio.get_running_loop().create_future()
        asked = iter([{"type": "http.request", "body": b"", "more_body": False}])

        async def receive() -> Message:
            return next(asked, None) or await never

        async def send(message: Message) -> None:
            sent.append(message)
            if message["type"] == "http.response.body":
                await never

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/stream",
            "raw_path": b"/api/stream",
            "query_string": b"",
            "headers": [],
        }
        await asyncio.wait_for(middleware(scope, receive, send), _HANG)
        return middleware.in_flight

    assert asyncio.run(run()) == 0
    assert [m["type"] for m in sent] == ["http.response.start", "http.response.body"]


def test_the_stall_timeout_is_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """600 seconds, twice what the app's proxy gives a client of its own; 0 for none."""
    assert Settings().restapi_stall_timeout == 600
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "0")
    assert Settings().restapi_stall_timeout == 0
    assert restapi.stall_timeout() is None
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "-1")
    with pytest.raises(ValueError, match="restapi_stall_timeout"):
        Settings()


# --- the thread of the chunk in hand (GH-4962) ---------------------------------------------------------------------


def test_a_stream_cut_by_the_timeout_of_a_chunk_holds_its_place_and_rows_until_the_thread_has_ended(
    slow: SlowProvider,  # noqa: F811
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The answer ends with the `error` line at once, but the station in hand is still being read."""
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "1")
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    time_out_at(slow, monkeypatch, "00001", module=streaming)

    with _Connection(live_port) as connection:
        connection.get(_target(STATIONS[:4], format="ndjson", timestamp="2000-01-01/2000-12-31"))
        connection._more()  # noqa: SLF001
        held = _middleware().budget.held
        while not connection.buffer.endswith(_LAST_CHUNK):
            connection._more()  # noqa: SLF001
    assert b'"error"' in connection.buffer
    assert slow.ended == 0
    # the response is over: what is held is the thread's
    assert _middleware().in_flight == 1
    assert _middleware().budget.held == held > 0
    assert _status_of(live_port, "/api/version") == 503

    slow.release()
    _wait(lambda: _middleware().in_flight == 0, "the place given back")
    assert _middleware().budget.held == 0
    assert slow.snapshot() == STATIONS[:2]


def test_a_stream_whose_client_left_holds_its_place_and_rows_until_the_thread_has_ended(
    slow: SlowProvider,  # noqa: F811
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The response is cancelled with the client; the thread cannot be."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "600")
    slow.hold("00002")

    leaving = _Connection(live_port)
    leaving.get(_target(STATIONS[:6], format="ndjson", timestamp="2000-01-01/2000-12-31"))
    assert slow.arrived("00002").wait(_HANG)
    # the head is here: the response has begun, and the thread is at the third station
    leaving._more()  # noqa: SLF001
    held = _middleware().budget.held
    leaving.close()
    walk = slow.cancellations["00002"]
    assert walk is not None
    _wait(walk.is_set, "the work told to stop")
    # what the server does about the response that was cancelled is done when it has answered another request
    for _ in range(3):
        assert _status_of(live_port, "/api/version") == 200
    # the probes' own places come back a turn after their answers, the stream's does not
    _wait(lambda: _middleware().in_flight == 1, "the places of the probes given back")
    assert _middleware().budget.held == held > 0

    slow.release()
    _wait(lambda: _middleware().in_flight == 0, "the place given back")
    assert _middleware().budget.held == 0


# --- a large body of one answer (GH-5018) ---------------------------------------------------------------------------

#: a JSON answer far larger than a connection holds
_BODY = b'{"values": "' + b"x" * (32 * 1024 * 1024) + b'"}'


@pytest.fixture
def large_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the answer of `values` as one body far larger than a connection holds, whatever the stations give."""
    monkeypatch.setattr(restapi, "render", lambda *_args, **_kwargs: _BODY)


def _open_body(port: int) -> tuple[_Connection, int]:
    """Ask for the one-body answer and read its head only: the connection and the length the head says."""
    connection = _Connection(port)
    connection.get(_target(STATIONS[:2], timestamp="2000-01-01/2000-12-31"))
    while b"\r\n\r\n" not in connection.buffer:
        connection._more()  # noqa: SLF001
    head = connection.buffer.partition(b"\r\n\r\n")[0].lower()
    assert head.startswith(b"http/1.1 200")
    assert b"transfer-encoding" not in head
    return connection, int(head.split(b"content-length: ")[1].split(b"\r\n")[0])


@pytest.mark.parametrize("stall_timeout", ["600", "0"])
@pytest.mark.usefixtures("slow", "large_body")
def test_a_large_body_holds_its_place_and_rows_until_the_client_has_taken_it(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    stall_timeout: str,
) -> None:
    """The answer is the same, its length included, and the connection is kept for the next request."""
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "1")
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", stall_timeout)

    connection, length = _open_body(live_port)
    with connection:
        assert length == len(_BODY)
        assert _status_of(live_port, "/api/version") == 503
        assert _middleware().in_flight == 1
        assert _middleware().budget.held > 0
        body = bytearray(connection.buffer.partition(b"\r\n\r\n")[2])
        while len(body) < length:
            chunk = connection.socket.recv(1024 * 1024)
            assert chunk, f"cut after {len(body)} bytes"
            body += chunk
        assert body == _BODY
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        assert _middleware().budget.held == 0
        connection.buffer = b""
        connection.get("/api/version")
        assert connection.response()[0] == 200


@pytest.mark.usefixtures("large_body")
def test_a_client_that_takes_nothing_of_a_large_body_is_cut_off(
    slow: SlowProvider,  # noqa: F811
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """As a stream's client: the place and rows come back, and what it reads is not the whole answer."""
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "1")
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "1")
    caplog.set_level(logging.INFO)

    stalled, length = _open_body(live_port)
    with stalled:
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        assert _middleware().budget.held == 0
        assert _status_of(live_port, "/api/version") == 200
        received, _ = _read_to_the_end(stalled)

    assert received < length
    walk = slow.cancellations[STATIONS[0]]
    assert walk is not None
    assert walk.reason == "client-stalled"
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("took nothing of the answer for 1 seconds" in message for message in warnings)
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


@pytest.mark.usefixtures("slow", "large_body")
def test_a_client_that_leaves_mid_body_gives_its_place_back_at_once(
    live_port: int,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With a stall timeout longer than the test, only the client's leaving can end the answer."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "600")
    leaving, _ = _open_body(live_port)
    _wait(lambda: _middleware().in_flight == 1, "the request under way")
    leaving.close()
    _wait(lambda: _middleware().in_flight == 0, "the place given back")
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


def _drive_one_body(body: bytes, *, tool: bool = False, stuck: str | None = None) -> tuple[list[Message], int]:
    """Serve one body of `body` under `/api` by hand: the messages that reached the server, and `in_flight`.

    The server never takes a message of the type `stuck`.
    """
    from starlette.applications import Starlette  # noqa: PLC0415
    from starlette.responses import Response  # noqa: PLC0415
    from starlette.routing import Route  # noqa: PLC0415

    sent: list[Message] = []

    async def run() -> int:
        middleware = RequestContextMiddleware(Starlette(routes=[Route("/api/body", lambda _: Response(body))]))
        app = _mark_tool_requests(middleware) if tool else middleware
        never: asyncio.Future[Message] = asyncio.get_running_loop().create_future()
        asked = iter([{"type": "http.request", "body": b"", "more_body": False}])

        async def receive() -> Message:
            return next(asked, None) or await never

        async def send(message: Message) -> None:
            sent.append(message)
            if message["type"] == stuck:
                await never

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/body",
            "raw_path": b"/api/body",
            "query_string": b"",
            "headers": [],
        }
        await asyncio.wait_for(app(scope, receive, send), _HANG)
        await _until_async(lambda: middleware.in_flight == 0, "the place given back")
        return middleware.in_flight

    return sent, asyncio.run(run())


@pytest.mark.parametrize(
    ("size", "tool", "pieces"),
    [(_PACED_BODY_BYTES, False, 1), (_PACED_BODY_BYTES + 1, False, 5), (_PACED_BODY_BYTES * 2, True, 1)],
    ids=["small", "large", "tool"],
)
def test_only_a_large_body_for_a_client_is_sent_in_pieces(size: int, *, tool: bool, pieces: int) -> None:
    """A small body is one message as before, and so is a tool's, which is read in process."""
    body = bytes(range(256)) * (size // 256) + b"x" * (size % 256)

    sent, _ = _drive_one_body(body, tool=tool)
    sent = [m for m in sent if m["type"] == "http.response.body"]

    assert len(sent) == pieces
    assert b"".join(m["body"] for m in sent) == body
    assert not sent[-1].get("more_body")
    if pieces > 1:
        assert max(len(m["body"]) for m in sent) <= PIECE_BYTES


def test_a_server_that_gives_no_hold_on_the_connection_gets_a_large_body_unfinished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without `abort`, the rest is not handed over, and the place comes back."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "0.1")

    sent, in_flight = _drive_one_body(b"x" * (_PACED_BODY_BYTES * 2), stuck="http.response.body")

    assert in_flight == 0
    assert [(len(m["body"]), m["more_body"]) for m in sent[1:]] == [(PIECE_BYTES, True)]


@pytest.mark.parametrize("size", [1, _PACED_BODY_BYTES * 2], ids=["small", "large"])
def test_an_answer_whose_start_the_server_does_not_take_gives_its_place_back(
    monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    """The server takes no message while the connection holds an earlier answer: the start waits, whatever the size."""
    monkeypatch.setenv("WD_RESTAPI_STALL_TIMEOUT", "0.1")

    sent, in_flight = _drive_one_body(b"x" * size, stuck="http.response.start")

    assert in_flight == 0
    assert [m["type"] for m in sent] == ["http.response.start"]


def test_without_a_stall_timeout_a_timeout_of_the_servers_own_send_is_left_to_be_one() -> None:
    """A server may report a connection that timed out by a `TimeoutError` of `send`: it is not the stall timeout."""

    async def send(_message: Message) -> None:
        raise TimeoutError

    with pytest.raises(TimeoutError):
        asyncio.run(streaming.within(send, {"type": "http.response.start"}, None))
