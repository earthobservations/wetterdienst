# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A walk reads the listing of a directory once, not four times for each station (GH-4676).

The values of a station read the directory of each period twice, once for the fetch-ahead (`_files_ahead`) and once
for the collection, and each read made the file index of the directory from the cached listing again: 8 to 21 ms for
6,000 files, over half of what a station cost from a warm cache. The index is now made once for a walk, as one frame
sorted by station (a station is a slice of it), next to the directories the walk found empty. What a lookup, a direct
call and the next request do, and what follows a 404, is what it was. The listing, the server and the downloads are
stubs: nothing here reaches the network.
"""

from __future__ import annotations

import datetime as dt
import time
from io import BytesIO
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.model import fetch_ahead
from wetterdienst.provider.dwd.derived import DwdDerivedMetadata
from wetterdienst.provider.dwd.derived import fileindex as derived_fileindex
from wetterdienst.provider.dwd.observation import DwdObservationRequest, api, fileindex
from wetterdienst.provider.dwd.observation.fileindex import (
    EmptyListingError,
    create_file_list_for_climate_observations,
    forget_description_missing,
    forget_listing_of_missing_file,
    remembering_empty_directories,
)
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

HISTORICAL = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/"
RECENT = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/recent/"
DAILY = DwdObservationMetadata.daily.climate_summary
IDS = [f"{number:05d}" for number in range(1, 7)]
UTC = ZoneInfo("UTC")


def _historical(station_id: str, tag: str = "hist") -> str:
    return f"{HISTORICAL}tageswerte_KL_{station_id}_19510101_20231231_{tag}.zip"


def _recent(station_id: str) -> str:
    return f"{RECENT}tageswerte_KL_{station_id}_20240101_20261231_akt.zip"


class _Listings:
    """The listing of DWD's server: what a directory holds, and how often each directory has been read."""

    def __init__(self) -> None:
        self.directories: dict[str, list[str]] = {
            HISTORICAL: [_historical(station_id) for station_id in IDS],
            RECENT: [_recent(station_id) for station_id in IDS],
        }
        self.reads: list[str] = []
        self.forgotten: list[str] = []

    def reads_of(self, directory: str) -> int:
        return self.reads.count(directory)


@pytest.fixture
def listings(monkeypatch: pytest.MonkeyPatch) -> _Listings:
    """Serve the directories from memory, counting every read of one."""
    state = _Listings()

    def listing(url: str, settings: Settings, cache_expiry: CacheExpiry) -> list[str]:  # noqa: ARG001
        state.reads.append(url)
        return list(state.directories.get(url, []))

    def forget(url: str, settings: Settings, cache_expiry: CacheExpiry) -> None:  # noqa: ARG001
        state.forgotten.append(url)

    monkeypatch.setattr(fileindex, "list_remote_files_fsspec", listing)
    monkeypatch.setattr(fileindex, "forget_remote_listing", forget)
    return state


def _files(station_id: str, period: Period = Period.HISTORICAL) -> list[str]:
    return create_file_list_for_climate_observations(station_id, DAILY, period, Settings()).to_list()


@remembering_empty_directories
def _in_a_walk(*station_ids: str) -> dict[str, list[str]]:
    return {station_id: _files(station_id) for station_id in station_ids}


def test_a_walk_reads_a_directory_once_for_every_station_and_every_read(listings: _Listings) -> None:
    """Each station is read four times in the real walk (two periods, the hook and the collection): the read is one."""

    @remembering_empty_directories
    def walk() -> None:
        for station_id in IDS:
            for _ in range(2):
                _files(station_id, Period.HISTORICAL)
                _files(station_id, Period.RECENT)

    walk()

    assert listings.reads_of(HISTORICAL) == 1
    assert listings.reads_of(RECENT) == 1


