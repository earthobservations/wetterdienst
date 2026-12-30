# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""SMHI (Sweden) observation data provider."""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.metadata import DatasetModel, ParameterModel, group_parameters_by_dataset
from wetterdienst.model.quality_flags import SPEED_BESIDE, Sentinel, calm, join_quality_flags, null_sentinels
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.smhi.observation.metadata import SmhiObservationMetadata
from wetterdienst.provider.smhi.observation.parser import parse_smhi_csv
from wetterdienst.util.network import (
    as_outage,
    download_file,
    download_files,
    drop_unreadable_download,
    skip_cause_of_failure,
)
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Iterable, Sequence

    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

_BASE_URL = "https://opendata-download-metobs.smhi.se/api/version/1.0"

# SMHI splits history into two periods that overlap by design: "corrected-archive" is
# quality-controlled data up to ~3 months ago, "latest-months" covers the last ~4 months
# (still under QC), so the two share roughly a month. Both are fetched and merged --
# de-duplicating the overlap (see _collect_parameter) -- so a request spanning the boundary
# gets complete coverage without needing to guess which period a given date range falls into.
# Minute-resolution data is different: SMHI only exposes a short rolling window for it
# (no historical archive at all), via "latest-day" instead.
_PERIODS_BY_RESOLUTION = {
    Resolution.MINUTE_1: ("latest-day",),
    Resolution.MINUTE_15: ("corrected-archive", "latest-months"),
    Resolution.HOURLY: ("corrected-archive", "latest-months"),
    Resolution.DAILY: ("corrected-archive", "latest-months"),
    Resolution.MONTHLY: ("corrected-archive", "latest-months"),
}

# SMHI writes a wind direction of 0 for a calm wind and north as 360. The hourly direction (parameter 3, a 10 minute
# mean) of stations 188790, 97400 and 71420 from 1985 (read 2026-10-12) reads 0 in 4879, 10,495 and 19,717 hours, of
# which 4864, 9869 and 19,713 have a wind speed of 0 (parameter 4) and the rest 1 to 3 m/s (2008 to 2013 at 97400, 1989
# at the others), falling with the speed (443, 138 and 10 hours at 1, 2 and 3 m/s at 97400) where a bearing would stay
# flat; 464, 4818 and 1358 hours read 360. The 1 minute direction (parameter 48) is a mean of the minute and exactly
# 0.000000 in the 49, 327, 46 and 233 minutes of 188790, 159880, 71420 and 92410 whose speed (parameter 47) is 0.000000,
# and in no other. SMHI documents neither. The 0 beside a speed of 0 is a calm, and null (GH-2794); the 0 beside a wind
# that blows stays, as in every provider (`calm`, GH-3222), where it was null too. The speed is read with the
# direction, whether or not it was asked for.
_WIND_SPEED_OF_DIRECTION = {"3": "4", "48": "47"}

# The total cloud cover (parameter 16, percent) is the oktas 0 to 8 written as 0, 13, 25, 38, 50, 63, 75, 88 and
# 100, and 113 for the 9 of an obscured sky: "Kod 9 används vid till exempel dimma och högt snödrev då molnen inte
# kan observeras" and "Kod 9 sätts till då 112,5%" (https://www.smhi.se/kunskapsbanken/meteorologi/moln/hur-mats-molnighet).
# The open data documentation does not describe it, but station 182910 reads 113 in 427 of 3,140 hours of
# `latest-months` and 140460 in 20 of 3,127 (read 2026-10-18), all with the quality `G`. It is no amount of cloud, so
# it is null (GH-3122).
_CLOUD_COVER_SKY_OBSCURED = Sentinel("113")
_CLOUD_COVER_PARAMETER = "16"

