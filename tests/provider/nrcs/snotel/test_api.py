# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the NRCS SNOTEL network, read through the AWDB REST API of the National Water and Climate Center."""

from __future__ import annotations

import datetime as dt
import json
from io import BytesIO
from typing import TYPE_CHECKING

import pytest

from wetterdienst import Options
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest, api
from wetterdienst.provider.nrcs.snotel.parser import parse_awdb_stations, parse_awdb_values
from wetterdienst.ui.limits import estimate_rows
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable

    import polars as pl

UTC = dt.UTC

# three of the 934 stations, as `/stations?stationTriplets=*:*:SNTL` writes them (read 2026-12-17)
STATIONS = [
    {
        "stationTriplet": "713:CO:SNTL",
        "stationId": "713",
        "stateCode": "CO",
        "networkCode": "SNTL",
        "name": "Red Mountain Pass",
        "elevation": 11060.0,
        "latitude": 37.89,
        "longitude": -107.71,
        "dataTimeZone": -8.0,
        "beginDate": "1979-10-01 00:00",
        "endDate": "2100-01-01 00:00",
    },
    {
        "stationTriplet": "1267:AK:SNTL",
        "stationId": "1267",
        "stateCode": "AK",
        "networkCode": "SNTL",
        "name": "Alexander Lake",
        "elevation": 150.0,
        "latitude": 61.75,
        "longitude": -150.89,
        "dataTimeZone": -9.0,
        "beginDate": "1990-10-01 00:00",
        "endDate": "2100-01-01 00:00",
    },
    {
        "stationTriplet": "1:WA:SNTL",
        "stationId": "1",
        "stateCode": "WA",
        "networkCode": "SNTL",
        "name": "A station that left",
        "elevation": None,
        "latitude": 47.0,
        "longitude": -121.0,
        "dataTimeZone": -8.0,
        "beginDate": "1985-10-01 00:00",
        "endDate": "2010-09-30 00:00",
    },
]


def _close(expected: object) -> object:
    """Compare to what the library hands over, which it rounds to four decimals once it has converted a unit."""
    return pytest.approx(expected, abs=1e-3)


def _element(code: str, values: list[dict], depth: int | None = None, duration: str = "DAILY", **extra: object) -> dict:
    """Give an element of an answer of `/data` as the API writes it."""
    info = {"elementCode": code, "ordinal": 1, "durationName": duration, "storedUnitCode": "in", **extra}
    if depth is not None:
        info["heightDepth"] = depth
    return {"stationElement": info, "values": values}


def _answer(*elements: dict, triplet: str = "713:CO:SNTL") -> bytes:
    return json.dumps([{"stationTriplet": triplet, "data": list(elements)}]).encode()


def _serve(monkeypatch: pytest.MonkeyPatch, data: Callable[[str], bytes]) -> list[str]:
    """Serve the station list and `data(url)` for each request of values; give the list of the URLs asked."""
    asked: list[str] = []

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/stations" in url:
            return File(url=url, content=BytesIO(json.dumps(STATIONS).encode()), status=200)
        asked.append(url)
        return File(url=url, content=BytesIO(data(url)), status=200)

    monkeypatch.setattr(api, "download_file", _download)
    return asked


def _values(
    parameters: list[tuple[str, str]], start: str, end: str, station: str = "713", **options: object
) -> pl.DataFrame:
    request = NrcsSnotelRequest(parameters=parameters, start=start, end=end, options=Options(**options))
    return request.filter_by_station_id(station).values().all().df


def test_nrcs_stations_are_the_triplets_ids_with_their_state_metres_and_utc_bounds() -> None:
    """The id is the number of the triplet, the elevation is in metres, the dates are UTC and 2100 is no end."""
    df = parse_awdb_stations(json.dumps(STATIONS).encode())

    assert df.get_column("station_id").to_list() == ["713", "1267", "1"]
    assert df.get_column("region").to_list() == ["CO", "AK", "WA"]
    assert df.get_column("elevation").to_list() == pytest.approx([11060 * 0.3048, 150 * 0.3048, None])
    # 1979-10-01 00:00 in standard time at UTC-8 is 08:00 UTC, and in Alaska at UTC-9 09:00 UTC: less six years, as the
    # begin of a station in the list is later than its first value for some (Spratt Creek, 778, by 4 years)
    margin = dt.timedelta(days=6 * 366)
    assert df.get_column("start_timestamp").to_list() == [
        dt.datetime(1979, 10, 1, 8, tzinfo=UTC) - margin,
        dt.datetime(1990, 10, 1, 9, tzinfo=UTC) - margin,
        dt.datetime(1985, 10, 1, 8, tzinfo=UTC) - margin,
    ]
    # a station still in service is written as ending in 2100, which is no end
    assert df.get_column("end_timestamp").to_list() == [None, None, dt.datetime(2010, 9, 30, 8, tzinfo=UTC)]


