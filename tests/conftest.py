# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Fixtures for tests."""

import datetime as dt
import errno
import faulthandler
import importlib.util
import ipaddress
import os
import platform
import re
import shutil
import signal
import socket
import ssl
import sys
import threading
import time
import traceback
from collections.abc import Collection, Generator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import urlsplit

import pytest
from aiohttp import ClientSSLError

from tests import service_down, unrun_tests
from wetterdienst import Info, Options, Settings
from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.model.processing_note import PROCESSING_NOTE
from wetterdienst.util.eccodes import bufr_is_available
from wetterdienst.util.network import UpstreamMaintenanceError, _worth_retrying

IS_CI = bool(os.environ.get("CI"))
IS_LINUX = platform.system() == "Linux"
IS_WINDOWS = platform.system() == "Windows"
IS_PYTHON_3_14 = sys.version_info[:2] == (3, 14)
BUFR_AVAILABLE = bufr_is_available()

info = Info()

#: the members of the `metadata` block that every JSON answer has, whatever was asked for
RESPONSE_METADATA_ALWAYS = frozenset(
    {
        "api_version",
        "schema_version",
        "retrieved_at",
        "data_updated_at",
        "provider",
        "producer",
        "processing_note",
        "request",
        "counts",
        "crs",
        "warnings",
    },
)
#: the members `with_metadata` adds to the block
RESPONSE_METADATA_HEAVY = frozenset({"parameters", "quality"})
#: ECCC's credit line: the second sentence is the one section 3 of its data server licence says "you must use" where
#: no statement is specified, the first is the licence's example of attributing the originator
ECCC_ATTRIBUTION = (
    "Data Source: Environment and Climate Change Canada. Contains information licenced under the Data Server "
    "End-use Licence of Environment and Climate Change Canada."
)


def assert_response_metadata(block: dict, metadata: dict, *, with_metadata: bool = False) -> None:
    """Check the `metadata` block of an answer: its members, and the producer and provider it names.

    The block is always there; `with_metadata` adds the parameters and the quality flags to it. The
    `metadata` fixture holds the producer and the provider, the rest is read off the request.
    """
    assert set(block) == RESPONSE_METADATA_ALWAYS | (RESPONSE_METADATA_HEAVY if with_metadata else frozenset())
    assert block["producer"] == metadata["producer"]
    assert block["provider"] == metadata["provider"]


def is_no_such_option(output: str, option: str) -> bool:
    """Say whether click's output refuses an option it does not have, in the words of any click the floor allows.

    click before 8.4 says `No such option: --x`, from 8.4 on `No such option '--x'`.
    """
    return f"No such option '{option}'" in output or f"No such option: {option}" in output


def is_html_document(output: str) -> bool:
    """Say whether an HTML export is a whole document rather than a fragment.

    A page leads with a doctype, or begins straight at ``<html>``, as the library that wrote it chose.
    """
    return output.lstrip().lower().startswith(("<!doctype html>", "<html>"))


def _is_server_fault(failure: Exception) -> bool:
    """Say whether a failure carries the status of a 5xx that is no `ClientResponseError`.

    AEMET reports its own faults as the `estado` of the envelope of an HTTP 200, and the reader raises
    that as a `DownloadError` caused by an error that holds the `estado` as `status` (GH-2965).
    """
    status = getattr(failure, "status", None)
    return isinstance(status, int) and status >= HTTPStatus.INTERNAL_SERVER_ERROR


#: Hosts that any machine running this suite reaches: where its dependencies came from.
_CONNECTIVITY_PROBES = (("pypi.org", 443), ("github.com", 443))
#: What a connection that a host did not take up fails with: it timed out, was refused or reset, or has no route
#: to the host (`EHOSTUNREACH`) or to its network (`ENETUNREACH`, what a runner reports for an address, an IPv6 one
#: say, that its interface has no route to). On Windows `errno` carries the Winsock codes (10060, 10061, ...), so
#: these are the same names there.
_UNANSWERED_ERRNOS = frozenset(
    {errno.ETIMEDOUT, errno.ECONNREFUSED, errno.ECONNRESET, errno.EHOSTUNREACH, errno.ENETUNREACH}
)
#: `ERROR_SEM_TIMEOUT`, "The semaphore timeout period has expired": how Windows reports a connect that timed out
#: through the overlapped I/O asyncio uses, as a plain `OSError` that no `errno` names.
_WINDOWS_SEMAPHORE_TIMEOUT = 121


def _runner_has_network() -> bool:
    """Say whether this machine can open a connection to hosts that are not the one under test."""
    for host, port in _CONNECTIVITY_PROBES:
        try:
            with socket.create_connection((host, port), timeout=5):
                return True
        except OSError:
            continue
    return False


def _host_did_not_answer(failure: BaseException | None) -> bool:
    """Say whether the `OSError` under a `NoInternetError` is a host that did not take up the connection.

    A timeout, a refusal, a reset or abort, or no route to the host or its network. Not a name that did not resolve
    (`socket.gaierror`): that is also what a decommissioned or misspelt host looks like, which this
    suite has to be able to fail on.

    A connection that was refused, reset or aborted is told by its class (`ConnectionError`) as well as by
    `errno`: asyncio raises a Windows `[WinError 64] The specified network name is no longer available` as a
    `ConnectionResetError`, and its `errno` (probably `EINVAL`, which CPython has no better mapping of that
    code for) is not `ECONNRESET`. That error failed three hubeau.eaufrance.fr tests as no outage (GH-2522).
    """
    if not isinstance(failure, OSError) or isinstance(failure, socket.gaierror):
        return False
    return (
        isinstance(failure, (TimeoutError, ConnectionError))
        or failure.errno in _UNANSWERED_ERRNOS
        or getattr(failure, "winerror", None) == _WINDOWS_SEMAPHORE_TIMEOUT
    )


def _host_of(failure: NoInternetError) -> str | None:
    """Name the host a `NoInternetError` could not reach, from the URL its message gives."""
    found = re.search(r"could not reach (\S+)", str(failure))
    return urlsplit(found.group(1)).hostname if found else None


def _is_upstream_outage(error: Exception, unresolved_hosts: Collection[str] = ()) -> bool:
    """Say whether a failure is the upstream not answering, by the rule `skip_if_upstream_unavailable` states."""
    # a download raised through `File.raise_if_exception` carries the failure as its cause
    failure = error.__cause__ if isinstance(error, DownloadError) and error.__cause__ else error
    if isinstance(failure, NoInternetError):
        cause = failure.__cause__
        unanswered = _host_did_not_answer(cause) or (
            isinstance(cause, socket.gaierror) and _host_of(failure) in unresolved_hosts
        )
        return unanswered and _runner_has_network()
    # a TLS failure is no outage for a test, though the library asks again for a handshake the server
    # fumbled: one that is still failing after those attempts is a failure to look at (GH-3533)
    if isinstance(failure, (ClientSSLError, ssl.SSLError)):
        return False
    return isinstance(failure, Exception) and (
        _worth_retrying(failure) or _is_server_fault(failure) or isinstance(failure, UpstreamMaintenanceError)
    )


