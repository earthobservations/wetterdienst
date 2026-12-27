# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tools for timeseries."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, cast

import polars as pl

from wetterdienst.exceptions import NoStationsWithElevationError, RequestError
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.metadata.resolution import Frequency
from wetterdienst.model.judge import ELEVATION_ZERO_IS_UNKNOWN, STATION_ELEVATIONS, standard_station_pressure
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.util.geo import EARTH_RADIUS_IN_KM
from wetterdienst.util.response_warnings import warn_response

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Collection, Iterable, Sequence

    from wetterdienst.metadata.resolution import Resolution
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.model.unit import UnitConverter
    from wetterdienst.options import Options

log = logging.getLogger(__name__)

#: what a caller can do about an elevation nothing in reach can be brought to. By coordinates,
#: because a request named by a station id answers at that station's own elevation and so has no
#: form that asks about no elevation at all
_ASK_INSTEAD = (
    "Ask by coordinates and without an elevation to take each station's readings as they came "
    "-- naming a station id instead asks at that station's own elevation -- or use a provider that "
    "publishes the elevations of its stations."
)

#: added where an interpolation has too few stations even with those left out for their elevation: asking without an
#: elevation alone would answer it with nulls, unless a station is near enough to answer on its own
_TOO_FEW_STATIONS = (
    " An interpolation also needs four stations that surround the point, and this has fewer: widen the station "
    "distance, or use `summarize`."
)


@dataclass
class _ParameterData:
    values: pl.DataFrame
    station_ids: list[str] | None = None
    additional_station_counter: int = 0
    finished: bool = False
    #: what the parameter's answers are rounded to, see `decimals_for`, which never gives fewer
    #: than four
    decimals: int = 4


def build_date_grid(resolution: Resolution, start_date: dt.datetime, end_date: dt.datetime) -> pl.DataFrame:
    """Lay out the timestamps an interpolation or a summary answers for, as a single `timestamp` column.

    Every station's readings are joined onto this grid, so it is what decides which timestamps the
    result has an answer for, and the join is exact -- a reading taken off the grid contributes to
    neither.

    The grid is the slots of the resolution's wall clock that lie inside the window, both ends
    included -- the stamps a `values` request over the same window returns, which cuts its frame
    with the same inclusive comparison. A window opening at half past therefore starts at the next
    whole slot, and one closing at half past ends at the last whole slot before it; rounding to the
    nearest slot would put a stamp the request never asked for on either side. A window holding no
    slot has an empty grid.

    The interval comes from `Frequency` rather than from `resolution.reading_interval`, which is
    the only place the two differ: `Frequency` answers for `subdaily` and calls it hourly, where
    `reading_interval` declines to, since subdaily is a bucket rather than an interval and its
    providers disagree on one -- DWD takes three Termin readings a day where Meteo-France SYNOP
    reports every three hours. Naming an interval too fine over-completes the grid, leaving rows
    no station has a reading for, which is harmless here in a way it is not where a station is
    being measured against how much of a window it filled.
    """
    frequency = Frequency[resolution.name].value
    utc = pl.Datetime("us", "UTC")
    # started from the slot at or before the opening, so that every stamp sits on the wall clock
    # and not on the window's own phase, and cut back to the opening afterwards
    # the bounds are taken as the instants they name, in UTC whatever zone they were written in
    start, end = pl.Series([start_date, end_date], dtype=utc)
    timestamps = pl.datetime_range(
        start=pl.Series([start]).dt.truncate(frequency).item(),
        end=end,
        interval=frequency,
        time_zone="UTC",
        eager=True,
    )
    return pl.DataFrame({"timestamp": timestamps.filter(timestamps >= start)}, orient="col")


def _values_unit(parameter: ParameterModel, unit_converter: UnitConverter, *, convert_units: bool) -> str:
    """Give the unit a parameter's values are written in: its target where they were converted."""
    return unit_converter.targets[parameter.unit_type].name if convert_units else parameter.unit


def lapse_rate_for(
    parameter: ParameterModel,
    unit_converter: UnitConverter,
    *,
    convert_units: bool,
) -> float | None:
    """Give the rate a quantity falls at, in the unit its values are written in.

    The table declares it per kelvin, which is per degree Celsius too, those being the same step.
    A step of a degree Fahrenheit is not: with the option `unit_targets={"temperature": "degree_fahrenheit"}`
    the values are 1.8 times as far apart as their Celsius readings, and a rate left in kelvin would
    move them by 8.45 where 15.21 is meant.

    Args:
        parameter: the parameter whose values are being corrected
        unit_converter: the converter the values went through
        convert_units: whether they went through it at all

    Returns:
        The rate in the values' own unit, or None for a quantity that does not fall with height

    """
    lapse_rate = PARAMETERS[parameter.name].lapse_rate
    if not lapse_rate:
        return None
    unit = _values_unit(parameter, unit_converter, convert_units=convert_units)
    return lapse_rate * unit_converter.increment_factor("degree_celsius", unit)


#: stands for the correction of a pressure at station height, which is a factor and no rate (`barometric` of the table)
BAROMETRIC: Final = "barometric"

