# AEMET

Spain's state weather agency AEMET publishes the data of its weather stations through its OpenData portal.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Spain |
| API key | needed, set as `WD_AUTH__AEMET` |
| Licence | [AEMET legal notice, conditions for the reuse of information](https://www.aemet.es/en/nota_legal) |
| Credit line | Source: AEMET |
| In a request | `provider="aemet"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 in Madrid (station `3195`), with your key in `WD_AUTH__AEMET`:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.aemet.observation import AemetObservationRequest

request = AemetObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("3195").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=aemet \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=3195 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=aemet" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=3195" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "aemet",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "3195",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Key:** a free API key from AEMET is needed.
- **Credit:** name AEMET as the source, and do not distort the data ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

State Meteorological Agency of Spain (Agencia Estatal de Meteorología)

#### Overview

AEMET publishes climatological data from the Spanish weather station network through its
OpenData portal, covering hourly, daily, monthly and annual resolution. Access requires a
free API key, which you can request at
[opendata.aemet.es](https://opendata.aemet.es/centrodedescargas/altaUsuario) and provide via
the `WD_AUTH__AEMET` environment variable (or `Settings(auth={"aemet": "<api_key>"})`).

</details>

## License

AEMET allows the reuse of its data for commercial and non-commercial purposes if AEMET is cited as the
source ("© AEMET", or "Source: AEMET" for value-added services) and its data is not distorted. See the
[legal notice](https://www.aemet.es/en/nota_legal) and the
[OpenData portal](https://opendata.aemet.es/) for the applicable terms.

<details>
<summary>The terms in detail</summary>

The legal notice (read 2026-11-06; the OpenAPI document of the portal names it as the licence, "Condiciones de uso de
reutilización") lists the conditions of reuse: "1. Distortion of the information is forbidden."; AEMET is cited as
the source, with "© AEMET" where only the presentation changes and "Source: AEMET" "if the reuse includes value-added
services"; "3. The date of the last update of the documents being reused must be mentioned, provided this date was
included in the original document."; "4. Declaration, insinuation, or suggestion that AEMET ... participates, sponsors,
or supports this information's reuse is forbidden."; and "5. The integrity of the metadata on the date of update and the
applicable reuse conditions that, if applicable, were included in the document ... must be retained." Wetterdienst
reshapes the data into one table and converts units, which changes the presentation and the unit of a number; whether
that keeps the "technical content" intact is for AEMET to say. The pages read state no number of requests (the OpenAPI document
lists a 429 for "a request that exceeds the limits of the service"), and say of the API key only that it identifies the
user ("an identifier by which the accesses a user makes to the API are counted and attributed", our translation), that
as many can be created as needed, and that it is requested with an e-mail address. They say nothing about sharing a key
or serving others with it.

</details>

```{toctree}
:hidden:

observation/index.md
```
