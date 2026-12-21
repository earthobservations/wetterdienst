# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The `Origin` of a request to the MCP endpoint is checked by the route, whatever the spelling of its path (GH-4927).

The check used to compare the path in front of the router with `/mcp` and `/mcp/...`. A router that takes another
spelling for the route (every Starlette before 1.11.1 matched `/mcp%0A`, whose patterns ended in `$`) let a request with
the `Origin` of another site reach the endpoint unchecked. The check is now the outer layer of the endpoint of each
route of the transport, so that what reaches the endpoint has been checked. The same holds for the other comparisons
of a path in the middleware (the cap and the timeout of `/api`, the probes), which are made on the path the router
matches, without the `root_path` of a server that serves the app under a prefix.

Offline. A stand-in takes the place of the transport behind the check, so that what reached it can be told.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Match, Route

from tests.ui.test_mcp_versioning import _INITIALIZE, HEADERS, app  # noqa: F401
from wetterdienst.ui.middleware import OriginChecked, RequestContextMiddleware, route_path

if TYPE_CHECKING:
    from fastapi import FastAPI
    from starlette.types import Receive, Scope, Send

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

FOREIGN = "https://evil.example"

#: the ways a path to `/mcp` and `/mcp/v1` may be written, which the router of Starlette takes for the route or not:
#: the server decodes the path, so an encoded letter or slash is the route's own spelling, a trailing newline is what
#: a pattern that ends in `$` took (and `\Z` does not), a doubled or trailing slash and another case are no route
SPELLINGS = [
    "/mcp",
    "/mcp/v1",
    "/%6Dcp",
    "/mcp%2Fv1",
    "/mcp%0A",
    "/mcp/v1%0A",
    "/mcp%0D%0A",
    "/mcp%20",
    "/mcp/",
    "/mcp/v1/",
    "//mcp",
    "//mcp/v1",
    "/MCP",
    "/mcp%00",
    "/mcp;x",
    "/./mcp",
    "/mcp/../mcp",
]


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(__import__("os").environ):
        if name.startswith("WD_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("WD_RESTAPI_ALLOWED_HOSTS", "testserver")


class Transport:
    """Stands in for the transport behind the check: records the requests that reach it and answers 200."""

    def __init__(self) -> None:
        """Make a stand-in that nothing has reached."""
        self.reached: list[str] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: ARG002
        """Answer 200."""
        self.reached.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
        await send({"type": "http.response.body", "body": b"ok"})


@pytest.fixture
def transport(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Transport:  # noqa: F811
    """Put the stand-in behind the check of every route of the transport."""
    stand_in = Transport()
    routes = [route for route in app.router.routes if getattr(route, "path", "").startswith("/mcp")]
    assert routes
    for route in routes:
        assert isinstance(route.endpoint, OriginChecked)
        monkeypatch.setattr(route.endpoint, "app", stand_in)
    return stand_in


def _post(client: TestClient, path: str, **headers: str) -> int:
    return client.post(path, json=_INITIALIZE, headers={**HEADERS, **headers}).status_code


@pytest.mark.parametrize("path", SPELLINGS)
def test_no_spelling_of_the_path_reaches_the_endpoint_with_the_origin_of_another_site(
    app: FastAPI,  # noqa: F811
    transport: Transport,
    path: str,
) -> None:
    """Whatever the router takes for the route is checked; what it does not take never gets there."""
    with TestClient(app, follow_redirects=False) as client:
        status = _post(client, path, Origin=FOREIGN)

    assert transport.reached == []
    assert status in {400, 404, 405, 307, 308}


@pytest.mark.parametrize("path", ["/mcp", "/mcp/v1", "/%6Dcp", "/mcp%2Fv1"])
def test_the_spellings_the_router_takes_for_the_route_are_checked_by_it(
    app: FastAPI,  # noqa: F811
    transport: Transport,
    path: str,
) -> None:
    """The route is reached by an encoded letter or slash, and its check refuses the foreign origin there."""
    with TestClient(app) as client:
        refused = client.post(path, json=_INITIALIZE, headers={**HEADERS, "Origin": FOREIGN})
        assert refused.status_code == 400
        assert refused.json()["type"] == "urn:wetterdienst:problem:origin-not-allowed"
        assert transport.reached == []
        # without an origin, and with a local one, the same spelling reaches the transport
        assert _post(client, path) == 200
        assert _post(client, path, Origin="http://testserver:4000") == 200
    assert len(transport.reached) == 2


@pytest.mark.parametrize("path", ["/mcp\n", "/mcp/v1\n", "/mcp\r\n", "/mcp "])
def test_a_router_that_matches_a_trailing_character_still_meets_the_check(
    app: FastAPI,  # noqa: F811
    transport: Transport,
    path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The matching of Starlette before 1.11.1, whose patterns ended in `$`, is simulated: the check is still made."""
    from urllib.parse import quote  # noqa: PLC0415

    routes = [route for route in app.router.routes if isinstance(route, Route) and route.path.startswith("/mcp")]
    for route in routes:
        # `$` matches before a trailing newline, as the pattern did; a space and a carriage return are matched too here,
        # which a later bug of the same kind in a router may do
        monkeypatch.setattr(route, "path_regex", re.compile(f"^{re.escape(route.path)}[\\s]*$"))
    target = quote(path)

    with TestClient(app, follow_redirects=False) as client:
        assert _post(client, target) == 200, "the simulated router does not take the spelling for the route"
        assert transport.reached == [path]
        assert _post(client, target, Origin=FOREIGN) == 400
    assert transport.reached == [path]


def test_a_root_path_in_front_of_the_route_is_no_way_around_the_check(
    app: FastAPI,  # noqa: F811
    transport: Transport,
) -> None:
    """A server that serves the app under a prefix puts it in front of the path (`uvicorn --root-path`)."""
    with TestClient(app, root_path="/prefix") as client:
        assert _post(client, "/prefix/mcp/v1", Origin=FOREIGN) == 400
        assert _post(client, "/prefix/mcp", Origin=FOREIGN) == 400
        assert transport.reached == []
        assert _post(client, "/prefix/mcp/v1") == 200
    assert transport.reached == ["/prefix/mcp/v1"]


def test_every_route_of_the_transport_has_the_check(app: FastAPI) -> None:  # noqa: F811
    """Whatever the transport mounts is behind it: a route that is added is checked without being listed here."""
    routes = [route for route in app.router.routes if isinstance(route, Route) and route.path.startswith("/mcp")]
    assert {route.path for route in routes} == {"/mcp", "/mcp/v1"}
    assert all(isinstance(route.endpoint, OriginChecked) for route in routes)


# --- the other comparisons of a path -------------------------------------------------------------------------------


def _scope(path: str, root_path: str = "", host: str = "testserver") -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": root_path,
        "query_string": b"",
        "headers": [(b"host", host.encode())],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }


@pytest.mark.parametrize(
    ("path", "root_path"),
    [
        ("/api/values", ""),
        ("/prefix/api/values", "/prefix"),
        ("/prefix/api/values", "/other"),
        ("/prefixed/api/values", "/prefix"),
        ("/prefix", "/prefix"),
        ("/api/values", "/api"),
    ],
)
def test_the_path_the_middleware_compares_is_the_one_the_router_matches(path: str, root_path: str) -> None:
    """`route_path` is what Starlette's routes match: a route that takes the scope is the route of this path."""
    for pattern in ("/api/values", "/api", "/values", "", "/prefix/api/values"):
        route = Route(pattern or "/", lambda _request: None)
        scope = _scope(path, root_path)
        matched = route.matches(scope)[0] is Match.FULL
        assert matched == (route_path(scope) == (pattern or "/")), (path, root_path, pattern)


@pytest.mark.parametrize("root_path", ["", "/prefix"])
def test_a_request_under_a_prefix_is_counted_for_the_cap_and_the_timeout_like_one_without(root_path: str) -> None:
    """`/prefix/api/values` is a route of the API: it is counted, which the path `/api/` test alone did not see."""
    import asyncio  # noqa: PLC0415

    counted: list[int] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:  # noqa: ARG001
        counted.append(middleware.in_flight)
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = RequestContextMiddleware(inner)

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def send(_message: dict[str, Any]) -> None:
        return None

    asyncio.run(middleware(_scope(f"{root_path}/api/values", root_path), receive, send))

    assert counted == [1]


def test_the_probes_under_a_prefix_are_let_through_as_they_are_without_one() -> None:
    """The probe of a server under a prefix has the address of its own, which the host check would refuse."""
    import asyncio  # noqa: PLC0415

    statuses: list[int] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:  # noqa: ARG001
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = RequestContextMiddleware(inner)

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    for path, root_path in (("/health", ""), ("/prefix/health", "/prefix"), ("/prefix/ready", "/prefix")):
        asyncio.run(middleware(_scope(path, root_path, host="10.0.0.5:7890"), receive, send))
    # a route that is no probe is refused for its host, under a prefix as without
    asyncio.run(middleware(_scope("/prefix/api/values", "/prefix", host="10.0.0.5:7890"), receive, send))

    assert statuses == [204, 204, 204, 400]
