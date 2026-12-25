# Statistics on the command line

Count, average or add up the values of each station per year, month, day or hour. The rules are those of the
[REST page on statistics](../restapi/statistics.md).

## Frost days per year

Days with a minimum below 0 °C at Potsdam (`03987`), 2018 to 2020:

```bash
wetterdienst statistics \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=03987 \
  --timestamp=2018/2020 \
  --filter='value<0' \
  --aggregate=count \
  --by=year \
  --format=csv
```

```text
station_id,resolution,dataset,parameter,year,count,searched,expected,complete
03987,daily,climate_summary,temperature_air_min_2m,2018,72,365,365,true
03987,daily,climate_summary,temperature_air_min_2m,2019,46,365,365,true
03987,daily,climate_summary,temperature_air_min_2m,2020,47,366,366,true
```

`searched` and `expected` say how many values a group has and should have. A group with a gap, or a year that is not
over, has no mean or sum unless `--max-missing` allows it.

<details>
<summary>More examples</summary>

```bash
# the five warmest years of the record
wetterdienst statistics --provider=dwd --network=observation --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=03987 --aggregate=mean --by=year --sort=-mean --first=5

# the three coldest winters; a winter is named by the year it ends in
wetterdienst statistics --provider=dwd --network=observation --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=03987 --filter='month=12|1|2' --year-start=12 --aggregate=mean --by=year --sort=mean --first=3

# the wettest months, as CSV
wetterdienst statistics --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount --stations=03987 \
  --aggregate=sum --by=year,month --sort=-sum --first=10 --format=csv
```

</details>

## Options

Choose the stations with [one of](stations.md#which-stations) `--all`, `--stations`, `--region`, `--name`, or a point
with `--rank` or `--distance`. `--name` has no `--name-threshold` here. The window is
[`--timestamp`](stations.md#time-window).

<!-- options: statistics -->
<!-- parameters -->

- **`--aggregate`** · text · required

  One to five of `count`, `mean`, `sum`, `min`, `max`, `earliest`, `latest`, comma-separated. `count` counts the values
  that meet `--filter`.

- **`--by`** · text · optional

  The groups: `year`, `month`, `day`, `hour` (UTC), comma-separated. Without it there is one group per series, which is
  a station and a parameter.

- **`--filter`** · text · optional

  Which values are looked at and counted, such as `value<0` or `month=12|1|2,value>=25`.

- **`--year-start`** · whole number, 1 to 12 · optional

  The month a year begins (default 1). A year is named by the one it ends in. Needs `year` in `--by`.

- **`--max-missing`** · whole number, 0 to 10000 · optional

  How many values a group may lack and still have a mean and a sum (default 0). Keep it 0 to rank.

- **`--having`** · text · optional

  Keep the groups whose results meet a condition, such as `count>=100` or `complete`.

- **`--sort`** · text · optional

  The order of the groups, `-` for descending, such as `-mean`. A null comes last.

- **`--first`** · whole number, 1 or more · optional

  The first N groups of the `--sort` order. It needs `--sort`.

- **`--per`** · one of `station`, `none` · default `station`

  What `--first` counts in: each series, or the stations of a parameter together, with a rank.

- **`--max-rows`** · whole number, 1 or more · optional

  At most this many groups in the whole answer, after `--first`.

<!-- /parameters -->
<!-- /options -->

A minimum, maximum or earliest comes with its date (`min_at`). A direction or a code has no mean or extreme. A sum is
for amounts and, daily or hourly, temperatures (degree days). See
[which aggregate for which parameter](../restapi/statistics.md#which-aggregate-for-which-parameter).

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `--aggregate` missing or unknown | it is required | `2` |
| `mean` is null | the group has a gap: see `searched` and `expected`, and `--max-missing` | `0` |
| an empty answer | no values in the window | `0` |
