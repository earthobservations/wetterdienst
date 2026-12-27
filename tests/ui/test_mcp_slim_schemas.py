# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The input schemas of the MCP tools lack the options that only the REST API needs (GH-4318, GH-4471).

The size and scale of a chart image, `pretty` and the formats of a chart (html, png, jpg, webp, svg, pdf) are of no use
to a model that reads JSON, and were in the schema of every session. The REST API, the command line and Python keep
them. A call that still sends one is answered or refused as `ui.mcp._refuse_unknown_arguments` says: `pretty` at any
value and `width`, `height` and `scale` as `null` (the default they had) are let go, by a tool whose route took them; a
`width`, `height` or `scale` with a value, and a `format` the tool does not offer, are refused, with every other
refusal of the call in the same error. `skip_empty`, `skip_threshold` and `skip_criteria` (`values`, GH-4471) are let
go as `null` or as the value the server uses (its `WD_TS_SKIP_*`) and refused at any other; so are the twelve options
that no plain request needs (`_UNUSED_OPTIONS`, GH-4318), where a value that changes nothing (the server's own, the mode
the check has anyway, an empty `limits`) is let go and any other refused.

Offline: the REST app is stood in for by one that answers every route with a csv and records the request it got, so
that what is held is what the tool sends.
"""

from __future__ import annotations

import asyncio
import functools
import json
from typing import TYPE_CHECKING, Any

import pytest

pytest.importorskip("fastmcp")

from fastapi import FastAPI, Request, Response
from fastmcp import Client

from tests.ui.test_mcp_formats import _argument_for, _calls
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import (
    _CHART_FORMATS,
    _CHART_TOOLS,
    _REST_ONLY_ARGUMENTS,
    _TOOL_NAMES,
    _UNUSED_OPTIONS,
    _routes_of_tools,
    build_mcp_server,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: the formats a tool answers: data
DATA_FORMATS = {"json", "geojson", "csv", "ndjson"}
#: `values` has the compact text beside them (GH-4445); the other tools get it as their builders land
VALUES_FORMATS = DATA_FORMATS | {"compact"}


@functools.cache
def _tools() -> dict[str, Any]:
    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    return asyncio.run(listed())


def _route_of(name: str) -> dict[str, Any]:
    """Give the operation of the REST route a tool is generated from, as the REST app documents it."""
    path = f"/api/v1/{name.replace('_', '-')}"
    return restapi.app.openapi()["paths"][path]["get"]


def _query_parameters(name: str) -> dict[str, Any]:
    return {p["name"]: p for p in _route_of(name)["parameters"] if p["in"] == "query"}


def _stand_in() -> tuple[FastAPI, list[Mapping[str, str]]]:
    """Build a REST app with the routes of the real one that answers each with a csv, and the requests it got."""
    seen: list[Mapping[str, str]] = []
    app = FastAPI()
    app.openapi = restapi.app.openapi  # ty: ignore[invalid-assignment]

    @app.api_route("/{path:path}", methods=["GET"])
    def answer(path: str, request: Request) -> Response:  # noqa: ARG001
        seen.append(dict(request.query_params))
        return Response("a,b\n1,2\n", media_type="text/csv", headers={"X-Wetterdienst-License": "CC-BY-4.0"})

    return app, seen


def _required(tool: str) -> dict[str, Any]:
    """Give the arguments a call of the tool needs, from its input schema."""
    schema = _tools()[tool].input_schema
    return {name: _argument_for(schema["properties"][name]) for name in schema.get("required", ())}


#: the arguments a call of `values` needs, in csv, which the stand-in answers
_VALUES_CALL = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary/temperature_air_mean_2m",
    "stations": "01048",
    "format": "csv",
}


def test_no_tool_takes_an_option_that_only_rest_needs() -> None:
    """The input schema of no tool has `pretty`, the size of an image or a skip option, nor offers a chart."""
    tools = _tools()

    assert set(tools) == set(_TOOL_NAMES.values())
    for name, tool in tools.items():
        properties = tool.input_schema.get("properties", {})
        assert not _REST_ONLY_ARGUMENTS & set(properties), name
        if "format" in properties:
            formats = set(properties["format"]["enum"])
            assert formats <= VALUES_FORMATS, name
            assert formats, name
            # the description does not offer what the tool no longer answers
            for word in ("chart", "png", "html", "svg", "pdf", "image"):
                assert word not in properties["format"]["description"].lower(), (name, word)
    # the two listings offer the formats of data and the compact text too (GH-4445, GH-4513)
    assert set(tools["stations"].input_schema["properties"]["format"]["enum"]) == VALUES_FORMATS
    assert set(tools["values"].input_schema["properties"]["format"]["enum"]) == VALUES_FORMATS


def test_the_tools_keep_every_other_option_of_their_route() -> None:
    """A tool is its route without the options above, and without the formats of a chart: nothing else is dropped."""
    for name, tool in _tools().items():
        route = _query_parameters(name)
        assert set(tool.input_schema.get("properties", {})) == set(route) - _REST_ONLY_ARGUMENTS, name
        if "format" in route:
            assert set(tool.input_schema["properties"]["format"]["enum"]) == set(
                route["format"]["schema"]["enum"]
            ) - set(_CHART_FORMATS), name
    # the box of the stations is no image margin
    values = _tools()["values"].input_schema["properties"]
    assert {"left", "right", "top", "bottom"} <= set(values)


def test_rest_keeps_the_options_and_the_charts_and_building_a_server_does_not_change_its_document() -> None:
    """The REST document has them still, after a server was built from it: the tools are made from a copy."""
    build_mcp_server(restapi.app)
    for name in ("stations", "values", "interpolate", "summarize"):
        route = _query_parameters(name)
        assert {"pretty", "width", "height", "scale"} <= set(route), name
        assert set(_CHART_FORMATS) <= set(route["format"]["schema"]["enum"]), name
        assert "chart" in route["format"]["schema"]["description"], name
    for name in ("coverage", "providers", "history", "alerts", "storm_cells", "kostra", "station_ids", "statistics"):
        assert "pretty" in _query_parameters(name), name


def test_the_tools_that_the_refusal_points_to_rest_for_are_those_whose_route_draws_a_chart() -> None:
    """`_CHART_TOOLS` is held to the routes: a tool is told "charts are drawn by the REST API" where they are."""
    draws = {
        name
        for name in _TOOL_NAMES.values()
        if _CHART_FORMATS[0] in _query_parameters(name).get("format", {}).get("schema", {}).get("enum", ())
    }

    assert draws == _CHART_TOOLS


# --- the options a call may still send -------------------------------------------------------------------------------

#: the checks of which the tools no longer take the mode (GH-4318); `range` keeps its
_UNUSED_CHECKS = ("consistency", "elevation", "floor", "limits", "relations", "source", "step", "stuck")

#: the options of `_REST_ONLY_ARGUMENTS` each route has, as the tools were made before GH-4318 and as the REST API has
#: them still. A route that later gets an option of one of these names does not have it dropped from its tool without
#: a failing test: `test_the_names_are_dropped_where_the_table_says_and_mean_what_they_did` is it, until someone has
#: read what the option means
_OLD_OPTIONS_OF_TOOL: dict[str, set[str]] = {
    "stations": {"pretty", "width", "height", "scale", "station_window_end_buffer"},
    "values": {
        "pretty",
        "width",
        "height",
        "scale",
        "skip_empty",
        "skip_threshold",
        "skip_criteria",
        "station_window_end_buffer",
        "limits",
        *(f"plausibility_{check}" for check in _UNUSED_CHECKS),
    },
    "interpolate": {
        "pretty",
        "width",
        "height",
        "scale",
        "min_gain_of_value_pairs",
        "num_additional_stations",
        "use_nearby_station_distance",
    },
    "summarize": {
        "pretty",
        "width",
        "height",
        "scale",
        "min_gain_of_value_pairs",
        "num_additional_stations",
    },
    "coverage": {"pretty"},
    "providers": {"pretty"},
    "station_ids": {"pretty"},
    "history": {"pretty"},
    "alerts": {"pretty"},
    "storm_cells": {"pretty"},
    "kostra": {"pretty"},
    "statistics": {"pretty"},
    "auth": set(),
    "glossary": set(),
    "issues": set(),
}

#: what the REST API says each of them is
_MEANING = {
    "pretty": "Pretty-print JSON/GeoJSON output.",
    "width": "Width of the rendered chart image in pixels.",
    "height": "Height of the rendered chart image in pixels.",
    "scale": "Scale factor of the rendered chart image.",
    "skip_empty": (
        "Skip stations whose coverage falls below `skip_threshold`. "
        "Default: the server's WD_TS_SKIP_EMPTY if set, else false."
    ),
    "skip_threshold": (
        "Coverage fraction below which a station is skipped (requires `skip_empty`). "
        "Default: the server's WD_TS_SKIP_THRESHOLD if set, else 0.95."
    ),
    "skip_criteria": (
        "Aggregation over the requested parameters' coverage: min, mean or max. "
        "Default: the server's WD_TS_SKIP_CRITERIA if set, else min."
    ),
    # the options of GH-4318: the start of what the REST API says of each, which its description must begin with
    "station_window_end_buffer": "How many days after the end its catalogue publishes a station is still kept",
    "limits": "Bounds you set per parameter, `{name: [low, high]}`, for the plausibility check `limits`.",
    "min_gain_of_value_pairs": "Ignored, and removed in 1.0",
    "num_additional_stations": "Ignored, and removed in 1.0",
    "use_nearby_station_distance": "Use a nearby station's values directly when it is within this distance (km)",
    **{f"plausibility_{check}": f"What the check `{check}` does to " for check in _UNUSED_CHECKS},
}


def test_the_names_are_dropped_where_the_table_says_and_mean_what_they_did() -> None:
    """A name is dropped from the tools whose routes have it, and each means what the REST API says of it.

    The set of names is only a list to look for: an option that a later route names `height` (the height of a mast,
    say) is no image height, and must not be dropped from its tool and let go. It fails here instead.
    """
    assert set(_OLD_OPTIONS_OF_TOOL) == set(_TOOL_NAMES.values())
    for name, expected in _OLD_OPTIONS_OF_TOOL.items():
        route = _query_parameters(name)
        assert set(route) & _REST_ONLY_ARGUMENTS == expected, name
        for option in expected:
            assert route[option]["description"].startswith(_MEANING[option]), (name, option)
    routes = _routes_of_tools(restapi.app.openapi())
    assert {name: set(route.rest_only) for name, route in routes.items()} == _OLD_OPTIONS_OF_TOOL
    assert {name: route.path for name, route in routes.items()} == {
        name: f"/api/v1/{name.replace('_', '-')}" for name in _TOOL_NAMES.values()
    }


def test_the_old_schemas_had_no_default_for_the_size_options_but_null() -> None:
    """The three had no default: a client that fills in the old schema's defaults sends nothing, or `null`."""
    for name in ("stations", "values", "interpolate", "summarize"):
        route = _query_parameters(name)
        for option in ("width", "height", "scale"):
            schema = route[option]["schema"]
            assert "default" not in schema, (name, option)
            assert {"type": "null"} in schema["anyOf"], (name, option)
        assert route["pretty"]["schema"]["default"] is False, name


