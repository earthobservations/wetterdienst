# Troubleshooting

What a failure means and what to do about it, by what you see. The same failure has one name on every surface:
the exception class in Python, the exit code on the command line, the status and the `type` of the problem in the
REST API and the MCP tools (see [Errors](python-api/exceptions.md) and [REST API](restapi/errors.md) for the full
tables). Problems of one machine (a proxy, a certificate, an old Raspberry Pi) are in [Known issues](../known_issues.md).

| You see | It means | What to do |
| --- | --- | --- |
| `InvalidParameterError`, exit 2, 400 `request-refused` | the request is understood and cannot be served as phrased | read the message, it names the entry and the close match |
| 422 `invalid-parameters` | a query parameter is unknown or malformed | `errors` names each; check the spelling and the [vocabulary](restapi/requests.md#one-vocabulary) |
| `NotFoundError`, 404 | a provider, network, resolution, dataset, station or run that does not exist (not a station of `interpolate` or `summarize` that only a skipped directory of DWD lists: a 502, below) | look up providers and networks with `providers`, and resolutions and datasets with `coverage` of the network |
| `MissingDependencyError`, 501 `dependency-missing` | an extra is not installed | install the extra the message names, see [Installation](quickstart.md#installation) |
| `CredentialMissingError` or `CredentialRejectedError`, 501 | a provider needs a key and there is none, or it is refused | see [Credentials](#credentials) |
| `NoInternetError`, exit 1, 503 `upstream-unreachable` | the provider could not be reached | see [Upstream outages](#upstream-outages) |
| `DownloadError`, 502 `upstream-failed`, 504 `upstream-timeout` | the provider answered badly or too late | the same |
| `ProviderRateLimitError`, 503 `upstream-quota-exhausted` | the provider answered 429, or the quota of the key the server holds is used up (the key is fine) | wait the `Retry-After`, see [Upstream outages](#upstream-outages) |
| 400 `limit-exceeded`, 504 `request-timeout` | the REST API or MCP server holds a request to its limits | see [Limits](#limits-and-timeouts) |
| 503 `server-busy` | the server works on as many requests as it is set to, or the answers it is building hold as many rows as it allows | wait the `Retry-After` and ask again, see [Limits](#limits-and-timeouts) |
| 403 `charts-disabled` | the REST API server draws no charts: `format` is `html`, `png`, `jpg`, `svg` or `pdf` and `WD_RESTAPI_PLOTTING` is off, its default | ask for `json`, `geojson` or `csv`, or run your own server with `WD_RESTAPI_PLOTTING=true`, see [Charts](restapi/charts.md) |
| 400 `host-not-allowed` or `origin-not-allowed` | the server answers only to the `Host` names it lists (`WD_RESTAPI_ALLOWED_HOSTS`) | reach it by a name it lists, or add yours, see [Allowed hosts](restapi/running.md#allowed-hosts) |
| 429 `rate-limited` | the web app limits what a client may count against it | wait the `Retry-After`, see [Web app](../web-app/run-your-own.md#rate-limit) |
| an empty `values` or `stations` | nothing in the window, or no such station: an answer, not an error | see [An empty answer](#an-empty-answer) |

## An empty answer

An empty result is not a failure. In Python it is an empty frame, on the command line exit 0 with
`No data available for given constraints` on stderr, and in the REST API a 200 with an empty `values` or `stations`.
The usual reasons:

- **The window has no readings.** A station's record has a start and an end (`start_timestamp`, `end_timestamp` of
  `stations`); a day that is not published yet, or before the station began, is empty. `periods` that the dataset
  does not publish under are refused rather than empty; an `end` without a `start` is the one day of `end`, not
  everything up to it.
- **No station was read.** The answer carries a `no-station-read` warning: every station of the selection begins
  after the window (named by id, by `rank` or on ECCC; naming them does not read them, so ask for a window they
  cover), or the selection holds no station (a name, a box or a distance that matches none, with a record in the window; check it
  with `stations`). The request did not fail.
- **An `interpolate` or `summarize` answers nothing for a parameter.** A `parameter-not-estimated` warning names the
  parameters that estimate does not cover (an `interpolate` leaves out `precipitation_form` and a count of days, which
  a `summarize` answers; both leave out a river's stage): no distance or window changes that, ask `summarize` where the
  warning says it answers, or `stations` for the stations near the point, then `values`. See
  [Interpolation](interpolation.md#when-the-answer-is-empty-or-null).
- **An `interpolate` or `summarize` finds no station within its distance.** The answer carries a
  `no-station-within-distance` warning: the distance that was used and the option that set it, the nearest station with a
  record in the window and how far it is, and the value of the option that reaches it. If a widened `interpolate` then answers null
  rows, a `point-not-surrounded` warning says that the stations it found do not surround the point (a point at sea, say):
  use `summarize`, or a wider distance. See [Interpolation](interpolation.md#when-the-answer-is-empty-or-null).
- **The station has no data for the parameters.** A station id that has none of the requested parameters is left
  out with a warning (`unknown-station` in the `metadata` of the REST answer, a log line in Python), and when none
  is left the result is empty. Ask `stations` with the same `parameters` first: it lists only the stations that have
  them.
- **The source has nothing of the parameter.** A station can have no values of an element at all, or none in the
  window (Los Angeles has no `TX` or `TN` in MOSMIX, Paris no `tx24` in the synop reports). The answer says so
  with a `parameter-without-rows` warning that names the parameter and the stations: the source has none for them.
  Leave the parameter out, or ask for another station or window. Where the warning says it is of the periods asked
  for, `periods` may be what left the values out. A station whose file the provider let go (a refused download, a
  maintenance page) is not named: its values may be missing for that, which a later request may clear.
  A monthly or annual parameter asked for with a window inside one month or year that does not hold its first moment
  (`2023-06` for an annual value) is told differently: such a value is dated at that moment, so the answer is empty
  whatever the source has. The message names the month or year to ask (`2023`).
- **Dates are left out because they are of another series, or of half a window.** The answer carries an
  `other-window-left-out` warning (`metno/frost`: daily and monthly precipitation, daily maximum and minimum
  temperature, daily and monthly mean temperature): the source holds values for those dates,
  in its other series (18-18 UTC for the precipitation, the calendar day for the temperature extremes, 06-06 UTC for
  the mean temperature),
  and the parameter is the 06-06 UTC (the 18-18 UTC, the calendar-day) series, so the dates have no row rather than a value of another
  window. `metoffice/observation` tells it too, for the daily `temperature_air_max_2m` and `temperature_air_min_2m` on
  a day for which the source has only one of the two 12 hour windows it is built from: the source has no value of the
  other half. In both the answer is not partial for a failure: do not try again. The one exception is the 1 January
  after the last MIDAS Open release at `metoffice/observation`: that day is told as `window-not-closed` (below), as the
  next release brings the rest of it.
- **Values are left out, or marked incomplete, because their window has not closed.** The answer carries a
  `window-not-closed` warning (`metoffice/observation`: the daily maximum, minimum and grass minimum temperature of 1 January after
  the last MIDAS Open release, whose rest comes with the next one; `metno/frost`: the daily maximum and minimum temperature until 18 UTC of the date, the
  precipitation sum until 06 UTC, the mean and every other daily element until the end of the date; the monthly values
  until the last day of the month at the same hours; `dmi/observation`: the day, the month and the year still
  running). The sources serve them as they stand and mark nothing, so a daily value of such a window is left out, and
  a monthly one is returned with `completeness:Incomplete` in its `quality_flags`.
  The warning names the parameter, the stations and when the earliest window closes (for the Met Office's 1 January,
  which release completes it: it names the next MIDAS Open release, published about once a year, and no date). Ask
  again after that time for the daily value, or end the window before the current month (or before that 1 January);
  the answer is not partial for a failure. `interpolate` and
  `summarize` cannot carry the mark, so they leave the monthly and annual value of an open window out too and tell it as
  a cause of their `source-data-left-out` warning (below).
- **A station you named has no rows while others do.** A `station-without-rows` warning lists the ids of `stations`
  that returned nothing in the window, in the order of the answer: the source holds no values of them there (the
  message names the `periods`, run or lead time that narrowed the request, which may hold them; a station whose dates
  were left out for another series or a half window is `other-window-left-out`'s, not named here), or, in the long shape
  with `drop_nulls` on, all were null and left out (`drop_nulls=false` shows them; the wide shape keeps them already,
  and the message does not offer the reason there). Ask `stations` for them without `timestamp` to see the span of
  their record. It names too a station of the list whose station list begins after the window: it is not read, and
  naming it does not read it (a station is named once: where no station of the list was read, `no-station-read` names
  them all). It is told for a list of ids only, not for a point, box, name or `rank`, and not for stations that were
  read where every station is empty (`parameter-without-rows`).
- **Some stations' files were let go.** The answer carries a `file-skipped` warning that names the stations whose file
  the provider could not use (a refused download, a file withdrawn since the listing, a maintenance page, a file that
  would not parse, a file with no forecast of the station): their values may be missing from an answer that is otherwise whole. The message names the cause
  and advises by it: try again later for a failed download, a withdrawn file, an error page or an empty body, or an empty directory;
  for a refused download or a file that would not parse a retry gets the same, so report it to the provider. Only the
  providers the page on [files that were let go](restapi/partial-answers.md#files-that-were-let-go) lists tell it (`chmi`, `lhmt`, `metoffice` and
  `dwd/dmo` do not), so an answer without the warning is not proof that every file was read. For a file of
  `dwd/observation`, `dwd/derived` or `hungaromet/observation` that the provider renamed (a 404 of a listed file) the
  retry is worth it at once: the listing of the directory is dropped, so the next request finds the file under its
  new name.
  A `file-skipped` of `dwd/observation`, `dwd/derived` or `hungaromet/observation` that names a directory and no
  station says that the provider's server listed it empty or not at all, or (`dwd/observation`) that it lists files and no description of its
  stations: the stations only it lists are not in the answer (a stations list, values or a history), and a later
  request finds them once the provider has filled it again.
- **An estimate says that source data was left out.** The answer of `interpolate` or `summarize` carries one
  `source-data-left-out` warning with the number of the stations it read that lost something, and the causes: a file
  the provider could not use (a refused download, a maintenance page, a file that would not parse, a directory found
  empty), whose values may be missing from the estimate (the message names the cause and advises as `file-skipped`
  does: try again later for a download, a page or a directory that may be back; for a refused download or a file that
  would not parse, a retry gets the same, so report it); dates of another series of the source (`metno/frost`), or of
  a day with only one of its two 12 hour windows
  (`metoffice/observation`), as `other-window-left-out` says for `values`, which are not a failure, so do not try
  again; values of a window that had not closed yet (`metno/frost` and `dmi/observation`: today, this month or this
  year, as `window-not-closed` says for `values`; `metoffice/observation`: 1 January after the last MIDAS Open
  release, whose rest the next release brings), which are partial and left out, and come back once the window
  has closed (ask again then, or end the window before the current period); and values a hard plausibility check rejected, which the
  estimate does not use. It is one warning, whatever the number of stations or causes, and an estimate tells none of
  `file-skipped`, `other-window-left-out` and `window-not-closed` of a station.
- **A station of `interpolate` or `summarize` is a 502, not a 404.** `No station found for ...` with a
  directory named says that the lookup of the stations went without that directory of the provider's server (empty, missing, or
  with no description), so a station that only it lists is not found: the station may well exist. Try again later. A
  404 for the same station means every directory was listed and none has it, or the directory that was skipped lists
  files and names the stations of its files, and this is not one.
- **A region is unknown.** `region` is the source's own, spelling included, and is compared whole, not fuzzily:
  `Hesse` is no `Hessen`, and `dwd/road` writes `HH`, not `Hamburg`. The 400 names the closest regions and the ones the
  network has; a network whose stations have no region says so, and is selected by `name`, a point or a box. A region
  holds what the source files under it, which for DWD's `Hamburg` includes three stations at sea.
- **A name matched nothing.** A name is matched fuzzily with a threshold (`name_threshold`, 0.8 by default); lower it
  or look at the best matches (`rank`).
- **Nulls were dropped.** The long shape drops rows without a value by default (`drop_nulls`); a reading the source
  marks as missing is null with the source's text in `quality_flags` (`raw:-999`), and a calm wind direction is null
  with `raw:0` (`calm-wind-direction` warning). `drop_nulls=False` shows them.
- **A station was skipped** for having too little data, if `min_coverage` is on (`station-skipped` warning), with
  `drop_nulls` on or off.

The `warnings` of the `metadata` block say what a partial answer is missing, see
[partial answers](restapi/partial-answers.md). Every code, what it means and what to do about it is on
[Warning codes](warnings.md).

## Credentials

AEMET, KNMI, MET Norway Frost and the Met Office (CEDA) need a key or an account, which you ask the provider for
(the provider pages say where) and give to wetterdienst as a setting:

| Provider and network | Variable | Python |
| --- | --- | --- |
| `aemet/observation` | `WD_AUTH__AEMET=<api_key>` | `Settings(auth={"aemet": "<api_key>"})` |
| `knmi/observation` (an EDR API key) | `WD_AUTH__KNMI_EDR=<api_key>` | `Settings(auth={"knmi_edr": "<api_key>"})` |
| `metno/frost` | `WD_AUTH__METNO_FROST=<client_id>` | `Settings(auth={"metno_frost": "<client_id>"})` |
| `metoffice/observation` | `WD_AUTH__CEDA=<username>:<password>` | `Settings(auth={"ceda": "<username>:<password>"})` |

`CredentialMissingError` says the setting to change. `CredentialRejectedError` says the provider answered 401 or 403
to the one you gave: it has expired (the Met Office token lives three days), was mistyped, or was revoked. Whether a
network accepts the credentials the process holds is one call: `wetterdienst auth --provider=aemet
--network=observation`, `GET /api/auth`, the MCP tool `auth`, or `Wetterdienst.is_valid(...)`; `providers` says only
whether they are `configured`. `valid` is `null` where the provider could not be asked in time: treat it as unknown.

Against the REST API or the MCP server the credentials are the server's, not yours: a 501 `credential-missing` or
`credential-rejected` is for whoever runs the server, who sets the variable in its environment. The hosted instance
serves the networks that need no key; for the others, run your own.

## Upstream outages

wetterdienst reads files and APIs of national services, and they are sometimes down, slow or changed. The failures
say which:

- **`NoInternetError`** (command line: exit 1 with `No internet connection: could not reach <url>`; REST 503): the
  connection could not be made. The message names the URL without its query or credentials, and the connection error
  is the exception's `__cause__`. Check the network, the proxy (`Settings(fsspec_client_kwargs={"trust_env": True})`,
  see [Proxy](settings/cache.md#proxy-and-certificates)) and, on the server, its own connection. Nothing was written to a `--target`.
- **`DownloadError`** (REST 502, 504 when it timed out): the provider answered with an error status, cut the answer
  short, or sent a file in a layout the parser does not know. The request was valid; try again later. If a provider has
  changed its files, that is a [bug to report](#reporting-a-problem).
- **`ProviderRateLimitError`** (a `DownloadError`; REST 503 `upstream-quota-exhausted` with a `Retry-After`): the
  provider limits how fast the key or client may ask (a 429, from any provider, which is not asked again) or the quota
  of the key it was given is used up. A walk that lets a failed file go with a `file-skipped` warning does not let a
  429 go: the files after it would meet it too, so the walk ends with this error, and one that fetches ahead ends at
  the station whose file was refused at the latest, without asking that file again. The key is fine: `auth` says
  `null` (unknown), not `false`, and `CredentialRejectedError` is not raised. The error carries the wait the provider sent (`Retry-After`,
  `RateLimit-Reset`, `X-RateLimit-Reset`) as `retry_after`, else 60 seconds for a 429. KNMI's EDR API allows a key 1,000
  requests an hour and answers the 1,001st with a 403 `Quota exceeded`, the status it gives a key it refuses, so
  wetterdienst reads the body of that first answer to tell them apart. Wait (the error says how long where the provider
  tells), or narrow the query (a shorter range, fewer stations); a query that `knmi/observation` can see takes more
  requests than a key has is refused before it starts.
- **A provider that throttles.** A burst of downloads can make a provider refuse your address for a
  while (DWD has been seen to); the failures then differ from run to run and pass later. Request less (one
  parameter, a shorter window, fewer stations) or wait; the [cache](python-api/exceptions.md#cache) keeps what was downloaded.

A 502, 503 or 504 of the REST API carries `Retry-After` (30 seconds): the request was valid and can be repeated.
Every one of these is safe to retry; a 4xx has to be changed first.

## Limits and timeouts

The library and the command line have no limits. The REST API and the MCP tools hold a request to three, so that one
request cannot take the server down; the answer names the limit and its value:

| `limit` | Default | What to do |
| --- | --- | --- |
| `stations` | 100 stations of a `values` or `history` request | name fewer stations, a smaller `rank`, `distance` or bounding box, and ask again for the rest |
| `rows` | 500,000 rows of an answer sent as one body, and the rows a `filter` or `first` holds | narrow the `timestamp` or the parameters. Over REST, `values` and `stations` can also use `format=ndjson` or `format=csv`, which stream; `interpolate`, `summarize` and the MCP tools cannot, and take a shorter window or fewer parameters |
| `stream_rows` | 10,000,000 rows of a streamed answer, and what a `filter` or `first` reads where it is the larger of this and `rows` | narrow it, or run the library or the CLI, which have no limit |

`GET /api/version` reports the limits of an instance (`limits`), and a client can size its request before it is
refused. A request has to be answered within `WD_RESTAPI_TIMEOUT` (60 seconds): a 504 `request-timeout` has
downloaded what it could, so the same request again is likely to succeed. For a long series, ask in pieces (a year at
a time) or from Python. See [Limits](restapi/limits.md) and [Timeout](restapi/limits.md#timeout), and
[Getting more than the limit](large-requests.md) for the ways to the data, in the order to try them.

The first lookup of French river stations (`eaufrance/hubeau`) can take longer than this, as
[every station's interval is measured](../data/provider/eaufrance/hubeau/index.md#the-first-lookup-is-slow). Ask again.

A server also works on only so many requests at once (`WD_RESTAPI_MAX_CONCURRENT`, 20 by default, `limits.max_concurrent`
in `/api/version`) and holds only so many rows of answers at once (`WD_RESTAPI_MAX_ROWS_IN_FLIGHT`,
`limits.max_rows_in_flight`): one past the cap, or a large request that waited half of the timeout for the rows of
others, is a 503 `server-busy` with `Retry-After`, and asking again after that time is the answer, see
[Concurrency](restapi/limits.md#a-busy-server) and [Rows in flight](restapi/running.md#rows-in-flight).

## Other things that go wrong

- **`422` `sql was removed` or `sql_values was removed`**: the REST API and the MCP tools take no SQL any more; the
  message says what to do. In the library and the command line it works.
- **A warning at start that names `WD_RESTAPI_SQL`**: the setting was removed and the variable is set to true; the
  server runs without SQL. Remove the variable.
- **`403 charts-disabled`**: the server answers no chart format (`WD_RESTAPI_PLOTTING` is off by default). Ask for data,
  or switch charts on where you run the server, see [Charts](restapi/charts.md); the command line and Python draw them
  without it. Nothing was read, so the request is cheap to repeat.
- **`400 image-too-large`**: a chart longer than 8192 px on a side; lower `width`, `height` or `scale`.
- **Stale or odd results from the cache.** `wetterdienst cache` prints the cache directory; delete it, or set
  `WD_CACHE_DISABLE=true` to run without it. A cache directory that cannot be written (a Docker volume that root
  filled) does not fail a request: wetterdienst warns once and keeps a cache in a temporary directory, see
  [Docker](docker.md#upgrading-from-an-image-that-ran-as-root).
- **`SSLError: CERTIFICATE_VERIFY_FAILED`**: `Settings(use_certifi=True)`, see [Known issues](../known_issues.md).
- **A parameter you expect is not there.** The names are canonical (`temperature_air_mean_2m`), and the provider's own
  are accepted too (`tmk`); `coverage`, the [glossary](../data/parameters.md) and the provider page list them. A
  value that came back in other units than the source's is converted, see [Units](units.md).
- **An old option or name is refused with a message naming the new one** (`station was renamed to stations`,
  `--convert_units was renamed to --convert-units`, `values.filter_by_sql` in Python): follow the message; the
  [changelog](../changelog.md) lists the renames.

## Reporting a problem

An [issue](https://github.com/earthobservations/wetterdienst/issues) with the output of `wetterdienst info` (the
version and the cache directory), the call that failed with its whole message, and, for a REST or MCP failure, the
`request_id` of the problem (the `X-Request-ID` header of every response, which the server logs with its own
failures). A provider that is down is that provider's to fix, but a change in its files is ours: say which URL.
