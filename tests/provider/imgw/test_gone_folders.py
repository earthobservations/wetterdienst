# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
# IMGW-PIB data (CC BY-NC-ND 4.0), which the MIT licence of this repository does not cover; see
# docs/data/provider/data-use.md. Its credit, § 5 ust. 3 and 4 of its terms:
#   „Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowy Instytut Badawczy"
#   „Dane Instytutu Meteorologii i Gospodarki Wodnej –  # noqa: RUF003
#   Państwowego Instytutu Badawczego zostały przetworzone"
"""A period folder or an archive of IMGW's server that is gone since its listing is told, not a 500 (GH-4205).

The walk of the values lists the dataset directory, then each period folder that overlaps the window, then downloads
the archives. IMGW consolidates its archives, so a folder the listing names may answer a 404 and a listed archive may
be gone at its download. The walk answers with what is left and says so in the answer's `warnings`: `file-skipped`
naming the station, which keeps `parameter-without-rows` ("the source has no values") from saying the opposite. The
server is `tests/nginx_stub.py`, and the walk is the library's own (`begin_response()`, `recorded_warnings()`).
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.nginx_stub import NginxLike, serving
from wetterdienst import Settings
from wetterdienst.provider.imgw.fileindex import list_files_for_interval
from wetterdienst.provider.imgw.meteorology import ImgwMeteorologyRequest
from wetterdienst.provider.imgw.meteorology.api import ImgwMeteorologyMetadata, ImgwMeteorologyValues
from wetterdienst.util.response_warnings import SkipCause, begin_response, collecting, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


UTC = dt.UTC
STATION = "249180010"
POINT = (49.99, 18.92)
_CATALOGUE = (
    "LP.;Kod 9-znakowy;Nazwa stacji;Rzeka;Rok założenia;Szerokość geograficzna;Długość geograficzna;"
    "Wysokość n.p.m.\r\n"
    "1;249180010;Pszczyna;Pszczynka (2116);1954;49 59 44;18 55 09;270\r\n"
)
_MONTHLY = ImgwMeteorologyMetadata.monthly.climate
DIRECTORY = f"/{_MONTHLY.resolution.name_original}/"


def _zip(member: str, csv: str) -> bytes:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(member, csv.encode("latin-1"))
    return archive.getvalue()


def _k_m_d_line(year: int, month: int, rain: str) -> str:
    """Give the row of `k_m_d` for a month: every pair a value and its status, the day counts carry none."""
    fields = ["0"] * 27
    fields[0] = STATION
    fields[1] = "PSZCZYNA"
    fields[2] = str(year)
    fields[3] = str(month)
    for position, value in zip((4, 6, 8, 10, 12, 14), ("14.2", "3.1", "-12.4", "-5.0", "-1.2", "-15.0"), strict=True):
        fields[position] = value
        fields[position + 1] = ""
    fields[16] = rain
    fields[17] = ""
    fields[18] = "6.1"
    fields[19] = ""
    fields[22] = "21"
    fields[23] = ""
    return ",".join(fields)


_ARCHIVES = {2022: _k_m_d_line(2022, 12, "1.41"), 2023: _k_m_d_line(2023, 1, "1.42")}


def _archive(server: NginxLike, folder: str, year: int) -> None:
    """Serve the archive of the year in the period `folder`, which lists it."""
    name = f"{year}_m_k.zip"
    server.directories.setdefault(f"{DIRECTORY}{folder}/", []).append(name)
    server.contents[f"{DIRECTORY}{folder}/{name}"] = _zip(f"k_m_d_{year}.csv", _ARCHIVES[year])


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[NginxLike]:
    """Serve the catalogue and the monthly directory with the folders of 2022 and 2023, each with one archive."""
    with serving() as state:
        monkeypatch.setattr(ImgwMeteorologyValues, "_endpoint", f"{state.base}/{{resolution}}/")
        monkeypatch.setattr(ImgwMeteorologyRequest, "_endpoint", f"{state.base}/kody_stacji.csv")
        # the list of codes beside the catalogue is another read, held by the tests of the station list
        monkeypatch.setattr(
            ImgwMeteorologyRequest,
            "_codes",
            lambda *_: pl.DataFrame(schema={"station_id": pl.String, "short_code": pl.String}),
        )
        state.contents["/kody_stacji.csv"] = _CATALOGUE.encode("utf8")
        state.directories[DIRECTORY] = ["2022/", "2023/"]
        _archive(state, "2022", 2022)
        _archive(state, "2023", 2023)
        yield state


def _request(tmp_path: Path, start: dt.datetime, end: dt.datetime, cache: str = "cache") -> ImgwMeteorologyRequest:
    return ImgwMeteorologyRequest(
        parameters=[("monthly", "climate", "precipitation_amount")],
        start=start,
        end=end,
        settings=Settings(cache_dir=str(tmp_path / cache)),
    )


def _values(request: ImgwMeteorologyRequest) -> pl.DataFrame:
    begin_response()
    return request.filter_by_station_id(STATION).values().all().df


def _told() -> dict[str, list[dict[str, Any]]]:
    told: dict[str, list[dict[str, Any]]] = {}
    for warning in recorded_warnings():
        told.setdefault(warning["code"], []).append(warning)
    return told


_BOTH_YEARS = (dt.datetime(2022, 12, 1, tzinfo=UTC), dt.datetime(2023, 1, 31, tzinfo=UTC))
_THIS_YEAR = (dt.datetime(2023, 1, 1, tzinfo=UTC), dt.datetime(2023, 1, 31, tzinfo=UTC))


def test_the_control_both_folders_are_read(server: NginxLike, tmp_path: Path) -> None:  # noqa: ARG001
    """With every folder there, both readings are in the answer and nothing is told."""
    df = _values(_request(tmp_path, *_BOTH_YEARS))

    assert sorted(df["value"].to_list()) == [1.41, 1.42]
    assert not _told()


def test_a_period_folder_that_is_gone_is_a_partial_answer_that_names_the_station(
    server: NginxLike, tmp_path: Path
) -> None:
    """The folder of 2023 answers a 404: the reading of 2022 is the answer, `file-skipped` names the station."""
    server.missing.add(f"{DIRECTORY}2023/")

    df = _values(_request(tmp_path, *_BOTH_YEARS))

    assert df["value"].to_list() == [1.41]
    told = _told()
    (skipped,) = told["file-skipped"]
    assert skipped["stations"] == [STATION]
    assert "the directory was found empty" in skipped["message"]
    # the answer does not also say the source has no values
    assert "parameter-without-rows" not in told


def test_a_window_whose_only_folder_is_gone_is_told_and_no_500(server: NginxLike, tmp_path: Path) -> None:
    """No file is left to read: the empty answer, which names the skip, not a polars `SchemaError`."""
    server.directories[DIRECTORY] = ["2023/"]
    server.missing.add(f"{DIRECTORY}2023/")

    df = _values(_request(tmp_path, *_THIS_YEAR))

    assert df.is_empty()
    told = _told()
    (skipped,) = told["file-skipped"]
    assert skipped["stations"] == [STATION]
    assert "parameter-without-rows" not in told


def test_an_empty_period_folder_is_no_500(server: NginxLike, tmp_path: Path) -> None:
    """A folder with no file reads as no file, as it did not for a window that held only it (a `SchemaError`)."""
    server.directories[DIRECTORY] = ["2023/"]
    server.directories[f"{DIRECTORY}2023/"] = []

    df = _values(_request(tmp_path, *_THIS_YEAR))

    assert df.is_empty()
    assert "file-skipped" not in _told()


def test_a_window_that_overlaps_no_folder_is_no_500(server: NginxLike, tmp_path: Path) -> None:  # noqa: ARG001
    """The folders are of 2022 and 2023 and the window is of 2010: no folder is read, no file, no 500."""
    df = _values(_request(tmp_path, dt.datetime(2010, 1, 1, tzinfo=UTC), dt.datetime(2010, 1, 31, tzinfo=UTC)))

    assert df.is_empty()


def test_an_archive_that_is_gone_at_its_download_is_told(server: NginxLike, tmp_path: Path) -> None:
    """The listing names the archive of 2023 and the server has none: 404, dropped, and told with the station."""
    del server.contents[f"{DIRECTORY}2023/2023_m_k.zip"]

    df = _values(_request(tmp_path, *_BOTH_YEARS))

    assert df["value"].to_list() == [1.41]
    told = _told()
    (skipped,) = told["file-skipped"]
    assert skipped["stations"] == [STATION]
    assert "the file was gone" in skipped["message"]
    assert "parameter-without-rows" not in told


def test_a_summary_tells_a_folder_that_is_gone_once_as_source_data_left_out(server: NginxLike, tmp_path: Path) -> None:
    """`summarize` folds the station's skip into `source-data-left-out`; the per-station `file-skipped` stays off."""
    server.missing.add(f"{DIRECTORY}2023/")
    request = _request(tmp_path, *_BOTH_YEARS)
    begin_response()

    request.summarize(POINT)

    told = _told()
    (summary,) = told["source-data-left-out"]
    assert summary["stations"] == [STATION]
    assert "the directory was found empty" in summary["message"]
    assert "file-skipped" not in told
    assert "parameter-without-rows" not in told


