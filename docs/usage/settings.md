---
file_format: mystnb
kernelspec:
  name: python3
---

# Settings and options

There are two kinds of configuration:

- A **setting** (`Settings`) belongs to the installation: cache, network, keys, the limits of a server.
- An **option** (`Options`) belongs to one request: the shape and units of the answer, and how far a station may be.

Everything has a default, so you only name what you want to change.

## Change one for a request

Daily values of Dresden-Klotzsche, one column per parameter, the temperature in °F:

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
    "timestamp",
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

| Where | A setting | An option |
| --- | --- | --- |
| Python | `settings=Settings(cache_disable=True)` | `options=Options(shape="wide")` |
| Environment | `WD_CACHE_DISABLE=true` | `WD_TS_SHAPE=wide` |
| File `.env` | the same lines | the same lines |
| Command line | environment only | `--shape=wide` |
| REST API | environment of the server only | `&shape=wide` |

What a request names wins over the environment, the environment over `.env`, and `.env` over the default. `.env` is
read from the folder the process is started in. A misspelt variable is ignored; a misspelt keyword, such as
`Settings(cache_disabled=True)`, is an error. So is a value that is out of range.

<details>
<summary>Nested names, dictionaries and copies</summary>

- `__` names one entry of a dictionary or a group: `WD_AUTH__KNMI_EDR`, `WD_TS_UNIT_TARGETS__TEMPERATURE`. A whole
  dictionary is written as JSON: `WD_TS_UNIT_TARGETS={"temperature": "degree_fahrenheit"}`.
- A dict in Python, `options={"unit_targets": {...}}`, replaces what the environment set for that option.
  `Options(unit_targets={...})` adds to it, entry by entry.
