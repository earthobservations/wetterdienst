# List forecast runs

See which model runs of a forecast there are, to ask [Get values](values.md) for one of them with `issue`.

`GET /api/v1/issues`, and `/api/issues` is [the same route](../restapi.md#versioning).

<!-- example -->

## Example

Which runs of MOSMIX-L are there for Hamburg-Fuhlsbüttel, station `10147`?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/issues" \
  -d "provider=dwd" \
  -d "network=mosmix" \
  -d "station=10147"
```

**Python**

The library needs no server.

```python
from wetterdienst import Settings
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest

print(DwdMosmixRequest.available_issues("10147", Settings()))
```

**Command line**

```bash
wetterdienst issues \
  --provider=dwd \
  --network=mosmix \
  --station=10147
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `issues`, which answers [compact text](../compact.md) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "mosmix",
  "station": "10147"
}
```

<!-- /tabs -->

The answer on 24 December 2026, shortened to the last two of its eight runs and to a part of `metadata`. DWD keeps the
recent runs only, so yours lists others:

```json
{
  "metadata": {
    "counts": {"stations": 1, "rows": 8},
    "warnings": []
  },
  "issues": [
    "2026-12-24T09:00:00.000000+00:00",
    "2026-12-24T15:00:00.000000+00:00"
  ]
}
```

<!-- /example -->

## Parameters

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=dwd`

- **`network`** · text · required

  The network of that service. Example: `network=mosmix`

- **`station`** · text · required

  The station id, of at most 32 letters, digits, `_`, `-` and `.`. Example: `station=10147`

- **`dataset`** · one of `icon`, `icon_eu`, `large`, `small`, `snow` · optional

  The product: `large` (default), `small` or `snow` for MOSMIX, `icon` (default) or `icon_eu` for DMO. Refused for SWSMOS. Example: `dataset=small`

- **`lead_time`** · one of `short`, `long` · optional

  The forecast range of `dwd/dmo`: `short` (default, 78 h) or `long` (168 h). Refused for MOSMIX and SWSMOS. Example: `lead_time=short`

- **`format`** · one of `json`, `compact` · default `json`

  JSON, or [compact text](../compact.md), a table of the runs. Example: `format=compact`

<!-- /parameters -->

## Which runs there are

Only DWD's `mosmix`, `dmo` and `swsmos` list their runs.

| `network` | `dataset` | The `station` |
| --- | --- | --- |
| `mosmix` | `large` (MOSMIX-L) | has its own runs |
| `mosmix` | `small` (MOSMIX-S), `snow` (MOSMIX-SNOW) | one file holds every station, so any id lists the runs |
| `dmo` | `icon`, `icon_eu` | has its own runs |
| `swsmos` | none | one file holds every road station, so any id lists the runs |

`icon_eu` has no `long` run. `metadata.warnings` names a station that the product does not cover (`unknown-station`),
and the answer lists no run for it.

MOSMIX-SNOW lists no run from May to October, or without snow, and no warning says so.

## Errors

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a `dataset` or `lead_time` that the network does not take |
| 404 | `unknown-network` | no such provider and network |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, such as a `station` that is no id |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `not-implemented` | a network that lists no runs |
| 502, 503, 504 | `upstream-…` | DWD failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

The runs of the road forecast, which holds every road station:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/issues" \
  -d "provider=dwd" \
  -d "network=swsmos" \
  -d "station=A006"
```

<details>
<summary>MOSMIX-S, MOSMIX-SNOW and DMO</summary>

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/issues" \
  -d "provider=dwd" \
  -d "network=mosmix" \
  -d "station=10147" \
  -d "dataset=small"

curl -G "https://wetterdienst.eobs.org/api/v1/issues" \
  -d "provider=dwd" \
  -d "network=mosmix" \
  -d "station=Z914" \
  -d "dataset=snow"

curl -G "https://wetterdienst.eobs.org/api/v1/issues" \
  -d "provider=dwd" \
  -d "network=dmo" \
  -d "station=10147"
```

</details>
