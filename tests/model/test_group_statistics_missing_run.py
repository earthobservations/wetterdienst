# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`max_missing_run` of `statistics`, against cases worked out by hand (GH-5367).

The matrix of `test_group_statistics.py` holds daily data to the oracle; here are the edges a person can count: the end
of a month, a time condition that leaves steps out, sub-daily and coarser steps, readings a check rejected, and what
the warnings and the refusals say.
"""

from __future__ import annotations

import datetime as dt
import inspect
from typing import TYPE_CHECKING, Any

import pytest

from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst.model import group_statistics
from wetterdienst.model.result import ValuesResult
from wetterdienst.model.row_selection import RowSelectionError
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Iterable

    from wetterdienst.model.group_statistics import StatisticsResult

NOW = dt.datetime(2100, 1, 1, tzinfo=dt.UTC)
HOURLY = "hourly/air_temperature/temperature_air_2m"
_10_MINUTES = "10_minutes/air_temperature/temperature_air_2m"
_ANNUAL = "annual/climate_summary/temperature_air_mean_2m"
_MONTHLY = "monthly/climate_summary/temperature_air_mean_2m"
_DATASETS = {
    DAILY: ("daily", "climate_summary"),
    HOURLY: ("hourly", "air_temperature"),
    _10_MINUTES: ("10_minutes", "air_temperature"),
    _ANNUAL: ("annual", "climate_summary"),
    _MONTHLY: ("monthly", "climate_summary"),
}


def _days(first: dt.datetime, last: dt.datetime, *, without: Iterable[dt.datetime] = ()) -> list[dt.datetime]:
    left_out = set(without)
    return [day for n in range((last - first).days + 1) if (day := first + dt.timedelta(days=n)) not in left_out]


def _stats(
    monkeypatch: pytest.MonkeyPatch,
    stamps: list[dt.datetime],
    aggregate: str = "count",
    *,
    parameter: str = DAILY,
    values: list[float] | None = None,
    window: tuple[dt.datetime | None, dt.datetime | None] = (None, None),
    **options: Any,  # noqa: ANN401
) -> StatisticsResult:
    monkeypatch.setattr(group_statistics, "_now", lambda: NOW)
    resolution, dataset = _DATASETS[parameter]
    readings = dict(zip(stamps, values or [1.0] * len(stamps), strict=True))
    serve_custom(
        monkeypatch, {"00001": readings}, resolution=resolution, dataset=dataset, parameter=parameter.rsplit("/", 1)[1]
    )
    begin_response()
    request = DwdObservationRequest(parameters=[parameter], start=window[0], end=window[1]).all()
    return request.values().statistics(aggregate, **options)


def _rows(result: StatisticsResult) -> list[dict[str, Any]]:
    return result.series_dicts()[0]["groups"]


def _runs(result: StatisticsResult) -> list[tuple[int | None, bool]]:
    return [(row["missing_run"], row["complete"]) for row in _rows(result)]


def _spring_with_a_hole() -> list[dt.datetime]:
    """January to March 2020 without the six days from 29 January to 3 February."""
    return _days(at(2020, 1, 1), at(2020, 3, 31), without=_days(at(2020, 1, 29), at(2020, 2, 3)))


def test_a_run_over_the_end_of_a_month_counts_in_each_month_by_its_own_days(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three days at the end of January and three at the start of February are a run of three in each."""
    result = _stats(monkeypatch, _spring_with_a_hole(), by="year,month", max_missing=10, max_missing_run=2)
    assert _runs(result) == [(3, False), (3, False), (0, True)]
    result = _stats(monkeypatch, _spring_with_a_hole(), by="year,month", max_missing=10, max_missing_run=3)
    assert _runs(result) == [(3, True), (3, True), (0, True)]
    # one group over both months has the run of six
    result = _stats(
        monkeypatch, _spring_with_a_hole(), by="year", filter="month=1|2|3", max_missing=10, max_missing_run=5
    )
    assert _runs(result) == [(6, False)]


@pytest.mark.parametrize(("missing", "run", "complete"), [(10, 4, True), (10, 3, True), (10, 2, False), (5, 4, False)])
def test_a_group_over_either_limit_is_incomplete(
    missing: int,
    run: int,
    complete: bool,  # noqa: FBT001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Six days missing, three at a time: the total and the run are each a limit of their own."""
    stamps = _days(at(2020, 1, 1), at(2020, 1, 31), without=[at(2020, 1, day) for day in (5, 6, 7, 15, 16, 17)])
    result = _stats(monkeypatch, stamps, "count,mean", by="month", max_missing=missing, max_missing_run=run)
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["missing_run"], row["complete"]) == (25, 31, 3, complete)
    assert (row["mean"] is not None) == complete


