# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the HungaroMet network, read from the files of its Meteorological Data Repository.

The files are the real excerpts of ``files/`` (read 2026-12-21), served by ``fixtures.py``; the numbers expected below
are the ones written in them, read off the lines by hand.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import logging
import zipfile

import polars as pl
import pytest

from tests.provider.hungaromet.observation import fixtures
from wetterdienst import Options, Settings
from wetterdienst.exceptions import DownloadError, StationListingIncompleteError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest, api, parser
from wetterdienst.provider.hungaromet.observation.parser import UnreadableArchiveError, parse_stations, parse_values
from wetterdienst.util.network import File
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

UTC = dt.UTC


def _request(
    parameters: list[tuple[str, ...]], start: str, end: str, **options: object
) -> HungaroMetObservationRequest:
    return HungaroMetObservationRequest(
        parameters=parameters, start=start, end=end, settings=Settings(cache_disable=True), options=Options(**options)
    )


def _values(parameters: list[tuple[str, ...]], start: str, end: str, station: str, **options: object) -> pl.DataFrame:
    request = _request(parameters, start, end, **options)
    return request.filter_by_station_id(station).values().all().df


def _series(df: pl.DataFrame, parameter: str) -> list[tuple[str, float | None]]:
    """Give the stamps (as the text of their instant, to the minute) and values of one parameter."""
    rows = df.filter(pl.col("parameter") == parameter).sort("timestamp")
    return [(stamp.strftime("%Y-%m-%d %H:%M"), value) for stamp, value in rows.select("timestamp", "value").rows()]


