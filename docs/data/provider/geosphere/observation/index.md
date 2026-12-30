# Observation

Historical measurements of the weather stations in Austria, from 10-minute to monthly values.

```{provider-facts} geosphere/observation
```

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

The [MCP](../../../../usage/mcp.md) tool `values`:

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

- **Date range:** values need a `timestamp`, or `start` and `end`.
- **Two series per place:** a chained long series and the parts it is made of.
- **Daily mean:** `temperature_air_mean_minmax_2m` is the name of the daily mean temperature here.

## Datasets

```{provider-matrix} geosphere/observation
```

<details>
<summary>The data hub and the station list</summary>

#### Overview

Geosphere Austria (formerly ZAMG) publishes historical observations from its Austrian station
network at 10-minute, hourly, daily and monthly resolution.

Data is served through the Geosphere data hub API (`dataset.api.hub.geosphere.at`) as GeoJSON,
one request per dataset and station over the requested time window. The API is key-less; no
authentication is required. As only historical data is offered, a date range is required when
requesting values.

Each station's `wmo_id` is the WMO station number (five digits, `11021` for Litschau) from the
station list's `Synopstationsnummer`, null for the stations without one. The list also gives 19
stations a seven-digit number (`8989106`); it is no WMO number and is left out.

The list holds a place's long series twice: as a composite series (`zusammengesetzt` is `ja`, the
low ids such as `1` Aflenz) and as the parts it is chained from (Rohrbach `1415` and `1416`). The
number sits on the parts, which can share it, and never on the composite series, so a lookup by
the composite's id has a null `wmo_id`.

</details>

```{toctree}
:hidden:

10_minutes.md
hourly.md
daily.md
monthly.md
```
