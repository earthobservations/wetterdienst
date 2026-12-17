# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A cache that a crash, a time and a full disk have left alone is still a cache (GH-4855).

Three faults of a server that runs for weeks: a metadata file that is empty or cut short failed every download of its
TTL for good; expired files were swept once per process, so a name that changes every run was kept until a restart; and
a volume that could not take the body of a download failed a request the server had answered.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import ssl
import subprocess
import sys
import textwrap
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.util import network
from wetterdienst.util.network import (
    NetworkFilesystemManager,
    _LockedWholeFileCacheFileSystem,
    download_file,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

BODY = b"payload " * 64


class _Source(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.server.hits[self.path] += 1  # ty: ignore[unresolved-attribute]
        if self.path.startswith("/missing"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = BODY + self.path.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        """Keep the test output free of the access log."""


@pytest.fixture
def source() -> Iterator[ThreadingHTTPServer]:
    """Serve a small body for every path, and a 404 for `/missing...`."""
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
    """Forget what the process knows of its directories, and the filesystems it built."""
    for table in (network._swept_dirs, network._cache_dirs_unwritable_until):  # noqa: SLF001
        table.clear()
    for names in (network._damaged_metadata_told, network._cache_unwritable_told):  # noqa: SLF001
        names.clear()
    network.HTTPFileSystem.clear_instance_cache()
    _LockedWholeFileCacheFileSystem.clear_instance_cache()
    NetworkFilesystemManager._get_filesystems().clear()  # noqa: SLF001
    network._bypassed.__dict__.clear()  # noqa: SLF001


@pytest.fixture(autouse=True)
def _fresh_state() -> Iterator[None]:
    """Let each test meet a process that has swept, warned and failed nothing yet, and leave none of it behind."""
    _forget_state()
    yield
    _forget_state()


def _url(server: ThreadingHTTPServer, path: str) -> str:
    return f"http://127.0.0.1:{server.server_port}{path}"


def _storage(cache_dir: Path, ttl: CacheExpiry) -> Path:
    from pathlib import Path  # noqa: PLC0415

    filesystem = NetworkFilesystemManager.get(cache_dir=cache_dir, cache_expiry=ttl, cache_disable=False)
    return Path(filesystem.storage[-1])


def _in_another_thread(call: Callable[[], object]) -> object:
    """Run `call` where this thread's registry of filesystems is empty: the view of a process that has just started."""
    outcome: dict[str, object] = {}

    def run() -> None:
        try:
            outcome["value"] = call()
        except BaseException as error:  # noqa: BLE001
            outcome["error"] = error

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]  # ty: ignore[invalid-raise]
    return outcome.get("value")


_FRESH_PROCESS = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path
    from wetterdienst.metadata.cache import CacheExpiry
    from wetterdienst.util.network import download_file
    cache, ttl, *urls = sys.argv[1:]
    out = []
    for url in urls:
        file = download_file(url, Path(cache), CacheExpiry[ttl])
        out.append([file.status, file.from_cache, len(file.content.getvalue())])
    print(json.dumps(out))
    """
)


def _in_another_process(cache_dir: Path, ttl: CacheExpiry, *urls: str) -> list[list[int]]:
    """Download in a process of its own, which has read nothing of the directory before, and give what it saw."""
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", _FRESH_PROCESS, str(cache_dir), ttl.name, *urls],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env={**os.environ, "WD_CACHE_DISABLE": "false"},
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


# -- the metadata file, damaged


@pytest.mark.parametrize(
    "damage",
    [b"", b'{"http://x": {"fn": ', b"[]", b'{"a": 1}', b"\xff\xfe\x00 not text", b"null"],
    ids=["empty", "cut-short", "list", "entry-not-a-table", "not-text", "null"],
)
def test_a_damaged_metadata_file_is_an_empty_one_and_the_next_save_replaces_it(
    source: ThreadingHTTPServer, tmp_path: Path, damage: bytes
) -> None:
    """Every download of the directory failed with `JSONDecodeError`, in every process, until the file was deleted."""
    first, second = _url(source, "/first.txt"), _url(source, "/second.txt")
    assert download_file(first, tmp_path, CacheExpiry.ONE_HOUR).status == 200
    (metadata,) = tmp_path.rglob("cache")
    metadata.write_bytes(damage)

    # a process that starts on the damaged file: it neither fails nor refuses the files the file named
    answer = _in_another_process(tmp_path, CacheExpiry.ONE_HOUR, first, second)
    assert [row[0] for row in answer] == [200, 200]
    assert answer[1][1] is False
    # the save of the fetch replaced the file with a readable one that names what was fetched since
    named = json.loads(metadata.read_text(encoding="utf-8"))
    assert {entry["original"] for entry in named.values()} >= {first, second}
    # and a second process now reads both from the cache
    assert [row[1] for row in _in_another_process(tmp_path, CacheExpiry.ONE_HOUR, first, second)] == [True, True]


def test_a_damaged_metadata_file_is_told_once_where_it_is_met_by_many_loads(
    source: ThreadingHTTPServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """One line for a file, not one for each thread's filesystem that loads it."""
    url = _url(source, "/one.txt")
    download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    (metadata,) = tmp_path.rglob("cache")
    metadata.write_bytes(b"")
    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.network"):
        for index in range(3):
            _in_another_thread(
                lambda index=index: download_file(_url(source, f"/n{index}.txt"), tmp_path, CacheExpiry.ONE_HOUR)
            )
            metadata.write_bytes(b"")
    told = [record for record in caplog.records if "cannot be read" in record.getMessage()]
    assert len(told) == 1


def test_a_damaged_metadata_file_in_this_process_is_healed_by_a_filesystem_that_was_built_on_it(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The build of a filesystem (fsspec's own load, before this module changes anything) reads the file too."""
    url = _url(source, "/built.txt")
    download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    (metadata,) = tmp_path.rglob("cache")
    metadata.write_bytes(b'{"http')
    file = _in_another_thread(lambda: download_file(url, tmp_path, CacheExpiry.ONE_HOUR))
    assert file.status == 200  # ty: ignore[unresolved-attribute]
    json.loads(metadata.read_text(encoding="utf-8"))


# -- the sweep, again


def _backdate(storage: Path, seconds: float) -> None:
    """Make every entry of the directory and every blob `seconds` older, which is all an older cache is."""
    metadata_path = storage / "cache"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    for detail in metadata.values():
        detail["time"] -= seconds
        blob = storage / detail["fn"]
        when = blob.stat().st_mtime - seconds
        os.utime(blob, (when, when))
        sidecar = blob.with_name(blob.name + network._SIDECAR_SUFFIX)  # noqa: SLF001
        if sidecar.exists():
            os.utime(sidecar, (when, when))
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")


def _blobs(storage: Path) -> list[Path]:
    return sorted(path for path in storage.iterdir() if path.suffix == "" and path.name not in {"cache", ".last-used"})


def test_expired_files_of_a_process_that_goes_on_are_swept_once_the_interval_is_over(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A name that changes with every run (MOSMIX, DMO, alerts) was kept until the process restarted."""
    ttl = CacheExpiry.FIVE_MINUTES
    for index in range(8):
        download_file(_url(source, f"/run{index}.kml"), tmp_path, ttl)
    storage = _storage(tmp_path, ttl)
    assert len(_blobs(storage)) == 8

    # two hours later, in the clock of the files and the clock of the sweeps both
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 7200)
    # the interval is not over: the next download is no reason to sweep
    download_file(_url(source, "/before.kml"), tmp_path, ttl)
    assert len(_blobs(storage)) == 9

    for key in network._swept_dirs:  # noqa: SLF001
        network._swept_dirs[key] = time.monotonic() - 1  # noqa: SLF001
    download_file(_url(source, "/after.kml"), tmp_path, ttl)

    assert len(_blobs(storage)) == 2
    named = {entry["original"] for entry in json.loads((storage / "cache").read_text(encoding="utf-8")).values()}
    assert named == {_url(source, "/before.kml"), _url(source, "/after.kml")}


def test_the_sweep_is_asked_again_after_the_ttl_and_an_hour_at_least_and_not_by_every_download(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The question is the next time due, and nothing of the sweep is done for a download before it."""
    swept: list[float] = []
    original = _LockedWholeFileCacheFileSystem.clear_expired_cache

    def counting(self: _LockedWholeFileCacheFileSystem, expiry_time: float | None = None) -> None:
        swept.append(expiry_time or 0)
        original(self, expiry_time=expiry_time)

    monkeypatch.setattr(_LockedWholeFileCacheFileSystem, "clear_expired_cache", counting)
    for ttl, floor in (
        (CacheExpiry.FIVE_MINUTES, 3600.0),
        (CacheExpiry.TWELVE_HOURS, float(CacheExpiry.TWELVE_HOURS.value)),
    ):
        swept.clear()
        network._swept_dirs.clear()  # noqa: SLF001
        for index in range(20):
            download_file(_url(source, f"/{ttl.name}{index}.txt"), tmp_path, ttl)
        assert swept == [ttl.value]
        (due,) = (value for key, value in network._swept_dirs.items() if ttl.name in key)  # noqa: SLF001
        assert due - time.monotonic() == pytest.approx(floor, abs=60)


def test_the_files_of_an_infinite_ttl_are_never_swept(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sweep reads an expiry of zero as "all of it has expired"; the immutable archives would be fetched again."""
    ttl = CacheExpiry.INFINITE
    download_file(_url(source, "/archive.zip"), tmp_path, ttl)
    storage = _storage(tmp_path, ttl)
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 10 * 365 * 86400)
    assert download_file(_url(source, "/archive.zip"), tmp_path, ttl).from_cache
    assert len(_blobs(storage)) == 1


def test_downloads_in_other_threads_lose_nothing_to_a_sweep_that_runs_beside_them(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The sweep that came after the first `register` runs beside downloads, which the first one never did.

    Threads fetch files of their own while the sweep is made due again and again; each file is read back whole, and a
    file fetched is held afterwards unless a later sweep took it as expired, which none does within its TTL.
    """
    ttl = CacheExpiry.ONE_HOUR
    stop = threading.Event()
    errors: list[BaseException] = []

    def keep_due() -> None:
        while not stop.is_set():
            for key in list(network._swept_dirs):  # noqa: SLF001
                network._swept_dirs[key] = time.monotonic() - 1  # noqa: SLF001
            time.sleep(0.002)

    def worker(number: int) -> None:
        try:
            for index in range(25):
                url = _url(source, f"/t{number}-{index}.txt")
                file = download_file(url, tmp_path, ttl)
                assert file.status == 200
                assert file.content.getvalue() == BODY + f"/t{number}-{index}.txt".encode()
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    download_file(_url(source, "/seed.txt"), tmp_path, ttl)
    pusher = threading.Thread(target=keep_due)
    pusher.start()
    threads = [threading.Thread(target=worker, args=(number,)) for number in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    stop.set()
    pusher.join()

    assert errors == []
    # every file fetched within the TTL is still held (a sweep takes only what the TTL has made useless)
    assert all(download_file(_url(source, f"/t{n}-24.txt"), tmp_path, ttl).from_cache for n in range(6))


def test_processes_that_download_while_the_sweep_runs_lose_nothing(source: ThreadingHTTPServer, tmp_path: Path) -> None:
    """The same with processes: a sweep of one is taken in turn with the saves of the others by the lock file."""
    ttl = CacheExpiry.FIVE_MINUTES
    for index in range(6):
        download_file(_url(source, f"/old{index}.txt"), tmp_path, ttl)
    _backdate(_storage(tmp_path, ttl), 3 * ttl.value)
    script = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wetterdienst.metadata.cache import CacheExpiry
        from wetterdienst.util import network
        from wetterdienst.util.network import download_file
        cache, base, number = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
        ttl = CacheExpiry.FIVE_MINUTES
        for index in range(30):
            for key in list(network._swept_dirs):
                network._swept_dirs[key] = time.monotonic() - 1
            file = download_file(f"{base}/p{number}-{index}.txt", cache, ttl)
            assert file.status == 200, file.content
            assert file.content.getvalue().endswith(f"/p{number}-{index}.txt".encode())
        print("ok")
        """
    )
    base = _url(source, "")
    runs = [
        subprocess.Popen(  # noqa: S603
            [sys.executable, "-I", "-c", script, str(tmp_path), base, str(number)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "WD_CACHE_DISABLE": "false"},
        )
        for number in range(3)
    ]
    for run in runs:
        out, err = run.communicate(timeout=240)
        assert run.returncode == 0, err
        assert out.strip().endswith("ok")
    storage = _storage(tmp_path, ttl)
    named = {entry["original"] for entry in json.loads((storage / "cache").read_text(encoding="utf-8")).values()}
    assert not {_url(source, f"/old{index}.txt") for index in range(6)} & named


# -- a volume that cannot take the body


def _refuse_writes(monkeypatch: pytest.MonkeyPatch, code: int = errno.ENOSPC) -> list[str]:
    """Make the stream of a body to a file of the cache fail as a full volume does, and give the urls it was asked."""
    asked: list[str] = []

    async def get_file(self: object, rpath: str, lpath: object, *args: object, **kwargs: object) -> None:  # noqa: ARG001
        asked.append(rpath)
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(network.HTTPFileSystem, "_get_file", get_file)
    return asked


def test_a_volume_that_cannot_take_the_body_answers_the_request_without_the_cache_and_says_so_once(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The server answered 200; the answer was a bare `OSError`, with no url in it."""
    asked = _refuse_writes(monkeypatch)
    url = _url(source, "/big.txt")
    with caplog.at_level(logging.WARNING, logger="wetterdienst.util.network"):
        file = download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
        other = download_file(_url(source, "/other.txt"), tmp_path, CacheExpiry.ONE_HOUR)
    assert (file.status, file.from_cache) == (200, False)
    assert file.content.getvalue() == BODY + b"/big.txt"
    assert other.content.getvalue() == BODY + b"/other.txt"
    # told once for the directory, and the directory is not asked to take a body again for a while
    assert len([r for r in caplog.records if "cannot be written to" in r.getMessage()]) == 1
    assert asked == [url]


def test_a_directory_that_could_not_be_written_is_tried_again_after_its_pause(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A volume that has room again takes the next file, and holds it."""
    asked = _refuse_writes(monkeypatch)
    download_file(_url(source, "/a.txt"), tmp_path, CacheExpiry.ONE_HOUR)
    monkeypatch.undo()
    # the filesystems built while the stream was refused keep the methods they were given
    _forget_state()
    assert asked
    for key in list(network._cache_dirs_unwritable_until):  # noqa: SLF001
        network._cache_dirs_unwritable_until[key] = time.monotonic() - 1  # noqa: SLF001
    url = _url(source, "/b.txt")
    assert _in_another_thread(lambda: download_file(url, tmp_path, CacheExpiry.ONE_HOUR).from_cache) is False
    assert _in_another_thread(lambda: download_file(url, tmp_path, CacheExpiry.ONE_HOUR).from_cache) is True


@pytest.mark.parametrize("code", [errno.EFBIG, errno.EROFS, errno.EACCES])
def test_the_other_refusals_of_a_volume_are_read_the_same_way(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    """A size limit, a read-only volume and a directory that is no longer writable."""
    _refuse_writes(monkeypatch, code)
    file = download_file(_url(source, "/x.txt"), tmp_path, CacheExpiry.ONE_HOUR)
    assert file.status == 200
    assert file.content.getvalue() == BODY + b"/x.txt"


def test_what_the_server_answers_is_not_taken_for_a_volume_that_is_full(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A 404 is an `OSError` as well (`FileNotFoundError`), and stays the answer it is."""
    file = download_file(_url(source, "/missing.txt"), tmp_path, CacheExpiry.ONE_HOUR)
    assert file.status == 404
    assert network._cache_dirs_unwritable_until == {}  # noqa: SLF001


def test_a_metadata_file_that_does_not_fit_leaves_the_copy_that_was_fetched_in_its_place(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The body fitted and its row did not: the file is read, and the copy is held in the view."""
    url = _url(source, "/row.txt")

    def save_cache(_self: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(_LockedWholeFileCacheFileSystem, "save_cache", save_cache)
    file = download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    assert (file.status, file.content.getvalue()) == (200, BODY + b"/row.txt")


@pytest.mark.skipif(sys.platform == "win32", reason="a size limit of the process is a POSIX one")
def test_a_size_limit_of_the_process_that_the_body_does_not_fit_in_is_answered(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """The case as it was found: `RLIMIT_FSIZE` below the body, with the signal that ends the process ignored."""
    script = textwrap.dedent(
        """
        import resource, signal, sys
        from pathlib import Path
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        from wetterdienst.metadata.cache import CacheExpiry
        from wetterdienst.util.network import download_file
        cache, url = Path(sys.argv[1]), sys.argv[2]
        # the metadata file and the lock file stay small; the body does not
        download_file(url + "/small", cache, CacheExpiry.ONE_HOUR)
        resource.setrlimit(resource.RLIMIT_FSIZE, (200, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))
        file = download_file(url + "/big", cache, CacheExpiry.ONE_HOUR)
        print(file.status, len(file.content.getvalue()))
        """
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script, str(tmp_path), _url(source, "")],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env={**os.environ, "WD_CACHE_DISABLE": "false"},
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["200", str(len(BODY + b"/big"))]


@pytest.mark.parametrize(
    "refused",
    [
        pytest.param(
            lambda: ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"),
            id="tls-certificate",
        ),
        pytest.param(
            lambda: ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number"), id="tls-wrong-version"
        ),
        pytest.param(lambda: ConnectionRefusedError(errno.EACCES, "Permission denied"), id="connection-refused"),
        pytest.param(
            lambda: OSError(errno.EPERM, "Operation not permitted") if False else TimeoutError(errno.EPERM, "x"),
            id="timeout",
        ),
    ],
)
def test_a_failure_of_the_connection_is_not_taken_for_a_volume_that_cannot_be_written(
    refused: Callable[[], OSError],
) -> None:
    """A TLS failure has the code of the TLS error as `errno`, which is 1, `EPERM`: no reason to leave the cache."""
    assert network._cache_write_failed(refused()) is False  # noqa: SLF001


def test_a_sharing_violation_of_the_metadata_file_is_no_volume_that_cannot_be_written(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows another process holding the file open is a `PermissionError`: raised as it was, with no bypass."""

    def save_cache(_self: object) -> None:
        raise PermissionError(errno.EACCES, "sharing violation")

    monkeypatch.setattr(_LockedWholeFileCacheFileSystem, "save_cache", save_cache)
    with pytest.raises(PermissionError):
        download_file(_url(source, "/shared.txt"), tmp_path, CacheExpiry.ONE_HOUR)
    assert network._cache_dirs_unwritable_until == {}  # noqa: SLF001


def test_a_body_read_without_the_cache_has_no_time_of_a_copy_it_was_to_replace(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`cached_at` of a refetch is the time of the old copy where the old row stays in the view: it is no copy's."""
    url = _url(source, "/refetched.txt")
    download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    _refuse_writes(monkeypatch)
    _forget_state()
    # the metadata file is read again after ten seconds, which brings the old row back into the view
    original = network.time.time
    monkeypatch.setattr(network.time, "time", lambda: original() + 30)
    file = download_file(url, tmp_path, CacheExpiry.ONE_HOUR, refetch_before=original() + 3600)
    assert file.status == 200
    assert file.from_cache is False
    assert file.cached_at is None


def test_a_sweep_frees_the_blobs_of_a_volume_that_cannot_take_the_metadata_file(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The way out of a full disk: fsspec saves the file before it gives the blobs back, and that save fails there."""
    ttl = CacheExpiry.FIVE_MINUTES
    for index in range(4):
        download_file(_url(source, f"/full{index}.txt"), tmp_path, ttl)
    storage = _storage(tmp_path, ttl)
    assert len(_blobs(storage)) == 4
    # past the TTL and within the hour that keeps a file no row names: only the blobs the sweep removes itself are gone
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 600)

    def full(_self: object, _metadata: dict, _fn: str) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(network._OneWriteCacheMetadata, "_save", full)  # noqa: SLF001
    for key in network._swept_dirs:  # noqa: SLF001
        network._swept_dirs[key] = time.monotonic() - 1  # noqa: SLF001
    download_file(_url(source, "/room.txt"), tmp_path, ttl)

    assert len(_blobs(storage)) == 1


def test_a_sweep_does_not_change_the_view_that_other_threads_read(
    source: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rows are popped from a copy that takes the place of the view, never from the dict a reader holds."""
    ttl = CacheExpiry.FIVE_MINUTES
    for index in range(3):
        download_file(_url(source, f"/view{index}.txt"), tmp_path, ttl)
    filesystem = NetworkFilesystemManager.get(cache_dir=tmp_path, cache_expiry=ttl, cache_disable=False)
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 7200)
    seen: list[tuple[dict, dict]] = []
    original = network._OneWriteCacheMetadata.clear_expired  # noqa: SLF001

    def spy(self: object, expiry_time: int) -> object:
        # the dict a reader of the view holds at the moment the rows are popped, and what it held then
        reader_holds = filesystem._metadata.cached_files[-1]  # noqa: SLF001
        seen.append((reader_holds, dict(reader_holds)))
        return original(self, expiry_time)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(network._OneWriteCacheMetadata, "clear_expired", spy)  # noqa: SLF001
    filesystem.clear_expired_cache(expiry_time=ttl.value)

    ((reader_holds, then),) = seen
    assert len(then) == 3
    assert reader_holds == then
    assert filesystem._metadata.cached_files[-1] == {}  # noqa: SLF001


def test_a_note_that_no_read_took_does_not_date_a_later_read_of_the_url(
    source: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """A body read without the cache and refused afterwards, or a url with a slash at its end, leaves no note behind."""
    url = _url(source, "/noted.txt")
    download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    filesystem = NetworkFilesystemManager.get(
        cache_dir=tmp_path, cache_expiry=CacheExpiry.ONE_HOUR, cache_disable=False
    )
    network._bypassed.urls = {filesystem._strip_protocol(url)}  # noqa: SLF001
    file = download_file(url, tmp_path, CacheExpiry.ONE_HOUR)
    assert file.from_cache
    assert file.cached_at is not None
    # the notes are held to a number, whatever reads never take them
    network._bypassed.urls = {f"u{index}" for index in range(network._BYPASS_NOTES)}  # noqa: SLF001
    assert network._took_bypass(filesystem, "http://x/with-slash/") is False  # noqa: SLF001
