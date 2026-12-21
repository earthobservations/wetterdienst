# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The ceiling of a download as a setting (GH-4903)."""

from __future__ import annotations

import gzip
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.settings import Settings
from wetterdienst.util import limits, network
from wetterdienst.util.network import (
    DownloadRefusedError,
    cached_copy_is_held,
    download_file,
    list_remote_directory_fsspec,
    list_remote_files_fsspec,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

SMALL = b"0123456789" * 50  # 500 bytes
LARGE = b"0123456789" * 200  # 2000 bytes


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/bomb.csv":
            # a few dozen bytes on the wire that are a few megabytes once the client has undone the encoding
            body, headers = gzip.compress(b"0" * 5_000_000), {"Content-Encoding": "gzip"}
        elif self.path == "/small.csv":
            body, headers = SMALL, {}
        elif self.path == "/large.csv":
            body, headers = LARGE, {}
        elif self.path == "/bomb-dir/":
            body, headers = (
                gzip.compress(b"<html><a href='x'>x</a>" + b" " * 5_000_000),
                {"Content-Encoding": "gzip", "Content-Type": "text/html"},
            )
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()


@pytest.fixture
def server() -> Iterator[str]:
    """Serve on a local port, and give the address."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture(autouse=True)
def _no_registered_limits() -> Iterator[None]:
    limits.forget()
    yield
    limits.forget()


def _download(url: str, settings: Settings, ttl: CacheExpiry = CacheExpiry.FIVE_MINUTES) -> network.File:
    return download_file(
        url,
        settings.cache_dir,
        ttl,
        settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
        attempts=1,
    )


def _files_under(directory: Path) -> list[Path]:
    """Give the files of a cache directory but the ones every directory has: its metadata, marker and lock."""
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.name not in {"cache", ".last-used"} and path.suffix != ".lock"
    )


@pytest.mark.parametrize("listing", [list_remote_files_fsspec, list_remote_directory_fsspec])
def test_a_page_that_inflates_past_the_ceiling_is_a_download_error(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: object
) -> None:
    """The page of a directory is read by fsspec, not `download_file`: 5 MB of text on 5 kB of wire, a 502 at 1 MB."""
    monkeypatch.setattr(network, "MAX_DOWNLOAD_BYTES", 1_000_000)
    settings = Settings(cache_dir=tmp_path)
    with pytest.raises(DownloadError, match="is larger than the") as raised:
        listing(f"{server}/bomb-dir/", settings, CacheExpiry.NO_CACHE)  # ty: ignore[call-non-callable]
    assert isinstance(raised.value.__cause__, DownloadRefusedError)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (268435456, 268435456),
        ("268435456", 268435456),
        ("256MiB", 256 * 1024**2),
        ("256 mib", 256 * 1024**2),
        ("1.5GB", 1_500_000_000),
        ("2 GiB", 2 * 1024**3),
        ("10k", 10_000),
    ],
)
def test_a_size_is_read_as_it_is_written(text: object, expected: int) -> None:
    """`WD_MAX_DOWNLOAD_BYTES=512MiB` is what an operator writes, not `536870912`."""
    assert Settings(max_download_bytes=text).max_download_bytes == expected  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize("text", ["fast", "12 parsecs", "-5", "", "1e3"])
def test_a_size_that_is_none_is_refused(text: str) -> None:
    """Refused where the settings are built, not where a download meets it."""
    with pytest.raises(ValueError, match="max_download_bytes"):
        Settings(max_download_bytes=text)  # ty: ignore[invalid-argument-type]


def test_a_ceiling_of_nothing_is_refused() -> None:
    """0 would refuse every body; there is no switching the ceiling off."""
    with pytest.raises(ValueError, match="max_download_bytes"):
        Settings(max_download_bytes=0)


def test_the_environment_sets_the_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    """The name of an operator: `WD_MAX_DOWNLOAD_BYTES`."""
    monkeypatch.setenv("WD_MAX_DOWNLOAD_BYTES", "64MiB")
    assert Settings().max_download_bytes == 64 * 1024**2


def test_the_default_is_a_ceiling_of_256_mib() -> None:
    """What a library user gets."""
    assert Settings().max_download_bytes == 256 * 1024**2


def test_a_body_past_the_ceiling_of_the_setting_is_a_download_error(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The error is the provider's (a `DownloadError`, a 502), and nothing of the body stays in the cache."""
    monkeypatch.setattr(network, "MAX_DOWNLOAD_BYTES", 10_000_000)
    settings = Settings(cache_dir=tmp_path, max_download_bytes=1000)
    file = _download(f"{server}/large.csv", settings)
    assert isinstance(file.content, DownloadRefusedError)
    with pytest.raises(DownloadError, match=r"larger than the 0\.0009537 MB a download is held to"):
        file.raise_if_exception()
    assert _files_under(tmp_path) == []
    # the body inside it is taken
    assert _download(f"{server}/small.csv", settings).nbytes == len(SMALL)


def test_a_body_that_inflates_is_cut_at_the_ceiling_and_not_cached(server: str, tmp_path: Path) -> None:
    """5 MB of zeros that cost 5 kB on the wire: refused at 1 MB, cached or not, with no file left."""
    settings = Settings(cache_dir=tmp_path, max_download_bytes=1_000_000)
    for ttl in (CacheExpiry.FIVE_MINUTES, CacheExpiry.NO_CACHE):
        file = _download(f"{server}/bomb.csv", settings, ttl)
        assert isinstance(file.content, DownloadRefusedError), ttl
    assert _files_under(tmp_path) == []
    assert not cached_copy_is_held(f"{server}/bomb.csv", tmp_path, CacheExpiry.FIVE_MINUTES)


def test_a_settings_built_beside_takes_the_ceiling_back_no_more(server: str, tmp_path: Path) -> None:
    """The library builds a `Settings()` of its own to read the cache directory, which resets nothing that was given."""
    settings = Settings(cache_dir=tmp_path, max_download_bytes=1000)
    Settings(cache_dir=tmp_path)
    assert isinstance(_download(f"{server}/large.csv", settings).content, DownloadRefusedError)
    # another that is given one wins, for the directory it names
    Settings(cache_dir=tmp_path, max_download_bytes=5000)
    assert _download(f"{server}/large.csv", settings).nbytes == len(LARGE)


def test_the_environment_fills_a_directory_that_has_no_ceiling(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ceiling an operator sets by `WD_MAX_DOWNLOAD_BYTES` holds for the settings that name nothing else."""
    monkeypatch.setenv("WD_MAX_DOWNLOAD_BYTES", "1000")
    settings = Settings(cache_dir=tmp_path)
    assert isinstance(_download(f"{server}/large.csv", settings).content, DownloadRefusedError)


def test_assigning_the_ceiling_or_the_directory_moves_it(server: str, tmp_path: Path) -> None:
    """`settings.max_download_bytes = ...` and `settings.cache_dir = ...` are as good as the constructor."""
    settings = Settings(cache_dir=tmp_path / "a", max_download_bytes=1000)
    settings.max_download_bytes = 5000
    assert _download(f"{server}/large.csv", settings).nbytes == len(LARGE)
    settings.max_download_bytes = 1000
    settings.cache_dir = tmp_path / "b"
    assert isinstance(_download(f"{server}/large.csv", settings).content, DownloadRefusedError)


def test_a_size_too_large_for_a_float_is_no_overflow_error() -> None:
    """`9` four hundred times is read as the number it is, and not an `OverflowError` out of the constructor."""
    assert Settings(max_download_bytes="9" * 400).max_download_bytes == int("9" * 400)  # ty: ignore[invalid-argument-type]


def test_the_answer_of_a_post_is_held_to_the_ceiling(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A token endpoint that answers 5 MB of text on 5 kB of wire is refused, not read."""
    monkeypatch.setattr(network, "MAX_DOWNLOAD_BYTES", 1_000_000)
    file = network.post_file(f"{server}/bomb-dir/")
    assert isinstance(file.content, DownloadRefusedError)


def test_the_ceiling_of_a_directory_is_not_that_of_another(server: str, tmp_path: Path) -> None:
    """A limit belongs to the cache directory of the `Settings` that was given it."""
    Settings(cache_dir=tmp_path / "strict", max_download_bytes=1000)
    other = Settings(cache_dir=tmp_path / "other")
    assert _download(f"{server}/large.csv", other).nbytes == len(LARGE)


def test_a_given_ceiling_is_not_moved_by_the_setting(server: str, tmp_path: Path) -> None:
    """`max_bytes` is the ceiling of that download, the setting or not."""
    settings = Settings(cache_dir=tmp_path, max_download_bytes=1_000_000)
    refused = download_file(f"{server}/small.csv", tmp_path, CacheExpiry.NO_CACHE, max_bytes=100, attempts=1)
    assert isinstance(refused.content, DownloadRefusedError)
    assert _download(f"{server}/small.csv", settings).nbytes == len(SMALL)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        # the files that are larger than the default and no mistake
        (
            "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_USW00094728_por.psv",
            3 * 1024**3,
        ),
        (
            "https://opendata.dwd.de/climate_environment/CDC/grids_germany/5_minutes/radolan/reproc/2017_002/bin/2020/YW2017.002_202002.tar",
            2 * 1024**3,
        ),
        (
            "https://opendata.dwd.de/climate_environment/CDC/grids_germany/daily/radolan/historical/bin/2020/SF202002.tar.gz",
            2 * 1024**3,
        ),
        (
            "https://environment.data.gov.uk/hydrology/id/measures/abc-flow-i-900-m3s-qualified/readings.json",
            1024**3,
        ),
        ("https://opendata.meteo.be/service/aws/wfs?service=WFS&request=GetFeature", 320 * 1024**2),
        # the host is the host whatever its case and a trailing dot
        (
            "https://WWW.NCEI.NOAA.GOV./oa/global-historical-climatology-network/hourly/access/by-station/x.psv",
            3 * 1024**3,
        ),
        # and what is not
        ("https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00094728.csv.gz", 1000),
        (
            "https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/x.zip",
            1000,
        ),
        (
            "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/x.zip",
            1000,
        ),
        # a host that only starts like one of them
        (
            "https://www.ncei.noaa.gov.example.org/oa/global-historical-climatology-network/hourly/access/by-station/x",
            1000,
        ),
        ("https://evil.example/climate_environment/CDC/grids_germany/daily/radolan/x", 1000),
        ("not a url", 1000),
    ],
)
def test_the_files_that_are_larger_than_the_default_have_a_ceiling_of_their_own(url: str, expected: int) -> None:
    """A setting that is lowered does not make the record of a station unreadable."""
    assert limits.download_ceiling(url, "/cache", 1000) == expected