@pytest.fixture(autouse=True)
def served(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Serve the repository from the fixtures and give the list of the archives asked for."""
    return fixtures.serve(monkeypatch)


def test_the_stations_of_a_list_are_one_row_each_with_the_period_of_all_their_rows() -> None:
    """The list has a row for each period a station was in one place: the start is the first, the end the last.

    The list ends a station in service on the day it was written (2026-12-21), which is no end and is null.
    """
    df = parse_stations(fixtures.AUTO_LIST.encode())

    assert df.get_column("station_id").to_list() == ["13704", "13711", "23201", "36100", "44625", "56300"]
    rows = {row["station_id"]: row for row in df.iter_rows(named=True)}
    assert rows["13704"]["start_timestamp"] == dt.datetime(1995, 4, 22, tzinfo=UTC)
    assert rows["13704"]["end_timestamp"] is None
    assert rows["44625"]["end_timestamp"] == dt.datetime(2024, 10, 17, tzinfo=UTC)
    assert rows["56300"]["end_timestamp"] == dt.datetime(2020, 7, 30, tzinfo=UTC)
    assert rows["13711"]["name"] == "Fertőrákos"
    assert rows["44625"]["region"] == "Budapest XVIII."
    assert rows["13711"]["latitude"] == 47.7147
    assert rows["13711"]["longitude"] == 16.6658
    assert rows["13711"]["elevation"] == 116.8


def test_a_rain_station_with_a_row_for_each_period_is_one_station() -> None:
    """13601 has two rows (1935 to 1951, 1954 to 2007) and 13710 two with an overlap of four months (2018)."""
    df = parse_stations(fixtures.RAIN_LIST.encode())

    rows = {row["station_id"]: row for row in df.iter_rows(named=True)}
    assert list(rows) == ["13600", "13601", "13710"]
    assert rows["13601"]["start_timestamp"] == dt.datetime(1935, 1, 1, tzinfo=UTC)
    assert rows["13601"]["end_timestamp"] == dt.datetime(2007, 12, 31, tzinfo=UTC)
    assert rows["13710"]["start_timestamp"] == dt.datetime(2001, 1, 1, tzinfo=UTC)
    assert rows["13710"]["end_timestamp"] is None


@pytest.mark.parametrize("content", [b"", b"no list at all", b"StationNumber;StartDate\r\n"])
def test_a_station_list_that_is_none_has_no_stations(content: bytes) -> None:
    """An empty answer, a page of text and a list without a row are no stations, and no error."""
    assert parse_stations(content).is_empty()


def test_the_station_list_in_latin_2_is_read() -> None:
    """The oldest files of the repository are not UTF-8: a name with a letter outside ASCII is still read."""
    content = fixtures.AUTO_LIST.encode("iso-8859-2")

    assert "Fertőrákos" in parse_stations(content).get_column("name").to_list()


def test_the_listing_takes_the_archives_of_stations_and_nothing_else() -> None:
    """A directory holds a PDF, a tar of 1.1 GB and two archives named for a date: none is a station's."""
    settings = Settings(cache_disable=True)
    product = api._PRODUCTS[("10_minutes", "data")]  # noqa: SLF001

    recent = api.list_archives(product, Period.RECENT, settings)
    assert sorted(recent) == ["13704", "13711", "23201", "36100", "44625"]
    hourly = api.list_archives(api._PRODUCTS[("hourly", "data")], Period.HISTORICAL, settings)  # noqa: SLF001
    assert not any(archive.url.endswith(".tar") for archives in hourly.values() for archive in archives)
    assert sorted(hourly) == ["13704", "13711", "23201", "36100", "44625", "56300"]


def test_the_historical_archives_of_a_station_are_in_the_order_of_their_first_day() -> None:
    """A station with a long record has several archives, each named for the days (a month in the monthly ones)."""
    daily = api.list_archives(api._PRODUCTS[("daily", "data")], Period.HISTORICAL, Settings(cache_disable=True))  # noqa: SLF001

    first, second = daily["13704"]
    assert first.first == dt.datetime(2002, 1, 1, tzinfo=UTC)
    assert first.last == dt.datetime(2004, 3, 17, 23, 59, 59, 999999, tzinfo=UTC)
    assert second.first == dt.datetime(2005, 7, 27, tzinfo=UTC)
    monthly = api.list_archives(api._PRODUCTS[("monthly", "data")], Period.HISTORICAL, Settings(cache_disable=True))  # noqa: SLF001
    # a month ends at the last instant of it
    assert monthly["13704"][0].last == dt.datetime(2004, 3, 31, 23, 59, 59, 999999, tzinfo=UTC)
    assert monthly["13704"][1].first == dt.datetime(2005, 7, 1, tzinfo=UTC)


def test_the_stations_of_a_request_are_those_of_the_list_with_an_archive_in_the_periods_it_reads() -> None:
    """A window of this week reads `recent` and `now`, whose directories also list a closed station's stale archive."""
    request = _request([("10_minutes", "data")], "2026-12-20", "2026-12-21")

    assert request.periods == {Period.RECENT, Period.NOW}
    assert request.all().df.get_column("station_id").sort().to_list() == ["13704", "13711", "23201", "36100", "44625"]


def test_a_window_of_the_past_reads_the_historical_archives_only() -> None:
    """Station 56300, closed in 2020, has a historical archive and no other."""
    request = _request([("10_minutes", "data")], "2010-06-01", "2010-06-02")

    assert request.periods == {Period.HISTORICAL}
    assert request.all().df.get_column("station_id").sort().to_list() == [
        "13704",
        "13711",
        "23201",
        "36100",
        "44625",
        "56300",
    ]


def test_the_wind_stations_are_those_of_their_own_list() -> None:
    """36100 is in the list of the automatic stations too; 26327 and 26420 only in the wind list."""
    df = _request([("10_minutes", "wind")], "2026-12-20", "2026-12-21").all().df

    assert df.get_column("station_id").sort().to_list() == ["26327", "26420", "36100"]
    assert df.filter(pl.col("station_id") == "26420").get_column("name").to_list() == ["Balatonszemes platform"]
    assert set(df.get_column("dataset").to_list()) == {"wind"}


def test_the_start_of_a_station_is_no_earlier_than_the_first_archive_and_a_monthly_one_is_a_month() -> None:
    """13601 opened in 1935 and no archive begins before 2002; 13711 opened 2003-11-07, its first month is 2003-11."""
    rain = _request([("daily", "rain")], "2008-01-01", "2008-01-03").all().df
    monthly = _request([("monthly", "data")], "2008-01-01", "2008-01-03").all().df

    assert rain.filter(pl.col("station_id") == "13601").get_column("start_timestamp").to_list() == [
        dt.datetime(2002, 1, 1, tzinfo=UTC)
    ]
    assert monthly.filter(pl.col("station_id") == "13711").get_column("start_timestamp").to_list() == [
        dt.datetime(2003, 11, 1, tzinfo=UTC)
    ]


def test_a_rain_gauge_the_rain_list_lacks_is_a_station_of_the_automatic_list() -> None:
    """The directory has archives of 23201 and 56300, which the list of the rain stations has no row for."""
    df = _request([("daily", "rain")], "2008-01-01", "2008-01-03").all().df

    rows = {row["station_id"]: row for row in df.iter_rows(named=True)}
    assert sorted(rows) == ["13600", "13601", "13710", "23201", "56300"]
    assert rows["23201"]["name"] == "Mosonmagyaróvár"
    # the dates of the automatic station are not those of its rain gauge (23201 reads 2008 to 2018, 56300 ends in 2004)
    assert rows["23201"]["start_timestamp"] is None
    assert rows["23201"]["end_timestamp"] is None
    assert rows["56300"]["end_timestamp"] is None
    assert rows["13600"]["start_timestamp"] is not None
    assert set(df.get_column("resolution").to_list()) == {"daily"}


def test_a_directory_without_an_archive_is_an_outage_not_a_network_without_stations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The directories hold hundreds of archives: none listed is the repository having changed."""
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [])

    with pytest.raises(DownloadError, match="HABP_10M"):
        _request([("10_minutes", "data")], "2026-12-20", "2026-12-21").all()


@pytest.mark.parametrize(
    ("now", "start", "end", "periods"),
    [
        # historical ends with the last year, `recent` begins on 1 January, `now` on the start of yesterday
        ("2026-12-21T12:00", "2025-12-31", "2026-01-02", {Period.HISTORICAL, Period.RECENT}),
        ("2026-12-21T12:00", "2024-01-01", "2024-02-01", {Period.HISTORICAL}),
        ("2026-12-21T12:00", "2026-06-01", "2026-06-02", {Period.RECENT}),
        ("2026-12-21T12:00", "2026-12-20", "2026-12-21", {Period.RECENT, Period.NOW}),
        ("2026-12-21T12:00", "2026-12-19", "2026-12-19T23:00", {Period.RECENT}),
        # until the end of March `recent` is read for the year before as well: its historical archive may not be there
        ("2027-02-01T12:00", "2026-12-30", "2026-12-31", {Period.HISTORICAL, Period.RECENT}),
        ("2027-05-01T12:00", "2026-12-30", "2026-12-31", {Period.HISTORICAL}),
    ],
)
def test_the_periods_of_a_window(
    monkeypatch: pytest.MonkeyPatch, now: str, start: str, end: str, periods: set[Period]
) -> None:
    """The release a window falls in is the one of the date it is read on."""
    monkeypatch.setattr(api, "_utc_now", lambda: dt.datetime.fromisoformat(now).replace(tzinfo=UTC))

    assert _request([("daily", "data")], start, end).periods & {Period.HISTORICAL, Period.RECENT} == periods & {
        Period.HISTORICAL,
        Period.RECENT,
    }
    # `daily` has no `now`; the hourly one has
    hourly = _request([("hourly", "data")], start, end).periods
    assert hourly == periods


def test_daily_values_are_what_the_file_writes(served: list[str]) -> None:
    """13711, 2026-12-01 to 05: the numbers of the lines of the file (`rau` 0.0, 0.0, 0.4, 0.2, 0.0, `t` -2.5 ...)."""
    df = _values(
        [("daily", "data", "precipitation_amount"), ("daily", "data", "temperature_air_mean")],
        "2026-12-01",
        "2026-12-05",
        "13711",
    )

    days = [f"2026-12-0{day} 00:00" for day in range(1, 6)]
    assert _series(df, "precipitation_amount") == list(zip(days, [0.0, 0.0, 0.4, 0.2, 0.0], strict=True))
    assert _series(df, "temperature_air_mean") == list(zip(days, [-2.5, -6.9, -5.2, -1.4, -1.3], strict=True))
    assert served == ["daily/recent/HABP_1D_13711_akt.zip"]
    assert set(df.get_column("quality_flags").to_list()) == {None}


def test_the_window_of_a_day_is_cut_to_it() -> None:
    """The archive holds 5 days, the window asks for 2: the days before and after are not returned."""
    df = _values([("daily", "data", "temperature_air_mean")], "2026-12-03", "2026-12-04", "13711")

    assert _series(df, "temperature_air_mean") == [("2026-12-03 00:00", -5.2), ("2026-12-04 00:00", -1.4)]


def test_daily_extremes_and_gusts_and_the_soil_are_named_for_what_they_are() -> None:
    """Each column of a day is read as the parameter it is: the extremes, the means, the sums."""
    df = _values([("daily", "data")], "2026-12-01", "2026-12-01", "13711")

    got = dict(df.select("parameter", "value").rows())
    assert got == {
        "precipitation_amount": 0.0,
        "temperature_air_mean": -2.5,
        "temperature_air_min": -4.3,
        "temperature_air_max": 0.0,
        "pressure_air_site_mean": 1021.9,
        "pressure_air_sea_level_mean": 1037.3,
        "humidity_relative_mean": 72.0,
        "wind_speed_mean": 5.4,
        "wind_gust_max": 12.5,
        "wind_direction_gust_max": 127.0,
        "evaporation_amount_potential": 0.9,
        "temperature_soil_mean_0_1m": 2.3,
        "temperature_soil_mean_0_2m": 3.0,
        "temperature_soil_mean_0_5m": 5.6,
    }


def test_ten_minute_values_of_two_releases_are_one_series_where_they_overlap() -> None:
    """`recent` ends 2026-12-20 23:50 and `now` begins at 23:00: the six rows of the hour 23:00 to 23:50 are in both.

    Both are the same readings (`t` 10.7, 10.4, 10.7, 10.1, 11.0, 11.6), so the series has each stamp once.
    """
    df = _values([("10_minutes", "data", "temperature_air")], "2026-12-20 23:00", "2026-12-21 00:30", "13711")

    assert _series(df, "temperature_air") == [
        ("2026-12-20 23:00", 10.7),
        ("2026-12-20 23:10", 10.4),
        ("2026-12-20 23:20", 10.7),
        ("2026-12-20 23:30", 10.1),
        ("2026-12-20 23:40", 11.0),
        ("2026-12-20 23:50", 11.6),
        ("2026-12-21 00:00", 11.9),
        ("2026-12-21 00:10", 12.2),
        ("2026-12-21 00:20", 12.3),
        ("2026-12-21 00:30", 12.1),
    ]


@pytest.mark.parametrize(
    ("start", "end", "periods"),
    [
        # `recent` ends with yesterday: a window of today is in `now` alone
        ("2026-12-21", "2026-12-21T11:00", {Period.NOW}),
        ("2026-12-20T23:00", "2026-12-21T11:00", {Period.RECENT, Period.NOW}),
        # a window in the future reaches no release
        ("2030-01-01", "2030-01-02", set()),
    ],
)
def test_a_window_of_today_is_in_the_now_release_and_one_of_the_future_in_none(
    monkeypatch: pytest.MonkeyPatch, start: str, end: str, periods: set[Period]
) -> None:
    """The year-long archive of `recent` is not downloaded for a window that begins after its last day (10 minutes)."""
    monkeypatch.setattr(api, "_utc_now", lambda: dt.datetime(2026, 12, 21, 12, tzinfo=UTC))

    assert _request([("10_minutes", "data")], start, end).periods == periods


def test_a_window_of_today_lists_the_stations_of_every_dataset_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """`daily` has no `now`: a request of 10-minute and daily data for today still lists the daily stations."""
    monkeypatch.setattr(api, "_utc_now", lambda: dt.datetime(2026, 12, 21, 12, tzinfo=UTC))
    request = _request([("10_minutes", "data"), ("daily", "data"), ("daily", "rain")], "2026-12-21", "2026-12-21T11:00")

    df = request.all().df

    assert set(df.filter(pl.col("dataset") == "rain").get_column("station_id")) >= {"13600", "13710"}
    assert set(df.get_column("resolution")) == {"10_minutes", "daily"}
    assert "13711" in set(df.filter(pl.col("resolution") == "daily").get_column("station_id"))


def test_a_window_in_the_future_reads_no_archive(served: list[str]) -> None:
    """No release reaches it: the stations are listed (from the newest release) and no archive is downloaded."""
    df = _values([("10_minutes", "data", "temperature_air")], "2030-01-01", "2030-01-02", "13711")

    assert df.is_empty()
    assert served == []


def test_a_station_only_an_empty_directory_lists_is_a_listing_gap_and_not_an_unknown_station(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """56300 has a historical archive only: with that directory empty it may be missing, which is not a typo."""
    listed = api.list_remote_files_fsspec

    def listing(url: str, *args: object, **kwargs: object) -> list[str]:
        return [] if "/historical/" in url else listed(url, *args, **kwargs)

    monkeypatch.setattr(api, "list_remote_files_fsspec", listing)

    with pytest.raises(StationListingIncompleteError):
        _request([("daily", "data", "temperature_air_mean")], "2010-01-01", "2026-12-05").interpolate_by_station_id(
            "56300"
        )


def test_a_column_that_ends_the_header_is_read_with_its_crlf() -> None:
    """The header of a CRLF file ends with the name of its last column and a CR, which polars does not give back."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("x.csv", b"##Meta\r\n\r\nStationNumber;Time;  t\r\n  13711;20261201;1.0\r\n")

    df = parse_values(buffer.getvalue(), ["t"], resolution="daily")

    assert df.get_column("value").to_list() == ["1.0"]


def test_a_zip_damaged_at_any_bit_of_its_end_is_unreadable_or_read_and_never_a_raw_error() -> None:
    """A body flipped in its end record (the offsets of the central directory) raises `UnreadableArchiveError` only."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("x.csv", b"StationNumber;Time;t;Q_t\r\n  13711;20261201;1.0;\r\n")
    data = buffer.getvalue()
    for position in range(len(data) - 22, len(data)):
        for bit in range(8):
            damaged = bytearray(data)
            damaged[position] ^= 1 << bit
            with contextlib.suppress(UnreadableArchiveError):
                parse_values(bytes(damaged), ["t"], resolution="daily")


def test_the_weather_code_is_read_as_it_is_written_and_minus_999_is_none() -> None:
    """`we` is HungaroMet's own code, above 99 too, and -999 is none: rows made up for it (GH-4954)."""
    body = _csv_zip(
        [
            "        36100;202608010000;  1;    ",
            "        36100;202608010100;104;    ",
            "        36100;202608010200;-999;    ",
        ],
        header="StationNumber;        Time; we;Q_we",
    )

    df = parse_values(body, ["we"], resolution="hourly")

    assert df.select("value", "quality_flags").rows() == [("1", None), ("104", None), (None, "raw:-999")]


def _csv_zip(rows: list[str], header: str = "StationNumber;Time;t;Q_t") -> bytes:
    """Give the zip of a CSV of the repository with the rows, as it writes them (CRLF)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("x.csv", "##Meta\r\n\r\n" + "\r\n".join([header, *rows]) + "\r\n")
    return buffer.getvalue()


def _serving_over(monkeypatch: pytest.MonkeyPatch, archives: dict[str, bytes]) -> None:
    """Serve the archives named (by the path under the repository) beside the fixtures."""
    served = api.download_file

    def download(**kwargs: object) -> object:
        path = str(kwargs["url"]).removeprefix(f"{fixtures.BASE}/")
        if path in archives:
            return File(url=str(kwargs["url"]), content=io.BytesIO(archives[path]), status=200)
        return served(**kwargs)

    monkeypatch.setattr(api, "download_file", download)


def test_the_recent_archive_of_a_closed_station_is_read_for_the_days_its_historical_one_lacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """44625's last historical archive ends 2024-10-17; its recent one holds 2025-01-07 to 09 (the real case)."""
    rows = [f"   44625;2025010{day};{day * 1.5};" for day in (7, 8, 9)]
    last = ["   44625;20241017;9.0;"]
    _serving_over(
        monkeypatch,
        {
            "daily/recent/HABP_1D_44625_akt.zip": _csv_zip(rows),
            "daily/historical/HABP_1D_44625_20100407_20241017_hist.zip": _csv_zip(last),
        },
    )

    df = _values([("daily", "data", "temperature_air_mean")], "2025-01-01", "2025-01-31", "44625")

    assert _series(df, "temperature_air_mean") == [
        ("2025-01-07 00:00", 10.5),
        ("2025-01-08 00:00", 12.0),
        ("2025-01-09 00:00", 13.5),
    ]


def test_a_window_that_the_historical_archive_covers_does_not_read_the_recent_one(served: list[str]) -> None:
    """13704's historical archives end 2025-12-31: a window before that reads no recent archive."""
    _values([("daily", "data", "temperature_air_mean")], "2005-07-28", "2005-07-30", "13704")

    assert served == ["daily/historical/HABP_1D_13704_20050727_20251231_hist.zip"]


def test_the_series_is_judged_with_rows_beside_the_window_and_cut_to_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run of one value that crosses the start of the window is flagged as it is for the whole record (`stuck`)."""
    rows = [
        f"   13711;{day:%Y%m%d%H}00;10.3;"
        for day in (dt.datetime(2026, 6, 10, tzinfo=UTC) + dt.timedelta(hours=h) for h in range(200))
    ]
    _serving_over(monkeypatch, {"hourly/recent/HABP_1H_13711_akt.zip": _csv_zip(rows)})

    whole = _values([("hourly", "data", "temperature_air")], "2026-06-10", "2026-06-18", "13711")
    inside = _values([("hourly", "data", "temperature_air")], "2026-06-12", "2026-06-12 10:00", "13711")

    assert inside.height == 11
    stamps = set(inside.get_column("timestamp").to_list())
    expected = whole.filter(pl.col("timestamp").is_in(stamps)).sort("timestamp").get_column("quality_flags").to_list()
    assert inside.sort("timestamp").get_column("quality_flags").to_list() == expected
    assert all("suspect:stuck" in flags for flags in expected)


def test_a_calm_is_a_direction_of_0_beside_a_speed_of_0_and_north_beside_a_wind_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """56300 on 2003-11-15 has `fxd` 0 beside `fx` 0.0 (a calm), and `fxd` 0 beside 7.5 is north."""
    rows = ["   13711;20261201;0.0;;0", "   13711;20261202;7.5;;0", "   13711;20261203;-999;;0"]
    header = "StationNumber;Time;fx;Q_fx;fxd"
    _serving_over(monkeypatch, {"daily/recent/HABP_1D_13711_akt.zip": _csv_zip(rows, header)})

    df = _values(
        [("daily", "data", "wind_direction_gust_max")], "2026-12-01", "2026-12-03", "13711", drop_nulls=False
    ).sort("timestamp")

    assert df.get_column("value").to_list() == [None, 0.0, 0.0]
    flags = df.get_column("quality_flags").to_list()
    assert flags[0].endswith("raw:0")
    assert "raw" not in (flags[1] or "")
    assert "raw" not in (flags[2] or "")


def test_the_hourly_directions_are_a_calm_beside_the_synoptic_speed_of_0(monkeypatch: pytest.MonkeyPatch) -> None:
    """56300 writes `fd` 0 in 108 hours and 104 of them have `fs` 0.0: a calm; beside a wind a 0 stays."""
    rows = [
        "   13711;202001011200;0.0;;0;;0",
        "   13711;202001011300;2.0;;0;;0",
    ]
    header = "StationNumber;Time;fs;Q_fs;fsd;Q_fsd;fd"
    _serving_over(monkeypatch, {"hourly/historical/HABP_1H_13711_20031107_20251231_hist.zip": _csv_zip(rows, header)})

    df = _values(
        [("hourly", "data", "wind_direction"), ("hourly", "data", "wind_direction_mean_last_10min")],
        "2020-01-01",
        "2020-01-02",
        "13711",
        drop_nulls=False,
    )

    for parameter in ("wind_direction", "wind_direction_mean_last_10min"):
        assert dict(_series(df, parameter)) == {"2020-01-01 12:00": None, "2020-01-01 13:00": 0.0}


def test_a_station_list_without_a_column_it_needs_has_no_station() -> None:
    """A list that has changed its header answers no station, as a page does (an outage to `_load_stations`)."""
    renamed = fixtures.AUTO_LIST.replace("Latitude", "Lat")

    assert parse_stations(renamed.encode()).is_empty()


def test_an_archive_that_holds_no_day_of_the_window_is_not_read(served: list[str]) -> None:
    """13704's first daily archive ends 2004-03-17: a window of 2005 reads the second one only, margin or not."""
    df = _values([("daily", "data", "temperature_air_mean")], "2005-03-01", "2005-07-30", "13704")

    assert not df.is_empty()
    assert served == ["daily/historical/HABP_1D_13704_20050727_20251231_hist.zip"]


def test_a_run_of_snow_depth_that_starts_before_the_window_is_judged_as_in_the_whole_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """90 days of a snow depth of 12 cm are `stuck`, and so is a window in the middle of them."""
    days = [dt.date(2009, 1, 1) + dt.timedelta(days=n) for n in range(120)]
    rows = [f"   13600;{day:%Y%m%d};0.0;;12" for day in days]
    header = "StationNumber;Time;r;Q_r;rh"
    _serving_over(
        monkeypatch, {"daily_rain/historical/HABP_1RD_13600_20080101_20251231_hist.zip": _csv_zip(rows, header)}
    )

    inside = _values([("daily", "rain", "snow_depth")], "2009-02-20", "2009-02-25", "13600")

    assert inside.height == 6
    assert all("suspect:stuck" in flags for flags in inside.get_column("quality_flags").to_list())


def test_an_archive_that_unpacks_to_more_than_any_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CSV that unpacks to more than the bound is an unreadable archive."""
    monkeypatch.setattr(parser, "_MAX_UNPACKED", 1024)
    body = _csv_zip(["   13711;20261201;1.0;"] + ["   13711;20261202;2.0;"] * 200)

    with pytest.raises(UnreadableArchiveError):
        parse_values(body, ["t"], resolution="daily")


def _long_archive() -> bytes:
    """Give 3,000 days of a station (2018-01-01 on) in rows that are not in order, as a zip of one CSV."""
    days = [dt.date(2018, 1, 1) + dt.timedelta(days=n) for n in range(3000)]
    rows = [f"   13711;{day:%Y%m%d};{n % 40 / 2:.1f};;{n % 7}" for n, day in enumerate(days)]
    rows[100], rows[2000] = rows[2000], rows[100]
    return _csv_zip(rows, "StationNumber;Time;t;Q_t;u")


def _handed_to_the_reader(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the sizes of the bytes the parser hands to polars."""
    sizes: list[int] = []
    read_csv = parser.pl.read_csv

    def spy(content: bytes, *args: object, **kwargs: object) -> pl.DataFrame:
        sizes.append(len(content))
        return read_csv(content, *args, **kwargs)

    monkeypatch.setattr(parser.pl, "read_csv", spy)
    return sizes


def test_the_row_of_the_window_is_found_wherever_it_is_in_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """One day of 3,000 is one row, in blocks, wherever it is in the file (the file is not taken to be in order)."""
    monkeypatch.setattr(parser, "_CHUNK_BYTES", 4_000)
    monkeypatch.setattr(parser, "_BLOCK_BYTES", 4_000)
    window = dt.datetime(2023, 6, 24, tzinfo=UTC)  # day 2000, which the archive has in the place of day 100

    df = parse_values(_long_archive(), ["t"], resolution="daily", start=window, end=window)

    assert df.get_column("timestamp").to_list() == [window]


def test_a_whole_record_is_read_in_blocks_and_is_the_same_as_in_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """With blocks of a few kilobytes the reader is handed none larger, and the rows are those of one block."""
    whole = parse_values(_long_archive(), ["t", "u"], resolution="daily")
    sizes = _handed_to_the_reader(monkeypatch)
    monkeypatch.setattr(parser, "_CHUNK_BYTES", 4_000)
    monkeypatch.setattr(parser, "_BLOCK_BYTES", 4_000)

    blocks = parse_values(_long_archive(), ["t", "u"], resolution="daily")

    assert len(sizes) > 15
    assert max(sizes) < 8_200  # a block is cut at the first line end after 4,000 bytes and one chunk of 4,000 more
    assert whole.height == blocks.height == 6000
    assert whole.sort("parameter", "timestamp").equals(blocks.sort("parameter", "timestamp"))


def test_an_archive_without_a_row_of_the_window_is_empty_and_without_a_time_header_unreadable() -> None:
    """A window that holds no row is no error; a CSV with no `Time` in its header is no file of the repository."""
    body = _long_archive()
    window = {"start": dt.datetime(1999, 1, 1, tzinfo=UTC), "end": dt.datetime(1999, 1, 2, tzinfo=UTC)}

    assert parse_values(body, ["t"], resolution="daily", **window).is_empty()
    with pytest.raises(UnreadableArchiveError):
        parse_values(_csv_zip(["   13711;20261201;1.0;"], "StationNumber;Day;t;Q_t"), ["t"], resolution="daily")


def test_a_window_at_the_edge_of_the_calendar_is_widened_to_no_bound() -> None:
    """The margin beside a window that ends in year 9999 or begins in year 1 is no overflow but no bound."""
    widen = api._widen  # noqa: SLF001
    one_year = dt.timedelta(days=400)

    assert widen(dt.datetime(9999, 12, 30, tzinfo=UTC), one_year) is None
    assert widen(dt.datetime(1, 1, 1, tzinfo=UTC), -one_year) is None
    assert widen(dt.datetime(2026, 12, 1, tzinfo=UTC), dt.timedelta(days=1)) == dt.datetime(2026, 12, 2, tzinfo=UTC)
    assert widen(None, one_year) is None


def test_a_csv_without_a_line_end_in_a_block_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that is no CSV of the repository (a block of its bytes without a line end) is not held to its bound."""
    monkeypatch.setattr(parser, "_CHUNK_BYTES", 1_000)
    monkeypatch.setattr(parser, "_BLOCK_BYTES", 1_000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("x.csv", b"StationNumber;Time;t\r\n" + b"x" * 5_000)

    with pytest.raises(UnreadableArchiveError, match="no line end"):
        parse_values(buffer.getvalue(), ["t"], resolution="daily")


def test_a_directory_that_lists_files_and_no_archive_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the description of the product is listed (the archives are being replaced): the listing is dropped."""
    dropped: list[str] = []
    monkeypatch.setattr(
        api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{fixtures.BASE}/daily/historical/Leiras.pdf"]
    )
    monkeypatch.setattr(api, "forget_remote_listing", lambda url, *_args: dropped.append(url))

    with pytest.raises(DownloadError, match="HABP_1D"):
        _request([("daily", "data")], "2010-01-01", "2010-01-05").all()

    assert f"{fixtures.BASE}/daily/historical/" in dropped


def test_the_periods_of_a_window_are_read_oldest_first(served: list[str]) -> None:
    """`recent` before `now`, so that where they share a stamp the older release's row is the one the core keeps."""
    _values([("10_minutes", "data", "temperature_air")], "2026-12-20 23:00", "2026-12-21 00:30", "13711")

    assert served == ["10_minutes/recent/HABP_10M_13711_akt.zip", "10_minutes/now/HABP_10M_13711_now.zip"]


def test_the_value_of_a_wind_row_the_file_has_none_of_is_null_with_its_text_and_the_others_stay() -> None:
    """13711 on 2026-01-29 19:10 to 19:30 has no `fs` (-999) while the gust minute and second are written."""
    df = _values(
        [("10_minutes", "data", "wind_speed_mean"), ("10_minutes", "data", "wind_gust_max")],
        "2026-01-29 19:00",
        "2026-01-29 19:40",
        "13711",
        drop_nulls=False,
    )

    speeds = df.filter(pl.col("parameter") == "wind_speed_mean").sort("timestamp")
    assert speeds.get_column("value").to_list() == [0.8, None, None, None, None]
    # the text of the file is the last token of the flags, where the value is none
    assert speeds.get_column("quality_flags").to_list() == [None, "raw:-999", "raw:-999", "raw:-999", "raw:-999"]
    gusts = df.filter(pl.col("parameter") == "wind_gust_max").sort("timestamp")
    assert gusts.get_column("value").to_list()[0] == 3.7


def test_the_default_drops_the_rows_without_a_value() -> None:
    """With the default options only the readings of 19:00 is returned for `fs` (the 4 others are -999)."""
    df = _values([("10_minutes", "data", "wind_speed_mean")], "2026-01-29 19:00", "2026-01-29 19:40", "13711")

    assert _series(df, "wind_speed_mean") == [("2026-01-29 19:00", 0.8)]


def test_hourly_wind_has_the_synoptic_and_the_mean_of_the_hour_beside_each_other() -> None:
    """13711 at 2026-12-21 00:00 (`now`): `fs` 2.3, `fsd` 184 of the stamp, `f` 2.0 the mean of the hour, `fd` 184."""
    df = _values(
        [
            ("hourly", "data", "wind_speed_mean_last_10min"),
            ("hourly", "data", "wind_direction_mean_last_10min"),
            ("hourly", "data", "wind_speed_mean"),
            ("hourly", "data", "wind_direction"),
            ("hourly", "data", "wind_gust_max"),
            ("hourly", "data", "wind_direction_gust_max"),
        ],
        "2026-12-21 00:00",
        "2026-12-21 00:00",
        "13711",
    )

    assert dict(df.select("parameter", "value").rows()) == {
        "wind_speed_mean_last_10min": 2.3,
        "wind_direction_mean_last_10min": 184.0,
        "wind_speed_mean": 2.0,
        "wind_direction": 184.0,
        "wind_gust_max": 4.0,
        "wind_direction_gust_max": 156.0,
    }


def test_the_hourly_mean_is_the_mean_of_the_six_ten_minute_rows_ending_in_the_hour() -> None:
    """The hour stamped 2026-12-21 00:00 is 23:00 to 00:00: the six `fs` of 23:10 to 00:00 average 1.98, hourly 2.0."""
    ten = _values([("10_minutes", "data", "wind_speed_mean")], "2026-12-20 23:10", "2026-12-21 00:00", "13711")
    hourly = _values([("hourly", "data", "wind_speed_mean")], "2026-12-21 00:00", "2026-12-21 00:00", "13711")

    speeds = ten.get_column("value").to_list()
    assert speeds == [1.4, 1.4, 2.7, 2.4, 1.7, 2.3]
    assert round(sum(speeds) / 6, 1) == hourly.get_column("value").to_list()[0]
    # the hourly maximum gust and the lowest and highest temperature are the extremes of those six
    extremes = _values(
        [("10_minutes", "data", "wind_gust_max"), ("10_minutes", "data", "temperature_air_min")],
        "2026-12-20 23:10",
        "2026-12-21 00:00",
        "13711",
    )
    assert max(extremes.filter(pl.col("parameter") == "wind_gust_max").get_column("value")) == 4.0
    assert min(extremes.filter(pl.col("parameter") == "temperature_air_min").get_column("value")) == 9.7


def test_hourly_precipitation_and_the_instantaneous_values_of_the_stamp() -> None:
    """13711 2026-12-20 23:00 (in `recent` and `now`): `r` 0.0, `t` 10.7, `p` 989.0, `u` 77, `p0` 1003.2."""
    df = _values(
        [
            ("hourly", "data", "precipitation_amount"),
            ("hourly", "data", "temperature_air"),
            ("hourly", "data", "pressure_air_site"),
            ("hourly", "data", "humidity_relative"),
            ("hourly", "data", "pressure_air_sea_level"),
            ("hourly", "data", "temperature_air_mean"),
        ],
        "2026-12-20 23:00",
        "2026-12-20 23:00",
        "13711",
    )

    assert dict(df.select("parameter", "value").rows()) == {
        "precipitation_amount": 0.0,
        "temperature_air": 10.7,
        "pressure_air_site": 989.0,
        "humidity_relative": 77.0,
        "pressure_air_sea_level": 1003.2,
        "temperature_air_mean": 11.1,
    }


def test_monthly_values_are_stamped_with_the_first_day_of_the_month() -> None:
    """13711, January to March 2026: `rau` 22.8, 37.6, 18.6 and `t` -1.6, 3.7, 7.8, the months as 2026-01-01 ..."""
    df = _values(
        [
            ("monthly", "data", "precipitation_amount"),
            ("monthly", "data", "temperature_air_mean"),
            ("monthly", "data", "evaporation_amount_potential"),
        ],
        "2026-01-01",
        "2026-03-01",
        "13711",
    )

    months = ["2026-01-01 00:00", "2026-02-01 00:00", "2026-03-01 00:00"]
    assert _series(df, "precipitation_amount") == list(zip(months, [22.8, 37.6, 18.6], strict=True))
    assert _series(df, "temperature_air_mean") == list(zip(months, [-1.6, 3.7, 7.8], strict=True))
    assert _series(df, "evaporation_amount_potential") == list(zip(months, [20.4, 32.0, 71.6], strict=True))


def test_a_window_of_one_month_reads_that_month_only() -> None:
    """A window of the days of February holds the month that is stamped with its first day, 2026-02-01."""
    df = _values([("monthly", "data", "temperature_air_mean")], "2026-02-01", "2026-02-28", "13711")

    assert _series(df, "temperature_air_mean") == [("2026-02-01 00:00", 3.7)]


def test_wind_stations_have_their_own_values() -> None:
    """36100 (Siófok) 2026-12-20 23:30 to 23:50: `fs` 0.2, 0.9, 1.6 and the direction 83, 305, 351."""
    df = _values([("10_minutes", "wind")], "2026-12-20 23:30", "2026-12-20 23:50", "36100")

    assert _series(df, "wind_speed_mean") == [
        ("2026-12-20 23:30", 0.2),
        ("2026-12-20 23:40", 0.9),
        ("2026-12-20 23:50", 1.6),
    ]
    assert _series(df, "wind_direction") == [
        ("2026-12-20 23:30", 83.0),
        ("2026-12-20 23:40", 305.0),
        ("2026-12-20 23:50", 351.0),
    ]
    assert _series(df, "wind_gust_max")[-1] == ("2026-12-20 23:50", 2.5)
    assert _series(df, "wind_direction_gust_max")[-1] == ("2026-12-20 23:50", 19.0)


def test_the_codes_of_the_snow_depth_are_no_depth() -> None:
    """13600 (2009-01-13 to 16): `rh` is -3 (patches), -3, 1, -3 and a depth of 15 cm and 18 cm on the 28th and 29th.

    The -3 is a code and no depth, so it is null with its text; 1 and 15 are centimetres. The days with `rh` -999 (the
    first three of 2008) have none.
    """
    df = _values([("daily", "rain", "snow_depth")], "2009-01-13", "2009-01-30", "13600", drop_nulls=False).sort(
        "timestamp"
    )

    assert df.get_column("value").to_list() == [None, None, 1.0, None, 15.0, 18.0, 18.0]
    assert df.get_column("quality_flags").to_list() == ["raw:-3", "raw:-3", None, "raw:-3", None, None, None]


def test_the_codes_of_the_snow_depth_are_only_those_of_the_snow_depth() -> None:
    """-1 to -3 are codes of `rh`: a negative number in another column is not read as one."""
    csv = "StationNumber;Time;r;Q_r;rh;Q_rh;EOR\r\n13600;20090113;-2.0;;-2;;EOR\r\n13600;20090114;-999;;-999;;EOR\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("HABP_1RD_20090113_20090114_13600.csv", csv)

    df = parse_values(buffer.getvalue(), ["r", "rh"], resolution="daily", snow_depth_codes=["rh"]).sort(
        "timestamp", "parameter"
    )

    assert df.select("parameter", pl.col("value").cast(pl.Float64), "quality_flags").rows() == [
        ("r", -2.0, None),
        ("rh", None, "raw:-2"),
        ("r", None, "raw:-999"),
        ("rh", None, "raw:-999"),
    ]


def test_rain_precipitation_is_in_millimetres_of_the_day() -> None:
    """13600 2009-01-14 5.6 mm, 2009-01-28 9.0 mm: the gauge reads by hand and writes tenths."""
    df = _values([("daily", "rain", "precipitation_amount")], "2009-01-13", "2009-01-30", "13600")

    assert dict(_series(df, "precipitation_amount")) == {
        "2009-01-13 00:00": 0.0,
        "2009-01-14 00:00": 5.6,
        "2009-01-15 00:00": 0.0,
        "2009-01-16 00:00": 0.0,
        "2009-01-28 00:00": 9.0,
        "2009-01-29 00:00": 2.6,
        "2009-01-30 00:00": 0.0,
    }


def test_the_form_of_the_precipitation_of_a_rain_station_is_the_source_s_code_and_minus_999_is_none() -> None:
    """13600 2009-01-14: snow or sleet (`rf1` 4) and freezing rain (`rf2` 2); no code is recorded the day before."""
    names = ["precipitation_form_observer", "precipitation_form_secondary_observer"]
    df = _values([("daily", "rain", name) for name in names], "2009-01-13", "2009-01-14", "13600")

    assert dict(_series(df, names[0])) == {"2009-01-14 00:00": 4.0}
    assert dict(_series(df, names[1])) == {"2009-01-14 00:00": 2.0}


def test_the_historical_archive_of_each_period_of_a_station_is_read_for_its_days(served: list[str]) -> None:
    """13704 has two historical archives, 2002 to 2004-03-17 and 2005-07-27 on: a window reads those it reaches into."""
    df = _values([("daily", "data", "temperature_air_mean")], "2004-03-15", "2005-07-29", "13704")

    assert served == [
        "daily/historical/HABP_1D_13704_20020101_20040317_hist.zip",
        "daily/historical/HABP_1D_13704_20050727_20251231_hist.zip",
    ]
    assert _series(df, "temperature_air_mean") == [
        ("2004-03-15 00:00", 7.3),
        ("2004-03-16 00:00", 11.5),
        ("2005-07-28 00:00", 28.3),
        ("2005-07-29 00:00", 28.4),
    ]


def test_a_value_the_file_has_none_of_is_a_null_with_its_text_and_not_a_missing_row(served: list[str]) -> None:
    """The partial last day of the first archive (2004-03-17) writes -999 for the temperature: a null with its text."""
    df = _values([("daily", "data", "temperature_air_mean")], "2004-03-17", "2004-03-17", "13704", drop_nulls=False)

    assert served == ["daily/historical/HABP_1D_13704_20020101_20040317_hist.zip"]
    assert df.get_column("value").to_list() == [None]
    assert df.get_column("quality_flags").to_list()[0].endswith("raw:-999")


def test_the_files_ahead_are_the_archives_of_the_station() -> None:
    """The archives named for the fetch-ahead are those the collection downloads, with the expiry of their period."""
    request = _request([("daily", "data", "temperature_air_mean")], "2004-03-15", "2026-12-04")
    values = request.filter_by_station_id("13704").values()

    ahead = values._files_ahead("13704", [request.parameters[0].dataset])  # noqa: SLF001

    assert [url.removeprefix(fixtures.BASE + "/") for url in ahead.urls] == [
        "daily/historical/HABP_1D_13704_20020101_20040317_hist.zip",
        "daily/historical/HABP_1D_13704_20050727_20251231_hist.zip",
        "daily/recent/HABP_1D_13704_akt.zip",
    ]
    assert [ahead.ttl_of(url) for url in ahead.urls] == [
        CacheExpiry.ONE_WEEK,
        CacheExpiry.ONE_WEEK,
        CacheExpiry.ONE_HOUR,
    ]


def test_a_failed_download_is_an_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    """An archive that is listed and fails to download is not a station without values."""
    request = _request([("daily", "data", "temperature_air_mean")], "2026-12-01", "2026-12-05")

    served = api.download_file

    def failing(**kwargs: object) -> object:
        if "/meta/" in str(kwargs["url"]):
            return served(**kwargs)
        return File(url=str(kwargs["url"]), content=ConnectionError("down"), status=503)

    monkeypatch.setattr(api, "download_file", failing)

    with pytest.raises(DownloadError, match="HABP_1D_13711"):
        request.filter_by_station_id("13711").values().all()


def test_an_archive_that_is_gone_is_told_and_its_listing_is_dropped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A 404 for a listed archive (the historical ones are renamed yearly) is no error, but is told, never silent."""
    request = _request([("daily", "data", "temperature_air_mean")], "2026-12-01", "2026-12-05")

    served = api.download_file
    dropped: list[str] = []

    def gone(**kwargs: object) -> object:
        if "/meta/" in str(kwargs["url"]):
            return served(**kwargs)
        return File(url=str(kwargs["url"]), content=FileNotFoundError("gone"), status=404)

    monkeypatch.setattr(api, "download_file", gone)
    monkeypatch.setattr(api, "forget_remote_listing", lambda url, *_args: dropped.append(url))
    begin_response()

    with caplog.at_level(logging.WARNING, logger=api.__name__):
        df = request.filter_by_station_id("13711").values().all().df

    assert df.is_empty()
    assert any("HABP_1D_13711_akt.zip" in record.getMessage() for record in caplog.records)
    assert dropped == [f"{fixtures.BASE}/daily/recent/", f"{fixtures.BASE}/daily/recent"]
    (skipped,) = [warning for warning in recorded_warnings() if warning["code"] == "file-skipped"]
    assert skipped["stations"] == ["13711"]
    assert "the file was gone" in skipped["message"]


def test_the_listing_of_a_directory_is_dropped_once_for_the_404s_of_a_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two stations that both meet a 404 in one directory have it listed afresh once, and the walk holds the new one."""
    request = _request([("daily", "data", "temperature_air_mean")], "2026-12-01", "2026-12-05")
    served = api.download_file
    dropped: list[str] = []
    listed: list[str] = []
    listing = api.list_remote_files_fsspec

    def gone(**kwargs: object) -> object:
        if "/meta/" in str(kwargs["url"]):
            return served(**kwargs)
        return File(url=str(kwargs["url"]), content=FileNotFoundError("gone"), status=404)

    def counting(url: str, *args: object, **kwargs: object) -> list[str]:
        listed.append(url)
        return listing(url, *args, **kwargs)

    monkeypatch.setattr(api, "download_file", gone)
    monkeypatch.setattr(api, "list_remote_files_fsspec", counting)
    monkeypatch.setattr(api, "forget_remote_listing", lambda url, *_args: dropped.append(url))

    request.filter_by_station_id(["13711", "36100"]).values().all()

    assert dropped == [f"{fixtures.BASE}/daily/recent/", f"{fixtures.BASE}/daily/recent"]
    # the lookup of the stations lists the directory, and the walk lists it once for the first station, once more for
    # the second after the 404 of the first dropped it, and not again for the 404 of the second
    assert listed.count(f"{fixtures.BASE}/daily/recent/") == 3


def test_periods_asked_for_by_name_that_a_dataset_does_not_publish_leave_it_without_stations() -> None:
    """`periods="now"` has no daily release: the daily stations are not listed (and not read from `recent`)."""
    request = HungaroMetObservationRequest(
        parameters=[("10_minutes", "data"), ("daily", "data")],
        start="2026-12-20",
        end="2026-12-21",
        periods="now",
        settings=Settings(cache_disable=True),
    )

    assert set(request.all().df.get_column("resolution")) == {"10_minutes"}


@pytest.mark.parametrize(
    ("body", "told"),
    [
        (b"<html>busy</html>", "an error page"),
        (b"", "an error page or an empty body"),
        (b"not a zip", "would not parse"),
    ],
    ids=["page", "empty", "text"],
)
def test_a_body_that_is_no_archive_is_told_and_not_kept(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, body: bytes, told: str
) -> None:
    """An error page or an empty body answered with a 200 is told as `file-skipped` and dropped from the cache."""
    request = _request([("daily", "data", "temperature_air_mean")], "2026-12-01", "2026-12-05")

    served = api.download_file
    dropped: list[str] = []

    def page(**kwargs: object) -> object:
        if "/meta/" in str(kwargs["url"]):
            return served(**kwargs)
        return File(url=str(kwargs["url"]), content=io.BytesIO(body), status=200)

    monkeypatch.setattr(api, "download_file", page)
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_args, **_kwargs: dropped.append(url))
    begin_response()

    with caplog.at_level(logging.WARNING, logger=api.__name__):
        df = request.filter_by_station_id("13711").values().all().df

    assert df.is_empty()
    assert any("is left out" in record.getMessage() for record in caplog.records)
    assert dropped == [f"{fixtures.BASE}/daily/recent/HABP_1D_13711_akt.zip"]
    (skipped,) = [warning for warning in recorded_warnings() if warning["code"] == "file-skipped"]
    assert told in skipped["message"]
    assert "Try again later" in skipped["message"] or told == "would not parse"


