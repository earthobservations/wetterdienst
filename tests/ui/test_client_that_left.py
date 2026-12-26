# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A client that leaves at any time ends the work of its request, and its place and rows come back with it (GH-4936).

The middleware hears the client leave for the whole of a request under `/api` (`_Exchange.watch`) and sets the
`Cancellation` of the request; the walk ends at its next check, and the slot of the cap and the rows of the budget are
given back when the thread of the work is done, never before.

Offline: a real `uvicorn` on the loopback interface (a socket that is closed is how a client leaves), the slow provider
of `test_work_stops_at_timeout` (a station "is slow" by waiting for the event of a test, never for a time), and the
middleware driven by hand where a message of the server has to be told exactly.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import socket
import threading
import time
import weakref
from typing import TYPE_CHECKING, Any, Self
from urllib.parse import urlencode

import pytest
import uvicorn

from tests.ui.test_operations import _HANG, _until
from tests.ui.test_row_budget import _middleware
from tests.ui.test_work_stops_at_timeout import STATIONS, SlowProvider, _params, slow, time_out_at, time_out_when  # noqa: F401
from wetterdienst.ui import restapi, streaming
from wetterdienst.ui.middleware import RequestContextMiddleware, _Exchange
from wetterdienst.ui.row_budget import RowTicket

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from starlette.requests import Request
    from starlette.types import Message

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    for name in list(__import__("os").environ):
        if name.startswith("WD_"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def live_port() -> Iterator[int]:
    """Serve the app with uvicorn on a port of the loopback interface, and give the port."""
    # no logging configuration of uvicorn's own, which keeps its loggers from the root logger that a test reads
    config = uvicorn.Config(restapi.app, host="127.0.0.1", port=0, log_level="warning", log_config=None, lifespan="off")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + _HANG
    while not server.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.005)
    try:
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(_HANG)


def _wait(condition: Callable[[], bool], what: str) -> None:
    """Wait for a condition of the server, which takes as long as the runner needs: the deadline is for a hang only."""
    deadline = time.monotonic() + _HANG
    while not condition():
        assert time.monotonic() < deadline, f"no {what} within {_HANG} seconds"
        time.sleep(0.005)


class _Connection:
    """A connection that is kept: what is read past one response is the start of the next."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=_HANG)
        self.buffer = b""

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.socket.close()

    def close(self) -> None:
        self.socket.close()

    def send(self, data: bytes) -> None:
        self.socket.sendall(data)

    def get(self, target: str, method: str = "GET") -> None:
        self.send(f"{method} {target} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())

    def _more(self) -> None:
        chunk = self.socket.recv(65536)
        assert chunk, "the connection was closed"
        self.buffer += chunk

    def response(self, *, has_body: bool = True) -> tuple[int, bytes]:
        """Read one response: its status and its body."""
        while b"\r\n\r\n" not in self.buffer:
            self._more()
        head, _, rest = self.buffer.partition(b"\r\n\r\n")
        status = int(head.split(b" ", 2)[1])
        length = 0
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value)
        length = length if has_body else 0
        self.buffer = rest
        while len(self.buffer) < length:
            self._more()
        body, self.buffer = self.buffer[:length], self.buffer[length:]
        return status, body


def _status_of(port: int, target: str) -> int:
    with _Connection(port) as connection:
        connection.get(target)
        return connection.response()[0]


def _target(stations: list[str], **more: str) -> str:
    return "/api/v1/values?" + urlencode(_params(stations, **more))


# --- a client that leaves, over a real connection -----------------------------------------------------------------


def test_a_client_that_leaves_ends_the_work_and_gives_its_place_back_when_it_has_stopped(
    slow: SlowProvider,  # noqa: F811
    live_port: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The reproduction of the issue: a request dropped by its client holds the one place until its work has stopped."""
    monkeypatch.setenv("WD_RESTAPI_MAX_CONCURRENT", "1")
    slow.hold("00001")
    caplog.set_level(logging.INFO)

    leaving = _Connection(live_port)
    leaving.get(_target(STATIONS[:6]))
    assert slow.arrived("00001").wait(_HANG), "the walk did not reach the second station"
    # the one place is taken
    assert _status_of(live_port, "/api/version") == 503

    leaving.close()
    walk = slow.cancellations["00001"]
    assert walk is not None
    _wait(walk.is_set, "the work told to stop")
    assert walk.reason == "client-left"
    # the work is told to stop, but its thread is at the station in hand: the place is not free before it is done
    assert _status_of(live_port, "/api/version") == 503
    assert _middleware().in_flight == 1

    slow.release()
    _wait(lambda: slow.ended == 1, "the walk ended")
    _wait(lambda: _middleware().in_flight == 0, "the place given back")
    assert _status_of(live_port, "/api/version") == 200
    # the station after the one in hand was not read for nobody
    assert slow.snapshot() == STATIONS[:2]
    # and nothing of it is an error: not a 500, not a line of the log
    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []
    assert any("stopped its work: client-left" in record.getMessage() for record in caplog.records)


