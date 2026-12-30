# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the examples of the app's API page to what they are written for (GH-5368).

The page (`app/app/components/ApiExamples.vue`) shows each of its requests for REST, Python, the command line and MCP.
`app/tests/fixtures/api-example-snippets.json` holds what it writes, and `app/tests/unit/api-examples.test.ts` keeps
it equal to what the code writes and holds the REST address to the OpenAPI snapshot. Here the Python runs against the
library, with what reads from a provider replaced by stand-ins of the same signature, the command is parsed by click,
and the call is validated against the input schema of the tool the MCP server lists.
"""

from __future__ import annotations

import ast
import asyncio
import json
import shlex
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from wetterdienst.core import station_search
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest
from wetterdienst.provider.dwd.kostra import DwdKostraRequest
from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest
from wetterdienst.ui.cli import cli
from wetterdienst.util.datetime import parse_date_window, timestamp_parts

EXAMPLES = json.loads(
    (Path(__file__).parents[2] / "app" / "tests" / "fixtures" / "api-example-snippets.json").read_text()
)
OPERATIONS = {example["operation"] for example in EXAMPLES.values()}


def _run(code: str) -> dict[str, Any]:
    """Run a snippet, and give what it asked the library for."""
    seen: dict[str, Any] = {}
    stations = mock.MagicMock(name="stations")
    history = mock.MagicMock(name="history")
    history.to_json.return_value = "{}"
    stations.history.return_value.query.return_value = iter([history])
    seen["stations"], seen["history"] = stations, history
    ranked = seen["ranked"] = mock.MagicMock(name="ranked")

    def method(name: str, result: Any) -> Any:  # noqa: ANN401
        def call(self: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            seen["request"], seen["call"] = self, (name, args, kwargs)
            return result

        return call

    patches = [
        (TimeseriesRequest, "filter_by_station_id", stations),
        (TimeseriesRequest, "filter_by_rank", ranked),
        (TimeseriesRequest, "interpolate", mock.MagicMock()),
        (TimeseriesRequest, "summarize", mock.MagicMock()),
        (DwdKostraRequest, "query", mock.MagicMock()),
        (DwdWeatherAlertRequest, "query", mock.MagicMock()),
        (DwdStormCellsRequest, "query", mock.MagicMock()),
    ]
    # `autospec` binds the stand-ins to the real signatures: a keyword that is no argument of the method is a TypeError
    mocks = [
        mock.patch.object(owner, name, autospec=True, side_effect=method(name, result))
        for owner, name, result in patches
    ]
    mocks.append(mock.patch.object(station_search, "find_stations_by_id", autospec=True))
    mocks.append(mock.patch("builtins.print"))
    started = [patch.start() for patch in mocks]
    try:
        exec(compile(code, "<snippet>", "exec"), {"__name__": "__snippet__"})  # noqa: S102
        seen["find"], seen["print"] = started[-2], started[-1]
    finally:
        mock.patch.stopall()
    return seen


def _check_point_product(request: Any, operation: str, query: dict[str, str]) -> None:  # noqa: ANN401
    """Hold a request that takes a point and no parameters to the query."""
    assert request.latitude == float(query["latitude"])
    assert request.longitude == float(query["longitude"])
    if operation == "alerts":
        assert request.language.value == query["language"]
    elif operation == "storm-cells":
        assert request.distance == float(query["distance"])
        assert request.track is (query["track"] == "true")


@pytest.mark.parametrize("name", EXAMPLES)
def test_python_is_the_request_on_the_library(name: str) -> None:
    """Run the Python of an example: the library is asked for what the query names."""
    example = EXAMPLES[name]
    query, operation = example["query"], example["operation"]
    seen = _run(example["python"])

    if operation == "station-ids":
        assert seen["find"].call_args.kwargs == {"wmo_id": query["wmo_id"]}
        return
    request = seen["request"]
    if operation in {"alerts", "storm-cells", "kostra"}:
        _check_point_product(request, operation, query)
        return

    assert request.parameters[0].dataset.name == query["parameters"].split(",")[0].split("/")[1]
    if "timestamp" in query:
        parts = timestamp_parts(query["timestamp"])
        start, _ = parse_date_window(parts[0])
        _, end = parse_date_window(parts[-1])
        assert (request.start, request.end) == type(request)._convert_timestamps(start, end)  # noqa: SLF001
    if "periods" in query:
        assert {period.value for period in request.periods} == set(query["periods"].split(","))
    called, args, kwargs = seen["call"]
    if "stations" in query:
        assert called == "filter_by_station_id"
        # positionally, where a decorator of the method passes the arguments on
        station_id = args[0] if args else kwargs["station_id"]
        assert tuple(station_id) == tuple(query["stations"].split(","))
    else:
        assert called == {"stations": "filter_by_rank"}.get(operation, operation)
        assert kwargs["latlon"] == (float(query["latitude"]), float(query["longitude"]))
        assert not args
    if operation == "stations":
        # not `df`, which holds every station by distance: the ones nearest that have values
        seen["print"].assert_called_once_with(seen["ranked"].values.return_value.all.return_value.df_stations)
    if operation == "statistics":
        seen["stations"].values.return_value.statistics.assert_called_once_with(
            query["aggregate"], by=query["by"], filter=query["filter"]
        )
    if operation == "history":
        seen["history"].to_json.assert_called_once_with(sections=set(query["sections"].split(",")))


@pytest.mark.parametrize("name", EXAMPLES)
def test_command_is_a_command_of_the_command_line(name: str) -> None:
    """Parse the command of an example with click: each option is the command's own and holds what the query says."""
    example = EXAMPLES[name]
    tokens = shlex.split(example["cli"].replace(" \\\n", " "))
    assert tokens[:2] == ["wetterdienst", example["operation"]]
    context = cli.commands[tokens[1]].make_context(tokens[1], tokens[2:], resilient_parsing=False)
    given = {token.split("=", 1)[0].removeprefix("--").replace("-", "_") for token in tokens[2:]}
    assert given == set(example["query"])
    for key, value in example["query"].items():
        parsed = context.params[{"version": "kostra_version", "filter": "filter_"}.get(key, key)]
        if isinstance(parsed, bool):
            assert parsed is (value == "true"), key
        elif isinstance(parsed, (int, float)):
            assert parsed == float(value), key
        elif isinstance(parsed, (list, tuple)):
            assert list(parsed) == value.split(","), key
        else:
            assert parsed == value, key


