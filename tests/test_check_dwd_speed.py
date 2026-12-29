# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the check a remote CI job starts with (GH-5285), against a local server."""

import contextlib
import importlib.util
import ssl
import threading
import time
import urllib.error
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_dwd_speed", Path(__file__).parent.parent / "scripts" / "check_dwd_speed.py"
)
speed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(speed)


@pytest.fixture(autouse=True)
def _no_job_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the reports of these tests out of the summary of the CI job that runs them."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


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


def _hang_up(handler: BaseHTTPRequestHandler) -> None:
    """Close the connection without a response."""
    handler.close_connection = True


def _in_turn(*answers: Callable[[BaseHTTPRequestHandler], None]) -> Callable[[BaseHTTPRequestHandler], None]:
    """Answer the first request with the first of `answers`, and so on."""
    remaining = iter(answers)

    def answer(handler: BaseHTTPRequestHandler) -> None:
        next(remaining)(handler)

    return answer


def test_no_answer_twice_ends_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With words of its own."""
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with _server(_hang_up) as url:
        assert speed.main(["--url", url, "--pause", "0"]) == 1
    output = capsys.readouterr().out
    assert output.count("no answer to measure") == 2
    assert "::error title=No answer from DWD to this runner" in output
    assert "Nothing was tested: no answer from this runner" in summary.read_text(encoding="utf-8")


def test_a_server_that_stays_silent_is_no_answer(capsys: pytest.CaptureFixture[str]) -> None:
    """A request that runs into the timeout, as a TLS handshake that does (GH-5285)."""
    over = threading.Event()
    with _server(lambda _: over.wait(5)) as url:
        try:
            assert speed.main(["--url", url, "--timeout", "0.3", "--pause", "0"]) == 1
        finally:
            over.set()
    assert "no answer from this runner" in capsys.readouterr().out


def test_a_second_try_that_is_answered_lets_the_job_go_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """One bad moment does not end a job: the second try comes a pause later."""
    pauses: list[float] = []
    monkeypatch.setattr(speed, "time", SimpleNamespace(sleep=pauses.append, monotonic=time.monotonic))
    with _server(_in_turn(_hang_up, _fast)) as url:
        assert speed.main(["--url", url]) == 0
    assert pauses == [speed.PAUSE]


def test_a_certificate_that_does_not_verify_says_nothing_about_the_speed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The host did answer, and another runner would fare no better."""

    def refuse(*_: object, **__: object) -> None:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("certificate has expired"))

    monkeypatch.setattr(speed.urllib.request, "urlopen", refuse)
    assert speed.main(["--url", "https://127.0.0.1/file"]) == 0
    assert "::warning" in capsys.readouterr().out


@pytest.mark.parametrize("first", ["slow", "silent"])
def test_one_slow_try_and_one_without_an_answer_end_the_job(first: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Both are signs of the runner."""
    over = threading.Event()

    def drips(handler: BaseHTTPRequestHandler) -> None:
        _head(handler, speed.SIZE)
        with contextlib.suppress(OSError):
            while not over.wait(0.02):
                handler.wfile.write(b"x" * 1000)
                handler.wfile.flush()

    answers = (drips, _hang_up) if first == "slow" else (_hang_up, drips)
    with _server(_in_turn(*answers)) as url:
        try:
            assert speed.main(["--url", url, "--seconds", "0.5", "--pause", "0"]) == 1
        finally:
            over.set()
    output = capsys.readouterr().out
    assert "::error title=Runner too slow for DWD" in output
    assert "no answer" in output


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
