# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the REST API does for every request (GH-3065, GH-3087, GH-3089).

The request id, the host check, the cap on requests served at once, the request timeout, the deprecation headers and
`nosniff`:

- **`X-Request-ID`** is sent with every response: the client's own where it sent a plain one, else made here.
  The problem of an error carries it as `instance` and `request_id` (`ui.problems`).
- **The host check** (`WD_RESTAPI_ALLOWED_HOSTS`, any host by default) refuses a request whose `Host` is not listed
  with a 400 problem of the kind `host-not-allowed`, and a request to the MCP endpoint whose `Origin` names a host
  that is not listed with `origin-not-allowed`. The `Origin` is checked by the route of the endpoint
  (`OriginChecked`), whatever the spelling of the path that reached it (GH-4927). A page of another site that a DNS
  name re-pointed at a local server reaches it with its own name in `Host`. `wetterdienst restapi` lists the loopback
  names for a server it starts on the loopback interface.
- **The cap** (`WD_RESTAPI_MAX_CONCURRENT`, 20 by default, 0 for none) counts the requests under `/api` being
  served. One past the cap is a 503 problem of the kind `server-busy`, with `Retry-After`, before anything starts.
  A request keeps its slot until its handler is done and its answer is handed to the server, which for a large body
  and a stream is at the pace of the client (below); it is not freed by the timeout alone (below). So does a
  request whose client has left or that is cancelled (an MCP client that gave up): its work is told to stop and ends
  with the station in hand, and the slot is back then and not before (GH-4936). A request that waits for the rows
  budget (below), to start or to read, is not counted while it waits, so that the small requests are
  served meanwhile, but no more of them are left out than `waiters_allowed` (`ui.row_budget`: 12 at the default
  cap): one more that would wait to start is refused the same way, one that waits to read counts.
- **The rows budget** (`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`, 500,000 by default, 0 for none) is what the answers being built
  hold together, over every request (`ui.row_budget`): the middleware gives each request under `/api` a ticket for it,
  which the limit checks of `values`, `statistics`, `interpolate`, `summarize` and a `stations` listing reserve their
  rows from, and takes back what the request holds when its task is done, however it ended. A request that does not
  fit waits, for the
  rows of the others to be sent, and is refused as the cap refuses (a 503 `server-busy` with `Retry-After`) when
  that takes half of its timeout; it waits no longer than its work lasts: the timeout and a client that left end the
  wait.
- **A client that leaves** is heard for the whole of a request under `/api` that comes from a client
  (`_Exchange.watch`): as the body of the request is read, the middleware reads for the client, and a disconnect sets
  the `Cancellation` of the request, so that its work ends at its next check (`util.cancellation`) and its slot and
  its rows are given back when it has, as after a timeout. What the app asks to receive after the body is answered
  from here (the disconnect, once it has come), and what it sends to a client that has left is dropped, so that no
  server answers the app with an error of a connection that is gone. The MCP endpoint and the probes are left as they
  are, and so is a tool's request to the API, which is made in process and ends where its call is cancelled.
- **The timeout** (`WD_RESTAPI_TIMEOUT`, 60 seconds by default, 0 for none) holds for the routes under `/api` until
  the response begins: a request that has not been answered by then is a 504 problem of the kind `request-timeout`,
  with `Retry-After`. The thread of a handler cannot be cancelled, so the request is not either: it is left to end
  with its answer dropped, and keeps its slot of the cap until it has. The work is told to stop, though
  (`util.cancellation`, GH-4429): the middleware sets a flag as it answers (or as the request is cancelled, or its
  client has left), and the walk over the stations ends at the next station, file or listing it would begin, so the
  slot is back within the time of the station in hand and what had been fetched by then is cached for the retry. A
  single download, the parse of a file and the readings of one station are not cut. So the cap bounds the threads,
  which a timeout alone does not. A `values` or `statistics` request that holds its whole answer in one body does not
  wait for the 504 where it has read some stations: a margin before the timeout (`answer_margin`) the walk stops at
  the next station and the answer is what was read, with the `timeout-partial` warning (GH-4676); the 504 stays for a
  request that has read no station by then, or that waits to read behind another that is due. Once the response has
  begun, the middleware leaves it alone: a streamed
  answer holds the timeout between its chunks itself, and ends its work when it times out or its client has gone
  (`ui.streaming`).
