# Choose the rows

Have the server pick the rows you want out of a long series, such as the ten hottest days or every day of hard frost.

`filter`, `sort`, `first`, `by`, `max_rows` and [`timezone`](#local-time) are parameters of
[`GET /api/v1/values`](values.md). They are the same
in the MCP tool `values`, on the command line (`--filter`, `--sort`, `--first`, `--by`, `--max-rows`, `--timezone`) and in Python
([`values().all(filter=...)`](../python-api/read.md#choose-the-rows)). The server reads the whole series, as the same request
without them does, and sends the rows the options name, with a report of what it looked at.

<!-- example -->

## Example

Which was the hottest day in Hamburg (station `01975`) from 1950 to 2024?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl/temperature_air_max_2m" \
  -d "stations=01975" \
  -d "timestamp=1950/2024" \
  -d "sort=-value" \
  -d "first=1"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_max_2m",
    ],
    start="1950",
    end="2024",
)
values = request.filter_by_station_id("01975").values()
print(values.all(sort="-value", first=1).df)
```

**Command line**

```bash
wetterdienst values \
  --provider=dwd \
  --network=observation \
  --parameters=daily/kl/temperature_air_max_2m \
  --stations=01975 \
  --timestamp=1950/2024 \
  --sort=-value \
  --first=1
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `values`, which answers [compact text](../compact.md) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/kl/temperature_air_max_2m",
  "stations": "01975",
  "timestamp": "1950/2024",
  "sort": "-value",
  "first": 1
}
```

<!-- /tabs -->

The answer to the REST call, shortened to the report of the search and the one row:

```json
{
  "metadata": {
    "search": {
      "totals": {"searched": 27394, "expected": 27394, "matched": 1}
    },
    "warnings": []
  },
  "values": [
    {
      "station_id": "01975",
      "parameter": "temperature_air_max_2m",
      "timestamp": "2022-07-20T00:00:00.000000+00:00",
      "value": 39.1,
      "quality_flags": "9"
    }
  ]
}
```

<!-- /example -->

## What picks and shapes the rows

| To | use | where |
| --- | --- | --- |
| pick the time | `timestamp` | [Time windows](values.md#time-windows) |
| pick the stations | `stations`, `name`, a point, a box, ... | [Choose the stations](values.md#choose-the-stations) |
| keep rows by their value, date or another parameter | `filter` | below |
| order the rows | `sort` | below |
| keep the first of that order, per station or group | `first`, `by` | below |
| cut the whole answer | `max_rows` | below |
| read the calendar by a place's clock | `timezone` | [Local time](#local-time) |
| have one column per parameter | `shape=wide` | [Shape and empty rows](#shape-and-empty-rows) |
| keep rows without a value | `drop_nulls=false` | [Shape and empty rows](#shape-and-empty-rows) |
| have implausible readings removed or flagged | `plausibility`, `value_limits` | [Quality checks](values.md#quality-checks) |
| leave out stations with gaps | `min_coverage` | [Choose the stations](values.md#choose-the-stations) |

## Filter, sort and first

Five options, in a fixed order: `filter`, then `sort` and `first` (in the groups of `by`), then `max_rows`. `timezone` sets the clock they read and has no place in that order.

<!-- parameters -->

- **`filter`** · text · optional

  Keep the rows that meet every condition, separated by commas. A condition is a column, an operator and a number; the
  column is `value`, a calendar part or [a parameter's name](#parameters-as-columns).
  Example: `filter=value<=-20,month=12|1|2`

- **`sort`** · text · optional

  The order of the answer: columns separated by commas, `-` before one for descending. Example: `sort=-value`

- **`first`** · whole number, 1 to 10000 · optional

  The first so many rows of each group in that order. Rows that tie with the last one are kept. Needs `sort`.
  Example: `first=10`

- **`by`** · text · optional

  The groups `first` counts in, by default each station; `none` is all stations together. Needs `first`.
  Example: `by=station_id,year`

- **`max_rows`** · whole number, 1 to 10000 · optional

  The most rows of the whole answer, the first of its order, after everything else. Example: `max_rows=20`

- **`timezone`** · text · optional

  The clock by which `year`, `month`, `day` and `hour` are read, and a `timestamp` without an offset. Only for values
  finer than daily. Example: `timezone=Europe/Berlin`

<!-- /parameters -->

A `first` without `sort`, or a `by` without `first`, is refused, and the refusal names the option to add.

Which were the ten hottest days?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_max_2m" \
  -d "stations=01975" \
  -d "timestamp=1900/2024" \
  -d "sort=-value" \
  -d "first=10"
```

Which was the coldest day of every year?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01975" \
  -d "timestamp=1900/2024" \
  -d "sort=value" \
  -d "first=1" \
  -d "by=station_id,year"
```

On which days was it -20 degrees or colder, the latest first?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01975" \
  -d "timestamp=1900/2024" \
  -d "filter=value<=-20" \
  -d "sort=-timestamp"
```

