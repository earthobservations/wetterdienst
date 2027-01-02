# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`window` of `statistics`, against cases worked out by hand (GH-4778).

The matrix of `test_group_statistics.py` holds a moving mean of daily values to the oracle; here are totals, hours, the
edges of a group, the flags of a window and what is refused.
"""

from __future__ import annotations

import datetime as dt
import zoneinfo
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.model.statistics_stub import at, serve_custom
from wetterdienst.model import group_statistics
from wetterdienst.model.row_selection import RowSelectionError, RowSelectionRefusedError
from wetterdienst.model.series_report import searched_of
from wetterdienst.model.unit import Unit
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Mapping

    from wetterdienst.model.group_statistics import StatisticsResult

NOW = dt.datetime(2100, 1, 1, tzinfo=dt.UTC)
_RAIN = "daily/climate_summary/precipitation_amount"
_HOURLY_RAIN = "hourly/precipitation/precipitation_amount"


def _stats(
    monkeypatch: pytest.MonkeyPatch,
    readings: Mapping[dt.datetime, float | None],
    aggregate: str = "max",
    *,
    parameter: str = _RAIN,
    start: dt.datetime | None = None,
    end: dt.datetime | None = None,
    flags: Mapping[dt.datetime, str] | None = None,
    **options: Any,  # noqa: ANN401
) -> StatisticsResult:
    monkeypatch.setattr(group_statistics, "_now", lambda: NOW)
    resolution, dataset, name = parameter.split("/")
    serve_custom(monkeypatch, {"00001": readings}, resolution=resolution, dataset=dataset, parameter=name, flags=flags)
    begin_response()
    request = DwdObservationRequest(parameters=[parameter], start=start, end=end).all()
    return request.values().statistics(aggregate, **{"window": "sum:3d", **options})


def _rows(result: StatisticsResult) -> list[dict[str, Any]]:
    return result.series_dicts()[0]["groups"]


def _days(first: dt.datetime, *values: float | None) -> dict[dt.datetime, float | None]:
    return {first + dt.timedelta(days=n): value for n, value in enumerate(values) if value is not None}


def test_the_wettest_three_days_of_a_month_may_begin_in_the_month_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window belongs to the month of its last day."""
    readings = _days(at(2020, 1, 29), 0.1, 10.0, 20.0, 30.0, 0.0, 0.0)
    result = _stats(monkeypatch, readings, "max,count", by="year,month")
    january, february = _rows(result)
    assert (january["max"], january["max_at"][:10], january["count"]) == (30.1, "2020-01-31", 1)
    assert (february["max"], february["max_at"][:10], february["count"]) == (60.0, "2020-02-01", 3)


def test_a_day_without_a_reading_leaves_the_windows_that_hold_it_without_a_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One missing day is three windows of 3 days that are not there, and `searched` says so."""
    readings = _days(at(2020, 1, 1), 1.0, 1.0, 1.0, 1.0, None, 1.0, 1.0, 1.0, 1.0, 1.0)
    (group,) = _rows(_stats(monkeypatch, readings, "count,max"))
    # 10 days: the first two have no window behind them, and three windows hold the missing day
    assert (group["searched"], group["expected"], group["count"]) == (5, 10, 5)
    assert group["complete"] is False
    warned = next(w["message"] for w in recorded_warnings() if w["code"] == "incomplete-groups")
    assert "windows" in warned


def test_a_condition_on_the_value_is_one_on_the_total(monkeypatch: pytest.MonkeyPatch) -> None:
    """`value>=30` counts the windows whose total is at least 30, not the days."""
    readings = _days(at(2020, 1, 1), 10.0, 10.0, 10.0, 0.0, 0.0, 29.0, 0.0)
    (group,) = _rows(_stats(monkeypatch, readings, "count", filter="value>=30"))
    assert group["count"] == 1


def test_the_hours_of_a_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """A total of 6 hours of hourly values, dated by its last hour."""
    readings = {at(2020, 1, 1, hour): float(hour) for hour in range(12)}
    (group,) = _rows(_stats(monkeypatch, readings, "max,earliest", parameter=_HOURLY_RAIN, window="sum:6h"))
    assert (group["max"], group["max_at"][:13]) == (51.0, "2020-01-01T11")
    assert (group["earliest"], group["earliest_at"][:13]) == (15.0, "2020-01-01T05")


def test_a_day_stamped_at_local_midnight_is_one_day_across_a_change_of_the_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stamps of days differ by 23 or 25 hours where the clock changes: a window is of days, not of hours."""
    stamps = [at(2020, 3, 27, 23), at(2020, 3, 28, 23), at(2020, 3, 29, 22), at(2020, 3, 30, 22)]
    (group,) = _rows(_stats(monkeypatch, dict.fromkeys(stamps, 1.0), "count,max"))
    assert (group["count"], group["max"]) == (2, 3.0)


