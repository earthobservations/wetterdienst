# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`aggregate=longest_run` of `statistics`, against cases worked out by hand (GH-4778).

The matrix of `test_group_statistics.py` holds daily data to the oracle; here are the edges a person can count: ties,
the turn of a year, a missing step, a time condition, sub-daily steps, a run of none, and what cannot be known.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import pytest

from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst.model import group_statistics
from wetterdienst.model.row_selection import RowSelectionError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Mapping

    from wetterdienst.model.group_statistics import StatisticsResult

NOW = dt.datetime(2100, 1, 1, tzinfo=dt.UTC)
_HOURLY = "hourly/air_temperature/temperature_air_2m"
_10_MINUTES = "10_minutes/air_temperature/temperature_air_2m"
_DATASETS = {
    DAILY: ("daily", "climate_summary"),
    _HOURLY: ("hourly", "air_temperature"),
    _10_MINUTES: ("10_minutes", "air_temperature"),
}


def _days(first: dt.datetime, values: str) -> dict[dt.datetime, float]:
    """Give daily readings from a text: `-` a day of -1, `+` a day of 1, `.` a day without a reading."""
    return {first + dt.timedelta(days=n): -1.0 if mark == "-" else 1.0 for n, mark in enumerate(values) if mark != "."}


def _stats(
    monkeypatch: pytest.MonkeyPatch,
    readings: Mapping[dt.datetime, float],
    aggregate: str = "longest_run",
    *,
    parameter: str = DAILY,
    window: tuple[dt.datetime | None, dt.datetime | None] = (None, None),
    **options: Any,  # noqa: ANN401
) -> StatisticsResult:
    monkeypatch.setattr(group_statistics, "_now", lambda: NOW)
    resolution, dataset = _DATASETS[parameter]
    serve_custom(
        monkeypatch,
        {"00001": readings},
        resolution=resolution,
        dataset=dataset,
        parameter=parameter.rsplit("/", 1)[1],
    )
    begin_response()
    request = DwdObservationRequest(parameters=[parameter], start=window[0], end=window[1]).all()
    return request.values().statistics(aggregate, **{"filter": "value<0", **options})


def _rows(result: StatisticsResult) -> list[dict[str, Any]]:
    return result.series_dicts()[0]["groups"]


def _runs(result: StatisticsResult) -> list[tuple[int | None, str | None]]:
    return [(row["longest_run"], (row["longest_run_at"] or "")[:16] or None) for row in _rows(result)]


