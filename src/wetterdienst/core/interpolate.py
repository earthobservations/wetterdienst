# Copyright (c) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Interpolation for weather data."""

from __future__ import annotations

import logging
import math
from functools import partial
from itertools import combinations
from queue import Queue
from typing import TYPE_CHECKING, cast

import polars as pl
import utm
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay, QhullError
from shapely.geometry import MultiPoint, Point
from tqdm import tqdm
from utm.error import OutOfRangeError

from wetterdienst.core.reach_warnings import (
    SurroundedParameter,
    estimated_parameters,
    warn_no_station_within_distance,
    warn_parameters_not_estimated,
    warn_point_not_surrounded,
)
from wetterdienst.core.util import (
    DroppedForElevation,
    can_answer_at_elevation,
    collection_is_done,
    count_stations_in_reach,
    decimals_for,
    extract_station_values,
    height_correction_for,
    hold_stations_in_reach,
    no_elevation_in_reach_error,
    one_row_per_station,
    open_parameter_data,
    parameters_awaiting_a_station,
    parameters_out_of_range,
    place_station,
    reduce_to_elevation,
    report_elevation_exclusions,
    require_elevation_for_pressure,
    too_few_for_an_interpolation,
    unanswerable_at_elevation,
    walk_was_done_at,
    widest_station_distance,
    zero_elevation_is_unknown,
)
from wetterdienst.exceptions import LocationOutOfRangeError
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.model.parameter_rows import EstimateLeftOut
from wetterdienst.model.plausibility import leave_out_suspect
from wetterdienst.model.schema import INTERPOLATED_SCHEMA, select_schema
from wetterdienst.util.cancellation import check as check_cancelled
from wetterdienst.util.logging import TqdmToLogger
from wetterdienst.util.polars_util import without_negative_zero

if TYPE_CHECKING:
    import datetime as dt

    import numpy as np
    from shapely.geometry.base import BaseGeometry

    from wetterdienst.core.util import StationPlacement
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.options import Options

log = logging.getLogger(__name__)

# what `apply_interpolation` wants before it can answer: four stations that surround the point
STATIONS_NEEDED = 4
#: the most groups of four stations the search for ones that surround the point looks at. N stations make C(N,4)
#: groups, which grows with the fourth power of N: 27,405 for 30 stations. Where the stations
#: taken make more, the search is held to the nearest ones whose groups fit, which are 30
MAX_STATION_GROUPS = 30_000
# the latitudes UTM covers, as `utm.from_latlon` checks them
UTM_LATITUDE_MIN = -80
UTM_LATITUDE_MAX = 84

# Occurrence thresholding is applied to the quantities the canonical parameter table marks
# `zero_inflated`: linear interpolation between a station that recorded rain and one that recorded
# none produces a spurious small positive, a drizzle that fell nowhere. We suppress those by also
# interpolating a binary occurrence field and zeroing out the result when fewer than half of the
# surrounding stations recorded a positive value. Which quantities those are is a property of the
# quantity, so it is declared once in `metadata.parameter_table` rather than listed here.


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
    )
    df = calculate_interpolation(utm_x, utm_y, stations_dict, param_dict, options.geo_use_nearby_station_distance)
    warn_unsurrounded(df, param_dict, stations_dict, dropped_for_elevation, utm_x=utm_x, utm_y=utm_y, options=options)
    # after the frame is built, not before: a parameter the exclusions left with three stations
    # holds columns and still interpolates to nothing, and only the frame knows that
    report_elevation_exclusions(
        df,
        param_dict,
        dropped_for_elevation,
        elevation,
        stations_needed=STATIONS_NEEDED,
        nearby_station_distance=options.geo_use_nearby_station_distance,
        too_few=too_few,
    )
    return df


