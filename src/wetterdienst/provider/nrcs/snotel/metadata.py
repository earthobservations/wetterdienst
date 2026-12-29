# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""NRCS SNOTEL (USA) metadata.

SNOTEL (SNOwpack TELemetry) is the automated snow and climate network of the USDA Natural Resources Conservation
Service (NRCS), run by its National Water and Climate Center (NWCC): 919 stations in service (934 listed) in the
mountains of the western United States and Alaska. The values come from the key-less AWDB REST API of the NWCC
(https://wcc.sc.egov.usda.gov/awdbRestApi/swagger-ui/index.html), which serves the same database as the NWCC's
report generator (https://wcc.sc.egov.usda.gov/reportGenerator/).

The API is asked for elements, named by an element code (``WTEQ``, ``SNWD``, ``TOBS``, ...) and for the soil
temperature by a code and the depth of the sensor in inches (``STO:-2``, 2 inches below the surface). It writes every
value in US customary units (inches, degrees Fahrenheit), which the reader declares so that the conversion to the
metric defaults happens.

A day is the station's own, in standard time at a fixed offset from UTC (``dataTimeZone`` of the station list: -8 for
SNOTEL in the contiguous states, -9 in Alaska), with no change of clocks; hourly stamps are that standard time and
are converted to UTC. The elements that are readings (snow depth, water equivalent, accumulated precipitation, the air
and soil temperature) are the reading at the start of the day in the daily data: what the NWCC's report generator
calls "Instantaneous - Start of Day".
"""

from __future__ import annotations

from wetterdienst.model.metadata import LicenseModel, build_metadata_model

# the depths of the soil sensors in inches, which the API writes as the negative `heightDepth` of an element and asks
# for as `STO:-2`; the name of the parameter has an underscore for the colon, which is a separator of a parameter in a
# request (`daily/temperature_soil/STO_-2`). Read from the elements of the stations on 2026-12-17: the
# standard of SNOTEL is 2, 8 and 20 inches, with 4 and 40 at some. The canonical names state the depth in metres, so
# they are the nearest round depth: 2 in is 5.08 cm (`0_05m`), 4 in 10.16 cm (`0_1m`), 8 in 20.32 cm (`0_2m`), 20 in
# 50.8 cm (`0_5m`) and 40 in 101.6 cm (`1m`)
_SOIL_TEMPERATURES = [
    ("temperature_soil_0_05m", "STO_-2"),
    ("temperature_soil_0_1m", "STO_-4"),
    ("temperature_soil_0_2m", "STO_-8"),
    ("temperature_soil_0_5m", "STO_-20"),
    ("temperature_soil_1m", "STO_-40"),
]


def _reading(name: str, name_original: str, unit: str) -> dict[str, str]:
    """Declare a plain name of a quantity the source gives as a reading, `Instantaneous` in its own words."""
    return {"name": name, "name_original": name_original, "unit": unit, "aggregation": "instant"}


def _snow() -> list[dict[str, str]]:
    return [
        _reading("snow_depth", "SNWD", "inch"),
        _reading("water_equivalent_snow_depth", "WTEQ", "inch"),
    ]


def _soil_temperature() -> list[dict[str, str]]:
    return [_reading(name, name_original, "degree_fahrenheit") for name, name_original in _SOIL_TEMPERATURES]


def _dataset(name: str, parameters: list[dict[str, str]], timestamp_position: str | None) -> dict[str, object]:
    return {
        "name": name,
        "name_original": name,
        "grouped": True,
        "timestamp_position": timestamp_position,
        "parameters": parameters,
    }


_DAILY_DATASETS = [
    _dataset("snowpack", _snow(), "start"),
    _dataset(
        "precipitation",
        [
            {"name": "precipitation_amount", "name_original": "PRCP", "unit": "inch", "timestamp_position": "start"},
            # the total since 1 October up to the start of the day, which the stamp of the date says
            {
                "name": "precipitation_amount_water_year",
                "name_original": "PREC",
                "unit": "inch",
                "timestamp_position": "end",
            },
        ],
        None,
    ),
    _dataset(
        "temperature_air",
        [
            _reading("temperature_air", "TOBS", "degree_fahrenheit"),
            {"name": "temperature_air_max", "name_original": "TMAX", "unit": "degree_fahrenheit"},
            {"name": "temperature_air_min", "name_original": "TMIN", "unit": "degree_fahrenheit"},
            {"name": "temperature_air_mean", "name_original": "TAVG", "unit": "degree_fahrenheit"},
        ],
        "start",
    ),
    _dataset("temperature_soil", _soil_temperature(), "start"),
]

_HOURLY_DATASETS = [
    _dataset("snowpack", _snow(), "instant"),
    _dataset(
        "precipitation",
        [{"name": "precipitation_amount_water_year", "name_original": "PREC", "unit": "inch"}],
        "end",
    ),
    _dataset("temperature_air", [_reading("temperature_air", "TOBS", "degree_fahrenheit")], "instant"),
    _dataset("temperature_soil", _soil_temperature(), "instant"),
]

_NrcsSnotelMetadataSpec = {
    "name_short": "NRCS",
    "name_english": "USDA Natural Resources Conservation Service",
    "name_local": "USDA Natural Resources Conservation Service",
    "country": "United States Of America",
    "country_code": "US",
    "copyright": "© USDA Natural Resources Conservation Service (NRCS), National Water and Climate Center",
    # NRCS's own catalogue entry of SNOTEL on data.gov (accessLevel public) gives the licence "U.S. Government Public
    # Domain" (https://www.usa.gov/publicdomain/label/1.0/); the warning of its report generator and of every file
    # it writes adds the condition "The data you have obtained from this automated Natural Resources Conservation
    # Service database are subject to revision regardless of indicated Quality Assurance level. Data are released on
    # condition that neither the NRCS nor the United States Government may be held liable for any damages resulting
    # from its use." (read 2026-12-17). No credit line is stated
    "license": LicenseModel(
        spdx_id=None,
        name="U.S. Government Public Domain (NRCS SNOTEL catalogue entry on data.gov), data subject to revision, "
        "released without liability",
        url="https://www.usa.gov/publicdomain/label/1.0/",
    ),
    "attribution": "Source: USDA Natural Resources Conservation Service (NRCS), National Water and Climate Center",
    "url": "https://www.nrcs.usda.gov/programs-initiatives/sswsf-snow-survey-and-water-supply-forecasting-program",
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["north_america"],
        "country_codes": ["US"],
        # the mountains of the western states and Alaska, as the 934 stations of the list stand (2026-12-17: latitude
        # 32.9 to 70.3, longitude -164.9 to -103.8)
        "bbox": [-166.0, 32.0, -103.0, 71.0],
    },
    "timezone": "Etc/GMT+8",
    "resolutions": [
        {
            "name": "daily",
            "name_original": "DAILY",
            "periods": ["historical"],
            "date_required": True,
            "datasets": _DAILY_DATASETS,
        },
        {
            "name": "hourly",
            "name_original": "HOURLY",
            "periods": ["historical"],
            "date_required": True,
            "datasets": _HOURLY_DATASETS,
        },
    ],
}
NrcsSnotelMetadata = build_metadata_model(_NrcsSnotelMetadataSpec, "NrcsSnotelMetadata")
