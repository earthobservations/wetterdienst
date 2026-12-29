# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The JavaScript samples of `usage/restapi/javascript.md` run in node against a server of the app (GH-4872).

The server is a real `uvicorn` on the loopback interface with the provider stubbed, so the test is offline: a sample's
address of the hosted server is replaced by its own. Where node is missing the test is skipped, and with
`WETTERDIENST_TESTS_REQUIRE_NODE` set, as the CI job that has node sets it, it fails instead.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

import pytest
import uvicorn

from tests.test_docs_large_requests import _readings, _stations_frame
from tests.test_docs_samples import DOCS, _samples
from wetterdienst.exceptions import DownloadError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui import problems, restapi

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PAGE = DOCS / "usage" / "restapi" / "javascript.md"
HOSTED = "https://wetterdienst.eobs.org"
NODE = shutil.which("node")


@pytest.fixture(autouse=True)
def _need_node() -> None:
    if NODE is None:
        if os.environ.get("WETTERDIENST_TESTS_REQUIRE_NODE"):
            pytest.fail("node is not on the PATH, and WETTERDIENST_TESTS_REQUIRE_NODE says it has to be")
        pytest.skip("node is not installed")


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Run the app on a free port with the provider stubbed, and give its address."""
    for name in list(os.environ):
        if name.upper().startswith("WD_") and name.upper() != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.setattr(DwdObservationRequest, "_all", _stations_frame)
    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", _readings)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    app = uvicorn.Server(uvicorn.Config(restapi.app, log_level="warning"))
    thread = threading.Thread(target=app.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not app.started:
        thread.join(0.05)
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        app.should_exit = True
        thread.join(10)
        sock.close()


def _code(marker: str) -> str:
    found = [sample.code for sample in _samples(PAGE) if marker in sample.code]
    assert len(found) == 1, f"{marker!r} is in {len(found)} blocks of the page, not one"
    return found[0]


def _node(tmp_path: Path, code: str, address: str) -> subprocess.CompletedProcess[str]:
    assert HOSTED in code, "the sample no longer asks the hosted server"
    path = tmp_path / "sample.mjs"
    path.write_text(code.replace(HOSTED, address), encoding="utf8")
    # no proxy of the environment between node and the loopback address
    env = {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}
    return subprocess.run(  # noqa: S603
        [NODE, str(path)], capture_output=True, encoding="utf8", timeout=60, check=False, env=env
    )


def test_every_javascript_block_of_the_page_is_run_here() -> None:
    """A new sample needs a test of its own."""
    assert [sample.code.splitlines()[0] for sample in _samples(PAGE) if sample.code] == [
        'const url = new URL("https://wetterdienst.eobs.org/api/v1/values");',
        "async function get(url, tries = 3) {",
        'const url = new URL("https://wetterdienst.eobs.org/api/v1/values");',
        'const { limits } = await (await fetch("https://wetterdienst.eobs.org/api/v1/version")).json();',
    ]


def test_one_request_prints_the_values(server: str, tmp_path: Path) -> None:
    """Seven days of one station."""
    done = _node(tmp_path, _code("const { values }"), server)

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("7 {")
    assert "01048" in done.stdout


def test_one_request_throws_the_problem_of_a_refusal(server: str, tmp_path: Path) -> None:
    """The error names the status, the type and the detail of the problem."""
    code = _code("const { values }").replace('network: "observation"', 'network: "nothing"')

    done = _node(tmp_path, code, server)

    assert done.returncode != 0
    assert "404 urn:wetterdienst:problem:unknown-network: " in done.stderr


def test_a_request_is_asked_again_after_retry_after(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider that fails once is a 502 with `Retry-After`, and the second try is answered."""
    calls = []

    def stations(self: DwdObservationRequest) -> Any:  # noqa: ANN401
        calls.append(1)
        if len(calls) == 1:
            msg = "the source is down"
            raise DownloadError(msg, "unreachable")
        return _stations_frame(self)

    monkeypatch.setattr(DwdObservationRequest, "_all", stations)
    monkeypatch.setattr(problems, "RETRY_AFTER_SECONDS", 1)

    done = _node(tmp_path, _code("async function get"), server)

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "200"
    assert len(calls) == 2


def test_the_reader_of_a_stream_counts_the_rows(server: str, tmp_path: Path) -> None:
    """Two stations, a year of days each, to the `end` line."""
    done = _node(tmp_path, _code('format: "ndjson"'), server)

    assert done.returncode == 0, done.stderr
    query = "provider=dwd&network=observation&parameters=daily/kl&stations=01048,04411&timestamp=2020"
    with urllib.request.urlopen(f"{server}/api/v1/values?{query}", timeout=60) as answer:  # noqa: S310
        expected = json.load(answer)["metadata"]["counts"]["rows"]
    assert expected > 1000
    assert done.stdout.strip() == f"{expected} rows"


def test_the_reader_of_a_stream_throws_the_error_line(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after the answer began is the last line, and no `end`."""

    def readings(self: DwdObservationValues, station_id: str, parameter_or_dataset: Any) -> Any:  # noqa: ANN401
        if station_id == "04411":
            msg = "the second station is down"
            raise DownloadError(msg, "unreachable")
        return _readings(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", readings)

    done = _node(tmp_path, _code('format: "ndjson"'), server)

    assert done.returncode != 0
    assert "The data provider failed" in done.stderr


class _CutStream(BaseHTTPRequestHandler):
    """An `ndjson` answer that ends after its first row, as a server that dies leaves it."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        self.wfile.write(b'{"metadata": {}}\n{"station_id": "01048", "value": 1.0}\n')

    def log_message(self, *args: object) -> None:
        pass


def test_the_reader_of_a_stream_throws_where_the_end_is_missing(tmp_path: Path) -> None:
    """Without its `end` line the answer was cut short."""
    with ThreadingHTTPServer(("127.0.0.1", 0), _CutStream) as cut:
        threading.Thread(target=cut.serve_forever, daemon=True).start()
        try:
            done = _node(tmp_path, _code('format: "ndjson"'), f"http://127.0.0.1:{cut.server_address[1]}")
        finally:
            cut.shutdown()

    assert done.returncode != 0
    assert "the answer was cut short" in done.stderr


def test_the_limits_sample_prints_those_of_the_server(server: str, tmp_path: Path) -> None:
    """`/api/v1/version` has them."""
    done = _node(tmp_path, _code("const { limits }"), server)

    assert done.returncode == 0, done.stderr
    assert "max_rows" in done.stdout
