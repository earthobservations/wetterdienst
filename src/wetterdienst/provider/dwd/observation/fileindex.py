# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""File index for DWD climate observations."""

from __future__ import annotations

import functools
import inspect
import logging
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar, cast

import polars as pl

from wetterdienst.exceptions import MetaFileNotFoundError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.extension import Extension
from wetterdienst.metadata.period import Period
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.dwd.observation.metadata import (
    DWD_URBAN_DATASETS,
    DWD_URBAN_DATASETS_WITHOUT_PERIOD_DIRECTORIES,
    HIGH_RESOLUTIONS,
    DwdObservationMetadata,
)
from wetterdienst.util.network import forget_remote_listing, list_remote_files_fsspec
from wetterdienst.util.response_warnings import FILE_SKIPPED, warn_response

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., Any])
#: the directories found empty by the lookup or the walk that is running (`remembering_empty_directories`), and none
#: outside one: a context variable, so that concurrent requests do not share it
_REMEMBERED: ContextVar[set[str] | None] = ContextVar("wetterdienst_empty_directories", default=None)
#: the directories whose listing a 404 dropped in the lookup or the walk that is running: once is enough, as the
#: listing made after it is the server's own (set and reset with `_REMEMBERED`)
_DROPPED: ContextVar[set[str] | None] = ContextVar("wetterdienst_dropped_listings", default=None)


@dataclass(frozen=True)
class _StationFiles:
    """A directory's file index (`create_file_index_for_climate_observations`) and where each station is in it.

    The index is sorted by station, so the files of a station are a slice of it, which costs nothing to make. Splitting
    the index into a frame for each of its 6,000 stations took 60 ms, more than the reads it saves for a walk of a few.
    """

    index: pl.DataFrame
    #: the rows of each station as (offset, length), None for a station whose rows are not one run of the index
    runs: dict[str, tuple[int, int] | None]

    @classmethod
    def of(cls, index: pl.DataFrame) -> _StationFiles:
        """Find the run of rows of each station of the index."""
        found = index.get_column("station_id").rle()
        runs: dict[str, tuple[int, int] | None] = {}
        offset = 0
        for length, station_id in zip(
            found.struct.field("len").to_list(), found.struct.field("value").to_list(), strict=True
        ):
            runs[station_id] = None if station_id in runs else (offset, length)
            offset += length
        return cls(index, runs)

    def of_station(self, station_id: str) -> pl.DataFrame:
        """Give the rows of a station, none of them for a station the directory has no file of."""
        if station_id not in self.runs:
            return self.index.clear()
        run = self.runs[station_id]
        if run is None:
            return self.index.filter(pl.col("station_id").eq(station_id))
        return self.index.slice(*run)


#: the file indexes of the directories the walk that is running has read, by the URL of the directory (with its `/`)
#: and what else the index is made of (`station_files`), and none outside one (set and reset with `_REMEMBERED`). Gone
#: with the walk, so the next request reads its directories afresh from the listings cache (GH-4676)
_LISTINGS: ContextVar[dict[tuple[str, str], _StationFiles] | None] = ContextVar(
    "wetterdienst_listed_file_indexes", default=None
)

STATION_ID_REGEX = r"_(\d{3,5})_"
DATE_RANGE_REGEX = r"_(\d{8}_\d{8})_"
#: the 1-, 5- and 10-minute stamps are MEZ before this year and UTC from it
MEZ_UNTIL_YEAR = 2000


def is_mez_file(filename: str) -> bool:
    """Tell whether the stamps of a historical 1-, 5- or 10-minute file are MEZ, the fixed UTC+1, not UTC.

    The file as a whole is one or the other, by the first day its name gives: the files of 2000 and later are
    UTC, those that begin before are MEZ. The year of a stamp does not tell, as the files meet at the turn of
    the year with an overlap: the 10-minute files of 2000 begin at 23:00 UTC on 1999-12-31 (stamp 199912312300),
    and the wind file of 1999 holds MEZ stamps into 2000-01-01 00:50 (GH-2815).
    """
    match = re.search(DATE_RANGE_REGEX, filename)
    return match is not None and int(match.group(1)[:4]) < MEZ_UNTIL_YEAR


