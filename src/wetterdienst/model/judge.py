# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Every plausibility check, run by the values core in canonical units (GH-3676).

A reader decodes what its source writes as a code (``-999``, ``---``, a trace, a calm) and hands the numbers over in
the unit of its source. For a dataset a check applies to, the core then

1. makes the periods the reader read one series (``merge_duplicate_readings``, the first reading with a value winning);
2. cuts the frame of a grouped dataset to the parameters asked for and the ones a rule reads beside them (the air beside
   a road surface, the dew point beside a humidity: ``Plan.read_beside``), since a verdict on a parameter that is cut
   afterwards is never seen;
3. converts those parameters to the canonical unit of their unit type (``UnitConverter().targets``), without rounding,
   keeping the number as the source wrote it (and its text, where the provider hands it over) for the ``raw:`` token
   (``to_canonical``);
4. judges the long frame with the checks of ``Plausibility`` (``judge``), the bounds being the one table of
   ``plausibility_ranges`` and, beside it, the ones the caller set (``limits_in_canonical``), and the relations between
   parameters being evaluated across the parameters of one station and timestamp;
5. converts to the unit the caller wants, in one expression, rounding once (``to_requested``).

What stays with a provider is what only it knows, handed over as rules by ``TimeseriesValues._plausibility_rules``: the
stations without frost, the periods in which one sensor of one station did not work, the relation of a road surface to
the air of its minute at night.

Modes and tokens are those of ``Plausibility``: ``hard`` nulls the value (``floor`` sets it to 0) and writes
``rejected:<checks>,raw:<text>``, ``soft`` keeps it and writes ``suspect:<checks>``; several checks are joined with
``+`` in alphabetical order, and a value that a hard check nulls carries only the hard checks (a hard ``floor`` keeps
the value, so a soft verdict on it is written before ``rejected:floor``). On a forecast network
(the ``kind`` of its metadata) every check is soft but ``floor`` and ``limits``, whatever the request sets
(``Plausibility.for_forecast``).
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NamedTuple

import polars as pl

from wetterdienst.exceptions import InvalidParameterError
from wetterdienst.metadata.resolution import reading_step
from wetterdienst.model.limits import scope_of, search_for
from wetterdienst.model.persistence import (
    DECIMALS,
    FINE,
    HALF,
    MIN_CHANGES,
    MIN_ROWS,
    SHARE_TOLERANCE,
    STEP_BOUNDS,
    STEP_SHARE,
    WHOLE,
    RunRule,
    rule_for,
    shortest_run,
)
from wetterdienst.model.persistence import RULES as RUN_RULES
from wetterdienst.model.plausibility import CHECKS, REJECTED, SUSPECT, Plausibility
from wetterdienst.model.plausibility_ranges import bounds_for
from wetterdienst.model.quality_flags import RAW_TOKEN
from wetterdienst.model.rate_of_change import StepRule
from wetterdienst.model.rate_of_change import rule_for as step_rule_for
from wetterdienst.model.relations import DAYLIGHT_MARGIN, Relation, daylight_for, relations_for
from wetterdienst.model.source_flags import SourceCount, SourceFlags, flags_of
from wetterdienst.model.source_flags import hits as source_hits
from wetterdienst.model.sun import daylight_hours
from wetterdienst.model.unit import UnitConverter

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence

    from wetterdienst.model.metadata import DatasetModel, ParameterModel

_CONVERTER = UnitConverter()
_INF = math.inf
SOURCE = "__source"
_SOURCE = SOURCE
#: the column a provider hands the text of the source's value in, beside the value (the cell of a file, the number of a
#: source that the reader converts): the core writes it in the `raw:` token of a value it rejects
SOURCE_TEXT = "source_text"
_HIT = "__hit_"
_ELIGIBLE = "__eligible"

#: the station pressure that is also held to what the elevation of the station allows (check ``elevation``): in every
#: network, for every station of it that has an elevation
ELEVATION_PRESSURE = ("pressure_air_site", "pressure_air_site_mean", "pressure_air_site_min", "pressure_air_site_max")
#: the networks whose list writes 0.0 for a station of which it knows no elevation, so that 0.0 is no elevation there:
#: GHCN lists 54 hourly stations at 0.0 that stand between 150 and 4,329 m (CHM00052940 reads 500.2 to 998 hPa; the
#: daily list has BRM00083566, inland at about 827 m), and a pressure of the height they stand at is none for the sea
#: level the list puts them at (GH-3681). The 0.0 of the lists read is a coast (those of DWD, ECCC, IMGW and
#: Météo-France, read 2026-11-01, hold no station at 0.0 that stands higher than 75 m)
ELEVATION_ZERO_IS_UNKNOWN = frozenset({"noaa/ghcn"})
# the pressure of the standard atmosphere at sea level, in hPa, and what the barometric formula of it (the international
# standard atmosphere, valid in the troposphere) expects at a height (GH-3627). A station pressure further below it
# than `STATION_PRESSURE_LOW_SHARE` of it or further above it than `STATION_PRESSURE_HIGH_MARGIN` is no reading
# (GH-3681). The low end is the lowest pressure the WMO Archive lists at sea level, 870 hPa (Typhoon Tip, 1979-10-12),
# as a share of the standard atmosphere's 1013.25 hPa, so that it holds at every height: 143 hPa below at sea level,
# which keeps the 917.4 hPa of Hurricane Irma at St-Barthélemy (3 m, 2017-09-06, quality code 1). The high end is
# from the highest sea level pressures on record, 1,083.8 hPa (Agata, 261 m, 1968-12-31) and 1,089.1 hPa (Tosontsengel,
# 1,725 m, 2004-12-30), reduced to the station with the cold column of those days: 59 to 64 hPa over the standard
# atmosphere at Agata and 14 to 40 at Tosontsengel (a derivation of GH-3681), so 75 hPa leaves room above
STANDARD_SEA_LEVEL_PRESSURE = 1013.25
STATION_PRESSURE_LOW_SHARE = 870.0 / STANDARD_SEA_LEVEL_PRESSURE
STATION_PRESSURE_HIGH_MARGIN = 75.0
# the elevations the check is made for, in metres: a catalogue that gives another (a missing-value code, a typo) tells
# nothing, and the formula is the standard atmosphere's to 11 km
STATION_ELEVATIONS = (-500.0, 9000.0)
# how far below 0 a model's amount is round-off (check ``floor``), in the canonical unit of the quantity: a value from 0
# down to the tolerance is set to 0.0 (the number as written kept as ``raw:``), and one further below is no round-off,
# so it is no business of ``floor`` and the range judges it (a model that writes -15 m of snow depth has not rounded).
# Each is a little more than the largest round-off read, and well below anything a model could mean:
# - an amount of precipitation or of the water of new snow, 0.2 mm: ICON writes -0.02 mm for an hour now and then, to
#   -0.10 (`RR1`, 2769 of 459,732 values of one run; `RR3` to -0.04; GH-3263); MOSMIX has none read in MOSMIX-S and
#   -L of 2026-11-16 and -17 (`RR*c`, `RRS*c`), so the same amount is taken for them
# - a radiation sum, 0.01 MJ/m2 (1 J/cm2, 10 kJ/m2): ICON writes the night below 0, `Rad1h` to -0.77 J/cm2, `Rads3` to
#   -0.46 J/cm2 (GH-3263, GH-3676); MOSMIX's `Rad1h` has none read
# - a depth of snow, 10 cm: MOSMIX-SNOW writes the last of a melting snow as -0.01 and -0.02 m (`SnCv`, 20 of 11,760
#   values in the 49 runs of 2026-11-15 to 2026-11-17, at Z901 and Z934; GH-4182) and, in the run of 2026-11-18, -0.07 m
#   (the largest read; it failed the remote test on every leg of run 44328178708, GH-4237); the new snow has none read,
#   and is written on the same grid of 0.01 m. 10 cm is the maintainer's choice (GH-4237): the largest round-off read
#   with a margin, and the same as the -10 cm that the range allows the snow depth of a station. A depth that is not
#   floored is judged by the range, whose low end for a floored parameter is 0 whatever the table says (see `_bounds`),
#   so a value below -10 cm passes as it was written and is flagged. It is for a forecast only (`dwd/mosmix`; no
#   observation network has a snow floor), and the four sums of new snow (`snow_depth_new_last_3h` to `_24h`) share
#   the one constant
# - a duration of sunshine or of precipitation, 0.02 h (72 s): none read negative (MOSMIX-S and -L of 2026-11-16 and
#   -17); the files write them in whole seconds
_AMOUNT_MM = 0.2
_RADIATION_MJ_M2 = 0.01
_SNOW_CM = 10.0
_DURATION_H = 0.02
#: the amounts a model writes a little below zero (check ``floor``), by network, with how far below 0 that is round-off
FLOORS: dict[str, dict[str, float]] = {
    "dwd/dmo": {
        "precipitation_amount_last_1h": _AMOUNT_MM,
        "precipitation_amount_last_3h": _AMOUNT_MM,
        "radiation_global": _RADIATION_MJ_M2,
        "radiation_short_wave_net_last_3h": _RADIATION_MJ_M2,
    },
    # the other amounts of MOSMIX that cannot be negative by definition are named beside the snow depth, so that the
    # same round-off in one of them is the same answer (GH-4182). The percentages (`RSunD` to -10, `N05` to -8, `wwS`)
    # and the wind `FF` (-0.51 m/s) that MOSMIX-L writes below 0 are no round-off: they are held to the range of their
    # parameter, as every value is. `E_DD` is a signed error, which has no bound (`error_absolute_` of the table)
    "dwd/mosmix": {
        "precipitation_amount_liquid_significant_weather_last_1h": _AMOUNT_MM,
        "precipitation_amount_significant_weather_last_1h": _AMOUNT_MM,
        "precipitation_amount_significant_weather_last_3h": _AMOUNT_MM,
        "precipitation_amount_significant_weather_last_6h": _AMOUNT_MM,
        "precipitation_amount_significant_weather_last_12h": _AMOUNT_MM,
        "precipitation_amount_significant_weather_last_24h": _AMOUNT_MM,
        "precipitation_duration": _DURATION_H,
        "radiation_global": _RADIATION_MJ_M2,
        "snow_depth": _SNOW_CM,
        "snow_depth_new_last_3h": _SNOW_CM,
        "snow_depth_new_last_6h": _SNOW_CM,
        "snow_depth_new_last_12h": _SNOW_CM,
        "snow_depth_new_last_24h": _SNOW_CM,
        "sunshine_duration": _DURATION_H,
        "sunshine_duration_last_3h": _DURATION_H,
        "sunshine_duration_yesterday": _DURATION_H,
        "water_equivalent_snow_depth_new_last_1h": _AMOUNT_MM,
        "water_equivalent_snow_depth_new_last_3h": _AMOUNT_MM,
    },
}
#: a sensor that holds one value for as long as the weather cannot is a sensor that has stopped (check ``stuck``): for
#: every observation network, the quantities and resolutions of ``model/persistence.py`` (GH-3681), whose limits are
#: each a source's: the number of consecutive readings of one value that makes a run, by the reporting step of the
#: series (tenths, halves, wholes). The run is judged in the series the core is handed, the periods of the archive
#: merged (the historical file first), so a station whose historical file is constant and whose recent one is not is
#: flagged for the stretch that is. The barometer of ``dwd/observation`` (72 hourly readings, 5 days, 36 at 10
#: minutes of a station pressure, GH-2699) is the pressure rule of that table, with the same limits

