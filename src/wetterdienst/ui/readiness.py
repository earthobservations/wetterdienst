# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What it means for the REST API to be ready, as `GET /ready` answers it (GH-3134).

`/health` says the process answers. It stays that: it reads nothing and cannot fail but by the process being gone, which
is what a restart is for. `/ready` says the server can serve a data request, which can stop being true while the process
is fine, and a restart is not the cure: the cure is the operator's, and a load balancer meanwhile sends the traffic
elsewhere. It checks what every data request needs of this server and nothing it needs of anyone else:

- **`settings`**: the `WD_*` and `WD_TS_*` settings build. They are checked as the server starts, and every request
  reads them again, so a `.env` that was edited into something invalid afterwards makes every data request a 500.
- **`cache`**: the library can cache and download. An unusable cache directory (a file, a volume nobody may write
  to) is no reason: the library caches in a temporary directory instead, warns once and goes on (`_fallback_cache_dir`
  of `util.network`, GH-2860), and the requests are served. What stops a download is that fallback failing as well, so
  `cache` fails where neither the cache directory nor the temporary directory can be written to (and the cache is not
  disabled).

A full disk under the cache is **not** a failure (GH-4904): the library answers from the server without keeping the file
(`_read_without_cache` of `util.network`), so a server that cannot cache still answers, only more slowly, and a single
replica that went not ready for it would take the site down. `/ready` stays a 200 and says so (`degraded`,
`cache-full`), with one line in the log. That takes a write, a file of a byte that is flushed, which `cache_is_full`
makes at most once in `PROBE_KEPT_SECONDS` however often `/ready` is asked, and a write of the library that failed for
want of room in the last minute says it too (`cache_volume_is_full`): a volume with a few megabytes left takes the byte
and not a file. Only the errors of a volume that is full or over its quota count (`ENOSPC`, `EDQUOT`, `EFBIG`): a
directory that is read-only or not permitted is as it was, and says nothing here.

It asks no provider, so a provider that is down does not make the server not ready: those requests fail with the 5xx
that says so (`upstream-failed`, `upstream-unreachable`, `upstream-timeout`) and the rest are served. It needs no
credential and reads no file but the settings and the cache directory's metadata. It does not look at the load: a server
that works on as many requests as it allows answers those that count with a 503 (`server-busy`) and stays ready.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import tempfile
import threading
import time
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from wetterdienst.settings import Settings, check_settings
from wetterdienst.util.logging import get_one_line_logger

if TYPE_CHECKING:
    from collections.abc import Generator

log = get_one_line_logger(__name__)

#: whether the settings are being built by a probe, which writes nothing: building them logs a line (the cache they
#: are built with) for every request that does, and a probe every few seconds would write the same line each time
_QUIET: ContextVar[bool] = ContextVar("wetterdienst_readiness_quiet", default=False)


class _DropWhileQuiet(logging.Filter):
    """Drop what the settings log while a probe builds them, for that probe's thread or task alone."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: ARG002
        return not _QUIET.get()


logging.getLogger("wetterdienst.settings").addFilter(_DropWhileQuiet())


@contextlib.contextmanager
def _quiet() -> Generator[None]:
    """Build the settings without a line in the log."""
    token = _QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)


#: what is checked, in the order it is told
CHECKS = ("settings", "cache")

#: what the last probe that failed logged, so that a probe every few seconds does not write the same lines again
_logged: tuple[str, ...] = ()


def _report(lines: list[str]) -> None:
    """Log why the server is not ready, once for as long as the reasons stay the same."""
    global _logged  # noqa: PLW0603
    if tuple(lines) != _logged:
        for line in lines:
            log.warning(f"The server is not ready: {line}")
    _logged = tuple(lines)


def _settings_problems() -> list[str]:
    """Tell what is wrong with the settings, naming the variables as the start does, without their values."""
    try:
        with _quiet():
            return check_settings()
    except Exception as e:  # noqa: BLE001
        # told by its type alone, as the start does: its message may carry what it was given
        return [f"the settings could not be built: {type(e).__name__}"]


def _writable_or_makeable(directory: Path) -> bool:
    """Tell whether a directory can be written to, or made, which takes the nearest one that exists to be writable."""
    for candidate in (directory, *directory.parents):
        try:
            if candidate.exists():
                return candidate.is_dir() and os.access(candidate, os.W_OK | os.X_OK)
        except OSError:
            # an ancestor that cannot be searched: `exists` raises where the Python is older than 3.14
            return False
    return False


def _temporary_dir_writable() -> bool:
    """Tell whether the library's fallback can be made: a temporary directory, where a cache directory fails."""
    try:
        # `mkdtemp` makes the directory inside this one, and does not make this one
        return os.access(tempfile.gettempdir(), os.W_OK | os.X_OK)
    except OSError:
        # no directory for temporary files at all
        return False


def _cache_problem() -> str | None:
    """Tell what is wrong with the cache, given settings that build: nothing, unless the fallback fails too."""
    with _quiet():
        settings = Settings()
    if settings.cache_disable or _writable_or_makeable(Path(settings.cache_dir)) or _temporary_dir_writable():
        return None
    return "neither the cache directory nor the temporary directory is a directory the server can write to or make"


#: How long the result of the write probe is kept (seconds): `/ready` is asked every few seconds by each of the probes
#: that watch the server, and each answer is a write
PROBE_KEPT_SECONDS = 30.0

