# CHMI

The Czech Hydrometeorological Institute (CHMI) publishes the observations of its weather stations as open CSV files.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Czechia |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | Český hydrometeorologický ústav (ČHMÚ) |
| In a request | `provider="chmi"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 at Praha-Karlov:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.chmi.observation import ChmiObservationRequest

request = ChmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("0-20000-0-11519").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=chmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=0-20000-0-11519 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=chmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=0-20000-0-11519" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "chmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "0-20000-0-11519",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **10-minute and hourly** files begin with 2018.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Czech Hydrometeorological Institute (Český hydrometeorologický ústav)

#### Overview

CHMI publishes observations from the Czech weather station network as open CSV data,
covering 10-minute, hourly, daily, monthly and annual resolution. No authentication is
required.

</details>

<details>
<summary>The update date of an answer</summary>

#### Update date

The `data_updated_at` of the [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is when CHMI
last wrote the file or files the values were read from (their `Last-Modified`), the newest of those that gave a
reading.

</details>

## License

CHMI data is provided as open data through the [CHMI open data portal](https://opendata.chmi.cz/) under the
[Creative Commons Attribution 4.0 International licence (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/):
"Otevřená data ČHMÚ můžete využívat bezplatně při respektování licence Creative Commons BY 4.0"
(CHMI's FAQ, a page that is no longer online). The portal's listing itself says
nothing; the national open data catalogue (data.gov.cz) names the licence and the author, "Český hydrometeorologický
ústav", for each dataset. CHMI gives no credit line of its own: name the author, link the licence and say if you
changed the data. The pages read (the portal's listing, 2026-11-06) state no terms on requests or access.

```{toctree}
:hidden:

observation/index.md
```
