# Get radar images

Draw DWD's precipitation radar on a map: a loop of the last hours and the forecast of the next two.

`GET /api/v1/radar/frames` and `GET /api/v1/radar/frame`; `/api/radar/...` is [the same](../restapi.md#versioning).

They serve the RV composite over Germany. First list the frames, then fetch each image.

<!-- example -->

## Example

Which frames are there, and what does one look like?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/radar/frames" \
  -d "past=10"

# time and run are those of a frame in the list above (DWD keeps about two days)
curl -G "https://wetterdienst.eobs.org/api/v1/radar/frame" \
  -d "time=2026-12-24T17:50:00Z" \
  -d "run=2026-12-24T17:50:00Z" \
  -o frame.png
```

The list of 24 December 2026, shortened to one analysis and one forecast frame and one of the seven legend classes, and
without `metadata` and `product`:

```json
{
  "run": "2026-12-24T17:50:00Z",
  "image": {
    "crs": "EPSG:3857",
    "bounds": {"west": 1.4633, "south": 45.6823, "east": 18.7316, "north": 56.2194},
    "width": 1200, "height": 1169, "media_type": "image/png"
  },
  "legend": {
    "unit": "millimeter_per_hour", "unit_symbol": "mm/h", "transparent_below": 0.1,
    "classes": [{"lower": 0.1, "upper": 0.5, "color": "#c7e9b4", "label": "0.1 to under 0.5 mm/h"}]
  },
  "frames": [
    {"time": "2026-12-24T17:40:00Z", "run": "2026-12-24T17:40:00Z", "lead_minutes": 0, "kind": "observation"},
    {"time": "2026-12-24T19:50:00Z", "run": "2026-12-24T17:50:00Z", "lead_minutes": 120, "kind": "forecast"}
  ]
}
```

<!-- /example -->

Neither route is an [MCP](../mcp.md) tool, and the command line has no such call: `wetterdienst radar` lists radar
sites.

## Parameters of the frame list

<!-- parameters -->

- **`product`** · one of `rv` · default `rv`

  The radar product. Example: `product=rv`

- **`past`** · whole number, 0 to 360 · default `120`

  Minutes of analysis before the newest run, a frame every 5 minutes. Example: `past=30`

- **`forecast`** · true or false · default `true`

  Add the 24 forecast frames of the newest run, to 120 minutes ahead. Example: `forecast=false`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

## Parameters of one image

<!-- parameters -->

- **`product`** · one of `rv` · default `rv`

  The radar product. Example: `product=rv`

- **`time`** · text · required

  The instant the frame is valid at (UTC), a multiple of 5 minutes. Example: `time=2026-12-24T17:50:00Z`

- **`run`** · text · optional

  The run the frame is read from, so that it never changes. Left out, a later time is a forecast of the newest run. Example: `run=2026-12-24T17:50:00Z`

<!-- /parameters -->

## The answer

| Part of the list | What it holds |
| --- | --- |
| `frames` | `time`, `run`, `lead_minutes` and `kind`: `observation` (the radar analysis) or `forecast` |
| `image` | the images' `bounds` in WGS84, size and `crs` |
| `legend` | the colours of the rain classes in mm/h; `upper` is null in the highest |
| `run`, `product`, `metadata` | the newest run, the product and [source and licence](../restapi.md#response-metadata) |

An image is a PNG of 1200 x 1169 pixels, about 35 KB. Where it rains less than
0.1 mm/h, or there is no data, it is transparent: the two look alike.

- The images are in Web Mercator: put them on the `bounds` (a Leaflet `ImageOverlay` takes them as they are), and warp
  them again for another projection.
- A pixel is a class of the rate, not a reading. A forecast is DWD's extrapolation of the rain's movement, not a model.
- The headers `X-Wetterdienst-Radar-Time`, `X-Wetterdienst-Radar-Run`, `X-Wetterdienst-License` and
  `X-Wetterdienst-Attribution` say what an image is.

A newest run older than 20 minutes is a `radar-stale` warning in `metadata`. [How the images are
made](../../data/provider/dwd/radar/index.md#radar-frames-on-the-rest-api).

## Limits and caching

- The forecast is served for the newest three runs only.
- Load frames about 5 at a time: by default a server works on 20 requests at once.
- A frame with a `run` may be reused for an hour (`max-age=3600`), one without for a minute, and the list for a minute.
  All have an [`ETag`](../restapi.md#caching), except a stale list, which carries no cache header.

## Errors

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a `time` or `run` that cannot be read or is no multiple of 5 minutes, or a `time` not 0 to 120 minutes after the `run` |
| 404 | `not-found` | a run DWD does not list, or a forecast of an older run |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, such as `past` above 360 |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `dependency-missing` | the server lacks the `radar` extra |
| 502, 503, 504 | `upstream-…` | DWD failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: retry |

## More examples

The analysis alone, the last half hour:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/radar/frames" \
  -d "past=30" \
  -d "forecast=false"
```