#: a sensor that did not move for hours (check ``stuck``), by network: the quantities, and the one whose reading of the
#: same minute tells whether melting ice can hold a road surface at its melting point (GH-1917)
RUNS: dict[str, tuple[tuple[str, ...], str]] = {
    "dwd/road": (("temperature_air", "temperature_dew_point", "temperature_surface"), "temperature_air"),
}
#: a quantity that rests at zero and whose run of one value *above* zero is a gauge that does not work (check
#: ``stuck``, GH-3771), by network: every dry quarter hour of a precipitation intensity is 0, so a run of zeros is no
#: fault, but rain does not hold one intensity for hours. Read 2026-11-03: of 520 road stations, the longest run of one
#: non-zero intensity was 13 readings (3 h 15 min, the lowest step of 0.36 mm/h); 55 stations hold one value (21.6 or
#: 20.16 mm/h) in every reading they write in 48 hours (192 for most). The 10-minute precipitation of 148 stations of
#: DWD observation, the intensity of its interval in another unit, has no run of one non-zero amount beyond 10 readings
#: (100 minutes) in 400 days, though it steps in 0.06 mm/h and the road gauge in 0.36: a drizzle at that step for six
#: hours is not seen yet, and would be flagged (soft by default). The amount of the road stations is not held to this:
#: that of its group ``C`` repeats one non-zero value for up to 57 readings beside an intensity of 0 (it grows by
#: tenths over hours, so it is no interval sum). Judged with the run of ``RUNS`` (24 readings, six hours), a gap
#: ending it as it does there
RUNS_FROM_ZERO: dict[str, tuple[str, ...]] = {
    "dwd/road": ("precipitation_intensity",),
}
# a working sensor's longest run of one value over a day was 14 readings for the air temperature, 17 for the dew point
# and 9 for the road surface (about 700 stations each); a broken one holds it for 86 to 96 of the day's 96. 24 readings
# (six hours) sit between, over a span of 23 intervals of the quarter hour; a gap above four times the station's usual
# interval ends a run; a road surface at its melting point beside an air within ten degrees of freezing is ice melting
RUN_READINGS = 24
RUN_MIN_SPAN = dt.timedelta(minutes=15) * (RUN_READINGS - 1)
RUN_GAP_FACTOR = 4
MELTING_PLATEAU = 0.05
MELTING_BRINE_DEPRESSION = 10.0
MELTING_AIR_MARGIN = 10.0


def standard_station_pressure(elevation: float) -> float:
    """Give the pressure in hPa that the barometric formula of the standard atmosphere expects at an elevation in m."""
    return STANDARD_SEA_LEVEL_PRESSURE * (1.0 - 2.25577e-5 * elevation) ** 5.25588


def station_pressure_bounds(elevation: float | None) -> tuple[float, float] | None:
    """Give the pressure in hPa a station at an elevation may read: the standard atmosphere there, less and more.

    The world-wide bounds of a pressure at the station (300 to 1100 hPa) are too wide to find a reading of another
    height (968.6 hPa at the Zugspitze, 2,956 m, where 705 hPa are expected) or one mistyped by a digit above the
    standard atmosphere of the station (a P0 of 1093.3 hPa at 48 m). The low end is the lowest pressure on record at sea
    level as a share of the standard atmosphere (870/1013.25), which lets the deepest storms through: Irma read 917.4
    hPa at 3 m, 95.5 hPa below the standard atmosphere there, and Typhoon Tip 143 hPa below it at sea level. A reading
    mistyped by a digit to a pressure in between (909.5 hPa at 48 m) is for the checks of a step in a series to find.

    Returns:
        The bounds, or ``None`` where the station has no elevation or one outside -500 to 9000 m.

    """
    if elevation is None or not STATION_ELEVATIONS[0] <= elevation <= STATION_ELEVATIONS[1]:
        return None
    expected = standard_station_pressure(elevation)
    return expected * STATION_PRESSURE_LOW_SHARE, expected + STATION_PRESSURE_HIGH_MARGIN


@dataclass(frozen=True)
class Bound:
    """A range for some parameters of the station in hand only: the stations without frost have no air below 0 °C.

    It narrows the bounds of the table (the check ``range``); the quantities are named, or all of a unit type.
    """

    low: float = -_INF
    high: float = _INF
    unit_type: str | None = None
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Beside:
    """A reading that the reading of another parameter at the same timestamp contradicts (the check ``consistency``).

    ``when`` is given the value of ``target`` and the value of ``partner`` of the same timestamp, in canonical units,
    and says whether the target is no reading; it may read any column of the frame (``pl.col("timestamp")``). Where the
    partner is missing the check stands aside. ``partner_plausible``: the partner counts only where it passed the range
    check; ``partner_usable``: a further condition on the partner's rows (``value``, ``quality_flags``).
    """

    target: str
    partner: str
    when: Callable[[pl.Expr, pl.Expr], pl.Expr]
    partner_plausible: bool = False
    partner_usable: Callable[[], pl.Expr] | None = None


@dataclass(frozen=True)
class StuckPeriod:
    """A sensor of the station in hand that did not work over a span of days (the check ``stuck``)."""

    parameter: str
    first: dt.date
    last: dt.date


Rule = Bound | Beside | StuckPeriod


class Conversion(NamedTuple):
    """How a parameter of a dataset is converted: its canonical name, unit and unit type."""

    name: str
    unit: str
    unit_type: str
    canonical: str
    to_canonical: Callable[[pl.Expr], pl.Expr] | None