@pytest.mark.parametrize(
    ("end_date", "rows"),
    # at UTC-8 a date ends where its day begins, 08:00 UTC, and a time of day is that hour
    [("2010-09-30 00:00", 23), ("2010-09-30 10:00", 10)],
    ids=["date", "time-of-day"],
)
def test_nrcs_the_last_day_of_a_list_date_is_counted_whole(
    monkeypatch: pytest.MonkeyPatch, end_date: str, rows: int
) -> None:
    """The row estimate counts the whole day of a date of the list, and no hour past a time of day (GH-5231)."""
    station = {**STATIONS[2], "endDate": end_date}
    monkeypatch.setattr(api, "_download_stations", lambda _settings: json.dumps([station]).encode())
    request = NrcsSnotelRequest(
        parameters=[("hourly", "snowpack", "snow_depth")], start="2010-09-30T09:00Z", end="2010-10-01T07:00Z"
    ).filter_by_station_id("1")

    assert estimate_rows(request) == rows


def test_nrcs_stations_are_read_through_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """The request lists each station once for each dataset asked for."""
    _serve(monkeypatch, lambda _url: b"[]")

    df = (
        NrcsSnotelRequest(
            parameters=[("daily", "snowpack"), ("hourly", "snowpack")], start="2026-12-10", end="2026-12-11"
        )
        .all()
        .df
    )

    assert df.height == 6
    assert set(df.get_column("resolution")) == {"daily", "hourly"}


def test_nrcs_daily_values_ask_for_the_start_of_the_day_and_come_back_in_metric_units(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The URL names the triplet with a wildcard state, the elements, the dates and `periodRef=START`.

    The values are those of Red Mountain Pass on 2026-12-12 as the NWCC's report generator writes them as "Start of
    Day Values" (`/reportGenerator/view_csv/customSingleStationReport/daily/start_of_period/713:CO:SNTL...`, read
    2026-12-17): snow water equivalent 10.6 in, snow depth 40 in, air temperature maximum 14.5 °F and precipitation
    accumulation 17.70 in, which are 269.24 mm, 101.6 cm, -9.7222 °C and 449.58 mm.
    """
    answer = _answer(
        _element("SNWD", [{"date": "2026-12-12", "value": 40, "qcFlag": "V", "qaFlag": "P"}]),
        _element("WTEQ", [{"date": "2026-12-12", "value": 10.6, "qcFlag": "E", "qaFlag": "P"}]),
    )
    asked = _serve(monkeypatch, lambda _url: answer)

    df = _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")

    assert asked == [
        (
            "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data?stationTriplets=713:*:SNTL&elements=SNWD,WTEQ"
            "&duration=DAILY&beginDate=2026-12-12&endDate=2026-12-12&returnFlags=true&periodRef=START"
        )
    ]
    rows = {row["parameter"]: row for row in df.iter_rows(named=True)}
    assert rows["snow_depth"]["value"] == _close(101.6)
    assert rows["water_equivalent_snow_depth"]["value"] == _close(269.24)
    # a day is its date at midnight UTC, as for every daily stamp of the library
    assert rows["snow_depth"]["timestamp"] == dt.datetime(2026, 12, 12, tzinfo=UTC)
    # the quality control flag as the source writes it, then the quality assurance flag
    assert rows["snow_depth"]["quality_flags"] == "V,qa:P"
    assert rows["water_equivalent_snow_depth"]["quality_flags"] == "E,qa:P"


def test_nrcs_daily_temperature_and_precipitation_are_converted(monkeypatch: pytest.MonkeyPatch) -> None:
    """°F become °C, and the increment of a day is no accumulation of the water year."""
    day = "2026-12-12"
    answer = _answer(
        _element("TOBS", [{"date": day, "value": 14.7, "qcFlag": "V", "qaFlag": "P"}], durationName="DAILY"),
        _element("TMAX", [{"date": day, "value": 14.5, "qcFlag": "V", "qaFlag": "P"}]),
        _element("TMIN", [{"date": day, "value": -8.7, "qcFlag": "V", "qaFlag": "P"}]),
        _element("TAVG", [{"date": day, "value": 3.6, "qcFlag": "C", "qaFlag": "P"}]),
    )
    _serve(monkeypatch, lambda _url: answer)

    df = _values([("daily", "temperature_air")], day, day)

    values = dict(zip(df.get_column("parameter"), df.get_column("value"), strict=True))
    assert values == _close(
        {
            "temperature_air": (14.7 - 32) * 5 / 9,
            "temperature_air_max": (14.5 - 32) * 5 / 9,
            "temperature_air_min": (-8.7 - 32) * 5 / 9,
            "temperature_air_mean": (3.6 - 32) * 5 / 9,
        }
    )


def test_nrcs_precipitation_is_the_daily_increment_and_the_water_year_accumulation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`PRCP` is the precipitation of the day, `PREC` the total since 1 October: two parameters, never one."""
    day = "2026-12-12"
    answer = _answer(
        _element("PRCP", [{"date": day, "value": 0.1, "qcFlag": "V", "qaFlag": "U"}], derivedData=True),
        _element("PREC", [{"date": day, "value": 17.7, "qcFlag": "V", "qaFlag": "P"}]),
    )
    _serve(monkeypatch, lambda _url: answer)

    df = _values([("daily", "precipitation")], day, day)

    values = dict(zip(df.get_column("parameter"), df.get_column("value"), strict=True))
    assert values == _close({"precipitation_amount": 2.54, "precipitation_amount_water_year": 449.58})


