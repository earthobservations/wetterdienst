---
file_format: mystnb
kernelspec:
  name: python3
---

# Settings and options

This page shows how to change what wetterdienst does, for the whole installation or for a single request, and lists
every setting and option with its default.

There are two kinds of configuration:

- A **setting** (`Settings`) belongs to the installation: cache, network, keys, the limits of a server.
- An **option** (`Options`) belongs to one request: the shape and units of the answer, and how far a station may be.

Everything has a default, so you only name what you want to change.

## Change one for a request

Daily values of Dresden-Klotzsche from 1 to 3 January 2020, one column per parameter, the temperature in °F:

```{code-cell}
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_mean_2m",
        "daily/kl/precipitation_amount",
    ],
    start="2020-01-01",
    end="2020-01-03",
    options=Options(
        shape="wide",
        unit_targets={"temperature": "degree_fahrenheit"},
    ),
)
values = request.filter_by_station_id("01048").values().all()
values.df.select(
    "temperature_air_mean_2m",
    "precipitation_amount",
)
```

A setting goes in as `settings=`, next to the options. Both also take a dict:

```python
from wetterdienst import Settings

DwdObservationRequest(
    parameters=["daily/kl"],
    settings=Settings(cache_disable=True),
    options={"shape": "wide"},
)
```

## Ways to set it

- **Python:** `settings=Settings(cache_disable=True)` and `options=Options(shape="wide")`.
- **Environment:** `WD_CACHE_DISABLE=true` and `WD_TS_SHAPE=wide`.
- **A file `.env`:** the same lines.
- **Command line:** an option as `--shape=wide`; a setting through the environment only.
- **REST API:** an option as `&shape=wide`; a setting through the environment of the server only.

Where a value is set more than once, the first of these wins:

1. what the request names
2. the environment
3. the `.env` file in the folder the process is started in
4. the default

A spelling mistake is not always reported:

- A misspelt variable is ignored.
- A wrong name after the `__` of an option, as in `WD_TS_PLAUSIBILITY__RNAGE`, is an error.
- A misspelt keyword, such as `Settings(cache_disabled=True)`, and a value out of range are errors.

<details>
<summary>Nested names, dictionaries and copies</summary>

- `__` names one entry of a dictionary or a group: `WD_AUTH__KNMI_EDR`, `WD_TS_UNIT_TARGETS__TEMPERATURE`. A whole
  dictionary is written as JSON, quoted in a shell: `WD_TS_UNIT_TARGETS='{"temperature": "degree_fahrenheit"}'`.
- A dict in Python, `options={"unit_targets": {...}}`, replaces what the environment set for that option.
  `Options(unit_targets={...})` adds to it, entry by entry. `plausibility` is always added check by check.
