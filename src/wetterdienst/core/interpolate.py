# Copyright (c) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Interpolation for weather data.

An estimate at a point is, at each timestamp, the natural neighbour (Sibson) blend (`core.natural_neighbour`) of the
stations that have a reading then, among those in the parameter's radius that the station list lists for that time and
that can answer at the elevation asked about. A station nearer than `estimate_nearby_radius` answers alone.

Which stations those weights go to follows from the positions in the station list, so the walk reads the neighbours of
the point, takes them again without those that have no reading at a timestamp, and reads what that brings in, until
every timestamp's neighbours are read. Leaving out a station that is no neighbour changes no weight, so the answer is
that of all the stations in the radius, and depends neither on the order of reading nor on the window asked for.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple, cast

import polars as pl
import utm
from tqdm import tqdm
from utm.error import OutOfRangeError

from wetterdienst.core.natural_neighbour import natural_neighbour_weights
from wetterdienst.core.reach_warnings import (
    SurroundedParameter,
    estimated_parameters,
    warn_no_station_within_distance,
    warn_parameters_not_estimated,
    warn_point_not_surrounded,
)
from wetterdienst.core.summary_walk import listed_dates
from wetterdienst.core.util import (
    DroppedForElevation,
    can_answer_at_elevation,
    count_stations_in_reach,
    decimals_for,
    height_correction_for,
    hold_stations_in_reach,
    no_elevation_in_reach_error,
    one_row_per_station,
    open_parameter_data,
    place_station,
    reduce_to_elevation,
    report_elevation_exclusions,
    require_elevation_for_pressure,
    too_few_for_an_interpolation,
    unanswerable_at_elevation,
    widest_station_distance,
    zero_elevation_is_unknown,
)
from wetterdienst.exceptions import LocationOutOfRangeError
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.model.parameter_rows import EstimateLeftOut
from wetterdienst.model.plausibility import leave_out_suspect
from wetterdienst.model.schema import INTERPOLATED_SCHEMA, select_schema
from wetterdienst.util.cancellation import check as check_cancelled
from wetterdienst.util.logging import TqdmToLogger
from wetterdienst.util.polars_util import without_negative_zero
from wetterdienst.util.progress import progress_bar

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Callable, Iterable

    from wetterdienst.core.util import HeightCorrection, StationPlacement, _ParameterData
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.options import Options
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

# what an interpolation needs around a point: three stations that surround it
STATIONS_NEEDED = 3
#: the stations listed for a timestamp that an interpolation weighs, the nearest ones, where each station read costs a
#: request of a quota (`_station_read_costs_quota`: KNMI, AEMET). Elsewhere all in the radius are weighed
STATIONS_UNDER_A_QUOTA = 12
# the latitudes UTM covers, as `utm.from_latlon` checks them
UTM_LATITUDE_MIN = -80
UTM_LATITUDE_MAX = 84

# Occurrence thresholding is applied to the quantities the canonical parameter table marks
# `zero_inflated`: linear interpolation between a station that recorded rain and one that recorded
# none produces a spurious small positive, a drizzle that fell nowhere. We suppress those by also
# interpolating a binary occurrence field and zeroing out the result when too little of the weight
# lies with stations that recorded a positive value (`occurrence_share`). Which quantities those are
# is a property of the quantity, so it is declared once in `metadata.parameter_table` rather than
# listed here.
#: the share of the weight that must be wet, finer than daily and from a day up (`occurrence_share`)
_SHARE_BELOW_A_DAY = 0.3
_SHARE_FROM_A_DAY = 0.5
_DAILY_AND_COARSER = (Resolution.DAILY, Resolution.MONTHLY, Resolution.ANNUAL)
#: endings of the names that are a total over a day or more in a dataset of any resolution
_NAMES_OF_A_DAY_OR_MORE = ("_last_24h", "_multiday")


