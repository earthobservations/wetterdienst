# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD phenology data provider.

The phenological network reports, per station and reference year, the day (DWD's ``Jultag``, not
always the day of the year) on which a plant reached a developmental phase. One file holds one
plant for one reporter group and one period, so a dataset is a plant and a parameter is a phase --
see the module docstring of ``metadata.py`` for the mapping.

Two things about the source shape this module. The files are *not* per station: one file carries
every station that observed the plant, so a request parses each file once and keeps only the
stations it asked for, rather than re-reading a 160 MB historical file per station. And DWD keeps
several historical releases of the same series side by side (``..._1925_2018_hist.txt``,
``..._1925_2019_hist.txt``, ``..._1925_2024_hist.txt``); only the one with the latest end year is
complete, so the file index picks that one.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from zoneinfo import ZoneInfo

import polars as pl
import portion

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.quality_flags import join_quality_flags
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.dwd.phenology.metadata import (
    DWD_PHENOLOGY_OBJECT_IDS,
    DWD_PHENOLOGY_PATHS,
    DwdPhenologyMetadata,
)
from wetterdienst.provider.dwd.product_file import check_header
from wetterdienst.util.network import download_file, list_remote_files_fsspec, naming_unreadable_download
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from portion import Interval

    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_BASE_URL = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/phenology"
# the station catalogues live beside the data rather than in it, one per reporter group
_STATIONS_URL = "https://opendata.dwd.de/climate_environment/CDC/help/PH_Beschreibung_Phaenologie_Stationen_{}.txt"
_STATIONS_FILE = {"annual_reporters": "Jahresmelder", "immediate_reporters": "Sofortmelder"}

# the recent files reach back three full years beyond the current one, and the historical files
# are re-released about once a year, so the two overlap by a couple of years. Both windows are
# drawn generously: pulling a period that turns out to add nothing costs a download, while missing
# one loses observations outright, and the overlap is deduplicated downstream anyway.
_RECENT_YEARS = 4

# The files head their columns inconsistently: most write ``Stations_id``, the two beet files
# shout ``STATIONS_ID`` and one of them writes ``REFERENZ_JAHR`` where every other file has
# ``REFERENZJAHR``. Names are upper-cased on read and the odd one out is aliased here.
_COLUMN_ALIASES = {"REFERENZ_JAHR": "REFERENZJAHR"}
# the columns a value is made of; a file has the entry date and its quality beside them (GH-4997)
_COLUMNS = ("STATIONS_ID", "REFERENZJAHR", "QUALITAETSNIVEAU", "OBJEKT_ID", "PHASE_ID", "JULTAG")


def _first_content_line(content: bytes) -> int:
    """Give the offset of the first line that is not blank.

    The two beet files open with a blank line before the header, which `read_csv` would take for
    the header itself.
    """
    offset = 0
    while offset < len(content):
        end = content.find(b"\n", offset)
        line = content[offset:] if end == -1 else content[offset:end]
        if line.strip():
            return offset
        if end == -1:
            return len(content)
        offset = end + 1
    return offset


def _station_id(column: str) -> pl.Expr:
    """Read a station id, which a file writes unpadded, as the catalogue does: five digits."""
    return pl.col(column).str.strip_chars().cast(pl.Int64, strict=False).cast(pl.String).str.pad_start(5, "0")