def test_an_option_that_means_nothing_is_let_go_and_never_sent_to_the_route() -> None:
    """`pretty` at any value and the size options as `null` are answered as a call without, and are not sent.

    A client that fills in every option with its default sends `pretty=false` and, for the three that had none,
    `null`; refusing them would break a call that works. For a data format they change nothing of the answer.
    """
    app, seen = _stand_in()
    nulls = {"width": None, "height": None, "scale": None}
    calls = [
        ("values", _VALUES_CALL),
        ("values", {**_VALUES_CALL, "pretty": True, **nulls}),
        ("values", {**_VALUES_CALL, "pretty": False}),
        ("values", {**_VALUES_CALL, "pretty": "maybe"}),
    ]

    answers = _calls(app, calls)

    for result, _ in answers:
        assert not result.is_error, result.content
        assert result.content[0].text == answers[0][0].content[0].text
    assert len(seen) == len(calls)
    assert all(request == seen[0] for request in seen)
    assert not _REST_ONLY_ARGUMENTS & set(seen[0])
    assert seen[0]["format"] == "csv"


def _matrix() -> list[tuple[str, str, bool]]:
    """Give each tool with each of the four names, and whether the route of the tool had it."""
    return [
        (tool, option, option in _OLD_OPTIONS_OF_TOOL[tool])
        for tool in _TOOL_NAMES.values()
        for option in sorted(_REST_ONLY_ARGUMENTS)
    ]


def test_an_option_is_let_go_only_by_a_tool_whose_route_took_it() -> None:
    """`pretty` is let go by the tools that took it and refused by `glossary`, `auth` and `issues`, as on main.

    The option is given a value that means nothing (`pretty=true`, `null` for the others). A tool that lets it go
    reaches the route without it; any other refuses it as an argument it does not take. So a set applied to every tool,
    or to the tools that draw a chart only, fails here.
    """
    app, seen = _stand_in()
    matrix = _matrix()
    calls = [{**_required(tool), option: True if option == "pretty" else None} for tool, option, _ in matrix]

    async def call() -> list[tuple[int, str]]:
        """Give for each call how many requests the route had got by then, and what the tool refused with."""
        outcomes = []
        async with Client(build_mcp_server(app)) as client:
            for (tool, _option, _took), arguments in zip(matrix, calls, strict=True):
                refusal = ""
                try:
                    result = await client.call_tool(tool, arguments, raise_on_error=False)
                    refusal = result.content[0].text if result.is_error else ""
                except RuntimeError:
                    # the stand-in's csv is no answer a tool of another format admits: the route was reached
                    pass
                outcomes.append((len(seen), refusal))
        return outcomes

    outcomes = asyncio.run(call())

    before = 0
    for (tool, option, took), (count, refusal) in zip(matrix, outcomes, strict=True):
        if took:
            assert count == before + 1, (tool, option, refusal)
            assert option not in seen[before], (tool, option)
        else:
            assert count == before, (tool, option)
            assert refusal.startswith(f"{option} is not an argument of {tool}, which takes "), (tool, option, refusal)
        before = count


_SIZE_MEANING = {"width": "width in pixels", "height": "height in pixels", "scale": "scale factor"}


