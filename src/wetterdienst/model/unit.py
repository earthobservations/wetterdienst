# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Unit converter for different unit types."""

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from wetterdienst.exceptions import InvalidEnumerationError

# The mile and the nautical mile are defined in metres exactly, and the knot as one nautical mile
# per hour. Deriving the factors from these keeps a conversion the same whichever unit a source
# publishes: rounded to `1.609`, `1.151` and `1.944`, kilometre to mile came out 0.0214% away from
# metre to mile, and knots to metres per second -- which every Met Office wind speed passes through
# -- 0.0080% away from the value its own kilometres-per-hour route gives.
_METERS_PER_MILE = 1609.344
_METERS_PER_NAUTICAL_MILE = 1852.0
_KILOMETERS_PER_MILE = _METERS_PER_MILE / 1000
_KILOMETERS_PER_NAUTICAL_MILE = _METERS_PER_NAUTICAL_MILE / 1000
_MILES_PER_NAUTICAL_MILE = _METERS_PER_NAUTICAL_MILE / _METERS_PER_MILE
# one knot is one nautical mile per hour, so metres per second follow from the hour
_METERS_PER_SECOND_PER_KNOT = _METERS_PER_NAUTICAL_MILE / 3600


@dataclass
class Unit:
    """Data class for a unit."""

    name: str
    symbol: str


