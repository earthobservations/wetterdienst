# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""How long the answer for a window of FMI is kept in the cache (GH-5387).

The server is local. A later request is made by moving the clock the cache reads (`time.time`); the age of a window is
taken against `api._now`.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import polars as pl
import pytest

from tests.provider.value_stubs import _options, stations_result
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.settings import Settings
from wetterdienst.util import network

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from wetterdienst.provider.fmi.observation.api import FmiObservationValues

STATION = "100971"
#: the moment the tests take for now
NOW = dt.datetime(2026, 6, 30, tzinfo=dt.UTC)

_BODY = (
    '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:BsWfs="http://xml.fmi.fi/schema/wfs/2.0">'
    "<wfs:member><BsWfs:BsWfsElement><BsWfs:Time>{time}</BsWfs:Time><BsWfs:ParameterName>t2m</BsWfs:ParameterName>"
    "<BsWfs:ParameterValue>1.0</BsWfs:ParameterValue></BsWfs:BsWfsElement></wfs:member></wfs:FeatureCollection>"
)
_REPORT = (
    b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">'
    b'<ows:Exception exceptionCode="OperationProcessingFailed"><ows:ExceptionText>busy</ows:ExceptionText>'
    b"</ows:Exception></ows:ExceptionReport>"
)


class Server:
    """A local FMI that notes the `starttime` of every window asked for."""

    def __init__(self) -> None:
        """Serve readings until given something else to serve."""
        self.asked: list[str] = []
        self.queries: list[str] = []
        self.error: bytes | None = None
        #: bodies to answer the next requests with, before anything else
        self.next: list[bytes] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                start = parse_qs(urlsplit(self.path).query)["starttime"][0]
                outer.asked.append(start[:10])
                outer.queries.append(urlsplit(self.path).query)
                body = outer.next.pop(0) if outer.next else outer.error or _BODY.format(time=start).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.instance = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.instance.server_port}/wfs"


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Generator[Server]:
    """Serve FMI from here, at a pinned now."""
    server = Server()
    threading.Thread(target=server.instance.serve_forever, daemon=True).start()
    monkeypatch.setattr(fmi_api, "_BASE_URL", server.url)
    monkeypatch.setattr(fmi_api, "_now", lambda: NOW)
    monkeypatch.setattr(fmi_api, "_AGAIN_AFTER_SECONDS", 0.0)
    yield server
    server.instance.shutdown()
    server.instance.server_close()