def test_nrcs_hourly_values_are_in_the_station_time_zone_and_converted_to_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hours are standard time at the offset of the station (-8, in Alaska -9), no daylight saving time.

    The API is asked for the window in that time: 2026-12-16 22:00 to 2026-12-17 00:00 UTC is 14:00 to 16:00 at -8.
    """
    values = [
        {"date": "2026-12-16 14:00", "value": 10.8, "qcFlag": "V", "qaFlag": "R"},
        {"date": "2026-12-16 15:00", "value": 10.9, "qcFlag": "V", "qaFlag": "R"},
    ]
    asked = _serve(monkeypatch, lambda _url: _answer(_element("WTEQ", values, duration="HOURLY")))

    df = _values([("hourly", "snowpack")], "2026-12-16T22:00", "2026-12-17T00:00")

    assert asked == [
        (
            "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data?stationTriplets=713:*:SNTL&elements=SNWD,WTEQ"
            "&duration=HOURLY&beginDate=2026-12-16 14:00&endDate=2026-12-16 16:00&returnFlags=true".replace(" ", "%20")
        )
    ]
    assert df.get_column("timestamp").to_list() == [
        dt.datetime(2026, 12, 16, 22, tzinfo=UTC),
        dt.datetime(2026, 12, 16, 23, tzinfo=UTC),
    ]
    assert df.get_column("value").to_list() == _close([10.8 * 25.4, 10.9 * 25.4])


def test_nrcs_hourly_values_of_an_alaska_station_are_nine_hours_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Alaska Standard Time is UTC-9 all year: 10:00 of the station is 19:00 UTC."""
    values = [{"date": "2026-12-16 10:00", "value": 20.0, "qcFlag": "V", "qaFlag": "R"}]
    _serve(monkeypatch, lambda _url: _answer(_element("TOBS", values, duration="HOURLY"), triplet="1267:AK:SNTL"))

    df = _values([("hourly", "temperature_air")], "2026-12-16T00:00", "2026-12-17T00:00", station="1267")

    assert df.get_column("timestamp").to_list() == [dt.datetime(2026, 12, 16, 19, tzinfo=UTC)]
    assert df.get_column("value").to_list() == _close([(20.0 - 32) * 5 / 9])


