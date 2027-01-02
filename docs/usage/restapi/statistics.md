# Get statistics

Count, average, add up or take the extremes of each station's values per year, month, day or hour: frost days a year,
the coldest winter, the wettest months.

`GET /api/v1/statistics`, and `/api/statistics` is [the same route](versioning.md).

It finds [the longest run](#longest-runs) of days that meet a condition (a dry spell) and reads the values through a
[moving window](#moving-windows) (the wettest three days), and gives [medians and percentiles](#medians-and-percentiles).
Its days and hours are those of UTC or of [a time zone](#local-time). It
[compares with a reference period](#compared-with-a-reference-period): was July warmer than normal?
For single readings and records, ask [Get values](values.md) and [choose the rows](choose-the-rows.md).

<!-- example -->

## Example

How many days of frost a year did Potsdam (station `03987`) have from 1961 to 1990?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1961/1990" \
  -d "filter=value<0" \
  -d "aggregate=count" \
  -d "by=year"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_min_2m",
    ],
    start="1961",
    end="1990",
)
values = request.filter_by_station_id("03987").values()
result = values.statistics(
    "count",
    by="year",
    filter="value<0",
)
print(result.df)
```

See [Python](../python-api/read.md#statistics).

**Command line**

```bash
wetterdienst statistics \
  --provider=dwd \
  --network=observation \
  --parameters=daily/kl/temperature_air_min_2m \
  --stations=03987 \
  --timestamp=1961/1990 \
  --filter="value<0" \
  --aggregate=count \
  --by=year
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `statistics`, which answers [compact text](../compact.md#statistics) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/kl/temperature_air_min_2m",
  "stations": "03987",
  "timestamp": "1961/1990",
  "filter": "value<0",
  "aggregate": "count",
  "by": "year"
}
```

<!-- /tabs -->

The answer to the REST call, shortened to the first of its 30 years. The mean over the complete years, under
`over_groups`, is 89.4 frost days:

```json
{
  "metadata": {"warnings": []},
  "series": [
    {
      "station_id": "03987",
      "name": "Potsdam",
      "parameter": "temperature_air_min_2m",
      "searched": 10957,
      "expected": 10957,
      "over_groups": {
        "count": {"usable": 30, "min": 52.0, "max": 123.0, "mean": 89.4}
      },
      "groups": [
        {
          "year": 1961,
          "count": 70,
          "searched": 365,
          "expected": 365,
          "complete": true
        }
      ]
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs `provider`, `network`, `parameters`, `aggregate` and one way to [choose the stations](#choose-the-stations).
Separate the entries of a list with commas.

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
<summary>Data releases</summary>

<!-- parameters -->

- **`periods`** · list · optional

  The releases to read: `historical`, `recent`, `now`, `future`. Left out, they follow from `timestamp`, or are all
  there are. A release the dataset does not have is skipped with a warning, and if it has none of them the request is
  refused. Example: `periods=recent`

<!-- /parameters -->

</details>

### Choose the stations

Use exactly one of these ways: ids, a name, a point, a region, or all.

- A box and the WMO, WIGOS and ICAO lists of [Get values](values.md#choose-the-stations) are not taken.
- Each parameter of each station is a series of its own, never merged with another.

<details>
<summary>How the stations are read</summary>

`statistics` is the next step after `stations`, as `values` is: each station is read as `values` reads it and reduced to its
groups before the next, so what is held is the groups, never the readings of a hundred stations. The shape is always
long and the units are those of `values`.

</details>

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

- **`region`** · list · optional

  A state or province, named as the provider lists it, in any case. A region the network does not have is refused.
  Example: `region=Hamburg`

- **`all`** · true or false · default `false`

  Every station of the requested datasets. Mind the [station limit](#limits). Example: `all=true`

<!-- /parameters -->

### When

<!-- parameters -->

- **`timestamp`** · text · optional

  A date or a range, in [ISO 8601](values.md#time-windows). A date covers everything it names. Left out, everything
  the stations have. Some datasets cannot be read without one. Example: `timestamp=1961/1990`

- **`timezone`** · text · optional

  The time zone whose calendar `year`, `month`, `day` and `hour` are read in ([Local time](#local-time)), by name.
  Only for values finer than daily; left out, UTC. Example: `timezone=Europe/Berlin`

<!-- /parameters -->

### What to compute

<!-- parameters -->

- **`aggregate`** · text · required

  One to five of `count`, `mean`, `sum`, `min`, `max`, `earliest`, `latest`, `longest_run`, `median` and the
  [percentiles](#medians-and-percentiles) `p1` to `p99`, separated by commas.
  `count` is the values that meet `filter`, [`longest_run`](#longest-runs) the most of them in a row; see
  [which parameter takes which](#which-aggregate-for-which-parameter).
  Example: `aggregate=mean,max`

- **`by`** · text · optional

  The groups besides the series: any of `year`, `month`, `day`, `hour` (UTC, or of
  [`timezone`](#local-time)), each once. Left out, one group per
  series. Example: `by=year,month`

- **`filter`** · text · optional

  [The grammar of `values`](choose-the-rows.md#the-grammar): `year`, `month`, `day`, `hour` say which values are looked
  at, `value` which of them count. Example: `filter=month=12|1|2,value>=25`

- **`window`** · text · optional

  A [moving window](#moving-windows) the values are read through before anything else: `sum:` or `mean:`, a number, and
  `d` (days) or `h` (hours), up to 366 days. Example: `window=sum:3d`

- **`year_start`** · whole number, 1 to 12 · optional

  The month a `year` begins; left out, January. The year is named by the year it ends in: with `12` the winter
  2023/24 is 2024. Needs `year` in `by`. Example: `year_start=12`

- **`reference`** · text · optional

  A [reference period](#compared-with-a-reference-period) of whole years, both ends included, at least ten and over:
  each group gets the `normal` of those years, computed from the station's readings, its `anomaly` and, for a `sum`,
  `percent_of_normal`. One `aggregate` of `mean`, `sum` and `count`, and `year` in `by`. Daily, monthly and annual
  values. Example: `reference=1991/2020`

- **`normals`** · true or false · default `false`

  The normals of `reference` alone, without years: `by=month`, `month,day` or none, and no `timestamp`.
  Example: `normals=true`

- **`trend`** · true or false · default `false`

  The [trend over the years](#trend-over-the-years) of each aggregate: the slope per decade, its range and a test.
  `by=year` or `year,month`. Not with `format=csv`. Example: `trend=true`

<!-- /parameters -->

### Plausibility

The [checks of `values`](values.md), with the same parameters and defaults. What a `hard` check withholds is
missing in its group: it is not counted, and `max_missing` decides what the gap does to the group. A `soft` check
only flags a value, which then counts like any other. A check left out has the server's mode, which
[`/api/v1/settings`](server.md#settings) reports under `values`.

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

### Which groups to keep

<!-- parameters -->

- **`having`** · text · optional

  Keep the groups that meet conditions on the results: the aggregates asked for, `searched`, `expected` and
  `complete` (1 or 0, or `true`, `yes`, `false`, `no`; `complete` alone is `complete=1`). Example: `having=count>=100`

- **`sort`** · text · optional

  The order of the groups: the aggregates asked for, the columns of `by`, `station_id`, `searched`, `expected`,
  `complete`, and with a `reference` `normal`, `anomaly`, `percent_of_normal`; `-` for descending. Example: `sort=-count`

- **`first`** · whole number, 1 to 10000 · optional

  The first so many groups of that order, exactly so many. Needs `sort`. Example: `first=5`

- **`per`** · one of `station`, `none` · default `station`

  What `first` counts over: each series, or with `none` the stations of one parameter together, each group with its
  `rank`. Needs `first`. Example: `per=none`

- **`max_rows`** · whole number, 1 to 10000 · optional

  The most groups of the whole answer, the first of its order, after everything else. Example: `max_rows=20`

- **`max_missing`** · whole number, 0 to 10000 · optional

  How many values a group may lack and still be `complete`, with a `mean`, a `sum` and percentiles. Left out, none;
  a group with no value is never complete. Keep it 0 to rank. Example: `max_missing=40`

- **`max_missing_run`** · whole number, 0 to 10000 · optional

  The most values a group may lack in a row and still be `complete`. Needs `max_missing` above 0, the most in all; each
  group then has `missing_run`. Left out, no limit of its own ([rule 13](#how-complete-a-group-is)).
  Example: `max_missing_run=4`

<!-- /parameters -->

The steps run in one order, and nothing is chained:

1. `window`: each value is read through the [moving window](#moving-windows).
2. `filter`: the time conditions, then the value conditions.
3. The groups of `by` and their aggregates.
4. Completeness (`max_missing`, `max_missing_run`).
5. `having`, then `sort`, then `first` (in each series, or over the stations with `per=none`).
6. `max_rows`.

The statistics over the groups (`over_groups`) are made before step 5, so `first=5` still gives the mean of all the
years.

<details>
<summary>Ties and ranking over the stations</summary>

**Ties.** `first=N` keeps exactly N groups, which a count needs (most years have 0 days of a frost below -15
degrees, and tie): the ties are ordered by the columns of `by` and then by station, and the warning `ties-not-shown` says
how many more tie with the last group shown. In `values` the ties of the last row are kept.

**Ranking over the stations.** With `per=none` the groups of one parameter compete across the stations, and each
group has its `rank` (1 is the best, in front of the columns of `by`; groups that tie have distinct ranks, in the order
of `by` and then of the station, so the rank is a place in the list and not a competition rank). The series are listed in
the order of their best group; a series that kept no group is not listed (with `trend` it is, after the others;
`metadata.search.totals.series` counts all of them), and `max_rows` and
the cut of a tool keep the groups of the first ranks.

</details>

### Shape of the answer

<!-- parameters -->

- **`format`** · one of `json`, `csv`, `ndjson`, `compact` · default `json`

  Data only: there are no charts and no GeoJSON. `csv` and `ndjson` are one body here, not streamed.
  Example: `format=csv`

- **`pretty`** · true or false · default `false`

  Indent the JSON. Example: `pretty=true`

- **`with_sources`** · true or false · default `false`

  List the files the values were read from, with the SHA-256 of each: see
  [the files an answer was read from](values.md#the-files-an-answer-was-read-from). Example: `with_sources=true`

<!-- /parameters -->

## The answer

One object per series (a station and a parameter) in `series`, and `metadata`:

| Part | What it holds |
| --- | --- |
| `series[]` | the station and parameter, its unit, and what was searched: `first_timestamp`, `last_timestamp`, `searched`, `expected`, `gaps` |
| `series[].over_groups` | per aggregate, the number of groups and of complete ones with a value, and the `min`, `max` and `mean` over those |
| `series[].groups` | one entry per group: the columns of `by`, each aggregate (with its date for `min`, `max`, `earliest`, `latest`, `longest_run`), with a `reference` `normal`, `anomaly`, `percent_of_normal` (of a `sum`) and `reference_years`, `searched`, `expected`, `missing_run` (only with `max_missing_run`), `complete` |
| `series[].reference` | with a `reference`: [how complete it is](#compared-with-a-reference-period) |
| `series[].trends` | with `trend`: [the slope per decade](#trend-over-the-years) of each aggregate, and calendar month |
| `metadata` | [source, licence, your request, warnings](answers.md), and `search` with the options as read, the window and the totals |

<details>
<summary>A longer example, and every member</summary>

```json
{"metadata": {"...": "the block of every answer, with search.options, search.window and search.totals",
              "warnings": []},
 "series": [{"station_id": "03987", "name": "Potsdam", "resolution": "daily", "dataset": "climate_summary",
             "parameter": "temperature_air_min_2m", "unit": "degree_celsius", "unit_symbol": "°C",
             "first_timestamp": "1961-01-01T00:00:00.000000+00:00",
             "last_timestamp": "1990-12-31T00:00:00.000000+00:00", "searched": 10957, "expected": 10957,
             "gaps": 0,
             "over_groups": {"count": {"groups": 30, "usable": 30, "min": 52.0, "max": 123.0, "mean": 89.4}},
             "groups": [{"year": 1961, "count": 70, "searched": 365, "expected": 365, "complete": true},
                        {"year": 1962, "count": 100, "searched": 365, "expected": 365, "complete": true}]}]}
```

(`filter=value<0&aggregate=count&by=year&timestamp=1961/1990`: `over_groups.count.mean` is the 89.4 frost days a year of
the normal period, equal to DWD's own `count_days_frost`.) The members of `series` are the report of the series as
[`metadata.search.series`](choose-the-rows.md#what-was-searched) of `values` has it (`first_timestamp`, `last_timestamp`, `searched`,
`expected`, `gaps`), then the statistics over its groups, then its groups, which are in `series[].groups`: the `rank`
(`per=none`), the columns of `by`, each aggregate (with `min_at`, `max_at`, `earliest_at`, `latest_at`, `longest_run_at` for those that
have a date), `searched`, `expected`, `missing_run` (only with `max_missing_run`) and `complete`; with `year_start` a group's `year` is the year its season ends in. A
`sum` of temperatures says `degree_celsius_day` or `degree_celsius_hour` in the series' `units` and `°Cd` or `°Ch` in its
`unit_symbols`, by aggregate. `metadata.search` has the options as read (with their
defaults), the `window` and the `totals`: `stations_read`, `stations_with_values`, `series`, `searched`, `expected`,
`gaps`, and the groups: `groups`, `groups_not_listed`, `groups_incomplete`, `groups_matched` (after `having`) and
`groups_returned`; `stations_read` counts the stations the walk read, those with no value included.

`options` also says what may have been withheld or changed before counting (a `hard` `floor` sets a value to 0): `plausibility` is the mode each check ran with (on a
forecast network all but `floor` and `limits` are `soft`, whatever was set), and `value_limits` the bounds set for the
parameters of a requested dataset, `null` where none is. A bound on a parameter that was not asked for is listed too,
although it may have changed nothing. The compact `search` line has only the checks that ran
otherwise than by default, as `plausibility=range:soft`, and the bounds follow as JSON on a `search_value_limits`
line.

A query parameter other than `parameters`, `periods`, `stations` and `region` is given once: a repeat is a 422.

</details>

<details>
<summary>CSV, NDJSON and compact text</summary>

`format=csv` is one row per group with the identity of its series in front (`station_id`, `resolution`, `dataset`,
`parameter`, the `rank`, the columns of `by`, the aggregates and their dates, `searched`, `expected`, `missing_run` where asked, `complete`), and
the block in the headers; `format=ndjson` is the block, a line for each group, and an `end` line with the counts, the
warnings and the series without their groups. Both are one body and are not streamed. `format=compact` is
[a text](../compact.md#statistics) with the header of `values`, the options as read (`search`) and the totals
(`search_totals`) in it, a table of the groups of each parameter with the station in a column and the unit of each
aggregate in its column line (`groups <resolution>/<dataset>/<parameter>`), and the `series` and the `over_groups` as
tables: about half the characters of the JSON, with every warning of it a line of the header; one body, and the MCP
tool answers it where a call gives no `format`.

</details>

<details>
<summary>Warnings</summary>

| Warning | Meaning |
| --- | --- |
| `incomplete-groups` | how many groups have fewer values than expected, by station, whatever is asked, and how many of them are in the answer: `complete` is false, and the `mean`, `sum` and percentiles that were asked for have no value (null in JSON, an empty cell in the compact text); the text names the `max_missing` that gives them one, the most an incomplete group with values lacks ("pass `max_missing=9` to have it over the values there are"), and with `max_missing_run` it names no number but both limits; a group that lacks more than 10,000 values keeps none whatever `max_missing` is, which the text says, with a narrower `by` or a shorter window as the way out; where `aggregate` has none of these it names neither them nor any of this; of `count`, `min`, `max`, `earliest`, `latest` and `longest_run` (those of the values there are) it names only those asked for; a group with no value at all has none of the aggregates asked for whatever `max_missing` is, which the text says where one is counted (where every counted group has no value it says only that, in place of the clause on them and of what is "of the values there are") |
| `no-values-in-groups` | how many groups lie before the first or after the last value and are not listed |
| `gaps-allowed` | how many groups of the answer lack values and are `complete` only because `max_missing` (and `max_missing_run`, where given) allows it, the most one lacks and what all lack; a group with no value at all is never one (it is incomplete, and `incomplete-groups` counts it); not told where there is none |
| `completeness-unknown` | for how many series how many values a group should have is not known |
| `ties-not-shown` | how many more groups tie with the last one `first` shows |
| `rows-capped` | `max_rows` cut the answer: how many of how many groups are returned |
| `source-flags-unknown` | the check `source` is `hard` on a dataset or a parameter for which no verdict of the source is read, so it leaves out nothing there |
| `extreme-flagged` | the `min` or `max` of a group of the answer is a reading whose `quality_flags` mark it incomplete, suspect or estimated: the station, the group, the date, the value and the flag of the first three, and how many more; told whether or not the group is `complete`, and not where the aggregates have no `min` or `max`. With `window`, a reading of the extreme's window is flagged, and is named |
| `trend-not-homogenised`, `trend-unavailable`, `trend-autocorrelated`, `trend-zero-slope` | what a [trend](#trend-over-the-years) leaves open |
| `answer-truncated` | a tool's answer was cut to the budget (below) |

</details>

<details>
<summary>The MCP tool</summary>

**The MCP tool** is `statistics`. Its answer is cut to 40,000 characters as `values` is, by dropping groups from the
end in the answer's order (by rank with `per=none`), and says so: "the first 279 of 1,607 groups are returned, in the
answer's order; `metadata.search.totals` covers all of them, and the `over_groups` of a series listed all of its own. Narrow with `having`, `first` or `filter`."
(in the compact text the note says "the `search_totals` line" for `metadata.search.totals`, and is the warning
`answer-truncated` of its header)
A tool lists at most 20 series that have a group (with [`trend`](#trend-over-the-years) fewer, with or without
groups), and says so in its own note, which is no cut to the budget: the first 20
in the order the stations were read, or with `per=none` those with the best groups over all parameters. The totals count
all, with `groups_returned` the groups shown, and the warning `incomplete-groups` says how many of its groups are in the
answer. REST, the command line and Python are never cut.

</details>

**What a group is:** one series and one value of each column of `by`.

| `by` | One group for |
| --- | --- |
| `year` | each year |
| `year,month` | each month of each year |
| `month` | every January together, and so on: the climate normal |
| `hour` | each hour of the day, over all days |
| left out | the whole window of a series |

<details>
<summary>Which periods are groups</summary>

The groups are those of the window (without a `timestamp`, from the first value to the last): a period that has no step
inside it, the months of a year that the window leaves out, is no group. A group that lies wholly before the first or
after the last value of a series is no row, but is counted (`groups_not_listed`); a hole inside the record is a row.

</details>

## How complete a group is

Every group says how many values it has (`searched`) and how many it should have (`expected`). A group that lacks more
than `max_missing` values, or more than `max_missing_run` in a row, or has none, is incomplete: it has no `mean`, `sum`
or percentile, and `complete` is false. A year is taken whole, so the running year and a year that the window cuts are incomplete.

<details>
<summary>The thirteen rules</summary>

The aggregates follow these thirteen rules, each held by a test that works the case out by hand (`tests/model/test_group_statistics_rules.py`, and
`test_group_statistics_missing_run.py` for rule 13):

1. **Present and missing.** A value is present if it is not null in what `values` returns (after the plausibility checks
   and the conversion of units). A null the source wrote and a reading a check made null are missing, as is a step with
   no row.
2. **Cells.** The cells of a group are the steps of its series' resolution (days for daily, hours for hourly, calendar
   months and years for monthly and annual values) that lie in its period and pass the time conditions of `filter`.
   `expected` is the number of cells, counted by the calendar (a leap day, the length of a month). Steps finer than an
   hour count by the hour: a day of 10-minute values has 144 cells. The steps are those of the clock (a 10-minute
   value is dated 00:10, 00:20), so a window from 00:05 begins at 00:10.
   Hourly, 6-hourly, daily and finer values stamped off their step (hourly at 00:53, daily at 06:00 UTC) are in a window
   by their stamp: a step counts where its value, at the place in the step the series' values sit at, lies in the
   window. Hourly at :53, a window from 00:05 to 03:06 holds 3 values (00:53 to 02:53), one from 00:30 to 05:53 holds
   6. Where that place varies (hourly at :53 and :56), a step without a value that the window holds for one place and
   not for another makes `expected` of its group null; the group is incomplete all the same where it lacks more than
   `max_missing` of the steps it surely holds. Without a value in the window, and with a `timezone`, the steps
   are counted as they begin, and a first value counts the step it is in, also one that begins before the window.
3. **The period of a group.** With `year` in `by`, the calendar year (or the season of `year_start`), **whole**: not cut
   by the window, nor by the start of the record, nor by today. A station that began in March has an incomplete first
   year, a year that is not over is incomplete until it is, and so is the first or the last year or season a `timestamp`
   cuts (`timestamp=1941/1969` with `year_start=12` makes the winter 1970 31 of 90 days: incomplete, and no coldest
   winter). Without `year`, from the start of the window (without one, the
   first value) to its end (without one, the last value), and not past the last complete step (yesterday, the previous
   hour): the future is not missing. A period that has not begun is no group (December of the running year). This is
   not the `expected` of `values`, which stops at yesterday for any window: that is why the running year is incomplete
   here.
4. **Searched.** `searched` is the number of present values among the cells (after the time conditions, before the value
   conditions). More values than cells (a source finer than its resolution) makes `expected` null for that group.
5. **Incomplete.** A group with no present value (`searched` 0) is always incomplete, whatever `max_missing` is: nothing
   was looked at, so it is not "complete but for what `max_missing` allows". Any other group is incomplete if
   `expected - searched` is more than `max_missing` (default 0), or if the longest run of missing values is more than
   `max_missing_run` (rule 13; no limit by default). Where `expected` is null (a forecast, a resolution with
   no fixed step, a series whose step is coarser than its resolution, or
   the case of readings between the steps under [Local time](#local-time), a step the window may or may not hold
   (rule 2)) completeness is not known (but for a group that surely lacks more than `max_missing`, rule 2): the group counts as
   complete and `completeness-unknown` says so once per series. Such a group is made of values, so it is never one with
   none. One group has a null `expected` and none: with `window`, the group a reading is stamped in, where none of its
   steps is counted (the reading lies between two steps, and its step in another group of the zone, or
   before the window). It has `searched`
   0 and is incomplete.
6. **What an incomplete group gets.** Its `mean`, `sum`, `median` and percentiles are null. Its `count`, `min`, `max`, `earliest`, `latest` and
   `longest_run` are those of the values there are (a count and a run are lower bounds, an extreme can have been missed; a group with no value
   has none, rule 7), with `searched` and
   `expected` beside them, `complete` false, and always the warning `incomplete-groups`, whatever is asked. An
   incomplete group may compete in `sort` and `first` (`having=complete` keeps the complete ones, so it drops a group
   with no value).
7. **No value, and no match.** A group with no present value has `searched` 0 and every aggregate null, `count` too:
   nothing was looked at, it is not 0 frost days. A group with values and none that meets the value conditions has a
   `count` and a `longest_run` of 0 and a `sum` of 0 (a sum of nothing: the Hellmann number of a winter without frost is
   0), and a null `longest_run_at`, `mean`, percentiles, `min`, `max`, `earliest` and `latest`. So the tropical nights of 1961 to 1990 average 0.2333 a year over 30
   years, not 1.1667 over the 6 years that had one.
8. **Which groups are rows.** Every group of the window is a group. Those with no present value that lie wholly before
   the series' first value or after its last are not rows (counted in `groups` and `groups_not_listed`, with the warning
   `no-values-in-groups`); a group inside the record with no value is a row.
9. **The statistics over the groups.** `over_groups.<aggregate>` has `groups` (all of the series, rows or not),
   `usable` (the complete groups with a value) and the `min`, `max` and `mean` over the usable ones: the mean of the
   yearly frost days is over complete years, and a running year's lower bound does not move it.
10. **`max_missing`.** `max_missing=40` accepts a year with 328 of 365 days as complete: it then has its `mean`,
    `sum` and percentiles, with `searched` and `expected` shown beside it. It counts for every aggregate, since it decides `complete`.
    **Keep it 0 to rank**; raise it only for a gap you accept. A group that `max_missing` lets in with values lacking,
    or a year that is not over, is `complete: true` (the flag says that no more than `max_missing` values lack, not
    that none does) and competes in `sort` and `first` with its `mean` of the values there are; the warning
    `gaps-allowed` counts such groups of the answer and what they lack, and is not told where none is in it. A model
    that sets `max_missing=400` out of habit ranks half-years with whole ones: read `searched` and `expected`. A group
    with no value is not among them: it is incomplete whatever `max_missing` is (rule 5), so `max_missing=400` does not
    make a year without a reading complete. For `count`,
    `min`, `max`, `earliest`, `latest` and `longest_run`, `max_missing` changes only `complete`: to rank only groups that
    have every value use `having=complete` with `max_missing` 0.
11. **`year_start` and `year`.** `year` means the year a season ends in, in `by`, `filter` and `sort`: with
    `year_start=12` the winter 2023/24 is 2024 and `filter=year=2024` selects December 2023 to November 2024. A season
    the record or the window covers only in part is incomplete by rule 3.
12. **Sub-daily data and forecasts.** The calendar parts are UTC, as in `filter` of `values`: 24 cells a day for hourly
    data, 144 for 10-minute data, and no daylight saving. With [`timezone`](#local-time) they are that zone's. A forecast has no `expected` (rule 5).
13. **`max_missing_run`.** The longest run is the most cells without a present value that follow one another in the
    group. It needs `max_missing` above 0 (with 0 a group may lack nothing) and is a second limit: a group over either
    is incomplete. Each group then has `missing_run`, its longest run (null where `expected` is null), which `having` and `sort` do not take.
    - A run never reaches into another group: one from 29 January to 3 February counts 3 days in January and 3 in
      February with `by=year,month`, and 6 with `by=year`.
    - Cells before the first and after the last value that the group expects count: a window or a `year` that starts
      before the record, and the days to come of a running period.
    - A cell that a time condition of `filter` leaves out neither counts nor ends a run: with `filter=hour=12`, three
      noons without a value are a run of 3. A value condition leaves nothing out: a value that does not match is
      present.
    - Where a whole calendar month lies between two cells of a group, the run ends: the Januaries of `by=month`, or
      February and December of `filter=month=12|1|2` with a calendar `year`. Cells of neighbouring months follow one
      another, however many days apart: with `filter=day=15`, 15 January and 15 February do.
    - Sub-daily runs are counted in steps of the data: 5 in a row of hourly values are 5 hours, of 10-minute values
      50 minutes.

</details>

### The WMO's rule for a month

A monthly mean or count is not valid if 11 or more days are missing, or 5 or more in a row: allow 10 in all and 4 in a
row. The frost days of each month in Potsdam:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1991/2020" \
  -d "filter=value<0" \
  -d "aggregate=count" \
  -d "by=year,month" \
  -d "max_missing=10" \
  -d "max_missing_run=4"
```

`count` is of the values there are: read it where `complete` is true (or keep those groups with `having=complete`);
`searched`, `expected` and `missing_run` say why a month is not. The limits decide `complete`, and so whether a `mean`,
a `sum` and percentiles are given. A total of precipitation needs every day: leave both options out.

- A complete month with gaps still has the count of the days there are, which can be too low: 21 frost days of 21
  observed in January read as 21, not 31. The WMO turns such a count into a share of the days observed and states the
  number of days to expect from it: `count / searched * expected`.
- The WMO also treats a value that quality control finds suspect as missing. By default `statistics` counts the values
  flagged `suspect:` in `quality_flags`; only those a check withholds are missing.
  - To withhold what the checks find, pass [`plausibility=hard`](#plausibility) (`--plausibility=hard` on the command
    line, `Options(plausibility="hard")` in Python).
  - `plausibility_source=hard` withholds only what the source itself flags (not in the MCP tool, which takes
    `plausibility` alone).
  - Even then a `floor` value is set to 0 rather than withheld, and the lower "suspect" level some sources have
    (GHCNh, CHMI, MADIS) stays flagged and counts.
  - Where no verdict of the source is read at all, as for DWD observations, the warning `source-flags-unknown` says so.
- The days to come of a running month are missing days, so it turns complete once at most four are left (with no other
  gap). The same holds for a month that the window or the start of the record cuts by up to four days. Leave the running
  month out, or compare `searched` with `expected`.

## Compared with a reference period

Was July 2024 wetter, and warmer, than normal at Dresden (station `01048`)?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=01048" \
  -d "timestamp=2024-07" \
  -d "aggregate=sum" \
  -d "by=year,month" \
  -d "reference=1991/2020"
```

The group says 63.8 mm, 84.5 mm normal, an `anomaly` of -20.7 mm and 75 % of normal:

```json
{"year": 2024, "month": 7, "sum": 63.8, "normal": 84.516667, "anomaly": -20.716667,
 "percent_of_normal": 75.488069, "reference_years": 30, "searched": 31, "expected": 31, "complete": true}
```

The mean temperature of the same month was 20.59 °C, 1.19 °C above its normal of 19.40 °C.

- `normal` is the normal of the group: of that month, of that year, of that calendar day.
- `anomaly` is the value less the `normal`, in the unit of the value. It is a difference: in °F a normal of 50 and an
  anomaly of 1.8 are 1 K above 10 °C.
- `percent_of_normal` is of a `sum` only, and null where the normal is 0 or below and for a temperature, whose
  share depends on the zero of its scale.
- `anomaly` and `percent_of_normal` are null where the group is not `complete`, such as the running month; the
  `normal` is still given. `max_missing` is about the group, not about the reference years: a running year that it
  makes complete is compared with the normal of a whole year.
- `reference_years` is the number of years behind the normal; of a year, the fewest behind any of its months.
  `series[].reference` says how complete the reference is: `years_expected`, `years_needed`, `years_used_min`,
  `years_used_max` and `complete`.

The reference years are read whatever `timestamp` and `periods` say. `filter` on `month`, `day` and `value` applies to
them as to the groups; `year` only chooses the groups that are shown. With `year_start=12` the years of `reference`
are named as the groups are: the winters 1991/2020 begin in December 1990.

`normals=true` gives the normals alone, for a climate chart (`by=month`, `month,day` or none):

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m,daily/climate_summary/precipitation_amount" \
  -d "stations=01048" \
  -d "aggregate=mean" \
  -d "by=month" \
  -d "reference=1991/2020" \
  -d "normals=true"
```

<details>
<summary>How a normal is made</summary>

As in WMO-No. 1203, *WMO Guidelines on the Calculation of Climate Normals* (2017), page numbers of which are given:

1. One value for each calendar month and reference year: the `mean`, `sum` or `count` of the month. A month counts
   for a `mean` or a `count` if it lacks at most 10 days, and at most 4 in a row (page 7, 8); for a `sum` only if it
   lacks none (page 7). These limits are fixed and do not follow `max_missing`.
2. The normal of a month is the average over the years that count, and there is none where fewer than 80 % of the
   reference years count (page 8): 24 of 30. No normal, no `anomaly`, and the warning `reference-incomplete`.
3. A `count` is averaged as the share of the days observed and turned back into days, February having 28.25
   (pages 5 and 6).
4. A year or a season is made from the normals of its months (page 6): their sum for a `sum` and a `count`, their
   average for a `mean`, and none where a month has none.
5. A calendar day (`by` with `day`) is the average of that day over the reference years, unsmoothed; 29 February needs
   80 % of the leap years, also where a `filter` on `day` leaves February that day alone.
6. Where a group holds parts of months only (`by` with `day`, or a `filter` on `day`), rule 1 does not apply:
   `max_missing` and `max_missing_run` do. A group of several months (a year of the first ten days of each month)
   shares `max_missing` among them, rounded down: with `max_missing=30` and twelve months, a reference month may lack 2.

A reference month is counted by one reading for each day, the first where the source has more. Values a `hard` check
withholds in the reference years are missing there; `rejected-by-plausibility` counts them only where `timestamp`
holds the reference years.

Two points where wetterdienst differs from the WMO:

- The average of a `mean` over months is weighted by the length of the months, as the year's own `mean` is. The WMO
  takes the plain average of the twelve monthly normals and recommends against weighting for values that are
  exchanged internationally (page 6). For Dresden in 2026 the anomaly of the year is +0.76 °C here and +0.80 °C the
  other way.
- Neither the monthly values nor the monthly normals are rounded before they are averaged (page 11 recommends one
  decimal).

</details>

<details>
<summary>Not a published normal</summary>

The normals are computed by wetterdienst from the station's readings as they are. They are not homogenised and are not
the normals a provider publishes. DWD publishes temperature normals of homogenised series: against them, ours differ
by up to 0.1 °C in a month and by about 0.1 °C in a year at Dresden and Hamburg, while the precipitation normals and
frost days agree. Homogenisation is the likely cause of the difference; it has not been shown to be the only one.
A station's own `..._normal` parameters, such as ECCC's, are the provider's and are separate.

</details>

A normal is refused, with a hint, for `min`, `max`, `earliest`, `latest`, `median`, percentiles, `longest_run`,
`window`, `timezone`, more than one aggregate, hourly and finer values, and forecast networks.

## Trend over the years

`trend=true` adds `series[].trends`: how much a station's yearly numbers change per decade, and how likely chance alone
would do as much. How much warmer did Potsdam's years become from 1961 to 2025?

```text
/api/v1/statistics?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&stations=03987&timestamp=1961/2025&aggregate=mean&by=year&trend=true
```

```json
"trends": [{"aggregate": "mean", "unit": "degree_celsius", "unit_symbol": "°C", "slope_per_decade": 0.418,
            "ci95": [0.328, 0.507], "p_value": 5.3e-11, "n": 65, "first_year": 1961, "last_year": 2025,
            "missing_years": 0, "lag1": 0.23}]
```

- **Which groups.** `by=year` gives one trend for each aggregate, `by=year,month` one for each aggregate and calendar
  month (`month`). For a season, `filter=month=6|7|8` with `by=year`; for a winter, `year_start=12` with
  `filter=month=12|1|2`. `day` and `hour` in `by`, and `normals`, are refused. `earliest` and `latest` are dates and
  have none.
- **Which years.** Those `over_groups` is made of: complete groups with a value, each at its own year, so that a missing
  year keeps its place. A year that is not over is incomplete and left out, unless `max_missing` lets it in
  (`gaps-allowed`). `timestamp` picks the period; `having`, `sort`, `first` and `max_rows` do not change the trend.
  Where it is not known how many values a year should have (`completeness-unknown`), every year that has ended
  counts, one with gaps too; the first and the last do not where they have fewer than 9 in 10 of the usual number of
  values, as a record or a `timestamp` that starts or ends within a year leaves them.
- **How many.** At least 10 years, and at least 80 % of the years from `first_year` to `last_year`. Otherwise
  `slope_per_decade`, `ci95`, `p_value` and `lag1` are null (`trend-unavailable`).
- **`slope_per_decade`** is ten times the median of the slopes between all pairs of years (Theil-Sen), so one odd year
  moves it little. Its unit is that of the aggregate: °C or °F, millimetres for a sum of precipitation, and for a
  `count` the number of values (days, of daily data), which has no `unit`.
- **`ci95`** is its 95 % range, and **`p_value`** that of the two-sided Mann-Kendall test, with the correction for
  equal values and the continuity correction. Helsel et al. (2020), *Statistical Methods in Water Resources*, USGS
  Techniques and Methods 4-A3, pages 218 to 220, 268 and 277; US EPA QA/G-9S (2006), page 108. Neither says
  "significant": read `p_value` and the range. Each trend is tested on its own, so of twelve monthly trends one may
  look certain by chance.
- **`lag1`** is the correlation of one year with the next once the slope is taken off. The test takes the years to be
  independent (USGS, page 332) and **nothing is corrected**. In a simulation of our own (3,000 series of 30 years each
  of noise without a trend, called a trend at `p_value` below 0.05) chance was called a trend in about 5 of 100 series
  where the years were independent, in about 10 where each year was made to follow the one before with a correlation
  of 0.2 and in about 14 with 0.3. The `lag1` of so short a series comes out lower than what was put in, about 0.1
  for 0.2, so a small `lag1` is no all-clear. Where `lag1` is above 1.96 divided by the root of `n`, the warning is
  `trend-autocorrelated`.
- **A slope of 0** is usual for a count that is mostly the same number, often 0 (tropical nights): the years may still
  differ in how often it happens, which the `p_value` can show (`trend-zero-slope`).
- **A station is not the climate.** Stations are moved and re-equipped and their surroundings change, and nothing is
  homogenised here. Every answer with `trend` says so (`trend-not-homogenised`). [`history`](history.md), where the
  network has it, lists the moves and instruments.

`format=csv` has no place for a trend and is refused; `json`, `ndjson` (its `end` line) and `compact` (a table
`trends`) carry it. The server computes at most 1,500 trends for one request (stations × parameters × aggregates, × 12
with `month` in `by`), and refuses more before anything is read: 1,300 trends of 134 years took 2.2 seconds to compute
on a laptop. Python and the command line have no such limit. A tool's answer lists no more series than have 240 trends
together, 120 as JSON, and fewer
where the answer would still be too long.

## Local time

`timezone=Europe/Berlin` reads `year`, `month`, `day` and `hour` by the clock of that zone, in `filter`, `by`, `sort`
and `year_start`. The rain of each local day of June:

```text
/api/v1/statistics?provider=dwd&network=observation&parameters=hourly/precipitation/precipitation_amount&stations=01048&timestamp=2024-06&aggregate=sum&by=month,day&timezone=Europe/Berlin
```

- **The name** is one of the IANA database, such as `Europe/Berlin` or `America/New_York`, or `UTC`, written as it is
  there. An offset such as `+01:00` is not taken. One zone holds for all stations of a request. Its rules are
  those of the server's zone database (the system's, else the `tzdata` package).
- **`timestamp`** without an offset is read in the zone: `2024` is the local year, from 31 December 2023 23:00 UTC in
  Berlin. A bound with an offset keeps its instant. In Python, give `start` and `end` with a time zone.
- **Timestamps of the answer stay UTC**, `min_at` and `longest_run_at` included. Only the group keys are local, so a
  `min_at` of `2024-06-30T23:00` can be in the group of 1 July.
- **A change of the clock** makes a day of 23 or 25 hours, and `expected` counts the hours it had. `hour=2` has no value
  on the day the clock skips it and two on the day it shows it twice.
  Up to 2010 `America/St_Johns` set its clock back at 00:01: a date there begins at the first of the two midnights, so
  the hour of the day before that follows it counts with the later date's `timestamp`.
- **Runs and windows** are of the hours that passed. A window belongs to the local group of its last step.
- **The timestamp decides the group.** An hourly total that is stamped at the end of its hour belongs to the hour it is
  stamped with, so the rain of 23:00 to 00:00 counts for the new day. On the UTC calendar it is the same. Where readings
  are stamped between two steps (18:40) and the stamp falls into another group of the zone than its step, `expected`
  is unknown.
- **Daily, monthly and annual values** are refused: the day such a value covers is the provider's own, often 06 to 06
  UTC, and no zone can move it. A total of hourly values per local day need not equal the provider's daily value.

## Longest runs

`aggregate=longest_run` is the most values in a row that meet the value conditions of `filter`, and `longest_run_at`
the timestamp of the first of them. Climatologists know two such runs of daily precipitation as CDD (consecutive dry
days, less than 1 mm: `filter=value<1`) and CWD (consecutive wet days, at least 1 mm: `filter=value>=1`); `value<0` of
the daily minimum temperature is the longest frost spell. The longest dry spell of each year in Potsdam:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=03987" \
  -d "timestamp=1991/2020" \
  -d "filter=value<1" \
  -d "aggregate=longest_run" \
  -d "by=year"
```

- A `filter` with a condition on `value` is required: it says what a run is made of.
- A run is counted in steps of the data: days for daily values, hours for hourly ones, 10 minutes each for 10-minute
  values. It takes every parameter, a direction or a weather code too (`filter=value=61`).
- **A run is cut at the edge of its group**, so a dry spell from 20 December to 10 January counts 12 days in the one
  year and 10 in the next.
  - To keep winters whole, begin the year in summer (`year_start=7`); without `by`, the whole record is one group and
    no group's edge cuts it.
  - Tools that let a spell run over New Year, as R's `climdex.pcic` does by default, give other numbers there.
- A missing value ends a run, as does one that does not meet the conditions (a source that gives several values for a
  step counts it where one of them meets them).
  - **The run can therefore be longer than told** where values are missing, even in a group that is `complete` because
    `max_missing` allows the gap. Keep `max_missing` at 0 where it matters.
- A time condition of `filter` leaves steps out, which neither count nor end a run (with `filter=month=6|7|8,value<1`
  a summer's run is of its days); a whole calendar month between two steps of a group does end it, as for
  [`max_missing_run`](#how-complete-a-group-is). Steps of neighbouring months follow one another: with `by=day` or
  `filter=day=15`, a run counts that day month after month.
- Of two runs of the same length the first is told. Where no value meets the conditions the run is 0 and
  `longest_run_at` null; a group with no value has neither.
- Where `expected` is null (a forecast, a resolution with no fixed step, a series whose step is coarser than its
  resolution) it is not known which values follow one another, so `longest_run` is null.
- `having` and `sort` take `longest_run` (`sort=-longest_run&first=3`: the three years with the longest spells), and
  `over_groups` has its minimum, maximum and mean over the complete groups.

## Moving windows

`window=sum:3d` gives every day the total of that day and the two before it, and the options then work on these totals:
`aggregate=max&by=year` is the wettest three days of each year, and `window=sum:5d` with `by=year,month` is
ETCCDI's Rx5day. The wettest three days of each year in Potsdam:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=03987" \
  -d "timestamp=1991/2020" \
  -d "window=sum:3d" \
  -d "aggregate=max" \
  -d "by=year"
```

- **A window belongs to its last step.** `max_at` is the last of the three days, and the window that ends on 1 March
  begins in February: it counts for March. Tools that date a window by its middle, as R's `climdex.rx5day` does by
  default, can give other numbers at the edge of a month.
- **A window with a missing step has no value**, and neither has one that reaches a step with several readings. One
  missing day leaves the three windows of 3 days that hold it without one, so a group's `searched` and `expected`,
  `max_missing` and `complete` count windows, and one missing day costs up to three of them, some in the next month
  where it ends one. Without `max_missing` such a group is not `complete`, and its `mean` and percentiles are null. The `searched`,
  `expected` and `gaps` of a series and of `metadata.search.totals` count readings.
- **Only values inside `timestamp` are read**, so the first two days of the record asked for have no 3-day window.
  Begin `timestamp` a window earlier where the first group matters.
- `filter` applies to windows: `value>=50` counts the windows whose total is at least 50, and a time condition chooses
  them by their last step. `filter=month=6|7|8` thus takes in the window that ends on 1 June.
- `sum:` takes amounts alone (precipitation, sunshine, counts and the like), `mean:` whatever
  [`mean`](#which-aggregate-for-which-parameter) does. The window is two or more whole steps of the data (`sum:6h` of
  hourly values, not of daily ones); monthly and annual values have none. A total whose windows overlap of its own
  (`precipitation_amount_last_3h` of hourly values) cannot be added.
- Not with `aggregate=sum`, which would count a reading once for every window that holds it, nor with `longest_run`.

## Medians and percentiles

`aggregate=median` is the middle value of a group and `p1` to `p99` are its percentiles: `p90` is the value that 90 in
100 of the values do not exceed. The median and the 90th percentile of the daily maximum of each year:

```text
/api/v1/statistics?provider=dwd&network=observation&parameters=daily/kl/temperature_air_max_2m&stations=01048&timestamp=1991/2020&aggregate=median,p90&by=year
```

- **They are of the values that meet `filter`.** `aggregate=p95&filter=value>=1` of daily precipitation is the 95th
  percentile of the wet days. With no such value they are null.
- **They need a `complete` group**, like a `mean`, and are null otherwise.
- **With `window`** they are percentiles of the windows.
- **There is no smallest number of values.** A `p99` of 20 values lies between the two highest: read `searched`, or
  `count` for the values that meet `filter`.

<details>
<summary>The definition</summary>

- Of `n` values in order, the percentile `p` is the value at rank `1 + p/100 × (n − 1)`, linear between the two values
  beside it where that is no whole number. `median` is `p50`.
- The WMO recommends this for quintile boundaries (WMO-No. 1203, *Guidelines on the Calculation of Climate Normals*,
  4.5).
- Other programs and climate indices can use another definition and differ a little, most for a small group.

</details>

## Which aggregate for which parameter

The kind of the parameter decides. A request it does not allow is a 400 that names the aggregates it does.

| Aggregate | Takes |
| --- | --- |
| `count`, `earliest`, `latest`, `longest_run` | every parameter |
| `min`, `max` | a parameter with a magnitude, not a direction or a code |
| `mean`, `median`, `p1` to `p99` | as `min` and `max`, without estimates of an error |
| `sum` | amounts, durations, energies, counts and some temperatures |

For `sum`:

- A temperature has it **daily or hourly** only: degree days (`°Cd`) or degree hours (`°Ch`), such as the Hellmann
  number or heating degree days.
- Pressure, humidity, wind speed, cloud cover, probabilities and dates have none.
- Nor does a total whose windows overlap: `precipitation_amount_last_3h` of hourly values, `_multiday`,
  `_since_last_routine_report`. `_last_1h` of hourly values counts each hour once and is allowed.

<details>
<summary>Columns finer than the data, means of means, dates of extremes and rounding</summary>

The kind is the parameter's own metadata (`unit_type` and `aggregation` of the parameter table, those `glossary` and
`coverage` show). A request is refused before any station is read, whether or not a station has rows. A zenith angle
has a magnitude; weather codes and other codes have none.

A column finer than the resolution is refused too (`by=hour` of daily values, a `month` condition of annual ones), and
`year_start` of annual values, which have no seasons. The mean over monthly or yearly values is unweighted: the mean of
twelve monthly means is not the mean of the days. The `min_at`, `max_at` of an extreme is the timestamp of the row that
holds it, the earliest on a tie; `earliest_at` and `latest_at` are the timestamps of the first and the last value that
meets the conditions; `longest_run_at` is the timestamp of the first value of the run. A date is a full stamp like every timestamp of the answer
(`2007-03-24T00:00:00.000000+00:00`); only the [compact text](../compact.md#statistics) writes it in the shortest ISO form
of the series: `2007-03-24` for daily and coarser values, `2026-11-23T13:00Z` for finer ones. A `value` condition is in the unit of the values and, over parameters of
two units, refused with the hint to name one parameter. The name of the request's one parameter is `value` too
(`filter=temperature_air_min_2m<0` with that parameter alone); with several, a name is no column. `sum`, `mean` and percentiles are
rounded to 6 decimals where they are made, so that two sums that differ in the last bit of a float tie; `min`, `max`,
`earliest` and `latest` are readings and are not rounded (over a `window` they are values of windows, rounded as
sums are), and `count` and `longest_run` are whole numbers.

</details>

## Limits

The hosted server reads up to 100 stations and 10,000,000 estimated readings, holds up to 50,000 groups, reports up to
100 series and has 60 seconds for a request. [All limits](limits.md).

<details>
<summary>What counts against them</summary>

With a `reference` the readings and files of the reference years are counted with those of the request. The
stations and the readings read are held to the limits of `values` as a request with `first` is, but
under `stream_rows` alone (`values` takes the larger of it and `rows`), whatever the format. A request of more than 100
series (stations times parameters) is refused before a
station is read (`series`): "This request has 240 series, more than the 100 an answer reports: name fewer stations or
parameters, or ask in several requests." The groups held, as the stations are read, and the groups of an answer are held
to `max_groups` of the [limits](limits.md), 50,000 by default (`WD_RESTAPI_MAX_GROUPS`; a group is about 150 bytes of
JSON): "683,736 groups so far, more than the 50,000 that may be held. Drop a column of `by`, or add `having` or
`first`." A window of more than 1.5 million steps of a resolution (170 years of hours) is refused. The timeout ends the
walk between two stations. A text that cannot be read is a 422 located at the option, a request that is well written
and cannot be applied to a series (a sum of a pressure, `by=hour` of daily values) a 400.

</details>

## What can go wrong

An error is a JSON [problem](errors.md): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a weather parameter or dataset the network does not have, an aggregate or `by` that a series cannot take, a window that cannot be read |
| 400 | `limit-exceeded` | too many stations, series, readings or groups |
| 404 | `unknown-network` | no such provider and network |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, an option whose text is not read, or not exactly one way to choose stations |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `credential-missing`, … | the server lacks a key or a package that the network needs |
| 502, 503, 504 | `upstream-…` | the data provider failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: ask for less, or retry |

A request that runs out of time after some stations can be answered with [part of the answer](limits.md#an-answer-in-part).

## More examples

Ten questions on DWD's `daily/climate_summary`, nine of them on Potsdam (03987), each held to the truth worked out a
second way (plain Python over the rows, or DWD's own annual datasets). Two are here, the other eight below them.

How many frost days did each year have? 132 years, equal to DWD's `count_days_frost`, with their mean under
`over_groups`.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=value<0" \
  -d "aggregate=count" \
  -d "by=year"
```

Which were the coldest winters (December to February, a year ends in November)? 1940, 1963 and 1947.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=month=12|1|2" \
  -d "year_start=12" \
  -d "aggregate=mean" \
  -d "by=year" \
  -d "sort=mean" \
  -d "first=3"
```

<details>
<summary>Eight more</summary>

```bash
# Tropical nights 1961 to 1990: 0.2333 a year (24 of the 30 years have none, which count).
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1961/1990" \
  -d "filter=value>=20" \
  -d "aggregate=count" \
  -d "by=year"

# The five warmest years: 2024, 2019, 2018, 2023 and 2020 (a year that is not over, such as 2026 now, has no mean).
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "aggregate=mean" \
  -d "by=year" \
  -d "sort=-mean" \
  -d "first=5"

# The Hellmann number of the coldest winters, in degree days.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=value<0,month=11|12|1|2|3" \
  -d "year_start=11" \
  -d "aggregate=sum" \
  -d "by=year" \
  -d "sort=sum" \
  -d "first=3"

# The statistics of 24 December.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_max_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=month=12,day=24" \
  -d "aggregate=count,min,max,mean"

# The wettest months ever: July 1907, July 2011, August 2002.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "aggregate=sum" \
  -d "by=year,month" \
  -d "sort=-sum" \
  -d "first=3"

# Summer days per year: 132 years, equal to DWD's count_days_summer.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_max_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=value>=25" \
  -d "aggregate=count" \
  -d "by=year"

# The first frost of each autumn season (July to June).
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=03987" \
  -d "timestamp=1893/2024" \
  -d "filter=value<0" \
  -d "year_start=7" \
  -d "aggregate=earliest" \
  -d "by=year"

# How complete is a station: Hamburg-Kirchwerder lacks 4,169 days, in 13 years (1976 to 1988), whose mean is null.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01979" \
  -d "timestamp=1951/2006" \
  -d "aggregate=count,mean" \
  -d "by=year" \
  -d "having=searched<360"

# The same station with a gap of 40 days allowed: 1976 (31 days short) has a mean now, 1988 (121 short) has none, and
# the warning `gaps-allowed` says which group `max_missing` let in. Keep it 0 to rank.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_min_2m" \
  -d "stations=01979" \
  -d "timestamp=1951/2006" \
  -d "aggregate=count,mean" \
  -d "by=year" \
  -d "having=searched<360" \
  -d "max_missing=40"

# The three warmest years of all the stations of a list together (per=none), each with its rank, as CSV.
curl -G "https://wetterdienst.eobs.org/api/v1/statistics" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=03987,01975" \
  -d "timestamp=1893/2024" \
  -d "aggregate=mean" \
  -d "by=year" \
  -d "sort=-mean" \
  -d "first=3" \
  -d "per=none" \
  -d "format=csv"
```

</details>

## Not yet

Normals are made of `mean`, `sum` and `count` only, from the station's own readings. `by=decade` and `by=season` are not
options yet and their names are reserved: no column, option or parameter is given another meaning.
