# Find stations

Find the weather stations of a network, with the station ids that [Get values](values.md) asks for.

`GET /api/v1/stations`, and `/api/stations` is [the same route](../restapi.md#versioning).

<!-- example -->

## Example

Which stations called Dresden had a record in August 2002?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "name=Dresden" \
  -d "timestamp=2002-08"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["daily/kl"],
    start="2002-08",
    end="2002-08",
)
stations = request.filter_by_name("Dresden", rank=5)
print(stations.df)
```

**Command line**

```bash
wetterdienst stations \
  --provider=dwd \
  --network=observation \
  --parameters=daily/kl \
  --name=Dresden \
  --timestamp=2002-08
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `stations`, which answers [compact text](../compact.md) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/kl",
  "name": "Dresden",
  "timestamp": "2002-08"
}
```

<!-- /tabs -->

The answer to the REST call, shortened to the first of its three stations (the others are `01048` Dresden-Klotzsche and
`01050` Dresden-Hosterwitz) and to some of its fields:

```json
{
  "metadata": {
    "counts": {"stations": 3, "stations_matched": 3, "rows": 3},
    "warnings": []
  },
  "stations": [
    {
      "resolution": "daily",
      "dataset": "climate_summary",
      "station_id": "01051",
      "start_timestamp": "1936-01-01T00:00:00.000000+00:00",
      "latitude": 51.0249,
      "longitude": 13.775,
      "elevation": 119.0,
      "name": "Dresden-Strehlen",
      "region": "Sachsen"
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs `provider`, `network`, `parameters` and one way to [choose the stations](#choose-the-stations).
Separate the entries of a list with commas. A server may set its own default for some options
([settings](../settings.md)).

### What to read

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=dwd`

- **`network`** · text · required

  The network of that service. Example: `network=observation`

- **`parameters`** · list · required

  What to read, as `resolution/dataset` or `resolution/dataset/parameter`.
  Example: `parameters=daily/climate_summary/temperature_air_mean_2m`

<!-- /parameters -->

[Which providers and parameters are there](../../data/index.md).

<details>
<summary>Data releases</summary>

<!-- parameters -->

- **`periods`** · list · optional

  The releases to read: `historical`, `recent`, `now`, `future`. Left out, they follow from `timestamp`, or are all
  there are. A release the dataset does not have is skipped with a warning, and if it has none of them the request is
  refused. Example: `periods=recent`

<!-- /parameters -->

</details>

### Choose the stations

Use exactly one of these ways: ids, a name, a point, a box, international ids, a region, or all.

<!-- parameters -->

- **`stations`** · list · optional

  Station ids. An id the requested datasets do not have is left out and named in a warning. Example: `stations=01048,04411`

- **`name`** · text · optional

  The stations whose names match best, five unless `rank` says otherwise. Example: `name=Dresden`

- **`latitude`** · number, -90 to 90 · optional

  A point, with `longitude` and either `rank` or `distance`. Example: `latitude=50.73`

- **`longitude`** · number, -180 to 180 · optional

  The other half of the point. Example: `longitude=13.75`

- **`rank`** · whole number, 1 to 1000000 · optional

  The nearest so many stations to the point. With `name`, the best so many matches (5 if left out).
  Example: `rank=3`

- **`distance`** · number, 0 or more · optional

  All stations within so many kilometres of the point. Example: `distance=25`

- **`left`** · number, -180 to 180 · optional

  Western edge of a box on the map. A box needs all four edges. Example: `left=13`

- **`bottom`** · number, -90 to 90 · optional

  Southern edge of the box. Example: `bottom=50`

- **`right`** · number, -180 to 180 · optional

  Eastern edge of the box. Example: `right=15`

- **`top`** · number, -90 to 90 · optional

  Northern edge of the box. Example: `top=51`

- **`wmo_id`** · list · optional

  [WMO numbers](../station_ids.md). Every station that has one of them. Example: `wmo_id=10381`

- **`wigos_id`** · list · optional

  WIGOS identifiers, as the [network publishes them](../station_ids.md). Many of `dwd/observation` are German ones.
  Example: `wigos_id=0-276-3-44`

- **`icao_id`** · list · optional

  ICAO codes of aerodromes. Only where a [network publishes them](../station_ids.md): `dwd/observation` has none.
  Example: `icao_id=EDDH`

- **`region`** · list · optional

  A state or province, named as the provider lists it, in any case. A region the network does not have is refused.
  Example: `region=Hamburg`

- **`all`** · true or false · default `false`

  Every station of the requested datasets. Example: `all=true`

<!-- /parameters -->

<details>
<summary>Loose name matching</summary>

<!-- parameters -->

- **`name_threshold`** · number, 0 to 1 · default `0.8`

  How close a name has to be for `name`: `0` takes any, `1` only the exact one. Example: `name_threshold=0.6`

<!-- /parameters -->

</details>

### When

<!-- parameters -->

- **`timestamp`** · text · optional

  Lists only the stations whose record overlaps this date or range, in [ISO 8601](values.md#time-windows).
  A station whose record the provider does not date is kept.
  Example: `timestamp=2020-05-01/2020-05-05`

<!-- /parameters -->

<details>
<summary>Stations that closed just before the window</summary>

<!-- parameters -->

- **`station_window_end_buffer`** · whole number, 0 to 3660 · optional

  With `timestamp`: how many days before the window a station may have ended and still be listed. Left out, 2 days
  for data up to daily, 62 for monthly and 732 for annual. Example: `station_window_end_buffer=0`

<!-- /parameters -->

</details>

### Shape of the answer

<!-- parameters -->

- **`format`** · one of `json`, `geojson`, `csv`, `ndjson`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` · default `json`

  Data, or a chart (`html` and the image formats). Charts are [off unless the server's owner switched them
  on](../restapi.md#charts). `ndjson` and `csv` are [streamed](../restapi.md#streaming).
  Example: `format=csv`

- **`with_metadata`** · true or false · default `false`

  Add the units of the parameters and what the quality flags mean. A `csv` or a chart has no place for them.
  Example: `with_metadata=true`

- **`pretty`** · true or false · default `false`

  Indent JSON and GeoJSON. Example: `pretty=true`

<!-- /parameters -->

<details>
<summary>Charts</summary>

<!-- parameters -->

- **`width`** · whole number, above 0 · optional

  Width of a chart image in pixels. Example: `width=800`

- **`height`** · whole number, above 0 · optional

  Height of a chart image in pixels. Example: `height=400`

- **`scale`** · number, above 0 · optional

  Makes an image so many times as large. Example: `scale=2`

<!-- /parameters -->

</details>

## The answer

`metadata` says [where the data is from and what was done](../restapi.md#response-metadata). `stations` has one entry
per station and dataset:

| Field | What it holds |
| --- | --- |
| `station_id` | the id to [get values](values.md) with |
| `resolution`, `dataset` | the station list the entry is from |
| `start_timestamp`, `end_timestamp` | the record the provider lists; for a running station the end lags, a day or two for daily data, longer for monthly and annual |
| `latitude`, `longitude`, `elevation` | where it stands, in degrees and metres above sea level |
| `name`, `region` | as the provider lists them |
| `wmo_id`, `wigos_id`, `icao_id` | [international ids](station-ids.md), null where the network publishes none |
| `distance` | kilometres from your point, only with `latitude` and `longitude` |

- A field the provider does not fill is null.
- With two datasets a station has two entries; `rank` and `counts.stations` count stations, not entries.
- No match is a 200 with an empty list. An id of `stations` that the requested datasets and releases (`periods`) do not
  have is named in `metadata.warnings` (`unknown-station`).
- `format=geojson` is a [FeatureCollection](../restapi.md#what-every-endpoint-shares) with one point per entry.

## Limits

The hosted server answers up to 500,000 rows as one body and 10,000,000 as a stream (`csv`, `ndjson`), and has 60 seconds
for a request. Listing stations has no station limit; [reading their values](values.md#limits) has one.
[All limits](../restapi.md#limits).

## What can go wrong

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a weather parameter or dataset the network does not have, a window that cannot be read or ends before it starts, an unknown region |
| 400 | `limit-exceeded` | more rows than one answer may have |
| 400 | `image-too-large` | a chart longer than 8192 px on a side |
| 403 | `charts-disabled` | a chart format on a server that draws none |
| 404 | `unknown-network` | no such provider and network |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or not exactly one way to choose stations |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `credential-missing`, … | the server lacks a key or a package that the network needs |
| 502, 503, 504 | `upstream-…` | the data provider failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: ask for less, or retry |

## More examples

```bash
# The two stations nearest a point that had a record in August 2002.
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "latitude=50.73" \
  -d "longitude=13.75" \
  -d "rank=2" \
  -d "timestamp=2002-08"

# Every station of a dataset, as CSV.
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "all=true" \
  -d "format=csv"

# A misspelled name that finds nothing by default, matched loosely.
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "name=Drezden" \
  -d "name_threshold=0.7"

# The stations of the ICON forecast.
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=dmo" \
  -d "parameters=hourly/icon/temperature_air_2m" \
  -d "all=true"
```
