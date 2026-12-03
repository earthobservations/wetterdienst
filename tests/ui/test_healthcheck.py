# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The container's health probe, `python -m wetterdienst.ui.healthcheck` (GH-4602)."""

from __future__ import annotations

import http.server
import json
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING

from wetterdienst.ui.healthcheck import listening_ports, main, ok

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import pytest

HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
TIMEOUT = 1.0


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

        assert main([], tables=tables, timeout=TIMEOUT) == 0

    out = capsys.readouterr()
    assert (out.out, out.err) == ("", "")


def test_main_is_unhealthy_when_the_port_answers_503(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A 503 is unhealthy, with one line on stderr."""
    with _server(503) as port:
        tables = _tables(tmp_path, _tcp((_hex(port, "0100007F"), "0A")))

        assert main([], tables=tables, timeout=TIMEOUT) == 1

    assert "unhealthy" in capsys.readouterr().err


def test_main_skips_ports_that_are_no_http_server(tmp_path: Path) -> None:
    """A port that never answers or answers no HTTP is skipped for the one that answers."""
    with _silent_socket() as silent, _not_http() as junk, _server(200) as good:
        # the probe sorts the ports and tries each: whichever order they come in, the others are skipped
        tables = _tables(tmp_path, _tcp(*[(_hex(port, "0100007F"), "0A") for port in (good, junk, silent)]))

        assert main([], tables=tables, timeout=TIMEOUT) == 0


def test_main_skips_a_refused_port(tmp_path: Path) -> None:
    """A listening port that refuses the connection is skipped."""
    with _server(200) as good:
        tables = _tables(tmp_path, _tcp((_hex(_free_port()), "0A"), (_hex(good), "0A")))

        assert main([], tables=tables, timeout=TIMEOUT) == 0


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


# --- a URL ----------------------------------------------------------------------------------------------------------


def test_url_mode_asks_that_url_only(capsys: pytest.CaptureFixture[str]) -> None:
    """With a URL only that URL is asked: 200 is healthy, a 404 is not."""
    with _server(200, path="/ready") as port:
        assert main([f"http://127.0.0.1:{port}/ready"], timeout=TIMEOUT) == 0
        assert capsys.readouterr().err == ""
        assert main([f"http://127.0.0.1:{port}/health"], timeout=TIMEOUT) == 1  # 404
        assert "unhealthy" in capsys.readouterr().err


def test_url_mode_refused_and_not_a_url() -> None:
    """A refused connection and a string that is no URL are unhealthy, not a crash."""
    assert main([f"http://127.0.0.1:{_free_port()}/health"], timeout=TIMEOUT) == 1
    assert main(["not a url"], timeout=TIMEOUT) == 1
    assert not ok(f"http://127.0.0.1:{_free_port()}/", timeout=TIMEOUT)


def test_too_many_arguments_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """More than one argument is a usage error (2)."""
    assert main(["http://a", "http://b"]) == 2
    assert "usage" in capsys.readouterr().err


def test_a_proxy_in_the_environment_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """The probe asks the container itself, whatever `HTTP_PROXY` says."""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    with _server(200) as port:
        assert ok(f"http://localhost:{port}/health", timeout=TIMEOUT)


# --- as the image runs it -------------------------------------------------------------------------------------------


def test_the_module_runs_as_a_command_and_imports_no_heavy_package() -> None:
    """Run as `python -m`, the probe imports neither polars, pydantic nor a provider."""
    code = (
        "import json, runpy, sys\n"
        "code = None\n"
        "try:\n"
        "    runpy.run_module('wetterdienst.ui.healthcheck', run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    code = e.code\n"
        "print(json.dumps({'code': code, 'modules': sorted(sys.modules)}))\n"
    )
    with _server(200, path="/ready") as port:
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-c", code, f"http://127.0.0.1:{port}/ready"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout.splitlines()[-1])
    assert report["code"] == 0
    modules = set(report["modules"])
    heavy = {"polars", "pydantic", "pydantic_core", "pydantic_settings", "numpy", "pandas", "fsspec", "aiohttp"}
    assert not {m for m in modules if m.split(".")[0] in heavy}
    assert not [m for m in modules if m.startswith("wetterdienst.provider")]
    assert "wetterdienst.settings" not in modules
    assert "__main__" in modules  # the module itself, run under that name


def test_the_module_as_a_command_exits_1_for_a_refused_url() -> None:
    """`python -m wetterdienst.ui.healthcheck <URL>` exits 1 and prints one line on stderr."""
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "wetterdienst.ui.healthcheck", f"http://127.0.0.1:{_free_port()}/health"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 1
    assert done.stdout == ""
    assert "unhealthy" in done.stderr
