# Geosphere

GeoSphere Austria, formerly ZAMG, publishes the historical observations of its stations through its data hub.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Austria |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | GeoSphere Austria |
| In a request | `provider="geosphere"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 in the centre of Vienna (station `5925`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.geosphere.observation import GeosphereObservationRequest

request = GeosphereObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_minmax_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("5925").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=geosphere \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_minmax_2m \
  --stations=5925 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=geosphere" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_minmax_2m" \
  -d "stations=5925" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "geosphere",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_minmax_2m",
  "stations": "5925",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Limits:** 5 requests a second and 240 an hour ([terms](#license)). A process of wetterdienst keeps the first, by
  waiting; the second it does not count.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

#### Overview

Previously: Zentralanstalt für Meteorologie und Geodynamik / Zentral Agency for Meteorology and Geodynamics

</details>

## License

GeoSphere Austria publishes the datasets read here under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (the licence is part of each dataset's metadata on the
[data hub](https://data.hub.geosphere.at/)), so GeoSphere Austria has to be credited as the source.
Check out [Geosphere Nutzungsbedingungen](https://data.hub.geosphere.at/about) for further information.

<details>
<summary>The terms in detail</summary>

What the API documentation asks of a caller (read 2026-11-06): "A users requests are limited to 5 requests per second
and 240 requests per hour", with the headers `x-ratelimit-remaining-hour` and `ratelimit-reset`, "The server responses
with status code 429 when the rate limit is exceeded"; a request may hold at most 1,000,000 values as JSON or CSV
(10,000,000 as NetCDF) ([request limit](https://dataset.api.hub.geosphere.at/v1/docs/user-guide/request-limit.html)).
The documentation does not say what "a user" is: where an instance answers many callers from one address, the 240
requests an hour are probably shared by all of them, which is a reading. "All data that is publicly accessible without
authentication is licensed under Creative Commons Attribution 4.0"
([license](https://dataset.api.hub.geosphere.at/v1/docs/)), and the data hub says the licence of each dataset is in its
metadata. Wetterdienst does not retry a 429, which is a `ProviderRateLimitError` with the wait the hub sent, else a minute.

</details>

```{toctree}
:hidden:

observation/index.md
```