def create_file_list_for_climate_observations(
    station_id: str,
    dataset: DatasetModel,
    period: Period,
    settings: Settings,
    date_ranges: list[str] | None = None,
) -> pl.Series:
    """Create a list of files for a given station id, dataset and period.

    Date ranges are used to reduce the number of files to be downloaded based on the date range of the files.
    This is useful for hourly or more fine-grained data, where the number of files can be very large.
    ``None`` selects every file of the station; an empty list selects none (a window no file covers).
    """
    result = file_index_of_station(station_id, dataset, period, settings)
    if date_ranges is not None:
        result = result.filter(pl.col("date_range").is_in(date_ranges))
    return result.get_column("url")


def file_index_of_station(
    station_id: str,
    dataset: DatasetModel,
    period: Period,
    settings: Settings,
) -> pl.DataFrame:
    """Give the rows of `create_file_index_for_climate_observations` that are a station's (see `station_files`)."""
    return station_files(
        station_id,
        _build_url_from_dataset_and_period(dataset, period),
        f"{dataset.resolution.value.value}/{period.value}",
        lambda: create_file_index_for_climate_observations(dataset, period, settings),
    )


def station_files(
    station_id: str,
    url: str,
    made_for: str,
    make_index: Callable[[], pl.LazyFrame],
) -> pl.DataFrame:
    """Give the rows of the file index of a directory that are a station's, with the index made once for a walk.

    Inside a walk (`remembering_empty_directories`) the index of a directory is made once, as one frame sorted by
    station, and a station is a slice of it; the next station, period or read of the same station is a lookup: the
    walk asks for the same directory four times for each station (the hook that fetches ahead and the collection,
    each for two periods), and the index of a directory of 6,000 files costs 8 to 21 ms to make from the listings
    cache (GH-4676). Outside one it is made for the call, as it always was. What is raised is what the index raises,
    `EmptyListingError` included, and is not remembered here (the walk remembers an empty directory itself).

    Args:
        station_id: the station.
        url: the directory the index lists.
        made_for: what else the index depends on, which is the same for the same text: two indexes of one directory
            that are not the same frame must not share it.
        make_index: makes the index, whole.

    """
    listings = _LISTINGS.get()
    if listings is None:
        return _collect(make_index().filter(pl.col("station_id").eq(station_id)))
    key = (f"{url.rstrip('/')}/", made_for)
    listed = listings.get(key)
    if listed is None:
        listed = listings[key] = _StationFiles.of(_collect(make_index()))
    return listed.of_station(station_id)


def _collect(file_index: pl.LazyFrame) -> pl.DataFrame:
    result = file_index.collect(background=False)
    if not isinstance(result, pl.DataFrame):
        msg = "Expected DataFrame from collect()"
        raise TypeError(msg)
    return result


def forget_listed_file_indexes(directory: str) -> None:
    """Drop the file indexes the walk that is running holds of the directory, or made from one below it.

    Called where the listing of a directory is dropped from the listings cache: the next index is made from the
    listing the server gives, as it was without the memory. The index of a directory that lists subdirectories (a year
    of the 1 and 5 minute precipitation) holds the files of those, so a directory below the one an index is of drops it.
    """
    listings = _LISTINGS.get()
    if not listings:
        return
    directory = f"{directory.rstrip('/')}/"
    for key in [key for key in listings if directory.startswith(key[0]) or key[0].startswith(directory)]:
        del listings[key]


