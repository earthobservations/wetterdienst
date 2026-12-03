# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The container's health probe, `python -m wetterdienst.ui.healthcheck` (GH-4602)."""

from __future__ import annotations

import http.client
import http.server
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from wetterdienst.ui.healthcheck import listening_ports, main, ok

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
#: for a test that expects a failure or a timeout: short, so that the test is fast
TIMEOUT = 1.0
#: for a test that expects a healthy answer (and for one that must see a real 404, 503 or redirect rather than a
#: timeout): a success returns at once, so a long limit costs nothing. On Windows `localhost` is tried as ::1 first,
#: and a refusal there takes about 2 s before the fall back to 127.0.0.1 where these servers listen
HEALTHY = 10.0


def _row(slot: int, local: str, state: str) -> str:
    return f"   {slot}: {local} 00000000:0000 {state} 00000000:00000000 00:00000000 00000000     0        0 12345 1 0\n"


def _tcp(*rows: tuple[str, str]) -> str:
    return HEADER + "".join(_row(i, local, state) for i, (local, state) in enumerate(rows))


def _hex(port: int, address: str = "00000000") -> str:
    return f"{address}:{port:04X}"


def _tables(tmp_path: Path, tcp: str | None = None, tcp6: str | None = None) -> list[Path]:
    tables = [tmp_path / "tcp", tmp_path / "tcp6"]
    for table, text in zip(tables, (tcp, tcp6), strict=True):
        if text is not None:
            table.write_text(text)
    return tables


@contextmanager
def _server(status: int, path: str = "/health") -> Iterator[int]:
    """Serve `status` on `path` (404 elsewhere) on a free loopback port, and give the port."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status if self.path == path else 404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@contextmanager
def _silent_socket() -> Iterator[int]:
    """Listen on a loopback port that accepts connections and never answers; give the port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    try:
        yield sock.getsockname()[1]
    finally:
        sock.close()


@contextmanager
def _not_http() -> Iterator[int]:
    """Listen on a loopback port that answers a line that is no HTTP, and give the port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()

    def serve() -> None:
        while True:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            with conn:
                conn.sendall(b"SSH-2.0-not-http\r\n")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1]
    finally:
        sock.close()
        thread.join(timeout=5)


@contextmanager
def _redirector(code: int) -> Iterator[int]:
    """Answer `code` with `Location: /health` anywhere but `/health`, which answers 200; give the port."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/health":
                self.send_response(200)
            else:
                self.send_response(code)
                self.send_header("Location", "/health")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@contextmanager
def _dribbling(gap: float) -> Iterator[int]:
    """Send a valid `200 OK` one byte per `gap` seconds, so that no single socket operation is slow; give the port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    stop = threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.recv(4096)
                    for byte in b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n":
                        if stop.wait(gap):
                            return
                        conn.sendall(bytes([byte]))
                except OSError:
                    continue

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1]
    finally:
        stop.set()
        sock.close()
        thread.join(timeout=5)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# --- reading the tables ---------------------------------------------------------------------------------------------


def test_listening_ports_takes_only_listen_sockets_once_and_sorted(tmp_path: Path) -> None:
    """Only state 0A counts, tcp and tcp6 are merged, a port is listed once, and the ports come lowest first."""
    tcp = _tcp(
        (_hex(7890), "0A"),
        (_hex(3000, "0100007F"), "0A"),
        (_hex(8080), "01"),  # ESTABLISHED
        (_hex(7890, "0100007F"), "0A"),  # the same port on another address
        (_hex(22), "0A"),
        (_hex(9000), "06"),  # TIME_WAIT
    )
    tcp6 = _tcp((_hex(7890, "0" * 32), "0A"), (_hex(443, "0" * 32), "0A"))

    assert listening_ports(_tables(tmp_path, tcp, tcp6)) == [22, 443, 3000, 7890]


def test_listening_ports_skips_missing_tables_and_garbage(tmp_path: Path) -> None:
    """A table that is not there (macOS) and a line that is no socket are skipped, not a crash."""
    assert listening_ports(_tables(tmp_path)) == []
    (tmp_path / "v6").mkdir()
    assert listening_ports(_tables(tmp_path / "v6", tcp=None, tcp6=_tcp((_hex(3000), "0A")))) == [3000]
    (tmp_path / "bad").mkdir()
    garbage = HEADER + "short\n   0: nocolon 00000000:0000 0A\n   1: 00000000:ZZZZ 00000000:0000 0A\n"
    assert listening_ports(_tables(tmp_path / "bad", garbage)) == []


# --- no argument ----------------------------------------------------------------------------------------------------


def test_main_is_healthy_when_a_listening_port_answers_200(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A 200 on `/health` of a listening port is healthy, and says nothing."""
    with _server(200) as port:
        tables = _tables(tmp_path, _tcp((_hex(port, "0100007F"), "0A")))

        assert main([], tables=tables, timeout=HEALTHY) == 0

    out = capsys.readouterr()
    assert (out.out, out.err) == ("", "")


