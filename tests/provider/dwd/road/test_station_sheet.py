# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The station list of `dwd/road`: the sheet found by its header, and the group taken from the latest reports (GH-4633).

DWD saved a different workbook on 2026-12-04, with no `Tabelle1`, no group and no flag for a station out of operation.
The stations are the rows of its sheet `Gesamt` whose id is in one of the 12 newest reports of a group directory, which
names the group. The groups are the directories of the root. The old layout still reads, in case DWD brings it back.
"""

import contextvars
import logging
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import polars as pl
import pytest
from aiohttp import ClientResponseError

from tests.conftest import BUFR_AVAILABLE
from tests.provider.dwd.road import stub_workbook as stubs
from wetterdienst import Settings
from wetterdienst.exceptions import (
    BufrReaderMissingError,
    DownloadError,
    MetaFileFormatError,
    ProviderRateLimitError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.dwd.road import DwdRoadRequest
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.util import eccodes
from wetterdienst.util.network import File
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

pytest.importorskip("xlsxwriter")
pytest.importorskip("fastexcel")

# the station list takes the group of a station from the latest reports, which are BUFR: decoding one needs the
# reader
requires_bufr = pytest.mark.skipif(not BUFR_AVAILABLE, reason="eccodes and pdbufr required")

_OLD_HEADER = list(DwdRoadRequest._column_mapping)  # noqa: SLF001
_OLD_STATION = {
    "Kennung": "A006",
    "GMA-Name": "Boeglum ",
    "Bundesland  ": "SH",
    "Straße / Fahrtrichtung": "L5S",
    "Strecken-kilometer 100 m": "2",
    'Streckentyp (Register "Typen")': "1",
    'Streckenlage (Register "Typen")': "2",
    'Streckenbelag (Register "Typen")': "1",
    "Breite (Dezimalangabe)": "54,8892",
    "Länge (Dezimalangabe)": "8,9087",
    "Höhe in m über NN": "2",
    "GDS-Verzeichnis": "KK",
    # an empty cell is a null in a real workbook, which the filter on `x` does not keep: the cell holds a mark
    "außer Betrieb (gemeldet)": "-",
}
_OLD_SHEET = pl.DataFrame([_OLD_STATION], schema=dict.fromkeys(_OLD_HEADER, pl.String))
# a workbook none of whose sheets is the list: some of its columns, as `Gesamt` has them, and a legend
_OTHER_SHEETS = {
    "Gesamt": pl.DataFrame({"Kennung": ["A006"], "Name": ["Boeglum"], "Breite": ["54.889156"], "Länge": ["8.908735"]}),
    "Typen": pl.DataFrame({"Streckentyp:": ["A: 1= freie Strecke"]}),
}
_Directories = dict[str, dict[str, bytes | int | Exception]]
_BOTH: _Directories = {
    "HJ": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT)},
    "LH": {stubs.LH_REPORT: stubs.report(stubs.LH_REPORT)},
}
_HJ = stubs.report(stubs.HJ_REPORT)
_LH = stubs.report(stubs.LH_REPORT)


def _dated(family: str, state: str, minutes: int) -> str:
    """Name a dated report as DWD does, `minutes` after 2026-12-06 00:00 (`..._DWKK_061700-2612061700-SH---bin`)."""
    hhmm = f"{minutes // 60:02d}{minutes % 60:02d}"
    return f"swis2-ISXD70_{family}_{hhmm}00-261206{hhmm}-{state}---bin"


@pytest.fixture(autouse=True)
def _no_ids_of_reports_kept() -> None:
    """Start each test with no ids of a report kept in process, so that the count of decodes is the test's own."""
    with road_api._REPORT_IDS_LOCK:  # noqa: SLF001
        road_api._REPORT_IDS.clear()  # noqa: SLF001