def occurrence_share(resolution: Resolution, parameter: str) -> float:
    """Give the share of the weight that must lie with wet stations for an interpolated value to be kept.

    0.3 for values finer than daily, 0.5 for daily and coarser ones, a 24 h or multi-day total in a finer dataset
    included (GH-5195). Zeroing drops what the wet stations hold, and rain over a short time is often local, so a
    half loses much of it: leaving out one DWD station at a time over a year, totals came out 14 % low at 10
    minutes, 8 % at 1 hour and 3 % at 6 hours with 0.5, and 4 %, 2.5 % and 1 % with 0.3. Daily totals were 0.9 %
    low with 0.5. The lower share costs a little on single values: 2 to 7 % more mean absolute error, and more
    light drizzle. Only precipitation amounts were measured, and not at 1, 5 or 15 minutes.
    """
    from_a_day = resolution in _DAILY_AND_COARSER or parameter.endswith(_NAMES_OF_A_DAY_OR_MORE)
    return _SHARE_FROM_A_DAY if from_a_day else _SHARE_BELOW_A_DAY


class Weights:
    """The weight of each station of a set that has a reading, computed once for each set."""

    def __init__(
        self,
        positions: dict[str, tuple[float, float, float]],
        point: tuple[float, float],
        nearby_station_distance: float | None,
    ) -> None:
        """Hold the stations as `(x, y, distance)`, the point in the same frame and the nearby-station distance."""
        self._positions = positions
        self._point = point
        self._nearby = nearby_station_distance
        self._weights: dict[tuple[str, ...], dict[str, float] | None] = {}

    def __call__(self, station_ids: tuple[str, ...]) -> dict[str, float] | None:
        """Give the weights of the stations, nearest first as the ids are, or None where they give no value.

        The first station nearer than the nearby-station distance has the whole weight.
        """
        if station_ids not in self._weights:
            # the work ends between two sets when the request's answer is gone
            check_cancelled()
            nearby = next(
                (s for s in station_ids if self._nearby is not None and self._positions[s][2] < self._nearby), None
            )
            if nearby is not None:
                self._weights[station_ids] = {nearby: 1.0}
            else:
                weights = natural_neighbour_weights([self._positions[s][:2] for s in station_ids], self._point)
                self._weights[station_ids] = (
                    None if weights is None else {station_ids[i]: weights[i] for i in sorted(weights)}
                )
        return self._weights[station_ids]


class _Plan(NamedTuple):
    """What one parameter of the request is estimated from."""

    key: tuple[str, str, str]
    parameter: ParameterModel
    correction: HeightCorrection
    #: the candidates, nearest first
    station_ids: list[str]
    #: a column for each candidate, true at the timestamps of the answer it is listed for
    listed: pl.DataFrame
    data: _ParameterData


def place_in_utm(latitude: float, longitude: float) -> tuple[float, float, int, str]:
    """Place a point in UTM, which covers 80 deg S to 84 deg N.

    Raises:
        LocationOutOfRangeError: where the point is beyond, which is the caller's to move

    """
    try:
        return utm.from_latlon(latitude, longitude)
    except OutOfRangeError as e:
        raise LocationOutOfRangeError(str(e)) from e


def get_interpolated_df(
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    elevation: float | None = None,
    *,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None,
) -> pl.DataFrame:
    """Get the interpolated DataFrame for the given request and location.

    Args:
        request: TimeseriesRequest
        latitude: latitude of the point to interpolate
        longitude: longitude of the point to interpolate
        elevation: elevation of the point in metres, to bring each station's readings to
        df_all: the station list `request.all()` gave, for a caller that has it already; built here
            where left out
        data_updated: a dict the date is put into that the source states for the data of each station that gave a
            value (`data_updated_at` of its values), by `station_id`; the answer has the newest of those it was made of
        placements: a dict the distance of each station that gave a value, and its elevation against the point's, is
            put into, by `station_id`; the answer names them for the stations its rows were made of

    Raises:
        NoStationsWithElevationError: where an elevation is asked about and leaving out the stations
            of unknown elevation leaves nothing that can answer it

    """
    utm_x, utm_y, zone_number, zone_letter = place_in_utm(latitude, longitude)
    options = cast("Options", request.options)
    coverage: dict[tuple[str, str, str], Coverage] = {}
    walk_weights: list[Weights] = []
    stations_dict, param_dict, dropped_for_elevation, too_few = request_stations(
        request,
        latitude,
        longitude,
        utm_x=utm_x,
        utm_y=utm_y,
        elevation=elevation,
        zone=(zone_number, zone_letter),
        df_all=df_all,
        data_updated=data_updated,
        placements=placements,
        coverage=coverage,
        weights=walk_weights,
    )
    df = calculate_interpolation(
        utm_x,
        utm_y,
        stations_dict,
        param_dict,
        options.estimate_nearby_radius,
        weights=walk_weights[0] if walk_weights else None,
    )
    warn_unsurrounded(df, coverage, dropped_for_elevation, options=options)
    # after the frame is built, not before: a parameter the exclusions left with two stations
    # holds columns and still interpolates to nothing, and only the frame knows that
    report_elevation_exclusions(
        df,
        param_dict,
        dropped_for_elevation,
        elevation,
        stations_needed=STATIONS_NEEDED,
        nearby_station_distance=options.estimate_nearby_radius,
        too_few=too_few,
        # the listed stations, whether they have a value or not (GH-5191)
        kept={key: of_key.listed for key, of_key in coverage.items()},
    )
    return df


