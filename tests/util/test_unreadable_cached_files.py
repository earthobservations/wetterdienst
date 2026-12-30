# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
# ruff: noqa: PT012
"""A file of the cache that no reader can parse is dropped, and no other (GH-4957).

The server here answers an outage page with a 200 for the names it is told are broken, and counts what it is asked for,
so a test says whether the next request goes to the provider. The cache is real (a directory in `tmp_path`); the
reader is polars on the body, or a parser that raises.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl
import pytest
from aiohttp import ClientConnectionError, ClientResponseError

from wetterdienst.exceptions import (
    DownloadError,
    InvalidParameterError,
    MetaFileFormatError,
    MetaFileNotFoundError,
    MissingDependencyError,
    NoInternetError,
    ProductFileNotFoundError,
    ProviderRateLimitError,
    StationListingIncompleteError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.history import History
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.model.schema import STATIONS_SCHEMA
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationHistory, DwdObservationValues
from wetterdienst.settings import Settings
from wetterdienst.util import cache_eviction, limits, network
from wetterdienst.util.network import (
    DownloadRefusedError,
    File,
    NetworkFilesystemManager,
    RemoteFileNotFoundError,
    cached_copy_is_held,
    download_file,
    download_files,
    drop_unreadable_download,
    dropping_unreadable_downloads,
    list_remote_directory_fsspec,
    naming_unreadable_download,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

GOOD = b"a;b\n1;2\n3;4\n"
# several lines, so that a data row fails to parse with every polars (a single one is taken as a header by polars 1)
OUTAGE = b"<html>\n<body>\nService temporarily unavailable\n</body>\n</html>\n"
SCHEMA = {"a": pl.Int64, "b": pl.Int64}
FIVE = CacheExpiry.FIVE_MINUTES


class _Source(BaseHTTPRequestHandler):
    """Serve a table for every name, the outage page for the names in `server.broken`, and count the requests."""

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.server.hits[self.path] += 1  # ty: ignore[unresolved-attribute]
        broken = self.path in self.server.broken  # ty: ignore[unresolved-attribute]
        if self.path.startswith("/unannounced"):
            body = gzip.compress(GOOD)
        elif self.path.startswith("/missing"):
            self.send_error(404)
            return
        elif self.path.startswith("/ragged"):
            body = b"a;b\n1;2;3;4\n5;6\n"
        elif self.path.startswith("/cut"):
            packed = gzip.compress(GOOD)
            body = packed[:-12] if broken else packed
        else:
            body = OUTAGE if broken else GOOD
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server() -> Iterator[ThreadingHTTPServer]:
    """Serve on a local port; `server.hits` counts the requests by path and `server.broken` names the outage pages."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Source)
    httpd.hits = Counter()  # ty: ignore[unresolved-attribute]
    httpd.broken = set()  # ty: ignore[unresolved-attribute]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture(autouse=True)
def _fresh_state() -> Iterator[None]:
    """Let each test meet a process that has dropped nothing and has no limit registered."""
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()
    cache_eviction.forget()
    yield
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()
    cache_eviction.forget()


def _url(server: ThreadingHTTPServer, name: str) -> str:
    return f"http://127.0.0.1:{server.server_port}/{name}"


def _fetch(url: str, settings: Settings, ttl: CacheExpiry = FIVE) -> File:
    file = download_file(
        url,
        settings.cache_dir,
        ttl,
        settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
        attempts=1,
    )
    file.raise_if_exception()
    return file


def _table(file: File) -> pl.DataFrame:
    """Parse a body as a reader of a provider does, which takes its bytes."""
    return pl.read_csv(file.content, separator=";", schema=SCHEMA)


def _held(url: str, tmp_path: Path, ttl: CacheExpiry = FIVE) -> bool:
    return cached_copy_is_held(url, tmp_path, ttl)


class _UnreadableError(Exception):
    """What a parser raises for a file it cannot read."""


# the file whose bytes the reader took is dropped, and the next request asks the provider again


