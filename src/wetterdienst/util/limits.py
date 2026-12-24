# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The sizes a download is held to (GH-4903) and the size the cache is held to (GH-4904).

`Settings.max_download_bytes` and `Settings.cache_max_bytes` are read where they act, in `util/network.py`, which is
handed a cache directory by every one of its callers and never the `Settings`. So what a `Settings` that was given one
of them (`Settings.register_the_download_ceiling`) was given is registered here by the cache directory it names, and
`util/network.py` asks for what the directory it works in is held to. A `Settings` that was given neither registers
nothing, so one built beside it (the library builds its own to read the cache directory, the command line one per
command) takes nothing back. The environment gives one to every `Settings`, which then registers it, but never over
one that was passed as an argument for the same directory (GH-4974).

This module imports nothing heavy (no aiohttp, no fsspec, no pydantic), so `Settings` can import it.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

#: What a single download may be unless a setting or the table below says otherwise (`Settings.max_download_bytes`):
#: the body as the client sees it, after a `Content-Encoding` is undone. The largest files a provider serves, but those
#: of `_CEILINGS`: 160 MB for a historical file of `dwd/phenology`, 148 MB for the 6-minute file of Météo-France's
#: department 974, 93 MB for the NOAA hourly inventory, 83 MB for a MOSMIX-L run (the comments of the providers, and
#: `HEAD` requests of 2026-12-21); 256 MiB is 1.6 times the largest.
DEFAULT_MAX_DOWNLOAD_BYTES = 256 * 1024**2

_BYTE_UNITS = {
    "": 1,
    "b": 1,
    "k": 1000,
    "kb": 1000,
    "kib": 1024,
    "m": 1000**2,
    "mb": 1000**2,
    "mib": 1024**2,
    "g": 1000**3,
    "gb": 1000**3,
    "gib": 1024**3,
    "t": 1000**4,
    "tb": 1000**4,
    "tib": 1024**4,
}
_BYTES = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*$", re.IGNORECASE)


def parse_bytes(value: object) -> object:
    """Read a number of bytes as it is written in a setting: `268435456`, `256MiB`, `1.5 GB`.

    A number stays one; `KB`, `MB`, `GB` and `TB` are powers of 1000 and `KiB`, `MiB`, `GiB` and `TiB` of 1024. Anything
    this does not read is handed back as it is, for the field to refuse.
    """
    if not isinstance(value, str):
        return value
    match = _BYTES.match(value)
    if match is None or match.group(2).lower() not in _BYTE_UNITS:
        return value
    try:
        return int(float(match.group(1)) * _BYTE_UNITS[match.group(2).lower()])
    except OverflowError:
        return value


class _Ceiling:
    """The larger ceiling of a file that a provider serves and the default would refuse."""

    def __init__(self, host: str, path: str, max_bytes: int) -> None:
        self.host = host
        self.path = re.compile(path)
        self.max_bytes = max_bytes


