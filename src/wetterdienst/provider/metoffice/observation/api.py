# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Met Office (UK) observation provider -- MIDAS Open on CEDA.

Data is the Met Office MIDAS Open archive (UK Open Government Licence) on CEDA. See ``metadata.py``
for the archive/licensing background and ``download.py``/``fileindex.py`` for the auth and
file-layout details.

Provider-specific handling, each established by live testing against the real archive:

- **Daily temperature: one window, the 24 hours ending 09Z.** The file holds the extremes of 12 and 24 hour
  windows (``ob_hour_count``): a station reports the 24 hour window ending 09:00 (09-09Z, ``DLY3208``, ``SYNOP``) or
  its two halves, 21-09Z ending 09:00 and 09-21Z ending 21:00 (``NCM``, ``AWSDLY``), and a few both. Every day is the
  09-09Z window ending on the stamped day, at every station (GH-3137): the 24 hour row, or at a 12 hour station the
  extreme of the 21-09Z row ending 09Z on D and the 09-21Z row ending 21Z on D-1 (a year's first day reads the
  previous year's file for it). A day with both kinds of row is the 24 hour row; a day with only one half is left out
  and told (``other-window-left-out``), never an answer of "no values"; 1 January of the latest release's year, whose
  21-09Z half (or, at a 24 hour station, whole 24 hour row) only the next release brings, is told as a window that
  has not closed (``window-not-closed``, GH-4727, GH-4741).
  The exception, decided by the maintainer on GH-3137, is ``min_grss_temp``, which no 09-21Z row carries: at a 12 hour
  station the 21-09Z row ending 09Z on D stands for the 09-09Z window of D (``_NIGHT_ONLY_COLUMNS``), and on a mixed
  day the 24 hour row wins. See ``parser.climatological_days``.
  Where a day has two reports of a window (``NCM`` beside ``AWSDLY``) they collapse to the ``max`` or ``min``.
- **Multi-period accumulations.** Daily rain gauges read every N days post an N-day accumulated total
  on the read date with ``ob_day_cnt=N``, and the hourly rain and radiation files hold 12 and 24 hour
  totals beside the hourly readings (``ob_hour_count``); only the rows with a count of 1 are kept (see
  ``_DATASET_CONFIG``).
- **Units.** Verified against real values / the Met Office GL-table docs -- wind in knots,
  temperatures °C, pressure hPa, precipitation mm, radiation kJ/m². ``visibility`` is native
  decametres and is scaled to metres via ``_SCALE``.
- **Quality.** The ``*_q`` column is MIDAS's raw ``MESQL`` five-digit compound QC flag (each digit a
  separate aspect; see https://dap.ceda.ac.uk/badc/ukmo-midas/metadata/doc/QC_J_flags.html), *not* a
  linear quality level. It is passed through unchanged into ``quality_flags``, as the string the file
  writes -- do not treat a larger value as "worse".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.metoffice.observation.download import (
    get_ceda_token,
    raise_if_ceda_rejected,
    require_ceda_credentials,
)
from wetterdienst.provider.metoffice.observation.fileindex import download_url, latest_release_version
from wetterdienst.provider.metoffice.observation.metadata import MetOfficeObservationMetadata
from wetterdienst.provider.metoffice.observation.parser import (
    climatological_days,
    has_table,
    parse_station_metadata,
    parse_values,
    parse_window_rows,
    split_days_a_release_completes,
)
from wetterdienst.settings import Settings
from wetterdienst.util.network import (
    _without_url_secrets,
    download_file,
    drop_unreadable_download,
    naming_unreadable_download,
)
from wetterdienst.util.response_warnings import note_left_out, note_open_window

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

log = logging.getLogger(__name__)

# per MIDAS dataset slug: the timestamp column and the column that counts the periods of a reading
# (``ob_day_cnt`` of daily rain, ``ob_hour_count`` of the hourly rain, radiation and mean wind datasets), of which only
# a count of 1 is kept -- see parser.parse_values. ``granularity`` is derived from the resolution in _collect_year.
# The timestamp columns were read off the real file headers during scoping; the uk-daily-rain-obs ob_day_cnt=1 filter
# is confirmed live. The hourly files of 2023 (three stations each) hold, besides the 1 hour readings, 12 hour rain
# totals ending 09:00 and 21:00 (719 of 9,299 rows at Tyndrum) and 24 hour radiation totals (364 of 9,084 at
# Kinloss), which `max` per hour kept in place of the hour's own reading (GH-3137). The daily temperature is no count
# of 1: its rows are 12 and 24 hour windows, built into the 24 hours ending 09Z by `parser.climatological_days`
# (``climatological_day``)
_DATASET_CONFIG: dict[str, dict] = {
    "uk-daily-rain-obs": {"time_column": "ob_date", "period_count_column": "ob_day_cnt"},
    "uk-daily-temperature-obs": {
        "time_column": "ob_end_time",
        "period_count_column": None,
        "climatological_day": True,
    },
    "uk-daily-weather-obs": {"time_column": "ob_end_time", "period_count_column": None},
    "uk-hourly-rain-obs": {"time_column": "ob_end_time", "period_count_column": "ob_hour_count"},
    "uk-hourly-weather-obs": {"time_column": "ob_time", "period_count_column": None},
    "uk-mean-wind-obs": {"time_column": "ob_end_time", "period_count_column": "ob_hour_count"},
    "uk-radiation-obs": {"time_column": "ob_end_time", "period_count_column": "ob_hour_count"},
    "uk-soil-temperature-obs": {"time_column": "ob_time", "period_count_column": None},
}

# raw MIDAS columns of the daily temperature whose extreme is a ``min`` rather than a ``max`` (see
# parser.climatological_days)
_MIN_COLUMNS = frozenset({"min_air_temp", "min_grss_temp"})

# the daily temperature columns that no 09-21Z row carries: over the 96 station-years of GH-3137 (2015 and 2025, 1995
# at six stations) `min_grss_temp` has a value in 24,200 12 hour rows ending 09:00 and 4,394 24 hour rows, in none
# ending 21:00, where `max_air_temp` and `min_air_temp` have one in 25,097 and 25,091 of them. Their 12 hour day is the
# 21-09Z row alone: the maintainer decided on GH-3137 that this row stands for the 09-09Z window of the day (requiring
# both halves would leave the grass minimum out at every 12 hour station)
_NIGHT_ONLY_COLUMNS = frozenset({"min_grss_temp"})

# the reason `other-window-left-out` gives for a day the daily temperature has only one 12 hour half of: the source has
# no value of the window (`source_holds=False`), unlike Frost's dates that only the other series has
_LEFT_OUT_BECAUSE = (
    "these days have only one of the two 12 hour windows (21-09Z ending 09:00 on the day, 09-21Z ending 21:00 on the "
    "day before) and no 24 hour row ending 09:00, and this parameter is the 24 hours ending 09Z on the day, which "
    "needs both"
)


# what completes the 1 January that has only the 09-21Z row ending 21:00 on 31 December, or no row (a 24 hour station,
# the grass minimum's `NA` evening) (`window-not-closed`, GH-4727, GH-4741): a MIDAS Open release holds the years up
# to the last complete one and is published once a year, so the row ending 09:00 on 1 January comes with the next
# one, whose date the library does not know
def _completed_by_release(version: str) -> str:
    return f"the next MIDAS Open release (one is published a year; the latest read, {version}, ends before that day)"


# raw MIDAS columns whose native unit differs from the one declared in metadata.py, with the factor
# that reconciles them. Confirmed live: visibility is stored in decametres, scaled to metres.
_SCALE = {"visibility": 10.0}


def _station_path_url(
    midas_dataset: str,
    version: str,
    county: str,
    station_id: str,
    slug: str,
    *,
    qc_version: int,
    year: int,
) -> str:
    stem = f"midas-open_{midas_dataset}_dv-{version}_{county}_{station_id}_{slug}_qcv-{qc_version}_{year}"
    return download_url(
        f"data/{midas_dataset}/dataset-version-{version}/{county}/{station_id}_{slug}/"
        f"qc-version-{qc_version}/{stem}.csv",
    )


#: the expiry of a station-year file, whose address holds the dataset version, the QC version and the year
_STATION_YEAR_EXPIRY = CacheExpiry.ONE_WEEK


def _station_metadata_url(midas_dataset: str, version: str) -> str:
    return download_url(
        f"data/{midas_dataset}/dataset-version-{version}/midas-open_{midas_dataset}_dv-{version}_station-metadata.csv",
    )


#: the year before which no series begins, for a station the list gives no start: MIDAS Open begins in 1853
_FIRST_YEAR = 1850


def _first_year(start: datetime, catalogued: datetime | None, *, climatological: bool) -> int:
    """Give the year of the first file a window starting at `start` reads, `catalogued` being the station's start."""
    # the first day of the first year needs the 09-21Z row ending 21:00 on the last day of the year before,
    # which is in that year's file; read it only where the day is in the window and the station has the file
    earliest = catalogued.year if catalogued is not None else 0
    new_year = start.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    if climatological and start <= new_year and start.year - 1 >= earliest:
        return start.year - 1
    return start.year


def _parse_file(parse: Callable[[bytes], pl.DataFrame], content: bytes, url: str, what: str) -> pl.DataFrame:
    """Parse a BADC-CSV file, a ``DownloadError`` for a body that is none (GH-5312, GH-5313).

    An error page answered with a 200, or a file cut short, read as a dataset without stations or a year without data.
    """
    try:
        with naming_unreadable_download():
            if has_table(content):
                return parse(content)
    except UnicodeDecodeError as error:
        raise DownloadError(_without_url_secrets(url), f"the {what} is no UTF-8 text") from error
    drop_unreadable_download(ValueError("no table"))
    raise DownloadError(_without_url_secrets(url), f"the {what} is no BADC-CSV file")


class MetOfficeObservationValues(TimeseriesValues):
    """Values class for Met Office (MIDAS Open) observation data."""

    # the query of its URLs names stations, time and parameters; its credential, if any, is a header
    _source_query_is_public = True

    def _token(self, settings: Settings) -> str:
        # get_ceda_token caches the minted token in-process until shortly before its own expiry, so
        # calling this once per station (as the values collection does) reuses one token rather than
        # re-minting per station (see download.py).
        return get_ceda_token(settings)

    def _download(
        self,
        url: str,
        settings: Settings,
        token: str | None,
        *,
        missing_ok: bool = True,
        ttl: CacheExpiry = CacheExpiry.TWELVE_HOURS,
    ) -> bytes | None:
        headers = {**settings.fsspec_client_kwargs.get("headers", {})}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs={**settings.fsspec_client_kwargs, "headers": headers},
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
            # a station-year is asked for without a listing; a required file is asked again
            retry_missing=not missing_ok,
        )
        # a station-year the archive lacks is routine (its coverage is patchy, and a QC'd file may be
        # absent where the raw one is not) and is a 404; any other failure -- a timeout, a 5xx, a
        # refused token -- is an outage, which swallowed would read as a year without data (GH-2461).
        # A file every station depends on is not routine to lack, so its caller asks for the 404 too
        # A token that CEDA refuses (401, 403) is the `CredentialRejectedError` (GH-3018), which a station-year the
        # archive lacks never is
        raise_if_ceda_rejected(file, settings)
        if file.status != 404 or not missing_ok:
            file.raise_if_exception()
        if isinstance(file.content, Exception):
            log.debug(f"No MetOffice file {_without_url_secrets(url)}: {file.content}")
            return None
        return file.content.read()

    def _station_slug_and_county(
        self,
        station_id: str,
        midas_dataset: str,
        version: str,
        settings: Settings,
        token: str | None,
    ) -> tuple[str, str] | None:
        """Resolve a station's (historic_county, station_file_name) for URL building.

        Re-downloads (cache-hit after the first call) the same ``station-metadata.csv`` used in
        ``_all()`` -- ``_base_columns`` only keeps the framework's fixed station columns, so
        provider-specific fields like the MIDAS path components don't survive into ``self._sr.df``.
        """
        url = _station_metadata_url(midas_dataset, version)
        content = self._download(url, settings, token, missing_ok=False)
        if content is None:
            return None
        stations = _parse_file(parse_station_metadata, content, url, "station catalogue")
        if stations.is_empty():
            return None
        row = stations.filter(pl.col("station_id") == station_id)
        if row.is_empty():
            return None
        return row.item(0, "historic_county"), row.item(0, "station_file_name")

    def _collect_year(
        self,
        midas_dataset: str,
        version: str,
        county: str,
        station_id: str,
        slug: str,
        *,
        year: int,
        config: dict,
        columns: list[str],
        granularity: str,
        settings: Settings,
        token: str | None,
    ) -> pl.DataFrame | None:
        content = None
        for qc_version in (1, 0):  # prefer the QC'd version, fall back to the raw one
            url = _station_path_url(midas_dataset, version, county, station_id, slug, qc_version=qc_version, year=year)
            # the file of a station and a year of a dataset version and a QC version is addressed by all three: it is
            # final by name, so a week (GH-3929). The station metadata of the version stays at twelve hours
            content = self._download(url, settings, token, ttl=_STATION_YEAR_EXPIRY)
            if content is not None:
                break
        if content is None:
            return None
        if config.get("climatological_day"):
            parse = partial(parse_window_rows, time_column=config["time_column"], columns=columns)
        else:
            parse = partial(
                parse_values,
                time_column=config["time_column"],
                columns=columns,
                granularity=granularity,
                scale=_SCALE,
                period_count_column=config["period_count_column"],
            )
        df = _parse_file(parse, content, url, "station-year file")
        return df if not df.is_empty() else None

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: datetime | None,
        end: datetime | None,
    ) -> int:
        station_row = self._sr.df.filter(
            (pl.col("station_id") == station_id)
            & (pl.col("resolution") == dataset.resolution.name)
            & (pl.col("dataset") == dataset.name)
        )
        start = start or station_row.item(0, "start_timestamp")
        end = end or station_row.item(0, "end_timestamp")
        window = self._read_window(station_id, start, end, first_year=_FIRST_YEAR)
        if window is None:
            return 0
        climatological = bool(_DATASET_CONFIG[dataset.name_original].get("climatological_day"))
        catalogued = station_row.item(0, "start_timestamp")
        first_year = _first_year(start, catalogued, climatological=climatological)
        return window[1].year - max(first_year, window[0].year - climatological) + 1

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if not isinstance(parameter_or_dataset, DatasetModel):
            return pl.DataFrame()
        dataset = parameter_or_dataset
        midas_dataset = dataset.name_original
        config = _DATASET_CONFIG[midas_dataset]

        settings = cast("Settings", self._sr.request.settings)
        token = self._token(settings)
        version = latest_release_version(settings, token)
        located = self._station_slug_and_county(station_id, midas_dataset, version, settings, token)
        if located is None:
            return pl.DataFrame()
        county, slug = located

        # one row for each (resolution, dataset, station): the bounds are those of this dataset's catalogue
        station_row = self._sr.df.filter(
            (pl.col("station_id") == station_id)
            & (pl.col("resolution") == dataset.resolution.name)
            & (pl.col("dataset") == dataset.name)
        )
        start = self._sr.start or station_row.item(0, "start_timestamp")
        end = self._sr.end or station_row.item(0, "end_timestamp")
        if start is None or end is None:
            return pl.DataFrame()

        columns = [p.name_original for p in dataset.parameters]
        granularity = "1d" if dataset.resolution.name == "daily" else "1h"
        climatological = bool(config.get("climatological_day"))
        first_year = _first_year(start, station_row.item(0, "start_timestamp"), climatological=climatological)
        window = self._read_window(station_id, start, end, first_year=_FIRST_YEAR)
        if window is None:
            return pl.DataFrame()
        frames = [
            df
            # the first day of a climatological year needs the file of the year before (`first_year`)
            for year in range(max(first_year, window[0].year - climatological), window[1].year + 1)
            if (
                df := self._collect_year(
                    midas_dataset,
                    version,
                    county,
                    station_id,
                    slug,
                    year=year,
                    config=config,
                    columns=columns,
                    granularity=granularity,
                    settings=settings,
                    token=token,
                )
            )
            is not None
        ]
        if not frames:
            return pl.DataFrame()

        if climatological:
            rows = pl.concat(frames)
            days, left_out = climatological_days(rows, _MIN_COLUMNS, _NIGHT_ONLY_COLUMNS)
            days, left_out, awaiting = split_days_a_release_completes(
                days,
                left_out,
                rows,
                int(version[:4]) if version[:4].isdigit() else None,
                _NIGHT_ONLY_COLUMNS,
            )
            asked = {
                p.name_original: f"{dataset.resolution.name}/{dataset.name}/{p.name}"
                for p in self._sr.parameters
                if (p.dataset.resolution.name, p.dataset.name) == (dataset.resolution.name, dataset.name)
            }
            self._tell_left_out(left_out, asked, start, end)
            self._tell_awaiting_release(awaiting, asked, start, end, version)
            # the year before only gave its last evening to the first day
            return days.filter(pl.col("timestamp").dt.year() >= start.year)

        # `parse_values` hands over `parameter`, `timestamp`, `value` and `quality_flags`; the station, resolution and
        # dataset, the order of the columns and the dtypes are the core's to write (`shape_provider_frame`)
        return pl.concat(frames)

    @staticmethod
    def _tell_left_out(left_out: pl.DataFrame, asked: dict[str, str], start: datetime, end: datetime) -> None:
        """Tell the days of the window that were left out for lack of one 12 hour half (`other-window-left-out`).

        These are the days that stay a half window for good; the 1 January that the next release completes is not
        among them (`split_days_a_release_completes`) and is told by `_tell_awaiting_release` as `window-not-closed`.

        ``asked`` is the name (`resolution/dataset/parameter`) of each parameter that was asked for, by its raw column:
        the dataset is read whole, and what is told is of the parameters of the answer only, as Frost does (a parameter
        that was not asked for is not named, which would mark its station as explained).
        """
        left_out = left_out.filter(pl.col("timestamp").is_between(start, end))
        for raw_column, count in left_out.group_by("parameter").len().sort("parameter").iter_rows():
            if raw_column in asked:
                note_left_out(asked[raw_column], count, _LEFT_OUT_BECAUSE, source_holds=False)

    @staticmethod
    def _tell_awaiting_release(
        awaiting: pl.DataFrame, asked: dict[str, str], start: datetime, end: datetime, version: str
    ) -> None:
        """Tell the 1 January of the window that the next release completes (`window-not-closed`, GH-4727).

        The day has the 09-21Z row ending 21:00 on 31 December and not the 21-09Z row of the year after, or has no
        row at all (a 24 hour station, whose row ending 09:00 on 1 January is in the year after too, or the grass
        minimum, whose evening row is an `NA`): the next MIDAS Open release brings the rest, so it is the day of a
        window that has not closed, left out, and not a half window for good (`other-window-left-out`). The release
        comes about once a year and the library does not know its date, so the warning names the release and the
        version read (``version``), and no date.
        """
        awaiting = awaiting.filter(pl.col("timestamp").is_between(start, end))
        for raw_column, count in awaiting.group_by("parameter").len().sort("parameter").iter_rows():
            if raw_column in asked:
                note_open_window(
                    asked[raw_column], count, None, returned=False, completed_by=_completed_by_release(version)
                )


