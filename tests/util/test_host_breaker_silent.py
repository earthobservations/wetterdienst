# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A host that takes the connection and never answers is remembered by the server (GH-4902)."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.ui.core import timed_out
from wetterdienst.util import host_breaker as host_breaker_module
from wetterdienst.util.host_breaker import HostBreaker, host_breaker
from wetterdienst.util.network import NetworkFilesystemManager, download_file

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from wetterdienst.util.network import File

#: the client timeout of the tests, and what counts as having waited the whole of it
TIMEOUT = 0.3
#: the client timeout where a test counts what the server was asked: on a busy machine a request can take longer than
#: `TIMEOUT` to arrive, and one that is given up before is not counted
COUNTED = 1.0


@pytest.fixture(autouse=True)
def breaker(monkeypatch: pytest.MonkeyPatch) -> Generator[HostBreaker]:
    """Turn the breaker on, a wait of the tests' timeout being long enough to say something of a host."""
    monkeypatch.setattr(host_breaker_module, "SILENT_SECONDS", TIMEOUT)
    host_breaker.enable()
    yield host_breaker
    host_breaker.enable(enabled=False)


@contextmanager
def _server() -> Generator[tuple[str, list[str], threading.Event]]:  # noqa: C901
    """Serve by the path: `/silent...` sends nothing, `/slow...` answers late, `/stall...` stops in the body.

    Gives the base URL, the paths asked and the event that lets the silent ones answer.
    """
    asked: list[str] = []
    dropped: set[str] = set()
    speak = threading.Event()
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Answer as the path says."""
            asked.append(self.path)
            if self.path.startswith("/reset"):
                # close without a word, every time
                self.close_connection = True
                return
            if self.path.startswith("/moved"):
                self.send_response(302)
                self.send_header("Location", "/silent/target")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path.startswith("/drop") and self.path not in dropped:
                # close without a word, once
                dropped.add(self.path)
                self.close_connection = True
                return
            if self.path.startswith("/stream"):
                self.send_response(200)
                self.send_header("Content-Length", "20")
                self.end_headers()
                for _ in range(20):
                    self.wfile.write(b"a")
                    self.wfile.flush()
                    done.wait(TIMEOUT / 3)
                return
            if self.path.startswith("/silent") and not speak.is_set():
                done.wait(5)
                return
            if self.path.startswith("/slow"):
                done.wait(TIMEOUT / 2)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"a")
            self.wfile.flush()
            if self.path.startswith("/stall"):
                done.wait(5)
                return
            self.wfile.write(b"b")

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked, speak
    finally:
        done.set()
        server.shutdown()
        server.server_close()


def _get(url: str, tmp_path: Path, timeout: float = TIMEOUT, attempts: int = 2) -> File:
    return download_file(url, tmp_path, ttl=CacheExpiry.NO_CACHE, client_kwargs={"timeout": timeout}, attempts=attempts)


def test_two_addresses_without_an_answer_shut_the_host(tmp_path: Path) -> None:
    """The next request fails at once, as the timeout it would have been."""
    with _server() as (base, asked, _):
        assert _get(f"{base}/silent/a", tmp_path, COUNTED).status == 408
        assert asked == ["/silent/a"] * 2
        # the second address: its first attempt is heard of, and its retry is not sent
        assert _get(f"{base}/silent/b", tmp_path, COUNTED).status == 408
        assert asked == ["/silent/a"] * 2 + ["/silent/b"]
        with pytest.raises(DownloadError, match=r"127\.0\.0\.1 did not answer a moment ago") as refused:
            _get(f"{base}/c", tmp_path).raise_if_exception()
        assert timed_out(refused.value)
        assert len(asked) == 3


def test_one_address_asked_again_never_shuts_the_host(tmp_path: Path) -> None:
    """One slow file is no dead host."""
    with _server() as (base, asked, _):
        for _ in range(2):
            _get(f"{base}/silent/a", tmp_path, COUNTED)

        assert asked == ["/silent/a"] * 4
        assert _get(f"{base}/b", tmp_path).status == 200


@pytest.mark.parametrize("path", ["/slow/x", "/stall/x", "/x"])
def test_an_answer_in_between_clears_what_was_noted(path: str, tmp_path: Path) -> None:
    """A late first byte, a body that stops half way and any file count as the host answering."""
    with _server() as (base, _, _speak):
        _get(f"{base}/silent/a", tmp_path)
        _get(f"{base}{path}", tmp_path)
        _get(f"{base}/silent/b", tmp_path)

        assert _get(f"{base}/c", tmp_path).status == 200


def test_slow_and_stalled_files_alone_do_not_shut_the_host(tmp_path: Path) -> None:
    """A slow answer arrives, and a body that stops is no silence."""
    with _server() as (base, _, _speak):
        assert _get(f"{base}/slow/a", tmp_path).status == 200
        assert _get(f"{base}/stall/b", tmp_path).status == 408
        assert _get(f"{base}/stall/c", tmp_path).status == 408
        assert _get(f"{base}/d", tmp_path).status == 200


def test_a_host_that_answers_while_it_is_waited_for_is_not_shut(tmp_path: Path) -> None:
    """A busy host with a file that hangs answers others meanwhile."""
    with _server() as (base, _, _speak):
        # one attempt each: a retry would be waited for with nothing else answering
        waiting = [
            threading.Thread(target=_get, args=(f"{base}/silent/{name}", tmp_path, TIMEOUT * 2, 1)) for name in "ab"
        ]
        for thread in waiting:
            thread.start()
        threading.Event().wait(TIMEOUT)
        assert _get(f"{base}/x", tmp_path).status == 200
        threading.Event().wait(TIMEOUT)
        for thread in waiting:
            thread.join(10)

        assert _get(f"{base}/y", tmp_path).status == 200


@pytest.mark.parametrize("ttl", [CacheExpiry.NO_CACHE, CacheExpiry.FIVE_MINUTES], ids=["uncached", "cached"])
def test_a_host_that_is_sending_a_file_is_not_shut(ttl: CacheExpiry, tmp_path: Path) -> None:
    """The bytes of a body that arrives are answers, as a server that serves few connections at once would send."""
    with _server() as (base, asked, _):
        big: list[int] = []
        sending = threading.Thread(
            target=lambda: big.append(
                download_file(f"{base}/stream", tmp_path, ttl=ttl, client_kwargs={"timeout": TIMEOUT}).status
            )
        )
        sending.start()
        while "/stream" not in asked:
            threading.Event().wait(0.01)
        # both waits lie within the two seconds the body takes
        _get(f"{base}/silent/a", tmp_path, attempts=1)
        _get(f"{base}/silent/b", tmp_path, attempts=1)

        assert _get(f"{base}/c", tmp_path).status == 200
        sending.join(10)
        assert big == [200]


def test_a_stream_that_is_not_held_on_disk_is_an_answer(tmp_path: Path) -> None:
    """With the cache off a DWD forecast run is read a piece at a time, past the places that read a body whole."""
    with _server() as (base, asked, _):
        got: list[bytes] = []

        def stream() -> None:
            fs = NetworkFilesystemManager.get(
                cache_dir=tmp_path,
                cache_expiry=CacheExpiry.NO_CACHE,
                client_kwargs={"timeout": TIMEOUT * 10},
                cache_disable=True,
            )
            with fs.open(f"{base}/stream", block_size=0) as response:
                while chunk := response.read(1):
                    got.append(chunk)

        sending = threading.Thread(target=stream)
        sending.start()
        while not got:
            assert sending.is_alive()
            threading.Event().wait(0.01)
        _get(f"{base}/silent/a", tmp_path, attempts=1)
        _get(f"{base}/silent/b", tmp_path, attempts=1)

        assert _get(f"{base}/c", tmp_path).status == 200
        sending.join(10)
        assert b"".join(got) == b"a" * 20
        assert "/c" in asked


def test_a_try_whose_connection_is_dropped_is_sent_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Aiohttp sends it again itself, which the try under way does not refuse."""
    now = [1000.0]

    def tick() -> float:
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(HostBreaker, "_now", staticmethod(tick))
    with _server() as (base, asked, _):
        _get(f"{base}/silent/a", tmp_path)
        _get(f"{base}/silent/b", tmp_path)
        now[0] += host_breaker_module.PAUSE_SECONDS

        assert _get(f"{base}/drop/x", tmp_path, attempts=1).status == 200
        assert asked.count("/drop/x") == 2


