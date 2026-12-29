# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The readers no read of `dropping_unreadable_downloads` could see drop a broken cached file too (GH-4995).

A local server answers a broken body until it is told otherwise and counts what it is asked for, so each test says how
often a broken file is asked for again and that the good one that follows is read.
"""

from __future__ import annotations

import bz2
import datetime as dt
import gzip
import io
import json
import tarfile
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst.exceptions import DownloadError, MetaFileFormatError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.aemet.observation import api as aemet
from wetterdienst.provider.dwd.mosmix.access import KMLReader
from wetterdienst.provider.dwd.pollen import api as pollen
from wetterdienst.provider.dwd.radar import api as radar_api
from wetterdienst.provider.dwd.radar.api import DwdRadarValues
from wetterdienst.provider.dwd.swsmos import api as swsmos
from wetterdienst.provider.dwd.uvi import api as uvi
from wetterdienst.provider.geosphere.observation import api as geosphere
from wetterdienst.provider.imgw.meteorology import api as imgw
from wetterdienst.provider.noaa.ghcn import api as ghcn
from wetterdienst.settings import Settings
from wetterdienst.util import network
from wetterdienst.util.archive import open_zip
from wetterdienst.util.network import download_file, dropping_unreadable_downloads

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path


class _Source(BaseHTTPRequestHandler):
    """Serve `server.bodies` by path, and count the requests."""

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.server.hits[self.path] += 1  # ty: ignore[unresolved-attribute]
        body = self.server.bodies[self.path]  # ty: ignore[unresolved-attribute]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server() -> Iterator[ThreadingHTTPServer]:
    """Serve on a local port; `server.bodies` is what each path answers, `server.hits` what was asked."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Source)
    httpd.hits = Counter()  # ty: ignore[unresolved-attribute]
    httpd.bodies = {}  # ty: ignore[unresolved-attribute]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture(autouse=True)
def _nothing_dropped() -> Iterator[None]:
    """Let each test meet a process that has dropped nothing."""
    network._unreadable_dropped.clear()  # noqa: SLF001
    yield
    network._unreadable_dropped.clear()  # noqa: SLF001


def _cooldown_over() -> None:
    for key in network._unreadable_dropped:  # noqa: SLF001
        network._unreadable_dropped[key] -= network._UNREADABLE_COOLDOWN_SECONDS + 1  # noqa: SLF001


def _url(server: ThreadingHTTPServer, path: str) -> str:
    return f"http://127.0.0.1:{server.server_port}{path}"


def _zip(name: str, content: bytes) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        archive.writestr(name, content)
    return body.getvalue()


_KML = b"""<?xml version="1.0"?>
<kml:kml xmlns:kml="http://www.opengis.net/kml/2.2" xmlns:dwd="https://opendata.dwd.de/weather/lib/pointforecast">
<kml:Document><kml:ExtendedData><dwd:ProductDefinition>
<dwd:Issuer>DWD</dwd:Issuer><dwd:ProductID>MOSMIX</dwd:ProductID><dwd:GeneratingProcess>x</dwd:GeneratingProcess>
<dwd:IssueTime>2026-12-01T03:00:00.000Z</dwd:IssueTime>
<dwd:ForecastTimeSteps><dwd:TimeStep>2026-12-01T04:00:00.000Z</dwd:TimeStep></dwd:ForecastTimeSteps>
</dwd:ProductDefinition></kml:ExtendedData>
<kml:Placemark><kml:name>01001</kml:name><kml:ExtendedData>
<dwd:Forecast dwd:elementName="TTT"><dwd:value>280.0</dwd:value></dwd:Forecast>
</kml:ExtendedData></kml:Placemark></kml:Document></kml:kml>
"""
_RUN = "/MOSMIX_L_2026120103_01001.kmz"


def _read_run(url: str, tmp_path: Path) -> list[float]:
    reader = KMLReader(station_ids=["01001"], settings=Settings(cache_dir=tmp_path))
    reader.read(url)
    return reader.get_station_forecast("01001").get_column("ttt").to_list()


