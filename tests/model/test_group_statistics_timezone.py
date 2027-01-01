# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`statistics` with a `timezone` (GH-4779), held to an oracle in plain Python.

The oracle walks the hours of the window one by one and asks `zoneinfo` what the clock of the zone showed at each, so
the days of 23 and 25 hours, a midnight that did not happen and a zone half an hour off UTC come out of the walk itself.
"""

from __future__ import annotations

import datetime as dt
import random
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from tests.model.statistics_stub import serve_custom
from wetterdienst.model import group_statistics
from wetterdienst.model.group_statistics import parse_statistics
from wetterdienst.model.option_grammar import RowSelectionError, RowSelectionRefusedError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util.datetime import localize, parse_timestamp_window, wall_clock

if TYPE_CHECKING:
    from collections.abc import Callable

    from wetterdienst.model.group_statistics import StatisticsResult

_NAME = "temperature_air_2m"
_DAILY_NAME = "temperature_air_mean_2m"
_HOUR = dt.timedelta(hours=1)
_NOW = dt.datetime(2100, 1, 1, tzinfo=dt.UTC)

#: a zone and the local dates around a change of its clock or an edge of its year
_PLACES = (
    ("Europe/Berlin", "2024-03-29", "2024-04-02"),  # 31 March has 23 hours
    ("Europe/Berlin", "2024-10-25", "2024-10-29"),  # 27 October has 25
    ("Europe/Berlin", "2023-12-30", "2024-01-02"),
    ("America/Havana", "2024-03-08", "2024-03-12"),  # 10 March has no midnight
    ("America/Havana", "2024-11-01", "2024-11-05"),  # 3 November has two
    ("Australia/Lord_Howe", "2024-04-05", "2024-04-09"),  # set back half an hour
    ("Asia/Kolkata", "2023-12-30", "2024-01-02"),  # 5:30 off UTC
    ("UTC", "2024-03-29", "2024-04-02"),
)
#: the text of `filter`, and what it says of the local time and of the value
_FILTERS: dict[str | None, tuple[Callable[[dt.datetime], bool], Callable[[float], bool]]] = {
    None: (lambda _t: True, lambda _v: True),
    "hour=2": (lambda t: t.hour == 2, lambda _v: True),
    "hour>=22,value<0": (lambda t: t.hour >= 22, lambda v: v < 0),
    "value>=0": (lambda _t: True, lambda v: v >= 0),
}
_BY = ((), ("day",), ("month", "day"), ("hour",), ("year",), ("year", "month"))


def _first(low: dt.datetime, step: dt.timedelta) -> dt.datetime:
    """Give the first step of the clock at or after `low`."""
    stamp = low.replace(minute=0, second=0, microsecond=0)
    while stamp < low:
        stamp += step
    return stamp


def _readings(low: dt.datetime, high: dt.datetime, seed: int, step: dt.timedelta = _HOUR) -> dict[dt.datetime, float]:
    """Give readings from `low` to `high` with gaps, some of them several hours long."""
    draw = random.Random(seed)  # noqa: S311
    stamp = _first(low, step)
    readings = {}
    gap = 0
    while stamp <= high:
        if gap == 0 and draw.random() < 0.06:
            gap = draw.randint(1, 4)
        if gap:
            gap -= 1
        else:
            readings[stamp] = float(draw.randint(-5, 5))
        stamp += step
    return readings


def _longest(cells: list[dt.datetime], wanted: Callable[[dt.datetime], bool], zone: ZoneInfo) -> int:
    """Count the most cells in a row that are wanted; a whole month of the zone's calendar between two ends a run."""
    best = run = 0
    before = None
    for stamp in cells:
        local = stamp.astimezone(zone)
        month = local.year * 12 + local.month
        if before is not None and month - before > 1:
            run = 0
        before = month
        run = run + 1 if wanted(stamp) else 0
        best = max(best, run)
    return best


