# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Summarize timeseries data."""

from __future__ import annotations

import logging
from functools import cache
from typing import TYPE_CHECKING, cast

import polars as pl
from tqdm import tqdm

from wetterdienst.core.reach_warnings import (
    estimated_parameters,
    warn_no_station_within_distance,
    warn_parameters_not_estimated,
)
from wetterdienst.core.summary_walk import SummaryWalk
from wetterdienst.core.util import (
    DroppedForElevation,
    build_date_grid,
    can_answer_at_elevation,
    count_stations_in_reach,
    decimals_for,
    extract_station_values,
    height_correction_for,
    hold_stations_in_reach,
    no_elevation_in_reach_error,
    one_row_per_station,
    open_parameter_data,
    place_station,
    reduce_to_elevation,
    report_elevation_exclusions,
    require_elevation_for_pressure,
    unanswerable_at_elevation,
    widest_station_distance,
    zero_elevation_is_unknown,
)
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.model.parameter_rows import EstimateLeftOut
from wetterdienst.model.plausibility import leave_out_suspect
from wetterdienst.model.schema import SUMMARIZED_SCHEMA, select_schema
from wetterdienst.util.logging import TqdmToLogger
from wetterdienst.util.polars_util import without_negative_zero
from wetterdienst.util.progress import progress_bar

if TYPE_CHECKING:
    import datetime as dt

    from wetterdienst.core.util import StationPlacement, _ParameterData
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.options import Options
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

# a summary answers with one station's reading, so one is all it wants
STATIONS_NEEDED = 1


def get_summarized_df(
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    elevation: float | None = None,
    *,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None,
) -> pl.DataFrame:
    """Get summarized DataFrame.

    Args:
        request: TimeseriesRequest
        latitude: float of the point to summarize
        longitude: float of the point to summarize
        elevation: elevation of the point in metres, to bring the station's readings to
        df_all: the station list `request.all()` gave, for a caller that has it already; built here
            where left out
        data_updated: a dict the date is put into that the source states for the data of each station that gave a
            value (`data_updated_at` of its values), by `station_id`; the answer has the newest of those it was made of
        placements: a dict the distance of each station that gave a value, and its elevation against the point's, is
            put into, by `station_id`; the answer names them for the stations its rows were taken from

    Returns:
        Summarized DataFrame

    Raises:
        NoStationsWithElevationError: where an elevation is asked about and leaving out the stations
            of unknown elevation leaves nothing that can answer it

    """
    stations_dict, param_dict, dropped_for_elevation = request_stations(
        request, latitude, longitude, elevation, df_all=df_all, data_updated=data_updated, placements=placements
    )
    df = calculate_summary(stations_dict, param_dict)
    report_elevation_exclusions(
        df,
        param_dict,
        dropped_for_elevation,
        elevation,
        stations_needed=STATIONS_NEEDED,
    )
    return df


