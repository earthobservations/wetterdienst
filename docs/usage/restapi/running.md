# Run it for others

The REST API and the MCP endpoint have no authentication, and the server sets no CORS headers. Read this before others
can reach yours.

```bash
WD_RESTAPI_ALLOWED_HOSTS=weather.example.org wetterdienst restapi --listen 0.0.0.0:7890
```

## Checklist

| Topic | Do |
| --- | --- |
| Who may use it | put a gateway in front that authenticates, terminates TLS and limits each client |
| Provider credentials (`WD_AUTH__*`) | anyone who reaches the server can use them and spend their quotas |
| [Hosts](#allowed-hosts) | set them: they are open until you do, in the image too |
| CORS | serve the page from the API's origin, or let the proxy add headers |
| [Limits](#settings-of-a-host) | raise one at a time |
| [Charts](#charts) | leave them off on a public server |
| [Cache directory](#cache-directory) | keep it private |

The [threat model](https://github.com/earthobservations/wetterdienst/blob/main/.github/SECURITY.md) has the rest.
`/api/auth` and `/api/providers` say whether a key is configured, never the key.

## Settings of a host

| Setting | Default | What it does |
| --- | --- | --- |
| `WD_RESTAPI_MAX_STATIONS` | 100 | stations per request, see [Limits](limits.md) |
| `WD_RESTAPI_MAX_ROWS` | 500,000 | rows of one body |
| `WD_RESTAPI_MAX_STREAM_ROWS` | 10,000,000 | rows of a stream |
| `WD_RESTAPI_MAX_FILES` | 1,000 | [files of one request](limits.md) |
| `WD_RESTAPI_MAX_GROUPS` | 50,000 | groups of `statistics` |
| `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` | 500,000 | [rows in flight](#rows-in-flight) |
| `WD_RESTAPI_MAX_CONCURRENT` | 20 | [requests at once](#concurrency) |
| `WD_RESTAPI_TIMEOUT` | 60 | [seconds per request](limits.md#timeout) |
| `WD_RESTAPI_STALL_TIMEOUT` | 600 | [a client that takes nothing](limits.md#a-client-that-stops-reading) |
| `WD_RESTAPI_ALLOWED_HOSTS` | none | [host names](#allowed-hosts) |
| `WD_RESTAPI_PLOTTING` | false | [charts](#charts) |

`0` switches a limit off. [Settings](../settings.md) has each, [Sizing the
backend](../../web-app/run-your-own.md#sizing-the-backend)
what they cost in memory, and [Getting more than the limit](../large-requests.md#run-your-own-server) how to raise them.
`GET /api/version` reports what the server holds requests to.

## Allowed hosts

A server answers to every `Host` by default. `WD_RESTAPI_ALLOWED_HOSTS` is a comma-separated list of the names it
answers to; another is a 400 `host-not-allowed`.

```bash
WD_RESTAPI_ALLOWED_HOSTS=weather.example.org,*.internal.example.org wetterdienst restapi --listen 0.0.0.0:7890
```

| Entry | Matches |
| --- | --- |
| `localhost` | `localhost:7890` and `localhost:3000` |
| `localhost:7890` | only that |
| `[::1]` | an IPv6 address |
| `*.example.org` | every name below `example.org`, not `example.org` |

<details>
<summary>Local servers, DNS rebinding and the Origin check</summary>

- `wetterdienst restapi` on a loopback `--listen` (the default, `127.0.0.1:7890`), without the setting, sets the list
  for its own process to `localhost,127.0.0.1,[::1]` and the host it was given.
- So a page of another site whose name a DNS server re-points at `127.0.0.1` is refused: it arrives with its own name in
  `Host`.
- A local server reached by another name (a tunnel, a port mapping, a container) sets the variable, or listens on
  `0.0.0.0` and sets it.
- A server started otherwise (`uvicorn wetterdienst.ui.restapi:app`) answers to every host unless the variable is set.
- A request to the MCP endpoint (`/mcp/v1`, `/mcp`) with an `Origin` that names an unlisted host is a 400
  `origin-not-allowed`. One without `Origin`, as an agent's client makes it, is not checked. The `Origin` is compared by
  host like `Host`.
- The check is made after the router took the request for the endpoint, so it holds for every way of writing the path
  that
  reaches it (a path under a `--root-path`, percent-encoded letters and slashes, `/mcp%0A` on an older Starlette) and no
  other.
- Names are compared without regard to case, without a scheme or path. `/health` and `/ready` are not checked.

</details>

## Charts

Set `WD_RESTAPI_PLOTTING=true` for `format=html`, `png`, `jpg`, `svg` and `pdf`.

```bash
docker run --env WD_RESTAPI_PLOTTING=true --publish=7890:7890 ghcr.io/earthobservations/wetterdienst wetterdienst restapi --listen 0.0.0.0:7890
```

A chart is drawn by vl-convert in the server's process, one at a time, and takes time and memory.

<details>
<summary>What drawing costs, as measured</summary>

- Measured 2026-11-26: vl-convert 2 draws in a worker thread of its own, so the server goes on answering while a chart
  renders. On `uvicorn` with one worker:
    - `/health` was answered in a median 1 ms during renders of a month of values, the station map and a chart of
      100,000 points;
    - it waited at most 0.1 s with one chart of 100,000 points rendering, 0.5 s with four and 1.2 s with sixteen.
- Charts render one after another in that one worker, so a chart waits for those before it: about 0.3 s for a month of
  values, 1.5 s for the station map, 11 s and 1.3 GB for a chart of 100,000 points (a normal image takes 0.1 to 1
  second).
  Sixteen of the last took more than the 60 seconds, which answered 11 of them 504.
- A station map made some requests wait up to 0.6 s (four at once) and 3 s (sixteen), not traced to a cause.

</details>

## Concurrency

A server works on `WD_RESTAPI_MAX_CONCURRENT` requests under `/api` at once (20); one past it is a 503 `server-busy`
with `Retry-After`.

<details>
<summary>What holds a place</summary>

- A request keeps its place until the work is done and the answer is sent (a body up to 256 KiB at once, a larger one
  and
  a stream at the pace of the client). One that timed out or whose client left, or an MCP call that was cancelled, is
  told
  to stop and ends at its next check, then gives back its place and rows. So the cap bounds the threads, which the
  timeout
  alone does not.
- What a check does not reach is finished first: a download begun, the parse of a file, the readings of a station, the
  pause before a retry (about a second), and the building of the answer once the last station is read.
- The default leaves the rest of the 40 threads of the pool to uncounted routes. Put a rate limit in front: a cap is no
  protection against a client that sends requests faster than they are answered.
- A request that waits for the row budget, to start or to read, is not counted while it waits, but no more are left out
  than the cap lets work, and the
  pool keeps 8 threads for the others (12 at the default cap, none from 32 up): one more that would wait to start is a 503 at once, and those that wait to
  read beyond it count against the cap. When the
  rows come free those that waited work beside the others, so for a moment 32 at the default.

</details>

## Rows in flight

The other limits bound one request. `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` (500,000) bounds what all answers being built hold
together, as an answer is built in memory at about 1 KB a row (about a quarter for `csv` and `parquet`).

<details>
<summary>What a request holds, and when it waits</summary>

- The rows are counted from the estimate, before anything is downloaded:

    | Request | Rows held |
    | --- | --- |
    | one body (`values` as `json`, `geojson`, `compact`, `parquet`, MCP tools, `interpolate`, `summarize`) | all its rows |
    | a stream, `statistics` | those of the largest station |
    | with `first` or `filter` | those of the largest station, and the most it may keep |
    | a listing of `stations` as one body | twice its rows |

- The most `first` may keep is `first` rows a series where `sort` is absent or names `timestamp`, else up to `rows`. So
  `sort=-value&first=1` over long records holds more than it returns: add `timestamp` to the `sort`, or a `max_rows`.
- Not counted: `providers`, `coverage`, a streamed listing, and an answer of up to 10,000 rows (a tenth of the budget
  where that is under 100,000).
- A request that does not fit waits its turn, in the order it came, at most half the [timeout](limits.md#timeout) (30
  seconds where it is 0) from its start, then is a 503 `server-busy`. A request of more rows than the budget is served
  alone; its limit is `rows`. The wait ends when the client goes away or the request times out.
- The rows are the request's until its work is over and a large answer has been taken. Work that goes on after a 504, a
  client that left or a cancelled call holds its rows until it has ended.
- A request that waits holds a thread, so as many wait as are worked on, and no more than leave 8 of the 40 threads
  free:
  12 at the default, none from a cap of 32 up. `/health`, `/ready` and every route outside `/api` never wait.

</details>

<details>
<summary>Files that DWD observation reads count too</summary>

- DWD's observation archives are downloaded and decompressed whole for the periods read, whatever the window. Only the
  years the window needs are kept, but the text of the whole file is held while it is parsed, so the file counts whole.
- Measured 2026-12-23: about 25 MB for a week of daily data of 1990 and 100 MB for one of hourly data, against 55 and
  309 MB when every row was kept.
- The request reserves the larger of the rows it returns and what its files hold: a cell (a reading of a parameter of
  the
  dataset, flags included) counts 0.12 of a row (77 to 100 bytes, measured for `daily/kl`, `10_minutes/temperature_air`
  and `hourly/temperature_air`; of the 1 and 5 minute precipitation the quality level is no cell). The 10,000 threshold
  is on that larger number.
- The files are those of the station from where the periods read begin:
    - `recent`: the last two years (six for annual data, from 2023 for the 1 and 5 minute data);
    - the whole record for `historical`, solar and hourly urban data;
    - for data cut by month (1 and 5 minute) or decade (10 minute, but for the urban data, which is one archive), the
      `historical` archives that overlap the window,
      and the `recent` one where both are read.
- Monthly `historical` archives of the 1 or 5 minute data count 175,000 rows more, for the index of all of them (100 to
  145 MB, measured).
- A current week of one parameter of the 5 minute data is about 200,000 rows (two at once under the default budget), the
  whole dataset about 320,000, the 1 minute data 1,000,000 or more (served alone). A week of 10 minute data of 2005
  counts
  as its decade (about 0.26 GB): twenty at once took 5.2 GB over idle before the budget and 0.3 GB with it, 13 served.
- `rows` stays on the rows returned: no request is refused for what it reads. A `rank` request is counted from the
  stations up to the `rank`-th that has a record in what is read
  ([How rows are estimated](limits.md#how-rows-are-estimated)).

</details>

<details>
<summary>Files of other providers that count too</summary>

A reader that holds much more than the rows it returns is counted by what reading one station holds at its peak, where
that is 100,000 rows or more (about 100 MB). The largest station of the request counts, or the rows returned where those
are more. The estimate uses the parameters, the record in the station list and the window; nothing is downloaded for it.

A request holds this only while it reads: from the moment the files of a station are downloaded until the station is read
and shaped, and not while the next file arrives or a client takes its answer. Until then it holds the rows it returns or,
where more, a fifth of the count for the downloaded files (100,000 at most). So a slow download keeps nobody else out.
Where the count does not fit at that moment, the request waits, in the order it came; one is let read however little room
there is, so none waits for ever. A request that has waited half of the timeout, or whose answer in part is due (the
`timeout-partial` warning), reads too, one such request at a time, so that what a stream has sent is rarely cut off. What
is held can so pass the budget by the reading of two requests. While the next file of a station arrives, what was read of
the files before is not counted. A wait that lasts into the timeout ends the request as any slow one is ended (a 504, or a
stream that is cut), and a client that left ends it too; there is no 503. DWD observation is not counted so:
it reserves what it reads before it downloads anything.

| Network | Counted rows, for one station |
| --- | --- |
| `noaa/ghcn` hourly | 8,760 a year of record, at most 20 years, 1 to 2.4 times that by the number of parameters; and 8,760 a year of window and parameter |
| `noaa/ghcn` daily | 4,000 a year of the station's whole record, of any element, at most 200 years |
| `meteoswiss/observation` 10 minutes | 0.65 to 1.1 a 10 minute step of the decade files the window reads and of this year; and a row for each reading of the window and parameter |
| `dwd/phenology` | 300,000 where the `historical` file is read |
| `dwd/swsmos` | 240,000 |
| `dwd/derived` | 9,000 (hourly) or 4,000 (daily) a year of record, at most 45 years, 2 with `periods=recent` |
| `smhi/observation` 15 minutes, hourly, daily | 0.3 + 0.3 a parameter (a wind direction is two, a 12 hour extreme 1/12; extremes alone scale the first 0.3 down too) for each reading of the record, at most 60 years (15 minutes: 32) |
| `chmi/observation` daily | 0.7 a day of record for each parameter, at most 100 years |
| `meteofrance/observation` | 400,000 (hourly, 6 minutes); 300,000 (daily, a window from before last year); 100,000 (monthly) |
| `meteofrance/synop` | 500,000 (a window reaching 2025 or later), else 250,000 |
| `imgw/meteorology` daily, not `synop` | 100,000, and 30,000 more for each further year before 2001 in the window |

- More than the budget counts as the whole budget: such a request is served alone, not refused.
- `hungaromet/observation` is counted by its rows until it has to read its archives again, whole, which only some
  parameters need (a sensor that never changes, say). It then claims a row for each 500 bytes of them without waiting,
  as waiting with rows held could leave two requests waiting for each other. A claim passes the queue: such requests
  can all read at once, up to the cap, also while others wait, and those wait until what is held has room for them.
- `meteoswiss` claims a row for each row of the files, without waiting, where it has to read 100,000 or more of them
  again for a sensor that never changes (10 minute files, or hourly ones).
- Not counted, as measured or expected under about 100 MB: `dwd/mosmix`, `dwd/dmo`, `dwd/poi`, `dwd/pollen`,
  `dwd/uvi`, `metoffice`, `eccc`, the other resolutions of the networks above, and the providers that answer with the
  window asked for (`aemet`, `dmi`, `fmi`, `geosphere`, `knmi`, `lhmt`, `metno`, `nrcs`, `nws`, `rmi`, `ipma`).
  `dwd/road` is not counted either; what its reader holds has not been measured.

</details>

<details>
<summary>What is not counted</summary>

- A request is reserved after the refusals of its limits, but not after those of a `filter` or `sort` name it does not
  have, which come as the values are read.
- `interpolate` and `summarize` reserve the rows of their window or, where that is more, what reading a station file
  holds: the largest of the nearest 9 stations (3 for `summarize`) of each dataset asked for, a quarter more where an
  interpolation has several.
  They read one station after the other, so the files are not added up.
- A `shape=wide` row counts 0.4 rows for each of its parameters, from one measurement.
- A request holds what it reserved until the client has taken the answer. Where that is the whole budget (a long
  stream, or a small answer of DWD observation read from large files), a slow client of a stream, or of an answer of more
  than 256 KiB,
  turns every request over 10,000 rows into a 503 after its wait. The [stall timeout](limits.md#a-client-that-stops-reading) cuts a client that stops. A host that serves long
  records as streams needs a larger budget.

</details>

## Response headers

Every answer, errors and streams included, carries `X-Content-Type-Options: nosniff`.

- A `Content-Security-Policy` is sent with the index page and the `svg` answers only.
- Not with data answers, the `html` chart (a script by design), `pdf`, or `/docs` and `/redoc` (they load from a CDN).
- Add HSTS, a `Referrer-Policy` and policies for those answers in the reverse proxy.

## Cache directory

`WD_CACHE_DIR` holds downloaded bodies and directory listings, as JSON in a SQLite file; nothing in it is unpickled or
run. Whoever can write there can replace what the server caches, so keep it private to the server's user (a directory
wetterdienst makes gets mode 0o700; one that exists keeps its mode).

## Health

`GET /health` and `GET /ready` are on [Ask about the server](server.md#health-and-readiness).

## Logging

`wetterdienst restapi --debug` starts the server with the debug lines of the package (downloads, parsing, dropped
columns) in its log; it reaches the worker of `--reload` too.

<details>
<summary>An app hosted by another server</summary>

Set it as for any Python logger: `logging.getLogger("wetterdienst").setLevel(logging.DEBUG)`. The loggers of other
packages stay as they are. No request sets the level.

</details>
