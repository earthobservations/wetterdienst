# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the downloaded files of a cache directory to `Settings.cache_max_bytes` (GH-4904).

The files are those under `cache_dir/fsspec/<layout>-ttl-<NAME>[-<hash>]/` (`util/network.py`): the blobs, the date kept
beside each (`<blob>.lm`), the metadata file and the files of fetches in flight. The listings database
(`cache_dir/<ttl>/listings.db`) is no part of it, and what a provider keeps beside the cache is not either.

**The rule.** Over the limit, the files that were used least recently go first, down to 90 % of it. A file was used
when it was fetched or last read, which the date beside it says: a read touches that file (`util.network._note_use`,
at most once a minute for a file), and never the blob, whose modification time the date is bound to. The time the blob
was fetched is not what is wanted: an archive that never expires and is read every day has a fetch time that is months
old, and a rule by it would drop what is most in use. A file that was used within about `YOUNG_SECONDS` (a read is noted
once a minute, so the file is safe for four minutes at the least) is never taken, which is what keeps a pass from taking
the file the request in hand has just fetched or read. A file with no date beside it (a copy of a version that kept
none) gets an empty one when it is read. A file that is being read is
safe by that and by the platform: a reader that has it open keeps reading it where files may be removed that are open
(POSIX), and where they may not (Windows) the removal is refused and the file is left. One that a reader finds gone
between its check and its open is fetched again, once (`_LockedWholeFileCacheFileSystem._open`).

**When.** There is no thread: a pass is made by the request that finds it due, in `NetworkFilesystemManager.get`, so it
is a cost of that request (0.08 s to look at 10,000 files, 0.3 s to remove a tenth of them, measured on a laptop), and
of the others for the removal of `REMOVAL_BATCH` files at a time, as the lock of the directory is let go, and a pause
made, between the batches. It is due the first time a process asks for the directory (a limit that was lowered), after
the bytes this process has fetched since the last pass reach a tenth of the limit (at least `MIN_GROWTH_BYTES`, and at
most one pass in `MIN_PASS_SECONDS`), where a write failed for want of room (`pass_wanted`), when a cache directory has
no room for the filesystem of a process that starts on a full disk (`evict_when_asked`), and an hour after the last
pass. So the cache overshoots its limit by about a tenth of it (at least `MIN_GROWTH_BYTES`, and a pass is at least
`MIN_PASS_SECONDS` after the last), what the other processes sharing the directory add in that time, and what was young
or in a directory another process held at the last pass: that stays, if less than a tenth of the limit is fetched
meanwhile, until the pass of the hour. A pass takes no lock but for the directory it removes from, one at a time and
only tried (`wait=0`: a wait that ran out would mark the directory as held for a minute): a directory another process
holds is left to the next pass, and a pass that has removed a batch tries again for a second.

**A file larger than the limit** is kept while it is young, so that the request that fetched it can read it again, and
goes with the next pass after that: the cache then holds nothing of it, and each use fetches it again. That is a
limit lower than the files it is asked to hold, and said once in the log; it never makes a pass fetch and remove in a
loop, as a pass only removes and a fetch is only ever made for a request.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from wetterdienst.util.logging import get_one_line_logger

log = get_one_line_logger(__name__)

#: A pass removes files until the files that are left take this share of the limit, so that the next file does not
#: start another pass
RETAINED_SHARE = 0.9

#: A file that was used within this many seconds is never removed
YOUNG_SECONDS = 300.0

#: The least bytes a process has to fetch to ask for a pass, and the fewest seconds between two passes it asks for
#: that way
MIN_GROWTH_BYTES = 8 * 1024**2
MIN_PASS_SECONDS = 10.0

#: A pass is made at least this often (seconds), whether anything was fetched or not: what was too young at the last
#: one is not
PASS_INTERVAL_SECONDS = 3600.0

#: How old (seconds) the file of a download that is under way, or of a save of the metadata file, has to be to be the
#: leftover of one that was killed: as long as the sweep waits for one (`_SUPERSEDED_GRACE_SECONDS`, `util/network.py`)
LEFTOVER_SECONDS = 3600.0

#: How many blobs one hold of a directory's lock removes: 10,000 files took 2 s in one hold, which is what every other
#: download that wants the lock waits for. The metadata file is rewritten once for each batch
REMOVAL_BATCH = 500

