# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Core for timeseries information of a source."""

from __future__ import annotations

import copy
import datetime as dt
import math
from abc import abstractmethod
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NamedTuple, Self, cast
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import (
    DateRequiredError,
    InvalidBoundingBoxError,
    InvalidParameterError,
    InvalidTimeIntervalError,
    LocationOutOfRangeError,
    MetadataNotFoundError,
    MissingTimeIntervalError,
    NoParametersFoundError,
    NoPeriodsFoundError,
    ProviderContractError,
    RegionListingIncompleteError,
    RequestError,
    ReversedTimeIntervalError,
    StationLacksParametersError,
    StationListingIncompleteError,
    StationNotFoundError,
    UnknownRegionError,
)
from wetterdienst.io.sql_filter import filter_by_sql
from wetterdienst.metadata.parameter_table import INTERPOLATABLE_PARAMETERS, SUMMARIZABLE_PARAMETERS
from wetterdienst.metadata.period import Period
from wetterdienst.metadata.renamed import refuse_renamed_arguments
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.listing_gap import ListingGap  # noqa: TC001, a return annotation of the hook below
from wetterdienst.model.metadata import (
    CoverageDataset,
    CoverageParameter,
    CoverageResolution,
    DatasetModel,
    ExtentDict,
    MetadataModel,
    ParameterModel,
    ResolutionModel,
    check_on_unknown,
    group_parameters_by_dataset,
    parse_parameters,
    requested_by_kind,
    unknown_name_message,
)
from wetterdienst.model.regions import search_regions, select_regions, shown_in_log
from wetterdienst.model.result import (
    InterpolatedValuesResult,
    StationsFilter,
    StationsResult,
    SummarizedValuesResult,
)
from wetterdienst.model.schema import (
    INTERPOLATED_SCHEMA,
    STATIONS_SCHEMA,
    SUMMARIZED_SCHEMA,
    TIMESTAMP_DTYPE,
    coerce,
)
from wetterdienst.model.station_ids import (
    STATION_ID_COLUMNS,
    search_icao_id,
    search_wigos_id,
    search_wmo_id,
)
from wetterdienst.model.station_order import record_order
from wetterdienst.model.unit import UnitConverter
from wetterdienst.model.util import create_station_id_from_string
from wetterdienst.options import resolve_options
from wetterdienst.settings import Settings
from wetterdienst.util.datetime import newest, parse_date_window
from wetterdienst.util.enumeration import parse_enumeration_from_template
from wetterdienst.util.extras import import_optional
from wetterdienst.util.geo import require_finite, require_location_in_range
from wetterdienst.util.logging import get_one_line_logger
from wetterdienst.util.names import names_holding, rank_names
from wetterdienst.util.network import dropping_unreadable_downloads
from wetterdienst.util.place_names import rank_place_names
from wetterdienst.util.progress import progress_status
from wetterdienst.util.python import to_list
from wetterdienst.util.response_warnings import POSITIONS_UNAVAILABLE, records_warnings, warn_response

if TYPE_CHECKING:
    from wetterdienst.core.util import StationPlacement
    from wetterdienst.model.history import TimeseriesHistory
    from wetterdienst.model.values import TimeseriesValues
    from wetterdienst.options import Options
log = get_one_line_logger(__name__)

EARTH_RADIUS_KM = 6371

# How many stations a name selects when no rank is given, which every surface takes from here so that the
# same name gives the same stations (GH-2635). A name is fuzzy -- "Kiel" is several stations, and "Berlin-
# Tempelhof" also matches "Hof" -- so what is fetched for it is the one best match: `filter_by_name`, and
# the `values` request of the command line, the REST API and MCP. A listing (`stations`) offers the best
# few to choose from instead. Pass `rank` for another number.
DEFAULT_NAME_RANK = 1
DEFAULT_NAME_RANK_LISTING = 5

# how long before a window a station's published end may fall and the station still be listed for
# it, by resolution: two readings, as the end a source publishes lags a station that is still
# reporting (DWD's daily index ends yesterday, its annual one the year before last). Two days for
# every resolution up to daily, and, as a month and a year are no fixed span, 62 and 732 days.
# The `station_end_tolerance_days` option replaces them with one number of days for every resolution
_END_LAG_DEFAULT = dt.timedelta(days=2)
_END_LAG = {Resolution.MONTHLY.value: dt.timedelta(days=62), Resolution.ANNUAL.value: dt.timedelta(days=732)}


def end_lag(end_buffer_days: int | None) -> pl.Expr:
    """Give how long after a row's `end_timestamp` its station may still hold a reading, by the `resolution` column.

    `end_buffer_days` for every resolution (the `station_end_tolerance_days` option), and where it is None the default
    of the resolution (`_END_LAG`).
    """
    if end_buffer_days is None:
        return pl.col("resolution").replace_strict(_END_LAG, default=_END_LAG_DEFAULT, return_dtype=pl.Duration("us"))
    return pl.lit(dt.timedelta(days=end_buffer_days), dtype=pl.Duration("us"))


def limit_to_window(
    df: pl.DataFrame,
    start: dt.datetime | None,
    end: dt.datetime | None,
    end_buffer_days: int | None = None,
    *,
    compare_start: bool = True,
) -> pl.DataFrame:
    """Keep the rows of a station list whose record overlaps the window.

    A row is left out when its `start_timestamp` is after the window, which is a historical fact, or its
    `end_timestamp` is before the window by more than the buffer, which is the one thing the index cannot
    state exactly for a station that is still reporting (see `TimeseriesValues._begins_after_window`). The
    start is compared exactly, as the index publishes the first day with a reading: of DWD's stations with
    the latest starts, the first reading of every one was on its `start_timestamp`, at daily, hourly and
    monthly resolution. A bound the provider does not publish states nothing either way, so the row is kept.
    Without a window (no `start` or no `end`) the list is returned as it is.

    `compare_start` is False for a network whose list start is not the first value of its stations
    (`_station_list_bounds_hold = False`): a `start_timestamp` after the window leaves no row out then.

    The buffer is `end_buffer_days` for every resolution, `0` comparing the end exactly. Where it is None,
    the default of the resolution applies: two days, 62 for monthly and 732 for annual (`_END_LAG`).

    This is the one rule of "has a record in the window": `filter_by_name` applies it with the
    `station_end_tolerance_days` option of the request, and so does the stations listing of the command line,
    the REST API and MCP (`ui.core.limit_stations_to_window`), all through `TimeseriesRequest._limit_to_window`.
    """
    if start is None or end is None or df.is_empty():
        return df
    buffer = end_lag(end_buffer_days)
    ends_in_time = pl.col("end_timestamp").is_null() | (pl.col("end_timestamp") + buffer >= start)
    begins_in_time = pl.col("start_timestamp").is_null() | (pl.col("start_timestamp") <= end)
    return df.filter(ends_in_time & begins_in_time if compare_start else ends_in_time)


# types
# either of
# str: "daily/kl" or "daily/kl/temperature_air_mean_2m"  # noqa: ERA001
# tuple of strings: ("daily", "kl") or ("daily", "kl", "temperature_air_mean_2m")
# Parameter: DwdObservationMetadata.daily.kl.temperature_air_mean_2m or DwdObservationMetadata["daily"]["kl"]["temperature_air_mean_2m"]  # noqa: E501, ERA001
_PARAMETER_TYPE_SINGULAR = str | tuple[str, str] | tuple[str, str, str] | ParameterModel | DatasetModel
_PARAMETER_TYPE = _PARAMETER_TYPE_SINGULAR | Sequence[_PARAMETER_TYPE_SINGULAR]
_DATETIME_TYPE = str | dt.date | dt.datetime | None
# what `start` and `end` accept, for the error that refuses one
_BOUND_FORMS = (
    'a day ("2020-05-01" or a datetime.date), a month ("2020-05") or a year ("2020") is the whole span, '
    'a time ("2020-05-01T12:00", with an offset or without) or a datetime.datetime is that instant; '
    "a day, month or year takes no offset"
)
# either of
# str: "recent"  # noqa: ERA001
# Period: Period.RECENT  # noqa: ERA001
# an iterable of either: ["historical", "recent"] or {Period.HISTORICAL, Period.RECENT}
_PERIOD_TYPE_SINGULAR = str | Period
_PERIODS_TYPE = _PERIOD_TYPE_SINGULAR | Iterable[_PERIOD_TYPE_SINGULAR] | None


def require_window(parameters: Iterable[ParameterModel], start: dt.datetime | None, end: dt.datetime | None) -> None:
    """Refuse the datasets that are read by a window when the request has none (GH-3562).

    A dataset marked `date_required` is asked for by a window. Asked for values without one the library used to answer
    an empty frame, or whatever slice the provider chose, which a caller could not tell from a source that has
    nothing. This is the one check for the library (`TimeseriesValues`) and for the REST API, the
    command line and MCP (`_get_stations_request`), which word the same refusal in terms of their `timestamp`.
    Listing the stations of such a dataset needs no window and does not come here.

    Raises:
        DateRequiredError: when a dataset of the parameters is `date_required` and `start` or `end` is missing. It names
            the datasets and what to pass.

    """
    if start is not None and end is not None:
        return
    names = list(
        dict.fromkeys(
            f"{parameter.dataset.resolution.name}/{parameter.dataset.name}"
            for parameter in parameters
            if parameter.dataset.date_required
        )
    )
    if not names:
        return
    subject = f"The dataset {names[0]} needs" if len(names) == 1 else f"The datasets {', '.join(names)} need"
    msg = (
        f"{subject} a window (`date_required`). "
        "Pass 'start' and 'end' to the request (a bound given alone is the whole day, month or year it names)."
    )
    raise DateRequiredError(msg)


def _require_finite_elevation(elevation: float | None) -> None:
    """Refuse an elevation that is NaN or infinite: it would be written into the point's name and the z of its position.

    Raises:
        RequestError: where the elevation is not a finite number of metres. Leave it out for the readings as they come.

    """
    if elevation is not None and not math.isfinite(elevation):
        msg = f"elevation must be a finite number of metres above sea level, got {elevation}; leave it out to use none"
        raise RequestError(msg)


def _format_periods(periods: Iterable[Period]) -> str:
    """Name periods the way they are requested, oldest first."""
    return ", ".join(period.value for period in sorted(periods))


# The columns of a provider's stations frame that the core cannot make up: the values step finds a station's datasets
# by the first two and collects them by the third.
_IDENTITY_COLUMNS = ("resolution", "dataset")
_REQUIRED_STATIONS_COLUMNS = (*_IDENTITY_COLUMNS, "station_id")


def _stations_column_can_be_cast(dtype: pl.DataType, target: pl.DataType) -> bool:
    """Tell whether the core can make a column of this type the dtype `STATIONS_SCHEMA` declares for it.

    The cast would do more than it should for some types (an integer is a count of microseconds to a datetime, a
    float is a text), so what is accepted is listed: a point in time for the timestamps, a number or a text for the
    coordinates and the elevation, a text, a category or an integer for the names.
    """
    base = dtype.base_type()
    if target == TIMESTAMP_DTYPE:
        return base in {pl.Datetime, pl.Date, pl.Null}
    if target == pl.Float64:
        return dtype.is_numeric() or base in {pl.String, pl.Null}
    return base in {pl.String, pl.Categorical, pl.Enum, pl.Null} or dtype.is_integer()


def _check_provider_stations(df: pl.DataFrame, provider: str) -> None:
    """Raise `ProviderContractError` for a frame that lacks a required column or has one that cannot be cast."""
    missing = [column for column in _REQUIRED_STATIONS_COLUMNS if column not in df.columns]
    if missing:
        message = (
            f"{provider} returned stations without the column(s) {', '.join(missing)}; its columns are {df.columns}"
        )
        raise ProviderContractError(message)
    for column, dtype in df.schema.items():
        target = STATIONS_SCHEMA.get(column)
        if target is not None and not _stations_column_can_be_cast(dtype, target):
            message = f"{provider} returned `{column}` as {dtype}, which cannot be made {target}"
            raise ProviderContractError(message)


def _count_unreadable_numbers(df: pl.DataFrame, column: str, provider: str) -> None:
    """Say in one debug line how many cells of a number column are a text that is no number: counted, never named."""
    if df.schema[column] == pl.Float64:
        return
    series = df.get_column(column)
    unreadable = series.cast(pl.Float64, strict=False).null_count() - series.null_count()
    if unreadable:
        log.debug("%s: %d of %d %s cells are no number and are null", provider, unreadable, df.height, column)


def _count_unreadable_ids(df: pl.DataFrame, column: str, provider: str) -> None:
    """Say in one debug line how many cells of an id column are not in its notation (null now), counted, not named.

    A blank or whitespace-only text is no id and no unreadable one: a source that writes nothing for a station that has
    none (AEMET's `indsinop`, blank for 625 of 926 stations) has no id there, as a null has, and is not counted. The
    expressions of `STATION_ID_COLUMNS` already shape it to null, for every provider, so no reader strips it.
    """
    series = df.get_column(column).cast(pl.String)
    absent = series.is_null() | series.str.strip_chars().eq("")
    unreadable = (
        series.to_frame(column).select(STATION_ID_COLUMNS[column](column).alias(column)).get_column(column).is_null()
        & ~absent
    ).sum()
    if unreadable:
        log.debug("%s: %d of %d %s cells are not in its notation and are null", provider, unreadable, df.height, column)


