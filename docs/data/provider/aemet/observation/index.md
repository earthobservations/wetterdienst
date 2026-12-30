# Observation

Hourly observations and daily, monthly and annual values of the weather stations in Spain, from AEMET's OpenData portal.

```{provider-facts} aemet/observation
```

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

The [MCP](../../../../usage/mcp.md) tool `values`:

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

- **Key:** set `WD_AUTH__AEMET` to your free key.
- **Hourly** holds roughly the last day only; AEMET takes no date range for it.
- **Long ranges** are split into several requests (6 months of daily values each).
- **Rate limit:** AEMET limits requests per minute; a 429 is an error.

## Datasets

```{provider-matrix} aemet/observation
```

<details>
<summary>Resolutions, date ranges and rate limit</summary>

#### Overview

AEMET OpenData provides access to historical daily, monthly, and annual climatological
values, as well as real-time (observación convencional) hourly observations, from
AEMET's station network across Spain. A free API key is required; request one at
[opendata.aemet.es](https://opendata.aemet.es/centrodedescargas/altaUsuario).

Set the API key via the `WD_AUTH__AEMET=<api_key>` environment variable or the
`Settings(auth={"aemet": "<api_key>"})` argument.

AEMET limits each request to a date range of at most 6 months for daily values, or 3
years (36 months) for monthly/annual values; wider ranges are automatically split into
multiple requests under the hood.

The `hourly` resolution is real-time data: it does not accept a date range at all and
does not offer historical backfill — AEMET always returns whatever rolling window of
recent observations (typically the last ~24h) it currently holds for the station.

AEMET enforces a strict per-minute rate limit (HTTP 429) and has also been observed to
intermittently drop connections outright or have sustained outages. Requests hitting a
transient failure are retried automatically with a short backoff (a couple of retries,
a few seconds each), so a single call can take somewhat longer than usual if AEMET is
briefly rate limiting or flaky. This is deliberately modest, not an attempt to wait out
a sustained outage — if AEMET is down for longer than that, the request fails rather
than hanging for minutes. A 429 that outlasts the retries is a `ProviderRateLimitError`
(a `DownloadError`; REST 503 `upstream-quota-exhausted`), with the wait AEMET sent or a minute.

</details>

## License

Data is © AEMET. See
[AEMET OpenData](https://www.aemet.es/en/datos_abiertos/AEMET_OpenData) for further
information and usage conditions.

```{toctree}
:hidden:

hourly.md
daily.md
monthly.md
annual.md
```
