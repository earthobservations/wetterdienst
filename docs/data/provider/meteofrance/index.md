# Météo-France

Météo-France publishes its climatological data and SYNOP reports as open data.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | France |
| API key | not needed |
| Licence | [etalab-2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2-0) |
| Credit line | © Météo-France |
| In a request | `provider="meteofrance"` and a `network` |

<!-- /facts -->

## A first request

The daily maximum temperature of the first week of July 2024 at Paris-Montsouris (station `75114001`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationRequest

request = MeteoFranceObservationRequest(
    parameters=[
        "daily/core/temperature_air_max_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("75114001").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=meteofrance \
  --network=observation \
  --parameters=daily/core/temperature_air_max_2m \
  --stations=75114001 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=meteofrance" \
  -d "network=observation" \
  -d "parameters=daily/core/temperature_air_max_2m" \
  -d "stations=75114001" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "meteofrance",
  "network": "observation",
  "parameters": "daily/core/temperature_air_max_2m",
  "stations": "75114001",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Credit:** name the source and the date of its last update ([terms](#license)).

## Networks

- [observation](observation/index.md): climatological data of several thousand stations, from 6-minute to monthly values
- [synop](synop/index.md): 3-hourly reports of about 190 stations since 1996

<details>
<summary>What the provider publishes</summary>

French National Meteorological Service

#### Overview

Météo-France publishes two distinct open data products as part of its Open Government Data offering on
[meteo.data.gouv.fr](https://meteo.data.gouv.fr/):

- **synop**: SYNOP (surface synoptic observation) data of about 190 stations across metropolitan France and its
  overseas territories, at their native 3-hourly reporting interval, from 1996 to present.
- **observation**: "Données climatologiques de base", daily and monthly climatological summaries from a much
  larger network of several thousand stations, sharded by French department.

</details>

## License

Météo-France data is published under the [Etalab Open License 2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2-0),
which asks for the source and the date of the most recent update of the information reused. The answers of
`observation` report that date as `data_updated_at` of their [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated)
(the newest `last_modified` data.gouv.fr gives the files that hold a row of the answer, as the listing said when it
was read, which is cached for 12 hours) and in the `X-Wetterdienst-Data-Updated-At` header. A copy of a file made
before the date the listing gives it is downloaded again, and replaced once the new one has arrived: if the file host
does not answer, an archive file that is cached for good (the years before last) is read from the copy from before
and dated as of the time it was made. A file of the current period, whose copy is kept for 5 minutes, is not served
stale once that has passed: the download error is raised.

<details>
<summary>The terms in detail</summary>

The answers of `synop` report the `Last-Modified` of the year files whose rows the answer keeps, which is when
Météo-France last wrote them. A finished year cached before the library kept that date is downloaded once more, which
dates it, in one attempt (a few megabytes to some twenty per year). If the host does not answer, the copy that is held
is read with no date and a warning says so. A copy made since is not downloaded again, whether the file had a date or
not.

The [terms of use of data.gouv.fr](https://www.data.gouv.fr/pages/legal/cgu) (read 2026-11-06), which lists the
datasets, state no limit on requests, and the object store the files come from (`meteofrance.s3.sbg.io.cloud.ovh.net`)
was not found to publish terms of its own.

</details>

```{toctree}
:hidden:

synop/index.md
observation/index.md
```