@contextmanager
def skip_if_upstream_unavailable(*, unresolved_hosts: Collection[str] = ()) -> Generator[None]:
    """Skip a remote test whose upstream did not answer, rather than fail it.

    For a test that asserts what upstream publishes, a request that timed out or met a 5xx says
    nothing either way, and failing on it reports a provider's bad few minutes as a regression here.

    The rule, in full. It skips on:

    - what `_worth_retrying` names -- a timeout, a dropped connection, a body cut off mid-read, a
      5xx -- which `download_file` asks twice, so a request made through it is skipped on only after
      its second attempt failed as well;
    - a 5xx that arrives as the status of an envelope rather than of the response (AEMET);
    - a redirect to the maintenance page of a platform (`UpstreamMaintenanceError`: data.gouv.fr answers every
      request of its maintenance windows with a redirect to `sorry.data.gouv.fr`, GH-3400), which is not asked again;
    - a `NoInternetError` whose connection timed out, was refused, reset or aborted, or had no route (a
      Windows runner's "semaphore timeout" and "network name is no longer available" included), *and*
      only while this machine can still connect to other hosts (`_runner_has_network`), so a runner
      that has lost its network is red and not a wall of skips (GH-2640).

    It does not skip on anything else, and in particular not on:

    - a 4xx. A 404 is upstream answering and the likelier cause is a URL built wrong, which is what
      such a test is there to catch; a 400 or a 429 the same. A 401 or a 403 is a credential
      refused, and a `CredentialRejectedError` is a CI
      configuration failure that has to stay red (a rejected AEMET key).
    - a name that does not resolve (`socket.gaierror`): a decommissioned or misspelt host looks just
      like it, and a test that never reaches its host proves nothing, so it fails. Except for a host
      named in ``unresolved_hosts``, whose name a runner's resolver is known to fail on while it
      resolves every other (`frost.met.no` on the macOS runners, GH-3252): that skips, again only while
      `_runner_has_network`. A test names such a host through the `resolver_fails` marker, for the
      platform it was seen on, so the same failure on the others still fails.
    - a TLS failure, an assertion, or any other exception: a wrong answer is not an outage.

    Usable as a decorator or around the calls that reach upstream.

    Every test marked `remote` is already run inside it (`pytest_runtest_call` below, GH-2522), so
    it is for a block that has to be skipped alone: one inside a test that catches what it raises,
    where the exception never reaches the hook.
    """
    try:
        yield
    except Exception as error:
        if _is_upstream_outage(error, unresolved_hosts):
            pytest.skip(f"upstream did not answer: {error!r}")
        raise


def skip_if_upstream_problem(response: Any) -> None:  # noqa: ANN401
    """Skip a remote test whose REST answer says that the data provider did not answer in time.

    The REST API turns a failed provider request into a problem before the exception can reach
    `skip_if_upstream_unavailable`, and documents which 5xx is the provider's. Only a 504 of kind
    `upstream-timeout` skips: the provider did not answer in time, which is what a timeout is for
    `skip_if_upstream_unavailable` too. Not skipped, each for a reason of its own:

    - a 504 `request-timeout`: this server gave up, which a request too large for it also does, and so does an
      image that a slow runner takes longer than 60 seconds to render: nothing in it says the provider was slow;
    - a 503 `upstream-unreachable`: it does not say why the connection failed, and a name that does
      not resolve (see `skip_if_upstream_unavailable`) is one;
    - a 502 `upstream-failed`: the provider sent what the parser did not expect, which can be our
      parser's defect;
    - a 503 `server-busy`, a 4xx (a credential refused among them) and a 500.
    """
    if response.status_code != HTTPStatus.GATEWAY_TIMEOUT:
        return
    try:
        kind = str(response.json().get("type", ""))
    except ValueError:
        return
    if kind.rsplit(":", 1)[-1] == "upstream-timeout":
        pytest.skip(f"upstream did not answer: HTTP {response.status_code} {kind}")


#: Frost's name on the macOS runners (GH-3252): their resolver answers SERVFAIL for `frost.met.no`, a CNAME into
#: another DNSSEC-signed zone, while it resolves `api.met.no` and every other host of the run. Linux and Windows
#: resolve it in the same runs, so a host that is really gone still fails there.
FROST_RESOLVER_ON_MACOS = pytest.mark.resolver_fails("frost.met.no", platform="darwin")


#: set on a test whose call ran into its time limit
_TIMED_OUT = pytest.StashKey[bool]()


def _time_limit_of(item: pytest.Item) -> float:
    """Read how long the call of a remote test may take: what its `time_limit` marker names, else the default."""

    def named(seconds: float) -> float:
        return seconds

    marker = item.get_closest_marker("time_limit")
    return named(*marker.args, **marker.kwargs) if marker else _REMOTE_TIME_LIMIT


def _unresolved_hosts_of(item: pytest.Item) -> tuple[str, ...]:
    """Read the hosts a test's `resolver_fails` marker names, on the platform the marker is meant for.

    ``@pytest.mark.resolver_fails("frost.met.no", platform="darwin")``: a `sys.platform` that is not the
    one given leaves the list empty. Without ``platform`` the hosts apply everywhere.
    """
    hosts: list[str] = []
    for marker in item.iter_markers("resolver_fails"):
        platform_name = marker.kwargs.get("platform")
        if platform_name is None or sys.platform == platform_name:
            hosts.extend(marker.args)
    return tuple(hosts)


