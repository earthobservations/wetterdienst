# Observation

Measurements of the SwissMetNet automatic weather stations, from 10-minute to annual values.

```{provider-facts} meteoswiss/observation
```

## A first request

The daily mean temperature of the first week of July 2024 in Zürich-Fluntern (station `SMA`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationRequest

request = MeteoswissObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("SMA").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=meteoswiss \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=SMA \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=meteoswiss" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=SMA" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "meteoswiss",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "SMA",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Periods** are merged: you do not choose between `historical`, `recent` and `now`.
- **Station ids** are three letters, such as `SMA`.
- **Parameters** differ by station: one it does not measure gives no rows.

## Datasets

```{provider-matrix} meteoswiss/observation
```

<details>
<summary>Resolutions and periods</summary>

#### Overview

Observation data of the SwissMetNet automatic weather station network, available in 10-minute, hourly, daily,
monthly and annual resolution. Historical, recent and now (10-minute and hourly only) periods are merged
transparently.

</details>

```{toctree}
:hidden:

10_minutes.md
hourly.md
daily.md
monthly.md
annual.md
```