#: what a quantity that falls with height is corrected by: a rate per metre in the values' unit, or the barometric
#: formula. None for a quantity that does not fall with height
HeightCorrection = float | Literal["barometric"] | None


def falls_with_height(name: str) -> bool:
    """Tell whether a canonical parameter is brought to the elevation asked about, by a rate or a formula."""
    parameter = PARAMETERS[name]
    return bool(parameter.lapse_rate) or parameter.barometric


def height_correction_for(
    parameter: ParameterModel,
    unit_converter: UnitConverter,
    *,
    convert_units: bool,
) -> HeightCorrection:
    """Give what brings the values of a parameter to another elevation: a rate (`lapse_rate_for`) or the formula."""
    if PARAMETERS[parameter.name].barometric:
        return BAROMETRIC
    return lapse_rate_for(parameter, unit_converter, convert_units=convert_units)


def named_station_elevation(parameters: Iterable[object], elevation: float | None) -> float | None:
    """Give the elevation a station named as the point asks at.

    Where a pressure at station height is asked for and the listed elevation is outside `STATION_ELEVATIONS`, a
    missing-value code of a station list, the station states none: the caller gave no elevation to be refused for.
    """
    low, high = STATION_ELEVATIONS
    if elevation is None or low <= elevation <= high:
        return elevation
    if any(isinstance(p, ParameterModel) and PARAMETERS[p.name].barometric for p in parameters):
        return None
    return elevation


def require_elevation_for_pressure(names: Iterable[str], elevation: float | None) -> None:
    """Refuse an elevation the barometric formula is not used for, where a station pressure is to be brought to it.

    Args:
        names: the canonical names of the parameters the estimate reads
        elevation: elevation of the point in metres

    Raises:
        RequestError: where one of them is a pressure at station height and the elevation is outside
            `STATION_ELEVATIONS`, which no place on land has

    """
    low, high = STATION_ELEVATIONS
    if elevation is None or low <= elevation <= high:
        return
    pressures = sorted({name for name in names if PARAMETERS[name].barometric})
    if pressures:
        msg = (
            f"elevation must be from {low:g} to {high:g} m for {', '.join(pressures)}, which is brought to it with "
            f"the barometric formula, got {elevation}"
        )
        raise RequestError(msg)


def decimals_for(
    parameter: ParameterModel,
    unit_converter: UnitConverter,
    *,
    convert_units: bool,
) -> int:
    """Give the decimals an interpolated or summarized value of a parameter is rounded to.

    What `values` rounds the parameter's converted readings to, `UnitConverter.decimals`: four,
    plus one per order of magnitude the conversion to the target unit shrinks a value by. A fixed
    two rounded away what a large target holds of a reading -- 5 cm of snow under a `mile` target is
    0.0000311 -- and cut a cloud cover of 0.875 that `values` returns whole to 0.88.

    Without a conversion `values` leaves a reading as it came, unrounded. Here it is rounded the
    other way round: as finely as a reading converted from the target unit into the source unit
    would be, so that a source unit whose numbers run much smaller than the target's keeps at least
    what three decimals of the target keep. A fixed four made 0.1 mm/h of precipitation, published
    as 0.0000278 mm/s, a 0.0; seven keep it. Where the source's numbers run less than ten times
    smaller, four keep an interpolation's float noise out.

    Args:
        parameter: the parameter whose values are being rounded
        unit_converter: the converter the values went through
        convert_units: whether they went through it at all

    Returns:
        The number of decimals to round to

    """
    target = unit_converter.targets[parameter.unit_type].name
    if convert_units:
        return unit_converter.decimals(parameter.unit, target)
    return unit_converter.decimals(target, parameter.unit)


def open_parameter_data(
    param_dict: dict,
    param_key: tuple[str, str, str],
    resolution: Resolution,
    start_date: dt.datetime | None,
    end_date: dt.datetime | None,
    *,
    decimals: int,
) -> _ParameterData | None:
    """Get the parameter's data, opening it on the date grid the request asks over.

    None where the request named no window, there being no grid to lay the readings on then.
    """
    if param_key in param_dict:
        return param_dict[param_key]
    if start_date is None or end_date is None:
        return None
    param_dict[param_key] = _ParameterData(build_date_grid(resolution, start_date, end_date), decimals=decimals)
    return param_dict[param_key]


def can_answer_at_elevation(
    station_elevation: float | None, correction: HeightCorrection, target_elevation: float | None
) -> bool:
    """Whether a station has anything to say about a quantity at a given elevation.

    It has not when the quantity falls with height, an elevation was asked about, and the station's own
    is unknown: its reading cannot be placed against the target, and letting it through would put
    it at its own altitude among neighbours moved to the caller's. For a pressure, an elevation outside
    `STATION_ELEVATIONS` (a missing-value code of a station list) is unknown too.
    """
    if target_elevation is None or not correction:
        return True
    if station_elevation is None:
        return False
    low, high = STATION_ELEVATIONS
    return correction != BAROMETRIC or low <= station_elevation <= high


