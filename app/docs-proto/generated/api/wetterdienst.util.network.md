## wetterdienst.util.network

*module*

Network utilities for the wetterdienst package.

### wetterdienst.util.network.File

*class*

File object for the network utilities.

#### wetterdienst.util.network.File.url

```python
url: str
```

The URL of the file.

#### wetterdienst.util.network.File.filename

```python
filename: str
```

The filename of the file.

#### wetterdienst.util.network.File.content

```python
content: BytesIO | Exception
```

The content of the file as a BytesIO object.

#### wetterdienst.util.network.File.status

```python
status: int
```

The status code of the file download, if available.

#### wetterdienst.util.network.File.from_cache

```python
from_cache: bool = False
```

Whether the body was served from the on-disk cache rather than fetched.

A caller that cannot use what it was given needs this to know whether asking again could
answer differently: a cached body says nothing about what the server has now, while one that
has just come off the wire cannot have changed in the meantime (GH-1947).

#### wetterdienst.util.network.File.last_modified

```python
last_modified: dt.datetime | None = None
```

When the source last wrote the file, as its `Last-Modified` header says (UTC), `None` where it sent none.

The header of the response the body in hand came from: for a file served from the cache, the one the cached copy
came with, kept beside it (`_write_sidecar`). `None` for a copy cached before that was kept, for a header that is
no date (`parse_http_date`) and for a failed download. Never the time of the request (GH-2567). It is the
server's date of the file, where `cached_at` is when this library made the copy: two different times.

#### wetterdienst.util.network.File.cached_at

```python
cached_at: float | None = None
```

When the copy the body is of was made, as `time.time()` has it, from when its download began; None where the body
is not held in the cache (the cache is off, or the download failed). For a provider whose source dates its files, to
tell which copy a date is of (GH-2567).

#### wetterdienst.util.network.File.refusal

```python
refusal: Refusal | None = field(default=None, repr=False)
```

What the provider answered a request it turned down with a 4xx (but a 404): the status, the first characters of
its body and its wait (`Refusal`), kept from that first answer so that no provider asks again to read why. None for
a download that did not fail so, and for one that was served from the cache: a refusal is never cached. Not in the
`repr`, so that a body the provider wrote is no part of a log line.

#### wetterdienst.util.network.File.retry_after

```python
retry_after: int | None
```

Give the seconds the provider asked the caller to wait (`Retry-After` and the like), None if it asked none.

Read from the headers of the failed answer, so also for a download whose body could not be read.

#### wetterdienst.util.network.File.is_rate_limited

```python
is_rate_limited: bool
```

Tell whether the download failed because the provider answered 429: it limits how fast this client may ask.

Read from the status, the refusal and the stored error, never from a message. For a provider that lets a failed
file go with a warning (`note_skipped_download`): a 429 is not a file to let go, it is a limit that the next
file meets too, and `raise_if_exception` raises it as the `ProviderRateLimitError` it is, with the wait the
provider sent.

#### wetterdienst.util.network.File.raise_if_exception

```python
raise_if_exception(self) -> None
```

Raise an exception if the content is not a BytesIO object.

A failed connection -- no network, a DNS failure, a refusing host -- is raised as the
`NoInternetError` the download stored, naming the URL, with the connection error underneath
as its `__cause__`. It is no longer let through silently for the caller to answer with an
empty frame, which a scheduled job cannot tell from a source with no data (GH-2640).

Any other failure is a `DownloadError` naming the file, with the stored exception as its
`__cause__`: a timeout's own message is empty, and a dropped connection's or a cut-short
body's says nothing of which file it was (GH-2460).

#### wetterdienst.util.network.File.skip_cause

```python
skip_cause: SkipCause
```

Give why a provider that lets this failed download go (`note_skipped_download`) lets it go.

A 404 is a file withdrawn since the listing; a status that is a refusal for good (`refused_for_good`) is a
refusal, whatever the exception stored; any other failure is told by `skip_cause_of_failure`.

#### wetterdienst.util.network.File.is_no_internet_error

```python
is_no_internet_error: bool
```

Check if the content is a NoInternetError.

#### wetterdienst.util.network.File.nbytes

```python
nbytes: int
```

