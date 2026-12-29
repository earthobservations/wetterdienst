# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for `silence_timeout`, against a proxy on this machine (GH-5279)."""

import socket
import threading
from collections.abc import Generator
from http import HTTPStatus
from pathlib import Path

import pytest

from wetterdienst.util.network import download_file, silence_timeout


@pytest.fixture
def silent_proxy() -> Generator[tuple[str, list[bytes]]]:
    """Serve a proxy that takes a connection, reads the `CONNECT` and never answers it."""
    listener = socket.create_server(("127.0.0.1", 0))
    asked: list[bytes] = []
    connections: list[socket.socket] = []

    def accept() -> None:
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            connections.append(connection)
            asked.append(connection.recv(4096))

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}", asked
    finally:
        listener.close()
        for connection in connections:
            connection.close()


def test_a_proxy_that_never_answers_the_connect_is_given_up(
    silent_proxy: tuple[str, list[bytes]], tmp_path: Path
) -> None:
    """The download ends with the limit, long before the test's own hang limit would."""
    proxy, asked = silent_proxy
    files = []

    def get() -> None:
        files.append(
            download_file(
                "https://ncei.invalid/file.csv",
                tmp_path,
                client_kwargs={"proxy": proxy, "timeout": silence_timeout(0.5)},
                attempts=1,
            )
        )

    thread = threading.Thread(target=get, daemon=True)
    thread.start()
    # without the limit only `MAX_DOWNLOAD_SECONDS`, an hour, ends it
    thread.join(30)
    assert not thread.is_alive()
    assert asked[0].startswith(b"CONNECT ncei.invalid:443")
    assert files[0].status == HTTPStatus.REQUEST_TIMEOUT
