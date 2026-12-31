# Streaming

`stations` and `values` can send `ndjson` or `csv` station by station. The server holds no whole answer, and you read
the
first rows while later stations are still downloaded.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048,04411" \
  -d "timestamp=2020" \
  -d "format=ndjson"
```

`json`, `geojson`, `compact` and `parquet` are one body. To read a stream in Python, with polars or into a file, see
[Getting more than the limit](../large-requests.md#stream-it).

## NDJSON

`application/x-ndjson`: one JSON object on a line, UTF-8.

| Line | What it holds |
| --- | --- |
| first | `{"metadata": {...}}`, what is known before the first reading |
| one per row | an item of `values` or `stations` of the JSON |
| between, on request | `{"progress": {...}}`, the stations of `values` [done so far](#progress) |
| last | `{"end": {"counts": {...}, "warnings": [...]}}` |

A stream without its `end` line was cut short.

<details>
<summary>The first line, and a failure after the answer began</summary>

- `metadata` has the `settings` beside it with `with_metadata`. Its `counts.stations` is the stations selected (at most
  `rank`), `counts.rows` is 0, and `warnings` are those raised so far. `end` has every warning.
- A `sort` or `first` of `values` needs every row first: the server holds them, `metadata` then has the final `counts`,
  `search` and `data_updated_at`, and a wide CSV has the columns of what was delivered.
- The first line of `stations` has its final counts too.
- The first station is read before the response begins, so a failure on it has its own status. A later failure cannot
  change the status: it is the last line, `{"error": {<problem>}}`, with no `end`.
- The command line writes the same lines (`wetterdienst values --format=ndjson`), all at once.

</details>

## Progress

A station without rows leaves no line in the stream. With `with_progress=true`, `values` also writes a line before the
first station is read and after each one, with rows or without:

```json
{"progress": {"stations_done": 3, "stations_total": 12}}
```

`stations_total` is the stations selected. With `rank`, the server reads on until enough stations have values: both
numbers then count the stations that have given values, out of the `rank`, and `stations_done` can end below it.

The rows and the `end` line are the same as without it. Two things change:

- The answer begins before the first station is read. A failure on that station is the `error` line, which holds its
  status, instead of the status of the answer. What is refused before any station is read, such as a limit, keeps its
  status.
- The [timeout](limits.md#timeout) holds for each station on its own, the first included. A station that takes longer
  ends the answer with the `error` line of a 504.

It needs `format=ndjson`, and cannot be combined with `sort` or `first`, whose rows are chosen after every station is
read. A server older than the parameter refuses it.

## CSV

CSV is the CSV of the answer, with the header row once. It has no place for `metadata`, so that is in the
[headers](answers.md#the-same-in-headers).

<details>
<summary>What a streamed CSV cannot tell</summary>

- The headers go out before the first row: `X-Wetterdienst-Rows` is left out, and `X-Wetterdienst-Warnings` has only
  what
  was raised by then. `X-Wetterdienst-Stations` is the stations selected.
- A failure after the response began cuts the connection; the server logs it.

</details>

## Wide shape

A streamed wide CSV (`shape=wide`) has every column of the requested parameters, in their order; a station that lacks
one has it empty.

<details>
<summary>How it differs from a CSV that is not streamed</summary>

- A CSV that is not streamed (the command line, an MCP tool, `to_csv`) has the columns of what the stations delivered,
  so
  the two differ by the columns of parameters no station delivered, and by their order where the first station lacks
  one.
- A dataset asked whole has all its columns (NOAA GHCN's `daily/data` has 210 parameters, 420 columns), so name the
  parameters you want. The NDJSON lines are not affected.

</details>

`ndjson` refuses `with_stations` with a 400: it lists the stations of the whole answer, which a stream never holds.

A stream also has the [timeouts](limits.md#timeout): the server cuts a client that stops reading.