- On the command line and the REST API, a dictionary adds to the environment's in the same way.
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
| leave out stations with many gaps | `skip_empty=True` |
| reach further when interpolating | `geo_station_distance_*`, see [Interpolation](#interpolation-and-summary) |

## Options

In the environment, an option is `WD_TS_` and its name in capitals.

### Shape and units

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `shape` | `WD_TS_SHAPE` | `"long"` | `"long"`: a row per value. `"wide"`: a column per parameter |
| `humanize` | `WD_TS_HUMANIZE` | `True` | readable parameter names instead of the source's codes |
| `convert_units` | `WD_TS_CONVERT_UNITS` | `True` | convert to common units instead of the source's |
| `unit_targets` | `WD_TS_UNIT_TARGETS` | `{}` | the unit of a quantity, such as `{"speed": "knots"}` |
| `drop_nulls` | `WD_TS_DROP_NULLS` | `True` | leave out empty values (`shape="long"` only) |

### Which stations count

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `skip_empty` | `WD_TS_SKIP_EMPTY` | `False` | leave out a station with too many gaps |
| `skip_threshold` | `WD_TS_SKIP_THRESHOLD` | `0.95` | the share of readings a station must have |
| `skip_criteria` | `WD_TS_SKIP_CRITERIA` | `"min"` | which parameter's share counts: `"min"`, `"mean"`, `"max"` |
| `station_window_end_buffer` | `WD_TS_STATION_WINDOW_END_BUFFER` | `None` | days a station still counts after its listed end |

<details>
<summary>How gaps and the end of a station are counted</summary>

- The share is the readings a station delivered of those the requested window can hold. Without a window, it is
  measured over the station's own series. `drop_nulls` does not change which stations are skipped.
- `dwd/mosmix` gives some elements only at some hours. A station is measured against its own rhythm there: `TX` at
  18 UTC only is complete when each of these values is there. An element a station never gives counts as empty, so with
  `skip_criteria="min"` the station is left out, see [the elements](../data/provider/dwd/mosmix/elements/index.md).
- A source publishes the end of a station with some delay. With `None`, a station still counts two days after that end
  (62 days for monthly data, 732 for annual). `0` compares exactly; the largest value is 3660. The start is always
  compared exactly. The buffer applies to `filter_by_name`, to the station lists of the command line, REST API and
  MCP, and to the stations of `interpolate` and `summarize`.

</details>

### Quality checks

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `plausibility` | `WD_TS_PLAUSIBILITY` | per check | what a check does with an implausible value |
| `limits` | `WD_TS_LIMITS` | `{}` | your own lowest and highest value of a parameter |

```python
Options(plausibility={"range": "soft"})
Options(limits={"temperature_air_mean_2m": (-30, 45)})
```

<details>
<summary>Modes and bounds</summary>

- A check in mode `hard` removes the value and keeps the number in `quality_flags`; `soft` keeps it and flags it.
  `plausibility="soft"` sets every check, `WD_TS_PLAUSIBILITY__RANGE=soft` one. A check you do not name keeps its mode.
- The checks and their default modes are under [Quality flags and checks](python-api/read.md#quality-flags-and-checks),
  their rules under [Plausibility checks](../data/plausibility.md).
- A forecast network (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) is only flagged, except by the
  checks `floor` and `limits`.
- A bound of `limits` is in the unit the values come back in; one of the two may be `None`. A key is a parameter name
  or `resolution/dataset/parameter`. In the environment it is JSON:
  `WD_TS_LIMITS={"temperature_air_mean_2m": [-30, 45]}`. See [your own bounds](../data/plausibility.md#bounds-of-your-own-limits).

</details>

### Interpolation and summary

These apply to `interpolate` and `summarize` only, see [Interpolation & Summary](interpolation.md). Distances are in km.

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `geo_station_distance_homogeneous` | `WD_TS_GEO_STATION_DISTANCE_HOMOGENEOUS` | `40.0` | farthest station for smooth values such as temperature |
| `geo_station_distance_heterogeneous` | `WD_TS_GEO_STATION_DISTANCE_HETEROGENEOUS` | `20.0` | the same for patchy values such as precipitation, at hourly data |
| `geo_station_distance` | `WD_TS_GEO_STATION_DISTANCE` | `{}` | the distance of one parameter, used as given |
| `geo_station_distance_resolution_factors` | `WD_TS_GEO_STATION_DISTANCE_RESOLUTION_FACTORS` | `{}` | how the patchy distance grows with the resolution |
| `geo_use_nearby_station_distance` | `WD_TS_GEO_USE_NEARBY_STATION_DISTANCE` | `1.0` | a station this near is taken as it is (`interpolate`) |
| `geo_num_additional_stations` | `WD_TS_GEO_NUM_ADDITIONAL_STATIONS` | `3` | stations still read after one adds too little |
| `geo_min_gain_of_value_pairs` | `WD_TS_GEO_MIN_GAIN_OF_VALUE_PAIRS` | `0.1` | the share of new timestamps below which a station adds too little |

On the command line and the REST API, some of these have other names:

| Option | Name of `interpolate` | Name of `summarize` |
| --- | --- | --- |
| `geo_station_distance` | `interpolation_station_distance` | `summary_station_distance` |
| `geo_station_distance_homogeneous` | `interpolation_station_distance_homogeneous` | `summary_station_distance_homogeneous` |
| `geo_station_distance_heterogeneous` | `interpolation_station_distance_heterogeneous` | `summary_station_distance_heterogeneous` |
| `geo_use_nearby_station_distance` | `use_nearby_station_distance` | none |
| `geo_num_additional_stations` | `num_additional_stations` | `num_additional_stations` |
| `geo_min_gain_of_value_pairs` | `min_gain_of_value_pairs` | `min_gain_of_value_pairs` |
| `geo_station_distance_resolution_factors` | environment only | environment only |

On the command line write dashes: `--use-nearby-station-distance`. The other options above are for `values`;
`interpolate` and `summarize` also take `humanize`, `convert_units` and `unit_targets`, and `stations` takes
`station_window_end_buffer`.

## Settings

In the environment, a setting is `WD_` and its name in capitals.

### Cache and downloads

More about each on [Cache and downloads](settings/cache.md).

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `cache_disable` | `WD_CACHE_DISABLE` | `False` | switch the cache off |
| `cache_dir` | `WD_CACHE_DIR` | per system | where downloaded files are kept |
| `cache_max_bytes` | `WD_CACHE_MAX_BYTES` | `0` | the size of the cache, such as `5GiB`; `0` for no limit (Docker image: `5GiB`) |
| `max_download_bytes` | `WD_MAX_DOWNLOAD_BYTES` | 256 MiB | the largest single file that is downloaded |
| `fetch_ahead` | `WD_FETCH_AHEAD` | `4` | files of the next stations fetched while one is read (0 to 8) |

### Network

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `fsspec_client_kwargs` | `WD_FSSPEC_CLIENT_KWARGS` | User-Agent, `timeout` 30 | proxy, headers and timeout of the HTTP client |
| `use_certifi` | `WD_USE_CERTIFI` | `False` | use the certificates of certifi instead of the system's |

### Keys

A key is kept secret and never printed. The page of a provider says where to get it.

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `auth.aemet` | `WD_AUTH__AEMET` | none | key for [AEMET](../data/provider/aemet/index.md) (Spain) |
| `auth.knmi_edr` | `WD_AUTH__KNMI_EDR` | none | key of the EDR API of [KNMI](../data/provider/knmi/index.md) (Netherlands) |
| `auth.metno_frost` | `WD_AUTH__METNO_FROST` | none | id and secret for [MET Norway](../data/provider/metno/index.md) |
| `auth.ceda` | `WD_AUTH__CEDA` | none | account for the [Met Office](../data/provider/metoffice/index.md) archive |

`auth.aemet` is read in Python as `Settings().auth.aemet`, and given as `Settings(auth={"aemet": "..."})`.
`wetterdienst auth --provider=aemet --network=observation` says whether a key is accepted.

### Server limits

These hold the REST API and the MCP tools, not the library and the command line. A request that would pass one is
refused with a message that says how to narrow it; `0` switches a limit off. See
[Limits](restapi/limits.md) and [Run it for others](restapi/running.md).

| Name | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `restapi_max_stations` | `WD_RESTAPI_MAX_STATIONS` | `100` | stations one request may read |
| `restapi_max_rows` | `WD_RESTAPI_MAX_ROWS` | `500000` | rows of an answer sent in one piece |
| `restapi_max_rows_in_flight` | `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` | `500000` | rows of all answers being built at once |
| `restapi_max_stream_rows` | `WD_RESTAPI_MAX_STREAM_ROWS` | `10000000` | rows of a streamed answer |
| `restapi_max_groups` | `WD_RESTAPI_MAX_GROUPS` | `50000` | groups of an answer of `statistics` |
| `restapi_max_concurrent` | `WD_RESTAPI_MAX_CONCURRENT` | `20` | requests worked on at once |
| `restapi_timeout` | `WD_RESTAPI_TIMEOUT` | `60.0` | seconds until an answer must begin |
| `restapi_stall_timeout` | `WD_RESTAPI_STALL_TIMEOUT` | `600.0` | seconds a client may read nothing before it is cut off |
| `restapi_allowed_hosts` | `WD_RESTAPI_ALLOWED_HOSTS` | none | `Host` names the server answers to, comma-separated |
| `restapi_plotting` | `WD_RESTAPI_PLOTTING` | `False` | allow [charts](restapi/charts.md) over the REST API |
| `restapi_metrics_listen` | `WD_RESTAPI_METRICS_LISTEN` | none | `host:port` of the [usage metrics](metrics.md) |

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