def _read_phenology_file(content: bytes, station_ids: Collection[str] | None = None) -> pl.DataFrame:
    """Read the columns of a phenology file that a value is made of, as strings, of the stations asked for.

    Everything is read as a string and cast afterwards: the columns are blank-padded to a fixed
    width, which no numeric parser accepts, and a value that is empty rather than padded has to
    become null rather than fail the whole file.

    A file holds every station of the network and runs to 160 MB, so the columns and the stations are
    chosen while it is read, a batch at a time, and no frame of the whole file is built (GH-4997).
    """
    # `_first_content_line` returns the length when every line is blank, so this is empty exactly
    # when there is nothing to read -- tested without `strip()`, which would copy the whole file
    content = content[_first_content_line(content) :]
    if not content:
        return pl.DataFrame()
    # latin-1 and UTF-8 write ASCII alike, and most files are that: only another is transcoded
    if not content.isascii():
        content = content.decode("latin-1").encode("utf-8")
    frame = pl.scan_csv(content, separator=";", infer_schema_length=0, truncate_ragged_lines=True)
    columns = {}
    for column in frame.collect_schema().names():
        normalized = column.strip().upper()
        columns[column] = _COLUMN_ALIASES.get(normalized, normalized)
    names = set(columns.values())
    # read whole, to be read or to fail as it is: a header that lacks one of them or names one twice, and a body with a
    # quote, where a read of some columns joins the rows between two stray ones without a word
    if len(names) < len(columns) or not names.issuperset(_COLUMNS) or b'"' in content:
        df = pl.read_csv(content, separator=";", infer_schema_length=0, truncate_ragged_lines=True)
        return df.rename(columns)
    frame = frame.rename(columns).select(_COLUMNS)
    if station_ids is not None:
        frame = frame.filter(_station_id("STATIONS_ID").is_in(list(station_ids)))
    return frame.collect(engine="streaming")


def _check_values_header(content: bytes, url: str) -> None:
    """Refuse what arrived as a file of values and has not the header of one (GH-5363)."""
    header = content[_first_content_line(content) :]
    aliases: dict[str, set[str]] = {column: {column.lower()} for column in _COLUMNS}
    for alias, column in _COLUMN_ALIASES.items():
        aliases[column].add(alias.lower())
    check_header(header, url, *aliases.values())


def _parse_values(content: bytes, object_id: int, station_ids: Collection[str] | None = None) -> pl.DataFrame:
    """Parse one phenology file into tidy rows, of the stations asked for.

    ``Jultag`` is the value and is returned as DWD writes it. DWD's description calls it the "day
    of the year", but it is that only for a date in the reference year, and in a leap year since
    about 1952 only before 29 February (1 January is 1):

    - In a leap year since about 1952 it counts a 365-day year: 29 February is 59 like 28 February
      and 1 March is 60, so from 29 February it is one below the real day of the year. In older leap
      years it is mostly the real day of the year.
    - A date before 1 January of ``Referenzjahr`` (a hazel flowering in December, the growth in
      height of winter rape) is a negative number of days before 1 January: 31 December is -1,
      there is no 0. The annual crop files hold positive exceptions, the earlier year's day of the
      year (``Referenzjahr`` 1963 and two rows of 2024 in winter wheat), which read as a day of the
      reference year.

    The row is dated to the 1st of January of ``Referenzjahr``, which is the timestamp the
    ``annual`` resolution uses, and the entry date (``Eintrittsdatum``) is not carried. It can
    mostly be worked out from that stamp plus ``Jultag``, but not from 28 and 29 February, which
    share 59, nor from the positive earlier-year days above, and a leap-year row that carries the
    real day of the year comes out a day late.
    """
    df = _read_phenology_file(content, station_ids)
    if df.is_empty():
        return pl.DataFrame()
    df = df.select(
        _station_id("STATIONS_ID").alias("station_id"),
        pl.col("REFERENZJAHR").str.strip_chars().cast(pl.Int32, strict=False).alias("year"),
        pl.col("OBJEKT_ID").str.strip_chars().cast(pl.Int32, strict=False).alias("object_id"),
        pl.col("PHASE_ID").str.strip_chars().cast(pl.Int32, strict=False).alias("phase_id"),
        pl.col("JULTAG").str.strip_chars().cast(pl.Float64, strict=False).alias("value"),
        join_quality_flags(pl.col("QUALITAETSNIVEAU")),
    )
    df = df.filter(
        pl.col("object_id").eq(object_id),
        pl.col("station_id").is_not_null(),
        pl.col("year").is_not_null(),
        pl.col("phase_id").is_not_null(),
    )
    return df.select(
        "station_id",
        pl.col("phase_id").cast(pl.String).alias("parameter"),
        pl.datetime(pl.col("year"), 1, 1, time_zone="UTC").alias("timestamp"),
        pl.col("value"),
        pl.col("quality_flags"),
    )