def add_resolution_and_dataset(
    df: pl.DataFrame,
    datasets: Sequence[tuple[str, str]],
    *,
    provider: str = "the provider",
) -> pl.DataFrame:
    """Give the stations a provider handed the core their ``resolution`` and ``dataset`` (GH-2627).

    A provider that has one catalogue for all its datasets hands it over as it is, and a station is then a station
    of every requested dataset: the frame is copied once per ``(resolution, dataset)`` of the request, in the order
    of the pairs, and each copy gets the two columns as Strings. A provider whose catalogue differs per dataset
    (or per resolution) hands frames that carry the two columns already, and they are left alone.

    A frame without a row is returned as it is: it is no stations, and tagging it is what polars before 2.0 does
    wrongly (a column-less frame given a literal has one row there, none from 2.0 on).

    Args:
        df: what ``_all`` collected.
        datasets: the ``(resolution name, dataset name)`` pairs of the request, each once.
        provider: the name to put in a message, the provider's class.

    Returns:
        The frame with the two columns, which the shaping then orders.

    Raises:
        ProviderContractError: the frame has one of ``resolution`` and ``dataset`` but not the other. The core
            cannot tell which half of a pair is missing, so it does not guess.

    """
    if df.is_empty():
        return df
    present = [column for column in _IDENTITY_COLUMNS if column in df.columns]
    if len(present) == len(_IDENTITY_COLUMNS):
        return df
    if present:
        missing = next(column for column in _IDENTITY_COLUMNS if column not in present)
        message = (
            f"{provider} returned stations without the column(s) {missing}, though it has {present[0]}: "
            f"a frame has both or neither, and the core adds both to one that has neither; its columns are "
            f"{df.columns}"
        )
        raise ProviderContractError(message)
    if not datasets:
        # a request always has one; a frame with no dataset to be a station of is no stations
        return df.clear()
    return pl.concat(
        [
            df.with_columns(
                pl.lit(resolution, dtype=pl.String).alias("resolution"),
                pl.lit(dataset, dtype=pl.String).alias("dataset"),
            )
            for resolution, dataset in datasets
        ],
    )


def shape_stations_frame(
    df: pl.DataFrame,
    *,
    columns: Sequence[str],
    provider: str = "the provider",
) -> pl.DataFrame:
    """Make the frame a provider handed the core as its stations the stations frame (GH-2627).

    Done once here so that a provider need not: the columns are the ones named, in their order (a column the
    provider left out is null, typed where `STATIONS_SCHEMA` declares it, and any other is dropped, with a debug
    line naming it); a column of `STATIONS_SCHEMA` is cast to its dtype, a naive ``start_timestamp`` or
    ``end_timestamp`` being read as UTC and a zoned one converted to it, and a column the schema does not know (a
    provider's own) is kept as it is handed. A frame that is the stations frame already comes out unchanged.

    A frame without a row is no stations and is the same answer whatever it holds: a bare ``pl.DataFrame()``, a
    frame with the columns and none of the rows, or with columns of ``Null`` dtype (what polars makes of an empty
    list). All of them come out as the empty frame of the columns, whose dtypes are those of `STATIONS_SCHEMA`
    (a String for a column that is not in it), and no columns are required of it.

    A cell of ``latitude``, ``longitude`` or ``elevation`` that is no number (a text such as ``"n/a"``) is no error:
    it becomes null, and one debug line per column says how many did.

    Args:
        df: what ``_all`` collected, with or without rows.
        columns: the columns of the stations frame, which are the request's ``_base_columns``.
        provider: the name to put in a message, the provider's class.

    Returns:
        The frame with exactly the named columns, in their order.

    Raises:
        ProviderContractError: ``resolution``, ``dataset`` or ``station_id`` is missing (`all()` has added the
            first two to a frame that has neither, see `add_resolution_and_dataset`), or a column of
            `STATIONS_SCHEMA` has a type that cannot be made the declared one (a timestamp that is a string or an
            integer, a latitude that is a list). A frame without a row is never one.

    """
    if df.is_empty():
        return pl.DataFrame(schema={column: STATIONS_SCHEMA.get(column, pl.String) for column in columns})
    _check_provider_stations(df, provider)
    surplus = [column for column in df.columns if column not in columns]
    if surplus:
        log.debug("%s: dropped the column(s) %s, which the stations frame does not have", provider, ", ".join(surplus))
    expressions = []
    for column in columns:
        target = STATIONS_SCHEMA.get(column)
        if column not in df.columns:
            # a column of the schema has its dtype; one of the provider's own, which no schema declares, is an untyped
            # null as it always was, where a frame without a row has a String for it. Typing it String is a change of
            # the frames snapshot, left for a change of its own
            expressions.append(pl.lit(None, dtype=target).alias(column))
        elif target is None:
            expressions.append(pl.col(column))
        elif target == pl.Float64:
            _count_unreadable_numbers(df, column, provider)
            expressions.append(pl.col(column).cast(pl.Float64, strict=False))
        elif column in STATION_ID_COLUMNS:
            # whichever notation the source wrote the id in, the frame has the one of the column (`station_ids`)
            _count_unreadable_ids(df, column, provider)
            expressions.append(STATION_ID_COLUMNS[column](column).alias(column))
        else:
            expressions.append(pl.col(column).cast(target))
    return df.select(expressions)


# set while `all()` builds the list that a filter selects among: that list is not an answer, so it tells nothing
_SELECTING: ContextVar[bool] = ContextVar("wetterdienst_selecting", default=False)
#: set (`answer_cut_to_window`) while the stations of an answer that is cut to the window of the request are selected:
#: by the user interfaces for a stations listing (`ui.core.limit_stations_to_window`) and the values of the stations
#: (`ui.core.get_stations`), and by `interpolate` and `summarize` while they rank theirs. A warning about a station
#: that the answer would have in it, or have to leave out of a search by place, is then told only for the stations
#: that survive the cut (`TimeseriesRequest._within_answer_window`); outside it, as in a library `all()` or filter,
#: nothing is cut to a window
ANSWER_WINDOW: ContextVar[bool] = ContextVar("wetterdienst_answer_window", default=False)


@contextmanager
def answer_cut_to_window() -> Generator[None]:
    """Say, while the stations of an answer are selected, that the answer is cut to the window of the request.

    Stations a provider lists without a position are warned about where the answer holds them or a search by place had
    to leave them out (`TimeseriesRequest._warn_unplaced`); for an answer cut to the window, only the stations that
    survive the cut count. A stations listing, the values of stations and an interpolation or a summary are cut
    that way: the user interfaces select their stations in this context (`ui.core.get_stations`), and
    `interpolate` and `summarize` rank theirs in it.
    """
    token = ANSWER_WINDOW.set(True)
    try:
        yield
    finally:
        ANSWER_WINDOW.reset(token)


def local_date_end_key(station_id: str, end: dt.datetime) -> str:
    """Name an end of a station list that is a local date (`TimeseriesRequest._local_date_ends`)."""
    return f"{station_id}@{round(end.timestamp() * 1_000_000)}"


class DatasetRead(NamedTuple):
    """What a request reads of one station for one dataset, to estimate what it holds (`_peak_rows_of`)."""

    station_id: str
    parameters: list[ParameterModel]
    #: the record of the station as its list states it, None where it states no bound
    start: dt.datetime | None
    end: dt.datetime | None

    def years(self, now: dt.datetime, *, at_most: float) -> float:
        """Give the years the record of the station spans, `at_most` where the list states no start."""
        if self.start is None:
            return at_most
        start = self.start if self.start.tzinfo else self.start.replace(tzinfo=dt.UTC)
        end = self.end or now
        end = end if end.tzinfo else end.replace(tzinfo=dt.UTC)
        return min(max((end - start).days / 365.25, 0.0), at_most)

    def window_years(
        self, window: tuple[dt.datetime | None, dt.datetime | None], now: dt.datetime, *, at_most: float
    ) -> float:
        """Give the years of the record that the window of the request holds, `at_most` where neither states a start."""
        starts = [at if at.tzinfo else at.replace(tzinfo=dt.UTC) for at in (self.start, window[0]) if at]
        ends = [at if at.tzinfo else at.replace(tzinfo=dt.UTC) for at in (self.end, window[1], now) if at]
        if not starts:
            return at_most
        return min(max((min(ends) - max(starts)).days / 365.25, 0.0), at_most)


