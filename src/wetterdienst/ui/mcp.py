# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""MCP server for wetterdienst, generated from the REST API.

The tools are generated from the REST API's OpenAPI schema (via FastMCP's ``OpenAPIProvider``), so
the MCP transport stays in lockstep with the HTTP API. To make that surface usable by small/cheap
LLM agents -- which otherwise guess parameters and thrash -- this module adds:

- a core ``instructions`` block describing the station -> values workflow, the DWD defaults, the
  parameter syntax and how to read results (so agents don't re-request the same data in different
  formats),
- clean tool names (``values`` instead of ``values_api_values_get``),
- a ``title`` and the annotations (read-only, not destructive, idempotent, open world or not) on every
  tool, which the Claude connectors directory requires and clients use to skip a confirmation (GH-3482),
- the refusal of an argument a tool does not take, which FastMCP would drop,
- shorter tool descriptions (``_TOOL_DESCRIPTIONS``, GH-4319): the REST docstrings repeat the instructions and the
  options' texts, and every session pays for them. The REST app keeps its own,
- shorter parameter descriptions in the input schemas (``_SHORT_DESCRIPTIONS``, GH-4318): the REST descriptions say
  what the schema says already and the server's settings, and every session pays for them. The REST app keeps its own,
- input schemas without the options that make sense on the REST API only: the size and scale of a chart image,
  `pretty` and the chart formats (html, png, jpg, svg, pdf), which a model reading JSON cannot use and which
  cost every session part of its tool list (GH-4318),
- an argument that is an object (``unit_targets``, ``value_limits``, the station distances) sent to the endpoint as the
  JSON text it reads, where FastMCP would send it as one query parameter for each of its keys (GH-3737),
- an answer in a format that is not JSON (csv, ndjson, compact) as content of the tool result: FastMCP answers a text
  without structured content, which the output schema of the tool refuses (GH-3464). No tool offers a chart (GH-4318)
  and a call cannot ask a route for one (GH-4453), so no answer is an image, a pdf or markup: a 2xx of any other
  media type is an error of the tool, never content (GH-4450),
- an error that reads as prose: the REST API answers a tool's request with the text of its problem,
  not the object, so that the tool error does not carry a Python repr (``restapi._problem_response``), and
- exclusion of the non-data endpoints (index, robots, health, ready, version, settings) so the tool
  list stays focused. The settings a data tool used come back in its own answer with
  ``with_metadata``.

