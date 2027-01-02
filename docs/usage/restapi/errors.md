# Errors

Every error of `/api/v1` and `/api` is a JSON problem ([RFC 9457](https://www.rfc-editor.org/info/rfc9457/)), sent as
`application/problem+json`.

`coverage` asked with `provider=dwd` and no `network`, for instance, answers 400 with:

```json
{
  "type": "urn:wetterdienst:problem:request-refused",
  "title": "Bad Request",
  "status": 400,
  "detail": "coverage describes one network, so both provider and network are required. To list the providers and their networks, use /api/providers.",
  "instance": "urn:wetterdienst:request:4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "request_id": "4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "code": "network-required"
}
```

| Member | Use it for |
| --- | --- |
| `type` | branch on it: the kind of error, part of the contract |
| `status` | the HTTP status |
| `detail` | a sentence to show; its wording is not part of the contract |
| `code` | a finer kind, where there is one (below) |
| `request_id` | quote it when you report a failure |

`detail` is always text, one line for each thing wrong. The MCP endpoint answers its own errors as JSON-RPC, except the
[host check](running.md#allowed-hosts), which is a problem too.

## Statuses

| Status | When | Retry? |
| --- | --- | --- |
| 400 | understood, but cannot be served as phrased (a window that ends before it starts, a weather parameter, dataset or resolution the network does not have, a point out of range, a `Host` the server does not answer to) | no, change the request |
| 403 | a [chart](charts.md) on a server that draws none | no |
| 404 | a provider, network, station, forecast run or path that does not exist, or a resolution or dataset asked of `coverage` | no |
| 405 | method not allowed for the path | no |
| 422 | malformed: an unknown or invalid parameter, not exactly one selection, a map of stations without positions | no, change the request |
| 500 | the server's own defect; the body names the exception's type only | report it |
| 501 | the server lacks a credential or an optional package | whoever runs it must act |
| 502 | the provider failed or sent what the server cannot read | yes |
| 503 | no connection to the provider, or the server is busy | yes |
| 504 | the provider or the server ran out of time | yes |

A 502, 503 or 504 carries `Retry-After`: 30 seconds, but `upstream-quota-exhausted` says its own wait (below). The
server limits no rate and sends no 429; a proxy may, and the [web app](../../web-app/run-your-own.md#rate-limit) does
(`urn:wetterdienst:problem:rate-limited`).

<details>
<summary>The quota's Retry-After, and the app's own problems</summary>

- `upstream-quota-exhausted` carries the wait the provider sent (`Retry-After` as seconds or a date, `RateLimit-Reset`,
  `X-RateLimit-Reset`; not if it is not positive or past a day), else 60 seconds for a 429 and 600 for a quota known to
  be used up. A 429 of any provider is this kind.
- A map (`html`, `png`, `jpg`, `svg`, `pdf`) of stations none of which has a position (`dwd/derived`'s
  `monthly/climate_correction_factor`, `dwd/pollen`) is a 422 whose `detail` says to ask for `json`, `csv` or
  `geojson`, with an `errors` entry for `format`.
- The web app's `/api` proxy passes the backend's answers on as they are, with `X-Request-ID` and `Retry-After`. When it
  cannot reach the backend it answers `urn:wetterdienst:problem:backend-unreachable`, a 502. The backend cannot answer
  that kind, so it is not in the table below.

</details>

## Validation errors

A 422 also has `errors`, one entry for each invalid parameter; `loc` names it.

```json
{
  "type": "urn:wetterdienst:problem:invalid-parameters",
  "title": "Unprocessable Content",
  "status": 422,
  "detail": "limit: Input should be greater than or equal to 1",
  "instance": "urn:wetterdienst:request:4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "request_id": "4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "errors": [
    {"type": "greater_than_equal", "loc": ["query", "limit"], "msg": "Input should be greater than or equal to 1", "input": "0", "ctx": {"ge": 1}}
  ]
}
```

## Types

`type` is `urn:wetterdienst:problem:<kind>`: a name, not an address. A kind keeps its status.

| Status | Type | When |
| --- | --- | --- |
| 422 | `urn:wetterdienst:problem:invalid-parameters` | an unknown, malformed or invalid parameter, or not one selection |
| 400 | `urn:wetterdienst:problem:request-refused` | cannot be served as phrased |
| 400 | `urn:wetterdienst:problem:limit-exceeded` | over a [limit](limits.md); `limit`, `maximum`, `requested` say which |
| 400 | `urn:wetterdienst:problem:image-too-large` | a chart over 8192 px on a side |
| 403 | `urn:wetterdienst:problem:charts-disabled` | [charts](charts.md) are off on this server |
| 400 | `urn:wetterdienst:problem:host-not-allowed` | the `Host` is not one the server answers to |
| 400 | `urn:wetterdienst:problem:origin-not-allowed` | the `Origin` of an MCP request is not allowed |
| 404 | `urn:wetterdienst:problem:not-found` | a station, forecast run or path, or a resolution or dataset of `coverage` |
| 404 | `urn:wetterdienst:problem:unknown-network` | the provider and network are not served |
| 405 | `urn:wetterdienst:problem:method-not-allowed` | method not allowed |
| 501 | `urn:wetterdienst:problem:not-implemented` | the server does not do it, such as a network's station history |
| 501 | `urn:wetterdienst:problem:dependency-missing` | an optional package is missing |
| 501 | `urn:wetterdienst:problem:credential-missing` | the provider needs a credential the server lacks |
| 501 | `urn:wetterdienst:problem:credential-rejected` | the provider rejected the server's credential |
| 501 | `urn:wetterdienst:problem:not-configured` | the server is not set up for it |
| 502 | `urn:wetterdienst:problem:upstream-failed` | the provider failed or sent the unreadable |
| 503 | `urn:wetterdienst:problem:server-busy` | too many requests at once; the request was not started |
| 503 | `urn:wetterdienst:problem:not-ready` | only `GET /ready`: settings or cache are broken; `checks` names what |
| 503 | `urn:wetterdienst:problem:upstream-unreachable` | no connection to the provider |
| 503 | `urn:wetterdienst:problem:upstream-quota-exhausted` | the key's quota or rate limit is used up |
| 504 | `urn:wetterdienst:problem:upstream-timeout` | the provider did not answer in time |
| 504 | `urn:wetterdienst:problem:request-timeout` | the server ran out of time; what it fetched is cached |
| 500 | `urn:wetterdienst:problem:internal-error` | the server's defect; the cause is in its log |

## The `code` of a problem

`type` is coarse on purpose: an unknown weather parameter and a reversed window are both `request-refused`. `code` is
finer.

```json
{
  "type": "urn:wetterdienst:problem:request-refused",
  "title": "Bad Request",
  "status": 400,
  "detail": "the interval in timestamp ends before it starts",
  "instance": "urn:wetterdienst:request:4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "request_id": "4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "code": "reversed-time-interval"
}
```

The same code ends an MCP tool's error (`... (code: reversed-time-interval)`) and is on the Python exception
(`except WetterdienstError as e: e.code`, from `wetterdienst.exceptions`). The command line prints the error text on
stderr. A code is never reused; a new one is an addition.

| Code | Type | When |
| --- | --- | --- |
| `invalid-request` | `request-refused` | cannot be served, no finer kind |
| `invalid-parameter` | `request-refused` | a parameter the provider lacks or that is misshaped |
| `invalid-enumeration` | `request-refused` | no member of an enumeration |
| `no-parameters-found` | `request-refused` | no parameter of the request is found |
| `no-periods-found` | `request-refused` | none of the periods is published |
| `invalid-start-end` | `request-refused` | start and end do not fit |
| `reversed-time-interval` | `request-refused` | a window that ends before it starts |
| `invalid-time-interval` | `request-refused` | a time interval that cannot be used |
| `missing-time-interval` | `request-refused` | a computation given no window |
| `date-required` | `request-refused` | a dataset queried by window, asked without one |
| `invalid-bounding-box` | `request-refused` | borders the wrong way round |
| `location-out-of-range` | `request-refused` | a point outside what is covered |
| `station-lacks-parameters` | `request-refused` | a station with none of the parameters |
| `unknown-region` | `request-refused` | a region the list does not have |
| `no-regions` | `request-refused` | a network whose stations have no region |
| `no-stations-with-elevation` | `request-refused` | no station in reach reports an elevation |
| `parameter-not-carried` | `request-refused` | a forecast run never carries the parameter |
| `unknown-format` | `request-refused` | an output format nothing renders |
| `row-selection-refused` | `request-refused` | a `filter`, `sort`, `first`, `by` or `timezone` this request cannot apply |
| `date-out-of-range` | `request-refused` | a date at the edge of what a datetime holds |
| `network-required` | `request-refused` | `coverage` without `provider` and `network` |
| `invalid-option` | `request-refused` | a refused value of `unit_targets`, `value_limits`, `plausibility`, ... |
| `ndjson-refused` | `request-refused` | `format=ndjson` with `with_stations` |
| `invalid-row-selection` | `invalid-parameters` | a `filter`, `sort`, `first`, `by` or `timezone` the parameters refuse |
| `no-station-positions` | `invalid-parameters` | a map of stations without positions |
| `not-found` | `not-found` | does not exist, no finer kind |
| `provider-not-found` | `not-found` | a provider not in the list (no route raises it today) |
| `network-not-found` | `unknown-network` or `not-found` | a provider and network not served |
| `station-not-found` | `not-found` | a station not in the list |
| `metadata-not-found` | `not-found` | a resolution or dataset the provider lacks |
| `issue-not-found` | `not-found` | a forecast run the source does not list |
| `product-out-of-season` | `not-found` | a seasonal product (MOSMIX-SNOW) has no run listed |
| `radar-frame-not-found` | `not-found` | DWD holds no radar frame at that time |
| `not-implemented` | `not-implemented` | not done for the network |
| `not-configured` | `not-configured` | the server is not set up |
| `missing-dependency` | `dependency-missing` | an optional package is not installed |
| `unsupported-dependency` | `dependency-missing` | installed, but too old |
| `bufr-reader-missing` | `dependency-missing` | the BUFR readers are not there |
| `credential-missing` | `credential-missing` | a credential is needed |
| `credential-rejected` | `credential-rejected` | the provider rejected it |
| `upstream-error` | `upstream-failed` | the provider failed, no finer kind |
| `meta-file-not-found` | `upstream-failed` | a description file is not there |
| `meta-file-format` | `upstream-failed` | a description file has another layout |
| `product-file-not-found` | `upstream-failed` | a listed product file is not there |
| `download-failed` | `upstream-failed` or `upstream-timeout` | a download failed or timed out |
| `station-listing-incomplete` | `upstream-failed` | a station not found while a listing was missing |
| `region-listing-incomplete` | `upstream-failed` | the same, for a region |
| `no-internet` | `upstream-unreachable` | no connection to the provider |
| `provider-rate-limit` | `upstream-quota-exhausted` | the provider limits the server |

`code` comes with a problem from a library exception or a refusal of the API. It is absent from a kind that names itself
(`limit-exceeded`, `image-too-large`, `charts-disabled`, `server-busy`, ...), from the 422 of a failed validation (see
`errors`) and from the 500.

<details>
<summary>Codes that only Python has</summary>

`rows-over-limit`, `groups-over-limit`, `image-too-many-points` and `image-too-large` answer as `limit-exceeded` or
`image-too-large`; `wetterdienst-error`, `export-refused` and `provider-contract` answer as a 500. They have a `code` in
Python and none in a problem.

A `request-refused`, `not-found` or `not-implemented` with no finer kind has the code `invalid-request`, `not-found` or
`not-implemented`.

</details>

## Request ids

Every response, error or not, has the header `X-Request-ID`: yours, if you sent one (letters, digits and `._~-`, up to
128 characters), else one the server makes. A problem has it too, as `instance` (`urn:wetterdienst:request:<id>`) and
`request_id`. The server logs it with its own failures.

## Exceptions and tools

- The library's exceptions answer by their class: a `RequestError` is a 400, a `NotFoundError` a 404, a
  `ConfigurationError` a 501, an `UpstreamError` a 502, 503 or 504. The command line and the MCP tools use the same
  table.
- An MCP tool gets the text as its error: `HTTP error 422: Unprocessable Content - limit: Input should be greater than
  or equal to 1`, with the `code` in its last words where there is one. An exception no endpoint handled is the 500
  sentence, not its own message.
