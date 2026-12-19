# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the snippets of the app's "Get this data" dialog to the library and to the command line (GH-4801).

The dialog (`app/app/components/GetThisData.vue`) writes the request behind a tool's table as Python and as a
command of the command line, from the query the tool sends to the REST API (`app/app/utils/data-request.ts`).
`app/tests/fixtures/data-request-snippets.json` holds what it writes for every case of
`app/tests/helpers/data-request-cases.ts`, and `app/tests/unit/data-request.test.ts` keeps it equal to what the
code writes.

This test runs those snippets against the real library, where the methods that read from a provider are stand-ins
that keep the signature (`autospec`), so that nothing is downloaded: the request is built for real (`Options`
takes the keywords, the request class takes the arguments, the station selection and the estimate take theirs).
The command line is parsed for real by click, which refuses an option, a choice or a number that is not its own.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import os
import shlex
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from wetterdienst import Options, Wetterdienst
from wetterdienst.model.history import TimeseriesHistory
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.result import (
    HistoryResult,
    InterpolatedValuesResult,
    StationsResult,
    SummarizedValuesResult,
    ValuesResult,
)
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.dwd.kostra import DwdKostraRequest, DwdKostraResult
from wetterdienst.ui.cli import cli
from wetterdienst.util.datetime import parse_date_window, timestamp_parts

UNIT_DEFAULTS = json.loads(
    (Path(__file__).parents[2] / "app" / "tests" / "unit" / "unit-target-defaults.json").read_text()
)
_FILE = json.loads(
    (Path(__file__).parents[2] / "app" / "tests" / "fixtures" / "data-request-snippets.json").read_text()
)
LIBRARY = _FILE.pop("_library")
SNIPPETS = _FILE


# : the option of the library each key of the REST query is, the one table of the app (`OPTION_KEYS`) written again,
# so that a wrong entry of it fails here
OPTION_OF_KEY = {
    "humanize": "humanize",
    "convert_units": "convert_units",
    "shape": "shape",
    "skip_empty": "skip_empty",
    "skip_threshold": "skip_threshold",
    "skip_criteria": "skip_criteria",
    "drop_nulls": "drop_nulls",
    "interpolation_station_distance": "geo_station_distance",
    "interpolation_station_distance_homogeneous": "geo_station_distance_homogeneous",
    "interpolation_station_distance_heterogeneous": "geo_station_distance_heterogeneous",
    "summary_station_distance": "geo_station_distance",
    "summary_station_distance_homogeneous": "geo_station_distance_homogeneous",
    "summary_station_distance_heterogeneous": "geo_station_distance_heterogeneous",
    "use_nearby_station_distance": "geo_use_nearby_station_distance",
    "min_gain_of_value_pairs": "geo_min_gain_of_value_pairs",
    "num_additional_stations": "geo_num_additional_stations",
}


def _typed(key: str, value: Any) -> Any:  # noqa: ANN401
    """Give the value of a key of the query as the library holds it."""
    if key in {"interpolation_station_distance", "summary_station_distance"}:
        return json.loads(value)
    return value