@dataclass(kw_only=True)
class TimeseriesRequest:
    """Core class for timeseries information of a source."""

    # implementations of subclasses: each provider sets these as class attributes, `_values` and
    # `_history` being the classes that read the values and the station history, not instances
    metadata: ClassVar[MetadataModel]
    _values: ClassVar[type[TimeseriesValues]]
    _history: ClassVar[type[TimeseriesHistory] | None] = None
    # actual parameters
    parameters: _PARAMETER_TYPE
    start: _DATETIME_TYPE = None
    end: _DATETIME_TYPE = None
    settings: Settings | dict[str, Any] = field(default_factory=Settings)
    # The periods to read. Every provider publishes its datasets under one or more of them, so this
    # is accepted everywhere and resolved in __post_init__ to the set actually served -- see
    # `_resolve_periods`. A dataset published under a single period has nothing to choose between;
    # asking for another one is an error rather than a silently widened request.
    periods: _PERIODS_TYPE = None
    # How the values come back and how the stations are chosen, as opposed to `settings`, which is
    # the host's. None takes the options of the environment; a dict is taken as the options it names.
    # Resolved in __post_init__ to an `Options`, which is read from there on.
    options: Options | dict[str, Any] | None = None
    # What to do with a parameter the provider does not have or that is not shaped like one:
    # "raise" refuses the request with an `InvalidParameterError` naming each, "warn" logs them
    # and goes on with the parameters that did resolve. On the request rather than in `Options`,
    # which is about how values come back and not about how the request is read.
    on_unknown: Literal["raise", "warn"] = "raise"
    # Not an argument: what the REST API and MCP hold `interpolate` and `summarize` to. Given the number of stations
    # with a record in the window within reach of the point once they are ranked, before the first value is
    # downloaded, it refuses the request by raising. The library sets none; the cut of the ranking to the window is
    # the same for all (`core.util.hold_stations_in_reach`)
    _check_reach: Callable[[StationsResult], None] | None = field(default=None, init=False, repr=False, compare=False)
    # Not an argument: the periods a request asked for by name when that narrowed what it reads (`_selects_by_period`),
    # which `parameter-without-rows` says it was held to; empty where none was asked for or all were
    _periods_narrowed: frozenset[Period] = field(default=frozenset(), init=False, repr=False, compare=False)
    # Not an argument: the periods the request would have read had it not been given any (`_resolve_periods(None)`:
    # those the window reaches), which `periods` is judged against, set where `_periods_narrowed` is
    _periods_inferred: frozenset[Period] = field(default=frozenset(), init=False, repr=False, compare=False)
    # Not an argument: which of the parameters were asked for as a whole dataset (`(resolution, dataset)`) and which by
    # their name (`(resolution, dataset, name_original)`), as `requested_by_kind` reads it in `__post_init__`. The
    # flat `parameters` has lost that, and `parameter-without-rows` is told of a parameter by its name only
    _requested_whole: frozenset[tuple[str, str]] = field(default=frozenset(), init=False, repr=False, compare=False)
    _requested_named: frozenset[tuple[str, str, str]] = field(
        default=frozenset(), init=False, repr=False, compare=False
    )

    def __new__(cls, *args: object, **kwargs: object) -> Self:  # noqa: ARG004
        """Refuse a renamed argument before the dataclass __init__ rejects it without naming the new one.

        Here rather than in __post_init__, which an unknown keyword never reaches, and rather than
        in every provider's __init__, which the dataclass decorator generates.
        """
        refuse_renamed_arguments(cls.__name__, kwargs)
        return super().__new__(cls)

    def __post_init__(self) -> None:
        """Post init method to validate the settings and convert the timestamps."""
        if not getattr(self, "metadata", None):
            msg = f"{self.__class__.__name__}.metadata not implemented"
            raise NotImplementedError(msg)
        if not getattr(self, "_values", None):
            msg = f"{self.__class__.__name__}._values not implemented"
            raise NotImplementedError(msg)
        # Convert settings given as a dict to a validated model. A `Settings` object is used as it is:
        # one built the usual way was validated at construction and on every assignment since, and
        # validating it again would only re-run its after-validators (it once logged the cache line a
        # second time, GH-2476, GH-2504)
        if not isinstance(self.settings, Settings):
            self.settings = Settings.model_validate(self.settings)
        self.options = resolve_options(self.options)
        # Convert timestamps
        self.start, self.end = self._convert_timestamps(self.start, self.end)
        # Parse parameters
        requested = self.parameters
        if isinstance(requested, Iterator):
            # parse_parameters consumes an iterator, so keep the values for the message below,
            # which would otherwise render the exhausted iterator rather than what was asked for
            requested = cast("_PARAMETER_TYPE", list(requested))
        check_on_unknown(self.on_unknown)
        if requested:
            try:
                self.parameters = parse_parameters(requested, self.metadata, self.on_unknown)  # type: list[ParameterModel]
            except InvalidParameterError as e:
                if not e.resolved:
                    raise
                msg = f"{str(e).rstrip('.')}. Pass on_unknown='warn' to skip these and read the others."
                error = InvalidParameterError(msg)
                error.resolved = True
                raise error from None
        if self.parameters:
            self._requested_whole, self._requested_named = requested_by_kind(requested, self.metadata)
        if not self.parameters:
            # with on_unknown="warn" the warnings parse_parameters logged say per parameter what was
            # wrong with it, but they are only visible to whoever configured logging, so name the
            # request here too
            msg = f"No valid parameters could be parsed from {requested!r} for {type(self).__name__}"
            raise NoParametersFoundError(msg)
        # Has to follow the parameters, which say which datasets -- and so which periods -- were
        # asked for, and the timestamps, which a provider may derive the periods from
        asked_for_periods = bool(self.periods)
        self.periods = self._resolve_periods(self.periods)
        self._note_narrowing_periods(asked_for_periods=asked_for_periods)

    def _note_narrowing_periods(self, *, asked_for_periods: bool) -> None:
        """Note the periods asked for if they leave some out, and the ones the window would have read without them."""
        periods = cast("set[Period]", self.periods)
        if asked_for_periods and self._selects_by_period and periods != self.published_periods:
            self._periods_narrowed = frozenset(periods)
            self._periods_inferred = frozenset(self._resolve_periods(None))

    # Columns that should be contained within any stations information
    _base_columns: ClassVar = tuple(STATIONS_SCHEMA)

    # Whether the source gives the stations a position. A network that declares False (`dwd/pollen`: DWD ships no shape
    # of its regions) lists every station with a null latitude and longitude, so a search by place finds none of them
    # and says so (`_warn_no_positions`, the code `positions-unavailable`) instead of answering empty without a reason
    _stations_have_positions: ClassVar[bool] = True
    # The datasets of a network that has positions that have none, as `"resolution/dataset"` (`dwd/derived`'s
    # `monthly/climate_correction_factor`, whose stations are the 100000 postal codes): a search by place says so when
    # the request holds one of them, and still finds the stations of the others
    _datasets_without_positions: ClassVar[frozenset[str]] = frozenset()
    # Those of them whose stations have no name either, so a search by name finds none of them and the warning names the
    # id alone as the way to find them (the postal codes of `dwd/derived`'s correction factor)
    _datasets_without_names: ClassVar[frozenset[str]] = frozenset()
    # Whether the start and end of the station list bound a station's data, which the one rule of the stations a window
    # reads relies on (`wetterdienst.model.station_window`, GH-4426). A network whose list start is not the first value
    # declares False and says why in `_station_list_bounds_note`: its stations are all counted, and the walk reads them
    # as before (`_begins_after_window`). A list that publishes no bounds needs no opt-out: every station passes
    _station_list_bounds_hold: ClassVar[bool] = True
    _station_list_bounds_note: ClassVar[str | None] = None
    # Whether each station read costs a request of a limited number, the quota or rate limit of the provider's key: a
    # summary then reads no further station for a missing value than its stop rule asks (`core.summary_walk`, GH-5169)
    _station_read_costs_quota: ClassVar[bool] = False

    # The parameters that may be interpolated, and those that may be summarized, which are a property of the
    # measured quantity rather than of a request -- see `CanonicalParameter.interpolation` and `.summary`. A
    # summary takes the nearest station's value and blends nothing, so it answers more than an interpolation
    # does, which it contains (GH-4812). Kept here as class attributes because that is where callers look for them.
    interpolatable_parameters: ClassVar = INTERPOLATABLE_PARAMETERS
    summarizable_parameters: ClassVar = SUMMARIZABLE_PARAMETERS

    # Whether the values implementation reads `self.periods` to decide which source to fetch. Only
    # a diagnostic: a provider that leaves it False still validates periods, it just cannot narrow
    # what it reads by them, and says so instead of accepting the argument and ignoring it. Getting
    # it wrong costs a spurious warning, never a dropped argument -- which is what the per-provider
    # `periods` field it replaces used to cost.
    _selects_by_period: ClassVar[bool] = False

    #: the ends of the station list that are a date of the station's local clock, published as the UTC instant its day
    #: begins (`2013-06-11T05:00Z` in Eastern Standard Time), each as `local_date_end_key` names it. The whole of that
    #: day holds readings, which the row estimate of the REST API counts (GH-5231). Filled by `_all`
    _local_date_ends: frozenset[str] = field(default=frozenset(), init=False, repr=False, compare=False)

    def _recent_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:  # noqa: ARG002
        """Say how far back the `recent` release of a dataset reaches, as a margin over what it holds.

        What the row limit of the REST API reads a request for `recent` alone as at most (`ui.limits`): the default
        is two years, over the 500 days DWD's holds for most of its data. None says that asking for `recent` is not
        counted as less than the record of a station (a dataset that has no release of its own, or one that reaches
        back further than any margin), so the estimate is not narrowed and a station without a record is counted
        from `ui.limits._ASSUMED_RECORD_START`. A provider that reads per period overrides it for the
        datasets whose release is not like that default.
        """
        return dt.timedelta(days=731)

    def _now_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:  # noqa: ARG002
        """Say how far back the `now` release of a dataset reaches, as a margin over what it holds.

        What the row limit of the REST API reads a request for `now` alone as at most (`ui.limits`). None says that
        asking for `now` is not counted as less than the record of a station, which is what a provider that publishes
        no such release, or has not measured it, gets. A provider that reads per period and has one overrides it.
        """
        return None

    def _forecast_horizon_of(self, dataset: DatasetModel) -> dt.timedelta:  # noqa: ARG002
        """Say how far ahead of its start a forecast run of a dataset reaches, as an upper bound.

        What the row limit and the rows budget of the REST API count a forecast request without a `timestamp` from
        (`ui.limits`): a run holds the steps from its start to this, so its rows are the steps, for each parameter, of
        each station. A forecast has no record to count from, and a request that names no window would be counted as
        empty (GH-4939). The default is 16 days, which no model run the library reads reaches, so a provider that has
        not said overestimates; one that publishes forecasts overrides it with the horizon its source states (a run of
        240 hours has 241 hourly steps, both ends counted). It is read only for a dataset whose periods are `future`
        alone.
        """
        return dt.timedelta(days=16)

    #: whether a station's data is read from files that hold more than the window asks for: the files of the periods
    #: read, whole, though the answer is the rows of a window. The rows budget of the REST API reserves what such a file
    #: holds while it is parsed, which is more than the rows the request returns (`ui.limits`, GH-4946). A provider that
    #: reads whole files sets it and says what its files hold by `_recent_span_of`, `_recent_read_start_of`,
    #: `_now_span_of`, `_historical_files_of`, `_read_columns_of` and `_file_index_rows_of`.
    _reads_whole_files: ClassVar[bool] = False

    def _historical_files_of(
        self,
        dataset: DatasetModel,  # noqa: ARG002
        start: dt.datetime,  # noqa: ARG002
        end: dt.datetime,  # noqa: ARG002
    ) -> tuple[dt.datetime, dt.datetime] | None:
        """Say what time the files of the `historical` release that overlap a window cover, None for the whole record.

        Where a provider cuts the record of a high resolution into files (DWD's 1 and 5 minute data by month, the 10
        minute data by decade), a request reads the files that overlap its window, and they hold more than the window.
        The rows budget counts what is read (`ui.limits`, GH-4946); this is an upper bound of its first and last stamp.
        """
        return None

    def _recent_read_start_of(self, dataset: DatasetModel) -> dt.datetime | None:  # noqa: ARG002
        """Say from what time the files of the `recent` release hold readings, None for `_recent_span_of` back.

        The rows budget counts what is read (`ui.limits`, GH-5004). `_recent_span_of` is a margin the row limit reads a
        request as at most; a provider that has measured where the release begins says so here, so that a large file is
        not counted by several times its size. It must not be later than what the files hold.
        """
        return None

    def _read_columns_of(
        self,
        dataset: DatasetModel,
        requested: Sequence[ParameterModel],  # noqa: ARG002
    ) -> float:
        """Say how many columns of readings a request holds for the files of a dataset: its declared parameters.

        The rows budget weighs a file by its cells (`ui.limits`, GH-5004); a provider that has measured it otherwise
        says so, also for how many of the parameters are `requested`.
        """
        return len(dataset.parameters)

    def _file_index_rows_of(self, dataset: DatasetModel) -> int:  # noqa: ARG002
        """Say what finding the files of a cut `historical` record holds, in rows of the budget, 0 if it is nothing.

        A provider whose listing of those files is large enough to count (`_historical_files_of`) says so (GH-5004).
        """
        return 0

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],  # noqa: ARG002
        window: tuple[dt.datetime | None, dt.datetime | None],  # noqa: ARG002
        now: dt.datetime,  # noqa: ARG002
    ) -> int:
        """Estimate, in rows of the budget, what reading one station holds at its peak; 0 for under about 100 MB.

        The rows budget of the REST API reserves it (`ui.limits`, GH-4997), for a provider whose reader holds much more
        than the rows of the window and does not set `_reads_whole_files`. A row of the budget is about 1 KB. `reads`
        are the datasets of the request at the station; nothing may be asked of the source to say it.
        """
        return 0

    def _narrowed_by(self, dataset: DatasetModel) -> list[tuple[str, str | None]]:
        """Name what the request asked for that holds back some of the source for a dataset: a phrase and a hint.

        What `parameter-without-rows` says the answer is of, so that a caller knows another period may hold the values:
        the periods asked for where they leave out one the dataset publishes. The hint is what to ask instead, None
        where there is none. A request with a run or a lead time adds its own.
        """
        published = set(dataset.periods)
        asked = set(self._periods_narrowed) & published
        # narrowed only where the window would have read a period that was left out: asking for `recent` for a
        # window that only `recent` holds changes nothing, and `try without periods` would answer the same
        if asked and (set(self._periods_inferred) & published) - asked:
            return [(f"the periods asked for ({_format_periods(asked)})", "try without `periods`")]
        return []

    @classmethod
    def available_periods(cls) -> set[Period]:
        """Periods the provider publishes, across all of its datasets."""
        return {period for resolution in cls.metadata for dataset in resolution for period in dataset.periods}

    @property
    def published_periods(self) -> set[Period]:
        """Periods published for the datasets this request resolved to."""
        return {
            period
            for parameter in self.parameters
            if isinstance(parameter, ParameterModel)
            for period in parameter.dataset.periods
        }

    def _get_periods(self) -> set[Period] | None:
        """Derive the periods from the requested interval.

        ``None`` -- the default -- means the provider has no release schedule to derive them from,
        so the request falls back to every period its datasets publish. A provider that does know
        one returns the periods the interval reaches, which may legitimately be empty for an
        interval no period covers; see ``DwdObservationRequest._get_periods``.
        """
        return None

    def _periods_of(self, dataset: DatasetModel) -> set[Period]:
        """Give the periods the request reads for one dataset, for a provider that selects by period.

        The ones of the request it publishes, else all it publishes. A provider that falls back otherwise overrides it.
        """
        published = set(dataset.periods)
        return published & cast("set[Period]", self.periods) or published

    def _periods_read(self) -> set[Period]:
        """Give the periods the request reads, which the response says it read.

        `periods` unless a provider reads a dataset a period it does not hold for the others
        (`DwdObservationRequest._periods_of`): then the periods of all of its datasets together.
        """
        return set(cast("set[Period]", self.periods) or ())

    def _resolve_periods(self, periods: _PERIODS_TYPE) -> set[Period]:
        """Resolve the requested periods against the ones the requested datasets publish.

        A period that is not published is dropped with a warning naming it, and if that leaves
        nothing the request fails -- it used to fall back to *every* period, so asking for one that
        does not exist quietly returned more data than asking for a valid one.
        """
        published = self.published_periods
        if periods:
            requested = {parse_enumeration_from_template(period, Period) for period in to_list(periods)}
            served = requested & published
            if not served:
                msg = (
                    f"None of the periods {_format_periods(requested)} is published for the datasets requested "
                    f"from {type(self).__name__}. Available periods: {_format_periods(published)}"
                )
                raise NoPeriodsFoundError(msg)
            if dropped := requested - served:
                warn_response(
                    log,
                    "period-not-published",
                    f"Periods {_format_periods(dropped)} are not published for the datasets requested from "
                    f"{type(self).__name__} and are skipped. Available periods: {_format_periods(published)}",
                )
            if served != published and not self._selects_by_period:
                warn_response(
                    log,
                    "period-not-narrowing",
                    f"{type(self).__name__} does not read its data per period, so asking for "
                    f"{_format_periods(served)} does not narrow what is returned: every period the requested "
                    f"datasets publish ({_format_periods(published)}) is read.",
                )
            return served
        if self.start is not None:
            derived = self._get_periods()
            if derived is not None:
                if not derived:
                    # The interval reaches no release at all -- a window in the future. There is
                    # nothing to read and nothing to fall back to, so the request stays empty
                    # rather than downloading a period that cannot hold it
                    return derived
                # The derived periods have to pass the same check as the requested ones, or a
                # request lands on a period its datasets do not publish: an interval reaching into
                # today derives `now`, which `daily/kl` has no release for, and the request then
                # read no station index at all and reported no stations rather than no data. Where
                # the interval reaches past the newest release a dataset has, that release is what
                # holds whatever it can answer with, so fall back to it rather than to every period
                # -- which would pull the whole historical archive for a query about today.
                return derived & published or {max(published)}
        return published

    @staticmethod
    def _parse_station_id(series: pl.Series) -> pl.Series:
        """Parse station_id column to string.

        Args:
            series: Series containing station ids.

        Returns:
            pl.Series: Series with station ids as strings.

        """
        return series.cast(pl.String)

    @staticmethod
    def _bound_to_window(name: str, bound: _DATETIME_TYPE) -> tuple[dt.datetime, dt.datetime] | None:
        """Read one bound as the first and the last instant it names, in UTC, or None where none was given.

        A bound that names an instant -- a `datetime`, or a string carrying a time -- names that instant
        alone, so its first and last are one. A bound that names a span and nothing finer -- a `date`, or
        a string such as ``"2026-01-31"``, ``"2026-01"`` or ``"2026"`` -- names the whole day, month or
        year, as it does as the ``timestamp`` of the REST API, the command line and MCP, through the same
        `parse_date_window` (GH-3133).
        """
        if bound is not None and not isinstance(bound, str | dt.date):
            msg = f"{name} must be a str, a date or a datetime, got {type(bound).__name__} {bound!r}; {_BOUND_FORMS}"
            raise TypeError(msg)
        if not bound:
            return None
        if isinstance(bound, dt.datetime):
            window = (bound, bound)
        elif isinstance(bound, dt.date):
            window = parse_date_window(bound.isoformat())
        else:
            try:
                window = parse_date_window(bound)
            except InvalidTimeIntervalError as e:
                msg = f"{name}={bound!r} is refused: {str(e).removesuffix('.')}; {_BOUND_FORMS}"
                raise InvalidTimeIntervalError(msg) from e
        first, last = (
            instant.replace(tzinfo=ZoneInfo("UTC")) if not instant.tzinfo else instant.astimezone(ZoneInfo("UTC"))
            for instant in window
        )
        return first, last

    @staticmethod
    def _convert_timestamps(
        start: _DATETIME_TYPE,
        end: _DATETIME_TYPE,
    ) -> tuple[None, None] | tuple[dt.datetime, dt.datetime]:
        """Convert timestamps to datetime objects in UTC.

        A naive bound is read as UTC and an aware one is converted to it, whatever its zone: a named
        zone (``ZoneInfo("Europe/Vilnius")``) or a fixed offset keeps its instant and loses its zone.
        The values are UTC, so a bound in any other zone could not be compared with them, and a
        provider that formats or floors a bound -- by its year, its date -- would do so in the
        caller's zone rather than the one the values are in.

        A bound that names a span and nothing finer is the whole span, as the ``timestamp`` of the REST API,
        the command line and MCP reads it (`parse_date_window`, GH-3133): a `datetime.date` or a string such
        as ``"2026-01-31"`` is the day, ``"2026-01"`` the month and ``"2026"`` the year. ``start`` is the
        first instant of the span and ``end`` the last, ``23:59:59.999999`` UTC, so ``end="2026-01-31"``
        includes the readings of the 31st and ``end="2026-01"`` those of the whole of January. A `datetime`,
        or a string with a time (``"2026-01-31T00:00"``), is that instant and no more.

        A bound given alone is the whole window, ``start`` as much as ``end``: an instant is a window of
        one instant (``start == end``) and a date, month or year is the whole span. It is not an open end.

        Args:
            start: Start of the request, an ISO 8601 string, a date or a datetime.
            end: End of the request, an ISO 8601 string, a date or a datetime.

        Returns:
            tuple[None, None] | tuple[dt.datetime, dt.datetime]: Start and end of the request.

        Raises:
            TypeError: a bound is neither a string, a date nor a datetime, an int such as ``2020`` among them.
            InvalidTimeIntervalError: a string is no day, month, year or time (a `ValueError`).

        """
        start_window = TimeseriesRequest._bound_to_window("start", start)
        end_window = TimeseriesRequest._bound_to_window("end", end)
        if start_window is None and end_window is None:
            return None, None

        # If only one bound is given, the window is the one it names.
        first, _ = start_window or cast("tuple[dt.datetime, dt.datetime]", end_window)
        _, last = end_window or cast("tuple[dt.datetime, dt.datetime]", start_window)

        if not first <= last:
            msg = "'start' must be smaller or equal to 'end'."
            raise ReversedTimeIntervalError(msg)

        return first, last

    @classmethod
    def is_configured(cls) -> bool:
        """Return True if this provider's required credentials are present (env var / settings).

        This is a cheap, offline check. Override in subclasses that require authentication.
        """
        return True

    @classmethod
    def is_valid(cls, settings: Settings | None = None) -> bool | None:  # noqa: ARG003
        """Tell whether the provider accepts its credentials.

        Returns True if the provider accepted them, False if it rejected them, and None if the
        probe could not tell (no network, a timeout, a rate limit, an outage): only an answer
        that says the credentials are refused makes them invalid.

        This may perform a lightweight network probe and should cache the result.
        Only called when is_configured() is True. Override in auth-requiring subclasses.
        The optional `settings` argument lets callers pass a custom Settings instance;
        implementations that ignore it fall back to Settings() internally.
        """
        return True

    @classmethod
    def discover(  # noqa: C901
        cls,
        *,
        resolutions: str | Resolution | ResolutionModel | Sequence[str | Resolution | ResolutionModel] | None = None,
        datasets: str | DatasetModel | Sequence[str | DatasetModel] | None = None,
    ) -> dict[str, CoverageResolution]:
        """Discover metadata for the given resolutions and datasets.

        Each level carries its own description, so the shape has a place for one::

            {resolution: {"description": ..., "datasets": {dataset: {"description": ...,
             "parameters": [{"name": ..., "name_original": ..., "unit_type": ..., "unit": ...,
             "description": ...}]}}}}

        `unit` is the unit the values come back in for a caller who passes no options: the target of the
        `unit_type` in the unit converter `values` and `glossary` build from the environment
        (`WD_TS_UNIT_TARGETS`, `WD_TS_CONVERT_UNITS`), so `dwd/road` reports `degree_celsius` and
        `millimeter_per_hour`. `unit_source` is the unit the provider publishes the parameter in
        (`degree_kelvin`, `millimeter_per_second`), which the values come in with `convert_units` off. It is
        there only where it differs from `unit`: absent means the same, which keeps the answer from repeating
        itself for the parameters nothing converts. A `unit_targets` a caller passes to `values` is not followed,
        this taking no options.

        Names are matched by either name of a resolution or dataset, in any case.

        Args:
            resolutions: Resolutions to discover metadata for.
            datasets: Datasets to discover metadata for.

        Returns:
            dict: Metadata for the given resolutions and datasets.

        Raises:
            MetadataNotFoundError: a resolution or dataset the network does not have, a dataset being
                looked for in the resolutions asked for.

        """
        if not resolutions:
            resolutions = []
        resolution_strings = []
        for resolution in to_list(resolutions):
            if isinstance(resolution, Resolution):
                resolution_text = resolution.value
            elif isinstance(resolution, ResolutionModel):
                resolution_text = resolution.name
            else:
                resolution_text = str(resolution)
            resolution_strings.append(resolution_text.strip())
        if not datasets:
            datasets = []
        dataset_strings = []
        for dataset in to_list(datasets):
            dataset_text = dataset.name if isinstance(dataset, DatasetModel) else str(dataset)
            dataset_strings.append(dataset_text.strip())

        def named(model: ResolutionModel | DatasetModel, names: list[str]) -> bool:
            return bool({model.name.lower(), model.name_original.lower()} & {name.lower() for name in names})

        selected = [
            resolution for resolution in cls.metadata if not resolution_strings or named(resolution, resolution_strings)
        ]
        # an empty answer would read as "nothing published" where the name is only wrong
        for name in resolution_strings:
            if not any(named(resolution, [name]) for resolution in selected):
                msg = unknown_name_message("resolutions", name, cls.metadata.name, cls.metadata.resolutions)
                raise MetadataNotFoundError(msg)
        for name in dataset_strings:
            if not any(named(dataset, [name]) for resolution in selected for dataset in resolution):
                one_of_each = {dataset.name: dataset for resolution in selected for dataset in resolution}
                where = (
                    f"{cls.metadata.name} for resolutions {', '.join(resolution_strings)}"
                    if resolution_strings
                    else cls.metadata.name
                )
                left_out = [
                    resolution for resolution in cls.metadata if all(resolution is not each for each in selected)
                ]
                msg = unknown_name_message("datasets", name, where, list(one_of_each.values()), elsewhere=left_out)
                raise MetadataNotFoundError(msg)
        # the unit the values come back in for a caller who passes no options: the converter `values` and `glossary`
        # build, with the targets of the environment, so that the three cannot differ. With `convert_units` off the
        # values keep the source's unit
        options = resolve_options(None)
        converter = UnitConverter()
        converter.update_targets(options.unit_targets)

        def described(parameter: ParameterModel) -> CoverageParameter:
            unit = converter.targets[parameter.unit_type].name if options.convert_units else parameter.unit
            entry: CoverageParameter = {
                "name": parameter.name,
                "name_original": parameter.name_original,
                "unit_type": parameter.unit_type,
                "unit": unit,
                # the source's own words for its own field, where we have them; the canonical,
                # provider-independent sentence lives in the glossary
                "description": parameter.description,
                # null is "not stated", never a reading: the provider's own declaration where the name states no
                # statistic, and the position of the parameter or else of its dataset (GH-3134)
                "aggregation": parameter.effective_aggregation,
                "timestamp_position": parameter.effective_timestamp_position,
            }
            # only where it says something: absent is the same as `unit`, as most are (GH-3537)
            if parameter.unit != unit:
                entry["unit_source"] = parameter.unit
            return entry

        data: dict[str, CoverageResolution] = {}
        for resolution in selected:
            described_datasets: dict[str, CoverageDataset] = {}
            for dataset in resolution:
                if dataset_strings and not named(dataset, dataset_strings):
                    continue
                # where the stations of the dataset are: its own where they are fewer than its network's, else the
                # network's (a plain dict, as the rest of the answer; no `country_codes` where there are none)
                extent = dataset.extent if dataset.extent is not None else cls.metadata.extent
                described_datasets[dataset.name] = {
                    "description": dataset.description,
                    "parameters": [described(parameter) for parameter in dataset],
                    "extent": cast("ExtentDict", extent.model_dump(mode="json")),
                }
            if not described_datasets:
                continue
            data[resolution.name] = {
                "description": resolution.description,
                "datasets": described_datasets,
            }
        return data

    @property
    def _requested_datasets(self) -> list[tuple[str, str]]:
        """The ``(resolution name, dataset name)`` of the request, each once, in the order the parameters name them."""
        return [
            (dataset.resolution.name, dataset.name)
            for dataset, _ in group_parameters_by_dataset(
                parameter for parameter in self.parameters if isinstance(parameter, ParameterModel)
            )
        ]

    @abstractmethod
    def _all(self) -> pl.LazyFrame:
        """Implement this method to get all stations.

        This is what a provider hands to the core for the stations, and `all()` is what the core makes of it
        (GH-2627). A row is a station of a dataset: a station that has two of the requested datasets has two rows.

        Returns:
            pl.LazyFrame: All stations, with the columns of `STATIONS_SCHEMA` (`wetterdienst.model.schema`):

            - ``station_id`` (String, the id the values are collected by): required. The station filters key on it,
              and the values step collects by it. A frame with rows that lacks it is a `ProviderContractError`.
            - ``resolution``, ``dataset`` (String): the datasets a station is a station of, which the values step
              finds its datasets by. A provider with ONE catalogue for all its datasets leaves both out, and
              `all()` copies the frame once per requested ``(resolution, dataset)``
              (`add_resolution_and_dataset`: in the order the request names them, each once); a provider whose
              stations differ per dataset (their bounds, the resolution a station reports at, a catalogue per
              product) hands them as it wants them, one row per station and dataset, and the frame is left as it
              is. One of the two without the other is a `ProviderContractError`.
            - ``latitude``, ``longitude``, ``elevation`` (Float64), ``name``, ``region`` (String),
              ``start_timestamp`` and ``end_timestamp`` (Datetime("us", "UTC")): may be left out, and `all()` then
              fills the column with null. A station with no position is listed, but no distance filter can reach it;
              a ``start_timestamp`` left out says nothing about when the station began, which the values step reads
              as "may have data in the window".
            - any column of the request's own `_base_columns` (the provider adds them there, as WSV does its river
              kilometre): kept as it is handed. A column that `_base_columns` does not list is dropped (a debug
              line names it), and the provider tests fail for it (GH-2019).

            What a provider need not do, because `shape_stations_frame` does it: cast the columns of
            `STATIONS_SCHEMA` to their dtypes (a text that is no number in ``latitude``, ``longitude`` or
            ``elevation`` becomes null, with a debug line counting them; a naive datetime is read as UTC and a zoned
            one converted to it; a timestamp that is a text or a number, or a column of any other type that cannot
            be made the declared one, is a `ProviderContractError`), order the columns as `_base_columns` does,
            fill a column it has not got, drop one it should not hand over, and answer a station-less catalogue with
            the right empty frame: a frame without a row, a bare ``pl.DataFrame()`` included, is the empty stations
            frame.

        """

    def _warn_unplaced(self, df: pl.DataFrame, *, named: bool) -> None:
        """Tell, with `warn_response`, which of the stations a provider lists without a position it got wrong.

        A provider whose source writes a position that cannot be (and cannot be corrected) hands the station on
        without one, and overrides this to say so (`eaufrance/hubeau`, the code ``position-unplaced``). The core calls
        it where the warning concerns the answer: with the stations an answer holds (`all()`, `filter_by_station_id`,
        `filter_by_name`, `filter_by_sql`), and with all the request's stations for a search by place
        (`filter_by_rank`, `filter_by_distance`, `filter_by_bbox`, and so `interpolate` and `summarize`), which can
        never answer with a station that has no position. The list a filter selects among
        (`_stations_to_select_among`) tells nothing. An override tells only the stations it lists without a position
        that are among those of `df`; this one tells nothing, and costs nothing.

        Args:
            df: the stations of the answer, or all of the request's stations for a search by place
            named: the caller named the stations (by id, name or SQL): they are told whatever the window of the answer
                does to them. Otherwise, for the whole list and a search by place, an override cuts `df` to the
                window of the answer first (`_within_answer_window`), as only the stations that survive it would be in
                the answer

        """

    def _datasets_without_positions_asked(self) -> list[str] | None:
        """Say whether a search by place finds no station of this request for want of positions.

        None where it can: the network has positions, and none of the datasets asked for is one of
        `_datasets_without_positions`. An empty list where the network as a whole has none, else the datasets asked for
        that have none, sorted. The one condition of `positions-unavailable` (`_warn_no_positions`) and of the walk,
        which does not tell an empty selection (`no-station-read`) that this explains, recorded or not (GH-4510).
        """
        if not self._stations_have_positions:
            return []
        asked = [
            f"{parameter.dataset.resolution.name}/{parameter.dataset.name}"
            for parameter in self.parameters
            if isinstance(parameter, ParameterModel)
        ]
        without = sorted({name for name in asked if name in self._datasets_without_positions})
        return without or None

    def _warn_no_positions(self) -> None:
        """Tell, for a search by place, that the stations of this network or of a dataset of it have no position.

        Called by `filter_by_rank` (and so by `filter_by_distance`, `interpolate` and `summarize`) and `filter_by_bbox`,
        for a network that declares `_stations_have_positions` False, and for a request that holds a dataset of
        `_datasets_without_positions`, which the warning names, as the stations of the other datasets are found.
        The way it names to find them is the name or the id, the id alone where the dataset's stations have no name
        (`_datasets_without_names`). Nothing is told for any other request, and for a search by name or id, which finds
        the stations.
        """
        from wetterdienst.api import Wetterdienst  # noqa: PLC0415

        network = Wetterdienst._network_of(type(self)) or type(self).__name__  # noqa: SLF001
        by_name = True
        without = self._datasets_without_positions_asked()
        if without is None:
            return
        if without:
            what = f"{network} {', '.join(without)}"
            by_name = any(name not in self._datasets_without_names for name in without)
        else:
            what = network
        way = (
            "by name or id (the `name` and `stations` parameters, `filter_by_name` and `filter_by_station_id` in the "
            "library)"
            if by_name
            else "by id (the `stations` parameter, `filter_by_station_id` in the library), as they have no name"
        )
        warn_response(
            log,
            POSITIONS_UNAVAILABLE,
            f"The stations of {what} have no position, so a search by place finds none; find them {way}.",
        )

    def _within_answer_window(self, df: pl.DataFrame) -> pl.DataFrame:
        """Cut the stations to those that would be in the answer when it is cut to the window of the request.

        Only while the answer is cut to the window (`ANSWER_WINDOW`: a stations listing, the values of stations, an
        estimate); a library `all()` or filter cuts nothing to it, so `df` is returned as it is there.
        """
        if not ANSWER_WINDOW.get():
            return df
        return self._limit_to_window(df)

    def _limit_to_window(self, df: pl.DataFrame) -> pl.DataFrame:
        """Cut the stations to the window of the request, by `limit_to_window` with what the network's list states.

        A provider whose list start bounds no values, but which knows a date that does, overrides this to cut by it.
        """
        return limit_to_window(
            df,
            cast("dt.datetime | None", self.start),
            cast("dt.datetime | None", self.end),
            cast("Options", self.options).station_end_tolerance_days,
            compare_start=self._station_list_bounds_hold,
        )

    def _record_bounds(self, df: pl.DataFrame) -> pl.DataFrame:
        """Give the stations with `start_timestamp` and `end_timestamp` as the bounds of their rows.

        What the rows of a request are estimated from (`ui.limits`). A provider whose list dates bound no rows, but
        which knows dates that do, overrides this.
        """
        return df

    @records_warnings()
    def all(self) -> StationsResult:
        """Get all stations.

        Returns:
            StationsResult: All stations.

        """
        # a file of the cache that the provider could not read is dropped from it (GH-4957)
        with (
            progress_status(cast("Settings", self.settings), "reading the station list"),
            dropping_unreadable_downloads(),
        ):
            df = self._all()
            result = df.collect(background=False)
        if not isinstance(result, pl.DataFrame):
            msg = "collect() did not return a DataFrame"
            raise TypeError(msg)
        df = result

        df = add_resolution_and_dataset(df, self._requested_datasets, provider=type(self).__name__)
        df = shape_stations_frame(df, columns=self._base_columns, provider=type(self).__name__)

        if not _SELECTING.get():
            self._warn_unplaced(df, named=False)
        return StationsResult(
            request=self,
            df=df,
            _df_all=df,
            _stations_filter=StationsFilter.ALL,
        )

    def _lookup_gaps(self) -> dict[str, ListingGap]:
        """Name the listings of the provider that the last lookup of the stations went without, with what they can say.

        `dwd/observation`, `dwd/derived` and `hungaromet/observation` look the stations up in directories and skip one
        that came back empty or missing, or that lists no description (`file-skipped`): a station that only it lists is
        not in the answer. They record them in `_all`, by directory, with the reason and the stations the directory can
        still name (the files of a directory with no description carry their ids; an empty or missing one names none).
        Empty where the lookup went without nothing, which is every other provider and every lookup that read all.
        """
        return dict(getattr(self, "_gaps_of_lookup", {}))

    def _gaps_that_may_list(self, station_id: str) -> dict[str, str]:
        """Give the directories the last lookup went without that a station may be listed in, with the reason.

        A station asked for by its id and not found is perhaps one that only a skipped directory lists:
        `_get_position_by_station_id` raises `StationListingIncompleteError`, not `StationNotFoundError`.
        Every skipped directory may hold it where it can name no station (an empty or missing one); one whose files
        name their stations only where the id is among them. Empty where nothing says it may be there: the station is
        unknown, and the usual 404.
        """
        station_id = self._parse_station_id(pl.Series(values=to_list(station_id)))[0]
        return {directory: gap.reason for directory, gap in self._lookup_gaps().items() if gap.may_list(station_id)}

    def _stations_to_select_among(self) -> pl.DataFrame:
        """Build the stations of the request that a filter or an estimate selects among.

        The same list as `all()`, which tells a caller what it holds: this one is not the answer, so it tells nothing
        (`_SELECTING`) and the filter tells what concerns its own answer.
        """
        token = _SELECTING.set(True)
        try:
            return self.all().df
        finally:
            _SELECTING.reset(token)

    def _stations_to_estimate_among(self, kind: Literal["interpolation", "summary"]) -> pl.DataFrame:
        """Build the stations `interpolate` or `summarize` selects among, none where it covers no parameter asked for.

        A request whose parameters are all outside the list of the estimate (`parameter-not-estimated`) is answered
        empty, so its station list is not built either (GH-4808): the core tells the warning and returns.
        """
        from wetterdienst.core.reach_warnings import estimated_parameters  # noqa: PLC0415

        if not estimated_parameters(self, kind):
            return shape_stations_frame(pl.DataFrame(), columns=self._base_columns, provider=type(self).__name__)
        return self._stations_to_select_among()

    def _stations_for_id_search(self) -> pl.DataFrame:
        """Build the stations the search for a WMO, WIGOS or ICAO id (`wetterdienst.core.station_search`) looks among.

        The list of `_stations_to_select_among`, which that search needs no more of than the ids and the position of a
        station. A provider whose list costs more than that to build (`noaa/ghcn` reads the daily inventory for the span
        of each station, which no id depends on) overrides this with the list without it; what `all()` and the filters
        return does not change.
        """
        return self._stations_to_select_among()

    #: whether the hits of the id search are checked one by one for a data file (`_station_file_exists`): a provider
    #: whose station list names stations that have no data sets it
    _checks_station_files: ClassVar[bool] = False

    def _station_file_exists(self, station_id: str) -> bool:  # noqa: ARG002
        """Tell whether the data of a station the id search found is there, where `_checks_station_files` says so.

        The search asks it only of the hits, a handful for an id. It returns False for a station that has no data,
        raises what the provider's reader raises for a failure (an `UpstreamError`, a `ProviderRateLimitError` for a
        429), and is True for a provider that does not ask.
        """
        return True

    def _stations_to_search(self, df_all: pl.DataFrame) -> pl.DataFrame:
        """Give the stations a search by place (`filter_by_rank`, `filter_by_distance`, `filter_by_bbox`) looks among.

        All of them, whatever the window: a provider whose `end_timestamp` is exact, which never says a station still
        reporting has ended, narrows them to the stations with a record in the window (`limit_to_window`), so that a
        station that closed before it is neither counted nor asked for. Where the end lags a station that is still
        reporting, as most indexes do, a station is kept for the walk to ask and skip.
        """
        return df_all

    @records_warnings()
    def filter_by_station_id(self, station_id: str | tuple[str, ...] | list[str]) -> StationsResult:
        """Filter stations by station_id.

        The stations come back in the order of the catalogue, not in the order the ids are given
        (``["00003", "00001"]`` is ``00001`` then ``00003``): sort the frame for another order.

        Args:
            station_id: Station id or list of station ids.

        Returns:
            StationsResult: Filtered stations, in catalogue order.

        """
        df = self._stations_to_select_among()

        station_id_series = self._parse_station_id(pl.Series(name="station_id", values=to_list(station_id)))

        log.info(f"Filtering for station_id={list(station_id_series)}")

        df_station_id = df.join(other=station_id_series.to_frame(), on="station_id", how="inner", maintain_order="left")

        # an id the request has no station for leaves it out of the result, which would otherwise be
        # an empty or a shorter one with no word on why (GH-2635)
        found = set(df_station_id.get_column("station_id"))
        if unknown := [station for station in dict.fromkeys(station_id_series) if station not in found]:
            warn_response(
                log,
                "unknown-station",
                f"No station with station_id {', '.join(map(str, unknown))} for the requested parameters and "
                f"periods of {type(self).__name__}.",
            )

        self._warn_unplaced(df_station_id, named=True)

        return StationsResult(
            request=self,
            df=df_station_id,
            _df_all=df,
            _stations_filter=StationsFilter.BY_STATION_ID,
        )

    @records_warnings()
    def filter_by_wmo_id(self, wmo_id: str | int | Sequence[str | int]) -> StationsResult:
        """Filter stations by the WMO number they report under (the ``wmo_id`` column).

        Every station that has the number comes back, with a row for each requested dataset: one number may be
        on several stations (NOAA lists the same station under more than one id), so a search is not one answer.
        The stations come back in the order of the catalogue. A number the request has no station for is left out
        and named in an ``unknown-station`` warning, and the result may be empty; a provider that publishes no WMO
        numbers (the column is null) has none to find.

        As `filter_by_station_id`, it selects among the whole list, whatever the window of the request.

        Args:
            wmo_id: One WMO number or several, as text or as numbers. One to five digits are read as the number
                with its leading zeros: ``1001`` and ``"01001"`` are Jan Mayen.

        Returns:
            StationsResult: The stations that have a number, in catalogue order.

        Raises:
            RequestError: a number is no WMO number (not digits, or more than five).
            TypeError: a number is neither a text nor a number.

        """
        return self._filter_by_identifier("wmo_id", search_wmo_id(wmo_id), StationsFilter.BY_WMO_ID)

    @records_warnings()
    def filter_by_wigos_id(self, wigos_id: str | Sequence[str]) -> StationsResult:
        """Filter stations by their WIGOS station identifier (the ``wigos_id`` column).

        As `filter_by_wmo_id`, for ``<series>-<issuer>-<issue number>-<local id>``. The identifier is read as the
        column writes it, with the issuer and the numbers without leading zeros: ``0-056-101-01002`` finds
        ``0-56-101-01002``.

        Args:
            wigos_id: One identifier or several.

        Returns:
            StationsResult: The stations that have an identifier, in catalogue order.

        Raises:
            RequestError: an identifier is no WIGOS station identifier.
            TypeError: an identifier is not a text.

        """
        return self._filter_by_identifier("wigos_id", search_wigos_id(wigos_id), StationsFilter.BY_WIGOS_ID)

    @records_warnings()
    def filter_by_icao_id(self, icao_id: str | Sequence[str]) -> StationsResult:
        """Filter stations by their ICAO location indicator (the ``icao_id`` column).

        As `filter_by_wmo_id`, for the four letters of an aerodrome. The case does not matter: ``eddh`` finds
        ``EDDH``. One code may be on several stations (DWD lists five of its MOSMIX codes twice).

        Args:
            icao_id: One code or several.

        Returns:
            StationsResult: The stations that have a code, in catalogue order.

        Raises:
            RequestError: a code is not four letters.
            TypeError: a code is not a text.

        """
        return self._filter_by_identifier("icao_id", search_icao_id(icao_id), StationsFilter.BY_ICAO_ID)

    def _filter_by_identifier(self, column: str, ids: list[str], selection: StationsFilter) -> StationsResult:
        """Select the stations whose ``column`` is one of ``ids`` (already in the notation of the column)."""
        df = self._stations_to_select_among()

        log.info(f"Filtering for {column}={ids}")

        df_found = df.filter(pl.col(column).is_in(ids))

        # an id the request has no station for leaves it out of the result, which would otherwise be an empty or a
        # shorter one with no word on why (GH-2635)
        found = set(df_found.get_column(column))
        if unknown := [identifier for identifier in ids if identifier not in found]:
            warn_response(
                log,
                "unknown-station",
                f"No station with {column} {', '.join(unknown)} for the requested parameters and "
                f"periods of {type(self).__name__}.",
            )

        self._warn_unplaced(df_found, named=True)

        return StationsResult(
            request=self,
            df=df_found,
            _df_all=df,
            _stations_filter=selection,
        )

    @records_warnings()
    def filter_by_region(self, region: str | Sequence[str]) -> StationsResult:
        """Filter stations by the ``region`` their provider lists them under (GH-4418).

        The region is the source's, not a place: DWD's ``Hamburg`` is the nine stations of the city and also a
        lightship, a platform and a buoy in the North Sea, each with the position the answer holds. Every station of
        the region comes back, with a row for each requested dataset, in the order of the catalogue. The list says
        what a region is called (the ``region`` column of `all`): ``Hamburg`` on ``dwd/observation``, ``HH`` on
        ``dwd/road``.

        A region is compared as a name is, whole: without regard to case, accents or transliteration, and with a
        hyphen or a space counting as one (``hamburg``, ``baden wuerttemberg`` and ``COTES D'ARMOR`` are regions). Not
        fuzzily, and no table of other languages' names is behind it: ``Hesse`` is no ``Hessen``.

        As `filter_by_station_id` it selects among the whole list, whatever the window of the request, so that a
        region with no station in the window is an empty result, not an unknown region.

        Args:
            region: One region or several, as the list writes them (a text is one region, a comma in it is no
                separator).

        Returns:
            StationsResult: The stations of the regions, in catalogue order.

        Raises:
            UnknownRegionError: a region is none of the list's. It names them, the closest regions of the list and the
                regions there are.
            NoRegionsError: the stations of the requested parameters have no region (the column is null). An
                `UnknownRegionError` as well.
            RegionListingIncompleteError: no region was found, the list is empty or none of its stations has a region,
                and the lookup of the stations went without a listing that may hold it (`dwd/observation`,
                `dwd/derived`, `hungaromet/observation`; a directory whose files name stations that are all in the
                list cannot), so it is not known to be unknown: an `UpstreamError`, as for a station asked for by
                its id.
            RequestError: no region is named, or one is blank.
            TypeError: a region is not a text.

        """
        asked = search_regions(region)
        df = self._stations_to_select_among()
        # the listings the lookup went without (`dwd/observation`, `dwd/derived`, `hungaromet/observation`) that may
        # hold a region the list lacks:
        # one that names no station (an empty or missing directory) may hold any, one whose files name their stations
        # only where one of them is not in the list
        listed = set(df.get_column("station_id"))
        gaps = {
            directory: gap.reason
            for directory, gap in self._lookup_gaps().items()
            if gap.station_ids is None or not gap.station_ids <= listed
        }

        log.info(f"Filtering for region={shown_in_log(asked)}")

        if df.is_empty():
            if gaps:
                raise RegionListingIncompleteError([], gaps)
            # as every filter answers a list without stations: no station, and nothing to refuse
            return StationsResult(request=self, df=df, _df_all=df, _stations_filter=StationsFilter.BY_REGION)

        stripped = pl.col("region").str.strip_chars()
        has_region = df.group_by("station_id").agg((stripped.fill_null("") != "").any().alias("has"))
        try:
            regions = select_regions(
                df.get_column("region").drop_nulls().unique().to_list(),
                asked,
                network=type(self).__name__,
                stations=has_region.height,
                without_region=has_region.height - int(has_region.get_column("has").sum()),
            )
        except UnknownRegionError as e:
            if gaps:
                # not known to be unknown: a listing the lookup went without may have it, as for an id (GH-3834); a list
                # without any region (`NoRegionsError`, no region unknown) is no better than an empty one
                raise RegionListingIncompleteError(e.unknown, gaps) from e
            raise

        df_found = df.filter(stripped.is_in(regions))

        # the stations of a region are not named by the caller, as those of a bounding box are not: only the ones that
        # survive the window of the answer are told when a position is wrong
        self._warn_unplaced(df_found, named=False)

        return StationsResult(
            request=self,
            df=df_found,
            _df_all=df,
            _stations_filter=StationsFilter.BY_REGION,
        )

    def filter_by_name(
        self,
        name: str,
        *,
        rank: int = DEFAULT_NAME_RANK,
        threshold: float = 0.8,
    ) -> StationsResult:
        """Filter stations by name.

        Args:
            name: Name of the station.
            rank: Maximum number of stations to return (default `DEFAULT_NAME_RANK`, the best match), by keyword.
                The `stations` listing of the command line and the REST API takes the best
                `DEFAULT_NAME_RANK_LISTING` (5) instead: pass `rank=5` for the same. A station is one
                match however many datasets (rows) it has, and two stations that share a name are two.
                The rows come back best match first: a name that holds the whole query as a run of whole
                words first (matching at any threshold below 1), then the stations found by another name of their place
                (see `threshold`), then the similar names. Among equal matches the station whose listed record
                covers more of the request's window comes first (where it has one), then one that still reports,
                then the longer record, then the closer whole name, then `station_id`. For a window that reaches up to
                today a station that still reports comes before what is covered.
            threshold: Threshold for the fuzzy search, by keyword. The name and the station names are compared
                without regard to case and diacritics, an umlaut written out counting as the umlaut:
                "koeln", "Koln" and "Köln" all find "Köln" (`wetterdienst.util.names`). At any threshold below 1,
                the stations of a place that is also called that are found too ("Munich" finds "München"), where
                the station stands within 50 km of the place (`wetterdienst.util.place_names`).

        The window of the request (`start` and `end`) is applied to the stations first, by the rule of
        `limit_to_window`: a station whose record ends before the window or begins after it is not matched, so that
        the best match is a station that can have a reading in it and not one that closed long ago (GH-3026). The end
        a catalogue publishes lags a station that is still reporting, so a station is kept until the end is that far
        before the window: two days, 62 for monthly and 732 for annual, or the `station_end_tolerance_days` option
        (days, 0 for the exact end) for every resolution. The start is compared exactly, except where the list start
        is not the first value of a station (`eccc/observation`, which compares the station's `FIRST_DATE`). The
        other filters
        (`filter_by_station_id`, `filter_by_rank`, `filter_by_distance`, `filter_by_bbox`, `filter_by_sql`) select
        among the whole list, whatever the window.

        Returns:
            StationsResult: Filtered stations.

        Raises:
            RequestError: ``rank`` is below 1 or ``threshold`` is outside 0 to 1.

        """
        return self._filter_by_name(name, rank, threshold)

    def _stations_matching_name(
        self, name: str, df_all: pl.DataFrame, threshold: float
    ) -> tuple[list[str], dict[str, tuple]]:
        """Give the ids of the stations of `df_all` a name matches, best first, and the tier of each.

        Stations of one tier match the name equally well.
        """
        # WRatio (rapidfuzz's weighted composite of ratio/partial/token-sort/token-set with
        # length-ratio guards) so a short place query matches longer station names: "Kiel" ->
        # "Kiel-Holtenau"/"Kiel-Kronshagen". The previous token_sort_ratio scored by full-string
        # similarity and thus penalised the length gap ("Kiel" vs "Kiel-Holtenau" ~47%), so a bare
        # city name fell below the threshold and returned nothing. The query and the names are folded
        # first, so that "koeln", "Koln" and "Koeln" find "Köln" (`wetterdienst.util.names`).
        #
        # The unit of `rank` is the station, not the row: a station has a row for every dataset asked
        # for, and several stations may share a name. So the names are scored per station (once for
        # each name a station goes by), the best `rank` stations are taken, and their rows come back
        # best match first. A name that holds the whole query as a run of whole words comes before every
        # name that does not, and reaches any threshold below 1 ("Tiefland Sachsen-Anhalt" finds "Sachsen-Anhalt:
        # Tiefland Sachsen-Anhalt", not "Sachsen: Tiefland Sachsen"; "Bayern" all four parts of Bayern), GH-4215.
        # The rule reorders and admits, never lifts the limit: only the best `rank` stations are kept, however
        # many names of a big catalogue hold a short query. Equal scores are common (WRatio gives 90 to any name
        # that holds a short query), so they are broken by the records the list states (`record_order`: the window
        # covered, a station that reports -- that first for a window up to today --, the longer record, GH-4874), then
        # by the closer whole name
        # (`fuzz.ratio`: "Saarland" finds "Rheinland-Pfalz und Saarland: Saarland" before "Rheinland-Pfalz und
        # Saarland: Rhein, Pfalz, Nahe und Mosel", GH-4207). A tie on all is ordered by station_id, which does not
        # depend on how the provider sorts its list. (GH-3025)
        candidates = (
            df_all.select("station_id", "name").unique(maintain_order=True).sort("station_id", maintain_order=True)
        )
        names = candidates.get_column("name").to_list()
        station_ids = candidates.get_column("station_id").to_list()
        # (`start` and `end` are datetimes once the request is built, as above)
        # by the dates the row estimate counts a record by (`_record_bounds`: those of ECCC's list bound no rows)
        order = record_order(
            self._record_bounds(df_all),
            cast("dt.datetime | None", self.start),
            cast("dt.datetime | None", self.end),
            local_date_ends=self._local_date_ends,
        )
        matches = rank_names(
            name, names, threshold, preference=[order.get(station_id, ()) for station_id in station_ids]
        )
        # each station with the tier of its best match, best station first
        tiers: dict[str, tuple] = {}
        for index, _, tier in matches:
            tiers.setdefault(station_ids[index], ("name", *tier))
        found = list(tiers)
        # a place that is also called that ("Munich" for "München", "Warsaw" for "Warschau", GH-5106): its stations
        # come after those whose own name holds the query as words and before those whose name is only similar
        # ("Cologne" gives Köln before Boulogne). A threshold of 1 asks for the exact name
        if threshold < 1:
            by_place = rank_place_names(
                name, df_all.select("station_id", "name", "latitude", "longitude"), preference=order
            )
            if by_place:
                holding = names_holding(name, [names[index] for index, _, _ in matches])
                whole = [station_ids[index] for at, (index, _, _) in enumerate(matches) if at in holding]
                for station_id, tier in by_place:
                    if station_id not in whole:
                        tiers[station_id] = ("place", *tier)
                found = list(dict.fromkeys([*whole, *(station_id for station_id, _ in by_place), *found]))
        return found, tiers

    @records_warnings()
    def _filter_by_name(
        self,
        name: str,
        rank: int = DEFAULT_NAME_RANK,
        threshold: float = 0.8,
        *,
        df_all: pl.DataFrame | None = None,
    ) -> StationsResult:
        """Filter stations by name; `filter_by_name` of this module and of the other surfaces.

        Args:
            name: Name of the station.
            rank: Maximum number of stations to return.
            threshold: Threshold for the fuzzy search.
            df_all: The stations to match the name against, where not every station of the request. Default: all of
                them. Whichever the frame, the window of the request is applied to it first, as `filter_by_name` says.

        Returns:
            StationsResult: Filtered stations.

        """
        # checked before `all()` below, so a wrong type is answered without downloading the whole
        # station index first -- rapidfuzz would raise the same TypeError, one station list later
        if not isinstance(name, str):
            msg = "'name' has to be a string."
            raise TypeError(msg)

        rank = int(rank)
        if rank <= 0:
            msg = "'rank' has to be at least 1."
            raise RequestError(msg)

        threshold = float(threshold)
        if threshold < 0 or threshold > 1:
            msg = "threshold must be between 0.0 and 1.0"
            raise RequestError(msg)

        # only the stations with a record in the window of the request are matched: a station that closed
        # before it is not the best match for a name while a current station of that name has the
        # readings. Applied to a passed `df_all` as well, so that the result does not depend on how the
        # frame was obtained (a frame the window has been applied to already is left as it is)
        # (`start` and `end` are datetimes once the request is built: `_convert_timestamps`)
        df_all = self._limit_to_window(self._stations_to_select_among() if df_all is None else df_all)

        found, tiers = self._stations_matching_name(name, df_all, threshold)
        selected = found[:rank]
        # the stations that match as well as the best one and are not selected, which a warning of an empty answer names
        equal = tuple(station_id for station_id in found[len(selected) :] if tiers[station_id] == tiers[found[0]])

        if selected:
            position = pl.DataFrame({"station_id": selected, "_match": range(len(selected))})
            df = (
                df_all.join(position, on="station_id", how="inner", maintain_order="left")
                .sort("_match", maintain_order=True)
                .drop("_match")
            )
        else:
            df = pl.DataFrame(schema=df_all.schema)

        if df.is_empty():
            log.info(f"No weather stations were found for name {name}")
        self._warn_unplaced(df, named=True)

        return StationsResult(
            request=self,
            df=df,
            _df_all=df_all,
            _stations_filter=StationsFilter.BY_NAME,
            _rank=rank,
            # the stations the name matched, of which the best `rank` are kept (GH-4472)
            _matched=len(found),
            _equal_matches=equal,
        )

    def filter_by_rank(self, latlon: tuple[float, float], rank: int) -> StationsResult:
        """Filter stations by rank.

        Rank is defined by distance to the requested point. The resulting
        ``StationsResult.df`` holds **all** stations with a position sorted by
        distance, not just ``rank`` rows; a station without a latitude or longitude
        has no distance and is left out (a provider whose end timestamps are exact may cut the list to the stations
        with a record in the window first, see ``_stations_to_search``). Because we cannot know upfront which
        stations actually carry data for the request, the ``rank`` limit is applied
        lazily while collecting values. Value collection walks the distance-sorted
        stations and stops once ``rank`` stations that returned anything have been
        consumed. The stations that ended up contributing values are then exposed via
        ``ValuesResult.df_stations``.

        In other words, use ``stations.values().all().df_stations`` (not
        ``stations.df``) to see the ``rank`` closest stations that actually returned
        data. Enable the option ``min_coverage`` to walk past a station that returned data but
        too little of it, with its share judged as ``min_coverage_by`` says.

        Args:
            latlon: Latitude and longitude for the requested point, within -90..90 and -180..180 degrees.
            rank: Number of stations requested.

        Returns:
            StationsResult: Stations sorted by distance (see note above on ``rank``).

        Raises:
            LocationOutOfRangeError: Where the latitude or the longitude is outside that range, or is NaN.
            RequestError: ``rank`` is below 1.

        """
        return self._filter_by_rank(latlon, rank)

    @records_warnings()
    def _filter_by_rank(
        self,
        latlon: tuple[float, float],
        rank: int,
        *,
        df_all: pl.DataFrame | None = None,
    ) -> StationsResult:
        """Filter stations by rank; `filter_by_rank` for the callers that hold the station list already.

        Args:
            latlon: Latitude and longitude for the requested point.
            rank: Number of stations requested.
            df_all: This request's own ``all().df``, for a caller that has it already; built here
                where left out.

        Returns:
            StationsResult: Stations sorted by distance.

        """
        from wetterdienst.util.geo import derive_nearest_neighbours  # noqa: PLC0415

        rank = int(rank)
        if rank <= 0:
            msg = "'rank' has to be at least 1."
            raise RequestError(msg)
        # setup spatial parameters; a point off the globe is refused before the station list is built, as
        # `summarize` does, and not ranked by the distances its wrapped coordinates have (GH-3717)
        q_lat, q_lon = float(latlon[0]), float(latlon[1])
        require_location_in_range(q_lat, q_lon)
        df_all = self._stations_to_search(self._stations_to_select_among() if df_all is None else df_all)
        latitudes = df_all.get_column("latitude").to_arrow()
        longitudes = df_all.get_column("longitude").to_arrow()
        distances = derive_nearest_neighbours(
            latitudes=latitudes,
            longitudes=longitudes,
            q_lat=q_lat,
            q_lon=q_lon,
        )
        # add distances and sort by distance. A station without a position has none, and a null
        # sorts first, ahead of the nearest station: it is left out, as `filter_by_distance` and
        # `filter_by_bbox` leave it out (GH-2380)
        df = df_all.with_columns(pl.lit(pl.Series(distances, dtype=pl.Float64)).alias("distance"))
        located = df.filter(pl.col("distance").is_not_null()).sort(by=["distance", "station_id"], maintain_order=True)
        if located.is_empty() and not df.is_empty():
            log.info("None of the stations has a position to be ranked by")
        # a search by place can never answer with a station that has no position: the ones the source got wrong
        # are told, among all of the stations it searched
        self._warn_unplaced(df_all, named=False)
        self._warn_no_positions()
        df = located
        return StationsResult(
            request=self,
            df=df,
            _df_all=df_all,
            _stations_filter=StationsFilter.BY_RANK,
            _rank=rank,
        )

    def filter_by_distance(self, latlon: tuple[float, float], distance: float, *, unit: str = "km") -> StationsResult:
        """Filter stations by distance.

        Args:
            latlon: Latitude and longitude for the requested point, within -90..90 and -180..180 degrees.
            distance: Maximum distance to the requested point.
            unit: Unit of the distance, by keyword.

        Returns:
            StationsResult: Filtered stations.

        Raises:
            LocationOutOfRangeError: Where the latitude or the longitude is outside that range, or is NaN, or the
                distance is NaN, infinite or negative.

        """
        return self._filter_by_distance(latlon, distance, unit)

    @records_warnings()
    def _filter_by_distance(
        self,
        latlon: tuple[float, float],
        distance: float,
        unit: str = "km",
        *,
        df_all: pl.DataFrame | None = None,
    ) -> StationsResult:
        """Filter stations by distance; `filter_by_distance` for the callers that hold the station list already.

        Args:
            latlon: Latitude and longitude for the requested point.
            distance: Maximum distance to the requested point.
            unit: Unit of the distance.
            df_all: This request's own ``all().df``, for a caller that has it already; built here
                where left out.

        Returns:
            StationsResult: Filtered stations.

        """
        distance = float(distance)
        require_finite("distance", distance)

        # Theoretically a distance of 0 km is possible. A negative one is refused as a NaN or an infinite one is, by one
        # error type for a distance that is no number of at least 0 (GH-4809): it is a `ValueError` still
        if distance < 0:
            msg = "'distance' has to be at least 0"
            raise LocationOutOfRangeError(msg)

        unit = unit.strip()

        # imported here: `measurement` imports sympy, which is 0.14 s of the 0.5 s a `values` command takes to start,
        # and only a request by distance reads it (GH-3809)
        from measurement.measures import Distance  # noqa: PLC0415
        from measurement.utils import guess  # noqa: PLC0415

        distance_in_km = guess(distance, unit, [Distance]).km

        # the rank only limits value collection later on: `df` holds every located station whatever
        # it is, so asking for one spares building the station index again just to count it
        ranked = self._filter_by_rank(latlon, 1, df_all=df_all)

        df = ranked.df.filter(pl.col("distance").le(distance_in_km))

        if df.is_empty():
            log.info("No weather stations were found for the provided coordinates")

        return StationsResult(
            request=self,
            df=df,
            _df_all=ranked._df_all,  # noqa: SLF001
            _stations_filter=StationsFilter.BY_DISTANCE,
        )

    @records_warnings()
    def filter_by_bbox(self, *, left: float, bottom: float, right: float, top: float) -> StationsResult:
        """Filter stations by bounding box.

        Args:
            left: Left border of the bounding box.
            bottom: Bottom border of the bounding box.
            right: Right border of the bounding box.
            top: Top border of the bounding box.

        Returns:
            StationsResult: Filtered stations.

        Raises:
            LocationOutOfRangeError: Where a border is NaN or infinite.
            InvalidBoundingBoxError: Where the borders are the wrong way round.

        """
        left, bottom, right, top = float(left), float(bottom), float(right), float(top)
        for name, border in (("left", left), ("bottom", bottom), ("right", right), ("top", top)):
            require_finite(f"bbox {name} border", border)

        if left >= right:
            msg = "bbox left border should be smaller then right"
            raise InvalidBoundingBoxError(msg)

        if bottom >= top:
            msg = "bbox bottom border should be smaller then top"
            raise InvalidBoundingBoxError(msg)

        df_all = self._stations_to_search(self._stations_to_select_among())

        df = df_all.filter(
            pl.col("latitude").is_between(bottom, top, closed="both")
            & pl.col("longitude").is_between(left, right, closed="both"),
        )

        if df.is_empty():
            log.info(f"No weather stations were found for bbox {left}/{bottom}/{top}/{right}")
        # as `filter_by_rank` does: a station with no position is in no box
        self._warn_unplaced(df_all, named=False)
        self._warn_no_positions()

        return StationsResult(request=self, df=df, _df_all=df_all, _stations_filter=StationsFilter.BY_BBOX)

    @records_warnings()
    def filter_by_sql(self, sql: str) -> StationsResult:
        """Filter stations by SQL query.

        The condition runs in DuckDB on a restricted connection (see `wetterdienst.io.sql_filter.filter_by_sql`);
        the restrictions are defence in depth, not a sandbox: never pass text from someone you do not trust. The time
        a condition runs, memory outside DuckDB's limit and the process itself are not protected.

        Args:
            sql: SQL query to filter stations by.

        Returns:
            StationsResult: Filtered stations.

        """
        df_all = self._stations_to_select_among()
        # the same filter a result runs, rather than a second copy of it naming the two timestamp
        # columns a stations frame happens to have and calling whatever comes back UTC
        df = filter_by_sql(df_all, sql)
        if df.is_empty():
            log.info(f"No stations were found for sql {sql}")
        self._warn_unplaced(df, named=True)
        return StationsResult(request=self, df=df, _df_all=df_all, _stations_filter=StationsFilter.BY_SQL)

    @records_warnings()
    def interpolate(self, latlon: tuple[float, float], *, elevation: float | None = None) -> InterpolatedValuesResult:
        """Interpolate values across multiple stations.

        At each timestamp it blends the natural neighbours of the point among the stations with a reading, with their
        natural neighbour (Sibson) weights; where those stations do not surround the point, the value is null. A
        station within 1 km of the point (`estimate_nearby_radius`) answers alone.

        Args:
            latlon: Latitude and longitude for the requested point.
            elevation: Elevation of the requested point in metres above sea level. Given, the quantities that fall with
                elevation -- air temperature, dew point, pressure at station height -- are brought from
                each station's altitude to this one before being interpolated, which is what tells a
                valley reading from a summit one. Left out, the readings are interpolated as they come.

        Returns:
            InterpolatedValuesResult: Interpolated values.

        Raises:
            NoStationsWithElevationError: Where an elevation is asked about and leaving out the
                stations whose elevation the provider does not report leaves nothing that can answer
                it. A few providers report no elevation for any station.
            RequestError: Where the elevation is NaN or infinite, or, for a pressure at station height, outside -500 to
                9000 m.

        """
        return self._interpolate(latlon, elevation)

    def _interpolate(
        self,
        latlon: tuple[float, float],
        elevation: float | None,
        *,
        df_all: pl.DataFrame | None = None,
    ) -> InterpolatedValuesResult:
        """Do `interpolate` with the station list `all()` gave, where the caller has it already.

        The core ranks the stations near the point and the result names the stations taken, both off
        this one frame, so that the provider builds its station list once.
        """
        from wetterdienst.core.util import with_placement  # noqa: PLC0415

        _require_finite_elevation(elevation)
        # utm is imported by the module, so a missing one surfaces from this
        interpolate = import_optional("wetterdienst.core.interpolate", "Interpolation", extra="interpolation")
        get_interpolated_df, place_in_utm = interpolate.get_interpolated_df, interpolate.place_in_utm

        if not self.start:
            msg = "start and end are required for interpolation"
            raise MissingTimeIntervalError(msg)

        resolutions = {
            parameter.dataset.resolution.value for parameter in self.parameters if isinstance(parameter, ParameterModel)
        }

        if resolutions.intersection(
            {Resolution.MINUTE_1, Resolution.MINUTE_5, Resolution.MINUTE_6, Resolution.MINUTE_10}
        ):
            log.warning("Interpolation might be slow for high resolutions due to mass of data")

        lat, lon = latlon
        lat, lon = float(lat), float(lon)
        # a point UTM cannot place is refused before the station list is built, as the core does
        place_in_utm(lat, lon)
        if df_all is None:
            df_all = self._stations_to_estimate_among("interpolation")
        data_updated: dict[str, dt.datetime] = {}
        placements: dict[str, StationPlacement] = {}
        with answer_cut_to_window():
            interpolated = get_interpolated_df(
                self._for_estimating(),
                lat,
                lon,
                elevation,
                df_all=df_all,
                data_updated=data_updated,
                placements=placements,
            )
        df_interpolated = self._as_asked(interpolated)
        # the elevation belongs in the name: two elevations at one point are two different
        # answers, and sharing an id would merge them wherever the id is what identifies a series
        point = (
            f"interpolation({lat:.4f},{lon:.4f})"
            if elevation is None
            else f"interpolation({lat:.4f},{lon:.4f},{elevation:.1f}m)"
        )
        station_id = create_station_id_from_string(point)
        df_interpolated = coerce(
            df_interpolated.select(
                pl.lit(station_id).alias("station_id"),
                *(pl.col(column) for column in INTERPOLATED_SCHEMA if column != "station_id"),
            ),
            INTERPOLATED_SCHEMA,
        )
        df_stations = with_placement(
            df_all.join(
                other=df_interpolated.select(pl.col("taken_station_ids").alias("station_id"))
                .explode("station_id", empty_as_null=True)
                .unique(),
                on="station_id",
                maintain_order="left",
            ),
            placements,
        )
        stations_result = StationsResult(
            request=self,
            df=df_stations,
            _df_all=df_all,
            _stations_filter=StationsFilter.BY_STATION_ID,
        )
        return InterpolatedValuesResult(
            df=df_interpolated,
            stations=stations_result,
            data_updated_at=newest(
                data_updated[station_id]
                for station_id in df_stations.get_column("station_id").unique()
                if station_id in data_updated
            ),
            latlon=latlon,
            elevation=elevation,
        )

    @records_warnings()
    def interpolate_by_station_id(self, station_id: str, *, elevation: float | None = None) -> InterpolatedValuesResult:
        """Use .interpolate with station_id instead of latlon.

        Answers at the station's own altitude unless told another: naming a point by a station
        names its elevation as well, and it is the one case where an interpolation knows the elevation
        of its target without being told. For the reading uncorrected, pass the station's
        coordinates to `interpolate` instead.

        Raises:
            NoStationsWithElevationError: Where leaving out the stations of unknown elevation leaves
                nothing that can answer at this station's altitude. There is no elevation to omit
                here, so the reading as it came is asked for by coordinates: pass the station's
                own to `interpolate`.
            LocationOutOfRangeError: Where the station has no position, such as a NOAA GHCN hourly
                station listed at 0.0, 0.0 or named BOGUS.

        """
        _require_finite_elevation(elevation)
        from wetterdienst.core.util import named_station_elevation  # noqa: PLC0415

        df_all = self._stations_to_select_among()
        latitude, longitude, station_elevation = self._get_position_by_station_id(station_id, df_all=df_all)
        return self._interpolate(
            (latitude, longitude),
            elevation if elevation is not None else named_station_elevation(self.parameters, station_elevation),
            df_all=df_all,
        )

    @records_warnings()
    def summarize(self, latlon: tuple[float, float], *, elevation: float | None = None) -> SummarizedValuesResult:
        """Summarize values across multiple stations.

        Summarize means we take any available data of the closest station as representative for the timestamp.

        Args:
            latlon: Latitude and longitude for the requested point, within -90..90 and -180..180 degrees as on
                the REST API; the poles are allowed, since the nearest station is picked with no projection.
            elevation: Elevation of the requested point in metres above sea level. Given, a reading of a quantity that
                falls with height is brought from the station's altitude to this one -- which
                matters more here than in an interpolation, one station's reading standing for the
                point with nothing to soften the difference.

        Returns:
            SummarizedValuesResult: Summarized values.

        Raises:
            LocationOutOfRangeError: Where the latitude or the longitude is outside that range, or is NaN.
            NoStationsWithElevationError: Where an elevation is asked about and leaving out the
                stations whose elevation the provider does not report leaves nothing that can answer
                it. A few providers report no elevation for any station.
            RequestError: Where the elevation is NaN or infinite, or, for a pressure at station height, outside -500 to
                9000 m.
            LocationOutOfRangeError: Where the latitude or longitude is NaN or infinite.

        """
        return self._summarize(latlon, elevation)

    def _summarize(
        self,
        latlon: tuple[float, float],
        elevation: float | None,
        *,
        df_all: pl.DataFrame | None = None,
    ) -> SummarizedValuesResult:
        """Do `summarize` with the station list `all()` gave, where the caller has it already.

        The core ranks the stations near the point and the result names the stations taken, both off
        this one frame, so that the provider builds its station list once.
        """
        from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
        from wetterdienst.core.util import with_placement  # noqa: PLC0415

        lat, lon = float(latlon[0]), float(latlon[1])
        require_location_in_range(lat, lon)
        _require_finite_elevation(elevation)

        if not self.start:
            msg = "start and end are required for summarization"
            raise MissingTimeIntervalError(msg)

        resolutions = {
            parameter.dataset.resolution.value for parameter in self.parameters if isinstance(parameter, ParameterModel)
        }

        if resolutions.intersection(
            {Resolution.MINUTE_1, Resolution.MINUTE_5, Resolution.MINUTE_6, Resolution.MINUTE_10}
        ):
            log.warning("Summary might be slow for high resolutions due to mass of data")

        if df_all is None:
            df_all = self._stations_to_estimate_among("summary")
        data_updated: dict[str, dt.datetime] = {}
        placements: dict[str, StationPlacement] = {}
        with answer_cut_to_window():
            summarized = get_summarized_df(
                self._for_estimating(),
                lat,
                lon,
                elevation,
                df_all=df_all,
                data_updated=data_updated,
                placements=placements,
            )
        summarized_values = self._as_asked(summarized)
        # the elevation belongs in the name: two elevations at one point are two different
        # answers, and sharing an id would merge them wherever the id is what identifies a series
        point = (
            f"summary({lat:.4f},{lon:.4f})" if elevation is None else f"summary({lat:.4f},{lon:.4f},{elevation:.1f}m)"
        )
        station_id = create_station_id_from_string(point)
        summarized_values = coerce(
            summarized_values.select(
                pl.lit(station_id).alias("station_id"),
                *(pl.col(column) for column in SUMMARIZED_SCHEMA if column != "station_id"),
            ),
            SUMMARIZED_SCHEMA,
        )
        df_stations = with_placement(
            df_all.join(
                other=summarized_values.select(pl.col("taken_station_id")).unique(),
                left_on="station_id",
                right_on="taken_station_id",
                maintain_order="left",
            ),
            placements,
        )
        stations_result = StationsResult(
            request=self,
            df=df_stations,
            _df_all=df_all,
            _stations_filter=StationsFilter.BY_STATION_ID,
        )
        return SummarizedValuesResult(
            df=summarized_values,
            stations=stations_result,
            data_updated_at=newest(
                data_updated[station_id]
                for station_id in df_stations.get_column("station_id").unique()
                if station_id in data_updated
            ),
            latlon=latlon,
            elevation=elevation,
        )

    @records_warnings()
    def summarize_by_station_id(self, station_id: str, *, elevation: float | None = None) -> SummarizedValuesResult:
        """Use .summarize with station_id instead of latlon.

        Answers at the station's own altitude unless told another, as `interpolate_by_station_id`
        does.

        Raises:
            NoStationsWithElevationError: Where leaving out the stations of unknown elevation leaves
                nothing that can answer at this station's altitude. There is no elevation to omit
                here, so the reading as it came is asked for by coordinates: pass the station's
                own to `summarize`.
            LocationOutOfRangeError: Where the station has no position, as `interpolate_by_station_id`
                says, or one outside -90..90 and -180..180 degrees, as `summarize` says.

        """
        _require_finite_elevation(elevation)
        from wetterdienst.core.util import named_station_elevation  # noqa: PLC0415

        df_all = self._stations_to_select_among()
        latitude, longitude, station_elevation = self._get_position_by_station_id(station_id, df_all=df_all)
        return self._summarize(
            (latitude, longitude),
            elevation if elevation is not None else named_station_elevation(self.parameters, station_elevation),
            df_all=df_all,
        )

    def _for_estimating(self) -> TimeseriesRequest:
        """Give the request `interpolate` and `summarize` read the stations' values through.

        Both read a long frame named by canonical parameter: they pick a parameter's rows by its
        canonical name and take the `value` column. A caller's `humanize=False` left them
        matching no row at all, and `shape="wide"` has no `value` column (GH-2331). So the
        values are read as long and humanized whatever the caller's options say, on a copy, so
        that the caller's own request keeps them. `_as_asked` names the result the caller's way.
        The copy drops nulls as the caller's options do, which a wide shape does not.
        """
        options = cast("Options", self.options)
        if options.shape == "long" and options.humanize:
            return self
        request = copy.copy(self)
        request.options = options.replace(shape="long", humanize=True, drop_nulls=options.drop_nulls_effective)
        return request

    def _as_asked(self, df: pl.DataFrame) -> pl.DataFrame:
        """Name an interpolated or summarized frame's parameters as the caller's `humanize` does.

        The frame comes back long whatever `shape` says: one estimate per row, with the distance
        and the stations it was drawn from beside it, has no wide form.
        """
        if cast("Options", self.options).humanize:
            return df
        name = pl.col("parameter")
        for parameter in self.parameters:
            if not isinstance(parameter, ParameterModel):
                continue
            name = (
                pl.when(
                    pl.col("resolution").eq(parameter.dataset.resolution.name),
                    pl.col("dataset").eq(parameter.dataset.name.lower()),
                    pl.col("parameter").eq(parameter.name),
                )
                .then(pl.lit(parameter.name_original))
                .otherwise(name)
            )
        # sorted again, as the cores sorted by the canonical names: `tmk` is `values`' first under
        # `humanize=False` and came last here, behind `txk` (`temperature_air_max_2m`)
        return df.with_columns(name.alias("parameter")).sort(["resolution", "dataset", "parameter", "timestamp"])

    def _get_latlon_by_station_id(self, station_id: str) -> tuple[float, float]:
        """Get latlon for a station_id.

        Used for .summary/.interpolate. Typically, we expect a latlon tuple of floats, but
        we want users to be able to request for a station id as well.
        """
        latitude, longitude, _ = self._get_position_by_station_id(station_id)
        return latitude, longitude

    def _knows_station_outside_parameters(self, station_id: str) -> bool:  # noqa: ARG002
        """Tell whether the provider knows a station that the station list of this request does not hold.

        For a provider whose list depends on the requested parameters (`noaa/ghcn` daily holds only the stations that
        have one of them), where a station asked for by its id and not listed may exist all the same: it lacks the
        parameters (`StationLacksParametersError`), and the id is not wrong. The default cannot tell and says no,
        which is the answer for a provider whose list is the same for every parameter: a station that is not in it
        is not known. A provider overrides it with a lookup that is cheap or already cached, and which is only made
        once the id is not found.
        """
        return False

    def _parameter_names(self) -> list[str]:
        """Name the requested parameters as `resolution/dataset/parameter`, or `resolution/dataset` for all of one."""
        by_dataset: dict[tuple[str, str], list[ParameterModel]] = {}
        for parameter in self.parameters:
            if isinstance(parameter, ParameterModel):
                by_dataset.setdefault((parameter.dataset.resolution.name, parameter.dataset.name), []).append(parameter)
        names = []
        for (resolution, dataset), parameters in by_dataset.items():
            if {p.name for p in parameters} == {p.name for p in parameters[0].dataset.parameters}:
                names.append(f"{resolution}/{dataset}")
            else:
                names.extend(f"{resolution}/{dataset}/{p.name}" for p in parameters)
        return names

    def _get_position_by_station_id(
        self,
        station_id: str,
        *,
        df_all: pl.DataFrame | None = None,
    ) -> tuple[float, float, float | None]:
        """Get the coordinates and the elevation of a station.

        The elevation comes along because naming a point by a station names its altitude too, which
        is otherwise the one thing an interpolation cannot know about its target. It is null for
        the providers that do not report one.

        A station requested at several resolutions has a row in each one's station list, and the
        lists can disagree: NOAA GHCN's hourly list gives no elevation for hundreds of the stations
        its daily list does. The coordinates are the first row's that has both, and the elevation
        the first one known across those rows, so whether either is known does not depend on which
        resolution the parameters named first. An elevation of 0.0 is none where the network lists it for a
        station it knows no elevation of (`ELEVATION_ZERO_IS_UNKNOWN`), so such a station is asked about without one.

        Raises:
            StationNotFoundError: Where the station is not listed.
            StationLacksParametersError: Where it is not listed and the provider knows it for other parameters than
                the requested ones (`_knows_station_outside_parameters`).
            StationListingIncompleteError: Where it is not listed and the lookup of the stations went without a listing
                the station may be in (`dwd/observation`, `dwd/derived`, `hungaromet/observation`: a directory that came
                back empty or missing, or that lists no description), so that it is not known to be unknown.
            LocationOutOfRangeError: Where no row of the station gives both a latitude and a longitude.

        """
        station_id = self._parse_station_id(pl.Series(values=to_list(station_id)))[0]
        if df_all is None:
            df_all = self._stations_to_select_among()
        stations = df_all.filter(pl.col("station_id").eq(station_id))
        if stations.is_empty():
            if gaps := self._gaps_that_may_list(station_id):
                # not known to be unknown: the lookup went without a listing the station may be in (GH-3834)
                raise StationListingIncompleteError(station_id, gaps)
            if self._knows_station_outside_parameters(station_id):
                # the station exists and only lacks the parameters, which the caller changes, not the id (GH-4272)
                raise StationLacksParametersError(station_id, self._parameter_names())
            msg = f"no station found for {station_id}: no station of this request has this id"
            raise StationNotFoundError(msg)
        located = pl.col("latitude").is_not_null() & pl.col("longitude").is_not_null()
        from wetterdienst.core.util import zero_elevation_is_unknown  # noqa: PLC0415

        known = pl.col("elevation").is_not_null()
        if zero_elevation_is_unknown(self):
            # a network that lists 0.0 for a station of which it knows no elevation names no elevation to
            # answer at, as the stations an estimate is made from have none (GH-3708)
            known &= pl.col("elevation").ne(0.0)
        lat, lon, elevation = stations.select(
            pl.col("latitude").filter(located).first(),
            pl.col("longitude").filter(located).first(),
            pl.col("elevation").filter(known).first(),
        ).row(0)
        if lat is None or lon is None:
            # a postcode of DWD derived's climate_correction_factor, or a NOAA GHCN hourly station
            # listed at 0.0, 0.0 or named BOGUS (GH-2380): there is no point to estimate at
            msg = f"station {station_id} has no position to interpolate or summarize at"
            raise LocationOutOfRangeError(msg)
        return lat, lon, elevation


# inspect, and with it help() and IPython, read a class's arguments off its __new__ where the class
# defines one beside its __init__, and the variadic refusal above names none: point it at the
# arguments __init__ takes, which a direct subclass that is no dataclass of its own inherits as they
# are
# (`__wrapped__` is no attribute a function is declared to have, which is how `inspect` looks it up)
TimeseriesRequest.__new__.__wrapped__ = TimeseriesRequest.__init__  # ty: ignore[missing-attribute]
