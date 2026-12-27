# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What an estimate tells of the distance it looked in (GH-4548).

`interpolate` and `summarize` read the stations within a distance of the point, which the options set per parameter
(`estimate_radius_smooth`, `estimate_radius_patchy` and the per-parameter `estimate_radius`). Where that finds no
station of a parameter's dataset the answer is empty, and where the stations found do not surround the point an
`interpolate` answers null rows. Neither said why: a caller read the second as the first and widened the wrong thing.

`parameter-not-estimated` (GH-4768) is the third silence: a parameter that is not estimated at all is left out of the
walk, and an answer of such parameters alone is empty and is given before any station is ranked (GH-4808). It is told
from the request. The two estimates cover different lists (`interpolatable_parameters`, `summarizable_parameters`).

`no-station-within-distance` is told from the station list the ranking read already, before any value is read, and
`point-not-surrounded` from the stations a parameter took. Stations that are in reach and hold nothing for the window
are told by neither: they are read, and what they lacked is not what these say.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Literal, NamedTuple, cast

import polars as pl

from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.util.response_warnings import (
    NO_STATION_WITHIN_DISTANCE,
    PARAMETER_NOT_ESTIMATED,
    POINT_NOT_SURROUNDED,
    warn_response,
)

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Collection

    from wetterdienst.core.util import StationsInReach
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.options import Options

log = logging.getLogger(__name__)

#: which of the estimating requests asks
Kind = Literal["interpolation", "summary"]


class DistanceOption(NamedTuple):
    """The option that set the distance of a parameter, and how the option turns into the distance."""

    #: `per-parameter` where the caller named the parameter in the map, `patchy` for a quantity that decorrelates
    #: fast, else `smooth`
    kind: Literal["per-parameter", "smooth", "patchy"]
    #: the distance is the option times this: the resolution scales the patchy distance, nothing else
    scale: float

    def name(self) -> str:
        """Name the option, which every surface calls the same."""
        suffix = "" if self.kind == "per-parameter" else f"_{self.kind}"
        return f"`estimate_radius{suffix}`"


def distance_option(options: Options, parameter_name: str, resolution: str) -> DistanceOption:
    """Say which option set the distance of a parameter at a resolution, as `estimate_radius_for` reads it."""
    if parameter_name in (options._estimate_radius_overrides or {}):  # noqa: SLF001
        return DistanceOption("per-parameter", 1.0)
    parameter = PARAMETERS.get(parameter_name)
    if parameter is None or parameter.correlation != "heterogeneous":
        return DistanceOption("smooth", 1.0)
    return DistanceOption("patchy", options.estimate_radius_factor(resolution))


class _Station(NamedTuple):
    station_id: str
    name: str | None
    distance: float


#: why the list names no station to reach: it holds none with a position, or none of those has a record in the window
_NO_POSITION = "no-position"
_NO_RECORD_IN_WINDOW = "no-record-in-window"


def _nearest_listed(
    request: TimeseriesRequest, df_all: pl.DataFrame, latlon: tuple[float, float], resolution: str, dataset: str
) -> _Station | str:
    """Give the nearest station of the list with a record in the window, or the reason there is none.

    Read off the station list the ranking read, and nothing more: the list does not say the station holds any
    parameter, nor a value in the window. The reason is `_NO_POSITION` where the list holds no station with a position
    for the dataset, `_NO_RECORD_IN_WINDOW` where it holds some and none has a record in the window (the window cut is
    that of a values request, `limit_to_window`, applied where the list has the timestamps).
    """
    from wetterdienst.model.request import limit_to_window  # noqa: PLC0415
    from wetterdienst.util.geo import derive_nearest_neighbours  # noqa: PLC0415

    df = df_all.filter(pl.col("resolution").eq(resolution), pl.col("dataset").eq(dataset))
    df = df.filter(pl.col("latitude").is_not_null() & pl.col("longitude").is_not_null())
    if df.is_empty():
        return _NO_POSITION
    if request._station_list_bounds_hold and {"start_timestamp", "end_timestamp"} <= set(df.columns):  # noqa: SLF001
        df = limit_to_window(
            df,
            cast("dt.datetime | None", request.start),
            cast("dt.datetime | None", request.end),
            cast("Options", request.options).station_end_tolerance_days,
        )
    if df.is_empty():
        return _NO_RECORD_IN_WINDOW
    distances = derive_nearest_neighbours(
        latitudes=df.get_column("latitude").to_arrow(),
        longitudes=df.get_column("longitude").to_arrow(),
        q_lat=latlon[0],
        q_lon=latlon[1],
    )
    nearest = (
        df.with_columns(pl.Series("distance", distances, dtype=pl.Float64))
        .sort("distance", "station_id")
        .row(0, named=True)
    )
    return _Station(nearest["station_id"], nearest.get("name"), float(nearest["distance"]))


