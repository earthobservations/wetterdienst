# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A file whose address is built without a listing is asked for once where it is not there (GH-5326)."""

from __future__ import annotations

import collections
import datetime as dt
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, ClassVar

import polars as pl
import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model import fetch_ahead
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation import api as chmi_api
from wetterdienst.provider.lhmt.observation import LhmtObservationRequest
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest
from wetterdienst.provider.metoffice.observation import api as metoffice_api
from wetterdienst.settings import Settings
from wetterdienst.util import network
from wetterdienst.util.network import File, RemoteFileNotFoundError, download_file, download_files

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


class _Server(ThreadingHTTPServer):
    hits: collections.Counter[str]
    #: the body of the paths that are there, by their end
    bodies: ClassVar[dict[str, bytes]] = {}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        """Count the request and answer by the path."""
        self.server.hits[self.path] += 1
        body = next((body for end, body in self.server.bodies.items() if self.path.endswith(end)), None)
        status = 500 if self.path.endswith("/broken") else 200 if body is not None else 404
        self.send_response(status)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def fetch_ahead_wanted() -> None:
    """Say to `tests/conftest.py` that the test is of the fetch-ahead, which it keeps out of the others."""


@pytest.fixture
def server() -> Iterator[_Server]:
    """Serve on this machine and count the requests."""
    server = _Server(("127.0.0.1", 0), _Handler)
    server.hits = collections.Counter()
    server.bodies = {}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("path", "retry_missing", "requests"),
    [
        ("/there", False, 1),
        ("/missing", False, 1),
        # an address from a listing may race a publication
        ("/missing", True, 2),
        # a failure of the server is retried either way
        ("/broken", False, 2),
        ("/broken", True, 2),
    ],
)
def test_download_file_requests(
    server: _Server, tmp_path: Path, path: str, *, retry_missing: bool, requests: int
) -> None:
    """Only the retry of a 404 is switched off."""
    server.bodies["/there"] = b"x"

    download_file(f"{server.url}{path}", tmp_path, CacheExpiry.FIVE_MINUTES, retry_missing=retry_missing)

    assert server.hits == {path: requests}


def test_download_files_passes_the_switch_on(server: _Server, tmp_path: Path) -> None:
    """Every file of a batch is asked for once."""
    server.bodies["/there"] = b"x"

    download_files(
        [f"{server.url}/there", f"{server.url}/missing"], tmp_path, CacheExpiry.FIVE_MINUTES, retry_missing=False
    )

    assert server.hits == {"/there": 1, "/missing": 1}


def _list(cls: type, station_ids: list[str], resolution: str, dataset: str, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        {
            "resolution": resolution,
            "dataset": dataset,
            "station_id": station_id,
            "start_timestamp": dt.datetime(1990, 1, 1, tzinfo=dt.UTC),
            "end_timestamp": dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
            "latitude": 50.0,
            "longitude": 14.0,
            "elevation": 1.0,
            "name": "Stub",
            "state": "x",
        }
        for station_id in station_ids
    ]
    monkeypatch.setattr(cls, "_all", lambda _: pl.LazyFrame(rows))


def test_a_file_that_goes_while_it_is_written_is_asked_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A `FileNotFoundError` of this machine is no 404 of the server."""
    reads = []

    def read(*_args: object, **_kwargs: object) -> None:
        reads.append(1)
        raise FileNotFoundError

    monkeypatch.setattr(network, "_read_once", read)

    download_file("http://127.0.0.1:1/x", tmp_path, CacheExpiry.FIVE_MINUTES, retry_missing=False)

    assert len(reads) == 2


@pytest.mark.parametrize(
    ("error", "noted"),
    [(RemoteFileNotFoundError("x"), True), (FileNotFoundError("a cache file that went"), False)],
)
def test_fetch_ahead_notes_the_404_of_the_server_alone(
    error: FileNotFoundError, *, noted: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file lost on this machine is left to the station's own download."""
    url = "http://127.0.0.1:1/x"
    monkeypatch.setattr(fetch_ahead, "download_file", lambda **_: File(url=url, content=error, status=404))
    missing: set[str] = set()
    ahead = fetch_ahead.FetchAhead(
        settings=Settings(cache_dir=tmp_path),
        depth=1,
        stations=lambda _: None,
        count=0,
        files_of=lambda *_: None,
        missing=missing,
    )

    ahead._fetch(  # noqa: SLF001
        fetch_ahead._Fetch(urls=[url], ttls={url: CacheExpiry.FIVE_MINUTES}, stop=threading.Event())  # noqa: SLF001
    )

    assert (url in missing) is noted


