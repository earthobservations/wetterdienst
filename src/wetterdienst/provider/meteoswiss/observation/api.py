# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""MeteoSwiss observation data provider."""

from __future__ import annotations

import datetime as dt
import itertools
import json
import logging
import re
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, NamedTuple, cast

import polars as pl

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.judge import longest_run, plan_for, runs_read_alike
from wetterdienst.model.quality_flags import calm, clear_sentinels, join_quality_flags, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.station_ids import wmo_id_of_wigos_expr
from wetterdienst.model.values import UPDATED, TimeseriesValues, grouped_read, merge_duplicate_readings
from wetterdienst.provider.meteoswiss.observation.metadata import MeteoswissObservationMetadata
from wetterdienst.util.network import download_file, drop_unreadable_download, fetchable_link
from wetterdienst.util.row_claim import claim_rows, start_reading

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from wetterdienst.model.metadata import DatasetModel, ParameterModel
    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

# the resolutions whose files are long enough for a window to be cut out of them before the reshaping (GH-4997)
_CUT_RESOLUTIONS = ("10_minutes", "hourly", "daily")
# the rows beside a window that `step` is given to find the neighbour of its first and last reading in, and the room
# that a run begun in December has to reach into the next year
_NEIGHBOURS = dt.timedelta(days=2)
_EDGE = dt.timedelta(days=7)


class _Cut(NamedTuple):
    """Which rows of the files to reshape: a span, and the calendar years it holds whole (None where it is all)."""

    start: dt.datetime | None
    end: dt.datetime | None
    years: tuple[int, int] | None


def _shift(stamp: dt.datetime, by: dt.timedelta) -> dt.datetime:
    """Move a stamp, stopping at the ends of the calendar."""
    try:
        return stamp + by
    except OverflowError:
        return (
            dt.datetime.min.replace(tzinfo=dt.UTC) if by < dt.timedelta(0) else dt.datetime.max.replace(tzinfo=dt.UTC)
        )


def _cuts(dataset: DatasetModel, start: dt.datetime | None, end: dt.datetime | None) -> list[_Cut]:
    """Give what to reshape of the files for a window, from the least to every row (GH-4997).

    `stuck` judges a run by its length and by the step its calendar year is read at, so the rows beside the window reach
    as far as the longest run of the dataset (`longest_run`), and where a run near the window is long enough to count,
    whole years and then every row are read (`_judged_differently`). `step` judges a reading against the last one before
    it that is no spike, and is given the two days of `_NEIGHBOURS` to find it: where a series alternates by more than
    its limit for longer than that up to a window, the flags of its first readings can differ from the whole files'.
    """
    everything = _Cut(None, None, None)
    if start is None or end is None or dataset.resolution.name not in _CUT_RESOLUTIONS:
        return [everything]
    margin = longest_run(dataset) + _NEIGHBOURS
    lower, upper = _shift(start, -margin), _shift(end, margin)
    # the years that the rows beside hold whole, none for a short window (the first is after the last then)
    beside = _Cut(
        lower,
        upper,
        (_shift(lower, _EDGE).astimezone(dt.UTC).year + 1, _shift(upper, -_EDGE).astimezone(dt.UTC).year - 1),
    )
    first, last = lower.astimezone(dt.UTC).year, upper.astimezone(dt.UTC).year
    years = _Cut(
        _shift(dt.datetime(first, 1, 1, tzinfo=dt.UTC), -_EDGE),
        _shift(dt.datetime(last, 12, 31, 23, 59, 59, tzinfo=dt.UTC), _EDGE),
        (first, last),
    )
    return [beside, years, everything]


def _judged_differently(
    rows: pl.DataFrame, dataset: DatasetModel, window: tuple[dt.datetime, dt.datetime], years: tuple[int, int]
) -> list[str]:
    """Name the parameters whose rows of a window `stuck` may judge otherwise than in the whole files."""
    # of a stamp in two files the core keeps the first row that has a value; it reads a padded number as one
    series = merge_duplicate_readings(rows, ["parameter", "timestamp"]).with_columns(pl.col("value").str.strip_chars())
    # a stuck reading is no neighbour of a jump, so the runs a step beside the window count too
    near = (_shift(window[0], -_NEIGHBOURS), _shift(window[1], _NEIGHBOURS))
    plan = plan_for("meteoswiss/observation", dataset)
    return [
        name
        for (name,), readings in series.group_by("parameter", maintain_order=True)
        if not runs_read_alike(readings, plan, years=years, near=near)
    ]


