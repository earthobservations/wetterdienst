# MCP arguments and errors

A tool takes the arguments of its REST route under the same names. This page says where a tool differs, and what you
see when a call is wrong. The route pages list the arguments: start at [the tools](../mcp.md#the-tools).

## Lists and objects

`parameters` and `stations` are lists. A text is read as a list too:

| You give | The tool reads |
| --- | --- |
| `["daily/kl", "daily/more_precip"]` | two datasets |
| `"daily/kl"` | `["daily/kl"]` |
| `"01975,00433"` | `["01975", "00433"]` |
| a text that is the JSON of a list of texts | that list |

This holds for `parameters`, and for `stations` of `stations`, `values`, `statistics` and `history`. `interpolate` and
`summarize` take one `station`. `stations` may be left out, and any other text is sent as it is. The REST API, the command
line and Python are unchanged.

`unit_targets`, `interpolation_station_distance` and `summary_station_distance` are mappings, given as an object:
`unit_targets={"temperature": "degree_fahrenheit"}`. The server sends its JSON text to the REST API, so the object and
its JSON text are the same argument.

## What the server tells the assistant

The server sends a block of instructions with its tools:

- the way to read: find the station, then read its values;
- not to start with `interpolate` or `summarize`, which add an error and are for when they are asked for;
- how to write a parameter (`daily/climate_summary/temperature_air_mean_2m`);
- how to read a result, including what the compact text is, said once for all tools (GH-4622).

The `country` of a provider is where its agency sits, not where its data are. The instructions tell the assistant to
look at a network's `kind`, its [`extent`](../restapi/providers.md#extent) (in `providers`; `coverage` has the extent of
each dataset) and what `stations` returns near the place. The same two steps work for a network of any `kind`, for a place
given by name or by coordinates. `providers` also tells which networks reach a place, and each provider's country,
licence and credit line.

Every tool has a `title` and says that it only reads (`readOnlyHint` true, `destructiveHint` false, `idempotentHint`
true), so a client may run it without asking. `openWorldHint` is false for `coverage`, `glossary` and `providers`, which
answer from wetterdienst's own data, and true for the others, which ask a provider (`auth` checks it).

## Errors

An error comes back as the text of the REST [problem](../restapi/errors.md), such as:

```text
HTTP error 422: Unprocessable Content - limit: Input should be greater than or equal to 1
```

| You give | You get |
| --- | --- |
| an argument the tool does not have | a refusal that names the right one if there was an old name (`station was renamed to stations`), else "unknown argument" |
| `debug` | refused: the log level is for the server's operator |
| `sql` or `sql_values` | told they were removed, and what to do instead |
| an argument that is left out below | refused, with what the server does instead |

A call with several wrong arguments gets one error that names them all.

## What a tool does not take

A tool leaves out options that a model reading JSON cannot use, or that no plain request needs, to keep the tool list
small. The REST API, the command line and Python take them all.

<!-- not-taken -->

| Option | Tools that had it | Why it is left out |
| --- | --- | --- |
| `pretty`, `width`, `height`, `scale` | the tools whose route has them | they change how JSON or an image looks |
| `html`, `png`, `jpg`, `svg`, `pdf` as `format` | `stations`, `values`, `interpolate`, `summarize` | a chart is not data |
| `skip_empty`, `skip_threshold`, `skip_criteria` | `values` | models did not use them |
| `station_window_end_buffer` | `stations`, `values` | no plain request needs it |
| `limits`, `plausibility_limits`, `plausibility_consistency`, `plausibility_elevation`, `plausibility_floor`, `plausibility_relations`, `plausibility_source`, `plausibility_step`, `plausibility_stuck` | `values` | `plausibility` sets all checks |
| `min_gain_of_value_pairs` | `interpolate`, `summarize` | no plain request needs it |
| `use_nearby_station_distance` | `interpolate` | no plain request needs it |

<!-- /not-taken -->

`plausibility` (one mode for every check), `plausibility_range`, `convert_units`, `num_additional_stations`, the station
distances, the `left`, `right`, `top` and `bottom` of a box, and `wigos_id` are kept.

<details>
<summary>A chart, when the server has charts on</summary>

A client that needs a picture calls the REST API: `/api/v1/stations`, `/values`, `/interpolate` and `/summarize` draw one
with `format=png` and the like, where the operator switched charts on (`WD_RESTAPI_PLOTTING=true`, off by default, see
[Charts](../restapi/charts.md)). The command line and Python draw them too.

</details>