def test_the_fetch_ahead_lists_a_gone_folder_without_a_word(server: NginxLike, tmp_path: Path) -> None:
    """The hook of the meteorology values runs outside the station's collection: it skips and tells the walk nothing."""
    synop = ImgwMeteorologyMetadata.daily.synop  # the one dataset the hook lists archives of
    directory = f"/{synop.resolution.name_original}/"
    server.directories[directory] = ["2023/"]
    server.missing.add(f"{directory}2023/")
    values = ImgwMeteorologyValues.__new__(ImgwMeteorologyValues)
    values._sr = type("SR", (), {"start": None, "end": None, "settings": Settings(cache_dir=str(tmp_path))})()  # ty: ignore[invalid-assignment]  # noqa: SLF001
    begin_response()
    told_to_the_walk: list[SkipCause] = []

    # the hook is called as the walk calls it, with a station's collection set up to be told what is let go
    with collecting(lambda _whole_request, cause: told_to_the_walk.append(cause)):
        ahead = values._files_ahead("249180100", [synop])  # noqa: SLF001

    assert _requests_for(server, f"{directory}2023/") > 0
    assert ahead.urls == []
    assert told_to_the_walk == []
    assert not recorded_warnings()


def _requests_for(server: NginxLike, directory: str) -> int:
    """Count the requests the server met for a directory, with or without its `/`."""
    return sum(1 for _, path in server.requests if path.split("?")[0].rstrip("/") == directory.rstrip("/"))


