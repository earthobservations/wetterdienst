# Estimate a point on the command line

Get a value for a point between stations. `interpolate` estimates it from the stations around it, `summarize` takes the
nearest one that has a value, without averaging. `interpolate` needs the `interpolation` extra, `summarize` does not. See
[Interpolation & Summary](../interpolation.md).

## Where no station stands

Daily rain at a point near Frankfurt, on 30 June 2020. The value comes from station `04411`, which is about 10 m
away:

```bash
wetterdienst summarize --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --timestamp=2020-06-30 --latitude=49.9195 --longitude=8.9671 \
  --format=csv
```

```text
station_id,resolution,dataset,parameter,timestamp,value,distance,taken_station_id
1a7d9f11,daily,climate_summary,precipitation_amount,2020-06-30T00:00:00.000000+00:00,0.0,0.01,04411
```

`station_id` is a made-up id of the point. `taken_station_id` is the station the value came from, and `distance` is
how far away it is, in km.

<details>
<summary>Estimate at a station's position</summary>

```bash
wetterdienst interpolate --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --timestamp=2020-06-30 --station=01048
```

</details>

## The point

Give either `--station`, or both [`--latitude` and `--longitude`](select.md#which-stations). A
[time window](select.md#time-window) is required. The other options choose the data as they do for
[`values`](read.md), such as `--parameters`, the units and the [forecast run](read.md#forecast-runs).

<!-- options: interpolate summarize -->
<!-- parameters -->

- **`--station`** · text · optional

  Use the position of this station as the point.

- **`--elevation`** · number · optional

  The height of the point in metres. Temperature, dew point and pressure at station height are then
  corrected for the height difference to each station.

- **`--min-gain-of-value-pairs`** · number, 0 or more · default `0.1`

  How much more data a further station has to add.

- **`--num-additional-stations`** · whole number, 0 or more · default `3`

  How many further nearby stations to look at.

- **`--with-stations`** · true or false · default `false`

  List the stations used in JSON, with their distance and height difference. GeoJSON and compact text always do.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>Elevation and defaults</summary>

- With `--station`, `--elevation` replaces the station's own height. For temperature, dew point and station
  pressure, a station of unknown height is left out.
- `--min-gain-of-value-pairs` and `--num-additional-stations` have the defaults of
  `WD_TS_GEO_MIN_GAIN_OF_VALUE_PAIRS` and `WD_TS_GEO_NUM_ADDITIONAL_STATIONS`.

</details>

## How far to look

<!-- options: interpolate -->
<!-- parameters -->

- **`--interpolation-station-distance`** · text · optional

  A maximum distance in km per parameter, as JSON: `{"precipitation_amount":10}`.

- **`--interpolation-station-distance-homogeneous`** · number · optional

  The maximum for quantities that differ little from place to place, such as temperature (default 40 km).

- **`--interpolation-station-distance-heterogeneous`** · number · optional

  The same for those that differ much, such as rain (default 20 km for hourly data, larger for daily and coarser).

- **`--use-nearby-station-distance`** · number · default `1`

  A station closer to the point than this many km gives its values as they are.

<!-- /parameters -->
<!-- /options -->

<!-- options: summarize -->
<!-- parameters -->

- **`--summary-station-distance`** · text · optional

  A maximum distance in km per parameter, as JSON: `{"precipitation_amount":10}`.

- **`--summary-station-distance-homogeneous`** · number · optional

  The maximum for quantities that differ little from place to place (default 40 km).

- **`--summary-station-distance-heterogeneous`** · number · optional

  The same for those that differ much (default 20 km for hourly data, larger for daily and coarser).

<!-- /parameters -->
<!-- /options -->

Only the `-heterogeneous` distance grows for daily and coarser data, see [the search radius](../interpolation.md#the-search-radius). The `WD_TS_GEO_*`
[settings](../settings.md) set these defaults for a machine.

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `summarize` gives an empty value | no station with a value is near enough | `0` |
| `interpolate` gives an empty value | it needs stations within the radius that surround the point | `0` |
| `Provide either --timestamp or --start / --end.` | no time window | `2` |
| a point or station refused | it has no position, or lies beyond where the estimate works | `2` |
| a missing extra | `interpolate` needs the `interpolation` extra | `1` |
