# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Network utilities for the wetterdienst package."""

from __future__ import annotations

import asyncio
import atexit
import base64
import contextlib
import datetime as dt
import errno
import functools
import gzip
import hashlib
import ipaddress
import json
import logging
import math
import os
import posixpath
import re
import shutil
import sqlite3
import ssl
import tarfile
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from collections.abc import AsyncGenerator, Callable, Generator, Iterator, Mapping, MutableMapping
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from functools import partial
from http import HTTPStatus
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import IO, TYPE_CHECKING, Any, ClassVar, Literal, ParamSpec, TypeVar, cast
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit

import stamina
from aiohttp import (
    ClientConnectionError,
    ClientConnectorDNSError,
    ClientConnectorError,
    ClientError,
    ClientPayloadError,
    ClientRequest,
    ClientResponse,
    ClientResponseError,
    ClientSSLError,
    ClientTimeout,
    SocketTimeoutError,
    TCPConnector,
    TraceConfig,
    TraceRequestEndParams,
    TraceRequestExceptionParams,
    TraceRequestRedirectParams,
    TraceRequestStartParams,
)
from aiohttp.client_reqrep import ConnectionKey
from filelock import FileLock, Timeout
from fsspec.asyn import sync, sync_wrapper
from fsspec.callbacks import DEFAULT_CALLBACK, Callback
from fsspec.exceptions import FSTimeoutError
from fsspec.implementations import cache_metadata as _fsspec_cache_metadata
from fsspec.implementations.cache_metadata import CacheMetadata
from fsspec.implementations.cached import WholeFileCacheFileSystem
from fsspec.implementations.http import HTTPFileSystem as _HTTPFileSystem
from fsspec.implementations.http import HTTPStreamFile
from fsspec.utils import atomic_write, isfilelike

from wetterdienst.exceptions import (
    ConfigurationError,
    CredentialRejectedError,
    DownloadError,
    MetaFileNotFoundError,
    NoInternetError,
    NotFoundError,
    ProviderRateLimitError,
    RequestError,
    StationListingIncompleteError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.util import cache_eviction, host_rate, single_flight
from wetterdienst.util import host_breaker as host_breaker_module
from wetterdienst.util.cancellation import cancellable
from wetterdienst.util.cancellation import check as check_cancelled
from wetterdienst.util.cancellation import current as current_cancellation
from wetterdienst.util.datetime import parse_http_date
from wetterdienst.util.host_breaker import Kind, host_breaker
from wetterdienst.util.limits import DEFAULT_MAX_DOWNLOAD_BYTES, cache_limit, download_ceiling
from wetterdienst.util.listing_cache import (
    STORE_FILENAME,
    ListingStore,
    is_busy,
    make_private_dir,
    remove_diskcache_leftovers,
)
from wetterdienst.util.provider_hosts import clean_host, hosts_of_provider, provider_of
from wetterdienst.util.response_warnings import SkipCause
from wetterdienst.util.row_claim import done_reading
from wetterdienst.util.sources import carried, note_file, note_unreadable
from wetterdienst.util.sources import current as noting_sources

if TYPE_CHECKING:
    from types import SimpleNamespace

    from aiohttp.connector import Connection
    from aiohttp.tracing import Trace

    from wetterdienst.settings import Settings
    from wetterdienst.util.progress import ProgressBar

log = logging.getLogger(__name__)

_P = ParamSpec("_P")
_E = TypeVar("_E", bound=BaseException)
_C = TypeVar("_C", bound=ClientConnectorError)


def _create_ssl_context(*, use_certifi: bool) -> ssl.SSLContext | None:
    """Create an SSL context optionally using certifi certificates.

    Args:
        use_certifi: If True, use certifi certificate bundle instead of system certificates.

    Returns:
        An SSL context configured with certifi certificates if requested, None otherwise.

    """
    if not use_certifi:
        return None

    import certifi  # noqa: PLC0415

    return ssl.create_default_context(cafile=certifi.where())


@dataclass
class File:
    """File object for the network utilities."""

    url: str
    """The URL of the file."""

    @property
    def filename(self) -> str:
        """The filename of the file."""
        return Path(urlparse(self.url).path).name

    """The filename of the file, if available."""
    content: BytesIO | Exception
    """The content of the file as a BytesIO object."""
    status: int
    """The status code of the file download, if available."""
    from_cache: bool = False
    """Whether the body was served from the on-disk cache rather than fetched.

    A caller that cannot use what it was given needs this to know whether asking again could
    answer differently: a cached body may not be what the server would send now (also where it has just said the file
    is unchanged, GH-5365), while one that has just come off the wire cannot have changed in the meantime (GH-1947).
    """
    last_modified: dt.datetime | None = None
    """When the source last wrote the file, as its `Last-Modified` header says (UTC), `None` where it sent none.

    The header of the response the body in hand came from: for a file served from the cache, the one the cached copy
    came with, kept beside it (`_write_sidecar`). `None` for a copy cached before that was kept, for a header that is
    no date (`parse_http_date`) and for a failed download. Never the time of the request (GH-2567). It is the
    server's date of the file, where `cached_at` is when this library made the copy: two different times.
    """
    cached_at: float | None = None
    """When the copy the body is of was made, as `time.time()` has it, from when its download began, or from when the
    server was last asked and said it has not changed; None where the body
    is not held in the cache (the cache is off, or the download failed). For a provider whose source dates its files, to
    tell which copy a date is of (GH-2567)."""
    refusal: Refusal | None = field(default=None, repr=False)
    """What the provider answered a request it turned down with a 4xx (but a 404): the status, the first characters of
    its body and its wait (`Refusal`), kept from that first answer so that no provider asks again to read why. None for
    a download that did not fail so, and for one that was served from the cache: a refusal is never cached. Not in the
    `repr`, so that a body the provider wrote is no part of a log line."""

    @property
    def retry_after(self) -> int | None:
        """Give the seconds the provider asked the caller to wait (`Retry-After` and the like), None if it asked none.

        Read from the headers of the failed answer, so also for a download whose body could not be read.
        """
        if self.refusal is not None and self.refusal.retry_after is not None:
            return self.refusal.retry_after
        return retry_after_of_failure(self.content) if isinstance(self.content, Exception) else None

    @property
    def is_rate_limited(self) -> bool:
        """Tell whether the download failed because the provider answered 429: it limits how fast this client may ask.

        Read from the status, the refusal and the stored error, never from a message. For a provider that lets a failed
        file go with a warning (`note_skipped_download`): a 429 is not a file to let go, it is a limit that the next
        file meets too, and `raise_if_exception` raises it as the `ProviderRateLimitError` it is, with the wait the
        provider sent.
        """
        if not isinstance(self.content, Exception):
            return False
        refusal_status = self.refusal.status if self.refusal is not None else None
        return HTTPStatus.TOO_MANY_REQUESTS in (self.status, refusal_status) or _is_rate_limited(self.content)

    def raise_if_exception(self) -> None:
        """Raise an exception if the content is not a BytesIO object.

        A failed connection -- no network, a DNS failure, a refusing host -- is raised as the
        `NoInternetError` the download stored, naming the URL, with the connection error underneath
        as its `__cause__`. It is no longer let through silently for the caller to answer with an
        empty frame, which a scheduled job cannot tell from a source with no data (GH-2640).

        Any other failure is a `DownloadError` naming the file, with the stored exception as its
        `__cause__`: a timeout's own message is empty, and a dropped connection's or a cut-short
        body's says nothing of which file it was (GH-2460).
        """
        if isinstance(self.content, NoInternetError):
            raise self.content
        if isinstance(self.content, Exception):
            raise _download_error(self.content, self.url) from self.content

    @property
    def skip_cause(self) -> SkipCause:
        """Give why a provider that lets this failed download go (`note_skipped_download`) lets it go.

        A 404 is a file withdrawn since the listing; a status that is a refusal for good (`refused_for_good`) is a
        refusal, whatever the exception stored; any other failure is told by `skip_cause_of_failure`.
        """
        if self.status == HTTPStatus.NOT_FOUND:
            return SkipCause.WITHDRAWN
        if refused_for_good(self.status):
            return SkipCause.REFUSED
        return skip_cause_of_failure(self.content) if isinstance(self.content, BaseException) else SkipCause.FAILED

    @property
    def is_no_internet_error(self) -> bool:
        """Check if the content is a NoInternetError."""
        return isinstance(self.content, NoInternetError)

    @property
    def nbytes(self) -> int:
        """Return the number of bytes in the file content, `0` when there is no body (a failed download)."""
        if isinstance(self.content, BytesIO):
            # the size is no reading of the body (`_ServedBody`)
            return BytesIO.getbuffer(self.content).nbytes
        return 0

    @property
    def is_empty(self) -> bool:
        """Check if the file has a body of zero bytes.

        A failed download has no body at all, so it is not empty: `content` is the exception and
        this is `False`. A caller that wants "failed or empty" asks for both,
        `isinstance(file.content, Exception) or file.is_empty` (GH-2563).
        """
        return isinstance(self.content, BytesIO) and self.nbytes == 0


def _without_url_secrets(url: str) -> str:
    """Give back a URL as it can be shown: with no query, no fragment and no user information.

    Either can carry a credential -- a pre-signed URL's signature, an API key, `user:password@` --
    and what this names travels to whoever asked, a remote caller of the REST API among them. Cut
    with string operations rather than parsed, so that a malformed URL cannot raise from here.
    """
    base = re.split(r"[?#]", url, maxsplit=1)[0]
    scheme, separator, rest = base.partition("://")
    if not separator:
        return base
    authority, slash, path = rest.partition("/")
    if "@" in authority:
        authority = "***@" + authority.rpartition("@")[2]
    return f"{scheme}://{authority}{slash}{path}"


#: A URL inside a text: up to the next space, quote or closing bracket, without the punctuation that ends a sentence.
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s'\"<>)\]]*[^\s'\"<>)\].,:;]")


def _without_url_secrets_in(text: str) -> str:
    """Give back a text with every URL in it as `_without_url_secrets` shows it, for a message that is logged."""
    return _URL_IN_TEXT.sub(lambda match: _without_url_secrets(match.group()), text)


def _without_query_of_response_error(error: ClientResponseError) -> None:
    """Take the query out of the URLs a `ClientResponseError` renders: those of its request and of its redirects."""
    request_info = error.request_info
    if request_info is not None:
        scrubbed = request_info._replace(
            url=request_info.url.with_query(None).with_fragment(None),
            real_url=request_info.real_url.with_query(None).with_fragment(None),
        )
        if scrubbed != request_info:
            error.request_info = scrubbed
            if error.args and error.args[0] is request_info:
                error.args = (scrubbed, *error.args[1:])
    # the responses of a redirect chain render their url and headers (`Location` among them), query included; dropped
    # as `_without_credentials` does, since the status already says that the request was redirected
    if error.history:
        error.history = ()
        if len(error.args) > 1 and error.args[1]:
            error.args = (error.args[0], (), *error.args[2:])


def _without_url_in_arg(arg: object) -> object:
    """Give back an argument of an error without the query of the URL it is or holds, if it is text or a `yarl.URL`."""
    if isinstance(arg, str):
        return _without_url_secrets_in(arg)
    with_query = getattr(arg, "with_query", None)
    if callable(with_query):
        return with_query(None).with_fragment(None)
    return arg


def _without_url_queries(error: _E) -> _E:
    """Take the query of the URL out of an error, where `str()` and `repr()` render it.

    A pre-signed URL carries its signature in the query, and the error of a download renders the URL it was
    made for: `FileNotFoundError` is the URL itself, and a `ClientResponseError` ends with `url=...`, in its
    request info as well as in the `repr` that stamina logs for a retry (GH-3341). The error is changed in
    place and handed back, as `_without_credentials` does.
    """
    if isinstance(error, ClientResponseError):
        _without_query_of_response_error(error)
        return error
    args = tuple(_without_url_in_arg(arg) for arg in error.args)
    if args != error.args:
        error.args = args
    # the errors that render an attribute instead of their args: an `OSError` its `filename`, aiohttp's invalid-URL
    # errors their `_url`, which is a string or a `yarl.URL`
    filename = getattr(error, "filename", None)
    if isinstance(filename, str):
        setattr(error, "filename", _without_url_secrets_in(filename))  # noqa: B010
    url = getattr(error, "_url", None)
    if isinstance(url, str):
        setattr(error, "_url", _without_url_secrets_in(url))  # noqa: B010
    elif hasattr(url, "with_query"):
        setattr(error, "_url", url.with_query(None).with_fragment(None))  # noqa: B010
    return error


def _download_error(error: Exception, url: str) -> DownloadError:
    """Say which file a download failed for, and why.

    The reason is built here rather than taken from the error, because the error's own message can
    hold the URL as requested, query and all: `FileNotFoundError`'s is the URL, and
    `ClientResponseError`'s ends with it. A response error is told by its status and reason phrase,
    anything else by its own message unless that is empty or holds a URL, and by the name of its
    type then.
    """
    if _is_rate_limited(error):
        return rate_limited(url, retry_after_of_failure(error))
    if isinstance(error, ClientResponseError) and error.status:
        reason = f"{error.status}, message={error.message!r}"
    elif not_asked := _not_asked(error):
        reason = not_asked
    else:
        reason = str(error)
    if not reason or "://" in reason:
        reason = type(error).__name__
    return DownloadError(_without_url_secrets(url), reason)


#: The seconds a 429 is asked to wait where the provider names none: a rate limit is mostly per second or per minute,
#: so a 429 is not known to need an hour
RATE_LIMIT_RETRY_AFTER_SECONDS = 60


def _is_rate_limited(error: BaseException) -> bool:
    """Tell whether a failure is a provider's 429 (Too Many Requests)."""
    return isinstance(error, ClientResponseError) and error.status == HTTPStatus.TOO_MANY_REQUESTS


def retry_after_of_failure(error: BaseException) -> int | None:
    """Read the wait the answer behind a failure asked for from its headers, None for a failure with none."""
    headers = getattr(error, "headers", None)
    return retry_after_of(headers) if isinstance(headers, Mapping) else None


def _wait_text(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 2 * 60 else f"{-(-seconds // 60)} minutes"


def rate_limited(url: str, retry_after: int | None = None) -> ProviderRateLimitError:
    """Say that a provider limits how fast this installation may ask (a 429), whichever provider it is.

    The sentence is true of every provider: it names none, no URL and no key, so the REST API shows it as it is. A
    provider that says what it limits, the quota of an hour or a rate per second, words its own (`edr.rate_limited`).
    `retry_after` is the wait the provider sent, in seconds, where it sent one (`retry_after_of`): the message says it,
    and it is what the error carries; where it sent none the error carries `RATE_LIMIT_RETRY_AFTER_SECONDS`, which the
    message does not claim the provider said.
    """
    asked = f" It asks for a wait of about {_wait_text(retry_after)}." if retry_after else ""
    return ProviderRateLimitError(
        _without_url_secrets(url),
        "The provider answered 429: it limits how fast the key or client of this installation may ask, which is no "
        f"fault of the request. Try again later.{asked}",
        retry_after or RATE_LIMIT_RETRY_AFTER_SECONDS,
    )


def as_outage(error: Exception, url: str) -> Exception:
    """Say what a caller that reads a failed download for itself raises for it, or hand the failure back.

    For a provider that cannot go through `File.raise_if_exception` because a missing file is part
    of its protocol -- a station that does not report a parameter (a 404), a timestamp that is not
    published yet -- and answers an empty result for that, but must not answer one for a source that
    did not answer (GH-2965). The failures that are no answer are the ones `_is_outage` names: a
    timeout, a dropped connection, a body cut short, a 5xx. They come back as the
    `DownloadError` `File.raise_if_exception` would raise, naming the file and with the failure as
    its `__cause__`. A failed connection is the `NoInternetError` it already is.

    A TLS failure -- a certificate that does not verify, a handshake that fails -- is one too, though a
    certificate is not asked again (`_worth_retrying`): the host presented what it could not be trusted with,
    which is no answer to the question, and it is the `DownloadError` that `File.raise_if_exception` raises
    for it (GH-3022). So is a redirect that was not followed (`RedirectRefusedError`, GH-3339) and a body
    refused for its size, its time or an unannounced compression (`DownloadRefusedError`, GH-3340).

    A 429 is one too, the `ProviderRateLimitError` (a `DownloadError`) with the wait the provider sent (`rate_limited`):
    the data of that request was not handed out, which a request let go as "no data" would read as. It is not asked
    for again (`_worth_retrying`).

    Any other failure is returned as it was, for the caller to answer as before: a 404, a 4xx such as
    a refused key -- the source answering -- and what is no download error at all.
    """
    if isinstance(error, NoInternetError):
        return error
    refused = (ClientSSLError, ssl.SSLError, RedirectRefusedError, DownloadRefusedError)
    if _is_outage(error) or isinstance(error, refused) or _is_rate_limited(error):
        failure = _download_error(error, url)
        failure.__cause__ = error
        return failure
    return error


#: The 4xx statuses that are no refusal for good: a file not there yet (404), a request that timed out (408), one
#: that came too early (425) and one over the rate (429). Any other 4xx is the server turning the request down, and
#: it does so again at the next one.
_HEALING_CLIENT_STATUSES = frozenset(
    {HTTPStatus.NOT_FOUND, HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_EARLY, HTTPStatus.TOO_MANY_REQUESTS}
)


def refused_for_good(status: object) -> bool:
    """Tell whether an HTTP status is the server turning the request down for good: a 4xx but 404, 408, 425 and 429.

    A 400 (a query or a parameter the server does not have), a 401 or 403, a 410 and the like stay as they are when
    the request is made again; a missing file, a timeout, a request that came too early and a rate limit may not.
    """
    return (
        isinstance(status, int)
        and HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR
        and status not in _HEALING_CLIENT_STATUSES
    )


def skip_cause_of_failure(error: BaseException) -> SkipCause:
    """Say why a download that failed with `error` is let go: refused (and will be again), or failed (and may not).

    A body refused for its size, its time or an unannounced compression (`DownloadRefusedError`, which is the
    `__cause__` of the `DownloadError` that names the file), a redirect that was not followed
    (`RedirectRefusedError`, as `as_outage` reads it), an answer of the server that turns the request down for
    good (`refused_for_good`: a 400, a 403, a 410, on the error or an `estado` it carries as `status`) and a TLS
    failure that is the same on every attempt (a certificate that does not verify, a protocol or a cipher the two
    cannot agree on) are the same refusal at the next request, until the provider fixes it. Every other failure, a
    reset, a timeout, a 5xx, may be gone the next time (no provider skips a file for a 429, GH-4053). So
    may a handshake the server only fumbled (`_is_transient_tls_failure`: `WRONG_VERSION_NUMBER`,
    `INVALID_SESSION_ID`): the network layer asks again before a file is let go, and one that outlasted the retries is
    a failed download, not a refusal.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        if isinstance(current, (ClientSSLError, ssl.SSLError)):
            return SkipCause.FAILED if _is_transient_tls_failure(current) else SkipCause.REFUSED
        if isinstance(current, (DownloadRefusedError, RedirectRefusedError)) or refused_for_good(
            getattr(current, "status", None)
        ):
            return SkipCause.REFUSED
        seen.add(id(current))
        current = current.__cause__
    return SkipCause.FAILED


#: The statuses with which a provider says that it refuses the credential it was sent.
CREDENTIAL_REJECTED_STATUSES = frozenset({HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})


def credential_rejected(source: str, setting: str, what: str, status: int | None = None) -> CredentialRejectedError:
    """Say that a provider refuses the credential this installation holds for it (GH-3018).

    The message names the setting to change and what it holds, never the credential: whoever runs the
    process reads it as it is, while the REST API and the MCP tools answer with a fixed sentence.

    Args:
        source: How the message calls the provider, such as ``"AEMET"``.
        setting: The name under ``WD_AUTH__`` that holds the credential, such as ``"AEMET"``.
        what: What the setting holds, such as ``"API key"``.
        status: The HTTP status of the refusal, if it came as one.

    """
    rejected = f"rejected the request with HTTP {status}" if status else "rejected the request"
    return CredentialRejectedError(f"{source} {rejected}. Check that WD_AUTH__{setting} contains a valid {what}.")


def raise_if_credential_rejected(file: File, source: str, setting: str, what: str) -> None:
    """Raise `CredentialRejectedError` for a download the provider answered with a 401 or a 403 (GH-3018).

    For a download that is sent the credential, called before `File.raise_if_exception`, which would
    raise the same answer as a `DownloadError`. A download that is not sent one, or whose address is
    pre-signed, says nothing about the credential when it is refused: that stays a download error.
    """
    if isinstance(file.content, Exception) and file.status in CREDENTIAL_REJECTED_STATUSES:
        raise credential_rejected(source, setting, what, file.status)


def _no_internet_error(url: str, error: ClientConnectorError) -> NoInternetError:
    """Say that a connection could not be made to ``url``, with the connection error underneath as its cause.

    What is stored under `__cause__` is the `OSError` aiohttp wraps (a refused connection, a failed
    name lookup), without its traceback or chain: the aiohttp error holds the connection key, which
    renders the password of a proxy named in `HTTPS_PROXY`, and its frames hold the request as
    locals (GH-2602). The URL is shown without its query and user information, which can carry a key.
    """
    cause = error.os_error.with_traceback(None)
    cause.__cause__ = None
    cause.__context__ = None
    failure = NoInternetError(f"No internet connection: could not reach {_without_url_secrets(url)} ({error})")
    failure.__cause__ = cause
    return failure


#: Second-level labels under which a country's registry hands out names directly (`gov.uk`, `data.gouv.fr`,
#: `weather.gc.ca`). Stands in for the public suffix list, which is no dependency: a host under one of them
#: belongs to the label before it, so `a.data.gouv.fr` and `b.data.gouv.fr` are one family and `x.gouv.fr` is not.
_REGISTRY_LABELS = frozenset(
    {"ac", "co", "com", "edu", "gc", "go", "gob", "gouv", "gov", "gv", "ne", "net", "or", "org"}
)


def _is_ip_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


#: Domains whose names belong to many unrelated tenants, among them names that resolve to a private address (a load
#: balancer or an endpoint of a virtual network): a host under one is its own family.
_SHARED_DOMAINS = ("amazonaws.com", "ovh.net")


def _host_family(host: str) -> str:
    """Give the part of a host name that its owner registered: `data.gouv.fr` for `static.data.gouv.fr`.

    An address, a name with a single label (`localhost`, a name on the internal network) and a name under a shared
    domain (`_SHARED_DOMAINS`) is its own family: nothing else is related to it.
    """
    host = clean_host(host)
    labels = host.split(".")
    if _is_ip_address(host) or len(labels) < 2 or host.endswith(tuple(f".{domain}" for domain in _SHARED_DOMAINS)):
        return host
    keep = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _REGISTRY_LABELS else 2
    return ".".join(labels[-keep:])


def _same_family(host: str, other: str) -> bool:
    """Tell whether two hosts are one and the same, or two names under one registered domain."""
    return clean_host(host) == clean_host(other) or _host_family(host) == _host_family(other)


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _in_scope(host: str, start: str | None) -> bool:
    """Tell whether a request that starts at a host may be led to another host (a link or a redirect).

    Where the start is a host of a provider (`PROVIDER_HOSTS`), the hosts of that provider are the bound, and no
    other host is in it, a sibling name under the same domain included. Any other start, a host the library does not
    know (a test server, an address a caller fetches by hand), is held to its registered domain.
    """
    hosts = hosts_of_provider(start)
    if hosts is None:
        return _same_family(host, start or "")
    return clean_host(host) in hosts


def _bound_of(start: str | None) -> str:
    """Name what a request that starts at a host is held to, for a refusal: `the hosts of nws`, `the domain of x.fr`."""
    provider = provider_of(start)
    return f"the domain of {_host_family(start or '')}" if provider is None else f"the hosts of {provider}"


def _link_refused(link: str, why: str) -> DownloadError:
    return DownloadError(_without_url_secrets(link), f"the link was not fetched, as it {why}")


def fetchable_link(link: str, base: str) -> str:
    """Give the address to fetch for a link that an answer of the provider names, or refuse it.

    A provider that follows a link out of its upstream's answer (the next page of a result, the address of the
    data, an asset) fetches whatever the answer says, unless it asks here first. A link is fetched when it names a
    host of the provider that `base`, the address the provider asked, is one of (`PROVIDER_HOSTS`: the API and the
    store its files are served from), on the port of `base` or the default one. A `base` that no provider lists
    allows the registered domain of its host.

    Anything else is refused: another scheme than http(s), user information, another port, an address or a name on
    an internal network where `base` is not one, and every other host. A link to `http` under an `https` base is
    returned as `https`, which is how the upstream's own links are written where it terminates TLS elsewhere.

    Args:
        link: The address the answer names.
        base: The address of the request that the answer came for.

    Returns:
        The address to fetch.

    Raises:
        DownloadError: If the link is refused, naming it without its query and the provider whose hosts it is not
            one of. It is the failure of the file the link stands for, as the provider raises any other, and is
            never retried.

    """
    try:
        parts = urlsplit(link)
        base_parts = urlsplit(base)
        host = clean_host(parts.hostname)
        port = parts.port
    except ValueError:
        raise _link_refused(link, "does not read as an address") from None
    if parts.scheme not in {"http", "https"} or not host:
        raise _link_refused(link, "is no http(s) address")
    if "@" in parts.netloc:
        raise _link_refused(link, "carries user information")
    if not _in_scope(host, base_parts.hostname):
        raise _link_refused(link, f"leads to {host}, which is outside {_bound_of(base_parts.hostname)}")
    scheme = "https" if base_parts.scheme == "https" else parts.scheme
    on_default = port in {None, _DEFAULT_PORTS[scheme]} and base_parts.port in {
        None,
        _DEFAULT_PORTS[base_parts.scheme],
    }
    if not (on_default or port == base_parts.port):
        raise _link_refused(link, "names another port")
    return link if scheme == parts.scheme else urlunsplit(parts._replace(scheme=scheme))


class RemoteFileNotFoundError(FileNotFoundError):
    """The provider answered 404 for a url: the file or the directory is not there, whatever the files held are.

    A `FileNotFoundError` as before, for every caller that catches it. Told apart from the `FileNotFoundError` a reader
    raises for a member that is not in an archive, which says its body is no good, so that a 404 of a listing does not
    count against the file read before it (`_NOT_THE_FILES`, GH-4957).
    """


class RedirectRefusedError(ClientError):
    """A redirect that was not followed, as it left the hosts of the request's provider or stepped down to http."""


class DownloadRefusedError(ClientError):
    """A body that was not taken: too large, too slow to arrive, or compressed while its name says it is not.

    Stored by a download as the failure it met, and raised as a `DownloadError` naming the file when the
    caller asks (`File.raise_if_exception`), with this as its `__cause__`. It is no connection fault, so
    it is not asked for again.
    """


#: The most a single download may be where no setting says (`Settings.max_download_bytes`, GH-4903): the body as the
#: client sees it, after a `Content-Encoding` is undone. What `download_file` holds a body to is
#: `util.limits.download_ceiling`, which reads the setting of its cache directory and the files that are larger than
#: this and no mistake (a month of five-minute RADOLAN grids, 0.65 GB); this is what a read that has no cache directory
#: to ask (a listing's page, the stream of a forecast's KML) is held to.
MAX_DOWNLOAD_BYTES = DEFAULT_MAX_DOWNLOAD_BYTES

#: The longest a single download may take in all, from the request to the last byte. A number given
#: as a client timeout bounds each silence and not the whole (GH-2258), so a server that sends a byte
#: every few seconds would otherwise keep a download, and the slot of a REST request that waits for
#: it, for as long as it likes. An hour moves the largest file above at about 0.2 MB/s.
MAX_DOWNLOAD_SECONDS = 3600

_READ_CHUNK = 1024 * 1024


def _megabytes(size: float) -> str:
    return f"{size / 1024**2:,.4g} MB"


def _too_large(limit: int) -> DownloadRefusedError:
    return DownloadRefusedError(f"the file is larger than the {_megabytes(limit)} a download is held to")


@contextlib.asynccontextmanager
async def _within_time(seconds: float) -> AsyncGenerator[None]:
    """Hold what runs inside to ``seconds`` in all, and say that it was this and not a timeout of the client."""
    scope = asyncio.timeout(seconds)
    try:
        async with scope:
            yield
    except TimeoutError:
        # the timeouts of the client (a silence on the socket) are `TimeoutError`s too, and are not this
        if not scope.expired():
            raise
        msg = f"the file took longer than the {seconds:,.0f} seconds a download is held to"
        raise DownloadRefusedError(msg) from None


async def _read_capped(response: ClientResponse, max_bytes: int, in_use: Path | None = None) -> bytes:
    """Read the body of a response, refusing it past ``max_bytes``: at once if it says so, as it arrives if not.

    The copy that is being replaced (`in_use`) is kept noted as used while the body arrives.
    """
    if response.content_length is not None and response.content_length > max_bytes:
        raise _too_large(max_bytes)
    chunks = []
    received = 0
    while chunk := await response.content.read(_READ_CHUNK):
        received += len(chunk)
        if received > max_bytes:
            raise _too_large(max_bytes)
        chunks.append(chunk)
        _note_body()
        if in_use is not None:
            _note_use(in_use)
    return b"".join(chunks)


class _CappedResponse(ClientResponse):
    """A response whose body is read up to `MAX_DOWNLOAD_BYTES` and no further, whoever reads it (GH-4903).

    `download_file` holds a body to the ceiling of its setting (`_cat_file`, `_get_file`), but fsspec reads the page of
    a directory (`_ls_real`), and a post reads its answer, with `response.read()`, which takes whatever the server
    sends after a `Content-Encoding` is undone: a page of 400 MB that is 400 kB on the wire was all in memory, and
    three times over once it was text. Every session of the filesystem makes its responses of this class
    (`response_class`), so that no reader of this module has to remember to count. A body that is past it is a
    `DownloadRefusedError`, which is raised as a failed listing or download is.
    """

    #: the host of this response as the breaker knows it, for a body that is read after the request (GH-4902)
    answering: tuple[str, int | None, str | None] | None = None

    async def read(self) -> bytes:
        """Read the body, refusing it past the ceiling: at once where it says it is larger, as it arrives if not."""
        if self._body is None:
            try:
                self._body = await _read_capped(self, MAX_DOWNLOAD_BYTES)
            except BaseException:
                self.close()
                raise
        return await super().read()


class _CappedWriter:
    """A file that refuses what is written past ``max_bytes``, for fsspec to stream a body into."""

    def __init__(self, target: IO[bytes], max_bytes: int) -> None:
        self._target = target
        self._max_bytes = max_bytes
        self._written = 0

    def write(self, data: bytes) -> int:
        self._written += len(data)
        if self._written > self._max_bytes:
            raise _too_large(self._max_bytes)
        _note_body()
        return self._target.write(data)

    def __getattr__(self, name: str) -> object:
        # `read`, `close` and `tell` are what makes fsspec take this for a file
        return getattr(self._target, name)


