# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Usage metrics of the REST API and the MCP tools for Prometheus, an add-on a host turns on (GH-5103).

Off unless `WD_RESTAPI_METRICS_LISTEN` (`Settings.restapi_metrics_listen`) gives an address, and it needs the
`metrics` extra (`prometheus_client`), which no other extra pulls in and the Docker image installs. Off, `MetricsMiddleware`
passes every request on and this module imports nothing beyond the standard library.

The numbers are served at `/metrics` of **a port of their own**, never by a route of the REST app: what the app serves
under `/api` and `/mcp` is passed on to the internet by the web app.

Every label is taken from a fixed set, whatever a caller sends: a route of the app (`/api/...` is counted as
`/api/v1/...` and `/mcp` as `/mcp/v1`) else `other`; a method of `_METHODS` else `other`; a tool of the MCP server
else `other`; a provider and a network of the registry else `other`, and `none` where the request names none. The
status and the problem's kind are the server's own. No address, user agent, query string, station, coordinate or name
is read into a label.

The numbers are those of one process and start from zero with it. A server of several worker processes cannot be
counted: each would have numbers of its own behind the one port, so the second to start is refused.

Not FastAPI's OpenTelemetry metrics: their attributes hold no problem kind, tool or provider, and an MCP tool's request
is left out of them (GH-2432). They go on as before for a provider the operator sets up.
"""

from __future__ import annotations

import contextlib
import logging
import os
import socket
import sys
import threading
import time
from contextvars import ContextVar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

from wetterdienst.exceptions import MissingDependencyError
from wetterdienst.settings import Settings
from wetterdienst.ui.middleware import RequestContextMiddleware, route_path
from wetterdienst.ui.problems import default_kind
from wetterdienst.util.extras import import_optional
from wetterdienst.util.hosts import (
    host_of_header,
    is_allowed,
    is_loopback,
    loopback_allowed_hosts,
    split_listen_address,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

    from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

#: the problems of a request refused before its query is read
_UNREAD = frozenset({"host-not-allowed", "server-busy"})

#: the methods that are told apart; anything else a caller sends is `other`
_METHODS = frozenset({"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"})

#: the routes whose `provider` and `network` are counted: those that take them (a test holds this to the OpenAPI)
PROVIDER_ROUTES = frozenset(
    f"/api/v1/{name}"
    for name in (
        "auth",
        "coverage",
        "history",
        "interpolate",
        "issues",
        "providers",
        "station-ids",
        "stations",
        "statistics",
        "summarize",
        "values",
    )
)

#: the connections of the metrics port served at once, the seconds each may take, and the pause after a failed accept
_CONNECTIONS = 8
_DEADLINE = 30.0
_ACCEPT_PAUSE = 0.5

#: the failures and refusals of the server itself
_SERVER_FAILURES = (
    ("500", "internal-error"),
    ("502", "upstream-failed"),
    ("503", "server-busy"),
    ("504", "request-timeout"),
)

#: the upper bounds of the duration histograms, in seconds: few, as each is a series of its own for every endpoint
_BUCKETS = (0.1, 0.5, 1.0, 5.0, 15.0, 60.0)

#: what the MCP middleware and the tool's in-process request tell each other about the tool call that is being served
_TOOL_CALL: ContextVar[dict[str, str] | None] = ContextVar("wetterdienst_metrics_tool_call", default=None)


class _Server(ThreadingHTTPServer):
    """The server of the metrics port: a few connections, each for a limited time, and no address in the log."""

    daemon_threads = True
    # on Windows the option lets a second server take the port over, and the first worker's numbers with it
    allow_reuse_address = os.name != "nt"

    def __init__(self, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        self._free = threading.BoundedSemaphore(_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def server_bind(self) -> None:
        # `HTTPServer.server_bind` looks the host's name up, which may take long and is used by nothing here
        TCPServer.server_bind(self)

    def get_request(self) -> tuple[Any, Any]:
        try:
            return super().get_request()
        except OSError:
            # out of file descriptors the connection stays queued, and `serve_forever` would try it again at once,
            # keeping a core busy
            time.sleep(_ACCEPT_PAUSE)
            raise

    def process_request(self, request: Any, client_address: Any) -> None:  # noqa: ANN401
        if not self._free.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            # no thread could be started: the place is free again, or the port would take no more in the end
            self._free.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:  # noqa: ANN401
        # the handler's `timeout` is that of one read: a client that sends a byte now and then would be kept for ever
        deadline = threading.Timer(_DEADLINE, _cut, (request,))
        deadline.daemon = True
        try:
            deadline.start()
            super().process_request_thread(request, client_address)
        except RuntimeError:
            # no thread for the deadline: the connection is not served without one
            self.shutdown_request(request)
            log.warning("A request for the metrics was not served: no thread could be started.")
        finally:
            deadline.cancel()
            self._free.release()

    def handle_error(self, request: Any, client_address: Any) -> None:  # noqa: ANN401, ARG002
        # the default prints the client's address; a scraper that gave up is nothing to report
        error = sys.exception()
        if not isinstance(error, (ConnectionError, TimeoutError)):
            log.warning("A request for the metrics failed: %s", type(error).__name__)


def _cut(connection: socket.socket) -> None:
    with contextlib.suppress(OSError):
        connection.shutdown(socket.SHUT_RDWR)


class Metrics:
    """The counters of one server, in a registry of their own, and the port they are read from."""

    def __init__(
        self,
        *,
        routes: Mapping[str, str],
        tools: Iterable[str],
        networks: Mapping[str, Iterable[str]],
        load: Callable[[], tuple[int, int, int]],
    ) -> None:
        """Count requests to `routes` (path: label), calls of `tools` and `networks` of providers.

        `load` gives the requests in progress, those waiting for rows and the rows held, read when scraped.
        """
        client = import_optional("prometheus_client", "Serving the metrics of the REST API", extra="metrics")
        # without this every counter brings a `_created` series of its own, which doubles the series
        client.disable_created_metrics()
        self.routes = dict(routes)
        self.tools = frozenset(tools)
        self.networks = {provider: frozenset(names) for provider, names in networks.items()}
        self._client = client
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.registry = registry = client.CollectorRegistry()
        self._requests = client.Counter(
            "wetterdienst_requests",
            "HTTP requests, the MCP tools' in-process requests not among them.",
            ("route", "method", "status", "problem"),
            registry=registry,
        )
        self._duration = client.Histogram(
            "wetterdienst_request_duration_seconds",
            "Time from a request to the last byte of its answer.",
            ("route",),
            buckets=_BUCKETS,
            registry=registry,
        )
        self._tool_calls = client.Counter(
            "wetterdienst_tool_calls",
            "MCP tool calls, over HTTP.",
            ("tool", "status", "problem"),
            registry=registry,
        )
        self._tool_duration = client.Histogram(
            "wetterdienst_tool_call_duration_seconds",
            "Time of an MCP tool call.",
            ("tool",),
            buckets=_BUCKETS,
            registry=registry,
        )
        self._providers = client.Counter(
            "wetterdienst_provider_requests",
            "Requests and tool calls that name a provider, by the provider and network of the registry.",
            ("provider", "network", "surface"),
            registry=registry,
        )
        for index, (name, documentation) in enumerate(
            (
                ("wetterdienst_requests_in_progress", "Requests of the API being worked on, tool calls included."),
                ("wetterdienst_requests_waiting_for_rows", "Requests that wait for room in the rows budget."),
                ("wetterdienst_rows_in_flight", "Rows the answers being built hold (WD_RESTAPI_MAX_ROWS_IN_FLIGHT)."),
            )
        ):
            gauge = client.Gauge(name, documentation, registry=registry)
            gauge.set_function(lambda index=index: load()[index])
        self._start_at_zero()

    def _start_at_zero(self) -> None:
        """Show the common series at 0 from the start: Prometheus' `increase` misses the first count of a new one.

        The successes, and the server's own failures and refusals, which the dashboard must not miss after a restart.
        """
        for route in sorted(set(self.routes.values())):
            if route.startswith("/api/"):
                for status, problem in (("200", "none"), *_SERVER_FAILURES):
                    self._requests.labels(route, "GET", status, problem)
            elif route.startswith("/mcp/"):
                self._requests.labels(route, "POST", "200", "none")
        for tool in sorted(self.tools):
            for status, problem in (("200", "none"), *_SERVER_FAILURES):
                self._tool_calls.labels(tool, status, problem)
        for provider, networks in self.networks.items():
            for network in sorted(networks):
                for surface in ("rest", "mcp"):
                    self._providers.labels(provider, network, surface)

    def request(self, *, route: str, method: str, status: str, problem: str, seconds: float) -> None:
        """Count an HTTP request."""
        method = method if method in _METHODS else "other"
        self._requests.labels(route, method, status, problem).inc()
        self._duration.labels(route).observe(seconds)

    def tool_call(self, *, tool: str, status: str, problem: str, seconds: float) -> None:
        """Count an MCP tool call."""
        tool = tool if tool in self.tools else "other"
        self._tool_calls.labels(tool, status, problem).inc()
        self._tool_duration.labels(tool).observe(seconds)

    def provider_request(self, query_string: bytes, *, surface: str) -> None:
        """Count the provider and network a query names, `other` for what the registry does not have."""
        # the last value of a parameter is the one the route reads
        query = dict(parse_qsl(query_string.decode("latin-1")))
        provider = query.get("provider", "").strip().lower()
        network = query.get("network", "").strip().lower()
        names = self.networks.get(provider)
        if not provider:
            provider, network = "none", "none"
        elif names is None:
            provider, network = "other", "other"
        elif network and network not in names:
            network = "other"
        self._providers.labels(provider, network or "none", surface).inc()

    def serve(self, listen: str) -> None:
        """Serve the numbers at `/metrics` of `listen` (`host:port`), in threads of their own."""
        host, port = split_listen_address(listen)
        family, _, _, _, address = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)[0]
        generate, content_type, registry = self._client.generate_latest, self._client.CONTENT_TYPE_LATEST, self.registry
        # on the loopback interface only the loopback names are answered, as the REST API does (GH-3087): a page of
        # a DNS name re-pointed at this machine comes with its own name in `Host`
        allowed = loopback_allowed_hosts(host) if is_loopback(host) else ()

        class Handler(BaseHTTPRequestHandler):
            #: a client that sends nothing is not kept
            timeout = 10

            def do_GET(self) -> None:
                # `/metrics` alone: the container's health probe asks every listening port for `/health`, and a
                # 200 from this one would hide a REST API that no longer answers
                if self.path.split("?", 1)[0] != "/metrics":
                    self.send_error(404)
                    return
                if not is_allowed(host_of_header(self.headers.get("Host")), allowed):
                    self.send_error(400)
                    return
                body = generate(registry)
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002, ANN401
                """Write no line for each scrape."""

        class Server(_Server):
            address_family = family

        self._server = Server((str(address[0]), port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, name="wetterdienst-metrics", daemon=True)
        self._thread.start()
        log.info("Metrics at http://%s/metrics", listen)

    def close(self) -> None:
        """Stop serving and free the port."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class MetricsMiddleware:
    """Count the requests of the app it wraps, where a host turned the metrics on; see the module docstring.

    The outermost middleware of the REST app, so that the refusals and the timeout of `RequestContextMiddleware` are
    counted too. The setting is read as the server starts the app's lifespan: with the lifespan off nothing is counted.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        routes: Callable[[], Mapping[str, str]],
        mcp_server: Callable[[], Any],
    ) -> None:
        """Wrap `app`; `routes` gives each path's label, `mcp_server` the mounted MCP server or None."""
        self.app = app
        self.routes = routes
        self.mcp_server = mcp_server
        self.metrics: Metrics | None = None
        self._counted_mcp_server: Any = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass a request on, counted where the metrics are on."""
        if scope["type"] == "http":
            if (metrics := self.metrics) is None:
                await self.app(scope, receive, send)
            else:
                await self._count(metrics, scope, receive, send)
        elif scope["type"] == "lifespan":
            await self._lifespan(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    async def _lifespan(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            listen = Settings().restapi_metrics_listen
        except Exception:  # noqa: BLE001
            # malformed settings are refused further in, naming the variables
            listen = None
        if not listen:
            await self.app(scope, receive, send)
            return
        try:
            self._start(listen)
        except Exception as error:  # noqa: BLE001
            # whatever it is: an exception raised out of here is taken by uvicorn's default `--lifespan auto` for a
            # lifespan the app does not support, and it would serve with the lifespan of the MCP endpoint never run
            reason = str(error) if isinstance(error, MissingDependencyError) else f"{type(error).__name__}: {error}"
            if isinstance(error, OSError):
                reason = (
                    f"the metrics cannot be served at {listen}: {error.strerror or error}. They are those of one "
                    "process: run one worker, and give each server a port of its own."
                )
            await receive()
            await send(
                {
                    "type": "lifespan.startup.failed",
                    "message": f"Refusing to start, WD_RESTAPI_METRICS_LISTEN is set: {reason}",
                }
            )
            return
        try:
            await self.app(scope, receive, send)
        finally:
            metrics, self.metrics = self.metrics, None
            if metrics is not None:
                metrics.close()

    def _start(self, listen: str) -> None:
        from wetterdienst.api import Wetterdienst  # noqa: PLC0415
        from wetterdienst.ui.mcp import TOOL_NAMES  # noqa: PLC0415

        metrics = Metrics(
            routes=self.routes(),
            tools=TOOL_NAMES,
            networks=Wetterdienst.registry,
            load=self._load,
        )
        server = self.mcp_server()
        if server is not None and server is not self._counted_mcp_server:
            # first, so that a call the server's other middleware refuses is counted as well
            server.middleware.insert(0, _count_tool_calls(self))
            self._counted_mcp_server = server
        # last, so that nothing can fail with the port already taken
        metrics.serve(listen)
        self.metrics = metrics

    def _load(self) -> tuple[int, int, int]:
        """Give the requests in progress, those waiting for rows and the rows held."""
        context = self._request_context()
        if context is None:
            return 0, 0, 0
        return context.in_flight, context.budget.waiting, context.budget.held

    def _request_context(self) -> RequestContextMiddleware | None:
        app: Any = self.app
        while app is not None and not isinstance(app, RequestContextMiddleware):
            app = getattr(app, "app", None)
        return app

    async def _count(self, metrics: Metrics, scope: Scope, receive: Receive, send: Send) -> None:
        from wetterdienst.ui.mcp import is_tool_request  # noqa: PLC0415

        started = time.perf_counter()
        route = metrics.routes.get(route_path(scope), "other")
        status = "none"
        problem = None

        async def counted_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = str(message["status"])
            await send(message)

        try:
            # `receive` is passed on as it is: the middleware inside reads the connection's transport from it
            await self.app(scope, receive, counted_send)
        except BaseException as error:
            # an exception no handler took is answered as the 500 problem outside every middleware; a cancellation
            # answers nothing
            if status == "none":
                if isinstance(error, Exception):
                    status, problem = "500", "internal-error"
                else:
                    problem = "cancelled"
            raise
        finally:
            problem = problem or _problem_of(scope, status)
            tool = is_tool_request(scope)
            # a request refused before it is read is not asked what it names: a busy server does no more work for it
            if route in PROVIDER_ROUTES and problem not in _UNREAD:
                metrics.provider_request(scope.get("query_string", b""), surface="mcp" if tool else "rest")
            if not tool:
                metrics.request(
                    route=route,
                    method=scope["method"],
                    status=status,
                    problem=problem,
                    seconds=time.perf_counter() - started,
                )
            elif (call := _TOOL_CALL.get()) is not None:
                call.update(status=status, problem=problem)


def _problem_of(scope: Scope, status: str) -> str:
    """Name what went wrong with a request that raised nothing: its problem's kind, `none` for a success."""
    if problem := (scope.get("state") or {}).get("problem"):
        return problem
    if status == "none":
        # the answer was dropped: there was no client left to send it to
        return "client-left"
    # the MCP transport answers its own errors, which are no problems of the API
    return default_kind(int(status)).value if int(status) >= 400 else "none"


