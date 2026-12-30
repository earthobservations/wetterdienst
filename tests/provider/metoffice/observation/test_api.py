# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for Met Office (MIDAS Open) observation provider."""

import datetime as dt
import ssl
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from aiohttp import ClientPayloadError, ClientResponseError, ClientSSLError, ServerDisconnectedError
from fsspec.exceptions import FSTimeoutError

from wetterdienst.exceptions import DownloadError
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest
from wetterdienst.provider.metoffice.observation.parser import (
    climatological_days,
    parse_station_metadata,
    parse_values,
    parse_window_rows,
    split_days_a_release_completes,
)

UTC = ZoneInfo("UTC")

# a busy long-running station (Lerwick, Shetland) present across most MIDAS Open datasets
LERWICK = "00009"


def _badc(header_rows: bytes, columns: str, data_rows: bytes) -> bytes:
    """Assemble a minimal BADC-CSV file: G-attribute header, a bare ``data`` line, table, trailer."""
    return header_rows + b"data\n" + columns.encode() + b"\n" + data_rows + b"end data\n"


def test_parse_station_metadata_keeps_the_path_components_of_a_stations_files() -> None:
    """The catalogue's own columns, which the values step resolves a station's files by, stay in the frame."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\ntitle,G,Midas-open: Station site metadata\n",
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year",
        b"00001,FOULA,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n",
    )
    df = parse_station_metadata(content)
    assert df.select("station_id", "name", "historic_county", "station_file_name").rows() == [
        ("00001", "FOULA", "shetland", "foula"),
    ]
    assert parse_station_metadata(_badc(b"Conventions,G,BADC-CSV,1\n", "src_id", b"")).is_empty()


_TEMPERATURE_HEADER = (
    "ob_end_time,ob_hour_count,met_domain_name,max_air_temp,max_air_temp_q,min_air_temp,min_air_temp_q"
)
_MIN = frozenset({"min_air_temp"})


def _days(rows: bytes, columns: list[str] | None = None, **kwargs: object) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Build the days of a daily temperature file of `rows`, and the days left out (GH-3137)."""
    content = _badc(b"Conventions,G,BADC-CSV,1\n", _TEMPERATURE_HEADER, rows)
    window_rows = parse_window_rows(
        content, time_column="ob_end_time", columns=columns or ["max_air_temp", "min_air_temp"]
    )
    return climatological_days(window_rows, _MIN, **kwargs)  # ty: ignore[invalid-argument-type]


def test_a_12_hour_station_day_is_the_extreme_of_the_evening_before_and_the_night() -> None:
    """The day D of a 12 hour station is 09-09Z: the 09-21Z row ending 21Z on D-1 and the 21-09Z row ending 09Z on D.

    Heathrow 2025-07-11 (GH-3137): the night row ending 09:00 on the 11th has a maximum of 27.1, the day row ending
    21:00 on the 11th 32.4 and the one ending 21:00 on the 10th 31.7; the day stamped the 11th is 31.7, not 32.4
    (the afternoon of the 11th is the day stamped the 12th). The minimum is the night's, the evening before's 17.8
    being higher.
    """
    days, left_out = _days(
        b"2025-07-10 21:00:00,12,NCM,31.7,6,17.8,6\n"
        b"2025-07-11 09:00:00,12,NCM,27.1,6,17.1,6\n"
        b"2025-07-11 21:00:00,12,NCM,32.4,6,18.6,6\n"
        b"2025-07-12 09:00:00,12,NCM,28.0,6,17.9,6\n"
    )
    assert left_out.is_empty()
    assert days.sort("parameter", "timestamp").select("parameter", "timestamp", "value").rows() == [
        ("max_air_temp", dt.datetime(2025, 7, 11, tzinfo=UTC), 31.7),
        ("max_air_temp", dt.datetime(2025, 7, 12, tzinfo=UTC), 32.4),
        ("min_air_temp", dt.datetime(2025, 7, 11, tzinfo=UTC), 17.1),
        ("min_air_temp", dt.datetime(2025, 7, 12, tzinfo=UTC), 17.9),
    ]


def test_the_flags_of_a_12_hour_day_are_those_of_the_half_that_gave_the_extreme() -> None:
    """The `quality_flags` of the day are those of the row its value is of, the maximum's and the minimum's apart."""
    days, _ = _days(
        b"2000-01-01 21:00:00,12,NCM,9.0,4,1.0,6\n2000-01-02 09:00:00,12,NCM,5.0,2006,2.0,4\n",
        columns=["max_air_temp", "min_air_temp"],
    )
    assert days.sort("parameter").select("parameter", "value", "quality_flags").rows() == [
        ("max_air_temp", 9.0, "4"),
        ("min_air_temp", 1.0, "6"),
    ]


def test_a_24_hour_station_day_is_its_24_hour_row_ending_09z_as_given() -> None:
    """A 24 hour row ending 09:00 on D is the day D, with its own flags (GH-3137)."""
    days, left_out = _days(b"2000-01-01 09:00:00,24,DLY3208,5.4,4,0.3,4\n2000-01-02 09:00:00,24,DLY3208,6.1,6,-1.2,6\n")
    assert left_out.is_empty()
    assert days.sort("parameter", "timestamp").select("parameter", "timestamp", "value", "quality_flags").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC), 5.4, "4"),
        ("max_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), 6.1, "6"),
        ("min_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC), 0.3, "4"),
        ("min_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), -1.2, "6"),
    ]


def test_a_day_with_both_kinds_of_row_is_the_24_hour_row() -> None:
    """The 09-21Z row of D lies outside the 24 hours ending 09Z on D, so it must not win (GH-3137).

    Goudhurst 2015-06-25: the 24 hour row 20.0, the day row ending 21:00 on the 25th 22.3 (which the old reader
    returned for the 25th). Here the evening row of the 1st (9.0), the night row (4.8) and the day row ending
    21:00 on the 2nd (22.3) are 12 hour rows beside the 24 hour row of 5.4: none changes the value or its flags of
    the 2nd, and the 22.3 is the evening of the 3rd, which has no other half and is left out.
    """
    days, left_out = _days(
        b"2000-01-01 21:00:00,12,AWSDLY,9.0,6,2.0,6\n"
        b"2000-01-02 09:00:00,12,AWSDLY,4.8,6,0.3,6\n"
        b"2000-01-02 09:00:00,24,DLY3208,5.4,4,0.3,4\n"
        b"2000-01-02 21:00:00,12,AWSDLY,22.3,6,3.0,6\n"
    )
    assert left_out.sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC)),
    ]
    assert days.sort("parameter").select("parameter", "timestamp", "value", "quality_flags").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), 5.4, "4"),
        ("min_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), 0.3, "4"),
    ]


def test_a_day_with_only_one_12_hour_half_is_left_out_and_not_returned() -> None:
    """A day without its other half is no value and is told: the 1st has the night only, the 3rd's evening is alone."""
    days, left_out = _days(
        b"2000-01-01 09:00:00,12,NCM,4.8,6,0.3,6\n"
        b"2000-01-02 21:00:00,12,NCM,5.1,6,2.8,6\n"
        b"2000-01-03 09:00:00,12,NCM,3.0,6,1.0,6\n"
    )
    assert days.select("parameter", "timestamp", "value").sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), 5.1),
        ("min_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), 1.0),
    ]
    assert left_out.sort("parameter", "timestamp").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC)),
    ]


