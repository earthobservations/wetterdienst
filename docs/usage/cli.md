# Command Line Interface

`wetterdienst` reads weather data from your terminal and writes it as text, to a file or to a database. It needs no
server, and no account for the German Weather Service (DWD).

## Install

```bash
pip install wetterdienst
```

Python 3.11 or newer is needed. Some features need an extra, see [Installation](quickstart.md#installation). Check
with `wetterdienst --help`.

## Your first command

The daily mean air temperature at Dresden-Klotzsche, station `01048`, on the first three days of 2020:

```bash
wetterdienst values \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m \
  --stations=01048 \
  --timestamp=2020-01-01/2020-01-03 \
  --format=csv
```

```text
station_id,resolution,dataset,parameter,timestamp,value,quality_flags
01048,daily,climate_summary,temperature_air_mean_2m,2020-01-01T00:00:00.000000+00:00,2.4,10
01048,daily,climate_summary,temperature_air_mean_2m,2020-01-02T00:00:00.000000+00:00,0.2,10
01048,daily,climate_summary,temperature_air_mean_2m,2020-01-03T00:00:00.000000+00:00,3.6,10
```

The data goes to stdout. Progress and warnings go to stderr, so they do not end up in your file. Do not know a station
id? [Find it by name](cli/stations.md).

## Commands

| Command | What it does | Read |
| --- | --- | --- |
| `stations` | find weather stations and their ids | [Stations and time](cli/stations.md) |
| `values` | read measurements and forecasts | [Get values](cli/values.md) |
| `statistics` | count, average or add up values per year, month, day or hour | [Statistics](cli/statistics.md) |
| `interpolate` | estimate a point from the stations around it | [Interpolate and summarize](cli/estimates.md) |
| `summarize` | take the nearest station's value for a point | [Interpolate and summarize](cli/estimates.md) |
| `providers` | list the providers and their networks | [Explore the data](cli/discover.md#providers) |
| `coverage` | list the parameters of a network | [Explore the data](cli/discover.md#coverage) |
| `fields` | describe the columns of DWD's files | [Explore the data](cli/discover.md#fields) |
| `glossary` | say what a parameter measures, and its unit | [Explore the data](cli/discover.md#glossary) |
| `station-ids` | find a WMO, WIGOS or ICAO id at every provider | [Explore the data](cli/discover.md#station-ids) |
| `issues` | list the forecast runs of a station | [Explore the data](cli/discover.md#issues) |
| `history` | read how a station changed over the years | [Explore the data](cli/discover.md#history) |
| `alerts` | DWD weather warnings | [Warnings, storms and rain](cli/weather.md#alerts) |
| `storm-cells` | DWD thunderstorm cells | [Warnings, storms and rain](cli/weather.md#storm-cells) |
| `kostra` | DWD design rainfall at a point | [Warnings, storms and rain](cli/weather.md#kostra) |
| `radar` | list radar stations | [Warnings, storms and rain](cli/weather.md#radar) |
| `restapi` | start the [REST API](restapi.md) | [Server and installation](cli/server.md#restapi) |
| `auth` | check a provider's key | [Server and installation](cli/server.md#auth) |
| `cache` | show where the cache is | [Server and installation](cli/server.md#cache) |
| `info` | show the version and links of the project | [Server and installation](cli/server.md#info) |

How to write the [format and the target of the output](cli/output.md) is on a page of its own.
`wetterdienst COMMAND --help` prints a command's options and, for many, examples.

## How options are written

- An option has hyphens where the REST query parameter has underscores: `--name-threshold` is `name_threshold`.
- A list is comma-separated: `--stations=01048,04411`.
- A boolean option works bare (`--pretty`) or with a value (`--pretty=false`).
- Quote a value that has `<`, `>` or `|` in it, or your shell reads it.

<details>
<summary>Older spellings</summary>

The names options had before 1.0, such as `--convert_units`, `--date` or `--station` for a list, fail with an error
that names the new one. See [one vocabulary](restapi/requests.md#one-vocabulary).

</details>

## Logging

Progress, warnings and errors are log lines on stderr. Every command with `--debug` also has `--quiet`, which keeps
only the errors and the warnings about the answer. The server, `restapi`, has `--debug` only.

<!-- options: coverage providers auth glossary fields stations issues history values interpolate summarize alerts storm-cells station-ids kostra statistics restapi -->
<!-- parameters -->

- **`--debug`** · true or false · default `false`

  Also show the debug lines of the package.

<!-- /parameters -->
<!-- /options -->

<!-- options: coverage providers auth glossary fields stations issues history values interpolate summarize alerts storm-cells station-ids kostra statistics -->
<!-- parameters -->

- **`--quiet`** · true or false · default `false`

  Keep the errors and the warnings about the answer. Drop the progress and the notes. Not with `--debug`.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>What is logged, and what <code>--quiet</code> keeps</summary>

The warnings about the answer are these: values a plausibility check rejected, markers of the source that were nulled,
a file the provider left out, a station `skip_empty` left out, a parameter without rows, a station id left out. They
are also the `warnings` of the `metadata` block in JSON and GeoJSON, see
[response metadata](restapi.md#response-metadata) and [Warning codes](warnings.md).

- A CSV or a file written with `--target` has no `metadata` block. A script reads these warnings on stderr.
- Each warning that counts something, such as rejected values, is one line with its total.
- `--quiet` also keeps `Nothing was written to --target.`, so a run that wrote nothing is not silent.
- `--quiet` changes only the log. stdout, a `--target` and the exit code stay the same.
- A provider that cannot be reached, a missing key or extra, and a usage error are still shown.
- A `--target` that cannot be written is still shown, as the traceback it is without `--quiet`.
- An answer with no data or no stations is not mentioned: stdout is empty of rows.

`--quiet` and `--debug` together are a usage error. `--quiet=false` is the same as no `--quiet`. The server's log is
also uvicorn's, which `--quiet` would not reach.

</details>

## Scheduled jobs

Write the result with `--target` and add `--quiet`. Then stderr has something to say only if the run failed, the answer
is not whole or nothing was written. [Scheduling](scheduling.md) has systemd, launchd and cron snippets.

## Exit codes

A command ends with `0`, `1` or `2`, and no command has another. The codes are part of what
[stays stable](compatibility.md#command-line) across releases.

| Code | Meaning | REST |
| --- | --- | --- |
| `0` | an answer, even an empty one | 200 |
| `1` | a failure that rewording the request does not fix, such as a provider that is down | 5xx |
| `2` | a request that cannot be served as written | 400, 404, 422 |

<details>
<summary>Examples of each code</summary>

- `0`: the values; a window without readings, a name nothing is called, an id the network has no station for (a
  sentence on stderr, and a `--target` is left as it is); `--help`, `--version`.
- `1`: a provider that failed or cannot be reached, a missing key or extra, a malformed `WD_*` setting, a `--target`
  that cannot be written, a defect, Ctrl-C.
- `2`: no command or an unknown one, an unknown or missing option, a value out of range, none or two ways of choosing
  stations, an unknown provider, network or station, a window that ends before it starts.

A failure of the provider and a defect of ours are both `1`: read the message. A change to one of these codes breaks
scripts, so it is a breaking change. A command that a signal ends, or an interpreter that crashes on exit (see
[known issues](../known_issues.md)), has the status the operating system gives it.

</details>

## Shell completion

Completion works for bash (4.4 or later), zsh and fish. It completes commands, options, choices, `--provider` and
`--network`. It does not complete `--parameters`, `--stations` or `--timestamp`.

<details>
<summary>Set it up</summary>

Put the line for your shell in its start file and open a new shell:

```bash
# bash: ~/.bashrc
eval "$(_WETTERDIENST_COMPLETE=bash_source wetterdienst)"
# zsh: ~/.zshrc, after compinit
eval "$(_WETTERDIENST_COMPLETE=zsh_source wetterdienst)"
# fish
_WETTERDIENST_COMPLETE=fish_source wetterdienst > ~/.config/fish/completions/wetterdienst.fish
```

The `eval` line runs `wetterdienst` every time a shell starts. To start faster, write the script to a file once, and
again after an upgrade:

```bash
_WETTERDIENST_COMPLETE=bash_source wetterdienst > ~/.wetterdienst-complete.bash
echo 'source ~/.wetterdienst-complete.bash' >> ~/.bashrc
```

There is no `wetterdienst completion` command: the variable is all there is. PowerShell and the Windows shell are not
supported.

</details>

<details>
<summary>How TAB behaves</summary>

- Write a value after a space, `--provider dw`, then press TAB. After `--provider=dw` nothing is completed: zsh would
  replace the whole word, and bash offers nothing after the `=`.
- `--network` offers the networks of the `--provider` before it, else all of them.
- A TAB takes under 0.1 s on a laptop and never contacts a provider. `--help` and `--version` are as fast.
- bash 3.2, which macOS has in `/bin/bash`, is too old.

</details>

## Colour

The command line writes no colour: not its help, errors, log or data, on a terminal, in a pipe or with `FORCE_COLOR`.
Python colours a traceback of a defect (3.13 and later), and uvicorn the level of the `restapi` log lines.
[`NO_COLOR`](https://no-color.org) set to a non-empty value turns both off.

```{toctree}
:hidden:

Stations and time <cli/stations.md>
Get values <cli/values.md>
Output and files <cli/output.md>
Statistics <cli/statistics.md>
Interpolate and summarize <cli/estimates.md>
Explore the data <cli/discover.md>
Warnings, storms and rain <cli/weather.md>
Server and installation <cli/server.md>
```
