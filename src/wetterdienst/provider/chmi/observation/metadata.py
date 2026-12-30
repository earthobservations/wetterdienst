# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""CHMI (Czechia) observation metadata.

The Czech Hydrometeorological Institute publishes historical climate observations as key-less
CSV files through its open-data portal (https://opendata.chmi.cz/). Station metadata comes from
``metadata/meta1.csv``; observations are addressed per ``(station, element)``.

Five resolutions are exposed. The ``daily``, ``monthly`` and ``annual`` resolutions store one flat
CSV per ``(station, element)``; ``10_minutes`` and ``hourly`` are partitioned into one CSV per
``(station, element, month)`` under a year sub-directory (so they require a date range). Every
parameter maps to one CHMI element code (its ``name_original``); the element's storage
sub-directory, the value-selection rule and the file layout are resolved in ``api.py``.
"""

from __future__ import annotations

from wetterdienst.model.metadata import CC_BY_4_0, DATASET_NAME_DEFAULT, build_metadata_model

_TEMPERATURE = {"unit": "degree_celsius"}
_PRECIPITATION = {"unit": "millimeter"}
_PRESSURE = {"unit": "hectopascal"}
_HUMIDITY = {"unit": "percent"}
_WIND_SPEED = {"unit": "meter_per_second"}
_WIND_DIRECTION = {"unit": "degree"}

# daily/monthly/annual share the same climatological element codes; only the file layout, the date
# granularity and what an element means differ (handled in api.py). TMA and TMI are the daily
# extremes read at 20:00 in the daily files, but the monthly and annual files hold them combined
# over the period with MDFUNCTION AVG (see ``_AGGREGATE_ELEMENTS``), i.e. the mean of the daily
# maxima and minima -- a different statistic, so a different canonical name.
_DAILY_CLIMATE_PARAMETERS = [
    {"name": "temperature_air_mean_2m", "name_original": "T", **_TEMPERATURE},
    {"name": "temperature_air_max_2m", "name_original": "TMA", **_TEMPERATURE},
    {"name": "temperature_air_min_2m", "name_original": "TMI", **_TEMPERATURE},
    {"name": "precipitation_amount", "name_original": "SRA", **_PRECIPITATION},
]

_PERIOD_CLIMATE_PARAMETERS = [
    {**parameter, "name": f"{parameter['name']}_mean"} if parameter["name_original"] in ("TMA", "TMI") else parameter
    for parameter in _DAILY_CLIMATE_PARAMETERS
]

_DAILY_PARAMETERS = [
    *_DAILY_CLIMATE_PARAMETERS,
    {"name": "humidity_relative_mean", "name_original": "H", **_HUMIDITY},
    {"name": "pressure_air_site_mean", "name_original": "P", **_PRESSURE},
    {"name": "wind_speed_mean", "name_original": "F", **_WIND_SPEED},
    # "Max rychlost" is the source's word for the day's strongest gust: the day's value equals the highest of the day's
    # 10-minute `Fmax` readings on 14 of 14 days at Praha-Ruzyně and Brno-Tuřany (12 to 18 August 2025) and is 1.4 to
    # 2.2 times the highest 10-minute mean (`Fprum`) (GH-4863)
    {"name": "wind_gust_max", "name_original": "Fmax", **_WIND_SPEED},
    # "Směr Fmax", the direction of `Fmax`: on 31 of 31 days of August 2025 at Praha-Ruzyně the daily value is the
    # 10-minute `Dmax` beside the day's highest 10-minute `Fmax` (GH-4979)
    {"name": "wind_direction_gust_max", "name_original": "Dmax", **_WIND_DIRECTION},
    {"name": "snow_depth", "name_original": "SCE", "unit": "centimeter", "aggregation": "instant"},
    {"name": "sunshine_duration", "name_original": "SSV", "unit": "hour"},
]

_MINUTE_10_PARAMETERS = [
    {"name": "temperature_air_2m", "name_original": "T", **_TEMPERATURE},
    {"name": "humidity_relative", "name_original": "H", **_HUMIDITY},
    {"name": "pressure_air_site", "name_original": "P", **_PRESSURE},
    # CHMI states a statistic for neither `F` nor `D`, and says "prům" (průměr, mean) for `Fprum` and `Dprum` and "max"
    # for `Fmax`; `Casmax` is the time of the gust, in seconds after the start of its ten minutes, and is not read. Each
    # value is of the ten minutes that end at its timestamp: `Casmax` added to the timestamp less ten minutes is the
    # time the daily `Casmax` gives (in UTC+1) on 93 of 93 days (three stations, August 2025) (GH-4979)
    {"name": "wind_speed", "name_original": "F", **_WIND_SPEED},
    {"name": "wind_speed_mean", "name_original": "Fprum", **_WIND_SPEED},
    {"name": "wind_gust_max", "name_original": "Fmax", **_WIND_SPEED},
    {"name": "wind_direction", "name_original": "D", **_WIND_DIRECTION},
    {"name": "wind_direction_mean", "name_original": "Dprum", **_WIND_DIRECTION},
    {"name": "wind_direction_gust_max", "name_original": "Dmax", **_WIND_DIRECTION},
]

# The hourly SYNOP directory (``1hour/synop/<year>/``) holds one file per station, element and month. CHMI stopped
# publishing the station-level pressure ``P`` there after 2024 (432 files a year from 2018 to 2024, none in 2025,
# read 2026-10-25) and publishes the pressure reduced to sea level, ``P_hm``, which it has published in every year
# since 2018 (348 files in each of 2018 to 2024, 312 in 2025). So ``P_hm`` is a parameter of its own and not the
# successor of ``P``: another quantity, 1009.1 hPa at Cheb where ``P`` was 950.3 hPa (2024-01-01 00:00).
# ``meta2.csv`` lists ``P_hm`` ("Tlak vzduchu hl.m.", hPa) for the hourly resolution and ``P`` for no hourly series
# at all. The directory holds further elements this provider does not read; ``ppp`` is among them: the change of
# the pressure over the last three hours (the value, hPa) with the code of its characteristic (0 to 8,
# ``meta3.csv``) as FLAG.
_HOURLY_PARAMETERS = [
    {"name": "temperature_dew_point_2m", "name_original": "Td", **_TEMPERATURE},
    {"name": "precipitation_amount", "name_original": "SRA1H", **_PRECIPITATION},
    {"name": "pressure_air_site", "name_original": "P", **_PRESSURE},
    {"name": "pressure_air_sea_level", "name_original": "P_hm", **_PRESSURE},
]

#: The last year the source publishes an element, by resolution and ``name_original``, for the elements it stopped
#: publishing, with what a caller is told to do instead: a window that reaches past it is answered with a warning that
#: says so, and the files of those years are not asked for. The hourly ``P`` ends with 2024.
LAST_YEAR: dict[str, dict[str, tuple[int, str]]] = {
    "hourly": {
        "P": (
            2024,
            (
                "The hourly files of 2025 hold the sea-level pressure (pressure_air_sea_level, element P_hm) "
                "and the pressure tendency (element ppp, not read); the 10_minutes resolution still publishes "
                "pressure_air_site."
            ),
        )
    }
}


def _resolution(
    name: str, parameters: list[dict], *, date_required: bool, timestamp_position: str | None = None
) -> dict:
    return {
        "name": name,
        "name_original": name,
        "periods": ["historical"],
        "date_required": date_required,
        "datasets": [
            {
                "name": DATASET_NAME_DEFAULT,
                "name_original": DATASET_NAME_DEFAULT,
                "grouped": True,
                "timestamp_position": timestamp_position,
                "parameters": parameters,
            },
        ],
    }


_ChmiObservationMetadataSpec = {
    "name_short": "CHMI",
    "name_english": "Czech Hydrometeorological Institute",
    "name_local": "Český hydrometeorologický ústav",
    "country": "Czechia",
    "country_code": "CZ",
    "copyright": "© Czech Hydrometeorological Institute (CHMI)",
    # "Otevřená data ČHMÚ můžete využívat bezplatně při respektování licence Creative Commons BY 4.0."
    # (https://www.chmi.cz/-/jak-mohu-použít-otevřená-data-čhmú-), and each distribution in the national open
    # data catalogue (data.gov.cz) names CC BY 4.0 with "Český hydrometeorologický ústav" as the author
    "license": CC_BY_4_0,
    "attribution": "Český hydrometeorologický ústav (ČHMÚ)",
    "url": "https://opendata.chmi.cz/",
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["europe"],
        "country_codes": ["CZ"],
        "bbox": [12.0, 48.5, 18.9, 51.1],
    },
    "timezone": "Europe/Prague",
    "station_id_list": {"resolution": "daily", "dataset": "data", "ids": ["wmo_id", "wigos_id"]},
    "resolutions": [
        _resolution("10_minutes", _MINUTE_10_PARAMETERS, date_required=True),
        _resolution("hourly", _HOURLY_PARAMETERS, date_required=True),
        _resolution("daily", _DAILY_PARAMETERS, date_required=False),
        _resolution("monthly", _PERIOD_CLIMATE_PARAMETERS, date_required=False, timestamp_position="start"),
        _resolution("annual", _PERIOD_CLIMATE_PARAMETERS, date_required=False, timestamp_position="start"),
    ],
}
ChmiObservationMetadata = build_metadata_model(_ChmiObservationMetadataSpec, "ChmiObservationMetadata")