def test_a_half_that_is_an_na_is_a_half_that_is_missing() -> None:
    """A 12 hour row of `NA` is no value, so the day of its other half has no value to build and is left out."""
    days, left_out = _days(
        b"2000-01-01 21:00:00,12,NCM,NA,NA,2.0,6\n2000-01-02 09:00:00,12,NCM,4.8,6,0.3,6\n",
    )
    assert days.select("parameter", "timestamp", "value").rows() == [
        ("min_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), 0.3),
    ]
    assert left_out.rows() == [("max_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC))]


def test_a_rows_of_another_window_are_no_part_of_the_day() -> None:
    """Only the three windows of the TD page make a day: a 24 hour row ending 21:00 or a 6 hour row is not read."""
    days, left_out = _days(
        b"2000-01-01 21:00:00,24,X,30.0,6,-9.0,6\n2000-01-01 09:00:00,6,X,31.0,6,-8.0,6\n"
        b"2000-01-01 09:00:00,24,X,5.4,6,0.3,6\n"
    )
    assert left_out.is_empty()
    assert days.sort("parameter")["value"].to_list() == [5.4, 0.3]


def test_two_reports_of_a_window_are_one_extreme() -> None:
    """`NCM` beside `AWSDLY` for the same window gives the larger maximum and the smaller minimum."""
    days, _ = _days(
        b"2000-01-01 21:00:00,12,NCM,8.0,6,2.0,6\n2000-01-01 21:00:00,12,AWSDLY,8.2,4,1.8,4\n"
        b"2000-01-02 09:00:00,12,NCM,4.8,6,0.3,6\n2000-01-02 09:00:00,12,AWSDLY,4.6,4,0.5,4\n"
    )
    assert days.sort("parameter").select("parameter", "value", "quality_flags").rows() == [
        ("max_air_temp", 8.2, "4"),
        ("min_air_temp", 0.3, "6"),
    ]


def test_a_column_that_is_never_reported_in_the_09_21z_half_is_built_from_the_night_alone() -> None:
    """`min_grss_temp` has no value in a row ending 21:00 (GH-3137), so its 12 hour day is the night row alone.

    This is the interim reading until the maintainer decides whether the grass minimum needs both halves: with
    `night_only` the column gets its day from the 21-09Z row; without it, the same rows leave the day out.
    """
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,met_domain_name,min_grss_temp,min_grss_temp_q",
        b"2000-01-01 21:00:00,12,NCM,NA,NA\n2000-01-02 09:00:00,12,NCM,-1.5,6\n",
    )
    rows = parse_window_rows(content, "ob_end_time", ["min_grss_temp"])
    grass = frozenset({"min_grss_temp"})

    days, left_out = climatological_days(rows, grass, grass)
    assert days.select("timestamp", "value", "quality_flags").rows() == [
        (dt.datetime(2000, 1, 2, tzinfo=UTC), -1.5, "6")
    ]
    assert left_out.is_empty()

    days, left_out = climatological_days(rows, grass)
    assert days.is_empty()
    assert left_out.rows() == [("min_grss_temp", dt.datetime(2000, 1, 2, tzinfo=UTC))]


def test_parse_values_drops_multiday_accumulations() -> None:
    """Rows whose period-count column isn't 1 are dropped (multi-day rain accumulations)."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_date,ob_day_cnt,prcp_amt,prcp_amt_q",
        b"2000-01-01 00:00:00,31,146.7,22576\n"  # 31-day accumulation -> dropped
        b"2000-01-02 00:00:00,1,3.7,2576\n",  # genuine single-day value -> kept
    )
    df = parse_values(
        content,
        time_column="ob_date",
        columns=["prcp_amt"],
        granularity="1d",
        period_count_column="ob_day_cnt",
    )
    assert df.to_dicts() == [
        {
            "timestamp": dt.datetime(2000, 1, 2, tzinfo=UTC),
            "parameter": "prcp_amt",
            "value": 3.7,
            "quality_flags": "2576",
        },
    ]


def test_parse_values_scales_visibility_to_metres() -> None:
    """Visibility is stored in decametres and scaled to metres; hourly timestamps are preserved."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_time,visibility,visibility_q",
        b"2015-07-01 13:00:00,1900,6\n",  # 1900 decametres -> 19000 metres (19 km)
    )
    df = parse_values(
        content,
        time_column="ob_time",
        columns=["visibility"],
        granularity="1h",
        scale={"visibility": 10.0},
    )
    assert df.to_dicts() == [
        {
            "timestamp": dt.datetime(2015, 7, 1, 13, 0, tzinfo=UTC),
            "parameter": "visibility",
            "value": 19000.0,
            "quality_flags": "6",
        },
    ]


def test_parse_values_keeps_the_mesql_code_as_the_text_the_file_writes() -> None:
    """MESQL comes back as the text the file writes, not as a float (GH-2018, GH-2758).

    The CEDA documentation (dap.ceda.ac.uk/badc/ukmo-midas/metadata/doc/QC_J_flags.html): "This _q attribute is a
    five digit number (of the form MESQL), where each digit describes one aspect of the quality of a meteorological
    element": M qc_marker, E qc_estimate, S qc_status, Q qc_query, L qc_level. The files write the integer, so
    "2576" is MESQL 02576; a float would give "2576.0".
    """
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_date,ob_day_cnt,prcp_amt,prcp_amt_q",
        b"2000-01-01 00:00:00,1,3.7,2576\n2000-01-02 00:00:00,1,0.0,20001\n2000-01-03 00:00:00,1,1.1,\n",
    )
    df = parse_values(
        content, time_column="ob_date", columns=["prcp_amt"], granularity="1d", period_count_column="ob_day_cnt"
    ).sort("timestamp")
    assert df.get_column("quality_flags").to_list() == ["2576", "20001", None]