def _file_url(dataset: DatasetModel, period: Period, settings: Settings) -> str | None:
    """Give the URL of the file holding one dataset for one period, if there is one.

    ``recent`` is one file at a fixed name. ``historical`` is not: DWD leaves the previous releases
    of a series in place beside the current one, distinguished only by the end year in the file
    name, and the earlier releases are truncated -- the 2018 release of the mugwort series is
    150 kB against 6.5 MB for the 2024 one. The latest end year is therefore the only one to read.
    A handful of series carry no year range at all, which sorts below any that does.
    """
    reporter, group, stem = DWD_PHENOLOGY_PATHS[dataset.name]
    if period == Period.RECENT:
        return f"{_BASE_URL}/{reporter}/{group}/recent/{stem}_akt.txt"
    url = f"{_BASE_URL}/{reporter}/{group}/historical/"
    # anchored on the suffix so that a stem is not matched by a longer one that starts with it --
    # ``..._Obst_Apfel`` would otherwise pick up ``..._Obst_Apfel_spaete_Reife_1925_2024_hist.txt``
    pattern = re.compile(rf"/{re.escape(stem)}(?:_(\d{{4}})_(\d{{4}}))?_hist\.txt$")
    candidates = []
    for candidate in list_remote_files_fsspec(url, settings=settings, cache_expiry=CacheExpiry.METAINDEX):
        match = pattern.search(candidate)
        if match:
            candidates.append((int(match.group(2)) if match.group(2) else -1, candidate))
    if not candidates:
        log.info(f"No historical file for dataset {dataset.name} below {url}")
        return None
    return max(candidates)[1]


def _periods_for(requested: set[Period] | None, dataset: DatasetModel) -> set[Period]:
    """Choose the periods to read for one dataset.

    A dataset published in only one period has nothing to choose between, so it is read whatever
    the request asked for. Periods derived from a date range assume `recent` holds the last few
    years, which does not hold for the two datasets with no historical release at all: their whole
    record lives in the recent file, back to 2018 for `annual_currant_all_varieties` and 2021 for
    `annual_beet`. Intersecting would have left those years unreachable by any date range -- the
    request returned nothing at all rather than the rows it asked for.

    The exception is a request that resolved to no period at all: that says its interval reaches
    no release, so there is nothing to read and nothing to widen to.
    """
    published = set(dataset.periods)
    if requested is not None and not requested:
        # the interval reaches no release at all -- see `TimeseriesRequest._get_periods`. Reading
        # the files anyway would download a whole network's records to filter them all away
        return set()
    return (requested or published) & published or published