def test_a_station_list_that_is_a_page_is_an_outage_and_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 200 that holds no list is not a network without stations (the archives are listed), nor kept for 12 hours."""
    served = api.download_file
    dropped: list[str] = []

    def page(**kwargs: object) -> object:
        if "/meta/" in str(kwargs["url"]):
            return File(url=str(kwargs["url"]), content=io.BytesIO(b"<html>busy</html>"), status=200)
        return served(**kwargs)

    monkeypatch.setattr(api, "download_file", page)
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_args, **_kwargs: dropped.append(url))

    with pytest.raises(DownloadError, match=r"station_meta_auto\.csv holds no station"):
        _request([("daily", "data")], "2026-12-01", "2026-12-05").all()

    assert dropped == [f"{fixtures.BASE}/meta/station_meta_auto.csv"]


def test_an_empty_directory_of_one_period_is_told_at_the_lookup_of_the_stations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the historical directory empty, 56300 (which only that one lists) is missing, and the answer says so."""
    listed = api.list_remote_files_fsspec

    def listing(url: str, *args: object, **kwargs: object) -> list[str]:
        return [] if "/historical/" in url else listed(url, *args, **kwargs)

    monkeypatch.setattr(api, "list_remote_files_fsspec", listing)
    begin_response()

    stations = _request([("daily", "data", "temperature_air_mean")], "2010-01-01", "2026-12-05").all().df

    assert "56300" not in stations.get_column("station_id").to_list()
    (skipped,) = [warning for warning in recorded_warnings() if warning["code"] == "file-skipped"]
    assert "`daily/historical/`" in skipped["message"]
    assert "may be partial" in skipped["message"]


