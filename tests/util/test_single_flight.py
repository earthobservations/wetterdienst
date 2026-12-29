# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""One download per url at a time (GH-4902), against local servers."""

# ruff: noqa: SLF001

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.util import single_flight
from wetterdienst.util.cancellation import Cancellation, WorkAbandoned, cancellable
from wetterdienst.util.network import NetworkFilesystemManager, download_file, drop_cached_file
from wetterdienst.util.single_flight import Flights, copy_of_error

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path


@contextmanager
def _server(status: int = 200) -> Generator[tuple[str, list[str], threading.Event]]:
    """Serve once the gate is set; give the base URL, the authorization of each request and the gate."""
    asked: list[str] = []
    gate = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Answer with what was sent along."""
            who = self.headers.get("X-Who") or self.headers.get("Authorization") or ""
            asked.append(who)
            gate.wait(30)
            body = who.encode() or b"ok"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            """Say nothing."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", asked, gate
    finally:
        gate.set()
        server.shutdown()
        server.server_close()


@pytest.fixture
def waiting(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the threads that have begun to wait for another's run."""
    begun: list[int] = []
    real = single_flight._wait_for

    def counted(flight: single_flight._Flight, until: float) -> bool:
        begun.append(1)
        return real(flight, until)

    monkeypatch.setattr(single_flight, "_wait_for", counted)
    return begun


def _until(condition: Callable[[], bool]) -> None:
    for _ in range(3000):
        if condition():
            return
        threading.Event().wait(0.01)
    msg = "did not come"
    raise AssertionError(msg)


def _start(calls: list[Callable[[], object]]) -> tuple[list[threading.Thread], list[object]]:
    """Run each call in a thread; a result or what it raised is at its place once the threads are joined."""
    results: list[object] = [None] * len(calls)

    def run(at: int) -> None:
        try:
            results[at] = calls[at]()
        except BaseException as error:  # noqa: BLE001 -- told to the test
            results[at] = error

    threads = [threading.Thread(target=run, args=(at,), daemon=True) for at in range(len(calls))]
    for thread in threads:
        thread.start()
    return threads, results


def _join(threads: list[threading.Thread]) -> None:
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES])
def test_one_download_for_all_who_ask_at_once(ttl: CacheExpiry, tmp_path: Path, waiting: list[int]) -> None:
    """Sixteen callers, one request, and each a body of its own."""
    with _server() as (base, asked, gate):
        threads, files = _start([lambda: download_file(f"{base}/a", tmp_path, ttl=ttl)] * 16)
        _until(lambda: len(waiting) == 15)
        gate.set()
        _join(threads)
        assert len(asked) == 1
    assert [file.status for file in files] == [200] * 16
    assert len({id(file.content) for file in files}) == 16
    files[0].content.read()
    assert [file.content.read() for file in files[1:]] == [b"ok"] * 15
    assert [file.cached_at is not None for file in files] == [ttl is not CacheExpiry.NO_CACHE] * 16