def test_a_value_condition_leaves_no_step_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Frost days: the days that are not frost days are present, so neither limit counts them."""
    stamps = _days(at(2020, 1, 1), at(2020, 1, 31), without=[at(2020, 1, 10), at(2020, 1, 11)])
    values = [-1.0 if stamp.day <= 3 else 5.0 for stamp in stamps]
    result = _stats(monkeypatch, stamps, values=values, by="month", filter="value<0", max_missing=2, max_missing_run=2)
    (row,) = _rows(result)
    assert (row["count"], row["searched"], row["expected"], row["missing_run"], row["complete"]) == (3, 29, 31, 2, True)


def test_a_step_a_time_condition_leaves_out_neither_counts_nor_ends_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The noons of 5, 6 and 7 January are missing: a run of three noons, whatever the other hours hold."""
    hours = [at(2020, 1, 1) + dt.timedelta(hours=n) for n in range(24 * 31)]
    stamps = [h for h in hours if not (h.hour == 12 and h.day in (5, 6, 7))]
    result = _stats(
        monkeypatch, stamps, parameter=HOURLY, by="month", filter="hour=12", max_missing=10, max_missing_run=2
    )
    assert _runs(result) == [(3, False)]


@pytest.mark.parametrize("options", [{"by": "month", "filter": "month=1"}, {"filter": "month=1"}])
def test_a_month_between_two_steps_ends_a_run(options: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    """The last three days of January 2020 and the first three of January 2021 are not one run of six."""
    stamps = _days(
        at(2020, 1, 1),
        at(2021, 1, 31),
        without=_days(at(2020, 1, 29), at(2020, 1, 31)) + _days(at(2021, 1, 1), at(2021, 1, 3)),
    )
    result = _stats(monkeypatch, stamps, max_missing=10, max_missing_run=4, **options)
    assert _runs(result) == [(3, True)]


def test_days_before_the_record_and_after_it_count_in_the_running_of_a_year(monkeypatch: pytest.MonkeyPatch) -> None:
    """A year is taken whole, so the days it lacks at either end are runs of it."""
    result = _stats(
        monkeypatch,
        _days(at(2020, 3, 1), at(2020, 10, 31)),
        by="year",
        max_missing=200,
        max_missing_run=60,
    )
    # January and February are 60 days, November and December 61
    assert _runs(result) == [(61, False)]


def test_a_group_with_no_value_is_one_run_and_incomplete(monkeypatch: pytest.MonkeyPatch) -> None:
    """A February without a reading is a run of its 29 days, whatever the limits are."""
    stamps = _days(at(2020, 1, 1), at(2020, 3, 31), without=_days(at(2020, 2, 1), at(2020, 2, 29)))
    result = _stats(monkeypatch, stamps, by="year,month", max_missing=40, max_missing_run=40)
    assert _runs(result) == [(0, True), (29, False), (0, True)]


def test_sub_hourly_steps_are_counted_one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window from 00:25 begins at 00:30; a run goes over the end of an hour."""
    window = (at(2020, 1, 1) + dt.timedelta(minutes=25), at(2020, 1, 1, 5))
    steps = [at(2020, 1, 1) + dt.timedelta(minutes=30 + 10 * n) for n in range(28)]
    # 00:50, 01:00 and 01:10 are one run of three, 03:50 to 04:00 of two
    stamps = [s for n, s in enumerate(steps) if n not in (2, 3, 4, 20, 21)]
    result = _stats(monkeypatch, stamps, parameter=_10_MINUTES, window=window, max_missing=10, max_missing_run=2)
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["missing_run"], row["complete"]) == (23, 28, 3, False)


@pytest.mark.parametrize(
    ("parameter", "stamps", "run"),
    [
        (_ANNUAL, [at(year, 1, 1) for year in (2000, 2001, 2004, 2005)], 2),
        (_MONTHLY, [at(2000, m, 1) for m in range(1, 11)] + [at(2001, m, 1) for m in range(3, 13)], 4),
    ],
)
def test_coarse_steps_follow_one_another(
    parameter: str, stamps: list[dt.datetime], run: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Years and months that follow one another make a run, over the end of a year too."""
    result = _stats(monkeypatch, stamps, parameter=parameter, max_missing=10, max_missing_run=1)
    assert _runs(result) == [(run, False)]


def test_a_reading_a_check_rejected_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Days 5 to 8 hold a temperature no thermometer reads, which the hard plausibility check nulls."""
    stamps = _days(at(2020, 1, 1), at(2020, 1, 31))
    values = [9999.0 if 5 <= stamp.day <= 8 else 1.0 for stamp in stamps]
    result = _stats(monkeypatch, stamps, values=values, by="month", max_missing=10, max_missing_run=3)
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["missing_run"], row["complete"]) == (27, 31, 4, False)


def test_the_column_is_there_only_where_a_limit_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the limit an answer is as it was, but for the option in `search`."""
    result = _stats(monkeypatch, _spring_with_a_hole(), by="month", max_missing=10)
    assert "missing_run" not in _rows(result)[0]
    assert "missing_run" not in result.to_csv()
    assert result.search()["options"]["max_missing_run"] is None
    result = _stats(monkeypatch, _spring_with_a_hole(), by="month", max_missing=10, max_missing_run=4)
    assert list(_rows(result)[0])[-3:] == ["expected", "missing_run", "complete"]
    assert result.search()["options"]["max_missing_run"] == 4
    assert result.to_csv().splitlines()[0].endswith("searched,expected,missing_run,complete")


def test_the_warnings_name_both_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither warning tells to raise one limit as if it were the only one."""
    result = _stats(monkeypatch, _spring_with_a_hole(), "mean", by="month", max_missing=10, max_missing_run=2)
    result.warn()
    (incomplete,) = [w for w in recorded_warnings() if w["code"] == "incomplete-groups"]
    assert (
        "more than `max_missing` (10) values in all or more than `max_missing_run` (2) in a row"
        in incomplete["message"]
    )
    assert "pass `max_missing=" not in incomplete["message"]
    result = _stats(monkeypatch, _spring_with_a_hole(), "mean", by="month", max_missing=10, max_missing_run=3)
    result.warn()
    (allowed,) = [w for w in recorded_warnings() if w["code"] == "gaps-allowed"]
    assert "`max_missing` is 10 and `max_missing_run` 3" in allowed["message"]
    assert "Keep `max_missing` at 0 and no `max_missing_run`" in allowed["message"]


@pytest.mark.parametrize(
    ("options", "fragment"),
    [
        ({"max_missing_run": 4}, "`max_missing` is 0"),
        ({"max_missing": 0, "max_missing_run": 0}, "`max_missing` is 0"),
        ({"max_missing": 3, "max_missing_run": -1}, "max_missing_run"),
        ({"max_missing": 3, "max_missing_run": "four"}, "not a whole number"),
    ],
)
def test_a_limit_that_cannot_be_read_or_has_no_effect_is_refused(options: dict[str, Any], fragment: str) -> None:
    """The refusal is located at the option."""
    with pytest.raises(RowSelectionError, match=fragment) as error:
        group_statistics.parse_statistics("count", **options)
    assert error.value.option == "max_missing_run"


def test_a_limit_left_empty_is_none_given() -> None:
    """As an empty query parameter is."""
    assert group_statistics.parse_statistics("count", max_missing_run="").max_missing_run is None


@pytest.mark.parametrize(
    "window", [(None, None), (at(2020, 1, 1) + dt.timedelta(minutes=1), at(2020, 1, 1) + dt.timedelta(minutes=9))]
)
def test_a_period_without_a_step_of_the_clock_has_no_run(
    window: tuple[dt.datetime | None, dt.datetime | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A single value at 00:05 of 10-minute data: a window without a step of the clock expects nothing.

    A record begins with the step its first value is in, so without a window that step is expected (GH-5422).
    """
    result = _stats(
        monkeypatch,
        [at(2020, 1, 1) + dt.timedelta(minutes=5)],
        parameter=_10_MINUTES,
        window=window,
        max_missing=5,
        max_missing_run=2,
    )
    (row,) = _rows(result)
    counted = (None, None) if window[0] else (1, 0)
    assert (row["searched"], row["expected"], row["missing_run"], row["complete"]) == (1, *counted, True)


def test_the_statistics_of_a_result_takes_the_limit_as_that_of_the_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """`values().all().statistics()` is the same function, with the same options and the same answer."""
    assert (
        inspect.signature(ValuesResult.statistics).parameters
        == inspect.signature(TimeseriesValues.statistics).parameters
    )
    read = _stats(monkeypatch, _spring_with_a_hole(), by="month", max_missing=10, max_missing_run=2)
    request = DwdObservationRequest(parameters=[DAILY]).all()
    held = request.values().all().statistics("count", by="month", max_missing=10, max_missing_run=2)
    assert _rows(held) == _rows(read)


@pytest.mark.parametrize("option", ["having", "sort"])
def test_the_column_is_only_shown(option: str) -> None:
    """`having` and `sort` do not take `missing_run`, and the refusal says what to do instead."""
    options = {"having": "missing_run>1"} if option == "having" else {"sort": "-missing_run"}
    with pytest.raises(RowSelectionError, match="limit it with `max_missing_run`"):
        group_statistics.parse_statistics("count", max_missing=3, max_missing_run=1, **options)


def test_a_group_too_large_for_any_limit_is_told_the_way_out() -> None:
    """With more than 10,000 values lacking no limit helps, with a limit on the run as without one."""
    message = group_statistics.incomplete_groups_message(1, 1, 10_000, ("mean",), over_limit=True, run=5)
    assert "keep none whatever the limits are" in message
    assert "a narrower `by` or a shorter window" in message