def test_an_empty_directory_of_one_period_is_told_for_the_station_that_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the historical directory empty and the recent one listed, a long window is cut short and says so."""
    listed = api.list_remote_files_fsspec

    def listing(url: str, *args: object, **kwargs: object) -> list[str]:
        return [] if "/historical/" in url else listed(url, *args, **kwargs)

    monkeypatch.setattr(api, "list_remote_files_fsspec", listing)
    begin_response()

    df = _values([("daily", "data", "temperature_air_mean")], "2015-01-01", "2026-12-05", "13711")

    assert not df.is_empty()
    skipped = [warning for warning in recorded_warnings() if warning["code"] == "file-skipped"]
    assert any("directory was found empty" in warning["message"] for warning in skipped)


def test_a_file_that_is_no_zip_is_unreadable() -> None:
    """A body that is no archive (an error page with a 200) is an error of the parser, which the values class tells."""
    with pytest.raises(UnreadableArchiveError, match="no readable zip archive"):
        parse_values(b"<html>busy</html>", ["t"], resolution="hourly")


def test_an_archive_without_a_csv_is_unreadable() -> None:
    """A zip that holds the description of the product and no CSV."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("Leiras.pdf", b"%PDF")

    with pytest.raises(UnreadableArchiveError, match="no CSV"):
        parse_values(buffer.getvalue(), ["t"], resolution="hourly")


