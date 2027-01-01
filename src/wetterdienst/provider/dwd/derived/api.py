# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD derived data provider."""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from functools import partial
from typing import TYPE_CHECKING, ClassVar
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.listing_gap import ListingGap
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.oscar import with_oscar_wigos_id
from wetterdienst.model.quality_flags import RAW_SUFFIX, join_quality_flags, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.dwd.coverage import warn_files_without_description
from wetterdienst.provider.dwd.derived.download import download_climate_derived_data
from wetterdienst.provider.dwd.derived.fileindex import (
    create_file_index_for_climate_derived,
    create_file_list_for_climate_derived,
)
from wetterdienst.provider.dwd.derived.metadata import (
    DWD_STATION_ID_DATASETS,
    TECHNICAL_DATASETS,
    DwdDerivedMetadata,
)
from wetterdienst.provider.dwd.derived.metaindex import create_meta_index_for_climate_derived
from wetterdienst.provider.dwd.derived.parser import parse_climate_derived_data
from wetterdienst.provider.dwd.expiry import expiries_of, file_expiry
from wetterdienst.provider.dwd.observation.fileindex import (
    EMPTY_LISTING,
    EmptyListingError,
    directory_of,
    one_memory_of_empty_directories,
    remembering_empty_directories,
    warn_skipped_listings,
)
from wetterdienst.provider.dwd.observation.stationslexikon import with_wmo_id
from wetterdienst.provider.dwd.observation.wigos import DWD_DERIVED_WIGOS_SCHEME
from wetterdienst.provider.dwd.product_file import check_header
from wetterdienst.util.network import (
    File,
    _UnreadableBodyError,
    _without_url_secrets,
    download_file,
    list_remote_files_fsspec,
    naming_unreadable_download,
)
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from contextlib import AbstractContextManager

    from wetterdienst.model.group_statistics import StatisticsRun
    from wetterdienst.model.request import DatasetRead
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowSelection
    from wetterdienst.settings import Settings


log = logging.getLogger(__name__)

# Where two periods report the same timestamp, the historical record wins, as it does for dwd/observation (see
# `Period`'s docstring). The periods are read oldest first, so their read order is that precedence; it rides through
# the concatenation as a column under this name and is dropped again straight after.
_PERIOD_RANK = "period_rank"


class CoolingDegreeHoursReferenceTemperature(Enum):
    """Enumeration for reference temperatures for cooling degree hours on dwd server."""

    CDH_13 = 13
    CDH_16 = 16
    CDH_18 = 18


def _get_data_from_file(
    downloaded_file: File,
    skip_rows: int,
    id_column: str,
) -> pl.DataFrame:
    """Parse file content to DataFrame.

    :param downloaded_file: Downloaded file to parse
    :param skip_rows: How many rows to skip in the beginning of the file
    :param id_column: The column of the station's id, which the header of a data file names
    :return: Parsed DataFrame
    """
    if isinstance(downloaded_file.content, Exception):
        return pl.DataFrame()
    head = downloaded_file.content.getvalue()[:256].lstrip()
    if not head or head.startswith(b"<"):
        raise _UnreadableBodyError(_without_url_secrets(downloaded_file.url), "what arrived is no data file")
    body = downloaded_file.content.getvalue()
    start = 0
    for _ in range(skip_rows):
        # 0 where the body ends within the lines above the header, which leaves no header to find
        start = body.find(b"\n", start) + 1 or len(body)
    check_header(body[start:], downloaded_file.url, {id_column.lower()})
    df = pl.read_csv(
        downloaded_file.content,
        separator=";",
        skip_rows=skip_rows,
    )
    df = df.select(pl.all().name.map(str.strip))
    # a row without a station is none, such as the one polars reads from a blank line under the header. A header
    # without rows gives columns of text, which compare to no station number (GH-5363)
    df = df.filter(pl.col(id_column).is_not_null())
    return df.with_columns(pl.col(id_column).cast(pl.Int64)) if df.is_empty() else df