def _rerun_will_retry(item: pytest.Item, error: BaseException) -> bool:
    """Say whether pytest-rerunfailures is going to run this test again because of ``error``.

    It reruns a failure while the attempts for it last, and with ``--only-rerun`` only one that
    names the patterns -- matched, as it does, against the type and message of the error and of
    whatever it was raised from or while handling. A skip is not a failure, so a test that skipped
    on a timeout would never be asked a second time.

    ``--rerun-except`` is the other way round (GH-4053): an error of the chain that matches it is never rerun, whatever
    ``--only-rerun`` says, as the plugin decides it (the chain of its causes, not of what it was raised while
    handling). The rate limit of a provider is one, though its cause is a 429 that ``--only-rerun`` matches.

    Only the global ``reruns``, ``--only-rerun`` and ``--rerun-except`` (option or ini) are modelled, which is all this
    suite sets: not the ``flaky`` marker's own ``only_rerun``, ``rerun_except`` or ``condition``.
    """
    if not item.config.pluginmanager.hasplugin("rerunfailures"):
        return False
    from pytest_rerunfailures import get_reruns_count  # noqa: PLC0415 -- only there with the plugin

    if getattr(item, "execution_count", 1) > (get_reruns_count(item) or 0):
        return False
    excepted = item.config.getoption("rerun_except") or item.config.getini("rerun_except")
    causes: set[int] = set()
    cause: BaseException | None = error
    while cause is not None and id(cause) not in causes:
        causes.add(id(cause))
        if any(re.search(pattern, f"{type(cause).__name__}: {cause}") for pattern in excepted):
            return False
        cause = cause.__cause__
    patterns = item.config.getoption("only_rerun") or item.config.getini("only_rerun")
    if not patterns:
        return True
    seen: set[int] = set()
    chained: BaseException | None = error
    while chained is not None and id(chained) not in seen:
        seen.add(id(chained))
        if any(re.search(pattern, f"{type(chained).__name__}: {chained}") for pattern in patterns):
            return True
        chained = chained.__cause__ or (None if chained.__suppress_context__ else chained.__context__)
    return False


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    """Run a `remote` test inside `skip_if_upstream_unavailable`, so an outage skips it (GH-2522).

    A remote test asserts what an upstream publishes, and failing it on a timeout or a 5xx reports
    that upstream's bad few minutes as a regression here. Done for every `remote` test rather than
    decorated onto each, because that is what the marker says -- the test needs the internet -- and
    a decorator left off one is how most of the suite came to fail on outages. The classification
    is the helper's, so a 404, a 4xx or an assertion still fails the test.

    An error that pytest-rerunfailures is going to retry is left to it, and skipped only once the
    attempts are used up: this suite reruns a timeout or a 5xx twice, and a test that passes on the
    second try should still pass rather than skip.

    The call is also held to the time limit of a remote test (`_REMOTE_TIME_LIMIT`, or what the test names with
    `@pytest.mark.time_limit`), each attempt to its own, except on Windows (see `_fail_over_time_limit`). A test that
    runs into it fails: it does not skip, and it is not run again.

    A test that fails or skips because of a host which is cut off (`tests/service_down.py`, GH-5458) fails with
    `ServiceDownError` instead, and is not rerun.

    Not applied to the setup phase: a fixture that downloads and meets an outage still errors.
    Nor does it reach a test that goes through the CLI or the REST API, which turn a failed request
    into an exit code or a response before the exception can get here.
    """
    if item.get_closest_marker("remote") is None:
        return (yield)
    try:
        with _fail_over_time_limit(_time_limit_of(item)):
            return (yield)
    except RemoteTimeLimitError:
        item.stash[_TIMED_OUT] = True
        raise
    except (Exception, pytest.skip.Exception, pytest.fail.Exception) as error:
        if (hosts := service_down.refused()) and service_down.may_follow_from(error, hosts):
            msg = f"service down: {', '.join(hosts)} did not answer in this run; the error below may follow from it"
            raise service_down.ServiceDownError(msg) from error
        if not isinstance(error, Exception):
            raise
        if _rerun_will_retry(item, error):
            raise
        try:
            with skip_if_upstream_unavailable(unresolved_hosts=_unresolved_hosts_of(item)):
                raise
        except pytest.skip.Exception as skipped:
            # reported at the test, as a skip from a fixture is, rather than at the line above, which
            # would merge the skips of every test into one `-rs` line that names none of them
            skipped._use_item_location = True  # noqa: SLF001
            raise


@pytest.fixture(autouse=True, scope="session")
def _polars_knows_the_date_types() -> None:
    """Have polars learn `date` and `datetime` before any test freezes the clock (GH-5249).

    polars looks the two classes up in `datetime` at the first value it is handed and keeps what it found. Where that
    first value came under `freezegun.freeze_time` it keeps freezegun's classes: every later `date` of the process is
    one it does not know: "cannot create expression literal for value of type date".
    """
    import polars as pl  # noqa: PLC0415

    pl.Series([dt.date(2000, 1, 1)])
    pl.Series([dt.datetime(2000, 1, 1, tzinfo=dt.UTC)])


@pytest.fixture(autouse=True, scope="session")
def _worker_unique_cache_dir(tmp_path_factory: pytest.TempPathFactory, worker_id: str) -> None:
    """Give each pytest-xdist worker its own cache directory.

    Multiple workers writing to the same fsspec cache metadata file
    concurrently causes PermissionError (WinError 5) on Windows because
    os.replace() fails when the destination file is held open by another
    process. A per-worker directory eliminates that race entirely.

    The WD_CACHE_DIR env-var is honoured by pydantic-settings at
    Settings() instantiation time, so it takes effect for every Settings()
    created during the session.
    """
    cache = tmp_path_factory.mktemp(f"wd-cache-{worker_id}", numbered=False)
    os.environ["WD_CACHE_DIR"] = str(cache)
    yield
    del os.environ["WD_CACHE_DIR"]


@pytest.fixture(autouse=True)
def _close_listing_stores() -> Generator[None]:
    """Close the databases of the listings caches after each test (GH-5314).

    fsspec keeps a filesystem for each cache directory until the process ends, and with it the open database of its
    listings (two or three descriptors), so a test with a cache directory of its own would leave them open for the rest
    of the run. Over the whole suite that can pass a thousand in one worker. A store that is used again opens a new
    connection.
    """
    yield
    from wetterdienst.util import listing_cache  # noqa: PLC0415

    for store in list(listing_cache._stores):  # noqa: SLF001
        store.close()


@pytest.fixture(autouse=True)
def _no_drop_held_back() -> None:
    """Forget the cached copies an earlier test dropped: a copy is dropped once in five minutes (GH-5248)."""
    from wetterdienst.util import network  # noqa: PLC0415

    network._unreadable_dropped.clear()  # noqa: SLF001


@pytest.fixture(autouse=True)
def _no_fetch_ahead_unless_asked_for(request: pytest.FixtureRequest) -> Generator[None]:
    """Have the tests read one station after the other: the fetch-ahead of the core (GH-3454) is off unless one asks.

    A test that stands in for the collection of DWD's stations but leaves its file index to the network would have the
    hook that names a station's files ask that index of the network from the thread of the test. A test that wants it
    (`tests/model/test_fetch_ahead.py`) names the fixture `fetch_ahead_wanted`.

    Not through the `monkeypatch` fixture: that is undone after the fixtures set up later, and a test that patches
    what another autouse fixture of its own clears (`tests/util/test_eccodes.py`) needs its patch undone first.
    """
    from wetterdienst.model.values import TimeseriesValues  # noqa: PLC0415

    original = TimeseriesValues._fetch_ahead  # noqa: SLF001
    if "fetch_ahead_wanted" not in request.fixturenames:
        TimeseriesValues._fetch_ahead = lambda self, groups: None  # type: ignore[method-assign]  # noqa: ARG005, SLF001
    yield
    TimeseriesValues._fetch_ahead = original  # type: ignore[method-assign]  # noqa: SLF001