@pytest.mark.parametrize(
    ("tool", "option", "value"),
    [
        ("values", "width", 800),
        ("values", "scale", 2.0),
        ("stations", "height", 600),
        ("interpolate", "width", 1),
        ("summarize", "scale", 0),
        ("values", "height", ""),
    ],
)
def test_a_size_option_with_a_value_is_refused_naming_the_route_that_takes_it(
    tool: str,
    option: str,
    value: Any,  # noqa: ANN401
) -> None:
    """A value is no default: it may mean something else to the model, so the call fails and nothing is requested."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [(tool, {**_required(tool), option: value})])

    assert result.is_error
    assert result.content[0].text == (
        f"{option} is not an argument of {tool}: it was the {_SIZE_MEANING[option]} of a chart image, "
        f"and the tool answers data only. Charts are drawn by the REST API: /api/v1/{tool} takes {option}."
    )
    assert seen == []


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_a_height_is_refused_naming_elevation_where_the_tool_takes_it(tool: str) -> None:
    """A model that sends `height=800` to a point tool may mean the elevation: it is told so, not let go.

    Let go, it was silently ignored: the answer was that of the elevation of the stations (2.47 °C against 6.15 °C
    in a live check of `interpolate`).
    """
    app, seen = _stand_in()

    ((point, _), (values, _)) = _calls(
        app, [(tool, {**_required(tool), "height": 800}), ("values", {**_VALUES_CALL, "height": 800})]
    )

    assert point.is_error
    assert point.content[0].text.endswith(" The height of the point above sea level is the argument elevation.")
    assert "elevation" in _tools()[tool].input_schema["properties"]
    assert values.is_error
    assert "elevation" not in values.content[0].text
    assert seen == []


# --- the formats a tool does not offer -------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", _CHART_FORMATS)
def test_a_chart_format_is_refused_where_it_would_have_been_answered_with_an_image(fmt: str) -> None:
    """The error names the format, what the tool answers and the REST route that draws charts; nothing is requested."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "format": fmt})])

    assert result.is_error
    assert result.content[0].text == (
        f"format={fmt} is not offered by the tool values, which answers json, geojson, csv, ndjson or compact. "
        f"Charts are drawn by the REST API: /api/v1/values takes format={fmt}."
    )
    assert seen == []


def test_a_chart_format_of_a_tool_whose_route_never_drew_one_is_refused_without_a_pointer_to_rest() -> None:
    """`alerts` never offered a chart: the call is refused naming what it answers, and REST is not said to draw it."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("alerts", {"format": "png", "latitude": 54.3, "longitude": 10.1})])

    assert result.is_error
    assert (
        result.content[0].text
        == "format=png is not offered by the tool alerts, which answers json, geojson, csv or compact."
    )
    assert seen == []


@pytest.mark.parametrize(
    ("tool", "fmt", "chart"),
    [
        ("values", "xml", None),
        ("values", "PNG", "png"),
        ("values", "jpeg", None),
        ("values", " png", "png"),
        ("values", "Svg ", "svg"),
        ("values", "", None),
        ("interpolate", "ndjson", None),
        ("summarize", "ndjson", None),
        ("stations", "PDF", "pdf"),
    ],
)
def test_a_format_the_tool_does_not_offer_is_refused_by_the_tool_not_left_to_the_route(
    tool: str, fmt: str, chart: str | None
) -> None:
    """Any `format` outside the list of the tool is its refusal, which lists what the tool answers.

    The route's 422 lists html, png, jpg, webp, svg and pdf as valid, which they are not for a tool, and offers ndjson
    to `interpolate`, which does not answer it. Only a chart format, compared without case and whitespace, is pointed
    to the REST API.
    """
    app, seen = _stand_in()
    offered = _tools()[tool].input_schema["properties"]["format"]["enum"]
    answers = f"{', '.join(offered[:-1])} or {offered[-1]}"

    ((result, _),) = _calls(app, [(tool, {**_required(tool), "format": fmt})])

    assert result.is_error
    expected = f"format={fmt} is not offered by the tool {tool}, which answers {answers}."
    if chart is not None:
        expected += f" Charts are drawn by the REST API: /api/v1/{tool} takes format={chart}."
    assert result.content[0].text == expected
    assert "422" not in result.content[0].text
    assert seen == []


@pytest.mark.parametrize(
    ("given", "refused"),
    [(["png"], ["png"]), (["json", "png"], ["png"]), (["csv", "xml", "svg"], ["xml", "svg"])],
)
def test_each_element_of_a_format_given_as_a_list_is_checked(given: list[str], refused: list[str]) -> None:
    """A list reaches the route as one `format` for each element, so a chart in it would have been answered."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "format": given})])

    assert result.is_error
    text = result.content[0].text
    for fmt in refused:
        assert f"format={fmt} is not offered by the tool values" in text
    assert text.count("is not offered") == len(refused)
    assert seen == []


def test_a_list_of_formats_the_tool_offers_is_left_to_the_route() -> None:
    """Every element offered: the tool refuses nothing (what the route makes of a list is its own)."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "format": ["csv"]})])

    assert not result.is_error, result.content
    assert seen[0]["format"] == "csv"


def test_the_refusals_of_a_call_are_one_error() -> None:
    """A format, a size, a renamed name and an unknown one are told together, not the first and then the next."""
    app, seen = _stand_in()
    arguments = {**_VALUES_CALL, "format": "png", "width": 100, "bogus": 1, "date": "2020"}

    ((result, _),) = _calls(app, [("values", arguments)])

    assert result.is_error
    parts = result.content[0].text.split("; ")
    assert parts[0].startswith("format=png is not offered by the tool values")
    assert parts[1].startswith("width is not an argument of values: it was the width in pixels")
    assert any(part.startswith("date ") for part in parts)
    assert any(part.startswith("bogus is not an argument of values, which takes ") for part in parts)
    assert len(parts) == 4
    assert seen == []


def test_an_argument_that_is_unknown_is_refused_with_the_dropped_ones_let_go() -> None:
    """`pretty` next to a name that is none is not what the error names: the tool is no more lenient for it."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "pretty": True, "bogus": 1})])

    assert result.is_error
    assert result.content[0].text.startswith("bogus is not an argument of values, which takes ")
    assert "pretty" not in result.content[0].text
    assert seen == []


