# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the hosts that a run stops asking (GH-5458)."""

import os
import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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


def _fail(host: str, tests: list[str]) -> None:
    for test in tests:
        service_down._failed(host, test)  # noqa: SLF001


def _admit(host: str, test: str = "test_other") -> bool:
    return service_down._admit(host, test)  # noqa: SLF001


@pytest.mark.usefixtures("state")
def test_a_host_is_cut_off_after_failures_of_two_tests() -> None:
    """One test, with all its reruns, cannot cut a host off."""
    _fail("down.example", ["a"] * 10)
    assert _admit("down.example")
    _fail("down.example", ["b"])
    assert not _admit("down.example")
    assert _admit("up.example")


@pytest.mark.usefixtures("state")
def test_an_answer_starts_the_count_again() -> None:
    """A host that answers anything in between is not cut off."""
    _fail("down.example", ["a", "b", "c"])
    service_down._answered("down.example")  # noqa: SLF001
    _fail("down.example", ["a", "b", "c"])
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_one_request_tries_a_host_again_after_the_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    """The others wait for another pause, and an answer ends the cut."""
    now = [1000.0]
    monkeypatch.setattr(service_down, "_CLOCK", (lambda: now[0],))
    _fail("down.example", ["a", "b", "a", "b"])
    now[0] += service_down.PAUSE_SECONDS - 1
    assert not _admit("down.example")
    now[0] += 1
    assert _admit("down.example")
    assert not _admit("down.example")
    service_down._answered("down.example")  # noqa: SLF001
    assert _admit("down.example")


@pytest.mark.usefixtures("state")
def test_the_report_names_the_hosts_that_were_cut_off() -> None:
    """A host that only failed a few times is not named."""
    assert service_down.report() is None
    _fail("down.example", ["a", "b", "a", "b"])
    _fail("blip.example", ["a", "b"])
    assert not _admit("down.example", "tests/test_x.py::test_y")
    text, markdown = service_down.report()
    assert "down.example did not answer: 1 requests were not sent" in text
    assert "tests/test_x.py::test_y" in markdown
    assert "blip.example" not in text + markdown


def test_unrun_tests_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test is done with its teardown, not with the call that is rerun."""
    monkeypatch.setattr(unrun_tests, "_COLLECTED", {})
    monkeypatch.setattr(unrun_tests, "_DONE", {})
    monkeypatch.setattr(unrun_tests, "COLLECTION", threading.Event())
    assert "collection had not finished" in unrun_tests.report()[0]
    unrun_tests.collected(["a.py::one", "a.py::two", "b.py::three"])
    unrun_tests.reported("a.py::one", "teardown", "passed")
    unrun_tests.reported("a.py::two", "call", "rerun")
    text, markdown = unrun_tests.report()
    assert "2 of 3 tests did not run or did not finish" in text
    assert "1  a.py" in text
    assert "`a.py::two`" in markdown
    assert "a.py::one" not in text + markdown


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
    assert "services that were down" in output
    assert "127.0.0.1 did not answer" in output
    assert "ServiceDownError: service down: 127.0.0.1" in output
    assert "### Services that were down" in summary.read_text(encoding="utf-8")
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