@dataclass(frozen=True)
class Plan:
    """What the checks hold a dataset to, whatever the station: built once per network and dataset."""

    network: str
    parameters: dict[str, Conversion]
    ranges: dict[str, tuple[float, float]]
    #: the network is a forecast (its metadata ``kind``): its checks are soft whatever the request sets, but two
    forecast: bool = False
    pressure: tuple[str, ...] = ()
    #: the amounts a model writes a little below 0 (as the source names them), with how far below 0 is round-off
    floors: dict[str, float] = field(default_factory=dict)
    #: the parameters (as the source names them) a run of one value is judged for, with their rule
    #: (`model/persistence.py`)
    persistence: tuple[tuple[str, RunRule], ...] = ()
    #: the time between two readings that ends a run of one value: four times the interval of the resolution
    persistence_gap: dt.timedelta | None = None
    runs: tuple[tuple[str, ...], str | None] = ((), None)
    by_name: dict[str, str] = field(default_factory=dict)
    #: the codes of the source's own quality flag that mark a value as erroneous or doubtful (check ``source``)
    source: tuple[SourceFlags | SourceCount, ...] = ()
    #: the quantities of which a run of one value above zero is a sensor that does not work (check ``stuck``)
    runs_from_zero: tuple[str, ...] = ()
    #: the parameters (as the source names them) a jump between consecutive readings is judged for, with their limits
    #: (`model/rate_of_change.py`, check ``step``)
    steps: tuple[tuple[str, StepRule], ...] = ()
    #: the time between two consecutive readings of the resolution: a pair of readings further apart is not judged
    step_interval: dt.timedelta | None = None
    #: the pairs of parameters (as the source names them) of one file that are held to each other
    #: (`model/relations.py`, check ``relations``): ``high`` is not below ``low``, less the tolerance
    relations: tuple[Relation, ...] = ()
    #: the sunshine durations (as the source names them) that are held to the day length at the station's position
    daylight: tuple[str, ...] = ()

    def read_beside(self, rules: Sequence[Rule], asked: Collection[str] = ()) -> set[str]:
        """Name the parameters (as the source does) that the checks read beside the ones asked for.

        The neighbour of a rule (`Beside`: the air beside a road surface, the dew point beside a humidity), the air of
        the road's run rule, which tells whether melting ice holds a surface at its melting point, and the partners of
        a relation that holds a parameter asked for (a request for the daily maximum reads the mean and the minimum, one
        for the absolute humidity reads nothing): ``asked`` are the parameters, as the source names them.
        """
        names = {
            self.by_name[rule.partner] for rule in rules if isinstance(rule, Beside) and rule.partner in self.by_name
        }
        # both of a pair are judged, so a pair is read whole whichever of its two was asked for; a pair none of whose
        # parameters was asked for is not read
        for relation in self.relations:
            members = {name for name in (relation.high, relation.low, relation.via) if name is not None}
            if members & set(asked):
                names |= members
        if self.runs[1] is not None:
            names.add(self.runs[1])
        return names

    @property
    def relational(self) -> bool:
        """Tell whether the check ``relations`` applies to the dataset: a pair of one file, or a sunshine duration."""
        return bool(self.relations or self.daylight)

    @property
    def judges(self) -> bool:
        """Tell whether any check applies to every station of the dataset."""
        return bool(
            self.ranges
            or self.pressure
            or self.floors
            or self.persistence
            or self.runs[0]
            or self.runs_from_zero
            or self.source
            or self.steps
            or self.relational
        )


_PLANS: dict[tuple[int, str], tuple[DatasetModel, Plan]] = {}


def plan_for(network: str, dataset: DatasetModel) -> Plan:
    """Give the plan of a network's dataset, built on first use (and kept for as long as the dataset lives)."""
    key = (id(dataset), network)
    cached = _PLANS.get(key)
    if cached is None or cached[0] is not dataset:
        cached = _PLANS[key] = (dataset, _build_plan(network, dataset))
    return cached[1]


def _kind_of(network: str) -> str | None:
    """Give the ``kind`` the metadata of a network declares (what ``coverage`` reports), None for an unknown one."""
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415
    from wetterdienst.exceptions import ApiNotFoundError  # noqa: PLC0415

    provider, _, name = network.partition("/")
    try:
        return Wetterdienst.resolve(provider, name).metadata.kind
    except ApiNotFoundError:
        return None


def _build_plan(network: str, dataset: DatasetModel) -> Plan:
    resolution = dataset.resolution.name
    parameters: dict[str, Conversion] = {}
    by_name: dict[str, str] = {}
    ranges: dict[str, tuple[float, float]] = {}
    for parameter in dataset:
        unit_type = parameter.unit_type
        canonical = _CONVERTER.targets[unit_type].name
        to = None if parameter.unit == canonical else _CONVERTER.lambda_between(parameter.unit, canonical)
        parameters[parameter.name_original] = Conversion(parameter.name, parameter.unit, unit_type, canonical, to)
        by_name.setdefault(parameter.name, parameter.name_original)
        bounds = bounds_for(parameter.name, resolution, unit_type)
        if bounds is not None:
            ranges[parameter.name_original] = tuple(bounds)
    original = by_name
    pressure = tuple(original[name] for name in ELEVATION_PRESSURE if name in original)
    floors = {original[name]: tolerance for name, tolerance in FLOORS.get(network, {}).items() if name in original}
    kind = _kind_of(network)
    # a run of one value is a sensor that does not work: judged in a reading, not in a forecast of a model or in what is
    # derived from readings
    persistence = (
        tuple(
            (parameter.name_original, rule)
            for parameter in dataset
            if (rule := rule_for(parameter.name, resolution)) is not None
        )
        if kind == "observation"
        else ()
    )
    step = reading_step(dataset.resolution.value)
    persistence_gap = step * RUN_GAP_FACTOR if persistence and step is not None else None
    runs: tuple[tuple[str, ...], str | None] = ((), None)
    if network in RUNS:
        names, air = RUNS[network]
        if all(name in original for name in names):
            runs = (tuple(original[name] for name in names), original[air])
    runs_from_zero = tuple(original[name] for name in RUNS_FROM_ZERO.get(network, ()) if name in original)
    # a jump between readings is a mistake in a reading: judged in a reading, not in a forecast or in what is derived
    steps = (
        tuple(
            (parameter.name_original, rule)
            for parameter in dataset
            if (rule := step_rule_for(parameter.name, resolution)) is not None
        )
        if kind == "observation"
        else ()
    )
    # two readings of one row that contradict each other are judged in readings of a file, and only for the parameters
    # that one file holds: a dataset that is collected a parameter at a time has no partner to judge against
    relations: tuple[Relation, ...] = ()
    daylight: tuple[str, ...] = ()
    if kind == "observation" and dataset.grouped:
        named = frozenset(by_name)
        relations = tuple(
            relation._replace(
                high=by_name[relation.high],
                low=by_name[relation.low],
                via=None if relation.via is None else by_name[relation.via],
            )
            for relation in relations_for(named, resolution, network)
        )
        daylight = tuple(by_name[name] for name in daylight_for(named, resolution))
    source = flags_of(network, f"{resolution}/{dataset.name}")
    return Plan(
        network,
        parameters,
        ranges,
        kind == "forecast",
        pressure,
        floors,
        persistence,
        persistence_gap,
        runs,
        by_name,
        source,
        runs_from_zero,
        steps,
        step if steps else None,
        relations,
        daylight,
    )


def to_canonical(plan: Plan) -> pl.Expr | None:
    """Give the expression that converts the ``value`` of every parameter to its canonical unit, no rounding.

    ``None`` where no parameter of the dataset needs a conversion. A name the dataset does not declare is left as it is.
    """
    groups: dict[tuple[str, str], tuple[Callable[[pl.Expr], pl.Expr], list[str]]] = {}
    for name, conversion in plan.parameters.items():
        if conversion.to_canonical is not None:
            groups.setdefault((conversion.unit, conversion.canonical), (conversion.to_canonical, []))[1].append(name)
    if not groups:
        return None
    value = pl.col("value")
    # the groups name different parameters, so each is a branch that is null where it does not apply
    branches = [pl.when(pl.col("parameter").is_in(names)).then(convert(value)) for convert, names in groups.values()]
    return pl.coalesce(*branches, value)


def to_requested(plan: Plan, requested: Mapping[str, str], converter: UnitConverter, *, canonical: bool) -> pl.Expr:
    """Give the expression that converts the ``value`` of the parameters asked for to the unit asked for, in one.

    From the canonical unit of the judged frame (``canonical``) or from the unit of the source, whichever the frame is
    in. Rounded once, to as many decimals as the target unit needs to keep the reading's precision
    (``UnitConverter.decimals``), whatever the unit it came from.

    ``requested`` maps each name the frame has to the parameter of the dataset that declares it (they differ in casing
    where a provider wrote a name in another one).
    """
    groups: dict[tuple[str, str, int], tuple[Callable[[pl.Expr], pl.Expr], list[str]]] = {}
    for name, declared in requested.items():
        conversion = plan.parameters[declared]
        target = converter.targets[conversion.unit_type].name
        places = converter.decimals(conversion.unit, target)
        source = conversion.canonical if canonical else conversion.unit
        groups.setdefault((source, target, places), (converter.lambda_between(source, target), []))[1].append(name)
    value = pl.col("value")
    if len(groups) == 1:
        (convert, _), places = next(iter(groups.values())), next(iter(groups))[2]
        return convert(value).round(places).alias("value")
    branches = [
        pl.when(pl.col("parameter").is_in(names)).then(convert(value).round(places))
        for (_, _, places), (convert, names) in groups.items()
    ]
    return pl.coalesce(*branches, value).alias("value")


