# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Our `find` lists what fsspec's lists, without keeping the entries (GH-5410). The server is local."""

from __future__ import annotations

import asyncio
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest
from fsspec.asyn import AsyncFileSystem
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
    """Serve a tree with files at two depths and an empty directory."""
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


def _upstream(url: str) -> list[str]:
    return UpstreamHTTPFileSystem(skip_instance_cache=True).find(url, on_error="raise")


def test_a_directory_below_that_is_not_there_is_left_out(base: str, tmp_path: Path) -> None:
    """As `find` leaves it out: the listing is of the rest, and not of nothing."""
    (tmp_path / "tree" / "index.html").write_text('<a href="1999/">1999/</a> <a href="gone/">gone/</a>')
    assert _find(f"{base}/tree/") == _upstream(f"{base}/tree/")
    assert _find(f"{base}/tree/") == [f"{base}/tree/1999/a.zip", f"{base}/tree/1999/deep/c.zip"]


@pytest.mark.parametrize("error", [OSError, TimeoutError])
def test_a_directory_below_that_cannot_be_read_is_left_out(
    base: str, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """The URL asked for is the one that raises."""
    ls = HTTPFileSystem._ls  # noqa: SLF001

    async def failing(self: HTTPFileSystem, url: str, **kwargs: object) -> list:
        if url.endswith("/2000"):
            raise error
        return await ls(self, url, **kwargs)

    monkeypatch.setattr(HTTPFileSystem, "_ls", failing)
    files = [name.removeprefix(f"{base}/tree/") for name in _find(f"{base}/tree/")]
    assert files == ["1999/a.zip", "1999/deep/c.zip", "a.zip", "list.txt"]
    with pytest.raises(error):
        _find(f"{base}/tree/2000")


def test_a_file_linked_twice_is_listed_once(base: str, tmp_path: Path) -> None:
    """By its directory and by itself."""
    (tmp_path / "tree" / "index.html").write_text('<a href="1999/">1999/</a> <a href="1999/a.zip">a.zip</a>')
    assert _find(f"{base}/tree/") == _upstream(f"{base}/tree/")


@pytest.mark.parametrize(
    "links",
    [
        ("a.zip", "./a.zip"),
        ("a.zip", "1999/a.zip"),
        ("2000/deep/", "1999/deep/"),
    ],
)
def test_links_of_a_page_with_the_same_last_part(base: str, tmp_path: Path, links: tuple[str, str]) -> None:
    """One of them is listed, the later one, as `find` has it."""
    (tmp_path / "tree" / "2000" / "deep").mkdir()
    (tmp_path / "tree" / "2000" / "deep" / "d.zip").write_bytes(b"x")
    (tmp_path / "tree" / "index.html").write_text(" ".join(f'<a href="{link}">{link}</a>' for link in links))
    # `find` reads the page's links from a set: the listing is read once and both are given its order
    fs = HTTPFileSystem(use_listings_cache=True, listings_expiry_time=60, listings_cache_location=tmp_path / "cache")
    ours = fs.find(f"{base}/tree/", on_error="raise")
    theirs = asyncio.run_coroutine_threadsafe(AsyncFileSystem._find(fs, f"{base}/tree/", on_error="raise"), fs.loop)  # noqa: SLF001
    assert ours == theirs.result()
    assert len(ours) == 1


def test_directories_without_an_end(base: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """As a server makes them that lists a directory in every one: the listing ends."""

    async def deeper(_: HTTPFileSystem, url: str, **__: object) -> list:
        return [{"name": f"{url.rstrip('/')}/status/", "size": None, "type": "directory"}]

    monkeypatch.setattr(HTTPFileSystem, "_ls", deeper)
    with pytest.raises(RecursionError):
        _find(f"{base}/tree/")
