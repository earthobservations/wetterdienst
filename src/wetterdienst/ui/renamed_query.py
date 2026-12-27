# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Read the query parameters the REST API took before GH-5183 as the ones it takes now, until 1.0.0.

The web app of 0.71.0 sends the old names with every request of the Explorer, and the backend is deployed before the
app, so a refusal would fail the live site. A request that uses one is answered as before (but `/api/settings`, where
one new name serves both estimates, reports an old distance of one of them for both), with the header
`Deprecation`, and a `deprecated-option` warning in the answer's metadata. The command line, the MCP tools and the
library refuse the old names and name the new ones.
"""

from __future__ import annotations

import datetime as dt
import logging
from contextvars import ContextVar
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode

from wetterdienst.metadata.renamed_options import (
    COVERAGE_OPTIONS,
    RENAMED_OPTION_PARAMETERS,
    ROUTES_WITH_COVERAGE,
    SKIP_THRESHOLD_DEFAULT,
)
from wetterdienst.ui.deprecation import Deprecation, mark_deprecated
from wetterdienst.ui.middleware import route_path
from wetterdienst.util.response_warnings import DEPRECATED_OPTION, carry_warnings

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)

DEPRECATION = Deprecation(
    since=dt.date(2026, 12, 27),
    link="https://wetterdienst.eobs.org/docs/usage/settings#renamed-options",
)

#: set for a request whose `skip_empty` says to skip nothing on a server that sets `min_coverage`: no value of the
#: query parameter says that, so the endpoint's options are built with it (`restapi._request_options`)
COVERAGE_OFF: ContextVar[bool] = ContextVar("wetterdienst_coverage_off", default=False)

_TRUE = frozenset({"1", "on", "t", "true", "y", "yes"})
_FALSE = frozenset({"0", "off", "f", "false", "n", "no"})


def _server_min_coverage() -> float | None:
    from wetterdienst.options import resolve_options  # noqa: PLC0415

    try:
        return resolve_options(None).min_coverage
    except ValueError:
        # malformed, which the server refuses to start for
        return None


def _is_share(value: str) -> bool:
    try:
        return 0 < float(value) <= 1
    except ValueError:
        return False


def translate(route: str, pairs: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], list[str], bool]:
    """Write the query of `route` with the new names.

    Gives the new query, a message for each old name read, and whether the request turns off a `min_coverage` of the
    server's. A name given both ways is left as it is, for the route to refuse as a parameter it does not know, and so
    is a `skip_empty` that is no boolean.
    """
    renamed = RENAMED_OPTION_PARAMETERS.get(route, {})
    names = {name for name, _ in pairs}
    messages = []
    new_pairs = []
    # each new name with the old one and the value written as it, as `/api/settings` has two old names for one new:
    # the same value twice is one value, and another is left for the route to refuse
    written: dict[str, tuple[str, str]] = {}
    for name, value in pairs:
        new = renamed.get(name)
        if new is None or new in names:
            new_pairs.append((name, value))
            continue
        first, first_value = written.setdefault(new, (name, value))
        if first != name:
            if value == first_value:
                messages.append(f"{name} was renamed to {new}")
            else:
                new_pairs.append((name, value))
            continue
        messages.append(f"{name} was renamed to {new}")
        new_pairs.append((new, value))
    if route not in ROUTES_WITH_COVERAGE or not names.intersection(COVERAGE_OPTIONS) or "min_coverage" in names:
        return new_pairs, list(dict.fromkeys(messages)), False
    given = dict(pairs)
    skip = given.get("skip_empty")
    if skip is not None and skip.strip().lower() not in _TRUE | _FALSE:
        return new_pairs, list(dict.fromkeys(messages)), False
    threshold = given.get("skip_threshold")
    if threshold is not None and not _is_share(threshold):
        return new_pairs, list(dict.fromkeys(messages)), False
    host = _server_min_coverage()
    skips = host is not None if skip is None else skip.strip().lower() in _TRUE
    new_pairs = [(name, value) for name, value in new_pairs if name not in COVERAGE_OPTIONS]
    used = " and ".join(name for name in COVERAGE_OPTIONS if name in given)
    off = False
    if skips:
        share = given.get("skip_threshold", str(SKIP_THRESHOLD_DEFAULT if host is None else host))
        new_pairs.append(("min_coverage", share))
        messages.append(f"{used}: replaced by min_coverage={share}")
    else:
        off = host is not None
        messages.append(
            f"{used}: replaced by min_coverage, which is left out to skip nothing"
            if host is None
            else f"{used}: this server sets WD_TS_MIN_COVERAGE, which no value of min_coverage switches off"
        )
    return new_pairs, list(dict.fromkeys(messages)), off


class RenamedQueryMiddleware:
    """Rewrite the query of a request that uses a name from before GH-5183 (`translate`)."""

    def __init__(self, app: ASGIApp, prefixes: tuple[str, ...]) -> None:
        """Rewrite the queries of the routes under `prefixes`."""
        self.app = app
        self.prefixes = prefixes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Rewrite the query, then serve the request."""
        if scope["type"] == "http":
            self._translate(scope)
        await self.app(scope, receive, send)

    def _translate(self, scope: Scope) -> None:
        path = route_path(scope)
        route = next((path.removeprefix(f"{prefix}/") for prefix in self.prefixes if path.startswith(f"{prefix}/")), "")
        messages: list[str] = []
        off = False
        query = scope.get("query_string", b"")
        if route in RENAMED_OPTION_PARAMETERS and query:
            pairs = parse_qsl(query.decode("latin-1"), keep_blank_values=True)
            new_pairs, messages, off = translate(route, pairs)
            if messages:
                scope["query_string"] = urlencode(new_pairs).encode("latin-1")
                mark_deprecated(DEPRECATION)
                log.info("Old query parameters on /%s: %s", route, "; ".join(messages))
        # set every time, as a server may answer the next request of a connection in the same context
        COVERAGE_OFF.set(off)
        # one warning for them all, so that they do not push the other warnings out of sight
        message = f"{'; '.join(messages)}; the old names are removed in 1.0.0"
        carry_warnings([{"code": DEPRECATED_OPTION, "message": message}] if messages else [])