# The cloud amount of a layer (parameters 29, 31, 33 and 35, "momentanvärde, 1 gång/tim", a code) is the oktas 0 to
# 8. The code list of the parameter (parameter/29/codes.json) goes on with 9 "Molnmängden kan ej observeras på grund
# av dimma eller högt och tätt snödrev, eller andra meteorologiska fenomen", 10 "Himlen delvis skymd", 11 to 13 words
# for an amount ("Spridda moln", "Brutet molntäcke", "Enstaka moln"), 14 "Reserverad" and 15 "Molnmängden är inte
# observerbar ... eller observationen är inte utförd": none is a number of oktas. -1 is in no list: station 188790
# writes it in 1,223 hours from June to December 2019, each with the quality `Y` and a height of 0 (read 2026-12-30).
_CLOUD_COVER_NO_AMOUNT = Sentinel("-1", "9", "10", "11", "12", "13", "14", "15")
_CLOUD_COVER_LAYER_PARAMETERS = ("29", "31", "33", "35")
# The height of a layer's base (parameters 28, 30, 32 and 34, meter) is 0 where none is given: station 188790 writes 0
# beside the -1 above, and beside 3 to 8 oktas of the second to fourth layer (`latest-months`: 63, 50 and 16 hours),
# which lie above the lowest and cannot stand on the ground (read 2026-12-30). SMHI does not document it.
_CLOUD_NO_HEIGHT = Sentinel("0")
_CLOUD_HEIGHT_LAYER_PARAMETERS = ("28", "30", "32", "34")


#: the expiry the series are downloaded with: the data is rolling, so it is short
_SERIES_TTL = CacheExpiry.FIVE_MINUTES
#: the expiry of the `corrected-archive`, the quality-controlled series up to a few months ago: final by name, so a
#: week (GH-3929); `latest-months` is still under quality control and stays at `_SERIES_TTL`
_CORRECTED_ARCHIVE_TTL = CacheExpiry.ONE_WEEK


def _series_ttl(period: str) -> CacheExpiry:
    """Give the expiry the series of one period is downloaded with."""
    return _CORRECTED_ARCHIVE_TTL if period == "corrected-archive" else _SERIES_TTL


def _series_names(name_original: str) -> tuple[str, ...]:
    """Give the SMHI parameters whose series are read for one: the parameter, and the speed beside a direction."""
    speed = _WIND_SPEED_OF_DIRECTION.get(name_original)
    return (name_original,) if speed is None else (name_original, speed)


def _series_urls(station_id: str, name_original: str, resolution: Resolution) -> dict[str, str]:
    """Give the URL of the series of one parameter of a station for each period of the resolution.

    The one place they are put together: `SmhiObservationValues._read_series` downloads them and
    `SmhiObservationValues._files_ahead` names them for the fetch-ahead (GH-3507).
    """
    return {
        period: f"{_BASE_URL}/parameter/{name_original}/station/{station_id}/period/{period}/data.csv"
        for period in _PERIODS_BY_RESOLUTION[resolution]
    }