class DwdDerivedValues(TimeseriesValues):
    """Values class for dwd derived data."""

    @remembering_empty_directories
    def _walk(self, selection: RowSelection | None, statistics: StatisticsRun | None = None) -> Iterator[ValuesResult]:
        """Walk the stations, listing a directory that is found empty once for the walk (GH-3819)."""
        yield from super()._walk(selection, statistics)

    def _walk_memory(self) -> AbstractContextManager[None]:
        return one_memory_of_empty_directories()

    _default_start_dates: ClassVar = {
        Resolution.MONTHLY: dt.datetime(2000, 1, 1, tzinfo=ZoneInfo("UTC")),
    }

    _DERIVED_BASE_URL = "https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly"

    @staticmethod
    def _extract_datetime_from_file_url_single_date_format(
        file_url: str,
    ) -> datetime | None:
        """Extract a timestamp from a given file url.

        This assumes that the file url is for a CSV file in the format used
        by heating degreedays or cooling degreehours.
        Example: "example.org/file_202510.csv" will be parsed to 2025-10-01T00:00Z.

        :param file_url: URL to parse
        :return: Parsed result if a timestamp could be extracted, else None
        """
        match = re.search(r"_(\d{6})\.csv", file_url)
        if match is not None:
            return datetime.strptime(match.group(1), "%Y%m").replace(tzinfo=ZoneInfo("UTC"))
        # Other files like txt files.
        return None

    @staticmethod
    def _extract_datetime_from_file_url_multiple_dates_format(
        file_url: str,
    ) -> datetime | None:
        """Extract a timestamp from a given file url.

        This assumes that the file url is for a CSV file in the format used
        by climate correction factors.
        Example: "example.org/file_20251001_20261130.csv" will be parsed to 2025-10-01T00:00Z.

        :param file_url: URL to parse
        :return: Parsed result if a timestamp could be extracted, else None
        """
        match = re.search(r"_(\d{8})_\d{8}.csv", file_url)
        if match is not None:
            return datetime.strptime(match.group(1), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC"))
        # Other files like txt files.
        return None

    _STRATEGIES_DATETIME_EXTRACTION_FROM_FILE_URL: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: _extract_datetime_from_file_url_single_date_format,
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: _extract_datetime_from_file_url_single_date_format,
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: _extract_datetime_from_file_url_single_date_format,
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: _extract_datetime_from_file_url_single_date_format,
        DwdDerivedMetadata.monthly.climate_correction_factor.name: (
            _extract_datetime_from_file_url_multiple_dates_format
        ),
    }

    @staticmethod
    def _extract_datetime_from_file_url(
        dataset: DatasetModel,
        file_url: str,
    ) -> datetime | None:
        """Extract a timestamp from a given file url.

        :param dataset: Relevant dataset for which timestamp is parsed
        :param file_url: URL to parse
        :return: Parsed result if a timestamp could be extracted, else None
        """
        strategy = DwdDerivedValues._STRATEGIES_DATETIME_EXTRACTION_FROM_FILE_URL.get(dataset.name)
        if not strategy:
            error_msg = f"Unknown dataset: {dataset.name}"
            raise ValueError(error_msg)
        return strategy(file_url=file_url)

    def _filter_date_range_for_period(
        self,
        date_range: pl.Series,
        period: Period,
        dataset: DatasetModel,
    ) -> pl.Series:
        """Filter the given date range to only include dates where files exist for a period.

        :param date_range: Date range to filter
        :param period: Period for which is filtered
        :param dataset: Name of dataset whose files are searched for the period
        :return: Filtered date range, can be empty if no files exist for that period
        """
        file_url = self._get_base_file_url(
            dataset=dataset,
            period=period,
        )
        available_file_urls = list_remote_files_fsspec(
            url=file_url,
            settings=self._sr.settings,
        )
        # None values are artifacts from files that contain no dates, like
        # station TXT files or description PDFs, and are filtered out here.
        available_dates = {
            date
            for file_url in available_file_urls
            if (date := self._extract_datetime_from_file_url(dataset=dataset, file_url=file_url)) is not None
        }

        if len(available_dates) == 0:
            return pl.Series()

        earliest_date_with_available_file = min(available_dates)
        latest_date_with_available_file = max(available_dates)

        # Proper expression filtering only possible with DataFrame.
        return (
            date_range.to_frame("timestamp")
            .filter(pl.col("timestamp").is_between(earliest_date_with_available_file, latest_date_with_available_file))
            .to_series()
        )

    @staticmethod
    def _first_day_of_month_in_utc(date: datetime) -> datetime:
        """Truncate a date to the first day of its month at 00:00 UTC.

        The date is UTC, as the bounds of a request are, so a request from 2025-01-01T00:00+01:00
        starts in December 2024.

        :param date: Date in UTC
        :return: First day of the month the date falls in, at 00:00 UTC
        """
        return date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _get_first_day_of_months_to_fetch(
        self,
        parameter: ParameterModel,
    ) -> pl.Series:
        """Create a list of dates that are the first days of the months to fetch.

        If start and end dates were given, these determine the first and last month, respectively.
        Else, default values are used. A month is the calendar month in UTC that the date falls
        in, whatever its time of day or offset, and each entry is that month's first day at
        00:00 UTC, which is the stamp a monthly value carries.

        :param parameter: Parameter name, determining default values for start dates
        :return: List of dates for which data should be fetched
        """
        utc = ZoneInfo("UTC")
        if self._sr.start is None:
            start = self._default_start_dates[parameter.dataset.resolution.value]
        else:
            start = self._sr.start
        end = datetime.now(utc) if self._sr.end is None else self._sr.end

        start_date_of_range = self._first_day_of_month_in_utc(start)
        end_date_of_range = self._first_day_of_month_in_utc(end)

        return pl.datetime_range(
            start_date_of_range,
            end_date_of_range,
            "1mo",
            eager=True,
            closed="both",
            time_zone="UTC",
        )

    @staticmethod
    def _get_base_file_url_heating_degreedays(
        period: Period,
    ) -> str:
        """Get base file url for heating degreedays.

        This base file url is the root directory of all files
        related to heating degreedays in the given period.

        :param period: Relevant period of data
        :return: Base file URL
        """
        return f"{DwdDerivedValues._DERIVED_BASE_URL}/heating_degreedays/hdd_3807/{period.value.lower()}"

    @staticmethod
    def _get_base_file_url_cooling_degreehours(
        period: Period,
        reference_temperature: CoolingDegreeHoursReferenceTemperature,
    ) -> str:
        """Get base file url for cooling degreehours.

        This base file url is the root directory of all files
        related to cooling degreehours days in the given period.

        :param period: Relevant period of data
        :param reference_temperature: Reference temperature for cooling degreehours
        :return: Base file URL
        """
        return (
            f"{DwdDerivedValues._DERIVED_BASE_URL}/cooling_degreehours/"
            f"cdh_{reference_temperature.value}/{period.value.lower()}"
        )

    @staticmethod
    def _get_base_file_url_climate_correction_factors(
        period: Period,
    ) -> str:
        """Get base file url for climate correction factors.

        This base file url is the root directory of all files
        related to climate factors in the given period.

        :param period: Relevant period of data
        :return: Base file URL
        """
        return f"{DwdDerivedValues._DERIVED_BASE_URL}/climate_correction_factor/{period.value.lower()}"

    @staticmethod
    def _get_values_url_heating_degreedays(
        period: Period,
        month_of_year: str,
    ) -> str:
        """Get specific file url for a month for heating degreedays.

        :param period: Relevant period of data
        :param month_of_year: String representing the month of a year (e.g. 202510)
        :return: File URL
        """
        base_file_url = DwdDerivedValues._get_base_file_url_heating_degreedays(
            period=period,
        )
        return f"{base_file_url}/gradtage_{month_of_year}.csv"

    @staticmethod
    def _get_values_url_cooling_degreehours(
        period: Period,
        month_of_year: str,
        reference_temperature: CoolingDegreeHoursReferenceTemperature,
    ) -> str:
        """Get specific file url for a month for cooling_degreehours.

        :param period: Relevant period of data
        :param month_of_year: String representing the month of a year (e.g. 202510)
        :param reference_temperature: Reference temperature for cooling degreehours
        :return: File URL
        """
        base_file_url = DwdDerivedValues._get_base_file_url_cooling_degreehours(
            period=period,
            reference_temperature=reference_temperature,
        )
        return f"{base_file_url}/kuehlgrade_{reference_temperature.value}_0_{month_of_year}.csv"

    @staticmethod
    def _get_values_url_climate_correction_factors(
        period: Period,
        month_of_year: str,
    ) -> str:
        """Get specific file url for a month for climate correction factors.

        The given month corresponds to the first month of the one-year range covered by the file.

        :param period: Relevant period of data
        :param month_of_year: String representing the month of a year (e.g. 202510),
        represents the start of the date range
        :return: File URL
        """
        base_file_url = DwdDerivedValues._get_base_file_url_climate_correction_factors(
            period=period,
        )

        start_date, end_date = DwdDerivedValues._get_date_range_for_year_starting_in_month(month_of_year=month_of_year)
        return f"{base_file_url}/KF_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.csv"

    @staticmethod
    def _get_date_range_for_year_starting_in_month(
        month_of_year: str,
    ) -> tuple[datetime, datetime]:
        """Get start and end date for a year that start at given month.

        The start date corresponds to the first day of the given month.
        The end date is the last day of the previous month one year later.
        E.g. for the input "202403", the returned start date is
        2024-03-01T00:00Z and the end date is 2025-02-28T00:00Z.

        :param month_of_year: Start month
        :return: Start and end date of year range
        """
        start_date = datetime.strptime(month_of_year, "%Y%m").replace(tzinfo=ZoneInfo("UTC"))
        # Do not need to worry about leap years since start_date is always the first of a month.
        end_date = start_date.replace(year=start_date.year + 1) - timedelta(days=1)
        return start_date, end_date

    _STRATEGIES_BASE_URL: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: _get_base_file_url_heating_degreedays,
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: partial(
            _get_base_file_url_cooling_degreehours,
            reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_13,
        ),
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: partial(
            _get_base_file_url_cooling_degreehours,
            reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_16,
        ),
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: partial(
            _get_base_file_url_cooling_degreehours,
            reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_18,
        ),
        DwdDerivedMetadata.monthly.climate_correction_factor.name: _get_base_file_url_climate_correction_factors,
    }

    _STRATEGIES_VALUES_URL: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: _get_values_url_heating_degreedays,
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: partial(
            _get_values_url_cooling_degreehours,
            reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_13,
        ),
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: partial(
            _get_values_url_cooling_degreehours,
            reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_16,
        ),
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: partial(
            _get_values_url_cooling_degreehours, reference_temperature=CoolingDegreeHoursReferenceTemperature.CDH_18
        ),
        DwdDerivedMetadata.monthly.climate_correction_factor.name: _get_values_url_climate_correction_factors,
    }

    _N_ROWS_TO_SKIP: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: 3,
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: 2,
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: 2,
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: 2,
        DwdDerivedMetadata.monthly.climate_correction_factor.name: 0,
    }

    _STATION_ID_COLUMN_NAME: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: "#ID",
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: "ID",
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: "ID",
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: "ID",
        DwdDerivedMetadata.monthly.climate_correction_factor.name: "PLZ",
    }

    _COOLING_DEGREE_HOURS_COLUMN_NAME_MAPPING: ClassVar = {
        "ID": "station_id",
        "Anzahl Stunden": "count_hours_in_month",
        "Anzahl Kuehlstunden": "count_hours_cooling_degree",
        "Kuehlgradestunden": "cooling_degree_hour",
        "Kuehltage": "count_days_cooling_degree",
    }

    _HEATING_DEGREE_DAYS_COLUMN_NAME_MAPPING: ClassVar = {
        "#ID": "station_id",
        "Anzahl Tage": "count_days_in_month",
        "Monatsgradtage": "heating_degree_day",
        "Anzahl Heiztage": "count_days_heating_degree",
    }

    _CLIMATE_CORRECTION_FACTOR_COLUMN_NAME_MAPPING: ClassVar = {
        "PLZ": "station_id",
        "KF": "climate_correction_factor",
    }

    _COLUMN_NAME_MAPPING: ClassVar = {
        DwdDerivedMetadata.monthly.heating_degreedays.name: _HEATING_DEGREE_DAYS_COLUMN_NAME_MAPPING,
        DwdDerivedMetadata.monthly.cooling_degreehours_13.name: _COOLING_DEGREE_HOURS_COLUMN_NAME_MAPPING,
        DwdDerivedMetadata.monthly.cooling_degreehours_16.name: _COOLING_DEGREE_HOURS_COLUMN_NAME_MAPPING,
        DwdDerivedMetadata.monthly.cooling_degreehours_18.name: _COOLING_DEGREE_HOURS_COLUMN_NAME_MAPPING,
        DwdDerivedMetadata.monthly.climate_correction_factor.name: _CLIMATE_CORRECTION_FACTOR_COLUMN_NAME_MAPPING,
    }

    @staticmethod
    def _get_base_file_url(
        dataset: DatasetModel,
        period: Period,
    ) -> str:
        """Get base file url for a dataset.

        This base file url is the root directory of all files
        related to the dataset in the given period.

        :param dataset: Relevant dataset for which base file url is determined
        :param period: Relevant period of data
        :return: Base file URL
        """
        strategy = DwdDerivedValues._STRATEGIES_BASE_URL.get(dataset.name)
        if not strategy:
            error_msg = f"Unknown dataset: {dataset.name}"
            raise ValueError(error_msg)
        return strategy(period=period)

    @staticmethod
    def _get_values_url(
        dataset: DatasetModel,
        period: Period,
        month_of_year: str,
    ) -> str:
        """Get specific file url for a month for a dataset.

        :param dataset: Relevant dataset for which specific file url is determined
        :param period: Relevant period of data
        :param month_of_year: String representing the month of a year (e.g. 202510)
        :return: Specific file URL
        """
        strategy = DwdDerivedValues._STRATEGIES_VALUES_URL.get(dataset.name)
        if not strategy:
            error_msg = f"Unknown dataset: {dataset.name}"
            raise ValueError(error_msg)
        return strategy(period=period, month_of_year=month_of_year)

    @staticmethod
    def _process_dataframe_to_expected_format(
        df: pl.DataFrame,
        column_name_mapping: dict[str, str],
        date: datetime,
        parameter: ParameterModel,
    ) -> pl.DataFrame:
        """Process DataFrame to the expected format.

        :param df: Data to be processed
        :param column_name_mapping: Mapping of column names (key: old name, value: new name)
        :param date: Constant date that is stored in "timestamp" column
        :param parameter: Parameter to which input data belongs
        :return: Processed DataFrame
        """
        df = df.rename(mapping=column_name_mapping)
        # Need to manually cast value since leading whitespaces cause issues
        # when using polars casting function.
        value = float(df.select(parameter.name).item())
        # the resolution, dataset and station are the core's to write (`shape_provider_frame`)
        return df.select(
            pl.lit(parameter.name_original).alias("parameter"),
            pl.lit(date).alias("timestamp"),
            pl.lit(value).alias("value"),
        )

    def _collect_station_param_technical_dataset(self, station_id: str, parameter: ParameterModel) -> pl.DataFrame:
        from typing import cast  # noqa: PLC0415

        data = []

        full_date_range_to_fetch = self._get_first_day_of_months_to_fetch(
            parameter,
        )

        station_periods = cast("set[Period]", cast("DwdDerivedRequest", self._sr.request).periods) or set()
        # oldest period first, as the other reads of the periods do: the set gives them in the order of the hash seed of
        # the process, and where two periods hold a stamp the first row with a value wins (GH-3551)
        for period in sorted(station_periods):
            if period not in parameter.dataset.periods:
                log.info(f"Skipping period {period} for {parameter.name}.")
                continue
            date_range_to_fetch_for_period = self._filter_date_range_for_period(
                date_range=full_date_range_to_fetch,
                period=period,
                dataset=parameter.dataset,
            )
            for first_day_of_month_to_fetch in date_range_to_fetch_for_period:
                url = self._get_values_url(
                    dataset=parameter.dataset,
                    period=period,
                    month_of_year=first_day_of_month_to_fetch.strftime("%Y%m"),
                )
                downloaded_file = download_file(
                    url=url,
                    cache_dir=cast("Settings", self._sr.request.settings).cache_dir,
                    ttl=file_expiry(period),
                    client_kwargs=self._sr.settings.fsspec_client_kwargs,
                    cache_disable=self._sr.settings.cache_disable,
                    use_certifi=self._sr.settings.use_certifi,
                )

                if downloaded_file.status == 404:
                    log.info(
                        f"File {url.rsplit('/', 1)[1]} for station {station_id} not found on server {url}. Skipping."
                    )
                    continue
                downloaded_file.raise_if_exception()
                if isinstance(downloaded_file.content, Exception):
                    continue

                start_reading()
                id_column = DwdDerivedValues._STATION_ID_COLUMN_NAME[parameter.dataset.name]
                with naming_unreadable_download(downloaded_file):
                    df = _get_data_from_file(
                        downloaded_file=downloaded_file,
                        skip_rows=DwdDerivedValues._N_ROWS_TO_SKIP.get(
                            parameter.dataset.name,
                            2,
                        ),
                        id_column=id_column,
                    )
                df = df.filter(pl.col(id_column).eq(int(station_id)))

                if df.is_empty():
                    log.info(f"No data found for ID {station_id} at {first_day_of_month_to_fetch.strftime('%m/%Y')}")
                    continue

                df = self._process_dataframe_to_expected_format(
                    df=df,
                    column_name_mapping=self._COLUMN_NAME_MAPPING.get(parameter.dataset.name) or {},
                    date=first_day_of_month_to_fetch,
                    parameter=parameter,
                )

                data.append(df)
                # the file gave this station a reading in the window: when DWD wrote it is the date of what is read
                # (GH-2567 asks for the date of the update)
                if self._has_rows_in_window(df, value="value"):
                    self._note_data_updated(downloaded_file.last_modified)

        if len(data) == 0:
            return pl.DataFrame()
        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        return pl.concat(data)

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the files of the station that `download_climate_derived_data` downloads (GH-3454).

        The technical datasets are files of a month for every station, which the station's collection reads one
        after the other and are not named: the first station to need one downloads it.
        """
        from typing import cast  # noqa: PLC0415

        stations = cast("DwdDerivedRequest", self._sr.request)
        settings = cast("Settings", stations.settings)
        urls: list[str] = []
        ttls: dict[str, CacheExpiry] = {}
        for dataset in datasets:
            if dataset in TECHNICAL_DATASETS:
                continue
            for period in sorted(cast("set[Period]", stations.periods) or set()):
                try:
                    of_period = create_file_list_for_climate_derived(station_id, dataset, period, settings).to_list()
                except EmptyListingError:
                    # as the collection skips the period; the files ahead are only a head start
                    continue
                urls += of_period
                # the expiry of the period, as `download_climate_derived_data` downloads them with (GH-3929)
                ttls |= expiries_of(of_period, period)
        return FilesAhead(urls=urls, ttl=CacheExpiry.FIVE_MINUTES, ttls=ttls)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel | ParameterModel,
    ) -> pl.DataFrame:
        """Fetch data for a station and a parameter.

        :param station_id: Station for which data is fetched
        :param parameter_or_dataset: Parameter for which data is fetched
        (name is for consistency with overridden method)
        :return: Fetched data
        """
        from typing import cast  # noqa: PLC0415

        # the technical datasets are not grouped, so they arrive one parameter at a time
        if isinstance(parameter_or_dataset, ParameterModel) and parameter_or_dataset.dataset in TECHNICAL_DATASETS:
            return self._collect_station_param_technical_dataset(station_id, parameter_or_dataset)

        dataset = cast("DatasetModel", parameter_or_dataset)
        stations = cast("DwdDerivedRequest", self._sr.request)
        parameter_data = []
        # when DWD wrote the files each period read, by the rank of the period: noted for the periods that have rows in
        # the answer (GH-2567)
        written: dict[int, list[datetime | None]] = {}
        station_periods = cast("set[Period]", stations.periods) or set()
        # oldest period first, so that the rank taken from this order below is the precedence the overlaps are
        # settled on. Iterating the set directly left the order to the set's own, which varies from one
        # interpreter run to the next
        for rank, period in enumerate(sorted(station_periods)):
            try:
                remote_files = create_file_list_for_climate_derived(
                    station_id, dataset, period, cast("Settings", stations.settings)
                )
            except EmptyListingError as e:
                # the directory has no file to read: the lookup of the stations tells the directory, this the station
                log.info(f"No files listed at {e.url} for {dataset.name}/{station_id}. Period will be skipped.")
                note_skipped_download(SkipCause.EMPTY_DIRECTORY)
                continue

            if remote_files.is_empty():
                dataset_identifier = f"{dataset.resolution.value.name}/{dataset.name}/{station_id}"
                log.info(f"No files found for {dataset_identifier}. Station will be skipped.")
                continue
            filenames_and_files = download_climate_derived_data(
                remote_files, cast("Settings", stations.settings), period
            )
            if not filenames_and_files:
                # every archive of the period was a 404 (the download warned of each): the period has no rows, and
                # there is nothing to parse or to concatenate (GH-4056)
                dataset_identifier = f"{dataset.resolution.value.name}/{dataset.name}/{station_id}/{period.value}"
                log.info(f"No data downloaded for {dataset_identifier}. Skipping period.")
                continue
            start_reading()
            period_df = parse_climate_derived_data(filenames_and_files, dataset)
            written[rank] = [file.last_modified for file in filenames_and_files]
            parameter_data.append(period_df.with_columns(pl.lit(rank, dtype=pl.UInt8).alias(_PERIOD_RANK)))

        if parameter_data:
            # held again where a later listing or a file that is not there gave it back: the frames are read now
            start_reading()
        try:
            parameter_df = pl.concat(parameter_data, how="align")
        except ValueError:
            return pl.DataFrame()

        # `how="align"` orders the rows by the columns it aligns them on, so the rank has to be carried as a column
        # and sorted on for `keep="first"` to take the historical record rather than whichever sorts first
        parameter_df = parameter_df.sort(_PERIOD_RANK, maintain_order=True).unique(subset=["timestamp"], keep="first")
        # the in-memory engine on purpose: polars 2 collects with the streaming engine by default, which took
        # the parse and full join of the hourly radiation of one station 6 times as long (GH-2781)
        result = parameter_df.collect(engine="in-memory", background=False)
        if not isinstance(result, pl.DataFrame):
            msg = "Expected DataFrame, got InProcessQuery"
            raise TypeError(msg)

        # the file of a period whose rows were all dropped for another's, or lie outside the window, is not what the
        # answer was read from
        self._note_written_of_periods_with_rows(result, written, dataset, _PERIOD_RANK)
        df = self._tidy_up_df(result.drop(_PERIOD_RANK))
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`), and so is the number:
        # the value is still the text of the file, which the core reads and counts where it is none. The stamp is the
        # UTC the parser made it
        return df.select("parameter", "timestamp", "value", "quality_flags")

    @staticmethod
    def _tidy_up_df(df: pl.DataFrame) -> pl.DataFrame:
        """Tidy up the DataFrame by dropping unnecessary columns and renaming columns."""
        names = [name for name in df.collect_schema().names() if not name.endswith(RAW_SUFFIX)]
        q_col_list = list(filter(lambda x: x.startswith(("qn", "qualitaet")), names))
        q_col = q_col_list[0] if q_col_list else None
        id_vars = ["station_id", "timestamp"]
        if q_col is not None:
            id_vars = [*id_vars, q_col]
        on = [col for col in names[2:] if not col.startswith(("qn", "qualitaet"))]

        long = unpivot_with_raw(df, index=id_vars, on=on).rename({q_col: "quality_flags"} if q_col else {})
        # the flag of a reading is kept where there is a reading or a sentinel, whose text follows it (`500,raw:-999`)
        has_value_or_sentinel = pl.col("value").is_not_null() | pl.col("raw").is_not_null()
        flags = (
            pl.when(has_value_or_sentinel).then(join_quality_flags(pl.col("quality_flags"), raw=pl.col("raw")))
            if q_col
            else pl.when(has_value_or_sentinel).then(join_quality_flags(None, raw=pl.col("raw")))
        )
        return long.with_columns(flags.alias("quality_flags")).drop("raw")


@dataclass(kw_only=True)
class DwdDerivedRequest(TimeseriesRequest):
    """Request class for dwd derived data.

    The months that are fetched are the UTC calendar months from the one the start falls in to the one
    the end falls in. A monthly value is stamped with the first day of its month at 00:00 UTC, and only
    the stamps within start and end are returned.
    """

    metadata = DwdDerivedMetadata
    _values = DwdDerivedValues
    _selects_by_period = True
    # its stations are the 100000 postal codes, ids and no position (`_get_raw_station_data_from_plz_generator`): a
    # search by place says so (`positions-unavailable`); the other datasets' stations have one
    _datasets_without_positions = frozenset({"monthly/climate_correction_factor"})
    # and no name either: they are found by their id alone
    _datasets_without_names = frozenset({"monthly/climate_correction_factor"})

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],  # noqa: ARG002
        now: dt.datetime,
    ) -> int:
        """Estimate what the files of a station hold: the whole record, every column (GH-4997).

        Measured, peak over idle: 45 hourly years of radiation about 390 MB, 35 daily years of soil temperature about
        140 MB. The monthly and technical datasets are small.
        """
        rows = 0.0
        for read in reads:
            dataset = read.parameters[0].dataset
            # the files of `recent` alone hold about a year and a half
            at_most = 45 if Period.HISTORICAL in self._periods_of(dataset) else 2
            if dataset.resolution.value == Resolution.HOURLY:
                rows += read.years(now, at_most=at_most) * 9000
            elif dataset.resolution.value == Resolution.DAILY:
                rows += read.years(now, at_most=at_most) * 4000
        return round(rows)

    def _recent_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:
        """Give no span for the monthly datasets, whose recent directories hold years.

        The heating and cooling degrees reach back to 2018, the correction factor to 2019, and a monthly estimate is
        small whatever the span.
        """
        return None if dataset.resolution.value == Resolution.MONTHLY else super()._recent_span_of(dataset)

    @staticmethod
    def _process_dataframe_to_expected_format(
        stations_data: pl.LazyFrame,
        dataset: DatasetModel,
    ) -> pl.LazyFrame:
        """Process station data to the expected format.

        :param stations_data: Data to be processed
        :param dataset: Dataset to which input data belongs
        :return: Processed DataFrame
        """
        stations_data = stations_data.with_columns(
            pl.lit(dataset.resolution.name, dtype=pl.String).alias("resolution"),
            pl.lit(dataset.name, dtype=pl.String).alias("dataset"),
        )

        return stations_data.sort(by=["station_id"], maintain_order=True)

    @remembering_empty_directories
    def _all(self) -> pl.LazyFrame:
        """Fetch station data for the given request.

        :return: Fetched station data.
        """
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        datasets = []
        for parameter in self.parameters:
            if isinstance(parameter, ParameterModel) and parameter.dataset not in datasets:
                datasets.append(parameter.dataset)
        stations = []
        # the directories this lookup went without, for a station that is not found (`_lookup_gaps`)
        gaps: dict[str, ListingGap] = {}
        self._gaps_of_lookup = gaps
        for dataset in datasets:
            file_ids: set[str] = set()
            listed_ids: set[str] = set()
            # An empty period set means the interval reaches no release at all; the stations
            # themselves do not depend on that, so discovery reads every period the dataset has
            # and the values stay empty, rather than the request reporting no stations
            periods = set(dataset.periods) & cast("set[Period]", self.periods) if self.periods else dataset.periods
            # newest period first, so the `keep="first"` below settles a station on the most current
            # of its descriptions. Period is orderable; `reversed(list(...))` over a set left the
            # winner to the set's own iteration order, which varies from one interpreter run to the next
            skipped: dict[str, list[Period]] = {}
            for period in sorted(periods, reverse=True):
                df = create_meta_index_for_climate_derived(dataset, settings)
                df = self._process_dataframe_to_expected_format(df, dataset)
                try:
                    file_index = create_file_index_for_climate_derived(dataset, period, settings)
                except EmptyListingError as e:
                    # a directory that came back empty or missing costs the stations that only it lists, which the
                    # warning below says, as for `dwd/observation`; an outage is raised by the listing
                    log.info("No files listed at %s for %s/%s, skipping.", e.url, dataset.name, period.name)
                    skipped.setdefault(directory := directory_of(e.url), []).append(period)
                    gaps[directory] = ListingGap(EMPTY_LISTING)
                    continue
                if dataset not in TECHNICAL_DATASETS:
                    file_index_ids = file_index.select(pl.col("station_id")).unique().collect(background=False)
                    df = df.join(
                        other=file_index_ids.lazy(),
                        on=["station_id"],
                        how="inner",
                        maintain_order="left",
                    ).collect(background=False)
                    # a station with files and no line in the description is dropped by the join (GH-3258)
                    file_ids.update(file_index_ids.get_column("station_id"))
                    listed_ids.update(df.get_column("station_id"))
                    df = df.lazy()

                stations.append(df)
            warn_skipped_listings(f"{dataset.resolution.name}/{dataset.name}", skipped)
            # of the periods asked for, a station may be listed by one that is not: it is told for all of them only
            if set(periods) == set(dataset.periods):
                warn_files_without_description(
                    "dwd/derived", f"{dataset.resolution.name}/{dataset.name}", file_ids, listed_ids
                )
        try:
            # the lists of the datasets do not have the same columns (the soil list has no dates, the postal codes of
            # the correction factor have a station id and nothing else), the core fills in what is missing
            stations_df = pl.concat(stations, how="diagonal_relaxed")
        except ValueError:
            return pl.LazyFrame()
        # both steps keep the order the rows came in, which is the order the request names its datasets in: a station
        # of two datasets has two rows, and neither `unique` nor a sort on the id alone says which comes first, so the
        # rows came in a different order from one request to the next (GH-3551)
        stations_df = stations_df.unique(
            subset=["resolution", "dataset", "station_id"], keep="first", maintain_order=True
        )
        stations_df = stations_df.sort(by=[pl.col("station_id").cast(int)], maintain_order=True)
        return self._with_wmo_id(stations_df, datasets, settings)

    @staticmethod
    def _with_wmo_id(stations: pl.LazyFrame, datasets: list[DatasetModel], settings: Settings) -> pl.LazyFrame:
        """Give the stations of the datasets with DWD's station ids their WMO number and WIGOS id, the others none.

        The number is DWD's Stationslexikon's for a DWD station id (`with_wmo_id`, which `dwd/observation` uses, with
        its warning where the page cannot be read; GH-4162), and the WIGOS id is WMO's OSCAR/Surface's
        (`with_oscar_wigos_id`, with its warning `wigos-ids-unavailable`; GH-4074). The ids of the other datasets are
        none of those, so a number found for one would be another station's: it stays null, and a request for them
        reads neither.
        """
        names = {dataset.name for dataset in datasets if dataset in DWD_STATION_ID_DATASETS}
        # a list without a station has no id to give, and the core raises for it, naming its own files (GH-5360)
        if not names or stations.limit(1).collect(background=False).is_empty():
            return stations
        # the same for the WIGOS id, which WMO's OSCAR/Surface has for the stations whose DWD id is the local part of
        # one (`with_oscar_wigos_id`, GH-4074)
        enriched = with_oscar_wigos_id(with_wmo_id(stations, settings), settings, DWD_DERIVED_WIGOS_SCHEME)
        in_the_datasets = pl.col("dataset").is_in(sorted(names))
        return enriched.with_columns(
            pl.when(in_the_datasets).then(pl.col("wmo_id")).alias("wmo_id"),
            pl.when(in_the_datasets).then(pl.col("wigos_id")).alias("wigos_id"),
        )