def _workbook(sheets: dict[str, pl.DataFrame | None]) -> bytes:
    """Write a workbook of the sheets given, a sheet that is `None` with nothing in it."""
    import xlsxwriter  # noqa: PLC0415

    out = BytesIO()
    with xlsxwriter.Workbook(out, {"in_memory": True}) as workbook:
        for name, frame in sheets.items():
            if frame is None:
                workbook.add_worksheet(name)
            else:
                frame.write_excel(workbook=workbook, worksheet=name)
    return out.getvalue()


def _read(
    monkeypatch: pytest.MonkeyPatch,
    sheets: dict[str, pl.DataFrame | None],
    directories: _Directories | None = None,
    **served: object,
) -> tuple[pl.DataFrame, stubs.Asked]:
    """Read the stations from a workbook of the sheets given, as the real read, with the group directories served."""
    body = _workbook(sheets)
    monkeypatch.setattr(road_api, "download_file", lambda *, url, **_: File(url=url, content=BytesIO(body), status=200))
    asked = stubs.serve_reports(monkeypatch, directories or {}, **served)  # ty: ignore[invalid-argument-type]
    request = DwdRoadRequest(parameters=[("15_minutes", "data")], settings=Settings(cache_disable=True))
    return request.all().df, asked


def _stations(
    monkeypatch: pytest.MonkeyPatch,
    sheets: dict[str, pl.DataFrame | None],
    directories: _Directories | None = None,
) -> pl.DataFrame:
    """Read the stations and give them."""
    return _read(monkeypatch, sheets, directories)[0]


# the old layout, as it was read before 2026-12-04


@pytest.mark.parametrize("name", ["Tabelle1", "Stationen"])
def test_the_old_layout_is_read_whatever_the_sheet_is_called(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """A workbook of the old header reads as it did under `Tabelle1`, with no report asked for: its group is in it."""
    df = _stations(monkeypatch, {name: _OLD_SHEET})
    assert df.select("station_id", "name", "latitude", "longitude", "station_group", "road_sector").rows() == [
        ("A006", "Boeglum", 54.8892, 8.9087, "KK", "2"),
    ]


def test_the_old_layout_needs_no_bufr_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The old sheet gives the group, so `stations` does not decode a report and does not ask for the extra."""
    monkeypatch.setattr(eccodes, "bufr_is_available", lambda: False)
    assert _stations(monkeypatch, {"Tabelle1": _OLD_SHEET}).get_column("station_id").to_list() == ["A006"]


def test_the_sheet_with_the_old_header_is_found_among_others(monkeypatch: pytest.MonkeyPatch) -> None:
    """The header is looked for on every sheet, so another sheet in front of it does not matter."""
    sheets = {**_OTHER_SHEETS, "Liste": _OLD_SHEET, "Hinweise": pl.DataFrame({"Hinweis": ["x"]})}
    assert _stations(monkeypatch, sheets).get_column("station_id").to_list() == ["A006"]


# the layout of 2026-12-04


@requires_bufr
def test_the_new_layout_takes_the_group_from_the_directory_a_report_is_read_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station is listed with the group of the directory of the report it is in, not the name of the file."""
    df = _stations(monkeypatch, stubs.sheets(), _BOTH)
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)
    groups = df.group_by("station_group").agg(pl.col("station_id").sort()).sort("station_group").rows()
    # `HJ` holds `DWKK_LATEST-HH`, and its stations are `HJ`'s, as `LH`'s are `LH`'s
    assert groups == [("HJ", stubs.HJ_IDS), ("LH", stubs.LH_IDS)]
    assert df.row(by_predicate=pl.col("station_id").eq("C500"), named=True) == {
        "resolution": "15_minutes",
        "dataset": "data",
        "station_id": "C500",
        "start_timestamp": None,
        "end_timestamp": None,
        "latitude": 53.574221,
        "longitude": 9.83526,
        "elevation": 26.0,
        "name": "Am Botterbarg",
        "region": "HH",
        "wmo_id": None,
        "wigos_id": None,
        "icao_id": None,
        "station_group": "HJ",
        "road_name": "B431x",
        "road_sector": None,
        "road_type": 1,
        "road_surface_type": 1,
        "road_surroundings_type": None,
    }