#: How long a pass waits, with no lock held, between two batches: more than a process that polls for the lock pauses
PAUSE_BETWEEN_BATCHES_SECONDS = 0.02

#: How long a pass that was started tries again for the lock of a directory that another process took between batches
RETRY_FOR_SECONDS = 1.0

#: How often the limit that a file is larger than is said (seconds)
_TELL_AGAIN_SECONDS = 3600.0

_METADATA_FILE = "cache"
_USE_MARKER = ".last-used"
_SIDECAR_SUFFIX = ".lm"
_TEMPORARY_SUFFIX = ".tmp"


@dataclass
class _Account:
    """What a process knows of one `cache_dir/fsspec` directory, between its passes."""

    written: int = 0
    last_pass: float | None = None
    running: bool = False
    told: float | None = None


_lock = threading.Lock()
_accounts: dict[Path, _Account] = {}


def _after_fork_in_child() -> None:
    """Start a forked process with no pass under way and a lock that no thread of the parent holds."""
    global _lock  # noqa: PLW0603
    _lock = threading.Lock()
    _accounts.clear()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def forget() -> None:
    """Forget what every pass knows: for a test."""
    with _lock:
        _accounts.clear()


def note_written(root: Path, nbytes: int) -> None:
    """Count the bytes of a file this process has put into the cache under `root` (`cache_dir/fsspec`)."""
    with _lock:
        _accounts.setdefault(root, _Account()).written += nbytes


def pass_wanted(root: Path) -> None:
    """Ask for a pass at the next download that looks: a write failed for want of room, which no growth tells of."""
    with _lock:
        _accounts.setdefault(root, _Account()).written = 1 << 62


