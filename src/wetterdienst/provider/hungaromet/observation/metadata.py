# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""HungaroMet (Hungary) observation metadata.

HungaroMet (the Hungarian Meteorological Service) publishes the measurements of its stations in the Meteorological
Data Repository (https://odp.met.hu/), as one zip archive of one CSV file for each station, period and product under
``climate/observations_hungary/``:

- ``10_minutes`` and ``hourly``: the automatic stations (``HABP``, the 296 in service of 342 listed), 10-minute and
  hourly values (``10M``, ``1H``), of whose columns 19 and 23 are read (the others are named in the provider page);
- ``10_minutes_wind``: the 24 wind stations (the ``wind`` dataset, ``10MWIND``), the wind only, five of which are in the
  list of the automatic stations too;
- ``daily`` and ``monthly``: the daily and monthly values of the automatic stations (``1D``, ``1MO``);
- ``daily_rain``: the daily precipitation, its form and the snow depth of the manual rain gauge stations, 1,001 of
  them, 426 in service (``1RD``, the ``rain`` dataset).

Each product has three releases, which are the periods: ``historical`` (the record up to 31 December of the previous
year, updated once a year, several archives for a station that has a long record), ``recent`` (1 January of this year
to the day before, written once a day at about 09:50 UTC; the monthly product is written once a month, and the
rain gauges end with a month: on 2026-12-21 the archives of 13600 and 13710 ended on 2026-10-31; the archive of a
station that has closed stays as it was in its last year and can hold days that its last historical archive lacks)
and ``now`` (from the start of yesterday to the latest 10 minutes, written every hour or every 10 minutes, for the
10-minute and hourly products).

The stamps of the 10-minute and hourly values are UTC and the end of the interval the value covers (verified against
the 10-minute rows that make an hourly value,
see ``docs/data/time_reference/hungaromet.md``). A daily value is stamped with a
date and covers a window that differs by element (a fixed UTC+1 day for most, 18 UTC to 18 UTC for the minimum and
maximum temperature, 05:40 UTC to 05:40 UTC of the next day for the precipitation of the automatic stations); the
daily value of a rain station covers 06:45 to 06:45 of the next day, local time.

The ``Q_*`` quality columns of the files are "reserved for development" by the description and empty in every file read,
so no quality flag is returned. The missing value is ``-999``.
"""

from __future__ import annotations

from wetterdienst.model.metadata import LicenseModel, build_metadata_model

CELSIUS = "degree_celsius"

#: the parameters of the soil temperatures, as the depth of the sensor in cm that the source writes and the depth in
#: metres of the canonical names
_SOIL_DEPTHS = (("et5", "0_05m"), ("et10", "0_1m"), ("et20", "0_2m"), ("et50", "0_5m"), ("et100", "1m"))


def _p(
    name: str,
    name_original: str,
    unit: str,
    position: str | None = None,
    *,
    instant: bool = False,
) -> dict[str, str]:
    """Declare a parameter: its canonical name, the source's own, the unit the source writes and where the stamp sits.

    `instant` declares the value a reading ("pillanatnyi", instantaneous, in the source's description), which is the
    one statement the source makes that the canonical name leaves open.
    """
    parameter = {"name": name, "name_original": name_original, "unit": unit}
    if position is not None:
        parameter["timestamp_position"] = position
    if instant:
        parameter["aggregation"] = "instant"
    return parameter


def _soil(prefix: str, position: str | None, *, instant: bool = False) -> list[dict[str, str]]:
    return [
        _p(f"{prefix}{depth}", name_original, CELSIUS, position, instant=instant)
        for name_original, depth in _SOIL_DEPTHS
    ]


def _dataset(
    name: str, name_original: str, parameters: list[dict[str, str]], position: str | None = None
) -> dict[str, object]:
    return {
        "name": name,
        "name_original": name_original,
        "grouped": True,
        "timestamp_position": position,
        "parameters": parameters,
    }


_WIND_10_MINUTES = [
    _p("wind_speed_mean", "fs", "meter_per_second", "end"),
    _p("wind_direction", "fsd", "degree", "end"),
    _p("wind_gust_max", "fx", "meter_per_second", "end"),
    _p("wind_direction_gust_max", "fxd", "degree", "end"),
]

_MINUTE_10_DATA = [
    _p("precipitation_amount", "r", "millimeter", "end"),
    _p("temperature_air", "t", CELSIUS, "instant", instant=True),
    _p("temperature_air_mean", "ta", CELSIUS, "end"),
    _p("temperature_air_min", "tn", CELSIUS, "end"),
    _p("temperature_air_max", "tx", CELSIUS, "end"),
    _p("visibility", "v", "meter", "instant", instant=True),
    _p("pressure_air_site", "p", "hectopascal", "instant", instant=True),
    _p("humidity_relative", "u", "percent", "instant", instant=True),
    _p("radiation_global_intensity_mean", "sr", "watt_per_square_meter", "end"),
    *_WIND_10_MINUTES,
    *_soil("temperature_soil_", "end"),
    _p("temperature_water", "tviz", CELSIUS, "end"),
]

_HOURLY_DATA = [
    _p("precipitation_amount", "r", "millimeter", "end"),
    _p("temperature_air", "t", CELSIUS, "instant", instant=True),
    _p("temperature_air_mean", "ta", CELSIUS, "end"),
    _p("temperature_air_min", "tn", CELSIUS, "end"),
    _p("temperature_air_max", "tx", CELSIUS, "end"),
    _p("visibility", "v", "meter", "instant", instant=True),
    _p("pressure_air_site", "p", "hectopascal", "instant", instant=True),
    _p("pressure_air_sea_level", "p0", "hectopascal", "instant", instant=True),
    _p("humidity_relative", "u", "percent", "instant", instant=True),
    _p("radiation_global", "sr", "joule_per_square_centimeter", "end"),
    # the "synoptic" wind of the hour: the 10-minute mean ending at the stamp (before 2020-12-01 20 minutes before it)
    _p("wind_speed_mean_last_10min", "fs", "meter_per_second", "end"),
    _p("wind_direction_mean_last_10min", "fsd", "degree", "end"),
    _p("wind_speed_mean", "f", "meter_per_second", "end"),
    _p("wind_direction", "fd", "degree", "end"),
    _p("wind_gust_max", "fx", "meter_per_second", "end"),
    _p("wind_direction_gust_max", "fxd", "degree", "end"),
    *_soil("temperature_soil_", "instant", instant=True),
    _p("temperature_water", "tviz", CELSIUS, "instant", instant=True),
    # HungaroMet's own list of codes (1 clear to 601 thunder), as other sources have theirs under this name
    _p("weather", "we", "dimensionless", "instant"),
]

# the daily values: the date is the day the window of most elements begins on (the day of the fixed UTC+1 clock, the
# precipitation of the automatic stations from 05:40 UTC of the date), while the minimum and maximum temperature are
# the window that ends at 18 UTC of the date
_DAILY_DATA = [
    _p("precipitation_amount", "rau", "millimeter", "start"),
    _p("temperature_air_mean", "t", CELSIUS, "start"),
    _p("temperature_air_min", "tn", CELSIUS, "end"),
    _p("temperature_air_max", "tx", CELSIUS, "end"),
    _p("visibility_mean", "v", "meter", "start"),
    _p("pressure_air_site_mean", "p", "hectopascal", "start"),
    _p("pressure_air_sea_level_mean", "p0", "hectopascal", "start"),
    _p("humidity_relative_mean", "u", "percent", "start"),
    _p("radiation_global", "sr", "joule_per_square_centimeter", "start"),
    _p("wind_speed_mean", "f", "meter_per_second", "start"),
    _p("wind_gust_max", "fx", "meter_per_second", "start"),
    _p("wind_direction_gust_max", "fxd", "degree", "start"),
    _p("evaporation_amount_potential", "upe", "millimeter", "start"),
    *_soil("temperature_soil_mean_", "start"),
    _p("temperature_water_mean", "tviz", CELSIUS, "start"),
]

# the station that measures with a gauge by hand: the precipitation of the day from 06:45 local time of the date, and
# the depth of the snow at 06:45 of the date, where the codes -1 to -3 are no depth (see the reader)
_DAILY_RAIN = [
    _p("precipitation_amount", "r", "millimeter", "start"),
    _p("snow_depth", "rh", "centimeter", "instant", instant=True),
    # HungaroMet's own list of codes (0 drizzle to 10 dry thunderstorm), which is not DWD's `precipitation_form`
    _p("precipitation_form_observer", "rf1", "dimensionless", "start"),
    _p("precipitation_form_secondary_observer", "rf2", "dimensionless", "start"),
]

_MONTHLY_DATA = [
    _p("precipitation_amount", "rau", "millimeter"),
    _p("temperature_air_mean", "t", CELSIUS),
    _p("temperature_air_min", "tn", CELSIUS),
    _p("temperature_air_max", "tx", CELSIUS),
    _p("visibility_mean", "v", "meter"),
    _p("pressure_air_site_mean", "p", "hectopascal"),
    _p("pressure_air_sea_level_mean", "p0", "hectopascal"),
    _p("humidity_relative_mean", "u", "percent"),
    _p("radiation_global", "sr", "joule_per_square_centimeter"),
    _p("wind_speed_mean", "f", "meter_per_second"),
    _p("wind_gust_max", "fx", "meter_per_second"),
    _p("wind_direction_gust_max", "fxd", "degree"),
    _p("evaporation_amount_potential", "upe", "millimeter"),
    *_soil("temperature_soil_mean_", None),
    _p("temperature_water_mean", "tviz", CELSIUS),
]

_HungaroMetObservationMetadataSpec = {
    "name_short": "HungaroMet",
    "name_english": "Hungarian Meteorological Service",
    "name_local": "HungaroMet Magyar Meteorológiai Szolgáltató Nonprofit Zrt.",
    "country": "Hungary",
    "country_code": "HU",
    "copyright": "© HungaroMet Nonprofit Zrt.",
    # The general terms of use of the Meteorological Data Repository (https://odp.met.hu/ODP_General_Term_of_Use.pdf,
    # English, dated 2026-04-23): use of the data is free of charge, the source is to be cited, and a change of the
    # data needs the prior written consent of HungaroMet. HungaroMet gave this project its consent in writing for the
    # changes the library makes (a unit conversion, the statistics, interpolation and summaries) and the labels
    # "Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt." and, for what the library calculates, with
    # "own processing" after it. The terms have no SPDX identifier
    "license": LicenseModel(
        spdx_id=None,
        name="HungaroMet Meteorological Data Repository terms of use",
        url="https://odp.met.hu/ODP_General_Term_of_Use.pdf",
    ),
    "attribution": "Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt., own processing.",
    "url": "https://odp.met.hu/",
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["europe"],
        "country_codes": ["HU"],
        # the stations of the lists, 2026-12-21: latitude 45.79 to 48.57, longitude 16.17 to 22.82
        "bbox": [16.0, 45.7, 23.0, 48.7],
    },
    "timezone": "Europe/Budapest",
    "resolutions": [
        {
            "name": "10_minutes",
            "name_original": "10_minutes",
            "periods": ["historical", "recent", "now"],
            "date_required": True,
            "datasets": [
                _dataset("data", "10M", _MINUTE_10_DATA),
                _dataset("wind", "10MWIND", _WIND_10_MINUTES, "end"),
            ],
        },
        {
            "name": "hourly",
            "name_original": "hourly",
            "periods": ["historical", "recent", "now"],
            "date_required": True,
            "datasets": [_dataset("data", "1H", _HOURLY_DATA)],
        },
        {
            "name": "daily",
            "name_original": "daily",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [
                _dataset("data", "1D", _DAILY_DATA),
                _dataset("rain", "1RD", _DAILY_RAIN),
            ],
        },
        {
            "name": "monthly",
            "name_original": "monthly",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [_dataset("data", "1MO", _MONTHLY_DATA, "start")],
        },
    ],
}
HungaroMetObservationMetadata = build_metadata_model(
    _HungaroMetObservationMetadataSpec, "HungaroMetObservationMetadata"
)
