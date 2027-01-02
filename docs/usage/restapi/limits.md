# Limits and timeouts

What a server refuses, and what happens when a request takes too long.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/version"
```

`limits` of the answer are what the server holds requests to; 0 means none. See
[Ask about the server](server.md#version).

| `limit` | Default | What it bounds | Setting |
| --- | --- | --- | --- |
| `stations` | 100 | stations one `values` or `history` request reads | `WD_RESTAPI_MAX_STATIONS` |
| `rows` | 500,000 | rows of an answer sent as one body | `WD_RESTAPI_MAX_ROWS` |
| `stream_rows` | 10,000,000 | rows of a streamed answer | `WD_RESTAPI_MAX_STREAM_ROWS` |
| `files` | 1,000 | files one request asks a data provider for, see below | `WD_RESTAPI_MAX_FILES` |
| `groups` | 50,000 | groups of a [`statistics`](statistics.md) answer | `WD_RESTAPI_MAX_GROUPS` |
| `series` | 100 | series (stations × parameters) of a `statistics` request | none |
| `trends` | 1,500 | trends of a `statistics` request with [`trend`](statistics.md#trend-over-the-years) | none |
| `image_points` | 100,000 | points of a [chart](charts.md#image-size) | none |

| Setting | Default | What it does |
| --- | --- | --- |
| `WD_RESTAPI_TIMEOUT` | 60 | seconds a request may take until its answer begins |
| `WD_RESTAPI_STALL_TIMEOUT` | 600 | seconds a client may take nothing of a long answer |
| `WD_RESTAPI_MAX_CONCURRENT` | 20 | requests worked on at once |
| `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` | 500,000 | rows all answers being built hold together |

`0` switches any of them off. The library and the command line have none. A host sets them, see
[Run it for others](running.md). To get more than a limit allows, see
[Getting more than the limit](../large-requests.md).

## A refused request

A request whose estimate is over a limit is a 400 `limit-exceeded`, before anything is downloaded. (A `filter` or
`first` that then holds more than `rows` is refused as the stations are read, with "N rows so far".)

```json
{
  "type": "urn:wetterdienst:problem:limit-exceeded",
  "title": "Bad Request",
  "status": 400,
  "detail": "This request reads 1284 stations, more than the 100 this server allows for one request. Name fewer stations, or narrow the selection: a smaller `rank`, a smaller `distance` or bounding box. Request the rest in further calls.",
  "instance": "urn:wetterdienst:request:4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "request_id": "4f1f6c5c0f4e4e2b9a1d7c1c0d9b7a11",
  "limit": "stations",
  "maximum": 100,
  "requested": 1284
}
```

Some providers serve their data in many files: `fmi` a week of hourly data each, `lhmt` a day. `files` refuses a
request for more of them than the limit before the first is asked for, for `values` in every format, `statistics`,
`interpolate` and `summarize`. Where a shorter window helps, such a refusal has `fits_days` as well, the days of the
longest window that would fit (about 19 years of hourly `fmi` data for one station).

Counted are `aemet`, `chmi`, `dmi`, `eccc`, `fmi`, `geosphere`, `knmi`, `lhmt`, `metoffice`, `nrcs/snotel` and `rmi`,
over all stations, datasets and parameters of the request; for `interpolate` and `summarize` the nearest stations they
need at least.

Where a file holds a station's whole record, no shorter window helps: the `chmi` dataset `daily/data` is
11 files per station, so 91 or more stations of the whole dataset are refused.

A file is what is asked for one period:
`aemet` takes two requests for each, counted as one, and `metoffice` a second one for a station's year that has no
quality-controlled file.
The other providers are not counted: what they ask for is only known from a listing of their files.

An answer over `rows` that fits `stream_rows` is told to use `format=ndjson` or `format=csv`; one with a `first` is
told a narrower request, one with a `filter` alone that or a stream.

<details>
<summary>What the limits cover</summary>

- `stations` counts per station, not per dataset read; a `rank` counts as that many. For `interpolate` and `summarize`
  it is the stations with a record in the window within the widest radius, read outwards from the point (the radius is
  bounded too, see [Interpolation](../interpolation/answers.md#rest-api)).
- `rows` holds for `json`, `geojson`, `parquet`, a chart, `interpolate`, `summarize`, the listing of `stations`, and what a
  `filter` or `first` of `values` holds.
- `stream_rows` holds for `ndjson` and `csv` of `stations` and `values`, for what `statistics` reads, and for what a
  `filter` or `first` reads where it is larger than `rows`. A `values` stream with a `sort` and neither is held to `rows`.
- `image_points` counts the points of a chart, an image or the page, once the data is read. It is fixed.
- The default of 100 stations is the number `request.stations.ids` of the `metadata` block lists.

</details>

## Which stations are read

A request with a `timestamp` counts, and reads, only the stations that can have data in the window. The answer says how
many were left out in a `stations-outside-window` warning.

<details>
<summary>The rule, and what it does not cut</summary>

- A station counts if its list start is on or before the end of the window, and its list end is empty or at most 366
  days
  before the start (732 for annual data). The lag is fixed, so a list that ends a station days late still counts it, and
  it is never the request's `station_end_tolerance_days`.
- So the stations of a box on the North Sea that DWD's daily list holds, 114, are 50 for 2022-02-18 (`wind_gust_max`),
  and `all=true` of Geosphere's daily data for the last 365 days is about 504 stations of 1,102.
- A selection the rule cuts to nothing is an answer with no rows and this warning. Naming by id reads the stations whose
  list ended, not those whose list begins after the window.
- Not cut:
    - stations named by id (`stations`, `wmo_id`, `wigos_id`, `icao_id`), each read and counted, a closed one too. One
      whose list begins after the window is not read and not counted, see
      [Partial answers](partial-answers.md#stations-without-rows);
    - a `rank`, which counts as its rank and is walked as it is;
    - a `name`, which `filter_by_name` has cut already with the request's `station_end_tolerance_days`;
    - a list that publishes no start or end (`imgw`), and a `noaa/ghcn` hourly station with no row in
      `ghcnh-inventory.txt`;
    - ECCC, whose list start is after the first value of most stations;
    - `interpolate` and `summarize`, which cut the stations they rank themselves, with the buffer of the request.
- A walk that read no station is told in one `no-station-read` warning:
    - where every station was left out because its list begins after the window, it names the first ten;
    - where the selection holds no station, it says so ("no station with a record in the window", where there is one, as
      a name and a search by place match among the stations that have one);
    - it is not told where `stations-outside-window`, `unknown-station`, `positions-unavailable` or `file-skipped` says
      why, for `interpolate` and `summarize`, or where a station was read. `stations` does not tell an empty selection.

</details>

## How rows are estimated

The estimate is an upper bound: the readings the resolution can hold in the window, for each station and parameter.

<details>
<summary>What the estimate assumes</summary>

- It runs between the start and end of the station's record, within the `timestamp`; in the wide `shape` it is one row
  per
  timestamp. For `interpolate` and `summarize` it is the readings of the window for each parameter.
- The end a station list states lags the data of a station that still reports. One that is at most a week old (62 days
  for monthly, 732 for annual data) is counted to now. An older one at midnight UTC is a date, counted to the end of its
  day, and so is an hourly one that `eccc/observation` or `nrcs/snotel` write as a date of the station's standard time
  (read as the instant that day begins in UTC). An end with any other time of day than 00:00 UTC is that instant.
- A `rank` reads outwards until it has that many stations with values. Its rows are counted from the stations up to the
  `rank`-th whose list record reaches the window (without one, the releases read), not from the `rank` nearest: a
  nearest station that closed before takes no place. One whose list lags (as above) takes one. A station that takes a
  place and is empty all the same is replaced by the next one, which is not counted.
- Where the provider reads per period (DWD), `periods=recent` is counted as the last two years, not the whole record,
  and `now` alone as the last four days (10 minute data) or five (1 and 5 minute).
- A recent release that reaches back further (1 and 5 minute, annual) is counted from further back. A dataset with no
  release of its own (hourly and daily solar, hourly urban) or one that holds years (monthly derived, phenology) is
  counted from its record.
- A station without a published record (DWD's phenology) is counted from an assumed start: 1 January 1950 for historical
  data (before the oldest such archive the library reads; IMGW's begins in 1951), two years before the end for recent
  data, two days for current data.
- A forecast without a `timestamp` is counted from the steps of one run, from now to its horizon (MOSMIX-L 247 hours,
  MOSMIX-S 240, MOSMIX-SNOW 48, DMO 78, or 90 for the long run of `icon`, SWSMOS 167, UV index and pollen three days),
  so
  100 stations of MOSMIX-L with all parameters are over 2 million rows and a 400; a network that states none is counted
  over 16 days.
- `drop_nulls`, or a station with less data than its record, makes the answer smaller. So the time span of a request is
  bounded through the rows: a year of 1-minute readings of one parameter is 525,600, a century of daily ones 36,500.

</details>

## Timeout

A request has to be answered within `WD_RESTAPI_TIMEOUT` seconds (60). One that is not is a 504 `request-timeout` with
`Retry-After`.

- A `values` or `statistics` request that has read a station is usually [answered in part](#an-answer-in-part) instead.
- A stream may run longer: the timeout holds between two chunks. A chunk that takes longer ends the stream with an
  `error` line (CSV: the connection is cut).
- Retry it: what was downloaded is cached, so the same request is likely to succeed.

<details>
<summary>What stops with the answer</summary>

- The thread of a handler cannot be cancelled, so the walk over the stations is told to stop and ends at the next
  station, file or listing it would begin (`values`, `stations`, `interpolate`, `summarize`, the MCP tools, and the
  files fetched ahead). The station in hand is finished, a download that was begun arrives and is cached whole, and
  nothing more is read.
- A single download (up to the time and size the library holds a file to), the parse of a file and the readings of a
  station are not cut. The drawing of a chart is not cut either.
- A client that leaves stops the work the same way. With `WD_RESTAPI_TIMEOUT=0` a stream is held to no time.
- A reverse proxy in front usually has a timeout of 60 seconds too; set this one below it to get this problem.

</details>

## An answer in part

A `values` or `statistics` request that answers in one body does not wait for the 504 once it has read some stations. It
is a **200** with the rows so far and the warning `timeout-partial`.

A wait for a provider's rate limit
([`lhmt`](../../data/provider/lhmt/index.md#requests-a-minute), `fmi`) comes in the middle of a station, not between
two, and such a request can end in the 504 all the same. Check `metadata.warnings` before you take an answer
for the whole one.

```json
{
  "code": "timeout-partial",
  "message": "The request ran out of time (the server answers within 60 seconds), so this answer is partial: 3 of 8 stations were read and it holds what they returned. 5 stations were not read: ask for them next with stations=00003,00004,00005,00006,00007.",
  "stations": ["00003", "00004", "00005", "00006", "00007"]
}
```

Ask again with the `stations=` it names, in place of your selection. Where that is all that is missing, the warning
has it as [`next`](partial-answers.md#ask-for-the-rest) too. Do not rely on getting an answer in part rather
than a 504: it depends on the timing.

<details>
<summary>Which requests, and what the warning says</summary>

- One body means `json`, `geojson`, `compact`, `parquet`, the charts, a tool's `csv` or `ndjson`, and a `csv` or `ndjson` whose
  `sort` or `first` reads every station first.
- The walk stops a margin before the timeout, the larger of 5 seconds and a tenth of it (6 of 60), at most half of it,
  at
  the next station. A station that begins just before the margin and overruns, or an answer slow to build (many rows, a
  chart), is still a 504.
- The warning gives how many stations of how many were read, and the stations that were not as the `stations=` to ask
  next, in the order of the walk, at most as many as one request may name (`restapi_max_stations`, at most 200), and how
  many follow.
- In compact text it is the header line `# warning timeout-partial: ...`. A `csv` and a chart have it in
  `X-Wetterdienst-Timeout-Partial` (about 1,000 characters: the first stations and how many more, and to ask for
  `json`).
  A tool's `csv` or `ndjson` has it whole in the sentence before.
