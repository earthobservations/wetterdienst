# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The usage metrics of the REST API, an add-on a host turns on (`ui/metrics.py`, GH-5103)."""

from __future__ import annotations

import asyncio
import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

pytest.importorskip("fastapi")

from starlette.testclient import TestClient

from wetterdienst import Settings
from wetterdienst.ui import restapi
from wetterdienst.ui.healthcheck import main as healthcheck
from wetterdienst.ui.metrics import PROVIDER_ROUTES, MetricsMiddleware

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

ROOT = Path(__file__).parents[2]
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def fresh_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mount an MCP server of this test's own: the session manager of a mounted one runs once."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    server = build_mcp_server(restapi.app)
    mcp_app = server.http_app(path="/mcp/v1", stateless_http=True)
    routes = [r for r in restapi.app.router.routes if getattr(r, "path", None) not in ("/mcp/v1", "/mcp")]
    monkeypatch.setattr(restapi.app.router, "routes", [*routes, *mcp_app.router.routes])
    monkeypatch.setattr(restapi.app.router, "lifespan_context", mcp_app.router.lifespan_context)
    monkeypatch.setattr(restapi, "_mcp_server", server)


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch, fresh_mcp: None) -> Iterator[tuple[TestClient, Callable[[], str], int]]:  # noqa: ARG001
    """Start the app with the metrics on: a client of the API, a scrape of the metrics and their port."""
    pytest.importorskip("prometheus_client")
    port = _free_port()
    monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", f"127.0.0.1:{port}")

    def scrape() -> str:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
            return response.read().decode()

    with TestClient(restapi.app, base_url="http://localhost") as client:
        yield client, scrape, port


def _series(text: str, name: str) -> dict[str, float]:
    """Give the samples of a metric that counted something, by their labels as the text format writes them."""
    samples = {}
    for line in text.splitlines():
        metric, _, value = line.rpartition(" ")
        # the common series are there at 0 from the start
        if (metric == name or metric.startswith(f"{name}{{")) and (float(value) or "_total" not in name):
            samples[metric.removeprefix(name)] = float(value)
    return samples


def _labels(**labels: str) -> str:
    return "{" + ",".join(f'{key}="{value}"' for key, value in sorted(labels.items())) + "}"


def _call_tool(client: TestClient, name: str, arguments: dict[str, Any]) -> str:
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return client.post("/mcp/v1", json=message, headers=MCP_HEADERS).text


def test_without_the_setting_nothing_is_counted_or_served(fresh_mcp: None) -> None:  # noqa: ARG001
    """A host that does not set the address has no counting and no MCP middleware."""
    with TestClient(restapi.app) as client:
        assert client.get("/api/glossary", params={"limit": 1}).status_code == 200
        app = restapi.app.middleware_stack
        while not isinstance(app, MetricsMiddleware):
            app = app.app
        assert app.metrics is None
        assert not restapi._mcp_server.middleware or all(  # noqa: SLF001
            type(m).__name__ != "CountToolCalls"
            for m in restapi._mcp_server.middleware  # noqa: SLF001
        )


def test_the_server_without_the_setting_imports_no_prometheus_client() -> None:
    """Started and asked without the setting, the server does not import the client, installed or not."""
    code = (
        "import sys\n"
        "from starlette.testclient import TestClient\n"
        "from wetterdienst.ui import restapi\n"
        "with TestClient(restapi.app) as client:\n"
        "    client.get('/health')\n"
        "print('prometheus_client' in sys.modules)\n"
    )
    env = {key: value for key, value in os.environ.items() if key != "WD_RESTAPI_METRICS_LISTEN"}
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env=env)  # noqa: S603
    assert result.stdout.strip() == "False"