def test_the_rows_of_a_client_that_left_are_held_until_its_work_is_done(
    slow: SlowProvider,  # noqa: F811
    live_port: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rows of a request that was granted them are the request's until its work is done, whoever ended it."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    # longer than the test: only the client's leaving can tell the work to stop
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "600")
    slow.hold("00001")
    budget = _middleware().budget

    leaving = _Connection(live_port)
    leaving.get(_target(STATIONS[:6], timestamp="2000-01-01/2000-12-31"))
    assert slow.arrived("00001").wait(_HANG)
    assert budget.held == 1000

    leaving.close()
    walk = slow.cancellations["00001"]
    assert walk is not None
    _wait(walk.is_set, "the work told to stop")
    assert walk.reason == "client-left"
    # told to stop, not stopped: the memory is still held, so the budget still counts it
    assert budget.held == 1000

    slow.release()
    _wait(lambda: budget.held == 0, "the rows given back")
    assert slow.snapshot() == STATIONS[:2]


def test_a_stream_whose_client_leaves_ends_its_work_over_a_real_connection(
    slow: SlowProvider,  # noqa: F811
    live_port: int,
) -> None:
    """A stream is heard to the end by the server as well, and its work stops at the station in hand."""
    slow.hold("00002")
    slow.outside_window(*STATIONS[2:6])

    leaving = _Connection(live_port)
    leaving.get(_target(STATIONS[:6], format="ndjson"))
    assert slow.arrived("00002").wait(_HANG)
    leaving.close()
    walk = slow.cancellations["00002"]
    assert walk is not None
    _wait(walk.is_set, "the work told to stop")
    slow.release()
    _wait(lambda: slow.ended == 1, "the walk ended")
    _wait(lambda: _middleware().in_flight == 0, "the place given back")

    assert slow.snapshot() == STATIONS[:3]


def test_listening_for_the_client_takes_no_message_of_a_connection_that_stays(live_port: int) -> None:
    """Keep-alive, pipelining and HEAD: the requests of a connection are all answered, in order."""
    with _Connection(live_port) as connection:
        for _ in range(3):
            connection.get("/api/version")
            assert connection.response()[0] == 200
        # three requests in one packet, answered one after the other
        connection.send(
            (f"GET /api/version HTTP/1.1\r\nHost: 127.0.0.1:{live_port}\r\n\r\n" * 3).encode(),
        )
        assert [connection.response()[0] for _ in range(3)] == [200, 200, 200]
        # a probe by HEAD, then a request under `/api` on the same connection
        connection.get("/health", method="HEAD")
        assert connection.response(has_body=False)[0] == 200
        connection.get("/api/version")
        assert connection.response()[0] == 200


def test_a_pipelined_request_behind_a_slow_one_is_answered_after_it(
    slow: SlowProvider,  # noqa: F811
    live_port: int,
) -> None:
    """The request behind one whose work runs is read by the server when the first is answered, not by the listener."""
    slow.hold("00001")
    with _Connection(live_port) as connection:
        connection.get(_target(STATIONS[:2]))
        connection.get("/api/version")
        assert slow.arrived("00001").wait(_HANG)
        slow.release()
        first, _ = connection.response()
        second, body = connection.response()
    assert (first, second) == (200, 200)
    assert b"version" in body.lower()


# --- the messages of the server, told exactly ---------------------------------------------------------------------


def _scope(path: str = "/api/echo", method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None) -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"testserver"), *(headers or [])],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }


class _Client:
    """A client that sends the messages it is given, and then waits to leave."""

    def __init__(self, messages: list[Message]) -> None:
        self.messages = list(messages)
        self.left = asyncio.Event()
        self.asked = 0
        self.sent: list[Message] = []
        #: a client that has left makes a send fail, as a server that tells it by an error does
        self.fail_sends_after_leaving = True

    async def receive(self) -> Message:
        self.asked += 1
        if self.messages:
            return self.messages.pop(0)
        await self.left.wait()
        return {"type": "http.disconnect"}

    async def send(self, message: Message) -> None:
        if self.left.is_set() and self.fail_sends_after_leaving:
            msg = "the client is gone"
            raise OSError(msg)
        self.sent.append(message)


def _middleware_around(app: Any) -> RequestContextMiddleware:  # noqa: ANN401
    return RequestContextMiddleware(app)


def test_the_body_of_a_request_reaches_the_app_whole_and_the_disconnect_only_when_it_comes() -> None:
    """The body is read by the app as the server sends it; what is asked for after it is the disconnect, in its time."""
    from starlette.applications import Starlette  # noqa: PLC0415
    from starlette.responses import PlainTextResponse  # noqa: PLC0415
    from starlette.routing import Route  # noqa: PLC0415

    from wetterdienst.util.cancellation import current  # noqa: PLC0415

    seen: dict[str, Any] = {}
    read_the_body = asyncio.Event()

    async def echo(request: Request) -> PlainTextResponse:
        seen["body"] = await request.body()
        seen["disconnected_after_body"] = await request.is_disconnected()
        seen["cancellation"] = current()
        read_the_body.set()
        # the app waits for the client to leave through its own receive, as a stream does
        while not await request.is_disconnected():  # noqa: ASYNC110
            await asyncio.sleep(0.005)
        seen["cancelled_when_it_heard"] = current().is_set()
        return PlainTextResponse("done")

    client = _Client(
        [
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"cd", "more_body": False},
        ]
    )
    client.fail_sends_after_leaving = False
    middleware = _middleware_around(Starlette(routes=[Route("/api/echo", echo, methods=["POST"])]))

    async def run() -> None:
        serving = asyncio.ensure_future(
            middleware(_scope(method="POST", headers=[(b"content-length", b"4")]), client.receive, client.send)
        )
        await asyncio.wait_for(read_the_body.wait(), _HANG)
        assert seen["body"] == b"abcd"
        assert seen["disconnected_after_body"] is False
        assert not seen["cancellation"].is_set()
        client.left.set()
        await asyncio.wait_for(serving, _HANG)

    asyncio.run(run())

    assert seen["cancelled_when_it_heard"] is True
    assert seen["cancellation"].reason == "client-left"
    assert middleware.in_flight == 0


def test_the_empty_body_of_a_request_with_none_is_still_there_for_an_app_that_asks_for_it() -> None:
    """The listener reads the empty message of a GET before the app asks; the app is given it all the same."""
    messages: list[Message] = []
    cancelled: list[bool] = []

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        messages.append(await receive())
        messages.append(await receive())
        cancelled.append(bool(__import__("wetterdienst.util.cancellation", fromlist=["current"]).current().is_set()))
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    client = _Client([{"type": "http.request", "body": b"", "more_body": False}])
    middleware = _middleware_around(app)

    async def run() -> None:
        serving = asyncio.ensure_future(middleware(_scope(), client.receive, client.send))
        await _until(lambda: client.asked >= 1, "the first message asked for")
        client.left.set()
        await asyncio.wait_for(serving, _HANG)

    asyncio.run(run())

    assert [message["type"] for message in messages] == ["http.request", "http.disconnect"]
    assert cancelled == [True]
    # the response began for a client that was gone: nothing was sent to it, and nothing failed
    assert client.sent == []


def test_a_request_the_server_takes_for_one_without_a_body_is_not_listened_for_before_its_body_is_read() -> None:
    """A request that declares a body is read by the app first: the listener does not take its messages."""
    body: list[bytes] = []

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        while True:
            message = await receive()
            body.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    client = _Client(
        [
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"cd", "more_body": False},
        ]
    )

    async def run() -> None:
        await asyncio.wait_for(
            _middleware_around(app)(
                _scope(method="POST", headers=[(b"transfer-encoding", b"chunked")]), client.receive, client.send
            ),
            _HANG,
        )

    asyncio.run(run())

    assert body == [b"ab", b"cd"]


