# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Count, average, add up and take the extremes of a station's values per year, month, day or hour (GH-4412).

A model that is asked how many frost days a year Potsdam has, or which winter was the coldest, cannot read 130 years of
daily values and count them: an answer holds 40,000 characters. `statistics` does it on the server, from what the
reader of the values reads, one station at a time, and says per group how many values were searched and how many were
expected, so that an answer says where it rests on a gap.

Options (the grammar is that of `values`, `model/option_grammar.py`):

- `aggregate`: one to five of `count mean sum min max earliest latest longest_run median`, or a percentile `p1` to
  `p99` (linear between the two nearest values, WMO-No. 1203, 4.5), joined by `,`
- `by`: the groups besides the series, any of `year month day hour`, each once; none is one group per series
- `window`: `sum:3d`, `mean:7d`: each value is read through a moving window before anything else; a window is dated
  by its last step, has no value where a step has none or several readings, and is what all below counts
- `filter`: `year month day hour` say which values are looked at, `value` which of them count
- `year_start`: the month a `year` begins (1 to 12); the year is named by the year it ends in (winter 2023/24 is 2024)
- `max_missing` and `max_missing_run`: how many missing values a group may have, in all and in a row, and still be
  complete (and get a `mean`, a `sum` and percentiles); a group with no value at all is never complete
- `having`: conditions on the results (the aggregates asked for, `searched`, `expected`, `complete`)
- `sort`: the order of the groups (the aggregates, the columns of `by`, `station_id`, `searched`, `expected`)
- `first`: the first N groups of the `sort` order, exactly N: how many more tie is a warning
- `per`: over what `first` counts: `station` (each series) or `none` (all stations of one parameter)
- `max_rows`: the most groups of the whole answer, the last step
- `reference`: two years, `1991/2020`: each group gets the `normal` of those years, its `anomaly` and, for a `sum`,
  `percent_of_normal` (`model/reference.py` has the rules)
- `normals`: the normals of the `reference` alone, without years
- `trend`: per series, and with `month` in `by` per calendar month, the slope of each aggregate over the years and
  its test (`model/trend.py` has the method)

The order is fixed: `window`, `filter` (the time conditions, then the value conditions), the groups, the aggregates,
completeness, `having`, `sort`, `first`, `max_rows`. A group that is not over yet is incomplete: its `mean`, `sum` and
percentiles are null unless `max_missing` allows the gap, and its `count`, `min`, `max`, `earliest`, `latest` and
`longest_run` are of the values there are, with `complete` false and a warning. Time conditions say which values are
looked at, value conditions which of them count: a group with values and no match has a `count` of 0 and a `sum` of 0,
a group with no value at all has nothing (null) and is incomplete, whatever `max_missing` is. Series are never merged.

`parse_statistics` reads and checks the options before a station is read; `StatisticsRun` is what the walk of
`TimeseriesValues` feeds one station at a time (the frames of a station are let go as its groups are made), and
`StatisticsResult` is what comes out. The rules of completeness are written in `docs/usage/restapi/statistics.md`
("Statistics"); this module is the one place that implements them.

The module imports no polars until a frame is reduced, so that the command line can parse a text for `--help` and a
usage error without its cost.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
import logging
import re
import sys
import zoneinfo
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Final