class Coverage(NamedTuple):
    """What the station list holds for a parameter: how many candidates, and whether they surround the point."""

    listed: int
    #: distance of the nearest candidate, in km
    nearest: float
    #: whether the candidates listed at some timestamp of the answer give the point a value, had they all a reading
    listed_surround: bool
    #: whether those that gave a value, at whatever timestamps, do. Where none gave one, True only if each of them that
    #: is weighed at some timestamp was read: one not read could not have given the point a value beside the others
    values_surround: bool
    #: whether any of them gave a value
    gave_values: bool
    #: whether, at some timestamp, more were listed than the most that are weighed
    capped: bool
    #: whether the most that are weighed are listed at every timestamp, so that one farther out is at none
    full: bool


def warn_unsurrounded(
    df: pl.DataFrame,
    coverage: dict[tuple[str, str, str], Coverage],
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    *,
    options: Options,
) -> None:
    """Tell (`point-not-surrounded`) of each parameter that has stations and came back null at every timestamp.

    Read off the finished frame, as `report_elevation_exclusions` reads it: a parameter some row answered has a value
    and nothing to tell. The stations listed for one that has none may not surround the point, which the walk saw
    before it read one, or those of them that gave a value may not. Where those do surround it, the nulls are gaps in
    their readings, and this says nothing. One whose stations were left out
    for their elevation and that has fewer than three left is that function's to tell; with three or more left it is
    told here, as any other (GH-5170).
    """
    keys = ("resolution", "dataset", "parameter")
    # a window that holds no timestamp of the resolution has no row to be null
    present = set(df.select(keys).unique().iter_rows())
    answered = set(df.drop_nulls("value").select(keys).unique().iter_rows())
    nearby = options.estimate_nearby_radius
    unanswered = []
    for param_key, of_key in coverage.items():
        if param_key in answered or param_key not in present:
            continue
        # `report_elevation_exclusions` tells of these: too few left, or a station lost that would have answered alone
        if (dropped := dropped_for_elevation.get(param_key)) is not None and (
            of_key.listed < STATIONS_NEEDED or (nearby is not None and dropped.nearest < nearby)
        ):
            continue
        if of_key.listed_surround and of_key.values_surround:
            continue
        unanswered.append(
            SurroundedParameter(
                *param_key,
                listed=of_key.listed,
                nearest=of_key.nearest,
                listed_surround=of_key.listed_surround,
                gave_values=of_key.gave_values,
                capped=of_key.capped,
                full=of_key.full,
                without_elevation=dropped.count if dropped else 0,
            )
        )
    warn_point_not_surrounded(options, unanswered)