- **An answer that nobody takes** (`WD_RESTAPI_STALL_TIMEOUT`, 600 seconds by default, 0 for none) has its
  connection cut, and its place and rows are given back. That holds for a stream (`ui.streaming`) and for a body of
  more than `_PACED_BODY_BYTES`, which is handed to the server in pieces as the client takes it (GH-5018): the
  request is done, and gives its place and rows back, when the last pieces are handed over. A smaller body is
  handed over whole. Every message is held to the timeout, a small answer's included: the server takes none while
  the connection still holds an earlier answer. A stream that ended while the thread of its chunk still
  worked gives them back once it has ended.
- **`X-Content-Type-Options: nosniff`** is sent with every response, a problem's included (`ui.problems`), unless the
  response has the header already, so that it is not sent twice (GH-3349). A `Content-Security-Policy` is not sent
  here: the answers that carry one set it themselves (`ui.restapi`).
- **`Deprecation`, `Sunset` and `Link`** are sent for what the request used and the handlers marked deprecated
  (`ui.deprecation`).
"""

from __future__ import annotations

import asyncio
from collections import deque
from typing import TYPE_CHECKING, Any

from starlette._utils import get_route_path
from starlette.datastructures import Headers, MutableHeaders

from wetterdienst.settings import RESTAPI_MAX_CONCURRENT, RESTAPI_STALL_TIMEOUT, RESTAPI_TIMEOUT, Settings
from wetterdienst.ui.deprecation import begin_deprecations, deprecation_headers
from wetterdienst.ui.problems import (
    CONTENT_TYPE_OPTIONS_HEADER,
    NOSNIFF,
    REQUEST_ID_HEADER,
    ProblemKind,
    problem_response,
    request_id_from,
    set_request_id,
)
from wetterdienst.ui.row_budget import RowBudget, RowTicket, ticketed
from wetterdienst.ui.streaming import (
    ABORT_CONNECTION,
    RUNNING_WORK,
    Stalled,
    cut_stalled,
    drop_tracebacks,
    held_to,
    within,
)
from wetterdienst.util.cancellation import Cancellation, WorkAbandoned, cancellable
from wetterdienst.util.host_rate import LIMITS
from wetterdienst.util.hosts import host_of_header, host_of_origin, is_allowed
from wetterdienst.util.logging import get_one_line_logger
from wetterdienst.util.progress import silenced_for_server

if TYPE_CHECKING:
    from starlette.responses import Response
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from wetterdienst.ui.deprecation import Deprecation

log = get_one_line_logger(__name__)

#: the routes the timeout and the cap hold for: the API, not the index, the probes or the MCP transport
#: (`/mcp/v1` and its alias `/mcp`); the tools call the API in process, so their requests are held to them
_TIMED_PREFIX = "/api/"
#: the liveness probe and the readiness probe, which the host check and the cap leave alone
_PROBE_PATHS = ("/health", "/ready")
#: a body larger than this is handed to the server in pieces, at the pace the client takes it (GH-5018). One send of
#: it would return at once, the server holding all of it for a client that does not read, after the request had given
#: its place and rows back. A smaller one is sent in one piece, and the server holds no more of it than this
_PACED_BODY_BYTES = 256 * 1024
#: the reasons for which the answer of a request is given up (`util.cancellation`): a request that fails after one of
#: them is told in the log, as one that fails after its response ended ("response-ended") is not
_GIVEN_UP = ("client-left", "timeout", "cancelled")


def route_path(scope: Scope) -> str:
    """Give the path a request is routed by: the path without the `root_path` the server serves the app under.

    Every comparison of a path in the middleware is made on this one, as the router makes its own: a server that
    serves the app under a prefix (`uvicorn --root-path /prefix`) puts the prefix in front of `scope["path"]`, and
    `/prefix/api/values` is the route `/api/values` all the same.
    """
    return get_route_path(scope)


def request_timeout() -> float | None:
    """Read the timeout of the server in seconds, None for none.

    A malformed setting is the server's to fix and it refuses to start with one (`_RefuseInvalidSettings`); the
    default holds here should one be changed while it runs.
    """
    try:
        seconds = Settings().restapi_timeout
    except Exception:  # noqa: BLE001
        seconds = RESTAPI_TIMEOUT
    return seconds or None


def stall_timeout() -> float | None:
    """Read how long an answer may be taken nothing of, in seconds, None for no limit (`ui.streaming`)."""
    try:
        seconds = Settings().restapi_stall_timeout
    except Exception:  # noqa: BLE001
        seconds = RESTAPI_STALL_TIMEOUT
    return seconds or None


#: the routes of a point request, which name no stations and have no ndjson (GH-3590)
_POINT_ROUTES = ("interpolate", "summarize")


def is_point_route(path: str) -> bool:
    """Tell whether a request path is that of `interpolate` or `summarize`, under `/api` or `/api/v1`."""
    return path.rstrip("/").rsplit("/", 1)[-1] in _POINT_ROUTES


def timeout_detail(seconds: float, *, tool: bool = False, point: bool = False, waits_for: str | None = None) -> str:
    """Word the 504 of a request that took longer than the timeout.

    An MCP tool's answer is one body whatever its format, so it is not told to stream (GH-3464). `interpolate` and
    `summarize` (`point`) name no stations and have no ndjson, and their csv is not streamed: they are told a shorter
    window or fewer parameters, over REST and through a tool (GH-3590).

    One that ran out of time while it waited for the rate a host states (`waits_for`, `util.host_rate`) is told that
    instead: a narrower selection of parameters is no way to fewer requests where a file holds them all (GH-5383).
    """
    if waits_for in LIMITS:
        limit = LIMITS[waits_for]
        sentences = [
            (
                f"The server did not answer within its request timeout of {seconds:g} seconds: it was waiting for "
                f"{limit.provider}, which takes at most {limit.stated}, and this server keeps to that."
            ),
            limit.repeat,
            "A request for fewer files, as one for a shorter `timestamp` window, waits less.",
        ]
        return " ".join(filter(None, sentences))
    if point:
        advice = "a shorter `timestamp` window or fewer `parameters`"
    elif tool:
        advice = "a shorter `timestamp` window, fewer stations or parameters"
    else:
        advice = "a shorter `timestamp` window, fewer stations or parameters, or format=ndjson or csv for a long answer"
    return (
        f"The server did not answer within its request timeout of {seconds:g} seconds. Narrow the request: {advice}. "
        "What the server had already fetched is cached, so the same request may succeed when it is made again."
    )


def busy_detail(maximum: int) -> str:
    """Word the 503 of a request past the cap on requests served at once."""
    return (
        f"The server is working on {maximum} requests, as many as it allows at once. This one was not started: "
        "retry it after the time `Retry-After` gives."
    )


def host_detail(host: str | None) -> str:
    """Word the 400 of a request whose `Host` is not allowed, without repeating what the client sent."""
    what = "has no Host header" if host is None else "names a host this server does not answer to"
    return (
        f"The request {what}. This server answers to the hosts it was configured with "
        "(WD_RESTAPI_ALLOWED_HOSTS); reach it by one of those names."
    )


def origin_detail() -> str:
    """Word the 400 of a request to the MCP endpoint whose `Origin` is not allowed."""
    return (
        "The Origin of the request is not a host this server answers to (WD_RESTAPI_ALLOWED_HOSTS), so a page of "
        "that origin cannot use the MCP endpoint."
    )


class _Serving:
    """The settings a request is served under, read once for it."""

    __slots__ = ("allowed_hosts", "max_concurrent", "stall_timeout", "timeout")

    def __init__(self) -> None:
        try:
            settings = Settings()
            self.timeout: float | None = settings.restapi_timeout or None
            self.max_concurrent: int = settings.restapi_max_concurrent
            self.stall_timeout: float | None = settings.restapi_stall_timeout or None
            self.allowed_hosts: tuple[str, ...] = settings.restapi_allowed_hosts
        except Exception:  # noqa: BLE001
            # the server refuses to start with malformed settings; the defaults hold should one change while it runs
            self.timeout = RESTAPI_TIMEOUT or None
            self.max_concurrent = RESTAPI_MAX_CONCURRENT
            self.stall_timeout = RESTAPI_STALL_TIMEOUT or None
            self.allowed_hosts = ()

    @classmethod
    def unrestricted(cls) -> _Serving:
        """Give the settings of a route that is held to none: no host check, no cap, no timeout."""
        serving = cls.__new__(cls)
        serving.timeout, serving.max_concurrent, serving.allowed_hosts = None, 0, ()
        serving.stall_timeout = None
        return serving


class _Exchange:
    """One request and its answer: what the app is given to read and send with, and whether the client was answered.

    After a timeout the client has its 504 and is gone, but the request goes on in its thread: what it still receives
    is a disconnect, and what it still sends nobody reads.
    """

    def __init__(
        self, scope: Scope, receive: Receive, send: Send, request_id: str, deprecations: list[Deprecation]
    ) -> None:
        self.scope = scope
        self.request_id = request_id
        self.client_receive = receive
        self.client_send = send
        self.deprecations = deprecations
        #: set when the response begins
        self.started = asyncio.Event()
        #: whether the client was answered with the timeout's 504
        self.dropped = False
        #: set when the answer is gone, for the work of the request to end (`util.cancellation`)
        self.cancellation = Cancellation()
        #: whether the client was heard to leave, or the answer is over and nobody is left to read what is sent
        self._gone = asyncio.Event()
        #: set when a message was queued for the app or the client is gone, for a read of the app that waits for either
        self._changed = asyncio.Event()
        #: whether a large body is sent in pieces, at the pace of the client (`pace`), and how long it may take none
        self._paced = False
        self._stall_timeout: float | None = None
        #: whether the client was cut off for taking nothing of the answer
        self._stalled = False
        #: the task that hears the client leave, once the middleware is the one that reads for it (`watch`)
        self._watcher: asyncio.Task[None] | None = None
        #: whether the middleware is to hear the client leave: for a request of the API that comes from a client
        self._to_watch = False
        #: the messages of the body that were read for the app before it asked: the empty one of a request with no body
        self._unread: deque[Message] = deque()
        self._unread_bytes = 0
        #: whether more of the body came than is kept, from which on none of it is
        self._overflowed = False

    def pace(self, stall_timeout: float | None) -> None:
        """Hold the answer to `stall_timeout`: a client that takes nothing is cut, and a large body goes in pieces."""
        self._paced = True
        self._stall_timeout = stall_timeout

    def watch(self) -> None:
        """Hear the client leave for the rest of the request, and end its work when it has (GH-4936).

        A request of the API is a GET: its body is empty, or read by the app at its start. From the message that
        ends the body on, the only message the server has for the request is the disconnect, and the middleware is the
        one that reads for it, so that nothing is left to hear it where the app does not ask (a handler in its thread
        never does). What the app asks for is answered from here: the body that was read for it, then the disconnect
        when it came. A GET or a HEAD that declares a body is read for the app as well (the routes of the API read none,
        and a client must not keep a place by sending a header): up to `_BUFFERED_BODY_BYTES` of it are kept for the
        app and the rest is let go. Any other request with a body begins to be heard as the app has read it to its end.
        """
        self._to_watch = True
        if _has_no_body(self.scope) or self.scope["method"] in ("GET", "HEAD"):
            self._begin_watching()

    def _begin_watching(self) -> None:
        if self._watcher is None and not self.dropped:
            self._watcher = asyncio.ensure_future(self._hear_disconnect())

    def stop_watching(self) -> None:
        """Stop hearing the client, and let a read of the app that waits for it end as a disconnect."""
        if self._watcher is not None:
            self._watcher.cancel()
        self._gone.set()
        self._changed.set()

    async def _hear_disconnect(self) -> None:
        try:
            while (message := await self.client_receive())["type"] != "http.disconnect":
                self._keep(message)
        except Exception:  # noqa: BLE001
            log.debug(f"Request {self.request_id} could not hear its client: taken as gone.")
        self.cancellation.set("client-left")
        self._gone.set()
        self._changed.set()

    def _keep(self, message: Message) -> None:
        """Keep a message of the body for the app, which may ask for it: the empty one of a request with none."""
        body = message.get("body", b"")
        if (
            not self._overflowed
            and len(self._unread) < _BUFFERED_MESSAGES
            and self._unread_bytes + len(body) <= _BUFFERED_BODY_BYTES
        ):
            self._unread_bytes += len(body)
            self._unread.append(message)
        else:
            # a GET with a body that large is none the API reads: what comes after what was kept is let go, so that
            # neither its bytes nor its messages are held, and the app is given the end of it, which says it is the end
            self._overflowed = True
            if not message.get("more_body"):
                self._unread.append({"type": "http.request", "body": b"", "more_body": False})
        self._changed.set()

    async def send(self, message: Message) -> None:
        """Send to the client, with the request id and the deprecation headers, unless it was answered or has gone.

        In a paced exchange (`pace`) every message is held to the stall timeout: a server waits before any of them
        while the connection still holds what an earlier answer on it sent. A large body is handed over in pieces
        besides, so that the request is not done, and keeps its place and rows, until the client has taken it but for
        the last pieces the server buffers.
        """
        if message["type"] == "http.response.start":
            self.started.set()
            if not self.dropped:
                _add_headers(message, self.request_id, deprecation_headers(self.deprecations))
        if not self._paced:
            await self._deliver(message)
            return
        try:
            if message["type"] == "http.response.body" and len(message.get("body", b"")) > _PACED_BODY_BYTES:
                await held_to(self._deliver, self._stall_timeout)(message)
            else:
                await within(self._deliver, message, self._stall_timeout)
        except Stalled as stalled:
            # not raised to the app, whose layers would answer it with an error of a response that has begun; its
            # tracebacks hold the frames that hold the body
            drop_tracebacks(stalled)
            self._stalled = True
            cut_stalled(self.scope, self.cancellation, self._stall_timeout, "answer")

    async def _deliver(self, message: Message) -> None:
        """Hand a message to the server, unless nobody is left to read it."""
        # what is sent to a client that has left is dropped here, as a server that tells it by an error would have it.
        # A client that pipelined a second request is told to that one alone, so the pieces go on to the closed
        # connection, which the server logs: it says of no earlier request that its client has gone
        if not (self.dropped or self._stalled or (self._watcher is not None and self._gone.is_set())):
            await self.client_send(message)

    async def receive(self) -> Message:
        """Receive from the client, or a disconnect where it was answered and has nothing more to say."""
        if self.dropped:
            return {"type": "http.disconnect"}
        if self._watcher is not None:
            while True:
                if self._unread:
                    return self._unread.popleft()
                if self._gone.is_set():
                    return {"type": "http.disconnect"}
                self._changed.clear()
                await self._changed.wait()
        message = await self.client_receive()
        if self._to_watch and message["type"] == "http.request" and not message.get("more_body"):
            self._begin_watching()
        elif message["type"] == "http.disconnect":
            self.cancellation.set("client-left")
        return message


#: how much of the body of a GET or a HEAD that declares one is kept for the app, which the routes of the API never read
_BUFFERED_BODY_BYTES = 64 * 1024
#: and in how many messages: a body of one-byte chunks is bounded as well
_BUFFERED_MESSAGES = 64


def _has_no_body(scope: Scope) -> bool:
    """Tell whether a request declares no body: no `Transfer-Encoding`, and a `Content-Length` of nothing or none."""
    for name, value in scope["headers"]:
        if name == b"transfer-encoding" or (name == b"content-length" and value.strip().strip(b"0")):
            return False
    return True


class RequestContextMiddleware:
    """Give each request an id, check its host, hold it to the cap and the timeout, see the module docstring."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap `app`."""
        self.app = app
        #: the requests under `/api` in progress, those whose answer was dropped after the timeout included
        self.in_flight = 0
        #: the rows the answers being built hold, and the requests that wait for room to build theirs
        self.budget = RowBudget()
        #: the requests that went on after their timeout, and the waits for the threads of streams that ended before
        #: them, kept so that the loop does not drop them while they run
        self._abandoned: set[asyncio.Task[Any]] = set()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve a request: id, host check, cap, timeout and the headers of what it used that is deprecated."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # a server's stderr is nobody's to watch: no progress bar, whatever `Settings.progress` says (GH-5212)
        with silenced_for_server():
            await self._serve(scope, receive, send)

    async def _serve(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve an HTTP request."""
        headers = Headers(scope=scope)
        request_id = request_id_from(headers.get(REQUEST_ID_HEADER))
        scope.setdefault("state", {})["request_id"] = request_id
        set_request_id(request_id)
        # a probe addresses the server by an address or a service name of its own, and its route reads no setting the
        # request is held to: it is let through
        path = route_path(scope)
        serving = _Serving() if path not in _PROBE_PATHS else _Serving.unrestricted()
        if refusal := self._refuse_host(scope, headers, serving.allowed_hosts):
            await refusal(scope, receive, send)
            return
        deprecations = begin_deprecations()
        counted = path.startswith(_TIMED_PREFIX)
        cap = serving.max_concurrent if counted else 0
        # a request that waits for rows, to start or to read, does no work: it is no reason to turn a small one away
        if cap and self.in_flight - self.budget.waiting >= cap:
            log.warning(f"Request {request_id} to {scope['path']} refused: {cap} requests are being served.")
            response = problem_response(scope, 503, busy_detail(cap), ProblemKind.SERVER_BUSY)
            await response(scope, receive, send)
            return
        exchange = _Exchange(scope, receive, send, request_id, deprecations)
        if not counted:
            await self.app(scope, exchange.receive, exchange.send)
            return
        from wetterdienst.ui.mcp import is_tool_request  # noqa: PLC0415

        # a tool's request is made in process: its receive says the client has left where the answer is over, and a tool
        # call that its client gave up is the cancellation of the call (`_serve_within`)
        if not is_tool_request(scope):
            exchange.watch()
            exchange.pace(serving.stall_timeout)
            _offer_abort(scope, receive)
        self.in_flight += 1
        await self._serve_within(exchange, serving.timeout)

    async def _serve_within(self, exchange: _Exchange, seconds: float | None) -> None:
        """Serve a request of the API within the timeout (None: for ever), and answer a 504 when the timeout is over.

        The app runs as a task of its own, so that the timeout can answer without cancelling it: a handler in a thread
        cannot be cancelled, and the place of the request is its to give back when it is done. Without a timeout it is
        a task of its own all the same: a cancellation of the request that anyio makes (an MCP client that gave up) is
        not delivered to a handler that awaits its thread until the thread is done, so the work is told to stop from
        here, where it is heard at once.
        """
        from wetterdienst.ui.mcp import is_tool_request  # noqa: PLC0415

        scope = exchange.scope
        if seconds is not None:
            # a handler that holds its answer in one body and may answer in part (`util.cancellation.partial_answers`)
            # stops reading a margin before the 504, with what it has (GH-4676)
            exchange.cancellation.answer_within(seconds)
        # the task copies the context it is made in: the work of the request, in the threads it starts, sees the
        # cancellation of this request and of no other
        ticket = RowTicket(self.budget, exchange.cancellation)
        with cancellable(exchange.cancellation), ticketed(ticket):
            task = asyncio.ensure_future(self._run_app(exchange))
        waiter = asyncio.ensure_future(exchange.started.wait())
        task.add_done_callback(lambda finished: self._finished(finished, exchange, ticket))
        try:
            await asyncio.wait({task, waiter}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
            if (
                seconds is not None
                and not task.done()
                and not exchange.started.is_set()
                and not exchange.cancellation.is_set()
            ):
                # the timeout is over: the answer below is no response to hold to it. (A client that has left is told
                # nothing: the work was told to stop when it left, and is waited for below)
                exchange.dropped = True
                exchange.stop_watching()
                waits_for = exchange.cancellation.waits_for
                exchange.cancellation.set("timeout")
                self._abandoned.add(task)
                log.warning(f"Request {exchange.request_id} to {scope['path']} timed out after {seconds:g} seconds.")
                detail = timeout_detail(
                    seconds, tool=is_tool_request(scope), point=is_point_route(scope["path"]), waits_for=waits_for
                )
                response = problem_response(scope, 504, detail, ProblemKind.REQUEST_TIMEOUT)
                await response(scope, exchange.client_receive, exchange.client_send)
                return
            # the response has begun: what is left is to send it, held to the stall timeout, and a stream's chunks,
            # which it times itself
            await task
        except asyncio.CancelledError:
            # not `task.cancel()`: a handler in its thread does not hear it, and a task that is cancelled is done for
            # the cap and the budget while its thread works on. The work is told to stop, and the task ends, and
            # gives the place and the rows back, when it has (GH-4936)
            exchange.dropped = True
            exchange.cancellation.set("cancelled")
            if not task.done():
                self._abandoned.add(task)
            raise
        finally:
            waiter.cancel()
            exchange.stop_watching()

    async def _run_app(self, exchange: _Exchange) -> None:
        """Run the app for a request of the API; the end of its work, when its answer was gone, is no failure."""
        try:
            await self.app(exchange.scope, exchange.receive, exchange.send)
        except WorkAbandoned as gone:
            if not exchange.cancellation.is_set():
                # nobody ended this work: it is a defect, not the end of an answer that is gone
                raise
            # the exception crossed the worker future of the thread pool, and its traceback holds the frames of the
            # walk, which hold what it had read: a cycle that only a full collection frees, for every request that
            # timed out. Nothing reads the traceback, so it is cut here, and the context with it
            gone.__traceback__ = None
            gone.__context__ = None
            # the answer was given (the 504) or the client has gone: nothing is left to say, and it is no error
            log.info(
                f"Request {exchange.request_id} to {exchange.scope['path']} stopped its work: "
                f"{exchange.cancellation.reason}."
            )

    def _finished(self, task: asyncio.Task[None], exchange: _Exchange, ticket: RowTicket) -> None:
        """Give the slot and the rows back when the work of the request is done, and say why one that is not read fails.

        Only here, whatever ended the request for its client: the thread that did its work is done, so the cap and the
        budget count what the server holds. A stream that ended before the thread of its chunk did (the timeout of the
        chunk, a client that left) leaves it in `scope["state"]`, and they are given back when it has ended (GH-4962).
        """
        if working := exchange.scope.get("state", {}).pop(RUNNING_WORK, None):
            waiting = asyncio.ensure_future(asyncio.wait(working))
            self._abandoned.add(waiting)
            waiting.add_done_callback(self._abandoned.discard)
            waiting.add_done_callback(lambda _: self._give_back(ticket))
        else:
            self._give_back(ticket)
        self._abandoned.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None and exchange.cancellation.reason in _GIVEN_UP:
            log.warning(
                f"Request {exchange.request_id} to {exchange.scope['path']} failed after its answer was given up "
                f"({exchange.cancellation.reason}): {type(error).__name__}."
            )

    def _give_back(self, ticket: RowTicket) -> None:
        self.in_flight -= 1
        ticket.release()

    @staticmethod
    def _refuse_host(scope: Scope, headers: Headers, allowed: tuple[str, ...]) -> Response | None:
        """Answer a request whose `Host` is not allowed with a 400; the MCP endpoint's `Origin` is `OriginChecked`'s."""
        from wetterdienst.ui.mcp import is_tool_request  # noqa: PLC0415

        # a tool's request to the REST app is made in process, with a Host of its own, and no client can mark one
        if not allowed or is_tool_request(scope):
            return None
        host = host_of_header(headers.get("host"))
        if not is_allowed(host, allowed):
            return problem_response(scope, 400, host_detail(host), ProblemKind.HOST_NOT_ALLOWED)
        return None


def _offer_abort(scope: Scope, receive: Receive) -> None:
    """Give a stream or a large answer the way to drop the connection of a client that takes nothing (`cut_stalled`).

    ASGI has no message for it. uvicorn's `receive` is a method of its request cycle, which has the transport: closing
    that would wait for what is buffered to be sent, which is what a client that takes nothing never lets happen.
    Another server, or a layer around the app that wraps `receive`, offers none: the response then ends unfinished,
    and the connection is the server's to close.
    """
    transport = getattr(getattr(receive, "__self__", None), "transport", None)
    if abort := getattr(transport, "abort", None):
        scope["state"][ABORT_CONNECTION] = abort


class OriginChecked:
    """The endpoint of a route of the MCP transport, which refuses a request whose `Origin` is not allowed (GH-4927).

    The check is the route's own and not a comparison of the path in front of the router: a request reaches the
    transport only through a route, so no spelling of the path that the router takes for the route's gets there
    unchecked (`/mcp%0A` before Starlette 1.11.1, whose patterns ended in `$`; a path under a `root_path`; whatever a
    later release of the router lets through), and none that it does not take is a request to the transport at all.
    A request without an `Origin` is no page of another site and passes, as one whose `Origin` names an allowed host.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap `app`, the endpoint of the route."""
        # `Any`: the endpoint is the `AnnounceSessionId` of the transport, whose `session_manager` is read through this
        self.app: Any = app

    @property
    def session_manager(self) -> Any:  # noqa: ANN401
        """The session manager of the endpoint of the transport, which the app's lifespan starts and a test reads."""
        return self.app.session_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the request, or answer it with a 400 problem of the kind `origin-not-allowed`."""
        if scope["type"] == "http":
            origin = Headers(scope=scope).get("origin")
            allowed = _Serving().allowed_hosts
            if origin is not None and allowed and not is_allowed(host_of_origin(origin), allowed):
                response = problem_response(scope, 400, origin_detail(), ProblemKind.ORIGIN_NOT_ALLOWED)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _add_headers(message: Message, request_id: str, deprecation: dict[str, str]) -> None:
    """Add the request id, `nosniff` and the deprecation headers to the start of a response, keeping those it has."""
    headers = MutableHeaders(scope=message)
    if CONTENT_TYPE_OPTIONS_HEADER not in headers:
        headers[CONTENT_TYPE_OPTIONS_HEADER] = NOSNIFF
    if REQUEST_ID_HEADER not in headers:
        headers[REQUEST_ID_HEADER] = request_id
    for name, value in deprecation.items():
        if name == "Link":
            # beside the licence's, not instead of it
            headers.append(name, value)
        else:
            headers[name] = value
