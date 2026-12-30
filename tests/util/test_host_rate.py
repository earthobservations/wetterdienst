# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The requests to a host are kept within the number it states it allows (GH-5342).

The clock is the test's (`host_rate._now` and `_sleep`), so nothing here waits; the server is local.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.geosphere.observation import api as geosphere_api
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.util import host_rate
from wetterdienst.util.cancellation import Cancellation, WorkAbandoned, cancellable
from wetterdienst.util.network import download_file

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class Clock:
    """A clock that moves by what is slept, safe for several threads."""

    def __init__(self) -> None:
        """Start at a time that is not zero."""
        self.now = 1000.0
        self.lock = threading.Lock()

    def read(self) -> float:
        """Give the time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Move the clock to the end of a sleep that began now."""
        until = self.now + seconds
        with self.lock:
            self.now = max(self.now, until)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Count the windows on a clock of the test."""
    instance = Clock()
    monkeypatch.setattr(host_rate, "_now", instance.read)
    monkeypatch.setattr(host_rate, "_sleep", instance.sleep)
    return instance


@pytest.fixture(autouse=True)
def _nothing_sent() -> Generator[None]:
    """Start each test with empty windows."""
    host_rate.forget()
    yield
    host_rate.forget()


class Recorded(deque):
    """A window that also keeps every time it was ever given."""

    def __init__(self) -> None:
        """Remember nothing yet."""
        super().__init__()
        self.all: list[float] = []

    def append(self, value: float) -> None:
        """Note the time for good, and hold it in the window."""
        self.all.append(value)
        super().append(value)


def test_the_hosts_with_a_limit_are_those_of_the_providers() -> None:
    """A provider that moved to another host would not be paced."""
    hosts = {
        urlsplit(url).hostname
        for url in (lhmt_api._BASE_URL, fmi_api._BASE_URL, geosphere_api.GeosphereObservationRequest._endpoint)  # noqa: SLF001
    }
    assert hosts == set(host_rate.LIMITS)


def test_a_host_without_a_limit_is_not_counted(clock: Clock) -> None:
    """It neither waits nor is remembered."""
    for _ in range(1000):
        host_rate.wait("https://opendata.dwd.de/x")
    assert clock.now == 1000.0
    assert not host_rate._sent  # noqa: SLF001


@pytest.mark.parametrize(("files", "seconds"), [(30, 0), (180, 0), (181, 61), (365, 122), (1000, 305)])
def test_how_long_a_request_for_lhmt_waits(clock: Clock, files: int, seconds: int) -> None:
    """Nothing up to the limit, then a window for each further limit's worth."""
    for day in range(files):
        host_rate.wait(f"https://api.meteo.lt/v1/{day}")
    assert clock.now - 1000.0 == pytest.approx(seconds)


@pytest.mark.usefixtures("clock")
def test_no_window_holds_more_than_the_limit_of_several_threads() -> None:
    """The threads of a process share one count."""
    window = host_rate._sent["api.meteo.lt"] = Recorded()  # noqa: SLF001
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(host_rate.wait, ["https://api.meteo.lt/v1/x"] * 1000))
    times = sorted(window.all)
    assert len(times) == 1000
    assert all(later - earlier >= 61.0 for earlier, later in zip(times, times[180:], strict=False))


def test_the_window_slides(clock: Clock) -> None:
    """A request that was sent late in a window holds its place for a whole window of its own."""
    for _ in range(90):
        host_rate.wait("https://api.meteo.lt/v1/x")
    clock.now += 30
    for _ in range(90):
        host_rate.wait("https://api.meteo.lt/v1/x")
    for _ in range(90):
        host_rate.wait("https://api.meteo.lt/v1/x")
    assert clock.now == pytest.approx(1061)
    host_rate.wait("https://api.meteo.lt/v1/x")
    assert clock.now == pytest.approx(1091)


