# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Normals of a reference period, and how far the groups of `statistics` are from them (GH-4797).

A normal is calculated by wetterdienst from the station's own readings, as WMO-No. 1203, *Guidelines on the Calculation
of Climate Normals* (2017), says, with the two deviations named below. It is not homogenised and it is not a
provider's published normal.

- One value for each calendar month and reference year (WMO-No. 1203, 4.3.1): the `mean`, the `sum` or the `count` of
  the month. A month of a reference year has none where too much of it is missing (4.4.1): for a `mean` and a `count`
  11 days or more, or 5 or more in a row; for a `sum` any day. These thresholds are fixed and do not follow
  `max_missing`, which is about the group that is compared.
- The normal of a month is the average over the years that have a value, and there is none where fewer than 80 % of
  the reference years have one (4.4.2): 24 of 30. A `count` is averaged as the share of the observed days and turned
  back into days (4.3.1 (d), 4.3.2 (c)), a February having 28.25 of them.
- A group of several months (a year, a winter) is made from the monthly normals (4.3.3): the sum of them for a `sum`
  and a `count`, their average for a `mean`, and none where one of them is missing.
- Deviations: the average of a `mean` is weighted by the length of the months, because that is how the year's own
  `mean` is made (WMO-No. 1203 takes the plain average of the monthly normals); and neither the monthly values nor the
  monthly normals are rounded before they are averaged (4.7 recommends one decimal).
- A group of one calendar day (`by` with `day`) has the average of that day over the reference years, unsmoothed. A
  29 February is held to 80 % of the leap years, also where a `filter` on `day` leaves a month that day alone.
- A reference month is counted by one reading for each day (month, year), the first where the source has more.
- Where a group holds parts of months only (`by` with `day`, or a `filter` on `day`) the monthly thresholds do not
  apply: `max_missing` and `max_missing_run` do, the former divided by the months of a group that has several.