class DroppedForElevation(NamedTuple):
    """What a parameter lost to stations of unknown elevation, and how near the nearest of them was."""

    count: int
    #: distance of the nearest station turned away, in km. A station inside the nearby-station
    #: distance answers on its own, so what it cost is not the four a hull wants but the one it was
    nearest: float = math.inf


class StationPlacement(NamedTuple):
    """Where a station that gave a value stands against the point an interpolation or a summary is made for."""

    #: how far the station is from the point, in km: the distance the answer's rows are made from
    distance: float
    #: the elevation of the point minus the station's, in metres, where an elevation was asked about and the station
    #: has one for the answer's purposes; None otherwise. A reading of a quantity that falls with height at a rate was
    #: moved by the rate times this, a station pressure by the barometric formula of the two elevations, the others not
    elevation_difference: float | None


def place_station(station: dict, elevation: float | None) -> StationPlacement:
    """Place a station of the ranking, with the elevation it was read at, against the elevation asked about."""
    station_elevation = station.get("elevation")
    difference = None if elevation is None or station_elevation is None else elevation - station_elevation
    return StationPlacement(distance=station["distance"], elevation_difference=difference)


def with_placement(df_stations: pl.DataFrame, placements: dict[str, StationPlacement]) -> pl.DataFrame:
    """Add to a stations frame how far each station is from the point, and its elevation against the point's.

    The columns `distance` (km) and `elevation_difference` (m), rounded to two decimals as the distances of the rows
    are. A station the placements do not hold, which is none that an answer names, has nulls.
    """
    placed = pl.DataFrame(
        {
            "station_id": list(placements),
            "distance": [placement.distance for placement in placements.values()],
            "elevation_difference": [placement.elevation_difference for placement in placements.values()],
        },
        schema={"station_id": pl.String, "distance": pl.Float64, "elevation_difference": pl.Float64},
    ).with_columns(pl.col("distance", "elevation_difference").round(2))
    return df_stations.drop(["distance", "elevation_difference"], strict=False).join(
        placed, on="station_id", how="left", maintain_order="left"
    )


class StationsInReach(NamedTuple):
    """What a parameter has inside its own radius, read off the ranking before any download."""

    total: int
    with_elevation: int
    #: how far out the last station that reports an elevation stands, or None where there is none.
    #: Stations are walked in this order, so once it is passed there is no elevation left to find
    furthest_with_elevation: float | None
    #: distance of the nearest station, in km, with or without an elevation
    nearest: float = math.inf


#: no two points of the globe are further apart than half its circumference; the full one is a margin over it
_LONGEST_DISTANCE_IN_KM = 2 * math.pi * EARTH_RADIUS_IN_KM


def widest_station_distance(request: TimeseriesRequest, covered: Collection[str]) -> float:
    """Give the widest radius, in km, any parameter the estimate reads may draw its stations from.

    `covered` are the names the estimate covers (`reach_warnings.covered_parameters`): a parameter outside it is never
    read, so its radius is no reason to rank or count a station (GH-4808). The stations a point is ranked against are
    those within the radius: a station a parameter's own radius leaves out is passed over, but one the widest radius
    reaches is walked. Where no parameter is covered there is nothing to rank, and the caller answers before it asks.

    A radius the options leave unbounded (`inf` passes their `ge=0`, and so does NaN) is given as the longest
    distance two points of the globe have, which reaches every station as the unbounded one did and is a distance
    `filter_by_distance` accepts (it refuses a non-finite one, GH-4770).
    """
    options = cast("Options", request.options)
    # a NaN radius (the options do not refuse one) is read as unbounded, as the walk and the count read it, whatever
    # its place among the others: `max` and `min` both depend on the order where a NaN is among the numbers
    radii = [
        _LONGEST_DISTANCE_IN_KM if math.isnan(radius) else radius
        for radius in (
            options.geo_station_distance_for(parameter.name, parameter.dataset.resolution.name)
            for parameter in request.parameters
            if isinstance(parameter, ParameterModel) and parameter.name in covered
        )
    ]
    return min(max(radii), _LONGEST_DISTANCE_IN_KM)


def _rows_of_estimated_datasets(
    request: TimeseriesRequest, df: pl.DataFrame, estimated: Sequence[ParameterModel]
) -> pl.DataFrame:
    """Keep the rows of a ranking that are of a dataset with a parameter the estimate reads (GH-4827).

    A station of another dataset can give the answer nothing, so it is not counted and no file of it is read. The
    elevation is the station's, whichever of its lists gives it: a row kept takes it from a row left out, as
    `one_row_per_station` takes it from any row of the station.
    """
    # looked up in the metadata as the walk looks up what it reads of a station (`_get_available_datasets`)
    datasets = [parameter.dataset for parameter in estimated]
    pairs = df.select("resolution", "dataset").unique().rows(named=True)
    of_estimate = pl.struct("resolution", "dataset").is_in(
        [pair for pair in pairs if request.metadata[pair["resolution"]][pair["dataset"]] in datasets],
    )
    if df.filter(~of_estimate).is_empty():
        return df
    elevation = pl.col("elevation")
    if zero_elevation_is_unknown(request):
        elevation = pl.when(elevation.eq(0.0)).then(None).otherwise(elevation)
    known = elevation.drop_nulls().first().over("station_id")
    return df.with_columns(
        pl.when(elevation.is_null() & known.is_not_null()).then(known).otherwise(pl.col("elevation")).alias("elevation")
    ).filter(of_estimate)