def test_a_tool_that_never_took_a_format_still_refuses_it() -> None:
    """`auth` has no `format`: `format=png` is an argument it does not take (`glossary` and `issues` have one now)."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("auth", {"provider": "dwd", "network": "observation", "format": "png"})])

    assert result.is_error
    assert result.content[0].text.startswith("format is not an argument of auth, which takes ")
    assert seen == []


# --- the options that leave a station out (GH-4471) ------------------------------------------------------------------

_SKIP_OPTIONS = ("skip_empty", "skip_threshold", "skip_criteria")
#: the default each had, which a call may still send
_SKIP_DEFAULTS = {"skip_empty": False, "skip_threshold": 0.95, "skip_criteria": "min"}


def test_no_tool_schema_instruction_or_description_names_a_skip_option() -> None:
    """The three options are in the input schema of no tool, and no text the server hands a client names them."""
    server = build_mcp_server(restapi.app)

    for name, tool in _tools().items():
        assert not set(_SKIP_OPTIONS) & set(tool.input_schema.get("properties", {})), name
        for option in _SKIP_OPTIONS:
            assert option not in json.dumps(tool.input_schema), (name, option)
            assert option not in (tool.description or ""), (name, option)
    for option in _SKIP_OPTIONS:
        assert option not in (server.instructions or ""), option


def test_only_values_had_the_skip_options_and_rest_still_takes_them_with_the_defaults_the_tool_lets_go() -> None:
    """One route has them: the REST API documents them still, with the defaults a client may send."""
    holders = {name for name in _TOOL_NAMES.values() if set(_SKIP_OPTIONS) & set(_query_parameters(name))}
    assert holders == {"values"}
    route = _query_parameters("values")
    assert {name: route[name]["schema"]["default"] for name in _SKIP_OPTIONS} == _SKIP_DEFAULTS


def test_a_skip_option_at_the_servers_value_or_null_is_answered_as_a_call_without_and_is_not_sent() -> None:
    """A client that fills in the old schema's defaults is not refused for it, and the route never sees them."""
    app, seen = _stand_in()
    calls = [
        ("values", _VALUES_CALL),
        ("values", {**_VALUES_CALL, **_SKIP_DEFAULTS}),
        ("values", {**_VALUES_CALL, "skip_empty": None, "skip_threshold": None, "skip_criteria": None}),
        ("values", {**_VALUES_CALL, "skip_empty": False}),
        ("values", {**_VALUES_CALL, "skip_empty": "false", "skip_threshold": "0.95", "skip_criteria": "min"}),
    ]

    answers = _calls(app, calls)

    for result, _ in answers:
        assert not result.is_error, result.content
        assert result.content[0].text == answers[0][0].content[0].text
    assert len(seen) == len(calls)
    assert all(request == seen[0] for request in seen)
    assert not set(_SKIP_OPTIONS) & set(seen[0])


@pytest.mark.parametrize("spelled", ["false", "False", " FALSE ", "0", "no", "No", "off", "OFF", "f", "n", " n "])
def test_a_false_spelled_as_the_route_reads_it_is_the_default_of_skip_empty(spelled: str) -> None:
    """Pydantic's false spellings (as REST's query parser takes them) are let go like `false`: nothing is sent."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "skip_empty": spelled})])

    assert not result.is_error, result.content
    assert "skip_empty" not in seen[0]


@pytest.mark.parametrize("spelled", ["true", "yes", "on", "1", "t", "y", "maybe", "", "2"])
def test_a_true_or_unknown_spelling_is_refused_where_the_server_skips_nothing(spelled: str) -> None:
    """Only the false spellings are the default: any other is refused, a true one included."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "skip_empty": spelled})])

    assert result.is_error
    assert result.content[0].text.startswith("skip_empty is not an argument of values: ")
    assert seen == []


#: what a call gets from a server with the defaults, and what it says of the option, as a refusal tells it
_NO_STATION_LEFT_OUT = "This server leaves out no station: the answer has each station asked for, with the rows it has."
_COUNT_YOURSELF = (
    "To get the result asked for, count each station's readings against what the window holds and leave out those "
    "below the share wanted, or call the REST API: /api/v1/values takes {option}."
)


@pytest.mark.parametrize(
    ("option", "value", "was"),
    [
        (
            "skip_empty",
            True,
            "left out the stations whose readings cover less of the window than `skip_threshold` asks",
        ),
        ("skip_empty", 0, "left out the stations whose readings cover less of the window than `skip_threshold` asks"),
        (
            "skip_empty",
            "maybe",
            "left out the stations whose readings cover less of the window than `skip_threshold` asks",
        ),
        ("skip_threshold", "0.5", "set the share of the window a station's readings had to cover to stay in"),
        ("skip_threshold", "x", "set the share of the window a station's readings had to cover to stay in"),
        ("skip_threshold", 0.5, "set the share of the window a station's readings had to cover to stay in"),
        ("skip_threshold", 1, "set the share of the window a station's readings had to cover to stay in"),
        ("skip_criteria", "mean", "chose how that share is judged across the parameters: by their min, mean or max"),
        ("skip_criteria", "max", "chose how that share is judged across the parameters: by their min, mean or max"),
        ("skip_criteria", "", "chose how that share is judged across the parameters: by their min, mean or max"),
    ],
)
def test_a_skip_option_with_another_value_is_refused_with_what_the_server_does_and_how_to_get_the_result(
    option: str,
    value: Any,  # noqa: ANN401
    was: str,
) -> None:
    """The whole text: the option and what it did, what this server does, what to do instead; nothing is requested.

    A station with no rows is left out anyway, so the advice is to count each station's readings against the window,
    which is what `skip_empty` did, or the REST API: not "leave out the stations without rows".
    """
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, option: value})])

    assert result.is_error
    assert result.content[0].text == (
        f"{option} is not an argument of values: it {was}, and the tool no longer takes it. "
        f"{_NO_STATION_LEFT_OUT} {_COUNT_YOURSELF.format(option=option)}"
    )
    assert seen == []


#: a server whose operator set the skip options in the environment
_SKIPPING_SERVER = {"WD_TS_SKIP_EMPTY": "true", "WD_TS_SKIP_THRESHOLD": "0.5", "WD_TS_SKIP_CRITERIA": "max"}


@pytest.fixture
def skipping_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set the skip options of the server, which `Options()` reads for each call."""
    for name, value in _SKIPPING_SERVER.items():
        monkeypatch.setenv(name, value)


@pytest.mark.usefixtures("skipping_server")
@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("skip_empty", True),
        ("skip_empty", "yes"),
        ("skip_empty", "On"),
        ("skip_threshold", 0.5),
        ("skip_threshold", "0.5"),
        ("skip_criteria", "max"),
    ],
)
def test_the_value_a_skipping_server_uses_is_let_go_and_not_sent(option: str, value: Any) -> None:  # noqa: ANN401
    """On a server that skips, what it does is the default: sending it changes nothing, and the route never gets it."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, option: value})])

    assert not result.is_error, result.content
    assert option not in seen[0]


@pytest.mark.usefixtures("skipping_server")
@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("skip_empty", False),
        ("skip_empty", "false"),
        ("skip_empty", "off"),
        ("skip_threshold", 0.95),
        ("skip_threshold", "0.95"),
        ("skip_criteria", "min"),
        ("skip_criteria", "mean"),
    ],
)
def test_a_value_other_than_the_one_a_skipping_server_uses_is_refused_saying_so(option: str, value: Any) -> None:  # noqa: ANN401
    """`skip_empty=false` on a server that skips would still skip: it is refused, and the text does not say it does not.

    It was let go before, answered with the stations left out that the call asked to keep.
    """
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, option: value})])

    assert result.is_error
    text = result.content[0].text
    assert text.startswith(f"{option} is not an argument of values: it ")
    assert (
        "This server leaves out the stations whose readings cover less than 0.5 of the window "
        "(judged by the max of the parameters), whatever the call says."
    ) in text
    assert "leaves out no station" not in text
    assert "answer has each station asked for" not in text
    assert text.endswith(_COUNT_YOURSELF.format(option=option))
    assert seen == []