- `stations` replaces a `rank` with `latitude` and `longitude`, a `name`, a box, a `distance`, `region`, `all` or a WMO,
  WIGOS or ICAO id: the warning names the one to drop.
- A `rank` asks for the N nearest stations with values, so the warning gives no total: it says how many places were
  filled
  and names the next candidates, nearest first. They may fill fewer; ask again from that answer's warning.
- `sort`, `first` and `by` across stations (`by` without `station_id`, or a `sort` with `max_rows`) give the best of the
  stations read, and the warning says so. A `first` of each station needs no such word. The groups of `statistics` are
  those of the stations read, and `metadata.search` counts them.
- `file-skipped`, `source-fallback`, `other-window-left-out`, `window-not-closed` and `station-without-rows` for a named
  station that was read still stand. What only a whole walk can say (`parameter-without-rows`, `no-station-read`,
  `station-without-rows` for a station not read) is not said.
- A deadline during the first station is not an answer: that station is read to its end, or it is a 504.
- A stream, `interpolate`, `summarize`, Python and the command line are not answered in part. `interpolate` and
  `summarize` stay a 504 that advises a shorter window or fewer parameters.

</details>

## A client that stops reading

A server cuts the connection of a client that takes nothing for `WD_RESTAPI_STALL_TIMEOUT` seconds (600). The answer is
then incomplete and shows it: a stream lacks its last chunk and `end` line, a body is shorter than its
`Content-Length`.

