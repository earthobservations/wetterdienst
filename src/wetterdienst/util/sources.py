# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Note the files that a request reads, for `Options.with_sources` (GH-4802).

A request that asks for its sources opens a log (`source_log`), and while the values of a station are collected the
log is the one `download_file` writes to (`collecting`). Nothing is noted outside such a block, and without the option
no block is entered, so that a download costs one look at a context variable.

The list says which files were *read*, not which of them a row of the answer came from: a reader's log is kept as long
as the reader, so that a file it holds in memory is named by every answer made from it. What is read to select the
stations is not noted, and neither is a directory listing; a station list or another file that a reader downloads
while it collects a station's values is.

What must never appear is cut from a URL here (`_public_url`): user information, the fragment, the query (unless the
provider says that its query names what was asked, `TimeseriesValues._source_query_is_public`), the path where it is
none the provider says may be told (a pre-signed link), and any address that is not `http(s)`, so that no path of the
host is told.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import functools
import hashlib
import re
import threading
from contextvars import ContextVar
from dataclasses import dataclass, replace
from io import BytesIO
from typing import TYPE_CHECKING, Any, Concatenate, Literal, ParamSpec, TypeVar
from urllib.parse import urlsplit, urlunsplit

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from wetterdienst.util.network import File

_P = ParamSpec("_P")
_S = TypeVar("_S")
_R = TypeVar("_R")

SourceStatus = Literal["read", "not_found", "failed", "unreadable"]

#: what stands for the part of a URL that is left out
LEFT_OUT = "…"

