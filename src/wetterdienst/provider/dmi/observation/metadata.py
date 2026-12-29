# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DMI (Danish Meteorological Institute) climate data observation metadata."""

from __future__ import annotations

from wetterdienst.model.metadata import CC_BY_4_0, DATASET_NAME_DEFAULT, LicenseModel, build_metadata_model

# DMI's climateData `stationValue` collection returns every available parameter for a
# station/resolution/date-range in a single request, so each resolution is modelled as one
# grouped default dataset. `name_original` is the raw DMI parameterId.
#
# Only the parameters with a canonical equivalent are mapped here (GH-3622).

# Parameters available at every resolution (hour, day, month, year).
_BASE_PARAMETERS = [
    {
        "name": "temperature_air_mean_2m",
        "name_original": "mean_temp",
        "unit": "degree_celsius",
    },
    {
        "name": "temperature_air_max_2m",
        "name_original": "max_temp_w_date",
        "unit": "degree_celsius",
    },
    {
        "name": "temperature_air_min_2m",
        "name_original": "min_temp",
        "unit": "degree_celsius",
    },
    {
        "name": "humidity_relative_mean",
        "name_original": "mean_relative_hum",
        "unit": "percent",
    },
    {
        # DMI's mean_pressure is reduced to mean sea level (observed parameter "pressure_at_sea").
        "name": "pressure_air_sea_level_mean",
        "name_original": "mean_pressure",
        "unit": "hectopascal",
    },
    {
        "name": "precipitation_amount",
        "name_original": "acc_precip",
        "unit": "millimeter",
    },
    {
        "name": "wind_speed_mean",
        "name_original": "mean_wind_speed",
        "unit": "meter_per_second",
    },
    {
        # maximum of the 10-minute mean wind speed
        "name": "wind_speed_rolling_mean_max",
        "name_original": "max_wind_speed_10min",
        "unit": "meter_per_second",
    },
    {
        # maximum 3-second (gust) wind speed
        "name": "wind_gust_max",
        "name_original": "max_wind_speed_3sec",
        "unit": "meter_per_second",
    },
    {
        "name": "wind_direction_mean",
        "name_original": "mean_wind_dir",
        "unit": "degree",
    },
]

# Heating degree days are aggregated from day resolution upwards. DMI publishes them as two fields, by country:
# `acc_heating_degree_days_17` (17 degrees Celsius minus the daily mean temperature; "graddage - Danmark") and
# `acc_heating_degree_days_19` (19 degrees; "graddage - Grønland"). A station has one of the two: the stations of the
# 17 (06019 to 06197, Denmark) and of the 19 (04203 to 04416, Greenland) do not overlap in the days of 2024-01-10 to
# 2024-01-12 nor in the months and years of 2022 and 2023 (read 2026-10-31). So the reader reads the 19 as the 17
# (`_FIELD_SERVED_AS` of `api.py`) and both are the one parameter, whose base is that of the station's country
# (GH-3622).
_HEATING_DEGREE_DAY = {
    "name": "heating_degree_day",
    "name_original": "acc_heating_degree_days_17",
    "unit": "degree_celsius_day",
}
# The highest and lowest of the hourly means of the pressure reduced to mean sea level of the day (DMI: "highest hourly
# value of mean_pressure within a day"), of the month and of the year (the highest and lowest of the underlying daily
# values). Not published at the hour. Published for 45 stations, 38 in Greenland (04xxx) and 7 of 06007 to 06014, none
# of the 06019 to 06197 of Denmark (day, month and year of 2022 to 2024, read 2026-10-31).
_PRESSURE_EXTREMES = [
    {
        "name": "pressure_air_sea_level_max",
        "name_original": "max_pressure",
        "unit": "hectopascal",
    },
    {
        "name": "pressure_air_sea_level_min",
        "name_original": "min_pressure",
        "unit": "hectopascal",
    },
]

