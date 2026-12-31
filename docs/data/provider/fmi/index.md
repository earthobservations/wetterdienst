# FMI

The Finnish Meteorological Institute (FMI) publishes the observations of its weather stations through an open web service.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Finland |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | © Finnish Meteorological Institute |
| In a request | `provider="fmi"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 at Helsinki Kaisaniemi (station `100971`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.fmi.observation import FmiObservationRequest

request = FmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("100971").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=fmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=100971 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=fmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=100971" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "fmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "100971",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Limits:** FMI limits the requests of a user ([terms](#license)). A process of wetterdienst sends at most 600 in 5
  minutes and waits for the next, which can take up to 5 minutes; an answer of the REST API or MCP server that waits
  past its timeout is a 504 or, where it is streamed, breaks off ([as for LHMT](../lhmt/index.md#requests-a-minute)). A
  request is at most 7 days of hourly or finer data of one station, so 600 are over 11 years.
- **Cache:** the answer for a week of hourly, or a year of daily, data that ended over 30 days ago is kept for a week,
  a newer one for 5 minutes. An older one without observations is not kept: FMI has sent such an answer for a week it
  had observations of. For the same reason a first answer without observations, within the station's operating period,
  is not kept either and is asked for once more after a second, until five windows of a request have stayed empty.
  Where that second request cannot be made, the request fails. FMI checks observations by hand some time after they are
  made
  ([metadata record](https://www.paikkatietohakemisto.fi/geonetwork/srv/api/records/bf238561-eb04-4c0b-b9dc-113fb5c6b3c4),
  in Finnish), so a correction can show up to a week late. A long request that runs out of time over REST or MCP
  usually gets further when it is made again, unless many of its files are newer or without observations. One year of
  all hourly parameters of one station takes about 55 MB in the cache, of daily ones about 1 MB.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Finnish Meteorological Institute (Ilmatieteen laitos)

#### Overview

FMI publishes observations from the Finnish weather station network through its open WFS
interface, covering hourly and daily resolution. No authentication is required.

</details>

## License

FMI open data is licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as FMI's
[open data licence](https://en.ilmatieteenlaitos.fi/open-data-licence) page states. FMI names no
wording for the credit; CC BY asks for appropriate credit, a link to the licence and a note of
changes.

<details>
<summary>The terms in detail</summary>

What the [open data manual](https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services) asks of a caller (read
2026-11-06): "User must accept Creative Commons license before using the open data service interfaces." and "Services
contain user specific request limitations: Download Service has limit of 20000 requests per day, View Service has limit
of 10000 requests per day, Download and View Services have combined limit of 600 requests per 5 minutes". The manual does
not say what a "user" is; where an instance answers many callers from one address they probably share these limits,
which is a reading. Wetterdienst reads the Download Service, with windows of at most 168 hours per request for the
sub-daily data, and caches an answer for five minutes or, once its window is over 30 days old, a week (one without
observations not at all).

</details>

```{toctree}
:hidden:

observation/index.md
```