def request_stations(  # noqa: C901, PLR0915
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    *,
    utm_x: float,
    utm_y: float,
    elevation: float | None = None,
    zone: tuple[int, str] | None = None,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None,
    coverage: dict[tuple[str, str, str], Coverage] | None = None,
    weights: list[Weights] | None = None,
) -> tuple[dict, dict, dict[tuple[str, str, str], DroppedForElevation], set[tuple[str, str, str]]]:
    """Request the stations for the interpolation.

    Args:
        request: TimeseriesRequest object
        latitude: latitude of the point to interpolate
        longitude: longitude of the point to interpolate
        utm_x: longitude in UTM of the point to interpolate
        utm_y: latitude in UTM of the point to interpolate
        elevation: elevation of the point in metres, to bring each station's readings to
        zone: number and letter of the UTM zone `utm_x` and `utm_y` are in, which every station is
            placed in as well: each zone has a frame of its own, and a station a few kilometres
            across a zone boundary would otherwise land hundreds of kilometres from the point.
            Taken from `latitude` and `longitude` where not given
        df_all: the station list `request.all()` gave, which the ranking reads rather than building
            it again
        data_updated: where to put the date the source states for the data of each station that gave a value
        placements: where to put how far each station that gave a value is from the point, and its elevation against
            the point's
        coverage: where to put what the station list holds for each parameter that has a station in reach
        weights: where to put the weights of the walk

    Returns:
        the stations that gave a value, the parameter dict, how many listed stations each parameter lost for
        having no elevation of its own, and the parameters with too few stations in reach

    """
    # told before a station is ranked, so that a request the ranking then refuses has recorded why a parameter is
    # missing (the library keeps the warning; the error body of REST and MCP carries none)
    if not warn_parameters_not_estimated(request, kind="interpolation"):
        # nothing asked for is estimated: the answer is empty, and no station is ranked or read for it (GH-4808). A
        # network whose stations have no position is told so all the same, which needs no station list
        request._warn_no_positions()  # noqa: SLF001
        return {}, {}, {}, set()
    require_elevation_for_pressure((p.name for p in estimated_parameters(request, "interpolation")), elevation)
    if zone is None:
        zone = cast("tuple[int, str]", utm.from_latlon(latitude, longitude)[2:])
    options = cast("Options", request.options)
    max_interp_distance = widest_station_distance(request, request.interpolatable_parameters)
    stations_ranked = request._filter_by_distance(  # noqa: SLF001
        (latitude, longitude), max_interp_distance, df_all=df_all
    )
    stations_ranked = hold_stations_in_reach(request, stations_ranked, estimated_parameters(request, "interpolation"))
    df_stations_ranked = stations_ranked.df
    # a network that lists 0.0 for a station of which it knows no elevation has none for it here (GH-3708)
    zero_is_unknown = zero_elevation_is_unknown(request)
    # one row per station, the nearest, in the order of the ranking: a multi-dataset request has a row per station and
    # dataset, each with the coordinates and distance its own dataset's meta index reported
    stations_by_id = {
        station["station_id"]: station
        for station in one_row_per_station(df_stations_ranked, zero_is_unknown=zero_is_unknown).iter_rows(named=True)
    }
    # counted once, off the ranking, before a single value is downloaded: what each parameter has
    # in its own radius, and how much of that reports an elevation
    counts = count_stations_in_reach(
        df_stations_ranked,
        request.parameters,
        options,
        request.interpolatable_parameters,
        zero_is_unknown=zero_is_unknown,
    )
    warn_no_station_within_distance(request, stations_ranked, counts, (latitude, longitude))
    unanswerable = unanswerable_at_elevation(counts, elevation)
    too_few = too_few_for_an_interpolation(counts, STATIONS_NEEDED, options.estimate_nearby_radius)
    if unanswerable and unanswerable == set(counts):
        # every parameter asked for falls with height and not one station in reach reports one:
        # true of the request whatever the stations hold, so it is said without downloading them
        raise no_elevation_in_reach_error(unanswerable, elevation, too_few=unanswerable <= too_few)

    values = stations_ranked.values()
    # it applies no window rule of the walk to the stations it reads: they are ranked from a point and cut
    # to the window once, by `hold_stations_in_reach` above, on every surface (GH-4426, GH-4557)
    values._window_rule_allowed = False  # noqa: SLF001
    # what it hands out is an estimate, not the readings of the source: the markers of the stations it reads are not
    # the markers of its answer (GH-3554)
    values._count_missing_value_markers = False  # noqa: SLF001
    values._warn_without_rows = False  # noqa: SLF001
    # what its walk leaves out at the stations it reads is told once, as one warning, when the walk is over (GH-3848)
    left_out = EstimateLeftOut()
    values._left_out_of_estimate = left_out  # noqa: SLF001

    # where each station of the ranking is, in the frame of the point; UTM ends at 80 deg S and 84 deg N, so a station
    # beyond, in reach of a point inside, has no place in the frame and is left out. A longitude outside -180 to 180 is
    # bad metadata, not this, and still raises
    positions: dict[str, tuple[float, float, float]] = {}
    for station_id, station in stations_by_id.items():
        if not UTM_LATITUDE_MIN <= station["latitude"] <= UTM_LATITUDE_MAX:
            log.info(f"station {station_id} lies beyond the 80 deg S to 84 deg N UTM covers and is left out")
            continue
        utm_x_station, utm_y_station = utm.from_latlon(
            station["latitude"], station["longitude"], force_zone_number=zone[0], force_zone_letter=zone[1]
        )[:2]
        positions[station_id] = (utm_x_station, utm_y_station, station["distance"])
    weigh = Weights(positions, (utm_x, utm_y), options.estimate_nearby_radius)
    if weights is not None:
        weights.append(weigh)

    plans, param_dict, dropped_for_elevation = _plan_parameters(
        stations_ranked,
        stations_by_id,
        positions,
        elevation,
    )

    read: set[str] = set()
    # the readings of each station read, by parameter: nulled where the station is not listed
    readings: dict[tuple[str, str, str], dict[str, pl.Series]] = {plan.key: {} for plan in plans}
    updated: dict[str, dt.datetime] = {}
    tqdm_out = TqdmToLogger(log, level=logging.INFO)
    surrounds: dict[tuple[str, str, str], bool] = {}
    # the rounds are one walk to the provider: one run of a forecast, one count against a quota, one outage
    # one live bar over all rounds: how many stations they will read is not known beforehand
    bar = progress_bar(cast("Settings", request.settings), "interpolate", at_most=len(stations_by_id))
    with values._one_walk(), values._showing_progress(bar):  # noqa: SLF001
        while wanted := _stations_wanted(plans, readings, read, weigh, surrounds):
            # in the order of the ranking
            batch = [station_id for station_id in stations_by_id if station_id in wanted]
            values._sr = replace(stations_ranked, df=df_stations_ranked.filter(pl.col("station_id").is_in(batch)))  # noqa: SLF001
            for result in tqdm(
                values.query(),
                total=len(batch),
                desc="querying stations for interpolation",
                unit="station",
                file=tqdm_out,
            ):
                station_id = result.df.get_column("station_id")[0]
                # a value a soft check flags suspect is left out, whatever the mode of the request (GH-3676)
                result_df = leave_out_suspect(result.df)
                for plan in plans:
                    if (series := _station_series(plan, result_df, stations_by_id[station_id], elevation)) is None:
                        continue
                    readings[plan.key][station_id] = series
                    if data_updated is not None and result.data_updated_at is not None:
                        updated[station_id] = result.data_updated_at
            # a station that came back with no rows has none at any timestamp
            read |= wanted
    left_out.warn()

    stations_dict = {}
    for plan in plans:
        columns = [readings[plan.key][s] for s in plan.station_ids if s in readings[plan.key]]
        plan.data.values = plan.data.values.with_columns(columns)
        for series in columns:
            stations_dict[series.name] = positions[series.name]
        if coverage is not None:
            # the most listed at each timestamp, where each station read costs a request of a quota
            at_most = (
                plan.listed.sum_horizontal() == STATIONS_UNDER_A_QUOTA
                if request._station_read_costs_quota  # noqa: SLF001
                else pl.Series([False])
            )
            coverage[plan.key] = Coverage(
                listed=len(plan.station_ids),
                nearest=positions[plan.station_ids[0]][2],
                listed_surround=surrounds.get(plan.key, False),
                values_surround=(
                    weigh(tuple(series.name for series in columns)) is not None
                    if columns
                    else all(s in read for s in plan.station_ids if plan.listed.get_column(s).any())
                ),
                gave_values=bool(columns),
                capped=bool(at_most.any()) and len(plan.station_ids) > STATIONS_UNDER_A_QUOTA,
                full=bool(at_most.all()),
            )
    for station_id in stations_dict:
        if data_updated is not None and station_id in updated:
            data_updated[station_id] = updated[station_id]
        if placements is not None:
            placements[station_id] = place_station(stations_by_id[station_id], elevation)
    return stations_dict, param_dict, dropped_for_elevation, too_few