def _columns(content: BytesIO, parameters: Collection[str] | None) -> list[str] | None:
    """Name the columns of a file that reading the parameters takes, of those the file has (GH-4997).

    The stamp, the parameters and the speed beside a direction (a 0 beside a speed of 0 is a calm, GH-3222). None reads
    every column: where every parameter is read, where the body has no stamp (it is no data file), and for a body that
    is not regular, with a quote or with a line that does not have the header's number of separators. A read of some
    columns takes a line with too many fields without a word, where a read of all refuses it, and what a quote joins is
    left to the read of all as well.
    """
    if parameters is None:
        return None
    header = pl.read_csv(content, separator=";", encoding="windows-1252", n_rows=0, infer_schema=False).columns
    content.seek(0)
    body = content.getvalue()
    separators = len(header) - 1
    if "reference_timestamp" not in header or b'"' in body:
        return None
    if any(line.count(b";") != separators for line in BytesIO(body)):
        return None
    wanted = {column for column in header if column.lower() in parameters}
    wanted |= {speed for direction, speed in _WIND_SPEED_OF_DIRECTION.items() if direction in wanted}
    return [column for column in header if column == "reference_timestamp" or column in wanted]


def _readings(df: pl.DataFrame, parameters: list[str]) -> pl.DataFrame:
    """Make the long rows of the parameters from the wide ones of the files."""
    # the 0 of a calm wind, beside a speed of 0, keeping its text as the `raw:` token (GH-3222)
    for direction, speed in _WIND_SPEED_OF_DIRECTION.items():
        if direction in parameters and speed in df.columns:
            df = clear_sentinels(df, [direction], calm(pl.col(speed)))
    df = unpivot_with_raw(df, index=["reference_timestamp", UPDATED], on=parameters)
    # the station, resolution and dataset are the core's to write (`shape_provider_frame`), and so is the reading of
    # the value as a number
    return df.select(
        pl.col("parameter").str.to_lowercase(),
        pl.col("reference_timestamp").alias("timestamp"),
        pl.col("value"),
        join_quality_flags(None, raw=pl.col("raw")),
        UPDATED,
    )


# The mean wind direction is written 0 beside a mean speed of 0, a calm, and north as 360 and, beside a wind that blows,
# 0: the files of BER, SMA and JUN of 2024 (read 2026-10-21) have 1,169 zeros in 157,683 10 minute directions, 912 of
# them beside a speed of 0.0 and every 10 minutes with a speed of 0.0 a direction of 0, 257 beside 0.1 to 0.7 m/s, and
# 262 of 360; the hourly files 92 zeros in 26,283 (26 beside 0.0, every one of them), and the daily files of 2000 to
# 2024 87 zeros, all beside a speed of 0.2 m/s or more. The documentation of the parameters names no code. The 0
# beside a speed of 0 is null, as in every provider (`calm`, GH-3222); the others stay
_WIND_SPEED_OF_DIRECTION = {"dkl010z0": "fkl010z0", "dkl010h0": "fkl010h0", "dkl010d0": "fkl010d0"}

#: the month (UTC) in which MeteoSwiss rewrites the `_historical` assets in place, once a year, to end on 31 December
#: while `_recent` restarts on 1 January; the assets are kept five minutes in this month, and a week from the next on.
#: The month is the maintainer's decision (GH-3929): MeteoSwiss states no day on which the rewrite is done
_HISTORICAL_REWRITTEN_IN_MONTH = 1