@pytest.mark.parametrize("path", ["/metrics", "/api/metrics", "/api/v1/metrics", "/mcp/metrics", "/mcp/v1/metrics"])
def test_no_route_of_the_app_serves_the_metrics(served: tuple[TestClient, Callable[[], str], int], path: str) -> None:
    """The web app passes `/api` and `/mcp` on to the internet, so the numbers are on a port of their own alone."""
    client, _, _ = served
    response = client.get(path)
    assert response.status_code in (404, 405)
    assert "wetterdienst_requests" not in response.text
    assert not any("metrics" in str(getattr(route, "path", "")) for route in restapi.app.router.routes)
    assert not any("metrics" in documented for documented in restapi.app.openapi()["paths"])


def test_the_metrics_port_answers_metrics_alone(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """The container's health probe asks every listening port for `/health`: a 200 here would hide a dead API."""
    _, scrape, port = served
    assert "wetterdienst_requests_in_progress 0.0" in scrape()
    for path in ("/", "/health", "/metrics/x"):
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5)
        assert error.value.code == 404
    assert healthcheck([f"http://127.0.0.1:{port}/health"]) == 1


def _scrape_once_free(scrape: Callable[[], str]) -> str:
    """Scrape as soon as the port has a place again.

    The server frees a connection's place a moment after the client has seen the connection closed, and much later on a
    machine that is busy: it is waited for by the clock, not by a number of tries (GH-5264).
    """
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            return scrape()
        except (OSError, http.client.HTTPException):
            time.sleep(0.1)
    return scrape()