def _plan_parameters(
    stations_ranked: StationsResult,
    stations_by_id: dict[str, dict],
    positions: dict[str, tuple[float, float, float]],
    elevation: float | None,
) -> tuple[list[_Plan], dict, dict[tuple[str, str, str], DroppedForElevation]]:
    """Give the candidates of each parameter that has any, off the station list alone.

    A candidate holds the parameter's dataset, is within its radius, and can answer at the elevation. Where the list's
    dates bound the data, it is one at the timestamps from its listed start to its listed end, the end moved on by the
    lag the ranking allows it (`end_lag`): a forecast's list has no dates, and ECCC's bound no data.
    """
    request = stations_ranked.request
    options = stations_ranked.options
    dates = listed_dates(stations_ranked.df, options.station_end_tolerance_days)
    dated = request._station_list_bounds_hold and request.metadata.kind != "forecast"  # noqa: SLF001
    quota = STATIONS_UNDER_A_QUOTA if request._station_read_costs_quota else None  # noqa: SLF001
    unit_converter = stations_ranked.values()._unit_converter  # noqa: SLF001
    plans: list[_Plan] = []
    param_dict: dict = {}
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation] = {}
    for parameter in request.parameters:
        if not isinstance(parameter, ParameterModel):
            continue
        dataset = parameter.dataset
        if parameter.name not in request.interpolatable_parameters:
            log.info(f"parameter {parameter.name} can not be interpolated")
            continue
        # the radius follows the resolution for a parameter that decorrelates fast in space, so it
        # is asked for per parameter and resolution rather than read off a mapping
        station_distance = options.estimate_radius_for(parameter.name, dataset.resolution.name)
        param_key = (dataset.resolution.name, dataset.name, parameter.name)
        correction = height_correction_for(parameter, unit_converter, convert_units=options.convert_units)
        candidates = []
        for station_id, station in stations_by_id.items():
            # as the count asks it: nothing is beyond a radius that is NaN
            if (station_id, *param_key[:2]) not in dates or station["distance"] > station_distance:
                continue
            if station_id not in positions:
                continue
            if not can_answer_at_elevation(station.get("elevation"), correction, elevation):
                log.info(
                    f"station {station_id} has no usable elevation, so it says nothing about "
                    f"{parameter.name} at {elevation} m and is left out",
                )
                # noted, not only logged: where this empties a parameter the caller is owed the
                # reason, and a log line is the one place a caller cannot read it from
                lost = dropped_for_elevation.get(param_key)
                dropped_for_elevation[param_key] = DroppedForElevation(
                    count=lost.count + 1 if lost else 1,
                    nearest=min(lost.nearest, station["distance"]) if lost else station["distance"],
                )
                continue
            candidates.append(station_id)
        if not candidates:
            continue
        # cast, not parsed: the request declares its dates as `str | datetime | None` because
        # that is what a caller may hand it, and resolves them to datetimes in `__post_init__`
        param_data = open_parameter_data(
            param_dict,
            param_key,
            dataset.resolution.value,
            cast("dt.datetime | None", request.start),
            cast("dt.datetime | None", request.end),
            decimals=decimals_for(parameter, unit_converter, convert_units=options.convert_units),
        )
        if param_data is None:
            continue
        listed = _listed_at(
            param_data.values.get_column("timestamp"),
            {s: dates[(s, *param_key[:2])] if dated else (None, None) for s in candidates},
            quota,
        )
        plans.append(_Plan(param_key, parameter, correction, candidates, listed, param_data))
    return plans, param_dict, dropped_for_elevation