"""

from __future__ import annotations

import calendar
import copy
import datetime as dt
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Final

from wetterdienst.model.option_grammar import _refusal
from wetterdienst.util.polars_util import number_without_negative_zero

if TYPE_CHECKING:
    from collections.abc import Mapping

    import polars as pl

    from wetterdienst.model.group_statistics import SeriesStatistics, StatisticsPlan, _SeriesIn
    from wetterdienst.model.result import StationsResult

#: the fewest years a reference period has
MIN_YEARS: Final = 10
#: how much of a month a reference year may lack for a `mean` or a `count`, in all and in a row (WMO-No. 1203, 4.4.1)
MONTH_MISSING: Final = 10
MONTH_MISSING_RUN: Final = 4
#: the aggregates that have a normal
NORMAL_AGGREGATES: Final = ("mean", "sum", "count")
#: the resolutions a normal is calculated from
NORMAL_RESOLUTIONS: Final = ("daily", "monthly", "annual")
#: a February of a normal has so many days (WMO-No. 1203, 4.3.2 (c))
FEBRUARY_29: Final = 0.25

REFERENCE_INCOMPLETE = "reference-incomplete"

_REFERENCE = re.compile(r"([0-9]{4})/([0-9]{4})")
_EXAMPLE = "Example: reference=1991/2020 or reference=1961/1990"


@dataclass(frozen=True)
class Reference:
    """A reference period of whole years, both ends included."""

    start_year: int
    end_year: int

    @property
    def years(self) -> int:
        """How many years it has."""
        return self.end_year - self.start_year + 1

    def text(self) -> str:
        """Write the period as the option does."""
        return f"{self.start_year}/{self.end_year}"

    def window(self, year_start: int = 1) -> tuple[dt.datetime, dt.datetime]:
        """Give the first and the last instant of the period, whose years are named by the year they end in."""
        from wetterdienst.model.group_statistics import _season_bounds  # noqa: PLC0415

        return _season_bounds(self.start_year, year_start)[0], _season_bounds(self.end_year, year_start)[1]


def years_needed(years: int) -> int:
    """Give 80 % of a number of years, rounded up (WMO-No. 1203, 4.4.2)."""
    return (4 * years + 4) // 5


def parse_reference(text: str | None, year_start: int = 1, now: dt.datetime | None = None) -> Reference | None:
    """Read `reference`, two years joined by `/`, or None where none is given."""
    if text is None or not str(text).strip():
        return None
    found = _REFERENCE.fullmatch(str(text).strip())
    if found is None:
        raise _refusal(
            "reference",
            f"`{str(text)[:40]}` is not a reference period",
            expected="two years joined by /, the first and the last, both included",
            hint=_EXAMPLE,
        )
    reference = Reference(int(found.group(1)), int(found.group(2)))
    if reference.start_year < 1000 or reference.years < MIN_YEARS:
        raise _refusal(
            "reference",
            f"`{reference.text()}` has fewer than {MIN_YEARS} years, the fewest a reference period has",
            hint=_EXAMPLE,
        )
    if reference.window(year_start)[1] >= (now or dt.datetime.now(dt.UTC)):
        raise _refusal(
            "reference",
            f"`{reference.text()}` is not over yet",
            hint="end it with the last year that is over. " + _EXAMPLE,
        )
    return reference


def check_plan(plan: StatisticsPlan) -> None:
    """Refuse what has no meaning beside `reference` or `normals`, as far as the options alone tell."""
    if plan.reference is None:
        if plan.normals:
            raise _refusal(
                "normals",
                "`normals` are those of a reference period, and no `reference` is given",
                hint="add reference=1991/2020",
            )
        return
    if len(plan.aggregate) != 1 or plan.aggregate[0] not in NORMAL_AGGREGATES:
        raise _refusal(
            "aggregate",
            "with `reference` the request takes exactly one aggregate, of mean, sum and count",
            hint="ask for one of them; ask for the others in a second request without `reference`",
        )
    if plan.window is not None:
        raise _refusal("window", "`window` has no normal in this version", hint="leave `window` or `reference` out")
    if plan.timezone is not None:
        raise _refusal(
            "timezone",
            "`reference` is for daily, monthly and annual values, whose day is the provider's own",
            hint="leave `timezone` out",
        )
    _check_calendar(plan)
    if plan.normals:
        _check_normals(plan)
    elif "year" not in plan.by:
        raise _refusal(
            "by",
            "`reference` compares each year with the normal, and `by` has no `year`",
            hint="add by=year,month (or by=year), or ask for the normals alone with normals=true",
        )
    if plan.aggregate[0] == "mean" and plan.value_conditions and "month" not in plan.by:
        raise _refusal(
            "filter",
            "the normal of a `mean` over months cannot be made of the monthly means of the values a condition chooses",
            hint="add month to `by`, or drop the condition on `value`",
        )


def _check_calendar(plan: StatisticsPlan) -> None:
    """Refuse the groups of the calendar a normal is not made for."""
    if "hour" in plan.by:
        raise _refusal("by", "`reference` has no hours", hint="leave `hour` out of `by`")
    if "day" in plan.by and "month" not in plan.by:
        raise _refusal("by", "a calendar day is a day of a month", hint="add month: by=year,month,day")


def _check_normals(plan: StatisticsPlan) -> None:
    """Refuse what has no meaning for the normals alone, which have no years."""
    if "year" in plan.by:
        raise _refusal(
            "by",
            "the normals have no years",
            hint="use by=month, by=month,day or no `by`; drop `normals` to compare the years with them",
        )
    if any(condition.column == "year" for condition in plan.conditions):
        raise _refusal("filter", "the normals have no years", hint="`reference` says which years they are of")
    if not _parts_of_months(plan) and (plan.max_missing or plan.max_missing_run is not None):
        raise _refusal(
            "max_missing",
            "the months of the reference period are held to fixed limits, so `max_missing` changes no normal",
            hint="leave `max_missing` and `max_missing_run` out",
        )


def _parts_of_months(plan: StatisticsPlan) -> bool:
    """Tell whether a group holds parts of months, for which the monthly thresholds do not apply."""
    return "day" in plan.by or any(condition.column == "day" for condition in plan.conditions)


def reference_plan(plan: StatisticsPlan, resolution: str) -> StatisticsPlan:
    """Give the plan of the values of the reference years: one group for each year and month (or day, or year)."""
    if resolution == "annual":
        by: tuple[str, ...] = ("year",)
    else:
        by = ("year", "month", "day") if "day" in plan.by else ("year", "month")
    if _parts_of_months(plan):
        # a group of several months shares its allowance among them: whole, it would let each month lack that much
        months = 1
        if "month" not in plan.by and resolution != "annual":
            months = max(len({key[0] for key in _weights(plan, resolution)[0]}), 1)
        missing = plan.max_missing // months
        run = plan.max_missing_run if missing else None
    elif plan.aggregate[0] == "sum":
        missing, run = 0, None
    else:
        missing, run = MONTH_MISSING, MONTH_MISSING_RUN
    return replace(
        plan,
        reference=None,
        normals=False,
        trend=False,
        by=by,
        conditions=tuple(c for c in plan.conditions if c.column != "year"),
        having=(),
        sort=(),
        first=None,
        per="station",
        max_rows=None,
        max_missing=missing,
        max_missing_run=run,
    )


@dataclass(frozen=True)
class _Cell:
    """The normal of one calendar month, day or year: how many years are behind it and how many it needs."""

    normal: float | None
    years: int
    needed: int
    #: the length of the month in days of the resolution, which the average of a `mean` over months is weighted by
    weight: float


def _weights(plan: StatisticsPlan, resolution: str) -> tuple[dict[tuple[int, ...], float], set[tuple[int, ...]]]:
    """Give the calendar units a group may hold with their length in days, and those that are 29 February alone."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.group_statistics import condition_expr  # noqa: PLC0415

    if resolution == "annual":
        return {(): 1.0}, set()
    by_day = "day" in plan.by
    # the calendar of one year, a 29 February in one of four
    rows = [
        (month, day, FEBRUARY_29 if (month, day) == (2, 29) else 1.0)
        for month in range(1, 13)
        for day in range(1, (calendar.monthrange(2000, month)[1] if resolution == "daily" else 1) + 1)
    ]
    days = pl.DataFrame(rows, schema={"month": pl.Int64, "day": pl.Int64, "_w": pl.Float64}, orient="row")
    conditions = [c for c in plan.time_conditions if c.column != "year"]
    if conditions:
        days = days.filter(pl.all_horizontal(condition_expr(c) for c in conditions))
    weights: dict[tuple[int, ...], float] = {}
    leap_only: set[tuple[int, ...]] = set()
    for month, day, weight in days.iter_rows():
        key = (month, day) if by_day else (month,)
        if (month, day) != (2, 29):
            leap_only.discard(key)
        elif key not in weights:
            leap_only.add(key)
        weights[key] = weights.get(key, 0.0) + weight
    return weights, leap_only