- On the command line and the REST API, `unit_targets`, `value_limits` and the distances add to the environment's in the
  same way. A single check has a name of its own, see [Quality checks](#quality-checks).
- An `Options` cannot be changed; `options.replace(shape="long")` gives a changed copy. A request reads its options
  when it is built.

</details>

## The ones you may need

| You want to | Set |
| --- | --- |
| put the cache somewhere else, or keep it small | `WD_CACHE_DIR`, `WD_CACHE_MAX_BYTES`, see [Cache](settings/cache.md) |
| get fresh files every time | `WD_CACHE_DISABLE=true` |
| go through a proxy | `WD_FSSPEC_CLIENT_KWARGS`, see [Proxy](settings/cache.md#proxy-and-certificates) |
| use a provider that needs a key | `WD_AUTH__*`, see [Keys](#keys) |
| get one column per parameter | `shape="wide"` |
| get other units | `unit_targets`, see [Units](units.md) |
| leave out stations with many gaps | `min_coverage=0.95` |
| reach further when interpolating | `estimate_radius_*`, see [Interpolation](#interpolation-and-summary) |

## Options

In the environment, an option is `WD_TS_` and its name in capitals.

### Shape and units

- **`shape`** · `WD_TS_SHAPE` · default `"long"`

  `"long"`: a row per value. `"wide"`: a column per parameter.

- **`humanize`** · `WD_TS_HUMANIZE` · default `True`

  Readable parameter names instead of the source's codes.

- **`convert_units`** · `WD_TS_CONVERT_UNITS` · default `True`

  Convert to common units instead of the source's.

- **`unit_targets`** · `WD_TS_UNIT_TARGETS` · default `{}`

  The unit of a quantity, such as `{"speed": "knots"}`.

- **`drop_nulls`** · `WD_TS_DROP_NULLS` · default `True`

  Leave out empty values (`shape="long"` only).

- **`with_sources`** · `WD_TS_WITH_SOURCES` · default `False`

  Name the files a result was read from (`result.sources`), see
  [the files an answer was read from](restapi/values.md#the-files-an-answer-was-read-from). The REST API takes it from
  the request alone, not from the variable.

### Which stations count

- **`min_coverage`** · `WD_TS_MIN_COVERAGE` · default `None`

  Leave out a station with less than this share of the readings of the window (0 to 1). `None` and `0` leave out none,
  and a `0` given with a request turns off a `WD_TS_MIN_COVERAGE` of the server. The readings of a window of daily or
  finer data are those its steps hold at the place in the step the station's values sit at: daily values stamped at
  06:00 UTC, in a window from 05:00 of 1 June to 05:00 of 5 June, are the four of 1 to 4 June. Where that place varies,
  a step the window may or may not hold counts as expected.

- **`min_coverage_by`** · `WD_TS_MIN_COVERAGE_BY` · default `"min"`

  Which parameter's share counts: `"min"`, `"mean"`, `"max"`. Without `min_coverage` it does nothing.

- **`station_end_tolerance_days`** · `WD_TS_STATION_END_TOLERANCE_DAYS` · default `None`

  Days a station still counts after its listed end.

<details>
<summary>How gaps and the end of a station are counted</summary>

- The share is the readings a station delivered of those the requested window can hold. Without a window, it is
  measured over the station's own series. `drop_nulls` does not change which stations are skipped.
- `dwd/mosmix` gives some elements only at some hours. A station is measured against its own rhythm there: `TX` at
  18 UTC only is complete when each of these values is there. An element a station never gives counts as empty, so with
  `min_coverage_by="min"` the station is left out, see [the elements](../data/provider/dwd/mosmix/elements/index.md).
- A source publishes the end of a station with some delay. With `None`, a station still counts two days after that end
  (62 days for monthly data, 732 for annual). `0` compares exactly; the largest value is 3660. The start is always
  compared exactly. The buffer applies to `filter_by_name`, to the station lists of the command line, REST API and
  MCP, and to the stations of `interpolate` and `summarize`.

</details>

### Quality checks

- **`plausibility`** · `WD_TS_PLAUSIBILITY` · default per check

  What a check does with an implausible value.

- **`value_limits`** · `WD_TS_VALUE_LIMITS` · default `{}`

  Your own lowest and highest value of a parameter.

```python
Options(plausibility={"range": "soft"})
Options(value_limits={"temperature_air_mean_2m": (-30, 45)})
```

<details>
<summary>Modes and bounds</summary>

- A check in mode `hard` removes the value (the check `floor` sets it to 0.0) and keeps the number in
  `quality_flags`; `soft` keeps the value and flags it. An interpolation and a summary leave a flagged value out in
  either mode, but use the 0.0 of a `hard` `floor`.
- `plausibility="soft"` sets every check. One check is `Options(plausibility={"range": "soft"})`,
  `WD_TS_PLAUSIBILITY__RANGE=soft`, `--plausibility-range=soft` or `&plausibility_range=soft`. A check you do not name
  keeps its mode.
- The checks and their default modes are under [Quality flags and checks](python-api/read.md#quality-flags-and-checks),
  their rules under [How each check judges](../data/plausibility/judging.md).
- A forecast network (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) is only flagged, except by the
  checks `floor` and `limits`.
- `value_limits` are the bounds that the check `limits` judges by: `plausibility_limits` sets its mode, and a value
  outside is flagged `rejected:limits`.
- A bound of `value_limits` is in the unit the values come back in; one of the two may be `None`. A key is a parameter name
  or `resolution/dataset/parameter`. In the environment it is JSON:
  `WD_TS_VALUE_LIMITS='{"temperature_air_mean_2m": [-30, 45]}'`. See [your own bounds](../data/plausibility.md#bounds-of-your-own-limits).

</details>

### Interpolation and summary

These apply to `interpolate` and `summarize` only, see [Interpolation & Summary](interpolation.md). Distances are in km.

The names are the same in Python, on the REST API and, written with dashes, on the command line
(`--estimate-nearby-radius`).

- **`estimate_radius_smooth`** · `WD_TS_ESTIMATE_RADIUS_SMOOTH` · default `40.0`

  Farthest station for smooth values such as temperature.

- **`estimate_radius_patchy`** · `WD_TS_ESTIMATE_RADIUS_PATCHY` · default `20.0`

  The same for patchy values such as precipitation, at hourly data.

- **`estimate_radius`** · `WD_TS_ESTIMATE_RADIUS` · default `{}`

  The distance of one parameter, used as given: `{"precipitation_amount": 25}`.

- **`estimate_radius_factors`** · `WD_TS_ESTIMATE_RADIUS_FACTORS` · default `{}`

  How the patchy distance grows with the resolution, such as `{"10_minutes": 1.0}` (environment and Python only).

- **`estimate_nearby_radius`** · `WD_TS_ESTIMATE_NEARBY_RADIUS` · default `1.0`

  A station this near is taken as it is (`interpolate` only).

On the command line and the REST API, the options of the first three groups belong to `values`. `interpolate` and
`summarize` take only `humanize`, `convert_units` and `unit_targets` of them, and `stations` only
`station_end_tolerance_days`. `statistics` takes `value_limits` and `plausibility` of them. In Python and the environment, `value_limits`, `plausibility`, `min_coverage` and
`station_end_tolerance_days` act on an interpolation and a summary as well.

## Renamed options

From 0.211.0 these options have new names, the same in Python, the environment, on the REST API and on the command
line. No setting was renamed.

| Old name | New name |
| --- | --- |
| `geo_station_distance_homogeneous` | `estimate_radius_smooth` |
| `geo_station_distance_heterogeneous` | `estimate_radius_patchy` |
| `geo_station_distance` | `estimate_radius` |
| `geo_station_distance_resolution_factors` | `estimate_radius_factors` |
| `geo_use_nearby_station_distance` | `estimate_nearby_radius` |
| `skip_empty` with `skip_threshold` | `min_coverage` |
| `skip_criteria` | `min_coverage_by` |
| `limits` | `value_limits` |
| `station_window_end_buffer` | `station_end_tolerance_days` |

- The REST API and the command line wrote the distances with `interpolation_` or `summary_` instead of `geo_`, and
  `geo_use_nearby_station_distance` without it. All take the new name.
- `skip_empty=true` is `min_coverage=0.95`, or the `skip_threshold` you gave. `skip_empty=false` and a
  `skip_threshold` without `skip_empty` did nothing: leave them out. Not so on a server that turned
  `skip_empty` on in its environment: a threshold alone did apply there, and is now `min_coverage`.
- Where the server sets `WD_TS_MIN_COVERAGE`, `skip_empty=false` switched it off: `min_coverage=0` does that now.
- Python, the command line and the MCP tools refuse an old name and say what to write.
- The REST API still takes an old name until 1.0.0, and the answer says so in a `deprecated-option` warning.
- An old `WD_TS_*` variable is ignored, with a warning that names the new one.

## Settings

In the environment, a setting is `WD_` and its name in capitals.

### Cache and downloads

More about each on [Cache and downloads](settings/cache.md).

- **`cache_disable`** · `WD_CACHE_DISABLE` · default `False`

  Switch the cache off.

- **`cache_dir`** · `WD_CACHE_DIR` · default per system

  Where downloaded files are kept.

- **`cache_max_bytes`** · `WD_CACHE_MAX_BYTES` · default `0`

  The size of the cache, such as `5GiB`; `0` for no limit (Docker image: `5GiB`).

- **`max_download_bytes`** · `WD_MAX_DOWNLOAD_BYTES` · default 256 MiB

  The largest single file that is downloaded.

- **`fetch_ahead`** · `WD_FETCH_AHEAD` · default `4`

  Files of the next stations fetched while one is read (0 to 8).

### Progress

- **`progress`** · `WD_PROGRESS` · default `False`

  Show a progress bar on stderr while a request is read, in scripts and notebooks. The command line shows its own
  in a terminal ([Logging](cli.md#logging)); the REST API and the MCP server never show one.

### Network

- **`fsspec_client_kwargs`** · `WD_FSSPEC_CLIENT_KWARGS` · default User-Agent, `timeout` 30

  Proxy, headers and timeout of the HTTP client.

- **`use_certifi`** · `WD_USE_CERTIFI` · default `False`

  Use the certificates of certifi instead of the system's.

### Keys

A key is kept secret and never printed. The page of a provider says where to get it.

- **`auth.aemet`** · `WD_AUTH__AEMET` · no default

  Key for [AEMET](../data/provider/aemet/index.md) (Spain).

- **`auth.knmi_edr`** · `WD_AUTH__KNMI_EDR` · no default

  Key of the EDR API of [KNMI](../data/provider/knmi/index.md) (Netherlands).

- **`auth.metno_frost`** · `WD_AUTH__METNO_FROST` · no default

  Client id of [MET Norway's Frost](../data/provider/metno/frost/index.md), such as `<client_id>`; a secret is not needed.

- **`auth.ceda`** · `WD_AUTH__CEDA` · no default

  `<username>:<password>` of CEDA, for the [Met Office archive](../data/provider/metoffice/observation/index.md).

`auth.aemet` is read in Python as `Settings().auth.aemet`, and given as `Settings(auth={"aemet": "..."})`.
`wetterdienst auth --provider=aemet --network=observation` says whether a key is accepted.

### Server limits

These hold the REST API and the MCP tools, not the library and the command line. A request that is too large is
refused with a message that says how to narrow it; one that meets a busy server waits or gets a 503; one that takes
too long gets a 504. `0` switches a limit off. See
[Limits](restapi/limits.md) and [Run it for others](restapi/running.md).

- **`restapi_max_stations`** · `WD_RESTAPI_MAX_STATIONS` · default `100`

  Stations one request may read.

- **`restapi_max_rows`** · `WD_RESTAPI_MAX_ROWS` · default `500000`

  Rows of an answer sent in one piece.

- **`restapi_max_rows_in_flight`** · `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` · default `500000`

  Rows of all answers being built at once.

- **`restapi_max_stream_rows`** · `WD_RESTAPI_MAX_STREAM_ROWS` · default `10000000`

  Rows of a streamed answer.

- **`restapi_max_files`** · `WD_RESTAPI_MAX_FILES` · default `1000`

  Files one request asks a data provider for.

- **`restapi_max_groups`** · `WD_RESTAPI_MAX_GROUPS` · default `50000`

  Groups of an answer of `statistics`.

- **`restapi_max_concurrent`** · `WD_RESTAPI_MAX_CONCURRENT` · default `20`

  Requests worked on at once.

- **`restapi_host_breaker`** · `WD_RESTAPI_HOST_BREAKER` · default `True`

  After two failed connections (refused, or not accepted within the client timeout) begun a second or more apart, a
  provider's host is not asked for 30 seconds: requests that need it fail at once, with the 503 or 504 they would have
  had. Then one connection tries it again, and the others wait for it during its first 2 seconds. An answer with any
  status, a 429 or a slow one does not count.

  The same holds for a host that takes the connection and never answers: no response header within the whole client
  timeout (25 seconds at the least) for two different addresses, the second asked within 90 seconds of the first
  failing, and no answer from it meanwhile. One address asked again never counts, nor does a body that stops half way.

  After the pause one request tries the host, and the others fail at once until it is answered or given up. If it gets
  no answer the host is paused again, unless it asked the same address as the last one noted. Requests already waiting
  are not cut short; a second attempt not yet begun is refused.

  The REST API and the MCP tools only; the library and the command line always ask.

- **`restapi_timeout`** · `WD_RESTAPI_TIMEOUT` · default `60.0`

  Seconds until an answer must begin.

- **`restapi_stall_timeout`** · `WD_RESTAPI_STALL_TIMEOUT` · default `600.0`

  Seconds a client may read nothing before it is cut off.

- **`restapi_allowed_hosts`** · `WD_RESTAPI_ALLOWED_HOSTS` · no default

  `Host` names the server answers to, comma-separated.

- **`restapi_plotting`** · `WD_RESTAPI_PLOTTING` · default `False`

  Allow [charts](restapi/charts.md) over the REST API.

- **`restapi_metrics_listen`** · `WD_RESTAPI_METRICS_LISTEN` · no default

  `host:port` of the [usage metrics](metrics.md).

<details>
<summary>Where the old sections went</summary>

#### Overview

The top of this page: [setting or option](#settings-and-options).

#### Python

[Change one for a request](#change-one-for-a-request) and [Proxy and certificates](settings/cache.md#proxy-and-certificates).

#### Large files

[Large files](settings/cache.md#large-files).

#### Cache size

[Cache size](settings/cache.md#cache-size).

#### Files that cannot be read

[Files that cannot be read](settings/cache.md#files-that-cannot-be-read).

#### Options in Python

[Change one for a request](#change-one-for-a-request).

</details>

```{toctree}
:hidden:

Cache and downloads <settings/cache.md>
```
