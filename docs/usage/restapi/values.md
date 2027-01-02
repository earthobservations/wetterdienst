# Get values

Get the measured or forecast values of one or more weather stations.

`GET /api/v1/values`, and `/api/values` is [the same route](versioning.md).

<!-- example -->

## Example

How much rain fell at Zinnwald-Georgenfeld (station `05779`) in the flood of August 2002?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=05779" \
  -d "timestamp=2002-08-11/2002-08-13"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/climate_summary/precipitation_amount",
    ],
    start="2002-08-11",
    end="2002-08-13",
)
values = request.filter_by_station_id("05779").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --stations=05779 \
  --timestamp=2002-08-11/2002-08-13
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `values`, which answers [compact text](../compact.md) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/climate_summary/precipitation_amount",
  "stations": "05779",
  "timestamp": "2002-08-11/2002-08-13"
}
```

<!-- /tabs -->

The answer to the REST call, shortened to a part of `metadata` and the first of its three values (the other two are 312.0 mm on
12 August and 26.3 mm on 13 August):

```json
{
  "metadata": {
    "provider": {
      "name_english": "German Weather Service",
      "attribution": "Source: Deutscher Wetterdienst"
    },
    "counts": {"stations": 1, "rows": 3},
    "warnings": []
  },
  "values": [
    {
      "station_id": "05779",
      "resolution": "daily",
      "dataset": "climate_summary",
      "parameter": "precipitation_amount",
      "timestamp": "2002-08-11T00:00:00.000000+00:00",
      "value": 67.9,
      "quality_flags": "10"
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs `provider`, `network`, `parameters` and one way to [choose the stations](#choose-the-stations).
Separate the entries of a list with commas. A server may set its own default for some options
([settings](../settings.md)).

### What to read

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=dwd`

- **`network`** · text · required

  The network of that service. Example: `network=observation`

- **`parameters`** · list · required

  What to read, as `resolution/dataset` or `resolution/dataset/parameter`.
  Example: `parameters=daily/climate_summary/temperature_air_mean_2m`

<!-- /parameters -->

[Which providers and parameters are there](../../data/index.md).

<details>
<summary>Data releases and forecast runs</summary>

<!-- parameters -->

- **`periods`** · list · optional

  The releases to read: `historical`, `recent`, `now`, `future`. Left out, they follow from `timestamp`, or are all
  there are. A release the dataset does not have is skipped with a warning, and if it has none of them the request is
  refused. Example: `periods=recent`

- **`issue`** · text · optional

  The model run of a `dwd/mosmix`, `dwd/dmo` or `dwd/swsmos` forecast. Left out, the latest one. Other networks
  ignore it. DWD keeps only recent runs, which
  [`/api/v1/issues`](issues.md) lists. Example: `issue=2026-12-01T06:00`

- **`lead_time`** · one of `short`, `long` · optional

  The forecast range of `dwd/dmo`. Left out, `short`. Other networks ignore it. Example: `lead_time=long`

<!-- /parameters -->

</details>

### Choose the stations

Use exactly one of these ways: ids, a name, a point, a box, international ids, a region, or all.
[Find stations](stations.md) shows what each of them finds.

<!-- parameters -->

- **`stations`** · list · optional

  Station ids. An id the requested datasets do not have is left out and named in a warning. Example: `stations=01048,04411`

- **`name`** · text · optional

  The station whose name matches best. With `timestamp`, only stations with a record in that window are matched.
  Example: `name=Dresden`

- **`latitude`** · number, -90 to 90 · optional

  A point, with `longitude` and either `rank` or `distance`. Example: `latitude=50.73`

- **`longitude`** · number, -180 to 180 · optional

  The other half of the point. Example: `longitude=13.75`

- **`rank`** · whole number, 1 to 1000000 · optional

  The nearest so many stations that have values. With `name`, the best so many matches (1 if left out).
  Example: `rank=3`

- **`distance`** · number, 0 or more · optional

  All stations within so many kilometres of the point. Example: `distance=25`

- **`left`** · number, -180 to 180 · optional

  Western edge of a box on the map. A box needs all four edges. Example: `left=13`

- **`bottom`** · number, -90 to 90 · optional

  Southern edge of the box. Example: `bottom=50`

- **`right`** · number, -180 to 180 · optional

  Eastern edge of the box. Example: `right=15`

- **`top`** · number, -90 to 90 · optional

  Northern edge of the box. Example: `top=51`

- **`wmo_id`** · list · optional

  [WMO numbers](../station_ids.md). Every station that has one of them. Example: `wmo_id=10381`

- **`wigos_id`** · list · optional

  WIGOS identifiers, as the [network publishes them](../station_ids.md). Many of `dwd/observation` are German ones.
  Example: `wigos_id=0-276-3-44`

- **`icao_id`** · list · optional

  ICAO codes of aerodromes. Only where a [network publishes them](../station_ids.md): `dwd/observation` has none.
  Example: `icao_id=EDDH`

- **`region`** · list · optional

  A state or province, named as the provider lists it, in any case. A region the network does not have is refused.
  Example: `region=Hamburg`

- **`all`** · true or false · default `false`

  Every station of the requested datasets. Mind the [station limit](#limits). Example: `all=true`

<!-- /parameters -->

<details>
<summary>Loose name matching, and skipping stations with gaps</summary>

<!-- parameters -->

- **`name_threshold`** · number, 0 to 1 · default `0.8`

  How close a name has to be for `name`: `0` takes any, `1` only the exact one. Example: `name_threshold=0.6`

- **`min_coverage`** · number, 0 to 1 · optional

  Leave out stations with less than this share of the readings of the window. Left out, no station is left out (or the
  server's `WD_TS_MIN_COVERAGE` applies); `0` leaves out none. Example: `min_coverage=0.8`

- **`min_coverage_by`** · one of `min`, `mean`, `max` · default `min`

  Which of the parameters' shares counts: the lowest, the average or the highest. It does nothing without `min_coverage`. Example: `min_coverage_by=mean`

<!-- /parameters -->

</details>

### When

<!-- parameters -->

- **`timestamp`** · text · optional

  A date or a range, in [ISO 8601](#time-windows). A date covers everything it names. Some datasets cannot be read
  without one. Example: `timestamp=2020-05-01/2020-05-05`

<!-- /parameters -->

<details>
<summary>Stations that closed just before the window</summary>

<!-- parameters -->

- **`station_end_tolerance_days`** · whole number, 0 to 3660 · optional

  With `name`: how many days before the window a station may have ended and still be matched. Left out, 2 days for
  data up to daily, 62 for monthly and 732 for annual. Example: `station_end_tolerance_days=0`

<!-- /parameters -->

</details>

### Shape of the answer

<!-- parameters -->

- **`format`** · one of `json`, `geojson`, `csv`, `ndjson`, `compact`, `parquet`, `html`, `png`, `jpg`, `svg`, `pdf` · default `json`

  Data, or a chart (`html` and the image formats). Charts are [off unless the server's owner switched them
  on](charts.md). `ndjson` and `csv` are [streamed](streaming.md). `parquet` is a [Parquet file](#parquet).
  Example: `format=csv`

- **`shape`** · one of `long`, `wide` · default `long`

  `long` has one row per value, `wide` one column per parameter. `compact` ignores it. Example: `shape=wide`

- **`with_stations`** · true or false · default `false`

  Add the stations that have rows, in `json`. `ndjson` refuses it, the other formats ignore it: `geojson` and
  `compact` have the stations anyway. Example: `with_stations=true`

- **`with_metadata`** · true or false · default `false`

  Add the units of the parameters, what the quality flags mean and the settings used. A `csv` or a chart has no
  place for them, and a `parquet` file holds the units and the flags, not the settings.
  Example: `with_metadata=true`

- **`with_sources`** · true or false · default `false`

  List the files the values were read from, with the SHA-256 of each: see
  [the files an answer was read from](values.md#the-files-an-answer-was-read-from). Example: `with_sources=true`

- **`with_progress`** · true or false · default `false`

  With `format=ndjson`, a line after each station that says how many are done: see
  [progress](streaming.md#progress). Refused with another format, `sort` or `first`. Example: `with_progress=true`

<!-- /parameters -->

<details>
<summary>Units, names, empty values and charts</summary>

<!-- parameters -->

- **`convert_units`** · true or false · default `true`

  Convert to common units. `false` keeps the source's units. Example: `convert_units=false`

- **`unit_targets`** · JSON object · optional

  The unit you want per quantity ([units](../units.md)).
  With `curl`, send it with `--data-urlencode`. Example: `unit_targets={"temperature": "degree_fahrenheit"}`

- **`humanize`** · true or false · default `true`

  Readable parameter names. `false` gives the provider's own codes. Example: `humanize=false`

- **`drop_nulls`** · true or false · default `true`

  Leave out rows without a value. No effect with `shape=wide`. Example: `drop_nulls=false`

- **`pretty`** · true or false · default `false`

  Indent JSON and GeoJSON. Example: `pretty=true`

- **`width`** · whole number, above 0 · optional

  Width of a chart image in pixels. Example: `width=800`

- **`height`** · whole number, above 0 · optional

  Height of a chart image in pixels. Example: `height=400`

- **`scale`** · number, above 0 · optional

  Makes an image so many times as large. Example: `scale=2`

<!-- /parameters -->

</details>

### Choose the rows

The server can pick rows for you, such as the ten hottest days. How these work together, and what the answer then
reports about its search, is under [Choose the rows](choose-the-rows.md).

<!-- parameters -->

- **`filter`** · text · optional

  Keep the rows that meet every condition, separated by commas. A condition on `value` needs parameters of one unit
  and `shape=long`, so name one parameter. Example: `filter=value<=-20,month=12`

- **`sort`** · text · optional

  Order by columns, `-` for highest first. Example: `sort=-value`

- **`first`** · whole number, 1 to 10000 · optional

  The first so many rows of each station and parameter in that order, ties included. Needs `sort`.
  Example: `first=10`

- **`by`** · text · optional

  The groups `first` counts in, such as `station_id,year`, or `none` for all stations together. Needs `first`.
  Example: `by=station_id,year`

- **`max_rows`** · whole number, 1 to 10000 · optional

  The most rows of the whole answer. Example: `max_rows=20`

- **`timezone`** · text · optional

  The clock by which `year`, `month`, `day`, `hour` and a `timestamp` without an offset are read, for values finer
  than daily: [Local time](choose-the-rows.md#local-time). Example: `timezone=Europe/Berlin`

<!-- /parameters -->

### Quality checks

Values are checked for [plausibility](../../data/plausibility.md). Each check has a mode:

| Mode | The value | `quality_flags` gets |
| --- | --- | --- |
| `hard` | removed (the floor check sets 0.0 instead) | `rejected:<check>,raw:<number>` |
| `soft` | kept | `suspect:<check>` |

A removed value is empty, and rows without a value are left out. The warning `rejected-by-plausibility` counts them.
To see those rows and their flags, add `drop_nulls=false` (or `shape=wide`).

<!-- parameters -->

- **`plausibility`** · one of `soft`, `hard` · optional

  One mode for every check at once. A `plausibility_…` parameter beside it wins. Example: `plausibility=soft`

- **`value_limits`** · JSON object · optional

  Your own lowest and highest value per parameter, `null` for no bound. With `curl`, send it with
  `--data-urlencode`.
  `plausibility_limits` sets what happens to a value outside (the check `limits`). Example: `value_limits={"temperature_air_mean_2m": [-30, 45]}`

<!-- /parameters -->

<details>
<summary>One mode per check</summary>

<!-- parameters -->

- **`plausibility_range`** · one of `soft`, `hard` · default `hard`

  A value outside what is physically possible. Example: `plausibility_range=soft`

- **`plausibility_elevation`** · one of `soft`, `hard` · default `hard`

  A station pressure that does not fit the station's altitude. Example: `plausibility_elevation=soft`

- **`plausibility_stuck`** · one of `soft`, `hard` · default `soft`

  A sensor that held one value for too long. Example: `plausibility_stuck=hard`

- **`plausibility_consistency`** · one of `soft`, `hard` · default `hard`

  A reading that another parameter of the same file contradicts, by a provider's own rules.
  Example: `plausibility_consistency=soft`

- **`plausibility_floor`** · one of `soft`, `hard` · default `hard`

  A model value a little below its floor, such as negative rain. `hard` sets it to 0.0.
  Example: `plausibility_floor=soft`

- **`plausibility_limits`** · one of `soft`, `hard` · default `hard`

  A value outside your `value_limits`. Example: `plausibility_limits=soft`

- **`plausibility_source`** · one of `soft`, `hard` · default `soft`

  A value the source itself marks as wrong or doubtful, such as GHCN-Daily `QFLAG` or DMI `validity:false`. A doubtful one of a source that tells the two apart is only
  flagged, in either mode. Example: `plausibility_source=hard`

- **`plausibility_step`** · one of `soft`, `hard` · default `soft`

  A jump between two readings larger than weather makes. Example: `plausibility_step=hard`

- **`plausibility_relations`** · one of `soft`, `hard` · default `soft`

  Two readings that contradict each other, such as a maximum below the mean, or more sunshine than the day is long.
  Not the same as `consistency`, which is a provider's own rules.
  Example: `plausibility_relations=hard`

<!-- /parameters -->

</details>

<details>
<summary>How limits and forecasts are judged</summary>

- A key of `value_limits` is a parameter name, which holds in every dataset, or `resolution/dataset/parameter`, which holds
  in that one and wins over the name.
- The bounds are in the unit of the answer. A value outside them is removed, or flagged `suspect:limits` with
  `plausibility_limits=soft`.
- A name that is no parameter is refused with a 400. A low bound above the high one, two `null`, a bound that is no
  finite number and text that is no JSON object are a 422.
- Your entries are added to the server's `WD_TS_VALUE_LIMITS`, and yours win where both give the same key. `/api/settings` reports the server's under `values`.
- On a forecast network (`kind` `forecast`: `dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) every
  check but `floor` and `limits` only flags, whatever its mode.
- A server can set each mode with `WD_TS_PLAUSIBILITY__RANGE` and so on. A check you do not name keeps the server's.
- `interpolate` and `summarize` take no mode: they always leave out a suspect value.

</details>

## The answer

JSON has these parts:

| Part | When | What it holds |
| --- | --- | --- |
| `values` | always | one entry per value: station, resolution, dataset, parameter, time, value and quality flags |
| `metadata` | always | [source, licence, credit line, your request, counts and warnings](answers.md) |
| `stations` | `with_stations=true` | the stations that have rows, one entry per dataset |
| `settings` | `with_metadata=true` | the settings the answer was got with |

- Timestamps are UTC, in ISO 8601.
- The entries are grouped by station, then resolution, dataset and parameter, each group in time order, unless
  `filter`, `sort` or `first` chose the rows.
- With `shape=wide` an entry is one time of one station and resolution, with one key per parameter and its
  `_quality_flags`. If you ask for several datasets of different names, each key starts with the dataset name
  (`climate_summary_wind_gust_max`).
- `format=geojson` is a [FeatureCollection](answers.md#geojson), with the values under each
  feature.
- A time window without readings is a 200 with an empty `values`, not an error.

> [!NOTE]
> **A station you named is missing?** Look in `metadata.warnings`: `station-without-rows` (no readings, told if another
> named station has rows), `unknown-station`, `station-skipped` (with `min_coverage`) or `file-skipped`. A station whose
> rows `filter`, `first` or `max_rows` left out is not named.

## The files an answer was read from

`with_sources=true` lists the files the values were read from in `metadata.sources`, so that you can tell later whether
a provider has changed one. It is off by default and then costs nothing. `values`, `statistics`, `interpolate` and
`summarize` take it with `format=json`; `values`, `interpolate` and `summarize` also with `geojson`, and `values` with
`parquet`. A format without a `metadata` block is refused. The
[MCP](../mcp.md) tools do not take it.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048" \
  -d "timestamp=2020" \
  -d "with_sources=true"
```

Each entry has:

| key | what it is |
| --- | --- |
| `url` | the address asked for |
| `status` | `read`, `not_found` (the provider answered 404), `failed`, or `unreadable` (it arrived and could not be read) |
| `last_modified` | the provider's `Last-Modified` of the file, `null` where it gives none |
| `fetched_at` | when the copy read was downloaded, or last confirmed as unchanged; `null` where that is not known |
| `from_cache` | whether the copy was served from the cache |
| `sha256`, `bytes` | fingerprint and size of the body as read: an archive as it is, a `Content-Encoding` undone |

In Python, set `Options(with_sources=True)` and read `result.sources`; `to_dict(with_metadata=True)` holds the list
too. On the command line it is `--with-sources`. A result of `values().query()`, and of a `values` object that is used
again, lists what its reader has read so far.

A file written with the option holds the list where it has a place for it: a Parquet, NetCDF or Zarr file in itself,
any other file in `<file>.metadata.json` with `to_target(..., with_metadata=True)` (`--with-metadata`). A database,
and any other file without `with_metadata`, would drop it: `to_target` and `--target` refuse these, the command line
before any download. `values().to_target(...)` takes no `with_metadata`: for a file of records,
write `values().all()`.

To check a file later, download it again and compare the SHA-256 (`curl -sL --compressed <url> | sha256sum`).

What the list does and does not say:

- It names files **read**, not those a row of the answer came from: a file of a period that your window left nothing of
  is listed, and so is one of a station that gave no value.
- What is read to select the stations is not listed, and neither is a directory listing. A station list or another
  file that is downloaded while a station's values are collected is.
- `unreadable` is told where the library notices it. A file that is skipped may still say `read`; the warning
  `file-skipped` says that one was.
- A provider overwrites its files in place. A file of current data changes daily, also where your rows did not, and an
  old version cannot be fetched again: the list detects a change, it does not pin a version. Keep your own copy of what
  you publish.
- Where a provider has an API instead of files, `url` is one request and the fingerprint that of its answer, which may
  differ between two calls although the data did not (a time of the request in the body).
- No credential is ever listed: user information, fragments and the token of a pre-signed link are cut, and a query
  (`…`) is, unless the provider's query only names what was asked (stations, time, parameters).
- `metadata.sources_complete` is `false` where the list may miss a file, or holds only the first 10,000.
- For DWD's MOSMIX and DMO forecasts `last_modified`, `fetched_at` and `from_cache` are `null`.

## Parquet

`format=parquet` gives the rows as one Parquet file, which for thousands of rows is a fraction of the size of the JSON or
CSV. The column types are kept: `timestamp` is a UTC datetime and `value` a number.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" -o values.parquet \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048" \
  -d "timestamp=2020" \
  -d "format=parquet"
```

In Python, `pl.read_parquet("values.parquet")` of polars reads the rows, and
`pl.read_parquet_metadata("values.parquet")["license"]` gives `CC-BY-4.0`.

pandas (`pd.read_parquet`) and DuckDB (`read_parquet` of a saved file, `parquet_kv_metadata` for what follows) read it
too.

- The key-value metadata of the file holds `provider`, `license`, `license_url`, `attribution`, `processing_note`,
  `retrieved_at` and `data_updated_at` (each where there is one), and the whole `metadata` block of the JSON answer as
  `wetterdienst_metadata`: the same keys as a [file written by `to_target`](../export.md#licence-credit-and-date-in-a-file). The
  `X-Wetterdienst-*` headers say the same.
- It is one body, held to the `rows` [limit](limits.md). For more rows use `ndjson` or `csv`, which are streamed.
- It is not offered by `stations`, `interpolate`, `summarize` or the [MCP](../mcp/arguments.md) tools.

## Time windows

| `timestamp` | covers |
| --- | --- |
| `2020` | the year |
| `2020-08` | the month |
| `2020-08-01` | the whole day, all 24 readings of hourly data |
| `2020-08-01T12` | that one instant |
| `2020-08/2020-09` | August and September: the start of the first to the end of the second |

A time is UTC unless it carries an offset, or is read in [`timezone`](choose-the-rows.md#local-time) where one is
given. In an address write the `+` of an offset as `%2B`.

<details>
<summary>The same window in Python, the command line and MCP</summary>

`start` and `end` in Python, `--timestamp`, `--start` and `--end` on the command line and `timestamp` of the MCP
tools are read the same way: `end="2020-08-05"` is the whole 5th.

</details>

## Limits

A request that is too large is refused with a 400, mostly before anything is downloaded. The hosted server reads up to 100 stations, and
answers up to 500,000 rows as one body and 10,000,000 as a stream. `GET /api/version` tells what a server allows.
[All limits](limits.md), and [how to get more data](../large-requests.md).

A request has 60 seconds on the hosted server. One that runs out of time after some stations can be a 200 with
[part of the answer](limits.md#an-answer-in-part) and the warning `timeout-partial`. A stream (`csv`, `ndjson`)
may take longer: the 60 seconds hold between two pieces of it. If it runs out, `ndjson` ends with an `error` line and
`csv` is cut off.

With `sort` or `first` the whole answer is read before anything is sent, so a stream then has the row limit and the
60 seconds of one body.

## What can go wrong

An error is a JSON [problem](errors.md): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a weather parameter or dataset the network does not have, a window that cannot be read or ends before it starts, an unknown region or unit |
| 400 | `limit-exceeded` | too many stations or rows |
| 400 | `image-too-large` | a chart longer than 8192 px on a side |
| 403 | `charts-disabled` | a chart format on a server that draws none |
| 404 | `unknown-network`, `not-found` | no such provider and network, or forecast run |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or not exactly one way to choose stations |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `credential-missing`, … | the server lacks a key or a package that the network needs |
| 502, 503, 504 | `upstream-…` | the data provider failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: ask for less, or retry |

## More examples

```bash
# Two stations for a month.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048,04411" \
  -d "timestamp=2020-08"

# A station's lowest temperature of 1950 to 2024, and when it was.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01975" \
  -d "timestamp=1950/2024" \
  -d "sort=value" \
  -d "first=1"

# The latest ICON forecast run for a station. A forecast has no past,
# so an old `timestamp` finds nothing.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=dmo" \
  -d "parameters=hourly/icon/temperature_air_2m" \
  -d "stations=01001"

# Flag what the range check rejects; remove what a stuck sensor wrote.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=hourly/moisture/pressure_air_site" \
  -d "stations=01048" \
  -d "timestamp=2024-01" \
  -d "plausibility_range=soft" \
  -d "plausibility_stuck=hard"

# Flag with every check but the range, which removes.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=hourly/moisture/pressure_air_site" \
  -d "stations=01048" \
  -d "timestamp=2024-01" \
  -d "plausibility=soft" \
  -d "plausibility_range=hard"

# Your own bounds. --data-urlencode writes the JSON into the address.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048" \
  -d "timestamp=2024-01" \
  --data-urlencode 'value_limits={"precipitation_amount": [null, 200]}'
```