@pytest.fixture(autouse=True)
def _stationslexikon_of_the_stub(request: pytest.FixtureRequest) -> Generator[None]:
    """Serve DWD's Stationslexikon to the offline tests from the stub of its rows (GH-4073).

    The stations of `dwd/observation` are given their WMO number from a page of `www.dwd.de` that no description file
    of the stations holds, so every test that lists them, whatever it stands in for, would reach for it. They get the
    rows of `tests/provider/dwd/observation/stationslexikon_rows.py`; a test that is about the page serves its own
    (`monkeypatch` after this) and the tests marked `remote` read the live one. Every other address goes where it
    went. Not through the `monkeypatch` fixture, for the reason `_no_fetch_ahead_unless_asked_for` gives. The process
    remembers the table it read, and its failures: each test starts and ends with none, so that one's page is not the
    next one's.
    """
    from io import BytesIO  # noqa: PLC0415

    from tests.provider.dwd.observation.stationslexikon_rows import STATIONSLEXIKON  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation import stationslexikon  # noqa: PLC0415

    stationslexikon.forget_wmo_ids()
    if request.node.get_closest_marker("remote"):
        yield
        stationslexikon.forget_wmo_ids()
        return
    from wetterdienst.util.network import File  # noqa: PLC0415

    original = stationslexikon.download_file

    def download_file(*, url: str, **kwargs: Any) -> File:  # noqa: ANN401
        if url == stationslexikon.STATIONSLEXIKON_URL:
            return File(url=url, content=BytesIO(STATIONSLEXIKON), status=200)
        return original(url=url, **kwargs)

    stationslexikon.download_file = download_file
    try:
        yield
    finally:
        stationslexikon.download_file = original
        stationslexikon.forget_wmo_ids()


@pytest.fixture(autouse=True)
def _oscar_of_the_stub(request: pytest.FixtureRequest) -> Generator[None]:
    """Serve WMO OSCAR/Surface's register to the offline tests from the stub of its rows (GH-4074).

    The stations of `dwd/observation`, `fmi/observation` and `dmi/observation` are given a `wigos_id` from a register at
    `oscar.wmo.int` that no list of theirs holds, so every test that lists them, whatever it stands in for, would reach
    for it. They get the rows of `tests/model/oscar_rows.py` for Germany, Finland and Denmark; a test that is about the
    reader serves its own (`monkeypatch` after this) and the tests marked `remote` read the live register. Every other
    address goes where it went. Not through the `monkeypatch` fixture, for the reason `_no_fetch_ahead_unless_asked_for`
    gives. The process remembers the register it read, and its failures: each test starts and ends with none.
    """
    from tests.model.oscar_rows import served  # noqa: PLC0415
    from wetterdienst.model import oscar  # noqa: PLC0415

    oscar.forget_registers()
    if request.node.get_closest_marker("remote"):
        yield
        oscar.forget_registers()
        return
    from wetterdienst.util.network import File  # noqa: PLC0415

    original = oscar.download_file

    def download_file(*, url: str, **kwargs: Any) -> File:  # noqa: ANN401
        return served(url) or original(url=url, **kwargs)

    oscar.download_file = download_file
    try:
        yield
    finally:
        oscar.download_file = original
        oscar.forget_registers()


def _is_local_address(address: object) -> bool:
    """Say whether a socket address points at this machine.

    Anything that is not an ``(host, port)`` tuple - a unix socket path, most notably - is local by
    definition. pytest-xdist talks to its workers over loopback, so loopback stays open.
    """
    if not isinstance(address, tuple) or not address:
        return True
    # decoded the way `_guarded_getaddrinfo` decodes, not `str()`: a bytes host is valid at
    # `connect` too, and `str(b"127.0.0.1")` is `"b'127.0.0.1'"`, which matches no loopback and
    # would refuse a legitimate local connection
    first = address[0]
    host = os.fsdecode(first) if isinstance(first, (str, bytes)) else str(first)
    host = host.lower()  # names are case-insensitive, and Windows tooling likes to shout them
    if host in {"", "localhost"} or host.endswith(".localhost"):
        return True
    try:
        parsed = ipaddress.ip_address(host)
    except ValueError:
        return False
    # a dual-stack socket reports a v4 peer as `::ffff:127.0.0.1`, and whether `is_loopback` looks
    # through that mapping has moved about between interpreters -- 3.12 answers False where 3.11,
    # 3.13 and 3.14 answer True, and all four are in the CI matrix. Unwrapped here so the
    # answer is the same on all of them. The mapped address is asked the same question, so a mapped
    # `::ffff:8.8.8.8` stays refused
    parsed = getattr(parsed, "ipv4_mapped", None) or parsed
    return parsed.is_loopback or parsed.is_unspecified


_SOCKET_CONNECT = socket.socket.connect
_SOCKET_CONNECT_EX = socket.socket.connect_ex
_SOCKET_GETADDRINFO = socket.getaddrinfo
_SOCKET_GETHOSTBYNAME = socket.gethostbyname
_SOCKET_GETHOSTBYNAME_EX = socket.gethostbyname_ex


def _refuse_name(host: Any, port: Any) -> None:  # noqa: ANN401
    """Refuse a name that is not on this machine, and record it.

    Refused at resolution as well as at `connect`, because this is the step every platform shares.
    The connect patch still holds for a synchronous `socket.connect` on Windows; what it does not
    see there is asyncio, whose `ProactorEventLoop` goes through `_overlapped.ConnectEx` -- which
    is the library's whole download path, so without this `-m "not remote"` would be green on
    Windows for a test that fails everywhere else. Nothing resolves a host it is not about to talk
    to.

    It is also what puts the name in the message. aiohttp resolves before it connects, so a refusal
    at `connect` alone would say `('141.38.2.164', 443)` and leave the reader to work out whose
    server that is; refused at the name, it says `opendata.dwd.de`.

    The host is decoded rather than asked whether it is a `str`: bytes are valid here and asyncio's
    `_ensure_resolved` hands them to the loop unchanged. Anything that is neither -- `None`, which
    is how a local server asks for something to bind to -- is left alone without being asked about,
    there being no name in it to refuse.
    """
    name = os.fsdecode(host) if isinstance(host, (str, bytes)) else None
    if name is not None and not _is_local_address((name, port)):
        msg = (
            f"network access blocked: {name}. A test that reaches the internet needs "
            f"@pytest.mark.remote, or has to be rewritten to work without the network."
        )
        _GUARD_STATE["refused"].append((name, port))
        raise NetworkAccessBlockedError(msg)


def _guarded_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
    """Resolve, once the name has been allowed."""
    _refuse_name(host, port)
    return _SOCKET_GETADDRINFO(host, port, *args, **kwargs)


def _guarded_gethostbyname(host: Any) -> Any:  # noqa: ANN401
    """Guard the other way in: a separate C entry point that never reaches `getaddrinfo`.

    Nothing in the tree resolves this way -- aiohttp's `ThreadedResolver` goes through
    `loop.getaddrinfo` -- but a caller that did would have had a name resolved and could then
    connect by a path the connect patch does not see on Windows, which is the hole the name-level
    refusal exists to close.
    """
    _refuse_name(host, None)
    return _SOCKET_GETHOSTBYNAME(host)