@pytest.mark.parametrize("window", ["sum:3", "max:3d", "sum:0d", "sum:400d", "sum:3w", "3d"])
def test_a_window_that_cannot_be_read_is_refused(window: str) -> None:
    """A function, a colon, a number and `d` or `h`."""
    with pytest.raises(RowSelectionError, match="window"):
        group_statistics.parse_statistics("max", window=window)


@pytest.mark.parametrize("aggregate", ["sum", "longest_run"])
def test_an_aggregate_that_overlapping_windows_have_none_of_is_refused(aggregate: str) -> None:
    """A sum of totals that overlap counts the same rain several times."""
    with pytest.raises(RowSelectionError, match="window"):
        group_statistics.parse_statistics(aggregate, filter="value>0", window="sum:3d")


@pytest.mark.parametrize(
    ("parameter", "window", "told"),
    [
        ("daily/climate_summary/temperature_air_mean_2m", "sum:3d", "no amount"),
        (_RAIN, "sum:1d", "whole steps"),
        (_RAIN, "sum:36h", "whole steps"),
        ("monthly/climate_summary/precipitation_amount", "sum:90d", "no window"),
        ("hourly/wind/wind_direction_mean", "mean:6h", "leave `window` out"),
    ],
)
def test_a_window_a_series_cannot_have_is_refused(
    parameter: str, window: str, told: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before any value is read."""
    with pytest.raises(RowSelectionRefusedError, match=told):
        _stats(monkeypatch, {at(2020, 1, 1): 1.0}, parameter=parameter, window=window)


def test_the_answer_says_which_window_it_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """The options as read."""
    result = _stats(monkeypatch, _days(at(2020, 1, 1), 1.0, 1.0, 1.0), window=" SUM:3d ")
    assert result.search()["options"]["window"] == "sum:3d"


def test_a_series_coarser_than_its_resolution_has_no_window_and_is_said_to(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three-hourly values of an hourly series: no window of 6 hours is complete, and the empty answer says why."""
    readings = {at(2020, 1, 1, hour): 1.0 for hour in range(0, 24, 3)}
    result = _stats(monkeypatch, readings, parameter=_HOURLY_RAIN, window="sum:6h")
    assert _rows(result) == []
    warned = next(w["message"] for w in recorded_warnings() if w["code"] == "completeness-unknown")
    assert "A window needs a value at every step" in warned


def test_a_step_with_two_readings_leaves_the_windows_that_reach_it_without_a_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Which of the two a total would hold is not known: no total is told rather than one that drops the other."""
    readings = {at(2020, 1, 1, hour): 1.0 for hour in range(12)}
    readings[dt.datetime(2020, 1, 1, 5, 20, tzinfo=dt.UTC)] = 50.0
    (group,) = _rows(_stats(monkeypatch, readings, "count,max", parameter=_HOURLY_RAIN, window="sum:3h"))
    # the windows that end at 02 to 04 and at 08 to 11
    assert (group["count"], group["max"]) == (7, 3.0)


@pytest.mark.parametrize(("window_of", "told"), [("max", True), ("min", False)])
def test_a_flagged_reading_inside_the_window_of_an_extreme_is_named(
    window_of: str, *, told: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reading of 45 is in the wettest window and not in the driest: it is named with its own date."""
    readings = _days(at(2020, 6, 1), 1.0, 1.0, 1.0, 1.0, 45.0, 2.0, 2.0, 1.0, 1.0, 1.0)
    _stats(monkeypatch, readings, window_of, flags={at(2020, 6, 5): "1,suspect:spike"})
    warned = [w["message"] for w in recorded_warnings() if w["code"] == "extreme-flagged"]
    assert bool(warned) is told
    if told:
        assert "max 49 at 2020-06-07, a window with the reading 45 at 2020-06-05" in warned[0]
        assert "`value_limits`" in warned[0]


def test_a_doubled_step_does_not_leave_a_group_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    """With more readings than steps `expected` is unknown without a window; with one, the windows are missed."""
    readings = {at(2020, 1, 1, hour): 1.0 for hour in range(24)}
    readings[dt.datetime(2020, 1, 1, 5, 20, tzinfo=dt.UTC)] = 50.0
    (group,) = _rows(
        _stats(
            monkeypatch,
            readings,
            "count,mean",
            parameter=_HOURLY_RAIN,
            window="sum:3h",
            start=at(2020, 1, 1),
            end=at(2020, 1, 1, 23),
        )
    )
    assert (group["searched"], group["expected"], group["complete"], group["mean"]) == (19, 24, False, None)


def test_a_coarser_series_with_a_doubled_step_stays_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """One doubled reading does not make a three-hourly series an hourly one that lacks two hours of three."""
    readings = {at(2020, 1, day, hour): 1.0 for day in range(1, 6) for hour in range(0, 24, 3)}
    readings[dt.datetime(2020, 1, 3, 6, 20, tzinfo=dt.UTC)] = 1.0
    result = _stats(monkeypatch, readings, parameter=_HOURLY_RAIN, window="sum:6h")
    assert _rows(result) == []
    assert "completeness-unknown" in {w["code"] for w in recorded_warnings()}


def test_days_stamped_at_local_midnight_that_lack_their_first_windows_are_not_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The change of the clock makes `expected` of the series unknown, not that of the groups of windows."""
    stamps = [at(2020, 3, 27, 23), at(2020, 3, 28, 23), at(2020, 3, 29, 22), at(2020, 3, 30, 22), at(2020, 3, 31, 22)]
    (group,) = _rows(_stats(monkeypatch, dict.fromkeys(stamps, 1.0), "count,mean"))
    assert (group["count"], group["complete"], group["mean"]) == (3, False, None)


def test_a_window_of_nothing_is_not_minus_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """The float a rolling total leaves behind rounds to -0.0, which an extreme would show."""
    readings = _days(at(2020, 1, 1), 0.3, 0.1, 0.2, 0.0, 0.0, 0.0, 0.0)
    (group,) = _rows(_stats(monkeypatch, readings, "min"))
    assert str(group["min"]) == "0.0"


_MINUTES = "1_minute/precipitation/precipitation_amount"


@pytest.mark.parametrize("day", [dt.datetime(2023, 6, 30, tzinfo=dt.UTC), dt.datetime(2023, 12, 31, tzinfo=dt.UTC)])
def test_a_day_cut_inside_an_hour_is_incomplete_at_the_end_of_a_year_too(
    monkeypatch: pytest.MonkeyPatch, day: dt.datetime
) -> None:
    """Hold the last hour of a year like every other: its cell is stamped at its first step (GH-5412)."""
    readings = {day.replace(hour=23, minute=minute): 1.0 for minute in range(50, 59)}
    result = _stats(
        monkeypatch,
        readings,
        "count,mean",
        parameter=_MINUTES,
        start=day.replace(hour=23, minute=50),
        end=day.replace(hour=23, minute=58),
        window=None,
        by="year,month,day",
    )
    (row,) = _rows(result)
    assert (row["count"], row["expected"], row["complete"], row["mean"]) == (9, 1440, 0, None)


@pytest.mark.parametrize("zone", ["Europe/Berlin", "Asia/Kathmandu"])
def test_a_local_day_cut_at_the_end_of_a_year_is_incomplete(monkeypatch: pytest.MonkeyPatch, zone: str) -> None:
    """Hold the last local hour of a year like every other (GH-5412)."""
    last = dt.datetime(2023, 12, 31, 23, 50, tzinfo=zoneinfo.ZoneInfo(zone)).astimezone(dt.UTC)
    readings = {last + dt.timedelta(minutes=minute): 1.0 for minute in range(9)}
    result = _stats(
        monkeypatch,
        readings,
        "count,mean",
        parameter=_MINUTES,
        start=last,
        end=last + dt.timedelta(minutes=8),
        window=None,
        by="year,month,day",
        timezone=zone,
    )
    (row,) = _rows(result)
    assert (row["day"], row["count"], row["expected"], row["complete"], row["mean"]) == (31, 9, 1440, 0, None)


@pytest.mark.parametrize(("minutes", "expected"), [(1, 1440 + 59), (10, 144 + 5)])
def test_a_clock_set_back_off_the_quarter_hour_counts_each_step_in_its_local_day(
    monkeypatch: pytest.MonkeyPatch, minutes: int, expected: int
) -> None:
    """St. John's went back at 00:01 on 7 November 2010: the hour that follows is 6 November's again (GH-4779)."""
    zone = zoneinfo.ZoneInfo("America/St_Johns")
    start = dt.datetime(2010, 11, 6, tzinfo=zone).astimezone(dt.UTC)
    end = dt.datetime(2010, 11, 8, tzinfo=zone).astimezone(dt.UTC)
    readings = {}
    stamp = start
    while stamp < end:
        readings[stamp] = 1.0
        stamp += dt.timedelta(minutes=minutes)
    resolution = f"{minutes}_minute" + ("s" if minutes > 1 else "")
    parameter = (
        f"{resolution}/precipitation/precipitation_amount"
        if minutes == 1
        else f"{resolution}/temperature_air/temperature_air_2m"
    )
    result = _stats(
        monkeypatch, readings, "count", parameter=parameter, window=None, by="day", timezone="America/St_Johns"
    )
    days = {row["day"]: (row["searched"], row["expected"]) for row in _rows(result)}
    assert days[6] == (expected, expected)
    assert days[7][0] == days[7][1]


def test_the_hour_of_the_first_reading_is_a_group_with_a_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """List the hour a record begins in as incomplete, where no window of it is whole (GH-5412)."""
    first = dt.datetime(2024, 2, 23, 11, 5, tzinfo=dt.UTC)
    readings = {first + dt.timedelta(minutes=5 * step): 1.0 for step in range(35)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="5_minutes/precipitation/precipitation_amount",
        start=dt.datetime(2024, 2, 23, tzinfo=dt.UTC),
        end=dt.datetime(2024, 2, 23, 23, 55, tzinfo=dt.UTC),
        window="mean:3h",
        by="hour",
    )
    assert [(row["hour"], row["searched"], row["expected"], row["complete"]) for row in _rows(result)] == [
        (11, 0, 12, 0),
        (12, 0, 12, 0),
        (13, 0, 12, 0),
    ]


def test_the_month_of_the_first_day_is_a_group_whatever_time_the_day_is_stamped_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """List January for days stamped at 06:00 as for days stamped at 00:00 (GH-5412)."""
    first = dt.datetime(2020, 1, 31, 6, tzinfo=dt.UTC)
    readings = {first + dt.timedelta(days=step): 1.0 for step in range(6)}
    result = _stats(monkeypatch, readings, "count", window="sum:3d", by="year,month")
    january = _rows(result)[0]
    assert (january["month"], january["searched"], january["expected"], january["complete"]) == (1, 0, 31, 0)


@pytest.mark.parametrize("minute", [50, 57])
def test_a_record_that_begins_between_two_steps_counts_the_step_it_is_in(
    monkeypatch: pytest.MonkeyPatch, minute: int
) -> None:
    """Count 23:50 to 23:59 for a first value at 23:57 as for one at 23:50, in the series too (GH-5422)."""
    day = dt.datetime(2024, 6, 30, tzinfo=dt.UTC)
    readings = {day.replace(hour=23, minute=minute): 1.0}
    readings |= {day + dt.timedelta(days=1, hours=1, minutes=10 * step): 1.0 for step in range(100)}
    parameter = "10_minutes/temperature_air/temperature_air_2m"
    result = _stats(monkeypatch, readings, "count", parameter=parameter, window=None, by="month,day")
    assert [(row["searched"], row["expected"]) for row in _rows(result)] == [(1, 1), (100, 106)]
    assert result.series_dicts()[0]["expected"] == 107


def test_a_first_group_that_lacks_a_step_after_a_value_between_two_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A value at 11:57 does not stand for the missing 12:10 (GH-5422)."""
    day = dt.datetime(2024, 6, 30, tzinfo=dt.UTC)
    readings = {day.replace(hour=11, minute=57): 1.0}
    readings |= {day.replace(hour=12) + dt.timedelta(minutes=10 * step): 1.0 for step in range(72) if step != 1}
    result = _stats(
        monkeypatch,
        readings,
        "mean",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        window=None,
        by="month,day",
    )
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["complete"], row["mean"]) == (72, 73, 0, None)