#: How long the check that makes the probe waits for it (seconds), the health check of the image giving up after 3
PROBE_WAIT_SECONDS = 1.0

#: The error numbers of a volume that is full, over its quota or past the size a file may be
_FULL_ERRNOS = frozenset(
    code for code in (errno.ENOSPC, getattr(errno, "EDQUOT", None), errno.EFBIG) if code is not None
)

_probe_lock = threading.Lock()
#: the directory the last probe wrote to, when (`time.monotonic()`), and whether it was full
_probed: tuple[Path, float, bool] | None = None
#: whether a probe is writing: a second one that asks meanwhile has the last answer, and does not wait for the flush
_probing = False


def _after_fork_in_child() -> None:
    """Give a forked process a lock that no thread of the parent holds, and no probe under way (GH-4975)."""
    global _probe_lock, _probing  # noqa: PLW0603
    _probe_lock = threading.Lock()
    _probing = False


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def _probe_directory(directory: Path) -> Path | None:
    """Give the nearest directory at or above the cache directory that exists and can be written to, or none."""
    for candidate in (directory, *directory.parents):
        try:
            if candidate.exists():
                return candidate if candidate.is_dir() and os.access(candidate, os.W_OK | os.X_OK) else None
        except OSError:
            return None
    return None


def _write_probe(directory: Path) -> bool:
    """Write a byte into a file of the directory and flush it, and say whether the volume refused it as a full one."""
    try:
        descriptor, name = tempfile.mkstemp(dir=directory, prefix=".ready-")
    except OSError as error:
        return error.errno in _FULL_ERRNOS
    try:
        try:
            os.write(descriptor, b"0")
            os.fsync(descriptor)
        except OSError as error:
            return error.errno in _FULL_ERRNOS
        finally:
            os.close(descriptor)
        return False
    finally:
        with contextlib.suppress(OSError):
            Path(name).unlink()


def cache_is_full(directory: Path, *, now: float | None = None) -> bool:
    """Tell whether the volume under the cache directory is full, by writing a byte to it (GH-4904).

    The answer is kept for `PROBE_KEPT_SECONDS`. A directory that cannot be written to at all (read-only, not
    permitted, none up the path that exists) is not full: that is as it always was, and the library goes on without it.
    One line is logged when the volume is found full, and the next one when it was found not to be and is again.
    """
    global _probing  # noqa: PLW0603
    now = time.monotonic() if now is None else now
    with _probe_lock:
        kept = _probed if _probed is not None and _probed[0] == directory else None
        if kept is not None and now - kept[1] < PROBE_KEPT_SECONDS:
            return kept[2]
        if _probing:
            # on a slow or network disk a flush takes long, and a probe that has 3 s in all waits for none
            return kept[2] if kept is not None else False
        _probing = True
    # the probe is a thread of its own, and the check that asks for it waits for it a second at the most: a flush that
    # takes longer is no reason to fail the health check of a server that works, and its answer is kept when it comes
    probe = threading.Thread(target=_probe_and_keep, args=(directory, now, kept), daemon=True, name="ready-probe")
    try:
        probe.start()
    except RuntimeError:
        # no thread to be had: the probe is not running, and the next check makes it
        with _probe_lock:
            _probing = False
        raise
    probe.join(PROBE_WAIT_SECONDS)
    with _probe_lock:
        done = _probed is not None and _probed[0] == directory and _probed[1] == now
        return _probed[2] if done and _probed is not None else (kept[2] if kept is not None else False)


def _probe_and_keep(directory: Path, now: float, kept: tuple[Path, float, bool] | None) -> None:
    """Write the probe, keep its answer, and say once that the volume is full."""
    global _probed, _probing  # noqa: PLW0603
    full = False
    try:
        target = _probe_directory(directory)
        full = target is not None and _write_probe(target)
    except Exception:
        log.debug("The cache could not be probed", exc_info=True)
    with _probe_lock:
        _probed = (directory, now, full)
        _probing = False
    if full and not (kept is not None and kept[2]):
        log.warning(
            f"The disk under the cache directory {directory} is full: the server stays ready and answers from the "
            "sources without keeping the files, which is slower. Free room, or set WD_CACHE_MAX_BYTES below the room "
            "the disk has"
        )


def degraded_checks() -> list[Literal["cache-full"]]:
    """Name what is wrong with a server that is ready, which it answers all the same: `cache-full`, or nothing."""
    from wetterdienst.util.network import _effective_cache_dir, cache_volume_is_full  # noqa: PLC0415

    try:
        with _quiet():
            settings = Settings()
        if settings.cache_disable:
            return []
        directory = Path(settings.cache_dir)
        # the byte of the probe fits on a volume that has a few megabytes left and not the file, which is found by the
        # write that failed (`cache_volume_is_full`)
        # a process that was moved to a stand-in directory (a cache directory it could not use) writes there
        full = (
            cache_is_full(directory)
            or cache_volume_is_full(directory)
            or cache_volume_is_full(_effective_cache_dir(directory))
        )
    except Exception:
        log.debug("The cache could not be probed", exc_info=True)
        return []
    return ["cache-full"] if full else []


def failed_checks() -> list[str]:
    """Run the checks and name those that failed, none where the server is ready."""
    if problems := _settings_problems():
        # with settings that do not build there is no cache directory to look at
        _report([f"a setting is invalid: {problem}" for problem in problems])
        return ["settings"]
    if problem := _cache_problem():
        _report([problem])
        return ["cache"]
    _report([])
    return []