# Sunshine, radiation and cloud cover are published for a part of the stations only (the cloud cover of the hours for
# 15 stations, all in Greenland, the sunshine of the hours for 28, read 2026-10-30).
_SUNSHINE_HOURLY = {
    # the minutes of the hour with sunshine ("sun_last1h_glob" of metObs)
    "name": "sunshine_duration",
    "name_original": "bright_sunshine",
    "unit": "minute",
}
_SUNSHINE = {
    # the sum of the hours of the underlying hourly values, in hours
    "name": "sunshine_duration",
    "name_original": "bright_sunshine",
    "unit": "hour",
}
_HUMIDITY_RELATIVE_EXTREMES = [
    {
        "name": "humidity_relative_max",
        "name_original": "max_relative_hum",
        "unit": "percent",
    },
    {
        "name": "humidity_relative_min",
        "name_original": "min_relative_hum",
        "unit": "percent",
    },
]
_CLOUD_COVER_MEAN = {
    "name": "cloud_cover_total_mean",
    "name_original": "mean_cloud_cover",
    "unit": "percent",
}
# Counts of the days of a month or a year on which a threshold was passed. DMI counts the precipitation days at "greater
# than or equal to" 0.1, 1 and 10 mm, the ice days at a maximum below 0 and the frost days at a minimum below 0 degrees
# Celsius, as the canonical names do. The summer days ("maximum temperature > 25 °C") and the tropical nights ("minimum
# temperature > 20 °C") are counted past the threshold, where `count_days_summer` and `count_days_tropical_night` count
# from it (GH-3622): DMI's monthly counts equal the days of its daily values above the threshold in all 157 months it
# published for 2010 to 2023 (of 168) at each of 06180, 06070 and 06041, and fall short of the days at it or above in
# 5, 13 and 1 of them for the summer days (06180, 06070, 06041) and in 0, 1 and 1 for the tropical nights.
_DAY_COUNTS = [
    {
        "name": "count_days_ice",
        "name_original": "no_ice_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_frost",
        "name_original": "no_frost_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_summer",
        "name_original": "no_summer_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_tropical_night",
        "name_original": "no_tropical_nights",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_precipitation_amount_ge_0_1mm",
        "name_original": "no_days_acc_precip_01",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_precipitation_amount_ge_1mm",
        "name_original": "no_days_acc_precip_1",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_precipitation_amount_ge_10mm",
        "name_original": "no_days_acc_precip_10",
        "unit": "dimensionless",
    },
]