def test_what_a_walk_hands_out_is_what_a_direct_call_hands_out(listings: _Listings) -> None:
    """The memo is of the same index: the same URLs in the same order, for a station the directory lists or not."""
    listings.directories[HISTORICAL] = [
        _historical("00002", "b"),
        _historical("00002", "a"),
        *listings.directories[HISTORICAL],
    ]
    ids = [*IDS, "00099"]

    in_a_walk = _in_a_walk(*ids)
    direct = {station_id: _files(station_id) for station_id in ids}

    assert in_a_walk == direct
    assert in_a_walk["00099"] == []
    assert len(in_a_walk["00002"]) == 3


def test_outside_a_walk_every_call_reads_the_directory(listings: _Listings) -> None:
    """A direct call has no memory: it reads as it always did."""
    for station_id in IDS:
        _files(station_id)

    assert listings.reads_of(HISTORICAL) == len(IDS)


def test_the_memory_is_of_the_walk_and_not_of_the_next_request(listings: _Listings) -> None:
    """Two walks read the directory twice, and the second sees what the directory holds by then."""
    assert _in_a_walk("00001") == {"00001": [_historical("00001")]}
    listings.directories[HISTORICAL] = [_historical("00001", "new")]

    assert _in_a_walk("00001") == {"00001": [_historical("00001", "new")]}
    assert listings.reads_of(HISTORICAL) == 2


def test_a_walk_left_open_holds_no_memory_in_the_context_of_its_caller(listings: _Listings) -> None:
    """A generator has no context of its own: the memory is set around its steps and not between them."""

    @remembering_empty_directories
    def walk() -> Iterator[list[str]]:
        for station_id in IDS:
            yield _files(station_id)

    steps = walk()
    assert next(steps) == [_historical("00001")]
    assert fileindex._LISTINGS.get() is None  # noqa: SLF001
    assert _files("00002") == [_historical("00002")]
    assert next(steps) == [_historical("00002")]
    steps.close()

    assert fileindex._LISTINGS.get() is None  # noqa: SLF001
    # the call between the steps read the directory itself, and the two steps of the walk once: no memory was shared
    assert listings.reads_of(HISTORICAL) == 2


def test_two_walks_that_overlap_have_a_memory_each(listings: _Listings) -> None:
    """Two generators advanced in turn do not hand each other the listing the other read."""

    @remembering_empty_directories
    def walk() -> Iterator[list[str]]:
        for station_id in IDS:
            yield _files(station_id)

    first, second = walk(), walk()
    next(first)
    listings.directories[HISTORICAL] = [_historical("00002", "new")]
    next(second)
    assert next(second) == [_historical("00002", "new")]
    assert next(first) == [_historical("00002")]


def test_a_404_drops_the_memory_of_the_directory_with_its_listing(listings: _Listings) -> None:
    """What follows a 404 is the server's own listing, once, as without the memory (GH-3892)."""

    @remembering_empty_directories
    def walk() -> list[list[str]]:
        seen = [_files("00001")]
        # DWD renames the file: the listing names the new one, the old one is a 404
        listings.directories[HISTORICAL] = [_historical("00001", "new")]
        assert _files("00001") == seen[0], "the listing is kept until a 404 drops it"
        forget_listing_of_missing_file(_historical("00001"), Settings(), CacheExpiry.TWELVE_HOURS)
        seen.append(_files("00001"))
        # a second 404 of the directory in the walk drops nothing more: the listing made after the drop is the server's
        forget_listing_of_missing_file(_historical("00001"), Settings(), CacheExpiry.TWELVE_HOURS)
        seen.append(_files("00001"))
        return seen

    old, new, again = walk()

    assert old == [_historical("00001")]
    assert new == again == [_historical("00001", "new")]
    assert listings.reads_of(HISTORICAL) == 2
    assert listings.forgotten == [f"{HISTORICAL.rstrip('/')}/", HISTORICAL.rstrip("/")]