def warn_unsurrounded(
    df: pl.DataFrame,
    param_dict: dict,
    stations_dict: dict,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    *,
    utm_x: float,
    utm_y: float,
    options: Options,
) -> None:
    """Tell (`point-not-surrounded`) of each parameter that took stations and came back null at every timestamp.

    Read off the finished frame, as `report_elevation_exclusions` reads it: a parameter some row answered has a value
    and nothing to tell. One whose stations were left out for their elevation and that has fewer than four left is
    that function's to tell; with four or more left it is told here, as any other (GH-5170). One the walk finished is
    not told: it stops taking stations only once four of its own surround the point (GH-4556), so the nulls it has are
    timestamps at which one of them has no reading. Where four of the stations it took do surround the point, the
    nulls are such gaps, and this says nothing: the whole hull of the stations decides it, as
    `has_valid_station_group` does, which a group search that stopped at its cap cannot contradict.
    """
    answered = set(df.drop_nulls("value").select("resolution", "dataset", "parameter").unique().iter_rows())
    nearby = options.geo_use_nearby_station_distance
    unanswered = []
    for param_key, param_data in param_dict.items():
        if param_key in answered or param_data.finished:
            continue
        if param_data.values.width < 2:
            continue
        station_ids = [column for column in param_data.values.columns if column in stations_dict]
        # `report_elevation_exclusions` tells of these: too few left, or a station lost that would have answered alone
        if (dropped := dropped_for_elevation.get(param_key)) is not None and (
            len(station_ids) < STATIONS_NEEDED or (nearby is not None and dropped.nearest < nearby)
        ):
            continue
        unanswered.append(
            SurroundedParameter(
                *param_key,
                station_ids=station_ids,
                distances=[stations_dict[station_id][2] for station_id in station_ids],
            )
        )
    warn_point_not_surrounded(
        options,
        [parameter for parameter in unanswered if parameter.station_ids],
        lambda station_ids: has_valid_station_group({s: stations_dict[s] for s in station_ids}, utm_x, utm_y),
    )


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

    Returns:
        the stations dict, the parameter dict, how many stations each parameter lost for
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
    param_dict = {}
    stations_dict = {}
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation] = {}
    if zone is None:
        zone = cast("tuple[int, str]", utm.from_latlon(latitude, longitude)[2:])
    options = cast("Options", request.options)
    max_interp_distance = widest_station_distance(request, request.interpolatable_parameters)
    stations_ranked = request._filter_by_distance(  # noqa: SLF001
        (latitude, longitude), max_interp_distance, df_all=df_all
    )
    stations_ranked = hold_stations_in_reach(request, stations_ranked, estimated_parameters(request, "interpolation"))
    df_stations_ranked = stations_ranked.df
    # looked up by station id rather than zipped against the ranked frame positionally: `query()`
    # yields only the stations that returned data inside the requested window, so any station it
    # passes over shifts a positional pairing by one and every station after it is then read with
    # the coordinates and distance of its neighbour
    # one row per station, the nearest: the ranked frame carries a row per station *and* dataset,
    # so a multi-dataset request has several rows for one station, each with the coordinates and
    # distance its own dataset's meta index reported. `query()` yields one result per station, and
    # the row that answers for it is the closest one rather than whichever happened to sort last,
    # with an elevation from whichever of its rows has one
    # a network that lists 0.0 for a station of which it knows no elevation has none for it here (GH-3708)
    zero_is_unknown = zero_elevation_is_unknown(request)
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
    warn_no_station_within_distance(request, stations_ranked, counts, (latitude, longitude), kind="interpolation")
    unanswerable = unanswerable_at_elevation(counts, elevation)
    too_few = too_few_for_an_interpolation(counts, STATIONS_NEEDED, options.geo_use_nearby_station_distance)
    if unanswerable and unanswerable == set(counts):
        # every parameter asked for falls with height and not one station in reach reports one:
        # true of the request whatever the stations hold, so it is said without downloading them
        raise no_elevation_in_reach_error(unanswerable, elevation, too_few=unanswerable <= too_few)
    tqdm_out = TqdmToLogger(log, level=logging.INFO)
    values = stations_ranked.values()
    # no files are fetched ahead of this walk: it stops where the stations found are enough, which only the data says,
    # so what was fetched ahead of that point would be downloaded and never read (GH-3454)
    values._fetch_ahead_allowed = False  # noqa: SLF001
    # nor does it apply the window rule of the walk to the stations it reads: they are ranked from a point and cut
    # to the window once, by `hold_stations_in_reach` above, on every surface (GH-4426, GH-4557)
    values._window_rule_allowed = False  # noqa: SLF001
    # what it hands out is an estimate, not the readings of the source: the markers of the stations it reads are not
    # the markers of its answer (GH-3554)
    values._count_missing_value_markers = False  # noqa: SLF001
    values._warn_without_rows = False  # noqa: SLF001
    # what its walk leaves out at the stations it reads is told once, as one warning, when the walk is over (GH-3848)
    left_out = EstimateLeftOut()
    values._left_out_of_estimate = left_out  # noqa: SLF001

    # the stations read up to the last one the walk used (`EstimateLeftOut.forget_since`)
    used = 0
    for result in tqdm(
        values.query(),
        total=len(stations_by_id),
        desc="querying stations for interpolation",
        unit="station",
        file=tqdm_out,
    ):
        station = stations_by_id[result.df.get_column("station_id")[0]]
        # a value a soft check flags suspect is left out, whatever the mode of the request (GH-3676)
        result_df = leave_out_suspect(result.df)
        # check if every parameter is finished, which it is only once four of its own stations surround the point, or
        # has none left to take at this distance (GH-4556)
        if collection_is_done(
            param_dict,
            parameters_awaiting_a_station(counts, param_dict, options, elevation, station["distance"]),
            parameters_out_of_range(param_dict, options, station["distance"]),
        ):
            break
        used = left_out.mark()
        if result_df.drop_nulls("value").is_empty():
            continue
        if not UTM_LATITUDE_MIN <= station["latitude"] <= UTM_LATITUDE_MAX:
            # UTM ends at 80 deg S and 84 deg N, so a station beyond, in reach of a point inside, has
            # no place in the frame; left out before its readings are applied, as it cannot be in a
            # hull. A longitude outside -180 to 180 is bad metadata, not this, and still raises
            log.info(f"station {station['station_id']} lies beyond the 80 deg S to 84 deg N UTM covers and is left out")
            continue
        contributed = apply_station_values_per_parameter(
            result_df,
            stations_ranked,
            param_dict,
            station,
            elevation,
            dropped_for_elevation=dropped_for_elevation,
            stations_dict=stations_dict,
            point=(utm_x, utm_y),
        )
        # only a station that gave something is one of the stations the interpolation has: the hull
        # that says whether four of them surround the point is built from this, and a station
        # counted here without a column of its own would let the search stop on a group that cannot
        # be interpolated from -- which is what a station with no elevation is, once an elevation is
        # asked for
        if contributed:
            if data_updated is not None and result.data_updated_at is not None:
                data_updated[station["station_id"]] = result.data_updated_at
            utm_x_station, utm_y_station = utm.from_latlon(
                station["latitude"],
                station["longitude"],
                force_zone_number=zone[0],
                force_zone_letter=zone[1],
            )[:2]
            stations_dict[station["station_id"]] = (utm_x_station, utm_y_station, station["distance"])
            if placements is not None:
                placements[station["station_id"]] = place_station(station, elevation)
    # the station the walk stopped at, and those it passed over for want of rows once it was done, lost nothing
    left_out.forget_since(
        used,
        partial(
            walk_was_done_at,
            stations_by_id=stations_by_id,
            counts=counts,
            param_dict=param_dict,
            options=options,
            elevation=elevation,
        ),
    )
    left_out.warn()
    return stations_dict, param_dict, dropped_for_elevation, too_few