from wetterdienst.exceptions import RequestError
from wetterdienst.model import reference as reference_period
from wetterdienst.model import trend as trend_method
from wetterdienst.model.option_grammar import (
    MAX_FILTER_LENGTH,
    MAX_FIRST,
    MAX_MAX_ROWS,
    Condition,
    RowSelectionError,
    RowSelectionRefusedError,
    SortKey,
    _refusal,
    _Scanner,
    parse_columns,
    parse_conditions,
)
from wetterdienst.model.option_grammar import (
    _read_count as read_count,
)
from wetterdienst.model.row_selection import RESERVED_WORDS, ParameterNames, _name_like
from wetterdienst.model.series_report import first_step, latest_complete, window_steps
from wetterdienst.model.unit import Unit
from wetterdienst.util.datetime import localize, wall_clock
from wetterdienst.util.polars_util import number_without_negative_zero, without_negative_zero
from wetterdienst.util.response_warnings import (
    ANSWER_TRUNCATED,  # noqa: F401
    ROWS_CAPPED,
    ResponseWarning,
    count_response_warning,
    recorded_warnings,
    warn_response,
    warnings_of,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    import polars as pl

    from wetterdienst.model.metadata import ParameterModel
    from wetterdienst.model.result import StationsResult

log = logging.getLogger(__name__)

#: what a group can be asked for, in the order an answer writes it
AGGREGATES: Final = ("count", "mean", "sum", "min", "max", "earliest", "latest", "longest_run", "median")
#: beside them a percentile, `p1` to `p99`, which is named by its number and so not listed one by one
_PERCENTILE: Final = re.compile(r"p([1-9][0-9]?)")
_PERCENTILE_NAMES: Final = tuple(f"p{n}" for n in range(1, 100))
#: the aggregates that name the date of the value they hold, `min_at` and so on
DATED: Final = ("min", "max", "earliest", "latest", "longest_run")
#: the calendar columns a group is made of, from the coarsest to the finest
CALENDAR: Final = ("year", "month", "day", "hour")
#: how fine a calendar column is
_FINENESS: Final = {"year": 0, "month": 1, "day": 2, "hour": 3}
#: the finest calendar column a resolution has; a resolution not listed has all
_FINEST: Final = {"annual": "year", "monthly": "month", "daily": "day"}
#: at most this many aggregates in a request
MAX_AGGREGATES: Final = 5
#: the largest `max_missing`: more than a year of 10-minute readings is no gap to allow
MAX_MISSING: Final = 10_000
#: the most steps of a resolution one series is counted over to say how many values a group should have: a window of
#: more than 170 years of hours is no window of values (an answer of 50,000 groups needs none of them)
MAX_CELLS: Final = 1_500_000
#: the groups a `per=none` choice lets pile up before it drops the candidates that cannot be among the first N
COMPACT_GROUPS: Final = 50_000
#: the words of the options that are kept for a later version, so that no column or aggregate takes their names
RESERVED_BY: Final = ("decade", "season", "week", "quarter")
#: the names of UTC, whose calendar is the one without a `timezone`, so that a value of any resolution takes them
_UTC_NAMES: Final = frozenset(
    {"UTC", "Etc/UTC", "UCT", "Etc/UCT", "Universal", "Etc/Universal", "Zulu", "Etc/Zulu", "GMT", "Etc/GMT"}
)
#: names a system's zone database lists which are no time zone a caller can mean
_NO_ZONE_NAMES: Final = frozenset({"Factory", "localtime", "posixrules"})
RESERVED_AGGREGATES: Final = ("window", "std", "var")
#: `window`: a function, a length and its unit, `sum:3d`; the longest is a leap year
_WINDOW: Final = re.compile(r"(sum|mean):([0-9]{1,5})(d|h)")
_WINDOW_HOURS: Final = {"d": 24, "h": 1}
MAX_WINDOW_HOURS: Final = 366 * 24
_WINDOW_EXAMPLE = "Example: window=sum:3d (totals of 3 days), window=mean:7d, window=sum:6h"

_AGGREGATE_EXAMPLE = "Example: aggregate=count or aggregate=mean,max"
_BY_EXAMPLE = "Example: by=year (a group a year), by=year,month, by=month (every January together)"
_FILTER_EXAMPLE = "Example: filter=value<0 or filter=month=12|1|2,value>=25"
_HAVING_EXAMPLE = "Example: having=count>=100 or having=searched<360"
_SORT_EXAMPLE = "Example: sort=-count (the highest first), sort=mean, sort=year"

#: the groups one `max_rows`-less answer may hold, for a caller of the library (REST and the tools hold their own)
_STEP: Final = {
    "1_minute": 1,
    "5_minutes": 5,
    "6_minutes": 6,
    "10_minutes": 10,
    "15_minutes": 15,
}
_INTERVAL: Final = {"hourly": "1h", "6_hours": "6h", "daily": "1d", "monthly": "1mo", "annual": "1y"}

#: a total over a window of its own (`precipitation_amount_last_3h`): its rows overlap, so a sum counts the same rain
#: several times. The total of the water year is the same, a running total whose every row holds the rows before it
_WINDOW_NAME = re.compile(r"(_last_(\d+)h|_multiday|_since_last|_water_year)")
#: unit types that have no magnitude to take the mean or an extreme of: a direction, a weather code
_NO_STATISTIC_TYPES: Final = frozenset({"angle", "significant_weather"})
#: the hours one reading of a resolution stands for, to tell a window of its own that overlaps its neighbours
_RESOLUTION_HOURS: Final = {
    "1_minute": 1 / 60,
    "5_minutes": 5 / 60,
    "6_minutes": 6 / 60,
    "10_minutes": 10 / 60,
    "15_minutes": 15 / 60,
    "hourly": 1,
    "6_hours": 6,
    "daily": 24,
    "monthly": 24 * 28,
    "annual": 24 * 365,
}
#: what a sum is for: amounts, durations, energies and counts
_SUMMABLE: Final = frozenset({"sum", "count", "occurrence"})

#: the codes of the warnings of an answer of `statistics`
INCOMPLETE_GROUPS = "incomplete-groups"
TREND_NOT_HOMOGENISED = "trend-not-homogenised"
TREND_NOT_HOMOGENISED_MESSAGE = (
    "A trend of one station's readings can come from the station, not the climate: stations are moved and re-equipped "
    "and their surroundings change, and nothing is homogenised here. See `history` (where the network has it)."
)
TREND_UNAVAILABLE = "trend-unavailable"
TREND_UNAVAILABLE_MESSAGE = (
    f"{{count}} trend(s) have no slope{{where}}: a trend needs at least {trend_method.MIN_YEARS} years with a value "
    f"(a complete group), and {trend_method.MIN_SHARE:.0%} of the years from the first to the last of them. "
    "`n` and `missing_years` say what there is; widen `timestamp`, or narrow it to years without the long gap."
)
TREND_AUTOCORRELATED = "trend-autocorrelated"
TREND_AUTOCORRELATED_MESSAGE = (
    "{count} trend(s) are of years that follow one another closely{where} (`lag1`, the correlation of a year with the "
    "next once the slope is taken off, is large). `p_value` takes the years to be independent and is not corrected: "
    "it is smaller than it should be, so a trend is called by chance more often than it says."
)
TREND_ZERO_SLOPE = "trend-zero-slope"
TREND_ZERO_SLOPE_MESSAGE = (
    "{count} trend(s) have a slope of 0{where}: usually because most years have the same number, often none, so that "
    "the slope is 0 although the years may differ in how often it happens. Look at `p_value` and at the groups."
)
GAPS_ALLOWED = "gaps-allowed"


def incomplete_groups_message(
    total: int,
    shown: int,
    maximum: int,
    aggregate: Sequence[str] = ("mean", "sum"),
    gap: int | None = None,
    *,
    over_limit: bool = False,
    empty: int = 0,
    run: int | None = None,
) -> str:
    """Write the warning about groups with fewer values than expected, for `total` of them, `shown` in the answer.

    `{count}` and `{where}` are left for the sum over the series and the stations that have one. Of `mean`, `sum` and
    the percentiles only those of `aggregate` are named (GH-4613), with the same words for every format: a null of the
    JSON is an empty cell of the compact text. With neither, there is no such clause. `gap` is the most values an
    incomplete group with values lacks among those `max_missing` can take (at most `MAX_MISSING`; always more than
    `maximum`, or the group would be complete), `over_limit` whether another lacks more than that. With a `gap` the
    clause says what to pass: the `max_missing` that gives those groups their `mean`, `sum` and percentiles
    (GH-4611), and that the
    others keep none. With only groups over the limit no `max_missing` helps and it says so, naming what does. With
    neither (the groups have no value at all) it names nothing to pass.

    The rest names only those of `count`, `min`, `max`, `earliest`, `latest` and `longest_run` that
    `aggregate` asked for,
    then says that `complete` is false and where to read how many are lacking. `empty` is how many of the `total` have
    no value at all: such a group has none of the aggregates asked for whatever `max_missing` is. Among others (some
    have values) the text says so after the rest. Where every group counted has none (`empty == total`) nothing is "of
    the values there are" and `max_missing` gives nothing, so the text says that alone, in place of the `mean` and
    `sum` clause and the names of the rest.
    """
    one = total == 1
    owner, they = ("its", "it") if one else ("their", "they")
    asked = _statistics_of(aggregate)
    all_empty = empty > 0 and empty >= total
    clause = ""
    if all_empty:
        clause = (
            f"{they} {'has' if one else 'have'} no value, so none of the aggregates asked for has a value (null in "
            "JSON, an empty cell in the compact text), whatever `max_missing` is; "
        )
    elif asked:
        names = _listed(asked)
        clause = (
            f"{owner} {names} {'have' if len(asked) > 1 else 'has'} no value (null in JSON, an empty cell in the "
            "compact text)"
        )
        beyond = (
            f"; groups that lack more than {MAX_MISSING:,} values keep none whatever the limits are, so ask for "
            "fewer values with a narrower `by` or a shorter window"
        )
        if run is not None:
            # no number to pass: a group may be incomplete for either limit, and the two were chosen together
            clause += (
                f" where {'it lacks' if one else 'they lack'} more than `max_missing` ({maximum}) values in all or "
                f"more than `max_missing_run` ({run}) in a row (`missing_run` says how long the longest run is)"
            )
            clause += beyond if over_limit else ""
        elif gap is not None:
            # "it" for one group and one aggregate, "them" for more
            them = "it" if one and len(asked) == 1 else "them"
            clause += f" because `max_missing` is {maximum}; pass `max_missing={gap}` to have {them} over the values "
            clause += "there are"
            if over_limit:
                clause += f"; groups that lack more than {MAX_MISSING:,} values keep none whatever `max_missing` is"
        elif over_limit:
            # a group with no value lacks nothing it could be given: with some in the count, only the others are meant
            who = "those with values" if empty else they
            clause += (
                f"; {who} {'lacks' if one else 'lack'} more than {MAX_MISSING:,} values, which no `max_missing` "
                "allows, so ask for fewer values with a narrower `by` or a shorter window"
            )
        clause += "; "
    beside = "beside it" if one else "beside them"
    others = [f"`{name}`" for name in ("count", "min", "max", "earliest", "latest", "longest_run") if name in aggregate]
    parts = []
    if others and not all_empty:
        listed = others[0] if len(others) == 1 else ", ".join(others[:-1]) + " and " + others[-1]
        parts.append(f"{owner} {listed} {'is' if len(others) == 1 else 'are'} of the values there are")
    counts = "`searched` and `expected`" if run is None else "`searched`, `expected` and `missing_run`"
    parts += ["`complete` is false", f"{counts} {beside} say how many"]
    tail = ", ".join(parts[:-1]) + ", and " + parts[-1]
    if empty and not all_empty:
        tail += "; a group with no value has none of the aggregates asked for, whatever `max_missing` is"
    tail += "."
    if one:
        head = "{count} group has fewer values than expected{where} (" + (
            "it is in this answer" if shown else "it is not in this answer"
        )
    else:
        head = f"{{count}} groups have fewer values than expected{{where}} ({shown:,} of them in this answer"
    return f"{head}): {clause}{tail}"


def _of_windows(plan: StatisticsPlan) -> str:
    """Say, for a warning about missing values, that with `window` the values counted are windows."""
    if plan.window is None:
        return ""
    return " With `window`, the values counted here are windows: one missing reading leaves several without one."


def _unknown_message(plan: StatisticsPlan) -> str:
    """Write the warning about series whose groups have no `expected`."""
    message = COMPLETENESS_UNKNOWN_MESSAGE
    if "longest_run" in plan.aggregate:
        message += (
            " `longest_run` is null where the steps of a group are not counted: which values follow one another is not "
            "known there."
        )
    if plan.window is not None:
        message += " A window needs a value at every step of the resolution: where a source is coarser, there is none."
    return message


def quantile_of(aggregate: str) -> float | None:
    """Give the quantile an aggregate asks for, `median` 0.5 and `p90` 0.9, or None where it asks for none."""
    if aggregate == "median":
        return 0.5
    found = _PERCENTILE.fullmatch(aggregate)
    return int(found.group(1)) / 100 if found else None


def _is_statistic(aggregate: str) -> bool:
    """Tell the aggregates that stand for all values of a group, which an incomplete group has none of."""
    return aggregate in ("mean", "sum") or quantile_of(aggregate) is not None


def _statistics_of(aggregate: Sequence[str]) -> list[str]:
    """Give the aggregates an incomplete group has none of, quoted: `mean`, `sum`, then the percentiles as asked."""
    asked = [name for name in ("mean", "sum") if name in aggregate]
    return [f"`{name}`" for name in (*asked, *(name for name in aggregate if quantile_of(name) is not None))]


def _listed(names: Sequence[str]) -> str:
    """Join names as a sentence does: `a`, `b` and `c`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _values_text(count: int) -> str:
    """Write a number of values, with the noun in its number: `1 value`, `37 values`."""
    return f"{count:,} value{'' if count == 1 else 's'}"


def gaps_allowed_message(groups: int, most: int, lacking: int, plan: StatisticsPlan) -> str:
    """Write the warning about groups that lack values and are in the answer because `max_missing` allows it.

    `groups` of them, `most` the values the worst lacks, `lacking` what all lack. Never called for none. What the
    caller can do depends on what was asked: a `mean`, a `sum` or a percentile is of the values there are and is kept
    by raising `max_missing` no further than a gap accepted, while `count`, `min`, `max`, `earliest`, `latest` and
    `longest_run` do not depend on `max_missing` at all: only `complete` does, and `having=complete` with `max_missing`
    0 ranks the full groups alone.
    """
    verb = "ranked" if plan.sort else "in the answer"
    if plan.trend:
        # the trends are of every complete group, also of those that are no rows
        verb = "taken as complete"
    one = groups == 1
    run = plan.max_missing_run
    statistics = _statistics_of(plan.aggregate)
    means = bool(statistics)
    # `mean` and `sum` are named together, whichever of the two was asked; percentiles by their own names
    if means and all(name in ("`mean`", "`sum`") for name in statistics):
        statistics = ["`mean`", "`sum`"]
    if one:
        head = f"1 group lacks {_values_text(most)}"
        owner, says = "its", "beside it"
    else:
        head = f"{groups:,} groups lack up to {_values_text(most)} ({lacking:,} in all)"
        owner, says = "their", "beside them"
    are = "are" if len(statistics) > 1 else "is"
    leading = f"{owner} {_listed(statistics)} {are} of the values there are, and " if means else ""
    zero = "`max_missing` 0" if run is None else "`max_missing` 0 and no `max_missing_run`"
    advice = (
        f"Keep {zero.replace(' 0', ' at 0')} to rank only groups that have every value."
        if means
        else f"To rank only groups that have every value, use `having=complete` with {zero}."
    )
    if "longest_run" in plan.aggregate:
        leading += "a `longest_run` can be longer than told, since a missing value ends a run; "
    limits = f"`max_missing` is {plan.max_missing}"
    allowed = "no more than `max_missing` lack"
    if run is not None:
        limits += f" and `max_missing_run` {run}"
        allowed += ", no more than `max_missing_run` in a row"
    return (
        f"{head} and {'is' if one else 'are'} {verb} because {limits}: {leading}"
        f"`complete` is true, which says {allowed} (`searched` and `expected` {says} say how "
        f"many). {advice.replace('to rank only', 'to take only') if plan.trend else advice}"
    )


_IN_ANSWER = re.compile(r"\((?:[\d,]+ of them in this answer|it is in this answer|it is not in this answer)\)")


def restate_incomplete(message: str, shown: int) -> str:
    """Say in the warning about incomplete groups how many of them an answer that was cut afterwards still holds."""
    if message.startswith("1 group has"):
        text = "it is in this answer" if shown else "it is not in this answer"
    else:
        text = f"{shown:,} of them in this answer"
    return _IN_ANSWER.sub(f"({text})", message)


NO_VALUES_IN_GROUPS = "no-values-in-groups"
NO_VALUES_IN_GROUPS_MESSAGE = (
    "{count} groups lie before the first or after the last value of their series and are not listed{where}; "
    "the search totals (`groups`) count them."
)
COMPLETENESS_UNKNOWN = "completeness-unknown"
COMPLETENESS_UNKNOWN_MESSAGE = (
    "How many values a group should have is not known for {count} series{where} (a forecast, a resolution without a "
    "fixed step, a series whose step is coarser than its resolution, with `timezone` readings stamped between the "
    "steps, or a step at an edge of `timestamp` whose value it may or may not hold): their groups count as complete, "
    "but for one that surely lacks more values than allowed."
)
TIES_NOT_SHOWN = "ties-not-shown"
SOURCE_FLAGS_UNKNOWN = "source-flags-unknown"


class GroupsOverLimitError(RequestError):
    """The groups held so far are more than the reader may hold, and nothing a later station reads can take them back.

    Raised by the walk of `statistics` when its caller set a limit (the REST API does, to the limit of an answer) and
    the groups kept from the stations read are more than that. `groups` is how many were held so far, `maximum` the
    limit.
    """

    code = "groups-over-limit"

    def __init__(self, groups: int, maximum: int) -> None:
        """Name the groups held so far and the limit."""
        self.groups = groups
        self.maximum = maximum
        super().__init__(
            f"{groups:,} groups so far, more than the {maximum:,} that may be held. "
            "Drop a column of `by`, or add `having` or `first`."
        )

    def __reduce__(self) -> tuple[type[GroupsOverLimitError], tuple[int, int]]:
        """Rebuild the error from its two numbers, as it is built (an error is pickled across processes)."""
        return type(self), (self.groups, self.maximum)


# ----------------------------------------------------------------------------------------------------------------
# the options
# ----------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    """A moving window: the sum or the mean of the readings of so many days or hours, read at every step."""

    function: str
    length: int
    unit: str

    @property
    def minutes(self) -> int:
        """The length of the window in minutes."""
        return self.length * _WINDOW_HOURS[self.unit] * 60

    def text(self) -> str:
        """Write the window as the option does."""
        return f"{self.function}:{self.length}{self.unit}"


@dataclass(frozen=True)
class StatisticsPlan:
    """What the options of a request say, read and checked: immutable, holds no frame and knows no series."""

    aggregate: tuple[str, ...]
    by: tuple[str, ...] = ()
    #: the conditions of `filter` in the order they were written
    conditions: tuple[Condition, ...] = ()
    having: tuple[Condition, ...] = ()
    sort: tuple[SortKey, ...] = ()
    first: int | None = None
    per: str = "station"
    year_start: int = 1
    max_missing: int = 0
    #: the longest run of missing values a complete group may have; None: no limit of its own
    max_missing_run: int | None = None
    max_rows: int | None = None
    #: the moving window the values are read through before anything else; None: the readings themselves
    window: Window | None = None
    #: the time zone whose calendar `filter`, `by` and `year_start` follow, as asked; None: UTC
    timezone: str | None = None
    #: the reference period whose normals the groups are compared with; None: none
    reference: reference_period.Reference | None = None
    #: whether the answer is the normals of `reference` alone, without years
    normals: bool = False
    #: whether each series gets the trend of its aggregates over the years
    trend: bool = False

    @property
    def zone(self) -> str | None:
        """The time zone to convert into for the calendar, None where it is that of UTC."""
        return None if self.timezone is None or self.timezone in _UTC_NAMES else self.timezone

    @property
    def time_conditions(self) -> tuple[Condition, ...]:
        """The conditions on `year`, `month`, `day` and `hour`: which values are looked at."""
        return tuple(c for c in self.conditions if c.column != "value")

    @property
    def value_conditions(self) -> tuple[Condition, ...]:
        """The conditions on `value`: which of the values looked at count."""
        return tuple(c for c in self.conditions if c.column == "value")

    @property
    def per_station(self) -> bool:
        """Whether `first` counts in each series: it does unless `per=none`."""
        return self.per == "station"

    def bound(self, names: ParameterNames) -> StatisticsPlan:
        """Settle the names of parameters a `filter` was written with, now that the request's parameters are known.

        The name of the one parameter of the request is `value`; any other name is refused with what to write.
        """
        named = [c for c in self.conditions if c.column not in ("value", *CALENDAR)]
        if not named:
            return self
        from wetterdienst.metadata.parameter_table import PARAMETERS  # noqa: PLC0415

        columns = {column for hits in names.lookup.values() for _, column in hits}
        conditions = []
        for condition in self.conditions:
            if condition.column in ("value", *CALENDAR):
                conditions.append(condition)
                continue
            if len(columns) == 1 and condition.column in names.lookup:
                conditions.append(replace(condition, column="value"))
                continue
            if condition.column in names.lookup:
                # a name of the request is no typo: it is only that two parameters cannot both be `value`
                hint = (
                    f"`{condition.column}` is a parameter of this request, but a parameter's name is a column of "
                    "`statistics` only where the request has that one parameter: ask for it alone and write `value`."
                )
            elif condition.column in PARAMETERS:
                # another quantity of the library, not a misspelling: no name is suggested for it
                hint = (
                    f"`{condition.column}` is not a parameter of this request, and a parameter's name is a column of "
                    "`statistics` only where the request has that one parameter: write `value`, with one parameter in "
                    "`parameters`."
                )
            else:
                close = names.close_to(condition.column)
                hint = (f"did you mean {' or '.join(close)}? " if close else "") + (
                    "A parameter's name is no column of `statistics` unless the request has that one parameter: "
                    "write `value`, with one parameter in `parameters`."
                )
            raise _refusal(
                "filter",
                f"`{condition.column}` is no column of this option",
                found=repr(condition.column),
                expected="one of value, year, month, day, hour",
                hint=hint,
            )
        return replace(self, conditions=tuple(conditions))

    def echo(self) -> dict[str, Any]:
        """Give the options as the parser read them, the way a report names them."""
        return {
            "aggregate": list(self.aggregate),
            "filter": ",".join(c.text() for c in self.conditions) or None,
            "by": list(self.by),
            "per": self.per,
            "having": ",".join(c.text() for c in self.having) or None,
            "sort": ",".join(k.text() for k in self.sort) or None,
            "first": self.first,
            "year_start": self.year_start,
            "max_missing": self.max_missing,
            "max_missing_run": self.max_missing_run,
            "max_rows": self.max_rows,
            "window": self.window.text() if self.window else None,
            "timezone": self.timezone,
            "reference": self.reference.text() if self.reference else None,
            "normals": self.normals,
            "trend": self.trend,
        }


def _unknown(
    scanner: _Scanner,
    word: str,
    allowed: Sequence[str],
    *,
    start: int,
    example: str,
    hints: Mapping[str, str] | None = None,
) -> RowSelectionError:
    """Build the refusal of a word that is none of the columns of the option, with what to write instead."""
    hint = (hints or {}).get(word.lower())
    text = f"{hint}. {example}" if hint else example
    return scanner.fail(
        (f"`{word}` is not {'an aggregate' if scanner.option == 'aggregate' else 'a column'} of this option")
        if word
        else "no column",
        expected=f"one of {', '.join(allowed)}",
        hint=text,
        at=start,
        found=repr(word[:40]) if word else None,
    )


def _resolver(
    allowed: Sequence[str], example: str, hints: Mapping[str, str] | None = None
) -> Callable[[_Scanner, str, int], str]:
    """Give the function that refuses a word that is none of `allowed`, for the grammar to call."""

    def resolve(scanner: _Scanner, word: str, start: int) -> str:
        raise _unknown(scanner, word, allowed, start=start, example=example, hints=hints)

    return resolve


_TRUTH: Final = {"true": "1", "yes": "1", "false": "0", "no": "0"}


def _bare_complete(text: str) -> str:
    """Read `complete` as a condition of `having`: alone it is `complete=1`; `true`, `yes`, `false`, `no` are 1, 0.

    A word that is neither a number nor one of them is refused here, saying what the flag takes: it is no quantity, so
    the grammar's "write the number alone, in the unit of the values" would send the caller the wrong way. A text over
    the length the grammar allows is left to it to refuse, and nothing here scans it: plain string operations only.
    """
    if len(text) > MAX_FILTER_LENGTH:
        return text
    parts = []
    offset = 0
    for part in text.split(","):
        parts.append(_complete_condition(part, offset))
        offset += len(part) + 1
    return ",".join(parts)


def _complete_condition(part: str, offset: int) -> str:
    """Read one comma-separated part of `having` as the condition on `complete` it may be, else leave it as it is."""
    stripped = part.strip()
    if stripped.lower() == "complete":
        return "complete=1"
    name, equals, rest = part.partition("=")
    operator = "!=" if name.rstrip().endswith("!") else "="
    if not equals or name.strip().lower().removesuffix("!").strip() != "complete" or not rest.strip():
        return part
    values = []
    inside = 0
    start = len(name) + 1 + (len(rest) - len(rest.lstrip()))
    for value in rest.strip().split("|"):
        token = value.strip().lower()
        if token not in _TRUTH and not _is_number(token):
            raise RowSelectionError(
                "having",
                "`complete` is a flag, not a quantity",
                position=offset + start + inside + len(value) - len(value.lstrip()) + 1,
                found=repr(value.strip()),
                expected="1, 0, true, yes, false or no",
                hint="`complete` alone keeps the complete groups: having=complete, or having=complete=false",
            )
        values.append(_TRUTH.get(token, value))
        inside += len(value) + 1
    return f"complete{operator}{'|'.join(values)}"


def _is_number(token: str) -> bool:
    """Say whether a token is a number the grammar reads: digits, a point, a sign, an exponent (a long one is none)."""
    if not token or len(token) > 40 or not set(token) <= set("0123456789.-+eE"):
        return False
    try:
        float(token)
    except ValueError:
        return False
    return not token.startswith(("+", "."))


def _filter_resolver() -> Callable[[_Scanner, str, int], str]:
    """Give what reads a word of `filter` that is no column: the name of a parameter, held until the request is known.

    A name is accepted as written (in lower case) where it can be one, as `values` accepts it, and
    `StatisticsPlan.bound` turns it into `value` where the request has that one parameter only, and refuses it where
    it has not.
    """
    columns = ("value", *CALENDAR)

    def resolve(scanner: _Scanner, word: str, start: int) -> str:
        lower = word.lower()
        if lower in RESERVED_WORDS or not _name_like(word):
            raise _unknown(scanner, word, columns, start=start, example=_FILTER_EXAMPLE, hints=_filter_hints())
        return lower

    return resolve


def _later(words: Iterable[str], what: str) -> dict[str, str]:
    """Say of words that are kept for a later version that they are not available yet."""
    return {word: f"`{word}` is {what} that is not available in this version" for word in words}


def parse_statistics(  # noqa: C901, PLR0915
    aggregate: str | Sequence[str] | None,
    *,
    by: str | Sequence[str] | None = None,
    filter: str | None = None,  # noqa: A002
    year_start: int | str | None = None,
    max_missing: int | str | None = None,
    max_missing_run: int | str | None = None,
    having: str | None = None,
    sort: str | None = None,
    first: int | str | None = None,
    per: str | None = None,
    max_rows: int | str | None = None,
    window: str | None = None,
    timezone: str | None = None,
    reference: str | None = None,
    normals: bool | None = None,
    trend: bool | None = None,
) -> StatisticsPlan:
    """Read the options of a request for statistics into a `StatisticsPlan`, or raise `RowSelectionError`.

    The texts are checked in full, and the options against each other (`first` needs `sort`, `year_start` needs a
    `year` in `by`, `per` needs `first`), before any station is read: the series
    of the request are checked against the aggregates asked as the first one is read (`refuse_for`).

    Raises:
        RowSelectionError: a text that cannot be read, or a combination that has no meaning.

    """
    names = _read_names("aggregate", aggregate)
    if not names:
        raise _refusal(
            "aggregate",
            "no aggregate is given",
            hint=f"{_AGGREGATE_EXAMPLE}. One to five of {_or((*AGGREGATES, 'p1..p99'))}",
        )
    # the percentiles asked for are allowed beside the listed names; a refusal names them as one, `p1` to `p99`
    words = (word.strip().lower() for word in ",".join(names).split(","))
    allowed = (*AGGREGATES, *(word for word in words if _PERCENTILE.fullmatch(word)))
    aggregates = tuple(
        key.column
        for key in parse_columns(
            "aggregate",
            ",".join(names),
            allowed,
            _AGGREGATE_EXAMPLE,
            _resolver((*AGGREGATES, "p1..p99"), _AGGREGATE_EXAMPLE, _aggregate_hints()),
            signed=False,
        )
    )
    if len(aggregates) > MAX_AGGREGATES:
        raise _refusal(
            "aggregate",
            f"{len(aggregates)} aggregates, more than the {MAX_AGGREGATES} allowed",
            hint="ask for the others in a second request",
        )
    by_names = _read_names("by", by)
    columns = (
        tuple(
            key.column
            for key in parse_columns(
                "by",
                ",".join(by_names),
                CALENDAR,
                _BY_EXAMPLE,
                _resolver(CALENDAR, _BY_EXAMPLE, _by_hints()),
                signed=False,
            )
        )
        if by_names
        else ()
    )
    # the order of a series' columns is the calendar's, whatever order they were written in
    columns = tuple(column for column in CALENDAR if column in columns)

    conditions: tuple[Condition, ...] = ()
    if filter not in (None, ""):
        conditions = parse_conditions(
            "filter",
            str(filter),
            ("value", *CALENDAR),
            _FILTER_EXAMPLE,
            _filter_resolver(),
        )

    if "longest_run" in aggregates and all(c.column in CALENDAR for c in conditions):
        raise _refusal(
            "filter",
            "`longest_run` is the longest run of values that meet a condition, and `filter` has none on `value`",
            hint="say what a run is made of: filter=value<1 (dry days of precipitation), filter=value<0 (frost days)",
        )

    period = reference_period.parse_reference(reference, _read_whole("year_start", year_start, 1, 12, default=1))
    alone = bool(normals)
    # the columns of the groups besides the calendar: the aggregates and counts, or the normals alone
    if alone:
        having_columns: tuple[str, ...] = ("normal", "reference_years")
    else:
        compared = ("normal", "anomaly", "reference_years") if period else ()
        if period and aggregates == ("sum",):
            compared = (*compared, "percent_of_normal")
        having_columns = (*aggregates, *compared, "searched", "expected", "complete")
    having_conditions: tuple[Condition, ...] = ()
    if having not in (None, ""):
        having_conditions = parse_conditions(
            "having",
            _bare_complete(str(having)),
            having_columns,
            _HAVING_EXAMPLE,
            _resolver(having_columns, _HAVING_EXAMPLE, _having_hints(aggregates)),
        )
    sort_columns = (*having_columns, *CALENDAR, "station_id")
    keys: tuple[SortKey, ...] = ()
    if sort not in (None, ""):
        keys = parse_columns(
            "sort",
            str(sort),
            sort_columns,
            _SORT_EXAMPLE,
            _resolver(sort_columns, _SORT_EXAMPLE, _sort_hints(aggregates)),
            signed=True,
        )
        for key in keys:
            if key.column in CALENDAR and key.column not in columns:
                raise _refusal(
                    "sort",
                    f"`{key.column}` is not a group of this request",
                    hint=f"add it to `by`, or sort by {_or(columns or aggregates)}",
                )

    count = read_count("first", first, MAX_FIRST, _FIRST_LARGE, _FIRST_SMALL) if first not in (None, "") else None
    cap = (
        read_count("max_rows", max_rows, MAX_MAX_ROWS, _MAX_ROWS_LARGE, _MAX_ROWS_SMALL)
        if max_rows not in (None, "")
        else None
    )
    ranked = "normal" if alone else aggregates[0]
    if count is not None and not keys:
        raise _refusal(
            "first",
            "`first` takes the first groups of the `sort` order, and no `sort` is given",
            hint=f"add sort=-{ranked} (the highest first) or sort={ranked} (the lowest). "
            f"Example: sort=-{ranked}&first=3",
        )
    per_name = (per or "station").strip().lower()
    if per_name not in ("station", "none"):
        raise _refusal("per", f"`{per}` is not allowed", expected="station or none", hint="Example: per=none")
    if per_name != "station" and count is None:
        raise _refusal(
            "per",
            "`per` says over what `first` counts, and no `first` is given",
            hint=f"add first=N and sort=-{ranked}, or leave `per` out",
        )
    start = _read_whole("year_start", year_start, 1, 12, default=1)
    if start != 1 and "year" not in columns and not alone:
        raise _refusal(
            "year_start",
            "`year_start` says where the `year` of a group begins, and `by` has no `year`",
            hint="add by=year",
        )
    missing = _read_whole("max_missing", max_missing, 0, MAX_MISSING, default=0)
    run = (
        _read_whole("max_missing_run", max_missing_run, 0, MAX_MISSING, default=0)
        if max_missing_run not in (None, "")
        else None
    )
    if run is not None and missing == 0:
        raise _refusal(
            "max_missing_run",
            "`max_missing_run` limits the gaps that `max_missing` allows, and `max_missing` is 0",
            hint="add max_missing=N, the most values a group may lack in all",
        )
    moving = _read_window(window, aggregates)
    plan = StatisticsPlan(
        window=moving,
        timezone=_read_timezone(timezone),
        aggregate=aggregates,
        by=columns,
        conditions=conditions,
        having=having_conditions,
        sort=keys,
        first=count,
        per=per_name,
        year_start=start,
        max_missing=missing,
        max_missing_run=run,
        max_rows=cap,
        reference=period,
        normals=alone,
        trend=bool(trend),
    )
    reference_period.check_plan(plan)
    _check_trend(plan)
    return plan


def _check_trend(plan: StatisticsPlan) -> None:
    """Refuse a `trend` the options give no years for, or no number."""
    if not plan.trend:
        return
    if plan.normals:
        raise _refusal(
            "trend",
            "`trend` is over the years, and `normals` gives no years",
            hint="leave `normals` out for the trend, or `trend` for the normals",
        )
    if "year" not in plan.by:
        raise _refusal(
            "trend",
            "`trend` is over the years, and `by` has no `year`",
            hint="add by=year, or by=year,month for a trend of each calendar month",
        )
    if "day" in plan.by or "hour" in plan.by:
        raise _refusal(
            "trend",
            "`trend` is one over the years, or one for each calendar month, and `by` has finer groups",
            hint="use by=year or by=year,month, and pick days with `filter`, e.g. filter=month=12,day=24",
        )
    if all(name in ("earliest", "latest") for name in plan.aggregate):
        raise _refusal(
            "trend",
            "`earliest` and `latest` are dates, which have no slope",
            hint="add an aggregate that is a number, e.g. aggregate=count",
        )


def _zone_names() -> frozenset[str]:
    """Name the time zones: those of the system's zone database, else those of the `tzdata` package."""
    return frozenset(zoneinfo.available_timezones()) - _NO_ZONE_NAMES


def _read_timezone(timezone: str | None) -> str | None:
    """Read `timezone`, the name of a time zone in the case it is written in, None where none is given."""
    if timezone is None or timezone == "":
        return None
    name = str(timezone).strip()
    if name in _UTC_NAMES:
        return name
    names = _zone_names()
    if name in names:
        return name
    close = next((known for known in sorted(names) if known.lower() == name.lower()), None)
    if close is None:
        close = next(iter(difflib.get_close_matches(name, sorted(names), n=1)), None)
    hint = f"did you mean {close}? " if close else ""
    if name[:1] in "+-" or name.upper().startswith(("UTC+", "UTC-", "GMT+", "GMT-")):
        # `Etc/GMT-1` is UTC+1: the sign of these names is the other way round, so none is suggested
        hint = "give the zone by the name of a place, which also follows its summer time. "
    raise _refusal(
        "timezone",
        "not the name of a time zone",
        found=repr(name[:40]),
        expected="the name of a time zone of the IANA database, or UTC",
        hint=f"{hint}Example: timezone=Europe/Berlin",
    )


def _read_window(window: str | None, aggregates: Sequence[str]) -> Window | None:
    """Read `window`, and refuse the aggregates that have no meaning over windows that overlap."""
    if window is None or not str(window).strip():
        return None
    found = _WINDOW.fullmatch(str(window).strip().lower())
    if found is None:
        raise _refusal(
            "window",
            f"`{window}` is not a window",
            expected="sum or mean, a colon and a number of days (d) or hours (h)",
            hint=_WINDOW_EXAMPLE,
        )
    moving = Window(found.group(1), int(found.group(2)), found.group(3))
    if not 0 < moving.minutes <= MAX_WINDOW_HOURS * 60:
        raise _refusal("window", f"`{window}` is not between 1 hour and 366 days long", hint=_WINDOW_EXAMPLE)
    if "sum" in aggregates:
        raise _refusal(
            "aggregate",
            "a `sum` over windows that overlap counts the same readings several times",
            hint="leave `window` out for the sum of a group; over windows ask max, min, mean, a percentile or count",
        )
    if "longest_run" in aggregates:
        raise _refusal(
            "aggregate",
            "`longest_run` of windows is not available in this version",
            hint="leave `window` out, or ask for count, max or min",
        )
    return moving


_FIRST_LARGE = "ask for fewer groups, or narrow the request with `having` or `filter`"
_FIRST_SMALL = "`first` is at least 1"
_MAX_ROWS_LARGE = "ask for fewer groups, or narrow the request with `having`, `first` or `filter`"
_MAX_ROWS_SMALL = "`max_rows` is at least 1"


def _or(names: Iterable[str]) -> str:
    """Write names as a list ending in "or"."""
    names = list(names)
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} or {names[-1]}"