<details>
<summary>Four more questions</summary>

```bash
# The lowest temperature of a station in the window, and the days it was measured on.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01975" \
  -d "timestamp=1900/2024" \
  -d "sort=value" \
  -d "first=1"

# The warmest 24 December of all the stations of a list.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_max_2m" \
  -d "stations=03987,01975" \
  -d "timestamp=1900/2024" \
  -d "filter=month=12,day=24" \
  -d "sort=-value" \
  -d "first=1" \
  -d "by=none"

# The driest day: every day without rain ties at 0.0, so keep the first rows of the tie only.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=03987" \
  -d "timestamp=1900/2024" \
  -d "sort=value" \
  -d "first=1" \
  -d "max_rows=20"

# The earliest autumn frost by the calendar, whatever the year.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1900/2024" \
  -d "filter=value<0,month>=7" \
  -d "sort=month,day" \
  -d "first=1" \
  -d "by=none"
```

</details>

## What the options do

The options pick from the values as the answer would give them: checked, in your units and with readable names. The
stations are chosen first, then the options choose among their rows.

- A missing value meets no condition on it and has no place in a `sort` by it, so it is never among the `first` of
  that order.
- `year`, `month`, `day` and `hour` are UTC, or those of [`timezone`](#local-time).
- `first` counts apart for each parameter, at each station unless `by` says otherwise. With
  [parameters as columns](#parameters-as-columns) it counts timestamps.
- Rows that tie with the last one are all kept.

<details>
<summary>The rules in full: when they act, missing values, the calendar, groups and ties</summary>

The options act on the values as the answer would have them: after the plausibility checks and the conversion of units
(`value` is in the unit the answer is in, and a value a hard check nulled is null), after the humanizing of the names, and
before the shape, the export formats and the cut of a tool's answer. They act on a station when it has been read, so that
the memory of the server holds the rows chosen and not the series read. The stations read are the ones the selection
names: a `rank` is counted with the stations that returned values, and `min_coverage` skips a station by its coverage, both
before the options choose the rows.

- **Missing values never match.** A null `value` meets no condition on `value`, `!=` and `value>=-1000` included, and has no
  place in the order of `first` by `value`: it is not counted and not kept there. A `sort` alone puts a null last, in either direction.
- **The calendar is UTC**, unless a [`timezone`](#local-time) is given. `year`, `month`, `day` and `hour` are those of the timestamp as the answer gives it, which
  is UTC for every provider. For data of a day or coarser the timestamp is a date and the parts are that date's (`hour` is
  0). Without `timezone`, 23:00 of 31 December UTC is `year=2020`, `hour=23`, whatever the time on the clocks of the
  station. A daily value of a source whose day does not start at 00:00 UTC is the date its timestamp gives.
- **Groups.** `first` counts in groups. A group is one parameter of one dataset and resolution, always, and the columns
  of `by`, which is the station unless it says otherwise: `sort=value&first=1` is the lowest value of each parameter at
  each station, `by=none` the lowest of each parameter over all stations, `by=station_id,year` the lowest of each year at
  each station, `by=year` the lowest of each year over the stations. Parameters are never mixed in a group. With a
  [parameter's name](#parameters-as-columns) a row is a timestamp, and a group is the timestamps of a resolution and the
  columns of `by`.
- **Ties.** A row is kept when fewer than `first` rows of its group sort strictly before it, so every row that ties with
  the last one kept is kept too: `first=1` on a record that three days share is three rows. Two rows tie when all the
  columns of `sort` are equal; add `timestamp` to `sort` to have one.

</details>

<details>
<summary>The row cap, the order of the answer, units, the wide shape and formats</summary>

- **`max_rows`** is the last step, after `filter`, `sort` and `first`: the answer is cut to its first rows, in the order
  it has, over all stations and parameters together. No ties are kept, there is no offset and no page. It cuts what is
  returned and nothing that is counted: `metadata.search` still holds what was searched, expected and matched over
  everything, and `returned` beside `matched`, and a `rows-capped` warning says "20 of 25,311 matched rows are
  returned". With sort it keeps the first of the whole order (the lowest, the highest), without it the first rows as
  they are read (by station, by series, by time). It does not raise what may be read (only `first` and `filter` do,
  below), and what the server holds for it is bounded by it: a station is cut to it as it is read. In the wide shape the
  rows are those of the wide frame, a timestamp of a station and resolution, since that is what `counts.rows` counts
  there. A tool's answer may be cut once more to fit its budget: the note of `answer-truncated` then says how many of
  the rows `max_rows` returned are kept, and how many matched.
- **The order of the answer.** Without `sort` the rows are in the order they are read in: by station, by series, by time
  (with [parameters as columns](#parameters-as-columns): by station, by time, by parameter, so that a cut keeps every
  parameter). With `sort` they are ordered by series (resolution, dataset, parameter), then by the keys, then by station and
  timestamp, which fixes the order whatever order the stations arrived in: ties are ordered by station, then
  timestamp. A null is last.
- **`value` and units.** A condition on `value` has one number for every parameter of the request, so it is refused (a
  400) when the parameters are not in one unit, saying to name one, or to name the parameters as columns, which each
  have their own number. `sort=value` is not refused: a group is one parameter.
- **The wide shape.** `year`, `month`, `day` and `hour` work on its rows (a row is one timestamp of one station and
  resolution, and a group is that resolution of the station), and so do the [names of the parameters](#parameters-as-columns),
  which are its columns. `value` is refused in `filter` and `sort`: a row has one column for each parameter and no
  `value`. Use a name, or `shape=long`. A CSV of the rows chosen by `sort` or `first` is one
  frame that was cut, not streamed station by station, so it has the columns the stations delivered.
- **Every format.** `json`, `geojson`, `csv`, `ndjson`, `parquet` and the charts (where the server [draws them](charts.md)) hold the rows chosen. `with_stations` lists the
  stations that have a row left, as it does for any cut of the rows. Forecasts with an issue and `lead_time` are chosen
  among the rows the request reads, as the rows are.

</details>

## Local time

`timezone=Europe/Berlin` reads `year`, `month`, `day` and `hour` of `filter`, `sort` and `by` by the clock in Berlin.
The afternoons of June, by that clock:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=hourly/temperature_air/temperature_air_2m" \
  -d "stations=01975" \
  -d "timestamp=2024" \
  -d "filter=month=6,hour>=12,hour<18" \
  -d "timezone=Europe/Berlin"
```

- **The name** is one of the IANA database, such as `Europe/Berlin` or `America/New_York`, or `UTC`. An offset such as
  `+01:00` is not taken. One zone holds for all stations of a request.
- **`timestamp`** without an offset is read in the zone, also where no other option is given:
  `timestamp=2024-06-15&timezone=Europe/Berlin` is the 24 hours of that day in Berlin, from `2024-06-14T22:00` UTC. A
  bound with an offset keeps its instant. In Python, give `start` and `end` with a time zone.
- **Timestamps of the answer stay UTC**, in every format and in the order of the rows; `metadata.request.timezone`
  names the zone. A row stamped `2024-05-31T22:00` can therefore meet `month=6`.
- **A change of the clock** makes a day of 23 or 25 hours. `hour=2` has no row on the day the clock skips it and two on
  the day it shows it twice.
- **The stamp decides.** An hourly total stamped at the end of its hour counts for the hour it is stamped with.

### Why daily values have no local time

An hourly value is stamped with a moment, which every clock can show. A daily value is stamped with the name of its
day, written as midnight UTC:

| value | stamp (UTC) | by the clock in Berlin | by the clock in New York |
| --- | --- | --- | --- |
| hourly, the hour stamped at midnight | `2024-06-15T00:00Z` | 15 June, 02:00 | 14 June, 20:00 |
| daily, 15 June | `2024-06-15T00:00Z` | still 15 June: it is no moment | still 15 June: it is no moment |

Moved to New York, the daily value would be counted on 14 June. The source has also made it from its own 24 hours
already, which no zone can shift. A request with `timezone` and a daily, monthly or annual parameter is therefore
refused as a whole (`timezone=UTC` is accepted): ask for the hourly values with `timezone` and for the daily ones in a
request of their own.

## Shape and empty rows

- `shape=long`, the default, has one row per value. `shape=wide` has one row per time, station and resolution, with one
  column per parameter. `compact` ignores it.
- `drop_nulls`, `true` by default, leaves out rows without a value. It has no effect with `shape=wide`.

## Parameters as columns

A parameter's name is a column of `filter` and `sort` too, for **two parameters of one station at one time**: frost
with strong gusts, or the wind on the coldest days. A row is then a **timestamp**, not one reading.

Read on 2026-11-25 over the record of Potsdam up to 2024:

```bash
# Frost with strong gusts at Potsdam: 319 days, where the frost alone is 11,578 and the gusts alone 2,368.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m,daily/climate_summary/wind_gust_max" \
  -d "stations=03987" \
  -d "timestamp=1850/2024" \
  -d "filter=temperature_air_min_2m<0,wind_gust_max>=17.2"

# The ten coldest days that have a gust, with the wind of them: 20 rows, 10 days.
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m,daily/climate_summary/wind_gust_max" \
  -d "stations=03987" \
  -d "timestamp=1850/2024" \
  -d "filter=wind_gust_max>=0" \
  -d "sort=temperature_air_min_2m" \
  -d "first=10"
```

<details>
<summary>Names, units, ties and limits of a parameter as a column</summary>

- **One time** is an equal timestamp (of a station and a resolution), not an equal interval: within one resolution two
  parameters meet where their stamps are the same, whatever span each value covers (a mean over a day and a maximum
  over the same day meet at the stamp both carry). The name stands for that parameter's value at it.
- **Names.** The name the answer gives the parameter (`parameter` of the long shape, the column of the wide one, after `humanize`), in either case, among the parameters **of the request**: `temperature_air_min_2m`. Letters, digits and underscores only. Anything else is refused with the names the request has and the closest of them: a 422 located at the option, as a text that cannot be read is, but known only once the request is. A bare name can become ambiguous when a dataset gains a parameter of that name: the spelling after the dataset guards against it. A provider's own names with a space or a sign (`humanize=false`) cannot be written: ask for the humanised names.
- **The same name twice.** A name two requested datasets share (`temperature_air_2m` in `temperature_air` and `dew_point` of the hourly data) is refused, with the spellings that say which; write it after its dataset, as the wide shape does when datasets of several names are requested: `dew_point_temperature_air_2m`. In a request of one dataset a parameter's own name is the one the answer writes and wins (`water_equivalent_snow_depth` is a parameter of `water_equivalent`, and `snow_depth` after its dataset spells the same). Where no spelling tells a parameter apart (`daily/water_equivalent` with `daily/climate_summary`, which has a `snow_depth` too), the refusal says so: request `water_equivalent` alone for its `snow_depth`.
- **A column of the options.** `value`, `year`, `month`, `day`, `hour`, `timestamp` and `station_id` are the columns, never a name, and neither are the reserved words (`window`, `aggregate`, `count`, `min`, ...): each is a 422. No parameter of any provider is called like one (a test holds every provider to it).
- **Conditions.** All hold at one timestamp of a station. A name that is missing at a timestamp (a gust not measured that day, a station without the parameter) meets no condition, `!=` included, and a timestamp has no place in the order of a `sort` by a parameter it lacks. Conditions of `year`, `month`, `day` and `hour` mix in: `temperature_air_min_2m<0,month=12|1|2`.
- **Numbers.** In the unit the answer has for each name, after the conversion of units (`temperature_air_min_2m<32` with `unit_targets` of degrees Fahrenheit), so two names have each their own unit. `coverage` lists the unit of a parameter.
- **`value`.** Not beside a name (a 400, as `value` over two units is): `value` is the value of one row of one parameter, a name is the value at a timestamp. Name the parameter instead.
- **One resolution.** The request holds parameters of one resolution (a 400 otherwise): the timestamps of an hourly and a daily series are not the same instants. Several datasets of one resolution are fine, as in the wide shape, where they share a row.
- **The answer.** The rows of **every requested parameter** at the timestamps chosen, in the order of the plain answer of a station by time and then parameter (not by parameter, so that a cut by `max_rows` or a tool's budget keeps every parameter of the timestamps it keeps) or of `sort` (the keys, station, timestamp, then dataset and parameter). A parameter without a value at a chosen timestamp has no row there (with `drop_nulls=false` a null row): the ten coldest days of Potsdam (1929, 1893, ...) have no gust, so `sort=temperature_air_min_2m&first=10` alone returns their temperatures only; add `filter=wind_gust_max>=0` to ask for days that have both. In the wide shape the answer is the rows of the timestamps.
- **`sort` and `first`.** `sort=temperature_air_min_2m&first=10` ranks the **timestamps** of each station by that parameter and keeps the ten lowest with the ties of the tenth (11 at Potsdam, where two days share the tenth value): `first` counts timestamps, never rows, and `by` groups them by the station and the calendar as before. A `sort` by a name and calendar columns together is fine; `value` is not.
- **`max_rows`.** Counts rows of the answer, as it always did: `max_rows=10` over three parameters is three timestamps and a row of the fourth. The answer is cut exactly, and so are the rows of a station that `query` yields. The rows `all` holds for a later step are never cut inside a timestamp (their sort value is in one of them), so while it reads it may hold up to the number of parameters less one rows more than `max_rows` for a station.
- **`metadata.search`.** Unchanged: a series is a station and a parameter, and `matched` is its rows in the answer. For a parameter that a condition names it is the number of timestamps that held (319 for both at Potsdam), for another it is its rows at those timestamps (fewer if it lacks a value there). `searched` and `expected` are of the whole series, as without names.
- **Limits and streaming.** As for the same options without names: a name reads what the request reads, under the same limits, and a `filter` alone still streams station by station, read up to `stream_rows` like the others. A station's timestamps are made one row each for the names the options use only (a join of those parameters on the stamps, never the whole request's width), so the memory of a station is its own frame and a column or two a name.

An unknown name is refused like this (a 422 located at the option over REST, a tool error, a usage error, `RowSelectionError` in Python):

```text
Invalid `filter` at position 1: `temperature_air_min_2` is not a column of this option; found 'temperature_air_min_2',
expected one of value, year, month, day, hour, or a parameter of this request (temperature_air_min_2m, wind_gust_max).
Did you mean temperature_air_min_2m? Example: filter=value<=-20,month=12|1|2 or temperature_air_min_2m<0.
```

</details>

## What was searched

An answer to a request with one of the options says what it looked at, in `metadata.search`. Read the dates before
the counts: a station's data may start later, or stop earlier, than you asked.

| Member | What it tells you |
| --- | --- |
| `first_timestamp`, `last_timestamp` | the period each series was searched over |
| `searched`, `expected` | the values searched, and how many the request covers |
| `matched` | the rows the options chose, before `max_rows` |

An extreme can be a faulty reading, so look at its `quality_flags`.

<details>
<summary>What a search covers, and faulty extremes</summary>

An answer to a request with one of the options has `metadata.search`, so that a reader knows from when to when the
search went and whether it was complete, and says when it was not. It is there when nothing matched too. The `series`
come before the `totals`, and in each series the dates (`first_timestamp`, `last_timestamp`) before the counts: **read the dates first**. A
series is searched from its own first value to its last, which is not the period of the station, nor the window: a
station whose catalogue says 1883 may have values from 1999, and the lowest of those is the lowest of those.

An extreme can be a faulty reading: read the `quality_flags` of the rows, ask `first=3` for the next ones, or filter
the sign (`filter='value>=0'`) where a negative number is not possible. The options do not judge a reading; they find it. Where a row they put first carries a flag that marks it incomplete
(`completeness:Incomplete`), suspect (`suspect:<check>`) or estimated (a code the provider words so), the answer says so in
an `extreme-flagged` warning that names the station, the date, the value and the flag: for every row `first` keeps, and
for the first row of each series where there is a `sort` alone; only where `sort` orders by `value` or by a parameter's
name. The flags that count, with the provider's words, are on [A flagged extreme](../../data/quality-flags.md#a-flagged-extreme).

</details>

<details>
<summary>The search report, member by member</summary>

This is Hamburg-Kirchwerder (`stations=01979`, `timestamp=1951/2006`, `sort=value`, `first=1`, read on 2026-11-24): the
lowest value is -26.0 on 1956-02-16, found among 16,285 daily values, and 4,169 days of the 20,454 the window covers are
missing, which the answer says:

```json
"search": {
  "options": {"filter": null, "sort": "value", "first": 1, "by": null, "max_rows": null},
  "window": {"start": "1951-01-01T00:00:00.000000+00:00", "end": "2006-12-31T23:59:59.999999+00:00"},
  "series": [{"station_id": "01979", "name": "Hamburg-Kirchwerder", "resolution": "daily",
              "dataset": "climate_summary", "parameter": "temperature_air_min_2m",
              "first_timestamp": "1951-01-01T00:00:00.000000+00:00",
              "last_timestamp": "2006-12-31T00:00:00.000000+00:00",
              "searched": 16285, "expected": 20454, "gaps": 4169, "matched": 1, "returned": 1}],
  "series_omitted": 0,
  "totals": {"stations_read": 1, "stations_with_values": 1, "series": 1, "searched": 16285, "expected": 20454,
             "gaps": 4169, "matched": 1, "returned": 1}
}
```

| Member | What it says |
| --- | --- |
| `options` | the options as they were read (`first` and `by` as given, null for one not given) |
| `window` | the window the request read; where it is null, everything the provider holds for the stations. A provider that needs a window (NOAA GHCN) shows the one that was asked for |
| `series[].name` | the name of the station, null where the provider has none |
| `series[].first_timestamp`, `last_timestamp` | the timestamps of the first and the last value searched: the period the series was searched over |
| `series[].searched` | the values searched: readings with a value, after the plausibility checks and the conversion of units, within the window |
| `series[].expected` | the values the request covers, by the step of its resolution (calendar months and years for monthly and annual data). With a `timestamp` window, from its start to its end or to the last complete reading (yesterday for daily data, the previous hour, month or year), whichever is earlier, and never narrower than the values found (daily and finer values are counted at the place in their step the series' values sit at: hourly values at :53 from 00:05 begin at 00:53, daily values at 00:00 from 06:00 at the next day; null where that place varies and the window may or may not hold a step without a value); without one, from `first_timestamp` to `last_timestamp`. `expected` minus `searched` is what is missing from the request. Null where the resolution has no fixed step, for a forecast, and where the series is coarser than its resolution: almost none of its steps is as short as the resolution's (a maximum of the last 12 hours in an hourly dataset has a value every 12 hours: no gap; a series that misses half its hours is not coarser, its gaps count) |
| `series[].gaps` | the values the series lacks between its `first_timestamp` and its `last_timestamp`, whatever the window says: the holes inside it. Null for a forecast, for a resolution with no fixed step, where the series is coarser than its resolution, and for a series with no value (its `expected` is then the window, all of it missing) |
| `series[].matched` | the rows the options chose from that station and parameter, before `max_rows` |
| `series[].returned` | the rows of the answer from that station and parameter: `matched`, or fewer where `max_rows` cut the answer or, for an MCP tool, its size budget did (`answer-truncated`) |
| `totals` | the same summed over all series (`series` is their number); `expected` and `gaps` are null when one series has none. `matched` and `returned` are the rows of the answer as its frame counts them (in the wide shape a row counts once, not once for each parameter). `stations_read` is how many stations the walk read, those with no value in the window included, and `stations_with_values` how many of them have a value searched: a station whose values are all missing is read and has none (with the nulls kept its series is listed, with 0 searched) |
| `series_omitted` | how many series `totals` counts that `series` does not list: the first 100 are listed |

</details>

<details>
<summary>How many values a search expects</summary>

What `expected` says, by case, with a window of the request:

| Case | `expected` |
| --- | --- |
| the window begins before the data (`1880/2026`, a station that starts in 1936) | counted from the window's start: the years before the station are missing from what was asked for, and `first_timestamp` says where the data begins |
| the window is a year that is not over (`2026`) | up to yesterday, not to 31 December: the future is not missing |
| the station ended before the window does (`2000/2010`, a station that stops in 2005) | counted to the window's end: the years after the station's last value are missing, and `last_timestamp` says when it stopped |
| a window of the future (a forecast's) | no past to miss: the span of the values |
| no window | from `first_timestamp` to `last_timestamp`: only `gaps` can be missing |

So a window that is wider than the data reads as incomplete on purpose: ask for the window you mean. A provider that
requires a window (GHCN) refuses a request without one; to search the whole record give one that spans it, such as
`timestamp=1883/2026`: an end year in the future is fine.

The warnings of the block stay and say the rest: a file that was skipped (`file-skipped`), a source that fell back to
another (`source-fallback`), values that a hard check nulled (`rejected-by-plausibility`), for an answer that `max_rows` cut `rows-capped`,
for an extreme that is a flagged reading `extreme-flagged`,
and, for a tool's answer, one that was cut to its budget (`answer-truncated`). A station that is read and has no values in the window is not a series. `matched` counts
the rows chosen before `max_rows`; a tool's answer that is cut to its budget keeps the first rows of it and says how many of how many matched.

</details>

## A year of 1-minute rain

A year has 525,600 minutes, more than the 500,000 rows of one JSON answer on the hosted server. Most minutes are dry,
so ask for the wet ones, or take every minute as CSV.

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=1_minute/precipitation/precipitation_amount" \
  -d "stations=01975" \
  -d "timestamp=2023-01-01/2023-12-31T23:59" \
  -d "filter=value>0"
```

**Python**

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "1_minute/precipitation/precipitation_amount",
    ],
    start="2023-01-01",
    end="2023-12-31T23:59",
)
result = request.filter_by_station_id("01975").values().all(filter="value>0")
print(result.df)
print(result.search.series.select("searched", "expected", "gaps"))
```

<!-- /tabs -->

Every minute of the year, dry ones included, comes as CSV:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=1_minute/precipitation/precipitation_amount" \
  -d "stations=01975" \
  -d "timestamp=2023-01-01/2023-12-31T23:59" \
  -d "format=csv" \
  -o rain-2023.csv
```

A minute that is not among the wet ones is dry or missing. `metadata.search.totals` tells which:

| The totals | What it means |
| --- | --- |
| `searched` equals `expected`, and is not 0 | every minute that is not in the answer was dry |
| `searched` is lower | `expected` minus `searched` minutes have no value; the answer does not say which |
| both are 0 | the station has no value in this time span, so nothing is known |

`gaps` counts the missing minutes between the first and the last value. A CSV does not carry this report; a Parquet file
has it in its [key-value metadata](values.md#parquet).

<details>
<summary>What was measured, and how to find the missing minutes</summary>

Two real months at Hamburg-Fuhlsbüttel (June and July 2025), repeated six times and cut to a year of 525,600 minutes:

| Request | Rows | Size | gzipped |
| --- | --- | --- | --- |
| `filter=value>0`, JSON | 23,197 | 4.7 MB | 108 KB |
| `format=csv` | 525,600 | 46.8 MB | 1.5 MB |

To see which minutes are missing, ask without the `filter`, for example as CSV, and look for the timestamps that are
not there.

</details>

## The grammar

A condition is a column, an operator (`=`, `!=`, `<`, `<=`, `>`, `>=`) and a number. All conditions must hold: there
is no `or` between them, but a list such as `12|1|2` takes any of its numbers.

| Write | It means |
| --- | --- |
| `value<=-20` | -20 or less |
| `month=12\|1\|2` | December, January or February |
| `value>=-20,value<=-10` | from -20 to -10 |
| `month,-value` | by month, the highest first in each (`sort`) |
| `station_id,year` | each year of each station (`by`) |

A text that cannot be read is a 422 that says where it goes wrong and what to write instead.

<details>
<summary>Every rule</summary>

```text
filter = condition { "," condition }
condition = column operator number | column ("=" | "!=") number { "|" number }
column = a column of the option | the name of a requested parameter (letters, digits, underscore)
operator = "=" | "!=" | "<" | "<=" | ">" | ">="
sort = [ "-" ] column { "," [ "-" ] column }
by = "none" | column { "," column }
first = a whole number from 1 to 10000
max_rows = a whole number from 1 to 10000
```

- **Columns.** `filter`: `value`, `year`, `month`, `day`, `hour`, or the [name of a requested parameter](#parameters-as-columns). `sort`: those, `timestamp` and `station_id`. `by`: `station_id`, `year`, `month`, `day`, `hour`, or `none` (not `timestamp`: a group of one instant is a row; no name). A word that is none of them is refused with the allowed ones listed, so that columns can be added later.
- **Numbers.** `-20`, `0.5`, `1e3`, `2e-3`; no plus sign (a `+` in a URL is a space), no `nan`, `inf`, unit or thousands separator. A calendar column takes a whole number in its range: `month` 1 to 12, `day` 1 to 31, `hour` 0 to 23, `year` 1 to 9999; one outside is refused (`month=0`), not an empty answer.
- **Lists.** `month=12|1|2` is true for any of them; `month!=12|1` for none of them. Only with `=` and `!=`; a range is two conditions: `value>=-20,value<=-10`.
- **Spaces and case.** Spaces and tabs between tokens are ignored; column names and the `e` of an exponent are read in either case. The text is plain ASCII.
- **Quoting.** None is needed, and none is read: `<`, `>` and `|` are plain characters of the text. A URL may write them as `%3C`, `%3E` and `%7C`; `+` must not stand for a sign. On a shell quote the text: `--filter='value<=-20'`.
- **The same column twice.** Allowed: `value>=-20,value<=-10` is a range. Conditions that cannot all be true (`month=12,month=1`) give an empty answer, not an error.
- **Caps.** The `filter` text 400 characters, 8 conditions, 32 numbers in a list, 24 characters in a number; `sort` and `by` 100 characters; `first` and `max_rows` 10,000. Each option is given once: a second `filter`, `sort` or `by` in a query is a 422 (join conditions with a comma), and on the command line a usage error.

</details>

<details>
<summary>How the text is read, and what an error says</summary>

The text of each option is read by a small parser of its own and by nothing else: no regular expression, no `eval`, no
SQL, no function, no nesting, no `or`, and a parameter's name only as a column, looked up among the parameters of the
request and nowhere else. What is not in the rules above is not read, and a text
that is not in it is refused. The reading is linear in the length of the text, and every text is bounded.

An error names the option, the position of the character where the text goes wrong, what is found there and what is
allowed, and says what to write instead. It is a 422 located at the option (the `loc` of the error is the option), a
tool error of the MCP tool, a usage error on the command line and a `RowSelectionError` (a `RequestError`) in Python. A
word that can be a parameter's name passes that reading, and is refused once the request is known, as the same 422 located at the option ([Parameters as columns](#parameters-as-columns)):

```json
{"type": "urn:wetterdienst:problem:invalid-parameters", "title": "Unprocessable Content", "status": 422,
 "detail": "filter: Invalid `filter` at position 8: no number; found 'n', expected a number such as -20, 0.5 or 1e3. Not numbers: nan, inf, names and units. Write the number alone, in the unit of the values.",
 "instance": "urn:wetterdienst:request:4c334dd0c2c447cfbcdd1ccb366c2b16", "request_id": "4c334dd0c2c447cfbcdd1ccb366c2b16",
 "errors": [{"type": "row_selection", "loc": ["query", "filter"], "input": "value<=nan",
             "msg": "Invalid `filter` at position 8: no number; found 'n', expected a number such as -20, 0.5 or 1e3. Not numbers: nan, inf, names and units. Write the number alone, in the unit of the values."}]}
```

`top` is not an option: it is the northern edge of a bounding box. `limit` and `offset` are not
options either: the 422 (a tool error, a usage error) says that the most rows of an answer are `max_rows`, and that there
is no paging.

</details>

## Limits and streaming

A request with `first` or a `filter` may read a long record, up to the limit of a stream, whatever its format. The rows
it chooses are held until they are sent, so they are held to the limit of one body; a `filter` alone that is streamed
(`ndjson`, `csv`) is the exception. The hosted server answers up to 500,000 rows as one body and reads up to
10,000,000 as a stream, has 60 seconds for a request, and reads up to 100 stations. [All limits](limits.md).

<details>
<summary>What is held, what is refused and what a stream reports</summary>

A request with `first` or a `filter` may read up to the limit of a stream (`stream_rows`, 10,000,000 rows estimated; the
larger of `stream_rows` and `rows` where an answer is one body, 0 for either being no limit), whatever its format, so
that a long record can be searched; the estimate counts rows of the frame, a wide row once. The series is read station
by station and only the rows chosen are kept: the readings that do not match a `filter` are let go as each station is
read. The rows it chooses are held until they are sent, so they are held to the limit of one body (`rows`, 500,000) in
every format (a `filter` alone that is streamed, below, is the exception), and the refusal of a walk that holds more
says "N rows so far", where it stopped and not at the start:

- a choice whose groups stay in a station (the default) is the answer as it is read, and the walk is refused the moment
  it holds more, "N rows so far";
- with `max_rows` and `sort`, every station keeps up to `max_rows` rows and the held rows are cut to the first
  `max_rows` of the answer's order whenever they are twice that, so many stations are no refusal;
- groups that span stations (`by=year`, `by=none`) are chosen again over the rows held when these double what the last
  time left (not before a million cells, or the limit where that is lower), and refused, "N rows so far", if what
  remains is above the limit. A tie over many stations (every dry day is 0.0 mm) is such a group: add `timestamp` to
  `sort` to tell the rows apart, or a calendar column to `by`. A later station can still take rows out of such a group,
  so the refusal is of an answer that would be very large, not a proof that it is;
- the rows are checked once more when the answer is whole, as an answer to be sent.

A `filter` alone, or with a `sort`, is a choice that stays in a station, so the first case holds:
`filter=value>=35&sort=-value` over the 682,507 hourly readings of Hamburg-Fuhlsbüttel reads them all and holds the 30
that match. The refusal of a filter that matches more than `rows` says to tighten it, to add `sort` and `first` (the
first rows of each station), to cut the answer with `max_rows` (a smaller one where it is above `rows`), which keeps
what is held to the rows of the answer (a filter that matches everything is then answered with its first rows, and
`metadata.search` still counts all that matched), to ask for a shorter window, and, over REST for a `filter` alone, to
stream it. A filter that matches everything is refused at the station that makes the rows more than `rows`, the walk
stopped there: it holds `rows` rows and the station in hand, where the plain request holds what it reads (at most
`rows`, by its estimate).

A request with `sort` and neither `first` nor `filter` holds every row it reads, and nothing it holds can be let go, so
it is held to `rows` for what it reads, as it was, and a stream does not help it (the refusal says: add `first` or a
`filter`, or drop `sort`). A request with a `filter` alone that is streamed (`format=ndjson`, `format=csv`) is the other
exception: it sends the rows as they are read and holds none, so it may match as many rows as `stream_rows` allows; add
a `sort` and it is held to `rows` like the body of `json`. `max_rows` alone does not raise what may be read: the request
is read as it was. The number of stations and the timeout hold as they do for every request: a request the timeout ends
before it has read a station is a 504, and one that has is usually [answered in part](limits.md#an-answer-in-part) with the best
of the stations read (not where a station outlasts the timeout); its walk stops at the station in hand, the rows it held are freed and its place of the cap is free again
(the rows chosen are not made for nobody). The estimate of rows, and the stations, are those of the request without
options.

`max_rows` stops what a stream sends at the cap and goes on counting: the stations after it are read, and the `end` line
has the counts, the `rows-capped` warning and the whole `search`; a CSV has no place for the warning, and its headers
say what is known before the first row, as for any warning raised later. A `filter` alone is applied to each station as it is read, so `format=ndjson` and `format=csv` stream as before; the
first line of the ndjson has no `search` (the search is not done), and its last line, `end`, has: `{"end": {"counts":
{...}, "warnings": [...], "search": {...}}}`. A CSV carries `X-Wetterdienst-Values-Searched`, `-Values-Expected` and
`-Rows-Matched` in its headers when the rows are chosen before it starts. A `sort` or a `first` needs all the rows to
begin the answer (the order is the whole's, and a group may span stations), so the server reads them all, chooses the
rows and then sends them in the format asked, with the whole `search` in the first ndjson line and in the headers of
a CSV; no chunk goes out before the last station is read, so the timeout holds for the whole read.

</details>

## What can go wrong

An error is a JSON [problem](errors.md): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a condition on `value` over parameters of two units, or `value` (in `filter` or `sort`) with `shape=wide` or beside a parameter's name |
| 400 | `limit-exceeded` | more rows are chosen, or read, than the server holds |
| 422 | `invalid-parameters` | an option whose text is not read, a name that is no parameter of the request, `first` without `sort`, `by` without `first` |

The other errors are those of [Get values](values.md#what-can-go-wrong).

## What is not evaluated

The options are no query language. For counts, sums, means and percentiles use [statistics](statistics.md).

- No `or` and no nesting.
- No function, arithmetic or regular expression.
- No comparison of two columns.
- No aggregation and no chain of steps: the one order is `filter`, then `sort`, then `first`.

<details>
<summary>Reserved names, and what the server keeps</summary>

`window`, `year_start`, `timezone`, `aggregate`, `having`, `per`, `max_missing`, `max_missing_run`, `missing_run`,
`earliest`, `latest`, `complete` and `rank` are reserved names: no option or
column will be given them for another meaning. Nothing is kept on the server between requests.

</details>
