# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The cache is held to a size, and what it takes from a reader is fetched again (GH-4904).

`Settings.cache_max_bytes` is registered for the cache directory (`util/limits.py`) and acted on in
`util/cache_eviction.py`. The server here serves a file of any size by its name, and the clock is the files' own:
a blob is made old with `os.utime` and no test waits for time to pass.
"""

from __future__ import annotations

import contextlib
import errno
import itertools
import json
import logging
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
import typing
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from wetterdienst import Settings
from wetterdienst import settings as settings_module
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model import fetch_ahead
from wetterdienst.ui import readiness
from wetterdienst.util import cache_eviction, limits, listing_cache, network
from wetterdienst.util.listing_cache import ListingStore
from wetterdienst.util.network import (
    FileDirCache,
    NetworkFilesystemManager,
    _LockedWholeFileCacheFileSystem,
    download_file,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

TTL = CacheExpiry.ONE_HOUR
SIZE = 100_000
HOUR = 3600.0


class _Source(BaseHTTPRequestHandler):
    """Answer `/<size>/<name>` with `size` bytes that are those of `name`."""

    def do_GET(self) -> None:
        self.server.hits[self.path] += 1  # ty: ignore[unresolved-attribute]
        _, size, name = self.path.split("/", 2)
        body = (name.encode() * (int(size) // len(name) + 1))[: int(size)]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        """Keep the test output free of the access log."""


def _body(size: int, name: str) -> bytes:
    return (name.encode() * (size // len(name) + 1))[:size]


@pytest.fixture
def source() -> Iterator[ThreadingHTTPServer]:
    """Serve files of any size on a local port."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Source)
    server.hits = Counter()  # ty: ignore[unresolved-attribute]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _forget_state() -> None:
    for table in (network._swept_dirs, network._cache_dirs_unwritable_until, network._full_pass_asked_until):  # noqa: SLF001
        table.clear()
    network._cache_dirs_contended_until.clear()  # noqa: SLF001
    for names in (network._damaged_metadata_told, network._cache_unwritable_told, network._listing_not_stored_told):  # noqa: SLF001
        names.clear()
    network.HTTPFileSystem.clear_instance_cache()
    _LockedWholeFileCacheFileSystem.clear_instance_cache()
    NetworkFilesystemManager._get_filesystems().clear()  # noqa: SLF001
    network._bypassed.__dict__.clear()  # noqa: SLF001
    network._listing_stores_locked.clear()  # noqa: SLF001
    network._listing_locked_told.clear()  # noqa: SLF001
    network._listing_stores_tried_early.clear()  # noqa: SLF001
    network._listing_roots_opened.clear()  # noqa: SLF001
    network._cache_dir_fallbacks.clear()  # noqa: SLF001
    network._cache_dirs_full_until.clear()  # noqa: SLF001
    limits.forget()
    cache_eviction.forget()


@pytest.fixture(autouse=True)
def _fresh_state() -> Iterator[None]:
    """Let each test meet a process that has registered, swept and evicted nothing yet."""
    _forget_state()
    yield
    _forget_state()


def _url(server: ThreadingHTTPServer, name: str, size: int = SIZE) -> str:
    return f"http://127.0.0.1:{server.server_port}/{size}/{name}"


def _storage(cache_dir: Path, ttl: CacheExpiry = TTL) -> Path:
    filesystem = NetworkFilesystemManager.get(cache_dir=cache_dir, cache_expiry=ttl, cache_disable=False)
    return Path(filesystem.storage[-1])


def _rows(storage: Path) -> dict[str, dict]:
    return json.loads((storage / "cache").read_text(encoding="utf-8"))


def _blob_of(storage: Path, url: str) -> Path:
    return storage / _rows(storage)[url]["fn"]


def _blobs(storage: Path) -> set[str]:
    """Name the blobs of a directory: not the metadata, the marker, the dates beside them or the files in flight."""
    return {
        path.name
        for path in storage.iterdir()
        if not path.name.startswith("cache") and path.name != ".last-used" and path.suffix not in {".lm", ".tmp"}
    }


def _age(blob: Path, seconds: float) -> None:
    """Make a blob and the date beside it as old as a file fetched that long ago and not read since."""
    then = time.time() - seconds
    for path in (blob, network._sidecar_of(blob)):  # noqa: SLF001
        if path.exists():
            os.utime(path, (then, then))


def _fetch(server: ThreadingHTTPServer, cache_dir: Path, name: str, size: int = SIZE) -> network.File:
    file = download_file(_url(server, name, size), cache_dir, TTL, attempts=1)
    assert file.status == 200
    assert file.content.getvalue() == _body(size, name)
    return file


def _evict(cache_dir: Path, limit: int) -> int:
    return cache_eviction.evict(_storage(cache_dir).parent, limit)


# -- the setting


def test_the_setting_is_registered_for_its_cache_directory_and_zero_is_no_limit(tmp_path: Path) -> None:
    """The setting is registered for its cache directory and zero is no limit."""
    assert limits.cache_limit(tmp_path) == 0
    Settings(cache_dir=tmp_path, cache_max_bytes="5GiB")
    assert limits.cache_limit(tmp_path) == 5 * 1024**3
    # a setting that is given zero is a decision, and a settings object that is given none takes nothing back
    Settings(cache_dir=tmp_path)
    assert limits.cache_limit(tmp_path) == 5 * 1024**3
    Settings(cache_dir=tmp_path, cache_max_bytes=0)
    assert limits.cache_limit(tmp_path) == 0


def test_the_environment_gives_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The environment gives the limit."""
    monkeypatch.setenv("WD_CACHE_MAX_BYTES", "512MiB")
    assert Settings(cache_dir=tmp_path).cache_max_bytes == 512 * 1024**2
    assert limits.cache_limit(tmp_path) == 512 * 1024**2


def test_a_negative_limit_is_refused(tmp_path: Path) -> None:
    """A negative limit is refused."""
    with pytest.raises(ValueError, match="cache_max_bytes"):
        Settings(cache_dir=tmp_path, cache_max_bytes=-1)


# -- what goes first


def test_the_file_used_least_recently_goes_first_not_the_one_fetched_first(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A file that never expires and is read every day has a fetch time that is months old: it is in use."""
    for name in ("a", "b", "c"):
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)
    for name, age in (("a", 3 * HOUR), ("b", 2 * HOUR), ("c", HOUR)):
        _age(_blob_of(storage, _url(source, name)), age)
    # `a` was fetched first, and is read now
    assert download_file(_url(source, "a"), tmp_path, TTL).from_cache

    freed = _evict(tmp_path, limit=250_000)

    assert freed >= SIZE
    assert _blobs(storage) == {_blob_of(storage, _url(source, "a")).name, _blob_of(storage, _url(source, "c")).name}
    # the row of what went is gone with it, and so is the date beside it
    assert _url(source, "b") not in _rows(storage)
    assert sorted(path.name for path in storage.glob("*.lm")) == sorted(f"{name}.lm" for name in _blobs(storage))
    # and it is fetched again, the others are not
    hits = dict(source.hits)  # ty: ignore[unresolved-attribute]
    _fetch(source, tmp_path, "b")
    _fetch(source, tmp_path, "a")
    assert source.hits["/100000/b"] == hits["/100000/b"] + 1  # ty: ignore[unresolved-attribute]
    assert source.hits["/100000/a"] == hits["/100000/a"]  # ty: ignore[unresolved-attribute]