@pytest.mark.parametrize("minute", [50, 52, 57])
def test_a_window_that_starts_in_the_step_of_the_first_value_counts_that_step(
    monkeypatch: pytest.MonkeyPatch, minute: int
) -> None:
    """One minute of `timestamp` must not decide whether the missing 00:10 is seen (GH-5422)."""
    day = dt.datetime(2024, 6, 30, tzinfo=dt.UTC)
    first = day.replace(hour=23, minute=57)
    readings = {first: 1.0}
    readings |= {day + dt.timedelta(days=1, minutes=10 * step): 1.0 for step in (0, 2, 3, 4, 5)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=day.replace(hour=23, minute=minute),
        end=day + dt.timedelta(days=1, minutes=50),
        window=None,
    )
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["complete"]) == (6, 7, 0)
    (series,) = result.series_dicts()
    assert (series["expected"], series["gaps"]) == (7, 1)


@pytest.mark.parametrize("zone", [None, "Africa/Abidjan", "Europe/Berlin", "Asia/Kolkata", "Asia/Kathmandu"])
def test_a_zone_counts_the_step_of_the_first_value_where_the_window_starts_inside_it(
    monkeypatch: pytest.MonkeyPatch, zone: str | None
) -> None:
    """A value at 10:57 of a window from 10:52 counts the step from 10:50 in every zone (GH-4779, GH-5422)."""
    day = dt.datetime(2024, 1, 1, tzinfo=dt.UTC)
    readings = {day.replace(hour=10, minute=57): 1.0}
    readings |= {day.replace(hour=11) + dt.timedelta(minutes=10 * step): 1.0 for step in range(12) if step != 5}
    result = _stats(
        monkeypatch,
        readings,
        "count,mean",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=day.replace(hour=10, minute=52),
        end=day.replace(hour=12, minute=59),
        window=None,
        **({"timezone": zone} if zone else {}),
    )
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["complete"], row["mean"]) == (12, 13, 0, None)