def _parameter_of(resolution: str, dataset: str, names: list[str]) -> str:
    """Name what a warning is about: the parameter, or the dataset where it is about several of it."""
    return f"{resolution}/{dataset}/{names[0]}" if len(names) == 1 else f"{resolution}/{dataset}"


def _km(distance: float) -> str:
    return f"{distance:.1f}"


_VERB: dict[Kind, str] = {"interpolation": "interpolated", "summary": "summarized"}


def covered_parameters(request: TimeseriesRequest, kind: Kind) -> frozenset[str]:
    """Give the names an estimate covers, which a summary does more of than an interpolation (GH-4812).

    `interpolatable_parameters` for an interpolation, `summarizable_parameters` for a summary, which takes the nearest
    station's value and so answers more than a blend can.
    """
    return request.interpolatable_parameters if kind == "interpolation" else request.summarizable_parameters


def estimated_parameters(request: TimeseriesRequest, kind: Kind) -> list[ParameterModel]:
    """Give the parameters of the request the estimate reads: the walk, the radius and the count take these alone."""
    covered = covered_parameters(request, kind)
    return [p for p in request.parameters if isinstance(p, ParameterModel) and p.name in covered]


def warn_parameters_not_estimated(request: TimeseriesRequest, *, kind: Kind) -> bool:
    """Tell, in one warning, every parameter asked for that an estimate does not cover, and where to read it instead.

    The list is that of the estimate (`covered_parameters`): a parameter outside it is skipped by the walk, so it is
    not read at all: with only such parameters the answer is empty, with others it has no rows for these. Told once for
    the request, whatever the number of parameters, never per station. An interpolation says of those that a summary
    covers that `summarize` answers them (GH-4812).

    Returns whether any parameter of the request is estimated, so that a caller whose request has none can answer
    before it ranks a station (GH-4808).
    """
    covered = covered_parameters(request, kind)
    asked = [p for p in request.parameters if isinstance(p, ParameterModel)]
    left_out = [p for p in asked if p.name not in covered]
    if not left_out:
        return bool(asked)
    names = ", ".join(f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}" for p in left_out)
    plural = len(left_out) > 1
    summarized = [
        f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}"
        for p in left_out
        if kind == "interpolation" and p.name in request.summarizable_parameters
    ]
    nearest = (
        f" `summarize` answers {', '.join(summarized)} with the value of the nearest station." if summarized else ""
    )
    warn_response(
        log,
        PARAMETER_NOT_ESTIMATED,
        f"{names} cannot be {_VERB[kind]} and {'are' if plural else 'is'} left out of the answer, whatever the "
        f"distance or the window.{nearest} Ask `stations` for the stations near the point, then `values` for "
        f"{'them' if plural else 'it'}.",
        parameter=None if plural else names,
    )
    return len(left_out) < len(asked)


def warn_no_station_within_distance(
    request: TimeseriesRequest,
    stations_ranked: StationsResult,
    counts: dict[tuple[str, str, str], StationsInReach],
    latlon: tuple[float, float],
) -> None:
    """Tell, for each parameter no station of its dataset is within the distance of, which distance, and what is near.

    Read off the ranking (`count_stations_in_reach`), before a value is downloaded. Parameters of a dataset with the
    same distance are one warning. Not told where the stations of the network (or of the dataset) have no position,
    which `positions-unavailable` says, and not for a parameter that has stations in reach: whatever they lacked is
    not that none was near.
    """
    options = cast("Options", request.options)
    without_positions = request._datasets_without_positions_asked()  # noqa: SLF001
    groups: dict[tuple[str, str, float, DistanceOption], list[str]] = {}
    for (resolution, dataset, name), in_reach in counts.items():
        if in_reach.total:
            continue
        if without_positions is not None and (not without_positions or f"{resolution}/{dataset}" in without_positions):
            continue
        key = (
            resolution,
            dataset,
            options.estimate_radius_for(name, resolution),
            distance_option(options, name, resolution),
        )
        groups.setdefault(key, []).append(name)
    for (resolution, dataset, radius, option), names in groups.items():
        nearest = _nearest_listed(request, stations_ranked._df_all, latlon, resolution, dataset)  # noqa: SLF001
        warn_response(
            log,
            NO_STATION_WITHIN_DISTANCE,
            _no_station_text(resolution, dataset, names, radius=radius, option=option, nearest=nearest),
            parameter=_parameter_of(resolution, dataset, names),
        )


