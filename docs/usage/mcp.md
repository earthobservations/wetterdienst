# MCP server

The [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) lets an assistant call wetterdienst as tools:
it finds a station, then reads its measurements, and answers from them instead of from memory. The endpoint is
part of the [REST API](restapi.md): the tools are generated from its routes and run in the same process, so what
the REST API answers (the [`metadata` block](restapi.md#response-metadata) with the licence and the credit line,
the [limits](restapi.md#limits), the [problems](restapi.md#errors)) is what a tool answers.

## Use the hosted endpoint

The hosted instance serves it on its own origin, with no account and no API key:

```text
https://wetterdienst.eobs.org/mcp/v1
```

Any client of the streamable-HTTP transport takes that URL. For an assistant that is configured with a JSON file:

```json
{
  "mcpServers": {
    "wetterdienst": {
      "url": "https://wetterdienst.eobs.org/mcp/v1"
    }
  }
}
```

For Claude Code, one command adds it:

```bash
claude mcp add --transport http wetterdienst https://wetterdienst.eobs.org/mcp/v1
```

Then ask in words: "How warm was it in Kiel on 26 December 2025?" The assistant calls `stations` with the name and
`values` with the station it got.

The documentation is for an assistant to read as well. Every page is served as Markdown (append `.md` to its address),
`https://wetterdienst.eobs.org/llms.txt` lists the pages with a line each, and `https://wetterdienst.eobs.org/llms-full.txt`
holds all of them in one file. An instance of your own serves the same two files at its own address.

## Run your own

Install the extra and start the REST API; the endpoint is served next to it:

```bash
pip install "wetterdienst[mcp]"
wetterdienst restapi
```

```text
http://localhost:7890/mcp/v1
```

`GET /api/version` says whether an instance serves it (`mcp_enabled`) and where (`mcp_path`, `mcp_alias_path`; both
`null` without the extra). The [Docker image](docker.md) and the [app](../web-app/run-your-own.md)'s `/mcp/v1` have it.

The server holds the provider credentials (`WD_AUTH__AEMET`, `WD_AUTH__KNMI_EDR`, `WD_AUTH__METNO_FROST`,
`WD_AUTH__CEDA`, see [Settings](settings.md)), not the client: a tool for a network that needs one answers a
[problem](troubleshooting.md#credentials) when the server has none, and the tool `auth` says whether the provider
accepts them. The tools take no `sql` or `sql_values`: they were removed, and a call that gives one is told so, with what to do instead.

## The tools

A tool is a route of the REST API, with the same name for each argument (written with underscores, as the query
parameters are, see [one vocabulary](restapi.md#one-vocabulary)) and the same answer. The tools that take `parameters`
or `stations` (the list of station ids of `stations`, `values`, `statistics` and `history`; `interpolate` and
`summarize` take one `station`) take each as a list (`["daily/kl", "daily/more_precip"]`, `["01975", "00433"]`) or as a
text: `"daily/kl"` is `["daily/kl"]`, `"01975,00433"` is `["01975", "00433"]`, and a text that is the JSON of a list
of texts is read as that list. `stations` may be left out. Any other text is sent as it is. The REST API,
the command line and Python are unchanged.

| Tool | REST route | What it is for |
| --- | --- | --- |
| `stations` | `/api/v1/stations` | find a station by name, id, point, bounding box or rank |
| `values` | `/api/v1/values` | the measurements or forecast of stations; the tool for "what was the weather" |
| `interpolate` | `/api/v1/interpolate` | an estimate for a point between stations; only when asked for |
| `summarize` | `/api/v1/summarize` | the nearest station with data at each timestamp, for a point; only when asked for |
| `history` | `/api/v1/history` | the changes of a station (name, position, instruments), not weather |
| `issues` | `/api/v1/issues` | the model runs of a forecast network. It answers `compact` where a call gives no `format` (a header and a table `issues`, a row for each run); `format=json` gives the JSON |
| `providers` | `/api/v1/providers` | which provider has which network, and what a provider is: country, licence, credit line to cite, the networks with their `kind`, `extent` and whether they are `configured` |
| `coverage` | `/api/v1/coverage` | the resolutions, datasets and parameters of one network (`provider` and `network` are required) |
| `glossary` | `/api/v1/glossary` | what a parameter means and the unit it comes back in; it answers `compact` where a call gives no `format` (a table of the parameters, `name`, `unit_type`, `unit`, `unit_symbol`, `aggregation` and `description` of each), `format=json` gives the JSON. Cut to the budget after whole entries in both formats: narrow with `parameter` or `unit_type` |
| `auth` | `/api/v1/auth` | whether the credentials the server holds are accepted by one provider |
| `alerts` | `/api/v1/alerts` | the weather warnings of DWD: all of Germany unless given a place (`latitude` and `longitude`, or `name`), so pass it |
| `storm_cells` | `/api/v1/storm-cells` | the thunderstorm cells of DWD, now or within the last 48 hours: all of Germany unless given a point and `distance` (km) or a box (`left`, `bottom`, `right`, `top`), so pass one; `track=false` and `geometry=centroid` keep a long list short. The answer is cut to the budget by whole cells, the most severe first. It answers `compact` where a call gives no `format` (a table of the cells and one of their forecast positions, every warning a header line); `format=json` gives the JSON |
| `kostra` | `/api/v1/kostra` | the design rainfall of DWD (KOSTRA-DWD: return periods of heavy rain) for a point in Germany: the depth, intensity and uncertainty of a rain by duration and return period, from the `version` 2020 (the default) or 2010R (the previous one: DWD's depth, intensity derived from it). Pass a `duration` (minutes, one of 22) and a `return_period` (years) for the one value you need: without them it reads 22 files and answers 198 rows. A point outside Germany and its border is refused. It answers `compact` where a call gives no `format` (a header with the terms, the version, the `cell` and its `corners`, and one table `values` with a row for each duration and return period, the unit in the column name); `format=json` gives the JSON; the answer is never cut, since the whole table fits the budget as it is |
| `station_ids` | `/api/v1/station-ids` | one WMO number, WIGOS identifier or ICAO code at every provider that lists stations with it, as a list with the provider, network, `station_id` and which id matched, see [Find a station by id](station_ids.md). It asks the station list of every network that declares id columns at once (`provider` and `network` are optional filters that ask fewer): about 9 s the first time, longer on a slow day (the tool's description says so), then about a second. A network that cannot be read, or needs a key the server does not hold, is left out and named in a warning; the answer is cut to the budget like `stations`'s. It answers `compact` where a call gives no `format` (the stations, the providers with their licences and the networks that were asked as tables, every warning a header line); `format=json` gives the JSON |
| `statistics` | `/api/v1/statistics` | how many, how much or the mean per year, month, day or hour (frost days a year, the coldest winter, the rainfall of each July), counted on the server: `aggregate` (`count`, `mean`, `sum`, `min`, `max`, `earliest`, `latest`), `by`, `filter`, `sort` and `first`, see [Statistics](restapi.md#statistics). Every group says how many values it has and should have (`searched`, `expected`), and `complete`: a group with a gap, a year that is not over or a year the window cuts has no `mean` or `sum` and is warned of. A tool lists 20 series at most. It cannot find runs (the longest dry spell), moving windows (the wettest 3-day total), percentiles or medians, and says so instead of estimating them, unless the values of a short window fit in one `values` answer. The answer is cut to the budget like `values`'s, keeping the first groups; `over_groups` and `metadata.search.totals` (in the compact text the `over_groups` table and the `search_totals` line) cover all of them |

The routes of the precipitation radar (`/api/v1/radar/frames` and `/radar/frame`, map images for a page to draw) are no tools.

An argument that is a mapping (`unit_targets`, `interpolation_station_distance`,
`summary_station_distance`) is advertised as an object, and an assistant gives it as one:
`unit_targets={"temperature": "degree_fahrenheit"}`. The server sends the REST API its JSON text, which is what the
query parameter takes (`?unit_targets={"temperature": "degree_fahrenheit"}`), so the object and the JSON text of it
are the same argument.

Every tool has a `title` ("Find stations" for `stations`) and says in its annotations that it only reads:
`readOnlyHint` true, `destructiveHint` false and `idempotentHint` true, so a client may run it without asking
first. `openWorldHint` is false for `coverage`, `glossary` and `providers`, which answer from wetterdienst's own
metadata, and true for the others, which fetch from a provider's service (`auth` probes it).

The endpoints of the server itself (`/api/version`, `/api/settings`, the index and the health check) are not tools.
The server gives the assistant a block of `instructions`: the workflow (find the station, then read its values),
which tool not to reach for first (`interpolate` and `summarize` introduce an error and are for an explicit
request), how a parameter is written (`daily/climate_summary/temperature_air_mean_2m`) and how to read a result.
They say once, for all tools, what the compact text is: every tool but `auth` answers it unless a call passes
another `format`, and the tools' own descriptions do not repeat that (GH-4622).
The instructions and the descriptions of the tools are written for agents and are improved without a new version.

The same two steps serve a network of any `kind` (`observation`, `forecast`, ...), for a place given by coordinates as
well as by name. The `country` of a provider is the country of the agency that runs it, not the extent of its data, and
the instructions tell the assistant not to conclude from it that a network cannot serve a place: it looks at the
network's `kind`, its [`extent`](restapi.md#extent) (where its stations are, in `providers`; `coverage` has the extent of each
dataset of one network) and at
what `stations` returns near the place. `providers` is the tool for which networks reach a place, as well as for the
country, licence and credit line of a provider.

An error comes back as the text of the REST problem, for instance
`HTTP error 422: Unprocessable Content - limit: Input should be greater than or equal to 1`, and an argument a tool
does not take is refused with the name of the one it takes where the tool had the old name
(`station was renamed to stations`), and as an unknown argument where it never did. No tool takes
`debug`: the log level of the server is its operator's, and a call that gives it is refused saying so.

Every `format` a tool offers is answered, as one body held to the `rows` limit. `json` and `geojson` are the
structured content of the result. `csv` is a text content block, as the REST API sends it, and so is `ndjson`, which
only `values` and `stations` offer, and `compact`, which only `values`, `stations`, `statistics`, `station_ids`, `kostra`, `alerts`, `history`, `issues`, `glossary`, `storm_cells`, `interpolate`, `summarize`, `providers` and `coverage` offer ([Compact format](compact.md)). The structured content that the output schema of the tool
requires is then one sentence about the answer: its media type and size in bytes, and the licence, the attribution,
the note on what wetterdienst did to the data and the warnings that the REST API sends in headers for these formats
(the same in the `_meta` of the result, under `wetterdienst`), followed by the body itself, since a client may hand the
model the structured content alone. The default of `values`, `stations`, `statistics`, `station_ids`, `kostra`, `alerts`, `history`, `issues`, `glossary`, `storm_cells`, `interpolate`, `summarize`, `providers` and `coverage` is `compact` (the other tools answer
`json`; REST, the command line and Python keep `json` for these too); `format=json` asks for the JSON, whose structured
content is `{"result": {...}}`, and a long
`csv` goes through the context of the assistant. The structured content of a `compact` answer is the text alone, with
no sentence in front: its header carries the licence, the credit line, the processing note and the warnings
(the `_meta` of the result has them too; the `providers` text has each provider's terms in its tables, as its JSON has).
The text of `values` is about a tenth of the JSON, so a long series fits in the answer budget, and that of `interpolate` and
`summarize` is a fifth to a tenth (a week of hourly data of one parameter, 42,459 characters of JSON, is 5,781 in the text;
the stations used are one table and what each reading was made from is the `basis` of its table, see
[the compact format](compact.md#interpolate-and-summarize)); that of `stations` is a half to a quarter (the parameters of the request, one line for each dataset, included; one table, a row
for each station and dataset; a column that is empty for every station is left out and a value the same for all is a line
under the heading, [Stations](compact.md#stations)), so the 40,000 characters hold about four times the stations of the
JSON (474 against 115 for every station of DWD observation); that of `providers` is
12,266 characters against 20,727 for every provider, and `providers` is not cut (no budget applies to it); that of `coverage` is a half to two thirds (a table for each
dataset, a row for each parameter, every name a call is written from, [Coverage](compact.md#coverage)), so more of a big network fits (noaa/ghcn, 58,551
characters of JSON, is whole in 33,604 with every description); that of `statistics` is about half, and under a third for groups a day (1,268 groups in the 40,000 characters against 375
of the JSON): the groups of a parameter are one table with the station in a column and the unit in the column line; the `series` and the `over_groups`
are tables; every warning is a line of the header, [Statistics](compact.md#statistics)), so more groups fit; that of `station_ids` is about half (the stations are one
table with `provider`, `network`, `station_id` and the ids in every row, the providers and their licences and the networks that were asked are tables, every
warning is a line of the header, [Station ids](compact.md#station-ids)): a search of 400 stations with long names is cut at 384 of them in the text where the JSON keeps 87; that of `kostra` is three quarters for a single value, where the header is most of it, and a fifth for the whole table (one table with a row for each duration and return period and the unit in the column name, the cell and its corners and the terms in the header: the whole table of 198 rows, 25,031 characters of JSON, is 5,477 in the text, a single value 2,044 against 1,488, [Kostra](compact.md#kostra)), and it is whole in either format; that of `alerts` is 7 % less whole (the polygon is most of a warning and is written alike) and 29 % less cut, where the rows of the warnings share their columns: of 80 warnings the budget holds 61 in the text and 33 in the JSON ([Alerts](compact.md#alerts)); that of `history` is a quarter to two fifths where a history has many records (every section of a station with 400 missing periods is 114,860 characters of JSON and 27,061 of the text): a table for each section, a row for each record, an empty cell a null (an empty `valid_to` is a record that still holds), [History](compact.md#history); that of `storm_cells` is 35 to 73 % smaller (a scan with no cell 886 characters against 1,513, two real cells (`real_cells_scan(2)`) 5,062 against 9,366, 20 cells 38,038
against 80,064): the cells are one table with their id, severity and measures in every row and the outline as `outline_lat_lon`, the forecast positions another,
every warning is a line of the header, [Storm cells](compact.md#storm-cells); that of `issues` is about half (a header and one table of the runs, 8 runs of MOSMIX-L are 1,532 characters of JSON and 808 of the text, [Issues](compact.md#issues)) and is not cut, the longest listing of DWD today (about 48 runs) being a tenth of the budget. A cell of DWD's real scans is about 1,900 characters of text and 3,900 of JSON, so
of 100 of them the 40,000 characters keep the 20 most severe as text and 9 as JSON ([below](#the-size-of-an-answer)).
A client that parses the answer of `values`, `stations`, `statistics`, `station_ids`, `kostra`, `alerts`, `history`, `issues`, `glossary`, `storm_cells`, `interpolate`, `summarize`, `providers` or `coverage` as JSON passes
`format=json`, whose structured content is `{"result": {...}}`: as it was for `values`, `stations`, `statistics`,
`station_ids`, `kostra`, `alerts`, `storm_cells`, `interpolate` and `summarize`, and since GH-4513 for `providers` and `coverage` too, and since GH-4622 for `history` and `issues`, whose structured content was the
object itself; `glossary` gives `{"result": [...]}`, the list of entries it always gave.

### What a tool does not take

A tool is its REST route without the options that only the REST API needs, which a model reading JSON cannot use and
which were part of the tool list of every session (the skip options of `values` and 12 more options are named below): `pretty`, the `width`,
`height` and `scale` of an image, and the formats of a chart (`html`, `png`, `jpg`, `svg`, `pdf`). Nothing else is
dropped (the `left`, `right`, `top` and `bottom` of a station box are arguments of the tools as they were). Charts are
gone from the tools: a client that needs a picture calls the REST API, which draws one at `/api/v1/stations`, `/values`,
`/interpolate` and `/summarize` with `format=png` and the like where its operator has switched charts on
(`WD_RESTAPI_PLOTTING=true`, off by default, see [Charts](restapi.md#charts)), as do the command line and Python, which
are unchanged.

A call that still sends one of the options is answered like this, so that a client written for an earlier release
keeps working where it can. Where the tool's route took the option:

- `pretty` at any value, and `width`, `height` and `scale` as `null` (the default they had), are let go: the call is
  answered as one without them, since they change nothing of an answer in a data format. A client that sends every
  option with its default (`pretty=false`) is not refused for it.
- a `width`, `height` or `scale` with a value is a tool error. The tool draws no image, and a value may mean something
  else to a model: `interpolate` and `summarize` name `elevation` for a `height`, the height of the point above sea
  level, which let go would have been ignored.
- a `format` that the tool does not offer is a tool error that names the formats the tool answers (`format=png is not
  offered by the tool values, which answers json, geojson, csv, ndjson or compact. Charts are drawn by the REST API:
  /api/v1/values takes format=png.`, or `This server draws no charts.` where the server has charts off), whether it
  is a chart format (also in capitals, or with spaces round it) or any
  other, such as `ndjson` for `interpolate`; so is a list of formats with such a one in it. Nothing is requested from
  the provider.
- an object (or a list that holds one) for an argument that takes none, such as `shape={"format": "png"}`, is a tool
  error that names the argument: an object is read as arguments of its own, which would go past the refusal of the
  format. An empty object is refused too; `unit_targets` and the station distances take objects. `pretty`
  stays let go, whatever it is given.

The option is an unknown argument, refused as above, for a tool whose route never took it (`pretty` for `glossary`).
All the refusals of a call are one error.

`values` does not take `skip_empty`, `skip_threshold` and `skip_criteria` either: models did not use them (asked to
leave out the stations without a temperature, they left them out themselves), and they were part of the tool list of
every session. What the tool does with them is what the server does: its `WD_TS_SKIP_EMPTY`, `WD_TS_SKIP_THRESHOLD`
and `WD_TS_SKIP_CRITERIA`, by default no station left out. A call that sends one as `null`, or as the value the server
itself uses (`skip_empty=false`, `skip_threshold=0.95` and `skip_criteria="min"` on a server with the defaults; a
boolean also as text such as `no` or `off`), is answered as one without it. Any other value is a tool error that says
what the server does, since the call would be answered with that and not with what it asked for. A station with no
rows is left out anyway; to leave out those below a share of the window, count each station's readings against what
the window holds and drop those below the share you want, or call the REST API, which takes the options
(`/api/v1/values?skip_empty=true`), as do the command line and Python, which are unchanged.

### Descriptions of the options

The options a tool takes keep their types, defaults and bounds, but the descriptions of the long ones in its input
schema are shorter than the REST API's: what a call needs (the form of the value, an example, what is refused, what
changes the answer) and not what the schema states already, the server's `WD_*` settings or the reasons. The defaults
the schema shows are the library's: a server may set others (`WD_TS_*`), which an option left out then takes. The REST
API, its OpenAPI document and the command line keep the full text.

### Descriptions of the tools

The description of a tool is a text of its own as well (`_TOOL_DESCRIPTIONS` in `ui/mcp.py`), about a quarter shorter
than the docstring of the REST route it is made from: it leaves out what the instructions and the options' descriptions
say already, and keeps what only it says (how to read a `values` answer, what `coverage`, `auth` and `providers`
return, what an empty or a cut answer means). The REST API and its OpenAPI document keep the docstring.

Twelve more options are not arguments of the tools. The rule is that an option is dropped only if no plain-language
request needs it or a kept option covers it, since each is in the tool list of every session: `station_window_end_buffer`
(`stations`, `values`), `limits` and the modes of the plausibility checks `plausibility_limits` (it does nothing without
`limits`), `plausibility_consistency`, `plausibility_elevation`, `plausibility_floor`, `plausibility_relations`,
`plausibility_source`, `plausibility_step` and `plausibility_stuck` (`values`), `min_gain_of_value_pairs`
(`interpolate`, `summarize`) and `use_nearby_station_distance` (`interpolate`). What a tool does with them is what the
server does: its `WD_TS_*` settings, by default the buffer of the resolution, no bounds of your own and the modes of
the checks as documented. `plausibility` (one mode for every check) and `plausibility_range` stay, as do
`convert_units`, `num_additional_stations`, the station distances and `wigos_id` (`station_ids` takes it). A call that
sends one of the 12 as `null`, or at a value that changes nothing, is answered as one without it; any other value
is a tool error that says what the server does and that the REST API takes the option
(`/api/v1/values?plausibility_step=hard`), as do the command line and Python, which are unchanged. What changes nothing is the
server's own value (`WD_TS_*`), for the mode of a check the mode it has without the option (the call's `plausibility`
where it gives one, since that sets every check, else the server's), and for `limits` an empty value (`""`, `{}`, `[]`, `null`) or bounds the
server has already (as an object or its JSON text). So `plausibility=hard` with `plausibility_step=hard` is let go, and
with `plausibility_step=soft` refused.

## A forecast starts at now

A forecast is the rows of a model run, and the latest MOSMIX-L or DMO run begins hours before the request: at 14:28 UTC
its first row can be at 10:00 (MOSMIX-S and SWSMOS begin at the current or the next hour). An assistant that reads the
first rows reports an hour that has passed as the forecast. So `values` for a network whose `kind` is `forecast`
(`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`; `coverage` and `providers` give the kind) leaves out the rows stamped before
the current hour, in UTC, and the row stamped at the current hour stays. A `forecast-from-now` warning in
`metadata.warnings` (the codes of all warnings are on [Warning codes](warnings.md)) says that the answer starts at now and names the `timestamp` window that asks for the earlier
hours of the run; for `csv` and `ndjson`, whose headers are in the sentence and the `_meta` of the result, it is the
`X-Wetterdienst-Forecast-From-Now` header and the sentence of the tool (an `ndjson` answer also has the block as its
first line). No row is left out, and no note is attached, where the run begins at or after the current
hour. For the daily `dwd/pollen` and `dwd/uvi` the cut is by the day: a value stamped before today is left out and the
one of today stays. The cut is made before the size budget below, so that the characters of the budget go to hours that
are still to come, and before `filter`, `sort`, `first` and `max_rows` choose rows, so that they choose among the hours
that are left: `max_rows=3` is the first three rows from now on, and `metadata.search` and `rows-capped` count the hours from now.

Which requests are cut:

- **No `timestamp`:** every row before now.
- **A `timestamp` of whole days that contains now**, as a day or a span (`2026-11-12`, `2026-11-12/2026-11-14`): the
  rows of today before the current hour, as the instructions tell an assistant to give a day. The days of the window
  before today are what the caller named, and stay. Whether a window is of whole days is read from its text: a time
  part (`2026-11-12T00:00`) on either half makes it an exact window, served as asked, as is a month or a year.
- **Left as they are:** a day window wholly in the past or in the future, a run asked for by its `issue` (an older run
  is past by nature), a network that is not a forecast, and `interpolate` and `summarize`, whose `timestamp` is
  required. To read the past hours of today, ask with a time (`2026-11-12T10:00/2026-11-12T14:00`).

The start of now follows the resolution of a row: the current hour for an hourly forecast (the only one a network has
today) and for anything finer or subdaily, the current 6-hour period of a `6_hours` forecast, the current day of a daily
one, the month of a monthly one and the year of an annual one. A frame of several resolutions gets one window for each
in the note, since the window of one can span rows of another that were kept. A run that is over, with every hour
before now, answers no row and says so. The REST API, the command line and Python answer the whole run.

## The size of an answer

An assistant reads the answer of a tool in its context, and Claude Code saves a result of more than 50,000 characters to
a file instead of handing it over (it counts characters, not tokens). So the answer of `values`, `stations`,
`interpolate`, `summarize`, `statistics`, `station_ids`, `storm_cells`, `coverage`, `alerts`, `history` and `glossary` is held to **40,000 characters** of what the client receives, in
`json`, `geojson`, `csv`, `ndjson` and `compact`: for JSON the answer as the client gets it, `metadata` and `with_metadata`
included, and for `csv` and `ndjson` the structured content as JSON: the sentence of the tool, which carries the
licence and the note below, and the body, each newline and quote of it written as the escape it is there; for
`compact` the structured content `{"result": <text>}` as JSON, the text being all of it. The budget is
a constant of the server and applies to the tools alone: the REST API, the command line and Python answer everything the
[limits](restapi.md#limits) allow, so an app that lists every station of a network is unaffected. `issues` is not cut: DWD lists
at most about 48 runs today (MOSMIX-S, MOSMIX-SNOW and SWSMOS; 8 for MOSMIX-L and DMO icon), 1,000 runs are 19,662 characters in the
text and 36,255 in the JSON, and a test holds that size, which guards the size of a run and of the header, not the length of DWD's listing.

An answer over the budget is cut, not refused, and says so:

- **`values`** keeps whole timestamps, at least one. Without a `timestamp` it keeps the end nearest to now: the start of
  a forecast (which [starts at now](#a-forecast-starts-at-now)), the latest part of a `recent` or `historical` record.
  With a `timestamp` it keeps the start of the window, so the next window continues it. Only where one timestamp alone is more than the budget are its rows cut, and no
  window can split a timestamp: ask for fewer parameters or stations. A `compact` answer is cut the same way, every
  table to the same whole timestamp, and where one timestamp alone is more than the budget after whole stations, never
  through the readings of one; its note does not offer `csv` with `shape=wide`, which is larger.
  **`interpolate`** and **`summarize`** are cut the same way in the compact text, which they answer by default (every
  table to the same whole timestamp, the stations listed those of the rows that are left, no `csv` offered by the note,
  which is larger than the text).
  **`stations`** keeps the first stations of the list (the nearest of a `rank` or a `distance`) whole, with all their
  rows, in the compact text as in the JSON: the table ends where the budget did, its end line counts the rows kept, the
  `selection` line of the header still says how many stations matched, and the `answer-truncated` warning is a header
  line. An answer is whole only if it would also fit with that note, so a larger `rank` never keeps fewer stations.
- **`storm_cells`** keeps the longest run of the most severe cells that fits (the N most severe; cells of one severity in the order of the
  answer), and returns them in the order of the answer: a cell's outline and its `track` go with it, in the JSON and in the compact text (the `track` rows of the cells left
  out are gone). A cell of DWD's real scans is about 1,900 characters of text and 3,900 of JSON: 100 of them are cut to 20 as text and 9 as
  JSON. The `answer-truncated` warning (a line of the compact header, a warning of `metadata`) says how many of how many cells are returned,
  the severity of those left out and how to ask for less (a place, `min_severity`, `geometry=centroid`, `track=false`: only what the request has not
  taken, and the note says what each cell holds as the request had it). A fitting answer is
  whole, with no room kept for the note, and a cell that alone is more than the budget is kept, the note saying that the answer is still over
  it. REST, the command line and Python answer every cell.
- **`values`** with `filter`, `sort`, `first` or `by` (see [Choose the rows](restapi.md#choose-the-rows)) has the rows of
  its own order (`max_rows` has cut it already if it was given, and the `rows-capped` warning says so) and is cut in it: the first rows are kept, so with `sort=-value` the highest, and the
  `answer-truncated` note says how many of how many rows matched and how many values were searched. `metadata.search`
  stays in the answer. To find a record, ask for it (`sort=value&first=1`) instead of reading a window at a time. To meet
  two parameters at one time, name them: `filter=temperature_air_min_2m<0,wind_gust_max>=17.2` over the two requested
  parameters is the days of frost and strong gusts, with the rows of both
  ([Parameters as columns](restapi.md#parameters-as-columns)).
- **`interpolate`** and **`summarize`** answer a series as `values` does and are cut the same way. Their `timestamp` is
  required, so it is always the start of the window that is kept and the next window continues it. They have no
  `shape`, so the note offers `format=csv` (about half the size of the JSON) instead of `shape=wide`.
  The `metadata.request` of their answers (cut ones too) says the `elevation` they were made at and which parameters
  were corrected for it (`elevation_corrected`), so a value is told as corrected for the height or not. A `csv` has no
  block, so there they are the headers `X-Wetterdienst-Elevation` and `X-Wetterdienst-Elevation-Corrected`, the sentence
  of the tool ("Elevation: 1500.0 m. Corrected for the elevation: ...") and `wetterdienst.elevation` and
  `wetterdienst.elevation_corrected` in the `_meta` of the result; a header is left out where there is no elevation or
  no parameter was corrected.
- **`stations`** with `name` is never cut: it asks for a few stations. Otherwise (`all`, a bounding
  box, ids) it keeps the first stations that fit, in the order of the list, and says how many match and that
  `latitude`, `longitude` with `rank` or `distance`, or `name`, narrow it. A `distance` is cut too, as a wide one lists
  hundreds of stations (983 within 500 km of Berlin): the nearest stations are kept, nearest first, and the note says
  how many lie within the distance and how far the farthest returned is, and suggests a smaller `distance`, or `rank`.
  So is a large `rank` (700 asks for as many): the nearest stations that fit are kept, nearest first, and the note says
  how many the `rank` asked for, how many are returned and how far the farthest of them is, and suggests a smaller
  `rank`. A `rank` that fits, with room for that note, is unchanged: an answer within about one station of the budget is
  cut too, so that the cut answer of the next `rank` keeps at least the stations of a whole one (the same holds for a
  `timestamp` window one timestamp longer, and for the groups of `statistics` listed per station, in the compact text
  that it answers by default as in the JSON). Between two cut
  answers the digits of the note (999 is 1,000) can still cost a station; `statistics` with `per=none` and a longer list
  of `station_ids` (an id added can bring its provider's licence and credit line) are not promised.
- **`coverage`** is not rows but resolutions, datasets and parameters with a description each, and noaa/ghcn (59,000
  characters of JSON, 34,000 of the compact text), dwd/observation (89,000 and 59,000) and dwd/phenology (139,000 and
  85,000) are over the budget, the first in JSON only. It is cut, in the compact text as in the JSON and measured on
  what the client receives of each, in steps, each only
  where the one before is still over: the answer as it is; the `description` of every parameter null (everything else
  stays); whole datasets in the order of the network, as many as fit; and, where the first dataset alone is more than
  the budget, its first parameters, the others not being available through the tool. The note names the datasets that
  were left out as `resolution/dataset` and says how to ask for one: `datasets=<name>` with `resolutions=<resolution>`
  gives its full detail. Where a dataset alone is over the budget with its descriptions (noaa/ghcn `daily/data`, 210
  parameters), no request can give them, so the note does not offer one and names `glossary` for what a parameter
  means. The answer keeps its shape. The JSON has no `metadata` block and takes no key beside the resolutions, so its
  note is the start of the `description` of the first resolution, a JSON answer reaching a client as its body alone, so
  no header carries it; the compact text has the note as the warning `answer-truncated` of its header, where the other
  tools have it. `providers` is not cut: it is 12,000 characters (compact, the default) or 20,000 (`json`) for all providers together. **`glossary`** is cut after whole entries, in the compact text and in the JSON: the whole table of 656 parameters is 149,838 characters of JSON or 97,392 of compact text, so a call without a filter returns the first 171 of them as JSON or the first 256 as text; `parameter=temperature` (209 parameters) is 45,552 or 28,803, so it is cut as JSON (181 entries) and whole as text. A whole answer keeps no room for the note. The note is the warning `answer-truncated` (a header line of the text; the JSON is a bare list, so it is the start of the first entry's `description`): how many of how many entries are returned, in the order of the glossary, and how to get the rest: for a JSON answer whose request is whole as text (`unit_type=temperature`, `parameter=temperature`), to ask for `format=compact`; otherwise to narrow with `parameter` (a text the name holds) and, where the request has none, `unit_type` (one quantity), since `limit` keeps only the first entries.

- **`history`**, in the compact text it answers by default and in `format=json`, is cut a section at a time (GH-4622): a
  station with 400 missing periods is 27,000 characters of text and 115,000 of JSON, and three of them 80,000 and
  350,000. Where the whole answer is over the budget, the
  sections that come last (`missing_data`, then `parameter`, then `device`, then `geography`; `name` is kept longest)
  are left out of every history until it fits, and the `answer-truncated` warning of the header names them and says to
  ask for them with `sections`, a station at a time; where the first section alone is over it, the first histories that
  fit are kept, and the note says how many of how many. The note is the header warning `answer-truncated` of the text
  and a warning of the `metadata` block of the JSON. An answer that fits is whole (no room is kept for the note, as the other tools keep it: a section is taken from every history, so a station added takes
  sections from those already returned, and nothing is promised between two requests; `name` and `geography` are kept wherever they fit). Where one station's
  section is itself more than the budget (the missing data of Kiel: 83,000 characters of JSON) the note says so, and that `format=compact` is smaller for the JSON.
  With `with_stations` the table of the stations lists those of the histories returned. The two formats are cut by one rule in one order, and the JSON, being larger, keeps fewer sections (every section of
  that station: the JSON loses `missing_data` and is 34,680 characters, the text is whole at 27,061).
- **`alerts`** is mostly polygons and lists of areas: a warning for a coast is 80,000 characters, and the answer for
  Kiel (three warnings, REST JSON, live on 2026-11-23) was 184,612 and the 34 of Germany 1,290,282, so no warning can
  be kept whole and fit. An answer over the budget is cut in steps, each only where the one before is still over; an
  answer within it is not changed. (1) Every warning without its polygon (`geometry` null) and its lists of areas
  (`area_names` and `warncell_ids` empty, but for a `name`, where the areas that match it are kept; in the compact text,
  the default, the tables `geometry`, `area_names` and `warncell_ids` of each warning are left out, and the note says so in those words), the rest of each
  warning as it is (1,000 to 1,600 characters each: the 34 of Germany are 38,000 and the three for Kiel 4,800). (2) For
  a `name` that matches many areas (1,644 in one warning for a coast), only the first 25 for each warning, which are
  about 1,000 characters; the note names the warnings that have more. (3) As many warnings as fit, the most severe
  first, then the most urgent, then the earliest onset. A request for a place holds only the warnings for it, so none
  goes first for it. The note names the warnings left out as `event (severity)` and how to ask for fewer: a more
  specific `name`, a `name` added to a point (both must hold), or a place where none was given. The polygon and the
  areas are not available through the tool: the REST API, the command line and Python give them. A `name` that matches
  no area of any warning in force is told in a `no-area-matched` warning beside `no-alerts-for-place`: it is no
  all-clear for the place (a place without a warning is in no list, and a name that is not DWD's German one is in none
  either), so ask by point, or, for a request that has a point, ask without the name. The REST API, the command line
  and Python do not add it. The compact text of `alerts` has the note as the warning `answer-truncated` of its header, as the other tools, and
  is not held to room for it (it changes form when cut, as `coverage`'s does).

The note (but for `coverage`, above) is a warning, `answer-truncated`, in `metadata.warnings`. A JSON answer reaches a
client as its body alone, so no header carries it (a `csv` answer has no block; for `csv` and `ndjson` the headers are in
the sentence and the `_meta` of the result, and an `ndjson` answer also has the block as its first line). It gives the
rows returned of the total, the range kept, the `timestamp` window to ask for the rest (a value the tool accepts,
ending where the caller's window did) and the ways to ask for less: a narrower `timestamp`, fewer parameters, and
`format=csv` with `shape=wide`, which is five to six times smaller than the long JSON. For `csv`, which has no block, it
is the `X-Wetterdienst-Truncated` header too and a sentence of the tool that tells it in words, never a row of the body.
`metadata.counts.rows` is the number of rows returned, not of those that were cut. A list of `stations` (and of
`station_ids`) says how many stations match as a number, `metadata.counts.stations_matched`, next to
`counts.stations`, the ones returned. A `csv` has no block, so there it is the `X-Wetterdienst-Stations-Matched` header,
the sentence of the tool ("Stations matched: 700.") and `wetterdienst.stations_matched` in the `_meta` of the result,
whether the list was cut or not. The block that `with_metadata` adds (the units, the quality legend, the settings) can be more than the budget by itself, as for a dataset with many
parameters. It counts toward the budget and is kept: the rows (timestamps, or the stations of a `rank`, a `distance`
or a listing) are cut to make room for it. Only where not even one timestamp or station fits with it, and one fits
without it, is it left out, the always-present `metadata` stays, and the note says how many characters it was and that
`coverage` and `glossary` give the units. A `name` and a single station are not cut, so there the block is left out
where it is what makes the answer over the budget: a block of 60,000 characters (noaa/ghcn with `with_metadata`) is
left out of them, and nothing else is.

The instructions and the description of `values` recommend a `timestamp` window, so an assistant that follows them
asks for a day or a week and is not cut. A forecast of ten days of three parameters in the long JSON is about 100,000
characters, a window of 48 hours about 20,000. An assistant that needs more than a tool gives uses the REST API or the
[library](large-requests.md#from-an-assistant).

## Text from the providers

A tool answers what the REST route answers, and some of that is text written by the provider: station names, the free
text of DWD warnings (`headline`, `description`, `instruction`), the remarks and instruments of a station's history. The
server does not filter or mark it. To the assistant that reads it, it is untrusted input, as a web page would be: an
assistant that is connected to this endpoint together with tools that act (send, write, run, fetch) should not follow an
instruction that such a field contains. The
[threat model](https://github.com/earthobservations/wetterdienst/blob/main/.github/SECURITY.md)
has the rest.

## Stateless

The endpoint keeps no session. The tools hold no state: each is a request to the REST API, so the server does not
create a session at `initialize` and has nothing to expire, and a request needs no earlier one: `tools/list` and
`tools/call` work without an `initialize`. The response to `initialize` carries an `mcp-session-id` header, a fresh
random one each time, for the clients that expect one from a streamable-HTTP server; the server neither stores nor
checks it. A request that carries it, another, or none is served alike, and none is unknown (no 404). A client of the
`mcp` package sends the id back with its requests. The id is no credential. The two requests that belong to a session
are answered with a 405, as the specification lets a server do: `DELETE` (ending a session; clients that send it on closing carry on) and `GET` (opening a stream
of messages from the server, of which a server of tools has none; the `mcp` client, which opens one once it has an
id, tries it twice and gives up without an error). A tool's answer is one body and is not streamed
(`format=ndjson` and `csv` are text content of the result, held to the same `rows` limit as every other format of
a tool, not the higher `stream_rows` of the REST API; what a tool with a `filter` or `first` reads is held to the larger
of the two, as over REST, and what it holds to `rows`). A tool makes its request to the
API in process, so it is held to the [limits](restapi.md#limits), the [timeout](restapi.md#timeout) and the
[concurrency](restapi.md#concurrency) of the server like any request. A `values` or `statistics` call that runs out of
time after it has read a station is not a failure: its answer is what the stations read returned, with a
`timeout-partial` warning (a header line of the compact text; for `csv` and `ndjson` the `X-Wetterdienst-Timeout-Partial`
header and a "Partial:" in the sentence of the tool) that says how many of how many stations were read and names the
rest as the `stations=` to call next; with `sort` and `first` the rows are the best of the stations read, and the warning
says so. Call again with that `stations`, in place of the `rank`, point, `name`, box or other selection of the call
(a call takes one selection; the warning names the one to drop), and with the same other arguments. A `rank` call is not
told how many stations there are in all, since the stations that fill its places are not known: it names the next
candidates, which may fill fewer places. See
[An answer in part](restapi.md#an-answer-in-part). A request that a tool is refused for its size is
asked again for a window or fewer stations (for `interpolate` and `summarize`, which name no stations: a shorter
window or fewer parameters, or a smaller radius when it reaches too many stations), or made from the library: see
[Getting more than the limit](large-requests.md#from-an-assistant).

## Versioning

`/mcp/v1` is the endpoint to configure, and it stays what it is: a breaking change of a tool (its name, an
argument, the answer) comes with `/mcp/v2`, and `/mcp/v1` keeps serving the tools as they were for at least two
minor releases, announced in the changelog. `/mcp` is an alias of the current version, the same endpoint with the
same tools, as `/api` is for `/api/v1`: it is not deprecated and it moves with the next version, so a
client that must not move with it is configured with `/mcp/v1`. Until `/mcp/v2` exists, it is a 404. A new tool, an optional argument and a new member of
an answer are not breaking and come to `/mcp/v1` as they come to the REST API. The
[Compatibility](compatibility.md) page has the rules of every surface in one place. The app reads `/api/version` before
offering an MCP client configuration, so an instance without the extra is never advertised as serving an endpoint
it does not.