def create_file_index_for_climate_observations(
    dataset: DatasetModel,
    period: Period,
    settings: Settings,
) -> pl.LazyFrame:
    """Create a file index for a given dataset and period."""
    url = _build_url_from_dataset_and_period(dataset, period)
    df_files = _create_file_index_for_dwd_server(url, settings, CacheExpiry.TWELVE_HOURS)
    # regarding the first filter (_), DWD has published some temporary files in the end of 2024
    # within https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/extreme_wind/now/
    # which are not valid files
    df_files = df_files.filter(
        pl.col("filename").str.starts_with("_").not_(),
        pl.col("filename").str.ends_with(Extension.ZIP.value),
    )
    df_files = df_files.with_columns(
        pl.col("filename").str.extract(STATION_ID_REGEX, 1).str.pad_start(5, "0").alias("station_id"),
    )
    df_files = df_files.filter(pl.col("station_id").is_not_null() & pl.col("station_id").ne("00000"))
    if dataset.resolution.value in HIGH_RESOLUTIONS and period == Period.HISTORICAL:
        # Date range string for additional filtering of historical files
        df_files = df_files.with_columns(pl.col("filename").str.extract(DATE_RANGE_REGEX).alias("date_range"))
        # the file name's days are days of the stamps in the file: UTC from 2000, MEZ (the fixed UTC+1, never
        # Europe/Berlin with its summer time) before, which the values shift to UTC after reading (GH-2811)
        first_day = pl.col("date_range").str.split("_").list.first().str.to_datetime("%Y%m%d")
        last_day = pl.col("date_range").str.split("_").list.last().str.to_datetime("%Y%m%d")
        start = _midnight_in_utc(first_day)
        end = _midnight_in_utc(last_day, days=1)
        # the files of 1999 and of 2000 meet in an hour that both can hold (GH-2815): the 10 minute files of 2000
        # begin with the six stamps 23:00 to 23:50 UTC of 1999-12-31 (the wind file of 1999 ends with the same
        # instants as MEZ 00:00 to 00:50), and the 1- and 5-minute files of December 1999 hold stamps past their
        # MEZ midnight (1-minute: up to 00:59 MEZ; 5-minute: 00:00 MEZ, a row the parser drops, GH-2827), which
        # are 23:00 to 23:59 UTC. The files of 2000 begin at 00:00 UTC, but those of 10 minutes at 23:00 UTC. The
        # 10-minute file of 2000 is chosen from 22:00 UTC (every 10-minute dataset), one hour before its first
        # stamp: the file of 1999 lists the six stamps 23:00 to 23:50 MEZ (22:00 to 22:50 UTC) twice, one row a
        # copy of a row of the file of 2000, which tells the copy (GH-2829)
        utc_turn_of_the_year = pl.datetime(MEZ_UNTIL_YEAR, 1, 1, time_zone="UTC")
        end = pl.when(last_day.eq(pl.datetime(MEZ_UNTIL_YEAR - 1, 12, 31))).then(utc_turn_of_the_year).otherwise(end)
        if dataset.resolution.value == Resolution.MINUTE_10:
            start = (
                pl.when(first_day.eq(pl.datetime(MEZ_UNTIL_YEAR, 1, 1)))
                .then(start - pl.duration(hours=2))
                .otherwise(start)
            )
        df_files = df_files.with_columns(
            start.alias("start_timestamp"),
            end.alias("end_timestamp"),
        )
        df_files = df_files.with_columns(
            pl.when(pl.col("start_timestamp") > pl.col("end_timestamp"))
            .then(pl.col("start_timestamp").min())
            .otherwise(pl.col("start_timestamp")),
            pl.when(pl.col("start_timestamp") > pl.col("end_timestamp"))
            .then(pl.col("end_timestamp").min())
            .otherwise(pl.col("end_timestamp")),
        )
    return df_files.sort(by=[pl.col("station_id"), pl.col("filename")])


def _midnight_in_utc(day: pl.Expr, days: int = 0) -> pl.Expr:
    """Return the midnight of ``day`` (plus ``days``) as the UTC instant the stamps of the files mean by it.

    Stamps of 1999 and before are MEZ, a fixed UTC+1, so their midnight is 23:00 UTC of the day before.
    """
    return (
        pl.when(day.dt.year() < MEZ_UNTIL_YEAR)
        .then(day - pl.duration(hours=1))
        .otherwise(day)
        .dt.replace_time_zone("UTC")
        .dt.offset_by(f"{days}d")
    )