def _arguments(call: str) -> tuple[str, dict[str, Any]]:
    """Read `tool(key="value", ...)` as the tool's name and arguments."""
    node = ast.parse(call, mode="eval").body
    assert isinstance(node, ast.Call)
    assert isinstance(node.func, ast.Name)
    # booleans are written as JSON writes them
    literals = {"true": True, "false": False}
    arguments = {}
    for keyword in node.keywords:
        value = keyword.value
        arguments[keyword.arg] = literals[value.id] if isinstance(value, ast.Name) else ast.literal_eval(value)
    return node.func.id, arguments


@pytest.fixture(scope="module")
def tools() -> dict[str, dict[str, Any]]:
    """Give the input schema of each tool of the MCP server."""
    fastmcp = pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415
    from wetterdienst.ui.restapi import app  # noqa: PLC0415

    async def listed() -> dict[str, dict[str, Any]]:
        async with fastmcp.Client(build_mcp_server(app)) as client:
            return {tool.name: tool.inputSchema for tool in await client.list_tools()}

    return asyncio.run(listed())


@pytest.mark.parametrize("name", EXAMPLES)
def test_mcp_call_is_one_the_tool_takes(name: str, tools: dict[str, dict[str, Any]]) -> None:
    """Validate the MCP call of an example against the input schema of its tool."""
    jsonschema = pytest.importorskip("jsonschema")
    example = EXAMPLES[name]
    tool, arguments = _arguments(example["mcp"])
    assert tool == example["operation"].replace("-", "_")
    assert set(arguments) == set(example["query"])
    schema = tools[tool]
    assert set(arguments) <= set(schema["properties"])
    jsonschema.validate(arguments, schema)