#: The files that are larger than `DEFAULT_MAX_DOWNLOAD_BYTES` and are no mistake, by the host and the path they are
#: asked for at, each with the ceiling it is held to (and, with a setting that is larger than that, to the setting).
#: Measured, never guessed: a ceiling here is a file nobody can read without it.
_CEILINGS = (
    # a month of the 5-minute RADOLAN grids is a tar of 0.65 GB (February 2020), a month of the daily ones 0.27 GB, of
    # the hourly ones 0.05 GB; 2 GiB is three times the largest, as the unpacked size is held to (`dwd/radar`)
    _Ceiling("opendata.dwd.de", r"^/climate_environment/CDC/grids_germany/[^/]+/radolan/", 2 * 1024**3),
    # the record of one station, as the source writes it, pipe-separated and not compressed: 367 MB for New York
    # Central Park (USW00094728, from 1948), but 1.44 GB for Belleville Scott AFB (USW00013802) and 1.43 GB for Randolph
    # AFB (USW00012911), the largest of the 150 stations with the most reports (HEAD requests, 2026-12-21); 3 GiB is
    # twice the largest, as the source's records grow by the year
    _Ceiling(
        "www.ncei.noaa.gov",
        r"^/oa/global-historical-climatology-network/hourly/access/by-station/",
        3 * 1024**3,
    ),
    # a month of 15-minute readings of one measure is 0.65 MB of JSON, and the endpoint answers a whole window in one
    # body: a year is 7.8 MB (Thorverton flow, 2020), the record from 1956 about 0.5 GB (extrapolated from a year, not
    # downloaded); 1 GiB is twice that
    _Ceiling("environment.data.gov.uk", r"^/hydrology/id/measures/[^/]+/readings\.json$", 1024**3),
    # `rmi/observation` asks a page of 500,000 rows, 1.15 kB each (1,154 kB for 1,000 rows of `aws_10min`): a page is
    # 580 MB when it is full. The server has never been seen to deliver one past about 280 MB (of eight requests of
    # 4.6 to 6 years, five were a 502 and three were cut at 277 to 303 MB), so what completes is below that and some
    # of it is above 256 MiB (268 MB): 320 MiB keeps what works today working, and no more. Lowering the page is
    # an issue of its own
    _Ceiling("opendata.meteo.be", r"^/service/aws/wfs$", 320 * 1024**2),
)

_lock = threading.Lock()
_download: dict[Path, int] = {}
_cache_max: dict[Path, int] = {}
#: the (setting, directory) pairs whose registered value was given as an argument (or assigned), which the environment
#: does not replace (GH-4974)
_argument: set[tuple[str, Path]] = set()


def _after_fork_in_child() -> None:
    """Give a forked process a lock that no thread of the parent holds (GH-5075)."""
    global _lock  # noqa: PLW0603
    _lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def register(
    cache_dir: Path | str,
    *,
    max_download_bytes: int | None = None,
    cache_max_bytes: int | None = None,
    argument: bool = True,
) -> None:
    """Remember what a `Settings` was given for the cache directory it names: `None` is what it was not given.

    What is registered is the directory's, which is shared by every `Settings` that names it: the last that was given
    one decides, and a `cache_max_bytes` of 0 is a decision (no limit) as any other. `argument` says where the value
    comes from: True for one the caller passed or assigned, False for one that only the environment (or `.env`) gave.
    A value of the environment never replaces one that was passed: a script's `Settings(cache_max_bytes=0)` is not
    undone by the next plain `Settings()` that reads `WD_CACHE_MAX_BYTES` (GH-4974); a later argument replaces an
    earlier one, and a value of the environment replaces an earlier one of the environment.
    """
    directory = Path(cache_dir)
    with _lock:
        for name, table, value in (
            ("max_download_bytes", _download, max_download_bytes),
            ("cache_max_bytes", _cache_max, cache_max_bytes),
        ):
            if value is None:
                continue
            if argument:
                table[directory] = value
                _argument.add((name, directory))
            elif (name, directory) not in _argument:
                table[directory] = value


def forget() -> None:
    """Forget every limit that was registered: for a test."""
    with _lock:
        _download.clear()
        _cache_max.clear()
        _argument.clear()


def cache_limit(cache_dir: Path | str) -> int:
    """Give the most the downloaded files of a cache directory may take together, 0 where there is no limit."""
    return _cache_max.get(Path(cache_dir), 0)


def download_ceiling(url: str, cache_dir: Path | str, default: int = DEFAULT_MAX_DOWNLOAD_BYTES) -> int:
    """Give the most the body of a download of `url` may be, as the cache directory it goes through says.

    The setting of that directory (`default` where none was given), or the ceiling of the table (`_CEILINGS`) where
    that is larger: a setting that is lowered is no reason to refuse the record of a station that cannot be read in
    less.
    """
    ceiling = _download.get(Path(cache_dir), default)
    try:
        parts = urlsplit(url)
    except ValueError:
        return ceiling
    host = (parts.hostname or "").lower().rstrip(".")
    for rule in _CEILINGS:
        if rule.host == host and rule.path.match(parts.path):
            return max(ceiling, rule.max_bytes)
    return ceiling
