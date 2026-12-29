# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The rows the answers of the REST API hold at once, over every request (GH-4899).

`WD_RESTAPI_MAX_ROWS` bounds one answer and `WD_RESTAPI_MAX_CONCURRENT` the requests, but together they allowed
`max_concurrent` times `max_rows` rows at once, and a row is about 1 KB while it is built (measured: a dozen
answers near the limit of 500,000 rows took 3.4 GB). The budget (`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`) is what the server may
hold in all, however many requests there are: a request that would pass it waits for the others to be sent.

- **A request reserves once, where it knows its rows.** `hold_rows` is called by the limit checks of `values`,
  `statistics`, `interpolate`, `summarize` and the listing of `stations` as one body (`ui.restapi`) with the rows the
  request holds at its peak, the estimate
  of `ui.limits` (an upper bound, made before anything is downloaded): all the rows of an answer of one body, the rows
  of the largest station where the answer is read or streamed one station at a time (`statistics`, a stream), and where
  a `first` or a `filter` chooses rows, those of the largest station and the most rows it may keep (`first` rows a
  series where that is exact, else up to the limit of one body). Where a provider reads a station's files whole, it is
  the larger of that and what those files hold (`ui.limits.estimate_largest_station_rows_read`, GH-4946). A route that
  holds little (`providers`, `glossary`, a streamed listing) reserves nothing, and neither does an answer of at most
  `UNCOUNTED_ROWS`: a small request is never queued, and what is not counted is bounded by the cap.
- **What reading large files takes is held while they are read, not while they are downloaded** (GH-4997). For a
  provider that says what its reader holds (`TimeseriesRequest._peak_rows_of`), the request reserves up front only the
  rows it returns, or, where more, `BODY_SHARE` of what the read takes for the bodies of the downloads
  (`BODY_ROWS_AT_MOST` at most). The rest is held from the moment the reader has its files (`start_reading`) until the
  station is read and shaped (`done_reading`). A download gives it back too, so that nobody waits for a slow one: the
  frames a reader keeps of the files before are not counted while the next arrives. These second waits are served in
  their own order, and one is admitted
  whatever the room where no other request is reading: so it never waits for what waits for it. A request that reads
  waits for no rows, so every read ends. One that has waited `WAIT_SHARE` of the timeout, or
  whose answer in part is due, is admitted too, one at a time. What is held may then pass the budget by the reading of
  two requests. A provider
  that reads files whole (`_reads_whole_files`) reserves all of it up front, as before.
