# Interpolate to a point

Estimate the values of a place that has no station, from the stations around it.

`GET /api/v1/interpolate`, and `/api/interpolate` is [the same route](versioning.md).

> [!IMPORTANT]
> An interpolated value is an estimate that no instrument measured. For the weather at a town or a station, ask
> [Find stations](stations.md), then [Get values](values.md). Do not use it for records and extremes, which blending
> flattens, or where the weather changes within a few kilometres, such as a shower or a valley.

<!-- example -->

## Example

What was the mean air temperature on 2 January 2022 at 50.0 N, 8.9 E, where no station stands?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/interpolate" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl/temperature_air_mean_2m" \
  -d "latitude=50.0" \
  -d "longitude=8.9" \
  -d "timestamp=2022-01-02"
```

**Python**

The library needs no server, but the `interpolation` extra (`pip install "wetterdienst[interpolation]"`).

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_mean_2m",
    ],
    start="2022-01-02",
    end="2022-01-02",
)
values = request.interpolate(latlon=(50.0, 8.9))
print(values.df)
```

**Command line**

```bash
wetterdienst interpolate \
  --provider=dwd \
  --network=observation \
  --parameters=daily/kl/temperature_air_mean_2m \
  --latitude=50.0 \
  --longitude=8.9 \
  --timestamp=2022-01-02
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `interpolate`, which answers [compact text](../compact.md#interpolate-and-summarize) unless told
otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/kl/temperature_air_mean_2m",
  "latitude": 50.0,
  "longitude": 8.9,
  "timestamp": "2022-01-02"
}
```

<!-- /tabs -->

The answer to the REST call, shortened to the value and to a part of `metadata`. Four stations gave it, 13 km away on
average:

```json
{
  "metadata": {
    "counts": {"stations": 4, "rows": 1},
    "warnings": []
  },
  "values": [
    {
      "station_id": "f674568e",
      "resolution": "daily",
      "dataset": "climate_summary",
      "parameter": "temperature_air_mean_2m",
      "timestamp": "2022-01-02T00:00:00.000000+00:00",
      "value": 8.0344,
      "distance_mean": 13.37,
      "taken_station_ids": ["02480", "04411", "07341", "00917"]
    }
  ]
}
```

<!-- /example -->

## How it estimates