def test_a_server_with_a_malformed_skip_setting_still_refuses_with_the_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The settings that cannot be read do not turn the refusal into an error: wetterdienst's defaults stand in."""
    monkeypatch.setenv("WD_TS_SKIP_THRESHOLD", "5")
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "skip_empty": True})])

    assert result.is_error
    assert _NO_STATION_LEFT_OUT in result.content[0].text
    assert seen == []


def test_every_skip_option_with_a_value_is_told_in_one_error() -> None:
    """The three are named together, with the other refusals of the call, not one after the next."""
    app, seen = _stand_in()
    arguments = {**_VALUES_CALL, "skip_empty": True, "skip_threshold": 0.5, "skip_criteria": "max", "bogus": 1}

    ((result, _),) = _calls(app, [("values", arguments)])

    assert result.is_error
    parts = result.content[0].text.split("; ")
    assert [part.split(" ")[0] for part in parts[:3]] == ["skip_criteria", "skip_empty", "skip_threshold"]
    assert parts[3].startswith("bogus is not an argument of values, which takes ")
    assert seen == []


@pytest.mark.parametrize("tool", ["interpolate", "summarize", "stations"])
def test_a_tool_whose_route_never_took_a_skip_option_refuses_it_as_unknown(tool: str) -> None:
    """`interpolate` never had them: `skip_empty` is an argument it does not take, as before."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [(tool, {**_required(tool), "skip_empty": True})])

    assert result.is_error
    assert result.content[0].text.startswith(f"skip_empty is not an argument of {tool}, which takes ")
    assert seen == []


def test_rest_still_takes_the_skip_options() -> None:
    """The REST route reads them: `skip_threshold=2` is its 422, which only a route that takes the option says."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    response = TestClient(restapi.app).get(
        "/api/v1/values",
        params={**_VALUES_CALL, "format": "json", "skip_threshold": 2},
    )

    assert response.status_code == 422
    assert "skip_threshold" in response.text


def test_the_command_line_still_takes_the_skip_options() -> None:
    """`wetterdienst values --help` lists them."""
    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    help_text = CliRunner().invoke(cli, ["values", "--help"]).output

    for option in ("--skip-empty", "--skip-threshold", "--skip-criteria"):
        assert option in help_text


def test_python_still_takes_the_skip_options() -> None:
    """`Options` holds them."""
    from wetterdienst import Options  # noqa: PLC0415

    options = Options(skip_empty=True, skip_threshold=0.5, skip_criteria="max")

    assert (options.skip_empty, options.skip_threshold, options.skip_criteria) == (True, 0.5, "max")


def test_the_values_tool_says_what_with_metadata_adds_in_one_clause() -> None:
    """The unit is in each column line, so the tool does not draw a model to `with_metadata` (GH-4499).

    The argument has a clause, and neither the description of the tool nor its closing advice has a paragraph about it;
    the other tools keep the description of their route.
    """
    tools = _tools()
    values = tools["values"]

    clause = values.input_schema["properties"]["with_metadata"]["description"]
    assert clause.count(".") == 1
    assert len(clause) < 170
    # what it adds, for both formats: the parameters' details, the settings and the flags' legend
    for word in ("unit", "aggregation", "timestamp position", "settings", "quality flags", "in compact"):
        assert word in clause
    assert "with_metadata" not in values.description
    assert "metadata.parameters" not in values.description
    # the REST API and the other tools are not touched
    route = next(op for path, op in restapi.app.openapi()["paths"].items() if path.endswith("/values"))["get"]
    assert "metadata.parameters" in route["description"]
    assert "unit of every parameter" in tools["stations"].input_schema["properties"]["with_metadata"]["description"]


# --- the options no plain request needs (GH-4318) --------------------------------------------------------------------

#: the tools of each option that is no argument of a tool any more
_UNUSED_OF_TOOL = {
    "stations": {"station_window_end_buffer"},
    "values": {"station_window_end_buffer", "limits", *(f"plausibility_{c}" for c in _UNUSED_CHECKS)},
    "interpolate": {"use_nearby_station_distance"},
}
#: the value the server uses with no setting, which a call may still send
_UNUSED_DEFAULTS = {
    "limits": {},
    "use_nearby_station_distance": 1.0,
    "plausibility_consistency": "hard",
    "plausibility_elevation": "hard",
    "plausibility_floor": "hard",
    "plausibility_limits": "hard",
    "plausibility_relations": "soft",
    "plausibility_source": "soft",
    "plausibility_step": "soft",
    "plausibility_stuck": "soft",
}


def _call_of(tool: str) -> dict[str, Any]:
    return _VALUES_CALL if tool == "values" else _required(tool)


def test_the_table_of_unused_options_is_the_options_the_routes_have_of_it() -> None:
    """Every option of the table is in a route that has it, and no route has an option it lacks."""
    held = {name for tool in _UNUSED_OF_TOOL for name in _UNUSED_OF_TOOL[tool]}
    assert held == set(_UNUSED_OPTIONS)
    assert len(_UNUSED_OPTIONS) == 11
    for tool in _TOOL_NAMES.values():
        assert set(_query_parameters(tool)) & set(_UNUSED_OPTIONS) == _UNUSED_OF_TOOL.get(tool, set()), tool


def test_the_options_that_stay_are_arguments_of_their_tools() -> None:
    """`wigos_id` (`station_ids` says to pass it) and `convert_units` stay."""
    tools = _tools()
    for name in ("stations", "values", "station_ids"):
        assert "wigos_id" in tools[name].input_schema["properties"], name
    assert "wigos_id" in tools["station_ids"].description
    for name in ("values", "interpolate", "summarize"):
        assert "convert_units" in tools[name].input_schema["properties"], name
    properties = tools["values"].input_schema["properties"]
    assert {"plausibility", "plausibility_range", "unit_targets"} <= set(properties)
    assert not {"wigos_id", "convert_units"} & set(_UNUSED_OPTIONS)


def test_no_tool_text_points_at_an_option_the_tool_does_not_take() -> None:
    """No input schema has an unused option, and no text of a tool or of the instructions names one as to be passed.

    What may stay is a check named as a check (`limits` in the list of checks). The words a tool answers with where a
    call gives a name it does not know (the hints, the removed parameters) are held too.
    """
    from wetterdienst.ui.core import (  # noqa: PLC0415
        HINTED_ON_VALUES,
        REMOVED_ON_ROUTES,
        REMOVED_REQUEST_PARAMETERS,
        hinted_parameter_message,
        removed_parameter_text,
    )

    server = build_mcp_server(restapi.app)
    names = set(_UNUSED_OPTIONS) - {"limits"}

    for name, tool in _tools().items():
        properties = tool.input_schema.get("properties", {})
        assert not set(_UNUSED_OPTIONS) & set(properties), name
        for option in names:
            assert option not in (tool.description or ""), (name, option)
            for parameter, schema in properties.items():
                assert option not in json.dumps(schema), (name, parameter, option)
        # the one mode that can still be given is named, and no `plausibility_<check>` as if any could
        assert "plausibility_<check>" not in json.dumps(properties), name
    for option in names:
        assert option not in (server.instructions or ""), option
    # what a tool says of a name it does not take, for every name that has a text
    for name in (*HINTED_ON_VALUES, *REMOVED_ON_ROUTES, *REMOVED_REQUEST_PARAMETERS):
        for tool in _TOOL_NAMES.values():
            for text in (hinted_parameter_message(name, tool, tool=True), removed_parameter_text(name, tool)):
                for option in set(_UNUSED_OPTIONS):
                    assert not text or f"`{option}`" not in text, (name, tool, option)
    plausibility = _tools()["values"].input_schema["properties"]["plausibility"]["description"]
    assert "A `plausibility_range` beside it wins for that check." in plausibility


