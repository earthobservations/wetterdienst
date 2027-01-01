# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the deadline of a test session (GH-5285)."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

# the one test that fails at once, and one that does not end before the deadline
TESTS = """
import time

def test_that_fails():
    raise AssertionError("the failure that has to be reported")

def test_that_waits():
    time.sleep(600)
"""


@pytest.mark.slow
@pytest.mark.parametrize("summary", ["summary.md", "missing/summary.md"], ids=["summary", "no summary"])
@pytest.mark.parametrize("workers", [[], ["--numprocesses=2"]], ids=["one process", "xdist"])
def test_a_session_at_its_deadline_says_what_has_failed(tmp_path: Path, workers: list[str], summary: str) -> None:
    """The run ends by itself, names the failure and what was still running."""
    (tmp_path / "test_slow.py").write_text(TESTS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    # the root conftest of this suite, loaded as a plugin of a run elsewhere
    environment = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "WD_TEST_DEADLINE": str(time.time() + 20),
        # not that of the job this runs in, whose summary would say that tests did not run
        "GITHUB_STEP_SUMMARY": str(tmp_path / summary),
    }
    environment.pop("PYTEST_XDIST_WORKER", None)
    command = [sys.executable, "-m", "pytest", "-p", "tests.conftest", "--rootdir", str(tmp_path), *workers]
    done = subprocess.run(  # noqa: S603
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=200, check=False
    )
    output = done.stdout + done.stderr
    assert done.returncode == 2, output
    assert "the failure that has to be reported" in output
    assert "The time for this run is up" in output
    assert "test_slow.py::test_that_waits" in output.split("Running now:")[1]
    assert "1 of 2 tests did not run or did not finish" in output
    if (tmp_path / summary).parent.exists():
        assert "- `test_slow.py::test_that_waits`" in (tmp_path / summary).read_text(encoding="utf-8")
