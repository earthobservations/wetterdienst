# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD SWSMOS (Straßenwetter-MOS) road weather forecast provider.

DWD publishes one CSV file per model run under
https://opendata.dwd.de/weather/local_forecasts/swsmos/ (``swsmos_<YYYYMMDDHH0000>_opendata.csv.bz2``),
each holding an hourly forecast to +167 h for every road weather station. The station catalogue is
``swsKatalog.csv.bz2``. See ``metadata.py`` for the field/unit mapping.

Each run file is a small deviation from a plain CSV: line 1 is the header, line 2 is the run
timestamp, and the remaining lines are ``ID;Lat;Lon;YYYYMMDDHHmm;<values...>`` rows (one per station
per forecast hour). Values use ``.`` decimals; the catalogue uses ``,`` decimals.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import re
from dataclasses import dataclass
from enum import Enum
from http import HTTPStatus
from typing import TYPE_CHECKING, cast
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import InvalidEnumerationError, InvalidTimeIntervalError, IssueNotFoundError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.quality_flags import join_quality_flags, null_sentinels, raw_column, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.dwd.swsmos.metadata import DwdSwsmosMetadata
from wetterdienst.util.archive import bunzip2
from wetterdienst.util.datetime import refuse_span_with_offset
from wetterdienst.util.enumeration import parse_enumeration_from_template
from wetterdienst.util.network import download_file, list_remote_files_fsspec
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download

if TYPE_CHECKING:
    from collections.abc import Iterator

    from typing_extensions import Unpack

    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowOptions
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_UTC = ZoneInfo("UTC")
_BASE_URL = "https://opendata.dwd.de/weather/local_forecasts/swsmos"
_CATALOG_URL = f"{_BASE_URL}/swsKatalog.csv.bz2"
_LATEST_FILE = "swsmos_LATEST_opendata.csv.bz2"
# a run file unpacks to 26 MB and the catalogue to 0.1 MB: ten times the larger is the most either may claim
_MAX_UNPACKED_BYTES = 256 * 1024**2


class DwdForecastDate(Enum):
    """Sentinel selecting the latest available model run."""

    LATEST = "latest"


# what a run file is called, and nothing else. A bare ``swsmos_`` prefix also matches a checksum
# sidecar or a second product published beside the runs, and one of those sorts after the run it
# belongs to -- so the newest name would be a file that is not a run, handed straight to bz2
_RUN_FILE = re.compile(r"^swsmos_(\d{14})_opendata\.csv\.bz2$")


def _list_runs(settings: Settings) -> tuple[dict[str, str], list[str]]:
    """List the run directory: every name it holds with its URL, and the run files among them, oldest first.

    Never cached, so the newest run and the runs on offer are current. Fixed-width digits, so
    lexical order is chronological order.
    """
    files = list_remote_files_fsspec(f"{_BASE_URL}/", settings, CacheExpiry.NO_CACHE)
    names = {f.rsplit("/", 1)[-1]: f for f in files}
    return names, sorted(n for n in names if _RUN_FILE.match(n))


def _run_url(issue: dt.datetime) -> str:
    return f"{_BASE_URL}/swsmos_{issue:%Y%m%d%H}0000_opendata.csv.bz2"


def _read_run_csv(content: bytes, url: str) -> pl.DataFrame:
    """Decompress and parse a run file, dropping the run-timestamp line between header and data."""
    lines = bunzip2(content, url=url, limit=_MAX_UNPACKED_BYTES).decode("latin-1").splitlines()
    if len(lines) < 3:
        return pl.DataFrame()
    csv = ("\n".join([lines[0], *lines[2:]])).encode()
    return pl.read_csv(csv, separator=";", infer_schema_length=0)


