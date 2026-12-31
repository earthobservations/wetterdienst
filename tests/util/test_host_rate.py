# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The requests to a host are kept within the number it states it allows (GH-5342).

The clock is the test's (`host_rate._now` and `_sleep`), so nothing here waits; the server is local.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.geosphere.observation import api as geosphere_api
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.ui.middleware import timeout_detail
from wetterdienst.ui.restapi import app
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
    limit = host_rate.RateLimit(2, 60.0, "the test server", "2 requests a minute")
    monkeypatch.setitem(host_rate.LIMITS, "127.0.0.1", limit)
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


@pytest.mark.parametrize("path", ["/api/v1/values", "/api/v1/stations"])
def test_a_request_that_runs_out_of_time_while_it_waits_says_for_whom(
    path: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The 504 names the provider and its limit, and nothing is asked of it (GH-5383)."""
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.5")
    monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("WD_CACHE_DISABLE", "true")
    # the window is full: the first request, the station list's, has to wait
    host_rate._sent["api.meteo.lt"] = deque([host_rate._now()] * 180)  # noqa: SLF001
    params = {"provider": "lhmt", "network": "observation", "parameters": "hourly/data", "all": "true"}
    if path.endswith("values"):
        params["timestamp"] = "2024-07-01"
    with TestClient(app) as client:
        response = client.get(path, params=params)
    assert response.status_code == 504
    assert response.json()["detail"] == (
        "The server did not answer within its request timeout of 0.5 seconds: it was waiting for LHMT (api.meteo.lt), "
        "which takes at most 180 requests a minute, and this server keeps to that. What was read is cached, so the "
        "same request usually gets further when it is made again. A request for fewer files, as one for a shorter "
        "`timestamp` window, waits less."
    )


@pytest.mark.usefixtures("clock")
def test_a_wait_that_is_over_is_not_noted() -> None:
    """A request that runs out of time afterwards is told the general thing."""
    cancellation = Cancellation()
    with cancellable(cancellation):
        for _ in range(180):
            host_rate.wait("https://api.meteo.lt/v1/x")
        assert cancellation.waits_for is None
        host_rate.wait("https://api.meteo.lt/v1/x")
        assert cancellation.waits_for is None


def test_a_repeat_is_not_promised_to_get_further_where_the_copies_expire_first() -> None:
    """FMI keeps what is recent 5 minutes and counts 600 over 5 minutes."""
    detail = timeout_detail(60, waits_for="opendata.fmi.fi")
    assert "made again" not in detail
    assert "windows that ended over 30 days ago is kept for a week" in detail
    assert "made again within 5 minutes" in timeout_detail(60, waits_for="dataset.api.hub.geosphere.at")


def test_the_timeout_of_a_request_that_waited_for_no_host() -> None:
    """It is told what it was."""
    assert "did not answer within its request timeout of 60 seconds. Narrow the request" in timeout_detail(60)
    assert "Narrow the request" in timeout_detail(60, waits_for="opendata.dwd.de")


class _Lhmt(BaseHTTPRequestHandler):
    """Two stations, one hour of a day each."""

    def log_message(self, *args: object) -> None:
        """Say nothing."""

    def do_GET(self) -> None:
        """Serve the station list, or a day."""
        if self.path == "/stations":
            answer: object = [
                {"code": code, "name": code, "coordinates": {"latitude": 55.0, "longitude": 24.0}} for code in "ab"
            ]
        else:
            answer = {"observations": [{"observationTimeUtc": "2024-07-01 00:00:00", "airTemperature": 1.0}]}
        body = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_a_stream_that_runs_out_of_time_while_it_waits_says_for_whom(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The NDJSON `error` line says what a 504 would."""
    instance = ThreadingHTTPServer(("127.0.0.1", 0), _Lhmt)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    monkeypatch.setattr(lhmt_api, "_BASE_URL", f"http://127.0.0.1:{instance.server_port}")
    monkeypatch.setattr(lhmt_api, "_STATIONS_URL", f"http://127.0.0.1:{instance.server_port}/stations")
    # the list and the first station's day, and then no more
    limit = host_rate.RateLimit(2, 60.0, "the test server", "2 requests a minute")
    monkeypatch.setitem(host_rate.LIMITS, "127.0.0.1", limit)
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "1")
    monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path))
    params = {
        "provider": "lhmt",
        "network": "observation",
        "parameters": "hourly/data/temperature_air_2m",
        "stations": "a,b",
        "timestamp": "2024-07-01",
        "format": "ndjson",
    }
    try:
        with TestClient(app) as client:
            lines = client.get("/api/v1/values", params=params).text.splitlines()
    finally:
        instance.shutdown()
        instance.server_close()
    assert '"station_id":"a"' in lines[-2]
    assert (
        "it was waiting for the test server, which takes at most 2 requests a minute"
        in json.loads(lines[-1])["error"]["detail"]
    )