#: a query parameter that carries a credential or signs a link, whatever a provider says of its query
_SECRET_PARAMETER = re.compile(
    r"key|token|secret|passw|passwd|auth|credential|signature|^sig$|^x-amz-|^x-goog-|expires|policy|client_?id|session",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SourceFile:
    """One file a request read.

    `status` is `read`, `not_found` (the provider answered 404), `failed` (the download failed) or `unreadable`
    (it arrived and could not be read). `sha256` and `bytes` are of the body as the reader got it (a
    `Content-Encoding` undone, an archive as it is), None where there is none. `last_modified` is what the provider's
    `Last-Modified` header said, `fetched_at` when the copy read was downloaded or last confirmed by the provider, and
    `from_cache` whether it was served from the cache; each is None where it cannot be told.
    """

    url: str
    status: SourceStatus
    last_modified: dt.datetime | None = None
    fetched_at: dt.datetime | None = None
    from_cache: bool | None = None
    sha256: str | None = None
    bytes: int | None = None


@dataclass(frozen=True)
class Sources:
    """The files a request read, sorted by URL; `complete` is False where some read could not be noted."""

    files: tuple[SourceFile, ...]
    complete: bool = True


@dataclass(frozen=True)
class UrlPolicy:
    """What a provider says of its URLs: whether the query may be told, and whether only some paths may.

    `public_paths`, where given, are the starts of the paths that may be told: any other may hold a signed token.
    """

    public_query: bool = False
    public_paths: tuple[str, ...] = ()


def _public_url(url: str, policy: UrlPolicy) -> str | None:
    """Give a URL as it may be told, None where it is no `http(s)` address."""
    try:
        parts = urlsplit(url)
        host = parts.netloc.rpartition("@")[2]
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    path = parts.path
    if policy.public_paths and not path.startswith(policy.public_paths):
        path = "/" + LEFT_OUT
    query = parts.query
    if query:
        names = (pair.partition("=")[0] for pair in query.split("&"))
        if not policy.public_query or any(_SECRET_PARAMETER.search(name) for name in names):
            query = LEFT_OUT
    return urlunsplit((parts.scheme, host, path, query, ""))


class SourceLog:
    """The files read so far; written to by the threads of a download."""

    def __init__(self) -> None:
        """Begin with nothing read."""
        self._lock = threading.Lock()
        # by URL and fingerprint: a file that changed between two reads of it is two entries
        self._files: dict[tuple[str, str | None], SourceFile] = {}
        #: the logs of the readers of a request, whose files are its files
        self._followed: dict[int, SourceLog] = {}
        self.complete = True

    def __getstate__(self) -> dict[str, object]:
        """Give what a copy or a pickle takes: everything but the lock."""
        with self._lock:
            return {key: value for key, value in self.__dict__.items() if key != "_lock"}

    def __setstate__(self, state: dict[str, object]) -> None:
        """Take over the state of a copy, with a lock of its own."""
        self.__dict__.update(state)
        self._lock = threading.Lock()

    def add(self, url: str, entry: SourceFile) -> None:
        """Note a file by the URL it was asked for by, a later read of the same body over an earlier one."""
        with self._lock:
            before = self._files.get((url, entry.sha256))
            if before is not None and before.status == "unreadable":
                entry = replace(entry, status="unreadable")
            if entry.sha256 is not None:
                # a download that failed and then arrived leaves no gap
                self._files.pop((url, None), None)
            self._files[(url, entry.sha256)] = entry

    def mark_unreadable(self, url: str) -> None:
        """Say that a file that was noted could not be read."""
        with self._lock:
            for key, entry in self._files.items():
                if key[0] == url and entry.status == "read":
                    self._files[key] = replace(entry, status="unreadable")

    def follow(self, reader: SourceLog) -> None:
        """Take a reader's files as the request's, those it notes later included; at no cost for each station."""
        with self._lock:
            self._followed[id(reader)] = reader

    def _collected(self) -> tuple[dict[tuple[str, str | None], SourceFile], bool]:
        with self._lock:
            files, complete, followed = dict(self._files), self.complete, list(self._followed.values())
        for reader in followed:
            others, whole = reader._collected()  # noqa: SLF001
            files.update(others)
            complete = complete and whole
        return files, complete

    def sources(self) -> Sources:
        """Give what was noted."""
        files, complete = self._collected()
        ordered = sorted(files.values(), key=lambda file: (file.url, file.sha256 or ""))
        return Sources(tuple(ordered), complete)


#: the log of the request that asked for its sources, and that of the station being collected
_REQUEST: ContextVar[SourceLog | None] = ContextVar("wetterdienst_sources_of_request", default=None)
_COLLECTING: ContextVar[tuple[SourceLog, UrlPolicy] | None] = ContextVar(
    "wetterdienst_sources_collecting", default=None
)


@contextlib.contextmanager
def source_log(*, wanted: bool) -> Generator[SourceLog | None]:
    """Hold the log of a request for the block, the one already held where there is one; None where none is `wanted`."""
    if not wanted:
        yield None
        return
    if (log := _REQUEST.get()) is not None:
        yield log
        return
    log = SourceLog()
    token = _REQUEST.set(log)
    try:
        yield log
    finally:
        _REQUEST.reset(token)


def listing_sources(
    wanted: Callable[[_S], bool],
) -> Callable[[Callable[Concatenate[_S, _P], _R]], Callable[Concatenate[_S, _P], _R]]:
    """Give the result of a call its `sources`, where `wanted` says its object asks for them.

    The result is a dataclass with `sources` and `df`. One with rows and no file noted was made from something that
    could not be noted, and its list says that it is not complete.
    """

    def decorate(call: Callable[Concatenate[_S, _P], _R]) -> Callable[Concatenate[_S, _P], _R]:
        @functools.wraps(call)
        def listed(self: _S, *args: _P.args, **kwargs: _P.kwargs) -> _R:
            with source_log(wanted=wanted(self)) as log:
                result: Any = call(self, *args, **kwargs)
            if log is None:
                return result
            sources = log.sources()
            if not sources.files and not result.df.is_empty():
                sources = replace(sources, complete=False)
            return replace(result, sources=sources)

        return listed

    return decorate


def collected_for_the_request() -> bool:
    """Tell whether a request's log is held, which takes over what is collected."""
    return _REQUEST.get() is not None


@contextlib.contextmanager
def collecting(*, wanted: bool, policy: UrlPolicy, into: SourceLog | None = None) -> Generator[SourceLog | None]:
    """Note the downloads of the block `into` a reader's log, which the request's log takes over at the end.

    No `yield` of a generator may be inside the block: a context variable set there would stay set in its caller.
    """
    if not wanted:
        yield None
        return
    log = SourceLog() if into is None else into
    token = _COLLECTING.set((log, policy))
    try:
        yield log
    finally:
        _COLLECTING.reset(token)
        if (request := _REQUEST.get()) is not None:
            request.follow(log)


def current() -> tuple[SourceLog, UrlPolicy] | None:
    """Give what downloads are noted in here, for a thread that starts with no copy of the context."""
    return _COLLECTING.get()


@contextlib.contextmanager
def carried(collector: tuple[SourceLog, UrlPolicy] | None) -> Generator[None]:
    """Note the downloads of another thread where those of `current` were noted."""
    token = _COLLECTING.set(collector)
    try:
        yield
    finally:
        _COLLECTING.reset(token)


def note_file(file: File) -> None:
    """Note a downloaded file, where downloads are being noted."""
    if (collector := _COLLECTING.get()) is None:
        return
    log, policy = collector
    url = _public_url(file.url, policy)
    if url is None:
        log.complete = False
        return
    status: SourceStatus = "not_found" if file.status == 404 else "failed"
    sha256 = size = fetched_at = None
    if isinstance(file.content, BytesIO):
        status = "read"
        # not a read of the body in the sense of `_ServedBody`, which is why it is asked of `BytesIO`
        with BytesIO.getbuffer(file.content) as body:
            sha256, size = hashlib.sha256(body).hexdigest(), body.nbytes
        if file.cached_at is not None:
            fetched_at = dt.datetime.fromtimestamp(file.cached_at, dt.UTC)
        elif not file.from_cache:
            fetched_at = dt.datetime.now(dt.UTC)
    log.add(
        file.url,
        SourceFile(
            url=url,
            status=status,
            last_modified=file.last_modified,
            fetched_at=fetched_at,
            from_cache=file.from_cache if status == "read" else None,
            sha256=sha256,
            bytes=size,
        ),
    )


def note_body(url: str, body: BytesIO) -> None:
    """Note a body read other than by `download_file`, of which neither date nor cache can be told."""
    if (collector := _COLLECTING.get()) is None:
        return
    log, policy = collector
    public = _public_url(url, policy)
    if public is None:
        log.complete = False
        return
    with BytesIO.getbuffer(body) as content:
        entry = SourceFile(url=public, status="read", sha256=hashlib.sha256(content).hexdigest(), bytes=content.nbytes)
    log.add(url, entry)


def note_unreadable(url: str) -> None:
    """Say that a downloaded file could not be read, where downloads are being noted."""
    if (collector := _COLLECTING.get()) is not None:
        collector[0].mark_unreadable(url)
