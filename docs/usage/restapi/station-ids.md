# Look up station ids

Find the stations of every provider that carry a WMO number, a WIGOS identifier or an ICAO code.

`GET /api/v1/station-ids`, and `/api/station-ids` is [the same route](../restapi.md#versioning).

Which networks publish these ids, and how the ids relate: [Find a station by id](../station_ids.md).

<!-- example -->

## Example

Where is the station with WMO number `10381`, Berlin-Dahlem?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/station-ids" \
  -d "wmo_id=10381"
```

**Python**

The library needs no server.

```python
from wetterdienst.core.station_search import find_stations_by_id

result = find_stations_by_id(wmo_id="10381")
print(result.df)
```

**Command line**

```bash
wetterdienst station-ids --wmo-id=10381
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `station_ids`, which answers [compact text](../compact.md#station-ids) unless told otherwise:

```json
{
  "wmo_id": ["10381"]
}
```

<!-- /tabs -->

The answer to the REST call, shortened to the first of six stations (at the time of writing) and to a part of
`metadata`. The others are DWD's stations in MOSMIX, DMO, POI and the observations, and NOAA's `GM000003319`:

```json
{
  "metadata": {
    "counts": {"stations": 6, "stations_matched": 6},
    "warnings": []
  },
  "stations": [
    {
      "provider": "dwd",
      "network": "derived",
      "resolution": "daily",
      "dataset": "soil",
      "station_id": "00403",
      "name": "Berlin-Dahlem (FU)",
      "latitude": 52.45,
      "longitude": 13.3,
      "elevation": 51.0,
      "wmo_id": "10381",
      "wigos_id": null,
      "icao_id": null,
      "matched_by": "wmo_id",
      "match": "direct"
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs at least one of `wmo_id`, `wigos_id` and `icao_id`. Separate the entries of a list with commas.

### The ids to find

<!-- parameters -->

- **`wmo_id`** · list · optional

  WMO numbers of five digits; `1001` is read as `01001`. Example: `wmo_id=10381,10147`

- **`wigos_id`** · list · optional

  WIGOS identifiers. One of WMO's own issuer, `0-20000-0-10381`, finds the WMO number `10381` too.
  Example: `wigos_id=0-20000-0-10381`

- **`icao_id`** · list · optional

  ICAO codes of aerodromes, in any case. The WMO numbers of the stations found are searched too.
  Example: `icao_id=EDDH`

<!-- /parameters -->

### Narrow the search

<!-- parameters -->

- **`provider`** · text · optional

  Only the networks of this provider. Example: `provider=dwd`

- **`network`** · text · optional

  Only networks of this name. With `provider`, that one network. Example: `network=observation`

<!-- /parameters -->

### Shape of the answer

<!-- parameters -->

- **`format`** · one of `json`, `csv`, `compact` · default `json`

  JSON, the table alone, or [compact text](../compact.md#station-ids). Example: `format=csv`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

JSON has `metadata` and `stations`, one entry per station and network. `csv` is the table alone, with the licences,
the counts and the codes of the warnings in the headers.

| Field | What it holds |
| --- | --- |
| `provider`, `network`, `station_id` | what to [get values](values.md) with |
| `resolution`, `dataset` | the station list that was read |
| `name`, `latitude`, `longitude`, `elevation` | as the provider lists the station |
| `wmo_id`, `wigos_id`, `icao_id` | the ids of the station, null where the provider publishes none |
| `matched_by` | the id that matched |
| `match` | `direct` for the id you asked for, `equivalent` for one that means the same |

- No row means no station in the lists that were read has the id. That is an answer, not an error.
- `metadata` differs from that of the other endpoints: `providers` holds the licence and credit line of each provider in
  the answer, and `searched` every network that was asked ([all of it](../station_ids.md#the-answer)).
- A network that could not be read, or whose key the server does not have, is left out and named in
  `metadata.warnings` and `searched`.

## Limits

The first search reads the station lists of every network, about 9 seconds; the same search again takes about a second.
[All limits](../restapi.md#limits).

## What can go wrong

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 404 | `unknown-network` | `provider` and `network` name no network that lists these ids |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or no id |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 502, 503, 504 | `upstream-…` | every provider asked failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

```bash
# An ICAO code also finds stations listed by their WMO number only.
curl -G "https://wetterdienst.eobs.org/api/v1/station-ids" \
  -d "icao_id=EDDH"

# A WIGOS identifier of WMO's own issuer is the WMO number as well.
curl -G "https://wetterdienst.eobs.org/api/v1/station-ids" \
  -d "wigos_id=0-20000-0-10381"

# Only DWD's networks, as a table.
curl -G "https://wetterdienst.eobs.org/api/v1/station-ids" \
  -d "wmo_id=10381" \
  -d "provider=dwd" \
  -d "format=csv"
```