def _listed_at(
    timestamps: pl.Series,
    dates: dict[str, tuple[dt.datetime | None, dt.datetime | None]],
    quota: int | None,
) -> pl.DataFrame:
    """Give a column for each station, nearest first, true at the timestamps it is listed for.

    With a `quota`, only the first so many stations listed at a timestamp are true.
    """
    columns = []
    # how many stations before this one are listed, at each timestamp
    nearer = pl.zeros(timestamps.len(), dtype=pl.UInt32, eager=True)
    for station_id, (start, end) in dates.items():
        listed = pl.repeat(value=True, n=timestamps.len(), dtype=pl.Boolean, eager=True)
        if start is not None:
            listed &= timestamps >= start
        if end is not None:
            listed &= timestamps <= end
        if quota is not None:
            listed &= nearer < quota
            nearer += listed.cast(pl.UInt32)
        columns.append(listed.alias(station_id))
    return pl.DataFrame(columns)


def _stations_wanted(
    plans: Iterable[_Plan],
    readings: dict[tuple[str, str, str], dict[str, pl.Series]],
    read: set[str],
    weigh: Callable[[tuple[str, ...]], dict[str, float] | None],
    surrounds: dict[tuple[str, str, str], bool],
) -> set[str]:
    """Give the unread stations that have a weight at some timestamp, going by what is known.

    A station not read yet is taken to have a reading wherever it is listed. So the first call asks for the
    neighbours of the point among the listed stations, and each later one for what comes in where those read have no
    reading. Nothing is wanted where the stations left do not surround the point. `surrounds` is told, on the first
    call for a parameter, whether its listed stations give a value anywhere.
    """
    wanted: set[str] = set()
    for plan in plans:
        columns = []
        for station_id in plan.station_ids:
            listed = plan.listed.get_column(station_id)
            if station_id not in read:
                columns.append(listed)
            elif (series := readings[plan.key].get(station_id)) is not None:
                columns.append((listed & series.is_not_null()).alias(station_id))
        if not columns:
            continue
        for pattern in pl.DataFrame(columns).unique(maintain_order=True).iter_rows():
            available = tuple(column.name for column, present in zip(columns, pattern, strict=True) if present)
            weights = weigh(available)
            surrounds[plan.key] = surrounds.get(plan.key, False) or weights is not None
            if weights is not None:
                wanted.update(station_id for station_id in weights if station_id not in read)
    return wanted


