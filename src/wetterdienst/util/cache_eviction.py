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
between its check and its open is fetched again, once (`_LockedWholeFileCacheFileSystem._open`). A copy that is being
replaced, which is what a caller falls back to, is noted as used while its own new body arrives (`util.network`): not
while the other files of a batch still do.

**When.** There is no thread: a pass is made by the request that finds it due, in `NetworkFilesystemManager.get`, so it
is a cost of that request (0.08 s to look at 10,000 files, 0.3 s to remove a tenth of them, measured on a laptop).
Another thread waits for one hold of the lock of the directory (and is served: the pass lets go and pauses
`PAUSE_BETWEEN_HOLDS_SECONDS` before each hold but its first): the rows of `ROWS_PER_REWRITE` files are dropped in one
rewrite of the metadata file (about 0.4 s at 100,000 rows, more on a slow disk), and the files are unlinked
`REMOVAL_BATCH` at a time. A directory that another process holds, or whose metadata file cannot be changed, is left out
of the pass and the files of the others are chosen instead. A pass works for `PASS_BUDGET_SECONDS` from its look at the
files (the scan is no part of it), and the chunk it has begun is made whole: a cache far over its limit (100,000 files,
which an old volume that never had one can be) is emptied by several passes, each asked for by the one before
(`pass_wanted`), and no request waits for all of it. It is due the first time a process asks for the directory (a limit
that was lowered), after the bytes this process has fetched since the last pass reach a tenth of the limit (at least
`MIN_GROWTH_BYTES`, and at most one pass in `MIN_PASS_SECONDS`), where a write failed for want of room (`pass_wanted`),
when a cache directory has no room for the filesystem of a process that starts on a full disk (`evict_when_asked`),
where the last pass left files to do (the budget ran out, or a directory was held), and an hour after the last pass: an
idle server stays over its limit until the next request. So the cache overshoots its limit by about a tenth of it (at
least `MIN_GROWTH_BYTES`, and a pass is at least `MIN_PASS_SECONDS` after the last), what the other processes sharing
the directory add in that time, and what was young at the last pass: that stays, if less than a tenth of the limit is
fetched meanwhile, until the pass of the hour. A pass takes no lock but for the directory it removes from, only tried
(`wait=0`: a wait that ran out would mark the directory as held for a minute): a directory another process holds is left
to the next pass. What the files take is what they take on the disk (`st_blocks`, whole blocks, where the platform says,
and never less than the length), the growth that makes a pass due too: 40,000 files of 3 kB, each with its date beside
it, are 346 MB there and 140 MB by their length.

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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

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
#: download that wants the lock waits for
REMOVAL_BATCH = 500

#: How long a pass works, in seconds, from its look at the files (and the chunk in hand): a cache far over its limit
#: (a volume of a library that never had one, 100,000 files) takes a minute to empty, and the request that makes the
#: pass pays for it. What is left is taken by the next pass (`pass_wanted`)
PASS_BUDGET_SECONDS = 1.0

#: How many blobs the rows of which one rewrite of the metadata file drops: the file of a directory of 100,000 files is
#: 37 MB and a rewrite takes 0.4 s, which is what every other download that wants the lock waits for
ROWS_PER_REWRITE = 2000

#: How long a pass waits, with no lock held, before each hold of the lock of a directory but its first: a thread that
#: waits for the lock is not served before the one that lets it go takes it again, and a process that polls for the lock
#: file every 5 ms would miss it
PAUSE_BETWEEN_HOLDS_SECONDS = 0.01

#: How often the limit that a file is larger than is said (seconds)
_TELL_AGAIN_SECONDS = 3600.0

_METADATA_FILE = "cache"
_USE_MARKER = ".last-used"
_SIDECAR_SUFFIX = ".lm"
_TEMPORARY_SUFFIX = ".tmp"

_ChunkState = Literal["done", "held", "stuck"]


@dataclass
class _Account:
    """What a process knows of one `cache_dir/fsspec` directory, between its passes."""

    written: int = 0
    last_pass: float | None = None
    running: bool = False
    told: float | None = None


_lock = threading.Lock()
_accounts: dict[Path, _Account] = {}


def _monotonic() -> float:
    """Read the clock of the budget of a pass: a function, so that a test can set it."""
    return time.monotonic()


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


def disk_bytes_of(blob: Path) -> int:
    """Give the room a blob takes on the disk with the date beside it, which is what the limit counts."""
    total = 0
    for path in (blob, blob.with_name(blob.name + _SIDECAR_SUFFIX)):
        with contextlib.suppress(OSError):
            total += _disk_bytes(path.stat())
    return total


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


