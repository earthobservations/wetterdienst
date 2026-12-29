# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""HungaroMet (Hungarian Meteorological Service) observation provider.

The measurements of the stations of HungaroMet, from the key-less file server of its Meteorological Data Repository
(https://odp.met.hu/climate/observations_hungary/): one zip archive of one CSV for each station, product and period,
and the station lists in ``meta/``. A product (``10_minutes``, ``10_minutes_wind``, ``hourly``, ``daily``,
``monthly``, ``daily_rain``) has three releases, which are the periods: ``historical`` (up to the end of the previous
year, several archives for a station with a long record, each named for the years it holds), ``recent`` (this year
to yesterday, one archive; that of a station that has closed stays as it was in its last year) and ``now``
(from yesterday on, one archive; for the 10-minute and hourly products).

The stations of a request are those of the list that have an archive in the directories of the periods it reads, and
the values of a station are read from the archives of the periods that reach into the window, the oldest first, so that
a stamp in two of them is the one of the historical archive (it has the final checks).

See ``metadata.py`` for the products and ``parser.py`` for the files; ``docs/data/provider/hungaromet/`` for what the
values are.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, NamedTuple, cast

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.judge import longest_run, plan_for, runs_read_alike
from wetterdienst.model.listing_gap import ListingGap
from wetterdienst.model.metadata import DatasetModel, ParameterModel, group_parameters_by_dataset
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues, grouped_read, merge_duplicate_readings
from wetterdienst.provider.hungaromet.observation.metadata import HungaroMetObservationMetadata
from wetterdienst.provider.hungaromet.observation.parser import UnreadableArchiveError, parse_stations, parse_values
from wetterdienst.util.network import download_file, drop_cached_file, forget_remote_listing, list_remote_files_fsspec
from wetterdienst.util.response_warnings import FILE_SKIPPED, SkipCause, note_skipped_download, warn_response
from wetterdienst.util.row_claim import claim_rows

if TYPE_CHECKING:
    from collections.abc import Sequence

    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_BASE_URL = "https://odp.met.hu/climate/observations_hungary"
#: the list of the automatic stations, which most of the products use
_AUTOMATIC = "station_meta_auto.csv"
#: why a directory was left out of the lookup of the stations, as `StationListingIncompleteError` words it
_EMPTY_LISTING = "its listing came back empty or missing"


class _Product(NamedTuple):
    """A product of the repository: its directory, the code in the name of its files and its station list."""

    directory: str
    code: str
    stations: str


#: the product of each ``(resolution, dataset)``. The wind stations have a list of their own (24 of them, five also in
#: the list of the automatic stations) and so do the rain stations
_PRODUCTS = {
    ("10_minutes", "data"): _Product("10_minutes", "10M", _AUTOMATIC),
    ("10_minutes", "wind"): _Product("10_minutes_wind", "10MWIND", "station_meta_auto_wind.csv"),
    ("hourly", "data"): _Product("hourly", "1H", _AUTOMATIC),
    ("daily", "data"): _Product("daily", "1D", _AUTOMATIC),
    ("daily", "rain"): _Product("daily_rain", "1RD", "station_meta_daily_rain.csv"),
    ("monthly", "data"): _Product("monthly", "1MO", _AUTOMATIC),
}
#: the suffix of the archives of a period, and how long the listing of its directory is kept (the historical archives
#: change once a year, the others every day, month or hour)
_SUFFIX = {Period.HISTORICAL: "hist", Period.RECENT: "akt", Period.NOW: "now"}
_LISTING_EXPIRY = {
    Period.HISTORICAL: CacheExpiry.TWELVE_HOURS,
    Period.RECENT: CacheExpiry.ONE_HOUR,
    Period.NOW: CacheExpiry.ONE_HOUR,
}
#: how long the archive of a period is kept: the historical one is written once a year, the recent one once a day
#: (about 09:50 UTC; the monthly one once a month) and the file of `now` every hour or 10 minutes
_ARCHIVE_EXPIRY = {
    Period.HISTORICAL: CacheExpiry.ONE_WEEK,
    Period.RECENT: CacheExpiry.ONE_HOUR,
    Period.NOW: CacheExpiry.FIVE_MINUTES,
}
#: what is read beside a window whatever the runs need: the neighbours of a jump (one step), which is a month for the
#: monthly values and two days at most for the others
_NEIGHBOURS = {"monthly": dt.timedelta(days=31)}
_NEIGHBOURS_DEFAULT = dt.timedelta(days=2)
#: the days read beside the whole calendar years of a cut, so that a run that reaches into them from before is seen to
#: begin outside them: longer than the gap that ends a run (four days at most)
_EDGE = dt.timedelta(days=7)
#: the first day any archive of the repository holds (none begins before 2002): a station that opened earlier starts
#: here
_FIRST_ARCHIVE_DAY = dt.datetime(2002, 1, 1, tzinfo=dt.UTC)
#: the recent release begins on 1 January of the year; in the first quarter the year before may not yet be in the
#: historical one (written once a year, the date is not stated), so it is read as well
_RECENT_GRACE_UNTIL_MONTH = 3
#: what the recent release holds, as a margin (a year, and last year too until the end of March), and the `now` one
_RECENT_SPAN = dt.timedelta(days=460)
_NOW_SPAN = dt.timedelta(days=3)


class _Archive(NamedTuple):
    """An archive in a listing: its URL and, for a historical one, the first and the last day it holds."""

    url: str
    first: dt.datetime | None
    last: dt.datetime | None


def _pattern(product: _Product, period: Period) -> re.Pattern[str]:
    """Match the name of an archive of the product in the period, strictly: the directories hold other files too.

    The ``recent`` directory of the 10-minute product holds two archives named for a date and no station
    (``HABP_10M_20230625_akt.zip``), the ``hourly/historical`` directory a tar of 1.1 GB, and each directory the
    description of the product (PDF); none of them is an archive of a station.
    """
    code = re.escape(product.code)
    if period is Period.HISTORICAL:
        return re.compile(rf"^HABP_{code}_(?P<id>\d{{5}})_(?P<first>\d{{6,8}})_(?P<last>\d{{6,8}})_hist\.zip$")
    return re.compile(rf"^HABP_{code}_(?P<id>\d{{5}})_{_SUFFIX[period]}\.zip$")


def _day(text: str, *, last: bool) -> dt.datetime:
    """Read a ``YYYYMMDD`` of a file name (or a ``YYYYMM`` of the monthly ones) as the first or last instant of it."""
    if len(text) == 6:
        year, month = int(text[:4]), int(text[4:])
        if last:
            month_end = dt.datetime(year + month // 12, month % 12 + 1, 1, tzinfo=dt.UTC)
            return month_end - dt.timedelta(microseconds=1)
        return dt.datetime(year, month, 1, tzinfo=dt.UTC)
    day = dt.datetime(int(text[:4]), int(text[4:6]), int(text[6:8]), tzinfo=dt.UTC)
    return day + dt.timedelta(days=1, microseconds=-1) if last else day


def list_archives(product: _Product, period: Period, settings: Settings) -> dict[str, list[_Archive]]:
    """List the archives of a product in a period, by the id of the station, in the order of their first day.

    A name that does not match the pattern of an archive is left out, and so is a name with a date that is none.
    """
    url = f"{_BASE_URL}/{product.directory}/{period.value}/"
    pattern = _pattern(product, period)
    archives: dict[str, list[_Archive]] = defaultdict(list)
    entries = list_remote_files_fsspec(url, settings, _LISTING_EXPIRY[period])
    for entry in entries:
        match = pattern.match(entry.rsplit("/", 1)[-1])
        if match is None:
            continue
        if period is Period.HISTORICAL:
            try:
                first, last = _day(match["first"], last=False), _day(match["last"], last=True)
            except ValueError:
                continue
            archives[match["id"]].append(_Archive(entry, first, last))
        else:
            archives[match["id"]].append(_Archive(entry, None, None))
    if entries and not archives:
        # a directory that lists files and no archive of a station (only the description of the product, while the
        # archives are being replaced) is no answer to keep for the hours its listing is
        for key in (url, url.rstrip("/")):
            forget_remote_listing(key, settings, _LISTING_EXPIRY[period])
    for station in archives.values():
        station.sort(key=lambda archive: (archive.first or dt.datetime.max.replace(tzinfo=dt.UTC), archive.url))
    return dict(archives)


def _load_stations(name: str, settings: Settings) -> pl.DataFrame:
    """Read a station list, a required file: any failure of it is an outage, and so is a page that holds no list."""
    file = download_file(
        url=f"{_BASE_URL}/meta/{name}",
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file.raise_if_exception()
    if isinstance(file.content, Exception):  # `raise_if_exception` has raised it: this tells the type checker so
        raise DownloadError(file.url, str(file.content)) from file.content
    stations = parse_stations(file.content.read())
    if stations.is_empty():
        # a 200 that holds no list (a page of an outage, a list that has changed) is no network without stations, and
        # is not kept for the 12 hours the list is
        drop_cached_file(
            file.url,
            settings.cache_dir,
            CacheExpiry.METAINDEX,
            settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        msg = f"the station list {name} holds no station"
        raise DownloadError(file.url, msg)
    return stations


def _with_the_stations_of_other_lists(
    stations: pl.DataFrame, ids: set[str], lists: dict[str, pl.DataFrame], settings: Settings
) -> pl.DataFrame:
    """Add the stations that have an archive and that the list of the product has no row for.

    The lists are not complete: the archives of a rain gauge that the list of the rain stations does not carry (23201
    and 56300 in 2026-12) belong to a station of the list of the automatic stations, which has it. The dates of that
    list are those of the automatic station, not of its rain gauge: no date is given.
    """
    missing = ids - set(stations["station_id"])
    if not missing:
        return stations
    if _AUTOMATIC not in lists:
        lists[_AUTOMATIC] = _load_stations(_AUTOMATIC, settings)
    return pl.concat(
        [
            stations,
            lists[_AUTOMATIC]
            .filter(pl.col("station_id").is_in(missing))
            .with_columns(
                pl.lit(None, dtype=pl.Datetime("us", "UTC")).alias("start_timestamp"),
                pl.lit(None, dtype=pl.Datetime("us", "UTC")).alias("end_timestamp"),
            ),
        ]
    )


def _utc_now() -> dt.datetime:
    """Give the time the periods of a window are taken against (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


def _widen(moment: dt.datetime | None, by: dt.timedelta) -> dt.datetime | None:
    """Move a bound of the window by the margin; one that would pass the calendar (year 9999) is no bound."""
    if moment is None:
        return None
    try:
        return moment + by
    except OverflowError:
        return None


class _Cut(NamedTuple):
    """The rows that are read of the archives, and the calendar years that hold them whole."""

    start: dt.datetime | None
    end: dt.datetime | None
    #: the first and last year, None where every row is read and there is nothing to ask
    years: tuple[int, int] | None


def _cuts(dataset: DatasetModel, start: dt.datetime | None, end: dt.datetime | None) -> list[_Cut]:
    """Give what to read for a window, from the least to the whole archives (GH-5027).

    The rows beside the window as far as the longest run of the dataset reaches, which say whether a run is long enough
    anywhere near the window: where one is, the reporting step it is judged at is needed, that of the calendar year of
    its first reading, so the whole years are read; and where they cannot tell it either, every row.
    """
    everything = _Cut(None, None, None)
    if start is None and end is None:
        return [everything]
    margin = longest_run(dataset) + _NEIGHBOURS.get(dataset.resolution.name, _NEIGHBOURS_DEFAULT)
    lower, upper = _widen(start, -margin), _widen(end, margin)
    # the years that the rows beside hold whole, none for a short window (the first is after the last then)
    held_first = 1 if lower is None else (_widen(lower, _EDGE) or lower).astimezone(dt.UTC).year + 1
    held_last = 9999 if upper is None else (_widen(upper, -_EDGE) or upper).astimezone(dt.UTC).year - 1
    beside = _Cut(lower, upper, (held_first, held_last))
    first_year = lower.astimezone(dt.UTC).year if lower else 1
    last_year = upper.astimezone(dt.UTC).year if upper else 9999
    years = _Cut(
        _widen(dt.datetime(first_year, 1, 1, tzinfo=dt.UTC), -_EDGE) if lower else None,
        _widen(dt.datetime(last_year, 12, 31, 23, 59, 59, tzinfo=dt.UTC), _EDGE) if upper else None,
        (first_year, last_year),
    )
    return [beside, years, everything]


def _judged_differently(
    rows: pl.DataFrame, dataset: DatasetModel, window: tuple[dt.datetime, dt.datetime], years: tuple[int, int]
) -> list[str]:
    """Name the parameters whose rows of a window `stuck` may judge otherwise than in the whole archives.

    The parameters are named as the source names them (`runs_read_alike`).
    """
    # of a stamp in two archives the core keeps the first row that has a value
    series = merge_duplicate_readings(rows, ["parameter", "timestamp"])
    # a stuck reading is no neighbour of a jump, so the runs a step beside the window count too; an end of the calendar
    # is as open a side as none
    start, end = window
    near = (
        max(start, dt.datetime.min.replace(tzinfo=dt.UTC) + _NEIGHBOURS_DEFAULT) - _NEIGHBOURS_DEFAULT,
        min(end, dt.datetime.max.replace(tzinfo=dt.UTC) - _NEIGHBOURS_DEFAULT) + _NEIGHBOURS_DEFAULT,
    )
    plan = plan_for("hungaromet/observation", dataset)
    return [
        name
        for (name,), readings in series.group_by("parameter", maintain_order=True)
        if not runs_read_alike(readings, plan, years=years, near=near)
    ]


def _claim_whole_archives(archives: list[tuple[Period, _Archive, bytes]]) -> None:
    """Hold the rows budget of the REST API for every row of the archives, before they are read again (GH-4997).

    Only this read is large, and only for some parameters, which the data tell: measured, a 10 minute record of 19
    years, 290 MB unpacked, about 500 MB over idle, where the first read holds under 100 MB and is not counted. The
    reservation is raised without waiting, so that two requests that raise cannot wait for each other.
    """
    unpacked = 0
    for _, _, content in archives:
        with contextlib.suppress(zipfile.BadZipFile), zipfile.ZipFile(BytesIO(content)) as archive:
            unpacked += sum(info.file_size for info in archive.infolist())
    if (rows := unpacked // 500) >= 100_000:
        claim_rows(rows)


class HungaroMetObservationValues(TimeseriesValues):
    """Values class for the HungaroMet observation network."""

    def __post_init__(self) -> None:
        """Start the listings, which a request reads once for every station it collects."""
        super().__post_init__()
        self._archives: dict[tuple[str, Period], dict[str, list[_Archive]]] = {}
        # when HungaroMet wrote each archive that `_download` returned (its `Last-Modified`), by URL
        self._written: dict[str, dt.datetime | None] = {}
        # the directories whose listing was dropped for a 404 in this walk, once each (GH-3892)
        self._dropped: set[tuple[str, Period]] = set()

    def _periods(self, dataset: DatasetModel) -> list[Period]:
        """Give the periods to read of a dataset, oldest first."""
        # a window that reaches no release (the future) has no periods, and nothing is read
        requested = cast("set[Period] | None", self._sr.request.periods)
        return sorted(dataset.periods if requested is None else set(dataset.periods) & requested)

    def _listing(self, product: _Product, period: Period) -> dict[str, list[_Archive]]:
        key = (product.directory, period)
        if key not in self._archives:
            self._archives[key] = list_archives(product, period, cast("Settings", self._sr.request.settings))
        return self._archives[key]

    def _archives_of(self, station_id: str, dataset: DatasetModel) -> list[tuple[Period, _Archive]]:
        """Give the archives of a station that reach into the window, the oldest period first."""
        product = _PRODUCTS[(dataset.resolution.name, dataset.name)]
        start, end = self._sr.start, self._sr.end
        archives: list[tuple[Period, _Archive]] = []
        for period in self._periods_of(station_id, product, dataset):
            listing = self._listing(product, period)
            if not listing:
                # the directory that was to hold the archives of every station came back empty or missing
                note_skipped_download(SkipCause.EMPTY_DIRECTORY)
            for archive in listing.get(station_id, []):
                # a historical archive holds the years its name says; the others hold what the release holds
                if archive.first and archive.last and start and end and (archive.last < start or archive.first > end):
                    continue
                archives.append((period, archive))
        return archives

    def _periods_of(self, station_id: str, product: _Product, dataset: DatasetModel) -> list[Period]:
        """Give the periods to read for a station: those of the window, and `recent` for a station that has closed.

        The `recent` archive of a station that closed stays as it was in its last year, and holds the days that never
        reached its last `historical` archive (a rain gauge 2021-07-01 to 2021-09-30 after a `historical` one to
        2021-06-30, 44625 on 2025-01-07 to 09 after one to 2024-10-17). A window that the derived periods leave at
        `historical` reads it where the station's last `historical` archive ends before the window does.
        """
        periods = self._periods(dataset)
        request = self._sr.request
        if (
            Period.HISTORICAL in periods
            and Period.RECENT not in periods
            and Period.RECENT in dataset.periods
            and not request._periods_narrowed  # noqa: SLF001
            and self._sr.end
        ):
            historical = self._listing(product, Period.HISTORICAL).get(station_id, [])
            last = max((archive.last for archive in historical if archive.last), default=None)
            if last is not None and last < self._sr.end:
                periods = sorted({*periods, Period.RECENT})
        return periods

    def _download(self, archive: _Archive, period: Period, settings: Settings) -> bytes | None:
        file = download_file(
            url=archive.url,
            cache_dir=settings.cache_dir,
            ttl=_ARCHIVE_EXPIRY[period],
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # an archive that was listed and is gone is a release that moved on (the `now` archive of a station is rewritten
        # every 10 minutes, the historical ones once a year), which is routine; any other failure is an outage, which
        # swallowed would read as a station without values
        if file.status != 404:
            file.raise_if_exception()
        if isinstance(file.content, Exception):
            # say so, and drop the listing that named it: the historical archives carry their last day in the name and
            # are renamed every year, and the listing is kept for 12 hours, in which the next request would ask for
            # the same name (GH-3892)
            note_skipped_download(SkipCause.WITHDRAWN)
            directory = archive.url.rsplit("/", 1)[0]
            if (directory, period) not in self._dropped:
                self._dropped.add((directory, period))
                for key in (f"{directory}/", directory):
                    forget_remote_listing(key, settings, _LISTING_EXPIRY[period])
                # and the one this walk holds, so that its next station lists the directory afresh
                self._archives.pop((archive.url.split("/")[-3], period), None)
            log.warning(f"The archive {archive.url} that the listing names is not on the server (404): it is left out")
            return None
        self._written[archive.url] = file.last_modified
        return file.content.read()

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the archives of the station, which `_download` downloads (GH-3454)."""
        urls: list[str] = []
        ttls: dict[str, CacheExpiry] = {}
        for dataset in datasets:
            for period, archive in self._archives_of(station_id, dataset):
                urls.append(archive.url)
                ttls[archive.url] = _ARCHIVE_EXPIRY[period]
        return FilesAhead(urls=urls, ttl=CacheExpiry.FIVE_MINUTES, ttls=ttls)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, DatasetModel):
            dataset = parameter_or_dataset
            read = grouped_read()
            columns = [
                parameter.name_original
                for parameter in dataset.parameters
                if read is None or parameter.name_original in read
            ]
        else:
            dataset = parameter_or_dataset.dataset
            columns = [parameter_or_dataset.name_original]
        settings = cast("Settings", self._sr.request.settings)
        start, end = self._sr.start, self._sr.end
        window = (start or dt.datetime.min.replace(tzinfo=dt.UTC), end or dt.datetime.max.replace(tzinfo=dt.UTC))
        first, *wider = _cuts(dataset, start, end)
        # the oldest period first: the core keeps the first of the rows of one stamp that has a value, which is the
        # historical archive's, the one with the final checks. Each is parsed before the next is downloaded, so that one
        # that cannot be read is dropped from the cache though a later download fails
        archives = []
        frames = []
        for period, archive in self._archives_of(station_id, dataset):
            content = self._download(archive, period, settings)
            if content is None:
                continue
            read, readable = self._parse([(period, archive, content)], dataset, columns, first)
            frames.extend(read)
            archives.extend(readable)
        rows = pl.concat(frames) if frames else pl.DataFrame()
        years = first.years
        for cut in wider:
            if rows.is_empty() or years is None:
                break
            columns = _judged_differently(rows, dataset, window, years)
            if not columns:
                break
            if cut.start is None and cut.end is None:
                _claim_whole_archives(archives)
            # read again for these alone, the others are settled
            rows = rows.filter(~pl.col("parameter").is_in(columns))
            frames, archives = self._parse(archives, dataset, columns, cut)
            rows = pl.concat([rows, *frames])
            years = cut.years
        if rows.is_empty():
            return rows
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        return self._note_files_with_rows(rows, dataset)

    def _parse(
        self,
        archives: list[tuple[Period, _Archive, bytes]],
        dataset: DatasetModel,
        columns: list[str],
        cut: _Cut,
    ) -> tuple[list[pl.DataFrame], list[tuple[Period, _Archive, bytes]]]:
        """Parse the rows of a cut out of the archives, and give them with the archives that could be read."""
        settings = cast("Settings", self._sr.request.settings)
        # the snow depth of the rain stations has codes for "no depth" beside the depth
        codes = [parameter.name_original for parameter in dataset.parameters if parameter.name == "snow_depth"]
        frames = []
        readable = []
        for period, archive, content in archives:
            try:
                df = parse_values(
                    content,
                    columns,
                    resolution=dataset.resolution.name,
                    start=cut.start,
                    end=cut.end,
                    snow_depth_codes=codes,
                )
            except UnreadableArchiveError as error:
                # an error page that was answered with a 200 or a file that has changed is no station without values
                empty_or_page = not content.strip() or content.lstrip()[:1] == b"<"
                note_skipped_download(SkipCause.MAINTENANCE if empty_or_page else SkipCause.UNPARSEABLE)
                # not kept for the week a historical archive is: the next request asks the server again
                drop_cached_file(
                    archive.url,
                    settings.cache_dir,
                    _ARCHIVE_EXPIRY[period],
                    settings.fsspec_client_kwargs,
                    cache_disable=settings.cache_disable,
                    use_certifi=settings.use_certifi,
                )
                log.warning(f"The archive {archive.url} is left out: {error}")
                continue
            readable.append((period, archive, content))
            if not df.is_empty():
                frames.append(
                    df.with_columns(
                        pl.lit(self._written.get(archive.url), dtype=pl.Datetime("us", "UTC")).alias(UPDATED)
                    )
                )
        return frames, readable


@dataclass(kw_only=True)
class HungaroMetObservationRequest(TimeseriesRequest):
    """Request class for the HungaroMet observation network."""

    metadata = HungaroMetObservationMetadata
    _values = HungaroMetObservationValues
    _selects_by_period = True

    def _recent_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:  # noqa: ARG002
        """Give how far back the `recent` release reaches: this year to yesterday (last year too until March)."""
        return _RECENT_SPAN

    def _now_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:  # noqa: ARG002
        """Give how far back the `now` release reaches: from the start of yesterday."""
        return _NOW_SPAN

    def _get_periods(self) -> set[Period] | None:
        """Get the periods that hold the window: `historical` up to the end of last year, `recent` from 1 January.

        The recent release begins on 1 January of the year and ends with yesterday, and until the end of March it is
        read for the previous year as well, as the historical one of a year is written some time into the next. The
        `now` release begins at the start of yesterday. A window in the future reaches none.
        """
        if not self.start or not self.end:
            return None
        start, end = cast("dt.datetime", self.start), cast("dt.datetime", self.end)
        now = _utc_now()
        this_year = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        recent_from = (
            this_year.replace(year=this_year.year - 1) if now.month <= _RECENT_GRACE_UNTIL_MONTH else this_year
        )
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        now_from = today - dt.timedelta(days=1)
        if start > now:
            # a window in the future reaches no release: nothing is read
            return set()
        periods = set()
        if start < this_year:
            periods.add(Period.HISTORICAL)
        # `recent` ends with yesterday: a window that begins today is in `now` alone, for the datasets that have one
        # (the whole-year archive of every station is not downloaded for no row; a dataset without a `now` falls back to
        # `recent` in the core, which has what there is)
        if end >= recent_from and start < today:
            periods.add(Period.RECENT)
        if end >= now_from:
            periods.add(Period.NOW)
        return periods

    @staticmethod
    def _parse_station_id(series: pl.Series) -> pl.Series:
        return series.cast(pl.String).str.pad_start(5, "0")

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        requested = cast("set[Period]", self.periods)
        lists: dict[str, pl.DataFrame] = {}
        frames = []
        gaps: dict[str, ListingGap] = {}
        self._gaps_of_lookup = gaps
        for dataset, _ in group_parameters_by_dataset(
            parameter for parameter in self.parameters if isinstance(parameter, ParameterModel)
        ):
            product = _PRODUCTS[(dataset.resolution.name, dataset.name)]
            periods = sorted(set(dataset.periods) & requested) if requested is not None else sorted(dataset.periods)
            if not periods:
                if self._periods_narrowed:
                    # the periods were asked for by name and the dataset has none of them: it has no station here
                    continue
                # a dataset with no release in the periods derived for the window (`daily` has no `now`, a window in
                # the future has none) still has its stations, listed in its newest release; the values read nothing
                periods = [max(dataset.periods)]
            if product.stations not in lists:
                lists[product.stations] = _load_stations(product.stations, settings)
            ids: set[str] = set()
            empty: list[Period] = []
            for period in periods:
                listed = set(list_archives(product, period, settings))
                ids |= listed
                if not listed:
                    empty.append(period)
            if not ids:
                # a directory that lists no archive of a station at all is the repository having changed, not a
                # network without stations (the directories hold hundreds)
                url = f"{_BASE_URL}/{product.directory}/"
                raise DownloadError(
                    url,
                    f"no archive HABP_{product.code}_<station>_... is listed in "
                    f"{', '.join(period.value for period in periods)}",
                )
            for period in empty:
                # the stations that only that directory lists (a closed one in `historical`) are not in the answer,
                # and one asked for by its id is not an unknown station but one the lookup may have missed
                gaps[f"{product.directory}/{period.value}/"] = ListingGap(_EMPTY_LISTING)
                warn_response(
                    log,
                    FILE_SKIPPED,
                    f"The listing of the directory `{product.directory}/{period.value}/` came back empty or missing, "
                    f"so the {period.value} stations of {dataset.resolution.name}/{dataset.name} were not looked up, "
                    "and a station that only that release lists is not in the answer, which may be partial. "
                    "Try again later.",
                )
            stations = _with_the_stations_of_other_lists(lists[product.stations], ids, lists, settings)
            frames.append(
                stations.filter(pl.col("station_id").is_in(ids)).with_columns(
                    # the lists give the day a station opened, often decades before the first archive begins
                    # (a monthly value is stamped on the first day of the month, which a start in it would be after)
                    pl.col("start_timestamp").clip(lower_bound=_FIRST_ARCHIVE_DAY).dt.truncate("1mo")
                    if dataset.resolution.name == "monthly"
                    else pl.col("start_timestamp").clip(lower_bound=_FIRST_ARCHIVE_DAY),
                    pl.lit(dataset.resolution.name, dtype=pl.String).alias("resolution"),
                    pl.lit(dataset.name, dtype=pl.String).alias("dataset"),
                )
            )
        return pl.concat(frames).lazy() if frames else pl.LazyFrame()