def test_nrcs_hourly_window_is_asked_for_a_year_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window of years is several requests, each of at most a year, so none is the size of the whole."""
    asked = _serve(monkeypatch, lambda _url: b"[]")

    _values([("hourly", "snowpack")], "2020-01-01", "2022-06-30")

    begins = [url.split("beginDate=")[1].split("&")[0] for url in asked]
    ends = [url.split("endDate=")[1].split("&")[0] for url in asked]
    assert len(asked) == 3
    assert begins[0] == "2019-12-31%2016:00"
    # each stretch begins an hour after the one before ended: no hour is asked for twice or not at all
    for previous, following in zip(ends, begins[1:], strict=False):
        end = dt.datetime.strptime(previous.replace("%20", " "), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        begin = dt.datetime.strptime(following.replace("%20", " "), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        assert begin - end == dt.timedelta(hours=1)


def test_nrcs_a_long_daily_window_is_asked_for_twenty_years_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole record of a station is one request of 20 s and 3 MB, against a read timeout of 30 s: three here."""
    asked = _serve(monkeypatch, lambda _url: b"[]")

    _values([("daily", "temperature_air")], "1980-01-01T20:00", "2026-12-17T05:00")

    begins = [url.split("beginDate=")[1].split("&")[0] for url in asked]
    ends = [url.split("endDate=")[1].split("&")[0] for url in asked]
    assert begins[0] == "1980-01-01"
    assert ends[-1] == "2026-12-17"
    assert len(asked) == 3
    # each stretch begins the day after the one before ended: no day is asked for twice or not at all
    for previous, following in zip(ends, begins[1:], strict=False):
        assert dt.date.fromisoformat(following) - dt.date.fromisoformat(previous) == dt.timedelta(days=1)


