# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the hosts that a run stops asking (GH-5458)."""

import asyncio
import os
import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import aiohttp
import pytest
import yaml

from tests import service_down, unrun_tests

ROOT = Path(__file__).parent.parent


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give a run a state of its own."""
    path = tmp_path / "hosts.json"
    monkeypatch.setenv(service_down.STATE, str(path))
    return path


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Give a clock that the test moves."""
    now = [1000.0]
    monkeypatch.setattr(service_down, "_CLOCK", (lambda: now[0],))
    return now


def _fail(now: list[float], host: str, tests: list[str], *, every: float = 30.0) -> None:
    """Have one request of each test wait `every` seconds for an answer that does not come."""
    for test in tests:
        began = now[0]
        now[0] += every
        service_down._failed(host, test, began=began)  # noqa: SLF001


def _admit(host: str, test: str = "test_other") -> bool:
    return service_down._admit(host, test)  # noqa: SLF001


@pytest.mark.usefixtures("state")
def test_a_host_is_cut_off_after_failures_of_two_tests(now: list[float]) -> None:
    """One test, with all its reruns, cannot cut a host off."""
    _fail(now, "down.example", ["a"] * 10)
    assert _admit("down.example")
    _fail(now, "down.example", ["b"])
    assert not _admit("down.example")
    assert _admit("up.example")


@pytest.mark.usefixtures("state")
def test_a_blip_cuts_no_host_off(now: list[float]) -> None:
    """Failures that begin together are one, and a row that took a few seconds is not one of an outage."""
    for test in ["a", "b", "c", "d", "e"]:
        service_down._failed("down.example", test, began=now[0])  # noqa: SLF001
    now[0] += 60
    assert _admit("down.example")
    service_down._answered("down.example")  # noqa: SLF001
    _fail(now, "down.example", ["a", "b", "a", "b", "a", "b"], every=2)
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_an_answer_starts_the_count_again(now: list[float]) -> None:
    """A host that answers anything in between is not cut off."""
    _fail(now, "down.example", ["a", "b", "c"])
    service_down._answered("down.example")  # noqa: SLF001
    _fail(now, "down.example", ["a", "b", "c"])
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_one_request_tries_a_host_again_after_a_pause_that_grows(now: list[float]) -> None:
    """The others wait, and an answer ends the cut."""
    _fail(now, "down.example", ["a", "b", "a", "b"])
    for pause in [60, 120, 240, 300, 300]:
        now[0] += pause - 31
        assert not _admit("down.example")
        now[0] += 31
        assert _admit("down.example")
        assert not _admit("down.example")
        # the try gets no answer
        _fail(now, "down.example", ["c"])
        assert not _admit("down.example")
    service_down._answered("down.example")  # noqa: SLF001
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_requests_under_way_at_the_cut_do_not_lengthen_the_pause(now: list[float]) -> None:
    """Only the try does, which is sent after the first pause."""
    _fail(now, "down.example", ["a", "b", "a", "b"])
    cut = now[0]
    for late in [5, 12, 19]:
        now[0] = cut + late
        service_down._failed("down.example", "c", began=cut + late - 30)  # noqa: SLF001
    now[0] = cut + service_down.PAUSE_SECONDS
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_failures_far_apart_are_not_one_row(now: list[float]) -> None:
    """Two blips of a host that is rarely asked are no outage."""
    _fail(now, "down.example", ["a", "b", "c"], every=2)
    now[0] += 1200
    _fail(now, "down.example", ["d"])
    assert _admit("down.example")


@pytest.mark.parametrize(
    ("timeout", "early"),
    [(10, True), (30, False), (aiohttp.ClientTimeout(sock_read=10), True), (aiohttp.ClientTimeout(total=None), False)],
)
def test_a_short_timeout_says_nothing_about_a_host(timeout: object, *, early: bool) -> None:
    """NCEI is given 10 seconds before its mirror is asked, which a slow host can take (GH-5458)."""
    assert service_down._gives_up_early(timeout) is early  # noqa: SLF001