The value is blended from the stations that surround the point, weighted by
[natural neighbour](../interpolation/method.md#which-stations-are-used). A station nearer than 1 km that has a reading
answers alone. How far a station may be depends on the quantity:

| Quantity | Stations up to |
| --- | --- |
| air temperature, humidity, pressure, wind speed, sunshine and others that vary slowly | 40 km |
| precipitation, new snow and visibility | 20 km (hourly), 15 km (minutes), 30 km (6-hourly, subdaily), 40 km (daily and coarser) |

Wind directions, weather codes, counts of days, dates and water temperatures are not interpolated; the forecast
weather codes, most counts and the dates are [summarized](summarize.md). What else is left out, how elevation is handled and why an answer can
be empty or null are under [Interpolation](../interpolation.md).

## Parameters

A request needs `provider`, `network`, `parameters`, `timestamp` and a point: `latitude` and `longitude`, or a
`station`. Separate the entries of a list with commas. A server may set its own default for some options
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
<summary>Data releases and forecast runs</summary>

<!-- parameters -->

- **`periods`** · list · optional

  The releases to read: `historical`, `recent`, `now`, `future`. Left out, they follow from `timestamp`, or are all
  there are. A release the dataset does not have is skipped with a warning, and if it has none of them the request is
  refused. Example: `periods=recent`

- **`issue`** · text · optional

  The model run of a `dwd/mosmix`, `dwd/dmo` or `dwd/swsmos` forecast. Left out, the latest one. Other networks
  ignore it. DWD keeps only recent runs, which
  [`/api/v1/issues`](issues.md) lists. Example: `issue=2026-12-01T06:00`

- **`lead_time`** · one of `short`, `long` · optional

  The forecast range of `dwd/dmo`. Left out, `short`. Other networks ignore it. Example: `lead_time=long`

<!-- /parameters -->

</details>

### Where

<!-- parameters -->

- **`latitude`** · number, -90 to 90 · optional

  The point, with `longitude`. Interpolation takes 80° south to 84° north only. Example: `latitude=50.0`

- **`longitude`** · number, -180 to 180 · optional

  The other half of the point. Example: `longitude=8.9`

- **`station`** · text · optional

  A station to use as the point, at its position and elevation. It answers alone wherever it has a reading; the
  others fill its gaps. An id no station has is a 404. Example: `station=02480`

- **`elevation`** · number · optional

  The height of the point in metres above sea level. Given, air temperature, dew point and pressure at station height
  are brought from each station's height to it, and a station of unknown height is left out for them. Example: `elevation=1500`

<!-- /parameters -->

### When

<!-- parameters -->

- **`timestamp`** · text · required

  A date or a range, in [ISO 8601](values.md#time-windows). A date covers everything it names.
  Example: `timestamp=2022-01-01/2022-01-20`

<!-- /parameters -->

### Shape of the answer

<!-- parameters -->

- **`format`** · one of `json`, `geojson`, `csv`, `compact`, `html`, `png`, `jpg`, `svg`, `pdf` · default `json`

  Data, or a chart (`html` and the image formats). Charts are [off unless the server's owner switched them
  on](charts.md). Example: `format=csv`

- **`with_stations`** · true or false · default `false`

  Add the stations the answer was made from, with their distance and height difference, in `json`. `geojson` and
  `compact` have them anyway. Example: `with_stations=true`

- **`with_metadata`** · true or false · default `false`

  Add the units of the parameters, what the quality flags mean and the settings used. A `csv` or a chart has no
  place for them.
  Example: `with_metadata=true`

- **`with_sources`** · true or false · default `false`

  List the files the values were read from, with the SHA-256 of each: see
  [the files an answer was read from](values.md#the-files-an-answer-was-read-from). Example: `with_sources=true`

<!-- /parameters -->

<details>
<summary>Units, names and charts</summary>

<!-- parameters -->

- **`convert_units`** · true or false · default `true`

  Convert to common units. `false` keeps the source's units. Example: `convert_units=false`

- **`unit_targets`** · JSON object · optional

  The unit you want per quantity ([units](../units.md)).
  With `curl`, send it with `--data-urlencode`. Example: `unit_targets={"temperature": "degree_fahrenheit"}`

- **`humanize`** · true or false · default `true`

  Readable parameter names. `false` gives the provider's own codes. Example: `humanize=false`

- **`pretty`** · true or false · default `false`

  Indent JSON and GeoJSON. Example: `pretty=true`

- **`width`** · whole number, above 0 · optional

  Width of a chart image in pixels. Example: `width=800`

- **`height`** · whole number, above 0 · optional

  Height of a chart image in pixels. Example: `height=400`

- **`scale`** · number, above 0 · optional

  Makes an image so many times as large. Example: `scale=2`

<!-- /parameters -->

</details>

### Which stations are used

<details>
<summary>How far a station may be, and how many are read</summary>

<!-- parameters -->

- **`estimate_radius`** · JSON object · optional

  The greatest distance in km for single parameters, at most 200. With `curl`, send it with `--data-urlencode`.
  Example: `estimate_radius={"precipitation_amount": 30}`

- **`estimate_radius_smooth`** · number, 0 to 200 · optional

  The greatest distance in km for quantities that vary slowly, such as air temperature. Left out, 40.
  Example: `estimate_radius_smooth=60`

- **`estimate_radius_patchy`** · number, 0 to 200 · optional

  The same for precipitation, new snow and visibility, at hourly resolution: 20 if left out, and scaled for other
  resolutions. Example: `estimate_radius_patchy=30`

- **`estimate_nearby_radius`** · number, 0 or more · default `1.0`

  A station nearer than this many km answers alone, with its reading (brought to the `elevation`, if one is given). Example: `estimate_nearby_radius=0`

- **`min_gain_of_value_pairs`** · number · optional

  Deprecated: ignored with a `deprecated-parameter` warning, and removed in 1.0. Leave it out. Example: `min_gain_of_value_pairs=0.2`

- **`num_additional_stations`** · whole number · optional

  Deprecated: ignored with a `deprecated-parameter` warning, and removed in 1.0. Leave it out. Example: `num_additional_stations=5`

<!-- /parameters -->

</details>

## The answer

| Part | When | What it holds |
| --- | --- | --- |
| `values` | always | one entry per parameter and timestamp: `value`, `distance_mean` (km) and `taken_station_ids`, the stations it was made from |
| `metadata` | always | [source, licence, credit line, your request, counts and warnings](answers.md) |
| `stations` | `with_stations=true` | the stations used, once per dataset, with `distance` (km) and `elevation_difference` (m, null where the point has no elevation) from the point |
| `settings` | `with_metadata=true` | the settings the answer was got with |

- `station_id` of a value is made up from the point, so it names no station. Entries have no `quality_flags`: a reading
  that a [quality check](../../data/plausibility.md) rejects or flags is not used.
- `metadata.request` has the `elevation` used (null for none) and `elevation_corrected`, the parameters brought to it.
- A `value` can be null: the stations with a reading then do not surround the point. A warning says so where a
  parameter has no value at any time and the stations that have a value at some time, taken together, do not surround
  the point either.
- A parameter that is not interpolated has no rows, and the warning
  `parameter-not-estimated` names it. An empty `values` is a 200, not an error.
- `format=geojson` is a [FeatureCollection](answers.md#geojson) with one feature for the point.
  A `csv` holds the rows only, the ids of a row joined by commas.

## Limits

The request is refused with a 400 when the stations within its distance are too many: the hosted server reads up to 100
stations and answers up to 500,000 rows, and has 60 seconds for a request. The distance you give is at most 200 km (scaled by the
resolution for precipitation). Narrow the distance or the window. [All limits](limits.md).

## What can go wrong

An error is a JSON [problem](errors.md): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a weather parameter or dataset the network does not have, a window that cannot be read or ends before it starts, an unknown unit, or an `elevation` where no station in reach has one |
| 400 | `limit-exceeded` | too many stations or rows |
| 400 | `image-too-large` | a chart longer than 8192 px on a side |
| 403 | `charts-disabled` | a chart format on a server that draws none |
| 404 | `unknown-network`, `not-found` | no such provider and network, station or forecast run |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or neither a `station` nor a point, or both |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `dependency-missing`, … | the server lacks a package or a key that the request needs |
| 502, 503, 504 | `upstream-…` | the data provider failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: ask for less, or retry |

## More examples

```bash
# At a height on a mountain: the temperatures of the stations around are brought to 1500 m first.
curl -G "https://wetterdienst.eobs.org/api/v1/interpolate" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl/temperature_air_mean_2m" \
  -d "latitude=47.48" \
  -d "longitude=11.06" \
  -d "elevation=1500" \
  -d "estimate_nearby_radius=0" \
  -d "timestamp=2022-01-02"

# A station as the point: its own readings, with the gaps filled from the stations around it.
curl -G "https://wetterdienst.eobs.org/api/v1/interpolate" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl/temperature_air_mean_2m" \
  -d "station=02480" \
  -d "timestamp=2022-01-01/2022-01-20" \
  -d "with_stations=true"

# Rain over three weeks, from stations up to 30 km away.
curl -G "https://wetterdienst.eobs.org/api/v1/interpolate" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=hourly/precipitation/precipitation_amount" \
  -d "latitude=52.8" \
  -d "longitude=12.9" \
  -d "timestamp=2022-01-01/2022-01-20" \
  -d "estimate_radius_patchy=30"
```
