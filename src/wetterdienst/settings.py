# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Settings for the wetterdienst package."""

from __future__ import annotations

import atexit
import contextlib
import functools
import json
import logging
import os
import platform
import re
import shutil
import tempfile
import threading
from collections.abc import Iterable, Mapping
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Self

import platformdirs
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SecretStr,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
)

from wetterdienst.metadata.renamed_options import COVERAGE_OPTIONS, OLD_OPTIONS, RENAMED_OPTIONS
from wetterdienst.options import (
    REMOVED_ESTIMATE_OPTIONS,
    REMOVED_ESTIMATE_OPTIONS_REASON,
    Options,
    _decode_nested_as_json_would,
)
from wetterdienst.util.hosts import normalize_host, split_listen_address
from wetterdienst.util.limits import DEFAULT_MAX_DOWNLOAD_BYTES, parse_bytes, register

log = logging.getLogger(__name__)

#: the REST API's limits and timeout, by default (GH-3065); a host sets them with the `WD_RESTAPI_*` settings.
#: The stations one `values` or `history` request may read: the number `request.stations.ids` of the `metadata`
#: block lists
RESTAPI_MAX_STATIONS = 100
#: the rows one answer sent as a single body (json, geojson, an image) may have. Measured (GH-4899): while it is built
#: such an answer holds about 1 KB a row of json (a quarter of that for csv), five times the 200 bytes of its
#: body: 500,000 rows are a body of about 100 MB and 0.5 GB for one request (89.6 MB and 434 MB over an idle server
#: for 446,824 rows), and 12 such answers at once, served one after the other by the rows budget below, peaked at
#: 2.3 GB of the process because the allocator keeps what the answers before gave back. A host with less than about
#: 2.5 GB for the backend sets it lower (`docs/web-app/run-your-own.md`). A century of daily readings is
#: 36,500 rows a parameter
RESTAPI_MAX_ROWS = 500_000
#: the rows of an answer streamed (ndjson, csv), which is held one station at a time: bounded by the time it takes
RESTAPI_MAX_STREAM_ROWS = 10_000_000
#: the files one request may ask a provider for, where a reader asks file by file and can count them beforehand
#: (GH-5316): a week, a day or a year to a file, so a long window is thousands of requests from one of ours
RESTAPI_MAX_FILES = 1000
#: the rows the answers being built hold all together, over every request (GH-4899): a request that would pass it
#: waits for the others to be sent (`ui.row_budget`), and one of more rows than the whole budget is served alone. As
#: many as one answer may have (`RESTAPI_MAX_ROWS`), so that the largest answer fits an idle server and then holds it
#: alone; measured, a budget of 400,000 and one of 500,000 gave the same peaks. At about 1 KB a row that is 0.5 GB at
#: the peak, and the allocator keeps half to four fifths of the peak after large answers, by the load (not a leak:
#: the measured memory stops growing). Size it as the docs say (`docs/web-app/run-your-own.md`). 0 for none
RESTAPI_MAX_ROWS_IN_FLIGHT = 500_000
#: the groups of the answer of `statistics`, which is built and sent as one body and held as the stations are read:
#: measured: 50,000 groups take 13 to 30 MB, by the aggregates asked for
RESTAPI_MAX_GROUPS = 50_000
#: seconds a request may take before its answer begins; a reverse proxy usually gives up after 60
RESTAPI_TIMEOUT = 60.0
#: seconds a client of a stream (ndjson, csv), or of a large answer (`ui.middleware`), may take nothing of it before its
#: connection is cut, which gives back the request's place and rows (GH-4947, GH-5018). Twice the five minutes after
#: which the app's proxy lets a client of its own go (`STALLED_AFTER_MS` of `app/server/utils/streamProxy.ts`), so that
#: the app's watchdog ends first: behind it the server sees the app take nothing only after the app's client has
RESTAPI_STALL_TIMEOUT = 600.0
#: the requests under `/api` a server works on at once (GH-3089). Each holds a thread of the pool (40 by default)
#: until its handler is done, also after a timeout answered it, so the cap bounds the threads (and until its answer is
#: handed to the server, GH-5018); it leaves the
#: rest of the pool to the routes it does not count, such as `/health`. A request that waits for the rows budget
#: (`RESTAPI_MAX_ROWS_IN_FLIGHT`) is not counted, but no more of them wait than the cap lets work, and the pool
#: keeps 8 threads for the others where the cap leaves room (GH-4899). 20, not 32: the rows budget bounds the large
#: answers, and, for DWD observation, the files they read (GH-4946); where a provider's files are not counted every
#: request that works holds the file it reads (about 35 MB of a DWD station of 446,824 rows, measured), so the cap
#: bounds the small ones; 20 keeps room for 12 waiters in the pool, where 32 would keep none
RESTAPI_MAX_CONCURRENT = 20
#: the stations beyond the one in hand whose files a read of many stations fetches meanwhile (GH-3454), so that this
#: many connections to a host are open besides the one of the station in hand. Measured on a local upstream (100
#: stations of one 43 kB file each, 15 ms of parsing each, cold cache): 17.5 s one station after the other, 4.3 s with
#: 4 ahead and 4.7 s with 8 on a profile of 120 ms latency and 8 MB/s; 59.5 s, 14.5 s and 9.5 s at 500 ms and 1.5 MB/s
FETCH_AHEAD = 4
#: the most `fetch_ahead` may be set to, and the most connections to one host that all the reads of the process make
#: for their fetch-ahead together. The behaviour of DWD's servers under parallel connections is not measured
FETCH_AHEAD_MAX = 8

#: what pydantic renders a secret as, and so what a credential looks like after a JSON round-trip
_MASK = "*" * 10


