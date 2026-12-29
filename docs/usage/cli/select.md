# Choose what to read on the command line

Find stations and their ids, and say which stations and which time a command reads. Each option names the
commands that take it.

## Find a station by name

```bash
wetterdienst stations --provider=dwd --network=observation \
  --parameters=daily/kl --name=Dresden-Klotzsche --format=csv
```

```text
resolution,dataset,station_id,start_timestamp,end_timestamp,latitude,longitude,elevation,name,region,wmo_id,wigos_id,icao_id
daily,climate_summary,01048,1934-01-01T00:00:00.000000+00:00,2026-12-23T00:00:00.000000+00:00,51.1278,13.7543,228.0,Dresden-Klotzsche,Sachsen,10488,,
```

`01048` is the id to use with `--stations`. A search that finds nothing is not a failure: the list is empty, the command
says so on stderr and exits with `0`.

<details>
<summary>More ways to search</summary>

```bash
# the five stations nearest to a point, with a record in May 2020
wetterdienst stations --provider=dwd --network=observation \
  --parameters=daily/kl --latitude=49.9195 --longitude=8.9671 --rank=5 \
  --timestamp=2020-05

# the stations within 25 km of the point
wetterdienst stations --provider=dwd --network=observation \
  --parameters=daily/kl --latitude=49.9195 --longitude=8.9671 \
  --distance=25

# every station of a region, as GeoJSON
wetterdienst stations --provider=dwd --network=observation \
  --parameters=daily/kl --region=Hamburg --format=geojson

# MOSMIX forecast stations by WMO number
wetterdienst stations --provider=dwd --network=mosmix \
  --parameters=hourly/large --wmo-id=10381
```

</details>

## Provider, network and parameters

<!-- options: coverage auth fields stations issues history values interpolate summarize statistics -->
<!-- parameters -->