def _keys_in_effect(
    parameters: Iterable[ParameterModel], limits: Mapping[str, tuple[float | None, float | None]]
) -> Iterator[tuple[ParameterModel, str]]:
    """Give each parameter that a key of `value_limits` bounds, with the key that does.

    Of the keys that name a parameter's dataset the one that names the fewest parameters wins (`scope_of`), of two as
    wide the one that sorts first, whatever the order of the keys. Where none does, its canonical name counts.
    """
    by_name: dict[str, str] = {}
    by_dataset = []
    for key in limits:
        search = search_for(key)
        if search is None:
            by_name[key.strip().lower()] = key
        else:
            by_dataset.append((scope_of(key), key, search))
    for parameter in parameters:
        named = [(scope, key) for scope, key, search in by_dataset if search.matches(parameter)]
        found = min(named)[1] if named else by_name.get(parameter.name)
        if found is not None:
            yield parameter, found


def limits_in_effect(
    parameters: Iterable[ParameterModel], limits: Mapping[str, tuple[float | None, float | None]]
) -> dict[str, list[float | None]]:
    """Give the entries of `value_limits` that bound one of these parameters, as the report of a request names them."""
    used = {key for _, key in _keys_in_effect(parameters, limits)}
    return {key: list(pair) for key, pair in limits.items() if key in used}


def limits_in_canonical(
    plan: Plan,
    dataset: DatasetModel,
    limits: Mapping[str, tuple[float | None, float | None]],
    converter: UnitConverter,
    *,
    convert_units: bool,
) -> dict[str, tuple[float, float]]:
    """Give the bounds the caller set for the parameters of a dataset, in canonical units, by the source's own name.

    ``limits`` is ``Options.value_limits``: a bound is in the unit of the values the request returns, which is the unit
    ``converter`` has as the target of the parameter's unit type (``unit_targets``), or the unit of the source where
    ``convert_units`` is off. A key that names a dataset's parameter (``resolution/dataset/parameter``) beats a
    canonical name for the parameters it names, whole: the bounds of the two are not combined. A parameter no key names
    is left out, and so is a dataset none names, for which the result is empty.

    An end that is ``None`` is no bound (``-inf`` or ``inf``). A converted bound is widened by a part in a billion
    (``_room``), so that a reading on a bound stays whatever unit the bound is in: 318.15 K is 45.00000000000003 °C as a
    bound, and 0.7 % is 0.007000000000000001 beside a reading of 0.007.

    Raises:
        InvalidParameterError: A bound that is no value of its unit (a negative Beaufort number as m/s).

    """
    if not limits:
        return {}
    found: dict[str, tuple[float, float]] = {}
    for parameter, key in _keys_in_effect(dataset, limits):
        pair = limits[key]
        conversion = plan.parameters[parameter.name_original]
        returned = converter.targets[conversion.unit_type].name if convert_units else conversion.unit
        convert = converter.lambda_between(returned, conversion.canonical)
        low, high = (
            _canonical_bound(bound, convert, returned, parameter.name, end)
            for bound, end in zip(pair, (-_INF, _INF), strict=True)
        )
        low, high = min(low, high), max(low, high)
        # a reading on a bound stays: the reading is converted with the same arithmetic as the bound, which differs from
        # it in the last digits (0.7 % is 0.007 and the bound 0.7 % is 0.007000000000000001), so the bound gets the room
        found[parameter.name_original] = (low - _room(low), high + _room(high))
    return found


def _canonical_bound(bound: float | None, convert: Callable[[float], float], unit: str, name: str, end: float) -> float:
    """Convert one end of a pair to the canonical unit; ``end`` (infinity) stands for the end that is not set."""
    if bound is None:
        return end
    try:
        return float(convert(bound))
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        msg = f"the limit {bound:g} of {name} is no value of {unit}, the unit of its values"
        raise InvalidParameterError(msg) from None


def _room(bound: float) -> float:
    """Give the margin a converted bound is widened by: a part in a billion, the noise of a conversion."""
    return 0.0 if math.isinf(bound) else 1e-9 * max(1.0, abs(bound))


def judge(
    df: pl.DataFrame,
    plan: Plan,
    modes: Plausibility,
    *,
    rules: Sequence[Rule] = (),
    elevation: float | None = None,
    limits: Mapping[str, tuple[float, float]] | None = None,
    position: tuple[float, float] | None = None,
) -> pl.DataFrame:
    """Judge a long frame in canonical units, with ``__source`` beside ``value``, and write the verdicts.

    ``limits`` are the bounds the caller set, by the source's own name of the parameter (``limits_in_canonical``),
    judged beside the ranges as the check ``limits``. ``position`` is the latitude and the longitude of the station, for
    the day length that bounds a sunshine duration (check ``relations``); none, and that relation stands aside.

    Returns the frame with ``value`` and ``quality_flags`` as the modes say, and ``__source``, the number the source
    wrote, set where a hard check mapped the value (null, or 0 for a floor), for a caller that does not convert units.
    A reading that carries a ``raw:`` token already is a code of the source, which decides first, and is not judged.
    """
    if plan.forecast:
        modes = modes.for_forecast()
    roundoff = _roundoff(plan)
    bounds = _bounds(plan, rules)
    outside = _beyond(pl.col("value"), bounds) & ~roundoff if bounds else None
    # the order is that of the dependencies: the checks of a reading by itself, then those of its series, which read
    # `outside`, then `relations` and `step`, which take no reading an earlier check found bad
    by_row = _row_checks(plan, modes, outside, roundoff, rules=rules, elevation=elevation, limits=limits)
    by_series = _series_checks(df, plan, modes, outside, rules)
    _add_neighbour_checks(df, plan, by_row, by_series, position=position, elevation=elevation)
    frame = _mark_hits(df, by_row, by_series)
    return df if frame is None else _write_verdicts(df, frame, modes)


def _roundoff(plan: Plan) -> pl.Expr:
    """Tell the amounts a model writes a little below 0 that are round-off, which the check ``floor`` maps to 0."""
    if not plan.floors:
        return pl.lit(value=False)
    parameter = pl.col("parameter")
    value = pl.col("value")
    return (
        parameter.is_in(list(plan.floors))
        & (value < 0.0)
        & (value >= -parameter.replace_strict(plan.floors, default=0.0, return_dtype=pl.Float64))
    )


def _bounds(plan: Plan, rules: Sequence[Rule]) -> dict[str, tuple[float, float]]:
    """Give the range of each parameter for the station in hand: the table's, narrowed by the floors and the rules."""
    bounds = dict(plan.ranges)
    # an amount a model writes a little below 0 is round-off down to its tolerance, which `floor` maps to 0 and the
    # range stands aside for (GH-3681); one further below is no round-off and is the range's, whose low end for such an
    # amount is the 0 it cannot go below, whatever the table says of a reading (the snow depth of a station may be
    # -10 cm there)
    for name in plan.floors:
        bounds[name] = (0.0, bounds[name][1] if name in bounds else _INF)
    for rule in rules:
        if isinstance(rule, Bound):
            names = [
                name
                for name, conversion in plan.parameters.items()
                if conversion.name in rule.names or conversion.unit_type == rule.unit_type
            ]
            for name in names:
                low, high = bounds.get(name, (-_INF, _INF))
                bounds[name] = (max(low, rule.low), min(high, rule.high))
    return bounds


def _beyond(value: pl.Expr, bounds: Mapping[str, tuple[float, float]]) -> pl.Expr:
    """Tell the values outside the bounds of their parameter; a parameter without bounds has none."""
    parameter = pl.col("parameter")
    low = parameter.replace_strict({n: b[0] for n, b in bounds.items()}, default=-_INF, return_dtype=pl.Float64)
    high = parameter.replace_strict({n: b[1] for n, b in bounds.items()}, default=_INF, return_dtype=pl.Float64)
    return (value < low) | (value > high)


def _row_checks(
    plan: Plan,
    modes: Plausibility,
    outside: pl.Expr | None,
    roundoff: pl.Expr,
    *,
    rules: Sequence[Rule],
    elevation: float | None,
    limits: Mapping[str, tuple[float, float]] | None,
) -> dict[str, list[pl.Expr]]:
    """Give the checks that a reading decides by itself, as expressions over the frame, by the name of the check."""
    parameter = pl.col("parameter")
    value = pl.col("value")
    checks: dict[str, list[pl.Expr]] = defaultdict(list)
    if outside is not None:
        checks["range"].append(outside)
    if limits:
        # the bounds the caller set: a check of its own, so that a value outside these and the ranges is told by both.
        # A value the hard floor maps to the floor is judged as the floor (0.0), the value the answer holds: the
        # bound of a rain at 0 does not take the model's -0.02 mm, which `floor` has made 0, away again
        floored = value
        if modes.mode("floor") == "hard":
            floored = pl.when(roundoff).then(pl.lit(0.0)).otherwise(value)
        checks["limits"].append(_beyond(floored, limits))
    if plan.pressure and elevation is not None and not (elevation == 0.0 and plan.network in ELEVATION_ZERO_IS_UNKNOWN):
        allowed = station_pressure_bounds(elevation)
        if allowed is not None:
            no_pressure = parameter.is_in(plan.pressure) & ((value < allowed[0]) | (value > allowed[1]))
            checks["elevation"].append(no_pressure)
    if plan.floors:
        checks["floor"].append(roundoff)
    for rule in rules:
        if isinstance(rule, StuckPeriod) and rule.parameter in plan.by_name:
            stamp = pl.col("timestamp")
            first = dt.datetime.combine(rule.first, dt.time(), tzinfo=dt.UTC)
            end = dt.datetime.combine(rule.last + dt.timedelta(days=1), dt.time(), tzinfo=dt.UTC)
            checks["stuck"].append(parameter.eq(plan.by_name[rule.parameter]) & (stamp >= first) & (stamp < end))
    return checks


