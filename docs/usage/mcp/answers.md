# What an MCP tool answers

A tool answers what its REST route answers, including the [`metadata` block](../restapi/answers.md) with the licence and
the credit line. By default the answer is [compact text](../compact.md), which is much shorter than JSON.

## Formats

Most tools answer compact text when a call gives no `format`. `auth` answers JSON only. The REST API, the command line
and Python keep JSON as their default.

<!-- formats -->

| Tools | Formats |
| --- | --- |
| `stations`, `values` | `json`, `geojson`, `csv`, `ndjson`, `compact` |
| `interpolate`, `summarize`, `alerts`, `storm_cells` | `json`, `geojson`, `csv`, `compact` |
| `statistics` | `json`, `csv`, `ndjson`, `compact` |
| `station_ids`, `kostra` | `json`, `csv`, `compact` |
| `history`, `issues`, `coverage`, `providers`, `glossary` | `json`, `compact` |

<!-- /formats -->

No tool draws a chart. The formats `html`, `png`, `jpg`, `svg` and `pdf` belong to the [REST API](../restapi/charts.md),
the command line and Python.

A client that reads an answer as JSON passes `format=json`. Then the structured content is `{"result": {...}}`.

<details>
<summary>How the answer reaches the client</summary>

- `json` and `geojson` are the structured content of the result.
- `csv` and `ndjson` are a text block, as the REST API sends them. The structured content is then one sentence about
  the answer (media type and size, licence, attribution, the processing note and the warnings), followed by the body,
  because a client may hand the model the structured content alone. The same facts are in `_meta`, under
  `wetterdienst`.
- A long `csv` goes through the assistant's context.
- Compact text is the whole structured content, with no sentence in front. Its header carries the licence, the credit
  line, the processing note and the warnings (also in `_meta`). The `providers` text has each provider's terms in its
  tables, as its JSON does.
- `providers`, `coverage`, `history`, `issues` and `glossary` used to answer an object without `format`. Now pass
  `format=json` for one, which gives `{"result": {...}}`. Before, `history` and `issues` gave the object without
  `result`, and `glossary` gave `{"result": [...]}`.

</details>

<details>
<summary>How much shorter compact text is</summary>

Characters of compact text, where JSON is 100 %. The figures are examples; [Compact format](../compact.md) says how
they were measured.

| Tool | Size | Notes |
| --- | --- | --- |
| `values` | about 10 % | a long series fits the budget |
| `interpolate`, `summarize` | 10 to 20 % | a week of hourly data: 5,781 characters against 42,459 |
| `stations` | 25 to 50 % | the budget holds 474 stations of DWD observation, against 115 as JSON |
| `providers` | about 59 % | 12,266 characters against 20,727; never cut |
| `coverage` | 50 to 67 % | `noaa/ghcn` fits whole: 33,604 characters against 58,551 |
| `statistics` | about 50 % | under 33 % for days: 1,268 groups fit the budget, against 375 |
| `station_ids` | about 50 % | a search of 400 stations with long names is cut at 384, against 87 |
| `kostra` | 20 to 75 % | a single value 1,488 against 2,044, the whole table 5,477 against 25,031 |
| `alerts` | 71 to 93 % | 93 % whole, 71 % when cut: 61 of 80 warnings fit, against 33 |
| `history` | under 40 % | a station with 400 missing periods: 27,061 characters against 114,860 |
| `storm_cells` | 27 to 65 % | 886 against 1,513 with no cell; 20 cells 38,038 against 80,064 |
| `issues` | about 50 % | 8 runs of MOSMIX-L are 808 characters against 1,532 |

</details>

## The size of an answer

An assistant reads an answer in its context, and Claude Code saves a result of more than 50,000 characters to a file
instead of reading it. So an answer is held to **40,000 characters** of what the client receives.

- This holds for `values`, `stations`, `interpolate`, `summarize`, `statistics`, `station_ids`, `storm_cells`,
  `coverage`, `alerts`, `history` and `glossary`, in every format.
- The REST API, the command line and Python are not cut. They answer all that the [limits](../restapi/limits.md) allow.
- An answer over the budget is cut, not refused, and says so with the warning `answer-truncated`.
- `providers`, `kostra` and `issues` are not cut: their whole answers fit (DWD lists at most about 48 runs today).