@pytest.mark.usefixtures("clock")
def test_a_host_that_is_not_asked_now_is_not_waited_for(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its request fails at once (`util.host_breaker`), and is none that reaches the host."""
    for _ in range(180):
        host_rate.wait("https://api.meteo.lt/v1/x")
    monkeypatch.setattr(host_rate.host_breaker, "shut", lambda _url: True)
    host_rate.wait("https://api.meteo.lt/v1/x")
    assert clock.now == 1000.0
    assert len(host_rate._sent["api.meteo.lt"]) == 180  # noqa: SLF001


@pytest.mark.usefixtures("clock")
def test_a_wait_is_said_once(caplog: pytest.LogCaptureFixture) -> None:
    """A warning, so that a pause is not taken for a hang."""
    for _ in range(182):
        host_rate.wait("https://api.meteo.lt/v1/x")
    said = [record for record in caplog.records if record.name == host_rate.__name__]
    assert [record.levelno for record in said] == [logging.WARNING]
    assert said[0].getMessage() == "api.meteo.lt takes 180 requests in 61 seconds: waiting about 61 s before the next"


def test_a_wait_ends_with_the_request_it_is_for(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """An answer that is gone leaves no thread waiting to ask for it."""
    cancellation = Cancellation()

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock.now > 1010:
            cancellation.set("timeout")

    monkeypatch.setattr(host_rate, "_sleep", sleep)
    with cancellable(cancellation):
        for _ in range(180):
            host_rate.wait("https://api.meteo.lt/v1/x")
        with pytest.raises(WorkAbandoned):
            host_rate.wait("https://api.meteo.lt/v1/x")
    assert clock.now == pytest.approx(1010, abs=1)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        """Say nothing."""

    def do_GET(self) -> None:
        """Note the path and answer."""
        self.server.asked.append(self.path)  # ty: ignore[unresolved-attribute]
        # "/flaky" fails the first time, "/limited" is refused
        status = 200
        if self.path == "/flaky" and self.server.asked.count(self.path) == 1:  # ty: ignore[unresolved-attribute]
            status = 500
        elif self.path == "/limited":
            status = 429
        elif self.headers.get("If-None-Match") == '"1"':
            status = 304
        self.send_response(status)
        self.send_header("ETag", '"1"')
        body = b"" if status == 304 else b"x"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Generator[ThreadingHTTPServer]:
    """Serve locally, with a limit of two requests a minute for the address."""
    instance = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    instance.asked = []  # ty: ignore[unresolved-attribute]
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setitem(host_rate.LIMITS, "127.0.0.1", (2, 60.0))
    yield instance
    instance.shutdown()
    instance.server_close()


def _url(server: ThreadingHTTPServer, path: str) -> str:
    return f"http://127.0.0.1:{server.server_port}{path}"


@pytest.mark.parametrize("cache_disable", [False, True])
def test_a_download_waits_for_its_turn(
    server: ThreadingHTTPServer,
    clock: Clock,
    tmp_path: Path,
    cache_disable: bool,  # noqa: FBT001
) -> None:
    """With and without the cache."""
    for path in ("/a", "/b", "/c"):
        file = download_file(_url(server, path), tmp_path, CacheExpiry.FIVE_MINUTES, cache_disable=cache_disable)
        file.raise_if_exception()
    assert server.asked == ["/a", "/b", "/c"]  # ty: ignore[unresolved-attribute]
    assert clock.now == pytest.approx(1060)


def test_what_the_cache_holds_is_not_counted(server: ThreadingHTTPServer, clock: Clock, tmp_path: Path) -> None:
    """A copy is no request."""
    for _ in range(10):
        download_file(_url(server, "/a"), tmp_path, CacheExpiry.FIVE_MINUTES).raise_if_exception()
    download_file(_url(server, "/b"), tmp_path, CacheExpiry.FIVE_MINUTES).raise_if_exception()
    assert clock.now == 1000.0


@pytest.mark.usefixtures("clock")
def test_a_retry_is_counted(server: ThreadingHTTPServer, tmp_path: Path) -> None:
    """Each attempt is a request."""
    download_file(_url(server, "/flaky"), tmp_path, CacheExpiry.FIVE_MINUTES).raise_if_exception()
    assert len(host_rate._sent["127.0.0.1"]) == 2  # noqa: SLF001


@pytest.mark.usefixtures("clock")
def test_a_conditional_request_is_counted(
    server: ThreadingHTTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 304 costs a request like any other answer."""
    download_file(_url(server, "/a"), tmp_path, CacheExpiry.FIVE_MINUTES).raise_if_exception()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 600)
    file = download_file(_url(server, "/a"), tmp_path, CacheExpiry.FIVE_MINUTES)
    file.raise_if_exception()
    assert file.from_cache
    assert len(host_rate._sent["127.0.0.1"]) == 2  # noqa: SLF001


def test_a_429_is_the_error_it_was(server: ThreadingHTTPServer, clock: Clock, tmp_path: Path) -> None:
    """It is not asked again, and nothing waits."""
    file = download_file(_url(server, "/limited"), tmp_path, CacheExpiry.FIVE_MINUTES)
    assert file.is_rate_limited
    assert server.asked == ["/limited"]  # ty: ignore[unresolved-attribute]
    assert clock.now == 1000.0