def _station_series(
    plan: _Plan,
    result_df: pl.DataFrame,
    station: dict,
    elevation: float | None,
) -> pl.Series | None:
    """Give a station's readings of a parameter on the timestamps of the answer, at the elevation asked about.

    Null where the station is not listed. None where the station is no candidate or has no reading at all.
    """
    station_id = station["station_id"]
    if station_id not in plan.listed.columns:
        return None
    dataset = plan.parameter.dataset
    series = result_df.filter(
        pl.col("resolution").eq(dataset.resolution.name),
        pl.col("dataset").eq(dataset.name),
        pl.col("parameter").eq(plan.parameter.name),
    ).select("timestamp", pl.col("value").fill_nan(None))
    if series.drop_nulls("value").is_empty():
        return None
    values = plan.data.values.select("timestamp").join(series, on="timestamp", how="left", maintain_order="left")
    values = values.get_column("value")
    reduced = reduce_to_elevation(values, plan.correction, station.get("elevation"), elevation)
    if reduced is None:  # pragma: no cover - such a station is no candidate
        return None
    listed = plan.listed.get_column(station_id)
    reduced = pl.select(pl.when(listed).then(reduced)).to_series().rename(station_id)
    return None if reduced.null_count() == reduced.len() else reduced


def calculate_interpolation(
    utm_x: float,
    utm_y: float,
    stations_dict: dict,
    param_dict: dict,
    estimate_nearby_radius: float | None,
    *,
    weights: Weights | None = None,
) -> pl.DataFrame:
    """Calculate the interpolation for the given data.

    Args:
        utm_x: longitude in UTM
        utm_y: latitude in UTM
        stations_dict: dict containing the station data including the location
        param_dict: dict containing the parameter data, the columns of each nearest first
        estimate_nearby_radius: distance in km to use nearby stations for interpolation
        weights: the weights of the walk, so that none is computed twice

    Returns:
        DataFrame containing the interpolated data

    """
    if weights is None:
        weights = Weights(stations_dict, (utm_x, utm_y), estimate_nearby_radius)
    data = [
        pl.DataFrame(
            schema=select_schema(
                INTERPOLATED_SCHEMA,
                ("timestamp", "resolution", "dataset", "parameter", "value", "distance_mean", "taken_station_ids"),
            ),
        ),
    ]
    for (resolution, dataset, parameter), param_data in param_dict.items():
        readings = param_data.values.drop("timestamp")
        if readings.width:
            results = apply_interpolation(
                readings, stations_dict, weights, parameter=parameter, resolution=Resolution(resolution)
            )
        else:
            results = _no_values(param_data.values.height)
        results = results.select(
            pl.lit(resolution, dtype=pl.String).alias("resolution"),
            pl.lit(dataset, dtype=pl.String).alias("dataset"),
            pl.lit(parameter, dtype=pl.String).alias("parameter"),
            without_negative_zero(pl.col("value").round(param_data.decimals)).alias("value"),
            "distance_mean",
            "taken_station_ids",
        )
        data.append(pl.concat([param_data.values.select("timestamp"), results], how="horizontal_extend"))
    df = pl.concat(data)
    # the value is rounded per parameter above, see `decimals_for`; the distance is kilometres
    df = df.with_columns(pl.col("distance_mean").round(2))
    return df.sort(
        by=[
            "resolution",
            "dataset",
            "parameter",
            "timestamp",
        ],
    )


