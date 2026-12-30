# IPMA

IPMA, the Portuguese Institute for Sea and Atmosphere, publishes the hourly observations of its automatic weather stations.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Portugal |
| API key | not needed |
| Licence | [IPMA open data: free use, reuse and redistribution with the source named](https://www.ipma.pt/pt/media/noticias/news.detail.jsp?y=2020&f=api-2020.html) |
| Credit line | Source: IPMA (Instituto Português do Mar e da Atmosfera) |
| In a request | `provider="ipma"` and a `network` |

<!-- /facts -->

## A first request

The three stations nearest to Lisbon (values are asked with a date range of the last day):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.ipma.observation import IpmaObservationRequest

request = IpmaObservationRequest(
    parameters=[
        "hourly/data/temperature_air_mean_2m",
    ],
)
stations = request.filter_by_rank(latlon=(38.72, -9.14), rank=3)
print(stations.df.head(3))
```

**Command line**

```bash
wetterdienst stations \
  --provider=ipma \
  --network=observation \
  --parameters=hourly/data/temperature_air_mean_2m \
  --latitude=38.72 \
  --longitude=-9.14 \
  --rank=3
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=ipma" \
  -d "network=observation" \
  -d "parameters=hourly/data/temperature_air_mean_2m" \
  -d "latitude=38.72" \
  -d "longitude=-9.14" \
  -d "rank=3"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `stations`:

```json
{
  "provider": "ipma",
  "network": "observation",
  "parameters": "hourly/data/temperature_air_mean_2m",
  "latitude": 38.72,
  "longitude": -9.14,
  "rank": 3
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **No history:** only roughly the last day is served.
- **Reuse:** name IPMA; it states no licence ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Instituto Português do Mar e da Atmosfera (Portuguese Institute for Sea and Atmosphere)

#### Overview

IPMA publishes near-real-time hourly observations from the Portuguese automatic weather station
network as key-less JSON open data. No authentication is required.

</details>

<details>
<summary>The update date of an answer</summary>

#### Update date

The `data_updated_at` of the [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is when IPMA
last wrote the all-stations feed the values were read from (its `Last-Modified`), not when a station reported.

</details>

## License

IPMA names no licence. Its [news item of 6 February 2020](https://www.ipma.pt/pt/media/noticias/news.detail.jsp?y=2020&f=api-2020.html)
on the [IPMA API](https://api.ipma.pt/) says the data "podem ser usados, reutilizados e redistribuídos livremente -
sendo exigido sempre a indicação da fonte dos mesmos" (may be used, reused and redistributed freely, the source
always to be named), so the response metadata of the REST API has `license.spdx_id: null` and credits IPMA.
The conditions of use at the foot of the API page add that content may be used free of charge "desde que dessa
utilização não decorram finalidades lucrativas ou ofensivas" (as long as no profit-making or offensive purpose
results); whether that binds users of the API is not stated, so ask IPMA before a commercial use.

<details>
<summary>The terms in detail</summary>

The API page (read 2026-11-06, Portuguese; translated by us) "asks users of the service provided by the API to read the
'conditions of use'" and "also asks that an e-mail be sent to webmaster@ipma.pt informing of your use of this service and
its purpose, for statistics and to improve the service". The conditions say IPMA may "refuse or withdraw access to this
service, at any time and without notice, to Users who do not comply" and that "the user must always cite the source of
the information". They state no number of requests. Wetterdienst sends that e-mail for nobody: an operator who runs it
for others, or a user who builds on it, is the one IPMA asks.

</details>

```{toctree}
:hidden:

observation/index.md
```