def _series_checks(
    df: pl.DataFrame, plan: Plan, modes: Plausibility, outside: pl.Expr | None, rules: Sequence[Rule]
) -> dict[str, list[pl.Series]]:
    """Give the checks that are made on the frame at once, as a mark for each row, by the name of the check."""
    checks: dict[str, list[pl.Series]] = defaultdict(list)
    if plan.source:
        # the verdict of the source itself, read in the flag it returned the value with (`model/source_flags.py`)
        erroneous, suspect = source_hits(df, plan.source, plan.by_name)
        if modes.mode("source") == "hard":
            # only the code the source words as erroneous is rejected; the milder level of a source that has two stays
            # flagged, as `source` flags it in the soft mode
            checks["source"].append(erroneous)
            checks[SOURCE_SUSPECT].append(suspect & ~erroneous)
        else:
            checks["source"].append(erroneous | suspect)
    if plan.persistence:
        checks["stuck"].append(_persistent_runs(df, plan))
    if plan.runs[0] or plan.runs_from_zero:
        checks["stuck"].append(_stuck_runs(df, plan))
    for rule in rules:
        if isinstance(rule, Beside) and rule.target in plan.by_name and rule.partner in plan.by_name:
            checks["consistency"].append(_beside(df, plan, rule, outside))
    return checks


def _add_neighbour_checks(
    df: pl.DataFrame,
    plan: Plan,
    by_row: Mapping[str, list[pl.Expr]],
    by_series: dict[str, list[pl.Series]],
    *,
    position: tuple[float, float] | None,
    elevation: float | None,
) -> None:
    """Add ``relations`` and ``step``, which hold a reading to others, to the checks made on the frame."""
    elsewhere = [expr for items in by_row.values() for expr in items]
    if plan.relations or plan.daylight:
        # after the checks that say a reading is bad, which are no partner of a relation, and before `step`, which
        # leaves a reading a relation flagged out of its neighbours
        found = [s for items in by_series.values() for s in items]
        by_series["relations"] = [
            _related(df, plan, position=position, elevation=elevation, elsewhere=elsewhere, found=found)
        ]
    if plan.steps:
        # last: a reading any other check found bad, soft or hard, is no neighbour of a jump (`_jumps`)
        found = [s for items in by_series.values() for s in items]
        by_series["step"] = [_jumps(df, plan, elsewhere, found)]


def _mark_hits(
    df: pl.DataFrame, by_row: Mapping[str, list[pl.Expr]], by_series: Mapping[str, list[pl.Series]]
) -> pl.DataFrame | None:
    """Give the frame with a column ``__hit_<check>`` for each check that was made, None where none was."""
    if not by_row and not by_series:
        return None
    columns = {check: pl.any_horizontal(*items) for check, items in by_row.items()}
    frame = df.with_columns(*(expr.alias(_HIT + check) for check, expr in columns.items()))
    for check, items in by_series.items():
        hits = _any_of(items).alias(_HIT + check)
        frame = (
            frame.with_columns(pl.col(_HIT + check).fill_null(value=False) | hits)
            if check in columns
            else frame.with_columns(hits)
        )
    return frame


def _write_verdicts(df: pl.DataFrame, frame: pl.DataFrame, modes: Plausibility) -> pl.DataFrame:
    """Write what the checks marked in ``frame`` into the value, the flags and the source of ``df``."""
    names = [_HIT + check for check in sorted((*CHECKS, SOURCE_SUSPECT)) if _HIT + check in frame.columns]
    counts = frame.select(pl.col(name).fill_null(value=False).any() for name in names).row(0)
    fired = [name for name, any_hit in zip(names, counts, strict=True) if any_hit]
    if not fired:
        return df
    # a value that carries the text of a code is judged by nobody: the code decided first
    eligible = pl.col("value").is_not_null() & ~pl.col("quality_flags").str.contains(RAW_TOKEN).fill_null(value=False)
    frame = frame.with_columns(eligible.alias(_ELIGIBLE)).with_columns(
        (pl.col(name).fill_null(value=False) & pl.col(_ELIGIBLE)).alias(name) for name in fired
    )
    # the verdicts are written for the rows that have one, which are few: the rest of the frame is not touched
    rows = frame.select(pl.any_horizontal(fired).alias("any")).get_column("any").arg_true()
    if rows.is_empty():
        return df
    judged = _verdicts(frame[rows], [name.removeprefix(_HIT) for name in fired], modes)
    return df.with_columns(
        df.get_column("value").scatter(rows, judged.get_column("value")),
        df.get_column("quality_flags").scatter(rows, judged.get_column("quality_flags")),
        df.get_column(_SOURCE).scatter(rows, judged.get_column(_SOURCE)),
    )


#: the verdict of ``source`` on the milder level of a source that has two, which is flagged whatever the mode is: it
#: is judged as a check of its own that is always soft, and written under the name of ``source``
SOURCE_SUSPECT = "source_suspect"
_TOKEN_NAME = {SOURCE_SUSPECT: "source"}


def _mode_of(modes: Plausibility, check: str) -> str:
    """Give the mode a check is written in: ``soft`` for the milder level of ``source``, else the mode of the check."""
    return "soft" if check == SOURCE_SUSPECT else modes.mode(check)


def _verdicts(rows: pl.DataFrame, checks: list[str], modes: Plausibility) -> pl.DataFrame:
    """Write the verdicts of the checks that fired on the rows that have one: the value, the flags and the source.

    ``rows`` carries a boolean column ``__hit_<check>`` for each check, true only where the check judged the reading.
    """
    value = pl.col("value")
    hard = [check for check in checks if _mode_of(modes, check) == "hard"]
    soft = [check for check in checks if _mode_of(modes, check) == "soft"]
    hit = {check: pl.col(_HIT + check) for check in checks}
    # the text the source wrote where the provider gave it, else the number as short as it goes (`4021.0` as `4021`)
    short = pl.col(_SOURCE).cast(pl.String).str.replace(r"\.0$", "")
    if SOURCE_TEXT in rows.columns:
        text = pl.col(SOURCE_TEXT).str.strip_chars().replace("", None)
        written = pl.coalesce(text.str.replace_all(",", ";"), short)
    else:
        written = short
    nulled = [hit[c] for c in hard if c != "floor"]
    tokens = []
    hard_token = None
    soft_token = None
    if hard:
        hard_names = pl.concat_str(
            [pl.when(hit[c]).then(pl.lit(_TOKEN_NAME.get(c, c))) for c in hard], separator="+", ignore_nulls=True
        )
        hard_token = pl.when(pl.any_horizontal(hit[c] for c in hard)).then(
            pl.concat_str(pl.lit(f"{REJECTED}:"), hard_names, pl.lit(",raw:"), written)
        )
        tokens.append(hard_token)
    if soft:
        soft_names = pl.concat_str(
            [pl.when(hit[c]).then(pl.lit(_TOKEN_NAME.get(c, c))) for c in soft], separator="+", ignore_nulls=True
        )
        soft_token = pl.when(pl.any_horizontal(hit[c] for c in soft)).then(
            pl.concat_str(pl.lit(f"{SUSPECT}:"), soft_names)
        )
        tokens.append(soft_token)
    if hard_token is not None and soft_token is not None and "floor" in hard:
        # a hard floor does not null the value (it is 0.0 and stays), so a soft check that found it is still told:
        # `suspect:limits,rejected:floor,raw:-0.02`; where a hard check nulls the value it is the hard verdict alone
        nulling = pl.any_horizontal(nulled) if nulled else pl.lit(value=False)
        kept = pl.when(pl.any_horizontal(hit[c] for c in soft) & ~nulling).then(soft_token)
        both = pl.concat_str([kept, hard_token], separator=",", ignore_nulls=True).replace("", None)
        tokens = [both, soft_token]
    floored = hit["floor"] if "floor" in hard else None
    new_value = value
    if floored is not None:
        new_value = pl.when(floored).then(pl.lit(0.0)).otherwise(new_value)
    if nulled:
        new_value = pl.when(pl.any_horizontal(nulled)).then(pl.lit(None, dtype=pl.Float64)).otherwise(new_value)
    source = pl.col(_SOURCE)
    if hard:
        # a caller that does not convert units gets the number back as the source wrote it, but for what a check mapped
        changed = pl.any_horizontal(nulled + ([floored] if floored is not None else []))
        source = pl.when(changed).then(new_value).otherwise(source)
    flags = pl.col("quality_flags")
    return rows.with_columns(pl.coalesce(*tokens).alias("__token")).select(
        new_value.alias("value"),
        pl.when(pl.col("__token").is_not_null())
        .then(pl.concat_str([flags, pl.col("__token")], separator=",", ignore_nulls=True))
        .otherwise(flags)
        .alias("quality_flags"),
        source.alias(_SOURCE),
    )