def test_nrcs_a_station_without_an_offset_is_read_at_the_offset_of_nearly_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station of the list with no `dataTimeZone` has its dates and its hours read at UTC-8, both the same."""
    station = {**STATIONS[0], "dataTimeZone": None}
    answer = _answer(_element("TOBS", [{"date": "2026-12-16 10:00", "value": 20.0, "qcFlag": "V"}], duration="HOURLY"))

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        content = json.dumps([station]).encode() if "/stations" in url else answer
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    df = _values([("hourly", "temperature_air")], "2026-12-16T00:00", "2026-12-17T00:00")

    assert df.get_column("timestamp").to_list() == [dt.datetime(2026, 12, 16, 18, tzinfo=UTC)]
    stations = NrcsSnotelRequest(parameters=[("daily", "snowpack")], start="2026-12-12", end="2026-12-12").all().df
    assert stations.get_column("start_timestamp").to_list() == [
        dt.datetime(1979, 10, 1, 8, tzinfo=UTC) - dt.timedelta(days=6 * 366)
    ]


def test_nrcs_soil_temperature_is_read_by_the_depth_of_the_sensor(monkeypatch: pytest.MonkeyPatch) -> None:
    """`STO` at -2, -8 and -20 inches are the 5, 20 and 50 cm names; a depth the station lacks is not in the answer."""
    day = "2026-12-12"
    flag = {"qcFlag": "V", "qaFlag": "P"}
    answer = _answer(
        _element("STO", [{"date": day, "value": 33, **flag}], depth=-2),
        _element("STO", [{"date": day, "value": 34, **flag}], depth=-8),
        _element("STO", [{"date": day, "value": 35, **flag}], depth=-20),
    )
    asked = _serve(monkeypatch, lambda _url: answer)

    df = _values([("daily", "temperature_soil")], day, day)

    assert "elements=STO:-2,STO:-4,STO:-8,STO:-20,STO:-40" in asked[0]
    values = dict(zip(df.get_column("parameter"), df.get_column("value"), strict=True))
    assert values == _close(
        {
            "temperature_soil_0_05m": (33 - 32) * 5 / 9,
            "temperature_soil_0_2m": (34 - 32) * 5 / 9,
            "temperature_soil_0_5m": (35 - 32) * 5 / 9,
        }
    )


def test_nrcs_a_missing_value_is_a_row_without_value_and_is_null(monkeypatch: pytest.MonkeyPatch) -> None:
    """The API writes no sentinel: a value that is missing is an entry with the flag `M` and no `value`."""
    answer = _answer(
        _element(
            "TOBS",
            [
                {"date": "2025-01-01", "value": 40.0, "qcFlag": "V", "qaFlag": "A"},
                {"date": "2025-01-02", "qcFlag": "M", "qaFlag": "P", "origQcFlag": "M"},
            ],
        )
    )
    _serve(monkeypatch, lambda _url: answer)

    kept = _values([("daily", "temperature_air")], "2025-01-01", "2025-01-02")
    all_rows = _values([("daily", "temperature_air")], "2025-01-01", "2025-01-02", drop_nulls=False)

    assert kept.get_column("timestamp").to_list() == [dt.datetime(2025, 1, 1, tzinfo=UTC)]
    assert all_rows.get_column("value").to_list() == _close([(40 - 32) * 5 / 9, None])
    assert all_rows.get_column("quality_flags").to_list() == ["V,qa:A", "M,qa:P"]


def test_nrcs_the_elements_a_station_lacks_and_unknown_answers_give_no_rows() -> None:
    """An element that was not asked for, a second sensor, and an answer that is no list have no rows."""
    elements = ["SNWD"]
    other = _answer(_element("WTEQ", [{"date": "2026-12-12", "value": 1.0}]))
    second_sensor = json.dumps(
        [{"data": [{"stationElement": {"elementCode": "SNWD", "ordinal": 2}, "values": [{"date": "2026-12-12"}]}]}]
    ).encode()

    for content in (other, second_sensor, b"{}", b"not json", b"[]"):
        assert parse_awdb_values(content, elements, hourly=False, shift=dt.timedelta()).is_empty()


@pytest.mark.parametrize(
    ("age", "expiry"),
    [
        (dt.timedelta(hours=1), CacheExpiry.FIVE_MINUTES),
        (dt.timedelta(days=10), CacheExpiry.ONE_HOUR),
        (dt.timedelta(days=400), CacheExpiry.TWELVE_HOURS),
    ],
)
def test_nrcs_the_newer_the_window_the_shorter_it_is_kept(
    monkeypatch: pytest.MonkeyPatch, age: dt.timedelta, expiry: CacheExpiry
) -> None:
    """The NWCC fills the last days and revises the weeks after, so no answer is kept for good.

    Its words are "subject to revision regardless of indicated Quality Assurance level".
    """
    now = dt.datetime(2026, 12, 17, 12, tzinfo=UTC)
    monkeypatch.setattr(api, "_now", lambda: now)

    assert api._expiry(now - age) is expiry  # noqa: SLF001


def test_nrcs_a_failed_download_of_values_is_raised_and_not_read_as_no_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 5xx of the values is an outage, which swallowed would read as a station without values."""
    from fsspec.exceptions import FSTimeoutError  # noqa: PLC0415

    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/stations" in url:
            return File(url=url, content=BytesIO(json.dumps(STATIONS).encode()), status=200)
        return File(url=url, content=FSTimeoutError(), status=408)

    monkeypatch.setattr(api, "download_file", _download)

    with pytest.raises(DownloadError):
        _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")


@pytest.mark.parametrize("body", [b"<html>Service unavailable</html>", b"{}", b"", b"\xff\xfe"])
def test_nrcs_a_page_that_is_no_list_is_an_outage_and_its_cached_copy_is_dropped(
    monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    """An outage page answered with a 200 is no network without stations, nor a station without values.

    Read as one, the station list would be kept for twelve hours as empty. A real `[]` stays no data (an unknown
    station, a window without values).
    """
    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    dropped: list[str] = []
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_args, **_kwargs: dropped.append(url))
    monkeypatch.setattr(
        api, "download_file", lambda **kwargs: File(url=str(kwargs["url"]), content=BytesIO(body), status=200)
    )

    with pytest.raises(DownloadError):
        NrcsSnotelRequest(parameters=[("daily", "snowpack")], start="2026-12-12", end="2026-12-12").all()
    assert len(dropped) == 1
    assert "/stations?" in dropped[0]


