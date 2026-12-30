# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The breaker of a host that does not connect (GH-4902), against local servers."""

# ruff: noqa: SLF001

from __future__ import annotations

import asyncio
import errno
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest
from aiohttp import ClientConnectorError, TCPConnector

from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.settings import Settings
from wetterdienst.ui.core import timed_out
from wetterdienst.util import host_breaker as host_breaker_module
from wetterdienst.util import single_flight
from wetterdienst.util.host_breaker import PAUSE_SECONDS, HostBreaker, Kind, host_breaker
from wetterdienst.util.network import (
    as_outage,
    download_file,
    download_files,
    list_remote_files_fsspec,
    not_tried,
    post_file,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from aiohttp import ClientRequest

    from wetterdienst.util.network import File

KEY = ("example.com", 443, None)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Give the time of the breaker, which the test moves by adding to it."""
    now = [1000.0]

    def tick() -> float:
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(HostBreaker, "_now", staticmethod(tick))
    return now


def _fail(key: tuple[str, int | None, None], clock: list[float], kind: Kind = "refused", after: float = 1) -> None:
    """Note a failed connection begun `after` seconds from the last."""
    clock[0] += after
    host_breaker.failed(key, kind, began=host_breaker.started())


@pytest.fixture(autouse=True)
def breaker() -> Generator[HostBreaker]:
    """Turn the breaker on for a test, and leave it as the library has it."""
    host_breaker.enable()
    yield host_breaker
    host_breaker.enable(enabled=False)


@contextmanager
def _server(status: int = 200, hold: threading.Event | None = None, port: int = 0) -> Generator[tuple[str, list[str]]]:
    """Serve every request with `status`, once `hold` is set if given; give the base URL and the paths asked."""
    asked: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Answer."""
            asked.append(self.path)
            if hold is not None:
                hold.wait(30)
            self.send_response(status)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        do_POST = do_GET  # noqa: N815

        def log_message(self, *args: object) -> None:
            """Say nothing."""

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", asked
    finally:
        if hold is not None:
            hold.set()
        server.shutdown()
        server.server_close()


def _free_port() -> int:
    """Give a port nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _settings(tmp_path: Path) -> Settings:
    """Give settings without a cache."""
    return Settings(cache_dir=tmp_path, cache_disable=True)


def _get(url: str, tmp_path: Path, **client_kwargs: object) -> File:
    """Download a file, cached nowhere."""
    return download_file(url, tmp_path, ttl=CacheExpiry.NO_CACHE, client_kwargs=client_kwargs or None)


@contextmanager
def _connections(
    monkeypatch: pytest.MonkeyPatch,
    gate: threading.Event | None = None,
    clock: list[float] | None = None,
) -> Generator[list[int]]:
    """Make every connection one that is not accepted (until `gate` is set), and count the tries."""
    tries: list[int] = []

    async def not_accepted(self: TCPConnector, req: ClientRequest, *args: object) -> object:  # noqa: ARG001
        tries.append(1)
        if clock is not None:
            # as long as a real one takes to be given up
            clock[0] += 30
        while gate is None or not gate.is_set():  # noqa: ASYNC110, set by a thread
            await asyncio.sleep(0.01)
        raise ClientConnectorError(req.connection_key, ConnectionRefusedError(errno.ECONNREFUSED, "refused"))

    monkeypatch.setattr(TCPConnector, "_create_direct_connection", not_accepted)
    yield tries


def test_a_refused_host_is_not_asked_again_until_the_pause_is_over(tmp_path: Path, clock: list[float]) -> None:
    """A download, a listing and a post fail at once, and then the host is tried again."""
    port = _free_port()
    url = f"http://127.0.0.1:{port}/a"
    with pytest.raises(NoInternetError):
        _get(url, tmp_path).raise_if_exception()
    clock[0] += 1
    with pytest.raises(NoInternetError):
        _get(url, tmp_path).raise_if_exception()
    # up again, and still not asked
    with _server(port=port) as (_, asked):
        with pytest.raises(NoInternetError, match="refused a moment ago"):
            _get(url, tmp_path).raise_if_exception()
        with pytest.raises(NoInternetError, match="refused a moment ago"):
            list_remote_files_fsspec(f"http://127.0.0.1:{port}/dir/", _settings(tmp_path), CacheExpiry.NO_CACHE)
        assert post_file(url).status == 503
        assert asked == []
        clock[0] += PAUSE_SECONDS
        assert _get(url, tmp_path).status == 200
        assert _get(url, tmp_path).status == 200
        assert asked == ["/a", "/a"]


def test_a_cached_copy_is_served_while_the_host_is_not_asked(tmp_path: Path, clock: list[float]) -> None:
    """The cache does not connect."""
    with _server() as (base, _):
        url = f"{base}/a"
        assert download_file(url, tmp_path, ttl=CacheExpiry.FIVE_MINUTES).status == 200
    for _ in range(2):
        clock[0] += 1
        with pytest.raises(NoInternetError):
            _get(f"{base}/b", tmp_path).raise_if_exception()
    with pytest.raises(NoInternetError, match="a moment ago"):
        _get(f"{base}/b", tmp_path).raise_if_exception()
    assert download_file(url, tmp_path, ttl=CacheExpiry.FIVE_MINUTES).content.getvalue() == b"ok"


@pytest.mark.parametrize("status", [404, 429, 500, 503])
def test_an_answer_of_any_status_does_not_open_it(status: int, tmp_path: Path) -> None:
    """A host that answers is alive."""
    with _server(status=status) as (base, asked):
        for _ in range(3):
            assert _get(f"{base}/a", tmp_path).status == status
        before = len(asked)
        assert _get(f"{base}/a", tmp_path).status == status
        assert len(asked) > before


def test_a_slow_answer_does_not_open_it(tmp_path: Path) -> None:
    """A slow file is not a dead host."""
    hold = threading.Event()
    with _server(hold=hold) as (base, asked):
        for _ in range(2):
            assert _get(f"{base}/slow", tmp_path, timeout=0.3).status == 408
        hold.set()
        assert _get(f"{base}/a", tmp_path, timeout=10).status == 200
        assert asked[-1] == "/a"


def test_a_host_that_does_not_accept_is_told_as_the_timeout_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """The failure is the timeout it would have been, a 504."""
    with _connections(monkeypatch, clock=clock) as tries:
        with pytest.raises(DownloadError) as first:
            _get("http://127.0.0.1:9/a", tmp_path, timeout=0.2).raise_if_exception()
        assert len(tries) == 2
        with pytest.raises(DownloadError, match="did not accept a connection a moment ago") as second:
            _get("http://127.0.0.1:9/b", tmp_path, timeout=0.2).raise_if_exception()
        assert len(tries) == 2
    assert timed_out(first.value)
    assert timed_out(second.value)


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES], ids=["uncached", "cached"])
def test_one_connection_at_a_time_tries_a_host_after_the_pause(
    ttl: CacheExpiry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """Half open lets one through, and who asks for the same file meanwhile does not wait for it to end."""

    def get() -> File:
        return download_file("http://127.0.0.1:9/a", tmp_path, ttl=ttl)

    breaker_key = ("127.0.0.1", 9, None)
    _fail(breaker_key, clock)
    _fail(breaker_key, clock)
    clock[0] += PAUSE_SECONDS
    monkeypatch.setattr(host_breaker_module, "PROBE_WAIT_SECONDS", 0.05)
    gate = threading.Event()
    with _connections(monkeypatch, gate) as tries:
        results: list[File] = []
        probe = threading.Thread(target=lambda: results.append(get()), daemon=True)
        probe.start()
        for _ in range(3000):
            if tries:
                break
            threading.Event().wait(0.01)
        assert tries
        # the others fail once they have waited for it, without connecting
        began = time.monotonic()
        others = [get() for _ in range(3)]
        assert time.monotonic() - began < 10
        assert [other.status for other in others] == [503, 503, 503]
        assert len(tries) == 1
        gate.set()
        probe.join(30)
        assert results[0].status == 503
    # it failed: the pause starts again, at once
    assert host_breaker.admit(breaker_key) == ("refused", None)


def test_a_try_that_ends_without_an_answer_leaves_the_next_to_try(clock: list[float]) -> None:
    """A cancelled try does not hold the host shut."""
    _fail(KEY, clock, "timeout")
    _fail(KEY, clock, "timeout")
    clock[0] += PAUSE_SECONDS
    kind, probe = host_breaker.admit(KEY)
    assert kind is None
    assert probe
    assert host_breaker.admit(KEY) == ("timeout", None)
    host_breaker.released(KEY, probe)
    assert host_breaker.admit(KEY)[1]
    host_breaker.succeeded(KEY)
    assert host_breaker.admit(KEY) == (None, None)


def test_a_try_that_never_ends_is_given_up(clock: list[float]) -> None:
    """A connection with no limit of its own does not shut the host for ever, and ending late is not the newer try's."""
    _fail(KEY, clock)
    _fail(KEY, clock)
    clock[0] += PAUSE_SECONDS
    first = host_breaker.admit(KEY)[1]
    clock[0] += 91
    second = host_breaker.admit(KEY)[1]
    assert first
    assert second
    assert second != first
    host_breaker.released(KEY, first)
    assert host_breaker.admit(KEY) == ("refused", None)


def test_it_takes_two_failures_in_a_row(clock: list[float]) -> None:
    """A success or a long while in between starts the count again."""
    _fail(KEY, clock)
    assert host_breaker.admit(KEY) == (None, None)
    clock[0] += 1
    host_breaker.succeeded(KEY)
    _fail(KEY, clock)
    _fail(KEY, clock, after=91)
    assert host_breaker.admit(KEY) == (None, None)
    _fail(KEY, clock)
    assert host_breaker.admit(KEY) == ("refused", None)


def test_a_failure_of_a_connection_older_than_a_success_is_not_counted(clock: list[float]) -> None:
    """A straggler says nothing about a host that has been reached since."""
    began = host_breaker.started()
    clock[0] += 5
    host_breaker.succeeded(KEY)
    host_breaker.failed(KEY, "timeout", began=began)
    _fail(KEY, clock)
    assert host_breaker.admit(KEY) == (None, None)


def test_the_hosts_remembered_are_bounded() -> None:
    """The oldest host goes first."""
    for number in range(host_breaker_module._MAX_HOSTS + 10):
        host_breaker.failed((f"host{number}", 80, None), "refused", began=0.0)
    assert len(host_breaker._hosts) == host_breaker_module._MAX_HOSTS


def test_the_library_asks_every_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Off, every download makes both attempts."""
    host_breaker.enable(enabled=False)
    with _connections(monkeypatch) as tries:
        for _ in range(3):
            _get("http://127.0.0.1:9/a", tmp_path, timeout=0.2)
    assert len(tries) == 6


def test_the_server_turns_it_on_and_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lifespan of the app sets it, by the setting."""
    testclient = pytest.importorskip("fastapi.testclient")
    from wetterdienst.ui.restapi import app  # noqa: PLC0415

    host_breaker.enable(enabled=False)
    with testclient.TestClient(app):
        assert host_breaker.enabled
    assert not host_breaker.enabled
    monkeypatch.setenv("WD_RESTAPI_HOST_BREAKER", "false")
    with testclient.TestClient(app):
        assert not host_breaker.enabled


@pytest.mark.parametrize("apart", [0.0, 0.05])
def test_connections_begun_close_together_count_as_one(apart: float, clock: list[float]) -> None:
    """A blip that cuts parallel downloads, refused one after the other, does not open the host."""
    for _ in range(16):
        _fail(KEY, clock, after=apart)
    assert host_breaker.admit(KEY) == (None, None)
    _fail(KEY, clock)
    assert host_breaker.admit(KEY) == ("refused", None)


def test_an_open_host_that_nobody_tried_is_forgotten(clock: list[float]) -> None:
    """Hours later every request may connect, not one at a time."""
    _fail(KEY, clock, "timeout")
    _fail(KEY, clock, "timeout")
    clock[0] += 6 * 3600
    assert [host_breaker.admit(KEY) for _ in range(3)] == [(None, None)] * 3


@pytest.mark.parametrize("opened_before", [False, True])
def test_a_silent_host_is_an_outage_and_never_no_data(
    opened_before: bool,  # noqa: FBT001
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: list[float],
) -> None:
    """`as_outage` and a listing tell a refusal of the breaker as the timeout it stands for."""
    url = "http://127.0.0.1:9/a"
    with _connections(monkeypatch, clock=clock):
        if opened_before:
            _get(url, tmp_path, timeout=0.2)
        file = _get(url, tmp_path, timeout=0.2)
        outage = as_outage(file.content, url)
        assert isinstance(outage, DownloadError)
        assert timed_out(outage)
        with pytest.raises(DownloadError) as listed:
            list_remote_files_fsspec("http://127.0.0.1:9/dir/", _settings(tmp_path), CacheExpiry.NO_CACHE)
        assert timed_out(listed.value)
        assert not_tried(_get(url, tmp_path, timeout=0.2).content)


@pytest.mark.parametrize("kind", ["refused", "timeout"])
def test_parallel_downloads_wait_for_the_try_of_a_host_that_is_up_again(
    kind: Kind, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """None of the files of a request is lost to the pause that has just ended."""
    monkeypatch.setattr(host_breaker_module, "PROBE_WAIT_SECONDS", 30)
    real = TCPConnector._create_direct_connection

    async def slow_to_connect(self: TCPConnector, *args: object) -> object:
        await asyncio.sleep(0.1)
        return await real(self, *args)

    monkeypatch.setattr(TCPConnector, "_create_direct_connection", slow_to_connect)
    with _server() as (base, _):
        key = ("127.0.0.1", int(base.rsplit(":", 1)[1]), None)
        _fail(key, clock, kind)
        _fail(key, clock, kind)
        clock[0] += PAUSE_SECONDS
        files = download_files([f"{base}/{n}" for n in range(8)], tmp_path, ttl=CacheExpiry.NO_CACHE)
    assert [file.status for file in files] == [200] * 8


def test_a_try_that_takes_long_is_not_waited_for(clock: list[float]) -> None:
    """A silent host does not cost every file of a request the wait."""
    _fail(KEY, clock, "timeout")
    _fail(KEY, clock, "timeout")
    clock[0] += PAUSE_SECONDS
    assert host_breaker.admit(KEY)[1]
    assert host_breaker.trying(KEY)
    clock[0] += 3
    assert not host_breaker.trying(KEY)
    assert host_breaker.admit(KEY) == ("timeout", None)


def _together(
    url: str,
    tmp_path: Path,
    ttl: CacheExpiry,
    monkeypatch: pytest.MonkeyPatch,
    meanwhile: Callable[[], None],
    attempts: int = 2,
) -> list[File]:
    """Download one file in 16 threads, and call `meanwhile` once one asks and the other 15 wait for it."""
    waiting: list[int] = []
    wait_for = single_flight._wait_for

    def noted(flight: single_flight._Flight, until: float) -> bool:
        waiting.append(1)
        return wait_for(flight, until)

    monkeypatch.setattr(single_flight, "_wait_for", noted)
    files: list[File] = []
    threads = [
        threading.Thread(
            target=lambda: files.append(download_file(url, tmp_path, ttl=ttl, attempts=attempts)), daemon=True
        )
        for _ in range(16)
    ]
    for thread in threads:
        thread.start()
    until = time.monotonic() + 30
    while len(waiting) < 15 and time.monotonic() < until:
        time.sleep(0.01)
    meanwhile()
    assert len(waiting) >= 15
    for thread in threads:
        thread.join(30)
    assert len(files) == 16
    return files


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES], ids=["uncached", "cached"])
def test_a_shared_download_that_fails_counts_as_one_failure(
    ttl: CacheExpiry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """One connection and one failure counted for 16 callers, who all get it."""
    gate = threading.Event()
    key = ("127.0.0.1", 9, None)
    with _connections(monkeypatch, gate) as tries:
        files = _together("http://127.0.0.1:9/a", tmp_path, ttl, monkeypatch, gate.set, attempts=1)
    assert len(tries) == 1
    assert {file.status for file in files} == {503}
    assert all(isinstance(file.content, NoInternetError) for file in files)
    assert len({str(file.content) for file in files}) == 1
    assert host_breaker._hosts[key].failures == 1
    assert host_breaker.admit(key) == (None, None)
    assert clock


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES], ids=["uncached", "cached"])
def test_a_host_that_opens_during_a_shared_download_refuses_all_who_wait_alike(
    ttl: CacheExpiry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """The connection under way ends, its retry is refused, and no waiter connects on its own."""
    gate = threading.Event()
    key = ("127.0.0.1", 9, None)

    with _connections(monkeypatch, gate) as tries:

        def open_it() -> None:
            # the 15 may wait before the one that asks has come to connect, and it would then be refused without a try
            until = time.monotonic() + 30
            while not tries and time.monotonic() < until:
                time.sleep(0.01)
            for _ in range(2):
                _fail(key, clock)
            gate.set()

        files = _together("http://127.0.0.1:9/a", tmp_path, ttl, monkeypatch, open_it)
        assert len(tries) == 1
        began = time.monotonic()
        # and one that asks once it is open is refused at once
        later = download_file("http://127.0.0.1:9/a", tmp_path, ttl=ttl)
        assert time.monotonic() - began < 5
    assert len(tries) == 1
    for file in [*files, later]:
        assert file.status == 503
        assert "a moment ago" in str(file.content)
        assert file.is_no_internet_error
    assert len({str(file.content) for file in files}) == 1


def test_a_host_that_failed_long_ago_is_not_taken_for_shut(clock: list[float]) -> None:
    """Its downloads are shared again, as those of a host that never failed."""
    for _ in range(2):
        _fail(KEY, clock)
    assert host_breaker.shut("https://example.com/a")
    assert not host_breaker.shut("https://example.org/a")
    clock[0] += 6 * 3600
    assert not host_breaker.shut("https://example.com/a")


@pytest.mark.parametrize(
    "url",
    ["https://example.invalid/a", "http://example.invalid:8080/a", "http://Example.INVALID/a", "http://[::1]:9/a"],
    ids=["https without a port", "http with one", "upper case", "ipv6"],
)
def test_a_url_is_shut_by_what_the_connector_notes(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: list[float]
) -> None:
    """The key of a connection and the url that is asked for name the same host."""

    async def resolved(*_args: object, **_kwargs: object) -> list:
        return []

    gate = threading.Event()
    gate.set()
    monkeypatch.setattr(TCPConnector, "_resolve_host", resolved)
    with _connections(monkeypatch, gate):
        for _ in range(2):
            clock[0] += 1
            download_file(url, tmp_path, ttl=CacheExpiry.NO_CACHE, attempts=1)
    assert len(host_breaker._hosts) == 1
    assert host_breaker.shut(url)
