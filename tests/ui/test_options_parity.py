# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The UIs hand a request the options their query parameters, options and variables name, for each of the 15 (GH-2639).

The REST API, the command line and the MCP tools (which are the REST API's) build `Options` and
fetch with them, the host's `Settings` left alone. The wire is the one the ``ts_*`` settings had: the
same query parameters, options and ``WD_TS_*`` variables set the same things.

Each test fetches nothing: the getter of the endpoint or command is stood in for, takes the options it is
given, and the test holds them to the value the case sets. The frames the options then give are the
requests' (`tests/test_request_options.py`).
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst import Settings
from wetterdienst.options import Options
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable

_OBSERVATION = {"provider": "dwd", "network": "observation", "parameters": "daily/kl/temperature_air_mean_2m"}
_CLI_DWD = ["--provider=dwd", "--network=observation", "--parameters=daily/kl/temperature_air_mean_2m"]
#: what each endpoint and command needs besides its options
_REST_BASE = {
    "values": {**_OBSERVATION, "stations": "01048"},
    "interpolate": {**_OBSERVATION, "station": "01048", "timestamp": "2026-01-01"},
    "summarize": {**_OBSERVATION, "station": "01048", "timestamp": "2026-01-01"},
}
_CLI_BASE = {
    "values": [*_CLI_DWD, "--stations=01048"],
    "interpolate": [*_CLI_DWD, "--station=01048", "--timestamp=2026-01-01"],
    "summarize": [*_CLI_DWD, "--station=01048", "--timestamp=2026-01-01"],
}
_GETTER = {"values": "get_values", "interpolate": "get_interpolate", "summarize": "get_summarize"}

_FAHRENHEIT = {"temperature": "degree_fahrenheit"}


@dataclass(frozen=True)
class Case:
    """One option, the value it is set to, and how each surface sets it.

    `rest` and `cli` map an endpoint or command to what sets the option there, a surface with no
    entry leaving the option to the environment alone. `endpoints` are the ones the environment's
    variable is checked on.
    """

    option: str
    value: Any
    env: str
    endpoints: tuple[str, ...]
    rest: dict[str, dict[str, str]] = field(default_factory=dict)
    cli: dict[str, list[str]] = field(default_factory=dict)

    @property
    def variable(self) -> str:
        """Name the environment variable that sets the option."""
        return f"WD_TS_{self.option.upper()}"


_VALUES = ("values",)
_GEO = ("interpolate", "summarize")
#: the plausibility checks of which the tools no longer take the mode (GH-4318)
_UNUSED_CHECKS = ("consistency", "elevation", "floor", "relations", "source", "step", "stuck")

CASES = [
    Case("humanize", False, "false", _VALUES, {"values": {"humanize": "false"}}, {"values": ["--humanize=false"]}),  # noqa: FBT003
    Case("shape", "wide", "wide", _VALUES, {"values": {"shape": "wide"}}, {"values": ["--shape=wide"]}),
    Case(
        "convert_units",
        False,  # noqa: FBT003
        "false",
        _VALUES,
        {"values": {"convert_units": "false"}},
        {"values": ["--convert-units=false"]},
    ),
    Case(
        "unit_targets",
        _FAHRENHEIT,
        json.dumps(_FAHRENHEIT),
        _VALUES,
        {
            "values": {"unit_targets": json.dumps(_FAHRENHEIT)},
            "interpolate": {"unit_targets": json.dumps(_FAHRENHEIT)},
            "summarize": {"unit_targets": json.dumps(_FAHRENHEIT)},
        },
        {"values": [f"--unit-targets={json.dumps(_FAHRENHEIT)}"]},
    ),
    Case("skip_empty", True, "true", _VALUES, {"values": {"skip_empty": "true"}}, {"values": ["--skip-empty=true"]}),  # noqa: FBT003
    Case(
        "skip_threshold",
        0.5,
        "0.5",
        _VALUES,
        {"values": {"skip_threshold": "0.5"}},
        {"values": ["--skip-threshold=0.5"]},
    ),
    Case(
        "skip_criteria",
        "max",
        "max",
        _VALUES,
        {"values": {"skip_criteria": "max"}},
        {"values": ["--skip-criteria=max"]},
    ),
    Case(
        "drop_nulls",
        False,  # noqa: FBT003
        "false",
        _VALUES,
        {"values": {"drop_nulls": "false"}},
        {"values": ["--drop-nulls=false"]},
    ),
    Case(
        "geo_station_distance_homogeneous",
        60.0,
        "60",
        _GEO,
        {
            "interpolate": {"interpolation_station_distance_homogeneous": "60"},
            "summarize": {"summary_station_distance_homogeneous": "60"},
        },
        {
            "interpolate": ["--interpolation-station-distance-homogeneous=60"],
            "summarize": ["--summary-station-distance-homogeneous=60"],
        },
    ),
    Case(
        "geo_station_distance_heterogeneous",
        15.0,
        "15",
        _GEO,
        {
            "interpolate": {"interpolation_station_distance_heterogeneous": "15"},
            "summarize": {"summary_station_distance_heterogeneous": "15"},
        },
        {
            "interpolate": ["--interpolation-station-distance-heterogeneous=15"],
            "summarize": ["--summary-station-distance-heterogeneous=15"],
        },
    ),
    Case(
        "geo_station_distance",
        {"precipitation_amount": 25.0},
        '{"precipitation_amount": 25}',
        _GEO,
        {
            "interpolate": {"interpolation_station_distance": '{"precipitation_amount": 25}'},
            "summarize": {"summary_station_distance": '{"precipitation_amount": 25}'},
        },
        {
            "interpolate": ['--interpolation-station-distance={"precipitation_amount": 25}'],
            "summarize": ['--summary-station-distance={"precipitation_amount": 25}'],
        },
    ),
    Case(
        "geo_use_nearby_station_distance",
        0.5,
        "0.5",
        _GEO,
        {"interpolate": {"use_nearby_station_distance": "0.5"}},
        {"interpolate": ["--use-nearby-station-distance=0.5"]},
    ),
    Case(
        "geo_min_gain_of_value_pairs",
        0.5,
        "0.5",
        _GEO,
        {"interpolate": {"min_gain_of_value_pairs": "0.5"}, "summarize": {"min_gain_of_value_pairs": "0.5"}},
        {
            "interpolate": ["--min-gain-of-value-pairs=0.5"],
            "summarize": ["--min-gain-of-value-pairs=0.5"],
        },
    ),
    Case(
        "geo_num_additional_stations",
        5,
        "5",
        _GEO,
        {"interpolate": {"num_additional_stations": "5"}, "summarize": {"num_additional_stations": "5"}},
        {"interpolate": ["--num-additional-stations=5"], "summarize": ["--num-additional-stations=5"]},
    ),
    Case(
        "station_window_end_buffer",
        7,
        "7",
        _VALUES,
        {"values": {"station_window_end_buffer": "7"}},
        {"values": ["--station-window-end-buffer=7"]},
    ),
    Case(
        "plausibility",
        {"range": "soft"},
        '{"range": "soft"}',
        _VALUES,
        {"values": {"plausibility_range": "soft"}},
        {"values": ["--plausibility-range=soft"]},
    ),
    Case(
        "limits",
        {"temperature_air_mean_2m": (-30.0, 45.0), "precipitation_amount": (None, 200.0)},
        '{"temperature_air_mean_2m": [-30, 45], "precipitation_amount": [null, 200]}',
        _VALUES,
        {"values": {"limits": '{"temperature_air_mean_2m": [-30, 45], "precipitation_amount": [null, 200]}'}},
        {"values": ["--limits=temperature_air_mean_2m=-30:45", "--limits=precipitation_amount=:200"]},
    ),
    # set by the server alone: no query parameter and no command line option names it
    Case("geo_station_distance_resolution_factors", {"daily": 3.0}, '{"daily": 3.0}', _GEO),
]


def test_every_option_is_a_case() -> None:
    """Test no option is left out, as the 16 are the ones to hold the UIs to."""
    assert {case.option for case in CASES} == set(Options.model_fields)


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the options.

    The cache directory the test session gives each worker is kept.
    """
    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


class _Taken(Exception):  # noqa: N818
    """Raised in place of fetching, to stop where the options have been taken."""


def _is_set(options: Options, case: Case) -> bool:
    """Tell whether the options are the defaults plus the case's value, and nothing else changed."""
    return options.model_dump() == Options(**{case.option: case.value}).model_dump()


def _take(monkeypatch: pytest.MonkeyPatch, getter: str) -> list[Options]:
    """Stand in for a getter of the UIs, to take the options it is given, as well as the host's settings."""
    taken: list[Options] = []

    def take(*, settings: Settings, options: Options, **_kwargs: object) -> None:
        assert isinstance(settings, Settings)
        taken.append(options)
        raise _Taken

    monkeypatch.setattr(f"wetterdienst.ui.restapi.{getter}", take)
    return taken


def _rest(monkeypatch: pytest.MonkeyPatch, endpoint: str, params: dict[str, str]) -> Options:
    """Answer a request to the REST API up to its fetch, and return the options it would fetch with."""
    taken = _take(monkeypatch, _GETTER[endpoint])
    response = TestClient(restapi.app, raise_server_exceptions=False).get(
        f"/api/{endpoint}", params={**_REST_BASE[endpoint], **params}
    )
    assert response.status_code == 500, response.text
    (options,) = taken
    return options


def _cli(monkeypatch: pytest.MonkeyPatch, command: str, args: list[str]) -> Options:
    """Run a command up to its fetch, and return the options it would fetch with."""
    taken: list[Options] = []

    def take(_get: object, *, settings: Settings, options: Options, **_kwargs: object) -> None:
        assert isinstance(settings, Settings)
        taken.append(options)
        raise _Taken

    monkeypatch.setattr("wetterdienst.ui.cli._collect_or_exit", take)
    result = CliRunner().invoke(cli, [command, *_CLI_BASE[command], *args])
    assert isinstance(result.exception, _Taken), result.output
    (options,) = taken
    return options


@pytest.fixture
def mcp_server() -> object:
    """Build the MCP server of the REST API, which the tools call in process.

    One for each test: its client is bound to the event loop of the call that first used it.
    """
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    return build_mcp_server(restapi.app)


def _mcp_fetches(monkeypatch: pytest.MonkeyPatch, server: object, tool: str, params: dict[str, Any]) -> list[Options]:
    """Call an MCP tool up to the REST API's fetch, and return the options of each fetch it made (none if refused)."""
    from fastmcp import Client  # noqa: PLC0415

    taken = _take(monkeypatch, _GETTER[tool])
    # the REST API answers the stopped fetch with a 500, which the tool reports as its own error
    arguments = {**_REST_BASE[tool], **params}

    async def call() -> None:
        async with Client(server) as client:
            await client.call_tool(tool, arguments, raise_on_error=False)

    asyncio.run(call())
    return taken


def _mcp(monkeypatch: pytest.MonkeyPatch, server: object, tool: str, params: dict[str, Any]) -> Options:
    """Call an MCP tool up to the REST API's fetch, and return the options it would fetch with."""
    (options,) = _mcp_fetches(monkeypatch, server, tool, params)
    return options


def _rest_cases() -> list[Any]:
    return [pytest.param(case, endpoint, id=f"{case.option}-{endpoint}") for case in CASES for endpoint in case.rest]


def _cli_cases() -> list[Any]:
    return [pytest.param(case, command, id=f"{case.option}-{command}") for case in CASES for command in case.cli]


def _env_cases() -> list[Any]:
    return [
        pytest.param(case, endpoint, id=f"{case.option}-{endpoint}") for case in CASES for endpoint in case.endpoints
    ]


@pytest.mark.parametrize(("case", "endpoint"), _rest_cases())
def test_rest_query_parameter_sets_the_option(monkeypatch: pytest.MonkeyPatch, case: Case, endpoint: str) -> None:
    """Test a query parameter of a data endpoint gives the request the option."""
    options = _rest(monkeypatch, endpoint, case.rest[endpoint])
    assert _is_set(options, case)


@pytest.mark.parametrize(("case", "endpoint"), _env_cases())
def test_rest_environment_sets_the_option(monkeypatch: pytest.MonkeyPatch, case: Case, endpoint: str) -> None:
    """Test the server's WD_TS_* variable gives a request that leaves the option out the option."""
    monkeypatch.setenv(case.variable, case.env)
    options = _rest(monkeypatch, endpoint, {})
    assert _is_set(options, case)


@pytest.mark.parametrize(("case", "command"), _cli_cases())
def test_cli_option_sets_the_option(monkeypatch: pytest.MonkeyPatch, case: Case, command: str) -> None:
    """Test a command line option gives the request the option."""
    options = _cli(monkeypatch, command, case.cli[command])
    assert _is_set(options, case)


@pytest.mark.parametrize(("case", "command"), _env_cases())
def test_cli_environment_sets_the_option(monkeypatch: pytest.MonkeyPatch, case: Case, command: str) -> None:
    """Test the WD_TS_* variable gives a command that leaves the option out the option."""
    monkeypatch.setenv(case.variable, case.env)
    options = _cli(monkeypatch, command, [])
    assert _is_set(options, case)


#: the query parameters of a route that its tool does not take, by tool: the three that leave a station out, which a
#: model never used (GH-4471), and the thirteen that no model passed in the benchmark (GH-4318, `wigos_id` is not one).
#: The tool lets them go at the server's value and refuses any other (`test_mcp_slim_schemas.py`); the server's
#: `WD_TS_*` variable still sets them for a call that gives none, which `test_mcp_environment_sets_the_option` holds
_NOT_MCP_ARGUMENTS = frozenset(
    {("skip_empty", "values"), ("skip_threshold", "values"), ("skip_criteria", "values")}
    | {(name, "values") for name in ("convert_units", "limits", "station_window_end_buffer")}
    | {(f"plausibility_{check}", "values") for check in _UNUSED_CHECKS}
    | {("station_window_end_buffer", "stations")}
    | {("convert_units", tool) for tool in _GEO}
    | {(name, tool) for name in ("min_gain_of_value_pairs", "num_additional_stations") for tool in _GEO}
    | {("use_nearby_station_distance", "interpolate")}
)


def _takes_only_what_the_tool_takes(param: Any) -> bool:  # noqa: ANN401
    """Tell whether the REST parameters a case sends to an endpoint are all arguments of its tool."""
    case, endpoint = param.values
    return not any((name, endpoint) in _NOT_MCP_ARGUMENTS for name in case.rest[endpoint])


@pytest.mark.parametrize(
    ("case", "endpoint"), [param for param in _rest_cases() if _takes_only_what_the_tool_takes(param)]
)
def test_mcp_tool_argument_sets_the_option(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object, case: Case, endpoint: str
) -> None:
    """Test an argument of an MCP tool gives the request the option."""
    options = _mcp(monkeypatch, mcp_server, endpoint, case.rest[endpoint])
    assert _is_set(options, case)


def test_the_options_no_mcp_tool_takes_are_in_no_schema(mcp_server: object) -> None:
    """Test an option left out of the tools is no argument of its tool."""
    from fastmcp import Client  # noqa: PLC0415

    async def tools() -> dict[str, set[str]]:
        async with Client(mcp_server) as client:
            return {tool.name: set(tool.input_schema.get("properties", {})) for tool in await client.list_tools()}

    listed = asyncio.run(tools())
    for option, tool in _NOT_MCP_ARGUMENTS:
        assert option not in listed[tool], (option, tool)


#: what an operator who sets the skip options in the environment has, which `_mcp` calls are held to below
_SKIPPING = {"WD_TS_SKIP_EMPTY": "true", "WD_TS_SKIP_THRESHOLD": "0.5", "WD_TS_SKIP_CRITERIA": "max"}


def test_a_call_that_sends_what_the_server_uses_for_an_option_no_mcp_tool_takes_gets_the_servers_options(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object
) -> None:
    """Test the value the server uses is let go, so the fetch has the options of the environment, whatever is sent.

    With the environment set this tells a let-go value from a constant: a tool that compared with wetterdienst's
    defaults would refuse these three and make no fetch.
    """
    for name, value in _SKIPPING.items():
        monkeypatch.setenv(name, value)
    sent = {"skip_empty": True, "skip_threshold": 0.5, "skip_criteria": "max"}
    options = _mcp(monkeypatch, mcp_server, "values", sent)
    assert (options.skip_empty, options.skip_threshold, options.skip_criteria) == (True, 0.5, "max")


def test_a_call_that_sends_what_the_server_does_not_use_is_refused_and_fetches_nothing(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object
) -> None:
    """Test `skip_empty=false` on a server that skips is refused: it was let go, and the fetch skipped all the same."""
    for name, value in _SKIPPING.items():
        monkeypatch.setenv(name, value)
    assert _mcp_fetches(monkeypatch, mcp_server, "values", {"skip_empty": False}) == []


def test_a_call_that_sends_the_default_to_a_server_with_the_defaults_gets_the_defaults(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object
) -> None:
    """Test the defaults of the server are let go, and the fetch has them."""
    sent = {"skip_empty": False, "skip_threshold": 0.95, "skip_criteria": "min"}
    options = _mcp(monkeypatch, mcp_server, "values", sent)
    assert (options.skip_empty, options.skip_threshold, options.skip_criteria) == (False, 0.95, "min")


def _object_cases() -> list[Any]:
    """Give the cases of an argument that is a JSON object, as the object a tool's schema advertises."""
    return [
        pytest.param(
            case,
            endpoint,
            {name: json.loads(text) for name, text in case.rest[endpoint].items()},
            id=f"{case.option}-{endpoint}",
        )
        for case in CASES
        for endpoint in case.rest
        if all(text.startswith("{") for text in case.rest[endpoint].values())
        # not an argument of the tool, which `limits` was (GH-4318)
        and not any((name, endpoint) in _NOT_MCP_ARGUMENTS for name in case.rest[endpoint])
    ]


@pytest.mark.parametrize(("case", "endpoint", "arguments"), _object_cases())
def test_mcp_tool_object_argument_sets_the_option(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object, case: Case, endpoint: str, arguments: dict[str, Any]
) -> None:
    """Test an argument that is an object, as its schema advertises it, gives the request the option (GH-3737).

    FastMCP sent it as one query parameter for each key, which the endpoint refused with a 422.
    """
    options = _mcp(monkeypatch, mcp_server, endpoint, arguments)
    assert _is_set(options, case)


#: the object arguments of a tool whose options are not taken through a getter of the REST API, which these cases stand
#: in for, with the test that holds each; none is left since the climate stripes went (GH-4258)
_OBJECT_ARGUMENTS_HELD_ELSEWHERE: dict[tuple[str, str], str] = {}


def test_every_object_argument_of_a_tool_is_held_to_an_object_case(mcp_server: object) -> None:
    """Test no argument a tool advertises as an object is left out of the object cases of the tools."""
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import _object_arguments  # noqa: PLC0415

    async def tools() -> dict[str, set[str]]:
        async with Client(mcp_server) as client:
            return {tool.name: _object_arguments(tool.input_schema) for tool in await client.list_tools()}

    advertised = {(tool, name) for tool, names in asyncio.run(tools()).items() for name in names}
    held = {(param.values[1], name) for param in _object_cases() for name in param.values[2]}
    # an exemption of an argument no tool advertises any more is stale
    assert _OBJECT_ARGUMENTS_HELD_ELSEWHERE.keys() <= advertised
    assert advertised - _OBJECT_ARGUMENTS_HELD_ELSEWHERE.keys() == held


def test_an_object_is_found_behind_a_reference_and_a_nested_option() -> None:
    """Test an argument is an object where its schema says so by `$ref`, `oneOf`, `allOf` or an option of an option."""
    from wetterdienst.ui.mcp import _object_arguments  # noqa: PLC0415

    schema = {
        "properties": {
            "inline": {"anyOf": [{"type": "object", "additionalProperties": {"type": "string"}}, {"type": "null"}]},
            "ref": {"$ref": "#/$defs/Mapping"},
            "optional_ref": {"anyOf": [{"$ref": "#/$defs/Mapping"}, {"type": "null"}]},
            "one_of": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "all_of": {"allOf": [{"$ref": "#/$defs/Mapping"}]},
            "nested": {"anyOf": [{"anyOf": [{"type": "null"}, {"type": "object"}]}, {"type": "string"}]},
            "through_ref": {"$ref": "#/$defs/Wrapper"},
            "loop": {"$ref": "#/$defs/Loop"},
            "text": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "numbers": {"type": "array", "items": {"type": "object"}},
            "unknown_ref": {"$ref": "#/$defs/Missing"},
        },
        "$defs": {
            "Mapping": {"type": "object", "additionalProperties": {"type": "number"}},
            "Wrapper": {"anyOf": [{"$ref": "#/$defs/Mapping"}, {"type": "null"}]},
            "Loop": {"anyOf": [{"$ref": "#/$defs/Loop"}, {"type": "string"}]},
        },
    }
    assert _object_arguments(schema) == {"inline", "ref", "optional_ref", "one_of", "all_of", "nested", "through_ref"}


@pytest.mark.parametrize(("case", "endpoint"), _env_cases())
def test_mcp_environment_sets_the_option(
    monkeypatch: pytest.MonkeyPatch, mcp_server: object, case: Case, endpoint: str
) -> None:
    """Test the WD_TS_* variable gives an MCP tool that leaves the option out the option."""
    monkeypatch.setenv(case.variable, case.env)
    options = _mcp(monkeypatch, mcp_server, endpoint, {})
    assert _is_set(options, case)


def test_an_argument_outranks_the_environment_and_a_dict_is_merged_into_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test what the surfaces document of the environment: a value replaces it, a dict is merged into it.

    The unit targets the environment sets gain the entry the request gives, which wins where both name a
    quantity; the shape the request gives replaces the environment's, whatever that is.
    """
    monkeypatch.setenv("WD_TS_UNIT_TARGETS", json.dumps({"temperature": "degree_fahrenheit", "speed": "knots"}))
    monkeypatch.setenv("WD_TS_SHAPE", "wide")
    given = {"unit_targets": json.dumps({"temperature": "degree_kelvin"}), "shape": "long"}
    options = _rest(monkeypatch, "values", given)
    assert options.unit_targets == {"temperature": "degree_kelvin", "speed": "knots"}
    assert options.shape == "long"
    cli_options = _cli(monkeypatch, "values", [f"--unit-targets={given['unit_targets']}", "--shape=long"])
    assert cli_options.model_dump() == options.model_dump()


def test_a_check_given_is_laid_over_the_checks_the_environment_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    """The mode of one check given as an argument leaves the modes the environment sets for the others (GH-3676)."""
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__STUCK", "hard")
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__RANGE", "soft")
    options = _rest(monkeypatch, "values", {"plausibility_range": "hard", "plausibility_floor": "soft"})
    assert options.plausibility.model_dump() == {
        "range": "hard",
        "elevation": "hard",
        "stuck": "hard",
        "consistency": "hard",
        "floor": "soft",
        "limits": "hard",
        "source": "soft",
        "step": "soft",
        "relations": "soft",
    }
    cli_options = _cli(monkeypatch, "values", ["--plausibility-range=hard", "--plausibility-floor=soft"])
    assert cli_options.model_dump() == options.model_dump()
    # a request that names none takes the server's
    assert _rest(monkeypatch, "values", {}).plausibility.range == "soft"
    assert _cli(monkeypatch, "values", []).plausibility.stuck == "hard"


def test_one_mode_for_every_check_and_a_check_that_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    """`plausibility=soft` sets every check, and `plausibility_range=hard` beside it keeps that one hard (GH-3676)."""
    every = {
        "range": "soft",
        "elevation": "soft",
        "stuck": "soft",
        "consistency": "soft",
        "floor": "soft",
        "limits": "soft",
        "source": "soft",
        "step": "soft",
        "relations": "soft",
    }
    for surface, options in (
        ("rest", _rest(monkeypatch, "values", {"plausibility": "soft"})),
        ("cli", _cli(monkeypatch, "values", ["--plausibility=soft"])),
    ):
        assert options.plausibility.model_dump() == every, surface
    rest = _rest(monkeypatch, "values", {"plausibility": "soft", "plausibility_range": "hard"})
    cli = _cli(monkeypatch, "values", ["--plausibility=soft", "--plausibility-range=hard"])
    assert rest.plausibility.model_dump() == {**every, "range": "hard"} == cli.plausibility.model_dump()
    # the order on the command line is no matter: the check named wins
    reverse = _cli(monkeypatch, "values", ["--plausibility-range=hard", "--plausibility=soft"])
    assert reverse.plausibility.model_dump() == {**every, "range": "hard"}
    # and the environment's `WD_TS_PLAUSIBILITY` is the shorthand the request leaves out
    monkeypatch.setenv("WD_TS_PLAUSIBILITY", "soft")
    assert _rest(monkeypatch, "values", {}).plausibility.model_dump() == every
    assert _cli(monkeypatch, "values", ["--plausibility-floor=hard"]).plausibility.floor == "hard"
    assert _rest(monkeypatch, "values", {"plausibility": "hard"}).plausibility.range == "hard"


def test_the_check_source_is_soft_by_default_and_set_the_same_way_on_every_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`plausibility_source` is the mode of the check `source`, soft where nothing sets it, on every surface."""
    assert _rest(monkeypatch, "values", {}).plausibility.source == "soft"
    assert _cli(monkeypatch, "values", []).plausibility.source == "soft"
    assert _rest(monkeypatch, "values", {"plausibility_source": "hard"}).plausibility.source == "hard"
    assert _cli(monkeypatch, "values", ["--plausibility-source=hard"]).plausibility.source == "hard"
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__SOURCE", "hard")
    assert _rest(monkeypatch, "values", {}).plausibility.source == "hard"
    assert _cli(monkeypatch, "values", []).plausibility.source == "hard"
    # a request that names the mode wins over the host's
    assert _rest(monkeypatch, "values", {"plausibility_source": "soft"}).plausibility.source == "soft"
    assert _cli(monkeypatch, "values", ["--plausibility-source=soft"]).plausibility.source == "soft"


def test_the_limits_of_a_request_are_merged_into_the_ones_the_environment_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name a request gives replaces the environment's bounds for it; the others stay, as unit targets do."""
    monkeypatch.setenv("WD_TS_LIMITS", '{"temperature_air_mean_2m": [-30, 45], "humidity_relative": [0, 100]}')
    monkeypatch.setenv("WD_TS_PLAUSIBILITY__LIMITS", "soft")
    rest = _rest(monkeypatch, "values", {"limits": '{"temperature_air_mean_2m": [-10, null]}'})
    assert rest.limits == {"temperature_air_mean_2m": (-10.0, None), "humidity_relative": (0.0, 100.0)}
    cli_options = _cli(monkeypatch, "values", ["--limits=temperature_air_mean_2m=-10:"])
    assert cli_options.limits == rest.limits
    assert rest.plausibility.limits == "soft"
    # the mode of the check, given beside them
    assert _rest(monkeypatch, "values", {"plausibility_limits": "hard"}).plausibility.limits == "hard"
    assert _cli(monkeypatch, "values", ["--plausibility-limits=hard"]).plausibility.limits == "hard"


def test_the_command_line_reads_limits_as_json_or_as_name_low_high(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--limits` is a JSON object or `name=low:high`, repeated for more, an end left empty for none (GH-3687)."""
    as_json = _cli(monkeypatch, "values", ['--limits={"temperature_air_mean_2m": [-30, 45]}'])
    as_text = _cli(monkeypatch, "values", ["--limits=temperature_air_mean_2m=-30:45"])
    assert as_json.limits == as_text.limits == {"temperature_air_mean_2m": (-30.0, 45.0)}
    both = _cli(
        monkeypatch,
        "values",
        ['--limits={"humidity_relative": [0, 100]}', "--limits=daily/kl/temperature_air_max_2m=:50"],
    )
    assert both.limits == {
        "humidity_relative": (0.0, 100.0),
        "daily/climate_summary/temperature_air_max_2m": (None, 50.0),
    }


def test_the_last_limit_given_wins_for_a_key_spelled_in_two_ways(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name repeated moves to the end, so that it is the later spelling of its key (GH-3687)."""
    spelled = "daily/climate_summary/temperature_air_mean_2m"
    options = _cli(
        monkeypatch,
        "values",
        ["--limits=daily/kl/tmk=1:2", f"--limits={spelled}=3:4", "--limits=daily/kl/tmk=5:6"],
    )
    assert options.limits == {spelled: (5.0, 6.0)}


@pytest.mark.parametrize(
    "limits",
    [
        '{"nonsense": [1, 2]}',
        '{"temperature_air_mean_2m": [5, 1]}',
        '{"temperature_air_mean_2m": [null, null]}',
        '{"temperature_air_mean_2m": [1]}',
        '{"daily/kl/nonsense": [1, 2]}',
        "[1, 2]",
        "not json",
    ],
)
def test_limits_that_are_no_limits_are_refused_by_rest(limits: str) -> None:
    """An unknown name, an inverted or empty pair and text that is no object are the request's 4xx (GH-3687)."""
    response = TestClient(restapi.app, raise_server_exceptions=False).get(
        "/api/values", params={**_REST_BASE["values"], "limits": limits}
    )
    assert response.status_code in {400, 422}, response.text


@pytest.mark.parametrize(
    "limit",
    [
        "nonsense=1:2",
        "temperature_air_mean_2m=5:1",
        "temperature_air_mean_2m=:",
        "temperature_air_mean_2m=1",
        "t=nan:1",
    ],
)
def test_limits_that_are_no_limits_are_a_usage_error_of_the_command_line(limit: str) -> None:
    """The same, as a usage error (GH-3687)."""
    result = CliRunner().invoke(cli, ["values", *_CLI_BASE["values"], f"--limits={limit}"])
    assert result.exit_code == 2, result.output


def test_a_value_that_is_no_mode_is_refused_by_rest_and_the_command_line() -> None:
    """`plausibility=off` is a 422 and a usage error, as `plausibility_range=off` is."""
    response = TestClient(restapi.app).get("/api/values", params={**_REST_BASE["values"], "plausibility": "off"})
    assert response.status_code == 422
    result = CliRunner().invoke(cli, ["values", *_CLI_BASE["values"], "--plausibility=off"])
    assert result.exit_code == 2


def _getter_options(getter: Callable[..., object], monkeypatch: pytest.MonkeyPatch, request: object) -> Options:
    """Run a getter of `ui.core` to the request it builds, and return the options that request is built with."""
    from wetterdienst.ui import core  # noqa: PLC0415

    built: list[dict[str, object]] = []

    def stations_request(**kwargs: object) -> object:
        built.append(kwargs)
        raise _Taken

    monkeypatch.setattr(core, "_get_stations_request", stations_request)
    with pytest.raises(_Taken):
        getter(api=None, request=request, settings=Settings(), options=Options(humanize=False))
    (kwargs,) = built
    return kwargs["options"]  # ty: ignore[invalid-return-type]


@pytest.mark.parametrize("getter", ["get_values", "get_interpolate", "get_summarize"])
def test_the_getters_pass_their_options_to_the_request(monkeypatch: pytest.MonkeyPatch, getter: str) -> None:
    """Test each getter of the values hands the options it is given on, and does not read them out of the settings."""
    from wetterdienst.ui import core  # noqa: PLC0415

    model = {"get_values": core.ValuesRequest, "get_interpolate": core.InterpolationRequest}.get(
        getter, core.SummaryRequest
    )
    request = model.model_validate({**_REST_BASE[getter.removeprefix("get_")]})
    options = _getter_options(getattr(core, getter), monkeypatch, request)
    assert options.humanize is False


def test_a_request_is_built_with_the_options_given() -> None:
    """Test the request built for a getter carries the options, which the host's settings no longer do."""
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415
    from wetterdienst.ui import core  # noqa: PLC0415

    request = core.ValuesRequest.model_validate(_REST_BASE["values"])
    built = core._get_stations_request(  # noqa: SLF001
        api=DwdObservationRequest,
        request=request,
        timestamp=None,
        settings=Settings(),
        options=Options(humanize=False, shape="wide"),
    )
    assert (built.options.humanize, built.options.shape) == (False, "wide")


def test_the_glossary_reports_the_units_of_the_options_given() -> None:
    """Test the glossary names the unit a values request with these options returns."""
    from wetterdienst.ui.core import get_glossary  # noqa: PLC0415

    entries = get_glossary(parameter="temperature_air_mean_2m", options=Options(unit_targets=_FAHRENHEIT))
    assert {entry["unit"] for entry in entries if entry["unit_type"] == "temperature"} == {"degree_fahrenheit"}


def test_the_glossary_reads_the_environments_options_when_given_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a glossary asked without options reports the unit the server's WD_TS_UNIT_TARGETS sets."""
    from wetterdienst.ui.core import get_glossary  # noqa: PLC0415

    monkeypatch.setenv("WD_TS_UNIT_TARGETS", json.dumps(_FAHRENHEIT))
    entries = get_glossary(parameter="temperature_air_mean_2m")
    assert {entry["unit"] for entry in entries if entry["unit_type"] == "temperature"} == {"degree_fahrenheit"}


@pytest.mark.parametrize("path", ["/api/settings", "/api/settings?humanize=false", "/api/glossary"])
def test_a_malformed_host_setting_is_the_bare_500_where_only_options_are_read(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    """Test the endpoints that report options alone still refuse a server whose host settings are malformed."""
    monkeypatch.setenv("WD_CACHE_DISABLE", "not-a-bool")
    response = TestClient(restapi.app, raise_server_exceptions=False).get(path)
    assert response.status_code == 500, response.text


@pytest.mark.parametrize(
    "args",
    [
        ["values", *_CLI_BASE["values"], '--unit-targets={"foo": "bar"}'],
        ["interpolate", *_CLI_BASE["interpolate"], '--interpolation-station-distance={"foo": 1}'],
        ["summarize", *_CLI_BASE["summarize"], '--summary-station-distance={"foo": 1}'],
    ],
)
def test_a_malformed_host_setting_is_told_before_an_option_is(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Test the environment is not the command line's to fix: its error comes before a bad option's."""
    monkeypatch.setenv("WD_CACHE_DISABLE", "not-a-bool")
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1, result.output
    assert "WD_CACHE_DISABLE is invalid" in result.output
