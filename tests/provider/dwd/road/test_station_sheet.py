# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The station list of `dwd/road` is read from the sheet that has its header, whatever DWD names the sheet (GH-4633)."""

from io import BytesIO

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.exceptions import MetaFileFormatError
from wetterdienst.provider.dwd.road import DwdRoadRequest
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.util.network import File

pytest.importorskip("xlsxwriter")
pytest.importorskip("fastexcel")

_HEADER = list(DwdRoadRequest._column_mapping)  # noqa: SLF001
_STATION = {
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
# what DWD published on 2026-12-04 in place of the list: no sheet of it has the header of the station list
_OTHER_SHEETS = {
    "Gesamt": pl.DataFrame({"Kennung": ["A006"], "Name": ["Boeglum"], "Breite": ["54.889156"], "Länge": ["8.908735"]}),
    "Typen": pl.DataFrame({"Streckentyp:": ["A: 1= freie Strecke"]}),
}


def _workbook(sheets: dict[str, pl.DataFrame]) -> bytes:
    import xlsxwriter  # noqa: PLC0415

    out = BytesIO()
    with xlsxwriter.Workbook(out, {"in_memory": True}) as workbook:
        for name, frame in sheets.items():
            frame.write_excel(workbook=workbook, worksheet=name)
    return out.getvalue()


def _stations(monkeypatch: pytest.MonkeyPatch, sheets: dict[str, pl.DataFrame]) -> pl.DataFrame:
    body = _workbook(sheets)
    monkeypatch.setattr(road_api, "download_file", lambda *, url, **_: File(url=url, content=BytesIO(body), status=200))
    request = DwdRoadRequest(parameters=[("15_minutes", "data")], settings=Settings(cache_disable=True))
    return request.all().df


@pytest.mark.parametrize("name", ["Tabelle1", "Stationen"])
def test_the_sheet_is_read_whatever_it_is_called(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """A workbook whose one sheet has another name is read as it was under `Tabelle1`."""
    df = _stations(monkeypatch, {name: pl.DataFrame([_STATION], schema=dict.fromkeys(_HEADER, pl.String))})
    assert df.select("station_id", "name", "latitude", "longitude", "station_group").rows() == [
        ("A006", "Boeglum", 54.8892, 8.9087, "KK"),
    ]


def test_the_sheet_with_the_header_is_found_among_others(monkeypatch: pytest.MonkeyPatch) -> None:
    """The header is looked for on every sheet, so another sheet in front of it does not matter."""
    sheets = {
        **_OTHER_SHEETS,
        "Liste": pl.DataFrame([_STATION], schema=dict.fromkeys(_HEADER, pl.String)),
        "Hinweise": pl.DataFrame({"Hinweis": ["x"]}),
    }
    df = _stations(monkeypatch, sheets)
    assert df.get_column("station_id").to_list() == ["A006"]


def test_a_workbook_without_the_header_is_told_with_its_sheets_and_the_missing_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A workbook none of whose sheets has the header is an upstream error that names what was found."""
    with pytest.raises(MetaFileFormatError) as error:
        _stations(monkeypatch, _OTHER_SHEETS)
    message = str(error.value)
    assert "['Gesamt', 'Typen']" in message
    assert "the nearest, 'Gesamt', lacks the columns" in message
    assert "'GDS-Verzeichnis'" in message
    assert "'Kennung'" not in message.split("lacks the columns")[1]