- **`--provider`** · text · required

  The weather service, such as `dwd`. [`providers`](discover.md#providers) lists them.

  Commands: `coverage`, `auth`, `fields`, `stations`, `issues`, `history`, `values`, `interpolate`, `summarize`,
  `statistics`.

- **`--network`** · text · required

  The network of that service, such as `observation` or `mosmix`.

  Commands: `coverage`, `auth`, `fields`, `stations`, `issues`, `history`, `values`, `interpolate`, `summarize`,
  `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations history values interpolate summarize statistics -->
<!-- parameters -->

- **`--parameters`** · text · required

  Datasets or single parameters, such as `daily/kl` or `daily/climate_summary/precipitation_amount`, comma-separated.
  [`coverage`](discover.md#coverage) lists them.

  Commands: `stations`, `history`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize statistics -->
<!-- parameters -->

- **`--periods`** · text · optional

  Some data comes in parts, such as `historical`, `recent` and `now`. Usually leave this out: the parts that
  `--timestamp` needs are read, or all of them without it.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

A part that a dataset does not have is skipped with a warning. If it has none of those you name, the command fails
with exit `2`.

## Which stations

Choose the stations in exactly one of these ways. None, or two, is a usage error (exit `2`).

- `--all`, `--stations` or `--region`
- `--name`, with `--rank` if you want more than the best matches
- `--latitude` and `--longitude`, with `--rank` or `--distance`
- for `stations` and `values`: `--wmo-id`, `--wigos-id`, `--icao-id`, a box or `--sql`

The [rules for names, ids and regions](../restapi/requests.md#which-stations) are those of the REST API.

<!-- options: stations history values statistics -->
<!-- parameters -->

- **`--all`** · true or false · default `false`

  Every station.

  Commands: `stations`, `history`, `values`, `statistics`.

- **`--stations`** · text · optional

  Station ids, comma-separated. An unknown id is skipped, with a warning.

  Commands: `stations`, `history`, `values`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values statistics -->
<!-- parameters -->

- **`--region`** · text · optional

  A region as the provider writes it, such as `Hamburg`, comma-separated. An unknown one is refused.

  Commands: `stations`, `values`, `statistics`.

- **`--name`** · text · optional

  Stations by name, matched loosely. `stations` gives the best five, `values` and `statistics` the best one. With
  `--timestamp`, only stations that have data in that time are considered.

  Other names of a place are found too (`Munich` finds `München`), except with `--name-threshold=1` (`stations` and
  `values`).

  Commands: `stations`, `values`, `statistics`.

- **`--rank`** · whole number · optional

  The N stations nearest to the point (`values` and `statistics` count only those that have values), or the N best
  matches of `--name`, best first. Of equally good matches, one that still reports comes before one that stopped
  ([how names are ordered](../restapi/requests.md#names)).

  Commands: `stations`, `values`, `statistics`.

- **`--distance`** · number · optional

  The stations within this many km of the point.

  Commands: `stations`, `values`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize statistics -->
<!-- parameters -->

- **`--latitude`**, **`--longitude`** · number · optional

  A point. Give both, and for `stations`, `values` and `statistics` also `--rank` or `--distance`.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values -->
<!-- parameters -->

- **`--wmo-id`** · text · optional

  WMO numbers (five digits), comma-separated: every station that has one of them.

  Commands: `stations`, `values`.

- **`--wigos-id`** · text · optional

  WIGOS station identifiers, comma-separated: every station that has one of them.

  Commands: `stations`, `values`.

- **`--icao-id`** · text · optional

  ICAO codes (four letters, any case), comma-separated: every station that has one of them.

  Commands: `stations`, `values`.

- **`--left`**, **`--bottom`**, **`--right`**, **`--top`** · number · optional

  A box, as its west longitude, south latitude, east longitude and north latitude. Give all four.

  Commands: `stations`, `values`.

- **`--sql`** · text · optional

  A SQL `WHERE` clause over the station list, such as `region='Sachsen'`. It needs the `sql` extra.

  Commands: `stations`, `values`.

- **`--name-threshold`** · number, 0 to 1 · default `0.8`

  How similar a station's name must be to `--name`: 0 takes any, 1 only the same name.

  Commands: `stations`, `values`.

- **`--station-end-tolerance-days`** · whole number, 0 to 3660 · optional

  A station list often gives an end date a few days old. This many days are added to it before `--timestamp` rules
  a station out. `0` adds none. `values` uses it with `--name` (and, for MET Norway, with a point or a box).

  Commands: `stations`, `values`.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>The default of the end buffer</summary>

Without the option it is `WD_TS_STATION_END_TOLERANCE_DAYS` if set, else two days up to daily data, 62 days for monthly
and 732 for annual data. Nothing is added to the start date. See
[which stations a window leaves out](../restapi/requests.md#time-window).

</details>

## Time window

A date stands for its whole period: `2020-05-01` is that day, `2020-05` the month, `2020` the year.
`2020-05-01T12` is exactly 12:00 UTC, not the whole hour. A range is written `2020-05-01/2020-05-05`.
`interpolate` and `summarize` need a window. More on
[time windows](../restapi/values.md#time-windows).

<!-- options: stations values interpolate summarize statistics -->
<!-- parameters -->

- **`--timestamp`** · text · optional

  A date or a range, in ISO 8601, such as `2020-05`. `stations` then lists only stations with data in that time.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize -->
<!-- parameters -->

- **`--start`**, **`--end`** · text · optional

  The two ends of a window, instead of `--timestamp`. One alone is not open-ended: it means the same as
  `--timestamp` with that date.

  Commands: `stations`, `values`, `interpolate`, `summarize`.

<!-- /parameters -->
<!-- /options -->

`statistics` has `--timestamp` but no `--start` or `--end`.

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `Missing option: one of ...` | no way of choosing the stations | `2` |
| `Options ... cannot be used together` | two ways at once | `2` |
| `No API available for provider ...` | unknown provider or network: see `wetterdienst providers` | `2` |
| `No stations available for given constraints` | nothing matches; widen the search or the window | `0` |
| a warning about an id | the network has no station with it | `0` |
