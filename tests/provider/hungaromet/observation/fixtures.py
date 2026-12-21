# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the Meteorological Data Repository of HungaroMet serves, as the tests of the provider and its stubs read it.

The station lists are rows of the real ones and the archives are zips of excerpts of real files, all read from
https://odp.met.hu/climate/observations_hungary/ on 2026-12-21 (``files/``: the meta lines, the header and the rows of
a few stamps, as the source wrote them, CRLF included). The listings are the real names of the stations used, with
what else the directories hold (the description of the product, two archives named for a date and no station, the
archives of stations that are closed). A download of an archive that is not served here is an error, so that a test
cannot read more than it names.
"""

from __future__ import annotations

import datetime as dt
import zipfile
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from wetterdienst.provider.hungaromet.observation import api
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

FILES = Path(__file__).parent / "files"
BASE = "https://odp.met.hu/climate/observations_hungary"
#: when the source wrote the archives, as its `Last-Modified` says (the daily recent archive of 13711, read 2026-12-21)
WRITTEN = dt.datetime(2026, 12, 21, 9, 55, 6, tzinfo=dt.UTC)
#: the day the files were read, which the periods of a window are taken against: the archives of `recent` and `now`
#: hold what they held then, so a test that read them on another day would ask for the wrong release
NOW = dt.datetime(2026, 12, 21, 12, 0, tzinfo=dt.UTC)

_HEADER = (
    "StationNumber;StartDate; EndDate;Latitude;Longitude;Elevation;StationName                             ;"
    "RegioName             ;EOR\r\n"
)
#: the list of the automatic stations: 7 of the 350 rows. 13704 has two rows (a gap of 16 months between them), 44625
#: closed on 2024-10-17 and 56300 on 2020-07-30, and 2026-12-21 is the day the list was written, the end of every
#: station in service
AUTO_LIST = (
    _HEADER + "        13704; 19950422;20040317; 47.6783;  16.6022;    232.8;Sopron Kuruc-domb                       ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13704; 20050727;20261221; 47.6783;  16.6022;    232.8;Sopron Kuruc-domb                       ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13711; 20031107;20261221; 47.7147;  16.6658;    116.8;Fertőrákos                              ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        23201; 19961231;20261221; 47.8897;  17.2672;    120.0;Mosonmagyaróvár                         ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        36100; 19950502;20261221; 46.9108;  18.0408;    107.2;Siófok                                  ;"
    "Somogy                ;EOR\r\n"
    "        44625; 20100407;20241017; 47.4369;  19.2542;    151.3;Budapest Ferihegy                       ;"
    "Budapest XVIII.       ;EOR\r\n"
    "        56300; 19980625;20200730; 46.8694;  20.5278;     84.4;Szarvas                                 ;"
    "Békés                 ;EOR\r\n"
)
#: the list of the wind stations: 3 of the 25 rows; 36100 is in the list of the automatic stations too
WIND_LIST = (
    _HEADER + "        26327; 20010504;20261221; 46.8717;  17.7086;    104.2;Zánka                                   ;"
    "Veszprém              ;EOR\r\n"
    "        26420; 20210729;20261221; 46.8528;  17.7842;    104.0;Balatonszemes platform                  ;"
    "Somogy                ;EOR\r\n"
    "        36100; 19950502;20261221; 46.9108;  18.0408;    107.2;Siófok                                  ;"
    "Somogy                ;EOR\r\n"
)
#: the list of the rain stations: 5 of the 1,387 rows, a row for each period a station was in a place (13601 and 13710
#: have two), which is not the list of the automatic stations: 23201 and 56300 have archives of rain and no row here
RAIN_LIST = (
    _HEADER + "        13600; 20080101;20261221; 47.6675;  16.4969;    336.0;Sopron Görbehalom                       ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13601; 19350101;19510131; 47.6667;  16.4833;    311.0;Sopron Görbehalom                       ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13601; 19540101;20071231; 47.6667;  16.4833;    311.0;Sopron Görbehalom                       ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13710; 20010101;20181231; 47.7147;  16.6658;    116.0;Fertőrákos                              ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
    "        13710; 20180901;20261221; 47.7147;  16.6658;    116.0;Fertőrákos                              ;"
    "Győr-Moson-Sopron     ;EOR\r\n"
)
LISTS = {
    "station_meta_auto.csv": AUTO_LIST,
    "station_meta_auto_wind.csv": WIND_LIST,
    "station_meta_daily_rain.csv": RAIN_LIST,
}

#: the archives each directory lists: the names of the stations above, as the directories write them
DIRECTORIES: dict[str, list[str]] = {
    "10_minutes/historical": [
        "HABP_10M_13704_20020101_20040317_hist.zip",
        "HABP_10M_13704_20050727_20251231_hist.zip",
        "HABP_10M_13711_20031107_20251231_hist.zip",
        "HABP_10M_23201_20020101_20251231_hist.zip",
        "HABP_10M_36100_20020101_20251231_hist.zip",
        "HABP_10M_44625_20100407_20241017_hist.zip",
        "HABP_10M_56300_20020101_20200730_hist.zip",
        "Leiras_automata_10perces-HABP_10M_hist-hu.pdf",
    ],
    # two archives named for a date and no station, which are of station 35418 (2026-12-21), and the stale one of a
    # station that closed in 2024
    "10_minutes/recent": [
        "HABP_10M_13704_akt.zip",
        "HABP_10M_13711_akt.zip",
        "HABP_10M_20230625_akt.zip",
        "HABP_10M_20240628_akt.zip",
        "HABP_10M_23201_akt.zip",
        "HABP_10M_36100_akt.zip",
        "HABP_10M_44625_akt.zip",
        "Leiras_automata_10perces-HABP_10M_akt-hu.pdf",
    ],
    "10_minutes/now": [
        "HABP_10M_13704_now.zip",
        "HABP_10M_13711_now.zip",
        "HABP_10M_23201_now.zip",
        "HABP_10M_36100_now.zip",
        "HABP_10M_44625_now.zip",
        "Leiras_automata_10perces-HABP_10M_now-hu.pdf",
    ],
    "10_minutes_wind/historical": [
        "HABP_10MWIND_26327_20020101_20251231_hist.zip",
        "HABP_10MWIND_26420_20210729_20251231_hist.zip",
        "HABP_10MWIND_36100_20020101_20251231_hist.zip",
    ],
    "10_minutes_wind/recent": [
        "HABP_10MWIND_26327_akt.zip",
        "HABP_10MWIND_26420_akt.zip",
        "HABP_10MWIND_36100_akt.zip",
    ],
    "10_minutes_wind/now": [
        "HABP_10MWIND_26327_now.zip",
        "HABP_10MWIND_26420_now.zip",
        "HABP_10MWIND_36100_now.zip",
    ],
    "hourly/historical": [
        "HABP_1H_13704_20020101_20040317_hist.zip",
        "HABP_1H_13704_20050727_20251231_hist.zip",
        "HABP_1H_13711_20031107_20251231_hist.zip",
        "HABP_1H_23201_20020101_20251231_hist.zip",
        "HABP_1H_36100_20020101_20251231_hist.zip",
        "HABP_1H_44625_20100407_20241017_hist.zip",
        "HABP_1H_56300_20020101_20200730_hist.zip",
        # the tar of 1.1 GB that the directory holds beside the archives of the stations
        "HABP_1H_all_hist_20020101_20251231.tar",
    ],
    "hourly/recent": [
        "HABP_1H_13704_akt.zip",
        "HABP_1H_13711_akt.zip",
        "HABP_1H_23201_akt.zip",
        "HABP_1H_36100_akt.zip",
        "HABP_1H_44625_akt.zip",
    ],
    "hourly/now": [
        "HABP_1H_13704_now.zip",
        "HABP_1H_13711_now.zip",
        "HABP_1H_23201_now.zip",
        "HABP_1H_36100_now.zip",
        "HABP_1H_44625_now.zip",
    ],
    "daily/historical": [
        "HABP_1D_13704_20020101_20040317_hist.zip",
        "HABP_1D_13704_20050727_20251231_hist.zip",
        "HABP_1D_13711_20031107_20251231_hist.zip",
        # the archive of one day of a station that is in no list (2022-04-01)
        "HABP_1D_14308_20220401_20220401_hist.zip",
        "HABP_1D_23201_20020101_20251231_hist.zip",
        "HABP_1D_36100_20020101_20251231_hist.zip",
        "HABP_1D_44625_20100407_20241017_hist.zip",
        "HABP_1D_56300_20020101_20200730_hist.zip",
    ],
    "daily/recent": [
        "HABP_1D_13704_akt.zip",
        "HABP_1D_13711_akt.zip",
        "HABP_1D_23201_akt.zip",
        "HABP_1D_36100_akt.zip",
        "HABP_1D_44625_akt.zip",
    ],
    "monthly/historical": [
        "HABP_1MO_13704_200201_200403_hist.zip",
        "HABP_1MO_13704_200507_202512_hist.zip",
        "HABP_1MO_13711_200311_202512_hist.zip",
        "HABP_1MO_23201_200201_202512_hist.zip",
        "HABP_1MO_36100_200201_202512_hist.zip",
        "HABP_1MO_44625_201004_202410_hist.zip",
        "HABP_1MO_56300_200201_202007_hist.zip",
    ],
    "monthly/recent": [
        "HABP_1MO_13704_akt.zip",
        "HABP_1MO_13711_akt.zip",
        "HABP_1MO_23201_akt.zip",
        "HABP_1MO_36100_akt.zip",
        "HABP_1MO_44625_akt.zip",
    ],
    "daily_rain/historical": [
        "HABP_1RD_13600_20080101_20251231_hist.zip",
        "HABP_1RD_13601_20020101_20071231_hist.zip",
        "HABP_1RD_13710_20020101_20251231_hist.zip",
        # the gauges of two automatic stations, whose rows the list of the rain stations does not carry
        "HABP_1RD_23201_20080801_20180331_hist.zip",
        "HABP_1RD_56300_20020101_20041231_hist.zip",
    ],
    "daily_rain/recent": ["HABP_1RD_13600_akt.zip", "HABP_1RD_13710_akt.zip"],
}

#: the archives that have a file of the excerpts, by the URL's path below the base
EXCERPTS: dict[str, str] = {
    "10_minutes/recent/HABP_10M_13711_akt.zip": "HABP_10M_20260101_20261220_13711.csv",
    "10_minutes/now/HABP_10M_13711_now.zip": "HABP_10M_now_20261220_20261221_13711.csv",
    "hourly/recent/HABP_1H_13711_akt.zip": "HABP_1H_20260101_20261220_13711.csv",
    "hourly/now/HABP_1H_13711_now.zip": "HABP_1H_now_20261220_20261221_13711.csv",
    "daily/recent/HABP_1D_13711_akt.zip": "HABP_1D_20260101_20261220_13711.csv",
    "monthly/recent/HABP_1MO_13711_akt.zip": "HABP_1MO_202601_202611_13711.csv",
    "10_minutes_wind/recent/HABP_10MWIND_36100_akt.zip": "HABP_10MWIND_20260101_20261220_36100.csv",
    "10_minutes_wind/now/HABP_10MWIND_36100_now.zip": "HABP_10MWIND_now_20261220_20261221_36100.csv",
    "daily_rain/historical/HABP_1RD_13600_20080101_20251231_hist.zip": "HABP_1RD_20080101_20251231_13600.csv",
    "daily/historical/HABP_1D_13704_20020101_20040317_hist.zip": "HABP_1D_20020101_20040317_13704.csv",
    "daily/historical/HABP_1D_13704_20050727_20251231_hist.zip": "HABP_1D_20050727_20251231_13704.csv",
}


def archive(csv_name: str) -> bytes:
    """Give the zip of an excerpt, which holds the CSV under the name the source gives it."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr(csv_name, (FILES / csv_name).read_bytes())
    return buffer.getvalue()