def test_a_read_is_noted_once_a_minute_and_not_in_the_blob(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The date beside the blob is touched, never the blob: its modification time is what the date is bound to."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    sidecar = network._sidecar_of(blob)  # noqa: SLF001
    _age(blob, HOUR)
    modified = blob.stat().st_mtime_ns

    download_file(_url(source, "a"), tmp_path, TTL)
    touched = sidecar.stat().st_mtime
    assert time.time() - touched < 60
    assert blob.stat().st_mtime_ns == modified

    # a second read within the minute touches nothing
    os.utime(sidecar, (touched - 30, touched - 30))
    download_file(_url(source, "a"), tmp_path, TTL)
    assert sidecar.stat().st_mtime == touched - 30


def test_files_used_within_five_minutes_are_never_taken(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The request that has just fetched a file reads it again: a limit below what it holds takes nothing from it."""
    for name in ("a", "b", "c"):
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)

    assert _evict(tmp_path, limit=1000) == 0
    assert len(_blobs(storage)) == 3


def test_a_pass_stops_at_ninety_percent_of_the_limit(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A pass stops at ninety percent of the limit."""
    for index in range(10):
        _fetch(source, tmp_path, f"f{index}")
    storage = _storage(tmp_path)
    for index, blob in enumerate(sorted(_blobs(storage))):
        _age(storage / blob, HOUR + index)
    limit = 650_000

    _evict(tmp_path, limit)

    left = sum(path.stat().st_size for path in storage.iterdir())
    assert left <= limit * 0.9
    assert left > limit * 0.9 - SIZE
    assert len(_blobs(storage)) == 5


def test_the_metadata_the_marker_and_a_fetch_in_flight_are_never_taken(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """Never taken: what is under way (younger than an hour), the metadata file and the marker."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    in_flight = storage / "0123.0123456789abcdef.tmp"
    in_flight.write_bytes(b"0" * SIZE)
    saving = storage / "cache-abcdef"
    saving.write_bytes(b"{}")
    _age(in_flight, HOUR / 2)
    _age(saving, HOUR / 2)
    for path in (storage / "cache", storage / ".last-used", _blob_of(storage, _url(source, "a"))):
        _age(path, 10 * HOUR)

    _evict(tmp_path, limit=10)

    assert _blobs(storage) == set()
    assert in_flight.exists()
    assert saving.exists()
    assert (storage / "cache").exists()
    assert (storage / ".last-used").exists()
    assert _rows(storage) == {}


def test_the_leftovers_of_a_download_that_was_killed_go_with_the_blobs(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A directory that never expires collects none, and they count: enough of them would empty every pass."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    leftover = storage / "0123.0123456789abcdef.tmp"
    leftover.write_bytes(b"0" * SIZE)
    _age(leftover, 40 * 24 * HOUR)
    _age(_blob_of(storage, _url(source, "a")), HOUR)

    # room for the blob and not for both: the older one goes, which is the leftover, and the blob stays
    assert _evict(tmp_path, limit=150_000) >= SIZE
    assert not leftover.exists()
    assert len(_blobs(storage)) == 1


def test_a_file_that_was_replaced_since_it_was_looked_at_is_left(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process fetches the file again between the scan and the removal: the new copy is not the old one."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    scan = cache_eviction._scan  # noqa: SLF001

    def scan_then_replace(directory: Path) -> tuple[int, list[cache_eviction._Blob]]:
        found = scan(directory)
        blob.write_bytes(b"1" * SIZE)
        return found

    monkeypatch.setattr(cache_eviction, "_scan", scan_then_replace)

    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


# -- a file that is being read, or has been taken from a reader


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses to remove a file that is open (next test)")
def test_a_reader_that_has_the_file_open_reads_it_to_its_end(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A reader that has the file open reads it to its end."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    with blob.open("rb") as reader:
        reader.read(10)
        assert _evict(tmp_path, limit=10) > 0
        assert not blob.exists()
        assert reader.read() == _body(SIZE, "a")[10:]


@pytest.mark.skipif(sys.platform != "win32", reason="the platforms that remove an open file are the other test")
def test_a_file_that_is_open_is_left_where_the_platform_refuses_to_remove_it(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A file that is open is left where the platform refuses to remove it."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    with blob.open("rb") as reader:
        _evict(tmp_path, limit=10)
        assert reader.read() == _body(SIZE, "a")


def test_a_copy_taken_between_the_check_and_the_open_is_fetched_again_once(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reader found the row and the blob, and a pass of another process removed the blob before the open."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    opened = network._open_blob  # noqa: SLF001
    removed: list[bool] = []

    def open_after_a_pass(path: Path, mode: str) -> object:
        if not removed:
            removed.append(True)
            # the read has noted its use already, which keeps a pass from taking the file: this one is of a reader
            # that is as slow as a pass is, so the file is as old as it was before the read
            _age(blob, HOUR)
            assert _evict(tmp_path, limit=10) > 0
        return opened(path, mode)

    monkeypatch.setattr(network, "_open_blob", open_after_a_pass)

    file = download_file(_url(source, "a"), tmp_path, TTL, attempts=1)

    assert (file.status, file.content.getvalue()) == (200, _body(SIZE, "a"))
    assert source.hits["/100000/a"] == 2  # ty: ignore[unresolved-attribute]
    # the answer is the second ask's, which fetched it: a caller that asks once more for a bad cached copy does not
    assert file.from_cache is False


def test_a_copy_taken_before_the_reader_looks_again_is_not_said_to_be_from_the_cache(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """`download_file` found the copy, and it was gone when the read looked: the answer was fetched (GH-4971)."""
    _fetch(source, tmp_path, "a")
    blob = _blob_of(_storage(tmp_path), _url(source, "a"))
    took = network._took_bypass  # noqa: SLF001
    taken: list[bool] = []

    def take_the_copy_first(filesystem: object, url: str) -> bool:
        # asked before the read and after it: the copy goes before the first only
        if not taken:
            taken.append(True)
            blob.unlink()
        return took(filesystem, url)

    monkeypatch.setattr(network, "_took_bypass", take_the_copy_first)

    with caplog.at_level(logging.INFO, logger="wetterdienst.util.network"):
        file = download_file(_url(source, "a"), tmp_path, TTL, attempts=1)

    assert source.hits["/100000/a"] == 2  # ty: ignore[unresolved-attribute]
    assert file.from_cache is False
    assert caplog.records[-1].getMessage().startswith("Downloaded file")
    # and the next read, which finds the copy, says so
    assert download_file(_url(source, "a"), tmp_path, TTL, attempts=1).from_cache is True


@pytest.mark.parametrize(("removed", "fetched"), [(True, 2), (False, 1)], ids=["taken each time", "found each time"])
def test_a_copy_that_is_taken_again_is_not_fetched_a_third_time(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, removed: bool, fetched: int
) -> None:
    """The second ask is the last: a file that is gone twice is the 404 it would be, and no loop of fetching."""
    _fetch(source, tmp_path, "a")
    _age(_blob_of(_storage(tmp_path), _url(source, "a")), HOUR)

    def never_there(path: Path, _mode: str) -> object:
        # taken from the reader each time it is found, the fresh copy too; or found by the check each time and gone
        if removed:
            path.unlink(missing_ok=True)
        raise FileNotFoundError(path)

    monkeypatch.setattr(network, "_open_blob", never_there)

    file = download_file(_url(source, "a"), tmp_path, TTL, attempts=1)

    assert file.status == 404
    assert source.hits["/100000/a"] == fetched  # ty: ignore[unresolved-attribute]


# -- when a pass is made


def test_a_pass_is_made_when_the_directory_is_first_asked_for_and_not_again_until_it_has_grown(
    tmp_path: Path,
) -> None:
    """A pass is made when the directory is first asked for and not again until it has grown."""
    root = tmp_path / "fsspec"
    limit = 100 * 1024**2
    assert cache_eviction.pass_is_due(root, limit, now=100.0)
    # not while a pass is going on, however much time has passed and whoever asks
    assert not cache_eviction.pass_is_due(root, limit, now=1e6)
    assert not cache_eviction.pass_is_due(root, limit, now=1e6, asked=True)
    cache_eviction._accounts[root].running = False  # noqa: SLF001
    # and not before the files have grown
    assert not cache_eviction.pass_is_due(root, limit, now=101.0)
    cache_eviction._accounts[root].running = False  # noqa: SLF001
    assert not cache_eviction.pass_is_due(root, limit, now=200.0)
    cache_eviction.note_written(root, limit // 10 - 1)
    assert not cache_eviction.pass_is_due(root, limit, now=200.0)
    cache_eviction.note_written(root, 1)
    # a tenth of the limit, but not twice within ten seconds
    assert not cache_eviction.pass_is_due(root, limit, now=105.0)
    assert cache_eviction.pass_is_due(root, limit, now=200.0)
    cache_eviction._accounts[root].running = False  # noqa: SLF001
    # and once an hour whatever was written
    assert not cache_eviction.pass_is_due(root, limit, now=3000.0)
    assert cache_eviction.pass_is_due(root, limit, now=200.0 + cache_eviction.PASS_INTERVAL_SECONDS)


def test_a_download_makes_the_pass_that_is_due_and_a_directory_without_a_limit_makes_none(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A download makes the pass that is due and a directory without a limit makes none."""
    monkeypatch.setattr(cache_eviction, "MIN_GROWTH_BYTES", 1)
    monkeypatch.setattr(cache_eviction, "MIN_PASS_SECONDS", 0.0)
    monkeypatch.setattr(cache_eviction, "YOUNG_SECONDS", 0.0)
    passes: list[int] = []
    real = cache_eviction.evict

    def counting(root: Path, limit: int) -> int:
        passes.append(limit)
        return real(root, limit)

    monkeypatch.setattr(cache_eviction, "evict", counting)

    for index in range(3):
        _fetch(source, tmp_path, f"free{index}")
    assert passes == []

    limits.register(tmp_path, cache_max_bytes=250_000)
    for index in range(6):
        _fetch(source, tmp_path, f"held{index}")
    storage = _storage(tmp_path)

    assert passes
    # held to the limit by the downloads alone: at most what one file adds past the last pass
    assert sum(path.stat().st_size for path in storage.iterdir()) <= 250_000 + 2 * SIZE


def test_a_pass_that_fails_is_no_failure_of_the_download(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pass that fails is no failure of the download."""
    limits.register(tmp_path, cache_max_bytes=10)

    def broken(root: Path, limit: int) -> int:
        raise RuntimeError(root, limit)

    monkeypatch.setattr(cache_eviction, "evict", broken)

    _fetch(source, tmp_path, "a")
    assert cache_eviction._accounts[_storage(tmp_path).parent].running is False  # noqa: SLF001


def test_a_copy_with_no_date_beside_it_is_read_and_so_in_use(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """A copy cached before dates were kept (or whose date could not be written) is as much in use as another."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    network._sidecar_of(blob).unlink()  # noqa: SLF001
    _age(blob, HOUR)

    assert download_file(_url(source, "a"), tmp_path, TTL).from_cache

    assert time.time() - network._sidecar_of(blob).stat().st_mtime < 60  # noqa: SLF001
    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


def test_a_write_that_failed_for_want_of_room_asks_for_a_pass_and_says_the_volume_is_full(tmp_path: Path) -> None:
    """What the growth of the cache does not tell of: a download that is read without it counts nothing."""
    import errno  # noqa: PLC0415

    root = tmp_path / "fsspec"
    directory = root / "v2-ttl-ONE_HOUR"
    assert not network.cache_volume_is_full(tmp_path)
    limit = 100 * 1024**2
    assert cache_eviction.pass_is_due(root, limit, now=100.0)
    cache_eviction._accounts[root].running = False  # noqa: SLF001
    assert not cache_eviction.pass_is_due(root, limit, now=200.0)

    network._note_cache_unwritable(directory, OSError(errno.ENOSPC, "No space left on device"))  # noqa: SLF001

    assert network.cache_volume_is_full(tmp_path)
    assert cache_eviction.pass_is_due(root, limit, now=200.0)
    # read-only is not the volume being full
    network._cache_dirs_full_until.clear()  # noqa: SLF001
    network._note_cache_unwritable(directory, OSError(errno.EROFS, "Read-only file system"))  # noqa: SLF001
    assert not network.cache_volume_is_full(tmp_path)


# -- a file larger than the limit


def test_a_file_larger_than_the_limit_is_kept_while_it_is_young_and_taken_after_and_said_once(
    source: ThreadingHTTPServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file larger than the limit is kept while it is young and taken after and said once."""
    limits.register(tmp_path, cache_max_bytes=SIZE // 2)
    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.cache_eviction"):
        _fetch(source, tmp_path, "big")
        again = download_file(_url(source, "big"), tmp_path, TTL)
        # young: still the cache's, not fetched in a loop
        assert again.from_cache
        assert source.hits["/100000/big"] == 1  # ty: ignore[unresolved-attribute]
        storage = _storage(tmp_path)
        _age(_blob_of(storage, _url(source, "big")), HOUR)

        _evict(tmp_path, SIZE // 2)
        _evict(tmp_path, SIZE // 2)
    assert _blobs(storage) == set()
    assert len([record for record in caplog.records if "WD_CACHE_MAX_BYTES" in record.getMessage()]) == 1
    # each use of it after that is one fetch, and no more
    _fetch(source, tmp_path, "big")
    assert source.hits["/100000/big"] == 2  # ty: ignore[unresolved-attribute]


# -- several processes on one directory


def _run(script: str, *arguments: object) -> subprocess.Popen[str]:
    return subprocess.Popen(  # noqa: S603
        [sys.executable, "-I", "-c", textwrap.dedent(script), *map(str, arguments)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


_DOWNLOADER = """
    import sys
    from pathlib import Path
    from wetterdienst.metadata.cache import CacheExpiry
    from wetterdienst.util import cache_eviction, limits
    from wetterdienst.util.network import download_file
    cache, base, first, count, size, limit = sys.argv[1:7]
    cache_eviction.MIN_GROWTH_BYTES = 1
    cache_eviction.MIN_PASS_SECONDS = 0.0
    cache_eviction.YOUNG_SECONDS = 0.0
    limits.register(Path(cache), cache_max_bytes=int(limit))
    wrong = 0
    for index in range(int(first), int(first) + int(count)):
        name = f"f{index % 12}"
        file = download_file(f"{base}/{size}/{name}", Path(cache), CacheExpiry.ONE_HOUR, attempts=1)
        body = (name.encode() * (int(size) // len(name) + 1))[: int(size)]
        if file.status != 200 or file.content.getvalue() != body:
            wrong += 1
    print(wrong)
"""


def test_four_processes_that_fetch_and_take_files_on_one_directory_are_never_answered_wrongly(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each takes what it can of the files the others read: twelve files, room for four, a pass on every download.

    What the cache holds when the processes are done is not bounded by the limit, and cannot be: each process fetched
    its last file after its last pass, a pass skips a directory another process holds, and what the others add while a
    pass works is not seen by it (the documented overshoot, which lasts until the next pass). What is held is that no
    answer was wrong, and that the next pass brings the cache within the limit.
    """
    base = f"http://127.0.0.1:{source.server_port}"
    limit = 4 * 20_000
    workers = [_run(_DOWNLOADER, tmp_path, base, 100 * number, 200, 20_000, limit) for number in range(4)]
    outcomes = [(worker.communicate(timeout=300), worker.returncode) for worker in workers]

    for (out, err), code in outcomes:
        assert (code, out.strip()) == (0, "0"), err
    storage = _storage(tmp_path)
    assert isinstance(_rows(storage), dict)

    monkeypatch.setattr(cache_eviction, "YOUNG_SECONDS", 0.0)
    cache_eviction.evict(storage.parent, limit)

    left = {name: (storage / name).stat().st_size for name in _blobs(storage)}
    assert sum(left.values()) <= limit, left


def test_a_directory_another_process_holds_is_left_to_the_next_pass(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A directory another process holds is left to the next pass."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    holder = _run(
        """
        import sys
        from pathlib import Path
        from wetterdienst.util.network import _lock_file_of
        from filelock import FileLock
        with FileLock(str(_lock_file_of(Path(sys.argv[1]))), thread_local=False):
            print("held", flush=True)
            sys.stdin.readline()
        """,
        storage,
    )
    try:
        assert holder.stdout.readline().strip() == "held"  # ty: ignore[possibly-unbound-attribute]
        assert _evict(tmp_path, limit=10) == 0
        assert blob.exists()
    finally:
        holder.communicate("\n", timeout=30)

    assert _evict(tmp_path, limit=10) > 0
    assert not blob.exists()


# -- a disk that is full


def test_a_volume_that_cannot_take_the_metadata_file_still_gives_room(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file is written whole beside the old one, which a full volume refuses: the blobs go all the same."""
    import errno  # noqa: PLC0415

    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)

    def full(_self: object, _metadata: dict, _fn: str) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(network._OneWriteCacheMetadata, "_save", full)  # noqa: SLF001

    assert _evict(tmp_path, limit=10) > 0
    assert not blob.exists()
    # the row that names nothing is a copy that is not held: it is fetched again
    monkeypatch.undo()
    _fetch(source, tmp_path, "a")


def test_a_listing_that_cannot_be_kept_is_told_once_and_the_request_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A listing that cannot be kept is told once and the request goes on."""

    def full(_self: object, _key: str, _value: list[dict], _expire: float | None) -> None:
        message = "database or disk is full"
        raise sqlite3.OperationalError(message)

    monkeypatch.setattr(ListingStore, "set", full)
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)

    with caplog.at_level(logging.DEBUG, logger="wetterdienst.util.network"):
        cache["http://example.invalid/a/"] = [{"name": "http://example.invalid/a/b", "type": "file", "size": 1}]
        cache["http://example.invalid/c/"] = [{"name": "http://example.invalid/c/d", "type": "file", "size": 1}]

    warnings = [
        record for record in caplog.records if record.levelno == logging.WARNING and "listing" in record.message
    ]
    assert len(warnings) == 1
    assert "disk is full" in warnings[0].getMessage()
    assert "http://example.invalid/a/" not in cache


def test_a_store_that_is_dropped_and_fails_to_open_again_is_told_once_in_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The failed write and the failed reopen are one store: one line an hour, not one for each place that tells."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)
    store = cache._store  # noqa: SLF001
    assert store is not None

    with caplog.at_level(logging.DEBUG, logger="wetterdienst.util.network"):
        cache._drop_the_store(store, sqlite3.OperationalError("database or disk is full"))  # noqa: SLF001
        monkeypatch.setattr(network, "ListingStore", _full())
        for _ in range(2):
            cache._retry_open_at = 0.0  # noqa: SLF001
            assert cache.get("http://example.invalid/a/") is None

    warnings = [
        record for record in caplog.records if record.levelno == logging.WARNING and "listing" in record.message
    ]
    assert len(warnings) == 1


def test_a_listing_error_that_is_no_volume_is_still_raised(tmp_path: Path) -> None:
    """What a caller got wrong is not hidden with what a disk got wrong."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)
    with pytest.raises(TypeError):
        cache[1] = [{"name": "x"}]  # ty: ignore[invalid-assignment]


def _full(error: str = "database or disk is full") -> Callable[..., None]:
    def raising(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError(error)

    return raising


def test_a_store_that_cannot_be_read_for_want_of_room_is_a_listing_that_is_not_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The listing is asked of the server: the read is not the request's failure."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)
    monkeypatch.setattr(ListingStore, "get", _full("disk I/O error"))

    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.network"):
        assert cache.get("http://example.invalid/a/") is None
        assert "http://example.invalid/a/" not in cache
    assert len([record for record in caplog.records if "listing" in record.getMessage()]) == 1


def test_a_store_that_cannot_be_opened_for_want_of_room_is_no_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """No room for a database: no listings are kept for a minute, and no request fails."""
    monkeypatch.setattr(network, "ListingStore", _full())
    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.network"):
        cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
        cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") is None
    assert len(cache) == 0
    assert any("listing" in record.getMessage() for record in caplog.records)


def test_a_store_that_cannot_be_opened_for_another_reason_is_still_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database that is read-only is not a volume with no room."""
    monkeypatch.setattr(network, "ListingStore", _full("attempt to write a readonly database"))
    with pytest.raises(sqlite3.OperationalError):
        FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")


def _sequence(*errors: str) -> Callable[..., object]:
    """Give a `ListingStore` that fails with each of `errors` in turn, and opens after them."""
    opened = network.ListingStore
    queue = list(errors)

    def make(path: Path) -> object:
        if queue:
            raise sqlite3.OperationalError(queue.pop(0))
        return opened(path)

    return make


def test_a_store_that_is_full_and_then_locked_is_no_store_and_no_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room that came and went between the two opens, a lock that stays: no request fails, and it is asked again."""
    monkeypatch.setattr(network, "ListingStore", _sequence("database or disk is full", "database is locked"))

    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")

    assert cache._store is None  # noqa: SLF001
    assert cache._retry_open_at is not None  # noqa: SLF001
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001
    cache._retry_open_at = 0.0  # noqa: SLF001
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") is not None


def test_a_retry_of_the_store_that_fails_is_asked_again_and_raises_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The retry runs in the request of a thread: whatever it meets, the request goes on and the next minute asks."""
    monkeypatch.setattr(network, "ListingStore", _full())
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    monkeypatch.setattr(network, "ListingStore", _full("database is locked"))
    monkeypatch.setattr(network, "_fallback_cache_dir", _full("database is locked"))
    cache._retry_open_at = 0.0  # noqa: SLF001

    assert cache.get("http://example.invalid/a/") is None
    assert cache._retry_open_at > time.monotonic()  # noqa: SLF001

    monkeypatch.undo()
    cache._retry_open_at = 0.0  # noqa: SLF001
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") is not None


@pytest.mark.parametrize("room", [True, False])
def test_a_disk_io_error_is_a_full_volume_only_where_the_write_beside_it_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, room: bool
) -> None:
    """On a share where SQLite's shared memory does not work the directory is replaced; on a full volume it stays."""
    import errno  # noqa: PLC0415

    sizes: list[int] = []

    class Probe:
        def __enter__(self) -> typing.Self:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def write(self, data: bytes) -> None:
            sizes.append(len(data))
            if not room:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        def flush(self) -> None:
            return None

        def fileno(self) -> int:
            return 0

    monkeypatch.setattr(network.tempfile, "TemporaryFile", lambda **_kwargs: Probe())
    monkeypatch.setattr(network.os, "fsync", lambda _fd: None)

    assert network._is_no_room(sqlite3.OperationalError("disk I/O error"), tmp_path) is (not room)  # noqa: SLF001
    assert sizes == [network._PROBE_BYTES]  # noqa: SLF001
    assert network._PROBE_BYTES >= 32 * 1024  # noqa: SLF001


def _refuse_the_directory(monkeypatch: pytest.MonkeyPatch, times: int = 1) -> list[Path]:
    """Make the check of the cache directory fail as a full volume does, `times` times, and say where it was made."""
    import errno  # noqa: PLC0415

    real = network._check_cache_dir_writable  # noqa: SLF001
    refused: list[Path] = []

    def check(cache_path: Path) -> None:
        if len(refused) < times:
            refused.append(cache_path)
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real(cache_path)

    monkeypatch.setattr(network, "_check_cache_dir_writable", check)
    return refused


def test_a_process_that_starts_on_a_full_disk_takes_the_room_the_limit_gives_and_keeps_the_directory(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An old cache without a limit filled the disk, and the image that has one starts: it empties first."""
    for name in ("a", "b", "c"):
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)
    for blob in _blobs(storage):
        _age(storage / blob, HOUR)
    _forget_state()
    limits.register(tmp_path, cache_max_bytes=150_000)
    # the pass of the first ask is made already, so that what is tried is the one a full directory asks for
    assert cache_eviction.pass_is_due(storage.parent, 150_000)
    cache_eviction._accounts[storage.parent].running = False  # noqa: SLF001
    refused = _refuse_the_directory(monkeypatch)

    filesystem = NetworkFilesystemManager.get(cache_dir=tmp_path, cache_expiry=TTL, cache_disable=False)

    assert len(refused) == 1
    assert Path(filesystem.storage[-1]) == storage
    assert len(_blobs(storage)) <= 1
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001


def test_a_directory_that_cannot_be_made_for_want_of_room_is_read_without_the_cache_and_asked_again(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither the temporary directory nor a registry that keeps the plain filesystem for the life of the thread."""
    refused = _refuse_the_directory(monkeypatch, times=1)
    real_mkdir = Path.mkdir

    def no_room(self: Path, *args: object, **kwargs: object) -> None:
        if self.name == "v2-ttl-ONE_HOUR":
            import errno  # noqa: PLC0415

            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real_mkdir(self, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(Path, "mkdir", no_room)

    file = download_file(_url(source, "a"), tmp_path, TTL, attempts=1)

    assert (file.status, file.content.getvalue()) == (200, _body(SIZE, "a"))
    assert len(refused) == 1
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001
    assert not NetworkFilesystemManager._get_filesystems()  # noqa: SLF001
    # and when there is room again the cache is the one that is used
    monkeypatch.undo()
    network._cache_dirs_unwritable_until.clear()  # noqa: SLF001
    network._full_pass_asked_until.clear()  # noqa: SLF001
    assert not _fetch(source, tmp_path, "a").from_cache
    assert _fetch(source, tmp_path, "a").from_cache


def test_a_store_that_cannot_be_opened_for_want_of_room_leaves_the_directory_and_makes_the_room_the_limit_gives(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A listing first on a full disk must not move the process to a temporary directory, where nothing is taken."""
    for name in ("a", "b", "c"):
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)
    for blob in _blobs(storage):
        _age(storage / blob, HOUR)
    _forget_state()
    limits.register(tmp_path, cache_max_bytes=150_000)
    monkeypatch.setattr(network, "ListingStore", _full())

    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)

    assert cache.get("http://example.invalid/a/") is None
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001
    assert len(_blobs(storage)) <= 1


def test_a_store_that_was_dropped_for_want_of_room_comes_back_when_there_is_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A thread of a server that lives for weeks asks again after a minute, and keeps listings from then on."""
    opened = network.ListingStore
    monkeypatch.setattr(network, "ListingStore", _full())
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") is None

    monkeypatch.setattr(network, "ListingStore", opened)
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") is None  # not before the minute is over
    cache._retry_open_at = 0.0  # noqa: SLF001
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    assert cache.get("http://example.invalid/a/") == [{"name": "x", "type": "file", "size": 1}]


def test_a_database_that_cannot_be_opened_is_a_full_volume_where_a_byte_cannot_be_written_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQLite says `unable to open database file` of a full volume: told by a write that the volume refuses."""
    import errno  # noqa: PLC0415

    monkeypatch.setattr(network, "ListingStore", _full("unable to open database file"))
    refused = tmp_path / "refused"

    def no_room(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(network.tempfile, "TemporaryFile", no_room)
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=refused)
    assert cache.get("http://example.invalid/a/") is None
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001

    # and where the byte can be written it is another fault, and the directory is replaced as before
    monkeypatch.undo()
    monkeypatch.setattr(network, "ListingStore", _full("unable to open database file"))
    with pytest.raises(sqlite3.OperationalError):
        FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "other")


def test_a_directory_that_cannot_be_made_is_not_asked_again_for_every_download(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each ask is a scan of the whole cache under the lock of every thread: once a minute is enough."""
    import errno  # noqa: PLC0415

    limits.register(tmp_path, cache_max_bytes=10**9)
    _refuse_the_directory(monkeypatch, times=100)
    real_mkdir = Path.mkdir

    def no_room(self: Path, *args: object, **kwargs: object) -> None:
        if self.name == "v2-ttl-ONE_HOUR":
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real_mkdir(self, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(Path, "mkdir", no_room)
    passes: list[Path] = []
    monkeypatch.setattr(cache_eviction, "evict_when_asked", lambda root, _limit: passes.append(root))

    for index in range(5):
        assert download_file(_url(source, f"n{index}"), tmp_path, TTL, attempts=1).status == 200

    assert len(passes) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="modes are POSIX")
def test_a_directory_made_again_for_want_of_room_is_private(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cached bodies, those fetched with a credential too, are the user's: 0700 as everywhere else."""
    _refuse_the_directory(monkeypatch, times=1)
    old_umask = os.umask(0o022)
    try:
        download_file(_url(source, "a"), tmp_path / "cache", TTL, attempts=1)
    finally:
        os.umask(old_umask)
    assert (tmp_path / "cache" / "fsspec" / "v2-ttl-ONE_HOUR").stat().st_mode & 0o077 == 0
    assert (tmp_path / "cache" / "fsspec").stat().st_mode & 0o077 == 0


def _five_old_blobs(source: ThreadingHTTPServer, tmp_path: Path, names: str = "abcde") -> Path:
    for name in names:
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)
    for blob in _blobs(storage):
        _age(storage / blob, HOUR)
    return storage


def test_a_removal_rewrites_the_metadata_once_for_a_chunk_and_lets_go_of_the_lock_between_batches(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cache far over its limit takes seconds to empty: one rewrite of the rows, then a batch at a time."""
    storage = _five_old_blobs(source, tmp_path)
    monkeypatch.setattr(cache_eviction, "REMOVAL_BATCH", 2)
    sizes: list[int] = []
    rewrites: list[int] = []
    real_unlink = cache_eviction._unlink_batch  # noqa: SLF001
    real_drop = cache_eviction._drop_rows  # noqa: SLF001

    def counting(directory: Path, group: list[object]) -> int | None:
        sizes.append(len(group))
        return real_unlink(directory, group)  # ty: ignore[invalid-argument-type]

    def dropping(directory: Path, names: set[str]) -> bool:
        rewrites.append(len(names))
        return real_drop(directory, names)

    monkeypatch.setattr(cache_eviction, "_unlink_batch", counting)
    monkeypatch.setattr(cache_eviction, "_drop_rows", dropping)
    waits: list[float | None] = []
    locked = network._locked_across_processes  # noqa: SLF001

    def noting(directory: Path, *, otherwise: str, wait: float | None = None) -> object:
        waits.append(wait)
        return locked(directory, otherwise=otherwise, wait=wait)

    monkeypatch.setattr(network, "_locked_across_processes", noting)

    assert _evict(tmp_path, limit=10) >= 5 * SIZE

    assert sizes == [2, 2, 1]
    assert rewrites == [5]
    assert set(waits) == {0}  # a wait that ran out would mark the directory as held for a minute
    assert network._cache_dirs_contended_until == {}  # noqa: SLF001
    assert _blobs(storage) == set()
    assert _rows(storage) == {}


def test_a_removal_that_finds_the_directory_held_leaves_the_rest_to_the_next_pass(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process that took the lock between two batches keeps it: the next pass takes what is left."""
    storage = _five_old_blobs(source, tmp_path)
    monkeypatch.setattr(cache_eviction, "REMOVAL_BATCH", 2)
    held = threading.Event()
    real = cache_eviction._unlink_batch  # noqa: SLF001
    calls: list[int] = []

    def second_is_held(directory: Path, group: list[object]) -> int | None:
        calls.append(len(group))
        return None if held.is_set() and len(calls) == 2 else real(directory, group)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(cache_eviction, "_unlink_batch", second_is_held)
    held.set()
    root = storage.parent

    assert 2 * SIZE <= cache_eviction.evict(root, 10) < 3 * SIZE
    assert calls == [2, 2]  # and no third: it was not tried
    assert len(_blobs(storage)) == 3
    assert network._cache_dirs_contended_until == {}  # noqa: SLF001
    assert cache_eviction._accounts[root].written >= 1 << 60  # noqa: SLF001 -- the next download that looks makes the next pass

    held.clear()
    assert cache_eviction.evict(root, 10) >= 3 * SIZE
    assert _blobs(storage) == set()


def test_a_pass_stops_at_its_budget_after_a_whole_chunk_and_the_next_one_goes_on(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a clock that is set by the test, no sleeps: the first pass makes the chunk it has begun and no more."""
    storage = _five_old_blobs(source, tmp_path, "abcdefg")
    monkeypatch.setattr(cache_eviction, "REMOVAL_BATCH", 2)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 3)
    monkeypatch.setattr(cache_eviction, "PAUSE_BETWEEN_HOLDS_SECONDS", 0)
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 0.5)
    ticks = itertools.count(1)
    monkeypatch.setattr(cache_eviction, "_monotonic", lambda: float(next(ticks)))
    root = storage.parent
    rewrites: list[int] = []
    real_drop = cache_eviction._drop_rows  # noqa: SLF001
    monkeypatch.setattr(
        cache_eviction,
        "_drop_rows",
        lambda directory, names: rewrites.append(len(names)) or real_drop(directory, names),
    )

    first = cache_eviction.evict(root, 10)

    assert 3 * SIZE <= first < 4 * SIZE  # the first chunk, whole, and then the clock says the budget is over
    assert len(_blobs(storage)) == 4
    assert len(_rows(storage)) == 4  # the rows of what the budget left are there: it has no blob without a row
    assert cache_eviction._accounts[root].written >= 1 << 60  # noqa: SLF001
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 1000.0)
    assert cache_eviction.evict(root, 10) >= 4 * SIZE
    assert _blobs(storage) == set()
    assert rewrites == [3, 3, 1]  # one rewrite for each chunk, not for each batch


def test_a_pass_that_is_out_of_budget_leaves_the_next_directory_alone(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its rows are not dropped, as the files would be left with no row: the first chunk is all a late pass makes."""
    for name in "ab":
        _fetch(source, tmp_path, name)
    other = _storage(tmp_path, CacheExpiry.TWELVE_HOURS)
    assert download_file(_url(source, "c"), tmp_path, CacheExpiry.TWELVE_HOURS, attempts=1).status == 200
    storage = _storage(tmp_path)
    for directory, age in ((storage, HOUR + 60), (other, HOUR)):
        for blob in _blobs(directory):
            _age(directory / blob, age)
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 0.5)
    ticks = itertools.count(1)
    monkeypatch.setattr(cache_eviction, "_monotonic", lambda: float(next(ticks)))
    root = storage.parent

    cache_eviction.evict(root, 10)

    assert _blobs(storage) == set()
    assert len(_blobs(other)) == len(_rows(other)) == 1  # nothing of it: no row dropped, no file left without one
    assert cache_eviction._accounts[root].written >= 1 << 60  # noqa: SLF001


def test_a_blob_that_was_fetched_again_between_the_scan_and_the_lock_keeps_its_row(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check of the files and the drop of their rows are one hold of the lock: a new copy has a new row."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    real = network._locked_across_processes  # noqa: SLF001

    def fetched_again_before_the_lock_is_taken(directory: Path, *, otherwise: str, wait: float | None = None) -> object:
        blob.write_bytes(_body(SIZE, "a"))  # a new modification time, as a fetch that replaced the blob leaves
        return real(directory, otherwise=otherwise, wait=wait)

    monkeypatch.setattr(network, "_locked_across_processes", fetched_again_before_the_lock_is_taken)

    assert _evict(tmp_path, limit=10) == 0

    assert blob.exists()
    assert _url(source, "a") in _rows(storage)


def test_the_limit_and_the_growth_that_asks_for_a_pass_count_the_blocks_of_the_disk(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A blob with the date beside it takes whole blocks, which is the room that a full disk is short of."""
    _fetch(source, tmp_path, "a", size=3000)
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a", 3000))
    on_disk = sum(cache_eviction._disk_bytes(path.stat()) for path in (blob, network._sidecar_of(blob)))  # noqa: SLF001
    _, blobs = cache_eviction._scan(storage)  # noqa: SLF001

    assert [candidate.size for candidate in blobs] == [on_disk]
    assert cache_eviction.disk_bytes_of(blob) == on_disk
    assert cache_eviction._accounts[storage.parent].written >= on_disk  # noqa: SLF001


def test_a_file_a_filesystem_has_not_allocated_yet_counts_by_its_length() -> None:
    """ZFS tells a file that was just written a block: the limit and the growth that asks for a pass would miss it."""
    assert cache_eviction._disk_bytes(SimpleNamespace(st_size=SIZE, st_blocks=1)) == SIZE  # ty: ignore[invalid-argument-type]  # noqa: SLF001


def test_what_a_chunk_kept_is_projected_back_and_taken_from_the_files_that_follow(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file that was used since the scan stays: the pass does not stop with the excess still there."""
    for name in "abc":
        _fetch(source, tmp_path, name)
    storage = _storage(tmp_path)
    blobs = {name: _blob_of(storage, _url(source, name)) for name in "abc"}
    for name, age in (("a", HOUR + 120), ("b", HOUR + 60), ("c", HOUR)):
        _age(blobs[name], age)
    real = cache_eviction._drop_rows_of  # noqa: SLF001
    used = []

    def a_is_used_before_its_chunk_is_looked_at(directory: Path, chunk: list[object]) -> object:
        if not used:
            used.append(1)
            blobs["a"].write_bytes(_body(SIZE, "a"))  # a new modification time
        return real(directory, chunk)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(cache_eviction, "_drop_rows_of", a_is_used_before_its_chunk_is_looked_at)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 2)

    assert cache_eviction.evict(storage.parent, 200_000) >= 2 * SIZE

    assert _blobs(storage) == {blobs["a"].name}


def test_a_directory_whose_metadata_cannot_be_changed_does_not_keep_the_pass_from_the_others(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its files are chosen first and would cover the excess: they are projected back and the others are chosen."""
    for name in "ab":
        _fetch(source, tmp_path, name)
    other = _storage(tmp_path, CacheExpiry.TWELVE_HOURS)
    for name in "cd":
        assert download_file(_url(source, name), tmp_path, CacheExpiry.TWELVE_HOURS, attempts=1).status == 200
    storage = _storage(tmp_path)
    for directory, age in ((storage, HOUR + 60), (other, HOUR)):
        for blob in _blobs(directory):
            _age(directory / blob, age)
    real = cache_eviction._drop_rows  # noqa: SLF001
    monkeypatch.setattr(
        cache_eviction, "_drop_rows", lambda directory, names: False if directory == storage else real(directory, names)
    )
    # the clock is past the budget from the start: the stuck chunk is no hold that counts, and the next one is made
    ticks = itertools.count(1)
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 0.5)
    monkeypatch.setattr(cache_eviction, "_monotonic", lambda: float(next(ticks)))
    events: list[str] = []
    real_rows = cache_eviction._drop_rows_of  # noqa: SLF001
    monkeypatch.setattr(cache_eviction, "_pause", lambda: events.append("pause"))
    monkeypatch.setattr(
        cache_eviction, "_drop_rows_of", lambda directory, chunk: events.append("rows") or real_rows(directory, chunk)
    )
    root = storage.parent

    assert cache_eviction.evict(root, 300_000) >= 2 * SIZE

    # the stuck directory held the lock for its load, so the next hold is after a pause
    assert events[:3] == ["rows", "pause", "rows"]
    assert len(_blobs(storage)) == 2  # nothing of it could be done
    assert _blobs(other) == set()
    assert cache_eviction._accounts[root].written < 1 << 60  # noqa: SLF001 -- a stuck directory asks for no pass


def test_a_directory_that_another_process_holds_is_not_projected_back(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The holder may be removing the same files: a pass that took too little is made up by the next one."""
    for name in "ab":
        _fetch(source, tmp_path, name)
    other = _storage(tmp_path, CacheExpiry.TWELVE_HOURS)
    for name in "cd":
        assert download_file(_url(source, name), tmp_path, CacheExpiry.TWELVE_HOURS, attempts=1).status == 200
    storage = _storage(tmp_path)
    for directory, age in ((storage, HOUR + 60), (other, HOUR)):
        for blob in _blobs(directory):
            _age(directory / blob, age)
    real = cache_eviction._drop_rows_of  # noqa: SLF001
    monkeypatch.setattr(
        cache_eviction,
        "_drop_rows_of",
        lambda directory, chunk: None if directory == storage else real(directory, chunk),
    )
    root = storage.parent

    assert cache_eviction.evict(root, 300_000) == 0

    assert len(_blobs(storage)) == len(_blobs(other)) == 2
    assert cache_eviction._accounts[root].written >= 1 << 60  # noqa: SLF001 -- and the next pass is asked for


def test_a_chunk_that_removed_nothing_is_a_hold_that_the_budget_and_the_pause_count(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows, handles open: chunk after chunk would rewrite the metadata back to back, past the budget."""
    storage = _five_old_blobs(source, tmp_path)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 2)
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 0.5)
    ticks = itertools.count(1)
    monkeypatch.setattr(cache_eviction, "_monotonic", lambda: float(next(ticks)))
    rewrites: list[int] = []
    real_drop = cache_eviction._drop_rows  # noqa: SLF001
    monkeypatch.setattr(
        cache_eviction,
        "_drop_rows",
        lambda directory, names: rewrites.append(len(names)) or real_drop(directory, names),
    )
    monkeypatch.setattr(cache_eviction, "_unlink_batch", lambda _directory, _group: 0)
    root = storage.parent

    assert cache_eviction.evict(root, 10) == 0

    assert rewrites == [2]
    assert cache_eviction._accounts[root].written < 1 << 60  # noqa: SLF001 -- it did nothing, so it asks for nothing


def test_what_another_process_removed_first_is_taken_and_not_taken_again(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two workers that start together over a lowered limit would remove twice the excess."""
    storage = _five_old_blobs(source, tmp_path, "abcd")
    names = sorted(_blobs(storage), key=lambda name: (storage / name).stat().st_mtime)
    real = cache_eviction._drop_rows_of  # noqa: SLF001
    gone = []

    def the_oldest_two_are_removed_by_another_process(directory: Path, chunk: list[object]) -> object:
        if not gone:
            for name in names[:2]:
                (storage / name).unlink()
                gone.append(name)
        return real(directory, chunk)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(cache_eviction, "_drop_rows_of", the_oldest_two_are_removed_by_another_process)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 2)

    # the excess is the oldest two: the other process has taken them, and the pass has nothing more to take
    assert cache_eviction.evict(storage.parent, 300_000) < 3 * SIZE

    assert len(_blobs(storage)) >= 2


def test_a_hold_that_rewrote_the_metadata_counts_although_the_unlink_then_found_the_directory_held(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pause before the first unlink lets another process in: the rewrite is a hold that the budget counts."""
    storage = _five_old_blobs(source, tmp_path, "abcd")
    other = _storage(tmp_path, CacheExpiry.TWELVE_HOURS)
    assert download_file(_url(source, "e"), tmp_path, CacheExpiry.TWELVE_HOURS, attempts=1).status == 200
    for blob in _blobs(other):
        _age(other / blob, HOUR - 60)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 2)
    monkeypatch.setattr(cache_eviction, "PASS_BUDGET_SECONDS", 0.5)
    ticks = itertools.count(1)
    monkeypatch.setattr(cache_eviction, "_monotonic", lambda: float(next(ticks)))
    monkeypatch.setattr(cache_eviction, "_unlink_batch", lambda _directory, _group: None)
    rewrites: list[int] = []
    real_drop = cache_eviction._drop_rows  # noqa: SLF001
    monkeypatch.setattr(
        cache_eviction,
        "_drop_rows",
        lambda directory, names: rewrites.append(len(names)) or real_drop(directory, names),
    )

    cache_eviction.evict(storage.parent, 10)

    assert rewrites == [2]  # the directory is held after its rewrite; the next chunk is the budget's to refuse


def test_a_pass_lets_go_of_the_lock_for_a_moment_before_each_hold_but_the_first(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A thread that waits is not served before the one that lets go takes the lock again, whatever it does next."""
    storage = _five_old_blobs(source, tmp_path)
    monkeypatch.setattr(cache_eviction, "REMOVAL_BATCH", 2)
    monkeypatch.setattr(cache_eviction, "ROWS_PER_REWRITE", 3)
    events: list[str] = []
    real_drop = cache_eviction._drop_rows_of  # noqa: SLF001
    real_unlink = cache_eviction._unlink_batch  # noqa: SLF001
    monkeypatch.setattr(cache_eviction, "_pause", lambda: events.append("pause"))
    monkeypatch.setattr(cache_eviction, "_drop_rows_of", lambda *args: events.append("rows") or real_drop(*args))
    monkeypatch.setattr(cache_eviction, "_unlink_batch", lambda *args: events.append("unlink") or real_unlink(*args))

    cache_eviction.evict(storage.parent, 10)

    assert [event for event in events if event != "pause"] == ["rows", "unlink", "unlink", "rows", "unlink"]
    assert events[0] == "rows"
    # a hold is always preceded by a pause, the first of the pass excepted
    assert all(before == "pause" for before, event in itertools.pairwise(events) if event != "pause")


def test_what_the_files_take_is_what_they_take_on_the_disk() -> None:
    """A file of 3 kB takes a block of 4 kB, and each date beside it another: 40,000 of them are 346 MB, not 140."""
    assert cache_eviction._disk_bytes(SimpleNamespace(st_size=3000, st_blocks=8)) == 4096  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    assert cache_eviction._disk_bytes(SimpleNamespace(st_size=3000)) == 3000  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    # a mount that leaves the blocks at 0 (FUSE) is no mount whose files take nothing
    assert cache_eviction._disk_bytes(SimpleNamespace(st_size=3000, st_blocks=0)) == 3000  # ty: ignore[invalid-argument-type]  # noqa: SLF001


def test_the_note_of_a_listing_that_was_not_kept_does_not_wait_for_the_lock_of_the_cache_directories() -> None:
    """It is made on the thread of fsspec's event loop, where a wait stops every download of the process."""
    done = threading.Event()

    def note() -> None:
        network._note_listing_not_stored(Path("/nowhere"), sqlite3.OperationalError("database or disk is full"))  # noqa: SLF001
        done.set()

    with network._cache_dir_lock:  # noqa: SLF001
        thread = threading.Thread(target=note, daemon=True)
        thread.start()
        assert done.wait(5)
    thread.join(5)


def test_a_retry_of_the_store_makes_no_pass_and_no_stand_in_directory(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It runs on the event loop of fsspec: one open, and what it meets is a minute without listings."""
    for name in "abc":
        _fetch(source, tmp_path, name)
    limits.register(tmp_path, cache_max_bytes=150_000)
    monkeypatch.setattr(network, "ListingStore", _full())
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path)
    assert cache._store is None  # noqa: SLF001
    passes: list[Path] = []
    monkeypatch.setattr(cache_eviction, "evict_when_asked", lambda root, _limit: passes.append(root))
    network._full_pass_asked_until.clear()  # noqa: SLF001
    monkeypatch.setattr(network, "ListingStore", _full())  # no room again: the error that asks for a pass
    cache._retry_open_at = 0.0  # noqa: SLF001

    assert cache.get("http://example.invalid/a/") is None

    assert passes == []
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001
    assert cache._retry_open_at > time.monotonic()  # noqa: SLF001


def test_a_directory_that_exists_and_takes_no_file_is_not_emptied_again_for_every_download(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No inodes or quota left: the directory is used, and the pass is asked for once a minute, not by each thread."""
    limits.register(tmp_path, cache_max_bytes=10**9)
    _refuse_the_directory(monkeypatch, times=100)
    passes: list[Path] = []
    monkeypatch.setattr(cache_eviction, "evict_when_asked", lambda root, _limit: passes.append(root))

    for index in range(5):
        # a new filesystem for each, as a new thread has
        NetworkFilesystemManager._get_filesystems().clear()  # noqa: SLF001
        assert download_file(_url(source, f"e{index}"), tmp_path, TTL, attempts=1).status == 200

    assert len(passes) == 1


def test_the_pass_a_full_directory_asks_for_is_made_without_the_lock_of_the_cache_directories(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lock is reentrant: a pass made under it would keep every other thread out for all its batches."""
    limits.register(tmp_path, cache_max_bytes=10**9)
    _refuse_the_directory(monkeypatch, times=100)
    got: list[bool] = []

    def pass_in_which_another_thread_wants_the_lock(_root: Path, _limit: int) -> None:
        def other() -> None:
            got.append(network._cache_dir_lock.acquire(timeout=5))  # noqa: SLF001
            if got[-1]:
                network._cache_dir_lock.release()  # noqa: SLF001

        thread = threading.Thread(target=other, daemon=True)
        thread.start()
        thread.join(10)

    monkeypatch.setattr(cache_eviction, "evict_when_asked", pass_in_which_another_thread_wants_the_lock)

    assert download_file(_url(source, "a"), tmp_path, TTL, attempts=1).status == 200

    assert got == [True]


def test_a_blob_that_was_fetched_again_while_the_rows_were_written_is_not_removed(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A process that did not get the lock file replaces the blob after the check: the unlink looks again."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    real = cache_eviction._drop_rows  # noqa: SLF001

    def and_then_the_blob_is_replaced(directory: Path, names: set[str]) -> bool:
        result = real(directory, names)
        replacement = blob.with_name(blob.name + ".new")
        replacement.write_bytes(_body(SIZE, "a"))
        replacement.replace(blob)
        return result

    monkeypatch.setattr(cache_eviction, "_drop_rows", and_then_the_blob_is_replaced)

    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


def test_a_blob_that_is_gone_the_moment_it_was_fetched_is_fetched_again_and_not_a_404(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unlink of a pass that checked the file before it was replaced: the answer is the file, not a 404."""
    real = network._open_blob  # noqa: SLF001
    taken: list[int] = []

    def gone_once(blob: Path, mode: str) -> object:
        if not taken:
            taken.append(1)
            blob.unlink()
        return real(blob, mode)

    monkeypatch.setattr(network, "_open_blob", gone_once)

    file = download_file(_url(source, "a"), tmp_path, TTL, attempts=1)

    assert (file.status, file.content.getvalue()) == (200, _body(SIZE, "a"))
    assert taken == [1]


def test_a_process_forked_in_the_middle_of_a_pass_makes_its_own_passes(tmp_path: Path) -> None:
    """The thread that would end the pass is not in the child: no pass is due again: the limit would be off."""
    root = tmp_path / "fsspec"
    assert cache_eviction.pass_is_due(root, 10, now=100.0)  # running, as in the parent at the fork
    cache_eviction._lock.acquire()  # noqa: SLF001 -- held by a thread of the parent, which the child has not
    try:
        cache_eviction._after_fork_in_child()  # noqa: SLF001
        assert cache_eviction._lock.acquire(timeout=1)  # noqa: SLF001
        cache_eviction._lock.release()  # noqa: SLF001
    finally:
        with contextlib.suppress(RuntimeError):
            cache_eviction._lock.release()  # noqa: SLF001
    assert cache_eviction.pass_is_due(root, 10, now=100.0 + 1e6, asked=True)


def test_a_held_copy_that_is_to_be_replaced_is_in_use_while_the_new_one_is_fetched(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A provider that falls back to it where the host is down must find it: a pass in between does not take it."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)
    url = _url(source, "a")
    source.shutdown()  # the host is down, as it is where a provider relies on the copy it holds
    source.server_close()

    with contextlib.suppress(Exception):
        download_file(url, tmp_path, TTL, attempts=1, refetch_before=time.time() + 1000)

    assert time.time() - network._sidecar_of(blob).stat().st_mtime < 60  # noqa: SLF001
    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


def test_a_copy_that_a_provider_asks_whether_it_holds_is_in_use_from_then_on(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The next thing it does may be a pass, and it depends on what it was told is there."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)

    assert network.cached_copy_is_held(_url(source, "a"), tmp_path, TTL)

    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


def test_a_store_that_failed_is_not_asked_again_at_each_directory_for_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database that stays locked fails after 60 s each time, on the thread where every download waits."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    store = cache._store  # noqa: SLF001
    assert store is not None
    asked: list[object] = []

    def locked(key: object, *_args: object) -> None:
        asked.append(key)
        message = "database is locked"
        raise sqlite3.OperationalError(message)

    monkeypatch.setattr(store, "set", locked)
    monkeypatch.setattr(store, "get", locked)

    for index in range(5):
        cache[f"http://example.invalid/{index}/"] = [{"name": "x", "type": "file", "size": 1}]
    assert len(asked) == 1
    assert cache._retry_open_at is not None  # noqa: SLF001

    # and the same for a store that is read before it is written
    other = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "other")
    store = other._store  # noqa: SLF001
    assert store is not None
    asked.clear()
    monkeypatch.setattr(store, "get", locked)
    for index in range(5):
        assert other.get(f"http://example.invalid/{index}/") is None
    assert len(asked) == 1


def test_the_time_of_a_copy_a_provider_asks_for_is_a_use_of_it(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """`meteofrance/observation` serves the copy it was told is held where the new one does not arrive."""
    _fetch(source, tmp_path, "a")
    storage = _storage(tmp_path)
    blob = _blob_of(storage, _url(source, "a"))
    _age(blob, HOUR)

    assert network.cached_file_time(_url(source, "a"), tmp_path, TTL) is not None

    assert _evict(tmp_path, limit=10) == 0
    assert blob.exists()


def test_the_listings_store_and_the_registration_of_a_full_directory_ask_for_one_pass_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A thread each (and a directory of each expiry) would scan the whole cache again on a server that is degraded."""
    passes: list[Path] = []
    monkeypatch.setattr(cache_eviction, "evict_when_asked", lambda root, _limit: passes.append(root))

    for _ in range(3):
        network._ask_for_a_pass(tmp_path / "fsspec", 10)  # noqa: SLF001

    assert passes == [tmp_path / "fsspec"]


def test_a_listing_that_is_forgotten_while_the_store_is_dropped_is_forgotten(tmp_path: Path) -> None:
    """The listing of a folder that is gone must not come back when the store does."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    store = cache._store  # noqa: SLF001
    assert store is not None
    cache._drop_the_store(store, sqlite3.OperationalError("database is locked"))  # noqa: SLF001
    assert cache._store is None  # noqa: SLF001

    network._drop_cached_listing(SimpleNamespace(dircache=cache), "http://example.invalid/a/")  # ty: ignore[invalid-argument-type]  # noqa: SLF001

    cache._retry_open_at = 0.0  # noqa: SLF001
    assert cache.get("http://example.invalid/a/") is None


def test_a_listing_that_cannot_be_forgotten_for_a_store_that_does_not_open_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """No row is kept without a word: the warning of `_drop_cached_listing` says it."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    store = cache._store  # noqa: SLF001
    assert store is not None
    cache._drop_the_store(store, sqlite3.OperationalError("database is locked"))  # noqa: SLF001
    monkeypatch.setattr(network, "ListingStore", _full("database is locked"))

    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.network"):
        network._drop_cached_listing(SimpleNamespace(dircache=cache), "http://example.invalid/a/")  # ty: ignore[invalid-argument-type]  # noqa: SLF001  # noqa: SLF001

    assert any("Could not drop the cached listing" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize(
    ("method", "call", "answer"),
    [
        ("clear", lambda cache: cache.clear(), None),
        ("count", len, 0),
        ("keys", list, []),
    ],
    ids=["clear", "len", "iter"],
)
def test_a_store_that_cannot_be_used_is_empty_and_no_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, call: Callable, answer: object
) -> None:
    """`get`, `__setitem__` and `__delitem__` were best effort, and these raised (GH-4975)."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]

    def fail(_self: object) -> None:
        msg = "attempt to write a readonly database"
        raise sqlite3.OperationalError(msg)

    monkeypatch.setattr(ListingStore, method, fail)

    assert call(cache) == answer
    assert cache._store is None  # noqa: SLF001


def test_clearing_a_store_that_is_dropped_opens_it_again_and_clears_it(tmp_path: Path) -> None:
    """What is to be forgotten does not wait out the minute a failed store is left alone for."""
    cache = FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    cache["http://example.invalid/a/"] = [{"name": "x", "type": "file", "size": 1}]
    store = cache._store  # noqa: SLF001
    assert store is not None
    cache._drop_the_store(store, sqlite3.OperationalError("database is locked"))  # noqa: SLF001

    cache.clear()

    assert cache.get("http://example.invalid/a/") is None
    assert len(cache) == 0


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
def test_a_child_forked_while_another_thread_holds_a_lock_of_the_cache_can_take_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lock held at the fork is held for good in the child, which has not the thread that holds it (GH-4975)."""
    locks = [
        (network, "_cache_dir_fallback_lock"),
        (network, "_legacy_cleanup_lock"),
        (network, "_cache_dir_lock"),
        (network, "_listing_told_lock"),
        (network, "_unreadable_lock"),
        (readiness, "_probe_lock"),
        (limits, "_lock"),
        (settings_module, "_temporary_cache_dir_lock"),
        (fetch_ahead, "_host_slots_lock"),
    ]
    monkeypatch.setattr(readiness, "_probing", True)
    monkeypatch.setattr(fetch_ahead, "_host_slots", {"host.invalid": threading.BoundedSemaphore(1)})
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        taken = [getattr(module, name) for module, name in locks]
        for lock in taken:
            lock.acquire()
        held.set()
        release.wait(60)
        for lock in taken:
            lock.release()

    thread = threading.Thread(target=hold, daemon=True)
    thread.start()
    assert held.wait(10)
    try:
        pid = os.fork()
        if pid == 0:  # pragma: no cover - the child
            status = 1
            try:
                stuck = [name for module, name in locks if not getattr(module, name).acquire(timeout=2)]
                status = 2 if stuck or readiness._probing or fetch_ahead._host_slots else 0  # noqa: SLF001
            finally:
                os._exit(status)
        _, status = os.waitpid(pid, 0)
    finally:
        release.set()
        thread.join(10)

    assert os.waitstatus_to_exitcode(status) == 0


# -- a listings store that another connection holds locked (GH-4986)

_ENTRY = [{"name": "x", "type": "file", "size": 1}]


def _listings(root: Path) -> FileDirCache:
    return FileDirCache(3600.0, use_listings_cache=True, listings_cache_location=root)


def _the_minute_is_over(location: Path) -> None:
    network._listing_stores_locked[location] = time.monotonic()  # noqa: SLF001


def _refused_with(code: int | None, message: str = "refused") -> Callable:
    """Stand in for `ListingStore`: raise the error SQLite raises with `code` (`None`: an error with no code)."""

    def make(*_args: object, **_kwargs: object) -> object:
        error = sqlite3.OperationalError(message)
        if code is not None:
            error.sqlite_errorcode = code
        raise error

    return make


def test_a_locked_listings_store_leaves_the_file_cache_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A lock is no directory that cannot be used: no listings for a minute, and no temporary directory for good."""
    monkeypatch.setattr(listing_cache, "_BUSY_TIMEOUT", 0.2)
    root = tmp_path / "cache"
    _listings(root)["http://example.invalid/a/"] = _ENTRY
    database = root / "3600.0" / listing_cache.STORE_FILENAME
    holder = sqlite3.connect(database, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    opened: list[dict] = []
    real = network.ListingStore

    def counting(path: Path, **kwargs: float) -> ListingStore:
        opened.append(kwargs)
        return real(path, **kwargs)

    monkeypatch.setattr(network, "ListingStore", counting)
    try:
        with caplog.at_level(logging.DEBUG, logger="wetterdienst.util.network"):
            first = _listings(root)
            # within the minute nothing opens it, and so nothing waits for it
            second = _listings(root)
            assert second.get("http://example.invalid/a/") is None
            assert opened == [{}]
            # a minute later it is asked again, with a short wait, and again the minute after
            for _ in range(2):
                _the_minute_is_over(database.parent)
                first._retry_open_at = 0.0  # noqa: SLF001
                assert first.get("http://example.invalid/a/") is None
            assert opened[1:] == [{"open_timeout": network._LOCKED_RETRY_TIMEOUT}] * 2  # noqa: SLF001
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    assert network._cache_dir_fallbacks == {}  # noqa: SLF001
    warnings = [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "locked or busy" in warnings[0]

    # the lock is gone: the store is back, and waits the busy timeout again for what it does
    _the_minute_is_over(database.parent)
    again = _listings(root)
    assert again.get("http://example.invalid/a/") == _ENTRY
    assert network._listing_stores_locked == {}  # noqa: SLF001
    with again._store._use() as conn:  # noqa: SLF001
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 200


@pytest.mark.parametrize(
    "code",
    [sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_BUSY | (1 << 8), sqlite3.SQLITE_LOCKED | (1 << 8)],
    ids=["busy", "locked", "busy-recovery", "locked-shared-cache"],
)
def test_busy_and_locked_are_told_by_their_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    """The extended codes too, whatever the message says."""
    monkeypatch.setattr(network, "ListingStore", _refused_with(code))

    cache = _listings(tmp_path / "cache")

    assert cache._store is None  # noqa: SLF001
    assert cache._retry_open_at is not None  # noqa: SLF001
    assert network._cache_dir_fallbacks == {}  # noqa: SLF001


@pytest.mark.parametrize(
    "code",
    [sqlite3.SQLITE_IOERR, sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_READONLY, sqlite3.SQLITE_PROTOCOL, None],
    ids=["ioerr", "cantopen", "readonly", "protocol", "no-code"],
)
def test_every_other_failure_to_open_the_store_still_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int | None
) -> None:
    """With room on the volume, the stand-in directory, as before, also where the message says `locked`."""
    root = tmp_path / "cache"
    real = network.ListingStore
    refused = _refused_with(code, "database is locked")

    def refused_in_the_cache_directory(path: Path, **kwargs: float) -> object:
        return refused() if path.is_relative_to(root) else real(path, **kwargs)

    monkeypatch.setattr(network, "ListingStore", refused_in_the_cache_directory)

    cache = _listings(root)

    assert network._cache_dir_fallbacks.keys() == {root}  # noqa: SLF001
    assert cache.cache_location is not None
    assert not cache.cache_location.is_relative_to(root)


def _held(database: Path) -> sqlite3.Connection:
    holder = sqlite3.connect(database, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    return holder


def _noting_opens(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    opened: list[dict] = []
    real = network.ListingStore

    def counting(path: Path, **kwargs: float) -> ListingStore:
        opened.append(kwargs)
        return real(path, **kwargs)

    monkeypatch.setattr(network, "ListingStore", counting)
    return opened


def test_a_lock_met_by_an_open_store_is_waited_for_briefly_when_it_is_opened_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not only a lock met at the open: a write that waited it out is not followed by an open that does too."""
    monkeypatch.setattr(listing_cache, "_BUSY_TIMEOUT", 0.2)
    root = tmp_path / "cache"
    cache = _listings(root)
    opened = _noting_opens(monkeypatch)
    holder = _held(root / "3600.0" / listing_cache.STORE_FILENAME)
    try:
        cache["http://example.invalid/a/"] = _ENTRY
        assert cache._store is None  # noqa: SLF001
        # within the minute no other `FileDirCache` opens it either
        assert _listings(root).get("http://example.invalid/a/") is None
        assert opened == []
        _the_minute_is_over(root / "3600.0")
        cache._retry_open_at = 0.0  # noqa: SLF001
        assert cache.get("http://example.invalid/a/") is None
        assert opened == [{"open_timeout": network._LOCKED_RETRY_TIMEOUT}]  # noqa: SLF001
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_the_listings_of_another_expiry_are_not_waited_for_in_full_once_one_was_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file system that cannot lock holds one request for the busy timeout, not one for each expiry."""
    monkeypatch.setattr(network, "ListingStore", _refused_with(sqlite3.SQLITE_BUSY))
    _listings(tmp_path / "cache")
    asked: list[dict] = []

    def noting(_path: Path, **kwargs: float) -> None:
        asked.append(kwargs)
        _refused_with(sqlite3.SQLITE_BUSY)()

    monkeypatch.setattr(network, "ListingStore", noting)

    FileDirCache(300.0, use_listings_cache=True, listings_cache_location=tmp_path / "cache")
    FileDirCache(300.0, use_listings_cache=True, listings_cache_location=tmp_path / "other")

    assert asked == [{"open_timeout": network._LOCKED_RETRY_TIMEOUT}, {}]  # noqa: SLF001


def test_the_listings_forgotten_while_the_store_is_locked_try_it_once_and_warn_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A walk that forgets many listings waits for the lock once a minute, and the log has one line of it."""
    monkeypatch.setattr(listing_cache, "_BUSY_TIMEOUT", 0.2)
    root = tmp_path / "cache"
    _listings(root)["http://example.invalid/a/"] = _ENTRY
    holder = _held(root / "3600.0" / listing_cache.STORE_FILENAME)
    try:
        with caplog.at_level(logging.DEBUG, logger="wetterdienst.util.network"):
            cache = _listings(root)
            opened = _noting_opens(monkeypatch)
            for _ in range(5):
                network._drop_cached_listing(SimpleNamespace(dircache=cache), "http://example.invalid/a/")  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    assert len(opened) == 1
    warnings = [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]
    assert len(warnings) == 1, warnings
    # the lock is gone and the minute is over: the listing can be forgotten
    network._listing_stores_tried_early.clear()  # noqa: SLF001
    network._drop_cached_listing(SimpleNamespace(dircache=cache), "http://example.invalid/a/")  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    assert cache.get("http://example.invalid/a/") is None


def test_a_lock_met_while_a_listing_is_forgotten_is_told_and_not_waited_for_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A store that is open meets a writer's lock at the delete first: reads go on in WAL."""
    monkeypatch.setattr(listing_cache, "_BUSY_TIMEOUT", 0.2)
    root = tmp_path / "cache"
    cache = _listings(root)
    cache["http://example.invalid/a/"] = _ENTRY
    holder = sqlite3.connect(root / "3600.0" / listing_cache.STORE_FILENAME, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    opened = _noting_opens(monkeypatch)
    try:
        with caplog.at_level(logging.DEBUG, logger="wetterdienst.util.network"):
            for _ in range(4):
                network._drop_cached_listing(SimpleNamespace(dircache=cache), "http://example.invalid/a/")  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    # the delete that met it, and one early try to open the store again
    assert opened == [{"open_timeout": network._LOCKED_RETRY_TIMEOUT}]  # noqa: SLF001
    warnings = [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]
    assert len(warnings) == 1, warnings
    assert "locked or busy" in warnings[0]


def test_every_cache_of_a_locked_store_waits_out_the_minute_another_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One try a minute for the process, not one for each thread's `FileDirCache`."""
    monkeypatch.setattr(network, "ListingStore", _refused_with(sqlite3.SQLITE_BUSY))
    caches = [_listings(tmp_path / "cache") for _ in range(3)]
    asked: list[int] = []

    def noting(*_args: object, **_kwargs: object) -> None:
        asked.append(1)
        _refused_with(sqlite3.SQLITE_BUSY)()

    monkeypatch.setattr(network, "ListingStore", noting)
    _the_minute_is_over(tmp_path / "cache" / "3600.0")
    for cache in caches:
        cache._retry_open_at = 0.0  # noqa: SLF001
        assert cache.get("http://example.invalid/a/") is None

    assert len(asked) == 1


def test_an_old_lock_does_not_shorten_the_wait_of_another_expiry_where_a_store_has_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file system that has locked once can lock: the other expiry waits the busy timeout as ever."""
    root = tmp_path / "cache"
    _listings(root)
    network._note_listings_locked(root / "300.0")  # noqa: SLF001
    opened = _noting_opens(monkeypatch)

    FileDirCache(43200.0, use_listings_cache=True, listings_cache_location=root)

    assert opened == [{}]


@pytest.mark.parametrize("volume_full", [False, True], ids=["to the cache", "into memory, the volume full"])
def test_a_copy_that_is_being_replaced_is_kept_however_long_the_new_one_takes(
    tmp_path: Path, *, volume_full: bool
) -> None:
    """A pass during a slow fetch leaves the old copy for a caller to fall back to where the fetch breaks (GH-4973)."""
    asked = threading.Semaphore(0)
    send = threading.Semaphore(0)
    requests = []

    class Slow(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            if len(requests) == 1:
                self.wfile.write(b"a" * 1000)
                return
            # one piece for each time the test asks for one, and the connection closed after the second
            for _ in range(2):
                asked.release()
                send.acquire(timeout=20)
                self.wfile.write(b"b" * 10)
                self.wfile.flush()
            self.close_connection = True

        def log_message(self, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/file"
    try:
        download_file(url, tmp_path, TTL, attempts=1)
        storage = _storage(tmp_path)
        blob = _blob_of(storage, url)
        if volume_full:
            network._note_cache_unwritable(storage, OSError(errno.ENOSPC, "No space left on device"))  # noqa: SLF001
        files = []
        fetch = threading.Thread(
            target=lambda: files.append(download_file(url, tmp_path, TTL, attempts=1, refetch_before=time.time() + 60)),
            daemon=True,
        )
        fetch.start()
        assert asked.acquire(timeout=20)
        # as long ago as a fetch that has gone on for an hour
        _age(blob, HOUR)
        sidecar = network._sidecar_of(blob)  # noqa: SLF001
        send.release()
        assert asked.acquire(timeout=20)
        deadline = time.monotonic() + 10
        while time.time() - sidecar.stat().st_mtime > 60 and time.monotonic() < deadline:
            time.sleep(0.01)
        _evict(tmp_path, 1)
        send.release()
        fetch.join(30)
        assert not fetch.is_alive()
    finally:
        server.shutdown()
        server.server_close()
    assert isinstance(files[0].content, Exception)
    assert blob.read_bytes() == b"a" * 1000
    assert url in _rows(storage)
