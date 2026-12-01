# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the record span NOAA GHCN hourly stations take from `ghcnh-inventory.txt` (GH-4569)."""

import datetime as dt
from io import BytesIO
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

# rows of `ghcnh-station-list.csv` as NOAA publishes it (read 2026-12-01); AFA00409951 has no row in the stub's
# inventory, which no station of the real list lacks
STATION_LIST = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD   ANTIGUA (AUX.,,,78861,,AG\n"
    "AFA00409814,32.9,68.5,2141.2,,SUPER FOB,,,,,AF\n"
    "AFA00409951,30.283,62.033,550.0,,CHAR-BURJACK,,,,,AF\n"
    "AGM00060676,23.4833,11.2333,912.0,,IN-EZZANE,,,60676,,DZ\n"
    "AGM00060685,22.3167,1.1167,392.0,,BIDON 5,,,60685,,DZ\n"
    "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
    "USW00023174,33.9381,-118.3867,29.6,CA,LOS ANGELES INTL AP,,,72295,KLAX,US\n"
)

# rows of `ghcnh-inventory.txt` as NOAA publishes it (read 2026-12-01, the file last modified 2026-10-21): the number
# of reports of each month of a year. The newest month with reports of the whole file is February 2026. The years a
# station has no row for are left out of this copy where they change nothing (the first, the last and the gaps of
# a record are all there)
INVENTORY = (
    "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
    # one report in August 2007 is the last month: it counts as a month with reports
    "ACM00078861 1893      0     0    57    54    57    55    57    56    56    57    54    55\n"
    "ACM00078861 1900     57    52    58    53    54    35     0     0     0     0     0     0\n"
    "ACM00078861 2007      0     0     0     0     0     0     0     1     0     0     0     0\n"
    # a record of two years that stops in June 2013
    "AFA00409814 2012      0     0     0     0     32   675   647   683   649   595   314     0\n"
    "AFA00409814 2013    690   660   737   620   849   656     0     0     0     0     0     0\n"
    # a station that reports again after eight years, with one report in January 2026, the month before the newest
    "AGM00060676 2008      0     0     0     0     0     0     21   311   622   742   720   737\n"
    "AGM00060676 2012    740   688   723   693   735   719   740   725   688   710   705   303\n"
    "AGM00060676 2019    135     0     0     0     0     0     0     0     0     0     0     0\n"
    "AGM00060676 2026      1     0     0     0     0     0     0     0     0     0     0     0\n"
    # the last report is in November 2025, three months before the newest of the file: it has stopped
    "AGM00060685 2012     59    53     7     0     0     0   667   625   640   640   637   688\n"
    "AGM00060685 2025    503   483   605   596   601   603   664   460   490   608    50     0\n"
    # April 1928 is the first month (a year may begin with months of none), February 2026 the newest of the file
    "GMI0000EDDH 1928      0     0     0    30     0     0     0     0     0     0     0     0\n"
    "GMI0000EDDH 2025   2217  1978  2204  2155  2228  2133  2215  2120  2046  1839  1434  1488\n"
    "GMI0000EDDH 2026   1477  1233     0     0     0     0     0     0     0     0     0     0\n"
    "USW00023174 2025   1076  1176  1171  1060  1155  1120  1150  1046  1030  1134  1231  1240\n"
    "USW00023174 2026   1096   896     0     0     0     0     0     0     0     0     0     0\n"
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


def test_hourly_stations_have_the_span_of_the_months_with_reports(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station starts on the first day of its first month with a report and ends on the last day of its last."""
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    assert spans["GMI0000EDDH"][0] == dt.datetime(1928, 4, 1, tzinfo=UTC)
    assert spans["ACM00078861"] == (dt.datetime(1893, 3, 1, tzinfo=UTC), dt.datetime(2007, 8, 31, tzinfo=UTC))
    assert spans["AFA00409814"] == (dt.datetime(2012, 5, 1, tzinfo=UTC), dt.datetime(2013, 6, 30, tzinfo=UTC))
    assert spans["AGM00060685"] == (dt.datetime(2012, 1, 1, tzinfo=UTC), None)
    # a gap of years inside a record is no end, nor is a month of a single report
    assert spans["AGM00060676"] == (dt.datetime(2008, 7, 1, tzinfo=UTC), None)


def test_hourly_station_has_an_end_only_where_it_is_long_closed(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station has an end where its last month is two years or more before the newest of the file, else none.

    The file was last modified 2026-10-21 and its newest month with reports is February 2026, and it lags by source:
    none of the 1,949 USC (COOP) stations has a row after December 2025, though their files run to October 2026.
    """
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    # February and January 2026, and November 2025: three months before the newest, still no end
    assert spans["GMI0000EDDH"][1] is None
    assert spans["USW00023174"][1] is None
    assert spans["AGM00060676"][1] is None
    assert spans["AGM00060685"][1] is None
    # 2013 and 2007 are 12 and 18 years before it
    assert spans["AFA00409814"][1] == dt.datetime(2013, 6, 30, tzinfo=UTC)
    assert spans["ACM00078861"][1] == dt.datetime(2007, 8, 31, tzinfo=UTC)


def _months(inventory: dict[str, list[tuple[int, int]]]) -> pl.DataFrame:
    """Give the first and last month of stations, from the (year, month) of each, as dates."""
    return pl.DataFrame(
        {
            "station_id": list(inventory),
            "first_month": [dt.date(*months[0], 1) for months in inventory.values()],
            "last_month": [dt.date(*months[1], 1) for months in inventory.values()],
        }
    )


@pytest.mark.parametrize(
    ("months_before", "end"),
    [
        (0, None),
        (1, None),
        (23, None),
        # exactly two years before the newest month: closed
        (24, dt.datetime(2024, 2, 29)),  # noqa: DTZ001
        (25, dt.datetime(2024, 1, 31)),  # noqa: DTZ001
    ],
)
def test_hourly_end_is_set_two_years_before_the_newest_month(months_before: int, end: dt.datetime | None) -> None:
    """A station 1 and 23 months before the newest month has no end, one 24 and 25 months before it has."""
    # the newest month is February 2026, the station's last month is `months_before` earlier
    year, month = divmod(2026 * 12 + 1 - months_before, 12)
    months = _months({"newest": [(2020, 1), (2026, 2)], "station": [(2020, 1), (year, month + 1)]})
    out = api._months_to_timestamps(months, dt.datetime(2026, 12, 1, tzinfo=UTC))  # noqa: SLF001
    given = dict(zip(out["station_id"], out["end_timestamp"], strict=True))
    assert given["newest"] is None
    assert given["station"] == end


def test_hourly_end_is_never_judged_by_a_month_that_has_not_come() -> None:
    """The newest month of an inventory is capped at the current month, so a row in the future ends no station."""
    months = _months(
        {"future": [(2020, 1), (2027, 6)], "old": [(2020, 1), (2024, 12)], "recent": [(2020, 1), (2025, 1)]}
    )
    out = api._months_to_timestamps(months, dt.datetime(2026, 12, 1, tzinfo=UTC))  # noqa: SLF001
    given = dict(zip(out["station_id"], out["end_timestamp"], strict=True))
    assert given["future"] is None
    # December 2024 is two years before the December 2026 that the cap holds the newest at, January 2025 is not
    assert given["old"] == dt.datetime(2024, 12, 31, tzinfo=None)  # noqa: DTZ001
    assert given["recent"] is None


def test_hourly_station_with_no_row_in_the_inventory_keeps_no_span(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station the inventory has no row for is listed with no start and no end, so every window counts it."""
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    assert spans["AFA00409951"] == (None, None)
    assert len(spans) == 7


@pytest.mark.parametrize(
    ("start", "end", "read"),
    [
        # 2020: the stations that began in 2025 (Los Angeles) or ended in 2013 or before (Super FOB, Antigua) have no
        # reports around it; the station that has no row in the inventory stays
        ("2020-06-01", "2020-06-02", ["AFA00409951", "AGM00060676", "AGM00060685", "GMI0000EDDH"]),
        # 2025-12-15: BIDON 5 stopped being listed in November 2025, which is no end
        (
            "2025-12-15",
            "2025-12-16",
            ["AFA00409951", "AGM00060676", "AGM00060685", "GMI0000EDDH", "USW00023174"],
        ),
        # 1950: only the stations that began by then, and the one with no span
        ("1950-01-01", "1950-01-02", ["ACM00078861", "AFA00409951", "GMI0000EDDH"]),
    ],
)
def test_the_window_rule_leaves_out_hourly_stations_with_no_reports_around_the_window(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, start: str, end: str, read: list[str]
) -> None:
    """The rule counts and reads a station whose span can have values in the window, and no other (GH-4426)."""
    _serve(monkeypatch)
    stations = NoaaGhcnRequest(parameters=[("hourly", "data")], start=start, end=end, settings=default_settings).all()
    assert station_ids_read(stations) == read
    assert selected_station_count(stations) == len(read)


def test_hourly_stations_without_a_window_are_all_counted(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A request without a window has no cut, whatever the spans say."""
    _serve(monkeypatch)
    stations = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all()
    assert station_ids_read(stations) is None
    assert selected_station_count(stations) == 7


def test_the_search_by_id_does_not_read_the_hourly_inventory(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A search by WMO, WIGOS or ICAO id needs the list only: the 93 MB inventory holds no id (GH-4075)."""
    asked = _serve(monkeypatch)
    request = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings)
    df = request._stations_for_id_search()  # noqa: SLF001
    assert asked == ["ghcnh-station-list.csv"]
    assert df["start_timestamp"].null_count() == df.height
    assert df.height == 7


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
        "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
        + ghcnh_inventory_row("AAA00000001", 2020, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("AAA00000001", 2021, [0, 0, 12345, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + "AAA00000001 2022 1 2 3\n"
        + ghcnh_inventory_row("AAA00000001", 2023, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 0])
        + ghcnh_inventory_row("AAA00000002", 1999, [5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    )
    serve(monkeypatch, api, {"ghcnh-inventory": inventory.encode("utf8")})
    out = api.read_hourly_inventory(Settings(cache_disable=True))
    assert out.rows() == [
        ("AAA00000001", dt.date(2021, 3, 1), dt.date(2023, 11, 1)),
        ("AAA00000002", dt.date(1999, 1, 1), dt.date(1999, 1, 1)),
    ]


# rows of `ghcnh-station-list.csv` and `ghcnh-inventory.txt` as NOAA publishes them (read 2026-12-01): COOP stations
# (USC...) have no row after December 2025 in the file, while their `_por.psv` files run to October 2026
COOP_STATION_LIST = (
    STATION_LIST.splitlines()[0] + "\n"
    "ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD   ANTIGUA (AUX.,,,78861,,AG\n"
    "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
    "USC00405108,36.2291,-86.318,160.0,TN,LEBANON,,,,,US\n"
    "USC00476718,43.5306,-89.437,239.3,WI,PORTAGE WWTP,,,,,US\n"
)
COOP_INVENTORY = (
    INVENTORY.splitlines()[0]
    + "\n"
    + (
        # the first and the last year of each COOP station (the years between have reports in every month)
        "USC00405108 1948      0     0     0     0     0     0     0     0   713   744   720   744\n"
        "USC00405108 2024      0  2718  2976  2880  2976  2880  2976  2976  2880  2976  2880  2976\n"
        "USC00405108 2025   2976  2688  2909  2880  2976  2880  2976  2976  2457     0     0     0\n"
        "USC00476718 1948      0     0     0     0     0     0     0   736   713   744   720   744\n"
        "USC00476718 2025   2976  2688  2976  2880  2976  2880  2976  2974  2880  2976  2870  2976\n"
        # the newest month of the file
        "GMI0000EDDH 1928      0     0     0    30     0     0     0     0     0     0     0     0\n"
        "GMI0000EDDH 2026   1477  1233     0     0     0     0     0     0     0     0     0     0\n"
        "ACM00078861 1893      0     0    57    54    57    55    57    56    56    57    54    55\n"
        "ACM00078861 2007      0     0     0     0     0     0     0     1     0     0     0     0\n"
    )
)


def test_a_station_the_file_stops_listing_early_is_still_read_for_a_recent_window(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The COOP stations the inventory ends in 2025 are read for October 2026, as their files run to it (GH-4569).

    LEBANON's last month is September 2025 and PORTAGE WWTP's December 2025, five and fourteen months before the
    newest month of the file: no end, so the rule, the name search and the two days of buffer all keep them.
    """
    _serve(monkeypatch, COOP_INVENTORY, COOP_STATION_LIST)
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data")], start="2026-10-01", end="2026-10-02", settings=default_settings
    )
    stations = request.all()
    spans = _spans(request)
    assert spans["USC00405108"][1] is None
    assert spans["USC00476718"][1] is None
    # ANTIGUA stopped in 2007: out of the window
    assert station_ids_read(stations) == ["GMI0000EDDH", "USC00405108", "USC00476718"]
    assert request.filter_by_name("PORTAGE WWTP").df["station_id"].to_list() == ["USC00476718"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(b"", "empty", id="empty"),
        pytest.param(
            b"<html><body><h1>503 Service Unavailable</h1><p>Back at 2026-12-01 12:00</p></body></html>\n",
            "no inventory",
            id="outage-page",
        ),
        pytest.param(
            b"GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n",
            "no row",
            id="header-only",
        ),
        pytest.param(
            b"AAA00000001 2020      1     1     1     1     1     1     1     1     1     1     1     1\n",
            "no inventory",
            id="no-header",
        ),
    ],
)
def test_a_body_that_is_no_inventory_is_a_download_error_that_names_the_url(
    monkeypatch: pytest.MonkeyPatch, body: bytes, reason: str
) -> None:
    """An outage page with a 200, an empty body or a file without header or rows is no inventory, never no spans."""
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
    original = api._month_bounds  # noqa: SLF001

    def month_bounds(lines: pl.DataFrame) -> pl.DataFrame:
        parsed[0] += 1
        return original(lines)

    def download_file(*, url: str, **_: object) -> File:
        return File(url=url, content=BytesIO(INVENTORY.encode("utf8")), status=200, cached_at=cached_at[0])

    monkeypatch.setattr(api, "_month_bounds", month_bounds)
    monkeypatch.setattr(api, "download_file", download_file)
    api._HOURLY_SPANS.clear()  # noqa: SLF001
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
    # and what is kept does not grow
    assert len(api._HOURLY_SPANS) == 1  # noqa: SLF001
    api._HOURLY_SPANS.clear()  # noqa: SLF001


def test_the_hourly_inventory_is_not_kept_where_the_cache_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """A body that is not held in the cache (`cached_at` None) is parsed every time and keeps nothing."""
    parsed = _count_parses(monkeypatch, [None])
    settings = Settings(cache_disable=True)
    api.read_hourly_inventory(settings)
    once = parsed[0]
    api.read_hourly_inventory(settings)
    assert parsed[0] == 2 * once
    assert not api._HOURLY_SPANS  # noqa: SLF001


def test_the_first_and_last_month_of_a_station_are_taken_across_the_slices_that_hold_its_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station's rows may lie in several slices of the file: the earliest first month and the latest last win."""
    inventory = (
        "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
        + ghcnh_inventory_row("AAA00000001", 2020, [0, 0, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2015, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3])
        + ghcnh_inventory_row("AAA00000001", 2018, [0, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2016, [0, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 0])
        + ghcnh_inventory_row("AAA00000001", 2022, [0, 0, 0, 0, 0, 0, 0, 0, 9, 0, 0, 0])
        + ghcnh_inventory_row("BBB00000002", 2014, [0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0])
    )
    serve(monkeypatch, api, {"ghcnh-inventory": inventory.encode("utf8")})
    expected = [
        ("AAA00000001", dt.date(2018, 2, 1), dt.date(2022, 9, 1)),
        ("BBB00000002", dt.date(2014, 10, 1), dt.date(2016, 5, 1)),
    ]
    # every row in a slice of its own, and the rows of a station never in one slice
    assert api.read_hourly_inventory(Settings(cache_disable=True), slice_rows=1).rows() == expected
    assert api.read_hourly_inventory(Settings(cache_disable=True), slice_rows=2).rows() == expected
    assert api.read_hourly_inventory(Settings(cache_disable=True)).rows() == expected
