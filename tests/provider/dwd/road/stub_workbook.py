# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Stand-ins for what DWD publishes of the road weather stations since 2026-12-04 (GH-4633).

The workbook, as `sheets()` has it: the sheet `Gesamt` with rows of the real file (read 2026-12-06), and the sheet
`Export`, whose first data row is a copy of the old header, which the reader must not take for the list. The rows are
the 26 stations of two latest reports (`files/`, whole files, as DWD wrote them: `HJ` holds `DWKK_LATEST-HH`, `LH`
holds `DWLH_LATEST-LH`) and three that report in neither: `A006` (reports in `KK`, which no file here stands for),
and `C919` and `Q496`, which DWD writes with a decimal comma.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import polars as pl
import pytest

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.util.network import File

FILES = Path(__file__).parent / "files"
HJ_REPORT = "swis2-ISXD70_DWKK_LATEST-HH---bin"
LH_REPORT = "swis2-ISXD70_DWLH_LATEST-LH---bin"
#: the stations of `HJ_REPORT` and of `LH_REPORT`
HJ_IDS = ["C500", "C501", "C502", "C503", "C505", "C506", "C507", "C508"]
LH_IDS = [
    "O456",
    "O464",
    "O541",
    "O554",
    "O770",
    "O781",
    "O787",
    "O789",
    "O810",
    "O814",
    "O820",
    "O843",
    "O883",
    "O885",
    "O904",
    "O905",
    "O932",
    "O941",
]

