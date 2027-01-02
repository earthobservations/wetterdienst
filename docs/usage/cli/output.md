# Output and files on the command line

Choose the format of an answer, or write it to a file or a database. Data goes to stdout as JSON unless you say
otherwise.

## Ask for compact text

[Compact text](../compact.md) is a header and plain tables, usually much shorter than JSON. This is the
[first command](../cli.md#your-first-command) again, as compact text:

```bash
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=01048 --timestamp=2020-01-01/2020-01-03 --format=compact
```

```text
# wetterdienst-compact/1 values
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
...
## values daily/climate_summary station=01048
# flags: 10 (all rows)
timestamp,temperature_air_mean_2m(°C)
2020-01-01,2.4
2020-01-02,0.2
2020-01-03,3.6

# end rows=3
```

## Formats

Which formats `--format` takes depends on the command.

<!-- options: stations values interpolate summarize alerts storm-cells statistics station-ids kostra coverage providers glossary issues history -->
<!-- parameters -->

- **`--format`** · one of the formats of the command, see the table · default `json`

<!-- /parameters -->
<!-- /options -->

<!-- formats -->

| Command | Formats |
| --- | --- |
| `stations`, `values` | `json`, `geojson`, `csv`, `ndjson`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` |
| `interpolate`, `summarize` | `json`, `geojson`, `csv`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` |
| `alerts`, `storm-cells` | `json`, `geojson`, `csv`, `compact` |
| `statistics` | `json`, `csv`, `ndjson`, `compact` |
| `station-ids`, `kostra` | `json`, `csv`, `compact` |
| `coverage`, `providers`, `glossary`, `issues`, `history` | `json`, `compact` |

<!-- /formats -->

- `ndjson` is one JSON object per line: the metadata, each row, then an `end` line.
- `csv` of `statistics` has one row per group.
- `csv` of `station-ids` and `kostra` has the table only, without the metadata.
- `html`, `png`, `jpg`, `svg` and `pdf` draw a [chart](../restapi/charts.md). They need the `plotting` extra.
- With `--target`, `alerts` and `storm-cells` take the format from the file's extension.

The command line and the REST API render the same request the same way, the
[`metadata` block](../restapi.md#response-metadata) included.

<details>
<summary>How much shorter compact text is</summary>

| Command | Size of compact text, JSON = 100 % | Layout |
| --- | --- | --- |
| `values` | 3 to 16 % from a month of daily readings up, 30 to 42 % for a few days | [values](../compact.md#an-answer) |
| `interpolate`, `summarize` | 7 to 18 % | [estimates](../compact.md#interpolate-and-summarize) |
| `stations` | 23 to 54 % | [stations](../compact.md#stations) |
| `providers` | 34 to 60 %; 37 % for all providers | [providers](../compact.md#providers) |
| `coverage` | 34 to 42 % | [coverage](../compact.md#coverage) |
| `statistics` | 35 to 54 % | [statistics](../compact.md#statistics) |
| `station-ids` | 47 to 76 % | [station ids](../compact.md#station-ids) |
| `alerts` | 59 to 80 % | [alerts](../compact.md#alerts) |
| `history` | 21 to 43 % | [history](../compact.md#history) |
| `glossary` | 23 to 59 % | [glossary](../compact.md#glossary) |
| `kostra` | 19 to 67 % | [kostra](../compact.md#kostra) |
| `storm-cells` | 43 to 66 %; down to 21 % with `--geometry=centroid --track=false` | [storm cells](../compact.md#storm-cells) |
| `issues` | about 33 % | [issues](../compact.md#issues) |

No other command writes compact text. `fields`, `auth`, `radar`, `cache`, `info` and `restapi` have no `--format`.

The figures are those of example calls, and another call can fall outside them. They are measured in characters on the
command line against the JSON the same command prints without `--pretty`: `coverage`, `providers`, `glossary` and
`issues` indent theirs, the others write it on one line. The linked pages show the layout; their sizes compare with
the JSON of the REST API or the MCP tools, so they differ.

</details>

## Write to a file or a database

```bash
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2020-05 \
  --target=file://values.csv
```

The extension of a file decides its format, and a database target is a connection string such as
`duckdb:///obs.duckdb?table=weather`. [Export](../export.md) lists every target.

<!-- options: stations history values interpolate summarize alerts storm-cells -->
<!-- parameters -->

- **`--target`** · text · optional

  Write here instead of stdout. `history` writes a `.json` file (`.txt` for compact text). `alerts` and `storm-cells`
  write `.json`, `.geojson` or `.csv` files only.

  Commands: `stations`, `history`, `values`, `interpolate`, `summarize`, `alerts`, `storm-cells`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize alerts storm-cells -->
<!-- parameters -->

- **`--if-exists`** · one of `replace`, `append`, `fail`, `skip` · default `replace`

  What to do if the target already holds data. A file takes no `append`.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `alerts`, `storm-cells`.

<!-- /parameters -->
<!-- /options -->

<!-- options: values interpolate summarize statistics -->
<!-- parameters -->

- **`--with-sources`** · true or false · default `false`

  List the files the values were read from in the `metadata` block of JSON output, with the SHA-256 of each: see
  [the files an answer was read from](../restapi/values.md#the-files-an-answer-was-read-from). With `--target`, a
  Parquet, NetCDF or Zarr file holds the list, and any other file needs `--with-metadata`, which writes it beside the
  file. A database has no place for it: that, and a file without `--with-metadata`, is refused before any download.

  Commands: `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations history values interpolate summarize alerts storm-cells station-ids kostra statistics -->
<!-- parameters -->

- **`--pretty`** · true or false · default `false`

  Indent JSON on stdout, and in the file of `history`, `alerts` and `storm-cells`.

  Commands: `stations`, `history`, `values`, `interpolate`, `summarize`, `alerts`, `storm-cells`, `station-ids`,
  `kostra`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations history values interpolate summarize alerts storm-cells -->
<!-- parameters -->

- **`--with-metadata`** · true or false · default `false`

  Add units and what the quality flags mean to the `metadata` block; `values`, `interpolate` and `summarize` add a
  `settings` block too. `alerts` and `storm-cells` need `--target` with it and only write a file beside it.

  Commands: `stations`, `history`, `values`, `interpolate`, `summarize`, `alerts`, `storm-cells`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize -->
<!-- parameters -->

- **`--width`**, **`--height`** · whole number, 1 or more · optional

  The size of a chart image (`png`, `jpg`, `svg`, `pdf`) in pixels; `html` ignores it.

  Commands: `stations`, `values`, `interpolate`, `summarize`.

- **`--scale`** · number, above 0 · optional

  Scales a chart image.

  Commands: `stations`, `values`, `interpolate`, `summarize`.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>Metadata beside a file, and databases</summary>

- Of `values`, `stations`, `interpolate` and `summarize`, a `.csv`, `.xlsx`, `.json`, `.jsonl`, `.ndjson`, `.geojson`
  or `.feather` file holds the data only. With `--with-metadata` the block is in `<file>.metadata.json`. A
  `.parquet`, `.nc` or `.zarr` file holds it itself, see
  [licence and date in a file](../export.md#licence-credit-and-date-in-a-file).
- A JSON file of `alerts`, `storm-cells` or `history` holds the block. `history` writes no second file.
- A database target with `--with-metadata` is refused (exit `1`). `alerts` and `storm-cells` take no database
  target at all (exit `2`).
- InfluxDB refuses `fail` and `skip`. `replace` and `append` both add points there; nothing is deleted.
- `alerts` and `storm-cells` write the file even when nothing was active.
- `values`, `stations`, `interpolate` and `summarize` write nothing when they find no data: the target is left as it
  was, and stderr says so.

</details>

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| the folder of `--target` does not exist | create it first; the command does not | `1` |
| `append` to a file is refused | only a database takes `append` | `1` |
| `--format` does not match the extension (`alerts`, `storm-cells`) | the extension decides what is written | `2` |
| a missing extra | files such as Excel need `export` or `excel`, databases their own | `1` |