@requires_bufr
def test_a_station_that_reports_in_no_group_is_not_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    """`A006`, `C919` and `Q496` are in the sheet and in no report read: they are not listed."""
    df = _stations(monkeypatch, stubs.sheets(), _BOTH)
    assert {"A006", "C919", "Q496"}.isdisjoint(df.get_column("station_id"))


@requires_bufr
def test_a_station_in_a_report_and_not_in_the_sheet_is_not_listed_and_is_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The sheet gives the position, so a station it lacks cannot be listed; the log says which."""
    rows = [row for row in stubs.GESAMT_ROWS if row[0] != "O941"]
    with caplog.at_level(logging.INFO, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(rows), _BOTH)
    assert "O941" not in df.get_column("station_id")
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS) - 1
    assert "1 stations report and are not in the station list of DWD" in caplog.text
    assert "['O941']" in caplog.text


@pytest.mark.parametrize(
    ("station_id", "latitude", "longitude"),
    [("C919", 53.435656, 9.927194), ("Q496", 48.671356, 9.980817), ("C500", 53.574221, 9.83526)],
)
@requires_bufr
def test_the_coordinates_are_read_with_a_decimal_comma_and_with_a_point(
    monkeypatch: pytest.MonkeyPatch,
    station_id: str,
    latitude: float,
    longitude: float,
) -> None:
    """DWD writes the position of `C919` and `Q496` with a comma, of `C500` with a point, in one sheet."""
    groups = pl.DataFrame(
        {"station_id": ["C919", "Q496", "C500"], "station_group": ["FN", "FN", "HJ"]},
    )
    monkeypatch.setattr(DwdRoadRequest, "_station_groups", lambda _self: groups)
    df = _stations(monkeypatch, stubs.sheets())
    assert df.row(by_predicate=pl.col("station_id").eq(station_id), named=True)["latitude"] == latitude
    assert df.row(by_predicate=pl.col("station_id").eq(station_id), named=True)["longitude"] == longitude


@requires_bufr
def test_the_sheet_export_is_not_taken_for_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """`Export` has `Kennung`, `Name` and a copy of the old header as its first row, and in front of `Gesamt`."""
    sheets = stubs.sheets()
    sheets = {"Export": sheets["Export"], "Gesamt": sheets["Gesamt"]}
    df = _stations(monkeypatch, sheets, _BOTH)
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)
    assert "Kennung" not in df.get_column("station_id")


@requires_bufr
def test_the_new_layout_is_found_on_a_sheet_of_any_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """The header is the key, so `Gesamt` could be called anything."""
    sheets = {"Liste": stubs.sheets()["Gesamt"], "Typen": _OTHER_SHEETS["Typen"]}
    assert _stations(monkeypatch, sheets, _BOTH).height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)


@requires_bufr
def test_a_cell_with_blanks_round_the_id_the_position_or_the_height_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """DWD writes `' 50,361077'` for `H417` and `H452`: the blanks are no part of a number, and the id is the same."""
    rows = [
        (" C500 ", "Am Botterbarg", "1", "1", " 53,574221", "9.83526 ", " 26 ", None, None, "HH", "HH", "B431x", "x")
        if row[0] == "C500"
        else row
        for row in stubs.GESAMT_ROWS
    ]
    df = _stations(monkeypatch, stubs.sheets(rows), _BOTH)
    station = df.row(by_predicate=pl.col("station_id").eq("C500"), named=True)
    assert (station["latitude"], station["longitude"], station["elevation"]) == (53.574221, 9.83526, 26.0)


@requires_bufr
def test_a_workbook_with_an_empty_sheet_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sheet with nothing in it is no reason to read none: `read_excel` raises for it unless it is told not to."""
    sheets = {"Leer": None, **stubs.sheets(), "Auch leer": None}
    assert _stations(monkeypatch, sheets, _BOTH).height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)
    assert _stations(monkeypatch, {"Leer": None, "Tabelle1": _OLD_SHEET}).get_column("station_id").to_list() == ["A006"]


