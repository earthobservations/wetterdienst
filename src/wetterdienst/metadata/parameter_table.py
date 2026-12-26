# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Canonical parameter table.

Holds what is true of a measured *quantity*, independent of any provider: its canonical
snake_case name and the unit type that selects the output unit via ``UnitConverter.targets``.

Provider metadata declares only what the provider itself knows -- the canonical ``name`` as a
foreign key into this table, the source's own ``name_original`` and the source's ``unit``.
A provider cannot declare a ``unit_type`` of its own: ``ParameterModel.unit_type`` reads it from
here, and ``ParameterModel`` forbids the key outright, so an override cannot creep back in.
That the name is a key of this table at all is checked by
``tests/test_api.py::test_metadata_parameter_table`` rather than at import time, so no user pays
for validating declarations that only a contributor can get wrong.

A name maps to exactly one ``unit_type``. Where a source reports a different physical quantity it
gets its own name, not a different unit type for the same one -- see the ``radiation_*`` /
``radiation_*_intensity`` pairs, which are irradiation (energy per area accumulated over the
interval) and irradiance (power per area), and are not convertible without the interval.

``description`` is one sentence saying what the quantity is, written once here rather than once per
provider. It is provider- and resolution-independent on purpose: it describes the quantity, not a
particular source's version of it, so it says "mean air temperature at 2 m above ground" and not
"daily mean of air temperature". What a given source calls the parameter, and any caveats specific
to that source, belong in the provider metadata instead.

The descriptions feed the docs glossary, the REST API and the MCP tools, all of which previously
exposed parameter names with no explanation of what they measure.

``interpolation`` and ``zero_inflated`` say how the quantity behaves in space, which is the other
thing that is true of a quantity rather than of a provider. They used to be spelled out as three
hand-maintained name lists -- ``TimeseriesRequest.interpolatable_parameters``, the
``geo_station_distance`` defaults in ``options`` and ``_OCCURRENCE_BASED_PARAMETERS`` in
``core.interpolate`` -- which had to agree about the same names and could only be kept in step by a
test. All three are derived from these two fields now.

``summary`` says whether a quantity that is not interpolated can still be summarized, and how far its value stays good
(GH-4812): ``summarize`` takes the nearest station's value and blends nothing, so it answers what a blend cannot, a
category, a count, a date. The two lists differ, ``INTERPOLATABLE_PARAMETERS`` is the table's names with
an ``interpolation`` and ``SUMMARIZABLE_PARAMETERS`` those and the names with a ``summary``.

``aggregation`` says what a value is relative to its own interval (a mean, a maximum, a total, a count, ...), where
the name of the quantity decides it (GH-3134). It is ``None`` for a name that states no statistic, which a provider
may declare where its source does.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from wetterdienst.metadata.unit_type import UnitType

# How far a quantity stays correlated in space, which sets the default search radius for
# interpolation and summarization (``Options.geo_station_distance``):
#
# - "homogeneous": a smooth regional field -- temperature, pressure, humidity, wind, radiation,
#   lying snow, model probabilities. Meaningful out to the wide default radius.
# - "heterogeneous": a field that decorrelates over a much shorter distance -- precipitation and
#   fresh snow, which are convectively driven, and visibility, which is made and unmade by fog
#   banks a few kilometres across. Half the radius at hourly resolution, and the radius follows the
#   accumulation period from there -- see `Options.geo_station_distance_for`.
# - ``None``: not interpolated at all (``summary`` may still let a summary answer it). Coded observations
#   (weather type, cloud genus, road surface condition), quality flags, counts and bookkeeping have no
#   meaningful value between two stations, and neither do quantities tied to a particular body of water
#   (discharge, stage, water temperature) or to a station's own instrument (measurement errors, uncertainties).
#   Directions are excluded too: interpolating 350 deg and 10 deg linearly gives south. So are the
#   soil temperatures whose surface cover is recorded as "unknown": the rest of that family is
#   interpolatable because the cover is part of the name, and that is exactly what does not hold
#   when the cover was never recorded and two stations may be measuring under different surfaces.
#
# A ``Literal`` rather than an enum, for the same reason as ``UnitType``: a typo in a table entry
# is then a type error under ``ty`` rather than something only a test can catch.
Interpolation = Literal["homogeneous", "heterogeneous"]

# Whether the value of the *nearest station* answers for a point (``summarize``) where no blend of stations can, and how
# far in space that holds -- the two classes of ``Interpolation``, which set the radius in the same way. Set only on a
# name whose ``interpolation`` is ``None``: a name that is interpolated is summarized too, with its own class. What is
# taken is one station's reading as the source gives it, rounded as ``values`` rounds it, never an average, so a
# quantity that has no value between two stations may have one at the nearest:
#
# - a category (``precipitation_form``, the forecast codes ``weather_significant*``, ``soil_state_index``,
#   ``visibility_index``) is taken as the station reports it. The codes of weather, precipitation and visibility are
#   "heterogeneous", as precipitation is.
# - a count (``count_days_*``, ``count_weather_type_*``, ``count_hours_*``) is the station's own count of the period.
# - a date of phenology (``phenology_*``) is the station's DWD ``Jultag`` as it is given, with the caveats of
#   ``docs/data/provider/dwd/phenology/index.md``; nothing is converted or rounded to a day of the year. A summary has
#   no elevation correction for it (``lapse_rate`` is unset), as for every quantity that does not fall with height.
# - the highest UV index of the day, likewise.
#
# What a summary leaves out is a value that says nothing about the point when it is taken from another place, however
# near the station is:
#
# - a quality mark (``quality_flag``), which is not a quantity at all.
# - the error or uncertainty of a station's own reading or forecast (``error_absolute_*``, ``*_uncertainty``): it is
#   about that station's instrument or model, and taken as the summary's would read as the error of the summary.
# - a quantity of one body of water (discharge, stage, water temperature, groundwater, waves, flow, the water's
#   chemistry) or of a road (``road_surface_condition*``, ``water_film_thickness``): the nearest gauge of another river
#   says nothing about this one, and a road is a line.
# - a layer counted from the station's own sky or ground (``cloud_*_layerN``, ``frozen_ground_layer_*``,
#   ``thawing_thickness_*``), and an event that a source records only where it happened (``weather_type_*``, the
#   ``count_days_multiday_*`` of NOAA GHCN, which has no row for a day without it): a null is "none here", which a
#   summary reads as "no value, take the next station's" and answers with a station that had one.
# - the weather codes an observation writes only where something was reported (``weather``, ``weather_past``,
#   ``weather_secondary_past``: DWD's WW is -1 for "nothing to report", a null, in 60 to 70 % of the hours, and a
#   synoptic report has no past weather in a dry window): a summary would answer from a station further out.
# - a wind direction (``wind_direction*``): a blend of 350 and 10 degrees gives south, which is why interpolation
#   refuses it, but a provider nulls the direction of a calm (DWD's 990, `raw:0` and the like), "no direction here",
#   which a summary reads as "no value, take the next station's" and answers with a bearing from a station further out.
# - a quantity no network can answer: the pollen classes (``pollen_load_*``) are given for regions that have no
#   position, so a summary has no station nearest to a point.
# - a value computed from the station's position (``sun_zenith_angle``, ``true_local_time_offset``) or kept for the
#   record (``count_days_valid_*``, ``count_days_in_month``, ``count_hours_in_month``, the ``*_measurement_method``
#   codes, ``temperature_wet_ice_formation``, ``climate_correction_factor``, whose stations have no position).
# - the soil temperatures of an unrecorded cover, and ``leaf_wetness_duration``, ``cloud_density``: left out as
#   interpolation leaves them, since a name that is added can be answered later and one that is taken away is a break.

# What a value is, relative to the interval of its own row (the hour of an hourly row, the day of a daily one) or to
# the window its name states (``_last_3h``), as ``docs/data/parameters.md`` ("The statistic in a name") defines the
# words of a name. A closed set, a ``Literal`` like ``UnitType`` and ``Interpolation``: a typo is a type error, and
# the members are a JSON-Schema enum wherever a model that holds one is described (REST, MCP). ``None`` is not a
# member: it says "not stated", and is the answer wherever no member fits. A response enum that gains a member after
# v1 is a break (GH-3888), so the set is complete here, ``change``, ``uncertainty``, ``occurrence``, ``at_max``,
# ``quantile``, ``median`` and ``std`` included, though only a handful of names carry them (GH-4894: the last three
# are for the forecast quantiles of MeteoSwiss and the CF ``cell_methods``, and no parameter has them yet).
#
# The canonical value is declared where the *name* decides it (``tests/metadata/test_aggregation.py`` derives it from
# the name and holds the table to it). A plain name (``temperature_air_2m``) states no statistic -- "a reading at
# one moment, or a source that states no statistic" -- so it is ``None`` here, and no canonical name is ``instant``:
# only a provider that says its source states a reading can say that, row by row.
Aggregation = Literal[
    "instant",
    "mean",
    "max",
    "min",
    "sum",
    "count",
    "mean_of_max",
    "mean_of_min",
    "probability",
    "occurrence",
    "date",
    "change",
    "uncertainty",
    "code",
    "at_max",
    "quantile",
    "median",
    "std",
]

# one line per member, written once: the docs build renders them into the table of ``docs/data/parameters.md``
# (``docs/_gen/parameter_glossary.py``), and ``tests/metadata/test_aggregation.py`` holds the keys to ``Aggregation``.
# The descriptions of the fields in the answers are short and say the same
AGGREGATION_DEFINITIONS: dict[Aggregation, str] = {
    "instant": (
        "A single reading, not a statistic over a window (a mean over at most 5 minutes counts as a reading, GH-2660). "
        "The description of the row says when it was taken, and the timestamp position where the timestamp sits."
    ),
    "mean": "The mean over the interval or over the window the name states.",
    "max": "The largest value over the interval or over the window the name states.",
    "min": "The smallest value over the interval or over the window the name states.",
    "sum": (
        "The total accumulated over the interval or window, or the sum of the daily values of a quantity that has no "
        "unit of its own as a sum; includes the totals by nature (amounts, durations, energies, degree-days)."
    ),
    "count": "A number of days, hours or events in the interval.",
    "mean_of_max": "The mean over the days of the interval of the daily maximum.",
    "mean_of_min": "The mean over the days of the interval of the daily minimum.",
    "probability": "The probability that an event happens within the window, a forecast.",
    "occurrence": "Whether an event happened at least once in the interval, a 0/1 flag.",
    "date": "The day on which an event happened, as a day count.",
    "change": "The difference between the end and the start of the window.",
    "uncertainty": "An estimate of the error of another quantity, no statistic of the quantity itself.",
    "code": "A coded, classified or derived value to which no statistic applies.",
    "at_max": (
        "The value of a quantity at the time another quantity reached its maximum, as the direction of the top gust."
    ),
    "quantile": (
        "A quantile of the distribution of the quantity over the interval or window, or of a forecast ensemble; the "
        "parameter's name or description says which."
    ),
    "median": "The median over the interval or over the window the name states, or of a forecast ensemble.",
    "std": "The standard deviation over the interval or over the window the name states, or of a forecast ensemble.",
}