def test_nrcs_a_page_that_is_no_list_of_values_is_an_outage_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same of the values of a station, which would read as a station without values."""
    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    dropped: list[str] = []
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_args, **_kwargs: dropped.append(url))
    _serve(monkeypatch, lambda _url: b"<html>Service unavailable</html>")

    with pytest.raises(DownloadError):
        _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")
    assert len(dropped) == 1
    assert "/data?" in dropped[0]


def test_nrcs_an_error_the_api_reports_for_an_element_is_an_outage_and_no_empty_element(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The OpenAPI document gives an entry an `error` that is "only included when there is an error", in a 200."""
    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    dropped: list[str] = []
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_args, **_kwargs: dropped.append(url))
    failing = json.dumps(
        [{"stationTriplet": "713:CO:SNTL", "data": [{"stationElement": {"elementCode": "WTEQ"}, "error": "no way"}]}]
    ).encode()
    _serve(monkeypatch, lambda _url: failing)

    with pytest.raises(DownloadError, match="no way"):
        _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")
    assert len(dropped) == 1


def test_nrcs_the_running_total_of_the_water_year_ends_at_its_stamp() -> None:
    """`PREC` is the total up to the reading at the stamp, so it is `end` where the increment of the day is `start`."""
    daily = NrcsSnotelRequest.metadata["daily"]["precipitation"]
    hourly = NrcsSnotelRequest.metadata["hourly"]["precipitation"]

    assert {p.name: p.effective_timestamp_position for p in daily.parameters} == {
        "precipitation_amount": "start",
        "precipitation_amount_water_year": "end",
    }
    assert [p.effective_timestamp_position for p in hourly.parameters] == ["end"]


def test_nrcs_a_station_without_an_entry_is_no_data_and_no_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown station and a window without values are `[]` with a 200, which is an answer."""
    _serve(monkeypatch, lambda _url: b"[]")

    assert _values([("daily", "snowpack")], "2026-12-12", "2026-12-12").is_empty()


def test_nrcs_a_window_before_the_begin_of_the_list_is_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """The begin of a station in the list is no first value (Spratt Creek, 778: WTEQ from 1979, listed from 1983).

    The list start of the station is its begin less six years, so a window of 1981 reaches it, by name and by id.
    """
    station = {**STATIONS[0], "stationId": "778", "beginDate": "1983-10-01 00:00"}
    answer = _answer(_element("WTEQ", [{"date": "1981-03-01", "value": 20.0, "qcFlag": "V"}]))

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        content = json.dumps([station]).encode() if "/stations" in url else answer
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    df = _values([("daily", "snowpack")], "1981-03-01", "1981-03-04", station="778")

    assert df.get_column("timestamp").to_list() == [dt.datetime(1981, 3, 1, tzinfo=UTC)]


def test_nrcs_a_404_of_the_values_is_an_outage_and_no_station_without_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """The API answers an unknown station and an empty window with a 200 and `[]`, so a 404 is a moved path."""
    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/stations" in url:
            return File(url=url, content=BytesIO(json.dumps(STATIONS).encode()), status=200)
        return File(url=url, content=FileNotFoundError(), status=404)

    monkeypatch.setattr(api, "download_file", _download)

    with pytest.raises(DownloadError):
        _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")


def test_nrcs_a_window_before_every_station_reads_none_of_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """The list start less six years bounds what a walk of the stations reads: nothing for a window before them all."""
    asked = _serve(monkeypatch, lambda _url: b"[]")

    df = (
        NrcsSnotelRequest(parameters=[("daily", "snowpack")], start="1930-01-01", end="1930-01-05")
        .all()
        .values()
        .all()
        .df
    )

    assert df.is_empty()
    assert asked == []


@pytest.mark.remote
def test_nrcs_red_mountain_pass_has_snow_on_a_day_in_the_report_generator() -> None:
    """Red Mountain Pass on 2026-12-12 (the NWCC report, "Start of Day"): 10.6 in of water equivalent, 40 in of snow."""
    df = _values([("daily", "snowpack")], "2026-12-12", "2026-12-12")

    values = dict(zip(df.get_column("parameter"), df.get_column("value"), strict=True))
    assert values["water_equivalent_snow_depth"] == pytest.approx(269.24, abs=15)
    assert values["snow_depth"] == pytest.approx(101.6, abs=10)
