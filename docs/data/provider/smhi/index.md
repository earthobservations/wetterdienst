# SMHI

The Swedish Meteorological and Hydrological Institute (SMHI) publishes the observations of its stations through an open API.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Sweden |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | © SMHI |
| In a request | `provider="smhi"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 in Stockholm (station `98230`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.smhi.observation import SmhiObservationRequest

request = SmhiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("98230").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=smhi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=98230 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=smhi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=98230" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "smhi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "98230",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Credit:** name SMHI and say if you changed the data.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Swedish Meteorological and Hydrological Institute (Sveriges meteorologiska och hydrologiska institut)

#### Overview

SMHI publishes observations from the Swedish weather station network through its open data
API, covering 1-minute, 15-minute, hourly, daily and monthly resolution. No authentication is required.

</details>

## License

SMHI open data is published under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); SMHI asks to be named as the source and
for a note if you changed the data. SMHI's
[terms of use](https://www.smhi.se/data/om-smhis-data/villkor-for-anvandning) (in Swedish) also ask
that only documented APIs are used, that downloads are not repeated needlessly and that the
time-limited caching its metadata allows is used. In its words (translated by us, read 2026-11-06): "Do not download
SMHI's services needlessly. Avoid, for example, mass downloads that fetch forecast data for a large number of places
at one time", "If possible, do not hand out outdated data", and SMHI "reserves the right to block individual IP
addresses or shut down services entirely in case of obvious abuse".

<details>
<summary>The terms in detail</summary>

What wetterdienst does: it reads the observation API only, keeps a series for five minutes and the station list for
twelve hours (its own limits, not read from SMHI's metadata), and fetches the files of the next four stations while
it parses one (`fetch_ahead`, see [what it does with the data](../data-use.md#how-it-asks-the-provider)).

</details>

```{toctree}
:hidden:

observation/index.md
```