def test_a_day_of_nothing_but_na_keeps_the_null_with_its_text_and_an_na_beside_a_value_is_no_flag() -> None:
    """A day of nothing but `NA` keeps the null and `raw:NA`; an `NA` beside a value is no value (GH-2759)."""
    days, left_out = _days(
        b"2000-01-01 09:00:00,24,DLY3208,NA,NA,0.3,6\n"
        b"2000-01-02 09:00:00,24,DLY3208,6.0,6,NA,NA\n"
        b"2000-01-03 09:00:00,24,DLY3208,7.0,4,NA,NA\n"
        b"2000-01-03 09:00:00,24,AWSDLY,NA,NA,NA,NA\n"
    )
    assert left_out.is_empty()
    assert days.select("parameter", "timestamp", "value", "quality_flags").sort("parameter", "timestamp").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC), None, "raw:NA"),
        ("max_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), 6.0, "6"),
        ("max_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), 7.0, "4"),
        ("min_air_temp", dt.datetime(2000, 1, 1, tzinfo=UTC), 0.3, "6"),
        ("min_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), None, "raw:NA"),
        ("min_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), None, "raw:NA"),
    ]


def test_an_na_beside_a_blank_half_is_the_days_null_with_its_text() -> None:
    """A blank row is no report, so an `NA` beside a blank half is the null with `raw:NA` (GH-4747).

    The TD page says of the grass minimum that "For minimum grass temperature and minimum concrete temperature
    ob_end_time is most usually 0900" and that "Where the period of exposure is known to be 21-09Z, then
    ob_hour_count = 12" (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/TD_Table.html); it does not say how a
    missing value is written. A blank night row beside an `NA` evening row has not been observed in a MIDAS Open file:
    this pins what the module does with one, which the maintainer decided to keep, for the grass minimum and the
    maximum and minimum air temperature alike, and with the halves the other way round (an `NA` night row beside a
    blank evening row). A day with a value in a row is no such day, and a day of nothing but blanks has no row.
    """
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,met_domain_name,min_grss_temp,min_grss_temp_q,"
        "max_air_temp,max_air_temp_q,min_air_temp,min_air_temp_q",
        # 2nd: `NA` evening, blank night; 3rd: values; 4th: blank evening, `NA` night; 5th: blanks only
        b"2000-01-01 21:00:00,12,NCM,NA,NA,NA,NA,NA,NA\n"
        b"2000-01-02 09:00:00,12,NCM,,,,,,\n"
        b"2000-01-02 21:00:00,12,NCM,NA,NA,8.0,6,3.0,6\n"
        b"2000-01-03 09:00:00,12,NCM,-1.5,6,5.0,6,1.0,6\n"
        b"2000-01-03 21:00:00,12,NCM,,,,,,\n"
        b"2000-01-04 09:00:00,12,NCM,NA,NA,NA,NA,NA,NA\n"
        b"2000-01-04 21:00:00,12,NCM,,,,,,\n"
        b"2000-01-05 09:00:00,12,NCM,,,,,,\n",
    )
    columns = ["min_grss_temp", "max_air_temp", "min_air_temp"]
    rows = parse_window_rows(content, "ob_end_time", columns)
    days, left_out = climatological_days(rows, frozenset({"min_grss_temp", "min_air_temp"}), frozenset(columns[:1]))

    assert left_out.is_empty()
    na = "raw:NA"
    assert days.select("parameter", "timestamp", "value", "quality_flags").rows() == [
        ("max_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), None, na),
        ("max_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), 8.0, "6"),
        ("max_air_temp", dt.datetime(2000, 1, 4, tzinfo=UTC), None, na),
        ("min_air_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), None, na),
        ("min_air_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), 1.0, "6"),
        ("min_air_temp", dt.datetime(2000, 1, 4, tzinfo=UTC), None, na),
        ("min_grss_temp", dt.datetime(2000, 1, 2, tzinfo=UTC), None, na),
        ("min_grss_temp", dt.datetime(2000, 1, 3, tzinfo=UTC), -1.5, "6"),
        ("min_grss_temp", dt.datetime(2000, 1, 4, tzinfo=UTC), None, na),
    ]


def test_parse_values_empty_input() -> None:
    """A file with no data rows yields a frame without rows, which the core makes the empty long form of."""
    content = _badc(b"Conventions,G,BADC-CSV,1\n", "ob_date,prcp_amt", b"")
    df = parse_values(content, time_column="ob_date", columns=["prcp_amt"], granularity="1d")
    assert df.is_empty()


def test_parse_values_keeps_the_hourly_reading_and_not_the_12_and_24_hour_total_of_its_hour() -> None:
    """A 12 hour rain total ending 09:00 and a 24 hour radiation total are no value of their hour (GH-3137).

    The hourly files hold them beside the readings of their hour, and `max` per hour kept the total: 719 12 hour rows
    and 6 24 hour rows of the 9,299 of Tyndrum 2023, 364 24 hour rows of the 9,084 radiation rows of Kinloss.
    """
    rain = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,prcp_amt,prcp_amt_q",
        b"2023-01-01 09:00:00,1,0.2,1\n2023-01-01 09:00:00,12,5.4,1\n2023-01-01 10:00:00,1,0.0,1\n",
    )
    df = parse_values(
        rain,
        time_column="ob_end_time",
        columns=["prcp_amt"],
        granularity="1h",
        period_count_column="ob_hour_count",
    ).sort("timestamp")
    assert df.get_column("value").to_list() == [0.2, 0.0]
    radiation = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,glbl_irad_amt,glbl_irad_amt_q",
        b"2023-06-01 23:00:00,1,0.0,1\n2023-06-01 23:59:00,24,19000.0,1\n",
    )
    df = parse_values(
        radiation,
        time_column="ob_end_time",
        columns=["glbl_irad_amt"],
        granularity="1h",
        period_count_column="ob_hour_count",
    )
    assert df.get_column("value").to_list() == [0.0]


def test_parse_values_reads_a_calm_wind_direction_as_no_bearing() -> None:
    """A direction of 0 beside a speed of 0 is a calm; beside a speed above 0 it stays, north is 360 (GH-3135)."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_time,wind_direction,wind_direction_q,wind_speed,wind_speed_q",
        b"2023-01-01 00:00:00,0,0,0,0\n2023-01-01 01:00:00,360,0,5,0\n2023-01-01 02:00:00,0,0,1,0\n"
        b"2023-01-01 03:00:00,0,0,NA,NA\n",
    )
    df = parse_values(content, time_column="ob_time", columns=["wind_direction"], granularity="1h").sort("timestamp")
    assert df.select("value", "quality_flags").rows() == [(None, "0,raw:0"), (360.0, "0"), (0.0, "0"), (0.0, "0")]


def test_parse_values_judges_the_gust_direction_against_the_gust_speed() -> None:
    """The 0 of the gust direction is a calm beside a gust speed of 0, whatever the mean speed is (GH-3135)."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,mean_wind_dir,mean_wind_speed,max_gust_dir,max_gust_speed",
        b"2023-01-01 01:00:00,1,0,0,0,0\n2023-01-01 02:00:00,1,90,4,0,0\n2023-01-01 03:00:00,1,0,4,0,9\n",
    )
    df = parse_values(
        content,
        time_column="ob_end_time",
        columns=["mean_wind_dir", "max_gust_dir"],
        granularity="1h",
    ).sort("parameter", "timestamp")
    assert df.select("parameter", "value", "quality_flags").rows() == [
        ("max_gust_dir", None, "raw:0"),
        ("max_gust_dir", None, "raw:0"),
        ("max_gust_dir", 0.0, None),
        ("mean_wind_dir", None, "raw:0"),
        ("mean_wind_dir", 90.0, None),
        ("mean_wind_dir", 0.0, None),
    ]


def test_parse_values_reads_a_sky_obscured_as_no_cloud_amount() -> None:
    """A total cloud amount of 9 is the sky obscured (fog), and 0 to 8 are oktas (GH-3135)."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_time,cld_ttl_amt_id,cld_ttl_amt_id_q",
        b"2023-01-01 00:00:00,8,0\n2023-01-01 01:00:00,9,0\n2023-01-01 02:00:00,0,0\n",
    )
    df = parse_values(content, time_column="ob_time", columns=["cld_ttl_amt_id"], granularity="1h").sort("timestamp")
    assert df.select("value", "quality_flags").rows() == [(8.0, "0"), (None, "0,raw:9"), (0.0, "0")]


def test_parse_values_reads_a_mean_wind_direction_of_999_as_a_code() -> None:
    """A mean wind direction of 999 is no bearing, beside a speed above 0 as the files write it (GH-3909)."""
    # the rows are those of station 00416 in 1979 (the file writes 999 beside a speed of 2.0 and the quality 9), a
    # calm, north as 360 and a missing direction
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,mean_wind_dir,mean_wind_speed,mean_wind_dir_q,mean_wind_speed_q",
        b"1979-01-05 20:00:00,1,999,2.0,9,2009\n1979-01-05 21:00:00,1,0,0.0,0,0\n"
        b"1979-01-05 22:00:00,1,360,4.0,0,0\n1979-01-05 23:00:00,1,NA,NA,NA,NA\n",
    )
    df = parse_values(
        content,
        time_column="ob_end_time",
        columns=["mean_wind_dir"],
        granularity="1h",
        period_count_column="ob_hour_count",
    ).sort("timestamp")
    assert df.select("value", "quality_flags").rows() == [
        (None, "9,raw:999"),
        (None, "0,raw:0"),
        (360.0, "0"),
        (None, "raw:NA"),
    ]


def _fake_jwt(exp: float) -> str:
    """Build a minimal unsigned JWT string carrying just an ``exp`` claim (base64url payload)."""
    import base64  # noqa: PLC0415
    import json  # noqa: PLC0415

    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
    return f"header.{payload}.signature"


def test_ceda_token_is_cached_until_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CEDA token is minted once and reused from cache until shortly before its ``exp`` claim."""
    import json  # noqa: PLC0415
    import time  # noqa: PLC0415
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001
    settings = Settings(auth={"ceda": "user:pass"})
    # the cache is keyed by the secrets themselves, not by what they hold
    creds = settings.auth.ceda

    calls = {"n": 0}

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        calls["n"] += 1
        body = json.dumps({"access_token": _fake_jwt(time.time() + 3 * 24 * 3600)}).encode()
        return File(url=download._TOKEN_URL, content=BytesIO(body), status=200)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)

    first = download.get_ceda_token(settings)
    second = download.get_ceda_token(settings)
    assert first == second
    assert calls["n"] == 1  # second call served from cache, no re-mint

    # an expired cache entry forces a fresh mint
    token, _ = download._TOKEN_CACHE[creds]  # noqa: SLF001
    download._TOKEN_CACHE[creds] = (token, time.time() - 1)  # noqa: SLF001
    download.get_ceda_token(settings)
    assert calls["n"] == 2
    download._TOKEN_CACHE.clear()  # noqa: SLF001


def test_ceda_token_without_credentials_raises_credential_missing() -> None:
    """With no CEDA credentials there is no token, and no empty answer either (GH-5313)."""
    from wetterdienst.exceptions import CredentialMissingError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation.download import get_ceda_token  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415

    with pytest.raises(CredentialMissingError, match="WD_AUTH__CEDA"):
        get_ceda_token(Settings(auth={"ceda": None}))


def test_metoffice_request_without_credentials_raises_credential_missing() -> None:
    """The request says so before anything is asked, as the other networks with a key do (GH-5313)."""
    from wetterdienst.exceptions import CredentialMissingError  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415

    with pytest.raises(CredentialMissingError, match="WD_AUTH__CEDA"):
        MetOfficeObservationRequest(
            parameters=[("daily", "rain", "precipitation_amount")], settings=Settings(auth={"ceda": None})
        )


@pytest.mark.parametrize(
    ("body", "status"),
    [
        pytest.param(b"<html>login page</html>", 200, id="no-json"),
        pytest.param(b'{"detail": "no token here"}', 200, id="no-token"),
        pytest.param(b'["unexpected"]', 200, id="no-object"),
        pytest.param(b'{"access_token": null}', 200, id="null-token"),
        pytest.param(b'{"access_token": ""}', 200, id="empty-token"),
        pytest.param(b"", 302, id="redirect"),
    ],
)
def test_ceda_token_bad_response_raises_a_download_error(
    body: bytes, status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With credentials set, an answer without a token is an error and not an empty Met Office result (GH-5312)."""
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(url=download._TOKEN_URL, content=BytesIO(body), status=status)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(DownloadError, match="token"):
        download.get_ceda_token(Settings(auth={"ceda": "user:pass"}))
    assert not download._TOKEN_CACHE  # noqa: SLF001


def test_ceda_token_exchange_that_never_reached_ceda_raises_no_internet(monkeypatch: pytest.MonkeyPatch) -> None:
    """A token exchange that never reached CEDA raises `NoInternetError`, and is not cached (GH-2640)."""
    from wetterdienst.exceptions import NoInternetError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(
            url=download._TOKEN_URL,  # noqa: SLF001
            content=NoInternetError("Cannot connect to host services.ceda.ac.uk:443"),
            status=503,
        )

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(NoInternetError):
        download.get_ceda_token(Settings(auth={"ceda": "user:pass"}))
    assert not download._TOKEN_CACHE  # noqa: SLF001


def test_ceda_token_exchange_that_is_rate_limited_raises_the_rate_limit_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429 of the token endpoint is CEDA limiting the account, with its wait: raised, not "no token" (GH-4048)."""
    from unittest.mock import MagicMock  # noqa: PLC0415

    from aiohttp import ClientResponseError  # noqa: PLC0415
    from multidict import CIMultiDict, CIMultiDictProxy  # noqa: PLC0415

    from wetterdienst.exceptions import DownloadError, ProviderRateLimitError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001
    error = ClientResponseError(
        request_info=MagicMock(),
        history=(),
        status=429,
        headers=CIMultiDictProxy(CIMultiDict({"Retry-After": "120"})),
    )

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(url=download._TOKEN_URL, content=error, status=429)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(ProviderRateLimitError) as raised:
        download.get_ceda_token(Settings(auth={"ceda": "user:pass"}))
    assert isinstance(raised.value, DownloadError)
    assert raised.value.retry_after == 120
    assert "pass" not in str(raised.value)
    assert not download._TOKEN_CACHE  # noqa: SLF001


def test_ceda_token_valid_until_falls_back_on_unreadable_payload() -> None:
    """A JWT whose payload is valid JSON but not a dict falls back to a short TTL, not a crash."""
    import base64  # noqa: PLC0415
    import json  # noqa: PLC0415
    import time  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415

    # payload decodes to JSON ``null`` -> ["exp"] would be a TypeError; must fall back, not raise
    payload = base64.urlsafe_b64encode(json.dumps(None).encode()).rstrip(b"=").decode()
    valid_until = download._token_valid_until(f"header.{payload}.signature")  # noqa: SLF001
    assert time.time() < valid_until <= time.time() + download._FALLBACK_TTL_SECONDS + 5  # noqa: SLF001


_LISTING = b'{"items": [{"name": "midas-open-v202507-md5s.txt"}, {"name": "midas-open-v202407-md5s.txt"}]}'
_BAD_LISTINGS = [
    pytest.param(b"<html>temporary error</html>", "no JSON", id="no-json"),
    pytest.param(b'["not", "a", "dict"]', "names no release", id="no-object"),
    pytest.param(b'{"items": null}', "names no release", id="no-items"),
    pytest.param(b'{"items": ["x", {"name": "readme"}]}', "names no release", id="no-release"),
]


def _serve_listings(monkeypatch: pytest.MonkeyPatch, *bodies: bytes) -> list[str]:
    """Answer the requests of the archive listing with `bodies`, one each, and give the urls asked."""
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    left = list(bodies)
    asked: list[str] = []

    def _download(**kwargs: object) -> File:
        asked.append(str(kwargs["url"]))
        return File(url=str(kwargs["url"]), content=BytesIO(left.pop(0)), status=200)

    monkeypatch.setattr(fileindex, "download_file", _download)
    return asked


@pytest.mark.parametrize(("body", "reason"), _BAD_LISTINGS)
def test_latest_release_version_bad_listing_is_asked_once_more_and_then_raises(
    body: bytes, reason: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A listing that cannot be read, or names no release, is no answer (GH-5312)."""
    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415

    asked = _serve_listings(monkeypatch, body, body)
    with pytest.raises(DownloadError, match=reason):
        fileindex.latest_release_version(Settings(), token="t")  # noqa: S106
    assert len(asked) == 2


def test_latest_release_version_takes_the_second_answer_after_a_bad_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """One bad body does not fail the request (GH-5312)."""
    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415

    asked = _serve_listings(monkeypatch, b"<html>temporary error</html>", _LISTING)
    assert fileindex.latest_release_version(Settings(), token="t") == "202507"  # noqa: S106
    assert len(asked) == 2


def test_latest_release_version_rate_limited_is_the_rate_limit_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429 of the listing is the `ProviderRateLimitError`, and is not asked again."""
    from wetterdienst.exceptions import ProviderRateLimitError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    asked: list[str] = []

    def _download(**kwargs: object) -> File:
        asked.append(str(kwargs["url"]))
        error = ClientResponseError(request_info=MagicMock(), history=(), status=429)
        return File(url=str(kwargs["url"]), content=error, status=429)

    monkeypatch.setattr(fileindex, "download_file", _download)
    with pytest.raises(ProviderRateLimitError):
        fileindex.latest_release_version(Settings(), token="t")  # noqa: S106
    assert len(asked) == 1


@pytest.mark.parametrize(("body", "reason"), _BAD_LISTINGS[:1])
def test_metoffice_station_list_and_values_raise_for_a_bad_listing(
    body: bytes, reason: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither a station list nor values are answered empty after a listing that cannot be read (GH-5312)."""
    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415

    monkeypatch.setattr(api, "get_ceda_token", lambda _settings: "token")
    _serve_listings(monkeypatch, body, body, body, body)
    request = MetOfficeObservationRequest(parameters=[("daily", "rain", "precipitation_amount")])
    with pytest.raises(DownloadError, match=reason):
        request.all()
    values = api.MetOfficeObservationValues.__new__(api.MetOfficeObservationValues)
    values._sr = MagicMock()  # noqa: SLF001
    with pytest.raises(DownloadError, match=reason):
        values._collect_station_parameter_or_dataset("00001", request.parameters[0].dataset)  # noqa: SLF001


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        pytest.param(b"<html>temporary error</html>", "no BADC-CSV file", id="page"),
        pytest.param(b"<html>\xe9</html>", "no UTF-8", id="other-encoding"),
        pytest.param(b"Conventions,G,BADC-CSV,1\ndata\n", "no BADC-CSV file", id="cut-after-data"),
        pytest.param(b"Conventions,G,BADC-CSV,1\ndata\nend data\n", "no BADC-CSV file", id="no-column-names"),
        pytest.param(b"Conventions,G,BADC-CSV,1\ndata\nsrc_id,stat", "no BADC-CSV file", id="cut-in-the-header"),
        pytest.param(
            b"Conventions,G,BADC-CSV,1\ndata\nsrc_id,station_name\n00001,FOU", "no BADC-CSV file", id="cut-in-a-row"
        ),
    ],
)
def test_metoffice_station_list_raises_for_a_catalogue_that_is_none(
    monkeypatch: pytest.MonkeyPatch, content: bytes, reason: str
) -> None:
    """A catalogue answered with a page, or cut short, is no dataset without stations (GH-5312)."""
    with pytest.raises(DownloadError, match=reason):
        _stations_of(monkeypatch, content)


def test_metoffice_station_list_gives_the_historic_county_as_region(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station's `region` is the county MIDAS files it under, as published (GH-2019).

    The catalogue gives every station a `historic_county`, the first path component of its data files
    (`shetland`), and the request left `region` null; `station_file_name` stays out of the frame.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    content = _badc(
        b"Conventions,G,BADC-CSV,1\ntitle,G,Midas-open: Station site metadata\n",
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year",
        b"00001,FOULA,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n"
        b"00009,LERWICK,lerwick,shetland,Met Office,60.139,-1.183,82,1930,2025\n"
        b"00036,KEW GARDENS,kew-gardens,surrey,Met Office,51.478,-0.295,5,1901,2025\n",
    )
    monkeypatch.setattr(api, "get_ceda_token", lambda _settings: "token")
    monkeypatch.setattr(api, "latest_release_version", lambda _settings, _token: "202507")
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )

    df = MetOfficeObservationRequest(parameters=[("daily", "rain", "precipitation_amount")]).all().df

    assert df.select("station_id", "name", "region").rows() == [
        ("00001", "FOULA", "shetland"),
        ("00009", "LERWICK", "shetland"),
        ("00036", "KEW GARDENS", "surrey"),
    ]
    assert "station_file_name" not in df.columns


def _stations_of(monkeypatch: pytest.MonkeyPatch, content: bytes) -> pl.DataFrame:
    """Give the stations the core hands out for a `station-metadata.csv` of this content."""
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    monkeypatch.setattr(api, "get_ceda_token", lambda _settings: "token")
    monkeypatch.setattr(api, "latest_release_version", lambda _settings, _token: "202507")
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )
    return MetOfficeObservationRequest(parameters=[("daily", "rain", "precipitation_amount")]).all().df


def test_metoffice_station_list_bounds_a_station_by_the_years_of_its_first_and_last_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station starts on 1 January of its first year and ends on 31 December of its last, in UTC (GH-2627)."""
    from wetterdienst.model.schema import STATIONS_SCHEMA  # noqa: PLC0415

    df = _stations_of(
        monkeypatch,
        _badc(
            b"Conventions,G,BADC-CSV,1\ntitle,G,Midas-open: Station site metadata\n",
            "src_id,station_name,station_file_name,historic_county,authority,"
            "station_latitude,station_longitude,station_elevation,first_year,last_year",
            b"00001,FOULA ,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n"
            b"00002,NO POSITION,nowhere,shetland,Met Office,,,,1990,\n",
        ),
    )
    assert df.schema == STATIONS_SCHEMA
    assert df.sort("station_id").to_dicts() == [
        {
            "resolution": "daily",
            "dataset": "rain",
            "station_id": "00001",
            "start_timestamp": dt.datetime(1989, 1, 1, tzinfo=UTC),
            "end_timestamp": dt.datetime(2003, 12, 31, tzinfo=UTC),
            "latitude": 60.154,
            "longitude": -2.074,
            "elevation": 22.0,
            "name": "FOULA",  # the blank the catalogue pads the name with is gone
            "region": "shetland",
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
        {
            "resolution": "daily",
            "dataset": "rain",
            "station_id": "00002",
            "start_timestamp": dt.datetime(1990, 1, 1, tzinfo=UTC),
            "end_timestamp": None,
            "latitude": None,
            "longitude": None,
            "elevation": None,
            "name": "NO POSITION",
            "region": "shetland",
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
    ]


@pytest.mark.parametrize(
    "content",
    [
        _badc(
            b"Conventions,G,BADC-CSV,1\n",
            "src_id,station_name,station_file_name,historic_county,authority,"
            "station_latitude,station_longitude,station_elevation,first_year,last_year",
            b"",
        ),
    ],
    ids=["header-only"],
)
def test_metoffice_station_list_without_a_row_is_the_empty_frame(
    monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    """A dataset whose catalogue lists no station is a network without stations, typed as the stations frame is."""
    from wetterdienst.model.schema import STATIONS_SCHEMA  # noqa: PLC0415

    df = _stations_of(monkeypatch, content)
    assert df.is_empty()
    assert df.schema == STATIONS_SCHEMA


@pytest.mark.parametrize("status", [401, 403])
def test_ceda_token_exchange_that_ceda_refuses_raises_credential_rejected_error(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """A username and password CEDA refuses is raised, naming the setting and not them; no token is cached (GH-3018)."""
    from wetterdienst.exceptions import CredentialRejectedError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(url=download._TOKEN_URL, content=OSError(f"{status}, message='refused'"), status=status)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(CredentialRejectedError, match=f"HTTP {status}") as raised:
        download.get_ceda_token(Settings(auth={"ceda": "ceda-user:ceda-secret"}))
    assert "WD_AUTH__CEDA" in str(raised.value)
    assert "ceda-user" not in f"{raised.value!s}{raised.value!r}"
    assert "ceda-secret" not in f"{raised.value!s}{raised.value!r}"
    assert not download._TOKEN_CACHE  # noqa: SLF001


def test_ceda_token_exchange_that_failed_otherwise_raises_a_download_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a refusal (401, 403) is the credential's: any other failed exchange is a download error (GH-5312)."""
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(url=download._TOKEN_URL, content=OSError("400, message='bad request'"), status=400)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(DownloadError, match="400"):
        download.get_ceda_token(Settings(auth={"ceda": "user:pass"}))


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(FSTimeoutError(), id="timeout"),
        pytest.param(ServerDisconnectedError(), id="dropped connection"),
        pytest.param(ClientPayloadError("body cut short"), id="cut body"),
        pytest.param(ClientResponseError(request_info=MagicMock(), history=(), status=503), id="503"),
        pytest.param(ClientSSLError(MagicMock(), ssl.SSLError("certificate verify failed")), id="tls"),
    ],
)
def test_ceda_token_exchange_that_did_not_answer_raises_a_download_error(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """A CEDA that times out, drops the connection, answers 5xx or fails TLS is an outage, no missing token (GH-3022).

    It was a warning and `None`, and the Met Office request that followed ended as an empty result. The
    URL named is the token API's, and the failure is the `__cause__`; nothing is cached.
    """
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    download._TOKEN_CACHE.clear()  # noqa: SLF001

    def _fake_post(*_args: object, **_kwargs: object) -> File:
        return File(url=download._TOKEN_URL, content=failure, status=503)  # noqa: SLF001

    monkeypatch.setattr(download, "post_file", _fake_post)
    with pytest.raises(DownloadError) as raised:
        download.get_ceda_token(Settings(auth={"ceda": "user:pass"}))
    assert raised.value.url == download._TOKEN_URL  # noqa: SLF001
    assert raised.value.__cause__ is failure
    assert not download._TOKEN_CACHE  # noqa: SLF001


@pytest.mark.parametrize("status", [401, 403])
def test_metoffice_station_list_raises_credential_rejected_error_for_a_refused_token(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """A token CEDA refuses for the station catalogue is raised, not read as a dataset without stations (GH-3018)."""
    from wetterdienst.exceptions import CredentialRejectedError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    monkeypatch.setattr(api, "get_ceda_token", lambda _settings: "token")
    monkeypatch.setattr(api, "latest_release_version", lambda _settings, _token: "202507")
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=OSError(f"{status}, message='refused'"), status=status),
    )
    request = MetOfficeObservationRequest(parameters=[("daily", "rain", "precipitation_amount")])
    with pytest.raises(CredentialRejectedError, match=f"HTTP {status}"):
        request.all()


@pytest.mark.parametrize("status", [401, 403])
def test_metoffice_values_raise_credential_rejected_error_for_a_refused_token(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """A token CEDA refuses for a data file is raised, where a year the archive lacks (404) is not (GH-3018)."""
    from wetterdienst.exceptions import CredentialRejectedError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=OSError(f"{status}, message='refused'"), status=status),
    )
    values = object.__new__(api.MetOfficeObservationValues)
    with pytest.raises(CredentialRejectedError, match=f"HTTP {status}"):
        values._download("https://dap.ceda.ac.uk/badc/x.csv", Settings(cache_disable=True), "token")


@pytest.mark.parametrize("status", [401, 403])
def test_metoffice_release_listing_that_refuses_the_token_raises_credential_rejected_error(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """The release listing is sent the token, and comes first: its refusal is the token's."""
    from wetterdienst.exceptions import CredentialRejectedError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    monkeypatch.setattr(
        fileindex,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=OSError(f"{status}, message='refused'"), status=status),
    )
    with pytest.raises(CredentialRejectedError, match=f"HTTP {status}"):
        fileindex.latest_release_version(Settings(cache_disable=True), "token")


def test_metoffice_release_listing_that_fails_otherwise_stays_a_download_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a refusal is the credential's: a 404 of the listing is a download error as before (GH-2519)."""
    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import fileindex  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    monkeypatch.setattr(
        fileindex,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError("404"), status=404),
    )
    with pytest.raises(DownloadError):
        fileindex.latest_release_version(Settings(cache_disable=True), "token")


def test_a_token_ceda_refuses_is_forgotten() -> None:
    """A refused token leaves the cache, so a revoked one is minted again and not refused for its three days."""
    import time  # noqa: PLC0415

    from wetterdienst.exceptions import CredentialRejectedError  # noqa: PLC0415
    from wetterdienst.provider.metoffice.observation import download  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    settings = Settings(auth={"ceda": "user:pass"})
    download._TOKEN_CACHE.clear()  # noqa: SLF001
    download._TOKEN_CACHE[settings.auth.ceda] = ("token", time.time() + 3600)  # noqa: SLF001
    refused = File(url="https://dap.ceda.ac.uk/x", content=OSError("403, message='refused'"), status=403)
    with pytest.raises(CredentialRejectedError):
        download.raise_if_ceda_rejected(refused, settings)
    assert not download._TOKEN_CACHE  # noqa: SLF001


# ---------------------------------------------------------------------------
# Remote tests -- require a free CEDA account (WD_AUTH__CEDA=<username>:<password>).
# ---------------------------------------------------------------------------

pytest_credentials = pytest.mark.skipif(
    not MetOfficeObservationRequest.is_configured(),
    reason="CEDA credentials not set -- provide WD_AUTH__CEDA=<username>:<password>",
)


@pytest.mark.remote
@pytest_credentials
def test_metoffice_observation_stations() -> None:
    """The daily-rain catalogue resolves and contains the reference station."""
    df = (
        MetOfficeObservationRequest(parameters=[("daily", "rain", "precipitation_amount")])
        .filter_by_station_id(LERWICK)
        .df
    )
    assert df.height == 1
    row = df.row(0, named=True)
    assert row["station_id"] == LERWICK
    assert row["resolution"] == "daily"
    assert row["dataset"] == "rain"
    assert row["name"]  # a non-empty station name
    assert 59.0 < row["latitude"] < 61.0  # Shetland
    assert -2.0 < row["longitude"] < -1.0


@pytest.mark.remote
@pytest_credentials
def test_metoffice_observation_values_daily_rain() -> None:
    """Daily precipitation returns one day-truncated row per day, all non-negative."""
    df = (
        MetOfficeObservationRequest(
            parameters=[("daily", "rain", "precipitation_amount")],
            start=dt.datetime(2023, 7, 1, tzinfo=UTC),
            end=dt.datetime(2023, 7, 10, tzinfo=UTC),
        )
        .filter_by_station_id(LERWICK)
        .values()
        .all()
        .df
    )
    assert not df.is_empty()
    assert df["resolution"].unique().to_list() == ["daily"]
    assert df["parameter"].unique().to_list() == ["precipitation_amount"]
    # one value per day, timestamps truncated to midnight
    assert (df["timestamp"] == df["timestamp"].dt.truncate("1d")).all()
    assert df["timestamp"].n_unique() == df.height
    assert df["value"].min() >= 0.0


@pytest.mark.remote
@pytest_credentials
def test_metoffice_observation_values_daily_temperature_one_row_per_day() -> None:
    """Daily temperature collapses multiple report types to a single row per day/parameter."""
    df = (
        MetOfficeObservationRequest(
            parameters=[("daily", "temperature")],
            start=dt.datetime(2023, 7, 1, tzinfo=UTC),
            end=dt.datetime(2023, 7, 5, tzinfo=UTC),
        )
        .filter_by_station_id(LERWICK)
        .values()
        .all()
        .df
    )
    assert not df.is_empty()
    # no (timestamp, parameter) duplicates -> report types were collapsed
    assert df.select("timestamp", "parameter").is_unique().all()
    maxes = df.filter(pl.col("parameter") == "temperature_air_max_2m")
    mins = df.filter(pl.col("parameter") == "temperature_air_min_2m")
    if not maxes.is_empty() and not mins.is_empty():
        joined = maxes.join(mins, on="timestamp", suffix="_min")
        assert (joined["value"] >= joined["value_min"]).all()


def test_metoffice_debug_line_of_a_missing_file_names_the_url_without_its_query(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The DEBUG line of a station-year the archive lacks shows the URL with no query (GH-3394)."""
    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    url = "https://dap.ceda.ac.uk/badc/ukmo-midas-open/data/x.csv"
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=OSError("404"), status=404),
    )
    values = object.__new__(api.MetOfficeObservationValues)
    with caplog.at_level("DEBUG", logger="wetterdienst"):
        assert values._download(f"{url}?download=1&sig=SECRET", Settings(cache_disable=True), None) is None

    (message,) = [record.getMessage() for record in caplog.records if "No MetOffice file" in record.getMessage()]
    assert message.startswith(f"No MetOffice file {url}: ")
    assert "SECRET" not in message
    assert "download=1" not in message


def _split_days(
    rows: bytes, release_year: int | None = 2001
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Split the days of `rows` as the provider does: ``(days, half window, awaiting, whole)``.

    ``whole`` is the days `climatological_days` built, before the split, to compare with.
    """
    content = _badc(b"Conventions,G,BADC-CSV,1\n", _TEMPERATURE_HEADER, rows)
    window_rows = parse_window_rows(content, time_column="ob_end_time", columns=["max_air_temp", "min_air_temp"])
    whole, left_out = climatological_days(window_rows, _MIN)
    days, half_window, awaiting = split_days_a_release_completes(whole, left_out, window_rows, release_year)
    return days, half_window, awaiting, whole


def _split(rows: bytes, release_year: int | None = 2001) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Split the days left out of a daily temperature file of `rows` into half windows and days a release completes."""
    _, half_window, awaiting, _ = _split_days(rows, release_year)
    return half_window, awaiting


def test_1_january_after_the_last_row_has_the_evening_of_new_years_eve_and_waits_for_the_next_release() -> None:
    """The row ending 21:00 on 31 December is stamped 1 January, and the 21-09Z row of that day is the next file's."""
    half_window, awaiting = _split(
        b"2000-12-31 09:00:00,12,NCM,3.0,6,1.0,6\n2000-12-30 21:00:00,12,NCM,2.0,6,0.5,6\n"
        b"2000-12-31 21:00:00,12,NCM,4.0,6,1.5,6\n"
    )
    assert half_window.is_empty()
    assert awaiting.sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2001, 1, 1, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2001, 1, 1, tzinfo=UTC)),
    ]


def test_1_january_with_rows_after_it_is_a_half_window_for_good() -> None:
    """The file of the next year holds the 21-09Z row of 1 January, so its day half is missing for good, not awaited."""
    half_window, awaiting = _split(b"2001-01-01 09:00:00,12,NCM,3.0,6,1.0,6\n")
    assert awaiting.is_empty()
    assert half_window.sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2001, 1, 1, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2001, 1, 1, tzinfo=UTC)),
    ]


