# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Stubs of the station catalogues, for `test_station_catalogue_stubs.py` to hold to the rules (GH-2616).

A stub is the catalogue a provider's own reader turns into stations, made from a few rows of the real list: the first
stations of it and the ones that showed a defect, copied as they are published, with the source's own encoding and
decimal separator, and the padding too where a comment does not say it was cut. Standing in for the download, it runs
the provider's own reader (`_all()` and the frame handling of `all()`), so a reader that loses a sign or drops a column
shows here without the network. What a stub serves in place of the reader's lower layer is said in its comment: the
sheet of `dwd/road` for the Excel read, with the listing and the download of its group directories (the reports are
files of `tests/provider/dwd/road/files`), the directory listings of `dwd/dmo`, `dwd/poi`, `dwd/observation` and
`dwd/derived`, the paged and the parallel downloads of `eaufrance/hubeau` and `smhi/observation`, the list of
the stations of `knmi/observation`, which needs a key. A comment also says which fields a stub made up (the
observations a Hubeau station's resolution is measured from, the file names of `dwd/observation` but two) and which
it left out. A network whose data files are listed serves the listing or feed beside the catalogue as well
(`dwd/observation`, `dwd/derived`, `dwd/poi`, `dwd/dmo`, `chmi/observation`, `meteoswiss/observation`,
`ipma/observation`, `noaa/ghcn`), and `test_station_coverage.py` holds the two to one another (`station_data_index.py`,
GH-3248).

To hold another provider to the rules, add a stub to `STUBS`: serve the rows through `_serve`, call the request, and
give the rows a fault the source really has if there is one, so that the rule is seen to find it. A rule finds a value
that cannot be, not one that is read wrongly: where the reader converts (the degrees and minutes of `dwd/dmo`), splits
(the names of `dwd/observation`) or picks (the WMO number of `knmi/observation`), name in `Stub.expected` what it must
give for the rows that show it, and check by mutating the reader that the stub fails.
"""

from __future__ import annotations

import bz2
import datetime as dt
import json
from dataclasses import dataclass, field
from io import BytesIO
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.conftest import BUFR_AVAILABLE
from tests.provider import station_data_index as data_index
from tests.provider.dwd.observation.stationslexikon_rows import STATIONSLEXIKON
from tests.provider.dwd.road import stub_workbook as road_stubs
from tests.provider.hungaromet.observation import fixtures as hungaromet_fixtures
from tests.provider.metno.frost import catalogue_rows as frost_rows
from tests.provider.station_catalogue import COUNTRY_BBOX, Accepted, Bbox, has_encoding_damage
from wetterdienst import Settings
from wetterdienst.provider.aemet.observation import AemetObservationRequest
from wetterdienst.provider.aemet.observation import api as aemet_api
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation import api as chmi_api
from wetterdienst.provider.dmi.observation import DmiObservationRequest
from wetterdienst.provider.dmi.observation import api as dmi_api
from wetterdienst.provider.dwd import catalogue as dwd_catalogue
from wetterdienst.provider.dwd.derived import DwdDerivedRequest
from wetterdienst.provider.dwd.derived import metaindex as derived_metaindex
from wetterdienst.provider.dwd.dmo import DwdDmoRequest
from wetterdienst.provider.dwd.dmo import api as dmo_api
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import fileindex as dwd_fileindex
from wetterdienst.provider.dwd.observation import metaindex as dwd_metaindex
from wetterdienst.provider.dwd.observation import stationslexikon as dwd_stationslexikon
from wetterdienst.provider.dwd.phenology import DwdPhenologyRequest
from wetterdienst.provider.dwd.phenology import api as phenology_api
from wetterdienst.provider.dwd.poi import DwdPoiRequest
from wetterdienst.provider.dwd.poi import api as poi_api
from wetterdienst.provider.dwd.pollen import DwdPollenRequest
from wetterdienst.provider.dwd.road import DwdRoadRequest
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest
from wetterdienst.provider.dwd.swsmos import api as swsmos_api
from wetterdienst.provider.dwd.uvi import DwdUviRequest
from wetterdienst.provider.ea.hydrology import EAHydrologyRequest
from wetterdienst.provider.ea.hydrology import api as ea_api
from wetterdienst.provider.eaufrance.hubeau import HubeauRequest
from wetterdienst.provider.eaufrance.hubeau import api as hubeau_api
from wetterdienst.provider.eccc.observation import EcccObservationRequest
from wetterdienst.provider.eccc.observation import api as eccc_api
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.geosphere.observation import GeosphereObservationRequest
from wetterdienst.provider.geosphere.observation import api as geosphere_api
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest
from wetterdienst.provider.imgw.hydrology import ImgwHydrologyRequest
from wetterdienst.provider.imgw.hydrology import api as imgw_hydrology_api
from wetterdienst.provider.imgw.meteorology import ImgwMeteorologyRequest
from wetterdienst.provider.imgw.meteorology import api as imgw_meteorology_api
from wetterdienst.provider.ipma.observation import IpmaObservationRequest
from wetterdienst.provider.ipma.observation import api as ipma_api
from wetterdienst.provider.knmi.observation import KnmiObservationRequest
from wetterdienst.provider.lhmt.observation import LhmtObservationRequest
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationRequest
from wetterdienst.provider.meteofrance.observation import api as meteofrance_api
from wetterdienst.provider.meteofrance.synop import MeteoFranceSynopRequest
from wetterdienst.provider.meteofrance.synop import api as meteofrance_synop_api
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationRequest
from wetterdienst.provider.meteoswiss.observation import api as meteoswiss_api
from wetterdienst.provider.metno.frost import MetnoFrostRequest
from wetterdienst.provider.metno.frost import api as frost_api
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest
from wetterdienst.provider.metoffice.observation import api as metoffice_api
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest
from wetterdienst.provider.noaa.ghcn import api as ghcn_api
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest
from wetterdienst.provider.nrcs.snotel import api as nrcs_api
from wetterdienst.provider.nws.observation import NwsObservationRequest
from wetterdienst.provider.nws.observation import api as nws_api
from wetterdienst.provider.rmi.observation import RmiObservationRequest
from wetterdienst.provider.rmi.observation import api as rmi_api
from wetterdienst.provider.smhi.observation import SmhiObservationRequest
from wetterdienst.provider.smhi.observation import api as smhi_api
from wetterdienst.provider.wsv.pegel import WsvPegelRequest
from wetterdienst.provider.wsv.pegel import api as wsv_api
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


@dataclass(frozen=True)
class Stub:
    """The stations a provider's reader gives for a stub of its catalogue, and what to hold them to."""

    catalogue: str
    build: Callable[[pytest.MonkeyPatch], pl.DataFrame]
    accepted: tuple[Accepted, ...] = field(default=())
    # the fields the reader must give a station, by station id: no rule can tell a position read wrongly from one that
    # is only somewhere else, as in a list published in degrees and minutes, or a name cut short
    expected: dict[str, dict[str, Any]] = field(default_factory=dict)
    # the reader of the list decodes BUFR (`dwd/road` takes the group of a station from its latest reports), which an
    # environment without eccodes and pdbufr cannot do: the stub is then not built, and its cases skip
    needs_bufr: bool = False

    @property
    def available(self) -> bool:
        """Whether this environment can build the stub: a stub that needs the BUFR reader needs eccodes and pdbufr."""
        return BUFR_AVAILABLE or not self.needs_bufr

    @property
    def marks(self) -> list[pytest.MarkDecorator]:
        """Skip the cases of a stub that this environment cannot build, saying what is missing."""
        return [pytest.mark.skipif(not self.available, reason="eccodes and pdbufr required")]

    @property
    def bbox(self) -> Bbox | tuple[Bbox, ...] | None:
        """The country the catalogue is published for, if it is one, in several boxes if it has far territories."""
        return COUNTRY_BBOX.get(self.catalogue.split(" ")[0])


def stub_params(stubs: Iterable[Stub] | None = None) -> list[Any]:
    """Give the stubs as the parameters of a test, named by catalogue; one this environment cannot build is skipped."""
    return [pytest.param(stub, id=stub.catalogue, marks=stub.marks) for stub in (STUBS if stubs is None else stubs)]


def _serve(monkeypatch: pytest.MonkeyPatch, module: Any, bodies: dict[str, bytes]) -> None:  # noqa: ANN401
    """Make the downloads of a provider module answer with the given bodies, by a part of the url."""

    def download_file(*, url: str, **_: object) -> File:
        for part, body in bodies.items():
            if part in url:
                return File(url=url, content=BytesIO(body), status=200)
        msg = f"the stub serves nothing for {url}"
        raise AssertionError(msg)

    monkeypatch.setattr(module, "download_file", download_file)


def _stations(request_class: type, *parameters: tuple[str, str], **kwargs: Any) -> pl.DataFrame:  # noqa: ANN401
    request = request_class(parameters=list(parameters), settings=Settings(cache_disable=True), **kwargs)
    return request.all().df


def _dwd_swsmos(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "Kennung;Name;Streckentyp (1=freie Strecke 2=Bruecke);Streckenbelag (1=Asphalt 2=Beton);Breite;Laenge;Hoehe;"
        "Flughafen;Inaktiv\n"
        "A006;Boeglum;1;1;54,889156;8,908735;2;;\n"
        "C671;AD Südost ;1;1;53,508902;10,066938;4;A;\n"
        "H232;Darup ;1;1;51,932306;7,281613;150;;\n"
        "H266;Guetersloh ;1;1;51,854598;8,324234;76;;\n"
        # the catalogue lists Q311 twice as the same line (2026-10-26)
        "Q311;Ölbronn-Dürrn;1;1;48,986451;8,748363;249;K;\n"
        "Q311;Ölbronn-Dürrn;1;1;48,986451;8,748363;249;K;\n"
    )
    _serve(monkeypatch, swsmos_api, {"swsKatalog": bz2.compress(catalogue.encode("latin-1"))})
    return _stations(DwdSwsmosRequest, ("hourly", "data"))


def _dwd_uvi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:  # noqa: ARG001
    # the catalogue is the table of the 38 places of `uvi.json` that the provider keeps (DWD's file gives a city and no
    # position), so there is nothing to serve: the reader is the table, and the rules hold its positions to Germany
    return _stations(DwdUviRequest, ("daily", "data"))


def _dwd_pollen(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:  # noqa: ARG001
    # the catalogue is the table of the 27 regions of `s31fg.json` that the provider keeps (DWD gives them an id and a
    # name and no position), so there is nothing to serve: the reader is the table
    return _stations(DwdPollenRequest, ("daily", "data"))


def _dwd_road(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the workbook DWD saved on 2026-12-04 (`Gesamt`, with its sheet `Export`) as the Excel read gives it, and the
    # latest reports of two group directories as DWD wrote them (`HJ`'s is named for `KK`), which give each station its
    # group.
    # The sheet is the real rows of the stations of both and of three that report in neither (a decimal point and a
    # comma); `O941` reports in `LH` and is not in the sheet, so it is not listed. What is served in place of the
    # reader's lower layer: the Excel read, the listing of the group directories and their download
    sheets = road_stubs.sheets([row for row in road_stubs.GESAMT_ROWS if row[0] != "O941"])
    monkeypatch.setattr(pl, "read_excel", lambda **_: sheets)
    _serve(monkeypatch, road_api, {"sws_stations": b""})
    road_stubs.serve_reports(
        monkeypatch,
        {
            "HJ": {road_stubs.HJ_REPORT: road_stubs.report(road_stubs.HJ_REPORT)},
            "LH": {road_stubs.LH_REPORT: road_stubs.report(road_stubs.LH_REPORT)},
        },
    )
    return _stations(DwdRoadRequest, ("15_minutes", "data"))


# IMGW-PIB data (CC BY-NC-ND 4.0), which the MIT licence of this repository does not cover; see
# docs/data/provider/data-use.md. Its credit, § 5 ust. 3 and 4 of its terms:
#   „Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowy Instytut Badawczy"
#   „Dane Instytutu Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowego Instytutu Badawczego zostały przetworzone"
def _imgw_meteorology(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "LP.;Kod 9-znakowy;Nazwa stacji;Rzeka;Rok założenia;Szerokość geograficzna;Długość geograficzna;"
        "Wysokość n.p.m.\r\n"
        "1;249170080;Dzierżkowice;Opawa (112);2024;49 59 32;17 50 47;270\r\n"
        "2;249180010;Pszczyna;Pszczynka (2116);1954;49 59 44;18 55 09;270\r\n"
        "84;249190890;RADZIECHOWY ;Soła (2132);2008;49 38 55;19 09 20;395\r\n"
        # as published on 2026-12-17: latitude and longitude the wrong way round (GH-4834), which the reader puts right
        "93;249191050;Międzbrodzie Żywieckie;Soła (2132);;19 13 13;49 46 16;384\r\n"
        "516;252150270;BABIMOST;Gniła Obra (1568);2007;52 08 37;15 48 12;57\r\n"
        "539;252180290;Tuliszków ;Powa (18352);2005;52 04 04;18 16 07;111\r\n"
    )
    # the codes of `wykaz_stacji.csv` as published (GH-4070): BABIMOST has two, a climate and a precipitation one, and
    # Dzierżkowice and Tuliszków none (573 of the 800 stations of the catalogue have one)
    codes = (
        '"249180010","PSZCZYNA"," 5409"\r\n'
        '"249190890","RADZIECHOWY"," 6552"\r\n'
        '"252150270","BABIMOST"," 3152"\r\n'
        '"252150270","BABIMOST","93152"\r\n'
    )
    _serve(
        monkeypatch,
        imgw_meteorology_api,
        {"kody_stacji": catalogue.encode("utf8"), "wykaz_stacji": codes.encode("cp1250")},
    )
    return _stations(ImgwMeteorologyRequest, ("daily", "climate"))


# IMGW-PIB data (CC BY-NC-ND 4.0), which the MIT licence of this repository does not cover; see
# docs/data/provider/data-use.md. Its credit, § 5 ust. 3 and 4 of its terms:
#   „Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowy Instytut Badawczy"
#   „Dane Instytutu Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowego Instytutu Badawczego zostały przetworzone"
#
# The daily synop lists the synop stations only (GH-3944): the rows of `kody_stacji.csv` that `wykaz_stacji.csv`
# (IMGW's list of the stations of its meteorological archives, served as it is published: cp1250, CRLF, the name and the
# five-character code quoted) gives a code of at most three digits. The catalogue below is real rows (read 2026-11-10):
# the synop stations Bielsko-Biała, Warszawa and, closed since 2000, Przemyśl; the climate and precipitation stations
# Pszczyna, Strzyżów and Starnin, whose ids end in 010 as the ids of two synop stations of the list end in the code of
# their per-station files (so that a code alone does not tell them apart); and Wrocław 351160425, a station of the
# catalogue that the archives do not hold (the synop station of the city is 351160424, which the stub leaves out).
# The wykaz also holds the row of GOŁYMIN-OŚRODEK as it is published: malformed, the name and the code `93668` in one
# pair of quotes with a quote missing, which the reader must leave alone.
def _imgw_meteorology_synop(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "LP.;Kod 9-znakowy;Nazwa stacji;Rzeka;Rok założenia;Szerokość geograficzna;Długość geograficzna;"
        "Wysokość n.p.m.\r\n"
        "2;249180010;Pszczyna;Pszczynka (2116);1954;49 59 44;18 55 09;270\r\n"
        "413;250240010;Strzyżów;Bug (266);2001;50 50 24;24 02 08;181\r\n"
        "588;253150010;Starnin;Rega (42);1961;53 57 57;15 27 24;36\r\n"
        "736;349190600;Bielsko-Biała;Biała (2114);1947;49 48 24;19 00 08;396\r\n"
        "743;349220695;PRZEMYŚL;San (22);1946;49 50 02;22 48 36;230\r\n"
        "761;351160425;WROCŁAW;Odra (1);1956;51 06 49;16 52 54;120\r\n"
        "774;352200375;Warszawa;Wisła (2);1918;52 09 46;20 57 40;106\r\n"
    )
    stations = (
        '"249180010","PSZCZYNA"," 5409"\r\n'
        '"250240010","STRZYŻÓW"," 5927"\r\n'
        '"252200360","GOŁYMIN-OŚRODEK,93668"               \r\n'
        '"253150010","STARNIN","92143"\r\n'
        '"349190600","BIELSKO-BIAŁA","  600"\r\n'
        '"349220695","PRZEMYŚL","  695"\r\n'
        '"352200375","WARSZAWA","  375"\r\n'
    )
    _serve(
        monkeypatch,
        imgw_meteorology_api,
        {"kody_stacji": catalogue.encode("utf8"), "wykaz_stacji": stations.encode("cp1250")},
    )
    return _stations(ImgwMeteorologyRequest, ("daily", "synop"))


# IMGW-PIB data (CC BY-NC-ND 4.0), which the MIT licence of this repository does not cover; see
# docs/data/provider/data-use.md. Its credit, § 5 ust. 3 and 4 of its terms:
#   „Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowy Instytut Badawczy"
#   „Dane Instytutu Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowego Instytutu Badawczego zostały przetworzone"
def _imgw_hydrology(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "LP.;Kod 9-znakowy;Nazwa stacji;Rzeka;Rok założenia;Szerokość geograficzna;Długość geograficzna;"
        "Rzędna zera wodowskazu;Kilometr biegu rzeki\r\n"
        "1;149180010;Krzyżanowice;Odra (1);1927;49 59 37;18 17 14;184.806;713.04\r\n"
        "55;149190360;LUDŹMIERZ ;Lepietnica (2141156);1922;49 28 07;19 58 32;596.044;0.27\r\n"
        "58;149190390;LUDŹMIERZ;Wielki Rogoźnik (214116);1924;49 27 34;19 59 12;592.828;0.4\r\n"
        "791;154160150;Darłowo;Morze Bałtyckie (0);1819;54 26 25;16 22 40;-4.904;\r\n"
        "792;154160160;Zielnowo;Wieprza (46);2024;54 26 31;16 28 32;;10.23\r\n"
    )
    _serve(monkeypatch, imgw_hydrology_api, {"kody_stacji": catalogue.encode("utf8")})
    return _stations(ImgwHydrologyRequest, ("daily", "hydrology"))


def _chmi_catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    catalogue = (
        "WSI,GH_ID,BEGIN_DATE,END_DATE,FULL_NAME,GEOGR1,GEOGR2,ELEVATION,\n"
        "0-20000-0-11406,L3CHEB01,1863-10-01T00:00Z,1919-12-31T23:59Z,Cheb,12.362892,50.076212,458,\n"
        "0-20000-0-11406,L3CHEB01,1933-05-07T00:00Z,1938-04-30T23:59Z,Cheb,12.3889,50.0739,471,\n"
        "0-20000-0-11406,L3CHEB01,2001-01-01T00:00Z,3999-12-31T23:59Z,Cheb,12.391389,50.068333,483,\n"
        "0-203-0-20303032003,O1JAVR01,2010-12-09T00:00Z,2023-03-22T10:20Z,Třinec  Oldřichovice  Javorový ,"
        "18.627222,49.628333,930,\n"
        "0-203-0-20303032003,O1JAVR01,2025-04-03T16:00Z,3999-12-31T23:59Z,Třinec  Oldřichovice  Javorový ,"
        "18.627222,49.628333,930,\n"
        "0-203-0-41302035001,B1NLHO01,1957-02-01T00:00Z,1959-11-30T23:59Z,Nová Lhota,17.5947,48.8614,500,\n"
        "0-203-0-41302035001,B1NLHO01,1976-07-20T00:00Z,1980-06-30T23:59Z,Nová Lhota  ?,17.6133,48.8736,420,\n"
        "0-203-0-11566,P2SADS01,1897-01-01T00:00Z,1934-12-31T23:59Z,Sadská,14.9833,50.1333,187,\n"
        "0-203-0-11566,P2SADS01,1936-01-01T00:00Z,1945-12-31T23:59Z,Sadská,14.9833,50.1333,187,\n"
        # active, with files in the monthly and annual directories only (the rows CHMI added on 2026-10-27, GH-3259): no
        # daily file, so none of the lists of the stub names it, the sub-daily ones included (GH-3623)
        "0-203-0-10101019002,H4DDHP01,2009-09-01T00:00Z,3999-12-31T23:59Z,Dolní Dvůr  Hanapetrova paseka,"
        "15.654731,50.676074,875,\n"
        # the two stations of abroad of the list (GH_ID `Z...`, 2026-10-29), for which the portal has no file: the
        # reader leaves them out. The daily list is cut by the files and would lose them anyway; the hourly one is
        # not, so the rules of the catalogue fail on them there if the reader keeps them (GH-3589)
        "0-20000-0-04030,ZIS04030,2015-01-01T00:00Z,3999-12-31T23:59Z,Reykjavik,-21.903905,64.127653,51,\n"
        "0-20000-0-89055,ZAR89055,2010-01-01T00:00Z,2020-01-31T23:59Z,Marambio  Base,56.623056,64.233056,196,\n"
    )
    _serve(monkeypatch, chmi_api, {"meta1.csv": catalogue.encode("utf8")})


def _chmi_daily_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the directories of the daily elements, which cut the daily list and, since GH-3623, the sub-daily ones.

    The files are those of the stations above as listed (2026-10-21), among them elements the provider does not read
    (`TPM`, `API30`), and the other directories are left out: Sadská, a station closed in 1945, has no file, nor has
    Dolní Dvůr (GH-3259).
    """
    base = f"{chmi_api._BASE_URL}/data/daily"  # noqa: SLF001
    files = {
        f"{base}/temperature/": [
            *("0-20000-0-11406-T", "0-20000-0-11406-TMA", "0-20000-0-11406-TMI", "0-20000-0-11406-TPM"),
            "0-203-0-20303032003-T",
        ],
        f"{base}/precipitation/": ["0-20000-0-11406-API30", "0-20000-0-11406-SRA", "0-203-0-41302035001-SRA"],
    }

    def list_files(url: str, *_args: object, **_kwargs: object) -> list[str]:
        return [f"{url}dly-{name}.csv" for name in files.get(url, [])]

    monkeypatch.setattr(data_index, "list_files", list_files)
    monkeypatch.setattr(chmi_api, "list_remote_files_fsspec", list_files)


def _chmi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    _chmi_catalogue(monkeypatch)
    _chmi_daily_files(monkeypatch)
    return _stations(ChmiObservationRequest, ("daily", "data"))


def _chmi_hourly(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the sub-daily lists are cut by the end of the period (2018, when their files begin) and the daily files, not by
    # their own (GH-3623): Cheb and Javorový stay, Nová Lhota (closed 1980) and Sadská (1945) go, though Nová Lhota
    # has a daily file, and so does Dolní Dvůr (active, no daily file)
    _chmi_catalogue(monkeypatch)
    _chmi_daily_files(monkeypatch)
    return _stations(ChmiObservationRequest, ("hourly", "data"))


def _geosphere(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "id,Synopstationsnummer,Stationsname,Länge [°E],Breite [°N],Höhe [m],Startdatum,Enddatum,Bundesland,"
        "Sonnenschein,Globalstrahlung,Synop,Verknüpfungsnummer,Startdatum Teilzeitreihe,Enddatum Teilzeitreihe,"
        "zusammengesetzt\n"
        "1,,Aflenz,15.24069,47.54594,783.2,1983-05-01 00:00:00+00:00,2100-12-31 00:00:00+00:00,Steiermark,"
        "True,True,,,,,ja\n"
        "500,11021,Litschau,15.03831,48.95464,557.6,1983-11-01 00:00:00+00:00,2100-12-31 00:00:00+00:00,"
        "Niederösterreich,True,True,,57,1983-11-01 00:00:00+00:00,,nein\n"
        "2,,Aigen im Ennstal,14.13826,47.53278,641.0,1939-03-01 00:00:00+00:00,2100-12-31 00:00:00+00:00,"
        "Steiermark,True,True,,,,,ja\n"
        "12,,Baden,16.235556,48.011391,244.8,1954-04-01 00:00:00+00:00,2012-05-31 23:59:59+00:00,"
        "Niederösterreich,True,False,,,,,ja\n"
    )
    _serve(monkeypatch, geosphere_api, {"metadata/stations": catalogue.encode("utf8")})
    return _stations(GeosphereObservationRequest, ("daily", "data"))


def _ghcn_hourly(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
        "FRU65344001,43.188,0.0,360.0,,TARBES-LOURDES-PYRENEES,,,,,FR\n"
        "UKU68-00010,51.48,0.0,48.5,,GREENWICH ROYAL OBSERVATORY,,,,,GB\n"
        "ARM00087500,0.0,0.0,-999.0,,BOGUS ARGENTINEAN,,,87500,,AR\n"
        "ARM00087869,0.0,0.0,-999.0,,NAME AND LOC UNKN,,,87869,,AR\n"
        "BRA00822001,-2.983,-69.583,-999.0,,IPIRANGA(?),,,,,BR\n"
        "RUU71-00102,135.117,48.8,-999.9,,CHABAROWKA,,,,,XX\n"
        "RUU71-00113,104.367,52.283,-999.9,,IRKUTSK,,,,,XX\n"
    )
    # the first and the last year of each station in `ghcnh-inventory.txt` (read 2026-12-01), which gives the start
    # of each station (GH-4569); its last month is not read, the file lags by source
    inventory = (
        "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
        "GMI0000EDDH 1928      0     0     0    30     0     0     0     0     0     0     0     0\n"
        "GMI0000EDDH 2026   1477  1233     0     0     0     0     0     0     0     0     0     0\n"
        "FRU65344001 1949    180   221   248   236   248   240   248   248   240   248   240   248\n"
        "FRU65344001 2024    744   696   744   676     0     0     0     0     0     0     0     0\n"
        "UKU68-00010 1900     93    84    93    90    93    90    93    93    90    93    90    93\n"
        "UKU68-00010 1910     93    84    93    90    93    90    93    93    90    93    90    93\n"
        "BRA00822001 1984      0     0     0     0     0     0     0     0     0     0     1     0\n"
        "RUU71-00102 1878    186   168   186   180   186   180   186   186   180   186   180   186\n"
        "RUU71-00102 1880    186   174   186   180   186   180   186   186   180   186   180   186\n"
        "RUU71-00113 1873    112   168   180   175   182   168   178   178   176   163   168   174\n"
        "RUU71-00113 1879    186   168   186   180   186   180   186   186   180   186   180   185\n"
        "ARM00087500 1939      0     0     0     0     0    89    92    92    90    93    90     0\n"
        "ARM00087500 1942     93    84    93    89    92    90    92    93     0     0     0     0\n"
        "ARM00087869 1974      0     0     0     0     0     0     0     0     0     0     0    10\n"
        "ARM00087869 1975      0     0     0     0     0     2     0     0     0     0     0     0\n"
    )
    _serve(
        monkeypatch,
        ghcn_api,
        {"ghcnh-station-list": catalogue.encode("utf8"), "ghcnh-inventory": inventory.encode("utf8")},
    )
    return _stations(NoaaGhcnRequest, ("hourly", "data"))


def _ghcn_daily(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    stations = (
        "BR000269000  -2.9830  -69.5830    0.0    IPIRANGA(?)                            82200\n"
        "FRE00104116  43.1881    0.0000  360.0    TARBES - OSSUN                         07621\n"
        "GM000010147  53.6350    9.9900   11.0    HAMBURG FUHLSBUETTEL           GSN     10147\n"
        "GME00102292  51.4358   12.2414  131.0    LEIPZIG-SCHKEUDITZ                     10469\n"
        # a station the inventory has no line for, and no data file either: the catalogue leaves it out (GH-3260)
        "CAN03010010  54.2833 -112.9667  664.0 AB ABEE AGDM                              71285\n"
    )
    # the stations that report this year have no end, so the rule against an end in the future holds them (GH-2643)
    this_year = dt.datetime.now(dt.UTC).year
    inventory = (
        "BR000269000  -2.9830  -69.5830 PRCP 1979 1996\n"
        f"FRE00104116  43.1881    0.0000 TMAX 1946 {this_year}\n"
        f"GM000010147  53.6350    9.9900 TMAX 1891 {this_year}\n"
        f"GME00102292  51.4358   12.2414 TMAX 1934 {this_year}\n"
    )
    _serve(
        monkeypatch,
        ghcn_api,
        {"ghcnd-stations": stations.encode("utf8"), "ghcnd-inventory": inventory.encode("utf8")},
    )
    return _stations(NoaaGhcnRequest, ("daily", "data"))


def _ipma(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    def feature(station_id: int, name: str, lon: float, lat: float) -> dict[str, Any]:
        return {
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "type": "Feature",
            "properties": {"idEstacao": station_id, "localEstacao": name},
        }

    catalogue = [
        feature(1210881, "Olhão, EPPO", -7.821, 37.033),
        feature(1210883, "Tavira", -7.62050375, 37.12166968),
        feature(6210817, "Ponte de Sôr / Aeródromo", -8.05417, 39.21536),
    ]
    # the feed of the last day names a station by its id, with a reading or `null` for each hour
    feed = {
        "2026-10-21T19:00": {"1210881": {"temperatura": 16.5, "humidade": 68.0}, "1210883": None},
        "2026-10-21T20:00": {"1210881": {"temperatura": 15.9, "humidade": 71.0}, "1210883": {"temperatura": 15.1}},
    }
    bodies = {
        "stations.json": json.dumps(catalogue).encode("utf8"),
        "observations.json": json.dumps(feed).encode("utf8"),
    }
    _serve(monkeypatch, ipma_api, bodies)
    return _stations(IpmaObservationRequest, ("hourly", "data"))


def _hungaromet(resolution: str, dataset: str = "data") -> Callable[[pytest.MonkeyPatch], pl.DataFrame]:
    """Build the stub of a dataset of HungaroMet: its station list and the listings of the directories of the archives.

    The lists are rows of the real ones and the listings the real names of the stations used, read 2026-12-21
    (`tests/provider/hungaromet/observation/fixtures.py`), with the files the directories hold besides the archives.
    """

    def build(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
        hungaromet_fixtures.serve(monkeypatch)
        monkeypatch.setattr(data_index, "list_files", hungaromet_fixtures.listing)
        return _stations(HungaroMetObservationRequest, (resolution, dataset))

    return build


def _nrcs_snotel(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # three of the 919 stations of `/services/v1/stations?stationTriplets=*:*:SNTL` (read 2026-12-17), as the API
    # writes them: the first of California by id, Red Mountain Pass and the first of Alaska, whose clock is UTC-9. The
    # elevation is in feet, the dates are the station's own standard time, and 2100-01-01 is "still in service"
    catalogue = [
        {
            "stationTriplet": "301:CA:SNTL",
            "stationId": "301",
            "stateCode": "CA",
            "networkCode": "SNTL",
            "name": "Adin Mtn",
            "dcoCode": "OR",
            "countyName": "Modoc",
            "huc": "180200021403",
            "elevation": 6170.0,
            "latitude": 41.23583,
            "longitude": -120.79192,
            "dataTimeZone": -8.0,
            "shefId": "ADMC1",
            "operator": "NRCS",
            "beginDate": "1983-10-01 00:00",
            "endDate": "2100-01-01 00:00",
        },
        {
            "stationTriplet": "713:CO:SNTL",
            "stationId": "713",
            "stateCode": "CO",
            "networkCode": "SNTL",
            "name": "Red Mountain Pass",
            "dcoCode": "CO",
            "countyName": "San Juan",
            "huc": "140801040103",
            "elevation": 11060.0,
            "latitude": 37.89168,
            "longitude": -107.71389,
            "dataTimeZone": -8.0,
            "shefId": "RMPC2",
            "operator": "NRCS",
            "beginDate": "1979-10-01 00:00",
            "endDate": "2100-01-01 00:00",
        },
        {
            "stationTriplet": "1267:AK:SNTL",
            "stationId": "1267",
            "stateCode": "AK",
            "networkCode": "SNTL",
            "name": "Alexander Lake",
            "dcoCode": "AK",
            "countyName": "Matanuska-Susitna",
            "huc": "190205051106",
            "elevation": 170.0,
            "latitude": 61.7493,
            "longitude": -150.89199,
            "dataTimeZone": -9.0,
            "shefId": "ALXA2",
            "operator": "NRCS",
            "beginDate": "2014-08-28 00:00",
            "endDate": "2100-01-01 00:00",
        },
    ]
    _serve(monkeypatch, nrcs_api, {"/stations": json.dumps(catalogue).encode("utf8")})
    return _stations(NrcsSnotelRequest, ("daily", "snowpack"))


def _lhmt(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    catalogue = [
        {"code": "akmenes-ams", "name": "Akmenės AMS", "coordinates": {"latitude": 56.24992, "longitude": 22.73081}},
        {"code": "alytaus-ams", "name": "Alytaus AMS", "coordinates": {"latitude": 54.412435, "longitude": 24.063274}},
        {"code": "anyksciu-ams", "name": "Anykščių AMS", "coordinates": {"latitude": 55.51735, "longitude": 25.1178}},
    ]
    _serve(monkeypatch, lhmt_api, {"/stations": json.dumps(catalogue).encode("utf8")})
    return _stations(LhmtObservationRequest, ("hourly", "data"))


# positions are degrees and minutes (`44.50` is 44°50'), west and south signed
MOSMIX_CATALOGUE = (
    "ID    ICAO NAME                 LAT    LON     ELEV\n"
    "----- ---- -------------------- -----  ------- -----\n"
    "01001 ENJA JAN MAYEN             70.56   -8.40    10\n"
    "03772 EGLL LONDON                51.29   -0.27    24\n"
    "07510 LFBD BORDEAUX              44.50   -0.42    49\n"
    "10147 EDDH HAMBURG-FU.           53.38   10.00    16\n"
    " A191 ---- WAGERSROTT            54.40    9.49    40\n"
    "23205 ---- NAR?JAN-MAR           67.38   53.01   139\n"
    "72520 KPIT PITTSBURGH INT.       40.30  -80.13   367\n"
)


# the ids the reader must give a station of the MOSMIX catalogue (GH-4070): the `ICAO` column, `----` being none, and
# the `station_id` as the WMO number where it is five digits. `A191` is an id of DWD's own, which is no WMO number
MOSMIX_IDS: dict[str, dict[str, Any]] = {
    "01001": {"wmo_id": "01001", "icao_id": "ENJA", "wigos_id": None},
    "10147": {"wmo_id": "10147", "icao_id": "EDDH", "wigos_id": None},
    "72520": {"wmo_id": "72520", "icao_id": "KPIT", "wigos_id": None},
    "23205": {"wmo_id": "23205", "icao_id": None, "wigos_id": None},
    "A191": {"wmo_id": None, "icao_id": None, "wigos_id": None},
}


def _dwd_mosmix(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    _serve(monkeypatch, dwd_catalogue, {"mosmix_stationskatalog": MOSMIX_CATALOGUE.encode("latin-1")})
    return _stations(DwdMosmixRequest, ("hourly", "small"))


def _aemet(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the inventory needs a key, so it is served in place of the download of `_fetch_datos`; the names and ids are
    # those the list pads with blanks (GH-2654), the positions and provinces worded after the list's own shape
    # (degrees, minutes and seconds with the hemisphere). `indsinop` is the synoptic indicative, the WMO number, blank
    # for a station that is no synoptic one; Madrid Retiro has the WMO number 08222 (WMO's register, the stub's value
    # is not read from the live list, which needs a key, GH-4070)
    def row(
        station_id: str, name: str, region: str, lat: str, lon: str, elevation: str, synoptic: str = ""
    ) -> dict[str, str]:
        return {
            "indicativo": station_id,
            "nombre": name,
            "provincia": region,
            "altitud": elevation,
            "latitud": lat,
            "longitud": lon,
            "indsinop": synoptic,
        }

    catalogue = [
        row("2847X", "PEDROSILLO DE LOS AIRES   ", "SALAMANCA", "405512N", "060328W", "888"),
        row("2863C", "PEDRAZA DE ALBA  ", "SALAMANCA", "405347N", "053022W", "840"),
        row("3195", "MADRID, RETIRO", "MADRID", "402441N", "034040W", "667", "08222"),
        row("B434X", "PORTOCOLOM  ", "ILLES BALEARS", "391259N", "031218E", "5"),
        row("C314Z", "VALLEHERMOSO, ALTO IGUALERO  ", "SANTA CRUZ DE TENERIFE", "281134N", "172221W", "790"),
    ]
    payload = json.dumps(catalogue).encode("latin-1")
    monkeypatch.setattr(aemet_api, "_fetch_datos", lambda *_args, **_kwargs: payload)
    request = AemetObservationRequest(
        parameters=[("daily", "data")], settings=Settings(cache_disable=True, auth={"aemet": "stub"})
    )
    return request.all().df


def _metoffice(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the archive needs a CEDA login, so the token and the release are given and the catalogue is served in the
    # BADC-CSV of the archive; the names are those the list pads with a blank (GH-2654), the rest worded after it
    catalogue = (
        "Conventions,G,BADC-CSV,1\n"
        "data\n"
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year\n"
        '00470,"GARSTON, BUILDING RESEARCH ",garston-bre,hertfordshire,Met Office,51.69,-0.37,85,1952,1976\n'
        "01316,PORTLAND ,portland,dorset,Met Office,50.54,-2.45,12,1941,2003\n"
        "04857,BRAISEWORTH HALL ,braiseworth-hall,suffolk,Met Office,52.33,1.13,45,1969,2005\n"
        "12812,STONETHWAITE ,stonethwaite,cumbria,Met Office,54.5,-3.15,150,1960,2009\n"
        "end data\n"
    )
    monkeypatch.setattr(metoffice_api, "get_ceda_token", lambda _settings: "token")
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda _settings, _token: "202607")
    _serve(monkeypatch, metoffice_api, {"station-metadata": catalogue.encode("utf8")})
    return _stations(MetOfficeObservationRequest, ("daily", "rain"))


def _metno_frost(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the list needs a client, so a stub of one is given. The two requests of the catalogue are served with the rows of
    # the real answers of 2026-11-07, cut to the stations that show a rule (`catalogue_rows.py`): the sources, which
    # list the closed stations too (names padded with a blank, GH-2654; ids with their `SN` prefix; the stamps as ISO
    # text; the position as lon, lat), and the declared series of every station, which the start and the end are read
    # from (GH-3847, GH-3864)
    _serve(
        monkeypatch,
        frost_api,
        {
            "sources/v0.jsonld": json.dumps(frost_rows.SOURCES).encode("utf8"),
            "availableTimeSeries/v0.jsonld": json.dumps(frost_rows.SERIES).encode("utf8"),
        },
    )
    served = frost_api.download_file

    def download_file(*, url: str, **kwargs: Any) -> File:  # noqa: ANN401
        # the ids are in the answer only if the request names them in its `fields` (GH-4070)
        if "sources/v0.jsonld" in url:
            missing = [name for name in ("wmoId", "wigosId", "icaoCodes") if name not in url]
            assert not missing, f"the sources request does not ask for {missing}: {url}"
        return served(url=url, **kwargs)

    monkeypatch.setattr(frost_api, "download_file", download_file)
    request = MetnoFrostRequest(
        parameters=[("hourly", "data")],
        settings=Settings(cache_disable=True, auth={"metno_frost": ("stub-client", "stub-secret")}),
    )
    return request.all().df


def question_mark_in_the_name(row: dict[str, Any]) -> bool:
    """Say whether a name is damaged by a question mark and by nothing worse."""
    return "?" in row["name"] and not has_encoding_damage(row["name"], question_marks=False)


# a source that writes a character it cannot encode as a question mark leaves a name such as NAR?JAN-MAR or IPIRANGA(?)
QUESTION_MARK = "the source writes a character it could not encode as a question mark"
GHCN_NO_POSITION = Accepted(
    "coordinates_missing",
    "the list gives the BOGUS and the NAME AND LOC UNKN placeholders 0, 0 and the two historic Russian stations "
    "latitudes of 135 and 104; none has a position (GH-2380), and a station without one is picked by no search",
    where=lambda row: (
        (row["name"] or "").startswith(("BOGUS ", "NAME AND LOC")) or (row["station_id"] or "").startswith("RUU71-")
    ),
)
# the rigs, ships and gliders of Frost's list (GH-2655)
FROST_NO_POSITION = Accepted(
    "coordinates_missing",
    "52 of the 4179 SensorSystem sources (2026-11-07, closed ones included) have no geometry and no position in any "
    "other field: ships, rigs and gliders (SN76999 SCARABEO 8, SN20930 POLARSTERN, SN20957 SG644 GLIDER), which move; "
    "they stay in the list and no search picks them (GH-2655)",
    where=lambda row: row["latitude"] is None and row["longitude"] is None,
)
POLLEN_NO_POSITION = Accepted(
    "coordinates_missing",
    "DWD ships no shape and no position of the 27 regions of its pollen forecast (`Beschreibung_pollen_s31fg.pdf`): "
    "they are found by name or id, and a search by place finds none (GH-4088)",
)
GHCN_NAMES = Accepted(
    "name_encoding", f"the list names stations IPIRANGA(?) and alike: {QUESTION_MARK}", question_mark_in_the_name
)

DWD_NAMES = Accepted("name_encoding", f"the station catalogue of DWD: {QUESTION_MARK}", question_mark_in_the_name)
CHMI_NAME = Accepted(
    "name_encoding",
    "the list names the station `Nová Lhota  ?` in its last period (1976 to 1980), the source's own value",
    where=lambda row: row["station_id"] == "0-203-0-41302035001",
)

# the stations of the Environment Agency's hydrology listing (`?_limit=20000`, 9537 stations on 2026-10-15) that are
# not of the common shape, trimmed to the fields the reader reads and `colocatedStation` (GH-2933). "Beach's Mill"
# has two spellings of its name, so `label` is an array there, and "Udford" has closed twice, so `dateClosed` is;
# of the 9537 stations 1 has each, and 821 have a `colocatedStation` array, which the reader does not read. "Banks
# Road" has no position and no `easting` or `northing`, "Burton Coggles" has a measure with no `period`, and "Beer
# Football Ground" is a borehole
EA_HYDROLOGY_LISTING = [
    {
        "label": ["Beach's Mill", "Beach'S Mill"],
        "notation": "fcdd7420-c000-4db7-99fa-3835a65372fe",
        "nrfaStationID": "37006",
        "RLOIid": "6149",
        "easting": 569009,
        "northing": 207165,
        "lat": 51.737703,
        "long": 0.446302,
        "dateOpened": "1962-04-01",
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-flow-i-900-m3s-qualified",
                "parameter": "flow",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-flow-min-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/minimum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-flow-m-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/mean"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-level-i-900-m-qualified",
                "parameter": "level",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-flow-max-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/maximum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-level-min-86400-m-qualified",
                "parameter": "level",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/minimum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/fcdd7420-c000-4db7-99fa-3835a65372fe-level-max-86400-m-qualified",
                "parameter": "level",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/maximum"},
            },
        ],
    },
    {
        "label": "Udford",
        "notation": "ab5db73f-059e-4d10-9b92-5a640db3c1ab",
        "nrfaStationID": "76003",
        "RLOIid": "5141",
        "easting": 357570,
        "northing": 530450,
        "lat": 54.667313,
        "long": -2.659359,
        "dateOpened": "1976-01-06",
        "dateClosed": ["2015-01-31", "2024-03-14"],
        "colocatedStation": [
            {"@id": "http://environment.data.gov.uk/hydrology/id/stations/ab5db73f-059e-4d10-9b92-5a640db3c1ab_762007"}
        ],
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-level-i-900-m-qualified",
                "parameter": "level",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-flow-i-900-m3s-qualified",
                "parameter": "flow",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-level-max-86400-m-qualified",
                "parameter": "level",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/maximum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-flow-m-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/mean"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-level-min-86400-m-qualified",
                "parameter": "level",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/minimum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-flow-max-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/maximum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/ab5db73f-059e-4d10-9b92-5a640db3c1ab-flow-min-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/minimum"},
            },
        ],
    },
    # a station that is two stations of River Levels on the Internet: `RLOIid` is an array of two there (52 of the 1808
    # stations that have one), in no order the reader may rely on (GH-4070)
    {
        "label": "Iwood",
        "notation": "959f3e4f-bb6e-4f4a-8082-0157eea99482",
        "nrfaStationID": "52017",
        "RLOIid": ["3416", "3060"],
        "easting": 345173,
        "northing": 163064,
        "lat": 51.363977,
        "long": -2.78889,
        "dateOpened": "1973-03-12",
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/959f3e4f-bb6e-4f4a-8082-0157eea99482-level-i-900-m-qualified",
                "parameter": "level",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/959f3e4f-bb6e-4f4a-8082-0157eea99482-flow-i-900-m3s-qualified",
                "parameter": "flow",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
        ],
    },
    {
        "label": "Beer Football Ground",
        "notation": "3e7d8886-824c-4c3b-80d3-038758ba3179",
        "easting": 311900,
        "northing": 98773,
        "lat": 50.781813,
        "long": -3.25102,
        "dateOpened": "2016-04-19",
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/3e7d8886-824c-4c3b-80d3-038758ba3179-gw-logged-i-subdaily-mAOD-qualified",
                "parameter": "level",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            }
        ],
    },
    {
        "label": "Banks Road",
        "notation": "32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028",
        "dateOpened": "1999-08-22",
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028-flow-min-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/minimum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028-flow-max-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/maximum"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028-flow-m-86400-m3s-qualified",
                "parameter": "flow",
                "period": 86400,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/mean"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028-flow-i-900-m3s-qualified",
                "parameter": "flow",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
        ],
    },
    {
        "label": "Burton Coggles",
        "notation": "c7e13884-4a02-4df3-b184-09aea28cf8e8_3_020",
        "easting": 498965,
        "northing": 325135,
        "lat": 52.814674,
        "long": -0.533054,
        "dateOpened": "1974-07-30",
        "colocatedStation": [
            {"@id": "http://environment.data.gov.uk/hydrology/id/stations/c7e13884-4a02-4df3-b184-09aea28cf8e8"}
        ],
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/c7e13884-4a02-4df3-b184-09aea28cf8e8_3_020-gw-logged-i-subdaily-mAOD-qualified",
                "parameter": "level",
                "period": 900,
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/c7e13884-4a02-4df3-b184-09aea28cf8e8_3_020-gw-dipped-i-mAOD-qualified",
                "parameter": "level",
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            },
        ],
    },
    {
        "label": "Siddington",
        "notation": "0a037c75-cb02-4c6f-a717-a8a1132b132e_SU09_56",
        "easting": 404065,
        "northing": 199885,
        "lat": 51.697692,
        "long": -1.942576,
        "dateClosed": "1982-11-11",
        "colocatedStation": [
            {"@id": "http://environment.data.gov.uk/hydrology/id/stations/0a037c75-cb02-4c6f-a717-a8a1132b132e"}
        ],
        "measures": [
            {
                "@id": "http://environment.data.gov.uk/hydrology/id/measures/0a037c75-cb02-4c6f-a717-a8a1132b132e_SU09_56-gw-dipped-i-mAOD-qualified",
                "parameter": "level",
                "valueStatistic": {"@id": "http://environment.data.gov.uk/reference/def/core/instantaneous"},
            }
        ],
    },
]
EA_NO_POSITION = Accepted(
    "coordinates_missing",
    "the listing gives the station Banks Road no position, the only one of 9537; a station without one is picked by "
    "no search, and its readings are still reached by its id (GH-2933)",
    where=lambda row: row["station_id"] == "32f5b1ea-29f7-4d6c-b473-a9e5da0e59d1_U30028",
)


def _ea_hydrology(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    _serve(monkeypatch, ea_api, {"stations.json": json.dumps({"items": EA_HYDROLOGY_LISTING}).encode("utf8")})
    return _stations(EAHydrologyRequest, ("15_minutes", "data"))


def _dwd_poi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the stations are those of the MOSMIX catalogue that have a report file, whose name pads an id of four characters
    # with an underscore (`A191_-BEOB.csv`, as listed on 2026-10-15)
    _serve(monkeypatch, dwd_catalogue, {"mosmix_stationskatalog": MOSMIX_CATALOGUE.encode("latin-1")})
    base = "https://opendata.dwd.de/weather/weather_reports/poi/"
    files = [f"{base}{station_id:_<5}-BEOB.csv" for station_id in ("01001", "10147", "A191", "23205")]
    monkeypatch.setattr(poi_api, "list_remote_files_fsspec", lambda *_args, **_kwargs: files)
    return _stations(DwdPoiRequest, ("hourly", "data"))


# the position the reader must give a station of `dwd/dmo`, in decimal degrees: the list writes degrees and minutes
# (`70.56` is 70 degrees 56 minutes, which is 70.93), and no rule can tell 70.93 from 70.56. A station DWD publishes at
# the wrong place is expected at the place it is (GH-2646, GH-2897)
DMO_POSITIONS: dict[str, tuple[float, float]] = {
    "01001": (70.93, -8.67),  # JAN MAYEN: minutes behind whole degrees, a west longitude
    "03377": (53.17, -0.52),  # WADDINGTON, published `.31` east for 0.52 west
    "03772": (51.48, -0.45),  # LONDON: `-.27`, the minus before the missing whole degrees
    "08286": (39.95, -0.07),  # CASTELLON DE LA PLAN: `. 4` is 4 minutes and not 40, published east for west
    "08370": (38.78, 0.17),  # JAVEA, published `-.10` west for 0.17 east
    "43599": (-0.68, 73.15),  # GAN: a south latitude of minutes only
    "61226": (16.27, -0.05),  # GAO: `.-3`, the minus behind the point, which is 3 minutes west
    "63705": (0.05, 32.45),  # ENTEBBE: a latitude `. 3`, 3 minutes with a blank for the tens
    "82106": (-0.13, -67.07),  # SAO GABRIEL CACHOEI: `.-8` south of the equator
    "F9424": (-22.15, -49.07),  # BAURU, published 22.15 north for south
    "P0563": (51.87, -0.37),  # LONDON LUTON, published `.22` east for 0.37 west
}
DMO_EXPECTED: dict[str, dict[str, Any]] = {
    station_id: {"latitude": latitude, "longitude": longitude}
    for station_id, (latitude, longitude) in DMO_POSITIONS.items()
}
# the ids it must give (GH-4070): the ICAO column, and the station id as the WMO number where it is five digits; the
# alphanumeric ids of DWD's own (`F9424`, `P0563`) are no WMO numbers
for _station_id, (_wmo_id, _icao_id) in {
    "01001": ("01001", "ENJA"),
    "01025": ("01025", None),
    "03377": ("03377", None),
    "10147": ("10147", "EDDH"),
    "82106": ("82106", "SBUA"),
    "F9424": (None, "SBAE"),
    "P0563": (None, "EGGW"),
}.items():
    DMO_EXPECTED.setdefault(_station_id, {}).update({"wmo_id": _wmo_id, "icao_id": _icao_id, "wigos_id": None})


def _dwd_dmo(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `dmo_stationsliste_txt.asc` (2026-10-15, 5811 stations), the rows that showed a defect: a position with no whole
    # degrees (`.31`, `-.27`), a blank for the tens of minutes (`. 4`, `. 3`) and a minus behind the point (`.-3`,
    # `.-8`), which the sign of a west or south position is lost with (GH-2897), and the stations DWD publishes at the
    # wrong place (GH-2646). The list is no country's, so the rules hold these rows to a position that is there and
    # on Earth, and `DMO_POSITIONS` to where it is
    catalogue = (
        "ID    ICAO NAME                 LAT    LON     ELEV\r\n"
        "----- ---- -------------------- -----  ------- -----\r\n"
        "01001 ENJA JAN MAYEN             70.56   -8.40    10\r\n"
        "01025 ---- TROMSOE               69.41   18.55    10\r\n"
        "03377 ---- WADDINGTON            53.10     .31    68\r\n"
        "03768 ---- FARNBOROUGH           51.17     .46    65\r\n"
        "03772 EGLL LONDON                51.29    -.27    24\r\n"
        "08286 LECN CASTELLON DE LA PLAN  39.57     . 4    36\r\n"
        "08370 ---- JAVEA/YUNTAMIEN       38.47    -.10    15\r\n"
        "10147 EDDH HAMBURG-FU.           53.38   10.00    16\r\n"
        "43599 VRGN GAN                    -.41   73.09     2\r\n"
        "61226 GAGO GAO                   16.16     .-3   265\r\n"
        "63705 HUEN ENTEBBE                 . 3   32.27  1155\r\n"
        "82106 SBUA SAO GABRIEL CACHOEI     .-8  -67.04    90\r\n"
        "F9424 SBAE BAURU/AREALVA APT.    22.09  -49.04   594\r\n"
        "P0563 EGGW LONDON LUTON          51.52     .22   160\r\n"
    )
    _serve(monkeypatch, dmo_api, {"dmo_stationsliste_txt": catalogue.encode("latin-1")})
    # the product forecasts for the stations that have a directory, here every one the list names
    ids = [line[:5] for line in catalogue.splitlines()[2:]]
    directories = [{"name": f"single_stations/{station_id}/"} for station_id in ids]
    monkeypatch.setattr(dmo_api, "list_remote_directory_fsspec", lambda *_args, **_kwargs: directories)
    return _stations(DwdDmoRequest, ("hourly", "icon"))


# what the reader must give of the stations of `dwd/observation`, read from the lines of its stub: the name is every
# word between the position and the region, and a trailing `Frei` is no part of either
OBSERVATION_EXPECTED: dict[str, dict[str, Any]] = {
    "00001": {
        "name": "Aach",
        "region": "Baden-Württemberg",
        "elevation": 478.0,
        "latitude": 47.8413,
        "longitude": 8.8493,
    },
    "00003": {"name": "Aachen", "wmo_id": "10501"},
    # `SY` and `MN` carry an id of DWD's own (`Q870`), which is no WMO number. The `wigos_id` of the stations that OSCAR
    # lists as `0-276-3-<Stations_ID>` (the secondary stations; the stub of its register is `tests/model/oscar_rows.py`,
    # GH-4074): the id is DWD's without the zeros it is padded with, `00011` is `0-276-3-11`
    "00011": {
        "name": "Donaueschingen (Landeplatz)",
        "region": "Baden-Württemberg",
        "elevation": 680.0,
        "wmo_id": None,
        "wigos_id": "0-276-3-11",
    },
    "00197": {
        "name": "Arolsen-Volkhardinghausen, Bad",
        "region": "Hessen",
        "latitude": 51.3219,
        "longitude": 9.0558,
        "wigos_id": "0-276-3-197",
    },
    "00314": {
        "name": "Kubschütz, Kr. Bautzen",
        "region": "Sachsen",
        "latitude": 51.1604,
        "longitude": 14.5042,
        "wigos_id": "0-276-3-314",
    },
    "01332": {
        "name": "Falkenberg,Kr.Rottal-Inn",
        "region": "Bayern",
        "latitude": 48.4832,
        "longitude": 12.7241,
        "wigos_id": "0-276-3-1332",
    },
    "03657": {"name": "Nümbrecht auf dem Lindchen", "region": "Nordrhein-Westfalen", "elevation": 341.0},
}


def _dwd_observation(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `KL_Tageswerte_Beschreibung_Stationen.txt` (2026-10-15) with the blanks its lines are padded to a thousand
    # characters with cut off: names with blanks, commas and umlauts, a row with no `Frei`, and stations that report
    # today
    catalogue = (
        "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe\r\n"
        "----------- --------- --------- ------------- --------- --------- ----------------------------------------- "
        "---------- ------\r\n"
        "00001 19370101 19860630            478     47.8413    8.8493 Aach                                     "
        "Baden-Württemberg                        Frei\r\n"
        "00003 18910101 20110331            202     50.7827    6.0941 Aachen                                   "
        "Nordrhein-Westfalen                      Frei\r\n"
        "00011 19800901 20261013            680     47.9736    8.5205 Donaueschingen (Landeplatz)              "
        "Baden-Württemberg                        Frei\r\n"
        "00106 19710101 20061201            500     51.7976   10.4429 Altenau                                  "
        "Niedersachsen\r\n"
        "00197 19900801 20261013            365     51.3219    9.0558 Arolsen-Volkhardinghausen, Bad           "
        "Hessen                                   Frei\r\n"
        "00314 18631201 20261013            234     51.1604   14.5042 Kubschütz, Kr. Bautzen                   "
        "Sachsen                                  Frei\r\n"
        "01332 19660701 20261013            471     48.4832   12.7241 Falkenberg,Kr.Rottal-Inn                 "
        "Bayern                                   Frei\r\n"
        "03657 19830601 20150831            341     50.9081    7.5543 Nümbrecht auf dem Lindchen               "
        "Nordrhein-Westfalen                      Frei\r\n"
    )
    # the directory lists the description and a file for each station, named `tageswerte_KL_<id>_<from>_<to>_hist.zip`
    # (the names of 00001 and 00003 as listed, the others worded after them), but for Altenau (00106), which has none
    # in the directory (2026-10-15): the reader drops a station that is described and has no file
    base = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/"
    files = [f"{base}KL_Tageswerte_Beschreibung_Stationen.txt"]
    for line in catalogue.splitlines()[2:]:
        if line.startswith("00106"):
            continue
        files.append(f"{base}tageswerte_KL_{line[:5]}_{line[6:14]}_{line[15:23]}_hist.zip")
    # and the file of 01018, which the description has no line for (GH-3258)
    files.append(f"{base}tageswerte_KL_01018_19510101_20041231_hist.zip")
    monkeypatch.setattr(dwd_fileindex, "list_remote_files_fsspec", lambda *_args, **_kwargs: files)
    _serve(monkeypatch, dwd_metaindex, {"Beschreibung_Stationen": catalogue.encode("latin-1")})
    # the WMO numbers come from the Stationslexikon, a page of its own (GH-4073): the rows of `stationslexikon_rows`
    _serve(monkeypatch, dwd_stationslexikon, {"statlex_html": STATIONSLEXIKON})
    return _stations(DwdObservationRequest, ("daily", "climate_summary"), periods="historical")


def _dwd_derived(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `fg_duett_Beschreibung_Stationen.txt` (2026-10-15), whose stations are named `<name>_DUETT`, with the blanks its
    # lines are padded with cut off
    catalogue = (
        "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland\r\n"
        "----------- --------- --------- ------------- --------- --------- ----------------------------------------- "
        "----------\r\n"
        "18000 20240401 20261014            680     47.9736    8.5205 Donaueschingen (Landeplatz)_DUETT        "
        "Baden-Württemberg\r\n"
        "18001 20240401 20261014             44     52.9336    8.2370 Großenkneten_DUETT                       "
        "Niedersachsen\r\n"
        "18008 20240401 20261014              0     53.8633    8.1275 Leuchtturm Alte Weser_DUETT              "
        "Niedersachsen\r\n"
        "18020 20240401 20261014            365     51.3219    9.0558 Arolsen-Volkhardinghausen, Bad_DUETT     "
        "Hessen\r\n"
    )
    _serve(monkeypatch, derived_metaindex, {"fg_duett_Beschreibung_Stationen": catalogue.encode("latin-1")})
    # a file for each station, `stundenwerte_duett_FG_<id>_akt.zip` as listed
    base = (
        "https://opendata.dwd.de/climate_environment/CDC/derived_germany/climate/hourly/duett/radiation_global/recent/"
    )
    files = [f"{base}stundenwerte_duett_FG_{station_id}_akt.zip" for station_id in ("18000", "18001", "18008", "18020")]
    monkeypatch.setattr(dwd_fileindex, "list_remote_files_fsspec", lambda *_args, **_kwargs: files)
    return _stations(DwdDerivedRequest, ("hourly", "radiation_global"))


def _dwd_derived_soil(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `stations_list_soil.txt` (2026-10-21): the first two rows and two more, with the blanks the name and the
    # Bundesland are padded with (to 80 and 74 characters) cut off, latin-1, CRLF
    catalogue = (
        "Stationsindex; Höhe in m;Breite   ;Länge    ;Name;Bundesland\r\n"
        "           44;        44;    52.93;     8.24;Großenkneten;Niedersachsen\r\n"
        "           73;       374;    48.62;    13.06;Aldersbach-Kramersepp;Bayern\r\n"
        "         1001;        97;    51.65;    13.57;Doberlug-Kirchhain;Brandenburg\r\n"
        "         1048;       228;    51.13;    13.75;Dresden-Klotzsche;Sachsen\r\n"
    )
    _serve(monkeypatch, derived_metaindex, {"stations_list_soil": catalogue.encode("latin-1")})
    # a file for each station, named `derived_germany_soil_<resolution>_<period>_v2_<index>.txt.gz` as listed, the
    # index without the padding of the list (the files of 44 and 73, which the reader once did not see, GH-3257), and
    # what else the directory holds
    base = "https://opendata.dwd.de/climate_environment/CDC/derived_germany/soil/daily/recent/"
    files = [f"{base}derived_germany_soil_daily_recent_v2_{index}.txt.gz" for index in ("44", "73", "1001", "1048")]
    files += [f"{base}AMBETI.pdf", f"{base}derived_germany_soil_daily_recent_stations_list.txt"]
    monkeypatch.setattr(dwd_fileindex, "list_remote_files_fsspec", lambda *_args, **_kwargs: files)
    return _stations(DwdDerivedRequest, ("daily", "soil"))


def _dwd_phenology(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `PH_Beschreibung_Phaenologie_Stationen_Jahresmelder.txt` and `..._Sofortmelder.txt` (2026-10-15), the values of
    # five rows as published, laid out again with narrower padding (the lines are padded to 800 characters):
    # positions in decimal degrees, the day a station was dissolved empty while it runs, the header with the stray
    # tab inside "Naturraumgruppe", latin-1
    header = (
        "Stations_id;Stationsname                               ;geograph.Breite;geograph.Laenge;Stationshoehe;"
        "Naturraumgruppe_Code;Naturraumgruppe                                           \t\t    ;Naturraum_Code;"
        "Naturraum                                                                ;Datum Stationsaufloesung;"
        "Bundesland                              ;eor;"
    )

    def row(*fields: str) -> str:
        station_id, name, lat, lon, elevation, group_code, group, area_code, area, closed, region = fields
        return (
            f"{station_id:<22};{name:<40};{lat:>12}    ;{lon:>10}     ;{elevation:>5}       ;{group_code};{group:<60};"
            f"{area_code};{area:<80};{closed:<23};{region:<40};eor;"
        )

    annual = [
        header,
        row(
            *("07501", "Flensburg, kreisfreie Stadt Flensburg", "54.7833", "9.4333", "25", "70"),
            *("Schleswig-Holsteinisches Hügelland", "7000", "Angeln", "31.12.1999", "Schleswig-Holstein"),
        ),
        row(
            *("07532", "Norder-Hever-Koog", "54.4000", "8.7667", "2", "68"),
            *(
                "Schleswig-Holsteinische Marschen (und Nordseeinseln)",
                "6830",
                "Eiderstedter Marsch",
                "",
                "Schleswig-Holstein",
            ),
        ),
        row(
            *("08382", "Bederkesa, Bad", "53.6283", "8.8324", "10", "63"),
            *("Stader Geest", "6330", "Wesermünder Geest", "", "Niedersachsen"),
        ),
    ]
    immediate = [
        header,
        row(
            *("07502", "Kiel-Pries", "54.4000", "10.1500", "25", "70"),
            *("Schleswig-Holsteinisches Hügelland", "7020", "Ostholsteinisches Hügel- und Seenland"),
            *("31.12.1998", "Schleswig-Holstein"),
        ),
        row(
            *("09455", "König, Bad", "49.7333", "9.0000", "180", "14"),
            *("Odenwald, Spessart und Südrhön", "1440", "Sandsteinodenwald", "", "Hessen"),
        ),
    ]
    bodies = {
        "Stationen_Jahresmelder": "\n".join(annual).encode("latin-1"),
        "Stationen_Sofortmelder": "\r\n".join(immediate).encode("latin-1"),
    }
    _serve(monkeypatch, phenology_api, bodies)
    return _stations(DwdPhenologyRequest, ("annual", "annual_apple"), ("annual", "immediate_apple"))


def _dmi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `climateData/collections/station/items` (2026-10-15), trimmed to the properties the reader reads: DMI lists a
    # station once for each period of its metadata, 1063 stations in 4666 records, of which these are the first and
    # the last record of Københavns Lufthavn and Skagen Fyr and all the records of Pituffik and Qaanaaq, oldest first.
    # The reader takes the one still open (`validTo` null): the earlier records of Pituffik and Qaanaaq have neither the
    # elevation nor the position and name of the later ones, and `created` is the same on all records of a station
    # (see GH-2946). `wmoStationId` is as published: `stationId` on 901 of 1065 stations, among them DMI's own numbers
    # of its automatic stations (Slamrehuse `32210`), which are no number of WMO's register (GH-4070); Nolsoy, a
    # synoptic station of the Faroe Islands, has none
    def feature(
        station_id: str,
        name: str,
        country: str,
        lon: float,
        lat: float,
        height: float | None,
        valid: tuple[str, str | None],
        wmo_station_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "stationId": station_id,
                "name": name,
                "country": country,
                "wmoStationId": wmo_station_id,
                "stationHeight": height,
                "validFrom": valid[0],
                "validTo": valid[1],
                "created": "2026-09-30T11:59:36Z" if station_id in {"04202", "04205"} else "2026-09-30T11:59:37Z",
            },
        }

    catalogue = {
        "type": "FeatureCollection",
        "features": [
            feature(
                "06180",
                "Københavns Lufthavn",
                "DNK",
                12.6455,
                55.614,
                5.0,
                ("1983-06-16T00:00:00Z", "2019-01-15T13:34:48Z"),
                "06180",
            ),
            feature(
                "06180", "Københavns Lufthavn", "DNK", 12.6454, 55.614, 5.0, ("2024-11-14T16:10:37Z", None), "06180"
            ),
            feature(
                "06041",
                "Skagen Fyr",
                "DNK",
                10.6318,
                57.7363,
                3.2,
                ("1953-01-01T00:00:00Z", "2000-12-14T00:00:00Z"),
                "06041",
            ),
            feature("06041", "Skagen Fyr", "DNK", 10.6316, 57.7364, 3.2, ("2019-01-30T15:42:23Z", None), "06041"),
            feature(
                "04202",
                "Pituffik",
                "GRL",
                -68.75,
                76.5333,
                None,
                ("1948-12-31T00:00:00Z", "2006-10-16T00:00:00Z"),
                "04202",
            ),
            feature(
                "04202",
                "Pituffik",
                "GRL",
                -68.7031,
                76.5311,
                76.5,
                ("2006-10-16T00:00:00Z", "2019-01-15T13:34:47Z"),
                "04202",
            ),
            feature("04202", "Pituffik", "GRL", -68.7031, 76.5311, 77.0, ("2019-01-15T13:34:47Z", None), "04202"),
            feature(
                "04205",
                "Qaanaaq",
                "GRL",
                -69.2,
                77.4833,
                None,
                ("1964-01-01T00:00:00Z", "1980-07-01T00:00:00Z"),
                "04205",
            ),
            feature(
                "04205",
                "Mittarfik Qaanaaq",
                "GRL",
                -69.3744,
                77.4853,
                16.0,
                ("1980-07-01T00:00:00Z", "2019-01-15T13:34:47Z"),
                "04205",
            ),
            feature(
                "04205", "Mittarfik Qaanaaq", "GRL", -69.3744, 77.4853, 16.0, ("2019-01-15T13:34:47Z", None), "04205"
            ),
            feature("06007", "Nolsoy", "FRO", -6.617, 61.958, 94.5, ("2022-05-25T00:00:00Z", None)),
            feature("32210", "SLAMREHUSE", "DNK", 15.1039, 55.0642, 27.0, ("2007-01-02T00:00:00Z", None), "32210"),
        ],
    }
    _serve(monkeypatch, dmi_api, {"station/items": json.dumps(catalogue).encode("utf8")})
    return _stations(DmiObservationRequest, ("daily", "data"))


def _eccc(monkeypatch: pytest.MonkeyPatch, resolution: str) -> pl.DataFrame:
    # `collections/climate-stations/items` (2026-10-15), five of the 8435 features trimmed to the properties the reader
    # reads, with the dates of the collections as published (Chemainus and Carway have no hourly collection, Alert A no
    # daily and no monthly one, Gladman Point no monthly dates). A station is listed for hourly and daily only if the
    # list gives its collection a first date, and with the dates of that collection (GH-2867), and for monthly only if
    # `HAS_MONTHLY_SUMMARY` is `Y` (GH-3006): Alert A has `N`, Gladman Point `Y` with no monthly date, as 763 stations
    # do (monthly rows nonetheless). `LATITUDE` and `LONGITUDE`
    # are packed degrees, minutes and seconds (`485500000` is 48 deg 55'), while the geometry of the feature is decimal
    # degrees (GH-2942); `ELEVATION` is text, and null for a station without one. `CLIMATE_IDENTIFIER` is on every
    # station, `WMO_IDENTIFIER` (five digits, text) on 993 of 8435 and `TC_IDENTIFIER` (an airport's three letters)
    # on 1460 of them (GH-4070)
    keys = ("FIRST", "LAST", "HLY_FIRST", "HLY_LAST", "DLY_FIRST", "DLY_LAST", "MLY_FIRST", "MLY_LAST")

    def feature(
        station_id: int,
        name: str,
        ids: tuple[str, str | None, str | None],
        region: str,
        packed: tuple[int, int],
        zone: str,
        elevation: str | None,
        dates: tuple[str | None, ...],
        geometry: list[float],
        monthly_summary: str = "Y",
    ) -> dict[str, Any]:
        return {
            "type": "Feature",
            "properties": {
                "STN_ID": station_id,
                "STATION_NAME": name,
                "CLIMATE_IDENTIFIER": ids[0],
                "WMO_IDENTIFIER": ids[1],
                "TC_IDENTIFIER": ids[2],
                "PROV_STATE_TERR_CODE": region,
                "LATITUDE": packed[0],
                "LONGITUDE": packed[1],
                "TIMEZONE": zone,
                "ELEVATION": elevation,
                **{f"{key}_DATE": date for key, date in zip(keys, dates, strict=True)},
                "HAS_MONTHLY_SUMMARY": monthly_summary,
            },
            "geometry": {"type": "Point", "coordinates": geometry},
        }

    catalogue = {
        "type": "FeatureCollection",
        "features": [
            feature(
                2,
                "CHEMAINUS BARE POINT",
                ("101AE00", None, None),
                "BC",
                (485500000, -1234200000),
                "PST",
                "3.00",
                (
                    *("1979-01-01 00:00:00", "1979-12-31 00:00:00", None, None),
                    *("1979-11-01 00:00:00", "1979-12-31 00:00:00", "1979-01-01 00:00:00", "1979-12-01 00:00:00"),
                ),
                [-123.7, 48.916666666666664],
            ),
            feature(
                52,
                "ESQUIMALT HARBOUR",
                ("1012710", "71798", "WPF"),
                "BC",
                (482555100, -1232621600),
                "PST",
                "3.00",
                (
                    *("1957-01-01 00:00:00", "2026-10-12 12:30:10", "1994-02-01 00:00:00", "2026-10-12 12:30:10"),
                    *("1957-10-01 00:00:00", "2026-10-12 00:00:00", "1957-01-01 00:00:00", "2005-09-01 00:00:00"),
                ),
                [-123.43933333333334, 48.43197222222222],
            ),
            feature(
                2219,
                "CARWAY",
                ("3031400", None, None),
                "AB",
                (485959010, -1132234000),
                "MST",
                "1354.00",
                (
                    *("1914-01-01 00:00:00", "2011-11-30 00:00:00", None, None),
                    *("1914-08-01 00:00:00", "2011-11-30 00:00:00", "1914-01-01 00:00:00", "2007-11-01 00:00:00"),
                ),
                [-113.37611111111111, 48.999725],
            ),
            feature(
                7559,
                "ALERT A",
                ("2400302", None, "YLT"),
                "NU",
                (823100000, -621700000),
                "AST",
                "30.50",
                (
                    *("1988-04-01 05:00:00", "2026-10-13 12:30:10", "1988-04-01 05:00:00", "2026-10-13 12:30:10"),
                    *(None, None, None, None),
                ),
                [-62.28333333333333, 82.51666666666667],
                monthly_summary="N",
            ),
            feature(
                10904,
                "GLADMAN POINT",
                ("2402339", None, None),
                "NU",
                (684049000, -974841000),
                "CST",
                None,
                (
                    *("1992-12-22 00:00:00", "1993-04-27 11:00:00", "1992-12-31 18:00:00", "1993-04-27 11:00:00"),
                    *("1992-12-22 00:00:00", "1993-03-15 00:00:00", None, None),
                ),
                [-97.81138888888889, 68.68027777777777],
            ),
        ],
    }
    _serve(monkeypatch, eccc_api, {"climate-stations/items": json.dumps(catalogue).encode("utf8")})
    return _stations(EcccObservationRequest, (resolution, "data"))


def _eccc_hourly(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    return _eccc(monkeypatch, "hourly")


def _eccc_daily(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    return _eccc(monkeypatch, "daily")


def _eccc_monthly(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    return _eccc(monkeypatch, "monthly")


FMI_ANTARCTICA = Accepted(
    "coordinates_outside_country",
    "Antarktis Aboa is the Finnish research station in Antarctica",
    where=lambda row: row["station_id"] == "112275",
)


def _fmi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `fmi::ef::stations` (2026-10-15), 439 facilities of which these four, cut down to the elements the reader reads
    # (the `gml:id` shortened to the station id); the position is `lat lon`, a station still in service ends in
    # `indeterminatePosition="now"`, and Helsinki Vuosaaren satama has no region. The WMO number (on 183 of the 437
    # facilities, five digits with the leading zero) and the ICAO code (on 24) are `gml:name` entries of their own code
    # spaces (GH-4070); Maarianhamina lentoasema, the airport of Mariehamn, has both
    def facility(
        station_id: str,
        name: str,
        region: str | None,
        position: str,
        begin: str,
        wmo: str | None = None,
        icao: str | None = None,
    ) -> str:
        region_name = (
            f'<gml:name codeSpace="http://xml.fmi.fi/namespace/location/region">{region}</gml:name>' if region else ""
        )
        if wmo:
            region_name += f'<gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/wmo">{wmo}</gml:name>'
        if icao:
            region_name += f'<gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/icao">{icao}</gml:name>'
        return f"""
  <wfs:member>
    <ef:EnvironmentalMonitoringFacility gml:id="WFS-{station_id}">
      <gml:identifier codeSpace="http://xml.fmi.fi/namespace/stationcode/fmisid">{station_id}</gml:identifier>
      <gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/name">{name}</gml:name>
      {region_name}
      <ef:representativePoint>
        <gml:Point gml:id="point-1" axisLabels="Lat Long" srsName="http://www.opengis.net/def/crs/EPSG/0/4258">
          <gml:pos>{position}</gml:pos>
        </gml:Point>
      </ef:representativePoint>
      <ef:operationalActivityPeriod>
        <ef:OperationalActivityPeriod gml:id="oap-1-1">
          <ef:activityTime>
            <gml:TimePeriod gml:id="oap-tp-1-1">
              <gml:beginPosition>{begin}</gml:beginPosition>
              <gml:endPosition indeterminatePosition="now"/>
            </gml:TimePeriod>
          </ef:activityTime>
        </ef:OperationalActivityPeriod>
      </ef:operationalActivityPeriod>
    </ef:EnvironmentalMonitoringFacility>
  </wfs:member>"""

    members = "".join(
        [
            facility("100539", "Kemi Ajos", "Kemi", "65.673370 24.515260", "1922-06-14T00:00:00Z"),
            facility("100540", "Raahe Lapaluoto", "Raahe", "64.666300 24.407080", "1922-06-15T00:00:00Z"),
            facility(
                *("100907", "Maarianhamina lentoasema", "Jomala", "60.127351 19.900379", "1950-09-01T00:00:00Z"),
                *("02970", "EFMA"),
            ),
            facility("104089", "Helsinki Vuosaaren satama", None, "60.221730 25.179811", "2016-01-01T00:00:00Z"),
            facility("112275", "Antarktis Aboa", "AQ", "-73.050000 -13.383330", "2003-11-25T00:00:00Z", "89014"),
        ]
    )
    catalogue = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:gml="http://www.opengis.net/gml/3.2" '
        'xmlns:ef="http://inspire.ec.europa.eu/schemas/ef/4.0">'
        f"{members}\n</wfs:FeatureCollection>"
    )
    _serve(monkeypatch, fmi_api, {"ef%3A%3Astations": catalogue.encode("utf8")})
    return _stations(FmiObservationRequest, ("hourly", "data"))


def _meteoswiss(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `ogd-smn_meta_stations.csv` (2026-10-15), four of its 159 rows as published: semicolon-separated, windows-1252,
    # CRLF, dates as `DD.MM.YYYY`, the barometer height empty for Oberageri. `station_wigos_id` is a WSI on every
    # station: 156 of the 158 are `0-20000-0-<WMO number>` and two (Biasca, Pfaffnau) are of MeteoSwiss's own issuer,
    # `0-756-0-<abbreviation>`, which has no WMO number (GH-4070)
    header = (
        "station_abbr;station_name;station_canton;station_wigos_id;station_type_de;station_type_fr;station_type_it;"
        "station_type_en;station_dataowner;station_data_since;station_height_masl;station_height_barometer_masl;"
        "station_coordinates_lv95_east;station_coordinates_lv95_north;station_coordinates_wgs84_lat;"
        "station_coordinates_wgs84_lon;station_exposition_de;station_exposition_fr;station_exposition_it;"
        "station_exposition_en;station_url_de;station_url_fr;station_url_it;station_url_en"
    )
    types = (
        "Automatische Wetterstationen - Messwerte;Stations météorologiques automatiques - Valeurs mesurées;"
        "Stazioni meteorologiche automatiche - Valori misurati;Automatic weather stations - Measurement values"
    )
    pages = (
        "https://www.meteoschweiz.admin.ch/service-und-publikationen/applikationen/messwerte-und-messnetze.html",
        "https://www.meteosuisse.admin.ch/services-et-publications/applications/valeurs-mesurees-et-reseaux-de-mesure.html",
        "https://www.meteosvizzera.admin.ch/servizi-e-pubblicazioni/applicazioni/valori-attuali-e-reti-di-misura.html",
        "https://www.meteoswiss.admin.ch/services-and-publications/applications/measurement-values-and-measuring-networks.html",
    )

    def row(*fields: str) -> str:
        abbr, name, canton, wigos, owner, since, height, barometer, east, north, lat, lon, *exposition = fields
        urls = ";".join(f"{page}#param=messnetz-automatisch&station={abbr}" for page in pages)
        return (
            f"{abbr};{name};{canton};{wigos};{types};{owner};{since};{height};{barometer};{east};{north};"
            f"{lat};{lon};{';'.join(exposition)};{urls}"
        )

    rows = [
        row(
            *("ABO", "Adelboden", "BE", "0-20000-0-06735", "MeteoSchweiz, SLF", "01.01.1901", "1321.0", "1326.0"),
            *("2609372.0", "1148939.0", "46.491703", "7.560703"),
            *("Südosthang", "Versant sud-est", "Versante sud-orientale", "south-eastern oriented slope"),
        ),
        row(
            *("AEG", "Oberägeri", "ZG", "0-20000-0-06676", "MeteoSchweiz", "01.02.1993", "724.0", ""),
            *("2688729.0", "1220956.0", "47.133636", "8.608206", "Ebene", "Plaine", "Pianura", "plain"),
        ),
        row(
            *("GSB", "Col du Grand St-Bernard", "VS", "0-20000-0-06717", "MeteoSchweiz"),
            *("01.01.1818", "2472.0", "2488.0"),
            *("2579191.0", "1079754.0", "45.869092", "7.170683", "Passlage", "Col", "Passo", "pass"),
        ),
        row(
            *("SMA", "Zürich / Fluntern", "ZH", "0-20000-0-06660", "MeteoSchweiz", "01.01.1864", "604.0", "605.0"),
            *("2685223.0", "1248410.0", "47.381003", "8.567194"),
            *("Südhang", "Versant sud", "Versante meridionale", "southern oriented slope"),
        ),
        row(
            *("BIA", "Biasca", "TI", "0-756-0-BIA", "MeteoSchweiz", "01.01.1900", "278.0", "279.0"),
            *("2718535.0", "1132792.0", "46.336053", "8.978197", "Ebene", "Plaine", "Pianura", "plain"),
        ),
    ]
    catalogue = "\r\n".join([header, *rows]) + "\r\n"
    # the STAC collection lists an item for each station, with an asset for each of its files (2026-10-21): a daily, an
    # hourly, a monthly and a 10 minute file of each of the four, named as the files of ABO are, a subset of its many
    items = [
        {
            "id": abbr.lower(),
            "assets": {
                f"ogd-smn_{abbr.lower()}_{name}.csv": {"href": f"https://data.geo.admin.ch/{abbr.lower()}/{name}"}
                for name in ("d_historical", "d_recent", "h_now", "m", "t_now")
            },
        }
        for abbr in ("ABO", "AEG", "BIA", "GSB", "SMA")
    ]
    stac = {"features": items, "links": [{"rel": "self", "href": data_index.STAC_ITEMS}]}
    bodies = {"ogd-smn_meta_stations": catalogue.encode("windows-1252"), "/items": json.dumps(stac).encode("utf8")}
    _serve(monkeypatch, meteoswiss_api, bodies)
    return _stations(MeteoswissObservationRequest, ("daily", "data"))


def _rmi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `aws:aws_station` (2026-10-15), four of the 14 stations: a position is `[lon, lat]`, a station in service has no
    # `date_end`, and the one of De Haan has a code of eight digits and a WIGOS id of another scheme
    def feature(
        code: int, name: str, lon: float, lat: float, begin: str, altitude: float, wigos: str
    ) -> dict[str, Any]:
        return {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "code": code,
                "name": name,
                "date_begin": begin,
                "date_end": None,
                "altitude": altitude,
                "wigos_id": wigos,
            },
        }

    catalogue = {
        "type": "FeatureCollection",
        "features": [
            feature(6414, "BEITEM", 3.122, 50.904, "2003-07-26T00:10:00Z", 24.8, "0-20000-0-06414"),
            feature(6447, "UCCLE", 4.358, 50.797, "2003-12-01T00:00:00Z", 100.6, "0-20000-0-06447"),
            feature(6438, "STABROEK", 4.364, 51.325, "2012-08-05T00:00:00Z", 4, "0-20000-0-06438"),
            feature(10101002, "DE HAAN", 3.074, 51.28, "2025-03-06T00:00:00Z", 3.66, "0-056-101-01002"),
        ],
    }
    _serve(monkeypatch, rmi_api, {"aws_station": json.dumps(catalogue).encode("utf8")})
    return _stations(RmiObservationRequest, ("10_minutes", "data"))


def _smhi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `parameter/1.json` (2026-10-15), trimmed to the fields the reader reads: `from` and `to` are milliseconds since
    # the epoch (before 1970 negative), and a station in service has `to` of the last update; Kiruna is listed
    # with a height of 0.0, where the airport of the same town is at 459 m
    def station(key: int, name: str, height: float, lat: float, lon: float, start: int, end: int) -> dict[str, Any]:
        return {
            "key": str(key),
            "id": key,
            "name": name,
            "height": height,
            "latitude": lat,
            "longitude": lon,
            "active": end > 1_700_000_000_000,
            "from": start,
            "to": end,
            "updated": end,
        }

    catalogue = {
        "station": [
            station(1, "Akalla", 23.0, 59.5, 17.8, 1356998400000, 1367366399000),
            station(188800, "Abisko", 393.38, 68.3538, 18.8166, -1798761600000, 1580515199000),
            station(85600, "Adelsnäs", 97.0, 58.1998, 15.9802, -1530662400000, -283975200000),
            station(97400, "Stockholm-Arlanda Flygplats", 42.0, 59.6269, 17.9545, 1201824000000, 1792026000000),
            station(25080, "Kiruna", 0.0, 67.8565, 20.2937, 1765443900000, 1792026000000),
        ]
    }
    body = json.dumps(catalogue).encode("utf8")

    def download_files(*, urls: list[str], **_: object) -> list[File]:
        return [File(url=url, content=BytesIO(body), status=200) for url in urls]

    monkeypatch.setattr(smhi_api, "download_files", download_files)
    return _stations(SmhiObservationRequest, ("hourly", "data"))


def hubeau_request(monkeypatch: pytest.MonkeyPatch) -> HubeauRequest:
    """Serve the stub referential to the Hub'Eau reader, and give the request for the 5 minute stations."""

    # the referential of stations and the one of sites (2026-10-15), of which these are the stations of the Seine at
    # Paris (two stations of one site, with one position), the Garonne at La Reole, one without an altitude and a
    # system of altitude, and Goyaves in Guadeloupe (overseas); the observations, which a station's resolution is
    # measured from, are made up: one every five minutes for each. The rows of 2026-10-26 are three of the 54
    # stations the referential lists with latitude and longitude swapped (Anor, Planioles, Le Tech: longitude 50.0,
    # 44.6 and 42.4, latitude 4.1, 2.0 and 2.6, which are points in Africa and the Indian Ocean), one in Mayotte, whose
    # position is right with a longitude of 45 degrees and a latitude of -12.8, and the Blavet, listed in Algeria
    # (latitude 35.1, longitude 0.84), all as the referential wrote them: the reader puts the first three right and
    # gives the last no position
    def station(
        site: str,
        station_id: str,
        name: str,
        position: tuple[float, float],
        zero: float | None,
        system: int | None,
        opened: str,
        department: str,
    ) -> dict[str, Any]:
        return {
            "code_site": site,
            "code_station": station_id,
            "libelle_station": name,
            "longitude_station": position[0],
            "latitude_station": position[1],
            "altitude_ref_alti_station": zero,
            "code_systeme_alti_site": system,
            "date_ouverture_station": f"{opened}T00:00:00Z",
            "date_fermeture_station": None,
            "libelle_departement": department,
        }

    stations = [
        station(
            *("F7000001", "F700000102", "La Seine à Paris - Austerlitz - station limni - secours CT"),
            *((2.365510635, 48.84468962), 25.92, 3, "1990-01-01", "PARIS"),
        ),
        station(
            *("F7000001", "F700000103", "La Seine à Paris - Austerlitz [>2006] - Station débitmétrique"),
            *((2.365510635, 48.84468962), 25.92, 3, "2006-01-26", "PARIS"),
        ),
        station(
            *("O9190010", "O919001001", "La Garonne à la Réole"),
            *((-0.034612117, 44.579311754), 6.251, 1, "1990-01-01", "GIRONDE"),
        ),
        station(
            *("O9195617", "O919561701", "[La Bassanne] à Savignac"),
            *((-0.105816239, 44.520636408), None, None, "1998-05-14", "GIRONDE"),
        ),
        station(
            *("10110001", "1011000101", "La Grande Rivière à Goyaves à Petit-Bourg [Barbotteau]"),
            *((-61.658989597, 16.189402471), 0.0139, 0, "2012-11-11", "GUADELOUPE"),
        ),
        station(
            *("H0000002", "H000000201", "Le ruisseau d'Anor [Ruisseau des anorelles] à Anor"),
            *((49.989435, 4.099322), None, None, "2025-09-16", "NORD"),
        ),
        station(
            *("O8310002", "O831000201", "Le ruisseau de Planioles à Planioles"),
            *((44.633866, 2.028415), 0.22918, 2, "2021-07-01", "LOT"),
        ),
        station(
            *(
                "Y0214011",
                "Y021401101",
                "Le Tech [Source Sainte Cécile - Ravin Sainte Cécile - Affluent du Tech] au Tech - Tech Sainte cécile",
            ),
            *((42.4174, 2.557169), 621.559, 3, "2008-10-20", "PYRENEES-ORIENTALES"),
        ),
        station(
            *("30130001", "3013000101", "Le Mro wa Gouloué à Mamoudzou [Passamainty]"),
            *((45.205680635, -12.800646373), None, None, "2010-02-04", "MAYOTTE"),
        ),
        station(
            *("J5432110", "J543211003", "Le Blavet à Neulliac - Blavet Auquinian"),
            *((0.840483401, 35.108562837), None, None, "2026-07-09", "MORBIHAN"),
        ),
    ]
    sites = [
        {"code_site": "F7000001", "altitude_site": 26.0},
        {"code_site": "O9190010", "altitude_site": 15.0},
        {"code_site": "O9195617", "altitude_site": 34.0},
        {"code_site": "10110001", "altitude_site": 133.81},
    ]
    observations = [
        {"code_station": row["code_station"], "date_obs": f"2026-10-15T01:{minute:02d}:00Z"}
        for row in stations
        for minute in range(0, 30, 5)
    ]
    bodies = {
        "referentiel/stations": json.dumps({"data": stations}).encode("utf8"),
        "referentiel/sites": json.dumps({"data": sites}).encode("utf8"),
        "observations_tr": json.dumps({"data": observations}).encode("utf8"),
    }
    _serve(monkeypatch, hubeau_api, bodies)
    return HubeauRequest(parameters=[("5_minutes", "data")], settings=Settings(cache_disable=True))


def _hubeau(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    return hubeau_request(monkeypatch).all().df


HUBEAU_BLAVET = Accepted(
    "coordinates_missing",
    "the referential lists the Blavet at Neulliac (Morbihan) at latitude 35.1 and longitude 0.84, in Algeria; it is "
    "no swapped pair (swapped it is in Kenya, in no area of France either), so the reader gives it no position and "
    "the answer says so in a warning (GH-3468)",
    where=lambda row: row["station_id"] == "J543211003",
)
# known from the live referential of 2026-10-28 only, so it is held by the live test and not by the stub: 25 stations
# (L040061201, L041000101, ...) are in service with an opening of 2026-11-01 and no closing. Only an opening within
# `HUBEAU_OPENING_SOON` of the time of the check is excused, so that a date of 2062 typed for 2026 still fails
HUBEAU_OPENING_SOON = dt.timedelta(days=60)
HUBEAU_NOT_OPENED = Accepted(
    "date_in_the_future",
    "the referential lists stations that are in service with an opening on a date to come (25 stations of the "
    "L series on 2026-10-28, opening on 2026-11-01), which the library passes on as the source gives it",
    where=lambda row: (
        row["end_timestamp"] is None
        and row["start_timestamp"] is not None
        and row["start_timestamp"] <= dt.datetime.now(dt.UTC) + HUBEAU_OPENING_SOON
    ),
)
HUBEAU_EXPECTED = {
    # `site_id`, the `code_site` of the referential (GH-4070): a station's code is its site's and two digits, and
    # the Seine at Austerlitz has two stations on one site
    "F700000102": {"site_id": "F7000001"},
    "F700000103": {"site_id": "F7000001"},
    "1011000101": {"site_id": "10110001"},
    # the positions after the reader swapped them: Anor in Nord, Planioles in Lot, Le Tech in the Pyrenees-Orientales
    "H000000201": {"latitude": 49.989435, "longitude": 4.099322},
    "O831000201": {"latitude": 44.633866, "longitude": 2.028415},
    "Y021401101": {"latitude": 42.4174, "longitude": 2.557169},
    # the station it left alone: Mayotte, which is in its area as the source writes it (swapped it would be in the
    # Atlantic off the Gironde)
    "3013000101": {"latitude": -12.800646373, "longitude": 45.205680635},
    # and the one it gave no position, the Blavet, which is in no area either way
    "J543211003": {"latitude": None, "longitude": None},
}


WSV_NO_POSITION = Accepted(
    "coordinates_missing",
    "PEGELONLINE publishes no position for these gauges, among them those of the Austrian Danube",
)
WSV_TIEL = Accepted(
    "coordinates_outside_country",
    "PEGELONLINE lists TIEL, a gauge on the Waal in the Netherlands",
    where=lambda row: row["station_id"] == "123456781",
)


def _wsv(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `stations.json?includeTimeseries=true&includeCharacteristicValues=true` (2026-10-15), trimmed to what the reader
    # reads: CELLE as it is published, two of the 57 gauges without a position (DORDRECHT, and KORNEUBURG on the
    # Austrian Danube), and TIEL, a gauge in the Netherlands. A gauge is listed under the resolution of the
    # `equidistance` of its water level: 15 minutes for CELLE and KORNEUBURG, 10 for the others
    def gauge(number: str, name: str, km: float, water: str, position: dict[str, float], extra: dict[str, Any]) -> dict:
        return {
            "number": number,
            "shortname": name,
            "km": km,
            **position,
            "water": {"shortname": water},
            "timeseries": [{"shortname": "W", **extra}],
        }

    values = [("M_I", 300.0), ("HHW", 528.0), ("M_II", 340.0), ("NNW", 50.0), ("MNW", 117.0), ("MW", 192.0)]
    values += [("HSW", 310.0), ("MHW", 412.0), ("M_III", 400.0)]
    celle = {
        "equidistance": 15,
        "gaugeZero": {"value": 31.82, "unit": "m. ü. NN"},
        "characteristicValues": [{"shortname": key, "value": value, "unit": "cm"} for key, value in values],
    }
    korneuburg = {
        "equidistance": 15,
        "gaugeZero": {"value": 159.87, "unit": "m ü. A."},
        "characteristicValues": [
            {"shortname": "RNW", "value": 191.0, "unit": "cm"},
            {"shortname": "HSW", "value": 549.0, "unit": "cm"},
        ],
    }
    bare = {"equidistance": 10, "gaugeZero": None, "characteristicValues": []}
    catalogue = [
        gauge("48300105", "CELLE", 1.74, "ALLER", {"latitude": 52.622706, "longitude": 10.062164}, celle),
        gauge("42013", "KORNEUBURG", 1941.5, "DONAU", {}, korneuburg),
        gauge("123456785", "DORDRECHT", 975.0, "ALTE_MAAS", {}, bare),
        gauge("123456781", "TIEL", 913.5, "WAAL", {"latitude": 51.900532, "longitude": 5.455684}, bare),
    ]
    _serve(monkeypatch, wsv_api, {"stations.json": json.dumps(catalogue).encode("utf8")})
    return _stations(WsvPegelRequest, ("10_minutes", "data"), ("15_minutes", "data"))


def _nws(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `METARTable.txt` of MADIS (2026-10-15; the rows of `PU`, `MY`, `WK` and Peru from 2026-12-14, those of `MH`,
    # `KA`, `FM` and `PW` from 2026-12-17), tab-separated with the columns padded: the world's METAR stations, of which
    # the reader keeps those of `US`, of `PU`, `MY` and `WK` (Puerto Rico, the Marianas, Wake), of `MH`, `KA`, `FM` and
    # `PW` (the Marshall Islands, Micronesia, Palau) and the three of the Virgin Islands and Hawaii it files under a
    # state code (PHBK, TIST, TISX); a missing elevation is 9999. PKMJ is written with a minus too many in its longitude
    # (-171.38), which the reader takes off. The first column is the WMO number zero-padded to ten digits,
    # `0000000000` where there is none; the id of the second is MADIS's station id, not an ICAO code: it is also an FAA
    # identifier (`03PS`), a road-weather site or a radar, so `icao_id` is null (GH-4070)
    catalogue = (
        "0000072565\tKDEN\t39.83\t-104.66\t 1655\tDENVER/DENVER INTER, CO\tUS\tMTR\n"
        "0000074486\tKJFK\t40.65\t -73.78\t    7\tNEW YORK/JF KENN, NY\tUS\tMTR\n"
        "0000070273\tPANC\t61.17\t-150.02\t   40\tANCHORAGE INTL ARPT, AK\tUS\tMTR\n"
        "0000000000\tK37W\t35.38\t -78.73\t 9999\tERWIN-HARNETT, NC   \tUS\tMTR\n"
        "0000000000\t03PS\t40.85\t -77.91\t  320\tBELLEFONTE, PA      \tUS\tMTR\n"
        "0000091162\tPHBK\t22.07\t-159.78\t    5\tBARKING SANDS ARPT, HI\tHI\tMTR\n"
        "0000078543\tTIST\t18.33\t -64.97\t   67\tST. THOMAS/KING, VI \tVI\tMTR\n"
        "0000078547\tTISX\t17.70\t -64.81\t   17\tST.CROIX/HAMILTN, VI\tVI\tMTR\n"
        "0000078526\tTJSJ\t18.43\t -66.00\t   19\tSAN JUAN INTL, PU   \tPU\tMTR\n"
        "0000091212\tPGUM\t13.48\t 144.80\t   91\tAGANA_NAS/BREWER, MY\tMY\tMTR\n"
        "0000091245\tPWAK\t19.28\t 166.65\t    4\tWAKE IS AIRFIELD    \tWK\tMTR\n"
        "0000091376\tPKMJ\t 7.08\t-171.38\t    3\tMAJURO/MARSHALL_ISL,MH\tMH\tMTR\n"
        "0000091408\tPTRO\t 7.33\t 134.48\t   33\tKOROR/PALAU IS      \tKA\tMTR\n"
        "0000000000\tPTTP\t 6.97\t 158.22\t   39\tPOHNPEI, NWS OFFICE \tFM\tMTR\n"
        "0000000000\tPTKR\t 7.33\t 134.48\t   30\tKOROR, PALAU, NWS OFFIC\tPW\tMTR\n"
        "0000084628\tSPIM\t-12.02\t -77.11\t   32\tLIMA-CALLAO / AEROP. IN\tPR\tMTR\n"
        "0000010147\tEDDH\t53.63\t  10.00\t   16\tHAMBURG-FUHLSBUETTEL\tDL\tMTR\n"
    )
    _serve(monkeypatch, nws_api, {"METARTable": catalogue.encode("latin-1")})
    return _stations(NwsObservationRequest, ("hourly", "data"))


# the station id of `knmi/observation` is the WMO number at the end of the WSI, the height keeps its sign
KNMI_EXPECTED: dict[str, dict[str, Any]] = {
    "06209": {"wigos_id": "0-20000-0-06209", "name": "IJmond", "latitude": 52.4636, "longitude": 4.5175},
    "06210": {"wigos_id": "0-20000-0-06210", "name": "VALKENBURG VK", "elevation": -0.2},
    "06260": {"wigos_id": "0-20000-0-06260", "name": "De Bilt", "latitude": 52.0989, "longitude": 5.1797},
    "06344": {"name": "Rotterdam Airport", "elevation": -5.14},
    "06392": {"wigos_id": "0-528-0-06392", "name": "Horst", "latitude": 51.4869, "longitude": 6.0561},
}
# the WMO number of a station is its id where its WSI is `0-20000-0-<id>`, the WMO's own issuer (GH-4070): Assendelft
# and Horst are of the issuer 528, whose number only looks like one, so they have none; no ICAO code
for _station_id, _fields in KNMI_EXPECTED.items():
    _is_issuer_528 = _fields.get("wigos_id", "").startswith("0-528-")
    _fields.update({"wmo_id": None if _is_issuer_528 else _station_id, "icao_id": None})


def _knmi(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the list is the one of KNMI's EDR API, `GET /collections/<collection>/locations`, which needs a key, so the
    # list is served in place of the download. The rows are those of the real list (read 2026-11-11): IJmond,
    # Valkenburg (closed in 2016, whose data the API holds and that no latest data lists), De Bilt, Rotterdam Airport
    # at a height of -5.14 m and Horst, a WSI of the issuer 528. The number 260 of the legacy export is the 06260 of
    # the WSI
    from io import BytesIO  # noqa: PLC0415

    from tests.provider.knmi.observation.catalogue import locations_json  # noqa: PLC0415
    from wetterdienst.provider.knmi.observation import stations as knmi_stations  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    body = locations_json(["06209", "06210", "06260", "06344", "06392"])
    monkeypatch.setattr(
        knmi_stations, "fetch", lambda url, _settings, _ttl: File(url=url, content=BytesIO(body), status=200)
    )
    request = KnmiObservationRequest(
        parameters=[("daily", "data")], settings=Settings(cache_disable=True, auth={"knmi_edr": "stub"})
    )
    return request.all().df


# the region of `meteofrance/observation` is the département's code as the station id writes it: the registry's `9` of
# the Ariège is `09`, an overseas one has three digits, and Corsica's two départements, 2A and 2B, are both `20`
METEOFRANCE_EXPECTED: dict[str, dict[str, Any]] = {
    "29293001": {"region": "29"},
    "09224001": {"region": "09"},
    "20023400": {"region": "20"},
    "97228006": {"region": "972"},
    "98719002": {"region": "987"},
}


def _meteofrance_observation(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # the station registry of data.gouv.fr (2026-10-15), 14,729 stations of which these: many have no start date,
    # a closed one has an end, and the overseas departments have codes of three digits. Its `department_id` has no
    # leading zero (`9`), and the 351 stations of Corsica, 2A and 2B, all have `20`
    catalogue = (
        "id,name,long_name,named_place,station_type,basin,lon,lat,alt,start_date,end_date,is_open,is_public,"
        "department_id,is_daily,is_hourly,is_minutely\n"
        "29293001,TREGUNC,TREGUNC,KERLEOGUY,1,J451,-3.868833,47.841333,25,2003-12-01,,true,true,29,true,true,true\n"
        "09224001,PAILHES-SPC,,,5,,1.443,43.102167,287,,,true,true,9,true,true,false\n"
        "20023400,ASCO-STAGNU,ASCO (ASCO-STAGNU),Stagnu,4,Y710,8.922667,42.402667,1434,1983-12-12,,true,true,20,"
        "true,true,false\n"
        "72061001,LA CHAPELLE D A,LA CHAPELLE-D'ALIGNE (LA CHAPELLE D A),LES GRINGUENIERES,4,M153,-0.216667,"
        "47.716667,50,1951-04-01,1993-09-30,true,true,72,true,false,false\n"
        "97228006,STE MARIE PEROU,SAINTE-MARIE (STE MARIE PEROU),PEROU DDST,2,NR,-61.024167,14.761167,200,"
        "1993-02-20,,true,true,972,true,true,true\n"
        "98719002,MANGAREVA TAKU,GAMBIER (MANGAREVA TAKU),TAKU,4,NR,-134.96,-23.098333,134,1966-07-01,1968-05-31,"
        "false,true,987,true,true,false\n"
    )
    _serve(monkeypatch, meteofrance_api, {"5ec141e4-3650-4365-82b1-db459efe690c": catalogue.encode("utf8")})
    return _stations(MeteoFranceObservationRequest, ("daily", "core"))


def _meteofrance_synop(monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    # `postes_synop.geojson` (2026-10-15), 187 stations of which these; a position is `[lon, lat]`, and the list
    # reaches the French territories in the Indian Ocean and Antarctica
    def feature(station_id: str, name: str, altitude: int, opened: str, lon: float, lat: float) -> dict[str, Any]:
        return {
            "type": "Feature",
            "properties": {"Id": station_id, "Nom": name, "Altitude": altitude, "Date_ouverture": opened},
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
        }

    catalogue = {
        "type": "FeatureCollection",
        "features": [
            feature("07002", "BOULOGNE-SEM", 73, "1947-01-01", 1.599667, 50.7325),
            feature("07149", "ORLY", 86, "1921-03-01", 2.397, 48.718),
            feature("61968", "GLORIEUSES", 3, "1960-01-01", 47.289667, -11.582667),
            feature("78897", "LE RAIZET AERO", 11, "1950-01-01", -61.516333, 16.264),
            feature("89642", "DUMONT D'URVILLE", 43, "1956-01-18", 140.001, -66.663167),
        ],
    }
    _serve(monkeypatch, meteofrance_synop_api, {"postes_synop": json.dumps(catalogue).encode("utf8")})
    return _stations(MeteoFranceSynopRequest, ("subdaily", "data"))


# the start and the end the reader must give each station of Frost's stub (GH-3847, GH-3864): the rules are in the
# docstring of `catalogue_rows.py`, and no rule of the catalogue can tell a span read wrongly from one that is only
# another
FROST_EXPECTED: dict[str, dict[str, Any]] = {
    station_id: {
        "start_timestamp": dt.datetime.fromisoformat(start).replace(tzinfo=dt.UTC),
        "end_timestamp": None if end is None else dt.datetime.fromisoformat(end).replace(tzinfo=dt.UTC),
    }
    for station_id, (start, end) in frost_rows.EXPECTED.items()
}
# the ids of Oslo - Blindern as live Frost answers them (the live frame of the main `Tests` run 43707983274, GH-4114):
# the `wmoId`, an integer, 1492 padded to five digits, the WIGOS id of WMO's own issuer, `0-20000-0-01492`, and no
# `icaoCodes` (a list, on 164 of the 4,183 sources, GH-4070). No row of Norway's issuer 578 (1,350 of the sources) is in
# the stub: no station of it is verified live from the repo, so none is made up
FROST_EXPECTED["SN18700"].update({"wmo_id": "01492", "wigos_id": "0-20000-0-01492", "icao_id": None})

# the ids of the stations of the ECCC list that carry them: Esquimalt Harbour has the three, Chemainus Bare Point only
# the Climate ID (GH-4070); the TC id is no ICAO code, so `icao_id` stays null
ECCC_IDS_OF_52 = {"wmo_id": "71798", "wigos_id": None, "icao_id": None, "climate_id": "1012710", "tc_id": "WPF"}
ECCC_IDS_OF_2 = {"wmo_id": None, "climate_id": "101AE00", "tc_id": None}

# the `WSI` of `meta1.csv` is the id and the WIGOS id; the WMO number is its local part only where the issuer is
# 20000, so not for the 1562 of the Czech issuer, of which 268 have a local part of five digits that looks like one;
# `GH_ID` is CHMI's own code. Nová Lhota is no sub-daily station (GH-4070)
CHMI_IDS = {
    "0-20000-0-11406": {
        "wigos_id": "0-20000-0-11406",
        "wmo_id": "11406",
        "icao_id": None,
        "gh_id": "L3CHEB01",
    },
    "0-203-0-20303032003": {"wigos_id": "0-203-0-20303032003", "wmo_id": None, "gh_id": "O1JAVR01"},
    "0-203-0-41302035001": {"wigos_id": "0-203-0-41302035001", "wmo_id": None, "gh_id": "B1NLHO01"},
}

STUBS = [
    Stub(
        "aemet/observation daily/data",
        _aemet,
        expected={
            "3195": {"wmo_id": "08222", "wigos_id": None, "icao_id": None},
            "2847X": {"wmo_id": None},
        },
    ),
    Stub(
        "dmi/observation daily/data",
        _dmi,
        # the `wmoStationId` of the list where it is in a WMO block of Greenland, Denmark or the Faroe Islands
        # (GH-4070), and the `wigos_id` that OSCAR lists as `0-208-0-<stationId>` (the stub of its register is
        # `tests/model/oscar_rows.py`, GH-4074)
        expected={
            "06180": {"wmo_id": "06180", "wigos_id": "0-208-0-06180", "icao_id": None},
            "06041": {"wigos_id": "0-208-0-06041"},
            "04202": {"wmo_id": "04202", "wigos_id": "0-208-0-04202"},  # GRL, the second territory of its scheme
            "04205": {"wigos_id": "0-208-0-04205"},
            "06007": {"wmo_id": None},
            "32210": {"wmo_id": None},
        },
    ),
    Stub(
        "fmi/observation hourly/data",
        _fmi,
        (FMI_ANTARCTICA,),
        # the `locationcode/wmo` and `locationcode/icao` names of the facilities (GH-4070), and the `wigos_id` that
        # OSCAR lists as `0-246-0-<fmisid>` (the stub of its register is `tests/model/oscar_rows.py`, GH-4074)
        expected={
            "100907": {"wmo_id": "02970", "icao_id": "EFMA", "wigos_id": "0-246-0-100907"},
            "112275": {"wmo_id": "89014", "icao_id": None},
            "100539": {"wmo_id": None, "icao_id": None},
        },
    ),
    Stub(
        "meteoswiss/observation daily/data",
        _meteoswiss,
        # `station_wigos_id` as the WIGOS id, and as the WMO number only where it is of the issuer 20000
        expected={
            "ABO": {"wigos_id": "0-20000-0-06735", "wmo_id": "06735", "icao_id": None},
            "SMA": {"wigos_id": "0-20000-0-06660", "wmo_id": "06660"},
            "BIA": {"wigos_id": "0-756-0-BIA", "wmo_id": None},
        },
    ),
    Stub(
        "rmi/observation 10_minutes/data",
        _rmi,
        # the WMO number of the WSI of WMO's issuer (`code` 6414 is 06414 without its zero), none for De Haan; the
        # ids are those of GH-4070
        expected={
            "6414": {"wigos_id": "0-20000-0-06414", "wmo_id": "06414", "icao_id": None},
            "6447": {"wigos_id": "0-20000-0-06447", "wmo_id": "06447"},
            "10101002": {"wigos_id": "0-56-101-01002", "wmo_id": None},
        },
    ),
    Stub("smhi/observation hourly/data", _smhi),
    Stub("eaufrance/hubeau 5_minutes/data", _hubeau, (HUBEAU_BLAVET,), expected=HUBEAU_EXPECTED),
    Stub("wsv/pegel 10_minutes+15_minutes/data", _wsv, (WSV_NO_POSITION, WSV_TIEL)),
    Stub(
        "nws/observation hourly/data",
        _nws,
        expected={
            "KDEN": {"wmo_id": "72565", "icao_id": None, "wigos_id": None},
            "PANC": {"wmo_id": "70273"},
            "K37W": {"wmo_id": None},
            "03PS": {"wmo_id": None},
        },
    ),
    Stub("meteofrance/observation daily/core", _meteofrance_observation, expected=METEOFRANCE_EXPECTED),
    # the `Id` of the list is the WMO number (GH-4070)
    Stub(
        "meteofrance/synop subdaily/data",
        _meteofrance_synop,
        expected={
            station_id: {"wmo_id": station_id, "wigos_id": None, "icao_id": None}
            for station_id in ("07002", "07149", "61968", "78897", "89642")
        },
    ),
    Stub(
        "eccc/observation hourly/data",
        _eccc_hourly,
        # the hourly collection of Esquimalt Harbour starts 1994-02-01 00:00 PST, the station in 1957
        expected={
            "52": {"start_timestamp": dt.datetime(1994, 2, 1, 8, tzinfo=dt.UTC), **ECCC_IDS_OF_52},
            "7559": {"start_timestamp": dt.datetime(1988, 4, 1, 9, tzinfo=dt.UTC), "wmo_id": None, "tc_id": "YLT"},
        },
    ),
    Stub(
        "eccc/observation daily/data",
        _eccc_daily,
        expected={"52": {"start_timestamp": dt.datetime(1957, 10, 1, tzinfo=dt.UTC), **ECCC_IDS_OF_52}},
    ),
    Stub(
        "eccc/observation monthly/data",
        _eccc_monthly,
        expected={"52": ECCC_IDS_OF_52, "2": ECCC_IDS_OF_2},
    ),
    Stub("dwd/mosmix hourly/small", _dwd_mosmix, (DWD_NAMES,), expected=MOSMIX_IDS),
    # the stations of the catalogue that have a report file: not `72520`
    Stub(
        "dwd/poi hourly/data",
        _dwd_poi,
        (DWD_NAMES,),
        expected={station_id: fields for station_id, fields in MOSMIX_IDS.items() if station_id != "72520"},
    ),
    Stub("dwd/dmo hourly/icon", _dwd_dmo, expected=DMO_EXPECTED),
    Stub("dwd/observation daily/climate_summary", _dwd_observation, expected=OBSERVATION_EXPECTED),
    # the DUETT ids (18xxx) are no ids of the Stationslexikon: no WMO number; the soil list has DWD's station ids, so
    # Dresden-Klotzsche `01048` has its `10488` and Großenkneten and Doberlug-Kirchhain have none (GH-4162)
    Stub(
        "dwd/derived hourly/radiation_global",
        _dwd_derived,
        expected={station_id: {"wmo_id": None} for station_id in ("18000", "18001", "18008", "18020")},
    ),
    Stub(
        "dwd/derived daily/soil",
        _dwd_derived_soil,
        expected={
            "00044": {"wmo_id": None},
            "00073": {"wmo_id": None},
            "01001": {"wmo_id": None},
            "01048": {"wmo_id": "10488"},
        },
    ),
    Stub("dwd/phenology annual/annual_apple", _dwd_phenology),
    Stub(
        "hungaromet/observation 10_minutes/data",
        _hungaromet("10_minutes"),
        expected={
            # the two rows of a station that left for 16 months are one station from the first day (1995, which no
            # archive reaches: the start is that of the first archives of the repository) to the last, and a station in
            # service ends on the day the list was written, which is no end
            "13704": {"start_timestamp": dt.datetime(2002, 1, 1, tzinfo=dt.UTC), "end_timestamp": None},
            "44625": {"end_timestamp": dt.datetime(2024, 10, 17, tzinfo=dt.UTC), "name": "Budapest Ferihegy"},
            "13711": {"name": "Fertőrákos", "region": "Győr-Moson-Sopron", "elevation": 116.8},
        },
    ),
    Stub("hungaromet/observation 10_minutes/wind", _hungaromet("10_minutes", "wind")),
    Stub("hungaromet/observation hourly/data", _hungaromet("hourly")),
    Stub("hungaromet/observation daily/data", _hungaromet("daily")),
    # the rain list has no row for 23201 and 56300, which have archives of the gauge: they are the stations of the
    # list of the automatic ones, with no start and end (those of the list are the automatic station's)
    Stub(
        "hungaromet/observation daily/rain",
        _hungaromet("daily", "rain"),
        expected={
            "13601": {"start_timestamp": dt.datetime(2002, 1, 1, tzinfo=dt.UTC)},
            "23201": {"name": "Mosonmagyaróvár"},
            "56300": {"start_timestamp": None, "end_timestamp": None},
        },
    ),
    Stub("hungaromet/observation monthly/data", _hungaromet("monthly")),
    Stub("ipma/observation hourly/data", _ipma),
    Stub("lhmt/observation hourly/data", _lhmt),
    Stub(
        "nrcs/snotel daily/snowpack",
        _nrcs_snotel,
        expected={
            # 6,170 feet, and the begin of the station in its standard time (UTC-8, Alaska UTC-9) as the UTC instant,
            # less the six years a first value can precede the begin of the list
            "301": {"region": "CA", "elevation": pytest.approx(1880.616, abs=1e-3), "end_timestamp": None},
            "713": {"start_timestamp": dt.datetime(1979, 10, 1, 8, tzinfo=dt.UTC) - dt.timedelta(days=6 * 366)},
            "1267": {
                "start_timestamp": dt.datetime(2014, 8, 28, 9, tzinfo=dt.UTC) - dt.timedelta(days=6 * 366),
                "region": "AK",
            },
        },
    ),
    Stub("knmi/observation daily/data", _knmi, expected=KNMI_EXPECTED),
    Stub("metno/frost hourly/data", _metno_frost, (FROST_NO_POSITION,), expected=FROST_EXPECTED),
    Stub("metoffice/observation daily/rain", _metoffice),
    Stub(
        "noaa/ghcn hourly/data",
        _ghcn_hourly,
        (GHCN_NO_POSITION, GHCN_NAMES),
        # the `WMO_ID` and `ICAO` columns of the list (GH-4070)
        expected={
            "ARM00087500": {"wmo_id": "87500", "icao_id": None, "wigos_id": None},
            "GMI0000EDDH": {"wmo_id": None, "icao_id": "EDDH"},
        },
    ),
    Stub(
        "noaa/ghcn daily/data",
        _ghcn_daily,
        (GHCN_NAMES,),
        # the `WMO ID` column of the list (GH-4070), not the number in the GHCN id; none for a station without one
        expected={
            "GM000010147": {"wmo_id": "10147", "icao_id": None, "wigos_id": None},
            "BR000269000": {"wmo_id": "82200", "icao_id": None, "wigos_id": None},
        },
    ),
    # the `Synopstationsnummer` of the list: the composite series `1` has none (GH-4070)
    Stub(
        "geosphere/observation daily/data",
        _geosphere,
        expected={"500": {"wmo_id": "11021"}, "1": {"wmo_id": None}, "12": {"wmo_id": None}},
    ),
    Stub(
        "chmi/observation daily/data",
        _chmi,
        (CHMI_NAME,),
        expected=CHMI_IDS,
    ),
    Stub(
        "chmi/observation hourly/data",
        _chmi_hourly,
        expected={wsi: ids for wsi, ids in CHMI_IDS.items() if wsi != "0-203-0-41302035001"},
    ),
    Stub(
        "dwd/road 15_minutes/data",
        _dwd_road,
        needs_bufr=True,
        # the group is the directory the report was read from, not the name of its file (`HJ` holds `DWKK_LATEST-HH`)
        expected={
            "C500": {"station_group": "HJ", "name": "Am Botterbarg", "road_type": 1, "road_sector": None},
            "O456": {"station_group": "LH", "road_name": "B173W", "road_surroundings_type": None},
        },
    ),
    Stub("dwd/swsmos hourly/data", _dwd_swsmos),
    # the position is that of a DWD station of the place, or GeoNames' for Bonn (`provider/dwd/uvi/places.py`)
    Stub(
        "dwd/uvi daily/data",
        _dwd_uvi,
        expected={
            "zugspitze": {"name": "Zugspitze", "latitude": 47.421, "longitude": 10.9848, "elevation": 2956.0},
            "frankfurt-main": {"name": "Frankfurt/Main", "latitude": 50.0259, "longitude": 8.5213},
            "bonn": {"latitude": 50.73438, "longitude": 7.09549, "elevation": 64.0},
        },
    ),
    Stub(
        "dwd/pollen daily/data",
        _dwd_pollen,
        (POLLEN_NO_POSITION,),
        expected={
            "124": {"name": "Bayern: Mainfranken", "region": "Bayern", "latitude": None, "longitude": None},
            "20": {"name": "Mecklenburg-Vorpommern", "region": "Mecklenburg-Vorpommern"},
            "11": {"name": "Schleswig-Holstein und Hamburg: Inseln und Marschen"},
        },
    ),
    Stub(
        "ea/hydrology 15_minutes/data",
        _ea_hydrology,
        (EA_NO_POSITION,),
        # the national ids (GH-4070): one text each, the all-digit then the lowest where the listing gives two, null
        # where it gives none
        expected={
            "fcdd7420-c000-4db7-99fa-3835a65372fe": {"nrfa_id": "37006", "rloi_id": "6149"},
            "ab5db73f-059e-4d10-9b92-5a640db3c1ab": {"nrfa_id": "76003", "rloi_id": "5141"},
            "959f3e4f-bb6e-4f4a-8082-0157eea99482": {"nrfa_id": "52017", "rloi_id": "3060"},
            "3e7d8886-824c-4c3b-80d3-038758ba3179": {"nrfa_id": None, "rloi_id": None},
        },
    ),
    Stub("imgw/hydrology daily/hydrology", _imgw_hydrology),
    Stub(
        "imgw/meteorology daily/climate",
        _imgw_meteorology,
        # `short_code` as `wykaz_stacji.csv` writes it, without its blanks; none for a station with two codes
        # (BABIMOST) and for one the list does not name
        expected={
            "249170080": {"short_code": None},
            "249180010": {"short_code": "5409"},
            "249190890": {"short_code": "6552"},
            "252150270": {"short_code": None},
            "252180290": {"short_code": None},
        },
    ),
    Stub(
        "imgw/meteorology daily/synop",
        _imgw_meteorology_synop,
        expected={
            "349190600": {"name": "Bielsko-Biała", "elevation": 396.0, "short_code": "600"},
            "352200375": {"name": "Warszawa", "latitude": 52.1628, "longitude": 20.9611, "short_code": "375"},
        },
    ),
]