def test_a_csv_without_a_header_is_unreadable() -> None:
    """A zip of a CSV that is a page of text, not a table of the repository."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        zipped.writestr("x.csv", b"no table here\r\n")

    with pytest.raises(UnreadableArchiveError, match="Time"):
        parse_values(buffer.getvalue(), ["t"], resolution="hourly")


def test_the_time_of_each_resolution_is_read_as_utc() -> None:
    """`YYYYMMDDHHmm`, `YYYYMMDD` and `YYYYMM` are the instant, the day and the month, all as UTC."""

    def archive(csv: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zipped:
            zipped.writestr("x.csv", csv)
        return buffer.getvalue()

    for resolution, stamp, expected in (
        ("10_minutes", "202612202350", dt.datetime(2026, 12, 20, 23, 50, tzinfo=UTC)),
        ("hourly", "202612202300", dt.datetime(2026, 12, 20, 23, 0, tzinfo=UTC)),
        ("daily", "20261220", dt.datetime(2026, 12, 20, tzinfo=UTC)),
        ("monthly", "202612", dt.datetime(2026, 12, 1, tzinfo=UTC)),
    ):
        content = archive(f"StationNumber;Time;t;Q_t;EOR\r\n13711;{stamp};1.5;;EOR\r\n")
        frame = parse_values(content, ["t"], resolution=resolution)
        assert frame.get_column("timestamp").to_list() == [expected]
        assert frame.get_column("value").cast(pl.Float64).to_list() == [1.5]


def test_the_core_names_the_requests_with_the_source_of_the_data() -> None:
    """The licence and the credit line the maintainer decided on are the ones the metadata carries (GH-4803)."""
    metadata = HungaroMetObservationRequest.metadata

    assert (
        metadata.attribution == "Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt., own processing."
    )
    assert metadata.license.spdx_id is None
    assert metadata.license.url == "https://odp.met.hu/ODP_General_Term_of_Use.pdf"
    assert metadata.timezone == "Europe/Budapest"


def _hourly_rows(values: dict[dt.datetime, float]) -> list[str]:
    return [f"   13711;{stamp:%Y%m%d%H}00;{value};" for stamp, value in values.items()]


def _serve_hourly(monkeypatch: pytest.MonkeyPatch, values: dict[dt.datetime, float], column: str) -> None:
    archive = _csv_zip(_hourly_rows(values), f"StationNumber;Time;{column};Q_{column}")
    _serving_over(monkeypatch, {"hourly/recent/HABP_1H_13711_akt.zip": archive})


def _assert_judged_as_in_the_whole_archive(parameter: str, window: tuple[str, str]) -> list[str]:
    """Compare the flags of a window with those of the same stamps in a window that holds the whole archive."""
    parameters = [("hourly", "data", parameter)]
    whole = _values(parameters, "2026-01-01", "2026-12-20", "13711")
    inside = _values(parameters, *window, "13711").sort("timestamp")
    assert inside.height > 0
    stamps = set(inside.get_column("timestamp").to_list())
    expected = whole.filter(pl.col("timestamp").is_in(stamps)).sort("timestamp")
    flags = inside.get_column("quality_flags").to_list()
    assert flags == expected.get_column("quality_flags").to_list()
    return flags


def test_a_run_with_gaps_longer_than_a_week_is_judged_as_in_the_whole_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """120 hourly pressures in whole hPa, four hours apart, are 20 days of one value and `stuck` (GH-5027)."""
    first = dt.datetime(2026, 5, 1, tzinfo=UTC)
    # changes of value before the run, which the step of the year is told by
    values = {first - dt.timedelta(hours=40 - hour): 990.0 + hour % 7 for hour in range(36)}
    values |= {first + dt.timedelta(hours=4 * n): 1012.0 for n in range(120)}
    _serve_hourly(monkeypatch, values, "p")

    flags = _assert_judged_as_in_the_whole_archive("pressure_air_site", ("2026-05-20", "2026-05-20T20:00"))

    assert all("suspect:stuck" in (flag or "") for flag in flags)


@pytest.mark.parametrize(
    ("step", "stuck"),
    [
        # tenths elsewhere in the year: 24 readings of 10.0 are stuck, though the rows beside the window hold whole ones
        (0.1, True),
        # whole degrees: 30 readings are no run of 40
        (1.0, False),
    ],
)
def test_the_step_of_a_run_is_that_of_its_year_and_not_of_the_rows_beside_the_window(
    monkeypatch: pytest.MonkeyPatch, *, step: float, stuck: bool
) -> None:
    """A window reads the step the series is reported at as the whole archive does (GH-5027)."""
    january = dt.datetime(2026, 1, 1, tzinfo=UTC)
    values = {january + dt.timedelta(hours=hour): round(5 + hour % 13 * step, 1) for hour in range(200)}
    june = dt.datetime(2026, 6, 10, tzinfo=UTC)
    values |= {june + dt.timedelta(hours=hour): 10.0 for hour in range(30)}
    _serve_hourly(monkeypatch, values, "t")

    flags = _assert_judged_as_in_the_whole_archive("temperature_air", ("2026-06-10", "2026-06-10T12:00"))

    assert all(("suspect:stuck" in (flag or "")) is stuck for flag in flags)


def test_a_jump_beside_a_stuck_run_before_the_window_is_judged_as_in_the_whole_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stuck reading is no neighbour, so the verdict of a run just before the window decides that of its rows."""
    january = dt.datetime(2026, 1, 1, tzinfo=UTC)
    values = {january + dt.timedelta(hours=hour): round(5 + hour % 13 * 0.1, 1) for hour in range(200)}
    june = dt.datetime(2026, 6, 10, tzinfo=UTC)
    # whole degrees before the run, which the rows beside the window would read the step from
    values |= {june - dt.timedelta(hours=70 - hour): float(5 + hour % 7) for hour in range(40)}
    values |= {june - dt.timedelta(hours=hour): 10.0 for hour in range(1, 31)}
    values |= {june + dt.timedelta(hours=hour): 45.0 + hour for hour in range(6)}
    _serve_hourly(monkeypatch, values, "t")

    flags = _assert_judged_as_in_the_whole_archive("temperature_air", ("2026-06-10", "2026-06-10T05:00"))

    assert not any("suspect:step" in (flag or "") for flag in flags)