def test_a_workbook_of_empty_sheets_only_is_the_error_of_a_workbook_without_the_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing to read is told as the other workbooks that are no list are, naming the sheets."""
    with pytest.raises(MetaFileFormatError, match=r"sheets \['Leer'\]"):
        _stations(monkeypatch, {"Leer": None})


# the reports of the group directories


@requires_bufr
def test_the_groups_are_the_directories_of_the_root_and_not_the_members_of_the_enum(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`SD` (new in the enum) and `ZZ` (in none) are read, and `quality-assured`, which is no group, is not."""
    directories: _Directories = {"SD": {stubs.HJ_REPORT: _HJ}, "ZZ": {stubs.LH_REPORT: _LH}}
    with caplog.at_level(logging.INFO, logger=road_api.__name__):
        df, asked = _read(monkeypatch, stubs.sheets(), directories, empty=("HS",))
    assert df.group_by("station_group").len().sort("station_group").rows() == [
        ("SD", len(stubs.HJ_IDS)),
        ("ZZ", len(stubs.LH_IDS)),
    ]
    assert not any("quality-assured" in url for url in asked.listings)
    assert sorted(url.rsplit("/", 2)[-2] for url in asked.listings[1:]) == ["HS", "SD", "ZZ"]
    assert "The groups ['ZZ'] are no member of DwdRoadStationGroup" in caplog.text


def test_the_enum_has_the_groups_of_the_root_and_the_members_that_left_it() -> None:
    """A member is never removed (`DF`, `LF`, `SF` and `XX` left the root), and a directory that is none is a group."""
    group = road_api.DwdRoadStationGroup
    assert {"JO", "KA", "LV", "MK", "NI", "RP", "SD", "SH"} <= {member.value for member in group}
    assert {"DF", "LF", "SF", "XX"} <= {member.value for member in group}
    assert group("ZZ") is group("ZZ")
    assert group("ZZ").value == "ZZ"
    with pytest.raises(ValueError, match="not a valid"):
        group("quality-assured")


