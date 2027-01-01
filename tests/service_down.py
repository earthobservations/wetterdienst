# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Stop asking a host that does not answer, for the remote tests of one run (GH-5458).

A provider that is down costs each test that asks it the client timeout several times over: one attempt of an AEMET
test was six requests of 30 seconds, and a test is run three times. A host is **cut off** once `FAILURES` requests in a
row to it got no answer, which came from `TESTS` different tests or more and took `SPAN_SECONDS` or more, so that a
blip is not one. A request to it is then not sent and fails at once with `HostCutOffError`, which is a timeout to the
library and one it does not ask again. After a pause one request is let through: an answer to it ends the cut, and
without one the next pause is twice as long, from `PAUSE_SECONDS` to `LONGEST_PAUSE_SECONDS`.

No answer is a connection that fails or times out (not a name that does not resolve, nor a certificate that does not
verify) and a 5xx. A timeout shorter than `MIN_TIMEOUT` says nothing: a caller that gives up early may be asking a host
that is only slow. Anything else the host says is an answer and starts the count again, a 404 and a 429 included: a
rate limit is a host that is up, and the tests of one that has it skip on it. A body that stops after its header is not
seen, and a timeout behind a redirect counts against the host that was asked first, as the error names no other.
Where a redirect led to the host that did not answer, the address that redirects is remembered, and is not sent either
while that host is cut off.

A remote test that had a request refused, and that fails or skips because of it (`may_follow_from`), fails: the caller
of `pytest_runtest_call` (`tests/conftest.py`) raises `ServiceDownError`, which is not rerun. A test that passes all
the same stays passed, and is named in the summary. A refusal in the setup of a fixture stays the error it is.

Only in a run with a deadline (`WD_TEST_DEADLINE`, the CI jobs), and only for remote tests. The state is a file that
the controlling process makes and the xdist workers inherit (`STATE`). The hook is `aiohttp.ClientSession._request`,
which every request of the library goes through.
"""

from __future__ import annotations

import hashlib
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
import pytest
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
#: how long the row of failures has to have taken, from the start of its first request
SPAN_SECONDS = 30.0
#: a request begun sooner than this after the last one counted as failed was begun is of the same blip
APART_SECONDS = 1.0
#: a failure that begins this long after the last one starts a new row: two blips are no outage
ROW_GAP_SECONDS = 180.0
#: a timeout shorter than this says nothing about the host: the default of the library is 30 seconds
MIN_TIMEOUT = 25.0
#: how long a host is not asked before one request tries it again, the first time and at most
PAUSE_SECONDS = 60.0
LONGEST_PAUSE_SECONDS = 300.0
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

    #: what `util.network` reads to not ask again, nor wait between tries that are all refused
    wd_not_asked = "cut off in this test run"


class ServiceDownError(Exception):
    """A remote test that needed a host which is cut off."""


def begin(nodeid: str) -> None:
    """Note the remote test that begins."""
    _TEST[0] = nodeid
    _REFUSED.clear()


def new_attempt() -> None:
    """Forget what the attempt before was refused."""
    _REFUSED.clear()


def end() -> None:
    """Note that it is over."""
    _TEST[0] = None
    _REFUSED.clear()


def refused() -> list[str]:
    """Name the hosts that a request of the current test was refused for."""
    return sorted(_REFUSED)


def may_follow_from(error: BaseException, hosts: list[str]) -> bool:
    """Say whether what a test raised may come of the refused requests.

    An assertion, a skip and a `pytest.fail` may: the surfaces turn a failed request into an exit code or a response.
    Another error only where the refusal is in its chain, or names one of the hosts.
    """
    if isinstance(error, (AssertionError, pytest.skip.Exception, pytest.fail.Exception)):
        return True
    seen: set[int] = set()
    link: BaseException | None = error
    while link is not None and id(link) not in seen:
        if isinstance(link, HostCutOffError) or any(host in str(link) for host in hosts):
            return True
        seen.add(id(link))
        link = link.__cause__ or link.__context__
    return False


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
            # whole or not at all: a worker may be killed at any time
            part = path.with_suffix(".part")
            part.write_text(new, encoding="utf-8")
            part.replace(path)


def _new_host() -> dict[str, Any]:
    return {
        "failures": 0,
        "failed_in": [],
        "first_began": 0.0,
        "last_began": 0.0,
        "open_until": 0.0,
        "pause": 0.0,
        "tried_at": None,
        "leads_to": {},
        "cut": 0,
        "refused": 0,
        "met_by": [],
    }


def _admit(host: str, test: str) -> bool:
    """Say whether a request may be sent to `host`, and count it where it may not."""
    with _state() as hosts:
        known = hosts.get(host)
        if not known or not known["open_until"]:
            return True
        now = _CLOCK[0]()
        if now >= known["open_until"]:
            # this one tries it; the others wait for the pause it would begin
            known["tried_at"] = now
            known["open_until"] = now + min(2 * known["pause"], LONGEST_PAUSE_SECONDS)
            return True
        known["refused"] += 1
        if test not in known["met_by"] and len(known["met_by"]) < _MOST_NAMED:
            known["met_by"].append(test)
        return False


def _leads_to(host: str, address: str) -> str | None:
    """Give the host that an address of `host` was redirected to, where that was seen."""
    with _state() as hosts:
        return hosts.get(host, {}).get("leads_to", {}).get(address)


def _redirects(host: str, address: str, target: str) -> None:
    """Note that an address of `host` leads to `target`: `host` itself answered."""
    with _state() as hosts:
        hosts.setdefault(host, _new_host())["leads_to"][address] = target
    _answered(host)


def _failed(host: str, test: str, *, began: float) -> None:
    """Note a request, begun at `began`, that got no answer."""
    with _state() as hosts:
        known = hosts.setdefault(host, _new_host())
        now = _CLOCK[0]()
        if known["open_until"]:
            # only the try lengthens the pause, not a request that was under way when the host was cut off
            if known["tried_at"] is not None and began >= known["tried_at"]:
                known["tried_at"] = None
                known["pause"] = min(2 * known["pause"], LONGEST_PAUSE_SECONDS)
                known["open_until"] = now + known["pause"]
            return
        if known["failures"] and began - known["last_began"] > ROW_GAP_SECONDS:
            known.update(failures=0, failed_in=[])
        elif known["failures"] and began < known["last_began"] + APART_SECONDS:
            return
        if not known["failures"]:
            known["first_began"] = began
        known["failures"] += 1
        known["last_began"] = began
        if test not in known["failed_in"] and len(known["failed_in"]) < TESTS:
            known["failed_in"].append(test)
        if (
            known["failures"] >= FAILURES
            and len(known["failed_in"]) >= TESTS
            and now - known["first_began"] >= SPAN_SECONDS
        ):
            known["cut"] += 1
            known["pause"] = PAUSE_SECONDS
            known["tried_at"] = None
            known["open_until"] = now + PAUSE_SECONDS


def _answered(host: str) -> None:
    with _state() as hosts:
        if known := hosts.get(host):
            known.update(failures=0, failed_in=[], open_until=0.0)


def _gives_up_early(timeout: object) -> bool:
    """Say whether a client's timeout is too short for its end to say anything about the host."""
    limit = timeout if isinstance(timeout, (int, float)) else None
    if isinstance(timeout, aiohttp.ClientTimeout):
        limit = timeout.sock_read or timeout.total
    return limit is not None and limit < MIN_TIMEOUT