def request_stations(
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    elevation: float | None = None,
    *,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None,
) -> tuple[dict, dict, dict[tuple[str, str, str], DroppedForElevation]]:
    """Request stations.

    A summary answers with one station's reading rather than a blend of several, so an elevation
    correction matters more here than in an interpolation, not less: nothing softens the difference
    between the station's altitude and the one asked about.
    """
    # told before a station is ranked, so that a request the ranking then refuses has recorded why a parameter is
    # missing (the library keeps the warning; the error body of REST and MCP carries none)
    if not warn_parameters_not_estimated(request, kind="summary"):
        # nothing asked for is estimated: the answer is empty, and no station is ranked or read for it (GH-4808). A
        # network whose stations have no position is told so all the same, which needs no station list
        request._warn_no_positions()  # noqa: SLF001
        return {}, {}, {}
    require_elevation_for_pressure((p.name for p in estimated_parameters(request, "summary")), elevation)
    param_dict = {}
    stations_dict = {}
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation] = {}
    options = cast("Options", request.options)
    # the widest radius any requested parameter may draw on, as in `interpolate.request_stations`.
    # `max(...values())` used to stand here, which is the widest radius of the *populated* keys --
    # only the heterogeneous 20 km ones -- and so capped the search at 20 km for every parameter,
    # including the ones the setting gives 40 km
    distance = widest_station_distance(request, request.summarizable_parameters)
    stations_ranked = request._filter_by_distance((latitude, longitude), distance, df_all=df_all)  # noqa: SLF001
    stations_ranked = hold_stations_in_reach(request, stations_ranked, estimated_parameters(request, "summary"))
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
        request.summarizable_parameters,
        zero_is_unknown=zero_is_unknown,
    )
    warn_no_station_within_distance(request, stations_ranked, counts, (latitude, longitude))
    unanswerable = unanswerable_at_elevation(counts, elevation)
    if unanswerable and unanswerable == set(counts):
        # every parameter asked for falls with height and not one station in reach reports one:
        # true of the request whatever the stations hold, so it is said without downloading them
        raise no_elevation_in_reach_error(unanswerable, elevation)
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

    # which stations are read is the walk's to say, asked before each one is (GH-5169)
    resolutions = {
        parameter.dataset.resolution.name: parameter.dataset.resolution.value
        for parameter in estimated_parameters(request, "summary")
    }

    @cache
    def grid(resolution_name: str) -> pl.Series:
        return build_date_grid(
            resolutions[resolution_name],
            cast("dt.datetime", stations_ranked.request.start),
            cast("dt.datetime", stations_ranked.request.end),
        ).to_series()

    walk = SummaryWalk(stations_ranked, stations_by_id, counts, param_dict, grid=grid, elevation=elevation)
    values._passes_over = walk.passes_over  # noqa: SLF001
    # it ends once the stations read give what is asked for, so how many that is is not known beforehand
    with values._showing_progress(  # noqa: SLF001
        progress_bar(cast("Settings", request.settings), "summarize", at_most=len(stations_by_id))
    ):
        for result in tqdm(
            values.query(),
            total=len(stations_by_id),
            desc="querying stations for summary",
            unit="station",
            file=tqdm_out,
        ):
            station = stations_by_id[result.df.get_column("station_id")[0]]
            # a value a soft check flags suspect is left out, whatever the mode of the request (GH-3676)
            result_df = leave_out_suspect(result.df)
            if result_df.drop_nulls("value").is_empty():
                continue
            if apply_station_values_per_parameter(
                result_df,
                stations_ranked,
                param_dict,
                station,
                elevation,
                dropped_for_elevation=dropped_for_elevation,
            ):
                if data_updated is not None and result.data_updated_at is not None:
                    data_updated[station["station_id"]] = result.data_updated_at
                stations_dict[station["station_id"]] = (station["longitude"], station["latitude"], station["distance"])
                if placements is not None:
                    placements[station["station_id"]] = place_station(station, elevation)
    left_out.warn()
    # the walk may stop before the stations of a parameter the ranking shows no station in reach has a height for, and
    # turns none of them away itself: noted from the ranking, so that it is told as well (GH-5179)
    for key in unanswerable:
        dropped_for_elevation.setdefault(key, DroppedForElevation(count=counts[key].total, nearest=counts[key].nearest))
    return stations_dict, param_dict, dropped_for_elevation