def hold_stations_in_reach(
    request: TimeseriesRequest, stations_ranked: StationsResult, estimated: Sequence[ParameterModel]
) -> StationsResult:
    """Give the stations of a ranking the walk reads, and hand their number to the check of the request, if it has one.

    The stations a point is ranked against are what the walk may read, one by one, until it has what it needs. They are
    those of the datasets of the parameters the estimate reads (`estimated`, `reach_warnings.estimated_parameters`), and
    of them the stations whose list record reaches the window (`limit_to_window`: its end is not before the window by
    more than the request's `station_window_end_buffer`, its start not after it), on every surface: the ranking selects
    from the whole station list, with the stations whose record ended before the window, which are unlikely to have
    readings in it, and which would otherwise be ranked, counted against the distance, and told as the station "within
    reach" that none was (GH-4557). The warnings that read the ranking (`reach_warnings`) and the count of what each
    parameter has in its radius read this list too, so they agree wherever the request is made. A network whose list
    bounds are no statement of its data (`_station_list_bounds_hold = False`, ECCC) is not cut.

    Where the request has a check of the number (`_check_reach`: the REST API and MCP set one, to hold a request to the
    limit of the server, `ui.limits`), it is handed the number of these stations before the first is read. The library
    sets none.
    """
    from wetterdienst.model.request import limit_to_window  # noqa: PLC0415

    df = _rows_of_estimated_datasets(request, stations_ranked.df, estimated)
    # a network whose list start is not its first value (`_station_list_bounds_hold = False`: ECCC) is not cut by it,
    # as no other rule of the window cuts it: its list cannot say who has data in the window
    if request._station_list_bounds_hold and {"start_timestamp", "end_timestamp"} <= set(df.columns):  # noqa: SLF001
        df = limit_to_window(
            df,
            cast("dt.datetime | None", request.start),
            cast("dt.datetime | None", request.end),
            cast("Options", request.options).station_window_end_buffer,
        )
    if request._check_reach is not None:  # noqa: SLF001
        request._check_reach(df.get_column("station_id").n_unique())  # noqa: SLF001
    return replace(stations_ranked, df=df)


def zero_elevation_is_unknown(request: TimeseriesRequest) -> bool:
    """Tell whether the network of a request lists 0.0 for a station of which it knows no elevation.

    The networks are those of `ELEVATION_ZERO_IS_UNKNOWN`, the list the plausibility check of the station pressure
    reads too (GH-3708).
    """
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415

    return Wetterdienst._network_of(type(request)) in ELEVATION_ZERO_IS_UNKNOWN  # noqa: SLF001


def one_row_per_station(df_stations_ranked: pl.DataFrame, *, zero_is_unknown: bool = False) -> pl.DataFrame:
    """Keep one row per station, the nearest, with the first elevation any of its rows knows.

    The ranking carries a row per station *and* dataset, each with what its own station list
    reported, and the lists can disagree: NOAA GHCN's hourly list gives no elevation for hundreds
    of the stations its daily list does. Read off the nearest row alone, whether a station's
    elevation is known would depend on which resolution the parameters named first.

    Where `zero_is_unknown`, an elevation of exactly 0.0 is none (`zero_elevation_is_unknown`): GHCN writes 0.0 for
    stations it knows no elevation of, 54 of its hourly list standing between 150 and 4,329 m, so it is null here
    before another row's elevation fills it in, and a station of it is treated as one the provider reports none for
    (GH-3708). The frame of stations the caller is handed keeps the 0.0, as GHCN writes it.
    """
    elevation = pl.col("elevation")
    if zero_is_unknown:
        elevation = pl.when(elevation.eq(0.0)).then(None).otherwise(elevation)
    return df_stations_ranked.with_columns(
        elevation.fill_null(elevation.drop_nulls().first().over("station_id")).alias("elevation"),
    ).unique(subset=["station_id"], keep="first", maintain_order=True)