def _oracle(
    readings: dict[dt.datetime, float],
    zone_name: str,
    window: tuple[dt.datetime, dt.datetime],
    by: tuple[str, ...],
    text: str | None,
    max_missing: int,
    step: dt.timedelta = _HOUR,
) -> list[dict[str, Any]]:
    """Work the groups out step by step."""
    zone = ZoneInfo(zone_name)
    time, value = _FILTERS[text]
    w0, w1 = window
    low, high = w0, w1
    if "year" in by:
        # the years of the zone's calendar, whole
        low = dt.datetime(w0.astimezone(zone).year, 1, 1, tzinfo=zone).astimezone(dt.UTC)
        high = dt.datetime(w1.astimezone(zone).year + 1, 1, 1, tzinfo=zone).astimezone(dt.UTC) - dt.timedelta.resolution
    stamp = _first(low, step)
    cells: dict[tuple[int, ...], list[dt.datetime]] = {}
    while stamp <= high:
        local = stamp.astimezone(zone)
        if time(local):
            cells.setdefault(tuple(getattr(local, column) for column in by), []).append(stamp)
        stamp += step
    first, last = min(readings), max(readings)
    groups = []
    for key in sorted(cells):
        hours = cells[key]
        if not any(w0 <= hour <= w1 for hour in hours):
            continue
        seen = [hour for hour in hours if hour in readings]
        if not seen and (hours[-1] < first or hours[0] > last):
            continue
        values = [readings[hour] for hour in seen if value(readings[hour])]
        complete = bool(seen) and len(hours) - len(seen) <= max_missing
        row: dict[str, Any] = dict(zip(by, key, strict=True))
        row["count"] = len(values) if seen else None
        row["max"] = max(values) if values else None
        row["mean"] = round(sum(values) / len(values), 6) if values and complete else None
        row["searched"] = len(seen)
        row["expected"] = len(hours)
        row["complete"] = complete
        row["missing_run"] = _longest(hours, lambda hour: hour not in readings, zone)
        run = _longest(hours, lambda hour: hour in readings and value(readings[hour]), zone)
        row["longest_run"] = run if seen else None
        groups.append(row)
    return groups


def _run(
    monkeypatch: pytest.MonkeyPatch,
    readings: dict[dt.datetime, float],
    span: tuple[dt.datetime, dt.datetime],
    aggregate: str,
    resolution: str = "hourly",
    **options: Any,  # noqa: ANN401
) -> StatisticsResult:
    monkeypatch.setattr(group_statistics, "_now", lambda: _NOW)
    serve_custom(monkeypatch, {"01048": readings}, resolution=resolution, dataset="temperature_air", parameter=_NAME)
    request = DwdObservationRequest(
        parameters=[(resolution, "temperature_air", _NAME)], start=span[0], end=span[1]
    ).all()
    return request.values().statistics(aggregate, **options)