def _as_given(value: object) -> object:
    """Pass an element of a credential pair on for the field to wrap, an all-digit one as its text.

    A secret is passed through as it is: ``str()`` of a ``SecretStr`` is its mask, so a pair that
    has already been validated once -- which is what a ``model_dump()`` round-trip hands back --
    would come back as ten asterisks and fail at the provider later with nothing to say why. An
    ``int`` is taken as its decimal text: the environment decodes a pair as JSON where it parses,
    so an all-digit id arrives as one (JSON has no number with a leading zero, so such an id must
    be quoted in a pair). Anything else -- ``null``, ``true``, a float, an object -- is left for the field to
    refuse, which names the element; ``str()`` took the text of its repr, ``'None'`` or ``'True'``,
    for the credential (GH-2434).
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def _stripped(value: object) -> object:
    """Pass a credential, or an element of a pair, on without the whitespace around its text (GH-2557).

    A secret is read out for it, and the field wraps the text again. An element that is no text is
    passed on as `_as_given` does, for the field to refuse or take.
    """
    if isinstance(value, SecretStr):
        value = value.get_secret_value()
    if isinstance(value, str):
        return value.strip()
    return _as_given(value)


def _blank_first(first: object, second: object, *, none_ok: bool = False) -> bool:
    """Tell a pair whose first element is blank from one that is refused, for the first to read as unset.

    The second element must be text that is not the mask a dumped credential leaves behind, or none
    where `none_ok` says a pair may have none (a Frost secret): anything else is passed on for the
    field, or the mask check, to refuse, as it was before the first element was read as blank
    (GH-2557).
    """
    return first == "" and ((second is None and none_ok) or (isinstance(second, str) and second != _MASK))


def reveal(secret: SecretStr | None) -> str | None:
    """Return what a secret holds, or None where there is no secret.

    The one place a credential is meant to be read back out, so that the sites that need the value
    say plainly that they are taking it out of hiding.
    """
    return secret.get_secret_value() if secret is not None else None


_OPEN_DATA_KEY_WARNED = threading.Event()
#: whether the settings being built were given an Open Data key of KNMI (`Settings.note_the_open_data_key`)
_OPEN_DATA_KEY_GIVEN: ContextVar[bool] = ContextVar("_open_data_key_given", default=False)
#: the names of the settings that the caller passed to the `Settings` being built, not those the environment or `.env`
#: gave (`Settings.settings_customise_sources`, read by `model_post_init`, cleared when a construction ends); None where
#: nothing is being built
_ARGUMENTS_GIVEN: ContextVar[frozenset[str] | None] = ContextVar("_arguments_given", default=None)


#: the limits registered per cache directory, each with what its field takes
_REGISTERED_LIMITS = (
    ("max_download_bytes", TypeAdapter(Annotated[int, Field(gt=0)])),
    ("cache_max_bytes", TypeAdapter(Annotated[int, Field(ge=0)])),
)


def _warn_about_the_open_data_key() -> None:
    """Say once for the process that `WD_AUTH__KNMI` is ignored, and which setting is needed instead."""
    if not _OPEN_DATA_KEY_WARNED.is_set():
        _OPEN_DATA_KEY_WARNED.set()
        log.warning(
            "WD_AUTH__KNMI (auth.knmi), the key of KNMI's Open Data API, is ignored: wetterdienst reads KNMI from its "
            "EDR API now, which needs a key of that API in WD_AUTH__KNMI_EDR "
            "(https://developer.dataplatform.knmi.nl/edr-api). Remove WD_AUTH__KNMI."
        )


class Auth(BaseModel):
    """Authentication credentials for providers requiring API keys.

    Held as `SecretStr`, so that rendering the settings -- or a request, whose dataclass repr embeds
    them -- does not print them. They are not logged anywhere in normal operation; what exposes them
    is every ordinary way of looking at an object on a failure path: a pytest assertion diff, an
    unhandled traceback, `print(request)`, a debugger, a notebook. Anyone pasting such a traceback
    into an issue or a CI log would publish every credential they had configured (GH-1920).

    `reveal()` takes a value back out, and is the only thing that should.
    """

    # a credential assigned after construction (`settings.auth.aemet = ...`) is wrapped, split and
    # checked as one given to the constructor is; without it a plain `str` was kept, which `reveal()`
    # could not read and which printed as it was (GH-2387)
    # a credential refused is not repeated in the error, which pydantic otherwise echoes as its
    # `input_value` -- and a malformed credential is the one whose traceback gets pasted (GH-2435)
    model_config = ConfigDict(validate_assignment=True, hide_input_in_errors=True)

    aemet: SecretStr | None = Field(default=None)
    # the key of KNMI's EDR API, which is the only source of `knmi/observation` since GH-3928; the key of the Open Data
    # API that `WD_AUTH__KNMI` held is dropped with a warning (`Settings.note_the_open_data_key`)
    knmi_edr: SecretStr | None = Field(default=None)
    metno_frost: tuple[SecretStr, SecretStr] | None = Field(default=None)
    ceda: tuple[SecretStr, SecretStr] | None = Field(default=None)

    @field_validator("aemet", "knmi_edr", "metno_frost", "ceda", mode="before")
    @classmethod
    def reject_a_masked_credential(cls, value: object) -> object:
        """Refuse the mask that a dumped credential leaves behind.

        Dumping the settings to JSON writes ten asterisks where a credential is -- that is the point
        of holding them as secrets. Reading such a dump back would otherwise take the mask for the
        credential and fail at the provider much later, with nothing at all to say why.
        """
        items = value if isinstance(value, (tuple, list)) else (value,)
        for item in items:
            text = item.get_secret_value() if isinstance(item, SecretStr) else item
            if text == _MASK:
                msg = "the value is the mask a dumped credential leaves behind, not a credential"
                raise ValueError(msg)
        return value

    @field_validator("aemet", "knmi_edr", mode="before")
    @classmethod
    def strip_a_key(cls, value: object) -> object:
        """Keep a key without the whitespace around it, text of nothing but whitespace reading as unset.

        The padding arrives from a `.env` value or a file saved with CRLF endings, and was sent to the
        provider as part of the key, which refused it with nothing to say why (GH-2557). Only text is
        stripped: any other value is passed on as it is, for the field to take or refuse.
        """
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("metno_frost", mode="before")
    @classmethod
    def validate_metno_frost(
        cls,
        value: object,
    ) -> object:
        """Parse the Frost (client_id, secret) pair, a lone client id counting as one with no secret.

        An all-digit client id arrives as an `int`, as the environment decodes a nested value as JSON
        where it parses, and is still an id. Text starting with `[` is a pair, not a client id: it is
        decoded as JSON, and refused where it does not decode (GH-2464). Other text is refused, before
        any decoding, where it holds a character a client id cannot, such as `id:secret` (GH-2487). A
        lone client id is the text stripped of the whitespace around it, and text of nothing but
        whitespace, or an empty one, is no client id but unset (GH-2542). The same goes for the
        elements of a pair: each is kept without its padding, and a pair whose client id is blank is
        unset, as a lone one is, where it sent empty Basic auth (GH-2557). A mapping, or any other
        value that is not iterable -- a float, `true`, a JSON object -- is left for the field to
        refuse, which names it, where reading it as a pair failed with a bare `TypeError` or took
        the object's keys (GH-2379).
        """
        if value is None:
            return None
        value = _as_given(value)
        if isinstance(value, (str, SecretStr)):
            given = value.get_secret_value() if isinstance(value, SecretStr) else value
            text = given.strip()
            # a client id is a UUID and never starts with `[`, so such text is a pair: the
            # environment hands one on as its raw text where it is not valid JSON, and it was taken
            # whole as the client id, secret and all. One given as text in Python is read as the
            # environment reads it (GH-2464)
            if not text.startswith("["):
                # nor does it hold a character a Frost client id cannot -- anything but ASCII letters,
                # digits and `-`. Text that does is a pair written as `id:secret` (the shape
                # WD_AUTH__CEDA takes), `id,secret`, `id;secret` or `("id", "secret")`, which was
                # taken whole as the client id. The message stays constant, as the text holds the
                # secret (GH-2487). The mask a dumped credential leaves behind is left for the check
                # that names it, which compares it as given, so a padded mask is refused here
                if given != _MASK and re.search(r"[^0-9A-Za-z-]", text):
                    msg = (
                        'metno_frost is not a client id (letters, digits and "-" only); '
                        'write a pair as ["client_id", "secret"]'
                    )
                    raise ValueError(msg)
                # the client id is the stripped text, as it is the text that was checked: a newline
                # from a `.env` value, a `\r` from a file saved with CRLF endings, or an NBSP was
                # sent on as part of the id. Text with nothing but whitespace, or none, is no client
                # id, and reads as unset, as an empty value in the environment does (GH-2542)
                return (text, "") if text else None
            # decoding text that starts with `[` gives a list or fails: a `JSONDecodeError`, a
            # `ValueError` for an integer too long to convert, a `RecursionError` for nesting too
            # deep. The refusal is raised outside the handler, so that the decode error, which holds
            # the text it failed on, is not kept as its context
            decoded = None
            with contextlib.suppress(ValueError, RecursionError):
                decoded = json.loads(text)
            if decoded is None:
                msg = 'metno_frost looks like a pair but is not valid JSON: write it as ["client_id", "secret"]'
                raise ValueError(msg)
            value = decoded
        if isinstance(value, Mapping) or not isinstance(value, Iterable):
            return value
        as_tuple = tuple(value)
        if len(as_tuple) != 2:
            msg = f"metno_frost must be a (client_id, secret) pair, got {len(as_tuple)} element(s)"
            raise ValueError(msg)
        client_id, secret = _stripped(as_tuple[0]), _stripped(as_tuple[1])
        if _blank_first(client_id, secret, none_ok=True):
            return None
        # a client id with no secret, as a lone client id gives (GH-2434)
        return client_id, "" if secret is None else secret

    @field_validator("ceda", mode="before")
    @classmethod
    def validate_ceda(
        cls,
        value: object,
    ) -> object:
        """Parse the CEDA (username, password) pair, e.g. from ``WD_AUTH__CEDA=username:password``.

        A mapping, or a value that is neither that text nor iterable -- a number, `true` or a JSON
        object, which the environment decodes as JSON -- is left for the field to refuse, which names
        it, where reading it as a pair failed with a bare `TypeError` or took the object's keys
        (GH-2379). Text starting with `[` is a pair, not `username:password`: it is decoded as JSON,
        and refused where it does not decode (GH-2483). Each half is kept without the whitespace
        around it, and text of nothing but whitespace, or a pair with a blank username, is unset
        (GH-2557).
        """
        if value is None:
            return None
        if isinstance(value, SecretStr):
            # the pair given as a single secret: read it out to split it, and the halves are wrapped
            # again by the field
            value = value.get_secret_value()
        if isinstance(value, str):
            if not value.strip():
                return None
            # an account name is not expected to start with `[`, so such text is a pair: the
            # environment hands one on as its raw text where it is not valid JSON, and it was split
            # at the first colon in it, brackets and quotes kept in both halves. One given as text in
            # Python is read as the environment reads it
            if value.lstrip().startswith("["):
                # decoding gives a list or fails: a `JSONDecodeError`, a `ValueError` for an integer
                # too long to convert, a `RecursionError` for nesting too deep. The refusal is raised
                # outside the handler, so that the decode error, which holds the text it failed on,
                # is not kept as its context
                decoded = None
                with contextlib.suppress(ValueError, RecursionError):
                    decoded = json.loads(value.strip())
                if decoded is None:
                    msg = 'ceda looks like a pair but is not valid JSON: write it as ["username", "password"]'
                    raise ValueError(msg)
                value = decoded
            else:
                username, sep, password = value.partition(":")
                if not sep:
                    msg = "ceda must be given as 'username:password'"
                    raise ValueError(msg)
                username, password = username.strip(), password.strip()
                return None if _blank_first(username, password) else (username, password)
        if isinstance(value, Mapping) or not isinstance(value, Iterable):
            return value
        as_tuple = tuple(value)
        if len(as_tuple) != 2:
            msg = f"ceda must be a (username, password) pair, got {len(as_tuple)} element(s)"
            raise ValueError(msg)
        username, password = _stripped(as_tuple[0]), _stripped(as_tuple[1])
        return None if _blank_first(username, password) else (username, password)


def default_cache_dir(appname: str = "wetterdienst") -> Path:
    """Return the user's cache directory for `appname`, or a temporary one where there is no home.

    platformdirs 4.12 raises `RuntimeError` where no home directory resolves (HOME unset and the
    uid missing from the password database), and earlier versions returned the path with its `~`
    unexpanded, which became a directory named `~` below the working directory. Either way
    `Settings()` used to fail or misplace the cache, even with the cache disabled (GH-2408).
    """
    try:
        path = platformdirs.user_cache_dir(appname=appname)
    except RuntimeError:
        path = None
    if path is not None and not path.startswith("~"):
        return Path(path)
    # `functools.cache` lets two threads that miss at once both make a directory
    with _temporary_cache_dir_lock:
        return _temporary_cache_dir(appname)


_temporary_cache_dir_lock = threading.Lock()


def _after_fork_in_child() -> None:
    """Give a forked process a lock that no thread of the parent holds (GH-5075)."""
    global _temporary_cache_dir_lock  # noqa: PLW0603
    _temporary_cache_dir_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


@functools.cache
def _temporary_cache_dir(appname: str) -> Path:
    """Create one private temporary cache directory per process, removed when the process exits.

    `mkdtemp` rather than a fixed name below the shared temporary directory, which another user
    could create first and fill. A `SettingsError` where none can be made, which the CLI and the
    REST API tell as they tell an invalid setting.
    """
    try:
        path = Path(tempfile.mkdtemp(prefix=f"{appname}-"))
    except OSError as error:
        msg = (
            f"no directory for the {appname} cache: the home directory could not be determined and no "
            "temporary directory could be created; set WD_CACHE_DIR to a writable directory, or HOME"
        )
        raise SettingsError(msg) from error
    atexit.register(_remove_unless_forked, path, os.getpid())
    log.warning(
        f"the home directory could not be determined, so the {appname} cache is kept in {path} and "
        "removed when this process exits; set WD_CACHE_DIR, or HOME, to keep it across runs"
    )
    return path


def _remove_unless_forked(path: Path, pid: int) -> None:
    """Remove `path` at exit, unless this is a forked child of the process that made it.

    A child inherits the exit handler with the directory, and one exiting first -- a recycled
    server worker -- would remove it from under its parent and its siblings.
    """
    if os.getpid() == pid:
        shutil.rmtree(path, ignore_errors=True)


def _default_fsspec_client_kwargs() -> dict[str, Any]:
    """Return the client kwargs every request goes out with unless the caller says otherwise."""
    return {
        "headers": {"User-Agent": f"wetterdienst/{__import__('wetterdienst').__version__} ({platform.system()})"},
        "timeout": 30,
    }


def _merge_fsspec_client_kwargs(given: dict[str, Any]) -> dict[str, Any]:
    """Lay the caller's client kwargs over the defaults, a key the caller gives winning.

    ``headers`` is merged one level deeper, so that a header of the caller's own does not drop the
    User-Agent. Header names are case-insensitive, so a default header is left out where the caller
    gives the same name in any spelling; keeping both would send it twice. Headers given as anything
    but a plain dict -- aiohttp also takes a list of pairs, or a ``CIMultiDict`` that may repeat a
    name -- are used as they are, since copying them into a dict would drop a repeated header.
    """
    defaults = _default_fsspec_client_kwargs()
    merged = {**defaults, **given}
    headers = given.get("headers")
    if isinstance(headers, dict):
        named = {str(name).lower() for name in headers}
        merged["headers"] = {
            **{name: value for name, value in defaults["headers"].items() if name.lower() not in named},
            **headers,
        }
    return merged


def _masked(value: object, *, keep_numbers: bool = False) -> object:
    """Mask every leaf of a client kwargs value, keeping the names of dict keys, booleans and ``None``.

    The value is the one the settings hold, not a JSON dump of it: aiohttp takes objects JSON cannot
    hold, such as a ``ClientTimeout`` or a ``yarl.URL``. Those are leaves like any other and are
    masked, so that rendering cannot raise (GH-2623).
    """
    if isinstance(value, dict):
        return {_key_of(key): _masked(item, keep_numbers=keep_numbers) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_masked(item, keep_numbers=keep_numbers) for item in value]
    # a number is kept only where it is a plain, bounded one: NaN and infinity are no JSON, and an
    # int of thousands of digits cannot be printed. Both compare false here, so they are masked
    if (
        value is None
        or isinstance(value, bool)
        or (keep_numbers and isinstance(value, (int, float)) and abs(value) < 10**9)
    ):
        return value
    return _MASK


def _key_of(key: object) -> str:
    """Return a dict key as the text it renders as: a name stays, anything else is masked."""
    return key if isinstance(key, str) else _MASK


def _redacted_client_kwargs(kwargs: object) -> Any:  # noqa: ANN401
    """Return the client kwargs rendered, see `_redact_client_kwargs`; anything but a dict is masked whole."""
    return _redact_client_kwargs(kwargs) if isinstance(kwargs, dict) else _masked(kwargs)


def _redact_client_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Return ``fsspec_client_kwargs`` as the settings render them, every value masked but the harmless.

    The kwargs are handed to aiohttp as they are, so they may hold a proxy URL with its
    ``user:password@``, ``proxy_auth``, cookies, or request headers such as ``Authorization`` or
    ``X-Auth-Token``. Which of those carry a secret cannot be listed, so this fails closed: all is
    masked, a URL included, since cutting the userinfo from one takes a parser that agrees with the
    client's. What stays is a numeric timeout, the User-Agent header, booleans, ``None`` and the
    names of keys and headers, which say what was configured. ``kwargs`` are the ones the settings
    hold, not a JSON dump: a value JSON cannot hold, such as a ``ClientTimeout``, is masked like the
    rest, so that this cannot raise.
    """
    redacted = {}
    for key, value in kwargs.items():
        if key == "headers" and isinstance(value, dict):
            redacted[key] = {
                _key_of(name): item
                if isinstance(name, str) and name.lower() == "user-agent" and isinstance(item, str)
                else _masked(item)
                for name, item in value.items()
            }
        else:
            redacted[_key_of(key)] = _masked(value, keep_numbers=key == "timeout")
    return redacted


