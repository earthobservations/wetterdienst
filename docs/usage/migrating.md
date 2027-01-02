# Migrating from 0.139.0

For anyone who upgrades wetterdienst from 0.139.0 or a later 0.x release: the library, the command line, the REST API,
MCP or the Docker image. This page has the changes most people meet. For all of them, see the
[full guide](#full-guide). From a release before 0.139.0, read the **Breaking** entries of the
[changelog](../changelog.md) up to 0.139.0 first.

## How to upgrade

1. **Read [what changes without an error](#what-changes-without-an-error).** No message will tell you about it.
2. **Set the new environment variables** next to the old ones, before you upgrade. See
   [environment variables](#environment-variables). Coming from 0.139.0 with a `.env` file, add them to it only with
   the upgrade: 0.139.0 refuses names it does not know.
3. **Upgrade.** You need Python 3.11 or newer: `pip install --upgrade wetterdienst`. Or pull the new image.
4. **Run your code, scripts and clients.** Most old names are refused, and the error names the new one. Fix them one
   at a time.
5. **Ask again for stored data** where values or timestamps changed. Old and new numbers do not join.
6. **Upgrade the web app** with the backend, if you run it. See [web app and backend](#web-app-and-backend).

## What changes without an error

### Values

- **Interpolation gives other values** from 0.211.0. It weighs the stations in a new way, and keeps more short-time
  rain and snow. Ask again for stored series, or keep them apart.
- **Station pressure is brought to the elevation** you give `interpolate` or `summarize`.
- **Some providers give other values.** Among them: daily and monthly precipitation and temperature of `metno/frost`,
  and daily maximum and minimum temperature of `metoffice/observation`.
- **More values are checked.** An impossible value is now null, with the source's number in `quality_flags`. Doubtful
  values stay and are marked `suspect:`. Interpolation and summaries leave them out. See
  [plausibility checks](../data/plausibility.md).

### Units

The default units of several quantities changed in 0.183.0. The factors are for values stored before that:

| Quantity | Before | Now | Stored values |
| --- | --- | --- | --- |
| humidity, cloud cover, probabilities and other shares | 0 to 1 | percent | multiply by 100 |
| sunshine, precipitation and leaf wetness duration | seconds | hours | divide by 3,600 |
| radiation sums | J/cm² | MJ/m² | divide by 100 |
| road water film (`dwd/road`) | cm | mm | multiply by 10 |

`unit_targets` can bring most old units back, for example `{"fraction": "decimal"}`. Bounds in `value_limits` are in
the new units.

The table's factor does not fit every dataset. Among the exceptions are:

- `metno/frost` daily and monthly `sunshine_duration` stored before 0.162.0 is in hours already: leave it.

Some were wrong before. For values stored with a release before 0.150.0:

- `dwd/dmo` radiation was ten times too small: divide it by 10, not by 100.
- `noaa/ghcn` hourly snow depth was ten times too large: divide it by 10.

And before 0.151.0, `sunshine_duration` of `dwd/observation` `10_minutes/urban_solar` was 60 times too small: divide
it by 60, not by 3,600.

### Timestamps

Only values stored before the release in the last column move.

| Data | Now | Since |
| --- | --- | --- |
| `noaa/ghcn` and `eccc` daily, and `eccc` monthly | 00:00 UTC of the date | 0.146.0 |
| `knmi` hourly | the end of the hour, so 1 hour later | 0.160.0 |
| `dwd` hourly air and soil temperature: some older years and stations recorded in MEZ | 1 hour earlier, marked `zone:mez` | 0.155.0 to 0.186.0, in steps |

A few other providers moved single datasets too.

### Which rows are returned

- **In Python, a date as `end` includes the whole day.** Before, it ended at 00:00, so later readings of that day were
  missing.
- **`noaa/ghcn` and `nws` hourly give one reading per parameter and hour**, stamped with the full hour. A report of
  14:53 is now 15:00.
- **`values` with a `name` reads the one best match** on the command line, REST and MCP, not five stations. Pass
  `rank` for more. From 0.212.0, among equally good names it prefers a station whose record covers the window, and one
  that still reports.
- **Station names of MOSMIX, DMO and POI** are written properly (`München Stadt`). Compare the `station_id`.
- **`values` and `statistics` for all stations or an area read only those with data in the window**, going by the
  station list's dates. Ask for a station by id to read it anyway.
- **An empty result on the command line exits 0**, not 1.

### Environment variables

An old `WD_TS_*` variable is **ignored**, with a warning in the log. The option goes back to its default.

- `WD_TS_GEO_STATION_DISTANCE` →
  `WD_TS_ESTIMATE_RADIUS`
- `WD_TS_GEO_STATION_DISTANCE_HOMOGENEOUS` →
  `WD_TS_ESTIMATE_RADIUS_SMOOTH`
- `WD_TS_GEO_STATION_DISTANCE_HETEROGENEOUS` →
  `WD_TS_ESTIMATE_RADIUS_PATCHY`
- `WD_TS_GEO_STATION_DISTANCE_RESOLUTION_FACTORS` →
  `WD_TS_ESTIMATE_RADIUS_FACTORS`
- `WD_TS_GEO_USE_NEARBY_STATION_DISTANCE` →
  `WD_TS_ESTIMATE_NEARBY_RADIUS`
- `WD_TS_SKIP_EMPTY=true`, with or without `WD_TS_SKIP_THRESHOLD` →
  `WD_TS_MIN_COVERAGE`: the threshold, or 0.95
- `WD_TS_SKIP_CRITERIA` →
  `WD_TS_MIN_COVERAGE_BY`
- `WD_TS_LIMITS` →
  `WD_TS_VALUE_LIMITS`
- `WD_TS_STATION_WINDOW_END_BUFFER` →
  `WD_TS_STATION_END_TOLERANCE_DAYS`

Also remove `WD_TS_GEO_MIN_GAIN_OF_VALUE_PAIRS`, `WD_TS_GEO_NUM_ADDITIONAL_STATIONS` and `WD_RESTAPI_SQL`. KNMI
needs a new key in `WD_AUTH__KNMI_EDR`.

## River data

The river gauge networks `wsv/pegel`, `ea/hydrology`, `eaufrance/hubeau` and `imgw/hydrology` are gone from 0.212.0, and
their parameters with them. A request for one is refused. Use
[RivRetrieve](https://github.com/RivRetrieve/RivRetrieve) for river data.

## Python API

- Write `Wetterdienst.resolve(provider, network)`, not `Wetterdienst(provider, network)`.
- Use `start`, `end` and `timestamp`, not `start_date`, `end_date` and `date`.
- `values` and `history` are methods: `stations.values().all()`.
- Results are read-only. `values.filtered_by_date(...)` returns a new result.
- Request arguments are keyword-only, and so are most options of the filters:
  `filter_by_name("Dresden", rank=3)`.
- Pass `options=Options(...)` for what was `Settings(ts_...=...)`.
- Plots are Altair charts, not Plotly figures, and `webp` images are gone. The `plotting` extra changed with them.
- The `interpolation` extra no longer installs `scipy` and `shapely`.

### Failures

- A failed download raises `DownloadError`, and no connection raises `NoInternetError`. Before, some of these gave an
  empty result.
- An unknown parameter raises `InvalidParameterError`. Before, it was skipped.
- `values` of data that needs a time window raises `DateRequiredError` without `start` and `end`.

See [errors](python-api/exceptions.md).

## Command line

- Options use hyphens (`--convert-units`), and `--date` is `--timestamp`.
- `wetterdienst about providers` is `wetterdienst providers`. The same for `auth`, `coverage`, `fields` and `glossary`.
- `coverage` needs `--provider` and `--network`.
- The `stripes` commands are gone. The web app draws the climate stripes.
- `wetterdienst -v` no longer prints the version: use `-V` or `--version`. `-v` now gives more output.

## REST API

Your paths keep working. What a client has to change:

- `date` is `timestamp`. Unknown query parameters are refused.
- Errors are `application/problem+json`. Branch on `type`, not on `detail`.
- `sql` and `sql_values` are gone.
- The server draws charts only with `WD_RESTAPI_PLOTTING=true`.
- A server limits how much one request may ask for. A `values` or `statistics` request that runs out of time may
  answer with part of the rows and a `timeout-partial` warning. See [running the server](restapi/running.md).
- The `/api/stripes` routes are gone.
- `providers` lists no datasets: ask `coverage` for them, with `provider` and `network`.

The answers changed too, and no error says so:

- **Stations:** `start_date`, `end_date` → `start_timestamp`, `end_timestamp`.
- **History:** `start_date`, `end_date` → `valid_from`, `valid_to`.
- **Values:** `quality`, a number → `quality_flags`, a text.
- **`metadata.parameters`:** `quantity` → `unit_type`. `unit` is now the name, `unit_symbol` the symbol.
- **`coverage`:** `unit` is now the unit of the values, `unit_source` that of the source.
- **`coverage` and `glossary`:** the content is under `resolutions` and `parameters`.
- **GeoJSON:** `data.features` → `features`, `properties.id` → `properties.station_id`.
- **`settings`:** [new option names](settings.md#renamed-options).

## MCP

- Tools answer `compact` text by default. Pass `format=json` if you parse the answer.
- A long answer is cut to 40,000 characters, and a warning says how to get the rest.
- `values` of a forecast starts at the current hour, unless the `timestamp` gives a time.
- The tools take fewer arguments, and offer no images.

## Docker and deployment

- The image listens on port **7890**, not 3000.
- It runs as user `wetterdienst` (uid 10001). Mount the cache volume at `/home/wetterdienst/.cache/wetterdienst`, and
  make an old one [writable by that user](docker.md#upgrading-from-an-image-that-ran-as-root).
- It has no `curl`. A health check that runs curl inside the container must run
  `python -P -m wetterdienst.ui.healthcheck`.
- The cache is held to 5 GiB (`WD_CACHE_MAX_BYTES`).

## Frames and columns

Rename columns in your code, and write old database tables anew.

| Before | Now |
| --- | --- |
| `start_date`, `end_date` of stations | `start_timestamp`, `end_timestamp` |
| `quality` | `quality_flags`, a text |
| `<parameter>_quality` (wide shape) | `<parameter>_quality_flags` |

Stations also have three new columns, `wmo_id`, `wigos_id` and `icao_id`. Select columns by name, not by position.

## Parameters renamed

A name now says which statistic the value is. Most old names in a request are refused, and the error names the new
one. Stored files keep the old names, so rename them there too.

Some are **not** refused:

- A name the source itself uses still works, and comes back under the new name. Examples: `wind_speed` of
  `metno/frost` hourly and `visibility` of `nws/observation`. Check code that looks for the old name in the answer.

These renames are met most often:

`dwd/observation` daily:

- `wind_speed` → `wind_speed_mean`
- `humidity_relative` → `humidity_relative_mean`
- `pressure_air_site` → `pressure_air_site_mean`
- `pressure_vapor` → `pressure_vapor_mean`
- `cloud_cover_total` → `cloud_cover_total_mean`

`dwd/observation` 10 minutes and hourly:

- `temperature_air_mean_2m` → `temperature_air_2m`
- `wind_speed` → `wind_speed_mean`, and `wind_direction` → `wind_direction_mean` (hourly: in the `wind` dataset)

For any other name, request the old one and read the error. The full guide
[lists them all](https://github.com/earthobservations/wetterdienst/blob/v0.211.0/docs/usage/migrating.md#parameters-renamed).

## What still works until 1.0

- The REST API takes the [old option names](settings.md#renamed-options), with a `deprecated-option` warning. Python,
  the command line and MCP refuse them.
- The REST API and MCP ignore `min_gain_of_value_pairs` and `num_additional_stations`, with a warning.

See [deprecation](compatibility.md#deprecation).

## Web app and backend

Run an app and a backend that were released together.

| Web app | Backend |
| --- | --- |
| `app-v0.73.0` and later | 0.212.0 or later |
| `app-v0.72.0` | 0.211.0 or later |
| `app-v0.65.0` to `app-v0.71.0` | 0.206.0 to 0.211.0 |
| `app-v0.64.0` and older | before 0.206.0 |

## Full guide

- [The full guide as of 0.211.0](https://github.com/earthobservations/wetterdienst/blob/v0.211.0/docs/usage/migrating.md)
  lists every breaking change from 0.139.0 to 0.211.0.
- The [changelog](../changelog.md) has every release, also the later ones. Breaking entries are marked **Breaking**.
- The [changelog of the web app](https://github.com/earthobservations/wetterdienst/blob/main/CHANGELOG_APP.md).
- [Compatibility](compatibility.md) says what stays stable from 1.0.
