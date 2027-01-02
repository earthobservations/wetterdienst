# Read data on the command line

Read measurements and forecasts with `values`. How to choose stations and time is under
[Choose what to read](select.md), formats and files under [Output and files](output.md).

## The coldest day of a record

The lowest daily minimum temperature at Hamburg-Fuhlsbüttel (station `01975`) from 1900 to 2024:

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

# a forecast of DWD's MOSMIX model: temperature (ttt) and wind speed (ff)
wetterdienst values --provider=dwd --network=mosmix \
  --parameters=hourly/large/ttt,hourly/large/ff --stations=65510
```

</details>

## Forecast runs

These options pick the forecast to read. `interpolate` and `summarize` take them too.
The `stations` command has neither, because the stations of a forecast network do not depend on the run.

<!-- options: values interpolate summarize -->
<!-- parameters -->

- **`--lead-time`** · one of `short`, `long` · default `short`

  DWD DMO only: `short` is hourly up to 78 hours, `long` is 3-hourly from 78 to 168 hours.

- **`--issue`** · text · optional

  The forecast run, by its start time, such as `2026-12-25T06`, for DWD's MOSMIX, DMO and SWSMOS. Default: the latest. [`issues`](discover.md#issues) lists them.

<!-- /parameters -->
<!-- /options -->

## Shape, gaps and units

How the rows come back. `--shape`, `--drop-nulls` and the skip options are for `values` only.

<!-- options: values -->
<!-- parameters -->

- **`--shape`** · one of `long`, `wide` · default `long`

  One row per value, or one column per parameter.

- **`--drop-nulls`** · true or false · default `true`

  Leave out rows without a value. It does nothing with `--shape=wide`.

- **`--min-coverage`** · number, 0 to 1 · optional

  Leave out stations with less than this share of the readings of the time asked for. Left out, no station is left out
  (or `WD_TS_MIN_COVERAGE` applies); `0` leaves out none.

- **`--min-coverage-by`** · one of `min`, `mean`, `max` · default `min`

  With several parameters, judge a station by its worst (`min`), average (`mean`) or best (`max`) one. For `--min-coverage`.

<!-- /parameters -->
<!-- /options -->

<!-- options: history values -->
<!-- parameters -->

- **`--with-stations`** · true or false · default `false`

  Add the stations and their details to JSON. For `values`, those with rows, in JSON on stdout only: GeoJSON and compact
  text have them anyway, and `ndjson` refuses the option. `history` needs it for compact text too.

<!-- /parameters -->
<!-- /options -->

<!-- options: values interpolate summarize -->
<!-- parameters -->

- **`--convert-units`** · true or false · default `true`

  Convert values to the standard units, or to those of `--unit-targets`. With `false` they keep the source's units.

- **`--unit-targets`** · text · optional

  Your own units, as JSON: `{"speed":"knots"}` gives speeds in knots. The quantities are those of
  [`--unit-type`](discover.md#glossary). A wrong entry is named in the error.

- **`--humanize`** · true or false · default `true`

  Use the common parameter names instead of the provider's codes.

<!-- /parameters -->
<!-- /options -->

Environment variables that start with `WD_TS_` change these defaults, `--shape` and `--drop-nulls` included, for a
whole machine, see [Settings](../settings.md).

## Choose the rows

The whole time window is read first, then the rows you ask for are kept, as in the
[REST API](../restapi/choose-the-rows.md). JSON reports how many were searched in `metadata.search`.

<!-- options: values -->
<!-- parameters -->

- **`--filter`** · text · optional

  Conditions joined by commas, such as `value<=-20,month=12|1|2`. A condition can also name a requested parameter:
  `temperature_air_min_2m<0,wind_gust_max>=17.2`.

- **`--sort`** · text · optional

  The column to sort by. A `-` in front sorts from high to low, as in `-value`. Separate several with commas.

- **`--first`** · whole number · optional

  Keep the first N rows of each group after sorting, and any rows equal to the last one, at most 10000. It needs `--sort`.

- **`--by`** · text · optional

  What `--first` counts per: `station_id` (default), `year`, `month`, `day`, `hour`, combined with commas, or `none`
  for all stations together. Each parameter is counted apart. It needs `--first`.

- **`--timezone`** · text · optional

  The time zone by whose clock `--filter`, `--sort` and `--by` read `year`, `month`, `day` and `hour`, and a
  `--timestamp` without an offset is read: `Europe/Berlin`. Only for values finer than daily
  ([Local time](../restapi/choose-the-rows.md#local-time)). Timestamps stay UTC.

- **`--max-rows`** · whole number · optional

  At most this many rows in total (up to 10000), even if that splits equal values. A `rows-capped` warning says if rows were cut.

<!-- /parameters -->
<!-- /options -->

A mistake in `--filter` or `--sort` ends with exit `2`, and the message shows where it is. To filter on two parameters at the same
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

Every value is checked for whether it can be right. In `hard` mode a wrong value is emptied, and `quality_flags`
keeps it as `rejected:<check>,raw:<number>`; the check `floor` sets 0.0 instead. An emptied row is left out unless
you give `--drop-nulls=false`. In `soft` mode the value stays and gets `suspect:<check>`. What each check looks for
is on [plausibility checks](../../data/plausibility.md).

<!-- options: values -->
<!-- parameters -->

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

```bash
# empty a mean temperature outside -30 to 45 degrees and a daily rain above 200 mm
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2024-01 \
  --value-limits=temperature_air_mean_2m=-30:45 \
  --value-limits=precipitation_amount=:200