def test_main_is_unhealthy_when_the_port_answers_503(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A 503 is unhealthy, with one line on stderr."""
    with _server(503) as port:
        tables = _tables(tmp_path, _tcp((_hex(port, "0100007F"), "0A")))

        assert main([], tables=tables, timeout=HEALTHY) == 1

    assert "unhealthy" in capsys.readouterr().err


def test_main_without_listening_sockets_or_tables_is_unhealthy(tmp_path: Path) -> None:
    """No table, or no socket in LISTEN, is unhealthy (macOS has no /proc/net)."""
    assert main([], tables=_tables(tmp_path), timeout=TIMEOUT) == 1
    assert main([], tables=_tables(tmp_path, _tcp((_hex(80), "01"))), timeout=TIMEOUT) == 1


def test_main_asks_each_port_for_health_on_localhost_from_the_lowest_up(tmp_path: Path) -> None:
    """Each port is asked `http://localhost:<port>/health` with 3 s, lowest first, until one is 2xx."""
    asked: list[tuple[str, float]] = []

    class Answer:
        def __init__(self, status: int) -> None:
            self.status = status

        def __enter__(self) -> Answer:  # noqa: PYI034
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def opener(url: str, *, timeout: float) -> Answer:
        asked.append((url, timeout))
        return Answer(204 if url.endswith(":7890/health") else 500)

    tables = _tables(tmp_path, _tcp((_hex(7890), "0A"), (_hex(3000), "0A")))

    assert main([], tables=tables, opener=opener) == 0
    assert asked == [("http://localhost:3000/health", 3.0), ("http://localhost:7890/health", 3.0)]


class _Answer:
    """What `urlopen` gives, as far as the probe reads it."""

    def __init__(self, status: int | None = 200) -> None:
        self.status = status

    def __enter__(self) -> _Answer:  # noqa: PYI034
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _port_of(url: str) -> int:
    return int(url.split(":")[2].split("/", maxsplit=1)[0])


def test_main_skips_ports_that_fail_before_the_one_that_answers(tmp_path: Path) -> None:
    """A refused port, a reset one, a non-HTTP one and a timeout, all lower, are skipped for the one that answers."""
    failures = {
        1000: ConnectionRefusedError("refused"),
        2000: ConnectionResetError("reset"),
        3000: http.client.BadStatusLine("SSH-2.0-not-http"),
        4000: TimeoutError("timed out"),
    }
    asked: list[int] = []

    def opener(url: str, *, timeout: float) -> _Answer:  # noqa: ARG001
        asked.append(_port_of(url))
        if _port_of(url) in failures:
            raise failures[_port_of(url)]
        return _Answer()

    tables = _tables(tmp_path, _tcp(*[(_hex(port), "0A") for port in (5000, 4000, 3000, 2000, 1000)]))

    assert main([], tables=tables, opener=opener) == 0
    assert asked == [1000, 2000, 3000, 4000, 5000]


def test_ok_is_false_for_a_port_that_never_answers() -> None:
    """A socket that accepts and says nothing is no health, and does not hold the probe longer than its time."""
    with _silent_socket() as port:
        started = time.monotonic()
        assert not ok(f"http://127.0.0.1:{port}/health", timeout=0.5)
    assert time.monotonic() - started < 3


def test_ok_is_false_for_a_port_that_is_no_http_server() -> None:
    """A socket that answers a line that is no HTTP is no health."""
    with _not_http() as port:
        assert not ok(f"http://127.0.0.1:{port}/health", timeout=TIMEOUT)


def test_the_time_is_a_total_not_one_per_socket_operation() -> None:
    """A status line that arrives a byte at a time has no slow read, yet is cut at the total, as `curl --max-time`."""
    with _dribbling(0.2) as port:  # about 40 bytes: 8 s in all, each read well inside the 1 s of a socket operation
        started = time.monotonic()
        assert not ok(f"http://127.0.0.1:{port}/health", timeout=1.0)
        assert time.monotonic() - started < 3


# --- a URL ----------------------------------------------------------------------------------------------------------


def test_url_mode_asks_that_url_only(capsys: pytest.CaptureFixture[str]) -> None:
    """With a URL only that URL is asked: 200 is healthy, a 404 is not."""
    with _server(200, path="/ready") as port:
        assert main([f"http://127.0.0.1:{port}/ready"], timeout=HEALTHY) == 0
        assert capsys.readouterr().err == ""
        assert main([f"http://127.0.0.1:{port}/health"], timeout=HEALTHY) == 1  # 404
        assert "unhealthy" in capsys.readouterr().err


def test_url_mode_refused_and_not_a_url() -> None:
    """A refused connection and a string that is no URL are unhealthy, not a crash."""
    assert main([f"http://127.0.0.1:{_free_port()}/health"], timeout=TIMEOUT) == 1
    assert main(["not a url"], timeout=TIMEOUT) == 1
    assert not ok(f"http://127.0.0.1:{_free_port()}/", timeout=TIMEOUT)


@pytest.mark.parametrize("code", [301, 302, 307])
def test_a_redirect_is_no_answer_of_health(code: int) -> None:
    """A redirect is not followed (as `curl --fail` without `-L`), even where it leads to a 200."""
    with _redirector(code) as port:
        assert ok(f"http://127.0.0.1:{port}/health", timeout=HEALTHY)  # the target itself
        assert not ok(f"http://127.0.0.1:{port}/elsewhere", timeout=HEALTHY)
        assert main([f"http://127.0.0.1:{port}/elsewhere"], timeout=HEALTHY) == 1


@pytest.mark.parametrize("url", ["file:///etc/hosts", "data:,x", "ftp://localhost/", "localhost:7890/health", ""])
def test_a_url_that_is_not_http_is_unhealthy_with_one_line_and_no_traceback(
    url: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only `http` and `https` are asked: `file:` and `data:` are refused before they are opened."""
    assert main([url], timeout=TIMEOUT) == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert "unhealthy" in err
    assert "Traceback" not in err


def test_an_answer_without_an_integer_status_is_unhealthy() -> None:
    """A response with no integer status (as `data:` gives) is no health, not a TypeError."""
    assert not ok("http://localhost/", timeout=TIMEOUT, opener=lambda url, *, timeout: _Answer(None))  # noqa: ARG005


def test_too_many_arguments_is_a_usage_error_that_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    """More than one argument is a usage error, which exits 1: Docker reserves 2 for a `HEALTHCHECK`."""
    assert main(["http://a", "http://b"]) == 1
    assert "usage" in capsys.readouterr().err


def test_a_proxy_in_the_environment_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """The probe asks the container itself, whatever `HTTP_PROXY` says."""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    with _server(200) as port:
        assert ok(f"http://localhost:{port}/health", timeout=HEALTHY)


# --- as the image runs it -------------------------------------------------------------------------------------------


def _command(
    *args: str,
    cwd: Path | None = None,
    flags: tuple[str, ...] = ("-P",),
) -> subprocess.CompletedProcess[str]:
    """Run `python <flags> -m wetterdienst.ui.healthcheck <args>`, as the image's `HEALTHCHECK` does."""
    return subprocess.run(  # noqa: S603
        [sys.executable, *flags, "-m", "wetterdienst.ui.healthcheck", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        cwd=cwd,
    )


def test_the_command_is_healthy_and_imports_no_heavy_package() -> None:
    """Run as `python -P -m`, the probe exits 0 silently and imports neither polars, pydantic nor a provider."""
    with _server(200, path="/ready") as port:
        done = _command(f"http://127.0.0.1:{port}/ready", flags=("-P", "-X", "importtime"))

    # `-X importtime` writes a line for every import to stderr: `import time:  self [us] | cumulative | name`
    imported = {line.rsplit("|", 1)[1].strip() for line in done.stderr.splitlines() if line.startswith("import time:")}
    assert done.returncode == 0
    assert done.stdout == ""
    assert "wetterdienst" in imported  # the probe is the package's module, run with `-m`
    heavy = {"polars", "pydantic", "pydantic_core", "pydantic_settings", "numpy", "pandas", "fsspec", "aiohttp"}
    assert not {name for name in imported if name.split(".")[0] in heavy}
    assert not [name for name in imported if name.startswith("wetterdienst.provider")]
    assert "wetterdienst.settings" not in imported


def test_the_command_exits_1_for_a_refused_url() -> None:
    """`python -P -m wetterdienst.ui.healthcheck <URL>` exits 1 and prints one line on stderr."""
    done = _command(f"http://127.0.0.1:{_free_port()}/health")

    assert done.returncode == 1
    assert done.stdout == ""
    assert "unhealthy" in done.stderr


def test_a_module_in_the_working_directory_does_not_shadow_the_standard_library(tmp_path: Path) -> None:
    """With `-P` a `json.py` or an `http/` package in the working directory (the server's own) is not imported."""
    marker = tmp_path / "marker"
    shadow = f"from pathlib import Path\nPath({str(marker)!r}).write_text('imported')\nraise SystemExit(99)\n"
    (tmp_path / "json.py").write_text(shadow)
    (tmp_path / "http").mkdir()
    (tmp_path / "http" / "__init__.py").write_text(shadow)
    with _server(200, path="/ready") as port:
        done = _command(f"http://127.0.0.1:{port}/ready", cwd=tmp_path)

    assert done.returncode == 0, done.stderr
    assert not marker.exists()