@requires_bufr
def test_a_directory_that_lists_no_report_lists_no_station_and_is_told(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`HS`, `JH`, ... list nothing today, and `LH` here only a file that is no report: neither gives a station."""
    directories: _Directories = {"HJ": {stubs.HJ_REPORT: _HJ}, "LH": {"README.txt": _LH}}
    with caplog.at_level(logging.INFO, logger=road_api.__name__):
        df, asked = _read(monkeypatch, stubs.sheets(), directories, empty=("DF", "HS"))
    assert df.get_column("station_group").unique().to_list() == ["HJ"]
    assert asked.reports == [f"{road_api._REPORTS_URL}HJ/{stubs.HJ_REPORT}"]  # noqa: SLF001
    assert "No report in LH, so it lists no station" in caplog.text
    assert "No report in DF, so it lists no station (it may be temporarily unavailable)" in caplog.text
    assert "No report in HS, so it lists no station\n" in caplog.text + "\n"


@requires_bufr
def test_the_stations_of_a_group_are_those_of_its_newest_reports_together(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An id that is only in an older report is listed: a station that missed the newest one is still there.

    `LATEST` is the newest dated report again and is not read where there is a dated one. The reports of one group
    overlap, which is no station in two groups.
    """
    directories: _Directories = {
        "HJ": {
            "swis2-ISXD70_DWKK_LATEST-HH---bin": _HJ,
            _dated("DWKK", "HH", 60): _HJ,
            _dated("DWKK", "HH", 45): _HJ,  # the same stations as the newest: the reports of a group overlap
            _dated("DWKK", "HH", 30): _LH,  # the stations of `LH` are only in the oldest report
        },
    }
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df, asked = _read(monkeypatch, stubs.sheets(), directories)
    assert df.group_by("station_group").agg(pl.col("station_id").sort()).rows() == [
        ("HJ", sorted(stubs.HJ_IDS + stubs.LH_IDS)),
    ]
    assert [url.rsplit("/", 1)[-1] for url in asked.reports] == [_dated("DWKK", "HH", m) for m in (30, 45, 60)]
    assert "more than one group" not in caplog.text


@requires_bufr
def test_twelve_reports_are_read_for_each_family_of_files_and_no_more(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 12 newest dated reports of each family are read, `LATEST` not: of two families of `FN`, 24 files of 40."""
    files: dict[str, bytes | int | Exception] = {}
    for family, state, body in (("DWFN", "BY", _HJ), ("DWNB", "NB", _LH)):
        files[f"swis2-ISXD70_{family}_LATEST-{state}---bin"] = body
        files.update({_dated(family, state, minute * 15): body for minute in range(19)})
    df, asked = _read(monkeypatch, stubs.sheets(), {"FN": files})
    assert len(asked.reports) == 24
    names = [url.rsplit("/", 1)[-1] for url in asked.reports]
    for family, state in (("DWFN", "BY"), ("DWNB", "NB")):
        mine = [name for name in names if f"_{family}_" in name]
        assert sorted(mine) == [_dated(family, state, minute * 15) for minute in range(7, 19)]
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)


def test_the_newest_reports_are_told_by_family_and_stamp() -> None:
    """The choice of the files: the newest 12 dated ones, `LATEST` (the newest again) only where there is none."""
    pick = road_api._newest_reports  # noqa: SLF001
    base = "https://x/KK/"
    dated = [base + _dated("DWKK", "SH", minute) for minute in range(0, 20 * 15, 15)]
    latest = base + "swis2-ISXD70_DWKK_LATEST-SH---bin"
    assert pick([latest, *reversed(dated)]) == dated[-12:]
    assert pick(dated) == dated[-12:]
    assert pick([latest]) == [latest]
    assert pick([latest, dated[0]]) == [dated[0]]
    assert pick([base + "README.txt", base + "swis2-ISXD70_DWKK_LATEST"]) == []
    assert pick([]) == []


@requires_bufr
def test_a_group_that_publishes_two_families_gives_the_stations_of_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """`FN` publishes `DWFN_LATEST-BY` and `DWNB_LATEST-NB`: the group is read from both."""
    directories: _Directories = {
        "FN": {"swis2-ISXD70_DWFN_LATEST-BY---bin": _HJ, "swis2-ISXD70_DWNB_LATEST-NB---bin": _LH},
    }
    df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["FN"]
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)


@requires_bufr
def test_a_station_that_reports_in_two_groups_is_listed_once_with_the_first(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`MC` and `MK` hold the same stations today; the first group by name is taken and the log says so."""
    directories: _Directories = {"MK": {stubs.HJ_REPORT: _HJ}, "MC": {stubs.HJ_REPORT: _HJ}}
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["MC"]
    assert df.height == len(stubs.HJ_IDS)
    assert "8 stations report in more than one group, the first is taken" in caplog.text


@requires_bufr
def test_the_listings_run_in_the_context_of_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    """The settings and the cancellation of the request are context variables: a listing in a thread must see them."""
    caller: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="nobody")
    seen: list[str] = []
    caller.set("the request")
    _read(monkeypatch, stubs.sheets(), _BOTH, on_listing=lambda _url: seen.append(caller.get()))
    assert seen == ["the request", "the request"]


@requires_bufr
def test_a_report_that_holds_nothing_is_skipped_and_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A file of 142 bytes or less is no report, as it is not for `values` (GH-1526)."""
    directories: _Directories = {"HJ": {stubs.HJ_REPORT: b"BUFR" + bytes(100)}, "LH": _BOTH["LH"]}
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["LH"]
    assert "holds no report (104 bytes), skipped" in caplog.text


@requires_bufr
def test_a_report_withdrawn_since_it_was_listed_is_skipped_and_told_in_the_answer(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 404 is a file DWD replaced between the listing and the download: a `file-skipped` warning, the others read."""
    begin_response()
    directories: _Directories = {"HJ": {stubs.HJ_REPORT: 404}, "LH": _BOTH["LH"]}
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["LH"]
    (warning,) = [w for w in recorded_warnings() if w["code"] == "file-skipped"]
    assert "DWKK_LATEST-HH---bin of the group HJ was withdrawn" in warning["message"]
    assert "was withdrawn since it was listed" in caplog.text


@requires_bufr
def test_a_report_that_fails_to_download_is_an_error_and_no_group_missing_from_the_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An outage is no empty group: the list would lose its stations and read as complete."""
    directories: _Directories = {"HJ": {stubs.HJ_REPORT: 502}, "LH": _BOTH["LH"]}
    with pytest.raises(DownloadError, match="DWKK_LATEST-HH"):
        _stations(monkeypatch, stubs.sheets(), directories)


@requires_bufr
def test_a_report_that_is_rate_limited_is_the_rate_limit_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429 is never let go as a gap: the others would meet it too, and the list would read as whole."""
    limited = ClientResponseError(request_info=MagicMock(), history=(), status=429)
    directories: _Directories = {"HJ": {stubs.HJ_REPORT: limited}, "LH": _BOTH["LH"]}
    with pytest.raises(ProviderRateLimitError):
        _stations(monkeypatch, stubs.sheets(), directories)


def test_values_read_the_directory_of_a_group_that_is_no_member_of_the_enum(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station of `SD` (a member since GH-4633) or of a group DWD adds (`ZZ`) is read from the directory it names."""
    asked: list[str] = []

    def listing(url: str, *_args: object, **_kwargs: object) -> list[str]:
        asked.append(url)
        return [url + "/swis2-ISXD70_DWZZ_061700-2612061700-ZZ---bin"]

    monkeypatch.setattr(road_api, "list_remote_files_fsspec", listing)
    values = SimpleNamespace(_sr=SimpleNamespace(settings=Settings(cache_disable=True)))
    index = road_api.DwdRoadValues._create_file_index_for_dwd_road_weather_station  # noqa: SLF001
    for name in ("SD", "ZZ"):
        files = index(values, road_api.DwdRoadStationGroup(name))
        assert files.height == 1
    assert [url.rsplit("/", 1)[-1] for url in asked] == ["SD", "ZZ"]


def _counting_decodes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Count the reports decoded: the calls of the reader of pdbufr, which a report kept in process is not."""
    import pdbufr  # noqa: PLC0415

    decoded: list[str] = []
    read_bufr = pdbufr.read_bufr

    def counting(path: object, *args: object, **kwargs: object) -> object:
        decoded.append(str(path))
        return read_bufr(path, *args, **kwargs)

    monkeypatch.setattr(pdbufr, "read_bufr", counting)
    return decoded


@requires_bufr
def test_a_second_listing_decodes_no_report_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ids of a report are kept in process: a report decoded is not decoded for the next request."""
    decoded = _counting_decodes(monkeypatch)
    directories: _Directories = {
        "HJ": {_dated("DWKK", "HH", 45): _HJ, _dated("DWKK", "HH", 60): _HJ},
        "LH": {_dated("DWLH", "LH", 60): _LH},
    }
    first, _ = _read(monkeypatch, stubs.sheets(), directories)
    assert len(decoded) == 2  # the two reports of `HJ` are one report: the ids are kept by what the file holds
    second, _ = _read(monkeypatch, stubs.sheets(), directories)
    assert len(decoded) == 2
    assert second.equals(first)
    # a name that holds other bytes is another report, and is decoded
    directories["LH"] = {_dated("DWLH", "LH", 60): _HJ.replace(b"C505 ", b" C505")}
    _read(monkeypatch, stubs.sheets(), directories)
    assert len(decoded) == 3


@requires_bufr
def test_at_most_so_many_reports_are_kept_and_the_least_recently_used_goes_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The mapping is bounded: 600 reports in the code, three here."""
    monkeypatch.setattr(road_api, "_REPORT_IDS_KEPT", 3)
    decoded = _counting_decodes(monkeypatch)
    reports = [_HJ, _LH, _HJ.replace(b"C505 ", b"C515 "), _HJ.replace(b"C505 ", b"C525 ")]
    for report in reports:
        road_api._station_ids_of_report(report)  # noqa: SLF001
    assert len(decoded) == 4
    assert len(road_api._REPORT_IDS) == 3  # noqa: SLF001
    road_api._station_ids_of_report(reports[1])  # noqa: SLF001  # kept: not decoded
    road_api._station_ids_of_report(reports[0])  # noqa: SLF001  # the first to go: decoded again
    assert len(decoded) == 5


@requires_bufr
def test_the_listings_are_asked_fresh_and_the_dated_reports_are_kept_long(monkeypatch: pytest.MonkeyPatch) -> None:
    """The window is the 3 hours before the listing, which is read every 5 minutes; a dated report never changes."""
    directories: _Directories = {
        "HJ": {stubs.HJ_REPORT: _HJ},  # a family with no dated report: its `LATEST` is the newest, and asked again
        "LH": {_dated("DWLH", "LH", 60): _LH},
    }
    _, asked = _read(monkeypatch, stubs.sheets(), directories)
    expiries = {url.removeprefix(road_api._REPORTS_URL): expiry for url, expiry in asked.expiries.items()}  # noqa: SLF001
    assert expiries == {
        "": CacheExpiry.FILEINDEX,
        "HJ/": CacheExpiry.FILEINDEX,
        "LH/": CacheExpiry.FILEINDEX,
        f"HJ/{stubs.HJ_REPORT}": CacheExpiry.FILEINDEX,
        f"LH/{_dated('DWLH', 'LH', 60)}": CacheExpiry.METAINDEX,
    }


@requires_bufr
def test_the_station_ids_of_a_report_are_read_and_stripped() -> None:
    """`FN` writes `' V164'` where the others write `'C500'`: the id is the same station's."""
    assert sorted(road_api._station_ids_of_report(stubs.report(stubs.HJ_REPORT))) == stubs.HJ_IDS  # noqa: SLF001
    padded = stubs.report(stubs.HJ_REPORT).replace(b"C505 ", b" C505")
    assert padded != stubs.report(stubs.HJ_REPORT)
    assert sorted(road_api._station_ids_of_report(padded)) == stubs.HJ_IDS  # noqa: SLF001


@requires_bufr
def test_values_name_a_station_as_the_list_does_where_its_id_is_padded() -> None:
    """The reader of `values` strips the id too, or `C505` would find no reading of the file that holds `' C505'`."""
    padded = stubs.report(stubs.HJ_REPORT).replace(b"C505 ", b" C505")
    file = File(url="https://example.org/DWKK-HH", content=BytesIO(padded), status=200)
    parameters = list(DwdRoadRequest.metadata["15_minutes"]["data"])
    parsed = road_api.DwdRoadValues._DwdRoadValues__parse_dwd_road_weather_data(file, parameters)  # noqa: SLF001
    assert sorted(parsed.get_column("station_id").unique().to_list()) == stubs.HJ_IDS


def test_without_the_bufr_reader_the_new_layout_says_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    """`stations` of the new layout decodes reports, so it needs the `bufr` extra as `values` does."""
    monkeypatch.setattr(eccodes, "bufr_is_available", lambda: False)
    with pytest.raises(BufrReaderMissingError, match=r"wetterdienst\[bufr\]"):
        _stations(monkeypatch, stubs.sheets(), _BOTH)


# a workbook that is no list


def test_a_workbook_without_the_header_is_told_with_its_sheets_and_the_missing_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A workbook none of whose sheets has either header is an upstream error that names what was found."""
    with pytest.raises(MetaFileFormatError) as error:
        _stations(monkeypatch, _OTHER_SHEETS)
    message = str(error.value)
    assert "['Gesamt', 'Typen']" in message
    assert "the nearest, 'Gesamt', lacks the columns" in message
    missing = message.split("lacks the columns")[1]
    assert "'Bundesland  '" in missing
    assert "'Kennung'" not in missing
