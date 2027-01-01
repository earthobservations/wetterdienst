# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Stop asking a host that does not answer, for the rest of the remote tests of one run (GH-5458).

A provider that is down costs each test that asks it the client timeout several times over: one attempt of an AEMET
test was six requests of 30 seconds, and a test is run three times. Once `FAILURES` requests in a row to a host got no
answer, from `TESTS` different tests or more, the host is **cut off**: a request to it is not sent and fails at once
with `HostCutOffError`, which is a timeout to the library. Every `PAUSE_SECONDS` one request is let through; an answer
to it ends the cut.

No answer is a connection that fails or times out (not a name that does not resolve, nor a certificate that does not
verify), a 429 and a 5xx. Anything else the host says, a 404 included, is an answer and starts the count again, so a
host that answers anything in between is never cut off. A body that stops after its header is not seen.

A remote test that had a request refused fails, whether it would have skipped, passed its error through or asserted on
it: the caller of `pytest_runtest_call` (`tests/conftest.py`) raises `ServiceDownError`, which is not rerun. A test
that passes all the same stays passed, and is named in the summary.

Only in a run with a deadline (`WD_TEST_DEADLINE`, the CI jobs), and only for remote tests. The state is a file that
the controlling process makes and the xdist workers inherit (`STATE`). The hook is `aiohttp.ClientSession._request`,
which every request of the library goes through.
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiohttp
from filelock import FileLock
from yarl import URL

if TYPE_CHECKING:
    from collections.abc import Generator

#: the environment variable that holds the path of the state file
STATE = "WD_TEST_OUTAGE_STATE"
#: requests in a row without an answer that cut a host off
FAILURES = 4
#: and the different tests they have to come from, so that one test and its reruns cannot do it
TESTS = 2
#: how long a host is not asked before one request tries it again
PAUSE_SECONDS = 300.0
#: a server on this machine is a test's own (a test of this module turns this off)
IGNORE_LOOPBACK = True
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})  # noqa: S104
#: the most tests named per host
_MOST_NAMED = 300
#: held in a tuple, where `freezegun` does not find it to replace it; the same clock in every process of a machine
_CLOCK = (time.monotonic,)

#: the remote test that runs in this process, None between tests
_TEST: list[str | None] = [None]
#: the hosts a request of that test was refused for
_REFUSED: set[str] = set()


class HostCutOffError(aiohttp.ServerTimeoutError):
    """A request that was not sent, as its host did not answer the ones before. A timeout to the library."""


class ServiceDownError(Exception):
    """A remote test that needed a host which is cut off."""


def begin(nodeid: str) -> None:
    """Note the remote test that begins."""
    _TEST[0] = nodeid
    _REFUSED.clear()


def end() -> None:
    """Note that it is over."""
    _TEST[0] = None
    _REFUSED.clear()


def refused() -> list[str]:
    """Name the hosts that a request of the current test was refused for."""
    return sorted(_REFUSED)


@contextmanager
def _state() -> Generator[dict[str, Any]]:
    """Give the state of all hosts, and write it back if it was changed, under the lock of all processes."""
    path = Path(os.environ[STATE])
    with FileLock(f"{path}.lock"):
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = "{}"
        hosts = json.loads(text)
        yield hosts
        if (new := json.dumps(hosts)) != text:
            path.write_text(new, encoding="utf-8")


def _new_host() -> dict[str, Any]:
    return {"failures": 0, "failed_in": [], "open_until": 0.0, "cut": 0, "refused": 0, "met_by": []}


def _admit(host: str, test: str) -> bool:
    """Say whether a request may be sent to `host`, and count it where it may not."""
    with _state() as hosts:
        known = hosts.get(host)
        if not known or not known["open_until"]:
            return True
        now = _CLOCK[0]()
        if now >= known["open_until"]:
            # this one tries it; the others wait for another pause
            known["open_until"] = now + PAUSE_SECONDS
            return True
        known["refused"] += 1
        if test not in known["met_by"] and len(known["met_by"]) < _MOST_NAMED:
            known["met_by"].append(test)
        return False


def _failed(host: str, test: str) -> None:
    with _state() as hosts:
        known = hosts.setdefault(host, _new_host())
        known["failures"] += 1
        if test not in known["failed_in"] and len(known["failed_in"]) < TESTS:
            known["failed_in"].append(test)
        if known["failures"] >= FAILURES and len(known["failed_in"]) >= TESTS:
            if not known["open_until"]:
                known["cut"] += 1
            known["open_until"] = _CLOCK[0]() + PAUSE_SECONDS


def _answered(host: str) -> None:
    with _state() as hosts:
        if known := hosts.get(host):
            known.update(failures=0, failed_in=[], open_until=0.0)


def _is_no_answer(error: BaseException) -> bool:
    if isinstance(error, aiohttp.ClientResponseError):
        return error.status == 429 or error.status >= 500
    # a certificate that does not verify, a TLS alert and a name that does not resolve say nothing about an outage
    if isinstance(error, (ssl.SSLError, ssl.CertificateError, aiohttp.ClientSSLError)):
        return False
    if isinstance(getattr(error, "os_error", None), socket.gaierror):
        return False
    return isinstance(error, (TimeoutError, aiohttp.ClientConnectionError))


def install() -> None:
    """Put the watch into `aiohttp`, once in a process. It acts only in a remote test of a run that has `STATE`."""
    original = aiohttp.ClientSession._request  # noqa: SLF001
    if getattr(original, "watches_for_outages", False):
        return

    async def _request(session: aiohttp.ClientSession, method: str, str_or_url: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        test = _TEST[0]
        host = URL(str_or_url).host if test and os.environ.get(STATE) else None
        if not host or (IGNORE_LOOPBACK and host in _LOOPBACK):
            return await original(session, method, str_or_url, **kwargs)
        if not _admit(host, test):
            _REFUSED.add(host)
            msg = f"service down: {host} did not answer in this run and is not asked again for now"
            raise HostCutOffError(msg)
        try:
            response = await original(session, method, str_or_url, **kwargs)
        except Exception as error:
            if _is_no_answer(error):
                _failed(host, test)
            elif isinstance(error, aiohttp.ClientResponseError):
                _answered(host)
            raise
        if response.status == 429 or response.status >= 500:
            _failed(host, test)
        else:
            _answered(host)
        return response

    _request.watches_for_outages = True  # type: ignore[attr-defined]
    aiohttp.ClientSession._request = _request  # type: ignore[method-assign]  # noqa: SLF001


def start_run() -> Path:
    """Make the state of a run, for the controlling process; the workers inherit where it is."""
    path = Path(tempfile.mkdtemp(prefix="wd-outages-")) / "hosts.json"
    os.environ[STATE] = str(path)
    return path


def report() -> tuple[str, str] | None:
    """Give the hosts that were cut off in this run, as text for the log and as Markdown, None if there were none."""
    if not os.environ.get(STATE):
        return None
    with _state() as hosts:
        cut = {host: known for host, known in hosts.items() if known["cut"]}
    if not cut:
        return None
    lines, markdown = [], ["### Services that were down"]
    for host, known in sorted(cut.items()):
        head = (
            f"{host} did not answer: {known['refused']} requests were not sent, "
            f"and {len(known['met_by'])} tests met that. They are red or ran without it."
        )
        lines += [head, *(f"  {test}" for test in known["met_by"])]
        markdown += ["", head, "", *(f"- `{test}`" for test in known["met_by"])]
    return "\n".join(lines), "\n".join(markdown) + "\n"