def test_the_unused_options_are_let_go_as_null_or_at_the_value_the_server_uses_and_are_not_sent() -> None:
    """A client that fills in the old schema's defaults is not refused, and the route never sees one of them."""
    for tool, names in _UNUSED_OF_TOOL.items():
        app, seen = _stand_in()
        base = _call_of(tool)
        defaults = {name: _UNUSED_DEFAULTS[name] for name in names if name in _UNUSED_DEFAULTS}
        calls = [
            (tool, base),
            (tool, {**base, **defaults}),
            (tool, {**base, **dict.fromkeys(names)}),
        ]

        answers = _calls(app, calls)

        for result, _ in answers:
            assert not result.is_error, (tool, result.content)
            assert result.content[0].text == answers[0][0].content[0].text
        assert all(request == seen[0] for request in seen), tool
        assert not set(_UNUSED_OPTIONS) & set(seen[0]), tool


def test_a_value_of_the_texts_the_route_reads_is_the_server_value_too() -> None:
    """`"1"` is read as the route reads a query parameter: let go, as the number is."""
    app, seen = _stand_in()
    sent = {"use_nearby_station_distance": "1"}

    ((result, _),) = _calls(app, [("interpolate", {**_required("interpolate"), **sent})])

    assert not result.is_error, result.content
    assert not set(sent) & set(seen[0])


@pytest.mark.parametrize(
    ("tool", "option", "value", "was", "state"),
    [
        (
            "stations",
            "station_window_end_buffer",
            5,
            "set how many days after its published end a station still counted for the window",
            "This server keeps a station by the rule of its resolution (2 days, 62 for monthly, 732 for annual).",
        ),
        (
            "values",
            "limits",
            {"temperature_air_mean_2m": [-30, 45]},
            "set bounds of your own per parameter for the plausibility check `limits`",
            "This server sets no bounds of its own.",
        ),
        (
            "values",
            "plausibility_limits",
            "soft",
            "set the mode of the plausibility check `limits` (hard nulls a value, soft flags it)",
            "This server judges `limits` hard.",
        ),
        (
            "interpolate",
            "use_nearby_station_distance",
            0,
            "set the distance (km) within which a station's own values were used directly",
            "This server uses 1.0 km.",
        ),
        (
            "values",
            "plausibility_step",
            "hard",
            "set the mode of the plausibility check `step` (hard nulls a value, soft flags it)",
            "This server judges `step` soft.",
        ),
        (
            "values",
            "plausibility_floor",
            "soft",
            "set the mode of the plausibility check `floor` (hard sets a value to 0.0, soft flags it)",
            "This server judges `floor` hard.",
        ),
    ],
)
def test_an_unused_option_with_another_value_is_refused_with_what_the_server_does_and_the_rest_route(
    tool: str,
    option: str,
    value: Any,  # noqa: ANN401
    was: str,
    state: str,
) -> None:
    """The whole text: the option and what it did, what this server does, where the option is still taken."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [(tool, {**_call_of(tool), option: value})])

    assert result.is_error
    assert result.content[0].text == (
        f"{option} is not an argument of {tool}: it {was}, and the tool no longer takes it. {state} "
        f"To get the result asked for, call the REST API: /api/v1/{tool} takes {option}."
    )
    assert seen == []


def test_a_mode_of_a_check_at_the_servers_value_is_refused_where_another_mode_is_given_for_every_check() -> None:
    """`plausibility=hard` with `plausibility_step=soft` is not `plausibility_step` let go: step would turn hard."""
    app, seen = _stand_in()
    answered = [
        {**_VALUES_CALL, "plausibility": "soft", "plausibility_step": "soft"},
        {**_VALUES_CALL, "plausibility": None, "plausibility_step": "soft"},
    ]
    refused = {**_VALUES_CALL, "plausibility": "hard", "plausibility_step": "soft"}

    answers = _calls(app, [("values", arguments) for arguments in (*answered, refused)])

    assert [result.is_error for result, _ in answers] == [False, False, True]
    assert answers[2][0].content[0].text.startswith("plausibility_step is not an argument of values: ")
    assert len(seen) == 2
    assert not {"plausibility_step"} & set(seen[0] | seen[1])


def test_the_kept_mode_of_range_still_goes_to_the_route() -> None:
    """`plausibility_range` is an argument of `values` still, and is sent."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "plausibility_range": "soft"})])

    assert not result.is_error, result.content
    assert seen[0]["plausibility_range"] == "soft"


def test_every_unused_option_with_a_value_is_told_in_one_error() -> None:
    """The options are named together with the other refusals of the call, in the order of their names."""
    app, seen = _stand_in()
    arguments = {**_VALUES_CALL, "plausibility_limits": "soft", "station_window_end_buffer": 3, "bogus": 1}

    ((result, _),) = _calls(app, [("values", arguments)])

    assert result.is_error
    parts = result.content[0].text.split("; ")
    assert [part.split(" ")[0] for part in parts[:2]] == ["plausibility_limits", "station_window_end_buffer"]
    assert parts[2].startswith("bogus is not an argument of values, which takes ")
    assert seen == []


def test_a_server_that_sets_these_options_has_its_values_let_go_and_any_other_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The server's `WD_TS_*` is what a call without the option gets, so it is the value that means nothing."""
    monkeypatch.setenv("WD_TS_STATION_WINDOW_END_BUFFER", "5")
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__STEP", "hard")
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__LIMITS", "soft")
    app, seen = _stand_in()
    let_go = {"station_window_end_buffer": 5, "plausibility_step": "hard", "plausibility_limits": "soft"}

    answers = _calls(
        app,
        [
            ("values", {**_VALUES_CALL, **let_go}),
            ("values", {**_VALUES_CALL, "plausibility_limits": "hard"}),
            ("values", {**_VALUES_CALL, "station_window_end_buffer": None}),
        ],
    )

    assert [result.is_error for result, _ in answers] == [False, True, False]
    assert "This server judges `limits` soft" in answers[1][0].content[0].text
    assert not set(let_go) & set(seen[0])
    assert len(seen) == 2


def test_a_server_with_a_malformed_setting_still_refuses_with_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """A setting that cannot be read does not turn the refusal into an error: wetterdienst's defaults stand in."""
    monkeypatch.setenv("WD_TS_GEO_USE_NEARBY_STATION_DISTANCE", "many")
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("interpolate", {**_required("interpolate"), "use_nearby_station_distance": 9})])

    assert result.is_error
    assert "This server uses 1.0 km." in result.content[0].text
    assert seen == []


