# Observation

Hourly measurements of the automatic weather stations in Lithuania.

```{provider-facts} lhmt/observation
```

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

The [MCP](../../../../usage/mcp.md) tool `values`:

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

- **History** reaches back to about 2016.
- **Date range:** required; one request is made per station and day.
- **No elevation** and no start or end of a station.

## Datasets

```{provider-matrix} lhmt/observation
```

<details>
<summary>The endpoints and the values</summary>

#### Overview

LHMT's `api.meteo.lt` REST API provides hourly observations from the Lithuanian automatic weather
station network (~52 stations). No API key or registration is required — the API is fully public.

Two endpoints are used: a station list (`/v1/stations`, giving each station's code, name and
coordinates) and per-station, per-day observation days
(`/v1/stations/{code}/observations/{YYYY-MM-DD}`, one entry per hour). Unlike a rolling now-cast
feed, the API serves historical data — reaching back to roughly 2016 — so a date range must be
given and the provider fetches one day per station per day in the range.

Values are already published in canonical units (temperature °C, wind m/s, direction in degrees,
sea-level pressure hPa, humidity and cloud cover %, precipitation mm, snow depth cm) with `null` for
missing data — there is no sentinel. The API also returns `feelsLikeTemperature` (apparent
temperature) and a textual `conditionCode`, which are not exposed as they have no clean numeric
canonical parameter. The catalogue carries no elevation, so `elevation` is always null, and — being a
live API — there is no operational start/end date per station.

</details>

## License

Data is © LHMT (Lietuvos hidrometeorologijos tarnyba). See [api.meteo.lt](https://api.meteo.lt/) for
further information and usage conditions.

```{toctree}
:hidden:

hourly.md
```
