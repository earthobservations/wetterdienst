# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the watchdogs: of an offline test which does not end (GH-3723), of a slow remote one (GH-5205)."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests import conftest

_ROOT = Path(__file__).parent.parent

needs_itimer = pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="needs setitimer (not on Windows)")


@needs_itimer
def test_a_test_that_spins_is_failed_with_the_stacks_of_the_threads() -> None:
    """A busy loop is interrupted, and the error says where each thread was."""
    started = threading.Event()
    stop = threading.Event()
    waiting = threading.Thread(target=lambda: (started.set(), stop.wait(30)), name="stays-waiting", daemon=True)
    waiting.start()
    started.wait(5)

    def spin() -> None:
        with conftest._fail_if_hung(0.3):  # noqa: SLF001
            while True:
                pass

    try:
        with pytest.raises(conftest.HungTestError, match=r"did not end within 0\.3 seconds") as raised:
            spin()
    finally:
        stop.set()

    assert "Thread 'stays-waiting'" in str(raised.value)
    assert "Thread 'MainThread'" in str(raised.value)


@needs_itimer
def test_a_test_that_blocks_is_failed_too() -> None:
    """A wait that never returns, the join of a thread that does not end, is interrupted as well."""
    never = threading.Event()

    def block() -> None:
        with conftest._fail_if_hung(0.3):  # noqa: SLF001
            never.wait(30)

    with pytest.raises(conftest.HungTestError):
        block()


@needs_itimer
def test_a_test_that_ends_leaves_the_timer_and_the_handler_it_found() -> None:
    """After the test the alarm is the one that was running (the fixture's own), and the handler the one before."""
    previous = signal.signal(signal.SIGALRM, signal.SIG_IGN)
    before = signal.getitimer(signal.ITIMER_REAL)
    try:
        with conftest._fail_if_hung(30):  # noqa: SLF001
            pass
        after = signal.getitimer(signal.ITIMER_REAL)
        assert (after[0] > 0) == (before[0] > 0)
        assert after[0] <= before[0] or before[0] == 0
        assert signal.getsignal(signal.SIGALRM) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGALRM, previous)


def test_the_stderr_of_the_process_is_kept_for_the_stacks() -> None:
    """The stacks of a hang are written to the stderr from before the capture of a test, a file of its own."""
    assert conftest._REAL_STDERR is not None  # noqa: SLF001
    assert conftest._REAL_STDERR.fileno() > 2  # noqa: SLF001


def test_without_a_timer_the_process_is_ended_with_the_stacks() -> None:
    """Where `setitimer` is missing (Windows), the process ends at the time, which xdist reports as a crash."""
    script = textwrap.dedent(
        """
        import signal, threading
        if hasattr(signal, "setitimer"):
            del signal.setitimer
        from tests import conftest

        with conftest._fail_if_hung(1):
            threading.Event().wait(60)
        """
    )

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode != 0
    assert "Timeout (0:00:01)!" in result.stderr


def _wait_in_short_steps() -> None:
    """Wait as `fsspec.asyn.sync` does: on an event, a second at a time."""
    never = threading.Event()
    for _ in range(600):
        never.wait(0.1)


@needs_itimer
def test_a_slow_remote_test_is_failed_and_told_of_the_time_limit() -> None:
    """The error names the limit and is no `Exception`, and the alarm and its handler are gone after it."""
    previous = signal.getsignal(signal.SIGALRM)

    with (
        pytest.raises(conftest.RemoteTimeLimitError, match=r"time limit of a remote test, 0\.3 seconds"),
        conftest._fail_over_time_limit(0.3),  # noqa: SLF001
    ):
        _wait_in_short_steps()

    assert not issubclass(conftest.RemoteTimeLimitError, Exception)
    assert signal.getsignal(signal.SIGALRM) is previous


def test_without_the_alarm_a_remote_test_has_no_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows: nothing is armed, not the end of the process either, which would have the test run again."""
    monkeypatch.delattr(signal, "setitimer", raising=False)
    armed = []
    monkeypatch.setattr(conftest, "_end_the_process_after", armed.append)

    with conftest._fail_over_time_limit(0.01):  # noqa: SLF001
        time.sleep(0.05)

    assert not armed


@needs_itimer
def test_a_thread_pool_that_is_waited_for_does_not_hold_the_time_limit_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first interruption leaves the pool, which waits for its threads: the next one ends the wait."""
    monkeypatch.setattr(conftest, "_REMOTE_TIME_LIMIT_AGAIN", 0.3)
    release = threading.Event()
    started = time.monotonic()

    try:
        with (
            pytest.raises(conftest.RemoteTimeLimitError),
            conftest._fail_over_time_limit(0.3),  # noqa: SLF001
            ThreadPoolExecutor(1) as pool,
        ):
            list(pool.map(release.wait, [30]))
    finally:
        release.set()

    assert time.monotonic() - started < 20


_SLOW_REMOTE = """
import time
from pathlib import Path

import pytest

from tests import conftest

conftest._REMOTE_TIME_LIMIT = 0.5


def _take(name, seconds):
    with Path(__file__).with_name(f"{name}.count").open("a") as count:
        count.write("x")
    for _ in range(int(seconds * 10)):
        time.sleep(0.1)


@pytest.mark.remote
def test_slow():
    try:
        _take("slow", 30)
    except Exception:
        pytest.fail("an `except Exception` took the time limit")


def test_after_the_timed_out_one():
    from wetterdienst.util import network

    assert network.MAX_DOWNLOAD_SECONDS == 0.5


@pytest.mark.remote
@pytest.mark.time_limit(20)
def test_with_a_limit_of_its_own():
    _take("own", 1)


@pytest.mark.remote
@pytest.mark.time_limit(seconds=30)
def test_after():
    from wetterdienst.util import network

    assert network.MAX_DOWNLOAD_SECONDS == 30
"""


@needs_itimer
def test_a_slow_remote_test_fails_once_and_the_run_goes_on(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is not skipped as an outage and not run again, a marker raises the limit, and the next test reports."""
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(_ROOT), os.environ.get("PYTHONPATH", "")])))
    pytester.makeconftest("pytest_plugins = ['tests.conftest']\n")
    pytester.makepyfile(test_inner=_SLOW_REMOTE)
    pytester.makeini(
        "[pytest]\nmarkers =\n    remote: x\n    time_limit(seconds): x\n"
        "reruns = 2\naddopts = --only-rerun HungTestError --rerun-except ^RemoteTimeLimitError:\n"
    )

    result = pytester.runpytest_subprocess("-p", "no:randomly", "-p", "no:cacheprovider", "-rf")

    result.assert_outcomes(failed=1, passed=3)
    result.stdout.fnmatch_lines(["*RemoteTimeLimitError: the test ran into the time limit of a remote test, 0.5*"])
    assert (pytester.path / "slow.count").read_text() == "x"