The endpoint docstrings become the tool descriptions and the request-model field descriptions
become the parameter descriptions, so those live with the endpoints in ``restapi.py`` / ``core.py``. The tools
carry a shorter text of their own (``_TOOL_DESCRIPTIONS``, GH-4319) and their input schemas a short text for the long
parameter descriptions (``_SHORT_DESCRIPTIONS``); the REST API keeps the full ones.
"""

from __future__ import annotations

import copy
import json
import re
import secrets
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import unquote

from wetterdienst import __version__
from wetterdienst.io.formats import BINARY_FORMATS, COMPACT_MEDIA_TYPE
from wetterdienst.model.plausibility_modes import hard_means

if TYPE_CHECKING:
    from collections.abc import Mapping, MutableMapping
    from typing import Any

    from fastapi import FastAPI
    from fastmcp import FastMCP
    from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
    from fastmcp.server.providers.openapi import (
        OpenAPIProvider,
        OpenAPIResource,
        OpenAPIResourceTemplate,
        OpenAPITool,
    )
    from fastmcp.tools import ToolResult
    from fastmcp.utilities.openapi import HTTPRoute
    from httpx2 import AsyncBaseTransport
    from starlette.types import ASGIApp, Receive, Scope, Send

# Internal ASGI base URL for the in-process httpx2 client that backs the tools.
_ASGI_BASE_URL = "http://wetterdienst.local"

# The ASGI scope key that marks a tool's in-process request to the REST app.
_TOOL_REQUEST_SCOPE_KEY = "wetterdienst.mcp_tool_request"


#: the `format` a call of the `values` tool gets when it gives none (GH-4445). Only a tool's request (`is_tool_request`)
#: is answered in it, in the route of `values`; the tool's schema says so too (`_slim_format`). REST, the command
#: line and Python keep `json`.
VALUES_TOOL_FORMAT = "compact"

#: the same for the `providers` tool (GH-4513): answered in it by a tool's request that gives no `format`, set in the
#: route of `providers`, and the default of the tool's schema (`_slim_format`)
PROVIDERS_TOOL_FORMAT = "compact"

#: the same for the `interpolate` and `summarize` tools (GH-4513): their answer is a series of timestamps at a point, a
#: shape that the compact text holds in a fifth to a tenth of the characters of the JSON
ESTIMATE_TOOL_FORMAT = "compact"

#: the same for the `stations` tool (GH-4513): a table of stations, a row each, which the compact text holds in a
#: half to a quarter of the characters of the JSON, the parameters of the request included
STATIONS_TOOL_FORMAT = "compact"

#: the same for the `coverage` tool (GH-4513): a table of parameters for each dataset, which the compact text holds in
#: a half or less of the characters of the JSON, every name a call copies from it included
COVERAGE_TOOL_FORMAT = "compact"

#: the same for the `statistics` tool (GH-4513): the groups of each parameter are one table with the station in a
#: column, which the compact text holds in about half of the characters of the JSON
STATISTICS_TOOL_FORMAT = "compact"

#: the same for the `history` tool (GH-4622): a table for each section of a station's history, a row for each record,
#: which the compact text holds in a fraction of the characters of the JSON, every date, name and code a call copies
#: from it included
HISTORY_TOOL_FORMAT = "compact"

#: the same for the `station_ids` tool (GH-4622): a table of the stations found, the providers and the networks asked,
#: which the compact text holds in under half of the characters of the JSON, every id and name a call copies included
STATION_IDS_TOOL_FORMAT = "compact"

#: the same for the `alerts` tool (GH-4622): a table of the warnings, whose long texts the compact text holds in a
#: fraction of the characters of the JSON, every event, severity, time, text and area a model reads included
ALERTS_TOOL_FORMAT = "compact"

#: the same for the `kostra` tool (GH-4622): a header and one table of the durations and return periods of a cell, which
#: the compact text holds in a fifth to three quarters of the characters of the JSON, with every depth and its unit
KOSTRA_TOOL_FORMAT = "compact"

#: the same for the `glossary` tool (GH-4622): a table of parameters, a row each, which the compact text holds in a
#: quarter to three fifths fewer characters than the JSON, every name and unit a call copies included
GLOSSARY_TOOL_FORMAT = "compact"

#: the same for the `storm_cells` tool (GH-4622): a table of the cells and one of their tracks, which the compact text
#: holds in a fraction of the characters of the JSON
STORM_CELLS_TOOL_FORMAT = "compact"

#: the same for the `issues` tool (GH-4622): a header and one table of the runs of a forecast network, which the
#: compact text holds in about half of the characters of the JSON, every run a call copies included
ISSUES_TOOL_FORMAT = "compact"

#: the `format` each tool answers a call that gives none; REST, the command line and Python keep `json`
_TOOL_FORMAT_DEFAULTS = {
    "values": VALUES_TOOL_FORMAT,
    "stations": STATIONS_TOOL_FORMAT,
    "statistics": STATISTICS_TOOL_FORMAT,
    "history": HISTORY_TOOL_FORMAT,
    "station_ids": STATION_IDS_TOOL_FORMAT,
    "alerts": ALERTS_TOOL_FORMAT,
    "glossary": GLOSSARY_TOOL_FORMAT,
    "kostra": KOSTRA_TOOL_FORMAT,
    "storm_cells": STORM_CELLS_TOOL_FORMAT,
    "issues": ISSUES_TOOL_FORMAT,
    "coverage": COVERAGE_TOOL_FORMAT,
    "providers": PROVIDERS_TOOL_FORMAT,
    "interpolate": ESTIMATE_TOOL_FORMAT,
    "summarize": ESTIMATE_TOOL_FORMAT,
}


def is_tool_request(scope: MutableMapping[str, Any]) -> bool:
    """Tell whether an ASGI request is an MCP tool's in-process request to the REST app.

    The REST app's fastapi telemetry gives these no server span, no `http.server.*` metrics and no
    exception log of their own (GH-2432): their spans would start a trace of their own, cut off from
    the tool call's, and the metrics would count each tool call twice. A tool called over `/mcp/v1`
    (or its alias `/mcp`) runs in that request's context, and fastapi isolates the telemetry of an excluded
    request, so it records none of the tool request's operation spans, telemetry data or validation failure. The
    middleware of `opentelemetry-instrumentation-fastapi`, where it runs, does not read fastapi's `exclude` and still
    records them.

    A scope key, not the Host header or `server`, tells them apart, because a client sets its own
    Host header, some ASGI servers build `server` from it, and no client can set a scope key.
    """
    return scope.get(_TOOL_REQUEST_SCOPE_KEY) is True


def _mark_tool_requests(app: ASGIApp) -> ASGIApp:
    """Wrap the REST app so each request the tools send it carries the scope key `is_tool_request` checks."""

    async def marked(scope: Scope, receive: Receive, send: Send) -> None:
        from wetterdienst.io.export import HTML_INLINE  # noqa: PLC0415

        scope[_TOOL_REQUEST_SCOPE_KEY] = True
        # a chart as html carries Vega from the CDN, not inline: 1 MB less for an assistant to read (GH-3464).
        # A call cannot ask for html (`_refuse_unknown_arguments`, GH-4318, GH-4453) and the transport answers an error
        # for it (`_carry_bodies_as_json`); the CDN is what a chart that reached the route would cost, the last line
        token = HTML_INLINE.set(False)
        try:
            await app(scope, receive, send)
        finally:
            HTML_INLINE.reset(token)

    return marked


#: the header that names a session in the streamable-HTTP transport (the specification's `MCP-Session-Id`)
SESSION_ID_HEADER = "mcp-session-id"

#: how much of a request body `AnnounceSessionId` reads to see the method: an `initialize` is under 1 KB, so a body
#: past this is no `initialize` for it, and is passed on untouched, with its size left to the SDK's own limit (4 MiB,
#: `RequestBodyLimitMiddleware`), which the wrapper must not defeat by reading a body of any size first
_INSPECTED_BODY_BYTES = 64 * 1024

#: how many messages of a body that bring no bytes (`more_body` and nothing else) `AnnounceSessionId` waits for before
#: it gives up looking: they count toward no cap, and a server may send them without end
_MAX_EMPTY_MESSAGES = 64


def _is_initialize(body: bytes) -> bool:
    """Tell whether a request body is a JSON-RPC `initialize` request: a message with an `id`, or a batch of one.

    A notification named `initialize` (no `id`) is no request, and gets no session.
    """
    # cheap first: most bodies are a `tools/call`, which is not parsed here
    if b"initialize" not in body:
        return False
    from pydantic_core import from_json  # noqa: PLC0415

    try:
        # the SDK's own parser, whose depth is limited: `json.loads` raises a `RecursionError` on a deeply nested body,
        # which would be a 500 where the SDK answers 400
        message = from_json(body)
    except ValueError:
        return False
    messages = message if isinstance(message, list) else [message]
    return any(isinstance(item, dict) and item.get("method") == "initialize" and "id" in item for item in messages)


def _declared_length(scope: Scope) -> int | None:
    """Give the `Content-Length` a request declares, or None where it declares none (a chunked body) or no number."""
    for name, value in scope["headers"]:
        if name.lower() == b"content-length":
            try:
                # a number of thousands of digits is refused by `int` itself
                return int(value) if value.isdigit() else None
            except ValueError:
                return None
    return None


async def _read_start_of_body(receive: Receive) -> tuple[deque[MutableMapping[str, Any]], bytes | None]:
    """Read the start of a body, and give the messages to replay with the body they hold.

    Reads up to `_INSPECTED_BODY_BYTES`, into one buffer, and waits for at most `_MAX_EMPTY_MESSAGES` messages that
    bring nothing, so that neither a body of many small messages nor a stream of empty ones is held or waited for
    without end. The body is None where the start is not all there is within those bounds: the messages then end
    with what was read, and the rest is still to come from `receive`. The messages are the body read as one message
    (the chunks of a body are no part of what an application may rely on), the message that went past the cap as it
    came, and a message that is no part of the body (a disconnect) after it.
    """
    buffer = bytearray()
    more_body = False
    seen_request = False
    empty = 0
    messages: deque[MutableMapping[str, Any]] = deque()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            if seen_request:
                messages.append({"type": "http.request", "body": bytes(buffer), "more_body": more_body})
            messages.append(message)
            return messages, bytes(buffer)
        seen_request = True
        chunk = message.get("body", b"")
        if len(buffer) + len(chunk) > _INSPECTED_BODY_BYTES:
            messages.append({"type": "http.request", "body": bytes(buffer), "more_body": True})
            messages.append(message)
            return messages, None
        buffer.extend(chunk)
        more_body = bool(message.get("more_body", False))
        if not more_body:
            messages.append({"type": "http.request", "body": bytes(buffer), "more_body": False})
            return messages, bytes(buffer)
        if not chunk:
            empty += 1
            if empty > _MAX_EMPTY_MESSAGES:
                messages.append({"type": "http.request", "body": bytes(buffer), "more_body": True})
                return messages, None


class AnnounceSessionId:
    """Answer an `initialize` request with an `Mcp-Session-Id`, and keep nothing (GH-4341).

    The endpoint is stateless (GH-3088): the transport of the SDK makes a new one for each request, without an id, so
    no hook sends one. A client that expects the id of a server it talks to over the streamable-HTTP transport
    (`initialize` is where the specification has a session start) gets a fresh random one here, on an HTTP 2xx answer
    to a JSON-RPC request named `initialize`, and on no other response. That is the status of the answer, not the
    outcome of the call: in SSE mode the SDK answers 200 and then sends an error in the stream for invalid params. The
    server neither stores nor checks the id (it is no credential): a later request is served alike with this id, with
    another, or with none, and no id is unknown (no 404).

    The start of the body is read to see the method, up to `_INSPECTED_BODY_BYTES`, and replayed to the endpoint, so
    that the endpoint reads what the client sent and its own limit on the size of a body holds. A request that is no
    `POST`, one that declares a larger body, and one whose body is no `initialize` pass as they are.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap `app`, the endpoint of the transport."""
        # `Any`: the endpoint is the `StreamableHTTPASGIApp` of FastMCP, whose `session_manager` is read through this
        self.app: Any = app

    @property
    def session_manager(self) -> Any:  # noqa: ANN401
        """The session manager of the wrapped endpoint, which the app's lifespan starts and a test reads."""
        return self.app.session_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve a request, adding the id to the start of the response to a successful `initialize`."""
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        declared = _declared_length(scope)
        if declared is not None and declared > _INSPECTED_BODY_BYTES:
            await self.app(scope, receive, send)
            return
        messages, body = await _read_start_of_body(receive)

        # the messages read first, as they came, then the real `receive`: the SDK's limit sees the rest of a body that
        # went past the cap as it comes
        async def replay() -> MutableMapping[str, Any]:
            return messages.popleft() if messages else await receive()

        if body is None or not _is_initialize(body):
            await self.app(scope, replay, send)
            return

        async def announce(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start" and 200 <= message["status"] < 300:
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != SESSION_ID_HEADER.encode()
                ]
                headers.append((SESSION_ID_HEADER.encode(), secrets.token_urlsafe(16).encode()))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, replay, announce)


INSTRUCTIONS = """\
Weather & climate data from national weather services (Germany's DWD by default, plus NOAA, \
ECCC, Météo-France and more).

## Choosing a tool
For "what was/is the weather at <place>" ALWAYS use `stations` then `values` -- that is the only \
path to measured weather, even for a specific past date ("how was the weather in Kiel on \
26.12.2025": its nearest station, then its `values` for that date). Do NOT reach for `interpolate` or \
`summarize` here.
1. `stations` — find the station id:
     stations(provider="dwd", network="observation", parameters="daily/kl", name="Hamburg Fuhlsbüttel")
   Take its `station_id` (e.g. "01975").
2. `values` — get the measurements for that station:
     values(provider="dwd", network="observation",
            parameters="daily/climate_summary/temperature_air_mean_2m",
            stations="01975", timestamp="2026-07-25")
The same two steps serve a network of any `kind` (`observation`, `forecast`, ...; see `providers`). Without \
a name, give `stations` a point: `latitude`, `longitude` and `rank` (the N nearest) or `distance` (km):
     stations(provider=<provider>, network=<network>, parameters=<parameters>, latitude=<lat>, longitude=<lon>, rank=3)
A provider's `country` is its operator's, NOT the extent of its data: never conclude from it that a network \
cannot serve a place; look at its `kind`, its `extent` and at what `stations` returns near the place.

`interpolate` and `summarize` estimate values for a point *between* stations; both introduce \
inaccuracy and are opt-in. Use them ONLY when the user explicitly asks for an interpolated / \
between-stations estimate, or when `stations` -> `values` genuinely returns no station with data near \
the location. They are not a plain-language "summary".

For counts, sums, means, percentiles (`median`, `p90`), spells (`longest_run`) or N-day totals \
(`window=sum:3d`) per year, month or day use `statistics`; for a record or the hottest days, `values` with \
`sort` and `first`.

Also: `alerts` (DWD warnings; give a point), `kostra` (design rainfall at a point in Germany: depth by duration \
and return period), `station_ids` (for a WMO, WIGOS or ICAO id), \
`history` (a station's *metadata* history, not weather), `glossary` (what a parameter *means* and its unit).

## Conventions
- parameters: "resolution/dataset" (e.g. "daily/kl") for a whole dataset, or \
"resolution/dataset/parameter" (e.g. "daily/climate_summary/temperature_air_mean_2m") for a single \
measurement. Names are snake_case; `coverage(provider="dwd", network="observation", \
datasets="climate_summary")` lists them.
- provider/network: use "dwd"/"observation" for German ground observations. Call `providers` to list \
every provider and its networks with the `extent` of each, each provider's licence and the credit \
line to cite (`attribution`, not `copyright`): use it for "may I reuse this data" and "which providers' networks \
reach a place".
- periods: leave it out (inferred from the `timestamp`) unless the provider splits its record into \
releases (dwd/observation, dwd/derived, dwd/phenology: "recent" is roughly the last 1.5 years).

## Reading results
- All tools but `auth` answer compact: `key: value` header (warnings too), tables, empty cell = null, unit in \
column line. Other `format` only if needed; NEVER re-ask in another format.
- Always give `values` a `timestamp` window and one "resolution/dataset/parameter": a tool answer is \
cut to 40,000 characters (`answer-truncated`, which names the next `timestamp`). Name the hour \
(timestamp="2026-07-25T12") for one reading. A station's latest day is its `end_timestamp` from \
`stations`; null means no end given, not data up to today.
- An empty `values` or `stations` is an answer, not an error (a day with no reading yet, an unmatched name, \
an id the network lacks): do not retry it; widen the `timestamp`, check the spelling, or try \
another station.
"""

# Non-data endpoints that only add noise to an agent's tool list.
_EXCLUDE_PATTERNS = (
    r"^/$",
    r"^/robots\.txt$",
    r"^/health$",
    r"^/ready$",
    r"^/api(/v1)?/version$",
    r"^/api(/v1)?/settings$",
    # map images for a page to draw: nothing an assistant can read, and a frame of them is no answer to a question
    r"^/api(/v1)?/radar/",
)

#: the options the tools no longer take (GH-4318), and what each did, to say what a refused one was. An option is
#: dropped only if no plain-language request needs it or a kept option covers it (`plausibility` covers the modes of the
#: checks, and `value_limits` with `plausibility_limits` need each other). `wigos_id` is not among them:
#: `station_ids` takes
#: it and its description says to pass it; `convert_units` is kept. The value a call
#: may still send is the server's own (`_server_options`)
_UNUSED_OPTIONS = {
    "station_end_tolerance_days": "set how many days after its published end a station still counted for the window",
    "value_limits": "set bounds of your own per parameter for the plausibility check `limits`",
    "plausibility_limits": "set the mode of the plausibility check `limits` (hard nulls a value, soft flags it)",
    "estimate_nearby_radius": "set the distance (km) within which a station's own values were used directly",
    **{
        f"plausibility_{check}": f"set the mode of the plausibility check `{check}` (hard nulls a value, soft flags it)"
        for check in ("elevation", "stuck", "consistency", "source", "step", "relations")
    },
    "plausibility_floor": "set the mode of the plausibility check `floor` (hard sets a value to 0.0, soft flags it)",
}

#: the options of `_UNUSED_OPTIONS` that one tool drops and another keeps: `values` takes the mode of `range`, while
#: `statistics` has `plausibility` alone, which does what its questions need (GH-5379)
_DROPPED_OF_ONE_TOOL = {
    ("statistics", "plausibility_range"): "set the mode of the plausibility check `range` (hard nulls a value, soft "
    "flags it)",
}

#: the query parameters of the REST routes that no tool takes (GH-4318): the size and scale of a chart image, which a
#: model that reads JSON has no use for, and `pretty`, which is whitespace; the two options of `min_coverage`
#: (GH-4471), which models did not use; and the eleven of `_UNUSED_OPTIONS` (GH-4318), which no plain request needs.
#: A call that sends one is let go only where it means nothing (`pretty` at any value, the image options as `null`,
#: the default they had) and only by a tool whose route took it (`_Route.rest_only`); a `width`, `height` or `scale`
#: with a value is refused, since it may mean something else to the model (`height` for `elevation`), and a chart
#: format is refused too (`_CHART_FORMATS`), and so is a skip option or an unused one that is not what the server
#: does. The set is only a list of names to look for: what a tool drops is what its route has of them, and
#: `tests/ui/test_mcp_slim_schemas.py` holds the routes that have them, and what they mean, to a table.
_REST_ONLY_ARGUMENTS = frozenset(
    {
        "pretty",
        "width",
        "height",
        "scale",
        "min_coverage",
        "min_coverage_by",
        # a tool answers one body, which has no lines between the stations (GH-5219)
        "with_progress",
        *_UNUSED_OPTIONS,
        # `ui.core.IGNORED_ESTIMATE_PARAMETERS`, which the routes take and ignore (GH-5191)
        "min_gain_of_value_pairs",
        "num_additional_stations",
    }
)

#: the query parameters of the REST routes that no tool has and none ever had, so that a call that sends one is refused
#: as an argument the tool does not take: a list of hundreds of files is past a tool's budget, and no assistant
#: reproduces an answer from it (GH-4802)
_NEVER_TOOL_ARGUMENTS = frozenset({"with_sources"})

#: what the three size options of a chart image are, to say what a refused one was
_IMAGE_OPTIONS = {
    "width": "the width in pixels",
    "height": "the height in pixels",
    "scale": "the scale factor",
}

#: the options that leave a station out for too few readings (GH-4471) and what each did, to say what a refused one
#: was. The value a call may still send is the server's own (`_server_skip_options`), not a constant
_SKIP_OPTIONS = {
    "min_coverage": "left out the stations whose readings cover less of the window than this share",
    "min_coverage_by": "chose how that share is judged across the parameters: by their min, mean or max",
}

#: the spellings of a boolean that a query parameter takes (pydantic's)
_TRUE_SPELLINGS = frozenset({"1", "on", "t", "true", "y", "yes"})
_FALSE_SPELLINGS = frozenset({"0", "off", "f", "false", "n", "no"})

#: the formats of a rendered chart, which only the REST API answers (GH-4318): a tool answers data
_CHART_FORMATS = ("html", "png", "jpg", "svg", "pdf")

#: the tools whose route draws a chart, which the REST API still does (`tests/ui/test_mcp_slim_schemas.py` holds it to
#: the routes that offer a chart format)
_CHART_TOOLS = frozenset({"stations", "values", "interpolate", "summarize"})

#: the clause of a `format` description that offers a chart, and the sentence that says a server must switch it on,
#: which the tool no longer does
_CHART_CLAUSE = re.compile(r" or a rendered chart \([^)]*\)| Charts are drawn only by a server[^.]*\.")

#: what the `values` tool says of `with_metadata` (GH-4499): one clause, true of both formats. The unit is in each
#: column line already, and the models that were told what it adds in a paragraph passed it in 135 of 205 calls
_VALUES_WITH_METADATA = (
    "Adds each parameter's unit type, unit, aggregation and timestamp position, the settings and what the quality "
    "flags mean (in compact, only those in the answer)."
)

#: the paragraph of the `values` route that says what `with_metadata` adds to the JSON, which the tool leaves out
_WITH_METADATA_PARAGRAPH = re.compile(
    r"\n*With `with_metadata`, `metadata\.parameters` gives .*?state it\.\n?", re.DOTALL
)


@dataclass(frozen=True)
class _ShortDescription:
    """The short description of one option, for the tools that take it with the same long text (GH-4318).

    `tools` are the tools whose REST description of `option` is one text, which `text` replaces in their input
    schemas: a tool whose meaning of the option differs has an entry of its own, or none.
    """

    option: str
    tools: tuple[str, ...]
    #: the first 12 hex characters of the sha256 of the REST text this one was written against, which
    #: `tests/ui/test_mcp_short_descriptions.py` compares with the text of each tool, so that a change to the REST text
    #: is a reason to read the short one again
    of: str
    text: str


def _short(option: str, tools: str, of: str, text: str) -> _ShortDescription:
    """Make an entry; `tools` are the names of the tools, separated by spaces, `of` the fingerprint of the REST text."""
    return _ShortDescription(option, tuple(tools.split()), of, text)


# what the plausibility check that a tool takes the mode of (`range`, the only one) judges, as its REST description
# says (`model/plausibility_modes.py`, `ui/core.py`), and the fingerprint of that description (`_ShortDescription.of`)
_PLAUSIBILITY_CHECKS = {
    "range": ("ef6fceab89b6", "a reading outside the physical range of its parameter"),
}


def _plausibility_description(check: str) -> str:
    """Say what the mode of a check does, as the REST description does and without the server's default.

    What `hard` does is the first clause of `hard_means` (`nulls it`, for `floor` `sets it to 0.0`). What a forecast
    network does with a mode is said once, by `plausibility`.
    """
    hard = hard_means(check).split(" and keeps the number")[0].replace(" the value", " it")
    return f"Mode of the check `{check}` ({_PLAUSIBILITY_CHECKS[check][1]}): `hard` {hard}, `soft` keeps and flags it."


#: what the `timestamp` of the tools that select a window says (GH-4318), in 206 characters in place of the REST
#: text's 373: the forms, that a date covers all it names and a day all its readings, and the time zone
_TIMESTAMP_WINDOW = (
    "ISO 8601 date or range, e.g. '2020-05-01' or '2020-05-01/2020-05-05'. A date covers all it names ('2020-05' is "
    "May; a day is all its readings, not midnight). UTC unless an offset (`+hh:mm` or `Z`) is given."
)

#: the parameter descriptions of the tools' input schemas in place of the REST ones (GH-4318). Every token of a
#: session pays for the schemas, and the REST descriptions say what the schema says already (the enum, the default, the
#: bounds), the reasons and the server's environment variables. A text keeps what a call needs: what the option does,
#: the form of its value, what changes the answer and what is refused. The REST API's own OpenAPI document keeps the
#: full text. `tests/ui/test_mcp_short_descriptions.py` holds each entry to an option the tool has, to the same long
#: text for every tool it names, and to being shorter than it
_SHORT_DESCRIPTIONS: tuple[_ShortDescription, ...] = (
    _ShortDescription(
        "timezone",
        ("statistics",),
        "6ad9b2963eb5",
        "Zone of `filter`, `by`, `sort` and, instead of UTC, of a bare `timestamp`, e.g. `Europe/Berlin`; stamps stay "
        "UTC. Sub-daily only.",
    ),
    _ShortDescription(
        "timezone",
        ("values",),
        "e5ae90bdcbee",
        "Zone of `year`, `month`, `day`, `hour` in `filter`, `sort`, `by` and of a bare `timestamp`, e.g. "
        "`Europe/Berlin`; stamps stay UTC. Sub-daily only.",
    ),
    _ShortDescription(
        "window",
        ("statistics",),
        "18049e383559",
        "Moving window read first: `sum:3d` (amounts), `mean:7d`, `sum:6h`; dated by last step. No `sum` aggregate.",
    ),
    # `provider`, `network` and `parameters` keep their REST texts: with short ones (without "List valid combinations
    # via providers", without "Parameters as ... multiple allowed"), Sonnet wrote the value of `parameters`, the key
    # after `network`, unquoted three times as often (the comparison and the bisection of 2026-11-28/29 on #4318).
    # `parameters` has one change, `_TEXT_OR_LIST`: its sentence is the REST one but for the list in place of
    # "comma-separated", and its type takes a text too (GH-4319). So has `stations`, whose example is a list (GH-4318)
    # The options that select stations by place, name and window (`periods`, `name`, `rank`, `region`, `latitude`,
    # `longitude`, `distance`, `with_metadata`) keep theirs too: with short
    # ones Haiku did the same about twice as often, which their REST texts brought back to main's level (two runs of
    # 185, 2026-11-29 on #4318)
    _short(
        "unit_targets",
        "interpolate summarize values",
        "5083a7125d61",
        "Unit per quantity (a parameter's `unit_type` in `glossary`), e.g. {'speed': 'knots', 'duration': 'minute'}; "
        "one left out keeps its default. A wrong unit's error lists its quantity's units.",
    ),
    # the `timestamp` of the tools that select a window: the REST text says the same in 373 characters, and adds that
    # each end of a range may carry its own offset and that the window of a day, month or year is the UTC one, which
    # the short text leaves out. `stations` keeps what it adds: which stations the window leaves out. The comparison
    # of 2026-11-29 (below) kept the REST text of this option for Haiku; a run of the benchmark against the longer text
    # decides whether this one costs anything (GH-4318)
    _short("timestamp", "interpolate statistics summarize values", "9d9c91027939", _TIMESTAMP_WINDOW),
    _short(
        "timestamp",
        "stations",
        "67b12345995c",
        _TIMESTAMP_WINDOW + " Given, only the stations whose record overlaps it are listed, as for `values`: a station "
        "is left out when it started after the window, or ended before it by more than the buffer, as the end a source "
        "publishes lags a station that is still reporting. A station whose start or end is not published is kept.",
    ),
    _short(
        "convert_units",
        "interpolate summarize values",
        "279cf9c19a1a",
        "Convert values to the unit targets: the defaults, overridden per quantity by `unit_targets`.",
    ),
    _short(
        "humanize",
        "interpolate summarize values",
        "9e4f2fa2a7e1",
        "Human-readable parameter names instead of raw dataset codes.",
    ),
    _short("shape", "values", "79e93ccf67ec", "'long' is one row per value, 'wide' one column per parameter."),
    _short("drop_nulls", "values", "35f3a2b57429", "Drop rows with null values."),
    _short(
        "with_stations",
        "values",
        "000128e5d9d8",
        "Include the metadata of the stations that have rows in the answer, one entry per dataset that has rows. A "
        "queried station with no rows is not listed.",
    ),
    _short(
        "format",
        "values",
        "0ce4775f2a55",
        "`compact` is a text with a header, a table for each station and dataset, a row for each timestamp and the "
        "unit in the column line, about a tenth of the JSON. "
        "One body: a request estimated above the server's row limit (`rows`) is refused. A `csv` carries no unit.",
    ),
    _short(
        "format",
        "interpolate summarize",
        "f14c31dbce6a",
        "`compact` is a text of tables, much smaller than the JSON. A `csv` carries no unit.",
    ),
    _short(
        "format",
        "coverage",
        "94a36eefc378",
        "`compact` is a table for each dataset.",
    ),
    _short(
        "format",
        "issues",
        "27163cc7d77f",
        "`compact` is a table of the runs.",
    ),
    _short(
        "format",
        "history",
        "c692935c31e3",
        "`compact` is a table for each section of the history.",
    ),
    _short(
        "format",
        "providers",
        "d31b649be804",
        "`compact` is a text of tables.",
    ),
    _short(
        "format",
        "statistics",
        "4a2232dfa3ed",
        "`compact` is a text with a table of groups for each parameter, a fraction of the JSON. A `csv` carries no "
        "unit.",
    ),
    _short(
        "format",
        "station_ids",
        "f9a51a2425b4",
        "`compact` is a text of tables, under half the JSON.",
    ),
    _short(
        "format",
        "storm_cells",
        "4fd1992a3745",
        "`compact` is a text of tables.",
    ),
    _short(
        "format",
        "alerts",
        "abf67dcd49ce",
        "`compact` is a table of the warnings, then tables of each warning's areas, parameters and outline.",
    ),
    _short(
        "format",
        "glossary",
        "a60a7a0d34ab",
        "`compact` is a table of the parameters.",
    ),
    _short(
        "format",
        "kostra",
        "695e1d39153a",
        "`compact` is a text of a header and one table, a fifth to three quarters of the JSON.",
    ),
    _short(
        "format",
        "stations",
        "2c68fbf47907",
        "`compact` is a table of the stations, half the JSON or less. One body in every format: a request estimated "
        "above the server's row limit (`rows`) is refused.",
    ),
    _short(
        "plausibility",
        "values",
        "935fff2b6a89",
        "One mode for every plausibility check: `soft` keeps implausible values and flags them (`suspect:<check>` in "
        "`quality_flags`), `hard` nulls them (`floor`: sets them to 0.0) and keeps the number "
        "(`rejected:<check>,raw:<number>`). On a forecast network every check but `floor` and `limits` is soft "
        "whatever its mode. A `plausibility_range` beside it wins for that check.",
    ),
    _short(
        "plausibility",
        "statistics",
        "935fff2b6a89",
        "One mode for every plausibility check: `hard` leaves what a check finds out of the groups, as missing "
        "(`floor`: counts it as 0.0); `soft` counts it as it is. On a forecast network every check but `floor` and "
        "`limits` is soft whatever its mode.",
    ),
    *(
        _short(f"plausibility_{check}", "values", of, _plausibility_description(check))
        for check, (of, _) in _PLAUSIBILITY_CHECKS.items()
    ),
    # `filter` of `values` keeps its REST text: its "No arithmetic: a difference of two parameters can't be filtered"
    # is what a pilot showed a model needs (`tests/model/test_row_selection_names.py`), and a short one saved little
    _short(
        "sort",
        "values",
        "8e2601055454",
        "Order of the answer: columns joined by commas, `-` before one for descending. Columns `value`, `timestamp`, "
        "`year`, `month`, `day`, `hour`, `station_id`, or a requested parameter's name (ranks timestamps). Example: "
        "`-value` (highest first), `month,day`.",
    ),
    _short(
        "max_rows",
        "values",
        "5113ffa5a328",
        "At most this many rows of the whole answer, the first of its order (after `filter`, `sort` and `first`): for "
        "a short answer where many rows tie. A `rows-capped` warning says how many of how many are returned.",
    ),
    _short(
        "elevation",
        "interpolate summarize",
        "2d17e342c0b7",
        "Elevation of the point in metres above sea level. Given, a quantity that falls with height (air "
        "temperature, dew point, station pressure) is brought from each station's altitude to it; a station of unknown "
        "elevation is left out for such a quantity.",
    ),
    _short(
        "estimate_radius",
        "interpolate",
        "a3da30e51853",
        "Maximum station distance in km per parameter, keyed by canonical parameter name, e.g. "
        '{"temperature_air_mean_2m": 60}; overrides that parameter\'s default radius.',
    ),
    _short(
        "estimate_radius",
        "summarize",
        "a3da30e51853",
        "Maximum station distance in km per parameter, keyed by canonical parameter name, e.g. "
        '{"temperature_air_mean_2m": 60}; overrides that parameter\'s default radius.',
    ),
    _short(
        "estimate_radius_smooth",
        "interpolate",
        "69b10b1c90fa",
        "Maximum distance (km) to a station for a smooth parameter, such as air temperature. Default 40 "
        "unless the server sets another.",
    ),
    _short(
        "estimate_radius_smooth",
        "summarize",
        "69b10b1c90fa",
        "Maximum distance (km) to a station for a smooth parameter, such as air temperature. Default 40 "
        "unless the server sets another.",
    ),
    _short(
        "estimate_radius_patchy",
        "interpolate",
        "60059a3fdd72",
        "The same for a patchy parameter, such as precipitation, at hourly resolution (times 0.75 at "
        "minute resolutions, 1.5 at 6-hourly and subdaily, 2 from daily upwards). Default 20 unless the server sets "
        "another.",
    ),
    _short(
        "estimate_radius_patchy",
        "summarize",
        "60059a3fdd72",
        "The same for a patchy parameter, such as precipitation, at hourly resolution (times 0.75 at "
        "minute resolutions, 1.5 at 6-hourly and subdaily, 2 from daily upwards). Default 20 unless the server sets "
        "another.",
    ),
    _short(
        "aggregate",
        "statistics",
        "e2556984f0c7",
        "What to compute per group, comma-separated: one to five of `count`, `mean`, `sum`, `min`, `max`, "
        "`earliest`, `latest`, `longest_run`, `median`, `p1` to `p99`. "
        "`count` is the values that meet `filter`; `min`, `max`, `earliest` and "
        "`latest` come with their date (`min_at`); `longest_run` is the most steps in a row that `filter`, which it "
        "needs, keeps. A direction or a code has no mean, percentile or extreme; `sum` is for amounts "
        "and, daily or hourly, "
        "temperatures (degree days). Example: `mean,max`.",
    ),
    _short(
        "filter",
        "statistics",
        "550e90a76a6a",
        "Conditions joined by commas: column, operator, number. `year`, "
        "`month`, `day`, `hour` (UTC, or of `timezone`) say which "
        "values are looked at, `value` (in its unit) which of them count; a group with values and no match has a "
        "`count` of 0. Operators = != < <= > >=; a list `a|b` with = and !=. Example: `month=12|1|2,value>=25`.",
    ),
    _short(
        "reference",
        "statistics",
        "3c80dd91ce7c",
        "Years `1991/2020`: adds `normal` (computed from the station's readings) and `anomaly`. One `aggregate` of "
        "mean, sum, count; `year` in `by`.",
    ),
    _short(
        "normals",
        "statistics",
        "7ca842b80220",
        "The `reference` normals alone: `by=month`, no `timestamp`.",
    ),
    _short(
        "trend",
        "statistics",
        "9dd5257821d9",
        "Adds `trends`: slope per decade and `p_value`; `year` in `by`.",
    ),
    _short(
        "language",
        "alerts",
        "1a8f06a4073c",
        "Language of the warnings. 'mul' gives the German fields and, in `translations`, the event, headline, "
        "description and instruction in the other seven (3 to 5 KB more an alert).",
    ),
    _short(
        "name",
        "alerts",
        "caf52fe83e43",
        "Only the warnings for an area of this name or warn cell id: DWD's German names, any case ('München', not "
        "'Munich'), matched as words in every area that has them ('Hamburg' also finds 'Wentorf bei Hamburg'), or a "
        "number such as '101002000'. A point is the reliable way to ask about one place; with both, both must hold.",
    ),
    _short(
        "timestamp",
        "storm_cells",
        "081b861f4513",
        "Instant in ISO 8601 (UTC if no offset): the newest scan at or before it, from DWD's rolling window of about "
        "48 hours. Without it, the newest scan.",
    ),
    _short(
        "duration",
        "kostra",
        "c10d10027535",
        "Only this duration of the rain, in minutes (5 minutes to 7 days; 2010R stops at 4320). Without it all of the "
        "version's, for which a table of DWD each is read (2 s the first time, then from the cache): give the one "
        "you need.",
    ),
    _short("return_period", "kostra", "878512219fb8", "Only this return period, in years. Without it all nine."),
    _short(
        "version",
        "kostra",
        "bcee26f33eee",
        "KOSTRA-DWD version: 2020 (the current one, default) or 2010R (the previous one: up to 72 hours, intensity "
        "derived, no uncertainty).",
    ),
)

#: the same by the tool and option it is for
_SHORT_DESCRIPTION_OF: dict[tuple[str, str], str] = {
    (tool, entry.option): entry.text for entry in _SHORT_DESCRIPTIONS for tool in entry.tools
}


@dataclass(frozen=True)
class _TextOrList:
    """An option that the tools take as a text or as a list, with a description that shows a list (GH-4319).

    `parameters` (GH-4319) and `stations` (GH-4318) have one.

    The route takes a query list (`explode=false`: one text, its items comma-separated, which is what a list is sent
    as). The model writes it as a text where the schema says array (`"daily/kl"`, which the client refuses before the
    server), or as a bare word. The tool's schema says string or array of strings and the description gives a list
    in the example, where the REST text says "comma-separated". A text is sent to the route as it is, which reads
    `daily/kl,daily/more_precip` as the two, so a text and the list give the same request.

    The REST API's own document is not touched, and the sentence is that of the REST text but for its last clause:
    with a shorter one that opened with a bare example, the model wrote the value unquoted three times as often
    (GH-4318), so the structure of the REST text stays. `of` is the fingerprint of the REST text it was written
    against, held by `tests/ui/test_mcp_text_or_list.py`.
    """

    option: str
    tools: tuple[str, ...]
    of: str
    text: str


_TEXT_OR_LIST: tuple[_TextOrList, ...] = (
    _TextOrList(
        "parameters",
        ("history", "interpolate", "stations", "statistics", "summarize", "values"),
        "62c44e97fc08",
        "Parameters as 'resolution/dataset' (e.g. 'daily/kl') or 'resolution/dataset/parameter' (e.g. "
        "'daily/climate_summary/temperature_air_mean_2m'); multiple allowed, as a list: "
        '["daily/kl", "daily/more_precip"].',
    ),
    _TextOrList(
        "stations",
        ("history", "stations", "statistics", "values"),
        "44f8bd44c26b",
        'Station ids, as a list, e.g. ["01048"] or ["01048", "04411"].',
    ),
)

#: the same by the tool and option it is for
_TEXT_OR_LIST_OF: dict[tuple[str, str], str] = {
    (tool, entry.option): entry.text for entry in _TEXT_OR_LIST for tool in entry.tools
}


@dataclass(frozen=True)
class _Route:
    """The REST route a tool is made from: its path and the options of `_REST_ONLY_ARGUMENTS` it took (GH-4318)."""

    path: str
    rest_only: frozenset[str]


def _routes_of_tools(spec: dict[str, Any]) -> dict[str, _Route]:
    """Give the route of each tool, from the OpenAPI document of the REST API as it is, before the tools are slimmed.

    What a tool lets go (`pretty`, a `width` that is `null`) is what its own route took, so that `glossary`, which
    never took `pretty`, still refuses it, as it did.
    """
    routes = {}
    for path, item in spec.get("paths", {}).items():
        for operation in item.values():
            if not isinstance(operation, dict) or (name := _TOOL_NAMES.get(operation.get("operationId"))) is None:
                continue
            taken = {
                parameter["name"]
                for parameter in operation.get("parameters", [])
                if parameter.get("in") == "query"
                and (
                    parameter.get("name") in _REST_ONLY_ARGUMENTS
                    or (name, parameter.get("name")) in _DROPPED_OF_ONE_TOOL
                )
            }
            routes[name] = _Route(path, frozenset(taken))
    return routes


def _answers_of_tools(spec: dict[str, Any]) -> dict[str, str]:
    """Say what each tool answers, by the path of its route: `values answers json, geojson, csv or ndjson` (GH-4469).

    From the document the tools are made from, so it is what the tool offers as its `format` (the data formats, no
    chart) and nothing is listed twice; a tool that has no `format` answers json. Keyed by path, as the transport
    knows the route a call went to and not the tool.
    """
    from wetterdienst.ui.core import join_names  # noqa: PLC0415

    answers = {}
    for path, item in spec.get("paths", {}).items():
        for operation in item.values():
            if not isinstance(operation, dict) or (name := _TOOL_NAMES.get(operation.get("operationId"))) is None:
                continue
            formats = next(
                (
                    parameter.get("schema", {}).get("enum")
                    for parameter in operation.get("parameters", [])
                    if parameter.get("in") == "query" and parameter.get("name") == "format"
                ),
                None,
            )
            answers[path] = f"{name} answers {join_names(formats or ['json'], last='or')}"
    return answers


def _slim_format(parameter: dict[str, Any], *, tool: str | None) -> None:
    """Leave a tool's `format` its data formats, and give the tools of `_TOOL_FORMAT_DEFAULTS` the default of their own.

    The description loses the offer of a chart. The default of `values` is `VALUES_TOOL_FORMAT` (GH-4445) and that of
    `stations`, `station_ids`, `issues`, `storm_cells`, `alerts`, `glossary`, `kostra`, `coverage`, `providers`,
    `statistics`, `history`, `interpolate` and `summarize` the constant of each (GH-4513, GH-4622), which their routes
    answer for a tool's request that gives no `format`; the schema says so for the model, and the server's instructions
    say once what the compact text is (GH-4622).
    """
    schema = parameter.get("schema", {})
    if "enum" in schema:
        schema["enum"] = [fmt for fmt in schema["enum"] if fmt not in _CHART_FORMATS and fmt not in BINARY_FORMATS]
    for holder in (schema, parameter):
        if "description" in holder:
            holder["description"] = _CHART_CLAUSE.sub("", holder["description"])
    if (default := _TOOL_FORMAT_DEFAULTS.get(tool or "")) is not None:
        schema["default"] = default


def _admit_text_answer(operation: dict[str, Any]) -> None:
    """Let the output schema of a tool that answers text by default admit a string beside its JSON (GH-4513).

    The compact text is the structured content `{"result": <text>}` of the tool, which a schema of the JSON object alone
    refuses. The REST document keeps the schema of its JSON, as this is a copy: the compact text is another media
    type of the route there, which is what REST declares for it. `values` has the string in its response model already.
    """
    content = operation.get("responses", {}).get("200", {}).get("content", {}).get("application/json")
    if content is None:
        return
    schema = content["schema"]
    if any(member == {"type": "string"} for member in schema.get("anyOf", [])):
        return
    content["schema"] = {"anyOf": [schema, {"type": "string"}]}


def _slim_answer(operation: dict[str, Any], tool: str) -> None:
    """Give a tool's route the answer its output schema is made from: the JSON, and a string beside it for the text."""
    _declare_the_json_answer_only(operation)
    if tool in _TOOL_FORMAT_DEFAULTS:
        _admit_text_answer(operation)


def _declare_the_json_answer_only(operation: dict[str, Any]) -> None:
    """Leave a tool's route the JSON as the one media type of its 2xx answers, so that the tool keeps its output schema.

    The route declares the compact text as another media type of its 200 (REST's own document keeps it: this is a
    copy). FastMCP 4.2.10 gives a tool no output schema where a success response can answer a body that is not JSON,
    so a tool that answers the compact text by default advertised none, and `_return_bodies_as_content` answered no
    structured content for it: both a change to the client (GH-4923). FastMCP 4.2.9 and before took the schema of the
    JSON and left the other media types alone, which is what this copy is. The text is still carried
    (`_carry_bodies_as_json`) and `_admit_text_answer` lets the schema admit it as a string.
    """
    for status, response in operation.get("responses", {}).items():
        content = response.get("content")
        if not status.startswith("2") or not content:
            continue
        # a response with no JSON member (none today) is left as it is, since an empty one is a bodiless success
        json_only = {media: item for media, item in content.items() if _is_json(media.split(";")[0].strip().lower())}
        if json_only:
            response["content"] = json_only


#: the keywords of a schema whose value is a map from a name to a schema: the keys are names, never keywords, so an
#: option that is called `title` keeps it
_SCHEMA_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"})
#: the keywords whose value is data of the schema (a value an option may take), not a schema
_SCHEMA_DATA = frozenset({"default", "enum", "const", "example", "examples"})


def _without_titles(schema: Any) -> Any:  # noqa: ANN401
    """Give a schema without the `title` of any schema in it, at every depth (GH-4318).

    FastAPI gives every option a `title` that only repeats its name (`"title": "Latitude"`, `"Wmo Id"`): in the input
    schema of a tool that is 186 titles and 3,678 characters of the context of every client, for nothing a model reads,
    since the name is the key beside it. `title` is an annotation, never a rule: no type, enum, default, bound or
    `required` changes, and the descriptions stay. The names of `properties` and the data of a `default` or an `enum`
    are not schemas, so a name or a value that is `title` stays. Only the tools' copy loses them: the REST document,
    `/openapi.json` and the OpenAPI snapshot, keep theirs.
    """
    if isinstance(schema, list):
        return [_without_titles(member) for member in schema]
    if not isinstance(schema, dict):
        return schema
    slim: dict[str, Any] = {}
    for keyword, value in schema.items():
        if keyword == "title" and isinstance(value, str):
            continue
        if keyword in _SCHEMA_DATA:
            slim[keyword] = value
        elif keyword in _SCHEMA_MAPS and isinstance(value, dict):
            slim[keyword] = {name: _without_titles(member) for name, member in value.items()}
        else:
            slim[keyword] = _without_titles(value)
    return slim


#: the options of a tool (`(tool, option)`) whose explicit `null` is no way of leaving the option out, which
#: `_drop_null_members` therefore leaves as it is (GH-4318). None: a tool's options are query parameters of a GET
#: route, and FastMCP sends none that is `null` (`RequestDirector._unflatten_arguments` skips the argument, and only a
#: JSON body has a null of its own), so `null` is the same request as a missing option for every one of them,
#: including `all` (`false` either way). `tests/ui/test_mcp_null_members.py` sends each optional option as `null` and as
#: missing and holds the two requests to be equal; an option that fails it goes here, with the reason. The server
#: answers a `null` as before, but a client that validates its arguments against the schema (Claude Code does) refuses
#: it now: that is the Breaking change of GH-4318, named in `ACCEPTED_BREAKS` of `tests/baselines/mcp.py`.
_NULL_IS_A_VALUE: frozenset[tuple[str, str]] = frozenset()

_NULL: dict[str, str] = {"type": "null"}


def _without_null_members(schema: dict[str, Any]) -> dict[str, Any]:
    """Give an option's schema whose own `anyOf` does not list `null` as one of its members (GH-4318).

    FastAPI writes every optional option as `anyOf: [<type>, {"type": "null"}]` (114 of them in the input schemas of the
    tools, 3,144 characters of the context of every client). For a tool a missing option is an option not given, so
    the `null` member says nothing a model needs. One member left is inlined into the option, which keeps its own
    `description` and `default` over those of the member; several stay as the `anyOf` of those. A `default` of `null`
    goes with it: it was the way to say "not given". Where `null` is the only member nothing is left to write, and the
    schema stays.

    Only the option's own top-level `anyOf` is read, never one inside it (an item, a property of an object option, a
    definition): a `null` there is a value of the option, which a model may send as JSON text, and stays. The argument
    is not changed.
    """
    members = schema.get("anyOf")
    if not isinstance(members, list) or _NULL not in members:
        return schema
    rest = [member for member in members if member != _NULL]
    if not rest:
        return schema
    slim = {keyword: value for keyword, value in schema.items() if keyword != "anyOf"}
    if "default" in slim and slim["default"] is None:
        del slim["default"]
    if len(rest) == 1 and isinstance(rest[0], dict):
        # the option's own keywords (its description, its default) win over those of the one member
        return {**rest[0], **slim}
    return {**slim, "anyOf": rest}


def _drop_null_members(parameter: dict[str, Any], tool: str | None) -> None:
    """Write an optional query parameter's schema without the `null` of its `anyOf` (GH-4318).

    A required option keeps what it has: it is not left out, so an explicit `null` is an answer of its own, and so is
    an option of `_NULL_IS_A_VALUE`.
    """
    if parameter.get("required") or (tool, parameter.get("name")) in _NULL_IS_A_VALUE or "schema" not in parameter:
        return
    parameter["schema"] = _without_null_members(parameter["schema"])


def _drop_titles(parameter: dict[str, Any]) -> None:
    """Take the `title` out of a query parameter and of its schema, at every depth (GH-4318)."""
    if "schema" in parameter:
        parameter["schema"] = _without_titles(parameter["schema"])
    parameter.pop("title", None)


def _slim_for_tools(spec: dict[str, Any]) -> dict[str, Any]:
    """Copy the OpenAPI document of the REST API without the query parameters no tool takes (GH-4318).

    The tools are generated from the routes' parameters, and FastMCP sends a route only the ones it has, so a
    parameter left out here is neither in the input schema of the tool nor sent. `format` keeps its data formats, and
    its description loses the offer of a chart, and a parameter that has an entry in `_SHORT_DESCRIPTIONS` gets that
    shorter description. A list option that has an entry in `_TEXT_OR_LIST` also changes its type: it takes a text or
    a list, and has its own description (GH-4319); no option has both entries. No option keeps its `title`, which only
    repeats its name (`_without_titles`, GH-4318), and no optional one its `anyOf` with `null`, since a missing option
    is one not given (`_without_null_members`, GH-4318). The REST app's own document is not touched: this is a copy.
    """
    slim = copy.deepcopy(spec)
    for item in slim.get("paths", {}).values():
        for operation in item.values():
            # the `parameters` that a path item may carry is a list: only the operations are dicts
            if not isinstance(operation, dict) or "parameters" not in operation:
                continue
            tool = _TOOL_NAMES.get(operation.get("operationId"))
            if tool is not None:
                _slim_answer(operation, tool)
            kept = []
            for parameter in operation["parameters"]:
                if parameter.get("in") == "query" and (
                    parameter.get("name") in _REST_ONLY_ARGUMENTS | _NEVER_TOOL_ARGUMENTS
                    or (tool, parameter.get("name")) in _DROPPED_OF_ONE_TOOL
                ):
                    continue
                if parameter.get("in") == "query" and parameter.get("name") == "format":
                    _slim_format(parameter, tool=tool)
                if parameter.get("in") == "query" and parameter.get("name") == "with_metadata" and tool == "values":
                    _slim_with_metadata(parameter, operation)
                if parameter.get("in") == "query":
                    _describe_for_tool(parameter, tool)
                    _drop_titles(parameter)
                    _drop_null_members(parameter, tool)
                kept.append(parameter)
            operation["parameters"] = kept
    return slim


#: a clause of a REST description that names an option the tools no longer take, in parentheses after what it
#: describes (`the buffer (`station_end_tolerance_days`)` in the `timestamp` of `stations`): the tool's copy leaves the
#: name out and keeps the meaning, since no text of a tool may point at an option the tool does not take (GH-4318)
_DROPPED_NAME_IN_PARENTHESES = re.compile(r" \(`(?:" + "|".join(sorted(map(re.escape, _UNUSED_OPTIONS))) + r")`\)")


def _without_dropped_names(text: str) -> str:
    """Leave the name of an option the tools no longer take out of a REST description, as `(`name`)` after a noun."""
    return _DROPPED_NAME_IN_PARENTHESES.sub("", text)


def _describe_for_tool(parameter: dict[str, Any], tool: str | None) -> None:
    """Give a query parameter the description of the tool: the short one if it has one, with no dropped option named."""
    _shorten_description(parameter, tool)
    for holder in (parameter.get("schema", {}), parameter):
        if "description" in holder:
            holder["description"] = _without_dropped_names(holder["description"])


def _shorten_description(parameter: dict[str, Any], tool: str | None) -> None:
    """Give a query parameter the short description of `_SHORT_DESCRIPTIONS`, if the tool has one for it (GH-4318)."""
    key = (tool or "", parameter.get("name", ""))
    if (listed := _TEXT_OR_LIST_OF.get(key)) is not None:
        _accept_text_or_list(parameter, listed)
        return
    text = _SHORT_DESCRIPTION_OF.get(key)
    if text is None:
        return
    for holder in (parameter.get("schema", {}), parameter):
        if "description" in holder:
            holder["description"] = text


def _accept_text_or_list(parameter: dict[str, Any], text: str) -> None:
    """Make a list option of a tool one that takes a text or a list of texts, described by a list (GH-4319).

    The `schema` is replaced (the array and its items become the options of an `anyOf`), `style` and `explode` stay:
    the transport joins a list with commas and sends a text as it is.
    """
    schema = parameter.get("schema", {})
    items = schema.get("items", {"type": "string"})
    # an option that may be `null` stays so: the other members of its `anyOf` are the array that is replaced
    nullable = [member for member in schema.get("anyOf", []) if member.get("type") == "null"]
    schema.pop("type", None)
    schema.pop("items", None)
    schema["anyOf"] = [{"type": "string"}, {"type": "array", "items": items}, *nullable]
    for holder in (schema, parameter):
        if "description" in holder:
            holder["description"] = text


def _slim_with_metadata(parameter: dict[str, Any], operation: dict[str, Any]) -> None:
    """Say what `with_metadata` adds in one clause for the `values` tool, and leave out the route's paragraph (GH-4499).

    The route's paragraph describes the JSON's `metadata` block, which a tool that answers compact text does not have,
    and draws a model to the argument: a compact answer with it is several times the size, and nothing in it is
    needed to read the values.
    """
    for holder in (parameter.get("schema", {}), parameter):
        if "description" in holder:
            holder["description"] = _VALUES_WITH_METADATA
    for key in ("description", "summary"):
        if isinstance(operation.get(key), str):
            operation[key] = _WITH_METADATA_PARAGRAPH.sub("\n", operation[key])


# Clean, agent-friendly names for the auto-generated tools (auto name -> friendly name).
_TOOL_NAMES = {
    "auth_api_auth_get": "auth",
    "coverage_api_coverage_get": "coverage",
    "glossary_api_glossary_get": "glossary",
    "providers_api_providers_get": "providers",
    "stations_api_stations_get": "stations",
    "values_api_values_get": "values",
    "interpolate_api_interpolate_get": "interpolate",
    "summarize_api_summarize_get": "summarize",
    "history_api_history_get": "history",
    "issues_api_issues_get": "issues",
    "alerts_api_alerts_get": "alerts",
    "storm_cells_api_storm_cells_get": "storm_cells",
    "kostra_api_kostra_get": "kostra",
    "station_ids_api_station_ids_get": "station_ids",
    "statistics_api_statistics_get": "statistics",
}

#: the names of the tools the server offers
TOOL_NAMES = frozenset(_TOOL_NAMES.values())

# The title of every tool, and whether it reaches a service outside wetterdienst (the ``openWorldHint``).
# Every tool is a GET that only reads, so the other hints are the same for all. A tool without an entry here
# is a tool the server must not ship: `_annotate_tool` raises for it, and FastMCP, which logs and swallows the
# exception, would leave the tool without annotations, which `tests/ui/test_mcp_annotations.py` catches.
#
# False: the tool answers from wetterdienst's own metadata (`coverage`, `glossary`, `providers`) and never
# makes a request to a provider. True: it fetches from a provider's service -- a station list, a file
# listing or the values -- or probes it (`auth`, the one call that does so to check the credentials).
_TOOL_TITLES: dict[str, tuple[str, bool]] = {
    "auth": ("Check provider credentials", True),
    "coverage": ("List a network's datasets and parameters", False),
    "glossary": ("Look up a parameter", False),
    "providers": ("Describe data providers", False),
    "stations": ("Find stations", True),
    "values": ("Get station values", True),
    "interpolate": ("Interpolate values for a point", True),
    "summarize": ("Get nearest-station values for a point", True),
    "history": ("Get a station's metadata history", True),
    "issues": ("List forecast issues", True),
    "alerts": ("Get weather alerts", True),
    "storm_cells": ("Get thunderstorm cells", True),
    "kostra": ("Get return periods of heavy rain for a point", True),
    "station_ids": ("Find a station by WMO, WIGOS or ICAO id", True),
    "statistics": ("Count, average or add up values per year, month, day or hour", True),
}


@dataclass(frozen=True)
class _ToolDescription:
    """The description of one tool, in place of the REST route's docstring, which the tool is generated from (GH-4319).

    The REST documentation, the OpenAPI document and the docs keep the docstring. What only the tool has -- the cut of
    its answer to `ui.budget.ANSWER_BUDGET` characters, the compact text of `values` (GH-4445) and the warnings of
    `alerts` and `statistics` (GH-4338, GH-4412) -- is in `text`.
    """

    tool: str
    #: the first 12 hex characters of the sha256 of the REST description this text was written against, which
    #: `tests/ui/test_mcp_tool_descriptions.py` compares with the route's, so that a change to the REST text is a
    #: reason to read this one again
    of: str
    text: str


#: the tool descriptions (GH-4319). Every session pays for them, and the REST docstrings say what the options'
#: descriptions and the server's `instructions` say already (the workflow, the format of `parameters`, the example
#: calls, the options' enums and defaults). A text keeps what a call needs and the rules no other text has: what an
#: answer holds and how to read it, and what an empty or a cut answer means. The rules that live only here, for a
#: model that reads nothing else, are `values`' `quality_flags` and its latest timestamp of a group, `coverage`'s
#: keyed answer with `unit`, `aggregation` and `null`, and the `auth` and `providers` explanations: the benchmark
#: holds them. Each is under the 4,096 characters Claude Code passes on
_TOOL_DESCRIPTIONS: tuple[_ToolDescription, ...] = (
    _ToolDescription(
        "values",
        "fabf5c3423ef",
        """\
Get measured values for station(s) (step 2 of the station -> values workflow).

Requires provider, network, parameters and exactly one station selection, as for `stations`, except that a `name` \
selects its one best match (`rank` asks for more).

To find a record or a rare value, have the server choose the rows: `sort=value&first=1` is the lowest value of \
each station in the window (`sort=-value` the highest). An extreme can be a faulty reading: read its \
`quality_flags`, ask `first=3`, or filter the sign (`value>=0` for a flow). A tie can be many rows (every dry day \
is 0.0 mm): `max_rows` cuts the answer to its first rows. To meet two parameters at one time (one resolution), \
name them: `filter=temperature_air_min_2m<0,wind_gust_max>=17.2` is the days of frost and strong gusts. \
`metadata.search` says from when to when and how many values were searched, so that a record the data lacks is \
told from one not looked for.

Give a `timestamp` window: an answer is cut to 40,000 characters. In the compact text, flags are the \
table's default and the periods that differ are in a `flags` table. `quality_flags` is null or the \
source's own flags: the flag first, then `kind:code` tokens (`G,measurement:T`), and a last `raw:<text>` token \
for a missing-value code. A group's latest timestamp is the last row of its compact table; in the JSON, \
whose `values` are grouped by station, resolution, dataset and parameter in timestamp order (unless `filter`, \
`sort` or `first` choose the rows), the last item of its group, not of the array. `metadata.search` is, in \
compact text, the `search` header lines and the `search series` table.""",
    ),
    _ToolDescription(
        "station_ids",
        "2378cb67817a",
        """\
Find one WMO number, WIGOS identifier or ICAO code at every provider that lists stations with it.

Pass `wmo_id`, `wigos_id` or `icao_id` (one or several, comma-separated, at least one) and get one row for each \
station that carries one of them, at every network that publishes the id with its stations (`searched` names them): \
`provider`, `network`, `station_id` (what you pass to `values`), `name`, the \
`resolution` and `dataset` of the station list it comes from (another dataset of the network may list other \
stations), the three ids, and `matched_by` with `match`. A WMO number can sit on several stations of one provider \
(NOAA GHCN: up to four). `provider` and `network` are optional filters of whose rows are answered; one with no \
such ids is a 404.

Compact text (the JSON has `metadata` and `stations`): a header (`request`, \
`also_searched`, `counts`, every warning), a table `stations` with a row per station and network, `providers` \
with their licences, and `searched`, a row per network asked. A `# column: value` line is what every row has; a \
column that is missing is null in every row.

The ids are equivalent: `icao_id=EDDH` finds Hamburg's DWD station `01975` and NOAA GHCN `GM000010147`, which list \
no ICAO code. `matched_by` says which id of the station matched (`wmo_id`, `wigos_id` or `icao_id`), and `match` \
whether it was the id asked for (`direct`) or one equivalent to it (`equivalent`).

The first search reads those networks' station lists, about 30 MB: it takes about 9 s on a good connection and \
longer on a slow one; the same search again takes about a second, from the server's \
cache. Do not repeat it within a conversation. A network that cannot be read is left out and named in `warnings` \
and in `searched`; if every one failed (for `icao_id` alone, every ICAO list), it is an \
error (a 502, or a 503 with `Retry-After` for rate limits), never an empty list. No row means no listed \
station has the id, not an error. An answer over 40,000 characters is cut (`answer-truncated`): ask for fewer ids.""",
    ),
    _ToolDescription(
        "coverage",
        "75a0482e9c69",
        """\
List the resolutions, datasets and parameters of one network.

`provider` and `network` are required (`providers` lists them). Narrow it with resolutions=... or \
datasets=... (e.g. datasets="climate_summary") to discover parameter names. Nothing is downloaded: it answers at \
once. A standalone network (see `providers`) has none: a 404.

Compact text (the JSON has `metadata` and `resolutions`, whose `datasets` hold the \
`parameters`): a table `dataset <resolution>/<dataset>` per dataset, a row per parameter, written \
`<resolution>/<dataset>/<name>` in `parameters`. Under a heading `# about:` is the dataset's description, \
`# extent:` where its stations are (one header line where all datasets share it) and `# column: value` that \
column's value in every row. A column that is missing is null in every row.

`unit` of a parameter is the unit its `values` come back in when the request gives no `unit_targets` or \
`convert_units` (`degree_celsius`, never Kelvin; `percent` for a percentage); `unit_source` is the unit the \
provider publishes it in: an empty cell or no column means the same as `unit`. A `unit_targets` changes what \
`values` return, not this answer.

`aggregation` of a parameter is what its value is relative to its interval: `mean`, `max`, `min`, `sum` and the \
others of `glossary`, or `instant` for a single reading. `timestamp_position` is where its timestamp sits in the \
row's interval: `instant`, `start`, `end` or `middle` of it. `null` means the source does not state it (an empty \
cell or no column): not a reading, not a mean.""",
    ),
    _ToolDescription(
        "providers",
        "d90569d5c2a2",
        """\
List the providers and their networks, and describe what each provider is: name, country, licence, credit line.

For every provider, or the one named with `provider`: the names it goes by, the country of the agency that runs it \
(`country_code`, ISO 3166-1 alpha-2: the operator's country, not the extent of its data), the terms it publishes \
its data under (`license`, null where it states none), the credit line to cite (`attribution`; a network's \
`copyright` is the rights holder's notice, for information), and its networks, each with its `kind`, its `extent` \
(where its stations are: `scope`, `continents`, `country_codes`, `bbox`), whether it needs credentials (`auth`) \
and has them (`configured`), and whether a request has to give a date (`date_required`).

`kind` is `observation`, `forecast` or `derived` for a timeseries network, which has stations and values; `radar`, \
`alerts` and `storm_cells` are standalone (`dwd/radar`, `dwd/alerts`, `dwd/storm_cells`): the other tools answer \
404 for them. `configured` says only whether the credentials are present; whether the provider accepts them is not \
checked here, `auth` does, for one network. Nothing is downloaded, so it answers at once; the parameters of one \
network are `coverage`'s.

Compact text: tables of providers, licenses, networks and credentials.""",
    ),
    _ToolDescription(
        "glossary",
        "359fe90ad89a",
        """\
Look up what a parameter measures and which unit it is returned in.

Filter with parameter="radiation" (names containing that text) and/or unit_type="temperature" (every parameter of \
one quantity). The vocabulary runs to several hundred parameters (parameter="temperature" matches nearly two \
hundred): use limit to cap the entries.

The quality marks of the sources (`quality`, `quality_wind`, ...) are not parameters: they come back in the \
`quality_flags` column of the values. `coverage` lists a network's parameters; `unit` is of converted values, \
unconverted: `coverage`'s `unit_source`, else `unit`. `aggregation` is what the name says the value is relative to \
its interval (`mean`, `max`, `min`, `sum`, `count`, ...), `null` for a plain name that states none: it is the \
canonical value, `coverage` has each provider's and the `timestamp_position`.

A whole name as `parameter` also gives its `networks`: who has it.

Compact text: tables `parameters`, `networks`. An answer over 40,000 characters is cut.""",
    ),
    _ToolDescription(
        "auth",
        "20d89c79e112",
        """\
Check whether the credentials for an auth-required provider are present and valid.

Returns `auth`, `configured` and `valid` (`bool | null`). For a provider that does not require authentication, \
`auth` is false and `configured` and `valid` are true. `configured` is whether credentials are present; `valid` \
whether a probe request showed them accepted (true) or rejected (false), and false whenever `configured` is false. \
It is null when the probe could not tell (no network, a timeout, a rate limit, an outage of the provider): that is \
not a rejection, so treat null as unknown (only `valid` can be null).

This is the one call that probes the provider, for the one network asked about: one attempt that gives up after a \
few seconds. The answer may be up to a minute old (at most one probe a minute per network, 5 seconds after a \
null). `providers` does not probe, so ask here whether the credentials of a network it lists as `configured` are \
accepted.""",
    ),
    _ToolDescription(
        "stations",
        "cd220d9d8715",
        """\
Find weather stations and their `station_id` (step 1 of the station -> values workflow).

Requires provider, network and parameters, and exactly one way of selecting stations: `name` for a place (the best \
five matches unless `rank` says otherwise), `region` for every station the source lists under a state or province \
(offshore stations included), `stations` ids, lat/lon with `rank` or `distance`, a bounding box, or all=true for \
the full list. Returns station metadata including `station_id`, which you pass to `values`.

A `timestamp`, a date or an interval as for `values`, lists only the stations whose record overlaps it, so the \
nearest stations are not ones that closed decades ago. An id of `stations` the network has no station for is left \
out of the list and named in a warning of the `metadata` block; an empty list is a 200, not an error.

Compact text: a row for each station and dataset; a column empty for every station is left \
out. A `# column: value` line under the heading (`region`, \
`dataset`) is a value every listed station has, not a filter. `# parameters: hourly/small: a, b` lines give the names \
for `values` (`hourly/small/a`).""",
    ),
    _ToolDescription(
        "statistics",
        "898817f8e08c",
        """\
Count, average, add up or find the extremes of each station's values per year, month, day or hour.

Compact text (in the JSON the groups are `series[].groups`): a table \
`groups <resolution>/<dataset>/<parameter>`, a row per group with its `station_id`; then `series` (name, unit, \
span searched) and `over_groups`. A column `mean(°C)` is the aggregate `mean` in its unit (`sort=-mean`). A \
`# column: value` line is what every row has, not a filter.

Stations and `timestamp` as in `values`, plus `aggregate`. `filter=value<0` counts values below 0; \
`aggregate=longest_run` is the most steps in a row that `filter` keeps (`value<1`: dry). A group says \
how many values it has (`searched`) and should have (`expected`) and is `complete` or not: a gap, a year the \
window cuts or that is not over leaves `mean`, `sum` and percentiles null unless `max_missing` allows it. \
`having`, `sort` \
and `first` choose groups (`per=none` ranks across stations). `over_groups` is the min, max and mean over the \
complete groups. For single readings use `values`. A `min` or `max` can be a faulty reading: leave impossible \
values out with `filter` (`window`: `plausibility=hard`).

`window=sum:3d` with `aggregate=max` is the wettest 3 days, dated by the last. \
`reference=1991/2020` with `by=year,month` adds `normal` and `anomaly`. \
An answer over 40,000 characters keeps the first groups (`answer-truncated`).""",
    ),
    _ToolDescription(
        "interpolate",
        "4414aa94e9c1",
        """\
Estimate a value series at a point between stations by spatial interpolation (opt-in; adds inaccuracy).

Do NOT use this for the weather at a named place (city, town, station): that is ALWAYS `stations` -> `values`, \
even for a past date. Only when the user explicitly asks for an interpolated / between-stations estimate, or when \
`stations` -> `values` genuinely finds no station with data near the location. It blends the surrounding \
stations for a point that has no station of its own, so the result is a modelled estimate, not a measurement. \
Needs a `timestamp`.

Compact text: the stations used, then a table of values per dataset.""",
    ),
    _ToolDescription(
        "summarize",
        "27dbb3476ad3",
        """\
Build a value series at a point from the nearest stations with data (opt-in; not a text summary).

Do NOT use this for the weather at a named place (city, town, station): that is ALWAYS `stations` -> `values`, \
even for a past date. Despite the name this is NOT a plain-language weather summary. Only when the user explicitly \
asks for a nearest-station estimate at an arbitrary point, or when `stations` -> `values` genuinely finds no \
station with data near the location. Per parameter and date it takes the value of the closest station that \
reported it (the JSON names the `taken_station_id` and its `distance`, the compact text each reading's `basis`), \
so the result may stitch together different stations. Needs a `timestamp`.

Compact text: the stations used, then a table of values per dataset.""",
    ),
    _ToolDescription(
        "history",
        "d8f651a991f8",
        """\
Return a station's metadata history -- how the station itself changed over time (not weather).

The record of a station's name, position, sensors/devices and data-gap sections across its lifetime. For past \
measurements use `stations` -> `values` with a `timestamp` or interval. Needs `parameters` and `stations` ids or \
all=true.

Compact text: `histories`, then a table `history <section>` per \
section (`name.station`, `parameter`, `geography`, `missing_data.periods`, ...), a row per record. An empty \
`valid_to` is a record that still holds; a `# column: value` line is every row's. An answer over \
40,000 characters leaves the last sections out: ask for them with `sections`.""",
    ),
    _ToolDescription(
        "issues",
        "75a371b30c76",
        """\
Return available issue datetimes (forecast runs) for a provider/network/station combination.

Currently supported: provider=dwd, network=mosmix|dmo|swsmos. `dataset` names the product whose runs are listed \
(MOSMIX large when absent).

Compact text: a table `issues`.""",
    ),
    _ToolDescription(
        "alerts",
        "12c38fa780fe",
        """\
Provide DWD weather alerts (CAP warnings): the warnings active at the selected time, one entry per alert, with a \
GeoJSON MultiPolygon geometry.

Without a place that is every warning of Germany (over 100 KB, more than an assistant can read): pass `latitude` \
and `longitude` for the warnings whose areas contain the point, the reliable way to ask about one place, and/or \
`name` for an area or warn cell id. `timestamp` selects a historical snapshot from DWD's rolling ~48-hour window; \
omit it for the latest. An empty result is an answer, not an error: no warning is active, or none is for the \
place, which a `no-alerts-for-place` warning in `metadata` says in the words of what was asked.

An answer over 40,000 characters leaves the polygon and areas out of each warning (`answer-truncated`). A `name` \
that matches no area is told by `no-area-matched`: that is no all-clear.

In compact text, `area_names alert=<n>` and `warncell_ids alert=<n>` list \
warning n's areas.""",
    ),
    _ToolDescription(
        "storm_cells",
        "05e366bedcd8",
        """\
Provide DWD's thunderstorm cells (KONRAD3D): the cells of the newest radar scan, or of the newest at or before \
`timestamp`, one entry per cell (severity 0 weak to 3 extreme, warning flags, size, speed, `direction_degrees`, \
outline and a forecast `track` of 12 positions to 60 minutes ahead).

Without a place that is every cell of Germany (several hundred KB on a day of storms, more than an assistant can \
read): pass `latitude`, `longitude` and `distance` (km) for the cells whose outline contains the point or comes \
within the distance, or `left`, `bottom`, `right` and `top` for a box, and `min_severity`. `track=false` and \
`geometry=centroid` make a long list small. Most scans hold no cell: an empty `cells` is an answer, not an error, \
and `reference_time` says which scan it is of. A filter that leaves no cell of a scan that has some carries a \
`no-storm-cells-for-place` warning in `metadata`, and a scan more than 20 minutes older than the time asked for a \
`scan-stale` warning: an empty answer is then no all-clear.

Compact text: tables `cells` and `track`.""",
    ),
    _ToolDescription(
        "kostra",
        "a7f59dea7762",
        """\
Provide DWD's design rainfall (KOSTRA-DWD: the rain of a duration that returns every N years) of a point.

Returns the table of the cell of DWD's grid that holds the point: for each duration (5 minutes to 7 days) and \
return period (1 to 100 years) its depth in mm (`depth_mm`), intensity in l/(s ha) (`intensity_l_s_ha`) and \
uncertainty in plus-minus percent (`uncertainty_percent`), with the cell's `index_rc` and the position of its \
centre. `version` is `2020` (default) or the previous `2010R` (to 72 hours; intensity derived, no \
uncertainty); the answer names it. Pass `duration` (and `return_period`) for the one value you need: without a \
duration all its tables are read. The values are DWD's estimates for the cell, not measurements at \
the point. A point outside Germany and a border of about 10 km, or in the sea, is refused.

Compact text: a header (`cell`, `corners`, the version, the \
terms, every warning) and a table `values`, a row per duration and return period.""",
    ),
)

#: the same by the name of the tool
_TOOL_DESCRIPTION_OF: dict[str, str] = {entry.tool: entry.text for entry in _TOOL_DESCRIPTIONS}


def _annotate_tool(
    route: HTTPRoute,  # noqa: ARG001
    component: OpenAPITool | OpenAPIResource | OpenAPIResourceTemplate,
) -> None:
    """Give a tool its title and annotations, as the Claude connectors directory requires of every tool.

    FastMCP calls this for each route it turns into a component, with the tool's friendly name already
    set, and logs and swallows what it raises: a name without a `_TOOL_TITLES` entry leaves its tool
    bare, which the tests refuse.
    """
    from fastmcp.server.providers.openapi import OpenAPITool  # noqa: PLC0415
    from mcp_types import ToolAnnotations  # noqa: PLC0415

    if not isinstance(component, OpenAPITool):
        msg = f"{component.name} is a {type(component).__name__}, and every route is meant to be a tool"
        raise TypeError(msg)
    if component.name not in _TOOL_TITLES:
        msg = f"the MCP tool {component.name} has no entry in _TOOL_TITLES"
        raise KeyError(msg)
    title, open_world = _TOOL_TITLES[component.name]
    component.title = title
    # the tool's own text, so that the REST document, which these descriptions come from, is not changed (GH-4319)
    if (text := _TOOL_DESCRIPTION_OF.get(component.name)) is not None:
        component.description = text
    # keyword arguments, which the type checker holds to the fields; they go out on the wire as
    # `readOnlyHint` and so on
    component.annotations = ToolAnnotations(
        title=title,
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=open_world,
    )


def _refused_formats(tool: str, arguments: dict[str, Any], taken: dict[str, Any], path: str) -> list[str]:
    """Name each `format` of a call that the tool does not offer (GH-4318).

    A value that is no format of the tool is refused here, whatever its route would say: REST's 422 lists the formats
    of the route, charts among them, which are wrong for a tool. A chart format (compared without case and
    whitespace, as the route does not, which makes `PNG` one too) also says where charts are drawn, where the route of
    the tool draws one. A list is checked by each of its elements, as the route reads each one.
    """
    from wetterdienst.ui.core import join_names  # noqa: PLC0415

    offered = taken.get("format", {}).get("enum", [])
    given = arguments.get("format")
    if not offered or given is None:
        return []
    refused = []
    for value in given if isinstance(given, list) else [given]:
        if value is None or value in offered:
            continue
        text = f"format={value} is not offered by the tool {tool}, which answers {join_names(offered, last='or')}."
        chart = value.strip().lower() if isinstance(value, str) else None
        if chart in _CHART_FORMATS and tool in _CHART_TOOLS:
            text += _where_charts_are_drawn(path, f"format={chart}")
        elif chart in BINARY_FORMATS and tool == "values":
            text += f" It is a file, which a tool does not carry: the REST API writes it ({path}, format={chart})."
        refused.append(text)
    return refused


def _where_charts_are_drawn(path: str, option: str) -> str:
    """Say where a chart is drawn for a tool that refuses one: the REST API route, if this server draws any (GH-4461).

    A server that has `WD_RESTAPI_PLOTTING` off refuses the chart formats of the routes, so pointing at the route would
    send the model to a refusal. Where a setting cannot be read (any `WD_*` variable that is malformed, this one
    included) nothing is said of REST, only what the tool answers, which the refusal says before this: building the
    settings must not turn the refusal into an error that drops it, and no value is echoed.
    """
    from pydantic import ValidationError  # noqa: PLC0415
    from pydantic_settings import SettingsError  # noqa: PLC0415

    from wetterdienst import Settings  # noqa: PLC0415

    try:
        plotting = Settings().restapi_plotting
    except (ValidationError, SettingsError):
        return ""
    if plotting:
        return f" Charts are drawn by the REST API: {path} takes {option}."
    return " This server draws no charts."


def _refused_image_options(tool: str, arguments: dict[str, Any], taken: dict[str, Any], route: _Route) -> list[str]:
    """Name each size option of a chart image that a call gives a value (GH-4318).

    They are let go as `null` (the default they had), since that means nothing. With a value they are refused: the
    tool draws no image, and `height` is what a model may have meant for `elevation`, which the tool names where it
    takes it.
    """
    refused = []
    for name in sorted(route.rest_only & _IMAGE_OPTIONS.keys()):
        if arguments.get(name) is None:
            continue
        text = (
            f"{name} is not an argument of {tool}: it was {_IMAGE_OPTIONS[name]} of a chart image, "
            "and the tool answers data only."
        ) + _where_charts_are_drawn(route.path, name)
        if name == "height" and "elevation" in taken:
            text += " The height of the point above sea level is the argument elevation."
        refused.append(text)
    return refused


def _server_skip_options() -> dict[str, Any]:
    """Give what the server does with the skip options when a call gives none: its `WD_TS_*`, as `Options()` reads them.

    It is read for each call that sends one, and not taken from the default the schema of the route advertised (built
    once per process, with the server's values of that moment): it is what the route uses for a call that leaves the
    option out, so a value equal to it changes nothing and is let go, and any other is a different answer. Where the
    settings cannot be read (a malformed `WD_TS_*`, which the route refuses) the defaults of wetterdienst stand in, as
    `_where_charts_are_drawn` does for its setting, so that reading them cannot turn the refusal into an error.
    """
    from pydantic import ValidationError  # noqa: PLC0415
    from pydantic_settings import SettingsError  # noqa: PLC0415

    from wetterdienst import Options  # noqa: PLC0415

    try:
        options = Options()
    except (ValidationError, SettingsError):
        return {"min_coverage": None, "min_coverage_by": "min"}
    return {
        "min_coverage": options.min_coverage,
        "min_coverage_by": options.min_coverage_by,
    }


def _equals_server(given: Any, server: Any) -> bool:  # noqa: ANN401
    """Tell whether a value given for a skip option is what the server does.

    The type counts (`0` is not `false`), but a string is read as the route reads a query parameter: a boolean by any
    spelling pydantic takes (`no`, `off`, `f`, `n`, `0`, `false`, `yes`, ..., in any case and with spaces round it),
    a number as text (`"0.95"`).
    """
    if isinstance(server, bool):
        if isinstance(given, str):
            spelled = given.strip().lower()
            if spelled in _TRUE_SPELLINGS:
                return server
            return spelled in _FALSE_SPELLINGS and not server
        return isinstance(given, bool) and given == server
    if isinstance(server, int | float):
        if isinstance(given, str):
            try:
                return float(given) == server
            except ValueError:
                return False
        return isinstance(given, int | float) and not isinstance(given, bool) and given == server
    if isinstance(server, dict):
        return isinstance(given, dict) and given == server
    return isinstance(given, str) and given == server


def _skip_state(server: dict[str, Any]) -> str:
    """Say what the server does with the skip options, which the tool cannot change."""
    if server["min_coverage"] is None:
        return "This server leaves out no station: the answer has each station asked for, with the rows it has."
    return (
        f"This server leaves out the stations whose readings cover less than {server['min_coverage']} of the window "
        f"(judged by the {server['min_coverage_by']} of the parameters), whatever the call says."
    )


def _refused_skip_options(tool: str, arguments: dict[str, Any], route: _Route) -> list[str]:
    """Name each option that leaves a station out that a call gives a value other than the server's (GH-4471).

    `null` and the value the server itself uses mean nothing, so the call is answered as one without. Any other value
    is refused: the call would be answered with what the server does, not with what it asked for (`min_coverage=0.5`
    on a server that skips less would keep the stations). The refusal says what the server does and how to get the
    result asked for.
    A station with no rows is left out anyway, so what the reader does is leave out the stations with rows below the
    share wanted, by counting each one's readings against what the window holds; or the REST API takes the option.
    """
    names = [name for name in sorted(route.rest_only & _SKIP_OPTIONS.keys()) if arguments.get(name) is not None]
    if not names:
        return []
    server = _server_skip_options()
    return [
        f"{name} is not an argument of {tool}: it {_SKIP_OPTIONS[name]}, and the tool no longer takes it. "
        f"{_skip_state(server)} To get the result asked for, count each station's readings against what the window "
        f"holds and leave out those below the share wanted, or call the REST API: {route.path} takes {name}."
        for name in names
        # a server that leaves out no station does what a share of 0 asks for
        if not _equals_server(arguments[name], 0 if name == "min_coverage" and server[name] is None else server[name])
    ]


def _server_options() -> dict[str, Any]:
    """Give what the server does with each option of `_UNUSED_OPTIONS` when a call gives none: `Options()`'s value.

    Read for each call that sends one, as `_server_skip_options` is, and for the same reason. Where the settings cannot
    be read (a malformed `WD_TS_*`, which the route refuses) the defaults of wetterdienst stand in.
    """
    from pydantic import ValidationError  # noqa: PLC0415
    from pydantic_settings import SettingsError  # noqa: PLC0415

    from wetterdienst import Options  # noqa: PLC0415

    try:
        options = Options()
    except (ValidationError, SettingsError):
        options = Options.model_construct()
    server: dict[str, Any] = {
        "plausibility_range": options.plausibility.range,
        "station_end_tolerance_days": options.station_end_tolerance_days,
        "value_limits": {name: list(bounds) for name, bounds in options.value_limits.items()},
        "estimate_nearby_radius": options.estimate_nearby_radius,
    }
    for name in _UNUSED_OPTIONS:
        if name.startswith("plausibility_"):
            server[name] = getattr(options.plausibility, name.removeprefix("plausibility_"))
    return server


def _unused_state(name: str, server: dict[str, Any], every: Any = None) -> str:  # noqa: ANN401
    """Say what the server does with an option of `_UNUSED_OPTIONS`, which the tool cannot change.

    The mode of a check is the call's `plausibility` where it gives one (it sets every check), else the server's.
    """
    value = server[name]
    if name == "station_end_tolerance_days":
        if value is None:
            return "This server keeps a station by the rule of its resolution (2 days, 62 for monthly, 732 for annual)."
        return f"This server keeps a station for {value} days after its published end."
    if name == "value_limits":
        return "This server sets no bounds of its own." if not value else "This server sets bounds of its own."
    if name == "estimate_nearby_radius":
        return f"This server uses {value} km." if value is not None else "This server uses no such distance."
    if name.startswith("plausibility_"):
        check = name.removeprefix("plausibility_")
        if every is not None:
            return (
                f"This call sets `plausibility` to {every}, which is the mode of every check, so `{check}` is {every}."
            )
        return f"This server judges `{check}` {value}."
    return f"This server uses {value}."


def _value_limits_change_nothing(given: Any, server: dict[str, Any]) -> bool:  # noqa: ANN401
    """Tell whether the `value_limits` of a call add nothing to the bounds the server has.

    The route reads an empty value (`""`, `{}`, `[]`) as none given, and so is the JSON text `null`; it lays any other
    over the server's bounds, an entry of the call winning (`overlay_options`): so an object whose every entry is the
    server's own, an empty object included, changes nothing. The JSON text of one is read as the route reads it. Any
    other text, a value that is no object, or an entry the server does not have (or has with other bounds), is a
    change, and so is an object whose names are written another way than the server's, which is not worked out here.
    """
    if isinstance(given, str):
        if not given:
            return True
        try:
            given = json.loads(given)
        except (ValueError, RecursionError):
            return False
    if given is None or given == []:
        return True
    if not isinstance(given, dict):
        return False
    return all(
        name in server and isinstance(bounds, list | tuple) and list(bounds) == server[name]
        for name, bounds in given.items()
    )


def _refused_unused_options(tool: str, arguments: dict[str, Any], route: _Route) -> list[str]:
    """Name each option of `_UNUSED_OPTIONS` that a call gives a value other than the one it would have (GH-4318).

    `null` and a value that changes nothing mean nothing, so the call is answered as one without. Any other value is
    refused: the call would be answered with what the server does, not with what it asked for. What changes nothing is
    the server's own value (`Options()`, so its `WD_TS_*`), for the mode of a check the mode it has without the option,
    which is the call's `plausibility` where it gives one (it sets every check), else the server's mode; and for
    `value_limits` what `_value_limits_change_nothing` says. The refusal says what the server does, and that the
    REST API takes the
    option.
    """
    unused = _UNUSED_OPTIONS | {name: did for (of, name), did in _DROPPED_OF_ONE_TOOL.items() if of == tool}
    names = [name for name in sorted(route.rest_only & unused.keys()) if arguments.get(name) is not None]
    if not names:
        return []
    server = _server_options()
    # a `plausibility` that is no text is the route's to refuse; it is not read here as a mode
    every = arguments.get("plausibility")
    every = every if isinstance(every, str) else None

    def is_let_go(name: str) -> bool:
        given = arguments[name]
        if name == "value_limits":
            return _value_limits_change_nothing(given, server["value_limits"])
        if name.startswith("plausibility_") and every is not None:
            return given == every
        return _equals_server(given, server[name])

    return [
        f"{name} is not an argument of {tool}: it {unused[name]}, and the tool "
        f"{'does not take' if tool == 'statistics' else 'no longer takes'} it. "
        f"{_unused_state(name, server, every)} "
        f"To get the result asked for, call the REST API: {route.path} takes {name}."
        for name in names
        if not is_let_go(name)
    ]


def _holds_object(value: Any) -> bool:  # noqa: ANN401
    """Tell whether a value of an argument is an object, or a list that holds one at any depth."""
    if isinstance(value, dict):
        return True
    return isinstance(value, list | tuple) and any(_holds_object(item) for item in value)


def _refused_old_options(
    tool: str, unknown: list[str], arguments: dict[str, Any], taken: Mapping[str, Any], path: str
) -> tuple[list[str], list[str]]:
    """Name each option of a call by the name it had before GH-5183, with the new one and the call's own value.

    Gives the old names found and what is said of them. A new name the tool does not take is told with the route that
    takes it.
    """
    from wetterdienst.metadata.renamed_options import (  # noqa: PLC0415
        COVERAGE_OPTIONS,
        RENAMED_OPTION_PARAMETERS,
        ROUTES_WITH_COVERAGE,
        coverage_hint,
    )

    renamed = RENAMED_OPTION_PARAMETERS.get(tool, {})
    coverage = COVERAGE_OPTIONS if tool in ROUTES_WITH_COVERAGE else ()
    old = [name for name in unknown if name in renamed or name in coverage]

    def beside(new: str) -> str:
        return "" if new in taken else f", which {tool} does not take: call the REST API ({path})"

    messages = [f"{name} was renamed to {renamed[name]}{beside(renamed[name])}" for name in old if name in renamed]
    if given := {name: arguments[name] for name in old if name in coverage}:
        hint = coverage_hint(given, lambda option, value: f"{option}={value}")
        # the call without the argument is the answer where no share is to be written, unless the server skips anyway
        if "write " in hint:
            hint += beside("min_coverage")
        if "leave it out" in hint:
            hint += f". {_skip_state(_server_skip_options()).removesuffix('.')}"
        messages.append(hint)
    return old, messages


def _refuse_unknown_arguments(provider: OpenAPIProvider, routes: dict[str, _Route]) -> Middleware:
    """Build the middleware that refuses a tool argument the tool does not take.

    A tool's arguments are its REST endpoint's query parameters, and FastMCP sends the endpoint
    only the ones the tool's schema names, dropping the rest: an argument the tool does not take
    never reached the endpoint's refusal, and the call was answered as if it had not been given
    (GH-2479). An argument by a name since renamed is refused naming the new one, where the tool
    takes it, as its endpoint does (GH-2438), and one that was removed with what to do instead (GH-3336).

    The input schemas are left without `additionalProperties: false`: a client checking a call
    against that would refuse a renamed argument itself, without the name it was renamed to.

    The exception is of GH-4318, which took the options that only the REST API needs out of the schemas. `pretty`,
    `width`, `height` and `scale` are no longer arguments of a tool, and a tool whose route took them lets a call go
    that sends them at a value that means nothing: `pretty` at any value, the others as `null` (a client that fills in
    every option with its default does). A `width`, `height` or `scale` with a value is refused, since a model may
    mean something else by it (`height` for `elevation`), and so is a `format` the tool does not offer (a chart,
    `html`, `png`, ..., with where the charts are, instead of the REST answer the call would otherwise get).

    GH-4471 took `min_coverage` and `min_coverage_by` out of `values` the same way: let go as `null` or
    at the value the server uses, refused at any other, with what to do instead (`_refused_skip_options`). So did
    GH-4318 with eleven options no plain request needs (`_UNUSED_OPTIONS`, `_refused_unused_options`).

    So is an object (or a list that holds one) for an argument that is no object (GH-4453): FastMCP sends it as one
    query parameter for each key, so `shape={"format": "png"}` asked the route for `format=png`, past the refusal of
    the format, and any key was a parameter the tool does not declare. Every refusal of a call is in one error.
    """
    from fastmcp.exceptions import ToolError  # noqa: PLC0415
    from fastmcp.server.middleware import Middleware  # noqa: PLC0415

    from wetterdienst.ui.core import (  # noqa: PLC0415
        IGNORED_ESTIMATE_PARAMETERS,
        IGNORED_OF_TOOL,
        RENAMED_REQUEST_PARAMETERS,
        hinted_parameter_message,
        join_names,
        old_names_of_route,
        removed_parameter_message,
        removed_parameter_names,
    )

    class RefuseUnknownArguments(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[Any],
            call_next: CallNext[Any, ToolResult],
        ) -> ToolResult:
            arguments = context.message.arguments or {}
            # a call without arguments has none to refuse, and one to no tool is FastMCP's to refuse
            tool = await provider.get_tool(context.message.name) if arguments else None
            if tool is not None:
                taken = tool.parameters.get("properties", {})
                route = routes.get(tool.name, _Route(f"/api/v1/{tool.name.replace('_', '-')}", frozenset()))
                refused = _refused_formats(tool.name, arguments, taken, route.path)
                # the options of GH-4318 are let go as given where the tool's route took them and they mean nothing
                refused += _refused_image_options(tool.name, arguments, taken, route)
                # and those of GH-4471, where they are what the server does
                refused += _refused_skip_options(tool.name, arguments, route)
                # and the eleven options no plain request needs (GH-4318)
                refused += _refused_unused_options(tool.name, arguments, route)
                # `format` has its refusal; an argument that is an object is sent as its JSON (`_send_objects_as_json`)
                objects = _object_arguments(tool.parameters)
                refused += [
                    f"{name} is not an object argument of {tool.name}: give it a value, not an object, "
                    "as an object is read as arguments of its own"
                    for name, value in arguments.items()
                    if name in taken and name != "format" and name not in objects and _holds_object(value)
                ]
                unknown = [name for name in arguments if name not in taken and name not in route.rest_only]
                # a name the tool's route never had is no old name of one it has (`stations` never took `date`)
                had = old_names_of_route(tool.name)
                renamed = [name for name in unknown if RENAMED_REQUEST_PARAMETERS.get(name) in taken and name in had]
                refused += [f"{name} was renamed to {RENAMED_REQUEST_PARAMETERS[name]}" for name in renamed]
                # a removed name is told only by a tool whose route took it (`glossary` never took `sql`)
                removed = [name for name in unknown if name in removed_parameter_names(tool.name)]
                refused += [removed_parameter_message(name, tool.name) for name in removed]
                hinted = [name for name in unknown if hinted_parameter_message(name, tool.name, tool=True)]
                refused += [hinted_parameter_message(name, tool.name, tool=True) or "" for name in hinted]
                old_options, messages = _refused_old_options(tool.name, unknown, arguments, taken, route.path)
                refused += messages
                told = renamed + removed + hinted + old_options
                if others := [name for name in unknown if name not in told]:
                    verb = "is not an argument" if len(others) == 1 else "are not arguments"
                    refused.append(
                        f"{join_names(others)} {verb} of {tool.name}, which takes {join_names(sorted(taken))}"
                    )
                if refused:
                    raise ToolError("; ".join(refused))
                # a tool passes on none of these, so the route that says they are ignored is told of them here
                if ignored := tuple(
                    name
                    for name in IGNORED_ESTIMATE_PARAMETERS
                    if name in route.rest_only and arguments.get(name) is not None
                ):
                    token = IGNORED_OF_TOOL.set(ignored)
                    try:
                        return await call_next(context)
                    finally:
                        IGNORED_OF_TOOL.reset(token)
            return await call_next(context)

    return RefuseUnknownArguments()


def _require_a_network_for_coverage() -> Middleware:
    """Build the middleware that tells a `coverage` call without `provider` or `network` what to call instead.

    `coverage` listed every provider and its networks until 1.0.0; that is the tool `providers` now (GH-3996), and
    the schema of the tool, which has both arguments required, would only say that one is missing.
    """
    from fastmcp.exceptions import ToolError  # noqa: PLC0415
    from fastmcp.server.middleware import Middleware  # noqa: PLC0415

    from wetterdienst.ui.core import coverage_needs_a_network  # noqa: PLC0415

    class RequireANetworkForCoverage(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[Any],
            call_next: CallNext[Any, ToolResult],
        ) -> ToolResult:
            if context.message.name == "coverage":
                arguments = context.message.arguments or {}
                if not arguments.get("provider") or not arguments.get("network"):
                    refusal = f"{coverage_needs_a_network('the tool `providers`')} (code: network-required)"
                    raise ToolError(refusal)
            return await call_next(context)

    return RequireANetworkForCoverage()


def _is_object(schema: dict[str, Any], definitions: dict[str, Any], seen: frozenset[str] = frozenset()) -> bool:
    """Tell whether a schema says its value may be an object.

    It is one, or one of the options of its `anyOf`, `oneOf` or `allOf` is, or its `$ref` names one, at any depth.
    """
    kind = schema.get("type")
    if kind == "object" or (isinstance(kind, list) and "object" in kind):
        return True
    if (ref := schema.get("$ref")) is not None:
        name = ref.rsplit("/", 1)[-1]
        return name not in seen and name in definitions and _is_object(definitions[name], definitions, seen | {name})
    return any(
        _is_object(option, definitions, seen) for key in ("anyOf", "oneOf", "allOf") for option in schema.get(key, [])
    )


def _object_arguments(schema: dict[str, Any]) -> set[str]:
    """Name the arguments of a tool whose schema says they are an object, whether or not they may also be null."""
    definitions = {**schema.get("$defs", {}), **schema.get("definitions", {})}
    return {name for name, argument in schema.get("properties", {}).items() if _is_object(argument, definitions)}


def _send_objects_as_json(provider: OpenAPIProvider) -> Middleware:
    """Build the middleware that sends an argument that is an object to the endpoint as its JSON text.

    The endpoint takes a mapping (`unit_targets`, `value_limits`, the station distances) as one query parameter holding
    its JSON, and the tool advertises it as an object, which tells a model its shape. FastMCP sends an object as the
    OpenAPI default says, one query parameter for each key (`?temperature=degree_fahrenheit`), which the endpoint
    refuses as parameters it does not take, a 422 (GH-3737). The object is made its JSON text before the call. The
    arguments that are objects are the ones the schema of the tool says so of, so that a mapping a later endpoint
    takes is covered; a JSON text given as the argument is left as it is.
    """
    from fastmcp.server.middleware import Middleware  # noqa: PLC0415

    class SendObjectsAsJson(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[Any],
            call_next: CallNext[Any, ToolResult],
        ) -> ToolResult:
            arguments = context.message.arguments or {}
            # a call without arguments has none to send, and one to no tool is FastMCP's to refuse
            tool = await provider.get_tool(context.message.name) if arguments else None
            if tool is not None:
                objects = _object_arguments(tool.parameters)
                sent = {
                    name: json.dumps(value)
                    for name, value in arguments.items()
                    if name in objects and isinstance(value, dict)
                }
                if sent:
                    message = context.message.model_copy(update={"arguments": {**arguments, **sent}})
                    context = context.copy(message=message)
            return await call_next(context)

    return SendObjectsAsJson()


def _json_list_of_texts(value: Any) -> list[str] | None:  # noqa: ANN401
    """Read a text that is a JSON array of strings as that list; give `None` for anything else (GH-4319).

    A model that is told the type is a list may send the list as its JSON text (`'["daily/kl"]'`). Only an array
    whose items are all strings is read: `'[1, 2]'` and `'[not json'` are no list of texts and stay as given, so the
    route answers them as it would a text.
    """
    if not isinstance(value, str) or not value.lstrip().startswith("["):
        return None
    try:
        items = json.loads(value)
    except ValueError:
        return None
    return items if isinstance(items, list) and all(isinstance(item, str) for item in items) else None


def _read_json_lists() -> Middleware:
    """Build the middleware that reads a JSON array of strings given as a text as the list (`_TEXT_OR_LIST` options).

    The tools take those options as a text or a list (GH-4319). A text that is the JSON of a list is the list, so
    `'["daily/kl", "daily/more_precip"]'` is sent as `["daily/kl", "daily/more_precip"]`, which the transport joins
    with commas, as it does for any list. Any other text is left as it is. The REST API, the command line and Python
    do not read it: it is the tools'.
    """
    from fastmcp.server.middleware import Middleware  # noqa: PLC0415

    class ReadJsonLists(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[Any],
            call_next: CallNext[Any, ToolResult],
        ) -> ToolResult:
            arguments = context.message.arguments or {}
            read = {
                name: items
                for name, value in arguments.items()
                if (context.message.name, name) in _TEXT_OR_LIST_OF
                and (items := _json_list_of_texts(value)) is not None
            }
            if read:
                message = context.message.model_copy(update={"arguments": {**arguments, **read}})
                context = context.copy(message=message)
            return await call_next(context)

    return ReadJsonLists()


# The key of the JSON that carries an answer which is not JSON from the REST app to the tool result.
_BODY_KEY = "x-wetterdienst-body"
# The headers of the REST answer that say whose data it is and what to know about it: for the formats with no body to
# put the `metadata` block in, they are all of it. Carried in the envelope, and told in the result.
_REPORTING_HEADERS = (
    "x-wetterdienst-license",
    "link",
    "x-wetterdienst-attribution",
    "x-wetterdienst-processing",
    "x-wetterdienst-warnings",
    "x-wetterdienst-truncated",
    "x-wetterdienst-forecast-from-now",
    "x-wetterdienst-timeout-partial",
    "x-wetterdienst-values-searched",
    "x-wetterdienst-values-expected",
    "x-wetterdienst-rows-matched",
    "x-wetterdienst-stations-matched",
    "x-wetterdienst-elevation",
    "x-wetterdienst-elevation-corrected",
)


# The media types of the answers that are not JSON and that a tool carries: csv, ndjson and the compact text (GH-4445),
# the data formats.
_CARRIED_MEDIA_TYPES = frozenset({"text/csv", "application/x-ndjson", COMPACT_MEDIA_TYPE})


def _is_json(media_type: str) -> bool:
    return media_type == "application/json" or media_type.endswith("+json")


def _decode(body: bytes, charset: str | None) -> str:
    """Decode a text body with the charset its media type names, UTF-8 where it names none or one unknown."""
    try:
        return body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _carry_bodies_as_json(inner: AsyncBaseTransport, answers: Mapping[str, str] | None = None) -> AsyncBaseTransport:
    """Wrap the transport of the tools so that an answer that is not JSON reaches the tool as JSON that holds it.

    FastMCP's tool for a route reads the answer as JSON. A text body it passes on as text content without structured
    content, which the output schema of the tool refuses ("has an output schema but did not return structured
    content"). So the body is put in a JSON object, `{_BODY_KEY: {"media_type", "size", "headers", "body"}}`, which
    `_return_bodies_as_content` takes apart again into the content block of the result (GH-3464). A failure (not a
    2xx) is left as it is.

    What it carries is text: csv, ndjson and compact, the data formats of a tool that are not JSON. A 2xx of another
    type is no answer of a tool (a chart, or what a route answered to an argument it should not have been given): it is
    an error, a 502 that names the media type, and its body is not decoded, not copied and not passed on (GH-4453; the
    in-process transport holds it whole, nothing here uses it). That is the last line, not the first: a chart format
    and an object for an argument that takes none are refused before the route is called
    (`_refuse_unknown_arguments`, GH-4318, GH-4453), and `tests/ui/test_mcp_formats.py` holds what a tool offers (every
    `format` an enum of the data formats, and no route of the OpenAPI document that a tool is made from declaring
    another media type for a 2xx, which says nothing of what a route answers without declaring it).
    """
    import httpx2  # noqa: PLC0415

    class CarryBodiesAsJson(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            response = await inner.handle_async_request(request)
            media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if not 200 <= response.status_code < 300 or not media_type or _is_json(media_type):
                return response
            if media_type not in _CARRIED_MEDIA_TYPES:
                # the body is not decoded, not copied and not passed on: no tool answers it (a chart, or what an
                # argument made the route answer)
                await response.aclose()
                # what the tool that was called answers: `interpolate` and `summarize` have no ndjson (GH-4469)
                answers_of_tool = (answers or {}).get(
                    request.url.path, "a tool answers json, geojson, csv, ndjson or compact"
                )
                text = f"The REST API answered {media_type}, which a tool does not carry: {answers_of_tool}."
                # plain text, as the REST app answers a tool's failures: FastMCP quotes a JSON string
                return httpx2.Response(
                    502,
                    headers={"content-type": "text/plain; charset=utf-8"},
                    content=text.encode("utf-8"),
                    request=request,
                )
            body = await response.aread()
            await response.aclose()
            envelope = {
                _BODY_KEY: {
                    "media_type": media_type,
                    "size": len(body),
                    "headers": {
                        name: response.headers[name] for name in _REPORTING_HEADERS if name in response.headers
                    },
                    "body": _decode(body, response.charset_encoding),
                }
            }
            return httpx2.Response(
                response.status_code,
                headers={"content-type": "application/json"},
                content=json.dumps(envelope).encode("utf-8"),
                request=request,
            )

        async def aclose(self) -> None:
            await inner.aclose()

    return CarryBodiesAsJson()


def _report_of(headers: dict[str, str]) -> dict[str, Any]:  # noqa: C901
    """Read the licence, credit line, processing note and warnings off the headers of an answer, as text."""
    report: dict[str, Any] = {}
    if license_ := headers.get("x-wetterdienst-license"):
        report["license"] = unquote(license_)
        if (link := headers.get("link")) and link.startswith("<") and ">" in link:
            report["license_url"] = link[1 : link.index(">")]
    if attribution := headers.get("x-wetterdienst-attribution"):
        report["attribution"] = unquote(attribution)
    if processing := headers.get("x-wetterdienst-processing"):
        report["processing_note"] = unquote(processing)
    if warnings := headers.get("x-wetterdienst-warnings"):
        report["warnings"] = [code.strip() for code in warnings.split(",") if code.strip()]
    if truncated := headers.get("x-wetterdienst-truncated"):
        report["truncated"] = unquote(truncated)
    if started := headers.get("x-wetterdienst-forecast-from-now"):
        report["forecast_from_now"] = unquote(started)
    if partial := headers.get("x-wetterdienst-timeout-partial"):
        report["timeout_partial"] = unquote(partial)
    # how many stations match a list of stations, which a CSV has no block to carry (`counts.stations_matched`)
    if stations_matched := headers.get("x-wetterdienst-stations-matched"):
        report["stations_matched"] = stations_matched
    # the elevation an estimate was made at and what was corrected for it, which a CSV has no block to carry
    if elevation := headers.get("x-wetterdienst-elevation"):
        report["elevation"] = elevation
    if corrected := headers.get("x-wetterdienst-elevation-corrected"):
        report["elevation_corrected"] = [name for name in corrected.split(",") if name]
    # what the row options searched, which a CSV has no block to carry (`metadata.search` of the JSON answers)
    if searched := headers.get("x-wetterdienst-values-searched"):
        report["values_searched"] = searched
        if expected := headers.get("x-wetterdienst-values-expected"):
            report["values_expected"] = expected
        if matched := headers.get("x-wetterdienst-rows-matched"):
            report["rows_matched"] = matched
    return report


def _sentence_of(media_type: str, size: int, report: dict[str, Any]) -> str:
    """Tell what the answer is and whose, in the sentence that stands as the structured content of the result.

    The body follows the sentence in the structured content, which the sentence says, so that a reader of the
    structured content alone does not look for a content block it cannot see.
    """
    sentence = (
        f"The answer is {media_type} ({size:,} bytes) and follows below (it is also the text content of this result)."
    )
    if "license" in report:
        url = f" ({report['license_url']})" if "license_url" in report else ""
        sentence += f" Licence: {report['license']}{url}."
    if "attribution" in report:
        sentence += f" Attribution: {report['attribution'].rstrip('.')}."
    if "processing_note" in report:
        sentence += f" {report['processing_note']}"
    if "warnings" in report:
        sentence += f" Warnings: {', '.join(report['warnings'])}."
    if "truncated" in report:
        sentence += f" Truncated: {report['truncated']}"
    if "forecast_from_now" in report:
        sentence += f" Forecast: {report['forecast_from_now']}"
    if "timeout_partial" in report:
        sentence += f" Partial: {report['timeout_partial']}"
    return sentence + _findings_sentence(report)


def _findings_sentence(report: dict[str, Any]) -> str:
    """Tell what the answer found: the stations matched, the elevation of an estimate, what the row options searched."""
    sentence = ""
    if "stations_matched" in report:
        sentence += f" Stations matched: {report['stations_matched']}."
    if "elevation" in report:
        sentence += f" Elevation: {report['elevation']} m."
    if "elevation_corrected" in report:
        sentence += f" Corrected for the elevation: {', '.join(report['elevation_corrected'])}."
    if "values_searched" in report:
        of = f" of {report['values_expected']} expected" if "values_expected" in report else ""
        sentence += (
            f" Searched: {report['values_searched']} values{of}; {report.get('rows_matched', '?')} rows matched "
            "the options."
        )
    return sentence


def structured_size(media_type: str, body: str, headers: dict[str, str]) -> int:
    """Count the characters of the structured content a client gets for an answer whose `body` is text of `media_type`.

    For data that is not JSON (csv, ndjson) the structured content is `{"result": <text>}`, where the text is the
    sentence of the answer (`_sentence_of`, which `_return_bodies_as_content` builds from the same `headers` the REST
    app sent), a blank line and the body. It reaches the client as JSON, where every newline and quote of the text is
    an escape of two characters, so that is what is counted: compact, with each character that is not ASCII as it is,
    as the client reads it. It is what `ui.budget` holds to its budget (GH-4022, GH-4029).

    The compact text has no sentence in front: its header carries the licence, the credit line, the processing note and
    the warnings, so the structured content is the body itself (GH-4445).
    """
    if media_type == COMPACT_MEDIA_TYPE:
        return len(json.dumps({"result": body}, separators=(",", ":"), ensure_ascii=False))
    size = len(body.encode("utf-8"))
    sentence = _sentence_of(media_type, size, _report_of(headers))
    return len(json.dumps({"result": f"{sentence}\n\n{body}"}, separators=(",", ":"), ensure_ascii=False))


def _envelope_of(result: ToolResult) -> dict[str, Any] | None:
    """Find the body `_carry_bodies_as_json` put in the structured content of a tool result, None if there is none."""
    structured = result.structured_content
    if not isinstance(structured, dict):
        return None
    # wrapped as `result` where the tool has an output schema that says so
    candidate = structured.get(_BODY_KEY)
    if candidate is None and isinstance(structured.get("result"), dict):
        candidate = structured["result"].get(_BODY_KEY)
    return candidate if isinstance(candidate, dict) else None


def _return_bodies_as_content(provider: OpenAPIProvider) -> Middleware:
    """Build the middleware that makes the body of an answer that is not JSON the content of the tool result.

    The body (csv, ndjson) is a text content block, as the REST API answers it. The structured content, which the
    output schema of a tool requires, is a sentence about the answer, with its licence, attribution, processing note
    and warnings, which the REST API sends in headers for these formats: the schema of every tool that has one admits a
    string as its `result` (the `str` of the REST route's response model). The sentence is followed by the body itself,
    since a client may hand the model the structured content alone (Claude Code does, and the rows of a csv never
    reached it, GH-4017); a client that reads the content blocks has the same text there, so the body is twice in the
    result. The report, structured, is in the `_meta` of the result under `wetterdienst`.
    """
    from fastmcp.server.middleware import Middleware  # noqa: PLC0415
    from fastmcp.tools import ToolResult  # noqa: PLC0415
    from mcp_types import TextContent  # noqa: PLC0415

    class ReturnBodiesAsContent(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[Any],
            call_next: CallNext[Any, ToolResult],
        ) -> ToolResult:
            result = await call_next(context)
            envelope = _envelope_of(result)
            if envelope is None:
                return result
            media_type, body, size = envelope["media_type"], envelope["body"], envelope["size"]
            block = TextContent(type="text", text=body)
            report = _report_of(envelope["headers"])
            tool = await provider.get_tool(context.message.name)
            structured = None
            if tool is not None and tool.output_schema is not None:
                # A client may hand the model the structured content and not the content blocks (Claude Code does:
                # a result with both reaches the model as the structured content alone, so the rows of a csv were
                # lost behind the sentence, GH-4017). The schema admits a string, so the data is repeated in it.
                # the compact text says it all itself, in its header: no sentence in front of it
                structured = {
                    "result": body
                    if media_type == COMPACT_MEDIA_TYPE
                    else f"{_sentence_of(media_type, size, report)}\n\n{body}"
                }
            # also where the tool has no output schema to put the sentence in
            return ToolResult(
                content=[block], structured_content=structured, meta={"wetterdienst": report} if report else None
            )

    return ReturnBodiesAsContent()


def build_mcp_server(rest_app: FastAPI) -> FastMCP:
    """Build the wetterdienst MCP server from the REST API app.

    Wraps every data endpoint as an MCP tool and attaches the workflow ``instructions``, clean tool
    names and the noise-endpoint exclusions described in the module docstring.

    This drives the ``OpenAPIProvider`` directly (rather than ``FastMCP.from_fastapi``) so the route
    maps, tool names and lifespan can be configured in one place. Output validation is left on (the
    default): the endpoints' ``response_model`` types match what they actually serialise, so FastMCP
    derives accurate output schemas and validating the results catches real drift.
    """
    from contextlib import asynccontextmanager  # noqa: PLC0415

    import httpx2  # noqa: PLC0415
    from fastmcp import FastMCP  # noqa: PLC0415
    from fastmcp.server.providers.openapi import MCPType, OpenAPIProvider, RouteMap  # noqa: PLC0415

    route_maps = [RouteMap(pattern=pattern, mcp_type=MCPType.EXCLUDE) for pattern in _EXCLUDE_PATTERNS]
    # httpx2, not httpx: FastMCP 4 types ``OpenAPIProvider.client`` as ``httpx2.AsyncClient`` and
    # drives it directly, so the two clients are not interchangeable here. The requests are marked so
    # the REST app leaves them out of fastapi's telemetry (GH-2432)
    #
    # `raise_app_exceptions=False`: an exception no endpoint handled is answered by the app as its
    # 500 problem, a fixed sentence, as it is over HTTP. The default raises it into FastMCP, whose
    # tool error then carries the exception's own text -- a path of the server, say -- which the
    # REST API deliberately hides (GH-2767, GH-2984)
    spec = rest_app.openapi()
    slim = _slim_for_tools(spec)
    client = httpx2.AsyncClient(
        transport=_carry_bodies_as_json(
            httpx2.ASGITransport(app=_mark_tool_requests(rest_app), raise_app_exceptions=False),
            _answers_of_tools(slim),
        ),
        base_url=_ASGI_BASE_URL,
    )
    provider = OpenAPIProvider(
        openapi_spec=slim,
        client=client,
        route_maps=route_maps,
        mcp_names=_TOOL_NAMES,
        mcp_component_fn=_annotate_tool,
    )

    @asynccontextmanager
    async def lifespan(_server: FastMCP):  # noqa: ANN202
        # Tie the in-process httpx2 client to the server lifespan so it is closed on shutdown; this
        # lifespan is composed into the REST app's lifespan when the MCP endpoint is mounted (see restapi.py).
        try:
            yield
        finally:
            await client.aclose()

    # `version` is the wetterdienst version rather than FastMCP's: left unset, a client's
    # server info reports the FastMCP release as the server's own version.
    return FastMCP(
        name="Wetterdienst",
        version=__version__,
        instructions=INSTRUCTIONS,
        providers=[provider],
        lifespan=lifespan,
        middleware=[
            _refuse_unknown_arguments(provider, _routes_of_tools(spec)),
            _require_a_network_for_coverage(),
            _send_objects_as_json(provider),
            _read_json_lists(),
            _return_bodies_as_content(provider),
        ],
    )