def _removed_ts_settings(names: Iterable[object]) -> list[str]:
    """Return the names that are ``ts_*`` settings Settings had until options took them over (GH-2639, GH-3128)."""
    options = {*Options.model_fields, *OLD_OPTIONS}
    return sorted(name for name in names if isinstance(name, str) and name.startswith("ts_") and name[3:] in options)


class Settings(BaseSettings):
    """Settings for the wetterdienst package."""

    model_config = SettingsConfigDict(
        env_file=".env",
        # UTF-8 on every Python, not the locale's encoding: Python 3.15 reads text as UTF-8 by default
        # (PEP 686) and earlier versions on Windows read the ANSI code page, so a `.env` holding a
        # non-ASCII value would otherwise mean different things by version
        env_file_encoding="utf-8",
        # read only the settings from `.env`, as from the environment. A `.env` is often shared with
        # other programs, and by default each of its other keys is handed on too, which the settings
        # refuse as no field of theirs: one line of someone else's made every `Settings()` fail and
        # echoed its value (GH-2349). The constructor still refuses a keyword that is no setting
        dotenv_filtering="only_existing",
        env_ignore_empty=True,
        env_prefix="WD_",
        env_nested_delimiter="__",
        # a field assigned after construction is checked as one given to the constructor is, and the
        # model validators below run again; without it a value out of bounds or outside its choices
        # was taken as it was and failed later, far from the assignment (GH-2342)
        validate_assignment=True,
        # the error does not repeat the value refused: `Auth`'s own setting hides it only in an error
        # raised by `Auth` itself, not in one raised through the settings, and a value given for
        # `auth` as a whole, or for `fsspec_client_kwargs` with its headers, is echoed here (GH-2435)
        hide_input_in_errors=True,
    )

    cache_disable: bool = Field(default=False)
    cache_dir: Path = Field(default_factory=default_cache_dir)
    # a live progress bar on stderr while a request is read (GH-5212), for scripts and notebooks. The command line
    # decides for itself (a bar in a terminal), and the REST API and MCP server show none, whatever this says
    progress: bool = Field(default=False)
    fsspec_client_kwargs: dict[str, Any] = Field(default_factory=_default_fsspec_client_kwargs)
    auth: Auth = Field(default_factory=Auth)
    use_certifi: bool = Field(default=False)
    # the most a single download may be, counted on the bytes as they arrive after a `Content-Encoding` is undone
    # (GH-4903); a provider whose files are larger has a ceiling of its own that this cannot lower (`util/limits.py`)
    max_download_bytes: int = Field(default=DEFAULT_MAX_DOWNLOAD_BYTES, gt=0)
    # the most the downloaded files in the cache directory may take together; over it the files least recently used go
    # first, down to about 90 % of it (GH-4904). 0 for no limit, which is the default of the library and the command
    # line; the official image sets one. The listings database is not counted (`util/cache_eviction.py`)
    cache_max_bytes: int = Field(default=0, ge=0)
    # the stations after the one a read is at that have their files fetched while it is parsed (GH-3454); each is one
    # connection to the host at once. 0 switches it off: the files are fetched one station after the other
    fetch_ahead: int = Field(default=FETCH_AHEAD, ge=0, le=FETCH_AHEAD_MAX)
    # the limits of the REST API and the MCP tools (GH-3065): a request that would pass one is refused before
    # anything is downloaded, with a 400 that says which and how to narrow the request. 0 switches a limit off.
    # The library and the CLI, whose caller is the host's own user, have none
    restapi_max_stations: int = Field(default=RESTAPI_MAX_STATIONS, ge=0)
    restapi_max_rows: int = Field(default=RESTAPI_MAX_ROWS, ge=0)
    # the rows the answers being built hold together, over every request (GH-4899): one that would pass it waits for
    # the others, up to a share of the timeout, else a 503 `server-busy`. 0 switches the budget off
    restapi_max_rows_in_flight: int = Field(default=RESTAPI_MAX_ROWS_IN_FLIGHT, ge=0)
    restapi_max_stream_rows: int = Field(default=RESTAPI_MAX_STREAM_ROWS, ge=0)
    restapi_max_files: int = Field(default=RESTAPI_MAX_FILES, ge=0)
    restapi_max_groups: int = Field(default=RESTAPI_MAX_GROUPS, ge=0)
    # seconds a request may take until its answer begins (and a streamed answer between two of its chunks),
    # else a 504, and the work of the request stops at the next station or file (GH-4429). 0 switches the timeout off
    restapi_timeout: float = Field(default=RESTAPI_TIMEOUT, ge=0, allow_inf_nan=False)
    # seconds a client of a streamed or large answer may take nothing of it before its connection is cut (GH-4947,
    # GH-5018). 0: never
    restapi_stall_timeout: float = Field(default=RESTAPI_STALL_TIMEOUT, ge=0, allow_inf_nan=False)
    # the requests under `/api` served at once (GH-3089), counted until the handler is done and the answer handed to
    # the server, else a 503 with `Retry-After`. 0 switches the cap off
    restapi_max_concurrent: int = Field(default=RESTAPI_MAX_CONCURRENT, ge=0)
    # whether the REST API and the MCP tools stop asking, for 30 seconds, a host that refused or did not accept two
    # connections begun a second or more apart, or that took the connection and answered neither of two addresses
    # within the client timeout (GH-4902, `util/host_breaker.py`): the requests to it fail at once and do not keep their
    # place. The library and the command line always ask
    restapi_host_breaker: bool = Field(default=True)
    # the `Host` names the REST API and the MCP endpoint answer to (GH-3087), a comma-separated list; any other `Host`
    # is a 400. Empty: any, which is what a server behind a proxy wants. `wetterdienst restapi` with a loopback
    # `--listen` sets it to the loopback names for its own process unless it is given
    restapi_allowed_hosts: Annotated[tuple[str, ...], NoDecode] = Field(default=())
    # whether the REST API answers the chart formats (`html`, `png`, `jpg`, `svg`, `pdf`) of `stations`,
    # `values`, `interpolate` and `summarize` (GH-4461). Off: such a request is a 403 before anything is read, since
    # a chart takes the server's time and memory: vl-convert draws one at a time (GH-3238). The library, the command
    # line and the app, which draws its own, are not affected, and the MCP tools offer no chart
    restapi_plotting: bool = Field(default=False)
    # the address (`host:port`) the REST API serves the usage metrics for Prometheus at, on a port of their own
    # (GH-5103). Unset: nothing is counted or served. Needs the `metrics` extra
    restapi_metrics_listen: str | None = Field(default=None)

    # whether the settings were given a key of KNMI's Open Data API, which is dropped (`note_the_open_data_key`)
    _open_data_key_set: bool = PrivateAttr(default=False)
    #: the settings this was given as arguments, or assigned: what `register_the_download_ceiling` keeps apart from
    #: what the environment gave
    _arguments: frozenset[str] = PrivateAttr(default_factory=frozenset)

    @property
    def open_data_key_set(self) -> bool:
        """Tell whether a `knmi` key (`WD_AUTH__KNMI`) was given, that of the Open Data API, which is no longer read.

        It is dropped, so that nothing is sent with it; `knmi/observation` says why it needs the EDR key instead.
        """
        return self._open_data_key_set

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],  # noqa: ARG003
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Take the sources as they are, but have the environment and `.env` refuse a value nested too deeply.

        And note which settings the caller passed: `model_fields_set` holds a value of the environment as well, and
        nothing in the validated model says which it was (`model_post_init` reads this).
        """
        given = getattr(init_settings, "init_kwargs", None)
        _ARGUMENTS_GIVEN.set(frozenset(given) if isinstance(given, Mapping) else None)
        return (
            init_settings,
            _decode_nested_as_json_would(env_settings),
            _decode_nested_as_json_would(dotenv_settings),
            file_secret_settings,
        )

    if TYPE_CHECKING:
        # What a type checker reads as the constructor: the fields as keyword-only arguments, so that a
        # misspelt setting or a value of the wrong type is reported where it is written (GH-3042).
        # `BaseSettings.__init__` takes `**values: Any`, which hides them; the one below does the work.
        # `tests/test_settings.py` holds this signature to `Settings.model_fields`. A field takes what its
        # validator coerces to it. A ``ts_*`` setting is refused (`refuse_removed_ts_settings`), so it is no argument.
        def __init__(
            self,
            /,
            *,
            cache_disable: bool = ...,
            cache_dir: str | Path = ...,
            progress: bool = ...,
            fsspec_client_kwargs: Mapping[str, Any] = ...,
            auth: Auth | Mapping[str, Any] = ...,
            use_certifi: bool = ...,
            max_download_bytes: int | str = ...,
            cache_max_bytes: int | str = ...,
            fetch_ahead: int = ...,
            restapi_max_stations: int = ...,
            restapi_max_rows: int = ...,
            restapi_max_rows_in_flight: int = ...,
            restapi_max_stream_rows: int = ...,
            restapi_max_groups: int = ...,
            restapi_max_files: int = ...,
            restapi_timeout: float = ...,
            restapi_stall_timeout: float = ...,
            restapi_max_concurrent: int = ...,
            restapi_host_breaker: bool = ...,
            restapi_allowed_hosts: str | list[str] | tuple[str, ...] = ...,
            restapi_plotting: bool = ...,
            restapi_metrics_listen: str | None = ...,
        ) -> None:
            """Build the settings from the fields, which the environment and `.env` fill where they are not given."""

    else:

        def __init__(self, /, **values: Any) -> None:  # noqa: ANN401
            """Build the settings, and leave the arguments noted for the next one to no one, built or refused."""
            try:
                super().__init__(**values)
            finally:
                _ARGUMENTS_GIVEN.set(None)

    @model_validator(mode="before")
    @classmethod
    def note_the_open_data_key(cls, data: object) -> object:
        """Drop a `knmi` key, the key of KNMI's Open Data API, and note that it was given (GH-3928).

        `WD_AUTH__KNMI` held the key of the Open Data API, which `knmi/observation` read its NetCDF files with. KNMI is
        read from its EDR API only now, which refuses that key, so the setting is gone. It is not refused here: a
        process that still has it set (a `.env` file, a hosted instance) must go on serving every other provider. It is
        warned about once (`model_post_init`), by name and never with its value, and `knmi/observation` refuses a
        request that has no EDR key with the reason (`Settings.open_data_key_set`). A blank value is no key and is left
        alone, as it always was.
        """
        found = False
        if isinstance(data, Mapping) and isinstance(data.get("auth"), Mapping):
            auth = data["auth"]
            for name, value in auth.items():
                text = value.get_secret_value() if isinstance(value, SecretStr) else value
                if str(name).lower() == "knmi" and not (text is None or (isinstance(text, str) and not text.strip())):
                    found = True
            if any(str(name).lower() == "knmi" for name in auth):
                data = {**data, "auth": {name: value for name, value in auth.items() if str(name).lower() != "knmi"}}
        # set every time, so that a construction that failed after this does not leave it for the next
        _OPEN_DATA_KEY_GIVEN.set(found)
        return data

    @model_validator(mode="before")
    @classmethod
    def refuse_removed_read_bufr(cls, data: object) -> object:
        """Refuse ``read_bufr`` with the reason it is gone (GH-3287).

        It parsed the BUFR products of the DWD radar sites onto ``RadarResult.df``, and DWD publishes no radar
        product as BUFR any more, so the setting and the reader are removed. The ``WD_READ_BUFR`` variable is
        ignored, as every variable no setting reads is; the BUFR of ``dwd/road`` is read without a setting.
        """
        if isinstance(data, Mapping) and "read_bufr" in data:
            msg = (
                "read_bufr is no setting any more: DWD publishes no radar product as BUFR and the radar BUFR reader "
                "was removed (RadarResult.df with it); the BUFR of dwd/road needs no setting"
            )
            raise ValueError(msg)
        return data

    @model_validator(mode="before")
    @classmethod
    def refuse_removed_restapi_sql(cls, data: object) -> object:
        """Refuse ``restapi_sql`` with the reason it is gone.

        It let the clients of the REST API and the MCP tools pass SQL to DuckDB on the server, which is no longer
        offered there: the parameters are removed, so there is nothing for a setting to enable. Given in code it is
        refused. The ``WD_RESTAPI_SQL`` variable is ignored, as every variable no setting reads is: a server that finds
        it set to true says so once as it starts, and runs (`removed_settings`).
        """
        if isinstance(data, Mapping) and "restapi_sql" in data:
            msg = (
                "restapi_sql is no setting any more: the REST API and the MCP tools take no `sql` or `sql_values`, "
                "so there is nothing for it to enable; the command line and the library keep their SQL filters"
            )
            raise ValueError(msg)
        return data

    @model_validator(mode="before")
    @classmethod
    def refuse_removed_ts_settings(cls, data: object) -> object:
        """Refuse a ``ts_*`` setting with the way to set it now: the option of the request (GH-3128).

        ``Settings(ts_shape="wide")`` and ``settings={"ts_shape": "wide"}`` set what is an option of
        the request since 0.148.0 (GH-2639), and were taken with a warning until GH-3128 removed them. They are refused
        by name here, instead of as the settings that do not exist, so that the error says where to go.
        The environment's ``WD_TS_*`` variables are `Options`' to read and never reach this.
        """
        names = data if isinstance(data, Mapping) else {}
        if gone := sorted(name for name in names if name in {f"ts_{option}" for option in REMOVED_ESTIMATE_OPTIONS}):
            verb = "is" if len(gone) == 1 else "are"
            msg = f"{' and '.join(gone)} {verb} gone: {REMOVED_ESTIMATE_OPTIONS_REASON}."
            raise ValueError(msg)
        removed = _removed_ts_settings(names)
        if removed:
            one = len(removed) == 1
            names = dict.fromkeys(
                "min_coverage" if name[3:] in COVERAGE_OPTIONS else RENAMED_OPTIONS.get(name[3:], name[3:])
                for name in removed
            )
            instead = ", ".join(f"{name}=..." for name in names)
            msg = (
                f"{', '.join(removed)} {'is no setting' if one else 'are no settings'}: "
                f"{'it is an option' if one else 'they are options'} of the request, "
                f"so pass options=Options({instead}) to the request (or options={{'{next(iter(names))}': ...}}) "
                "instead; the WD_TS_* variables are named as the options are"
            )
            raise ValueError(msg)
        return data

    @field_validator("fsspec_client_kwargs", mode="before")
    @classmethod
    def merge_fsspec_client_kwargs(cls, value: object) -> object:
        """Merge the caller's client kwargs into the defaults rather than replace them (GH-2269).

        A dict of one's own -- the ``{"trust_env": True}`` the docs give for a proxy -- used to
        replace the defaults whole, and with them the timeout and the User-Agent: requests then fell
        back to aiohttp's own five minutes for the whole request, and went out with aiohttp's
        User-Agent rather than wetterdienst's. Anything but a mapping is left for the field to
        refuse.
        """
        return _merge_fsspec_client_kwargs(dict(value)) if isinstance(value, Mapping) else value

    @field_validator("max_download_bytes", "cache_max_bytes", mode="before")
    @classmethod
    def read_bytes(cls, value: object) -> object:
        """Read a size as it is written in an environment variable: `268435456`, `256MiB`, `10 GB` (GH-4903)."""
        return parse_bytes(value)

    @field_validator("restapi_metrics_listen")
    @classmethod
    def check_metrics_listen(cls, value: str | None) -> str | None:
        """Refuse what is no `host:port` with a port a server can be found at."""
        if value is None:
            return None
        _, port = split_listen_address(value)
        if not 0 < port < 65536:
            msg = f"the port of {value!r} is not between 1 and 65535"
            raise ValueError(msg)
        return value

    @field_validator("restapi_allowed_hosts", mode="before")
    @classmethod
    def read_allowed_hosts(cls, value: object) -> object:
        """Read the allowed hosts from a comma-separated string or a list, each normalised or refused (GH-3087).

        The environment gives the text `localhost,127.0.0.1`; a list is what a caller of the constructor writes.
        A blank item (a trailing comma) selects nothing.
        """
        if isinstance(value, str):
            value = value.split(",")
        if isinstance(value, (list, tuple, set, frozenset)):
            items = (item for item in value if not isinstance(item, str) or item.strip())
            return tuple(dict.fromkeys(normalize_host(item) if isinstance(item, str) else item for item in items))
        return value

    @model_validator(mode="after")
    def register_the_download_ceiling(self) -> Self:
        """Tell the download path the ceiling and the cache limit this was given, for the cache directory it names.

        The ceiling is GH-4903, the limit of the cache GH-4904, and both are kept the same way.

        A model validator and not `model_post_init`, so that it holds for an assignment (`validate_assignment`) too.
        What was given, by the caller or the environment, and not what is the default: a `Settings()` the library
        builds beside one that was given a ceiling takes nothing back. The ceiling is the directory's and shared by
        every `Settings` that names it: the last that was built or assigned decides, but a value that only the
        environment gave never replaces one that an argument or an assignment gave (GH-4974: in the image, where the
        environment sets the limit, `Settings(cache_max_bytes=0)` in a script is not undone by the next plain
        `Settings()`). A copy (`model_copy`) or an unpickled one runs no validator and registers nothing.
        """
        from_argument: dict[str, int] = {}
        from_environment: dict[str, int] = {}
        for name, size in _REGISTERED_LIMITS:
            if name in self.model_fields_set:
                # `model_copy(update=...)` validates nothing, so the value may be as it was written there (GH-4994):
                # it is read as the field reads it, and what the field would refuse is not registered
                try:
                    value = size.validate_python(parse_bytes(getattr(self, name)))
                except ValidationError:
                    continue
                (from_argument if name in self._arguments else from_environment)[name] = value
        register(self.cache_dir, **from_environment, argument=False)
        register(self.cache_dir, **from_argument, argument=True)
        return self

    # as a model that is not frozen: a value that can change, so no hash
    __hash__ = None

    def __eq__(self, other: object) -> bool:
        """Compare the settings by their values, as before: how a setting was given (`_arguments`) is no difference."""
        if not isinstance(other, BaseSettings):
            return NotImplemented
        return (
            type(self) is type(other)
            and self.__dict__ == other.__dict__
            and self._open_data_key_set == other._open_data_key_set
        )

    def __setattr__(self, name: str, value: Any) -> None:  # noqa: ANN401
        """Count an assigned setting as given, for what `register_the_download_ceiling` registers: as an argument is."""
        if name not in type(self).model_fields:
            super().__setattr__(name, value)
            return
        before = self._arguments
        self._arguments = before | {name}
        try:
            super().__setattr__(name, value)
        except BaseException:
            self._arguments = before
            raise

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """Copy the settings as pydantic does, counting what `update` sets as given, as an argument is (GH-4994).

        The copy registers nothing until a setting of it is assigned. `update` is not validated, as in pydantic.
        """
        copied = super().model_copy(update=update, deep=deep)
        if update:
            names = update.keys() & type(self).model_fields.keys()
            copied._arguments = copied._arguments | names  # noqa: SLF001
        return copied

    def model_post_init(self, _context: object, /) -> None:
        """Log what the settings were built with, once, as they are built.

        Not a model validator: those run again for every assignment (`validate_assignment`) and for
        `Settings.model_validate(settings)`, and logged these lines each time. So a field assigned
        afterwards logs nothing; the lines say how the settings began.
        """
        given = _ARGUMENTS_GIVEN.get()
        _ARGUMENTS_GIVEN.set(None)
        # no sources were asked (`model_construct`), so what is set was given
        self._arguments = frozenset(self.model_fields_set if given is None else given)
        if self.cache_disable:
            log.info("Wetterdienst cache is disabled")
        else:
            log.info(f"Wetterdienst cache is enabled [CACHE_DIR:{self.cache_dir}]")
        if _OPEN_DATA_KEY_GIVEN.get():
            # an Open Data key of KNMI was given and dropped (`note_the_open_data_key`)
            _OPEN_DATA_KEY_GIVEN.set(False)
            self._open_data_key_set = True
            _warn_about_the_open_data_key()

    def _rendered(self) -> dict[str, Any]:
        """Return the settings as they are rendered: ``fsspec_client_kwargs`` without its credentials.

        stamina's retry log writes ``repr`` of every argument of a retried call, and the listings
        take the settings (GH-2593). ``model_dump`` is left as it is, so that a dump
        still round-trips into ``Settings(**dump)``.

        The client kwargs are not dumped as JSON, which raises for what aiohttp takes but JSON cannot
        hold -- a ``ClientTimeout``, a ``yarl.URL`` -- and would so raise inside that log (GH-2623).
        They are masked from the value the settings hold, where what is not known is a leaf like any
        other.
        """
        dumped = self.model_dump(mode="json", exclude={"fsspec_client_kwargs"})
        redacted = _redacted_client_kwargs(self.fsspec_client_kwargs)
        # in the order of the fields, as the dump has it
        return {
            name: redacted if name == "fsspec_client_kwargs" else dumped[name]
            for name in type(self).model_fields
            if name == "fsspec_client_kwargs" or name in dumped
        }

    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        """Give the client kwargs masked to everything that renders the fields: pydantic's repr and rich (GH-2623)."""
        for name, value in super().__repr_args__():
            yield name, _redacted_client_kwargs(value) if name == "fsspec_client_kwargs" else value

    def __repr__(self) -> str:
        """Return the settings as a JSON string, the client kwargs' credentials masked."""
        return json.dumps(self._rendered())

    def __str__(self) -> str:
        """Return the settings as a string, the client kwargs' credentials masked."""
        return f"""Settings({json.dumps(self._rendered(), indent=4)})"""


