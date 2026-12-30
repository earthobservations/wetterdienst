# HungaroMet

HungaroMet, the Hungarian Meteorological Service, publishes the observations of its stations as files in an open repository.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Hungary |
| API key | not needed |
| Licence | [HungaroMet Meteorological Data Repository terms of use](https://odp.met.hu/ODP_General_Term_of_Use.pdf) |
| Credit line | Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt., own processing. |
| In a request | `provider="hungaromet"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 in Budapest (station `44121`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest

request = HungaroMetObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("44121").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=hungaromet \
  --network=observation \
  --parameters=daily/data/temperature_air_mean \
  --stations=44121 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=hungaromet" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean" \
  -d "stations=44121" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "hungaromet",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean",
  "stations": "44121",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Raw data:** entries may be incomplete or late.
- **Terms:** name the source, and read the [terms](#license) before changing the data.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

HungaroMet Nonprofit Zrt., the Hungarian Meteorological Service

#### Overview

HungaroMet publishes the observations of its stations in the Meteorological Data Repository
([odp.met.hu](https://odp.met.hu/)) as files on a key-less server: no authentication is required, and there is no API,
only a zip archive of a CSV for each station, product and period, and a list of the stations. This provider reads the
automatic stations (10 minutes, hourly, daily and monthly), the 10-minute wind of the wind stations and the daily
precipitation of the rain stations. The repository holds more (homogenised series, lightning, radar, forecasts,
warnings, aviation products), which is not read here.

</details>

<details>
<summary>The update date of an answer</summary>

#### Update date

The server answers a `Last-Modified` header for each archive, which the `data_updated_at` of the
[`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer carries (the latest of the archives read).

</details>

## License

The use of the repository is bound by its
[general terms of use](https://odp.met.hu/ODP_General_Term_of_Use.pdf) (English, read 2026-12-21), which name no
[SPDX](https://spdx.org/licenses/) licence, so the response metadata of the REST API has `license.spdx_id: null` with that
name and address. They ask for the source to be cited accurately and for HungaroMet's written consent to a change of the
data.

<details>
<summary>The terms in detail</summary>

HungaroMet gave this project that consent in writing: the data may be used under the terms on
[www.met.hu](https://www.met.hu/) and in the general terms of the repository, if the source is cited accurately and a
change is said to be one. The wording HungaroMet suggests, and that is the `attribution` of the metadata, is

> Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt., own processing.

for data that this library has processed (it converts units and combines files, see below); for data used without any
change HungaroMet suggests the same line without "own processing", and "own elements added" for values derived from
forecasts and assigned to settlements. Anyone who changes the data further (a daily value of their own from the hourly
ones, a correction, a derived series) is not covered by the consent given to this project: check the terms, or ask
HungaroMet, and say in the credit line that the data has been adjusted.

HungaroMet adds, in the permission and on its pages, that

- the data in the repository is **raw data**: entries may be incomplete or late, and HungaroMet cannot guarantee that the
  repository is available all the time;
- the user uses the data **at their own risk**, and HungaroMet takes no liability for errors or damages that come from
  its use, further processing or interpretation, or from the published data, analyses and forecasts.

The terms state no limit on the number of requests. The reader is gentle with the server all the same: it reads one list
of stations and the listing of the directories it needs, and then the archives of the stations asked for, for the periods
that reach into the window and no others; the `tar` of 1.1 GB of the hourly historical directory is never read.

</details>

```{toctree}
:hidden:

observation/index.md
```
