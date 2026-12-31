# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What `statistics` must answer, worked out in plain Python over the readings of a stub (GH-4412).

The oracle shares no line with `model/group_statistics.py` and no library with it: dates, dictionaries and loops. It
writes the rules of the completeness (`docs/usage/restapi/statistics.md`) as a person would work them by hand: the
cells of a group are the days of its period that pass the time conditions, `searched` the days with a value among them,
the aggregates are of the days that also meet the value conditions.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

ONE_DAY = dt.timedelta(days=1)


@dataclass(frozen=True)
class Case:
    """One request of the matrix: the texts the options are written as and the predicates they mean."""

    aggregate: str
    by: tuple[str, ...] = ()
    filter: str | None = None
    year_start: int = 1
    max_missing: int = 0
    max_missing_run: int | None = None
    #: the moving window of `window` as (function, days); None: the readings themselves
    moving: tuple[str, int] | None = None
    window: tuple[dt.date | None, dt.date | None] = (None, None)
    #: the time conditions as predicates of a day and the value conditions as predicates of a reading
    #: a predicate of a day and of the year it is named by (the season's, with `year_start`)
    time: Callable[[dt.date, int], bool] = lambda _d, _y: True
    value: Callable[[float], bool] = lambda _v: True
    now: dt.datetime = field(default_factory=lambda: dt.datetime(2100, 1, 1, tzinfo=dt.UTC))

    def timestamp(self) -> str | None:
        """Write the window as the `timestamp` option."""
        first, last = self.window
        if first is None and last is None:
            return None
        return f"{first.isoformat()}/{last.isoformat()}" if first and last else (first or last).isoformat()


def full_stamp(day: dt.date) -> str:
    """Write a day of daily data as the answer writes its timestamps: midnight UTC, to the microsecond (GH-4892)."""
    return f"{day.isoformat()}T00:00:00.000000+00:00"


def season_year(day: dt.date, year_start: int) -> int:
    """Name a day's year by the year its season ends in."""
    return day.year + (1 if year_start > 1 and day.month >= year_start else 0)


def season_start(year: int, year_start: int) -> dt.date:
    """Give the first day of the season a year names."""
    return dt.date(year if year_start == 1 else year - 1, year_start, 1)


def season_end(year: int, year_start: int) -> dt.date:
    """Give the last day of the season a year names."""
    if year_start == 1:
        return dt.date(year, 12, 31)
    return dt.date(year, year_start, 1) - ONE_DAY


def _key(day: dt.date, by: Sequence[str], year_start: int) -> tuple[int, ...]:
    parts = {"year": season_year(day, year_start), "month": day.month, "day": day.day}
    return tuple(parts[column] for column in by)


def _days(low: dt.date, high: dt.date) -> list[dt.date]:
    return [low + dt.timedelta(days=n) for n in range((high - low).days + 1)] if low <= high else []


def period(case: Case, first: dt.date | None, last: dt.date | None) -> tuple[dt.date, dt.date] | None:
    """Give the days a series is counted over, by the rule of its group's period (None for no cell at all)."""
    w0, w1 = case.window
    today = case.now.date()
    if "year" in case.by:
        low_at, high_at = (w0, w1 or today) if w0 is not None else (first, last)
        if low_at is None or high_at is None:
            return None
        low = season_start(season_year(low_at, case.year_start), case.year_start)
        high = season_end(season_year(high_at, case.year_start), case.year_start)
        # a season or a year is whole: the window does not cut it, so a group it cuts is incomplete
        return (low, high) if low <= high else None
    latest = today - ONE_DAY
    has_window = w0 is not None and w0 <= latest
    if first is None or last is None:
        return (w0, min(w1 or latest, latest)) if has_window and w0 is not None else None
    low, high = first, last
    if has_window and w0 is not None:
        low = min(w0, first)
        high = max(min(w1 or latest, latest), last)
    return low, high


def longest_run(days: Sequence[dt.date], readings: Mapping[dt.date, float]) -> int:
    """Count the days without a value that follow one another; a whole calendar month between two days ends a run."""
    longest = run = 0
    month = None
    for day in days:
        here = day.year * 12 + day.month
        if month is not None and here - month > 1:
            run = 0
        month = here
        run = 0 if day in readings else run + 1
        longest = max(longest, run)
    return longest


def longest_match(
    days: Sequence[dt.date], readings: Mapping[dt.date, float], meets: Callable[[float], bool]
) -> tuple[int, dt.date | None]:
    """Count the days with a reading that meets the condition and follow one another, and give the first such day."""
    longest = run = 0
    first = start = month = None
    for day in days:
        here = day.year * 12 + day.month
        if month is not None and here - month > 1:
            run = 0
        month = here
        if day in readings and meets(readings[day]):
            start = day if run == 0 else start
            run += 1
        else:
            run = 0
        if run > longest:
            longest, first = run, start
    return longest, first


