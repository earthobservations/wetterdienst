# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The writing of the station names of DWD's forecast catalogues (GH-5105)."""

from importlib.resources import files

import polars as pl
import pytest

from wetterdienst.provider.dwd import station_names
from wetterdienst.provider.dwd.station_names import (
    fold_word,
    write_case,
    write_station_name,
    write_station_names,
)
from wetterdienst.util.names import fold_name

GERMANY = (50.0, 9.0)
ZURICH = (47.4, 8.5)
FRANCE = (44.0, 5.0)
SPAIN = (28.0, -16.6)
USA = (33.4, -112.0)
ABROAD = (30.0, 110.0)


@pytest.mark.parametrize(
    ("dwd_name", "position", "name"),
    [
        ("MUENCHEN STADT", GERMANY, "München Stadt"),
        ("BAD TOELZ", GERMANY, "Bad Tölz"),
        # no blanket `ue` -> `ü`
        ("MOERS", GERMANY, "Moers"),
        ("UELZEN", GERMANY, "Uelzen"),
        ("AUE", GERMANY, "Aue"),
        ("WEIßENFELS", GERMANY, "Weißenfels"),
        ("GROSS-GERAU", GERMANY, "Groß-Gerau"),
        ("GROSS", ZURICH, "Gross"),
        # an unknown word only changes its case
        ("XYZOEW", GERMANY, "Xyzoew"),
        ("ST.GALLEN", ZURICH, "St.Gallen"),
        ("ST. VEIT IM PONGAU", GERMANY, "St. Veit im Pongau"),
        ("HOECHSTADT A.D. AISC", GERMANY, "Höchstadt a.d. Aisc"),
        ("BUCHHOLZ I.D. NORDH.", GERMANY, "Buchholz i.d. Nordh."),
        ("ROTHENBURG OB DER TA", GERMANY, "Rothenburg ob der Ta"),
        ("GR.FELDBG./TS.", GERMANY, "Gr.Feldbg./Ts."),
        ("BERLIN-TEGEL", GERMANY, "Berlin-Tegel"),
        ("LEIBSTADT (KKW)", GERMANY, "Leibstadt (KKW)"),
        ("COTTBUS/LUB", GERMANY, "Cottbus/LUB"),
        ("MUENCHEN-FL.", GERMANY, "München-Fl."),
        ("OF-POST H4", GERMANY, "OF-Post H4"),
        ("GLOBAL1", GERMANY, "Global1"),
        ("NW-HR09", GERMANY, "NW-HR09"),
        ("SWIS-PUNKT", GERMANY, "SWIS-Punkt"),
        ("EDDH", GERMANY, "EDDH"),
        ("Mittenwald-B.wiesen", GERMANY, "Mittenwald-B.wiesen"),
        ("WAEDENSwl", ZURICH, "Wädenswl"),
        ("63NORD00OST", ABROAD, "63NORD00OST"),
        ("CAMSELL RIVER N.W.T.", ABROAD, "Camsell River N.W.T."),
        ("PHOENIX AZ.", USA, "Phoenix AZ."),
        ("ISLIP/MACARTHUR NY", USA, "Islip/Macarthur NY"),
        ("MCALLEN", USA, "McAllen"),
        ("UST'KAMCHATSK", ABROAD, "Ust'kamchatsk"),
        ("L'AQUILA", ABROAD, "L'Aquila"),
        ("CORTINA D'AMPEZZO", ABROAD, "Cortina d'Ampezzo"),
        ("HA&APOS;IL AIRPORT", ABROAD, "Ha'il Airport"),
        ("ISLE OF MAN", ABROAD, "Isle of Man"),
        ("SANTA CRUZ DE LA PAL", SPAIN, "Santa Cruz de la Pal"),
        ("PUERTO LA CRUZ", SPAIN, "Puerto La Cruz"),
        ("CAYO LARGO DEL SUR V", SPAIN, "Cayo Largo del Sur V"),
        ("BAR SUR AUBE", FRANCE, "Bar sur Aube"),
        ("ROSTOV-NA-DONU", ABROAD, "Rostov-na-Donu"),
        ("XI AN", ABROAD, "Xi An"),
        ("VILLE OST 2", GERMANY, "Ville Ost 2"),
        ("NAR?JAN-MAR", ABROAD, "Nar?jan-Mar"),
        # a particle at the end is the start of a cut name
        ("WANGEN/ALLGAEU-UNTER", GERMANY, "Wangen/Allgäu-Unter"),
        ("BROWNSVILLE/TX.", USA, "Brownsville/TX."),
        ("LOUISVILLE/STAND.KY.", USA, "Louisville/Stand.KY."),
        ("MOSES LAKE/GRANT CO", USA, "Moses Lake/Grant Co"),
        ("BALEARES-NE", ABROAD, "Baleares-NE"),
        ("PRESTWICK/RNAS", ABROAD, "Prestwick/RNAS"),
        ("HOHENPEISS.BG", GERMANY, "Hohenpeiß.Bg"),
        ("SEESBACH, KR. BAD KR", GERMANY, "Seesbach, Kr. Bad Kr"),
    ],
)
def test_write_case(dwd_name: str, position: tuple[float, float], name: str) -> None:
    """The rules that need no table."""
    assert write_case(dwd_name, *position) == name