def _spy_on_parses(monkeypatch: pytest.MonkeyPatch) -> list[tuple[bytes, list[str]]]:
    """Note the archive and the columns of each parse."""
    parsed: list[tuple[bytes, list[str]]] = []
    parse = api.parse_values

    def spy(content: bytes, columns: list[str], **kwargs: object) -> pl.DataFrame:
        parsed.append((content, list(columns)))
        return parse(content, columns, **kwargs)

    monkeypatch.setattr(api, "parse_values", spy)
    return parsed


def test_only_the_parameter_that_is_not_told_is_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pressure that never changes is read whole, the temperature beside it once (GH-5027)."""
    first = dt.datetime(2026, 5, 1, tzinfo=UTC)
    rows = [
        f"   13711;{stamp:%Y%m%d%H}00;1012.0;;{5 + hour % 13 * 0.1:.1f};;"
        for hour in range(1500)
        for stamp in [first + dt.timedelta(hours=hour)]
    ]
    archive = _csv_zip(rows, "StationNumber;Time;p;Q_p;t;Q_t")
    _serving_over(monkeypatch, {"hourly/recent/HABP_1H_13711_akt.zip": archive})
    parsed = _spy_on_parses(monkeypatch)

    df = _values(
        [("hourly", "data", "pressure_air_site"), ("hourly", "data", "temperature_air")],
        "2026-06-10",
        "2026-06-10T05:00",
        "13711",
    )

    assert df.height == 12
    columns = [columns for _, columns in parsed]
    archives = len({content for content, _ in parsed})
    # both once, then the pressure alone: the whole years and every row
    assert columns == [["t", "p"]] * archives + [["p"]] * 2 * archives


def test_a_long_window_that_holds_the_year_of_a_run_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows beside a window of several years hold the years between whole (GH-5027)."""
    june = dt.datetime(2026, 6, 10, tzinfo=UTC)
    values = {june - dt.timedelta(hours=100 - hour): round(5 + hour % 13 * 0.1, 1) for hour in range(100)}
    values |= {june + dt.timedelta(hours=hour): 10.0 for hour in range(30)}
    header = "StationNumber;Time;t;Q_t"
    _serving_over(
        monkeypatch,
        {
            "hourly/historical/HABP_1H_13711_20031107_20251231_hist.zip": _csv_zip(
                ["   13711;202501010000;4.0;"], header
            ),
            "hourly/recent/HABP_1H_13711_akt.zip": _csv_zip(_hourly_rows(values), header),
        },
    )
    parsed = _spy_on_parses(monkeypatch)

    df = _values([("hourly", "data", "temperature_air")], "2024-01-01", "2026-12-20", "13711")

    assert df.filter(pl.col("quality_flags").str.contains("suspect:stuck")).height == 30
    assert len(parsed) == len({content for content, _ in parsed})


