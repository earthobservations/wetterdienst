# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Our `find` lists what fsspec's lists, without keeping the entries (GH-5410). The server is local."""

from __future__ import annotations

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest
from fsspec.implementations.http import HTTPFileSystem as UpstreamHTTPFileSystem

from wetterdienst.util.network import HTTPFileSystem

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def base(tmp_path: Path) -> Generator[str]:
    """Serve a tree with files at two depths, a directory of the same name as a file elsewhere and an empty one."""
    for name in ["a.zip", "list.txt", "2000/b.zip", "2000/a.zip", "1999/deep/c.zip", "1999/a.zip"]:
        path = tmp_path / "tree" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    (tmp_path / "tree" / "empty").mkdir()
    handler = functools.partial(_Quiet, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _find(url: str) -> list[str]:
    return HTTPFileSystem(use_listings_cache=False, listings_expiry_time=0).find(url, on_error="raise")


@pytest.mark.parametrize("path", ["/tree/", "/tree/1999/", "/tree/empty/", "/tree/a.zip"])
def test_the_files_are_those_that_find_gives(base: str, path: str) -> None:
    """The same addresses in the same order."""
    upstream = UpstreamHTTPFileSystem(skip_instance_cache=True).find(base + path, on_error="raise")
    assert _find(base + path) == upstream


def test_every_file_below_the_directory_is_listed(base: str) -> None:
    """Subdirectories are walked, at any depth."""
    files = _find(f"{base}/tree/")
    assert [name.removeprefix(f"{base}/tree/") for name in files] == [
        "1999/a.zip",
        "1999/deep/c.zip",
        "2000/a.zip",
        "2000/b.zip",
        "a.zip",
        "list.txt",
    ]


def test_a_directory_that_is_not_there_raises(base: str) -> None:
    """As `find` with `on_error="raise"` does, which the listing tells an empty answer by."""
    with pytest.raises(FileNotFoundError):
        _find(f"{base}/nowhere/")