def test_a_404_in_a_directory_below_drops_the_index_of_the_directory_above(listings: _Listings) -> None:
    """The index of a directory with year subdirectories holds their files: a 404 in a year drops it."""
    root = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/historical/"
    listings.directories[root] = [f"{root}2024/1minutenwerte_nieder_00003_20240101_20240131_hist.zip"]
    dataset = DwdObservationMetadata["1_minute"].precipitation

    @remembering_empty_directories
    def walk() -> int:
        create_file_list_for_climate_observations("00003", dataset, Period.HISTORICAL, Settings())
        create_file_list_for_climate_observations("00003", dataset, Period.HISTORICAL, Settings())
        forget_listing_of_missing_file(f"{root}2024/x.zip", Settings(), CacheExpiry.TWELVE_HOURS)
        create_file_list_for_climate_observations("00003", dataset, Period.HISTORICAL, Settings())
        return listings.reads_of(root)

    assert walk() == 2


def test_an_empty_directory_is_not_made_an_index_of_and_a_filled_one_is_read_by_the_next_walk(
    listings: _Listings,
) -> None:
    """An empty listing raises as it did, once for the walk, and nothing of it is kept for the next."""
    listings.directories[HISTORICAL] = []

    @remembering_empty_directories
    def walk() -> int:
        for _ in range(3):
            with pytest.raises(EmptyListingError):
                _files("00001")
        return listings.reads_of(HISTORICAL)

    assert walk() == 1
    listings.directories[HISTORICAL] = [_historical("00001")]
    assert _in_a_walk("00001") == {"00001": [_historical("00001")]}


def test_a_failed_read_is_not_kept(listings: _Listings, monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing that raised is asked again at the next station, as before."""
    calls = []

    def failing(url: str, settings: Settings, cache_expiry: CacheExpiry) -> list[str]:  # noqa: ARG001
        calls.append(url)
        if len(calls) == 1:
            message = "reset"
            raise OSError(message)
        return listings.directories[url]

    monkeypatch.setattr(fileindex, "list_remote_files_fsspec", failing)

    @remembering_empty_directories
    def walk() -> list[str]:
        with pytest.raises(OSError, match="reset"):
            _files("00001")
        return _files("00001")

    assert walk() == [_historical("00001")]
    assert len(calls) == 2


def test_dwd_derived_reads_its_directory_once_for_a_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    """`dwd/derived` shares the memory: its files are listed with the same index and walked the same way."""
    directory = "https://opendata.dwd.de/climate_environment/CDC/derived_germany/soil/daily/recent/"
    reads: list[str] = []

    def listing(url: str, settings: Settings, cache_expiry: CacheExpiry) -> list[str]:  # noqa: ARG001
        reads.append(url)
        return [f"{directory}derived_germany_soil_daily_recent_v2_{number}.txt.gz" for number in (44, 45)]

    monkeypatch.setattr(fileindex, "list_remote_files_fsspec", listing)
    dataset = DwdDerivedMetadata["daily"]["soil"]

    @remembering_empty_directories
    def walk() -> list[list[str]]:
        return [
            derived_fileindex.create_file_list_for_climate_derived(
                station_id, dataset, Period.RECENT, Settings()
            ).to_list()
            for station_id in ("00044", "00045", "00044", "00046")
        ]

    first, second, third, none = walk()

    assert len(reads) == 1
    assert first == third
    assert first != second
    assert none == []
    assert len(first) == 1


# --- the real walk ---------------------------------------------------------------------------------------------------


def _stations(ids: list[str], resolution: str = "daily", dataset: str = "climate_summary") -> pl.DataFrame:
    return pl.DataFrame(
        {
            "resolution": [resolution] * len(ids),
            "dataset": [dataset] * len(ids),
            "station_id": ids,
            "start_timestamp": [dt.datetime(1900, 1, 1, tzinfo=UTC)] * len(ids),
            "end_timestamp": [dt.datetime(2030, 1, 1, tzinfo=UTC)] * len(ids),
            "latitude": [50.0 + index / 10 for index in range(len(ids))],
            "longitude": [8.0] * len(ids),
            "elevation": [100.0] * len(ids),
            "name": ids,
            "region": ["x"] * len(ids),
        },
    )


@pytest.fixture
def fetch_ahead_wanted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Say to `tests/conftest.py` that this test is of the fetch-ahead, which it keeps out of the others."""
    monkeypatch.setattr(fetch_ahead, "_host_slots", {})


def _walk_of_the_values(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, depth: int) -> list[str]:
    """Walk the values of six stations, the downloads stubbed: give the files the collection asked for, in order."""
    downloads: list[str] = []

    def download(remote_files: pl.Series, *_: object, **__: object) -> list[File]:
        downloads.extend(remote_files.to_list())
        return []

    def fetch(url: str, **_: object) -> File:
        # kept by the cache, or the fetching ahead stops at the first (GH-4972)
        return File(url=url, content=BytesIO(b""), status=200, cached_at=time.time())

    monkeypatch.setattr(DwdObservationRequest, "_all", lambda self: _stations(IDS).lazy())  # noqa: ARG005
    monkeypatch.setattr(api, "download_climate_observations_data", download)
    monkeypatch.setattr(fetch_ahead, "download_file", fetch)
    settings = Settings(cache_dir=tmp_path / "cache", fetch_ahead=depth)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")], settings=settings
    ).filter_by_station_id(IDS)

    list(request.values().query())
    return downloads


