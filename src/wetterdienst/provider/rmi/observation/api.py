# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""RMI (Royal Meteorological Institute of Belgium) AWS observation provider.

RMI publishes automatic weather station (AWS) observations through an open, key-less GeoServer
WFS service (GeoJSON). Each resolution is exposed as its own feature type -- ``aws:aws_10min``,
``aws:aws_1hour`` and ``aws:aws_1day`` -- plus a station layer ``aws:aws_station``. A single
``GetFeature`` request filtered with a CQL predicate (``code = <station> AND timestamp >= <start>
AND timestamp <= <end>``) returns every parameter for that station in the window as one wide feature per
timestamp; a long 10-minute or hourly window is several such requests -- see
https://www.geo.be/catalog/details/RMI_AWS_WFS.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from urllib.parse import quote

import polars as pl

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.judge import Rule, StuckPeriod
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.quality_flags import join_quality_flags, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.station_ids import wmo_id_of_wigos_expr
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.rmi.observation.metadata import RmiObservationMetadata
from wetterdienst.util.network import download_file

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_BASE_URL = "https://opendata.meteo.be/service/aws/wfs"
# The rows asked for in one page (startIndex/count). A row is about 1.15 kB, so a page is at most about 115 MB; a
# query of `_MONTHS_PER_QUERY` fits in one.
_PAGE_LIMIT = 100_000
# The months one query spans, by layer: a long window is read in several queries. A large query does not complete: the
# server sorts all the rows a filter matches before it gives the first, its proxy gives up after 20 s, and a body of
# some ten MB is at times cut. One station's 10-minute rows of five years took 18.7 s for a first page of 1,000 rows and
# were a 502 from row 200,000 on; a year, 63 MB, was cut in the body after 25 s; three months, 15 MB, took 1.4 s
# (GH-4958, read 2026-12-24). The daily layer, 365 rows a year, is asked for in one query
_MONTHS_PER_QUERY = {"aws_10min": 3, "aws_1hour": 12}
# the year the queries of a station are cut from, where its list states no begin: what lies before it is one query
_FIRST_QUERY_YEAR = 2000
# Hard runaway guard on the paging loop. At _PAGE_LIMIT rows/page this bounds a single query to
# billions of rows -- orders of magnitude beyond any real station/window -- so it never trims a
# legitimate result, but guarantees termination even against a server that ignores startIndex or
# omits numberMatched (which would otherwise loop forever fetching duplicate full pages).
_MAX_PAGES = 10_000

# The periods (first and last day, both included, UTC) in which the `sun_duration` of a station is no reading, though
# it lies inside the range, and the source does not say so: its `validated` flag for sunshine is false on 7,720 of the
# 8,134 days of 6477 (read 2026-10-17). Station 6477 (GH-3031):
# - 2016-04-30 to 2017-05-31 (397 days, 470 to 1,440 minutes a day) the sunshine follows the length of the day in
#   steps of ten minutes whatever the weather: 980 minutes on each day of 2016-06-06 to 2016-07-05 and on 2016-12-22,
#   910 on 2016-05-10 with a mean radiation of 93.6 W/m2, 1,440 on 13 days from 2016-12-23. The 10-minute values of
#   2016-12-24 are 10 in all 144 intervals and the hourly ones 60 in all 24 hours;
# - 2015-04-25 to 2015-08-19 (117 days) and 2017-06-02 to 2017-09-19 (110 days) every day reads 0 in summer, as every
#   hour of 2015-06-15 and 2017-07-15 and every 10 minutes of 2017-07-15 from 10:00 to 14:00 does: it did not measure.
_NO_SUNSHINE: dict[str, tuple[tuple[dt.date, dt.date], ...]] = {
    "6477": (
        (dt.date(2015, 4, 25), dt.date(2015, 8, 19)),
        (dt.date(2016, 4, 30), dt.date(2017, 5, 31)),
        (dt.date(2017, 6, 2), dt.date(2017, 9, 19)),
    ),
}

_STATION_ENDPOINT = (
    f"{_BASE_URL}?service=WFS&version=2.0.0&request=GetFeature&typeNames=aws:aws_station&outputFormat=application/json"
)