def test_a_blank_cell_of_one_archive_is_no_reading_beside_the_number_of_another() -> None:
    """Of a stamp in two archives the check is asked about the value the core keeps (GH-5027)."""
    june = dt.datetime(2026, 6, 10, tzinfo=UTC)
    january = dt.datetime(2026, 1, 1, tzinfo=UTC)
    changing = [(january + dt.timedelta(hours=hour), str(round(5 + hour % 13 * 0.1, 1))) for hour in range(200)]
    run = [june + dt.timedelta(hours=hour) for hour in range(30)]
    rows = pl.DataFrame(
        changing + [(stamp, "") for stamp in run] + [(stamp, "10.0") for stamp in run],
        schema={"timestamp": pl.Datetime("us", "UTC"), "value": pl.String},
        orient="row",
    ).with_columns(parameter=pl.lit("t"))
    dataset = api.HungaroMetObservationMetadata["hourly"]["data"]

    # the run begins in 2026, which these years do not hold: it has to be asked for
    assert api._judged_differently(rows, dataset, (june, run[-1]), (1, 0)) == ["t"]  # noqa: SLF001
    assert api._judged_differently(rows, dataset, (june, run[-1]), (2026, 2026)) == []  # noqa: SLF001


def test_an_unreadable_archive_is_dropped_though_the_next_download_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each archive is parsed before the next is asked for, so that an error page is not kept for a week (GH-5027)."""
    _serving_over(monkeypatch, {"hourly/historical/HABP_1H_13711_20031107_20251231_hist.zip": b"<html>later</html>"})
    served = api.download_file

    def download(**kwargs: object) -> object:
        url = str(kwargs["url"])
        if "/recent/" in url:
            return File(url=url, content=OSError("503"), status=503)
        return served(**kwargs)

    dropped: list[str] = []
    monkeypatch.setattr(api, "download_file", download)
    monkeypatch.setattr(api, "drop_cached_file", lambda url, *_, **__: dropped.append(url))

    with pytest.raises(DownloadError):
        _values([("hourly", "data", "temperature_air")], "2025-12-01", "2026-12-20", "13711")

    assert [url.rsplit("/", 1)[-1] for url in dropped] == ["HABP_1H_13711_20031107_20251231_hist.zip"]
