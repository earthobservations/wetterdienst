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

`json` and `geojson` are one body. To read a stream in Python, with polars or into a file, see
[Getting more than the limit](../large-requests.md#stream-it).

## NDJSON

`application/x-ndjson`: one JSON object on a line, UTF-8.

| Line | What it holds |
| --- | --- |
| first | `{"metadata": {...}}`, what is known before the first reading |
| one per row | an item of `values` or `stations` of the JSON |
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