@pytest.mark.parametrize(
    "broken",
    [
        _zip("run.kml", _KML[:700]),  # truncated XML
        _zip("run.kml", b"<html><body>outage</body></html>"),
        _zip("run.kml", _KML.replace(b"280.0", b"n/a")),  # fails where the text becomes a number
        _zip("run.kml", _KML).replace(b"MOSMIX", b"MOSMIY"),  # a damaged member: its checksum is wrong
    ],
    ids=["truncated", "page", "value", "checksum"],
)
def test_a_broken_run_is_dropped_and_the_good_one_that_follows_is_read(
    server: ThreadingHTTPServer, tmp_path: Path, broken: bytes
) -> None:
    """A broken run is dropped and the good one that follows is read."""
    server.bodies[_RUN] = broken
    with pytest.raises(Exception):  # noqa: B017, PT011
        _read_run(_url(server, _RUN), tmp_path)
    server.bodies[_RUN] = _zip("run.kml", _KML)

    assert _read_run(_url(server, _RUN), tmp_path) == [280.0]
    assert server.hits[_RUN] == 2


@pytest.mark.parametrize("broken", [_zip("run.kml", _KML[:700]), b"no zip at all"], ids=["truncated", "no-zip"])
def test_a_run_that_stays_broken_is_asked_for_once_in_the_cooldown(
    server: ThreadingHTTPServer, tmp_path: Path, broken: bytes
) -> None:
    """A run that stays broken is asked for once in the cooldown."""
    server.bodies[_RUN] = broken
    for _ in range(5):
        with pytest.raises(Exception):  # noqa: B017, PT011
            _read_run(_url(server, _RUN), tmp_path)
    # the first copy and the one that replaced it: the zip that is none is asked for again at once, the rest at the
    # next request
    assert server.hits[_RUN] == 2

    _cooldown_over()
    for _ in range(5):
        with pytest.raises(Exception):  # noqa: B017, PT011
            _read_run(_url(server, _RUN), tmp_path)
    assert server.hits[_RUN] == 3


def _radar(settings: Settings) -> SimpleNamespace:
    return SimpleNamespace(
        settings=settings,
        _should_cache_download=DwdRadarValues._should_cache_download,  # noqa: SLF001
        _extract_radolan_data=DwdRadarValues._extract_radolan_data,  # noqa: SLF001
    )


def _radar_data(url: str, tmp_path: Path) -> list[bytes]:
    radar = _radar(Settings(cache_dir=tmp_path))
    return [result.data.getvalue() for result in DwdRadarValues._download_generic_data(radar, url)]  # noqa: SLF001


def _tar(name: str, content: bytes, mode: str = "w") -> bytes:
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode=mode) as archive:
        info = tarfile.TarInfo(name)
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    return body.getvalue()


@pytest.mark.parametrize(
    ("path", "broken", "good"),
    [
        ("/a_2612010000.bz2", bz2.compress(b"data")[:-8], bz2.compress(b"data")),
        ("/a_2612010000.gz", b"<html>outage</html>", gzip.compress(b"data")),
        ("/a_2612010000.tar", b"<html>outage</html>", _tar("b_2612010000", b"data")),
        # cut where the member ends, and with one of the two blocks that end an archive (GH-5248)
        ("/a_2612010000.tar", _tar("b_2612010000", b"data")[:1024], _tar("b_2612010000", b"data")),
        ("/a_2612010000.tar", _tar("b_2612010000", b"data")[:1536], _tar("b_2612010000", b"data")),
    ],
    ids=["bz2", "gz", "tar", "tar-cut-at-a-member", "tar-one-end-block"],
)
def test_radar_an_archive_that_does_not_unpack_is_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, path: str, broken: bytes, good: bytes
) -> None:
    """Radar an archive that does not unpack is dropped."""
    server.bodies[path] = broken
    with pytest.raises(Exception):  # noqa: B017, PT011
        _radar_data(_url(server, path), tmp_path)
    server.bodies[path] = good

    assert _radar_data(_url(server, path), tmp_path) == [b"data"]
    assert server.hits[path] == 2


@pytest.mark.parametrize("broken", [b"", b"\n<!DOCTYPE html>\n<html>outage</html>"], ids=["empty", "page"])
def test_radar_a_page_handed_to_the_caller_is_not_served_from_the_cache_again(
    server: ThreadingHTTPServer, tmp_path: Path, broken: bytes
) -> None:
    """Radar a page handed to the caller is not served from the cache again."""
    path = "/a_2612010000-buf"
    server.bodies[path] = broken
    assert _radar_data(_url(server, path), tmp_path) == [broken]
    server.bodies[path] = b"BUFR data"

    assert _radar_data(_url(server, path), tmp_path) == [b"BUFR data"]
    assert _radar_data(_url(server, path), tmp_path) == [b"BUFR data"]
    assert server.hits[path] == 2


