# KNMI

The Royal Netherlands Meteorological Institute (KNMI) publishes observations through its Data Platform.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Netherlands |
| API key | needed, set as `WD_AUTH__KNMI_EDR` |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | © KNMI |
| In a request | `provider="knmi"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 at De Bilt (station `06260`), with your key in `WD_AUTH__KNMI_EDR`:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.knmi.observation import KnmiObservationRequest

request = KnmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("06260").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=knmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=06260 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=knmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=06260" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "knmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "06260",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Key:** a free EDR API key is needed; a key of KNMI's Open Data API is refused.
- **Quota:** 1,000 requests an hour for a registered key.
- **Keys are personal** and are not to be shared ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Royal Netherlands Meteorological Institute (Koninklijk Nederlands Meteorologisch
Instituut)

#### Overview

KNMI publishes observations from the Dutch weather station network through its Data
Platform, covering 10-minute, hourly, daily, monthly and annual resolution. Access requires a free EDR API key,
which you can request at
[developer.dataplatform.knmi.nl](https://developer.dataplatform.knmi.nl/) (a key of the platform's EDR API, which the
library reads) and provide via the `WD_AUTH__KNMI_EDR` environment variable (or
`Settings(auth={"knmi_edr": "<api_key>"})`); see [the observation page](observation/index.md#the-key). A key of the Open
Data API, which the former `auth.knmi` setting held until 0.186.0, is refused by the API, and the old setting is
ignored with a warning.

</details>

## License

KNMI data is published as open data through the
[KNMI Data Platform](https://dataplatform.knmi.nl/), where each of the five datasets read here
(10-minute, hourly, daily, monthly and annual in-situ observations) lists its licence as
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

<details>
<summary>The terms in detail</summary>

The platform's [fair use policy](https://developer.dataplatform.knmi.nl/fair-use) (read 2026-11-06) asks of a caller:

- "Accounts and keys are personal. They are meant to be used by you or by your organisation for your own applications,
  and should not be shared with, resold to, or distributed to third parties." "Do not create multiple accounts to obtain
  more quota or a higher rate limit."
- "If you want to serve KDP data to your own users, proxy the requests through your own backend, keep the key there, and
  add caching in your backend." "Never embed an API key in a public web client".
- "Every API key has a rate limit and an hourly quota"; on a 429, wait and back off, and "Never retry immediately in a
  tight loop". The [Open Data API](https://developer.dataplatform.knmi.nl/open-data-api) page gives a registered key 200
  requests a second and 1000 an hour. A shared anonymous key exists for unauthenticated clients, whose limits "are shared
  with all other anonymous users" and which "expires yearly"; the library does not use it.
- "Do not poll excessively" (use the Notification Service), "Do not download files you already have", and "To download a
  complete dataset, request a dataset bulk key": "Re-downloading a complete dataset because it is easier than archiving
  it locally is not fair use".

The same policy asks you to "Credit KNMI as the source, for example with 'Source: KNMI' and a link to the dataset", to
"Make clear when you show data that you derived or modified yourself", and to "Send a descriptive User-Agent header that
identifies your application, and, if possible, how to reach you"; the library's User-Agent names the application and
carries no contact. It also names "Distributed downloading of the same data from many clients" and rotating "accounts,
keys, or IP addresses" as abuse. The `attribution` of an answer is "© KNMI".

What this means for wetterdienst (our reading, not KNMI's): the library sends your key from your machine and keeps what
it downloads for 12 hours (5 minutes for the last 6), so a repeated query is not a repeated download. A server that holds a key and answers
other people's queries is the proxy with a cache that KNMI describes for "your own users"; whether an open server that
anyone can reach, with no account of its own, is within "your own applications" the policy does not say. A long
window of one station is a few requests of the EDR API, whose quota is 1,000 an hour (a year of hourly values is one
request, ten years of 10-minute values 120; a query of more than 1,000 is refused before it starts), where the files it replaced took one for each time step. Nothing is read
from a bulk dataset. Whether a shared instance is within the policy was put to KNMI in November 2026 and no
answer has come yet; see [what it does with the data](../data-use.md#keys-and-credentials).

</details>

```{toctree}
:hidden:

observation/index.md
```