@pytest.mark.parametrize("release_year", [2012, None])
def test_1_january_of_a_year_before_the_release_or_of_no_release_year_is_a_half_window_for_good(
    release_year: int | None,
) -> None:
    """A release of 2012 or later (or one with no year) is no wait for 2011: no later release brings that day."""
    half_window, awaiting = _split(b"2010-12-31 21:00:00,12,NCM,3.0,6,1.0,6\n", release_year)
    assert awaiting.is_empty()
    assert half_window.sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2011, 1, 1, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2011, 1, 1, tzinfo=UTC)),
    ]


def test_another_day_that_ends_the_rows_is_a_half_window_for_good() -> None:
    """A station whose rows end mid-year with a day half is not completed by a release: only 1 January is awaited."""
    half_window, awaiting = _split(b"2000-06-14 21:00:00,12,NCM,3.0,6,1.0,6\n")
    assert awaiting.is_empty()
    assert half_window.sort("parameter").rows() == [
        ("max_air_temp", dt.datetime(2000, 6, 15, tzinfo=UTC)),
        ("min_air_temp", dt.datetime(2000, 6, 15, tzinfo=UTC)),
    ]


def test_nothing_left_out_splits_into_nothing() -> None:
    """No day is left out, or no row: both halves come back empty."""
    half_window, awaiting = _split(b"2000-01-01 09:00:00,24,DLY3208,5.4,4,0.3,4\n")
    assert half_window.is_empty()
    assert awaiting.is_empty()
    empty = pl.DataFrame(schema={"parameter": pl.String, "timestamp": pl.Datetime("us", "UTC")})
    assert [frame.is_empty() for frame in split_days_a_release_completes(empty, empty, empty, 2001)] == [True] * 3