def test_a_request_that_is_not_for_the_api_is_left_as_it_is() -> None:
    """The index, the probes and the MCP endpoint are read by their own apps: the middleware reads nothing for them."""
    reads: list[str] = []

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        reads.append((await receive())["type"])
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    client = _Client([{"type": "http.request", "body": b"", "more_body": False}])

    asyncio.run(_middleware_around(app)(_scope("/mcp/v1", "POST"), client.receive, client.send))

    assert reads == ["http.request"]
    assert client.asked == 1


# --- a cancelled call, which the MCP endpoint passes on -----------------------------------------------------------


def test_a_tool_that_the_assistant_gave_up_on_holds_its_place_and_rows_until_its_thread_is_done(
    slow: SlowProvider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cancelled call is told to stop at once; its place and its rows are given back when its thread has ended."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "1000")
    slow.hold("00001")
    middleware = _middleware()

    async def call() -> tuple[int, int, int, int]:
        async with Client(build_mcp_server(restapi.app)) as client:
            # given up once the walk is at the second station, where it is held, however long it took to get there
            params = _params(STATIONS[:6], timestamp="2000-01-01/2000-12-31")
            given_up = asyncio.ensure_future(client.call_tool("values", params, raise_on_error=False))
            await _until(slow.arrived("00001").is_set, "the walk at the second station")
            given_up.cancel()
            await asyncio.gather(given_up, return_exceptions=True)
            walk = slow.cancellations.get("00001")
            assert walk is not None
            await _until(walk.is_set, "the work told to stop", 10)
            assert walk.reason == "cancelled"
            while_stopping = (middleware.in_flight, middleware.budget.held)
            slow.release()
            await slow.until_ended()
            await _until(lambda: middleware.in_flight == 0 and middleware.budget.held == 0, "the place and rows back")
            return (*while_stopping, middleware.in_flight, middleware.budget.held)

    in_flight_while, held_while, in_flight_after, held_after = asyncio.run(call())

    assert (in_flight_while, held_while) == (1, 1000)
    assert (in_flight_after, held_after) == (0, 0)
    assert slow.snapshot() == STATIONS[:2]


# --- a retry, which waits a while before it begins ---------------------------------------------------------------


def test_a_retry_of_a_download_is_not_begun_for_a_request_whose_answer_went_meanwhile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The first attempt fails in a way worth asking again, and the client leaves: the second is not made."""
    from aiohttp import ClientConnectionError  # noqa: PLC0415

    from wetterdienst.util import cancellation as cancellation_module  # noqa: PLC0415
    from wetterdienst.util import network  # noqa: PLC0415
    from wetterdienst.util.cancellation import Cancellation, WorkAbandoned  # noqa: PLC0415

    cancel = Cancellation()
    asked: list[str] = []

    class Filesystem:
        def cat_file(self, url: str, **_kwargs: object) -> bytes:
            asked.append(url)
            # the client leaves while this attempt is in flight, and the attempt fails
            cancel.set("client-left")
            msg = "reset"
            raise ClientConnectionError(msg)

    monkeypatch.setattr(network.NetworkFilesystemManager, "get", classmethod(lambda *_a, **_k: Filesystem()))

    with cancellation_module.cancellable(cancel), pytest.raises(WorkAbandoned):
        network.download_file("http://127.0.0.1:1/file.txt", tmp_path / "cache", attempts=3)

    assert asked == ["http://127.0.0.1:1/file.txt"]


def test_a_stream_that_never_looks_at_the_cancellation_is_not_read_on_for_a_client_that_left() -> None:
    """No chunk is asked for after the work was told to stop, whatever the chunks check.

    A server of ASGI 2.4 tells a gone client by an error on the next write, which the middleware drops.
    """
    import contextvars  # noqa: PLC0415

    from starlette.applications import Starlette  # noqa: PLC0415
    from starlette.routing import Route  # noqa: PLC0415

    from wetterdienst.ui.streaming import stream_response  # noqa: PLC0415
    from wetterdienst.util.cancellation import current  # noqa: PLC0415

    pulled: list[int] = []
    at_third, gate = threading.Event(), threading.Event()
    cancellations: list[Any] = []

    def chunks() -> Iterator[bytes]:
        cancellations.append(current())
        for index in range(10_000):
            pulled.append(index)
            if index == 2:
                at_third.set()
                gate.wait(_HANG)
            yield b"x"

    def stream(_request: Any) -> Any:  # noqa: ANN401
        return stream_response(
            chunks(), "text/plain", {}, context=contextvars.copy_context(), timeout=None, on_timeout=lambda: None
        )

    client = _Client([{"type": "http.request", "body": b"", "more_body": False}])
    scope = _scope("/api/stream")
    scope["asgi"] = {"version": "3.0", "spec_version": "2.4"}

    async def run() -> None:
        serving = asyncio.ensure_future(
            _middleware_around(Starlette(routes=[Route("/api/stream", stream)]))(scope, client.receive, client.send)
        )
        await _until(at_third.is_set, "the third chunk")
        client.left.set()
        await _until(lambda: bool(cancellations) and cancellations[0].is_set(), "the work told to stop")
        gate.set()
        await asyncio.wait_for(serving, _HANG)

    try:
        asyncio.run(run())
    finally:
        gate.set()

    assert pulled == [0, 1, 2]


def test_a_get_that_declares_a_body_is_heard_to_leave_all_the_same() -> None:
    """A header is no way to keep a place: the client of a GET with a `Content-Length` is heard, its body kept."""
    from wetterdienst.util.cancellation import current  # noqa: PLC0415

    heard: list[Any] = []
    body: list[bytes] = []
    began = asyncio.Event()

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        heard.append(current())
        began.set()
        # the app never reads, as the routes of the API do not: it works until its work is told to stop
        await _until(current().is_set, "the work told to stop")
        body.append((await receive())["body"])
        await send({"type": "http.response.start", "status": 204, "headers": []})

    client = _Client([{"type": "http.request", "body": b"ab", "more_body": False}])
    client.fail_sends_after_leaving = False

    async def run() -> None:
        scope = _scope(headers=[(b"content-length", b"2")])
        serving = asyncio.ensure_future(_middleware_around(app)(scope, client.receive, client.send))
        await asyncio.wait_for(began.wait(), _HANG)
        client.left.set()
        await asyncio.wait_for(serving, _HANG)

    asyncio.run(run())

    assert heard[0].reason == "client-left"
    # what was read for the app is there when it asks, though it asked after the client had left
    assert body == [b"ab"]


def test_an_app_that_asks_before_the_server_has_a_message_is_given_it_when_it_comes() -> None:
    """The listener takes the first message of the server, and an app that is asking waits for it, not for a leave."""
    received: list[str] = []
    deliver = asyncio.Event()

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        received.append((await receive())["type"])
        await send({"type": "http.response.start", "status": 204, "headers": []})

    client = _Client([{"type": "http.request", "body": b"", "more_body": False}])
    first = client.receive

    async def slow_receive() -> Message:
        if not client.asked:
            await deliver.wait()
        return await first()

    async def run() -> None:
        serving = asyncio.ensure_future(_middleware_around(app)(_scope(), slow_receive, client.send))
        await asyncio.sleep(0.05)
        assert received == []
        deliver.set()
        await asyncio.wait_for(serving, _HANG)

    asyncio.run(run())

    assert received == ["http.request"]


def test_a_request_that_fails_after_its_response_ended_is_no_failure_after_its_answer_was_given_up(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The warning is for a request whose client left, timed out or was cancelled, not for a response that was over."""

    async def failing(_scope: Any, _receive: Any, _send: Any) -> None:  # noqa: ANN401
        msg = "after the response"
        raise ValueError(msg)

    async def run(reason: str) -> None:
        middleware = _middleware_around(failing)
        exchange = _Exchange(_scope(), _Client([]).receive, _Client([]).send, "id", [])
        exchange.cancellation.set(reason)
        task = asyncio.ensure_future(failing(None, None, None))
        await asyncio.wait({task})
        middleware.in_flight = 1
        middleware._finished(task, exchange, RowTicket(middleware.budget, None))  # noqa: SLF001

    caplog.set_level(logging.WARNING)
    asyncio.run(run("response-ended"))
    assert [r for r in caplog.records if "given up" in r.getMessage()] == []
    asyncio.run(run("client-left"))
    assert any("given up (client-left)" in r.getMessage() for r in caplog.records)


def test_a_retry_of_a_download_made_in_a_pool_is_not_begun_for_a_request_whose_answer_went_meanwhile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The threads of `download_files` run in no copy of the context: they are given the cancellation of the request."""
    from aiohttp import ClientConnectionError  # noqa: PLC0415

    from wetterdienst.util import cancellation as cancellation_module  # noqa: PLC0415
    from wetterdienst.util import network  # noqa: PLC0415
    from wetterdienst.util.cancellation import Cancellation, WorkAbandoned  # noqa: PLC0415

    cancel = Cancellation()
    asked: list[str] = []

    class Filesystem:
        def cat_file(self, url: str, **_kwargs: object) -> bytes:
            asked.append(url)
            cancel.set("client-left")
            msg = "reset"
            raise ClientConnectionError(msg)

    monkeypatch.setattr(network.NetworkFilesystemManager, "get", classmethod(lambda *_a, **_k: Filesystem()))

    with cancellation_module.cancellable(cancel), pytest.raises(WorkAbandoned):
        network.download_files(["http://127.0.0.1:1/file.txt"], tmp_path / "cache")

    assert asked == ["http://127.0.0.1:1/file.txt"]


def test_a_retry_of_a_fetch_ahead_and_of_a_listing_is_not_begun_for_a_request_whose_answer_went(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The other places of a retry look at the cancellation too: the thread of a fetch-ahead is given it."""
    from types import SimpleNamespace  # noqa: PLC0415

    from aiohttp import ClientConnectionError  # noqa: PLC0415

    from wetterdienst.metadata.cache import CacheExpiry  # noqa: PLC0415
    from wetterdienst.model.fetch_ahead import FetchAhead, _Fetch  # noqa: PLC0415
    from wetterdienst.util import network  # noqa: PLC0415
    from wetterdienst.util.cancellation import Cancellation, WorkAbandoned  # noqa: PLC0415

    cancel = Cancellation()
    asked: list[str] = []

    class Filesystem:
        def cat_file(self, url: str, **_kwargs: object) -> bytes:
            asked.append(url)
            cancel.set("client-left")
            msg = "reset"
            raise ClientConnectionError(msg)

    monkeypatch.setattr(network.NetworkFilesystemManager, "get", classmethod(lambda *_a, **_k: Filesystem()))
    url = "http://127.0.0.1:1/file.txt"
    # a fetch-ahead thread is in no copy of the context: the walk it belongs to has the cancellation
    ahead = FetchAhead.__new__(FetchAhead)
    ahead._cancellation = cancel  # noqa: SLF001
    ahead._failed = threading.Event()  # noqa: SLF001
    ahead._settings = SimpleNamespace(  # noqa: SLF001
        cache_dir=tmp_path / "cache", fsspec_client_kwargs=None, cache_disable=False, use_certifi=False
    )
    job = _Fetch(urls=[url], ttls={url: CacheExpiry.FIVE_MINUTES}, stop=threading.Event())

    with pytest.raises(WorkAbandoned):
        ahead._fetch(job)  # noqa: SLF001
    assert asked == [url]

    # a listing: the second attempt is not made
    cancel2 = Cancellation()
    attempts: list[int] = []

    def list_once() -> list[str]:
        attempts.append(1)
        cancel2.set("client-left")
        msg = "reset"
        raise ClientConnectionError(msg)

    from wetterdienst.util import cancellation as cancellation_module  # noqa: PLC0415

    with cancellation_module.cancellable(cancel2), pytest.raises(WorkAbandoned):
        network._list_with_retries(list_once, "http://127.0.0.1:1/dir/")  # noqa: SLF001
    assert attempts == [1]


@pytest.mark.parametrize(
    ("sizes", "kept"),
    [
        # a body of one-byte chunks is held to a number of messages, not to a message each
        ([1] * 5000, 64),
        # what fits is kept whole, and what comes after what did not fit is let go: no hole in the middle of the body
        ([60_000, 10_000, 3_000], 60_000),
    ],
)
def test_the_body_of_a_get_is_kept_for_the_app_up_to_a_bound_and_the_rest_is_let_go(
    sizes: list[int], kept: int
) -> None:
    """A GET that declares a body is read for the app, which asks for it late: the memory held is bounded."""
    asked_for: list[bytes] = []
    messages: list[Message] = [
        {"type": "http.request", "body": b"x" * size, "more_body": index < len(sizes) - 1}
        for index, size in enumerate(sizes)
    ]
    client = _Client(messages)
    total = len(messages)
    heard_all = asyncio.Event()

    async def app(_scope: Any, receive: Any, send: Any) -> None:  # noqa: ANN401
        # the server has sent everything before the app asks for the first message
        await heard_all.wait()
        while True:
            message = await receive()
            asked_for.append(message["body"])
            if not message["more_body"]:
                break
        await send({"type": "http.response.start", "status": 204, "headers": []})

    client.fail_sends_after_leaving = False

    async def run() -> None:
        scope = _scope(headers=[(b"content-length", str(sum(sizes)).encode())])
        serving = asyncio.ensure_future(_middleware_around(app)(scope, client.receive, client.send))
        await _until(lambda: client.asked > total, "every message read by the listener")
        heard_all.set()
        await asyncio.wait_for(serving, _HANG)

    asyncio.run(run())

    # a bounded number of messages (the end marker is one more), and what is kept is a prefix of the body
    assert len(asked_for) <= 65
    assert sum(len(body) for body in asked_for) <= kept
    assert asked_for[-1] == b"" or sum(sizes) <= kept


# --- a chunk that arrives after its stream timed out (GH-5046) ----------------------------------------------------


@pytest.mark.parametrize("fmt", ["ndjson", "csv"])
def test_the_walk_of_a_stream_whose_late_chunk_has_rows_is_freed_without_a_collection(
    live_port: int,
    slow: SlowProvider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    *,
    fmt: str,
) -> None:
    """The station in hand has rows, so the walk is left suspended at them; nothing but the response may hold it.

    Over a real server: the loop goes on after the response, so the thread's chunk arrives. `TestClient` closes its
    loop with the response, and leaves the walk to the collector whatever the server does.
    """
    time_out_at(slow, monkeypatch, "00001", module=streaming)
    gc.collect()
    gc.disable()
    try:
        with _Connection(live_port) as connection:
            connection.get(_target(STATIONS[:6], format=fmt, timestamp="2000-01-01/2000-12-31"))
            # to the last chunk (`ndjson` says why it ends) or the cut connection (`csv` cannot)
            while not connection.buffer.endswith(b"0\r\n\r\n"):
                chunk = connection.socket.recv(65536)
                if not chunk:
                    break
                connection.buffer += chunk
        assert slow.ended == 0
        slow.release()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(slow.walk_is_freed, "the walk freed")
        _wait(lambda: slow.ended == 1, "the walk closed")
    finally:
        gc.enable()
    assert slow.snapshot() == STATIONS[:2]


@pytest.mark.parametrize("fmt", ["ndjson", "csv"])
def test_the_walk_of_a_stream_whose_late_station_raises_is_freed_without_a_collection(
    live_port: int,
    slow: SlowProvider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    *,
    fmt: str,
) -> None:
    """The station in hand fails: its exception has the frames of the walk, and nothing may keep it (GH-5068)."""
    time_out_at(slow, monkeypatch, "00001", module=streaming)
    slow.fail("00001")
    gc.collect()
    gc.disable()
    # a captured record keeps the traceback it was logged with, and through it the walk
    logging.disable(logging.CRITICAL)
    try:
        with _Connection(live_port) as connection:
            connection.get(_target(STATIONS[:6], format=fmt, timestamp="2000-01-01/2000-12-31"))
            while not connection.buffer.endswith(b"0\r\n\r\n"):
                chunk = connection.socket.recv(65536)
                if not chunk:
                    break
                connection.buffer += chunk
        assert slow.ended == 0
        slow.release()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(slow.walk_is_freed, "the walk freed")
        _wait(lambda: slow.ended == 1, "the walk closed")
    finally:
        logging.disable(logging.NOTSET)
        gc.enable()
    assert slow.snapshot() == STATIONS[:2]


def test_the_walk_of_a_csv_stream_whose_station_raises_after_its_client_left_is_freed_without_a_collection(
    live_port: int,
    slow: SlowProvider,  # noqa: F811
) -> None:
    """The response is gone when the station fails: its exception may keep nothing either (GH-5068)."""
    slow.hold("00001")
    slow.fail("00001")
    gc.collect()
    gc.disable()
    logging.disable(logging.CRITICAL)
    try:
        with _Connection(live_port) as connection:
            connection.get(_target(STATIONS[:6], format="csv", timestamp="2000-01-01/2000-12-31"))
            assert slow.arrived("00001").wait(_HANG), "the walk did not reach the second station"
        walk = slow.cancellations["00001"]
        assert walk is not None
        _wait(walk.is_set, "the client told to have left")
        slow.release()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(slow.walk_is_freed, "the walk freed")
    finally:
        logging.disable(logging.NOTSET)
        gc.enable()


@pytest.mark.usefixtures("slow")
@pytest.mark.parametrize("spec_version", ["2.3", "2.4"])
def test_the_last_chunk_sent_of_a_csv_stream_that_timed_out_is_freed_without_a_collection(
    live_port: int,
    monkeypatch: pytest.MonkeyPatch,
    spec_version: str,
) -> None:
    """The traceback of the `TimeoutError` holds the frames that had the chunk in hand (GH-5068)."""

    class Chunk(bytearray):
        pass

    held: list[weakref.ref] = []
    reading, release = threading.Event(), threading.Event()

    def chunks(*_args: object, **_kwargs: object) -> Iterator[bytes]:
        chunk = Chunk(b"sent\n")
        held.append(weakref.ref(chunk))
        # Starlette sends `bytes` and `memoryview` only, and a `bytes` cannot be referenced weakly
        yield memoryview(chunk)
        del chunk
        reading.set()
        assert release.wait(_HANG)

    # uvicorn says 2.3; from 2.4 on Starlette makes a `ClientDisconnect` of the `TimeoutError`, an `OSError`
    respond = streaming._EndsItsWork.__call__  # noqa: SLF001

    async def speaking(response: object, scope: dict, receive: object, send: object) -> None:
        scope["asgi"] = {**scope["asgi"], "spec_version": spec_version}
        await respond(response, scope, receive, send)

    monkeypatch.setattr(streaming._EndsItsWork, "__call__", speaking)  # noqa: SLF001
    monkeypatch.setattr(restapi, "csv_stream", chunks)
    time_out_when(monkeypatch, streaming, reading.is_set)
    gc.collect()
    gc.disable()
    logging.disable(logging.CRITICAL)
    try:
        with _Connection(live_port) as connection:
            connection.get(_target(STATIONS[:2], format="csv", timestamp="2000-01-01/2000-12-31"))
            # until the connection is cut
            while chunk := connection.socket.recv(65536):
                connection.buffer += chunk
        release.set()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(lambda: bool(held) and held[0]() is None, "the chunk sent freed")
    finally:
        release.set()
        logging.disable(logging.NOTSET)
        gc.enable()


@pytest.mark.usefixtures("slow")
def test_the_late_chunk_of_a_csv_stream_that_timed_out_is_freed_without_a_collection(
    live_port: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bytes the thread made for nobody go with its end, as the walk does."""

    class Chunk(bytearray):
        pass

    held: list[weakref.ref] = []
    reading, release = threading.Event(), threading.Event()

    def chunks(*_args: object, **_kwargs: object) -> Iterator[bytes]:
        yield b"a\n"
        reading.set()
        assert release.wait(_HANG)
        chunk = Chunk(b"late\n")
        held.append(weakref.ref(chunk))
        yield chunk

    monkeypatch.setattr(restapi, "csv_stream", chunks)
    time_out_when(monkeypatch, streaming, reading.is_set)
    gc.collect()
    gc.disable()
    try:
        with _Connection(live_port) as connection:
            connection.get(_target(STATIONS[:2], format="csv", timestamp="2000-01-01/2000-12-31"))
            # until the connection is cut
            while chunk := connection.socket.recv(65536):
                connection.buffer += chunk
        release.set()
        _wait(lambda: _middleware().in_flight == 0, "the place given back")
        _wait(lambda: bool(held) and held[0]() is None, "the late chunk freed")
    finally:
        release.set()
        gc.enable()
