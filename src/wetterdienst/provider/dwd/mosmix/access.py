# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Read DWD XML Weather Forecast File of Type KML."""

# Source:
# https://github.com/jlewis91/dwdbulk/blob/master/dwdbulk/api/forecasts.py
from __future__ import annotations

import contextlib
import datetime as dt
import logging
import os
import time
from collections import OrderedDict
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from zipfile import BadZipFile

import polars as pl
from aiohttp import ClientConnectorError
from fsspec.implementations.cached import WholeFileCacheFileSystem
from tqdm import tqdm

from wetterdienst.exceptions import ProductFileNotFoundError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.quality_flags import raw_column
from wetterdienst.util import network
from wetterdienst.util.archive import open_zip
from wetterdienst.util.io import read_in_chunks
from wetterdienst.util.logging import TqdmToLogger
from wetterdienst.util.network import (
    DownloadRefusedError,
    File,
    NetworkFilesystemManager,
    _failed_file,
    drop_unreadable_cached_file,
)
from wetterdienst.util.progress import progress_bar
from wetterdienst.util.sources import note_body
from wetterdienst.util.xml import iterparse_xml

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Hashable, Iterable, Iterator
    from typing import BinaryIO
    from xml.etree.ElementTree import Element

    from fsspec.implementations.zip import ZipFileSystem

    from wetterdienst.settings import Settings
    from wetterdienst.util.network import HTTPFileSystem
    from wetterdienst.util.progress import ProgressBar

log = logging.getLogger(__name__)

# how the file writes a value it does not have, in the list of values of an element
MISSING_VALUE = "-"

#: The most a run may unpack to. The KML of MOSMIX-L is 1.8 GB (an hour's run of MOSMIX-S 0.6 GB) and is
#: parsed from a stream, so this is about twice the largest and only bounds what a file may claim.
MAX_KML_BYTES = 4 * 1024**3

# the stations a ranked request reads a file for at first (`KMLReader(hold_first=...)`), or four times the `rank` where
# that is more: the walk of the nearest stations goes this far only where it passes over most of those it meets
_HELD_AT_FIRST = 100


def held_at_first(rank: int | None) -> int | None:
    """Give the `hold_first` of a reader of files that hold every station, for a request of this `rank`."""
    return None if rank is None else max(4 * rank, _HELD_AT_FIRST)


def _local_size(response: BinaryIO) -> int | None:
    """Give the size of a file held on disk, else None.

    What the caching filesystem opens is the cached copy, fetched whole by then: its size is on the disk and
    asking the server for it (an HTTP HEAD, even for a run the cache holds) kept a cached run from being
    served offline (GH-3003). A stream of an uncached filesystem has no file descriptor.
    """
    try:
        return os.fstat(response.fileno()).st_size
    except (AttributeError, OSError, ValueError):
        # `io.UnsupportedOperation` is an `OSError` and a `ValueError` both
        return None


def _failure_under_fsspec(error: Exception) -> Exception:
    """Give the failure of the request under an fsspec filesystem that raised ``error`` for it.

    The plain HTTP filesystem asks for the size of a file before it opens it and answers a request that failed, of
    whatever kind -- a refused connection, a reset, a timeout, a 5xx -- with a `FileNotFoundError` naming the URL,
    the failure as its ``__cause__``. So a missing file is the one without a cause, and for any other the cause is
    what happened.
    """
    if isinstance(error, FileNotFoundError) and isinstance(error.__cause__, Exception):
        return error.__cause__
    return error


@dataclass
class _ParsedRun:
    """What one parsed file holds for the stations asked: the head of the run, its steps and the elements by station."""

    metadata: dict[str, Any]
    timesteps: list[str]
    #: per station and element, the text the file has for its values (`get_station_forecast` makes the numbers)
    data: dict[str, dict[str, str]]
    #: the stations the file was read for: `data` has those of them that are in the file
    held: frozenset[str]
    #: the steps at which some station of the file has a value, per element (lower case); None where the reader was not
    #: asked to collect them (`read(steps_of=...)`)
    given: dict[str, list[str]] | None = None
    #: the zipped file, kept where it was read for a part of the stations only, to be parsed again
    archive: ZipFileSystem | None = None