_STATION_SCHEMA = pl.Schema(
    {
        "features": pl.List(
            pl.Struct(
                {
                    "geometry": pl.Struct({"coordinates": pl.List(pl.Float64)}),
                    "properties": pl.Struct(
                        {
                            "code": pl.Int64,
                            "name": pl.String,
                            "date_begin": pl.String,
                            "date_end": pl.String,
                            "altitude": pl.Float64,
                            "wigos_id": pl.String,
                        }
                    ),
                }
            )
        ),
    }
)


def _values_schema(parameters: Sequence[ParameterModel]) -> pl.Schema:
    """Build the WFS feature schema for a dataset's parameters.

    Only the ``timestamp``, the mapped parameter columns and ``qc_flags`` (the per-parameter
    validation map, decoded into the ``quality_flags`` column) are declared; ``read_json`` ignores every
    other attribute (``code``, geometry, unmapped parameters).
    """
    properties: dict[str, type[pl.DataType]] = {"timestamp": pl.String}
    for parameter in parameters:
        properties[parameter.name_original] = pl.Float64
    properties["qc_flags"] = pl.String
    # `numberMatched` (total features matched by the filter) drives pagination independently of
    # how many rows the server actually returns per page -- see `_iter_value_pages`.
    return pl.Schema(
        {
            "numberMatched": pl.Int64,
            "features": pl.List(pl.Struct({"properties": pl.Struct(properties)})),
        },
    )


