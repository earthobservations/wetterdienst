# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The station list of `dwd/road`: the sheet found by its header, and the group taken from the latest reports (GH-4633).

DWD saved a different workbook on 2026-12-04, with no `Tabelle1`, no group and no flag for a station out of operation.
The stations are the rows of its sheet `Gesamt` whose id is in the latest report of a group directory, which names the
group. The old layout still reads, in case DWD brings it back.
"""

import logging
from io import BytesIO

import polars as pl
import pytest

from tests.provider.dwd.road import stub_workbook as stubs
from wetterdienst import Settings
from wetterdienst.exceptions import BufrReaderMissingError, DownloadError, MetaFileFormatError
from wetterdienst.provider.dwd.road import DwdRoadRequest
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.util import eccodes
from wetterdienst.util.network import File

pytest.importorskip("xlsxwriter")
pytest.importorskip("fastexcel")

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
_BOTH = {"HJ": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT)}, "LH": {stubs.LH_REPORT: stubs.report(stubs.LH_REPORT)}}


def _workbook(sheets: dict[str, pl.DataFrame]) -> bytes:
    import xlsxwriter  # noqa: PLC0415

    out = BytesIO()
    with xlsxwriter.Workbook(out, {"in_memory": True}) as workbook:
        for name, frame in sheets.items():
            frame.write_excel(workbook=workbook, worksheet=name)
    return out.getvalue()


def _stations(
    monkeypatch: pytest.MonkeyPatch,
    sheets: dict[str, pl.DataFrame],
    directories: dict[str, dict[str, bytes | int]] | None = None,
) -> pl.DataFrame:
    """Read the stations from a workbook of the sheets given, as the real read, with the group directories served."""
    body = _workbook(sheets)
    monkeypatch.setattr(road_api, "download_file", lambda *, url, **_: File(url=url, content=BytesIO(body), status=200))
    stubs.serve_reports(monkeypatch, directories or {})
    request = DwdRoadRequest(parameters=[("15_minutes", "data")], settings=Settings(cache_disable=True))
    return request.all().df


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


def test_a_station_that_reports_in_no_group_is_not_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    """`A006`, `C919` and `Q496` are in the sheet and in no report read: they are not listed."""
    df = _stations(monkeypatch, stubs.sheets(), _BOTH)
    assert {"A006", "C919", "Q496"}.isdisjoint(df.get_column("station_id"))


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


def test_the_sheet_export_is_not_taken_for_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """`Export` has `Kennung`, `Name` and a copy of the old header as its first row, and in front of `Gesamt`."""
    sheets = stubs.sheets()
    sheets = {"Export": sheets["Export"], "Gesamt": sheets["Gesamt"]}
    df = _stations(monkeypatch, sheets, _BOTH)
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)
    assert "Kennung" not in df.get_column("station_id")


def test_the_new_layout_is_found_on_a_sheet_of_any_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """The header is the key, so `Gesamt` could be called anything."""
    sheets = {"Liste": stubs.sheets()["Gesamt"], "Typen": _OTHER_SHEETS["Typen"]}
    assert _stations(monkeypatch, sheets, _BOTH).height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)


# the reports of the group directories


def test_a_directory_with_no_latest_report_lists_no_station_and_none_of_its_files_is_read(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`DF`, `HS`, ... list nothing today, and `LH` here only reports of a time: neither gives a station."""
    directories: dict[str, dict[str, bytes | int]] = {
        "HJ": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT)},
        "LH": {"swis2-ISXD70_DWLH_041545-2612041545-LH---bin": stubs.report(stubs.LH_REPORT)},
    }
    with caplog.at_level(logging.INFO, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["HJ"]
    assert "No LATEST report in LH, so it lists no station" in caplog.text
    assert "No LATEST report in DF, so it lists no station (it may be temporarily unavailable)" in caplog.text
    assert "No LATEST report in HS, so it lists no station" in caplog.text


def test_a_group_that_publishes_two_latest_reports_gives_the_stations_of_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """`FN` publishes `DWFN_LATEST-BY` and `DWNB_LATEST-NB`: the group is read from both."""
    directories: dict[str, dict[str, bytes | int]] = {
        "FN": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT), stubs.LH_REPORT: stubs.report(stubs.LH_REPORT)},
    }
    df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["FN"]
    assert df.height == len(stubs.HJ_IDS) + len(stubs.LH_IDS)


def test_a_station_that_reports_in_two_groups_is_listed_once_with_the_first(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`J810` does in DWD's files today; the first group in the order of the groups is taken and the log says so."""
    directories: dict[str, dict[str, bytes | int]] = {
        "LH": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT)},
        "HJ": {stubs.HJ_REPORT: stubs.report(stubs.HJ_REPORT)},
    }
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["HJ"]
    assert df.height == len(stubs.HJ_IDS)
    assert "8 stations report in more than one group, the first is taken" in caplog.text


def test_a_report_that_holds_nothing_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file of 142 bytes or less is no report, as it is not for `values` (GH-1526)."""
    directories: dict[str, dict[str, bytes | int]] = {"HJ": {stubs.HJ_REPORT: b"BUFR" + bytes(100)}, "LH": _BOTH["LH"]}
    df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["LH"]


def test_a_report_withdrawn_since_it_was_listed_is_skipped_with_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 404 is a file DWD replaced between the listing and the download: its group lists no station."""
    directories: dict[str, dict[str, bytes | int]] = {"HJ": {stubs.HJ_REPORT: 404}, "LH": _BOTH["LH"]}
    with caplog.at_level(logging.WARNING, logger=road_api.__name__):
        df = _stations(monkeypatch, stubs.sheets(), directories)
    assert df.get_column("station_group").unique().to_list() == ["LH"]
    assert "of HJ is gone" in caplog.text


def test_a_report_that_fails_to_download_is_an_error_and_no_group_missing_from_the_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An outage is no empty group: the list would lose its stations and read as complete."""
    directories: dict[str, dict[str, bytes | int]] = {"HJ": {stubs.HJ_REPORT: 502}, "LH": _BOTH["LH"]}
    with pytest.raises(DownloadError, match="DWKK_LATEST-HH"):
        _stations(monkeypatch, stubs.sheets(), directories)


def test_the_station_ids_of_a_report_are_read_and_stripped() -> None:
    """`FN` writes `' V164'` where the others write `'C500'`: the id is the same station's."""
    assert sorted(road_api._station_ids_of_report(stubs.report(stubs.HJ_REPORT))) == stubs.HJ_IDS  # noqa: SLF001
    padded = stubs.report(stubs.HJ_REPORT).replace(b"C505 ", b" C505")
    assert padded != stubs.report(stubs.HJ_REPORT)
    assert sorted(road_api._station_ids_of_report(padded)) == stubs.HJ_IDS  # noqa: SLF001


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
