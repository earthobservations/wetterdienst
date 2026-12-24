# List a network's parameters

See the resolutions, datasets and parameters of one network, with the unit of each.

`GET /api/v1/coverage`, and `/api/coverage` is [the same route](../restapi.md#versioning).

<!-- example -->

## Example

What is in DWD's daily climate summary?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/coverage" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "resolutions=daily" \
  -d "datasets=climate_summary"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

coverage = DwdObservationRequest.discover(
    resolutions=["daily"],
    datasets=["climate_summary"],
)
print(coverage)
```

**Command line**

```bash
wetterdienst coverage \
  --provider=dwd \
  --network=observation \
  --resolutions=daily \
  --datasets=climate_summary
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `coverage`, which answers [compact text](../compact.md) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "resolutions": ["daily"],
  "datasets": ["climate_summary"]
}
```

<!-- /tabs -->

The answer to the REST call, shortened to two of its 14 parameters and to some of the fields:

```json
{
  "metadata": {
    "counts": {"resolutions": 1, "datasets": 1, "parameters": 14},
    "warnings": []
  },
  "resolutions": {
    "daily": {
      "description": null,
      "datasets": {
        "climate_summary": {
          "description": "Daily station observations (temperature, pressure, precipitation, sunshine duration, etc.) for Germany.",
          "parameters": [
            {
              "name": "temperature_air_mean_2m",
              "name_original": "tmk",
              "unit_type": "temperature",
              "unit": "degree_celsius",
              "aggregation": "mean",
              "timestamp_position": null
            },
            {
              "name": "cloud_cover_total_mean",
              "name_original": "nm",
              "unit_type": "fraction",
              "unit": "percent",
              "unit_source": "one_eighth",
              "aggregation": "mean",
              "timestamp_position": null
            }
          ],
          "extent": {"scope": "national", "continents": ["europe"], "bbox": [5.8, 47.2, 15.1, 55.1]}
        }
      }
    }
  }
}
```

<!-- /example -->

A parameter is asked for as `resolution/dataset/name`, here `daily/climate_summary/temperature_air_mean_2m`.
[Get values](values.md) takes it as `parameters`.

## Parameters

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=dwd`

- **`network`** · text · required

  The network of that service. Example: `network=observation`

- **`resolutions`** · list · optional

  Only these resolutions, separated by commas. Example: `resolutions=daily,hourly`

- **`datasets`** · list · optional

  Only these datasets, separated by commas. Example: `datasets=climate_summary`

- **`format`** · one of `json`, `compact` · default `json`

  JSON, or [compact text](../compact.md), a table for each dataset. Example: `format=compact`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

The networks are listed by [`providers`](providers.md). Nothing is downloaded, so this route answers at once.

## The answer

`resolutions` is keyed by resolution, then `datasets`. Each of these levels and each parameter has a `description`, and
each dataset has its [`extent`](providers.md#extent).

| Parameter field | What it holds |
| --- | --- |
| `name`, `name_original` | the name to ask for, and the provider's own |
| `unit_type` | the quantity, such as `temperature` |
| `unit` | the unit `values` come back in, unless a request asks for another |
| `unit_source` | the provider's unit, which `convert_units=false` keeps; only where it differs from `unit` |
| `aggregation` | what the value is over its interval, such as `mean`, `max`, `sum` or `instant`; null if the source does not say |
| `timestamp_position` | where the timestamp sits in the interval: `instant`, `start`, `end` or `middle` ([time reference](../../data/time_reference.md)); null if the source does not say |

`metadata` names the network, what you asked for, the counts and the warnings. A tool answer that was cut has an
`answer-truncated` warning there.

<details>
<summary>Every value of `aggregation`</summary>

`instant`, `mean`, `max`, `min`, `sum`, `count`, `mean_of_max`, `mean_of_min`, `probability`, `occurrence`, `date`,
`change`, `uncertainty`, `code`, `at_max`, `quantile`, `median`, `std`. A name that states a statistic has that one, else
it is what the provider declares. A parameter's own `timestamp_position` wins over that of its dataset.

</details>

<details>
<summary>Units and the server's settings</summary>

`coverage` takes no unit options. A request's `unit_targets` or `convert_units` changes what `values` returns, not this
`unit`. The server's `WD_TS_UNIT_TARGETS` and `WD_TS_CONVERT_UNITS` do change it, as they apply to every request that
gives none. Up to 0.178.0 `unit` was the provider's unit, now `unit_source`.

The OpenAPI document types `resolutions` as one object keyed by resolution. Up to 0.205.0 the answer was that object
alone, with no `metadata`.

</details>

## Errors and caching

The answer may be reused for five minutes and has an [`ETag`](../restapi.md#caching). An error is a JSON
[problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | no `provider` or no `network` |
| 404 | `unknown-network`, `not-found` | no such provider and network; a network without parameters (`radar`, `alerts`, `storm_cells`); no such resolution or dataset |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `dependency-missing` | the server lacks a package that the network needs |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

Every parameter of a network, as tables:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/coverage" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "format=compact"
```