def _read_run(content: bytes, url: str, *, asked_again: bool = False) -> pl.DataFrame | None:
    """Parse a run file, or say it could not be read.

    A body that is not the bz2 a run file should be raises out of `bunzip2` -- `ValueError`
    where it stops early, `OSError` where it was never bz2 -- and nothing between here and the
    caller catches, so a truncated download used to end the request in a traceback where a failed
    download ends it in an empty frame. It also lands in the cache, so the traceback would have
    repeated for twelve hours. Reported and answered the way a failed fetch is instead.

    A body holding no readings is the same answer. `bunzip2(b"")`, as `bz2.decompress`, returns `b""` rather than
    raising, so a zero-byte 200 -- the first instant of the file the uncached listing has just
    named, or a mirror answering with nothing -- parses to a frame of no rows and no columns. Read
    as a run that simply holds nothing, that frame was the request's answer and the run before it
    was never tried: the window the fallback exists for, one byte-count away from the truncation it
    does catch. A run file holds every station at every forecast hour, so one holding nothing is
    one that was not read.
    """
    # the same run is read twice where the first body came from the cache and could not be read,
    # and a second line saying exactly what the first one said reads as the per-station repetition
    # this provider exists to have stopped doing
    attempt = " (asked again past the cache)" if asked_again else ""
    try:
        df = _read_run_csv(content, url)
    except (OSError, ValueError, EOFError, pl.exceptions.PolarsError) as ex:
        log.warning(f"Failed to read SWSMOS run {url}{attempt}: {ex!r}")
        return None
    if df.is_empty():
        # compressed, and said to be: a run that arrives whole and decodes to nothing is a
        # different fault from one that arrives truncated, and "holds no readings (1900000 bytes)"
        # points at the second while describing the first
        log.warning(f"SWSMOS run {url}{attempt} holds no readings ({len(content)} compressed bytes)")
        return None
    return df