**Ask for less to avoid a cut:** give `values` a `timestamp` window of a day or a week and name one parameter. That is
what the server's instructions tell an assistant to do. A forecast of ten days of three parameters is about 100,000
characters of long JSON, a window of 48 hours about 20,000. To get more than a tool gives, use the REST API or the
[library](../large-requests.md#from-an-assistant).

### What is kept

| Tool | What is kept, in the compact text and in JSON |
| --- | --- |
| `values` | whole timestamps: without `timestamp` those nearest to now, else the start of the window |
| `interpolate`, `summarize` | as `values`; the next window continues the answer |
| `stations` | the first stations of the list (the nearest of `rank` or `distance`), each with all its rows |
| `statistics` | the first groups; the totals cover all of them |
| `station_ids` | the first stations by provider, network and station id; ask with fewer ids |
| `storm_cells` | the most severe cells, in the order of the answer |
| `alerts` | every warning first loses its polygon and area lists; then whole warnings go |
| `history` | sections go first, from every history (`missing_data` first, `name` last); then whole histories |
| `glossary` | the first whole entries |
| `coverage` | descriptions are dropped first, then datasets |

<details>
<summary>What the answer-truncated warning says</summary>

- It is in `metadata.warnings` of a JSON answer, or a header line of compact text.
- It gives the rows returned of the total, the range kept, the `timestamp` window that asks for the rest (a value the
  tool accepts, ending where your window did) and ways to ask for less: a narrower window or fewer parameters. For a
  `values` answer that is not compact text, also `format=csv` with `shape=wide`, which is five to six times smaller than
  long JSON.
- Where the request selected its stations by `rank` or `name` (at Met Norway's Frost also by `distance` or a box), the
  warning of a `values` answer names the `stations` to ask with beside the window: a shorter window may select others.
  So it does where the request ran out of time, to leave out the stations not read.
- Where one request gives exactly the rest of a `values` answer, the warning has it as
  [`next`](../restapi/partial-answers.md#ask-for-the-rest) (a `# next:` line in compact text).
- A `csv` answer has no block. There it is the `X-Wetterdienst-Truncated` header and a sentence of the tool, never a row.
- An `ndjson` answer has the block as its first line. Its headers are in the sentence of the tool and in `_meta`.
- `metadata.counts.rows` counts the rows returned.
- A list of `stations` or `station_ids` says how many match, as `metadata.counts.stations_matched`, next to
  `counts.stations`, the ones returned. For `csv` it is the `X-Wetterdienst-Stations-Matched` header, the sentence
  ("Stations matched: 700.") and `wetterdienst.stations_matched` in `_meta`, whether or not the list was cut.

</details>

<details>
<summary>Which rows of values, interpolate and summarize are kept</summary>

- A `values` answer keeps at least one timestamp. Without a `timestamp` it keeps the end nearest to now: the start of a
  forecast (which [starts at now](#a-forecast-starts-at-now)) or the latest part of a `recent` or `historical` record.
- A window cannot split a timestamp. Only where one timestamp alone is over the budget are its rows cut: then ask for
  fewer parameters or stations.
- Compact text is cut the same way, every table to the same timestamp. Where one timestamp alone is still too much
  after whole stations, its readings are never split. The note of a compact answer never offers `csv` with
  `shape=wide`, which is larger.
- With `filter`, `sort`, `first` or `by` (see [Choose the rows](../restapi/choose-the-rows.md)) the answer has the rows of
  that order, after `max_rows` if you gave it (the `rows-capped` warning says so), and is cut in it: with
  `sort=-value` the highest stay. The note says how many of how many rows matched and how many values were searched,
  and `metadata.search` stays. To find a record, ask for it (`sort=value&first=1`) instead of reading window by window.
- To meet two parameters at one time, name both: `filter=temperature_air_min_2m<0,wind_gust_max>=17.2` over the two
  requested parameters gives the days of frost and strong gusts, with the rows of both
  ([Parameters as columns](../restapi/choose-the-rows.md#parameters-as-columns)).
- `interpolate` and `summarize` need a `timestamp`, so the start of the window is always kept. They have no `shape`, so
  the note offers `format=csv` (about half the size of the JSON). The stations listed are those of the rows kept, and
  the compact note offers no `csv`, which is larger than the text.
- Their `metadata.request`, cut answers too, says the `elevation` used and which parameters were corrected for it
  (`elevation_corrected`). A `csv` answer has them as `X-Wetterdienst-Elevation` and
  `X-Wetterdienst-Elevation-Corrected`, in the sentence of the tool ("Elevation: 1500.0 m. Corrected for the
  elevation: ...") and in `_meta`. A header is left out where there is no elevation or nothing was corrected.

</details>

<details>
<summary>Which stations of a long list are kept</summary>

- A `stations` call with `name` is never cut: it asks for a few stations.
- Otherwise (`all`, a box, ids) the first stations that fit stay, in the order of the list. The note says how many
  match and that `latitude` and `longitude` with `rank` or `distance`, or `name`, narrow it.
- A wide `distance` lists hundreds of stations (983 within 500 km of Berlin): the nearest stay, and the note says how
  many lie within it and how far the farthest returned one is. It suggests a smaller `distance`, or `rank`.
- A large `rank` is cut the same way (`rank=700` asks for 700). The note says how many were asked for, how many are
  returned and how far the farthest is, and suggests a smaller `rank`.
- A larger `rank` never returns fewer stations than a smaller one that was not cut. For that, an answer within about
  one station of the budget is cut too; a `rank` that fits with room for the note is unchanged.
- The same holds for a longer `timestamp` window, and for the groups of `statistics` listed per station.
- It is not promised between two cut answers (the digits of the note can cost a station), for `statistics` with
  `per=none`, or for a longer list of `station_ids` (an id can bring another provider's licence and credit line).
- In the compact text the table ends where the budget did, its end line counts the rows kept, the `selection` line of
  the header still says how many matched, and the warning is a header line.

</details>

<details>
<summary>Which storm cells are kept</summary>

- The longest run of the most severe cells that fits is kept (cells of one severity in the order of the answer). A
  cell's outline and its `track` go with it, and the `track` rows of cells left out are gone.
- A real cell of DWD is about 1,900 characters of compact text and 3,900 of JSON: 100 cells are cut to the 20 most
  severe as text and to 9 as JSON.
- The warning says how many of how many cells are returned, the severity of those left out and how to ask for less (a
  place, `min_severity`, `geometry=centroid`, `track=false`, only what the request has not used).
- An answer that fits is whole, with no room kept for the note. A single cell over the budget is kept, and the note says
  the answer is still too long.

</details>

<details>
<summary>How long warnings are shortened</summary>

A warning for a coast is 80,000 characters, and three warnings for Kiel were 184,612 characters of REST JSON (live on
2026-11-23; the 34 of Germany were 1,290,282), so warnings cannot be kept whole. An answer over the budget is cut in
steps, each only where the one before is still too long:

1. Every warning loses its polygon (`geometry` null) and its lists of areas (`area_names` and `warncell_ids` empty, but
   the areas matching your `name` stay). Compact text drops the tables `geometry`, `area_names` and `warncell_ids` of each
   warning, and the note says so. A warning is then 1,000 to 1,600 characters: the 34 of Germany are 38,000, the three
   of Kiel 4,800.
2. For a `name` that matches many areas (1,644 in one warning for a coast), only the first 25 per warning stay, about
   1,000 characters. The note names the warnings that have more.
3. As many warnings as fit, the most severe first, then the most urgent, then the earliest onset. A request for a place
   holds only its warnings, so they need no sorting by place. The note names the warnings left out as `event (severity)` and
   how to ask for fewer: a more specific `name`, a `name` added to a point (both must hold), or a place where none was
   given.

The polygon and the areas are not available through the tool: the REST API, the command line and Python give them.

A `name` that matches no area of any warning in force gives a `no-area-matched` warning beside `no-alerts-for-place`.
That is no all-clear: a place without a warning is in no list, and a name that is not DWD's German one is in none either.
Ask by point, or, for a request with a point, leave out the name. The REST API, the command line and Python add no such
warning.

</details>

<details>
<summary>Which parts of a station history are kept</summary>

- A station with 400 missing periods is 27,000 characters of compact text and 115,000 of JSON, three of them 80,000 and
  350,000. Where an answer is over the budget, sections are left out of every history, in this order: `missing_data`,
  `parameter`, `device`, `geography`, and `name` last. The warning names them and says to ask for them with `sections`, a
  station at a time.
- Where the first section alone is over the budget, the first histories that fit are kept, and the note says how many
  of how many. Where one station's section is itself over it (the missing data of Kiel: 83,000 characters of JSON), the
  note says so and that `format=compact` is smaller.
- With `with_stations` the table of stations lists those of the histories returned.
- Compact text and JSON are cut by one rule, so the larger JSON keeps fewer sections: that station loses `missing_data`
  as JSON (34,680 characters) and is whole as text (27,061).
- A fitting answer is whole. No room is kept for the note, so a station added can take sections from those already
  returned. `name` and `geography` are kept wherever they fit.

</details>

<details>
<summary>What a long parameter list of coverage loses</summary>

`coverage` is not rows but resolutions, datasets and parameters with a description each. Some networks are over the
budget, for example `noaa/ghcn` (59,000 characters of JSON, 34,000 compact, so cut only as JSON), `dwd/observation`
(89,000 and 59,000) and `dwd/phenology` (139,000 and 85,000). It is cut in steps, measured on what the client receives:

1. nothing is cut;
2. every parameter's `description` is null, and everything else stays;
3. whole datasets, in the order of the network, as many as fit;
4. where the first dataset alone is too long, its first parameters. The others are not available through the tool.

The note names the datasets left out as `resolution/dataset`. Ask for one with `datasets=<name>` and
`resolutions=<resolution>` to get its full detail. Where a dataset is over the budget even alone (`noaa/ghcn`
`daily/data`, 210 parameters) no request can give its descriptions, so the note names `glossary` instead. The answer keeps
its shape: the warning is in `metadata` of the JSON or in the header of the compact text.

`providers` is not cut: 12,000 characters as compact text (the default) or 20,000 as JSON.

</details>

<details>
<summary>How much of the glossary one call gets</summary>

The whole table of 638 parameters is 147,737 characters of JSON or 96,353 of compact text.

| Call | Entries or size |
| --- | --- |
| no filter | the first 164 as JSON, the first 252 as text |
| `parameter=temperature` (210 parameters) | 46,699 characters as JSON, cut to 177 entries; 29,450 as text, whole |

A whole answer keeps no room for the note. The note says how many of how many entries are returned, in the glossary's
order, and how to get the rest:

- `format=compact`, where the same request is whole as text (`unit_type=temperature`, `parameter=temperature`);
- otherwise narrow with `parameter` (a text the name holds) and `unit_type` (one quantity), since `limit` keeps only the
  first entries.

</details>

<details>
<summary>How the 40,000 characters are counted, with the with_metadata block</summary>

The budget is a constant of the server and applies to tools only. It counts the answer as the client gets it:

| Format | What is counted |
| --- | --- |
| `json` | the answer with `metadata` and `with_metadata` |
| `csv`, `ndjson` | the structured content as JSON: the sentence with the licence and note, then the body, each newline and quote escaped |
| `compact` | `{"result": <text>}` as JSON |

The `with_metadata` block (units, quality legend, settings) can be over the budget by itself, as for a dataset with many
parameters. It counts and is kept, and rows are cut to make room.

It is left out only where not even one timestamp or station fits with it, and one fits without it. The always-present
`metadata` stays, and the note says how long the block was and that `coverage` and `glossary` give the units.

A `name` and a single station are not cut. There the block is left out where it is what makes the answer too long: a
60,000-character block (`noaa/ghcn` with `with_metadata`) is left out, and nothing else.

</details>

## A forecast starts at now

A forecast is the rows of a model run, and the latest MOSMIX-L or DMO run starts hours before you ask: at 14:28 UTC its
first row can be 10:00. So `values` for a forecast network (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`,
`dwd/uvi`) leaves out the rows before the current hour (UTC). A `forecast-from-now` warning says so and names the
`timestamp` window for the earlier hours. To read the past hours of today, give a time window
(`2026-11-12T10:00/2026-11-12T14:00`). The REST API, the command line and Python answer the whole run.

<details>
<summary>Which requests are cut, and how</summary>

- **No `timestamp`:** every row before now is left out.
- **A `timestamp` of whole days that contains now**, one day or a span (`2026-11-12`, `2026-11-12/2026-11-14`): the rows
  of today before the current hour are left out, as the instructions tell an assistant to give a day. The days before
  today that you named stay. A time part on either side makes it an exact window, served as asked, as is a month or a
  year.
- **Left as they are:** a day window wholly in the past or future, a run asked for by its `issue` (an older run is past
  by nature), a network that is not a forecast, and `interpolate` and `summarize`, whose `timestamp` is required.
- The start of now follows the resolution of a row: the current hour for an hourly forecast (the only one a network has
  today) and for anything finer or subdaily, the current 6-hour period of a `6_hours` forecast, the current day of a
  daily one, the month of a monthly one and the year of an annual one. For the daily `dwd/pollen` and `dwd/uvi`, a value
  stamped before today is left out and today's stays.
- A frame of several resolutions gets one window for each in the note, since one window can span rows of another that
  were kept. A run that is over answers no row and says so.
- MOSMIX-S and SWSMOS start at the current or the next hour. No row is left out, and no note is given, where the run
  starts at or after the current hour.
- The warning is in `metadata.warnings` (the codes are on [Warning codes](../warnings.md)). For `csv` and `ndjson` it is
  the `X-Wetterdienst-Forecast-From-Now` header and the sentence of the tool; an `ndjson` answer also has the block as
  its first line.
- The cut is made before the size budget, so the budget goes to hours still to come, and before `filter`, `sort`,
  `first` and `max_rows`: `max_rows=3` is the first three rows from now, and `metadata.search` and `rows-capped` count
  from now.
- `coverage` and `providers` give the `kind` of a network.

</details>

## Text from the providers

A tool passes on text that a provider wrote: station names, the free text of DWD warnings (`headline`, `description`,
`instruction`) and the remarks and instruments of a station's history. The server does not filter or mark it.

Treat it as untrusted input, as you would a web page. An assistant that also has tools which act (send, write, run,
fetch) should not follow an instruction found in such a field. The
[threat model](https://github.com/earthobservations/wetterdienst/blob/main/.github/SECURITY.md) has the rest.