_NEW_YEAR = dt.datetime(2001, 1, 1, tzinfo=UTC)


def test_1_january_of_a_24_hour_station_has_no_row_and_waits_for_the_next_release() -> None:
    """The 24 hour row ending 09:00 on 1 January is in the next year's file, the day is absent (GH-4741)."""
    days, half_window, awaiting, whole = _split_days(
        b"2000-12-30 09:00:00,24,DLY3208,2.0,6,0.5,6\n2000-12-31 09:00:00,24,DLY3208,3.0,6,1.0,6\n"
    )
    assert half_window.is_empty()
    assert awaiting.sort("parameter").rows() == [("max_air_temp", _NEW_YEAR), ("min_air_temp", _NEW_YEAR)]
    assert days.equals(whole)
    assert whole["timestamp"].max() == dt.datetime(2000, 12, 31, tzinfo=UTC)


@pytest.mark.parametrize(
    ("rows", "release_year"),
    [
        pytest.param(b"2000-06-14 09:00:00,24,DLY3208,2.0,6,0.5,6\n", 2001, id="the station's rows end mid-year"),
        pytest.param(b"2000-12-30 09:00:00,24,DLY3208,2.0,6,0.5,6\n", 2001, id="the last row is not of 31 December"),
        pytest.param(b"2000-12-31 09:00:00,24,DLY3208,3.0,6,1.0,6\n", 2012, id="a release of a later year"),
        pytest.param(b"2000-12-31 09:00:00,24,DLY3208,3.0,6,1.0,6\n", None, id="a release of no year"),
        pytest.param(
            b"2000-12-31 09:00:00,24,DLY3208,3.0,6,1.0,6\n2001-01-01 09:00:00,24,DLY3208,2.0,6,0.5,6\n",
            2001,
            id="the station has a row of 1 January",
        ),
    ],
)
def test_a_24_hour_station_that_does_not_reach_the_end_of_the_release_waits_for_nothing(
    rows: bytes, release_year: int | None
) -> None:
    """Only a station that reports up to 31 December of the release's last year is told to wait (GH-4741)."""
    _, half_window, awaiting, _ = _split_days(rows, release_year)
    assert half_window.is_empty()
    assert awaiting.is_empty()


