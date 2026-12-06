## wetterdienst.io.export

*module*

Export data to various formats.

### wetterdienst.io.export.chart_to_html

```python
chart_to_html(chart: alt.TopLevelMixin) -> str
```

Write a chart as an html page, with Vega inline or from the CDN as `HTML_INLINE` says.

### wetterdienst.io.export.check_image_size

```python
check_image_size(
    chart: alt.TopLevelMixin,
    width: int | None,
    height: int | None,
    scale: float | None,
    max_side: int | None
) -> None
```

Raise `ImageTooLargeError` when the image of `chart` would have a side over `max_side` pixels.

Measured as it will be drawn: a size the caller gives wins over the chart's own, which is the default size
of its kind (a chart of rows is `charts.ROW_HEIGHT` pixels high for each), and `scale` multiplies the result. The
size asked for is checked first, which costs nothing; then the size the picture really has, since a chart of rows
too small for its labels is the smallest that holds them, which can be far more than was asked for (`width=1`,
`height=1` and `scale=8192` would be 753,000 pixels wide).
Nothing is checked without `max_side`, which is what the library and the CLI do.

### wetterdienst.io.export.check_image_points

```python
check_image_points(chart: alt.TopLevelMixin, max_points: int | None) -> None
```

Raise `ImageTooManyPointsError` when `chart` would draw more than `max_points` points.

The points are the rows of the data of the chart, which a page embeds as well. Nothing is checked without
`max_points`, which is what the library and the CLI do.

### wetterdienst.io.export.require_vl_convert

```python
require_vl_convert() -> None
```

Say what to install where vl-convert, which renders a chart as an image, is not.

The surfaces ask for it first, before they fetch anything: its absence is a `MissingDependencyError`, as that of
every other package an extra installs.

### wetterdienst.io.export.render_image

```python
render_image(
    chart: alt.TopLevelMixin,
    fmt: str,
    width: int | None = None,
    height: int | None = None,
    scale: float | None = None,
    max_side: int | None = None
) -> bytes
```

Render a chart as an image of `fmt` with vl-convert, in this process, with no browser, exactly as large as asked.

The one call every surface makes for an image. The picture is `width` x `height` pixels (the default size of the
chart for what is left out) times `scale`: a PNG and a JPG have that many pixels, an SVG says it in its root, and
the page of a PDF is that many points at 96 pixels to the inch (700 x 500 pixels are 525 x 375 points).

**Raises**

| type | description |
| --- | --- |
| UnknownFormatError | `fmt` is no image format. |
| MissingDependencyError | Altair or vl-convert is not installed. |
| ImageTooLargeError | a side of the picture, as drawn and `scale` applied, is more than `max_side` pixels, where that is given (the library and the command line give none). |

### wetterdienst.io.export.render_with

```python
render_with(result: object, format_: Format, kwargs: Mapping[str, Any]) -> str
```

Call the method that renders a data format, with the arguments of `kwargs` that it takes.

### wetterdienst.io.export.render_data_format

```python
render_data_format(
    result: object,
    fmt: str,
    kwargs: Mapping[str, Any],
    only: Sequence[str],
    also: Iterable[str] = ()
) -> str
```

Render a result in one of the data formats it has, as `ExportMixin.to_format` does for those that have more.

The history and the alerts result render some of the data formats and not all, and take the one set of arguments a
caller builds for every format, so they go through the same registry and the same cutting down of the arguments
as the other results do (GH-3449).

**Parameters**

| name | type | description |
| --- | --- | --- |
| `result` | object | The result, with a method for each format of `only`. |
| `fmt` | str | The format, in any case. |
| `kwargs` | Mapping[str, Any] | The arguments of the caller, of which the formatter is given those it takes. |
| `only` | Sequence[str] | The formats the result renders. |
| `also` | Iterable[str] | The arguments the result's formatters take besides those of the formats of the registry. |

**Raises**