def count_stations_in_reach(
    df_stations_ranked: pl.DataFrame,
    parameters: Iterable[object],
    options: Options,
    covered: Collection[str],
    *,
    zero_is_unknown: bool = False,
) -> dict[tuple[str, str, str], StationsInReach]:
    """Count what each parameter has within its own radius, before a single value is downloaded.

    Only the parameters the walk would collect, those of `covered` (the names the estimate covers): one it skips
    outright, for not being covered at all, is never unanswerable for want of an elevation, and counting it would keep
    the refusal that costs no download from ever being reached.

    Per parameter, because the radius is: a quantity that decorrelates fast in space is given a
    narrower one, so "is there a station of known elevation in reach" has a different answer for
    temperature at 20 km than for precipitation at 40 km, and one answer for the whole request
    would be the wrong one for at least one of them.

    The elevation count says whether walking at all can help: where no station in reach reports one,
    nothing this request downloads will change that. The distance says how long it can: the walk
    goes outwards, so once it is past the furthest station that reports an elevation, no station left
    to visit can answer a question about another elevation.
    """
    counts = {}
    # a station's elevation and its distance as the walk reads them: `stations_by_id` is built with
    # `one_row_per_station` too, the nearest row with an elevation from any of the station's rows.
    # Two dataset indexes can disagree about a station's elevation, and reading it differently here
    # than the walk does would refuse a request the walk would have answered
    as_the_walk_reads_it = one_row_per_station(df_stations_ranked, zero_is_unknown=zero_is_unknown)
    for parameter in parameters:
        if not isinstance(parameter, ParameterModel) or parameter.name not in covered:
            continue
        dataset = parameter.dataset
        radius = options.geo_station_distance_for(parameter.name, dataset.resolution.name)
        # which stations can answer this parameter is a different question from what they report:
        # a station that stands only in another dataset's index holds none of this dataset's
        # readings, so the walk passes over it however near it is, and counting it here would keep
        # the walk open for a station it will always drop
        holds_the_dataset = (
            df_stations_ranked.filter(
                pl.col("resolution").eq(dataset.resolution.name),
                pl.col("dataset").eq(dataset.name),
            )
            .select("station_id")
            .unique()
        )
        in_radius = as_the_walk_reads_it.join(holds_the_dataset, on="station_id", how="semi").filter(
            pl.col("distance").le(radius),
        )
        with_elevation = in_radius.drop_nulls("elevation")
        if PARAMETERS[parameter.name].barometric:
            # as the walk turns a station away (`can_answer_at_elevation`)
            with_elevation = with_elevation.filter(pl.col("elevation").is_between(*STATION_ELEVATIONS))
        furthest = with_elevation.get_column("distance").max()
        counts[(dataset.resolution.name, dataset.name, parameter.name)] = StationsInReach(
            total=in_radius.height,
            with_elevation=with_elevation.height,
            furthest_with_elevation=float(cast("float", furthest)) if furthest is not None else None,
            nearest=math.inf if in_radius.is_empty() else float(cast("float", in_radius.get_column("distance").min())),
        )
    return counts


def too_few_for_an_interpolation(
    counts: dict[tuple[str, str, str], StationsInReach],
    stations_needed: int,
    nearby_station_distance: float | None,
) -> set[tuple[str, str, str]]:
    """Find the parameters an interpolation has too few stations for, whatever their elevations.

    Read off the ranking, not off the stations the walk visited, which it stops at before it has seen all in reach.
    One with a station near enough to answer on its own is not among them.
    """
    return {
        param_key
        for param_key, in_reach in counts.items()
        if in_reach.total < stations_needed
        and not (nearby_station_distance is not None and in_reach.nearest < nearby_station_distance)
    }


def unanswerable_at_elevation(
    counts: dict[tuple[str, str, str], StationsInReach],
    elevation: float | None,
) -> set[tuple[str, str, str]]:
    """Find the parameters no station in reach can answer at the elevation asked about.

    A quantity that falls with height needs a station whose own elevation is known to be brought to
    another one. Where not one station inside its radius reports an elevation -- which is every station
    FMI, IPMA and the Environment Agency publish -- the parameter is unanswerable before anything
    is downloaded, and the walk down the ranking has nothing to look for.

    Which is a claim about elevations, so it is made only where there were elevations to miss. A point
    out at sea, or a mistyped coordinate, has no station in reach at all: the answer is empty for a
    reason that has nothing to do with elevations, and saying otherwise sends the caller off to drop
    an elevation that was never the trouble. How many stations there are makes no difference, so an
    interpolation with one to three of them is refused as one with four is, and as a summary is (GH-5170).
    """
    if elevation is None:
        return set()
    return {
        param_key
        for param_key, in_reach in counts.items()
        if not in_reach.with_elevation and in_reach.total and falls_with_height(param_key[2])
    }


def parameters_awaiting_a_station(
    counts: dict[tuple[str, str, str], StationsInReach],
    param_dict: dict,
    options: Options,
    elevation: float | None,
    station_distance: float,
) -> set[tuple[str, str, str]]:
    """Find the parameters with no station yet that a station this far out, or further, could still be taken for.

    A parameter opens an entry of its own in `param_dict` only at the first station it takes, so one whose stations
    are all further out than those the others finished on is not in it, and `all(finished)` over `param_dict` would
    let the walk end before it: it would have no value, where asked alone it has one (GH-4567). Every parameter asked
    for waits for its first station until the walk is past its own radius (`geo_station_distance_for`), and not at
    all where the ranking holds no station of its dataset within it.

    One that falls with height, where an elevation is asked about, can be answered only by a station that reports
    one: it waits to the furthest station of its radius that does, and not at all where none does. Waiting for it
    would download the rest of the ranking, to arrive at the answer the stations already read gave (FMI has an
    elevation for none of its 441 stations). A parameter that lost stations for having none is such a parameter:
    it keeps the walk going while a station further out, which has an elevation, could answer it.
    """
    awaiting = set()
    for param_key, in_reach in counts.items():
        if param_key in param_dict or not in_reach.total:
            continue
        if station_distance > options.geo_station_distance_for(param_key[2], param_key[0]):
            continue
        if elevation is not None and falls_with_height(param_key[2]):
            furthest = in_reach.furthest_with_elevation
            if furthest is None or station_distance > furthest:
                continue
        awaiting.add(param_key)
    return awaiting


