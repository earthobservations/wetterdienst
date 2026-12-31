# Charts and image size

`stations`, `values`, `interpolate` and `summarize` can draw a chart (`format=html`, `png`, `jpg`, `svg` or `pdf`),
where the server's operator switched it on.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/version"
```

`plotting` of the answer says whether the server draws charts. The hosted server does not.

A server without it refuses a chart format with a 403 `charts-disabled`, before anything is read:

```json
{
  "type": "urn:wetterdienst:problem:charts-disabled",
  "title": "Forbidden",
  "status": 403,
  "detail": "This server draws no charts, so format=png is refused. It answers json, geojson, csv, ndjson, compact or parquet. Ask for one of these, or ask whoever runs this instance to switch charts on (WD_RESTAPI_PLOTTING=true).",
  "instance": "urn:wetterdienst:request:4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "request_id": "4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "errors": [
    {"type": "charts_disabled", "loc": ["query", "format"], "input": "png", "ctx": {"formats": ["json", "geojson", "csv", "ndjson", "compact", "parquet"]}, "msg": "..."}
  ]
}
```

To switch charts on, see [Run it for others](running.md#charts). The library, the command line (`--format=png`) and the
web app draw their own, and the MCP tools offer none.

<details>
<summary>What is refused, and what is not</summary>

- `detail` names the formats the route answers, and the `errors` entry for `format` has them in `ctx.formats`. The
  answer
  carries `Cache-Control: no-store`, as the operator may switch charts on without a restart: the variable (or `.env`) is
  read for every request.
- Only the chart formats are refused. A request that is also malformed is the 422 first (an unknown parameter, a `width`
  that is not positive, a `format` that is none: `PNG` is no format, a row option of `values` given twice). A chart that
  is too large, or of a network that is not served, is told that charts are off.
- `width`, `height` and `scale` of a request in a data format are ignored.
- The OpenAPI document is the same for every server: `format` keeps its chart values and says that a chart needs the
  setting.

</details>

## Image size

An image (`png`, `jpg`, `svg`, `pdf`) is refused with a 400 `image-too-large` when a side is longer than 8192 px
(`scale` applied). Any chart, the `html` page too, is refused with more than 100,000 points (`limit-exceeded`, `limit`
`image_points`).

- A chart of several parameters is 300 px tall for each, and is measured as drawn.
- The image is `width` × `height`, `scale` times as large; a chart too small for its labels is drawn larger.
- For more points, ask for fewer stations or parameters, or a shorter `timestamp`.

The limits hold for the REST API; the library and the command line draw what they are given.
