---
file_format: mystnb
kernelspec:
  name: python3
---

# Results and formats

| Result | From | Holds |
| --- | --- | --- |
| `StationsResult` | `request.all()`, `request.filter_by_*()` | `df`, the stations, and `request` |
| `ValuesResult` | `stations.values().all()`, each step of `query()` | `df`, `stations`, `df_stations` (those with rows) |
| `InterpolatedValuesResult`, `SummarizedValuesResult` | `request.interpolate()`, `.summarize()` | `df`, `stations` |
| `HistoryResult` | each step of `stations.history().query()` | `history`, one station's [history](../restapi/history.md) |

A result is not changed once built: assigning to it raises `FrozenInstanceError`, and `filtered_by_date` and
`filtered_by_sql` return a new one. `values()` and `history()` are methods, and each call makes a new reader: keep
it in a variable to use it twice.

## Write it as text

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m"],
    start="2020-01-01",
    end="2020-01-02",
)
values = request.filter_by_station_id("01048").values().all()
print(values.to_csv())
```

| Method | Gives |
| --- | --- |
| `to_dict()` | a typed `dict` |
| `to_json()`, `to_geojson()` | a JSON or GeoJSON string |
| `to_ogc_feature_collection()` | a GeoJSON `FeatureCollection` as a `dict` |
| `to_csv()` | a CSV string (`**kwargs` of polars' `write_csv`) |
| `to_compact()` | the [compact text](../compact.md) |
| `to_parquet()` | the bytes of a [Parquet file](../export.md#licence-credit-and-date-in-a-file), of `ValuesResult` alone |
| `to_format("json")` | by name: `json`, `geojson`, `csv`, `ndjson`, `compact`, `parquet`, `html`, `png`, `jpg`, `svg`, `pdf` |

```python
print(values.to_geojson())
```

`to_dict()` and `to_json()` take `with_metadata=True`, which adds the `metadata` block of the
[REST API](../restapi/answers.md) (provider, licence, request, counts, warnings, units and quality legend), and
`with_stations=True`, which adds the stations that have rows. GeoJSON and compact text take `with_metadata` too;
`to_csv(with_metadata=True, file=...)` writes it beside the file. `history` results are JSON or compact only.

<details>
<summary>The keywords of each method</summary>

The arguments are keyword-only, and a keyword a method does not take is a `TypeError`.

| Method | `StationsResult` | `ValuesResult`, `InterpolatedValuesResult`, `SummarizedValuesResult` | `HistoryResult` |
| --- | --- | --- | --- |
| `to_dict` | `with_metadata` | `with_metadata`, `with_stations` | `with_metadata`, `with_stations`, `sections` |
| `to_json` | `with_metadata`, `indent` | `with_metadata`, `with_stations`, `indent` | `with_metadata`, `with_stations`, `sections`, `indent` |
| `to_geojson` | `with_metadata`, `indent` | `with_metadata`, `indent` | none |
| `to_ogc_feature_collection` | `with_metadata` | `with_metadata` | none |
| `to_csv` | `**kwargs` of polars' `write_csv` | the same | none |
| `to_ndjson` | none | none | none |
| `to_image` | `**kwargs`: `fmt`, `width`, `height`, `scale`, `max_side`, `max_points` | the same | none |
| `to_plot` | none | none | none |
| `to_format` | `fmt`, `**kwargs` | the same | `fmt`, `**kwargs`: JSON or compact only |

`to_parquet`, which `ValuesResult` alone has, takes `with_metadata`. `to_csv` also takes `with_metadata=True`, only together with `file=`. `indent` defaults to 4 (`True` is 4, `False` or `None` writes one line). `with_metadata` and `with_stations` default
to `False`.

- `to_format(fmt, **kwargs)` takes one set of arguments for any format and gives each format the ones it takes. A
  name that no format takes is a `TypeError`, a format it does not know an `UnknownFormatError`.
- The formats by surface are in [Export](../export.md#formats-by-surface).
- To annotate a function, import `StationsDict`, `ValuesDict`, `InterpolatedValuesDict`, `SummarizedValuesDict`,
  `HistoryDict` or their `...OgcFeatureCollection` from `wetterdienst.model.result`. `FormattableResult` there is the
  protocol of `to_dict`, `to_json` and `to_format` that every result satisfies, the alerts of `dwd/alerts` too.
- `with_metadata` raises an `ExportRefusedError` for a request the `Wetterdienst` registry does not name.
- Where the wide shape merged several datasets into one row, `with_stations` lists a station once for each.
- The stations and values results have `to_compact(with_metadata=False)`.
- `HistoryResult` and `stations.history()` take `to_compact(with_metadata=False, with_stations=False, sections=None)`;
  `with_stations` lists the stations of the request there. Compact text of other answers:
  [Compact format](../compact.md).

</details>

## Charts and images

Needs `pip install "wetterdienst[plotting]"`. `to_plot()` gives an [Altair](https://altair-viz.github.io/) chart (a
map of stations, or a chart of values), and `to_image()` draws it without a browser:

```python
chart = values.to_plot()
chart.save("values.html")  # an interactive page
# bytes, 2000 x 1200 pixels
png = values.to_image(fmt="png", width=1000, height=600, scale=2)
```

The formats are `png`, `jpg`, `svg`, `pdf` and `html`. `width` and `height` (700 and 500, or 300 per parameter row)
include axes and legend; `scale` multiplies them.

<details>
<summary>Maps, fonts and vl-convert settings</summary>

- Images of a station map need `result.to_image()` or `to_format("html")`: `chart.save()` and `chart.to_html()`
  do not place the labels. A label that fits nowhere is left out; the HTML page keeps it in a tooltip.
- The map draws borders and coastlines of [Natural Earth](https://www.naturalearthdata.com) 1:50m (public domain,
  in the package, no map tiles). "Made with Natural Earth."
- A series of many thousand rows is drawn; no pandas and no file are needed.
- A `pdf` page is that many points at 96 pixels to the inch. A picture too small for its legend grows to hold it.
- Text is set in Liberation Sans, which vl-convert carries.
- A theme, locale or font set through `vl_convert.configure()` applies to these images too.

</details>

## Files and databases

`result.to_target("file://values.csv")` writes a file (CSV, JSON, Excel, Parquet, Feather, Zarr, NetCDF) or a
database (SQLite, DuckDB, PostgreSQL, MySQL, CrateDB, InfluxDB). `stations.values().to_target(...)` writes station by
station. Targets and `if_exists` modes are on [Export](../export.md).

## SQL

`filtered_by_sql` keeps the rows that meet one DuckDB condition on the frame, the part after `WHERE`. Needs the `sql`
extra (DuckDB 1.5.3 or newer):

```{code-cell}
values.filtered_by_sql("value < 3").df.select("timestamp", "value")
```

A second statement, `ORDER BY` and `LIMIT` are refused: sort or slice the returned frame. The condition cannot read
files or reach the network. This is defence in depth, **not a sandbox**: never pass text from someone you do not
trust. The time it runs, memory outside DuckDB's limit and the process are not protected. The REST API and MCP take
no SQL.

<details>
<summary>What DuckDB 2.0 reads differently</summary>

The installed DuckDB reads the condition, 1.5 or 2.0
([migration guide](https://duckdb.org/docs/stable/operations_manual/migration)):

- a text operator: `name ~ 'resd'` and `!~` match a part of the text on 2.0 (on 1.5 the whole text, so false for
  `Dresden`); `regexp_full_match(name, 'Dres.*')` is the 1.5 `~` on both, and `~*` (case-insensitive, a part of the
  text) exists on 2.0 only
- `NaN`: a `NaN` is greater than every number on 2.0, so `value > 20.0`, `value >= 20.0` and `NOT value <= 20.0`
  keep the rows where `value` is `NaN`, which they dropped on 1.5; add `AND NOT isnan(value)` where that matters
- `sqrt` of a negative number and `ln`, `log`, `log10` and `log2` of zero or less are an error on 1.5 and `NaN` or
  `-inf` on 2.0
- division by zero: `value // 0` and `divide(value, 0)` (a number of any type) and `n % 0` and `mod(n, 0)` (an integer or a decimal)
  are an error on 2.0 and null on 1.5, `TRY(value // 0) IS NULL` is true on both; `value / 0` and a floating-point
  `value % 0` are as before
- the lambda arrow: `x -> x + 1` is an error on 2.0 and is written `lambda x: x + 1`, which 1.5 reads too

</details>

## Type checking

The package ships `py.typed`, so mypy, pyright and ty read its annotations. Two things to know:

- `to_dict()["values"]` is the union of long and wide rows, as `shape` is decided when the request runs.
- `settings`, `options`, `parameters`, `start` and `end` of a request are typed as the constructor accepts them. Read
  them from the result: `stations.settings` is a `Settings`, `stations.parameters` a `list[ParameterModel]`.
