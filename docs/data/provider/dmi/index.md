# DMI

The Danish Meteorological Institute (DMI) publishes quality-controlled climate data of stations in Denmark, Greenland and the Faroe Islands.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Denmark |
| API key | not needed |
| Licence | [CC-BY-4.0](https://www.dmi.dk/friedata/dokumentation/terms-of-use) |
| Credit line | © DMI (Danish Meteorological Institute) |
| In a request | `provider="dmi"` and a `network` |

<!-- /facts -->

## A first request

The daily mean temperature of the first week of July 2024 in Copenhagen (station `06186`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.dmi.observation import DmiObservationRequest

request = DmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("06186").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=dmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=06186 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=06186" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "dmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "06186",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Credit:** CC BY 4.0, name DMI and say if you changed the data.

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

Danish Meteorological Institute (Danmarks Meteorologiske Institut)

#### Overview

DMI publishes quality-controlled climate data from stations in Denmark, Greenland and the
Faroe Islands (~1060 stations), covering hourly, daily, monthly and annual resolution,
through its Open Data climateData API. No authentication is required.

</details>

## License

DMI's open data are distributed under the Creative Commons Attribution 4.0 licence (CC BY 4.0), as the
[terms of use](https://www.dmi.dk/friedata/dokumentation/terms-of-use) say: give appropriate credit, link the
licence and say if you changed the data. DMI prescribes no wording; the
[DMI Open Data documentation](https://www.dmi.dk/friedata/dokumentation/basics) and the
[DMI frie data](https://www.dmi.dk/friedata/) pages have the rest.

<details>
<summary>The terms in detail</summary>

The terms page was read live on 2026-11-06 (it had only been reachable through an archive copy before); it still says
"The license terms were changed November 30th 2023." What it asks of a caller: "Use of DMI's API's and Bulk Download
Services retrieval of data is open and user registration is no longer required"; DMI "reserves the right to set up
detailed terms in relation to 'fair use' ... including the right to adjust the bandwidth for individual IP addresses if
these strain DMI's services to a disproportionately wide extent"; and the fair use guidelines ask to "Use filtering and
query parameters to request only the the data you actually need", to "Avoid unnecessary polling" and to "Cache your API
requests where possible". It also says the observations "are raw, not quality assured meassurements, which may be
faulty", and that its logs of requests (IP address, URL, time) are kept for up to 60 months. Wetterdienst caches a
request for five minutes and filters by station and time window.

</details>

```{toctree}
:hidden:

observation/index.md
```