def _read_names(option: str, value: str | Sequence[str] | None) -> list[str]:
    """Read an option given as a text or as a list of names into the names, an empty text as none given."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if not all(isinstance(item, str) for item in value):
        raise _refusal(option, "not a text", found=repr(value)[:40])
    return [item for item in value if item.strip()]


def _read_whole(option: str, value: object, low: int, high: int, *, default: int) -> int:
    """Read a whole number from `low` to `high`; a text of digits is read as the number it writes."""
    if value in (None, ""):
        return default
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise _refusal(option, "not a whole number", found=repr(value)[:40], expected=f"a whole number from {low}")
    if isinstance(value, str):
        text = value.strip(" \t")
        if not text.isascii() or not text.isdigit() or len(text) > 12:
            raise _refusal(
                option,
                "not a whole number",
                found=repr(value)[:40],
                expected=f"a whole number from {low} to {high}",
                hint=f"Example: {option}={high if option == 'max_missing' else 12}",
            )
        value = int(text)
    if not low <= value <= high:
        raise _refusal(
            option,
            f"{value} is outside the range allowed",
            expected=f"a whole number from {low} to {high}",
            hint="the month a year begins: 1 is January, 12 is December" if option == "year_start" else None,
        )
    return value


def _aggregate_hints() -> dict[str, str]:
    """Say what to write for the aggregates a caller tries that are not in this version, or are spelled otherwise."""
    return {
        **_later(RESERVED_AGGREGATES, "an aggregate"),
        "average": "the average is `mean`",
        "avg": "the average is `mean`",
        "total": "the total is `sum`",
        "number": "the number of values is `count`",
        "first": "the first value in time is `earliest`",
        "last": "the last value in time is `latest`",
        "minimum": "the lowest value is `min`",
        "maximum": "the highest value is `max`",
        "percentile": "write the percentile itself, such as `p90`",
        "quantile": "write the quantile as a percentile, such as `p90`",
        "p0": "the lowest value is `min`",
        "p100": "the highest value is `max`",
        "window": "`window` is an option of its own: window=sum:3d with aggregate=max",
    }


def _network_of(stations: StationsResult) -> str:
    """Name the network of the stations, by which the codes of its flags are read."""
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415

    return Wetterdienst._network_of(type(getattr(stations, "request", None)))  # noqa: SLF001


def _by_hints() -> dict[str, str]:
    """Say what a `by` column that is not one means: the station is never a group, a later column is reserved."""
    return {
        **_later(RESERVED_BY, "a group"),
        "timezone": "`timezone` is an option of its own: timezone=Europe/Berlin",
        "station_id": "a series is a station and a parameter and is never merged; `per=none` ranks across stations",
        "station": "a series is a station and a parameter and is never merged; `per=none` ranks across stations",
        "none": "leave `by` out for one group a series",
        "date": "use `year`, `month`, `day` and `hour`",
        "timestamp": "use `year`, `month`, `day` and `hour`",
        "parameter": "a series is a station and a parameter and is never merged",
    }


def _filter_hints() -> dict[str, str]:
    """Say what a `filter` column that is not one means."""
    return {
        "quality": "quality flags are not available in the row options yet",
        "quality_flags": "quality flags are not available in the row options yet",
        "timestamp": "the window is the `timestamp` option of the request; use `year`, `month`, `day` or `hour` here",
        "station_id": "choose stations with `stations`, `name` or the other selections",
        "parameter": "conditions on a parameter's name are not in `statistics`: one condition is on `value`",
        "temperature_air_min_2m": "a parameter's name is no column of `statistics`: use `value`, with one parameter",
    }


_MISSING_RUN_HINT: Final = (
    "`missing_run` is only shown: limit it with `max_missing_run`, and keep the groups within both limits with "
    "having=complete"
)


def _having_hints(aggregates: Sequence[str]) -> dict[str, str]:
    """Say what a `having` column that is not one means: an aggregate not asked for, a time column."""
    hints = {
        name: f"`{name}` is not among the `aggregate` of this request: add it there first"
        for name in (*AGGREGATES, *_PERCENTILE_NAMES)
        if name not in aggregates
    }
    hints.update(
        {
            name: f"`{name}` is a time condition, which says which values are looked at: put it in `filter`"
            for name in CALENDAR
        }
    )
    hints["value"] = "`value` is a condition on the values looked at: put it in `filter`"
    hints["missing_run"] = _MISSING_RUN_HINT
    hints["rank"] = "`rank` is the place of a group under `per=none`, and is no column to choose by"
    return hints


def _sort_hints(aggregates: Sequence[str]) -> dict[str, str]:
    """Say what a `sort` column that is not one means."""
    hints = {
        name: f"`{name}` is not among the `aggregate` of this request: add it there first"
        for name in (*AGGREGATES, *_PERCENTILE_NAMES)
        if name not in aggregates
    }
    hints["value"] = "a group has no `value`: sort by an aggregate, such as -mean or -max"
    hints["missing_run"] = _MISSING_RUN_HINT
    return hints


# ----------------------------------------------------------------------------------------------------------------
# what a parameter allows
# ----------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SeriesMeta:
    """What a statistic needs to know of a parameter: the unit it comes back in, its quantity and its statistic.

    `unit` is the name of the unit (`degree_celsius`) and `unit_symbol` its symbol (`°C`, which a message to a person
    writes), as the answer has them (GH-4893).
    """

    name: str
    unit: str
    unit_symbol: str
    unit_type: str
    aggregation: str | None

    @classmethod
    def of(cls, parameter: ParameterModel, unit: Unit) -> SeriesMeta:
        """Read the quantity and the aggregation of a parameter from its own metadata."""
        return cls(parameter.name, unit.name, unit.symbol, parameter.unit_type, parameter.effective_aggregation)

    @classmethod
    def of_canonical(cls, name: str, unit: Unit) -> SeriesMeta:
        """Read the quantity and the aggregation of a canonical parameter by its name."""
        from wetterdienst.metadata.parameter_table import PARAMETERS  # noqa: PLC0415

        canonical = PARAMETERS[name]
        return cls(name, unit.name, unit.symbol, canonical.unit_type, canonical.aggregation)

    @property
    def unit_of(self) -> Unit:
        """Give the unit the values come back in, with its name and its symbol."""
        return Unit(self.unit, self.unit_symbol)


def _refusal_of(aggregate: str, meta: SeriesMeta, resolution: str) -> tuple[str | None, Unit | None]:
    """Judge an aggregate of a parameter: the reason it is refused (None where allowed) and the unit of the result."""
    if aggregate in ("count", "longest_run"):
        # numbers of values and of steps: of every parameter, a direction and a code too
        return None, None
    if aggregate in ("earliest", "latest"):
        return None, meta.unit_of
    # a direction has no mean, and a zenith angle has: the angles of a direction are named so
    direction = meta.unit_type == "angle" and "direction" in meta.name
    if direction or meta.unit_type == "significant_weather" or meta.aggregation == "code":
        kind = "a direction" if direction else "a code"
        return f"`{meta.name}` is {kind}: it has no {aggregate}; use count, earliest, latest or longest_run", None
    if aggregate in ("min", "max"):
        return None, meta.unit_of
    if aggregate == "mean" or quantile_of(aggregate) is not None:
        if meta.aggregation == "uncertainty":
            return f"`{meta.name}` is an estimate of an error, no quantity: it has no {aggregate}", None
        return None, meta.unit_of
    # a sum
    if meta.aggregation in _SUMMABLE:
        if _overlaps(meta.name, resolution):
            reason = (
                f"`{meta.name}` is a total over a window of its own: summing its rows counts the same rain "
                "several times"
            )
            return reason, None
        return None, meta.unit_of
    if meta.unit_type == "temperature" and resolution in ("daily", "hourly"):
        # degree days (the Hellmann number, heating degree days) and degree hours
        return None, _degree_unit(meta.unit_of, resolution)
    kind = meta.aggregation or "a reading"
    reason = (
        f"a sum of `{meta.name}` ({kind} of {meta.unit_type}) is no quantity: sums are for amounts (precipitation, "
        "sunshine, counts) and, daily or hourly, for temperatures (degree days)"
    )
    return reason, None


def _overlaps(name: str, resolution: str) -> bool:
    """Tell whether the rows of a parameter that is a total over a window of its own overlap at this resolution.

    `_multiday`, `_since_last` and `_water_year` windows always do; a `_last_Nh` window does where it is longer than the
    step of the resolution (`precipitation_amount_last_1h` of hourly values is each hour once, of 10-minute values six
    times).
    """
    found = _WINDOW_NAME.search(name)
    if found is None:
        return False
    if found.group(2) is None:
        return True
    step = _RESOLUTION_HOURS.get(resolution)
    return step is None or int(found.group(2)) > step


def _degree_unit(unit: Unit, resolution: str) -> Unit:
    """Give the unit of a sum of temperatures: `degree_celsius_day` (`°Cd`) for daily and `_hour` (`°Ch`) for hourly."""
    day = resolution == "daily"
    return Unit(f"{unit.name}_{'day' if day else 'hour'}", f"{unit.symbol}{'d' if day else 'h'}")


def refuse_for(plan: StatisticsPlan, meta: SeriesMeta, resolution: str) -> dict[str, Unit | None]:
    """Refuse what a series cannot do with the options, and give the unit of each aggregate where it differs.

    A sum of a pressure, a mean of a direction, `by=hour` of daily values, a `month` condition of annual ones: each is
    well written and cannot be applied to this series, so it is a `RowSelectionRefusedError`, the request's to change.
    """
    if plan.zone is not None and resolution in ("daily", "monthly", "annual"):
        message = (
            f"Invalid `timezone`: the day a {resolution} value covers is the provider's own, which a time zone cannot "
            f"move; found {plan.zone}. Leave `timezone` out, or ask for hourly or finer values."
        )
        raise RowSelectionRefusedError(message)
    if plan.window is not None:
        _refuse_window(plan.window, meta, resolution)
    if plan.reference is not None and resolution not in reference_period.NORMAL_RESOLUTIONS:
        raise RowSelectionRefusedError(
            f"Invalid `reference`: normals are made of daily, monthly and annual values, not of the {resolution} "
            f"values of `{meta.name}`."
        )
    units: dict[str, Unit | None] = {}
    for name in plan.aggregate:
        reason, unit = _refusal_of(name, meta, resolution)
        if reason is not None:
            allowed = [other for other in AGGREGATES if _refusal_of(other, meta, resolution)[0] is None]
            raise RowSelectionRefusedError(
                f"Invalid `aggregate`: {reason}; found {name}. Allowed here: {', '.join(allowed)}"
                f"{', p1 to p99' if 'median' in allowed else ''}."
            )
        units[name] = unit
    finest = _FINEST.get(resolution)
    limit = _FINENESS[finest] if finest else _FINENESS["hour"]
    for column in CALENDAR:
        if _FINENESS[column] <= limit:
            continue
        where = (
            "by" if column in plan.by else "filter" if any(c.column == column for c in plan.time_conditions) else None
        )
        if where:
            raise RowSelectionRefusedError(
                f"Invalid `{where}`: `{column}` is finer than the {resolution} values of `{meta.name}`. "
                f"The finest column of {resolution} data is `{finest}`."
            )
    if plan.year_start != 1 and resolution == "annual":
        raise RowSelectionRefusedError(
            f"Invalid `year_start`: the annual values of `{meta.name}` have no seasons; leave `year_start` out."
        )
    return units


def _refuse_window(window: Window, meta: SeriesMeta, resolution: str) -> None:
    """Refuse a window a series cannot have: a step it does not divide into, or a function its quantity has none of."""
    hours = _RESOLUTION_HOURS.get(resolution)
    if hours is None or resolution in ("monthly", "annual"):
        raise RowSelectionRefusedError(
            f"Invalid `window`: the {resolution} values of `{meta.name}` have no window of days or hours."
        )
    step = round(hours * 60)
    if window.minutes % step or window.minutes < 2 * step:
        raise RowSelectionRefusedError(
            f"Invalid `window`: {window.text()} is not two or more whole steps of the {resolution} values of "
            f"`{meta.name}`."
        )
    reason, _ = _refusal_of("mean", meta, resolution)
    if reason is not None:
        # the aggregates it names instead are not what helps a window
        reason = reason.split("; use ")[0] + "; leave `window` out"
    if window.function == "sum":
        reason = None
        if meta.aggregation not in _SUMMABLE:
            reason = f"`{meta.name}` is no amount: only amounts (precipitation, sunshine, counts) are added in a window"
        elif _overlaps(meta.name, resolution):
            reason = f"`{meta.name}` is a total over a window of its own, whose rows cannot be added"
    if reason is not None:
        raise RowSelectionRefusedError(f"Invalid `window`: {reason}; found {window.text()}.")


# ----------------------------------------------------------------------------------------------------------------
# the calendar
# ----------------------------------------------------------------------------------------------------------------


def _season_year(year: int, month: int, year_start: int) -> int:
    """Give the year a stamp is named by: the year its season ends in (`year_start` is the month a season begins)."""
    return year + (1 if year_start > 1 and month >= year_start else 0)


def _season_bounds(year: int, year_start: int, zone: str | None = None) -> tuple[dt.datetime, dt.datetime]:
    """Give the first and the last instant of the year a season is named by, within the years 1 to 9999.

    With a `zone` it is the year of that zone's calendar.
    """
    year = min(max(year, 1), 9999)
    if year_start == 1:
        low = dt.datetime(year, 1, 1, tzinfo=dt.UTC)
        high = dt.datetime(year, 12, 31, 23, 59, 59, 999999, tzinfo=dt.UTC)
    else:
        low = dt.datetime(max(year - 1, 1), year_start, 1, tzinfo=dt.UTC)
        high = dt.datetime(year, year_start, 1, tzinfo=dt.UTC) - dt.timedelta(microseconds=1)
    if zone is None:
        return low, high
    low = localize(low.replace(tzinfo=None), zone)
    if year < 9999 or year_start > 1:
        after = high.replace(tzinfo=None) + dt.timedelta(microseconds=1)
        high = localize(after, zone) - dt.timedelta(microseconds=1)
    return low, high


def _local_month(stamp: dt.datetime, zone: str | None) -> tuple[int, int]:
    """Give the year and the month a stamp lies in, by the calendar of `zone` (None: UTC)."""
    if zone is None:
        return stamp.year, stamp.month
    import polars as pl  # noqa: PLC0415

    local = wall_clock(pl.Series([stamp], dtype=pl.Datetime("us", "UTC")), zone)
    return local.dt.year().item(), local.dt.month().item()


def _counted_step(plan: StatisticsPlan, resolution: str, first_ts: dt.datetime) -> dt.datetime | None:
    """Give the step of the clock the first value is in, which a record begins with, one stamped between two steps too.

    Not where a zone puts that step into another group than the value, or a condition tells the two apart: it would
    bring in a group before the values (`_split_from_steps` then says that what is expected is unknown).
    """
    import polars as pl  # noqa: PLC0415

    minutes = _STEP.get(resolution)
    step = _on_the_clock(first_ts, minutes, up=False) if minutes else _floor(resolution, first_ts)
    if plan.zone is None:
        return step
    of_step, of_value = (_told_apart(pl.DataFrame({"timestamp": [stamp]}), plan) for stamp in (step, first_ts))
    return step if of_step.equals(of_value) else None


def _told_apart(stamps: pl.DataFrame, plan: StatisticsPlan) -> pl.DataFrame:
    """Give what the groups and time conditions of a plan say of stamps: their group, and which conditions they pass."""
    import polars as pl  # noqa: PLC0415

    calendar = [*plan.by, *(c.column for c in plan.time_conditions)]
    keyed = _keyed(stamps, plan.year_start, calendar, plan.zone)
    conditions = (condition_expr(c).alias(f"_c{i}") for i, c in enumerate(plan.time_conditions))
    return keyed.select(*(pl.col(name) for name in plan.by), *conditions)


def _floor(resolution: str, stamp: dt.datetime) -> dt.datetime:
    """Give the start of the step of a resolution a stamp lies in, as the cells of a group are counted from."""
    if resolution == "annual":
        return stamp.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    if resolution == "monthly":
        return stamp.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if resolution == "daily":
        return stamp.replace(hour=0, minute=0, second=0, microsecond=0)
    if resolution == "6_hours":
        return stamp.replace(hour=stamp.hour - stamp.hour % 6, minute=0, second=0, microsecond=0)
    return stamp.replace(minute=0, second=0, microsecond=0)


def _anchor(resolution: str, stamp: dt.datetime, *, own_stamp: bool = False) -> dt.datetime:
    """Give where the cells of a period that begins at `stamp` begin.

    A month or a year is counted when the period begins at a value's own stamp on its first day, at whatever time of it
    (`own_stamp`: a monthly value dated 06:00 of the 1st is that month's). A window that begins at 12:00 of the 1st has
    passed that month, as `count_readings` counts it, and so does a period that begins later in it; the steps of the
    finer resolutions begin at the step they lie in.
    """
    if resolution == "monthly":
        return _floor(resolution, stamp) if own_stamp and stamp.day == 1 else _ceil(resolution, stamp)
    if resolution == "annual":
        return (
            _floor(resolution, stamp) if own_stamp and (stamp.month, stamp.day) == (1, 1) else _ceil(resolution, stamp)
        )
    return _floor(resolution, stamp)


def _ceil(resolution: str, stamp: dt.datetime) -> dt.datetime:
    """Give the first anchor of a calendar resolution at or after a stamp: a month it began in is not counted."""
    floor = _floor(resolution, stamp)
    if floor == stamp:
        return floor
    if resolution == "annual":
        return floor.replace(year=floor.year + 1)
    return floor.replace(year=floor.year + floor.month // 12, month=floor.month % 12 + 1)


#: how many hours one cell of a resolution spans, at the least: the steps of a calendar resolution are longer
_CELL_HOURS: Final = {"hourly": 1, "6_hours": 6, "daily": 24, "monthly": 24 * 28, "annual": 24 * 365}


def _cells(
    resolution: str, low: dt.datetime, high: dt.datetime, *, own_stamp: bool = False, zone: str | None = None
) -> pl.DataFrame:
    """Make the cells a period holds, the steps of a resolution, with how many readings each stands for (`_w`).

    A step finer than an hour is counted by the hour, so that a station of one-minute readings costs no more than one of
    hourly ones: a cell is an hour and stands for the steps of it that lie in the period, which is all of `60 //
    minutes` of them but in the first hour and the last, where the period begins and ends. The steps are those of the
    clock (a 10-minute value is dated 00:10, 00:20, so a period from 00:05 begins at 00:10), and a cell is stamped at
    its first step; it reaches `_w - 1` steps further. The cells of a calendar resolution are its anchors.
    """
    import polars as pl  # noqa: PLC0415

    if resolution in _STEP:
        # a record begins with the step its first value is in, one stamped between two steps too
        if own_stamp:
            low = _on_the_clock(low, _STEP[resolution], up=False)
        return _sub_hourly_cells(_STEP[resolution], low, high, _block(zone))
    if resolution not in _INTERVAL:
        message = f"`{resolution}` has no fixed step to count the values of a group by"
        raise RowSelectionRefusedError(message)
    start = _anchor(resolution, low, own_stamp=own_stamp)
    empty = pl.DataFrame(schema={"timestamp": pl.Datetime("us", "UTC"), "_w": pl.Int64})
    if high < start:
        return empty
    _refuse_wide_window(resolution, (high - start) / dt.timedelta(hours=1) / _CELL_HOURS[resolution])
    cells = pl.datetime_range(start, high, _INTERVAL[resolution], time_zone="UTC", eager=True)
    return pl.DataFrame({"timestamp": cells}).with_columns(pl.lit(1, pl.Int64).alias("_w"))


def _refuse_wide_window(resolution: str, cells: float) -> None:
    """Refuse a window with more cells than a group is counted over: it would cost more than the answer can say."""
    if cells > MAX_CELLS:
        message = (
            f"The window spans {cells:,.0f} steps of {resolution} values, more than the {MAX_CELLS:,} the statistics "
            "count the values of a group over. Give a narrower `timestamp`."
        )
        raise RowSelectionRefusedError(message)


def _on_the_clock(stamp: dt.datetime, minutes: int, *, up: bool) -> dt.datetime:
    """Give the step of the clock (every `minutes` minutes of the hour) at or after a stamp, or at or before it."""
    floor = stamp.replace(minute=stamp.minute - stamp.minute % minutes, second=0, microsecond=0)
    step = dt.timedelta(minutes=minutes)
    # after the last step there is (31 December 9999) there is no next one to round up to
    if not up or floor == stamp or floor > dt.datetime.max.replace(tzinfo=floor.tzinfo) - step:
        return floor
    return floor + step


def _block(zone: str | None) -> int:
    """Give the minutes a cell of steps finer than an hour covers: today's offsets are all multiples of them."""
    return 60 if zone is None else 15


def _torn_by_step(cells: pl.DataFrame, minutes: int, plan: StatisticsPlan, columns: Iterable[str]) -> pl.DataFrame:
    """Give a cell that reaches into two groups a row per step, so that each is counted where it belongs.

    A quarter of an hour is within one local hour under today's rules, but not where a clock changed off the quarter:
    `America/St_Johns` set its clock back at 00:01 up to 2010.
    """
    import polars as pl  # noqa: PLC0415

    step = pl.duration(minutes=minutes)
    firsts = cells.select("timestamp")
    lasts = cells.select(pl.col("timestamp") + (pl.col("_w") - 1) * step)
    first, last = (_keyed(f, plan.year_start, columns, plan.zone).drop("timestamp") for f in (firsts, lasts))
    if not first.width:
        return cells
    torn = pl.Series([a != b for a, b in zip(first.iter_rows(), last.iter_rows(), strict=True)], dtype=pl.Boolean)
    if not torn.any():
        return cells
    steps = (
        cells.filter(torn)
        .with_columns(pl.int_ranges(0, "_w").alias("_i"))
        .explode("_i")
        .with_columns(
            pl.col("timestamp") + pl.col("_i") * step,
            pl.lit(1, pl.Int64).alias("_w"),
            pl.col("_from") + pl.col("_i"),
        )
        .drop("_i")
    )
    return pl.concat([cells.filter(~torn), steps]).sort("timestamp")


def _sub_hourly_cells(minutes: int, low: dt.datetime, high: dt.datetime, block: int = 60) -> pl.DataFrame:
    """Make the cells of a period of steps finer than an hour, a block each, with the steps of it in the period.

    A block is `block` minutes of the clock: an hour, or a quarter of one where a time zone's hours need not begin on
    those of UTC (`_torn_by_step` divides what still reaches into two local groups).
    """
    import polars as pl  # noqa: PLC0415

    step = dt.timedelta(minutes=minutes)
    # the steps are those of the clock (a 10-minute value is dated 00:10, 00:20), not counted from where the period
    # begins: a window from 00:05 has its first step at 00:10 and a window to 03:00 its last at 03:00
    low = _on_the_clock(low, minutes, up=True)
    last = _on_the_clock(high, minutes, up=False)
    empty = pl.DataFrame(schema={"timestamp": pl.Datetime("us", "UTC"), "_w": pl.Int64, "_from": pl.Int64})
    if last < low:
        return empty
    width = dt.timedelta(minutes=block)
    first_block = _on_the_clock(low, block, up=False) if block < 60 else low.replace(minute=0, second=0, microsecond=0)
    hour = dt.timedelta(hours=1)
    _refuse_wide_window("hourly", (last - first_block) // hour + 1)
    begin = pl.col("block")
    # in minutes since 1970, of which the steps of the clock are multiples: the first and the last step of each block
    first_step = -((-pl.max_horizontal(begin, pl.lit(low)).dt.epoch("s") // 60) // minutes) * minutes
    end = pl.min_horizontal(begin + width - step / 2, pl.lit(last))
    last_step = (end.dt.epoch("s") // 60) // minutes * minutes
    blocks = pl.datetime_range(first_block, last, f"{block}m", time_zone="UTC", eager=True).alias("block")
    return (
        pl.DataFrame(blocks)
        .select(first_step.alias("_first"), last_step.alias("_last"))
        .filter(pl.col("_last") >= pl.col("_first"))
        .select(
            pl.from_epoch(pl.col("_first") * 60, time_unit="s")
            .dt.cast_time_unit("us")
            .dt.replace_time_zone("UTC")
            .alias("timestamp"),
            ((pl.col("_last") - pl.col("_first")) // minutes + 1).cast(pl.Int64).alias("_w"),
            # which step of its hour a cell begins with
            ((pl.col("_first") % 60) // minutes).cast(pl.Int64).alias("_from"),
        )
    )


def _step_of(resolution: str) -> str:
    """Name the step of a resolution as polars cuts a stamp to it."""
    minutes = _STEP.get(resolution)
    return f"{minutes}m" if minutes else _INTERVAL[resolution]


def _coarser(readings: pl.DataFrame, resolution: str) -> bool:
    """Tell whether a series is coarser than its resolution, as `searched_of` does, of the steps its readings are in.

    Of the steps, not of the stamps: two readings of one step, or days stamped an hour apart across a change of the
    clock, say nothing about how coarse a series is.
    """
    steps = readings.get_column("timestamp").dt.truncate(_step_of(resolution)).unique().sort()
    usual = steps.diff().dt.total_seconds().quantile(0.05, interpolation="lower")
    return usual is not None and usual > _RESOLUTION_HOURS[resolution] * 3600 * 1.5


def _stepped(frame: pl.DataFrame, resolution: str) -> pl.DataFrame:
    """Give the readings that are the only one of their step, their stamp cut to it and kept beside it as `_stamp`.

    Steps are told by the step they fall in, as the cells are, so a day stamped at local midnight is one day across a
    change of the clock. A step with several readings is left out: which of them a window would hold is not known, so
    the windows that reach it have no value rather than a total that drops one.
    """
    import polars as pl  # noqa: PLC0415

    every = _step_of(resolution)
    return frame.with_columns(pl.col("timestamp").alias("_stamp"), pl.col("timestamp").dt.truncate(every)).filter(
        pl.len().over("timestamp") == 1
    )


def _windowed(frame: pl.DataFrame, window: Window, resolution: str) -> pl.DataFrame:
    """Read the values through a moving window: the value of a step is that of the window that ends with it.

    `frame` has the readings with a value in the order of time. A window has a value only where every one of its steps
    has a reading, and one alone; it is dated as its last one.
    """
    import polars as pl  # noqa: PLC0415

    step = _STEP.get(resolution) or round(_RESOLUTION_HOURS[resolution] * 60)
    value = pl.col("value").sum() if window.function == "sum" else pl.col("value").mean()
    return (
        _stepped(frame, resolution)
        .rolling(index_column="timestamp", period=f"{window.minutes}m")
        # a total of nothing can be left as a float's -0.0 by the readings that have gone out of the window
        .agg(pl.len().alias("_n"), without_negative_zero(value.round(6)).alias("value"), pl.col("_stamp").last())
        .filter(pl.col("_n") == window.minutes // step)
        .select(pl.col("_stamp").alias("timestamp"), "value")
    )


def _doubted_in_windows(
    groups: pl.DataFrame, readings: pl.DataFrame, plan: StatisticsPlan, resolution: str, network: str
) -> pl.DataFrame:
    """Put beside each `min` and `max` of windows the last reading of that window that is flagged as doubtful.

    A window has no flags of its own: `_max_flags` is that reading's, `_max_of` its value and `_max_of_at` its stamp,
    all null where the window holds no such reading.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.extreme_flags import flagged  # noqa: PLC0415

    window = plan.window
    assert window is not None  # noqa: S101
    view = _stepped(readings, resolution).with_columns(pl.lit(resolution).alias("resolution"))
    bad = flagged(view, network).select(
        pl.col("timestamp").alias("_bad_step"),
        pl.col("_stamp").alias("_of_at"),
        pl.col("value").alias("_of"),
        pl.col("quality_flags").alias("_flags"),
    )
    steps = _stepped(readings, resolution).select(pl.col("timestamp").alias("_step"), pl.col("_stamp").alias("_at"))
    for name in plan.aggregate:
        if name not in ("min", "max"):
            continue
        found = (
            groups.select(pl.col(f"{name}_at").alias("_at"))
            .with_row_index("_row")
            .join(steps, on="_at", how="left")
            .sort("_step")
            .join_asof(bad, left_on="_step", right_on="_bad_step", strategy="backward")
            .sort("_row")
        )
        inside = (found["_step"] - found["_bad_step"]).dt.total_minutes() < window.minutes
        found = found.select(
            pl.when(inside).then(pl.col("_flags")).alias(_flags_of(name)),
            pl.when(inside).then(pl.col("_of")).alias(f"_{name}_of"),
            pl.when(inside).then(pl.col("_of_at")).alias(f"_{name}_of_at"),
        )
        groups = groups.drop(_flags_of(name), strict=False).hstack(found)
    return groups


def _local_stamp(zone: str | None) -> pl.Expr:
    """Give the column `timestamp` as the calendar of `zone` reads it (None: as it is, in UTC)."""
    import polars as pl  # noqa: PLC0415

    stamp = pl.col("timestamp")
    if zone is None:
        return stamp
    return stamp.map_batches(lambda stamps: wall_clock(stamps, zone), return_dtype=pl.Datetime("us"))


def _stretches(cells: pl.DataFrame, keys: list[str], resolution: str, zone: str | None = None) -> pl.DataFrame:
    """Put the cells of the groups into stretches, within which steps follow one another, and number each stretch's.

    A stretch is the cells of one group in the order of time, so that no run reaches into another group. A step a
    time condition leaves out does not end it; where a whole calendar month lies between two cells it ends (two
    Januaries of `by=month`, February and December of `month=12|1|2` of a calendar year). `_at` is the place of a
    cell's first step in its stretch: a cell of a step finer than an hour holds several.
    """
    import polars as pl  # noqa: PLC0415

    stamp = _local_stamp(zone)
    month = stamp.dt.year().cast(pl.Int32) * 12 + stamp.dt.month()
    # months between two neighbouring cells of a stretch: one, and twelve for the years of annual values
    apart = 12 if resolution == "annual" else 1
    starts = pl.any_horizontal([pl.col(k).ne_missing(pl.col(k).shift(1)) for k in keys]) | (month.diff() > apart)
    return (
        cells.sort([*keys, "timestamp"])
        .with_columns(starts.fill_null(value=True).cum_sum().alias("_stretch"))
        .with_columns((pl.col("_w").cum_sum().over("_stretch") - pl.col("_w")).alias("_at"))
    )


def _placed(stretches: pl.DataFrame, values: pl.DataFrame, resolution: str, zone: str | None) -> pl.DataFrame:
    """Give the steps that have one of `values`, each by its stretch and its place in it, in that order."""
    import polars as pl  # noqa: PLC0415

    minutes = _STEP.get(resolution)
    every = f"{_block(zone)}m" if minutes else _INTERVAL[resolution]
    stamp = pl.col("timestamp")
    step = (stamp.dt.minute() // minutes).cast(pl.Int64) if minutes else pl.lit(0, pl.Int64)
    first_step = pl.col("_from") if minutes else pl.lit(0, pl.Int64)
    # a reading stamped between two steps is in the step before it, whose quarter of an hour need not be its stamp's
    at = stamp.dt.truncate(f"{minutes}m") if minutes else stamp
    return (
        values.select(at.dt.truncate(every).alias("_cell"), step.alias("_step"), stamp)
        .unique(subset=["_cell", "_step"], keep="first", maintain_order=True)
        .join(
            stretches.select(
                stamp.dt.truncate(every).alias("_cell"), "_stretch", "_at", "_w", first_step.alias("_first")
            ),
            on="_cell",
        )
        .with_columns((pl.col("_step") - pl.col("_first")).alias("_step"))
        .filter(pl.col("_step").is_between(0, pl.col("_w") - 1))
        .select("_stretch", (pl.col("_at") + pl.col("_step")).alias("_pos"), "timestamp")
        .sort("_stretch", "_pos")
    )


def _missing_runs(
    stretches: pl.DataFrame, looked: pl.DataFrame, keys: list[str], resolution: str, zone: str | None
) -> pl.DataFrame:
    """Give the longest run of steps without a value of each group, in the column `missing_run`."""
    import polars as pl  # noqa: PLC0415

    found = (
        _placed(stretches, looked, resolution, zone)
        .group_by("_stretch")
        .agg(
            pl.col("_pos").first().alias("_lead"),
            pl.col("_pos").last().alias("_last"),
            (pl.col("_pos").diff().max() - 1).alias("_inner"),
        )
    )
    run = (
        pl.when(pl.col("_lead").is_null())
        .then(pl.col("_length"))
        .otherwise(pl.max_horizontal("_lead", "_inner", pl.col("_length") - 1 - pl.col("_last")))
    )
    return (
        stretches.group_by("_stretch")
        .agg(*(pl.col(k).first() for k in keys), pl.col("_w").sum().alias("_length"))
        .join(found, on="_stretch", how="left")
        .group_by(keys)
        .agg(run.max().cast(pl.Int64).alias("missing_run"))
    )


def _longest_runs(
    stretches: pl.DataFrame, matched: pl.DataFrame, keys: list[str], resolution: str, zone: str | None
) -> pl.DataFrame:
    """Give the longest run of values that meet the conditions, of each group that has one, and where it begins.

    `matched` are the values that meet them: a step without one ends a run. A source that gives several values for a
    step counts it where one of them meets the conditions. Of two runs of
    the same length the earlier is told. The columns are `longest_run` (in steps) and `longest_run_at`, the timestamp of
    its first value.
    """
    import polars as pl  # noqa: PLC0415

    starts = (pl.col("_stretch") != pl.col("_stretch").shift(1)) | (pl.col("_pos").diff() != 1)
    return (
        _placed(stretches, matched, resolution, zone)
        .with_columns(starts.fill_null(value=True).cum_sum().alias("_run"))
        .group_by("_run", maintain_order=True)
        .agg(
            pl.col("_stretch").first(),
            pl.len().cast(pl.Int64).alias("longest_run"),
            pl.col("timestamp").first().alias("longest_run_at"),
        )
        .join(stretches.select("_stretch", *keys).unique(subset="_stretch"), on="_stretch")
        .sort(["longest_run", "longest_run_at"], descending=[True, False])
        .group_by(keys, maintain_order=True)
        .agg(pl.col("longest_run").first(), pl.col("longest_run_at").first())
    )


def _keyed(frame: pl.DataFrame, year_start: int, columns: Iterable[str], zone: str | None = None) -> pl.DataFrame:
    """Add the calendar parts a group or a condition reads as columns: of `zone` (None: UTC), the year a season ends in.

    The stamps themselves stay as they are.
    """
    import polars as pl  # noqa: PLC0415

    stamp = _local_stamp(zone)
    parts = {
        "year": stamp.dt.year()
        if year_start == 1
        else stamp.dt.year() + (stamp.dt.month() >= year_start).cast(pl.Int32),
        "month": stamp.dt.month(),
        "day": stamp.dt.day(),
        "hour": stamp.dt.hour(),
    }
    wanted = [name for name in CALENDAR if name in set(columns)]
    return frame.with_columns(parts[name].alias(name) for name in wanted)


def _split_from_steps(frame: pl.DataFrame, plan: StatisticsPlan, resolution: str, low: dt.datetime | None) -> bool:
    """Tell whether readings stamped between two steps fall elsewhere in the zone than their steps do.

    A group is that of the stamp, and the steps a group should have are counted as they begin: where the two differ for
    a reading (18:40 UTC is the next day in India, the hour from 18:00 is not), or a reading's step begins before the
    window, what a group should have cannot be said.
    """
    import polars as pl  # noqa: PLC0415

    if plan.zone is None or (resolution not in _STEP and resolution not in ("hourly", "6_hours")):
        return False
    stamps = frame.select("timestamp")
    steps = stamps.with_columns(pl.col("timestamp").dt.truncate(_step_of(resolution)))
    if low is not None and (steps.get_column("timestamp") < low).any():
        return True
    # what tells them apart is their group, and whether they pass each condition: not the hour a condition reads
    if not plan.by and not plan.time_conditions:
        return False
    return not _told_apart(stamps, plan).equals(_told_apart(steps, plan))


def keep(frame: pl.DataFrame, conditions: Sequence[Condition]) -> pl.DataFrame:
    """Keep the rows that meet every condition, a missing value never meeting one."""
    import polars as pl  # noqa: PLC0415

    if not conditions:
        return frame
    return frame.filter(pl.all_horizontal(condition_expr(c) for c in conditions))


def condition_expr(condition: Condition) -> pl.Expr:
    """Write a condition as an expression over the column it names: a missing value never matches, `!=` included."""
    import polars as pl  # noqa: PLC0415

    column = pl.col(condition.column)
    values = list(condition.values)
    if isinstance(values[0], (int, float)) and not isinstance(values[0], bool):
        # a list of whole numbers meets a column of integers of any width and a float as well (`count=90|365`)
        column = column.cast(pl.Float64)
        values = [float(v) for v in values]
    match condition.operator:
        case "=":
            expr = column.is_in(values) if len(values) > 1 else column == values[0]
        case "!=":
            expr = ~column.is_in(values) if len(values) > 1 else column != values[0]
        case "<":
            expr = column < values[0]
        case "<=":
            expr = column <= values[0]
        case ">":
            expr = column > values[0]
        case _:
            expr = column >= values[0]
    return expr.fill_null(value=False) & column.is_not_null()


# ----------------------------------------------------------------------------------------------------------------
# one series
# ----------------------------------------------------------------------------------------------------------------


@dataclass(eq=False)
class SeriesStatistics:
    """The statistics of one station's series: who it is, how much of it was searched, its groups and their statistics.

    `frame` holds the groups that are rows: the columns of `by`, each aggregate (with `<aggregate>_at` for `min`,
    `max`, `first` and `last`), `searched` and `expected`. The statistics over the groups (`over_groups`) are of all
    the series' groups before `having`, `sort` and `first` chose among them.
    """

    station_id: str
    name: str | None
    resolution: str
    dataset: str
    parameter: str
    unit: Unit
    units: dict[str, Unit]
    first: dt.datetime | None
    last: dt.datetime | None
    searched: int
    expected: int | None
    gaps: int | None
    over_groups: dict[str, dict[str, Any]]
    frame: pl.DataFrame
    #: all the groups of the series, those that are not rows included
    groups: int = 0
    not_listed: int = 0
    incomplete: int = 0
    #: how many of the incomplete groups have no value at all (GH-4614)
    incomplete_empty: int = 0
    #: the most values an incomplete group with values lacks that `max_missing` can take (at most `MAX_MISSING`; `None`:
    #: none), and whether another lacks more than that (GH-4611)
    largest_gap: int | None = None
    gap_over_limit: bool = False
    #: the groups left after `having`, before `sort` and `first` chose among them
    matched: int = 0
    #: how many groups tie with the last one shown, and are not shown (`first` is exactly N)
    tied: int = 0
    unknown_completeness: bool = False
    #: how complete the reference of the groups is (`reference`), and how many groups have no normal
    reference: dict[str, Any] | None = None
    without_normal: int = 0
    #: with `trend`, one entry for each aggregate that is a number, and each calendar month where `by` has it
    trends: list[dict[str, Any]] | None = None
    #: with `trend`, how many values each group lacks that `max_missing` let in, of all groups: the trends are of
    #: those `having`, `first` and `max_rows` leave out too
    all_lacks: list[int] | None = None

    #: it holds a frame and is mutable: unhashable
    __hash__: ClassVar[None] = None

    def __eq__(self, other: object) -> bool:
        """Compare with other statistics by their fields, the groups by what their frame holds (GH-5471)."""
        from wetterdienst.model.result import _equal_by_fields  # noqa: PLC0415

        return _equal_by_fields(self, other)


def _report_of(report: Mapping[str, Any] | None, series: _SeriesIn) -> dict[str, Any]:
    """Give the row of the report of a series, an empty one for a series the report has no row for."""
    if report is not None:
        return dict(report)
    return {
        "name": None,
        "searched": 0,
        "expected": None,
        "gaps": None,
        "first": None,
        "last": None,
        "station_id": series.station_id,
    }


@dataclass(frozen=True)
class _SeriesIn:
    """A series as the walk hands it over: who it is, what its parameter allows, and its readings with a value."""

    station_id: str
    resolution: str
    dataset: str
    parameter: str
    meta: SeriesMeta
    frame: pl.DataFrame
    forecast: bool = False


def reduce_series(  # noqa: C901, PLR0915
    plan: StatisticsPlan,
    series: _SeriesIn,
    report: Mapping[str, Any] | None,
    window: tuple[dt.datetime | None, dt.datetime | None],
    now: dt.datetime,
    *,
    network: str = "",
) -> SeriesStatistics:
    """Make the groups of a series and their aggregates, with the completeness of each, as the rules say.

    `report` is the row `searched_of` gave for the series: how many values it has, from when to when, and how many are
    expected. The groups are those of the window (without one, from the first value to the last, the running year
    whole): a group has a cell for each step of the resolution in its period that passes the time conditions, and
    `expected` is the number of cells. `searched` is the values present in them, `count` and the others are of those
    that also meet the value conditions.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.metadata.resolution import Resolution  # noqa: PLC0415

    units = refuse_for(plan, series.meta, series.resolution)
    row = _report_of(report, series)
    w0, w1 = window
    first_ts, last_ts = row["first"], row["last"]
    keys = list(plan.by) or ["_all"]
    calendar = {*plan.by, *(c.column for c in plan.time_conditions)}
    frame = series.frame.drop_nulls("value").sort("timestamp")
    readings = frame
    if plan.window is not None:
        # from here on a value is a window: what is searched, counted and missing is counted in windows
        frame = _windowed(frame, plan.window, series.resolution)

    looked = keep(_keyed(frame, plan.year_start, calendar, plan.zone), plan.time_conditions)
    matched = keep(looked, plan.value_conditions)
    if not plan.by:
        looked = looked.with_columns(pl.lit(0).alias("_all"))
        matched = matched.with_columns(pl.lit(0).alias("_all"))

    # ---- expected, per group: the steps of the resolution in the group's period -------------------------------------
    # `expected` is unknown where a series has more readings than steps, or fewer than one in two. With `window` a
    # step with two readings is left out, so of the first what is expected is known again and the windows that reach it
    # are missing rather than counted as complete; a coarser series has no window and stays unknown
    # values stamped off their step (00:53 in hourly data, 06:00 UTC in daily data) are in a window by their stamp: the
    # window is that of the steps whose value it holds (GH-5446). Not with a time zone, whose groups bring in no step
    held_steps = None
    if plan.zone is None and (w0 is not None or w1 is not None):
        held_steps = window_steps(series.resolution, (w0, w1), readings.get_column("timestamp"))
    unsure: list[dt.datetime] = []
    if held_steps is not None:
        # a step that is not over yet is none that may be missing
        latest = latest_complete(Resolution(series.resolution), now)
        unsure = [
            step
            for step in (held_steps.unsure_low, held_steps.unsure_high)
            if step is not None and latest is not None and step <= latest
        ]
        w0 = None if w0 is None else held_steps.low
        w1 = None if w1 is None else held_steps.high
    elif w0 is not None:
        # a window, like a zone's day, need not begin on a step: its steps are those from the first one in it, and the
        # step the first value is in where that begins before it (GH-5422)
        begins = first_step(series.resolution, w0)
        # with a time zone a step of an hour or more that begins before the window is not brought in: `expected` is
        # then unknown
        brought_in = series.resolution in _STEP or (
            plan.zone is None and series.resolution in ("hourly", "6_hours", "daily")
        )
        if brought_in and first_ts is not None and first_ts >= w0:
            step = _counted_step(plan, series.resolution, first_ts)
            if step is not None:
                begins = min(begins, step)
        w0 = begins
    # the series has no `expected` where a step is unsure, though its groups without such a step do (GH-5446): its
    # `gaps` then still say that it has no more readings than steps and is not coarser
    known = not _split_from_steps(frame, plan, series.resolution, w0) and (
        row["expected"] is not None
        or (bool(unsure) and row["gaps"] is not None)
        or (plan.window is not None and not series.forecast and not _coarser(readings, series.resolution))
    )
    expected = cells = None
    if known and (first_ts is not None or w0 is not None):
        period = _period(plan, series.resolution, (w0, w1), first_ts=first_ts, last_ts=last_ts, now=now)
        if period is not None:
            cells = _cells(series.resolution, period[0], period[1], own_stamp=period[2], zone=plan.zone)
            if plan.zone and series.resolution in _STEP:
                cells = _torn_by_step(cells, _STEP[series.resolution], plan, calendar)
            cells = keep(_keyed(cells, plan.year_start, calendar, plan.zone), plan.time_conditions)
            if not plan.by:
                cells = cells.with_columns(pl.lit(0).alias("_all"))
            # a group is a period with a step inside the window (without one, inside the values): the months of a year
            # the window cuts that lie outside it are no groups, not groups without a value
            low = w0 if w0 is not None else first_ts
            high = w1 if w1 is not None else (last_ts if w0 is None else None)
            inside = pl.lit(value=True)
            # the last step of a cell: the cell's own stamp but where a cell holds several
            minutes = _STEP.get(series.resolution)
            reaches = pl.col("timestamp")
            if minutes:
                reaches += (pl.col("_w") - 1) * pl.duration(minutes=minutes)
            if low is not None:
                # a cell begins where its step does: the day of a value dated 06:00 begins at 00:00, before the value.
                # A month or a year the window begins inside has passed, as a window counts them: its cell is not
                # inside, unless the period begins at a value's own stamp, which that month or year holds
                calendar_step = series.resolution in ("monthly", "annual")
                from_window = w0 is not None
                held = pl.col("timestamp")
                if calendar_step and from_window:
                    lower = _ceil(series.resolution, low)
                elif minutes:
                    # a cell is stamped at its first step and holds the rest of its hour, with a zone of its quarter:
                    # it belongs where its last step is not before the step of `low`
                    lower = _on_the_clock(low, minutes, up=False)
                    held = reaches
                else:
                    lower = _floor(series.resolution, low)
                inside &= held >= lower
            if high is not None:
                inside &= pl.col("timestamp") <= high
            expected = (
                cells.group_by(keys)
                .agg(
                    pl.col("_w").sum().alias("expected"),
                    pl.col("timestamp").min().alias("_cmin"),
                    reaches.max().alias("_cmax"),
                    inside.any().alias("_inside"),
                )
                # a period that has not begun (December of the running year) is no group
                .filter((pl.col("_cmin") <= now) & pl.col("_inside"))
                .drop("_inside")
            )
    # where `expected` is known, the groups that hold a reading are rows, also those `window` leaves without a value
    # (GH-5436), with a null `expected` where none of their steps is counted. Where it is not known (a forecast, a
    # coarser series, readings that fall elsewhere than their steps) a group is made of values
    held = looked
    if plan.window is not None and expected is not None:
        held = keep(_keyed(readings, plan.year_start, calendar, plan.zone), plan.time_conditions)
        if not plan.by:
            held = held.with_columns(pl.lit(0).alias("_all"))
    searched_by = (
        held.select(keys)
        .unique(maintain_order=True)
        .with_columns(pl.lit(value=True).alias("_held"))
        .join(looked.group_by(keys).agg(pl.len().cast(pl.Int64).alias("searched")), on=keys, how="left")
    )
    if expected is not None:
        base = expected.join(searched_by, on=keys, how="full", coalesce=True)
    else:
        base = searched_by.with_columns(pl.lit(None, pl.Int64).alias("expected"))
    base = base.with_columns(pl.col("searched").fill_null(0).cast(pl.Int64), pl.col("expected").cast(pl.Int64))
    # a group with more values than steps (a source finer than its resolution): how many it should have is not known
    base = base.with_columns(
        pl.when(pl.col("searched") > pl.col("expected")).then(None).otherwise(pl.col("expected")).alias("expected")
    )
    # a group with a step the window may or may not hold the value of: it is judged by the steps it surely holds, and
    # told without `expected`
    if unsure and expected is not None and "year" not in plan.by:
        steps = pl.DataFrame({"timestamp": unsure}, schema={"timestamp": pl.Datetime("us", "UTC")})
        steps = keep(_keyed(steps, plan.year_start, calendar, plan.zone), plan.time_conditions)
        if not plan.by:
            steps = steps.with_columns(pl.lit(0).alias("_all"))
        of_unsure = steps.select(keys).unique().with_columns(pl.lit(value=True).alias("_unsure"))
        base = base.join(of_unsure, on=keys, how="left", maintain_order="left")
    else:
        base = base.with_columns(pl.lit(None, pl.Boolean).alias("_unsure"))

    # ---- the runs, only where asked for ----------------------------------------------------------------------------
    limit = plan.max_missing_run
    runs = "longest_run" in plan.aggregate
    stretches = None
    if (limit is not None or runs) and expected is not None and cells is not None:
        stretches = _stretches(cells, keys, series.resolution, plan.zone)
    if limit is not None:
        if stretches is None:
            base = base.with_columns(pl.lit(None, pl.Int64).alias("missing_run"))
        else:
            base = base.join(_missing_runs(stretches, looked, keys, series.resolution, plan.zone), on=keys, how="left")
            known_run = pl.when(pl.col("expected").is_not_null()).then(pl.col("missing_run"))
            base = base.with_columns(known_run.alias("missing_run"))

    # ---- the aggregates, of the values that count ------------------------------------------------------------------
    if matched.height:
        base = base.join(
            matched.group_by(keys).agg(_aggregates(plan, flags="quality_flags" in matched.columns)), on=keys, how="left"
        )
    if runs and stretches is not None and matched.height:
        base = base.join(_longest_runs(stretches, matched, keys, series.resolution, plan.zone), on=keys, how="left")
    for column in ("_matched", *plan.aggregate, *(f"{a}_at" for a in plan.aggregate if a in DATED)):
        if column not in base.columns:
            dtype = pl.Datetime("us", "UTC") if column.endswith("_at") else pl.Float64
            base = base.with_columns(pl.lit(None, pl.UInt32 if column == "_matched" else dtype).alias(column))
    if plan.window is not None and "quality_flags" in readings.columns:
        base = _doubted_in_windows(base, readings, plan, series.resolution, network)
    for column, dtype in _hidden_columns(plan).items():
        if column not in base.columns:
            base = base.with_columns(pl.lit(None, dtype).alias(column))
    base = base.with_columns(pl.col("_matched").fill_null(0))

    # ---- completeness: an incomplete group has no statistic --------------------------------------------------
    # a group with no value at all is never complete, whatever `max_missing` is (rule 5, GH-4614): nothing was looked
    # at. Otherwise a group whose `expected` is null counts as complete
    no_value = pl.col("searched") == 0
    too_many = (pl.col("expected") - pl.col("searched")) > plan.max_missing
    if limit is not None:
        too_many = too_many.fill_null(value=False) | (pl.col("missing_run") > limit)
    incomplete = (no_value | too_many).fill_null(value=False)
    exprs = []
    for name in plan.aggregate:
        if name == "count":
            exprs.append(pl.when(no_value).then(None).otherwise(pl.col("_matched")).cast(pl.Int64).alias("count"))
        elif name == "longest_run":
            # 0 where no value meets the conditions; null where nothing was looked at, or where it is not known which
            # values follow one another (`expected` is null)
            unknown = no_value | pl.col("expected").is_null()
            exprs.append(pl.when(unknown).then(None).otherwise(pl.col(name).fill_null(0)).cast(pl.Int64).alias(name))
            exprs.append(pl.when(unknown).then(None).otherwise(pl.col(f"{name}_at")).alias(f"{name}_at"))
        elif _is_statistic(name):
            none_matched = pl.when(pl.col("_matched") == 0).then(0.0 if name == "sum" else None).otherwise(pl.col(name))
            # rounded where it is made, so that two sums that differ in the last bit of a float tie
            exprs.append(
                without_negative_zero(pl.when(incomplete).then(None).otherwise(none_matched).round(6)).alias(name)
            )
    base = base.with_columns([*exprs, incomplete.alias("_incomplete"), (~incomplete).cast(pl.Int8).alias("complete")])

    # ---- which groups are rows: not the periods before the first value or after the last -----------------------------
    total = base.height
    not_listed = 0
    if first_ts is None:
        not_listed, base = base.height, base.head(0)
    elif "_cmin" in base.columns:
        # the record begins with the step its first value is in: a group that holds that step, or a reading, is a row,
        # whatever of it `window` or `filter` leaves without a value
        begins = _counted_step(plan, series.resolution, first_ts) or first_ts
        outside = (
            no_value
            & pl.col("_held").is_null()
            & ((pl.col("_cmax") < begins) | (pl.col("_cmin") > max(last_ts, begins)))
        )
        not_listed = int(base.select(outside.sum()).item())
        base = base.filter(~outside)
    base = base.sort(keys, maintain_order=True)

    # ---- the statistics over the groups, before having, sort and first ----------------------------------------------
    over: dict[str, dict[str, Any]] = {}
    for name in plan.aggregate:
        if name in ("earliest", "latest"):
            continue
        # only complete groups with a value: a running year's count is a lower bound, no year's count
        usable = base.filter(~pl.col("_incomplete")).get_column(name).drop_nulls()
        over[name] = {
            "groups": total,
            "usable": usable.len(),
            "min": _number(usable.min()),
            "max": _number(usable.max()),
            "mean": _number(usable.mean()),
        }
    trends = _trends(plan, base, series.meta, units, now) if plan.trend else None
    all_lacks = None
    if plan.trend:
        # only a group with a number to its name takes part in a trend
        numbers = [name for name in plan.aggregate if name not in ("earliest", "latest")]
        all_lacks = _lacks(base.filter(pl.any_horizontal(pl.col(name).is_not_null() for name in numbers)))
    base = base.drop("_matched", "_all", "_cmin", "_cmax", "_held", strict=False)
    selected = [*plan.by, *_aggregate_columns(plan), "searched", "expected", *_run_columns(plan), "complete"]
    selected += ["_incomplete", "_unsure"]
    selected += _hidden_columns(plan)
    base = base.select(selected)
    largest_gap, gap_over_limit = _largest_gap(base)
    unsure_of = pl.col("_unsure").fill_null(value=False)
    # what a group that is complete with a gap lacks is kept beside it, for `gaps-allowed` after `expected` is gone
    gap = pl.col("expected") - pl.col("searched")
    lacked = unsure_of & ~pl.col("_incomplete") & (pl.col("searched") > 0) & (gap > 0)
    if unsure:
        base = base.with_columns(pl.when(lacked).then(gap).alias("_lacked"))
    base = base.with_columns(
        pl.when(~unsure_of).then(pl.col(name)).alias(name) for name in ("expected", *_run_columns(plan))
    )
    # a group of unknown completeness counts as complete; one that lacks more than `max_missing` of the steps it surely
    # holds is not unknown, only its number is
    unknown = base.filter(
        pl.col("expected").is_null() & (pl.col("searched") > 0) & ~(unsure_of & pl.col("_incomplete"))
    )
    base = base.drop("_unsure")
    return SeriesStatistics(
        station_id=series.station_id,
        name=row["name"],
        resolution=series.resolution,
        dataset=series.dataset,
        parameter=series.parameter,
        unit=series.meta.unit_of,
        units={a: u for a, u in units.items() if u is not None and u != series.meta.unit_of},
        first=first_ts,
        last=last_ts,
        searched=int(row["searched"]),
        expected=row["expected"],
        gaps=row["gaps"],
        over_groups=over,
        trends=trends,
        all_lacks=all_lacks,
        frame=base,
        groups=total,
        not_listed=not_listed,
        incomplete=int(base.get_column("_incomplete").sum()),
        incomplete_empty=int(base.select((pl.col("_incomplete") & (pl.col("searched") == 0)).sum()).item()),
        largest_gap=largest_gap,
        gap_over_limit=gap_over_limit,
        matched=base.height,
        # a series with values of which no window is complete has no group to say so: without it the answer of a source
        # coarser than its resolution would be empty without a word
        unknown_completeness=bool(unknown.height)
        or (plan.window is not None and not known and first_ts is not None and frame.is_empty()),
    )


def _lacks(frame: pl.DataFrame) -> list[int]:
    """Give how many values each group lacks that is complete only because `max_missing` allows it."""
    import polars as pl  # noqa: PLC0415

    if frame.is_empty() or "expected" not in frame.columns:
        return []
    gap = pl.col("expected") - pl.col("searched")
    known = pl.when(~pl.col("_incomplete") & (pl.col("searched") > 0) & (gap > 0)).then(gap)
    # a group told without `expected` has what it lacks beside it (GH-5446)
    lacks = pl.coalesce(known, pl.col("_lacked")) if "_lacked" in frame.columns else known
    return frame.select(lacks.alias("lacks")).drop_nulls().get_column("lacks").to_list()


def _over(plan: StatisticsPlan, base: pl.DataFrame, now: dt.datetime) -> pl.Series:
    """Tell for each group whether its year, or its month of the year, has passed."""
    import polars as pl  # noqa: PLC0415

    ends = []
    for row in base.iter_rows(named=True):
        if "month" in plan.by:
            # the calendar year a month of a season is in: its first months lie in the year before the one named
            year = row["year"] - (1 if plan.year_start > 1 and row["month"] >= plan.year_start else 0)
            after = dt.datetime(min(year + (row["month"] == 12), 9999), row["month"] % 12 + 1, 1, tzinfo=dt.UTC)
            if plan.zone is not None:
                after = localize(after.replace(tzinfo=None), plan.zone)
            ends.append(after <= now)
        else:
            ends.append(_season_bounds(row["year"], plan.year_start, plan.zone)[1] < now)
    return pl.Series(ends, dtype=pl.Boolean)


def _whole_edges(plan: StatisticsPlan, base: pl.DataFrame) -> pl.Series:
    """Tell which groups are no cut first or last year: those lack over 1 in 10 of the usual number of values.

    For each calendar month with `month` in `by`. The number of values is compared, not the dates, so that a `filter`,
    a winter or a source coarser than its resolution need no rule of their own. A year with a gap between the first
    and the last stays.
    """
    import polars as pl  # noqa: PLC0415

    of = [pl.col("month")] if "month" in plan.by else [pl.lit(0)]
    place = pl.int_range(pl.len()).over(*of)
    edge = (place == 0) | (place == pl.len().over(*of) - 1)
    usual = pl.col("searched").median().over(*of)
    # more than one value too: of 3 readings in a February, one fewer is no cut year
    few = (pl.col("searched") < 0.9 * usual) & (usual - pl.col("searched") > 1)
    # the groups without a value are neither edges nor part of what is usual
    held = base.with_row_index("_row").filter(pl.col("searched") > 0)
    cut = set(held.filter(edge & few).get_column("_row").to_list())
    return pl.Series([row not in cut for row in range(base.height)], dtype=pl.Boolean)


def _trends(
    plan: StatisticsPlan, base: pl.DataFrame, meta: SeriesMeta, units: Mapping[str, Unit | None], now: dt.datetime
) -> list[dict[str, Any]]:
    """Make the trends of a series from its groups, those `over_groups` is made of: complete, with a value.

    `base` holds all the groups of the series in the order of `by`, so the years of each month ascend.
    """
    import polars as pl  # noqa: PLC0415

    months = base.get_column("month").unique().sort().to_list() if "month" in plan.by else [None]
    # where it is not known how many values a group should have, it counts as complete: a year that is not over, or one
    # the window or the record cuts short, would be a year of the trend with its January alone, so it is left out.
    # Where it is known, completeness has decided
    base = base.filter(pl.col("expected").is_not_null() | (_over(plan, base, now) & _whole_edges(plan, base)))
    trends = []
    for name in plan.aggregate:
        if name in ("earliest", "latest"):
            continue
        usable = base.filter(~pl.col("_incomplete") & pl.col(name).is_not_null())
        # a number of values or of steps has no unit, as its column has none
        unit = None if name in ("count", "longest_run") else units.get(name) or meta.unit_of
        for month in months:
            of_month = usable if month is None else usable.filter(pl.col("month") == month)
            trends.append(
                {
                    "aggregate": name,
                    **({} if month is None else {"month": int(month)}),
                    "unit": unit.name if unit else None,
                    "unit_symbol": unit.symbol if unit else None,
                    **trend_method.trend_of(of_month.get_column("year").to_list(), of_month.get_column(name).to_list()),
                }
            )
    return trends


def _largest_gap(base: pl.DataFrame) -> tuple[int | None, bool]:
    """Give the most values an incomplete group with values lacks that `max_missing` takes, and whether one lacks more.

    The first is `None` where there is none. A group with no value at all has no `mean`, `sum` or percentile whatever
    `max_missing` is, so it is not asked about; an incomplete group has a known `expected` (a group whose `expected` is
    not known counts as complete, and has a value). A gap over `MAX_MISSING` is no gap a `max_missing` allows.
    """
    import polars as pl  # noqa: PLC0415

    gaps = base.filter(pl.col("_incomplete") & (pl.col("searched") > 0)).select(
        (pl.col("expected") - pl.col("searched")).alias("gap")
    )
    reachable = gaps.filter(pl.col("gap") <= MAX_MISSING)
    most = int(reachable.select(pl.col("gap").max()).item()) if reachable.height else None
    return most, reachable.height < gaps.height


def _flags_of(aggregate: str) -> str:
    """Name the hidden column that holds the flags of the reading a `min` or a `max` is attained at."""
    return f"_{aggregate}_flags"


def _run_columns(plan: StatisticsPlan) -> list[str]:
    """Name the column of the longest run of missing values, which a group has only where a limit on it is asked."""
    return [] if plan.max_missing_run is None else ["missing_run"]


def _hidden_columns(plan: StatisticsPlan) -> dict[str, type[pl.DataType] | pl.DataType]:
    """Name the hidden columns of a group: the flags of the readings its `min` and `max` are attained at.

    With `window`, the flags are those of one reading of the window, and its value and stamp are kept beside them.
    """
    import polars as pl  # noqa: PLC0415

    columns: dict[str, type[pl.DataType] | pl.DataType] = {}
    for name in plan.aggregate:
        if name in ("min", "max"):
            columns[_flags_of(name)] = pl.String
            if plan.window is not None:
                columns[f"_{name}_of"] = pl.Float64
                columns[f"_{name}_of_at"] = pl.Datetime("us", "UTC")
    return columns


def _aggregate_columns(plan: StatisticsPlan) -> list[str]:
    """Give the columns the aggregates make, in the order they are asked for, a dated one followed by its date."""
    columns: list[str] = []
    for name in plan.aggregate:
        columns.append(name)
        if name in DATED:
            columns.append(f"{name}_at")
    return columns


def _aggregates(plan: StatisticsPlan, *, flags: bool = False) -> list[pl.Expr]:
    """Write the aggregates of a group of the values that count, which are in the order of their time.

    With `flags` the `quality_flags` of the reading that attains a `min` or a `max` go with it, as `_min_flags` and
    `_max_flags` (`extreme-flagged`, GH-4574); they are no column of the answer.
    """
    import polars as pl  # noqa: PLC0415

    value, stamp = pl.col("value"), pl.col("timestamp")
    out: list[pl.Expr] = [pl.len().alias("_matched")]
    for name in plan.aggregate:
        if (quantile := quantile_of(name)) is not None:
            # linear between the two nearest ranks, the (1 + p (n - 1))-th of n values (WMO-No. 1203, 4.5)
            out.append(value.quantile(quantile, interpolation="linear").alias(name))
        elif name == "mean":
            out.append(value.mean().alias("mean"))
        elif name == "sum":
            out.append(value.sum().alias("sum"))
        elif name in ("min", "max"):
            extreme = value.min() if name == "min" else value.max()
            out.append(extreme.alias(name))
            # a tie gives the earliest date
            out.append(stamp.filter(value == extreme).first().alias(f"{name}_at"))
            if flags:
                out.append(pl.col("quality_flags").filter(value == extreme).first().alias(_flags_of(name)))
        elif name in ("earliest", "latest"):
            out.append((value.first() if name == "earliest" else value.last()).alias(name))
            out.append((stamp.first() if name == "earliest" else stamp.last()).alias(f"{name}_at"))
    return out


def _number(value: Any) -> float | None:  # noqa: ANN401
    """Round a statistic over the groups to the six decimals an answer keeps; None stays none."""
    return None if value is None else number_without_negative_zero(round(float(value), 6))


def _period(
    plan: StatisticsPlan,
    resolution: str,
    window: tuple[dt.datetime | None, dt.datetime | None],
    *,
    first_ts: dt.datetime | None,
    last_ts: dt.datetime | None,
    now: dt.datetime,
) -> tuple[dt.datetime, dt.datetime, bool] | None:
    """Give the period the cells of a series are counted over, None where it has none (rule 3 of the completeness).

    The third member says whether the period begins at a value's own stamp (and not at the start of a window); for steps
    finer than an hour also where the window starts inside the step of the first value.

    With a `year` in `by`: the years (or seasons) of the window, whole, and cut neither by the window nor by the record
    nor by today, so that a year that the window cuts, or that is not over, is incomplete. Without a `year`: from the
    start of the window (without one: the first value) to its end (without one: the last value) and not past the last
    complete step
    of the resolution, but never narrower than the values found: as `searched_of` counts, so that one group over the
    whole series has the `expected` of the series.
    """
    w0, w1 = window
    if "year" in plan.by:
        start_at, end_at = (w0, w1 or now) if w0 is not None else (first_ts, last_ts)
        if start_at is None or end_at is None:
            return None
        zone = plan.zone
        first_season = _season_year(*_local_month(start_at, zone), plan.year_start)
        low = _season_bounds(first_season, plan.year_start, zone)[0]
        last_season = _season_year(*_local_month(end_at, zone), plan.year_start)
        high = _season_bounds(last_season, plan.year_start, zone)[1]
        if zone is not None:
            low = first_step(resolution, low)
        return (low, high, False) if low <= high else None
    from wetterdienst.metadata.resolution import Resolution  # noqa: PLC0415

    latest = latest_complete(Resolution(resolution), now)
    has_window = w0 is not None and latest is not None and w0 <= latest
    if first_ts is None or last_ts is None:
        if not has_window or w0 is None or latest is None:
            return None
        return w0, min(w1 or latest, latest), False
    low, high = first_ts, last_ts
    if has_window and w0 is not None and latest is not None:
        low = min(w0, first_ts)
        high = max(min(w1 or latest, latest), last_ts)
    minutes = _STEP.get(resolution)
    if minutes:
        # the step the first value is in counts too where it begins before the window does
        step = _counted_step(plan, resolution, first_ts)
        return low, high, step is not None and step <= low
    return low, high, low == first_ts


# ----------------------------------------------------------------------------------------------------------------
# having, sort and first
# ----------------------------------------------------------------------------------------------------------------


def _with_station(frame: pl.DataFrame, station_id: str) -> pl.DataFrame:
    """Give the groups of a series a `station_id` column, which `sort` may name."""
    import polars as pl  # noqa: PLC0415

    return frame.with_columns(pl.lit(station_id).alias("station_id"))


def _ordered(plan: StatisticsPlan, frame: pl.DataFrame) -> pl.DataFrame:
    """Put the groups in the order of `sort`: a null last, then the columns of `by` and the station tell ties apart."""
    columns = [key.column for key in plan.sort]
    tail = [c for c in (*plan.by, "station_id") if c in frame.columns and c not in columns]
    return frame.sort(
        [*columns, *tail],
        descending=[*(key.descending for key in plan.sort), *([False] * len(tail))],
        nulls_last=True,
        maintain_order=True,
    )


def _first_of(plan: StatisticsPlan, frame: pl.DataFrame, *, exact: bool) -> tuple[pl.DataFrame, int]:
    """Keep the first `first` groups of the `sort` order, and say how many more tie with the last one kept.

    `exact` keeps exactly N (the ties are ordered by the columns of `by` and the station); without it every group that
    ties with the N-th is kept, which is what a pool of candidates must keep until the stations are all read (a
    group worse than the N-th of some stations cannot be the N-th of all of them, one that ties with it can).
    A group whose sort column is null has no place in the order and is not kept.
    """
    import polars as pl  # noqa: PLC0415

    assert plan.first is not None  # noqa: S101
    columns = [key.column for key in plan.sort]
    ranked = _ordered(plan, frame.drop_nulls(subset=columns))
    if ranked.is_empty():
        return ranked, 0
    row = pl.int_range(pl.len())
    starts_run = pl.any_horizontal([pl.col(c).ne_missing(pl.col(c).shift(1)) for c in columns]) | (row == 0)
    run_start = pl.when(starts_run).then(row).otherwise(None).forward_fill()
    tied = int(ranked.select(((run_start < plan.first) & (row >= plan.first)).sum()).item())
    if exact:
        return ranked.head(plan.first), tied
    return ranked.filter(run_start < plan.first), tied


def _having(plan: StatisticsPlan, frame: pl.DataFrame) -> pl.DataFrame:
    """Keep the groups that meet every condition of `having`."""
    return keep(frame, plan.having)


# ----------------------------------------------------------------------------------------------------------------
# the walk's side: a run feeds on stations, a result comes out
# ----------------------------------------------------------------------------------------------------------------


def _now() -> dt.datetime:
    """Give the moment a group is judged over: the one place a test sets the clock."""
    return dt.datetime.now(dt.UTC)


class StatisticsRun:
    """The statistics of a walk of stations: one station at a time goes in, only its groups stay.

    Built by `for_stations` from a stations result (the parameters of the request, the options, the window), and fed
    by the walk of `TimeseriesValues` (`add_station`), which hands over each station's frame and lets it go. Each
    series is reduced at once to its groups; with `per=station` `having`, `sort` and `first` are applied then, so that
    what stays is what the answer holds; with `per=none` the candidates of each parameter stay, cut to those that can
    still be among the first N as the stations arrive (`_compact`). `finish` makes the result.
    """

    def __init__(
        self,
        plan: StatisticsPlan,
        parameters: Mapping[tuple[str, str, str], SeriesMeta],
        window: tuple[dt.datetime | None, dt.datetime | None],
        *,
        forecast: bool = False,
        held_groups_limit: int | None = None,
        names: Mapping[str, str | None] | None = None,
        network: str = "",
    ) -> None:
        """Hold the plan, the parameters by (resolution, dataset, parameter), the window and the held-groups limit."""
        self.plan = plan
        self.parameters = parameters
        self.window = window
        self.forecast = forecast
        self.limit = held_groups_limit
        self.names = names
        self.network = network
        self.series: list[SeriesStatistics] = []
        self.now = _now()
        self._held = 0
        self._since_compaction = 0
        #: per parameter under `per=none`: the key of the N-th group at the last compaction, and how many groups that
        #: dropped have it too (they tie with the N-th, whatever comes later)
        self._carried: dict[tuple[str, str, str], tuple[tuple[Any, ...], int]] = {}

    @classmethod
    def for_stations(
        cls,
        stations: StationsResult,
        plan: StatisticsPlan,
        *,
        unit_of: Callable[[ParameterModel], Unit],
        held_groups_limit: int | None = None,
    ) -> StatisticsRun:
        """Build the run of a request from its stations result: the parameters by name as the answer writes it."""
        from wetterdienst.model.series_report import station_names  # noqa: PLC0415

        options = stations.options
        if not options.tidy:
            raise RowSelectionRefusedError(
                "`statistics` needs the long shape, where a row is one value of one parameter; the request is wide. "
                "Ask with shape=long."
            )
        plan = plan.bound(ParameterNames.of(stations.parameters, humanize=options.humanize))
        if plan.reference is not None and stations.request.metadata.kind == "forecast":
            raise RowSelectionRefusedError("Invalid `reference`: a forecast has no years to make a normal of.")
        # again: a condition written with a parameter's name is a condition on `value` only now
        reference_period.check_plan(plan)
        parameters: dict[tuple[str, str, str], SeriesMeta] = {}
        units: dict[str, str] = {}
        for parameter in stations.parameters:
            name = parameter.name if options.humanize else parameter.name_original
            key = (parameter.dataset.resolution.name, parameter.dataset.name.lower(), name)
            meta = SeriesMeta.of(parameter, unit_of(parameter))
            parameters.setdefault(key, meta)
            units.setdefault(meta.unit_symbol, parameter.name)
            # what a parameter cannot do with the options is told before any download, not at a station with rows
            refuse_for(plan, meta, parameter.dataset.resolution.name)
        if plan.value_conditions and len(units) > 1:
            listed = "; ".join(f"{name} in {unit}" for unit, name in units.items())
            raise RowSelectionRefusedError(
                "A `filter` on `value` has one number for every parameter of the request, which are not in one unit "
                f"({listed}). Name one parameter in `parameters`, e.g. daily/climate_summary/temperature_air_min_2m, "
                "or filter on `year`, `month`, `day` and `hour` only."
            )
        return cls(
            plan,
            parameters,
            (stations.start, stations.end),
            forecast=stations.request.metadata.kind == "forecast",
            held_groups_limit=held_groups_limit,
            names=station_names(stations.df),
            network=_network_of(stations),
        )

    def meta_of(self, resolution: str, dataset: str, parameter: str) -> SeriesMeta:
        """Give what the request knows of a series' parameter, as the answer names it."""
        found = self.parameters.get((resolution, dataset, parameter))
        if found is None:
            found = next(
                (m for (r, _, p), m in self.parameters.items() if r == resolution and p == parameter),
                None,
            )
        if found is None:
            message = f"`{parameter}` of {resolution}/{dataset} is not a parameter of this request"
            raise RowSelectionRefusedError(message)
        return found

    def add_station(
        self,
        df: pl.DataFrame,
        searched: pl.DataFrame,
        reference: tuple[pl.DataFrame, pl.DataFrame] | None = None,
    ) -> None:
        """Reduce the series of one station's long frame to their groups, and let the frame go.

        `searched` is the report of the station's series (`searched_of`). With `reference`, `reference` is the
        station's frame of the reference years and its report; with `normals` it is `df` that holds those years.
        Raises `GroupsOverLimitError` where the groups held are more than the limit.
        """
        keys = ["resolution", "dataset", "parameter"]
        reports = {(r["resolution"], r["dataset"], r["parameter"]): r for r in searched.iter_rows(named=True)}
        reference_frames = reference[0].partition_by(keys, as_dict=True) if reference is not None else {}
        reference_reports = (
            {tuple(r[k] for k in keys): r for r in reference[1].iter_rows(named=True)} if reference is not None else {}
        )
        for key, frame in df.partition_by(keys, as_dict=True, maintain_order=True).items():
            resolution, dataset, parameter = (str(part) for part in key)
            station_id = str(frame.get_column("station_id")[0])
            columns = ["timestamp", "value", *(["quality_flags"] if "quality_flags" in frame.columns else [])]
            series = _SeriesIn(
                station_id,
                resolution,
                dataset,
                parameter,
                self.meta_of(resolution, dataset, parameter),
                frame.select(columns),
                forecast=self.forecast,
            )
            if self.plan.normals:
                if reference is not None:
                    of_reference = reference_frames.get(key)
                    readings = series.frame.clear() if of_reference is None else of_reference.select(columns)
                    series = replace(series, frame=readings)
                    reports.pop(key, None)
                    if key in reference_reports:
                        reports[key] = reference_reports[key]
                stats = reference_period.normals_series(self.plan, series, reports.get(key), self.now)
            else:
                stats = reduce_series(self.plan, series, reports.get(key), self.window, self.now, network=self.network)
                if reference is not None:
                    of_reference = reference_frames.get(key)
                    readings = series.frame.clear() if of_reference is None else of_reference.select(columns)
                    reference_series = replace(series, frame=readings)
                    reference_period.compare(self.plan, stats, reference_series, reference_reports.get(key), self.now)
            self._keep(stats)
        if self.limit and self._held > self.limit and not self.plan.per_station and self.plan.first:
            # the candidates are cut to the first N before the limit says they are too many: only what cannot be among
            # the first N is let go
            self._compact()
        if self.limit and self._held > self.limit:
            raise GroupsOverLimitError(self._held, self.limit)

    def _keep(self, stats: SeriesStatistics) -> None:
        """Choose among a series' groups as far as its own series decides, and hold what is left."""
        frame = _having(self.plan, stats.frame)
        stats.matched = frame.height
        if self.plan.per_station:
            frame, tied = self._choose(stats, frame)
            stats.tied = tied
        stats.frame = frame
        self._held += frame.height
        self._since_compaction += frame.height
        self.series.append(stats)
        if (
            not self.plan.per_station
            and self.plan.first
            and self._since_compaction > max(4 * self.plan.first, COMPACT_GROUPS)
        ):
            self._compact()

    def _choose(self, stats: SeriesStatistics, frame: pl.DataFrame) -> tuple[pl.DataFrame, int]:
        """Put one series' groups in the order of `sort` and keep its first N, exactly, with how many more tie."""
        if not self.plan.sort:
            return frame, 0
        frame = _with_station(frame, stats.station_id)
        if self.plan.first is not None:
            frame, tied = _first_of(self.plan, frame, exact=True)
        else:
            frame, tied = _ordered(self.plan, frame), 0
        return frame.drop("station_id"), tied

    def _by_parameter(self) -> dict[tuple[str, str, str], list[SeriesStatistics]]:
        """Group the series that compete under `per=none`: the stations of one parameter."""
        groups: dict[tuple[str, str, str], list[SeriesStatistics]] = {}
        for stats in self.series:
            groups.setdefault((stats.resolution, stats.dataset, stats.parameter), []).append(stats)
        return groups

    def _across(self, *, final: bool) -> int:
        """Keep the first N over the stations of each parameter (`per=none`), and give how many more tie.

        Exactly N, in the order of `sort`: what is dropped cannot come back, so the number of dropped groups that have
        the key of the N-th is carried (`_carried`) and counted as tying with it as long as the N-th key is the same.
        `final` also ranks the groups.
        """
        import polars as pl  # noqa: PLC0415

        tied_total = 0
        columns = [key.column for key in self.plan.sort]
        for parameter, members in self._by_parameter().items():
            pool = pl.concat(
                [
                    _with_station(m.frame, m.station_id).with_columns(pl.lit(index).alias("_s"))
                    for index, m in enumerate(members)
                ],
                how="diagonal_relaxed",
            )
            chosen, tied = _first_of(self.plan, pool, exact=True)
            carried = self._carried.get(parameter)
            if chosen.height:
                key = tuple(chosen.row(-1, named=True)[column] for column in columns)
                before = carried[1] if carried is not None and carried[0] == key else 0
                if tied + before:
                    self._carried[parameter] = (key, tied + before)
                else:
                    self._carried.pop(parameter, None)
                tied_total += tied + before
            if final:
                # the place of each group over the stations of the parameter
                chosen = chosen.with_row_index("rank", offset=1).with_columns(pl.col("rank").cast(pl.Int64))
            for index, member in enumerate(members):
                member.frame = chosen.filter(pl.col("_s") == index).drop("_s", "station_id", strict=False)
                member.tied = 0
        self._held = sum(m.frame.height for m in self.series)
        return tied_total

    def _compact(self) -> None:
        """Drop the candidates that cannot be among the first N of their parameter, keeping the count of the ties."""
        self._across(final=False)
        self._since_compaction = 0

    def finish(
        self,
        stations: StationsResult,
        *,
        stations_read: int | None,
        data_updated_at: dt.datetime | None = None,
    ) -> StatisticsResult:
        """Settle what is left (`first` over the stations of `per=none`, `max_rows`) and make the result."""
        tied = 0
        series, left_out = self.series, []
        if not self.plan.per_station and self.plan.first:
            tied = self._across(final=True)
            series, left_out = self._in_rank_order()
        tied += sum(s.tied for s in series)
        result = StatisticsResult(
            stations=stations,
            plan=self.plan,
            series=series,
            left_out=left_out,
            window=self.window,
            stations_read=stations_read,
            tied=tied,
            data_updated_at=data_updated_at,
        )
        cap = self.plan.max_rows
        total = sum(s.frame.height for s in series)
        if cap is not None and total > cap:
            result = result.head(cap, drop_empty=not (self.plan.per_station or self.plan.trend))
            result.capped = (cap, total)
        result.warn()
        return result

    def _in_rank_order(self) -> tuple[list[SeriesStatistics], list[SeriesStatistics]]:
        """Put the series of `per=none` in the order of their best group, and leave out those that kept none.

        One parameter at a time, in the order the parameters were read: the series whose best group ranks first comes
        first. A series that kept no group is not listed (the totals still count it); with `trend` it is, last.
        """
        listed: list[SeriesStatistics] = []
        left_out: list[SeriesStatistics] = []
        for members in self._by_parameter().values():
            # with `trend` the trends are the answer for a series, whatever groups it keeps
            kept = [m for m in members if not m.frame.is_empty() or m.trends]
            left_out.extend(m for m in members if m.frame.is_empty() and not m.trends)
            kept.sort(key=_best_rank)
            listed.extend(kept)
        return listed, left_out


def gaps_allowed_of(series: Sequence[SeriesStatistics]) -> tuple[int, int, int]:
    """Count the groups of an answer that lack values and are complete only because `max_missing` allows it.

    Gives how many, the most values one lacks, and how many all lack: a running year is among them as it lacks the
    days to come. A group with no `expected` is not (nothing is known to lack), nor is one with every value.
    """
    groups = most = lacking = 0
    for s in series:
        lacks = _lacks(s.frame) if s.all_lacks is None else s.all_lacks
        if not lacks:
            continue
        groups += len(lacks)
        most = max(most, *lacks)
        lacking += sum(lacks)
    return groups, most, lacking


def _best_rank(series: SeriesStatistics) -> int:
    """Give the rank of the best group a series kept; one listed for its trends alone comes last."""
    best = series.frame.get_column("rank").min() if series.frame.height else None
    return int(best) if isinstance(best, int) else sys.maxsize


@dataclass(eq=False)
class StatisticsResult:
    """What `statistics` answers: the series with their groups, the options, the window and the totals.

    `series` is in the order the stations were read, and with `per=none` in the order of the rank of their best group
    (`rank` is the place of each group over the stations of a parameter), those that kept no group left out
    (`left_out`, which the totals count; with `trend` they are listed last). The groups of a series are in the order of
    `sort`, or by the columns of `by`.
    `df` is one row per group with the identity of its series in front of it. `to_dict`, `to_json`, `to_csv`,
    `to_ndjson` and `to_compact` write the answer, `search` the report of what was searched that the `metadata` block
    of a REST answer carries.
    """

    stations: StationsResult
    plan: StatisticsPlan
    series: list[SeriesStatistics]
    left_out: list[SeriesStatistics] = field(default_factory=list)
    window: tuple[dt.datetime | None, dt.datetime | None] = (None, None)
    stations_read: int | None = None
    tied: int = 0
    capped: tuple[int, int] | None = None
    data_updated_at: dt.datetime | None = None
    warnings_made: bool = field(default=False, repr=False, compare=False)
    #: what the call that made this result said, those of its stations first, as `ValuesResult.warnings` (GH-4895)
    warnings: list[ResponseWarning] = field(default_factory=list, repr=False, compare=False)

    #: it holds frames and is mutable: unhashable
    __hash__: ClassVar[None] = None

    def __eq__(self, other: object) -> bool:
        """Compare with another result by what it holds, as the other results do: not by its warnings (GH-5471)."""
        from wetterdienst.model.result import _equal_by_fields  # noqa: PLC0415

        return _equal_by_fields(self, other)

    def head(self, groups: int, *, drop_empty: bool = False) -> StatisticsResult:
        """Keep the first `groups` groups of the answer: by rank under `per=none`, else in the order of the answer.

        A series left with no group is dropped with `drop_empty` (and counted in the totals as every series is).
        """
        import polars as pl  # noqa: PLC0415

        if self.plan.per_station:
            left = groups
            frames = []
            for s in self.series:
                frame = s.frame.head(left)
                left -= frame.height
                frames.append(frame)
        else:
            order = {
                key: n
                for n, key in enumerate(dict.fromkeys((s.resolution, s.dataset, s.parameter) for s in self.series))
            }
            ranks = [
                s.frame.select("rank").with_columns(
                    pl.lit(n).alias("_s"), pl.lit(order[(s.resolution, s.dataset, s.parameter)]).alias("_p")
                )
                for n, s in enumerate(self.series)
            ]
            kept = pl.concat(ranks).sort("rank", "_p", "_s").head(groups) if ranks else None
            frames = (
                [
                    s.frame.filter(pl.col("rank").is_in(kept.filter(pl.col("_s") == n).get_column("rank").implode()))
                    for n, s in enumerate(self.series)
                ]
                if kept is not None
                else []
            )
        listed, dropped = [], []
        for s, frame in zip(self.series, frames, strict=True):
            (dropped if drop_empty and frame.is_empty() else listed).append(replace(s, frame=frame))
        return replace(self, series=listed, left_out=[*self.left_out, *dropped])

    @property
    def df(self) -> pl.DataFrame:
        """Give one row per group: the series, `rank` (`per=none`), the columns of `by`, the aggregates, the counts."""
        import polars as pl  # noqa: PLC0415

        frames = [
            self._identified(s, s.frame.drop("_incomplete", "_lacked", *_hidden_columns(self.plan), strict=False))
            for s in self.series
        ]
        if not frames:
            return pl.DataFrame(schema=_schema(self.plan))
        df = pl.concat(frames, how="diagonal_relaxed")
        return df if self.plan.normals else df.with_columns(pl.col("complete").cast(pl.Boolean))

    @staticmethod
    def _identified(s: SeriesStatistics, frame: pl.DataFrame) -> pl.DataFrame:
        """Put the identity of a series in front of its groups."""
        import polars as pl  # noqa: PLC0415

        identity = {
            "station_id": s.station_id,
            "resolution": s.resolution,
            "dataset": s.dataset,
            "parameter": s.parameter,
        }
        return frame.select(*(pl.lit(value).alias(key) for key, value in identity.items()), pl.all())

    def _written(self, s: SeriesStatistics) -> pl.DataFrame:
        """Give the groups of a series as the answer writes them: dates as full stamps, `complete` as a boolean.

        A date is written as every timestamp of an answer is, ISO 8601 in UTC to the microsecond with its offset
        (`format_timestamp`), whatever the resolution is: the JSON, the NDJSON and the CSV have one format for it
        (GH-4892). The compact text writes them short again (`io.compact`).
        """
        import polars as pl  # noqa: PLC0415

        from wetterdienst.util.datetime import timestamps_to_string  # noqa: PLC0415

        dated = {f"{name}_at" for name in DATED}
        columns = [
            pl.col(c).cast(pl.Boolean).alias(c) if c == "complete" else pl.col(c) for c in _group_fields(self.plan)
        ]
        return timestamps_to_string(s.frame.select(columns), [c for c in _group_fields(self.plan) if c in dated])

    def _warn_reference_incomplete(self) -> None:
        """Warn of the groups that have no normal, their reference years being too few."""
        for s in [*self.series, *self.left_out]:
            if s.without_normal:
                count_response_warning(
                    reference_period.REFERENCE_INCOMPLETE,
                    s.without_normal,
                    reference_period.incomplete_message(self.plan),
                    station=s.station_id,
                    station_name=s.name,
                )

    def _warn_trends(self) -> None:
        """Warn of what the trends of the answer leave open: what every trend has, and what some of them have."""
        if not self.plan.trend or not self.series:
            return
        warn_response(log, TREND_NOT_HOMOGENISED, TREND_NOT_HOMOGENISED_MESSAGE, level=logging.INFO)
        for s in self.series:
            trends = s.trends or []
            unavailable = sum(t["slope_per_decade"] is None for t in trends)
            count_response_warning(
                TREND_UNAVAILABLE, unavailable, TREND_UNAVAILABLE_MESSAGE, station=s.station_id, station_name=s.name
            )
            together = sum(trend_method.lag1_is_large(t["lag1"], t["n"]) for t in trends)
            count_response_warning(
                TREND_AUTOCORRELATED, together, TREND_AUTOCORRELATED_MESSAGE, station=s.station_id, station_name=s.name
            )
            zero = sum(t["slope_per_decade"] == 0 for t in trends)
            count_response_warning(
                TREND_ZERO_SLOPE, zero, TREND_ZERO_SLOPE_MESSAGE, station=s.station_id, station_name=s.name
            )

    def _warn_source_flags_unknown(self) -> None:
        """Say where the check `source` is hard and no flag of the source can be read (GH-5391).

        A parameter without codes in `model/source_flags.py` has nothing the check withholds, so its values are all
        counted, and an answer without a word would read as if they had been checked. A dataset none of whose
        parameters asked for has codes is named as a whole.
        """
        from wetterdienst.api import Wetterdienst  # noqa: PLC0415
        from wetterdienst.model.source_flags import flags_of  # noqa: PLC0415

        if self.stations.options.plausibility.source != "hard":
            return
        request = getattr(self.stations, "request", None)
        network = Wetterdienst._network_of(type(request)) or type(request).__name__  # noqa: SLF001
        asked: dict[str, dict[str, bool]] = {}
        for parameter in self.stations.parameters:
            dataset = f"{parameter.dataset.resolution.name}/{parameter.dataset.name}"
            covered = any(
                rule.parameters is None or parameter.name in rule.parameters for rule in flags_of(network, dataset)
            )
            asked.setdefault(dataset, {})[parameter.name] = covered
        unknown: list[str] = []
        for dataset, parameters in asked.items():
            without = [name for name, covered in parameters.items() if not covered]
            if len(without) == len(parameters):
                unknown.append(dataset)
            else:
                unknown += [f"{dataset}/{name}" for name in without]
        if not unknown:
            return
        warn_response(
            log,
            SOURCE_FLAGS_UNKNOWN,
            f"The check `source` in the mode `hard` leaves out nothing in {', '.join(unknown)} of {network}: no flag "
            "of the source that says a value failed its check is read there, so a value the source doubts is not left "
            "out by this check.",
        )

    def warn(self) -> None:
        """Tell what the answer leaves open as the warnings of the request being served (once per answer)."""
        if self.warnings_made:
            return
        self.warnings_made = True
        plan = self.plan
        groups, most, lacking = gaps_allowed_of(self.series)
        if groups:
            count_response_warning(
                GAPS_ALLOWED,
                groups,
                gaps_allowed_message(groups, most, lacking, plan) + _of_windows(plan),
            )
        every = [*self.series, *self.left_out]
        in_answer = sum(int(s.frame.get_column("_incomplete").sum()) for s in self.series)
        gaps = [s.largest_gap for s in every if s.largest_gap is not None]
        message = incomplete_groups_message(
            sum(s.incomplete for s in every),
            in_answer,
            plan.max_missing,
            plan.aggregate,
            max(gaps) if gaps else None,
            over_limit=any(s.gap_over_limit for s in every),
            empty=sum(s.incomplete_empty for s in every),
            run=plan.max_missing_run,
        ) + _of_windows(plan)
        for s in every:
            name = s.name
            if s.incomplete:
                count_response_warning(
                    INCOMPLETE_GROUPS,
                    s.incomplete,
                    message,
                    station=s.station_id,
                    station_name=name,
                )
            if s.not_listed:
                count_response_warning(
                    NO_VALUES_IN_GROUPS,
                    s.not_listed,
                    NO_VALUES_IN_GROUPS_MESSAGE,
                    station=s.station_id,
                    station_name=name,
                )
            if s.unknown_completeness:
                unknown = _unknown_message(plan)
                count_response_warning(COMPLETENESS_UNKNOWN, 1, unknown, station=s.station_id, station_name=name)
        self._warn_reference_incomplete()
        self._warn_trends()
        self._warn_source_flags_unknown()
        self._warn_flagged_extremes()
        if self.tied:
            warn_response(
                log,
                TIES_NOT_SHOWN,
                f"{self.tied:,} more {'groups tie' if self.tied != 1 else 'group ties'} with the last one shown (the "
                "same value of every `sort` column) and "
                f"{'are' if self.tied != 1 else 'is'} not shown: `first` keeps exactly N, in the order of `by` and "
                "then of the station. Add a second `sort` column, or raise `first`.",
                level=logging.INFO,
            )
        if self.capped is not None:
            returned, matched = self.capped
            warn_response(
                log,
                ROWS_CAPPED,
                f"{returned:,} of {matched:,} groups are returned: `max_rows` is {plan.max_rows}. The groups are the "
                f"{'best by rank' if not plan.per_station else 'first in the order of the answer'}, and "
                "the search totals count all that matched.",
                level=logging.INFO,
            )
        self.warnings = recorded_warnings()

    def _warn_flagged_extremes(self) -> None:
        """Tell the groups of the answer whose `min` or `max` is a reading that is flagged as doubtful (GH-4574).

        Of the groups the answer holds, after `having`, `sort`, `first` and `max_rows`: a group that is not `complete`
        still reports its extremes (only its `mean`, `sum` and percentiles are null), so this does not depend on
        `incomplete-groups` and both are told. Nothing for an `aggregate` without `min` or `max`.
        """
        from wetterdienst.model.extreme_flags import flagged_groups, warn  # noqa: PLC0415

        if not {"min", "max"} & set(self.plan.aggregate):
            return
        network = _network_of(self.stations)
        told: list[str] = []
        series: list[tuple[str, str, str]] = []
        stations: list[str] = []
        for s in self.series:
            items = flagged_groups(
                s.frame,
                self.plan,
                network=network,
                series=(s.resolution, s.dataset, s.parameter),
                station_id=s.station_id,
            )
            told += items
            series += [(s.resolution, s.dataset, s.parameter)] * len(items)
            stations += [s.station_id] * len(items)
        if told:
            more = "look at the next groups (a larger `first`)" if self.plan.first is not None else None
            warn(
                told,
                series,
                stations,
                what="the extremes of the groups",
                more=more,
                window=self.plan.window is not None,
            )

    # -- the answer ------------------------------------------------------------------------------------------------

    def totals(self) -> dict[str, Any]:
        """Count what the answer searched and holds, summed over all its series, those left out of the list too."""
        series = [*self.series, *self.left_out]
        unknown = any(s.expected is None for s in series)
        unknown_gaps = any(s.gaps is None for s in series)
        return {
            "stations_read": self.stations_read,
            "stations_with_values": len({s.station_id for s in series if s.searched}),
            "series": len(series),
            "searched": sum(s.searched for s in series),
            "expected": None if unknown else sum(s.expected or 0 for s in series),
            "gaps": None if unknown_gaps else sum(s.gaps or 0 for s in series),
            "groups": sum(s.groups for s in series),
            "groups_not_listed": sum(s.not_listed for s in series),
            "groups_incomplete": sum(s.incomplete for s in series),
            "groups_matched": sum(s.matched for s in series),
            "groups_returned": sum(s.frame.height for s in self.series),
        }

    def search(self) -> dict[str, Any]:
        """Write what was searched for the `metadata` block: the options as read, the window and the totals.

        The options include what decides which values were withheld or changed: the mode every plausibility check ran
        with (on a forecast network all but `floor` and `limits` are soft, whatever was set) and the entries of
        `value_limits` that name a parameter of a requested dataset, null where none does. One on a parameter that was
        not asked for is named too: where the dataset is read whole it is judged, and `relations` then reads that
        reading differently.
        """
        from wetterdienst.model.judge import limits_in_effect  # noqa: PLC0415
        from wetterdienst.util.datetime import format_timestamp  # noqa: PLC0415

        options = self.stations.options
        modes = options.plausibility
        if self.stations.request.metadata.kind == "forecast":
            modes = modes.for_forecast()

        def stamp(value: dt.datetime | None) -> str | None:
            return format_timestamp(value) if value is not None else None

        datasets = {(p.dataset.resolution.name, p.dataset.name): p.dataset for p in self.stations.parameters}
        judged = [parameter for dataset in datasets.values() for parameter in dataset]
        return {
            "options": {
                **self.plan.echo(),
                "plausibility": modes.model_dump(),
                "value_limits": limits_in_effect(judged, options.value_limits) or None,
            },
            "window": {"start": stamp(self.window[0]), "end": stamp(self.window[1])},
            "totals": self.totals(),
        }

    def rows_of(self, series: SeriesStatistics) -> list[dict[str, Any]]:
        """Write the groups of a series as the answer has them: `by`, the aggregates, the counts, `complete`."""
        return self._written(series).to_dicts()

    def series_dicts(self, *, groups: bool = True) -> list[dict[str, Any]]:
        """Write the series: who each is, how much of it was searched, the statistics over its groups, its groups."""
        from wetterdienst.util.datetime import format_timestamp  # noqa: PLC0415

        out = []
        for s in self.series:
            entry: dict[str, Any] = {
                "station_id": s.station_id,
                "name": s.name,
                "resolution": s.resolution,
                "dataset": s.dataset,
                "parameter": s.parameter,
                "unit": s.unit.name,
                "unit_symbol": s.unit.symbol,
            }
            if s.units:
                entry["units"] = {aggregate: unit.name for aggregate, unit in s.units.items()}
                entry["unit_symbols"] = {aggregate: unit.symbol for aggregate, unit in s.units.items()}
            entry.update(
                {
                    "first_timestamp": format_timestamp(s.first) if s.first else None,
                    "last_timestamp": format_timestamp(s.last) if s.last else None,
                    "searched": s.searched,
                    "expected": s.expected,
                    "gaps": s.gaps,
                    "over_groups": s.over_groups,
                }
            )
            if s.reference is not None:
                entry["reference"] = s.reference
            if s.trends is not None:
                entry["trends"] = s.trends
            if groups:
                entry["groups"] = self.rows_of(s)
            out.append(entry)
        return out

    def to_dict(self, *, with_metadata: bool = False) -> dict[str, Any]:
        """Write the series of the answer, each with its groups: `{"series": [...]}`.

        `with_metadata` puts the `metadata` block of a REST answer first, which has what was searched as its `search`
        and the `warnings` of the result (GH-4895).

        Raises:
            ExportRefusedError: With `with_metadata`, the stations of the result are those of a request that the
                registry of Wetterdienst does not name, so there is no provider to describe.

        """
        if with_metadata:
            return {"metadata": self._block(), "series": self.series_dicts()}
        return {"series": self.series_dicts()}

    def _block(self) -> dict[str, Any]:
        """Give the `metadata` block of the REST answer to this result."""
        from wetterdienst.exceptions import ExportRefusedError  # noqa: PLC0415
        from wetterdienst.io.file_metadata import metadata_block  # noqa: PLC0415

        block = metadata_block(self, heavy=True)
        if block is None:
            msg = (
                f"{type(self).__name__} has no provider to describe, so it has no `metadata` block; with_metadata "
                "needs the result of a request that the registry of Wetterdienst names"
            )
            raise ExportRefusedError(msg)
        return block

    def to_json(self, *, pretty: bool = False, with_metadata: bool = False) -> str:
        """Write the answer as JSON: `to_dict` and what was searched (`search`: in `metadata` of a REST answer).

        With `with_metadata` it is the answer of the REST API, the `metadata` block (its `search`) and the series.
        """
        answer = self.to_dict(with_metadata=True) if with_metadata else {"search": self.search(), **self.to_dict()}
        return json.dumps(
            answer, indent=2 if pretty else None, separators=None if pretty else (",", ":"), ensure_ascii=False
        )

    def to_compact(self) -> str:
        """Write the answer as compact text: a header, a table of the groups for each parameter, the series (GH-4513).

        The header says the provider, the licence, the credit line, what wetterdienst did to the data, the parameters,
        how the stations were selected, the options as read, the totals and the warnings; the tables hold every field
        of `to_dict()`: the groups of a parameter with the station in a column and each aggregate's unit in its column
        line, the series with what was searched of each, and the statistics over their groups. The grammar is in
        `docs/usage/compact.md`. Warnings are those recorded since the request began, as for `to_json`.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`, N the groups.

        Raises:
            ExportRefusedError: The stations of the result are those of a request that the registry of Wetterdienst does
                not name, so there is no provider to describe in the header.

        """
        from wetterdienst.api import Wetterdienst  # noqa: PLC0415
        from wetterdienst.exceptions import ExportRefusedError  # noqa: PLC0415
        from wetterdienst.ui.render import compact_statistics  # noqa: PLC0415
        from wetterdienst.ui.response_metadata import metadata_to_dict, statistics_metadata  # noqa: PLC0415

        provider, _, network = Wetterdienst._network_of(type(self.stations.request)).partition("/")  # noqa: SLF001
        if not network:
            msg = (
                f"{type(self).__name__} has no provider to describe, which the compact format carries in its header; "
                "it needs the result of a request that the registry of Wetterdienst names"
            )
            raise ExportRefusedError(msg)
        block = statistics_metadata(self, provider=provider, network=network, warnings=warnings_of(self.warnings))
        return compact_statistics(self, metadata_to_dict(block))

    def to_csv(self, *, include_header: bool = True) -> str:
        """Write the groups as CSV, one row per group, the identity of its series first; no names, no statistics."""
        import polars as pl  # noqa: PLC0415

        frames = [self._identified(s, self._written(s)) for s in self.series]
        frame = pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame(schema=_schema(self.plan))
        return frame.write_csv(include_header=include_header)

    def groups_ndjson(self) -> str:
        """Write the groups as NDJSON lines, each with the identity of its series in front."""
        return "".join(self._identified(s, self._written(s)).write_ndjson() for s in self.series)

    def to_ndjson(self) -> str:
        """Write the groups as NDJSON, a line each with its series' identity, then an `end` line with the rest."""
        end = {
            "search": self.search(),
            "series": [{k: v for k, v in e.items() if k != "groups"} for e in self.series_dicts()],
        }
        return self.groups_ndjson() + json.dumps({"end": end}, ensure_ascii=False, separators=(",", ":")) + "\n"


def _reference_columns(plan: StatisticsPlan) -> list[str]:
    """Name the columns `reference` adds to a group: the normal, how far off it is and the years behind it."""
    if plan.reference is None:
        return []
    percent = ["percent_of_normal"] if plan.aggregate == ("sum",) else []
    return ["normal", "anomaly", *percent, "reference_years"]


def _group_fields(plan: StatisticsPlan) -> list[str]:
    """Name the columns of a group as the answer writes them: `rank` (`per=none`), `by`, the aggregates, the counts.

    With `reference` the normal and the anomaly follow the aggregate; with `normals` the normal and its years are all
    there is besides `rank` and `by`.
    """
    if plan.normals:
        return [*(["rank"] if not plan.per_station else []), *plan.by, "normal", "reference_years"]
    return [
        *(["rank"] if not plan.per_station else []),
        *plan.by,
        *_aggregate_columns(plan),
        *_reference_columns(plan),
        "searched",
        "expected",
        *_run_columns(plan),
        "complete",
    ]


def _schema(plan: StatisticsPlan) -> dict[str, Any]:
    """Give the columns of the groups of a plan with their types, for a result that has none."""
    import polars as pl  # noqa: PLC0415

    schema: dict[str, Any] = dict.fromkeys(("station_id", "resolution", "dataset", "parameter"), pl.String)
    for name in _group_fields(plan):
        if name.endswith("_at"):
            schema[name] = pl.Datetime("us", "UTC")
        elif name in ("rank", "count", "searched", "expected", "missing_run", "longest_run", "reference_years"):
            schema[name] = pl.Int64
        elif name == "complete":
            schema[name] = pl.Boolean
        elif name in CALENDAR:
            schema[name] = pl.Int32 if name == "year" else pl.Int8
        else:
            schema[name] = pl.Float64
    return schema


def statistics_of_frame(
    stations: StationsResult,
    df: pl.DataFrame,
    plan: StatisticsPlan,
    *,
    unit_of: Callable[[ParameterModel], Unit],
    held_groups_limit: int | None = None,
) -> StatisticsResult:
    """Make the statistics of a frame of values that is held whole, station by station, as the walk makes them."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.series_report import searched_of, station_names  # noqa: PLC0415

    run = StatisticsRun.for_stations(stations, plan, unit_of=unit_of, held_groups_limit=held_groups_limit)
    names = station_names(stations.df)
    of_reference = None if plan.reference is None else plan.reference.window(plan.year_start)
    if plan.reference is not None and not reference_period.covers_window(
        stations, plan.reference.window(plan.year_start)
    ):
        msg = (
            f"Invalid `reference`: this result does not hold the reference years {plan.reference.text()}; ask the "
            "reader, which reads them: stations.values().statistics(...)."
        )
        raise RowSelectionRefusedError(msg)
    read = 0
    if not df.is_empty():
        for station in df.partition_by("station_id", maintain_order=True):
            read += 1
            report = searched_of(
                station,
                run.window,
                run.now,
                names=names,
                forecast=run.forecast,
                stamped_on_the_day=True,
                zone=plan.zone is not None,
            )
            reference = None
            if of_reference is not None:
                cut = station.filter(pl.col("timestamp").is_between(*of_reference, closed="both"))
                reference = (cut, searched_of(cut, of_reference, run.now, names=names, stamped_on_the_day=True))
            run.add_station(station, report, reference)
    return run.finish(stations, stations_read=read)


__all__ = [
    "AGGREGATES",
    "CALENDAR",
    "GroupsOverLimitError",
    "SeriesStatistics",
    "StatisticsPlan",
    "StatisticsResult",
    "StatisticsRun",
    "parse_statistics",
]
