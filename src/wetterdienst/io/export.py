# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Export data to various formats."""

from __future__ import annotations

import inspect
import logging
import os
from abc import abstractmethod
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self

import polars as pl

from wetterdienst.exceptions import ImageTooLargeError, ImageTooManyPointsError, RequestError, UnknownFormatError
from wetterdienst.io import charts
from wetterdienst.io.file_metadata import require_block, write_sidecar
from wetterdienst.io.formats import FORMATS, IMAGE_FORMATS, find_format, refuse_unknown_arguments
from wetterdienst.io.sinks import join_list_columns, write_to_target
from wetterdienst.io.sql_filter import filter_by_sql
from wetterdienst.metadata.renamed import RefusesRenamedMembers
from wetterdienst.util.datetime import timestamps_to_string
from wetterdienst.util.extras import import_optional
from wetterdienst.util.json_util import dumps_json, json_indent
from wetterdienst.util.url import ConnectionString, redact_password

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    import altair as alt

    from wetterdienst.io.formats import Format

log = logging.getLogger(__name__)


#: how a chart written as html carries Vega: inline (`True`, about 1 MB, and the page works offline) or from the CDN
#: (`False`, a few kilobytes). Inline unless the request is an MCP tool's, whose answer an assistant reads (GH-3464)
HTML_INLINE: ContextVar[bool] = ContextVar("wetterdienst_html_inline", default=True)


def chart_to_html(chart: alt.TopLevelMixin) -> str:
    """Write a chart as an html page, with Vega inline or from the CDN as `HTML_INLINE` says."""
    return charts.chart_to_html(chart, inline=HTML_INLINE.get())


def check_image_size(
    chart: alt.TopLevelMixin, width: int | None, height: int | None, scale: float | None, max_side: int | None
) -> None:
    """Raise `ImageTooLargeError` when the image of `chart` would have a side over `max_side` pixels.

    Measured as it will be drawn: a size the caller gives wins over the chart's own, which is the default size
    of its kind (a chart of rows is `charts.ROW_HEIGHT` pixels high for each), and `scale` multiplies the result. The
    size asked for is checked first, which costs nothing; then the size the picture really has, since a chart of rows
    too small for its labels is the smallest that holds them, which can be far more than was asked for (`width=1`,
    `height=1` and `scale=8192` would be 753,000 pixels wide).
    Nothing is checked without `max_side`, which is what the library and the CLI do.
    """
    if max_side is None:
        return
    factor = 1 if scale is None else scale
    default_width, default_height = charts.default_size(chart)
    rendered_width = (width or default_width) * factor
    rendered_height = (height or default_height) * factor
    if max(rendered_width, rendered_height) > max_side:
        raise ImageTooLargeError(rendered_width, rendered_height, max_side)
    drawn_width, drawn_height = charts.drawn_size(chart, width, height)
    if max(drawn_width, drawn_height) * factor > max_side:
        raise ImageTooLargeError(drawn_width * factor, drawn_height * factor, max_side)


def check_image_points(chart: alt.TopLevelMixin, max_points: int | None) -> None:
    """Raise `ImageTooManyPointsError` when `chart` would draw more than `max_points` points.

    The points are the rows of the data of the chart, which a page embeds as well. Nothing is checked without
    `max_points`, which is what the library and the CLI do.
    """
    if max_points is None:
        return
    points = charts.count_points(chart)
    if points > max_points:
        raise ImageTooManyPointsError(points, max_points)


def require_vl_convert() -> None:
    """Say what to install where vl-convert, which renders a chart as an image, is not.

    The surfaces ask for it first, before they fetch anything: its absence is a `MissingDependencyError`, as that of
    every other package an extra installs.
    """
    import_optional("vl_convert", "Rendering an image", extra="plotting")