def test_a_setting_larger_than_the_ceiling_of_a_file_wins() -> None:
    """The table is a floor, not a cap: an operator who has the room may raise everything."""
    limits.register("/cache", max_download_bytes=8 * 1024**3)
    url = "https://opendata.dwd.de/climate_environment/CDC/grids_germany/daily/radolan/historical/bin/2020/SF202002.tar.gz"
    assert limits.download_ceiling(url, "/cache", 1000) == 8 * 1024**3


@pytest.mark.parametrize(
    ("station", "size"), [("USW00094728", 367e6), ("USW00013802", 1_443_423_749), ("USW00012911", 1_428_974_758)]
)
def test_the_ceiling_of_a_noaa_hourly_record_holds_the_largest_measured(station: str, size: float) -> None:
    """The records HEAD requests found (2026-12-21): New York, and the two largest of the 150 with most reports."""
    url = f"https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_{station}_por.psv"
    assert size * 2 <= limits.download_ceiling(url, "/cache")


def test_the_default_ceiling_is_above_every_file_but_the_listed_ones() -> None:
    """What 256 MiB must hold: the largest files measured that are in no table (the figures of the PR)."""
    measured = {
        "dwd/phenology historical": 160e6,
        "meteofrance 6-minute file of 974": 148e6,
        "noaa ghcnh inventory": 93.4e6,
        "dwd mosmix-l run": 83e6,
        "noaa ghcnd inventory": 36.4e6,
    }
    assert all(size < limits.DEFAULT_MAX_DOWNLOAD_BYTES for size in measured.values())
    assert max(measured.values()) * 1.5 < limits.DEFAULT_MAX_DOWNLOAD_BYTES


def test_a_capped_response_can_be_read_twice(server: str) -> None:
    """`read()` gives the body again, as aiohttp's does, and not an empty one."""
    import asyncio  # noqa: PLC0415

    import aiohttp  # noqa: PLC0415

    async def read_twice() -> tuple[bytes, bytes]:
        async with (
            aiohttp.ClientSession(response_class=network._CappedResponse) as session,  # noqa: SLF001
            session.get(f"{server}/small.csv") as response,
        ):
            return await response.read(), await response.read()

    first, second = asyncio.run(read_twice())
    assert first == second == SMALL