def listing(url: str, *_args: object, **_kwargs: object) -> list[str]:
    """Answer the listing of a directory of the repository: the names it holds as URLs, none for a directory unknown."""
    directory = url.removeprefix(f"{BASE}/").rstrip("/")
    return [f"{BASE}/{directory}/{name}" for name in DIRECTORIES.get(directory, [])]


def serve(
    monkeypatch: pytest.MonkeyPatch,
    *,
    asked: list[str] | None = None,
    listings: Callable[..., list[str]] = listing,
) -> list[str]:
    """Make the listings and downloads of the provider answer from this module, and give the list of URLs asked for."""
    asked = [] if asked is None else asked

    def download_file(*, url: str, **_: object) -> File:
        path = url.removeprefix(f"{BASE}/")
        if path.startswith("meta/") and path.removeprefix("meta/") in LISTS:
            return File(url=url, content=BytesIO(LISTS[path.removeprefix("meta/")].encode("utf8")), status=200)
        if path in EXCERPTS:
            asked.append(path)
            return File(url=url, content=BytesIO(archive(EXCERPTS[path])), status=200, last_modified=WRITTEN)
        msg = f"the stub serves nothing for {url}"
        raise AssertionError(msg)

    monkeypatch.setattr(api, "download_file", download_file)
    monkeypatch.setattr(api, "list_remote_files_fsspec", listings)
    monkeypatch.setattr(api, "_utc_now", lambda: NOW)
    return asked