def apply_station_values_per_parameter(
    result_df: pl.DataFrame,
    stations_ranked: StationsResult,
    param_dict: dict,
    station: dict,
    elevation: float | None = None,
    *,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
) -> bool:
    """Apply station values per parameter.

    Returns whether the station gave a value to any parameter, so that the stations a summary
    draws on mean the same thing here as in the interpolation.
    """
    options = stations_ranked.options
    # once, not once per parameter per station: `values()` builds a `TimeseriesValues` and with it a
    # `UnitConverter`, whose tables run to a couple of hundred entries
    unit_converter = stations_ranked.values()._unit_converter  # noqa: SLF001
    contributed = False
    for parameter in stations_ranked.request.parameters:
        if not isinstance(parameter, ParameterModel):
            continue
        dataset = parameter.dataset
        if parameter.name not in stations_ranked.request.summarizable_parameters:
            log.info(f"parameter {parameter.name} can not be summarized")
            continue
        # the radius follows the resolution for a parameter that decorrelates fast in space, so it
        # is asked for per parameter and resolution rather than read off a mapping. Nothing is
        # blended here, but the question the radius answers is the same one: how far away a
        # measurement still says something about the target point, which depends on how long the
        # quantity was accumulated for
        station_distance = options.estimate_radius_for(parameter.name, dataset.resolution.name)
        if station["distance"] > station_distance:
            log.info(f"Station for parameter {parameter.name} is too far away")
            continue
        param_key = (dataset.resolution.name, dataset.name, parameter.name)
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
        contributed |= _take_station_values(param_data, result_series_param)
    return contributed


def _take_station_values(param_data: _ParameterData, series: pl.Series) -> bool:
    """Take a station's readings as a column of the parameter, and say whether they were.

    `finished` is the rule that stood alone before GH-5169 and still says how far the walk reads while a value is
    missing. Once it holds, a station is taken only where it has a value no nearer one has.
    """
    columns = param_data.values.drop("timestamp")
    missing = columns.select(pl.all_horizontal(pl.all().is_null())).to_series() if columns.width else None
    fills = bool((series.is_not_null() if missing is None else missing & series.is_not_null()).any())
    if not param_data.finished and extract_station_values(param_data, series):
        return True
    if fills:
        param_data.values = param_data.values.with_columns(series)
    return fills


def calculate_summary(stations_dict: dict, param_dict: dict) -> pl.DataFrame:
    """Calculate summary of stations and parameters."""
    data = [
        pl.DataFrame(
            schema=select_schema(
                SUMMARIZED_SCHEMA,
                ("timestamp", "resolution", "dataset", "parameter", "value", "distance", "taken_station_id"),
            ),
        ),
    ]
    for (resolution, dataset, parameter), param_data in param_dict.items():
        if param_data.values.width < 2:
            # a date grid and no station to answer against it. Concatenating that horizontally
            # pads the grid with nulls, and the rows come back with no resolution, dataset or
            # parameter either -- which is not a result for the parameter, it is noise
            continue
        param_df = pl.DataFrame({"timestamp": param_data.values.get_column("timestamp")})
        results = [
            apply_summary(row, stations_dict, resolution, dataset, parameter)
            for row in param_data.values.select(pl.all().exclude("timestamp")).iter_rows(named=True)
        ]
        results = pl.DataFrame(
            results,
            schema=select_schema(
                SUMMARIZED_SCHEMA, ("resolution", "dataset", "parameter", "value", "distance", "taken_station_id")
            ),
            orient="row",
        ).with_columns(without_negative_zero(pl.col("value").round(param_data.decimals)).alias("value"))
        param_df = pl.concat([param_df, results], how="horizontal_extend")
        data.append(param_df)
    df = pl.concat(data)
    # the value is rounded per parameter above, see `decimals_for`; the distance is kilometres
    df = df.with_columns(pl.col("distance").round(2))
    return df.sort(
        by=[
            "resolution",
            "dataset",
            "parameter",
            "timestamp",
        ],
    )


def apply_summary(
    row: dict,
    stations_dict: dict,
    resolution: str,
    dataset: str,
    parameter: str,
) -> tuple[str, str, str, float | None, float | None, str | None]:
    """Apply summary to row.

    This works by taking the first non-null value and its station id, which is the nearest station
    that has one: a row's columns are in the order the stations were collected, which is the order
    `filter_by_distance` ranked them in.
    """
    vals = {s: v for s, v in row.items() if v is not None}
    if not vals:
        return resolution, dataset, parameter, None, None, None
    value = next(iter(vals.values()))
    station_id = next(iter(vals.keys()))
    distance = stations_dict[station_id][2]
    return resolution, dataset, parameter, value, distance, station_id