def render_image(
    chart: alt.TopLevelMixin,
    fmt: str,
    *,
    width: int | None = None,
    height: int | None = None,
    scale: float | None = None,
    max_side: int | None = None,
) -> bytes:
    """Render a chart as an image of `fmt` with vl-convert, in this process, with no browser, exactly as large as asked.

    The one call every surface makes for an image. The picture is `width` x `height` pixels (the default size of the
    chart for what is left out) times `scale`: a PNG and a JPG have that many pixels, an SVG says it in its root, and
    the page of a PDF is that many points at 96 pixels to the inch (700 x 500 pixels are 525 x 375 points).

    Raises:
        UnknownFormatError: `fmt` is no image format.
        MissingDependencyError: Altair or vl-convert is not installed.
        ImageTooLargeError: a side of the picture, as drawn and `scale` applied, is more than `max_side` pixels, where
            that is given (the library and the command line give none).

    """
    if fmt not in IMAGE_FORMATS:
        raise UnknownFormatError(fmt, IMAGE_FORMATS)
    return charts.render(chart, fmt, width=width, height=height, scale=scale, max_side=max_side)


def _taken_by(method: Callable[..., object], kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """Pick the arguments `method` takes by name out of `kwargs`, all of them for one that takes any."""
    parameters = inspect.signature(method).parameters
    if any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()):
        return dict(kwargs)
    return {name: value for name, value in kwargs.items() if name in parameters}


def render_with(result: object, format_: Format, kwargs: Mapping[str, Any]) -> str:
    """Call the method that renders a data format, with the arguments of `kwargs` that it takes."""
    formatter = getattr(result, format_.method)
    # `to_csv` passes its keywords to polars, so it is given none
    return formatter(**_taken_by(formatter, kwargs)) if format_.takes else formatter()


def render_data_format(
    result: object, fmt: str, kwargs: Mapping[str, Any], *, only: Sequence[str], also: Iterable[str] = ()
) -> str:
    """Render a result in one of the data formats it has, as `ExportMixin.to_format` does for those that have more.

    The history and the alerts result render some of the data formats and not all, and take the one set of arguments a
    caller builds for every format, so they go through the same registry and the same cutting down of the arguments
    as the other results do (GH-3449).

    Args:
        result: The result, with a method for each format of `only`.
        fmt: The format, in any case.
        kwargs: The arguments of the caller, of which the formatter is given those it takes.
        only: The formats the result renders.
        also: The arguments the result's formatters take besides those of the formats of the registry.

    Raises:
        UnknownFormatError: `fmt` is no format of `only`.
        TypeError: An argument that is the name of none of the arguments any format takes, and not in `also`.

    """
    format_ = find_format(fmt, only)
    refuse_unknown_arguments(kwargs, also)
    return render_with(result, format_, kwargs)


