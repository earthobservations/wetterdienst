# Count and average on the command line

Count, average or add up the values of each station per year, month, day or hour. More on the rules is on the
[REST page on statistics](../restapi/statistics.md).

## Days below zero, by year

Days with a minimum below 0 °C at Potsdam (`03987`), 2018 to 2020:

```bash
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=03987 --timestamp=2018/2020 --filter='value<0' \
  --aggregate=count --by=year --format=csv
```

```text
station_id,resolution,dataset,parameter,year,count,searched,expected,complete
03987,daily,climate_summary,temperature_air_min_2m,2018,72,365,365,true
03987,daily,climate_summary,temperature_air_min_2m,2019,46,365,365,true
03987,daily,climate_summary,temperature_air_min_2m,2020,47,366,366,true
```

`searched` and `expected` say how many values a group has and should have. If values are missing, or the year is not
over, `mean`, `sum` and percentiles stay empty unless `--max-missing` allows it.

<details>
<summary>More examples</summary>

```bash
# the frost days of each year, 1961 to 1990; JSON adds their mean over the years as over_groups
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=03987 --timestamp=1961/1990 --filter='value<0' \
  --aggregate=count --by=year

# the five warmest years of the record
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=03987 --aggregate=mean --by=year --sort=-mean --first=5

# the three coldest winters; a winter is named by the year it ends in
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=03987 --filter='month=12|1|2' --year-start=12 \
  --aggregate=mean --by=year --sort=mean --first=3

# was July 2024 wetter than normal?
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount --stations=01048 \
  --timestamp=2024-07 --aggregate=sum --by=year,month --reference=1991/2020

# how much warmer did the years become per decade?
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m --stations=03987 \
  --timestamp=1961/2025 --aggregate=mean --by=year --trend

# the wettest months, as CSV
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount --stations=03987 \
  --aggregate=sum --by=year,month --sort=-sum --first=10 --format=csv
```

</details>

## Options

Choose the stations with [one of](select.md#which-stations) `--all`, `--stations`, `--region`, `--name`, or a point
with `--rank` or `--distance`. Choose the time with
[`--timestamp`](select.md#time-window). There is no `--name-threshold` here.

<!-- options: statistics -->
<!-- parameters -->

- **`--aggregate`** · text · required

  One to five of `count`, `mean`, `sum`, `min`, `max`, `earliest`, `latest`, `longest_run`, `median` and the
  [percentiles](../restapi/statistics.md#medians-and-percentiles) `p1` to `p99`, comma-separated. `count`
  counts the values that meet `--filter`, `longest_run` the most of them in a row (it needs a condition on `value`).

- **`--by`** · text · optional

  The groups: `year`, `month`, `day`, `hour` (UTC, or of `--timezone`), comma-separated. Without it there is one result per station and
  parameter.

- **`--filter`** · text · optional

  Conditions on the values, such as `value<0` or `month=12|1|2,value>=25`. Every aggregate takes the values that
  meet them.

- **`--window`** · text · optional

  A [moving window](../restapi/statistics.md#moving-windows) the values are read through before anything else, such as
  `sum:3d` (totals of 3 days) or `mean:7d`. A window belongs to its last step. Not with the aggregates `sum` or
  `longest_run`.

- **`--timezone`** · text · optional

  The [time zone](../restapi/statistics.md#local-time) whose calendar the groups and conditions follow, such as
  `Europe/Berlin`. A `--timestamp` without an offset is read in it. Only for values finer than daily.

- **`--year-start`** · whole number, 1 to 12 · optional

  The month a year begins (default 1). Needs `year` in `--by`. With 12, December 2019 to November 2020 is 2020.

- **`--reference`** · text · optional

  A [reference period](../restapi/statistics.md#compared-with-a-reference-period), such as `1991/2020`: each group
  gets the normal of those years, its anomaly and, for a sum, `percent_of_normal`. One aggregate of `mean`, `sum`
  and `count`, and `year` in `--by`.

- **`--normals`** · true or false · default `false`

  The normals of `--reference` alone, without years: `--by=month`, `month,day` or none, and no `--timestamp`.

- **`--trend`** · true or false · default `false`

  The [trend over the years](../restapi/statistics.md#trend-over-the-years) of each aggregate: the slope per decade,
  its 95 % range and the Mann-Kendall p value. `--by=year` or `year,month`. Not with `--format=csv`.

- **`--max-missing`** · whole number, 0 to 10000 · optional

  How many values a group may lack and still have a mean, a sum and percentiles (default 0). Keep 0 when you rank groups.

- **`--max-missing-run`** · whole number, 0 to 10000 · optional

  The most values a group may lack in a row and still have a mean, a sum and percentiles. Needs `--max-missing` above 0, the most
  in all. Each group then has `missing_run`, its longest run.

- **`--having`** · text · optional

  Keep only groups whose result meets a condition, such as `count>=100`, or `complete` for groups without gaps.

- **`--sort`** · text · optional

  The order of the groups, `-` for descending, such as `-mean`. A null comes last.

- **`--first`** · whole number, 1 or more · optional

  The first N groups of the `--sort` order, at most 10000. It needs `--sort`.

- **`--per`** · one of `station`, `none` · default `station`

  `station`: the first N groups of each station and parameter. `none`: the first N of each parameter over all
  stations, with a rank; `none` needs `--first`.

- **`--max-rows`** · whole number, 1 or more · optional

  At most this many groups in the whole answer (up to 10000), after `--first`.

- **`--plausibility`** · one of `hard`, `soft` · optional

  The mode of all checks. An option for a single check takes precedence.

- **`--plausibility-range`**, **`--plausibility-elevation`**, **`--plausibility-consistency`**, **`--plausibility-floor`**, **`--plausibility-limits`** · one of `hard`, `soft` · default `hard`

  The mode of one check.

- **`--plausibility-stuck`**, **`--plausibility-step`**, **`--plausibility-source`**, **`--plausibility-relations`** · one of `hard`, `soft` · default `soft`

  The mode of one check.

- **`--value-limits`** · text · optional

  Your own bounds, judged by the check `limits`, as `name=low:high`. Repeat the option for more parameters.

<!-- /parameters -->
<!-- /options -->

`min`, `max`, `earliest`, `latest` and `longest_run` come with their date (`min_at`, `longest_run_at`). Wind directions and weather codes
have no `mean`, `median`, percentile, `min` or `max`. `sum` works for amounts such as rain, and for daily or hourly temperatures. See
[which aggregate for which parameter](../restapi/statistics.md#which-aggregate-for-which-parameter).

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `--aggregate` missing or unknown | it is required | `2` |
| `mean` or a percentile is null | the group has a gap: see `searched` and `expected`, and `--max-missing` (and `--max-missing-run`) | `0` |
| an empty answer | no values in the window | `0` |