GESAMT_HEADER = [
    "Kennung",
    "Name",
    "Streckentyp",
    "Streckenbelag",
    "Breite",
    "Länge",
    "Höhe",
    "Flughafen (F), Autobahn (A), Landstraße (L), Kommune (K), Privat (P)",
    "Neue Stationen",
    "Bundesland  ",
    "Bundesland  codiert",
    "Straße / Fahrtrichtung",
    "Betreiber",
]
GESAMT_ROWS = [
    ("A006", "Boeglum", "1", "1", "54.889156", "8.908735", "2", None, None, "SH", "SH", "B5S", "Autobahn NL Nord"),
    (
        "C500",
        "Am Botterbarg",
        "1",
        "1",
        "53.574221",
        "9.83526",
        "26",
        None,
        None,
        "HH",
        "HH",
        "B431x",
        "Stadtreinigung Hamburg",
    ),
    (
        "C501",
        "Bergedorfer Strasse",
        "2",
        "1",
        "53.513837",
        "10.16839",
        "32",
        None,
        None,
        "HH",
        "HH",
        "B5x",
        "Stadtreinigung Hamburg",
    ),
    (
        "C502",
        "Jahnring",
        "1",
        "1",
        "53.60057",
        "10.024507",
        "13",
        None,
        None,
        "HH",
        "HH",
        "Ring 2 W",
        "Stadtreinigung Hamburg",
    ),
    (
        "C503",
        "Koehlbrand Ost",
        "1",
        "1",
        "53.521315",
        "9.942743",
        "60",
        None,
        None,
        "HH",
        "HH",
        "Köhlbrandbrücke O",
        "Stadtreinigung Hamburg",
    ),
    (
        "C505",
        "Ausschläger Allee",
        "1",
        "1",
        "53.526499",
        "10.069933",
        "5",
        None,
        None,
        "HH",
        "HH",
        "Ring 2 x",
        "Stadtreinigung Hamburg",
    ),
    (
        "C506",
        "Koehlbrand West",
        "1",
        "1",
        "53.522319",
        "9.934479",
        "60",
        None,
        None,
        "HH",
        "HH",
        "Köhlbrandbrücke O",
        "Stadtreinigung Hamburg",
    ),
    (
        "C507",
        "Alte Schmiede",
        "1",
        "1",
        "53.668621",
        "10.125033",
        "28",
        None,
        None,
        "HH",
        "HH",
        "Bergstedter Chausee S",
        "Stadtreinigung Hamburg",
    ),
    (
        "C508",
        "Rossdamm",
        "1",
        "1",
        "53.520811",
        "9.971876",
        "3",
        None,
        None,
        "HH",
        "HH",
        "Roßdamm x",
        "Stadtreinigung Hamburg",
    ),
    (
        "C919",
        "HH Suedwest A261",
        "1",
        "1",
        "53,435656",
        "9,927194",
        "81",
        "A",
        "x",
        "HH",
        "HH",
        "A261N",
        "Autobahn NL Nord",
    ),
    (
        "O456",
        "Gompitz",
        "1",
        "1",
        "51.037377",
        "13.603732",
        "294",
        None,
        None,
        "SN",
        "SN",
        "B173W",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O464",
        "Bannewitz",
        "1",
        "1",
        "51.005448",
        "13.728857",
        "222",
        None,
        None,
        "SN",
        "SN",
        "B170S",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O541",
        "Mohorn",
        "1",
        "1",
        "50.99332",
        "13.452611",
        "365",
        None,
        None,
        "SN",
        "SN",
        "B173N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O554",
        "Possendorf",
        "1",
        "1",
        "50.96002",
        "13.702421",
        "378",
        None,
        None,
        "SN",
        "SN",
        "B170N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O770",
        "Neuwernsdorf",
        "1",
        "1",
        "50.703071",
        "13.52277",
        "600",
        None,
        None,
        "SN",
        "SN",
        "S211N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O781",
        "Kipsdorf",
        "1",
        "1",
        "50.819522",
        "13.689831",
        "497",
        None,
        None,
        "SN",
        "SN",
        "B170N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O787",
        "Altenberg",
        "1",
        "1",
        "50.771427",
        "13.723378",
        "781",
        None,
        None,
        "SN",
        "SN",
        "B170S",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O789",
        "Zinnwald",
        "1",
        "1",
        "50.735345",
        "13.757396",
        "830",
        None,
        None,
        "SN",
        "SN",
        "B170",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O810",
        "Rothenkirchen",
        "1",
        "2",
        "50.537064",
        "12.492845",
        "614",
        "L",
        None,
        "SN",
        "SN",
        "B169W",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O814",
        "Langenbach",
        "1",
        "2",
        "50.532523",
        "11.888719",
        "530",
        "L",
        None,
        "SN",
        "SN",
        "B282E",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O820",
        "Geyer",
        "1",
        "1",
        "50.625252",
        "12.906972",
        "679",
        None,
        None,
        "SN",
        "SN",
        "S260W",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O843",
        "Neuhausen/Erzgebirge",
        "1",
        "1",
        "50.656212",
        "13.475115",
        "735",
        None,
        None,
        "SN",
        "SN",
        "S207N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O883",
        "Gelobtland",
        "1",
        "1",
        "50.614902",
        "13.16223",
        "715",
        None,
        None,
        "SN",
        "SN",
        "B174N",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O885",
        "Lauta",
        "1",
        "1",
        "50.66819",
        "13.135738",
        "623",
        None,
        None,
        "SN",
        "SN",
        "B174O",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O904",
        "Reichenbach",
        "1",
        "2",
        "50.645545",
        "12.339234",
        "421",
        "L",
        None,
        "SN",
        "SN",
        "B173W",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O905",
        "Blosenberg",
        "1",
        "2",
        "50.365625",
        "11.990932",
        "510",
        "L",
        None,
        "SN",
        "SN",
        "S319S",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O932",
        "Johanngeorgenstadt",
        "1",
        "1",
        "50.439862",
        "12.69812",
        "892",
        None,
        None,
        "SN",
        "SN",
        "S272",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "O941",
        "Hammerunterwiesenthal",
        "1",
        "1",
        "50.447132",
        "13.01878",
        "781",
        None,
        None,
        "SN",
        "SN",
        "B95S",
        "Landesamt für Straßen und Verkehr Sachsen",
    ),
    (
        "Q496",
        "Söhnstetten B",
        "1",
        "1",
        "48,671356",
        "9,980817",
        "589",
        None,
        "x",
        "BW",
        "BW",
        "B466O",
        "Landratsamt Heidenheim",
    ),
]

