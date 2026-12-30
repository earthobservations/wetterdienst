# NRCS

The Natural Resources Conservation Service (NRCS) of the US Department of Agriculture publishes the readings of its snow stations through a key-less API.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | United States Of America |
| API key | not needed |
| Licence | [U.S. Government Public Domain (NRCS SNOTEL catalogue entry on data.gov), data subject to revision, released without liability](https://www.usa.gov/publicdomain/label/1.0/) |
| Credit line | Source: USDA Natural Resources Conservation Service (NRCS), National Water and Climate Center |
| In a request | `provider="nrcs"` and a `network` |

<!-- /facts -->

## A first request

The daily snow depth of the first week of January 2024 at Red Mountain Pass, Colorado (station `713`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest

request = NrcsSnotelRequest(
    parameters=[
        "daily/snowpack/snow_depth",
    ],
    start="2024-01-01",
    end="2024-01-07",
)
values = request.filter_by_station_id("713").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=nrcs \
  --network=snotel \
  --parameters=daily/snowpack/snow_depth \
  --stations=713 \
  --timestamp=2024-01-01/2024-01-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=nrcs" \
  -d "network=snotel" \
  -d "parameters=daily/snowpack/snow_depth" \
  -d "stations=713" \
  -d "timestamp=2024-01-01/2024-01-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "nrcs",
  "network": "snotel",
  "parameters": "daily/snowpack/snow_depth",
  "stations": "713",
  "timestamp": "2024-01-01/2024-01-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Subject to revision:** NRCS says so of every value.
- **Credit:** name the NRCS and its National Water and Climate Center.

## Networks

Stations' measurements are read as the network [snotel](snotel/index.md).

<details>
<summary>What the provider publishes</summary>

USDA Natural Resources Conservation Service, National Water and Climate Center (NWCC)

#### Overview

The Natural Resources Conservation Service of the United States Department of Agriculture runs, besides SNOTEL, the soil
climate network SCAN, the snow lite sensors, cooperator snow and precipitation gauges and snow courses, all in one
database (AWDB) that the NWCC serves through a key-less REST API. This provider reads SNOTEL; the other networks of the
same API (SCAN with 210 active stations, SNOLITE with 57, the cooperator snow sensors with 161) would be further
networks of it.

</details>

<details>
<summary>The update date of an answer</summary>

#### Update date

The API gives no date of an update, neither in its answers nor in a `Last-Modified` header, so the `data_updated_at` of
the [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is null.

</details>

## License

The NRCS states its terms in two places. Its entry for SNOTEL in the catalogue of [data.gov](https://catalog.data.gov/harvest_record/b60bb00b-4204-4bf8-a4f6-c1ad4a978734/raw)
(published by NRCS, access level public, read 2026-12-17) gives the licence
[U.S. Government Public Domain](https://www.usa.gov/publicdomain/label/1.0/), which names no credit line. The warning of the
[report generator](https://wcc.sc.egov.usda.gov/reportGenerator/) of the NWCC, and the head of every file it writes, adds a
condition:

> The data you have obtained from this automated Natural Resources Conservation Service database are subject to revision
> regardless of indicated Quality Assurance level. Data are released on condition that neither the NRCS nor the United
> States Government may be held liable for any damages resulting from its use.

<details>
<summary>The terms in detail</summary>

So the response metadata of the REST API has `license.spdx_id: null` with that licence and credits the NRCS and its
National Water and Climate Center. The NRCS states no limit on the number of requests; the API refuses a station list
that asks for the elements of every station at once (HTTP 400, "The requested number of station elements exceeds the
amount allowed", 2026-12-17), and the reader asks for one station and one dataset at a time, and for hourly values one
year at a time. The pages of `www.nrcs.usda.gov` answer a script with HTTP 403, which is why the terms are quoted from the
report generator and the data.gov catalogue.

</details>

```{toctree}
:hidden:

snotel/index.md
```
