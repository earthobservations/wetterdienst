# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The charts of the results: Altair draws them as Vega-Lite specifications, vl-convert renders them (GH-3238).

Two charts, one for each thing the library plots:

- `values_chart`: a row of lines and markers for each parameter, a colour for each station;
- `stations_chart`: the stations as points on a map of the country borders, a colour for each dataset.

A chart is a Vega-Lite specification and holds all its data, so the same chart is a page (`to_html`) or an image
(`render_image`), and drawing one needs no browser and fetches nothing: the map's borders come with the package
(`natural_earth_50m_countries.topojson`, Natural Earth, public domain). Altair and vl-convert are the `plotting`
extra and are imported where a chart is drawn, never at import.

The data goes into a chart as the text of a CSV file, written by polars in one call (`_inline_data`): Altair raises a
`MaxRowsError` for a frame of more than 5000 rows, and the ways round it that are global state (`disable_max_rows`) or
write a file (the `json` transformer) are no way for a server. Text is no frame and no list of records, so the limit
does not apply, 87,000 points build in a tenth of a second, and nothing is shared between two charts.
"""

from __future__ import annotations

import contextlib
import csv
import functools
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
from importlib import resources
from typing import TYPE_CHECKING, Any

import polars as pl

from wetterdienst.exceptions import ImageTooLargeError
from wetterdienst.util.extras import import_optional

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    import altair as alt

#: the font of every chart. Liberation Sans is carried by vl-convert itself, so an image looks the same wherever it is
#: drawn and needs no font of the system (a family that is installed nowhere draws no text at all); the rest of the
#: list is what a browser takes for the html page, which has no Liberation Sans of its own
FONT = "Liberation Sans, Arial, Helvetica, sans-serif"
#: the size in pixels of a chart that nothing gives another: a chart is `DEFAULT_WIDTH` wide, and as high as
#: `DEFAULT_HEIGHT`, or `ROW_HEIGHT` for each row of parameters in a chart that has rows
DEFAULT_WIDTH, DEFAULT_HEIGHT = 700, 500
ROW_HEIGHT = 300
#: where a chart keeps what `render_image` needs to know about it (`usermeta` is Vega-Lite's place for it, which no
#: renderer reads): the size it is drawn at, and the rows of parameters, a chart that cannot say its own size
_META = "wetterdienst"

#: width in pixels of the whole world at zoom 0 of the map `StationsResult` fits its extent to (512 px tiles)
MAP_WORLD_PIXELS = 512
#: the padding of the station map in pixels
_MAP_PADDING = {"left": 10, "right": 10, "top": 10, "bottom": 10}


#: taken whenever a chart is drawn: vl-convert 2 has its settings for the whole process, and the one that holds no
#: address is ours for the time of a render. Reentrant, since a render measures and compiles inside it
_VL_CONVERT = threading.RLock()


@contextlib.contextmanager
def vl_convert(task: str = "Rendering an image") -> Generator[Any]:
    """Give vl-convert for a render, with no address let through to it, or raise the `MissingDependencyError`.

    A chart holds all its data, so none is needed. vl-convert 2 has no argument of a call for it: the allowed addresses
    are its configuration, which is that of the whole process, so they are set to none for the time of the render and
    are what the caller had set afterwards (a chart of the caller's own, with data from an address, still works in the
    same process). Renders of this library take turns on that; a thread of the caller that draws with vl-convert itself
    at the same moment meets no address allowed, which is the one thing this cannot help. A chart that names an address
    is refused before it gets here (`_refuse_addresses`), which needs no setting of the process.
    """
    vlc = import_optional("vl_convert", task, extra="plotting")
    with _VL_CONVERT:
        kept = vlc.get_config()["allowed_base_urls"]
        changed = kept != []
        if changed:
            vlc.configure(allowed_base_urls=[])
        try:
            yield vlc
        finally:
            if changed:
                vlc.configure(allowed_base_urls=kept)


def _refuse_addresses(node: Any, key: str = "") -> None:  # noqa: ANN401
    """Raise a `ValueError` for a specification that reads data or an image from an address (a Vega-Lite or a Vega one).

    The charts of the library hold their data, so none has one; a chart of the caller's with one is not drawn here.
    """
    if isinstance(node, dict):
        if (key == "data" and "url" in node) or node.get("mark") == "image" or node.get("type") == "image":
            msg = "A chart that reads its data or an image from a URL is not drawn: charts here hold their data."
            raise ValueError(msg)
        for name, child in node.items():
            _refuse_addresses(child, name)
    elif isinstance(node, list):
        for child in node:
            _refuse_addresses(child, key)


_TREE_SHAKER = re.compile(r"tree-shaker; pass=\d+\s*$")


@contextlib.contextmanager
def _without_tree_shaker_lines() -> Generator[None]:
    """Keep the `tree-shaker; pass=N` lines vl-convert 2 writes when it makes its JavaScript bundle off the stderr.

    The first inline page of a process makes it, and the lines are no use to anyone (a command line that writes a page
    to stdout would put seven of them on the terminal). The descriptor of the process is taken for the call, and
    whatever else was written to it meanwhile, by a thread of the caller or by the bundle, is written back after, but
    for those lines.
    """
    try:
        sys.stderr.flush()
        saved = os.dup(2)
    except (OSError, ValueError):
        yield
        return
    with tempfile.TemporaryFile() as captured:
        os.dup2(captured.fileno(), 2)
        try:
            yield
        finally:
            os.dup2(saved, 2)
            os.close(saved)
            captured.seek(0)
            kept = [
                line
                for line in captured.read().decode(errors="replace").splitlines(keepends=True)
                if not _TREE_SHAKER.match(line)
            ]
            if kept:
                sys.stderr.write("".join(kept))
                sys.stderr.flush()


def altair() -> Any:  # noqa: ANN401 -- the module, optional
    """Give Altair, or raise the `MissingDependencyError` that says to install the `plotting` extra."""
    return import_optional("altair", "Plotting", extra="plotting")


def _meta(
    width: int, height: int, rows: int | None = None, points: int | None = None, *, station_map: bool = False
) -> dict[str, dict[str, int]]:
    """Give the `usermeta` of a chart: the size it is drawn at, the rows of parameters it has and its points.

    The station map says so (`map`): its labels are placed where it is drawn (`_with_placed_labels`).

    The points are the rows of its data, written down where the chart is built: a label of a row of parameters can
    hold a line break, so the lines of the CSV text are no count of them.
    """
    meta = {"width": width, "height": height}
    if rows:
        meta["rows"] = rows
    if points is not None:
        meta["points"] = points
    if station_map:
        meta["map"] = 1
    return {_META: meta}


def _style(chart: alt.TopLevelMixin, *, view_stroke: str | None = None, background: str = "white") -> alt.TopLevelMixin:
    """Give a finished chart the font and the background that every chart of the library has, white unless told."""
    configured = chart.configure(font=FONT, background=background)
    # altair wraps `configure` in its `use_signature` decorator, whose result ty 1.5 types as an unsolved `R`
    return configured.configure_view(stroke=view_stroke)  # ty: ignore[missing-attribute]


def _utc_text(timestamp: pl.Expr) -> pl.Expr:
    """Write a timestamp as ISO 8601 text in UTC, which every JavaScript engine reads as the same instant."""
    return timestamp.dt.convert_time_zone("UTC").dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _inline_data(df: pl.DataFrame, parse: dict[str, str]) -> Any:  # noqa: ANN401
    """Give the rows of a frame as the CSV text of an inline dataset, with the types of its columns.

    `parse` is needed for every column: Vega-Lite would read the station id `00433` as the number 433.
    """
    alt = altair()
    return alt.InlineData(values=df.write_csv(), format=alt.CsvDataFormat(type="csv", parse=parse))


def empty_chart() -> alt.TopLevelMixin:
    """Give the chart of a result that has no rows: an empty frame, drawn at the default size."""
    alt = altair()
    chart = (
        alt.Chart(alt.InlineData(values=[]))
        .mark_point()
        .properties(
            width=DEFAULT_WIDTH,
            height=DEFAULT_HEIGHT,
            autosize=alt.AutoSizeParams(type="fit", contains="padding"),
            usermeta=_meta(DEFAULT_WIDTH, DEFAULT_HEIGHT),
        )
    )
    return _style(chart)


def values_chart(df: pl.DataFrame, *, tooltip: str | None = None) -> alt.TopLevelMixin:
    r"""Draw the values chart: lines and markers, a row for each parameter with an y axis of its own.

    Args:
        df: The long frame with `station_id`, `parameter` (the label of the row; a line break written `\\n` is drawn
            as one), `timestamp` (a datetime) and `value`, and the column `tooltip` names where the markers say more.
        tooltip: The column of `df` the marker shows beside the station, the time and the value.

    Returns:
        The chart, `ROW_HEIGHT` pixels high for each row and `DEFAULT_WIDTH` wide: the size of the image it makes
        unless `render_image` is given another.

    """
    alt = altair()
    # a station can have no timestamp that is not in UTC: the instant is what is drawn, and the scale is UTC
    frame = df.with_columns(_utc_text(pl.col("timestamp")).alias("timestamp"))
    columns = ["station_id", "parameter", "timestamp", "value"]
    parse = {"station_id": "string", "parameter": "string", "timestamp": "date", "value": "number"}
    if tooltip:
        columns.append(tooltip)
        parse[tooltip] = "string"
    rows = frame.get_column("parameter").unique(maintain_order=True).to_list()
    stations = frame.get_column("station_id").unique(maintain_order=True).to_list()
    cell_width, cell_height = _cell(DEFAULT_WIDTH, ROW_HEIGHT * len(rows), len(rows))
    shown = [
        alt.Tooltip("station_id:N", title="station"),
        alt.Tooltip("timestamp:T", title="time", format="%Y-%m-%d %H:%M", timeUnit="utcyearmonthdatehoursminutes"),
        alt.Tooltip("value:Q"),
    ]
    if tooltip:
        shown.append(alt.Tooltip(f"{tooltip}:N", title=tooltip))
    chart = (
        alt.Chart(_inline_data(frame.select(columns), parse))
        .mark_line(point=alt.OverlayMarkDef(size=14), strokeWidth=1)
        .encode(
            x=alt.X("timestamp:T", scale=alt.Scale(type="utc"), axis=alt.Axis(title=None, labelFlush=False)),
            y=alt.Y("value:Q", scale=alt.Scale(zero=False), axis=alt.Axis(title=None)),
            color=alt.Color(
                "station_id:N",
                scale=alt.Scale(domain=stations),
                legend=alt.Legend(
                    title="station_id",
                    orient="top",
                    direction="horizontal",
                    # every station has its entry, and a row of them is as wide as the picture
                    symbolLimit=0,
                    columns=_legend_columns(stations, DEFAULT_WIDTH),
                ),
            ),
            tooltip=shown,
        )
        .properties(width=cell_width, height=cell_height)
        # zoom and pan along the time with the wheel and a drag, a double click resets: the page only, an image has
        # no pointer. The values are not bound, each row keeps its own range
        .interactive(bind_y=False)
        .facet(
            row=alt.Row(
                "parameter:N",
                title=None,
                sort=rows,
                header=alt.Header(
                    labelOrient="top",
                    labelAnchor="start",
                    labelAngle=0,
                    labelLimit=0,
                    # Vega draws a line break of a string as a space: an array of lines is drawn as lines
                    labelExpr="split(datum.value, '\\n')",
                ),
            )
        )
        .resolve_scale(y="independent")
        .properties(usermeta=_meta(DEFAULT_WIDTH, ROW_HEIGHT * len(rows), len(rows), frame.height))
    )
    return _style(chart, view_stroke="#ddd")


def _legend_columns(entries: list[str], width: int) -> int:
    """Give the number of entries of a horizontal legend that fit a row of a picture of `width` pixels.

    Vega-Lite does not wrap a horizontal legend by itself, and the legend of 30 stations is wider than the picture.
    An entry is a symbol and the text, which the font sets at about 7 pixels a character.
    """
    entry = max((len(str(label)) for label in entries), default=1) * 7 + 40
    return max(1, (width - 30) // entry)


def _cell(width: int, height: int, rows: int) -> tuple[int, int]:
    """Guess the size of the plot area of one row of the values chart for a picture of `width` x `height` pixels.

    What is around it (the axis of the row, the legend, the label of the row, the padding) is not known until
    the chart is drawn, so this is where `_fit_rows` starts.
    """
    return max(10, width - 90), max(10, (height - 70) // rows - 45)


#: the distance in pixels within which a dot crowds a station, and the most dots a map counts it for: above that the
#: stations are placed in the order of their names, as counting them is the work of a pair of dots
_CROWD_RADIUS = 45
#: the names of the layers of the map that its labels are placed by (Vega names their marks `<name>_marks`)
_DOTS, _ANCHORS = "dots", "anchors"
_CROWD_MAX_DOTS = 1_500


def _crowding(stations: pl.DataFrame, dots: pl.DataFrame, center: dict[str, float], scale: float) -> pl.Series:
    """Count the dots of other stations within `_CROWD_RADIUS` pixels of each station of a map of `scale` px per radian.

    The dots of the station itself in its other datasets are no neighbours. The labels are placed the most crowded
    station first (`_with_placed_labels`): one with few neighbours finds a place free late as well, one in a crowd does
    not.
    """
    if dots.height > _CROWD_MAX_DOTS:
        return pl.Series("crowd", [0] * stations.height, dtype=pl.Int64)

    def pixels(frame: pl.DataFrame) -> pl.DataFrame:
        return frame.select(
            "name",
            (scale * (pl.col("longitude") - center["lon"]).radians()).alias("x"),
            (scale * (pl.col("latitude").radians() / 2 + math.pi / 4).tan().log()).alias("y"),
        )

    own = pixels(stations).with_row_index("row")
    other = pixels(dots).rename({"name": "name2", "x": "x2", "y": "y2"})
    near = own.join(other, how="cross").filter(
        (pl.col("name") != pl.col("name2"))
        & (((pl.col("x") - pl.col("x2")) ** 2 + (pl.col("y") - pl.col("y2")) ** 2) < _CROWD_RADIUS**2)
    )
    counts = own.select("row").join(near.group_by("row").len(), on="row", how="left").sort("row")
    return counts.get_column("len").cast(pl.Int64).fill_null(0).alias("crowd")


def stations_chart(
    df: pl.DataFrame,
    *,
    center: dict[str, float],
    zoom: float,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
) -> alt.TopLevelMixin:
    """Draw the station map: the stations on the borders of the countries, a colour for each dataset, a label for each.

    Args:
        df: The frame with `longitude`, `latitude`, `name` (the label of the station) and `dataset` (what colours it).
        center: The `lat` and `lon` the map is centred on.
        zoom: The zoom of the map, as a map of 512 px tiles counts it, which is how far the extent of the stations
            is shown (`_fit_map_view` of the results); the same zoom shows the same part of the world at any size.
        width: The width of the picture in pixels.
        height: The height of the picture in pixels.

    Returns:
        The chart, `width` x `height` pixels as an image, the legend and the padding included.

    """
    alt = altair()
    frame = df.select("longitude", "latitude", "name", "dataset")
    points = alt.Chart(
        _inline_data(frame, {"longitude": "number", "latitude": "number", "name": "string", "dataset": "string"})
    )
    datasets = frame.get_column("dataset").unique(maintain_order=True).to_list()
    position = {"longitude": "longitude:Q", "latitude": "latitude:Q"}
    # the countries, drawn from the file that comes with the package: no tile is fetched
    scale = MAP_WORLD_PIXELS * 2**zoom / (2 * math.pi)
    land = alt.Chart(world_borders(_visible(center, scale, width, height))).mark_geoshape(
        fill="#f4f1ea", stroke="#a9a49a", strokeWidth=0.6
    )
    dots = (
        points.mark_circle(size=60, opacity=0.95, stroke="white", strokeWidth=0.8)
        .encode(
            **position,
            color=alt.Color(
                "dataset:N",
                scale=alt.Scale(domain=datasets),
                legend=alt.Legend(title="dataset", orient="top", direction="horizontal"),
            ),
            tooltip=[alt.Tooltip("name:N", title="station"), alt.Tooltip("dataset:N")],
        )
        .properties(name=_DOTS)
    )
    # a station has one label, whatever the number of its datasets, and the stations are taken the most crowded first
    # and then by name, which is the order the labels are placed in: the same stations give the same labels. The
    # invisible points of these stations are what the labels are placed round (`_with_placed_labels`)
    named = frame.sort("name", "longitude", "latitude").unique(subset=["name"], keep="first", maintain_order=True)
    named = named.with_columns(_crowding(named, frame, center, scale))
    named = named.sort(["crowd", "name"], descending=[True, False])
    anchors = alt.Chart(
        _inline_data(
            named,
            {"longitude": "number", "latitude": "number", "name": "string", "dataset": "string", "crowd": "number"},
        )
    )
    invisible = anchors.mark_circle(size=1, opacity=0).encode(**position).properties(name=_ANCHORS)
    # as a chart alone, one that is saved with Altair, a label is to the right of its station, to the left of those in
    # the right half of the map, where it would leave the picture. Drawn twice, the first time as a white halo that
    # keeps it readable over a border
    middle = center["lon"]
    labels = []
    for keep, align, offset in (
        (alt.datum.longitude <= middle, "left", 7),
        (alt.datum.longitude > middle, "right", -7),
    ):
        text = anchors.transform_filter(keep)
        halo = {"color": "white", "stroke": "white", "strokeWidth": 3, "strokeJoin": "round"}
        labels.append(text.mark_text(align=align, dx=offset, fontSize=10, **halo).encode(**position, text="name:N"))
        labels.append(
            text.mark_text(align=align, dx=offset, fontSize=10, color="#222").encode(**position, text="name:N")
        )
    chart = (
        alt.layer(land, dots, invisible, *labels)
        .project(
            type="mercator",
            center=[center["lon"], center["lat"]],
            scale=scale,
        )
        .properties(
            width=width,
            height=height,
            padding=_MAP_PADDING,
            autosize=alt.AutoSizeParams(type="fit", contains="padding"),
            usermeta=_meta(width, height, points=frame.height, station_map=True),
            view=alt.ViewConfig(fill="#e3edf4", stroke=None),
        )
    )
    return _style(chart)


@functools.cache
def _world() -> dict[str, Any]:
    """Read the countries of the world from the file of the package, once."""
    text = resources.files("wetterdienst.io").joinpath("natural_earth_50m_countries.topojson").read_text("utf-8")
    return json.loads(text)


def _renumbered(node: Any, new: dict[int, int]) -> Any:  # noqa: ANN401
    """Give a TopoJSON geometry the numbers its arcs have in a list of fewer arcs; a reversed arc is `~index`."""
    if isinstance(node, int):
        return new[node] if node >= 0 else ~new[~node]
    return [_renumbered(child, new) for child in node]


def _arcs_of(node: Any) -> Iterable[int]:  # noqa: ANN401
    """Give the indexes of the arcs of a TopoJSON geometry."""
    if isinstance(node, int):
        yield node if node >= 0 else ~node
    else:
        for child in node:
            yield from _arcs_of(child)


def world_borders(view: tuple[float, float, float, float] | None = None) -> Any:  # noqa: ANN401
    """Give the borders and coastlines of the world as a dataset: Natural Earth 1:50m, public domain.

    The file is the countries of `ne_50m_admin_0_countries` as TopoJSON (742 KB), and is read from the package. Each
    country has its bounding box in it: of a `view` (west, south, east, north, in degrees) only the countries that
    reach into it are given, with the arcs they need, as the whole file is 20 times what a map of a region draws and
    drawing it takes seconds.
    """
    alt = altair()
    topology = _world()
    if view is not None:
        west, south, east, north = view
        countries = topology["objects"]["countries"]
        kept = [
            geometry
            for geometry in countries["geometries"]
            if geometry["bbox"][0] <= east
            and geometry["bbox"][2] >= west
            and geometry["bbox"][1] <= north
            and geometry["bbox"][3] >= south
        ]
        used = sorted({index for geometry in kept for index in _arcs_of(geometry["arcs"])})
        new = {old: position for position, old in enumerate(used)}
        topology = {
            **topology,
            "objects": {
                "countries": {
                    **countries,
                    "geometries": [{**geometry, "arcs": _renumbered(geometry["arcs"], new)} for geometry in kept],
                }
            },
            "arcs": [topology["arcs"][index] for index in used],
        }
    return alt.Data(values=topology, format=alt.DataFormat(type="topojson", feature="countries"))


def _visible(center: dict[str, float], scale: float, width: int, height: int) -> tuple[float, float, float, float]:
    """Give the longitudes and latitudes a mercator map of `scale` pixels to the radian shows, with room to spare."""
    spare = 1.3
    half_width = math.degrees(width / 2 / scale) * spare
    middle = math.log(math.tan(math.pi / 4 + math.radians(max(-85.0, min(85.0, center["lat"]))) / 2))
    half_height = height / 2 / scale * spare
    north = math.degrees(math.atan(math.sinh(middle + half_height)))
    south = math.degrees(math.atan(math.sinh(middle - half_height)))
    return center["lon"] - half_width, south, center["lon"] + half_width, north


# --------------------------------------------------------------------------------------------------------------
# the size of an image
# --------------------------------------------------------------------------------------------------------------

#: the points of a PDF page for a pixel of the picture: 72 points to the inch, 96 pixels to the inch
_PDF_POINTS_PER_PIXEL = 0.75
#: the autosize of a chart whose width and height are the whole picture, axes, legend and padding included
_FIT = {"type": "fit", "contains": "padding"}
#: the root of an SVG: its size, in pixels
_SVG_ROOT = re.compile(r'(<svg\b[^>]*?)\swidth="([\d.]+)"\sheight="([\d.]+)"')
#: the rows of the data above which a measuring render is given a cut down copy
_MEASURED_ROWS = 4000


def _csv_rows(text: str) -> int:
    """Count the rows of CSV text, a line break inside a quoted field being no row."""
    return max(0, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)


def count_points(chart: alt.TopLevelMixin) -> int:
    """Count the points a chart draws: the rows of its data, which a page embeds as well.

    A chart of the library says how many it has (`usermeta`); the rows of a chart without that are those of its
    largest inline dataset.
    """
    spec = chart.to_dict()
    points = _spec_meta(spec).get("points")
    if points is not None:
        return points
    return max((_csv_rows(data) for data in spec.get("datasets", {}).values() if isinstance(data, str)), default=0)


def default_size(chart: alt.TopLevelMixin) -> tuple[int, int]:
    """Give the size in pixels a chart is drawn at where nothing asks for another."""
    meta = _spec_meta(chart.to_dict())
    return meta.get("width", DEFAULT_WIDTH), meta.get("height", DEFAULT_HEIGHT)


def _spec_meta(spec: dict[str, Any]) -> dict[str, int]:
    return spec.get("usermeta", {}).get(_META, {})


def sized_spec(chart: alt.TopLevelMixin, width: int | None = None, height: int | None = None) -> dict[str, Any]:
    """Give the specification of a chart that is exactly `width` x `height` pixels, the sizes left out the default.

    Vega-Lite's `width` and `height` are those of the plot area, so a chart drawn at 700 x 500 is 712 x 528 pixels
    once its axes and padding are added. A chart of one view (the map) is told to fit: its `width` and
    `height` are then the whole picture. A chart of rows cannot be (`autosize: fit` is not for facets), so it is
    drawn once, small, to see what its axes, legend and labels take, and its plot areas are those that leave the rest;
    what the whole numbers of pixels leave over goes to the padding.
    """
    return _sized(chart, width, height)[0]


def drawn_size(chart: alt.TopLevelMixin, width: int | None = None, height: int | None = None) -> tuple[float, float]:
    """Give the size in pixels the picture of a chart really has, before `scale`.

    That is the size asked for, unless the chart is a chart of rows too small for its labels, legend and axes: it is
    then the smallest that holds them, which is more than was asked for (4 rows at 1 x 1 pixel are 130 x 306).
    """
    if _spec_meta(chart.to_dict()).get("rows"):
        return _sized(chart, width, height)[1:]
    default_width, default_height = default_size(chart)
    return width or default_width, height or default_height


def _sized(chart: alt.TopLevelMixin, width: int | None, height: int | None) -> tuple[dict[str, Any], float, float]:
    """Give the specification of `sized_spec` and the size in pixels of the picture it draws."""
    spec = chart.to_dict()
    _refuse_addresses(spec)
    # zoom and pan are the page's: a picture has no pointer, and vl-convert 2 writes to stderr that it has no window
    spec.pop("params", None)
    meta = _spec_meta(spec)
    wide, high = width or meta.get("width", DEFAULT_WIDTH), height or meta.get("height", DEFAULT_HEIGHT)
    rows = meta.get("rows")
    if rows:
        return spec, *_fit_rows(spec, wide, high, rows)
    spec.update(width=wide, height=high, autosize=_FIT)
    return spec, wide, high


def _fit_rows(spec: dict[str, Any], width: int, height: int, rows: int) -> tuple[float, float]:
    """Set the plot area of a row and the padding of a chart so that it is `width` x `height` pixels.

    Gives the size the picture has: that, or the smallest size that holds its labels where `width` x `height` is less.
    """
    cell = spec["spec"]
    cell["width"], cell["height"] = _cell(width, height, rows)
    legend = cell["encoding"]["color"]["legend"]
    legend["columns"] = _legend_columns(cell["encoding"]["color"]["scale"]["domain"], width)
    spec["padding"] = {"left": 5, "right": 5, "top": 5, "bottom": 5}
    measuring = _thinned(spec)
    measured_width, measured_height = _measure(measuring)
    # drawing again after a change of the plot area, which can change how the legend wraps: a few rounds settle it
    for _ in range(4):
        missing_width, missing_height = width - measured_width, height - measured_height
        if not missing_width and not missing_height:
            break
        cell["width"] = max(1, cell["width"] + missing_width)
        # the rows share what is missing, and what does not divide goes to the padding below
        cell["height"] = max(1, cell["height"] + missing_height // rows)
        measuring["spec"].update(width=cell["width"], height=cell["height"])
        measured_width, measured_height = _measure(measuring)
    # the whole numbers of pixels may leave a few: they are padding, as are those a chart too small for its
    # legend and axes cannot lose (the plot area is not less than a pixel)
    spec["padding"]["right"] += max(0, math.ceil(width - measured_width))
    spec["padding"]["bottom"] += max(0, math.ceil(height - measured_height))
    return max(float(width), measured_width), max(float(height), measured_height)


def _measure(spec: dict[str, Any]) -> tuple[float, float]:
    """Draw a specification as SVG and read the size of the picture."""
    with vl_convert() as vlc:
        svg = vlc.vegalite_to_svg(spec)
    root = _SVG_ROOT.search(svg)
    if root is None:
        msg = "vl-convert wrote an SVG without a size"
        raise RuntimeError(msg)
    return float(root.group(2)), float(root.group(3))


def _thinned(spec: dict[str, Any]) -> dict[str, Any]:
    """Give the specification with the data cut down to what shapes the axes and the legend, where there is much.

    The picture's size does not depend on how many points a line has, but a measuring render pays for all of them
    (2.5 s for 87,000). The first, the last, the lowest and the highest point of each line are kept: they hold the
    same stations, the same time and value ranges and so the same ticks, labels and legend.
    """
    name = spec.get("data", {}).get("name")
    data = spec.get("datasets", {}).get(name)
    points = _spec_meta(spec).get("points")
    if not isinstance(data, str) or (points if points is not None else _csv_rows(data)) <= _MEASURED_ROWS:
        return {**spec, "spec": dict(spec["spec"])}
    frame = pl.read_csv(io.StringIO(data), infer_schema_length=0).with_row_index("_row")
    value = pl.col("value").cast(pl.Float64)
    kept = (
        frame.group_by("parameter", "station_id")
        .agg(
            pl.col("_row").first().alias("first"),
            pl.col("_row").last().alias("last"),
            # a null sorts first, and is no lowest value
            pl.col("_row").sort_by(value, nulls_last=True).first().alias("lowest"),
            pl.col("_row").sort_by(value, descending=True, nulls_last=True).first().alias("highest"),
        )
        .select(pl.concat_list("first", "last", "lowest", "highest").explode().unique().alias("_row"))
    )
    thin = frame.join(kept, on="_row").sort("_row").drop("_row")
    return {**spec, "spec": dict(spec["spec"]), "datasets": {**spec["datasets"], name: thin.write_csv()}}


# --------------------------------------------------------------------------------------------------------------
# the page and the images
# --------------------------------------------------------------------------------------------------------------


class _HtmlSafeEncoder(json.JSONEncoder):
    r"""Write JSON that cannot end the script it is put in: `<`, `>`, `&` are written as `\u003c`, `\u003e`, `\u0026`.

    Altair puts the specification into the page as it is, so a station named `</script><script>...` would be
    markup. These characters are in the strings of the JSON only, where the escapes read as the characters.
    """

    def encode(self, o: object) -> str:
        """Encode as JSON, with no character that is markup."""
        return super().encode(o).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


#: the sides of the point of a station a label is tried on, in this order
_SIDES = ["right", "left", "top", "bottom", "top-right", "top-left", "bottom-right", "bottom-left"]
#: the distances in pixels from the point of a station at which a label is tried, on each of the `_SIDES` in turn: the
#: first side and distance where it is clear is where it is put, so a label is as near to its dot as there is room
_LABEL_OFFSETS = (6, 14, 24)
_LABEL_ANCHORS = _SIDES * len(_LABEL_OFFSETS)
_LABEL_DISTANCES = [offset for offset in _LABEL_OFFSETS for _ in _SIDES]


def _with_placed_labels(vega: dict[str, Any]) -> dict[str, Any]:
    """Give the Vega of the station map its labels placed by Vega's `label` transform.

    A label is placed round the point of its station, on the first side and at the first distance of `_LABEL_ANCHORS`
    where it is clear of the other labels and of every dot, and is hidden (`opacity` 0) where there is none: every dot
    stays, and the page has the name of each in its tooltip. The stations come in the order of the data, the most
    crowded first (`_crowding`), and the same stations are placed the same. The text layers Vega-Lite wrote (a label
    on the right or the left, as the chart is when it is not drawn here) give way to the two that are placed, the white
    halo and the text.
    """
    marks = vega["marks"]
    names = {mark["name"] for mark in marks}
    dots, anchors = f"{_DOTS}_marks", f"{_ANCHORS}_marks"
    if not {dots, anchors} <= names:
        msg = (
            f"The Vega of the station map has no marks {dots} and {anchors}, only {sorted(names)}: no labels to place."
        )
        raise ValueError(msg)

    def label(name: str, update: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": name,
            "type": "text",
            "from": {"data": anchors},
            "encode": {
                "update": {
                    "font": {"value": FONT},
                    "fontSize": {"value": 10},
                    "text": {"signal": "datum.datum.name"},
                    **update,
                }
            },
            "transform": [
                {
                    "type": "label",
                    "avoidMarks": [dots],
                    "anchor": _LABEL_ANCHORS,
                    "offset": _LABEL_DISTANCES,
                    "size": {"signal": "[width, height]"},
                }
            ],
        }

    halo = {"fill": {"value": "white"}, "stroke": {"value": "white"}, "strokeWidth": {"value": 3}}
    placed = [
        label("label_halo", {**halo, "strokeJoin": {"value": "round"}}),
        label("label_text", {"fill": {"value": "#222"}}),
    ]
    position = next(index for index, mark in enumerate(marks) if mark["type"] == "text")
    kept = [mark for mark in marks if mark["type"] != "text"]
    vega["marks"] = [*kept[:position], *placed, *kept[position:]]
    return vega


def _vega_of(spec: dict[str, Any]) -> dict[str, Any]:
    """Compile a Vega-Lite specification of a chart of the library to Vega, with the labels of a map placed."""
    _refuse_addresses(spec)
    with vl_convert() as vlc:
        vega = vlc.vegalite_to_vega(spec)
    _refuse_addresses(vega)
    return _with_placed_labels(vega) if _spec_meta(spec).get("map") else vega


def chart_to_html(chart: alt.TopLevelMixin, *, inline: bool = True) -> str:
    """Write a chart as an html page, with Vega inline, which works offline, or from the CDN (a few kilobytes).

    Vega inline is bundled by vl-convert, so that is needed for it. The page of a station map is the Vega that is drawn
    as an image (`_vega_of`), which vl-convert compiles from the chart: its labels are placed in the browser as they are
    in a picture, and it needs vl-convert inline or not. A chart saved with Altair's own `to_html` is Vega-Lite, with
    every label on the side of its dot.
    """
    spec = chart.to_dict()
    _refuse_addresses(spec)
    is_map = bool(_spec_meta(spec).get("map"))
    if not (inline or is_map):
        return chart.to_html(inline=False, json_kwds={"cls": _HtmlSafeEncoder})
    with vl_convert("Rendering an html page"), _without_tree_shaker_lines():
        if not is_map:
            return chart.to_html(inline=True, json_kwds={"cls": _HtmlSafeEncoder})
        alt = altair()
        return alt.utils.spec_to_html(
            _vega_of(sized_spec(chart)),
            mode="vega",
            vega_version=alt.VEGA_VERSION,
            vegaembed_version=alt.VEGAEMBED_VERSION,
            json_kwds={"cls": _HtmlSafeEncoder},
            template="inline" if inline else "standard",
        )


def render(
    chart: alt.TopLevelMixin,
    fmt: str,
    *,
    width: int | None,
    height: int | None,
    scale: float | None,
    max_side: int | None = None,
) -> bytes:
    """Draw a chart as `png`, `jpg`, `svg` or `pdf` with vl-convert, in this process, with no browser.

    The size of the picture is `width` x `height` pixels, times `scale`. A PNG and a JPG have that many pixels; an SVG
    says that size in its root, and is a vector: its drawing is the same at every scale; the page of a PDF is that
    size in points at 96 pixels to the inch, which is 0.75 point to the pixel (a picture of 700 x 500 pixels is a page
    of 525 x 375 points, as it was).

    Raises:
        ImageTooLargeError: a side of the picture drawn, `scale` applied, is more than `max_side` pixels. The size
            is that of the picture and not the size asked for, which a chart too small for its labels exceeds.

    """
    with vl_convert() as vlc:
        spec, drawn_width, drawn_height = _sized(chart, width, height)
        factor = 1.0 if scale is None else scale
        if max_side is not None and max(drawn_width, drawn_height) * factor > max_side:
            raise ImageTooLargeError(drawn_width * factor, drawn_height * factor, max_side)
        # a map is Vega with its labels placed, any other chart is Vega-Lite
        vega = _vega_of(spec) if _spec_meta(spec).get("map") else None
        if fmt == "png":
            return vlc.vega_to_png(vega, scale=factor) if vega else vlc.vegalite_to_png(spec, scale=factor)
        if fmt == "jpg":
            return vlc.vega_to_jpeg(vega, scale=factor) if vega else vlc.vegalite_to_jpeg(spec, scale=factor)
        svg = vlc.vega_to_svg(vega) if vega else vlc.vegalite_to_svg(spec)
    if fmt == "pdf":
        # the page of a picture of 700 x 500 px is 525 x 375 pt, 96 px to the inch, as the browser that drew it before
        return vlc.svg_to_pdf(_scaled_svg(svg, _PDF_POINTS_PER_PIXEL * factor))
    if fmt == "svg":
        return _scaled_svg(svg, factor).encode()
    msg = f"{fmt!r} is no image vl-convert draws"
    raise KeyError(msg)


def _scaled_svg(svg: str, scale: float) -> str:
    """Write the size of an SVG `scale` times as large; the drawing is a vector and its `viewBox` stays."""
    if scale == 1:
        return svg

    def scaled(match: re.Match[str]) -> str:
        return f'{match.group(1)} width="{float(match.group(2)) * scale:g}" height="{float(match.group(3)) * scale:g}"'

    return _SVG_ROOT.sub(scaled, svg, count=1)