def _is_no_answer(error: BaseException) -> bool:
    if isinstance(error, aiohttp.ClientResponseError):
        return error.status >= 500
    # a certificate that does not verify, a TLS alert and a name that does not resolve say nothing about an outage
    if isinstance(error, (ssl.SSLError, ssl.CertificateError, aiohttp.ClientSSLError)):
        return False
    if isinstance(getattr(error, "os_error", None), socket.gaierror):
        return False
    return isinstance(error, (TimeoutError, aiohttp.ClientConnectionError))


def _host_of_error(error: BaseException) -> str | None:
    """Give the host an error of `aiohttp` is about, where it says. A timeout does not."""
    if isinstance(error, aiohttp.ClientResponseError):
        return error.request_info.real_url.host if error.request_info else None
    if isinstance(error, aiohttp.ClientConnectorError):
        return error.host
    return None


def _note_error(error: Exception, host: str, address: str, test: str, *, began: float) -> None:
    """Note what a request to `host` raised."""
    # where a redirect led elsewhere, it is that host that did not answer, and the first one did
    failed = _host_of_error(error) or host
    if failed != host:
        _redirects(host, address, failed)
    if _is_no_answer(error):
        _failed(failed, test, began=began)
    elif isinstance(error, aiohttp.ClientResponseError):
        _answered(failed)


def _note_response(response: aiohttp.ClientResponse, host: str, address: str, test: str, *, began: float) -> None:
    """Note the answer to a request to `host`, which is of another host where it was redirected."""
    answered = response.url.host or host
    if answered != host:
        _redirects(host, address, answered)
    if response.status >= 500:
        _failed(answered, test, began=began)
    else:
        _answered(answered)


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
        # hashed, as an address may carry a credential
        address = hashlib.sha256(f"{str_or_url} {kwargs.get('params')}".encode()).hexdigest()
        for name in (host, _leads_to(host, address)):
            if name and not _admit(name, test):
                _REFUSED.add(name)
                msg = f"service down: {name} did not answer in this run and is not asked again for now"
                raise HostCutOffError(msg)
        began = _CLOCK[0]()
        try:
            response = await original(session, method, str_or_url, **kwargs)
        except Exception as error:
            if not (isinstance(error, TimeoutError) and _gives_up_early(kwargs.get("timeout") or session.timeout)):
                _note_error(error, host, address, test, began=began)
            raise
        _note_response(response, host, address, test, began=began)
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