@pytest.mark.parametrize(
    ("values", "run", "first_day"),
    [
        ("--+---+-", 3, 4),
        # of two runs of one length the first is told
        ("+--+--+", 2, 2),
        ("-------", 7, 1),
        # a day with no reading ends a run as a day that does not match does
        ("--.---", 3, 4),
        ("--.--", 2, 1),
    ],
)
def test_the_longest_run_and_its_first_day(
    values: str, run: int, first_day: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run is counted in days, and dated by its first."""
    result = _stats(monkeypatch, _days(at(2020, 1, 1), values))
    assert _runs(result) == [(run, f"2020-01-{first_day:02d}T00:00")]


def test_a_run_is_cut_at_the_edge_of_its_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """Twelve days of December and ten of January are two runs; a year that begins in July keeps them as one."""
    readings = {at(2020, 12, 20) + dt.timedelta(days=n): -1.0 for n in range(22)}
    result = _stats(monkeypatch, readings, by="year")
    assert _runs(result) == [(12, "2020-12-20T00:00"), (10, "2021-01-01T00:00")]
    result = _stats(monkeypatch, readings, by="year", year_start=7)
    assert _runs(result) == [(22, "2020-12-20T00:00")]
    result = _stats(monkeypatch, readings)
    assert _runs(result) == [(22, "2020-12-20T00:00")]


def test_a_group_without_a_match_has_a_run_of_none_and_one_without_a_value_has_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """0 where the days were looked at and none matched; null where there was nothing to look at."""
    readings = _days(at(2020, 1, 1), "+" * 31 + "." * 29 + "-" * 31)
    result = _stats(monkeypatch, readings, "count,longest_run", by="year,month")
    assert [(r["count"], r["longest_run"], r["longest_run_at"] is None) for r in _rows(result)] == [
        (0, 0, True),
        (None, None, True),
        (31, 31, False),
    ]


def test_a_step_a_time_condition_leaves_out_neither_counts_nor_ends_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The noons of five days are below 0 and the other hours above: a run of five noons."""
    readings = {
        at(2020, 1, 1) + dt.timedelta(hours=n): -1.0 if n % 24 == 12 and n < 24 * 5 else 1.0 for n in range(24 * 7)
    }
    result = _stats(monkeypatch, readings, parameter=_HOURLY, filter="hour=12,value<0")
    assert _runs(result) == [(5, "2020-01-01T12:00")]


@pytest.mark.parametrize("options", [{"by": "month", "filter": "month=1,value<0"}, {"filter": "month=1,value<0"}])
def test_a_month_between_two_steps_ends_a_run(options: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    """The end of one January and the start of the next are not one spell."""
    readings = _days(at(2020, 1, 1), "+" * 29 + "--" + "+" * 335 + "---" + "+" * 28)
    result = _stats(monkeypatch, readings, **options)
    assert _runs(result) == [(3, "2021-01-01T00:00")]


def test_sub_hourly_steps_are_counted_one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run goes over the end of an hour, and a missing step ends it."""
    steps = [at(2020, 1, 1) + dt.timedelta(minutes=10 * n) for n in range(18)]
    readings = {s: -1.0 for n, s in enumerate(steps) if 3 <= n < 16 and n != 12}
    readings |= {s: 1.0 for n, s in enumerate(steps) if not 3 <= n < 16}
    result = _stats(monkeypatch, readings, parameter=_10_MINUTES)
    assert _runs(result) == [(9, "2020-01-01T00:30")]


def test_a_group_complete_by_max_missing_says_the_run_may_be_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing day in the middle of a frost cuts it in two, and the warning says so."""
    result = _stats(monkeypatch, _days(at(2020, 1, 1), "---.----" + "+" * 23), by="month", max_missing=1)
    (row,) = _rows(result)
    assert (row["longest_run"], row["complete"]) == (4, True)
    result.warn()
    (allowed,) = [w for w in recorded_warnings() if w["code"] == "gaps-allowed"]
    assert "a `longest_run` can be longer than told" in allowed["message"]


def test_over_groups_having_and_sort_take_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run is an aggregate like the others: chosen, sorted and summarised over the groups."""
    readings = _days(at(2020, 1, 1), "---" + "+" * 28 + "-" * 5 + "+" * 24 + "-" + "+" * 30)
    result = _stats(monkeypatch, readings, by="month", having="longest_run>=3", sort="-longest_run")
    assert [r["longest_run"] for r in _rows(result)] == [5, 3]
    assert result.series_dicts()[0]["over_groups"]["longest_run"] == {
        "groups": 3,
        "usable": 3,
        "min": 1.0,
        "max": 5.0,
        "mean": 3.0,
    }
    assert result.to_csv().splitlines()[0].endswith("month,longest_run,longest_run_at,searched,expected,complete")


@pytest.mark.parametrize(
    "condition",
    [None, "month=1", "hour=12,year=2020"],
)
def test_a_run_needs_a_condition_on_the_value(condition: str | None) -> None:
    """Without one a run would be of the values there are, which is not asked for by leaving `filter` out."""
    with pytest.raises(RowSelectionError, match="`filter` has none on `value`") as error:
        group_statistics.parse_statistics("longest_run", filter=condition)
    assert error.value.option == "filter"


def test_where_it_is_not_known_which_values_follow_one_another_the_run_is_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two readings a day in daily data: how many there should be is not known, and neither is a run."""
    readings = {at(2020, 1, day, hour): -1.0 for day in (1, 2) for hour in (0, 12)}
    result = _stats(monkeypatch, readings, "count,longest_run")
    (row,) = _rows(result)
    assert (row["count"], row["expected"], row["longest_run"], row["longest_run_at"]) == (4, None, None, None)
    result.warn()
    (unknown,) = [w for w in recorded_warnings() if w["code"] == "completeness-unknown"]
    assert "`longest_run` is null" in unknown["message"]