def moved(readings: Mapping[dt.date, float], function: str, days: int) -> dict[dt.date, float]:
    """Give the value of each day's window of `days` days that ends with it, where each of its days has a reading."""
    out = {}
    for day in readings:
        held = [readings.get(day - dt.timedelta(days=n)) for n in range(days)]
        if None not in held:
            out[day] = round(sum(held) if function == "sum" else sum(held) / days, 6)
    return out


def percentile(values: Sequence[float], percent: int) -> float:
    """Give the value at rank `1 + percent/100 (n - 1)` of the values in order, linear between two (WMO-No. 1203)."""
    ordered = sorted(values)
    whole, rest = divmod(percent * (len(ordered) - 1), 100)
    if rest == 0:
        return ordered[whole]
    return ordered[whole] + rest / 100 * (ordered[whole + 1] - ordered[whole])


def expected_series(readings: Mapping[dt.date, float], case: Case) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Work the groups of one series out: {"groups": rows in key order, "total", "not_listed", "usable..."}."""
    w0, w1 = case.window
    # the walk cuts a station's readings to the window before anything is counted
    readings = {d: v for d, v in readings.items() if (w0 is None or d >= w0) and (w1 is None or d <= w1)}
    present = sorted(readings)
    first = present[0] if present else None
    last = present[-1] if present else None
    bounds = period(case, first, last)
    cells: dict[tuple[int, ...], list[dt.date]] = {}
    if bounds is not None:
        for day in _days(*bounds):
            if case.time(day, season_year(day, case.year_start)):
                cells.setdefault(_key(day, case.by, case.year_start), []).append(day)
    # a period that has not begun is no group, and neither is one with no step inside the window (without one, inside
    # the values)
    low = w0 if w0 is not None else first
    high = w1 if w1 is not None else (last if w0 is None else None)
    cells = {
        key: days
        for key, days in cells.items()
        if dt.datetime(*days[0].timetuple()[:3], tzinfo=dt.UTC) <= case.now
        and any((low is None or day >= low) and (high is None or day <= high) for day in days)
    }
    if case.moving is not None:
        readings = moved(readings, *case.moving)
    # a value outside every cell makes its group's expectation unknown; the stub's values lie inside its window
    groups = []
    total = len(cells)
    not_listed = 0
    for key in sorted(cells):
        days = cells[key]
        seen = [day for day in days if day in readings]
        counted = [day for day in seen if case.value(readings[day])]
        searched, expected = len(seen), len(days)
        if searched == 0 and first is not None and last is not None and (days[-1] < first or days[0] > last):
            not_listed += 1
            continue
        if first is None:
            not_listed += 1
            continue
        # rule 5 (GH-4614): a group with no value is never complete, whatever `max_missing` is
        incomplete = searched == 0 or expected - searched > case.max_missing
        missing_run = longest_run(days, readings)
        if case.max_missing_run is not None:
            incomplete = incomplete or missing_run > case.max_missing_run
        row: dict[str, Any] = dict(zip(case.by, key, strict=True))
        values = [readings[day] for day in counted]
        low = min(values) if values else None
        high = max(values) if values else None
        for name in (a.strip() for a in case.aggregate.split(",")):
            if name == "count":
                row["count"] = None if searched == 0 else len(counted)
            elif name == "mean":
                row["mean"] = None if searched == 0 or incomplete or not values else sum(values) / len(values)
            elif name == "median" or name.startswith("p"):
                percent = 50 if name == "median" else int(name[1:])
                gives = searched > 0 and not incomplete and values
                row[name] = percentile(values, percent) if gives else None
            elif name == "sum":
                row["sum"] = None if searched == 0 or incomplete else (sum(values) if values else 0.0)
            elif name in ("min", "max"):
                row[name] = low if name == "min" else high
                at = next((d for d in counted if readings[d] == row[name]), None) if values else None
                row[f"{name}_at"] = full_stamp(at) if at else None
            elif name == "longest_run":
                run, at = longest_match(days, readings, case.value)
                row["longest_run"] = None if searched == 0 else run
                row["longest_run_at"] = full_stamp(at) if at else None
            elif name == "earliest":
                row["earliest"] = values[0] if values else None
                row["earliest_at"] = full_stamp(counted[0]) if counted else None
            elif name == "latest":
                row["latest"] = values[-1] if values else None
                row["latest_at"] = full_stamp(counted[-1]) if counted else None
        row["searched"] = searched
        row["expected"] = expected
        if case.max_missing_run is not None:
            row["missing_run"] = missing_run
        row["complete"] = not incomplete
        row["_incomplete"] = incomplete
        groups.append(row)
    return {"groups": groups, "total": total, "not_listed": not_listed, "first": first, "last": last}


def over_groups(groups: Sequence[Mapping[str, Any]], name: str, total: int) -> dict[str, Any]:
    """Give the statistics over the groups of one aggregate: the complete groups that have a value."""
    usable = [g[name] for g in groups if not g["_incomplete"] and g.get(name) is not None]
    return {
        "groups": total,
        "usable": len(usable),
        "min": min(usable) if usable else None,
        "max": max(usable) if usable else None,
        "mean": sum(usable) / len(usable) if usable else None,
    }