def own_stations_surround_point(
    columns: list[str],
    stations_dict: dict,
    point: tuple[float, float],
    asked: dict[tuple[str, ...], bool],
) -> bool:
    """Say whether four of the stations a parameter holds (its columns) surround the point.

    The stations of its own, not those other parameters took (GH-4556). With fewer than four no group is asked about,
    as a station is taken whatever the group. `asked` holds the answers for the sets met at this station, since
    parameters of one dataset often hold the same.
    """
    own = tuple(column for column in columns if column in stations_dict)
    if own not in asked:
        asked[own] = len(own) >= STATIONS_NEEDED and has_valid_station_group({s: stations_dict[s] for s in own}, *point)
    return asked[own]


def apply_station_values_per_parameter(
    result_df: pl.DataFrame,
    stations_ranked: StationsResult,
    param_dict: dict,
    station: dict,
    elevation: float | None = None,
    *,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    stations_dict: dict,
    point: tuple[float, float],
) -> bool:
    """Apply the station values to the parameter data.

    A parameter is finished (takes no more stations) only once four stations of its own surround the point, as it
    would be asked for on its own (GH-4556): the stations other parameters took do not count, since they are no
    stations of its. A parameter whose stations lie on one side of the point therefore keeps taking stations, though
    the stations of the others surround the point already.

    Args:
        result_df: DataFrame containing the station values
        stations_ranked: stations_result with stations ranked by distance
        param_dict: dict containing the parameter data
        station: dict containing the station data
        elevation: elevation of the point in metres, to bring each station's readings to
        dropped_for_elevation: how many stations each parameter lost for having no elevation
        min_gain_of_value_pairs: minimum gain of value pairs to add a station
        num_additional_stations: number of additional stations to add if the gain is not reached
        stations_dict: the stations taken so far, by id, with their place in the frame of the point and their distance
        point: the point in that frame

    Returns:
        Whether the station gave a value to any parameter; the parameter data is updated in place

    """
    contributed = False
    # whether four of a set of stations surround the point, for the sets met at this station: parameters of one
    # dataset often hold the same
    own_group: dict[tuple[str, ...], bool] = {}
    options = stations_ranked.options
    # once, not once per parameter per station: `values()` builds a `TimeseriesValues` and with it a
    # `UnitConverter`, whose tables run to a couple of hundred entries
    unit_converter = stations_ranked.values()._unit_converter  # noqa: SLF001
    for parameter in stations_ranked.request.parameters:
        if not isinstance(parameter, ParameterModel):
            continue
        dataset = parameter.dataset
        if parameter.name not in stations_ranked.request.interpolatable_parameters:
            log.info(f"parameter {parameter.name} can not be interpolated")
            continue
        # the radius follows the resolution for a parameter that decorrelates fast in space, so it
        # is asked for per parameter and resolution rather than read off a mapping
        station_distance = options.geo_station_distance_for(parameter.name, dataset.resolution.name)
        if station["distance"] > station_distance:
            log.info(f"Station for parameter {parameter.name} is too far away")
            continue
        param_key = (dataset.resolution.name, dataset.name, parameter.name)
        if param_key in param_dict and param_dict[param_key].finished:
            continue
        # Filter only for exact parameter
        result_series_param = result_df.filter(
            pl.col("resolution").eq(dataset.resolution.name),
            pl.col("dataset").eq(dataset.name),
            pl.col("parameter").eq(parameter.name),
        )
        if result_series_param.drop_nulls("value").is_empty():
            continue
        correction = height_correction_for(parameter, unit_converter, convert_units=options.convert_units)
        if not can_answer_at_elevation(station.get("elevation"), correction, elevation):
            # asked before the parameter gets an entry of its own: an entry with no station column
            # in it comes back as rows with no resolution, dataset or parameter either, the date
            # grid padded out with nulls where the values would have been
            log.info(
                f"station {station['station_id']} has no usable elevation, so it says nothing about "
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
        # cast, not parsed: the request declares its dates as `str | datetime | None` because
        # that is what a caller may hand it, and resolves them to datetimes in `__post_init__`
        param_data = open_parameter_data(
            param_dict,
            param_key,
            dataset.resolution.value,
            cast("dt.datetime | None", stations_ranked.request.start),
            cast("dt.datetime | None", stations_ranked.request.end),
            decimals=decimals_for(parameter, unit_converter, convert_units=options.convert_units),
        )
        if param_data is None:
            continue
        result_series_param = param_data.values.select("timestamp").join(
            result_series_param, on="timestamp", how="left"
        )
        result_series_param = result_series_param.get_column("value")
        reduced = reduce_to_elevation(result_series_param, correction, station.get("elevation"), elevation)
        if reduced is None:  # pragma: no cover - the check above turns such a station away already
            continue
        result_series_param = reduced.rename(station["station_id"])
        own = own_stations_surround_point(param_data.values.columns, stations_dict, point, own_group)
        # only a column actually taken makes this a station the answer draws on: `finished` turns
        # one away, and counting it would put a station with no column of its own into the hull
        contributed |= extract_station_values(
            param_data,
            result_series_param,
            min_gain_of_value_pairs=stations_ranked.options.geo_min_gain_of_value_pairs,
            num_additional_stations=stations_ranked.options.geo_num_additional_stations,
            valid_station_groups_exists=own,
        )
    return contributed


def calculate_interpolation(
    utm_x: float,
    utm_y: float,
    stations_dict: dict,
    param_dict: dict,
    use_nearby_station_distance: float | None,
) -> pl.DataFrame:
    """Calculate the interpolation for the given data.

    Args:
        utm_x: longitude in UTM
        utm_y: latitude in UTM
        stations_dict: dict containing the station data including the location
        param_dict: dict containing the parameter data
        use_nearby_station_distance: distance in km to use nearby stations for interpolation

    Returns:
        DataFrame containing the interpolated data

    """
    data = [
        pl.DataFrame(
            schema=select_schema(
                INTERPOLATED_SCHEMA,
                ("timestamp", "resolution", "dataset", "parameter", "value", "distance_mean", "taken_station_ids"),
            ),
        ),
    ]
    # the groups by the stations they are searched among: parameters of one dataset often have the same
    groups_of: dict[tuple[str, ...], Queue] = {}
    nearby_stations = [
        station_id
        for station_id, (_, _, distance) in stations_dict.items()
        if use_nearby_station_distance is not None and distance < use_nearby_station_distance
    ]
    for (resolution, dataset, parameter), param_data in param_dict.items():
        if param_data.values.width < 2:
            # a date grid and no station to answer against it. Concatenating that horizontally
            # pads the grid with nulls, and the rows come back with no resolution, dataset or
            # parameter either -- which is not a result for the parameter, it is noise
            continue
        param_df = pl.DataFrame({"timestamp": param_data.values.get_column("timestamp")})
        # the groups of the stations that have a column for this parameter: the others are never in a group a row
        # can use, and a search over all of them would leave a parameter with few stations without a group
        # where those of another fill the cap
        param_stations = tuple(s for s in param_data.values.columns if s in stations_dict)
        if param_stations not in groups_of:
            groups_of[param_stations] = get_valid_station_groups(
                {s: stations_dict[s] for s in param_stations}, utm_x, utm_y
            )
        valid_station_groups = groups_of[param_stations]
        results = apply_interpolation(
            param_data.values.drop("timestamp"),
            stations_dict,
            valid_station_groups,
            parameter=parameter,
            utm_x=utm_x,
            utm_y=utm_y,
            nearby_stations=nearby_stations,
        ).select(
            pl.lit(resolution, dtype=pl.String).alias("resolution"),
            pl.lit(dataset, dtype=pl.String).alias("dataset"),
            pl.lit(parameter, dtype=pl.String).alias("parameter"),
            without_negative_zero(pl.col("value").round(param_data.decimals)).alias("value"),
            "distance_mean",
            "taken_station_ids",
        )
        param_df = pl.concat([param_df, results], how="horizontal_extend")
        data.append(param_df)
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


def _covers(hull: BaseGeometry, point: Point) -> bool:
    """Say whether the hull surrounds the point with room to interpolate in.

    Shapely below 2.0.6 raises out of `create_collection` when a geometry is built from
    coordinates under numpy 2, which is what the dependency floor rules out.

    Stations on a line, or all in one place, have a hull with no width. It still covers a point
    lying on it, and answering yes there would call such a group valid -- one that stops the
    collection of further stations while being no region to interpolate over, since
    `LinearNDInterpolator` has no triangle to work with. Duplicate coordinates still give a
    polygon, so the interpolator is guarded where it is called as well.
    """
    return hull.geom_type == "Polygon" and hull.covers(point)


def has_valid_station_group(stations_dict: dict, utm_x: float, utm_y: float) -> bool:
    """Say whether any four of the stations surround the given point.

    Asked once per station collected, where the groups themselves are not wanted -- only whether
    one exists. Enumerating them to find out costs C(N,4) hulls, which is 91390 of them for the 40
    stations a wide radius can reach, and seconds per station.

    The hull of all the stations answers it outright: if the point lies inside it, some three of
    them contain the point (Carathéodory in the plane) and any fourth station only widens the hull
    of those three, so a covering group exists. If it lies outside, no subset can cover it, every
    subset's hull being contained in the whole's.
    """
    if len(stations_dict) < 4:
        return False
    coords = [(x, y) for x, y, _ in stations_dict.values()]
    return _covers(MultiPoint(coords).convex_hull, Point(utm_x, utm_y))


def get_valid_station_groups(
    stations_dict: dict, utm_x: float, utm_y: float, max_groups: int = MAX_STATION_GROUPS
) -> Queue:
    """Get all valid station groups that cover the given point.

    The groups are the combinations of four of the stations, and there are C(N,4) of them. Where that is more
    than `max_groups`, only the nearest stations (the smallest distance a station is held with) are grouped,
    the most whose combinations fit. Where none of their groups surrounds the point but all the stations do,
    the group of the triangle the point lies in, and the nearest other station, is the only one.

    Args:
        stations_dict: dict containing the station data including the location
        utm_x: longitude in UTM
        utm_y: latitude in UTM
        max_groups: the most combinations of four stations to look at

    Returns:
        Queue containing the valid station groups

    """
    point = Point(utm_x, utm_y)
    valid_groups = Queue()
    station_ids = list(stations_dict)
    truncated = math.comb(len(station_ids), STATIONS_NEEDED) > max_groups
    if truncated:
        grouped = len(station_ids)
        while math.comb(grouped, STATIONS_NEEDED) > max_groups and grouped > STATIONS_NEEDED:
            grouped -= 1
        # a stable sort: stations of one distance keep the order they were taken in
        station_ids = sorted(station_ids, key=lambda station_id: stations_dict[station_id][2])[:grouped]
        log.info(f"{len(stations_dict)} stations were taken, so only the nearest {grouped} are grouped")
    # get all combinations of 4 stations
    for station_group in combinations(station_ids, STATIONS_NEEDED):
        coords = [(stations_dict[s][0], stations_dict[s][1]) for s in station_group]
        # the convex hull of the four, not a polygon through them in the order they are held. That
        # order is by distance from the point, which says nothing about the order around it, so
        # roughly half of all groups describe a self-intersecting polygon -- and `covers` on an
        # invalid polygon is undefined. Measured over random groups ordered as these are, one in
        # six disagreed with its own hull, every time by rejecting a group that does surround the
        # point. The hull is the region `LinearNDInterpolator` interpolates over, up to the
        # degenerate cases at its edge -- four stations on a line have a hull with no width, which
        # the interpolator cannot triangulate at all
        if _covers(MultiPoint(coords).convex_hull, point):
            valid_groups.put(station_group)
    if truncated and valid_groups.empty() and (group := _group_around(stations_dict, point)) is not None:
        # the nearest stations do not surround the point, the stations taken do (that is what ended the
        # collection): the one group of them that does
        valid_groups.put(group)
    return valid_groups


def _group_around(stations_dict: dict, point: Point) -> tuple[str, ...] | None:
    """Give four of the stations that surround the point, from the triangle of their triangulation it lies in.

    The triangle is three stations, and a fourth keeps the hull around the point. None where no triangle holds
    it, or the stations are on a line.
    """
    station_ids = list(stations_dict)
    try:
        triangulation = Delaunay([(stations_dict[s][0], stations_dict[s][1]) for s in station_ids])
    except QhullError:
        return None
    simplex = int(triangulation.find_simplex((point.x, point.y)))
    if simplex < 0:
        return None
    corners = [station_ids[i] for i in triangulation.simplices[simplex]]
    fourth = min((s for s in station_ids if s not in corners), key=lambda s: stations_dict[s][2], default=None)
    if fourth is None:
        return None
    group = (*corners, fourth)
    coords = [(stations_dict[s][0], stations_dict[s][1]) for s in group]
    if not _covers(MultiPoint(coords).convex_hull, point):
        return None
    # in the order the stations are held, as every other group is
    return tuple(s for s in station_ids if s in group)


def get_station_group_ids(valid_station_groups: Queue, station_ids: set[str]) -> list[str]:
    """Get the first of the station groups whose stations are all among `station_ids`, or an empty list."""
    for group in valid_station_groups.queue:
        if station_ids.issuperset(group):
            return list(group)
    return []


def apply_interpolation(
    values: pl.DataFrame,
    stations_dict: dict,
    valid_station_groups: Queue,
    *,
    parameter: str,
    utm_x: float,
    utm_y: float,
    nearby_stations: list[str],
) -> pl.DataFrame:
    """Interpolate the readings of one parameter, one row per timestamp.

    Which stations a value is made of, and with what weights, depends only on which stations have a reading at the
    timestamp. So the rows are grouped by that, and the stations are chosen and triangulated once per group rather
    than once per timestamp: a series of thousands of rows mostly has a handful of such groups.

    Where a station nearer than `nearby_stations` allows has a reading, it is taken as it is. Otherwise the first
    valid group whose four stations all have one is interpolated, and a row with no such group has no value.

    Args:
        values: the readings, one column per station, in the order the stations were collected
        stations_dict: dict containing the station data including the location
        valid_station_groups: Queue containing the valid station groups to use for interpolation
        parameter: parameter name
        utm_x: longitude in UTM
        utm_y: latitude in UTM
        nearby_stations: list of nearby stations

    Returns:
        DataFrame with the columns `value`, `distance_mean` and `taken_station_ids`, a row for each row of `values`

    """
    # here and not at the top: numpy comes with scipy and no extra lists it, so importing it first would leave a base
    # install without the name of the extra to install
    import numpy as np  # noqa: PLC0415  # deptry: ignore[DEP003]

    column_of = {station_id: column for column, station_id in enumerate(values.columns)}
    # nulls arrive as NaN here, which is why which stations have a reading is asked of the frame below: a reading
    # that is NaN is one all the same
    readings = values.cast(pl.Float64).to_numpy()
    rows_by_availability = (
        values.select(pl.all().is_not_null())
        .with_row_index("row_number")
        .group_by(values.columns, maintain_order=True)
        .agg("row_number")
    )
    result = np.full(values.height, np.nan)
    # what a value was made of, as (distance_mean, taken_station_ids), the first being for no value; each row
    # points at one of them
    sources: list[tuple[float | None, list[str]]] = [(None, [])]
    source_of_row = np.zeros(values.height, dtype=np.int64)
    for *has_reading, row_numbers in rows_by_availability.iter_rows():
        # the work ends between two groups when the request's answer is gone
        check_cancelled()
        available = [station_id for station_id, has in zip(values.columns, has_reading, strict=True) if has]
        rows = np.array(row_numbers)
        # the first is the nearest: the columns are in the order the stations were collected, which is the order
        # `filter_by_distance` ranked them in
        nearby = next((station_id for station_id in available if station_id in nearby_stations), None)
        if nearby is not None:
            result[rows] = readings[rows, column_of[nearby]]
            source_of_row[rows] = len(sources)
            sources.append((stations_dict[nearby][2], [nearby]))
            continue
        group = get_station_group_ids(valid_station_groups, set(available))
        if not group:
            continue
        xs, ys, distances = zip(*[stations_dict[station_id] for station_id in group], strict=True)
        result[rows] = _interpolate_group(
            readings[np.ix_(rows, [column_of[station_id] for station_id in group])],
            points=np.column_stack((xs, ys)),
            station_ids=group,
            point=(utm_x, utm_y),
            zero_inflated=PARAMETERS[parameter].zero_inflated,
        )
        # a row the interpolation had no answer for names no stations
        source_of_row[rows[~np.isnan(result[rows])]] = len(sources)
        sources.append((sum(distances) / len(distances), group))
    df_sources = pl.DataFrame(
        sources,
        schema=select_schema(INTERPOLATED_SCHEMA, ("distance_mean", "taken_station_ids")),
        orient="row",
    )
    # a nearby station's reading is kept even where it is NaN, so no value is told by the source, not by the number
    return df_sources[source_of_row].select(
        pl.when(pl.Series(source_of_row != 0)).then(pl.Series(result)).alias("value"),
        "distance_mean",
        "taken_station_ids",
    )


def _interpolate_group(
    readings: np.ndarray,
    *,
    points: np.ndarray,
    station_ids: list[str],
    point: tuple[float, float],
    zero_inflated: bool,
) -> np.ndarray:
    """Interpolate linearly to `point` the readings of one group of stations, at many timestamps at once.

    scipy weighs the three corners of the triangle the point lies in, and with one column of values per timestamp
    finds that triangle and its weights once for all of them.

    Args:
        readings: one row per timestamp and one column per station of the group
        points: the place of each of those stations, in the order of the columns
        station_ids: the ids of those stations, for the log
        point: the point to interpolate to
        zero_inflated: whether the parameter is zero where it did not occur, as precipitation is

    Returns:
        A value for each row, NaN where there is none

    """
    import numpy as np  # noqa: PLC0415  # deptry: ignore[DEP003] -- as in `apply_interpolation`

    try:
        triangulation = Delaunay(points)
    except QhullError:
        # a group with no triangle to interpolate over. `_covers` turns away the collinear ones
        # before they are queued, so nothing production builds should arrive here; what remains is
        # whatever else Qhull declines to triangulate -- duplicate coordinates give a polygon and
        # so pass that check -- and scipy says so by raising rather than by answering NaN
        log.debug(f"stations {station_ids} do not span a triangle, so they interpolate nothing")
        return np.full(len(readings), np.nan)
    # scipy wants a row per station
    values = LinearNDInterpolator(triangulation, readings.T)(*point)
    if zero_inflated:
        # the share of the weight that lies with stations where it occurred
        occurrence = LinearNDInterpolator(triangulation, (readings.T > 0).astype(float))(*point)
        # where there is no value it stays none: read through the occurrence test, a NaN would come out as a
        # confident zero
        values = np.where((occurrence >= 0.5) | np.isnan(values), values, 0.0)
    return values