def _meta_data_url(resolution: str, dataset: str) -> str:
    """Give the `meta_data` directory of a 1, 5 or 10 minute dataset, which lists a file for each of its stations."""
    return f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/{resolution}/{dataset}/meta_data/"


def _create_file_index_for_1minute_or_5minute_historical_precipitation_metadata(
    resolution: str, dataset: str, settings: Settings
) -> pl.LazyFrame:
    """Create metadata DataFrame for 1minute precipitation historical."""
    url = _meta_data_url(resolution, dataset)
    df_files = _create_file_index_for_dwd_server(url, settings=settings, ttl=CacheExpiry.METAINDEX)
    return df_files.with_columns(
        pl.col("filename").str.split("_").list.last().str.strip_suffix(".zip").alias("station_id"),
    )


class EmptyListingError(FileNotFoundError):
    """A directory of DWD's server whose listing came back empty, or that is not there (a 404).

    A `FileNotFoundError` with the message it always had, so that whoever caught that still does. It says which
    directory (`url`), which the lookups of `dwd/observation` and `dwd/derived` name in their `file-skipped` warning
    when they go on without it: it is no outage. A connection that cannot be made is a `NoInternetError` and a reset,
    a timeout or a 5xx a `DownloadError`, both raised by the listing itself and never turned into this. Meant to be
    caught where a directory is skipped; `describe_fields` lets it out as the `FileNotFoundError` it is.
    """

    def __init__(self, url: str) -> None:
        """Keep the URL of the directory, and say what the function always said of it."""
        super().__init__(f"url {url} does not have a list of files")
        self.url = url

    def __reduce__(self) -> tuple[type[EmptyListingError], tuple[str]]:
        """Rebuild from the url, as the constructor takes it (a copy or a pickle would pass the message)."""
        return type(self), (self.url,)


class DescriptionFileMissingError(MetaFileNotFoundError):
    """A directory of DWD's server that lists files, but none of the description of its stations (GH-3834).

    A `MetaFileNotFoundError`, as it was raised before, with the message it had; it says which directory (`url`).
    The lookups of `dwd/observation` skip the period as they skip an empty directory, and say so with `file-skipped`.
    The listing of the directory is dropped from the listings cache when this is raised (`forget_description_missing`),
    since DWD uploads the description after the files and the listing is no answer to keep for 12 hours. The files
    carry the ids of their stations, which are `station_ids`: a station that is not among them is not one the
    directory would have listed.
    """

    def __init__(self, url: str, what: str = "meta file", station_ids: frozenset[str] = frozenset()) -> None:
        """Keep the URL of the directory, what was missing in it and the stations its files name."""
        super().__init__(f"No {what} was found amongst the files at {url}.")
        self.url = url
        self.what = what
        self.station_ids = station_ids

    def __reduce__(self) -> tuple:
        """Rebuild from the url, what was missing and the stations, with the attributes set since."""
        return type(self), (self.url, self.what, self.station_ids), self.__dict__


def station_ids_of_files(filenames: list[str]) -> frozenset[str]:
    """Give the station ids that the names of the files of a directory carry, padded as the file index pads them."""
    ids = (re.search(STATION_ID_REGEX, name) for name in filenames)
    return frozenset(match.group(1).zfill(5) for match in ids if match and match.group(1).zfill(5) != "00000")


def forget_listing_of_missing_file(file_url: str, settings: Settings, ttl: CacheExpiry) -> None:
    """Drop the listing of the directory that listed a file the server answered with a 404 (GH-3892).

    The listing is kept for the `ttl` of the file index (12 hours), and a file it names that is gone has been
    renamed or withdrawn since (DWD renames the historical files at the annual rollover). Kept, the listing has the
    next request ask for the same name until it expires; dropped, the next request lists the directory afresh and
    finds the file under its new name. `ttl` is the one the directory was listed with.
    """
    directory = file_url.rsplit("/", maxsplit=1)[0]
    dropped = _DROPPED.get()
    if dropped is not None:
        if directory in dropped:
            return
        dropped.add(directory)
    # the directory the index lists is kept under its URL with `/`, a subdirectory `find` walked into (a year of the
    # 1- and 5-minute precipitation) under the one without (fsspec's `_walk` strips it)
    for key in (f"{directory}/", directory):
        forget_remote_listing(key, settings, ttl)
    forget_listed_file_indexes(directory)