@dataclass(kw_only=True)
class MetOfficeObservationRequest(TimeseriesRequest):
    """Request class for Met Office (MIDAS Open) observation data."""

    metadata = MetOfficeObservationMetadata
    _values = MetOfficeObservationValues

    def __post_init__(self) -> None:  # noqa: D105
        super().__post_init__()
        require_ceda_credentials(cast("Settings", self.settings))

    @classmethod
    def is_configured(cls) -> bool:
        """Whether CEDA credentials are available (needed for any MIDAS Open request)."""
        return bool(Settings().auth.ceda)

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        token = get_ceda_token(settings)
        # the release version is the same for every dataset in a request, so resolve it once rather
        # than re-reading the (cached) archive listing per dataset
        version = latest_release_version(settings, token)

        # DatasetModel isn't hashable, so dedupe on (resolution, name) like CHMI does
        datasets = {
            (parameter.dataset.resolution.name, parameter.dataset.name): parameter.dataset
            for parameter in self.parameters
            if isinstance(parameter, ParameterModel)
        }.values()
        frames = []
        for dataset in datasets:
            midas_dataset = dataset.name_original
            content = None
            headers = {**settings.fsspec_client_kwargs.get("headers", {})}
            headers["Authorization"] = f"Bearer {token}"
            file = download_file(
                url=_station_metadata_url(midas_dataset, version),
                cache_dir=settings.cache_dir,
                ttl=CacheExpiry.METAINDEX,
                client_kwargs={**settings.fsspec_client_kwargs, "headers": headers},
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
            )
            # a dataset's station catalogue is one required file, so any failure of it -- a 404
            # included -- is an outage, which swallowed would read as a dataset without stations
            # (GH-2519). A failed connection (NoInternetError) is raised as well (GH-2640)
            raise_if_ceda_rejected(file, settings)
            file.raise_if_exception()
            if isinstance(file.content, Exception):
                continue
            content = file.content.read()
            stations = _parse_file(parse_station_metadata, content, file.url, "station catalogue")
            if stations.is_empty():
                continue
            frames.append(
                stations.with_columns(
                    pl.lit(dataset.resolution.name, pl.String).alias("resolution"),
                    pl.lit(dataset.name, pl.String).alias("dataset"),
                    # the county the station is filed under in MIDAS, as published (`shetland`)
                    pl.col("historic_county").alias("region"),
                )
                # the two path components are re-resolved from the same catalogue when a station's
                # files are read, see `_station_slug_and_county`, so they are no station columns
                .drop("historic_county", "station_file_name"),
            )
        if not frames:
            return pl.LazyFrame()
        return pl.concat(frames).lazy()