@pytest.mark.parametrize("max_missing", [0, 30])
@pytest.mark.parametrize("by", _BY, ids="-".join)
@pytest.mark.parametrize("place", _PLACES, ids=lambda p: f"{p[0]}-{p[1]}")
def test_every_group_of_a_zoned_calendar_is_what_the_oracle_works_out(
    place: tuple[str, str, str], by: tuple[str, ...], max_missing: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keys, numbers, expected hours and both runs of every group, for every filter."""
    zone_name, first, last = place
    zone = ZoneInfo(zone_name)
    # the bounds as the oracle reads them: the local midnight that opens the first day and ends the last one
    low = dt.datetime.fromisoformat(first).replace(tzinfo=zone).astimezone(dt.UTC)
    after = dt.datetime.fromisoformat(last) + dt.timedelta(days=1)
    high = after.replace(tzinfo=zone).astimezone(dt.UTC) - dt.timedelta.resolution
    assert parse_timestamp_window(f"{first}/{last}", zone_name) == (low, high)
    readings = _readings(low, high, seed=len(by) * 100 + max_missing + low.day)
    for text in _FILTERS:
        aggregate = "count,max,mean,longest_run" if text and "value" in text else "count,max,mean"
        result = _run(
            monkeypatch,
            readings,
            (low, high),
            aggregate,
            by=",".join(by) or None,
            filter=text,
            timezone=zone_name,
            max_missing=max_missing or None,
            max_missing_run=max_missing or None,
        )
        got = result.series_dicts()[0]["groups"]
        want = _oracle(readings, zone_name, (low, high), by, text, max_missing)
        if max_missing:
            for row in want:
                row["complete"] = row["complete"] and row["missing_run"] <= max_missing
                row["mean"] = row["mean"] if row["complete"] else None
        assert len(got) == len(want), (text, got, want)
        for found, expected in zip(got, want, strict=True):
            for name, number in expected.items():
                if name in found:
                    assert found[name] == pytest.approx(number), (text, name, found, expected)
            assert {"expected", "searched", "complete"} <= set(found)


@pytest.mark.parametrize(
    ("zone", "day", "hours"),
    [
        ("Europe/Berlin", "2024-03-31", 23),
        ("Europe/Berlin", "2024-10-27", 25),
        ("America/Havana", "2024-03-10", 23),
        ("America/Havana", "2024-11-03", 25),
        ("Asia/Kolkata", "2024-06-01", 24),
    ],
)
def test_a_day_of_a_zone_expects_the_hours_its_clock_had(
    zone: str, day: str, hours: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A day with every hour of the zone's clock is complete, whether it had 23, 24 or 25."""
    low, high = parse_timestamp_window(day, zone)
    stamp = low.replace(minute=0) + (_HOUR if low.minute else dt.timedelta())
    readings = {}
    while stamp <= high:
        readings[stamp] = 1.0
        stamp += _HOUR
    result = _run(monkeypatch, readings, (low, high), "sum,count", by="month,day", timezone=zone)
    (row,) = result.series_dicts()[0]["groups"]
    assert (row["count"], row["expected"], row["complete"]) == (hours, hours, True)


def test_a_moving_window_counts_real_hours_and_belongs_to_the_local_day_it_ends_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 3-hour total across the clock change is of three hours that passed, and the answer's stamps stay UTC."""
    low, high = parse_timestamp_window("2024-03-30/2024-03-31", "Europe/Berlin")
    readings = {low + n * _HOUR: 1.0 for n in range(47)}
    result = _run(monkeypatch, readings, (low, high), "max,count", by="day", window="mean:3h", timezone="Europe/Berlin")
    first, second = result.series_dicts()[0]["groups"]
    # the first two hours of the window asked for end no 3-hour mean; 31 March has 23 hours and every one ends one
    assert [(first["day"], first["count"], first["max"]), (second["day"], second["count"], second["max"])] == [
        (30, 22, 1.0),
        (31, 23, 1.0),
    ]
    assert second["max_at"].startswith("2024-03-30T23:00:00")


@pytest.mark.parametrize("resolution", ["daily", "monthly", "annual"])
def test_a_daily_or_coarser_value_takes_no_zone_but_utc(resolution: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its day is the provider's: a zone is refused before anything is read, UTC is not."""
    parameter = f"{resolution}/climate_summary/{_DAILY_NAME}"
    serve_custom(monkeypatch, {"01048": {dt.datetime(2020, 1, 1, tzinfo=dt.UTC): 1.0}}, resolution=resolution)
    request = DwdObservationRequest(parameters=[parameter], start="2020-01-01", end="2020-12-31").all()
    with pytest.raises(RowSelectionRefusedError, match=f"Invalid `timezone`: the day a {resolution} value covers"):
        request.values().statistics("mean", timezone="Europe/Berlin")
    assert request.values().statistics("mean", timezone="UTC").series


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("europe/berlin", "Did you mean Europe/Berlin?"),
        ("Europe/Berln", "Did you mean Europe/Berlin?"),
        ("+01:00", "name of a place"),
        ("UTC+1", "name of a place"),
        ("Factory", "Example: timezone=Europe/Berlin"),
        ("local\ntime", "not the name of a time zone"),
    ],
)
def test_a_name_that_is_no_zone_is_refused_with_a_hint(name: str, said: str) -> None:
    """The options are read before any station: the refusal names what to write."""
    with pytest.raises(RowSelectionError, match="Invalid `timezone`") as error:
        parse_statistics("mean", timezone=name)
    assert said in str(error.value)


@pytest.mark.parametrize("name", ["UTC", "Etc/UTC", "GMT"])
def test_utc_by_any_name_is_the_calendar_without_a_zone(name: str) -> None:
    """It is echoed as asked and converts nothing."""
    plan = parse_statistics("mean", timezone=name)
    assert (plan.timezone, plan.zone) == (name, None)