def forget_description_missing(url: str, settings: Settings, ttl: CacheExpiry) -> None:
    """Drop the listing of a directory that has no description from the listings cache, as it is no answer to keep."""
    forget_remote_listing(url if url.endswith("/") else f"{url}/", settings, ttl)
    forget_listed_file_indexes(url)


#: why a lookup went without a directory, as the warning and `StationListingIncompleteError` say it
EMPTY_LISTING = "its listing came back empty or missing"
NO_DESCRIPTION = "it lists no description of its stations"
_WARNING_LEAD = {
    EMPTY_LISTING: "The listing of the directory {directory} came back empty or missing",
    NO_DESCRIPTION: "The directory {directory} lists no description of its stations",
}


def directory_of(url: str) -> str:
    """Give the directory of a URL as the warnings name it, in backticks.

    The path below `observations_germany/` for the observations, below `CDC/` for the others (`derived_germany/...`).
    """
    for marker in ("observations_germany/", "CDC/"):
        if marker in url:
            return f"`{url.rsplit(marker, maxsplit=1)[-1]}`"
    return f"`{url}`"


def warn_skipped_listings(label: str, skipped: dict[str, list[Period]], reason: str = EMPTY_LISTING) -> None:
    """Tell that the stations of a dataset were looked up without the periods whose directory could not be used.

    One `file-skipped` warning for each directory, which names it, the dataset (`label`) and the periods it was to list.
    That is what is certain: the stations that only those periods list are not in the answer, which may be partial,
    and the values or the history of such a station are not read.
    `reason` is why: the listing came back empty or missing (`EMPTY_LISTING`), or the directory lists files but no
    description of its stations (`NO_DESCRIPTION`).
    """
    for directory, periods in skipped.items():
        named = " and ".join(period.value for period in sorted(periods))
        lead = _WARNING_LEAD[reason].format(directory=directory)
        warn_response(
            log,
            FILE_SKIPPED,
            f"{lead}, so the {named} stations of {label} were not looked up, and a station that only that release "
            "lists is not in the answer, which may be partial. Try again later.",
        )


@contextmanager
def one_memory_of_empty_directories() -> Generator[None]:
    """Have the lookups and walks of the block share what `remembering_empty_directories` remembers (GH-5191)."""
    remembered, dropped, listings = _REMEMBERED.set(set()), _DROPPED.set(set()), _LISTINGS.set({})
    try:
        yield
    finally:
        _LISTINGS.reset(listings)
        _DROPPED.reset(dropped)
        _REMEMBERED.reset(remembered)