def test_a_condition_on_the_hour_that_a_reading_and_its_step_both_pass_leaves_the_count_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """08:02 local and its step at 07:55 both pass `hour!=3`: the day's `expected` is known (GH-4779)."""
    first = dt.datetime(2024, 6, 1, 2, 17, tzinfo=dt.UTC)
    readings = {first: 1.0}
    readings |= {first.replace(minute=30) + dt.timedelta(minutes=10 * step): 1.0 for step in range(6)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        window=None,
        by="day",
        filter="hour!=3",
        timezone="Asia/Kathmandu",
    )
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["complete"]) == (7, 8, 0)


@pytest.mark.parametrize("by", ["year", "day"])
@pytest.mark.parametrize("bounded", [dt.timedelta(minutes=2), dt.timedelta(days=3), None])
def test_a_first_step_of_the_day_before_does_not_bring_in_an_earlier_group(
    monkeypatch: pytest.MonkeyPatch,
    by: str,
    bounded: dt.timedelta | None,
) -> None:
    """00:02 on 1 January in Kathmandu is in a step of 31 December: no group of that day or year (GH-4779)."""
    first = dt.datetime(2023, 12, 31, 18, 17, tzinfo=dt.UTC)
    readings = {first: 1.0}
    readings |= {first.replace(minute=20) + dt.timedelta(minutes=10 * step): 1.0 for step in range(30)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=first - bounded if bounded else None,
        end=first.replace(hour=23, minute=10) if bounded else None,
        window="mean:1h",
        by=by,
        timezone="Asia/Kathmandu",
    )
    assert [row[by] for row in _rows(result)] == [2024 if by == "year" else 1]