def no_elevation_in_reach_error(
    unanswerable: set[tuple[str, str, str]],
    elevation: float | None,
    *,
    too_few: bool = False,
) -> NoStationsWithElevationError:
    """Refuse a request no station in reach reports an elevation for, before anything is downloaded.

    A claim of its own, and one the ranking alone can make: not one station near the point says how
    high it stands, so no reading can be brought to the elevation asked about, whatever those stations
    hold. It is deliberately not the claim `report_elevation_exclusions` makes -- that one weighs how
    many stations held the parameter, which is knowable only by downloading them, and downloading
    every station in the radius to say what the ranking already said is what this avoids.

    `too_few` adds that an interpolation has fewer stations than it needs, whatever their heights.
    """
    listing = ", ".join("/".join(param_key) for param_key in sorted(unanswerable))
    msg = (
        f"no station near the point reports an elevation of its own, so nothing can be brought to "
        f"{elevation} m for {listing}. {_ASK_INSTEAD}{_TOO_FEW_STATIONS if too_few else ''}"
    )
    return NoStationsWithElevationError(msg)


def parameters_out_of_range(param_dict: dict, options: Options, station_distance: float) -> set[tuple[str, str, str]]:
    """Find the parameters of the walk no station this far out, or further, can still be taken for (GH-4556).

    The walk goes outwards, and a parameter takes only the stations within its own radius
    (`geo_station_distance_for`): once a station stands beyond it, none after it can add to the parameter, finished
    or not, so one that is not finished (its stations never surround the point) does not keep the walk reading.
    """
    return {
        param_key
        for param_key in param_dict
        if station_distance > options.geo_station_distance_for(param_key[2], param_key[0])
    }


def collection_is_done(
    param_dict: dict,
    waiting_on: Collection[tuple[str, str, str]] = (),
    out_of_range: Collection[tuple[str, str, str]] = (),
) -> bool:
    """Whether every parameter has the stations it needs, so the walk down the ranking can stop.

    A parameter that has yet to take its first station has no entry in `param_dict`, so it cannot hold the walk open
    by being unfinished: one every station so far was turned away from for having no elevation, or whose stations are
    all further out than those the others finished on. Stopping there would leave it with no value while a station
    further out, still inside its radius, could have answered it.

    `waiting_on` is those of them that a further station could still answer (`parameters_awaiting_a_station`): a
    parameter with no station of known elevation anywhere inside its radius, where an elevation is asked about, is not
    among them, since holding the walk open for it would download the rest of the ranking to arrive at the answer the
    fourth station already gave.

    `out_of_range` are the parameters (`parameters_out_of_range`) no further station can be taken for: they hold the
    walk open no more than a finished one.
    """
    return (
        bool(param_dict)
        and all(param_data.finished or param_key in out_of_range for param_key, param_data in param_dict.items())
        and not set(waiting_on).difference(param_dict)
    )


def walk_was_done_at(
    station_id: str,
    *,
    stations_by_id: dict[str, dict],
    counts: dict,
    param_dict: dict,
    options: Options,
    elevation: float | None = None,
    valid_group: bool = True,
) -> bool:
    """Whether `collection_is_done` held for the station: what is still in reach shrinks with its distance.

    For `EstimateLeftOut.forget_since`, which asks it of the stations the walk read once the answer was complete and
    passed over for want of rows. `valid_group` is the interpolation's other condition, that four stations surround
    the point, which the stations the walk used have settled and which a station without rows cannot change. A
    parameter whose radius the station is beyond is not waited for (`parameters_out_of_range`), and one with no
    station taken waits as long as it can still take one (`parameters_awaiting_a_station`).
    """
    distance = stations_by_id[station_id]["distance"]
    awaiting = parameters_awaiting_a_station(counts, param_dict, options, elevation, distance)
    return valid_group and collection_is_done(
        param_dict, awaiting, parameters_out_of_range(param_dict, options, distance)
    )