class KMLReader:
    """Read DWD XML Weather Forecast File of Type KML."""

    def __init__(
        self, station_ids: list[str], settings: Settings, *, keep_parsed: int = 1, hold_first: int | None = None
    ) -> None:
        """Initialize KMLReader.

        Args:
            station_ids: List of station IDs to read.
            settings: Settings object.
            keep_parsed: How many parsed files the reader holds at once, the files of one request: a request for
                several datasets reads one file per dataset at every station, and a reader that holds one parsed
                file parses the other's again at the next station (MOSMIX-S is 36 MB). The one held longest ago is
                dropped for a new one, so the memory is that of `keep_parsed` files' stations and never grows with
                the request.
            hold_first: Read a file for the first this many of `station_ids` only, None for all of them. For a
                caller that asks for the stations in the order given and stops early (a `rank`), which would
                otherwise hold the text of every station of a file that has them all. Asked for one of the rest,
                the reader parses the file again, for all of `station_ids`, and holds them all from then on: a file
                is parsed twice at most. The second parse is of the zipped file the first was of, which is kept
                for it (36 MB for MOSMIX-S), so it asks the server for nothing and cannot read another run.

        """
        self.station_ids = station_ids
        # for the live bar of a download (`util.progress`) and for dropping a run that cannot be read
        self._settings = settings
        # the runs looked up for the walk in hand (`run_of`)
        self._runs: dict[Hashable, str] = {}
        self._requested = frozenset(station_ids)
        self._held = self._requested if hold_first is None else frozenset(station_ids[:hold_first])
        self._url: str | None = None
        self.metadata = {}
        self.data = {}
        self.given: dict[str, list[str]] | None = None
        self.timesteps = []
        self.nsmap = None
        self.iter_elems = None
        # `metadata`, `timesteps` and `data` are those of the file `read` was last asked for; every file parsed
        # is kept by its URL, up to `keep_parsed` of them, least recently read dropped first
        self._keep_parsed = max(keep_parsed, 1)
        self._parsed: OrderedDict[str, _ParsedRun] = OrderedDict()
        # keep the zip buffer/handle alive while lxml streams from it.
        self._zip_refs = None

        # how long a forecast may be held is a property of the URL, not of the reader. A run named
        # by its timestamp is that run for good and may be kept; a `LATEST` alias is a name whose
        # content DWD replaces, so it may only be held briefly. Holding everything briefly is what
        # this did, and for `MOSMIX_S` -- 36 MB, published hourly -- that meant re-downloading it
        # up to twelve times an hour for a file that had not changed (GH-1945).
        #
        # What it costs instead: a distinct URL per run, so the cache gains a blob an hour where it
        # reused one -- 36 MB an hour, 871 MB a day for MOSMIX-S, against 10.4 GB a day over the
        # wire before. An expired blob stays until a sweep of its directory or a pass of the cache
        # limit (`cache_max_bytes`) takes it, which is true of every provider here: the observation
        # zips, the radar files and the rest all accumulate per URL. Reusing one blob was mosmix's
        # anomaly, and it came from resolving to a name whose content changed under it.
        #
        # `dwd/dmo` reads through this class too, so its downloads move with mosmix's. Its names
        # carry the same kind of immutable run stamp (`ptp_gdmog_01001_078_1_230000.kmz`) and none
        # of them says `LATEST`, so every DMO file takes the long hold -- correct, and worth saying
        # because DMO keeps only a handful of runs, so a blob can outlive the file upstream
        self._filesystems = {
            ttl: NetworkFilesystemManager.get(
                cache_dir=settings.cache_dir,
                cache_expiry=ttl,
                client_kwargs=settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
            )
            for ttl in (CacheExpiry.FIVE_MINUTES, CacheExpiry.TWELVE_HOURS)
        }
        # no `self.dwdfs`: which filesystem answers is per-URL now, and an attribute pinned to one
        # of them is a trap for whatever reaches for it next

    def run_of(self, key: Hashable, look_up: Callable[[], str | None]) -> str | None:
        """Give the URL of a run, looked up once per walk of the stations (GH-5020).

        Looked up at each station, a run that is published during the walk would give the stations after it another
        run than those before it. A lookup that failed is not kept, nor one that found no run (None): the next
        station asks again. `forget_runs` starts the next walk.
        """
        if key not in self._runs:
            url = look_up()
            if url is None:
                return None
            self._runs[key] = url
        return self._runs[key]

    def forget_runs(self) -> None:
        """Forget the runs looked up: a later walk of the same stations may find newer ones."""
        self._runs.clear()

    def _filesystem_for(self, url: str) -> HTTPFileSystem | WholeFileCacheFileSystem:
        """Give the filesystem that holds this URL as long as `_ttl_of` says."""
        return self._filesystems[self._ttl_of(url)]

    @staticmethod
    def _ttl_of(url: str) -> CacheExpiry:
        """Pick how long this URL may be held: briefly for a mutable alias, long for a named run."""
        mutable = "LATEST" in url.rsplit("/", 1)[-1].upper()
        return CacheExpiry.FIVE_MINUTES if mutable else CacheExpiry.TWELVE_HOURS

    def _drop(self, url: str, error: Exception) -> None:
        """Drop the copy of a run that could not be read, at most once in the cooldown (GH-4995)."""
        # what was parsed of it goes whether or not the copy does: another reader may have replaced the copy, and a
        # later read would fail on the parsed run again and drop the good one
        self._parsed.pop(url, None)
        drop_unreadable_cached_file(
            error,
            url,
            self._settings.cache_dir,
            self._ttl_of(url),
            self._settings.fsspec_client_kwargs,
            cache_disable=self._settings.cache_disable,
            use_certifi=self._settings.use_certifi,
        )

    @contextlib.contextmanager
    def naming_unreadable_run(self, url: str) -> Generator[None]:
        """Drop the copy of a run that the step inside fails to read, and let the failure go on (GH-4995).

        The reader opens a run through the filesystem and not through `download_file`, so no read
        (`dropping_unreadable_downloads`) sees which copy it failed on. A failed download drops nothing.
        """
        try:
            yield
        except Exception as error:
            self._drop(url, error)
            raise

    def download(self, url: str) -> BytesIO:
        """Download kml file as bytes.

        https://stackoverflow.com/questions/37573483/progress-bar-while-download-file-over-http-with-requests

        Raises:
            NoInternetError: If no connection could be made, naming the URL (GH-2640).
            DownloadError: If the server answered badly: a TLS check that fails, a connection reset, a timeout, a
                body cut short or an HTTP error status, a missing run among them, naming the URL with the failure
                as its ``__cause__``, as `File.raise_if_exception` raises it for a download (GH-3120).

        """
        dwdfs = self._filesystem_for(url)
        failed: File | None = None
        buffer = BytesIO()
        try:
            with progress_bar(
                self._settings,
                url.rsplit("/", 1)[-1],
                stations=False,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
            ) as live:
                buffer = self._read(dwdfs, url, live)
        except Exception as e:
            # the place this reader meets the network, through fsspec and not `download_file`: told by the same
            # function, so that a failure is the same error whichever of them met it (GH-2640, GH-3120)
            failed = _failed_file(url, _failure_under_fsspec(e))
            if failed is None:
                raise
        # raised outside the `except`, so that the aiohttp error, which holds a proxy's key, is no `__context__`
        if failed is not None:
            failed.raise_if_exception()
        note_body(url, buffer)
        return buffer

    @staticmethod
    def _read(dwdfs: HTTPFileSystem | WholeFileCacheFileSystem, url: str, live: ProgressBar | None = None) -> BytesIO:
        """Read a run, counted on the live bar and in the log."""
        # a cache fetches the whole run as it is opened, and counts it then; a stream is counted as it is read
        cached = isinstance(dwdfs, WholeFileCacheFileSystem)
        response = dwdfs.open(url, block_size=0, **({"progress": live} if cached and live and live.shown else {}))
        # the size only sizes the progress bar
        total = _local_size(response)
        if total is None:
            # a stream that is not held on disk (the cache is disabled) knows its size from a HEAD only
            try:
                total = dwdfs.size(url)
            except ClientConnectorError:
                total = None

        buffer = BytesIO()
        # the cache fetches under the ceilings of the network module, a stream that is not held on disk does not
        deadline = time.monotonic() + network.MAX_DOWNLOAD_SECONDS

        tqdm_out = TqdmToLogger(log, level=logging.INFO)

        counted = None if cached else live
        if counted:
            counted.set_total(total)

        with tqdm(
            desc=url,
            total=total,
            unit="iB",
            unit_scale=True,
            unit_divisor=1024,
            file=tqdm_out,
        ) as bar:
            for data in read_in_chunks(response, chunk_size=1024):
                size = buffer.write(data)
                bar.update(size)
                if counted:
                    counted.update(size)
                if buffer.tell() > network.MAX_DOWNLOAD_BYTES:
                    msg = "the file is larger than a download is held to"
                    raise DownloadRefusedError(msg)
                if time.monotonic() > deadline:
                    msg = "the file took longer than a download is held to"
                    raise DownloadRefusedError(msg)

        return buffer

    def fetch(self, url: str) -> BinaryIO:
        """Open the zipped mosmix KML as a streaming handle (decompressed lazily, not all at once)."""
        try:
            return self._fetch(url)
        except BadZipFile as error:
            # a run held under an immutable URL for twelve hours, and the body is not a zip. fsspec
            # writes its cache metadata before the copy finishes -- `_make_local_details` records
            # the entry, `get_file` fills it afterwards -- so a download interrupted mid-copy
            # leaves a truncated blob that `_check_file` then accepts for the life of the entry.
            # `_LockedWholeFileCacheFileSystem._open` now records the entry after the copy
            # (GH-2467), but a blob an earlier version cached that way is still read back, and a
            # body cut short with no `Content-Length` to tell is recorded as if whole.
            # Held five minutes that righted itself; held twelve hours, and with `LATEST` now
            # resolving to the same immutable URL rather than to an alias, it would not.
            #
            # So the entry is dropped and the run asked for once more. A body that is still not a
            # zip after that is upstream's, and raises. The drop is made once in the cooldown only
            # (GH-4995): a run that stays broken would else be downloaded again by every request. The
            # run is read again either way, through the cache, which asks DWD only where no copy is
            # held: another thread may have dropped and replaced the one this failed on. Where
            # nothing is cached there is nothing to drop and nothing a second request would answer
            # differently -- and for MOSMIX-S that second request is another 36 MB
            if not isinstance(self._filesystem_for(url), WholeFileCacheFileSystem):
                raise
            self._drop(url, error)
            log.warning(f"MOSMIX run {url} is not a zip; reading it again")
            return self._fetch(url)

    def _fetch(self, url: str) -> BinaryIO:
        """Download and open one run, whatever the cache currently holds for it."""
        buffer = self.download(url)
        zfs = open_zip(File(url=url, content=buffer, status=200), limit=MAX_KML_BYTES)
        members = zfs.glob("*")
        if not members:
            msg = f"The archive of {url} holds no file."
            raise ProductFileNotFoundError(msg)
        handle = zfs.open(members[0])
        # keep the compressed buffer and zip filesystem alive so the handle stays readable while
        # lxml pulls from it incrementally
        self._zip_refs = (buffer, zfs, handle)
        return handle

    def read(self, url: str, steps_of: Iterable[str] | None = None) -> None:
        """Download and read DWD XML Weather Forecast File of Type KML.

        Args:
            url: The file.
            steps_of: The elements (any casing) to note the steps of at which some station of the file has a value
                (`given_timesteps`), of every station of the file and not only of the ones asked for. The file writes
                `-` for a step a product does not give just as for a value that is missing, and a step that no station
                has a value at is the former. None, which `dwd/dmo` shares this class with, notes none. Only these
                elements are looked at for a station not asked for, and not at all once every step of every one of
                them has been seen (an element the file does not have is never complete).

        """
        self._url = url
        # Skip if this URL's forecasts are already parsed: made the current ones again, and the newest of those held
        run = self._parsed.get(url)
        if run is not None:
            self._parsed.move_to_end(url)
            self.metadata, self.timesteps, self.data, self.given = run.metadata, run.timesteps, run.data, run.given
            return

        log.info(f"Downloading KMZ file {Path(url).name}")
        with self.naming_unreadable_run(url):
            handle = self.fetch(url)
            archive = None if self._held == self._requested or self._zip_refs is None else self._zip_refs[1]
            self._parse(url, handle, archive, steps_of)

    def _parse(self, url: str, handle: BinaryIO, archive: ZipFileSystem | None, steps_of: Iterable[str] | None) -> None:
        """Parse the KML of an opened file and keep what it holds for the stations to be held."""
        log.info("Parsing KML data")

        # Stream straight from the (incrementally decompressed) zip handle. Using end-only events
        # plus sibling pruning in iter_items keeps peak memory bounded by the compressed file size
        # rather than the ~600MB of decompressed KML.
        self.iter_elems = iterparse_xml(handle)
        prod_items = {
            "issuer": "Issuer",
            "product_id": "ProductID",
            "generating_process": "GeneratingProcess",
            "issue_time": "IssueTime",
        }
        nsmap = None
        # Get Basic Metadata
        prod_definition = None
        prod_definition_tag = None
        for _, element in self.iter_elems:
            # namespaces are declared on the root and inherited, so any element carries the full map
            if nsmap is None:
                nsmap = element.nsmap
                prod_definition_tag = f"{{{nsmap['dwd']}}}ProductDefinition"
            if element.tag == prod_definition_tag:
                prod_definition = element
                # stop processing after head; leave forecast placemarks for iteration
                break
        if prod_definition is None or nsmap is None:
            msg = "Could not find ProductDefinition in KML file"
            raise ValueError(msg)
        self.metadata = {k: prod_definition.find(f"{{{nsmap['dwd']}}}{v}").text for k, v in prod_items.items()}
        self.metadata["issue_time"] = dt.datetime.fromisoformat(self.metadata["issue_time"])
        # Get time steps.
        timesteps = prod_definition.findall(
            "dwd:ForecastTimeSteps",
            nsmap,
        )[0]
        self.timesteps = [i.text for i in list(timesteps)]
        # the callers make times of them, outside this reader: a step that is none fails here, where the copy is named
        for step in self.timesteps:
            dt.datetime.fromisoformat(cast("str", step))
        # save namespace map for later iteration
        self.nsmap = nsmap
        # release the head subtree before iterating placemarks
        prod_definition.clear()
        self._store_station_forecasts(None if steps_of is None else frozenset(e.lower() for e in steps_of))
        self._parsed[url] = _ParsedRun(self.metadata, self.timesteps, self.data, self._held, self.given, archive)
        while len(self._parsed) > self._keep_parsed:
            self._parsed.popitem(last=False)

    def iter_items(self) -> Iterator[Element]:
        """Iterate over station forecasts, pruning parsed elements to bound memory."""
        if self.iter_elems is None or self.nsmap is None:
            return
        placemark_tag = f"{{{self.nsmap['kml']}}}Placemark"
        for _, element in self.iter_elems:
            if element.tag != placemark_tag:
                continue
            yield element
            # release the finished placemark and every preceding sibling still held under the root,
            # so the tree never accumulates more than one placemark at a time
            element.clear()
            while element.getprevious() is not None:
                del element.getparent()[0]

    def get_metadata(self) -> pl.DataFrame:
        """Get metadata as DataFrame."""
        return pl.DataFrame([self.metadata], orient="row")

    def _store_station_forecasts(self, steps_of: frozenset[str] | None = None) -> None:
        """Store station forecasts in self.data.

        For mosmix we want the reader to only go once through the file and store
        all data (meaning all queried stations) in memory. This is to avoid
        multiple downloads/parses of the same file when users want to access
        data of multiple stations.

        What is stored is the text of the file: as Python floats, the stations of MOSMIX-S take twice the memory
        (GH-5020), and a `rank` names every station while it reads only the nearest.

        Returns:
            None

        """
        self.data = {}
        self.given = None
        nsmap = self.nsmap
        if nsmap is None:
            return
        # per element asked for, the steps no station has had a value at so far: an element given at every step is done
        # at the first station that has it, and one given at some steps only (MOSMIX-L's `TX`, MOSMIX-SNOW's `SnCv`)
        # has its stations' strings split until the file ends
        unseen = None if steps_of is None else {element: set(range(len(self.timesteps))) for element in steps_of}
        for station_forecast in self.iter_items():
            station_id = station_forecast.find("kml:name", nsmap)
            if station_id is None:
                continue
            station_id = station_id.text
            requested = station_id in self._held
            if not requested and not (unseen and any(unseen.values())):
                continue
            if requested:
                self.data[station_id] = {}
            for element, measurement_string in self._elements_of(station_forecast, nsmap):
                if unseen:
                    self._note_steps(unseen, element, measurement_string)
                if requested:
                    self.data[station_id][element] = measurement_string
            station_forecast.clear()
        if unseen is not None:
            self.given = {
                element: [step for i, step in enumerate(self.timesteps) if i not in pending]
                for element, pending in unseen.items()
            }

    def _note_steps(self, unseen: dict[str, set[int]], element: str, measurement_string: str) -> None:
        """Strike the steps a station has a value of off those of the element that no station has had one at yet."""
        pending = unseen.get(element)
        if not pending:
            return
        tokens = measurement_string.split()
        pending.difference_update(i for i in tuple(pending) if i < len(tokens) and tokens[i] != MISSING_VALUE)

    @staticmethod
    def _elements_of(station_forecast: Element, nsmap: dict[str, str]) -> Iterator[tuple[str, str]]:
        """Give the elements a station's placemark holds, by lower-case name, with the string of its values."""
        for measurement_item in station_forecast.findall("kml:ExtendedData/dwd:Forecast", nsmap):
            measurement_parameter = measurement_item.get(f"{{{nsmap['dwd']}}}elementName")
            if measurement_parameter is None:
                continue
            measurement_string = next(iter(measurement_item)).text
            if measurement_string is None:
                continue
            yield measurement_parameter.lower(), measurement_string

    def given_timesteps(self, url: str, element: str) -> list[str] | None:
        """Give the steps of a parsed file at which some station of it has a value of the element.

        An element no station has a value of is given at no step (an empty list). None where the file is not held
        (never read, or dropped for a newer one) or the reader was not asked to collect the steps.
        """
        run = self._parsed.get(url)
        if run is None or run.given is None:
            return None
        return run.given.get(element.lower(), [])

    def station_timesteps(self, url: str, station_id: str, element: str) -> tuple[list[str], list[str]]:
        """Give the steps of a held file, and those of them at which a station of it has a value of the element.

        The station has none where the file does not give it the element. Both lists are empty where the file is not
        held.
        """
        run = self._parsed.get(url)
        if run is None:
            return [], []
        values = run.data.get(station_id, {}).get(element.lower(), "").split()
        return run.timesteps, [
            step for step, value in zip(run.timesteps, values, strict=False) if value != MISSING_VALUE
        ]

    def _read_again_for(self, station_id: str) -> None:
        """Parse the current file again where it was not read for a station of `station_ids` (`hold_first`)."""
        url = self._url
        run = None if url is None else self._parsed.get(url)
        if url is None or run is None or run.archive is None:
            return
        if station_id in run.held or station_id not in self._requested:
            return
        self._held = self._requested
        # let go of what the first parse held before the second one builds the whole
        del self._parsed[url]
        self.data = {}
        archive, steps_of = run.archive, run.given
        del run
        with self.naming_unreadable_run(url):
            self._parse(url, archive.open(archive.glob("*")[0]), None, steps_of)

    def get_station_forecast(self, station_id: str) -> pl.DataFrame:
        """Get forecasts as DataFrame."""
        self._read_again_for(station_id)
        station_forecast_values = self.data.get(station_id)
        if not station_forecast_values:
            return pl.DataFrame()
        # str.split() already collapses the whitespace-separated value list
        # the text becomes numbers here, so a value that is none fails here and not in `read`
        with self.naming_unreadable_run(cast("str", self._url)):
            data = {"timestamp": self.timesteps} | {
                element: [None if i == MISSING_VALUE else float(i) for i in text.split()]
                for element, text in station_forecast_values.items()
            }
            df = pl.DataFrame(data)
        # a value the file writes as "-" is None now, so the text beside each None is that "-". It is kept beside its
        # column for `quality_flags` (GH-2759)
        return df.with_columns(
            pl.when(pl.col(parameter).is_null()).then(pl.lit(MISSING_VALUE)).alias(raw_column(parameter))
            for parameter in station_forecast_values
        )