@pytest.mark.parametrize("tool", ["glossary", "history", "coverage"])
def test_a_tool_whose_route_never_took_an_unused_option_refuses_it_as_unknown(tool: str) -> None:
    """`glossary` never had `min_gain_of_value_pairs`: it is an argument it does not take, as before."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [(tool, {**_required(tool), "min_gain_of_value_pairs": 0.5})])

    assert result.is_error
    assert result.content[0].text.startswith(f"min_gain_of_value_pairs is not an argument of {tool}, which takes ")
    assert seen == []


def test_rest_still_takes_the_unused_options() -> None:
    """The REST route reads them: `use_nearby_station_distance=-1` is its 422, which only a route that takes it says."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    response = TestClient(restapi.app).get(
        "/api/v1/interpolate",
        params={
            "provider": "dwd",
            "network": "observation",
            "parameters": "daily/climate_summary/temperature_air_mean_2m",
            "latitude": 52.0,
            "longitude": 13.0,
            "timestamp": "2024-01-01",
            "use_nearby_station_distance": -1,
        },
    )

    assert response.status_code == 422
    assert "use_nearby_station_distance" in response.text


def test_the_command_line_still_takes_the_unused_options() -> None:
    """`wetterdienst values --help` and `interpolate --help` list them."""
    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    values = CliRunner().invoke(cli, ["values", "--help"]).output
    interpolate = CliRunner().invoke(cli, ["interpolate", "--help"]).output

    for option in ("--station-window-end-buffer", "--limits", "--plausibility-limits", "--plausibility-step"):
        assert option in values, option
    assert "--use-nearby-station-distance" in interpolate


def test_python_still_takes_the_unused_options() -> None:
    """`Options` holds them."""
    from wetterdienst import Options  # noqa: PLC0415

    options = Options(
        station_window_end_buffer=3,
        limits={"temperature_air_mean_2m": (-30, 45)},
        plausibility={"step": "hard", "limits": "soft"},
    )

    assert options.station_window_end_buffer == 3
    assert (options.plausibility.step, options.plausibility.limits) == ("hard", "soft")


def test_the_hint_for_limit_names_no_option_the_tool_does_not_take() -> None:
    """`limit` is told what to write instead: the rows are `max_rows`, and `limits` (no argument of a tool) is left out.

    REST keeps its text, which says what `limits` is.
    """
    from wetterdienst.ui.core import hinted_parameter_message  # noqa: PLC0415

    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "limit": 5})])

    assert result.is_error
    assert result.content[0].text == (
        "limit is not a parameter of values: the most rows of an answer are `max_rows`, and `first` keeps the first "
        "rows of each group"
    )
    assert seen == []
    assert "`limits` bounds values for the plausibility check" in (hinted_parameter_message("limit", "values") or "")
    assert "limits" not in (hinted_parameter_message("limit", "values", tool=True) or "")
    # `offset` has one text for both
    assert hinted_parameter_message("offset", "values", tool=True) == hinted_parameter_message("offset", "values")


@pytest.mark.parametrize(
    ("every", "option", "value"),
    [
        ("hard", "plausibility_step", "hard"),
        ("soft", "plausibility_floor", "soft"),
        ("hard", "plausibility_limits", "hard"),
        ("soft", "plausibility_stuck", "soft"),
    ],
)
def test_a_mode_equal_to_the_one_plausibility_sets_for_every_check_is_let_go(
    every: str, option: str, value: str
) -> None:
    """`plausibility=hard` with `plausibility_step=hard` is no different from `plausibility=hard`: nothing is sent.

    The check would have the mode of `plausibility` without the option, whatever the server sets for it.
    """
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "plausibility": every, option: value})])

    assert not result.is_error, result.content
    assert option not in seen[0]
    assert seen[0]["plausibility"] == every


@pytest.mark.parametrize(
    ("every", "option", "value"),
    [
        ("hard", "plausibility_step", "soft"),
        ("soft", "plausibility_floor", "hard"),
        ("hard", "plausibility_limits", "soft"),
    ],
)
def test_a_mode_other_than_the_one_plausibility_sets_for_every_check_is_refused_saying_what_it_sets(
    every: str, option: str, value: str
) -> None:
    """The opposite direction: `plausibility=hard` with `plausibility_step=soft` would be hard, not what was asked."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "plausibility": every, option: value})])

    check = option.removeprefix("plausibility_")
    assert result.is_error
    assert f"This call sets `plausibility` to {every}, which is the mode of every check, so `{check}` is {every}." in (
        result.content[0].text
    )
    assert "This server judges" not in result.content[0].text
    assert seen == []


def test_a_mode_with_no_plausibility_beside_it_is_judged_against_the_servers() -> None:
    """Without `plausibility` the check has the server's mode: `soft` for `step` on a default server is let go."""
    app, _ = _stand_in()

    answers = _calls(
        app,
        [
            ("values", {**_VALUES_CALL, "plausibility_step": "soft"}),
            ("values", {**_VALUES_CALL, "plausibility_step": "hard"}),
        ],
    )

    assert [result.is_error for result, _ in answers] == [False, True]
    assert "This server judges `step` soft." in answers[1][0].content[0].text


