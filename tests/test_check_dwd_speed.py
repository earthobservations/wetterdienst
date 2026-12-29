# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the check a remote CI job starts with (GH-5285), against a local server."""

import contextlib
import importlib.util
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_dwd_speed", Path(__file__).parent.parent / "scripts" / "check_dwd_speed.py"
)
speed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(speed)


@contextmanager
def _server(answer: Callable[[BaseHTTPRequestHandler], None]) -> Generator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            answer(self)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/file"
    finally:
        server.shutdown()
        server.server_close()


def _head(handler: BaseHTTPRequestHandler, length: int) -> None:
    handler.send_response(206)
    handler.send_header("Content-Length", str(length))
    handler.end_headers()


def _fast(handler: BaseHTTPRequestHandler) -> None:
    _head(handler, speed.SIZE)
    handler.wfile.write(b"x" * speed.SIZE)


def test_a_fast_server_lets_the_job_go_on(capsys: pytest.CaptureFixture[str]) -> None:
    """One measurement is enough."""
    with _server(_fast) as url:
        assert speed.main(["--url", url]) == 0
    assert capsys.readouterr().out.count("MB/s (floor") == 1


def test_a_server_that_sends_too_slowly_ends_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Measured twice, and the summary says that nothing was tested."""
    over = threading.Event()

    def drips(handler: BaseHTTPRequestHandler) -> None:
        _head(handler, speed.SIZE)
        with contextlib.suppress(OSError):
            while not over.wait(0.02):
                handler.wfile.write(b"x" * 1000)
                handler.wfile.flush()

    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with _server(drips) as url:
        try:
            assert speed.main(["--url", url, "--seconds", "0.5"]) == 1
        finally:
            over.set()
    output = capsys.readouterr().out
    assert "::error title=Runner too slow for DWD" in output
    assert "Nothing was tested" in summary.read_text(encoding="utf-8")


@pytest.mark.parametrize("status", [404, 503])
def test_an_error_says_nothing_about_the_speed(status: int, capsys: pytest.CaptureFixture[str]) -> None:
    """The tests run and meet the error themselves."""
    with _server(lambda handler: handler.send_error(status)) as url:
        assert speed.main(["--url", url]) == 0
    assert "::warning" in capsys.readouterr().out


def test_a_transfer_that_ends_early_says_nothing_about_the_speed() -> None:
    """A connection closed after a few bytes is no slow one."""

    def cut(handler: BaseHTTPRequestHandler) -> None:
        _head(handler, speed.SIZE)
        handler.wfile.write(b"x" * 1000)
        handler.close_connection = True

    with _server(cut) as url:
        assert speed.measure(url) is None


@pytest.mark.parametrize(("name", "checks", "deadlines"), [("tests.yml", 2, 2), ("coverage.yml", 1, 2)])
def test_the_workflows_run_the_check_and_set_the_deadline(name: str, checks: int, deadlines: int) -> None:
    """Every job that runs the remote tests, with the deadline before the job's limit."""
    workflow = (Path(__file__).parent.parent / ".github" / "workflows" / name).read_text(encoding="utf-8")
    assert workflow.count("uv run --no-project python scripts/check_dwd_speed.py") == checks
    assert workflow.count("export WD_TEST_DEADLINE=$((JOB_STARTED + (JOB_MINUTES - 5) * 60))") == deadlines