def _disk_bytes(status: os.stat_result) -> int:
    """Give the room a file takes on the disk: whole blocks, where the platform says (a file of 3 kB takes 4 kB).

    Never less than the length: a file system that allocates when it syncs (ZFS) tells a file that was just written a
    block or none, and one that says 0 (FUSE) says nothing, and a limit that counted that would hold nothing.
    """
    blocks = getattr(status, "st_blocks", None)
    return max(blocks * 512, status.st_size) if blocks else status.st_size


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
    total = sum(_disk_bytes(status) for status in files.values())
    blobs = []
    for name, status in files.items():
        if name in {_METADATA_FILE, _USE_MARKER} or name.endswith(_SIDECAR_SUFFIX):
            continue
        if (name.startswith(_METADATA_FILE) or name.endswith(_TEMPORARY_SUFFIX)) and status.st_mtime > leftover_before:
            continue
        sidecar = files.get(name + _SIDECAR_SUFFIX)
        size = _disk_bytes(status) + (_disk_bytes(sidecar) if sidecar is not None else 0)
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
    _say_if_a_file_is_larger(root, limit, blobs)
    work = _Work(
        projected=total, target=target, cutoff=time.time() - YOUNG_SECONDS, deadline=_monotonic() + PASS_BUDGET_SECONDS
    )
    work.choose_and_remove(sorted(blobs, key=lambda candidate: candidate.last_used))
    freed, unfinished = work.freed, work.unfinished
    if unfinished:
        # the budget ran out, or another process held a directory: the next download that looks makes the next pass
        pass_wanted(root)
    if freed:
        log.info(
            f"Removed {freed / 1e6:.1f} MB of the files used least recently from {root}: they took more than the "
            f"{limit / 1e6:.0f} MB of WD_CACHE_MAX_BYTES"
        )
    else:
        log.debug(f"{root} is over {limit} bytes, and nothing of it could be removed (used within the last 5 minutes?)")
    return freed


@dataclass
class _Work:
    """One pass: what it has chosen and not yet removed, what it has freed, and what it has found it cannot do.

    The files are chosen oldest first, down to `target` of what they would take with those gone (`projected`), and
    removed a chunk of one directory at a time. A directory whose metadata file cannot be changed (`stuck`: nothing can
    be done) takes no more files: what it was to give up is projected back, so that the files of the other directories
    are chosen instead, and a pass is not spent on the same files for good; so is what a chunk kept (a file used since
    the scan), but not what is gone. A directory that another process holds (`held`: the rest is for the next pass) is
    not projected back: the process that holds it may be removing the same files, and a pass that removes too little is
    made up by the next one (it is asked for), where one that removed too much is not. A pause is made before each chunk
    after one that held a lock, and the deadline (of `_monotonic`) is looked at before each chunk after the first that
    rewrote a metadata file (a stuck directory is no such hold, so that a pass that starts with one still makes progress
    elsewhere); a chunk once begun is made whole, so that no file it has dropped the row of is left to the next pass for
    the budget.
    """

    projected: int
    target: int
    cutoff: float
    deadline: float
    pending: dict[Path, list[_Blob]] = field(default_factory=dict)
    bad: set[Path] = field(default_factory=set)
    freed: int = 0
    unfinished: bool = False
    over: bool = False
    progress: bool = False
    held_a_lock: bool = False
    rewrote: bool = False

    def choose_and_remove(self, ordered: list[_Blob]) -> None:
        """Choose the blobs, oldest used first, and remove them until what is left is the target or none can go."""
        index = 0
        while not self.over:
            if self.projected <= self.target:
                self.flush()
                if self.projected <= self.target:
                    return
            if index >= len(ordered) or ordered[index].last_used > self.cutoff:
                self.flush()
                return
            blob = ordered[index]
            index += 1
            if blob.directory in self.bad:
                continue
            chunk = self.pending.setdefault(blob.directory, [])
            chunk.append(blob)
            self.projected -= blob.size
            if len(chunk) >= ROWS_PER_REWRITE:
                self.take(blob.directory)

    def flush(self) -> None:
        """Remove what is chosen of every directory."""
        for directory in list(self.pending):
            if self.over:
                return
            self.take(directory)

    def take(self, directory: Path) -> None:
        """Remove the chosen chunk of a directory, unless the budget is over."""
        chunk = self.pending.pop(directory, [])
        if not chunk:
            return
        if self.rewrote and _monotonic() >= self.deadline:
            # asks for a pass only where this one did something: one that could do nothing would ask for ever
            self.over = True
            self.unfinished = self.unfinished or self.progress
            return
        if self.held_a_lock:
            _pause()
        removed, state, rewrote = _remove_chunk(directory, chunk)
        self.freed += removed
        self.progress = self.progress or removed > 0
        # a try that found the directory held took no lock and costs nobody a wait; any other chunk did, and is followed
        # by a pause. Only the rewrite of the metadata file is the hold that uses up the budget: a directory whose file
        # could not be changed is slow only where it is read slowly, and must not keep the pass from the others
        self.held_a_lock = self.held_a_lock or rewrote or state != "held"
        self.rewrote = self.rewrote or rewrote
        if state != "held":
            # what a chunk kept (a file used since the scan, one that could not be removed) is still to be taken from
            # others; what is gone (another process removed it first) is taken. A directory that is held is not
            # projected back: the process that holds it may be removing the same files, and a pass that removes too
            # little is made up by the next one (it is asked for), where one that removed too much is not
            self.projected += sum(blob.size for blob in chunk if os.path.lexists(directory / blob.name))
        if state != "done":
            self.bad.add(directory)
            self.unfinished = self.unfinished or state == "held"