def _describe_settings_error(error: ValidationError | SettingsError, prefix: str = "WD_") -> list[str]:
    """Tell what is wrong with the settings, a line for each problem, by the environment variable that sets it.

    For an error of settings built from the environment and `.env` alone, as `check_settings`
    builds them. Neither hands on a key that is no setting (GH-2349), so every problem is a
    setting's. `prefix` is the one the settings read their variables with: ``WD_`` for `Settings`,
    ``WD_TS_`` for `Options`.

    pydantic's own account names the field rather than the variable an operator set, and each of
    its `errors()` holds the value given -- which for `WD_AUTH__*` is a credential, and for
    `WD_FSSPEC_CLIENT_KWARGS` may hold request headers. Here each problem is the variable and
    pydantic's message, without that input (GH-2335), which the settings leave out of the error's
    text as well (GH-2435). A validator's own message may still name what it refuses -- a unit or a
    parameter name -- which none of those on the credentials or the headers does.
    """
    if isinstance(error, SettingsError):
        # a dict, a pair or a nested setting is read as JSON, and pydantic-settings says which field
        # it could not parse, but not where in the value
        match = re.search(r'error parsing value for field "(\w+)"', str(error))
        if match:
            return [f"{prefix}{match.group(1).upper()} is invalid: not valid JSON"]
        return [str(error)]
    lines = []
    for problem in error.errors(include_url=False):
        # an element of a pair, such as the secret in `WD_AUTH__METNO_FROST`, is no variable of its
        # own, and is told by its index after the name that holds it: `WD_AUTH__METNO_FROST[1]`
        variable = prefix if problem["loc"] else f"{prefix}*"
        for part in problem["loc"]:
            if isinstance(part, int):
                variable += f"[{part}]"
            else:
                variable += ("" if variable == prefix else "__") + str(part).upper()
        lines.append(f"{variable} is invalid: {problem['msg'].removeprefix('Value error, ')}")
    return lines