Where the web app is in front, keep that above the app's own 300 seconds.

<details>
<summary>Which answers, and how slow is too slow</summary>

- It holds for a stream and for a body of more than 256 KiB, which hold their request's place and rows until taken. A
  smaller body is handed over whole, unless earlier answers on the same connection still wait to be taken.
- A client that reads slowly is not cut, however long it takes, as long as it takes what the buffers hold, up to about
  2 MB, once in the time: at the default about 3 KB/s. The next station is read when the last is nearly taken, so a long
  stream to a client not much faster than the server takes longer than the slower of the two needs.
- The web app's proxy passes an answer on no faster than its client reads it, and lets a client that takes nothing go
  after five minutes. Behind the app that ends first.

</details>

## A busy server

A server works on 20 requests at once, and builds answers of 500,000 rows in all. Past that it answers a 503
`server-busy` with `Retry-After`: retry after that time.

<details>
<summary>What counts, and when a request waits</summary>

- `/health`, `/ready` and `/` are not counted. A tool of the MCP endpoint is counted as one request.
- A request over the row budget waits its turn, at most half the timeout (30 seconds where it is 0), then is a 503. A
  request of more rows than the whole budget is served alone.
- A request keeps its place until the work is done and the answer is sent. See
  [Run it for others](running.md#concurrency) for what a host sets.

</details>