def _no_values(height: int) -> pl.DataFrame:
    """Give the rows of a parameter for which no station was read or gave a value."""
    schema = select_schema(INTERPOLATED_SCHEMA, ("value", "distance_mean", "taken_station_ids"))
    return pl.select(
        pl.repeat(None, height, dtype=schema["value"]).alias("value"),
        pl.repeat(None, height, dtype=schema["distance_mean"]).alias("distance_mean"),
        pl.repeat([], height, dtype=schema["taken_station_ids"]).alias("taken_station_ids"),
    )


def apply_interpolation(
    values: pl.DataFrame,
    stations_dict: dict,
    weights: Weights,
    *,
    parameter: str,
    resolution: Resolution,
) -> pl.DataFrame:
    """Interpolate the readings of one parameter, one row per timestamp.

    Which stations a value is made of, and with what weights, depends only on which stations have a reading at the
    timestamp. So the weights are computed once for each such set and joined to its rows: a series of thousands of
    rows mostly has a few hundred sets at most.

    Args:
        values: the readings, one column per station, nearest first
        stations_dict: dict containing the station data including the location
        weights: the weights of a set of stations
        parameter: parameter name
        resolution: resolution of the dataset, which with the name sets `occurrence_share`

    Returns:
        DataFrame with the columns `value`, `distance_mean` and `taken_station_ids`, a row for each row of `values`

    """
    schema = select_schema(INTERPOLATED_SCHEMA, ("value", "distance_mean", "taken_station_ids"))
    station_ids = values.columns
    # a column per station of whether it has a reading, under a name no station id can be
    has = [f"has:{station_id}" for station_id in station_ids]
    values = values.with_columns(
        pl.col(station_id).is_not_null().alias(name) for station_id, name in zip(station_ids, has, strict=True)
    )
    patterns = values.select(has).unique(maintain_order=True)
    of_pattern = [
        weights(tuple(station_id for station_id, present in zip(station_ids, pattern, strict=True) if present)) or {}
        for pattern in patterns.iter_rows()
    ]
    weight = [f"weight:{station_id}" for station_id in station_ids]
    patterns = patterns.with_columns(
        *(
            pl.Series(name, [of.get(station_id, 0.0) for of in of_pattern], dtype=pl.Float64)
            for station_id, name in zip(station_ids, weight, strict=True)
        ),
        pl.Series("taken_station_ids", [list(of) for of in of_pattern], dtype=schema["taken_station_ids"]),
        pl.Series(
            "distance_mean",
            [sum(stations_dict[s][2] for s in of) / len(of) if of else None for of in of_pattern],
            dtype=schema["distance_mean"],
        ),
    )
    blend = pl.sum_horizontal(
        pl.when(pl.col(name) > 0).then(pl.col(station_id) * pl.col(name)).otherwise(0.0)
        for station_id, name in zip(station_ids, weight, strict=True)
    )
    if PARAMETERS[parameter].zero_inflated:
        # the share of the weight that lies with stations where it occurred
        occurrence = pl.sum_horizontal(
            pl.when(pl.col(station_id) > 0).then(pl.col(name)).otherwise(0.0)
            for station_id, name in zip(station_ids, weight, strict=True)
        )
        # the share itself counts, short of it by no more than the rounding of the weights
        enough = occurrence >= occurrence_share(resolution, parameter) - 1e-9
        # a station that answers alone is taken as it is
        blend = pl.when((pl.col("taken_station_ids").list.len() == 1) | enough).then(blend).otherwise(0.0)
    return values.join(patterns, on=has, how="left", maintain_order="left").select(
        pl.when(pl.col("taken_station_ids").list.len() > 0).then(blend).alias("value"),
        "distance_mean",
        "taken_station_ids",
    )