@pytest.mark.parametrize(
    ("timestamp", "zone", "first", "last"),
    [
        ("2024", "Europe/Berlin", "2023-12-31T23:00:00+00:00", "2024-12-31T22:59:59.999999+00:00"),
        ("2024-03", "Asia/Kolkata", "2024-02-29T18:30:00+00:00", "2024-03-31T18:29:59.999999+00:00"),
        ("2024-06-01T12:00", "America/New_York", "2024-06-01T16:00:00+00:00", "2024-06-01T16:00:00+00:00"),
        ("2024-06-01T12:00Z", "America/New_York", "2024-06-01T12:00:00+00:00", "2024-06-01T12:00:00+00:00"),
        # no midnight that day, two midnights this one, and a day the clock skipped whole
        ("2024-03-10", "America/Havana", "2024-03-10T05:00:00+00:00", "2024-03-11T03:59:59.999999+00:00"),
        ("2024-11-03", "America/Havana", "2024-11-03T04:00:00+00:00", "2024-11-04T04:59:59.999999+00:00"),
        ("2011-12-30", "Pacific/Apia", "2011-12-30T10:00:00+00:00", "2011-12-30T10:00:00+00:00"),
    ],
)
def test_a_bound_without_an_offset_is_read_in_the_zone(timestamp: str, zone: str, first: str, last: str) -> None:
    """A year, month, day or time is the zone's; a bound with an offset keeps its instant."""
    low, high = parse_timestamp_window(timestamp, zone)
    assert (low.isoformat(), high.isoformat()) == (first, last)


def test_a_wall_time_at_the_edge_of_the_calendar_does_not_overflow() -> None:
    """Year 1 of a zone east of Greenwich has no instant in UTC: it is read as UTC."""
    assert localize(dt.datetime(1, 1, 1), "Europe/Berlin") == dt.datetime(1, 1, 1, tzinfo=dt.UTC)  # noqa: DTZ001