class DwdPhenologyValues(TimeseriesValues):
    """Values class for DWD phenology data."""

    def __post_init__(self) -> None:
        """Post-initialize, adding the per-file cache."""
        super().__post_init__()
        # one file holds every station, so it is parsed once per (dataset, period) and cut down to
        # the stations of the request straight away. Without this a 20-station request would parse
        # the same 160 MB file twenty times over.
        self._files: dict[tuple[str, Period], pl.DataFrame] = {}
        # when DWD wrote each of those files (its `Last-Modified`), noted for the stations that have rows in it
        self._written: dict[tuple[str, Period], dt.datetime | None] = {}
        self._station_ids: set[str] | None = None

    def _requested_station_ids(self) -> set[str]:
        """Give the stations of the request -- the only rows worth keeping out of a network-wide file."""
        if self._station_ids is None:
            self._station_ids = set(self._sr.df.get_column("station_id").unique().to_list())
        return self._station_ids

    def _load(self, dataset: DatasetModel, period: Period) -> pl.DataFrame:
        """Read one dataset for one period, reduced to the stations of the request."""
        key = (dataset.name, period)
        if key in self._files:
            return self._files[key]
        settings = cast("Settings", self._sr.request.settings)
        url = _file_url(dataset, period, settings)
        df = pl.DataFrame()
        if url:
            file = download_file(
                url=url,
                cache_dir=settings.cache_dir,
                # the historical files are re-released about once a year and run to 160 MB, so they are kept a week
                # (`ONE_WEEK`, the longest bounded expiry `CacheExpiry` offers); a longer one would be `INFINITE`, and
                # a release corrected in place under the same name would then never be picked up again. `recent` is
                # written to as the observations come in and stays at twelve hours (GH-3929)
                ttl=CacheExpiry.ONE_WEEK if period is Period.HISTORICAL else CacheExpiry.TWELVE_HOURS,
                client_kwargs=settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
            )
            # one file holds every station, at a fixed name or one just listed, so any failure of it
            # -- a 404 included -- is an outage, which swallowed would read as every station without
            # observations (GH-2461). A failed connection (NoInternetError) is raised as well (GH-2640)
            file.raise_if_exception()
            if not isinstance(file.content, Exception):
                self._written[key] = file.last_modified
                start_reading()
                content = file.content.read()
                with naming_unreadable_download(file):
                    _check_values_header(content, file.url)
                df = _parse_values(content, DWD_PHENOLOGY_OBJECT_IDS[dataset.name], self._requested_station_ids())
                # a file that is read whole (`_read_phenology_file`) holds every station
                if not df.is_empty():
                    df = df.filter(pl.col("station_id").is_in(self._requested_station_ids()))
        self._files[key] = df
        return df

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        dataset = (
            parameter_or_dataset
            if isinstance(parameter_or_dataset, DatasetModel)
            else parameter_or_dataset.dataset  # every phenology dataset is grouped
        )
        stations = cast("DwdPhenologyRequest", self._sr.request)
        periods = _periods_for(cast("set[Period] | None", stations.periods), dataset)
        # oldest period first: where the periods overlap -- and recent reaches back into the years
        # the last historical release already covers -- `_note_files_with_rows` here and `_process_dataset` after it
        # keep the first row with a value for a (parameter, timestamp), and the historical file is the one carrying
        # the final quality marks
        frames = []
        for period in sorted(periods):
            loaded = self._load(dataset, period)
            # a file with nothing in it for the request has no columns to filter by
            if not loaded.is_empty() and not (df := loaded.filter(pl.col("station_id").eq(station_id))).is_empty():
                # when DWD wrote the file of the period travels with its rows (`_note_files_with_rows`, GH-2567)
                written = self._written.get((dataset.name, period))
                frames.append(df.with_columns(pl.lit(written, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)))
        if not frames:
            return pl.DataFrame()
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        df = pl.concat(frames).select("parameter", "timestamp", "value", "quality_flags", UPDATED)
        return self._note_files_with_rows(df, dataset)


