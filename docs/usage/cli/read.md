# Read data on the command line

Read measurements and forecasts with `values`. Which stations and which time are explained under
[Choose what to read](select.md), and the output under [Output and files](output.md).

## The coldest day of a record

Hamburg-Fuhlsbüttel, station `01975`, 1900 to 2024, the lowest daily minimum:

```bash
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=01975 --timestamp=1900/2024 --sort=value --first=1 \
  --format=csv
```

```text
station_id,resolution,dataset,parameter,timestamp,value,quality_flags
01975,daily,climate_summary,temperature_air_min_2m,1940-02-13T00:00:00.000000+00:00,-29.1,5
```

<details>
<summary>More examples</summary>

```bash
# a month of daily data for two stations
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048,04411 --timestamp=2020-05

# two parameters from two datasets, hourly, one column each
wetterdienst values --provider=dwd --network=observation \
  --parameters=hourly/precipitation/precipitation_amount,hourly/air_temperature/temperature_air_2m \
  --stations=01048 --timestamp=2020-06-15T12/2020-06-16T12 --shape=wide

# a MOSMIX forecast
wetterdienst values --provider=dwd --network=mosmix \
  --parameters=hourly/large/ttt,hourly/large/ff --stations=65510
```

</details>

## Forecast runs

<!-- options: values interpolate summarize -->
<!-- parameters -->

- **`--lead-time`** · one of `short`, `long` · default `short`

  The DWD DMO forecast to read. Other networks ignore it.

