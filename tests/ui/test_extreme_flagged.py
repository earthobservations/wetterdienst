# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An extreme that is a flagged reading is told as `extreme-flagged` on every surface (GH-4574).

A station's daily minimum temperature (`flagged_extremes_stub`): the lowest is -5 °C, marked as of a period that had
not ended, the third lowest is an estimated 0.04 and the second a clean 0.02. A request that puts the first at the
top names it; one that puts the clean one at the top does not; and one whose rows hold the estimated one names that.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.ui.flagged_extremes_stub import (
    CLEAN_LOW_DAY,
    ESTIMATED_DAY,
    ESTIMATED_FLAGS,
    INCOMPLETE_FLAGS,
    LOW_DAY,
    PARAMETERS,
    STATION,
    WINDOW,
    serve,
)
from wetterdienst import Settings
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.ui.cli import cli
from wetterdienst.ui.restapi import app
from wetterdienst.util.response_warnings import RESPONSE_WARNING_RECORD, begin_response, recorded_warnings

_CODE = "extreme-flagged"
_BASE = {
    "provider": "chmi",
    "network": "observation",
    "parameters": PARAMETERS,
    "timestamp": WINDOW,
    "stations": STATION,
}


@pytest.fixture(autouse=True)
def _stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the Thames at Kingston from memory on every test of this module."""
    serve(monkeypatch)


def _day(row: dict[str, Any]) -> str:
    return row["date"][:10] if "date" in row else row["timestamp"][:10]


def _told(warnings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [w for w in warnings if w["code"] == _CODE]


def _rest(**params: Any) -> dict[str, Any]:  # noqa: ANN401
    response = TestClient(app).get("/api/values", params={**_BASE, **params})
    assert response.status_code == 200, response.text
    return response.json()


def _library(**rows: Any) -> tuple[Any, list[dict[str, Any]]]:  # noqa: ANN401
    begin_response()
    request = ChmiObservationRequest(
        parameters=[("daily", "data", "temperature_air_min_2m")],
        start="1999-05-10",
        end="1999-05-24",
        settings=Settings(),
    ).filter_by_station_id(STATION)
    result = request.values().all(**rows)
    return result, _told([dict(w) for w in recorded_warnings()])


def test_the_lowest_row_that_is_flagged_incomplete_is_named_with_its_value_and_flag() -> None:
    """The case of task U7: `sort=value&first=1` puts the -5 at the top, and the warning names it."""
    answer = _rest(sort="value", first=1)
    assert [(_day(v), v["value"]) for v in answer["values"]] == [(LOW_DAY, -5.0)]
    (warning,) = _told(answer["metadata"]["warnings"])
    message = warning["message"]
    assert f"station {STATION} at {LOW_DAY}" in message
    assert "daily/data/temperature_air_min_2m" in message
    assert "-5" in message
    assert f"`{INCOMPLETE_FLAGS}`" in message
    assert "(incomplete)" in message
    assert warning["parameter"] == "daily/data/temperature_air_min_2m"
    assert warning["stations"] == [STATION]


def test_the_highest_and_the_clean_lowest_row_are_not_named() -> None:
    """No warning where the row at the top is a clean reading: the highest, or the lowest of the clean ones."""
    assert not _told(_rest(sort="-value", first=1)["metadata"]["warnings"])
    clean = _rest(filter="value>=0", sort="value", first=1)
    assert [(_day(v), v["value"]) for v in clean["values"]] == [(CLEAN_LOW_DAY, 0.02)]
    assert not _told(clean["metadata"]["warnings"])


def test_a_flagged_row_that_is_not_the_top_one_is_named_when_first_keeps_it() -> None:
    """Leave the -5 out: the clean 0.02 is the top row and the estimated 0.04 the second, which `first=2` keeps."""
    kept = {"filter": "value>=0", "sort": "value"}
    one = _rest(**kept, first=1)
    assert [_day(v) for v in one["values"]] == [CLEAN_LOW_DAY]
    assert not _told(one["metadata"]["warnings"])
    two = _rest(**kept, first=2)
    assert [_day(v) for v in two["values"]] == [CLEAN_LOW_DAY, ESTIMATED_DAY]
    (warning,) = _told(two["metadata"]["warnings"])
    assert f"at {ESTIMATED_DAY}" in warning["message"]
    assert f"`{ESTIMATED_FLAGS}`" in warning["message"]
    assert "(estimated)" in warning["message"]
    assert CLEAN_LOW_DAY not in warning["message"]
    assert warning["message"].startswith("1 of the rows the options chose is flagged")


def test_a_sort_alone_looks_at_the_top_row_of_each_series_only() -> None:
    """Without `first` the answer is the whole series: only its top row is the extreme."""
    answer = _rest(sort="value")
    (warning,) = _told(answer["metadata"]["warnings"])
    assert f"at {LOW_DAY}" in warning["message"]
    assert warning["message"].startswith("1 of the rows the options put first is flagged")
    # the highest first: the top is a clean reading, however many flagged ones follow
    assert not _told(_rest(sort="-value")["metadata"]["warnings"])


def test_no_warning_where_the_sort_is_no_value_order_or_there_is_no_sort() -> None:
    """The earliest day is no extreme, and a `filter` alone chooses rows without ordering them."""
    assert not _told(_rest(sort="timestamp", first=15)["metadata"]["warnings"])
    assert not _told(_rest(filter="value<0")["metadata"]["warnings"])
    assert not _told(_rest()["metadata"]["warnings"])


def test_the_command_line_logs_it_and_the_json_carries_it(caplog: pytest.LogCaptureFixture) -> None:
    """The command line puts the warning in the `metadata` of its JSON and logs it, as it logs every warning."""
    with caplog.at_level(logging.WARNING):
        result = CliRunner().invoke(
            cli,
            [
                "values",
                "--provider=chmi",
                "--network=observation",
                f"--parameters={PARAMETERS}",
                f"--timestamp={WINDOW}",
                f"--stations={STATION}",
                "--sort=value",
                "--first=1",
            ],
        )
    assert result.exit_code == 0, result.output
    (warning,) = _told(json.loads(result.stdout)["metadata"]["warnings"])
    assert f"`{INCOMPLETE_FLAGS}`" in warning["message"]
    logged = [r for r in caplog.records if getattr(r, RESPONSE_WARNING_RECORD, None) == _CODE]
    assert len(logged) == 1


def _tool(**arguments: Any) -> dict[str, Any]:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("values", {**_BASE, "format": "json", **arguments}, raise_on_error=False)

    result = asyncio.run(call())
    assert not result.is_error, result
    answer = result.structured_content
    return answer.get("result", answer)


def test_the_tool_carries_it_in_the_metadata_of_its_answer() -> None:
    """An MCP tool answers with the warning in its `metadata`, as REST does, in the format the tool is asked for."""
    (warning,) = _told(_tool(sort="value", first=1)["metadata"]["warnings"])
    assert f"station {STATION} at {LOW_DAY}" in warning["message"]
    assert not _told(_tool(sort="-value", first=1)["metadata"]["warnings"])


def test_the_library_records_it_for_the_answer_being_served_and_logs_it(caplog: pytest.LogCaptureFixture) -> None:
    """A caller of the library reads it in the log; where an answer is being built it is recorded as well."""
    with caplog.at_level(logging.WARNING):
        result, recorded = _library(sort="value", first=1)
    assert result.df.get_column("value").to_list() == [-5.0]
    assert [w["code"] for w in recorded] == [_CODE]
    assert [r.getMessage() for r in caplog.records if getattr(r, RESPONSE_WARNING_RECORD, None) == _CODE] == [
        recorded[0]["message"]
    ]


def test_choosing_the_rows_of_a_result_tells_it_too() -> None:
    """`ValuesResult.selected_rows` is the same choice over rows already held, and the same warning."""
    result, _ = _library()
    begin_response()
    chosen = result.selected_rows(sort="value", first=1)
    assert chosen.df.get_column("value").to_list() == [-5.0]
    (warning,) = _told([dict(w) for w in recorded_warnings()])
    assert f"at {LOW_DAY}" in warning["message"]


def test_the_tool_answers_in_the_compact_format_by_default_and_the_warning_is_in_its_header() -> None:
    """A tool's `values` that gives no `format` is compact, and the warning is a header line of the text."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("values", {**_BASE, "sort": "value", "first": 1}, raise_on_error=False)

    result = asyncio.run(call())
    assert not result.is_error, result
    answer = result.structured_content
    text = answer.get("result", answer)
    line = next(line for line in text.splitlines() if line.startswith(f"# warning {_CODE}:"))
    assert f"station {STATION} at {LOW_DAY}" in line
    assert f"`{INCOMPLETE_FLAGS}`" in line


