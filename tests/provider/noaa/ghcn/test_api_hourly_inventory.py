# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the start NOAA GHCN hourly stations take from `ghcnh-inventory.txt` (GH-4569)."""

import datetime as dt
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from tests.provider.value_stubs import ghcnh_inventory_row, serve
from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.model.station_window import station_ids_read
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest, api
from wetterdienst.ui.limits import selected_station_count
from wetterdienst.util.network import File

UTC = ZoneInfo("UTC")

HEADER = "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"

# rows of `ghcnh-station-list.csv` as NOAA publishes it (read 2026-12-01); AFA00409951 has no row in the stub's
# inventory, which no station of the real list lacks
STATION_LIST = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD   ANTIGUA (AUX.,,,78861,,AG\n"
    "AFA00409814,32.9,68.5,2141.2,,SUPER FOB,,,,,AF\n"
    "AFA00409951,30.283,62.033,550.0,,CHAR-BURJACK,,,,,AF\n"
    "AGM00060676,23.4833,11.2333,912.0,,IN-EZZANE,,,60676,,DZ\n"
    "AGM00060685,22.3167,1.1167,392.0,,BIDON 5,,,60685,,DZ\n"
    "ASN00073151,-34.428,147.512,280.5,,TEMORA AIRPORT,,,95722,,AU\n"
    "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
    "USW00003047,31.6219,-102.8072,830.3,TX,MONAHANS 6 ENE,,,,,US\n"
    "USW00023174,33.9381,-118.3867,29.6,CA,LOS ANGELES INTL AP,,,72295,KLAX,US\n"
    "USW00094060,48.3083,-105.1017,635.5,MT,WOLF POINT 29 ENE,,,,,US\n"
)

# rows of `ghcnh-inventory.txt` as NOAA publishes it (read 2026-12-01, the file last modified 2026-10-21): the number
# of reports of each month of a year. The years between the rows of a station are left out of this copy where they
# change nothing (the first row of a station decides its start)
INVENTORY = (
    HEADER
    # one report in August 2007 is the last month: it counts as a month with reports
    + "ACM00078861 1893      0     0    57    54    57    55    57    56    56    57    54    55\n"
    "ACM00078861 1900     57    52    58    53    54    35     0     0     0     0     0     0\n"
    "ACM00078861 2007      0     0     0     0     0     0     0     1     0     0     0     0\n"
    # a record of two years that stops in June 2013
    "AFA00409814 2012      0     0     0     0     32   675   647   683   649   595   314     0\n"
    "AFA00409814 2013    690   660   737   620   849   656     0     0     0     0     0     0\n"
    # a station that reports again after seven years, with one report in January 2026
    "AGM00060676 2008      0     0     0     0     0     0     21   311   622   742   720   737\n"
    "AGM00060676 2012    740   688   723   693   735   719   740   725   688   710   705   303\n"
    "AGM00060676 2019    135     0     0     0     0     0     0     0     0     0     0     0\n"
    "AGM00060676 2026      1     0     0     0     0     0     0     0     0     0     0     0\n"
    "AGM00060685 2012     59    53     7     0     0     0   667   625   640   640   637   688\n"
    "AGM00060685 2025    503   483   605   596   601   603   664   460   490   608    50     0\n"
    # a station of another kind that begins in January 2005 keeps its start (the 83 of 182 that are no USW)
    "ASN00073151 2005      3   224   247   240   245   240   247   248   240   246   240   248\n"
    "ASN00073151 2024    744   696   744   720   744   717   744   731   715   242     0     0\n"
    # April 1928 is the first month (a year may begin with months of none)
    "GMI0000EDDH 1928      0     0     0    30     0     0     0     0     0     0     0     0\n"
    "GMI0000EDDH 2025   2217  1978  2204  2155  2228  2133  2215  2120  2046  1839  1434  1488\n"
    "GMI0000EDDH 2026   1477  1233     0     0     0     0     0     0     0     0     0     0\n"
    # the file stops in June 2023 for this station, which reports continuously to November 2026 (the review of #4571)
    "USW00003047 2005    743   672   744   720   744   720   744   744   720   744   720   744\n"
    "USW00003047 2023   8928  7998  8928  8640  8916    49     0     0     0     0     0     0\n"
    # a USW station with another first month: June 1931
    "USW00023174 1931      0     0     0     0     0   112   101   120    97    62    46   105\n"
    "USW00023174 2025   1076  1176  1171  1060  1155  1120  1150  1046  1030  1134  1231  1240\n"
    "USW00023174 2026   1096   896     0     0     0     0     0     0     0     0     0     0\n"
    # begins in January 2005 in the inventory, while its file has temperatures from 2001-12-20 (USW00094060 of the 99
    # USW stations that begin there, 71 with data before)
    "USW00094060 2005    743   672   744   720   744   720   744   744   720   744   720   744\n"
    "USW00094060 2006    744   672   744   720   744   720  1040  8928  8639  8906  8640  8925\n"
    "USW00094060 2023   8927  8039  8925  8628  8916    49     0     0     0     0     0     0\n"
)


