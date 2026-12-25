# Choose what to read on the command line

Find stations and their ids, and say which stations and which time a command reads. The options here hold for
`values`, `statistics` and the other commands that list them.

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

## What to read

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

  Which releases to read, such as `historical`, `recent` or `now`. Left out, it follows from `--timestamp`; without a
  window it is every release the datasets have.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

A release the datasets do not have is skipped with a warning, and a list of only such releases is refused.

## Which stations

Name the stations in exactly one way. None, or two, is a usage error (exit `2`) that lists the ways. The
[rules for names, ids and regions](../restapi/requests.md#which-stations) are the same on every surface.

<!-- options: stations history values statistics -->
<!-- parameters -->

- **`--all`** · true or false · default `false`

  Every station.

  Commands: `stations`, `history`, `values`, `statistics`.

- **`--stations`** · text · optional

  Station ids, comma-separated. An id the network has no station for is left out and named in a warning.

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
  `--timestamp`, only stations with a record in it are matched.

  Commands: `stations`, `values`, `statistics`.

- **`--rank`** · whole number · optional

  The N stations nearest to the point, or the N best matches of `--name`, best first.

  Commands: `stations`, `values`, `statistics`.

- **`--distance`** · number · optional

  The stations within this many km of the point.

  Commands: `stations`, `values`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize statistics -->
<!-- parameters -->

- **`--latitude`**, **`--longitude`** · number · optional

  A point. Give both.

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

  How close a `--name` match has to be: 0 takes any, 1 only an exact one.

  Commands: `stations`, `values`.

- **`--station-window-end-buffer`** · whole number, 0 to 3660 · optional

  Days a station stays listed after the end its list states, because lists lag behind. `0` takes the end as written.

  Commands: `stations`, `values`.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>The default of the end buffer</summary>

Without the option it is `WD_TS_STATION_WINDOW_END_BUFFER` if set, else two days up to daily data, 62 days for monthly
and 732 for annual data. The start of a record is compared exactly. See
[which stations a window leaves out](../restapi/requests.md#time-window).

</details>

## Time window

A date covers everything it names: `2020-05-01` is that day, `2020-05` the month, `2020` the year.
`2020-05-01T12` is one instant. A range is written `2020-05-01/2020-05-05`. More on
[time windows](../restapi/values.md#time-windows).

<!-- options: stations values interpolate summarize statistics -->
<!-- parameters -->

- **`--timestamp`** · text · optional

  A date or a range, in ISO 8601. On `stations` it lists only the stations with a record in it.

  Commands: `stations`, `values`, `interpolate`, `summarize`, `statistics`.

<!-- /parameters -->
<!-- /options -->

<!-- options: stations values interpolate summarize -->
<!-- parameters -->

- **`--start`**, **`--end`** · text · optional

  The two ends of a window, instead of `--timestamp`. One of them alone is read as `--timestamp`.

  Commands: `stations`, `values`, `interpolate`, `summarize`.

<!-- /parameters -->
<!-- /options -->

`statistics` has `--timestamp` but no `--start` or `--end`. `stations` has no `--lead-time` or `--issue`, because the
stations of a forecast network do not depend on the run. Pass those to `values`.

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `Missing option: one of ...` | no way of choosing the stations | `2` |
| `Options ... cannot be used together` | two ways at once | `2` |
| `No API available for provider ...` | unknown provider or network: see `wetterdienst providers` | `2` |
| `No stations available for given constraints` | nothing matches; widen the search or the window | `0` |
| a warning about an id | the network has no station with it | `0` |