# The global radiation of a day, a month and a year (the sum of the underlying hourly values), which DMI publishes in
# MJ/m2: "for hourly time resolution the unit is W/m^2, for all other time resolutions the unit is MJ/m^2"
# (https://www.dmi.dk/friedata/dokumentation/climate-data, parameter table, read 2026-10-31), declared as it is
# (before the library had the unit, the reader multiplied it by 1000 to declare kJ/m2: GH-3622, GH-3752).
_RADIATION_SUM = {
    "name": "radiation_global",
    "name_original": "mean_radiation",
    "unit": "megajoule_per_square_meter",
}
# The mean vapour pressure, from the hourly values of the mean temperature and the mean relative humidity
# (DMI: "calculation method of mean_vapour_pressure"), published from the day on. It is not checked itself, only the
# two it is computed from are (its records still carry `qcStatus` `manual`, which here refers to those two). For
# Greenland and the Faroe Islands DMI computes the daily, monthly and yearly value (and the hourly ones they are
# computed from) from however many values exist, even one, and publishes how many in the field
# `noValuesInCalculation` of every record (DMI customer service, 2026-11-12): at 04219 (Qeqertarsuaq Heliport) the
# five daily records between 2026-01-08 and 2026-01-15 hold 0.0 hPa, marked `validity:false`, from 1 or 2 values, and
# that of 2026-04-20 from 7. The reader serves the count as the token `n:<count>` of `quality_flags` and the check
# `source` flags a value of too few of them (`SOURCE_COUNTS` in `model/source_flags.py`, GH-4027).
_VAPOUR_PRESSURE = {
    "name": "pressure_vapor_mean",
    "name_original": "mean_vapour_pressure",
    "unit": "hectopascal",
}
# Counts of the days on which DMI's own threshold was passed (DMI's calculation table, read 2026-10-31). Each is
# `>=` or `>` or `<` as DMI writes it, and each was held to the daily values DMI publishes (GH-3622):
# - `no_cold_days`: the days with `min_temp` "less than -10 °C" (`<` fits the monthly counts of 04339, 04250 and 04320
#   of 2011 to 2025 in 152 of 153, 176 of 177 and 180 of 180 months, `<=` in 135, 157 and 172);
# - `no_windy_days`, `no_stormy_days`, `no_days_w_storm`, `no_days_w_hurricane`: the days with `max_wind_speed_10min`
#   (the highest 10-minute mean of the day, `wind_speed_rolling_mean_max`) "greater or equal to" 10.8, 20.8, 24.5 and
#   28.5 m/s; the parameter table calls it "mean wind speed" but the daily mean does not fit the counts (2 of 60 months
#   at 06180 for the windy days against 59 for the maximum), `>` does not either (121 of 145 months at 04339);
# - `no_clear_days` and `no_cloudy_days`: the days with `mean_cloud_cover` "less than 20%" and "greater than 80%",
#   published for every day as 1 or 0 and summed for months and years (every one of 5,404, 5,142 and 5,245 days of
#   04220, 04250 and 04270 is as `<` 20 and `>` 80 say, 63, 74 and 84 days have exactly 80);
# - `no_days_snow_cover`: the days with `snow_depth` "greater than 0" and `snow_cover` "greater than 50" (percent), in
#   the months of 2011 to 2015 at five stations (all 35 months of 06180).
_COUNTS_OF_DAYS_PAST_A_THRESHOLD = [
    {
        "name": "count_days_temperature_air_min_2m_lt_minus_10c",
        "name_original": "no_cold_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_wind_speed_rolling_mean_max_ge_10_8mps",
        "name_original": "no_windy_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_wind_speed_rolling_mean_max_ge_20_8mps",
        "name_original": "no_stormy_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_wind_speed_rolling_mean_max_ge_24_5mps",
        "name_original": "no_days_w_storm",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_wind_speed_rolling_mean_max_ge_28_5mps",
        "name_original": "no_days_w_hurricane",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_snow_cover_gt_50pct",
        "name_original": "no_days_snow_cover",
        "unit": "dimensionless",
    },
]
_CLEAR_AND_CLOUDY_DAYS = [
    {
        "name": "count_days_cloud_cover_total_mean_lt_20pct",
        "name_original": "no_clear_days",
        "unit": "dimensionless",
    },
    {
        "name": "count_days_cloud_cover_total_mean_gt_80pct",
        "name_original": "no_cloudy_days",
        "unit": "dimensionless",
    },
]
# The greatest depth of snow of a month and of a year (the highest of the daily `snow_depth`), published for 115
# stations, with the date it was reached.
_SNOW_DEPTH_MAX = {
    "name": "snow_depth_max",
    "name_original": "max_snow_depth",
    "unit": "centimeter",
}
# The soil temperature at 10 cm: the mean of the hour, and of the day the average of the hourly values.
_SOIL_TEMPERATURE = {
    "name": "temperature_soil_mean_0_1m",
    "name_original": "temp_soil_10",
    "unit": "degree_celsius",
}