| type | description |
| --- | --- |
| UnknownFormatError | `fmt` is no format of `only`. |
| TypeError | An argument that is the name of none of the arguments any format takes, and not in `also`. |

### wetterdienst.io.export.ExportMixin

*class* (RefusesRenamedMembers)

Postprocessing data.

This aids in collecting, filtering, formatting and emitting data acquired through the core machinery.

A result is frozen: nothing assigns to it once it is built, and a filter hands back a new result
(`filtered_by_sql`) instead of changing the one it was asked on.

#### wetterdienst.io.export.ExportMixin.df

```python
df: pl.DataFrame
```

#### wetterdienst.io.export.ExportMixin.filtered_by_sql

```python
filtered_by_sql(self, sql: str) -> Self
```

Filter the frame with the WHERE clause of an SQL query and return a new result of it.

This result is left as it is. The clause is run in DuckDB on a connection that is restricted (see
`wetterdienst.io.sql_filter.filter_by_sql`); those restrictions are defence in depth, not a sandbox: never pass
text from someone you do not trust. The time a condition runs, memory outside DuckDB's limit and the process
itself are not protected.

#### wetterdienst.io.export.ExportMixin.to_dict

```python
to_dict(self, with_metadata: bool = False) -> Mapping[str, object]
```

Convert station information into dictionary format.

#### wetterdienst.io.export.ExportMixin.to_json

```python
to_json(self, with_metadata: bool = False, indent: int | bool | None = 4) -> str
```

Convert station information into JSON format.

#### wetterdienst.io.export.ExportMixin.to_ogc_feature_collection

```python
to_ogc_feature_collection(self, with_metadata: bool = False) -> Mapping[str, object]
```

Convert station information into OGC Feature Collection format.

Abstract method implementation.

#### wetterdienst.io.export.ExportMixin.to_geojson

```python
to_geojson(self, with_metadata: bool = False, indent: int | bool | None = 4) -> str
```

Convert station information into GeoJSON format.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Include metadata in GeoJSON |
| `indent` | int \| bool \| None | Indentation level for JSON output |

**Returns**

| type | description |
| --- | --- |
| str | GeoJSON string |

#### wetterdienst.io.export.ExportMixin.to_csv

```python
to_csv(self, with_metadata: bool = False, kwargs: Any = {}) -> str
```

Convert DataFrame to CSV format.

The CSV is bare: a CSV has no place for the licence, the credit line and the date of its data. `with_metadata`
writes them beside the file, as `<file>.metadata.json`, holding the `metadata` block of the REST API.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Write `<file>.metadata.json` beside the file `file` names. It needs `file`: a string has no file to write the sidecar beside. |
| `**kwargs` | Any | Additional arguments passed to the CSV writer |

**Returns**

| type | description |
| --- | --- |
| str | CSV string |

**Raises**

| type | description |
| --- | --- |
| ValueError | `with_metadata` without `file` being the path of a file. |
| ExportRefusedError | `with_metadata` for a result that has no provider to describe. |

#### wetterdienst.io.export.ExportMixin.to_ndjson

```python
to_ndjson(self) -> str
```

Convert the rows to NDJSON: one JSON object per line, the records of the frame and no envelope.

What the `.jsonl` and `.ndjson` file targets hold, and the records of the lines the REST API and the command
line send between their `metadata` and `end` lines. The records are the same; the text of a number need not
be, as polars writes `0.00005` where `json.dumps` writes `5e-05`. Timestamps are ISO strings and a list stays
a list.

**Returns**

| type | description |
| --- | --- |
| str | NDJSON string, a line of every row and none for a frame without rows |

#### wetterdienst.io.export.ExportMixin.to_plot

```python
to_plot(self) -> alt.TopLevelMixin
```

Create an Altair chart from the DataFrame.

#### wetterdienst.io.export.ExportMixin.to_image

```python
to_image(self, kwargs: Any = {}) -> bytes | str
```