def test_a_folder_that_stays_gone_has_the_parent_read_again_once_not_for_every_station(
    server: NginxLike, tmp_path: Path
) -> None:
    """The first station drops the cached listing of the parent and reads it again; the others take that listing."""
    catalogue = _CATALOGUE + "".join(
        f"{n};24918001{n};Station {n};Odra (1);1954;49 59 44;18 55 09;270\r\n" for n in range(2, 6)
    )
    server.contents["/kody_stacji.csv"] = catalogue.encode("utf8")
    server.missing.add(f"{DIRECTORY}2023/")

    def requests_for_parent(cache: str, stations: list[str]) -> int:
        server.requests.clear()
        begin_response()
        _request(tmp_path, *_BOTH_YEARS, cache=cache).filter_by_station_id(stations).values().all()
        return _requests_for(server, DIRECTORY)

    one = requests_for_parent("one", [STATION])
    five = requests_for_parent("five", [STATION, *(f"24918001{n}" for n in range(2, 6))])

    assert one >= 2  # the listing, and the listing read again
    assert five == one


def test_an_archive_that_was_consolidated_is_followed_by_the_next_request(server: NginxLike, tmp_path: Path) -> None:
    """The cached listings name an archive IMGW has moved: it is told gone once, the next request follows the move."""
    # an earlier request listed the parent and the folders, which the cache keeps (the archives were not read)
    settings = Settings(cache_dir=str(tmp_path / "cache"))
    assert len(list_files_for_interval(f"{server.base}{DIRECTORY}", settings, None)) == 2
    # IMGW consolidates 2023/ into 2021_2023/, while the listings of the parent and of 2023/ are still cached
    server.missing.add(f"{DIRECTORY}2023/")
    del server.contents[f"{DIRECTORY}2023/2023_m_k.zip"]
    server.directories[DIRECTORY] = ["2022/", "2021_2023/"]
    _archive(server, "2021_2023", 2023)

    df = _values(_request(tmp_path, *_BOTH_YEARS))

    assert df["value"].to_list() == [1.41]
    assert "the file was gone" in _told()["file-skipped"][0]["message"]
    df = _values(_request(tmp_path, *_BOTH_YEARS))
    assert sorted(df["value"].to_list()) == [1.41, 1.42]
    assert not _told()