def _no_station_text(
    resolution: str,
    dataset: str,
    names: list[str],
    *,
    radius: float,
    option: DistanceOption,
    nearest: _Station | str,
) -> str:
    """Give the text of `no-station-within-distance`."""
    text = (
        f"No station of {resolution}/{dataset} with a record in the window is within {radius:g} km of the point "
        f"(the distance for {', '.join(names)}, set by {option.name()})."
    )
    if nearest == _NO_POSITION:
        return f"{text} The station list holds no station with a position for the dataset, so no distance reaches one."
    if nearest == _NO_RECORD_IN_WINDOW:
        return (
            f"{text} No station of the list has a record in the window, so no distance reaches one: "
            "ask for another window."
        )
    station = cast("_Station", nearest)
    who = station.station_id if not station.name else f"{station.station_id} ({station.name})"
    reached = f"The nearest station with a record in the window, {who}, is {_km(station.distance)} km away"
    if not option.scale:
        # the distance is the option times a factor of 0: no value of the option reaches any station
        return (
            f"{text} {reached}, but no value of {option.name()} reaches it: the distance is the option times "
            f"{option.scale:g} at {resolution} resolution (`estimate_radius_factors`)."
        )
    if math.isinf(option.scale):
        # the option is 0 (a factor of infinity makes any other value reach every station): ask for more than 0
        way = f"{option.name()} above 0 (the distance is the option times {option.scale:g} at {resolution} resolution)"
        return f"{text} {reached}: {way} reaches it, though the list does not say it has a value of the parameter."
    needed = math.ceil(station.distance / option.scale)
    scaled = (
        f" (the distance is the option times {option.scale:g} at {resolution} resolution)" if option.scale != 1 else ""
    )
    way = (
        f"{option.name()} with {', '.join(names)} at {needed:g} or more"
        if option.kind == "per-parameter"
        else f"{option.name()} at {needed:g} or more{scaled}"
    )
    return f"{text} {reached}: {way} reaches it, though the list does not say it has a value of the parameter."


class SurroundedParameter(NamedTuple):
    """A parameter an `interpolate` answers null at every timestamp, for `warn_point_not_surrounded`."""

    resolution: str
    dataset: str
    name: str
    #: the stations in reach that the station list holds for the parameter
    listed: int
    #: distance of the nearest of them, in km
    nearest: float
    #: whether they surround the point, going by the list: where they do, those that may have a value do not
    listed_surround: bool
    #: whether any of them gave a value
    gave_values: bool
    #: whether, at some timestamp, more were listed than the most that are weighed, the nearest
    capped: bool
    #: whether a station farther out than those listed would be weighed at no timestamp
    full: bool
    #: the stations listed within the distance that `listed` does not count, left out for having no elevation
    without_elevation: int


def warn_point_not_surrounded(options: Options, unanswered: Collection[SurroundedParameter]) -> None:
    """Tell, for each parameter an interpolation answers null at every timestamp, that no stations surround the point.

    Parameters of a dataset with the same stations and distance are one warning.
    """
    groups: dict[tuple[SurroundedParameter, float, DistanceOption], list[str]] = {}
    for parameter in unanswered:
        key = (
            parameter._replace(name=""),
            options.estimate_radius_for(parameter.name, parameter.resolution),
            distance_option(options, parameter.name, parameter.resolution),
        )
        groups.setdefault(key, []).append(parameter.name)
    for (of_key, radius, option), names in groups.items():
        resolution, dataset, listed, nearest = of_key.resolution, of_key.dataset, of_key.listed, of_key.nearest
        # under a quota the judgement is of the nearest listed at each time, not of all that are counted here
        among = "the nearest of " if of_key.capped else ""
        stations = (
            f"{among}the {listed} stations listed within {radius:g} km (the nearest {_km(nearest)} km away)"
            if listed > 1
            else f"the one station listed within {radius:g} km ({_km(nearest)} km away)"
        )
        if not of_key.listed_surround:
            why = f"{stations} {'do' if listed > 1 else 'does'} not surround the point at any time"
        elif of_key.gave_values:
            why = f"those of {stations} that gave a value do not surround the point"
        else:
            why = f"without those that gave no value, {stations} do not surround the point at any time"
        notes = ""
        if of_key.capped:
            notes += " Of the stations listed at a time, only the nearest are weighed."
        if (left_out := of_key.without_elevation) > 0:
            notes += (
                f" {left_out} more within that distance {'is' if left_out == 1 else 'are'} left out, having no "
                "elevation to set against the one asked about."
            )
        # a wider distance adds stations farther out, which are not weighed where the nearest already fill the number
        wider = (
            "`summarize` takes"
            if of_key.full
            else f"A wider distance ({option.name()}) may reach stations that do; `summarize` takes"
        )
        warn_response(
            log,
            POINT_NOT_SURROUNDED,
            f"No value could be interpolated for {', '.join(names)} of {resolution}/{dataset}: {why}, and an "
            f"interpolation needs three that do.{notes} {wider} the nearest station's value, with none around "
            "the point.",
            parameter=_parameter_of(resolution, dataset, names),
        )
