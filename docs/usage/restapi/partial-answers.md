# Partial answers and warnings

An answer can be partial and still be no failure. `metadata.warnings` says what is missing.

```json
{
  "code": "unknown-station",
  "message": "No station with station_id 99999 for the requested parameters and periods of DwdObservationRequest."
}
```

- **Branch on `code`**; it stays. The `message` may be improved. New codes are added, so read the ones you know.
- Some warnings also have `parameter` and `stations` (the first few; for most codes ten).
- `answer-truncated` and `timeout-partial` may have [`next`](#ask-for-the-rest), the arguments that get what was left
  out.
- [Warning codes](../warnings.md) says what each code means and what to do, and how a warning reaches each surface.
- A CSV or a chart has no block: the codes are in the header `X-Wetterdienst-Warnings`.
- An error has no `warnings`: it is a [problem](errors.md).

## Ask for the rest

```json
{
  "code": "timeout-partial",
  "message": "The request ran out of time ...",
  "stations": ["00003", "00004"],
  "next": {"stations": ["00003", "00004"]}
}
```

Send the same request with the arguments of `next` replaced:

- `timestamp` replaces the window.
- `stations`, joined with commas, replaces your selection of stations: drop `name`, `rank`, `latitude`, `longitude`,
  `distance`, a box, `region`, `all` or an id of another kind.

The rows of this answer and of that one are then the rows of the whole answer, none missing and none twice, as long as
the source has not changed. A flag of a soft check that reads a series (`stuck`, `step`, `relations`) may differ where the two meet.
That answer may have a `next` again: follow it until there is none. An answer may carry two, one on each warning; follow
both.

A warning has a `next` only where one request gives exactly the rest. There is none:

- for a cut answer of a request without `timestamp`: give a window to be able to follow `next`;
- for rows chosen with `filter`, `sort`, `first` or `max_rows` (for a timeout: chosen or ranked across stations);
- for a forecast network, whose next run may land between the two requests;
- for `interpolate`, `summarize`, `statistics` cut to a tool's budget, and `stations`;
- for a cut answer whose rest begins within a day after one of the source's releases ends (`periods`, such as the turn
  of the year between `historical` and `recent`), or today: the next request would not read the release before;
- where a timestamp alone is over the budget, or more stations are left than one request may name;
- for a `rank` or `name` request that ran out of time;
- where the next request could read a station otherwise: the station list says it ended long before the new window
  starts, or it would be named by `stations` where your selection (any but `stations` or `all`) holds it for only
  some of the datasets asked;
- for a cut answer, where `plausibility_step`, `plausibility_stuck` or `plausibility_relations` is `hard` (what they
  find depends on the readings around it), or the server drops stations with too few values (`WD_TS_MIN_COVERAGE`).

An answer whose rows are cut and that is out of time has a `next` on both warnings or on neither.

The `message` then says what you can do. In compact text `next` is a header line after the warnings:
`# next: timestamp=2026-07-04T00:00:00+00:00/2026-07-31; stations=00003,00004`.

## All codes

