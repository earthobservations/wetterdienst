# Get weather warnings

See the warnings of the German Weather Service (DWD) that are in force for a place.

`GET /api/v1/alerts`, and `/api/alerts` is [the same route](versioning.md).

> [!IMPORTANT]
> Germany only, and live: the answer changes with every new warning. DWD keeps about 48 hours, and
> there is no archive. For decisions about safety, use DWD's own warnings: this copy can be late or
> incomplete.

<!-- example -->

## Example

Which warnings are in force in Garmisch-Partenkirchen?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/alerts" \
  -d "latitude=47.49" \
  -d "longitude=11.09"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest

alerts = DwdWeatherAlertRequest(latitude=47.49, longitude=11.09).query()
print(alerts.df)
```

**Command line**

```bash
wetterdienst alerts \
  --latitude=47.49 \
  --longitude=11.09
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `alerts`, which answers [compact text](../compact.md#alerts) unless told otherwise:

```json
{
  "latitude": 47.49,
  "longitude": 11.09
}
```

<!-- /tabs -->

An answer of 24 December 2026, shortened to the first of its four warnings and to some of its fields:

```json
{
  "metadata": {
    "counts": {"stations": 0, "rows": 4},
    "warnings": []
  },
  "snapshot": null,
  "alerts": [
    {
      "event": "heavy persistent rain",
      "severity": "Severe",
      "urgency": "Immediate",
      "certainty": "Likely",
      "onset": "2026-12-23T23:00:00.000000+00:00",
      "expires": "2026-12-26T05:00:00.000000+00:00",
      "headline": "Official SEVERE WEATHER WARNING of HEAVY PERSISTENT RAIN",
      "description": "There is a risk of heavy persistent rain (level 3 of 4).\nPrecipitation amounts: 60-80 l/m²; in windward areas: < 100 l/m²",
      "area_names": ["Gemeinde Flintsbach a. Inn", "Gemeinde Bad Feilnbach"]
    }
  ]
}
```

<!-- /example -->

## Choose a place

| You give | You get the warnings |
| --- | --- |
| `latitude` and `longitude` | whose areas contain the point. The reliable way to ask about one place |
| `name` | with an area of that name, DWD's German one, or of that warn cell id |
| both | that are for the point and for the name |
| nothing | every warning of Germany: hundreds of KB, at times 1.8 MB |

- A place with no warning is a 200 with `"alerts": []` and a `no-alerts-for-place` warning in `metadata`, which says
  how many warnings are for other places. That is an answer, not an error.
- A warning for the sea has no polygon in the `community` product, so no point finds it: ask by `name` or with
  `granularity=district`.
- A `name` that no warning lists is not an all-clear: ask by point.

<details>
<summary>How names match</summary>

Names are DWD's German ones (`München`, not `Munich`), matched as words in any case, in every area that has them:
`Kiel` is also `Stadt Kiel`, not `Kielstau`. A warn cell id (`101002000`) or the 8-digit municipality key finds its area.
See [A place](../../data/provider/dwd/alerts/index.md#a-place).

</details>

## Parameters

All are optional. The point is given as both of `latitude` and `longitude`.

<!-- parameters -->

- **`latitude`** · number, -90 to 90 · optional

  The point to ask about, with `longitude`. Example: `latitude=47.49`

- **`longitude`** · number, -180 to 180 · optional

  The other half of the point. Example: `longitude=11.09`

- **`name`** · text · optional

  An area name, in German, or a warn cell id. Example: `name=Kiel`

- **`granularity`** · one of `community`, `district` · default `community`

  Warnings per municipality or per district. Example: `granularity=district`

- **`language`** · one of `de`, `en`, `es`, `fr`, `mul` · default `en`

  The language of the texts. `mul` holds eight: German in the fields, the other seven in `translations`. Example: `language=de`

- **`timestamp`** · text · optional

  The warnings in force at this instant (ISO 8601, UTC without an offset), within the last 48 hours. Left out, now. Example: `timestamp=2026-12-24T12:00`

- **`format`** · one of `json`, `geojson`, `csv`, `compact` · default `json`

  JSON, GeoJSON, a CSV table or [compact text](../compact.md#alerts). Example: `format=geojson`

- **`pretty`** · true or false · default `false`

  Indent JSON and GeoJSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

`alerts` has one entry per warning; `snapshot` is null for the latest. The main fields:

| Field | What it holds |
| --- | --- |
| `event`, `headline`, `description`, `instruction` | the warning's texts |
| `severity` | `Minor`, `Moderate`, `Severe` or `Extreme` |
| `onset`, `expires`, `sent` | when it starts, ends and was sent, in UTC |
| `area_names`, `warncell_ids` | the areas it is for |
| `geometry` | a GeoJSON `MultiPolygon`, null where the warning names warn cells only |

Every field is in [the alerts page of the data](../../data/provider/dwd/alerts/index.md). `metadata` names
[source and licence](answers.md); its `data_updated_at` is the newest `sent` of all warnings.

## Errors

The answer carries no cache header. An error is a JSON [problem](errors.md): read `type` for the kind and
`detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a `timestamp` that cannot be read or is older than 48 hours |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, one of `latitude` and `longitude` alone, or a blank `name` |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 502, 503, 504 | `upstream-…` | DWD failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

The district warnings of a town by name, in German, as GeoJSON:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/alerts" \
  -d "granularity=district" \
  -d "name=Kiel" \
  -d "language=de" \
  -d "format=geojson"
```