def test_radolan_an_archive_that_does_not_unpack_is_dropped(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """Radolan an archive that does not unpack is dropped."""
    path = "/RW-2612.tar.gz"
    url = _url(server, path)
    radar = _radar(Settings(cache_dir=tmp_path))
    window = (dt.datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC")), dt.datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")))

    def read() -> list[bytes]:
        results = DwdRadarValues._download_radolan_data(radar, url, *window)  # noqa: SLF001
        return [result.data.getvalue() for result in results]

    server.bodies[path] = b"<html>outage</html>"
    with pytest.raises(gzip.BadGzipFile):
        read()
    server.bodies[path] = _tar("raa01-rw_10000-2612010050-dwd---bin", b"RW", "w:gz")

    assert read() == [b"RW"]
    assert server.hits[path] == 2


@pytest.mark.parametrize("broken", [b"", gzip.compress(b"")], ids=["empty", "empty-gzip"])
def test_radolan_an_empty_file_is_dropped(server: ThreadingHTTPServer, tmp_path: Path, broken: bytes) -> None:
    """An empty body unpacks without a failure, and would be held for twelve hours."""
    path = "/raa01-rw_10000-2612010050-dwd---bin.gz"
    url = _url(server, path)
    radar = _radar(Settings(cache_dir=tmp_path))
    window = (dt.datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC")), dt.datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")))

    def read() -> list[bytes]:
        results = DwdRadarValues._download_radolan_data(radar, url, *window)  # noqa: SLF001
        return [result.data.getvalue() for result in results]

    server.bodies[path] = broken
    assert read() == [b""]
    server.bodies[path] = gzip.compress(b"RW")

    assert read() == [b"RW"]
    assert server.hits[path] == 2