EXPORT_HEADER = [
    "Kennung",
    "Name",
    "Breite",
    "Länge",
    "Höhe",
    "Streckentyp",
    "Bundesland  ",
    "Flughafen (F), Autobahn (A), Landstraße (L), Kommune (K), Privat (P)",
    "Straße / Fahrtrichtung",
    "Autobahnmeisterei",
]
EXPORT_ROWS = [
    (
        "Kennung",
        "GMA-Name",
        "Breite_x/100",
        "Laenge_x/100",
        "Hoehe_m",
        "Streckentyp",
        "Bundesland",
        "SWIS-Gebiet",
        "Strasse+Richtung",
        "Autobahnmeisterei",
    ),
    ("C500", "Am Botterbarg", "5357.4221", "983.526", "26", "1", "HH", "xxxx", "B431x", "XX_XX"),
]


def sheets(rows: list[tuple[str | None, ...]] | None = None) -> dict[str, pl.DataFrame]:
    """Give the sheets of the workbook as `pl.read_excel(sheet_id=0)` reads them: all text."""
    gesamt = pl.DataFrame(
        GESAMT_ROWS if rows is None else rows, schema=dict.fromkeys(GESAMT_HEADER, pl.String), orient="row"
    )
    export = pl.DataFrame(EXPORT_ROWS, schema=dict.fromkeys(EXPORT_HEADER, pl.String), orient="row")
    return {"Gesamt": gesamt, "Export": export}


def report(name: str) -> bytes:
    """Give a latest report as DWD wrote it."""
    return (FILES / name).read_bytes()


@dataclass
class Asked:
    """What the reader asked of the served directories, in order."""

    #: the urls of the directories listed, the root and the groups
    listings: list[str] = field(default_factory=list)
    #: the urls of the reports downloaded
    reports: list[str] = field(default_factory=list)
    #: how long a listing or a report was asked to be kept, by its url (the root's url for the root)
    expiries: dict[str, CacheExpiry] = field(default_factory=dict)


def serve_reports(
    monkeypatch: pytest.MonkeyPatch,
    directories: dict[str, dict[str, bytes | int | Exception]],
    *,
    empty: tuple[str, ...] = (),
    on_listing: Callable[[str], None] | None = None,
) -> Asked:
    """Serve the root and the group directories: a group and the files it lists, each by name to its body.

    A body is bytes, or a status (a download that failed with it), or the exception a download failed with. A group in
    `empty` is listed in the root and lists nothing, as `HS` does; the root lists `quality-assured` too, which is no
    group and which a listing of is an error here. `on_listing` is called with the url of each listing, in the thread
    that makes it.
    """
    asked = Asked()
    root = {*directories, *empty, "quality-assured"}

    def root_listing(url: str, _settings: object, expiry: CacheExpiry, **_: object) -> list[dict[str, object]]:
        assert url == road_api._REPORTS_URL  # noqa: SLF001
        asked.listings.append(url)
        asked.expiries[url] = expiry
        return [{"name": f"{url}{name}/", "size": None, "type": "directory"} for name in sorted(root)]

    def listing(url: str, _settings: object, expiry: CacheExpiry, **_: object) -> list[str]:
        group = url.rstrip("/").rsplit("/", 1)[-1]
        assert group != "quality-assured", "the directory of the quality assured files is no group"
        if on_listing is not None:
            on_listing(url)
        asked.listings.append(url)
        asked.expiries[url] = expiry
        return [f"{url}{name}" for name in directories.get(group, {})]

    def download_files(*, urls: list[str], ttl: CacheExpiry, **_: object) -> list[File]:
        asked.reports.extend(urls)
        asked.expiries.update(dict.fromkeys(urls, ttl))
        files = []
        for url in urls:
            group, name = url.rsplit("/", 2)[-2:]
            body = directories[group][name]
            if isinstance(body, bytes):
                files.append(File(url=url, content=BytesIO(body), status=200))
            elif isinstance(body, int):
                files.append(File(url=url, content=OSError("a failed download"), status=body))
            else:
                files.append(File(url=url, content=body, status=getattr(body, "status", 500)))
        return files

    monkeypatch.setattr(road_api, "list_remote_directory_fsspec", root_listing)
    monkeypatch.setattr(road_api, "list_remote_files_fsspec", listing)
    monkeypatch.setattr(road_api, "download_files", download_files)
    return asked