@pytest.mark.parametrize("empty", [{}, "", "{}", "  {}  ", [], "null", " null "])
def test_an_empty_limits_is_let_go_on_any_server(empty: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN401
    """The route reads an empty `limits` as none given and the server's bounds apply: nothing is sent.

    The same on a server that sets `WD_TS_LIMITS`.
    """
    app, seen = _stand_in()
    calls = [("values", {**_VALUES_CALL, "limits": empty})]
    ((result, _),) = _calls(app, calls)
    assert not result.is_error, result.content
    assert "limits" not in seen[0]

    monkeypatch.setenv("WD_TS_LIMITS", '{"temperature_air_mean_2m": [-30, 45]}')
    app, seen = _stand_in()
    ((result, _),) = _calls(app, calls)
    assert not result.is_error, result.content
    assert "limits" not in seen[0]


def test_an_empty_limits_means_the_route_applies_the_servers_bounds_alone() -> None:
    """What is let go above is what REST does with an empty `limits`: it is read as none given."""
    from wetterdienst.ui.core import ValuesRequest  # noqa: PLC0415

    for empty in ("", "{}", [], "null"):
        request = ValuesRequest(
            provider="dwd",
            network="observation",
            parameters="daily/climate_summary/temperature_air_mean_2m",
            stations="01048",
            limits=empty,
        )
        assert not request.limits


def test_the_servers_own_bounds_are_let_go_as_an_object_or_as_its_json_text_and_any_other_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The route lays the bounds of a call over the server's: an entry that is the server's changes nothing."""
    monkeypatch.setenv("WD_TS_LIMITS", '{"temperature_air_mean_2m": [-30, 45], "precipitation_amount": [null, 200]}')
    app, seen = _stand_in()
    own = {"temperature_air_mean_2m": [-30, 45]}
    both = {**own, "precipitation_amount": [None, 200]}
    answers = _calls(
        app,
        [
            ("values", {**_VALUES_CALL, "limits": own}),
            ("values", {**_VALUES_CALL, "limits": both}),
            ("values", {**_VALUES_CALL, "limits": json.dumps(both)}),
            ("values", {**_VALUES_CALL, "limits": {"temperature_air_mean_2m": [-30, 50]}}),
            ("values", {**_VALUES_CALL, "limits": {"humidity_relative": [0, 100]}}),
            ("values", {**_VALUES_CALL, "limits": "not json"}),
            ("values", {**_VALUES_CALL, "limits": " "}),
            ("values", {**_VALUES_CALL, "limits": "[1, 2]"}),
        ],
    )

    assert [result.is_error for result, _ in answers] == [False, False, False, True, True, True, True, True]
    assert all("limits" not in request for request in seen)
    assert len(seen) == 3
    assert "This server sets bounds of its own." in answers[3][0].content[0].text


def test_limits_on_a_server_with_none_is_refused_for_any_bound() -> None:
    """With no bounds of its own the server has nothing a call's bound could equal."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "limits": {"temperature_air_mean_2m": [-30, 45]}})])

    assert result.is_error
    assert "This server sets no bounds of its own." in result.content[0].text
    assert seen == []


def test_the_timestamp_of_a_tool_names_no_option_the_tool_does_not_take() -> None:
    """The REST text says the buffer with its option's name; the tool's copy keeps the meaning and leaves the name."""
    tools = _tools()

    for name in ("stations", "values"):
        text = tools[name].input_schema["properties"]["timestamp"]["description"]
        assert "station_window_end_buffer" not in text, name
    stations = tools["stations"].input_schema["properties"]["timestamp"]["description"]
    assert "ended before it by more than the buffer, as the end a source publishes lags" in stations
    rest = _query_parameters("stations")["timestamp"]["description"]
    assert "(`station_window_end_buffer`)" in rest


@pytest.mark.parametrize("every", [["hard"], {"mode": "hard"}, 7])
def test_a_plausibility_that_is_no_text_is_not_read_as_a_mode_and_is_not_put_in_the_refusal(every: Any) -> None:  # noqa: ANN401
    """`plausibility=["hard"]` is the route's to refuse: the refusal of the mode says what the server does, plainly."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "plausibility": every, "plausibility_step": "hard"})])

    assert result.is_error
    text = result.content[0].text
    assert "This server judges `step` soft." in text
    assert "This call sets" not in text
    assert str(every) not in text
    assert seen == []


# ----------------------------------------------------------------------------------------------------------------
# no `title` per option (GH-4318)
# ----------------------------------------------------------------------------------------------------------------


def _titles(node: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:  # noqa: ANN401
    """Give the path of every `title` that is a text, at any depth of a JSON value."""
    found: list[tuple[Any, ...]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "title" and isinstance(value, str):
                found.append(path)
            found += _titles(value, (*path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _titles(value, (*path, index))
    return found


def _stripped(node: Any) -> Any:  # noqa: ANN401
    """Give a JSON value without any `title` that is a text (written apart from the code under test)."""
    if isinstance(node, dict):
        return {key: _stripped(value) for key, value in node.items() if not (key == "title" and isinstance(value, str))}
    if isinstance(node, list):
        return [_stripped(value) for value in node]
    return node


def test_no_input_schema_of_a_tool_has_a_title_at_any_depth() -> None:
    """Every option's `title` only repeated its name: 186 of them, 3,678 characters of every client's context."""
    for name, tool in _tools().items():
        assert _titles(tool.input_schema) == [], name


def test_the_rest_document_keeps_the_title_of_every_option() -> None:
    """Only the tools' copy of the document is slimmed: `/openapi.json` and the app's types keep what they had."""
    assert _query_parameters("stations")["latitude"]["schema"]["title"] == "Latitude"
    assert _query_parameters("stations")["wmo_id"]["schema"]["title"] == "Wmo Id"
    # the document is the one the tools are made from, and making them did not touch it: the query parameters
    # of the 15 tools' routes hold the 186 titles the tools lost
    assert _tools()
    held = sum(len(_titles(_query_parameters(name))) for name in _tools())
    assert held >= 186, held


def test_the_input_schemas_are_the_same_but_for_the_titles() -> None:
    """No type, enum, default, bound, `required` or description changes.

    With the titles taken out of the tools that keep them by a function apart from the code under test, the two are
    equal.
    """
    from wetterdienst.ui import mcp  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool.input_schema for tool in await client.list_tools()}

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(mcp, "_without_titles", lambda schema: schema)
        with_titles = asyncio.run(listed())

    # the stand-in for the old behaviour does hold the titles, so the comparison means something
    assert sum(len(_titles(schema)) for schema in with_titles.values()) == 184
    assert {name: _stripped(schema) for name, schema in with_titles.items()} == {
        name: tool.input_schema for name, tool in _tools().items()
    }


def test_the_titles_are_taken_out_of_every_schema_but_not_out_of_names_or_data() -> None:
    """`title` of a schema goes at any depth; an option called `title` and a value that is `"title"` stay."""
    from wetterdienst.ui.mcp import _without_titles  # noqa: PLC0415

    schema = {
        "title": "Format",
        "type": "string",
        "enum": ["title", "csv"],
        "default": {"title": "x"},
        "anyOf": [{"title": "A", "type": "integer", "minimum": 1}, {"type": "null"}],
        "items": {"title": "Item", "type": "string"},
        "properties": {"title": {"title": "Title", "type": "string"}, "other": {"title": "Other", "type": "number"}},
        "$defs": {"Thing": {"title": "Thing", "type": "object"}},
    }

    assert _without_titles(schema) == {
        "type": "string",
        "enum": ["title", "csv"],
        "default": {"title": "x"},
        "anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}],
        "items": {"type": "string"},
        "properties": {"title": {"type": "string"}, "other": {"type": "number"}},
        "$defs": {"Thing": {"type": "object"}},
    }
    # the argument is not changed
    assert schema["title"] == "Format"


def test_the_input_schemas_of_the_tools_have_the_size_measured() -> None:
    """The input schemas as compact JSON: 44,288 characters without titles, 41,144 without the `null` members too.

    40,309 once the `timestamp` of five tools is the short text (GH-4318), 40,141 with the shorter text of `name`
    (GH-5106), 40,177 with `elevation` naming station pressure (GH-5153),
    39,837 without the two options of an estimate that are gone (GH-5191).
    """
    sizes = {
        name: len(json.dumps(tool.input_schema, separators=(",", ":"), ensure_ascii=False))
        for name, tool in _tools().items()
    }
    # a change is a text or an option added or removed: read it, and measure again
    assert sum(sizes.values()) == 39_837, sizes


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_a_parameter_that_is_gone_is_let_through_and_the_route_says_it_is_ignored(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """A call that still sends one is answered, and the route the tool reaches is told to warn (GH-5191)."""
    warned: list[str] = []
    monkeypatch.setattr(restapi, "warn_response", lambda _log, code, message: warned.append(f"{code}: {message}"))

    def fetch(**_kwargs: object) -> None:
        raise ValueError

    monkeypatch.setattr(restapi, f"get_{'interpolate' if tool == 'interpolate' else 'summarize'}", fetch)
    arguments = {
        "provider": "dwd",
        "network": "observation",
        "parameters": "daily/climate_summary/temperature_air_mean_2m",
        "latitude": 52.0,
        "longitude": 13.0,
        "timestamp": "2024-01-01",
    }
    old = {"min_gain_of_value_pairs": 0.5, "num_additional_stations": 5}

    ((result, _), _) = _calls(restapi.app, [(tool, {**arguments, **old}), (tool, {**arguments, **dict.fromkeys(old)})])

    assert "is not an argument" not in result.content[0].text
    assert [message.split(":")[0] for message in warned] == ["deprecated-parameter"]
    assert warned[0].startswith("deprecated-parameter: min_gain_of_value_pairs and num_additional_stations are ignored")
