# Get storm cells

See the thunderstorm cells that DWD's radar has found, with how severe each is and where it moves.

`GET /api/v1/storm-cells`, and `/api/storm-cells` is [the same route](versioning.md).

> [!IMPORTANT]
> Germany and its surroundings only, and live: a new scan comes every 5 minutes, and the newest is 5
> to 15 minutes old. Most scans hold no cell. DWD keeps about 48 hours, and there is no archive. For
> decisions about safety, use DWD's own warnings: this copy can be late or incomplete.

<!-- example -->

## Example

Is there a thunderstorm within 25 km of Aachen?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/storm-cells" \
  -d "latitude=50.78" \
  -d "longitude=6.08" \
  -d "distance=25" \
  -d "track=false"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest

cells = DwdStormCellsRequest(latitude=50.78, longitude=6.08, distance=25, track=False).query()
print(cells.df)
```

**Command line**

```bash
wetterdienst storm-cells \
  --latitude=50.78 \
  --longitude=6.08 \
  --distance=25 \
  --track=false
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `storm_cells`, which answers [compact text](../compact.md#storm-cells) unless told
otherwise:

```json
{
  "latitude": 50.78,
  "longitude": 6.08,
  "distance": 25,
  "track": false
}
```

<!-- /tabs -->

What this call answered for the scan of 17 November 2026, 20:25 UTC, shortened to some of the fields. A day without
storms answers `"cells": []`:

```json
{
  "metadata": {
    "counts": {"stations": 0, "rows": 1},
    "warnings": []
  },
  "reference_time": "2026-11-17T20:25:00.000000+00:00",
  "cells": [
    {
      "cell_id": "38",
      "severity": 1,
      "severity_label": "moderate",
      "hail_flag": 1,
      "heavy_rain_flag": 0,
      "gust_flag": 1,
      "centroid_latitude": 50.81101,
      "centroid_longitude": 6.16532,
      "cell_speed_kmh": 105.886,
      "direction_degrees": 68.6,
      "max_estimated_gust_kmh": 89.322
    }
  ]
}
```

<!-- /example -->

## An empty answer

`reference_time` says which scan it is of. `metadata.warnings` says what an empty `cells` means:

| Warning | Meaning |
| --- | --- |
| none | the scan holds no cell |
| `no-storm-cells-for-place` | it holds cells, but none in your place or of your `min_severity` |
| `scan-stale` | the newest scan is over 20 minutes older than the time asked for, so this is no all-clear |

## Parameters

All are optional. A place is a point or a box, not both.

### Where

<!-- parameters -->

- **`latitude`** · number, -90 to 90 · optional

  The point, with `longitude`. Cells whose outline contains it. Example: `latitude=50.78`

- **`longitude`** · number, -180 to 180 · optional

  The other half of the point. Example: `longitude=6.08`

- **`distance`** · number, 0 or more · optional

  With a point, also the cells whose outline comes within so many kilometres. Left out, 0. Example: `distance=25`

- **`left`** · number, -180 to 180 · optional

  Western edge of a box on the map. A box needs all four edges. Example: `left=8.0`

- **`bottom`** · number, -90 to 90 · optional

  Southern edge of the box. Example: `bottom=47.5`

- **`right`** · number, -180 to 180 · optional

  Eastern edge of the box. Example: `right=13.8`

- **`top`** · number, -90 to 90 · optional

  Northern edge of the box. Example: `top=50.6`

<!-- /parameters -->

### Which and how

<!-- parameters -->

- **`min_severity`** · whole number, 0 to 3 · optional

  Only this severity and above: 0 weak, 1 moderate, 2 severe, 3 extreme. Example: `min_severity=2`

- **`timestamp`** · text · optional

  The newest scan at or before this instant (ISO 8601, UTC without an offset), within the last 48 hours. Left out, the newest. Example: `timestamp=2026-12-24T12:00`

- **`track`** · true or false · default `true`

  Add each cell's forecast `track`, 12 positions to 60 minutes ahead. Example: `track=false`

- **`geometry`** · one of `outline`, `centroid` · default `outline`

  Each cell's `geometry` as its outline or as the point of its centre. A place is always matched against the outline. Example: `geometry=centroid`

- **`format`** · one of `json`, `geojson`, `csv`, `compact` · default `json`

  JSON, GeoJSON, a CSV table or [compact text](../compact.md#storm-cells). Example: `format=geojson`

- **`pretty`** · true or false · default `false`

  Indent JSON and GeoJSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

`cells` has one entry per cell. The fields you need first:

| Field | What it holds |
| --- | --- |
| `severity`, `severity_label` | 0 to 3: `weak`, `moderate`, `severe`, `extreme` |
| `hail_flag`, `heavy_rain_flag`, `gust_flag` | 0 for none, higher for more: hail up to 2, rain and gusts up to 3 |
| `centroid_latitude`, `centroid_longitude`, `covered_area_km2` | where it is and how large |
| `cell_speed_kmh`, `direction_degrees` | how fast it moves and towards where (clockwise from north, calculated) |
| `track` | DWD's forecast of the centre, not an observation |
| `code` | tells one cell through the scans; `cell_id` is reused |

All [26 columns](../../data/provider/dwd/storm_cells/index.md#what-a-row-holds) are on the data page.

## Errors

The answer carries no cache header. An error is a JSON [problem](errors.md): read `type` for the kind and
`detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a `timestamp` that cannot be read or is older than 48 hours, or a box that is no box |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, half a point or box, a point with a box, `distance` without a point |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 502, 503, 504 | `upstream-…` | DWD failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

The severe cells of southern Germany, as points:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/storm-cells" \
  -d "left=8" \
  -d "bottom=47.5" \
  -d "right=13.8" \
  -d "top=50.6" \
  -d "min_severity=2" \
  -d "geometry=centroid"
```