class _SizeGuard(Callback):
    """A progress callback that refuses a body that says in its headers that it is larger than ``max_bytes``.

    It counts the body on a live bar as well, where the download is given one, and keeps the copy that is being
    replaced (`in_use`) noted as used while the body arrives.
    """

    def __init__(
        self,
        max_bytes: int,
        progress: ProgressBar | None = None,
        in_use: Path | None = None,
        seen: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__()
        self._seen = {} if seen is None else seen
        self._max_bytes = max_bytes
        self._progress = progress
        self._in_use = in_use

    def set_size(self, size: int | None) -> None:
        # a `304` says the length of the file it does not send: nothing to refuse, and nothing to count
        if self._seen.get(_STATUS) == HTTPStatus.NOT_MODIFIED:
            return
        if size is not None and size > self._max_bytes:
            raise _too_large(self._max_bytes)
        super().set_size(size)
        if self._progress is not None:
            self._progress.set_total(size)

    def relative_update(self, inc: int = 1) -> None:
        super().relative_update(inc)
        if self._progress is not None:
            self._progress.update(inc)
        if self._in_use is not None:
            _note_use(self._in_use)


#: What a body starts with when polars decompresses it on its own, whatever the file is called: gzip, zstd and
#: the four zlib headers.
_SELF_UNPACKING_MAGIC = (b"\x1f\x8b", b"\x28\xb5\x2f\xfd", b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda")
_ANNOUNCED_COMPRESSION = (".gz", ".tgz", ".z", ".zz", ".zst")


def _refuse_unannounced_compression(url: str, payload: bytes) -> None:
    """Refuse a body that is compressed while the name of the file does not say so.

    ``polars.read_csv`` unpacks a gzip, zlib or zstd body by itself, without a ceiling, so a file
    that is read as a table and arrives compressed would be inflated by whatever reads it. The
    providers that serve compressed files say so in their names and unpack them through
    `wetterdienst.util.archive`, which bounds what comes out.
    """
    if payload.startswith(_SELF_UNPACKING_MAGIC) and not urlparse(url).path.lower().endswith(_ANNOUNCED_COMPRESSION):
        msg = "the file is compressed, which a file of its name is not"
        raise DownloadRefusedError(msg)


#: What is forwarded to the host a redirect leads to, besides what `_CREDENTIAL_HEADERS` names: aiohttp itself drops
#: only `Authorization`, `Cookie` and `Proxy-Authorization`, and so sends a key in a header of any other name (AEMET's
#: `api_key`) to the next host.
_REDIRECT_DROPPED_HEADERS = frozenset({"cookie"})


#: The hosts at which a provider's platform says that it is down for maintenance, each with the service it
#: stands for. data.gouv.fr answers every request of a maintenance window, the API and the static host
#: included, with a redirect to `http://sorry.data.gouv.fr`, which answers one to https and then a 503 (GH-3400).
#: Not a host of any provider, so the check is made before the bound of the request.
_MAINTENANCE_HOSTS = {"sorry.data.gouv.fr": "data.gouv.fr"}


class UpstreamMaintenanceError(RedirectRefusedError):
    """A redirect to the page that a provider's platform shows while it is down for maintenance.

    A `DownloadError` raised from it is an outage of the provider and no fault of the request: a REST
    answer maps it as any failed download, and the test suite skips on it (`skip_if_upstream_unavailable`).
    """


def _check_redirect(response: ClientResponse, headers: MutableMapping[str, str], first_url: str) -> None:
    """Refuse a redirect that leaves the hosts of the first request's provider or steps down to http.

    Called for each redirect, with the headers aiohttp is about to send next. Where the origin changes (host, port
    or scheme), no credential header goes with it, whatever its name (`_CREDENTIAL_HEADERS`). The hosts of the provider
    that the first request's host is one of (`PROVIDER_HOSTS`) are the bound, those of its registered domain where no
    provider lists the host (`_in_scope`): a redirect that ends elsewhere is refused, so an upstream cannot lead the
    client to a host of its choosing (an internal one among them). A step from https to http is refused for every
    session, as it would send the request in clear. A refused hop is named by its host, never by its query.

    A redirect to the maintenance page of a platform (`_MAINTENANCE_HOSTS`) from a request that started at a host of
    that platform is no hop to refuse but an outage, and is told before the bound and the scheme are, so that it is
    reported as one whichever way it is asked. From a request that started anywhere else it is a redirect like any
    other: an upstream that sends a client there is not the platform being down.
    """
    location = response.headers.get("Location") or response.headers.get("URI")
    if not location:
        return
    current = str(response.url)
    try:
        target = urlsplit(urljoin(current, location))
        here = urlsplit(current)
        target_host = target.hostname
        target_port = target.port
    except ValueError:
        return  # aiohttp refuses what is no address
    if target.scheme not in {"http", "https"} or not target_host:
        return  # aiohttp refuses what is no http(s) address
    start = urlsplit(first_url).hostname
    maintained = _MAINTENANCE_HOSTS.get(clean_host(target_host))
    if maintained and _host_family(start or "") == _host_family(maintained):
        msg = f"{maintained} is in maintenance (the request was redirected to {clean_host(target_host)})"
        raise UpstreamMaintenanceError(msg)
    if not _in_scope(target_host, start):
        msg = f"a redirect to another host ({clean_host(target_host)}) outside {_bound_of(start)} was not followed"
        raise RedirectRefusedError(msg)
    if here.scheme == "https" and target.scheme == "http":
        msg = f"a redirect from https to http ({clean_host(target_host)}) was not followed"
        raise RedirectRefusedError(msg)
    origin = (target.scheme, clean_host(target_host), target_port or _DEFAULT_PORTS[target.scheme])
    if origin != (here.scheme, clean_host(here.hostname), here.port or _DEFAULT_PORTS[here.scheme]):
        for name in [name for name in headers if str(name).lower() in _CREDENTIAL_HEADERS | _REDIRECT_DROPPED_HEADERS]:
            if name in headers:  # a header that is there twice goes with its first removal
                del headers[name]


#: The key of the `Last-Modified` header in the dict a request is given to say what it saw (`trace_request_ctx`)
_LAST_MODIFIED = "last-modified"
_DATE = "date"
_ETAG = "etag"
_STATUS = "status"
_URL = "url"

#: What a conditional request is made with (`_Validators.headers`)
_IF_NONE_MATCH = "If-None-Match"
_IF_MODIFIED_SINCE = "If-Modified-Since"

#: How long after its body arrived a copy is still asked about with its validators, or two of its ttls where that is
#: longer. After that it is downloaded in full, which bounds how long a server that answers `304` wrongly (or gives two
#: states of a file one validator) can keep an old copy in use
_REVALIDATE_SECONDS = 24 * 3600.0

#: How long before the answer a `Last-Modified` has to lie to be asked back: a file written twice within its second
#: has one date for both states (RFC 9110 8.8.2.2)
_STRONG_DATE = dt.timedelta(seconds=60)


def _answer_of(seen: Mapping[str, str | None], *, not_modified: bool = False) -> _Got:
    """Read what a response says of the file it answered for."""
    return _Got(
        validators=_validators_of(seen),
        origin=_origin_of(seen.get(_URL) or ""),
        last_modified=_last_modified_of(dict(seen)),
        not_modified=not_modified,
    )


def _origin_of(url: str) -> str:
    """Name the address a body came from, without its query (which may sign it) and as a hash."""
    parts = urlsplit(url)
    return hashlib.sha256(f"{parts.scheme}://{parts.netloc}{parts.path}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class _Validators:
    """What a server gave with a body to ask later whether the file has changed (GH-5365)."""

    etag: str | None
    modified: str | None
    """The `Last-Modified` as the server wrote it, None where it is not one to ask back."""
    origin: str
    """The address that gave the body, after any redirect (`_origin_of`)."""

    @property
    def headers(self) -> dict[str, str]:
        pairs = ((_IF_NONE_MATCH, self.etag), (_IF_MODIFIED_SINCE, self.modified))
        return {name: value for name, value in pairs if value is not None}


def _validators_of(seen: Mapping[str, str | None]) -> _Validators | None:
    """Read the validators of a response, None where it gave none to ask with."""
    etag, modified = seen.get(_ETAG), seen.get(_LAST_MODIFIED)
    if etag is not None and not (etag and etag.isprintable()):
        # aiohttp takes a control character from a server and refuses to send one back
        etag = None
    written = _last_modified_of(dict(seen))
    answered = parse_http_date(seen.get(_DATE))
    if written is None or answered is None or answered - written < _STRONG_DATE:
        modified = None
    if etag is None and modified is None:
        return None
    return _Validators(etag=etag, modified=modified, origin=_origin_of(seen.get(_URL) or ""))


@dataclass(frozen=True)
class _Got:
    """What `HTTPFileSystem._get_file` met: a body with its validators, or a `304` with no body."""

    validators: _Validators | None
    origin: str
    """The address that answered, after any redirect (`_origin_of`)."""
    last_modified: dt.datetime | None
    not_modified: bool = False


#: How many dates a filesystem keeps at most: `download_file` takes its own at once, so what stays are those of the
#: files another reader opened (the KML of a forecast) and nobody takes
_MAX_REMEMBERED_DATES = 256


def _remember_last_modified(registry: dict[str, dt.datetime | None], url: str, value: dt.datetime | None) -> None:
    """Note the date of a file just read, for `download_file` to take, without growing for readers that do not."""
    if len(registry) >= _MAX_REMEMBERED_DATES:
        registry.clear()
    registry[url] = value


def _last_modified_of(seen: dict[str, str | None]) -> dt.datetime | None:
    """Read the date a response says its file was written, `None` where it says none that can be taken.

    A server that sends the time it makes its answer as the `Last-Modified` of it (SMHI and FMI do) says when it was
    asked, not when the file was written, and a cache may hand such a date out after the `Date` it was made at. A
    `Last-Modified` that is the `Date` of the same response or later is no file's: a server that has no time for a file
    that is not there yet sends its own (RFC 9110 8.8.2.1), as FMI does, with the two equal to the second. A file
    written in the very second it is asked for is lost with them, which costs a date and misleads nobody.
    """
    written = parse_http_date(seen.get(_LAST_MODIFIED))
    answered = parse_http_date(seen.get(_DATE))
    if written is not None and answered is not None and written >= answered:
        return None
    return written


def _redirect_guard() -> TraceConfig:
    """Build the trace of a session that applies `_check_redirect` to every redirect it follows.

    It also hands the `Last-Modified` of the response that ends a request to the caller that passed a dict as
    `trace_request_ctx`, which is how a download learns the date of the file it fetched with no request of its own.
    It also tells the host breaker of each response header, and of a request that got none.
    """
    trace = TraceConfig()

    async def remember_first_url(_session: object, context: SimpleNamespace, params: TraceRequestStartParams) -> None:
        context.first_url = str(params.url)

    async def check_redirect(_session: object, context: SimpleNamespace, params: TraceRequestRedirectParams) -> None:
        # a redirect is an answer too, and is noted here so that a refused one is noted as well
        _note_answer()
        _check_redirect(params.response, params.headers, context.first_url)
        # the date is of the file at the address asked, and another file may be older than it: not sent on. An `ETag`
        # is, and a `304` for it counts only from the address the copy came from (`_renew`)
        params.headers.pop(_IF_MODIFIED_SINCE, None)

    async def note_last_modified(_session: object, context: SimpleNamespace, params: TraceRequestEndParams) -> None:
        # the response that ends the request, after any redirects: handed to whoever asked, if it asked
        seen = getattr(context, "trace_request_ctx", None)
        if isinstance(seen, dict):
            seen[_LAST_MODIFIED] = params.response.headers.get("Last-Modified")
            seen[_DATE] = params.response.headers.get("Date")
            seen[_ETAG] = params.response.headers.get("ETag")
            seen[_STATUS] = params.response.status
            seen[_URL] = str(params.response.url)

    async def note_connecting(_session: object, _context: SimpleNamespace, _params: object) -> None:
        _connecting_since.set(time.monotonic())

    async def note_answered(_session: object, _context: SimpleNamespace, _params: object) -> None:
        _note_answer()

    async def note_unanswered(_session: object, _context: SimpleNamespace, params: TraceRequestExceptionParams) -> None:
        _note_no_answer(params.exception)

    trace.on_connection_create_start.append(note_connecting)
    trace.on_request_start.append(remember_first_url)
    # a redirect is an answer too, told before it is checked
    trace.on_request_redirect.append(check_redirect)
    trace.on_request_end.append(note_answered)
    trace.on_request_exception.append(note_unanswered)
    trace.on_request_end.append(note_last_modified)
    trace.on_request_end.append(_note_refusal)
    return trace


async def _note_refusal(_session: object, _context: SimpleNamespace, params: TraceRequestEndParams) -> None:
    """Keep what a provider answers a request it turns down with a 4xx (not a 404) on the response, first time.

    A download that fails stores the status and the reason phrase and not the body, and a provider that says why in
    the body ("Quota exceeded", "the estimated number of observations exceeds the maximum") or when to come back in a
    header (`Retry-After`) cannot be told by the status alone. Reading it here, as the answer arrives, is what saves
    asking a second time. The body is held to the limits of a download (`_REFUSAL_MAX_BYTES` and
    `_REFUSAL_MAX_SECONDS`; one that is longer, slower or unreadable is kept as an empty one) and is kept whole, for
    a provider to match what it says in it wherever it says it (Frost's reason follows a long `currentLink`);
    nothing of it is logged or rendered (`Refusal.excerpt` is the part that may be shown). Nothing is raised: a refusal
    that cannot be read is still one.
    """
    response = params.response
    if not (HTTPStatus.BAD_REQUEST <= response.status < HTTPStatus.INTERNAL_SERVER_ERROR) or (
        response.status == HTTPStatus.NOT_FOUND
    ):
        return
    body = b""
    with contextlib.suppress(Exception):
        async with _within_time(_REFUSAL_MAX_SECONDS):
            body = await _read_capped(response, _REFUSAL_MAX_BYTES)
    setattr(
        response,
        _REFUSAL_ATTRIBUTE,
        Refusal(
            response.status,
            body.decode("utf-8", errors="replace"),
            retry_after_of(response.headers),
        ),
    )


def _raise_for_status(response: ClientResponse) -> None:
    """Raise the `ClientResponseError` of a 4xx or 5xx response, with the refusal read from it (`_note_refusal`)."""
    try:
        response.raise_for_status()
    except ClientResponseError as error:
        refusal = getattr(response, _REFUSAL_ATTRIBUTE, None)
        if refusal is not None:
            setattr(error, _REFUSAL_ATTRIBUTE, refusal)
        raise


def _refusal_of(error: BaseException) -> Refusal | None:
    """Give the refusal read from the answer a failure was raised for, None where there is none."""
    refusal = getattr(error, _REFUSAL_ATTRIBUTE, None)
    return refusal if isinstance(refusal, Refusal) else None


#: The directories that could not be used as a cache, each with the temporary one standing in for it.
#: Process-wide and held under a lock: a `FileDirCache` is built per listing and a caching filesystem
#: per thread, and neither may make a directory of its own or warn again for the same fault.
_cache_dir_fallbacks: dict[Path, Path] = {}
_cache_dir_fallback_lock = threading.Lock()

#: What failing to open or create a cache directory raises: `PermissionError` and the other
#: `OSError`s from the file system, and the `sqlite3.OperationalError` the listings store raises on
#: opening a database it cannot write ("attempt to write a readonly database").
_CACHE_DIR_ERRORS = (OSError, sqlite3.OperationalError)

#: The error numbers of a volume that has no room: no space, over the quota, over the size limit of the process. Not
#: read-only or not permitted, which a cache directory is replaced for (`_fallback_cache_dir`)
_VOLUME_FULL_ERRNOS = frozenset(
    code for code in (errno.ENOSPC, getattr(errno, "EDQUOT", None), errno.EFBIG) if code is not None
)


def _volume_is_full(error: BaseException) -> bool:
    """Whether a failure of the cache directory is the volume having no room (GH-4904), and no other fault of it."""
    if isinstance(error, sqlite3.OperationalError):
        # `sqlite3` says it by words: SQLITE_FULL. SQLITE_IOERR ("disk I/O error") and SQLITE_CANTOPEN ("unable to
        # open") are said of a full volume and of other faults, which `_is_no_room` tells by a write
        return "disk is full" in str(error)
    return isinstance(error, OSError) and error.errno in _VOLUME_FULL_ERRNOS and _cache_write_failed(error)


#: What the write that tells a volume with no room from another fault is: the `-shm` file of a database alone is 32 KiB
_PROBE_BYTES = 64 * 1024


def _is_no_room(error: BaseException, directory: Path) -> bool:
    """Whether the failure to open something in `directory` is the volume having no room (GH-4904).

    `_volume_is_full` for what says so, and for a database that cannot be opened or read (`unable to open database
    file`, `disk I/O error`: SQLite says them of a volume with a few kilobytes left and of a share where its shared
    memory does not work) a write beside it that the volume refuses. The write is of `_PROBE_BYTES`, as SQLite fails
    to open at a few blocks left, which a byte would fit in.
    """
    if _volume_is_full(error):
        return True
    if not (
        isinstance(error, sqlite3.OperationalError) and ("unable to open" in str(error) or "disk I/O" in str(error))
    ):
        return False
    try:
        with tempfile.TemporaryFile(dir=directory) as probe:
            probe.write(b"0" * _PROBE_BYTES)
            probe.flush()
            os.fsync(probe.fileno())
    except OSError as probe_error:
        return probe_error.errno in _VOLUME_FULL_ERRNOS
    return False


def _effective_cache_dir(cache_dir: Path) -> Path:
    """Return the directory a cache is kept in: `cache_dir`, or its stand-in once it failed.

    A directory that failed is not tried again for the rest of the process.
    """
    with _cache_dir_fallback_lock:
        return _cache_dir_fallbacks.get(Path(cache_dir), Path(cache_dir))


def _fallback_cache_dir(cache_dir: Path, error: BaseException) -> Path:
    """Return the temporary directory that stands in for `cache_dir`, which `error` says is unusable.

    One per process and unusable directory, however many caches are built, and the one warning
    names the directory, the reason and what to do about it. Removed when the process that made it
    exits; a forked child leaves it alone. The request goes on; the cache is just not kept across
    runs.

    Raises:
        BaseException: `error` itself, re-raised if there is no temporary directory to make either.

    """
    from wetterdienst.settings import _remove_unless_forked  # noqa: PLC0415

    cache_dir = Path(cache_dir)
    with _cache_dir_fallback_lock:
        fallback = _cache_dir_fallbacks.get(cache_dir)
        if fallback is None:
            try:
                fallback = Path(tempfile.mkdtemp(prefix="wetterdienst-cache-"))
            except OSError:
                raise error from None
            atexit.register(_remove_unless_forked, fallback, os.getpid())
            _cache_dir_fallbacks[cache_dir] = fallback
            log.warning(
                f"the cache directory {cache_dir} cannot be used ({type(error).__name__}: {error}), "
                f"so this process caches in {fallback} instead, which is removed when it exits. "
                f"Make {cache_dir} writable for the user running wetterdienst (in the Docker image "
                "that is uid 10001: `chown -R 10001:10001` on the volume, or remove the volume), "
                "or set WD_CACHE_DIR to a writable directory, or WD_CACHE_DISABLE=true"
            )
        return fallback


# Directory names the listings cache used to create under the cache dir but never writes to any
# more. ``False`` came from ``CacheExpiry.INFINITE`` and from a disabled cache, ``0.0`` from the
# download-side filesystem registration, ``0.01`` from ``CacheExpiry.NO_CACHE``. In every one of
# those cases ``use_listings_cache`` was False, so the directory was created and then never written
# to. They are removed on the next run once nothing is left in them.
_LEGACY_LISTINGS_CACHE_DIR_NAMES = frozenset({"False", "0.0", "0.01"})
#: The name of a TTL's directory under the cache root, as ``FileDirCache`` has made it since the TTL
#: became a float: ``infinite``, ``False``, or ``str(float)`` (``300.0``, ``1e-05``). Not a bare integer,
#: which another application's directory can be called.
_LISTINGS_CACHE_DIR = re.compile(r"^(?:infinite|False|\d+\.\d+(?:e[+-]?\d+)?|\d+e[+-]?\d+)$")
_legacy_cleanup_lock = threading.Lock()
_legacy_cleanup_done: set[Path] = set()


def _remove_legacy_listings_cache_dirs(cache_root: Path, keep: str) -> None:
    """Remove what earlier versions left in the listings cache root, which this version never reads.

    * The files of ``diskcache`` (``cache.db`` and the ``.val`` files beside it, GH-3326), in every
      TTL's directory: the listings are now kept in a file of another name and format, and the
      old ones were pickles that are never opened again. Removed only once nothing has written to
      them for an hour, since an older wetterdienst may run beside this one on the same directory.
    * The empty directories ``False``, ``0.0`` and ``0.01`` that earlier versions made and never wrote to.

    Runs once per cache root per process, and is best-effort throughout: a cache directory that
    cannot be tidied is not a reason to fail the request that happened to trigger the sweep.

    Args:
        cache_root: Directory the per-TTL listings cache folders live in.
        keep: Name of the folder the caller is about to use, never removed.

    """
    with _legacy_cleanup_lock:
        if cache_root in _legacy_cleanup_done:
            return
        _legacy_cleanup_done.add(cache_root)

    try:
        directories = [d for d in cache_root.iterdir() if _LISTINGS_CACHE_DIR.match(d.name) and d.is_dir()]
    except OSError:
        return
    for directory in directories:
        if remove_diskcache_leftovers(directory, idle_for=_SUPERSEDED_GRACE_SECONDS):
            log.info(f"Removed the files of diskcache from the listings cache folder {directory}")
        if directory.name in _LEGACY_LISTINGS_CACHE_DIR_NAMES - {keep}:
            # not recursive: a folder that holds anything else is left alone
            with contextlib.suppress(OSError):
                directory.rmdir()


def _rebuild_file_dir_cache(
    listings_expiry_time: float | None,
    use_listings_cache: bool,  # noqa: FBT001
    listings_cache_location: Path | None,
) -> FileDirCache:
    """Rebuild a FileDirCache from its pickled state.

    ``FileDirCache.__init__`` takes keyword-only arguments, so unpickling needs this
    positional shim.
    """
    return FileDirCache(
        listings_expiry_time,
        use_listings_cache=use_listings_cache,
        listings_cache_location=listings_cache_location,
    )


class FileDirCache(MutableMapping):
    """File-based cache of directory listings for FSSPEC.

    The listings are kept as JSON in an SQLite file (`util/listing_cache.py`), one directory per
    TTL below the cache root. Safe for several threads and processes on one directory.
    """

    def __init__(
        self,
        listings_expiry_time: float | None,
        *,
        use_listings_cache: bool,
        listings_cache_location: Path | None = None,
    ) -> None:
        """Initialize the FileDirCache.

        Args:
            listings_expiry_time: Time in seconds that a listing is considered valid. A falsy
                value (as carried by ``CacheExpiry.INFINITE``, which is ``False``) means the
                listing never expires.
            use_listings_cache: If False, this cache never returns items, but always reports KeyError.
            listings_cache_location: Directory path at which the listings cache file is stored.

        """
        # ``CacheExpiry.INFINITE`` reaches us as ``False``. Map it to ``None``, the "no expiry"
        # sentinel of the store -- ``now + False == now`` made every entry born expired once, so
        # the listings cache silently never hit. Only False/None mean "never expire": a numeric 0
        # has to keep meaning "expire immediately", since silently upgrading it to "cache forever
        # on disk" fails open.
        if listings_expiry_time is None or listings_expiry_time is False:
            self.listings_expiry_time = None
        else:
            self.listings_expiry_time = float(listings_expiry_time)
        self.use_listings_cache = use_listings_cache
        self._listings_cache_location = listings_cache_location
        self._retry_open_at: float | None = None

        if not use_listings_cache:
            # Nothing will ever be stored, so don't create a cache directory for it.
            self.cache_location = None
            self._store = None
            self._cache_root = None
            return

        from wetterdienst.settings import default_cache_dir  # noqa: PLC0415

        subdir = "infinite" if self.listings_expiry_time is None else str(self.listings_expiry_time)
        if listings_cache_location:
            cache_root = Path(listings_cache_location)
        else:
            cache_root = default_cache_dir(appname="wetterdienst-fsspec")

        self._cache_root = cache_root
        self._subdir = subdir
        self.cache_location = None
        self._store = None
        self._open_the_store()

    def _open_store_in(self, root: Path) -> None:
        """Open the database in the directory of this expiry below `root`.

        One that was found locked (GH-4986) is waited for `_LOCKED_RETRY_TIMEOUT` only. So is one of another expiry
        below a `root` where no store has opened yet, whose file system may be one that cannot lock: a lock that stays
        holds a request for the busy timeout once in the process, and not each minute or for each expiry.
        """
        location = root / self._subdir
        _remove_legacy_listings_cache_dirs(location.parent, keep=location.name)
        locked_here = location in _listing_stores_locked or (
            root not in _listing_roots_opened and any(other.parent == root for other in list(_listing_stores_locked))
        )
        # a store that stays locked is opened again every minute, which is not news each time
        log.log(logging.DEBUG if locked_here else logging.INFO, f"Creating dircache folder at {location}")
        make_private_dir(location)
        short = {"open_timeout": _LOCKED_RETRY_TIMEOUT} if locked_here else {}
        try:
            self._store = ListingStore(location / STORE_FILENAME, **short)
        except sqlite3.OperationalError as error:
            if is_busy(error):
                _note_listings_locked(location)
            raise
        _listing_stores_locked.pop(location, None)
        _listing_stores_tried_early.pop(location, None)
        _listing_roots_opened.add(root)
        self.cache_location = location

    def _open_the_store(self, *, retry: bool = False) -> None:
        """Open the database: where the cache is, in a stand-in where that is unusable, in none where it is full.

        A volume that has no room is not a directory that cannot be used (GH-4904): the process does not move to a
        temporary directory for good, which would hide the full disk from the pass that the limit makes. The files the
        limit lets go are removed first and the open asked again; where it still fails there are no listings, which
        every request does without, and the open is tried again after `_CACHE_UNWRITABLE_SECONDS` (`_the_store`).

        A store that another connection holds locked for longer than the busy timeout is no directory that cannot be
        used either (GH-4986): there are no listings for `_CACHE_UNWRITABLE_SECONDS`, in which no `FileDirCache` of the
        process asks for it, and the file cache stays where it is. On a file system where locking never works, that is
        for good.

        A retry is made on the thread of the event loop of fsspec, where every download of the process waits: it makes
        one open and no pass, and what it meets is raised for `_the_store` to ask again a minute later, with no
        stand-in directory (the first open has had the choice of one).
        """
        root = self._cache_root
        if root is None:
            return
        self._retry_open_at = None
        locked_until = _listing_stores_locked.get(_effective_cache_dir(root) / self._subdir, 0.0)
        if not retry and time.monotonic() < locked_until:
            self._retry_open_at = locked_until
            return
        try:
            self._open_store_in(_effective_cache_dir(root))
        except _CACHE_DIR_ERRORS as error:
            if retry:
                raise
            if is_busy(error):
                self._retry_open_at = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
                _note_listing_not_stored(root, error)
                return
            if not _is_no_room(error, _effective_cache_dir(root)):
                self._open_store_in(_fallback_cache_dir(root, error))
                return
            if limit := cache_limit(root):
                _ask_for_a_pass(_effective_cache_dir(root) / "fsspec", limit)
            try:
                self._open_store_in(_effective_cache_dir(root))
            except _CACHE_DIR_ERRORS as again:
                # no room, or a fault of the moment (a lock that stays, room that came and went between the two
                # opens): no listings for a minute, and no request that fails for it
                self._store = None
                self.cache_location = None
                self._retry_open_at = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
                _note_listing_not_stored(root, again)

    def _the_store(self, *, early: bool = False) -> ListingStore | None:
        """Give the database, opened again where it was dropped and the time to ask again is over.

        One that another `FileDirCache` found locked since (GH-4986) is left alone for as long as that one says, but
        for an `early` try.
        """
        if self._store is None and self._retry_open_at is not None and time.monotonic() >= self._retry_open_at:
            if not early and self._cache_root is not None:
                locked_until = _listing_stores_locked.get(_effective_cache_dir(self._cache_root) / self._subdir, 0.0)
                if time.monotonic() < locked_until:
                    self._retry_open_at = locked_until
                    return None
            try:
                self._open_the_store(retry=True)
            except _CACHE_DIR_ERRORS as error:
                # still no room, a lock that stays: asked again in a minute
                self._retry_open_at = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
                _note_listing_not_stored(self._cache_root, error)
        return self._store

    def _drop_the_store(self, store: ListingStore, error: Exception) -> None:
        """Go without the store for `_CACHE_UNWRITABLE_SECONDS`: one that failed once is not asked at each directory.

        A database that stays locked fails after the busy timeout of SQLite (60 s), and the walk of a tree asks for
        the listing of each directory, on the thread of the event loop of fsspec, where every download waits.
        """
        _note_listing_not_stored(self._cache_root, error)
        if is_busy(error) and self.cache_location is not None:
            # met while the store was open: the same lock, and the same short wait when it is opened again
            _note_listings_locked(self.cache_location)
        if self._store is store:
            self._store = None
            self._retry_open_at = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
        with contextlib.suppress(Exception):
            store.close()

    def __getitem__(self, item: str) -> list[dict]:
        """Draw item from cache."""
        value = self.get(item)
        if value is None:
            raise KeyError(item)
        return value

    def get(self, key: object, default: list[dict] | None = None) -> list[dict] | None:
        """Return the listing stored under key, or default if there is none or it has expired."""
        # ``self._store is None`` is the "caching disabled" case, and the one of no room, asked again in a minute
        store = self._the_store()
        if store is None:
            return default
        try:
            value = store.get(key)
        except _CACHE_DIR_ERRORS as error:
            # a database that cannot be opened or read is a listing that is not held, and the request asks the server
            # (GH-4904): the write has always been best effort, and a read that fails has the same answer
            self._drop_the_store(store, error)
            return default
        # an empty listing is no answer to keep (see `__setitem__`): one that an older version stored is a miss too
        return value or default

    def _the_store_to_forget_from(self) -> ListingStore | None:
        """Give the database, opened before the minute is over where it was dropped: what is forgotten is not to wait.

        A store that is locked (GH-4986) is tried early once a minute, not once for each listing that is forgotten.
        """
        if self._store is None and self._retry_open_at is not None and self._cache_root is not None:
            location = _effective_cache_dir(self._cache_root) / self._subdir
            now = time.monotonic()
            if now >= _listing_stores_tried_early.get(location, 0.0):
                self._retry_open_at = 0.0
                store = self._the_store(early=True)
                if store is None and location in _listing_stores_locked:
                    _listing_stores_tried_early[location] = now + _CACHE_UNWRITABLE_SECONDS
                return store
        return self._the_store()

    def clear(self) -> None:
        """Clear cache. Best effort, as `get` is: a store that cannot be cleared is left alone for a minute."""
        store = self._the_store_to_forget_from()
        if store is None:
            return
        try:
            store.clear()
        except _CACHE_DIR_ERRORS as error:
            self._drop_the_store(store, error)

    def __len__(self) -> int:
        """Return number of items in cache, 0 where the store cannot be read."""
        store = self._store
        if store is None:
            return 0
        try:
            return store.count()
        except _CACHE_DIR_ERRORS as error:
            self._drop_the_store(store, error)
            return 0

    def __contains__(self, item: object) -> bool:
        """Check if item is in cache and not expired."""
        # through `get`, which reads the listing: one an older version stored empty is a miss, and fsspec's `_ls`
        # indexes the cache after asking `in` (`ListingStore.contains` does not decode, so knows no empty one)
        return self.get(item) is not None

    def __setitem__(self, key: str, value: list[dict]) -> None:
        """Store listing in cache.

        Raises:
            ListingNotStorableError: If the key is no str or the listing would not come back from
                JSON as it went in, which is all that is stored.

        """
        store = self._the_store()
        if store is None:
            return
        if not value:
            # an empty listing is never stored: DWD fills a directory again, and a year directory of a tree that is
            # empty today (`.../historical/2022/`) is listed with the others, so keeping it would hide the files from
            # the next call for the whole `cache_expiry` (12 hours for the metadata), across restarts. What an empty
            # directory costs is one request
            return
        try:
            store.set(key, value, self.listings_expiry_time)
        except (sqlite3.OperationalError, OSError) as error:
            # a volume that is full (or over its quota), a store that stays locked or cannot be written to: the listing
            # is the request's answer all the same, and the next one asks the server again (GH-4904)
            self._drop_the_store(store, error)

    def __delitem__(self, key: str) -> None:
        """Remove item from cache."""
        # a listing that is forgotten was found stale or gone, which a store dropped for a minute must not keep: where
        # it does not open, the error is the caller's to tell
        store = self._the_store_to_forget_from()
        if store is None and self._retry_open_at is not None:
            message = "the listings store is not open (no room, or locked): the listing could not be forgotten"
            error = sqlite3.OperationalError(message)
            if _effective_cache_dir(cast("Path", self._cache_root)) / self._subdir in _listing_stores_locked:
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error
        if store is None:
            raise KeyError(key)
        try:
            deleted = store.delete(key)
        except sqlite3.OperationalError as error:
            if is_busy(error):
                # as a write that met the lock: said once, and the store is left alone for a minute (GH-4986)
                self._drop_the_store(store, error)
            raise
        if not deleted:
            raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        """Iterate over keys in cache, over none where the store cannot be read."""
        store = self._store
        if store is None:
            return iter([])
        try:
            return iter(store.keys())
        except _CACHE_DIR_ERRORS as error:
            self._drop_the_store(store, error)
            return iter([])

    def close(self) -> None:
        """Close the database connections of every thread. The cache opens a new one when it is used again."""
        store = self._store
        if store is not None:
            store.close()

    def __reduce__(self) -> tuple:
        """Return state information for pickling."""
        return (
            _rebuild_file_dir_cache,
            (self.listings_expiry_time, self.use_listings_cache, self._listings_cache_location),
        )


#: set by the trace of a session when a connection is begun for the request this task is at, with the time it was: a
#: wait for a free connection of the pool is over by then, and says nothing about the host
_connecting_since: ContextVar[float | None] = ContextVar("wetterdienst_connecting_since", default=None)


class _HostRefusingError(ClientConnectorError):
    """Not tried: the host refused a connection a moment ago (`util.host_breaker`)."""


class _HostSilentError(TimeoutError):
    """Not tried: the host did not accept or answer a moment ago (`util.host_breaker`)."""


@dataclass
class _Request:
    """A request that is on its connection and not yet answered, for `host_breaker`."""

    key: tuple[str, int | None, str | None]
    url: str
    began: float
    #: how long it waits for the next bytes, the first ones included
    limit: float | None
    probe: int | None


#: the request of this task that `_BreakerConnector` connected last, until its response header or its failure
_unanswered: ContextVar[_Request | None] = ContextVar("wd_unanswered", default=None)


#: the host whose response the request of this task got, while its body is read
_answering: ContextVar[tuple[str, int | None, str | None] | None] = ContextVar("wd_answering", default=None)


def _note_answer() -> None:
    """Tell the breaker of the response header that the request of this task got."""
    if (request := _unanswered.get()) is not None:
        _unanswered.set(None)
        _answering.set(request.key)
        host_breaker.answered(request.key)


def _note_body() -> None:
    """Tell the breaker of bytes of a body: a host that is sending us a file answers, whatever else waits on it."""
    if (key := _answering.get()) is not None:
        host_breaker.answered(key)


def _note_no_answer(error: BaseException) -> None:
    """Tell the breaker of a request that ended without a response header."""
    if (request := _unanswered.get()) is None:
        return
    _unanswered.set(None)
    limit = request.limit
    if isinstance(error, SocketTimeoutError) and limit and limit >= host_breaker_module.SILENT_SECONDS:
        host_breaker.silent(request.key, request.url, began=request.began, probe=request.probe)
    elif request.probe is not None:
        host_breaker.released(request.key, request.probe)


#: on an error whose chain is cut (raised `from None`), the reason the breaker refused it with
_NOT_ASKED_ATTRIBUTE = "wd_not_asked"


def _not_asked(error: BaseException | None) -> str | None:
    """Give the reason of the breaker behind a failure, where it refused it: such a failure is not asked again."""
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        if isinstance(error, (_HostRefusingError, _HostSilentError)):
            return str(error)
        if reason := getattr(error, _NOT_ASKED_ATTRIBUTE, None):
            return reason
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return None


def not_tried(error: object) -> bool:
    """Whether a download was not tried because its host did not connect a moment ago: not to be asked again now.

    For a provider with a retry loop of its own around `download_file`, which would wait between tries that are all
    refused (`File.content`).
    """
    return isinstance(error, BaseException) and _not_asked(error) is not None


def _refused_or_unreachable(error: ClientConnectorError) -> bool:
    """Whether a connection failed because nothing accepts it, and not for a name, a certificate or a reset."""
    if isinstance(error, (ClientSSLError, ClientConnectorDNSError)):
        return False
    cause = error.os_error
    return isinstance(cause, (ConnectionRefusedError, TimeoutError)) or cause.errno in _NO_CONNECTION_ERRNOS


_NO_CONNECTION_ERRNOS = frozenset(
    {errno.ECONNREFUSED, errno.ETIMEDOUT, errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN},
)


class _BreakerConnector(TCPConnector):
    """A `TCPConnector` that does not connect to a host that failed to lately (`util.host_breaker`).

    It notes the request it connected, for the trace to tell whether it was answered (`_redirect_guard`).

    It does nothing while the breaker is off. Here, and not around a download, because this is where a connection is
    made: a copy from the cache never comes here, a listing, a post and a redirect to another host do.
    """

    async def connect(self, req: ClientRequest, traces: list[Trace], timeout: ClientTimeout) -> Connection:  # noqa: ASYNC109
        if not host_breaker.enabled:
            return await super().connect(req, traces, timeout)
        proxy = req.proxy
        key = (req.url.host or "", req.url.port, f"{proxy.host}:{proxy.port}" if proxy else None)
        if (repeated := _unanswered.get()) is not None:
            # aiohttp sends a request again itself where its connection was dropped: the try it holds is this one's
            _unanswered.set(None)
            if repeated.probe is not None:
                host_breaker.released(repeated.key, repeated.probe)
        may_send, request_probe = host_breaker.admit_request(key)
        if not may_send:
            raise self._not_tried(req, "silent")
        try:
            connection = await self._connect(key, req, traces, timeout)
        except BaseException:
            if request_probe is not None:
                host_breaker.released(key, request_probe)
            raise
        _unanswered.set(_Request(key, str(req.url), host_breaker.started(), timeout.sock_read, request_probe))
        return connection

    async def _connect(
        self,
        key: tuple[str, int | None, str | None],
        req: ClientRequest,
        traces: list[Trace],
        timeout: ClientTimeout,  # noqa: ASYNC109
    ) -> Connection:
        kind, probe = await self._admit(key)
        if kind is not None:
            raise self._not_tried(req, kind)
        _connecting_since.set(None)
        started = host_breaker.started()
        try:
            connection = await super().connect(req, traces, timeout)
        except ClientConnectorError as error:
            if _refused_or_unreachable(error):
                host_breaker.failed(key, "refused", probe=probe, began=started)
                probe = None
            elif isinstance(error, ClientSSLError) or isinstance(error.os_error, ConnectionResetError):
                # it was reached
                host_breaker.succeeded(key)
                probe = None
            raise
        except TimeoutError:
            began = _connecting_since.get()
            limit = timeout.sock_connect or timeout.connect
            # begun, and given most of its time: not cut short by what the request had spent waiting before
            if began is not None and limit and time.monotonic() - began >= limit / 2:
                host_breaker.failed(key, "timeout", probe=probe, began=started)
                probe = None
            raise
        else:
            host_breaker.succeeded(key)
            probe = None
            return connection
        finally:
            if probe is not None:
                host_breaker.released(key, probe)

    @staticmethod
    async def _admit(key: tuple[str, int | None, str | None]) -> tuple[Kind | None, int | None]:
        """Ask the breaker, and where it refuses while another connection tries the host, wait for that one a while."""
        kind, probe = host_breaker.admit(key)
        until = time.monotonic() + host_breaker_module.PROBE_WAIT_SECONDS
        while kind is not None and host_breaker.trying(key) and time.monotonic() < until:
            await asyncio.sleep(0.02)
            kind, probe = host_breaker.admit(key)
        return kind, probe

    @staticmethod
    def _not_tried(req: ClientRequest, kind: Kind) -> Exception:
        reason = "not asked again for a few seconds"
        if kind != "refused":
            what = "did not accept a connection" if kind == "timeout" else "did not answer"
            return _HostSilentError(f"{req.url.host} {what} a moment ago and is {reason}")
        refused = ConnectionRefusedError(errno.ECONNREFUSED, f"refused a moment ago, {reason}")
        return _HostRefusingError(req.connection_key, refused)


class _NotedStreamFile(HTTPStreamFile):
    """A body read as it is asked for, whose pieces are answers of its host to the breaker (GH-4902)."""

    async def _read(self, num: int = -1) -> bytes:
        out = await super()._read(num)
        # each read is a task of its own, so the host is kept on the response and not found in the context
        if out and (key := getattr(self.r, "answering", None)) is not None:
            host_breaker.answered(key)
        return out

    read = sync_wrapper(_read)


#: how deep below a URL `HTTPFileSystem.find` follows the directories
_MAX_LISTING_DEPTH = 100


class HTTPFileSystem(_HTTPFileSystem):
    """HTTPFileSystem with cache support."""

    def __init__(
        self,
        /,
        *,
        use_listings_cache: bool,
        listings_expiry_time: float,
        listings_cache_location: Path | None = None,
        use_certifi: bool = False,
        **kwargs,  # noqa: ANN003
    ) -> None:
        """Initialize the HTTPFileSystem.

        Args:
            use_listings_cache: If False, this cache never returns items, but always reports KeyError,
            listings_expiry_time: Time in seconds that a listing is considered valid. If None,
            listings_cache_location: Directory path at which the listings cache file is stored. If None,
            use_certifi: If True, use certifi certificate bundle instead of system certificates.
            *args: Additional arguments.
            **kwargs: Additional keyword arguments.

        """
        # Store use_certifi for later use
        self._use_certifi = use_certifi
        #: The `Last-Modified` of the file each url last fetched whole, for `download_file` to take
        #: (`_take_last_modified`)
        self.last_modified_of: dict[str, dt.datetime | None] = {}

        # Every session is built here, so that every request of it passes the guard on redirects
        # (`_check_redirect`), and with our SSL context where certifi is asked for
        async def get_client_with_guard(**client_kwargs):  # noqa: ANN202, ANN003
            """Create an aiohttp ClientSession that checks the redirects it follows."""
            import aiohttp  # noqa: PLC0415

            guard = _redirect_guard()
            client_kwargs["trace_configs"] = [*(client_kwargs.get("trace_configs") or ()), guard]
            client_kwargs.setdefault("response_class", _CappedResponse)
            if use_certifi:
                ssl_context = _create_ssl_context(use_certifi=True)
                if ssl_context is None:
                    msg = "Failed to create SSL context with certifi"
                    raise RuntimeError(msg)
                client_kwargs["connector"] = _BreakerConnector(ssl=ssl_context)
            elif "connector" not in client_kwargs:
                client_kwargs["connector"] = _BreakerConnector()
            return aiohttp.ClientSession(**client_kwargs)

        kwargs["get_client"] = get_client_with_guard

        # aiohttp >= 3.9 rejects any bare numeric timeout -- int and float alike -- so wrap one in
        # ClientTimeout. ``client_kwargs`` is optional and may legitimately be passed as None (that
        # is fsspec's own default), so check for a dict rather than for the key being present.
        #
        # A number is how long the server may stay silent: connecting, and then each wait for the
        # next bytes, the first ones included. It is not a bound on the whole request, which is
        # what ``total`` would be -- that failed a download still streaming steadily once it ran
        # past the number, so a slow link failed every file larger than that many seconds of its
        # bandwidth (GH-2258). A ClientTimeout passed in is used as it is.
        # ``connect`` as well as ``sock_connect``, because only ``connect`` covers the name lookup,
        # which ``total`` used to bound; it also counts a wait for a free pooled connection, as
        # ``total`` did.
        client_kwargs = kwargs.get("client_kwargs")
        client_kwargs = client_kwargs if isinstance(client_kwargs, dict) else {}
        timeout = client_kwargs.get("timeout")
        if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
            import aiohttp  # noqa: PLC0415

            kwargs["client_kwargs"] = {
                **client_kwargs,
                "timeout": aiohttp.ClientTimeout(total=None, connect=timeout, sock_connect=timeout, sock_read=timeout),
            }

        kwargs.update(
            {
                "use_listings_cache": use_listings_cache,
                "listings_expiry_time": listings_expiry_time,
            },
        )
        super().__init__(**kwargs)
        # Overwrite the dircache with our own file-based cache
        # we have to use kwargs here, because the parent class
        # requires them to actually activate the cache
        self.dircache = FileDirCache(
            use_listings_cache=use_listings_cache,
            listings_expiry_time=listings_expiry_time,
            listings_cache_location=listings_cache_location,
        )

    def _raise_not_found_for_status(self, response: ClientResponse, url: str) -> None:
        """Raise `FileNotFoundError` for a 404, and for any other error status the error that keeps the refusal.

        Upstream's `raise_for_status` loses what the provider wrote with a 4xx. The error raised here carries it
        (`_note_refusal`), for `download_file` to store on the `File` (`File.refusal`).
        """
        if response.status == HTTPStatus.NOT_FOUND:
            raise RemoteFileNotFoundError(url)
        _raise_for_status(response)
        if isinstance(response, _CappedResponse):
            response.answering = _answering.get()

    def _open(self, path: str, *args, **kwargs) -> object:  # noqa: ANN002, ANN003
        file = super()._open(path, *args, **kwargs)
        if type(file) is HTTPStreamFile:
            file.__class__ = _NotedStreamFile
        return file

    async def _cat_file(self, url: str, start: int | None = None, end: int | None = None, **kwargs) -> bytes:  # noqa: ANN003
        """Read a whole file, up to ``max_bytes`` of it (`MAX_DOWNLOAD_BYTES` unless given) and `MAX_DOWNLOAD_SECONDS`.

        Upstream reads the body in one go, however large it turns out to be and however slowly it comes.
        A range is the caller's own bound and is read as upstream reads it.
        """
        max_bytes = kwargs.pop("max_bytes", None)
        # where a cache that cannot be written reads a file whole: there is nothing to count it on as it arrives
        kwargs.pop("progress", None)
        in_use = kwargs.pop("in_use", None)
        if start is not None or end is not None:
            return await super()._cat_file(url, start=start, end=end, **kwargs)
        max_bytes = MAX_DOWNLOAD_BYTES if max_bytes is None else max_bytes
        seen: dict[str, str | None] = {}
        kw = {**self.kwargs, **kwargs, "trace_request_ctx": seen}
        session = await self.set_session()
        async with _within_time(MAX_DOWNLOAD_SECONDS), session.get(self.encode_url(url), **kw) as response:
            self._raise_not_found_for_status(response, url)
            payload = await _read_capped(response, max_bytes, in_use)
        _remember_last_modified(self.last_modified_of, url, _last_modified_of(seen))
        return payload

    async def _get_file(
        self,
        rpath: str,
        lpath: str | IO[bytes],
        chunk_size: int = 5 * 2**20,
        callback: Callback = DEFAULT_CALLBACK,
        **kwargs,  # noqa: ANN003
    ) -> _Got:
        """Stream a file to disk, held to ``max_bytes`` (default `MAX_DOWNLOAD_BYTES`) and `MAX_DOWNLOAD_SECONDS`.

        Given ``conditional``, the validators of a copy that is held, the server is asked whether that has changed: a
        `304` writes nothing and is said by the result. A `304` to a request without them is a refused download.
        """
        conditional: _Validators | None = kwargs.pop("conditional", None)
        if conditional is not None:
            kwargs["headers"] = {**self.kwargs.get("headers", {}), **conditional.headers}
        max_bytes = kwargs.pop("max_bytes", None)
        max_bytes = MAX_DOWNLOAD_BYTES if max_bytes is None else max_bytes
        progress = kwargs.pop("progress", None)
        in_use = kwargs.pop("in_use", None)
        seen: dict[str, Any] = {}
        if callback is DEFAULT_CALLBACK:
            callback = _SizeGuard(max_bytes, progress, in_use, seen)
        opened: IO[bytes] | None = None
        if isfilelike(lpath):
            target = lpath
        else:
            target = opened = open(str(lpath), "wb")  # noqa: ASYNC230, PTH123, SIM115
        try:
            async with _within_time(MAX_DOWNLOAD_SECONDS):
                await super()._get_file(
                    rpath,
                    _CappedWriter(target, max_bytes),
                    chunk_size=chunk_size,
                    callback=callback,
                    trace_request_ctx=seen,
                    **kwargs,
                )
            if seen.get(_STATUS) == HTTPStatus.NOT_MODIFIED:
                if conditional is None:
                    msg = "the server answered 304 Not Modified to a request for the whole file"
                    raise DownloadRefusedError(msg)
                return _answer_of(seen, not_modified=True)
            answer = _answer_of(seen)
            _remember_last_modified(self.last_modified_of, rpath, answer.last_modified)
            return answer
        finally:
            if opened is not None:
                opened.close()

    async def _ls(self, url: str, detail: bool = True, **kwargs) -> list:  # noqa: ANN003, FBT001, FBT002
        """List a directory, going through the dircache with a single lookup.

        Overrides the upstream implementation for two reasons:

        * upstream probes ``url in self.dircache`` and then indexes it, which races with TTL
          expiry between the two calls and raises a ``KeyError`` that nothing catches,
        * upstream caches whatever shape ``detail`` asked for, so one ``detail=False`` call
          poisons every later ``detail=True`` read of the same URL. We always cache the
          detailed listing and derive the name-only view from it.

        The directory itself is never one of its entries (a link of the page to its own URL, in any spelling).
        """
        # a cached listing is always a list (possibly empty), so None is a safe "miss" sentinel
        out: list[dict] | None = self.dircache.get(url) if self.use_listings_cache else None
        if out is not None:
            # a listing an older release stored may hold the link of the page to itself (an outage page's, a `./` chain
            # of them): left out as for a listing just read, and a row that holds nothing else is a miss, as the store
            # keeps no empty listing (GH-3861). Tested by `_same_directory_test`, which parses the URL once and tells a
            # plain file of the directory by its name alone: this runs on every cached read of a listing of 6,000
            # entries, and `_is_the_same_directory` over each of them was 70 % of it (GH-4676)
            is_the_directory = _same_directory_test(url)
            out = [entry for entry in out if not is_the_directory(entry["name"])] or None
        if out is None:
            out = await self._ls_real(url, detail=True, **kwargs)
            # fsspec keeps a link of an https listing that leads to the same address over http, which a
            # caller then fetches in clear
            if urlsplit(url).scheme == "https":
                out = [entry for entry in out if urlsplit(entry["name"]).scheme != "http"]
            # and a link of the page to itself, however it is written (`""`, `/x/`, `./`, `.`, `?retry=1`, the
            # absolute URL), is not an entry of the directory: an index page has none, an outage page has one. Kept,
            # `find` walks into it as a directory of its own, and a `./` has it walk on without end (GH-3861)
            is_the_directory = _same_directory_test(url)
            out = [entry for entry in out if not is_the_directory(entry["name"])]
            self.dircache[url] = out
        return out if detail else sorted(entry["name"] for entry in out)

    # the parent binds ``ls`` to *its* ``_ls`` function object, so the override above only
    # takes effect for callers that look ``_ls`` up dynamically (``find``/``walk``). Rebind
    # it so the plain synchronous ``ls()`` goes through our implementation too.
    ls = sync_wrapper(_ls)

    async def _find(
        self,
        path: str,
        maxdepth: int | None = None,
        withdirs: bool = False,  # noqa: FBT001, FBT002
        **kwargs,  # noqa: ANN003
    ) -> list | dict:
        """List the files at and below a URL, sorted, without keeping an entry for each of them.

        Upstream's `find` keeps the entry of every file, a dict and two strings, until the last directory is listed,
        which for the 316,000 files of DWD's 1 minute precipitation was some hundred megabytes (GH-5410). Here an entry
        is kept for as long as its directory is read, and the address alone after that. This is what
        `find(url, on_error="raise")` is, which the listings are read with; anything else asked of `find` is upstream's.
        """
        if maxdepth is not None or withdirs or kwargs != {"on_error": "raise"}:
            return await super()._find(path, maxdepth=maxdepth, withdirs=withdirs, **kwargs)
        path = self._strip_protocol(path)
        files: list[str] = []
        directories = [(path, 0)]
        while directories:
            directory, depth = directories.pop()
            # upstream's recursion ends at the interpreter's limit, say for a server that lists a directory in every one
            if depth > _MAX_LISTING_DEPTH:
                msg = f"the directories below {path} go deeper than {_MAX_LISTING_DEPTH}"
                raise RecursionError(msg)
            try:
                entries = await self._ls(directory, detail=True)
            except (FileNotFoundError, OSError):
                # upstream's walk raises for the URL asked for and leaves out a directory below it that it cannot read:
                # its `on_error` is not passed on
                if directory == path:
                    raise
                continue
            # by the last part of the address, of which upstream's walk keeps one entry of a page
            below, page = {}, {}
            for entry in entries:
                pathname = entry["name"].rstrip("/")
                if pathname == directory:
                    page[""] = entry["name"]
                elif entry["type"] == "directory":
                    below[pathname[pathname.rfind("/") + 1 :]] = pathname
                else:
                    page[pathname[pathname.rfind("/") + 1 :]] = entry["name"]
            files.extend(page.values())
            # the last first, so that the directories are listed in the page's order, depth first
            directories.extend((url, depth + 1) for url in reversed(below.values()))
        # a URL that lists nothing may name a file, which `find` gives as the one file
        if not files and await self._isfile(path):
            return [path]
        files.sort()
        # an address once, as upstream's dict of them has it
        return [name for index, name in enumerate(files) if not index or name != files[index - 1]]

    find = sync_wrapper(_find)


#: header names a credential is sent under. `Authorization` is the standard one -- KNMI's API key,
#: met.no Frost's basic auth and Met Office's bearer token all go there -- but AEMET wants `api_key`,
#: and a header named anything else is a header this cannot know to redact: a provider that invents
#: one has to name it here for its failures to be scrubbed along with the rest.
#:
_CREDENTIAL_HEADERS = frozenset({"authorization", "proxy-authorization", "api_key", "api-key", "x-api-key"})

#: Headers that cannot change the body a server sends back, and so may be shared by every caller's
#: cached blobs. Everything else separates them.
#:
#: Named the other way round from `_CREDENTIAL_HEADERS` on purpose, because the two lists answer
#: questions whose wrong answers cost different things. Missing a credential there costs a log line;
#: missing one *here* serves one caller's body to another. A list of what matters fails open on
#: every header nobody thought of -- `Cookie`, `X-Auth-Token`, and the content-negotiation headers a
#: user can set for themselves through `WD_FSSPEC_CLIENT_KWARGS`, where `Accept-Language: de` and
#: `en` would otherwise share one directory. A list of what does *not* matter fails closed: an
#: unknown header costs a cache miss, which is a slow answer rather than a wrong one.
_CACHE_NEUTRAL_HEADERS = frozenset({"user-agent"})


def _credential_headers(client_kwargs: dict | None) -> dict[str, str] | None:
    """Read the credential-bearing headers these kwargs carry, or `None` where that cannot be read.

    aiohttp takes headers as a mapping or as a sequence of pairs, so both are read here. One
    reader, because two callers have to agree about the answer -- the scrubber that keeps a
    credential out of an error it hands back, and the cache path that keeps one caller's bodies away
    from another's -- and both fail dangerously on a false negative: one logs the header, the other
    files an authenticated body where an unauthenticated request will be given it.

    So a shape neither can read is `None`, "there may be a credential here", rather than `{}`. An
    iterator is such a shape and is deliberately not read: reading it would empty it, and what the
    caller's own request needs is still in there.
    """
    headers = (client_kwargs or {}).get("headers")
    if not headers:
        return {}
    if hasattr(headers, "items"):
        items = headers.items()
    elif isinstance(headers, (list, tuple)):
        items = headers
    else:
        return None
    try:
        return {str(name).lower(): _header_value(value) for name, value in items}
    except (AttributeError, TypeError, ValueError):
        return None


#: Names the layout of `cache_dir/fsspec`, so that a directory written under an older one can be
#: told apart from a live one by its name alone rather than by guessing from its age or contents.
#: Bump it whenever `_cache_path` changes shape, and every directory left by the previous shape is
#: reclaimed on the next run.
_CACHE_LAYOUT_VERSION = "v2"

#: Blob directories swept of expired entries in this process, by directory (as `str`), and when the next sweep is due
#: (`time.monotonic()`).
#: Process-wide rather than thread-local, because the directory is shared by every thread while the registry naming it
#: is not. A directory is swept again once `max(its TTL, _SWEEP_MIN_INTERVAL_SECONDS)` has passed (GH-4855): a server
#: that fetches files whose names change (a MOSMIX or DMO run, an alert, a KONRAD3D scan) would else keep every one
#: that expired until it restarts.
_swept_dirs: dict[str, float] = {}

#: The least time between two sweeps of one directory, whatever its TTL: a sweep reads the whole metadata file and takes
#: the lock file of the directory, which is no cost to pay every five minutes for a directory of five-minute files
_SWEEP_MIN_INTERVAL_SECONDS = 3600.0

#: Held across everything that opens or deletes a metadata file under `cache_dir/fsspec`: building a
#: caching filesystem, loading and saving its metadata as it downloads, sweeping one of expired
#: blobs, and reclaiming the directories nothing can reach.
#:
#: One lock over all of them rather than one each, because *building* a filesystem reads its
#: directory's metadata file and the sweep and the reclaim can delete it. On POSIX that is harmless
#: -- an unlink leaves the open handle readable -- which is why separate locks looked sufficient and
#: why this passed everywhere it was run. On Windows it is `PermissionError: [Errno 13]` out of
#: fsspec's `CacheMetadata._load`, and CI said so.
#:
#: The loads and saves are what `_LockedWholeFileCacheFileSystem` holds it for, and the saves are the
#: ones that matter: a download saves once per file, and fsspec's save reads the file, merges and
#: replaces it. Each thread of `download_files` has a filesystem of its own, but they all share the
#: one metadata file, and on Windows a read that meets another thread's replace is the same
#: `PermissionError` (GH-1990). Reentrant, because building a filesystem loads its metadata from
#: inside the lock.
_cache_dir_lock = threading.RLock()

#: How long a process waits for the lock file of a cache directory (GH-3485) while nothing moves: the longest it is
#: held with no other process getting it in between. What is held for is a read, a merge and a replace of one metadata
#: file (with the rename of a fetched file and its date beside it, GH-3634), or a sweep of one directory: well under
#: a second for a directory of thousands of entries, over a second (2.5 s on a loaded machine) for tens of thousands.
#: The wait goes on past this while the lock goes from hand to hand
#: (`_acquire_while_it_moves`), so a queue of six processes is no reason to give up, and ten seconds with the same
#: process holding it is: that is a holder that is stuck.
_CACHE_LOCK_TIMEOUT_SECONDS = 10.0

#: The longest a process waits for the lock file of one directory in all, however the lock moves in the meantime. It
#: bounds the wait behind a holder that takes the lock again and again while this process never gets it, which
#: progress alone would not: a minute is some twenty holds of a 40000-entry file, so more than the processes that
#: share a directory are in the habit of being.
_CACHE_LOCK_MAX_WAIT_SECONDS = 60.0

#: How long a directory counts as contended after a wait for it ran out. The wait happens with `_cache_dir_lock` held
#: (see `_locked_across_processes`), so a holder that is stuck would cost every thread of this process a timeout for
#: every file it downloads. Until this has passed the lock is only tried, never waited for, and the first hold that
#: gets it ends the period. So a stuck holder costs one timeout a minute for each directory, and the threads that
#: queue behind it find the directory marked. A wait marks it when it ran out with the lock in one hand for the whole
#: timeout, and when it ran out at `_CACHE_LOCK_MAX_WAIT_SECONDS` with the lock moving but never reaching this process:
#: the second is no stuck holder, but another wait of that length for every file would stall the process's cache misses
#: just the same. A holder that lets go, or a lock that goes from hand to hand and reaches this process, is contention
#: and marks nothing, and a save that was only tried for a minute afterwards would lose its row to every other process
#: that happened to hold the lock then.
_CACHE_LOCK_CONTENDED_SECONDS = 60.0

#: How often the lock file is tried while it is waited for. `filelock` tries every 50 ms, which is unfair to a waiter
#: against processes that take and release it in a hurry: a waiter that is not there at the moment it is free is left
#: waiting while the others pass it between them, and the timeout runs out for a lock that is free most of the time.
_CACHE_LOCK_POLL_SECONDS = 0.005

#: The lock files this process has opened, by process id and path. The process id is in the key because a child made by
#: `fork` inherits the table, and a lock object that was held (or only opened) in the parent is the parent's. One object
#: per path, and not one per use, because the lock is reentrant by count on the object: a second object on the same file
#: would wait for the first one, which is this very thread, for the whole timeout.
_cache_dir_file_locks: dict[tuple[int, Path], FileLock] = {}

#: The directories whose lock a wait has given up on, until when (`time.monotonic()`): loads, saves and sweeps only try
#: them. Guarded by `_cache_dir_lock`.
_cache_dirs_contended_until: dict[Path, float] = {}


def _lock_file_of(directory: Path) -> Path:
    """Name the file beside a cache directory that the processes sharing it take turns on.

    Beside it and not in it, deliberately: `clear_cache` and the reclaim remove the directory, and a lock file removed
    from under a process that waits on it is a lock two processes can hold at once (each has a different file). The
    reclaim of a directory removes its lock file while it holds the lock, which is then not named by anyone any more.
    """
    return directory.with_name(directory.name + ".lock")


def _lock_stamp(lock_file: Path) -> int | None:
    """Name the state of a lock file by its modification time, which every hold sets (`_locked_across_processes`)."""
    try:
        return lock_file.stat().st_mtime_ns
    except OSError:
        return None


def _acquire_while_it_moves(file_lock: FileLock, timeout: float) -> None:
    """Take the lock file, waiting as long as it goes from hand to hand and `timeout` as long as one hold lasts.

    A wait of `timeout` seconds that ran out while the lock file's modification time changed (every hold sets it on
    taking the lock) is a queue and not a stuck holder, and is waited out again; one that ran out with the same stamp
    is one hold for the whole time, which is what is called stuck. The stamp can only be moved by another process:
    this one takes the lock one thread at a time and holds `_cache_dir_lock` through the wait. The waits together are
    held to `_CACHE_LOCK_MAX_WAIT_SECONDS`, which bounds the wait behind a lock that moves without ever reaching this
    process. A hold that was taken just after the first stamp was read looks like progress once, and costs one more
    wait.

    Raises:
        Timeout: If the lock did not move for `timeout` seconds, or the waits used up `_CACHE_LOCK_MAX_WAIT_SECONDS`.

    """
    lock_file = Path(file_lock.lock_file)
    deadline = time.monotonic() + _CACHE_LOCK_MAX_WAIT_SECONDS
    seen = _lock_stamp(lock_file)
    while True:
        remaining = deadline - time.monotonic()
        try:
            file_lock.acquire(timeout=min(timeout, max(remaining, 0.0)), poll_interval=_CACHE_LOCK_POLL_SECONDS)
        except Timeout:
            latest = _lock_stamp(lock_file)
            if timeout <= 0 or latest == seen or deadline - time.monotonic() <= 0:
                raise
            seen = latest
        else:
            return


@contextlib.contextmanager
def _locked_across_processes(directory: Path, *, otherwise: str, wait: float | None = None) -> Generator[bool]:
    """Hold the lock of a cache directory against every other process (and thread) that shares it (GH-3485).

    `_cache_dir_lock` is taken first and kept to the end, always in that order, so that two threads cannot each hold
    one and wait for the other; and so that the lock file is only ever held by one thread of this process, which is
    what lets its count stand for reentrancy. It is held while the lock file is waited for, which is the price of that
    order (a thread that holds `_cache_dir_lock` and waits for the file lock of a thread that waits for it would
    otherwise be possible): the wait goes on while the lock goes from hand to hand and is bounded by
    `_CACHE_LOCK_MAX_WAIT_SECONDS` (`_acquire_while_it_moves`), and after one that ran out with the lock in one hand
    for `_CACHE_LOCK_TIMEOUT_SECONDS` the directory is only tried for `_CACHE_LOCK_CONTENDED_SECONDS`, so that a stuck
    holder costs one timeout a minute and not one per file, and every load, save and sweep of the directory in that
    minute.
    Every cache miss of this process waits behind that wait, whatever the directory. The lock is taken around the short
    critical sections (the read, merge and replace of the metadata file; the rename of a fetched file onto its blob, the
    row for it and the date kept beside it (`_write_sidecar`, GH-3634), in one hold; the sweep) and never around a
    download.

    The lock is `filelock`'s `flock` on POSIX and `msvcrt.locking` on Windows, and never its `SoftFileLock`
    (`fallback_to_soft=False`: a file system without `flock` answers `ENOSYS`, the lock is not taken and the caller goes
    ahead as it did before there was one, where the existence of a marker left by a process that is dead, or on another
    host, would hold every later save and sweep for good). The first two belong to the open file and are released by the
    operating system when the process ends, however it ends (`kill -9`, a crash, a reboot), so a lock file left behind
    by a dead process does not hold anything and there is no stale lock to detect. What can hold a lock for long is a
    process that is alive and stuck, which is what the timeout is for.

    Yields whether the caller may go ahead:

    * `True`: the lock is held, or it could not be taken at all (a file system without `flock`, a read-only
      directory). That is the caller's situation before there was a lock, and nothing is better done about it than
      going on.
    * `False`: another process held it past the wait. What the caller does then is its own to say (`otherwise`, for the
      log line): a save is skipped, which costs a fetch again later at worst; a sweep is left to the next process; a
      load keeps the view it has; a drop of an entry and a clear go ahead without writing the file or reading it, and
      the rename of a fetched file goes ahead without the row, with its date written without the lock as before
      there was one (a date is never skipped for a busy lock).

    Args:
        directory: The cache directory (the one with the metadata file in it).
        otherwise: What the caller does where it does not get the lock, for the log line.
        wait: How many seconds the lock may stay in one hand while it is waited for, at most; the timeout where
            `None`. Zero tries once, and marks nothing.

    """
    with _cache_dir_lock:
        key = (os.getpid(), directory)
        file_lock = _cache_dir_file_locks.get(key)
        if file_lock is None:
            file_lock = _cache_dir_file_locks[key] = FileLock(
                str(_lock_file_of(directory)), thread_local=False, fallback_to_soft=False
            )
        contended = time.monotonic() < _cache_dirs_contended_until.get(directory, 0.0)
        timeout = (
            0.0
            if contended
            else _CACHE_LOCK_TIMEOUT_SECONDS
            if wait is None
            else min(wait, _CACHE_LOCK_TIMEOUT_SECONDS)
        )
        acquired = False
        proceed = True
        try:
            taken_before = file_lock.is_locked
            _acquire_while_it_moves(file_lock, timeout)
            acquired = True
            if not taken_before:
                # tells the processes that wait that the lock moves, which is what keeps them from calling it stuck
                with contextlib.suppress(OSError):
                    os.utime(file_lock.lock_file)
            # the lock is free, so whatever held it is not stuck
            _cache_dirs_contended_until.pop(directory, None)
        except Timeout:
            proceed = False
            if timeout > 0:
                # a wait that ran out, with the lock in one hand for the timeout or moving past the cap without reaching
                # this process, and not a try: the directory is marked, and the line is said once
                until = time.time() + _CACHE_LOCK_CONTENDED_SECONDS
                _cache_dirs_contended_until[directory] = time.monotonic() + _CACHE_LOCK_CONTENDED_SECONDS
                log.warning(
                    f"Gave up waiting for another process that holds {file_lock.lock_file} (it did not let go, or "
                    "kept it moving without this process getting it): until "
                    f"{time.strftime('%H:%M:%S', time.localtime(until))} the loads, saves and sweeps of {directory} "
                    "only try the lock, and are skipped where it is held; the first that gets it ends that"
                )
            else:
                log.debug(f"{file_lock.lock_file} is held by another process, so {otherwise}")
        except Exception:
            # `OSError` (a directory that cannot be written to, `ENOSYS` where there is no `flock`)
            log.debug(f"Could not lock {directory}, going on without", exc_info=True)
        try:
            yield proceed
        finally:
            if acquired:
                with contextlib.suppress(Exception):
                    file_lock.release()


def _sweep_expired_blobs(
    filesystem: WholeFileCacheFileSystem,
    cache_path: Path,
    ttl_value: float | Literal[False],
) -> None:
    """Drop blobs this directory's own TTL has already made useless, if its time has come.

    At the first `register` for the directory in a process, and again once `max(TTL, _SWEEP_MIN_INTERVAL_SECONDS)` has
    passed (`_sweep_when_due`, asked by every `NetworkFilesystemManager.get`, GH-4855), and never able to raise: every
    one of the three ways the obvious version of this went wrong is a way of failing a download that would otherwise
    have worked (GH-1955).

    * **A TTL that is not a positive number is not swept at all.** `CacheExpiry.INFINITE` is
      `False`, `int(False)` is `0`, and fsspec reads an expiry of zero as "everything is
      expired" -- it removes every entry. `lhmt` and both
      `meteofrance` providers use `INFINITE` for immutable archives, so the first such download
      in a fresh process would have destroyed the archive cache and re-fetched it. The read path
      gets this right (`_check_file` reads `if cfs.expiry and ...`); only the sweep did not.
    * **The directory is marked swept before the attempt, not after.** `clear_expired` raises
      for a half-written entry -- exactly the case worth surviving -- and a sweep retried on
      every `register` would fail every download for this TTL rather than the one that met it. It is tried again
      when the interval is over, which is once an hour at the soonest.
    * **A download that is going on while it runs loses nothing.** The sweep used to run only on the first `register`
      for a path, before any filesystem for the directory existed, which was what kept it from running beside a
      `download_files` thread pool. A sweep that runs later has no such guarantee, and needs none. A sibling's fetch is
      a file of its own that is renamed onto its blob and recorded in one hold of the lock file of the directory
      (`_open`), and the sweep holds the same lock from its read of the metadata file to its last removal
      (`clear_expired_cache`): it sees the row of that fetch, or the fetch has not been renamed yet and the blob it
      replaces is the one swept. A blob written within the TTL is never removed, whatever its row says, and the file of
      a fetch in flight (`<blob>.<uuid>.tmp`) is older than the TTL and an hour before anything collects it. A row that
      a sibling's save writes back from its own view after the sweep, for an entry the sweep took, names a blob that is
      not there, which every filesystem reads as a copy that is not held. The rows another thread saved are merged in
      first (`_refresh_metadata`).

    Args:
        filesystem: The caching filesystem that owns this directory.
        cache_path: The directory the blobs live in, which names the sweep.
        ttl_value: The TTL behind it, as `resolve_ttl` returns it.

    """
    # `bool` is a subclass of `int`, and `CacheExpiry.INFINITE` is `False`
    if isinstance(ttl_value, bool) or not isinstance(ttl_value, (int, float)) or ttl_value <= 0:
        return
    interval = max(float(ttl_value), _SWEEP_MIN_INTERVAL_SECONDS)
    # named as the filesystem names it, which is what `_sweep_when_due` asks by
    key = str(filesystem.storage[-1])
    with _cache_dir_lock:
        now = time.monotonic()
        due = _swept_dirs.get(key)
        if due is not None and now < due:
            return
        _swept_dirs[key] = now + interval
    try:
        # a second line rather than the line: the guard above already means this is positive, but
        # fsspec substitutes `self.expiry` for a falsy argument and for an `INFINITE` cache that is
        # the `0` described above, so what reaches it is said rather than left implied
        filesystem.clear_expired_cache(expiry_time=ttl_value)
    except Exception:
        log.debug(f"Failed sweeping expired blobs in {cache_path}", exc_info=True)


def _sweep_when_due(filesystem: _LockedWholeFileCacheFileSystem) -> None:
    """Sweep the directory of a filesystem again if its interval is over: what every download asks (GH-4855).

    The question is a dictionary read and a comparison, with no lock, so a cache hit costs no more than it did. The
    sweep itself is one request's wait (the lock file of the directory, at most `_CACHE_LOCK_TIMEOUT_SECONDS`), once
    an hour or a TTL at the soonest, and skipped where another process holds the lock (`clear_expired_cache`).
    """
    due = _swept_dirs.get(filesystem.storage[-1])
    if due is not None and time.monotonic() < due:
        return
    expiry = filesystem.expiry
    if expiry:
        _sweep_expired_blobs(filesystem, Path(filesystem.storage[-1]), expiry)


#: The `<NAME>` part of a blob directory: a `CacheExpiry` member name, as `resolve_ttl` returns it.
#: Written once and shared by both patterns below, which have to agree about it -- widening one and
#: not the other left a directory that `_BLOB_CACHE_DIR` recognised and `_IDENTITY_CACHE_DIR` did
#: not, so a rotated credential under a TTL whose name carries a digit was never aged out.
_TTL_NAME = r"[A-Z0-9_]+"

#: Any blob directory this module has ever written: `ttl-<NAME>` with an optional hash suffix,
#: under an optional layout prefix (the first layout had none). Matching every layout rather than
#: only the one before this is what makes `_CACHE_LAYOUT_VERSION` self-cleaning: a build reclaims
#: what any other layout wrote, in both directions, so alternating between two versions costs a
#: re-download rather than a directory that neither of them will ever collect.
#:
#: `<NAME>` is a character class rather than the `CacheExpiry` members, deliberately: the directories
#: worth reclaiming are the ones *older* builds wrote, and a TTL one of them had may since have been
#: renamed or removed. So it is written to match any enum member name a build could have produced,
#: which is wider than today's enum and cannot be pinned by a test against it. What a test does pin
#: is the other direction -- that every directory this build writes is one this recognises.
_BLOB_CACHE_DIR = re.compile(rf"^(?:v\d+-)?ttl-{_TTL_NAME}(?:-[0-9a-f]{{8}})?$")

#: A blob directory of the current layout that a *credential* names. The unsuffixed ones are named
#: by every run and their liveness is never in question; these are the only ones that can stop being
#: named while the library goes on working, because the credential they are named for has rotated.
_IDENTITY_CACHE_DIR = re.compile(rf"^{_CACHE_LAYOUT_VERSION}-ttl-{_TTL_NAME}-[0-9a-f]{{8}}$")

#: Touched whenever a directory is named, so that "nothing has asked for this in a month" can be
#: read off it. The blobs cannot answer that themselves: an archive that is read on every run and
#: written on none has file times as old as the day it was fetched.
_CACHE_USE_MARKER = ".last-used"
_UNUSED_CACHE_SECONDS = 30 * 24 * 3600

#: How recently a directory of a superseded layout must have been written to be spared. The default
#: cache dir is shared by every install for a user, so an older version may be running beside this
#: one -- a `restapi` container, another venv -- with a download in flight into the directory this
#: is about to remove. One that is genuinely in use has blobs written into it within the hour;
#: anything older is not being written to by anyone, and waiting a month to reclaim it would defeat
#: the point of reclaiming it at all.
_SUPERSEDED_GRACE_SECONDS = 3600

#: Stands in for a credential in headers that `_credential_headers` could not read. A constant, so
#: that such a caller gets one directory rather than a new one per process, and eight hex digits so
#: that it is aged out like any other directory a credential names.
_UNREADABLE_IDENTITY = hashlib.sha256(b"unreadable credential headers").hexdigest()[:8]

_reclaim_done: set[Path] = set()


def _is_superseded_layout(name: str) -> bool:
    """Whether this is a blob directory of some layout other than the one in use.

    No key this build can produce names one, so nothing can reach it to expire it -- which is the
    whole of why it is removed rather than left to a TTL.
    """
    return bool(_BLOB_CACHE_DIR.match(name)) and not name.startswith(f"{_CACHE_LAYOUT_VERSION}-")


def _mark_cache_dir_used(cache_path: Path) -> None:
    """Record that something asked for this directory, which is what keeps it from being reclaimed."""
    try:
        (cache_path / _CACHE_USE_MARKER).touch()
    except OSError:
        log.debug(f"Failed marking {cache_path} as used", exc_info=True)


def _last_used(directory: Path) -> float:
    """When this directory was last named.

    A directory with no marker counts as just used, not as never used. `_mark_cache_dir_used` is
    best-effort -- a read-only or full cache dir logs and carries on -- and the directory's own
    mtime is exactly the lie the marker exists to correct: a fully cached archive read on every run
    and written on none is a month old the day after it is fetched. So a missing marker is answered
    the same way an unreadable one is, and the directory is kept.
    """
    marker = directory / _CACHE_USE_MARKER
    try:
        return marker.stat().st_mtime
    except OSError:
        return time.time()


def _written_before(directory: Path, cutoff: float) -> bool:
    """Whether nothing has been written into this directory since `cutoff`.

    Read off the directory's own mtime, which is the right question for a layout no build of this
    version writes: what matters is whether some *other* build is writing into it right now.
    """
    try:
        return directory.stat().st_mtime < cutoff
    except OSError:
        return False


def _reclaim_unreachable_cache_dirs(fsspec_root: Path, keep: Path) -> None:
    """Remove blob directories nothing can reach any more.

    Runs once per cache root per process, and is best-effort throughout: a directory that cannot be
    removed is not a reason to fail the download that happened to trigger the sweep. Two kinds go,
    and neither holds anything that is not re-downloadable:

    * **An earlier `_cache_path` layout.** Nothing can expire these, because the key that named them
      cannot be produced by this version at all. Until `_cache_path` stopped hashing transport
      settings the User-Agent carried the version number, so every release left a full set behind:
      one developer machine held 129 directories under 98 distinct hashes and 4.3 GB in all, of
      which 115 MB was reachable (GH-1959).
    * **A credential that has rotated.** `_identity_suffix` names a directory for the credential it
      was fetched with, and Met Office mints a three-day JWT -- so that provider renames its
      directory twice a week and would otherwise leave the previous one behind for good. Aged out
      by the marker rather than by the blobs' own file times, and only ever for a directory a
      credential names: the shared ones are named on every run, and reclaiming one for looking idle
      would throw away the main cache.

    Args:
        fsspec_root: The `fsspec` directory under the cache dir that blob directories live in.
        keep: The directory the caller is about to use, never removed however it looks.

    Note:
        The caller holds `_cache_dir_lock`: this deletes directories whose metadata another thread
        may be in the middle of opening.

    """
    if fsspec_root in _reclaim_done:
        return
    _reclaim_done.add(fsspec_root)

    try:
        entries = [d for d in fsspec_root.iterdir() if d.is_dir() and d != keep]
    except OSError:
        log.debug(f"Failed listing {fsspec_root} for unreachable cache directories", exc_info=True)
        return

    now = time.time()
    idle_cutoff = now - _UNUSED_CACHE_SECONDS
    superseded_cutoff = now - _SUPERSEDED_GRACE_SECONDS
    stale = [
        directory
        for directory in entries
        if (_is_superseded_layout(directory.name) and _written_before(directory, superseded_cutoff))
        or (_IDENTITY_CACHE_DIR.match(directory.name) and _last_used(directory) < idle_cutoff)
    ]

    reclaimed = 0
    removed = 0
    for directory in stale:
        # in its own `try`, and before nothing: it is walked for a log line, and a file vanishing
        # mid-walk -- a concurrent process, fsspec writing -- used to take the `rmtree` with it and
        # leave the one directory that is actually being churned as the one never reclaimed. Cheap
        # enough to keep: blobs are few and large, so 4.3 GB is under 5000 files and a quarter of a
        # second
        try:
            reclaimed += sum(f.stat().st_size for f in directory.rglob("*") if f.is_file())
        except OSError:
            log.debug(f"Failed sizing unreachable cache directory {directory}", exc_info=True)
        # not while a process of this version is in the middle of something in it: the lock is tried, never waited for,
        # and a directory that is held is somebody's and is left (the next run that finds it idle tries again)
        with _locked_across_processes(directory, otherwise="the directory is left alone", wait=0) as free:
            if not free:
                continue
            try:
                shutil.rmtree(directory)
            except OSError:
                log.debug(f"Failed removing unreachable cache directory {directory}", exc_info=True)
                continue
            # the file the processes that shared it took turns on, while it is held: nobody names this directory any
            # more. Where the platform refuses to remove a file that is locked (Windows) it stays until the lock is let
            # go, where `filelock` removes it
            with contextlib.suppress(OSError):
                _lock_file_of(directory).unlink(missing_ok=True)
        removed += 1
    if removed:
        # what went, not what was considered: the sweep that removes nothing because every `rmtree`
        # failed used to report the whole list as reclaimed
        log.info(f"Reclaimed {reclaimed / 1e6:.1f} MB from {removed} unreachable cache directories in {fsspec_root}")


#: What is added to a blob's name for the file that keeps the `Last-Modified` it came with (GH-2567)
_SIDECAR_SUFFIX = ".lm"


def _sidecar_of(blob: Path) -> Path:
    """Name the file beside a cached blob that holds the date the source gave it."""
    return blob.with_name(blob.name + _SIDECAR_SUFFIX)


def _write_sidecar(
    blob: Path,
    last_modified: dt.datetime | None,
    written: os.stat_result,
    validators: _Validators | None = None,
) -> None:
    """Keep the `Last-Modified` a blob arrived with beside it, bound to the blob by its size and modification time.

    The date cannot live in fsspec's own metadata record: its save merges a record into the one on disk and keeps the
    disk's own fields, so the date of a copy fetched anew over an expired one would be the old copy's. A file of its own
    is replaced whole, with the blob it describes. It says which blob that is: the size and the modification time of
    the file as it was written (a rename keeps both), so that a blob another process put there since, or a copy cached
    before dates were kept, is a blob it does not describe. A fetch whose response gave no date writes the record with
    a null date: the copy has no date, and the record says it was made by a version that kept them
    (`_has_sidecar_record`), which is what tells it from a copy made before. Never raises: a date lost is a null, not a
    failed download. A replace that Windows refuses, because another process holds the sidecar open, is asked again
    after the pauses of `_ask_again` (GH-3632) before the date is given up, and each try checks the blob again. Those
    pauses, under a second in all, hold the lock of the cache directory, which the check needs, and the lock
    file with it.

    Written only if the blob is still the file `written` describes: of two fetches that replace the blob one after the
    other, the one that comes later may write its sidecar first, and the earlier one then finds a blob that is not its
    own and leaves the sidecar of the other where it is.

    The check and the replace are one step against the other processes that share the directory (GH-3634): between a
    check and a replace outside their lock another process could rename its blob there and write its sidecar, and the
    replace would bury that record under one of a blob that is gone, so that the copy loses its date and counts as
    undated (fetched once more). So the caller holds the lock file of the directory (`_locked_across_processes`) around
    the call, the hold it took for the rename of the blob and the row, and this takes none of its own: a second turn in
    the queue for every download, with `_cache_dir_lock` held through the wait, is a cost every cache miss of the
    process would share. Where that hold did not get the lock the call is made all the same, as it was before there
    was a lock to hold: a date is skipped only where it was lost before, never because the lock was busy. This takes
    `_cache_dir_lock` itself, for the threads of this process.
    """
    sidecar = _sidecar_of(blob)
    temp = sidecar.with_name(f"{sidecar.name}.{uuid.uuid4().hex}.tmp")
    try:
        with _cache_dir_lock:
            record = {
                "last_modified": None if last_modified is None else last_modified.isoformat(),
                "size": written.st_size,
                "mtime_ns": written.st_mtime_ns,
            }
            if validators is not None:
                record |= {
                    "ino": written.st_ino,
                    "etag": validators.etag,
                    "modified": validators.modified,
                    "origin": validators.origin,
                }
            temp.write_text(json.dumps(record), encoding="utf-8")

            def replace_if_still_described() -> None:
                # asked again with each try: another process may have put its blob there, and its record, since the
                # one before, and a late replace of this record would overwrite the record of the blob that is there
                current = blob.stat()
                if (current.st_size, current.st_mtime_ns) == (written.st_size, written.st_mtime_ns):
                    os.replace(temp, sidecar)  # noqa: PTH105

            _ask_again(replace_if_still_described, sidecar)
    except OSError:
        log.debug(f"Failed keeping the date of {blob}", exc_info=True)
    finally:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)


def _sidecar_record(blob: Path) -> dict | None:
    """Read the record kept beside a cached blob: `None` for a blob with no sidecar, or one it does not describe.

    A read that Windows refuses, because another process is replacing the sidecar, is asked again (`_ask_again`,
    GH-3632) before it counts as no record, which with `refetch_undated` would fetch the copy once more.
    """
    try:
        sidecar = _sidecar_of(blob)
        record = json.loads(_ask_again(lambda: sidecar.read_text(encoding="utf-8"), sidecar))
        written = blob.stat()
        if record["size"] != written.st_size or record["mtime_ns"] != written.st_mtime_ns:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return record


def _has_sidecar_record(blob: Path) -> bool:
    """Tell whether the blob was cached by a version that kept dates: a record of it, with a date or without one."""
    return _sidecar_record(blob) is not None


def _read_sidecar(blob: Path) -> dt.datetime | None:
    """Read the date a cached blob came with: `None` for a blob with no sidecar, or one it does not describe."""
    record = _sidecar_record(blob)
    try:
        value = dt.datetime.fromisoformat(record["last_modified"]) if record else None
    except (ValueError, KeyError, TypeError):
        return None
    return value.astimezone(dt.UTC) if value is not None and value.tzinfo is not None else None


#: How often a read touches the date kept beside a blob (seconds), to say the blob was used (`_note_use`)
_USE_NOTE_SECONDS = 60.0


def _note_use(blob: Path) -> None:
    """Say that a cached blob was read, by touching the date kept beside it, at most once a minute (GH-4904).

    That is what a cache that is held to a size (`util/cache_eviction.py`) goes by to keep what is read: the blob's own
    times are no use, its modification time is what the date is bound to (`_write_sidecar`) and the access time is not
    kept by every file system. The date's file is replaced whole with the blob, so its modification time is never older
    than the blob's, and a blob that has none is as old as its fetch. One `stat` of a hit and a touch once in a while;
    never raises, and a volume that cannot be written to has nothing to say.
    """
    sidecar = _sidecar_of(blob)
    with contextlib.suppress(OSError):
        try:
            if time.time() - sidecar.stat().st_mtime > _USE_NOTE_SECONDS:
                os.utime(sidecar)
        except FileNotFoundError:
            # a copy cached before dates were kept, or whose date could not be written: it is read, and its use has
            # to be told somewhere. An empty file is no record (`_sidecar_record`), as no file is
            if blob.exists():
                sidecar.touch()


def _drop_orphaned_sidecars(directory: Path) -> None:
    """Remove the sidecars whose blob is gone, which is what the sweep of an expired entry leaves of them."""
    try:
        sidecars = list(directory.glob(f"*{_SIDECAR_SUFFIX}"))
    except OSError:
        return
    for sidecar in sidecars:
        with contextlib.suppress(OSError):
            if not sidecar.with_name(sidecar.name.removesuffix(_SIDECAR_SUFFIX)).exists():
                sidecar.unlink(missing_ok=True)


def _written_after(path: Path, moment: float) -> bool:
    """Whether a file was written after `moment` (as `time.time()` has it): False for one that is not there."""
    try:
        return path.stat().st_mtime > moment
    except OSError:
        return False


def _remove_unclaimed_files(directory: Path, rows: dict[str, Any], older_than: float) -> None:
    """Remove the files of a cache directory that no row names and that are older than `older_than` seconds.

    What a sweep that removed the whole directory used to collect: a blob whose row another process's save dropped, the
    `<blob>.<uuid>.tmp` of a fetch that was killed, a `cache-<random>` of a save that was. Left alone are the metadata
    file, the marker, the blobs rows name and their sidecars. Not older than `older_than` or an hour, whichever is
    longer: the file of a fetch in flight moves only when bytes arrive, so a stalled one is older than a short TTL (or a
    timeout longer than it) and another process's sweep must not take it from under the fetch. A removal that fails is
    skipped (Windows refuses one on a file that is open).
    """
    named = {str(detail["fn"]) for detail in rows.values() if isinstance(detail, dict) and "fn" in detail}
    kept = {"cache", _CACHE_USE_MARKER}
    cutoff = time.time() - max(older_than, _SUPERSEDED_GRACE_SECONDS)
    try:
        entries = list(directory.iterdir())
    except OSError:
        return
    for entry in entries:
        name = entry.name
        if name in kept or name in named or name.removesuffix(_SIDECAR_SUFFIX) in named:
            continue
        with contextlib.suppress(OSError):
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink(missing_ok=True)


def _last_modified_registry(filesystem: object) -> dict[str, dt.datetime | None] | None:
    """Give the dict of `Last-Modified` dates that a filesystem, or the one it wraps, keeps for `download_file`."""
    registry = getattr(getattr(filesystem, "fs", filesystem), "last_modified_of", None)
    return registry if isinstance(registry, dict) else None


def _take_last_modified(filesystem: object, url: str) -> dt.datetime | None:
    """Take the date the filesystem noted for the file it just read, once: `None` where it noted none."""
    registry = _last_modified_registry(filesystem)
    return None if registry is None else registry.pop(url, None)


def _metadata_stamp(filesystem: WholeFileCacheFileSystem) -> tuple[int, int, int] | None:
    """Name the state of the metadata file by what the file system says of it: modification time, size, inode.

    `None` for a file that is not there. The inode is in it because a save replaces the file.
    """
    try:
        status = (Path(filesystem.storage[-1]) / "cache").stat()
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size, status.st_ino


def _entry_time(detail: object) -> float:
    """Read when an entry of the metadata was made: 0 for one that says nothing usable, which any other beats."""
    try:
        return float(detail["time"]) if isinstance(detail, dict) else 0.0
    except (KeyError, TypeError, ValueError):
        return 0.0


def _refresh_metadata(filesystem: WholeFileCacheFileSystem) -> None:
    """Bring what a caching filesystem holds up to what the metadata file says now, where that has moved.

    Skipped where the file is the one this filesystem last read or wrote (`_metadata_stamp`, taken by its `load_cache`
    and `save_cache`): a miss on an unchanged file is free, which matters for a directory of tens of thousands of
    entries (the file is megabytes) that is asked about each file before it is fetched. Otherwise the file is read
    and *merged* into what is held, as fsspec's own save merges: an entry only this filesystem holds is kept (another
    process may have written the file from a read older than that entry, and the next save of this filesystem writes
    it back, as it does on a filesystem that never reloaded), and where both hold one the later `time` wins.

    A read that fails leaves the view as it was, which is what a lookup that only asks is to go on with. That is for a
    failure that passes: on Windows the file is not readable while another process replaces it (`PermissionError`). A
    file that is cut short is read as an empty one (`_OneWriteCacheMetadata._load`, GH-4855): the entries held stay.
    """
    try:
        with _cache_dir_lock:
            if filesystem._wd_metadata_stamp == _metadata_stamp(filesystem):  # noqa: SLF001
                return
            held = filesystem._metadata.cached_files[-1]  # noqa: SLF001
            filesystem.load_cache()
            fresh = filesystem._metadata.cached_files[-1]  # noqa: SLF001
            # a record of the file that has no usable `time` counts as 0, so that it never raises once the view is
            # replaced (the stamp would then keep the entries only this filesystem held from being read back)
            for key, detail in held.items():
                if key not in fresh or _entry_time(fresh[key]) < _entry_time(detail):
                    fresh[key] = detail
    except Exception:
        log.debug("Could not read the cache metadata again, keeping what is held", exc_info=True)


def _held_in_view(filesystem: object, url: str) -> Literal[False] | tuple[dict[str, Any], str]:
    """Say whether a caching filesystem's view of the metadata holds a copy of a url, without a reload of its own.

    fsspec's own read of the file after `cache_check` (10 s) can still run inside it. False for a filesystem that does
    not cache.
    """
    if isinstance(filesystem, WholeFileCacheFileSystem):
        return WholeFileCacheFileSystem._check_file(filesystem, url)  # noqa: SLF001
    return False


#: The `json` fsspec writes its metadata with: the standard one, or `ujson` where that is installed
# fsspec binds `json` outside `TYPE_CHECKING`, so that a checker cannot see it
_fsspec_json = _fsspec_cache_metadata.json  # ty: ignore[possibly-missing-attribute]


#: What reading a metadata file that is empty, cut short or not what fsspec writes raises: the decoder's `ValueError`
#: (`JSONDecodeError` and `UnicodeDecodeError` are one), and the `AttributeError` or `TypeError` of a file that is JSON
#: but not a table of entries
_DAMAGED_METADATA = (ValueError, AttributeError, TypeError)

#: How long a line about a cache that is damaged or cannot be written to is not said again for the same file or
#: directory: the many loads of one are one line, and a disk that fills again a week later is another
_TELL_AGAIN_SECONDS = 3600.0

#: The metadata files said to be damaged, and when (`time.monotonic()`)
_damaged_metadata_told: dict[str, float] = {}


def _warn_damaged_metadata(fn: str, error: Exception) -> None:
    """Say once for each file that a cache metadata file could not be read and is taken as empty (GH-4855)."""
    with _cache_dir_lock:
        told = _damaged_metadata_told.get(fn)
        if told is not None and time.monotonic() - told < _TELL_AGAIN_SECONDS:
            return
        _damaged_metadata_told[fn] = time.monotonic()
    log.warning(
        f"The cache metadata {fn} cannot be read ({type(error).__name__}: {error}) and is taken as empty: the files "
        "cached under it are fetched again, and the next save replaces it"
    )


#: The listings stores whose write failed and have been told about, and when (`time.monotonic()`)
_listing_not_stored_told: dict[str, float] = {}
#: The listings databases found locked or busy, each with the time (`time.monotonic()`) until which no `FileDirCache` of
#: the process opens it
_listing_stores_locked: dict[Path, float] = {}
#: Those of them that were tried before their minute was over, to forget a listing, with when the next such try is due
_listing_stores_tried_early: dict[Path, float] = {}
#: The cache roots below which a store has opened in this process, whose file system is one that can lock
_listing_roots_opened: set[Path] = set()
#: How long a retry of one of them waits for the lock (seconds)
_LOCKED_RETRY_TIMEOUT = 1.0
#: The cache directories whose listings store has been said to be locked
_listing_locked_told: set[str] = set()
#: The lock of the tables of what has been told, and no other: it is taken on the thread of the event loop of fsspec,
#: where `_cache_dir_lock` (which a thread holds for the seconds it waits on another process) would stop every download
#: of the process
_listing_told_lock = threading.Lock()
#: When the directory of a cache was last emptied by a pass for want of room, so that a thread after another does not
#: scan the whole cache again (`register`)
_full_pass_asked_until: dict[Path, float] = {}


def _note_listings_locked(location: Path) -> None:
    """Leave the listings database in `location` alone for `_CACHE_UNWRITABLE_SECONDS` (GH-4986)."""
    _listing_stores_locked[location] = time.monotonic() + _CACHE_UNWRITABLE_SECONDS


def _note_listing_not_stored(location: Path | None, error: Exception) -> None:
    """Say once an hour for each cache directory that its listings could not be kept, and go without (GH-4904).

    The write of the store is the only one of the cache that a full disk used to fail the request with
    (`sqlite3.OperationalError`, a 500), where the blobs and the metadata file are answered from the server
    (`_note_cache_unwritable`). Said again after `_TELL_AGAIN_SECONDS`, at debug in between.
    """
    key = str(location)
    if is_busy(error):
        # once for the process: a lock that never works would say it for good (GH-4986)
        with _listing_told_lock:
            first = key not in _listing_locked_told
            _listing_locked_told.add(key)
        if first:
            log.warning(
                f"The listings store in {location} is locked or busy ({type(error).__name__}: {error}): listings are "
                "asked of the server meanwhile and the store is tried again every minute, which is not said again. "
                "Where this does not pass, the file system of the cache directory may not support locking"
            )
        else:
            log.debug(f"The listings store in {location} is still locked or busy: {error}")
        return
    with _listing_told_lock:
        told = _listing_not_stored_told.get(key)
        first = told is None or time.monotonic() - told >= _TELL_AGAIN_SECONDS
        if first:
            _listing_not_stored_told[key] = time.monotonic()
    if first:
        log.warning(
            f"A directory listing could not be kept in {location} ({type(error).__name__}: {error}): listings are "
            "asked of the server each time until it can be written to"
        )
    else:
        log.debug(f"The listings in {location} still cannot be written to: {error}")


class _OneWriteCacheMetadata(CacheMetadata):
    """fsspec's `CacheMetadata`, writing its file with one `dumps` and one write instead of `json.dump` (GH-3485).

    `json.dump` feeds the file the encoder's chunks one by one, which bypasses the C encoder: 122 ms against 33 ms for
    a file of 40000 rows. The saves of the processes sharing a directory take turns now, so the time one takes is the
    time the others wait. The file is the one fsspec writes, byte for byte (`json` is the module fsspec uses, `ujson`
    where it is installed), and written the way fsspec writes it, to a file of its own that replaces the old one
    (`atomic_write`). `tests/util/test_cache_lock.py` holds both to fsspec's `CacheMetadata._save`, and that the
    filesystem uses this class, so that a change in fsspec's way of writing it is a test failure and not a drift.
    """

    #: rows a sweep keeps out of what fsspec expires (`clear_expired_cache`), written with the others
    kept: Mapping[str, Any] = MappingProxyType({})

    def _save(self, metadata_to_save: dict, fn: str) -> None:
        """Write the metadata to `fn`, replacing the file as a whole."""
        text = _fsspec_json.dumps({**self.kept, **metadata_to_save} if self.kept else metadata_to_save)
        with atomic_write(fn, mode="w") as f:
            f.write(text)

    def _load(self, fn: str) -> dict[str, Any]:
        """Read the metadata file, which is no metadata where it is damaged (GH-4855).

        `atomic_write` does not sync before it replaces the file, so a crash or a power loss can leave one that is empty
        or cut short, and fsspec's read of it is a `JSONDecodeError` that came out of every load and, since a save reads
        the file first, out of every save: the directory failed every download for good, in every process, until
        someone deleted the file. A file that cannot be read holds no copy anyone can name, so it is an empty one, told
        once, and the next save replaces it. The blobs it named are left to the sweep (`_remove_unclaimed_files`).
        """
        try:
            return super()._load(fn)
        except _DAMAGED_METADATA as error:
            _warn_damaged_metadata(fn, error)
            return {}


class _LockedWholeFileCacheFileSystem(WholeFileCacheFileSystem):
    """A `WholeFileCacheFileSystem` that reads and writes its metadata file under `_cache_dir_lock`.

    Overrides every method of fsspec's that reaches the metadata file: `load_cache` and
    `save_cache` are what a download goes through, `pop_from_cache` is how MOSMIX drops a truncated
    run, `clear_expired_cache` is the sweep, and `clear_cache` deletes the file along with the
    blobs. fsspec resolves all five on the class rather than on the instance, so an override here is
    what its own internal calls reach as well. `_check_file`, which fsspec asks the view, is
    overridden to read the file again where the view holds no usable copy (GH-3452).

    `_open` is overridden for another reason: to fetch a missing file without fsspec's `exists`
    probe, and to record it only once it has arrived (GH-2467). It reaches the metadata file through
    `save_cache`, under the lock like every other caller.
    """

    def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        """Build the filesystem, with a metadata that writes its file in one go (`_OneWriteCacheMetadata`).

        fsspec makes the `CacheMetadata` in its own `__init__`, and reads the file with it before this returns; the
        class is changed afterwards, which is all the difference there is: it only overrides how the file is written.
        """
        super().__init__(*args, **kwargs)
        self._metadata.__class__ = _OneWriteCacheMetadata

    def load_cache(self) -> None:
        """Read the metadata file, with no other thread or process in the middle of replacing it.

        A load that does not get the lock file of the directory (another process has held it for the whole timeout,
        or it is in a period of being only tried) does not read the file: it keeps the view it has, which at the first
        load is an empty one. On Windows a read that meets another process's replace is a `PermissionError`, and a
        view that is a little behind costs a fetch again at most, where a read without the lock could cost the
        request. The stamp stays what it was, so that the next miss asks again (`_refresh_metadata`).
        """
        with _locked_across_processes(
            Path(self.storage[-1]), otherwise="the metadata is not read, the view is kept"
        ) as proceed:
            if not proceed:
                self._mkcache()
                # what a first load that was skipped has not set: no stamp (so that the next miss reads) and a view as
                # old as it can be (so that `_check_cache` reads again)
                if not hasattr(self, "_wd_metadata_stamp"):
                    self._wd_metadata_stamp = None
                if not hasattr(self, "last_cache"):
                    self.last_cache = 0.0
                return
            # before the read: a file replaced during it then differs from the stamp, and is read again
            stamp = _metadata_stamp(self)
            # fsspec's own `__init__` loads before `__init__` below could change the class, and a damaged file must be
            # read as the one that tolerates it then too
            self._metadata.__class__ = _OneWriteCacheMetadata
            super().load_cache()
            self._wd_metadata_stamp = stamp

    def save_cache(self) -> None:
        """Read, merge and replace the metadata file, with no other thread or process reading or replacing it.

        The read-merge-write is one step for the lock file of the directory (GH-3485): a row another process saved
        between the read and the replace was lost to it, and on Windows the replace (`os.replace` in fsspec's
        `atomic_write`) is a `PermissionError` while another process has the file open, which a reader in this lock
        does not. Where another process holds the lock past the timeout the save is skipped: the row is not written,
        the entry does not stay in this filesystem's view for long (fsspec reads the file again after `cache_check`),
        the blob stays where it is, and the file is fetched again by whoever needs it next.
        """
        with _locked_across_processes(
            Path(self.storage[-1]), otherwise="the save of the metadata is skipped"
        ) as proceed:
            if not proceed:
                return
            super().save_cache()
            self._wd_metadata_stamp = _metadata_stamp(self)

    def _check_file(
        self, path: str, refetch_before: float | None = None
    ) -> Literal[False] | tuple[dict[str, Any], str]:
        """Say whether the cache holds an unexpired copy of a file, reading the metadata file again where it is not.

        fsspec keeps one filesystem per thread ident and arguments, and an ident is handed out again once its thread
        has ended, so a thread can hold a filesystem that other threads (or processes) have cached into since it last
        read the file: it reads it only when built and after `cache_check` (10 s). Such a view says no to a copy that
        is there, and the file is fetched again (GH-3452). A hit costs nothing more than before; a miss reads the
        file again if it has changed since this filesystem read or wrote it (`_refresh_metadata`). So does a copy
        older than `refetch_before`, which another thread may have fetched again since. The view is asked again once
        it has been refreshed, and also where it was not: another thread on this very filesystem may have moved it
        while this one looked.
        """
        held = super()._check_file(path)
        if held and not (refetch_before is not None and held[0]["time"] < refetch_before):
            return held
        _refresh_metadata(self)
        return super()._check_file(path)

    def pop_from_cache(self, path: str) -> None:
        """Drop one entry from the metadata file, which saves it, and the date kept beside its blob.

        Not skipped where the lock file is held past the timeout: the entry is dropped because its file is no good,
        and keeping it would serve that file again. It is then dropped from the view and its blob removed, and the
        file is not written (fsspec's would read it without the lock): the row that stays in it names a blob that is
        not there, which every filesystem reads as a copy that is not held.
        """
        with _locked_across_processes(
            Path(self.storage[-1]), otherwise="the entry is dropped from the view and the file is not written"
        ) as proceed:
            if not proceed:
                stripped = self._strip_protocol(path)
                held = self._metadata.check_file(stripped, None)
                self._metadata.cached_files[-1].pop(stripped, None)
                self._cache_size = None
                if held:
                    with contextlib.suppress(OSError):
                        _sidecar_of(Path(held[1])).unlink(missing_ok=True)
                    with contextlib.suppress(OSError):
                        Path(held[1]).unlink(missing_ok=True)
                return
            if not self._metadata.check_file(self._strip_protocol(path), None):
                # the copy may be one another thread cached since this view was read, which is then not dropped
                _refresh_metadata(self)
            blob = Path(self.storage[-1]) / self._mapper(self._strip_protocol(path))
            # before the blob, which may not go (Windows: a file that is open): a copy that was dropped is never asked
            # about with its validators again
            with contextlib.suppress(OSError):
                _sidecar_of(blob).unlink(missing_ok=True)
            super().pop_from_cache(path)

    def clear_expired_cache(self, expiry_time: float | None = None) -> None:
        """Drop the expired entries from the metadata file and their blobs and dates, and nothing else (GH-3467).

        fsspec's own sweep removes the whole directory when it ends with no entry in the snapshot it holds, and the
        snapshot of a process that starts on an empty directory is empty whatever the processes that started beside it
        have written since. That took their copies, and the directory from under them: `FileExistsError` where one
        was making it, copies fetched again. So the directory stays. The metadata file is read again first, so that a
        row another process has written since is swept as it is rather than missed. An empty snapshot expires no
        entry, and a snapshot with nothing expired in it is not written back. One with every entry expired is written
        back empty, which fsspec's does not do because it removes the directory. An expired entry that the server can
        still be asked about is not dropped for one more expiry, and at least an hour (`_askable`, GH-5365).

        That removal was also the only thing that collected the files no row names (a blob whose row was lost, the
        `<blob>.<uuid>.tmp` of a fetch that was killed), so those are collected here: the ones older than the expiry
        and than an hour (`_remove_unclaimed_files`), which keeps the file of a fetch that is stalled but not dead.

        The sweep holds the lock file of the directory from the read to the last removal, so that no other process
        saves a row between the read and the write (GH-3485); one that cannot get it within the timeout leaves the
        sweep to the next process, which is what a sweep that did not run costs. A blob whose file was written within
        the expiry is not removed even where its row says it expired: a process that fetches again renames the new
        file onto the blob and saves the row under the same lock (`_open`), so the sweep sees both or neither, except
        where that process did not get the lock in time and went ahead without it, and the old row is then all the
        sweep can see. It is collected by a later sweep if no row comes to name it.
        """
        directory = Path(self.storage[-1])
        with _locked_across_processes(directory, otherwise="the sweep is skipped") as proceed:
            if not proceed:
                return
            self._check_cache()
            # what another process has written since this was read is part of what is swept, not lost to it
            _refresh_metadata(self)
            held = self._metadata.cached_files[-1]
            expiry = expiry_time or self.expiry
            # no expiry is no expiry, as `_check_file` reads it: fsspec's reads a zero as "all of it has expired"
            if not expiry:
                return
            past = {key: detail for key, detail in held.items() if time.time() - _entry_time(detail) > expiry}
            # an expired copy that the server can still be asked about stays for that, for one more term and at least
            # until the next sweep (GH-5365): a copy that nothing asks for again, as of a file named by its time, goes
            over = expiry + max(expiry, _SWEEP_MIN_INTERVAL_SECONDS)
            kept = {
                key: detail
                for key, detail in past.items()
                if time.time() - _entry_time(detail) <= over
                and isinstance(detail, dict)
                and detail.get("fn")
                and _askable(directory / detail["fn"], expiry) is not None
            }
            if len(past) > len(kept):
                # on a copy that is put in the place of the view once it is done (GH-4855): fsspec pops the rows in
                # place, and the sweep now runs while other threads read the view, which `_check_file` does without
                # the lock (`path in cache`, then `cache[path]`)
                swept = _OneWriteCacheMetadata(self._metadata._storage)  # noqa: SLF001
                swept.cached_files = [{key: detail for key, detail in held.items() if key not in kept}]
                # the rows fsspec is not shown go into every file it writes
                swept.kept = kept
                expired = [
                    str(directory / detail["fn"])
                    for key, detail in past.items()
                    if key not in kept and isinstance(detail, dict) and detail.get("fn")
                ]
                try:
                    # fsspec annotates the expiry an int; a float is compared the same
                    expired_blobs, now_empty = swept.clear_expired(expiry)  # ty: ignore[invalid-argument-type]
                except OSError as error:
                    # fsspec saves the file before it gives the blobs back, and a save that fails on a full volume would
                    # leave the blobs that free the room where they are. The rows that name them then name nothing,
                    # which every filesystem reads as a copy that is not held
                    if not _cache_write_failed(error, permission=False):
                        raise
                    log.debug(f"The expired rows of {directory} could not be saved: {error}")
                    expired_blobs, now_empty = expired, False
                self._metadata.cached_files[-1] = {**kept, **swept.cached_files[-1]}
                written_since = time.time() - expiry
                for blob in expired_blobs:
                    if _written_after(Path(blob), written_since):
                        continue
                    # a blob another handle holds open is left to the next sweep (Windows: `PermissionError`)
                    with contextlib.suppress(OSError):
                        Path(blob).unlink(missing_ok=True)
                if now_empty:
                    # `clear_expired` writes the file only when something is left in it. A volume that cannot take it
                    # keeps rows that name blobs which are gone
                    with contextlib.suppress(OSError):
                        swept._save({}, str(directory / "cache"))  # noqa: SLF001
                self._cache_size = None
            _remove_unclaimed_files(directory, self._metadata.cached_files[-1], expiry)
            _drop_orphaned_sidecars(directory)

    def clear_cache(self) -> None:
        """Delete the directory, metadata file and all, and load the empty metadata back.

        Not skipped where the lock file is held past the timeout, because it was asked for. The lock file is beside
        the directory, so it is not deleted with it. The metadata is empty after it whether or not its load got the
        lock: the directory it was read from is gone.
        """
        with _locked_across_processes(Path(self.storage[-1]), otherwise="the cache is cleared without it"):
            super().clear_cache()
            self._metadata.cached_files = [{}]

    def _open(self, path: str, mode: str = "rb", **kwargs) -> object:  # noqa: ANN003, C901
        """Open the cached copy of a file, fetching it first when the cache does not hold one.

        fsspec's own `_open` asks the remote filesystem whether the file `exists` before fetching
        it, and HTTP's `exists` answers `False` for any status of 400 or above and for a refused
        connection. A 503 or a server that is down then came back as the `FileNotFoundError` a
        404 raises, and `download_file` reported a missing file for a failure (GH-2467). Fetched
        straight away instead, the error is the one the download met: `FileNotFoundError` for a
        404, which HTTP's `get_file` raises itself, and the aiohttp error for anything else. A cache
        miss also costs one GET rather than two.

        The entry is recorded once the whole body has arrived, where fsspec records it first. A
        download that fails before the body neither refreshes an expired entry nor touches the blob
        behind it, and one that aiohttp sees cut short leaves no entry claiming a fresh copy of what
        it wrote for a retry to read back. The body is written to a file of its own and renamed onto
        the blob once whole, so a concurrent fetch of the same file never finds it half-written and
        a failed one removes what it wrote (GH-2493).

        The copy fetched is the one opened, rather than handing back to fsspec's `_open` to find it
        again: if it had gone in between, that would probe and record-first all over.
        """
        if "r" not in mode or "+" in mode:
            # writing goes through fsspec's own temporary file; wetterdienst only ever reads
            return super()._open(path, mode=mode, **kwargs)
        # what a read of a copy that a cache held to a size has taken from it since it was found is asked again with
        # (GH-4904): `evicted` is that second ask, which is the last
        evicted = kwargs.pop("evicted", False)
        asked_with = dict(kwargs)
        # the ceiling `download_file` was given, for the fetch below; the filesystem holds the default
        fetch_kwargs = {"max_bytes": kwargs.pop("max_bytes")} if "max_bytes" in kwargs else {}
        # a live bar to count a fetch on (`_SizeGuard`); a copy that is held is not counted
        if "progress" in kwargs:
            fetch_kwargs["progress"] = kwargs.pop("progress")
        # the time (as `time.time()` has it) before which a copy is no longer the file: a copy made earlier is fetched
        # again, and is replaced only once the new one is whole, so that a fetch that fails leaves it where it was
        refetch_before = kwargs.pop("refetch_before", None)
        # a copy that no version which kept dates made (it has no record of one, not even of a missing date) is fetched
        # again, once: the new one has the record
        refetch_undated = kwargs.pop("refetch_undated", False)
        # that `download_file` has just asked `_check_file`, which reads the metadata file again where it finds no
        # usable copy: asking it again here would be the cost of a big directory a second time. Anyone else who opens
        # a file (the reader of a forecast does) has not asked
        checked = kwargs.pop("checked", False)
        # where a miss is fetched from, for a copy that is kept under a name that is no address (`download_file`)
        fetch_url = kwargs.pop("fetch_url", None)
        path = self._strip_protocol(path)
        cached = super()._check_file(path) if checked else self._check_file(path, refetch_before)
        held = cached
        if cached:
            _note_use(Path(cached[1]))
        if cached and refetch_before is not None and cached[0]["time"] < refetch_before:
            cached = False
        if cached and refetch_undated and not _has_sidecar_record(Path(cached[1])):
            cached = False
        if held and not cached:
            # a copy that is to be replaced is still the one a caller falls back to where the new one does not arrive:
            # it is noted as used while the new body arrives, so that a pass of the cache limit leaves it however long
            # that takes (GH-4973). Between two pieces of a body no more than the client's timeout goes by
            fetch_kwargs["in_use"] = Path(held[1])
        # where the date of what is read is left for `download_file` (`_take_last_modified`): on the filesystem this
        # one wraps, because an attribute of this one is not found where `__getattribute__` answers for the wrapped
        registry = _last_modified_registry(self)
        if cached:
            _, blob = cached
            if registry is not None:
                _remember_last_modified(registry, path, _read_sidecar(Path(blob)))
            _note_use(Path(blob))
        else:
            _fetched.from_server = True
            blob = str(Path(self.storage[-1]) / self._mapper(path))
            miss = _Miss(self, path, blob, fetch_url, registry, fetch_kwargs, refetch_before)
            body = _fetch_once(miss, (refetch_before, refetch_undated))
            if body is not None:
                return body
        try:
            return _open_blob(Path(blob), mode)
        except FileNotFoundError:
            # a cache that is held to a size (GH-4904) has taken the copy since it was found or fetched (a pass that
            # checked it before it was replaced, where this process did not get the lock file): it is fetched again,
            # once, and the second ask is the last. The 404 of the server is no error of this block (`get_file`)
            if evicted:
                raise
            log.debug(f"{blob} was removed after it was found, fetching {path} again")
            return self._open(path, mode, **asked_with, evicted=True)


def _asked_as(filesystem: Any) -> str | None:  # noqa: ANN401
    """Name everything a request of a filesystem is made with, None where it cannot be told: then nobody shares.

    Every header and client argument, not only what names a credential: two that differ in any never share a download.
    """
    try:
        told: dict[str, object] = {
            name: {key: _stable_repr(value) for key, value in (getattr(filesystem, name) or {}).items()}
            for name in ("client_kwargs", "kwargs")
        }
        told["certifi"] = filesystem._use_certifi  # noqa: SLF001
        return hashlib.sha256(json.dumps(told, sort_keys=True).encode()).hexdigest()
    except Exception:  # noqa: BLE001
        return None


@dataclass(frozen=True)
class _Miss:
    """A file the cache does not hold, with where and how it is fetched."""

    filesystem: _LockedWholeFileCacheFileSystem
    path: str
    blob: str
    fetch_url: str | None
    registry: dict[str, dt.datetime | None] | None
    fetch_kwargs: dict[str, Any] = field(repr=False)
    refetch_before: float | None = None


@dataclass(frozen=True)
class _Held:
    """A copy the server is asked about: its blob, the file it was when asked, and what it is asked with."""

    blob: Path
    identity: tuple[int, int, int]
    validators: _Validators


def _identity_of(blob: Path) -> tuple[int, int, int]:
    status = blob.stat()
    return status.st_size, status.st_mtime_ns, status.st_ino


def _askable(blob: Path, term: float) -> _Held | None:
    """Give what a cached copy can be asked about with, None where it is to be downloaded in full.

    The validators are those in the record beside the blob, which is written in the same hold of the lock as the blob
    is put there and says which file it describes: by size, time and inode, so that validators are never read for
    other bytes than theirs. None too once the body is older than `_REVALIDATE_SECONDS` and two of the `term`s (the
    ttl) of its cache, whichever is longer.
    """
    record = _sidecar_record(blob)
    if record is None:
        return None
    try:
        identity = _identity_of(blob)
        # all of it against one look at the file, which may have been replaced since the record was read
        if (record["size"], record["mtime_ns"], record.get("ino")) != identity:
            return None
        if time.time() - identity[1] / 1e9 > max(_REVALIDATE_SECONDS, 2 * term):
            return None
        etag, modified, origin = record.get("etag"), record.get("modified"), record["origin"]
    except (OSError, KeyError):
        return None
    validators = _Validators(etag=etag, modified=modified, origin=origin)
    if not all(isinstance(value, str) for value in validators.headers.values()) or not validators.headers:
        return None
    return _Held(blob, identity, validators)


def _held_to_ask_about(
    filesystem: _LockedWholeFileCacheFileSystem, path: str, refetch_before: float | None
) -> _Held | None:
    """Find the copy of a file that the cache holds, expired, and can ask the server about (GH-5365).

    A copy that is older than `refetch_before` is known not to be the file, and one with no row, which is what a drop
    leaves, is no copy.
    """
    try:
        row = filesystem._metadata.check_file(path, None)  # noqa: SLF001
        if not row or (refetch_before is not None and row[0]["time"] < refetch_before):
            return None
        return _askable(Path(row[1]), filesystem.expiry or 0)
    except Exception:
        log.debug("Could not look for a copy to ask about", exc_info=True)
        return None


def _speaks_of_another(got: _Got, asked: _Validators) -> bool:
    """Tell whether a `304` names another file than the one asked about, whatever its status says.

    Another `ETag` does. So does another date where there was no `ETag` to match: a server answers `304` to any date at
    or before the one asked with, and so also where an older file has been put back.
    """
    etag = None if got.validators is None else got.validators.etag
    if asked.etag is not None:
        return etag is not None and etag.removeprefix("W/") != asked.etag.removeprefix("W/")
    return got.last_modified is not None and got.last_modified != parse_http_date(asked.modified)


def _renew(filesystem: _LockedWholeFileCacheFileSystem, path: str, held: _Held, got: _Got, asked_at: float) -> bool:
    """Start the term of a copy anew after a `304`, False where that answer does not speak for the copy any more.

    It does not where the copy has been dropped, replaced or removed while the server was asked, or has lost what it was
    asked with (a drop that the cooldown kept), or where the answer came from another address than the copy did. The
    term begins when the server was asked.
    """
    if got.origin != held.validators.origin or _speaks_of_another(got, held.validators):
        return False
    directory = Path(filesystem.storage[-1])
    with _locked_across_processes(directory, otherwise="the term of the copy is not renewed") as proceed:
        _refresh_metadata(filesystem)
        row = filesystem._metadata.check_file(path, None)  # noqa: SLF001
        if not row or _askable(held.blob, filesystem.expiry or 0) != held:
            return False
        # in this filesystem's view also where the lock was not got and nothing is written
        filesystem._metadata.cached_files[-1][path]["time"] = asked_at  # noqa: SLF001
        if proceed:
            if got.last_modified is not None and got.last_modified != _read_sidecar(held.blob):
                # the same bytes with a date that has moved (the same content stored again): the new date is theirs
                new = got.validators or held.validators
                merged = _Validators(new.etag or held.validators.etag, new.modified, held.validators.origin)
                _write_sidecar(held.blob, got.last_modified, held.blob.stat(), merged)
            try:
                filesystem.save_cache()
            except OSError as error:
                # the copy is current and is read; only its new term is not written down. A full volume is noted, and
                # nothing else is raised: the fetch would take it for a volume that cannot be written and ask again
                if _cache_write_failed(error, permission=False):
                    _note_cache_unwritable(directory, error)
                else:
                    log.debug(f"Could not save the new term in {directory}: {error}")
    _fetched.unchanged = True
    log.info(f"{_without_url_secrets(path)} is unchanged at the source, its cached copy is kept")
    return True


def _fetch_once(miss: _Miss, refetch: tuple[float | None, bool]) -> BytesIO | None:
    """Fetch a file into the cache, or wait for the fetch of it that another thread is at (GH-4902).

    Gives None where the copy is at `blob`, and the body where the cache could not take it. The blob names the cache
    directory, and so the credential and how long it is held; a reader that opens the filesystem itself, as the one of a
    forecast does, shares with `download_file`.
    """
    filesystem, path, blob, registry = miss.filesystem, miss.path, miss.blob, miss.registry
    asked = _asked_as(filesystem.fs)
    key = (
        None
        if asked is None or host_breaker.shut(miss.fetch_url or path)
        else ("blob", asked, blob, path, miss.fetch_url, miss.fetch_kwargs.get("max_bytes"), refetch)
    )

    def fetch() -> tuple[bytes | None, dt.datetime | None, bool]:
        body = _fetch_blob(miss)
        if body is None:
            return None, None, getattr(_fetched, "unchanged", False)
        return body.getvalue(), None if registry is None else registry.get(path), False

    (payload, last_modified, unchanged), shared = single_flight.downloads.run(
        key, fetch, wait=MAX_DOWNLOAD_SECONDS + 60
    )
    if not shared:
        return None if payload is None else BytesIO(payload)
    _fetched.unchanged = unchanged
    if payload is not None:
        _note_bypass(path)
        if registry is not None:
            _remember_last_modified(registry, path, last_modified)
        return BytesIO(payload)
    # the copy just fetched is at the blob, however old the time it was begun makes it by now: not asked whether it has
    # expired, which a download longer than the TTL would have. One that is gone since is fetched again by `_open`
    # this thread's view of the metadata file was not read since, and says whether the cache holds a copy of what is
    # read now (`_held_in_view`)
    _refresh_metadata(filesystem)
    if registry is not None:
        _remember_last_modified(registry, path, _read_sidecar(Path(blob)))
    return None


def _get_or_renew(miss: _Miss, origin: str, temp: str) -> tuple[_Got | None, float] | None:
    """Download a file to `temp`, asking first whether the copy that is held has changed (GH-5365).

    None where it has not, and its term has started anew. Else what was met and when the body was asked for.
    """
    filesystem = miss.filesystem
    # a host that states a limit may make this one wait (`util.host_rate`): before the copy is looked at, and the time
    # of the body is taken after it
    host_rate.wait(origin)
    # the copy is as old as its body is, which the server began to send when this was asked for: a body that takes a
    # while to arrive holds what the file was at the start of it, not at the end (fsspec stamps the entry when the fetch
    # is over)
    started = time.time()
    held = _held_to_ask_about(filesystem, miss.path, miss.refetch_before)
    if held is None:
        return filesystem.fs.get_file(origin, temp, **miss.fetch_kwargs), started
    # noted as used, so that a pass of the cache limit leaves it while the server is asked and while a new body arrives
    _note_use(held.blob)
    got = filesystem.fs.get_file(
        origin, temp, **{**miss.fetch_kwargs, "in_use": held.blob}, conditional=held.validators
    )
    if not got.not_modified:
        return got, started
    if _renew(filesystem, miss.path, held, got, started):
        if miss.registry is not None:
            _remember_last_modified(miss.registry, miss.path, _read_sidecar(held.blob))
        return None
    # the copy the server spoke of is not there any more, or the answer is another address's: the whole file, once
    host_rate.wait(origin)
    started = time.time()
    return filesystem.fs.get_file(origin, temp, **miss.fetch_kwargs), started


def _fetch_blob(miss: _Miss) -> BytesIO | None:
    """Fetch a file from the server into the cache, for `_LockedWholeFileCacheFileSystem._open`.

    Gives None where the copy is at `blob`, and the body where the cache could not take it. A function and not a method:
    the class's `__getattribute__` hands any method name fsspec does not list to the wrapped filesystem, which has no
    such method.

    `_mkcache` again, as fsspec does before its fetch: a sweep elsewhere may have removed the directory since
    `_check_file` made it.
    """
    filesystem, path, blob, registry = miss.filesystem, miss.path, miss.blob, miss.registry
    fetch_url, fetch_kwargs = miss.fetch_url, miss.fetch_kwargs
    # said by `_renew` alone, and of this fetch alone
    _fetched.unchanged = False
    filesystem._mkcache()  # noqa: SLF001
    # a file of its own beside the blob, renamed onto it once the body is whole: a fetch of
    # the same url in another thread or process never sees this one's half-written file,
    # and a body that fails part-way leaves nothing behind (GH-2493)
    temp = f"{blob}.{uuid.uuid4().hex}.tmp"
    try:
        origin = path if fetch_url is None else fetch_url
        directory = Path(filesystem.storage[-1])
        if time.monotonic() < _cache_dirs_unwritable_until.get(directory, 0.0):
            return _read_without_cache(filesystem, path, origin, registry, fetch_kwargs)
        try:
            answered = _get_or_renew(miss, origin, temp)
            if answered is None:
                return None
            got, started = answered
        except OSError as error:
            # the server answered and the volume could not take the body: the answer is the file all the same
            # (GH-4855). What is the server's own (a 404, a reset) is not a failure of the volume
            if not _cache_write_failed(error):
                raise
            _note_cache_unwritable(directory, error)
            return _read_without_cache(filesystem, path, origin, registry, fetch_kwargs)
        # the date this fetch brought, and the file as written, which is what names the blob it becomes
        last_modified = None if registry is None else registry.get(origin)
        if registry is not None and origin != path:
            # noted by the address it came from, where `download_file` takes it by the name of the copy
            registry.pop(origin, None)
            _remember_last_modified(registry, path, last_modified)
        written = Path(temp).stat()
        # the rename onto the blob and the row that names it are one step for the lock file of the directory
        # (GH-3485): a sweep of another process that reads the old row between the two would delete the new
        # file, and the row saved next would then name nothing. The lock is for these two and not for the
        # download, which is over. The date kept beside the blob is written in the same hold. Where the lock
        # is not got in time the rename is done all the same, as before the lock, and the sweep's check of
        # the file's time is what protects it; the date is written too
        with _locked_across_processes(
            Path(filesystem.storage[-1]),
            otherwise="the rename goes ahead without it, the row is not saved, the date is written without it",
        ):
            try:
                os.replace(temp, blob)  # noqa: PTH105
            except PermissionError:
                # Windows refuses to replace a blob another handle holds open. That blob is a
                # whole copy, put there by the same kind of rename, so it is left alone and
                # this read is served from the file just fetched, in memory because that file
                # cannot be removed while open. No entry is recorded: it would call the blob,
                # which still holds the older copy, fresh, so the next read fetches again
                log.debug(f"Could not replace {blob}, serving {path} from the fetched copy", exc_info=True)
                # `open` has turned a text mode into a binary one by now and wraps the handle itself
                return BytesIO(Path(temp).read_bytes())
            # the record and its save as one step for the lock: a thread that reads the metadata file again
            # replaces what the filesystem holds, and keeps the entries it held only after that, so one that
            # came between the record and the line that sets its time would find the entry missing (a
            # filesystem used by more than one thread: the reader of a forecast moves threads)
            filesystem._make_local_details(path)  # noqa: SLF001
            filesystem._metadata.cached_files[-1][path]["time"] = started  # noqa: SLF001
            try:
                filesystem.save_cache()
            except OSError as error:
                # the blob is in place and is read; only its row could not be written, which costs a fetch
                # again for whoever needs it next (the metadata file is the one that did not fit)
                if not _cache_write_failed(error, permission=False):
                    raise
                _note_cache_unwritable(directory, error)
            # after the entry: a copy is dated once the cache holds it. Written whether or not this fetch had
            # a date, so that a copy fetched anew over an older one does not keep the older one's. In the same
            # hold, so that the check of the blob and the replace of its sidecar are one step against the other
            # processes too (GH-3634), and the row and the date are published together
            _write_sidecar(Path(blob), last_modified, written, None if got is None else got.validators)
        cache_eviction.note_written(directory.parent, cache_eviction.disk_bytes_of(Path(blob)))
    finally:
        # best effort: an unlink that fails must not replace the bytes in hand or the error
        # the download met, which is what the caller's status and retry go by
        with contextlib.suppress(OSError):
            Path(temp).unlink(missing_ok=True)
    return None


#: Whether the read this thread has just made fetched the file, which `download_file` cannot tell from what it asked
#: before the read (`from_server`)
_fetched = threading.local()

#: The urls this thread has read without the cache and `download_file` has not taken yet (`_took_bypass`)
_bypassed = threading.local()


def _took_bypass(filesystem: object, url: str) -> bool:
    """Say whether the file this thread has just read was read without the cache, which the read says only to this.

    Asked by the name the filesystem keeps a copy under, which is the one the note is made by (a url that ends in `/`
    is kept without it). Asked once before the read as well, to forget a note that no read took: a body that was refused
    after it was read, or a reader that opens the file itself and never asks.
    """
    urls: set[str] = getattr(_bypassed, "urls", set())
    key = filesystem._strip_protocol(url) if isinstance(filesystem, WholeFileCacheFileSystem) else url  # noqa: SLF001
    if key not in urls:
        return False
    urls.discard(key)
    return True


#: How many urls a thread keeps a note of: a reader that opens files itself never takes them, while a volume stays full
_BYPASS_NOTES = 256


def _read_without_cache(
    filesystem: WholeFileCacheFileSystem,
    path: str,
    origin: str,
    registry: dict[str, dt.datetime | None] | None,
    fetch_kwargs: dict[str, Any],
) -> BytesIO:
    """Read a file from the server into memory, for a cache directory that cannot take it (GH-4855).

    The same request as the fetch into the cache (`max_bytes` and the time of a download included), with the date the
    server gave left for `download_file` under the name of the copy, as the fetch leaves it. Nothing is written and
    nothing recorded. A function and not a method: the filesystem hands a method name fsspec does not list to the
    filesystem it wraps.

    The request is made again: the body that did not fit streamed to the file for as long as it did, and is not in
    memory. A file that fails near its end costs the bytes twice, and a second request that the server refuses (a 429)
    is raised as it is, for a read the first had answered.
    """
    host_rate.wait(origin)
    payload = filesystem.fs.cat_file(origin, **fetch_kwargs)
    # a copy this was asked to fetch again (`refetch_before`, `refetch_undated`) stays in the view of the filesystem,
    # and `download_file` would date the body by it (`cached_at`): it is told that this one is not held
    _note_bypass(path)
    if registry is not None and origin != path:
        _remember_last_modified(registry, path, registry.pop(origin, None))
    return BytesIO(payload)


def _note_bypass(path: str) -> None:
    """Note that this thread's read of a file was not from the cache (`_took_bypass`)."""
    urls: set[str] = getattr(_bypassed, "urls", set())
    if len(urls) >= _BYPASS_NOTES:
        urls.clear()
    urls.add(path)
    _bypassed.urls = urls


def _cache_write_failed(error: OSError, *, permission: bool = True) -> bool:
    """Whether an `OSError` is the volume of the cache refusing a write: full, over its quota or size limit, read-only.

    By the error number, which a 404 (`FileNotFoundError(url)`) or a reset connection does not carry. But a failure of
    the connection does carry one that is the same number: aiohttp's `ClientConnectorCertificateError` and the
    `ssl.SSLError` under it have the code of the TLS failure as `errno`, which is 1, `EPERM`, and a connection that a
    firewall refuses is `EPERM` or `EACCES` too. So an error of the client or of TLS or of the connection is never the
    volume's, whatever its number is. `permission` is whether `EACCES` and `EPERM` count: for a directory one may not
    write into, not for a file that Windows holds open for a moment (the save of the metadata file).
    """
    if isinstance(error, (ClientError, ssl.SSLError, ConnectionError, TimeoutError)):
        return False
    return error.errno in (_CACHE_WRITE_ERRNOS if permission else _CACHE_VOLUME_ERRNOS)


#: The error numbers of a volume that is full: no space, over the quota, over the size limit of the process, read-only
_CACHE_VOLUME_ERRNOS = frozenset(
    code for code in (errno.ENOSPC, getattr(errno, "EDQUOT", None), errno.EFBIG, errno.EROFS) if code is not None
)

#: Those of a volume that cannot take the body of a download: the above, and not allowed to write into the directory
_CACHE_WRITE_ERRNOS = _CACHE_VOLUME_ERRNOS | {errno.EACCES, errno.EPERM}

#: How long after a write that failed (`_note_cache_unwritable`) a directory is not written to, so that every miss in
#: the meantime reads its file without the cache at once, and does not stream the body to the disk to fail at its end
_CACHE_UNWRITABLE_SECONDS = 60.0

#: The directories a write failed in, until when (`time.monotonic()`)
_cache_dirs_unwritable_until: dict[Path, float] = {}

#: The directories a write failed in for want of room, until when (`time.monotonic()`)
_cache_dirs_full_until: dict[Path, float] = {}


def cache_volume_is_full(cache_dir: Path) -> bool:
    """Tell whether a write under the cache directory failed for want of room within the last minute (GH-4904).

    What a probe that writes a byte does not find: a volume with a few megabytes left takes the byte and not the file.
    """
    root = Path(cache_dir) / "fsspec"
    now = time.monotonic()
    return any(
        until > now and directory.is_relative_to(root) for directory, until in list(_cache_dirs_full_until.items())
    )


#: The directories that have been told about, and when (`time.monotonic()`)
_cache_unwritable_told: dict[Path, float] = {}


def _note_cache_unwritable(directory: Path, error: OSError | sqlite3.OperationalError) -> None:
    """Remember that the cache directory could not be written to, and say so once for it (GH-4855)."""
    _cache_dirs_unwritable_until[directory] = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
    if _volume_is_full(error):
        # the volume has no room: `GET /ready` says so for as long as the writes fail (`cache_volume_is_full`), and
        # what the limit lets go is taken at the next download that asks, where the growth of the cache would not
        # (a download that is read without it counts nothing)
        _cache_dirs_full_until[directory] = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
        cache_eviction.pass_wanted(directory.parent)
    with _cache_dir_lock:
        told = _cache_unwritable_told.get(directory)
        first = told is None or time.monotonic() - told >= _TELL_AGAIN_SECONDS
        if first:
            _cache_unwritable_told[directory] = time.monotonic()
    if first:
        reason = getattr(error, "strerror", None) or error
        log.warning(
            f"The cache directory {directory} cannot be written to ({reason}): files "
            "are read without it, and fetched again each time, until it can (tried again after "
            f"{_CACHE_UNWRITABLE_SECONDS:.0f} s)"
        )
    else:
        log.debug(f"The cache directory {directory} still cannot be written to: {error}")


#: How long a read of a blob or of its sidecar, or the replace of a sidecar, waits, one pause after another, for a
#: replace by another process to be over (GH-3630, GH-3632): under a second in all. A rename onto a file takes a
#: moment; a refusal that outlasts these is raised again for the blob (a permission the file really lacks, which the
#: caller then sees) and given up for a sidecar (the date is lost, or the copy counts as undated).
_REFUSED_PAUSES = (0.01, 0.02, 0.05, 0.1, 0.2, 0.4)


def _ask_again(call: Callable[[], _T], path: Path) -> _T:
    """Call `call`, again after each of `_REFUSED_PAUSES` where it raises `PermissionError` (GH-3632).

    `path` is the file the call uses, named in the log. On Windows a file that another process is `os.replace`-ing onto
    is not openable or readable for a moment (the old one is delete-pending), and a file another process holds open is
    not replaceable: a `PermissionError`, which is a sharing violation there. The file is a whole copy before and after
    the rename, so the call is asked again after a short pause. The wait takes no lock of its own: a read waits
    unlocked, as it does not take turns with the writers, while the replace of a sidecar waits under the lock of the
    cache directory its caller holds. A refusal that stays is raised as it was, so that a file that cannot be used at
    all is not waited on for long, and any other error is raised at once.
    """
    for pause in _REFUSED_PAUSES:
        try:
            return call()
        except PermissionError:
            log.debug(f"Refused {path}, trying again in {pause} s", exc_info=True)
            time.sleep(pause)
    return call()


def _open_blob(blob: Path, mode: str) -> IO:
    """Open a cached blob for reading, again a few times where the open is refused (GH-3630): see `_ask_again`."""
    return _ask_again(lambda: blob.open(mode), blob)


def _check_cache_dir_writable(cache_path: Path) -> None:
    """Make `cache_path` and write a file into it, which is removed again.

    fsspec makes the directory when it builds a caching filesystem and would only meet an unusable
    one at the first download, as a failed request; this meets it where it can be answered. Kept
    apart from the building, so that a fault of fsspec's own (loading the metadata file) is not
    taken for one of the directory.

    Raises:
        OSError: If `cache_path` cannot be created or written to.

    """
    make_private_dir(cache_path)
    with tempfile.TemporaryFile(dir=cache_path):
        pass


def _take_the_room_the_limit_gives(cache_dir: Path, real_cache_dir: Path) -> None:
    """Make the room the limit gives where the directory of a cache cannot be written to for want of it (GH-4904).

    This is how a process that starts on a full disk gets its room back. It is made before and outside the lock of the
    cache directories, as a pass of a cache far over its limit takes seconds, which the lock would hold for every other
    thread (the lock of one directory is let go between the batches, and this one, an `RLock`, would not be). The pass
    is asked once a minute for a directory, not by each thread that finds it full.
    """
    if not (limit := cache_limit(cache_dir)):
        return
    try:
        _check_cache_dir_writable(real_cache_dir)
    except _CACHE_DIR_ERRORS as error:
        if _volume_is_full(error):
            _ask_for_a_pass(real_cache_dir.parent, limit)


def _ask_for_a_pass(root: Path, limit: int) -> None:
    """Make the pass a cache with no room asks for, once a minute for `root` (`cache_dir/fsspec`), not each thread's."""
    if time.monotonic() < _full_pass_asked_until.get(root, 0.0):
        return
    _full_pass_asked_until[root] = time.monotonic() + _CACHE_UNWRITABLE_SECONDS
    cache_eviction.evict_when_asked(root, limit)


class NetworkFilesystemManager:
    """Manage multiple FSSPEC instances keyed by cache expiration time.

    Each thread gets its own set of filesystem instances to avoid thread-safety
    issues with WholeFileCacheFileSystem's in-memory metadata cache.
    """

    _thread_local: ClassVar[threading.local] = threading.local()

    @classmethod
    def _get_filesystems(cls) -> dict[str, HTTPFileSystem | WholeFileCacheFileSystem]:
        """Return the per-thread filesystem registry."""
        if not hasattr(cls._thread_local, "filesystems"):
            cls._thread_local.filesystems = {}
        return cls._thread_local.filesystems

    @staticmethod
    def _registry_key(
        cache_dir: Path,
        cache_expiry: CacheExpiry,
        client_kwargs: dict | None,
        *,
        cache_disable: bool,
        use_certifi: bool,
    ) -> str:
        """Name a filesystem by everything `register` builds it from.

        Everything, because `register` runs only for a key that is new -- so whatever the key
        leaves out, the first caller in a thread decides for every later one. `cache_dir`,
        `cache_disable` and `use_certifi` were all left out. `CacheExpiry.METAINDEX` being an alias
        of `TWELVE_HOURS`, any earlier metaindex download from any provider was enough to leave a
        caching filesystem under that key, and a later request made with caching disabled, or
        against a different `WD_CACHE_DIR`, was then served by it (GH-1947).

        This names the instance in memory and nothing on disk. Where the blobs live is
        `_cache_path`, and the two answer different questions: an instance is separated by
        everything it is *built* from, a blob only by what changes the bytes a server sends back.
        `use_certifi` and a timeout are the clearest case -- they decide how the request is made and
        nothing about what comes back, so they name an instance and must not name a directory.
        """
        ttl_name, _ = NetworkFilesystemManager.resolve_ttl(cache_expiry)
        parts = [
            # through `resolve_ttl`, as `_cache_path` reads it: the two agree today only because
            # that function returns the name verbatim, and a key that reads an input its own way is
            # how this drifted in the first place
            f"ttl-{ttl_name}",
            NetworkFilesystemManager._client_kwargs_suffix(client_kwargs),
            f"-dir-{hashlib.sha256(str(cache_dir).encode()).hexdigest()[:8]}",
            "-nocache" if cache_disable else "",
            "-certifi" if use_certifi else "",
        ]
        return "".join(parts)

    @staticmethod
    def _cache_path(cache_dir: Path, cache_expiry: CacheExpiry, client_kwargs: dict | None) -> Path:
        """Where the blobs for this TTL live.

        Separated by the TTL, and by *who is asking* -- never by how the asking is done. This used
        to hash the whole of `client_kwargs`, which mixes the two: an `Authorization` header decides
        what a server sends back, where a timeout, a proxy and a User-Agent decide nothing about it.
        The default User-Agent carries the version number, so the directory was renamed by every
        release and the cache re-downloaded from empty; nothing reads the old name again and, until
        `_reclaim_unreachable_cache_dirs`, nothing removed it either (GH-1959).
        """
        ttl_name, _ = NetworkFilesystemManager.resolve_ttl(cache_expiry)
        suffix = NetworkFilesystemManager._identity_suffix(client_kwargs)
        return Path(cache_dir) / "fsspec" / f"{_CACHE_LAYOUT_VERSION}-ttl-{ttl_name}{suffix}"

    @staticmethod
    def _client_kwargs_suffix(client_kwargs: dict | None) -> str:
        """Return a short stable hash suffix that distinguishes different client_kwargs.

        Through `_header_value`, one level in, so that two secrets do not hash alike: `str()` of a
        dict of `SecretStr` renders every one of them as `**********`. This key names the filesystem
        *instance*, and `register` runs only for a key that is new -- so a collision here hands the
        second caller the first caller's filesystem, built with the first caller's `Authorization`
        header (GH-1947). That is worse than the cache directory collision it also caused.
        """
        if not client_kwargs:
            return ""
        try:
            serialized = json.dumps(
                {key: _stable_repr(value) for key, value in sorted(client_kwargs.items())},
                sort_keys=True,
            )
            return "-" + hashlib.sha256(serialized.encode()).hexdigest()[:8]
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _identity_suffix(client_kwargs: dict | None) -> str:
        """Name the credential these kwargs carry, and nothing else about them.

        Empty for an unauthenticated request, which is most of them: the DWD and every other open
        provider then share one directory per TTL whose name never moves. Two different API keys
        still get two directories, because a body fetched with one is not a body the other may be
        handed back.

        A credential that rotates -- Met Office mints a three-day JWT -- renames the directory with
        it, and the previous one is left holding blobs nothing will ask for again. Keying on the
        long-lived credential instead would spare that, but `Settings.auth` is not visible from
        here; so the cost is paid and then collected, by `_reclaim_unreachable_cache_dirs`, rather
        than left to accumulate. Sharing one directory between two keys is the one thing not on
        offer: every provider here authenticates rather than selects with its credential, but a
        cache is a bad place to bet on that staying true.
        """
        carried = _credential_headers(client_kwargs)
        if carried is None:
            # headers in a shape this cannot read. Never the shared directory: returning "" here
            # would file an authenticated body exactly where an unauthenticated request looks for
            # one. A directory of its own, the same one every time, is the safe answer
            return f"-{_UNREADABLE_IDENTITY}"
        varying = {name: value for name, value in carried.items() if name not in _CACHE_NEUTRAL_HEADERS}
        if not varying:
            return ""
        return "-" + hashlib.sha256(json.dumps(varying, sort_keys=True).encode()).hexdigest()[:8]

    @staticmethod
    def resolve_ttl(cache_expiry: CacheExpiry) -> tuple[str, float | int | Literal[False]]:
        """Resolve the cache expiration time.

        Args:
            cache_expiry: The cache expiration time.

        Returns:
            The cache expiration time as name and value.

        """
        return cache_expiry.name, cache_expiry.value

    @classmethod
    def register(
        cls,
        cache_dir: Path,
        cache_expiry: CacheExpiry = CacheExpiry.NO_CACHE,
        client_kwargs: dict | None = None,
        *,
        cache_disable: bool,
        use_certifi: bool = False,
    ) -> HTTPFileSystem | WholeFileCacheFileSystem:
        """Register a new filesystem instance for a given cache expiration time.

        Args:
            cache_dir: The cache directory to use for the filesystem.
            cache_expiry: The cache expiration time.
            client_kwargs: Additional keyword arguments for the client.
            cache_disable: If True, the cache is disabled.
            use_certifi: If True, use certifi certificate bundle instead of system certificates.

        Returns:
            The filesystem, which is the plain HTTP one and is not registered where the cache directory is on a volume
            that has no room and cannot be made (GH-4904): the next request asks again.

        """
        _, ttl_value = cls.resolve_ttl(cache_expiry)
        key = cls._registry_key(
            cache_dir, cache_expiry, client_kwargs, cache_disable=cache_disable, use_certifi=use_certifi
        )
        fs = HTTPFileSystem(
            use_listings_cache=False,
            client_kwargs=client_kwargs,
            listings_expiry_time=0.0,  # not relevant for the download of files
            # inert while use_listings_cache is False, but keeps the listings cache out of the
            # platformdirs fallback location should it ever be enabled here
            listings_cache_location=cache_dir,
            use_certifi=use_certifi,
        )

        if cache_disable or cache_expiry == CacheExpiry.NO_CACHE:
            filesystem_effective = fs
        else:
            # the directory that failed once is not tried again: its stand-in is named from here on
            real_cache_dir = cls._cache_path(_effective_cache_dir(cache_dir), cache_expiry, client_kwargs)
            # built inside the lock, not merely tidied inside it: building reads this directory's
            # metadata file, and the sweep and the reclaim below delete metadata files. On POSIX an
            # unlink leaves an open handle readable and this was invisible; on Windows the builder
            # gets `PermissionError` from fsspec's `CacheMetadata._load`
            _take_the_room_the_limit_gives(cache_dir, real_cache_dir)
            with _cache_dir_lock:
                try:
                    _check_cache_dir_writable(real_cache_dir)
                except _CACHE_DIR_ERRORS as error:
                    if _volume_is_full(error):
                        # a volume that has no room is no directory that cannot be used: the process does not move to
                        # a temporary one for good (GH-4904). A directory that is there is used (its reads work and
                        # its writes are answered as they fail, `_note_cache_unwritable`), and one that cannot be
                        # made is read without, for this request, and asked again by the next
                        asked_lately = time.monotonic() < _cache_dirs_unwritable_until.get(real_cache_dir, 0.0)
                        if asked_lately and not real_cache_dir.is_dir():
                            # a directory that cannot be made was found so within the minute: not asked again and
                            # again for every download
                            return fs
                        if not real_cache_dir.is_dir():
                            with contextlib.suppress(OSError):
                                make_private_dir(real_cache_dir)
                        if not real_cache_dir.is_dir():
                            _note_cache_unwritable(real_cache_dir, error)
                            return fs
                    else:
                        real_cache_dir = cls._cache_path(
                            _fallback_cache_dir(cache_dir, error), cache_expiry, client_kwargs
                        )
                        _check_cache_dir_writable(real_cache_dir)
                filesystem_effective = _LockedWholeFileCacheFileSystem(
                    fs=fs,
                    cache_storage=str(real_cache_dir),
                    expiry_time=int(ttl_value),
                )
                # the tidying is before the registry assignment below, and none of it able to raise: a
                # cache that cannot be tidied must still be a cache that can be read.
                #
                # The mark goes after the sweep. The order no longer matters much: the sweep used to remove the
                # whole directory and the marker with it (GH-3467), and a missing marker counts as a directory
                # just used (`_last_used`), so that was never the way a live cache was reclaimed
                _sweep_expired_blobs(filesystem_effective, real_cache_dir, ttl_value)
                _mark_cache_dir_used(real_cache_dir)
                _reclaim_unreachable_cache_dirs(real_cache_dir.parent, keep=real_cache_dir)
        cls._get_filesystems()[key] = filesystem_effective
        return filesystem_effective

    @classmethod
    def get(
        cls,
        cache_dir: Path,
        cache_expiry: CacheExpiry = CacheExpiry.NO_CACHE,
        client_kwargs: dict | None = None,
        *,
        cache_disable: bool,
        use_certifi: bool = False,
    ) -> HTTPFileSystem | WholeFileCacheFileSystem:
        """Get a filesystem instance for a given cache expiration time.

        Args:
            cache_dir: The cache directory to use for the filesystem.
            cache_expiry: The cache expiration time.
            client_kwargs: Additional keyword arguments for the client.
            cache_disable: If True, the cache is disabled
            use_certifi: If True, use certifi certificate bundle instead of system certificates.

        Returns:
            The filesystem instance.

        """
        key = cls._registry_key(
            cache_dir, cache_expiry, client_kwargs, cache_disable=cache_disable, use_certifi=use_certifi
        )
        filesystem = cls._get_filesystems().get(key)
        if filesystem is None:
            filesystem = cls.register(
                cache_dir=cache_dir,
                cache_expiry=cache_expiry,
                client_kwargs=client_kwargs,
                cache_disable=cache_disable,
                use_certifi=use_certifi,
            )
        if isinstance(filesystem, _LockedWholeFileCacheFileSystem):
            _sweep_when_due(filesystem)
            if limit := cache_limit(cache_dir):
                cache_eviction.evict_when_due(Path(filesystem.storage[-1]).parent, limit)
        return filesystem


#: The ``reason`` of an ``ssl.SSLError`` that a server throws now and then and does not throw twice in a row.
#: Not ``SSLV3_ALERT_HANDSHAKE_FAILURE``: a server with no cipher in common, or one that wants a client
#: certificate, sends it on every attempt, and asking again only waits for the same answer.
_TRANSIENT_TLS_REASONS = frozenset(
    {
        # the peer answered the ClientHello with something that is no TLS: a load balancer or a web tier
        # that is restarting or overloaded
        "WRONG_VERSION_NUMBER",
        # a session-resumption ticket the server no longer honours
        "INVALID_SESSION_ID",
        # alerts that say the server failed, not that it refuses the client or its certificate
        "SSLV3_ALERT_UNEXPECTED_MESSAGE",
        "SSLV3_ALERT_BAD_RECORD_MAC",
        "TLSV1_ALERT_INTERNAL_ERROR",
    },
)


def _is_transient_tls_failure(error: BaseException) -> bool:
    """Whether a TLS failure is a handshake hiccup of the server, which asking again can get past (GH-3533).

    A failure that arrives as the aiohttp ``ClientSSLError`` is read by the ``ssl.SSLError`` underneath.
    What it says is decided by its type and its ``reason``, which OpenSSL sets, not by its message:

    - never a certificate that does not verify (``ssl.SSLCertVerificationError``, which is also
      ``ssl.CertificateError``): an untrusted, expired or self-signed certificate or a name that does not
      match is the same on every attempt, and it is a matter of configuration or of security that a retry
      must not mask (GH-2618);
    - an ``ssl.SSLError`` whose ``reason`` is one of ``_TRANSIENT_TLS_REASONS``: the web server of
      ``www.dwd.de`` throws ``WRONG_VERSION_NUMBER`` and ``INVALID_SESSION_ID`` now and then, and answers
      the same request a minute later;
    - a connection cut in the middle of the handshake (``ssl.SSLEOFError``) or closed by the peer
      (``ssl.SSLZeroReturnError``): a blip, as a dropped connection is. Through aiohttp and asyncio a server
      that closes after the ClientHello arrives as a ``ClientConnectorError`` with a ``ConnectionResetError``,
      which is asked again as a dropped connection, so on the paths of this library this branch is not
      reached; it stays as a guard for an ``ssl.SSLError`` that is let out as it is.

    Any other TLS failure is not asked for again: a protocol or a cipher the two cannot agree on (the
    ``SSLV3_ALERT_HANDSHAKE_FAILURE`` of a server with no cipher in common, or one that wants a client
    certificate) is a configuration, and so is a certificate the server refuses to accept.
    """
    if isinstance(error, ClientSSLError):
        error = error.os_error
    if isinstance(error, ssl.SSLCertVerificationError):
        return False
    if isinstance(error, (ssl.SSLEOFError, ssl.SSLZeroReturnError)):
        return True
    return isinstance(error, ssl.SSLError) and getattr(error, "reason", None) in _TRANSIENT_TLS_REASONS


def _worth_retrying(error: Exception) -> bool:
    """Whether a failed post is worth a second attempt.

    A response that arrived is an answer, and a 401 will not become a 200 by asking again -- unless
    the server said the fault was its own. A 502 or a 503 from a token endpoint is a blip, and the
    request that meets it is the one least able to afford failing: a token is minted once every
    three days, and a mint that fails empties a whole query rather than one file of it.

    A 429 is deliberately not retried. The endpoints that rate-limit are rate-limiting a free
    account, and asking again a tenth of a second later is how that gets worse rather than better;
    it comes back as the answer it is, for the caller to report.

    Nor is a TLS failure that is the same on every attempt: a certificate that does not verify, or a
    handshake the two cannot agree on. The same server presents the same certificate, so asking again
    returns the same error after a delay and a retry warning (GH-2618). A handshake that the server
    only fumbled -- a wrong version number, an invalid session id -- is a blip like
    any other and is asked again (``_is_transient_tls_failure``, GH-3533). aiohttp's ``ClientSSLError`` is
    a ``ClientConnectorError``, so it would pass the test for a failed connection below whatever it is;
    the listings raise the ``ssl.SSLError`` underneath, which is none of the exceptions below. Both are
    decided here.
    """
    return _not_asked(error) is None and _is_outage(error)


def _is_outage(error: Exception) -> bool:
    """Whether a failure is the source not answering, one of those that are asked again unless the breaker refused."""
    if isinstance(error, (ClientSSLError, ssl.SSLError)):
        return _is_transient_tls_failure(error)
    # ClientPayloadError is a body that stopped arriving mid-read, which is the same kind of blip
    # as a connection that never carried one -- and it is no subclass of ClientConnectionError
    if isinstance(error, (ClientConnectionError, ClientPayloadError, FSTimeoutError, TimeoutError)):
        return True
    return isinstance(error, ClientResponseError) and error.status >= HTTPStatus.INTERNAL_SERVER_ERROR


def _worth_retrying_download(error: Exception) -> bool:
    """Whether a failed download is worth a second attempt.

    The same answer as for a post, plus the missing file fsspec raises for a 404 -- a file index is
    read minutes before the files it names are fetched, and a listing can race a publication either
    way, so a download asks once more before believing a file is not there.
    """
    return isinstance(error, FileNotFoundError) or _worth_retrying(error)


def _worth_retrying_but_the_missing(error: Exception) -> bool:
    """Give `_worth_retrying_download`'s answer, but for the 404 of the server (`download_file`'s ``retry_missing``).

    Only that one: a `FileNotFoundError` of this machine, a cache file that went while it was written, is asked again.
    """
    return not isinstance(error, RemoteFileNotFoundError) and _worth_retrying_download(error)


def _worth_retrying_listing(error: Exception) -> bool:
    """Whether a failed listing is worth another attempt: the same answer as for a post.

    A connection or a timeout that failed, a body that stopped arriving, a 5xx, a TLS handshake the
    server fumbled. Not a certificate that does not verify (see ``_worth_retrying``), and not what is
    no blip either: a directory that is not there (``FileNotFoundError``), a 4xx, or a programming
    error such as a ``ValueError``, all of which the retry used to repeat as it repeated every
    exception (GH-2618).
    """
    return _worth_retrying(error)


def _scrubbed_connector_error(error: ClientConnectorError) -> ClientConnectorError:
    """Return a connector error with nothing on it that leads to a proxy's credentials.

    The connection key loses the proxy's userinfo and ``proxy_auth``, the traceback goes, and that
    of ``os_error``: a refusing proxy's key names no credentials, so ``_without_proxy_credentials``
    leaves that error's frames alone, and their locals hold ``proxy_auth`` and the encoded
    ``Proxy-Authorization`` header. So does the chain. Plain offline errors lose theirs as well,
    which costs little: the message names the host, and ``os_error`` is still there (GH-2602).
    """
    failure = _without_proxy_credentials(error).with_traceback(None)
    failure.os_error.with_traceback(None)
    failure.__cause__ = None
    failure.__context__ = None
    return failure


def _bare_tls_failure(error: ClientSSLError) -> OSError:
    """Return the ``ssl.SSLError`` under an aiohttp TLS failure, with nothing on it that leads back to ``error``.

    The aiohttp error holds the connection key, which renders the password of a proxy named in
    ``HTTPS_PROXY``, and its traceback frames hold the request as locals. So the traceback is dropped
    and ``__cause__`` and ``__context__`` are cleared. The caller raises the result outside its
    ``except`` block, because raising in it would set ``error`` as ``__context__`` again.
    """
    failure = error.os_error.with_traceback(None)
    failure.__cause__ = None
    failure.__context__ = None
    return failure


#: How often a listing that failed in a way worth asking again is attempted in all.
_LISTING_ATTEMPTS = 3


_T = TypeVar("_T")


def _list_with_retries(list_once: Callable[[], _T], url: str) -> _T:
    """Attempt a listing as often as the policy says, and raise what is left as the error it is.

    The one place both listings go through (GH-3004). A failure the retry asks again for is raised once
    the attempts are used up:

    - a connection that could not be made (``ClientConnectorError``) is a ``NoInternetError``, naming
      the URL (GH-2640);
    - one the server cut or never finished -- a reset, a dropped connection, a body that stopped
      arriving, a timeout, a 5xx -- and an HTTP error status are a ``DownloadError`` naming the URL,
      with the failure as its ``__cause__``, as ``File.raise_if_exception`` raises them for a download
      (GH-2460). ``timed_out`` finds a timeout under it, so the REST API answers a 504 for it;
    - a page that is larger than a download may be (``DownloadRefusedError``, GH-4903) is a ``DownloadError`` too,
      a 502, asked for once.

    A TLS failure -- a certificate that does not verify, a handshake that fails -- is a ``DownloadError``
    too, with the bare ``ssl.SSLError`` as its ``__cause__``, as it is for a download (GH-3099); the REST
    API answers a 502 for it, not a 500. A certificate failure is asked for once, and so is a handshake
    the two cannot agree on; a handshake the server fumbled (``_is_transient_tls_failure``, GH-3533) is
    asked for as often as a reset is.

    Not a ``FileNotFoundError``, which is asked for once and raised as it is, and not a programming
    error. What is raised is raised outside the ``except`` blocks below, so that the aiohttp error is
    no ``__context__`` of it: it holds the connection key, which renders the password of a proxy named
    in ``HTTPS_PROXY``.
    """
    # a listing is not begun for a request whose answer is gone (`util.cancellation`), see `download_file`
    check_cancelled()
    # as `download_file` does: a listing of a slow server keeps nobody else from reading
    done_reading()
    offline: ClientConnectorError | None = None
    failed: Exception | None = None
    try:
        # a retry context rather than a `stamina.retry` decorator: the decorator hands the call's
        # arguments to stamina's retry hook, which attaches them to its log record as
        # `extra["stamina.kwargs"]` -- the live `Settings`, proxy password included, for a handler that
        # serialises a pydantic object by its fields (GH-2904). A context has no arguments to hand over.
        # The same policy as before: stamina's default time budget, `_LISTING_ATTEMPTS` attempts.
        for attempt in stamina.retry_context(on=_worth_retrying_listing, attempts=_LISTING_ATTEMPTS):
            with attempt:
                # a retry is not begun, after its pause, for a request whose answer has gone in the meantime
                check_cancelled()
                return list_once()
    except ClientConnectorError as e:
        offline = e
    except ssl.SSLError as e:
        # the listings raise the bare error under a ``ClientSSLError``; an ``ssl.SSLError`` that
        # fsspec lets out as it is takes the same way
        failed = e
    except Exception as e:
        if not (_is_outage(e) or isinstance(e, (ClientResponseError, RedirectRefusedError, DownloadRefusedError))):
            raise
        failed = e
    if offline is not None:
        raise _no_internet_error(url, offline)
    if failed is not None:
        failure = _download_error(failed, url)
        failure.__cause__ = failed.with_traceback(None)
        raise failure
    msg = "unreachable"
    raise AssertionError(msg)


def list_remote_files_fsspec(
    url: str, settings: Settings, cache_expiry: CacheExpiry = CacheExpiry.FILEINDEX
) -> list[str]:
    """Create a listing of all files of a given path on the server.

    The default ttl with ``CacheExpiry.FILEINDEX`` is "5 minutes".

    Args:
        url: The URL to list files from.
        settings: The settings to use for the listing.
        cache_expiry: The cache expiration time.

    Returns:
        A list of all files on the server, or no files if the directory is not there or is empty: a URL ending in `/`
        that lists as itself alone, and whose page is an index (`Index of`) with no link, as nginx answers for an empty
        directory, is the empty directory. No empty listing is kept in the listings cache, a subdirectory's included
        (a year directory of a tree that is empty today), so the next call sees the directory filled. A URL that does
        not end in `/` and lists as itself is a file, and is returned.

    Raises:
        NoInternetError: If no connection could be made after three attempts (no network, a DNS
            failure, a refusing host), naming the URL, the connection error as its ``__cause__``.
            A directory that is not there is an answer, `[]`; being offline is not (GH-2640).
        DownloadError: If the server answered badly: a connection reset or dropped, a timeout, a
            broken body, an HTTP error status other than 404, or a page that is no index of a directory
            where a directory was asked for (a CDN's error page answered with a 200, a JSON error), naming the
            URL, the failure as its ``__cause__`` (GH-3004). A reset, a timeout, a broken body or a 5xx is asked
            for three times before it is raised, so is a TLS handshake the server fumbled (a wrong version
            number, an invalid session id, GH-3533); a 4xx once. A certificate that does not verify
            is raised at the first attempt, with the ``ssl.SSLError`` as its ``__cause__``: asking
            again would meet the same certificate (GH-3099).

    """
    return _list_with_retries(lambda: _list_files_once(url, settings, cache_expiry), url)


#: how much of the page that stood for a directory is searched for its title, which every index page puts first. The
#: whole page is read (up to the download cap, `MAX_DOWNLOAD_BYTES`): only the search stops here
_INDEX_PAGE_HEAD_BYTES = 65536
#: `Index of /`, as nginx and Apache write the title and the heading of an index page; not `Index of services`
_INDEX_PAGE_TITLE = re.compile(rb"<(?:title|h1)>\s*Index of /", re.IGNORECASE)


def _found_or_empty_directory(url: str, found: list[str] | None, page: bytes | None) -> list[str]:
    """Give what `find` found at a URL, or no file where the URL is a directory with none.

    `found` is None where `find` raised `FileNotFoundError`, and `page` is None where the page of the URL is a 404.

    An empty directory is taken for a file by fsspec: it finds no link on the index page of `/x/`, asks for `/x`, which
    nginx (DWD's server) answers with a 301 to `/x/`, and `find` then lists the directory as the one file it holds,
    because `_isfile` is a GET that answers below 400 (and as nothing at all if that GET fails: a 503, a reset). The
    listing says nothing of a file there: the directory is empty (`[]`; the listings cache stores no empty listing, so
    the next call asks again).

    That holds only if the page of a URL ending in `/` is the index of a directory (`Index of /x/`, which nginx and
    Apache write), whichever way `find` came to list no file: itself as the one file, nothing, or a 404 for `/x`. Any
    other 200 page, a CDN's "503" page with a link to itself elsewhere or a JSON error, is not an empty directory and
    must not read as "no data": it is a `DownloadError` (a 502). A 404 for the page is a directory that is not there,
    `[]`. A URL with no `/` at its end may as well name a file (`/plain.txt` lists itself), and is left as it is.
    """
    if not url.endswith("/") or (found and found != [url]):
        return found or []
    if page is None:
        return []
    if _INDEX_PAGE_TITLE.search(page[:_INDEX_PAGE_HEAD_BYTES]):
        return []
    raise DownloadError(url, "the answer is not the index page of a directory")


def _find_and_read_page(fs: HTTPFileSystem, url: str) -> tuple[list[str] | None, bytes | None]:
    """List a URL, and read its page where the listing leaves it open whether it is an empty directory.

    The page of a URL ending in `/` is read when no file but the URL itself was found (nothing, the URL itself, or a
    `FileNotFoundError` of `find`), which costs one more GET for such a directory. A link of the page to the directory
    itself is no entry: `HTTPFileSystem._ls` leaves it out, so an outage page that links to itself, however the link
    is written, lists nothing and is never stored (GH-3861).
    """
    try:
        found: list[str] | None = fs.find(url, on_error="raise")
    except FileNotFoundError:
        found = None
    if not url.endswith("/") or (found and found != [url]):
        return found, None
    return found, _read_page(fs, url)


def _read_page(fs: HTTPFileSystem, url: str) -> bytes | None:
    """Read the page that stands for a directory (a URL ending in `/`); None for a 404 or a URL that is no directory."""
    if not url.endswith("/"):
        return None
    try:
        return fs.cat_file(url)
    except FileNotFoundError:
        return None


def _is_the_same_directory(name: str, url: str) -> bool:
    """Tell whether an entry that fsspec made of a link is the directory `url` itself, by host and normalised path.

    fsspec joins a relative link to the URL without resolving it: `href=""` and `href="/x/"` and the absolute URL come
    out as `/x/`, `href="./"` as `/x/./` and `href="."` as `/x/.`, and `href="?C=N;O=D"` (an Apache index's sort link)
    as `/x/?C=N;O=D`. All of those are the directory: the path is normalised (`posixpath.normpath`, which drops the
    `.` and the trailing `/`) and the query and the fragment are not compared. A link to a `..`, a file or a
    subdirectory is another path and is not.
    """
    entry_url, own_url = urlsplit(name), urlsplit(url)
    return entry_url.netloc == own_url.netloc and posixpath.normpath(entry_url.path) == posixpath.normpath(own_url.path)


#: the name of a file in a directory as the rest of its URL: no `.` to begin with (`.` and `..` are directories, and
#: `./` is the directory itself), no `/`, and none of the characters `urlsplit` reads as the query, the fragment or
#: drops (`?`, `#`, tab, CR, LF)
_PLAIN_FILE_NAME = re.compile(r"[^./?#\t\r\n][^/?#\t\r\n]*")


def _same_directory_test(url: str) -> Callable[[str], bool]:
    """Give `_is_the_same_directory(name, url)` as a function of the name, for the many names of one listing.

    Same answer for every name and URL (`tests/util/test_same_directory_test.py` holds it to `_is_the_same_directory`
    over names that are made to be the hard cases), at a tenth of the cost for the names a listing is made of: the URL
    is parsed and normalised once, and a name that is the URL, a `/` and a plain file name (`_PLAIN_FILE_NAME`) is
    another path whichever it is, so it is not parsed. Everything else, a `./`, a `?C=N;O=D`, a subdirectory, an
    absolute URL with another spelling, is compared as `_is_the_same_directory` does.
    """
    own_url = urlsplit(url)
    own_netloc = own_url.netloc
    own_path = posixpath.normpath(own_url.path)
    # a directory that is written plainly: with a host and no query or fragment, so that the URL, a `/` and a file is a
    # URL of the same host whose path is the path of the directory and the file
    # a walk asks for a subdirectory without the `/` (`find` of `/x/` lists `/x/1993`), and the names of its files
    # begin with `/x/1993/` all the same, so it is added here (GH-5019)
    prefix = (
        (url if url.endswith("/") else f"{url}/")
        if own_netloc and not own_url.query and not own_url.fragment and "?" not in url
        else None
    )
    if prefix is not None and ("#" in prefix or any(char in prefix for char in "\t\r\n")):
        prefix = None
    size = 0 if prefix is None else len(prefix)

    def is_the_directory(name: str) -> bool:
        if prefix is not None and name.startswith(prefix) and _PLAIN_FILE_NAME.fullmatch(name, size):
            return False
        entry_url = urlsplit(name)
        return entry_url.netloc == own_netloc and posixpath.normpath(entry_url.path) == own_path

    return is_the_directory


def _lists_nothing(url: str, entries: list[dict]) -> bool:
    """Tell whether the listing of a directory (a URL ending in `/`) holds no entry.

    A link of the page to the directory itself is no entry (`HTTPFileSystem._ls` leaves it out, whichever way it is
    written: see `_is_the_same_directory`), so an outage page with a `retry` link to its own URL lists nothing, and so
    does an Apache index of an empty directory, whose sort links (`?C=N;O=D`) are the directory too. A URL that does
    not end in `/` may name a file and is never taken for one that lists nothing.
    """
    return url.endswith("/") and not entries


def _drop_cached_listing(fs: HTTPFileSystem, url: str) -> None:
    """Drop the listing of a URL from the listings cache of a filesystem, as far as the cache lets it.

    Best effort: the listing is gone, or it was not there (`KeyError`), or the cache cannot be written (a store that is
    busy or read-only, `sqlite3.Error`, an `OSError`), which is told in the log and is no failure of the request, that
    has its answer without the cache.
    """
    try:
        del fs.dircache[url]
    except KeyError:
        pass
    except (sqlite3.Error, OSError) as error:
        # a locked store has been told of, once (`_note_listing_not_stored`)
        level = logging.DEBUG if is_busy(error) else logging.WARNING
        log.log(level, f"Could not drop the cached listing of {_without_url_secrets(url)}: {error!r}")


def _ls_and_read_page(fs: HTTPFileSystem, url: str) -> tuple[list[dict], bytes | None]:
    """List a directory, and read its page where it lists nothing, to tell an empty directory from a page that is none.

    As `_find_and_read_page` for the files: the page of a URL ending in `/` is read when `ls` found no entry, which
    costs one more GET for an empty directory. A link of the page to the URL itself is no entry (`HTTPFileSystem._ls`
    leaves it out), so what an outage page lists is never stored, and the directory the server has once it is back is
    not hidden behind it for the `cache_expiry` (GH-3861). A directory that is not there raises `FileNotFoundError`,
    as it always did, and a listing with entries reads no second page.
    """
    entries = fs.ls(url, detail=True)
    if not _lists_nothing(url, entries):
        return entries, None
    return entries, _read_page(fs, url)


def _entries_or_empty_directory(url: str, entries: list[dict], page: bytes | None) -> list[dict]:
    """Give the entries `ls` found at a URL, none where the page is that of an empty directory.

    A directory that lists nothing is an index page with no link (nginx), or a 404 for the page. Any
    other 200 page, a CDN's error page or a JSON error, with a link to itself or none, is not an empty directory and
    must not read as "no entries": it is a `DownloadError`, a 502, as for `list_remote_files_fsspec` (GH-3834). A
    listing with entries is left as it is.
    """
    if not _lists_nothing(url, entries):
        return entries
    _found_or_empty_directory(url, [], page)
    return []


def _list_files_once(url: str, settings: Settings, cache_expiry: CacheExpiry) -> list[str]:
    """Attempt ``list_remote_files_fsspec`` once; the caller asks again where the policy says so."""
    shown = _without_url_secrets(url)
    use_cache = not (settings.cache_disable or cache_expiry is CacheExpiry.NO_CACHE)
    fs = HTTPFileSystem(
        use_listings_cache=use_cache,
        listings_expiry_time=not settings.cache_disable and cache_expiry.value,
        listings_cache_location=settings.cache_dir,
        client_kwargs=settings.fsspec_client_kwargs,
        use_certifi=settings.use_certifi,
    )
    try:
        # `find` walks with `on_error="omit"` by default, which catches `(FileNotFoundError,
        # OSError)` and returns nothing -- and aiohttp's `ClientOSError` is an `OSError`. So a
        # connection reset mid-walk was swallowed inside fsspec, never reached the retry wrapping
        # this call, and arrived at the caller as an empty directory would. Every provider that
        # lists then had to decide what an empty list meant, and none of them could (GH-1947).
        #
        # Raised instead, and the two told apart here: a directory that is not there is an answer,
        # and callers have always had it as `[]`; anything else is a failure to read, which a
        # caller should hear about rather than infer, after the retry around this where it can help
        found, page = _find_and_read_page(fs, url)
    except ClientSSLError as e:
        # a certificate that does not verify, or a TLS protocol failure: the host answered, so this
        # is not being offline, and `[]` would hand the caller an empty directory with no hint of
        # why (see `download_file`, GH-2553). A subclass of `ClientConnectorError`, hence before it.
        # What is raised is the `ssl.SSLError` underneath, as a download stores it: the aiohttp
        # error holds the connection key, which renders the password of a proxy named in
        # `HTTPS_PROXY`, and its traceback frames hold the request as locals. Raised below, outside
        # this block, because raising in it would set the aiohttp error as `__context__`, which
        # `from None` hides from a printed traceback but not from anything that walks the chain
        log.info(f"Failed to list {shown}.")
        tls_failure = _bare_tls_failure(e)
    except ClientConnectorError as e:
        # being offline: a refusing proxy or host, a DNS failure, a reset during the connect. Not an
        # empty directory -- an offline library answered `[]`, which every caller then had to read
        # as a source with no files (GH-2640). Kept as the connector error, scrubbed of a proxy's
        # credentials, so that the retry around this asks again as it does for a download; the
        # caller turns what is left after the last attempt into a `NoInternetError`. Raised below,
        # outside this block, for the reason given above
        tls_failure = _scrubbed_connector_error(e)
    except ClientResponseError as e:
        # an HTTP error status. One that a proxy answered carries the `Proxy-Authorization` header
        # aiohttp built from its credentials in the request info, and the retry around this logs the repr
        # of whatever leaves here, so it is scrubbed before it does (GH-2603)
        raise _without_credentials(e, sent_credentials=False) from None
    else:
        return _found_or_empty_directory(url, found, page)
    # raised, and the retry around this asks again only where `_worth_retrying_listing` says it can
    # help: not for a certificate that does not verify, which is the same on every attempt (GH-2618)
    raise tls_failure


def forget_remote_listing(url: str, settings: Settings, cache_expiry: CacheExpiry) -> None:
    """Drop the listing of a directory from the listings cache, so that the next listing asks the server again.

    For a listing that has files and is still no answer: a directory that holds the files of its stations but not the
    description that goes with them, which DWD uploads next. Kept for the `cache_expiry` of its listing (12 hours for
    the metadata), it would have every request skip the directory long after the server has it whole (GH-3834).
    The `url` and the `cache_expiry` are those the directory was listed with. Nothing happens where no listing is kept
    (the cache is disabled, or the listing is not in it). Best effort: a cache that cannot be opened or written (busy,
    read-only) is told in the log, and the caller goes on, as it has its answer without it.
    """
    if settings.cache_disable or cache_expiry is CacheExpiry.NO_CACHE:
        return
    try:
        fs = HTTPFileSystem(
            use_listings_cache=True,
            listings_expiry_time=cache_expiry.value,
            listings_cache_location=settings.cache_dir,
            client_kwargs=settings.fsspec_client_kwargs,
            use_certifi=settings.use_certifi,
        )
    except (sqlite3.Error, OSError) as error:
        log.warning(f"Could not open the listings cache to drop {_without_url_secrets(url)}: {error!r}")
        return
    _drop_cached_listing(fs, url)


def list_remote_directory_fsspec(
    url: str, settings: Settings, cache_expiry: CacheExpiry = CacheExpiry.FILEINDEX
) -> list[dict]:
    """List the immediate contents (files and subdirectories) of a given path on the server, non-recursively.

    Unlike ``list_remote_files_fsspec``, this does not descend into subdirectories, which is useful for
    servers exposing a deeply nested directory tree where the folder names themselves carry enough
    information (e.g. a date range) to decide which subdirectories are actually worth descending into.

    Args:
        url: The URL to list the contents of.
        settings: The settings to use for the listing.
        cache_expiry: The cache expiration time.

    Returns:
        A list of fsspec detail dicts (with "name" and "type" keys, among others) for each entry.

    Raises:
        NoInternetError: If no connection could be made after three attempts, as for
            ``list_remote_files_fsspec`` (GH-2640).
        DownloadError: If the server answered badly or a TLS check failed, as for
            ``list_remote_files_fsspec`` (GH-3004, GH-3099), or if a URL ending in `/` lists no entry and its page is
            no index of a directory (a CDN's error page answered with a 200, a JSON error), which is no empty
            directory and must not read as no entries. An `Index of` page with no link is `[]` (GH-3834).
        FileNotFoundError: If the directory is not there. Unlike ``list_remote_files_fsspec``, this
            does not return no entries. A missing directory is asked for once.

    """
    return _list_with_retries(lambda: _list_directory_once(url, settings, cache_expiry), url)


def _list_directory_once(url: str, settings: Settings, cache_expiry: CacheExpiry) -> list[dict]:
    """Attempt ``list_remote_directory_fsspec`` once; the caller asks again where the policy says so."""
    shown = _without_url_secrets(url)
    use_cache = not (settings.cache_disable or cache_expiry is CacheExpiry.NO_CACHE)
    fs = HTTPFileSystem(
        use_listings_cache=use_cache,
        listings_expiry_time=not settings.cache_disable and cache_expiry.value,
        listings_cache_location=settings.cache_dir,
        client_kwargs=settings.fsspec_client_kwargs,
        use_certifi=settings.use_certifi,
    )
    failure: OSError
    try:
        entries, page = _ls_and_read_page(fs, url)
    except ClientSSLError as e:
        # as in `list_remote_files_fsspec`: the host answered, so a failing certificate or handshake
        # is raised as the bare `ssl.SSLError` underneath rather than let out as the aiohttp error,
        # whose repr renders the password of a proxy named in `HTTPS_PROXY`. Raised below, outside this
        # block, so `e` is not its `__context__`
        log.info(f"Failed to list {shown}.")
        failure = _bare_tls_failure(e)
    except ClientConnectorError as e:
        # any other connector failure -- a refusing proxy, a DNS failure, a reset during the connect --
        # keeps its type for the retry around this, which treats it as any failure to read, and the
        # caller turns what is left after the last attempt into a `NoInternetError`. Scrubbed of a
        # proxy's credentials (GH-2602). Raised below for the same reason as above
        failure = _scrubbed_connector_error(e)
    except ClientResponseError as e:
        # an HTTP error status, scrubbed as in `list_remote_files_fsspec` (GH-2603)
        raise _without_credentials(e, sent_credentials=False) from None
    else:
        return _entries_or_empty_directory(url, entries, page)
    # raised, and the retry around this asks again only where `_worth_retrying_listing` says it can
    # help: not for a certificate that does not verify, which is the same on every attempt (GH-2618)
    raise failure


#: How long a probe of a provider's credentials may take in all, connecting and reading the answer.
#: A probe is asked while someone waits for a page, so it gives up where a download that is going to
#: be read would not (GH-2564). A total, which a numeric client timeout is not (it bounds each
#: silence, GH-2258): the answer to a probe is a few hundred bytes, so there is no slow link to fail.
PROBE_TIMEOUT_SECONDS = 5
PROBE_TIMEOUT = ClientTimeout(total=PROBE_TIMEOUT_SECONDS)


def silence_timeout(seconds: float) -> ClientTimeout:
    """Give the client timeout of a download that gives up after `seconds` of silence: connecting, and each read.

    Not a total (a slow link may take longer to fetch a large file, as long as it is not silent), as the numeric
    timeout of the client kwargs, which is 30 seconds by default, is not (GH-2258); for a source that is asked first
    and may hang, so that a second source is read in time (`noaa/ghcn` `daily`, GH-4230).

    `connect` as well as `sock_connect`: only `connect` covers the name lookup and the `CONNECT` of an HTTPS proxy
    (GH-5279). It counts a wait for a free pooled connection too, as the default timeout does.
    """
    return ClientTimeout(connect=seconds, sock_connect=seconds, sock_read=seconds)


def _noting_sources(download: Callable[_P, File]) -> Callable[_P, File]:
    """Note each downloaded file where a request asked for its sources (`util.sources`, GH-4802)."""

    @functools.wraps(download)
    def noted(*args: _P.args, **kwargs: _P.kwargs) -> File:
        file = download(*args, **kwargs)
        note_file(file)
        return file

    return noted


@_noting_sources
def download_file(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
    attempts: int = 2,
    max_bytes: int | None = None,
    refetch_before: float | None = None,
    refetch_undated: bool = False,
    fetch_url: str | None = None,
    retry_missing: bool = True,
) -> File:
    """Download a specified file from the server.

    A body is taken up to `util.limits.download_ceiling` (`Settings.max_download_bytes`, 256 MiB unless given, and
    more for the few files that are larger, GH-4903) and a download up to `MAX_DOWNLOAD_SECONDS` in all. The bytes are
    counted as they arrive, after a `Content-Encoding` is undone, so a body that inflates is cut at the ceiling and not
    at its end. One that runs past either is refused, and is stored as the failure of the download: a `DownloadError`
    for the caller of `File.raise_if_exception` (a 502 of the REST API), which is not asked for again, and nothing of
    it stays in the cache. A body that is compressed while the
    name of the file does not say so is refused too, as whatever reads it as a table would inflate it
    without a ceiling.

    Args:
        url: The URL of the file to download.
        cache_dir: The cache directory to use for the filesystem.
        ttl: The cache expiration time.
        client_kwargs: Additional keyword arguments for the client.
        cache_disable: If True, the cache is disabled.
        use_certifi: If True, use certifi certificate bundle instead of system certificates.
        attempts: How often a failure worth retrying is tried. One is a download that is not asked
            again, which a check of a credential wants: it is a question about now, and an answer
            late is worth no more than none.
        max_bytes: The most the body may be, the ceiling of the setting (`util.limits.download_ceiling`) if not given:
            what is lower than that (a file known to be small) or higher (one known to be large) is the caller's to
            say, and the setting does not move it. A body held in the cache is
            returned as it is, whatever its size: the ceiling is for what is fetched.
        refetch_before: A time, as `time.time()` has it, before which a copy held in the cache is fetched again, for a
            file that is known to have changed since. The copy stays where it is until the new one has arrived, so a
            download that fails is a failure and the copy is still held for a call without this to be served from.
        refetch_undated: Whether a copy that no version which kept the date of a download (`File.last_modified`) made is
            fetched again, once. Such a copy has no record of its date beside it, not even of a missing one, where a
            copy made since has one, so the new copy is held for good. Held in the same way as for `refetch_before`.

        fetch_url: The address a copy that is not held is fetched from, where `url` is only the name the copy is kept
            under (the key of the cache, never asked for). For a file whose address is made for the request and is
            gone within the hour, a pre-signed link: kept under a name of its own, the copy is found again by a
            request that has no link yet (`read_cached_copy`). The address is not logged and is in no error, which
            name `url`. Where nothing is cached (`cache_disable`, `NO_CACHE`) the file is fetched from it all the same.
        retry_missing: Whether a 404 is asked again like a failure. Right for an address taken from a listing, which
            may race a publication; False for one the caller builds without a listing, where a file that is not there
            is an answer (GH-5326). A failure worth retrying, a 5xx or a timeout, is retried either way.

    Returns:
        A BytesIO object containing the downloaded file.

    """
    # the answer of the request this is for may be gone (`util.cancellation`): a file is not begun for it. Asked here,
    # before anything is opened, locked or written, and never inside the download, so a file that is begun is finished
    check_cancelled()
    # no request waits for the rows of this one while a file arrives, which may take long: what a reader keeps of the
    # files before is not counted meanwhile (`util.row_claim`)
    done_reading()
    filesystem = NetworkFilesystemManager.get(
        cache_dir=cache_dir,
        cache_expiry=ttl,
        client_kwargs=client_kwargs,
        cache_disable=cache_disable,
        use_certifi=use_certifi,
    )
    # the "about to" marker the info line below used to be, kept at debug because the info line now
    # waits until it knows which it is. Something has to name the url before the cache probe runs:
    # `_mkcache` can raise on a read-only cache dir, no handler below catches that, and for a
    # credentialed request `_without_credentials` drops the traceback -- so without this the caller
    # gets a `PermissionError` naming neither the file nor the request
    # a url is logged without its query: a pre-signed one carries its signature there (GH-3341)
    shown = _without_url_secrets(url)
    log.debug(f"Fetching file {shown}")
    # knmi sends its API key, metno frost its basic auth and metoffice its bearer token this way,
    # and aiohttp merges those headers into the request info it hangs on an error
    sent_credentials = _sends_credentials(client_kwargs)
    named = _Copy(url, cache_dir, ttl, client_kwargs, cache_disable, use_certifi)
    try:
        # a 429 is not asked again: the providers that rate-limit are rate-limiting a free
        # account, and a second request a tenth of a second later is how that gets worse. What is
        # worth asking twice, `_worth_retrying_download` says, and it says the same as a post does.
        # Two attempts and no time budget: stamina's default of 45 seconds would deny the second
        # attempt to a download that streamed for longer than that before failing, and a numeric
        # timeout no longer ends an attempt after that many seconds (GH-2258)
        retried = _worth_retrying_download if retry_missing else _worth_retrying_but_the_missing
        for attempt in stamina.retry_context(on=retried, attempts=attempts, timeout=None):
            with attempt:
                # a retry is not begun, after its pause, for a request whose answer has gone in the meantime. The
                # pause itself is the retry library's and is not cut: a second or so
                check_cancelled()
                try:
                    # asked per attempt and before the read, because reading is what populates the
                    # cache -- and because an attempt that re-downloads after a cached read failed
                    # must not inherit the first attempt's answer. `_check_file` is how
                    # `WholeFileCacheFileSystem` says whether it holds an unexpired copy; a plain
                    # filesystem has no such question and always says no.
                    #
                    # Inside the `try`, because it reaches the disk: `_mkcache` can raise on a
                    # read-only or full cache dir, and an exception escaping here carries a traceback whose frame holds
                    # `client_kwargs` -- the Authorization header -- which is exactly what the handler below drops
                    held = (
                        filesystem._check_file(url, refetch_before)  # noqa: SLF001
                        if isinstance(filesystem, _LockedWholeFileCacheFileSystem)
                        else getattr(filesystem, "_check_file", lambda _url: False)(url)
                    )
                    served_from_cache = (
                        bool(held)
                        and not (refetch_before is not None and held[0]["time"] < refetch_before)
                        and not (refetch_undated and not _has_sidecar_record(Path(held[1])))
                    )
                    # said after the probe rather than before it, because before it this could only
                    # guess -- and it guessed "Downloading" for every cache hit, which is the one
                    # thing a reader of the log could already tell was not happening. Said per
                    # attempt, so a retry that goes to the network after a cached read failed reads
                    # as the two different things it is
                    log.info(
                        f"Reading file {shown} from cache" if served_from_cache else f"Downloading file {shown}",
                    )
                    fetch_kwargs: dict[str, float | str] = _ceiling_kwargs(
                        url if fetch_url is None else fetch_url, cache_dir, max_bytes
                    )
                    if isinstance(filesystem, _LockedWholeFileCacheFileSystem):
                        fetch_kwargs["checked"] = True
                    if refetch_before is not None and isinstance(filesystem, WholeFileCacheFileSystem):
                        fetch_kwargs["refetch_before"] = refetch_before
                    if refetch_undated and isinstance(filesystem, WholeFileCacheFileSystem):
                        fetch_kwargs["refetch_undated"] = True
                    if fetch_url is not None and isinstance(filesystem, WholeFileCacheFileSystem):
                        fetch_kwargs["fetch_url"] = fetch_url
                    # a filesystem that keeps no copy has no name for one: it reads the address
                    read_url = (
                        url if fetch_url is None or isinstance(filesystem, WholeFileCacheFileSystem) else fetch_url
                    )
                    read = partial(_read_once, filesystem, url, read_url, fetch_kwargs, named, held=served_from_cache)
                    answer, _ = single_flight.downloads.run(
                        # a copy that is held is read at once: it neither waits for a download under way nor hands
                        # another what may be dropped by then. A read of it that fetches after all shares in `_open`
                        None
                        if served_from_cache or host_breaker.shut(fetch_url or url)
                        else _flight_key(filesystem, url, read_url, fetch_kwargs),
                        read,
                        wait=MAX_DOWNLOAD_SECONDS + 60,
                    )
                except Exception as e:  # noqa: BLE001 -- re-raised, never swallowed
                    # scrubbed here as well as on the way out, because stamina's retry hook logs
                    # ``repr(caused_by)`` on the first failure -- and that repr renders the request
                    # info, header and all, before any of the handlers below are reached
                    raise _without_credentials(e, sent_credentials=sent_credentials) from None
                log.info(f"Read file {shown} from cache" if answer.from_cache else f"Downloaded file {shown}")
                return File(
                    url=url,
                    # its own, so that one reader's `seek` does not move another's; the bytes are not copied
                    content=_ServedBody(answer.payload, named if answer.cached_at is not None else None, url),
                    status=200,
                    from_cache=answer.from_cache,
                    last_modified=answer.last_modified,
                    cached_at=answer.cached_at,
                )
    except Exception as e:
        failed = _failed_file(url, e, sent_credentials=sent_credentials)
        if failed is None:
            raise
        return failed
    msg = "unreachable"
    raise AssertionError(msg)


@dataclass(frozen=True)
class _Answer:
    """What a read of a file gave, for every `download_file` that waited for it."""

    payload: bytes = field(repr=False)
    from_cache: bool
    last_modified: dt.datetime | None
    #: None where the cache holds no copy of the body
    cached_at: float | None


def _flight_key(
    filesystem: object, url: str, read_url: str, fetch_kwargs: Mapping[str, object]
) -> tuple[object, ...] | None:
    """Give what two downloads must have in common to be one, None for a filesystem that does not say."""
    cached = isinstance(filesystem, WholeFileCacheFileSystem)
    asked = _asked_as(filesystem.fs if cached else filesystem)
    if asked is None:
        return None
    where = filesystem.storage[-1] if cached else None
    return "read", asked, where, url, read_url, tuple(sorted(fetch_kwargs.items()))


def _read_once(
    filesystem: HTTPFileSystem | WholeFileCacheFileSystem,
    url: str,
    read_url: str,
    fetch_kwargs: Mapping[str, object],
    named: _Copy,
    *,
    held: bool,
) -> _Answer:
    """Read a file for `download_file`, from the cache where `held` says it is there."""
    _took_bypass(filesystem, url)
    _fetched.from_server = False
    _fetched.unchanged = False
    # a cache waits where it fetches (`_fetch_blob`), so that a copy it holds costs nothing
    if not isinstance(filesystem, WholeFileCacheFileSystem):
        host_rate.wait(read_url)
    payload = filesystem.cat_file(read_url, **fetch_kwargs)
    _refuse_unannounced_compression_held(filesystem, named, payload)
    # a copy that was there when asked about can be gone, or expired, by the time it is opened (a pass of the cache
    # limit), and the read then fetched it (GH-4971)
    # and one the server said is unchanged was not fetched either
    from_cache = getattr(_fetched, "unchanged", False) or (held and not getattr(_fetched, "from_server", False))
    copy = False if _took_bypass(filesystem, url) else _held_in_view(filesystem, url)
    return _Answer(
        payload=payload,
        from_cache=from_cache,
        last_modified=_take_last_modified(filesystem, read_url),
        cached_at=float(copy[0]["time"]) if copy else None,
    )


def _ceiling_kwargs(url: str, cache_dir: Path, max_bytes: int | None) -> dict[str, float | str]:
    """Give the ceiling a download is made under as the filesystem is told it: nothing where it is the one it holds to.

    The one the caller names, or that of the setting of the cache directory and of the files that are larger than the
    default (`util.limits.download_ceiling`). `MAX_DOWNLOAD_BYTES` is what a filesystem holds a body to when it is not
    told, so it is not said.
    """
    ceiling = download_ceiling(url, cache_dir, MAX_DOWNLOAD_BYTES) if max_bytes is None else max_bytes
    return {} if ceiling == MAX_DOWNLOAD_BYTES else {"max_bytes": ceiling}


def _failed_file(url: str, error: Exception, *, sent_credentials: bool = False) -> File | None:
    """Say what a download that failed with ``error`` stores: the one place that tells a failure by its kind.

    The `File` a failed `download_file` returns, whose `raise_if_exception` raises the `NoInternetError` or
    `DownloadError` of it. A reader that fetches through fsspec itself and not through `download_file` (`KMLReader`)
    asks it too, so that the same failure is the same error whichever of them met it. None for what is no failed
    download: a programming error, which is raised as it is.
    """
    shown = _without_url_secrets(url)
    if isinstance(error, FileNotFoundError):
        log.info(f"Failed to download file {shown}.")
        return File(url=url, content=_without_credentials(error, sent_credentials=sent_credentials), status=404)
    if isinstance(error, FSTimeoutError):
        log.info(f"Failed to download file {shown}.")
        return File(url=url, content=_without_credentials(error, sent_credentials=sent_credentials), status=408)
    if isinstance(error, ClientSSLError):
        # a certificate that does not verify, or a TLS protocol failure such as an alert: the host
        # answered, so this is not being offline. (A connection the server drops mid-handshake is
        # a plain `ClientConnectorError` and stays the offline answer.) A subclass of
        # `ClientConnectorError`, hence before it. What is stored is the `ssl.SSLError` underneath,
        # not `e`: that holds the connection key, which renders the password of a proxy named in
        # `HTTPS_PROXY` in its repr. And it is stored without its traceback, whose frames hold the
        # request -- its headers and the proxy's credentials -- as locals
        log.info(f"Failed to download file {shown}.")
        return File(
            url=url,
            content=error.os_error.with_traceback(None),
            status=500,
        )
    if isinstance(error, ClientConnectorError):
        log.info(f"No internet connection while downloading file {shown}.")
        return File(url=url, content=_no_internet_error(url, error), status=503)
    if isinstance(error, ClientResponseError):
        log.info(f"Failed to download file {shown}.")
        return File(
            url=url,
            content=_without_credentials(error, sent_credentials=sent_credentials),
            status=error.status or 500,
            refusal=_refusal_of(error),
        )
    if isinstance(error, ClientError):
        # ClientPayloadError among them, and every other aiohttp client failure -- a dropped
        # keep-alive connection (ServerDisconnectedError), a reset, too many redirects. Caught as
        # the base class so that none of them leaves by way of a traceback through this frame, where
        # the caller's client kwargs, credentials included, are a local
        log.info(f"Failed to download file {shown}.")
        return File(url=url, content=_without_credentials(error, sent_credentials=sent_credentials), status=500)
    if isinstance(error, TimeoutError):
        # the builtin one, which a whole-request timeout of the client raises as it is (`ServerTimeoutError`, a
        # `ClientError`, is the one above)
        log.info(f"Failed to download file {shown}.")
        return File(url=url, content=_without_credentials(error, sent_credentials=sent_credentials), status=408)
    return None


def cached_copy_is_held(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
) -> bool:
    """Tell whether the cache holds a copy of a url that a download with these arguments would serve.

    Takes the arguments the download was made with, because they name the cache it went to. False where nothing is
    cached (`NO_CACHE`, `cache_disable`) and where the cache cannot be read: never raises.
    """
    try:
        filesystem = NetworkFilesystemManager.get(
            cache_dir=cache_dir,
            cache_expiry=ttl,
            client_kwargs=client_kwargs,
            cache_disable=cache_disable,
            use_certifi=use_certifi,
        )
        found = filesystem._check_file(url) if isinstance(filesystem, WholeFileCacheFileSystem) else None  # noqa: SLF001
        if found:
            # the caller depends on it from here, and a cache held to a size takes what was used least recently
            _note_use(Path(found[1]))
        return bool(found)
    except Exception:  # noqa: BLE001 -- best effort, a copy not seen is a download made
        return False


def read_cached_copy(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
) -> bytes | None:
    """Read the copy `download_file` holds under a name, without a request; None where there is none.

    For a copy kept under a name that is no address (`download_file`'s `fetch_url`), which a caller that needs a
    request to learn the address (a pre-signed link) asks for first, to make that request only on a miss. Takes the
    arguments the download was made with, as `drop_cached_file` does, since they name the cache. Reads the copy as a
    cache hit does, so a copy that has expired is none. None too where nothing is cached (`NO_CACHE`,
    `cache_disable`), where the copy cannot be read, and where the cache cannot be: never raises.
    """
    try:
        filesystem = NetworkFilesystemManager.get(
            cache_dir=cache_dir,
            cache_expiry=ttl,
            client_kwargs=client_kwargs,
            cache_disable=cache_disable,
            use_certifi=use_certifi,
        )
        if not isinstance(filesystem, WholeFileCacheFileSystem):
            return None
        held = filesystem._check_file(url)  # noqa: SLF001
        if not held:
            return None
        with _open_blob(Path(held[1]), "rb") as blob:
            payload = blob.read()
        _note_use(Path(held[1]))
    except Exception:  # noqa: BLE001 -- best effort: a copy not read is a download made
        log.debug("Could not read the cached copy of %s", _without_url_secrets(url), exc_info=False)
        return None
    log.info(f"Read file {_without_url_secrets(url)} from cache")
    return payload


def drop_cached_file(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
    cooldown: bool = True,
) -> bool:
    """Delete the copy `download_file` cached for a url, so that the next call asks the server again.

    For a download that arrived (status 200) but whose body the caller found to be a failure -- a
    provider that reports an error in the body of an HTTP 200. The cache holds such a body for the
    whole `ttl` like any other, and the caller would read the failure back without asking.

    Takes the arguments the download was made with, because they name the cache it went to: a
    different `ttl` or different `client_kwargs` is a different directory. Nothing happens when the
    download was not cached (`NO_CACHE`, `cache_disable`) or when nothing is held for the url. Only
    the cached copy is deleted: fsspec keeps the line in its metadata file, which no longer counts
    as a hit once the copy is gone.

    One copy is deleted once in `_UNREADABLE_COOLDOWN_SECONDS` (GH-5248): a provider that goes on sending a body that
    is no good would else be asked for it by every call, so until then the copy stays and is read. Every drop of a copy
    goes through here, so that no caller has to remember it. `cooldown=False` is for a copy that must never stay:
    AEMET's, where it reports a failure of its own, which is kept no more than a failed status is, or names data that
    cannot be fetched, and for its credential probe, for empty answers of FMI, SNOTEL and KNMI (GH-5406, GH-5407)
    and for a body of LHMT that is no day of observations.

    Tells whether it was tried: False where nothing is cached and where the cooldown holds the copy.
    Never raises: a cache that cannot be written to has not kept the failure either.
    """
    if cache_disable or ttl is CacheExpiry.NO_CACHE:
        return False
    if not cooldown:
        _remove_copy(url, cache_dir, ttl, client_kwargs, use_certifi=use_certifi)
        return True
    now = time.monotonic()
    key = _Copy(url, cache_dir, ttl, client_kwargs, cache_disable, use_certifi).key()
    # held over the removal too: a thread that is refused reads the cache again at once, and must not meet the copy
    # that is about to go
    with _unreadable_lock:
        last = _unreadable_dropped.get(key)
        if last is not None and now - last < _UNREADABLE_COOLDOWN_SECONDS:
            # kept and read, but not asked about once it expires: a `304` would keep what cannot be read
            _forget_validators(url, cache_dir, ttl, client_kwargs, use_certifi=use_certifi)
            return False
        if len(_unreadable_dropped) >= _MAX_REMEMBERED_DROPS:
            _unreadable_dropped.clear()
        _unreadable_dropped[key] = now
        _remove_copy(url, cache_dir, ttl, client_kwargs, use_certifi=use_certifi)
    return True


def _can_be_asked_with(blob: Path) -> bool:
    """Tell whether the record beside a blob holds anything to ask the server with."""
    record = _sidecar_record(blob)
    return record is not None and bool(record.get("etag") or record.get("modified"))


def _forget_validators(
    url: str, cache_dir: Path, ttl: CacheExpiry, client_kwargs: dict | None, *, use_certifi: bool
) -> None:
    """Keep the copy held for a url and its date, and take from it what the server could be asked with."""
    try:
        filesystem = NetworkFilesystemManager.get(
            cache_dir=cache_dir,
            cache_expiry=ttl,
            client_kwargs=client_kwargs,
            cache_disable=False,
            use_certifi=use_certifi,
        )
        if not isinstance(filesystem, _LockedWholeFileCacheFileSystem):
            return
        with _locked_across_processes(Path(filesystem.storage[-1]), otherwise="the record is changed without it"):
            _refresh_metadata(filesystem)
            row = filesystem._metadata.check_file(filesystem._strip_protocol(url), None)  # noqa: SLF001
            if row and _can_be_asked_with(Path(row[1])):
                blob = Path(row[1])
                _write_sidecar(blob, _read_sidecar(blob), blob.stat())
                if _can_be_asked_with(blob):
                    # the record could not be written again (a full volume): without one, at the cost of the date
                    _sidecar_of(blob).unlink()
    except Exception:  # noqa: BLE001 -- best effort, the copy is downloaded in full once it is old enough
        log.debug("Could not forget the validators of %s", _without_url_secrets(url), exc_info=False)


def _remove_copy(url: str, cache_dir: Path, ttl: CacheExpiry, client_kwargs: dict | None, *, use_certifi: bool) -> None:
    """Take the copy held for a url out of its cache, as far as the volume lets."""
    try:
        filesystem = NetworkFilesystemManager.get(
            cache_dir=cache_dir,
            cache_expiry=ttl,
            client_kwargs=client_kwargs,
            cache_disable=False,
            use_certifi=use_certifi,
        )
        if not isinstance(filesystem, WholeFileCacheFileSystem):
            return
        filesystem.pop_from_cache(url)
    except Exception:  # noqa: BLE001 -- best effort, the entry expires on its own
        log.debug("Could not drop %s from the cache", _without_url_secrets(url), exc_info=False)


#: A copy that the cache holds, with what it takes to name it again (`drop_cached_file`). The client kwargs are not in
#: its `repr`: they may hold a credential.
@dataclass(frozen=True)
class _Copy:
    url: str
    cache_dir: Path
    ttl: CacheExpiry
    client_kwargs: dict | None = field(repr=False)
    cache_disable: bool
    use_certifi: bool

    def key(self) -> tuple[str, str, str, str]:
        """Name the copy as the cache does: the directory of its TTL and credential, and its url."""
        identity = NetworkFilesystemManager._identity_suffix(self.client_kwargs)  # noqa: SLF001
        return str(self.cache_dir), self.ttl.name, identity, self.url


@dataclass
class _Read:
    """What a read that asked to be told (`dropping_unreadable_downloads`) has taken of the files so far."""

    last: _Copy | None = None
    """The copy of the body whose bytes a reader took last: None where none was taken yet, and where that body was held
    in no cache (the cache is off, `NO_CACHE`, a volume that is full)."""

    last_body: BytesIO | None = None
    """The body whose bytes were taken last, to tell a change of body from the next take of the same one."""

    bodies: int = 0
    """How often the bytes taken were those of another body than the one before: more than one where the read took more
    than one file."""

    url: str | None = None
    """The address of the body whose bytes were taken last, or of the file a reader named as unreadable."""

    copies: dict[tuple[str, str, str, str], _Copy] = field(default_factory=dict)
    """Every copy whose bytes a reader took, for an answer that is empty as a whole (`drop_downloads_of_the_read`)."""


#: The read that is going on in this context; none where no read asked to be told
_READ: ContextVar[_Read | None] = ContextVar("wetterdienst_read_of_downloads", default=None)


def _took(body: _ServedBody) -> None:
    """Tell the read that is going on, if one asked, that a reader has taken the bytes of a body."""
    read = _READ.get()
    if read is not None:
        if read.last_body is not body:
            read.bodies += 1
            read.last_body = body
        read.last = body.copy
        read.url = body.url
        if body.copy is not None:
            read.copies[body.copy.key()] = body.copy


def _plain_body(payload: bytes, position: int) -> BytesIO:
    """Rebuild the body of a download as the plain `BytesIO` a copy of it is (`_ServedBody.__reduce_ex__`)."""
    body = BytesIO(payload)
    body.seek(position)
    return body


class _ServedBody(BytesIO):
    """The body of a download, which tells the read that is going on when a reader takes its bytes (GH-4957).

    A reader of many files takes the bytes of each as it parses it, so the body that was taken last when a parse fails
    is the file that could not be parsed, whatever order the files were downloaded in (a pool fetches them all before
    the first is read). A reader takes them by `read`, `getvalue`, `getbuffer` or by iterating, which is what polars, a
    zip, gzip, json and lxml do; the size (`File.nbytes`) and a seek are no reading and do not tell.
    """

    def __init__(self, payload: bytes, copy: _Copy | None = None, url: str | None = None) -> None:
        super().__init__(payload)
        self.url = url
        self.copy = copy
        """The copy of the file the cache holds, None where it holds none."""

    def __reduce_ex__(self, protocol: object) -> tuple:
        # a pickle or a deep copy is the bytes alone: `copy` holds the client's settings, credentials among them, and
        # may hold what cannot be pickled (an `SSLContext`). Not a read of the body.
        return _plain_body, (BytesIO.getvalue(self), self.tell())

    def read(self, size: int | None = -1, /) -> bytes:
        _took(self)
        return super().read(size)

    def read1(self, size: int | None = -1, /) -> bytes:
        _took(self)
        return super().read1(size)

    def readline(self, size: int | None = -1, /) -> bytes:
        _took(self)
        return super().readline(size)

    def readlines(self, hint: int | None = None, /) -> list[bytes]:
        _took(self)
        return super().readlines(hint)

    def readinto(self, buffer: Any, /) -> int:  # noqa: ANN401
        _took(self)
        return super().readinto(buffer)

    def readinto1(self, buffer: Any, /) -> int:  # noqa: ANN401
        _took(self)
        return super().readinto1(buffer)

    def getvalue(self) -> bytes:
        _took(self)
        return super().getvalue()

    def getbuffer(self) -> memoryview:
        _took(self)
        return super().getbuffer()

    def __iter__(self) -> Iterator[bytes]:
        _took(self)
        return super().__iter__()

    def __next__(self) -> bytes:
        _took(self)
        return super().__next__()


#: How long a copy that was dropped for a read that failed on it is kept if it fails a read again: a body that is
#: dropped and fetched anew and fails the same way is no corrupt copy but a body the provider sends or a reader that
#: cannot read a good one, and dropping it again would have every request ask the provider for it. Kept, it is served
#: from the cache and fails at no cost to the provider, and dropped once this has passed.
_UNREADABLE_COOLDOWN_SECONDS = 300.0

#: The copies dropped for a read that failed on them, and when (`time.monotonic()`), by `_Copy.key`; at most
#: `_MAX_REMEMBERED_DROPS`, which is all that a server that reads thousands of files in five minutes remembers
_unreadable_dropped: dict[tuple[str, str, str, str], float] = {}
_unreadable_lock = threading.Lock()
_MAX_REMEMBERED_DROPS = 4096


class _UnreadableBodyError(DownloadError):
    """A body that arrived and is refused for what it holds (an archive that unpacks past its ceiling, GH-4995).

    A `DownloadError` to a caller, and, unlike one of a failed transfer, a failure of the file: the read that is going
    on drops the copy it came from.
    """


# What a reader raises for a body that is not what its name says is raised on as one of these (GH-5315): a
# `DownloadError`, so that it is the source that failed (a 502), and still the class it was.


class _CutStreamError(ValueError):
    """A bz2 stream that ends before its end, as `bz2.decompress` says it: a `ValueError` (`util.archive.bunzip2`)."""


class _UnreadableCutStreamError(_UnreadableBodyError, ValueError):
    pass


class _UnreadableZipError(_UnreadableBodyError, zipfile.BadZipFile):
    pass


class _UnreadableTarError(_UnreadableBodyError, tarfile.ReadError):
    pass


class _UnreadableDeflateError(_UnreadableBodyError, zlib.error):
    pass


class _CutBodyError(_UnreadableBodyError, EOFError):
    pass


class _UnreadableStreamError(_UnreadableBodyError, OSError):
    def __init__(self, url: str, reason: str) -> None:
        super().__init__(url, reason)
        # `OSError` takes two arguments for a number and its text, which an error of the system alone has
        self.errno = self.strerror = None


class _UnreadableGzipError(_UnreadableStreamError, gzip.BadGzipFile):
    pass


_UNREADABLE_ERRORS: tuple[tuple[type[Exception], type[_UnreadableBodyError]], ...] = (
    (zipfile.BadZipFile, _UnreadableZipError),
    (tarfile.ReadError, _UnreadableTarError),
    (zlib.error, _UnreadableDeflateError),
    (EOFError, _CutBodyError),
    (gzip.BadGzipFile, _UnreadableGzipError),
    (_CutStreamError, _UnreadableCutStreamError),
)


def _unreadable_body_error(error: Exception, url: str | None) -> _UnreadableBodyError | None:
    """Give the `DownloadError` for a failure to unpack a body, None for any other failure."""
    if isinstance(error, DownloadError):
        return None
    cls = next((made for raised, made in _UNREADABLE_ERRORS if isinstance(error, raised)), None)
    # `bz2` says so with a plain `OSError`; by its words, as a shared library that does not load raises one too
    if cls is None and type(error) is OSError and str(error) == "Invalid data stream":
        cls = _UnreadableStreamError
    if cls is None:
        return None
    # the type alone: a message can hold what the file said
    reason = f"what arrived could not be read ({type(error).__name__})"
    return cls(_without_url_secrets(url) if url else "a file of the provider", reason)


#: The failures of a read that are not its file's: the request was wrong, the provider did not answer, the connection
#: or the volume failed, or the work was stopped. A body that arrived and could not be read is none of them: whatever
#: else a reader raised, however it says so (a `ValueError`, a `BadZipFile`, a polars error, a `FileNotFoundError` for a
#: member that is not in the archive, a `ProductFileNotFoundError` for a zip with no product file, `OSError` of an HDF5
#: file with no number), is the file's. A `DownloadError` is not: it is raised for a transfer that failed (a 404 of
#: another file, a 5xx, a timeout) as for a body that arrived and is no good, and a reader that raises it for the second
#: drops its copy itself (`drop_unreadable_download`) or raises `_UnreadableBodyError`
_NOT_THE_FILES = (
    RequestError,
    NotFoundError,
    ConfigurationError,
    NoInternetError,
    DownloadError,
    StationListingIncompleteError,
    MetaFileNotFoundError,
    RemoteFileNotFoundError,
    ClientError,
    PermissionError,
    ConnectionError,
    TimeoutError,
    FSTimeoutError,
    MemoryError,
    RecursionError,
)


def _after_fork_in_child() -> None:
    """Give a forked process locks that no thread of the parent holds (GH-4975).

    A lock that another thread held at the fork is held for good in the child, and the child would wait for it at its
    first use of the cache.
    """
    global _cache_dir_fallback_lock, _legacy_cleanup_lock, _cache_dir_lock, _listing_told_lock, _unreadable_lock  # noqa: PLW0603
    _cache_dir_fallback_lock = threading.Lock()
    _legacy_cleanup_lock = threading.Lock()
    _cache_dir_lock = threading.RLock()
    _listing_told_lock = threading.Lock()
    _unreadable_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def _is_failure_of_the_files(error: Exception) -> bool:
    """Tell whether a read failed on what it was handed, and not on the request, the network or the machine."""
    if isinstance(error, _UnreadableBodyError):
        return True
    if isinstance(error, _NOT_THE_FILES):
        return False
    # an `OSError` that carries an error number is the system's (a full volume, a descriptor that ran out); one that
    # carries none is a reader's (`gzip.BadGzipFile`, an HDF5 file that is none)
    return not (isinstance(error, OSError) and error.errno is not None)


def _collected_later(error: BaseException) -> bool:
    """Tell whether the error came up through polars without a read of polars' own (`polars.io`) in its frames.

    `pl.read_csv(body)` takes the bytes of the body and parses them in one call, and its frames say so (`polars.io`):
    the file taken last is the one that failed. A plan that `pl.scan_csv(body)` built earlier and that is collected now
    (or a function that plan calls, `map_batches`) has no such frame: the bytes were taken when it was built.
    """
    frames = []
    trace = error.__traceback__
    while trace is not None:
        frames.append(str(trace.tb_frame.f_globals.get("__name__", "")))
        trace = trace.tb_next
    polars = any(name.partition(".")[0] == "polars" for name in frames) or any(
        cls.__module__.partition(".")[0] == "polars" for cls in type(error).__mro__
    )
    return polars and not any(name.split(".")[:2] == ["polars", "io"] for name in frames)


def _may_be_lazy(read: _Read, error: Exception) -> bool:
    """Tell whether a failure of a read of several files may be the evaluation of a plan that was built earlier.

    A polars `scan_csv` takes the bytes of a body when it is built and parses them when the plan is collected, which a
    provider does after it has unpacked every file (`dwd/observation`, `dwd/derived`): the file whose bytes were taken
    last is then no more the file that failed. Such a failure (`_collected_later`) in a read that took more than one
    file names none of them, and the copies stay (a miss, as before). A read of one body by polars (`pl.read_csv`) names
    the file it took; what a provider does with its frame after that call is named where the provider parses one body
    after another (`naming_unreadable_download`).
    """
    return read.bodies > 1 and _collected_later(error)


@contextlib.contextmanager
def dropping_unreadable_downloads() -> Generator[None]:
    """Drop from the cache the file a read could not parse, if it fails on one (GH-4957).

    Around the places where a provider's bodies become a frame (`TimeseriesRequest.all`, and each parameter or dataset
    of a station that a provider collects), so that every provider is covered without wrapping its parsers (a
    provider that parses one body after another may
    wrap each parse in `naming_unreadable_download`): a file that
    arrived whole as far as the download could tell and cannot be read (an outage page the provider answered with a 200,
    a body that was cut, one that is not what its name says) would else be served from the cache, and fail the same way,
    for the whole TTL of its directory (12 hours for a catalogue, a week for the largest files).

    The file dropped is the one whose bytes the reader took last (`_ServedBody`), and no other: a good copy is never
    dropped because another file failed, however many files the read took, in whatever order they were fetched. Where
    that cannot be told (`_may_be_lazy`) none is dropped. A failure that is not the file's (`_NOT_THE_FILES`) drops
    nothing: the request was wrong, or the network or the machine was. Each copy is dropped at most once in
    `_UNREADABLE_COOLDOWN_SECONDS`: a reader with a bug that fails on a good file would otherwise have every request
    fetch it from the provider again. Within that time the copy stays and fails at no cost, afterwards it is fetched
    once more. A read that goes on inside one that is going on is part of it.

    The failure that ends the read is the one that goes on, but that of a body that does not unpack goes on as a
    `DownloadError` that is also the class it was (`_unreadable_body_error`), cached or not (GH-5315). A copy that
    cannot be dropped (a volume that is read-only) stays, as it would have.
    """
    if _READ.get() is not None:
        yield
        return
    read = _Read()
    token = _READ.set(read)
    try:
        yield
    except Exception as error:
        if read.url is not None and _is_failure_of_the_files(error) and not _may_be_lazy(read, error):
            note_unreadable(read.url)
        if read.last is not None and _is_failure_of_the_files(error) and not _may_be_lazy(read, error):
            _drop_copy(read.last, error)
        if unreadable := _unreadable_body_error(error, read.url):
            raise unreadable from error
        raise
    finally:
        _READ.reset(token)


def _drop_copy(copy: _Copy, error: Exception) -> bool:
    """Drop a copy that a reader could not read, and say so.

    Tells whether the cooldown allowed the drop now.
    """
    note_unreadable(copy.url)
    if not drop_cached_file(
        copy.url,
        copy.cache_dir,
        copy.ttl,
        copy.client_kwargs,
        cache_disable=copy.cache_disable,
        use_certifi=copy.use_certifi,
    ):
        return False
    # no message of the error, which can hold what the file said
    log.warning(
        f"Reading {_without_url_secrets(copy.url)} failed ({type(error).__name__}): "
        "the copy held in the cache is dropped, so that the next request asks the provider again"
    )
    return True


def drop_unreadable_cached_file(
    error: Exception,
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
) -> bool:
    """Drop the copy held for a url whose body a reader could not read, at most once in the cooldown (GH-4995).

    For a reader that no `File` of `download_file` names the copy for: one that opens it through the filesystem, or
    that has handed on the bytes alone. Takes the arguments the download was made with, as `drop_cached_file` does.
    A failure that is not the file's drops nothing. Tells whether the cooldown allowed the drop now (a volume that
    cannot be written to keeps the copy all the same); False where nothing is cached.
    """
    if not _is_failure_of_the_files(error):
        return False
    read = _READ.get()
    if read is not None:
        # the failure is named: a read that goes on to fail with it drops no other copy
        read.last = None
        read.url = url
    return _drop_copy(_Copy(url, cache_dir, ttl, client_kwargs, cache_disable, use_certifi), error)


def _refuse_unannounced_compression_held(filesystem: object, copy: _Copy, payload: bytes) -> None:
    """Refuse a body that is compressed while its name does not say so (`_refuse_unannounced_compression`), and drop it.

    The copy was held before the body was looked at, so it would be refused again for the whole TTL (GH-4957).
    """
    try:
        _refuse_unannounced_compression(copy.url, payload)
    except DownloadRefusedError as refused:
        if _held_in_view(filesystem, copy.url):
            _drop_copy(copy, refused)
        raise


def drop_unreadable_download(error: Exception, *, file: File | None = None) -> None:
    """Drop the copy of a file whose body a reader found to be no good, at most once in the cooldown (GH-4957).

    For a reader that does not let the failure end the read, where `dropping_unreadable_downloads` could not see it: one
    that raises a `DownloadError` for a body that arrived and is none (the scope leaves that error alone, a failed
    transfer raises it too), and one that catches the failure and goes on without the file. The file is the one the
    reader names, or the one whose bytes the read that is going on took last. The same cooldown applies as to the copy
    that the scope drops, so that a provider that serves a bad body for a while is asked once in five minutes and not by
    every request. Nothing happens for a body that is no copy of the cache (the cache is off, `NO_CACHE`, a failed
    download) and where no read is going on.
    """
    if file is None:
        # a reader that catches what it met names the file by what it took last, and a failure of the machine is no
        # failure of the file
        read = _READ.get()
        copy = read.last if read is not None and _is_failure_of_the_files(error) else None
    else:
        copy = file.content.copy if isinstance(file.content, _ServedBody) else None
        # also where the cache holds no copy of it
        note_unreadable(file.url)
    if copy is not None:
        _drop_copy(copy, error)


def drop_downloads_of_the_read(error: Exception) -> str | None:
    """Drop the copy of every file the read that is going on took, for an answer that is empty as a whole (GH-5360).

    For a read that found every file in order and nothing in them, so that which one is at fault cannot be told. The
    same cooldown applies as to the copy `dropping_unreadable_downloads` drops. Gives the address of the body taken
    last, None where none was taken or no read is going on.
    """
    read = _READ.get()
    if read is None:
        return None
    for copy in read.copies.values():
        _drop_copy(copy, error)
    return read.url


@contextlib.contextmanager
def naming_unreadable_download(file: File | None = None) -> Generator[None]:
    """Name the file a failure is of, for the parse of one body that was just taken (GH-4957).

    A reader that takes and parses one file after another wraps each parse in this. A polars failure that comes after
    the call of polars that read the body (a column that is not there, a time that is none) does not say which of
    several files it is of (`_may_be_lazy`); here it is the one taken last. The failure goes on as it was. To be used
    around the parse of one body only, never around a step over the frames of several.

    A `file` that is given is the one dropped, inside a read (`dropping_unreadable_downloads`) or not: for a step that
    no read can span, as in a generator. It goes around no `yield`, which would take the consumer's failures for the
    file's. Without a `file`, outside a read nothing happens.

    Outside a read, with a `file` given, a body that does not unpack goes on as a `DownloadError`
    (`_unreadable_body_error`).
    """
    try:
        yield
    except Exception as error:
        if file is None:
            drop_unreadable_download(error)
        elif _is_failure_of_the_files(error):
            drop_unreadable_download(error, file=file)
        read = _READ.get()
        if read is not None:
            # the failure is named: the read that goes on to fail with it drops no other copy
            read.last = None
            if file is not None:
                read.url = file.url
        elif file is not None and (unreadable := _unreadable_body_error(error, file.url)):
            # no read goes on that would raise it so (`dwd/radar`)
            raise unreadable from error
        raise


def cached_file_time(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
) -> float | None:
    """Tell when the copy `download_file` holds for a url was made, as `time.time()` has it; None where none is held.

    Takes the arguments the download was made with, as `drop_cached_file` does, since they name the cache. Read from
    the metadata file, merged into this thread's memory of it, where the file has changed: the copy was most likely
    made by another thread.
    Never raises: a cache that cannot be read holds no copy.
    """
    try:
        filesystem = NetworkFilesystemManager.get(
            cache_dir=cache_dir,
            cache_expiry=ttl,
            client_kwargs=client_kwargs,
            cache_disable=cache_disable,
            use_certifi=use_certifi,
        )
        if not isinstance(filesystem, WholeFileCacheFileSystem):
            return None
        _refresh_metadata(filesystem)
        held = _held_in_view(filesystem, url)
        if not held:
            return None
        # the caller depends on the copy from here (`meteofrance/observation` serves it where the new one does not
        # arrive), and a cache held to a size takes what was used least recently
        _note_use(Path(held[1]))
        return float(held[0]["time"])
    except Exception:  # noqa: BLE001 -- best effort: no copy known is no date from it
        log.debug("Could not read the time of the copy of %s", _without_url_secrets(url), exc_info=False)
        return None


def _header_value(value: object) -> str:
    """Read a header value as the string it stands for, not as the string it prints as.

    `SecretStr` prints as `**********`, and `Settings.auth` has held credentials as `SecretStr`
    since GH-1937. So `str()` alone maps every secret to one value: two API keys would hash alike
    and share a blob directory, which is the one thing separating on a credential exists to stop.
    """
    reveal = getattr(value, "get_secret_value", None)
    return str(reveal() if callable(reveal) else value)


def _stable_repr(value: object) -> object:
    """Render one client-kwargs value for hashing, reading a mapping's own values properly.

    `headers` is the mapping that matters: rendered with `str()` as a whole, a dict of `SecretStr`
    is a string of masks and two different credentials are one value.
    """
    items = getattr(value, "items", None)
    if callable(items):
        return {str(name): _header_value(item) for name, item in items()}
    return _header_value(value)


def _sends_credentials(client_kwargs: dict | None) -> bool:
    """Whether these client kwargs carry a credential in a header.

    Headers this cannot read count as carrying one: scrubbing a failure that held no credential
    costs a traceback, where not scrubbing one that did puts the header in a log.
    """
    carried = _credential_headers(client_kwargs)
    if carried is None:
        return True
    return any(name in _CREDENTIAL_HEADERS for name in carried)


def _without_credentials(error: _E, *, sent_credentials: bool) -> _E:
    """Keep the credential of an authenticated request out of the error it produced.

    Two places hold it, neither of them ``str(error)`` -- which is what makes it easy to miss:

    - the request info aiohttp hangs on a ``ClientResponseError``, and on its ``args``, which is
      what a ``repr`` renders, and
    - the traceback, whose frames in this module have the header, its encoding and the caller's
      client kwargs as locals. That is what ``pytest --showlocals`` prints and what an error
      reporter capturing frame locals sends.

    The error is handed back to a caller to log, raise or store, so both are dealt with before it
    travels. The query of the URL it names goes too, wherever the error renders it
    (`_without_url_queries`). The traceback is dropped only for a request that carried credentials: for every other
    one it is worth more than it costs.

    A third place is the connection key of a ``ClientConnectorError``, which holds the password of
    a proxy. That one is scrubbed whatever ``sent_credentials`` says: it is not a header the caller
    passed, and a proxy named in ``HTTPS_PROXY`` is read by aiohttp where this cannot see it. The
    same goes for a credential header that aiohttp adds to the request info of a response error
    itself (``Proxy-Authorization`` on a ``ClientHttpProxyError``, or on a 5xx from an ``http://``
    target behind a proxy; ``Authorization`` from an ``auth=`` or the userinfo of the target): a
    response error whose request info holds one is scrubbed, and its traceback dropped, whatever
    ``sent_credentials`` says (GH-2592).
    """
    # whoever raises it `from None` cuts the chain the breaker's reason is told by
    if reason := _not_asked(error):
        setattr(error, _NOT_ASKED_ATTRIBUTE, reason)
    error = _without_url_queries(error)
    if isinstance(error, ClientConnectorError):
        error = _without_proxy_credentials(error)
    if sent_credentials:
        error = error.with_traceback(None)
    # only a response error carries request info; a timeout or a dropped connection has none, and
    # for those the traceback was the whole of the exposure
    if not isinstance(error, ClientResponseError):
        return error
    request_info = error.request_info
    if request_info is None:
        return error
    carried = [name for name in request_info.headers if str(name).lower() in _CREDENTIAL_HEADERS]
    if not carried:
        return error
    # kept for a failure with nothing to scrub; here its frames hold the request, header included
    error = error.with_traceback(None)
    headers = request_info.headers.copy()
    for name in carried:
        # assignment replaces every entry of that name rather than adding one
        headers[name] = "<redacted>"
    # rebuilt as the same (immutable) mapping type the request info was given, without naming it.
    # The userinfo goes from the urls too: for a CONNECT the real url is the proxy's, password included
    scrubbed = request_info._replace(
        headers=type(request_info.headers)(headers),
        url=request_info.url.with_user(None),
        real_url=request_info.real_url.with_user(None),
    )
    error.request_info = scrubbed
    # the history is the responses of a redirect chain, each holding its own copy of the request and
    # so of the header. Dropped rather than rebuilt: what a redirected request has to say is that it
    # was redirected, which the status already says, and ClientResponse keeps its request info
    # behind a property with no setter
    error.history = ()
    # aiohttp builds args as (request_info, history); rewritten only where that still holds, rather
    # than assuming the first element of any subclass's args is the request info
    if error.args and error.args[0] is request_info:
        error.args = (scrubbed, (), *error.args[2:])
    return error


def _without_proxy_credentials(error: _C) -> _C:
    """Strip the proxy's userinfo and ``proxy_auth`` from the connection key of a connector error.

    aiohttp raises ``ClientConnectorError(connection_key, os_error)``, so the key is in its ``args``
    and an exception's ``repr`` renders them: ``proxy_auth=BasicAuth(login=..., password=...)``,
    and ``proxy`` as a URL that keeps the ``user:secret@`` it was given. Stamina logs that repr on
    the first failure of a retried download or post, at WARNING (GH-2582).

    Rewritten in place, as the request info of a response error is, because the subclasses
    (``ClientConnectorCertificateError`` among them) are built from differing arguments. A key that
    names no proxy credentials is left alone, traceback included. One that does loses its
    traceback, whose frames hold that key as a local.
    """
    key = getattr(error, "_conn_key", None)
    if not isinstance(key, ConnectionKey):
        return error
    proxy = key.proxy
    if key.proxy_auth is None and (proxy is None or (proxy.user is None and proxy.password is None)):
        return error
    scrubbed = key._replace(
        proxy=None if proxy is None else proxy.with_user(None),  # also drops the password
        proxy_auth=None,
    )
    error._conn_key = scrubbed  # noqa: SLF001
    if error.args and error.args[0] is key:
        error.args = (scrubbed, *error.args[1:])
    return error.with_traceback(None)


# How long a post waits on a silent server when the caller's ``client_kwargs`` does not say.
# Settings carries a default of the same length, so this stands in only for a caller that passes
# none at all -- who would otherwise get aiohttp's own, five minutes for the whole request.
_POST_TIMEOUT_SECONDS = 30.0


def post_file(
    url: str,
    *,
    auth: tuple[str, str] | None = None,
    client_kwargs: dict | None = None,
    use_certifi: bool = False,
) -> File:
    """Post to a URL and return the response body.

    The download path cannot express this: ``download_file`` is a GET through a caching filesystem,
    where minting a token is a POST whose answer must never be cached. It still goes through
    fsspec's HTTP filesystem -- its event loop, its aiohttp session, its SSL handling and the
    caller's client settings -- so one HTTP stack serves every request the package makes rather
    than a second client being carried for one of them.

    Failures come back as a ``File`` carrying the exception and a status, the same shape
    ``download_file`` returns them in, so a caller decides what a failed exchange means rather than
    having an exception thrown through it. A redirect is not followed and arrives as itself, so a
    caller that expected a body should read ``File.status`` before the content.

    A request that fails the way a server does -- a 5xx, a dropped connection, a body that stops
    arriving -- is made a second time, which assumes the post is one that may safely be made twice.
    That holds for asking an endpoint for a token, which is what this exists for; a post that
    *changes* something at the other end wants a caller that knows a 500 may arrive after the change
    was applied.

    Args:
        url: The URL to post to.
        auth: Username and password for HTTP basic auth, if the endpoint wants them.
        client_kwargs: Additional keyword arguments for the client, ``timeout`` among them.
        use_certifi: If True, use certifi certificate bundle instead of system certificates.

    Returns:
        A File holding the response body, or the exception that stopped it.

    """
    filesystem = HTTPFileSystem(
        use_listings_cache=False,
        listings_expiry_time=0,
        use_certifi=use_certifi,
        # a default for a caller that set none, rather than an argument of its own: every caller
        # here passes ``Settings.fsspec_client_kwargs``, which always carries a timeout, so a
        # separate parameter could be passed and never take effect
        client_kwargs={"timeout": _POST_TIMEOUT_SECONDS, **(client_kwargs or {})},
    )
    # RFC 7617 by hand rather than through aiohttp: its ``BasicAuth`` and the ``auth=`` parameter are
    # both deprecated for removal in aiohttp 4, and its replacement (``encode_basic_auth``) is newer
    # than the aiohttp any given install carries. Sent per request, so credentials never reach
    # ``client_kwargs`` -- which is hashed into the filesystem cache key.
    headers = None
    if auth:
        headers = {"Authorization": f"Basic {base64.b64encode(':'.join(auth).encode()).decode('ascii')}"}
    sent_credentials = headers is not None or _sends_credentials(client_kwargs)

    async def _post() -> tuple[int, bytes]:
        session = await filesystem.set_session()
        # A POST is not repeated as a POST across a redirect: aiohttp would follow it as a GET and
        # answer with whatever that returned -- an HTML login page reads as a 200 with an
        # unparseable body, where the 302 says plainly what happened. So the redirect is the answer.
        async with session.post(url, headers=headers, allow_redirects=False) as response:
            _raise_for_status(response)
            return response.status, await response.read()

    shown = _without_url_secrets(url)
    log.info(f"Posting to {shown}")
    try:
        # fsspec keeps one filesystem instance -- and so one aiohttp session and its keep-alive
        # pool -- for the life of the process, where a token is minted days apart. The first attempt
        # can therefore pick a pooled connection the server closed hours ago, which the second gets
        # to retry on a fresh one. What else is worth asking twice, `_worth_retrying` says. No time
        # budget, as for a download: a numeric timeout bounds connecting and each silence, not the
        # attempt, so one can outlast stamina's default of 45 seconds and leave no room (GH-2258)
        for attempt in stamina.retry_context(on=_worth_retrying, attempts=2, timeout=None):
            with attempt:
                # as for a download: not begun, nor begun again, for a request whose answer is gone
                check_cancelled()
                try:
                    status, payload = sync(filesystem.loop, _post)
                except Exception as e:  # noqa: BLE001 -- re-raised, never swallowed
                    # load-bearing, not belt and braces: stamina's retry hook logs
                    # ``repr(caused_by)``, which renders an aiohttp error's request info -- and a
                    # 5xx is retried here, so that repr is of an error carrying the Authorization
                    # header this function just built. This is the only thing keeping it out of the
                    # retry log
                    raise _without_credentials(e, sent_credentials=sent_credentials) from None
                log.info(f"Posted to {shown}")
                return File(url=url, content=BytesIO(payload), status=status)
        msg = "unreachable"
        raise AssertionError(msg)
    except ClientResponseError as e:
        log.info(f"Failed to post to {shown}.")
        return File(
            url=url,
            content=_without_credentials(e, sent_credentials=sent_credentials),
            status=e.status or 500,
            refusal=_refusal_of(e),
        )
    except ClientSSLError as e:
        # not being offline, and stored as the error underneath: see `download_file`
        log.info(f"Failed to post to {shown}.")
        return File(
            url=url,
            content=e.os_error.with_traceback(None),
            status=500,
        )
    except ClientConnectorError as e:
        log.info(f"No internet connection while posting to {shown}.")
        return File(url=url, content=_no_internet_error(url, e), status=503)
    except (FSTimeoutError, TimeoutError) as e:
        log.info(f"Failed to post to {shown}.")
        return File(url=url, content=_without_credentials(e, sent_credentials=sent_credentials), status=408)
    except ClientError as e:
        # every other aiohttp client failure -- a dropped keep-alive connection
        # (ServerDisconnectedError), a reset, a broken payload. Caught as the base class rather than
        # named one by one, because the promise made above is that a failure comes back as a File.
        log.info(f"Failed to post to {shown}.")
        return File(url=url, content=_without_credentials(e, sent_credentials=sent_credentials), status=500)


#: The most of a refusal's body that is read (`_note_refusal`), and the longest the reading may take in all: a reason
#: is a sentence, so a body past this is no reason, and a server that drips one byte at a time is not waited for.
_REFUSAL_MAX_BYTES = 64 * 1024
_REFUSAL_MAX_SECONDS = 15.0

#: How many characters of a refusal's body may be shown (`Refusal.excerpt`)
REFUSAL_BODY_CHARS = 500

#: The attribute of a response and of the error raised for it that holds its `Refusal`
_REFUSAL_ATTRIBUTE = "wd_refusal"


#: The longest wait a refusal may ask for that is believed (`retry_after_of`): a day. A header that says more is a
#: server that has no idea, and a client told to wait that long would not come back.
_RETRY_AFTER_MAX_SECONDS = 86_400

#: The headers a rate limit says when it resets in, in the order they are read: the standard one, then the two
#: spellings that gateways send. Their value is seconds from now, or, where it is that large, the epoch second.
_RESET_HEADERS = ("Retry-After", "RateLimit-Reset", "X-RateLimit-Reset")

#: What a count of seconds a header holds may be at most for it to be read as a count and not as the epoch second
_EPOCH_FROM = 10**9


@dataclass(frozen=True)
class Refusal:
    """What a provider answered a request it refused with a 4xx (a 404 is none): the status, its body and its wait.

    Read from the first answer, as it arrives (`_note_refusal`): the provider is not asked again to say why. It is on
    the `File` of the failed download (`File.refusal`), never cached and never logged.
    """

    status: int
    """The HTTP status of the answer."""
    body: str = field(repr=False)
    """The whole body, as text, for a provider to match what it says in it: at most 64 KiB, so a reason that follows a
    long echo of the request is within it. Empty where it was longer than that, did not arrive in 15 seconds or could
    not be read. Never logged, put into a message or shown whole: `excerpt` is what may be."""
    retry_after: int | None = None
    """Seconds after which the provider says the request may be made again, where it says (`retry_after_of`)."""

    @property
    def excerpt(self) -> str:
        """Give the first `REFUSAL_BODY_CHARS` characters of the body, the part that may be shown."""
        return self.body[:REFUSAL_BODY_CHARS]


def retry_after_of(headers: Mapping[str, str], now: dt.datetime | None = None) -> int | None:
    """Read the seconds a refusal asks the caller to wait from its headers, None where it asks none that is believed.

    `Retry-After` is seconds or an HTTP date; `RateLimit-Reset` and `X-RateLimit-Reset` are seconds, or, from a billion
    on, the epoch second the limit resets at. A wait that is not positive or is past a day (`_RETRY_AFTER_MAX_SECONDS`)
    is none: nothing a header says is trusted to be sane.
    """
    now = now or dt.datetime.now(dt.UTC)
    for name in _RESET_HEADERS:
        value = (headers.get(name) or "").strip()
        if not value:
            continue
        seconds: float | None = None
        if value.isascii() and value.isdigit() and len(value) <= 12:
            number = int(value)
            seconds = number - now.timestamp() if number >= _EPOCH_FROM else number
        elif name == "Retry-After":
            # not `parse_http_date`, which is for a date in the past (a `Last-Modified`) and refuses one ahead
            try:
                date = parsedate_to_datetime(value)
            except (TypeError, ValueError, IndexError):
                date = None
            if date is not None:
                date = date.replace(tzinfo=dt.UTC) if date.tzinfo is None else date
                seconds = (date - now).total_seconds()
        if seconds is not None and 0 < seconds <= _RETRY_AFTER_MAX_SECONDS:
            # a whole number of seconds as it was said; a moment that is a fraction away (a date, an epoch second)
            # rounded up, so that the caller does not come back a moment early
            return math.ceil(seconds)
    return None


def download_files(
    urls: list[str],
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    *,
    cache_disable: bool = False,
    use_certifi: bool = False,
    refetch_before: Mapping[str, float] | None = None,
    retry_missing: bool = True,
) -> list[File]:
    """Download multiple files from the server concurrently.

    `retry_missing` is `download_file`'s, for every url.

    `refetch_before` names, by url, the time before which the copy held of a file is fetched again (`download_file`).

    Once a download is answered with a 429 the provider has said to wait, and the files that were not yet begun are not
    asked (GH-4053): each is a `File` that carries the same refusal, as a 429 that was not asked for, so that
    `File.is_rate_limited` is true and `raise_if_exception` raises the `ProviderRateLimitError` with the wait the
    provider sent. The downloads that were under way end as they would.
    """
    noun = "file" if len(urls) == 1 else "files"
    # what is wanted, not what will happen: which of these the cache answers is not known until each
    # one has been asked, and the line below says it once they all have
    log.info(f"Fetching {len(urls)} {noun}.")
    # here, as the pool's threads run in no copy of this context
    done_reading()
    limited: list[File] = []
    noting = noting_sources()
    # the pool's threads run in no copy of this context: the cancellation is taken here, and a file that has not begun
    # when the answer of the request is gone is not begun
    cancellation = current_cancellation()

    def fetch(url: str) -> File:
        if cancellation is not None:
            cancellation.check()
        if limited:
            return File(url=url, content=limited[0].content, status=limited[0].status, refusal=limited[0].refusal)
        # the download looks at the cancellation of the request itself, before it begins and before a retry: it is given
        # to this thread, which no copy of the context started
        with cancellable(cancellation) if cancellation is not None else contextlib.nullcontext(), carried(noting):
            file = download_file(
                url=url,
                cache_dir=cache_dir,
                ttl=ttl,
                client_kwargs=client_kwargs,
                cache_disable=cache_disable,
                use_certifi=use_certifi,
                refetch_before=(refetch_before or {}).get(url),
                retry_missing=retry_missing,
            )
        if file.is_rate_limited:
            limited.append(file)
        return file

    with ThreadPoolExecutor() as p:
        files = list(p.map(fetch, urls))
    # a failure comes back as a `File` carrying the exception rather than raising, so counting the
    # list as fetched would say three files arrived where three 404s did -- the same untrue thing
    # this line exists to stop saying one level down
    failed = sum(1 for file in files if isinstance(file.content, Exception))
    arrived = len(files) - failed
    counted = f"{arrived} of {len(files)} {noun}" if failed else f"{len(files)} {noun}"
    # and the cache is only worth a count where there was one: this is the only caller that passes
    # `NO_CACHE`, and "0 from cache" there reads as "the cache held none of them" rather than as
    # "nothing was going to be cached"
    if cache_disable or ttl is CacheExpiry.NO_CACHE:
        log.info(f"Fetched {counted}, uncached.")
    else:
        cached = sum(1 for file in files if file.from_cache)
        log.info(f"Fetched {counted}, {cached} from cache.")
    return files