@pytest.mark.usefixtures("fetch_ahead_wanted")
def test_chmi_asks_each_file_once_however_many_stations_are_read(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files that are fetched ahead are asked for once, those that are there and those that are not."""
    monkeypatch.setattr(chmi_api, "_BASE_URL", server.url)
    ids = ["0-20000-0-11518", "0-20000-0-11406", "0-20000-0-11414"]
    _list(ChmiObservationRequest, ids, "10_minutes", "data", monkeypatch)
    server.bodies["-202001.csv"] = b"STATION,ELEMENT,DT,VALUE,FLAG,QUALITY,\ns,T,2020-01-01T00:00Z,1.0,,0.0,\n"
    request = ChmiObservationRequest(
        parameters=[("10_minutes", "data", "temperature_air_2m")],
        start="2020-01-01",
        end="2020-03-31",
        settings=Settings(cache_dir=tmp_path),
    )
    values = request.filter_by_station_id(ids).values()

    df = values.all().df

    assert df.get_column("station_id").n_unique() == 3
    assert len(server.hits) == 9
    assert set(server.hits.values()) == {1}

    values.all()

    # nothing is remembered from one read to the next: the files that are not there are asked for again
    assert sorted(server.hits.values()) == [1, 1, 1, 2, 2, 2, 2, 2, 2]


def test_chmi_asks_again_for_a_file_that_its_listing_named(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The daily files are those of the listing the stations come from, which may race a publication."""
    monkeypatch.setattr(chmi_api, "_BASE_URL", server.url)
    _list(ChmiObservationRequest, ["0-20000-0-11518"], "daily", "data", monkeypatch)

    ChmiObservationRequest(
        parameters=[("daily", "data", "snow_depth")], settings=Settings(cache_dir=tmp_path)
    ).filter_by_station_id("0-20000-0-11518").values().all()

    assert list(server.hits.values()) == [2]


def test_lhmt_asks_a_day_it_does_not_have_once(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each day of a stretch without files is one request."""
    monkeypatch.setattr(lhmt_api, "_BASE_URL", server.url)
    _list(LhmtObservationRequest, ["vilniaus-ams"], "hourly", "data", monkeypatch)

    LhmtObservationRequest(
        parameters=[("hourly", "data", "temperature_air_2m")],
        start="2020-01-01",
        end="2020-01-05",
        settings=Settings(cache_dir=tmp_path),
    ).filter_by_station_id("vilniaus-ams").values().all()

    assert len(server.hits) == 5
    assert set(server.hits.values()) == {1}


def test_metoffice_asks_a_station_year_it_does_not_have_once(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A year without a file is one request for each quality-control version."""
    values_class = metoffice_api.MetOfficeObservationValues
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_args, **_kwargs: "202507")
    monkeypatch.setattr(values_class, "_token", lambda _self, _settings: "token")
    monkeypatch.setattr(values_class, "_station_slug_and_county", lambda *_args: ("county", "slug"))
    monkeypatch.setattr(
        metoffice_api,
        "_station_path_url",
        lambda *_args, qc_version, year: f"{server.url}/{qc_version}/{year}.csv",
    )
    _list(MetOfficeObservationRequest, ["00009"], "daily", "rain", monkeypatch)

    with pytest.raises(DownloadError):
        values_class.__new__(values_class)._download(  # noqa: SLF001
            f"{server.url}/required", Settings(cache_dir=tmp_path), "token", missing_ok=False
        )
    assert server.hits.pop("/required") == 2

    MetOfficeObservationRequest(
        parameters=[("daily", "rain", "precipitation_amount")],
        start="2015-01-02",
        end="2016-12-31",
        settings=Settings(cache_dir=tmp_path, auth={"ceda": "user:password"}),
    ).filter_by_station_id("00009").values().all()

    assert server.hits == {"/1/2015.csv": 1, "/0/2015.csv": 1, "/1/2016.csv": 1, "/0/2016.csv": 1}