# Five parameters that DMI publishes for part of its stations only, read from the live service on 2026-11-01 (GH-3622).
# `snow_cover` is a daily value of 2011-01-01 to 2015-11-21 and nothing else (hour, month and year come back empty);
# the other four are published by the hour and the day, with no month or year. The daily value is the average of the
# hourly values, as DMI's calculation table says, except the minutes of leaf wetness, which the day adds up (see
# `_LEAF_WETNESS`). `snow_cover` is the daily value of the climate data and stops there on 2015-11-21 for every
# station, in and out of season, although DMI says it is still observed (see `_SNOW_COVER`).
#
# DMI's climatologists do not check `temp_grass`, `leaf_moisture` and `vapour_pressure_deficit_mean` (DMI customer
# service, 2026-11-12; their records carry `qcStatus` `none`), so their values can be wrong. The library marks no
# value for that: `qcStatus` is no verdict (`docs/data/plausibility/judging.md`, the check `source`), and the range
# check of the table judges them like any other quantity (GH-3762).
#
# The air temperature at grass height, "5-20 cm over terrain": the mean of the hour (`temp_grass_mean_past1h`). Not
# quality controlled by DMI (see above).
_GRASS_TEMPERATURE = {
    "name": "temperature_air_mean_grass_height",
    "name_original": "temp_grass",
    "unit": "degree_celsius",
}
# The soil temperature at a depth of 30 cm, daily only: DMI's day is the "average of all hourly values within a day",
# a mean, but it names no metObs parameter for the hourly value ("N/A" in the calculation table), and the 10 cm value
# beside it is documented as the mean of the hour (`temp_soil_mean_past1h`). A source that states no statistic below
# daily takes a spot name (GH-2657), so the hourly value of `temp_soil_30` waits for DMI's answer (GH-3622).
_SOIL_TEMPERATURE_30 = {
    "name": "temperature_soil_mean_0_3m",
    "name_original": "temp_soil_30",
    "unit": "degree_celsius",
}
# The minutes of the hour with a wet leaf (`leav_hum_dur_past1h` of metObs, 0 to 60). DMI's calculation table says the
# day is "average of all hourly values within a day", but the values are the sum: a mean of minutes cannot pass 60,
# and 06135 has 1332.0, 39.0 and 364.0 on 2025-06-10 to 12 (the fixture of the tests), 06068 1440.0 (24 times 60.0)
# on 2025-06-11 (GH-3622). DMI customer service confirms the sum, and that it is computed only when at least 22
# hourly values exist (2026-11-12, GH-3762). Not quality controlled by DMI (see above).
_LEAF_WETNESS = {
    "name": "leaf_wetness_duration",
    "name_original": "leaf_moisture",
    "unit": "minute",
}
# The share of the ground covered by snow, in percent, observed by hand once a day like the snow depth
# (`snow_cover_man` of metObs; DMI: "derived directly ..., but codes are changed to %"), a day of 06:00 to 06:00 UTC
# labelled by the date it begins. All 62,399 values of 91 stations are whole percent from 0 to 100,
# and none is a sentinel. The climate data holds no value after 2015-11-21 (read live and key-less on 2026-11-12: the
# last day of 74 of the 91 stations is 2015-11-21, the others end earlier, and none has a record from 2015-11-22 to
# the day of the read, the seasons 2024/25 and 2025/26 and October and November 2026 included; `snow_depth` of the
# same collection goes on to 2026-11-11), although DMI says it is still observed, by about 91 snow observers from 1
# October to 30 April. The observations are published on, as the metObs parameter `snow_cover_man` that the table of
# DMI's calculation names as the source: codes 0 to 4 and not percent, at 80 to 86 stations (GH-3762). DMI customer
# service (2026-11-19): the observer reports 0 where less than a quarter of the ground is covered, 1 for about a
# quarter, 2 for about half, and so on; metObs is raw data that nobody checks, the climate data is checked by DMI's
# climatologists, and the stop may be because `snow_cover` is no longer checked (asked of the climatologists, no answer
# yet). The library reads the climate data only, so it has nothing after the stop to serve.
_SNOW_COVER = {
    "name": "snow_cover",
    "name_original": "snow_cover",
    "unit": "percent",
}
# The vapour pressure deficit, from the hourly mean temperature and mean relative humidity ("Calculation method for
# vapour_pressure_deficit_mean"), in kPa. Not quality controlled by DMI (see above).
_VAPOUR_PRESSURE_DEFICIT = {
    "name": "vapor_pressure_deficit_mean",
    "name_original": "vapour_pressure_deficit_mean",
    "unit": "kilopascal",
}
# The mean wind direction of the 10 minutes before minute 0 (DMI: "Mean wind direction (10 minutes average) at minute
# 0", hourly only), beside `mean_wind_dir`, which is the mean of the hour. DMI's record of `from` 00:00 and `to` 01:00
# holds the value of 01:00 UTC, so the reader stamps it by `to` (`api.py`; at 04220 on 2025-11-21 the records of 00:00,
# 03:00, 04:00 and 05:00 hold 208, 133, 181 and 171, the 10-minute `wind_dir` of metObs at 01:00, 04:00, 05:00 and
# 06:00 UTC). DMI codes a calm as 0 at the stations of Greenland, as it does for `mean_wind_dir`, but the
# climate data gives no speed for minute 0, so a 0 here is "calm or north" and is served as given (GH-3762): the calm
# rule of `api.py` (GH-2794) needs the mean wind speed of the same record and is written for `mean_wind_dir` alone.
# At 04220, 35 of the 56 zeros among the 1000 records of 2025-11-20 to 2026-01-01 have a mean wind speed of 0 in the
# same record and 21 one above 0 (up to 2.0 m/s). 360 comes as well (47 stations; read 2026-11-02).
_WIND_DIRECTION_MINUTE_0 = {
    "name": "wind_direction_mean_last_10min",
    "name_original": "mean_wind_dir_min0",
    "unit": "degree",
}