def test_on_the_loopback_interface_a_foreign_host_is_not_answered(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """A page of a DNS name re-pointed at this machine comes with its own name in `Host`."""
    _, _, port = served
    request = urllib.request.Request(f"http://127.0.0.1:{port}/metrics", headers={"Host": "attacker.example"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)  # noqa: S310
    assert error.value.code == 400


def test_the_metrics_port_cuts_a_slow_client_and_takes_few_at_once(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    request: pytest.FixtureRequest,
) -> None:
    """A client that sends nothing does not keep a thread for good, nor do many of them."""
    from wetterdienst.ui import metrics  # noqa: PLC0415

    monkeypatch.setattr(metrics, "_CONNECTIONS", 2)
    monkeypatch.setattr(metrics, "_DEADLINE", 1.0)
    _, scrape, port = request.getfixturevalue("served")

    def closed(connection: socket.socket) -> bool:
        # an end of the stream or a reset, by the platform
        try:
            return connection.recv(1) == b""
        except ConnectionError:
            return True

    held = [socket.create_connection(("127.0.0.1", port), timeout=5) for _ in range(2)]
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as refused:
            assert closed(refused)
        for connection in held:
            connection.sendall(b"GET /metr")
            assert closed(connection)
    finally:
        for connection in held:
            connection.close()
    assert "wetterdienst_requests_in_progress" in _scrape_once_free(scrape)
    assert "127.0.0.1" not in capfd.readouterr().err


@pytest.mark.parametrize("failing", ["the thread of the connection", "the thread of its deadline"])
def test_a_thread_that_cannot_be_started_does_not_use_up_the_metrics_port(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    failing: str,
) -> None:
    """A server at its limit of threads for a moment would else close every scrape from then on."""
    import threading  # noqa: PLC0415

    from wetterdienst.ui import metrics  # noqa: PLC0415

    monkeypatch.setattr(metrics, "_CONNECTIONS", 1)
    _, scrape, _ = request.getfixturevalue("served")
    start = threading.Thread.start
    failures = []

    def start_but_once(thread: threading.Thread) -> None:
        deadline = isinstance(thread, threading.Timer)
        target = getattr(thread, "_target", None)
        connection = getattr(target, "__name__", "") == "process_request_thread"
        if not failures and (deadline if "deadline" in failing else connection):
            failures.append(thread)
            msg = "can't start new thread"
            raise RuntimeError(msg)
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", start_but_once)
    with pytest.raises((OSError, http.client.HTTPException)):
        scrape()
    assert failures
    assert "wetterdienst_requests_in_progress" in _scrape_once_free(scrape)


def test_a_scraper_that_resets_leaves_no_address_in_the_log(
    served: tuple[TestClient, Callable[[], str], int], capfd: pytest.CaptureFixture[str]
) -> None:
    """`socketserver` prints the address of a client whose request failed."""
    import struct  # noqa: PLC0415

    _, scrape, port = served
    for _ in range(20):
        # with all places still taken the port closes a connection at once, and that reset can reach this side before
        # the connection is set up or anything is sent (GH-5264): the log is what this test is about
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            connection.sendall(b"GET /metrics HTTP/1.1\r\n")
    time.sleep(0.2)
    _scrape_once_free(scrape)
    assert "Exception occurred" not in capfd.readouterr().err


def test_the_command_refuses_the_port_of_the_api_for_the_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    """IPv4 and IPv6 can both hold one port, and the API's clients of one would reach the metrics."""
    monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", "0.0.0.0:7890")
    with pytest.raises(SystemExit) as exit_:
        restapi.start_service("[::]:7890")
    assert exit_.value.code == 1


def test_requests_are_counted_by_route_method_status_and_problem(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """The alias counts as the versioned route, an unknown path and method as `other`."""
    client, scrape, _ = served
    client.get("/api/glossary", params={"limit": 1})
    client.get("/api/v1/glossary", params={"limit": 1})
    client.get("/api/glossary", params={"limit": "x"})
    client.post("/api/glossary")
    client.request("BREW", "/api/glossary")
    client.get("/nothing/here")

    text = scrape()
    route = "/api/v1/glossary"
    assert _series(text, "wetterdienst_requests_total") == {
        _labels(method="GET", problem="none", route=route, status="200"): 2,
        _labels(method="GET", problem="invalid-parameters", route=route, status="422"): 1,
        _labels(method="POST", problem="method-not-allowed", route=route, status="405"): 1,
        _labels(method="other", problem="method-not-allowed", route=route, status="405"): 1,
        _labels(method="GET", problem="not-found", route="other", status="404"): 1,
    }
    assert _series(text, "wetterdienst_request_duration_seconds_count") == {
        _labels(route=route): 5,
        _labels(route="other"): 1,
    }


def test_the_common_series_are_there_from_the_start(served: tuple[TestClient, Callable[[], str], int]) -> None:
    """Prometheus' `increase` misses the first count of a series it has not seen at 0."""
    _, scrape, _ = served
    text = scrape()
    for line in (
        'wetterdienst_requests_total{method="GET",problem="none",route="/api/v1/values",status="200"} 0.0',
        'wetterdienst_requests_total{method="GET",problem="server-busy",route="/api/v1/values",status="503"} 0.0',
        'wetterdienst_requests_total{method="POST",problem="none",route="/mcp/v1",status="200"} 0.0',
        'wetterdienst_tool_calls_total{problem="internal-error",status="500",tool="values"} 0.0',
        'wetterdienst_tool_calls_total{problem="none",status="200",tool="values"} 0.0',
        'wetterdienst_provider_requests_total{network="observation",provider="dwd",surface="mcp"} 0.0',
    ):
        assert line in text


def test_provider_and_network_are_those_of_the_registry_or_one_value(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """A name the registry lacks is `other`, a request that names none `none`."""
    client, scrape, _ = served
    for params in (
        {"provider": "dwd", "network": "observation"},
        {"provider": " DWD ", "network": "Observation"},
        {"provider": "dwd", "network": "nope"},
        {"provider": "nope", "network": "observation"},
        {},
    ):
        client.get("/api/coverage", params=params)
    # not a route that takes a provider: what it is sent is not read
    client.get("/api/glossary", params={"provider": "dwd", "limit": 1})

    assert _series(scrape(), "wetterdienst_provider_requests_total") == {
        _labels(network="observation", provider="dwd", surface="rest"): 2,
        _labels(network="other", provider="dwd", surface="rest"): 1,
        _labels(network="other", provider="other", surface="rest"): 1,
        _labels(network="none", provider="none", surface="rest"): 1,
    }


def test_the_routes_that_count_a_provider_are_those_that_take_one() -> None:
    """`PROVIDER_ROUTES` is held to the OpenAPI document."""
    takes = {
        path
        for path, operations in restapi.app.openapi()["paths"].items()
        if any(p["name"] == "provider" for p in operations.get("get", {}).get("parameters", []))
    }
    assert takes == PROVIDER_ROUTES


def test_a_caller_cannot_make_series_or_put_its_own_text_in_one(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """Every label is from a fixed set: after one request of each shape, random names add no series."""
    client, scrape, _ = served
    sent: list[str] = []

    def shapes() -> None:
        word = f"zz{uuid.uuid4().hex}"
        sent.append(word)
        headers = {"User-Agent": word, "X-Request-ID": word, "X-Forwarded-For": "203.0.113.7", "Referer": word}
        client.get(f"/api/{word}", headers=headers)
        client.get(f"/{word}?{word}={word}", headers=headers)
        client.request(word.upper(), "/api/glossary", headers=headers)
        client.get("/api/coverage", params={"provider": word, "network": word}, headers=headers)
        client.get("/api/coverage", params={"provider": "dwd", "network": word}, headers=headers)
        client.get(
            "/api/values",
            params={"provider": word, "network": word, "parameters": word, "stations": word, "name": word},
            headers=headers,
        )
        client.get(
            "/api/stations", params={"provider": word, "latitude": "52.5219", "longitude": word}, headers=headers
        )
        client.get("/api/glossary", params={"parameter": word, word: "1"}, headers=headers)
        _call_tool(client, word, {word: word})
        _call_tool(client, "coverage", {"provider": word, "network": word})
        _call_tool(client, "values", {word: word})

    def keys() -> set[str]:
        return {line.rpartition(" ")[0] for line in scrape().splitlines() if not line.startswith("#")}

    shapes()
    before = keys()
    for _ in range(5):
        shapes()
    assert keys() == before
    text = scrape()
    for word in sent:
        assert word not in text.lower()
    for private in ("203.0.113.7", "52.5219", "testclient", "localhost"):
        assert private not in text


def test_a_tool_call_is_counted_once_and_not_as_its_request(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """A call is one tool call, refused or not; its in-process request is no HTTP request of the counts."""
    client, scrape, _ = served
    assert '"isError":true' not in _call_tool(client, "glossary", {"parameter": "temperature_air_mean_2m"})
    _call_tool(client, "coverage", {"provider": "dwd", "network": "observation"})
    _call_tool(client, "coverage", {"provider": "nope", "network": "observation"})
    _call_tool(client, "coverage", {})
    _call_tool(client, "glossary", {"nope": 1})
    _call_tool(client, "nope", {})

    text = scrape()
    assert _series(text, "wetterdienst_tool_calls_total") == {
        _labels(problem="none", status="200", tool="glossary"): 1,
        _labels(problem="none", status="200", tool="coverage"): 1,
        _labels(problem="unknown-network", status="404", tool="coverage"): 1,
        _labels(problem="tool-refused", status="none", tool="coverage"): 1,
        _labels(problem="tool-refused", status="none", tool="glossary"): 1,
        _labels(problem="tool-refused", status="none", tool="other"): 1,
    }
    # the requests are the client's to `/mcp`, none of them the tools' in process
    assert _series(text, "wetterdienst_requests_total") == {
        _labels(method="POST", problem="none", route="/mcp/v1", status="200"): 6
    }
    assert _series(text, "wetterdienst_provider_requests_total") == {
        _labels(network="observation", provider="dwd", surface="mcp"): 1,
        _labels(network="other", provider="other", surface="mcp"): 1,
    }


def test_every_tool_of_the_server_is_told_apart() -> None:
    """A tool that `TOOL_NAMES` lacks would be counted as `other`."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import TOOL_NAMES, build_mcp_server  # noqa: PLC0415

    async def names() -> set[str]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name for tool in await client.list_tools()}

    assert asyncio.run(names()) <= TOOL_NAMES


@pytest.mark.parametrize(
    ("setting", "problem", "status"),
    [
        ({"WD_RESTAPI_MAX_CONCURRENT": "1"}, "server-busy", "503"),
        ({"WD_RESTAPI_ALLOWED_HOSTS": "example.org"}, "host-not-allowed", "400"),
    ],
)
def test_what_the_middleware_refuses_is_counted(
    served: tuple[TestClient, Callable[[], str], int],
    monkeypatch: pytest.MonkeyPatch,
    setting: dict[str, str],
    problem: str,
    status: str,
) -> None:
    """The 503 of the cap and the 400 of the host check, which no route sees."""
    client, scrape, _ = served
    for name, value in setting.items():
        monkeypatch.setenv(name, value)
    if problem == "server-busy":
        context = restapi.app.middleware_stack
        while type(context).__name__ != "RequestContextMiddleware":
            context = context.app
        monkeypatch.setattr(context, "in_flight", 1)
        assert "wetterdienst_requests_in_progress 1.0" in scrape()
    client.get("/api/glossary", params={"limit": 1})

    assert _series(scrape(), "wetterdienst_requests_total") == {
        _labels(method="GET", problem=problem, route="/api/v1/glossary", status=status): 1
    }
    # refused before it is read: what it names is not counted
    client.get("/api/coverage", params={"provider": "dwd", "network": "observation"})
    assert _series(scrape(), "wetterdienst_provider_requests_total") == {}


def test_the_rows_held_are_read_as_scraped(
    served: tuple[TestClient, Callable[[], str], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gauges read the rows budget at the time of the scrape."""
    _, scrape, _ = served
    context = restapi.app.middleware_stack
    while type(context).__name__ != "RequestContextMiddleware":
        context = context.app
    monkeypatch.setattr(context.budget, "_held", 123_456)
    assert _series(scrape(), "wetterdienst_rows_in_flight") == {"": 123_456}
    assert _series(scrape(), "wetterdienst_requests_waiting_for_rows") == {"": 0}


@pytest.mark.parametrize(
    ("seconds", "error", "problem", "status"),
    [(1.0, None, "request-timeout", "504"), (0.0, RuntimeError("boom"), "internal-error", "500")],
)
def test_a_timeout_and_a_defect_are_counted(
    served: tuple[TestClient, Callable[[], str], int],
    monkeypatch: pytest.MonkeyPatch,
    seconds: float,
    error: Exception | None,
    problem: str,
    status: str,
) -> None:
    """The 504 of the request timeout and a 500 of an exception no handler took."""
    import time  # noqa: PLC0415

    _, scrape, _ = served

    def get_glossary(*_: object, **__: object) -> None:
        if error:
            raise error
        time.sleep(seconds + 0.5)
        raise RuntimeError

    monkeypatch.setattr(restapi, "get_glossary", get_glossary)
    if seconds:
        monkeypatch.setenv("WD_RESTAPI_TIMEOUT", str(seconds))
    client = TestClient(restapi.app, base_url="http://localhost", raise_server_exceptions=False)
    assert client.get("/api/glossary").status_code == int(status)

    assert _series(scrape(), "wetterdienst_requests_total") == {
        _labels(method="GET", problem=problem, route="/api/v1/glossary", status=status): 1
    }


def _start_lifespan() -> list[dict[str, Any]]:
    """Start the app's lifespan and shut it down, giving what the app answered."""
    sent: list[dict[str, Any]] = []
    messages = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}]

    async def receive() -> dict[str, Any]:
        return messages.pop(0)

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(restapi.app({"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}}, receive, send))
    return sent


def test_the_setting_without_the_extra_refuses_the_start_with_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
    fresh_mcp: None,  # noqa: ARG001
) -> None:
    """Setting on, extra missing: the start says what to install."""
    monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", "127.0.0.1:1")
    monkeypatch.setitem(sys.modules, "prometheus_client", None)

    (failed,) = _start_lifespan()

    assert failed["type"] == "lifespan.startup.failed"
    assert 'pip install "wetterdienst[metrics]"' in failed["message"]


def test_a_port_that_is_taken_refuses_the_start(
    monkeypatch: pytest.MonkeyPatch,
    fresh_mcp: None,  # noqa: ARG001
) -> None:
    """A second worker process would have numbers of its own behind the one port."""
    pytest.importorskip("prometheus_client")
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", f"127.0.0.1:{taken.getsockname()[1]}")

        (failed,) = _start_lifespan()

    assert failed["type"] == "lifespan.startup.failed"
    assert "run one worker" in failed["message"]


@pytest.mark.parametrize(
    "error",
    [UnicodeError("label empty or too long"), socket.gaierror("Name or service not known"), RuntimeError("boom")],
    ids=lambda error: type(error).__name__,
)
def test_an_address_that_cannot_be_served_refuses_the_start(
    monkeypatch: pytest.MonkeyPatch,
    fresh_mcp: None,  # noqa: ARG001
    error: Exception,
) -> None:
    """Whatever fails: an exception raised out of the lifespan would leave uvicorn serving without one."""
    pytest.importorskip("prometheus_client")

    def look_up(*_: object, **__: object) -> None:
        raise error

    monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", "somewhere:7891")
    monkeypatch.setattr(socket, "getaddrinfo", look_up)

    (failed,) = _start_lifespan()

    assert failed["type"] == "lifespan.startup.failed"
    assert "WD_RESTAPI_METRICS_LISTEN" in failed["message"]


def test_what_the_mcp_transport_refuses_itself_has_a_problem(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """Its errors are no problems of the API, and would else be counted as successes."""
    client, scrape, _ = served
    assert (
        client.post(
            "/mcp/v1", content=b"nonsense", headers=MCP_HEADERS | {"Content-Type": "application/json"}
        ).status_code
        == 400
    )

    assert _series(scrape(), "wetterdienst_requests_total") == {
        _labels(method="POST", problem="request-refused", route="/mcp/v1", status="400"): 1
    }


def test_a_client_that_leaves_before_the_answer_is_counted_as_one(
    served: tuple[TestClient, Callable[[], str], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer is dropped, so there is no status, and it is no success."""
    import time  # noqa: PLC0415

    _, scrape, _ = served

    def get_glossary(*_: object, **__: object) -> list[object]:
        time.sleep(0.5)
        return []

    monkeypatch.setattr(restapi, "get_glossary", get_glossary)
    messages = [{"type": "http.request", "body": b"", "more_body": False}, {"type": "http.disconnect"}]

    async def receive() -> dict[str, Any]:
        return messages.pop(0)

    async def send(_: dict[str, Any]) -> None:
        pytest.fail("nothing is sent to a client that has left")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/glossary",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost")],
    }
    asyncio.run(restapi.app(scope, receive, send))

    assert _series(scrape(), "wetterdienst_requests_total") == {
        _labels(method="GET", problem="client-left", route="/api/v1/glossary", status="none"): 1
    }


def test_the_dashboard_leaves_the_probes_out() -> None:
    """A `/ready` that is polled and fails would else be most of the errors it shows."""
    dashboard = json.loads((ROOT / "docker" / "grafana" / "wetterdienst-dashboard.json").read_text())
    for panel in dashboard["panels"]:
        for target in panel.get("targets", []):
            expression = target["expr"]
            selectors = expression.count("wetterdienst_requests_total") + expression.count("_duration_seconds_bucket{")
            if 'problem="server-busy"' not in expression:
                # a probe is never refused as busy; every other count of requests names them
                assert expression.count('route!~"/health|/ready"') >= selectors, expression


def test_the_bars_of_the_dashboard_start_at_zero() -> None:
    """Left to itself Grafana starts a bar at the smallest value, which then shows none."""
    dashboard = json.loads((ROOT / "docker" / "grafana" / "wetterdienst-dashboard.json").read_text())
    bars = [panel for panel in dashboard["panels"] if panel["type"] in ("barchart", "bargauge")]
    assert bars
    for panel in bars:
        assert panel["fieldConfig"]["defaults"].get("min") == 0, panel["title"]


def test_the_port_is_free_again_after_a_shutdown(
    monkeypatch: pytest.MonkeyPatch,
    fresh_mcp: None,  # noqa: ARG001
) -> None:
    """The port is closed with the app, so that a reload can take it again."""
    pytest.importorskip("prometheus_client")
    port = _free_port()
    monkeypatch.setenv("WD_RESTAPI_METRICS_LISTEN", f"127.0.0.1:{port}")
    with TestClient(restapi.app):
        pass
    with contextlib.closing(socket.socket()) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))


@pytest.mark.parametrize("value", ["9000", "localhost", "127.0.0.1:0", "127.0.0.1:70000", "127.0.0.1:abc"])
def test_an_address_that_is_none_is_refused(value: str) -> None:
    """Only `host:port` with a port a server can be found at."""
    with pytest.raises(ValueError, match="restapi_metrics_listen"):
        Settings(restapi_metrics_listen=value)


@pytest.mark.parametrize("value", [None, "127.0.0.1:7891", "0.0.0.0:7891", "[::1]:7891", "backend:7891"])
def test_an_address_is_taken(value: str | None) -> None:
    """Unset, IPv4, IPv6 and a name."""
    assert Settings(restapi_metrics_listen=value).restapi_metrics_listen == value


def test_no_other_extra_installs_the_add_on_and_every_stage_of_the_image_does() -> None:
    """An extra of its own, in no other; the image has it, off until the setting is set."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    extras = project["optional-dependencies"]
    assert [r for r in extras["metrics"] if r.startswith("prometheus-client")]
    for name, requirements in [("", project["dependencies"]), *extras.items()]:
        if name != "metrics":
            assert not [r for r in requirements if "prometheus" in r or "metrics" in r], name
    syncs = [line for line in (ROOT / "docker" / "Dockerfile").read_text().splitlines() if "--extra restapi" in line]
    assert syncs
    assert all("--extra metrics" in line for line in syncs)
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    dependents = [
        package["name"]
        for package in lock["package"]
        if any(d["name"] == "prometheus-client" for d in package.get("dependencies", []))
    ]
    assert dependents == [], "a dependency of wetterdienst would bring the client with it"


def test_the_grafana_dashboard_asks_for_metrics_that_exist(
    served: tuple[TestClient, Callable[[], str], int],
) -> None:
    """Every metric the dashboard file asks for is one the server serves."""
    import re  # noqa: PLC0415

    client, scrape, _ = served
    client.get("/api/coverage", params={"provider": "dwd", "network": "observation"})
    _call_tool(client, "glossary", {"parameter": "temperature_air_mean_2m"})
    names = {line.partition("{")[0].partition(" ")[0] for line in scrape().splitlines() if not line.startswith("#")}
    dashboard = json.loads((ROOT / "docker" / "grafana" / "wetterdienst-dashboard.json").read_text())
    expressions = [t["expr"] for panel in dashboard["panels"] for t in panel.get("targets", [])]
    assert expressions
    for expression in expressions:
        used = set(re.findall(r"wetterdienst_[a-z_]+", expression))
        assert used
        assert used <= names, expression