@dataclass(kw_only=True)
class DwdPhenologyRequest(TimeseriesRequest):
    """Request class for DWD phenology data."""

    metadata = DwdPhenologyMetadata
    _values = DwdPhenologyValues
    _selects_by_period = True

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],  # noqa: ARG002
        now: dt.datetime,  # noqa: ARG002
    ) -> int:
        """Estimate what reading the file of a plant holds: the whole network, filtered as it is read (GH-4997).

        Measured, peak over idle, a `historical` file of 141 MB (wheat): 260 to 290 MB. The files of `recent` are small.
        One plant is read at a time.
        """
        historical = any(
            Period.HISTORICAL in _periods_for(cast("set[Period]", self.periods), read.parameters[0].dataset)
            for read in reads
        )
        return 300_000 if historical else 0

    def _recent_span_of(self, dataset: DatasetModel) -> dt.timedelta | None:  # noqa: ARG002
        """Give no span: a dataset that has only recent files holds its whole record there (some from 2018).

        The values are annual, so counting from the record costs the estimate little.
        """
        return None

    @staticmethod
    def _parse_station_id(series: pl.Series) -> pl.Series:
        return series.cast(pl.String).str.pad_start(5, "0")

    @property
    def _interval(self) -> Interval | None:
        """Interval of the request, in the timezone of the provider."""
        if not self.start:
            return None
        timezone = ZoneInfo(self.metadata.timezone)
        return portion.closed(
            cast("dt.datetime", self.start).astimezone(timezone),
            cast("dt.datetime", self.end).astimezone(timezone),
        )

    def _get_periods(self) -> set[Period] | None:
        """Choose the periods that can hold the requested interval."""
        interval = self._interval
        if interval is None:
            return None
        now_local = dt.datetime.now(ZoneInfo(self.metadata.timezone))
        year_start = now_local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        historical = portion.closed(dt.datetime(1678, 1, 1, tzinfo=year_start.tzinfo), year_start)
        recent = portion.closed(year_start.replace(year=year_start.year - _RECENT_YEARS), now_local)
        periods = set()
        if interval.overlaps(historical):
            periods.add(Period.HISTORICAL)
        if interval.overlaps(recent):
            periods.add(Period.RECENT)
        return periods

    def _stations(self, reporter: str) -> pl.DataFrame:
        """Read the station catalogue of one reporter group."""
        settings = cast("Settings", self.settings)
        url = _STATIONS_URL.format(_STATIONS_FILE[reporter])
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # a reporter group's catalogue is one required file, so any failure of it -- a 404 included --
        # is an outage, which swallowed would read as a group without stations (GH-2519). A failed
        # connection (NoInternetError) is raised as well (GH-2640)
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.DataFrame()
        # read positionally: the header carries a stray tab inside the "Naturraumgruppe" cell and
        # names the columns in German, so the position is the more reliable handle
        df = pl.read_csv(
            file.content.read().decode("latin-1").encode("utf-8"),
            separator=";",
            has_header=False,
            skip_rows=1,
            infer_schema_length=0,
            truncate_ragged_lines=True,
        )
        if df.is_empty():
            return pl.DataFrame()
        df = df.select(
            pl.nth(0).str.strip_chars().alias("station_id"),
            pl.nth(1).str.strip_chars().alias("name"),
            pl.nth(2).str.strip_chars().alias("latitude"),
            pl.nth(3).str.strip_chars().alias("longitude"),
            pl.nth(4).str.strip_chars().alias("elevation"),
            # "Datum Stationsaufloesung", the day the station was dissolved; empty while it runs
            pl.nth(9)
            .str.strip_chars()
            .str.to_datetime("%d.%m.%Y", time_zone="UTC", strict=False)
            .alias("end_timestamp"),
            pl.nth(10).str.strip_chars().alias("region"),
        )
        return df.filter(pl.col("station_id").str.len_chars().gt(0)).unique(subset=["station_id"], maintain_order=True)

    def _all(self) -> pl.LazyFrame:
        datasets = {
            (parameter.dataset.resolution.name, parameter.dataset.name)
            for parameter in cast("list[ParameterModel]", self.parameters)
        }
        if not datasets:
            return pl.LazyFrame()
        catalogues: dict[str, pl.DataFrame] = {}
        data = []
        for resolution, dataset in sorted(datasets):
            reporter = DWD_PHENOLOGY_PATHS[dataset][0]
            if reporter not in catalogues:
                catalogues[reporter] = self._stations(reporter)
            stations = catalogues[reporter]
            if stations.is_empty():
                continue
            # the catalogue is per reporter group rather than per plant, so it is replicated over
            # the requested datasets -- a station that never observed the plant simply has no values
            data.append(
                stations.with_columns(
                    pl.lit(resolution, pl.String).alias("resolution"),
                    pl.lit(dataset, pl.String).alias("dataset"),
                ),
            )
        if not data:
            return pl.LazyFrame()
        return pl.concat(data).lazy()