def _pause() -> None:
    """Let go of the lock for a moment (`PAUSE_BETWEEN_HOLDS_SECONDS`), which is what a thread that waits needs."""
    time.sleep(PAUSE_BETWEEN_HOLDS_SECONDS)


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


def _remove_chunk(directory: Path, chunk: list[_Blob]) -> tuple[int, _ChunkState, bool]:
    """Remove blobs of one directory: the rows of all of them in one rewrite of the metadata file, the files in batches.

    Returns the bytes removed, `held` where another process holds the directory (the rest is left to the next pass),
    `stuck` where its metadata file cannot be changed (nothing of it can be done), else `done`; and whether the chunk
    held the lock for a rewrite of the metadata file and what came after it, which is the hold that a waiting thread
    feels and the budget counts.

    The rows go first, once for the chunk: the metadata file of a big directory is some tens of megabytes, and a rewrite
    for every batch of files made the cost grow with the files removed times the rows. A reader that finds no row for a
    blob that is there fetches it again and replaces the blob, and each batch looks at each blob once more before it is
    unlinked, so that what was replaced meanwhile stays. A chunk is made whole (its blobs are unlinked whatever the
    clock says), so that the blobs a pass leaves for the next one are blobs it has not dropped the rows of; where a
    directory is held between two batches, the rest of the chunk has no rows and is no copy that is held, and is taken
    by the next pass as long as the cache is over its limit then.
    """
    rewritten = _drop_rows_of(directory, chunk)
    if rewritten is None:
        return 0, "held", False
    still, dropped = rewritten
    if not dropped:
        return 0, "stuck", False
    freed = 0
    for start in range(0, len(still), REMOVAL_BATCH):
        _pause()
        removed = _unlink_batch(directory, still[start : start + REMOVAL_BATCH])
        if removed is None:
            return freed, "held", True
        freed += removed
    return freed, "done", bool(still)


def _drop_rows_of(directory: Path, chunk: list[_Blob]) -> tuple[list[_Blob], bool] | None:
    """Drop the rows of the blobs of `chunk` that are as they were scanned, in one hold of the lock of the directory.

    The check and the drop are one step against the other processes: a blob that was fetched again since the scan has a
    new row, which is not to go. Returns the blobs whose rows went, and whether the metadata file could be changed
    (`_drop_rows`); None where another process holds the lock.
    """
    from wetterdienst.util.network import _locked_across_processes  # noqa: PLC0415

    with _locked_across_processes(directory, otherwise="its files are left to the next pass", wait=0) as free:
        if not free:
            return None
        still = _unchanged_and_unused(directory, chunk)
        if not still:
            return [], True
        return still, _drop_rows(directory, {blob.name for blob in still})


def _unlink_batch(directory: Path, group: list[_Blob]) -> int | None:
    """Unlink blobs of one directory under the lock the processes sharing it take turns on.

    The lock is only tried: a directory that another process holds is left to the next pass (None). A blob is left that
    was replaced or used since the scan, and one that cannot be removed (Windows, a handle is open). Returns the bytes
    removed. A filesystem of this process, or another, that still holds a row it dropped writes it back with its next
    save: a row that names no file is a copy that is not held, and the next fetch of it replaces the row.
    """
    from wetterdienst.util.network import _locked_across_processes  # noqa: PLC0415

    freed = 0
    moment = time.time() - YOUNG_SECONDS
    with _locked_across_processes(directory, otherwise="its files are left to the next pass", wait=0) as free:
        if not free:
            return None
        for blob in group:
            # looked at again, as the rows took time to write: a process that did not get the lock file (it was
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