def _fetch(url: str, settings: Settings, ttl: CacheExpiry = _SERIES_TTL) -> bytes | Exception:
    """Download an SMHI resource (CSV data or the station-list JSON), returning bytes or the error.

    Callers decide how to treat failures -- e.g. _collect_parameter suppresses a 404 (station
    doesn't report the parameter) as routine -- and set the cache TTL (short for rolling value
    data, long for the station registry).
    """
    file: File = download_file(
        url=url,
        cache_dir=settings.cache_dir,
        ttl=ttl,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    if isinstance(file.content, Exception):
        return file.content
    return file.content.read()


class SmhiObservationValues(TimeseriesValues):
    """Values class for SMHI observation data."""

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the series files of the station, which `_read_series` downloads (GH-3507).

        One file for each period of the resolution and each requested parameter, and for a wind direction the file of
        the speed beside it, which is read whether or not it was asked for. A station without the file of a direction
        has its speed fetched for nothing, as the collection does not go on to it.
        """
        request = cast("SmhiObservationRequest", self._sr.request)
        urls: dict[str, None] = {}
        ttls: dict[str, CacheExpiry] = {}
        for dataset, parameters in group_parameters_by_dataset(
            cast("Iterable[ParameterModel]", self._sr.request.parameters)
        ):
            if dataset not in datasets:
                continue
            for parameter in parameters:
                # the speed beside a direction is read only where the direction has a series
                if not request._lists(parameter.name_original, station_id):  # noqa: SLF001
                    continue
                for name in _series_names(parameter.name_original):
                    if not request._lists(name, station_id):  # noqa: SLF001
                        continue
                    for period, url in _series_urls(station_id, name, dataset.resolution.value).items():
                        urls[url] = None
                        ttls[url] = _series_ttl(period)
        return FilesAhead(urls=list(urls), ttl=_SERIES_TTL, ttls=ttls)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, DatasetModel):
            parameters = parameter_or_dataset.parameters
        elif isinstance(parameter_or_dataset, ParameterModel):
            parameters = [parameter_or_dataset]
        else:
            return pl.DataFrame()

        settings = cast("Settings", self._sr.request.settings)
        data = []
        for parameter in parameters:
            df = self._collect_parameter(station_id, parameter, settings)
            if not df.is_empty():
                data.append(df)
        if not data:
            return pl.DataFrame()
        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        return pl.concat(data)

    def _collect_parameter(self, station_id: str, parameter: ParameterModel, settings: Settings) -> pl.DataFrame:
        resolution = parameter.dataset.resolution.value
        request = cast("SmhiObservationRequest", self._sr.request)
        if not request._lists(parameter.name_original, station_id):  # noqa: SLF001
            return pl.DataFrame()
        df = self._read_series(station_id, parameter.name_original, resolution, settings)
        if df.is_empty():
            return pl.DataFrame()
        # the 0 of a calm wind and the 113 of a cloud cover are mapped before the value is read as a number, and
        # stay as a `raw:` token
        sentinels: tuple[Sentinel, ...] = ()
        _, *beside = _series_names(parameter.name_original)
        if beside:
            (speed,) = beside
            # the speed of the same reading, which a station without it leaves null: a 0 beside it is no calm
            speeds = (
                self._read_series(station_id, speed, resolution, settings)
                if request._lists(speed, station_id)  # noqa: SLF001
                else pl.DataFrame()
            )
            # where the speed has no file its downloads gave back what the direction took to read, which is worked on
            # now (`util.row_claim`)
            start_reading()
            if speeds.is_empty():
                df = df.with_columns(pl.lit(None, dtype=pl.String).alias(SPEED_BESIDE))
            else:
                speeds = speeds.select("timestamp", pl.col("value").alias(SPEED_BESIDE))
                df = df.join(speeds, on="timestamp", how="left", maintain_order="left")
            sentinels = (calm(pl.col(SPEED_BESIDE)),)
        if parameter.name_original == _CLOUD_COVER_PARAMETER:
            sentinels = (_CLOUD_COVER_SKY_OBSCURED,)
        elif parameter.name_original in _CLOUD_COVER_LAYER_PARAMETERS:
            sentinels = (_CLOUD_COVER_NO_AMOUNT,)
        elif parameter.name_original in _CLOUD_HEIGHT_LAYER_PARAMETERS:
            sentinels = (_CLOUD_NO_HEIGHT,)
        value, raw = null_sentinels(pl.col("value"), *sentinels)
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`), and so is the reading of
        # the text that is left of `value` as a number
        return df.select(
            pl.lit(parameter.name_original, dtype=pl.String).alias("parameter"),
            pl.col("timestamp"),
            value.alias("value"),
            join_quality_flags(pl.col("quality_flags"), raw=raw),
        )

    @staticmethod
    def _read_series(station_id: str, name_original: str, resolution: Resolution, settings: Settings) -> pl.DataFrame:
        """Read the series of one parameter of a station, of every period, one row per timestamp as SMHI writes it."""
        frames = []
        for period, url in _series_urls(station_id, name_original, resolution).items():
            payload = _fetch(url, settings, _series_ttl(period))
            if isinstance(payload, Exception):
                # a 404 (FileNotFoundError) just means this station doesn't report this
                # parameter -- routine, since not every SMHI station measures everything. A failed
                # connection is raised (GH-2640): every later request would fail the same way, and
                # an outage must not read as a station without data. Nor must a timeout, a dropped
                # connection, a body cut short or a 5xx, which are raised as the `DownloadError`
                # they are (GH-2965). Any other failure is an unexpected answer worth surfacing
                # rather than silently dropping the data.
                failure = as_outage(payload, url)
                if isinstance(failure, (NoInternetError, DownloadError)):
                    raise failure
                if not isinstance(payload, FileNotFoundError):
                    note_skipped_download(skip_cause_of_failure(payload))
                    log.warning(
                        f"Failed to fetch SMHI parameter {name_original} for station {station_id}: {payload}",
                    )
                continue
            start_reading()
            try:
                df = parse_smhi_csv(payload.decode("utf-8-sig"))
            except Exception as exc:  # noqa: BLE001
                # a single malformed CSV block shouldn't abort the whole (multi-station,
                # multi-parameter) query -- skip it and keep going.
                note_skipped_download(SkipCause.UNPARSEABLE)
                # the copy stays in the cache for as long as the data are kept, and is read the same way (GH-4957)
                drop_unreadable_download(exc)
                log.warning(
                    f"Failed to parse SMHI CSV for parameter {name_original} "
                    f"station {station_id} period {period}: {exc}",
                )
                continue
            if not df.is_empty():
                frames.append(df)
        if not frames:
            return pl.DataFrame()

        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        df = pl.concat(frames)
        if resolution == Resolution.DAILY:
            # A daily value is stamped at 00:00 UTC of the day it names. Snow depth is the one daily file with a
            # 'Tid (UTC)' column, '06:00:00' for "momentanvärde, 1 gång/dygn, kl 06" (an instantaneous value once a
            # day at 06), and so came at 06:00 UTC besides the others at 00:00, which a request for that one day
            # dropped (GH-2683). The reading of 06:00 UTC on a date belongs to that date.
            df = df.with_columns(pl.col("timestamp").dt.truncate("1d"))
        # when periods overlap by design (corrected-archive/latest-months), keep one row per
        # timestamp. corrected-archive is the finalized quality-controlled version and is
        # fetched (and appended) first, so keep="first" prefers it over the still-under-QC
        # latest-months value; maintain_order=True makes that deterministic.
        return df.unique(subset="timestamp", keep="first", maintain_order=True)


@dataclass(kw_only=True)
class SmhiObservationRequest(TimeseriesRequest):
    """Request class for SMHI observation data."""

    metadata = SmhiObservationMetadata
    _values = SmhiObservationValues

    #: the stations of the station list of each SMHI parameter `_all` has read
    _station_lists: dict[str, frozenset[str]] = field(default_factory=dict, init=False, repr=False, compare=False)

    def _lists(self, name_original: str, station_id: str) -> bool:
        """Whether a series of the parameter is to be asked for at the station (GH-4783).

        Not where the parameter's station list does not have the station, which has no file of it then. The list's
        `from` and `to` of a station are not looked at, nor the periods: the list is kept for hours (`METAINDEX`) and
        lags the files, so a station it has is asked for every period, whatever the window. A station that SMHI adds to
        a parameter is asked for it once the list is read anew. A list that was not read (the speed of a direction
        asked for alone) or that names no station rules nothing out.
        """
        listed = self._station_lists.get(name_original)
        return listed is None or station_id in listed

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],  # noqa: ARG002
        now: dt.datetime,
    ) -> int:
        """Estimate what the whole records of the parameters hold, read and kept together (GH-4997).

        Measured, peak over idle, 60 hourly years: about 330 MB for one parameter and 1.6 GB for nine; the daily
        records of 120 years about 110 MB for the dataset. The parameters of GH-4783 and the 15 minute records have
        not been measured and are counted the same way.
        """
        rows = 0.0
        for read in reads:
            resolution = read.parameters[0].dataset.resolution.value
            per_year = {Resolution.MINUTE_15: 35040, Resolution.HOURLY: 8760, Resolution.DAILY: 365}.get(resolution, 0)
            # the 15 minute records begin in 1995, the others reach further back
            at_most = 32 if resolution == Resolution.MINUTE_15 else 60
            # a direction reads the series of its speed as well, and the 12 hour extremes are two rows a day, 1/12 of
            # an hourly series
            series = sum(
                1 / 12 if parameter.name.endswith("_last_12h") else len(_series_names(parameter.name_original))
                for parameter in read.parameters
            )
            rows += read.years(now, at_most=at_most) * per_year * (0.3 * min(series, 1) + 0.3 * series)
        return round(rows)

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        # SMHI publishes the station list per parameter (parameter/<id>.json), and station
        # coverage differs by parameter (not every station reporting e.g. snow depth also
        # reports temperature). Fetch each requested parameter's own station list and union
        # them per (resolution, dataset), rather than using a single reference parameter that
        # would omit stations measuring the requested parameter but not the reference. The
        # registry is metadata, so it's cached at the long METAINDEX TTL. The per-parameter
        # station lists are independent, so fetch them concurrently.
        parameters = [parameter for parameter in self.parameters if isinstance(parameter, ParameterModel)]
        if not parameters:
            return pl.LazyFrame()
        files = download_files(
            urls=[f"{_BASE_URL}/parameter/{parameter.name_original}.json" for parameter in parameters],
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # each parameter's station list is required, so any failure of one -- a 404 included -- is an
        # outage, which swallowed would read as a parameter without stations, and the rest would
        # answer as a catalogue that is partial (GH-2599). A failed connection (NoInternetError) is
        # raised as well (GH-2640)
        for file in files:
            file.raise_if_exception()
        frames_by_group: defaultdict[tuple[str, str], list[pl.DataFrame]] = defaultdict(list)
        for parameter, file in zip(parameters, files, strict=True):
            if isinstance(file.content, Exception):
                # narrows the type; `raise_if_exception` has raised for any failed download
                msg = str(file.content) or type(file.content).__name__
                raise DownloadError(file.url, msg) from file.content
            stations = json.loads(file.content.read().decode("utf-8-sig")).get("station", [])
            if not stations:
                self._station_lists.pop(parameter.name_original, None)
                continue
            self._station_lists[parameter.name_original] = frozenset(str(station["id"]) for station in stations)
            df = pl.DataFrame(stations).select(
                pl.lit(parameter.dataset.resolution.name, dtype=pl.String).alias("resolution"),
                pl.lit(parameter.dataset.name, dtype=pl.String).alias("dataset"),
                pl.col("id").alias("station_id"),
                pl.from_epoch("from", time_unit="ms").alias("start_timestamp"),
                pl.from_epoch("to", time_unit="ms").alias("end_timestamp"),
                pl.col("latitude"),
                pl.col("longitude"),
                pl.col("height").alias("elevation"),
                pl.col("name"),
            )
            frames_by_group[(parameter.dataset.resolution.name, parameter.dataset.name)].append(df)
        # collapse the per-parameter station lists to one row per station within each group,
        # spanning the full reporting range (earliest start, latest end) across the requested
        # parameters at that station.
        data = [
            # the lists of two parameters may type a column differently (a whole-number height as integer), which
            # the core makes the declared type of once
            pl.concat(frames, how="vertical_relaxed")
            .group_by("station_id", maintain_order=True)
            .agg(
                pl.col("resolution").first(),
                pl.col("dataset").first(),
                pl.col("start_timestamp").min(),
                pl.col("end_timestamp").max(),
                pl.col("latitude").first(),
                pl.col("longitude").first(),
                pl.col("elevation").first(),
                pl.col("name").first(),
            )
            for frames in frames_by_group.values()
        ]
        if not data:
            return pl.LazyFrame()
        return pl.concat(data, how="vertical_relaxed").lazy()