- **`--issue`** · text · optional

  A DWD MOSMIX, DMO or SWSMOS model run, in ISO 8601. Default: the latest. [`issues`](discover.md#issues) lists them.

<!-- /parameters -->
<!-- /options -->

## Shape and units

<!-- options: values -->
<!-- parameters -->

- **`--shape`** · one of `long`, `wide` · default `long`

  One row per value, or one column per parameter.

- **`--drop-nulls`** · true or false · default `true`

  Leave out rows without a value.

- **`--skip-empty`** · true or false · default `false`

  Leave out stations that cover too little of the window.

- **`--skip-threshold`** · number, above 0, at most 1 · default `0.95`

  The share of the window a station has to cover, with `--skip-empty`.

- **`--skip-criteria`** · one of `min`, `mean`, `max` · default `min`

  How the coverage of several parameters is combined into one.

<!-- /parameters -->
<!-- /options -->

<!-- options: history values -->
<!-- parameters -->

- **`--with-stations`** · true or false · default `false`

  Include the stations in JSON and GeoJSON output.

<!-- /parameters -->
<!-- /options -->

<!-- options: values interpolate summarize -->
<!-- parameters -->

- **`--convert-units`** · true or false · default `true`

  Convert values to the unit targets. With `false` they keep the source's units.

- **`--unit-targets`** · text · optional

  Which unit for which quantity, as JSON, such as `{"speed":"knots"}`. The quantity is the `unit_type` of
  [`glossary`](discover.md#glossary). A wrong entry is named in the error.

- **`--humanize`** · true or false · default `true`

  Use the common parameter names instead of the provider's codes.

<!-- /parameters -->
<!-- /options -->

A [setting](../settings.md) (`WD_TS_*`) sets the default of these options, and of the skip options above, for a
whole machine.

## Choose the rows

The command line picks rows the way the [REST API does](../restapi/choose-the-rows.md): the whole window is read, then
the rows you asked for are kept. JSON reports how many were searched in `metadata.search`.

<!-- options: values -->
<!-- parameters -->

- **`--filter`** · text · optional

  Conditions joined by commas, such as `value<=-20,month=12|1|2`. A condition can also name a requested parameter.

- **`--sort`** · text · optional

  The order, such as `-value` for the highest first, comma-separated.

- **`--first`** · whole number · optional

  The first N rows of each group of the `--sort` order, ties included. It needs `--sort`.

- **`--by`** · text · optional

  The groups `--first` counts in: `station_id` (default), `year`, `month`, `day`, `hour`, or `none`. It needs
  `--first`.

- **`--max-rows`** · whole number · optional

  At most this many rows in the whole answer, cutting ties. A `rows-capped` warning says so.

<!-- /parameters -->
<!-- /options -->

A text that cannot be read is a usage error (exit `2`) that names the position. To filter on two parameters at the same
time, see [parameters as columns](../restapi/choose-the-rows.md#parameters-as-columns).

<details>
<summary>More choosing examples</summary>

```bash
# the coldest day of every year
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=01975 --timestamp=1900/2024 --sort=value --first=1 \
  --by=station_id,year

# the days at or below -20 degrees, latest first
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/climate_summary/temperature_air_min_2m \
  --stations=01975 --timestamp=1900/2024 --filter='value<=-20' \
  --sort=-timestamp

# the days with a gust above 20 m/s, filtered by SQL
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --periods=recent --stations=01048 \
  --sql-values="parameter='wind_gust_max' AND value > 20.0"
```

</details>

<!-- options: values interpolate summarize -->
<!-- parameters -->

- **`--sql-values`** · text · optional

  A SQL `WHERE` clause over the values, such as `parameter='wind_gust_max' AND value > 20`. It needs the `sql`
  extra.

<!-- /parameters -->
<!-- /options -->

## Quality checks

Values that cannot be right are checked. In `hard` mode a check removes the value and keeps the number as
`rejected:<check>,raw:<number>` in `quality_flags` (`floor` sets it to 0.0). In `soft` mode it keeps the value and
adds `suspect:<check>`. See [plausibility checks](../../data/plausibility.md).

<!-- options: values -->
<!-- parameters -->

- **`--plausibility`** · one of `hard`, `soft` · optional

  One mode for every check. A check named beside it wins, in any order.

- **`--plausibility-range`**, **`--plausibility-elevation`**, **`--plausibility-consistency`**, **`--plausibility-floor`**, **`--plausibility-limits`** · one of `hard`, `soft` · default `hard`

  The mode of one check.

- **`--plausibility-stuck`**, **`--plausibility-step`**, **`--plausibility-source`**, **`--plausibility-relations`** · one of `hard`, `soft` · default `soft`

  The mode of one check.

- **`--limits`** · text · optional

  Your own bounds for the check `limits`, as `name=low:high`. Repeat the option for more parameters.

<!-- /parameters -->
<!-- /options -->

```bash
# null a mean temperature outside -30 to 45 degrees and a daily rain above 200 mm
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2024-01 \
  --limits=temperature_air_mean_2m=-30:45 \
  --limits=precipitation_amount=:200
```

<details>
<summary>Defaults, forecasts and the source's own flag</summary>

- A check you do not name keeps the host's mode or its default. `WD_TS_PLAUSIBILITY__<CHECK>` sets one for a machine,
  and `WD_TS_PLAUSIBILITY=soft` sets all of them.
- `--plausibility=soft --plausibility-range=hard` is soft for everything but the range.
- A forecast network (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) is judged soft by every check
  but `floor` and `limits`, whatever you give. `hard` there still flags, and removes nothing.
- `source` is the verdict of the source's own quality flag, such as GHCN-Daily `QFLAG`, Frost `qualityCode` 7, an
  Environment Agency `Suspect` or DMI `validity:false`. It is soft by default. `hard` nulls it as
  `rejected:source,raw:<text>`.
- Where a source has two levels, its suspect level stays `suspect:source`: GHCNh `Suspect` and source 382 `R`,
  CHMI `Suspect`, MADIS `Questioned`, GHCNh `f`.

</details>

<details>
<summary>Bounds of your own</summary>

- An end left empty means no bound: `precipitation_amount=:200`. A JSON object of `[low, high]` pairs works too.
- A name is a parameter, which holds for every dataset that serves it, or `resolution/dataset/parameter`, which wins
  where both name one.
- A bound is in the unit the values come back in: `--unit-targets`, or the source's unit with `--convert-units=false`.
- A value outside is null with `rejected:limits,raw:<number>`; with `--plausibility-limits=soft` it is kept and flagged
  `suspect:limits`. A forecast network follows this mode too.
- `WD_TS_LIMITS` (JSON) sets bounds for a machine; a name given on the command line replaces its value. An unknown
  name, `low` above `high` and a bound that is not a number are usage errors.

```bash
# the same bounds in degrees Fahrenheit, for the daily dataset only, as JSON
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2024-01 \
  --unit-targets='{"temperature": "degree_fahrenheit"}' \
  --limits='{"daily/climate_summary/temperature_air_mean_2m": [-22, 113]}'
```

</details>

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `No data available for given constraints` | no reading in the window: widen it or try another station | `0` |
| `--filter` or `--sort` refused | the text cannot be read; the message names the position | `2` |
| a missing extra | `--sql` and `--sql-values` need the `sql` extra | `1` |
| a provider that cannot be reached | try again later | `1` |

The command line has none of the REST API's limits on rows or stations. For a long record or a whole network, write to
a file or a database with [`--target`](output.md), see [getting more than the limit](../large-requests.md#leave-the-server).
