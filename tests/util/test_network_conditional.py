# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An expired copy is asked about with its validators instead of being downloaded again (GH-5365)."""

from __future__ import annotations

import contextlib
import errno
import gzip
import json
import threading
import time
from datetime import UTC, datetime
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

import pytest

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.util import network
from wetterdienst.util.network import download_file, drop_cached_file

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from wetterdienst.util.network import File

_TTL = CacheExpiry.FIVE_MINUTES
_OLD = "Wed, 01 Jan 2020 00:00:00 GMT"


class _Server(ThreadingHTTPServer):
    """Serves one file with the validators it is told to, and records what it is asked with."""

    body = b"first"
    etag: str | None = '"1"'
    modified: str | None = _OLD
    status: int | None = None
    compress = False
    #: whether a request with a matching validator is answered with a 304, `"always"` for any request
    conditional: bool | str = True
    redirect_to: str | None = None
    before_answer: Callable[[], None] | None = None
    #: a `304` that names neither the validators nor anything else of the file
    bare = False

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.asked: list[dict[str, str]] = []
        self.answered: list[int] = []

    def url(self, path: str = "/file.txt") -> str:
        return f"http://127.0.0.1:{self.server_address[1]}{path}"


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, *args: object) -> None:
        pass

    def date_time_string(self, timestamp: float | None = None) -> str:
        # the real time, also while a test has moved `time.time` on: a date ahead of now is taken for none
        return formatdate(datetime.now(UTC).timestamp() if timestamp is None else timestamp, usegmt=True)

    def do_GET(self) -> None:
        server = self.server
        server.asked.append({"path": self.path, **{key.lower(): value for key, value in self.headers.items()}})
        if server.redirect_to is not None and self.path == "/file.txt":
            self._answer(302, {"Location": server.redirect_to}, b"")
            return
        if server.before_answer is not None:
            before, server.before_answer = server.before_answer, None
            before()
        matches = server.etag is not None and self.headers.get("If-None-Match") == server.etag
        if server.etag is None:
            matches = server.modified is not None and self.headers.get("If-Modified-Since") == server.modified
        headers = {"ETag": server.etag, "Last-Modified": server.modified}
        if server.status is not None:
            self._answer(server.status, {}, b"")
        elif server.conditional in {"always", "once"} or (server.conditional and matches):
            if server.conditional == "once":
                server.conditional = False
            # as nginx and others do, the length of the file that is not sent
            named = {} if server.bare else headers
            self._answer(304, {**named, "Content-Length": str(len(server.body))}, b"")
        elif server.compress:
            self._answer(200, {**headers, "Content-Encoding": "gzip"}, gzip.compress(server.body))
        else:
            self._answer(200, headers, server.body)

    def _answer(self, status: int, headers: dict[str, str | None], body: bytes) -> None:
        self.server.answered.append(status)
        self.send_response(status)
        headers = {"Content-Length": str(len(body)), **headers}
        for name, value in headers.items():
            if value is not None:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server() -> Generator[_Server]:
    """Run a local server of one file."""
    instance = _Server()
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    """Move `time.time` on, so that a copy expires without a wait."""
    real = time.time
    offset = [0.0]
    monkeypatch.setattr(time, "time", lambda: real() + offset[0])

    def later(seconds: float = 600.0) -> None:
        offset[0] += seconds

    return later


def _get(server: _Server, cache_dir: Path, **kwargs: Any) -> File:  # noqa: ANN401
    kwargs.setdefault("ttl", _TTL)
    file = download_file(kwargs.pop("url", server.url()), cache_dir, **kwargs)
    file.raise_if_exception()
    return file


def _body(file: File) -> bytes:
    return file.content.getvalue()


def _blob(cache_dir: Path) -> Path:
    (sidecar,) = cache_dir.glob("fsspec/*/*.lm")
    return sidecar.with_suffix("")


def _was_conditional(asked: dict[str, str]) -> bool:
    return "if-none-match" in asked or "if-modified-since" in asked


def test_an_unchanged_file_is_answered_from_the_copy_and_starts_a_new_term(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """A `304` keeps the bytes and their date, and the copy is good for another ttl."""
    first = _get(server, tmp_path)
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 304]
    assert server.asked[1]["if-none-match"] == '"1"'
    assert server.asked[1]["if-modified-since"] == _OLD
    assert _body(second) == b"first"
    assert second.from_cache is True
    assert second.cached_at >= first.cached_at + 600
    assert second.last_modified == first.last_modified is not None
    # the new term is the whole of the ttl, and is read from the metadata file by another filesystem
    clock(200)
    network.NetworkFilesystemManager._get_filesystems().clear()  # noqa: SLF001
    assert _get(server, tmp_path).from_cache is True
    assert len(server.asked) == 2
    clock()
    _get(server, tmp_path)
    assert server.answered == [200, 304, 304]