def _later(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """Make the cache's clock read `seconds` later than it did."""
    then = time.time() + seconds
    monkeypatch.setattr(time, "time", lambda: then)


def _read(tmp_path: Path, start: dt.datetime, end: dt.datetime) -> None:
    request = FmiObservationRequest(
        parameters=[("hourly", "data")],
        start=start,
        end=end,
        settings=Settings(cache_dir=tmp_path, cache_disable=False),
        options=_options(drop_nulls=False),
    )
    assert not stations_result(request, "hourly", "data", STATION).values().all().df.is_empty()


def test_a_window_that_ended_long_ago_is_kept_a_week(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repeat of a long request asks for the recent windows only, and for all again after a week."""
    # weeks from April 6 to June 29: of the twelve, those that ended before May 31 are kept
    start, end = NOW - dt.timedelta(weeks=12, days=1), NOW - dt.timedelta(days=1)
    _read(tmp_path, start, end)
    all_windows = sorted(server.asked)
    assert len(all_windows) == 12

    server.asked.clear()
    _later(monkeypatch, 301)
    _read(tmp_path, start, end)
    # the window from May 25 ends June 1, within 30 days of June 30
    assert sorted(server.asked) == ["2026-05-25", "2026-06-01", "2026-06-08", "2026-06-15", "2026-06-22"]

    server.asked.clear()
    _later(monkeypatch, 8 * 86400)
    _read(tmp_path, start, end)
    assert sorted(server.asked) == all_windows


@pytest.mark.parametrize(
    ("ended", "asked_again"), [(dt.timedelta(days=30), True), (dt.timedelta(days=30, hours=1), False)]
)
def test_where_the_recent_times_begin(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ended: dt.timedelta, *, asked_again: bool
) -> None:
    """A window that ended 30 days ago is still recent."""
    end = NOW - ended
    _read(tmp_path, end - dt.timedelta(days=1), end)
    server.asked.clear()
    _later(monkeypatch, 301)
    _read(tmp_path, end - dt.timedelta(days=1), end)
    assert bool(server.asked) is asked_again


@pytest.mark.parametrize("body", [_REPORT, b"<html><body>down</body></html>"])
def test_an_error_in_place_of_an_old_window_is_not_kept_a_week(server: Server, tmp_path: Path, body: bytes) -> None:
    """It arrives with a 200: it is dropped, at most once in the cooldown."""
    network._unreadable_dropped.clear()  # noqa: SLF001
    end = NOW - dt.timedelta(days=100)
    start = end - dt.timedelta(days=1)

    def read() -> None:
        with pytest.raises(AssertionError):
            _read(tmp_path, start, end)

    server.error = body
    read()
    read()
    assert len(server.asked) == 2
    # within the cooldown the second copy stays, and costs FMI nothing
    read()
    assert len(server.asked) == 2
    # once it is over, the copy goes, and FMI is asked again
    network._unreadable_dropped.clear()  # noqa: SLF001
    read()
    server.error = None
    _read(tmp_path, start, end)
    assert len(server.asked) == 3


_EMPTY = b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberReturned="0"/>'


def test_an_empty_answer_for_an_old_window_is_not_kept(server: Server, tmp_path: Path) -> None:
    """FMI has answered a list without observations and then them (GH-5406): each read asks again, twice."""
    end = NOW - dt.timedelta(days=100)
    start = end - dt.timedelta(days=1)
    server.error = _EMPTY
    for _ in range(2):
        with pytest.raises(AssertionError):
            _read(tmp_path, start, end)
    assert len(server.asked) == 4

    server.error = None
    _read(tmp_path, start, end)
    _read(tmp_path, start, end)
    # the answer with observations is asked once and kept
    assert len(server.asked) == 5


def _values(
    tmp_path: Path, start: dt.datetime, end: dt.datetime, began: dt.datetime | None = None
) -> FmiObservationValues:
    request = FmiObservationRequest(
        parameters=[("hourly", "data")],
        start=start,
        end=end,
        settings=Settings(cache_dir=tmp_path, cache_disable=False),
        options=_options(drop_nulls=False),
    )
    stations = stations_result(request, "hourly", "data", STATION)
    if began:
        stations = dataclasses.replace(stations, df=stations.df.with_columns(start_timestamp=pl.lit(began)))
    return stations.values()


@pytest.mark.parametrize("ago", [dt.timedelta(days=100), dt.timedelta(days=1)], ids=["old", "recent"])
def test_an_empty_answer_is_asked_for_once_more(server: Server, tmp_path: Path, ago: dt.timedelta) -> None:
    """The second answer is taken, under another address so that no cache on the way gives the first again (GH-5423)."""
    server.next = [_EMPTY]
    end = NOW - ago
    values = _values(tmp_path, end - dt.timedelta(days=1), end)
    assert not values.all().df.is_empty()
    first, second = server.queries
    assert second.startswith(f"{first}&retry=")
    # and kept under the address without it
    assert not _values(tmp_path, end - dt.timedelta(days=1), end).all().df.is_empty()
    assert len(server.queries) == 2


def test_a_recent_window_that_stays_empty_is_not_asked_twice_from_the_cache(server: Server, tmp_path: Path) -> None:
    """What the cache holds is the second answer."""
    server.error = _EMPTY
    end = NOW - dt.timedelta(days=1)
    for _ in range(2):
        assert _values(tmp_path, end - dt.timedelta(days=1), end).all().df.is_empty()
    assert len(server.asked) == 2


def test_no_window_before_the_station_began_is_asked_twice(server: Server, tmp_path: Path) -> None:
    """Nothing is expected there."""
    server.error = _EMPTY
    end = NOW - dt.timedelta(days=100)
    values = _values(tmp_path, end - dt.timedelta(weeks=4), end, began=end - dt.timedelta(days=10))
    assert values.all().df.is_empty()
    # of the four weeks, the two that ended before the station began are asked once
    assert len(server.asked) == 2 + 2 * 2


def test_after_five_windows_that_stayed_empty_no_other_is_asked_twice(server: Server, tmp_path: Path) -> None:
    """A gap costs five requests more, in each walk."""
    server.error = _EMPTY
    end = NOW - dt.timedelta(days=100)
    values = _values(tmp_path, end - dt.timedelta(weeks=8), end)
    for read in (values.all, lambda: values.statistics(aggregate="count"), values.all):
        server.asked.clear()
        read()
        assert len(server.asked) == 8 + 5


def test_a_recent_window_that_was_not_asked_twice_is_asked_by_the_next_read(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where no more are asked twice, an empty answer is not confirmed, and not kept."""
    monkeypatch.setattr(fmi_api, "_MOST_EMPTY_TWICE", 1)
    server.error = _EMPTY
    end = NOW - dt.timedelta(days=1)
    values = _values(tmp_path, end - dt.timedelta(weeks=3), end)
    assert values.all().df.is_empty()
    assert len(server.asked) == 3 + 1
    server.asked.clear()
    server.error = None
    assert not values.all().df.is_empty()
    # the first is the second answer, from the cache; the two that were asked once are asked again
    assert len(server.asked) == 2