def _run(code: str, operation: str) -> dict[str, Any]:
    """Run the Python snippet against the real library, with what reads from a provider replaced by stand-ins."""
    seen: dict[str, Any] = {}
    stations = mock.MagicMock(name="stations")
    history = mock.MagicMock(name="history")
    history.to_json.return_value = "{}"
    stations.history.return_value.query.return_value = iter([history])
    seen["stations"], seen["history"] = stations, history

    def filter_by_station_id(self: TimeseriesRequest, station_id: Any) -> Any:  # noqa: ANN401
        seen["request"], seen["station_id"] = self, station_id
        return stations

    def estimate(name: str) -> Any:  # noqa: ANN401
        def call(self: TimeseriesRequest, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            seen["request"], seen["estimate"] = self, (name, args, kwargs)
            return mock.MagicMock(name=name)

        return call

    # `autospec` binds the stand-ins to the real signatures: a keyword that is no argument of the method is a TypeError
    with (
        mock.patch.object(TimeseriesRequest, "filter_by_station_id", autospec=True, side_effect=filter_by_station_id),
        mock.patch.object(TimeseriesRequest, "interpolate", autospec=True, side_effect=estimate("interpolate")),
        mock.patch.object(TimeseriesRequest, "summarize", autospec=True, side_effect=estimate("summarize")),
        mock.patch.object(
            TimeseriesRequest,
            "interpolate_by_station_id",
            autospec=True,
            side_effect=estimate("interpolate_by_station_id"),
        ),
        mock.patch.object(
            TimeseriesRequest, "summarize_by_station_id", autospec=True, side_effect=estimate("summarize_by_station_id")
        ),
        mock.patch.object(
            DwdKostraRequest,
            "query",
            autospec=True,
            side_effect=lambda self: seen.update(request=self) or mock.MagicMock(),
        ),
        mock.patch("builtins.print"),
    ):
        compiled = compile(code, f"<snippet {operation}>", "exec")
        exec(compiled, {"__name__": "__snippet__"})  # noqa: S102
    return seen


def test_the_request_classes_are_the_registry() -> None:
    """Hold the app's table of request classes to the registry, both ways: a new network without an entry fails here."""
    registry = {
        f"{provider}/{network}": path
        for provider, networks in Wetterdienst.registry.items()
        for network, path in networks.items()
        if (provider, network) not in Wetterdienst.standalone
    }
    assert LIBRARY["request_classes"] == registry


def test_the_defaults_the_snippets_leave_out_are_the_options_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold the options the snippets leave out to `Options()`, without an environment that changes them."""
    for name in [name for name in os.environ if name.startswith("WD_TS_")]:
        monkeypatch.delenv(name)
    options = Options()
    for name, value in LIBRARY["option_defaults"].items():
        assert getattr(options, name) == value, name
    # the options of the app that are the library's `Options`, with no default left out that is not written down
    assert not set(LIBRARY["option_defaults"]) - set(Options.model_fields)


def test_what_the_snippets_call_on_a_result_is_there() -> None:
    """Hold the names the snippets use on the stand-ins (stations, readers, results) to the real classes."""
    assert not inspect.signature(StationsResult.values).bind(None).kwargs
    assert not inspect.signature(StationsResult.history).bind(None).kwargs
    assert not inspect.signature(TimeseriesValues.all).bind(None).kwargs
    assert not inspect.signature(TimeseriesHistory.query).bind(None).kwargs
    assert "sections" in inspect.signature(HistoryResult.to_json).parameters
    for result in (ValuesResult, InterpolatedValuesResult, SummarizedValuesResult):
        assert "df" in {field.name for field in dataclasses.fields(result)} or hasattr(result, "df"), result
    assert hasattr(DwdKostraResult, "to_dict")


def _check_request(request: Any, query: dict[str, Any]) -> None:  # noqa: ANN401
    """Hold the request the snippet built to the query: the datasets, the window, the periods and the lead time."""
    # a dataset may be named by an alias (`kl` is the climate summary): the resolution is what is held
    assert request.parameters
    assert request.parameters[0].dataset.resolution.name.lower() == query["parameters"].split(",")[0].split("/")[0]
    if "timestamp" in query:
        # the window of the request is the one the REST API reads from `timestamp`, from the same bounds
        parts = timestamp_parts(query["timestamp"])
        start, _ = parse_date_window(parts[0])
        _, end = parse_date_window(parts[-1])
        assert (request.start, request.end) == type(request)._convert_timestamps(start, end), query["timestamp"]  # noqa: SLF001
    if "periods" in query:
        assert {period.value for period in request.periods} == set(query["periods"].split(",")), "periods"
    if "lead_time" in query:
        assert request.lead_time.name.lower() == query["lead_time"], "lead_time"


def _check_options(request: Any, query: dict[str, Any]) -> None:  # noqa: ANN401
    """Hold the `Options` the snippet built to the options of the query."""
    for key, option in OPTION_OF_KEY.items():
        if key in query:
            held = getattr(request.options, option)
            asked = _typed(key, query[key])
            if isinstance(asked, dict):
                # a per-parameter distance is laid over the radius of every other parameter
                assert {name: held[name] for name in asked} == asked, key
            else:
                assert _same(held, asked), key
    for unit_type, unit in json.loads(query.get("unit_targets", "{}")).items():
        # what the snippet leaves out is the library's own default, which `test_app_unit_target_defaults.py` holds the
        # app's list to
        assert request.options.unit_targets.get(unit_type, UNIT_DEFAULTS[unit_type]["default"]) == unit, unit_type


@pytest.mark.parametrize("name", SNIPPETS)
def test_python_is_the_request_on_the_library(name: str) -> None:
    """Run the Python of a case: the library builds the request with what the query names."""
    case = SNIPPETS[name]
    query, operation = case["query"], case["operation"]
    seen = _run(case["python"], operation)
    request = seen["request"]

    if operation == "kostra":
        assert request.latitude == query["latitude"]
        assert request.longitude == query["longitude"]
        assert request.version == query.get("version", "2020").upper()
        return

    _check_request(request, query)
    _check_options(request, query)
    if operation in {"values", "history"}:
        assert tuple(seen["station_id"]) == tuple(query["stations"].split(","))
    if operation == "values":
        seen["stations"].values.assert_called_once_with()
    elif operation == "history":
        sections = query.get("sections")
        seen["history"].to_json.assert_called_once()
        assert seen["history"].to_json.call_args.kwargs.get("sections") == (set(sections) if sections else None)
    else:
        name_called, args, kwargs = seen["estimate"]
        assert name_called == operation
        assert kwargs["latlon"] == (query["latitude"], query["longitude"])
        assert kwargs.get("elevation") == query.get("elevation")
        assert not args


@pytest.mark.parametrize("name", SNIPPETS)
def test_command_is_a_command_of_the_command_line(name: str) -> None:
    """Parse the command of a case with click: each option is the command's own and holds what the query says."""
    case = SNIPPETS[name]
    query = case["query"]
    tokens = shlex.split(case["cli"].replace(" \\\n", " "))
    assert tokens[0] == "wetterdienst"
    command = cli.commands[tokens[1]]
    assert tokens[1] == case["operation"]
    context = command.make_context(tokens[1], tokens[2:], resilient_parsing=False)
    for key, value in query.items():
        if key in {"with_metadata", "unit_targets"}:
            continue
        # an option the command leaves out is the library's own default (the command takes it as none or the same)
        if (
            key in OPTION_OF_KEY
            and OPTION_OF_KEY[key] in LIBRARY["option_defaults"]
            and _typed(key, value) == LIBRARY["option_defaults"][OPTION_OF_KEY[key]]
        ):
            assert context.params[key] in {None, LIBRARY["option_defaults"][OPTION_OF_KEY[key]]}, key
            continue
        # the option of the design rainfall's `version` is held as `kostra_version`
        assert _same(
            context.params["kostra_version" if key == "version" and case["operation"] == "kostra" else key], value
        ), key


def _same(parsed: Any, expected: Any) -> bool:  # noqa: ANN401
    """Tell whether what click parsed is what the query says (a list is the comma-separated text, and so on)."""
    if isinstance(expected, str) and expected in {"true", "false"}:
        expected = expected == "true"
    if isinstance(parsed, str) and isinstance(expected, list):
        return parsed == ",".join(expected)
    if isinstance(parsed, (list, tuple)):
        return list(parsed) == (expected.split(",") if isinstance(expected, str) else expected)
    if isinstance(expected, str) and isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
        return float(expected) == float(parsed)
    if isinstance(expected, str) and expected.startswith("{"):
        return json.loads(expected) == (json.loads(parsed) if isinstance(parsed, str) else parsed)
    return parsed == expected