class _Normals:
    """The normals of one series: a cell for each calendar month, day or year that a group may hold."""

    def __init__(self, plan: StatisticsPlan, resolution: str, values: pl.DataFrame) -> None:
        """Make them of the values of the reference years, one row for each year and calendar unit."""
        assert plan.reference is not None  # noqa: S101
        self.plan = plan
        self.resolution = resolution
        self.aggregate = plan.aggregate[0]
        self.by_day = "day" in plan.by
        keys: list[str] = [] if resolution == "annual" else (["month", "day"] if self.by_day else ["month"])
        self.keys = keys
        weights, only_29_february = _weights(plan, resolution)
        found: dict[tuple[int, ...], list[float]] = {key: [] for key in weights}
        for row in values.iter_rows(named=True):
            key = tuple(int(row[name]) for name in keys)
            if key in found:
                found[key].append(row["_value"])
        reference = plan.reference
        self.leap_only = only_29_february
        self.cells: dict[tuple[int, ...], _Cell] = {}
        for key, weight in weights.items():
            years = reference.years
            if key in only_29_february:
                # the calendar year of the February of a year that is named by the year it ends in
                shift = 1 if 1 < plan.year_start <= 2 else 0
                years = sum(calendar.isleap(y - shift) for y in range(reference.start_year, reference.end_year + 1))
            needed = years_needed(years)
            have = found[key]
            normal = None
            if have and len(have) >= needed:
                normal = sum(have) / len(have)
                # a month that is 29 February alone is a group of leap years only: it keeps the count of one of them
                if self.aggregate == "count" and not self.by_day and key not in only_29_february:
                    normal *= weight
            self.cells[key] = _Cell(normal, len(have), needed, weight)

    def of_group(self, group: Mapping[str, Any]) -> tuple[list[tuple[int, ...]], float | None, int]:
        """Give the cells a group holds, its normal (None where one of them has none) and the years behind it."""
        used: list[tuple[int, ...]]
        if self.resolution == "annual":
            used = [()]
        elif self.by_day:
            used = [(int(group["month"]), int(group["day"]))]
        elif "month" in self.plan.by:
            used = [(int(group["month"]),)]
        else:
            used = list(self.cells)
        cells = [self.cells[key] for key in used if key in self.cells]
        if not cells or len(cells) != len(used):
            return [], None, 0
        # a 29 February among other months has leap years alone to count, which says nothing of the group's reference
        years = min(
            cell.years
            for key, cell in zip(used, cells, strict=True)
            if len(cells) == 1 or cell.normal is None or key not in self.leap_only
        )
        if any(cell.normal is None for cell in cells):
            return used, None, years
        # among other months a 29 February adds to a `sum` and a `count` in one year of four
        rare = self.leap_only if len(cells) > 1 and self.aggregate != "mean" else set()
        normals = [
            cell.normal * (cell.weight if key in rare else 1)
            for key, cell in zip(used, cells, strict=True)
            if cell.normal is not None
        ]
        if len(cells) == 1:
            normal = normals[0]
        elif self.aggregate == "mean":
            normal = sum(n * c.weight for n, c in zip(normals, cells, strict=True)) / sum(c.weight for c in cells)
        else:
            normal = sum(normals)
        return used, normal, years

    def summary(self, used: set[tuple[int, ...]]) -> dict[str, Any]:
        """Say how complete the reference of the months or days the groups hold is (`series[].reference`)."""
        reference = self.plan.reference
        assert reference is not None  # noqa: S101
        cells = [self.cells[key] for key in used]
        # a 29 February is counted against the leap years alone: it says nothing of the period unless it is all there is
        of_the_period = [self.cells[key] for key in used if key not in self.leap_only] or cells
        years = [cell.years for cell in of_the_period]
        return {
            "start_year": reference.start_year,
            "end_year": reference.end_year,
            "years_expected": reference.years,
            "years_needed": years_needed(reference.years),
            "years_used_min": min(years) if years else 0,
            "years_used_max": max(years) if years else 0,
            "complete": bool(cells) and all(cell.normal is not None for cell in cells),
        }