class DwdSwsmosValues(TimeseriesValues):
    """Values class for DWD SWSMOS road weather forecast data."""

    def __post_init__(self) -> None:
        """Post-initialization of the DwdSwsmosValues class."""
        super().__post_init__()
        # the run this request answers for, resolved and parsed once. `None` is "not looked up
        # yet"; an empty frame is "looked up, and there is nothing there". See `_run_frame`
        self._run_frame_cache: pl.DataFrame | None = None
        # the model run of that frame, from the name of its file; `None` for the `LATEST` alias, which names none
        self._run_issued: dt.datetime | None = None

    def _run_candidates(self, settings: Settings) -> tuple[list[tuple[str, CacheExpiry]], SkipCause | None]:
        """List the runs to try, newest first, with how long each may be answered from the cache.

        With them, why the request is left without a run where the list is empty (a `SkipCause`, which
        `file-skipped` words its advice by; `None` where there are runs): the directory came back empty or missing
        (`EMPTY_DIRECTORY`, which may be filled again), or it lists files but no run, a restructure that stays as it
        is and so one the reader cannot use (`UNPARSEABLE`, GH-3892).

        How long a run may be cached is a property of the URL, not of the request. A run named by
        its timestamp is that run for good; ``swsmos_LATEST...`` is a name whose content DWD
        replaces every hour, so caching it by URL for twelve hours -- as this did -- answered "the
        latest run" with one up to twelve hours old, whose first twelve forecast hours had already
        happened. Measured: at 22:57 UTC the alias was answered from the 21:00 run while the server
        served 22:00.

        So `LATEST` resolves to the newest run the listing names rather than to the alias. The two
        are the same bytes -- the server returns one ETag for both (``6ab20a9e-1da802``, with one
        content-length and one Last-Modified), the alias being a link rather than a copy -- and
        asking for the run by name is the same answer from a URL that cannot change under its cache
        entry. `dwd/road` likewise indexes the timestamped files and skips the aliases duplicating
        them. The listing itself is never cached, so "newest" is current.

        The newest run keeps the long expiry, though it is the one that can be caught mid-write.
        Review has twice proposed giving it the alias's five minutes so that a body cached
        half-written ages out in minutes rather than hours, and the arithmetic is against it: a
        timestamped run is immutable, so a five-minute entry re-downloads 1.9 MB up to twelve times
        an hour for a file that cannot have changed, every hour, to shorten a fault that needs DWD
        to be caught mid-write to happen at all. A long entry pays nothing in the healthy case and
        the re-ask carries the rare one. Repairing the bad entry itself, rather than aging it out,
        is `download_file`'s to do (GH-1947).

        Which is also why the run before it is offered as a fallback. An uncached listing names a
        run the moment it appears, and a run still being written cannot be read; a body that cannot
        be read is cached for twelve hours, so without somewhere else to go a single bad download
        would empty every request for half a day. An hour-old forecast is what `LATEST` should mean
        in that window, rather than nothing.
        """
        issue = cast("DwdSwsmosRequest", self._sr.request).issue
        if issue is not DwdForecastDate.LATEST:
            return [(_run_url(cast("dt.datetime", issue)), CacheExpiry.TWELVE_HOURS)], None
        names, runs = _list_runs(settings)
        if runs:
            return [(names[n], CacheExpiry.TWELVE_HOURS) for n in reversed(runs[-2:])], None
        if _LATEST_FILE in names:
            # nothing but the alias to go on. It is mutable, so it may only be held briefly: five
            # minutes is what `dwd/mosmix` holds its KML for, a bounded lag against an hourly cadence
            return [(names[_LATEST_FILE], CacheExpiry.FIVE_MINUTES)], None
        # every other way a run can fail says so; this one used to answer every station with an
        # empty frame and no diagnostic at all. The listing is retried and re-raises, so an empty
        # one means the server genuinely named nothing -- a directory reorganised or the products
        # renamed, which is a provider restructure rather than a day with no data
        log.warning(f"No SWSMOS run listed within {_BASE_URL}/; the file names may have changed")
        return [], SkipCause.UNPARSEABLE if names else SkipCause.EMPTY_DIRECTORY

    def _run_content(self, url: str, ttl: CacheExpiry, settings: Settings) -> bytes | None:
        """Fetch one run, or say it could not be fetched.

        A run named by its `issue` that the server answers with a 404, and that the listing does not
        name where it names others, raises `IssueNotFoundError`, as `dwd/mosmix` and `dwd/dmo` do
        for a run their listing does not name. It was answered with an empty frame per station,
        which a caller could not tell from a run holding nothing for that station (GH-2324).

        The listing is asked only after the 404, so a run fetched or cached costs no listing and is
        served whatever the listing says by now. It decides because a 404 alone does not: a run the
        listing names is the server's to serve, and refusing it would have `available_issues` offer
        a run this then called the caller's mistake; a listing naming no run is a directory moved,
        which says nothing about the issue. Both are warned about, as the 404 is.
        `LATEST` names no run of its own and asks only for runs the listing has just named, so a 404
        there is a run gone since, never the caller's. A listing that fails after the 404 raises, as
        it does for `LATEST`.

        A fetch that fails otherwise -- a timeout, a 5xx after the retries -- raises a
        `DownloadError`, as `dwd/observation` does: answered with `None` it read as a run holding
        nothing for the station (GH-2461). A connection that cannot be made at all raises `NoInternetError` (GH-2640).
        """
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        if isinstance(file.content, Exception):
            issue = cast("DwdSwsmosRequest", self._sr.request).issue
            if file.status == HTTPStatus.NOT_FOUND and issue is not DwdForecastDate.LATEST:
                names, runs = _list_runs(settings)
                if runs and url.rsplit("/", 1)[-1] not in names:
                    msg = f"Unable to find SWSMOS run {url}"
                    raise IssueNotFoundError(msg) from file.content
            # a 404 is a run that is not there, which the caller falls back from or reads as empty;
            # any other failure is an outage, which swallowed would read as a run holding nothing
            # for the station (GH-2461)
            if file.status != HTTPStatus.NOT_FOUND:
                file.raise_if_exception()
            log.warning(f"Failed to fetch SWSMOS run {url}: {file.content}")
            return None
        return file.content.read()

    def _run_frame(self, settings: Settings) -> pl.DataFrame:
        """Resolve and parse the run once, for every station it answers for.

        One run file holds every road station's whole forecast, where the collection above this
        asks for one station at a time -- so the run was listed, fetched and parsed once per
        station, and all but one station's rows thrown away each time. Five stations decompressed
        and parsed the same 306,612 rows five times -- 2.5 s of a 2.7 s request -- and twenty-five
        took 14.1 s, where the whole network of 1,836 stations would have spent a quarter of an
        hour on 1,836 parses of one file. They now take 0.7 s and 0.8 s: one parse either way,
        whatever the request asks for, and a filter over the parsed run per station after it.

        That filter is 1.08 ms against the 306,612 rows, so it is near-flat rather than flat --
        1.98 s for the whole network. `partition_by("ID", as_dict=True)` would make it literally
        flat and costs 0.065 s once, which is the better trade above about sixty stations and the
        worse one below it: a request for one station, or for the stretch of road this network
        invites, would pay 65 ms to save 1 ms. Measured rather than assumed, and left as the filter
        because the small request is the common one. The file itself comes from the cache; what
        was repeated is the bz2 decompress and the CSV parse (~0.5 s), and -- for a `LATEST`
        request -- the uncached directory listing that resolves the alias, which is a remote round
        trip rather than local work.

        The whole run is kept, where road keeps only its last station group: a run is one file of
        some 20 MB no matter how wide the request or how long the window, so there is nothing here
        to bound. Nor is there a key. A group varies from station to station, while the run is a
        property of the request -- `issue` is resolved when the request is built and cannot change
        while it is answered -- so the frame parsed for one station is by construction the frame
        every other station wants.

        For `DwdForecastDate.LATEST` that also makes the answer consistent rather than merely
        quicker: resolving the run once pins every station to it. The listing that says which run
        is newest is never cached, so resolved per station a walk that DWD publishes a run into
        answers the stations after that point from the new one -- a frame quietly mixing two model
        runs, with no cache entry in the way to make it rare.

        A run the server does not have (a 404) is kept as an empty frame, where `ipma`
        deliberately leaves a failed fetch uncached to be retried: there, a
        feed that fails costs that feed's stations, while here one file is the whole request, so
        asking again per station cannot answer a different question. `download_file` has already
        asked twice by then -- `_worth_retrying_download` governs what a blip is -- and 1,836
        stations asking 3,672 times is a herd against a server that has just failed, not a
        recovery. The warning naming the run says what happened. The exceptions are a pinned
        `issue` the server does not hold, which `_run_content` raises as `IssueNotFoundError`
        (nothing is cached then, so every station is refused alike), and a run whose fetch failed
        otherwise, which `_run_content` raises as a `DownloadError` (GH-2461).
        """
        if self._run_frame_cache is None:
            frame = pl.DataFrame()
            candidates, no_run = self._run_candidates(settings)
            # why the newest candidate, the run the request names, could not be used: what `file-skipped` tells if
            # no candidate could (GH-3892). A 404 is a run withdrawn since the listing (it may be back), a zero-byte
            # 200 is the first instant of a run being written (an empty body, as `dwd/poi` and `metno/frost` tell
            # it), a body that arrived and could not be read is a run that would not parse (it heals where DWD was
            # still writing it, as for `LATEST`, and does not for a pinned `issue`). The runs behind it are
            # stand-ins for it: the next request lists again and asks for the then newest, so what met the newest
            # is what a retry meets
            cause: SkipCause | None = None
            for url, ttl in candidates:
                content = self._run_content(url, ttl, settings)
                df = _read_run(content, url) if content is not None else None
                if content is not None and df is None and not settings.cache_disable:
                    # a body that cannot be read is held under its URL for as long as a good one
                    # would be, so what the cache hands back says nothing about what the server has
                    # now. Asked once more past it, a run DWD has since finished writing is read
                    # now.
                    #
                    # Whether to do this when a fallback exists was argued both ways in review, so
                    # the trade is written down rather than left to the next reader. Against: a
                    # `NO_CACHE` fetch is served by a plain `HTTPFileSystem`, so the good body is
                    # never written back over the bad one -- every later request pays for the file
                    # again, where falling back to the run before this one costs nothing and is
                    # already correct. For: that fallback is not free either, it is an hour of
                    # answering with yesterday's hour while the run the caller asked for sits
                    # complete on the server, and it is invisible where the re-ask's cost is not.
                    # `LATEST` means the newest run there is, not the newest one a stale cache
                    # entry will admit to, so the re-ask is made either way. The duplicate fetch
                    # this costs on a cache miss -- DWD listing a run mid-write, the body arriving
                    # half-written and being asked for again a moment later -- is one request's
                    # worth, against an hour of every request's.
                    #
                    # Where it is not one request's worth: a body that stays unreadable is read
                    # from the cache and then fetched whole on every request until its entry
                    # expires. For `LATEST` that ends within about two hours, as the bad run ages
                    # out of the two candidates; for a pinned `issue`, which has one candidate and
                    # a twelve-hour entry, it does not -- a caller polling a run DWD serves corrupt
                    # pays a full 1.9 MB for every poll until the entry expires. Repairing that
                    # means evicting the entry, which is `download_file`'s filesystem to evict and
                    # every provider's to be broken by (GH-1947)
                    #
                    # Only a body that arrived and could not be read: a fetch that failed has
                    # already been retried by `download_file`, and asking a server that just
                    # refused to serve the file is not a recovery.
                    #
                    # Guarded on `cache_disable`, which now means what it says. It did not when
                    # this was written: `NetworkFilesystemManager` keyed its filesystems by TTL and
                    # client kwargs alone and registered one only where that key was new, so a
                    # request made with caching disabled was served by whatever had been registered
                    # first in that thread, cache and all -- and reading the flag as "this body came
                    # off the wire" would have skipped the re-ask in the one case that needed it.
                    # GH-1947 put `cache_disable` in that key (GH-1954), so a request that disables
                    # the cache is now built a filesystem that has none, and there is provably
                    # nothing to ask past: the re-ask would fetch the same bytes down the same wire.
                    content = self._run_content(url, CacheExpiry.NO_CACHE, settings)
                    df = _read_run(content, url, asked_again=True) if content is not None else None
                if df is not None:
                    frame = df
                    stamp = _RUN_FILE.match(url.rsplit("/", 1)[-1])
                    self._run_issued = (
                        dt.datetime.strptime(stamp.group(1), "%Y%m%d%H%M%S").replace(tzinfo=_UTC) if stamp else None
                    )
                    break
                if cause is None:
                    cause = (
                        SkipCause.WITHDRAWN
                        if content is None
                        else SkipCause.MAINTENANCE
                        if not content
                        else SkipCause.UNPARSEABLE
                    )
            if frame.is_empty():
                note_skipped_download(cause or cast("SkipCause", no_run), whole_request=True)
            self._run_frame_cache = frame
        return self._run_frame_cache

    def query(self, **rows: Unpack[RowOptions]) -> Iterator[ValuesResult]:
        """Answer each station of the request, from one run resolved for this query.

        The run is pinned for the length of a query and no longer. The `finally` is what delivers
        that, on both counts: the frame does not outlive the walk it was parsed for, and a caller
        keeping the values object and querying it again on a timer therefore meets a cleared cache
        and is answered with the run published since. Clearing on the way in as well guards a path
        that would leave the cache populated without that `finally` having run; there is none
        today, which is why no test fails when it is taken out. `ValuesResult` holds the values
        object that produced it, so without that second clear a request for one station's forecast
        handed back a result pinning the whole network's parsed run for as long as the caller kept
        it. Neither clear makes this re-entrant: two interleaved walks over one values object would
        tread on each other's run.
        """
        self._begin_or_end_walk()
        try:
            yield from super().query(**rows)
        finally:
            self._begin_or_end_walk()

    def _forget_walk_state(self) -> None:
        self._run_frame_cache = None
        self._run_issued = None

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, ParameterModel):
            dataset = parameter_or_dataset.dataset
        elif isinstance(parameter_or_dataset, DatasetModel):
            dataset = parameter_or_dataset
        else:
            return pl.DataFrame()

        settings = cast("Settings", self._sr.request.settings)
        df = self._run_frame(settings)
        if df.is_empty() or "ID" not in df.columns:
            return pl.DataFrame()
        df = df.filter(pl.col("ID") == station_id)
        if df.is_empty():
            return pl.DataFrame()
        columns = [p.name_original for p in dataset.parameters if p.name_original in df.columns]
        # a text that is no number is no reading (the run file read on 2026-10-12 holds none): it becomes null, and the
        # text stays beside the value as `raw:` (GH-2759)
        cleaned = {column: null_sentinels(pl.col(column), non_numeric=True) for column in columns}
        df = df.select(
            pl.col("YYYYMMDDHHmm")
            # DWD stamps its runs in UTC, which is how the core reads a stamp that carries no zone
            .str.to_datetime("%Y%m%d%H%M")
            .alias("timestamp"),
            *[value.alias(column) for column, (value, _) in cleaned.items()],
            *[raw.alias(raw_column(column)) for column, (_, raw) in cleaned.items()],
        )
        df = unpivot_with_raw(df, index=["timestamp"])
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        df = df.select(
            pl.col("parameter"),
            pl.col("timestamp"),
            pl.col("value"),
            join_quality_flags(None, raw=pl.col("raw")),
        )
        # a forecast is dated by its model run and not by the file it was published in: the run its file is named for
        # (GH-2567 asks for the date of the update), for a run that has steps the answer keeps
        return self._note_files_with_rows(
            df.with_columns(pl.lit(self._run_issued, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)), dataset
        )


