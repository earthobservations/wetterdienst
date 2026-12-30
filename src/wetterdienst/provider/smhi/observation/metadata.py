# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""SMHI (Sweden) observation metadata.

name_original holds the numeric SMHI parameter id (as a string) used directly in the
request URL, e.g. ".../parameter/1/station/...".
"""

from __future__ import annotations

from wetterdienst.model.metadata import CC_BY_4_0, DATASET_NAME_DEFAULT, build_metadata_model

_SmhiObservationMetadataSpec = {
    "name_short": "SMHI",
    "name_english": "Swedish Meteorological and Hydrological Institute",
    "name_local": "Sveriges meteorologiska och hydrologiska institut",
    "country": "Sweden",
    "country_code": "SE",
    "copyright": "© SMHI",
    "license": CC_BY_4_0,
    "attribution": "© SMHI",
    "url": "https://www.smhi.se/data/sok-oppna-data-i-utforskaren",
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["europe"],
        "country_codes": ["SE"],
        "bbox": [10.9, 55.0, 24.2, 69.1],
    },
    "timezone": "Europe/Stockholm",
    "resolutions": [
        {
            "name": "1_minute",
            "name_original": "1_minute",
            "periods": ["now"],
            "date_required": False,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": False,
                    "parameters": [
                        {
                            "name": "temperature_air_2m",
                            "name_original": "45",
                            "timestamp_position": "instant",
                            "unit": "degree_celsius",
                            "aggregation": "instant",
                        },
                        {
                            "name": "pressure_air_sea_level",
                            "name_original": "44",
                            "timestamp_position": "instant",
                            "unit": "hectopascal",
                            "aggregation": "instant",
                        },
                        {
                            "name": "humidity_relative",
                            "name_original": "43",
                            "timestamp_position": "instant",
                            "unit": "percent",
                            "aggregation": "instant",
                        },
                        {
                            "name": "snow_depth",
                            "name_original": "52",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                        {
                            "name": "visibility_mean",
                            "name_original": "51",
                            "unit": "meter",
                        },
                        {
                            "name": "wind_speed_mean",
                            "name_original": "47",
                            "unit": "meter_per_second",
                        },
                        {
                            "name": "wind_direction_mean",
                            "name_original": "48",
                            "unit": "degree",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "46",
                            "unit": "millimeter",
                        },
                    ],
                },
            ],
        },
        {
            "name": "15_minutes",
            "name_original": "15_minutes",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": False,
                    "parameters": [
                        # "summa 15 min, 4 gånger/tim"
                        {
                            "name": "precipitation_amount",
                            "name_original": "14",
                            "unit": "millimeter",
                        },
                    ],
                },
            ],
        },
        {
            "name": "hourly",
            "name_original": "hourly",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": False,
                    "parameters": [
                        {
                            "name": "temperature_air_2m",
                            "name_original": "1",
                            "timestamp_position": "instant",
                            "unit": "degree_celsius",
                            "aggregation": "instant",
                        },
                        {
                            "name": "temperature_dew_point_2m",
                            "name_original": "39",
                            "timestamp_position": "instant",
                            "unit": "degree_celsius",
                            "aggregation": "instant",
                        },
                        {
                            "name": "wind_speed_mean_last_10min",
                            "name_original": "4",
                            "unit": "meter_per_second",
                        },
                        {
                            "name": "wind_direction_mean_last_10min",
                            "name_original": "3",
                            "unit": "degree",
                        },
                        {
                            "name": "wind_gust_max",
                            "name_original": "21",
                            "unit": "meter_per_second",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "7",
                            "unit": "millimeter",
                        },
                        {
                            "name": "humidity_relative",
                            "name_original": "6",
                            "timestamp_position": "instant",
                            "unit": "percent",
                            "aggregation": "instant",
                        },
                        {
                            "name": "pressure_air_sea_level",
                            "name_original": "9",
                            "timestamp_position": "instant",
                            "unit": "hectopascal",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_cover_total",
                            "name_original": "16",
                            "timestamp_position": "instant",
                            "unit": "percent",
                            "aggregation": "instant",
                        },
                        {
                            "name": "visibility",
                            "name_original": "12",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                    ],
                },
                # the radiation stations ("... Sol"), most of which measure nothing else: a dataset of its own, so that
                # they are no stations of `data`
                {
                    "name": "solar",
                    "name_original": "solar",
                    "grouped": False,
                    "parameters": [
                        # "summa 1 timme, 1 gång/tim". The stamp is the end of the hour, as that of the global
                        # irradiance, which SMHI does not say: docs/data/time_reference/smhi.md
                        {
                            "name": "sunshine_duration",
                            "name_original": "10",
                            "timestamp_position": "end",
                            "unit": "second",
                        },
                        # "medelvärde 1 timma, varje timme"
                        {
                            "name": "radiation_global_intensity_mean",
                            "name_original": "11",
                            "timestamp_position": "end",
                            "unit": "watt_per_square_meter",
                        },
                        # "medelvärde 1 timma, varje timme"; "den från atmosfären nedåtriktade värmestrålningen"
                        # as SMHI words it on smhi.se/kunskapsbanken/meteorologi/stralning/olika-sorters-stralning
                        {
                            "name": "radiation_sky_long_wave_intensity_mean",
                            "name_original": "24",
                            "unit": "watt_per_square_meter",
                        },
                    ],
                },
                # apart from `data`, as is `temperature_extreme`: a request for `data` asks for what it did
                {
                    "name": "cloudiness",
                    "name_original": "cloudiness",
                    "grouped": False,
                    "timestamp_position": "instant",
                    "parameters": [
                        {
                            "name": "cloud_cover_layer1",
                            "name_original": "29",
                            "timestamp_position": "instant",
                            "unit": "one_eighth",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_height_layer1",
                            "name_original": "28",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_cover_layer2",
                            "name_original": "31",
                            "timestamp_position": "instant",
                            "unit": "one_eighth",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_height_layer2",
                            "name_original": "30",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_cover_layer3",
                            "name_original": "33",
                            "timestamp_position": "instant",
                            "unit": "one_eighth",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_height_layer3",
                            "name_original": "32",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_cover_layer4",
                            "name_original": "35",
                            "timestamp_position": "instant",
                            "unit": "one_eighth",
                            "aggregation": "instant",
                        },
                        {
                            "name": "cloud_height_layer4",
                            "name_original": "34",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                    ],
                },
                {
                    "name": "temperature_extreme",
                    "name_original": "temperature_extreme",
                    "grouped": False,
                    "timestamp_position": "end",
                    "parameters": [
                        # "min, 2 gånger per dygn, kl 06 och 18", "Samplingstid = 12 timmar": read at 06 and 18 UTC,
                        # over the 12 hours before
                        {
                            "name": "temperature_air_min_2m_last_12h",
                            "name_original": "26",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        # "max, 2 gånger per dygn, kl 06 och 18"
                        {
                            "name": "temperature_air_max_2m_last_12h",
                            "name_original": "27",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                    ],
                },
            ],
        },
        {
            "name": "daily",
            "name_original": "daily",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": False,
                    "parameters": [
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "2",
                            "timestamp_position": "start",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_max_2m",
                            "name_original": "20",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m",
                            "name_original": "19",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "5",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "snow_depth",
                            "name_original": "8",
                            "timestamp_position": "instant",
                            "unit": "meter",
                            "aggregation": "instant",
                        },
                    ],
                },
            ],
        },
        {
            "name": "monthly",
            "name_original": "monthly",
            "periods": ["historical", "recent"],
            "date_required": False,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": False,
                    "timestamp_position": "start",
                    "parameters": [
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "22",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "23",
                            "unit": "millimeter",
                        },
                    ],
                },
            ],
        },
    ],
}
SmhiObservationMetadata = build_metadata_model(_SmhiObservationMetadataSpec, "SmhiObservationMetadata")