def longest_run(dataset: DatasetModel) -> dt.timedelta:
    """Give how far a run of one value reaches at most where it is just long enough to be `stuck`, in a dataset.

    A run is stuck at as many readings as its limit says, of readings at most `RUN_GAP_FACTOR` steps apart, so the
    longest limit of the resolution times that gap: 480 readings of a dew point at 10 minutes (13.3 days), 120 of a
    pressure hourly (20 days), 90 snow depths daily (360 days); zero where no run is judged. For a provider that reads
    only the rows beside a window: a run that leaves rows reaching this far is as long there as its limit, or longer
    (GH-5021, GH-5027).
    """
    counts = [
        count
        for rules in RUN_RULES.values()
        if (rule := rules.get(dataset.resolution.name)) is not None
        for band in rule.bands
        for count in band.counts
        if count is not None
    ]
    step = reading_step(dataset.resolution.value)
    return max(counts) * RUN_GAP_FACTOR * step if counts and step is not None else dt.timedelta(0)


def _persistent_runs(df: pl.DataFrame, plan: Plan) -> pl.Series:
    """Mark the readings of a run of one value that the table of ``model/persistence.py`` takes for a stopped sensor.

    A run is consecutive readings of one value of one parameter (the nulls skipped, a reading that is missing does not
    break it) and ends where the value changes or where two readings are more than four times the interval of the
    resolution apart. A run is a stuck one if it is as long as the limit of the parameter at the reporting step of its
    series, for a reading that counts (a calm wind and a dry day are exempt and end a run, as any other change of value
    does). The step is read off the parameter's own readings, by calendar year (``_with_reporting_step``), and only for
    the years that have a run as long as the shortest limit there is, of a value that counts (``_counted_by``): the
    series that has none costs the runs alone.
    """
    rules = dict(plan.persistence)
    readings = (
        df.select("parameter", "timestamp", "value")
        .with_row_index("_row")
        .filter(pl.col("parameter").is_in(list(rules)) & pl.col("value").is_not_null() & pl.col("value").is_not_nan())
        .with_columns(_v=pl.col("value").round(DECIMALS), _year=pl.col("timestamp").dt.year())
        .sort("parameter", "timestamp", "_row")
    )
    if readings.is_empty():
        return _no_hits(df)
    # the readings are sorted by parameter and time, so a run starts where the parameter, the value or the gap changes
    # (a null between two readings of a short stretch is bridged, a month without readings is not)
    readings = readings.with_columns(
        _start=(
            pl.col("parameter").ne(pl.col("parameter").shift())
            | pl.col("_v").ne(pl.col("_v").shift())
            | (pl.col("timestamp").diff() > plan.persistence_gap)
        ).fill_null(value=True)
    )
    first = readings.get_column("_start").arg_true()
    last = first.shift(-1).fill_null(readings.height)
    starts = readings.select("parameter", "_v")[first]
    long_enough = (last - first) >= starts.get_column("parameter").replace_strict(
        {name: shortest_run(rule) for name, rule in rules.items()}, return_dtype=pl.Int64
    )
    # a run of a value that its rule exempts at every step (a dry spell) still ends the runs beside it, but is not
    # expanded and tiered: it can have no hit, and the step is read off the changes of value, which it stays in
    long_enough &= starts.select(_counted_by(rules)).to_series().fill_null(value=False)
    if not long_enough.any():
        return _no_hits(df)
    # only the runs as long as the shortest limit are looked at any further: their rows, numbered by run
    first, last = first.filter(long_enough), last.filter(long_enough)
    spans = pl.DataFrame({"_run": pl.int_range(first.len(), eager=True), "_first": first, "_last": last})
    rows = spans.select(
        "_run", _at=pl.int_ranges("_first", "_last"), _length=pl.col("_last") - pl.col("_first")
    ).explode("_at")
    candidates = readings[rows.get_column("_at")].with_columns(
        _run=rows.get_column("_run"), _length=rows.get_column("_length")
    )
    runs = _with_reporting_step(candidates, readings.filter(pl.col("_start"))).with_columns(
        _tier=pl.col("_tier").first().over("_run")
    )
    limit = pl.coalesce(*[pl.when(pl.col("parameter").eq(name)).then(_limit_of(rule)) for name, rule in rules.items()])
    hits = runs.filter(pl.col("_length") >= limit).get_column("_row")
    if hits.is_empty():
        return _no_hits(df)
    return pl.repeat(value=False, n=df.height, dtype=pl.Boolean, eager=True).scatter(hits, True).alias("hit")  # noqa: FBT003


def runs_read_alike(
    frame: pl.DataFrame, plan: Plan, *, years: tuple[int, int], near: tuple[dt.datetime, dt.datetime]
) -> bool:
    """Tell whether ``stuck`` judges a series that was cut to some calendar years as it judges the whole series.

    For a provider that reads only the rows a window needs. ``frame`` holds the columns ``parameter``, ``timestamp``
    and ``value`` (the text the source wrote) of the merged series, with the parameters and the stamps the core judges:
    after a shift of the zone and the choice among rows of one stamp, which change the year a run begins in and the
    readings it has. ``years`` are the first and last year that it holds whole, and ``near`` the span whose verdicts the
    answer depends on. The rows beside a window must reach as far as the longest run (the provider's margin), so that a
    run that leaves the frame is as long there as its limit. What is left is the step the run is judged at
    (``_with_reporting_step``), which is that of the calendar year of its first reading, or of the whole series where
    the year has too few changes of value to tell: so every run that is long enough to count and reaches ``near`` has to
    begin in one of ``years``, and that year has to have the changes.
    """
    for name, rule in plan.persistence:
        series = frame.filter(pl.col("parameter") == name)
        if series.is_empty():
            continue
        value = pl.col("value").cast(pl.Float64, strict=False)
        to = plan.parameters[name].to_canonical
        readings = (
            series.select("timestamp", (value if to is None else to(value)).alias("_v"))
            # as the core reads them: what is no finite number is no reading, and does not end a run
            .filter(pl.col("_v").is_not_null() & pl.col("_v").is_finite())
            .sort("timestamp", maintain_order=True)
            .with_columns(_v=pl.col("_v").round(DECIMALS), _year=pl.col("timestamp").dt.year())
            .with_columns(_change=pl.col("_v").ne(pl.col("_v").shift()).fill_null(value=True))
            .with_columns(
                _run=(pl.col("_change") | (pl.col("timestamp").diff() > plan.persistence_gap))
                .fill_null(value=True)
                .cum_sum(),
                parameter=pl.lit(name),
            )
        )
        runs = (
            readings.group_by("_run", "parameter")
            .agg(
                pl.col("_v").first(),
                pl.col("_year").first(),
                pl.col("timestamp").min().alias("_first"),
                pl.col("timestamp").max().alias("_last"),
                pl.len().alias("_length"),
            )
            .filter(
                (pl.col("_length") >= shortest_run(rule))
                & _counted_by({name: rule})
                & (pl.col("_last") >= near[0])
                & (pl.col("_first") <= near[1])
            )
        )
        if runs.is_empty():
            continue
        told = readings.group_by("_year").agg(pl.col("_change").sum().alias("_changes"))
        told = told.filter((pl.col("_changes") >= MIN_CHANGES) & pl.col("_year").is_between(*years))
        if runs.join(told, on="_year", how="anti").height:
            return False
    return True