@dataclass(frozen=True, kw_only=True)
class ExportMixin(RefusesRenamedMembers):
    """Postprocessing data.

    This aids in collecting, filtering, formatting and emitting data acquired through the core machinery.

    A result is frozen: nothing assigns to it once it is built, and a filter hands back a new result
    (`filtered_by_sql`) instead of changing the one it was asked on.
    """

    df: pl.DataFrame

    #: the formats of `FORMATS` this result does not render, which `to_format` refuses as it refuses an unknown one:
    #: the compact format is that of the stations and values results (GH-4445, GH-4513) and Parquet that of the values
    #: results (GH-4781); the other results add theirs as they get it
    _FORMATS_NOT_RENDERED: ClassVar[frozenset[str]] = frozenset({"compact", "parquet"})

    def filtered_by_sql(self, sql: str) -> Self:
        """Filter the frame with the WHERE clause of an SQL query and return a new result of it.

        This result is left as it is. The clause is run in DuckDB on a connection that is restricted (see
        `wetterdienst.io.sql_filter.filter_by_sql`); those restrictions are defence in depth, not a sandbox: never pass
        text from someone you do not trust. The time a condition runs, memory outside DuckDB's limit and the process
        itself are not protected.
        """
        return replace(self, df=filter_by_sql(self.df, sql))

    # The three formatters below are declared as narrowly as every subclass keeps them: each takes
    # `with_metadata` (and may take more, keyword-only with a default) and returns a mapping, which a
    # TypedDict is and a `dict` is not. A wider declaration made every subclass an invalid override.
    # None of the formatters takes an argument it does not know: an unknown keyword is a `TypeError`
    # (GH-3043), and `to_format` is what picks the arguments of the one it calls.
    @abstractmethod
    def to_dict(self, *, with_metadata: bool = False) -> Mapping[str, object]:
        """Convert station information into dictionary format."""

    @abstractmethod
    def to_json(self, *, with_metadata: bool = False, indent: int | bool | None = 4) -> str:
        """Convert station information into JSON format."""

    @abstractmethod
    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> Mapping[str, object]:
        """Convert station information into OGC Feature Collection format.

        Abstract method implementation.
        """

    def to_geojson(self, *, with_metadata: bool = False, indent: int | bool | None = 4) -> str:
        """Convert station information into GeoJSON format.

        Args:
            with_metadata: Include metadata in GeoJSON
            indent: Indentation level for JSON output

        Returns:
            GeoJSON string

        """
        return dumps_json(
            self.to_ogc_feature_collection(with_metadata=with_metadata), indent=json_indent(indent), ensure_ascii=False
        )

    def _flatten(self) -> pl.DataFrame:
        """Render the frame in the shape the flat formats take it.

        Timestamps as ISO strings and list columns joined, which is what a format without a notion
        of either needs. `to_csv` did this for itself while the CSV file target did not, so
        `--target=file://out.csv` failed on an interpolation with `CSV format does not support
        nested data` where `--format=csv` wrote the same data out fine.
        """
        return join_list_columns(self._iso_datetimes())

    def _iso_datetimes(self) -> pl.DataFrame:
        """Render every timestamp the frame carries as an ISO string."""
        return timestamps_to_string(self.df)

    def to_csv(self, *, with_metadata: bool = False, **kwargs: Any) -> str:  # noqa: ANN401
        """Convert DataFrame to CSV format.

        The CSV is bare: a CSV has no place for the licence, the credit line and the date of its data. `with_metadata`
        writes them beside the file, as `<file>.metadata.json`, holding the `metadata` block of the REST API.

        Args:
            with_metadata: Write `<file>.metadata.json` beside the file `file` names. It needs `file`: a string has no
                file to write the sidecar beside.
            **kwargs: Additional arguments passed to the CSV writer

        Returns:
            CSV string

        Raises:
            RequestError: `with_metadata` without `file` being the path of a file.
            ExportRefusedError: `with_metadata` for a result that has no provider to describe.

        """
        if with_metadata and not isinstance(kwargs.get("file"), str | os.PathLike):
            msg = "with_metadata writes the metadata beside the CSV file: give the path of the file as `file`"
            raise RequestError(msg)
        # built first, so that a result with nothing to describe is refused with no file written
        block = require_block(self, heavy=True, beside=kwargs["file"]) if with_metadata else None
        csv = self._flatten().write_csv(**kwargs)
        if block is not None:
            write_sidecar(block, kwargs["file"])
        return csv

    def to_ndjson(self) -> str:
        """Convert the rows to NDJSON: one JSON object per line, the records of the frame and no envelope.

        What the `.jsonl` and `.ndjson` file targets hold, and the records of the lines the REST API and the command
        line send between their `metadata` and `end` lines. The records are the same; the text of a number need not
        be, as polars writes `0.00005` where `json.dumps` writes `5e-05`. Timestamps are ISO strings and a list stays
        a list.

        Returns:
            NDJSON string, a line of every row and none for a frame without rows

        """
        return self._iso_datetimes().write_ndjson()

    @abstractmethod
    def to_plot(self) -> alt.TopLevelMixin:
        """Create an Altair chart from the DataFrame."""

    @abstractmethod
    def _to_image(
        self,
        fmt: Literal["html", "png", "jpg", "svg", "pdf"],
        *,
        width: int | None = None,
        height: int | None = None,
        scale: float | None = None,
        max_side: int | None = None,
        max_points: int | None = None,
    ) -> bytes | str:
        """Create an image from the Altair chart."""

    def to_image(self, **kwargs: Any) -> bytes | str:  # noqa: ANN401
        """Create an image from the Altair chart, or an html page.

        Args:
            **kwargs: The arguments of the image creation method: `fmt`, `width`, `height`, `scale`,
                `max_side` and `max_points`. Any other is a `TypeError`.

        Returns:
            Image data as bytes or string

        """
        return self._to_image(**kwargs)

    def to_format(self, fmt: str, **kwargs: Any) -> str | bytes:  # noqa: ANN401
        """Format data according to the specified format.

        The formatting is done by one of the following methods:
        - `to_json`
        - `to_csv`
        - `to_geojson`
        - `to_ndjson`
        - `to_compact`, of the results that have it (`StationsResult`, `ValuesResult`, `InterpolatedValuesResult`,
          `SummarizedValuesResult`)
        - `to_parquet`, of `ValuesResult`
        - `to_image`

        The one set of arguments a caller builds for every format (`with_metadata`, `indent`,
        `width`, ...) is given, and each formatter is passed those it takes: `indent` is not passed
        to a chart, `width` not to JSON, and CSV is given none. An argument that no format takes is refused with a
        `TypeError` listing the ones that are, so a typo is no more silent here than in the method that is called
        (GH-3043).

        Args:
            fmt: Output format, in any case: one of the formats of `wetterdienst.io.formats.FORMATS`
            **kwargs: Arguments for the formatting method, of which it is given those it takes

        Returns:
            Formatted data

        Raises:
            UnknownFormatError: Nothing renders `fmt`, or this result does not (`compact` of a result that has none).
                It is a `KeyError` and a `ValueError`, and lists the formats this result renders.
            TypeError: An argument that is the name of none of the arguments any format takes.

        """
        format_ = find_format(fmt, tuple(name for name in FORMATS if name not in self._FORMATS_NOT_RENDERED))
        refuse_unknown_arguments(kwargs)

        if format_.kind == "chart":
            return self.to_image(fmt=format_.name, **_taken_by(self._to_image, kwargs))
        return render_with(self, format_, kwargs)

    def to_target(
        self,
        target: str,
        *,
        if_exists: Literal["replace", "append", "fail", "skip"] = "replace",
        with_metadata: bool = False,
    ) -> None:
        """Emit data to a target.

        The target is identified by a connection string.

        Examples:
        - duckdb:///dwd.duckdb?table=weather
        - influxdb://localhost/?database=dwd&table=weather
        - crate://localhost/?database=dwd&table=weather

        Dispatch data to different data sinks. Currently, SQLite, DuckDB,
        InfluxDB and CrateDB are implemented. However, through the SQLAlchemy
        layer, it should actually work with any supported SQL database.

        - https://docs.sqlalchemy.org/en/13/dialects/

        Args:
            target: Connection string
            if_exists: Behavior when the target already exists. Options: 'replace', 'append', 'fail', 'skip'.
                Default is 'replace', as a result is one frame written as a whole; `TimeseriesValues.to_target`
                defaults to 'fail', as it fills one table station by station.
                - 'replace': Drop and recreate the target (default, backward compatible)
                - 'append': Append data to the target
                - 'fail': Raise error if target exists
                - 'skip': Do not write if target exists (only for supported backends)
            with_metadata: Write the `metadata` block of the REST API beside a file target, as `<file>.metadata.json`,
                with the unit of every parameter and what `quality_flags` holds. A Parquet file, a NetCDF file and a
                Zarr group carry the licence, the credit line and the date of the data themselves, always, in their
                key-value metadata and attributes (`with_metadata` adds those heavy parts to them); the other files
                are bare without it. Only a file target has a file to write it beside.

        Raises:
            ExportRefusedError: The sink will not perform this export -- a mode it does not
                do, a target already holding data under ``if_exists='fail'``, a format or
                protocol nothing here writes, a target that cannot be read, such as one whose
                password holds an unencoded ``@``, or ``with_metadata`` for a target that is not
                a file, or for a result that has no provider to describe.

        Returns:
            None (data is emitted to the target)

        """
        # read once, and before anything is logged: a target its sink cannot read is refused
        # here, with a message that names no part of it
        connspec = ConnectionString(target)

        log.info(f"Exporting records to {redact_password(target)}\n{self.df.select(pl.len())}")

        write_to_target(self, target, connspec, if_exists, with_metadata=with_metadata)
