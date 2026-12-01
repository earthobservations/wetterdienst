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


def _serve(monkeypatch: pytest.MonkeyPatch, inventory: str = INVENTORY) -> list[str]:
    """Serve the list and the inventory above, and return the names of the files asked for."""
    asked: list[str] = []

    def download_file(*, url: str, **_: object) -> File:
        asked.append(url.rsplit("/", 1)[-1])
        content = {"ghcnh-station-list.csv": STATION_LIST, "ghcnh-inventory.txt": inventory}[asked[-1]]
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
    assert spans["AGM00060685"] == (dt.datetime(2012, 1, 1, tzinfo=UTC), dt.datetime(2025, 11, 30, tzinfo=UTC))
    # a gap of years inside a record is no end, nor is a month of a single report
    assert spans["AGM00060676"] == (dt.datetime(2008, 7, 1, tzinfo=UTC), None)


def test_hourly_station_still_reporting_has_no_end_by_the_newest_month_of_the_inventory(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station whose last month is the newest of the file, or the month before it, has no end (GH-2643).

    The file was last modified 2026-10-21 and its newest month with reports is February 2026: by the calendar of
    2026-12-01 every station would have ended, and would leave every window a year after that.
    """
    _serve(monkeypatch)
    spans = _spans(NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings))
    # February 2026, the newest month, and January 2026, the month before it
    assert spans["GMI0000EDDH"][1] is None
    assert spans["USW00023174"][1] is None
    assert spans["AGM00060676"][1] is None
    # November 2025 is three months before it
    assert spans["AGM00060685"][1] == dt.datetime(2025, 11, 30, tzinfo=UTC)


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
    ("now", "ends"),
    [
        # a fresh inventory: the current month and the month before are still reporting, the one before that is not
        (dt.datetime(2026, 12, 15, tzinfo=UTC), {"current": None, "previous": None, "before": dt.date(2026, 10, 31)}),
        # the new year: the previous month is December
        (dt.datetime(2027, 1, 3, tzinfo=UTC), {"current": None, "previous": None, "before": dt.date(2026, 10, 31)}),
    ],
)
def test_hourly_end_of_a_fresh_inventory_is_the_current_or_previous_month(
    now: dt.datetime, ends: dict[str, dt.date | None]
) -> None:
    """Where the inventory is current the rule is the issue's: no end for the current month or the one before."""
    this_month = (now.year, now.month)
    previous = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    # the current month is the newest of the inventory, so the calendar and the inventory agree
    months = _months(
        {
            "current": [(2020, 1), this_month],
            "previous": [(2020, 1), previous],
            "before": [(2020, 1), (2026, 10)],
        }
    )
    out = api._months_to_timestamps(months, now)  # noqa: SLF001
    given = dict(zip(out["station_id"], out["end_timestamp"], strict=True))
    assert {key: None if value is None else value.date() for key, value in given.items()} == ends


def test_hourly_end_is_never_judged_by_a_month_that_has_not_come() -> None:
    """The newest month of an inventory is capped at the current month, so a row in the future ends no station."""
    months = _months({"future": [(2020, 1), (2027, 6)], "old": [(2020, 1), (2026, 10)]})
    out = api._months_to_timestamps(months, dt.datetime(2026, 12, 1, tzinfo=UTC))  # noqa: SLF001
    given = dict(zip(out["station_id"], out["end_timestamp"], strict=True))
    assert given["future"] is None
    # October is two months before December: the cap holds the newest at December, so it ends
    assert given["old"] == dt.datetime(2026, 10, 31, tzinfo=None)  # noqa: DTZ001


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
        # 2025-12-15: BIDON 5 ended 2025-11-30, a month before, within the lag of a year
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
