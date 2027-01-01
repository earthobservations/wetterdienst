# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD observation data provider."""

from __future__ import annotations

import datetime as dt
import functools
import logging
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, NamedTuple, cast
from zoneinfo import ZoneInfo

import polars as pl
import portion
from portion import Interval

from wetterdienst.exceptions import DownloadError, MetaFileNotFoundError, RequestError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.history import (
    History,
    TimeseriesHistory,
    _DeviceHistory,
    _GeographyHistory,
    _MissingDataHistory,
    _NameHistory,
    _ParameterHistory,
)
from wetterdienst.model.judge import plan_for, runs_read_alike
from wetterdienst.model.listing_gap import ListingGap
from wetterdienst.model.metadata import DatasetModel, ParameterModel, ParameterSearch
from wetterdienst.model.oscar import with_oscar_wigos_id
from wetterdienst.model.quality_flags import RAW_SUFFIX, join_quality_flags, raw_column
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues, declared_names_of, grouped_read
from wetterdienst.provider.dwd.coverage import warn_files_without_description
from wetterdienst.provider.dwd.expiry import expiries_of
from wetterdienst.provider.dwd.observation.download import (
    MEZ_BY_COMPARISON,
    download_climate_observations_data,
)
from wetterdienst.provider.dwd.observation.fileindex import (
    EMPTY_LISTING,
    NO_DESCRIPTION,
    DescriptionFileMissingError,
    EmptyListingError,
    _build_url_from_dataset_and_period,
    _create_file_index_for_1minute_or_5minute_historical_precipitation_metadata,
    _create_file_index_for_dwd_server,
    _meta_data_url,
    create_file_index_for_climate_observations,
    create_file_list_for_climate_observations,
    directory_of,
    file_index_of_station,
    one_memory_of_empty_directories,
    remembering_empty_directories,
    warn_skipped_listings,
)
from wetterdienst.provider.dwd.observation.local_mean_time_blocks import ZONE_LOCAL_MEAN_TIME
from wetterdienst.provider.dwd.observation.metadata import (
    DWD_URBAN_DATASETS,
    DWD_URBAN_DATASETS_WITHOUT_PERIOD_DIRECTORIES,
    HIGH_RESOLUTIONS,
    DwdObservationMetadata,
)
from wetterdienst.provider.dwd.observation.metaindex import (
    create_meta_index_for_climate_observations,
)
from wetterdienst.provider.dwd.observation.mez_blocks import ZONE_MEZ, ZONE_MEZ_BATCH
from wetterdienst.provider.dwd.observation.parser import (
    LOCAL_MEAN_TIME_PREFIX,
    MEZ_BATCH_PREFIX,
    MEZ_MD_PREFIX,
    WOZ_COLUMN,
    WindowCut,
    local_mean_time_column,
    mez_batch_column,
    mez_md_column,
    parse_climate_observations_data,
    window_cut,
)
from wetterdienst.provider.dwd.observation.stationslexikon import with_wmo_id
from wetterdienst.provider.dwd.observation.wigos import DWD_WIGOS_SCHEME
from wetterdienst.settings import Settings
from wetterdienst.util.archive import open_zip
from wetterdienst.util.enumeration import parse_enumeration_from_template
from wetterdienst.util.network import File, download_file
from wetterdienst.util.python import to_list
from wetterdienst.util.response_warnings import FILE_SKIPPED, SkipCause, note_skipped_download, warn_response

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from contextlib import AbstractContextManager

    from fsspec.implementations.zip import ZipFileSystem

    from wetterdienst.model.group_statistics import StatisticsRun
    from wetterdienst.model.result import HistoryResult, StationsResult, ValuesResult
    from wetterdienst.model.row_selection import RowSelection
log = logging.getLogger(__name__)

# Where two periods report the same timestamp, the historical record is the one carrying the final
# quality marks, so it wins -- see the ordering rationale in `Period`'s own docstring. The periods
# are read oldest first, so their read order is that precedence; it rides through the concatenation
# as a column under this name and is dropped again straight after.
_PERIOD_RANK = "period_rank"
# the order in which a row is kept where two rows of a parameter have the same stamp once the shifted ones are moved to
# UTC (smallest first), in the frame of `_tidy_up_df` only: see there
_SHIFTED = "shift_order"
# whether a row holds a value in any parameter, which settles a stamp that is listed twice, in the frame of the
# collection only (GH-2996)
_HAS_VALUE = "has_value"


def _is_value_column(column: str) -> bool:
    """Say whether a column of a period's frame is a parameter, not the quality, a sentinel's text or a mark."""
    return not (
        column.endswith(RAW_SUFFIX)
        or column in (WOZ_COLUMN, _PERIOD_RANK)
        or column.startswith((MEZ_MD_PREFIX, MEZ_BATCH_PREFIX, LOCAL_MEAN_TIME_PREFIX, "qn", "qualitaet"))
    )


def _span_periods(stations: pl.LazyFrame) -> pl.LazyFrame:
    """Give each row of a station the dates that the lists of all the periods read give it together (GH-5033).

    ``stations`` holds a row for each period that lists a station in a dataset, the newest period first. The row kept
    is that one, whose name, position, elevation and region are the newest; its dates are of the whole record the
    lookup reads, as the lists of a period state their own: the `recent` list of the 5 minute precipitation begins
    station 00554 in 2015, the `historical` one in 1994, and a window in 2000 would leave the station out.

    - `start_timestamp` is the earliest that any of the rows gives.
    - `end_timestamp` is the latest that any of them gives, but null where the newest list gives none. A null is a
      list that leaves the date out (the climate_urban ones do, for stations that report today: the `now` list of the
      urban pressure, 2026-12-24), never a station marked as running, whose end is a date; and a list that states
      nothing is not overruled by an older one, whose end is older than the files of the newest period.
    """
    keys = ["resolution", "dataset", "station_id"]
    return stations.with_columns(
        pl.col("start_timestamp").min().over(keys),
        pl.when(pl.col("end_timestamp").first().over(keys).is_not_null()).then(
            pl.col("end_timestamp").max().over(keys)
        ),
    )


def _rows_before_footer(lines: list[str]) -> list[str]:
    """Give the rows of a history section: up to the `generiert:` footer if there is one, without empty lines.

    DWD ends its metadata files with `generiert: <date> -- Deutscher Wetterdienst --`, so a slice that drops the last
    line works until a file has no footer, when it drops the last row (GH-4034).
    """
    rows = []
    for line in lines:
        if line.startswith("generiert:"):
            break
        if line.strip():
            rows.append(line)
    return rows


def _in_spans(
    df: pl.DataFrame, spans_by_station: Iterable[tuple[str, tuple[tuple[dt.datetime, dt.datetime], ...]]]
) -> list[pl.Expr]:
    """Say, per span of the stations of the frame, which stamps (as written) lie in it, both ends included.

    Only the stations the frame holds: the table of the blocks that are MEZ in the values has 26 of them, and a frame
    is one station's.
    """
    stations = set(df.get_column("station_id").cast(pl.Int64, strict=False).drop_nulls().unique().to_list())
    return [
        (pl.col("station_id").cast(pl.Int64, strict=False) == int(station))
        & pl.col("timestamp").is_between(first, last, closed="both")
        for station, spans in spans_by_station
        if int(station) in stations
        for first, last in spans
    ]