def test_a_changed_file_is_downloaded_and_its_own_validators_are_kept(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """A `200` replaces the copy and what it is asked about with."""
    _get(server, tmp_path)
    server.body, server.etag = b"second, longer", '"2"'
    clock()
    changed = _get(server, tmp_path)
    clock()
    again = _get(server, tmp_path)

    assert server.answered == [200, 200, 304]
    assert (_body(changed), changed.from_cache) == (b"second, longer", False)
    assert server.asked[2]["if-none-match"] == '"2"'
    assert _body(again) == b"second, longer"


@pytest.mark.parametrize(
    ("etag", "modified"),
    [
        pytest.param(None, None, id="none"),
        # a date that is the time of the answer (SMHI, FMI) is no date of the file
        pytest.param(None, "now", id="the-date-of-the-answer"),
        pytest.param(None, "just-now", id="too-fresh-to-tell-two-states-apart"),
        pytest.param(None, "no date", id="no-date"),
    ],
)
def test_a_copy_without_validators_is_downloaded_as_before(
    server: _Server, tmp_path: Path, clock: Callable, etag: str | None, modified: str | None
) -> None:
    """No `ETag` and no date to ask back: a plain request."""
    if modified in {"now", "just-now"}:
        modified = formatdate(time.time() - (0 if modified == "now" else 5), usegmt=True)
    server.etag, server.modified = etag, modified
    _get(server, tmp_path)
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 200]
    assert not _was_conditional(server.asked[1])
    assert second.from_cache is False