```

<details>
<summary>Defaults, forecasts and the source's own flag</summary>

- A check you do not name keeps its default, or the mode this machine sets. `WD_TS_PLAUSIBILITY__<CHECK>` sets one for a machine,
  and `WD_TS_PLAUSIBILITY=soft` sets all of them.
- `--plausibility=soft --plausibility-range=hard` is soft for everything but the range.
- For forecasts (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) every check but `floor` and
  `limits` only flags values, even with `hard`.
- `source` is the verdict of the source's own quality flag, such as GHCN-Daily `QFLAG`, Frost `qualityCode` 7, a
  Météo-France `2` or DMI `validity:false`. It is soft by default. `hard` nulls it as
  `rejected:source,raw:<text>`.
- Where a source has two levels, its suspect level stays `suspect:source`: GHCNh `Suspect` and source 382 `R`,
  CHMI `Suspect`, MADIS `Questioned`, GHCNh `f`.

</details>

<details>
<summary>Bounds of your own</summary>

- An end left empty means no bound: `precipitation_amount=:200`. A JSON object of `[low, high]` pairs works too.
- Name a parameter to limit it in every dataset, or `resolution/dataset/parameter` for one. The longer name wins.
- A bound is in the unit the values come back in: `--unit-targets`, or the source's unit with `--convert-units=false`.
- A value outside is null with `rejected:limits,raw:<number>`; with `--plausibility-limits=soft` it is kept and flagged
  `suspect:limits`. A forecast network follows this mode too.
- `WD_TS_VALUE_LIMITS` (JSON) sets bounds for a machine; a name given on the command line replaces its value. An unknown
  name, `low` above `high` and a bound that is not a number are usage errors.

```bash
# the temperature bound from above in degrees Fahrenheit, for one dataset, as JSON
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2024-01 \
  --unit-targets='{"temperature": "degree_fahrenheit"}' \
  --value-limits='{"daily/climate_summary/temperature_air_mean_2m": [-22, 113]}'
```

</details>

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `No data available for given constraints` | no reading in the window: widen it or try another station | `0` |
| `--filter` or `--sort` refused | the text cannot be read; the message names the position | `2` |
| a missing extra | `--sql` and `--sql-values` need the `sql` extra | `1` |
| a provider that cannot be reached | try again later | `1` |

The command line has no limit on rows or stations. For a very large request, write to a file or a database with
[`--target`](output.md), see [large requests](../large-requests.md#leave-the-server).
