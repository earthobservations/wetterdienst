## wetterdienst.io.charts

*module*

The charts of the results: Altair draws them as Vega-Lite specifications, vl-convert renders them (GH-3238).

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

### wetterdienst.io.charts.vl_convert

```python
vl_convert(task: str = 'Rendering an image') -> Iterator[Any]
```

Give vl-convert for a render, with no address let through to it, or raise the `MissingDependencyError`.

A chart holds all its data, so none is needed. vl-convert 2 has no argument of a call for it: the allowed addresses
are its configuration, which is that of the whole process, so they are set to none for the time of the render and
are what the caller had set afterwards (a chart of the caller's own, with data from an address, still works in the
same process). Renders of this library take turns on that; a thread of the caller that draws with vl-convert itself
at the same moment meets no address allowed, which is the one thing this cannot help. A chart that names an address
is refused before it gets here (`_refuse_addresses`), which needs no setting of the process.

### wetterdienst.io.charts.altair

```python
altair() -> Any
```

Give Altair, or raise the `MissingDependencyError` that says to install the `plotting` extra.

### wetterdienst.io.charts.empty_chart

```python
empty_chart() -> alt.TopLevelMixin
```

Give the chart of a result that has no rows: an empty frame, drawn at the default size.

### wetterdienst.io.charts.values_chart

```python
values_chart(df: pl.DataFrame, tooltip: str | None = None) -> alt.TopLevelMixin
```

Draw the values chart: lines and markers, a row for each parameter with an y axis of its own.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | The long frame with `station_id`, `parameter` (the label of the row; a line break written `\\n` is drawn as one), `timestamp` (a datetime) and `value`, and the column `tooltip` names where the markers say more. |
| `tooltip` | str \| None | The column of `df` the marker shows beside the station, the time and the value. |

**Returns**

| type | description |
| --- | --- |
| alt.TopLevelMixin | The chart, `ROW_HEIGHT` pixels high for each row and `DEFAULT_WIDTH` wide: the size of the image it makes |
| alt.TopLevelMixin | unless `render_image` is given another. |

### wetterdienst.io.charts.stations_chart

```python
stations_chart(
    df: pl.DataFrame,
    center: dict[str, float],
    zoom: float,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT
) -> alt.TopLevelMixin
```

Draw the station map: the stations on the borders of the countries, a colour for each dataset, a label for each.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | The frame with `longitude`, `latitude`, `name` (the label of the station) and `dataset` (what colours it). |
| `center` | dict[str, float] | The `lat` and `lon` the map is centred on. |
| `zoom` | float | The zoom of the map, as a map of 512 px tiles counts it, which is how far the extent of the stations is shown (`_fit_map_view` of the results); the same zoom shows the same part of the world at any size. |
| `width` | int | The width of the picture in pixels. |
| `height` | int | The height of the picture in pixels. |

**Returns**

| type | description |
| --- | --- |
| alt.TopLevelMixin | The chart, `width` x `height` pixels as an image, the legend and the padding included. |

### wetterdienst.io.charts.world_borders

```python
world_borders(view: tuple[float, float, float, float] | None = None) -> Any
```

Give the borders and coastlines of the world as a dataset: Natural Earth 1:50m, public domain.

The file is the countries of `ne_50m_admin_0_countries` as TopoJSON (742 KB), and is read from the package. Each
country has its bounding box in it: of a `view` (west, south, east, north, in degrees) only the countries that
reach into it are given, with the arcs they need, as the whole file is 20 times what a map of a region draws and
drawing it takes seconds.

### wetterdienst.io.charts.count_points

```python
count_points(chart: alt.TopLevelMixin) -> int
```

Count the points a chart draws: the rows of its data, which a page embeds as well.

A chart of the library says how many it has (`usermeta`); the rows of a chart without that are those of its
largest inline dataset.

### wetterdienst.io.charts.default_size

```python
default_size(chart: alt.TopLevelMixin) -> tuple[int, int]
```

Give the size in pixels a chart is drawn at where nothing asks for another.

### wetterdienst.io.charts.sized_spec

```python
sized_spec(
    chart: alt.TopLevelMixin,
    width: int | None = None,
    height: int | None = None
) -> dict[str, Any]
```

Give the specification of a chart that is exactly `width` x `height` pixels, the sizes left out the default.

Vega-Lite's `width` and `height` are those of the plot area, so a chart drawn at 700 x 500 is 712 x 528 pixels
once its axes and padding are added. A chart of one view (the map) is told to fit: its `width` and
`height` are then the whole picture. A chart of rows cannot be (`autosize: fit` is not for facets), so it is
drawn once, small, to see what its axes, legend and labels take, and its plot areas are those that leave the rest;
what the whole numbers of pixels leave over goes to the padding.

### wetterdienst.io.charts.drawn_size

```python
drawn_size(
    chart: alt.TopLevelMixin,
    width: int | None = None,
    height: int | None = None
) -> tuple[float, float]
```

Give the size in pixels the picture of a chart really has, before `scale`.

That is the size asked for, unless the chart is a chart of rows too small for its labels, legend and axes: it is
then the smallest that holds them, which is more than was asked for (4 rows at 1 x 1 pixel are 130 x 306).

### wetterdienst.io.charts.chart_to_html

```python
chart_to_html(chart: alt.TopLevelMixin, inline: bool = True) -> str
```

Write a chart as an html page, with Vega inline, which works offline, or from the CDN (a few kilobytes).

Vega inline is bundled by vl-convert, so that is needed for it. The page of a station map is the Vega that is drawn
as an image (`_vega_of`), which vl-convert compiles from the chart: its labels are placed in the browser as they are
in a picture, and it needs vl-convert inline or not. A chart saved with Altair's own `to_html` is Vega-Lite, with
every label on the side of its dot.

### wetterdienst.io.charts.render

```python
render(
    chart: alt.TopLevelMixin,
    fmt: str,
    width: int | None,
    height: int | None,
    scale: float | None,
    max_side: int | None = None
) -> bytes
```

Draw a chart as `png`, `jpg`, `svg` or `pdf` with vl-convert, in this process, with no browser.

The size of the picture is `width` x `height` pixels, times `scale`. A PNG and a JPG have that many pixels; an SVG
says that size in its root, and is a vector: its drawing is the same at every scale; the page of a PDF is that
size in points at 96 pixels to the inch, which is 0.75 point to the pixel (a picture of 700 x 500 pixels is a page
of 525 x 375 points, as it was).

**Raises**

| type | description |
| --- | --- |
| ImageTooLargeError | a side of the picture drawn, `scale` applied, is more than `max_side` pixels. The size is that of the picture and not the size asked for, which a chart too small for its labels exceeds. |