def pass_is_due(root: Path, limit: int, *, now: float | None = None, asked: bool = False) -> bool:
    """Say whether a pass is to be made under `root`, and if so, take it: no other thread then makes one.

    `asked` makes it due whatever was written and whenever the last pass was, for a process that finds no room for its
    cache directory, which is how one that starts on a full disk gets room.
    """
    now = time.monotonic() if now is None else now
    with _lock:
        account = _accounts.setdefault(root, _Account())
        if account.running:
            return False
        if account.last_pass is not None and not asked:
            idle = now - account.last_pass
            grown = account.written >= max(limit // 10, MIN_GROWTH_BYTES)
            if not (idle >= PASS_INTERVAL_SECONDS or (grown and idle >= MIN_PASS_SECONDS)):
                return False
        account.running = True
        account.written = 0
        account.last_pass = now
        return True


def evict_when_due(root: Path, limit: int) -> None:
    """Make a pass under `root` if one is due: what every download asks, which costs a dictionary read where none is.

    Never raises: a pass that fails is no reason to fail the download that happened to make it.
    """
    if limit > 0 and pass_is_due(root, limit):
        _make_pass(root, limit)


def evict_when_asked(root: Path, limit: int) -> None:
    """Make a pass under `root` now, unless one is under way: for a cache directory that has no room left."""
    if limit > 0 and pass_is_due(root, limit, asked=True):
        _make_pass(root, limit)


def _make_pass(root: Path, limit: int) -> None:
    """Make the pass that `pass_is_due` has handed out, and give it back."""
    try:
        evict(root, limit)
    except Exception:
        log.debug(f"Failed holding {root} to {limit} bytes", exc_info=True)
    finally:
        with _lock:
            _accounts.setdefault(root, _Account()).running = False


@dataclass
class _Blob:
    directory: Path
    name: str
    size: int
    mtime_ns: int
    last_used: float


def _last_used(blob: os.stat_result, sidecar: os.stat_result | None) -> float:
    """When a blob was used: its fetch, or the last time a read touched the date beside it."""
    return max(blob.st_mtime, sidecar.st_mtime) if sidecar is not None else blob.st_mtime


def _blob_directories(root: Path) -> list[Path]:
    """Name the directories under `root` that hold what this version of the cache wrote."""
    from wetterdienst.util.network import _BLOB_CACHE_DIR, _CACHE_LAYOUT_VERSION  # noqa: PLC0415

    try:
        return [
            Path(entry.path)
            for entry in os.scandir(root)
            if entry.is_dir()
            and entry.name.startswith(f"{_CACHE_LAYOUT_VERSION}-")
            and _BLOB_CACHE_DIR.match(entry.name)
        ]
    except OSError:
        return []


def _scan(directory: Path) -> tuple[int, list[_Blob]]:
    """Add up the bytes of a cache directory and name its blobs.

    A file that is no blob and is never removed here, but counts: the metadata file, the marker, the date beside a blob
    and the file of a fetch in flight (or of a save of the metadata file, `cache-<random>`). One of those that is more
    than `LEFTOVER_SECONDS` old is the leftover of a download that was killed, which nothing collects in a directory
    that never expires, and is a file like a blob, ranked by its own time.
    """
    leftover_before = time.time() - LEFTOVER_SECONDS
    files: dict[str, os.stat_result] = {}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                with contextlib.suppress(OSError):
                    if entry.is_file(follow_symlinks=False):
                        files[entry.name] = entry.stat(follow_symlinks=False)
    except OSError:
        return 0, []
    total = sum(status.st_size for status in files.values())
    blobs = []
    for name, status in files.items():
        if name in {_METADATA_FILE, _USE_MARKER} or name.endswith(_SIDECAR_SUFFIX):
            continue
        if (name.startswith(_METADATA_FILE) or name.endswith(_TEMPORARY_SUFFIX)) and status.st_mtime > leftover_before:
            continue
        sidecar = files.get(name + _SIDECAR_SUFFIX)
        size = status.st_size + (sidecar.st_size if sidecar is not None else 0)
        blobs.append(_Blob(directory, name, size, status.st_mtime_ns, _last_used(status, sidecar)))
    return total, blobs


def evict(root: Path, limit: int) -> int:
    """Remove the files used least recently under `root` until what is left is `RETAINED_SHARE` of `limit`.

    Does nothing where the files take no more than the limit. Returns the bytes removed. Skips a directory that another
    process holds, and a file that was used since it was looked at or cannot be removed.
    """
    total = 0
    blobs: list[_Blob] = []
    for directory in _blob_directories(root):
        directory_total, directory_blobs = _scan(directory)
        total += directory_total
        blobs.extend(directory_blobs)
    if total <= limit:
        return 0
    target = int(limit * RETAINED_SHARE)
    now = time.time()
    taken: dict[Path, list[_Blob]] = {}
    for blob in sorted(blobs, key=lambda candidate: candidate.last_used):
        if total <= target or blob.last_used > now - YOUNG_SECONDS:
            break
        taken.setdefault(blob.directory, []).append(blob)
        total -= blob.size
    _say_if_a_file_is_larger(root, limit, blobs)
    freed = sum(_remove(directory, group) for directory, group in taken.items())
    if freed:
        log.info(
            f"Removed {freed / 1e6:.1f} MB of the files used least recently from {root}: they took more than the "
            f"{limit / 1e6:.0f} MB of WD_CACHE_MAX_BYTES"
        )
    else:
        log.debug(f"{root} is over {limit} bytes, and nothing of it could be removed (used within the last 5 minutes?)")
    return freed


def _say_if_a_file_is_larger(root: Path, limit: int, blobs: list[_Blob]) -> None:
    """Say, once an hour, that a single file is larger than the limit, which is a limit that cannot hold it."""
    largest = max(blobs, key=lambda blob: blob.size, default=None)
    if largest is None or largest.size <= limit:
        return
    with _lock:
        account = _accounts.setdefault(root, _Account())
        now = time.monotonic()
        if account.told is not None and now - account.told < _TELL_AGAIN_SECONDS:
            return
        account.told = now
    log.warning(
        f"A file in the cache {root} takes {largest.size / 1e6:.0f} MB, which is more than the {limit / 1e6:.0f} MB "
        "of WD_CACHE_MAX_BYTES: it is kept for 5 minutes after its last use, then removed, and fetched again by "
        "whoever needs it next. Raise the limit to keep it"
    )


def _unchanged_and_unused(directory: Path, group: list[_Blob]) -> list[_Blob]:
    """Name the blobs of a group that are the files that were scanned and have not been used since."""
    moment = time.time() - YOUNG_SECONDS
    return [blob for blob in group if _is_unchanged_and_unused(directory, blob, moment)]


def _is_unchanged_and_unused(directory: Path, blob: _Blob, moment: float) -> bool:
    """Say whether the blob is the file that was scanned and was not used after `moment`."""
    try:
        status = (directory / blob.name).stat()
    except OSError:
        return False
    sidecar = None
    with contextlib.suppress(OSError):
        sidecar = (directory / (blob.name + _SIDECAR_SUFFIX)).stat()
    return status.st_mtime_ns == blob.mtime_ns and _last_used(status, sidecar) <= moment


def _drop_rows(directory: Path, names: set[str]) -> bool:
    """Take the rows that name these blobs out of the metadata file, and say whether the blobs may go.

    They may, but where the file could not be read or replaced for another reason than a volume that has no room: the
    file is written whole beside the old one, which a full volume refuses, and that is what this is for. The rows that
    name blobs that are gone are copies that are not held.
    """
    from wetterdienst.util.network import _cache_write_failed, _OneWriteCacheMetadata  # noqa: PLC0415

    metadata_file = str(directory / _METADATA_FILE)
    metadata = _OneWriteCacheMetadata([str(directory)])
    try:
        rows = metadata._load(metadata_file)  # noqa: SLF001
        kept = {key: row for key, row in rows.items() if not (isinstance(row, dict) and row.get("fn") in names)}
        if len(kept) != len(rows):
            for row in kept.values():
                if isinstance(row, dict) and isinstance(row.get("blocks"), set):
                    row["blocks"] = sorted(row["blocks"])
            metadata._save(kept, metadata_file)  # noqa: SLF001
    except FileNotFoundError:
        return True
    except OSError as error:
        if not _cache_write_failed(error, permission=False):
            log.debug(f"The rows of {directory} could not be read or saved: {error}")
            return False
    return True


def _remove(directory: Path, group: list[_Blob]) -> int:
    """Remove blobs of one directory, `REMOVAL_BATCH` at a time, so that the downloads of others wait for one batch.

    A cache far over its limit (a volume of a library that never had one) is some tens of thousands of files, which take
    seconds to remove; one hold of the lock for all of them would stop every other download of the process, and those of
    the processes sharing the directory, for as long.
    """
    freed = 0
    for start in range(0, len(group), REMOVAL_BATCH):
        batch = group[start : start + REMOVAL_BATCH]
        removed = _remove_batch(directory, batch)
        if removed is None and start:
            # this pass was started, so the lock is tried again for a second, with a pause and no lock held between the
            # tries: a process that waits for the lock file polls every few milliseconds and would miss it if it were
            # let go and taken again at once. A `wait` of the lock itself is not used: a wait that runs out marks the
            # directory as one that is held for a minute, which is for a holder that is stuck
            deadline = time.monotonic() + RETRY_FOR_SECONDS
            while removed is None and time.monotonic() < deadline:
                time.sleep(PAUSE_BETWEEN_BATCHES_SECONDS)
                removed = _remove_batch(directory, batch)
        elif start:
            time.sleep(PAUSE_BETWEEN_BATCHES_SECONDS)
        if removed is None:
            break
        freed += removed
    return freed


def _remove_batch(directory: Path, group: list[_Blob]) -> int | None:
    """Remove blobs of one directory, their rows first, under the lock the processes sharing it take turns on.

    The lock is only tried: a directory that another process holds is left to the next pass (None). A blob is left that
    was replaced or used since the scan, and one that cannot be removed (Windows, a handle is open). Returns the bytes
    removed. A filesystem of this process, or another, that still holds a row it dropped writes it back with its next
    save: a row that names no file is a copy that is not held, and the next fetch of it replaces the row.
    """
    from wetterdienst.util.network import _locked_across_processes  # noqa: PLC0415

    freed = 0
    with _locked_across_processes(directory, otherwise="its files are left to the next pass", wait=0) as free:
        if not free:
            return None
        still = _unchanged_and_unused(directory, group)
        # the rows first: a reader that finds a row and no blob reads it as a copy that is not held
        if not still or not _drop_rows(directory, {blob.name for blob in still}):
            return 0
        moment = time.time() - YOUNG_SECONDS
        for blob in still:
            # looked at again, for the rows took time to write: a process that did not get the lock file (it was
            # contended, or the file system has none) may have fetched the file again and replaced it since
            if not _is_unchanged_and_unused(directory, blob, moment):
                continue
            try:
                (directory / blob.name).unlink()
            except OSError:
                # gone already, or Windows with a handle open, which is a reader: the row is gone, so the next pass
                # takes the file
                continue
            with contextlib.suppress(OSError):
                (directory / (blob.name + _SIDECAR_SUFFIX)).unlink(missing_ok=True)
            freed += blob.size
    return freed
