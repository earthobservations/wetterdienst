# Explore the data on the command line

Find out what there is before you read values. These commands write JSON, and all but `fields` can write
[compact text](output.md#formats) too.

## providers

Every provider with its country, licence, credit line and networks. Nothing is downloaded.

```bash
wetterdienst providers --provider=dwd --format=compact
```

A network's `kind` says what it does: `observation`, `forecast` or `derived` have stations and values; `radar`,
`alerts` and `storm_cells` are used by their own commands.

<!-- options: providers station-ids -->
<!-- parameters -->

- **`--provider`** · text · optional

  Only this provider.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>What a provider entry holds</summary>

Its names, country and `country_code`, the `license` (null where none is stated), the `attribution` to cite, and per
network its `kind`, `extent`, source `url`, whether it needs a key (`auth`) and has one (`configured`), whether a
request must give a date and its number of parameters. A network's `copyright` is the rights holder's notice.

</details>

## coverage

The datasets and parameters of one network, with the unit of each. `--provider` and `--network` are required.

```bash
wetterdienst coverage --provider=dwd --network=observation \
  --datasets=climate_summary --resolutions=daily
```

<!-- options: coverage -->
<!-- parameters -->

- **`--resolutions`** · text · optional

  Only these resolutions, comma-separated, such as `daily,hourly`.

- **`--datasets`** · text · optional

  Only these datasets, comma-separated, such as `climate_summary`.

<!-- /parameters -->
<!-- /options -->

The fields are explained on the [REST page](../restapi/coverage.md#the-answer).

## fields

The columns of DWD's observation files, in DWD's own words. It works for DWD observation only and needs the `pdf`
extra.

```bash
wetterdienst fields --provider=dwd --network=observation \
  --resolution=daily --dataset=climate_summary --period=recent
```

<!-- options: fields -->
<!-- parameters -->

- **`--resolution`** · text · required

  Such as `daily` or `hourly`.

- **`--dataset`** · text · required

  Such as `climate_summary`.

- **`--period`** · text · required

  `historical`, `recent` or `now`.

- **`--language`** · one of `en`, `de` · default `en`

  Language of the descriptions.

<!-- /parameters -->
<!-- /options -->

## glossary

What a parameter measures and which unit `values` returns it in, including a `WD_TS_UNIT_TARGETS` of yours.

```bash
wetterdienst glossary --parameter=radiation --limit=3 --format=compact
```

<!-- options: glossary -->
<!-- parameters -->

- **`--parameter`** · text · optional

  Names that contain this text.

- **`--unit-type`** · one of the quantities below · optional

  Only one quantity, such as `speed`.

- **`--limit`** · whole number, 1 or more · optional

  At most this many entries.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>The quantities of <code>--unit-type</code></summary>

`angle`, `concentration`, `conductivity`, `degree_day`, `degree_hour`, `dimensionless`, `duration`,
`energy_per_area`, `fraction`, `length_day`, `length_long`, `length_medium`, `length_short`, `length_tiny`,
`mass_per_volume`, `power_per_area`, `precipitation`, `precipitation_intensity`, `pressure`, `significant_weather`,
`speed`, `temperature`, `temperature_difference`, `time`, `turbidity`, `volume`, `volume_per_time`, `wind_scale`.

</details>

## station-ids

Find one WMO number, WIGOS identifier or ICAO code at every provider that lists it. The first search reads about 30 MB
of station lists and takes about 9 s on a good connection; the next takes about a second.

```bash
wetterdienst station-ids --wmo-id=10381 --provider=dwd --format=csv
```

<!-- options: station-ids -->
<!-- parameters -->

- **`--wmo-id`** · text · optional

  WMO numbers, comma-separated. `0-20000-0-<number>` is searched too.

- **`--wigos-id`** · text · optional

  WIGOS identifiers, comma-separated. `0-20000-0-<number>` is the WMO number as well.

- **`--icao-id`** · text · optional

  ICAO codes, comma-separated. The WMO numbers of the stations found are searched too.

- **`--network`** · text · optional

  Only networks of this name; with `--provider`, its network.

<!-- /parameters -->
<!-- /options -->

A network that fails, is rate-limited or lacks a key is left out and named in a warning. If all of them fail, the
command fails. More in [Find a station by id](../station_ids.md).

## issues

The model runs a station has, for DWD MOSMIX, DMO and SWSMOS.

```bash
wetterdienst issues --provider=dwd --network=mosmix --station=10147 \
  --format=compact
```

<!-- options: issues -->
<!-- parameters -->

- **`--station`** · text · required

  The station id.

- **`--dataset`** · one of `icon`, `icon_eu`, `large`, `small`, `snow` · optional

  DMO: `icon` (default) or `icon_eu`. MOSMIX: `large` (default), `small` or `snow`. Not for SWSMOS.

- **`--lead-time`** · one of `short`, `long` · optional

  DMO only (default `short`). `icon_eu` has no `long`.

<!-- /parameters -->
<!-- /options -->

The defaults are those of `values`, so a run listed here is one `values` accepts with [`--issue`](read.md#forecast-runs).

## history

How a station changed: its names, parameters, instruments, position and gaps. Choose stations with `--all` or
`--stations`.

```bash
wetterdienst history --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --sections=name
```

<!-- options: history -->
<!-- parameters -->

- **`--sections`** · text · optional

  Which of `name`, `parameter`, `device`, `geography`, `missing_data`, comma-separated. Default: all.

<!-- /parameters -->
<!-- /options -->

This is about the station, not the weather. Background is in [Station history](../station_history.md).