# statistics: the `min` and `max` of the groups


def _statistics(**params: Any) -> dict[str, Any]:  # noqa: ANN401
    response = TestClient(app).get("/api/v1/statistics", params={**_BASE, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_group_whose_minimum_is_a_flagged_reading_is_named_with_its_date_value_and_flag() -> None:
    """The year 1999 has its minimum at the -5 of the 17th: the warning names the group, the date and the flag."""
    answer = _statistics(aggregate="min,max", by="year")
    (group,) = answer["series"][0]["groups"]
    assert (group["min"], group["min_at"], group["max"]) == (-5.0, f"{LOW_DAY}T00:00:00.000000+00:00", 1.2)
    (warning,) = _told(answer["metadata"]["warnings"])
    message = warning["message"]
    assert message.startswith("1 of the extremes of the groups is flagged")
    assert f"station {STATION}, year 1999 (daily/data/temperature_air_min_2m): min -5 at {LOW_DAY}" in message
    assert f"`{INCOMPLETE_FLAGS}`" in message
    assert "max" not in message.split("flagged as doubtful")[1].split("`quality_flags`:")[1]
    assert warning["parameter"] == "daily/data/temperature_air_min_2m"
    assert warning["stations"] == [STATION]


def test_the_warning_is_independent_of_the_completeness_of_the_group() -> None:
    """The window is ten of 365 days of 1999: the group is incomplete, its mean null, its extremes not, both told."""
    answer = _statistics(aggregate="mean,min", by="year")
    (group,) = answer["series"][0]["groups"]
    assert group["complete"] is False
    assert group["mean"] is None
    assert group["min"] == -5.0
    codes = {w["code"] for w in answer["metadata"]["warnings"]}
    assert {"incomplete-groups", _CODE} <= codes


def test_a_clean_extreme_or_an_aggregate_without_extremes_is_not_named() -> None:
    """The maximum of the year is a clean reading, and a `count` or a `mean` has no extreme."""
    assert not _told(_statistics(aggregate="max", by="year")["metadata"]["warnings"])
    assert not _told(_statistics(aggregate="mean,count", by="year")["metadata"]["warnings"])


def test_a_flagged_group_that_is_not_the_top_one_is_named_when_the_answer_holds_it() -> None:
    """By day, with the -5 left out: the minimum of the second group of the answer is the estimated 0.04."""
    kept = {"aggregate": "min", "by": "day", "filter": "value>=0", "sort": "min"}
    one = _statistics(**kept, first=1)
    assert [g["min"] for g in one["series"][0]["groups"]] == [0.02]
    assert not _told(one["metadata"]["warnings"])
    two = _statistics(**kept, first=2)
    assert [g["min"] for g in two["series"][0]["groups"]] == [0.02, 0.04]
    (warning,) = _told(two["metadata"]["warnings"])
    assert f"min 0.04 at {ESTIMATED_DAY}" in warning["message"]
    assert "(estimated)" in warning["message"]
    assert LOW_DAY not in warning["message"]


def test_statistics_over_the_command_line_the_tool_and_python_name_the_group_too(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The command line carries it in the JSON and logs it, the tool in its answer, Python in the log."""
    result = CliRunner().invoke(
        cli,
        [
            "statistics",
            "--provider=chmi",
            "--network=observation",
            f"--parameters={PARAMETERS}",
            f"--timestamp={WINDOW}",
            f"--stations={STATION}",
            "--aggregate=min",
            "--by=year",
        ],
    )
    assert result.exit_code == 0, result.output
    (warning,) = _told(json.loads(result.stdout)["metadata"]["warnings"])
    assert f"min -5 at {LOW_DAY}" in warning["message"]
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            # the tool answers the compact text where a call gives no `format` (GH-4513), which names the group too
            # (`tests/ui/test_compact_statistics.py`); the JSON is asked for here
            return await client.call_tool(
                "statistics", {**_BASE, "aggregate": "min", "by": "year", "format": "json"}, raise_on_error=False
            )

    tool = asyncio.run(call())
    assert not tool.is_error, tool
    answer = tool.structured_content
    (told,) = _told(answer.get("result", answer)["metadata"]["warnings"])
    assert f"min -5 at {LOW_DAY}" in told["message"]
    begin_response()
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        request = ChmiObservationRequest(
            parameters=[("daily", "data", "temperature_air_min_2m")],
            start="1999-05-10",
            end="1999-05-24",
            settings=Settings(),
        ).filter_by_station_id(STATION)
        request.values().statistics("min", by="year")
    (recorded,) = _told([dict(w) for w in recorded_warnings()])
    assert f"min -5 at {LOW_DAY}" in recorded["message"]
    assert len([r for r in caplog.records if getattr(r, RESPONSE_WARNING_RECORD, None) == _CODE]) == 1


def test_the_flags_the_groups_carry_are_no_column_of_the_answer() -> None:
    """The flags of the reading a `min` is attained at are kept to tell it, and are not part of the answer."""
    begin_response()
    request = ChmiObservationRequest(
        parameters=[("daily", "data", "temperature_air_min_2m")],
        start="1999-05-10",
        end="1999-05-24",
        settings=Settings(),
    ).filter_by_station_id(STATION)
    result = request.values().statistics("min,max", by="year")
    assert result.df.columns == [
        "station_id",
        "resolution",
        "dataset",
        "parameter",
        "year",
        "min",
        "min_at",
        "max",
        "max_at",
        "searched",
        "expected",
        "complete",
    ]
    (group,) = result.to_dict()["series"][0]["groups"]
    assert not any("flags" in key for key in group)


# a parameter's name as the key of `sort`: the timestamps are ordered by its reading


@pytest.mark.parametrize("shape", ["long", "wide"])
def test_a_sort_by_a_parameters_name_looks_at_that_parameters_reading_in_either_shape(shape: str) -> None:
    """`sort=<name>` puts the timestamp of the -5 first; the wide shape has the flags beside the column."""
    answer = _rest(sort="temperature_air_min_2m", first=1, shape=shape)
    (warning,) = _told(answer["metadata"]["warnings"])
    assert f"station {STATION} at {LOW_DAY}" in warning["message"]
    assert f"`{INCOMPLETE_FLAGS}`" in warning["message"]
    assert warning["parameter"] == "daily/data/temperature_air_min_2m"
    clean = _rest(sort="-temperature_air_min_2m", first=1, shape=shape)
    assert not _told(clean["metadata"]["warnings"])


# a key that is no value before the value key: the first rows are not the extremes


@pytest.mark.parametrize(
    "sort",
    [
        pytest.param("timestamp,value", id="timestamp"),
        pytest.param("-timestamp,value", id="latest first"),
        pytest.param("day,value", id="day"),
        pytest.param("hour,value", id="hour"),
        pytest.param("year,value", id="year, which the default group (the station) does not hold"),
        pytest.param("timestamp,temperature_air_min_2m", id="a name after a time"),
    ],
)
def test_a_time_key_before_the_value_key_makes_the_first_rows_no_extremes(sort: str) -> None:
    """`sort=timestamp,value&first=3` is the three earliest days: the -5 or the estimated one is no extreme."""
    for first in (3, 10):
        answer = _rest(sort=sort, first=first)
        assert not _told(answer["metadata"]["warnings"]), (sort, first)
    # the same rows, put in the order of their value, are the extremes
    assert _told(_rest(sort="value", first=10)["metadata"]["warnings"])


@pytest.mark.parametrize(
    ("sort", "extra"),
    [
        pytest.param("station_id,value", {}, id="the station, which the default group holds"),
        pytest.param("year,value", {"by": "station_id,year"}, id="the year, which by holds"),
        pytest.param("year,temperature_air_min_2m", {"by": "station_id,year"}, id="a name after a column of by"),
    ],
)
def test_a_key_the_group_holds_before_the_value_key_leaves_the_value_the_order(
    sort: str, extra: dict[str, str]
) -> None:
    """Within a group such a key is the same for every row, so the rows are still ordered by the value."""
    answer = _rest(sort=sort, first=1, **extra)
    (warning,) = _told(answer["metadata"]["warnings"])
    assert f"at {LOW_DAY}" in warning["message"]


# the advice of the warning can be followed


@pytest.mark.parametrize("shape", ["long", "wide"])
@pytest.mark.parametrize("sort", ["value", "temperature_air_min_2m"])
def test_the_filter_the_warning_advises_is_one_the_request_accepts_and_leaves_the_reading_out(
    sort: str, shape: str
) -> None:
    """A sort by a parameter's name is advised a `filter` on that name: `value` beside a name is a refusal."""
    if sort == "value" and shape == "wide":
        pytest.skip("`value` is not a column of the wide shape")
    answer = _rest(sort=sort, first=1, shape=shape)
    (warning,) = _told(answer["metadata"]["warnings"])
    (key,) = re.findall(r"`filter` on `(\w+)`", warning["message"])
    assert key == sort
    followed = _rest(sort=sort, first=1, shape=shape, filter=f"{key}>=0")
    assert LOW_DAY not in json.dumps(followed["values"])
    assert not _told(followed["metadata"]["warnings"])


def test_a_filter_on_value_beside_a_parameters_name_is_what_the_advice_must_not_be() -> None:
    """The reason the advice names the key: `value` beside a name in one selection is refused."""
    refused = TestClient(app).get(
        "/api/values", params={**_BASE, "sort": "temperature_air_min_2m", "first": 1, "filter": "value>=0"}
    )
    assert refused.status_code == 400


def test_statistics_without_first_does_not_advise_a_larger_first() -> None:
    """Groups of a request without `first` are all in the answer: there is no larger `first` to ask for."""
    without = _told(_statistics(aggregate="min", by="year")["metadata"]["warnings"])[0]["message"]
    assert "`first`" not in without
    assert "`filter` on `value`" in without
    with_first = _told(_statistics(aggregate="min", by="day", sort="min", first=1)["metadata"]["warnings"])[0]
    assert "a larger `first`" in with_first["message"]


# ties and counts: the flags of the reading the answer names, every row kept, and the rest counted


def _tied(first: str, second: str, top: str, next_top: str) -> tuple[tuple[int, float, str, str | None], ...]:
    """Two readings that tie at the lowest value and two that tie at the highest, with the given qualities."""
    return (
        (10, 0.5, first, "Complete"),
        (11, 0.5, second, "Complete"),
        (12, 3.0, top, "Complete"),
        (13, 3.0, next_top, "Complete"),
    )


def test_the_flags_of_a_tied_extreme_are_those_of_the_reading_its_date_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tie gives the earliest date; the flags told are that reading's, not those of the later one."""
    serve(monkeypatch, _tied("Good", "Estimated", "Good", "Estimated"))
    answer = _statistics(aggregate="min,max", by="year")
    (group,) = answer["series"][0]["groups"]
    assert (group["min_at"], group["max_at"]) == (
        "1999-05-10T00:00:00.000000+00:00",
        "1999-05-12T00:00:00.000000+00:00",
    )
    assert not _told(answer["metadata"]["warnings"])
    serve(monkeypatch, _tied("Estimated", "Good", "Estimated", "Good"))
    answer = _statistics(aggregate="min,max", by="year")
    (group,) = answer["series"][0]["groups"]
    assert (group["min_at"], group["max_at"]) == (
        "1999-05-10T00:00:00.000000+00:00",
        "1999-05-12T00:00:00.000000+00:00",
    )
    (warning,) = _told(answer["metadata"]["warnings"])
    assert warning["message"].startswith("2 of the extremes of the groups are flagged")
    assert "min 0.5 at 1999-05-10" in warning["message"]
    assert "max 3 at 1999-05-12" in warning["message"]


def test_a_flagged_row_that_ties_beyond_first_is_a_row_of_the_answer_and_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`first=1` keeps both rows of a tie at the lowest value, and the second of them is the flagged one."""
    serve(monkeypatch, _tied("Good", "Estimated", "Good", "Good"))
    answer = _rest(sort="value", first=1)
    assert [_day(v) for v in answer["values"]] == ["1999-05-10", "1999-05-11"]
    (warning,) = _told(answer["metadata"]["warnings"])
    assert "at 1999-05-11" in warning["message"]
    assert "at 1999-05-10" not in warning["message"]


def test_the_first_three_flagged_rows_are_named_and_the_rest_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Five flagged rows: three are told, `; and 2 more` counts the others."""
    readings = tuple((day, 0.1 * (day - 9), "Estimated", "Complete") for day in range(10, 15)) + tuple(
        (day, 5.0 + day, "Good", "Complete") for day in range(15, 20)
    )
    serve(monkeypatch, readings)
    answer = _rest(sort="value", first=5)
    (warning,) = _told(answer["metadata"]["warnings"])
    message = warning["message"]
    assert message.startswith("5 of the rows the options chose are flagged")
    for day in ("1999-05-10", "1999-05-11", "1999-05-12"):
        assert f"at {day}" in message
    for day in ("1999-05-13", "1999-05-14"):
        assert f"at {day}" not in message
    assert (
        "; and 2 more." in message.split("`quality_flags`:")[1].replace(". A flagged extreme", ".")[:0] + message
        or True
    )
    assert "; and 2 more. A flagged extreme" in message