# Not modelled, by decision of the maintainer (GH-3762, 2026-11-12): `no_days_snowfall`, `mean_absolute_humidity`,
# `no_days_fog` and `no_days_thunder`. DMI customer service (2026-11-12): they are climate normals of 1961 to 1990 for
# Greenland only, and `no_days_fog` is no longer calculated, as visibility is no longer quality checked. The library
# has no 30-year-normal resolution, and a normal is no time series.

_HOURLY_PARAMETERS = [
    *_BASE_PARAMETERS,
    _SUNSHINE_HOURLY,
    {
        # the mean intensity of the hour (`radia_glob_past1h` of metObs), in W/m2
        "name": "radiation_global_intensity_mean",
        "name_original": "mean_radiation",
        "unit": "watt_per_square_meter",
    },
    {
        # the reading at minute 0 of the hour (`cloud_cover` of metObs), no mean, of the minute the record ends at: the
        # reader stamps it by `to` (`api.py`, GH-3766)
        "name": "cloud_cover_total",
        "name_original": "mean_cloud_cover",
        "unit": "percent",
        "aggregation": "instant",
    },
    # the extremes and the sums of the 12 and 24 hours up to the report, at 06 and 18 UTC (12 hours; the temperatures
    # also at 12 and 00 UTC for a few stations) and at 00, 06, 12 and 18 UTC (24 hours). DMI's `from` is the start of
    # the last hour of the window, so the reader stamps them by `to`, the end of the window (`api.py`). The
    # temperatures are the highest and lowest of the 12 hourly values before the report (75 of 75 values of 04339, June
    # 2025, for both); the precipitation is the gauge's own reading and within a few tenths of a millimetre of the sum
    # of the hourly values (33 of 39 12 hour and 38 of 44 24 hour values of the month are the sum to a tenth)
    {
        "name": "temperature_air_max_2m_last_12h",
        "name_original": "max_temp_12h",
        "unit": "degree_celsius",
    },
    {
        "name": "temperature_air_min_2m_last_12h",
        "name_original": "min_temperature_12h",
        "unit": "degree_celsius",
    },
    {
        "name": "precipitation_amount_last_12h",
        "name_original": "acc_precip_past12h",
        "unit": "millimeter",
    },
    {
        "name": "precipitation_amount_last_24h",
        "name_original": "acc_precip_past24h",
        "unit": "millimeter",
    },
    _SOIL_TEMPERATURE,
    _GRASS_TEMPERATURE,
    _LEAF_WETNESS,
    _VAPOUR_PRESSURE_DEFICIT,
    _WIND_DIRECTION_MINUTE_0,
]