@dataclass(frozen=True, slots=True)
class CanonicalParameter:
    """Properties of a measured quantity, shared by every provider that reports it."""

    name: str
    unit_type: UnitType
    # required rather than defaulted: every parameter has one, and a new entry without a
    # description should not be constructible in the first place
    description: str
    # defaulted, unlike the fields above: not being interpolated is the safe answer for a quantity
    # nobody has classified, and it is what the majority of the table is
    interpolation: Interpolation | None = None
    # whether zero is a normal, frequent value meaning "the event did not happen here" -- true of
    # rainfall and fresh snow, false of a temperature or a climatological normal. Interpolation
    # thresholds these on occurrence, so that a station that recorded rain and one that recorded
    # none do not average out into a drizzle that fell nowhere. Independent of ``interpolation``:
    # visibility decorrelates quickly without being zero-inflated, and a precipitation normal is
    # heterogeneous without ever being zero.
    zero_inflated: bool = False
    # how fast the quantity falls with height, in its own unit per metre, where that is a property
    # of the free atmosphere rather than of the place: air temperature drops about 0.65 K per 100 m
    # and a dew point about 0.2 K. Interpolation and summary use it to bring a station's reading to
    # the elevation asked for, which is the difference between reading a valley station and a summit
    # one as if they stood at the same altitude. Left unset for everything measured in or on the
    # ground -- soil, concrete, the surface -- which follows the ground rather than the air, for the
    # comfort indices derived from several quantities at once, and for pressure, which does not fall
    # by a rate (``barometric``)
    lapse_rate: float | None = None
    # whether the quantity is a pressure read at the height of the station, which falls with height by the
    # barometric formula: a factor and no offset, so it holds in every unit of pressure. Interpolation and
    # summary bring such a reading to the elevation asked for with the standard atmosphere
    # (``model/judge.standard_station_pressure``). Not a pressure reduced to sea level (``_sea_level``, and
    # ``_reduced``, the altimeter setting), not a change of pressure and not the pressure of water vapour
    barometric: bool = False
    # whether the nearest station's value answers for a point though the quantity is not interpolated, and in which
    # class of ``Interpolation`` it decorrelates, which sets the radius of ``summarize``. ``None`` for a name that is
    # interpolated (its ``interpolation`` says it) and for one a summary cannot answer either
    summary: Interpolation | None = None
    # a quality mark of the source, not a quantity: it is never requested and comes back in the
    # ``quality_flags`` column of the readings it qualifies, so the glossary, which lists what a request can
    # ask for, leaves it out (docs/data/quality-flags.md tells what the columns hold). ``is_quality_flag``
    # (``model/metadata.py``) reads it, so a dataset's iteration, the counts, ``coverage`` and the glossary agree
    quality_flag: bool = False
    # what a value is relative to its interval (``Aggregation``), where the *name* decides it; ``None`` is "not
    # stated" and is what a plain name holds (a provider says a reading where its source does). Written out, not
    # derived from the name, so that a rename after v1 cannot move a frozen value; the rule test holds it to the name
    aggregation: Aggregation | None = None

    @property
    def correlation(self) -> Interpolation | None:
        """Give the class of the quantity's decorrelation in space, which sets the radius, or None where it has none."""
        return self.interpolation or self.summary


# The rates the atmosphere thins at, in kelvin per metre. The dry-bulb figure is the ICAO standard
# atmosphere's; the dew point falls more slowly, the air holding proportionally more of its moisture
# as it rises. Neither is given to the readings taken at 5 or 10 cm -- the grass minimum and its
# kin -- which are made in the air but governed by the ground radiating beneath them, the same
# reason the soil and concrete temperatures carry no rate.
#
# Nor to the wet bulb, which does fall with height, between these two rates and by an amount that
# depends on how near saturation the air is. A request for it beside a dry-bulb temperature
# therefore has one series corrected and one not, which can put the wet bulb above the dry one --
# reason enough to give it a rate, once there is a defensible number to give it rather than a
# figure picked to sit between the two.
_AIR_TEMPERATURE_LAPSE_RATE = 0.0065
_DEW_POINT_LAPSE_RATE = 0.002


def _phase(event: str) -> str:
    """Describe a phenological phase, whose value is DWD's ``Jultag`` rather than the day of the year.

    DWD calls ``Jultag`` the "day of the year" and the library returns it as DWD writes it, but it is the day of
    the year only for a date in the reference year and, in a leap year since about 1952, only before 29 February; a
    date before the reference year is mostly negative. The descriptions say it here, once;
    ``docs/data/provider/dwd/phenology/index.md`` ("Reading ``Jultag``") has the rest.
    """
    return f"Day {event}, as DWD's Jultag count (not always the day of the year)."


def _pollen(plant: str) -> str:
    """Describe the load of the pollen of a plant, which is DWD's seven-step class and no concentration."""
    return (
        f"Forecast load of {plant} pollen in the air, DWD's class of the Pollenflug-Gefahrenindex: 0 none, 1 low, "
        "2 medium and 3 high, with 0.5, 1.5 and 2.5 where DWD gives the range between two classes. No number of "
        "grains per cubic metre."
    )


