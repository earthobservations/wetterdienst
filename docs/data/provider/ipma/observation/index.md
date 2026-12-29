# Observation

Hourly measurements of the last day from the automatic weather stations of mainland Portugal, the Azores and Madeira.

```{provider-facts} ipma/observation
```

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

The [MCP](../../../../usage/mcp.md) tool `stations`:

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

- **Only the last day:** a date range must lie in roughly the last 24 hours.
- **No elevation** and no start or end of a station.
- **Wind direction** is published in eight points and converted to degrees.

## Datasets

```{provider-matrix} ipma/observation
```

<details>
<summary>The feeds and what they hold</summary>

#### Overview

IPMA's open-data API provides near-real-time hourly observations from the Portuguese automatic
weather station network (~222 stations across mainland Portugal, the Azores and Madeira). No API key
or registration is required — the feed is fully public.

Two JSON feeds are used: a station catalogue (`stations.json`, a bare array of GeoJSON Feature objects giving
each station's id, name and coordinates) and a single all-stations observation feed
(`observations.json`) holding roughly the last day of hourly readings. Because the feed is a rolling
window, only the `recent` period is available — there is no historical archive, so a date range
within roughly the last 24 hours must be given.

The catalogue exposes no elevation, so `elevation` is always null, and — being a live feed — there is
no operational start/end date per station. Wind direction is published as an 8-point code and is
converted to degrees (north, the codes 1 and 9, is 360); pressure is reduced to mean sea level; radiation is "radiação solar (kJ/m2)" (the source
says neither global nor a period). The value `-99.0` marks missing data and becomes null. The `intensidadeVentoKM` field (the
same wind speed in km/h) is not exposed, as it duplicates `intensidadeVento` (m/s).

</details>

## License

Data is © IPMA (Instituto Português do Mar e da Atmosfera). See the [IPMA API](https://api.ipma.pt/)
for further information, and the [provider page](../index.md) for what IPMA states about reuse (no licence is named;
the source is to be named).

```{toctree}
:hidden:

hourly.md
```