def report_elevation_exclusions(
    df: pl.DataFrame,
    param_dict: dict,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    elevation: float | None,
    *,
    stations_needed: int,
    nearby_station_distance: float | None = None,
    too_few: Collection[tuple[str, str, str]] = (),
) -> None:
    """Say what asking about an elevation cost, once the answer is in.

    A station whose own elevation is unknown is turned away from a quantity that falls with height,
    and thirteen providers have such stations -- every one of FMI's, IPMA's and the Environment
    Agency's among them. Where that leaves a parameter unanswered, the result is not "no data for
    those dates": it is a question that cannot be answered as asked, and one the caller can fix.
    Left alone it comes back as an empty frame with the reason in a server-side log, which is the
    one place the caller cannot look.

    Whether a parameter was answered is read off the finished frame rather than off the columns
    that were collected for it, because the two are not the same question. A summary answers from
    one station, so a column is an answer; an interpolation wants four that surround the point, so
    a parameter left with three by the exclusions holds columns and still comes back all null --
    which is the silent empty result this is here to do away with.

    A parameter some other station answered is not reported at all: a station turned away where
    the rest sufficed cost the answer nothing. Nor is one the exclusions cannot be blamed for --
    a parameter that kept the stations its calculation asks for and still came back null failed on
    the geometry of where they stand or on the data they hold, and telling such a caller to ask
    without an elevation would send them back for the same nulls under a wrong diagnosis. One that
    lost stations and has fewer left than the calculation asks for is reported, however many it lost,
    also where it would have been short of them with those (GH-5170): the answer is empty or null
    and says why.

    Counting is as far as this goes, and it cannot see where the stations stand. Four standing
    together on one side of the point interpolate to nothing, so an exclusion that left the
    surrounding ones out goes unreported here (`warn_unsurrounded` tells of it); three kept and one
    lost may be four that would never have surrounded it either. So a parameter that kept nothing at
    all is refused and a parameter that kept something is named in a warning -- the count decides how
    loudly this speaks, not whether the caller keeps their result.

    Args:
        df: the interpolated or summarized frame, before any nulls are dropped from it
        param_dict: the parameters that were collected, each holding the columns it took
        dropped_for_elevation: how many stations each parameter lost for having no elevation
        elevation: the elevation that was asked about
        stations_needed: how many stations the calculation wants before it can answer -- four
            surrounding the point for an interpolation, one for a summary
        nearby_station_distance: how near a station has to stand to answer on its own, where the
            calculation has such a shortcut, so that losing one is the whole answer
        too_few: the parameters with too few stations in reach whatever their elevations
            (`too_few_for_an_interpolation`), for which asking without an elevation is not advice enough

    Raises:
        NoStationsWithElevationError: where nothing was answered at all and a parameter took not one
            station, there being no result for a warning to be read against and no doubt about why

    """
    if not dropped_for_elevation:
        return
    answered = set(df.drop_nulls("value").select("resolution", "dataset", "parameter").unique().iter_rows())

    def the_exclusions_cost_it(param_key: tuple[str, str, str], dropped: DroppedForElevation) -> bool:
        """Whether the stations it lost are why the parameter has no answer."""
        # an interpolation answers from a single station standing near enough to the point, without
        # the four a hull wants around it, so losing such a station is the whole answer however
        # many farther ones were kept -- a different question from how many were lost, not a
        # smaller number of them. Strictly nearer, as `calculate_interpolation` takes its nearby
        # set: a station at exactly the distance is not one it would have answered from alone
        if nearby_station_distance is not None and dropped.nearest < nearby_station_distance:
            return True
        # minus the timestamp column the values are laid on
        kept = param_dict[param_key].values.width - 1 if param_key in param_dict else 0
        return kept < stations_needed

    emptied = sorted(
        param_key
        for param_key, dropped in dropped_for_elevation.items()
        if param_key not in answered and the_exclusions_cost_it(param_key, dropped)
    )
    if not emptied:
        return

    def said_of_too_few(param_keys: list[tuple[str, str, str]]) -> str:
        """Give the advice for too few stations, where each of the parameters has too few."""
        return _TOO_FEW_STATIONS if set(param_keys) <= set(too_few) else ""

    listing = ", ".join("/".join(param_key) for param_key in emptied)
    # a parameter that took not one station is the whole story: nothing to interpolate from and
    # nothing left to wonder about. Where it kept some, the count is all the evidence there is --
    # three kept and one lost may be four that would never have surrounded the point -- and
    # refusing on that takes a frame away from a caller over a reason that may not be theirs
    took_nothing = [param_key for param_key in emptied if param_key not in param_dict]
    if answered or not took_nothing:
        # only where something was answered is there a rest of the result to stand
        stands = "; the rest of the result stands" if answered else ""
        advice = said_of_too_few(emptied)
        warn_response(
            log,
            "elevation-unknown",
            f"leaving out the stations of unknown elevation leaves nothing that can answer {listing} "
            f"at {elevation} m{stands}{'.' if advice else ''}{advice}",
        )
        return
    # the ones that kept a station are the same loss under a weaker light, and the exception speaks
    # only for what is certain -- so they are said here rather than going unmentioned entirely
    kept_some = [param_key for param_key in emptied if param_key in param_dict]
    if kept_some:
        listing = ", ".join("/".join(param_key) for param_key in kept_some)
        warn_response(
            log,
            "elevation-unknown",
            f"leaving out the stations of unknown elevation leaves nothing that can answer {listing} at {elevation} m"
            f"{'.' + said_of_too_few(kept_some) if said_of_too_few(kept_some) else ''}",
        )
    listing = ", ".join("/".join(param_key) for param_key in took_nothing)
    msg = (
        f"leaving out the stations of unknown elevation leaves nothing that can answer {listing} at "
        f"{elevation} m. {_ASK_INSTEAD}{said_of_too_few(took_nothing)}"
    )
    raise NoStationsWithElevationError(msg)