def remembering_empty_directories(method: _F) -> _F:
    """Have a lookup or a walk list a directory that is found empty once, for as long as it runs and no longer.

    A directory that comes back empty costs five requests (`list_remote_files_fsspec` reads its page and asks for it
    again for the index check), and a walk over stations asks for it at each of them, and the fetch-ahead hook again.
    What is remembered belongs to the call wrapped here, a lookup (`_all`) or a walk (`_walk`), and is gone with it: the
    next request asks again and sees the directory filled. Inside a wrapped call the outer one's is used, so the hook
    and the lookup a walk makes share it. A walk is a generator, which has no context of its own and may be left open:
    the memory is set around each step of it and not between, so it never outlives the step in the caller's context.
    Only an empty directory is remembered, not an error. A listing with files is not remembered as a listing (the
    listings cache keeps that), but the file index made of it is, as one frame sorted by station (a station is a
    slice of it) for the walk (`file_index_of_station`, GH-4676): the walk reads the same directory four times for
    each station (the hook that fetches ahead and the collection, each for two periods), and each read of a listing of
    6,000 files costs 8 to 21 ms. It is dropped when the listing is (`forget_listing_of_missing_file`), so that what
    follows a 404 is read afresh.
    """
    if inspect.isgeneratorfunction(method):

        @functools.wraps(method)
        def generator(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            remembered = _REMEMBERED.get()
            if remembered is None:
                remembered = set()
            dropped = _DROPPED.get()
            if dropped is None:
                dropped = set()
            listings = _LISTINGS.get()
            if listings is None:
                listings = {}
            steps = method(*args, **kwargs)
            try:
                while True:
                    token = _REMEMBERED.set(remembered)
                    token_dropped = _DROPPED.set(dropped)
                    token_listings = _LISTINGS.set(listings)
                    try:
                        item = next(steps)
                    except StopIteration:
                        return
                    finally:
                        _LISTINGS.reset(token_listings)
                        _DROPPED.reset(token_dropped)
                        _REMEMBERED.reset(token)
                    yield item
            finally:
                # the blocks the walk ends with run under the memory too
                token = _REMEMBERED.set(remembered)
                token_dropped = _DROPPED.set(dropped)
                token_listings = _LISTINGS.set(listings)
                try:
                    steps.close()
                finally:
                    _LISTINGS.reset(token_listings)
                    _DROPPED.reset(token_dropped)
                    _REMEMBERED.reset(token)

        return cast("_F", generator)

    @functools.wraps(method)
    def plain(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if _REMEMBERED.get() is not None:
            return method(*args, **kwargs)
        token = _REMEMBERED.set(set())
        token_dropped = _DROPPED.set(set())
        token_listings = _LISTINGS.set({})
        try:
            return method(*args, **kwargs)
        finally:
            _LISTINGS.reset(token_listings)
            _DROPPED.reset(token_dropped)
            _REMEMBERED.reset(token)

    return cast("_F", plain)


def _remembered_empty_directories() -> set[str]:
    """Give the directories found empty by the lookup or the walk that is running, a set of its own outside one."""
    remembered = _REMEMBERED.get()
    return remembered if remembered is not None else set()


def _create_file_index_for_dwd_server(
    url: str,
    settings: Settings,
    ttl: CacheExpiry,
) -> pl.LazyFrame:
    """List a directory of DWD's server, as a frame of its files, or raise the `EmptyListingError` that names it.

    The URL is a directory: one that does not end in `/` is listed as one that does, as a server answers it with a
    redirect, and only a URL with the `/` can be told an empty directory from a file (`list_remote_files_fsspec`).
    """
    url = url if url.endswith("/") else f"{url}/"
    empty = _remembered_empty_directories()
    if url in empty:
        raise EmptyListingError(url)
    urls = list_remote_files_fsspec(url, settings=settings, cache_expiry=ttl)
    if not urls:
        empty.add(url)
        raise EmptyListingError(url)
    df = pl.DataFrame({"url": urls}, schema={"url": pl.String}, orient="col")
    # the frame holds the addresses now: the list of them is as large again (GH-5410)
    del urls
    df = df.with_columns(
        # not `split("/")`, which makes a list of every part of every address first
        pl.col("url").str.replace(r"^.*/", "").alias("filename"),
    )
    return df.lazy()


def _build_url_from_dataset_and_period(
    dataset: DatasetModel,
    period: Period,
) -> str:
    """Build the URL for a given dataset."""
    if dataset in DWD_URBAN_DATASETS:
        # the 10 minute urban datasets carry a directory per period like the non-urban ones, so the
        # requested period has to reach the URL -- pinning it to ``recent`` served yesterday's data
        # for a ``now`` request and made ``historical`` unreachable altogether.
        urban_period = Period.RECENT if dataset in DWD_URBAN_DATASETS_WITHOUT_PERIOD_DIRECTORIES else period
        return f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/{dataset.resolution.value.value}/{dataset.name_original.removeprefix('urban_')}/{urban_period.value}/"
    if dataset in (
        DwdObservationMetadata.hourly.solar,
        DwdObservationMetadata.daily.solar,
    ):
        return f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/{dataset.resolution.value.value}/{dataset.name_original}/"
    return f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/{dataset.resolution.value.value}/{dataset.name_original}/{period.value}/"