def test_a_table_row_is_of_its_station_under_that_name_only() -> None:
    """A station that DWD renames gets the name of the rules, not the spelling of the old one."""
    station_id, dwd_name, name = next(
        (station_id, dwd_name, name)
        for (station_id, dwd_name), name in station_names._table().items()  # noqa: SLF001
    )
    assert write_station_name(station_id, dwd_name, *GERMANY) == name
    assert write_station_name(station_id, "NEUE STADT", *GERMANY) == "Neue Stadt"


def test_write_station_names_keeps_a_frame_without_names() -> None:
    """A catalogue without stations, or a station without a name, is left as it is."""
    empty = pl.DataFrame()
    assert write_station_names(empty) is empty
    df = pl.DataFrame(
        {"station_id": ["1"], "name": [None], "latitude": [50.0], "longitude": [9.0]},
        schema={"station_id": pl.String, "name": pl.String, "latitude": pl.Float64, "longitude": pl.Float64},
    )
    assert write_station_names(df).get_column("name").to_list() == [None]


def _rows() -> pl.DataFrame:
    content = files("wetterdienst.provider.dwd").joinpath(station_names.TABLE_FILE).read_bytes()
    return pl.read_csv(content, comment_prefix="#", infer_schema=False)


def _marks(name: str) -> tuple[str, str]:
    """Fold a name as the matching does, without the spaces and marks between its letters."""
    plain, spelled = fold_name(name)
    return "".join(filter(str.isalnum, plain)), "".join(filter(str.isalnum, spelled))


def test_table_fits_the_rules() -> None:
    """A spelling is the catalogue's name in the same letters, or for a cut name its completion."""
    rows = _rows()
    assert rows.columns == ["station_id", "dwd_name", "name", "rule"]
    assert rows.height > 100
    assert rows.select("station_id", "dwd_name").is_duplicated().sum() == 0
    assert set(rows.get_column("rule")) == {"observation", "geonames"}
    wrong = []
    for station_id, dwd_name, name, rule in rows.iter_rows():
        before, after = _marks(dwd_name), _marks(name)
        same = any(a == b for a in before for b in after)
        # a name of 20 characters is cut; only the observation list completes it
        completed = (
            rule == "observation" and len(dwd_name) >= 20 and any(b.startswith(a) for a in before for b in after)
        )
        if not (same or completed) or name != name.strip():
            wrong.append((station_id, dwd_name, name, rule))
    assert not wrong


def test_word_list_fits_the_rules() -> None:
    """Each word is written with an umlaut or `ß`, and no two words fold to the same letters."""
    content = files("wetterdienst.provider.dwd").joinpath(station_names.WORDS_FILE).read_text(encoding="utf-8")
    words = [line for line in content.splitlines() if line and not line.startswith("#")]
    assert len(words) > 500
    assert not [word for word in words if not set(word.lower()) & set("äöüß")]
    assert len({fold_word(word) for word in words}) == len(words)