- **The reservation is the request's, and ends with it.** The middleware (`ui.middleware`) gives each request a
  `RowTicket` in a context variable, as it gives it a `Cancellation`, and takes the rows back when the task of the
  request is done, whatever ended it: an answer, an error, the client that left, a stream that was cut, a cancellation,
  and a timeout (the work of a request that was given up holds its rows until its thread has ended, as it holds its
  place of the cap, a stream's chunk included). Python and the command line have no ticket: nothing is reserved
  there.
- **A request that does not fit waits its turn.** Those that wait are served in order, so that a large one is not passed
  for ever by the ones behind it, and a request of more rows than the whole budget is served alone, when nothing else
  holds rows, instead of waiting for what cannot be. The wait ends with the work of the request (the timeout, a client
  that left: `util.cancellation`) and, at the latest, `WAIT_SHARE` of the timeout after the request began, with the
  answer of a busy server: a 503 `server-busy` with `Retry-After`, nothing started. The wait is part of the timeout,
  which it does not extend.
- **A request that waits does not count against the cap**, to start or to read, so that small requests are served while
  large ones wait, but no more are left out than the cap lets work (`WD_RESTAPI_MAX_CONCURRENT`): one more that would
  wait to start is told the server is busy at once, while those that wait to read were let in already and count
  against the cap beyond that. Each of them holds a thread of the pool, so at most `waiters_allowed` are left out: as many
  as work up to a
  cap of 16, fewer above it (12 at the default cap of 20, none from 32 up), so that 8 threads of the pool of 40 are
  left for the routes that are not counted and the chunks of the streams.
- **A client that leaves** is heard for the whole of its request (`ui.middleware`), which sets its `Cancellation`: the
  wait for rows looks at it every `POLL_SECONDS` and leaves the queue, and the work that holds rows ends at its next
  check. The rows are given back when the task of the request is done, which is when its thread is: a client that
  left, a timeout and a cancelled call alike are told to stop and hold their rows until they have (GH-4936), and so
  does a stream whose response ended while the thread of its chunk still worked (GH-4962). The task of a large answer
  lasts until the client has taken it (GH-5018). A client that takes nothing of a stream or a large answer is cut
  after `WD_RESTAPI_STALL_TIMEOUT` (GH-4947).
"""

from __future__ import annotations

import contextvars
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import TYPE_CHECKING

from wetterdienst.ui.problems import ProblemError, ProblemKind, current_request_id
from wetterdienst.util import cancellation as cancellation_module
from wetterdienst.util.logging import get_one_line_logger
from wetterdienst.util.row_claim import claiming

if TYPE_CHECKING:
    from collections.abc import Generator

    from wetterdienst.ui.limits import Limits
    from wetterdienst.util.cancellation import Cancellation

log = get_one_line_logger(__name__)

#: the rows an answer may have and not be counted: about 10 MB while it is built, and bounded by the cap
UNCOUNTED_ROWS = 10_000
#: the share of the request timeout a request may wait for the rows of others, counted from the start of the request;
#: the rest is for the work it waited to do
WAIT_SHARE = 0.5
#: seconds a request may wait where the server has no timeout
WAIT_WITHOUT_TIMEOUT = 30.0
#: what the downloaded bodies hold, as a share of what reading them takes, and the most that is counted for them
BODY_SHARE = 0.2
BODY_ROWS_AT_MOST = 100_000
#: the threads of the pool a handler runs in (anyio's default, which the server does not change), and the threads of it
#: that the requests that wait leave to the routes that are not counted, and to the chunks of a stream
POOL_THREADS = 40
POOL_RESERVE = 8
#: the wait that is told in the log, in seconds
_LOGGED_WAIT = 0.05
#: how often a waiting request looks at whether its work was ended (the timeout, a client that left)
POLL_SECONDS = 0.1


def waiters_allowed(cap: int) -> int:
    """Give how many requests may wait for rows at once under a cap of requests.

    Each holds a thread of the pool, as those that work do: as many wait as the cap lets work, as long as the pool keeps
    `POOL_RESERVE` threads for the others. From a cap of 32 of the 40 up none wait: a request that does not fit is a 503
    at once. With no cap (0) as many wait as the pool has room for.
    """
    room = max(POOL_THREADS - POOL_RESERVE - cap, 0)
    return min(cap, room) if cap else POOL_THREADS - POOL_RESERVE


def uncounted_rows(total: int) -> int:
    """Give the rows below which a request reserves nothing: `UNCOUNTED_ROWS`, a tenth of the budget at most."""
    return min(UNCOUNTED_ROWS, total // 10)


class _Waiter:
    """A request in the queue for rows."""

    __slots__ = ("rows", "ticket")

    def __init__(self, ticket: RowTicket, rows: int) -> None:
        self.ticket = ticket
        self.rows = rows


class RowBudget:
    """The rows held by the requests of one server, and the queue of those that wait for rows.

    The size of the budget is not its own: each request gives it, as the settings are read for each request, so that a
    setting that is changed holds from the next request.
    """

    def __init__(self) -> None:
        """Make a budget that holds nothing."""
        self._condition = threading.Condition()
        self._held = 0
        self._queue: deque[_Waiter] = deque()
        #: the rows held by requests that read now, part of `_held`, and those that wait to read, in order
        self._reading = 0
        self._readers: deque[RowTicket] = deque()
        #: the one request that reads past the line because it may wait no longer, and how many may wait at once
        self._overdue: RowTicket | None = None
        self._max_waiting = 0

    @property
    def held(self) -> int:
        """Give the rows held now."""
        return self._held

    @property
    def waiting(self) -> int:
        """Give the requests that wait for rows now, to start or to read, as many as may wait at most.

        The cap of requests leaves them out: they do no work. Those that wait to read were let in already, so there can
        be more of them than may wait, and the rest count against the cap, which keeps the threads within the pool.
        """
        return min(self.queued, self._max_waiting)

    @property
    def queued(self) -> int:
        """Give every request that waits for rows now, for the metrics."""
        return len(self._queue) + len(self._readers)

    def take(
        self,
        ticket: RowTicket,
        rows: int,
        *,
        total: int,
        seconds: float,
        max_waiting: int,
        cancellation: Cancellation | None,
    ) -> float:
        """Reserve `rows` for the ticket, waiting up to `seconds` for them, and give the seconds it waited.

        Raises the 503 of a busy server where they are not there in time or too many requests wait already, and
        `WorkAbandoned` (`util.cancellation`) where the work of the request was ended while it waited.
        """
        rows = min(rows, total)
        started = time.monotonic()
        waiter = _Waiter(ticket, rows)
        with self._condition:
            self._max_waiting = max_waiting
            # a request whose work was told to stop is not given rows, whatever room there is: it holds its ticket until
            # its thread has ended (GH-4936), so the ticket is no longer closed by then
            if ticket.closed or (cancellation is not None and cancellation.is_set()):
                self._abandon(cancellation, "closed")
            # nobody ahead and room: no wait
            if not self._queue and self._held + rows <= total:
                self._admit(waiter)
                return 0.0
            if len(self._queue) >= max_waiting:
                raise _busy(rows, total, waiting=len(self._queue))
            self._queue.append(waiter)
        # the middleware sets the cancellation of the request when its client leaves, which is looked at as often as
        # the wait is woken
        with self._condition:
            while True:
                if ticket.closed or (cancellation is not None and cancellation.is_set()):
                    self._leave(waiter)
                    self._abandon(cancellation, "closed")
                if self._queue[0] is waiter and self._held + rows <= total:
                    self._queue.popleft()
                    self._admit(waiter)
                    # the next one in line may fit as well
                    self._condition.notify_all()
                    return time.monotonic() - started
                remaining = seconds - (time.monotonic() - started)
                if remaining <= 0:
                    self._leave(waiter)
                    raise _busy(rows, total, waited=seconds)
                self._condition.wait(min(remaining, POLL_SECONDS))

    def raise_to(self, ticket: RowTicket, rows: int) -> None:
        """Make the ticket hold `rows` at least, at once and whatever the room: what it holds already is read.

        No wait, so no two requests that raise can wait for each other. What is held may pass the budget until the
        station is read, where the ticket plans its reads, else until the request is over, and those that wait, wait
        for that.
        """
        with self._condition:
            more = rows - ticket.held - ticket.reading
            if ticket.closed or more <= 0:
                return
            self._held += more
            if not ticket.planned:
                ticket.held += more
                return
            self._reading += more
            ticket.reading += more

    def start_reading(self, ticket: RowTicket, cancellation: Cancellation | None) -> float:
        """Hold what the ticket planned for reading, waiting for room, and give the seconds it waited.

        The ticket waits in the order it came and is admitted whatever the room where no other one reads, so there is
        always one that goes on. There is no 503: the request has downloaded its files already, and its timeout and a
        client that left end the wait (`WorkAbandoned`). So that the wait does not end a request, or cut a stream that
        has begun, one request at a time goes on whatever the room: one that has waited `WAIT_SHARE` of the timeout, or
        whose answer in part is due (GH-4676), which reaches its next station, where its walk ends with what it has.
        """
        started = time.monotonic()
        with self._condition:
            if ticket.closed or ticket.reading or not ticket.planned:
                return 0.0
            self._readers.append(ticket)
            try:
                while True:
                    if ticket.closed or (cancellation is not None and cancellation.is_set()):
                        self._abandon(cancellation, "closed")
                    if ticket.reading:
                        return time.monotonic() - started
                    fits = self._held + ticket.planned <= ticket.total
                    due = self._overdue is None and (
                        cancellation_module.answer_is_due() is not None
                        or (ticket.patience is not None and time.monotonic() - started >= ticket.patience)
                    )
                    if due or (self._readers[0] is ticket and (fits or not self._reading)):
                        if due:
                            self._overdue = ticket
                        self._held += ticket.planned
                        self._reading += ticket.planned
                        ticket.reading = ticket.planned
                        return time.monotonic() - started
                    self._condition.wait(POLL_SECONDS)
            finally:
                self._readers.remove(ticket)
                # the next one in line may fit as well
                self._condition.notify_all()

    def done_reading(self, ticket: RowTicket) -> None:
        """Give back what the ticket holds for reading, which wakes the requests that wait."""
        with self._condition:
            if self._overdue is ticket:
                self._overdue = None
            if not ticket.reading:
                return
            self._held -= ticket.reading
            self._reading -= ticket.reading
            ticket.reading = 0
            self._condition.notify_all()

    def give_back(self, ticket: RowTicket) -> None:
        """Release what the ticket holds and take it out of the queue, which wakes the requests that wait."""
        with self._condition:
            ticket.closed = True
            if self._overdue is ticket:
                self._overdue = None
            self._queue = deque(waiter for waiter in self._queue if waiter.ticket is not ticket)
            self._held -= ticket.held + ticket.reading
            self._reading -= ticket.reading
            ticket.held = ticket.reading = 0
            self._condition.notify_all()

    def _admit(self, waiter: _Waiter) -> None:
        # called with the lock held
        waiter.ticket.held = waiter.rows
        self._held += waiter.rows

    def _leave(self, waiter: _Waiter) -> None:
        # called with the lock held: the request gives up its place, and those behind it are looked at again
        if waiter in self._queue:
            self._queue.remove(waiter)
        self._condition.notify_all()

    @staticmethod
    def _abandon(cancellation: Cancellation | None, reason: str) -> None:
        """End the work of a request whose answer is gone, as the walk of its stations ends it."""
        if cancellation is not None:
            cancellation.check()
        raise cancellation_module.WorkAbandoned(reason)


def _busy(rows: int, total: int, *, waited: float | None = None, waiting: int | None = None) -> ProblemError:
    """Give the 503 of a request the others leave no room for: the problem of the cap, with `Retry-After`."""
    if waiting == 0:
        why = "this server lets no request wait for them at its cap of requests, and the rows are held"
    elif waiting is not None:
        why = f"{waiting} requests are waiting for them already"
    else:
        why = f"it waited {waited or 0.0:.1f} seconds for them"
    detail = (
        f"The server is holding the rows of the answers it is building, as many as it allows at once "
        f"(`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`, {total:,}), and this request would hold about {rows:,}: {why}. "
        "A request is counted by the files it reads where those hold more than the rows it returns. "
        "This one was not started: retry it after the time `Retry-After` gives, or ask for fewer rows (a shorter "
        "`timestamp` window, fewer parameters or stations), which lowers what is read only where the files are cut "
        "by them."
    )
    return ProblemError(503, detail, ProblemKind.SERVER_BUSY)


class RowTicket:
    """What one request holds of the budget and how it waits for more; made by the middleware, one for each request."""

    __slots__ = ("_budget", "_cancellation", "_reserved", "closed", "held", "patience", "planned", "reading", "total")

    def __init__(self, budget: RowBudget, cancellation: Cancellation | None) -> None:
        """Make a ticket of `budget`; the wait ends where `cancellation` is set."""
        self._budget = budget
        self._cancellation = cancellation
        #: whether the request has reserved: it does so once, the first reservation holds for the request
        self._reserved = False
        #: the budget as the request's limit check read it, 0 before and where there is none
        self.total = 0
        #: the seconds after which a wait to read goes on whatever the room, None for no such limit
        self.patience: float | None = None
        #: the rows to hold while large files are read, and those held for it now
        self.planned = 0
        self.reading = 0
        #: whether the request is over and holds nothing more
        self.closed = False
        #: the rows held
        self.held = 0

    def reserve(self, rows: int, limits: Limits, *, read: int = 0) -> None:
        """Hold `rows` for this request until it is over, waiting for the room if need be; see the module's text.

        `read` is what reading large files takes, where it is held only while they are read.
        """
        total = limits.max_rows_in_flight
        self.total = total
        self.patience = limits.timeout * WAIT_SHARE if limits.timeout else None
        if self._reserved or not total:
            return
        if read > max(rows, uncounted_rows(total)):
            rows = max(rows, min(int(read * BODY_SHARE), BODY_ROWS_AT_MOST))
            # a request alone is never refused: the two together are the budget at most
            self.planned = max(min(read, total) - min(rows, total), 0)
        # one that reads later takes its turn now, however little it holds until then: it must not pass those that wait
        if rows <= uncounted_rows(total) and not self.planned:
            return
        self._reserved = True
        timeout = limits.timeout or None
        seconds = timeout * WAIT_SHARE if timeout else WAIT_WITHOUT_TIMEOUT
        cancellation = self._cancellation
        # from the start of the request, which the wait is part of
        if cancellation is not None and timeout:
            seconds = max(seconds - (time.monotonic() - cancellation.started), 0.0)
        waited = self._budget.take(
            self,
            rows,
            total=total,
            seconds=seconds,
            max_waiting=waiters_allowed(limits.max_concurrent),
            cancellation=cancellation,
        )
        if waited >= _LOGGED_WAIT:
            log.info(f"Request {current_request_id()} waited {waited:.1f} seconds for {min(rows, total):,} rows.")

    def claim(self, rows: int) -> None:
        """Hold `rows` in all for this request without waiting, the whole budget at most (`util.row_claim`)."""
        if self.total and rows > uncounted_rows(self.total):
            # a reservation after it would take what is held for nothing
            self._reserved = True
            self._budget.raise_to(self, min(rows, self.total))

    def start_reading(self) -> None:
        """Hold what reading takes, once the files are downloaded (`util.row_claim`)."""
        waited = self._budget.start_reading(self, self._cancellation)
        if waited >= _LOGGED_WAIT:
            log.info(f"Request {current_request_id()} waited {waited:.1f} seconds to read {self.planned:,} rows.")

    def done_reading(self) -> None:
        """Give back what reading took (`util.row_claim`)."""
        self._budget.done_reading(self)

    def release(self) -> None:
        """Give the rows back, and refuse any reservation after; once, whatever ended the request."""
        self._budget.give_back(self)


_TICKET: contextvars.ContextVar[RowTicket | None] = contextvars.ContextVar("wetterdienst_row_ticket", default=None)


def hold_rows(rows: int, limits: Limits, *, read: int = 0) -> None:
    """Reserve the rows the request being served holds at its peak, waiting for room; nothing where it has no ticket.

    The limit checks of the routes call it with the estimate of what the request holds, after the stations are
    selected and before anything is downloaded, see the module's text.
    """
    ticket = _TICKET.get()
    if ticket is not None:
        ticket.reserve(rows, limits, read=read)


@contextmanager
def ticketed(ticket: RowTicket) -> Generator[RowTicket]:
    """Run what is started inside, and its threads that copy the context, with `ticket` as the request's."""
    token = _TICKET.set(ticket)
    try:
        with claiming(ticket):
            yield ticket
    finally:
        _TICKET.reset(token)
