# LHMT

The Lithuanian Hydrometeorological Service (LHMT) publishes the hourly observations of its stations through `api.meteo.lt`.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Lithuania |
| API key | not needed |
| Licence | [CC-BY-SA-4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Credit line | Lietuvos hidrometeorologijos tarnyba (LHMT) |
| In a request | `provider="lhmt"` and a `network` |

<!-- /facts -->

## A first request

The hourly air temperature of the first week of July 2024 in Vilnius (station `vilniaus-ams`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.lhmt.observation import LhmtObservationRequest

request = LhmtObservationRequest(
    parameters=[
        "hourly/data/temperature_air_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("vilniaus-ams").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=lhmt \
  --network=observation \
  --parameters=hourly/data/temperature_air_2m \
  --stations=vilniaus-ams \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=lhmt" \
  -d "network=observation" \
  -d "parameters=hourly/data/temperature_air_2m" \
  -d "stations=vilniaus-ams" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "lhmt",
  "network": "observation",
  "parameters": "hourly/data/temperature_air_2m",
  "stations": "vilniaus-ams",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Share alike:** CC BY-SA 4.0.
- **Limits:** 180 requests a minute and 20,000 a day from one address. Wetterdienst keeps the first one
  ([below](#requests-a-minute)).

## Requests a minute

A request is one file, a station's day, so a year of one station is 365 of them. A process sends at most 180 in any
minute (61 seconds, to leave room for the way there) and waits, with a warning in the log, for the next. What the cache
holds is no request and costs no wait.

| Files the cache does not hold | Takes at least |
| --- | --- |
| up to 180 | no minimum |
| 365 | 2 minutes |
| 1,000 | 5 minutes |

The [REST API](../../../usage/restapi/running.md) and the MCP server answer a request whose answer is one body and takes
longer than their timeout (60 seconds unless set) with a 504, and stop asking. The 504 names the provider waited for and
its limit. The wait comes in the middle of a station, so for several stations there may be no [answer in
part](../../../usage/restapi/limits.md#an-answer-in-part). A `csv` or `ndjson` answer over REST is streamed once its
first station is read, and then holds the timeout between two stations only: it can go on past it. It is a 504 where the
first or only station waits longer than the timeout, and breaks off where a later one does (NDJSON with an `error`
line). With `sort` or `first` it counts as one body. What was read of days that ended more than six hours ago is cached
for good, so the same request again gets further; a shorter `timestamp` window gets there at once. Such a day that the
API answers without observations is kept for a day, then asked for again. Where that fails (not for a limit), the
request answers it without observations, with a warning in the log. A day without a file is not cached: it is asked for, and counted, every time, so a window of more than 180 such days, as before the record
begins, does not get further by repeating it.

Each process counts for itself: several processes behind one address together can ask more than the limit, and so can
other programs at that address. The 20,000 requests a day are not counted. A 429 that comes anyway is a
`ProviderRateLimitError` (REST: 503 `upstream-quota-exhausted`), as before.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Lietuvos hidrometeorologijos tarnyba (Lithuanian Hydrometeorological Service)

#### Overview

LHMT publishes hourly observations from the Lithuanian station network through the key-less
`api.meteo.lt` JSON REST API. No authentication is required.

</details>

## License

LHMT data is provided as open data through [api.meteo.lt](https://api.meteo.lt/), "unless stated
otherwise" under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), which asks for the source
(the Lithuanian Hydrometeorological Service) to be named and for derived data to be shared alike.

<details>
<summary>The terms in detail</summary>

The conditions of use on the [portal](https://api.meteo.lt/) (Lithuanian, read 2026-11-06; translated by us) also say
the data may be used "only for lawful and defined purposes", are given "as they are, without any guarantees", and that
"when publishing, reproducing or otherwise using the data, it is necessary to state that the source of the data is the
Service. If the source of the data is not stated, access to the data may be ended." They limit the requests: "The number
of requests from one IP address is limited to 180 requests per minute. Please do not generate more than 20,000 requests
per day from one IP address, because if the stated limit is exceeded your IP address may be blocked without warning."
The limit is per address, so an instance that answers many callers counts as one.

</details>

```{toctree}
:hidden:

observation/index.md
```