class DwdObservationValues(TimeseriesValues):
    """Values class for DWD observation data."""

    @remembering_empty_directories
    def _walk(self, selection: RowSelection | None, statistics: StatisticsRun | None = None) -> Iterator[ValuesResult]:
        """Walk the stations, listing a directory that is found empty once for the walk (GH-3819)."""
        yield from super()._walk(selection, statistics)

    def _walk_memory(self) -> AbstractContextManager[None]:
        return one_memory_of_empty_directories()

    def _zero_direction_is_no_bearing(self) -> pl.Expr:
        """Have the hourly directions of 0 that are no calm alone stay with `missing-value-marker` (GH-3696).

        The synoptic wind's `DD=00` is the code of a variable ("umlaufend") or calm wind, which the file does not tell
        apart, and the 0 of the hourly urban wind is neither a calm nor north (`NO_DIRECTION_CODE_PARAMETERS`).
        """
        return self._rows_of(
            DwdObservationMetadata.hourly.wind_synoptic.wind_direction,
            DwdObservationMetadata.hourly.urban_wind.wind_direction_mean,
        )

    def _periods_and_date_ranges(
        self, station_id: str, dataset: DatasetModel, settings: Settings
    ) -> list[tuple[Period, list[str] | None]]:
        """Give the periods to read of a station's dataset, oldest first, each with the date ranges of its files.

        Oldest first, so that the rank taken from this order is the precedence the overlaps are settled on. Iterating
        the set directly left the order to the set's own, which varies from one interpreter run to the next.
        """
        stations = cast("DwdObservationRequest", self._sr.request)
        periods_and_date_ranges: list[tuple[Period, list[str] | None]] = []
        for period in sorted(stations._periods_of(dataset)):  # noqa: SLF001
            if dataset.resolution.value in HIGH_RESOLUTIONS and period == Period.HISTORICAL:
                try:
                    date_ranges = self._get_historical_date_ranges(
                        station_id,
                        dataset,
                        settings,
                    )
                except EmptyListingError as e:
                    # the directory came back empty or missing: the period has no file to read. The lookup of the
                    # stations tells the directory (`file-skipped`), and this tells the station
                    log.info(f"No files listed at {e.url} for {dataset.name}/{station_id}. Period will be skipped.")
                    note_skipped_download(SkipCause.EMPTY_DIRECTORY)
                    continue
                periods_and_date_ranges.append((period, date_ranges))
            else:
                periods_and_date_ranges.append((period, None))
        return periods_and_date_ranges

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the archives of the station, which `download_climate_observations_data` downloads (GH-3454)."""
        settings = cast("Settings", self._sr.request.settings)
        urls: list[str] = []
        ttls: dict[str, CacheExpiry] = {}
        for dataset in datasets:
            for period, date_ranges in self._periods_and_date_ranges(station_id, dataset, settings):
                if period in dataset.periods:
                    try:
                        of_period = create_file_list_for_climate_observations(
                            station_id, dataset, period, settings, date_ranges
                        ).to_list()
                    except EmptyListingError:
                        # as the collection skips the period; the files ahead are only a head start
                        continue
                    urls += of_period
                    # the expiry of the period, as `download_climate_observations_data` downloads them with (GH-3929)
                    ttls |= expiries_of(of_period, period)
        return FilesAhead(urls=urls, ttl=CacheExpiry.FIVE_MINUTES, ttls=ttls)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        """Collect station data for a given dataset."""
        from wetterdienst.model.metadata import DatasetModel as _DatasetModel  # noqa: PLC0415

        # Normalize parameter_or_dataset to a DatasetModel for uniform access below.
        if isinstance(parameter_or_dataset, _DatasetModel):
            dataset = parameter_or_dataset
        else:
            dataset = parameter_or_dataset.dataset
        # the files hold every parameter of the dataset in one frame with the flags beside them, and the tidy-up of a
        # parameter costs about as much as its share of it (`_tidy_up_df`): the parameters nobody asked for are left
        # out of it (GH-4676)
        read = grouped_read() if isinstance(parameter_or_dataset, _DatasetModel) else None
        return self._collect_dataset(station_id, dataset, read)

    def _collect_dataset(
        self, station_id: str, dataset: DatasetModel, read: Collection[str] | None = None
    ) -> pl.DataFrame:
        """Collect the rows of a dataset, of the parameters ``read`` only if they are named, else of every one."""
        stations = cast("DwdObservationRequest", self._sr.request)
        settings = cast("Settings", stations.settings)
        periods_and_date_ranges = self._periods_and_date_ranges(station_id, dataset, settings)
        interval = stations._interval  # noqa: SLF001
        window = (interval.lower, interval.upper) if interval else None
        # only the years the window needs are read of the files, which the checks of the core judge as they judge the
        # whole record (GH-5021); where they would not, the files are read again, whole
        cut = window_cut(dataset, window)
        downloads: list[tuple[int, Period, list[File]]] = []
        parsed: list[pl.LazyFrame] = []
        # when DWD wrote the archives each period read (the `Last-Modified` of their download), by the rank of the
        # period: noted below for the periods whose rows are in the answer (GH-2567)
        written: dict[int, list[dt.datetime | None]] = {}
        for rank, (period, date_ranges) in enumerate(periods_and_date_ranges):
            if period not in dataset.periods:
                log.info(f"Skipping period {period} for {dataset.name}.")
                continue
            dataset_identifier = f"{dataset.resolution.value.name}/{dataset.name}/{station_id}/{period.value}"
            log.info(f"Acquiring observation data for {dataset_identifier}.")
            try:
                remote_files = create_file_list_for_climate_observations(
                    station_id,
                    dataset,
                    period,
                    settings,
                    date_ranges,
                )
            except EmptyListingError as e:
                # as above: the directory has no file to read, and the station is named by `file-skipped`
                log.info(f"No files listed at {e.url} for {dataset_identifier}. Period will be skipped.")
                note_skipped_download(SkipCause.EMPTY_DIRECTORY)
                continue
            if remote_files.is_empty():
                log.info(f"No files found for {dataset_identifier}. Station will be skipped.")
                continue
            filenames_and_files = download_climate_observations_data(remote_files, settings, dataset, period)
            if not filenames_and_files:
                log.info(f"No data downloaded for {dataset_identifier}. Skipping period.")
                continue
            written[rank] = [file.last_modified for file in filenames_and_files]
            downloads.append((rank, period, filenames_and_files))
            # parsed before the next period is downloaded: a file the parser cannot read is then the only one taken
            # from the cache, and its copy is dropped (GH-4957)
            parsed.append(self._parse_period(downloads[-1], dataset, window, cut))
        result = self._merge_periods(parsed)
        if result is None:
            return pl.DataFrame()
        df = self._tidy_up_read(result, dataset, read)
        if (
            window is not None
            and cut is not None
            and df is not None
            and not self._cut_reads_alike(df, dataset, window, cut)
        ):
            log.info(
                f"The rows read for the window do not tell the checks of {dataset.name}/{station_id}: reading all."
            )
            whole = [self._parse_period(download, dataset, window, None) for download in downloads]
            result = cast("pl.DataFrame", self._merge_periods(whole))
            df = self._tidy_up_read(result, dataset, read)
        # after the periods have settled the stamps they share: the archive of a period whose rows were all dropped for
        # another's, or lie outside the window, is not what the answer was read from
        self._note_written_of_periods_with_rows(result, written, dataset, _PERIOD_RANK)
        if df is None:
            return pl.DataFrame()
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`), and so is the number:
        # the value is the text of the file (the parser maps the sentinels and decodes the letters, it does not
        # cast), which the core reads and counts where it is none. The stamp is the UTC the parser made it, shifted
        # in `_tidy_up_df` where the archive writes another zone
        return df.select("parameter", "timestamp", "value", "quality_flags")

    def _tidy_up_read(
        self, result: pl.DataFrame, dataset: DatasetModel, read: Collection[str] | None
    ) -> pl.DataFrame | None:
        """Make the rows of the merged periods, of the parameters ``read`` only if they are named; None without any."""
        result = result.drop(_PERIOD_RANK, _HAS_VALUE)
        if read is None:
            return self._tidy_up_df(result)
        # the columns of the parameters that are read, as the core names them (`declared_names_of`: a column in another
        # casing than the metadata's is the parameter it declares); the others are no rows of the answer
        columns = [column for column in result.columns[2:] if _is_value_column(column)]
        declared = declared_names_of(columns, dataset)
        wanted = {column for column in columns if declared.get(column, column) in read}
        if not wanted:
            return None
        return self._tidy_up_df(result, wanted)

    @staticmethod
    def _cut_reads_alike(
        df: pl.DataFrame,
        dataset: DatasetModel,
        window: tuple[dt.datetime, dt.datetime],
        cut: WindowCut,
    ) -> bool:
        """Tell whether the checks judge the rows of a window in the cut frame as in the whole one (`runs_read_alike`).

        ``df`` is the tidied frame, whose stamps are those the core judges. A parameter is named as the core names it
        (`declared_names_of`).
        """
        declared = declared_names_of(df.get_column("parameter").unique().to_list(), dataset)
        lower, upper = window
        # an end of the calendar is as open a side as none
        margin = dt.timedelta(days=2)
        return runs_read_alike(
            df.select(pl.col("parameter").replace(declared), "timestamp", "value"),
            plan_for("dwd/observation", dataset),
            years=cut.years,
            near=(
                max(lower, dt.datetime.min.replace(tzinfo=dt.UTC) + margin).astimezone(dt.UTC) - margin,
                min(upper, dt.datetime.max.replace(tzinfo=dt.UTC) - margin).astimezone(dt.UTC) + margin,
            ),
        )

    @staticmethod
    def _parse_period(
        download: tuple[int, Period, list[File]],
        dataset: DatasetModel,
        window: tuple[dt.datetime, dt.datetime] | None,
        cut: WindowCut | None,
    ) -> pl.LazyFrame:
        """Parse the files of a period, each row with the rank of the period in `_PERIOD_RANK`."""
        rank, period, files = download
        frame = parse_climate_observations_data(files, dataset, period, window, cut)
        return frame.with_columns(pl.lit(rank, dtype=pl.UInt8).alias(_PERIOD_RANK))

    @staticmethod
    def _merge_periods(parameter_data: list[pl.LazyFrame]) -> pl.DataFrame | None:
        """Make one wide frame of the frames of the periods, None where there are none.

        The stamps two periods share are settled.
        """
        try:
            parameter_df = pl.concat(parameter_data, how="align")
        except ValueError:
            return None
        # Where the periods overlap -- as historical, recent and now do for a 10 minute dataset --
        # settle each timestamp on the quality-marked historical record. The rank has to be carried
        # as a column and sorted on: `how="align"` orders the rows by the columns it aligns them on,
        # so `keep="first"` alone would take whichever record sorts first on its values, which is a
        # null wherever one period is missing a measurement the other has.
        #
        # Only on the rank, and stably: a duplicate timestamp *within* one period -- the 1 minute
        # precipitation events share their boundary minutes -- has to keep being settled the way it
        # was, not resorted.
        #
        # A stamp that a file lists twice, one row the reading and the other a placeholder with no value in any
        # parameter (03086, 1999-08-04 10:00 to 1999-12-31 23:50 MEZ: 1002 stamps, `-999` in RWS_10 and an empty
        # RWS_IND_10), goes to the row that has a value, whichever comes first (GH-2996). Two rows with a value, or
        # two without, are left as they were.
        value_columns = [column for column in parameter_df.collect_schema().names()[2:] if _is_value_column(column)]
        parameter_df = parameter_df.with_columns(
            pl.any_horizontal(pl.col(column).is_not_null() for column in value_columns).alias(_HAS_VALUE)
        )
        parameter_df = parameter_df.sort([_PERIOD_RANK, _HAS_VALUE], descending=[False, True], maintain_order=True)
        parameter_df = parameter_df.unique(subset=["timestamp"], keep="first")
        # the in-memory engine on purpose: polars 2 collects with the streaming engine by default, which is
        # slower here. Measured with polars 2.0.0 (benchmarks/dwd_observation_minute_1_precipitation.py, ten
        # stations): the `datetime_ranges` + `explode` of the historical 1 minute precipitation takes 2.2 times
        # as long, and the whole values run of the recent files 1.2 to 1.4 times, though the parse of those
        # files alone is 2.3 times faster on streaming
        result = parameter_df.collect(engine="in-memory", background=False)
        if not isinstance(result, pl.DataFrame):
            msg = "Expected DataFrame from collect()"
            raise TypeError(msg)
        return result

    @staticmethod
    def _tidy_up_df(df: pl.DataFrame, only: Collection[str] | None = None) -> pl.DataFrame:
        """Tidy up the DataFrame by dropping unnecessary columns and renaming columns.

        Where ``only`` is given, only the columns it names are made rows: each parameter is tidied up on its own (the
        quality column is the last one before it, whether or not the parameters between are made rows), so leaving a
        column out leaves the rows and the flags of the others as they are (GH-4676).
        """
        data = []
        series_quality = pl.Series()
        for column in df.columns[2:]:
            if (
                column.endswith(RAW_SUFFIX)
                or column == WOZ_COLUMN
                or column.startswith((MEZ_MD_PREFIX, MEZ_BATCH_PREFIX, LOCAL_MEAN_TIME_PREFIX))
            ):
                continue
            if column.startswith(("qn", "qualitaet")):
                series_quality = df.get_column(column)
            elif only is not None and column not in only:
                continue
            else:
                # the stamps of the rows of a period in true solar time are flagged `zone:woz` (GH-2816), those of a
                # period the archive calls MEZ (MD), the soil periods of the eMD archive and the air temperature
                # stamps of `MEZ_BY_COMPARISON` are shifted to UTC and flagged `zone:mez` (GH-2709, GH-3029), those of
                # the 1973-01 to 1975-12 batch of the table of GH-3776 `zone:mez-1973-75`, and those of the months of
                # the table of GH-3910 whose stamps are mean local time `zone:mez-local-mean-time` (shifted all the
                # same)
                shifted = (
                    pl.col(mez_md_column(column)).fill_null(value=False)
                    if mez_md_column(column) in df.columns
                    else pl.lit(value=False)
                )
                zone = pl.lit(None, pl.String)
                if WOZ_COLUMN in df.columns:
                    zone = pl.when(pl.col(WOZ_COLUMN)).then(pl.lit("woz")).otherwise(zone)
                zone = pl.when(shifted).then(pl.lit(ZONE_MEZ)).otherwise(zone)
                if mez_batch_column(column) in df.columns:
                    zone = (
                        pl.when(shifted & pl.col(mez_batch_column(column)).fill_null(value=False))
                        .then(pl.lit(ZONE_MEZ_BATCH))
                        .otherwise(zone)
                    )
                if local_mean_time_column(column) in df.columns:
                    zone = (
                        pl.when(shifted & pl.col(local_mean_time_column(column)).fill_null(value=False))
                        .then(pl.lit(ZONE_LOCAL_MEAN_TIME))
                        .otherwise(zone)
                    )
                zone = zone.alias("zone")
                # a shifted row of a block `MEZ_BY_COMPARISON` names is kept before the row that was not moved, the
                # row of every other shifted period after it
                compared = _in_spans(
                    df, ((station, parameters.get(column, ())) for station, parameters in MEZ_BY_COMPARISON.items())
                )
                shift_order = (
                    pl.when(shifted & pl.any_horizontal(compared))
                    .then(pl.lit(0))
                    .when(~shifted)
                    .then(pl.lit(1))
                    .otherwise(pl.lit(2))
                    if compared
                    else pl.when(shifted).then(pl.lit(2)).otherwise(pl.lit(1))
                )
                df_parameter = df.select(
                    "station_id",
                    pl.when(shifted)
                    .then(pl.col("timestamp") - pl.duration(hours=1))
                    .otherwise(pl.col("timestamp"))
                    .alias("timestamp"),
                    pl.lit(column, dtype=pl.String).alias("parameter"),
                    pl.col(column).alias("value"),
                    series_quality.alias("quality_flags"),
                    zone,
                    # the text of the sentinel the parser mapped to null, if it did
                    (pl.col(raw_column(column)) if raw_column(column) in df.columns else pl.lit(None, pl.String)).alias(
                        "raw"
                    ),
                    shift_order.alias(_SHIFTED),
                )
                if mez_md_column(column) in df.columns:
                    # a stamp the shift moves onto one that is there already (at the start of a MEZ span: 30 stamps at
                    # 26 of the 80 MD stations, 28 hold the same value on both) goes: the row that was not moved is
                    # kept. In a block of `MEZ_BY_COMPARISON` it is the row that was moved (Nürnberg 1986-01-01 01,
                    # -6.6, the report of 00 UTC in ISD, against the stamp 00, -7.0, which equals none; Diepholz
                    # 1995-02-01 00, the humidity 72 against 68)
                    df_parameter = (
                        df_parameter.sort(_SHIFTED, maintain_order=True)
                        .unique(subset=["station_id", "timestamp"], keep="first", maintain_order=True)
                        .sort("timestamp", maintain_order=True)
                    )
                data.append(df_parameter.drop(_SHIFTED))
        df = pl.concat(data)
        # QN as DWD writes it, "3": the flag of a reading is kept only where there is a reading or a sentinel, whose
        # text follows it (`3,raw:-999`)
        return df.with_columns(
            pl.when(pl.col("value").is_not_null() | pl.col("raw").is_not_null())
            .then(join_quality_flags(pl.col("quality_flags"), zone=pl.col("zone"), raw=pl.col("raw")))
            .alias("quality_flags")
        ).drop("raw", "zone")

    def _get_historical_date_ranges(
        self,
        station_id: str,
        dataset: DatasetModel,
        settings: Settings,
    ) -> list[str]:
        """Get historical date ranges for a given station id and dataset."""
        file_index = file_index_of_station(station_id, dataset, Period.HISTORICAL, settings).lazy()
        # The request interval may be None, if no start and end date
        # is given but rather the entire available data is queried.
        # In this case the interval should overlap with all files
        from typing import cast  # noqa: PLC0415

        interval = cast("DwdObservationRequest", self._sr.request)._interval  # noqa: SLF001
        start_date_min, end_date_max = (interval and (interval.lower, interval.upper)) or (None, None)
        if start_date_min and end_date_max:
            # the interval is in the zone of the network, the bounds of the files are UTC
            start_date_min, end_date_max = start_date_min.astimezone(dt.UTC), end_date_max.astimezone(dt.UTC)
            # a file covers [start_timestamp, end_timestamp) and the request [start, end], both ends in
            # UTC: a request that ends at the first stamp of a file needs that file
            file_index = file_index.filter(
                pl.col("station_id").eq(station_id)
                & pl.col("start_timestamp").gt(end_date_max).not_()
                & pl.col("end_timestamp").le(start_date_min).not_(),
            )
        result = file_index.collect(background=False)
        if not isinstance(result, pl.DataFrame):
            msg = "Expected DataFrame from collect()"
            raise TypeError(msg)
        return result.get_column("date_range").to_list()


#: how many stations the `file-skipped` warning of a history lists, as the one of the values does
_MAX_STATIONS_LISTED = 10


class _ArchiveHistories(NamedTuple):
    """The five histories one historical archive of a station holds."""

    name: _NameHistory
    parameter: list[_ParameterHistory]
    device: list[_DeviceHistory]
    geography: list[_GeographyHistory]
    missing_data: _MissingDataHistory


@dataclass
class DwdObservationHistory(TimeseriesHistory):
    """History class for DWD observation data.

    A station that has no historical file in a dataset (DWD lists only the stations that have one, and a station that
    began lately has only `recent`) has no history of it, and says so with nothing but a log line: that is the source's
    answer. A directory that DWD's server lists as empty or not there is not: every station of it would be missing, so
    the answer is partial, and `query` ends with a `file-skipped` warning that names the directory, once for each.
    Which directory is read depends on the dataset, and the warning names the one that was listed (the path below
    `observations_germany/`): the `meta_data` directory of a 1, 5 or 10 minute dataset that is not urban, the
    `historical` directory of most others, the directory of the dataset itself for the solar datasets, which have no
    period directories, and the `recent` directory of an urban dataset without one. Where the history read the directory
    the warning names the stations that asked for the dataset.

    The lookup of the stations lists directories first: the `historical` one of the dataset (and its `recent` and `now`
    ones). A directory of those that comes back empty is skipped there, for every request (`DwdObservationRequest._all`,
    #3819): the stations of the other periods are answered, and a `file-skipped` warning names the directory, the
    dataset and the periods skipped, with no station, since the lookup does not know one. So a history of a station
    found in `recent` whose `historical` directory is empty is told twice, by the lookup and here with the stations
    whose history was not read. A history reads `historical` (a low resolution) or `meta_data` (1, 5 and 10 minutes)
    only, so an empty `recent` directory loses the stations that only it lists and no history of the others. Everything
    else is raised: a connection that cannot be made (`NoInternetError`), a reset, a timeout or a 5xx (`DownloadError`).
    """

    #: the stations whose history was not read for want of a listing, by the directory that came back empty
    _unlisted: dict[str, list[str]] = field(default_factory=dict, init=False, repr=False)

    @remembering_empty_directories
    def query(self) -> Iterator[HistoryResult]:
        """Query the history of the stations, and tell the stations whose dataset has no listing once all are read."""
        self._unlisted = {}
        try:
            yield from super().query()
        finally:
            self._warn_unlisted()

    def _warn_unlisted(self) -> None:
        """Warn that a listing came back empty or missing, once for each directory it was for."""
        for directory, stations in self._unlisted.items():
            many = len(stations) > 1
            listed = ", ".join(stations[:_MAX_STATIONS_LISTED])
            if len(stations) > _MAX_STATIONS_LISTED:
                where = f"{len(stations)} stations, the first {_MAX_STATIONS_LISTED} of them {listed}"
            else:
                where = f"{'stations' if many else 'station'} {listed}"
            warn_response(
                log,
                FILE_SKIPPED,
                f"The listing of the directory {directory} came back empty or missing, so the history of {where} was "
                "not read and is not in the answer, which is partial. Try again later.",
                stations=stations[:_MAX_STATIONS_LISTED],
            )
        self._unlisted = {}

    def _collect_station_history(self, station_id: str, available_datasets: list[DatasetModel]) -> Iterator[History]:
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self._sr.request.settings)
        for dataset in available_datasets:
            dataset_identifier = f"{dataset.resolution.value.name}/{dataset.name}/{station_id}"
            log.info(f"Acquiring station history for {dataset_identifier}.")
            try:
                # climate_urban has no `meta_data` directory beside the periods -- its zips carry the
                # `Metadaten_*.txt` files themselves -- so the urban datasets take the same route as
                # the low resolutions even at 10 minutes
                if dataset.resolution.value in HIGH_RESOLUTIONS and dataset not in DWD_URBAN_DATASETS:
                    file_index = _create_file_index_for_1minute_or_5minute_historical_precipitation_metadata(
                        resolution=dataset.resolution.value.value,
                        dataset=dataset.name_original,
                        settings=settings,
                    )
                else:
                    file_index = create_file_index_for_climate_observations(
                        dataset=dataset,
                        period=Period.HISTORICAL,
                        settings=settings,
                    )
            except FileNotFoundError:
                # the listing of the directory is empty or the directory is not there (a 404, or a page with no
                # links), which is not "this station has no file in it": DWD lists a directory for every station
                # that has files in it. Not the source's answer, so the answer is partial
                log.info(
                    f"No files found for {dataset_identifier} and period {Period.HISTORICAL}. Station will be skipped."
                )
                url = (
                    _meta_data_url(dataset.resolution.value.value, dataset.name_original)
                    if dataset.resolution.value in HIGH_RESOLUTIONS and dataset not in DWD_URBAN_DATASETS
                    else _build_url_from_dataset_and_period(dataset, Period.HISTORICAL)
                )
                self._unlisted.setdefault(directory_of(url), []).append(station_id)
                continue
            result = file_index.filter(pl.col("station_id").eq(station_id)).collect(background=False)
            if not isinstance(result, pl.DataFrame):
                msg = "Expected DataFrame from collect()"
                raise TypeError(msg)
            file_index = result
            if file_index.is_empty():
                log.info(f"No files found for {dataset_identifier}. Station will be skipped.")
                continue

            if dataset.resolution.value == Resolution.SUBDAILY and dataset.name == "wind_extreme":
                # subdaily extreme wind dataset has one file for FX3 and one for FX6
                archives = [
                    self._read_archive(file_url, settings, dataset.resolution.value)
                    for file_url in file_index.get_column("url")
                ]
                yield History(
                    station_id=station_id,
                    resolution=dataset.resolution.name,
                    dataset=dataset.name,
                    name=_NameHistory(
                        station=[station for archive in archives for station in archive.name.station],
                        operator=[operator for archive in archives for operator in archive.name.operator],
                    ),
                    parameter=[ph for archive in archives for ph in archive.parameter],
                    device=[dh for archive in archives for dh in archive.device],
                    geography=[gh for archive in archives for gh in archive.geography],
                    missing_data=_MissingDataHistory(
                        summary=[summary for archive in archives for summary in archive.missing_data.summary],
                        periods=[periods for archive in archives for periods in archive.missing_data.periods],
                    ),
                )
            else:
                if file_index.height > 1:
                    # one historical archive per station is the assumption of this branch. DWD splits
                    # the non-urban 10 minute archives per year, so say which dataset broke it rather
                    # than let `.item()` raise on the shape
                    urls = file_index.get_column("url").to_list()
                    msg = (
                        f"Expected a single historical file for {dataset_identifier}, found "
                        f"{len(urls)}: {', '.join(urls)}"
                    )
                    raise ValueError(msg)
                archive = self._read_archive(file_index.get_column("url").item(), settings, dataset.resolution.value)
                yield History(
                    station_id=station_id,
                    resolution=dataset.resolution.name,
                    dataset=dataset.name,
                    name=archive.name,
                    parameter=archive.parameter,
                    device=archive.device,
                    geography=archive.geography,
                    missing_data=archive.missing_data,
                )

    def _read_archive(self, url: str, settings: Settings, resolution: Resolution) -> _ArchiveHistories:
        """Download one history archive and read the five histories in it."""
        downloaded_file: File = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # a lost connection (GH-2640) or any failed download is raised, not read as an archive
        downloaded_file.raise_if_exception()
        # Use a single ZipFileSystem for all reads from the same file.
        # ZipFileSystem.__del__ closes the underlying BytesIO via
        # self.of.__exit__(), so we must not create a new ZipFileSystem
        # per read_*_history call on the same file.content BytesIO.
        zfs = open_zip(downloaded_file)
        return _ArchiveHistories(
            name=self.read_name_history(zfs),
            parameter=self.read_parameter_history(zfs),
            device=self.read_device_history(zfs),
            geography=self.read_geography_history(zfs),
            missing_data=self.read_missing_data_history(zfs, resolution),
        )

    @staticmethod
    def read_name_history(zfs: ZipFileSystem) -> _NameHistory:
        """Read station name and operator name history from a zip file."""
        # find file
        name_files = zfs.glob("Metadaten_Stationsname_Betreibername_*.txt")
        if not name_files:
            return _NameHistory()
        name_file = cast("str", next(iter(name_files)))
        # DWD writes the file in latin-1 (`Hamburg-Fuhlsb\xfcttel`), where text mode would decode it as UTF-8 and
        # raise on the first umlaut (GH-4021); text mode keeps the newline normalisation, so CRLF reads as LF
        with zfs.open(name_file, "r", encoding="latin-1") as f:
            lines = f.readlines()
        # split by empty line into station name and operator name
        split_index = lines.index("\n")
        # determine which part is station name and which is operator name
        if "Stationsname" in lines[0]:
            station_name_lines = lines[1:split_index]
            operator_name_lines = _rows_before_footer(lines[split_index + 2 :])
        else:
            operator_name_lines = lines[1:split_index]
            station_name_lines = _rows_before_footer(lines[split_index + 2 :])

        station_name_data = []
        for line in station_name_lines:
            parts = line.strip().split(";")
            station_name_data.append(
                {
                    "station_id": parts[0].strip().zfill(5),
                    "station_name": parts[1].strip(),
                    "valid_from": dt.datetime.strptime(parts[2].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                    "valid_to": (
                        dt.datetime.strptime(parts[3].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC"))
                        if parts[3].strip()
                        else None
                    ),
                }
            )
        operator_name_data = []
        for line in operator_name_lines:
            parts = line.strip().split(";")
            operator_name_data.append(
                {
                    "station_id": parts[0].strip().zfill(5),
                    "operator_name": parts[1].strip(),
                    "valid_from": dt.datetime.strptime(parts[2].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                    "valid_to": (
                        dt.datetime.strptime(parts[3].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC"))
                        if parts[3].strip()
                        else None
                    ),
                }
            )
        # Validate dicts into pydantic models to satisfy static typechecker and ensure
        # consistent runtime types (pydantic v2).
        return _NameHistory.model_validate({"station": station_name_data, "operator": operator_name_data})

    @staticmethod
    def read_parameter_history(zfs: ZipFileSystem) -> list[_ParameterHistory]:
        """Read parameter history from file."""
        # find file Metadaten_Parameter_klima_tag_01048.txt, but use glob to be independent of station
        parameter_files = zfs.glob("**/Metadaten_Parameter_*.txt")
        if not parameter_files:
            return []
        parameter_file = cast("str", next(iter(parameter_files)))
        parameter_text = zfs.open(parameter_file).read()
        if isinstance(parameter_text, (bytes, bytearray)):
            text = parameter_text.strip().decode(encoding="latin1")
        else:
            text = parameter_text.strip()
        lines = text.splitlines()
        records = []
        for line in lines[1:]:
            if line.startswith(("Legende:", "generiert:")):
                continue
            parts = line.split(";")
            if len(parts) < 8:
                continue
            record = {
                "station_id": parts[0].strip().zfill(5),
                "valid_from": dt.datetime.strptime(parts[1].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                "valid_to": dt.datetime.strptime(parts[2].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                "station_name": parts[3].strip(),
                "parameter": parts[4].strip(),
                "description": parts[5].strip(),
                "unit": parts[6].strip(),
                "data_source": parts[7].strip(),
                "extra_info": parts[8].strip(),
                "special": parts[9].strip(),
                "literature": parts[10].strip(),
            }
            records.append(record)
        return [_ParameterHistory.model_validate(record) for record in records]

    @staticmethod
    def read_device_history(zfs: ZipFileSystem) -> list[_DeviceHistory]:
        """Read device history from file."""
        # find all Metadaten_Geraete_*.txt files, but use glob to be independent of station
        device_files = zfs.glob("**/Metadaten_Geraete_*.txt")
        records = []
        for device_file in device_files:
            device_text = zfs.open(device_file).read()
            if isinstance(device_text, (bytes, bytearray)):
                text = device_text.strip().decode(encoding="latin1")
            else:
                text = device_text.strip()
            lines = text.splitlines()
            for line in lines[1:]:
                if line.startswith("generiert:"):
                    continue
                parts = line.split(";")
                if len(parts) < 10:
                    continue
                record = {
                    "station_id": parts[0].strip().zfill(5),
                    "station_name": parts[1].strip(),
                    "longitude": parts[2].strip() or None,
                    "latitude": parts[3].strip() or None,
                    "station_elevation": parts[4].strip() or None,
                    "device_height": parts[5].strip() or None,
                    "valid_from": dt.datetime.strptime(parts[6].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                    "valid_to": dt.datetime.strptime(parts[7].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                    "device_type": parts[8].strip(),
                    "method": parts[9].strip(),
                }
                records.append(record)
        return [_DeviceHistory.model_validate(record) for record in records]

    @staticmethod
    def read_geography_history(zfs: ZipFileSystem) -> list[_GeographyHistory]:
        """Read geography history from file."""
        # find all Metadaten_Geographie_*.txt files, but use glob to be independent of station
        geography_files = zfs.glob("**/Metadaten_Geographie_*.txt")
        records = []
        for geography_file in geography_files:
            geography_text = zfs.open(geography_file).read()
            if isinstance(geography_text, (bytes, bytearray)):
                text = geography_text.strip().decode(encoding="latin1")
            else:
                text = geography_text.strip()
            lines = text.splitlines()
            for line in lines[1:]:
                parts = line.split(";")
                if len(parts) < 7:
                    continue
                record = {
                    "station_id": parts[0].strip().zfill(5),
                    "station_elevation": float(parts[1].strip()),
                    "latitude": float(parts[2].strip()),
                    "longitude": float(parts[3].strip()),
                    "valid_from": dt.datetime.strptime(parts[4].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC")),
                    # DWD leaves `bis_datum` blank for the current position, as it does for the current
                    # name and operator: the position still applies, so it has no end
                    "valid_to": (
                        dt.datetime.strptime(parts[5].strip(), "%Y%m%d").replace(tzinfo=ZoneInfo("UTC"))
                        if parts[5].strip()
                        else None
                    ),
                    "station_name": parts[6].strip(),
                }
                records.append(record)
        return [_GeographyHistory.model_validate(record) for record in records]

    @staticmethod
    def read_missing_data_history(zfs: ZipFileSystem, resolution: Resolution) -> _MissingDataHistory:
        """Read missing data history from file."""
        # we need to adjust date format based on resolution for period records
        resolution_to_date_format = defaultdict(
            lambda: "%d.%m.%Y", {Resolution.HOURLY: "%d.%m.%Y-%H:%M", Resolution.SUBDAILY: "%d.%m.%Y-%H:%M"}
        )
        date_format = resolution_to_date_format[resolution]
        # find all Metadaten_Fehlzeiten_*.txt files, but use glob to be independent of station
        missing_data_file = zfs.glob("**/Metadaten_Fehldaten_*.txt")
        if not missing_data_file:
            return _MissingDataHistory()
        missing_data_files = missing_data_file
        missing_data_file = cast("str", next(iter(missing_data_files)))
        missing_data_text = zfs.open(missing_data_file).read()
        if isinstance(missing_data_text, (bytes, bytearray)):
            text = missing_data_text.decode("latin1")
        else:
            text = missing_data_text
        lines = text.strip().splitlines()
        # find line that separates summary from period
        split_line = 0
        count_starts_with = 0
        for i, line in enumerate(lines):
            if line.strip().startswith("Stations_ID"):
                count_starts_with += 1
                if count_starts_with == 2:
                    split_line = i
                    break
        summary_lines = lines[1:split_line]
        period_lines = _rows_before_footer(lines[split_line + 1 :])
        summary_records = []
        for line in summary_lines:
            parts = line.split(";")
            record = {
                "station_id": parts[0].strip().zfill(5),
                "station_name": parts[1],
                "parameter": parts[2],
                "valid_from": dt.datetime.strptime(parts[3], "%d.%m.%Y").replace(tzinfo=ZoneInfo("UTC")),
                "valid_to": dt.datetime.strptime(parts[4], "%d.%m.%Y").replace(tzinfo=ZoneInfo("UTC")),
                "missing_count": int(parts[5]) if parts[5] else None,
                "description": parts[6],
            }
            summary_records.append(record)
        # period records use date format depending on resolution
        period_records = []
        for line in period_lines:
            parts = line.split(";")
            record = {
                "station_id": parts[0].strip().zfill(5),
                "station_name": parts[1],
                "parameter": parts[2],
                "valid_from": dt.datetime.strptime(parts[3], date_format).replace(tzinfo=ZoneInfo("UTC")),
                "valid_to": dt.datetime.strptime(parts[4], date_format).replace(tzinfo=ZoneInfo("UTC")),
                "missing_count": int(parts[5]) if parts[5] else None,
                "description": parts[6],
            }
            period_records.append(record)
        # Validate dicts into pydantic models to satisfy static typechecker and ensure
        # consistent runtime types (pydantic v2).
        return _MissingDataHistory.model_validate({"summary": summary_records, "periods": period_records})


def _start_of_month(stamp: dt.datetime) -> dt.datetime:
    return stamp.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _start_of_decade(stamp: dt.datetime, *, after: bool = False) -> dt.datetime:
    """Give the first instant of the decade of a stamp (2000 for 2005), or of the one after it."""
    year = stamp.year // 10 * 10 + (10 if after else 0)
    return stamp.replace(year=year, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)


def _dataset_of(dataset: str | Sequence[str] | ParameterSearch | DatasetModel) -> DatasetModel:
    """Give the dataset a caller of `describe_fields` names, or refuse it as the caller's mistake."""
    # Prefer checking DatasetModel first to avoid accidental Iterable matches
    if isinstance(dataset, DatasetModel):
        parameter_template = ParameterSearch(
            resolution=dataset.resolution.value.value,
            dataset=dataset.name_original,
        )
    elif isinstance(dataset, ParameterSearch):
        parameter_template = dataset
    elif isinstance(dataset, (str, Iterable)):
        try:
            parameter_template = ParameterSearch.parse(dataset)
        except ValueError as e:
            raise RequestError(str(e)) from e
    else:
        msg = "dataset must be a string, ParameterTemplate or DatasetModel"
        raise KeyError(msg)
    try:
        return DwdObservationMetadata.search_parameter(parameter_template)[0].dataset
    except KeyError as e:
        # the message as it is: `str` of a `KeyError` quotes it
        raise RequestError(e.args[0]) from e


@dataclass(kw_only=True)
class DwdObservationRequest(TimeseriesRequest):
    """Request class for DWD observation data."""

    metadata = DwdObservationMetadata
    _values = DwdObservationValues
    _history = DwdObservationHistory
    _selects_by_period = True
    # a station's archives (zip files) are downloaded and decompressed whole for the periods read, whatever the window
    # (GH-4946). Of their rows only the years a window needs are kept (GH-5021), which holds less; the budget counts the
    # whole file all the same, as its text is held and a check may need it read whole (`_cut_reads_alike`)
    _reads_whole_files = True

    def _historical_files_of(
        self, dataset: DatasetModel, start: dt.datetime, end: dt.datetime
    ) -> tuple[dt.datetime, dt.datetime] | None:
        """Give what time the `historical` archives that overlap a window cover, where DWD cuts the record (GH-4946).

        The 1 and 5 minute archives hold a month, the 10 minute ones a decade (listing of the stations 00044 and
        01975, 2026-12-22: `20070301_20070331`, `20000101_20091231`, `20100101_20191231`); a request reads those that
        overlap its window (`_get_historical_date_ranges`). The files begin a local hour before their date, so a day is
        added on each side. The urban datasets and every other resolution have the whole record in one archive: None.
        """
        if dataset in DWD_URBAN_DATASETS:
            return None
        day = dt.timedelta(days=1)
        match dataset.resolution.value:
            case Resolution.MINUTE_1 | Resolution.MINUTE_5:
                return _start_of_month(start) - day, _start_of_month(
                    _start_of_month(end + day) + dt.timedelta(days=32)
                ) + day
            case Resolution.MINUTE_10:
                return _start_of_decade(start) - day, _start_of_decade(end + day, after=True) + day
            case _:
                return None

    def _recent_read_start_of(self, dataset: DatasetModel) -> dt.datetime | None:
        """Give where the `recent` 1 and 5 minute precipitation archives begin, for what a request reads (GH-5004).

        Their files begin on 2023-01-01 (stations 01975 and 15444, 2026-12-23), 4 years where `_recent_span_of` allows
        8 for the row limit. A day of margin is taken off. Should DWD cut the release later, this counts too much;
        should it not cut it, the estimate grows with the files.
        """
        if dataset.resolution.value in (Resolution.MINUTE_1, Resolution.MINUTE_5):
            return dt.datetime(2022, 12, 31, tzinfo=dt.UTC)
        return None

    def _read_columns_of(self, dataset: DatasetModel, requested: Sequence[ParameterModel]) -> float:
        """Give the columns of readings a request holds for the 1 and 5 minute precipitation (GH-5004).

        The declared ones but quality, which is no reading: the `recent` and `now` files hold two of them (the amount
        and the index; the parser fills droplet and rocker with nulls), `historical` all four. Each parameter
        requested beyond the first adds 0.8 of a column, as every one is shaped and converted over the whole file: a
        week of the 5 minute data measured 125 to 176 MB for one parameter and 266 MB for the dataset, for each
        request beside others, and of the 1 minute data 670 to 820 MB for one.
        """
        if dataset.resolution.value not in (Resolution.MINUTE_1, Resolution.MINUTE_5):
            return super()._read_columns_of(dataset, requested)
        columns = sum(parameter.name != "quality" for parameter in dataset.parameters)
        more = max(sum(parameter.name != "quality" for parameter in requested) - 1, 0)
        return columns + 0.8 * more

    def _file_index_rows_of(self, dataset: DatasetModel) -> int:
        """Give what listing the monthly `historical` 1 and 5 minute archives holds, in budget rows (GH-5004).

        Every request that reads one builds the index of the whole directory (every station and month), whatever it
        reads of it: 100 to 145 MB for each request beside others, measured 2026-12-23. 175,000 rows of 1 KB is a
        fifth over.
        """
        if dataset.resolution.value in (Resolution.MINUTE_1, Resolution.MINUTE_5):
            return 175_000
        return 0

    def _recent_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:
        """Give how far back the recent release of a dataset reaches, which is not 500 days for all of them.

        The solar datasets and the hourly urban ones have no `recent` directory of their own: whatever period is asked
        for, the whole record is read, so None. The 1 and 5 minute data hold years, from 2023 at the time of
        writing, and the release has kept growing (`historical` holds 2023 to 2025 as well): eight years. The annual
        data hold five.
        """
        if dataset in (
            DwdObservationMetadata.hourly.solar,
            DwdObservationMetadata.daily.solar,
            *DWD_URBAN_DATASETS_WITHOUT_PERIOD_DIRECTORIES,
        ):
            return None
        match dataset.resolution.value:
            case Resolution.MINUTE_1 | Resolution.MINUTE_5:
                return dt.timedelta(days=366 * 8)
            case Resolution.ANNUAL:
                return dt.timedelta(days=366 * 6)
            case _:
                pass  # every other resolution is the base's
        return super()._recent_span_of(dataset)

    def _now_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:
        """Give how far back the `now` release of a dataset reaches, which is a day or two (GH-3271).

        Measured on the real `now` files (opendata.dwd.de, 2026-10-22 06:44 UTC, every station of every dataset that
        has one): a file holds readings up to the last one, from 00:00 UTC of a day back. The 1 minute files held
        2,846 readings at most (47.4 hours, files frozen at 23:25), the 5 minute files 588 (49 hours). Those files
        run a day further back than the 10 minute ones: rewritten at 00:10 UTC (1 minute) or 01:25 to 02:05 (5
        minute) they began two days back, and live ones at 06:10 and 06:30 began the day before, so a cut falls in
        between. A file holds at most about 55 hours then, and five days is 2.2 times that. The 10 minute files
        begin at 00:00 UTC of the day before until a cut in the morning moves the start to the day itself (the
        precipitation after 06:10, a file fetched at 06:40 had moved on; the others between 05:50 and 06:20): none
        was seen beginning two days back, and the largest held 180 readings (30 hours), the urban ones 36. Four
        days is 3 times the 31 hours that leaves, and twice the 48 of a file that was never cut.
        """
        match dataset.resolution.value:
            case Resolution.MINUTE_1 | Resolution.MINUTE_5:
                return dt.timedelta(days=5)
            case Resolution.MINUTE_10:
                return dt.timedelta(days=4)
            case _:
                pass  # every other resolution is the base's
        return super()._now_span_of(dataset)

    @property
    def _interval(self) -> Interval | None:
        """Interval of the request."""
        if self.start:
            from typing import cast  # noqa: PLC0415

            # cut of hours, seconds,...
            return portion.closed(
                cast("dt.datetime", self.start).astimezone(ZoneInfo(self.metadata.timezone)),
                cast("dt.datetime", self.end).astimezone(ZoneInfo(self.metadata.timezone)),
            )
        return None

    @property
    def _historical_interval(self) -> Interval:
        """Interval of historical data release schedule.

        Historical data is typically release once in a year somewhere in the first few months with updated quality
        """
        now_local = dt.datetime.now(ZoneInfo(self.metadata.timezone))
        # midnight of 1 January, not the time of day of now: else the overlap with a window that starts on 1 January
        # depends on the hour the request is made (GH-3914)
        historical_end = now_local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        # a year that is way before any data is collected
        historical_begin = dt.datetime(year=1678, month=1, day=1, tzinfo=historical_end.tzinfo)
        return portion.closed(historical_begin, historical_end)

    @property
    def _recent_interval(self) -> Interval:
        """Interval of recent data release schedule.

        Recent data is released every day somewhere after midnight with data reaching back 500 days.
        """
        now_local = dt.datetime.now(ZoneInfo(self.metadata.timezone))
        recent_end = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        recent_begin = recent_end - dt.timedelta(days=500)
        return portion.closed(recent_begin, recent_end)

    @property
    def _now_interval(self) -> Interval:
        """Interval of now data release schedule.

        Now data is released every hour (near real time) reaching back to beginning of the previous day.
        """
        now_end = dt.datetime.now(ZoneInfo(self.metadata.timezone))
        now_begin = now_end.replace(hour=0, minute=0, second=0) - dt.timedelta(days=1)
        return portion.closed(now_begin, now_end)

    def _get_periods(self) -> set[Period] | None:
        """Get periods based on the interval of the request."""
        periods = set()
        interval = self._interval
        if interval is None:
            return None
        if interval.overlaps(self._historical_interval):
            periods.add(Period.HISTORICAL)
        if interval.overlaps(self._recent_interval):
            periods.add(Period.RECENT)
        if interval.overlaps(self._now_interval):
            periods.add(Period.NOW)
        return periods

    def _periods_of(self, dataset: DatasetModel) -> set[Period]:
        """Give the periods one dataset of the request reads: the ones of the request it publishes, else its newest.

        `periods` holds what the window reaches for the datasets together, so a dataset that publishes none of them
        (`daily/climate_summary` has no `now`, which a window wholly after local midnight reaches alone) would read
        nothing and list no station, while asked alone it falls back to its newest release
        (`TimeseriesRequest._resolve_periods`). The same fallback per dataset makes a request for several agree with
        one for each (GH-4976). Periods the caller named are not widened (`_periods_narrowed`): a dataset that has none
        of them has nothing to read, and a window that reaches no release (`periods` empty) reads nothing.
        """
        published = set(dataset.periods)
        requested = cast("set[Period]", self.periods)
        read = published & requested
        if read or not requested or self._periods_narrowed:
            return read
        return {max(published)}

    def _periods_read(self) -> set[Period]:
        """Give the periods any dataset of the request reads, the fallback of a dataset included (GH-4976)."""
        read: set[Period] = set()
        for parameter in self.parameters:
            if isinstance(parameter, ParameterModel):
                read |= self._periods_of(parameter.dataset)
        return read

    @staticmethod
    def _parse_station_id(series: pl.Series) -> pl.Series:
        return series.cast(pl.String).str.pad_start(5, "0")

    def filter_by_station_id(
        self,
        station_id: str | int | tuple[str, ...] | tuple[int, ...] | list[str] | list[int],
    ) -> StationsResult:
        """Filter by station id."""
        # ensure station_id is a list of strings with padded zeros to length 5
        station_id = [str(station_id).zfill(5) for station_id in to_list(station_id)]
        return super().filter_by_station_id(station_id)

    @classmethod
    def describe_fields(
        cls,
        dataset: str | Sequence[str] | ParameterSearch | DatasetModel,
        period: str | Period,
        *,
        language: Literal["en", "de"] = "en",
    ) -> dict:
        """Describe fields of a dataset.

        Raises:
            RequestError: there is no such resolution or dataset, the period is not one of the dataset's, or the
                language is not `en` or `de`.
            MetaFileNotFoundError: DWD publishes no description of the dataset in that language, or the one it lists
                is gone.
            FileNotFoundError: the dataset's directory is missing or empty at DWD (`EmptyListingError`).

        """
        from wetterdienst.provider.dwd.observation.fields import read_description  # noqa: PLC0415

        # refuse the arguments before anything is fetched: a directory DWD cannot list would answer for them
        if language not in ("en", "de"):
            msg = "Only language 'en' or 'de' supported"
            raise RequestError(msg)
        dataset = _dataset_of(dataset)
        period_enum = parse_enumeration_from_template(period, Period)
        if period_enum not in dataset.periods:
            msg = f"Period {period_enum.value} not available for dataset {dataset.resolution.name}/{dataset.name}"
            raise RequestError(msg)
        url = _build_url_from_dataset_and_period(dataset, period_enum)
        # Description PDFs moved from period subdirectory to dataset directory
        url = url.removesuffix(f"{period_enum.value}/")
        file_index = _create_file_index_for_dwd_server(
            url=url,
            settings=Settings(),
            ttl=CacheExpiry.METAINDEX,
        ).collect(background=False)
        if not isinstance(file_index, pl.DataFrame):
            msg = "Expected DataFrame from collect()"
            raise TypeError(msg)
        file_prefix = "DESCRIPTION_" if language == "en" else "BESCHREIBUNG_"
        file_index = file_index.filter(pl.col("filename").str.contains(file_prefix))
        if file_index.is_empty():
            # DWD publishes no description PDF at all for e.g. the 10 minute climate_urban datasets,
            # which otherwise surfaced as an opaque `.item()` length error
            # a gap at DWD, which no other request can close: the upstream kind, not the caller's mistake
            msg = (
                f"No {language} field description found for dataset {dataset.name} "
                f"and period {period_enum.name} at {url}"
            )
            raise MetaFileNotFoundError(msg)
        description_file_url = str(file_index.get_column("url").item())
        log.info(f"Acquiring field information from {description_file_url}")
        try:
            return read_description(description_file_url, language=language)
        except DownloadError as e:
            if not isinstance(e.__cause__, FileNotFoundError):
                raise
            # the listing, which is kept for a while, names a file that has gone since
            msg = f"The {language} field description of dataset {dataset.name} is gone: {description_file_url}"
            raise MetaFileNotFoundError(msg) from e

    @staticmethod
    def _note_missing_list(
        skipped: dict[str, list[Period]],
        undescribed: dict[str, list[Period]],
        gaps: dict[str, ListingGap],
        error: EmptyListingError | DescriptionFileMissingError,
        station_ids: frozenset[str],
    ) -> None:
        """Note a `recent` directory whose list another period's lookup went without, as one of its own is noted.

        `station_ids` are the stations that may be missing for it. A `recent` period that the request reads has noted
        its own directory already, which may hold more, and is left as it is.
        """
        directory = directory_of(error.url)
        if isinstance(error, EmptyListingError):
            noted, reason = skipped, EMPTY_LISTING
        else:
            noted, reason = undescribed, NO_DESCRIPTION
        gaps.setdefault(directory, ListingGap(reason, station_ids))
        if Period.RECENT not in (periods := noted.setdefault(directory, [])):
            periods.append(Period.RECENT)

    @remembering_empty_directories
    def _all(self) -> pl.LazyFrame:
        """:return:"""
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
            periods = self._periods_of(dataset) if self.periods else set(dataset.periods)
            # newest period first, so the `keep="first"` below settles a station on the most current of its
            # descriptions (the dates are those of all of them, `_span_periods`). Period is orderable; iterating the set
            # directly left the winner to the set's own iteration order, which varies from one interpreter run to the
            # next
            skipped: dict[str, list[Period]] = {}
            undescribed: dict[str, list[Period]] = {}
            without_recent_list = functools.partial(self._note_missing_list, skipped, undescribed, gaps)
            for period in sorted(periods, reverse=True):
                try:
                    try:
                        df = create_meta_index_for_climate_observations(
                            dataset, period, settings, on_missing_list=without_recent_list
                        )
                    except MetaFileNotFoundError as e:
                        # files and no description of their stations: the period has no stations to look up, which the
                        # warning below says, as it does for an empty directory (GH-3834)
                        url = getattr(e, "url", None) or _build_url_from_dataset_and_period(dataset, period)
                        log.info("No meta file found at %s for %s/%s, skipping.", url, dataset.name, period.name)
                        undescribed.setdefault(directory := directory_of(url), []).append(period)
                        # the files name the stations the directory would have listed, if the error says them
                        gaps[directory] = ListingGap(NO_DESCRIPTION, getattr(e, "station_ids", None) or None)
                        continue
                    file_index = create_file_index_for_climate_observations(dataset, period, settings)
                except EmptyListingError as e:
                    # a directory that came back empty or missing costs the stations that only it lists, which the
                    # warning below says: the answer is partial, not an error. A connection that cannot be made or a
                    # failing server is raised by the listing, and is not this
                    log.info("No files listed at %s for %s/%s, skipping.", e.url, dataset.name, period.name)
                    skipped.setdefault(directory := directory_of(e.url), []).append(period)
                    gaps[directory] = ListingGap(EMPTY_LISTING)
                    continue
                file_index_ids = file_index.select(pl.col("station_id")).unique().collect(background=False)
                df = df.join(
                    other=file_index_ids.lazy(),
                    on=["station_id"],
                    how="inner",
                    maintain_order="left",
                ).collect(background=False)
                # a station with files and no line in the description of its period is dropped by the join, which is
                # told below for the periods together: the description of another period may have the line (GH-3258)
                file_ids.update(file_index_ids.get_column("station_id"))
                listed_ids.update(df.get_column("station_id"))
                stations.append(df.lazy())
            warn_skipped_listings(f"{dataset.resolution.name}/{dataset.name}", skipped)
            warn_skipped_listings(f"{dataset.resolution.name}/{dataset.name}", undescribed, NO_DESCRIPTION)
            # of the periods asked for, a station may be listed by one that is not: it is told for all of them only
            if set(periods) == set(dataset.periods):
                warn_files_without_description(
                    "dwd/observation", f"{dataset.resolution.name}/{dataset.name}", file_ids, listed_ids
                )
        try:
            stations_df = pl.concat(stations)
        except ValueError:
            return pl.LazyFrame()
        stations_df = _span_periods(stations_df)
        # both steps keep the order the rows came in, which is the order the request names its datasets in: a station
        # of two datasets has two rows, and neither `unique` nor a sort on the id alone says which comes first, so the
        # rows came in a different order from one request to the next (GH-3551)
        stations_df = stations_df.unique(
            subset=["resolution", "dataset", "station_id"], keep="first", maintain_order=True
        )
        stations_df = stations_df.sort(by=[pl.col("station_id").cast(int)], maintain_order=True)
        if stations_df.lazy().limit(1).collect(background=False).is_empty():
            # nothing to give an id: the core raises for this list, and names the files of the list alone (GH-5360)
            return stations_df.lazy()
        # the WMO number is in none of the descriptions: DWD's Stationslexikon has it (GH-4073); the WIGOS id is in none
        # either: WMO's OSCAR/Surface has it for the stations whose Stations_ID is the local part of one (GH-4074)
        return with_oscar_wigos_id(with_wmo_id(stations_df, settings), settings, DWD_WIGOS_SCHEME)
