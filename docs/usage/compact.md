# Compact format

The compact format is an answer as text: a header and tables. It carries the data, units, flags, licence and warnings of
the JSON in far fewer characters, for an assistant or a script that pays for every character.

| To find | Go to |
| --- | --- |
| an example | [An answer](#an-answer) |
| the rules of lines, cells and flags | [The grammar](#the-grammar) |
| how to read it in a script | [Reading it](#reading-it) |
| the tables of one tool | [interpolate and summarize](#interpolate-and-summarize), [stations](#stations), [providers](#providers), [coverage](#coverage), [statistics](#statistics), [station ids](#station-ids), [history](#history), [kostra](#kostra), [glossary](#glossary), [alerts](#alerts), [storm cells](#storm-cells), [issues](#issues) |

| Where | Ask with |
| --- | --- |
| REST API | `format=compact` |
| Command line | `--format=compact` |
| Python | `to_compact()` of a result; `coverage`, `glossary` and `issues` have a function of their own |
| MCP | nothing, it is the default; `format=json` gives the JSON |

<details>
<summary>What it carries, and which answers have it</summary>

It carries what the JSON of an answer carries (the provider, the licence and the credit line, what wetterdienst did to
the data, the warnings, the stations, every reading with its unit and its quality flags) in a tenth of the characters or
less, for a reader that pays for every one: an assistant that reads the answer in its context, or a script that has no
use for the JSON's keys.

`values` has it (GH-4445), `providers`, `interpolate`, `summarize`, `stations`, `coverage` and `statistics` (GH-4513),
`station_ids`, `kostra`, `history`, `glossary`, `alerts`, `storm_cells` and `issues` (GH-4622); the other tools get it
one at a time.

</details>

<details>
<summary>Every route, command and method</summary>

**REST API**: `GET /api/<route>?...&format=compact` for the routes `values`, `stations`, `interpolate`, `summarize`,
`providers`, `coverage`, `statistics`, `station-ids`, `history`, `kostra`, `glossary`, `alerts`, `storm-cells` and
`issues`; `providers` needs no other parameter.

Answered as `text/vnd.wetterdienst.compact; charset=utf-8`, one body. `values`, `stations`, `interpolate` and
`summarize` are held to `rows`, not streamed; `statistics`, `station-ids`, `history`, `kostra`, `glossary`, `alerts`,
`storm-cells` and `issues` are one body as their JSON is.

**Command line**: `wetterdienst <command> ... --format=compact`, for the commands `values`, `stations`, `interpolate`,
`summarize`, `providers`, `coverage`, `statistics`, `station-ids`, `history`, `kostra`, `glossary`, `alerts`,
`storm-cells` and `issues`.

**Python**:

- `ValuesResult.to_compact(with_metadata=False)`, the same of a stations result, an interpolated and a summarized one,
  or `to_format("compact")`
- `ProvidersAnswer.to_compact()` of `wetterdienst.ui.providers.get_providers()`
- `wetterdienst.io.compact.coverage_text(Request.discover(), network="provider/network")` for `coverage` (it has no
  result)
- `StatisticsResult.to_compact()` of `values().statistics(...)`
- `StationIdSearchResult.to_compact()` of `wetterdienst.core.station_search.find_stations_by_id(...)`
- `HistoryResult.to_compact()` of a history result and `stations.history().to_compact()` for the histories of every
  station
- `DwdKostraResult.to_compact()` (or `to_format("compact")`) of `DwdKostraRequest(...).query()`
- `wetterdienst.ui.core.get_glossary_compact(parameter=..., unit_type=..., limit=...)` for `glossary` (it has no result;
  it begins its own response, so a renamed name is told; `wetterdienst.io.compact.glossary_text(entries, warnings)` is
  the writer, the warnings an argument)
- `DwdWeatherAlertResult.to_compact()` of `DwdWeatherAlertRequest(...).query()`, or `to_format("compact")`
- `DwdStormCellsResult.to_compact()` of `DwdStormCellsRequest(...).query()`, or `to_format("compact")`
- `wetterdienst.ui.core.get_issues_compact(api, request, settings)` for `issues` (it lists runs and has no result; a
  call has the warnings of its own)

**MCP**: the `values`, `stations`, `statistics`, `station_ids`, `kostra`, `history`, `issues`, `glossary`, `alerts`,
`storm_cells`, `interpolate`, `summarize`, `providers` and `coverage` tools, which answer `compact` when a call gives no
`format` (their schemas say so); `format=json` asks for the JSON.

</details>

On the live instance (2026-11-25) 264 hourly rows of one
parameter are 50,258 characters of JSON and 6,623 of compact text (-87 %); 89 days of 14 parameters are 229,554 and
7,836 (-97 %). A tool's answer is cut at
40,000 characters, which hold 1,691 hourly timestamps of one parameter in this format against 206 in the JSON.

## An answer

```text
# wetterdienst-compact/1 values
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, and its units converted where they differ.
# window: 2026-10-22T00:00Z/2026-10-30T23:59:59Z
# time: UTC
# retrieved: 2026-11-25T22:50Z (source updated 2026-11-25T09:05Z)
# producer: wetterdienst 0.199.0, doi 10.5281/zenodo.3960624
# warning missing-value-marker: 25 readings of the source were a marker for a missing value and are null, at 01975 Hamburg-Fuhlsbüttel (25); with drop_nulls they are not in the answer, ...

## stations
station_id,name,latitude,longitude,elevation_m,region,wmo_id
01975,Hamburg-Fuhlsbüttel,53.6332,9.9881,11,Hamburg,10147

## values daily/climate_summary station=01975
# flags: 1 (periods that differ are listed after the table)
timestamp,cloud_cover_total_mean(%),humidity_relative_mean(%),precipitation_amount(mm),precipitation_form(-),pressure_air_site_mean(hPa),pressure_vapor_mean(hPa),snow_depth(cm),sunshine_duration(h),temperature_air_max_2m(°C),temperature_air_mean_2m(°C),temperature_air_min_0_05m(°C),temperature_air_min_2m(°C),wind_gust_max(m/s),wind_speed_mean(m/s)
2026-10-22,60,83,0,6,1009.1,10.2,0,5.667,13.1,10,4.5,6.8,12.5,5.3
2026-10-23,83.75,91.5,3.6,6,1004.71,10.6,0,0,11.8,9,2.6,5.5,12.7,5.1
2026-10-24,95,84.83,11.8,6,1001.43,10.4,0,0,11.5,9.8,7.2,8.3,16.6,7.6
2026-10-25,,,,,,,0,2.833,12.8,10.5,7.1,8.1,,
2026-10-26,,,0.7,4,,,0,2.3,13,9.8,6.3,7.8,,
2026-10-27,,,1.5,4,,,0,0.1,15.5,12.6,9,9.4,,
2026-10-28,,,0,4,,,0,3.2,13.7,10.6,4.6,8.1,7.2,
2026-10-29,80,92.75,0.1,6,1027.47,12.1,0,3.1,14.5,11,5.7,8.1,5.9,2.4
2026-10-30,100,99.46,0,4,1031.06,11.4,0,0,9.9,9,7.7,7.5,4.8,1.8

## flags daily/climate_summary station=01975 (exceptions)
columns,from,to,flags
cloud_cover_total_mean|humidity_relative_mean|pressure_air_site_mean|pressure_vapor_mean|wind_speed_mean,2026-10-25,2026-10-28,"1,raw:-999"
precipitation_amount|precipitation_form,2026-10-25,2026-10-25,"1,raw:-999"
wind_gust_max,2026-10-25,2026-10-27,"1,raw:-999"

# end rows=126
```

The answer says in its first lines whose data it is, under which licence and with which credit line (as the `metadata`
block of the JSON does, and the headers of the other formats); the table says what each reading is, in the unit of its
column, which is the unit's symbol (`°C`); the unit's name (`degree_celsius`, which the JSON's `unit` is and
`unit_targets` takes) is the `unit` column of the `parameters` table of `with_metadata`, with the `unit_symbol` beside
it, and of `glossary`.

A blank line ends a block; the last line says how many readings the answer holds, so that a reader that stopped early
knows it.

## The grammar

An answer is lines of UTF-8 text, each ended by a newline (no other character breaks a line, so the lines of
`str.splitlines` are the lines of the format). A line is one of these:

| Line | Is |
| --- | --- |
| `# wetterdienst-compact/<version> <tool>` | the first line: the format, its version and the tool the answer is of |
| `# <key>: <value>` | a line of the header (right after the first line) or an attribute of the table above it |
| `## <heading>` | the heading of a table, after a blank line |
| the line after the attributes | the columns of the table, separated by commas |
| anything else up to a blank line | a row of the table, its cells separated by commas |
| `# end rows=<n>` | the last line, after a blank line: how many readings the answer has |

<details>
<summary>What the end line counts</summary>

`rows` are the rows of the long form of the answer, one for each non-empty cell and for each null reading the answer
keeps (`drop_nulls=false`, which the wide shape always is), the same for either shape (`metadata.counts.rows` is the
rows of the shape).

</details>

<details>
<summary>The first line</summary>

**The first line** names the version of the format, `1`, and the tool, `values`, `stations`, `interpolate`, `summarize`
or `providers` (the header and the tables of `interpolate` and `summarize` are [below](#interpolate-and-summarize),
those of `stations` [after them](#stations) and those of `providers` [after that](#providers)). A key that is renamed,
or a column, raises the version.

A reader ignores a key of the header and a column of a table it does not know: adding one is no change of the version.

</details>

<details>
<summary>The header</summary>

**The header** has these keys, in this order, each once but the warnings and `next`:

- `provider`: the provider's English name and `(provider/network)`; `license`: the identifier of the licence and the
  URL of its terms, or `not stated by the provider`; `attribution`: the credit line to cite, or `none stated`; `cite`,
  only where the provider states a DOI for a dataset asked for: each as `doi:... (resolution/dataset)`; `source`:
  the provider's URL; `processing`: what wetterdienst did to the data (the same text for every provider);

- `window`: the `start/end` of the window the request read in UTC (`..` for a side it has none), where it has one;

- `time`: `UTC`, the zone of every timestamp of the answer; `timezone`, where a `values` request gave one: the zone
  whose clock its calendar and a bare `timestamp` were read by; `retrieved`: when the answer was made, and where the source
  states the date of its data, `(source updated ...)`; `producer`: this library, its version and its DOI;

- `warnings: none`, or one line `warning <code>: <message>` for each warning of the answer, in the words of the code of
  the JSON; a warning that is about a parameter or stations the message does not name has them added in brackets.

  A cut to the size budget of a tool (`answer-truncated`) and a forecast that starts at now (`forecast-from-now`) are
  such warnings;

- `next`, after the warnings: the arguments that ask for what a warning left out, as `timestamp=...; stations=...`
  ([Ask for the rest](restapi/partial-answers.md#ask-for-the-rest)); one line for each warning that has them;

- with `filter`, `sort`, `first`, `by` or `max_rows`: `search` (the options as read) and `search_totals` (what was
  searched, the rows that matched and those returned) and, where the series are not all listed, `series_not_listed`;

- with `with_metadata`: `settings` and `unit_targets`, the settings the values were read with.

A text that holds a line break, a backslash, a character that is not printable, an edge space or a quote at its start
is written as a JSON string, so that no text of the provider or of a warning can make a line of its own: a name with
`\n# warnings: none` in it is one value of one line.

</details>

<details>
<summary>The tables, and the legend of the flags</summary>

**Tables.** A table's heading says what it is:

| Heading | Table |
| --- | --- |
| `stations` | the stations of the answer, one row each: `station_id`, `name`, `latitude`, `longitude`, `elevation_m`, `region`, and `wmo_id`, `wigos_id`, `icao_id` where a station has one |
| `values <resolution>/<dataset> station=<id>` | the readings of one station and dataset: `timestamp` and a column for each parameter, written `<parameter>(<unit>)`: the parameter is the text before the first `(`, and a unit that is not known is `(?)` |
| `values <resolution>/<dataset> parameter=<name>` | a sorted answer of several stations: the readings of one parameter in the order of the answer, `station_id`, `timestamp` and the parameter (`parameter=` only where the answer has several) |
| `flags <resolution>/<dataset> station=<id> (exceptions)` | the periods in which the readings of that table have other flags than its default (with a `station_id` column in the table of a sorted answer of several stations) |
| `search series` | with a row option: for each station and parameter, from when to when it was searched and how many values matched |
| `parameters`, `quality_flags legend`, `quality_flags codes`, `source quality flags` | with `with_metadata`: what each parameter is (the long descriptions are left out: see `coverage` and `glossary`) and what the flags of the answer mean (below) |

**The legend covers the flags in the answer, and no others** (the JSON's `metadata.quality.legend` keeps those of the
whole network). `quality_flags legend` has a row (`kind`, `written`, `meaning`) for each kind of token that some reading
of the answer has.

The meaning is the network's whole meaning (what DWD's levels say of the datasets they apply to is kept), but for
`suspect`, `rejected`, `raw` and `zone`, which have a shorter text of their own; there is no `documentation` column.

`quality_flags codes` has a row for each code that occurs of a flag the source documents as a closed set, such as DWD's
QN levels or a `zone`: with QN 10 in every reading, it is the one row for 10.

`source quality flags` is there where the source's own flag occurs, for the datasets of the answer: a row (`dataset`,
`name_original`, `description`, `levels`) for each quality column of the parameters read, `levels` being the codes of
that column's dataset (`"1,2,3"`, a cell with commas is a JSON string; empty where the source lists none).

The legend has the `source_flag_note` as an attribute where the library carries no flag of the source. An answer none of
whose readings has a flag has none of these tables: the `parameters` and the settings are still there.

A word of a heading that has a space, a quote or anything a line cannot hold is a JSON string.

</details>

<details>
<summary>Cells</summary>

**Cells.** A cell is bare, or a JSON string (UTF-8, `\"` and `\\`, `\n`, `\uXXXX`) where it is empty text, holds a
comma, a quote, a backslash or a character that is not printable, has an edge space or starts with `#`.

**An empty cell is no value**: the reading is not there (the source has none or the request left it out). Numbers are
written as short as they read back, `5` for `5.0`; the unit of the column is not repeated. A timestamp is in UTC,
`2026-11-10T04:00Z`, with seconds only where there are some.

A table of a daily or coarser resolution whose timestamps are all midnight has dates (`2026-10-22`), so that a daily
series is a date a row; an hourly or finer table keeps its times, even where all its rows are at 00:00, which a date
would read as a daily value.

</details>

<details>
<summary>The readings, their flags and their order</summary>

**The readings of `values`.** A row is a timestamp, in time order; a column is a parameter. Several stations are
several tables, several datasets of a station too. The `quality_flags` of a reading (see
[the legend](restapi.md#response-metadata)) are written as the default of each column and the periods that differ:

- `# flags: <flags> (all rows)` says every reading of the table has these flags; where some differ, it says `(periods
  that differ are listed after the table)` and the table of flags lists them: the `columns` (`all`, or names joined by
  `|`), the `from` and `to` timestamps (as the table writes them) and the `flags`.

  The readings of a column between the two are those it has; a reading with the default flags ends a period, a missing
  reading does not.

- `# flags_by_column: a=1, b=3 (all rows)` where the columns have different defaults (a name or flags with a space, a
  comma, `=` or a quote is a JSON string there); no attribute means the default is no flags (null).

- a null reading that the source marked missing keeps its flags: `1,raw:-999` is the text the source wrote.

An answer the request sorted (`sort`) is in the order of its rows, over all its stations, which a table for each station
cannot keep: the ranking is the answer.

It has a table for each parameter (`parameter=<name>` in the heading where there are several), whose rows are in the
order of the answer (newest first for `sort=-timestamp`), with a `station_id` column first where it has several
stations, and each period of the table of flags is one reading (with its `station_id`).

A sorted answer of one station has the table of that station, `station=<id>` in its heading.

`shape` does not apply: a table has a column for each parameter in either shape. `with_stations` does not either: the stations
are always in the answer.

</details>

## In a tool

A tool's answer is the text twice, as the other text formats are (as the content block and as the structured content a
client may hand the model alone), without the sentence in front that a `csv` has: the header carries the licence, the
processing note and the warnings.

<details>
<summary>How a long answer is cut</summary>

The size that is held to the 40,000 characters is that of the structured content, `{"result": <text>}`, in JSON.

An answer over it is cut after whole timestamps (every table to the same one) and says so in the `answer-truncated`
warning with the `timestamp` window to ask for the rest; where one timestamp alone is more than the budget, it is cut
after whole stations, never through the readings of one.

The note does not offer `format=csv` with `shape=wide`, which is larger than this. See [the size of an
answer](mcp.md#the-size-of-an-answer).

</details>

## Interpolate and summarize

`interpolate` and `summarize` answer an estimate at a point: a series of timestamps, as `values` does, made from the
stations around it.

Tables: `stations`, `values ... point=<id>` and `basis ... (exceptions)`.

<details>
<summary>How they differ from values, and their size</summary>

`interpolate` and `summarize` share one builder and the grammar of `values`: the same header, the same tables of
readings (a row a timestamp, a column a parameter, its unit in the column line), the same `stations` table, and, in
place of the quality flags of a reading, what it was made from.

The point is the series, so its tables say `point=<id>` where those of `values` say `station=<id>` (the id is the one
the JSON has as the `station_id` of the readings: the point's, a hash of its name).

The answers are values-shaped and about as long as those of `values`: an `interpolate` of one week of hourly data was
45,732 characters of JSON.

| Call | JSON | compact | | tool JSON | tool compact | |
| --- | --- | --- | --- | --- | --- | --- |
| `interpolate`, 1 parameter, one week of hourly data (168 rows, 4 stations) | 45,732 | 5,563 | -88 % | 42,459 | 5,781 | -86 % |
| `interpolate`, 5 parameters, one month of daily data (155 rows) | 42,883 | 4,745 | -89 % | 39,853 | 4,881 | -88 % |
| `summarize`, 2 parameters, one month of daily data (62 rows) | 15,880 | 2,799 | -82 % | 14,806 | 2,919 | -80 % |

(characters; the JSON is what the route answers, without `with_stations`, and the compact text always holds the
stations: with them the JSON is 47,426, 51,287 and 19,259, so -88 %, -91 % and -85 %. "Tool" is the structured content
`{"result": ...}` a client receives, which for the JSON is as long as the REST body less its indentation. Measured
offline on answers of the shape the core hands out, five stand-in stations around Dresden, with the stations an estimate
was made from changing on 4 % of the readings of the hourly series, 15 % of the interpolated and 20 % of the summarized
daily ones; a live answer with more gaps has more periods and is longer.) The budget of a tool is 40,000 characters,
which hold 156 hourly timestamps of one parameter in the JSON of `interpolate` and 1,426 in the compact text: the week
above is cut in the JSON and whole in the text.

</details>

<details>
<summary>An example, and its header</summary>

```text
# wetterdienst-compact/1 summarize
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, ...
# window: 2026-10-01T00:00Z/2026-10-31T23:59:59Z
# time: UTC
# retrieved: 2026-12-03T09:44Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# point: latitude=51.1 longitude=13.8
# basis_format: <distance in km>@<id of the station the reading was taken from>
# warnings: none

## stations
station_id,name,latitude,longitude,elevation_m,region,distance_km
01048,Dresden-Klotzsche,51.1278,13.7543,227,Sachsen,3.1
01050,Dresden-Hosterwitz,51.0124,13.834,114,Sachsen,14.6
00880,Cottbus,51.777,14.317,69,Brandenburg,33.4

## values daily/climate_summary point=edf27153
# basis: 3.1@01048 (periods that differ are listed after the table)
timestamp,temperature_air_mean_2m(°C)
2026-10-01,8.4
2026-10-02,8.3
...
2026-10-31,10.3

## basis daily/climate_summary point=edf27153 (exceptions)
columns,from,to,basis
all,2026-10-21,2026-10-21,33.4@00880
all,2026-10-24,2026-10-24,14.6@01050
...

## values daily/precipitation_more point=edf27153
# basis: 3.1@01048 (periods that differ are listed after the table)
timestamp,precipitation_amount(mm)
2026-10-01,0
...

# end rows=62
```

(cut at the dots.) The header is that of [`values`](#the-grammar), with two lines that are the estimate's: `point`, and
`basis_format`, which says once what a `basis` cell holds.

**`point`** is `latitude=` and `longitude=` of the point asked for and, where an elevation was asked about (or the point
was named by a station, which has one), `elevation_m=`; a line `elevation_corrected: <resolution>/<dataset>/<parameter>
...` follows only where parameters were brought from each station's height to the point's (air temperature, dew point
and pressure at station height, and only with an elevation); without it nothing was corrected, and without `elevation_m`
the readings are those of the stations as they came.

With `with_metadata` the header has `settings` and `unit_targets` as for `values`, which carry the distances the
estimate was made with (`estimate_radius*`), and the table `parameters`; there is no legend of quality flags, for an
estimate has none.

</details>

<details>
<summary>The tables, and what each reading was made from</summary>

**The tables** are those of `values`, with these differences:

| Heading | Table |
| --- | --- |
| `stations` | the stations the estimate was made from, once each (the JSON lists one for each dataset it was made for): the columns of `values`, then `distance_km`, how far the station stands from the point, and `elevation_difference_m`, how much higher (+) or lower (-) than the point it stands, only where some station has one (an elevation was asked about) |
| `values <resolution>/<dataset> point=<id>` | the readings of the point in one dataset: `timestamp` and a column for each parameter, written `<parameter>(<unit>)`, as for `values` |
| `basis <resolution>/<dataset> point=<id> (exceptions)` | the periods in which the readings of that table were made from other stations than its default: `columns` (`all`, or names joined by `\|`), `from`, `to` and `basis` |

**What each reading was made from** is its `basis`, written `<distance>@<stations>`, in the form of the flags of
`values`: a table has `# basis: <default> (all rows)` where every reading has the same, `# basis_by_column: a=...,
b=...` where its columns have different defaults, and `(periods that differ are listed after the table)` where some
readings differ, which the table of exceptions lists with the same rules as the periods of flags (a reading with the
default ends a period, a missing reading does not).

For `interpolate` the distance is the mean one, in km, of the stations the reading was calculated from, and the stations
are their ids joined by `+`, in the order the core held them, `11.91@01048+04411`; for `summarize` they are the distance
of the one station the reading was taken from and its id, `5.83@01048`, which changes from day to day where the nearest
station with a reading does.

A station id that holds a `+`, an `@`, a space or anything else that is not a letter, a digit or `_.:-` is a JSON string
inside the cell (`"a+b"+04411`), so that no id can be read as two or as a separator.

A reading that has neither (no station could make it) has no basis; its cell of the table of values is empty.

The distance of each station from the point is in `stations`, so a reader that wants the weight of a station, or the
stations a reading was made from together with their positions, joins the two; the JSON has no weights either.

</details>

<details>
<summary>What is not carried, and how it is cut</summary>

**Not carried the way the JSON has it:** as for `values`, `periods`, `stations` (the filter and the ids) and the `crs`
of the request block, `counts.stations` (`# end rows=` is `counts.rows`), `retrieved_at` to the minute and the
producer's `repository` and `documentation`; of a station its `start_timestamp` and `end_timestamp`, and which datasets
it is listed for (a station is listed once); the legend of the quality flags of the network, which an estimate has no
flag to explain.

The text has what the JSON lacks: the latitude and longitude of the point. Everything else is in the text, which
`tests/test_compact_estimates.py` shows by reading it back with a reader that shares no code with the writer.

A tool's answer is cut after whole timestamps as `values` is (every table to the same one, the `answer-truncated` warning
in the header with the `timestamp` window to ask for the rest), and the stations listed are those of the rows that are
left. The note does not offer `format=csv`, which is larger than the text.

</details>

## Stations

`stations` answers a list: the stations a request selected, a row each, the fields of the JSON's `stations` and nothing
else.

One table, `stations`, under the header of `values`.

```text
# wetterdienst-compact/1 stations
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, ...
# time: UTC
# retrieved: 2026-12-03T13:37Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# selection: by_rank matched=1284
# parameters: daily/climate_summary: wind_gust_max, wind_speed_mean, precipitation_amount, precipitation_form, ...
# warnings: none

## stations
# region: Berlin
# resolution: daily
# dataset: climate_summary
station_id,name,latitude,longitude,elevation_m,start_timestamp,end_timestamp,wmo_id,wigos_id,distance_km
00399,Berlin-Alexanderplatz,52.5198,13.4057,36,1975-01-01,2015-06-30,10389,0-276-6-399,0.3863
00408,Berlin-Invalidenstraße,52.5333,13.3833,35,1948-12-01,1951-11-30,,,1.861
00422,Berlin-Mitte,52.5333,13.3833,35,1956-01-01,1964-12-31,,,1.861

# end rows=3
```

<details>
<summary>The header and the table</summary>

The header is that of [`values`](#the-grammar) (the provider, the licence and the credit line, `processing`, `window`
where the request has a `timestamp`, the clock, the producer, the warnings), with one line of the stations':
**`selection`**, `<filter> matched=<n>`, which is the `request.stations.filter` of the JSON's `metadata` block (`all`,
`by_station_id`, `by_name`, `by_region`, `by_wmo_id`, `by_wigos_id`, `by_icao_id`, `by_rank`, `by_distance`, `by_bbox`,
`by_sql`) and its `counts.stations_matched`: how many stations the selection found, which is more than the table lists
where a `rank` or the budget of a tool cut the list (the `answer-truncated` warning says so too).

It comes before the warnings, as the `point` of an estimate does.

**`parameters`**, one line for each run of a dataset in the JSON's `request.parameters`: `<resolution>/<dataset>:
<name>, <name>, ...`, the names the request resolved, whole (the whole `hourly/small` dataset, if that was asked for),
in the order of the JSON, so that a name to give `values` is the line's `<resolution>/<dataset>/` and one of its names
(`hourly/small/temperature_air_2m`).

A dataset that comes back later in the list is a line again, so the order is kept; a name that holds a comma, a quote,
an edge space or anything a line cannot hold is a JSON string, as a cell is, and a line that could be misread is a JSON
string as a whole.

With `with_metadata` the table `parameters` follows the stations, as for `values`.

**The table** has a row for each row of the JSON's `stations`, in its order: a station listed for two datasets has two
rows, which share its id, name and position.

Its columns are the JSON's keys, in this order, the ones a station of every network has first: `station_id`, `name`,
`latitude`, `longitude`, `elevation_m` (the JSON's `elevation`), `region`, `start_timestamp`, `end_timestamp`, `wmo_id`,
`wigos_id`, `icao_id`, `resolution`, `dataset`; then the columns of the provider's own (`river`, `climate_id`, ...,
as the provider's JSON rows have them), and `distance_km` (the JSON's `distance`) for a search by place, the distance
from the point in km, nearest first.

**What repeats is said once, and the JSON can still be read back from the text.** The rules, which `tests/compact_reader.py`
(a reader that shares no code with the writer) applies to the stubs of the station lists of 39 networks and to random
answers with hostile text:

1. A key that is **empty in every row is not a column**: a reader reads it as null in every row. `wigos_id` and
   `icao_id` are there only where some station of the answer has one; the pollen regions of DWD, which have no position,
   have no `latitude` or `longitude` column.

   A key that is empty in some rows only is a column with empty cells, and **an empty cell is null**.

2. A key that has **one value in every row of a table of two or more rows** is a line `# <column>: <value>` between the
   heading and the column line, and is that column's value in every row (a value every listed station has, **not a
   filter** on the stations: `# region: Berlin` says each station of the table is in Berlin, whatever selected them):
   `resolution` and `dataset` (the one dataset the list is of), often `region` of a search by region or `end_timestamp`
   of the stations that still report.

   Not for a table of one row, whose columns all stand in the row, and **never for `station_id`, `name`, `latitude` or
   `longitude`**, which say which station a row is: the two rows of a station of two datasets keep them. A column and an
   attribute of one name do not both occur.

3. A start and an end are a **date where the time is midnight UTC** (`1936-01-01` is `1936-01-01T00:00:00+00:00`) and the
   time to the minute otherwise, `1994-02-01T08:00Z`, with seconds and a fraction only where there are some. They are an
   instant, as in the table of `values`.

4. A number is as short as it reads back (`11` for `11.0`); a NaN or an infinity, which the JSON writes `null`, is
   empty. Of the columns of a station every one but the four numbers (`latitude`, `longitude`, `elevation_m`,
   `distance_km`) is text whatever it looks like, so `00011` and `10147` are bare.

   Of the provider's own columns **a text that reads as a number or a bool is a JSON string** (`climate_id` `"1012710"`,
   where `101AE00` is bare), so that a cell that is a number is a number and one that is text is text.

5. Text is bare or a JSON string as everywhere in the format: a name with a comma, a quote, a line break or the text of a
   structural line is one value of one cell. The names, regions and ids of the stations are provider text and are written
   so, in a row and in an attribute.

An answer with no station has the header (with `selection: <filter> matched=0`), no table and `# end rows=0`. The last
line counts the rows of the table, which is `metadata.counts.rows` of the JSON.

</details>

<details>
<summary>Size, compared with JSON</summary>

The `stations` answer is one table under the header of `values`. The JSON of a list of stations spends most of its characters on the names
of its keys, which every station repeats, on the dataset that every station is listed for and on the many ids and dates
that are null; the text says each of these once.

| Call (DWD observation, `daily/kl` unless said) | JSON | compact | | tool JSON | tool compact | |
| --- | --- | --- | --- | --- | --- | --- |
| a name, `rank=1` (1 station) | 2,368 | 1,122 | -53 % | 2,249 | 1,153 | -49 % |
| `rank=3` around a point (3) | 3,154 | 1,322 | -58 % | 2,975 | 1,358 | -54 % |
| `distance=50`, `timestamp` of a day (10) | 5,897 | 1,925 | -67 % | 5,516 | 1,969 | -64 % |
| `distance=50`, no window (33, the closed ones too) | 14,592 | 3,886 | -73 % | 13,518 | 3,951 | -71 % |
| `all=true`, a day's window (558 stations: 440 in a tool) | 203,841 | 49,904 | -76 % | 39,745 | 39,947 | cut |
| `all=true` (1,284 stations: 474 in a tool) | 460,834 | 106,413 | -77 % | 39,918 | 39,974 | cut |
| MOSMIX `hourly/small`, a name, `rank=1` (1) | 3,500 | 2,007 | -43 % | 3,361 | 2,038 | -39 % |
| MOSMIX `hourly/small`, `rank=3` (3) | 4,126 | 2,142 | -48 % | 3,927 | 2,177 | -45 % |

(characters, measured on the live DWD station lists on 2026-12-03 with 0.203.0; the JSON is what the route answers, one
line. "Tool" is the structured content `{"result": ...}` a client receives, which for the JSON is as long as the REST
body less its indentation, and for the text the body with each line break an escape. The `parameters` lines are in these
numbers: 334 characters for `daily/kl` (`daily/climate_summary`, 14 names; the answer of `daily/climate_summary` is the
same) and 1,301 for the whole MOSMIX `hourly/small` dataset (40 names), which is why a one-station MOSMIX answer is the
smaller saving: the JSON had those names too. An answer over the 40,000 characters of a tool is cut after whole
stations: the budget holds 115 stations of the list in the JSON and 474 in the text, four times as many.)

</details>

<details>
<summary>What is not carried, and how it is cut</summary>

**Not carried the way the JSON has it:** `request.periods`, `request.stations.count` and `request.stations.ids` (the ids
are the distinct `station_id` of the table) and `counts.stations` (their number), the `crs` (always WGS 84, `EPSG:4326`:
`latitude` and `longitude` in degrees, `elevation_m` in metres above mean sea level), `retrieved_at` to the minute and
the producer's `repository` and `documentation`; with `with_metadata` the legend of the quality flags, which a list of
stations has no reading to explain (the `parameters` are a table).

Everything else is in the text: every field of every row, and the metadata of the header.

A tool's answer is cut after whole stations, as the JSON's is: the first stations of the list, or the nearest of a
`rank` or a `distance`, with all their rows, so that the table is whole and its end line counts the rows kept.

`selection` still says how many stations matched and the `answer-truncated` note, a line of the header, how many were
kept and what narrows them. The note offers no `format=csv`, which is no smaller than the text.

An answer is whole only if it would also fit with the note of a cut of it, so a larger `rank` never keeps fewer stations
([the size of an answer](mcp.md#the-size-of-an-answer)).

</details>

## Providers

`providers` answers what each provider is and what its networks are, in tables a reader can look a row up in.

Tables: `providers`, `licenses`, `networks` and, where one differs, `credentials`.

<details>
<summary>An example</summary>

```text
# wetterdienst-compact/1 providers
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# retrieved: 2026-12-02T21:15Z
# api_version: 1
# schema_version: 1
# counts: providers=22 networks=36 parameters=656
# warnings: none

## providers
provider,name_short,name_english,name_local,country,country_code,license,attribution
chmi,CHMI,Czech Hydrometeorological Institute,Český hydrometeorologický ústav,Czechia,CZ,CC-BY-4.0,Český hydrometeorologický ústav (ČHMÚ)
dmi,DMI,Danish Meteorological Institute,Danmarks Meteorologiske Institut,Denmark,DK,CC-BY-4.0#2,© DMI (Danish Meteorological Institute)
...

## licenses
# key: the SPDX id; #N tells two licences of one id apart; the name where there is none
license,name,url
CC-BY-4.0,Creative Commons Attribution 4.0 International,https://creativecommons.org/licenses/by/4.0/
CC-BY-4.0#2,Creative Commons Attribution 4.0 International,https://www.dmi.dk/friedata/dokumentation/terms-of-use
etalab-2.0,Etalab Open License 2.0,https://www.data.gouv.fr/pages/legal/licences/etalab-2-0
...

## networks
provider,network,kind,scope,continents,country_codes,bbox,date_required,parameters,url,copyright
chmi,observation,observation,national,europe,,12 48.5 18.9 51.1,true,26,https://opendata.chmi.cz/,© Czech Hydrometeorological Institute (CHMI)
dmi,observation,observation,national,europe|north_america,,-75 54 16 84,true,127,https://www.dmi.dk/friedata/,"© DMI (Danish Meteorological Institute), CC BY 4.0"
...

## credentials
# default: auth=false configured=true, for a network not listed here
provider,network,auth,configured
metoffice,observation,true,false
knmi,observation,true,false
aemet,observation,true,false

# end rows=36
```

(cut at the dots: a real answer has every provider and network). The answer has no `processing` and no `license` line
of its own: the answer is about the library, so each provider's terms are in the tables, as in the JSON.

</details>

<details>
<summary>The header and the tables</summary>

**The header** has `producer` (the library, its version and its DOI), `retrieved` (when the answer was made, to the
minute, in UTC), `api_version` and `schema_version`, `counts` (the `metadata.counts` of the JSON: `providers`,
`networks` and the different `parameters` the networks declare), `credentials: none needed (auth=false, configured=true
for every network)` where no network needs credentials (a table `credentials` says it otherwise, below) and the
warnings, one `warning <code>: <message>` line each or `warnings: none`, as for `values` (a network that cannot be
imported on this server is left out and told so).

**The tables** carry every field of the JSON:

- `providers`: a row for each provider, in the order of the JSON (by English name): `provider`, `name_short`,
  `name_english`, `name_local`, `country`, `country_code`, `license` (the key of a row of `licenses`, empty where the
  provider states none) and `attribution` (empty where it states none). `country` is the operator's, not the extent of
  its data

- `licenses`: each licence once: `license` (its key), `name` and `url`; the table's `key` attribute says what a key is,
  and is there only where a key is a `#N` or a name.

  The key is the SPDX identifier, or the name where there is none; a second licence of the same identifier (DMI's own
  page under CC-BY-4.0) is `CC-BY-4.0#2`.

  A column `spdx_id` is there only where the key does not say it (a name that is the identifier, or one that ends in `#`
  and a number): the identifier is the key without its `#2`, none where the key is the name

- `networks`: a row for each network, in the order of its provider: `provider`, `network`, `kind`, `scope`, `continents`
  and `country_codes` (words joined by `|`; the column is there only where a network has any, which a national one does
  not), `bbox` (`west south east north`, a whole degree without its `.0`), `date_required`, `parameters` (how many the
  network has), `url` (the source) and `copyright` (the rights holder's notice, not the credit line to cite)

- `credentials`: the networks that differ from the default, `auth` false and `configured` true: `provider`, `network`,
  `auth` (whether it needs credentials) and `configured` (whether this server has them; whether the provider accepts
  them is `auth`'s answer, for one network).

  Only where some network differs: where none does (an answer of one provider, often), the header says `credentials:
  none needed (auth=false, configured=true for every network)` instead, and an answer with networks has the one or the
  other

The last line counts the networks. A provider with no network is a row of `providers` and has no row of `networks`; an
answer with no provider has the header and no table.

</details>

<details>
<summary>Size, compared with JSON</summary>

The JSON of every provider is 20,716 characters (22 providers, 36 networks); the compact text is 12,085 (-42 %), and a
tool's structured content `{"result": <text>}` 12,266 against 20,727. Nearly every run of an assistant calls `providers` first,
so its answer stays in the context for every later step.

| Call | JSON | compact | | tool JSON | tool compact | |
| --- | --- | --- | --- | --- | --- | --- |
| every provider (22 providers, 36 networks) | 20,716 | 12,085 | -42 % | 20,727 | 12,266 | -41 % |
| `provider=dwd` (13 networks) | 5,052 | 3,128 | -38 % | 5,063 | 3,201 | -37 % |
| `provider=meteofrance` (2) | 1,409 | 1,115 | -21 % | 1,420 | 1,155 | -19 % |
| `provider=chmi` (1) | 1,070 | 924 | -14 % | 1,081 | 959 | -11 % |
| `provider=knmi` (1, needs a key) | 1,042 | 965 | -7 % | 1,053 | 1,004 | -5 % |

(characters, measured on the registry of 0.203.0; the route takes no other filter, such as a place or an extent: which
networks reach a place is read from the `extent` columns).

What the text is made of is the text of the providers: 253 different strings (names, credit lines, copyright notices,
URLs, licence names) are 6,700 characters of it, and they are not repeated.

The table of licences is what repeats most, and says each once; the rest stays a row of its own so that a model that
reads one row at a time answers "which networks reach Brazil" without joining two tables.

</details>

<details>
<summary>What is not carried, and why it is not cut</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds) and the producer's
`repository` and `documentation` are not written, which are the same URLs for every answer of the library and `values` leaves
out too. Everything else is in the text, which `tests/test_compact_providers.py` shows by reading it back with a reader
that shares no code with the writer.

A tool's answer is not cut: it is a third of the 40,000 characters of [the budget](mcp.md#the-size-of-an-answer), and a
test holds it there, so that a registry that grows past it makes the cut a decision (after whole rows of `networks`, as the
rows of `values` are).

</details>

## Coverage

`coverage` lists the resolutions, datasets and parameters of one network, which is where every name a call of `values`
or `statistics` is written from comes from.

Tables: one `dataset <resolution>/<dataset>` for each dataset, a row for each parameter.

<details>
<summary>An example, and how to write a parameter</summary>

```text
# wetterdienst-compact/1 coverage
# network: dwd/observation
# counts: resolutions=1 datasets=1 parameters=14
# names: write a parameter as <resolution>/<dataset>/<name> (table heading, name column)
# extent: scope=national continents=europe bbox=5.8,47.2,15.1,55.1
# warnings: none

## dataset daily/climate_summary
# about: Daily station observations (temperature, pressure, precipitation, sunshine duration, etc.) for Germany.
name,name_original,unit_type,unit,unit_source,aggregation,timestamp_position,description
wind_gust_max,fx,speed,meter_per_second,,max,,Daily maximum of windgust.
precipitation_amount,rsk,precipitation,millimeter,,sum,start,Daily precipitation height.
snow_depth,shk_tag,length_short,centimeter,,,instant,Daily snow depth.
cloud_cover_total_mean,nm,fraction,percent,one_eighth,mean,,"Daily mean of cloud cover: the arithmetic mean of ..."
temperature_air_mean_2m,tmk,temperature,degree_celsius,,mean,,"Daily mean of temperature: ..."
...

# end rows=14
```

(cut at the dots). **A name is written as the heading and the name column give it**: `daily/climate_summary` is the
heading (`dataset <resolution>/<dataset>`, either word a JSON string where it holds a space, a slash or a colon), and
the `name` of a row follows it, so `daily/climate_summary/temperature_air_mean_2m` is what `parameters` takes.

The header says so (`names`), because a model that is not told writes the name of a column it has seen (`tmk`, which is
`name_original` and is accepted too) or leaves out the resolution, and the lesson of `stations` was that a form that
keeps the data but not what a call is made from makes the next call a guess.

</details>

<details>
<summary>The header and the tables</summary>

**The header** has `network` (`<provider>/<network>`, which the JSON does not say), `counts` (resolutions, datasets and
parameters of what the text holds), `names`, the `extent` where every dataset has the same one (a national network:
`scope=<scope> continents=<a|b> [country_codes=<DE|AT>] bbox=<west,south,east,north>`; a dataset that is narrower than
its network, as in `dwd/dmo` and `dwd/mosmix`, has its own `extent` attribute instead and the header none), the warnings
(`warnings: none`, or the `answer-truncated` warning of a cut) and a line `resolution: <resolution>: <text>` for a
resolution whose JSON `description` is not null.

**The tables** carry every field of the JSON, one `dataset <resolution>/<dataset>` table for each dataset: its
`description` is the attribute `about` (a parameter's `description` is a column), its `extent` an attribute where the
header has none, and its parameters are the rows, with the columns `name`, `name_original`, `unit_type`, `unit`,
`unit_source` (the unit the provider publishes it in, there only where it differs from `unit`: an empty cell is the
same), `aggregation`, `timestamp_position`, `lead_times` (`short|long`, only of `dwd/dmo`) and `description`.

As in `stations`, a column that is empty in every row is left out (`timestamp_position` of `noaa/ghcn` is null for each
parameter), and a value every row of a table of two or more has, but for `name` and `name_original`, is an attribute `#
column: value` under the heading, which is the column's value in every row.

A null is an empty cell; the end line counts the parameters. `tests/test_compact_coverage.py` reads the text of every
network back with a reader that shares no code with the writer and gets the JSON field by field.

</details>

<details>
<summary>Size, compared with JSON</summary>

The JSON of `coverage` is a `metadata` block and `resolutions`, which is nested (resolution, dataset, parameter, each with keys) and
most of it is the long description of each parameter; the compact text is one table for each dataset, a row for each
parameter, in the order of the network.

| Call | JSON | compact | | tool JSON | tool compact |
| --- | --- | --- | --- | --- | --- |
| `dwd/observation` (62 datasets, 246 parameters) | 89,184 | 59,313 | -33 % | 39,934 (48 datasets, no description) | 29,258 (all 62, no description) |
| `dwd/observation`, `resolutions=daily` (7, 44) | 12,832 | 7,812 | -39 % | 12,832 | 7,812 |
| `dwd/mosmix` (3, 174) | 49,559 | 31,272 | -37 % | 34,452 (no description) | 31,272 (every description) |
| `noaa/ghcn` (2, 232) | 58,551 | 33,604 | -43 % | 4,926 (1 dataset, 22 parameters) | 33,604 (every description) |
| `lhmt/observation` (1, 9) | 2,225 | 1,542 | -31 % | 2,225 | 1,542 |

(characters, measured on the registry of 0.203.0: the JSON as a tool's structured content has it, the text as
`{"result": <text>}`; the two tool columns are what a tool answers, [cut to the budget](mcp.md#the-size-of-an-answer).
The text is smaller, so less of it has to be cut: `noaa/ghcn` is whole with every description in a tool's answer where
its JSON is cut to one dataset. The JSON columns are of 0.203.0, before the `metadata` block of GH-4890, which adds
about 490 characters to each and moves no cut by more than a dataset.) The text of a network of a few parameters is a
little larger than its JSON would be without the keys: its header is a third of it.

</details>

<details>
<summary>How it is cut</summary>

A tool's answer is cut to [the budget](mcp.md#the-size-of-an-answer) as the JSON is, measured on the text: where the
whole text is over it, the `description` of every parameter is left out and the note says to ask for `datasets=<name>`
and `resolutions=<resolution>` for the detail of one dataset; where that is over it too, whole datasets in the order of
the network, with those left out named; where the first dataset alone is over it, the first of its parameters that fit.

The note is the warning `answer-truncated` of the header (the JSON has it in the `warnings` of its `metadata` block),
and counts toward the size.

</details>

## Statistics

`statistics` counts, averages, adds up or takes the extremes of each station's values per year, month, day or hour.

Tables: `groups ...` for each parameter, `series` and `over_groups`, and with `trend` `trends`. With a `reference` the groups have
`normal(unit)`, `anomaly(unit)`, `percent_of_normal(%)` (of a `sum`) and `reference_years`, and `# search:` names the
`reference` (and `normals=true`).

<details>
<summary>What it turns inside out</summary>

The JSON of `statistics` is one object for each series (a station and a parameter) with its report, the statistics over its groups
(`over_groups`) and the groups, each group an object with the same keys. The compact text turns that inside out: the
groups of a parameter are one table with the station in a column, and what is said once for a series is a table of its
own.

</details>

<details>
<summary>An example</summary>

```text
# wetterdienst-compact/1 statistics
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: ... `searched` and `expected` say how many readings (with `window`, windows) each group rests on.
# window: 2018-01-01T00:00Z/2020-12-31T23:59:59Z
# time: UTC
# retrieved: 2026-12-04T03:31Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# selection: all count=3
# parameters: daily/climate_summary: temperature_air_min_2m
# search: aggregate=max,mean by=year per=station sort=-max first=2 year_start=1 max_missing=30
# search_totals: stations_read=3 stations_with_values=3 series=3 searched=3036 expected=3288 gaps=252 groups=9 groups_not_listed=0 groups_incomplete=0 groups_matched=9 groups_returned=6
# warning ties-not-shown: 3 more groups tie with the last one shown ...
# warning gaps-allowed: 6 groups lack up to 28 values (168 in all) and are ranked because `max_missing` is 30: ...

## groups daily/climate_summary/temperature_air_min_2m
# expected: 365
# complete: true
station_id,year,max(°C),max_at,mean(°C),searched
00001,2018,20,2018-04-09,4.976261,337
00001,2019,20,2019-02-08,5.02819,337
00002,2018,20,2018-02-10,5.133531,337
...

## series
# parameter: daily/climate_summary/temperature_air_min_2m
# unit: degree_celsius
# unit_symbol: °C
station_id,name,first,last,searched,expected,gaps
00001,Alpha,2018-01-01,2020-12-31,1012,1096,84
...

## over_groups
# parameter: daily/climate_summary/temperature_air_min_2m
station_id,aggregate,groups,usable,min,max,mean
00001,max,3,3,20,20,20
00001,mean,3,3,4.920118,5.02819,4.974856
...

# end rows=6
```

(cut at the dots; `aggregate=max,mean&by=year&sort=-max&first=2&max_missing=30` of three stations of the stub, `all` of them.)

</details>

<details>
<summary>The header</summary>

**The header** is that of `values` (the provider, the licence and the credit line, what wetterdienst did, the window,
the warnings) with four lines of the answer's own, before the warnings: `selection` (how the stations were chosen,
`all`, `by_station_id`, `by_name`, ..., and how many: `count`), `parameters` (what the request resolved, whole, as in
`stations`: `<resolution>/<dataset>: <name>, ...`, so that a name copied into the next call is the one the answer used),
`search` (the options as read, those that are not null: `aggregate`, `by`, `per`, `year_start`, `max_missing`, and
`filter`, `having`, `sort`, `first`, `max_rows`, `max_missing_run`, `window`, `timezone` where given; of `plausibility` only
the checks that ran otherwise than by default, `range:soft`, with `value_limits` as JSON on a `search_value_limits` line after it;
`metadata.search.options` of the JSON)
and `search_totals` (what the whole answer searched and made, summed over all its series, those it does not list
included: `metadata.search.totals`; `groups_returned` is the rows of the tables, fewer than `groups` where `first`,
`having`, `max_rows` or the budget of a tool left some out).

With `trend` a table `trends` follows: `station_id`, `parameter`, `aggregate`, `month` (with `month` in `by`), `unit`,
`unit_symbol`, `slope_per_decade`, `ci95_low` and `ci95_high` (the two ends of `ci95` of the JSON), `p_value`, `n`,
`first_year`, `last_year`, `missing_years` and `lag1`.

A `search_window` line follows only where the window searched is not the request's.

**Every warning of the JSON is a line of the header with its whole text**: `incomplete-groups` and `gaps-allowed` (a
group that lacks values, its `mean`, `sum` and percentiles, what `max_missing` let in), `extreme-flagged` (a `min` or a
`max` that is a reading the checks or the provider flag as doubtful, with its station, date, value and flag),
`ties-not-shown` (how many more groups tie with the last one `first` shows), `rows-capped` and, in a tool's answer,
`answer-truncated`.

</details>

<details>
<summary>The tables</summary>

**`groups <resolution>/<dataset>/<parameter>`** is a table for each parameter, a row for each group, in the order of the
answer: the series in the order of the stations, each series' groups in the order of `sort` or of the columns of `by`.
The heading is the parameter as `parameters` takes it.

The columns are those of a group of the JSON: `station_id` in front, `rank` (`per=none`) and the columns of `by`
(`year`, `month`, `day`, `hour`), each aggregate in the order asked for (a `min`, `max`, `earliest`, `latest` or
`longest_run` followed by its date, `min_at`), then `searched`, `expected`, `missing_run` (only with `max_missing_run`)
and `complete` (`true` or `false`).

**The unit of an aggregate is in its column line**: `mean(°C)`, `max(m/s)`, a sum of temperatures in degree days
(`sum(°Cd)`, the JSON's `unit_symbols`), and a `count` and a `longest_run` have none.

**A null is an empty cell**: the `mean`, the `sum` and the percentiles of a group that is not `complete` are empty (the
completeness rules are those of [Statistics](restapi/statistics.md): a gap, a year the window cuts or that is not over,
`max_missing` and `max_missing_run`), whereas its `min`, `max` and `count` are there.

`station_id`, the columns of `by`, `expected` and `complete` that are the same in every row of a table of two or more
are said once as an attribute `# column: value` under the heading, which is that column's value in every row, never a
filter; an aggregate or `searched` is never lifted.

With `per=none` the table is in the order of the rank, over the stations of the parameter, and `rank` is a column; the
series are in the order of their best group, as in the JSON (with `trend` those with no group come last). A parameter whose series have no group has no table.

**`series`** has a row for each series (the same station can be in it for several parameters): `station_id`, `name`,
`parameter` (`<resolution>/<dataset>/<name>`), `unit` (the unit's name), `unit_symbol`, `units` and `unit_symbols` (an
aggregate whose unit is not the series', `sum=degree_celsius_day` and `sum=°Cd`; `; ` between several, a unit with a `;`
or a quote a JSON string), `first` and `last` (the span of the values searched: a date from daily data on, else the
minute, where the JSON, since GH-4892, has the full stamp as `first_timestamp` and `last_timestamp`), `searched`,
`expected` and `gaps`.

A column that is null in every row is left out, and `parameter`, `unit`, `unit_symbol`, `units` and `unit_symbols` the
same in every row of two or more are attributes, as in `stations`. A series that kept no group (a `having` nothing
meets, a station without a reading) is a row here and has none in `groups`.

**`over_groups`** has a row for each series and each aggregate that has statistics over its groups (not `earliest` and
`latest`), `station_id`, `parameter`, `aggregate`, `groups` (all the groups of the series, those a `having`, `sort` or
`first` left out too), `usable` (the complete groups with a value), and the `min`, `max` and `mean` over them. They cover all the groups,
as in the JSON, whatever the budget of a tool cut.

The end line counts the rows of the tables of groups.

`tests/test_compact_statistics.py` and `tests/ui/test_compact_statistics.py` read the text of the stub requests back
with a reader that shares no code with the writer and get the JSON field by field (the series, the groups with their
nulls and their ranks, the units, the options as read, the totals and the warnings); random answers with hostile text in
every free field (a station's name, a parameter, a unit) come back as they went in.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call (3 to 20 stations of the stub, daily 2018 to 2020) | tool JSON | tool compact | |
| --- | --- | --- | --- |
| `aggregate=count&by=year&filter=value<0` | 4,076 | 2,335 | -43 % |
| `aggregate=mean,min,max&by=year,month` (108 groups) | 20,971 | 9,583 | -54 % |
| `aggregate=mean&by=year,month&sort=-mean&first=5` (6 stations) | 7,079 | 3,355 | -53 % |
| `aggregate=max,count&by=year&sort=-max&first=10&per=none` (20 stations) | 8,956 | 4,220 | -53 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`. About half: the groups'
numbers are what is left, and the header, with the licence, the processing note and the warnings in full, is a few
hundred characters of it. The smaller the group, the more is saved, as a group of the JSON repeats every key: a tool's
40,000 characters hold 1,268 daily groups (`aggregate=count,mean&by=year,month,day`, six stations) in the text and 375
in the JSON.)

</details>

<details>
<summary>How it is cut</summary>

A tool's answer is cut to [the budget](mcp.md#the-size-of-an-answer) after whole groups as the JSON is, measured on the
text: the first groups that fit in the order of the answer, the series that keep none left out of the tables (the totals
count them), up to 20 series (the first 20 with a group; `per=none` the 20 with the best groups). With `trend` a
series with no group is listed too, and fewer series are.

The note is the warning `answer-truncated` of the header, which says how many of how many groups are shown and that the
`search_totals` line covers all of them, and the `over_groups` table all groups of the series listed; the answer is whole only if it would also fit with
the note of a cut of it (GH-4525), so a larger request never returns fewer groups than a smaller one that was whole.

</details>

## Station ids

`station_ids` finds one WMO number, WIGOS identifier or ICAO code at every provider that lists stations with it.

Tables: `stations`, `providers`, `licenses` and `searched`.

<details>
<summary>Why the JSON is long</summary>

The JSON of `station_ids` is the `metadata` block (the request, the counts, the licence and the credit line of each
provider, and one object for each of the 18 networks that were asked) and the stations, each an object with the same 14
keys, so the networks that found nothing are most of it.

The compact text is the stations as the `stations` table, the providers as the tables of `providers`, and the networks
asked as a table of their own.

</details>

<details>
<summary>An example, its columns and its header</summary>

```text
# wetterdienst-compact/1 station_ids
# request: icao_id=EDDH
# also_searched: wmo_id=10147 wigos_id=0-20000-0-10147
# counts: stations=3 stations_matched=3 providers=2 networks_searched=18 networks_answered=18
# processing: Processed by wetterdienst: ... no station's data was changed.
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# retrieved: 2026-12-05T08:34Z
# api_version: 1
# schema_version: 1
# warnings: none

## stations
# elevation_m: 11
provider,network,station_id,name,latitude,longitude,wmo_id,icao_id,resolution,dataset,matched_by,match
dwd,mosmix,10147,Hamburg-Fu.,53.63,9.99,10147,EDDH,hourly,small,icao_id,direct
dwd,observation,01975,Hamburg-Fuhlsbüttel,53.63,9.99,10147,,daily,climate_summary,wmo_id,equivalent
noaa,ghcn,GM000010147,HAMBURG FUHLSBUETTEL,53.63,9.99,10147,,daily,data,wmo_id,equivalent

## providers
provider,name_english,name_local,country,copyright,url,license,attribution
dwd,German Weather Service,Deutscher Wetterdienst,Germany,"© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)",https://opendata.dwd.de/climate_environment/CDC/,CC-BY-4.0,Source: Deutscher Wetterdienst
noaa,...

## licenses
license,name,url
CC-BY-4.0,Creative Commons Attribution 4.0 International,https://creativecommons.org/licenses/by/4.0/
CC0-1.0,Creative Commons Zero v1.0 Universal,https://creativecommons.org/publicdomain/zero/1.0/

## searched
# status: searched
provider,network,resolution,dataset,ids,stations_with_ids
aemet,observation,daily,data,wmo_id,0
chmi,observation,daily,data,wmo_id|wigos_id,0
...

# end rows=3
```

(cut at the dots; the stub lists of `tests/core/station_search_stubs.py`.) **Everything a call copies out of the answer
is a cell of a row**: `provider` and `network` first in every row (never an attribute, even where every row has the
same), then `station_id` (what `values` takes), the name, the position, and `wmo_id`, `wigos_id` and `icao_id` (a column
is there only where some station has the id, and the ids are never lifted into an attribute: a model that copies an id
out of a row finds it there), the `resolution` and `dataset` of the list the row comes from, and `matched_by` with
`match`.

As in `stations`, a column that is null in every row is left out (a key the JSON has and the text does not is null in
every row), and a value every row of a table of two or more has is an attribute `# column: value` under the heading
(`elevation_m`, `resolution`, `dataset`, and `matched_by` and `match` of a search by WMO number, which every row matches
directly), never a filter.

**The header** has `request` (what was asked, as the call writes it: `wmo_id=10147,10381 icao_id=EDDH provider=dwd
network=observation`, the ids comma-separated, those that were given and the two filters where there are any; an id or a
filter with a space, a comma or a quote is a JSON string), `also_searched` (the ids that were searched besides, by an
equivalence: the WMO numbers of a WIGOS identifier of WMO's issuer and of the stations an ICAO code found, and the WIGOS
identifiers of every WMO number searched; only where there are any), `counts` (`stations`, `stations_matched`,
`providers`, `networks_searched` and `networks_answered`: `stations_matched` is more than `stations` where a tool's
answer was cut), `processing` (what wetterdienst did to the data), `producer`, `retrieved`, `api_version`,
`schema_version` (as for `providers`; there is no `time` line, as the answer has no time column) and the warnings, one
`warning <code>: <message>` line each or `warnings: none`, as for `values`: `network-failed`, `network-rate-limited` and
`network-not-configured` name the networks that were left out and why, and the note of a cut answer is the warning
`answer-truncated`.

The terms of the data are the providers' and in the tables, as for `providers`, since the answer holds several.

</details>

<details>
<summary>The tables</summary>

**The tables** carry every field of the JSON. `stations`: a row for each station and network, in the order of the JSON
(provider, network, station id).

`providers`: the providers that have a station in the answer, a row each: `provider`, `name_english`, `name_local`,
`country`, `copyright`, `url`, `license` (the key of a row of `licenses`, empty where the provider states none) and
`attribution` (empty where it states none). `licenses`: each licence once, with the keys of the table of `providers`
(`#N` tells two licences of one identifier apart).

`searched`: a row for each network that was asked, in the order it was asked: `provider`, `network`, `resolution` and
`dataset` of the list it read (empty for a network that cannot be imported on this server), `ids` (the id columns the
list fills, joined by `|`), `status` (`searched`, `failed`, `not-configured` or `rate-limited`; an attribute where every
network has the same), `stations_with_ids` (how many stations of the list carry an id; empty for a list that was not
read) and `message` (why a list was not read; a column only where some network has one).

A table that has no row is left out: an answer with no station has the header and `searched`. The end line counts the
stations.

`tests/test_compact_station_ids.py` and `tests/ui/test_compact_station_ids.py` read the text back with a reader that
shares no code with the writer and get the JSON field by field (the request and what was searched besides, the counts,
every row with its nulls, the providers with their licences, the networks, the warnings); random answers with hostile
text in every free field (an id, a name, a licence, a message) come back as they went in.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds), the producer's
`repository` and `documentation` are not written (the same URLs for every answer of the library), `counts` is one line
and the `metadata.request` block is the `request` and `also_searched` lines; a warning that names `stations` its message
does not say has them after the message, `message [stations GM1,GM2]`, as in every tool.

Everything else is in the text.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call | tool JSON | tool compact | |
| --- | --- | --- | --- |
| `icao_id=EDDH` (3 stations at 2 providers; the case `station-ids-eddh` of the benchmark) | 5,736 | 2,909 | -49 % |
| `icao_id=EDDH&provider=dwd` (2 stations, 6 networks) | 2,914 | 1,830 | -37 % |
| `wmo_id=10147` | 5,721 | 2,867 | -50 % |
| `wmo_id=10147,10381` (6 stations at 2 providers) | 6,549 | 3,100 | -53 % |
| `wmo_id=10147&provider=dwd&network=observation` (1 station) | 1,835 | 1,521 | -17 % |
| `wmo_id=10147`, dmi failed and the three keyed networks not configured | 6,125 | 3,403 | -44 % |
| `wmo_id=10147`, no list has a station | 3,876 | 1,536 | -60 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`, the JSON as FastMCP
hands it on, without the spaces the REST API writes. Measured over the stub lists of
`tests/core/station_search_stubs.py`, all 18 networks asked unless a filter says otherwise: Hamburg's lists, and for
`10381` Berlin's too, are those of `tests/core/test_station_search.py` (`HAMBURG`, `BERLIN`), the failed and
unconfigured row serves `HAMBURG` with a `NoInternetError` for `dmi/observation` and a `CredentialMissingError` for the
keyed networks, and the last row serves no station at all. The networks that found nothing are a row each in `searched`,
and the header says what wetterdienst did and what was asked: a call for one station at one network is the least that is
saved.)

</details>

<details>
<summary>How it is cut</summary>

A tool's answer is cut to [the budget](mcp.md#the-size-of-an-answer) after whole stations as the JSON's is, measured on
the text: the first stations that fit, in the order of the answer, with the block that does not shrink (the header, the
providers that remain and `searched`) in front.

The note is the warning `answer-truncated` of the header, which says how many of how many stations are returned and to
ask again with fewer ids; `stations_matched` of `counts` says how many were found.

The answer is whole only if it would also fit with the note of a cut of it (GH-4525). 400 stations with a long name are
141,450 characters of JSON on the route and 40,474 of compact text; a tool keeps the first 87 of them in the JSON and
the first 384 in the text.

</details>

## History

`history` answers how a station itself changed over time: its name and operator, its position and elevation, its
instruments, the parameters it measured and when, the periods with no reading (not weather: `values` is that).

Tables: `histories` and one `history <section>` for each section.

<details>
<summary>What it turns inside out</summary>

The JSON of `history` is one object for each history (a station and a dataset), each with up to five sections of records, every
record an object with the same keys and a station name that most repeat. The compact text turns that inside out as
`statistics` does: a table for each section, a row for each record.

</details>

<details>
<summary>An example, and its header</summary>

```text
# wetterdienst-compact/1 history
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, and its units converted where they differ.
# time: UTC
# retrieved: 2026-12-05T08:37Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# selection: by_station_id count=1
# parameters: daily/climate_summary: wind_gust_max, wind_speed_mean, ...
# warnings: none

## histories
station_id,resolution,dataset
02564,daily,climate_summary

## history name.station
valid_from,station_name
1927-02-01,Kiel-Holtenau

## history name.operator
valid_from,valid_to,operator_name
1927-02-01,1951-01-16,Wetterdienst
1951-01-17,2002-12-31,GeophysBdBw
2003-01-01,2012-12-31,GeoInfoDBw
2013-01-01,,DWD

## history geography
# station_name: Kiel-Holtenau
valid_from,valid_to,station_elevation,latitude,longitude
1927-02-01,1935-03-31,4,54.3767,10.1601
1935-04-01,1951-01-16,4.3,54.3767,10.1601
...
2009-11-18,,28,54.3767,10.1601
2013-01-01,,28.41,54.3767,10.1601

# end rows=1
```

(cut at the dots; `sections=name,geography` of the history stub of Kiel-Holtenau, whose numbers are made up.)

**The header** is that of `values` (the provider, the licence and the credit line, what wetterdienst did, the warnings),
with `selection` (how the stations were chosen, `by_station_id`, `all`, ..., and how many: `count`) and `parameters`
(what the request resolved, whole, `<resolution>/<dataset>: <name>, ...`, as in `stations`) before the warnings, as for
`statistics`. **Every warning of the JSON is a line of the header with its whole text**, in a tool's answer
`answer-truncated` too.

</details>

<details>
<summary>The tables</summary>

**`stations`** is the table of the `stations` tool and is there only where `with_stations` asked for it; **`parameters`**
(the unit and what each is relative to) only where `with_metadata` asked for it.

**`histories`** has a row for each history, in the order of the answer: its `station_id`, and the `resolution` and
`dataset` it was read for (a provider whose history is of the station as a whole has none, and the columns are left out).
It is the one place that says which histories the answer holds, so that a station that has none is not in it.

**`history <section>`** is a table for each section the answer holds: `name.station`, `name.operator`, `parameter`,
`device`, `geography`, `missing_data.summary` and `missing_data.periods`, the JSON's `name.station`, `name.operator` and
so on. `sections` of the request leaves the other sections out, as the JSON does (`name` is both `name.*` tables,
`missing_data` both `missing_data.*` ones).

A row is a record, with every field of its model: `valid_from` and `valid_to` first (an instant in UTC: a date where the
time is midnight, else the time to the minute, with seconds and a fraction only where there are some), then the rest as
the record has it (`station_name`, `parameter` the provider's own code, `description`, `unit`, `device_type`,
`station_elevation`, `latitude`, `longitude`, `missing_count`, ...).

Where the answer holds one history its rows do not repeat who it is (`histories` says); where it holds several each row
begins with its `station_id`, `resolution` and `dataset`.

- **An empty cell is a null, and an empty `valid_to` is a record that still holds**: the present name, operator or
  position. Only those can be empty: an instrument or a parameter still in use ends at the date of DWD's file.

  A text that is empty is `""` (the `special` and `literature` of a parameter record are `""`, not null).

- **A column that is not there is null in every row**; a table with no row says that the section is there and has no
  records (`[]` in the JSON).

- **A value that is the same in every row of a table of two or more is said once** as an attribute `# column: value`
  under the heading (the `station_name` of the 8 geography records), which is that column's value in every row, never
  a filter.

- **Which columns are text**: every column but `valid_from`, `valid_to`, the numbers (`station_elevation`, `latitude`, `longitude`,
  `device_height`, `missing_count`) is text whatever it looks like, so `02564`, a `unit` of `12`, `true` and `null` are bare, as the standard
  columns of a station are in [Stations](#stations); a reader knows by the column which a cell is, and a text that holds a comma, a quote or a line
  break is a JSON string as everywhere.

- A record whose own `station_id` is not its history's (it never is in what DWD serves) has a column
  `record_station_id`, empty in the rows where they are the same.

The end line counts the histories.

`tests/test_compact_history.py` and `tests/ui/test_compact_history.py` read the histories of the stubs back with a
reader that shares no code with the writer and get the JSON field by field (every record, the nulls, the empty texts,
the sections asked for and those left empty, the warnings and the parameters); random histories with hostile text in
every free field (a station's id and name, a description, a device) come back as they went in.

The columns of each table are held to the fields of the models of `wetterdienst.model.history`.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call (stub of Kiel-Holtenau and Hamburg-Fuhlsbüttel) | tool JSON | tool compact | |
| --- | --- | --- | --- |
| `sections=geography` (8 records), as the benchmark asks | 3,611 | 1,419 | -61 % |
| `sections=name,geography` | 4,313 | 1,682 | -61 % |
| every section of Kiel (4 operators, 30 parameter records, 49 devices, 8 positions, 400 missing periods) | 114,860 | 27,061 | -76 % |
| every section of Kiel and of Hamburg | 117,103 | 37,983 | -68 % |
| every section of Hamburg (7 records) | 4,143 | 2,419 | -42 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`. The header is most of a
small answer and none of a large one.)

</details>

<details>
<summary>How it is cut</summary>

A tool's answer is cut to [the budget](mcp.md#the-size-of-an-answer) a section at a time, in the compact text and in the
JSON by one rule: where the whole text is over it, the sections that come last (`missing_data`, then `parameter`, then
`device`, then `geography`; `name` is kept longest) are left out of every history until it fits, and the warning
`answer-truncated` of the header names them and the `sections` that ask for them; where the first section alone is over
it, the first histories that fit, with the note's count.

Where one station's section alone is over the budget (the missing data of Kiel: 83,000 characters of JSON), the note
says so, and what helps (`format=compact` for the JSON, which is smaller; nothing for the text: a request for one
station and one dataset cannot be made smaller).

An answer that fits the budget is whole: no room is kept for the note, as the other tools keep it (GH-4525), because a
section is taken from every history, so a longer list of stations takes sections from those already returned and the
room would buy no promise (`name` and `geography` are kept wherever they fit).

With `with_stations` the table of the stations lists those of the histories returned, and the note says how many it
leaves out. The JSON of a tool's `history` is cut the same way, its note a warning of `metadata`; no answer of REST, the
command line or Python is cut.

</details>

## Kostra

`kostra` is the design rainfall of DWD (KOSTRA-DWD) of the grid cell that holds a point: the depth, the intensity and
the uncertainty of a rain for each duration (5 minutes to 7 days, 22 of them) and return period (1 to 100 years, 9 of
them), so up to 198 rows.

One table, `values`: a row for each duration and return period.

<details>
<summary>What its JSON holds</summary>

The JSON of `kostra` is the `metadata` block, the `version` and `edition`, the `cell` (its id, row, column, the position of its
centre and its four corners) and the `values`, each an object of the same five keys. The compact text is the header and
one table.

</details>

<details>
<summary>An example, and the table</summary>

```text
# wetterdienst-compact/1 kostra
# provider: German Weather Service (dwd/kostra)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# copyright: © Deutscher Wetterdienst (DWD), KOSTRA-DWD-2020
# source: https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/KOSTRA_DWD_2020
# request: version=2020 edition=KOSTRA-DWD-2020
# cell: index_rc=083144 row=83 column=144 latitude=53.550184 longitude=10.022628
# corners: nw=53.57265,9.984907 ne=53.572636,10.060374 se=53.527706,10.06031 sw=53.52772,9.984922 (latitude,longitude)
# counts: stations=0 rows=1
# processing: Processed by wetterdienst: ... The values are DWD's KOSTRA-DWD-2020 statistics of the 5 km grid cell that holds the point, not measurements at it: ...
# retrieved: 2026-12-05T12:42Z (source updated 2022-12-12T17:12Z)
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# api_version: 1
# schema_version: 1
# warnings: none

## values
duration_minutes,return_period_years,depth_mm,intensity_l_s_ha,uncertainty_percent
60,100,35.7,99.2,22

# end rows=1
```

(cut at the dots; Hamburg, 53.55 N 10.00 E, one duration and return period: the case `kostra-hamburg-100-year-hour` of
the benchmark, over the stub tables of `tests/provider/dwd/kostra/stubs.py`.) **Everything a call copies or reads is a
cell of a row**: the `values` table has a row for each duration and return period, in the order of the JSON, with its
columns the five keys of the JSON, **the unit in the name** of each (`duration_minutes`, `return_period_years`,
`depth_mm` in mm, `intensity_l_s_ha` in l/(s ha), `uncertainty_percent` in plus-minus percent, the tolerance of both the
depth and the intensity).

Nothing is lifted into an attribute `# column: value`, as it is in `stations`: a model reads the depth of 60 minutes and
100 years off one line that has both, even where every row of the table has the same duration (the answer of one
`duration` has nine rows).

A column that is null in every row is left out, as in `stations`: the uncertainty of KOSTRA-DWD-2010R, which publishes
the depth alone (its intensity is derived and the processing note says so), is no column; a null of one row is an empty
cell.

</details>

<details>
<summary>The header</summary>

**The header** has the terms of the data as `values` has them (`provider`, `license` with the URL of the terms,
`attribution`, `source`) and the `copyright`, the notice of the version, which the JSON's `provider` block has;
`request` (the `version` as a request names it and its `edition` as DWD does, the two that `metadata.request` resolves);
`cell` (DWD's `index_rc`, a text that keeps its leading zeros, the `row` and `column` of the cell and the `latitude` and
`longitude` of its centre, WGS 84 degrees) and `corners` (the four corners north-west, north-east, south-east and
south-west, each `latitude,longitude`; the line says so); `counts` (`stations=0` and `rows`); `processing` (what
wetterdienst did, which says that the values are DWD's statistics of the cell and no measurements at the point);
`retrieved` (with when DWD wrote the files), `producer`, `api_version`, `schema_version` (as for `providers`; there is
no `time` line, as the answer has no time column) and the warnings, one `warning <code>: <message>` line each or
`warnings: none`, as for `values`.

The point a call asked for is not in the JSON either: the `cell` is where it fell. A word of the `request` and `cell`
lines with a space or a quote is a JSON string, as in `station_ids`. The end line counts the rows.

`tests/test_compact_kostra.py` and `tests/ui/test_compact_kostra.py` read the text back with a reader that shares no
code with the writer and get the JSON field by field (the version, the cell with its corners, the terms, the counts, the
warnings, every row with its nulls); random answers with hostile text in every free field (a licence, a notice, a note,
a warning, a version, a cell id) come back as they went in.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds), the producer's
`repository` and `documentation` and the `crs` of the block are not written (the same for every answer of the library;
the positions are WGS 84 degrees, latitude first, as the lines say), the provider's `name_local` and `country` are not
(the English name is) and nor is the licence's `name` (the header has its SPDX identifier and the URL of its terms, as
in `values`; the name only where there is no identifier), `metadata.request`'s `provider` and `network` are the
`(dwd/kostra)` of the `provider` line and its empty `parameters`, `periods`, `start`, `end` and `stations` are not
written; a column that is null in every row is left out; a warning that names a `parameter` its message does not say has
it after the message, as in every tool.

The rest is in the text.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call | tool JSON | tool compact | |
| --- | --- | --- | --- |
| Hamburg, `duration=60&return_period=100` (1 row; the case `kostra-hamburg-100-year-hour` of the benchmark) | 2,044 | 1,488 | -27 % |
| Berlin, `duration=60` (9 rows) | 2,977 | 1,645 | -45 % |
| Berlin, `return_period=100` (22 rows) | 4,539 | 1,956 | -57 % |
| Berlin, the whole table (198 rows) | 25,031 | 5,477 | -78 % |
| Munich, `version=2010R`, the whole table (162 rows, no uncertainty) | 21,106 | 4,486 | -79 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`, the JSON as FastMCP hands
it on, without the spaces the REST API writes. Measured over the stub tables of `tests/provider/dwd/kostra/stubs.py`, whose
rows are DWD's own for Hamburg, Berlin and Munich. A single value saves the least: the header, the licence, the
notice of the version and the note of what wetterdienst did, about 1,300 characters, are most of it.)

</details>

<details>
<summary>Why it is not cut</summary>

**A tool's answer is not cut.** The whole table of a cell, which a call without a `duration` reads, is 25,031 characters
of JSON for the 198 rows of 2020 (21,106 for the 162 of 2010R), so it fits [the budget](mcp.md#the-size-of-an-answer) of
40,000 characters in either format as it is; `tests/ui/test_compact_kostra.py` holds that.

</details>

## Glossary

`glossary` says what a parameter means and which unit its values come back in.

Tables: `parameters`, a row for each parameter, and `networks` for the one a request names in full.

<details>
<summary>What its JSON holds</summary>

The JSON of `glossary` is a `metadata` block and `parameters`, a list of entries with the same six keys each (`name`, `unit_type`,
`unit`, `unit_symbol`, `description` and `aggregation`, null for a plain name); the compact text is a header of the
warnings and one table of the parameters. The entry that `parameter` names in full has `networks` too, a second table
`networks` under `# parameter: <name>` with `provider`, `network` and `resolutions`, the resolutions joined by `|`.

</details>

<details>
<summary>An example, and what a call copies out of it</summary>

```text
# wetterdienst-compact/1 glossary
# warnings: none

## parameters
# aggregation: mean
name,unit_type,unit,unit_symbol,description
temperature_air_mean_2m,temperature,degree_celsius,°C,Mean air temperature at 2 m above ground.
temperature_air_mean_2m_last_24h,temperature,degree_celsius,°C,Mean air temperature at 2 m above ground over the preceding 24 hours.
temperature_air_mean_2m_yesterday,temperature,degree_celsius,°C,Mean air temperature at 2 m above ground on the previous day.

# end rows=3
```

(`parameter=temperature_air_mean_2&limit=3`, a text that no name is the whole of, so there is no table `networks`.)
**Everything a call copies out of the answer is a cell of a row**: the `name` (what ends `<resolution>/<dataset>/<name>`
in `parameters`), and `unit_type` and `unit` (the quantity and the unit's name that `unit_targets` is written from) and
`unit_symbol`, which are in every row and never an attribute, even where every row has the same (a filter by `unit_type`
lists one quantity).

As in `stations`, a column that is null in every row is left out (`aggregation` of a list of plain names, where a row
has null there) and a value every row of two or more has is an attribute `# column: value` under the heading
(`aggregation` of a list of means, as above), never a filter; a null is an empty cell.

Every key of an entry is text, so a text that reads as a number or a bool (`1`, `true`, `1e3`) is a JSON string, as in
the provider's own columns of `stations`, and so is one that holds a comma, a quote, a backslash or a line break, or
starts with `#`.

</details>

<details>
<summary>The header, renamed names and an empty answer</summary>

**The header** is the warnings only, one `warning <code>: <message>` line each or `warnings: none`, as for `values`.

The JSON has a `metadata` block (versions, time, the request, `counts`, `warnings`, GH-4890) and the text has the
warnings only, no `counts`, `retrieved` or terms: the entries are counted by the end line, and what a glossary entry is
(the library's own vocabulary) has no provider and no licence.

A name that was renamed finds the entries of its new name, which the JSON tells as the `deprecated-parameter` warning of
its `metadata` block: the text has it as the same warning of its header. An answer with no entry (nothing matches) is
the header and the end line `# end rows=0`, no table; `/api/glossary` answers 200 for it too.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** nothing is left out. A key the JSON has is a column or an attribute of the
table, or null in every row. The order of the entries is that of the JSON.

`tests/test_compact_glossary.py` and `tests/ui/test_compact_glossary.py` read the text back with a reader that shares no
code with the writer and get the JSON entry by entry (the whole table, a search by name, every `unit_type`, an empty
answer, the warnings); random entries with hostile text in every field (a name, a unit, a description, a forged line, a
number or a bool) come back as they went in.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call | tool JSON | tool compact | |
| --- | --- | --- | --- |
| `parameter=temperature_air_mean_2m&limit=3` (the case `glossary-temperature-air-mean-2m` of the benchmark), with the `networks` of the first | 2,308 | 1,133 | -51 % |
| `parameter=temperature_air_mean_2m&limit=1` (one entry and its `networks`) | 1,875 | 868 | -54 % |
| `parameter=radiation` (12 entries) | 4,306 | 3,093 | -28 % |
| `unit_type=pressure` (14) | 3,972 | 2,580 | -35 % |
| `unit_type=speed` (22) | 5,013 | 2,970 | -41 % |
| `parameter=temperature` (210) | 46,699 | 29,450 | -37 % |
| no filter (638) | 147,737 | 96,353 | -35 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`, the JSON as FastMCP
hands it on, without the spaces the REST API writes. Measured over the table of canonical parameters of this version,
which needs no network and no stub.) The text is 28 to 54 % smaller than the JSON in every row above, one entry
included, since the `metadata` block of the JSON (about 440 characters) is more than the header and the column line of
the text.

</details>

<details>
<summary>How it is cut</summary>

A tool's `glossary` answer is cut to [the budget](mcp.md#the-size-of-an-answer) in both formats, after whole entries
(the first of the table, in its order), and is whole where it fits, with no room kept for the note of a cut of it.

The whole table is over 40,000 characters in either format: a tool returns the first 252 of 638 entries as text and the
first 164 as JSON. The note is the warning `answer-truncated` of the header (`# warning answer-truncated: ...`) and of
the `warnings` of the `metadata` block of the JSON (GH-4890).

It says how many of how many entries are returned and how to get the rest: for a JSON answer whose request is whole as
text (`unit_type=temperature`, `parameter=temperature`), to ask for `format=compact`; otherwise to narrow the request
with `parameter`, and with `unit_type` where the request has none (`limit` keeps only the first entries).

An entry that alone is over the budget is kept, and its note says how many entries are returned and left out. REST, the
command line and Python are never cut.

</details>

## Alerts

`alerts` answers the weather warnings of DWD (CAP messages), one entry for each.

Tables: `alerts`, and for each warning its areas, warn cells, parameters, translations and polygon.

<details>
<summary>Why the JSON is long</summary>

A warning is mostly its polygon and the areas it is issued for (one for a coast lists 1,650 communes), and the rest is a
few short fields and three texts.

The compact text is a header, a table with a row for each warning and, for each warning that has any, a table of its
area names, one of its warn cell ids, one of its `parameters`, one of its `translations` and one of its polygon, each
keyed by the number of the warning's row.

</details>

<details>
<summary>An example, and its columns</summary>

```text
# wetterdienst-compact/1 alerts
# provider: German Weather Service (dwd/alerts)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/weather/alerts/cap
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, and its units converted where they differ.
# time: UTC
# retrieved: 2026-12-05T14:15Z (source updated 2026-11-11T16:59Z)
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# api_version: 1
# schema_version: 1
# request: granularity=community language=en latitude=54.3233 longitude=10.1228
# snapshot: latest
# warnings: none

## alerts
alert_id,event,event_code,severity,urgency,certainty,response_type,status,msg_type,category,groups,effective,onset,expires,sent,language,area_color,sender_name,web,contact,headline,description,instruction
2.49.0.0.276.0.DWD.PVW.1794416340000.28ee6d60-058d-47a2-bf2d-b143a88f00fc.ENG,wind gusts,51,Minor,Immediate,Likely,Prepare,Actual,Alert,Met,WIND,2026-11-11T16:59Z,2026-11-12T11:00Z,2026-11-12T17:00Z,2026-11-11T16:59Z,en,255 235 59,Deutscher Wetterdienst,https://dwd.de/warnungen,Deutscher Wetterdienst,Official WARNING of WIND GUSTS,"There is a risk of wind gusts (level 1 of 4).\nMax. gusts: < 55 km/h; ...","Hazard(s) to expect: light objects flying through the air. \nRecommendations for what to do: ..."

## area_names alert=1
area_name
Gemeinde Groß Kummerfeld
Gemeinde Gönnebek
...

## warncell_ids alert=1
warncell_id
801060028
801060026
...

## parameters alert=1
name,value
wind direction,west
subsequent wind direction,north-west
gusts,<55 [km/h]
...

## geometry alert=1
# format: GeoJSON MultiPolygon in EPSG:4326, coordinates as longitude, latitude
geometry
"{\"type\":\"MultiPolygon\",\"coordinates\":[[[[10.1,54.3],...]]]}"

# end rows=1
```

(cut at the dots; the Kiel message of `tests/provider/dwd/alerts/stubs.py`.) **What a reader needs of a warning is a
cell of its row**: the `event`, `severity`, `urgency` and `certainty` (CAP's words), the `status`, the times `onset`,
`expires` and `sent`, the `headline`, the `description` and the `instruction`, and the `alert_id`, none of which is
lifted into an attribute of the table, whatever every row has.

The other columns, as in `stations`, are left out where they are null in every row and are an attribute `# column:
value` under the heading where a table of two or more rows has one value in every row (the sender, the contact, the
language, the category and the colour, mostly).

The columns are `alert_id`, `event`, `event_code`, `severity`, `urgency`, `certainty`, `response_type`, `status`,
`msg_type`, `category`, `groups`, `effective`, `onset`, `expires`, `sent`, `language`, `area_color`, `sender_name`,
`web`, `contact`, `references`, `headline`, `description` and `instruction`, the fields of the JSON. Every column is
text (an `event_code` `51` is the text `51`), but the four times and `groups`, which are the words of DWD's groups
joined by `|`.

A time is in UTC, to the minute and with seconds only where there are some, `2026-11-12T11:00Z`, and is never a date,
since a warning's times are not days.

A long text is a JSON string on one line: a description's line break is `\n`, and a text that holds a comma, a quote or
a character a line cannot hold is quoted as in every table.

</details>

<details>
<summary>The header</summary>

**The header** has the keys of `values` (`provider`, `license`, `attribution`, `source`, `processing`, `time` (`UTC`,
always: the `retrieved`, `snapshot` and `timestamp` of the header are times too, whether or not a table holds one),
`retrieved` with the date of DWD's newest warning as `source updated`, `producer`), `api_version` and `schema_version`
(as for `providers`), `request`, `snapshot` and the warnings.

`request` says what was asked as the call writes it: `granularity=community language=en`, and `timestamp=` (in UTC),
`latitude=` and `longitude=` and `name=` where the request had them (a name with a space, a comma or a quote is a JSON
string): the JSON has none of it, and the text of an answer with no warning says it.

`snapshot` is the time DWD produced the snapshot (`timestamp` selects one of the last 48 hours), or `latest`, which is
the `null` of the JSON.

Every warning of the answer is a line of the header, `warning <code>: <message>`, or `warnings: none`:
`no-alerts-for-place` (no warning of the snapshot is for the place, an answer and no error;
`DwdWeatherAlertResult.to_compact()` writes it too, from the result, which carries the words of it, where the library
has no response to record it in), for a tool `no-area-matched` (a `name` that is no area of any warning in force: no
all-clear) and the note of a cut answer, `answer-truncated`.

There is no `window` line, since an answer of this tool reads no window.

</details>

<details>
<summary>The tables of a warning</summary>

**The tables of a warning** carry every field of the JSON that the row does not, each with `alert=<n>` in its heading,
where `n` is the number of the warning's row in `alerts` (1 for the first):

- `area_names alert=<n>` and `warncell_ids alert=<n>`: the areas the warning is issued for, one table for each of the
  JSON's two lists (`area_names`, column `area_name`, and `warncell_ids`, column `warncell_id`), a row for each item in
  the order of the JSON.

  The two are **not paired**: the parser does not guarantee that the n-th name is the n-th cell (an area with two warn
  cells, or with no name, shifts the later positions), so the text does not write them side by side.

  A cut answer has those that match the `name` (names for a name, cells for an id), so one of the tables is missing. A
  list that is empty has no table

- `parameters alert=<n>`: DWD's own `name` and `value` pairs, in their order (a name may repeat: a wind direction may be
  given several times). A warning with none has no table

- `translations alert=<n>`: with `language=mul` the further languages of the message: `language` and the four texts that
  differ between them, `event`, `headline`, `description` and `instruction`, each written whole (where the JSON leaves
  one out, as it is the first block's, the text is that of the warning's row); a field of a translation besides the four
  (`parameters`, where DWD writes a unit in the language's script) is a column of its own, the JSON text of the whole
  list, empty where it does not differ

- `geometry alert=<n>`: the polygon of the warning, one cell: the JSON text of its GeoJSON `MultiPolygon` (a quoted
  cell, `\"` for each quote: the six of the three strings of the GeoJSON, `type`, `MultiPolygon` and `coordinates`),
  under an attribute `# format:` that says its coordinates are WGS 84, longitude first.

  A warning for the sea has no polygon and no table

`tests/test_compact_alerts.py` and `tests/ui/test_compact_alerts.py` read the text back with a reader that shares no
code with the writer and get the JSON field by field (the request, the snapshot, every field of every warning with its
nulls, its areas, parameters, translations and polygon, the warnings, lists of areas of unequal length included); random
answers with hostile text in every free field (an event, a headline, a description with line breaks, an area name, a
parameter, a warning, a name) come back as they went in.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds), `data_updated_at`
is the `source updated` of the same line, the producer's `repository` and `documentation` are not written (the same URLs
for every answer of the library), the provider's `name_local`, `country` and `copyright` are not written either (the
`provider` line has the English name, the `license` and the `attribution`), the `request` block of the metadata
(`dwd/alerts`, no parameters, no window, no stations) is the `provider` line and the `request` line of what the call
asked, and `counts` (no stations, the warnings) is the end line.

The `crs` of the metadata is the `format` attribute of a `geometry` table. The times of a warning are in minutes; where
the JSON has `.000000+00:00` the text has `Z`. The `snapshot` that is `null` is `latest`.

A translation's four texts are written whole where the JSON leaves out the one that equals the first block's, and a
warning's two lists of areas are one table. Everything else is in the text.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call | tool JSON | tool compact | |
| --- | --- | --- | --- |
| a point in Kiel, 1 warning of 150 areas and one polygon (the case `alerts-kiel` of the benchmark, on the stub message) | 12,336 | 11,412 | -7 % |
| a point in Kiel, 3 warnings | 34,391 | 32,027 | -7 % |
| `name=Norderney` (27 areas, 13 polygons, and a warning for the sea) | 8,822 | 8,204 | -7 % |
| `name=Ostfriesische` (the warning for the sea: no polygon, one area) | 2,392 | 1,704 | -29 % |
| a point in Kiel, 1 warning for a coast (1,650 areas, 30 polygons: 203,284 characters of JSON whole, 195,997 of text; cut) | 2,987 | 2,130 | -29 % |
| `name=Gemeinde`, 3 warnings for a coast (the areas capped at 25, cut) | 7,406 | 5,284 | -29 % |
| no place, 80 warnings (cut: the JSON keeps 33, the text 61) | 39,775 | 39,739 | 61 against 33 warnings |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`, the JSON as FastMCP
hands it on, without the spaces the REST API writes. Measured over the real messages of
`tests/provider/dwd/alerts/stubs.py`, served in place of DWD's snapshot, repeated with other identifiers and severities
where more than three warnings are needed. A polygon is most of a warning whole and is written alike in both, so what is
saved is the keys and the quotes of the fields and the lists, and the header's lifting of what the rows share, which is
where the cut answers gain.)

</details>

<details>
<summary>How it is cut</summary>

A tool's answer is cut to [the budget](mcp.md#the-size-of-an-answer) in the steps of the JSON's, measured on the text: 1.
the answer as it is, where it fits; 2. every warning without its `geometry`, `area_names` and `warncell_ids` tables
(for a `name`, the areas that match it are kept), the rest of the warning as it is; 3. for a `name` that matches many
areas, only the first 25 of them for each warning; 4. as many of those warnings as fit, whole, the most severe first,
then the most urgent, then the earliest onset.

The note is the warning `answer-truncated` of the header: it says what is left out of each warning (the tables
`geometry`, `area_names` and `warncell_ids`, in the words of the text), which warnings are returned and which are left
out (the first eight by event and severity, then a count), and how to ask for a narrower answer (a place, or for a place
a smaller one).

Where not even one warning fits, the worst is kept and the note says so. A `name` that matches no area is
`no-area-matched`, a header line beside `no-alerts-for-place`. Unlike the tools' lists of rows, it is not held to room
for the note of a cut of it (GH-4525): it changes form when it is cut, as `coverage`'s does.

The route, the command and Python are never cut.

</details>

## Storm cells

`storm_cells` answers the thunderstorm cells of DWD's newest radar scan (KONRAD3D), or of the newest at or before a
time.

Tables: `cells` and `track`, the forecast positions.

<details>
<summary>Why the JSON is long</summary>

The JSON of `storm_cells` is the `metadata` block, the `reference_time` of the scan and the `cells`, each an object of 26 keys with the
outline as nested GeoJSON and the forecast track as a nested list of 12 positions, so most of its characters are
brackets, the names of the keys, which every cell repeats, and the coordinates. The compact text is a header, one table
of the cells and one of their forecast positions.

</details>

<details>
<summary>An example, and what a cell holds</summary>

```text
# wetterdienst-compact/1 storm_cells
# provider: German Weather Service (dwd/storm_cells)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/weather/radar/konrad3d
# processing: Processed by wetterdienst: ... `direction_degrees` is calculated from its first two positions.
# time: UTC
# retrieved: 2026-12-05T14:08Z (source updated 2026-11-17T22:19Z)
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# reference_time: 2026-11-17T22:15Z
# geometry: outline
# api_version: 1
# schema_version: 1
# warnings: none

## cells
# split_event: false
# merge_event: false
cell_id,code,predecessor_code,first_detection,number_detections,severity,severity_label,severity_decimal,hail_flag,heavy_rain_flag,gust_flag,centroid_latitude,centroid_longitude,cell_speed_kmh,direction_degrees,covered_area_km2,echo_top_msl_m,max_reflectivity_dbz,vil_kg_m2,max_estimated_gust_kmh,heavy_rain_potential_mm,outline_lat_lon
5,2026111722150000000000,,2026-11-17T22:15Z,1,1,moderate,0.5,0,0,1,49.05082,6.90482,97.493,71.4,58.1875,4368,52.23,6.468,79.01,4.59,49.09952 6.95307;49.09729 6.95003;...;49.09952 6.95307
53,2026111721300000000000,2026111721300000000000,2026-11-17T21:30Z,10,1,moderate,0.5,0,0,1,51.14682,9.14615,87.944,73.3,25.5625,2310,52.36,2.923,69.47,4.69,51.17637 9.1809;51.17202 9.17418;...;51.17637 9.1809

## track
cell_id,time,latitude,longitude,uncertainty_major_km,uncertainty_minor_km,uncertainty_angle_degrees
5,2026-11-17T22:20Z,49.07276,7.00394,2.071,1.169,56.05
5,2026-11-17T22:25Z,49.09459,7.10318,4,3.619,56
...
53,2026-11-17T23:15Z,51.35772,10.29954,74.483,67.054,359.67

# end rows=2
```

(cut at the dots; the real scan `KONRAD3D_20261117T221500.xml` of `tests/provider/dwd/storm_cells/files/`, a cell of it
a row of about 1,300 characters with its outline and 12 rows of `track`. The `processing` text is cut. DWD's missing
value is null, so a column that no cell has a value for is left out.) **What a call reads off the answer is a cell of a
row**: the `cell_id`, `code`, `severity` with its `severity_label` (0 weak to 3 extreme), the three warning flags, the
position of the centre, the speed and the direction of the motion, the size, the echo top, the reflectivity, the VIL,
the gust and the heavy rain potential, each in its own column in every row, never lifted into an attribute.

</details>

<details>
<summary>The header</summary>

**The header** is that of `values` (`provider`, `license`, `attribution`, `source`, `processing`, `time`, `retrieved`,
`producer`, the warnings, one `warning <code>: <message>` line each or `warnings: none`), with these lines before the
warnings: `reference_time` (the scan the cells are of, which a scan with no cell has too: it is what says when "no cell"
was true; a null one is a line that is not there), `geometry` (`outline` where the cells have their outline, `centroid`
with `geometry=centroid`; no line where no cell has a geometry) and `api_version` with `schema_version`, as for
`providers`.

The warnings are what tells an empty answer from a quiet sky: `no-storm-cells-for-place` (a place or a `min_severity`
left no cell of a scan that has some) and `scan-stale` (the newest scan is more than 20 minutes older than the time
asked for). There is no `window` line: the request has none.

The terms of the data are DWD's, in the header.

</details>

<details>
<summary>The columns, the outline, the track and the times</summary>

**`cells`** has a row for each cell, in the order of the JSON, and a column for each key of its fields, in this order:
`cell_id`, `code`, `predecessor_code`, `split_event`, `merge_event`, `first_detection`, `number_detections`, `severity`,
`severity_label`, `severity_decimal`, `hail_flag`, `heavy_rain_flag`, `gust_flag`, `centroid_latitude`,
`centroid_longitude`, `cell_speed_kmh`, `direction_degrees`, `covered_area_km2`, `echo_top_msl_m`,
`max_reflectivity_dbz`, `vil_kg_m2`, `max_estimated_gust_kmh`, `heavy_rain_potential_mm`, and `outline_lat_lon`.

**The unit is the end of the name of the column**, as the JSON writes it (`cell_speed_kmh` is km/h, `echo_top_msl_m`
metres above mean sea level, `vil_kg_m2` kg/m2, `max_reflectivity_dbz` dBZ, `direction_degrees` degrees).

`cell_id`, `code`, `predecessor_code` and `severity_label` are **text**, whatever they look like (`1` and `007` are ids,
not numbers); `split_event` and `merge_event` are `true` or `false`; `number_detections`, `severity` and the three flags
are integers; `first_detection` and `reference_time` are times; every other column is a number.

As in the other tables, a column that is null in every cell is left out (a column that is missing is null in every row;
`cell_id` and `code` are always there, so that a row is never an empty line), and an empty cell is a null.

`split_event` and `merge_event`, which are false for most cells, are an attribute `# split_event: false` of a table of
two or more cells that all have the same value; nothing else is lifted.

`reference_time` is a column only where a cell is of another time than the scan (a scan holds several times in
principle; none of DWD's has), and then it is a column of `track` too.

**`outline_lat_lon`** is the outline of a cell as the vertices of its rings, each a `latitude longitude` pair separated
by a space, the pairs by `;` and the rings by `|`: one ring is a GeoJSON `Polygon`, several a `MultiPolygon` of one ring
each. A ring is closed as the JSON's is (the last vertex is the first).

**Every position of the text is latitude, then longitude**, which is not the order of GeoJSON; the name of the column
says so. A cell with no outline has an empty cell, and `geometry=centroid` has no such column: the point of the cell's
centre is `centroid_latitude` and `centroid_longitude`.

**`track`** has a row for each position of the forecast of each cell (DWD's forecast of the centre of the cell, 5 to 60 minutes
ahead, not an observation): `cell_id` first, then `time`, `latitude`, `longitude` and DWD's uncertainty ellipse
(`uncertainty_major_km`, `uncertainty_minor_km`, `uncertainty_angle_degrees`). A request with `track=false` has no such table,
and neither has a scan whose cells have no position.

**Times** are UTC, `2026-11-17T22:15Z`: the minute, with seconds (and a fraction) only where they are not zero, as everywhere in
the format; a time is never a date, since the cells are of a time of day. The JSON has `2026-11-17T22:15:00.000000+00:00`.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds) and the producer's
`repository` and `documentation` are not written; of the `provider` block only the English name, the licence (its
identifier or its name, and the URL of its terms), the credit line and the URL are written (not `name_local`, `country`,
`copyright` or the name of a licence that has an identifier); `counts` is the end line (`# end rows=<cells>`;
`counts.stations` is 0 for this tool and is not written); the `crs` and the `request` block (the provider and the
network, which the `provider` line says; the other keys are empty for this tool) are not written: every position is WGS
84 in degrees; the coordinates of an outline are `latitude longitude` where the JSON's GeoJSON has `[longitude,
latitude]`; the `geometry` of a cell is the column `outline_lat_lon`, and for `geometry=centroid` the point is not
written at all (`geometry: centroid` and the two centre columns say it); the `track` of a cell is its rows of `track`,
so a cell with an empty `track` and one with none (`track=false`) are the same; times have the form above; a column that
is null in every cell is not written, and `split_event` and `merge_event` of every cell may be one line.

The text does not carry the place that was asked for (the JSON's block does not either): a place that left no cell is
told by the warning `no-storm-cells-for-place`, which says the point or the box and the number of cells of the scan.

Everything else is in the text, which `tests/test_compact_storm_cells.py` and `tests/ui/test_compact_storm_cells.py`
show by reading it back with a reader that shares no code with the writer, field by field (the scan, the header, every
cell with its nulls, its outline and its track, the warnings); random answers with hostile text in every free field (an
id, a code, a label, a licence, a warning) come back as they went in.

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call | tool JSON | tool compact | |
| --- | --- | --- | --- |
| a scan with no cell (`KONRAD3D_20261115T222000.xml`) | 1,513 | 886 | -41 % |
| 1 cell (`real_cells_scan(1)`) | 5,350 | 3,155 | -41 % |
| 2 cells (`real_cells_scan(2)`: the two real cells, ids 1 and 2) | 9,366 | 5,062 | -46 % |
| 20 cells (`real_cells_scan(20)`) | 80,064 | 38,038 | -52 % |
| 100 cells | 394,306 | 185,012 | -53 % |
| 20 cells with `track=false` | 37,394 | 24,163 | -35 % |
| 20 cells with `track=false` and `geometry=centroid` | 15,314 | 4,188 | -73 % |
| a place that has no cell (`no-storm-cells-for-place`) | 1,722 | 1,067 | -38 % |

(characters, as a tool's structured content has them: the compact text as `{"result": <text>}`, the JSON as FastMCP
hands it on, without the spaces the REST API writes. Measured over the stubs of
`tests/provider/dwd/storm_cells/stubs.py` served in place of the download: the two real files, and `real_cells_scan(n)`,
which is `n` cells made of the two real cells in turn, each with the outline of dozens of vertices and the 12 positions
of a real one. The JSON of a call has `retrieved_at` to the microsecond, 7 characters more than a test's fixed clock.
The cells are most of both: a scan with no cell is the header alone, and the outline and the 12 positions are three
quarters of a cell, which is why `track=false` and `geometry=centroid` shrink a long list the most.)

</details>

<details>
<summary>How it is cut</summary>

**A tool's answer is cut by whole cells** to [the budget](mcp.md#the-size-of-an-answer), in the text as in the JSON (the
route, the command line and Python answer every cell): the longest run of the most severe cells that fits (the N most
severe: cells of one severity in the order of the answer), returned in the order of the answer, each with its `track`
rows (the rows of a cell that is left out go with it).

A real cell is about 1,900 characters of text and 3,900 of JSON, so of 100 cells the 40,000 characters keep 20 as text
and 9 as JSON. An answer that fits is whole, with no room kept for a note.

The note is the warning `answer-truncated`, a line of the header (a warning of the JSON's `metadata`), and `# end rows=`
counts the cells returned:

```text
# warning answer-truncated: The answer was cut to stay within 40,000 characters: the 20 most severe of 100 cells are returned, each with its outline and track, in the order of the answer. The 80 left out are of severity 1. To see them, ask for a place (`latitude`, `longitude` and `distance`, or `left`, `bottom`, `right` and `top`) or `min_severity` for fewer cells, `geometry=centroid` or `track=false` for smaller ones.
```

(the note of a JSON, GeoJSON or CSV answer adds `; format=compact is smaller`).

**The note describes what was returned and advises only what would narrow the answer further**: with `track=false` it
says `each with its outline`, with `geometry=centroid` `each with its track`, with both it says no `each with` and
advises neither; it advises `a place` or, where the request gave one, `a smaller place`, and `min_severity` or, where
the request gave one below 3, `a higher min_severity`.

Cells left out that have no severity are `of no stated severity` (a mix is `of severity 0 to 1, and 2 of no stated
severity`).

Where even the most severe cell with the note is over the budget it is kept, and the note starts `The answer was cut as
far as it goes and is still over 40,000 characters` and says so (`the only cell, with its outline and track, is more
than that` where there is one, and then only `geometry=centroid` and `track=false` are advised, or that no request
through the tool can make it smaller).

Without a place that is every cell of Germany; the tool's description asks for a point and a distance or a box.

</details>

## Issues

`issues` lists the runs of a forecast network that DWD has published for a station (MOSMIX, DMO, SWSMOS: when each model
run was issued), so that a call for the forecast of one of them names it.

One table, `issues`, with one column.

<details>
<summary>What its JSON holds</summary>

The JSON of `issues` is the `metadata` block and a list of times, each `2026-11-25T21:00:00.000000+00:00`. The compact text is the
header, which holds the block, and one table of one column.

</details>

<details>
<summary>An example</summary>

```text
# wetterdienst-compact/1 issues
# provider: German Weather Service (dwd/mosmix)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table, and its units converted where they differ.
# time: UTC
# retrieved: 2026-12-05T09:44Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# station: 10147
# counts: stations=1 rows=8
# api_version: 1
# schema_version: 1
# warnings: none

## issues
issue
2026-11-24T03:00Z
2026-11-24T09:00Z
...
2026-11-25T21:00Z

# end rows=8
```

(cut at the dots; the stub of 8 `MOSMIX_L` runs of station `10147`, every 6 hours up to 2026-11-25T21:00Z, that
`tests/ui/test_compact_issues.py` serves for the sizes below and holds to this text, its header and its first and last rows.)

</details>

<details>
<summary>The header and the table</summary>

**The header** is that of `values` (the provider, the licence and the credit line, the source, what wetterdienst did,
`time: UTC` because the table holds instants, when it was retrieved, the producer), with the `station` the runs were
asked for, the `counts` (`stations`, and `rows`, the runs) and the `api_version` and `schema_version`, as `station_ids`
has them, before the warnings.

**Every warning of the JSON is a line of the header with its whole text**: a station that the product does not cover is
an empty table and the line `warning unknown-station`, as the JSON has it.

**`issues`** has a row for each run, in the order of the JSON (the oldest first), with one column, `issue`: the instant
the run was issued, in UTC, to the minute, with the seconds (and a fraction) only where they are not zero, which no run
of DWD has. The JSON's `.000000+00:00` is the `Z` and the `time: UTC` line.

An answer with no run has the table with its column and no row, and `# end rows=0`. The end line counts the runs, which
is `metadata.counts.rows` of the JSON.

</details>

<details>
<summary>What is not carried</summary>

**Not carried the way the JSON has it:** `retrieved_at` is the minute (the JSON has the microseconds), the producer's
`repository` and `documentation` and the `crs` of the block are not written (the same for every answer of the library),
the provider's `name_local`, `country` and `copyright` are not (the English name is) and nor is the licence's `name`
(the header has its SPDX identifier and the URL of its terms, as in `values`; the name only where there is no
identifier), `metadata.request` is the `provider` line (`dwd/mosmix`) and the `station` line (its `stations.filter` is
always `by_station_id`, its `count` 1, its `parameters`, `periods`, `start` and `end` always empty and so not written),
and a warning that names `stations` its message does not say has them after the message, as in every tool.

The rest is in the text. The JSON does not say which product the runs are of (`dataset` and `lead_time` of the request
are not in its block), nor does the text.

`tests/test_compact_issues.py` and `tests/ui/test_compact_issues.py` read the text back with a reader that shares no
code with the writer and get the JSON field by field (every run, the station, the provider line, the counts, the terms,
the warnings); random answers with hostile text in every free field (a station id, a provider's name, a licence, a
credit line, the processing note, a message) come back as they went in, and the route, the command line and
`get_issues_compact` write the same bytes, the warnings of the call included.

</details>

<details>
<summary>Why it is not cut</summary>

A tool's answer is not cut: DWD lists at most about 48 runs of a station today (MOSMIX-S, MOSMIX-SNOW and SWSMOS; 8 for
MOSMIX-L and DMO icon), a run is 19 characters in the text and 35 in the JSON, so the 40,000 characters of [the
budget](mcp.md#the-size-of-an-answer) hold 2,070 runs of the text against 1,107 of the JSON (six weeks of hourly runs
are 1,000).

A test holds 1,000 runs under the budget in both formats; that guards the size of a run and of the header (a longer
header, a longer stamp), **not** the length of DWD's listing, which no test knows: a listing that grows past the budget
makes the cut a decision (after whole runs, as the rows of `values` are).

</details>

<details>
<summary>Size, compared with JSON</summary>

| Call (a stub of the listing of DWD, every 6 hours) | tool JSON | tool compact | |
| --- | --- | --- | --- |
| no run | 1,253 | 656 | -48 % |
| 8 runs (the case `issues-mosmix-hamburg` of the benchmark) | 1,532 | 808 | -47 % |
| 24 runs | 2,093 | 1,114 | -47 % |
| 100 runs | 4,754 | 2,560 | -46 % |
| 1,000 runs | 36,255 | 19,662 | -46 % |

(characters, as a tool's structured content has them: `{"result": <the JSON>}` and `{"result": <text>}`. The header is most of a
short answer: with no run the JSON, which is its `metadata` block, is 1,253 characters and the text 656.)

</details>

## Reading it

A reader needs the lines and the cells, and nothing else:

1. read the lines up to the first blank line: the first line, then `# key: value` (a value that starts with a quote is a
   JSON string);
2. read each block after a blank line: `## heading`, the `# key: value` attributes, the column line, the rows; a cell
   that starts with a quote ends at its closing quote, so a comma inside is not a separator;
3. read the `# end rows=` line and compare it to the non-empty cells you read: it is that number where the answer
   keeps no null readings (the default, `drop_nulls=true`), and more where it keeps some (their cells are empty);
4. ignore every key and every column you do not know.

`tests/compact_reader.py` is such a reader, written from this page and sharing no code with the writer (it reads `values`,
`stations`, `interpolate`, `summarize`, `providers`, `coverage`, `statistics`, `station_ids`, `history`, `kostra`, `glossary`, `alerts`, `storm_cells` and `issues`), and `wetterdienst.io.compact` is the writer.

The format is **not frozen**: its keys, its columns and the text of its notes may change in a minor release, announced
in the changelog, with the version in the first line raised where a key or a column is renamed
([what is not promised](compatibility.md#what-is-not-promised)). The `format` value `compact` of the routes, the
commands and the tools is promised.