def _count_tool_calls(owner: MetricsMiddleware) -> Any:  # noqa: ANN401
    """Make the MCP middleware that counts each tool call once, whether or not it reaches the REST app."""
    from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext  # noqa: PLC0415

    class CountToolCalls(Middleware):
        async def on_call_tool(self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]) -> Any:  # noqa: ANN401
            if (metrics := owner.metrics) is None:
                return await call_next(context)
            started = time.perf_counter()
            # `tool-refused`: the call failed before a request to the REST app was made of it
            call: dict[str, str] = {}
            token = _TOOL_CALL.set(call)
            failed = None
            try:
                return await call_next(context)
            except BaseException as error:
                failed = "tool-failed" if isinstance(error, Exception) else "cancelled"
                raise
            finally:
                _TOOL_CALL.reset(token)
                problem = call.get("problem", "none")
                if failed and problem == "none":
                    problem = failed if call else "tool-refused"
                metrics.tool_call(
                    tool=context.message.name,
                    status=call.get("status", "none"),
                    problem=problem,
                    seconds=time.perf_counter() - started,
                )

    return CountToolCalls()


def route_labels(paths: Iterable[str], *, aliases: Mapping[str, str]) -> Iterator[tuple[str, str]]:
    """Give each path and its label: an alias (`/api/...`, `/mcp`) is counted as the path it stands for."""
    for path in paths:
        yield path, path
    yield from aliases.items()