@dataclass(kw_only=True)
class DwdSwsmosRequest(TimeseriesRequest):
    """Request class for DWD SWSMOS road weather forecast data."""

    metadata = DwdSwsmosMetadata
    _values = DwdSwsmosValues

    def _forecast_horizon_of(self, dataset: DatasetModel) -> dt.timedelta:  # noqa: ARG002
        """Give how far a run reaches: the hourly steps out to +167 h (GH-4939)."""
        return dt.timedelta(hours=167)

    issue: str | dt.datetime | DwdForecastDate = DwdForecastDate.LATEST

    def __post_init__(self) -> None:
        """Resolve the ``issue`` (model run) to LATEST or a UTC hour."""
        super().__post_init__()
        issue: str | dt.datetime | DwdForecastDate = self.issue
        # a datetime names no member of the enumeration, so only a string or a member is looked up
        if not isinstance(issue, dt.datetime):
            with contextlib.suppress(InvalidEnumerationError):
                issue = parse_enumeration_from_template(issue, DwdForecastDate)
        if issue is not DwdForecastDate.LATEST:
            if isinstance(issue, str):
                refuse_span_with_offset(issue, "issue")
                try:
                    issue = dt.datetime.fromisoformat(issue)
                except ValueError as e:
                    raise InvalidTimeIntervalError(str(e)) from e
            # in UTC before it is floored, as `dwd/dmo` and `dwd/mosmix` do: DWD stamps its runs in
            # UTC. A naive issue is UTC already; one with an offset kept its wall-clock hour and was
            # relabelled UTC, so 13:00+02:00 read the 13 UTC run, not the 11 UTC one (GH-2288)
            issue = issue.astimezone(_UTC) if issue.tzinfo else issue.replace(tzinfo=_UTC)
            issue = dt.datetime(issue.year, issue.month, issue.day, issue.hour, tzinfo=_UTC)
        self.issue = issue

    @classmethod
    def available_issues(cls, settings: Settings) -> list[dt.datetime]:
        """Return the runs DWD holds, as tz-aware UTC datetimes in ascending order.

        One run file holds every road station, so the list is the same for every station. Only the
        timestamped run files are listed; the ``swsmos_LATEST`` alias names one of them again.
        """
        _, runs = _list_runs(settings)
        if not runs:
            # answered with no issues, and said to be. Not blamed on renamed files: a directory that
            # moved lists as empty too. Offline is not that: the listing raises `NoInternetError`
            log.warning(
                f"No SWSMOS run listed within {_BASE_URL}/; a directory that moved looks the same as one that is empty",
            )
            return []
        return [
            dt.datetime.strptime(cast("re.Match", _RUN_FILE.match(name)).group(1), "%Y%m%d%H%M%S").replace(tzinfo=_UTC)
            for name in runs
        ]

    def _narrowed_by(self, dataset: DatasetModel) -> list[tuple[str, str | None]]:
        """Add what the request asks of the run to what it is held to (`parameter-without-rows`)."""
        narrowed = super()._narrowed_by(dataset)
        if isinstance(self.issue, dt.datetime):
            narrowed.append((f"the run issued {self.issue:%Y-%m-%d %H} UTC", None))
        return narrowed

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=_CATALOG_URL,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # the catalogue is one required file, so any failure of it -- a 404 included -- is an outage,
        # which swallowed would read as a network without stations (GH-2519). A failed connection
        # (NoInternetError) is raised as well (GH-2640)
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        # the catalogue is latin-1 encoded (German station names carry umlauts)
        catalogue = bunzip2(file.content.read(), url=_CATALOG_URL, limit=_MAX_UNPACKED_BYTES).decode("latin-1")
        catalogue = catalogue.encode("utf-8")
        df = pl.read_csv(catalogue, separator=";", infer_schema_length=0)
        if df.is_empty():
            return pl.LazyFrame()
        # catalogue columns: Kennung;Name;Streckentyp;Streckenbelag;Breite;Laenge;Hoehe;Flughafen;Inaktiv
        # (Breite/Laenge/Hoehe use a comma decimal separator, unlike the run files)
        # drop stations flagged inactive (the ``Inaktiv`` column is empty for active stations)
        if "Inaktiv" in df.columns:
            df = df.filter(pl.col("Inaktiv").is_null() | (pl.col("Inaktiv").str.strip_chars() == ""))
        df = df.select(
            pl.col("Kennung").alias("station_id"),
            # the catalogue pads some names with a trailing blank (`Darup `),
            # which an exact comparison of the name then misses
            pl.col("Name").str.strip_chars().alias("name"),
            pl.col("Breite").str.replace(",", ".").alias("latitude"),
            pl.col("Laenge").str.replace(",", ".").alias("longitude"),
            pl.col("Hoehe").str.replace(",", ".").alias("elevation"),
        )
        # the catalogue of 2026-10-26 lists Q311 twice, as the same line; a row that is the same station again is
        # one station (a different position under the same id is not, and stays for the catalogue rules to tell)
        return df.unique(maintain_order=True).lazy()