def test_an_na_evening_row_of_an_air_temperature_is_no_day_the_next_release_completes() -> None:
    """The night row the next release brings would meet an `NA` evening: the day is left out for good, not awaited.

    `climatological_days` keeps the `NA` as the day with its text and no value, and it stays (GH-4741).
    """
    days, half_window, awaiting, whole = _split_days(
        b"2000-12-30 21:00:00,12,NCM,2.0,6,0.5,6\n2000-12-31 09:00:00,12,NCM,3.0,6,1.0,6\n"
        b"2000-12-31 21:00:00,12,NCM,NA,NA,NA,NA\n"
    )
    assert whole.filter(pl.col("timestamp") == _NEW_YEAR).height == 2
    assert days.equals(whole)
    assert half_window.is_empty()
    assert awaiting.is_empty()


def test_the_na_evening_row_of_the_grass_minimum_is_the_day_that_waits_for_the_next_release() -> None:
    """The grass minimum's day is its night row alone, and its evening row is an `NA` at every 12 hour station.

    The `NA` of the row ending 21:00 on 31 December is a day with its text and no value to `climatological_days`; the
    night row ending 09:00 on 1 January comes with the next release and is the value of that day, so the null is taken
    out of the days and the day is awaited (GH-4741).
    """
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,met_domain_name,min_grss_temp,min_grss_temp_q",
        b"2000-12-31 09:00:00,12,NCM,0.5,6\n2000-12-31 21:00:00,12,NCM,NA,NA\n",
    )
    rows = parse_window_rows(content, "ob_end_time", ["min_grss_temp"])
    grass = frozenset({"min_grss_temp"})
    whole, left_out = climatological_days(rows, grass, grass)
    assert whole.filter(pl.col("timestamp") == _NEW_YEAR)["value"].to_list() == [None]
    days, half_window, awaiting = split_days_a_release_completes(whole, left_out, rows, 2001, grass)
    assert days["timestamp"].to_list() == [dt.datetime(2000, 12, 31, tzinfo=UTC)]
    assert half_window.is_empty()
    assert awaiting.rows() == [("min_grss_temp", _NEW_YEAR)]