def reduce_to_elevation(
    values: pl.Series,
    correction: HeightCorrection,
    station_elevation: float | None,
    target_elevation: float | None,
) -> pl.Series | None:
    """Bring a station's readings to the elevation they are being asked about.

    A quantity that falls with height -- air temperature at about 0.65 K per 100 m, a dew point at
    0.2 -- says something different at a valley station than at a summit one, and interpolating the
    two as they come fits that vertical difference as though it were horizontal. Around Garmisch
    the stations within 40 km span 630 m to 2956 m, which is 15 K of air temperature; even the flat
    country around Frankfurt spans 495 m, or 3.2 K.

    A pressure at station height falls by about 1 hPa per 8 m, so around Garmisch the stations read
    some 250 hPa apart on one and the same day. It does not fall by a rate but by the barometric formula,
    the pressure at one height being that at another times a factor. The factor is taken from the
    standard atmosphere (`standard_station_pressure`), which costs no reading of a temperature: left
    out one at a time, stations in Switzerland were met within 1.6 hPa on average in winter and 2.4
    in summer, where the temperature of the station would have met them within 1.0 and 0.8, and the
    pressures as they came within 60 hPa (GH-5153). Being a factor, it holds in every unit.

    The correction needs an elevation for the target, which the interpolation cannot supply itself: an
    elevation taken from the same linear interpolation cancels out of it exactly, leaving the result
    unchanged. So it is applied only when a caller says where the point is, and otherwise the
    readings are left as they came.

    A station whose own elevation is unknown cannot be placed against that target at all, and
    thirteen providers have such stations -- every one of FMI's, IPMA's and the Environment
    Agency's, and a scattering of ECCC's and met.no's. Letting its readings through uncorrected
    would put them at their own altitude while their neighbours are moved to the caller's, which
    is a worse answer than leaving the station out: hence `None`, meaning it has nothing to
    contribute to a question about this elevation.

    Args:
        values: the station's readings
        correction: the rate the quantity falls at, in the values' own unit per metre, `BAROMETRIC` for a
            pressure at station height, or None for a quantity that does not fall with height
        station_elevation: the elevation the station stands at, in metres
        target_elevation: the elevation asked about, in metres

    Returns:
        The readings as they would read at the target elevation, or None where the station cannot be
        placed against it

    """
    if target_elevation is None or not correction:
        return values
    if station_elevation is None or not can_answer_at_elevation(station_elevation, correction, target_elevation):
        return None
    if correction == BAROMETRIC:
        return values * (standard_station_pressure(target_elevation) / standard_station_pressure(station_elevation))
    return values - cast("float", correction) * (target_elevation - station_elevation)


def extract_station_values(
    param_data: _ParameterData,
    result_series_param: pl.Series,
    min_gain_of_value_pairs: float,
    num_additional_stations: int,
    *,
    valid_station_groups_exists: bool,
) -> bool:
    """Extract station values.

    Returns whether the station's column was taken. It is not, once the parameter has what it
    needs, and a caller counting the stations an answer draws on has to tell the two apart.
    """
    # Three rules:
    # 1. only add further stations if not a minimum of 4 stations is reached OR
    # 2. a gain of 10% of timestamps with at least 4 existing values over all stations is seen OR
    # 3. an additional stations_counter is below 3 (used if a station has really no or few values)
    cond1 = param_data.values.shape[1] < 5  # 5: dates plus 4 values
    cond2 = calculate_gain_of_value_pairs(param_data.values, result_series_param) >= min_gain_of_value_pairs
    cond3 = param_data.additional_station_counter < num_additional_stations
    if not valid_station_groups_exists or cond1 or cond2 or cond3:  # timestamps + 4 stations
        if not (cond1 or cond2):
            param_data.additional_station_counter += 1
        param_data.values = param_data.values.with_columns(result_series_param)
        return True
    param_data.finished = True
    return False


def calculate_gain_of_value_pairs(old_values: pl.DataFrame, new_values: pl.Series) -> float:
    """Calculate the gain of value pairs.

    The gain of value pairs is calculated by the following formula:

    number of value pairs with at least 4 values in old_values and new_values /
    number of value pairs with at least 4 values in old_values - 1

    """
    old_score = (
        old_values.select(pl.fold(acc=0, function=lambda acc, s: acc + s.is_not_null(), exprs=pl.all()) >= 5)
        .sum()
        .item()
    )  # 5: dates plus 4 values
    old_values = old_values.with_columns(pl.lit(new_values).alias(new_values.name))
    new_score = (
        old_values.select(pl.fold(acc=0, function=lambda acc, s: acc + s.is_not_null(), exprs=pl.all()) >= 5)
        .sum()
        .item()
    )  # 5: dates plus 4 values
    if old_score == 0:
        if new_score == 0:
            return 0.0
        return 1.0
    return new_score / old_score - 1.0