def test_the_date_alone_is_asked_back(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """`If-Modified-Since` without an `ETag`."""
    server.etag = None
    _get(server, tmp_path)
    clock()
    assert _get(server, tmp_path).from_cache is True
    assert server.answered == [200, 304]


def test_a_server_that_ignores_the_validators_is_asked_as_before(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """A `200` to a conditional request is a download."""
    server.conditional = False
    _get(server, tmp_path)
    clock()
    server.body = b"second"
    second = _get(server, tmp_path)

    assert (_body(second), second.from_cache) == (b"second", False)


def test_a_weak_etag_is_asked_back_and_a_compressed_body_is_held_as_read(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """The copy is the decoded body, asked about with the same `Accept-Encoding`."""
    server.etag, server.compress = 'W/"1"', True
    _get(server, tmp_path, url=server.url("/file.txt"))
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 304]
    assert server.asked[0]["accept-encoding"] == server.asked[1]["accept-encoding"]
    assert _body(second) == b"first"


def test_a_dropped_copy_is_not_asked_about(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """A `304` would bring back nothing for a copy that was dropped as unreadable."""
    _get(server, tmp_path)
    assert drop_cached_file(server.url(), tmp_path, _TTL) is True
    clock()
    _get(server, tmp_path)

    assert server.answered == [200, 200]
    assert not _was_conditional(server.asked[1])


def test_a_dropped_copy_whose_blob_stays_is_not_asked_about(
    server: _Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows does not remove a file that is open: the row and the record go all the same."""
    _get(server, tmp_path)
    blob = _blob(tmp_path)

    def refused(path: str) -> None:
        raise PermissionError(path)

    monkeypatch.setattr("os.remove", refused)
    drop_cached_file(server.url(), tmp_path, _TTL)

    assert blob.exists()
    assert not blob.with_name(blob.name + ".lm").exists()


def test_a_copy_that_the_cooldown_keeps_is_not_asked_about_once_it_expires(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """An unreadable copy the cooldown keeps would else be renewed by every `304`."""
    _get(server, tmp_path)
    assert drop_cached_file(server.url(), tmp_path, _TTL) is True
    _get(server, tmp_path)
    assert drop_cached_file(server.url(), tmp_path, _TTL) is False
    # read as it is until it expires, with its date
    kept = _get(server, tmp_path)
    assert (kept.from_cache, kept.last_modified is not None) == (True, True)
    clock()
    _get(server, tmp_path)

    assert server.answered == [200, 200, 200]
    assert not _was_conditional(server.asked[2])


@pytest.mark.parametrize("damage", ["gone", "cut", "no-record", "old-record", "damaged-record"])
def test_a_copy_that_is_not_usable_is_downloaded_in_full(
    server: _Server, tmp_path: Path, clock: Callable, damage: str
) -> None:
    """Gone, of another size, or without a record of its validators."""
    _get(server, tmp_path)
    blob = _blob(tmp_path)
    sidecar = blob.with_name(blob.name + ".lm")
    if damage == "gone":
        blob.unlink()
    elif damage == "cut":
        blob.write_bytes(b"fir")
    elif damage == "no-record":
        sidecar.unlink()
    elif damage == "old-record":
        # as an earlier version wrote it: the date, the size and the time
        record = json.loads(sidecar.read_text())
        sidecar.write_text(json.dumps({key: record[key] for key in ("last_modified", "size", "mtime_ns")}))
    else:
        sidecar.write_text('{"etag": 1')
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 200]
    assert not _was_conditional(server.asked[1])
    assert _body(second) == b"first"


@pytest.mark.parametrize("meanwhile", ["removed", "replaced", "dropped"])
def test_a_304_for_a_copy_that_is_not_there_any_more_is_one_full_download(
    server: _Server, tmp_path: Path, clock: Callable, meanwhile: str
) -> None:
    """The copy goes, or becomes another one, while the server is asked."""
    _get(server, tmp_path)
    blob = _blob(tmp_path)

    def act() -> None:
        if meanwhile == "removed":
            blob.unlink()
        elif meanwhile == "replaced":
            # what another process puts there, whose validators are not those asked with
            other = blob.with_name("other")
            other.write_bytes(b"other")
            other.replace(blob)
        else:
            drop_cached_file(server.url(), tmp_path, _TTL)

    server.before_answer = act
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 304, 200]
    assert not _was_conditional(server.asked[2])
    assert (_body(second), second.from_cache) == (b"first", False)


def test_a_304_to_a_request_for_the_whole_file_is_an_error_and_no_loop(server: _Server, tmp_path: Path) -> None:
    """There is nothing to serve, and nothing to ask again."""
    server.conditional = "always"
    file = download_file(server.url(), tmp_path, ttl=_TTL)

    with pytest.raises(network.DownloadError, match="304 Not Modified"):
        file.raise_if_exception()
    assert server.answered == [304]


def test_a_failed_revalidation_fails_as_a_download_does_and_keeps_the_validators(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """The same error and the same second attempt as for a download."""
    _get(server, tmp_path)
    clock()
    server.status = 503
    failed = download_file(server.url(), tmp_path, ttl=_TTL)
    server.status = None

    assert failed.status == 503
    assert server.answered == [200, 503, 503]
    assert _get(server, tmp_path).from_cache is True
    assert server.answered[-1] == 304


def test_a_copy_that_is_known_to_be_old_is_downloaded_in_full(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """`refetch_before` says the copy is not the file."""
    _get(server, tmp_path)
    clock()
    _get(server, tmp_path, refetch_before=time.time())

    assert server.answered == [200, 200]
    assert not _was_conditional(server.asked[1])


def test_a_body_that_is_a_day_old_is_downloaded_again(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """A server that answers 304 for ever keeps a copy for a day."""
    _get(server, tmp_path)
    server.conditional = "always"
    for _ in range(23):
        clock(3600)
        assert _get(server, tmp_path).from_cache is True
    clock(3600 + 60)
    server.conditional = False
    server.body = b"second"

    assert _body(_get(server, tmp_path)) == b"second"
    assert server.answered == [200, *[304] * 23, 200]
    assert not _was_conditional(server.asked[-1])


@pytest.mark.parametrize("cache", [{"cache_disable": True}, {"ttl": CacheExpiry.NO_CACHE}])
def test_without_a_cache_nothing_is_asked_about(server: _Server, tmp_path: Path, cache: dict) -> None:
    """`cache_disable` and `NO_CACHE` hold no copy."""
    _get(server, tmp_path, **cache)
    _get(server, tmp_path, **cache)

    assert server.answered == [200, 200]
    assert not _was_conditional(server.asked[1])


def test_a_304_is_not_refused_for_its_size_and_counts_nothing(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """The ceiling is for what is fetched, and a `304` fetches nothing."""
    _get(server, tmp_path)
    clock()
    # smaller than the copy, which the 304 names the length of
    second = _get(server, tmp_path, max_bytes=1)

    assert second.from_cache is True
    assert server.answered == [200, 304]


@pytest.mark.parametrize(("etag", "conditional_status"), [('"1"', 304), (None, 200)])
def test_after_a_redirect_the_date_is_not_sent_on(
    server: _Server, tmp_path: Path, clock: Callable, etag: str | None, conditional_status: int
) -> None:
    """Another file may be older than the copy, so only the `ETag` goes to the target."""
    server.etag, server.redirect_to = etag, "/target.txt"
    _get(server, tmp_path)
    clock()
    _get(server, tmp_path)

    assert server.answered == [302, 200, 302, conditional_status]
    assert "if-modified-since" not in server.asked[3]
    assert server.asked[3].get("if-none-match") == etag


def test_a_304_from_another_address_than_the_copy_came_from_is_not_taken(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """The redirect leads elsewhere now, to a file that calls itself the same."""
    server.redirect_to = "/first.txt"
    _get(server, tmp_path)
    server.redirect_to, server.body = "/second.txt", b"of another file"
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [302, 200, 302, 304, 302, 200]
    assert _body(second) == b"of another file"


def test_a_bare_304_from_another_address_is_not_taken(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """A `304` that names no validator says where it is from all the same."""
    server.redirect_to, server.bare = "/first.txt", True
    _get(server, tmp_path)
    server.redirect_to, server.body = "/second.txt", b"of another file"
    clock()

    assert _body(_get(server, tmp_path)) == b"of another file"
    assert server.answered == [302, 200, 302, 304, 302, 200]


def test_a_304_with_a_newer_date_dates_the_copy(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """The same content stored again keeps its `ETag` and has a new `Last-Modified`."""
    _get(server, tmp_path)
    server.modified = "Thu, 02 Jan 2025 00:00:00 GMT"
    clock()
    second = _get(server, tmp_path)
    third = _get(server, tmp_path)

    assert server.answered == [200, 304]
    assert second.last_modified == third.last_modified == datetime(2025, 1, 2, tzinfo=UTC)
    clock()
    _get(server, tmp_path)
    assert server.asked[-1]["if-modified-since"] == server.modified
    assert server.asked[-1]["if-none-match"] == '"1"'


def test_a_renewal_without_the_lock_is_a_copy_that_is_held(
    server: _Server, tmp_path: Path, clock: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process holds the directory: nothing is written, and the answer is dated all the same."""
    first = _get(server, tmp_path)

    @contextlib.contextmanager
    def taken(*_args: object, **_kwargs: object) -> Generator[bool]:
        yield False

    clock()
    monkeypatch.setattr(network, "_locked_across_processes", taken)
    second = _get(server, tmp_path)

    assert second.from_cache is True
    assert second.cached_at >= first.cached_at + 600


def test_a_term_that_cannot_be_saved_is_no_second_download(
    server: _Server, tmp_path: Path, clock: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses the replace of a metadata file that another process has open."""
    _get(server, tmp_path)

    def refused(*_args: object) -> None:
        raise PermissionError(errno.EACCES, "in use")

    clock()
    monkeypatch.setattr(network._OneWriteCacheMetadata, "_save", refused)  # noqa: SLF001

    assert _get(server, tmp_path).from_cache is True
    assert server.answered == [200, 304]
    assert not network._cache_dirs_unwritable_until  # noqa: SLF001


def test_a_copy_evicted_after_its_renewal_is_told_as_downloaded(
    server: _Server, tmp_path: Path, clock: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The blob goes between the `304` and the read of it: the full download that follows is no cache hit."""
    _get(server, tmp_path)
    blob = _blob(tmp_path)
    original = network._renew  # noqa: SLF001

    def then_evicted(*args: Any) -> bool:  # noqa: ANN401
        renewed = original(*args)
        blob.unlink()
        return renewed

    monkeypatch.setattr(network, "_renew", then_evicted)
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 304, 200]
    assert (_body(second), second.from_cache) == (b"first", False)


@pytest.mark.parametrize("full", [False, True])
def test_a_304_under_way_does_not_renew_a_copy_the_cooldown_keeps(
    server: _Server, tmp_path: Path, clock: Callable, monkeypatch: pytest.MonkeyPatch, *, full: bool
) -> None:
    """A copy found unreadable while the server is asked is downloaded in full, also on a full volume."""
    _get(server, tmp_path)
    drop_cached_file(server.url(), tmp_path, _TTL)
    _get(server, tmp_path)

    def found_unreadable() -> None:
        if full:
            monkeypatch.setattr(network, "_write_sidecar", lambda *_args, **_kwargs: None)
        assert drop_cached_file(server.url(), tmp_path, _TTL) is False

    clock()
    server.before_answer = found_unreadable
    _get(server, tmp_path)

    assert server.answered == [200, 200, 304, 200]


def test_a_file_held_for_a_week_is_asked_about_after_its_week(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """The age a copy is asked about goes with the ttl: once after one week, in full after two."""
    week = CacheExpiry.ONE_WEEK
    _get(server, tmp_path, ttl=week)
    clock(week.value + 60)
    assert _get(server, tmp_path, ttl=week).from_cache is True
    clock(week.value + 60)
    assert _get(server, tmp_path, ttl=week).from_cache is False
    assert server.answered == [200, 304, 200]


def test_an_etag_that_cannot_be_sent_back_is_none(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """A control character, which aiohttp reads and refuses to write."""
    server.etag, server.modified = '"a\x01b"', None
    _get(server, tmp_path)
    clock()

    assert _body(_get(server, tmp_path)) == b"first"
    assert server.answered == [200, 200]


@pytest.mark.parametrize(
    ("etag", "new_etag", "new_modified"),
    [
        # an older file put back, under a server that answers 304 to any date at or before the one asked with
        pytest.param(None, None, "Sun, 01 Dec 2019 00:00:00 GMT", id="an-older-date"),
        pytest.param('"1"', '"0"', _OLD, id="another-etag"),
    ],
)
def test_a_304_that_names_another_file_is_not_taken(
    server: _Server, tmp_path: Path, clock: Callable, etag: str | None, new_etag: str | None, new_modified: str
) -> None:
    """The whole file, and its own date."""
    server.etag = etag
    _get(server, tmp_path)
    server.etag, server.modified, server.body, server.conditional = new_etag, new_modified, b"older", "once"
    clock()
    second = _get(server, tmp_path)

    assert server.answered == [200, 304, 200]
    assert _body(second) == b"older"


def test_neither_the_query_of_an_address_nor_a_credential_is_written_beside_the_copy(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """The address a body came from is kept as a hash, without its query."""
    server.redirect_to = "/target.txt?signature=SECRET-SIGNATURE"
    client_kwargs = {"headers": {"Authorization": "Bearer SECRET-TOKEN"}}
    _get(server, tmp_path, client_kwargs=client_kwargs)
    clock()
    assert _get(server, tmp_path, client_kwargs=client_kwargs).from_cache is True

    assert server.asked[-1]["authorization"] == "Bearer SECRET-TOKEN"
    held = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert b"SECRET" not in held


def test_the_sweep_keeps_what_can_still_be_asked_about(server: _Server, tmp_path: Path, clock: Callable) -> None:
    """An expired copy with validators stays for one more term, one without goes at once."""
    _get(server, tmp_path)
    server.etag = server.modified = None
    plain = server.url("/plain.txt")
    _get(server, tmp_path, url=plain)
    filesystem = network.NetworkFilesystemManager.get(tmp_path, _TTL, cache_disable=False)
    clock()

    filesystem.clear_expired_cache(expiry_time=_TTL.value)

    assert list(filesystem._metadata.cached_files[-1]) == [server.url()]  # noqa: SLF001
    network.NetworkFilesystemManager._get_filesystems().clear()  # noqa: SLF001
    server.etag = '"1"'
    assert _get(server, tmp_path).from_cache is True
    assert server.answered == [200, 200, 304]
    # renewed, and so not swept as old
    network.NetworkFilesystemManager.get(tmp_path, _TTL, cache_disable=False).clear_expired_cache(
        expiry_time=_TTL.value
    )
    assert _get(server, tmp_path).from_cache is True
    assert len(server.asked) == 3
    # nothing has asked for it for more than one more term and an hour: it goes, though it could be asked about
    clock(_TTL.value + 3700)
    network.NetworkFilesystemManager.get(tmp_path, _TTL, cache_disable=False).clear_expired_cache(
        expiry_time=_TTL.value
    )
    assert not list(tmp_path.glob("fsspec/*/*.lm"))


def test_downloads_that_wait_for_a_revalidation_are_told_the_copy_was_read(
    server: _Server, tmp_path: Path, clock: Callable
) -> None:
    """One request for all of them, and none of them downloaded anything."""
    _get(server, tmp_path)
    clock()
    server.before_answer = lambda: time.sleep(0.3)
    files: list[File] = []
    threads = [threading.Thread(target=lambda: files.append(_get(server, tmp_path))) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert server.answered == [200, 304]
    assert [(_body(file), file.from_cache) for file in files] == [(b"first", True)] * 4