def _one_per_step(frame: pl.DataFrame, resolution: str) -> pl.DataFrame:
    """Give the first reading of each day, month or year of a frame of readings that have a value."""
    import polars as pl  # noqa: PLC0415

    every = {"daily": "1d", "monthly": "1mo", "annual": "1y"}[resolution]
    return (
        frame.drop_nulls("value")
        .sort("timestamp")
        .unique(subset=pl.col("timestamp").dt.truncate(every).alias("_step"), keep="first", maintain_order=True)
    )


def _normals_of(
    plan: StatisticsPlan,
    series: _SeriesIn,
    report: Mapping[str, Any] | None,
    now: dt.datetime,
) -> tuple[_Normals, SeriesStatistics]:
    """Make the normals of a series of the reference years, and the statistics of its years they were made of."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.group_statistics import reduce_series  # noqa: PLC0415

    assert plan.reference is not None  # noqa: S101
    yearly = reference_plan(plan, series.resolution)
    # one reading for each step: how many steps a month should have is then known, also where the source has two of a
    # step here and there, or few of them in all, which would leave it unknown for the whole series
    series = replace(series, frame=_one_per_step(series.frame, series.resolution))
    row = None if report is None else {**report, "expected": report["searched"]}
    stats = reduce_series(yearly, series, row, plan.reference.window(plan.year_start), now)
    aggregate = plan.aggregate[0]
    value = pl.col(aggregate)
    if aggregate == "count" and "day" not in plan.by:
        # the share of the observed days (WMO-No. 1203, 4.3.1 (d))
        value = value / pl.col("searched")
    values = (
        stats.frame.filter(
            ~pl.col("_incomplete"),
            pl.col("year").is_between(plan.reference.start_year, plan.reference.end_year),
        )
        .with_columns(value.cast(pl.Float64).alias("_value"))
        .drop_nulls("_value")
    )
    return _Normals(plan, series.resolution, values), stats


def covers_window(stations: StationsResult, window: tuple[dt.datetime, dt.datetime]) -> bool:
    """Tell whether what a request reads holds a window, so that a file need not be read once more for it.

    Not where `periods` leaves out a release the window reaches: the reference years are read from all of them.
    """
    start, end = window
    if not ((stations.start is None or stations.start <= start) and (stations.end is None or stations.end >= end)):
        return False
    # a reader that begins at a date of its own where none is given (`dwd/derived`, its monthly values in 2000)
    defaults = getattr(stations.request._values, "_default_start_dates", {})  # noqa: SLF001
    if stations.start is None and any(
        (first := defaults.get(parameter.dataset.resolution.value)) is not None and first > start
        for parameter in stations.parameters
    ):
        return False
    if not stations.request._periods_narrowed:  # noqa: SLF001
        return True
    return stations_of_window(stations, start, end).request._periods_read() <= stations.request._periods_read()  # noqa: SLF001


def stations_of_window(stations: StationsResult, start: dt.datetime, end: dt.datetime) -> StationsResult:
    """Give the same stations with another window, and the periods that window reaches (not those asked for)."""
    request = copy.copy(stations.request)
    request.start, request.end = start, end
    request._periods_narrowed = frozenset()  # noqa: SLF001
    request._periods_inferred = frozenset()  # noqa: SLF001
    request.periods = request._resolve_periods(None)  # noqa: SLF001
    return replace(stations, request=request)


def _rounded(value: float | None) -> float | None:
    """Round to the six decimals an answer keeps, with no negative zero."""
    return None if value is None else number_without_negative_zero(round(value, 6))


def compare(
    plan: StatisticsPlan,
    stats: SeriesStatistics,
    series: _SeriesIn,
    report: Mapping[str, Any] | None,
    now: dt.datetime,
) -> None:
    """Put beside each group of a series its `normal`, `anomaly`, `percent_of_normal` and `reference_years`.

    `series` are the readings of the reference years. An `anomaly` (the group's value less the normal, in the unit of
    the values: a difference, so never moved by the zero of a temperature scale) and a percent are only those of a
    group that is `complete`; a percent is only that of a `sum` whose normal is above zero.
    """
    import polars as pl  # noqa: PLC0415

    normals, _ = _normals_of(plan, series, report, now)
    aggregate = plan.aggregate[0]
    used: set[tuple[int, ...]] = set()
    column: dict[str, list[Any]] = {"normal": [], "anomaly": [], "percent_of_normal": [], "reference_years": []}
    for group in stats.frame.iter_rows(named=True):
        keys, normal, years = normals.of_group(group)
        used.update(keys)
        value = group[aggregate]
        comparable = normal is not None and value is not None and not group["_incomplete"]
        column["normal"].append(_rounded(normal))
        column["anomaly"].append(_rounded(value - normal) if comparable else None)
        # a share of a temperature depends on the zero of its scale and says nothing
        share = comparable and normal > 0 and series.meta.unit_type != "temperature"
        column["percent_of_normal"].append(_rounded(100 * value / normal) if share else None)
        column["reference_years"].append(years)
    stats.without_normal = column["normal"].count(None)
    stats.reference = normals.summary(used)
    if aggregate != "sum":
        del column["percent_of_normal"]
    frame = stats.frame.with_columns(
        pl.Series(name, data, dtype=pl.Int64 if name == "reference_years" else pl.Float64)
        for name, data in column.items()
    )
    # the columns of the reference follow the aggregate they are of
    rest = [name for name in frame.columns if name not in column]
    at = rest.index(aggregate) + 1
    stats.frame = frame.select(*rest[:at], *column, *rest[at:])


def normals_series(
    plan: StatisticsPlan,
    series: _SeriesIn,
    report: Mapping[str, Any] | None,
    now: dt.datetime,
) -> SeriesStatistics:
    """Give a series whose groups are the normals alone: one for each month, day, or the whole year."""
    import polars as pl  # noqa: PLC0415

    normals, stats = _normals_of(plan, series, report, now)
    if not plan.by:
        groups: list[dict[str, Any]] = [{}]
    else:
        groups = [dict(zip(plan.by, key, strict=False)) for key in normals.cells]
    used: set[tuple[int, ...]] = set()
    column: dict[str, list[Any]] = {"normal": [], "reference_years": []}
    for group in groups:
        keys, normal, years = normals.of_group(group)
        used.update(keys)
        column["normal"].append(_rounded(normal))
        column["reference_years"].append(years)
    frame = pl.DataFrame(
        {
            **{name: [group[name] for group in groups] for name in plan.by},
            **column,
            "_incomplete": [False] * len(groups),
        },
        schema={
            **dict.fromkeys(plan.by, pl.Int8),
            "normal": pl.Float64,
            "reference_years": pl.Int64,
            "_incomplete": pl.Boolean,
        },
    )
    return replace(
        stats,
        # what the report of the readings says was expected, not what `_normals_of` told the counting
        expected=None if report is None else report["expected"],
        frame=frame,
        over_groups={},
        groups=frame.height,
        matched=frame.height,
        not_listed=0,
        incomplete=0,
        incomplete_empty=0,
        largest_gap=None,
        gap_over_limit=False,
        unknown_completeness=False,
        reference=normals.summary(used),
        without_normal=column["normal"].count(None),
    )


def incomplete_message(plan: StatisticsPlan) -> str:
    """Write the warning about groups that have no normal, `{count}` and `{where}` left for the sum over stations."""
    reference = plan.reference
    assert reference is not None  # noqa: S101
    thresholds = (
        "as many as `max_missing` allows, which the months of a group that has several share"
        if _parts_of_months(plan)
        else "none for a `sum`"
        if plan.aggregate[0] == "sum"
        else f"at most {MONTH_MISSING} days, and {MONTH_MISSING_RUN} in a row"
    )
    missing = "`normal`" if plan.normals else "`normal` and no `anomaly`"
    return (
        f"{{count}} groups have no {missing}{{where}}: a normal needs a value in at least "
        f"{years_needed(reference.years)} of the {reference.years} years {reference.text()} for every month, day or "
        f"year the group holds (80 %, WMO-No. 1203), and a month of a year counts only if it lacks {thresholds} "
        "(daily values). `reference_years` and `series[].reference` say how many years there are; another "
        "`reference` period may have enough."
    )
