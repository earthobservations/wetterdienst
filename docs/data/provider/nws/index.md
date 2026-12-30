# NWS (National Weather Service)

The US National Weather Service (NWS) publishes recent observations of its weather stations through `api.weather.gov`.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | regional network, operated from United States Of America |
| API key | not needed |
| Licence | [Open data, free to use for any purpose (NWS API documentation)](https://www.weather.gov/documentation/services-web-api) |
| Credit line | none stated |
| In a request | `provider="nws"` and a `network` |

<!-- /facts -->

## A first request

The three stations nearest to New York's Central Park (values are asked with a date range of the last week):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.nws.observation import NwsObservationRequest

request = NwsObservationRequest(
    parameters=[
        "hourly/data/temperature_air_2m",
    ],
)
stations = request.filter_by_rank(latlon=(40.78, -73.97), rank=3)
print(stations.df.head(3))
```

**Command line**

```bash
wetterdienst stations \
  --provider=nws \
  --network=observation \
  --parameters=hourly/data/temperature_air_2m \
  --latitude=40.78 \
  --longitude=-73.97 \
  --rank=3
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=nws" \
  -d "network=observation" \
  -d "parameters=hourly/data/temperature_air_2m" \
  -d "latitude=40.78" \
  -d "longitude=-73.97" \
  -d "rank=3"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `stations`:

```json
{
  "provider": "nws",
  "network": "observation",
  "parameters": "hourly/data/temperature_air_2m",
  "latitude": 40.78,
  "longitude": -73.97,
  "rank": 3
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Only the last week** is served.
- **Rate limit:** not published; a 429 is an error ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

#### Overview

The data of this provider is read through the networks listed here.

</details>

## License

The NOAA NWS Observations cover recent data (last week) of the US and of the Marshall Islands, Micronesia and Palau, which the NWS also serves. The
[description](https://www.weather.gov/documentation/services-web-api) page
includes more information on the usage, references, qualities etc. It states that "all of the information
presented via the API is intended to be open data, free to use for any purpose".

<details>
<summary>The terms in detail</summary>

What the page asks of a caller (read 2026-11-06): "A User Agent is required to identify your application. This string
can be anything, and the more unique to your application the less likely it will be affected by a security event. If you
include contact information (website or email), we can contact you if your string is associated to a security event."
The rate limit "is not public information, but allows a generous amount for typical use", a request over it "will return
with an error, and may be retried after the limit clears (typically within 5 seconds)", and "Proxies are more likely to
reach the limit, whereas requests directly from clients are not likely." Wetterdienst sends the User-Agent
`wetterdienst/<version> (<system>)` and does not retry a 429, which is a `ProviderRateLimitError` with the wait NWS sent, else a minute. A server that answers many callers may be the kind of proxy the
page means: our reading is that the hosted instance can reach the limit where each of its users alone would not.

</details>

```{toctree}
:hidden:

observation/index.md
```
