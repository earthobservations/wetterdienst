# MCP arguments and errors

A tool takes the arguments of its REST route under the same names. This page says where a tool differs, and what you
see when a call is wrong. The route pages list the arguments: start at [the tools](../mcp.md#the-tools).

## Errors

A wrong call answers with a message that names the argument and says what is wrong. What the tool itself refuses comes
as a plain sentence. Any other error, a provider's failure included, is the text of the REST API's
[problem](../restapi/errors.md):

```text
HTTP error 422: Unprocessable Content - limit: Input should be greater than or equal to 1
```

| What you sent | Why it fails | What to do |
| --- | --- | --- |
| a value that is not allowed | the message says which | correct the value |
| an argument the tool does not have | the message lists those it has, or the new name of an old one | use one of those |
| `debug` | the log level belongs to the server's operator | leave it out |
| `sql` or `sql_values` | they were removed | do what the message says |
| an [option a tool does not take](#what-a-tool-does-not-take) | it would change the answer | do what the message says |
| too much at once | the server has [limits](#when-a-call-is-too-big-or-takes-too-long) | ask for less |

All arguments that the tool itself refuses are named in one message. A wrong value of an argument it does take is
reported after that.

## Lists and objects

`parameters` and `stations` are lists. A text is read as a list too:

| You give | The tool reads |
| --- | --- |
| `["daily/kl", "daily/more_precip"]` | two datasets |
| `"daily/kl"` | `["daily/kl"]` |
| `"01975,00433"` | `["01975", "00433"]` |
| a text that is the JSON of a list of texts | that list |

- This holds for `parameters`, and for `stations` of `stations`, `values`, `statistics` and `history`.
- `interpolate` and `summarize` take one `station`.
- `stations` may be left out. Any other text is sent as it is.

`unit_targets` and `estimate_radius` are mappings. Give an object, such as
`unit_targets={"temperature": "degree_fahrenheit"}`, or its JSON text.

The REST API, the command line and Python are unchanged.

## When a call is too big or takes too long

A tool has the same [limits](../restapi/limits.md), [timeout](../restapi/limits.md#timeout) and
[concurrency](../restapi/running.md#concurrency) as any request. If it is refused for its size:

- ask for a shorter window;
- ask for fewer stations;
- for `interpolate` and `summarize`, which name no stations: ask for fewer parameters or a smaller radius;
- or use the [library](../large-requests.md#from-an-assistant).

<details>
<summary>Which row limit holds for a tool</summary>

- A tool's `ndjson` and `csv` answers are one text block. They are held to the `rows` limit, like every other format,
  not to the higher `stream_rows` of the REST API.
- A call with `filter` or `first` may read as many rows as the larger of the two, as over REST. What it returns is held
  to `rows`.

</details>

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

## What a tool does not take

A tool leaves out some options, to keep the tool list small. The REST API, the command line and Python take them all.

<!-- not-taken -->

| Options | Why they are left out |
| --- | --- |
| `pretty`, `width`, `height`, `scale` | they change only how JSON or an image looks |
| `with_progress` | a tool answers in one piece, not as a stream |
| `html`, `png`, `jpg`, `svg`, `pdf` as `format` | a chart is not data |
| `parquet` as `format` | a file, not text; the REST API writes it |
| `min_coverage`, `min_coverage_by` | models did not use them |
| `plausibility_consistency`, `plausibility_elevation`, `plausibility_floor`, `plausibility_relations`, `plausibility_source`, `plausibility_step`, `plausibility_stuck` | one mode sets them all |
| `station_end_tolerance_days`, `value_limits`, `plausibility_limits`, `estimate_nearby_radius` | no plain request needs them |
| `min_gain_of_value_pairs`, `num_additional_stations` | gone: ignored with a `deprecated-parameter` warning until 1.0 |

<!-- /not-taken -->

`plausibility` (one mode for every check), `plausibility_range` (not by `statistics`), `convert_units`, the station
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
- `min_coverage` and `min_coverage_by` are let go as `null` or as the value the server uses (none and `"min"` by
  default). Any other value is an error. The server uses its `WD_TS_MIN_COVERAGE` and `WD_TS_MIN_COVERAGE_BY`, by
  default leaving no station out. A station with no rows is left out anyway. To leave out those below a share, count
  each station's readings against the window, or call `/api/v1/values?min_coverage=0.8`.
- The other options, and `plausibility_range` of `statistics`, are let go as `null` or at a value that changes nothing: the server's own (`WD_TS_*`, by
  default the buffer of the resolution, no bounds of your own and the documented modes of the checks); for a check's
  mode, the mode it has without the option (the call's `plausibility` where given, else the server's); for `value_limits`, an
  empty value (`""`, `{}`, `[]`, `null`) or bounds the server already has. So `plausibility=hard` with
  `plausibility_step=hard` is let go, and with `plausibility_step=soft` refused.
- `plausibility_limits` does nothing without `value_limits`.

</details>

## What the server tells the assistant

The server sends a block of instructions with its tools:

- the way to read: find the station, then read its values;
- not to start with `interpolate` or `summarize`, which add an error and are for when they are asked for;
- how to write a parameter (`daily/climate_summary/temperature_air_mean_2m`);
- how to read a result, including what the compact text is.

<details>
<summary>How an assistant finds out whether a network covers a place</summary>

The `country` of a provider is where its agency sits, not where its data are. So the instructions say to look at:

- a network's `kind`;
- its [`extent`](../restapi/providers.md#extent), in `providers` (`coverage` has the extent of each dataset);
- what `stations` returns near the place.

The same two steps, `stations` and then `values`, work for a network of any `kind` and for a place given by name or by
coordinates. `providers` also tells which networks reach a place, and each provider's country, licence and credit line.

</details>

<details>
<summary>What a client may run without asking</summary>

Every tool only reads, and says so:

| Each tool carries | Value |
| --- | --- |
| `title` | a short name |
| `readOnlyHint` | true |
| `destructiveHint` | false |
| `idempotentHint` | true |
| `openWorldHint` | false for `coverage`, `glossary` and `providers`, which answer from wetterdienst's own data; true for the others, which ask a provider (`auth` checks it) |

</details>