@pytest.mark.parametrize("by", [("day",), ("hour",), ("month", "day"), ("year",)], ids="-".join)
@pytest.mark.parametrize(
    "place",
    [
        ("Europe/Berlin", "2024-03-30", "2024-04-01"),
        ("Asia/Kolkata", "2023-12-30", "2024-01-02"),
        ("Asia/Kathmandu", "2024-06-01", "2024-06-03"),
        ("Australia/Lord_Howe", "2024-04-05", "2024-04-08"),
    ],
    ids=lambda p: p[0],
)
def test_steps_finer_than_an_hour_fall_on_their_own_side_of_a_local_midnight(
    place: tuple[str, str, str], by: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A zone half or three quarters of an hour off UTC splits an hour of UTC between two local hours."""
    zone_name, first, last = place
    low, high = parse_timestamp_window(f"{first}/{last}", zone_name)
    step = dt.timedelta(minutes=10)
    for readings in (_readings(low, high, seed=low.day, step=step), dict.fromkeys(_steps(low, high, step), 1.0)):
        for text, max_missing in ((None, 0), ("value>=0", 60)):
            result = _run(
                monkeypatch,
                readings,
                (low, high),
                "count,max,mean,longest_run" if text else "count,max,mean",
                resolution="10_minutes",
                by=",".join(by),
                filter=text,
                timezone=zone_name,
                max_missing=max_missing or None,
            )
            got = result.series_dicts()[0]["groups"]
            want = _oracle(readings, zone_name, (low, high), by, text, max_missing, step)
            assert len(got) == len(want), (text, got, want)
            for found, expected in zip(got, want, strict=True):
                for name, number in expected.items():
                    if name in found:
                        assert found[name] == pytest.approx(number), (text, name, found, expected)


@pytest.mark.parametrize("by", ["year,month", "year,month,day", "year,hour", "year"])
@pytest.mark.parametrize("zone", ["Asia/Kolkata", "Asia/Kathmandu"])
def test_no_group_is_made_of_the_quarters_before_the_window(
    zone: str, by: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A period that begins before the window holds quarters of the hour in which the window begins."""
    low, high = parse_timestamp_window("2024-06-02T05:00/2024-06-02T08:59", zone)
    step = dt.timedelta(minutes=10)
    readings = dict.fromkeys(_steps(low, high, step), 1.0)
    result = _run(monkeypatch, readings, (low, high), "count", resolution="10_minutes", by=by, timezone=zone)
    got = [tuple(row[column] for column in by.split(",")) for row in result.series_dicts()[0]["groups"]]
    local = {tuple(getattr(stamp.astimezone(ZoneInfo(zone)), column) for column in by.split(",")) for stamp in readings}
    assert got == sorted(local)


@pytest.mark.parametrize(
    ("resolution", "minutes", "by", "timestamp"),
    [
        ("1_minute", 1, "year,month,day", "2024-06-01T23:50/2024-06-03T12:00"),
        ("5_minutes", 5, "year,month", "2024-05-31T23:50/2024-06-02T12:00"),
        ("5_minutes", 5, "year,month,day,hour", "2024-06-01T05:50/2024-06-01T07:59"),
    ],
)
def test_a_group_the_window_begins_in_the_last_quarter_of_is_incomplete(
    resolution: str, minutes: int, by: str, timestamp: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The quarter is stamped with its first step, which lies before the window: its group expects all the same."""
    low, high = parse_timestamp_window(timestamp, "Europe/Berlin")
    monkeypatch.setattr(group_statistics, "_now", lambda: _NOW)
    readings = dict.fromkeys(_steps(low, high, dt.timedelta(minutes=minutes)), 1.0)
    parameter = "precipitation_amount"
    serve_custom(monkeypatch, {"01048": readings}, resolution=resolution, dataset="precipitation", parameter=parameter)
    request = DwdObservationRequest(parameters=[(resolution, "precipitation", parameter)], start=low, end=high).all()
    result = request.values().statistics("sum,count", by=by, timezone="Europe/Berlin")
    first = result.series_dicts()[0]["groups"][0]
    assert first["expected"] > first["searched"]
    assert (first["complete"], first["sum"]) == (False, None)


@pytest.mark.parametrize(
    "zone",
    ["America/Vancouver", "America/Edmonton", "America/Havana", "Africa/Casablanca", "Europe/Berlin", "Asia/Kolkata"],
)
def test_the_calendar_follows_the_zone_database_as_it_is_today(zone: str) -> None:
    """The rules are `zoneinfo`'s, which are newer than those polars was built with, in 2026 and after too."""
    stamps = [dt.datetime(year, month, 15, 6, tzinfo=dt.UTC) for year in (1970, 2026, 2030) for month in (1, 7, 12)]
    got = wall_clock(pl.Series(stamps, dtype=pl.Datetime("us", "UTC")), zone).to_list()
    assert got == [stamp.astimezone(ZoneInfo(zone)).replace(tzinfo=None) for stamp in stamps]
    for wall in got:
        assert localize(wall, zone).astimezone(ZoneInfo(zone)).replace(tzinfo=None) == wall


@pytest.mark.parametrize(
    ("zone", "year"),
    [("Africa/Casablanca", 1985), ("Asia/Kathmandu", 1985), ("Africa/Tripoli", 1981), ("Europe/Berlin", 2024)],
)
def test_a_change_in_the_last_hours_of_a_year_is_seen(zone: str, year: int) -> None:
    """The clock of these changed at a local New Year, which is still December in UTC."""
    first = dt.datetime(year, 12, 31, tzinfo=dt.UTC)
    stamps = [first + n * dt.timedelta(minutes=15) for n in range(48 * 4)]
    got = wall_clock(pl.Series(stamps, dtype=pl.Datetime("us", "UTC")), zone).to_list()
    assert got == [stamp.astimezone(ZoneInfo(zone)).replace(tzinfo=None) for stamp in stamps]


def test_a_stamp_that_is_null_stays_null() -> None:
    """A source may give a value without a time: it has no calendar, and it stops nothing."""
    stamps = pl.Series([None, dt.datetime(2024, 7, 1, tzinfo=dt.UTC)], dtype=pl.Datetime("us", "UTC"))
    assert wall_clock(stamps, "Europe/Berlin").to_list() == [None, dt.datetime(2024, 7, 1, 2)]  # noqa: DTZ001


def _steps(low: dt.datetime, high: dt.datetime, step: dt.timedelta) -> list[dt.datetime]:
    stamps = []
    stamp = _first(low, step)
    while stamp <= high:
        stamps.append(stamp)
        stamp += step
    return stamps


@pytest.mark.parametrize("by", ["day", "month,day", "year", None])
def test_readings_between_the_steps_of_a_zone_off_utc_leave_expected_unknown(
    by: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At 40 past in India a stamp can be another day than its step: no group says how many it should have."""
    low, high = parse_timestamp_window("2024-06-01/2024-06-03", "Asia/Kolkata")
    readings = {stamp + dt.timedelta(minutes=40): 1.0 for stamp in _steps(low - _HOUR, high, _HOUR)}
    readings = {stamp: value for stamp, value in readings.items() if low <= stamp <= high}
    result = _run(monkeypatch, readings, (low, high), "count,mean", by=by, timezone="Asia/Kolkata")
    groups = result.series_dicts()[0]["groups"]
    assert [group["expected"] for group in groups] == [None] * len(groups)
    assert sum(group["count"] for group in groups) == len(readings)


@pytest.mark.parametrize("minutes", [6, 16])
def test_readings_between_the_steps_of_a_whole_hour_zone_count_their_runs(
    minutes: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In Berlin such a stamp and its step are the same day: a full day is one run without a gap."""
    low, high = parse_timestamp_window("2024-06-01", "Europe/Berlin")
    step = dt.timedelta(minutes=10)
    readings = {stamp + dt.timedelta(minutes=minutes % 10): 1.0 for stamp in _steps(low, high, step)}
    result = _run(
        monkeypatch,
        readings,
        (low, high),
        "longest_run",
        resolution="10_minutes",
        by="day",
        filter="value>0",
        max_missing=10,
        max_missing_run=3,
        timezone="Europe/Berlin",
    )
    (row,) = result.series_dicts()[0]["groups"]
    assert (row["longest_run"], row["missing_run"], row["expected"]) == (144, 0, 144)


def test_the_series_and_its_one_group_expect_the_same_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bounds between two hours of UTC: both count from the first step in the window."""
    timestamp = "2024-06-01T06:00/2024-06-01T12:00"
    low, high = parse_timestamp_window(timestamp, "Asia/Kolkata")
    readings = dict.fromkeys(_steps(low, high, _HOUR), 1.0)
    result = _run(monkeypatch, readings, (low, high), "count", timezone="Asia/Kolkata")
    (series,) = result.series_dicts()
    (group,) = series["groups"]
    assert (series["expected"], group["expected"], group["searched"]) == (6, 6, 6)


def test_a_window_within_one_hour_keeps_the_stamp_of_its_first_step() -> None:
    """The one cell of such a period is stamped at its first step."""
    cells = group_statistics._cells(  # noqa: SLF001
        "10_minutes",
        dt.datetime(2024, 6, 1, 0, 5, tzinfo=dt.UTC),
        dt.datetime(2024, 6, 1, 0, 29, tzinfo=dt.UTC),
    )
    assert cells.rows() == [(dt.datetime(2024, 6, 1, 0, 10, tzinfo=dt.UTC), 2, 1)]


@pytest.mark.parametrize(
    "timestamp",
    ["2021/2020", "2024-06-02/2024-06-01", "2024-06-02T10:00/2024-06-01T10:00", "2024-06-02T10:00Z/2024-06-02T11:00"],
)
def test_a_range_the_wrong_way_round_stays_so(timestamp: str) -> None:
    """A `timezone` does not make one instant of it: the request refuses it as it does without a zone."""
    low, high = parse_timestamp_window(timestamp, "Europe/Berlin")
    assert low > high


def test_a_time_the_clock_skipped_is_the_instant_of_the_change() -> None:
    """02:20 did not happen in Berlin on 31 March 2024: it is 01:00 UTC, when the clock went from 02:00 to 03:00."""
    low, _ = parse_timestamp_window("2024-03-31T02:20/2024-03-31T04:00", "Europe/Berlin")
    assert localize(dt.datetime(2024, 3, 31, 2, 30, 0, 500000), "Europe/Berlin") == low  # noqa: DTZ001
    assert low == dt.datetime(2024, 3, 31, 1, tzinfo=dt.UTC)
