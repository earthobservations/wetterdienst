# Warning codes

An answer can be partial and still be no failure. It then says so in `metadata.warnings`, and each warning has a `code`:
branch on it. This page lists every code the library tells, what it means and what to do about it.

<details>
<summary>What makes an answer partial, and how to find a code</summary>

A station id the network does not have is left out, a file the provider could not give is missing, a request ran out of
time, an MCP tool's answer was cut.

The groups on this page are for finding a code, and an entry is named by its code, so `#unknown-station` and
`#timeout-partial` are the addresses of two of them.

</details>

## How a warning reaches you

A warning has a `code` and a `message`, and where it is about one parameter or a few stations also `parameter` and
`stations`. **The `code` stays.** The `message` may be improved, and new codes are added, so read the ones you know and
let the others pass.

| Where you ask | Where the warnings are |
| --- | --- |
| JSON, GeoJSON, NDJSON (REST, MCP, command line) | `warnings` of the `metadata` block; in the `end` line of a stream |
| Compact (`format=compact`, the MCP default) | a line of the header for each warning |
| Parquet (`format=parquet` of `values`) | `warnings` of the block in the file, and the `X-Wetterdienst-Warnings` header |
| CSV and charts over REST | the `X-Wetterdienst-Warnings` header: the codes, comma-separated |
| An MCP tool's CSV or NDJSON | in the sentence of the result |
| Python | log lines for most, and `warnings` of the result |
| Command line | log lines on stderr |

[Partial answers](restapi/partial-answers.md) has more on the `metadata` block.

<details>
<summary>CSV and charts over REST: what the header can miss</summary>

CSV and charts have no place for the warnings, so the `X-Wetterdienst-Warnings` header has the codes. A streamed CSV
sends its headers once the first station is read, so they hold only the warnings raised up to then.

One that is raised as the walk goes on or when it ends (such as `station-without-rows`, `parameter-without-rows`,
`other-window-left-out` and the counted ones) is not in them. A CSV with `sort` or `first` is one body, read to the end
first, and its header has them all.

`timeout-partial` has the header `X-Wetterdienst-Timeout-Partial` for its message too.

</details>

<details>
<summary>An MCP tool's CSV or NDJSON</summary>

There is no HTTP header either. The codes are in the sentence of the result (`Warnings:`), and the notes of a few have a
sentence of their own (`Truncated:`, `Forecast:`, `Partial:`).

</details>

<details>
<summary>Python: the log, the result and the response</summary>

Most warnings are a log line at level `WARNING` (some are `INFO`, and some drop to `DEBUG` after the first time a process
logs them).

The result also has `warnings`: a list of `{"code", "message"}`, what the call that made the result told (the stations'
warnings are at the front of those of its values). They are in the `metadata.warnings` of `to_dict(with_metadata=True)`
too.

The warnings that count something over the request (`missing-value-marker`, `calm-wind-direction`,
`rejected-by-plausibility`, `unreadable-timestamp` and the counted ones of `statistics`) are not logged by the library:
they are in `warnings` and `recorded_warnings()` only.

What is told while a request object is built (`period-not-published`, `deprecated-parameter`) is in
`recorded_warnings()` and the `metadata` block, not in a result's `warnings`.

The result of a `values().query()` generator carries the warnings of its stations. The walk's own are in the `all()`
result and, in a response, in the block.

</details>

<details>
<summary>Python: recording the warnings of a response</summary>

`recorded_warnings()` of `wetterdienst.util.response_warnings` gives what was recorded after `begin_response()`, as the
REST API, the command line and the MCP tools do.

A result made in such a response says what the response has told by the time its block is written: the block of
`to_dict(with_metadata=True)` has the response's record, as a REST answer's `metadata.warnings` do.

The `warnings` field of a result stays those of the call that made it, also after `begin_response()`. Two results made in
one response each carry only their own, also where the second tells what the first told, and `recorded_warnings()` has
them all.

</details>

<details>
<summary>Command line</summary>

The command line writes the same log lines as Python on stderr, and a line for each counted warning when the values are
in. `--quiet` keeps the warnings that qualify an answer.

</details>

The errors of the REST API are another thing: an error has no `warnings` block, it is a problem with a `type` of its own
and a status. They are in the table of [errors](restapi/errors.md).

Each entry below says what its code means, what to do, and which requests and surfaces tell it.

```{warning-codes}
```