def _each_station_each_period() -> list[str]:
    return [_historical(station_id) if period == "h" else _recent(station_id) for station_id in IDS for period in "hr"]


def test_the_walk_of_the_values_reads_each_directory_once(
    listings: _Listings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The walk over six stations: the directory of each period is read once, not once for each station."""
    downloads = _walk_of_the_values(monkeypatch, tmp_path, depth=0)

    assert downloads == _each_station_each_period()
    assert listings.reads_of(HISTORICAL) == 1
    assert listings.reads_of(RECENT) == 1


@pytest.mark.usefixtures("fetch_ahead_wanted")
def test_the_walk_of_the_values_with_the_hook_that_fetches_ahead_reads_each_directory_once(
    listings: _Listings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The hook asks for the files of each station ahead of the collection, which asks again: still one read each."""
    asked: list[str] = []
    original = api.DwdObservationValues._files_ahead  # noqa: SLF001

    def spying(self: api.DwdObservationValues, station_id: str, datasets: object) -> object:
        asked.append(station_id)
        return original(self, station_id, datasets)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(api.DwdObservationValues, "_files_ahead", spying)

    downloads = _walk_of_the_values(monkeypatch, tmp_path, depth=2)

    assert set(asked) == set(IDS), "the hook was not asked for the stations: the test is not of the fetch-ahead"
    assert downloads == _each_station_each_period()
    assert listings.reads_of(HISTORICAL) == 1
    assert listings.reads_of(RECENT) == 1


def test_the_rows_of_a_station_are_found_in_an_index_whether_or_not_they_are_one_run() -> None:
    """The index is sorted by station, so a station is a slice of it; one that is not sorted is still found whole."""
    index = pl.DataFrame({"station_id": ["1", "1", "2", "3", "1"], "url": ["a", "b", "c", "d", "e"]})
    files = fileindex._StationFiles.of(index)  # noqa: SLF001

    assert files.of_station("2").get_column("url").to_list() == ["c"]
    assert files.of_station("3").get_column("url").to_list() == ["d"]
    assert files.of_station("1").get_column("url").to_list() == ["a", "b", "e"], "three rows in two runs"
    assert files.of_station("4").is_empty()
    assert files.of_station("4").columns == index.columns


def test_forget_description_missing_drops_the_memo_of_the_directory(listings: _Listings) -> None:
    """A directory without a description has its listing dropped, and the index made of it goes with it."""

    @remembering_empty_directories
    def walk() -> list[list[str]]:
        seen = [_files("00001")]
        listings.directories[HISTORICAL] = [_historical("00001", "new")]
        assert _files("00001") == seen[0], "the memo is kept until the listing is dropped"
        forget_description_missing(HISTORICAL, Settings(), CacheExpiry.TWELVE_HOURS)
        seen.append(_files("00001"))
        return seen

    old, new = walk()

    assert old == [_historical("00001")]
    assert new == [_historical("00001", "new")]
    assert listings.forgotten == [HISTORICAL]
    assert listings.reads_of(HISTORICAL) == 2


def test_a_404_met_while_a_walk_is_closed_is_not_dropped_a_second_time(listings: _Listings) -> None:
    """The blocks a walk ends with run under the same memory, the directories already dropped included."""

    @remembering_empty_directories
    def walk() -> Iterator[list[str]]:
        try:
            forget_listing_of_missing_file(_historical("00001"), Settings(), CacheExpiry.TWELVE_HOURS)
            yield _files("00001")
            yield _files("00002")
        finally:
            forget_listing_of_missing_file(_historical("00002"), Settings(), CacheExpiry.TWELVE_HOURS)

    steps = walk()
    next(steps)
    steps.close()

    # one drop of the directory (both spellings of its URL), not two
    assert listings.forgotten == [f"{HISTORICAL.rstrip('/')}/", HISTORICAL.rstrip("/")]
    assert fileindex._DROPPED.get() is None  # noqa: SLF001


MINUTES = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/air_temperature/"
MINUTES_HISTORICAL = f"{MINUTES}historical/"


def _minutes(station_id: str, year: int) -> str:
    return f"{MINUTES_HISTORICAL}10minutenwerte_TU_{station_id}_{year}0101_{year}1231_hist.zip"


def _walk_of_the_minutes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, listings: _Listings) -> list[str]:
    """Walk the 10 minute values of six stations over 2020: the files the collection asked for."""
    listings.directories[MINUTES_HISTORICAL] = [
        _minutes(station_id, year) for station_id in IDS for year in range(2019, 2022)
    ]
    downloads: list[str] = []

    def download(remote_files: pl.Series, *_: object, **__: object) -> list[File]:
        downloads.extend(remote_files.to_list())
        return []

    def fetch(url: str, **_: object) -> File:
        # kept by the cache, or the fetching ahead stops at the first (GH-4972)
        return File(url=url, content=BytesIO(b""), status=200, cached_at=time.time())

    monkeypatch.setattr(
        DwdObservationRequest,
        "_all",
        lambda self: _stations(IDS, "10_minutes", "temperature_air").lazy(),  # noqa: ARG005
    )
    monkeypatch.setattr(api, "download_climate_observations_data", download)
    monkeypatch.setattr(fetch_ahead, "download_file", fetch)
    request = DwdObservationRequest(
        parameters=[("10_minutes", "temperature_air", "temperature_air_2m")],
        periods=["historical"],
        start=dt.datetime(2020, 6, 1, tzinfo=UTC),
        end=dt.datetime(2020, 8, 1, tzinfo=UTC),
        settings=Settings(cache_dir=tmp_path / "cache", fetch_ahead=2),
    ).filter_by_station_id(IDS)

    list(request.values().query())
    return downloads


@pytest.mark.usefixtures("fetch_ahead_wanted")
def test_the_date_ranges_and_the_file_list_of_a_high_resolution_dataset_share_one_read(
    listings: _Listings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`_get_historical_date_ranges` and the file list each ask for the index, for the hook and the collection."""
    asked: list[str] = []
    original = api.DwdObservationValues._get_historical_date_ranges  # noqa: SLF001

    def spying(self: api.DwdObservationValues, station_id: str, *args: object) -> list[str]:
        asked.append(station_id)
        return original(self, station_id, *args)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(api.DwdObservationValues, "_get_historical_date_ranges", spying)

    downloads = _walk_of_the_minutes(monkeypatch, tmp_path, listings)

    # the window of 2020 is the one file of each station, which is what the date ranges select
    assert downloads == [_minutes(station_id, 2020) for station_id in IDS]
    assert asked.count("00001") >= 2, "the hook and the collection both asked for the date ranges of a station"
    assert listings.reads_of(MINUTES_HISTORICAL) == 1
