# Command Line Interface

`wetterdienst` reads weather data from your terminal and writes it as text, to a file or to a database. It needs no
server. Data of the German Weather Service (DWD) needs no account; some other providers need a key.

## Install

```bash
pip install wetterdienst
```

Python 3.11 or newer is needed. Some features need an *extra*, an optional set of packages, such as
`pip install "wetterdienst[sql]"`. See [Installation](quickstart.md#installation).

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

A *provider* such as `dwd` has *networks* such as `observation`. `--parameters` names a resolution, a dataset and,
if you like, one parameter. The data goes to stdout; progress and warnings go to stderr, so `> values.csv` keeps
only the data.

To find a station id, [search by name](cli/select.md). To find a parameter, use
[`coverage`](cli/discover.md#coverage) or [`glossary`](cli/discover.md#glossary).

## Commands

| Command | What it does | Read |
| --- | --- | --- |
| `stations` | find weather stations and their ids | [Choose what to read](cli/select.md) |
| `values` | read measurements and forecasts | [Read data](cli/read.md) |
| `statistics` | count, average or add up values per year, month, day or hour | [Count and average](cli/counting.md) |
| `interpolate` | estimate a point from the stations around it | [Estimate a point](cli/estimates.md) |
| `summarize` | take the nearest station's value for a point | [Estimate a point](cli/estimates.md) |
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
| `restapi` | start the [REST API](restapi.md) | [Server, keys and cache](cli/server.md#restapi) |
| `auth` | check a provider's key | [Server, keys and cache](cli/server.md#auth) |
| `cache` | show where the cache is | [Server, keys and cache](cli/server.md#cache) |
| `info` | show the version and links of the project | [Server, keys and cache](cli/server.md#info) |

To choose the format, or to write to a file or a database, see [Output and files](cli/output.md).
`wetterdienst COMMAND --help` prints a command's options and, for many, examples.

## How options are written

- A list is comma-separated: `--stations=01048,04411`.
- A boolean option works bare (`--pretty`) or with a value (`--pretty=false`).
- Put quotes around a value that has `<`, `>` or `|` in it, or your shell reads the character itself.
- If you know the REST API: options have the same names, with hyphens for underscores.

<details>
<summary>Older spellings</summary>

Option names from before 1.0, such as `--convert_units` or `--date`, fail with an error that gives the new name.
`--station` now takes one station; for a list, use `--stations`. See [one vocabulary](restapi/requests.md#one-vocabulary).

</details>

## Logging

Progress, warnings and errors are log lines on stderr. `--quiet` keeps only the errors and the warnings about
the answer. Every command with `--debug` has it, except the server, `restapi`.

<!-- options: coverage providers auth glossary fields stations issues history values interpolate summarize alerts storm-cells station-ids kostra statistics restapi -->
<!-- parameters -->

- **`--debug`** · true or false · default `false`

  Also show detailed log lines, to look into a problem.

<!-- /parameters -->
<!-- /options -->

<!-- options: coverage providers auth glossary fields stations issues history values interpolate summarize alerts storm-cells station-ids kostra statistics -->
<!-- parameters -->

- **`--quiet`** · true or false · default `false`

  Show only errors, and warnings about the data you got. Not together with `--debug`.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>What is logged, and what <code>--quiet</code> keeps</summary>

A warning about the answer says that:

- a plausibility check rejected values,
- the source's own code for a missing value was turned into an empty value,
- the provider left a file out,
- `--min-coverage` left a station out,
- a parameter has no rows, or
- a station id was left out.

The same lines are the `warnings` of the `metadata` block in JSON and GeoJSON, see
[response metadata](restapi.md#response-metadata) and [Warning codes](warnings.md).

- CSV, and most files written with `--target`, carry no `metadata` block, so a script reads these warnings on stderr.
- Each warning that counts something, such as rejected values, is one line with its total.
- `--quiet` also keeps `Nothing was written to --target.`, so a run that wrote nothing is not silent.
- It drops the progress, the notes (such as the cache that is enabled), the package's other warnings and what the
  libraries underneath log below an error.
- The general message that nothing was found is dropped too; the warnings above still appear.
- `--quiet` changes only the log. stdout, a `--target` and the exit code stay the same.
- A provider that cannot be reached, a missing key or extra, a usage error and a `--target` that cannot be written
  are still shown.

`--quiet` and `--debug` together are a usage error. `--quiet=false` is the same as no `--quiet`. `restapi` has no
`--quiet`, because part of its log comes from the web server uvicorn.

</details>

## Scheduled jobs

Write the result with `--target` and add `--quiet`. Then stderr stays empty unless the run failed, data is missing
or nothing was written. [Scheduling](scheduling.md) has systemd, launchd and cron snippets.

```bash
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/kl --stations=01048 --timestamp=2024-01 \
  --target=file://values.json --quiet
```

## Exit codes

Every command ends with exit code `0`, `1` or `2`. The codes are part of what
[stays stable](compatibility.md#command-line) across releases.

| Code | Meaning | REST |
| --- | --- | --- |
| `0` | an answer, even an empty one | 200 |
| `1` | something failed while running, such as a provider that is down | 5xx |
| `2` | a request that cannot be served as written | 400, 404, 422 |

<details>
<summary>Examples of each code</summary>

- `0`: the values; a window without readings, a name that matches no station, a `--stations` id the network does not have (a
  sentence on stderr, and a `--target` is left as it is); `--help`, `--version`.
- `1`: a provider that failed or cannot be reached, a missing key or extra, a malformed `WD_*` setting, a `--target`
  that cannot be written, a bug in wetterdienst, Ctrl-C.
- `2`: no command or an unknown one, an unknown or missing option, a value out of range, none or two ways of choosing
  stations, an unknown provider or network, an unknown `--station` of `interpolate` or `summarize`, a window that ends before
  it starts.

A failure of the provider (`DownloadError`, `NoInternetError`) and a bug of ours are both `1`: read the message. A
change to one of these codes breaks scripts, so it is a breaking change. If the process is killed, or Python
crashes while exiting (see [known issues](../known_issues.md)), the operating system sets the code.

</details>

## Shell completion

Completion works for bash (4.4 or later), zsh and fish. It completes commands, option names, options with fixed values such as `--format`,
and the values of `--provider` and `--network`. It does not complete `--parameters`,
`--stations` or `--timestamp`, which would need a download.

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

There is no `wetterdienst completion` command. PowerShell and the Windows shell are not supported.

</details>

<details>
<summary>How TAB behaves</summary>

- Write a value after a space, `--provider dw`, then press TAB. After `--provider=dw` nothing is completed: zsh would
  replace the whole word, and bash offers nothing after the `=`. A `--provider=dwd` written that way still
  narrows `--network`.
- `--network` offers the networks of the `--provider` before it, else all of them.
- A TAB takes under 0.1 s on a laptop and never contacts a provider. `--help` and `--version` are as fast.
- bash 3.2, which macOS has in `/bin/bash`, is too old.

</details>

## Colour

Output is never coloured: help, errors, log and data, on a terminal, in a pipe or with `FORCE_COLOR`.

<details>
<summary>Two exceptions from other software</summary>

On a terminal, Python 3.13 and later colours the traceback of a bug, and uvicorn the levels of the `restapi` log
lines. [`NO_COLOR`](https://no-color.org) set to a non-empty value turns both off, as in
`NO_COLOR=1 wetterdienst restapi`.

</details>

```{toctree}
:hidden:

Choose what to read <cli/select.md>
Read data <cli/read.md>
Output and files <cli/output.md>
Count and average <cli/counting.md>
Estimate a point <cli/estimates.md>
Explore the data <cli/discover.md>
Warnings, storms and rain <cli/weather.md>
Server, keys and cache <cli/server.md>
```