def test_a_column_the_station_never_measures_waits_for_nothing() -> None:
    """A column that is `NA` or blank in every row has no value the next release could bring a day of (GH-4741)."""
    _, half_window, awaiting, _ = _split_days(
        b"2000-12-30 09:00:00,24,DLY3208,2.0,6,NA,NA\n2000-12-31 09:00:00,24,DLY3208,3.0,6,NA,NA\n"
    )
    assert half_window.is_empty()
    assert awaiting.rows() == [("max_air_temp", _NEW_YEAR)]


def test_a_column_the_station_stopped_measuring_before_the_end_of_the_release_waits_for_nothing() -> None:
    """A column with values until June and `NA` on 31 December has no day the next release could bring (GH-4741)."""
    _, half_window, awaiting, _ = _split_days(
        b"2000-06-30 09:00:00,24,DLY3208,2.0,6,0.5,6\n2000-12-31 09:00:00,24,DLY3208,3.0,6,NA,NA\n"
    )
    assert half_window.is_empty()
    assert awaiting.rows() == [("max_air_temp", _NEW_YEAR)]


@pytest.mark.parametrize("release_year", [0, 1, 10000])
def test_a_release_year_that_is_no_date_awaits_nothing(release_year: int) -> None:
    """A version tag whose digits are no year of a date does not raise: nothing is awaited (GH-4741)."""
    _, half_window, awaiting, _ = _split_days(b"2000-12-31 09:00:00,24,DLY3208,3.0,6,1.0,6\n", release_year)
    assert half_window.is_empty()
    assert awaiting.is_empty()


