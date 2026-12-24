# Get design rainfall

Read DWD's heavy-rainfall statistics (KOSTRA-DWD) for a point in Germany, which engineers size drains with.

`GET /api/v1/kostra`, and `/api/kostra` is [the same route](../restapi.md#versioning).

A value says: **`depth_mm` of rain in `duration_minutes` is reached once in `return_period_years` years, on average**,
in the grid cell that holds the point.

<!-- example -->

## Example

How much rain falls in one hour in Berlin once in 100 years?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/kostra" \
  -d "latitude=52.52" \
  -d "longitude=13.4" \
  -d "duration=60" \
  -d "return_period=100"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.kostra import DwdKostraRequest

result = DwdKostraRequest(latitude=52.52, longitude=13.4, duration=60, return_period=100).query()
print(result.df)
```

**Command line**

```bash
wetterdienst kostra \
  --latitude=52.52 \
  --longitude=13.4 \
  --duration=60 \
  --return-period=100
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `kostra`, which answers [compact text](../compact.md#kostra) unless told otherwise:

```json
{
  "latitude": 52.52,
  "longitude": 13.4,
  "duration": 60,
  "return_period": 100
}
```

<!-- /tabs -->

The answer to the REST call, shortened to a part of `metadata` and of the cell:

```json
{
  "metadata": {
    "counts": {"stations": 0, "rows": 1},
    "warnings": []
  },
  "version": "2020",
  "edition": "KOSTRA-DWD-2020",
  "cell": {"index_rc": "105190", "latitude": 52.512909, "longitude": 13.411289},
  "values": [
    {
      "duration_minutes": 60,
      "return_period_years": 100,
      "depth_mm": 48.9,
      "intensity_l_s_ha": 135.8,
      "uncertainty_percent": 25.0
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs the point. Ask for the `duration` you need: each reads one table of DWD.

<!-- parameters -->

- **`latitude`** · number, -90 to 90 · required

  The point. DWD's grid covers Germany and about 10 km around it. Example: `latitude=52.52`

- **`longitude`** · number, -180 to 180 · required

  The other half of the point. Example: `longitude=13.4`

- **`duration`** · one of `5`, `10`, `15`, `20`, `30`, `45`, `60`, `90`, `120`, `180`, `240`, `360`, `540`, `720`, `1080`, `1440`, `2880`, `4320`, `5760`, `7200`, `8640`, `10080` · optional

  Only this duration of the rain, in minutes. Left out, all of them; 2010R stops at 4320 (72 hours). Example: `duration=60`

- **`return_period`** · one of `1`, `2`, `3`, `5`, `10`, `20`, `30`, `50`, `100` · optional

  Only this return period, in years. Left out, all nine. Example: `return_period=100`

- **`version`** · one of `2020`, `2010R` · default `2020`

  The KOSTRA-DWD version, in any case. Use 2020 unless a plan or approval names 2010R. Example: `version=2010R`

- **`format`** · one of `json`, `csv`, `compact` · default `json`

  JSON, the table alone, or [compact text](../compact.md#kostra), a fifth to three quarters of the size. Example: `format=csv`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

| Part | What it holds |
| --- | --- |
| `values` | one entry per duration and return period |
| `cell` | `index_rc`, `row`, `column`, the `latitude` and `longitude` of its centre and its `corners` |
| `version`, `edition` | which KOSTRA-DWD this is, also in `metadata.request` |
| `metadata` | [source, licence and what was done](../restapi.md#response-metadata) |

| Value | What it holds |
| --- | --- |
| `depth_mm` | the rain in mm (l/m²) |
| `intensity_l_s_ha` | the same as a rate, in l/(s ha) |
| `uncertainty_percent` | DWD's tolerance, plus and minus, for both. Not a safety margin. Null in 2010R |

The values are DWD's statistics for the cell, **not measurements at the point**. The 2020 grid has cells of 5 km.

<details>
<summary>What differs in 2010R, and what is left out</summary>

2010R is the previous version: cells of 8.15 km by 8.20 km, durations up to 72 hours, and DWD's depth alone, from which
wetterdienst derives the intensity. DWD states one tolerance for all cells, 10 % up to 5 years, 15 % up to 50 and 20 %
up to 100. The two versions are different statistics, so one point has different values in them
([more](../../data/provider/dwd/kostra/index.md)).

</details>

## Limits

A point with no values, such as one outside Germany and its border or in the sea, is refused rather than answered empty.
Without a `duration`, all 22 tables of 2020 are read, about 2 s the first time and from the cache after that.

## Errors

The answer carries no cache header. An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and
`detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a point outside the area of the values, or in a cell without values |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or a `duration`, `return_period` or `version` that does not exist |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 502, 503, 504 | `upstream-…` | DWD failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

Every duration and return period of a cell, as CSV:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/kostra" \
  -d "latitude=48.14" \
  -d "longitude=11.58" \
  -d "format=csv"
```