class RmiObservationValues(TimeseriesValues):
    """Values class for RMI AWS observations."""

    # the query of its URLs names stations, time and parameters; its credential, if any, is a header
    _source_query_is_public = True

    def _iter_value_pages(
        self,
        layer: str,
        cql_filter: str,
        schema: pl.Schema,
        settings: Settings,
    ) -> Iterator[pl.DataFrame]:
        """Yield each page of WFS features (as unnested ``properties`` frames) for a query.

        ``startIndex`` is advanced by the number of features actually returned, and paging runs
        until the response's ``numberMatched`` total has been covered (or a page comes back
        empty). This is robust to a server-side page cap below ``_PAGE_LIMIT``: relying on a
        "short page" alone would stop early and silently drop rows if the server ever returns
        fewer features than requested. The loop is bounded by ``_MAX_PAGES`` as a runaway guard.
        Raises on the first download error, a failed connection (``NoInternetError``) included.
        """
        start_index = 0
        number_matched: int | None = None
        for _ in range(_MAX_PAGES):
            # `sortBy` is mandatory once `startIndex` paging is used: the feature types have no
            # primary key, so GeoServer otherwise rejects the request ("Cannot do natural order
            # without a primary key"). A query is of one station, which has one row for a timestamp, so
            # sorting by the timestamp orders the rows completely and no page repeats or misses one.
            url = (
                f"{_BASE_URL}?service=WFS&version=2.0.0&request=GetFeature"
                f"&typeNames=aws:{layer}&outputFormat=application/json"
                f"&count={_PAGE_LIMIT}&startIndex={start_index}&sortBy=timestamp"
                f"&cql_filter={quote(cql_filter, safe='')}"
            )
            file = download_file(
                url=url,
                cache_dir=settings.cache_dir,
                ttl=CacheExpiry.FIVE_MINUTES,
                client_kwargs=settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
            )
            # a filter matching nothing answers an empty (200) page, so any failure here is an
            # outage, a 404 included, and is raised: swallowed it read as a station without data
            # (GH-2461), a failed connection (NoInternetError) too (GH-2640)
            file.raise_if_exception()
            if isinstance(file.content, Exception):
                # narrows the type; `raise_if_exception` has raised for any failed download
                return
            page = pl.read_json(file.content, schema=schema)
            if number_matched is None:
                number_matched = page.get_column("numberMatched").item()
            df = page.select(pl.col("features").explode(empty_as_null=True).struct.field("properties")).unnest(
                "properties"
            )
            if not df.is_empty():
                yield df
            # advance by what actually came back, never by the requested count
            start_index += df.height
            if df.is_empty():
                return
            if number_matched is not None:
                if start_index >= number_matched:
                    return
            elif df.height < _PAGE_LIMIT:
                # numberMatched absent (unexpected): fall back to the short-page heuristic
                return
        # only reached if the loop never hit a natural stop -- a misbehaving server (ignoring
        # startIndex or omitting numberMatched). Bail out with a warning rather than loop forever.
        log.warning(f"RMI pagination exceeded {_MAX_PAGES} pages (filter {cql_filter!r}); stopping early")

    def _query_windows(
        self, station_id: str, layer: str, start: dt.datetime, end: dt.datetime
    ) -> Iterator[tuple[dt.datetime, dt.datetime]]:
        """Cut a window into the windows of the queries, both ends included, which together are the whole of it.

        The cuts are `_MONTHS_PER_QUERY` apart from the turn of the year the station begins in; what lies before it is
        one query. No cut lies past the present, or past the end the list states for a station that has closed: what
        follows is in the last query, which matches no more for it.
        """
        months = _MONTHS_PER_QUERY.get(layer)
        if months:
            begins = closed = None
            stations = getattr(self._sr, "df", None)
            if stations is not None:
                station = stations.filter(pl.col("station_id") == station_id)
                begins = station.get_column("start_timestamp").min()
                closed = station.get_column("end_timestamp").max()
            year = cast("dt.datetime", begins).year if begins else _FIRST_QUERY_YEAR
            last_cut = min(end, dt.datetime.now(dt.UTC), cast("dt.datetime | None", closed) or end)
            month = 0
            while (cut := dt.datetime(year + month // 12, month % 12 + 1, 1, tzinfo=dt.UTC)) <= last_cut:
                if start < cut:
                    # the source writes whole seconds, so a second before the cut ends the query before it
                    yield start, cut - dt.timedelta(seconds=1)
                    start = cut
                month += months
        yield start, end

    def _plausibility_rules(self, station_id: str, dataset: DatasetModel) -> tuple[Rule, ...]:  # noqa: ARG002
        """Give the periods in which the sunshine sensor of a station did not work (`_NO_SUNSHINE`)."""
        return tuple(StuckPeriod("sunshine_duration", first, last) for first, last in _NO_SUNSHINE.get(station_id, ()))

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: dt.datetime | None,
        end: dt.datetime | None,
    ) -> int:
        if start is None or end is None:
            return 0
        return sum(1 for _ in self._query_windows(station_id, dataset.resolution.name_original, start, end))

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, DatasetModel):
            dataset = parameter_or_dataset
        elif isinstance(parameter_or_dataset, ParameterModel):
            dataset = parameter_or_dataset.dataset
        else:
            return pl.DataFrame()

        settings = cast("Settings", self._sr.request.settings)
        start_date = self._sr.start
        end_date = self._sr.end
        if not start_date or not end_date:
            return pl.DataFrame()

        layer = dataset.resolution.name_original
        schema = _values_schema(dataset.parameters)
        frames = []
        for first, last in self._query_windows(station_id, layer, start_date, end_date):
            # Every RMI timestamp is a true UTC instant (label == the value CQL filters on), so the
            # window needs no margin; the request's bounds are UTC, which the "Z" says.
            # TimeseriesValues.query() trims to the exact range.
            # `timestamp DURING X/X` (a one-day or single-instant request) is answered with HTTP 400
            # ("the beginning of the period must be earlier than the end"); `>= AND <=` accepts X == X
            cql_filter = (
                f"code = {station_id} AND timestamp >= {first:%Y-%m-%dT%H:%M:%SZ} "
                f"AND timestamp <= {last:%Y-%m-%dT%H:%M:%SZ}"
            )
            frames.extend(self._iter_value_pages(layer, cql_filter, schema, settings))
        if not frames:
            return pl.DataFrame()

        df = pl.concat(frames)
        param_names = [parameter.name_original for parameter in dataset.parameters]
        # Reshape the wide feature (one column per parameter) into the long value frame. The
        # column name is already `name_original`, which `_process_dataset` filters against.
        values = unpivot_with_raw(df, index=["timestamp"], on=param_names, variable_name="parameter")
        # Attach the per-parameter validation flag from qc_flags as the quality flag. A row without a value is
        # dropped, but not one whose value was nulled: that carries what it was.
        df = values.join(_quality_long(df, param_names), on=["timestamp", "parameter"], how="left").filter(
            pl.col("value").is_not_null() | pl.col("raw").is_not_null()
        )
        if df.is_empty():
            return pl.DataFrame()
        # the station, resolution and dataset, the order of the columns and the dtypes are the core's to write
        # (`shape_provider_frame`); a frame without a row is the empty long form there, whatever it holds
        return df.select(
            pl.col("parameter"),
            _parse_utc_z(pl.col("timestamp")).alias("timestamp"),
            pl.col("value"),
            join_quality_flags(pl.col("quality_flags"), raw=pl.col("raw")),
        )


