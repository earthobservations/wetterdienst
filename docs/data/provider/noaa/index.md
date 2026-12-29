# NOAA (National Oceanic and Atmospheric Administration)

NOAA, the US National Oceanic and Atmospheric Administration, publishes the Global Historical Climatology Network (GHCN), observations of stations around the globe.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | global network, operated from United States Of America |
| API key | not needed |
| Licence | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| Credit line | NOAA National Centers for Environmental Information (NCEI), Global Historical Climatology Network |
| In a request | `provider="noaa"` and a `network` |

<!-- /facts -->

## A first request

The daily maximum temperature of the first week of July 2024 in New York's Central Park (station `USW00094728`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest

request = NoaaGhcnRequest(
    parameters=[
        "daily/data/temperature_air_max_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("USW00094728").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=noaa \
  --network=ghcn \
  --parameters=daily/data/temperature_air_max_2m \
  --stations=USW00094728 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=noaa" \
  -d "network=ghcn" \
  -d "parameters=daily/data/temperature_air_max_2m" \
  -d "stations=USW00094728" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "noaa",
  "network": "ghcn",
  "parameters": "daily/data/temperature_air_max_2m",
  "stations": "USW00094728",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Licence:** CC0, with attribution requested.

## Networks

Stations' measurements are read as the network [ghcn](ghcn/index.md).

<details>
<summary>What the provider publishes</summary>

#### Overview

NOAA's Global Historical Climatology Network (GHCN) provides hourly (GHCNh) and daily
weather observations from more than 100,000 stations around the globe, making it a valuable
source for weather services that do not publish their data themselves. No authentication is
required.

</details>

<details>
<summary>The update date of an answer</summary>

#### Update date

The `data_updated_at` of the [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is when NCEI
(for `ghcn/daily`, when it is read from the AWS mirror, the bucket) last wrote the file of the station the values were read from (its `Last-Modified`).

</details>

## License

GHCN data is provided by NOAA's National Centers for Environmental Information (NCEI) as
open data under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) (see [GHCN](ghcn/index.md#license)). See the
[GHCN daily product page](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily)
for citation and usage information. The pages read state no limit on requests for the files the library reads (the
`noaa-ghcn-pds` bucket of NOAA's Open Data Dissemination program, and NCEI's file server for the daily and the hourly data); neither
host's own terms of use were looked for.

```{toctree}
:hidden:

ghcn/index.md
```
