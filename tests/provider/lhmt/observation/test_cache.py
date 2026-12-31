# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""How long the answer for a day of LHMT is kept in the cache (GH-5407).

The server is local. A later request is made by moving the clock the cache reads (`time.time`); the age of a day is
taken against `api._now`.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.provider.value_stubs import _options, stations_result
from wetterdienst.exceptions import DownloadError, ProviderRateLimitError
from wetterdienst.provider.lhmt.observation import LhmtObservationRequest
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.settings import Settings

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

STATION = "vilniaus-ams"
DAY = dt.datetime(2020, 7, 1, tzinfo=dt.UTC)
_EMPTY = b'{"station": {"code": "vilniaus-ams"}, "observations": []}'
_DAY = (
    b'{"station": {"code": "vilniaus-ams"}, "observations": '
    b'[{"observationTimeUtc": "2020-07-01 00:00:00", "airTemperature": 1.5}]}'
)


class Server:
    """A local LHMT that counts the days asked for."""

    def __init__(self) -> None:
        """Serve the day given to it."""
        self.asked = 0
        self.body = _DAY
        self.status = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.asked += 1
                self.send_response(outer.status)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *args: object) -> None:
                pass

        self.instance = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.instance.server_port}/v1"


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Generator[Server]:
    """Serve LHMT from here."""
    server = Server()
    threading.Thread(target=server.instance.serve_forever, daemon=True).start()
    monkeypatch.setattr(lhmt_api, "_BASE_URL", server.url)
    yield server
    server.instance.shutdown()
    server.instance.server_close()


def _later(monkeypatch: pytest.MonkeyPatch, **delta: float) -> None:
    """Make the clocks of the cache and of the reader read later than they did."""
    then = time.time() + dt.timedelta(**delta).total_seconds()
    monkeypatch.setattr(time, "time", lambda: then)
    monkeypatch.setattr(lhmt_api, "_now", lambda: dt.datetime.fromtimestamp(then, dt.UTC))


def _read(tmp_path: Path) -> list[float]:
    request = LhmtObservationRequest(
        parameters=[("hourly", "data")],
        start=DAY,
        end=DAY,
        settings=Settings(cache_dir=tmp_path, cache_disable=False),
        options=_options(drop_nulls=True),
    )
    return stations_result(request, "hourly", "data", STATION).values().all().df["value"].to_list()


def test_a_day_with_observations_is_kept_for_good(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is asked for once."""
    assert _read(tmp_path) == [1.5]
    _later(monkeypatch, days=400)
    assert _read(tmp_path) == [1.5]
    assert server.asked == 1


def test_a_day_without_observations_is_kept_a_day(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Then it is asked for again, and kept a day from then."""
    server.body = _EMPTY
    assert _read(tmp_path) == []
    _later(monkeypatch, hours=23)
    assert _read(tmp_path) == []
    assert server.asked == 1

    _later(monkeypatch, hours=2)
    assert _read(tmp_path) == []
    assert server.asked == 2
    _later(monkeypatch, hours=23)
    assert _read(tmp_path) == []
    assert server.asked == 2


def test_a_day_filled_later_is_read(server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """And then kept for good."""
    server.body = _EMPTY
    assert _read(tmp_path) == []
    server.body = _DAY
    _later(monkeypatch, days=2)
    assert _read(tmp_path) == [1.5]
    _later(monkeypatch, days=400)
    assert _read(tmp_path) == [1.5]
    assert server.asked == 2


def test_a_body_that_is_no_day_is_an_error_and_is_not_kept(server: Server, tmp_path: Path) -> None:
    """Each read asks again, without a cooldown."""
    server.body = b"<html>down</html>"
    for _ in range(2):
        with pytest.raises(DownloadError, match="no day of observations"):
            _read(tmp_path)
    assert server.asked == 2
    server.body = _DAY
    assert _read(tmp_path) == [1.5]
    assert _read(tmp_path) == [1.5]
    assert server.asked == 3


@pytest.mark.parametrize("status", [500, 429])
def test_an_empty_day_that_cannot_be_fetched_again_stands(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """A failure leaves the day as the copy has it, but a rate limit is raised."""
    server.body = _EMPTY
    assert _read(tmp_path) == []
    server.status = status
    _later(monkeypatch, days=2)
    if status == 429:
        with pytest.raises(ProviderRateLimitError):
            _read(tmp_path)
    else:
        assert _read(tmp_path) == []
    assert server.asked > 1


def test_a_cached_body_that_is_no_day_is_fetched_again_at_once(server: Server, tmp_path: Path) -> None:
    """As an older version kept one for good: the read that finds it asks LHMT."""
    server.body = b"<html>down</html>"
    with pytest.MonkeyPatch.context() as patch:
        # the older version read it as an empty day, and dropped nothing
        patch.setattr(lhmt_api, "parse_lhmt_observations", lambda _content: pl.DataFrame())
        assert _read(tmp_path) == []
    server.body = _DAY
    assert _read(tmp_path) == [1.5]
    assert server.asked == 2
