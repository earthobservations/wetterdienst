# Troubleshooting

Find what you see, then read the cause and the fix. The same failure has one name everywhere: the exception class in
Python, the exit code on the command line, and the status and `type` of the problem in the REST API and MCP tools.

| You see | Go to |
| --- | --- |
| nothing: an empty `values` or `stations` | [An empty answer](#an-empty-answer) |
| exit 2, 400, 403, 404 or 422: the request is refused | [A refused request](#a-refused-request) |
| 501 or `MissingDependencyError`, `Credential...Error` | [Missing extra or key](#missing-extra-or-key) |
| `No internet connection`, `Failed to download`, 502, 503, 504 | [Upstream outages](#upstream-outages) |
| `limit-exceeded`, `request-timeout`, `server-busy`, 429 | [Limits and timeouts](#limits-and-timeouts) |
| anything else | [Other things that go wrong](#other-things-that-go-wrong) |

The full tables are under [Errors](python-api/exceptions.md) and [REST errors](restapi/errors.md). Problems of one
machine (a proxy, a certificate, an old Raspberry Pi) are in [Known issues](../known_issues.md).

## An empty answer

```text
No data available for given constraints
```

This is no failure: an empty frame in Python, exit 0 with that line on stderr, and a 200 with empty `values` or
`stations` over REST. The `warnings` of the `metadata` block usually say why
([partial answers](restapi/partial-answers.md), [warning codes](warnings.md)).

- **No warning**: `stations` gives none for a name, box or distance that matches nothing. Else see *Also check*
  below.
- **`no-station-read`**: every station of the selection begins after the window, or none matched. Check with
  `stations`.
- **`no-station-within-distance`**: no station near the point of `interpolate` or `summarize`. Widen the radius, as
  the warning says.
- **`parameter-not-estimated`**: the estimate does not cover the parameter. Ask a station's `values`, or `summarize`
  where the warning says it answers.
- **`point-not-surrounded`**: stations do not surround the point. Use `summarize`, or a wider distance.
- **`unknown-station`**: the station has none of the parameters. Ask `stations` with the same `parameters` first.
- **`parameter-without-rows`**: the source has nothing of it there. Check the station's `start_timestamp` and
  `end_timestamp`, ask another station or window, or leave it out.
- **`station-without-rows`**: a named station returned nothing. Ask `stations` without `timestamp` for its record.
- **`other-window-left-out`**: the source has no value of the parameter's window on these dates. Do not retry: it
  is not a failure.
- **`window-not-closed`**: the value's window is not complete yet (the day, month or year is not over, or, for the
  Met Office's 1 January, the next release brings the rest). Ask again after the time or release the warning names.
- **`file-skipped`**: a file of the provider could not be used. Try later, or report it, as the message says.
- **`source-data-left-out`** (`interpolate`, `summarize`): the estimate was made from less than the source holds.
  Read the cause it names: only a skipped file or a window still open is worth asking again.
- **`station-skipped`**: too little data for `min_coverage`. Lower `min_coverage`.

Also check:

- **A name that matched nothing.** A name is matched fuzzily, with a threshold of 0.8. Lower `name_threshold`, or look at
  the best matches with `rank`.
- **Nulls dropped.** The long shape drops rows without a value by default. `drop_nulls=False` shows them.
- **A `periods` the dataset does not publish** is refused, not empty. An `end` without a `start` is the one day of `end`.

<details>
<summary>The window and the station: dates, records, nulls</summary>

- A station's record has a start and an end (`start_timestamp`, `end_timestamp` of `stations`). A day that is not
  published yet, or before the station began, is empty.
- **`no-station-read`:** every station of the selection begins after the window (named by id, by `rank` or on ECCC;
  naming them does not read them, so ask for a window they cover), or the selection holds no station (a name, box or
  distance matching none, with a record in the window). The request did not fail.
- A station id that has none of the requested parameters is left out with a warning (`unknown-station` in the REST
  `metadata`, a log line in Python). When none is left, the result is empty. `stations` lists only the stations that have
  the parameters.
- A reading the source marks as missing is null with the source's text in `quality_flags` (`raw:-999`), and a calm wind
  direction is null with `raw:0` (`calm-wind-direction` warning).
- A station is skipped for too little data where `min_coverage` is on, with `drop_nulls` on or off.

</details>

<details>
<summary><code>interpolate</code> and <code>summarize</code></summary>

- `parameter-not-estimated` names what the estimate does not cover: an `interpolate` leaves out `precipitation_form` and a
  count of days, which a `summarize` answers; both leave out a river's stage. No distance or window changes that.
- `no-station-within-distance` gives the distance used, the option that set it, the nearest station with a record in the
  window, how far it is, and the value that reaches it.
- If a widened `interpolate` then answers null rows, `point-not-surrounded` says the stations found do not surround the
  point (a point at sea, say): use `summarize` or a wider distance.
- See [Interpolation](interpolation.md#when-the-answer-is-empty-or-null).

</details>

<details>
<summary>The source has nothing: <code>parameter-without-rows</code> and <code>station-without-rows</code></summary>

- A station can have no values of an element at all, or none in the window (Los Angeles has no `TX` or `TN` in MOSMIX,
  Paris no `tx24` in the synop reports). `parameter-without-rows` names the parameter and stations.
- Where that warning says it is of the periods asked for, `periods` may be what left the values out. A station whose file
  the provider let go (a refused download, a maintenance page) is not named: its values may be missing for that, which a
  later request may clear.
- A monthly or annual parameter asked for a window inside one month or year that misses its first moment (`2023-06` for
  an annual value) is empty whatever the source has. The message names the month or year to ask (`2023`).
- `station-without-rows` lists the ids that returned nothing, in the order of the answer: the source holds none there
  (the message names the `periods`, run or lead time that narrowed it), or, in the long shape with `drop_nulls` on, all
  were null. `drop_nulls=false` shows them; the wide shape keeps them already.
- It also names a station whose list begins after the window (where no station of the list was read, `no-station-read`
  names them all).
- That warning is told for a list of ids only, not for a point, box, name or `rank`, and not for the stations that were read
  where none of them has rows (`parameter-without-rows` names them). A station whose dates were left out for another series or half window is named by
  `other-window-left-out`, not here.

</details>

<details>
<summary>Dates left out for another window, or a window still open</summary>

- **`other-window-left-out`** (`metno/frost`: daily and monthly precipitation, daily maximum and minimum temperature,
  daily and monthly mean temperature): the source holds these dates only in its other series (18-18 UTC for
  precipitation, calendar day for temperature extremes, 06-06 UTC for the mean), so they have no row rather than a value
  of another window.
- `metoffice/observation` tells it too, for daily `temperature_air_max_2m` and `temperature_air_min_2m` on a day with
  only one of the two 12 hour windows. In both cases the answer is not partial for a failure: do not try again.
- The one exception is 1 January after the last MIDAS Open release: told as `window-not-closed`, as the next release
  brings the rest.
- **`window-not-closed`:** the source serves values of a window that is still open and marks nothing. It is told for:
  - `metno/frost`: the daily maximum and minimum until 18 UTC of the date, the precipitation sum until 06 UTC, the mean
    and every other daily element until the end of the date; monthly values until the last day of the month at the same
    hours
  - `dmi/observation`: the day, month and year still running
  - `metoffice/observation`: the daily maximum, minimum and grass minimum temperature of 1 January after the last MIDAS
    Open release
- A daily value of an open window is left out; a monthly one is returned with `completeness:Incomplete` in
  `quality_flags`. The answer is not partial for a failure.
- The warning names the parameter, the stations and when the earliest window closes. For the Met Office it names the
  next MIDAS Open release (about one a year) and no date.
- Ask again after that time, or end the window before the current month (or that 1 January). `interpolate` and
  `summarize` cannot carry the mark, so they leave open monthly and annual values out and tell it as a cause of
  `source-data-left-out`.

</details>

<details>
<summary>Files the provider let go: <code>file-skipped</code></summary>

The warning names the stations whose file could not be used: a refused download, a file withdrawn since the listing, a
maintenance page, a file that would not parse, or one with no forecast of the station. Their values may be missing.

- The message names the cause and advises by it. Try again later for a failed download, a withdrawn file, an error page,
  an empty body or an empty directory. For a refused download or a file that would not parse, a retry gets the same, so
  report it to the provider.
- Only the providers on [files that were let go](restapi/partial-answers.md#files-that-were-let-go) tell it (`chmi`,
  `lhmt`, `metoffice` and `dwd/dmo` do not), so no warning is not proof that every file was read.
- A file of `dwd/observation`, `dwd/derived` or `hungaromet/observation` renamed by the provider (a 404 of a listed file)
  is worth a retry at once: the directory listing is dropped, so the next request finds the new name.
- A `file-skipped` of those three that names a directory and no station says the server listed it empty or not at all, or
  (`dwd/observation`) that it lists files and no station description.
- The stations only it lists are not in the answer (a
  stations list, values or a history), and a later request finds them once it is filled again.

</details>

<details>
<summary>What <code>source-data-left-out</code> says in an estimate</summary>

`interpolate` and `summarize` carry one warning with the number of read stations that lost something, and the causes:

- a file the provider could not use (its values may be missing; the advice is as for `file-skipped`)
- dates of another series (`metno/frost`), or a day with only one of its two 12 hour windows (`metoffice/observation`):
  not a failure, so do not try again
- values of a window that had not closed (`metno/frost`, `dmi/observation`, the Met Office's 1 January): partial and left
  out, and back once the window closes
- values a hard plausibility check rejected, which the estimate does not use

It is one warning whatever the number of stations or causes, and an estimate tells none of `file-skipped`,
`other-window-left-out` or `window-not-closed` of a station.

</details>

## A refused request

- **`InvalidParameterError`, exit 2, 400 `request-refused`**: understood, but cannot be served as phrased. Read the
  message: it names the entry and the close match.
- **422 `invalid-parameters`**: a query parameter is unknown or malformed. `errors` names each; check the
  [vocabulary](restapi/requests.md#one-vocabulary).
- **`NotFoundError`, 404**: a provider, network, resolution, dataset, station or run that does not exist. Look up
  providers and networks with `providers`, and resolutions and datasets with `coverage` of the network.
- **`... has no station in the region '...'`**: `region` is not one of the network's. Use a region it names, or select
  by name, point or box.
- **422 `sql was removed` or `sql_values was removed`**: REST and MCP take no SQL. Do as the message says; the library and command line keep it.
- **`... was renamed to ...`**: an old option or name. Follow the message; the [changelog](../changelog.md) lists the
  renames.
- **`This server draws no charts, so format=png is refused.` (403)**: the server draws no charts. Ask for data, or see
  below.
- **`... renders no side longer than 8192 px.` (400 `image-too-large`)**: the chart is too long. Lower `width`,
  `height` or `scale`.
- **`The request names a host this server does not answer to.` (400 `host-not-allowed`)**, or
  **`The Origin of the request is not a host this server answers to` (400 `origin-not-allowed`, MCP)**: the server
  answers only to the names in `WD_RESTAPI_ALLOWED_HOSTS`. Use one, or add yours, see
  [Allowed hosts](restapi/running.md#allowed-hosts).

<details>
<summary>Regions, renames, charts, and the SQL setting</summary>

- Renames look like `station was renamed to stations`, `--convert_units was renamed to --convert-units`, or, in Python,
  `filter_by_sql was renamed to 'filtered_by_sql'`.
- `region` is the source's own, spelled exactly, not fuzzy: `Hesse` is no `Hessen`, and `dwd/road` writes `HH`, not
  `Hamburg`. The message names the closest regions and those the network has; a network without regions says so. A region
  holds what the source files under it (DWD's `Hamburg` includes three stations at sea).
- **`403 charts-disabled`:** `WD_RESTAPI_PLOTTING` is off by default, so `format=html`, `png`, `jpg`, `svg` and `pdf`
  are refused. Ask for `json`, `geojson` or `csv`, or run a server with `WD_RESTAPI_PLOTTING=true`
  ([Charts](restapi/charts.md)). The command line and Python draw charts without it. Nothing was read, so repeating it is
  cheap.
- A warning at start naming `WD_RESTAPI_SQL`: the setting was removed and the variable is true. The server runs without
  SQL. Remove the variable.

</details>

## Missing extra or key

### `... requires <package>, which is not installed` (501 `dependency-missing`)

An extra is not installed. Install the one the message names, see [Installation](quickstart.md#installation).

### Credentials

```text
MET Norway Frost API requires authentication. Register a free client ID at ... and set WD_AUTH__METNO_FROST=...
```

`CredentialMissingError` (501 `credential-missing`) names the setting to change. AEMET, KNMI, MET Norway Frost and the
Met Office (CEDA) need a key or account, which you ask the provider for (the provider pages say where):

- `aemet/observation`: `WD_AUTH__AEMET=<api_key>`
  or `Settings(auth={"aemet": "<api_key>"})`
- `knmi/observation` (EDR key): `WD_AUTH__KNMI_EDR=<api_key>`
  or `Settings(auth={"knmi_edr": "<api_key>"})`
- `metno/frost`: `WD_AUTH__METNO_FROST=<client_id>`
  or `Settings(auth={"metno_frost": "<client_id>"})`
- `metoffice/observation`: `WD_AUTH__CEDA=<username>:<password>`
  or `Settings(auth={"ceda": "<username>:<password>"})`

**`CredentialRejectedError`** (501 `credential-rejected`): the provider answered 401 or 403 to yours. It expired (the
Met Office token lives three days), was mistyped, or was revoked.

<details>
<summary>Check a key, and keys on a server</summary>

- One call says whether a network accepts the credentials: `wetterdienst auth --provider=aemet --network=observation`,
  `GET /api/auth`, the MCP tool `auth`, or `Wetterdienst.is_valid(...)`. `providers` says only whether they are
  `configured`. `valid` is `null` where the provider could not be asked in time: treat it as unknown.
- Against the REST API or MCP server the credentials are the server's, so a 501 is for whoever runs it.
- The hosted instance serves the networks that need no key; for the others, run your own.

</details>

## Upstream outages

wetterdienst reads files and APIs of national services, which are sometimes down, slow or changed. A 502, 503 or 504 of
the REST API carries `Retry-After`: the request was valid and can be repeated. A 4xx has to be changed first.

### `No internet connection: could not reach <url> (<error>)`

`NoInternetError`, exit 1 on the command line, 503 `upstream-unreachable`. The connection could not be made. Check the
network, the proxy (`Settings(fsspec_client_kwargs={"trust_env": True})`, see
[Proxy](settings/cache.md#proxy-and-certificates)) and, on a server, its own connection.

### `Failed to download <url>: <reason>`

`DownloadError`, 502 `upstream-failed`, or 504 `upstream-timeout`. The provider answered with an error status, cut the
answer short, or sent a file in a layout the parser does not know. Try again later. If the provider changed its files,
that is a [bug to report](#reporting-a-problem). The request itself was valid.

### `No station found ... went without the directory` (502)

`interpolate` or `summarize` at a station id, or a selection by `region`: the lookup of the stations skipped a directory
of the provider's server (empty, missing, or with no description), so what only it lists is not found. The station may
well exist: try again later.

A 404 for the same station of an estimate means every directory was listed and none has it, or the skipped one lists
files and this is not one of them.

### `upstream-quota-exhausted` (503) or `ProviderRateLimitError`

The provider limits how fast you may ask (a 429), or the quota of the key is used up. The key is fine. Wait the
`Retry-After`, or ask for less.

<details>
<summary>What a 429 does, KNMI, and a provider that throttles</summary>

- A 429 from any provider is not asked again. A walk that lets a failed file go with `file-skipped` does not let a 429
  go, as the files after it would meet it too: it ends with this error, and one that fetches ahead ends at the refused
  station at the latest, without asking that file again.
- `auth` says `null` (unknown), not `false`, and `CredentialRejectedError` is not raised.
- The error carries the provider's wait (`Retry-After`, `RateLimit-Reset`, `X-RateLimit-Reset`) as `retry_after`, else
  60 seconds for a 429. It is a `DownloadError`.
- KNMI's EDR API allows a key 1,000 requests an hour and answers the 1,001st with a 403 `Quota exceeded`, the status of
  a refused key, so wetterdienst reads the body to tell them apart. A query it can see needs more requests than a key has
  is refused before it starts.
- A burst of downloads can make a provider refuse your address for a while (DWD has been seen to). Failures differ from
  run to run and pass later. Request less (one parameter, shorter window, fewer stations) or wait; the
  [cache](python-api/exceptions.md#cache) keeps what was downloaded.
- `Retry-After` is 30 seconds for the other 502, 503 and 504 of the REST API. `upstream-quota-exhausted` says its own wait, else 60 seconds for a 429 and
  10 minutes for a used-up quota.

</details>

<details>
<summary>What the messages and the command line leave out</summary>

For `NoInternetError`:

- The URL in the message has no query and no credentials, and the connection error is the exception's `__cause__`.
- Nothing was written to a `--target`.

</details>

## Limits and timeouts

The library and command line have no limits. The REST API and MCP tools hold a request to limits, so that one request
cannot take the server down. `GET /api/version` reports them (`limits`). The three you meet most are below;
`statistics` and charts have limits of their own, see [Limits](restapi/limits.md).

```text
This request would return about 614,866 rows, more than the 500,000 this server sends as one answer.
```

That is a 400 `limit-exceeded`, and `limit` names which:

| `limit` | Default | Fix |
| --- | --- | --- |
| `stations` | 100 stations of `values` or `history`, or in the radius of an estimate | fewer stations, or a smaller `rank`, `distance` or box |
| `rows` | 500,000 rows sent as one body | a shorter window or fewer parameters; `values` can stream |
| `stream_rows` | 10,000,000 rows streamed or read | narrow it, or use the library or command line |

[Getting more than the limit](large-requests.md) has the ways to the data, in the order to try them.

<details>
<summary>More on <code>rows</code>, <code>filter</code> and streaming</summary>

- `rows` is also what a `filter` or `first` holds. `stream_rows` is also what a `filter` or `first` reads, where it is
  the larger of the two.
- Over REST, `values` and `stations` can use `format=ndjson` or `format=csv`, which stream. `interpolate`, `summarize`
  and the MCP tools cannot.
- A client can size its request from `limits` before it is refused. See [Limits](restapi/limits.md).

</details>

### `did not answer within its request timeout` (504 `request-timeout`)

The request took longer than `WD_RESTAPI_TIMEOUT` (60 seconds). What it downloaded is cached, so the same request may
well succeed. For a long series, ask in pieces (a year at a time) or from Python. See
[Timeout](restapi/limits.md#timeout).

The first lookup of French river stations (`eaufrance/hubeau`) can take longer, as
[every station's interval is measured](../data/provider/eaufrance/hubeau/index.md#the-first-lookup-is-slow). Ask again.

### `The server is working on 20 requests` or `is holding the rows` (503 `server-busy`)

The server takes only so many requests at once (`WD_RESTAPI_MAX_CONCURRENT`, 20 by default) and holds only so many rows
of answers (`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`). Wait the `Retry-After` and ask again.

<details>
<summary>The two caps</summary>

`/api/version` reports them as `limits.max_concurrent` and `limits.max_rows_in_flight`. One request past the first, or a
large one that waited half the timeout for the rows of others, is a 503 `server-busy`. See
[A busy server](restapi/limits.md#a-busy-server) and [Rows in flight](restapi/running.md#rows-in-flight).

</details>

### 429 `rate-limited`

The web app limits what a client may count against it. Wait the `Retry-After`, see
[Rate limit](../web-app/run-your-own.md#rate-limit).

## Other things that go wrong

### Stale or odd results

`wetterdienst cache` prints the cache directory. Delete it, or set `WD_CACHE_DISABLE=true` to run without it.

<details>
<summary>A cache directory that cannot be written</summary>

It does not fail a request (a Docker volume that root filled): wetterdienst warns once and keeps a cache in a temporary
directory, see [Docker](docker.md#upgrading-from-an-image-that-ran-as-root).

</details>

### `SSLError: [SSL: CERTIFICATE_VERIFY_FAILED]`

Set `Settings(use_certifi=True)`, see [Known issues](../known_issues.md).

### A parameter you expect is not there

Names are canonical (`temperature_air_mean_2m`), and the provider's own are accepted too (`tmk`). `coverage`, the
[glossary](../data/parameters.md) and the provider page list them. A value in other units than the source's was
converted, see [Units](units.md).

## Reporting a problem

Open an [issue](https://github.com/earthobservations/wetterdienst/issues) with:

- the output of `wetterdienst info` (version and cache directory)
- the call that failed, with its whole message
- for a REST or MCP failure, the `request_id` of the problem (the `X-Request-ID` header of every response, which the
  server logs with its own failures)

A provider that is down is that provider's to fix, but a change in its files is ours: say which URL.
