# Export

Write a result to a file or a database: `to_target(target)` in Python, `--target` on the command line. The target is a
connection string.

```python
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/climate_summary"],
    periods=["recent"],
)
stations = request.filter_by_station_id(station_id=["01048"])
stations.values().all().to_target("file://dwd.parquet")
```

From the command line, into a database:

```bash
wetterdienst values --provider=dwd --network=observation \
    --parameters=daily/kl/temperature_air_mean_2m --periods=recent --stations=01048 \
    --target="duckdb:///obs.duckdb?table=weather" --if-exists=replace
```

## Targets

| Target | Connection string |
| --- | --- |
| CSV | `file:///path/to/dwd.csv` |
| JSON | `file:///path/to/dwd.json` |
| JSON Lines | `file:///path/to/dwd.jsonl` or `.ndjson` |
| GeoJSON | `file:///path/to/dwd.geojson` |
| Excel | `file:///path/to/dwd.xlsx` |
| Parquet | `file:///path/to/dwd.parquet` |
| Feather | `file:///path/to/dwd.feather` |
| Zarr | `file:///path/to/dwd.zarr` |
| NetCDF | `file:///path/to/dwd.nc` |
| [SQLite](https://www.sqlite.org/) | `sqlite:///dwd.sqlite?table=weather` |
| [DuckDB](https://duckdb.org/docs/sql/introduction) | `duckdb:///dwd.duckdb?table=weather` |
| [InfluxDB](https://github.com/influxdata/influxdb) | `influxdb://localhost/?database=dwd&table=weather` |
| [CrateDB](https://github.com/crate/crate) | `crate://localhost/?database=dwd&table=weather` |

Other SQL databases go through SQLAlchemy.

## Files

The extension picks the format, in any case (`dwd.CSV` is a CSV file). **Zarr stores written by others need Python 3.12
or newer to be read safely**: the releases of `zarr` and `numcodecs` that fix their security advisories need it.
wetterdienst only writes Zarr.

<details>
<summary>Paths, query strings and what each file holds</summary>

- Everything after `file://` is the path, percent-decoded, and the extension is read from its end.
- A file target has no query string. `file:///path/to/dwd.csv?a=1` names a file `dwd.csv?a=1` with no extension, and is
  refused as an unknown file type (`ExportRefusedError`), not written with its query dropped.
- A `?` that belongs to a file name is written `%3F` (Windows has no such name). A `#` is part of the name as it stands.
- CSV and spreadsheets are written as `to_csv` returns them: timestamps as ISO strings, a list of station ids as one
  comma-separated field.
- JSON and JSON Lines hold the same records with the list kept a list, not the envelope `to_json` wraps them in. A
  `.jsonl` or `.ndjson` file is what `to_ndjson` returns.
- A `.geojson` file is what `to_format("geojson")` returns.
- Zarr and NetCDF go through xarray, grouped by the datasets the frame holds. NetCDF writes timestamps as CF units, Zarr
  as nanoseconds since the epoch.
- In both, a gap is `NaN` (`NaT` in a time, an empty string in a text column, which has no `NaN`). Zarr wrote `-999`
  for a gap before, which a reader took for a measurement.

</details>

## Replace, append or skip

`if_exists` (`--if-exists`) says what happens when the target is there:

| Mode | What it does |
| --- | --- |
| `replace` | drop the table or file and write anew |
| `append` | add rows to the table (not for files) |
| `fail` | raise an error |
| `skip` | write nothing, and log a warning that says so (`--quiet` leaves it out) |

The default is `replace` on a result (`StationsResult`, `ValuesResult`, anything with a frame) and on the command line.
`values().to_target(...)` defaults to `fail`, as it fills one table station by station rather than writing one frame.

<details>
<summary>How InfluxDB, DuckDB and database appends treat the modes</summary>

- **InfluxDB** takes `replace` and `append`, which do the same: every write is points, and a point with the timestamp and
  tags of another replaces it. `replace` does not clear the measurement. `fail` and `skip` are refused, as this sink
  never asks whether the measurement exists.
- **An append into a database** matches columns by name, not position. A frame with a column the table lacks is refused.
  A frame with a subset of the columns is accepted, with nulls for the rest.

</details>

## Write station by station

`values().to_target(...)` writes each station as it is read, so memory holds one station. The first is written with your
`if_exists`, every later one with `append`, so the sink has to take `append`:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/temperature_air"],
    start="2019-01-01",
    end="2020-01-01",
)
stations = request.filter_by_station_id(station_id=[1048, 1050])
stations.values().to_target("influxdb://localhost/?database=dwd&table=weather", if_exists="append")
```

InfluxDB refuses the default `fail`, so `if_exists` is named here. Files refuse `append`, so this form writes one station
to a file, not several.

<details>
<summary>Collect first, or loop yourself; what <code>skip</code> does here</summary>

Collect everything and write it at once:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/temperature_air"],
    start="2019-01-01",
    end="2020-01-01",
)
stations = request.filter_by_station_id(station_id=[1048, 1050])
stations.values().all().to_target("influxdb://localhost/?database=dwd&table=weather")
```

Or write the stations one by one in your own loop:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/temperature_air"],
    start="2019-01-01",
    end="2020-01-01",
)
stations = request.filter_by_station_id(station_id=[1048, 1050])
for station in stations.values().query():
    station.to_target("influxdb://localhost/?database=dwd&table=weather", if_exists="append")
```

With `skip`, an existing table stays as it is, whatever the number of stations: the first station is written as with
`fail`, and where the table is there the walk ends (GH-4856). A target that is not there gets every station.

</details>

## Errors

Every refusal raises `ExportRefusedError` (from `wetterdienst.exceptions`): a mode the sink does not do, a target that
holds data under `fail`, or a format or protocol nothing writes. Its message says it all.

A package a target needs that is not installed raises `MissingDependencyError`, an `ImportError` naming the
[extra](quickstart.md#installation) to install. Anything else out of `to_target` is a defect or an environment problem,
and keeps its class and traceback.

## Run it every night

`--periods=recent` returns the whole recent period on every run (for DWD about the last 18 months), so `replace` it. With
`append` the table would get the same rows again each night. Writing only what is new is not built yet
([GH-4798](https://github.com/earthobservations/wetterdienst/issues/4798)). See [Scheduling](scheduling.md).

<details>
<summary>Keep a growing table instead</summary>

Append a window of dates that does not overlap the last run. Here, one day that is two days old (GNU `date`):

```bash
wetterdienst values --provider=dwd --network=observation \
    --parameters=daily/kl/temperature_air_mean_2m --timestamp="$(date -u -d '2 days ago' +%F)" --stations=01048 \
    --target="duckdb:////var/lib/wetterdienst/obs.duckdb?table=weather" --if-exists=append
```

- Run it exactly once a day. A missed day has to be fetched by hand, and a second run on the same day appends it twice.
- A day published later than that is missed, and a later correction of a day is not picked up.
- A systemd unit runs no shell for the `$(...)`, and a crontab reads `%` as a separator, so put the command in a script.

</details>

## DuckDB

A `duckdb://` target is a path, and the table is `?table=`.

<details>
<summary>Paths, table names and DuckDB 1.5 and 2.0</summary>

- The slash after `duckdb://` ends the host: `duckdb:///obs.duckdb` is the relative file `obs.duckdb`, and
  `duckdb:////var/lib/obs.duckdb` an absolute one. Without that slash, everything after `duckdb://` is the relative file
  (`duckdb://obs.duckdb` is `obs.duckdb`, `duckdb://dir/obs.duckdb` is `dir/obs.duckdb`), as after `file://`. Before
  GH-4856 these two wrote to a file named `dwd` and to `obs.duckdb`.
- The table is any name, written as an identifier: `my-table`, `select` and `we ather` work as in SQLite. A dot is part
  of the name: `?table=archive.weather` is the table `"archive.weather"` of the current schema, not `weather` of
  `archive`.
- A new file is created in the storage format of DuckDB 1.0 to 1.5, also by DuckDB 2.0, so 1.5 can read and append to
  it. An existing file keeps its format. One that DuckDB 2.0 created with its own defaults cannot be opened by 1.5
  (`IOException`: newer version number).
- Read an exported file with `con.sql(...).pl()`: DuckDB 2.0 has no `con.execute(...).pl()` or `.arrow()`. It also runs
  the next query only after `con.execute(...)` is finished, so use `fetchall()`, not `fetchone()`.
- While DuckDB 2 creates a new file for an export, another connection of the same process to it is refused
  (`ConnectionException`): connect again when the export is done.

</details>

## Licence, credit and date in a file

A file can carry the `metadata` block of the REST API: where the data is from, its licence, the credit line to give and
when it was retrieved (`retrieved_at` is when the file is written).

| File | Default | With `with_metadata=True` |
| --- | --- | --- |
| `.parquet` | in the key-value metadata of the file | adds the units and the quality legend |
| `.nc`, `.zarr` | in the attributes of the group the frame is written into | adds the units and the quality legend |
| `.csv`, `.xlsx`, `.json`, `.jsonl`, `.ndjson`, `.geojson`, `.feather` | bare, as before | `<file>.metadata.json` beside it |

A CSV, spreadsheet or Feather file without a sidecar carries none of it. If you publish one, give the provider's credit
line and say that the data was processed.

<details>
<summary>Write a sidecar, what is in the block, and how to read it back</summary>

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(parameters=["daily/climate_summary"], periods=["recent"])
values = request.filter_by_station_id(station_id=[1048]).values().all()
values.to_target("file://dwd.csv", with_metadata=True)  # dwd.csv and dwd.csv.metadata.json, in the working directory
```

A Parquet file, a NetCDF file and a Zarr group hold the whole block as JSON under `wetterdienst_metadata`. For tools that
list keys (`parquet-tools`, `ncdump -h`) its parts are there too:

- `provider`, `license`, `license_url`, `attribution`, `retrieved_at` and `data_updated_at`
- `processing_note`: what wetterdienst did to the data (selected or calculated values are said so)

A part the provider or source does not state is left out. The sidecar holds the block, `processing_note` included.

Read them back with `pl.read_parquet_metadata(path)` (Parquet) or `xarray.open_dataset(path, group=...).attrs` (NetCDF).
The text formats stay bare by default, so a tool reading them gets what it always got. `with_metadata=True` on
`to_target` and on `to_csv(file=...)` writes the sidecar, with the heavy parts (units and quality legend).

</details>

<details>
<summary>When <code>with_metadata</code> is refused, and the command line</summary>

- A database target is refused with an `ExportRefusedError`: a sidecar is written beside a file only.
- So is a frame that is no result of a request (an `ExportMixin` built from a frame, or a result of a request class that
  is not one of the library's networks), which has no provider to describe. It is refused before the file is written, for
  every file type (not for a file that `if_exists` skips or refuses).
- A file that is skipped (`if_exists="skip"`) gets no sidecar. A sidecar is overwritten by the next write with
  `with_metadata=True`, and left as it is by one without.
- The command line has `--with-metadata` for `--target` of `stations`, `values`, `interpolate` and `summarize`, as
  `to_target` takes it: a sidecar beside every file but Parquet, NetCDF and Zarr, and the heavy parts in the block of
  those three. A database target is refused (exit code 1, with the message); a result with no rows writes nothing.
- `alerts` differs: its `--target` is a file only, so a database target is a usage error (exit code 2) before anything is
  fetched, and a snapshot without a warning is written, replacing the file (see the alerts page).
- The REST API has no `--target`: it answers with the block, which `with_metadata=true` completes.
- Charts are not files of `to_target` and carry nothing (#2567).

</details>

## Formats by surface

Which format each surface takes. `all` is `stations`, `values`, `interpolate` and `summarize`: the four commands, routes
and MCP tools that return a result. A file target is chosen by its extension, not by a format.

| Format | `to_format` | `to_target` file | CLI `--format` | REST `format` | MCP `format` |
| --- | --- | --- | --- | --- | --- |
| `json` | yes | `.json` | all | all | all |
| `geojson` | yes | `.geojson` | all | all | all |
| `csv` | yes | `.csv` | all | all | all |
| `ndjson` | yes | `.jsonl`, `.ndjson` | stations, values | stations, values | stations, values |
| `compact` | yes | no | stations, values, interpolate, summarize | stations, values, interpolate, summarize | stations, values, interpolate, summarize |
| `parquet` | yes | `.parquet` | no | values | no |
| `html` | yes | no | all | all | no |
| `png` | yes | no | all | all | no |
| `jpg` | yes | no | all | all | no |
| `svg` | yes | no | all | all | no |
| `pdf` | yes | no | all | all | no |
| `xlsx` | no | `.xlsx` | no | no | no |
| `feather` | no | `.feather` | no | no | no |
| `zarr` | no | `.zarr` | no | no | no |
| `nc` | no | `.nc` | no | no | no |

- The MCP tools take no chart format (see [what a tool does not take](mcp/arguments.md#what-a-tool-does-not-take)).
- A server answers the charts over REST only where `WD_RESTAPI_PLOTTING=true` ([Charts](restapi/charts.md)).
- `parquet` is bytes and not text: `to_format` gives it for the result of `values` alone, the command line writes the
  file with `--target`, and no MCP tool carries it.
- `alerts` and `history` have fewer formats, described with their own commands.
- `tests/test_export_formats.py` holds the table to the code.

<details>
<summary><code>compact</code>, and the results with fewer formats</summary>

`compact` is [a text of a header and tables](compact.md). It is not a file: a file target is chosen by its extension, and
none writes it. It comes from:

- `to_compact` of a stations, values, interpolated, summarized or history result (`HistoryResult`, and
  `TimeseriesHistory` for every station's history), and `to_format("compact")` of the results
- the history route, command and tool (`format=compact`, `--format compact`, see
  [Compact format](compact.md#history))
- `providers`, `coverage`, `statistics`, `station-ids`, `kostra`, `glossary`, `alerts`, `storm-cells` and `issues`

The answers of the commands in the last item come from their own methods:

- They are `ProvidersAnswer.to_compact()`, `wetterdienst.io.compact.coverage_text()`,
  `StatisticsResult.to_compact()`, `StationIdSearchResult.to_compact()`, `DwdKostraResult.to_compact()`,
  `wetterdienst.io.compact.glossary_text()`, `DwdWeatherAlertResult.to_compact()`, `DwdStormCellsResult.to_compact()`
  and `wetterdienst.ui.core.get_issues_compact()`.
- None is a result of this page, though the alerts and storm cells results render `json`, `geojson`, `csv` and `compact`.
- Statistics and station-ids have no `to_format`; `kostra` renders `json`, `csv` and `compact`; glossary and `issues`
  have no result.

The other results:

- The five results and the alerts result of `dwd/alerts` satisfy `FormattableResult` (`wetterdienst.model.result`), a
  small `typing.Protocol` of `to_dict`, `to_json` and `to_format`. The radar result is a set of arrays and does not.
- The history result has JSON and compact text only. `to_format("json")` (any case) is its `to_json`,
  `to_format("compact")` its `to_compact`, and `to_format("csv")` an `UnknownFormatError` naming the two.
- The alerts result has `json`, `geojson`, `csv` and `compact`, in any case, and takes `indent` and `with_metadata`. Its `to_target`
  writes `.json`, `.geojson` and `.csv` only, with writers of its own that read the extension first: an alert is nested,
  so a database and every other file type is an `ExportRefusedError` naming the three
  ([alerts page](../data/provider/dwd/alerts/index.md#to-a-file)).
- The storm cells result is the same: `json`, `geojson` and `csv` files only, with `to_target` and
  `wetterdienst storm-cells --target`; a scan with no cell is written as it is
  ([storm cells page](../data/provider/dwd/storm_cells/index.md#to-a-file)).

</details>

<details>
<summary><code>to_format</code> arguments, numbers that are not finite, and JSON records</summary>

`to_format` takes one set of arguments for any format and gives each format those it takes:

- JSON: `with_metadata`, `with_stations`, `indent` (a stations result has no `with_stations`)
- GeoJSON: `with_metadata`, `indent`
- a chart: `width`, `height`, `scale`, `max_side`, `max_points`
- Parquet (a values result): `with_metadata`
- CSV and NDJSON: none

A name that is none of these is a `TypeError` listing them. An unknown format is an `UnknownFormatError`, which names it
and lists the supported ones; it is a `KeyError` and a `ValueError`, so either `except` catches it.

`NaN` or infinity is written as `null` in every JSON format: `to_json`, `to_geojson`, the `.json`, `.geojson`, `.jsonl`
and `.ndjson` files, and the JSON, GeoJSON and NDJSON answers of the command line, REST API and MCP. JSON has no such
number (RFC 8259), and a strict parser such as `JSON.parse` refuses `NaN` and `Infinity`.

A GeoJSON station without a
finite elevation has no z, and one without a finite longitude or latitude a `null` geometry. `to_dict` returns the float
as it is.

A `.json` or `.jsonl` file holds the records, where `--format=json` and `to_json` write the response envelope. `ndjson`
is those records alone, a JSON object a line.

`to_format("ndjson")` and the `.jsonl` file hold them, and so do the lines
between the `metadata` head and the `end` line of the command line's and REST API's stream (`interpolate` and `summarize`
have none). The text of a number may differ: polars writes `0.00005` where the stream has `5e-05`.

</details>

InfluxDB stores readings at a time. A frame without `timestamp` (stations) or without `station_id`, `resolution` or
`dataset` (an interpolated or summarized result) is refused with an `ExportRefusedError` naming what is missing. Write
those to a file or another database.

## Formats and targets not offered

These are left out on purpose, so that none is asked for again without a reason to change it.

<details>
<summary>What is not offered, and what to do instead</summary>

- **`to_pandas` and `to_arrow`**: a result's frame is a polars `DataFrame`, `result.df`, which converts itself
  (`result.df.to_pandas()`, `result.df.to_arrow()`). A method on the result would add two dependencies' types to
  its surface for a call that is one attribute away.
- **ClickHouse**: no sink of its own, and none of the tested SQLAlchemy dialects. A ClickHouse table needs an engine
  and a sort key that wetterdienst cannot choose for the caller. Write a Parquet file and load that.
- **S3, GCS and Azure**: no `s3://`, `gs://` or `az://` target. A bucket needs credentials, a client and retries that
  belong to the caller's deployment; write a file and copy it, or open the store yourself with `fsspec` or `boto3`
  and give it `result.df.write_parquet(...)`.
- **Markdown and HTML tables**: a table is a view of a frame rather than a format of data, and every choice (columns,
  rounding, escaping) is a rendering decision. polars prints the frame, and `to_csv` has the data.
- **xarray as a format**: Zarr and NetCDF are written through xarray, but `to_format` returns text or bytes and an
  `xarray.Dataset` is neither. Build one from `result.df` where you need it.
- **Image file targets**: a chart is a `to_format` or `to_image` result (`png`, `svg`, ...), which you write to a file
  yourself; `to_target` takes frames, and `file://chart.png` is refused as an unknown file type.

</details>