def _jumps(df: pl.DataFrame, plan: Plan, elsewhere: Sequence[pl.Expr], found: Sequence[pl.Series]) -> pl.Series:
    """Mark the readings that jump by more than the table of ``model/rate_of_change.py`` allows (the check ``step``).

    Readings of one parameter, in time order, are judged against their neighbours in the series: a **step** is a
    change from the reading before it of more than the limit of the parameter (the later reading is flagged), a
    **spike** a reading that departs from both neighbours by more than the limit, in opposite directions (the middle
    one is flagged). A neighbour counts only if it is one step of the resolution away at most, so a null or a gap
    between two readings leaves them unjudged; the first reading has no predecessor and is no step, the last no
    successor and is no spike.

    A reading that any other check judged bad, whatever the mode of that check (``elsewhere``: the row-wise checks,
    ``found``: the verdicts on the series, which the caller has made first), or that the source wrote as a code, is no
    neighbour and is not judged: a thermometer that is stuck at -40 for a day (``stuck``), a value the source flags
    erroneous (``source``) or a reading ``range`` rejects would flag the good reading beside it.

    The reading after a spike is judged against the last reading before it that is no spike, not against the spike,
    which is the mistake: a jump back to where the series was is no step, and a jump to somewhere else (10, 10, 19,
    -20) is one. Two spikes in a row (10, 40, 0, 10) are both skipped, and a gap before the reading leaves it unjudged.
    """
    rules = dict(plan.steps)
    names = list(rules)
    frame, usable = _usable(df, elsewhere, found)
    # the parameters are numbered, so that a series is told from the next by comparing numbers and not names
    number = pl.col("parameter").replace_strict({name: i for i, name in enumerate(names)}, return_dtype=pl.Int16)
    readings = (
        frame.filter(pl.col("parameter").is_in(names) & usable)
        .select("_row", number.alias("_p"), "timestamp", pl.col("value").alias("_v"))
        .sort("_p", "timestamp", "_row")
    )
    if readings.height < 2:
        return _no_hits(df)
    series, value, stamp = pl.col("_p"), pl.col("_v"), pl.col("timestamp")
    spike = series.replace_strict({i: rules[name].spike for i, name in enumerate(names)}, return_dtype=pl.Float64)
    step = series.replace_strict({i: rules[name].step for i, name in enumerate(names)}, return_dtype=pl.Float64)
    # the change from the reading before and to the one after, rounded so that 8.0 K is not 8.000000000000002
    change_in = value.sub(value.shift(1)).round(DECIMALS)
    change_out = value.shift(-1).sub(value).round(DECIMALS)
    # a neighbour counts if it is of the same series and no more than one step of the resolution away: a gap or a null
    # in between does not
    close_in = series.eq(series.shift(1)) & stamp.sub(stamp.shift(1)).is_between(
        dt.timedelta(0), plan.step_interval, "right"
    )
    close_out = series.eq(series.shift(-1)) & stamp.shift(-1).sub(stamp).is_between(
        dt.timedelta(0), plan.step_interval, "right"
    )
    spiked = (
        close_in
        & close_out
        & change_in.abs().gt(spike)
        & change_out.abs().gt(spike)
        & change_in.sign().ne(change_out.sign())
    ).fill_null(value=False)
    # a reading is judged against the last reading before it that is no spike: the one before it, or where that is a
    # spike (or several in a row, each of which has both its neighbours one step away) the one before the spikes
    last_good = pl.when(spiked).then(pl.lit(None, dtype=pl.Float64)).otherwise(value).forward_fill().shift(1)
    change_back = value.sub(last_good).round(DECIMALS)
    marked = readings.with_columns(_hit=spiked | (close_in & change_back.abs().gt(step)).fill_null(value=False))
    hits = marked.filter(pl.col("_hit")).get_column("_row")
    if hits.is_empty():
        return _no_hits(df)
    return pl.repeat(value=False, n=df.height, dtype=pl.Boolean, eager=True).scatter(hits, True).alias("hit")  # noqa: FBT003


def _related(
    df: pl.DataFrame,
    plan: Plan,
    *,
    position: tuple[float, float] | None,
    elevation: float | None,
    elsewhere: Sequence[pl.Expr],
    found: Sequence[pl.Series],
) -> pl.Series:
    """Mark the readings that break a relation of the table of ``model/relations.py`` (the check ``relations``).

    A **pair** is two parameters of one station and one timestamp, of which ``high`` is not below ``low``, less the
    tolerance of the relation; both readings of a broken pair are marked, since nothing says which is wrong. A
    **sunshine duration** is no longer than the longest day length of its date at the station, and 5 % more
    (``DAYLIGHT_MARGIN``); the one reading is marked. A reading is judged only if it is a reading: no null, no code of
    the source (a ``raw:`` token) and nothing another check found bad, whatever its mode (``elsewhere``: the row-wise
    checks, ``found``: the verdicts on the series made before this one), as for the neighbours of ``step``. A station
    without a position has no day length, and the sunshine is not judged; its ``elevation`` lowers the horizon the
    sun rises over (``daylight_hours``).
    """
    frame, usable = _usable(df, elsewhere, found)
    names = {name for relation in plan.relations for name in (relation.high, relation.low, relation.via)} | set(
        plan.daylight
    )
    names.discard(None)
    readings = frame.filter(pl.col("parameter").is_in(list(names)) & usable).select(
        "_row", "parameter", "timestamp", pl.col("value").alias("_v")
    )
    if readings.is_empty():
        return _no_hits(df)
    hits: list[pl.Series] = []
    by_name = readings.partition_by("parameter", as_dict=True)
    for relation in plan.relations:
        high, low = by_name.get((relation.high,)), by_name.get((relation.low,))
        if high is None or low is None:
            continue
        pairs = high.select("timestamp", pl.col("_row").alias("_high_row"), pl.col("_v").alias("_high")).join(
            low.select("timestamp", pl.col("_row").alias("_low_row"), pl.col("_v").alias("_low")), on="timestamp"
        )
        if relation.via is not None and (middle := by_name.get((relation.via,))) is not None:
            # a pair that skips a rung is judged where that rung has no reading to judge
            pairs = pairs.join(middle.select("timestamp").unique(), on="timestamp", how="anti")
        broken = pairs.filter(pl.col("_low").sub(pl.col("_high")).round(DECIMALS).gt(relation.tolerance))
        hits.extend((broken.get_column("_high_row"), broken.get_column("_low_row")))
    if plan.daylight and position is not None and _is_position(*position):
        latitude, _ = position
        sun = readings.filter(pl.col("parameter").is_in(plan.daylight))
        # an elevation the catalogue gives that is no height on Earth (a missing-value code) lowers no horizon
        height = (
            elevation if elevation is not None and STATION_ELEVATIONS[0] <= elevation <= STATION_ELEVATIONS[1] else 0.0
        )
        # the day length is a function of the date: computed once for each date there is, and not for every reading
        date = pl.col("timestamp").dt.truncate("1d")
        limits = (
            sun.select(date.alias("_date"))
            .unique()
            .with_columns(
                daylight_hours(pl.col("_date"), latitude, height)
                .mul(1.0 + DAYLIGHT_MARGIN)
                .round(DECIMALS)
                .alias("_limit")
            )
        )
        broken = (
            sun.with_columns(date.alias("_date"))
            .join(limits, on="_date", how="left")
            .filter(pl.col("_v").round(DECIMALS).gt(pl.col("_limit")))
        )
        hits.append(broken.get_column("_row"))
    if not hits:
        return _no_hits(df)
    rows = pl.concat(hits)
    if rows.is_empty():
        return _no_hits(df)
    return pl.repeat(value=False, n=df.height, dtype=pl.Boolean, eager=True).scatter(rows, True).alias("hit")  # noqa: FBT003


def _is_position(latitude: float | None, longitude: float | None) -> bool:
    """Tell whether a latitude and a longitude are a place: on the globe, and not the 0, 0 of a list with none."""
    if latitude is None or longitude is None or math.isnan(latitude) or math.isnan(longitude):
        return False
    return abs(latitude) <= 90.0 and abs(longitude) <= 180.0 and (latitude, longitude) != (0.0, 0.0)


def _usable(df: pl.DataFrame, elsewhere: Sequence[pl.Expr], found: Sequence[pl.Series]) -> tuple[pl.DataFrame, pl.Expr]:
    """Give the frame numbered by ``_row`` and the expression of its readings that other checks leave to judge.

    A reading is usable if it has a number, was not written as a code of the source (``raw:``), and no other check
    judged it bad (``elsewhere``: the row-wise verdicts, ``found``: those on the series), whatever its mode.
    """
    usable = pl.col("value").is_not_null() & pl.col("value").is_not_nan()
    usable &= ~pl.col("quality_flags").str.contains(RAW_TOKEN).fill_null(value=False)
    for expr in elsewhere:
        usable &= ~expr.fill_null(value=False)
    frame = df.with_row_index("_row")
    if found:
        frame = frame.with_columns(_any_of(list(found)).alias("_found"))
        usable &= ~pl.col("_found")
    return frame, usable


