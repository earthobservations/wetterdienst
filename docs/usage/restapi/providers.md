# List the providers

See which weather services there are, what each network holds and how its data may be used.

`GET /api/v1/providers`, and `/api/providers` is [the same route](../restapi.md#versioning).

<!-- example -->

## Example

Which networks does the German Weather Service have, and what is its credit line?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/providers" \
  -d "provider=dwd"
```

**Python**

The library needs no server. `discover()` answers the networks in another shape, keyed by provider.

```python
from wetterdienst import Wetterdienst

print(Wetterdienst.discover()["dwd"])
```

**Command line**

```bash
wetterdienst providers --provider=dwd
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `providers`, which answers [compact text](../compact.md#providers) unless told otherwise:

```json
{
  "provider": "dwd"
}
```

<!-- /tabs -->

The answer to the REST call, shortened to one of DWD's networks and to some of
the fields:

```json
{
  "metadata": {
    "counts": {"providers": 1, "networks": 13, "parameters": 363},
    "warnings": []
  },
  "providers": [
    {
      "provider": "dwd",
      "name_short": "DWD",
      "name_english": "German Weather Service",
      "country_code": "DE",
      "license": {"spdx_id": "CC-BY-4.0"},
      "attribution": "Source: Deutscher Wetterdienst",
      "networks": [
        {
          "network": "observation",
          "kind": "observation",
          "extent": {"scope": "national", "continents": ["europe"], "bbox": [5.8, 47.2, 15.1, 55.1]},
          "auth": false,
          "configured": true,
          "date_required": false,
          "parameters": 246
        }
      ]
    }
  ]
}
```

<!-- /example -->

## Parameters

All are optional. Without any, the answer lists every provider. Nothing is downloaded, so it answers at once.

<!-- parameters -->

- **`provider`** · text · optional

  Only this provider. Example: `provider=dwd`

- **`format`** · one of `json`, `compact` · default `json`

  JSON, or [compact text](../compact.md#providers), about 60 % of the size. Example: `format=compact`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

`providers` has one entry per provider, and each has its `networks`.

| Provider | What it holds |
| --- | --- |
| `provider`, `name_short`, `name_english`, `name_local` | the name to send as `provider`, and the names it goes by |
| `country`, `country_code` | the country of the agency that runs it (ISO 3166-1 alpha-2, null for several countries) |
| `license` | the terms it publishes its data under, as in [`metadata`](../restapi.md#response-metadata) |
| `attribution` | the credit line to cite, null where the provider states none |

| Network | What it holds |
| --- | --- |
| `network`, `kind` | the name to send as `network`, and [what it is](#what-kind-says) |
| `extent` | [where its stations are](#extent) |
| `url`, `copyright` | where the provider publishes the data, and the rights holder's notice |
| `auth`, `configured` | whether it needs credentials, and whether the server has them |
| `date_required` | whether a dataset of it needs a `timestamp` |
| `parameters` | how many parameters it has in all its datasets |

A provider's country is not where its data is: DWD is German, and its forecasts cover every continent.

### What `kind` says

- `observation`, `forecast`, `derived`: a network with stations and values. `stations`, `values`, `statistics`,
  `interpolate`, `summarize` and `coverage` take it; `history` takes `dwd/observation` only.
- `radar`, `alerts`, `storm_cells`: a network without stations (`dwd/radar`, `dwd/alerts`, `dwd/storm_cells`). It has its
  own routes ([radar](radar.md), [warnings](alerts.md), [storm cells](storm-cells.md)), and those above answer a 404.

`configured` does not say that the provider accepts the credentials: ask [`/api/v1/auth`](server.md#check-credentials)
for one network.

## Extent

`extent` says where the stations of a network are.

| Member | What it says |
| --- | --- |
| `scope` | `global` (stations on at least five continents), `national` (one country, with its territories) or `regional` (between the two) |
| `continents` | the continents the network is meant to serve, in alphabetical order |
| `country_codes` | only for `regional`, where the list is short and exact |
| `bbox` | `[west, south, east, north]` in degrees, around every station |

<details>
<summary>How exact the extent is</summary>

- `continents` is declared by hand: a few outlying territories may be named or left out. The `bbox` and the station
  list are the exact answer.
- A territory is named where the network has stations there: the Canary Islands and Madeira are `africa` (AEMET, IPMA),
  Greenland and the Caribbean `north_america`, Guam and Hawaii `oceania`, Turkey `europe` and, east of 34° E, `asia`.
- An overseas territory counts for its sovereign: Réunion is `FR`.
- A national network has no `country_codes`: its country is the provider's `country_code`.
- The `bbox` does not cross the antimeridian: a network with stations on both sides of it has the wide box.
- Tests hold the extent to the station list where it can be read without a credential: every station is in the `bbox`,
  which is no more than 5 degrees wider than the stations on any side.
- `aemet/observation`, `knmi/observation`, `metno/frost`, `metoffice/observation` and DWD's `radar`, `alerts` and
  `storm_cells` are declared from the provider's documentation, so their boxes are wider than they need be.
- A `bbox` of whole degrees is written without `.0`; a `global` one is the whole Earth. Each continent named has a station
  near its box, and a `global` network has stations on five.
- The extent changes no answer: `stations` still lists what the network has.
- A dataset with fewer stations than its network has an extent of its own, inside the network's: `dwd/dmo` is global by
  its `icon` dataset, while `icon_eu` is regional. [`coverage`](coverage.md) gives each dataset its extent.

</details>

## Errors and caching

The answer may be reused for five minutes and has an [`ETag`](../restapi.md#caching). An error is a JSON
[problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 404 | `not-found` | no such provider |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

A network the server cannot import (a broken package) is left out, as is a provider with no other network, and
`metadata.warnings` says why. `coverage` or `auth` of that network answers a 500, or a 501 where an optional package is
missing.

## More examples

The licence and credit line of every provider, as a table:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/providers" \
  -d "format=compact"
```