def test_a_wait_shorter_than_the_timeout_of_a_download_says_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe or a first mirror that gives up early may be asking a host that is only slow."""
    monkeypatch.setattr(host_breaker_module, "SILENT_SECONDS", TIMEOUT * 2)
    with _server() as (base, _, _speak):
        _get(f"{base}/silent/a", tmp_path)
        _get(f"{base}/silent/b", tmp_path)

        assert _get(f"{base}/c", tmp_path).status == 200


@pytest.mark.parametrize("answers", [True, False], ids=["answered", "silent"])
def test_one_request_tries_a_silent_host_after_the_pause(
    answers: bool,  # noqa: FBT001
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An answer opens it to all again, and silence keeps it shut; meanwhile the others are refused at once."""
    now = [1000.0]

    def tick() -> float:
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(HostBreaker, "_now", staticmethod(tick))
    with _server() as (base, asked, speak):
        _get(f"{base}/silent/a", tmp_path)
        _get(f"{base}/silent/b", tmp_path)
        now[0] += host_breaker_module.PAUSE_SECONDS
        if answers:
            speak.set()
            assert _get(f"{base}/silent/c", tmp_path).status == 200
            assert _get(f"{base}/d", tmp_path).status == 200
            return
        probe = threading.Thread(target=_get, args=(f"{base}/silent/c", tmp_path, TIMEOUT * 3))
        probe.start()
        while "/silent/c" not in asked:
            threading.Event().wait(0.01)
        with pytest.raises(DownloadError, match="did not answer"):
            _get(f"{base}/d", tmp_path).raise_if_exception()
        probe.join(10)
        with pytest.raises(DownloadError, match="did not answer"):
            _get(f"{base}/e", tmp_path).raise_if_exception()
        assert asked.count("/silent/c") == 1