# Two words of a name that say what the number is, where it is neither a reading nor the total of the interval
# (GH-2614):
#
# - ``_sum``: the sum of the daily values of the period, a quantity that is a reading of a moment by nature and
#   has no unit of its own as a sum. ``snow_depth_sum`` is the sum of the daily snow depths of a month, in cm times
#   days. A total of the interval (``precipitation_amount``) needs no word, as it is a total by nature.
# - ``_net``: the balance of a downward and an upward flux, positive downward into the surface, as in
#   ``radiation_short_wave_net_last_3h``. It is no incoming radiation (``radiation_global``); the long-wave balance
#   is mostly negative, the surface losing more than the sky returns.
#
# Both stand straight after the quantity and before a window (``_last_3h``), as the statistic does.
#
# A name without a height (``temperature_air``, ``temperature_dew_point``) is a reading whose sensor stands at none of
# the heights the table names, or at one the source does not state. DWD's road stations write a sensor height (BUFR
# 0 07 032) of 4.0, 4.05 or 5.0 m, or none, never 2 m (GH-2614); the provider's description of the field says so.
PARAMETER_TABLE: tuple[CanonicalParameter, ...] = (
    CanonicalParameter(
        "clearance_height", "length_medium", "Vertical clearance between the water surface and the structure above it."
    ),
    CanonicalParameter(
        "climate_correction_factor",
        "dimensionless",
        "Factor correcting a degree-day total for the local climate.",
        aggregation="code",
    ),
    CanonicalParameter(
        "cloud_cover_above_7km",
        "fraction",
        "Fraction of the sky covered by cloud above 7 km.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_below_2km",
        "fraction",
        "Fraction of the sky covered by cloud below 2 km.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_below_500ft",
        "fraction",
        "Fraction of the sky covered by cloud below 500 ft.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_below_7km",
        "fraction",
        "Fraction of the sky covered by cloud below 7 km.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_between_2km_and_7km",
        "fraction",
        "Fraction of the sky covered by cloud between 2 km and 7 km.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_effective",
        "fraction",
        "Effective cloud cover, weighting each layer by how much it attenuates radiation.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_layer1", "fraction", "Fraction of the sky covered by cloud in the lowest reported layer."
    ),
    CanonicalParameter(
        "cloud_cover_layer2", "fraction", "Fraction of the sky covered by cloud in the second reported layer."
    ),
    CanonicalParameter(
        "cloud_cover_layer3", "fraction", "Fraction of the sky covered by cloud in the third reported layer."
    ),
    CanonicalParameter(
        "cloud_cover_layer4", "fraction", "Fraction of the sky covered by cloud in the fourth reported layer."
    ),
    CanonicalParameter(
        "cloud_cover_total",
        "fraction",
        "Fraction of the sky covered by cloud of any kind, where the source states no statistic or a reading "
        "at one moment; the stated mean is `cloud_cover_total_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "cloud_cover_total_mean",
        "fraction",
        "Mean fraction of the sky covered by cloud of any kind over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "cloud_cover_total_mean_midnight_to_midnight",
        "fraction",
        "Mean total cloud cover over the calendar day, midnight to midnight.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "cloud_cover_total_mean_midnight_to_midnight_manual",
        "fraction",
        "Mean total cloud cover over the calendar day, midnight to midnight, from manual observation.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "cloud_cover_total_mean_sunrise_to_sunset",
        "fraction",
        "Mean total cloud cover over the daylight hours, sunrise to sunset.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "cloud_cover_total_mean_sunrise_to_sunset_manual",
        "fraction",
        "Mean total cloud cover over the daylight hours, sunrise to sunset, from manual observation.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "cloud_cover_total_measurement_method",
        "dimensionless",
        "Coded indicator of how the total cloud cover was determined, such as by a person or an instrument.",
        aggregation="code",
    ),
    CanonicalParameter("cloud_density", "dimensionless", "Optical density of the cloud.", aggregation="code"),
    CanonicalParameter(
        "cloud_height_layer1", "length_medium", "Height above ground of the base of the lowest reported cloud layer."
    ),
    CanonicalParameter(
        "cloud_height_layer2", "length_medium", "Height above ground of the base of the second reported cloud layer."
    ),
    CanonicalParameter(
        "cloud_height_layer3", "length_medium", "Height above ground of the base of the third reported cloud layer."
    ),
    CanonicalParameter(
        "cloud_height_layer4", "length_medium", "Height above ground of the base of the fourth reported cloud layer."
    ),
    CanonicalParameter(
        "cloud_type_layer1",
        "dimensionless",
        "Coded cloud genus of the lowest reported cloud layer.",
        aggregation="code",
    ),
    CanonicalParameter(
        "cloud_type_layer2",
        "dimensionless",
        "Coded cloud genus of the second reported cloud layer.",
        aggregation="code",
    ),
    CanonicalParameter(
        "cloud_type_layer3", "dimensionless", "Coded cloud genus of the third reported cloud layer.", aggregation="code"
    ),
    CanonicalParameter(
        "cloud_type_layer4",
        "dimensionless",
        "Coded cloud genus of the fourth reported cloud layer.",
        aggregation="code",
    ),
    CanonicalParameter(
        "cooling_degree_day",
        "degree_day",
        "Cooling degree days, the temperature excess above a base value summed over each day.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "cooling_degree_hour",
        "degree_hour",
        "Cooling degree hours, the temperature excess above a base value summed over each hour.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "count_days_cloud_cover_total_mean_gt_80pct",
        "dimensionless",
        "Number of days on which the mean total cloud cover was more than 80 percent.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_cloud_cover_total_mean_lt_20pct",
        "dimensionless",
        "Number of days on which the mean total cloud cover was less than 20 percent.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_cooling_degree",
        "dimensionless",
        "Number of days on which cooling was required.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_frost",
        "dimensionless",
        "Number of days on which the minimum air temperature fell below 0 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_heating_degree",
        "dimensionless",
        "Number of days on which heating was required.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_hot",
        "dimensionless",
        "Number of days on which the maximum air temperature reached at least 30 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_ice",
        "dimensionless",
        "Number of days on which the maximum air temperature stayed below 0 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_multiday_evaporation",
        "dimensionless",
        "Number of days covered by a multi-day evaporation total.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_precipitation",
        "dimensionless",
        "Number of days covered by a multi-day precipitation total.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_precipitation_amount_gt_0mm",
        "dimensionless",
        "Number of days with measurable precipitation within a multi-day total.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_snow_depth_new",
        "dimensionless",
        "Number of days covered by a multi-day fresh snow total.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_temperature_air_max_2m",
        "dimensionless",
        "Number of days covered by a multi-day maximum air temperature.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_temperature_air_min_2m",
        "dimensionless",
        "Number of days covered by a multi-day minimum air temperature.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_multiday_wind_movement",
        "dimensionless",
        "Number of days covered by a multi-day wind run total.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_0_1mm",
        "dimensionless",
        "Number of days on which at least 0.1 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_10mm",
        "dimensionless",
        "Number of days on which at least 10 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_1mm",
        "dimensionless",
        "Number of days on which at least 1 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_20mm",
        "dimensionless",
        "Number of days on which at least 20 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_2_5mm",
        "dimensionless",
        "Number of days on which at least 2.5 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_precipitation_amount_ge_5mm",
        "dimensionless",
        "Number of days on which at least 5 mm of precipitation fell.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_snow_cover_gt_50pct",
        "dimensionless",
        "Number of days on which the snow depth was more than 0 and more than 50 percent of the ground was covered "
        "by snow.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_snow_depth_ge_1cm",
        "dimensionless",
        "Number of days on which the snow depth reached at least 1 cm.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_snow_depth_ge_5cm",
        "dimensionless",
        "Number of days on which the snow depth reached at least 5 cm.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_days_summer",
        "dimensionless",
        "Number of days on which the maximum air temperature reached at least 25 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_temperature_air_min_2m_lt_minus_10c",
        "dimensionless",
        "Number of days on which the minimum air temperature fell below -10 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_tropical_night",
        "dimensionless",
        "Number of nights on which the minimum air temperature stayed at or above 20 degrees Celsius.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_valid_precipitation_amount",
        "dimensionless",
        "Number of days in the period carrying a valid precipitation observation.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_valid_snow_depth_new",
        "dimensionless",
        "Number of days in the period carrying a valid fresh snow observation.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_valid_sunshine_duration",
        "dimensionless",
        "Number of days in the period carrying a valid sunshine duration observation.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_valid_temperature_air_max_2m",
        "dimensionless",
        "Number of days in the period carrying a valid maximum air temperature observation.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_valid_temperature_air_mean_minmax_2m",
        "dimensionless",
        "Number of days in the period carrying a valid `temperature_air_mean_minmax_2m`, the mean of the day's "
        "maximum and minimum air temperature.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_valid_temperature_air_min_2m",
        "dimensionless",
        "Number of days in the period carrying a valid minimum air temperature observation.",
        aggregation="count",
    ),
    CanonicalParameter(
        "count_days_wind_speed_rolling_mean_max_ge_10_8mps",
        "dimensionless",
        "Number of days on which the highest rolling mean wind speed (`wind_speed_rolling_mean_max`) reached at "
        "least 10.8 m/s.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_wind_speed_rolling_mean_max_ge_20_8mps",
        "dimensionless",
        "Number of days on which the highest rolling mean wind speed (`wind_speed_rolling_mean_max`) reached at "
        "least 20.8 m/s.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_wind_speed_rolling_mean_max_ge_24_5mps",
        "dimensionless",
        "Number of days on which the highest rolling mean wind speed (`wind_speed_rolling_mean_max`) reached at "
        "least 24.5 m/s.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_days_wind_speed_rolling_mean_max_ge_28_5mps",
        "dimensionless",
        "Number of days on which the highest rolling mean wind speed (`wind_speed_rolling_mean_max`) reached at "
        "least 28.5 m/s.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_hours_cooling_degree",
        "dimensionless",
        "Number of hours during which cooling was required.",
        aggregation="count",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_dew",
        "dimensionless",
        "Number of days on which dew was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_fog",
        "dimensionless",
        "Number of days on which fog was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_glaze",
        "dimensionless",
        "Number of days on which glaze ice was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_graupel",
        "dimensionless",
        "Number of days on which graupel was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_hail",
        "dimensionless",
        "Number of days on which hail was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_hoar_frost",
        "dimensionless",
        "Number of days on which hoar frost was observed.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_storm_stormier_wind",
        "dimensionless",
        "Number of days with wind reaching at least Beaufort 8.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_storm_strong_wind",
        "dimensionless",
        "Number of days with wind reaching at least Beaufort 6.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "count_weather_type_thunder",
        "dimensionless",
        "Number of days on which thunder was heard.",
        aggregation="count",
        summary="heterogeneous",
    ),
    CanonicalParameter("discharge", "volume_per_time", "Volume of water passing the gauge per unit of time."),
    CanonicalParameter(
        "discharge_max", "volume_per_time", "Highest discharge observed over the period.", aggregation="max"
    ),
    CanonicalParameter("discharge_mean", "volume_per_time", "Mean discharge over the period.", aggregation="mean"),
    CanonicalParameter(
        "discharge_min", "volume_per_time", "Lowest discharge observed over the period.", aggregation="min"
    ),
    CanonicalParameter(
        "distance_river_gauge_height",
        "length_medium",
        "Difference between river and gauge height, as NOAA GHCN-Daily defines GAHT.",
    ),
    CanonicalParameter(
        "electric_conductivity",
        "conductivity",
        "Electrical conductivity of the water, a proxy for its dissolved salt content.",
    ),
    CanonicalParameter(
        "error_absolute_pressure_air_sea_level",
        "pressure",
        "Absolute error attached to the reported air pressure reduced to sea level (`pressure_air_sea_level`).",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "error_absolute_temperature_air_2m",
        "temperature_difference",
        "Absolute error attached to the reported air temperature, a temperature difference in kelvin.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "error_absolute_temperature_dew_point_2m",
        "temperature_difference",
        "Absolute error attached to the reported dew point, a temperature difference in kelvin.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "error_absolute_wind_direction",
        "angle",
        "Absolute error attached to the reported wind direction.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "error_absolute_wind_speed",
        "speed",
        "Absolute error attached to the reported wind speed.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "evaporation_amount",
        "precipitation",
        "Depth of water evaporated from the surface.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_corn_loamy_silt",
        "precipitation",
        "Depth of water evaporated from loamy silt under corn.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_corn_sand",
        "precipitation",
        "Depth of water evaporated from sand under corn.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_grass_loamy_silt",
        "precipitation",
        "Depth of water evaporated from loamy silt under grass.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_grass_sand",
        "precipitation",
        "Depth of water evaporated from sand under grass.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_multiday",
        "precipitation",
        "Depth of water evaporated over several days, reported as one total.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_winter_cereals_loamy_silt",
        "precipitation",
        "Depth of water evaporated from loamy silt under winter cereals.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evaporation_amount_winter_cereals_sand",
        "precipitation",
        "Depth of water evaporated from sand under winter cereals.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evapotranspiration_last_24h",
        "precipitation",
        "Water evaporated and transpired in the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evapotranspiration_potential_grass_fao",
        "precipitation",
        "Potential evapotranspiration over grass, totalled over the period, after the FAO reference method.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evapotranspiration_potential_grass_haude",
        "precipitation",
        "Potential evapotranspiration over grass, totalled over the period, after the Haude method.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "evapotranspiration_potential_last_24h",
        "precipitation",
        "Potential evapotranspiration in the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "flow_direction", "angle", "Direction the water current is flowing towards, clockwise from magnetic north."
    ),
    CanonicalParameter("flow_speed", "speed", "Speed at which the water is flowing past the gauge."),
    CanonicalParameter(
        "frozen_ground_layer_base", "length_short", "Depth below the surface at which the frozen layer ends."
    ),
    CanonicalParameter("frozen_ground_layer_thickness", "length_short", "Thickness of the frozen ground layer."),
    CanonicalParameter(
        "frozen_ground_layer_thickness_max_month",
        "length_short",
        "Greatest thickness the frozen ground layer reached during the month.",
        aggregation="max",
    ),
    CanonicalParameter(
        "frozen_ground_layer_top", "length_short", "Depth below the surface at which the frozen layer begins."
    ),
    CanonicalParameter("groundwater_level", "length_medium", "Level of the groundwater table."),
    CanonicalParameter(
        "heating_degree_day",
        "degree_day",
        "Heating degree days, the temperature shortfall below a base value summed over each day.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "humidity_relative",
        "fraction",
        "Relative humidity of the air, the fraction of the moisture it could hold at that temperature, where "
        "the source states no statistic or a reading at one moment; the stated mean is "
        "`humidity_relative_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "humidity_absolute",
        "mass_per_volume",
        "Absolute humidity, the mass of water vapour per volume of air.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "humidity_relative_max",
        "fraction",
        "Highest relative humidity over the period.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "humidity_relative_mean",
        "fraction",
        "Mean relative humidity of the air over the period, the fraction of the moisture it could hold at "
        "that temperature.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "humidity_relative_min",
        "fraction",
        "Lowest relative humidity over the period.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter("ice_on_water_thickness", "length_short", "Thickness of the ice covering the water surface."),
    CanonicalParameter(
        "leaf_wetness_duration",
        "duration",
        "Length of time during which the leaves of a plant were wet.",
        aggregation="sum",
    ),
    CanonicalParameter(
        "count_days_in_month", "dimensionless", "Number of days in the month the record covers.", aggregation="count"
    ),
    CanonicalParameter(
        "count_hours_in_month", "dimensionless", "Number of hours in the month the record covers.", aggregation="count"
    ),
    CanonicalParameter("oxygen_level", "concentration", "Concentration of oxygen dissolved in the water."),
    CanonicalParameter("ph_value", "dimensionless", "Acidity of the water on the pH scale."),
    # The phenological phases of the DWD phenology network. A value is the day on which the phase
    # was observed, as DWD's ``Jultag`` counts it (see ``_phase``), so these are dimensionless and
    # are left unclassified for interpolation: an onset date is an event at one plant at one
    # station, and the library has no notion of averaging two of them into a date that happened
    # at neither.
    CanonicalParameter(
        "phenology_activity_beginning",
        "dimensionless",
        _phase("on which the recorded farming activity began"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_activity_end",
        "dimensionless",
        _phase("on which the recorded farming activity ended"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_bleeding_first",
        "dimensionless",
        _phase("on which sap first bled from the pruned vine"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_bud_formation_beginning",
        "dimensionless",
        _phase("on which the terminal or flower bud of about half of the plants became visible"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_bud_swelling",
        "dimensionless",
        _phase("on which the buds first swelled noticeably"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_dough_ripeness_beginning",
        "dimensionless",
        _phase("on which the grain reached dough (wax-ripe) stage"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_emergence_beginning",
        "dimensionless",
        _phase("on which the plants or seedlings had broken through the soil"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_flowering_beginning",
        "dimensionless",
        _phase(
            "on which flowering began, as DWD defines it per plant: mostly the first flowers opened, for some plants "
            "the first pollen released, for a few a share of the flowers, ears, flower heads or plants (5%, for elder "
            "50%)"
        ),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_flowering_end",
        "dimensionless",
        _phase(
            "on which flowering was nearly over: about 95% of the flowers, of the stand (rapeseed) or of the "
            "inflorescences (grapevine) had faded"
        ),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_flowering_end_observation_area",
        "dimensionless",
        _phase("on which flowering ended across the whole observation area"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_flowering_general",
        "dimensionless",
        _phase(
            "on which about half of the flowers were open (for rye, the grasses and maize: about half of the ears, "
            "spike-like panicles, spikelets or plants releasing pollen)"
        ),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_fruit_ripe_first",
        "dimensionless",
        _phase("on which the first fruits were fully ripe"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_full_ripeness_beginning",
        "dimensionless",
        _phase("on which the crop reached full ripeness"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_grain_harvest_beginning",
        "dimensionless",
        _phase("on which the grain harvest began"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_grape_harvest",
        "dimensionless",
        _phase("on which the grapes were harvested"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_grape_picking_ripeness",
        "dimensionless",
        _phase("on which the grapes were ripe for picking"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_grape_ripeness_beginning",
        "dimensionless",
        _phase(
            "on which the berries began to soften and lighten (veraison), on about a quarter of the bunches or berries"
        ),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_harvest",
        "dimensionless",
        _phase("on which the crop was harvested"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_harvest_by_hand",
        "dimensionless",
        _phase("on which the harvest began with a scythe or a simple machine"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_hay_cut_first",
        "dimensionless",
        _phase("of the first cut of the grassland for hay"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_hay_cut_second",
        "dimensionless",
        _phase("of the second cut of the grassland for hay"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_hay_or_silage_cut_first",
        "dimensionless",
        _phase("of the first cut of the grassland for hay or silage"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_hay_or_silage_cut_second",
        "dimensionless",
        _phase("of the second cut of the grassland for hay or silage"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_heading_beginning",
        "dimensionless",
        _phase("on which the tips of the ears pushed out of the leaf sheaths on about half of the stems"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_height_growth_beginning",
        "dimensionless",
        _phase("on which about half of the plants had begun to grow in height"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_leaf_colouring_autumn",
        "dimensionless",
        _phase("on which about half of the leaves had taken on their autumn colour"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_leaf_fall_autumn",
        "dimensionless",
        _phase("on which about half of the leaves had fallen"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_leaf_formation_beginning",
        "dimensionless",
        _phase("on which about half of the plants had unfolded their first pair of leaves"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_leaf_unfolding_beginning",
        "dimensionless",
        _phase("on which the first leaves had unfolded (for the horse chestnut, the leaflets risen into a hand)"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_may_sprouting",
        "dimensionless",
        _phase("on which the May shoots of the conifer broke from the buds"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_milk_ripeness_beginning",
        "dimensionless",
        _phase("on which the grain reached milk ripeness"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_needle_colouring_autumn",
        "dimensionless",
        _phase("on which about half of the needles had taken on their autumn colour"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_needle_fall_autumn",
        "dimensionless",
        _phase("on which about half of the needles had fallen"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_needle_unfolding_beginning",
        "dimensionless",
        _phase("on which the first needle bundles unfolded"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_panicle_emergence_beginning",
        "dimensionless",
        _phase("on which the tips of the panicles pushed out of the leaf sheaths on about half of the stems"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_picking_ripeness_beginning",
        "dimensionless",
        _phase("on which the fruit was first ripe for picking"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_planting_beginning",
        "dimensionless",
        _phase("on which planting out of the crop began"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_rosette_formation_beginning",
        "dimensionless",
        _phase("on which about half of the plants had formed the fourth leaf of the rosette"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_shooting_beginning",
        "dimensionless",
        _phase("on which about half of the plants were elongating clearly and the first stem node was palpable"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_silage_cut_first",
        "dimensionless",
        _phase("of the first cut of the grassland for silage"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_silage_cut_second",
        "dimensionless",
        _phase("of the second cut of the grassland for silage"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_silage_harvest_beginning",
        "dimensionless",
        _phase("on which the silage harvest began"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_silk_emergence_beginning",
        "dimensionless",
        _phase("on which the female inflorescences, with long silks, appeared on about half of the maize plants"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_sowing_beginning",
        "dimensionless",
        _phase("on which sowing or drilling of the crop began"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_sprouting_beginning",
        "dimensionless",
        _phase("on which the first buds broke open, for most plants with the first leaf green visible"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_st_johns_sprouting",
        "dimensionless",
        _phase("on which the midsummer (St. John's) shoot appeared"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_stand_closed",
        "dimensionless",
        _phase("on which about half of the plants touched across the rows"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_tassel_tip_visible",
        "dimensionless",
        _phase("on which the tassel became visible on about half of the maize plants"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_turning_green_beginning",
        "dimensionless",
        _phase("on which about a quarter of the grassland showed fresh green"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "phenology_yellow_ripeness_beginning",
        "dimensionless",
        _phase("on which the crop reached yellow ripeness"),
        aggregation="date",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "pollen_load_alder",
        "dimensionless",
        _pollen("alder (Erle)"),
    ),
    CanonicalParameter(
        "pollen_load_ash",
        "dimensionless",
        _pollen("ash (Esche)"),
    ),
    CanonicalParameter(
        "pollen_load_birch",
        "dimensionless",
        _pollen("birch (Birke)"),
    ),
    CanonicalParameter(
        "pollen_load_grass",
        "dimensionless",
        _pollen("grass (Gräser)"),
    ),
    CanonicalParameter(
        "pollen_load_hazel",
        "dimensionless",
        _pollen("hazel (Hasel)"),
    ),
    CanonicalParameter(
        "pollen_load_mugwort",
        "dimensionless",
        _pollen("mugwort (Beifuß)"),
    ),
    CanonicalParameter(
        "pollen_load_ragweed",
        "dimensionless",
        _pollen("ragweed (Ambrosia)"),
    ),
    CanonicalParameter(
        "pollen_load_rye",
        "dimensionless",
        _pollen("rye (Roggen)"),
    ),
    CanonicalParameter(
        "precipitation_duration",
        "duration",
        "Length of time during which precipitation fell.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_form",
        "dimensionless",
        "Coded form of the precipitation, such as rain, snow or freezing rain.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "precipitation_intensity_mean",
        "precipitation_intensity",
        "Mean rate at which precipitation fell over the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="mean",
    ),
    CanonicalParameter(
        "precipitation_type_flags",
        "dimensionless",
        "Set of precipitation types observed at once, as a bit per type rather than a single code.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "precipitation_amount",
        "precipitation",
        "Depth of precipitation collected over the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_day",
        "precipitation",
        "Depth of precipitation collected during the daytime hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_droplet",
        "precipitation",
        "Depth of precipitation measured by the droplet sensor of the gauge.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_12h",
        "precipitation",
        "Depth of precipitation collected over the preceding 12 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_15h",
        "precipitation",
        "Depth of precipitation collected over the preceding 15 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_18h",
        "precipitation",
        "Depth of precipitation collected over the preceding 18 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_1h",
        "precipitation",
        "Depth of precipitation collected over the preceding hour.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_21h",
        "precipitation",
        "Depth of precipitation collected over the preceding 21 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_24h",
        "precipitation",
        "Depth of precipitation collected over the preceding 24 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_3h",
        "precipitation",
        "Depth of precipitation collected over the preceding 3 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_6h",
        "precipitation",
        "Depth of precipitation collected over the preceding 6 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_last_9h",
        "precipitation",
        "Depth of precipitation collected over the preceding 9 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_liquid",
        "precipitation",
        "Depth of the liquid part of the precipitation.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_liquid_last_6h",
        "precipitation",
        "Depth of the liquid part of the precipitation over the preceding 6 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_liquid_significant_weather_last_1h",
        "precipitation",
        "Depth of liquid precipitation from significant weather in the preceding hour.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_max",
        "precipitation",
        "Greatest precipitation depth recorded in any single interval of the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="max",
    ),
    CanonicalParameter(
        "precipitation_amount_max_30min",
        "precipitation",
        "Greatest precipitation depth recorded in any 30 minutes of the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="max",
    ),
    CanonicalParameter(
        "precipitation_amount_multiday",
        "precipitation",
        "Depth of precipitation over several days, reported as one total.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_night",
        "precipitation",
        "Depth of precipitation collected during the night hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_normal",
        "precipitation",
        "Climatological normal of the precipitation amount for the period.",
        interpolation="heterogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_rocker",
        "precipitation",
        "Depth of precipitation measured by the tipping-bucket sensor of the gauge.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_since_last_routine_report",
        "precipitation",
        "Depth of precipitation since the last routine METAR, as the precipitation group of the report kept for "
        "the hour gives it: a running total, which a routine report holds for the whole hour and a special report "
        "(SPECI) for the part that had fallen when it was filed, not the amount of a fixed clock hour.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_significant_weather_last_12h",
        "precipitation",
        "Depth of precipitation from significant weather over the preceding 12 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_significant_weather_last_1h",
        "precipitation",
        "Depth of precipitation from significant weather over the preceding hour.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_significant_weather_last_24h",
        "precipitation",
        "Depth of precipitation from significant weather over the preceding 24 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_significant_weather_last_3h",
        "precipitation",
        "Depth of precipitation from significant weather over the preceding 3 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_significant_weather_last_6h",
        "precipitation",
        "Depth of precipitation from significant weather over the preceding 6 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_amount_water_year",
        "precipitation",
        "Depth of precipitation accumulated since the start of the water year (1 October) up to the stamp of the row, "
        "a running total that falls back to 0 at the start of the next one.",
        aggregation="sum",
    ),
    CanonicalParameter(
        "precipitation_index",
        "dimensionless",
        "Coded indicator of whether precipitation occurred.",
        aggregation="occurrence",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "precipitation_intensity",
        "precipitation_intensity",
        "Rate at which precipitation is falling, where the source states no statistic or a reading at one "
        "moment; the stated mean is `precipitation_intensity_mean`.",
        interpolation="heterogeneous",
        zero_inflated=True,
    ),
    CanonicalParameter(
        "pressure_air_sea_level",
        "pressure",
        "Air pressure reduced to mean sea level, so that stations at different heights compare, where the "
        "source states no statistic or a reading at one moment; the stated mean is "
        "`pressure_air_sea_level_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "pressure_air_sea_level_max",
        "pressure",
        "Highest air pressure reduced to mean sea level over the period, so that stations at different heights "
        "compare.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "pressure_air_sea_level_mean",
        "pressure",
        "Mean air pressure reduced to mean sea level over the period, so that stations at different heights compare.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "pressure_air_sea_level_min",
        "pressure",
        "Lowest air pressure reduced to mean sea level over the period, so that stations at different heights compare.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "pressure_air_site",
        "pressure",
        "Air pressure as measured at station height, where the source states no statistic or a reading at one"
        " moment; the stated mean is `pressure_air_site_mean`.",
        interpolation="homogeneous",
        barometric=True,
    ),
    CanonicalParameter(
        "pressure_air_site_delta_last_3h",
        "pressure",
        "Change in air pressure at station height over the preceding 3 hours.",
        interpolation="homogeneous",
        aggregation="change",
    ),
    CanonicalParameter(
        "pressure_air_site_max",
        "pressure",
        "Highest air pressure at station height over the period.",
        interpolation="homogeneous",
        barometric=True,
        aggregation="max",
    ),
    CanonicalParameter(
        "pressure_air_site_mean",
        "pressure",
        "Mean air pressure as measured at station height over the period.",
        interpolation="homogeneous",
        barometric=True,
        aggregation="mean",
    ),
    CanonicalParameter(
        "pressure_air_site_min",
        "pressure",
        "Lowest air pressure at station height over the period.",
        interpolation="homogeneous",
        barometric=True,
        aggregation="min",
    ),
    CanonicalParameter(
        "pressure_air_site_reduced",
        "pressure",
        "Air pressure reduced to mean sea level with the temperature profile of the standard atmosphere, the "
        "altimeter setting, not with the temperatures the station observed as `pressure_air_sea_level` is.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "pressure_vapor",
        "pressure",
        "Partial pressure of water vapour in the air, where the source states no statistic or a reading at "
        "one moment; the stated mean is `pressure_vapor_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "pressure_vapor_mean",
        "pressure",
        "Mean partial pressure of water vapour in the air over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "probability_drizzle_last_12h",
        "fraction",
        "Probability of drizzle over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_drizzle_last_1h",
        "fraction",
        "Probability of drizzle over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_drizzle_last_6h",
        "fraction",
        "Probability of drizzle over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_fog_last_12h",
        "fraction",
        "Probability of fog over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_fog_last_1h",
        "fraction",
        "Probability of fog over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_fog_last_24h",
        "fraction",
        "Probability of fog over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_fog_last_6h",
        "fraction",
        "Probability of fog over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_convective_last_12h",
        "fraction",
        "Probability of convective precipitation over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_convective_last_1h",
        "fraction",
        "Probability of convective precipitation over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_convective_last_6h",
        "fraction",
        "Probability of convective precipitation over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_freezing_last_12h",
        "fraction",
        "Probability of freezing precipitation over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_freezing_last_1h",
        "fraction",
        "Probability of freezing precipitation over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_freezing_last_6h",
        "fraction",
        "Probability of freezing precipitation over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_0mm_last_12h",
        "fraction",
        "Probability that more than 0.0 mm of precipitation fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_0mm_last_24h",
        "fraction",
        "Probability that more than 0.0 mm of precipitation fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_0mm_last_6h",
        "fraction",
        "Probability that more than 0.0 mm of precipitation fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_1mm_last_1h",
        "fraction",
        "Probability that more than 0.1 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_2mm_last_12h",
        "fraction",
        "Probability that more than 0.2 mm of precipitation fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_2mm_last_1h",
        "fraction",
        "Probability that more than 0.2 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_2mm_last_24h",
        "fraction",
        "Probability that more than 0.2 mm of precipitation fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_2mm_last_6h",
        "fraction",
        "Probability that more than 0.2 mm of precipitation fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_3mm_last_1h",
        "fraction",
        "Probability that more than 0.3 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_5mm_last_1h",
        "fraction",
        "Probability that more than 0.5 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_0_7mm_last_1h",
        "fraction",
        "Probability that more than 0.7 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_10mm_last_1h",
        "fraction",
        "Probability that more than 10 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_15mm_last_1h",
        "fraction",
        "Probability that more than 15 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_1mm_last_12h",
        "fraction",
        "Probability that more than 1 mm of precipitation fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_1mm_last_1h",
        "fraction",
        "Probability that more than 1 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_1mm_last_24h",
        "fraction",
        "Probability that more than 1 mm of precipitation fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_1mm_last_6h",
        "fraction",
        "Probability that more than 1 mm of precipitation fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_25mm_last_1h",
        "fraction",
        "Probability that more than 25 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_2mm_last_1h",
        "fraction",
        "Probability that more than 2 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_3mm_last_1h",
        "fraction",
        "Probability that more than 3 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_5mm_last_12h",
        "fraction",
        "Probability that more than 5 mm of precipitation fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_5mm_last_1h",
        "fraction",
        "Probability that more than 5 mm of precipitation fell over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_5mm_last_24h",
        "fraction",
        "Probability that more than 5 mm of precipitation fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_amount_gt_5mm_last_6h",
        "fraction",
        "Probability that more than 5 mm of precipitation fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_last_12h",
        "fraction",
        "Probability of precipitation of any kind over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_last_1h",
        "fraction",
        "Probability of precipitation of any kind over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_last_24h",
        "fraction",
        "Probability of precipitation of any kind over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_last_6h",
        "fraction",
        "Probability of precipitation of any kind over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_liquid_last_12h",
        "fraction",
        "Probability of liquid precipitation over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_liquid_last_1h",
        "fraction",
        "Probability of liquid precipitation over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_liquid_last_6h",
        "fraction",
        "Probability of liquid precipitation over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_solid_last_12h",
        "fraction",
        "Probability of solid precipitation over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_solid_last_1h",
        "fraction",
        "Probability of solid precipitation over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_solid_last_6h",
        "fraction",
        "Probability of solid precipitation over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_stratiform_last_12h",
        "fraction",
        "Probability of stratiform precipitation over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_stratiform_last_1h",
        "fraction",
        "Probability of stratiform precipitation over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_precipitation_stratiform_last_6h",
        "fraction",
        "Probability of stratiform precipitation over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_5cm_last_6h",
        "fraction",
        "Probability that more than 5 cm of fresh snow fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_10cm_last_6h",
        "fraction",
        "Probability that more than 10 cm of fresh snow fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_20cm_last_6h",
        "fraction",
        "Probability that more than 20 cm of fresh snow fell over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_5cm_last_12h",
        "fraction",
        "Probability that more than 5 cm of fresh snow fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_10cm_last_12h",
        "fraction",
        "Probability that more than 10 cm of fresh snow fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_30cm_last_12h",
        "fraction",
        "Probability that more than 30 cm of fresh snow fell over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_10cm_last_24h",
        "fraction",
        "Probability that more than 10 cm of fresh snow fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_30cm_last_24h",
        "fraction",
        "Probability that more than 30 cm of fresh snow fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_snow_depth_new_gt_50cm_last_24h",
        "fraction",
        "Probability that more than 50 cm of fresh snow fell over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_sunshine_duration_relative_gt_0pct_last_24h",
        "fraction",
        "Probability that sunshine lasted more than 0 % of the possible duration over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_sunshine_duration_relative_gt_30pct_last_24h",
        "fraction",
        "Probability that sunshine lasted more than 30 % of the possible duration over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_sunshine_duration_relative_gt_60pct_last_24h",
        "fraction",
        "Probability that sunshine lasted more than 60 % of the possible duration over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_thunder_last_12h",
        "fraction",
        "Probability of thunderstorm over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_thunder_last_1h",
        "fraction",
        "Probability of thunderstorm over the preceding hour.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_thunder_last_24h",
        "fraction",
        "Probability of thunderstorm over the preceding 24 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_thunder_last_6h",
        "fraction",
        "Probability of thunderstorm over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_visibility_below_1000m",
        "fraction",
        "Probability that visibility falls below 1000 m.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_25kn_last_12h",
        "fraction",
        "Probability of a wind gust reaching 25 kn or more over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_25kn_last_6h",
        "fraction",
        "Probability of a wind gust reaching 25 kn or more over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_40kn_last_12h",
        "fraction",
        "Probability of a wind gust reaching 40 kn or more over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_40kn_last_6h",
        "fraction",
        "Probability of a wind gust reaching 40 kn or more over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_55kn_last_12h",
        "fraction",
        "Probability of a wind gust reaching 55 kn or more over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "probability_wind_gust_ge_55kn_last_6h",
        "fraction",
        "Probability of a wind gust reaching 55 kn or more over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="probability",
    ),
    CanonicalParameter(
        "quality",
        "dimensionless",
        "Quality mark the source publishes for the values in the same dataset. It is not requested as a "
        "parameter: it is returned in the `quality_flags` column of the values next to the readings it "
        "qualifies, as the string the source writes. The codes are the provider's own and do not "
        "compare between providers -- DWD observation carries its `qn` codes, where a larger number is "
        "a more thorough check. See the provider's page for what its codes mean.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "quality_3",
        "dimensionless",
        "Quality flag for the 3-hourly maximum wind gust reported in the same dataset.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "quality_6",
        "dimensionless",
        "Quality flag for the 6-hourly maximum wind gust reported in the same dataset.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "quality_general",
        "dimensionless",
        "Quality flag published by the source, applying to the dataset as a whole.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "quality_precipitation",
        "dimensionless",
        "Quality flag published by the source for `precipitation` in the same dataset.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "quality_wind",
        "dimensionless",
        "Quality flag published by the source for `wind` in the same dataset.",
        quality_flag=True,
        aggregation="code",
    ),
    CanonicalParameter(
        "radiation_global",
        "energy_per_area",
        "Global radiation received on a horizontal surface, accumulated as energy over the interval.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_global_intensity_mean",
        "power_per_area",
        "Mean global irradiance on a horizontal surface over the period, reported as power rather than energy.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "radiation_global_relative_last_1h",
        "fraction",
        "Global radiation over the preceding hour relative to the radiation at the top of the atmosphere in that "
        "hour, a clearness index.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "radiation_global_uncertainty",
        "energy_per_area",
        "Uncertainty attached to the reported global radiation.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "radiation_long_wave_net_last_3h",
        "energy_per_area",
        "Net long-wave radiation balance over the preceding 3 hours: the long-wave radiation the surface "
        "receives from the sky minus the one it emits, positive downward into the surface and mostly negative.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_short_wave_net_last_3h",
        "energy_per_area",
        "Net short-wave radiation balance over the preceding 3 hours: the short-wave radiation the surface "
        "absorbs, the incoming minus the reflected, positive downward into the surface.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_sky_long_wave",
        "energy_per_area",
        "Downward long-wave radiation from the sky, accumulated as energy over the interval.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_sky_long_wave_intensity_mean",
        "power_per_area",
        "Mean downward long-wave irradiance from the sky over the period, reported as power.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "radiation_sky_short_wave_diffuse",
        "energy_per_area",
        "Diffuse short-wave radiation from the sky, accumulated as energy over the interval.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_sky_short_wave_diffuse_intensity_mean",
        "power_per_area",
        "Mean diffuse short-wave irradiance from the sky over the period, reported as power.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "radiation_sky_short_wave_direct_perpendicular",
        "energy_per_area",
        "Direct short-wave radiation from the sun on a plane perpendicular to the sun's rays (direct normal "
        "irradiation, what a pyrheliometer on a sun tracker measures), accumulated as energy over the interval. It is "
        "no component on a horizontal surface and can exceed the global radiation of the same interval: multiplied "
        "by the cosine of the solar zenith angle at the middle of the interval it approximates that.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "radiation_sky_short_wave_direct_perpendicular_intensity_mean",
        "power_per_area",
        "Mean direct short-wave irradiance from the sun on a plane perpendicular to the sun's rays (direct normal "
        "irradiance, what a pyrheliometer measures) over the period, reported as power. It is no component on a "
        "horizontal surface and can exceed the global irradiance, most often with a clear sky and a low sun: "
        "multiply it by the cosine of the solar zenith angle for that.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "road_surface_condition",
        "dimensionless",
        "Coded condition of the road surface as a road station reports it: the codes of BUFR table 0 20 241 "
        "(0 dry, 1 moist, 2 wet, 3 rime, 4 snow, 5 ice, 6 glaze, 7 not dry). The forecast of DWD's SWSMOS has "
        "other codes and is `road_surface_condition_forecast`.",
        aggregation="code",
    ),
    CanonicalParameter(
        "road_surface_condition_forecast",
        "dimensionless",
        "Coded condition of the road surface as a road weather model forecasts it: the codes of DWD's SWSMOS "
        "(1 dry, 2 moist, 3 snow, 4 hoar frost, 5 freezing wetness, 6 glaze ice), which are not those of the "
        "road stations' `road_surface_condition` (0 dry, 1 moist, 2 wet, ...).",
        aggregation="code",
    ),
    CanonicalParameter(
        "snow_cover",
        "fraction",
        "Fraction of the ground that is covered by snow.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "snow_depth",
        "length_short",
        "Depth of the snow lying on the ground, where the source states no statistic or a reading at one "
        "moment; the stated mean is `snow_depth_mean`, the sum of the daily depths `snow_depth_sum`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "snow_depth_mean",
        "length_short",
        "Mean depth of the snow lying on the ground over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "snow_depth_sampled",
        "length_short",
        "Depth of the snow cut out as a sample to measure its water equivalent.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "snow_depth_sum",
        "length_day",
        "Sum of the daily depths of the snow lying on the ground over the days of the period, in cm times days.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_manual",
        "length_short",
        "Depth of the snow lying on the ground, from manual observation.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "snow_depth_max",
        "length_short",
        "Greatest snow depth over the period.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "snow_depth_new",
        "length_short",
        "Depth of snow that fell during the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_last_3h",
        "length_short",
        "Depth of snow that fell over the preceding 3 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_last_6h",
        "length_short",
        "Depth of snow that fell over the preceding 6 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_last_12h",
        "length_short",
        "Depth of snow that fell over the preceding 12 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_last_24h",
        "length_short",
        "Depth of snow that fell over the preceding 24 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_max",
        "length_short",
        "Greatest depth of fresh snow recorded over the period.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="max",
    ),
    CanonicalParameter(
        "snow_depth_new_multiday",
        "length_short",
        "Depth of fresh snow over several days, reported as one total.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "snow_depth_new_normal",
        "length_short",
        "Climatological normal of the fresh snow total for the period.",
        interpolation="heterogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "soil_moisture_corn_loamy_silt_00cm_60cm",
        "fraction",
        "Soil moisture in loamy silt under corn, between the surface and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_corn_loamy_silt_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_corn_sand_00cm_60cm",
        "fraction",
        "Soil moisture in sand under corn, between the surface and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is `soil_moisture_mean_corn_sand_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_00cm_10cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between the surface and 10 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_00cm_10cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_00cm_60cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between the surface and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_10cm_20cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between 10 cm and 20 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_10cm_20cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_20cm_30cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between 20 cm and 30 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_20cm_30cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_30cm_40cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between 30 cm and 40 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_30cm_40cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_40cm_50cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between 40 cm and 50 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_40cm_50cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_loamy_silt_50cm_60cm",
        "fraction",
        "Soil moisture in loamy silt under grass, between 50 cm and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_grass_loamy_silt_50cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_grass_sand_00cm_60cm",
        "fraction",
        "Soil moisture in sand under grass, between the surface and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is `soil_moisture_mean_grass_sand_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_mean_corn_loamy_silt_00cm_60cm",
        "fraction",
        "Mean soil moisture in loamy silt under corn, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_corn_sand_00cm_60cm",
        "fraction",
        "Mean soil moisture in sand under corn, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_00cm_10cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between the surface and 10 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_00cm_60cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_10cm_20cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between 10 cm and 20 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_20cm_30cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between 20 cm and 30 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_30cm_40cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between 30 cm and 40 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_40cm_50cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between 40 cm and 50 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_loamy_silt_50cm_60cm",
        "fraction",
        "Mean soil moisture in loamy silt under grass, between 50 cm and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_grass_sand_00cm_60cm",
        "fraction",
        "Mean soil moisture in sand under grass, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm",
        "fraction",
        "Mean soil moisture in loamy silt under winter cereals, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_mean_winter_cereals_sand_00cm_60cm",
        "fraction",
        "Mean soil moisture in sand under winter cereals, between the surface and 60 cm over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "soil_moisture_winter_cereals_loamy_silt_00cm_60cm",
        "fraction",
        "Soil moisture in loamy silt under winter cereals, between the surface and 60 cm, where the source "
        "states no statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_moisture_winter_cereals_sand_00cm_60cm",
        "fraction",
        "Soil moisture in sand under winter cereals, between the surface and 60 cm, where the source states no "
        "statistic or a reading at one moment; the stated mean is "
        "`soil_moisture_mean_winter_cereals_sand_00cm_60cm`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "soil_state_index",
        "dimensionless",
        "Coded state of the ground surface, such as dry, moist, frozen or snow-covered.",
        aggregation="code",
        summary="homogeneous",
    ),
    CanonicalParameter("stage", "length_medium", "Water level at the gauge, measured against the gauge datum."),
    CanonicalParameter(
        "stage_max", "length_medium", "Highest water level at the gauge over the period.", aggregation="max"
    ),
    CanonicalParameter(
        "stage_mean", "length_medium", "Mean water level at the gauge over the period.", aggregation="mean"
    ),
    CanonicalParameter(
        "stage_min", "length_medium", "Lowest water level at the gauge over the period.", aggregation="min"
    ),
    CanonicalParameter("sun_zenith_angle", "angle", "Angle between the sun and the vertical."),
    CanonicalParameter(
        "sunshine_duration",
        "duration",
        "Length of time during which the direct solar irradiance exceeded 120 W/m² (WMO's threshold).",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "sunshine_duration_last_3h",
        "duration",
        "Length of time during which the direct solar irradiance exceeded 120 W/m² (WMO's threshold) "
        "in the preceding 3 hours.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "sunshine_duration_normal",
        "duration",
        "Climatological normal of the sunshine duration for the period.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "sunshine_duration_relative",
        "fraction",
        "Sunshine duration as a fraction of the longest possible for the location and date.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "sunshine_duration_relative_last_24h",
        "fraction",
        "Relative sunshine duration over the preceding 24 hours.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "sunshine_duration_uncertainty",
        "duration",
        "Uncertainty attached to the reported sunshine duration.",
        aggregation="uncertainty",
    ),
    CanonicalParameter(
        "sunshine_duration_yesterday",
        "duration",
        "Length of time during which the direct solar irradiance exceeded 120 W/m² (WMO's threshold) "
        "on the previous day.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "temperature_air",
        "temperature",
        "Air temperature at a height above ground that the name does not state, where the source states no "
        "statistic or a reading at one moment: the source's sensor stands elsewhere than at the 2 m of "
        "`temperature_air_2m`, or the source states no height.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
    ),
    CanonicalParameter(
        "temperature_air_0_05m",
        "temperature",
        "Air temperature at 0.05 m above ground.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_air_0_1m",
        "temperature",
        "Air temperature at 0.1 m above ground.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_air_2m",
        "temperature",
        "Air temperature at 2 m above ground, the standard screen height.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
    ),
    CanonicalParameter(
        "temperature_air_max",
        "temperature",
        "Maximum air temperature at a height above ground that the name does not state, over the interval of the row: "
        "the source's sensor stands elsewhere than at the 2 m of `temperature_air_max_2m`, or the source states no "
        "height.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_0_05m",
        "temperature",
        "Maximum air temperature at 0.05 m above ground.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m",
        "temperature",
        "Maximum air temperature at 2 m above ground.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m_last_12h",
        "temperature",
        "Maximum air temperature at 2 m above ground over the preceding 12 hours.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m_last_24h",
        "temperature",
        "Maximum air temperature at 2 m above ground over the preceding 24 hours.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m_mean",
        "temperature",
        "Mean of the daily maximum air temperature at 2 m above ground over the period.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean_of_max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m_multiday",
        "temperature",
        "Maximum air temperature at 2 m above ground, covering several days where a station did not report daily.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_max_2m_yesterday",
        "temperature",
        "Maximum air temperature at 2 m above ground on the previous day.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_air_mean",
        "temperature",
        "Mean air temperature at a height above ground that the name does not state, over the interval of the row: "
        "the source's sensor stands elsewhere than at the 2 m of `temperature_air_mean_2m`, or the source states no "
        "height.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_0_05m",
        "temperature",
        "Mean air temperature at 0.05 m above ground.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_grass_height",
        "temperature",
        "Mean air temperature at grass height, 5 to 20 cm above ground.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_2m",
        "temperature",
        "Mean air temperature at 2 m above ground.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_2m_last_24h",
        "temperature",
        "Mean air temperature at 2 m above ground over the preceding 24 hours.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_2m_yesterday",
        "temperature",
        "Mean air temperature at 2 m above ground on the previous day.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_minmax_2m",
        "temperature",
        "Mean air temperature at 2 m above ground computed as the average of the maximum and the minimum of the "
        "day, (max + min) / 2, not a mean of readings through the day like `temperature_air_mean_2m`; of a "
        "month, the mean of those daily values.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_mean_minmax_2m_normal",
        "temperature",
        "Climatological normal of the mean air temperature at 2 m above ground, built from the mean of the daily "
        "values of `temperature_air_mean_minmax_2m`, (max + min) / 2.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_air_min",
        "temperature",
        "Minimum air temperature at a height above ground that the name does not state, over the interval of the row: "
        "the source's sensor stands elsewhere than at the 2 m of `temperature_air_min_2m`, or the source states no "
        "height.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_0_05m",
        "temperature",
        "Minimum air temperature at 0.05 m above ground.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_0_05m_last_12h",
        "temperature",
        "Minimum air temperature at 0.05 m above ground over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_0_05m_night",
        "temperature",
        "Minimum air temperature at 0.05 m above ground over the night, from 18 UTC of the previous day to 06 UTC.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_0_05m_yesterday",
        "temperature",
        "Minimum air temperature at 0.05 m above ground on the previous day.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m",
        "temperature",
        "Minimum air temperature at 2 m above ground.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m_last_12h",
        "temperature",
        "Minimum air temperature at 2 m above ground over the preceding 12 hours.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m_last_24h",
        "temperature",
        "Minimum air temperature at 2 m above ground over the preceding 24 hours.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m_mean",
        "temperature",
        "Mean of the daily minimum air temperature at 2 m above ground over the period.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="mean_of_min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m_multiday",
        "temperature",
        "Minimum air temperature at 2 m above ground, covering several days where a station did not report daily.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_air_min_2m_yesterday",
        "temperature",
        "Minimum air temperature at 2 m above ground on the previous day.",
        interpolation="homogeneous",
        lapse_rate=_AIR_TEMPERATURE_LAPSE_RATE,
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_concrete_max_0m",
        "temperature",
        "Maximum temperature at the surface of a concrete slab.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_concrete_mean_0m",
        "temperature",
        "Mean temperature at the surface of a concrete slab.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_concrete_min_0m",
        "temperature",
        "Minimum temperature at the surface of a concrete slab.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_dew_point",
        "temperature",
        "Dew point at a height above ground that the name does not state, at a moment: the source's sensor stands "
        "elsewhere than at the 2 m of `temperature_dew_point_2m`, or the source states no height.",
        interpolation="homogeneous",
        lapse_rate=_DEW_POINT_LAPSE_RATE,
    ),
    CanonicalParameter(
        "temperature_dew_point_2m",
        "temperature",
        "Dew point at 2 m above ground at a moment, the temperature at which the air would saturate.",
        interpolation="homogeneous",
        lapse_rate=_DEW_POINT_LAPSE_RATE,
    ),
    CanonicalParameter(
        "temperature_dew_point_mean_2m",
        "temperature",
        "Dew point at 2 m above ground, the temperature at which the air would become saturated.",
        interpolation="homogeneous",
        lapse_rate=_DEW_POINT_LAPSE_RATE,
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_humidex",
        "temperature",
        "Humidex, the apparent temperature combining air temperature and humidity.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_radiant_2m",
        "temperature",
        "Radiant temperature at 2 m above ground, the temperature a body feels from surrounding surfaces.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_0_02m",
        "temperature",
        "Soil temperature at 0.02 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_0_05m",
        "temperature",
        "Soil temperature at 0.05 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_0_1m",
        "temperature",
        "Soil temperature at 0.1 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_0_2m",
        "temperature",
        "Soil temperature at 0.2 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_0_5m",
        "temperature",
        "Soil temperature at 0.5 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_1m",
        "temperature",
        "Soil temperature at 1 m depth.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_soil_2m", "temperature", "Soil temperature at 2 m depth.", interpolation="homogeneous"
    ),
    CanonicalParameter(
        "temperature_soil_max_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_2m",
        "temperature",
        "Maximum soil temperature at 2 m depth.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_ground_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_bare_muck_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_brome_grass_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_fallow_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_grass_muck_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_sod_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_straw_mulch_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_0_05m",
        "temperature",
        "Maximum soil temperature at 0.05 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_0_1m",
        "temperature",
        "Maximum soil temperature at 0.1 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_0_2m",
        "temperature",
        "Maximum soil temperature at 0.2 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_0_5m",
        "temperature",
        "Maximum soil temperature at 0.5 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_1_5m",
        "temperature",
        "Maximum soil temperature at 1.5 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_1_8m",
        "temperature",
        "Maximum soil temperature at 1.8 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_max_unknown_1m",
        "temperature",
        "Maximum soil temperature at 1 m depth in soil with an unrecorded surface cover.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_02m",
        "temperature",
        "Mean soil temperature at 0.02 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_05m",
        "temperature",
        "Mean soil temperature at 0.05 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_1m",
        "temperature",
        "Mean soil temperature at 0.1 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_2m",
        "temperature",
        "Mean soil temperature at 0.2 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_3m",
        "temperature",
        "Mean soil temperature at 0.3 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_0_5m",
        "temperature",
        "Mean soil temperature at 0.5 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_1m",
        "temperature",
        "Mean soil temperature at 1 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_2m",
        "temperature",
        "Mean soil temperature at 2 m depth.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_loamy_sand_0_05m",
        "temperature",
        "Mean soil temperature at 0.05 m depth in loamy sand without vegetation cover.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_mean_loamy_silt_0_05m",
        "temperature",
        "Mean soil temperature at 0.05 m depth in loamy silt without vegetation cover.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_soil_min_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_2m",
        "temperature",
        "Minimum soil temperature at 2 m depth.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_ground_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_bare_muck_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in muck soil without vegetation cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_brome_grass_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil with a brome grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_fallow_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in fallow soil.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_grass_muck_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in muck soil with a grass cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_sod_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil with a sod cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_straw_mulch_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil with a straw mulch cover.",
        interpolation="homogeneous",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_0_05m",
        "temperature",
        "Minimum soil temperature at 0.05 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_0_1m",
        "temperature",
        "Minimum soil temperature at 0.1 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_0_2m",
        "temperature",
        "Minimum soil temperature at 0.2 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_0_5m",
        "temperature",
        "Minimum soil temperature at 0.5 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_1_5m",
        "temperature",
        "Minimum soil temperature at 1.5 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_1_8m",
        "temperature",
        "Minimum soil temperature at 1.8 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_soil_min_unknown_1m",
        "temperature",
        "Minimum soil temperature at 1 m depth in soil with an unrecorded surface cover.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_surface",
        "temperature",
        "Temperature of the ground surface.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_surface_mean",
        "temperature",
        "Mean temperature of a surface (the ground, or the grass on it) as a probe lying on it reads it.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter("temperature_water", "temperature", "Temperature of the water."),
    CanonicalParameter(
        "temperature_water_evaporation_pan_max",
        "temperature",
        "Highest water temperature in the evaporation pan over the period.",
        aggregation="max",
    ),
    CanonicalParameter(
        "temperature_water_evaporation_pan_min",
        "temperature",
        "Lowest water temperature in the evaporation pan over the period.",
        aggregation="min",
    ),
    CanonicalParameter(
        "temperature_water_max", "temperature", "Highest water temperature over the period.", aggregation="max"
    ),
    CanonicalParameter(
        "temperature_water_mean", "temperature", "Mean water temperature over the period.", aggregation="mean"
    ),
    CanonicalParameter(
        "temperature_water_min", "temperature", "Lowest water temperature over the period.", aggregation="min"
    ),
    CanonicalParameter(
        "temperature_wet_ice_formation",
        "dimensionless",
        "Whether ice had formed on the thermometer during the wet bulb measurement.",
        aggregation="code",
    ),
    CanonicalParameter(
        "temperature_wet_2m",
        "temperature",
        "Wet-bulb temperature at 2 m above ground.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "temperature_wet_mean_2m",
        "temperature",
        "Mean wet-bulb temperature at 2 m above ground.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "temperature_wind_chill",
        "temperature",
        "Wind chill, the temperature the air feels like once wind is accounted for.",
        interpolation="homogeneous",
    ),
    CanonicalParameter("thawing_thickness_bare_ground", "length_short", "Depth to which bare ground has thawed."),
    CanonicalParameter(
        "thawing_thickness_bare_ground_max_month",
        "length_short",
        "Greatest depth to which bare ground thawed during the month.",
        aggregation="max",
    ),
    CanonicalParameter(
        "thawing_thickness_plant_cover", "length_short", "Depth to which ground under plant cover has thawed."
    ),
    CanonicalParameter(
        "thawing_thickness_plant_cover_max_month",
        "length_short",
        "Greatest depth to which ground under plant cover thawed in the month.",
        aggregation="max",
    ),
    CanonicalParameter(
        "true_local_time_offset",
        "time",
        "How far true local solar time runs ahead of the timestamp of the record, being the "
        "longitude correction plus the equation of time.",
        aggregation="code",
    ),
    CanonicalParameter("turbidity", "turbidity", "Cloudiness of the water caused by suspended particles."),
    CanonicalParameter(
        "uv_index_max",
        "dimensionless",
        "Highest UV index of the day, the WHO's scale of the sunburn-effective UV radiation at the ground "
        "(0 to 2 low, 3 to 5 moderate, 6 to 7 high, 8 to 10 very high, 11 and above extreme).",
        aggregation="max",
        summary="homogeneous",
    ),
    CanonicalParameter(
        "vapor_pressure_deficit_mean",
        "pressure",
        "Mean difference between the pressure of water vapour in saturated air and the partial pressure of water "
        "vapour in the air, at the temperature of the air, over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "visibility",
        "length_medium",
        "Horizontal distance at which an object can still be made out, where the source states no statistic "
        "or a reading at one moment; the stated mean is `visibility_mean`.",
        interpolation="heterogeneous",
    ),
    CanonicalParameter(
        "visibility_index",
        "dimensionless",
        "Coded class the visibility range falls into, rather than a measured distance.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "visibility_mean",
        "length_medium",
        "Mean horizontal distance at which an object can still be made out, over the period.",
        interpolation="heterogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "visibility_mean_last_10min",
        "length_medium",
        "Mean horizontal distance at which an object can still be made out over the 10 minutes before the "
        "timestamp, a window shorter than the dataset's own interval, not the mean over the interval that "
        "`visibility_mean` is.",
        interpolation="heterogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "visibility_measurement_method",
        "dimensionless",
        "Coded indicator of how the visibility range was determined, such as by a person or an instrument.",
        aggregation="code",
    ),
    CanonicalParameter("volume_reservoir", "volume", "Volume of water held in a reservoir."),
    CanonicalParameter(
        "water_equivalent_snow_depth",
        "precipitation",
        "Depth of water that would result from melting the snow on the ground.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "water_equivalent_snow_depth_sampled",
        "precipitation",
        "Water equivalent of the snow cut out as a sample.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "water_equivalent_snow_depth_new",
        "precipitation",
        "Depth of water that would result from melting the freshly fallen snow.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "water_equivalent_snow_depth_new_last_1h",
        "precipitation",
        "Water equivalent of the snow that fell in the preceding hour.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "water_equivalent_snow_depth_new_last_3h",
        "precipitation",
        "Water equivalent of the snow that fell in the preceding 3 hours.",
        interpolation="heterogeneous",
        zero_inflated=True,
        aggregation="sum",
    ),
    CanonicalParameter(
        "water_film_thickness", "length_tiny", "Thickness of the film of water lying on the road surface."
    ),
    CanonicalParameter(
        "wave_height_max",
        "length_medium",
        "Height of the highest single wave observed over the period.",
        aggregation="max",
    ),
    CanonicalParameter(
        "wave_height_significant",
        "length_medium",
        "Significant wave height, the mean height of the highest third of the waves.",
    ),
    CanonicalParameter("wave_period", "time", "Mean time between successive wave crests."),
    CanonicalParameter(
        "weather",
        "dimensionless",
        "Coded present weather at the time of observation.",
        aggregation="code",
    ),
    CanonicalParameter(
        "weather_last_6h",
        "dimensionless",
        "Coded weather observed over the preceding 6 hours.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_past",
        "dimensionless",
        "Coded past weather of a synoptic report (BUFR 0 20 004: 0 to 9 of WMO code table 4561 for a manned "
        "station, 10 to 19 for an automatic one), over the 6 hours before the reports of 00, 06, 12 and 18 UTC "
        "and the 3 hours before those of 03, 09, 15 and 21 UTC.",
        aggregation="code",
    ),
    CanonicalParameter(
        "weather_secondary_past",
        "dimensionless",
        "Second coded past weather of a synoptic report, where two kinds of weather occurred (BUFR 0 20 005, "
        "coded as `weather_past` is), over the same hours: the 6 hours before the reports of 00, 06, 12 and 18 "
        "UTC and the 3 hours before those of 03, 09, 15 and 21 UTC.",
        aggregation="code",
    ),
    CanonicalParameter(
        "weather_significant",
        "significant_weather",
        "Coded significant weather at the time of observation.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_last_3h",
        "significant_weather",
        "Coded significant weather over the preceding 3 hours.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_optional_last_12h",
        "significant_weather",
        "Coded significant weather over the preceding 12 hours, where reported.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_optional_last_1h",
        "significant_weather",
        "Coded significant weather over the preceding hour, where reported.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_optional_last_24h",
        "significant_weather",
        "Coded significant weather over the preceding 24 hours, where reported.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_optional_last_3h",
        "significant_weather",
        "Coded significant weather over the preceding 3 hours, where reported.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_significant_optional_last_6h",
        "significant_weather",
        "Coded significant weather over the preceding 6 hours, where reported.",
        aggregation="code",
        summary="heterogeneous",
    ),
    CanonicalParameter(
        "weather_type_blowing_drifting_snow",
        "dimensionless",
        "Whether blowing or drifting snow was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_blowing_spray",
        "dimensionless",
        "Whether blowing spray was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_drizzle",
        "dimensionless",
        "Whether drizzle was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_dust_ash_sand",
        "dimensionless",
        "Whether dust, volcanic ash or blowing sand was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_fog",
        "dimensionless",
        "Whether fog was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_freezing_drizzle",
        "dimensionless",
        "Whether freezing drizzle was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_freezing_rain",
        "dimensionless",
        "Whether freezing rain was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_glaze_rime",
        "dimensionless",
        "Whether glaze or rime was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_ground_fog",
        "dimensionless",
        "Whether ground fog was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_hail",
        "dimensionless",
        "Whether hail was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_heavy_fog",
        "dimensionless",
        "Whether heavy or freezing fog was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_high_damaging_winds",
        "dimensionless",
        "Whether high, damaging winds was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_ice_fog_freezing_fog",
        "dimensionless",
        "Whether ice fog or freezing fog was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_ice_sleet_snow_hail",
        "dimensionless",
        "Whether ice pellets, sleet, snow or hail was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_mist",
        "dimensionless",
        "Whether mist was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_precipitation_unknown_source",
        "dimensionless",
        "Whether precipitation of unknown type was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_rain",
        "dimensionless",
        "Whether rain was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_smoke_haze",
        "dimensionless",
        "Whether smoke or haze was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_snow_pellets_snow_grains_ice_crystals",
        "dimensionless",
        "Whether snow pellets, snow grains or ice crystals was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_thunder",
        "dimensionless",
        "Whether thunder was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_tornado_waterspout",
        "dimensionless",
        "Whether a tornado, waterspout or funnel cloud was observed.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_vicinity_dust_ash_sand",
        "dimensionless",
        "Whether dust, volcanic ash or blowing sand was observed in the vicinity of the station.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_vicinity_fog_any",
        "dimensionless",
        "Whether fog of any kind was observed in the vicinity of the station.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_vicinity_rain_snow_shower",
        "dimensionless",
        "Whether a rain or snow shower was observed in the vicinity of the station.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_vicinity_snow_ice_crystals",
        "dimensionless",
        "Whether snow or ice crystals was observed in the vicinity of the station.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "weather_type_vicinity_thunder",
        "dimensionless",
        "Whether thunder was observed in the vicinity of the station.",
        aggregation="occurrence",
    ),
    CanonicalParameter(
        "wind_direction",
        "angle",
        "Direction the wind is blowing from, clockwise from true north, where the source states no statistic "
        "or a reading at one moment; the stated mean is `wind_direction_mean`.",
    ),
    CanonicalParameter(
        "wind_direction_gust_max",
        "angle",
        "Direction the strongest gust of the period blew from.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_gust_max_1mile",
        "angle",
        "Direction of the strongest gust measured over a one-mile passage of air.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_gust_max_1min",
        "angle",
        "Direction of the strongest gust averaged over one minute.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_gust_max_2min",
        "angle",
        "Direction of the strongest gust averaged over two minutes.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_gust_max_5sec",
        "angle",
        "Direction of the strongest gust averaged over five seconds.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_gust_max_instant",
        "angle",
        "Direction of the strongest instantaneous gust.",
        aggregation="at_max",
    ),
    CanonicalParameter(
        "wind_direction_mean",
        "angle",
        "Mean direction the wind is blowing from over the period, clockwise from true north.",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_direction_mean_last_10min",
        "angle",
        "Mean direction the wind blew from over the 10 minutes before the timestamp, a window shorter than "
        "the dataset's own interval.",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_direction_mean_last_2min",
        "angle",
        "Mean direction the wind blew from over the 2 minutes before the timestamp, a window shorter than the"
        " dataset's own interval.",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_force_beaufort",
        "wind_scale",
        "Wind strength on the Beaufort scale, where the source states no statistic or a reading at one "
        "moment; the stated mean is `wind_force_beaufort_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "wind_force_beaufort_mean",
        "wind_scale",
        "Mean wind strength on the Beaufort scale over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_gust_max",
        "speed",
        "Speed of the strongest gust of the period.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_1mile",
        "speed",
        "Strongest gust measured over a one-mile passage of air.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_1min",
        "speed",
        "Strongest gust averaged over one minute.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_2min",
        "speed",
        "Strongest gust averaged over two minutes.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_5sec",
        "speed",
        "Strongest gust averaged over five seconds.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_instant",
        "speed",
        "Strongest instantaneous gust.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_last_10min",
        "speed",
        "Strongest gust over the 10 minutes before the timestamp, a window shorter than the dataset's own "
        "interval, not the strongest gust of the interval that `wind_gust_max` is.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_last_12h",
        "speed",
        "Strongest gust over the preceding 12 hours.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_last_1h",
        "speed",
        "Strongest gust over the preceding hour.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_last_3h",
        "speed",
        "Strongest gust over the preceding 3 hours.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_last_6h",
        "speed",
        "Strongest gust over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_gust_max_yesterday",
        "speed",
        "Strongest gust on the previous day.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_movement",
        "length_long",
        "Wind run, the distance a parcel of air travelled past the station in 24 hours.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "wind_movement_multiday",
        "length_long",
        "Wind run over several days, reported as one total.",
        interpolation="homogeneous",
        aggregation="sum",
    ),
    CanonicalParameter(
        "wind_speed",
        "speed",
        "Speed of the wind where the source states no statistic or a reading at one moment; the stated mean "
        "over the interval is `wind_speed_mean`.",
        interpolation="homogeneous",
    ),
    CanonicalParameter(
        "wind_speed_arithmetic",
        "speed",
        "Arithmetic mean of the wind speed, unweighted by direction.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_speed_max",
        "speed",
        "Highest wind speed over the period, where the source states a maximum speed and neither a gust "
        "(`wind_gust_max`) nor the window it is averaged over (`wind_speed_rolling_mean_max` is the highest rolling "
        "mean).",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_speed_mean",
        "speed",
        "Mean speed of the wind over the period.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_speed_mean_last_10min",
        "speed",
        "Mean wind speed over the 10 minutes before the timestamp, a window shorter than the dataset's own "
        "interval, not the mean over the interval that `wind_speed_mean` is.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_speed_mean_last_2min",
        "speed",
        "Mean wind speed over the 2 minutes before the timestamp, a window shorter than the dataset's own "
        "interval, not the mean over the interval that `wind_speed_mean` is.",
        interpolation="homogeneous",
        aggregation="mean",
    ),
    CanonicalParameter(
        "wind_speed_min", "speed", "Lowest wind speed over the period.", interpolation="homogeneous", aggregation="min"
    ),
    CanonicalParameter(
        "wind_speed_rolling_mean_max",
        "speed",
        "Highest rolling mean wind speed over the period.",
        interpolation="homogeneous",
        aggregation="max",
    ),
    CanonicalParameter(
        "wind_speed_rolling_mean_max_last_6h",
        "speed",
        "Highest rolling mean wind speed over the preceding 6 hours.",
        interpolation="homogeneous",
        aggregation="max",
    ),
)

PARAMETERS: dict[str, CanonicalParameter] = {parameter.name: parameter for parameter in PARAMETER_TABLE}

# the names a request may interpolate, i.e. every name the table gives an ``interpolation``. A frozenset rather than the
# list this used to be: membership is what every caller tests.
INTERPOLATABLE_PARAMETERS: frozenset[str] = frozenset(
    parameter.name for parameter in PARAMETER_TABLE if parameter.interpolation
)

# the names a request may summarize: those it may interpolate and the ones whose nearest value answers (``summary``).
# Wider than the interpolatable names, which it contains (GH-4812)
SUMMARIZABLE_PARAMETERS: frozenset[str] = frozenset(
    parameter.name for parameter in PARAMETER_TABLE if parameter.correlation
)