def _now() -> dt.datetime:
    """Give the time the month of the year is taken from (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


class MeteoswissObservationValues(TimeseriesValues):
    """Values class for MeteoSwiss observation data."""

    # STAC item per station lists the exact assets (csv files) available for that station,
    # which is required as historical data is split into decade chunks whose exact ranges
    # vary per station.
    _item_endpoint = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/{station_id}"

    # historical 10-minute/hourly data is split into decade chunks, e.g. "..._historical_2000-2009.csv";
    # the range is encoded in the filename, so those chunks that don't overlap the requested date range
    # can be skipped without an extra request, avoiding large unnecessary downloads for old stations
    _decade_pattern = re.compile(r"_historical_(\d{4})-(\d{4})\.csv$")

    # the `_historical` assets (whole, or the decades of it) are final by name, so a week (GH-3929), but not in the
    # month they are rewritten in (`_HISTORICAL_REWRITTEN_IN_MONTH`); `_recent` and `_now` are written to as the data
    # comes in, and stay at five minutes
    _historical_pattern = re.compile(r"_historical(_\d{4}-\d{4})?\.csv$")

    @classmethod
    def _asset_expiry(cls, asset_name: str) -> CacheExpiry:
        """Give the expiry an asset is downloaded with: a week for the `_historical` ones, else five minutes.

        The `_historical` ones are five minutes too in the month they are rewritten in.
        """
        if cls._historical_pattern.search(asset_name) and _now().month != _HISTORICAL_REWRITTEN_IN_MONTH:
            return CacheExpiry.ONE_WEEK
        return CacheExpiry.FIVE_MINUTES

    def _asset_overlaps_request(self, asset_name: str) -> bool:
        """Check whether a decade-chunked historical asset overlaps the requested date range."""
        start_date, end_date = self._sr.start, self._sr.end
        if not start_date or not end_date:
            return True
        decade_match = self._decade_pattern.search(asset_name)
        if not decade_match:
            return True
        decade_start, decade_end = int(decade_match.group(1)), int(decade_match.group(2))
        # the decades are decades of UTC time stamps, the zone of the request's bounds
        start_year, end_year = start_date.year, end_date.year
        return decade_end >= start_year and decade_start <= end_year

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        dataset = cast("DatasetModel", parameter_or_dataset)
        granularity = dataset.resolution.name_original
        station_id_lower = station_id.lower()
        settings = cast("Settings", self._sr.request.settings)
        item_url = self._item_endpoint.format(station_id=station_id_lower)
        file = download_file(
            url=item_url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.DataFrame()
        item = json.loads(file.content.read())
        assets = item.get("assets", {})
        pattern = re.compile(rf"^ogd-smn_{re.escape(station_id_lower)}_{granularity}(_.*)?\.csv$")
        urls = sorted(
            # the asset's address is the answer's to name: fetched at the host of the catalogue (GH-3339)
            (fetchable_link(asset["href"], item_url), self._asset_expiry(name))
            for name, asset in assets.items()
            if pattern.match(name) and self._asset_overlaps_request(name)
        )
        if not urls:
            return pl.DataFrame()
        # the parameters that are read of the dataset, asked for or read by a check (GH-4676); None reads all
        read = grouped_read()
        dfs = []
        for url, expiry in urls:
            csv_file = download_file(
                url=url,
                cache_dir=settings.cache_dir,
                ttl=expiry,
                client_kwargs=settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
            )
            csv_file.raise_if_exception()
            if isinstance(csv_file.content, Exception):
                continue
            start_reading()
            file_df = pl.read_csv(
                csv_file.content,
                separator=";",
                encoding="windows-1252",
                # strings throughout, whatever the file populates: the set of populated columns
                # differs between decade-chunked historical files, and an all-null column would
                # otherwise be inferred as Boolean in one file and Float64 in another, which
                # breaks the concat below. The columns are named by the file's own header.
                infer_schema=False,
                columns=_columns(csv_file.content, read),
            )
            if "reference_timestamp" not in file_df.columns:
                # a body that is no data file (an outage page) reads as a table without the column: it gives no rows
                # beside the other files, so nothing else would see that it is kept (GH-4957)
                msg = "no column reference_timestamp"
                drop_unreadable_download(ValueError(msg), file=csv_file)
            # when MeteoSwiss last wrote the file travels with its rows (`_note_files_with_rows`, GH-2567)
            dfs.append(
                file_df.with_columns(pl.lit(csv_file.last_modified, dtype=pl.Datetime("us", "UTC")).alias(UPDATED))
            )
        if not dfs:
            return pl.DataFrame()
        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        df = pl.concat(dfs, how="diagonal")
        parameter_columns = [col for col in df.columns if col not in ("station_abbr", "reference_timestamp", UPDATED)]
        if read is not None:
            # a speed that only tells a calm is no parameter of the answer
            parameter_columns = [column for column in parameter_columns if column.lower() in read]
        # before the parameters are looked at: a body that is no data file, alone, fails for want of the column
        df = df.with_columns(
            pl.col("reference_timestamp")
            .str.to_datetime("%d.%m.%Y %H:%M", strict=False, time_unit="us")
            .dt.replace_time_zone("UTC")
        )
        if not parameter_columns:
            return pl.DataFrame()
        return self._note_files_with_rows(self._window_readings(df, dataset, parameter_columns), dataset)

    def _window_readings(self, df: pl.DataFrame, dataset: DatasetModel, parameters: list[str]) -> pl.DataFrame:
        """Make the long rows of the parameters that the window and the checks of it need (GH-4997)."""

        def readings(cut: _Cut, names: list[str]) -> pl.DataFrame:
            rows = df
            if cut.start is not None:
                # a stamp that cannot be read is kept, as it is where no window cuts
                stamp = pl.col("reference_timestamp")
                rows = df.filter(stamp.is_null() | stamp.is_between(cut.start, cut.end))
            return _readings(rows, names)

        start, end = self._sr.start, self._sr.end
        cuts = _cuts(dataset, start, end)
        rows = readings(cuts[0], parameters)
        names = parameters
        for held, wider in itertools.pairwise(cuts):
            years = cast("tuple[int, int]", held.years)
            names = _judged_differently(
                rows.filter(pl.col("parameter").is_in([name.lower() for name in names])),
                dataset,
                (cast("dt.datetime", start), cast("dt.datetime", end)),
                years,
            )
            if not names:
                break
            if wider.start is None and df.height >= 100_000:
                # every row is read again, for a sensor that never changes say: measured, one parameter of a decade
                # peaked at 600 MB against 375 MB for another, which the request has not reserved (GH-4997)
                claim_rows(df.height)
            # `names` are in lower case, as the rows name them; the columns are as the files write them
            again = readings(wider, [column for column in parameters if column.lower() in names])
            rows = pl.concat([rows.filter(~pl.col("parameter").is_in(names)), again])
        # the series in the order of the files' columns, whichever were read again
        order = {name.lower(): position for position, name in enumerate(parameters)}
        return rows.sort(pl.col("parameter").replace_strict(order, return_dtype=pl.Int32), maintain_order=True)


@dataclass(kw_only=True)
class MeteoswissObservationRequest(TimeseriesRequest):
    """Request class for MeteoSwiss observation data."""

    metadata = MeteoswissObservationMetadata
    _values = MeteoswissObservationValues

    _station_endpoint = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv"

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],
        now: dt.datetime,
    ) -> int:
        """Estimate what reading the 10 minute files of a station holds (GH-4997).

        The `historical` files hold a decade each and those that overlap the window are downloaded, `recent` and `now`
        with them. Measured, peak over idle: a decade for one parameter of one day 310 to 375 MB, for the dataset about
        550 MB, and for one parameter of 1,500 days about 490 MB, of 3,000 days about 690 MB: the rows of the window
        come on top. The files of the coarser resolutions stay under about 100 MB, unless every row of hourly files is
        read again, which the reader claims then.
        """
        start, end = window
        rows = 0.0
        for read in reads:
            if read.parameters[0].dataset.resolution.name != "10_minutes":
                continue
            this_year = dt.datetime(now.year, 1, 1, tzinfo=dt.UTC)
            # a window may reach any year, which a date cannot hold ten years past
            first = dt.datetime(max(start.year // 10 * 10, 1), 1, 1, tzinfo=dt.UTC) if start else None
            last = (
                min(dt.datetime(min(end.year // 10 * 10 + 10, now.year + 1), 1, 1, tzinfo=dt.UTC), now) if end else now
            )
            if read.start is not None:
                first = max(first, read.start) if first else read.start
            readings = max((last - (first or last)).days, 0) * 144
            if last < this_year:
                readings += (now - this_year).days * 144
            rows += readings * min(0.65 + 0.02 * (len(read.parameters) - 1), 1.1)
            rows += (
                read.window_years(window, now, at_most=readings / (365.25 * 144)) * 365.25 * 144 * len(read.parameters)
            )
        return round(rows)

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=self._station_endpoint,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        df = pl.read_csv(file.content, separator=";", encoding="windows-1252")
        df = df.lazy()
        return df.select(
            pl.col("station_abbr").alias("station_id"),
            pl.col("station_name").alias("name"),
            pl.col("station_canton").alias("region"),
            # a WSI on every station: `0-20000-0-<WMO number>` on 156 of 158, MeteoSwiss's own issuer (`0-756-0-BIA`)
            # on two, which has no WMO number (GH-4070)
            pl.col("station_wigos_id").alias("wigos_id"),
            wmo_id_of_wigos_expr("station_wigos_id").alias("wmo_id"),
            pl.col("station_coordinates_wgs84_lat").alias("latitude"),
            pl.col("station_coordinates_wgs84_lon").alias("longitude"),
            pl.col("station_height_masl").alias("elevation"),
            pl.col("station_data_since").str.to_datetime("%d.%m.%Y", strict=False).alias("start_timestamp"),
        )
        # one catalogue for every dataset: the core copies it over the request's datasets