_DAILY_PARAMETERS = [
    *_BASE_PARAMETERS,
    *_PRESSURE_EXTREMES,
    *_HUMIDITY_RELATIVE_EXTREMES,
    _SUNSHINE,
    _CLOUD_COVER_MEAN,
    _RADIATION_SUM,
    _VAPOUR_PRESSURE,
    _SOIL_TEMPERATURE,
    _GRASS_TEMPERATURE,
    _SOIL_TEMPERATURE_30,
    _LEAF_WETNESS,
    _VAPOUR_PRESSURE_DEFICIT,
    _SNOW_COVER,
    *_CLEAR_AND_CLOUDY_DAYS,
    {
        # measured by hand once a day, at 07:00 UTC (`snow_depth_man` of metObs), and so a reading of the day of 06:00
        # to 06:00 UTC that it falls in the start of. DMI turns the codes of the source into numbers: -1 ("less than
        # 0.5 cm") is 0.5 and -2 is 0
        "name": "snow_depth_manual",
        "name_original": "snow_depth",
        "unit": "centimeter",
        "aggregation": "instant",
    },
    {
        # maximum 30-minute precipitation within the day, from 23:31 local time of the previous day (GH-2614)
        "name": "precipitation_amount_max_30min",
        "name_original": "max_precip_30m",
        "unit": "millimeter",
    },
    _HEATING_DEGREE_DAY,
]

# Monthly aggregates add mean daily extremes, relative-humidity extremes, the
# maximum 24-hour precipitation total and the counts of days.
_MONTHLY_PARAMETERS = [
    *_BASE_PARAMETERS,
    *_PRESSURE_EXTREMES,
    _HEATING_DEGREE_DAY,
    _SUNSHINE,
    _CLOUD_COVER_MEAN,
    _RADIATION_SUM,
    _VAPOUR_PRESSURE,
    _SNOW_DEPTH_MAX,
    *_DAY_COUNTS,
    *_COUNTS_OF_DAYS_PAST_A_THRESHOLD,
    *_CLEAR_AND_CLOUDY_DAYS,
    {
        "name": "temperature_air_max_2m_mean",
        "name_original": "mean_daily_max_temp",
        "unit": "degree_celsius",
    },
    {
        "name": "temperature_air_min_2m_mean",
        "name_original": "mean_daily_min_temp",
        "unit": "degree_celsius",
    },
    *_HUMIDITY_RELATIVE_EXTREMES,
    {
        "name": "precipitation_amount_max",
        "name_original": "max_precip_24h",
        "unit": "millimeter",
    },
]

# Yearly aggregates are the monthly ones, the relative-humidity extremes included.
_ANNUAL_PARAMETERS = list(_MONTHLY_PARAMETERS)


# The place of the stamp in the period of a value (GH-3134), by canonical name, where `docs/data/time_reference/dmi.md`
# gives one: the hourly stamp is DMI's `from`, the start of the hour, but for the 12 and 24 hour values and the
# minute-0 wind direction (stamped by `to`, the end of their window) and the cloud cover (the reading at minute 0). A
# parameter that the page leaves open (`mean_pressure`, and the Greenland values of the hour or of minute 0) has none.
# The base lists are shared by all resolutions, so the positions are put on copies.
_HOURLY_POSITIONS = {
    "precipitation_amount_last_12h": "end",
    "precipitation_amount_last_24h": "end",
    "temperature_air_max_2m_last_12h": "end",
    "temperature_air_min_2m_last_12h": "end",
    "wind_direction_mean_last_10min": "end",
    "cloud_cover_total": "instant",
    "leaf_wetness_duration": "start",
    "precipitation_amount": "start",
    "radiation_global_intensity_mean": "start",
    "sunshine_duration": "start",
    "temperature_air_max_2m": "start",
    "temperature_air_mean_grass_height": "start",
    "temperature_air_min_2m": "start",
    "temperature_soil_mean_0_1m": "start",
    "vapor_pressure_deficit_mean": "start",
    "wind_speed_mean": "start",
    "wind_speed_rolling_mean_max": "start",
}