<details>
<summary>What happens when a call still sends one</summary>

A call that sends a left-out option is answered as if it had not, where that changes nothing. Otherwise it is an error
that says what the server does and, for an option the REST API takes, how to use it there.

- `pretty` at any value, and `width`, `height` and `scale` as `null`, are let go.
- A `width`, `height` or `scale` with a value is an error: a value may mean something else to a model (`interpolate` and
  `summarize` call the height of a point `elevation`).
- A chart format, also in capitals or with spaces, or any other format the tool does not offer (such as `ndjson` for
  `interpolate`), is an error that names the formats it answers: `format=png is not offered by the tool values, which
  answers json, geojson, csv, ndjson or compact. Charts are drawn by the REST API: /api/v1/values takes format=png.`, or
  `This server draws no charts.` A list of formats with such a one is refused too. Nothing is requested from the
  provider.
- An object, or a list that holds one, for an argument that takes none (`shape={"format": "png"}`) is an error that
  names the argument, since an object would be read as arguments of its own. An empty object is refused too;
  `unit_targets` and the station distances take objects. `pretty` stays let go, whatever it gets.
- An option that the tool's route never had (`pretty` for `glossary`) is an unknown argument.
- The skip options are let go as `null` or as the value the server uses (`skip_empty=false`, `skip_threshold=0.95`,
  `skip_criteria="min"` by default, a boolean also as `no` or `off`). Any other value is an error. The server uses
  its `WD_TS_SKIP_EMPTY`, `WD_TS_SKIP_THRESHOLD` and `WD_TS_SKIP_CRITERIA`, by default leaving no station out. A station
  with no rows is left out anyway. To leave out those below a share, count each station's readings against the window, or
  call `/api/v1/values?skip_empty=true`.
- The other twelve options are let go as `null` or at a value that changes nothing: the server's own (`WD_TS_*`, by
  default the buffer of the resolution, no bounds of your own and the documented modes of the checks); for a check's
  mode, the mode it has without the option (the call's `plausibility` where given, else the server's); for `limits`, an
  empty value (`""`, `{}`, `[]`, `null`) or bounds the server already has. So `plausibility=hard` with
  `plausibility_step=hard` is let go, and with `plausibility_step=soft` refused.
- `plausibility_limits` does nothing without `limits`.

</details>

## When a call is too big or takes too long

A tool is held to the [limits](../restapi/limits.md), the [timeout](../restapi/limits.md#timeout) and the
[concurrency](../restapi/running.md#concurrency) of the server like any request. A tool's `ndjson` and `csv` answers are
one text block, held to the `rows` limit of every other format, not the higher `stream_rows` of the REST API. What a call
with `filter` or `first` reads is held to the larger of the two, as over REST, and what it returns to `rows`.

A request that is refused for its size: ask for a shorter window or fewer stations (for `interpolate` and `summarize`,
which name no stations, a shorter window, fewer parameters or a smaller radius), or use the
[library](../large-requests.md#from-an-assistant).

<details>
<summary>A call that runs out of time after some stations</summary>

A `values` or `statistics` call that times out after it has read a station is no failure. It answers what was read, with a
`timeout-partial` warning (a header line in compact text; for `csv` and `ndjson` the `X-Wetterdienst-Timeout-Partial`
header and "Partial:" in the sentence). It says how many of how many stations were read and names the rest as the
`stations=` to call next. With `sort` and `first` the rows are the best of the stations read, and it says so.

Call again with that `stations` in place of the `rank`, point, `name`, box or other selection (a call takes one; the
warning names the one to drop), with the same other arguments. A `rank` call is not told how many stations there are, so
it names the next candidates, which may fill fewer places. See
[An answer in part](../restapi/limits.md#an-answer-in-part).

</details>

## Descriptions of the options

The options of a tool keep their types, defaults and bounds, but long descriptions are shorter than the REST API's: the
form of the value, an example, what is refused and what changes the answer. The defaults shown are the library's; a
server may set others (`WD_TS_*`), which an option left out then takes. The REST API, its OpenAPI document and the command
line keep the full text.

## Descriptions of the tools

A tool's description is its own text too (`_TOOL_DESCRIPTIONS` in `ui/mcp.py`), about a quarter shorter than the REST
route's. It leaves out what the instructions and options say already and keeps what only it says: how to read a `values`
answer, what `coverage`, `auth` and `providers` return, what an empty or a cut answer means. The REST API and its OpenAPI
document keep the route's text. The instructions and descriptions are written for agents and improved without a new
version.