Return the number of bytes in the file content, `0` when there is no body (a failed download).

#### wetterdienst.util.network.File.is_empty

```python
is_empty: bool
```

Check if the file has a body of zero bytes.

A failed download has no body at all, so it is not empty: `content` is the exception and
this is `False`. A caller that wants "failed or empty" asks for both,
`isinstance(file.content, Exception) or file.is_empty` (GH-2563).

#### wetterdienst.util.network.File.__init__

```python
__init__(
    self,
    url: str,
    content: BytesIO | Exception,
    status: int,
    from_cache: bool = False,
    last_modified: dt.datetime | None = None,
    cached_at: float | None = None,
    refusal: Refusal | None = None
) -> None
```

### wetterdienst.util.network.retry_after_of_failure

```python
retry_after_of_failure(error: BaseException) -> int | None
```

Read the wait the answer behind a failure asked for from its headers, None for a failure with none.

### wetterdienst.util.network.rate_limited

```python
rate_limited(url: str, retry_after: int | None = None) -> ProviderRateLimitError
```

Say that a provider limits how fast this installation may ask (a 429), whichever provider it is.

The sentence is true of every provider: it names none, no URL and no key, so the REST API shows it as it is. A
provider that says what it limits, the quota of an hour or a rate per second, words its own (`edr.rate_limited`).
`retry_after` is the wait the provider sent, in seconds, where it sent one (`retry_after_of`): the message says it,
and it is what the error carries; where it sent none the error carries `RATE_LIMIT_RETRY_AFTER_SECONDS`, which the
message does not claim the provider said.

### wetterdienst.util.network.as_outage

```python
as_outage(error: Exception, url: str) -> Exception
```

Say what a caller that reads a failed download for itself raises for it, or hand the failure back.

For a provider that cannot go through `File.raise_if_exception` because a missing file is part
of its protocol -- a station that does not report a parameter (a 404), a timestamp that is not
published yet -- and answers an empty result for that, but must not answer one for a source that
did not answer (GH-2965). The failures that are no answer are the ones `_worth_retrying` asks
again for: a timeout, a dropped connection, a body cut short, a 5xx. They come back as the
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

### wetterdienst.util.network.refused_for_good

```python
refused_for_good(status: object) -> bool
```

Tell whether an HTTP status is the server turning the request down for good: a 4xx but 404, 408, 425 and 429.

A 400 (a query or a parameter the server does not have), a 401 or 403, a 410 and the like stay as they are when
the request is made again; a missing file, a timeout, a request that came too early and a rate limit may not.

### wetterdienst.util.network.skip_cause_of_failure

```python
skip_cause_of_failure(error: BaseException) -> SkipCause
```

Say why a download that failed with `error` is let go: refused (and will be again), or failed (and may not).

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

### wetterdienst.util.network.credential_rejected

```python
credential_rejected(
    source: str,
    setting: str,
    what: str,
    status: int | None = None
) -> CredentialRejectedError
```

Say that a provider refuses the credential this installation holds for it (GH-3018).

The message names the setting to change and what it holds, never the credential: whoever runs the
process reads it as it is, while the REST API and the MCP tools answer with a fixed sentence.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `source` | str | How the message calls the provider, such as ``"AEMET"``. |
| `setting` | str | The name under ``WD_AUTH__`` that holds the credential, such as ``"AEMET"``. |
| `what` | str | What the setting holds, such as ``"API key"``. |
| `status` | int \| None | The HTTP status of the refusal, if it came as one. |

### wetterdienst.util.network.raise_if_credential_rejected

```python
raise_if_credential_rejected(file: File, source: str, setting: str, what: str) -> None
```

Raise `CredentialRejectedError` for a download the provider answered with a 401 or a 403 (GH-3018).

For a download that is sent the credential, called before `File.raise_if_exception`, which would
raise the same answer as a `DownloadError`. A download that is not sent one, or whose address is
pre-signed, says nothing about the credential when it is refused: that stays a download error.

### wetterdienst.util.network.fetchable_link

```python
fetchable_link(link: str, base: str) -> str
```

Give the address to fetch for a link that an answer of the provider names, or refuse it.