def _with_reporting_step(candidates: pl.DataFrame, changes: pl.DataFrame) -> pl.DataFrame:
    """Give the readings of the candidate runs the tier of the step their parameter is reported at (``_tier``).

    ``changes`` are the first readings of every run of the series, which the step is read off: of the parameter in the
    calendar year of the reading (DWD's hourly temperature is in whole degrees up to 1981 and in tenths after), else of
    all its years, where the year has fewer than ``MIN_CHANGES`` of them or holds one value only. A group of one value
    in ``MIN_ROWS`` readings or more is fine, the strictest limit: a barometer that writes its station constant for a
    year is stopped whatever step the constant was written at (996.4 as much as 1012.0). A series is whole where at
    least 80 % of its values are whole numbers of the unit (a series in tenths has about 10 %) and half where that many
    are multiples of 0.5; otherwise the typical gap between its different values tells (fine below 0.25, half below
    0.75, else whole: a Fahrenheit degree is 0.56 K, a knot 0.51 m/s); a series of one value that is neither is fine.
    The share and not the smallest gap, because a few readings of a finer step among whole ones (a thermometer read to
    a tenth now and then) are no change of the step; and the values where they change, so that a stuck stretch, a value
    written for hours, does not decide what step the rest of the series was written in.
    """
    low, high = STEP_BOUNDS

    def tiers(by: list[str], name: str, *, year: bool) -> pl.DataFrame:
        # only the groups that have a candidate run are read: the others have no run to judge
        own = changes.join(candidates.select(by).unique(), on=by, how="semi")
        value = pl.col("_v")
        stats = own.group_by(by).agg(
            value.sub(value.round(0)).abs().lt(SHARE_TOLERANCE).mean().alias("_whole"),
            value.mul(2).sub(value.mul(2).round(0)).abs().lt(SHARE_TOLERANCE).mean().alias("_half"),
            value.n_unique().alias("_distinct"),
            pl.len().alias("_changes"),
        )
        distinct = own.select(*by, "_v").unique().sort(*by, "_v")
        gaps = (
            distinct.with_columns(_d=pl.col("_v").diff().over(by))
            .filter(pl.col("_d").is_not_null())
            .group_by(by)
            .agg(pl.col("_d").median().alias("_gap"))
        )
        gap = pl.col("_gap")
        # a year with few changes of value tells nothing of the step: the series as a whole does. A group that holds one
        # value in at least MIN_ROWS readings is a sensor that has stopped, whatever step it would have been written at;
        # fewer readings (a run that starts at the end of a year, a short window) say nothing of the step either
        values = own.select(*by, "_v").unique()
        rows = candidates.join(values, on=[*by, "_v"]).group_by(by).len().rename({"len": "_rows"})
        stats = stats.join(rows, on=by, how="left")
        one_value = pl.col("_distinct") < 2
        tier = (
            pl.when(one_value & (pl.col("_rows") >= MIN_ROWS))
            .then(FINE)
            .when(one_value & pl.lit(year))
            .then(None)
            .when(pl.lit(year) & (pl.col("_changes") < MIN_CHANGES))
            .then(None)
            .when(pl.col("_whole") >= STEP_SHARE)
            .then(WHOLE)
            .when(pl.col("_half") >= STEP_SHARE)
            .then(HALF)
            .when(gap < low)
            .then(FINE)
            .when(gap < high)
            .then(HALF)
            .when(gap.is_not_null())
            .then(WHOLE)
            # one value that is no whole number or half: no whole or half step wrote it
            .otherwise(None if year else FINE)
        )
        return stats.join(gaps, on=by, how="left").select(*by, tier.cast(pl.Int8).alias(name))

    return (
        candidates.join(
            tiers(["parameter", "_year"], "_year_tier", year=True),
            on=["parameter", "_year"],
            how="left",
            maintain_order="left",
        )
        .join(tiers(["parameter"], "_overall_tier", year=False), on="parameter", how="left", maintain_order="left")
        .with_columns(_tier=pl.coalesce("_year_tier", "_overall_tier").fill_null(WHOLE).cast(pl.Int8))
        .drop("_year_tier", "_overall_tier")
    )


def _limit_of(rule: RunRule) -> pl.Expr:
    """Give the readings of a run that make it stuck, by reading: null where the reading is exempt or has no limit.

    The bands of a rule are ordered by floor, and the highest band the value reaches that has a count at the step
    decides: the rain of a day is 10 days of one value above 1.0 mm and 5 days above 5.0 mm.
    """
    value, tier = pl.col("_v"), pl.col("_tier")
    limit = pl.lit(None, dtype=pl.Int64)
    for band in rule.bands:
        floor = tier.replace_strict(dict(enumerate(band.floors)), return_dtype=pl.Float64)
        count = tier.replace_strict(dict(enumerate(band.counts)), return_dtype=pl.Int64)
        reached = (value > floor) if band.strict else (value >= floor)
        limit = pl.when(reached & count.is_not_null()).then(count).otherwise(limit)
    return limit


def _counted_by(rules: Mapping[str, RunRule]) -> pl.Expr:
    """Tell, for the first reading of a run, whether its value counts in any band at any step of its parameter's rule.

    A value below the lowest floor of the rule that has a count is exempt whatever the step (``_limit_of`` is null for
    it at every tier), so a run of it has no hit. Only such a run is left out of the candidates, and by its value alone,
    not by its length: ``_with_reporting_step`` counts the candidate rows of a value (``MIN_ROWS``) for a group that
    has that one value, and every row of a value that counts must stay in them for the tier to be what it was.
    """
    value = pl.col("_v")
    counted = []
    for name, rule in rules.items():
        reached = [
            (value > floor) if band.strict else (value >= floor)
            for band in rule.bands
            for floor, count in zip(band.floors, band.counts, strict=True)
            if count is not None
        ]
        counted.append(pl.when(pl.col("parameter").eq(name)).then(pl.any_horizontal(reached)))
    return pl.coalesce(*counted)


def _no_hits(df: pl.DataFrame) -> pl.Series:
    """Give a series that marks no row of the frame."""
    return pl.repeat(value=False, n=df.height, dtype=pl.Boolean, eager=True).alias("hit")


def _any_of(items: list[pl.Series]) -> pl.Series:
    """Give the rows any of the boolean series marks."""
    result = items[0].fill_null(value=False)
    for item in items[1:]:
        result |= item.fill_null(value=False)
    return result


def _beside(df: pl.DataFrame, plan: Plan, rule: Beside, outside: pl.Expr | None) -> pl.Series:
    """Evaluate a relation between two parameters of one timestamp over the long frame: the rows it rejects."""
    target, partner = plan.by_name[rule.target], plan.by_name[rule.partner]
    beside = df.filter(pl.col("parameter").eq(partner))
    if beside.is_empty():
        return _no_hits(df)
    usable = pl.lit(value=True)
    if rule.partner_plausible and outside is not None:
        beside = beside.with_columns(outside.alias("__outside"))
        usable = ~pl.col("__outside").fill_null(value=False)
    if rule.partner_usable is not None:
        usable = usable & rule.partner_usable()
    beside = beside.select("timestamp", pl.when(usable).then(pl.col("value")).alias("__beside")).unique(
        subset=["timestamp"], keep="first", maintain_order=True
    )
    joined = df.select("timestamp", "parameter", "value").join(
        beside, on="timestamp", how="left", maintain_order="left"
    )
    hit = pl.col("parameter").eq(target) & rule.when(pl.col("value"), pl.col("__beside"))
    return joined.select(hit.fill_null(value=False).alias("hit")).get_column("hit")


def _stuck_runs(df: pl.DataFrame, plan: Plan) -> pl.Series:
    """Mark the readings of a sensor that did not move for hours: a run of one value over readings and a span.

    The rule of ``dwd/road`` (GH-1917), judged on the station's own readings: a working sensor's longest run of one
    value is 14 readings for the air, 17 for the dew point and 9 for the road surface, a stopped one holds it for the
    day. A reading of a road surface at the melting point beside an air near freezing is no stuck sensor: ice melts.
    The values are in °C, the melting point 0. A quantity that rests at zero (the precipitation intensity, GH-3771) is
    judged by the same run, but a run of zeros is a dry spell and no fault: only a run of one value above zero counts.
    """
    names, air_name = plan.runs
    names = (*names, *plan.runs_from_zero)
    keys = ["parameter"]
    readings = (
        df.select("parameter", "timestamp", "value")
        .filter(pl.col("parameter").is_in(names) & pl.col("value").is_not_null())
        .unique(subset=[*keys, "timestamp"], keep="first")
        .sort(*keys, "timestamp")
    )
    air = readings.filter(pl.col("parameter").eq(air_name or "")).select("timestamp", pl.col("value").alias("_air"))
    marked = (
        readings.join(air, on="timestamp", how="left")
        .sort(*keys, "timestamp")
        .with_columns(_gap=pl.col("timestamp").diff().over(keys))
        .with_columns(
            _run=(
                pl.col("value").ne(pl.col("value").shift().over(keys)).fill_null(value=True)
                | pl.col("_gap").gt(pl.col("_gap").median().over(keys).mul(RUN_GAP_FACTOR)).fill_null(value=False)
            )
            .cum_sum()
            .over(keys)
        )
        .with_columns(
            _stuck=pl.len().over(*keys, "_run").ge(RUN_READINGS)
            & (pl.col("timestamp").max().over(*keys, "_run") - pl.col("timestamp").min().over(*keys, "_run")).ge(
                RUN_MIN_SPAN
            )
        )
        .with_columns(
            _stuck=pl.col("_stuck")
            & ~(pl.col("parameter").is_in(plan.runs_from_zero) & pl.col("value").le(0.0))
            & ~(
                pl.col("parameter").eq(plan.by_name.get("temperature_surface", ""))
                & pl.col("value").le(MELTING_PLATEAU)
                & pl.col("value").ge(-MELTING_BRINE_DEPRESSION)
                & pl.col("_air").is_between(-MELTING_AIR_MARGIN, MELTING_AIR_MARGIN).fill_null(value=True)
            )
        )
        .filter(pl.col("_stuck"))
        .select("parameter", "timestamp", "value", "_stuck")
    )
    if marked.is_empty():
        return _no_hits(df)
    joined = (
        df.select("parameter", "timestamp", "value")
        .with_row_index("_row")
        .join(marked, on=["parameter", "timestamp", "value"], how="left")
        .sort("_row")
    )
    return joined.select(pl.col("_stuck").fill_null(value=False).alias("hit")).get_column("hit")