def test_an_outage_page_the_provider_answered_with_a_200_is_dropped_and_fetched_again(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The first read fails on the page it has just fetched; the next one gets the table once the outage is over."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "outage.csv")
    server.broken.add("/outage.csv")  # ty: ignore[unresolved-attribute]
    with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
        _table(_fetch(url, settings))
    assert not _held(url, tmp_path)
    server.broken.clear()  # ty: ignore[unresolved-attribute]
    with dropping_unreadable_downloads():
        assert _table(_fetch(url, settings)).height == 2
    assert server.hits["/outage.csv"] == 2  # ty: ignore[unresolved-attribute]


def test_a_copy_that_was_cached_unread_is_dropped_when_a_read_fails_on_it(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A copy a reader outside any read (a fetch ahead) cached: the read that is served it fails, and drops it."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "outage.csv")
    server.broken.add("/outage.csv")  # ty: ignore[unresolved-attribute]
    _fetch(url, settings)
    assert _held(url, tmp_path)
    with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
        file = _fetch(url, settings)
        assert file.from_cache
        _table(file)
    assert not _held(url, tmp_path)


def test_a_body_that_was_cut_is_dropped(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """An archive that stops before its end cannot be unpacked: dropped as the page is."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "cut.csv.gz")
    server.broken.add("/cut.csv.gz")  # ty: ignore[unresolved-attribute]
    with pytest.raises(EOFError), dropping_unreadable_downloads():
        gzip.GzipFile(fileobj=_fetch(url, settings).content).read()
    assert not _held(url, tmp_path)


@pytest.mark.parametrize(
    "error",
    [
        _UnreadableError("not a table"),
        ValueError("x"),
        KeyError("x"),
        gzip.BadGzipFile("x"),
        EOFError("x"),
        RuntimeError("x"),
        # a zip with no product file, a member the archive does not hold: the error names a missing file, and the body
        # that was handed out is no good
        ProductFileNotFoundError("the zip holds no produkt file"),
        FileNotFoundError("no such member"),
        # the file of a provider that is no longer the one its reader knows
        MetaFileFormatError("the layout has changed"),
    ],
)
def test_a_file_is_dropped_whichever_error_the_parser_raises(
    server: ThreadingHTTPServer, tmp_path: Path, error: Exception
) -> None:
    """The error does not say it is the file's, and the file whose bytes were taken is: it goes."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, f"x-{type(error).__name__}.csv")
    with pytest.raises(type(error)), dropping_unreadable_downloads():
        _table(_fetch(url, settings))
        raise error
    assert not _held(url, tmp_path)


def _with_cause(error: Exception, cause: BaseException) -> Exception:
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    "error",
    [
        # a failed transfer of another file, a refused request, an outage told in a 200 (AEMET): none is this copy's
        _with_cause(DownloadError("https://x.example/a", "502"), ClientResponseError(None, (), status=502)),  # ty: ignore[invalid-argument-type]
        _with_cause(DownloadError("https://x.example/a", "timed out"), TimeoutError()),
        DownloadError("https://x.example/a", "refused"),
        ProviderRateLimitError("https://x.example/a", "429"),
        ConnectionResetError("reset"),
        MissingDependencyError("needs an extra"),
        NoInternetError("No internet connection"),
        StationListingIncompleteError("01048", {"dir": "cut"}),
        MetaFileNotFoundError("no meta file"),
        InvalidParameterError("no such parameter"),
        PermissionError("no"),
        ClientConnectionError("closed"),
        TimeoutError(),
        OSError(28, "No space left on device"),
        MemoryError(),
        RecursionError(),
    ],
)
def test_a_failure_that_is_not_the_files_drops_nothing(
    server: ThreadingHTTPServer, tmp_path: Path, error: Exception
) -> None:
    """The provider did not answer, the request was wrong, the machine failed: the file is as good as it was."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with pytest.raises(type(error)), dropping_unreadable_downloads():
        _table(_fetch(url, settings))
        raise error
    assert _held(url, tmp_path)


def test_a_failure_before_any_file_was_read_drops_nothing(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The bytes of no file were taken, so no file is named: a file that was fetched and not looked at stays."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        file = _fetch(url, settings)
        assert file.nbytes == len(GOOD)
        assert not file.is_empty
        file.content.seek(0)  # ty: ignore[unresolved-attribute]
        file.content.tell()  # ty: ignore[unresolved-attribute]
        raise _UnreadableError
    assert _held(url, tmp_path)


def test_a_read_that_succeeds_drops_nothing(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A read that ends well leaves every file where it is, and the cooldown unused."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with dropping_unreadable_downloads():
        assert _table(_fetch(url, settings)).height == 2
    assert _held(url, tmp_path)
    assert network._unreadable_dropped == {}  # noqa: SLF001


# a good copy is never dropped because another file failed


def _read_in_order(urls: list[str], settings: Settings, ttls: dict[str, CacheExpiry], *, fail_on: str) -> None:
    """Fetch every file first, as a pool does, then parse them one after the other and fail on one."""
    with dropping_unreadable_downloads():
        files = {url: _fetch(url, settings, ttls.get(url, FIVE)) for url in urls}
        for url, file in files.items():
            file.content.read()  # ty: ignore[unresolved-attribute]
            if url == fail_on:
                raise _UnreadableError


@pytest.mark.parametrize("position", [0, 1, 3])
def test_only_the_file_that_failed_is_dropped_whatever_its_place(
    server: ThreadingHTTPServer, tmp_path: Path, position: int
) -> None:
    """Four files were fetched before the first was read: the one that failed goes, and no other."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, f"file-{number}.csv") for number in range(4)]
    with pytest.raises(_UnreadableError):
        _read_in_order(urls, settings, {}, fail_on=urls[position])
    assert [_held(url, tmp_path) for url in urls] == [number != position for number in range(4)]


def test_the_files_of_a_pool_are_named_by_what_was_parsed_and_not_by_what_arrived_last(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """`download_files` fetches in threads in no order a reader can rely on: the file that failed is the file read."""
    settings = Settings(cache_dir=tmp_path)
    names = [f"pool-{number}.csv" for number in range(12)]
    urls = [_url(server, name) for name in names]
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        files = download_files(urls, tmp_path, FIVE, settings.fsspec_client_kwargs, cache_disable=False)
        assert all(file.status == 200 for file in files)
        for number, file in enumerate(files):
            file.content.read()  # ty: ignore[unresolved-attribute]
            if number == 5:
                raise _UnreadableError
    assert [_held(url, tmp_path) for url in urls] == [number != 5 for number in range(12)]


def test_a_file_kept_for_good_is_dropped_only_if_it_is_the_one_that_failed(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """Ten years of daily files with one bad day do not fetch the other 3,649 again.

    A file kept for good is not judged by the order of the others: the first of three fails, with a short-lived file
    fetched after it.
    """
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, f"for-good-{number}.csv") for number in range(3)] + [_url(server, "short.csv")]
    ttls = dict.fromkeys(urls[:3], CacheExpiry.INFINITE)
    with pytest.raises(_UnreadableError):
        _read_in_order(urls, settings, ttls, fail_on=urls[0])
    assert not cached_copy_is_held(urls[0], tmp_path, CacheExpiry.INFINITE)
    assert cached_copy_is_held(urls[1], tmp_path, CacheExpiry.INFINITE)
    assert cached_copy_is_held(urls[2], tmp_path, CacheExpiry.INFINITE)
    assert _held(urls[3], tmp_path)


def test_a_polars_failure_of_a_read_of_several_files_names_none(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A plan built by `scan_csv` takes the bytes of each file at once and fails when it is collected, at the end.

    `dwd/observation` unpacks every archive of a station and collects after that: the file taken last is then not the
    file that failed, and no copy is dropped (a miss, and never a good file for a bad one).
    """
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, "ragged-1.csv"), _url(server, "ok-2.csv"), _url(server, "ok-3.csv")]
    with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
        plans = [pl.scan_csv(_fetch(url, settings).content, separator=";", infer_schema=False) for url in urls]
        pl.concat(plans).collect()
    assert all(_held(url, tmp_path) for url in urls)
    assert network._unreadable_dropped == {}  # noqa: SLF001


def test_a_failure_that_is_not_polars_names_the_last_of_several_files(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The exception to the rule above is polars only: a bad archive of three is still the one that was being read."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, f"ok-{number}.csv") for number in range(3)]
    with pytest.raises(gzip.BadGzipFile), dropping_unreadable_downloads():
        for url in urls:
            _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
        raise gzip.BadGzipFile
    assert [_held(url, tmp_path) for url in urls] == [True, True, False]


def test_an_eager_polars_read_of_one_of_several_files_names_that_file(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """`pl.read_csv(body)` takes the bytes and fails in one call, as `chmi` reads its months: the last taken failed."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, "ok-1.csv"), _url(server, "ragged-2.csv"), _url(server, "ok-3.csv")]
    _fetch(urls[2], settings)  # warm: the read stops at the file that fails, and the one after it stays
    with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
        for url in urls:
            pl.read_csv(_fetch(url, settings).content, separator=";", infer_schema=False)
    assert [_held(url, tmp_path) for url in urls] == [True, False, True]


def test_a_later_step_of_one_body_names_it_where_the_parse_says_so(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A column that is not there fails after `read_csv`; `naming_unreadable_download` says which file it is of."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, "ok-1.csv"), _url(server, "ok-2.csv")]
    with pytest.raises(pl.exceptions.ColumnNotFoundError), dropping_unreadable_downloads():
        for number, url in enumerate(urls):
            with naming_unreadable_download():
                df = pl.read_csv(_fetch(url, settings).content, separator=";")
                df.select("a" if number == 0 else "no-such-column")
    assert [_held(url, tmp_path) for url in urls] == [True, False]
    assert len(network._unreadable_dropped) == 1  # noqa: SLF001


def test_a_polars_function_that_raises_names_none_of_several_files(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The error of a function that a plan calls (`map_batches`) is no polars class, but came up through polars."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, "ok-1.csv"), _url(server, "ok-2.csv")]

    def fail(frame: pl.DataFrame) -> pl.DataFrame:
        raise ValueError(str(frame.height))

    with pytest.raises(ValueError, match="4"), dropping_unreadable_downloads():
        plans = [pl.scan_csv(_fetch(url, settings).content, separator=";", infer_schema=False) for url in urls]
        pl.concat(plans).map_batches(fail).collect()
    assert all(_held(url, tmp_path) for url in urls)


def test_a_404_of_a_listing_is_no_failure_of_the_file_read_before_it(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A directory that is not there raises a `FileNotFoundError` too, which is no member missing from an archive."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with pytest.raises(FileNotFoundError) as raised, dropping_unreadable_downloads():
        _table(_fetch(url, settings))
        list_remote_directory_fsspec(_url(server, "missing/"), settings, CacheExpiry.FIVE_MINUTES)
    assert isinstance(raised.value, RemoteFileNotFoundError)
    assert _held(url, tmp_path)


def test_a_reader_that_catches_a_failure_of_the_machine_drops_nothing(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """`drop_unreadable_download` asks what `dropping_unreadable_downloads` asks of a failure, when no file is named."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with dropping_unreadable_downloads():
        _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
        drop_unreadable_download(MemoryError())
    assert _held(url, tmp_path)


def test_a_read_of_many_files_fetches_one_again(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """Eight years of five elements of a sub-daily station are about 480 files: one bad file is one refetch."""
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, f"month-{number:03d}.csv") for number in range(120)]
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        for number, url in enumerate(urls):
            _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
            if number == 77:
                raise _UnreadableError
    assert [_held(url, tmp_path) for url in urls[:78]] == [number != 77 for number in range(78)]
    # and the files after the one that failed were never fetched
    assert sum(server.hits.values()) == 78  # ty: ignore[unresolved-attribute]


def test_a_file_fetched_without_the_cache_is_not_named(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A body that no cache holds, read after a copy was, is the file that failed: and there is nothing to drop."""
    settings = Settings(cache_dir=tmp_path)
    held = _url(server, "held.csv")
    uncached = _url(server, "uncached.csv")
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        _fetch(held, settings).content.read()  # ty: ignore[unresolved-attribute]
        _fetch(uncached, settings, CacheExpiry.NO_CACHE).content.read()  # ty: ignore[unresolved-attribute]
        raise _UnreadableError
    assert _held(held, tmp_path)


# a bad file is not fetched in a loop


def _read_failing(url: str, settings: Settings) -> None:
    with dropping_unreadable_downloads():
        _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
        raise _UnreadableError


def test_a_file_that_is_dropped_twice_in_a_row_is_kept_the_second_time(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A reader with a bug on a good file fails on every copy: the provider is asked once, not by every request."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "bug.csv")
    with pytest.raises(_UnreadableError):
        _read_failing(url, settings)
    assert not _held(url, tmp_path)
    # the next request fetches it again and fails on it again: kept
    with pytest.raises(_UnreadableError):
        _read_failing(url, settings)
    assert _held(url, tmp_path)
    # and every later one is served from the cache, at no cost to the provider
    for _ in range(3):
        with pytest.raises(_UnreadableError):
            _read_failing(url, settings)
    assert server.hits["/bug.csv"] == 2  # ty: ignore[unresolved-attribute]


def test_a_file_is_dropped_again_once_the_cooldown_is_over(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copy that went bad in the meantime is not kept for ever by having been dropped once."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "bug.csv")
    for _ in range(2):
        with pytest.raises(_UnreadableError):
            _read_failing(url, settings)
    assert _held(url, tmp_path)
    later = time.monotonic() + network._UNREADABLE_COOLDOWN_SECONDS + 1  # noqa: SLF001
    monkeypatch.setattr(network.time, "monotonic", lambda: later)
    with pytest.raises(_UnreadableError):
        _read_failing(url, settings)
    assert not _held(url, tmp_path)


def test_a_cooldown_is_kept_for_a_bounded_number_of_files(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is remembered of the drops is bounded, so a server that reads thousands of files does not grow it."""
    monkeypatch.setattr(network, "_MAX_REMEMBERED_DROPS", 3)
    settings = Settings(cache_dir=tmp_path)
    for number in range(8):
        with pytest.raises(_UnreadableError):
            _read_failing(_url(server, f"many-{number}.csv"), settings)
    assert len(network._unreadable_dropped) <= 3  # noqa: SLF001


def test_a_file_of_a_credentialed_directory_is_dropped_from_that_directory(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The copy is named by its directory, its expiry and the credential of its headers: the same url is two copies."""
    plain = Settings(cache_dir=tmp_path)
    keyed = Settings(cache_dir=tmp_path, fsspec_client_kwargs={"headers": {"Authorization": "Bearer abc"}})
    url = _url(server, "ok.csv")
    _fetch(url, plain)
    _fetch(url, keyed)
    with pytest.raises(_UnreadableError):
        _read_failing(url, keyed)
    assert _held(url, tmp_path)
    assert not cached_copy_is_held(url, tmp_path, FIVE, keyed.fsspec_client_kwargs)


# nothing changes where nothing is cached


@pytest.mark.parametrize("how", ["cache_disable", "no_cache"])
def test_nothing_changes_where_the_cache_is_off(server: ThreadingHTTPServer, tmp_path: Path, how: str) -> None:
    """The body is the same bytes, no copy is named, a failed read drops and remembers nothing, no file is made."""
    settings = Settings(cache_dir=tmp_path, cache_disable=how == "cache_disable")
    ttl = CacheExpiry.NO_CACHE if how == "no_cache" else FIVE
    url = _url(server, "ok.csv")
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        file = _fetch(url, settings, ttl)
        assert isinstance(file.content, BytesIO)
        assert file.content.getvalue() == GOOD
        assert file.content.copy is None  # ty: ignore[unresolved-attribute]
        assert file.cached_at is None
        raise _UnreadableError
    assert network._unreadable_dropped == {}  # noqa: SLF001
    assert not list(tmp_path.rglob("*.lm"))
    drop_unreadable_download(_UnreadableError(), file=file)
    assert network._unreadable_dropped == {}  # noqa: SLF001


def test_a_body_is_read_as_a_plain_one_is(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The body is a `BytesIO` for every reader there is: size, lines, buffers, iteration, seeking."""
    file = _fetch(_url(server, "ok.csv"), Settings(cache_dir=tmp_path))
    content = file.content
    assert isinstance(content, BytesIO)
    assert content.getvalue() == GOOD
    assert content.getbuffer().tobytes() == GOOD
    content.seek(0)
    assert content.readline() == b"a;b\n"
    assert content.readlines() == [b"1;2\n", b"3;4\n"]
    content.seek(0)
    assert b"".join(content) == GOOD
    content.seek(0)
    target = bytearray(3)
    assert content.readinto(target) == 3
    assert content.read1(2) == b"\n1"
    assert file.nbytes == len(GOOD)
    assert not file.is_empty


# the read in other threads and around other reads


def test_the_bytes_taken_in_a_thread_of_no_read_are_nobodys(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A pool thread starts in no copy of the context of the read: what it takes names no file of this read."""
    settings = Settings(cache_dir=tmp_path)
    first, second = _url(server, "first.csv"), _url(server, "second.csv")
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        _fetch(first, settings).content.read()  # ty: ignore[unresolved-attribute]
        other = _fetch(second, settings)
        thread = threading.Thread(target=other.content.read)  # ty: ignore[unresolved-attribute]
        thread.start()
        thread.join()
        raise _UnreadableError
    assert not _held(first, tmp_path)
    assert _held(second, tmp_path)


def test_a_read_inside_a_read_is_part_of_it_and_the_scope_ends_with_it(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The failure leaves the inner scope and is judged once, by the outer one, which knows what was read last."""
    settings = Settings(cache_dir=tmp_path)
    catalogue, station = _url(server, "catalogue.csv"), _url(server, "station.csv")
    assert network._READ.get() is None  # noqa: SLF001
    with pytest.raises(_UnreadableError), dropping_unreadable_downloads():
        outer = network._READ.get()  # noqa: SLF001
        _fetch(catalogue, settings).content.read()  # ty: ignore[unresolved-attribute]
        with dropping_unreadable_downloads():
            assert network._READ.get() is outer  # noqa: SLF001
            _fetch(station, settings).content.read()  # ty: ignore[unresolved-attribute]
            raise _UnreadableError
    assert network._READ.get() is None  # noqa: SLF001
    assert _held(catalogue, tmp_path)
    assert not _held(station, tmp_path)
    # what is read after the read is nobody's
    _fetch(catalogue, settings).content.read()  # ty: ignore[unresolved-attribute]
    assert network._READ.get() is None  # noqa: SLF001


def test_a_failure_that_is_caught_inside_the_read_drops_nothing(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A failure that the reader handles is no failure of the read."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    with dropping_unreadable_downloads():
        _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
        with pytest.raises(_UnreadableError):
            raise _UnreadableError
    assert _held(url, tmp_path)


# a reader that does not let the failure end the read


def test_a_reader_that_names_the_file_it_found_to_be_no_good_drops_it_within_the_cooldown(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A `DownloadError` of a body that arrived is no scope's to judge (a failed transfer raises it too)."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "inventory.csv")
    error = DownloadError(url, "the body is no inventory")
    with pytest.raises(DownloadError), dropping_unreadable_downloads():
        file = _fetch(url, settings)
        drop_unreadable_download(error, file=file)
        raise error
    assert not _held(url, tmp_path)
    # fetched anew and found no good again: kept, as a copy dropped twice in a row is
    file = _fetch(url, settings)
    drop_unreadable_download(error, file=file)
    assert _held(url, tmp_path)


def test_a_reader_that_catches_the_failure_drops_the_file_whose_bytes_it_took_last(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """SMHI skips a block that does not parse and goes on: the copy is dropped where it is caught."""
    settings = Settings(cache_dir=tmp_path)
    good, bad = _url(server, "good.csv"), _url(server, "bad.csv")
    with dropping_unreadable_downloads():
        _fetch(good, settings).content.read()  # ty: ignore[unresolved-attribute]
        _fetch(bad, settings).content.read()  # ty: ignore[unresolved-attribute]
        drop_unreadable_download(_UnreadableError())
    assert _held(good, tmp_path)
    assert not _held(bad, tmp_path)


def test_no_read_going_on_names_no_file(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A reader that is asked to drop outside any read has no file to name."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "ok.csv")
    _fetch(url, settings).content.read()  # ty: ignore[unresolved-attribute]
    drop_unreadable_download(_UnreadableError())
    assert _held(url, tmp_path)


# a body that is refused after it was cached


def test_a_compressed_body_that_its_name_does_not_announce_is_refused_and_dropped(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """It was cached before it was looked at: it would be refused for the whole TTL, and the provider not asked."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "unannounced.csv")
    with pytest.raises(DownloadError) as raised:
        _fetch(url, settings)
    assert isinstance(raised.value.__cause__, DownloadRefusedError)
    assert not _held(url, tmp_path)
    # the next request asks again, and is refused again, and the copy is kept for five minutes (no loop)
    with pytest.raises(DownloadError):
        _fetch(url, settings)
    assert _held(url, tmp_path)
    with pytest.raises(DownloadError):
        _fetch(url, settings)
    assert server.hits["/unannounced.csv"] == 2  # ty: ignore[unresolved-attribute]


def test_a_compressed_body_whose_name_says_so_is_read_and_kept(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A `.gz` is compressed by its name: nothing is refused and the copy is kept."""
    url = _url(server, "unannounced.csv.gz")
    file = _fetch(url, Settings(cache_dir=tmp_path))
    assert gzip.decompress(file.content.read()) == GOOD  # ty: ignore[unresolved-attribute]
    assert _held(url, tmp_path)


# the cache that is held to a size


def test_a_dropped_file_leaves_the_bookkeeping_of_a_limited_cache_right(
    server: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The blob, its date and its row of the metadata file go, so the bytes the limit counts fall by what they were."""
    settings = Settings(cache_dir=tmp_path, cache_max_bytes=10_000_000)
    kept, dropped = _url(server, "kept.csv"), _url(server, "dropped.csv")
    _fetch(kept, settings)
    _fetch(dropped, settings)
    storage = _storage(tmp_path)
    before, blobs = cache_eviction._scan(storage)  # noqa: SLF001
    assert len(blobs) == 2
    with pytest.raises(_UnreadableError):
        _read_failing(dropped, settings)
    after, remaining = cache_eviction._scan(storage)  # noqa: SLF001
    # the row the metadata file may still hold for the dropped copy (it is saved with the next write, as it is for every
    # `drop_cached_file`) names a blob that is gone, which no filesystem counts as a hit
    rows = json.loads((storage / "cache").read_text(encoding="utf-8"))
    held = {row["fn"] for row in rows.values() if (storage / row["fn"]).exists()}
    assert {blob.name for blob in remaining} == held
    assert [blob.name for blob in remaining] != [blob.name for blob in blobs]
    gone = next(blob for blob in blobs if blob.name not in held)
    # every date that is left is the date of a blob that is left
    names = {path.name for path in storage.iterdir()}
    assert {name[: -len(".lm")] for name in names if name.endswith(".lm")} == held
    assert after <= before - gone.size
    # a pass at a limit the cache is within removes nothing, and the file that stays is still held
    assert cache_eviction.evict(tmp_path / "fsspec", after + 1) == 0
    assert _held(kept, tmp_path)


def _storage(cache_dir: Path, ttl: CacheExpiry = FIVE) -> Path:
    filesystem = NetworkFilesystemManager.get(cache_dir=cache_dir, cache_expiry=ttl, cache_disable=False)
    return Path(filesystem.storage[-1])


# the places the core makes a body into a frame, so that every provider is covered


def _dwd_stations(settings: Settings) -> StationsResult:
    frame = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": "01048",
                "start_timestamp": dt.datetime(1934, 1, 1, tzinfo=dt.UTC),
                "end_timestamp": None,
                "latitude": 51.0,
                "longitude": 13.0,
                "elevation": 228.0,
                "name": "Dresden-Klotzsche",
                "region": "Sachsen",
            }
        ],
        schema=STATIONS_SCHEMA,
    )
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")], settings=settings
    )
    return StationsResult(request=request, df=frame, _df_all=frame, _stations_filter=StationsFilter.BY_STATION_ID)


def test_a_provider_that_cannot_read_a_file_of_a_station_has_it_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No provider wraps its parser: the core does, for the values of a station, and the failure is still raised."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "station.csv")

    def collect(self: object, station_id: str, parameter_or_dataset: object) -> pl.DataFrame:  # noqa: ARG001
        _table(_fetch(url, settings))
        msg = "not a table"
        raise ValueError(msg)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    with pytest.raises(ValueError, match="not a table"):
        _dwd_stations(settings).values().all()
    assert not _held(url, tmp_path)


def test_a_provider_that_cannot_read_a_station_list_has_it_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for the list of stations, whose parse is lazy: the failure comes out of `collect`."""
    settings = Settings(cache_dir=tmp_path)
    url = _url(server, "stations.csv")
    server.broken.add("/stations.csv")  # ty: ignore[unresolved-attribute]

    def all_stations(self: object) -> pl.LazyFrame:  # noqa: ARG001
        file = _fetch(url, settings)
        return pl.scan_csv(file.content, separator=";", schema=SCHEMA)

    monkeypatch.setattr(DwdObservationRequest, "_all", all_stations)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")], settings=settings
    )
    with pytest.raises(pl.exceptions.PolarsError):
        request.all()
    assert not _held(url, tmp_path)


def test_the_files_of_a_station_list_without_a_station_are_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every file of the list, as which of them is at fault cannot be told; within the cooldown they are kept (GH-5360).

    Each reads fine and lists no station, so nothing but the empty answer says that it is none.
    """
    settings = Settings(cache_dir=tmp_path)
    urls = [_url(server, "stations.csv"), _url(server, "inventory.csv")]

    def all_stations(self: object) -> pl.LazyFrame:  # noqa: ARG001
        rows = [_table(_fetch(url, settings)).clear() for url in urls]
        return pl.concat(rows).select(pl.col("a").cast(pl.String).alias("station_id")).lazy()

    monkeypatch.setattr(DwdObservationRequest, "_all", all_stations)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")], settings=settings
    )
    with pytest.raises(DownloadError, match="holds no station") as raised:
        request.all()
    assert raised.value.url == urls[-1]
    assert not any(_held(url, tmp_path) for url in urls)
    for _ in range(2):
        with pytest.raises(DownloadError):
            request.all()
    assert all(_held(url, tmp_path) for url in urls)
    assert server.hits["/stations.csv"] == 2  # ty: ignore[unresolved-attribute]


def test_a_provider_that_cannot_read_the_history_of_a_station_has_it_dropped(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The history is a generator, read a history at a time: a failure of the second is the second's file."""
    settings = Settings(cache_dir=tmp_path)
    first, second = _url(server, "history-1.csv"), _url(server, "history-2.csv")

    def collect(self: object, station_id: str, datasets: object) -> Iterator[History]:  # noqa: ARG001
        yield History.model_construct(station_id=station_id, resolution="daily", dataset="climate_summary")
        _table(_fetch(second, settings))
        msg = "not a history"
        raise ValueError(msg)

    monkeypatch.setattr(DwdObservationHistory, "_collect_station_history", collect)
    results = _dwd_stations(settings).history().query()
    _fetch(first, settings).content.read()  # ty: ignore[unresolved-attribute]
    next(results)
    with pytest.raises(ValueError, match="not a history"):
        next(results)
    assert not _held(second, tmp_path)
    assert _held(first, tmp_path)
    # the scope was left at each yield: the consumer's own reads are nobody's
    assert network._READ.get() is None  # noqa: SLF001
