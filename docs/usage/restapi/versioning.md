# Versions and the OpenAPI document

The routes are under `/api/v1`, and `/api` is an alias of the current version.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/version"
```

- `/api/values` and `/api/v1/values` answer alike. The alias is not deprecated and follows the current version: a client
  that must not move with the next one asks for `/api/v1`. The examples of these pages and the web app use the alias or
  `/api/v1`.
- [`GET /api/v1/version`](server.md#version) reports `api_version` next to the version of the package.
- `api_version` is raised with a change a client has to follow. A version that does not exist (`/api/v2/...`) is a 404.
  What counts as such a change is on [Compatibility](../compatibility.md).
- The [MCP endpoint](../mcp.md) is versioned alike. Operation ids (`values_api_values_get`) and MCP tool names
  (`values`) do not carry the version.

## Deprecation

What is deprecated keeps working for at least two minor releases before it is removed, announced in the changelog under
`Deprecated`. Nothing is deprecated today.

| You see | It means |
| --- | --- |
| `deprecated` in the OpenAPI document | the endpoint or parameter is deprecated |
| a `Deprecation` header ([RFC 9745](https://www.rfc-editor.org/info/rfc9745/)) | on every response that uses it: `@` and the unix time of the day |
| `Sunset` ([RFC 8594](https://www.rfc-editor.org/info/rfc8594/)) and `Link; rel="deprecation"` | where a day is set from which it may stop, and where the replacement is told |
| a `deprecated-parameter` warning | a parameter is deprecated; a renamed canonical parameter keeps its old name as an alias |

Log the `Deprecation` header of your answers, and you hear of a removal before it happens.

<details>
<summary>From 1.0.0, and how the code marks one</summary>

- From 1.0.0 an endpoint or parameter of `/api/v1` is removed only with the next version of the API: `/api/v1` is served
  for at least two minor releases after `/api/v2` appears, announced by these headers, with `Sunset` set to the day it
  stops.
- A response that uses several deprecated things says the earliest of each date.
- A renamed canonical parameter's old name stays an alias for at least two minor releases and has no `Sunset`.
- The code marks one with `ui.deprecation`: `deprecated_route(Deprecation(since=...))` in the decorator of a route,
  `mark_deprecated(...)` in the handler that reads a parameter.

</details>

## The OpenAPI document

`/openapi.json` is the contract of the API, and `/docs` its interactive reference.

| Part | What to know |
| --- | --- |
| `info` | title, MIT licence, issue tracker, `version` of the package, `info.x-api-version` (`1`) |
| `servers` | the hosted instance, and the address `wetterdienst restapi` listens on |
| tags | `Catalogue`, `Stations`, `Values`, `Alerts`, `Storm cells`, `Heavy rainfall`, `Precipitation radar`, `Server` |
| `operationId` | handler, path without the version, method (`values_api_values_get`); a change is a break |
| errors | declared by status, as references to the `responses` of `components` |

There are no terms of service: the data is published under each provider's terms, which the
[`metadata`](answers.md) of an answer and `providers` state.

<details>
<summary>Tags, answers and which status a route declares</summary>

- `Catalogue` (`coverage`, `providers`, `glossary`, `auth`), `Stations` (`stations`,
  `issues`, `history`, `station-ids`), `Values` (`values`, `statistics`, `interpolate`, `summarize`), `Alerts`, `Storm
  cells`, `Heavy rainfall` (`kostra`), `Precipitation radar` (`radar/*`) and `Server` (`version`, `settings`,
  `health`, `ready`,
  the index and `robots.txt`).
- Every answer has a schema: `Health`, `Ready`, `VersionAnswer` and the response models of the data routes; the index
  (`text/html`) and `robots.txt` (`text/plain`) have a media type of their own.
- Every route under `/api/v1` can answer a 400 for a `Host` it does not answer to, a 500, a 503 when busy and a 504; a
  route with a query also the 422.
- The routes that read from a provider (`stations`, `issues`, `history`, `values`, `statistics`, `interpolate`,
  `summarize`, `alerts`, `storm-cells`, `kostra`, `station-ids`, `radar/frames`, `radar/frame`) also the
  400 of a refused request, 404, 501 and 502. `stations`, `values`, `interpolate` and `summarize` add the 403 of a
  chart.
- `coverage` adds a 400, 404 and 501, `auth` a 404 and 501, `providers` a 404, `settings` a 400.
- A test makes each route fail with each exception of [the table of errors](errors.md) and holds its status to what the
  document declares.

</details>

<details>
<summary>Exclusive parameters</summary>

`stations` and `values` (`all`, `stations`, `name`, a point or a box), `history` (`all` or `stations`), `interpolate`
and `summarize` (a `station` or a point) take one of several selections. The document does not write it as a `oneOf`,
which would turn the query parameters into one object and the MCP tool's arguments into one. Each operation says it in
three ways:

- the extension `x-wetterdienst-selection` lists the groups:
    - `exactly_one_of`, for `stations` and `values`: `["all"]`, `["stations"]`, `["wmo_id"]`, `["wigos_id"]`,
      `["icao_id"]`, `["name"]`, `["region"]`, `["latitude", "longitude"]`, `["left", "bottom", "right", "top"]`;
    - `then`: with a point, exactly one of `rank` and `distance`;
    - `requires`: a `distance` needs a point, a `rank` a point or a `name`;
    - `statistics` has it too: `all`, `stations`, `name`, `region` or a point;
- the `description` of each parameter it names ends with the sentences of the refusal about it, such as `Exactly one of
  rank or distance is required with latitude and longitude.`;
- its `examples` hold one value the parameter takes, such as `stations=01048,04411`, `name=Hamburg Fuhlsbüttel`, or
  `latitude=53.63`, `longitude=10.0` and `rank=3`. A list is comma-separated (`explode: false`). The server's limits
  still apply: `all=true` over a network with more stations than allowed is a 400 (see [Limits](limits.md)).

The model that refuses a request, the extension, the sentences and the examples are written from one definition
(`Selection` in `ui/core.py`), and tests hold them to each other and to the 422 the server answers with.

The sentences and examples are on the parameters of the operation, not on their schemas, which the MCP tools are built
from.

`x-wetterdienst-selection` is informative and may change in a minor release; the refusal itself (422, `type`,
alternatives) is what is promised.

</details>

<details>
<summary>How the document is held to its contract</summary>

- `tests/ui/openapi.snapshot.json` is the document as last reviewed, without its `info.version`. A test fails when the
  served document is not it, and `uv run poe openapi:snapshot` writes it anew.
- A second test holds the served document to `tests/ui/openapi.baseline.json`, that of the last release:
    - a path, parameter, status, member or enum member it offered must still be there, with its type;
    - a request must not be asked more of (a changed default, a tighter bound, a new pattern).
- The baseline is refreshed in the release commit, with `uv run poe contracts:baseline`.

</details>