def _guarded_gethostbyname_ex(host: Any) -> Any:  # noqa: ANN401
    """As `_guarded_gethostbyname`, for the form that answers with aliases and a list."""
    _refuse_name(host, None)
    return _SOCKET_GETHOSTBYNAME_EX(host)


class NetworkAccessBlockedError(Exception):
    """Raised in place of a connection an unmarked test tried to open.

    Deliberately not an `OSError`. aiohttp turns any `OSError` from a connect into
    `ClientConnectorError`, which the library reports as `NoInternetError` (GH-2640). A guard that
    raised `OSError` was therefore read as being offline: the test failed as `NoInternetError`,
    which reads like a lost connection and not like a missing marker, or -- where a provider
    degrades on it -- passed while testing nothing. Deriving straight from `Exception` puts this
    outside that conversion, so the missing marker is what the failure says.

    Not a `BaseException`, which would escape more: fsspec's `sync()` carries a result back from
    the loop thread through `except Exception`, and anything outside that is dropped for a `None`
    return rather than re-raised.

    Being an `Exception` does leave it catchable by the handful of call sites that degrade on a
    bare `except Exception` -- `provider/dwd/dmo/api.py` and `Wetterdienst.is_valid`
    among them. `_block_network` therefore also fails the test at teardown for a refusal that
    never reached it, so swallowing one postpones the failure rather than avoiding it.
    """


#: What the guard refused during the current test, and whether the test said it meant to provoke
#: one. Read at teardown, because a refusal a caller swallowed has to fail the test all the same.
_GUARD_STATE: dict[str, Any] = {"refused": [], "expected": False, "alone": False}


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Note whether this run is the offline selection, or the whole suite with `remote` in it.

    Last, because deselecting on `-m` is itself done in this hook: asked any earlier, `items` still
    holds the `remote` tests that `-m "not remote"` is about to take out, and every run looks mixed.

    The teardown check below only runs for the former, and what makes that safe is not merely that
    the offline selection has no `remote` test in it. What the guard records is per process, not
    per test, so a connection made by a thread that outlives the test that started it is charged to
    whichever test is current. In a mixed run that happens: a `remote` test opens real sockets, one
    of them times out, and fsspec cancels nothing -- this suite carries `--only-rerun
    FSTimeoutError` because it sees them -- so the attempt can land on an innocent unmarked test and
    fail it at teardown. In the offline selection it cannot: every non-local name and address is
    refused before any I/O, so no socket to one is ever opened, nothing can be waiting on one, and
    there is no attempt left over to arrive late. Failing a correct test is worse than missing a
    swallowed refusal, so the check is kept for the run where it cannot do that -- which is the run
    the CI job gates on -- and the refusal itself, raised either way, covers the rest.
    """
    _GUARD_STATE["alone"] = not any(item.get_closest_marker("remote") for item in items)


#: Whether the refusal is what ended the test itself. Set from the report hook below, because a
#: fixture's teardown cannot see how the call phase went, and the teardown check would otherwise
#: report a second time -- saying a caller swallowed it -- on the run where it plainly did not.
_REFUSAL_ENDED_TEST = pytest.StashKey[bool]()


def _carries_refusal(exception: BaseException, seen: frozenset[int] = frozenset()) -> bool:
    """Say whether the refusal is anywhere in what a phase raised.

    Not just the exception itself: a provider that catches it and raises its own `from exc` has
    still put it in the traceback, where a reader sees it, so the teardown check below must not
    report it a second time. Groups are walked too, an `asyncio` gather being the way several
    connections arrive at once.
    """
    if id(exception) in seen:
        return False
    if isinstance(exception, NetworkAccessBlockedError):
        return True
    seen = seen | {id(exception)}
    nested: tuple[BaseException | None, ...] = (exception.__cause__, exception.__context__)
    if isinstance(exception, BaseExceptionGroup):
        nested = (*nested, *exception.exceptions)
    return any(one is not None and _carries_refusal(one, seen) for one in nested)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item,
    call: pytest.CallInfo,
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Note whether the guard's refusal is what ended this phase.

    Setup as well as the call: a fixture that downloads something is an ordinary thing to write,
    and the refusal reaches the runner from there just as plainly. Accumulated rather than
    assigned, so the later phase does not answer for the earlier one. A refusal raised in another
    fixture's *teardown* is still reported twice -- that report is made after `_block_network` has
    already run its check, so there is nothing for the check to read.

    Only where the phase actually failed, so the stash does not claim a refusal was reported when
    `xfail` turned it into a green xfail instead. That does not rescue the `xfail` case -- see the
    fixture below -- it only keeps this from saying something untrue about it.
    """
    report = yield
    if call.when in {"setup", "call"}:
        ended = call.excinfo is not None and _carries_refusal(call.excinfo.value) and report.outcome == "failed"
        item.stash[_REFUSAL_ENDED_TEST] = item.stash.get(_REFUSAL_ENDED_TEST, default=False) or ended
    return report