class UnitConverter:
    """Unit converter for different unit types."""

    def __init__(self) -> None:
        """Initialize the unit converter."""
        # we use those multiple times for length_tiny, length_short, length_medium and length_long, which differ
        # only in their default target
        _length = [
            Unit("millimeter", "mm"),
            Unit("centimeter", "cm"),
            Unit("meter", "m"),
            Unit("kilometer", "km"),
            Unit("mile", "mi"),
            Unit("nautical_mile", "nmi"),
            # what the NRCS publishes snow depth, water equivalent and precipitation in (US customary): source
            # only, see `source_only_units`. Last, as the target of each type is picked by its position below
            Unit("inch", "in"),
        ]
        # mass per volume, used for both concentration and mass_per_volume, which differ only in their
        # default target: dissolved substances in water are conventionally given in mg/l, water vapour
        # in air in g/m³. The two are the same quantity, 1 mg/l == 1 g/m³.
        _mass_per_volume = [
            Unit("milligram_per_liter", "mg/l"),
            Unit("gram_per_liter", "g/l"),
            Unit("gram_per_cubic_meter", "g/m³"),
            Unit("kilogram_per_cubic_meter", "kg/m³"),
        ]
        # a span of time, used for both duration and time, which differ only in their default target: the
        # length of time something lasted (sunshine, precipitation, a wet leaf) is conventionally given in hours,
        # a period or an offset (a wave period, the offset of solar time) in seconds
        _time = [
            Unit("second", "s"),
            Unit("minute", "min"),
            Unit("hour", "h"),
        ]
        # dict of unit types and their possible units
        self.units: dict[str, list[Unit]] = {
            "angle": [
                Unit("degree", "°"),
                Unit("radian", "rad"),
                Unit("gradian", "grad"),
            ],
            "concentration": _mass_per_volume,
            "mass_per_volume": _mass_per_volume,
            "conductivity": [
                Unit("microsiemens_per_centimeter", "µS/cm"),
                Unit("microsiemens_per_meter", "µS/m"),
                Unit("siemens_per_centimeter", "S/cm"),
                Unit("siemens_per_meter", "S/m"),
            ],
            # special unit, don't do any conversion
            "dimensionless": [
                Unit("dimensionless", "-"),
            ],
            # how long something lasted, summed over an interval: sunshine, precipitation, a wet leaf. Hours is
            # WMO's unit for sunshine and what the sources of daily and longer values mostly write; `time` stays
            # in seconds for a wave period and an offset
            "duration": _time,
            "energy_per_area": [
                Unit("joule_per_square_centimeter", "J/cm²"),
                Unit("joule_per_square_meter", "J/m²"),
                Unit("kilojoule_per_square_meter", "kJ/m²"),
                Unit("megajoule_per_square_meter", "MJ/m²"),
            ],
            "fraction": [
                Unit("decimal", "-"),
                Unit("percent", "%"),
                Unit("one_eighth", "1/8"),
            ],
            "power_per_area": [
                Unit("watt_per_square_centimeter", "W/cm²"),
                Unit("watt_per_square_meter", "W/m²"),
                Unit("kilowatt_per_square_meter", "kW/m²"),
            ],
            # a depth times a number of days, such as the sum of the daily snow depths of a month. It is no
            # length: cm·d are the unit of the sum and are held in the one unit, whatever the length types are
            # asked for, as `temperature_difference` is in kelvin: the one unit it has is its only target
            "length_day": [
                Unit("centimeter_day", "cm·d"),
            ],
            "length_tiny": _length,
            "length_short": _length,
            "length_medium": _length,
            "length_long": _length,
            "precipitation": [
                Unit("millimeter", "mm"),
                Unit("liter_per_square_meter", "l/m²"),
                # what the NRCS publishes precipitation and snow water equivalent in; source only
                Unit("inch", "in"),
            ],
            "precipitation_intensity": [
                Unit("millimeter_per_hour", "mm/h"),
                Unit("liter_per_square_meter_per_hour", "l/m²/h"),
                # what BUFR publishes a precipitation rate in, as `kg m-2 s-1`: a mass flux per
                # area, which for water is a depth per second, so 1 kg m-2 s-1 is 1 mm/s. Source
                # only, see `source_only_units`
                Unit("millimeter_per_second", "mm/s"),
            ],
            "pressure": [
                Unit("pascal", "Pa"),
                Unit("hectopascal", "hPa"),
                Unit("kilopascal", "kPa"),
            ],
            "significant_weather": [
                Unit("significant_weather", "sign [0..95]"),
            ],
            "speed": [
                Unit("meter_per_second", "m/s"),
                Unit("kilometer_per_hour", "km/h"),
                Unit("knots", "kn"),
                Unit("beaufort", "bft"),
            ],
            "temperature": [
                Unit("degree_celsius", "°C"),
                Unit("degree_kelvin", "K"),
                Unit("degree_fahrenheit", "°F"),
            ],
            # a difference of two temperatures, such as the expected error of a forecast temperature. It has
            # no offset to convert by (2 K of error is 2 degrees Celsius of error, not -271.15) and is held in
            # the kelvin the sources write it in, whatever `temperature` is asked for: the one unit it has is
            # its only target, as `dimensionless` has. It shares the name `degree_kelvin` with the reading,
            # which is no clash with a single unit, as no conversion is looked up between them
            "temperature_difference": [
                Unit("degree_kelvin", "K"),
            ],
            "time": _time,
            "turbidity": [
                Unit("nephelometric_turbidity", "NTU"),
            ],
            # an amount of water held, such as a reservoir's content; the flow through a gauge is
            # `volume_per_time`. Cubic metres is what the one source publishes it in, cubic hectometres
            # (a million cubic metres) a unit reservoir statistics are often given in
            "volume": [
                Unit("cubic_meter", "m³"),
                Unit("cubic_hectometer", "hm³"),
            ],
            "volume_per_time": [
                Unit("liter_per_second", "l/s"),
                Unit("cubic_meter_per_second", "m³/s"),
            ],
            "wind_scale": [
                Unit("beaufort", "bft"),
            ],
            "degree_day": [
                Unit("degree_celsius_day", "°Cd"),
                Unit("degree_kelvin_day", "Kd"),
                Unit("degree_fahrenheit_day", "°Fd"),
            ],
            # degree hours are the same quantity as degree days over a shorter accumulation interval;
            # they are kept apart so that a parameter accumulated per hour is not reported per day
            "degree_hour": [
                Unit("degree_celsius_hour", "°Ch"),
                Unit("degree_kelvin_hour", "Kh"),
                Unit("degree_fahrenheit_hour", "°Fh"),
            ],
        }
        # dict of target unit types and the unit values of that type are returned in. Usually the
        # first unit in the list, but not always -- where a different one is conventional it is
        # picked by index and the reason given inline. Overridable per type with update_targets.
        self.targets: dict[str, Unit] = {
            "angle": self.units["angle"][0],
            "concentration": self.units["concentration"][0],
            # g/m³ is the convention for water vapour in air, and numerically identical to mg/l
            "mass_per_volume": self.units["mass_per_volume"][2],
            # µS/cm is the convention in hydrology and water quality, and what the sources publish
            "conductivity": self.units["conductivity"][0],
            "dimensionless": self.units["dimensionless"][0],
            # a sum of radiation reads from 0 to ~1 MJ/m² in 10 minutes and ~3,600 in a year, which J/cm²
            # (DWD's unit) turns into 0 to 100 and ~360,000
            "energy_per_area": self.units["energy_per_area"][3],
            # W/m² is what every source publishes irradiance in, and what WMO specifies
            "power_per_area": self.units["power_per_area"][1],
            "length_day": self.units["length_day"][0],
            # a film of water on a road is a few tenths of a millimetre
            "length_tiny": self.units["length_tiny"][0],
            "length_short": self.units["length_short"][1],
            "length_medium": self.units["length_medium"][2],
            "length_long": self.units["length_long"][3],
            # percent is what every source writes humidity, probabilities and soil moisture in (and cloud cover
            # for most): no value is off by 100 against the source's documentation
            "fraction": self.units["fraction"][1],
            "precipitation": self.units["precipitation"][0],
            "precipitation_intensity": self.units["precipitation_intensity"][0],
            "pressure": self.units["pressure"][1],
            "significant_weather": self.units["significant_weather"][0],
            "speed": self.units["speed"][0],
            "temperature": self.units["temperature"][0],
            "temperature_difference": self.units["temperature_difference"][0],
            "time": self.units["time"][0],
            "duration": self.units["duration"][2],
            "turbidity": self.units["turbidity"][0],
            "volume": self.units["volume"][0],
            "volume_per_time": self.units["volume_per_time"][1],
            "wind_scale": self.units["wind_scale"][0],
            "degree_day": self.units["degree_day"][0],
            "degree_hour": self.units["degree_hour"][0],
        }
        # Units a source publishes in that nothing should report values in. They exist so that a
        # provider can declare what it decodes and have the conversion to the target happen, which
        # is the point of declaring them, and `update_targets` refuses them: a unit chosen because
        # that is what a source encodes in is not one to report values in -- KNMI's 0.1 mm/h is
        # 0.0000278 mm/s. This keeps a unit added for a source from being reachable as a target at
        # all, which is what it was before the unit existed, `get_unit` having raised for the name.
        #
        # Held per unit type rather than by name, because a name is not unique to one: eleven of them
        # are shared, `millimeter` between `precipitation` and all three `length_*` and `beaufort`
        # between `speed` and `wind_scale` among them. A bare name would make the next source-only
        # unit unaskable for every type carrying it, and say "is what a source publishes in" of a
        # type where it is an ordinary target
        self.source_only_units: frozenset[tuple[str, str]] = frozenset(
            {
                ("precipitation_intensity", "millimeter_per_second"),
                # the inch is what the NRCS publishes in (GH-4806), and the metric units are the targets
                ("length_tiny", "inch"),
                ("length_short", "inch"),
                ("length_medium", "inch"),
                ("length_long", "inch"),
                ("precipitation", "inch"),
            },
        )
        # dict of lambdas for conversion between units (described by names)
        self.lambdas: dict[tuple[str, str], Callable[[Any], Any]] = {
            # angle
            ("degree", "radian"): lambda x: x * math.pi / 180,
            ("degree", "gradian"): lambda x: x * 400 / 360,
            ("radian", "degree"): lambda x: x * 180 / math.pi,
            ("radian", "gradian"): lambda x: x * 200 / math.pi,
            ("gradian", "degree"): lambda x: x * 360 / 400,
            ("gradian", "radian"): lambda x: x * math.pi / 200,
            # concentration / mass_per_volume, 1 mg/l == 1 g/m³ and 1 g/l == 1 kg/m³
            ("milligram_per_liter", "gram_per_liter"): lambda x: x / 1000,
            ("milligram_per_liter", "gram_per_cubic_meter"): lambda x: x,
            ("milligram_per_liter", "kilogram_per_cubic_meter"): lambda x: x / 1000,
            ("gram_per_liter", "milligram_per_liter"): lambda x: x * 1000,
            ("gram_per_liter", "gram_per_cubic_meter"): lambda x: x * 1000,
            ("gram_per_liter", "kilogram_per_cubic_meter"): lambda x: x,
            ("gram_per_cubic_meter", "milligram_per_liter"): lambda x: x,
            ("gram_per_cubic_meter", "gram_per_liter"): lambda x: x / 1000,
            ("gram_per_cubic_meter", "kilogram_per_cubic_meter"): lambda x: x / 1000,
            ("kilogram_per_cubic_meter", "milligram_per_liter"): lambda x: x * 1000,
            ("kilogram_per_cubic_meter", "gram_per_liter"): lambda x: x,
            ("kilogram_per_cubic_meter", "gram_per_cubic_meter"): lambda x: x * 1000,
            # conductivity; conductivity is per unit *length*, so a shorter length in the
            # denominator means a larger number: 1 S/cm is 100 S/m, not 1/100 of one. Combined with
            # the µ prefix that gives 1 µS/cm == 1e-4 S/m.
            ("microsiemens_per_centimeter", "microsiemens_per_meter"): lambda x: x * 100,
            ("microsiemens_per_centimeter", "siemens_per_centimeter"): lambda x: x / 1_000_000,
            ("microsiemens_per_centimeter", "siemens_per_meter"): lambda x: x / 10_000,
            ("microsiemens_per_meter", "microsiemens_per_centimeter"): lambda x: x / 100,
            ("microsiemens_per_meter", "siemens_per_centimeter"): lambda x: x / 100_000_000,
            ("microsiemens_per_meter", "siemens_per_meter"): lambda x: x / 1_000_000,
            ("siemens_per_centimeter", "microsiemens_per_centimeter"): lambda x: x * 1_000_000,
            ("siemens_per_centimeter", "microsiemens_per_meter"): lambda x: x * 100_000_000,
            ("siemens_per_centimeter", "siemens_per_meter"): lambda x: x * 100,
            ("siemens_per_meter", "microsiemens_per_centimeter"): lambda x: x * 10_000,
            ("siemens_per_meter", "microsiemens_per_meter"): lambda x: x * 1_000_000,
            ("siemens_per_meter", "siemens_per_centimeter"): lambda x: x / 100,
            # energy_per_area
            ("joule_per_square_centimeter", "joule_per_square_meter"): lambda x: x * 10000,
            ("joule_per_square_centimeter", "kilojoule_per_square_meter"): lambda x: x * 10,
            ("joule_per_square_meter", "joule_per_square_centimeter"): lambda x: x / 10000,
            ("joule_per_square_meter", "kilojoule_per_square_meter"): lambda x: x / 1000,
            ("kilojoule_per_square_meter", "joule_per_square_centimeter"): lambda x: x / 10,
            ("kilojoule_per_square_meter", "joule_per_square_meter"): lambda x: x * 1000,
            # 1 MJ/m² is 100 J/cm², 1,000 kJ/m² and 1,000,000 J/m²
            ("joule_per_square_centimeter", "megajoule_per_square_meter"): lambda x: x / 100,
            ("joule_per_square_meter", "megajoule_per_square_meter"): lambda x: x / 1_000_000,
            ("kilojoule_per_square_meter", "megajoule_per_square_meter"): lambda x: x / 1000,
            ("megajoule_per_square_meter", "joule_per_square_centimeter"): lambda x: x * 100,
            ("megajoule_per_square_meter", "joule_per_square_meter"): lambda x: x * 1_000_000,
            ("megajoule_per_square_meter", "kilojoule_per_square_meter"): lambda x: x * 1000,
            # (energy/time) power_per_area
            ("watt_per_square_centimeter", "watt_per_square_meter"): lambda x: x * 10000,
            ("watt_per_square_centimeter", "kilowatt_per_square_meter"): lambda x: x * 10,
            ("watt_per_square_meter", "watt_per_square_centimeter"): lambda x: x / 10000,
            ("watt_per_square_meter", "kilowatt_per_square_meter"): lambda x: x / 1000,
            ("kilowatt_per_square_meter", "watt_per_square_centimeter"): lambda x: x / 10,
            ("kilowatt_per_square_meter", "watt_per_square_meter"): lambda x: x * 1000,
            # fraction
            ("decimal", "percent"): lambda x: x * 100,
            ("decimal", "one_eighth"): lambda x: x * 8,
            ("percent", "one_eighth"): lambda x: x / 100 * 8,
            ("percent", "decimal"): lambda x: x / 100,
            ("one_eighth", "percent"): lambda x: x / 8 * 100,
            ("one_eighth", "decimal"): lambda x: x / 8,
            # length_xxx
            ("millimeter", "centimeter"): lambda x: x / 10,
            ("millimeter", "meter"): lambda x: x / 1000,
            ("millimeter", "kilometer"): lambda x: x / 1000000,
            ("millimeter", "mile"): lambda x: x / 1609344,
            ("millimeter", "nautical_mile"): lambda x: x / 1852000,
            ("centimeter", "millimeter"): lambda x: x * 10,
            ("centimeter", "meter"): lambda x: x / 100,
            ("centimeter", "kilometer"): lambda x: x / 100000,
            ("centimeter", "mile"): lambda x: x / 160934.4,
            ("centimeter", "nautical_mile"): lambda x: x / 185200,
            ("meter", "millimeter"): lambda x: x * 1000,
            ("meter", "centimeter"): lambda x: x * 100,
            ("meter", "kilometer"): lambda x: x / 1000,
            ("meter", "mile"): lambda x: x / 1609.344,
            ("meter", "nautical_mile"): lambda x: x / 1852,
            ("kilometer", "millimeter"): lambda x: x * 1000000,
            ("kilometer", "centimeter"): lambda x: x * 100000,
            ("kilometer", "meter"): lambda x: x * 1000,
            ("kilometer", "mile"): lambda x: x / _KILOMETERS_PER_MILE,
            ("kilometer", "nautical_mile"): lambda x: x / _KILOMETERS_PER_NAUTICAL_MILE,
            ("nautical_mile", "millimeter"): lambda x: x * 1852000,
            ("nautical_mile", "centimeter"): lambda x: x * 185200,
            ("nautical_mile", "meter"): lambda x: x * 1852,
            ("nautical_mile", "kilometer"): lambda x: x * _KILOMETERS_PER_NAUTICAL_MILE,
            ("nautical_mile", "mile"): lambda x: x * _MILES_PER_NAUTICAL_MILE,
            ("mile", "millimeter"): lambda x: x * 1609344,
            ("mile", "centimeter"): lambda x: x * 160934.4,
            ("mile", "meter"): lambda x: x * 1609.344,
            ("mile", "kilometer"): lambda x: x * _KILOMETERS_PER_MILE,
            ("mile", "nautical_mile"): lambda x: x / _MILES_PER_NAUTICAL_MILE,
            # inch (source only): exactly 25.4 mm
            ("inch", "millimeter"): lambda x: x * 25.4,
            ("inch", "centimeter"): lambda x: x * 2.54,
            ("inch", "meter"): lambda x: x * 0.0254,
            ("inch", "kilometer"): lambda x: x * 0.0000254,
            ("inch", "mile"): lambda x: x / 63360,
            ("inch", "nautical_mile"): lambda x: x * 0.0254 / 1852,
            ("inch", "liter_per_square_meter"): lambda x: x * 25.4,
            ("millimeter", "inch"): lambda x: x / 25.4,
            ("centimeter", "inch"): lambda x: x / 2.54,
            ("meter", "inch"): lambda x: x / 0.0254,
            ("kilometer", "inch"): lambda x: x / 0.0000254,
            ("mile", "inch"): lambda x: x * 63360,
            ("nautical_mile", "inch"): lambda x: x * 1852 / 0.0254,
            ("liter_per_square_meter", "inch"): lambda x: x / 25.4,
            # precipitation
            ("millimeter", "liter_per_square_meter"): lambda x: x,
            ("liter_per_square_meter", "millimeter"): lambda x: x,
            # precipitation_intensity
            ("millimeter_per_hour", "liter_per_square_meter_per_hour"): lambda x: x,
            ("millimeter_per_hour", "millimeter_per_second"): lambda x: x / 3600,
            ("liter_per_square_meter_per_hour", "millimeter_per_hour"): lambda x: x,
            ("liter_per_square_meter_per_hour", "millimeter_per_second"): lambda x: x / 3600,
            ("millimeter_per_second", "millimeter_per_hour"): lambda x: x * 3600,
            ("millimeter_per_second", "liter_per_square_meter_per_hour"): lambda x: x * 3600,
            # pressure
            ("pascal", "hectopascal"): lambda x: x / 100,
            ("pascal", "kilopascal"): lambda x: x / 1000,
            ("hectopascal", "pascal"): lambda x: x * 100,
            ("hectopascal", "kilopascal"): lambda x: x / 10,
            ("kilopascal", "pascal"): lambda x: x * 1000,
            ("kilopascal", "hectopascal"): lambda x: x * 10,
            # speed
            ("meter_per_second", "kilometer_per_hour"): lambda x: x * 3.6,
            ("meter_per_second", "knots"): lambda x: x / _METERS_PER_SECOND_PER_KNOT,
            ("meter_per_second", "beaufort"): lambda x: (x / 0.836) ** (2 / 3),
            ("kilometer_per_hour", "meter_per_second"): lambda x: x / 3.6,
            ("kilometer_per_hour", "knots"): lambda x: x / _KILOMETERS_PER_NAUTICAL_MILE,
            ("kilometer_per_hour", "beaufort"): lambda x: (x / 3.6 / 0.836) ** (2 / 3),
            ("knots", "meter_per_second"): lambda x: x * _METERS_PER_SECOND_PER_KNOT,
            ("knots", "kilometer_per_hour"): lambda x: x * _KILOMETERS_PER_NAUTICAL_MILE,
            ("knots", "beaufort"): lambda x: (x * _METERS_PER_SECOND_PER_KNOT / 0.836) ** (2 / 3),
            ("beaufort", "meter_per_second"): lambda x: 0.836 * (x ** (3 / 2)),
            ("beaufort", "kilometer_per_hour"): lambda x: 0.836 * (x ** (3 / 2)) * 3.6,
            ("beaufort", "knots"): lambda x: 0.836 * (x ** (3 / 2)) / _METERS_PER_SECOND_PER_KNOT,
            # temperature
            ("degree_kelvin", "degree_celsius"): lambda x: x - 273.15,
            ("degree_kelvin", "degree_fahrenheit"): lambda x: (x - 273.15) * 9 / 5 + 32,
            ("degree_celsius", "degree_kelvin"): lambda x: x + 273.15,
            ("degree_celsius", "degree_fahrenheit"): lambda x: x * 9 / 5 + 32,
            ("degree_fahrenheit", "degree_kelvin"): lambda x: (x - 32) * 5 / 9 + 273.15,
            ("degree_fahrenheit", "degree_celsius"): lambda x: (x - 32) * 5 / 9,
            # time and duration
            ("second", "minute"): lambda x: x / 60,
            ("second", "hour"): lambda x: x / 3600,
            ("minute", "second"): lambda x: x * 60,
            ("minute", "hour"): lambda x: x / 60,
            ("hour", "second"): lambda x: x * 3600,
            ("hour", "minute"): lambda x: x * 60,
            # volume
            ("cubic_meter", "cubic_hectometer"): lambda x: x / 1_000_000,
            ("cubic_hectometer", "cubic_meter"): lambda x: x * 1_000_000,
            # volume_per_time
            ("liter_per_second", "cubic_meter_per_second"): lambda x: x / 1000,
            ("cubic_meter_per_second", "liter_per_second"): lambda x: x * 1000,
            # degree_day
            # See https://en.wikipedia.org/wiki/Heating_degree_day
            ("degree_celsius_day", "degree_kelvin_day"): lambda x: x,
            ("degree_kelvin_day", "degree_celsius_day"): lambda x: x,
            ("degree_celsius_day", "degree_fahrenheit_day"): lambda x: 9 / 5 * x,
            ("degree_kelvin_day", "degree_fahrenheit_day"): lambda x: 9 / 5 * x,
            ("degree_fahrenheit_day", "degree_celsius_day"): lambda x: 5 / 9 * x,
            ("degree_fahrenheit_day", "degree_kelvin_day"): lambda x: 5 / 9 * x,
            # degree_hour, the same conversions as degree_day since only the temperature scale changes
            ("degree_celsius_hour", "degree_kelvin_hour"): lambda x: x,
            ("degree_kelvin_hour", "degree_celsius_hour"): lambda x: x,
            ("degree_celsius_hour", "degree_fahrenheit_hour"): lambda x: 9 / 5 * x,
            ("degree_kelvin_hour", "degree_fahrenheit_hour"): lambda x: 9 / 5 * x,
            ("degree_fahrenheit_hour", "degree_celsius_hour"): lambda x: 5 / 9 * x,
            ("degree_fahrenheit_hour", "degree_kelvin_hour"): lambda x: 5 / 9 * x,
        }

    def get_unit(self, name: str, unit_type: str) -> Unit:
        """Get the unit of a type by name, for its symbol.

        Args:
            name: Name of the unit, as a parameter declares it
            unit_type: Type of the unit the name belongs to

        Returns:
            The unit, carrying the symbol it is written with

        """
        if unit_type not in self.units:
            msg = f"Unit type {unit_type} not supported"
            raise InvalidEnumerationError(msg)
        unit = next((unit for unit in self.units[unit_type] if unit.name == name), None)
        if not unit:
            # a source-only unit is named but marked, because this hint answers a caller who may have
            # meant either side: it is a unit a provider can declare, and one `update_targets` will
            # refuse, so listing it plainly would send a mistyped target to a second, different error
            supported_units = ",".join(
                f"{unit.name} (source only)" if (unit_type, unit.name) in self.source_only_units else unit.name
                for unit in self.units[unit_type]
            )
            msg = f"Unit {name} not supported for type {unit_type}. Supported units are: {supported_units}"
            raise InvalidEnumerationError(msg)
        return unit

    def increment_factor(self, source: str, target: str) -> float:
        """How much a step of one unit is worth in another.

        Not the conversion itself, which for a temperature carries an offset: 0 degrees Celsius is
        32 Fahrenheit, while a *step* of one is a step of 1.8. A rate of change -- how fast a
        quantity falls with height, say -- converts by the step rather than by the value.
        """
        convert = self._get_lambda(source, target)
        return convert(1.0) - convert(0.0)

    def decimals(self, source: str, target: str) -> int:
        """How many decimals a value converted from one unit to another is rounded to.

        Four, which keeps float noise such as 0.7330382858376184 from reaching a caller, plus one for
        every order of magnitude the conversion makes a value smaller by. A fixed four rounded away
        what a much larger target holds of a reading: 5 cm is 0.0000311 miles, 0.0 at four decimals.
        Scaled like this, a value converted by a factor, or a factor and an offset, keeps at least
        the precision three decimals would give it in the source unit, whatever unit it is reported
        in. Beaufort is a power law, so for it the step from 0 to 1 stands in for the factor, and a
        reading above about 33 km/h or 112 knots keeps a little less than that. A conversion that
        shrinks a value by less than a factor of ten, or makes it larger, keeps four.
        """
        factor = abs(self.increment_factor(source, target))
        return 4 + max(0, math.floor(-math.log10(factor)))

    def target_problems(self, targets: dict[str, str]) -> list[str]:
        """Tell what is wrong with each entry of a mapping of unit type to unit, one text per bad entry.

        An entry is bad if its type is not one, its unit is not one of that type (the text lists the ones that are),
        or the unit is one a source publishes in and no target: see `source_only_units`. The entries are told in the
        order given, an empty list means every one is usable.
        """
        problems = []
        for key, value in targets.items():
            if key not in self.targets:
                problems.append(f"Unit type {key} not supported")
                continue
            # `get_unit` first, so that a unit of some other type is reported as not belonging to this one -- with
            # the list of units that do -- rather than as held back by policy
            try:
                unit = self.get_unit(value, key)
            except InvalidEnumerationError as e:
                problems.append(str(e))
                continue
            # against the resolved unit's own name rather than what the caller wrote, so that this keeps refusing
            # what it is meant to if `get_unit` ever accepts a symbol as well
            if (key, unit.name) in self.source_only_units:
                problems.append(f"Unit {value} is what a source publishes in and cannot be a target for type {key}")
        return problems

    def update_targets(self, targets: dict[str, str]) -> None:
        """Update the target units for each unit type.

        A source-only unit is refused: it is declared so that a provider publishing in it converts,
        and is not one to report values in. See `source_only_units`.

        Every entry is resolved before any is assigned, so a mapping carrying one unusable entry
        leaves the targets as they were rather than applying the entries that came before it. The
        error names every unusable entry (`target_problems`), not the first (GH-4319).
        """
        problems = self.target_problems(targets)
        if problems:
            msg = "; ".join(problems)
            raise InvalidEnumerationError(msg)
        self.targets.update({key: self.get_unit(value, key) for key, value in targets.items()})

    def unit_choices(self, quantities: Iterable[str] | None = None) -> str:
        """Write the units a target can be, per quantity, from the registry, so that a text of them cannot drift.

        Quantities with the same units are written together (`duration/time: second, minute, hour`). A unit a source
        publishes in and no target (`source_only_units`) is left out. For `quantities` none, every quantity that has
        a choice is written, one with a single unit (`dimensionless`, `wind_scale`) is not, as there is nothing to pick.
        """
        wanted = list(self.units) if quantities is None else list(quantities)
        groups: dict[tuple[str, ...], list[str]] = {}
        for quantity in wanted:
            names = tuple(
                unit.name for unit in self.units[quantity] if (quantity, unit.name) not in self.source_only_units
            )
            if quantities is None and len(names) < 2:
                continue
            groups.setdefault(names, []).append(quantity)
        return "; ".join(
            f"{'/'.join(sorted(group))}: {', '.join(names)}"
            for names, group in sorted(groups.items(), key=lambda item: min(item[1]))
        )

    def _get_lambda(self, unit: str, unit_target: str) -> Callable[[Any], Any]:
        if unit == unit_target:
            return lambda x: x
        try:
            return self.lambdas[unit, unit_target]
        except KeyError as e:
            msg = f"Conversion from {unit} to {unit_target} not supported"
            raise ValueError(msg) from e

    def lambda_between(self, unit: str, unit_target: str) -> Callable[[Any], Any]:
        """Get the lambda function for converting from one unit to another, by their names."""
        return self._get_lambda(unit, unit_target)

    def get_lambda(self, unit: str, unit_type: str) -> Callable[[Any], Any]:
        """Get the lambda function for converting between units."""
        if unit_type not in self.targets:
            msg = f"Unit type {unit_type} not supported"
            raise ValueError(msg)
        unit_target = self.targets[unit_type]
        return self._get_lambda(unit, unit_target.name)