def test_a_night_only_column_waits_for_the_night_row_of_1_january() -> None:
    """The grass minimum's day is its night row alone, so its night row on 31 December is reporting (GH-4741)."""
    content = _badc(
        b"Conventions,G,BADC-CSV,1\n",
        "ob_end_time,ob_hour_count,met_domain_name,min_grss_temp,min_grss_temp_q",
        b"2000-12-31 09:00:00,12,NCM,0.5,6\n",
    )
    rows = parse_window_rows(content, "ob_end_time", ["min_grss_temp"])
    grass = frozenset({"min_grss_temp"})
    days, left_out = climatological_days(rows, grass, grass)
    _, half_window, awaiting = split_days_a_release_completes(days, left_out, rows, 2001, grass)
    assert half_window.is_empty()
    assert awaiting.rows() == [("min_grss_temp", _NEW_YEAR)]
    _, _, without = split_days_a_release_completes(days, left_out, rows, 2001)
    assert without.is_empty()


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"<html>temporary error</html>", id="page"),
        pytest.param(b"data\nob_date,prcp_amt", id="cut-in-the-header"),
        pytest.param(b"data\nob_date,prcp_amt\n2020-01-01 00:00:00,1", id="cut-in-a-row"),
    ],
)
def test_metoffice_station_year_file_that_is_none_is_a_download_error(
    monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    """A page or a file cut short is no year without data (GH-5313)."""
    from wetterdienst.provider.metoffice.observation import api  # noqa: PLC0415
    from wetterdienst.settings import Settings  # noqa: PLC0415

    values = api.MetOfficeObservationValues.__new__(api.MetOfficeObservationValues)
    monkeypatch.setattr(api.MetOfficeObservationValues, "_download", lambda *_args, **_kwargs: content)
    with pytest.raises(DownloadError, match="station-year file is no BADC-CSV"):
        values._collect_year(  # noqa: SLF001
            "uk-daily-rain-obs",
            "202507",
            "county",
            "1",
            "slug",
            year=2020,
            config={"time_column": "ob_date", "period_count_column": None},
            columns=["prcp_amt"],
            granularity="1d",
            settings=Settings(),
            token="t",  # noqa: S106
        )
