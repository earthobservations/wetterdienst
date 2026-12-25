# Interpolate and summarize on the command line

Get a value for a point between stations. `interpolate` estimates it from the stations around it, `summarize` takes the
nearest one that has a value. `interpolate` needs the `interpolation` extra, `summarize` does not. See
[Interpolation & Summary](../interpolation.md).

## Where no station stands

Daily rain at a point near Frankfurt, on 30 June 2020. `summarize` takes station `04411`:

```bash
wetterdienst summarize \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --timestamp=2020-06-30 \
  --latitude=49.9195 \
  --longitude=8.9671 \
  --format=csv
```

```text
station_id,resolution,dataset,parameter,timestamp,value,distance,taken_station_id
1a7d9f11,daily,climate_summary,precipitation_amount,2020-06-30T00:00:00.000000+00:00,0.0,0.01,04411
```

`station_id` is a made-up id of the point. `taken_station_id` is the station the value came from, `distance` km away.

<details>
<summary>Interpolate a station's own place</summary>

```bash
wetterdienst interpolate --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount --timestamp=2020-06-30 --station=01048
```

</details>

## The point

Give exactly one of `--station`, or [`--latitude` and `--longitude`](stations.md#which-stations). The other options
choose the data as they do for [`values`](values.md): `--parameters`, `--timestamp`, the units.

<!-- options: interpolate summarize -->
<!-- parameters -->

- **`--station`** · text · optional

  A station whose place to estimate for.

- **`--elevation`** · number · optional

  The height of the point in metres. Temperature and dew point are then brought from each station's height to this one.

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

- `--elevation` applies with `--station` too, where it is the height asked about. A station of unknown height is left out
  for such a quantity.
- `--min-gain-of-value-pairs` and `--num-additional-stations` have the defaults of
  `WD_TS_GEO_MIN_GAIN_OF_VALUE_PAIRS` and `WD_TS_GEO_NUM_ADDITIONAL_STATIONS`.

</details>

## How far to look

<!-- options: interpolate -->
<!-- parameters -->

- **`--interpolation-station-distance`** · text · optional

  A maximum distance in km per parameter, as JSON: `{"precipitation_amount":10}`.

- **`--interpolation-station-distance-homogeneous`** · number · optional

  The maximum for quantities that change slowly, such as temperature (default 40 km).

- **`--interpolation-station-distance-heterogeneous`** · number · optional

  The same for those that change fast, such as rain, at hourly resolution (default 20 km).

- **`--use-nearby-station-distance`** · number · default `1`

  Within this many km, a station's own values are used as they are.

<!-- /parameters -->
<!-- /options -->

<!-- options: summarize -->
<!-- parameters -->

- **`--summary-station-distance`** · text · optional

  A maximum distance in km per parameter, as JSON: `{"precipitation_amount":10}`.

- **`--summary-station-distance-homogeneous`** · number · optional

  The maximum for quantities that change slowly (default 40 km).

- **`--summary-station-distance-heterogeneous`** · number · optional

  The same for those that change fast, at hourly resolution (default 20 km).

<!-- /parameters -->
<!-- /options -->

The radius grows with the resolution, see [the search radius](../interpolation.md#the-search-radius). The `WD_TS_GEO_*`
[settings](../settings.md) set these defaults for a machine.

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| an empty or null value | no station with a value within the radius | `0` |
| a point or station refused | it has no position, or lies beyond where the estimate works | `2` |
| a missing extra | `interpolate` needs the `interpolation` extra | `1` |