def _serve(monkeypatch: pytest.MonkeyPatch, inventory: str = INVENTORY, station_list: str = STATION_LIST) -> list[str]:
    """Serve the list and the inventory above, and return the names of the files asked for."""
    asked: list[str] = []

    def download_file(*, url: str, **_: object) -> File:
        asked.append(url.rsplit("/", 1)[-1])
        content = {"ghcnh-station-list.csv": station_list, "ghcnh-inventory.txt": inventory}[asked[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr(api, "download_file", download_file)
    return asked


def _spans(request: NoaaGhcnRequest) -> dict[str, tuple[dt.datetime | None, dt.datetime | None]]:
    df = request.all().df
    return {row[0]: (row[1], row[2]) for row in df.select("station_id", "start_timestamp", "end_timestamp").rows()}


def test_hourly_stations_start_on_the_first_day_of_their_first_month_with_reports(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station starts on the first day of its first month with a report, and no station has an end."""
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    assert {station: span[0] for station, span in spans.items()} == {
        "ACM00078861": dt.datetime(1893, 3, 1, tzinfo=UTC),
        "AFA00409814": dt.datetime(2012, 5, 1, tzinfo=UTC),
        # no row in the inventory: no start
        "AFA00409951": None,
        # July 2008 is the first month with a report, whatever the later gaps
        "AGM00060676": dt.datetime(2008, 7, 1, tzinfo=UTC),
        "AGM00060685": dt.datetime(2012, 1, 1, tzinfo=UTC),
        # a station that is no USW one keeps a start of January 2005
        "ASN00073151": dt.datetime(2005, 1, 1, tzinfo=UTC),
        # a year may begin with months of none: April 1928
        "GMI0000EDDH": dt.datetime(1928, 4, 1, tzinfo=UTC),
        # the USW stations whose inventory begins in January 2005 have no start, those of another month keep it
        "USW00003047": None,
        "USW00023174": dt.datetime(1931, 6, 1, tzinfo=UTC),
        "USW00094060": None,
    }
    # the last month of a station is not read: the file lags by source, by up to 3.5 years, so none has an end
    assert {span[1] for span in spans.values()} == {None}


def test_hourly_station_with_no_row_in_the_inventory_keeps_no_start(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station the inventory has no row for is listed with no start, so every window counts it."""
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    assert spans["AFA00409951"] == (None, None)
    assert len(spans) == 10


@pytest.mark.parametrize(
    ("start", "end", "read"),
    [
        # 1900: the stations that began by then, the one with no row and the USW ones that have no start
        ("1900-01-01", "1900-01-02", ["ACM00078861", "AFA00409951", "USW00003047", "USW00094060"]),
        # 2003: no inventory start is before 2005, but the two USW stations of the January 2005 cluster are read, as
        # their files have values from 2001
        (
            "2003-06-01",
            "2003-06-02",
            ["ACM00078861", "AFA00409951", "GMI0000EDDH", "USW00003047", "USW00023174", "USW00094060"],
        ),
        # 2020: the stations that began in 2025 or later are left out (none here); every other is read
        (
            "2020-06-01",
            "2020-06-02",
            [
                "ACM00078861",
                "AFA00409814",
                "AFA00409951",
                "AGM00060676",
                "AGM00060685",
                "ASN00073151",
                "GMI0000EDDH",
                "USW00003047",
                "USW00023174",
                "USW00094060",
            ],
        ),
        # November 2025: MONAHANS 6 ENE (USW00003047), whose last row of the file is June 2023, is read
        (
            "2025-11-15",
            "2025-11-16",
            [
                "ACM00078861",
                "AFA00409814",
                "AFA00409951",
                "AGM00060676",
                "AGM00060685",
                "ASN00073151",
                "GMI0000EDDH",
                "USW00003047",
                "USW00023174",
                "USW00094060",
            ],
        ),
    ],
)
def test_the_window_rule_leaves_out_hourly_stations_before_their_first_month_and_reads_them_after(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, start: str, end: str, read: list[str]
) -> None:
    """The rule counts and reads a station whose start is not after the window's end, and every one after (GH-4426)."""
    _serve(monkeypatch)
    stations = NoaaGhcnRequest(parameters=[("hourly", "data")], start=start, end=end, settings=default_settings).all()
    assert station_ids_read(stations) == read
    assert selected_station_count(stations) == len(read)


def test_hourly_stations_without_a_window_are_all_counted(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A request without a window has no cut, whatever the starts say."""
    _serve(monkeypatch)
    stations = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all()
    assert station_ids_read(stations) is None
    assert selected_station_count(stations) == 10


def test_the_search_by_id_does_not_read_the_hourly_inventory(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A search by WMO, WIGOS or ICAO id needs the list only: the 93 MB inventory holds no id (GH-4075)."""
    asked = _serve(monkeypatch)
    request = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings)
    df = request._stations_for_id_search()  # noqa: SLF001
    assert asked == ["ghcnh-station-list.csv"]
    assert df["start_timestamp"].null_count() == df.height
    assert df.height == 10


def test_the_hourly_inventory_is_read_once_for_the_list(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The inventory is read with the list of an hourly request, once."""
    asked = _serve(monkeypatch)
    NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all()
    assert asked == ["ghcnh-station-list.csv", "ghcnh-inventory.txt"]


def test_the_hourly_inventory_is_read_as_numbers_not_at_a_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """A count of five digits, the header or a ragged line breaks nothing: the numbers are read."""
    inventory = (
        HEADER
        + ghcnh_inventory_row("AAA00000001", 2020, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("AAA00000001", 2021, [0, 0, 12345, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + "AAA00000001 2022 1 2 3\n"
        + ghcnh_inventory_row("AAA00000001", 2023, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 0])
        + ghcnh_inventory_row("AAA00000002", 1999, [5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    )
    serve(monkeypatch, api, {"ghcnh-inventory": inventory.encode("utf8")})
    out = api.read_hourly_inventory(Settings(cache_disable=True))
    assert out.rows() == [("AAA00000001", dt.date(2021, 3, 1)), ("AAA00000002", dt.date(1999, 1, 1))]


# rows of `ghcnh-station-list.csv` and `ghcnh-inventory.txt` as NOAA publishes them (read 2026-12-01): COOP stations
# (USC...) have no row after December 2025 in the file, while their `_por.psv` files run to October 2026
COOP_STATION_LIST = (
    STATION_LIST.splitlines()[0] + "\n"
    "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
    "USC00405108,36.2291,-86.318,160.0,TN,LEBANON,,,,,US\n"
    "USC00476718,43.5306,-89.437,239.3,WI,PORTAGE WWTP,,,,,US\n"
    "USW00003047,31.6219,-102.8072,830.3,TX,MONAHANS 6 ENE,,,,,US\n"
)
COOP_INVENTORY = (
    HEADER + "USC00405108 1948      0     0     0     0     0     0     0     0   713   744   720   744\n"
    "USC00405108 2024      0  2718  2976  2880  2976  2880  2976  2976  2880  2976  2880  2976\n"
    "USC00405108 2025   2976  2688  2909  2880  2976  2880  2976  2976  2457     0     0     0\n"
    "USC00476718 1948      0     0     0     0     0     0     0   736   713   744   720   744\n"
    "USC00476718 2025   2976  2688  2976  2880  2976  2880  2976  2974  2880  2976  2870  2976\n"
    "GMI0000EDDH 1928      0     0     0    30     0     0     0     0     0     0     0     0\n"
    "GMI0000EDDH 2026   1477  1233     0     0     0     0     0     0     0     0     0     0\n"
    "USW00003047 2005    743   672   744   720   744   720   744   744   720   744   720   744\n"
    "USW00003047 2023   8928  7998  8928  8640  8916    49     0     0     0     0     0     0\n"
)


def test_a_station_the_file_stops_listing_early_is_read_for_a_recent_window(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """Stations the inventory ends in 2023 and 2025 are read for a window of 2025-11 and 2026-10 (GH-4569).

    MONAHANS 6 ENE's last row is June 2023, LEBANON's September 2025 and PORTAGE WWTP's December 2025, while their
    files report to 2026: the inventory gives a start and no station an end, so the rule, the name search and the
    two days of buffer keep them.
    """
    _serve(monkeypatch, COOP_INVENTORY, COOP_STATION_LIST)
    for start, end in (("2025-11-15", "2025-11-16"), ("2026-10-01", "2026-10-02")):
        request = NoaaGhcnRequest(parameters=[("hourly", "data")], start=start, end=end, settings=default_settings)
        assert station_ids_read(request.all()) == ["GMI0000EDDH", "USC00405108", "USC00476718", "USW00003047"]
        assert request.filter_by_name("PORTAGE WWTP").df["station_id"].to_list() == ["USC00476718"]
        assert request.filter_by_name("MONAHANS 6 ENE").df["station_id"].to_list() == ["USW00003047"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(b"", "empty", id="empty"),
        pytest.param(
            b"<html><body><h1>503 Service Unavailable</h1><p>Back at 2026-12-01 12:00</p></body></html>\n",
            "no inventory",
            id="outage-page",
        ),
        pytest.param(HEADER.encode(), "no row", id="header-only"),
        pytest.param(
            b"AAA00000001 2020      1     1     1     1     1     1     1     1     1     1     1     1\n",
            "no inventory",
            id="no-header",
        ),
        # a body that stops in the middle of the last line: with no newline, and with a newline but half a row
        pytest.param(INVENTORY.encode()[:-12], "cut off", id="cut-in-the-last-row"),
        pytest.param(INVENTORY.encode()[:-10].rstrip(b"0 ") + b"\n", "cut off", id="cut-after-a-field"),
    ],
)
def test_a_body_that_is_no_inventory_is_a_download_error_that_names_the_url(
    monkeypatch: pytest.MonkeyPatch, body: bytes, reason: str
) -> None:
    """An outage page with a 200, an empty body, a file without header or rows or one cut off is no inventory."""
    serve(monkeypatch, api, {"ghcnh-inventory": body})
    with pytest.raises(DownloadError, match=r"ghcnh-inventory\.txt") as excinfo:
        api.read_hourly_inventory(Settings(cache_disable=True))
    assert reason in str(excinfo.value)


def test_a_listing_failure_of_the_inventory_is_raised_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """A download that failed raises its own error, not the one of a body that is no inventory."""
    error = NoInternetError("No internet connection: could not reach https://www.ncei.noaa.gov/x")

    def download_file(*, url: str, **_: object) -> File:
        return File(url=url, content=error, status=0)

    monkeypatch.setattr(api, "download_file", download_file)
    with pytest.raises(NoInternetError):
        api.read_hourly_inventory(Settings(cache_disable=True))


def _count_parses(monkeypatch: pytest.MonkeyPatch, cached_at: list[float | None]) -> list[int]:
    """Serve the inventory as the cache would, a copy made at `cached_at[0]`, and count the slices that are parsed."""
    parsed = [0]
    original = api._first_months  # noqa: SLF001

    def first_months(lines: pl.DataFrame) -> pl.DataFrame:
        parsed[0] += 1
        return original(lines)

    def download_file(*, url: str, **_: object) -> File:
        return File(url=url, content=BytesIO(INVENTORY.encode("utf8")), status=200, cached_at=cached_at[0])

    monkeypatch.setattr(api, "_first_months", first_months)
    monkeypatch.setattr(api, "download_file", download_file)
    api._HOURLY_STARTS.clear()  # noqa: SLF001
    return parsed


def test_the_hourly_inventory_is_parsed_once_for_as_long_as_the_cached_copy_is_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A list built again in the process does not parse the file again; a new copy of it is parsed, and one is kept."""
    cached_at: list[float | None] = [1000.0]
    parsed = _count_parses(monkeypatch, cached_at)
    settings = Settings(cache_disable=False)
    first = api.read_hourly_inventory(settings)
    after_one = parsed[0]
    assert after_one > 0
    assert api.read_hourly_inventory(settings).equals(first)
    assert parsed[0] == after_one
    # a copy made later is another file
    cached_at[0] = 2000.0
    api.read_hourly_inventory(settings)
    assert parsed[0] == 2 * after_one
    # and what is kept does not grow: the key is the address, so the new copy replaced the old
    assert len(api._HOURLY_STARTS) == 1  # noqa: SLF001
    api._HOURLY_STARTS.clear()  # noqa: SLF001


def test_the_hourly_inventory_of_another_cache_dir_is_parsed_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A copy made at the same time in another cache directory is another file: the directory is part of the key."""
    parsed = _count_parses(monkeypatch, [1000.0])
    api.read_hourly_inventory(Settings(cache_disable=False, cache_dir=tmp_path / "one"))
    once = parsed[0]
    api.read_hourly_inventory(Settings(cache_disable=False, cache_dir=tmp_path / "two"))
    assert parsed[0] == 2 * once
    api._HOURLY_STARTS.clear()  # noqa: SLF001


def test_the_hourly_inventory_is_not_kept_where_the_cache_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """A body that is not held in the cache (`cached_at` None) is parsed every time and keeps nothing."""
    parsed = _count_parses(monkeypatch, [None])
    settings = Settings(cache_disable=True)
    api.read_hourly_inventory(settings)
    once = parsed[0]
    api.read_hourly_inventory(settings)
    assert parsed[0] == 2 * once
    assert not api._HOURLY_STARTS  # noqa: SLF001


def test_the_first_month_of_a_station_is_taken_across_the_slices_that_hold_its_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station's rows may lie in several slices of the file: the earliest first month wins."""
    inventory = (
        HEADER
        + ghcnh_inventory_row("AAA00000001", 2020, [0, 0, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2015, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3])
        + ghcnh_inventory_row("AAA00000001", 2018, [0, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2016, [0, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("AAA00000001", 2022, [0, 0, 0, 0, 0, 0, 0, 0, 9, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2014, [0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0])
    )
    serve(monkeypatch, api, {"ghcnh-inventory": inventory.encode("utf8")})
    expected = [("AAA00000001", dt.date(2018, 2, 1)), ("BBB00000002", dt.date(2014, 10, 1))]
    # every row in a slice of its own, and the rows of a station never in one slice
    assert api.read_hourly_inventory(Settings(cache_disable=True), slice_rows=1).rows() == expected
    assert api.read_hourly_inventory(Settings(cache_disable=True), slice_rows=2).rows() == expected
    assert api.read_hourly_inventory(Settings(cache_disable=True)).rows() == expected


def test_a_usw_station_of_the_january_2005_cluster_is_read_and_found_by_name_for_a_window_of_2003(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """USW00094060 WOLF POINT 29 ENE has temperatures from 2001-12-20 and an inventory that begins in 2005-01 (GH-4569).

    A start of 2005-01 would leave it out of a window of 2003, even named by id; a station of another kind that begins
    in January 2005 (TEMORA AIRPORT) is left out of it, as is a window of 2003 of a station that begins in 2008.
    """
    _serve(monkeypatch)
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data")], start="2003-06-01", end="2003-06-02", settings=default_settings
    )
    read = station_ids_read(request.all())
    assert read is not None
    assert "USW00094060" in read
    assert "ASN00073151" not in read
    assert "AGM00060676" not in read
    assert request.filter_by_name("WOLF POINT 29 ENE").df["station_id"].to_list() == ["USW00094060"]
    assert request.filter_by_station_id("USW00094060").df["station_id"].to_list() == ["USW00094060"]
    assert request.filter_by_name("TEMORA AIRPORT").df.is_empty()


def test_the_january_2005_exception_is_for_usw_stations_of_that_month_only() -> None:
    """The exception names the id and the month: another prefix or another first month keeps its start."""
    firsts = pl.DataFrame(
        {
            "station_id": ["USW00094060", "USW00023174", "ASN00073151", "USC00476718", "USW00094061"],
            "first_month": [
                dt.date(2005, 1, 1),
                dt.date(1931, 6, 1),
                dt.date(2005, 1, 1),
                dt.date(2005, 1, 1),
                dt.date(2005, 2, 1),
            ],
        }
    )
    out = api._starts_to_timestamps(firsts)  # noqa: SLF001
    assert dict(zip(out["station_id"], out["start_timestamp"], strict=True)) == {
        "USW00094060": None,
        "USW00023174": dt.datetime(1931, 6, 1),  # noqa: DTZ001
        "ASN00073151": dt.datetime(2005, 1, 1),  # noqa: DTZ001
        "USC00476718": dt.datetime(2005, 1, 1),  # noqa: DTZ001
        "USW00094061": dt.datetime(2005, 2, 1),  # noqa: DTZ001
    }
