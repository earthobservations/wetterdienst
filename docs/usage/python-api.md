---
file_format: mystnb
kernelspec:
  name: python3
---

# Python API

Read weather data into a [polars](https://pola.rs) frame. There is no server to run.

```bash
pip install wetterdienst
```

Python 3.11 or newer is needed. Data of the German Weather Service (DWD) needs no account; some other providers need
a key. Some features need an [extra](quickstart.md#installation).

## Your first request

The daily mean air temperature at Dresden-Klotzsche, station `01048`, on the first three days of 2020:

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m"],
    start="2020-01-01",
    end="2020-01-03",
)
stations = request.filter_by_station_id("01048")
values = stations.values().all()
values.df.select("timestamp", "value", "quality_flags")
```

Every request has the same three steps:

| Step | What you write | What you get |
| --- | --- | --- |
| What to read | `DwdObservationRequest(parameters=..., start=..., end=...)` | the request; nothing is downloaded yet |
| Which stations | `request.filter_by_station_id(...)` and the other [ways to select](python-api/select.md) | `stations.df`, one row per station and dataset |
| The data | `stations.values().all()` | `values.df`, one row per reading |

You do not know the station id? Search by name:

```{code-cell}
request.filter_by_name("Dresden-Klotzsche").df.select(
    "station_id", "name", "region"
)
```

## Name your parameters

`parameters` is a list. An entry is `"resolution/dataset"` for a whole dataset, or `"resolution/dataset/parameter"`
for one parameter:

```python
DwdObservationRequest(parameters=["daily/kl"])
DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_mean_2m",
        "daily/precipitation_more",
    ]
)
```

The other forms that are accepted:

| Form | Example |
| --- | --- |
| the source's own names | `["daily/kl/rsk"]` |
| `.` or `:` in place of `/` | `["daily.kl"]` |
| a tuple of the parts | `[("daily", "kl", "temperature_air_mean_2m")]` |
| the metadata model | `[DwdObservationMetadata.daily.kl]` |
| one entry without the list | `"daily/kl"` |

A source name that holds `/`, `.` or `:` itself, such as `climate_indices/kl`, can only be given as a tuple in a
list: `[("monthly", "climate_indices/kl")]`. Names match in any case.

To find the names, ask the request class: `DwdObservationRequest.discover()`, see
[Parameters of a network](python-api/request.md#parameters-of-a-network).

## Errors

A name the provider does not have raises `InvalidParameterError`, which names every such entry and the closest
match, and nothing is requested:

```python
# daily/klx not found in DwdObservationMetadata: 'klx'.
# Did you mean 'kl'? ...
# raises InvalidParameterError
DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"]
)
```

Pass `on_unknown="warn"` to have the unknown names logged and the others read. All errors of the library, and what to
catch, are on [Exceptions and offline use](python-api/exceptions.md). Problems that do not stop a request are
[warnings](warnings.md).

## Progress

A request that reads many stations can take a while. Switch a progress bar on to see how far it is:

```python
from wetterdienst import Settings
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m"], settings=Settings(progress=True)
)
```

The environment variable `WD_PROGRESS=true` does the same. The bar is written to stderr, in a notebook below the
cell, and is gone when the request is done. With `ipywidgets` installed, a notebook shows it as a widget.

Log messages are written above the bar where a `logging.StreamHandler` writes them to the console and was set up
before the request. Other handlers, such as Rich's, may break the bar's line.

## Read on

| Page | What it covers |
| --- | --- |
| [Build a request](python-api/request.md) | providers and networks, time windows, periods, discovering parameters |
| [Select by id, name or place](python-api/select.md) | select by id, name, place, region or box; the station columns |
| [Read the data](python-api/read.md) | read station by station, quality flags, filter rows, statistics |
| [Results and formats](python-api/results.md) | frames, JSON, CSV, GeoJSON, charts, files and databases |
| [Exceptions and offline use](python-api/exceptions.md) | error classes, warnings, cache, proxy |

Words such as provider, network and dataset are explained in [Concepts](concepts.md). Settings of the installation
and options of a request are on [Settings](settings.md). Longer programs are in the
[examples](https://github.com/earthobservations/wetterdienst/tree/main/examples) folder.

<details>
<summary>Where the old sections went</summary>

#### Introduction

The library is read from the top of this page; [Concepts](concepts.md) explains the words.

#### Available APIs

[Providers and networks](python-api/request.md#providers-and-networks).

#### Request arguments

[Name your parameters](#name-your-parameters) above, [time window](python-api/request.md#time-window) and [periods](python-api/request.md#periods).

#### Data

[Parameters of a network](python-api/request.md#parameters-of-a-network).

#### Stations

[Select by id, name or place](python-api/select.md).

#### all stations

[Select by id, name or place](python-api/select.md).

#### filter by station id

[By id](python-api/select.md#by-id).

#### filter by WMO number, WIGOS identifier or ICAO code

[Station columns](python-api/select.md#station-columns).

#### filter by region

[By region](python-api/select.md#by-region).

#### filter by name

[By name](python-api/select.md#by-name).

#### filter by distance

[By place](python-api/select.md#by-place).

#### filter by rank

[By place](python-api/select.md#by-place).

#### filter by bbox

[By place](python-api/select.md#by-place).

#### The ids of a station

[Station columns](python-api/select.md#station-columns).

#### Station columns of a provider

[Columns of a provider](python-api/select.md#columns-of-a-provider).

#### Values

[Read the data](python-api/read.md).

#### Quality flags

[Quality flags and checks](python-api/read.md#quality-flags-and-checks).

#### Plausibility checks

[Quality flags and checks](python-api/read.md#quality-flags-and-checks).

#### Results

[Results and formats](python-api/results.md).

#### Interpolation & Summary

[A point without a station](python-api/read.md#a-point-without-a-station).

#### Format

[Write it as text](python-api/results.md#write-it-as-text).

#### To Dict

[Write it as text](python-api/results.md#write-it-as-text).

#### To Json

[Write it as text](python-api/results.md#write-it-as-text).

#### To Ogc Feature Collection

[Write it as text](python-api/results.md#write-it-as-text).

#### To GeoJson

[Write it as text](python-api/results.md#write-it-as-text).

#### To CSV

[Write it as text](python-api/results.md#write-it-as-text).

#### Choose the rows

[Choose the rows](python-api/read.md#choose-the-rows).

#### Statistics

[Statistics](python-api/read.md#statistics).

#### Charts and images

[Charts and images](python-api/results.md#charts-and-images).

#### SQL

[SQL](python-api/results.md#sql).

#### Interpolation and summary at an elevation

[A point without a station](python-api/read.md#a-point-without-a-station).

#### Export

[Files and databases](python-api/results.md#files-and-databases).

#### Offline

[Offline](python-api/exceptions.md#offline).

#### Type checking

[Type checking](python-api/results.md#type-checking).

#### Caching

[Cache](python-api/exceptions.md#cache).

#### FSSPEC

[Proxy and certificates](python-api/exceptions.md#proxy-and-certificates).

</details>

```{toctree}
:hidden:

Build a request <python-api/request.md>
Select by id, name or place <python-api/select.md>
Read the data <python-api/read.md>
Results and formats <python-api/results.md>
Exceptions and offline use <python-api/exceptions.md>
```
