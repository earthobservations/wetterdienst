# Look up a parameter

See what a parameter measures, which unit it comes back in, and which networks have it.

`GET /api/v1/glossary`, and `/api/glossary` is [the same route](versioning.md).

[`coverage`](coverage.md) says what a network offers. The glossary says what a name means, and who has it.

<!-- example -->

## Example

What do the radiation parameters measure?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/glossary" \
  -d "parameter=radiation" \
  -d "limit=2"
```

**Python**

The library needs no server.

```python
from wetterdienst.ui.core import get_glossary

print(get_glossary(parameter="radiation", limit=2))
```

**Command line**

```bash
wetterdienst glossary --parameter=radiation --limit=2
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `glossary`, which answers [compact text](../compact.md#glossary) unless told otherwise:

```json
{
  "parameter": "radiation",
  "limit": 2
}
```

<!-- /tabs -->

The answer to the REST call, shortened to a part of `metadata`:

```json
{
  "metadata": {
    "request": {"parameter": "radiation", "unit_type": null, "limit": 2},
    "counts": {"parameters": 2},
    "warnings": []
  },
  "parameters": [
    {
      "name": "radiation_global",
      "unit_type": "energy_per_area",
      "unit": "megajoule_per_square_meter",
      "unit_symbol": "MJ/m²",
      "description": "Global radiation received on a horizontal surface, accumulated as energy over the interval.",
      "aggregation": "sum"
    },
    {
      "name": "radiation_global_intensity_mean",
      "unit_type": "power_per_area",
      "unit": "watt_per_square_meter",
      "unit_symbol": "W/m²",
      "description": "Mean global irradiance on a horizontal surface over the period, reported as power rather than energy.",
      "aggregation": "mean"
    }
  ]
}
```

<!-- /example -->

## Who has it?

Ask for one parameter by its whole name. Who measures snow depth?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/glossary" \
  -d "parameter=snow_depth"
```

Its entry lists the `networks`, shortened here to two of them:

```json
{
  "name": "snow_depth",
  "networks": [
    {"provider": "dwd", "network": "observation", "resolutions": ["daily"]},
    {"provider": "meteoswiss", "network": "observation", "resolutions": ["10_minutes", "hourly", "daily"]}
  ]
}
```

- Each network is listed once, with every resolution at which it has the parameter.
- The other entries, such as `snow_depth_new` and `snow_depth_max`, are found by the text and have no `networks`: ask for each by
  its whole name.
- [`providers`](providers.md) says where each network is, and [`stations`](stations.md) lists its stations.
- From the command line: `wetterdienst glossary --parameter=snow_depth`. An assistant asks the `glossary` tool the same way.

## Parameters

All are optional. Without any, the answer lists every parameter. Quality flags are not parameters and are not listed.

<!-- parameters -->

- **`parameter`** · text · optional

  Only the parameters whose name contains this text, in any case. A whole name also lists its `networks`. Where no
  name contains it, the answer is empty with an `unknown-parameter` warning. Example: `parameter=radiation`

- **`unit_type`** · one of `angle`, `concentration`, `conductivity`, `degree_day`, `degree_hour`, `dimensionless`, `duration`, `energy_per_area`, `fraction`, `length_day`, `length_long`, `length_medium`, `length_short`, `length_tiny`, `mass_per_volume`, `power_per_area`, `precipitation`, `precipitation_intensity`, `pressure`, `significant_weather`, `speed`, `temperature`, `temperature_difference`, `time`, `turbidity`, `volume`, `volume_per_time`, `wind_scale` · optional

  Only the parameters of this quantity. Combines with `parameter`. Example: `unit_type=temperature`

- **`limit`** · whole number, 1 or more · optional

  At most this many entries; the one `parameter` names in full is kept among them. Example: `limit=2`

- **`format`** · one of `json`, `compact` · default `json`

  JSON, or [compact text](../compact.md#glossary), a table of the parameters. Example: `format=compact`

<!-- /parameters -->

## The answer

| Field | What it holds |
| --- | --- |
| `name` | the parameter |
| `unit_type`, `unit`, `unit_symbol` | the quantity and the unit its values come back in |
| `description` | what it measures |
| `aggregation` | the statistic the name states (`mean`, `max`, `sum`, ...), null for a plain name |
| `networks` | only on the entry `parameter` names in full: `provider`, `network`, `resolutions` |

- The unit follows the server's `WD_TS_UNIT_TARGETS`.
- A server with `WD_TS_CONVERT_UNITS=false` answers values in the source's unit instead: [`coverage`](coverage.md) gives
  that one.
- `aggregation` is that of the name. The one each provider declares, and `timestamp_position`, are in
  [`coverage`](coverage.md).
- A name renamed before 1.0 is found by its old name only where the new name contains it (`humidity` finds
  `humidity_relative`), and no warning says so: request the old name, and the
  error mostly names the new one ([Parameters renamed](../migrating.md#parameters-renamed)). One renamed later is found by both for a while, with a
  `deprecated-parameter` warning in `metadata`; none is at the moment.

<details>
<summary>Compact text and the MCP tool</summary>

`compact` is a quarter to over half smaller than the JSON, with the same cache headers and an `ETag` of its own. The
MCP tool cuts an answer that is too long after whole entries; the route never cuts.
Only the Python functions `get_glossary` and `get_glossary_compact` take `unit_targets` (as `options=`); the route, the
tool and the command do not. Up to 0.205.0 the answer was the bare list, with no `metadata`.

</details>

## Errors and caching

The answer may be reused for five minutes and has an [`ETag`](caching.md). An error is a JSON
[problem](errors.md): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, such as a `unit_type` that does not exist |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

Every parameter of one quantity:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/glossary" \
  -d "unit_type=temperature"
```