def test_a_gap_is_not_hidden_by_a_first_value_whose_step_is_of_the_day_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without `by=day` the step of 00:02 local counts wherever it lies: the missing 19:10 is seen (GH-4779)."""
    first = dt.datetime(2024, 6, 1, 18, 17, tzinfo=dt.UTC)
    readings = {first: 1.0}
    readings |= {first.replace(minute=20) + dt.timedelta(minutes=10 * step): 1.0 for step in range(12) if step != 5}
    result = _stats(
        monkeypatch,
        readings,
        "count,mean",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        window=None,
        timezone="Asia/Kathmandu",
    )
    (row,) = _rows(result)
    assert (row["searched"], row["expected"], row["complete"], row["mean"]) == (12, 13, 0, None)


def test_readings_within_one_step_of_the_day_before_still_have_their_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """00:02 local in Kathmandu, alone, with a window: 2 June is listed, empty, as without a timezone (GH-4779)."""
    first = dt.datetime(2024, 6, 1, 18, 17, tzinfo=dt.UTC)
    result = _stats(
        monkeypatch,
        {first: 1.0},
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=first - dt.timedelta(hours=1),
        end=first + dt.timedelta(hours=1),
        window="mean:1h",
        by="day",
        timezone="Asia/Kathmandu",
    )
    assert [(row["day"], row["searched"]) for row in _rows(result)] == [(2, 0)]


@pytest.mark.parametrize("window", ["mean:1h", None])
def test_a_series_counts_the_steps_of_its_window_as_its_group_does(
    monkeypatch: pytest.MonkeyPatch, window: str | None
) -> None:
    """From 00:05 to 03:06 the 10-minute steps are 00:10 to 03:00: 18, though 19 fit in the time passed (GH-5429)."""
    readings = {at(2024, 6, 1) + dt.timedelta(minutes=10 * step): 1.0 for step in range(20)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=at(2024, 6, 1).replace(minute=5),
        end=at(2024, 6, 1).replace(hour=3, minute=6),
        window=window,
    )
    (series,) = result.series_dicts()
    assert (series["expected"], series["groups"][0]["expected"]) == (18, 18)


def test_a_window_from_after_the_last_step_of_an_hour_does_not_take_that_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    """From 23:57 no step of hour 23 lies in the window, so the year has no group of it (GH-5433)."""
    readings = {at(2024, 5, 17) + dt.timedelta(minutes=10 * step): 1.0 for step in range(20)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="10_minutes/temperature_air/temperature_air_2m",
        start=at(2024, 5, 17) - dt.timedelta(minutes=3),
        end=at(2024, 5, 17).replace(hour=3, minute=20),
        window=None,
        by="year",
        filter="hour=23",
    )
    assert _rows(result) == []


@pytest.mark.parametrize("bounded", [True, False])
@pytest.mark.parametrize(
    ("parameter", "window", "timezone", "stamps", "days"),
    [
        ("10_minutes", "mean:1h", "Asia/Kathmandu", [(18, 13), (18, 17)], [1, 2]),
        ("10_minutes", "mean:1h", "Asia/Kathmandu", [(18, 17)], [2]),
        ("hourly", "mean:2h", "Asia/Kathmandu", [(18, 17)], [2]),
        ("hourly", "mean:2h", "Asia/Kolkata", [(18, 40)], [2]),
    ],
)
def test_the_day_of_a_reading_is_listed_where_the_window_has_no_value(
    monkeypatch: pytest.MonkeyPatch,
    parameter: str,
    window: str,
    timezone: str,
    stamps: list[tuple[int, int]],
    days: list[int],
    *,
    bounded: bool,
) -> None:
    """A reading stamped between two steps: its local day is listed, not merely the day of its step (GH-5436)."""
    readings = {at(2024, 6, 1).replace(hour=hour, minute=minute): 1.0 for hour, minute in stamps}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter=f"{parameter}/temperature_air/temperature_air_2m",
        start=min(readings) - dt.timedelta(hours=1) if bounded else None,
        end=max(readings) + dt.timedelta(hours=1) if bounded else None,
        window=window,
        by="day",
        timezone=timezone,
    )
    rows = _rows(result)
    assert [(row["day"], row["searched"], row["complete"]) for row in rows] == [(day, 0, False) for day in days]
    # without a `timestamp` none of the steps of 2 June is counted, so what it should have is not said
    assert (rows[-1]["expected"] is None) == (not bounded)


def test_a_forecast_lists_no_day_without_a_window_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """A forecast expects nothing: its groups are made of values, so 1 June has none with 24-hour windows (GH-5436)."""
    monkeypatch.setattr(DwdObservationRequest.metadata, "kind", "forecast")
    readings = {at(2024, 6, 1) + dt.timedelta(hours=step): 1.0 for step in range(1, 48)}
    result = _stats(monkeypatch, readings, "count", parameter=_HOURLY_RAIN, window="sum:24h", by="day")
    assert [(row["day"], row["expected"]) for row in _rows(result)] == [(2, None)]
    assert "incomplete-groups" not in [w["code"] for w in recorded_warnings()]


def test_hourly_data_from_off_the_hour_counts_from_the_first_step_in_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """From 00:05 to 03:06 the steps are 01:00, 02:00 and 03:00: complete, in the series and its group (GH-5445)."""
    readings = {at(2024, 6, 1) + dt.timedelta(hours=step): 1.0 for step in range(6)}
    result = _stats(
        monkeypatch,
        readings,
        "sum",
        parameter=_HOURLY_RAIN,
        start=at(2024, 6, 1).replace(minute=5),
        end=at(2024, 6, 1).replace(hour=3, minute=6),
        window=None,
    )
    (series,) = result.series_dicts()
    assert series["expected"] == 3
    (row,) = series["groups"]
    assert (row["searched"], row["expected"], row["complete"], row["sum"]) == (3, 3, True, 3.0)


def test_an_hourly_reading_off_the_hour_counts_its_step_as_finer_data_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """00:53 from 00:05 is in the step from 00:00; 03:53 is after 03:06, so 3 values are all there can be (GH-5446)."""
    readings = {at(2024, 6, 1).replace(minute=53) + dt.timedelta(hours=step): 1.0 for step in range(3)}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter=_HOURLY_RAIN,
        start=at(2024, 6, 1).replace(minute=5),
        end=at(2024, 6, 1).replace(hour=3, minute=6),
        window=None,
        by="hour",
    )
    (series,) = result.series_dicts()
    assert series["expected"] == 3
    assert [(row["hour"], row["searched"], row["expected"]) for row in series["groups"]] == [
        (0, 1, 1),
        (1, 1, 1),
        (2, 1, 1),
    ]


@pytest.mark.parametrize(
    ("hour", "start", "days"),
    [
        # midnight stamps: 1 June 00:00 lies before 06:00
        (0, 6, [2, 3, 4, 5]),
        # a day that begins at 06 UTC: its value of 1 June lies in a window from 05:00, not in one from 07:00
        (6, 5, [1, 2, 3, 4, 5]),
        (6, 7, [2, 3, 4, 5]),
        # local midnight east of Greenwich
        (22, 6, [1, 2, 3, 4, 5]),
    ],
)
def test_daily_data_from_off_the_step_counts_from_the_first_step_in_the_window(
    monkeypatch: pytest.MonkeyPatch, hour: int, start: int, days: list[int]
) -> None:
    """The series and its group count the days whose value the window can hold, so neither lacks one (GH-5445)."""
    readings = {at(2024, 6, day).replace(hour=hour): 1.0 for day in range(1, 11)}
    result = _stats(
        monkeypatch,
        readings,
        "mean",
        parameter="daily/climate_summary/temperature_air_mean_2m",
        start=at(2024, 6, 1).replace(hour=start),
        end=at(2024, 6, 5).replace(hour=23),
        window=None,
    )
    (series,) = result.series_dicts()
    (row,) = series["groups"]
    assert (series["searched"], series["expected"]) == (len(days), len(days))
    assert (row["expected"], row["complete"], row["mean"]) == (len(days), True, 1.0)


@pytest.mark.parametrize("by", [None, "year"])
def test_whole_days_of_a_day_that_begins_at_06_utc_are_counted_as_before(
    monkeypatch: pytest.MonkeyPatch, by: str | None
) -> None:
    """A `timestamp` of whole days begins on a step: each day of it is expected, also one without a value (GH-5445)."""
    readings = {at(2024, 6, day).replace(hour=6): 1.0 for day in range(1, 11) if day != 1}
    result = _stats(
        monkeypatch,
        readings,
        "count",
        parameter="daily/climate_summary/temperature_air_mean_2m",
        start=at(2024, 6, 1),
        end=at(2024, 6, 5).replace(hour=23),
        window=None,
        by=by,
    )
    (series,) = result.series_dicts()
    assert series["expected"] == 5
    assert [row["expected"] for row in _rows(result)] == [366 if by else 5]


def test_six_hourly_data_from_off_the_step_counts_from_the_first_step_in_the_window() -> None:
    """From 00:05 to 18:06 the steps are 06:00, 12:00 and 18:00: complete, in the series and its group (GH-5445)."""
    stamps = [at(2024, 6, 1).replace(hour=hour) for hour in (6, 12, 18)]
    frame = pl.DataFrame({"station_id": "1", "resolution": "6_hours", "dataset": "data", "value": 1.0}).join(
        pl.DataFrame({"timestamp": stamps}), how="cross"
    )
    frame = frame.with_columns(
        pl.lit("temperature_air_2m").alias("parameter"), pl.lit(None, pl.String).alias("quality_flags")
    )
    window = (at(2024, 6, 1).replace(minute=5), at(2024, 6, 1).replace(hour=18, minute=6))
    row = searched_of(frame, window, NOW, stamped_on_the_day=True).row(0, named=True)
    meta = group_statistics.SeriesMeta.of_canonical("temperature_air_2m", Unit("degree_celsius", "°C"))
    series = group_statistics._SeriesIn("1", "6_hours", "data", "temperature_air_2m", meta, frame)  # noqa: SLF001
    result = group_statistics.reduce_series(group_statistics.parse_statistics("mean"), series, row, window, NOW)
    assert row["expected"] == 3
    assert result.frame.select("searched", "expected", "complete", "mean").rows() == [(3, 3, 1, 1.0)]