def test_an_error_of_another_host_is_left_as_it_is() -> None:
    """A test of a host that is up is not blamed on a side service that is down."""
    follows = service_down.may_follow_from
    assert follows(AssertionError("assert 504 == 200"), ["down.example"])
    assert follows(ValueError("Failed to download https://down.example/x"), ["down.example"])
    cut = OSError()
    cut.__cause__ = service_down.HostCutOffError()
    assert follows(cut, ["down.example"])
    # raised by the library without its cause
    cut = OSError()
    cut.wd_not_asked = service_down.HostCutOffError.wd_not_asked
    assert follows(cut, ["down.example"])
    assert not follows(ValueError("Failed to download https://up.example/x"), ["down.example"])


@pytest.mark.usefixtures("state")
def test_the_report_names_the_hosts_that_were_cut_off(now: list[float]) -> None:
    """A host that only left a request or two unanswered is named, without being called cut off."""
    assert service_down.report() is None
    _fail(now, "down.example", ["a", "b", "a", "b"])
    assert not _admit("down.example", "tests/test_x.py::test_y")
    _fail(now, "blip.example", ["a", "b"])
    service_down._unanswered("down.example")  # noqa: SLF001
    service_down._unanswered("slow.example")  # noqa: SLF001
    text, markdown, cut = service_down.report()
    assert cut
    assert "down.example left 1 requests unanswered and was cut off: 1 more were not sent" in text
    assert "slow.example left 1 requests unanswered\n" in text
    assert "tests/test_x.py::test_y" in markdown
    assert "blip.example" not in text + markdown


def test_unrun_tests_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test is done with its teardown, not with the call that is rerun."""
    monkeypatch.setattr(unrun_tests, "_COLLECTED", {})
    monkeypatch.setattr(unrun_tests, "_DONE", {})
    monkeypatch.setattr(unrun_tests, "_AGAIN", {})
    monkeypatch.setattr(unrun_tests, "COLLECTION", threading.Event())
    assert "collection had not finished" in unrun_tests.report()[0]
    unrun_tests.collected(["a.py::one", "a.py::two", "b.py::three"])
    unrun_tests.reported("a.py::one", "teardown", "passed")
    unrun_tests.reported("a.py::two", "call", "rerun")
    unrun_tests.reported("a.py::two", "teardown", "passed")
    # a teardown that fails too is reported as a rerun, and the last attempt ends the test
    unrun_tests.reported("b.py::three", "call", "rerun")
    unrun_tests.reported("b.py::three", "teardown", "rerun")
    # a crashed attempt has no teardown, and the one of the attempt after it ends the test
    unrun_tests.collected(["c.py::crashes"])
    unrun_tests.reported("c.py::crashes", "???", "rerun")
    assert "`c.py::crashes`" in unrun_tests.report()[1]
    unrun_tests.reported("c.py::crashes", "teardown", "passed")
    text, markdown = unrun_tests.report()
    assert "c.py" not in text
    assert "2 of 4 tests did not run or did not finish" in text
    assert "1  a.py" in text
    assert "`a.py::two`" in markdown
    assert "a.py::one" not in text + markdown


@pytest.mark.usefixtures("state")
def test_a_failure_behind_a_redirect_cuts_no_host_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """The host that redirects has answered, and it is the only one that could be refused."""
    monkeypatch.setattr(service_down, "IGNORE_LOOPBACK", False)
    monkeypatch.setattr(service_down, "FAILURES", 1)
    monkeypatch.setattr(service_down, "TESTS", 1)
    monkeypatch.setattr(service_down, "SPAN_SECONDS", 0)
    asked: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            if self.path == "/moved":
                self.send_response(503)
            else:
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/moved")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    async def ask() -> int:
        url = f"http://127.0.0.1:{server.server_address[1]}/old"
        async with aiohttp.ClientSession() as session, session.get(url) as response:
            return response.status

    service_down.install()
    service_down.begin("test_redirect")
    try:
        assert [asyncio.run(ask()) for _ in range(2)] == [503, 503]
    finally:
        service_down.end()
        server.shutdown()
        server.server_close()
    assert asked == ["/old", "/moved", "/old", "/moved"]
    # the summary names it all the same, and nothing is cut off
    text, _, cut = service_down.report()
    assert "localhost left 2 requests unanswered" in text
    assert "127.0.0.1 left" not in text
    assert not cut


@contextmanager
def _silent_server() -> Generator[tuple[str, list[str]]]:
    """Serve a host that takes every request and answers none, and count what it is asked."""
    asked: list[str] = []
    over = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            over.wait(30)

        do_HEAD = do_GET  # noqa: N815

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", asked
    finally:
        over.set()
        server.shutdown()
        server.server_close()


# six tests of one silent host: three that let the failure through, one whose REST-like assertion fails, one that skips
# itself, and one that tolerates the host and passes
CHILD = """
import pytest