def _guarded(original: Any) -> Any:  # noqa: ANN401
    """Wrap a socket connect method so that it refuses anything not on this machine."""

    def wrapper(self: socket.socket, address: object, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if not _is_local_address(address):
            msg = (
                f"network access blocked: {address}. A test that reaches the internet needs "
                f"@pytest.mark.remote, or has to be rewritten to work without the network."
            )
            _GUARD_STATE["refused"].append(address)
            raise NetworkAccessBlockedError(msg)
        return original(self, address, *args, **kwargs)

    return wrapper


@pytest.fixture
def blocked_network() -> list[object]:
    """Say that this test provokes the guard on purpose, and hand it what was refused.

    Without it a refusal fails the test at teardown even where nothing propagated, which is the
    point of the teardown check. Requested after the autouse fixture has armed it, so the flag is
    set between that fixture's setup and its teardown.
    """
    _GUARD_STATE["expected"] = True
    return _GUARD_STATE["refused"]


#: how long an offline test may run before it is failed as hung, in seconds: the slowest take about a minute, and
#: the image tests, about 10 s with a dozen of them at once on a loaded machine. Short enough that the two reruns of a
#: hung test (`--only-rerun HungTestError`) end before the 27 minutes of GH-3723
_HANG_TIMEOUT = 300
#: how long after that a process that did not take the interruption is ended, in seconds
_HANG_BACKSTOP = 60

#: how long the call of a `remote` test may take before it is failed, in seconds (GH-5205). A provider that serves
#: slowly keeps a test going without ever failing it: the client's timeout bounds each silence and not the whole
#: (GH-2258). Over 54 green jobs the slowest test without a limit of its own took 291 s and nearly all of the
#: others under 150 s. The tests that are slow by what they ask for name theirs with `@pytest.mark.time_limit`
_REMOTE_TIME_LIMIT = 600
#: how often the interruption is repeated after the limit, in seconds: leaving a thread pool waits for its downloads,
#: which the first one does not end
_REMOTE_TIME_LIMIT_AGAIN = 10

#: the stderr of the process as it was before pytest captured it, which is where the stacks of a hang can be read;
#: None before `pytest_configure`
_REAL_STDERR: TextIO | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Keep the stderr of the process, which a test's output capture takes over from the first test on."""
    global _REAL_STDERR, _SESSION_CONFIG  # noqa: PLW0603 -- one per process, set once
    _SESSION_CONFIG = config
    # a run with a deadline stops asking a host that does not answer (`tests/service_down.py`, GH-5458)
    service_down.install()
    if os.environ.get("WD_TEST_DEADLINE") and not hasattr(config, "workerinput"):
        before = os.environ.get(service_down.STATE)
        path = service_down.start_run()

        def remove() -> None:
            shutil.rmtree(path.parent, ignore_errors=True)
            if before is None:
                os.environ.pop(service_down.STATE, None)
            else:
                os.environ[service_down.STATE] = before

        config.add_cleanup(remove)
    try:
        _REAL_STDERR = open(os.dup(2), "w", encoding="utf-8", closefd=True)  # noqa: PTH123, SIM115
    except OSError:  # no stderr to keep: the stacks then go where the capture sends them
        _REAL_STDERR = None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Generator[None, object, object]:
    """Tell the watch for hosts that are down which remote test runs, in all its phases and attempts."""
    if item.get_closest_marker("remote") is None:
        return (yield)
    service_down.begin(item.nodeid)
    try:
        return (yield)
    finally:
        service_down.end()


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Skip a test marked `sql` where DuckDB is not installed, which is where the `sql` extra is not (GH-4651).

    The marker says the test needs DuckDB. Without this a run of the offline selection in an environment
    without the extra failed every one of them with "Filtering with SQL requires duckdb, which is not
    installed".

    Not while the frame snapshot is written (`WD_FRAMES_SNAPSHOT`, `poe frames:snapshot`): a skipped test
    records no frames, so the file would be written without its entries and CI would fail on them. The test
    fails there instead, saying why.
    """
    service_down.new_attempt()
    if item.get_closest_marker("sql") is None or importlib.util.find_spec("duckdb") is not None:
        return
    from tests.provider import frames  # noqa: PLC0415

    if frames.writing():
        pytest.fail("writing the frame snapshot needs the `sql` extra (DuckDB): this test records frames for it")
    pytest.skip("needs duckdb (the `sql` extra)")


#: the tests that have started and not finished, which a session that is stopped names
_RUNNING: dict[str, None] = {}
#: set once the interrupt of the deadline has been taken, or the run is over
_STOPPING = pytest.StashKey[threading.Event]()
_SESSION_CONFIG: pytest.Config | None = None


def pytest_sessionstart(session: pytest.Session) -> None:
    """Stop the session at `WD_TEST_DEADLINE`, so that it says what has failed before the job is cancelled (GH-5285).

    A job that runs into its limit is cancelled and prints no summary. The deadline is a time of day, in seconds
    since 1970, so that one deadline holds for both runs of `poe test`; the workflow sets it a few minutes before
    the job's limit. The session is interrupted as by Ctrl-C, which pytest answers with the failures so far.
    Under xdist only the controlling process does this: it is the one that writes the summary.
    """
    deadline = os.environ.get("WD_TEST_DEADLINE")
    if not deadline or hasattr(session.config, "workerinput"):
        return
    main = threading.main_thread().ident

    taken = threading.Event()
    session.config.stash[_STOPPING] = taken

    def stop() -> None:
        if taken.wait(max(float(deadline) - time.time(), 0)):
            return
        running = "".join(f"\n  {name}" for name in list(_RUNNING)) or " none"
        stream = _REAL_STDERR or sys.__stderr__
        # a deadline that is past at the start, as the second run of `poe test` can find it, still gets the list
        unrun, markdown = "The tests that did not run could not be listed.", ""
        try:
            unrun_tests.COLLECTION.wait(_COLLECTION_GRACE)
            unrun, markdown = unrun_tests.report()
        except Exception:  # noqa: BLE001 -- whatever fails here, the session has to be stopped
            traceback.print_exc(file=stream)
        stream.write(
            "\n\nThe time for this run is up (WD_TEST_DEADLINE): the session is stopped before the job's limit, "
            f"and tests are left that did not run. Running now:{running}\n\n{unrun}\n\n"
        )
        stream.flush()
        _add_to_job_summary(markdown)
        # again until pytest has taken it: a thread pool that is being left waits for its downloads, and click turns
        # the interrupt of a command into its exit code
        while not taken.is_set():
            if hasattr(signal, "pthread_kill"):
                signal.pthread_kill(main, signal.SIGINT)
            else:  # Windows, where this wakes a `sleep` of the main thread as Ctrl-C does
                signal.raise_signal(signal.SIGINT)
            taken.wait(10)

    threading.Thread(target=stop, daemon=True).start()
    session.config.add_cleanup(taken.set)


#: how long the deadline waits for a collection that is not done
_COLLECTION_GRACE = 90


def _add_to_job_summary(markdown: str) -> None:
    """Add to the summary of a GitHub Actions job, where there is one."""
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        try:
            with Path(target).open("a", encoding="utf-8") as summary:
                summary.write(markdown)
        except OSError as error:
            # nothing here may keep the session from being stopped
            (_REAL_STDERR or sys.__stderr__).write(f"the job summary could not be written: {error}\n")


def pytest_collection_finish(session: pytest.Session) -> None:
    """Keep the tests of this run, to name those the deadline leaves; the controller of xdist has none of its own."""
    if session.items:
        unrun_tests.collected([item.nodeid for item in session.items])


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_node_collection_finished(ids: list[str]) -> None:
    """Keep the tests of this run as a worker collected them."""
    unrun_tests.collected(ids)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Note a test as done."""
    unrun_tests.reported(report.nodeid, report.when, report.outcome)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Name the services that did not answer in this run (`tests/service_down.py`, GH-5458)."""
    if hasattr(terminalreporter.config, "workerinput") or not (report := service_down.report()):
        return
    text, markdown, cut = report
    terminalreporter.section("services that did not answer")
    terminalreporter.write_line(text)
    if cut and os.environ.get("GITHUB_ACTIONS"):
        terminalreporter.write_line(f"::warning title=A service was down::{text.splitlines()[0]}")
    _add_to_job_summary(markdown)


def pytest_keyboard_interrupt(excinfo: pytest.ExceptionInfo) -> None:  # noqa: ARG001
    """Stop interrupting: a second interrupt would end the writing of the summary."""
    if _SESSION_CONFIG is not None and (taken := _SESSION_CONFIG.stash.get(_STOPPING, None)):
        taken.set()


def pytest_runtest_logstart(nodeid: str) -> None:
    """Note a test as running."""
    _RUNNING[nodeid] = None


def pytest_runtest_logfinish(nodeid: str) -> None:
    """Note it as done."""
    _RUNNING.pop(nodeid, None)


class HungTestError(Exception):
    """Say that a test did not end within `_HANG_TIMEOUT`."""


def _stacks_of_all_threads() -> str:
    """Write down where every thread of the process is, which is what a hang is diagnosed from."""
    names = {thread.ident: thread.name for thread in threading.enumerate()}
    return "\n".join(
        f"Thread {names.get(ident, '?')!r}:\n{''.join(traceback.format_stack(frame))}"
        for ident, frame in sys._current_frames().items()  # noqa: SLF001 -- the only way to see another thread
    )


def _end_the_process_after(seconds: float) -> None:
    """Arm the end of the process, with the stacks of all threads on the real stderr, in `seconds`."""
    if _REAL_STDERR is None:
        faulthandler.dump_traceback_later(seconds, exit=True)
    else:
        faulthandler.dump_traceback_later(seconds, exit=True, file=_REAL_STDERR)


@contextmanager
def _fail_if_hung(seconds: float) -> Generator[None]:
    """Fail the test inside as hung, with the stacks of all threads, once it has run for `seconds`.

    An offline test that does not end holds a whole run: on 2026-11-01 one image test of `test_surface_parity`
    sat at 99 % CPU in an xdist worker for 27 minutes (GH-3723), until the worker was killed, and the landing queue
    waited for it. Where `SIGALRM` exists (not on Windows) a test that waits in Python code, or in a call that a
    signal interrupts, is failed with the stacks and the worker goes on with the next test. A test that is inside
    native code (a loop of polars, say) or in a call that retries on a signal is not reached by that, and nor is any
    test on Windows: the process is ended then (`_HANG_BACKSTOP` seconds later, on Windows at `seconds`), with the
    stacks on its stderr. That ends a serial run, and an xdist worker, which xdist reports as crashed while running
    this test and replaces.

    It does not nest: the one inside re-arms the timer it found with what was left, not less the time it ran, and
    ends the one backstop `faulthandler` has. Only the tests of the watchdog itself nest it.
    """
    if hasattr(signal, "setitimer") and threading.current_thread() is threading.main_thread():

        def interrupt(_signum: int, _frame: object) -> None:
            message = f"the test did not end within {seconds:g} seconds.\n{_stacks_of_all_threads()}"
            raise HungTestError(message)

        previous = signal.signal(signal.SIGALRM, interrupt)
        earlier_timer = signal.setitimer(signal.ITIMER_REAL, seconds)
        _end_the_process_after(seconds + _HANG_BACKSTOP)
        try:
            yield
        finally:
            faulthandler.cancel_dump_traceback_later()
            signal.setitimer(signal.ITIMER_REAL, *earlier_timer)
            signal.signal(signal.SIGALRM, previous)
    else:
        _end_the_process_after(seconds)
        try:
            yield
        finally:
            faulthandler.cancel_dump_traceback_later()


class RemoteTimeLimitError(BaseException):
    """Say that a `remote` test ran into its time limit.

    No `Exception`, so that neither a provider that answers around a failed file (`except Exception`) nor the skip of an
    upstream outage takes it, and `--rerun-except` keeps it from being run again.
    """


@contextmanager
def _fail_over_time_limit(seconds: float) -> Generator[None]:
    """Fail what runs inside once it has run for `seconds`, with the stacks of all threads.

    The alarm interrupts a wait, and again every `_REMOTE_TIME_LIMIT_AGAIN` seconds. It does not end the process where
    the interruption is not taken (native code that does not return), unlike `_fail_if_hung`: pytest-rerunfailures runs
    a test whose worker died again, which would cost the limit twice more. That is left to the job's limit.

    No limit where `SIGALRM` is missing (Windows). The download of several files waits there on a thread pool, which
    nothing interrupts, so only the end of the process would stop it.
    """
    if not hasattr(signal, "setitimer"):
        yield
        return

    def alarm(_signum: int, _frame: object) -> None:
        message = (
            f"the test ran into the time limit of a remote test, {seconds:g} seconds: the provider it asks may be "
            f"serving slowly.\n{_stacks_of_all_threads()}"
        )
        raise RemoteTimeLimitError(message)

    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds, _REMOTE_TIME_LIMIT_AGAIN)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@pytest.fixture
def _fixed_retrieval_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every `metadata` block the same `retrieved_at`, so that two writings of one result can be compared."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: "2026-12-18T12:00:00.000000+00:00")


@pytest.fixture(autouse=True)
def _no_response_left_over() -> None:
    """Begin each test outside a response, as the library is used (GH-4895).

    `begin_response()` sets the record of the context it is called in and nothing ends it. A result made in a context
    that has one carries that record, so a test that began a response would hand its warnings to the next test run by
    the same worker.
    """
    from wetterdienst.util import response_warnings  # noqa: PLC0415

    response_warnings._RECORDED.set(None)  # noqa: SLF001
    response_warnings._COUNTED.set(None)  # noqa: SLF001


@pytest.fixture(autouse=True)
def _offline_test_ends(request: pytest.FixtureRequest) -> Generator[None]:
    """Fail an offline test that has not ended after `_HANG_TIMEOUT` seconds, see `_fail_if_hung`.

    Not the tests marked `remote`, `slow` or `explorer`, which wait on a network or a browser. A `remote` test has a
    limit of its own, in `pytest_runtest_call`.
    """
    if any(request.node.get_closest_marker(name) for name in ("remote", "slow", "explorer")):
        yield
        return
    with _fail_if_hung(_HANG_TIMEOUT):
        yield


@pytest.fixture(autouse=True)
def _downloads_end_with_the_limit(request: pytest.FixtureRequest) -> Generator[None]:
    """Hold each download of a remote test to the test's time limit, in place of the library's hour (GH-5205).

    A test that ran into its limit leaves the threads of a download of several files behind, and a pytest process
    that runs without workers, as the one of the `cflake` tests does, waits for them before it exits. So after such a
    test the cap stays: a second attempt of one of those downloads reads it when it begins. Set by hand, for the reason
    `_no_fetch_ahead_unless_asked_for` gives.
    """
    if request.node.get_closest_marker("remote") is None:
        yield
        return
    from wetterdienst.util import network  # noqa: PLC0415

    original = network.MAX_DOWNLOAD_SECONDS
    network.MAX_DOWNLOAD_SECONDS = _time_limit_of(request.node)
    yield
    if not request.node.stash.get(_TIMED_OUT, default=False):
        network.MAX_DOWNLOAD_SECONDS = original


@pytest.fixture(autouse=True)
def _block_network(request: pytest.FixtureRequest) -> Generator[None]:
    """Refuse non-local socket connections for every test not marked ``remote``.

    ``-m "not remote"`` is documented as the offline selection, so nothing it selects may reach
    upstream. Without this guard an unmarked test that downloads something passes on a warm cache
    and fails on a cold one, which reads like a regression rather than a missing marker.

    The patching is done by hand rather than through ``monkeypatch``, because an autouse fixture
    requesting ``monkeypatch`` would pull it ahead of the module-level fixtures that expect to be
    torn down first.

    Three things it does not cover, all of which would let a connection through rather than refuse
    one wrongly. This is function-scoped and fixtures are set up widest first, so a connection made
    at import time, or by any fixture scoped above `function` -- package, module and class as much
    as session -- happens before it is in place, and is not recorded for the check below either. It
    patches `socket.connect`, which on Windows is not the path asyncio's `ProactorEventLoop` takes
    -- that connects through `_overlapped.ConnectEx`. And it only sees a connection being opened:
    fsspec keeps one filesystem instance per key, and with it one aiohttp session and its
    keep-alive pool, for the life of the worker, so an unmarked test asking for a url a `remote`
    test has just fetched can be served over a connection that is already up. Name resolution goes
    out regardless.

    And a fourth, which is pytest rather than this guard: a non-strict `@pytest.mark.xfail` absorbs
    everything a test can report, the teardown check below included -- a bare `pytest.fail()` in a
    fixture's teardown comes back as a second xfail and the run stays green. So a test that is both
    unmarked and `xfail` can reach upstream and say nothing, and no check made per test can change
    that. `test_benchmarks` was the one in the tree; it is marked now.

    So this holds the suite to its own claim; it is not a sandbox.
    """
    # cleared rather than rebound, so a reference `blocked_network` handed out stays the live one,
    # and before the `remote` return below rather than after it: a marked test that asked for
    # `blocked_network` would otherwise be handed the last unmarked test's refusals as its own
    _GUARD_STATE["refused"].clear()
    _GUARD_STATE["expected"] = False
    # pytest-rerunfailures hands the same `Item` to every attempt, so a retry would otherwise read
    # the first attempt's answer and skip the check
    request.node.stash[_REFUSAL_ENDED_TEST] = False
    if request.node.get_closest_marker("remote"):
        yield
        return
    socket.socket.connect = _guarded(_SOCKET_CONNECT)
    socket.socket.connect_ex = _guarded(_SOCKET_CONNECT_EX)
    socket.getaddrinfo = _guarded_getaddrinfo
    socket.gethostbyname = _guarded_gethostbyname
    socket.gethostbyname_ex = _guarded_gethostbyname_ex
    try:
        yield
    finally:
        socket.socket.connect = _SOCKET_CONNECT
        socket.socket.connect_ex = _SOCKET_CONNECT_EX
        socket.getaddrinfo = _SOCKET_GETADDRINFO
        socket.gethostbyname = _SOCKET_GETHOSTBYNAME
        socket.gethostbyname_ex = _SOCKET_GETHOSTBYNAME_EX
        refused = list(_GUARD_STATE["refused"])
        reported = request.node.stash.get(_REFUSAL_ENDED_TEST, default=False)
        if refused and not _GUARD_STATE["expected"] and not reported and _GUARD_STATE["alone"]:
            # usually something between the socket and the test caught it -- `list_remote_files_
            # fsspec` and `download_file` no longer do, but several providers degrade on a bare
            # `except Exception` -- and a refusal nobody reported is the vacuous pass this guard
            # exists to stop. Not always, though: a refusal raised in another fixture's teardown
            # is reported after this runs, and saying it was swallowed would send the reader
            # looking for an `except Exception` that is not there. So this says what is known
            pytest.fail(
                f"network access blocked: {refused}. A test that reaches the internet needs "
                f"@pytest.mark.remote, or has to be rewritten to work without the network. "
                f"Neither the setup nor the call phase reported it, so it was either caught on "
                f"the way or raised during teardown.",
            )


@pytest.fixture
def default_settings() -> Settings:
    """Provide default settings."""
    return Settings()


@pytest.fixture
def window_not_required(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let a reader be built for a request that names no window, for a dataset that is read by one (GH-3562).

    `TimeseriesValues` refuses such a request, so the code a provider keeps for it -- the first row of a collection
    asked for, an open end, a URL without a window -- cannot be reached through the library. A test that holds that
    code to what it did takes this fixture; it goes with the code.
    """
    monkeypatch.setattr("wetterdienst.model.values.require_window", lambda *_args, **_kwargs: None)


@pytest.fixture
def options_drop_nulls_false() -> Options:
    """Provide no drop nulls options."""
    return Options(drop_nulls=False)


@pytest.fixture
def options_convert_units_false() -> Options:
    """Provide no unit conversion options."""
    return Options(convert_units=False)


# True options
@pytest.fixture
def options_min_coverage() -> Options:
    """Provide skip empty options."""
    return Options(min_coverage=0.95)


# False options
@pytest.fixture
def options_humanize_false_drop_nulls_false() -> Options:
    """Provide no humanize and no drop nulls options."""
    return Options(humanize=False, drop_nulls=False)


@pytest.fixture
def options_humanize_false_convert_units_false() -> Options:
    """Provide no humanize and no unit conversion options."""
    return Options(humanize=False, convert_units=False)


@pytest.fixture
def options_humanize_false_convert_units_false_wide_shape() -> Options:
    """Provide wide shape, no humanize and no unit conversion options."""
    return Options(shape="wide", humanize=False, convert_units=False)


@pytest.fixture
def options_humanize_false_wide_shape() -> Options:
    """Provide wide shape and no humanize options."""
    return Options(shape="wide", humanize=False)


@pytest.fixture
def options_convert_units_false_wide_shape() -> Options:
    """Provide wide shape and no unit conversion options."""
    return Options(shape="wide", convert_units=False)


@pytest.fixture
def options_wide_shape() -> Options:
    """Provide wide shape options."""
    return Options(shape="wide")


@pytest.fixture
def metadata() -> dict:
    """Provide metadata."""
    return {
        "producer": {
            "doi": "10.5281/zenodo.3960624",
            "name": "wetterdienst",
            "version": info.version,
            "repository": "https://github.com/earthobservations/wetterdienst",
            "documentation": "https://wetterdienst.eobs.org/docs",
        },
        "provider": {
            "attribution": "Source: Deutscher Wetterdienst",
            "copyright": "© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)",
            "country": "Germany",
            "license": {
                "spdx_id": "CC-BY-4.0",
                "name": "Creative Commons Attribution 4.0 International",
                "url": "https://creativecommons.org/licenses/by/4.0/",
            },
            "name_english": "German Weather Service",
            "name_local": "Deutscher Wetterdienst",
            "url": "https://opendata.dwd.de/climate_environment/CDC/",
        },
        "data_updated_at": None,
        "processing_note": PROCESSING_NOTE,
    }


@pytest.fixture
def _no_client_kwargs_configured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep client kwargs set in the developer's environment or a `.env` file out of a test.

    `Settings` merges them into its default `fsspec_client_kwargs`, so a test comparing against
    those defaults would otherwise depend on the machine it runs on.
    """
    for name in os.environ:
        if name.upper().startswith("WD_FSSPEC_CLIENT_KWARGS"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