@dataclass(kw_only=True)
class RmiObservationRequest(TimeseriesRequest):
    """Request class for RMI (Royal Meteorological Institute of Belgium) AWS observations.

    - https://www.meteo.be/en/about-rmi/observation-network/automatische-weerstations
    - https://www.geo.be/catalog/details/RMI_AWS_WFS
    """

    metadata = RmiObservationMetadata
    _values = RmiObservationValues

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=_STATION_ENDPOINT,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        df = pl.read_json(file.content, schema=_STATION_SCHEMA)
        # `explode` makes a null row of an empty list: a list without a station is no station, not a null one
        df = df.select(pl.col("features").explode(empty_as_null=True)).drop_nulls()
        if df.is_empty():
            return pl.LazyFrame()
        df = df.unnest("features")
        df = df.select(
            pl.col("properties").struct.field("code").cast(pl.String).alias("station_id"),
            pl.col("properties").struct.field("name").alias("name"),
            # the WSI of every station (`0-20000-0-06414`; De Haan, of the Belgian issuer, `0-056-101-01002`). `code` is
            # the WMO number without its leading zero where the WSI is of WMO's issuer, so the WMO number is read from
            # the WSI, which says it (GH-4070)
            pl.col("properties").struct.field("wigos_id").alias("wigos_id"),
            wmo_id_of_wigos_expr(pl.col("properties").struct.field("wigos_id")).alias("wmo_id"),
            pl.col("geometry").struct.field("coordinates").list.get(1).alias("latitude"),
            pl.col("geometry").struct.field("coordinates").list.get(0).alias("longitude"),
            pl.col("properties").struct.field("altitude").alias("elevation"),
            _parse_utc_z(pl.col("properties").struct.field("date_begin")).alias("start_timestamp"),
            # a null date_end marks a still-active station
            _parse_utc_z(pl.col("properties").struct.field("date_end")).alias("end_timestamp"),
        )
        # one catalogue for every dataset: the core copies it over the request's datasets
        return df.lazy()


def _quality_long(df: pl.DataFrame, param_names: list[str]) -> pl.DataFrame:
    """Build a long ``(timestamp, parameter, quality_flags)`` frame from the ``qc_flags`` JSON.

    RMI's ``qc_flags`` carries a per-parameter validated/not-validated boolean keyed by the
    upper-cased attribute name (e.g. ``{"validated": {"TEMP_DRY_SHELTER_AVG": true, ...}}``). It is
    written as ``quality_flags``: ``1`` validated, ``0`` not validated, and null when the flag (or the
    whole ``qc_flags`` object) is absent.
    """
    validated_schema = pl.Struct({"validated": pl.Struct({name.upper(): pl.Boolean for name in param_names})})
    return (
        df.select(
            "timestamp",
            pl.col("qc_flags").str.json_decode(validated_schema).struct.field("validated").alias("validated"),
        )
        .unnest("validated")
        .unpivot(
            index="timestamp",
            on=[name.upper() for name in param_names],
            variable_name="parameter",
            value_name="quality_flags",
        )
        .with_columns(
            pl.col("parameter").str.to_lowercase(),
            pl.col("quality_flags").cast(pl.Int8).cast(pl.String),
        )
    )


def _parse_utc_z(expr: pl.Expr) -> pl.Expr:
    """Parse an RMI UTC ``Z`` timestamp string (value ``timestamp`` or station date) to a UTC datetime.

    ``%.f`` tolerates an optional fractional-seconds part: RMI timestamps are observed at second
    precision (``...00Z``), but parsing defensively means a stray fractional part never raises and
    aborts the whole query. A null input (e.g. an active station's ``date_end``) parses to null.
    """
    return expr.str.to_datetime("%Y-%m-%dT%H:%M:%S%.fZ", time_unit="us").dt.replace_time_zone("UTC")
