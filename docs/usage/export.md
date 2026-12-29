# Export

Data can be exported to [SQLite](https://www.sqlite.org/), [DuckDB](https://duckdb.org/docs/sql/introduction),
[InfluxDB](https://github.com/influxdata/influxdb), [CrateDB](https://github.com/crate/crate) and more targets.
A target is identified by a connection string.

Examples:

- sqlite:///dwd.sqlite?table=weather
- duckdb:///dwd.duckdb?table=weather
- influxdb://localhost/?database=dwd&table=weather
- crate://localhost/?database=dwd&table=weather

File targets are identified by their extension:

- file:///path/to/dwd.csv
- file:///path/to/dwd.json
- file:///path/to/dwd.jsonl (or `.ndjson`)
- file:///path/to/dwd.geojson
- file:///path/to/dwd.xlsx
- file:///path/to/dwd.parquet
- file:///path/to/dwd.feather
- file:///path/to/dwd.zarr
- file:///path/to/dwd.nc

The extension is read in any case: `file:///path/to/dwd.CSV` is a CSV file.

Everything after `file://` is the path, percent-decoded, and the extension is read from the end of that path. A file
target has no query string: `file:///path/to/dwd.csv?a=1` names a file `dwd.csv?a=1`, has no extension and is refused
as an unknown file type (`ExportRefusedError`) rather than written with its query dropped. A `?` that belongs to the
name of a file is written `%3F` (Windows has no such file name); a `#` is part of the name as it stands.

CSV and spreadsheets are written the way ``to_csv`` returns them, with timestamps as ISO strings
and a list of station ids as one comma-separated field. JSON and JSON Lines hold the same records
with the list kept as a list, JSON having arrays of its own, rather than the response envelope
``to_json`` wraps them in; a `.jsonl` or `.ndjson` file is what ``to_ndjson`` returns. A `.geojson` file is what
``to_format("geojson")`` returns. Zarr and NetCDF go through xarray, grouped by the datasets the frame holds;
NetCDF writes its timestamps as CF units, Zarr as the nanoseconds since the epoch it reads back. A gap is `NaN` in
both (`NaT` in a time, and an empty string in a text column, which has no `NaN`); it was `-999` in Zarr, which a reader
took for a measurement.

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

The previous example uses a batch approach meaning each station is written one by one. The first station is written
with the `if_exists` given and every station after it with `append`, so the sink has to accept `append` — which is why
this form passes it explicitly rather than taking the `fail` that `TimeseriesValues.to_target` defaults to.

You could also first collect all data and then write it at once:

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

You could also iterate over the stations and write them one by one:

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

The argument `if_exists` supports the following modes:

- `fail`: Raise an error if the table/file already exists.
- `replace`: Drop the table/file before inserting new values.
- `append`: Insert new values to the existing table (not supported by files).
- `skip`: Write nothing if the table/file already exists, and log a warning that says so (`--quiet` leaves it out).

`replace` is the default on a result — `StationsResult`, `ValuesResult`, anything carrying a frame.
`TimeseriesValues.to_target`, the batch form above, defaults to `fail` instead and then writes
every station after the first with `append`, because there it is one table being filled station by
station rather than one frame being written.

In the batch form `skip` leaves a table that exists as it is, whatever the number of stations: the first station is
written as `fail` would write it, and where the table is there the walk ends, so that no station after the first is
appended to it (GH-4856). A target that is not there is written with every station, as `fail` and `replace` write it.

InfluxDB takes `replace` and `append`, which do the same thing there: every write is points, and a
point carrying the timestamp and tags another already has replaces that one, so `replace` does not
clear what is already in the measurement. `fail` and `skip` are refused, because both turn on
whether the measurement exists and this sink never asks.

An append into a database matches columns by name rather than by position, so a frame carrying a
column the table does not have is refused instead of being filed under whatever heading sat in that
position. A frame that is a *subset* of the table's columns is accepted, with nulls for the rest.

Every refusal — a mode the sink does not do, a target that already holds data under `fail`, or a
format or protocol nothing here writes — raises `ExportRefusedError` (from `wetterdienst.exceptions`),
whose message is the whole of what there is to know. A package a sink needs that is not installed
(DuckDB, SQLAlchemy, xarray) raises `MissingDependencyError`, an `ImportError` naming the extra
that installs it. Anything else out of `to_target` is a defect or an environment problem and keeps
its own class and traceback.

The CLI takes the same argument as `--if-exists`, which is what a scheduled acquisition needs —
see [Scheduling](scheduling.md):

```bash
wetterdienst values --provider=dwd --network=observation \
    --parameters=daily/kl/temperature_air_mean_2m --periods=recent --stations=01048 \
    --target="duckdb:////var/lib/wetterdienst/obs.duckdb?table=weather" --if-exists=replace
```

`--periods=recent` returns the whole recent period on every run, for DWD about the last 18 months. So `replace` it.
With `append` the table would get the same rows again each night. Writing only what is new is not built yet
([GH-4798](https://github.com/earthobservations/wetterdienst/issues/4798)).

To keep a growing table, append a window of dates that does not overlap the last run. Here, one day that is two days old
(GNU `date`):

```bash
wetterdienst values --provider=dwd --network=observation \
    --parameters=daily/kl/temperature_air_mean_2m --timestamp="$(date -u -d '2 days ago' +%F)" --stations=01048 \
    --target="duckdb:////var/lib/wetterdienst/obs.duckdb?table=weather" --if-exists=append
```

Run it exactly once a day: a day that is missed has to be fetched by hand, and a second run on the same day appends it
twice. A day that is published later than that is missed too, and a later correction of a day is not picked up. A
systemd unit runs no shell for the `$(...)`, and a crontab reads `%` as a separator, so put the command in a script there.

A `duckdb://` target is a path. The slash after `duckdb://` ends the host, so `duckdb:///obs.duckdb` is the relative
file `obs.duckdb` and `duckdb:////var/lib/obs.duckdb` an absolute one; without that slash everything after
`duckdb://` is the (relative) file, as it is after `file://`: `duckdb://obs.duckdb` and `duckdb://dir/obs.duckdb` name
`obs.duckdb` and `dir/obs.duckdb` (they wrote to a file named `dwd` and to `obs.duckdb` before GH-4856). The table is
`?table=`, any name: it is written as an identifier, so `my-table`, `select` and `we ather` are tables as they are in
SQLite, and a dot is part of the name (`?table=archive.weather` is the table `"archive.weather"` of the current schema,
as in SQLite, and no longer `weather` of the schema `archive`).

A `duckdb://` file that does not exist yet is created in the storage format of DuckDB 1.0 to 1.5, also by DuckDB 2.0,
so DuckDB 1.5 can read it and append to it. A file that exists keeps the format it has: a database that DuckDB 2.0
created with its own defaults (not through this target) cannot be opened by DuckDB 1.5, neither to read nor to append
(`IOException`: the file has a newer version number). Read an exported file with `con.sql(...).pl()`: DuckDB 2.0
has no `con.execute(...).pl()` or `.arrow()`. It also runs the next query on a connection only after the result of
`con.execute(...)` is finished: read it with `fetchall()`, as `fetchone()` leaves it open.
While DuckDB 2 creates a new file for an export, another connection of the same process to it is refused
(`ConnectionException`): connect again when the export is done.

## Licence, credit and date in a file

An answer of the REST API says in its `metadata` block where the data comes from, under which licence it may be used,
which credit line to give, and when it was retrieved. A file carries the same block where its format has a place for
it, with `retrieved_at` the time the file is written:

| File | Default | With `with_metadata=True` |
| --- | --- | --- |
| `.parquet` | in the key-value metadata of the file | adds the units and the quality legend |
| `.nc`, `.zarr` | in the attributes of the group the frame is written into | adds the units and the quality legend |
| `.csv`, `.xlsx`, `.json`, `.jsonl`, `.ndjson`, `.geojson`, `.feather` | bare, as before | `<file>.metadata.json` beside it |

A Parquet file, a NetCDF file and a Zarr group hold the whole block as JSON under `wetterdienst_metadata` and, for a
tool that lists the keys (`parquet-tools`, `ncdump -h`), its parts as `provider`, `license`, `license_url`,
`attribution`, `processing_note` (what wetterdienst did to the
data, selected or calculated values said so), `retrieved_at` and `data_updated_at`; a part the provider or the source does not state
is left out. The sidecar holds the block, `processing_note` included. A CSV, a spreadsheet or a Feather file without a
sidecar carries none of it: if you publish such a file, give the credit line of the provider and say that the data
was processed.
`pl.read_parquet_metadata(path)` reads them back from Parquet, `xarray.open_dataset(path, group=...).attrs` from NetCDF.
The text formats stay bare by default: a CSV or a JSON file holds the records and nothing else, so that a tool reading
it gets what it always got. `with_metadata=True` on `to_target` and on `to_csv(file=...)` writes the sidecar, which
holds the block of an answer with `with_metadata`, its heavy parts included:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(parameters=["daily/climate_summary"], periods=["recent"])
values = request.filter_by_station_id(station_id=[1048]).values().all()
values.to_target("file://dwd.csv", with_metadata=True)  # dwd.csv and dwd.csv.metadata.json, in the working directory
```

A sidecar is written beside a file only: `with_metadata=True` for a database target is refused with an
`ExportRefusedError`, as is a frame that is no result of a request (an `ExportMixin` built of a frame, or a result of
a request class that is not one of the library's networks), which has no provider to describe; it is refused before
the file is written, for every file type (not for a file that `if_exists` skips or refuses). A file that is skipped under `if_exists="skip"` gets no sidecar, and a
sidecar is overwritten by the next write with `with_metadata=True` and left as it is by one without. The command line
passes `--with-metadata` to `--target` of `stations`, `values`, `interpolate` and `summarize` as `to_target` takes it:
`<file>.metadata.json` beside any file but a Parquet, NetCDF or Zarr one (CSV, spreadsheet, JSON, JSON Lines, GeoJSON,
Feather), the heavy parts in the block of those three, and a refusal, with the message of the `ExportRefusedError` and exit code 1, for a database target (a result with no
rows writes nothing, to any target). `alerts` is the exception to both: its `--target` is a file only, and a database
target is a usage error with exit code 2 before anything is fetched, and a snapshot without a warning is written
(replacing the file), as the alerts page says. The REST
API has no `--target`: it answers with the block, which `with_metadata=true` completes. Charts are not files of `to_target`
and carry nothing (#2567).

## Formats by surface

Which format each surface takes. `all` is `stations`, `values`, `interpolate` and `summarize`, the four commands,
routes and MCP tools that return a result; `alerts` and `history` have fewer formats and are described
with their own commands. A file target is chosen by its extension, not by a format, so it has its own column.
`tests/test_export_formats.py` holds this table to the code: a format that a surface takes and the table leaves
out, or the other way round, fails it. The MCP tools take no chart format: their schemas lack the options that only
REST needs (see [what a tool does not take](mcp/arguments.md#what-a-tool-does-not-take)). The REST column is what the routes
take: a server answers the charts in it only where `WD_RESTAPI_PLOTTING=true` ([Charts](restapi/charts.md)).

| Format | `to_format` | `to_target` file | CLI `--format` | REST `format` | MCP `format` |
| --- | --- | --- | --- | --- | --- |
| `json` | yes | `.json` | all | all | all |
| `geojson` | yes | `.geojson` | all | all | all |
| `csv` | yes | `.csv` | all | all | all |
| `ndjson` | yes | `.jsonl`, `.ndjson` | stations, values | stations, values | stations, values |
| `compact` | yes | no | stations, values, interpolate, summarize | stations, values, interpolate, summarize | stations, values, interpolate, summarize |
| `html` | yes | no | all | all | no |
| `png` | yes | no | all | all | no |
| `jpg` | yes | no | all | all | no |
| `svg` | yes | no | all | all | no |
| `pdf` | yes | no | all | all | no |
| `xlsx` | no | `.xlsx` | no | no | no |
| `parquet` | no | `.parquet` | no | no | no |
| `feather` | no | `.feather` | no | no | no |
| `zarr` | no | `.zarr` | no | no | no |
| `nc` | no | `.nc` | no | no | no |

`compact` is [a text of a header and tables](compact.md), written by `to_compact` of a stations result (`StationsResult`),
of a values result (`ValuesResult`), of an interpolated or a summarized one and of a history result (`HistoryResult`, and
`TimeseriesHistory` for the histories of every station), and by `to_format("compact")` of the results; the history route,
command and tool offer it too (`format=compact`, `--format compact`: see [Compact format](compact.md#history)), and so do
`providers`, `coverage`, `statistics`, `station-ids`, `kostra`, `glossary`, `alerts`, `storm-cells` and `issues`, whose answers
(`ProvidersAnswer.to_compact()`, `wetterdienst.io.compact.coverage_text()`, `StatisticsResult.to_compact()`,
`StationIdSearchResult.to_compact()`, `DwdKostraResult.to_compact()`, `wetterdienst.io.compact.glossary_text()`, `DwdWeatherAlertResult.to_compact()`, `DwdStormCellsResult.to_compact()` and `wetterdienst.ui.core.get_issues_compact()`: none is a
result of this page, and the statistics and station-ids results have no `to_format`, that of `kostra` renders `json`, `csv` and `compact`, nor has the glossary a result, nor the runs of `issues`, a list) are not results of this page (the alerts and storm cells results have one: each renders `json`, `geojson`, `csv` and `compact`). It is not a file: a `to_target` file is chosen by its extension, and none writes it.

The five results and the alerts result of `dwd/alerts` satisfy `FormattableResult` (`wetterdienst.model.result`), a
small `typing.Protocol` of `to_dict`, `to_json` and `to_format`, so that one function can write them all (the radar
result is a set of arrays, not a table, and does not). The history result has JSON and the compact text
and no other format: `to_format("json")`, in any case, is its `to_json`, `to_format("compact")` its `to_compact`, and
`to_format("csv")` is an `UnknownFormatError` naming `json` and `compact` as the ones supported. The alerts result of `dwd/alerts` has `json`, `geojson`,
`csv` and `compact`, in any case, and takes the `indent` and the `with_metadata` of the others. Its `to_target` writes files
only, `.json`, `.geojson` and `.csv` (the table above lists them, but those are the files of the other results; the
alerts have writers of their own, which read the extension before the file is looked for): an
alert is nested, so a database target and every other file type is an `ExportRefusedError` naming the three. What a
row of its CSV is, and what the files hold, is on the [alerts page](../data/provider/dwd/alerts/index.md#to-a-file).
The storm cells result of `dwd/storm_cells` is the same: `json`, `geojson` and `csv`, files only (`compact` is a text, not a file), with its `to_target`
and `wetterdienst storm-cells --target` as the alerts have them, a scan with no cell written as it is
([storm cells page](../data/provider/dwd/storm_cells/index.md#to-a-file)).

`to_format` takes one set of arguments for any format and gives each format those it takes: `with_metadata`,
`with_stations` and `indent` for JSON (a stations result has no `with_stations`), `with_metadata` and `indent` for
GeoJSON, `width`, `height`, `scale`, `max_side` and `max_points` for a chart, and none for CSV and NDJSON. A name that is none of
these is a `TypeError` listing them. A format it does not know is an `UnknownFormatError`, which names the format and lists the
supported ones; it is a `KeyError` and a `ValueError` both, so either `except` catches it.

A number that is not finite, `NaN` or an infinity, is written as `null` in every JSON format: `to_json`, `to_geojson`,
the `.json`, `.geojson`, `.jsonl` and `.ndjson` file targets, and the JSON, GeoJSON and NDJSON answers of the command
line, the REST API and MCP. JSON has no such number (RFC 8259), and a strict parser such as JavaScript's `JSON.parse`
refuses the bare `NaN` and `Infinity` that Python writes. A position is numbers only in GeoJSON, so a station whose
elevation is not finite has no z, and one whose longitude or latitude is not finite has a `null` geometry. `to_dict`
returns the float as it is.

A `.json` or `.jsonl` file holds the records of the frame, where `--format=json` and `to_json` write the response
envelope. `ndjson` is those records alone, a JSON object a line: `to_format("ndjson")` and the `.jsonl` file hold
them, and the lines between the `metadata` head and the `end` line that the command line and the REST API stream
hold the same records (they keep those two lines, and the stream, as the transport's; `interpolate` and `summarize`
have none). The records are the same and the text of a number need not be: polars writes `0.00005` where the
stream has `5e-05`.

InfluxDB stores readings at a time, so a frame without a `timestamp`, such as the stations, or without a `station_id`,
`resolution` or `dataset`, such as an interpolated or summarized result, is refused with an `ExportRefusedError` that
names what is missing; write those to a file or to another database.

## Formats and targets not offered

These are left out on purpose, so that none is asked for again without a reason to change it.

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
