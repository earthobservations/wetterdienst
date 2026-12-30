# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""End the work of a request whose answer is gone (GH-4429).

A REST or MCP request that runs into the timeout is answered with a 504, but the handler that was reading the stations
runs in a thread, which cannot be cancelled: it used to go on to the last station, holding its place of the cap and
downloading. The server now sets a `Cancellation` around the work of a request (`ui.middleware`, `ui.streaming`), sets
it when the answer has timed out or the client has left, and the walk looks at it where it is cheap to: between stations
(`TimeseriesValues.query`, which `interpolate` and `summarize` walk too), before a file is downloaded
(`util.network.download_file` and `download_files`, so also between the files of one station and the listings of one
network) and between the rows of an interpolation. A thread that finds it set raises `WorkAbandoned`, which ends the
work and answers nothing: whoever set it has answered already.

- **A context variable, set by the server.** Nothing about a signature changes. The variable is copied into the thread
  that runs a handler and into the thread that produces a chunk of a stream (both run in a copy of the context of the
  request), but not into the threads that a pool starts of its own: `download_files` and the fetch-ahead take the
  `Cancellation` where they are made and look at it themselves. A concurrent request has a `Cancellation` of its own,
  and a request that the server does not time (Python, the CLI, the index) has none, where `check` does nothing.
- **A flag, not a time.** The server sets it at the moment it answers the 504 (or sees the client go), so that
  what the client is told and what the work does are one decision: a walk that read the clock itself could end with an
  exception before the middleware's timer fires, and the answer would be the 500 of that exception and not the 504.
- **`BaseException`**, as `asyncio.CancelledError` is: the many `except Exception` of providers, retries and
  fallbacks that turn a failure into a skipped file or a warning must not turn the end of the work into either.
- **A deadline before the timeout, for an answer in part (GH-4676).** The same `Cancellation` carries the instant by
  which a request that holds its whole answer in one body should be done reading (`answer_within`: the timeout less a
  margin, `answer_margin`), and a handler that can answer with what it has read opts in (`partial_answers`). Where both
  are there, the walk over the stations asks `answer_is_due` between two stations and, if it is, stops and tells what is
  left (`timeout-partial`) instead of reading on into the 504. The opt-in is the handler's: a stream, which answers as
  it reads and holds its own timeout between chunks, never sets it, and neither do Python and the command line, which
  have no `Cancellation` at all. The clock is `now`, which a test replaces; the middleware's own timer is the event
  loop's and does not read it.
- **Never in the middle of a file.** The checks are at the start of a step, never inside a download, a cache write or
  while the lock file of the cache is held, so a download in hand is finished and a cache is never left half written.
"""

from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator


class WorkAbandoned(BaseException):
    """The answer of the request this work was for is gone: stop, and do not answer."""


def now() -> float:
    """Read the clock the deadline of a request is held to, in seconds (monotonic); a test replaces this one."""
    return time.monotonic()


#: the least time left for building and sending an answer from what was read, and the share of the timeout that is kept
#: for it where that is more: 5 seconds, or a tenth of the timeout (6 seconds of the 60 that are the default)
_MARGIN_SECONDS = 5.0
_MARGIN_SHARE = 0.1


def answer_margin(seconds: float) -> float:
    """Give the time before the timeout at which a request stops reading to answer with what it has: half at most."""
    return min(max(_MARGIN_SECONDS, seconds * _MARGIN_SHARE), seconds / 2)


class Cancellation:
    """Whether the answer of a request is gone, and why: set once, by whoever answered or saw the client leave.

    It also holds the deadline of an answer in part (`answer_within`), which is no reason to end the work: the work
    that asks about it ends by itself, with what it has.
    """

    __slots__ = ("_answer_by", "_limit", "_reason", "started", "waits_for")

    def __init__(self) -> None:
        """Make one that has not been set."""
        #: the instant the request began, on the real clock and not on `now`, which a test stops: what a wait that is
        #: part of its time is counted from (`ui.row_budget`)
        self.started: float = time.monotonic()
        self._reason: str | None = None
        #: the host whose stated rate the work is waiting for right now (`util.host_rate`), None while it is not
        self.waits_for: str | None = None
        self._answer_by: float | None = None
        self._limit: float | None = None

    def answer_within(self, seconds: float) -> None:
        """Hold the request to `seconds` from now: it is due to answer `answer_margin(seconds)` before they are over."""
        self._limit = seconds
        self._answer_by = now() + seconds - answer_margin(seconds)

    @property
    def limit(self) -> float | None:
        """Give the seconds the request is held to, None where it is held to none."""
        return self._limit

    def answer_is_due(self) -> bool:
        """Tell whether the time to answer with what has been read is here."""
        return self._answer_by is not None and now() >= self._answer_by

    def set(self, reason: str) -> None:
        """End the work, for `reason` (`timeout`, `client-left`, ...); the first reason stays."""
        if self._reason is None:
            self._reason = reason

    @property
    def reason(self) -> str | None:
        """Why the work ended, None while it has not."""
        return self._reason

    def is_set(self) -> bool:
        """Tell whether the work has been ended."""
        return self._reason is not None

    def check(self) -> None:
        """Raise `WorkAbandoned` if the work has been ended."""
        if self._reason is not None:
            raise WorkAbandoned(self._reason)


_CURRENT: contextvars.ContextVar[Cancellation | None] = contextvars.ContextVar(
    "wetterdienst_cancellation", default=None
)


def current() -> Cancellation | None:
    """Give the `Cancellation` of the request this runs for, None where there is none (Python, the CLI)."""
    return _CURRENT.get()


def check() -> None:
    """Raise `WorkAbandoned` if the request this runs for has had its work ended; with no request, do nothing."""
    cancellation = _CURRENT.get()
    if cancellation is not None:
        cancellation.check()


_PARTIAL: contextvars.ContextVar[bool] = contextvars.ContextVar("wetterdienst_partial_answers", default=False)


def answer_is_due() -> float | None:
    """Give the timeout in seconds if this runs for a request that may answer in part and is due to, else None.

    The walk over the stations asks it between two stations (GH-4676). A request that has not opted in
    (`partial_answers`), the library and the command line have no deadline, and get None.
    """
    cancellation = _CURRENT.get()
    if cancellation is None or not _PARTIAL.get() or not cancellation.answer_is_due():
        return None
    return cancellation.limit


@contextmanager
def partial_answers() -> Generator[None]:
    """Let the walk inside answer with what it has read when the time of the request is nearly over (GH-4676)."""
    token = _PARTIAL.set(True)
    try:
        yield
    finally:
        _PARTIAL.reset(token)


@contextmanager
def cancellable(cancellation: Cancellation) -> Generator[Cancellation]:
    """Run what is started inside, and its threads that copy the context, under `cancellation`."""
    token = _CURRENT.set(cancellation)
    try:
        yield cancellation
    finally:
        _CURRENT.reset(token)