from tests import service_down
from wetterdienst.util.network import download_file

service_down.IGNORE_LOOPBACK = False
service_down.MIN_TIMEOUT = service_down.SPAN_SECONDS = service_down.APART_SECONDS = 0

def ask(tmp_path, name):
    return download_file(
        f"{URL}/{name}", cache_dir=tmp_path, client_kwargs={"timeout": 0.3}, cache_disable=True
    )

@pytest.mark.remote
@pytest.mark.parametrize("number", range(3))
def test_raises(tmp_path, number):
    ask(tmp_path, number).raise_if_exception()

@pytest.mark.remote
def test_asserts(tmp_path):
    assert ask(tmp_path, "asserts").status == 200

@pytest.mark.remote
def test_skips(tmp_path):
    ask(tmp_path, "skips")
    pytest.skip("upstream did not answer")

@pytest.mark.remote
def test_passes_without_it(tmp_path):
    ask(tmp_path, "passes")
"""


@pytest.mark.slow
@pytest.mark.parametrize("workers", [[], ["--numprocesses=2", "--dist=worksteal"]], ids=["one process", "xdist"])
def test_a_run_stops_asking_a_silent_host_and_says_so(tmp_path: Path, workers: list[str]) -> None:
    """The tests that meet the cut fail, are not rerun, and the summaries name the host."""
    summary = tmp_path / "summary.md"
    with _silent_server() as (url, asked):
        (tmp_path / "test_down.py").write_text(f"URL = {url!r}\n" + CHILD, encoding="utf-8")
        (tmp_path / "pytest.ini").write_text(
            "[pytest]\nmarkers =\n    remote: internet\n"
            "addopts = -p pytester -rfEs --reruns 2 --only-rerun FSTimeoutError --rerun-except ^ServiceDownError:\n",
            encoding="utf-8",
        )
        environment = {
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "WD_TEST_DEADLINE": "9999999999",
            "GITHUB_STEP_SUMMARY": str(summary),
        }
        environment.pop("PYTEST_XDIST_WORKER", None)
        command = [sys.executable, "-m", "pytest", "-p", "tests.conftest", "--rootdir", str(tmp_path), *workers]
        done = subprocess.run(  # noqa: S603
            command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=200, check=False
        )
    output = done.stdout + done.stderr
    assert done.returncode == 1, output
    assert "services that did not answer" in output
    assert "and was cut off" in output
    assert "ServiceDownError: service down: 127.0.0.1" in output
    assert "### Services that did not answer" in summary.read_text(encoding="utf-8")
    # six tests of six requests each without the cut; one test and its reruns send six before a second one can cut it
    assert len(asked) <= 12, asked


def test_the_pull_request_leg_has_its_other_tests_in_the_offline_job() -> None:
    """The pull request leg runs the `remote` tests alone, and the `offline` job the rest on the same platform."""
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))["jobs"]
    step = next(step for step in jobs["remote"]["steps"] if step.get("name") == "Run tests")
    assert 'poe "test:remote"' in step["run"]
    assert "pull_request" in step["run"]
    assert "poe test\n" in step["run"]
    offline = jobs["offline"]["strategy"]["matrix"]
    assert "ubuntu-latest" in offline["os"]
    assert "3.15" in offline["python-version"]
    assert '"os":"ubuntu-latest","python-version":"3.15"' in jobs["remote"]["strategy"]["matrix"]
    assert jobs["offline"]["if"] == "${{ github.event_name != 'schedule' }}"