| Code | When |
| --- | --- |
| [`unknown-station`](../warnings.md#unknown-station) | an id the network has no station for |
| [`station-without-rows`](../warnings.md#station-without-rows) | a named station has no rows, others do |
| [`stations-outside-window`](../warnings.md#stations-outside-window) | the window leaves stations out |
| [`no-station-read`](../warnings.md#no-station-read) | the walk read no station |
| [`station-skipped`](../warnings.md#station-skipped) | `min_coverage` dropped a station |
| [`positions-unavailable`](../warnings.md#positions-unavailable) | a search by place where stations have no position |
| [`parameter-without-rows`](../warnings.md#parameter-without-rows) | no values of a parameter asked for |
| [`parameter-ended`](../warnings.md#parameter-ended) | the source stopped publishing it |
| [`period-not-published`](../warnings.md#period-not-published) | a period is not published |
| [`period-not-narrowing`](../warnings.md#period-not-narrowing) | `periods` has no effect |
| [`deprecated-option`](../warnings.md#deprecated-option) | an old name of a [renamed option](../settings.md#renamed-options) |
| [`deprecated-parameter`](../warnings.md#deprecated-parameter) | an old parameter name |
| [`file-skipped`](../warnings.md#file-skipped) | a file of the source was let go |
| [`source-fallback`](../warnings.md#source-fallback) | a secondary source was read |
| [`unreadable-timestamp`](../warnings.md#unreadable-timestamp) | rows with no readable time |
| [`other-window-left-out`](../warnings.md#other-window-left-out) | dates of another series or half a window |
| [`window-not-closed`](../warnings.md#window-not-closed) | a day or month still going on |
| [`missing-value-marker`](../warnings.md#missing-value-marker) | the source wrote a missing marker |
| [`calm-wind-direction`](../warnings.md#calm-wind-direction) | a calm has no direction |
| [`rejected-by-plausibility`](../warnings.md#rejected-by-plausibility) | a hard check removed values |
| [`rows-capped`](../warnings.md#rows-capped) | `max_rows` cut the answer |
| [`answer-truncated`](../warnings.md#answer-truncated) | an MCP tool's answer was cut |
| [`forecast-from-now`](../warnings.md#forecast-from-now) | a tool's forecast starts now |
| [`timeout-partial`](../warnings.md#timeout-partial) | [an answer in part](limits.md#an-answer-in-part) |
| [`incomplete-groups`](../warnings.md#incomplete-groups) | a group lacks values |
| [`gaps-allowed`](../warnings.md#gaps-allowed) | `max_missing` let gaps in |
| [`no-values-in-groups`](../warnings.md#no-values-in-groups) | groups outside the series |
| [`completeness-unknown`](../warnings.md#completeness-unknown) | the expected count is unknown |
| [`ties-not-shown`](../warnings.md#ties-not-shown) | tied groups are cut off |
| [`source-flags-unknown`](../warnings.md#source-flags-unknown) | the check `source` reads no verdict there |
| [`extreme-flagged`](../warnings.md#extreme-flagged) | the extreme is a doubtful reading |
| [`source-data-left-out`](../warnings.md#source-data-left-out) | an estimate lacks source data |
| [`no-station-within-distance`](../warnings.md#no-station-within-distance) | no station near enough |
| [`point-not-surrounded`](../warnings.md#point-not-surrounded) | the stations do not surround the point |
| [`parameter-not-estimated`](../warnings.md#parameter-not-estimated) | an estimate does not cover it |
| [`elevation-unknown`](../warnings.md#elevation-unknown) | stations without elevation left out |
| [`network-failed`](../warnings.md#network-failed) | `station-ids` could not read a network |
| [`network-rate-limited`](../warnings.md#network-rate-limited) | `station-ids` got a 429 |
| [`network-not-configured`](../warnings.md#network-not-configured) | `station-ids` lacks a credential |
| [`station-file-unchecked`](../warnings.md#station-file-unchecked) | a station's file was not checked |
| [`unknown-parameter`](../warnings.md#unknown-parameter) | `glossary` knows no such name |
| [`network-not-importable`](../warnings.md#network-not-importable) | the server cannot import a network |
| [`wmo-ids-unavailable`](../warnings.md#wmo-ids-unavailable) | stations listed without `wmo_id` |
| [`wigos-ids-unavailable`](../warnings.md#wigos-ids-unavailable) | stations listed without `wigos_id` |
| [`station-codes-unavailable`](../warnings.md#station-codes-unavailable) | stations listed without `short_code` |
| [`no-alerts-for-place`](../warnings.md#no-alerts-for-place) | no warning is for the place |
| [`no-area-matched`](../warnings.md#no-area-matched) | a tool's `name` matched no area |
| [`no-storm-cells-for-place`](../warnings.md#no-storm-cells-for-place) | no cell for the place |
| [`scan-stale`](../warnings.md#scan-stale) | the radar scan is old |
| [`radar-stale`](../warnings.md#radar-stale) | the radar run is old |

## Files that were let go

`file-skipped` says values may be missing because the provider let a file go. A request can hold more than one, as a
skipped directory is told on its own.

<details>
<summary>Which failures count, and whether a retry helps</summary>

- The cases are: a refused download, a file withdrawn since the listing, an error page answered with HTTP 200 (a
  maintenance page, an exception report), an empty body, a file that would not parse, a directory found empty.
- It carries `stations`, and its message names the datasets read at them: a provider says which station, not which of
  its
  files. A file that serves every station of the request is every station's.
- A station is named whether its frame came back empty or `min_coverage` dropped it: it is missing for the failure, so it
  may carry `station-skipped` as well. The one exception is a rank walk that passed a station over and went on to fill
  its `rank`: the replaced ones are not named. A rank walk that ends short, or empty, names them all.
- The message gives the cause, and its advice follows it:
    - **try again later:** a failed download (a reset, a timeout, a 5xx, a 408 or 425), a withdrawn file, an error page
      or empty body (such as FMI's rate limit), an empty directory;
    - **report it to the provider, retrying will not help:** a refused download (too large, too slow, an off-host
      redirect, a 400, 401, 403 or 410, or an exception report such as `InvalidParameterValue`) and a file that would
      not parse.
- A file of `dwd/observation`, `dwd/derived` or `hungaromet/observation` that the listing named and the server answers
  with a 404 is told as withdrawn. The cached listing of its directory is dropped, once per directory and request, so
  that a retry finds the file under its new name.
- Listings are otherwise kept 12 hours (1 hour for HungaroMet's `recent` and `now`).
- `dwd/swsmos` tells the cause of the newest run it could not read: a 404 is a withdrawn run, a zero-byte 200 an empty
  body, an unparseable body an unreadable one, a directory with files and no run a file the reader cannot use, an empty
  or missing one an empty directory.
- `knmi/observation` tells a closed station whose dates the API refused: its values are not affected, but it is listed
  without an `end_timestamp`, as if still open. The full station list (`all`) names it, and an answer of values only if
  it reads that station (`interpolate` and `summarize` included; in Python `values().all()`, not the results of
  `query()`). A filtered station list (`station`, `name`, `rank`, a distance, a box and so on) shows such a
  station without an end and without a warning.
- `dwd/pollen` and `dwd/uvi` tell a region or place the file does not hold as a file with no forecast of the station,
  which a retry does not change.

</details>

<details>
<summary>Which providers tell a file they let go</summary>

This is done for `aemet/observation`, `dwd/derived`, `dwd/observation`, `dwd/poi`, `dwd/pollen`, `dwd/road`,
`dwd/swsmos`, `dwd/uvi`, `fmi/observation`, `hungaromet/observation`, `imgw/meteorology`,
`knmi/observation`, `meteofrance/observation`, `meteofrance/synop`, `metno/frost`, `noaa/ghcn` and
`smhi/observation`; for any other provider a file it lets go without telling is not known.

So another warning may name a station whose file was let go.

A download that failed and was made again with success is no file let go. The provider logs each file it lets go at
level `WARNING`.

What the source answers is no file let go either: a 404 for a station that does not report the parameter, Frost's 404
and 412 for no data, an AEMET `estado` of 404, or a month file of
`dwd/derived` that the index never listed.

</details>

## A directory that is missing

`dwd/observation`, `dwd/derived` and `hungaromet/observation` look stations up in directories of the provider's
server. A
missing or empty one is skipped, and the answer is a 200 with `file-skipped`.

<details>
<summary>What the warning says, and when a station lookup is a 502</summary>

- A directory is missing on a 404 and empty where its index page lists no link; a `dwd/observation` directory that lists
  files and no description of its stations (for the extreme wind, none of its FX3 or FX6) is treated alike, and its
  listing is not cached, as DWD uploads the description after the files.
- The warning has no `stations`. It names the directory, the dataset and the periods skipped (`the historical stations
  of
  daily/climate_summary were not looked up`): a station that only that release lists is not in the answer, and its
  values
  or history are not read. A dataset whose one directory is empty (the solar datasets list one for every period) answers
  no station.
- A station found in another period whose `historical` file list is empty is named by `file-skipped` (`values`), or by a
  second warning that lists the stations whose history was not read (`history`). A `history` with the warning is not
  cached.
- A station only the skipped release lists is not found. `interpolate` and `summarize` with such a `station` have no
  answer to put a warning in, so they answer a 502 `upstream-failed`, not a 404:

    ```text
    No station found for 00044. The lookup of the stations went without the directory `climate/monthly/kl/historical/`
    (its listing came back empty or missing), so a station that only it lists is not found, and this may be one.
    Try again later.
    ```

- Which ids get the 502:
    - an empty or missing directory says nothing of its stations, so every id the lookup does not find;
    - a directory with files and no description names its stations in its file names, so only an id among them.
- MCP tools give the same text, the command line exits 1 with it, Python raises `StationListingIncompleteError`.
- Only these three cases are told this way. A connection that cannot be made (503), a reset, a timeout or a 5xx (502
  or 504) and a 200 page that is no index (a `DownloadError`, a 502) are errors, never "no data".
- No empty listing is kept, so the next request lists again. `describe_fields` stays an error.
- A station with no file in a listing that is there has no history of it: the source's answer, and no warning.

</details>

## Stations without rows

Where stations were named by id and some returned nothing, `station-without-rows` says which. A search by place is
expected to find empty stations and is not told.

<details>
<summary>When a station has no rows, and when it was not read</summary>

- A station has no rows when the source holds no values in the window, or, in the long shape with `drop_nulls` (the
  default), when all its values were null and left out. With `drop_nulls=false` and in the wide shape such a station has
  rows and is not named. With `min_coverage` a station with any value is `station-skipped`'s.
- A null with a `raw:` token is counted by `missing-value-marker`, `calm-wind-direction` or `rejected-by-plausibility`;
  one without is counted by none.
- The message gives the window and what narrowed the request (`periods`, a run, a lead time), with what to ask instead.
- A station whose list begins after the window's end is not read (naming it does not read it). It is named apart from
  the ones read: "Station B was not read: the station list begins after the window's end, ..."
- That holds also where no other station has rows, as long as one named station was read. Where all were read and none
  has rows, `parameter-without-rows` names them; where none was read, `no-station-read` does.
- It is not told for an unknown id (`unknown-station`), a station of `file-skipped`, one `min_coverage` dropped, one whose
  dates were left out for another series (`other-window-left-out`), or for `interpolate` and `summarize`.
- It is raised once the walk has read every station, so a stream the client stops, a walk that fails and a rank that
  ends
  early name none. A streamed answer carries it in the `end` line, a streamed CSV not at all.
- [Which stations are read](limits.md#which-stations-are-read) explains the window.

</details>

## A parameter without values

`parameter-without-rows` says the request succeeded and holds none of a parameter you asked for, so it is not asked
again in a loop.

<details>
<summary>What counts, and why a monthly value can be empty</summary>

- It carries `parameter` (`resolution/dataset/parameter`, or `resolution/dataset`) and the stations it was asked at. A
  parameter asked for by name is told when no station has a row of it; a dataset asked for whole only when no station
  has
  a row of any of its parameters. A parameter that some stations have is not told for the others.
- A station that begins after the window is not read; one skipped by `min_coverage` had rows; readings all null and left
  out by `drop_nulls` are no rows. A dataset that needs a window is refused without one.
- The message says `in the periods asked for`, `in the run issued` or `in the lead time asked for` where the request
  narrowed itself, and suggests another only where it can hold values (`icon_eu` has no long run).
- A monthly or annual value is dated 00:00 UTC on the first day of its month or year and kept only if that moment is in
  the window. So `2023-06` for an annual value is empty whatever the source has: the message says so and names the month
  or year to ask (and that it is not over, where it is still running).
- It says nothing of the source being behind, or of what a later request will find: a source that is late cannot be told
  from one that never reports the parameter.
- `parameter-ended` already names a parameter, so it is not told again; nor is it told for `interpolate` and
  `summarize`.
- In Python it is a log line at level `WARNING` and is in the `warnings` of the result.
  `wetterdienst.util.response_warnings.recorded_warnings()` gives it after `begin_response()`, as the REST API and the
  command line do.

</details>

## Estimates

`interpolate` and `summarize` report source data left out in one warning, `source-data-left-out`, with the causes.

<details>
<summary>The causes it names</summary>

- The stations around a point are candidates, nearest first, so the walk's own warnings (`file-skipped`,
  `other-window-left-out`, `window-not-closed`) are not told for each. The message says `at N of the M stations it
  read`,
  then each cause with its stations (`stations` has the first ten):
    - a file the provider could not use (the cases of `file-skipped`, with its advice);
    - dates of another series or of half a window (`other-window-left-out`, counted in dates for each parameter);
    - values of a window that had not closed (`window-not-closed`). An estimate cannot carry the
      `completeness:Incomplete` mark, so it leaves monthly and annual values of an open window out too;
    - values a hard [plausibility check](../../data/plausibility.md) rejected, counted by check. A value a soft check
      flags `suspect:` is left out of an estimate in every mode and is not counted.
- A station read and not used, because enough nearer ones were found, is not counted. A cause is told only where the
  provider tells it, so an estimate without the warning is no proof that every file was read.
- The lookup's `file-skipped` for an empty directory is told beside it, without a station.
- In Python it is a log line at level `WARNING`; it is in the `warnings` of the result of
  `interpolate()` and `summarize()` too.

</details>

## Counted nulls

`missing-value-marker`, `calm-wind-direction` and `rejected-by-plausibility` are one warning for the request. The
message gives the total, the first five stations with their counts, and how many more.

<details>
<summary>What the counts cover</summary>

- `1400 readings ... are null, at 01975 Hamburg-Fuhlsbüttel (18), ... and 92 more stations`; `stations` lists the five.
  Names are cleaned of control characters and cut at 60 characters.
- The text is the same in every answer with a `warnings` block and on the command line's stderr. A CSV of REST or MCP
  carries the code only.
- A count is of what was read, so a station it names may have no row in the answer. In a stream the `metadata` line
  holds
  the count so far, which the `end` line replaces.

</details>
