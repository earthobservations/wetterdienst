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

`--format` has the choices below. `values`, `stations`, `interpolate` and `summarize` can also draw a
[chart](../restapi/charts.md) (`html`, `png`, `jpg`, `svg`, `pdf`), which needs the `plotting` extra.

<!-- options: stations values -->
<!-- parameters -->

- **`--format`** · one of `json`, `geojson`, `csv`, `ndjson`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` · default `json`

  `ndjson` is one JSON object per line: the metadata, each row, then an `end` line.

  Commands: `stations`, `values`.

<!-- /parameters -->
<!-- /options -->

<!-- options: interpolate summarize -->
<!-- parameters -->

- **`--format`** · one of `json`, `geojson`, `csv`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` · default `json`

  Data or a chart. There is no `ndjson`.

  Commands: `interpolate`, `summarize`.

<!-- /parameters -->
<!-- /options -->

<!-- options: alerts storm-cells -->
<!-- parameters -->

- **`--format`** · one of `json`, `geojson`, `csv`, `compact` · default `json`

  With `--target`, the file's extension decides the format.

  Commands: `alerts`, `storm-cells`.

<!-- /parameters -->
<!-- /options -->

<!-- options: statistics -->
<!-- parameters -->

- **`--format`** · one of `json`, `csv`, `ndjson`, `compact` · default `json`

  `csv` has one row per group.

  Commands: `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: station-ids kostra -->
<!-- parameters -->

- **`--format`** · one of `json`, `csv`, `compact` · default `json`

  `csv` has the table only, without the metadata.

  Commands: `station-ids`, `kostra`.

<!-- /parameters -->
<!-- /options -->

<!-- options: coverage providers glossary issues history -->
<!-- parameters -->

- **`--format`** · one of `json`, `compact` · default `json`

  JSON or compact text.

  Commands: `coverage`, `providers`, `glossary`, `issues`, `history`.

<!-- /parameters -->
<!-- /options -->

The command line and the REST API render the same request the same way, the
[`metadata` block](../restapi.md#response-metadata) included.

<details>
<summary>How much shorter compact text is</summary>

| Command | Characters, against the JSON | Layout |
| --- | --- | --- |
| `values` | about a tenth: the header and a table per station and dataset, the unit in its column line | [values](../compact.md#an-answer) |
| `interpolate`, `summarize` | a fifth to a tenth | [estimates](../compact.md#interpolate-and-summarize) |
| `stations` | a half to a quarter: one table, a row per station and dataset | [stations](../compact.md#stations) |
| `providers` | about 60 %: providers, licences (each once) and networks | [providers](../compact.md#providers) |
| `coverage` | a half to two thirds: a table per dataset, a row per parameter | [coverage](../compact.md#coverage) |
| `statistics` | about half: the groups of each parameter, the series and their statistics | [statistics](../compact.md#statistics) |
| `station-ids` | about half: the stations, providers, licences and networks asked | [station ids](../compact.md#station-ids) |
| `alerts` | 7 to 29 % smaller: the polygons are written alike | [alerts](../compact.md#alerts) |
| `history` | usually under a third with all sections of a long history | [history](../compact.md#history) |
| `glossary` | a quarter to three fifths smaller | [glossary](../compact.md#glossary) |
| `kostra` | a fifth to three quarters | [kostra](../compact.md#kostra) |
| `storm-cells` | 35 to 73 % smaller | [storm cells](../compact.md#storm-cells) |
| `issues` | about half | [issues](../compact.md#issues) |

No other command writes compact text. `fields`, `auth`, `radar`, `cache`, `info` and `restapi` have no `--format`.
The figures are examples; the linked pages say how they were measured.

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