A provider that follows a link out of its upstream's answer (the next page of a result, the address of the
data, an asset) fetches whatever the answer says, unless it asks here first. A link is fetched when it names a
host of the provider that `base`, the address the provider asked, is one of (`PROVIDER_HOSTS`: the API and the
store its files are served from), on the port of `base` or the default one. A `base` that no provider lists
allows the registered domain of its host.

Anything else is refused: another scheme than http(s), user information, another port, an address or a name on
an internal network where `base` is not one, and every other host. A link to `http` under an `https` base is
returned as `https`, which is how the upstream's own links are written where it terminates TLS elsewhere.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `link` | str | The address the answer names. |
| `base` | str | The address of the request that the answer came for. |

**Returns**

| type | description |
| --- | --- |
| str | The address to fetch. |

**Raises**

| type | description |
| --- | --- |
| DownloadError | If the link is refused, naming it without its query and the provider whose hosts it is not one of. It is the failure of the file the link stands for, as the provider raises any other, and is never retried. |

### wetterdienst.util.network.RedirectRefusedError

*class* (ClientError)

A redirect that was not followed, as it left the hosts of the request's provider or stepped down to http.

### wetterdienst.util.network.DownloadRefusedError

*class* (ClientError)

A body that was not taken: too large, too slow to arrive, or compressed while its name says it is not.

Stored by a download as the failure it met, and raised as a `DownloadError` naming the file when the
caller asks (`File.raise_if_exception`), with this as its `__cause__`. It is no connection fault, so
it is not asked for again.

### wetterdienst.util.network.UpstreamMaintenanceError