Create an image from the Altair chart, or an html page.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `**kwargs` | Any | The arguments of the image creation method: `fmt`, `width`, `height`, `scale`, `max_side` and `max_points`. Any other is a `TypeError`. |

**Returns**

| type | description |
| --- | --- |
| bytes \\| str | Image data as bytes or string |

#### wetterdienst.io.export.ExportMixin.to_format

```python
to_format(self, fmt: str, kwargs: Any = {}) -> str | bytes
```

Format data according to the specified format.

The formatting is done by one of the following methods:
- `to_json`
- `to_csv`
- `to_geojson`
- `to_ndjson`
- `to_compact`, of the results that have it (`StationsResult`, `ValuesResult`, `InterpolatedValuesResult`,
  `SummarizedValuesResult`)
- `to_image`

The one set of arguments a caller builds for every format (`with_metadata`, `indent`,
`width`, ...) is given, and each formatter is passed those it takes: `indent` is not passed
to a chart, `width` not to JSON, and CSV is given none. An argument that no format takes is refused with a
`TypeError` listing the ones that are, so a typo is no more silent here than in the method that is called
(GH-3043).

**Parameters**

| name | type | description |
| --- | --- | --- |
| `fmt` | str | Output format, in any case: one of the formats of `wetterdienst.io.formats.FORMATS` |
| `**kwargs` | Any | Arguments for the formatting method, of which it is given those it takes |

**Returns**

| type | description |
| --- | --- |
| str \\| bytes | Formatted data |

**Raises**

| type | description |
| --- | --- |
| UnknownFormatError | Nothing renders `fmt`, or this result does not (`compact` of a result that has none). It is a `KeyError` and a `ValueError`, and lists the formats this result renders. |
| TypeError | An argument that is the name of none of the arguments any format takes. |

#### wetterdienst.io.export.ExportMixin.to_target

```python
to_target(
    self,
    target: str,
    if_exists: Literal['replace', 'append', 'fail', 'skip'] = 'replace',
    with_metadata: bool = False
) -> None
```

Emit data to a target.

The target is identified by a connection string.

Examples:
- duckdb:///dwd.duckdb?table=weather
- influxdb://localhost/?database=dwd&table=weather
- crate://localhost/?database=dwd&table=weather

Dispatch data to different data sinks. Currently, SQLite, DuckDB,
InfluxDB and CrateDB are implemented. However, through the SQLAlchemy
layer, it should actually work with any supported SQL database.

- https://docs.sqlalchemy.org/en/13/dialects/

**Parameters**

| name | type | description |
| --- | --- | --- |
| `target` | str | Connection string |
| `if_exists` | Literal['replace', 'append', 'fail', 'skip'] | Behavior when the target already exists. Options: 'replace', 'append', 'fail', 'skip'. Default is 'replace', as a result is one frame written as a whole; `TimeseriesValues.to_target` defaults to 'fail', as it fills one table station by station. - 'replace': Drop and recreate the target (default, backward compatible) - 'append': Append data to the target - 'fail': Raise error if target exists - 'skip': Do not write if target exists (only for supported backends) |
| `with_metadata` | bool | Write the `metadata` block of the REST API beside a file target, as `<file>.metadata.json`, with the unit of every parameter and what `quality_flags` holds. A Parquet file, a NetCDF file and a Zarr group carry the licence, the credit line and the date of the data themselves, always, in their key-value metadata and attributes (`with_metadata` adds those heavy parts to them); the other files are bare without it. Only a file target has a file to write it beside. |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The sink will not perform this export -- a mode it does not do, a target already holding data under ``if_exists='fail'``, a format or protocol nothing here writes, a target that cannot be read, such as one whose password holds an unencoded ``@``, or ``with_metadata`` for a target that is not a file, or for a result that has no provider to describe. |

**Returns**

| type | description |
| --- | --- |
| None | None (data is emitted to the target) |

#### wetterdienst.io.export.ExportMixin.__init__

```python
__init__(self, df: pl.DataFrame) -> None
```