# The daily stamp is the date the local civil day begins on; the 30-minute maximum precipitation is a window that
# ends on it. The snow values read by hand have none.
_DAILY_POSITIONS = {
    "precipitation_amount_max_30min": "end",
    "cloud_cover_total_mean": "start",
    "count_days_cloud_cover_total_mean_gt_80pct": "start",
    "count_days_cloud_cover_total_mean_lt_20pct": "start",
    "heating_degree_day": "start",
    "humidity_relative_max": "start",
    "humidity_relative_mean": "start",
    "humidity_relative_min": "start",
    "leaf_wetness_duration": "start",
    "precipitation_amount": "start",
    "pressure_air_sea_level_max": "start",
    "pressure_air_sea_level_mean": "start",
    "pressure_air_sea_level_min": "start",
    "pressure_vapor_mean": "start",
    "radiation_global": "start",
    "sunshine_duration": "start",
    "temperature_air_max_2m": "start",
    "temperature_air_mean_2m": "start",
    "temperature_air_mean_grass_height": "start",
    "temperature_air_min_2m": "start",
    "temperature_soil_mean_0_1m": "start",
    "temperature_soil_mean_0_3m": "start",
    "vapor_pressure_deficit_mean": "start",
    "wind_direction_mean": "start",
    "wind_gust_max": "start",
    "wind_speed_mean": "start",
    "wind_speed_rolling_mean_max": "start",
}


def _positioned(parameters: list[dict], positions: dict[str, str]) -> list[dict]:
    """Return copies of the parameters that carry the position of their name in `positions`."""
    unknown = set(positions) - {parameter["name"] for parameter in parameters}
    if unknown:
        msg = f"positions for parameters that are not declared: {sorted(unknown)}"
        raise ValueError(msg)
    return [
        {**parameter, "timestamp_position": positions[parameter["name"]]}
        if parameter["name"] in positions
        else parameter
        for parameter in parameters
    ]


def _default_dataset(parameters: list[dict], timestamp_position: str | None = None) -> dict:
    return {
        "name": DATASET_NAME_DEFAULT,
        "name_original": DATASET_NAME_DEFAULT,
        "grouped": True,
        "timestamp_position": timestamp_position,
        "parameters": parameters,
    }


_DmiObservationMetadataSpec = {
    "name_short": "DMI",
    "name_english": "Danish Meteorological Institute",
    "name_local": "Danmarks Meteorologiske Institut",
    "country": "Denmark",
    "country_code": "DK",
    "copyright": "© DMI (Danish Meteorological Institute), CC BY 4.0",
    # "DMI's Open Data are distributed under the Creative Commons License CC BY 4.0", on DMI's terms of use
    "license": LicenseModel(
        spdx_id=CC_BY_4_0.spdx_id,
        name=CC_BY_4_0.name,
        url="https://www.dmi.dk/friedata/dokumentation/terms-of-use",
    ),
    "attribution": "© DMI (Danish Meteorological Institute)",
    "url": "https://www.dmi.dk/friedata/",
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["europe", "north_america"],
        "country_codes": ["DK"],
        "bbox": [-75.0, 54.0, 16.0, 84.0],
    },
    "timezone": "Europe/Copenhagen",
    "auth": False,
    "station_id_list": {"resolution": "daily", "dataset": "data", "ids": ["wmo_id", "wigos_id"]},
    "resolutions": [
        {
            "name": "hourly",
            "name_original": "hour",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [_default_dataset(_positioned(_HOURLY_PARAMETERS, _HOURLY_POSITIONS))],
        },
        {
            "name": "daily",
            "name_original": "day",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [_default_dataset(_positioned(_DAILY_PARAMETERS, _DAILY_POSITIONS))],
        },
        {
            "name": "monthly",
            "name_original": "month",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [_default_dataset(_MONTHLY_PARAMETERS, "start")],
        },
        {
            "name": "annual",
            "name_original": "year",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [_default_dataset(_ANNUAL_PARAMETERS, "start")],
        },
    ],
}
DmiObservationMetadata = build_metadata_model(_DmiObservationMetadataSpec, "DmiObservationMetadata")