class _RemovedSettings(BaseSettings):
    """The variables of the settings that were removed, read as `Settings` reads its own: the environment and `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="WD_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    restapi_sql: bool = False


def removed_settings(env_file: str | Path = ".env") -> list[str]:
    """Tell which variables are set to a true value that name a setting that was removed, to warn about them.

    ``WD_RESTAPI_SQL`` let the REST API and the MCP tools take SQL; they take none now. Set to a true value it asks
    for a feature that is gone: the server says so once as it starts, naming the variable and never its value, and
    runs without it, as it does with the key of KNMI's Open Data API (`Settings.note_the_open_data_key`), so that a
    deployment that still sets it is not taken down by an upgrade. Set to a false value, to nothing or to what is
    no boolean it asks for nothing, and is left alone. Read from the environment and from `.env`, as the settings
    are.
    """
    try:
        asked = _RemovedSettings(_env_file=env_file).restapi_sql
    except ValidationError:
        return []
    if not asked:
        return []
    message = (
        "WD_RESTAPI_SQL is set to true, and the setting was removed: the REST API and the MCP tools take no `sql` or "
        "`sql_values` any more (a request that sends one is a 422), so nothing is enabled and the server runs "
        "without SQL. Unset the variable; the command line (`--sql`) and the library (`filter_by_sql`) keep their "
        "SQL filters."
    )
    return [message]


def check_settings() -> list[str]:
    """Build the settings and the options from the environment and `.env` alone, and tell what is wrong with them.

    An empty list means they are valid.
    """
    lines: list[str] = []
    for build, prefix in ((Settings, "WD_"), (Options, "WD_TS_")):
        try:
            build()
        except (ValidationError, SettingsError) as e:
            lines.extend(_describe_settings_error(e, prefix))
    return lines