def test_readers_of_the_filesystem_share_the_fetch_too(tmp_path: Path, waiting: list[int]) -> None:
    """A forecast reader opens the file itself."""
    with _server() as (base, asked, gate):

        def read() -> bytes:
            filesystem = NetworkFilesystemManager.get(tmp_path, CacheExpiry.FIVE_MINUTES, cache_disable=False)
            with filesystem.open(f"{base}/a", block_size=0) as handle:
                return handle.read()

        threads, bodies = _start([read] * 4)
        _until(lambda: len(waiting) == 3)
        gate.set()
        _join(threads)
        assert len(asked) == 1
    assert bodies == [b"ok"] * 4


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES])
@pytest.mark.parametrize("header", ["Authorization", "X-Who"])
def test_different_headers_never_share(header: str, ttl: CacheExpiry, tmp_path: Path) -> None:
    """Each caller gets what was answered to its own headers."""
    with _server() as (base, asked, gate):

        def get(who: str) -> bytes:
            return download_file(
                f"{base}/a", tmp_path, ttl=ttl, client_kwargs={"headers": {header: who}}
            ).content.read()

        threads, bodies = _start([lambda: get("one"), lambda: get("two")])
        _until(lambda: len(asked) == 2)
        gate.set()
        _join(threads)
    assert bodies == [b"one", b"two"]


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES])
def test_a_failure_reaches_every_waiter_as_its_own(ttl: CacheExpiry, tmp_path: Path, waiting: list[int]) -> None:
    """A 503 is asked for far less often than by four callers alone, and each has its own error."""
    with _server(status=503) as (base, asked, gate):
        threads, files = _start([lambda: download_file(f"{base}/a", tmp_path, ttl=ttl)] * 4)
        _until(lambda: len(waiting) == 3)
        gate.set()
        _join(threads)
        assert len(asked) < 8
    assert [file.status for file in files] == [503] * 4
    assert len({id(file.content) for file in files}) == 4
    for file in files:
        with pytest.raises(DownloadError, match="503"):
            file.raise_if_exception()


def test_a_waiter_that_is_cancelled_leaves_the_download_to_the_others(tmp_path: Path, waiting: list[int]) -> None:
    """One request gone does not cost the others their file."""
    cancellation = Cancellation()

    def get_cancelled(url: str) -> object:
        with cancellable(cancellation):
            return download_file(url, tmp_path)

    with _server() as (base, asked, gate):
        url = f"{base}/a"
        owner, got_owner = _start([lambda: download_file(url, tmp_path)])
        _until(lambda: len(asked) == 1)
        leaver, got_leaver = _start([lambda: get_cancelled(url)])
        stayer, got_stayer = _start([lambda: download_file(url, tmp_path)])
        _until(lambda: len(waiting) == 2)
        cancellation.set("client-left")
        _join(leaver)
        assert isinstance(got_leaver[0], WorkAbandoned)
        gate.set()
        _join(owner + stayer)
        assert len(asked) == 1
    assert [got_owner[0].status, got_stayer[0].status] == [200, 200]


def test_a_waiter_takes_over_where_the_run_ends_without_an_answer(waiting: list[int]) -> None:
    """The request of the one that ran it was cancelled: the others are woken and one runs it."""
    flights = Flights()
    gate = threading.Event()
    runs: list[int] = []

    def work() -> str:
        runs.append(1)
        if len(runs) == 1:
            gate.wait(30)
            raise WorkAbandoned
        return "done"

    owner, got_owner = _start([lambda: flights.run("key", work, wait=60)])
    _until(lambda: len(runs) == 1)
    waiters, got = _start([lambda: flights.run("key", work, wait=60)] * 3)
    _until(lambda: len(waiting) == 3)
    gate.set()
    _join(owner + waiters)
    assert isinstance(got_owner[0], WorkAbandoned)
    assert [result for result, _ in got] == ["done"] * 3
    assert len(runs) < 5
    assert not flights._flights


def test_a_waiter_does_not_wait_for_ever() -> None:
    """Past its limit it does the work itself."""
    flights = Flights()
    gate = threading.Event()
    owner, _ = _start([lambda: flights.run("key", lambda: gate.wait(30), wait=60)])
    _until(lambda: bool(flights._flights))
    assert flights.run("key", lambda: "own", wait=0.05) == ("own", False)
    # and the next does not wait for that run at all
    assert not flights._flights
    gate.set()
    _join(owner)


def test_work_that_asks_for_itself_does_not_wait() -> None:
    """A run that comes back to its own key runs it."""
    flights = Flights()
    assert flights.run("key", lambda: flights.run("key", lambda: 1, wait=60), wait=60) == ((1, False), False)


def test_nothing_is_kept_once_a_run_is_over() -> None:
    """A later caller runs it again, after a result and after a failure."""
    flights = Flights()

    def fail() -> None:
        raise OSError(5, "no")

    with pytest.raises(OSError, match="no"):
        flights.run("key", fail, wait=1)
    assert flights.run("key", lambda: 2, wait=1) == (2, False)
    assert not flights._flights