*class* ([`RedirectRefusedError`](#wetterdienstutilnetworkredirectrefusederror))

A redirect to the page that a provider's platform shows while it is down for maintenance.

A `DownloadError` raised from it is an outage of the provider and no fault of the request: a REST
answer maps it as any failed download, and the test suite skips on it (`skip_if_upstream_unavailable`).

### wetterdienst.util.network.FileDirCache

*class* (MutableMapping)

File-based cache of directory listings for FSSPEC.

The listings are kept as JSON in an SQLite file (`util/listing_cache.py`), one directory per
TTL below the cache root. Safe for several threads and processes on one directory.

#### wetterdienst.util.network.FileDirCache.__init__

```python
__init__(
    self,
    listings_expiry_time: float | None,
    use_listings_cache: bool,
    listings_cache_location: Path | None = None
) -> None
```

Initialize the FileDirCache.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `listings_expiry_time` | float \| None | Time in seconds that a listing is considered valid. A falsy value (as carried by ``CacheExpiry.INFINITE``, which is ``False``) means the listing never expires. |
| `use_listings_cache` | bool | If False, this cache never returns items, but always reports KeyError. |
| `listings_cache_location` | Path \| None | Directory path at which the listings cache file is stored. |

##### wetterdienst.util.network.FileDirCache.__init__.open_store

```python
open_store(root: Path) -> tuple[Path, ListingStore]
```

#### wetterdienst.util.network.FileDirCache.listings_expiry_time

```python
listings_expiry_time = None
```

#### wetterdienst.util.network.FileDirCache.use_listings_cache

```python
use_listings_cache = use_listings_cache
```

#### wetterdienst.util.network.FileDirCache.cache_location

```python
cache_location = None
```

#### wetterdienst.util.network.FileDirCache.get

```python
get(self, key: object, default: list[dict] | None = None) -> list[dict] | None
```

Return the listing stored under key, or default if there is none or it has expired.

#### wetterdienst.util.network.FileDirCache.clear

```python
clear(self) -> None
```

Clear cache.

#### wetterdienst.util.network.FileDirCache.close

```python
close(self) -> None
```

Close the database connections of every thread. The cache opens a new one when it is used again.

### wetterdienst.util.network.HTTPFileSystem

*class* (_HTTPFileSystem)

HTTPFileSystem with cache support.

#### wetterdienst.util.network.HTTPFileSystem.__init__

```python
__init__(
    self,
    use_listings_cache: bool,
    listings_expiry_time: float,
    listings_cache_location: Path | None = None,
    use_certifi: bool = False,
    kwargs = {}
) -> None
```

Initialize the HTTPFileSystem.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `use_listings_cache` | bool | If False, this cache never returns items, but always reports KeyError, |
| `listings_expiry_time` | float | Time in seconds that a listing is considered valid. If None, |
| `listings_cache_location` | Path \| None | Directory path at which the listings cache file is stored. If None, |
| `use_certifi` | bool | If True, use certifi certificate bundle instead of system certificates. |
| `*args` |  | Additional arguments. |
| `**kwargs` |  | Additional keyword arguments. |

##### wetterdienst.util.network.HTTPFileSystem.__init__.get_client_with_guard

```python
get_client_with_guard(client_kwargs = {})
```

Create an aiohttp ClientSession that checks the redirects it follows.

#### wetterdienst.util.network.HTTPFileSystem.last_modified_of

```python
last_modified_of: dict[str, dt.datetime | None] = {}
```

#### wetterdienst.util.network.HTTPFileSystem.dircache

```python
dircache
```

#### wetterdienst.util.network.HTTPFileSystem.ls

```python
ls = sync_wrapper(_ls)
```

### wetterdienst.util.network.NetworkFilesystemManager

*class*

Manage multiple FSSPEC instances keyed by cache expiration time.

Each thread gets its own set of filesystem instances to avoid thread-safety
issues with WholeFileCacheFileSystem's in-memory metadata cache.

#### wetterdienst.util.network.NetworkFilesystemManager.resolve_ttl

```python
resolve_ttl(cache_expiry: CacheExpiry) -> tuple[str, float | int | Literal[False]]
```

Resolve the cache expiration time.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `cache_expiry` | CacheExpiry | The cache expiration time. |

**Returns**

| type | description |
| --- | --- |
| tuple[str, float \\| int \\| Literal[False]] | The cache expiration time as name and value. |

#### wetterdienst.util.network.NetworkFilesystemManager.register

```python
register(
    cls,
    cache_dir: Path,
    cache_expiry: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool,
    use_certifi: bool = False
) -> None
```

Register a new filesystem instance for a given cache expiration time.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `cache_dir` | Path | The cache directory to use for the filesystem. |
| `cache_expiry` | CacheExpiry | The cache expiration time. |
| `client_kwargs` | dict \| None | Additional keyword arguments for the client. |
| `cache_disable` | bool | If True, the cache is disabled. |
| `use_certifi` | bool | If True, use certifi certificate bundle instead of system certificates. |

**Returns**

| type | description |
| --- | --- |
| None | None |

#### wetterdienst.util.network.NetworkFilesystemManager.get

```python
get(
    cls,
    cache_dir: Path,
    cache_expiry: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool,
    use_certifi: bool = False
) -> HTTPFileSystem | WholeFileCacheFileSystem
```

Get a filesystem instance for a given cache expiration time.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `cache_dir` | Path | The cache directory to use for the filesystem. |
| `cache_expiry` | CacheExpiry | The cache expiration time. |
| `client_kwargs` | dict \| None | Additional keyword arguments for the client. |
| `cache_disable` | bool | If True, the cache is disabled |
| `use_certifi` | bool | If True, use certifi certificate bundle instead of system certificates. |

**Returns**

| type | description |
| --- | --- |
| [`HTTPFileSystem`](#wetterdienstutilnetworkhttpfilesystem) \\| WholeFileCacheFileSystem | The filesystem instance. |

### wetterdienst.util.network.list_remote_files_fsspec

```python
list_remote_files_fsspec(
    url: str,
    settings: Settings,
    cache_expiry: CacheExpiry = CacheExpiry.FILEINDEX
) -> list[str]
```

Create a listing of all files of a given path on the server.

The default ttl with ``CacheExpiry.FILEINDEX`` is "5 minutes".

**Parameters**

| name | type | description |
| --- | --- | --- |
| `url` | str | The URL to list files from. |
| `settings` | [`Settings`](#wetterdienstsettingssettings) | The settings to use for the listing. |
| `cache_expiry` | CacheExpiry | The cache expiration time. |

**Returns**

| type | description |
| --- | --- |
| list[str] | A list of all files on the server, or no files if the directory is not there or is empty: a URL ending in `/` |
| list[str] | that lists as itself alone, and whose page is an index (`Index of`) with no link, as nginx answers for an empty |
| list[str] | directory, is the empty directory. No empty listing is kept in the listings cache, a subdirectory's included |
| list[str] | (a year directory of a tree that is empty today), so the next call sees the directory filled. A URL that does |
| list[str] | not end in `/` and lists as itself is a file, and is returned. |

**Raises**

| type | description |
| --- | --- |
| NoInternetError | If no connection could be made after three attempts (no network, a DNS failure, a refusing host), naming the URL, the connection error as its ``__cause__``. A directory that is not there is an answer, `[]`; being offline is not (GH-2640). |
| DownloadError | If the server answered badly: a connection reset or dropped, a timeout, a broken body, an HTTP error status other than 404, or a page that is no index of a directory where a directory was asked for (a CDN's error page answered with a 200, a JSON error), naming the URL, the failure as its ``__cause__`` (GH-3004). A reset, a timeout, a broken body or a 5xx is asked for three times before it is raised, so is a TLS handshake the server fumbled (a wrong version number, an invalid session id, GH-3533); a 4xx once. A certificate that does not verify is raised at the first attempt, with the ``ssl.SSLError`` as its ``__cause__``: asking again would meet the same certificate (GH-3099). |

### wetterdienst.util.network.forget_remote_listing

```python
forget_remote_listing(url: str, settings: Settings, cache_expiry: CacheExpiry) -> None
```

Drop the listing of a directory from the listings cache, so that the next listing asks the server again.

For a listing that has files and is still no answer: a directory that holds the files of its stations but not the
description that goes with them, which DWD uploads next. Kept for the `cache_expiry` of its listing (12 hours for
the metadata), it would have every request skip the directory long after the server has it whole (GH-3834).
The `url` and the `cache_expiry` are those the directory was listed with. Nothing happens where no listing is kept
(the cache is disabled, or the listing is not in it). Best effort: a cache that cannot be opened or written (busy,
read-only) is told in the log, and the caller goes on, as it has its answer without it.

### wetterdienst.util.network.list_remote_directory_fsspec

```python
list_remote_directory_fsspec(
    url: str,
    settings: Settings,
    cache_expiry: CacheExpiry = CacheExpiry.FILEINDEX
) -> list[dict]
```

List the immediate contents (files and subdirectories) of a given path on the server, non-recursively.

Unlike ``list_remote_files_fsspec``, this does not descend into subdirectories, which is useful for
servers exposing a deeply nested directory tree where the folder names themselves carry enough
information (e.g. a date range) to decide which subdirectories are actually worth descending into.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `url` | str | The URL to list the contents of. |
| `settings` | [`Settings`](#wetterdienstsettingssettings) | The settings to use for the listing. |
| `cache_expiry` | CacheExpiry | The cache expiration time. |

**Returns**

| type | description |
| --- | --- |
| list[dict] | A list of fsspec detail dicts (with "name" and "type" keys, among others) for each entry. |

**Raises**

| type | description |
| --- | --- |
| NoInternetError | If no connection could be made after three attempts, as for ``list_remote_files_fsspec`` (GH-2640). |
| DownloadError | If the server answered badly or a TLS check failed, as for ``list_remote_files_fsspec`` (GH-3004, GH-3099), or if a URL ending in `/` lists no entry and its page is no index of a directory (a CDN's error page answered with a 200, a JSON error), which is no empty directory and must not read as no entries. An `Index of` page with no link is `[]` (GH-3834). |
| FileNotFoundError | If the directory is not there. Unlike ``list_remote_files_fsspec``, this does not return no entries. A missing directory is asked for once. |

### wetterdienst.util.network.silence_timeout

```python
silence_timeout(seconds: float) -> ClientTimeout
```

Give the client timeout of a download that gives up after `seconds` of silence: connecting, and each read.

Not a total (a slow link may take longer to fetch a large file, as long as it is not silent), as the numeric
timeout of the client kwargs, which is 30 seconds by default, is not (GH-2258); for a source that is asked first
and may hang, so that a second source is read in time (`noaa/ghcn` `daily`, GH-4230).

### wetterdienst.util.network.download_file

```python
download_file(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False,
    attempts: int = 2,
    max_bytes: int | None = None,
    refetch_before: float | None = None,
    refetch_undated: bool = False,
    fetch_url: str | None = None
) -> File
```

Download a specified file from the server.

A body is taken up to `MAX_DOWNLOAD_BYTES` and a download up to `MAX_DOWNLOAD_SECONDS` in all. One that
runs past either is refused, and is stored as the failure of the download: a `DownloadError` for the
caller of `File.raise_if_exception`, which is not asked for again. A body that is compressed while the
name of the file does not say so is refused too, as whatever reads it as a table would inflate it
without a ceiling.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `url` | str | The URL of the file to download. |
| `cache_dir` | Path | The cache directory to use for the filesystem. |
| `ttl` | CacheExpiry | The cache expiration time. |
| `client_kwargs` | dict \| None | Additional keyword arguments for the client. |
| `cache_disable` | bool | If True, the cache is disabled. |
| `use_certifi` | bool | If True, use certifi certificate bundle instead of system certificates. |
| `attempts` | int | How often a failure worth retrying is tried. One is a download that is not asked again, which a check of a credential wants: it is a question about now, and an answer late is worth no more than none. |
| `max_bytes` | int \| None | The most the body may be, `MAX_DOWNLOAD_BYTES` if not given. A body held in the cache is returned as it is, whatever its size: the ceiling is for what is fetched. |
| `refetch_before` | float \| None | A time, as `time.time()` has it, before which a copy held in the cache is fetched again, for a file that is known to have changed since. The copy stays where it is until the new one has arrived, so a download that fails is a failure and the copy is still held for a call without this to be served from. |
| `refetch_undated` | bool | Whether a copy that no version which kept the date of a download (`File.last_modified`) made is fetched again, once. Such a copy has no record of its date beside it, not even of a missing one, where a copy made since has one, so the new copy is held for good. Held in the same way as for `refetch_before`. |
| `fetch_url` | str \| None | The address a copy that is not held is fetched from, where `url` is only the name the copy is kept under (the key of the cache, never asked for). For a file whose address is made for the request and is gone within the hour, a pre-signed link: kept under a name of its own, the copy is found again by a request that has no link yet (`read_cached_copy`). The address is not logged and is in no error, which name `url`. Where nothing is cached (`cache_disable`, `NO_CACHE`) the file is fetched from it all the same. |

**Returns**

| type | description |
| --- | --- |
| [`File`](#wetterdienstutilnetworkfile) | A BytesIO object containing the downloaded file. |

### wetterdienst.util.network.cached_copy_is_held

```python
cached_copy_is_held(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False
) -> bool
```

Tell whether the cache holds a copy of a url that a download with these arguments would serve.

Takes the arguments the download was made with, because they name the cache it went to. False where nothing is
cached (`NO_CACHE`, `cache_disable`) and where the cache cannot be read: never raises.

### wetterdienst.util.network.read_cached_copy

```python
read_cached_copy(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False
) -> bytes | None
```

Read the copy `download_file` holds under a name, without a request; None where there is none.

For a copy kept under a name that is no address (`download_file`'s `fetch_url`), which a caller that needs a
request to learn the address (a pre-signed link) asks for first, to make that request only on a miss. Takes the
arguments the download was made with, as `drop_cached_file` does, since they name the cache. Reads the copy as a
cache hit does, so a copy that has expired is none. None too where nothing is cached (`NO_CACHE`,
`cache_disable`), where the copy cannot be read, and where the cache cannot be: never raises.

### wetterdienst.util.network.drop_cached_file

```python
drop_cached_file(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False
) -> None
```

Delete the copy `download_file` cached for a url, so that the next call asks the server again.

For a download that arrived (status 200) but whose body the caller found to be a failure -- a
provider that reports an error in the body of an HTTP 200. The cache holds such a body for the
whole `ttl` like any other, and the caller would read the failure back without asking.

Takes the arguments the download was made with, because they name the cache it went to: a
different `ttl` or different `client_kwargs` is a different directory. Nothing happens when the
download was not cached (`NO_CACHE`, `cache_disable`) or when nothing is held for the url. Only
the cached copy is deleted: fsspec keeps the line in its metadata file, which no longer counts
as a hit once the copy is gone.
Never raises: a cache that cannot be written to has not kept the failure either.

### wetterdienst.util.network.cached_file_time

```python
cached_file_time(
    url: str,
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False
) -> float | None
```

Tell when the copy `download_file` holds for a url was made, as `time.time()` has it; None where none is held.

Takes the arguments the download was made with, as `drop_cached_file` does, since they name the cache. Read from
the metadata file, merged into this thread's memory of it, where the file has changed: the copy was most likely
made by another thread.
Never raises: a cache that cannot be read holds no copy.

### wetterdienst.util.network.post_file

```python
post_file(
    url: str,
    auth: tuple[str, str] | None = None,
    client_kwargs: dict | None = None,
    use_certifi: bool = False
) -> File
```

Post to a URL and return the response body.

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

**Parameters**

| name | type | description |
| --- | --- | --- |
| `url` | str | The URL to post to. |
| `auth` | tuple[str, str] \| None | Username and password for HTTP basic auth, if the endpoint wants them. |
| `client_kwargs` | dict \| None | Additional keyword arguments for the client, ``timeout`` among them. |
| `use_certifi` | bool | If True, use certifi certificate bundle instead of system certificates. |

**Returns**

| type | description |
| --- | --- |
| [`File`](#wetterdienstutilnetworkfile) | A File holding the response body, or the exception that stopped it. |

### wetterdienst.util.network.Refusal

*class*

What a provider answered a request it refused with a 4xx (a 404 is none): the status, its body and its wait.

Read from the first answer, as it arrives (`_note_refusal`): the provider is not asked again to say why. It is on
the `File` of the failed download (`File.refusal`), never cached and never logged.

#### wetterdienst.util.network.Refusal.status

```python
status: int
```

The HTTP status of the answer.

#### wetterdienst.util.network.Refusal.body

```python
body: str = field(repr=False)
```

The whole body, as text, for a provider to match what it says in it: at most 64 KiB, so a reason that follows a
long echo of the request is within it. Empty where it was longer than that, did not arrive in 15 seconds or could
not be read. Never logged, put into a message or shown whole: `excerpt` is what may be.

#### wetterdienst.util.network.Refusal.retry_after

```python
retry_after: int | None = None
```

Seconds after which the provider says the request may be made again, where it says (`retry_after_of`).

#### wetterdienst.util.network.Refusal.excerpt

```python
excerpt: str
```

Give the first `REFUSAL_BODY_CHARS` characters of the body, the part that may be shown.

#### wetterdienst.util.network.Refusal.__init__

```python
__init__(self, status: int, body: str, retry_after: int | None = None) -> None
```

### wetterdienst.util.network.retry_after_of

```python
retry_after_of(headers: Mapping[str, str], now: dt.datetime | None = None) -> int | None
```

Read the seconds a refusal asks the caller to wait from its headers, None where it asks none that is believed.

`Retry-After` is seconds or an HTTP date; `RateLimit-Reset` and `X-RateLimit-Reset` are seconds, or, from a billion
on, the epoch second the limit resets at. A wait that is not positive or is past a day (`_RETRY_AFTER_MAX_SECONDS`)
is none: nothing a header says is trusted to be sane.

### wetterdienst.util.network.download_files

```python
download_files(
    urls: list[str],
    cache_dir: Path,
    ttl: CacheExpiry = CacheExpiry.NO_CACHE,
    client_kwargs: dict | None = None,
    cache_disable: bool = False,
    use_certifi: bool = False,
    refetch_before: Mapping[str, float] | None = None
) -> list[File]
```

Download multiple files from the server concurrently.

`refetch_before` names, by url, the time before which the copy held of a file is fetched again (`download_file`).

Once a download is answered with a 429 the provider has said to wait, and the files that were not yet begun are not
asked (GH-4053): each is a `File` that carries the same refusal, as a 429 that was not asked for, so that
`File.is_rate_limited` is true and `raise_if_exception` raises the `ProviderRateLimitError` with the wait the
provider sent. The downloads that were under way end as they would.