def test_a_second_reader_of_a_broken_run_reads_the_copy_that_replaced_it(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One whose drop the cooldown refuses reads again all the same: another thread has replaced the copy."""
    reader = KMLReader(station_ids=["01001"], settings=Settings(cache_dir=tmp_path))
    bodies = [io.BytesIO(b"no zip"), io.BytesIO(_zip("run.kml", _KML))]
    monkeypatch.setattr(KMLReader, "download", lambda _self, _url: bodies.pop(0))
    monkeypatch.setattr(KMLReader, "_drop", lambda _self, _url, _error: False)
    reader.read(_url(server, _RUN))

    assert reader.get_station_forecast("01001").get_column("ttt").to_list() == [280.0]


def test_an_archive_past_its_ceiling_is_dropped(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """An archive past its ceiling is dropped."""
    path = "/big.zip"

    def read() -> bytes:
        with dropping_unreadable_downloads():
            file = download_file(_url(server, path), tmp_path, CacheExpiry.FIVE_MINUTES)
            return open_zip(file, limit=10).cat_file("a")

    server.bodies[path] = _zip("a", b"x" * 100)
    with pytest.raises(DownloadError, match="unpacks to more than"):
        read()
    server.bodies[path] = _zip("a", b"x")

    assert read() == b"x"
    assert server.hits[path] == 2


def _redirect(monkeypatch: pytest.MonkeyPatch, module: object, url: str) -> None:
    """Let a module ask the local server for the one file it asks for."""
    download = module.download_file  # ty: ignore[unresolved-attribute]
    monkeypatch.setattr(module, "download_file", lambda **kwargs: download(**{**kwargs, "url": url}))


@pytest.mark.parametrize(
    ("module", "values"),
    [(pollen, pollen.DwdPollenValues), (uvi, uvi.DwdUviValues)],
    ids=["pollen", "uvi"],
)
def test_a_forecast_that_is_none_is_dropped(
    server: ThreadingHTTPServer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    values: type,
) -> None:
    """A forecast that is none is dropped."""
    _redirect(monkeypatch, module, _url(server, "/forecast.json"))
    stub = SimpleNamespace(
        _file=None, _sr=SimpleNamespace(request=SimpleNamespace(settings=Settings(cache_dir=tmp_path)))
    )
    server.bodies["/forecast.json"] = b"<html>outage</html>"

    # the file is asked for once, and once more for the copy that was dropped; then the copy is held
    for _ in range(4):
        with pytest.raises(DownloadError):
            values._read(stub)  # noqa: SLF001
    assert server.hits["/forecast.json"] == 2


def test_imgw_a_list_of_codes_that_names_no_station_is_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Imgw a list of codes that names no station is dropped."""
    monkeypatch.setattr(imgw, "_STATION_LIST_URL", _url(server, "/wykaz.csv"))
    settings = Settings(cache_dir=tmp_path)
    codes: Callable[[], object] = lambda: imgw._station_codes(settings)  # noqa: E731, SLF001
    server.bodies["/wykaz.csv"] = b"<html>outage</html>"
    with pytest.raises(MetaFileFormatError):
        codes()
    server.bodies["/wykaz.csv"] = b'"250240010","GDA","250"\r\n'

    codes()
    assert server.hits["/wykaz.csv"] == 2


def test_ghcnh_a_file_with_no_readable_date_is_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ghcnh a file with no readable date is dropped."""
    _redirect(monkeypatch, ghcn, _url(server, "/station.psv"))
    settings = Settings(cache_dir=tmp_path)
    stub = SimpleNamespace(_sr=SimpleNamespace(request=SimpleNamespace(settings=settings)))
    server.bodies["/station.psv"] = b"STATION|DATE\nA|garbled\n"
    dataset = ghcn.NoaaGhcnRequest.metadata["hourly"]["data"]

    for _ in range(4):
        with pytest.raises(DownloadError, match="no time of day"):
            ghcn.NoaaGhcnValues._collect_station_parameter_for_hourly(stub, "A", dataset)  # noqa: SLF001
    assert server.hits["/station.psv"] == 2


def test_geosphere_an_incomplete_response_is_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Geosphere an incomplete response is dropped."""
    _redirect(monkeypatch, geosphere, _url(server, "/values"))
    settings = Settings(cache_dir=tmp_path)
    stub = SimpleNamespace(
        _endpoint="https://example.invalid/{station_id}{parameter}{dataset}{start_date}{end_date}",
        _sr=SimpleNamespace(request=SimpleNamespace(settings=settings), settings=settings),
    )
    server.bodies["/values"] = b"<html>outage</html>"
    day = dt.datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC"))

    for _ in range(4):
        with pytest.raises(DownloadError, match="incomplete"):
            geosphere.GeosphereObservationValues._collect_window(  # noqa: SLF001
                stub, "1", SimpleNamespace(name_original="klima"), ["tl"], day, day
            )
    assert server.hits["/values"] == 2


def test_swsmos_a_run_that_stays_broken_is_asked_for_once_in_the_cooldown(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """Swsmos a run that stays broken is asked for once in the cooldown."""
    path = "/swsmos.csv.bz2"
    url = _url(server, path)
    settings = Settings(cache_dir=tmp_path)
    server.bodies[path] = b"no run"

    for _ in range(3):
        file = download_file(url, tmp_path, CacheExpiry.TWELVE_HOURS, settings.fsspec_client_kwargs)
        assert file.content.read() == b"no run"
        swsmos.DwdSwsmosValues._drop_run(url, CacheExpiry.TWELVE_HOURS, settings)  # noqa: SLF001
    assert server.hits[path] == 2


def test_radar_a_hdf5_file_that_does_not_open_is_not_served_from_the_cache_again(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Radar a hdf5 file that does not open is not served from the cache again."""
    pytest.importorskip("h5py")
    path = "/a_2612010000-hd5"
    url = _url(server, path)
    index = pl.DataFrame(
        {"filename": [url], "datetime": [dt.datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC"))]},
    )
    monkeypatch.setattr(radar_api, "create_fileindex_radar", lambda **_kwargs: index)
    server.bodies[path] = b"\x89HDF\r\n\x1a\ncut"
    values = DwdRadarValues(
        parameter="hx",
        fmt="hdf5",
        start=dt.datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC")),
        settings=Settings(cache_dir=tmp_path),
    )
    values.start = values.end = index.item(0, "datetime")

    for _ in range(4):
        assert [result.data.getvalue() for result in values.query()] == [server.bodies[path]]
    assert server.hits[path] == 2


@pytest.mark.parametrize(
    "broken",
    [
        bz2.compress(b"ID;YYYYMMDDHHmm;TL\n202612010700\nA006;garbled;1.0\n"),
        bz2.compress(b"Station;YYYYMMDDHHmm;TL\n202612010700\nA006;202612010800;1.0\n"),
    ],
    ids=["stamp", "column"],
)
def test_swsmos_a_run_with_a_bad_stamp_or_column_is_unreadable(broken: bytes) -> None:
    """A run that only a later station would fail on is told when it is read."""
    assert swsmos._read_run(broken, "https://example.invalid/run") is None  # noqa: SLF001


def test_swsmos_a_run_with_one_stray_stamp_is_still_read() -> None:
    """One row does not make the run of every station unreadable."""
    rows = b"A006;202612010800;1.0\nA007;202612010800;1.0\nB999;garbled;1.0\n"
    run = bz2.compress(b"ID;YYYYMMDDHHmm;TL\n202612010700\n" + rows)

    assert swsmos._read_run(run, "https://example.invalid/run") is not None  # noqa: SLF001


def test_readers_that_fail_on_the_same_run_together_all_read_the_good_one(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One drops the copy and the others wait for it to be gone before they read again."""
    url = _url(server, _RUN)
    server.bodies[_RUN] = b"no zip"
    KMLReader(station_ids=["01001"], settings=Settings(cache_dir=tmp_path)).download(url)
    server.bodies[_RUN] = _zip("run.kml", _KML)
    threads = 4
    together = threading.Barrier(threads)
    drop_cached_file = network.drop_cached_file
    drop = KMLReader._drop  # noqa: SLF001

    def slow_drop(*args: object, **kwargs: object) -> None:
        time.sleep(0.2)
        drop_cached_file(*args, **kwargs)

    def drop_together(reader: KMLReader, url: str, error: Exception) -> None:
        together.wait(timeout=10)
        drop(reader, url, error)

    monkeypatch.setattr(network, "drop_cached_file", slow_drop)
    monkeypatch.setattr(KMLReader, "_drop", drop_together)

    with ThreadPoolExecutor(threads) as pool:
        answers = list(pool.map(lambda _: _read_run(url, tmp_path), range(threads)))

    assert answers == [[280.0]] * threads


def test_a_reader_whose_drop_is_refused_forgets_its_parsed_run(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """Else it would fail on for as long as it lives, though the copy has been replaced."""
    url = _url(server, _RUN)
    server.bodies[_RUN] = _zip("run.kml", _KML.replace(b"280.0", b"n/a"))
    readers = [KMLReader(station_ids=["01001"], settings=Settings(cache_dir=tmp_path)) for _ in range(2)]
    for reader in readers:
        reader.read(url)
    server.bodies[_RUN] = _zip("run.kml", _KML)
    with pytest.raises(ValueError, match="n/a"):
        readers[0].get_station_forecast("01001")
    readers[0].read(url)
    with pytest.raises(ValueError, match="n/a"):
        readers[1].get_station_forecast("01001")
    readers[1].read(url)

    assert readers[1].get_station_forecast("01001").get_column("ttt").to_list() == [280.0]
    assert server.hits[_RUN] == 2


def test_a_run_with_a_step_that_is_no_time_is_dropped(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The callers make times of the steps, so the reader refuses one that is none."""
    server.bodies[_RUN] = _zip("run.kml", _KML.replace(b"2026-12-01T04:00:00.000Z", b"garbled"))
    with pytest.raises(ValueError, match="garbled"):
        _read_run(_url(server, _RUN), tmp_path)
    server.bodies[_RUN] = _zip("run.kml", _KML)

    assert _read_run(_url(server, _RUN), tmp_path) == [280.0]
    assert server.hits[_RUN] == 2


def test_a_reader_that_is_used_again_does_not_keep_the_dropped_run(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A value that fails after the run was parsed forgets the parsed run with the copy."""
    server.bodies[_RUN] = _zip("run.kml", _KML.replace(b"280.0", b"n/a"))
    reader = KMLReader(station_ids=["01001"], settings=Settings(cache_dir=tmp_path))
    reader.read(_url(server, _RUN))
    with pytest.raises(ValueError, match="n/a"):
        reader.get_station_forecast("01001")
    server.bodies[_RUN] = _zip("run.kml", _KML)
    reader.read(_url(server, _RUN))

    assert reader.get_station_forecast("01001").get_column("ttt").to_list() == [280.0]
    assert server.hits[_RUN] == 2


# --- the cooldown is the drop's own (GH-5248) -----------------------------------------------------------------------


def _fetch(url: str, cache: Path) -> bytes:
    file = download_file(url, cache_dir=cache, ttl=CacheExpiry.TWELVE_HOURS)
    file.raise_if_exception()
    return file.content.read()  # ty: ignore[unresolved-attribute]


def test_every_caller_of_a_drop_is_held_to_the_cooldown(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A provider that goes on sending a bad body is asked for it once more in the cooldown, not by every call."""
    server.bodies["/table"] = b"page"
    url = _url(server, "/table")

    def _read_and_drop() -> bool:
        _fetch(url, tmp_path)
        return network.drop_cached_file(url, tmp_path, CacheExpiry.TWELVE_HOURS)

    assert [_read_and_drop() for _ in range(4)] == [True, False, False, False]
    assert server.hits["/table"] == 2
    _cooldown_over()
    assert [_read_and_drop() for _ in range(3)] == [True, False, False]
    assert server.hits["/table"] == 3


def test_a_failure_the_provider_reports_is_dropped_every_time(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """`cooldown=False`: such an answer is kept no more than a failed status is."""
    server.bodies["/envelope"] = b"estado 429"
    url = _url(server, "/envelope")

    for _ in range(3):
        _fetch(url, tmp_path)
        assert network.drop_cached_file(url, tmp_path, CacheExpiry.TWELVE_HOURS, cooldown=False)

    assert server.hits["/envelope"] == 3


@pytest.mark.parametrize("options", [{"cache_disable": True}, {"ttl": CacheExpiry.NO_CACHE}], ids=["off", "no-cache"])
def test_a_drop_where_nothing_is_cached_holds_nothing_back(tmp_path: Path, options: dict) -> None:
    """Nothing was held, so nothing is remembered of it."""
    arguments = {"ttl": CacheExpiry.TWELVE_HOURS, **options}

    assert not network.drop_cached_file("http://127.0.0.1:9/x", tmp_path, **arguments)
    assert network._unreadable_dropped == {}  # noqa: SLF001


@pytest.mark.parametrize(
    ("body", "downloads"),
    # a page is no word of AEMET's, and is held like any other; its own report of a failure is not
    [
        (b"<html>maintenance</html>", 2),
        (b'{"estado": 200}', 2),
        (b"{}", 2),
        (b'{"estado": 429, "descripcion": "wait"}', 5),
    ],
    ids=["page", "no-link", "no-estado", "rate-limit"],
)
def test_an_aemet_envelope_that_is_merely_no_good_is_held_to_the_cooldown(
    server: ThreadingHTTPServer, tmp_path: Path, body: bytes, downloads: int
) -> None:
    """A maintenance page or an envelope without a link is not downloaded by every request (GH-5248)."""
    server.bodies["/envelope"] = body
    settings = Settings(cache_dir=tmp_path, auth={"aemet": "key"})

    for _ in range(5):
        assert isinstance(aemet._fetch_datos(_url(server, "/envelope"), settings, CacheExpiry.TWELVE_HOURS), Exception)  # noqa: SLF001

    assert server.hits["/envelope"] == downloads


@pytest.mark.parametrize(
    ("body", "downloads"),
    [(b"<html>maintenance</html>", 2), (b'{"estado": 200}', 2), (b'{"estado": 429, "descripcion": "wait"}', 5)],
    ids=["page", "envelope", "rate-limit"],
)
def test_an_aemet_datos_body_is_held_unless_it_is_a_report(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: bytes, downloads: int
) -> None:
    """AEMET's own report in place of the data is dropped every time; a page is held to the cooldown (GH-5248)."""
    server.bodies["/datos"] = body
    server.bodies["/envelope"] = json.dumps({"estado": 200, "datos": _url(server, "/datos")}).encode()
    monkeypatch.setattr(aemet, "fetchable_link", lambda link, _base: link)
    settings = Settings(cache_dir=tmp_path, auth={"aemet": "key"})

    for _ in range(5):
        assert isinstance(aemet._fetch_datos(_url(server, "/envelope"), settings, CacheExpiry.TWELVE_HOURS), Exception)  # noqa: SLF001

    assert server.hits["/datos"] == downloads
