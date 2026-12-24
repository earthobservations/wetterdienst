# Ask about the server

See what a server runs, which settings it applies, whether it has a provider's key, and whether it is up.

`GET /api/v1/version`, `/api/v1/settings` and `/api/v1/auth` (and [under `/api`](../restapi.md#versioning)), and
`GET /health` and `GET /ready` outside of it. None of the five downloads data.

## Version

What does this server run, and what are its limits?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/version"
```

```json
{
  "version": "0.208.0",
  "api_version": "1",
  "mcp_enabled": true,
  "mcp_path": "/mcp/v1",
  "mcp_alias_path": "/mcp",
  "plotting": false,
  "limits": {"max_stations": 100, "max_rows": 500000, "max_stream_rows": 10000000, "max_groups": 50000,
             "max_rows_in_flight": 500000, "timeout": 60.0, "stall_timeout": 600.0, "max_concurrent": 20}
}
```

| Field | What it says |
| --- | --- |
| `version`, `api_version` | the version of wetterdienst, and of the [REST contract](../compatibility.md) |
| `mcp_enabled`, `mcp_path`, `mcp_alias_path` | whether [MCP](../mcp.md) is served, and where (null without it) |
| `plotting` | whether it draws [charts](../restapi.md#charts) |
| `limits` | the [limits](../restapi.md#limits) it holds requests to; 0 means none |

## Settings

Which settings does a request to `values`, `interpolate` or `summarize` get, when it says nothing?

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/settings" \
  -d "plausibility_range=soft"
```

The answer is keyed `values`, `interpolate` and `summarize`, each with the settings by their parameter names. Here is a
part of `values`:

```json
{
  "values": {
    "humanize": true,
    "convert_units": true,
    "shape": "long",
    "drop_nulls": true,
    "plausibility_range": "soft"
  }
}
```

- Each is the server's `WD_TS_*` variable where it sets one, else wetterdienst's default.
- It takes the settings parameters of [`values`](values.md), [`interpolate`](interpolate.md) and
  [`summarize`](summarize.md) and answers what they resolve to, so you can check them before fetching. Nothing is stored.
- A value an endpoint refuses is refused here too, and so is an unknown parameter.
- `interpolate` and `summarize` also report settings of the server that they have no parameter for.
- `shape=wide` turns `drop_nulls` off.

<details>
<summary>Which parameter applies to which endpoint</summary>

- All three: `humanize`, `convert_units`, `unit_targets`.
- `values` only: `shape`, `skip_*`, `drop_nulls`, `station_window_end_buffer`, `limits`, `plausibility`,
  `plausibility_<check>`.
- `interpolate` only: `interpolation_station_distance*`, `use_nearby_station_distance`.
- `summarize` only: `summary_station_distance*`.
- `interpolate` and `summarize`: `min_gain_of_value_pairs`, `num_additional_stations`.

`unit_targets` in the answer names the unit of every quantity.

</details>

<details>
<summary>Check a unit before fetching</summary>

An unknown unit is a 400 that names it.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/settings" \
  --data-urlencode 'unit_targets={"temperature": "degree_fahrenheit"}'
```

</details>

## Check credentials

Does this server have a key for a provider, and does the provider accept it?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/auth" \
  -d "provider=metno" \
  -d "network=frost"
```

**Python**

The library needs no server.

```python
from wetterdienst import Wetterdienst

print(Wetterdienst.is_valid(Wetterdienst.resolve("metno", "frost")))
```

**Command line**

```bash
wetterdienst auth \
  --provider=metno \
  --network=frost
```

**MCP**

The [MCP](../mcp.md) tool `auth`:

```json
{
  "provider": "metno",
  "network": "frost"
}
```

<!-- /tabs -->

A server without the key answers:

```json
{"provider": "metno", "network": "frost", "auth": true, "configured": false, "valid": false}
```

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=metno`

- **`network`** · text · required

  The network of that service. Example: `network=frost`

<!-- /parameters -->

| Field | What it says |
| --- | --- |
| `auth` | whether the network needs credentials |
| `configured` | whether the server has them (true where none are needed) |
| `valid` | whether the provider accepts them; `null` means unknown, not rejected |

Of these routes only this one asks the provider, and only where a key is configured. It makes one attempt, which gives
up after a few seconds, at most once a minute per network (after 5 seconds where `valid` was `null`).

## Health and readiness

| Route | It says | Answer |
| --- | --- | --- |
| `GET /health` | the process answers (liveness) | `{"status": "OK"}` |
| `GET /ready` | a data request can be served (readiness) | `{"status": "ready"}`, or a 503 `not-ready` with `Retry-After` and the failed `checks` |

The probes are for a server you run yourself, such as `http://localhost:7890/ready`: the web app does not pass them on.

| Check | Fails when |
| --- | --- |
| `settings` | a `WD_*` or `WD_TS_*` setting is invalid. The server log names the variable, never its value |
| `cache` | neither `WD_CACHE_DIR` nor the temporary directory can be written to, and the cache is not disabled |

- Neither probe asks a provider or looks at the load, so one provider that is down does not take the server out of the
  pool.
- A full disk under the cache is no failure: the answer is `{"status": "ready", "degraded": ["cache-full"]}`.

<details>
<summary>More about the probes</summary>

- `/health` reads nothing and cannot fail while the process runs.
- Settings are checked at start and read for each request, so a `.env` edited into something invalid makes every data
  request a 500.
- A cache directory that cannot be used is no failure by itself: the library then caches in a temporary directory and
  warns once ([Docker](../docker.md#upgrading-from-an-image-that-ran-as-root)).
- A full disk means answers come from the source without being kept, which is slower. The probe writes one byte into the
  cache directory, at most once in 30 seconds, and counts a full or over-quota volume, as it counts a download that
  failed so in the last minute. A read-only directory or a disabled cache says nothing.
  [`WD_CACHE_MAX_BYTES`](../settings.md#cache-size) keeps the cache from filling the disk.
- Neither probe needs a credential, is an MCP tool, or is held to the host check, the request cap or the timeout. A
  server busy with its cap answers other requests with `server-busy` and stays ready. `/ready` is
  `Cache-Control: no-store`.
- `HEAD /health` and `HEAD /ready` answer as their `GET` does, without a body, for monitors that probe with `HEAD`
  (`wget --spider`). The API routes, the index and `robots.txt` answer `HEAD` with a
  405 (`/openapi.json`, `/docs` and `/redoc` answer it), and a `POST` to a probe is a 405 with `Allow: GET, HEAD`.

</details>

## Errors

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | `settings`: a unit or option the endpoints refuse |
| 404 | `unknown-network` | `auth`: no such provider and network |
| 422 | `invalid-parameters` | a query parameter that `settings` or `auth` does not take or cannot read |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `dependency-missing` | `auth`: the server lacks a package the network needs |
| 503 | `server-busy`, `not-ready` | too many requests at once, or `/ready` failed |
| 504 | `request-timeout` | the server ran out of time: retry |
