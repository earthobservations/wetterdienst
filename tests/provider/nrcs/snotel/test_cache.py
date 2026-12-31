# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An empty answer of SNOTEL is not kept (GH-5407). The server is local."""

from __future__ import annotations

import datetime as dt
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from tests.provider.nrcs.snotel.test_api import STATIONS
from tests.provider.value_stubs import _options, stations_result
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest, api
from wetterdienst.settings import Settings

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

NOW = dt.datetime(2026, 6, 30, tzinfo=dt.UTC)


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> Generator[list[str]]:
    """Serve the station list, and `[]` for every request of values, which are listed."""
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/stations"):
                body = json.dumps(STATIONS).encode()
            else:
                paths.append(self.path)
                body = b"[]"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(api, "_STATIONS_URL", f"{url}/stations")
    monkeypatch.setattr(api, "_DATA_URL", f"{url}/data")
    monkeypatch.setattr(api, "_now", lambda: NOW)
    yield paths
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("ago", "times_asked"),
    [(dt.timedelta(days=200), 2), (dt.timedelta(days=30), 2), (dt.timedelta(days=1), 1)],
    ids=["twelve hours", "one hour", "five minutes"],
)
def test_an_empty_answer_is_not_kept_longer_than_five_minutes(
    asked: list[str], tmp_path: Path, ago: dt.timedelta, times_asked: int
) -> None:
    """A window that would be kept for longer is asked for by every read."""
    day = NOW - ago
    request = NrcsSnotelRequest(
        parameters=[("daily", "temperature_air", "temperature_air_mean")],
        start=day,
        end=day,
        settings=Settings(cache_dir=tmp_path, cache_disable=False),
        options=_options(drop_nulls=True),
    )
    for _ in range(2):
        assert stations_result(request, "daily", "temperature_air", "713").values().all().df.is_empty()
    assert len(asked) == times_asked