def _clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Give the breaker a clock that moves a little at each look, and further as the test says."""
    now = [1000.0]

    def tick() -> float:
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(HostBreaker, "_now", staticmethod(tick))
    return now


def test_one_slow_file_does_not_keep_a_host_shut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Asked as the try again and again, it pauses the host once and no more."""
    now = _clock(monkeypatch)
    with _server() as (base, _, _):
        _get(f"{base}/silent/b", tmp_path, attempts=1)
        _get(f"{base}/silent/slow", tmp_path, attempts=1)
        now[0] += host_breaker_module.PAUSE_SECONDS
        # differs from the one noted: the host is paused again
        _get(f"{base}/silent/slow", tmp_path, attempts=1)
        with pytest.raises(DownloadError, match="did not answer a moment ago"):
            _get(f"{base}/c", tmp_path).raise_if_exception()
        now[0] += host_breaker_module.PAUSE_SECONDS
        _get(f"{base}/silent/slow", tmp_path, attempts=1)

        assert _get(f"{base}/c", tmp_path).status == 200


def test_a_connection_that_is_dropped_is_no_silence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It says nothing, and a try that ends so leaves the next to try."""
    now = _clock(monkeypatch)
    with _server() as (base, _, _):
        _get(f"{base}/silent/a", tmp_path, attempts=1)
        _get(f"{base}/reset/b", tmp_path, attempts=1)
        assert _get(f"{base}/c", tmp_path).status == 200

        _get(f"{base}/silent/a", tmp_path, attempts=1)
        _get(f"{base}/silent/b", tmp_path, attempts=1)
        now[0] += host_breaker_module.PAUSE_SECONDS
        _get(f"{base}/reset/x", tmp_path, attempts=1)

        assert _get(f"{base}/d", tmp_path).status == 200


def test_a_redirect_is_an_answer(tmp_path: Path) -> None:
    """The address it leads to is asked after it, so its silence is the first one."""
    with _server() as (base, asked, _):
        _get(f"{base}/silent/a", tmp_path, attempts=1)
        _get(f"{base}/moved", tmp_path, attempts=1)

        assert _get(f"{base}/c", tmp_path).status == 200
        assert "/silent/target" in asked


def test_the_library_asks_every_time(tmp_path: Path) -> None:
    """Off unless the server turns it on."""
    host_breaker.enable(enabled=False)
    with _server() as (base, asked, _):
        _get(f"{base}/silent/a", tmp_path, COUNTED)
        _get(f"{base}/silent/b", tmp_path, COUNTED)

        assert len(asked) == 4