@pytest.mark.parametrize(
    "error",
    [
        OSError(5, "no", "file"),
        FileNotFoundError("http://host/a"),
        TimeoutError("slow"),
        ValueError("a", "b"),
    ],
)
def test_the_copy_of_an_error_says_what_it_says(error: Exception) -> None:
    """Type, text, arguments and chain, on an instance of its own."""
    error.__cause__ = KeyError("cause")
    error.note = "kept"
    made = copy_of_error(error)
    assert made is not error
    assert (type(made), str(made), made.args, made.note) == (type(error), str(error), error.args, "kept")
    assert made.__cause__ is error.__cause__


@pytest.mark.parametrize("dropped", [False, True])
def test_a_copy_that_is_held_is_read_without_waiting_for_a_download(dropped: bool, tmp_path: Path) -> None:  # noqa: FBT001
    """A hit does not join a download under way, nor is it joined: a drop and a second ask gets a new body."""
    with _server() as (base, asked, gate):
        url = f"{base}/a"

        def get(**kwargs: object) -> bytes:
            return download_file(url, tmp_path, ttl=CacheExpiry.FIVE_MINUTES, **kwargs).content.read()

        owner, _ = _start([get])
        _until(lambda: len(asked) == 1)
        # another way to a held copy: a download with another ceiling, into the same cache
        other, _ = _start([lambda: get(max_bytes=1000)])
        _until(lambda: len(asked) == 2)
        gate.set()
        _join(owner + other)
        gate.clear()
        if dropped:
            drop_cached_file(url, tmp_path, CacheExpiry.FIVE_MINUTES)
            again, bodies = _start([get])
            _until(lambda: len(asked) == 3)
            gate.set()
            _join(again)
        else:
            # a download of the url under way, which this hit has nothing to do with
            slow, _ = _start([lambda: get(refetch_before=time.time() + 60)])
            _until(lambda: len(asked) == 3)
            again, bodies = _start([get])
            _join(again)
            gate.set()
            _join(slow)
    assert bodies == [b"ok"]


def test_a_download_that_outlasts_the_ttl_is_not_made_again_by_its_waiters(
    tmp_path: Path, waiting: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy just fetched serves those who waited for it, however long it took."""
    with _server() as (base, asked, gate):

        def read() -> bytes:
            filesystem = NetworkFilesystemManager.get(tmp_path, CacheExpiry.FIVE_MINUTES, cache_disable=False)
            with filesystem.open(f"{base}/a", block_size=0) as handle:
                return handle.read()

        threads, bodies = _start([read] * 4)
        _until(lambda: len(waiting) == 3)
        # the download takes longer than the copy is held: its row, dated at its start, has expired when it is read
        real = time.time
        monkeypatch.setattr(time, "time", lambda: real() + 3600)
        gate.set()
        _join(threads)
        assert len(asked) == 1
    assert bodies == [b"ok"] * 4


def test_a_download_that_waited_for_a_reader_knows_its_copy_is_cached(tmp_path: Path, waiting: list[int]) -> None:
    """The waiter's thread has not read the metadata file since the other wrote it."""
    with _server() as (base, asked, gate):
        url = f"{base}/a"

        def read() -> bytes:
            filesystem = NetworkFilesystemManager.get(tmp_path, CacheExpiry.FIVE_MINUTES, cache_disable=False)
            with filesystem.open(url, block_size=0) as handle:
                return handle.read()

        reader, _ = _start([read])
        _until(lambda: len(asked) == 1)
        threads, files = _start([lambda: download_file(url, tmp_path, ttl=CacheExpiry.FIVE_MINUTES)])
        _until(lambda: len(waiting) == 1)
        gate.set()
        _join(reader + threads)
        assert len(asked) == 1
    assert files[0].cached_at is not None
    assert files[0].content.read() == b"ok"
