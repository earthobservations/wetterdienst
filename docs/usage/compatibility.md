# Compatibility

What you can rely on when you upgrade wetterdienst, surface by surface: what is stable, what may change in a minor
release, what only adds, what counts as breaking, and how a break is announced. If you are moving from an older
release, [Migrating from 0.139.0](migrating.md) has the changes most people meet.

Wetterdienst is 0.x until the 1.0.0 tag, and until then any release may break any surface below; each break is an
entry marked **Breaking** in the [changelog](../changelog.md) that says what to use instead. This page is the promise
that 1.0.0 makes. Where a rule is held by a test the page names it; **not yet held by a test** marks a rule that
is a decision and is not checked by anything, so a reviewer has to catch a violation.

## The version numbers

A release of the package, the version of the REST API, the version of the MCP endpoint and the app each have a number
of their own:

| What | Where you read it | Moves when |
| --- | --- | --- |
| the package (`wetterdienst`) | `wetterdienst --version`, `wetterdienst.__version__`, `version` of `GET /api/version` | every release; from 1.0.0 as [semantic versioning](https://semver.org/) says |
| the REST API | `api_version` of `GET /api/version` and of every `metadata` block, the `X-Wetterdienst-API-Version` header, the `v1` of `/api/v1` | a change a client has to follow; `/api/v2` would be a new set of routes next to `/api/v1` |
| the MCP endpoint | `mcp_path` of `GET /api/version`, the `v1` of `/mcp/v1` | a change of a tool a client has to follow |
| the `metadata` block | `schema_version` of the block | a member it had changes its type or is gone, so that a stored answer can be told from one in a later shape; a new member does not move it |
| the web app | `app/package.json`, its own [changelog](https://github.com/earthobservations/wetterdienst/blob/main/CHANGELOG_APP.md) | its own releases, see [The web app and the image](#the-web-app-and-the-image) |

From 1.0.0, by semantic versioning, a break of a frozen surface is a major version, an addition a minor, a fix a patch.
Some breaks are made in a minor, see [Which release a break takes](#which-release-a-break-takes).

## What each surface promises

| Surface | Frozen from 1.0 | What holds it |
| --- | --- | --- |
| [Python API](#python-api) | the top-level exports, `Wetterdienst`, the requests, the results, `Settings` and `Options`, the exceptions, the metadata enums, the output schemas | snapshot and tests: a change is a diff in the pull request; the Python-surface baseline refuses a name or a signature of the last release that is gone |
| [Command line](#command-line) | commands, options, choices, defaults, the shape of the output, the exit codes 0, 1 and 2 | the `--help` snapshot, the command-line baseline, the parity tests, the exit-code test |
| [REST API](#rest-api) | the `/api/v1` routes, their parameters, the response and problem shapes, the statuses | the OpenAPI snapshot, and a check against the last release that refuses a break, a changed default or a tighter bound |
| [MCP](#mcp) | the names of the tools, their arguments and answers | generated from the REST routes; the names are listed in the docs and tested; the MCP baseline refuses a tool or an argument of the last release that is gone |
| [Parameter names](#parameter-names-units-and-timestamps) | the canonical names and what they mean | the parameter table; a rename is refused with a hint; the parameter baseline refuses a name of the last release that is neither there nor renamed |
| [Provider metadata](#provider-metadata-licence-and-credit-line) | the members of the licence, the attribution and the provider description | the response models |
| [The host](#the-host-settings-environment-extras) | the `WD_*` variables | the names of the settings and options are in the Python snapshot |

<details>
<summary>How the baselines hold the surfaces</summary>

Besides the OpenAPI document, four surfaces are held against what the last release offered: the command line, the Python
surface, the MCP tools and the parameters of every dataset.

`tests/baselines/` has each as that release offered it (`cli.baseline.json`, `surface.baseline.json`,
`mcp.baseline.json`, `parameters.baseline.json`; the comparison of each is the module of the same name), and
`tests/baselines/test_baselines.py` fails when the code no longer offers something the baseline does or asks more of a
call: what a release offered must still be offered, and an addition passes, as for the OpenAPI document.

A break that is meant is named in the `ACCEPTED_BREAKS` of its module with a reason, together with a **Breaking**
changelog entry; an entry that no break is behind any more fails as stale.

A baseline is written only in a release commit, with `uv run poe contracts:baseline` (which writes the OpenAPI one too),
and each says which release it is of (`x-release`), which a test holds to `pyproject.toml`; see [Release
strategy](https://github.com/earthobservations/wetterdienst/blob/main/.github/RELEASE_STRATEGY.md). The baselines are
those of 0.211.0 until the next release.

</details>

## What counts as breaking

One list for every surface. A change of any of these to something a frozen surface offers is breaking:

- removing or renaming a name a caller writes or reads: a function, a method, an argument or keyword, an attribute or
  a field of a result, a column, a command, an option, a path, a query parameter, a member of an answer, a tool, an
  environment variable, a canonical parameter, an enum member (a resolution, a period, a choice of an option);
- changing a type, a dtype, a unit, a default, the place or order of a column, a status code, an exit code, the
  kind of problem an error is, or how a timestamp is to be read (the start or the end of an interval, the zone);
- making an optional argument or parameter required, or adding a required one;
- an exception raised where a value was returned, or a value (an empty frame, a null) where an exception was raised.

Not breaking, and so possible in a minor release:

- adding an optional argument, parameter, option, command, tool, endpoint, member of an answer, column, environment
  variable, enum member (not of `aggregation` or `timestamp_position`, which are closed), exception class below an
  existing one, provider, network, dataset or parameter;
- a new `warnings` code in the `metadata` block and a new problem `type`: a client reads the ones it knows, and the
  `status` of a problem is there for the rest;
- improving a message, a description, a hint, the text of `--help`, the descriptions and instructions of the MCP
  tools, a log line;
- fixing a defect so that the library does what its documentation says.

<details>
<summary>Corrections of a provider's values</summary>

A correction of what a provider's values mean or how they are stamped (a unit, a timestamp that was an hour off, a
parameter that was mapped to the wrong quantity) is marked **Breaking** in the changelog, though no name changes,
because a stored series no longer joins the new one.

It has been announced so every time so far, and from 1.0 it is the rule, with the entry saying what to do with stored
values. It is the exception to the list above: it is made in a minor release, not a major (see below).

Nothing detects a changed value, so a reviewer has to catch a correction that is not marked; it is not held by a test.

</details>

### Which release a break takes

From 1.0.0 a break of a frozen surface takes a **major** release, announced as **Breaking**, with four exceptions that
are made in a minor release, each with a **Breaking** entry.
The four are a correction of data, a source that has ended, a source that restructures and a raised floor of Python.

<details>
<summary>The exceptions in full</summary>

- **A correction of data** (above).

- **An upstream source that has ended**: a provider, a network or a parameter whose source no longer exists, so that
  nothing is left to serve, is removed in a minor release. It is the one exception to "a removal is only in a major
  release" (see [Deprecation](#deprecation)).

- **Following an upstream that restructures**: a provider that splits a dataset, moves a parameter, asks for a new
  credential (as KNMI did) or replaces an endpoint (as NOAA did with `access/` of GHCN-daily) leaves nothing to keep
  serving as it was, though the source has not ended.

  The release follows it in a minor, and its **Breaking** entry says what the provider changed, which names a request
  used to work and what to ask now, and whether the old name is kept as an alias (a rename is, see below) or is gone (a
  new key is configured in [Settings](settings.md)).

- **Raising the floor of Python**, announced one minor release before (see
  [Dependencies and platforms](#dependencies-and-platforms)).

A rename is no break in a minor: the old name keeps working as an alias, with a warning, for at least two minor
releases, and is removed only in a major (see [Parameter names](#parameter-names-units-and-timestamps)). The floor of
a library is no break at all, see [Dependencies and platforms](#dependencies-and-platforms).

</details>

## What is not promised

These may change in a minor or a patch release, with a changelog entry where a caller can notice:

- the internals of a provider, `wetterdienst.util` and names that start with an underscore;
- the texts of errors, warnings and the log, the server's HTML pages and the pixels of an image;
- which parameters a provider adds, or loses because their source has ended;
- the values, which follow the provider's revisions and the hard checks, and the station ids;
- the keys of `fsspec_client_kwargs`;
- whether a slow request is a 504 or an answer in part;
- the keys, columns and notes of the compact format.

<details>
<summary>Each of these in full</summary>

- `wetterdienst.provider.*` internals (the `parser`, `fileindex`, `download` and `values` modules of a provider; not
  the request class a package exports, which is frozen, see [Python API](#python-api)), `wetterdienst.util`, the
  model internals, and every name that starts with an underscore;

- the texts of error messages, hints (`Did you mean`), `detail` of a problem, the `message` of a warning and the log;

- what the server answers at `/`, and the pixels of an image: its format, its size and its data are
  asked for, how it is drawn is not;

- which parameters a provider offers in a dataset: a provider can gain one, and one whose upstream source has ended is
  removed in a minor release, announced as **Breaking** (see [Which release a break takes](#which-release-a-break-takes));
  any other removal is a break;

- the values: by default a reading is what the provider published **less what the hard plausibility checks reject**.

  `range` (the table of `model/plausibility_ranges.py`), `elevation`, `consistency`, `floor` and `limits` are `hard` by
  default (`stuck`, `source`, `step` and `relations`, and every check of a forecast network but `floor` and `limits`,
  are `soft`): a value a hard check finds implausible is null (`floor`: set to 0.0), the number the source wrote stays
  as `rejected:<check>,raw:<number>` in `quality_flags`, and with `drop_nulls=True` (the default, long shape) the row of
  a null is not returned (that of a `floor` is).

  `Options(plausibility="soft")` keeps the value, flagged `suspect:<check>` (see [Settings](settings.md#options) and
  [plausibility checks](../data/plausibility.md)). Widening a range of that table, because a record or a sensor was
  missed, is a fix; tightening one changes what a caller gets and follows the rule for a correction of data (above). A
  provider that revises its data revises the answer;

- the **station ids**: a `station_id` is the provider's own and what it is asked by.

  A provider may renumber, merge or retire a station and the id follows it, so store the id with its `provider`,
  `network` and the date you read it, and find a station again by its position or by `wmo_id`, `wigos_id` or `icao_id`
  (`station_ids`) rather than by an id you kept; a change of a provider's ids is not a break of wetterdienst;

- the keys of `fsspec_client_kwargs` (`WD_FSSPEC_CLIENT_KWARGS`): they are passed through to the HTTP client, today
  aiohttp's (`headers`, `timeout`, `trust_env`, ...), and so they are an escape hatch, not a surface.

  That the setting exists and that a dict given is merged over the defaults is frozen; which keys the client takes is
  not, so a change of the HTTP client that changes them is not a break;

- whether a `values` or `statistics` request that runs out of time is a 504 or an [answer in
  part](restapi/limits.md#an-answer-in-part) (a 200 with the stations read and a `timeout-partial` warning): it depends on the
  timing of the stations, and a client must read `metadata.warnings` before it takes an answer for the whole one (the
  maintainers' decision of 2026-12-09: on by default, not Breaking; the 504 is still what a request that read no station
  gets);

- the compact format (`format=compact`, `to_compact`, see [Compact format](compact.md)): its keys, its columns and the
  text of its notes. The first line names `wetterdienst-compact/1`; a key or a column that is renamed raises the
  version, one that is added does not, and a reader ignores what it does not know.

  The `format` value `compact` itself, and that `values`, `stations`, `interpolate`, `summarize`, `providers` and
  `history` answer it, are promised.

</details>

## Python API

The frozen surface is the one a script is written against:

- the top-level exports, `Wetterdienst` and the request classes with their import path;
- the results, their output schemas, `Settings` and `Options`;
- the exceptions and the metadata enums.

<details>
<summary>Each of these in full</summary>

- **the top-level exports**, `wetterdienst.__all__`: `Wetterdienst`, `Settings`, `Options`, `Period`, `Resolution`,
  `Info`, `Author`, `WetterdienstError` and its kinds `RequestError`, `NotFoundError`, `ConfigurationError`,
  `UpstreamError` and `ExportRefusedError`, `__appname__` and `__version__`;

- **`Wetterdienst`** and its methods (`resolve`, `resolve_standalone`, `discover`, `get_provider_names`,
  `get_network_names`, `is_standalone`, `is_configured`, `is_valid`), the request class each network resolves to, and
  its constructor arguments, and `TimeseriesRequest` and its public methods.

  Every argument of a request is keyword-only (`parameters`, `start`, `end` and the fields a provider adds, such as
  `issue`), so that a provider can add a field without moving one; a call that passes one by position is a `TypeError`.

  In a public method what the call is about is positional and its options are keyword-only:
  `filter_by_station_id("01048")`, `filter_by_name("Dresden", rank=3)`, `filter_by_rank((51.0, 13.7), 5)`,
  `filter_by_distance((51.0, 13.7), 20, unit="km")`, `filter_by_bbox(left=..., bottom=..., right=..., top=...)`,
  `interpolate((51.0, 13.7), elevation=120)`, `to_target("sqlite:///x.db", if_exists="append")`.

  A name that starts with an underscore is private, whatever the class: `_filter_by_name`, `_convert_timestamps` and the
  class attributes a provider sets (`_stations_have_positions`, `_datasets_without_positions`,
  `_datasets_without_names`, `_station_list_bounds_hold`, `_station_list_bounds_note`) are the library's own;

- **the import path of a request class**: the package of its network exports it under its name
  (`from wetterdienst.provider.dwd.observation import DwdObservationRequest`), which `Wetterdienst.resolve` is the
  other way to. The `api.py`, `values.py` and the other modules behind it are not frozen;

- **the results**, `StationsResult`, `ValuesResult`, `InterpolatedValuesResult`, `SummarizedValuesResult` and
  `HistoryResult`: their fields, their public methods and the signatures the [guide](python-api/results.md) shows. A
  result is frozen, built by keyword only, compares by what it holds and is unhashable; what the library keeps for
  itself (`_df_all`, `_stations_filter`, `_rank`) is private.

  Its `warnings` (the list of `{"code", "message"}` the request told, [Warning codes](warnings.md)) is a field and is
  not compared; the `metadata` block that `with_metadata=True` adds to `to_dict`, `to_json` and
  `to_ogc_feature_collection` is the block of the REST API, with the frozen members of [the `metadata`
  block](restapi/answers.md).

  The `FormattableResult` protocol is frozen with them: `to_dict`, `to_json` and `to_format`, which each of the five
  satisfies.

  The alerts result of `dwd/alerts` (`DwdWeatherAlertResult`) satisfies the protocol today but, like the radar result
  (which does not), is outside the frozen results: its methods, its fields and what it writes may change in a minor
  release, announced in the changelog;

- **the output schemas**: the columns, their dtypes and their order in the frame of the stations (`STATIONS_SCHEMA`),
  of the long and the wide values (`LONG_SCHEMA`, `WIDE_SCHEMA`), and of an interpolated and a summarized result.
  A column of its own that a provider adds to its stations frame is an addition;

- **`Settings` and `Options`**: the names of their fields, which are the `WD_*` and `WD_TS_*` variables;

- **the exceptions**: `wetterdienst.exceptions`, each class with the kind it belongs to and the built-in classes it
  keeps (`ValueError`, `OSError`, ...), so that an `except` written against one keeps catching it;

- **the metadata enums**, `Period` and `Resolution`: their members and values.

</details>

<details>
<summary>What holds it, and what is not yet held</summary>

What holds it: `tests/public_surface.snapshot.json` (the exports, the members of the enums, the field names of
`Settings` and `Options`, the signatures of `Wetterdienst`, `TimeseriesRequest` and the constructor of each request, and
the import path of each request class), `tests/model/test_results.py` (the results), `tests/test_exceptions.py` (the
exceptions), `tests/model/test_output_schema.py` (the schemas) and `tests/typed_caller.py` (the types a checker makes of
a script, built against the wheel).

A change to any of them is a change to a committed file in the same pull request, where it shows as a diff. `uv run poe
surface:snapshot` writes the first one anew.

The snapshot shows a change and does not refuse one, so `tests/baselines/surface.baseline.json` is the same surface as
the last release offered it, and `tests/baselines/test_baselines.py` refuses what the code no longer offers: an export,
a member of `Period` or `Resolution` (or one with another value), a field of `Settings` or `Options`, a method of
`Wetterdienst` or `TimeseriesRequest`, a network, a request class that its package no longer exports, and a signature
that a call written against the old one no longer fits (a parameter that is gone, became required or keyword-only,
changed its default, was reordered, or was inserted before one that a call passes by position; a new optional parameter
after the others passes).

The constructor of a network whose extra is not installed is compared by the name of its network only.

Not yet held by a test: against the last release, the results, the exceptions and the output schemas (each is held as it
is now, by the tests above, and not compared with what the release had); the methods of the reader that
`stations.values()` returns (`all`, `query`, `statistics`, `to_target`, which the guide shows: they are frozen; what
builds the reader is not, so its constructor, its fields `_sr` and `_unit_converter` and `_from_stations` are private,
and `stations.values()` is the way to get one); and the defaults and the allowed values of the settings and the options,
of which the baseline has the names.

</details>

## Command line

The command line is a client of the same functions as the REST API: it renders a result through the same code, so the
same request gives the same output, and the options are the parameters of the REST API.

| Frozen | Not frozen |
| --- | --- |
| commands, options, choices and defaults | the prose of `--help` and its examples |
| the output: JSON, GeoJSON, NDJSON, CSV | which warnings go to stderr, and their wording |
| the exit codes `0`, `1` and `2` | the layout of the help and of the progress bar |
| `-q`, `NO_COLOR` and the `WD_*` variables | shell completion |

<details>
<summary>The frozen parts in full</summary>

- **Commands and options**: `alerts`, `auth`, `cache`, `coverage`, `fields`, `glossary`, `history`, `info`,
  `interpolate`, `issues`, `kostra`, `providers`, `radar`, `restapi`, `station-ids`, `stations`, `statistics`,
  `storm-cells`, `summarize` and `values`, with their options, the choices of an option and its default.
  `tests/ui/cli/help.snapshot.txt` is the `--help` of every command; `uv run poe cli:snapshot` writes it anew after an
  intended change.

  `tests/baselines/cli.baseline.json` is every command and every spelling of every option as the last release offered it
  (see below).

- **The spelling**: an option is the REST query parameter and the MCP argument of the same request with hyphens for
  underscores (`--name-threshold` is `name_threshold`), a list is plural and comma-separated. A test holds every
  parameter of every request to that (`tests/ui/test_surface_parity.py`).

- **The output**: the JSON, GeoJSON, NDJSON and CSV a command writes are what the REST API answers, `metadata` block
  included, and the data goes to stdout and the sentences to stderr. An empty result is an answer.

- **Exit codes**: `0` an answer (empty or not), `1` a failure that is not the request's to rephrase, `2` a request that
  cannot be served as phrased. No command has another code, and the three are frozen; a code of its own for an upstream
  failure would be a break.

  The table is on the [command line page](cli.md#exit-codes), and `tests/ui/test_exit_codes.py` holds every explicit
  exit to the status the REST API answers the same failure with.

- **The log**: `-q`, `--quiet` (every command that has `--debug`, but `restapi`) writes the errors and the warnings
  about the answer (those that are also in its `metadata.warnings`) and `Nothing was written to --target.` to stderr,
  and no progress or other log line, and changes nothing else: stdout and the exit code are those of the command without
  it, and an error is still written.

  It is a usage error with `-v` or `--debug`. In a terminal, no option shows a progress bar with warnings and errors in
  place of the log lines; how the bar looks is not frozen. See [Logging](cli.md#logging).

- **Colour**: the command line writes none of its own, and `NO_COLOR` (set, not empty) turns off what Python's
  traceback and uvicorn's log would. See [Colour](cli.md#colour).

- **The environment**: the `WD_*` variables of the [settings](settings.md), and `NO_COLOR`.

Not frozen: the prose of `--help` and its examples, the sentences on stderr (which warnings are written, not that
errors are), how click lays out its help, and shell completion: what it offers is a convenience, built on click's
own and the registry of providers, and not a contract.

</details>

<details>
<summary>How the baseline holds them</summary>

The help snapshot shows a removed option and does not refuse it, so `tests/baselines/test_baselines.py` holds the
command line to `tests/baselines/cli.baseline.json`: a command, an option or a spelling of one that is gone, a changed
type, `nargs`, `multiple`, flag, environment variable or default, a choice that is gone, a narrower range, an option
that was free text and takes choices now, an option that became required or a new one that is, and any change of the
exit codes (0, 1, 2) fail it; a new command, option, spelling or choice, a wider range and an option that stopped being
required pass.

Not yet held by a test: the shape of each command's output is held where a parity test compares it with the REST
answer and nowhere else, and a command that prints a table for a person (`about`, `info`, `cache`) is not held to a
shape.

</details>

## REST API

The routes are served under `/api/v1`, and `/api` is a hidden alias of the current version: the same routes and
handlers, not deprecated, not in the OpenAPI document, and moving with the next version. A client that must not move
with it uses `/api/v1`. See [Versioning](restapi/versioning.md).

Frozen:

- the routes, methods and `operationId`;
- the query parameters, their defaults and bounds;
- the statuses and the kind of problem each is;
- the shape of the answers, the timestamps and the units;
- the row options of `values` and the `statistics` route.

A client must ignore the members of an answer it does not know.

What may change in a minor release: a new route, an optional query parameter, a member of an answer, an enum member (not
of `aggregation` or `timestamp_position`, which are closed), a problem kind, a warning `code`, a header, a looser bound,
the `max-age` of the routes that send one ([Caching](restapi/caching.md)); the `title`, `detail`, descriptions and
examples of the document, and its `x-wetterdienst-selection` (the groups of exclusive parameters of an operation,
informative: the refusal of a request is what is promised, see [The OpenAPI
document](restapi/versioning.md#the-openapi-document)); and the defaults of the server's limits, which `GET
/api/version` reports.

<details>
<summary>The frozen parts in full</summary>

- the **routes and methods**, with their `operationId` (a change of one is a break, and so is the name of the MCP tool
  that is found by it);

- the **query parameters**: their names, their type, the members of an enum, whether a list is `form` and not
  exploded, which are required, and their defaults and bounds (below);

- the **statuses** a route answers and the **kind of problem** each is (the table of [Errors](restapi/errors.md)): the
  `type` of a problem is what a client branches on and a kind keeps its status.

  Its `code`, where it has one ([the `code` of a problem](restapi/errors.md#the-code-of-a-problem)), names the kind of
  the failure within the type and is not renamed or reused; a new `code` is an addition;

- the **shape of the answers**: the members of the JSON, GeoJSON and NDJSON, their types and which of them are always
  there, in particular the [`metadata` block](restapi/answers.md) of every answer and the members of its
  `provider.license`, `request`, `counts`, `crs` and `warnings`, and the headers the OpenAPI document declares.

  A GeoJSON answer is one `FeatureCollection` of RFC 7946, its `type` first, the `metadata` block a foreign member next
  to `features`, on every surface and in `to_geojson()`; `coverage` and `glossary` answer `{"metadata": ...,
  "resolutions": ...}` and `{"metadata": ..., "parameters": [...]}`, as the other data answers have their rows beside
  the block;

- the **timestamp**: ISO 8601 in UTC, to the microsecond, with its offset, and `format: date-time` on every timestamp
  member of the document (so that a generated client reads a date), in `statistics` as in `values`: its
  `first_timestamp`, `last_timestamp` and `<aggregate>_at` are full stamps.

  The compact text may write a stamp shorter, to the resolution of its table, which is why it is not frozen. The frames
  of `radar` are an exception to the microseconds: the second, with `Z`, which is a valid `date-time` as well;

- the **unit** of a parameter: its `unit` is the unit's name (`degree_celsius`, as `unit_targets` takes it) and
  `unit_symbol` its symbol (`°C`) in every answer that names one, as `glossary` has them (the column headings of the compact text keep the symbol); `unit_type` is
  the quantity (`temperature`). A degree-day sum of `statistics` has its own `units` and `unit_symbols`, by aggregate;

- the **unknown member**: a client must ignore the members of an answer it does not know. The answer schemas of the
  OpenAPI document and of the MCP tools are open (no `additionalProperties: false`), because a member is added in a
  minor release; the server still refuses an unknown member of a request;

- the **row options** of `values` (`filter`, `sort`, `first`, `by`, `max_rows`, `timezone`; [Choose the
  rows](restapi/choose-the-rows.md)): their names, the grammar of their text, the columns each takes, what a group, a
  tie and a missing value are, the order of the answer, and `metadata.search` with its members.

  A column or an operator may be added in a minor release (a name that is none of them is refused with the list, so that
  none is taken by accident); one is not removed or given another meaning. `rows-capped` and `extreme-flagged` are its
  warning codes.

  `window`, `year_start`, `timezone`, `aggregate`, `having`, `per`, `max_missing`, `max_missing_run`, `missing_run`,
  `earliest`, `latest`, `complete` and `rank` are reserved for options that read rows or groups (`timezone` is one of
  `values` and `statistics`): no option, column or parameter is given them for another meaning.

  A parameter's name is a column of `filter` and `sort` ([Parameters as
  columns](restapi/choose-the-rows.md#parameters-as-columns)), so no parameter of any provider is given the name of a
  column or of a reserved word, and `tests/model/test_row_selection_names.py` holds every parameter of every provider to
  it. The grammar is held by `tests/model/test_row_selection.py`, what it chooses by
  `tests/model/test_row_selection_semantics.py`.

- the **statistics route** (`/api/v1/statistics`, the tool `statistics`, `wetterdienst statistics`,
  `values().statistics()`; [Statistics](restapi/statistics.md)): the names of its options and the grammar of their text
  (`aggregate`, `by`, `filter`, `window`, `year_start`, `timezone`, `max_missing`, `max_missing_run`, `having`, `sort`, `first`,
  `per`, `max_rows`), the set of `aggregate` names (`count`, `mean`, `sum`, `min`, `max`, `earliest`, `latest`, `longest_run`,
  `median`, `p1` to `p99`: one may be added in a minor release, none is removed or renamed), the meaning of null and of
  `searched`, `expected`,
  `missing_run`, `complete`, `rank` and `usable` (the thirteen rules of the completeness), the keys of the answer
  (`series`, `first_timestamp`, `last_timestamp`, `over_groups`, `groups`, each aggregate and its `<aggregate>_at`,
  `metadata.search.totals.groups*`), the codes of its warnings (`incomplete-groups`, `gaps-allowed`, `no-values-in-groups`,
  `completeness-unknown`, `ties-not-shown`, `source-flags-unknown`, and `rows-capped`, `extreme-flagged` and `answer-truncated` as for `values`)
  and the status of each refusal (422 for a text, 400 for a request that does not fit its series).

  The texts of its messages, the limits (settings) and the 40,000 characters of a tool's answer are not frozen.
  `by=decade` and `by=season` are kept for later options and are added without a
  change of what is here. `tests/model/test_group_statistics.py` and `tests/model/test_group_statistics_rules.py` hold
  the rules.

</details>

<details>
<summary>How the OpenAPI document is held, and what is not yet held</summary>

`tests/ui/openapi.snapshot.json` is the OpenAPI document as last reviewed, without its `info.version` (`uv run poe
openapi:snapshot` writes it anew), so that every change shows in a diff, and a release leaves it as it is.

`tests/ui/openapi.baseline.json` is the document of the last release, and `tests/ui/test_openapi_baseline.py` fails when
the served document no longer offers something the baseline did: a path, a method, an `operationId`, a parameter and its
type, an enum member of a parameter or a request body, a status, a media type, a header, a member of an answer and its
type, or a request that asks for more.

Additions pass. A break that is meant is named in `ACCEPTED_BREAKS` of `tests/ui/openapi_diff.py` with its reason,
together with a **Breaking** changelog entry; the baseline is refreshed in each release commit and `ACCEPTED_BREAKS`
emptied.

From 1.0.0 a break of `/api/v1` is not made: it is `/api/v2`, and `/api/v1` is served for at least two minor releases
after `/api/v2` appears, announced by the `Deprecation` and `Sunset` headers (see
[Deprecation](restapi/versioning.md#deprecation)). The routes, the problem kinds and the statuses they are answered with
are also held by `tests/ui/test_api_contract.py` and `tests/ui/test_operations.py`.

A request is asked more of when a parameter, or a member of a request body, takes less than it did, and by convention
that is a break: a changed `default` (what an omitted parameter means), a tighter bound (a larger `minimum`, `minLength`
or `minItems`, a smaller `maximum`, `maxLength` or `maxItems`, a bound where there was none), a `pattern` that was added
or changed, and an enum that lost members.

`tests/ui/openapi_diff.py` holds it. A looser bound or no pattern is an addition and passes.

A response is widened when a union gains an alternative (`array` that becomes `array | null`, a member that may now be
`null`), and that is a break like any changed type, since a client generated from the document must handle the new
alternative, where the same alternative of a request is an addition.

A response is narrowed when a union loses one (`number | null` that becomes `number`), and that is not a break, since a
typed client already handles the case that no longer comes. An enum of a response that loses a member is no break
either, where it is one for a request.

A response enum that becomes a free string is a break, a type change for a typed client, while a new enum member stays
allowed in a minor release, also when the document writes it as an alternative of its own.

The two enums of a parameter's `aggregation` and `timestamp_position` are the exception: they are closed and complete at
1.0.0, and a member added to either in an answer after it is a break (`CLOSED_RESPONSE_ENUMS` in
`tests/ui/openapi_diff.py` holds it).

The `format` of a member (`date-time`) is part of its type, so one that is added, changed or taken away is held like a
changed type, of a request and of a response.

Not yet held by a test: the check against the last release does not compare the descriptions and examples of the
document, nor the defaults and bounds of an answer; a change of what an answer means (a unit, a statistic) is for the
changelog; that a break raises `api_version` is not checked; and that `/api/v1` keeps serving for two minor releases
after a `/api/v2` exists is written down and not held by a test.

</details>

## MCP

The endpoint is `/mcp/v1`, and `/mcp` is its alias for the current version, as `/api` is for `/api/v1`. The tools are
the REST routes, generated from them: a tool has the name given in the table of the [MCP page](mcp.md#the-tools), the
arguments are the query parameters of its route with the same names but for those only REST needs (`pretty`, the size
and scale of an image), the skip options of `values` and 12 more options, which no plain request needs (see below), and
the answer is the REST answer, but for the `values`, `stations`, `statistics`, `station_ids`, `kostra`, `glossary`,
`alerts`, `storm_cells`, `interpolate`, `summarize`, `providers` and `coverage` tools, whose `format` defaults to
`compact` where the REST API's is `json` (see below).

- A breaking change of a tool (its name, an argument, the answer) comes with `/mcp/v2`, and `/mcp/v1` keeps serving the
  tools as they were for at least two minor releases, announced in the changelog.
- A new tool, an optional argument and a new member of an answer are not breaking.

<details>
<summary>Arguments, formats and schemas</summary>

- An argument a tool does not take is refused with the names of those it takes, with one exception: `pretty` at any
  value and `width`, `height` and `scale` as `null`, which the tools took until the options that only REST needs were
  dropped from their schemas (GH-4318), are let go by the tools whose routes had them, since they change nothing of a
  data answer.

  A `width`, `height` or `scale` with a value and a `format` the tool does not offer (a chart format among them, which
  the tools no longer offer) are refused, naming the formats the tool answers.

  The same holds for `min_coverage` and `min_coverage_by` of `values` (GH-4471), dropped because models did not use
  them: `null` or the value the server itself uses is let go, any other value is refused with what the server does.

  So do the 11 options that no plain request needs or a kept option covers (GH-4318): `station_end_tolerance_days`,
  `value_limits`, `estimate_nearby_radius` and the modes of the checks `consistency`, `elevation`, `floor`, `limits`,
  `relations`, `source`, `step` and `stuck` (`plausibility_<check>`; `plausibility` and `plausibility_range` of `values`
  stay; the `statistics` tool keeps `plausibility` alone of them and treats `plausibility_range` like the others).

  The `values` tool answers `compact` where a call gives no `format` (GH-4445), and so do the `providers` tool and the
  `stations`, `statistics`, `interpolate`, `summarize` and `coverage` tools (GH-4513), the `station_ids`, `kostra`,
  `glossary`, `alerts`, `storm_cells` and `issues` tools (GH-4622) and the `history` tool (GH-4622), whose answer is
  also cut to 40,000 characters now, in both formats, a section at a time (that of `glossary` too, after whole entries;
  that of `storm_cells` in every format, by whole cells, the most severe first); `format=json` gives the JSON (of
  `stations`, `statistics`, `station_ids`, `kostra`, `alerts`, `storm_cells`, `history`, `issues`, `interpolate`,
  `summarize` and `coverage` as `{"result": {...}}`, of `glossary` as `{"result": [...]}`), and the REST API, the
  command line and Python keep `json`.

  Those changes are breaks of `/mcp/v1` made before 1.0.0, **Breaking** in the changelog; after 1.0.0 they would be
  `/mcp/v2`.

  The baseline of `tests/baselines/mcp.py` records the input schemas of the tools and not their answers, so a default
  format is named in its `ACCEPTED_BREAKS` only until the baseline is the release that has it (`stations`, `statistics`,
  `interpolate` and `summarize` since GH-4513, `station_ids`, `kostra`, `alerts` and `storm_cells` since GH-4622,
  `values` since 0.201.0; `coverage`, `glossary`, `history` and `issues` have no entry, their `format` argument being
  new, an addition): the format of an answer is documented as not frozen in [Compact format](compact.md).
- The input schemas write an optional argument as its plain type (`"type": "number"`), not as `anyOf` of the type and
  `null` (GH-4318; **Breaking** in the changelog, a break of `/mcp/v1` made before 1.0.0, in 0.204.0): the server still
  answers a `null` as a missing argument, but a client that validates its arguments against the schema refuses an
  explicit `null` before the call, so it leaves the argument out.

  The baseline of `tests/baselines/mcp.py` records the schemas, so the break was named in its `ACCEPTED_BREAKS` until
  the baseline was the release that has it.

- The descriptions of the tools and the instructions the server gives are written for agents and are improved without
  a new version.

- The endpoint is stateless: it keeps no session. `initialize` returns an `Mcp-Session-Id` that is neither stored nor
  checked.

</details>

<details>
<summary>How the tools are held</summary>

The generation from the routes means the baseline check of the OpenAPI document covers the arguments and answers of the
tools. The 15 names of the tools (`_TOOL_NAMES` in `ui/mcp.py`) are held to the list on the MCP page by
`tests/test_docs.py`, and `tests/ui/test_restapi.py` calls every tool of that list.

`tests/baselines/mcp.baseline.json` is the input schema of every tool as the last release offered it (types, enum
members, defaults, bounds and which arguments are required; not titles and descriptions), and
`tests/baselines/test_baselines.py` fails when a tool or an argument is gone, a type changed, an argument became
required, a default changed, a bound tightened or a pattern was added, by the rules of the OpenAPI check above.

The schemas depend on the versions of FastAPI, pydantic and FastMCP, so they are compared where those are the locked
ones.

</details>

## Parameter names, units and timestamps

A canonical parameter name (`temperature_air_2m`, `wind_speed_mean`, `precipitation_amount`) is one row of the
parameter table (`wetterdienst.metadata.parameter_table`), which every provider's metadata is tested against. It means
one quantity, in one unit type, with the statistic its name says (see [The statistic in a name](../data/parameters.md#the-statistic-in-a-name)),
whoever reports it. Frozen: a name that was released keeps meaning what it meant.

| What changes | Rule |
| --- | --- |
| a rename until 1.0 | the old name is refused, and the error names the new one |
| a rename from 1.0 | the old name works as an alias, with a warning |
| a removed name | refused; `on_unknown="warn"` drops it instead |
| a unit or a timestamp | breaking |

<details>
<summary>The rules in full</summary>

- **Until 1.0 a rename is a hard break, with a hint.** The old name is not an alias.

  A request, a filter, a wide column name and an `estimate_radius` key that spells it is refused with an error that
  names the new one (`'wind_speed' was renamed to 'wind_speed_mean' in this dataset`), from the tables of
  `wetterdienst.metadata.renamed`: `RENAMED_PARAMETERS` and `RENAMED_PARAMETERS_IN_DATASET` for the parameters,
  `RENAMED_COLUMNS` for frame columns, `RENAMED_RESOLUTIONS`, `RENAMED_ARGUMENTS` and `RENAMED_RESULT_MEMBERS`, and the
  request parameters of the REST API, the command line and the MCP tools.

  `tests/metadata/test_renamed.py` holds each entry to pointing from a name that is gone to one that exists, and
  `tests/metadata/test_gone_since_0_139_0.py` holds each parameter of 0.139.0 that is gone to a refusal that names its
  replacement, to a listed removal, or to a name the source itself uses, which still selects its row.

- **From 1.0 a rename keeps the old name as an alias.** The old name still works, with a warning that names the new one,
  the release that renamed it and the major release that may remove it, for at least two minor releases, and is removed
  only in a major release.

  The hints above stay for the names that are already gone: they are not aliases and are not brought back.

  An alias is declared in `wetterdienst.metadata.aliases` (`PARAMETER_ALIASES_IN_DATASET`, and `PARAMETER_ALIASES` for a
  name that is gone from every dataset) with the new name, the release and day of the rename and the release that may
  end it, and is taken wherever a parameter name is: in `parameters` of a request over Python, the command line, REST
  and MCP, as an item or an attribute of a dataset, in a SQL filter and in a wide column (`<dataset>_<name>` and its
  `_quality_flags` too), and, for an alias of every dataset, in `glossary` and as a key of `estimate_radius` (a radius
  given under both the old and the new name is refused).

  The SQL filter takes the alias in the wide shape only, where the parameter is a column; in the long shape the
  parameter is a value of the `parameter` column, and a clause `parameter = 'old'` selects nothing, without a warning,
  so filter on the new name.

  It resolves to the new name, so the answer holds the new name only, and each use is a `DeprecationWarning`, a
  `deprecated-parameter` warning in the `metadata` block and, over REST, the `Deprecation` header (see
  [Deprecation](#deprecation)).

  The entry also stays a rename for the hints, so that when the alias ends it moves into the tables of
  `wetterdienst.metadata.renamed` and the name is refused with its hint, as the names of 0.x are. No alias is declared
  today: the first rename after 1.0.0 declares the first one.

- **A name that is removed** because the provider no longer publishes it, or never did, is refused as any name the
  provider does not have; the request is refused whole, naming each unknown parameter, and `on_unknown="warn"` asks
  for the older behaviour of dropping it with a warning.

- **Units** are those of the quantity (see [Units](units.md)); a change of one is breaking, and the correction of a
  wrong one is announced as such in a minor release (see [Which release a break takes](#which-release-a-break-takes)).

- **Timestamps** mean what [Time reference](../data/time_reference.md) says for each provider and resolution; a change
  of the stamp is breaking, and so is a correction of a wrong one, in a minor release.

- **`aggregation` and `timestamp_position`** of a parameter (`coverage`, the `metadata` block of every answer that has
  one, and `glossary`, which has the `aggregation` only) say what the value is relative to its interval and where its
  timestamp sits in it, and `null` means not stated.

  A `null` that becomes a value is an addition, and a value that changes is a correction, Breaking in a minor release,
  as a stamp is. The two enums are closed at 1.0.0.

- **Quality flags** are one string, `quality_flags`, of comma-separated tokens: the source's flag plain, further kinds
  as `kind:code`, the text of a missing value as the last token `raw:<text>`. What a code means is the provider's.

</details>

<details>
<summary>How they are held</summary>

`tests/baselines/parameters.baseline.json` is every provider, network, resolution, dataset and parameter name as the
last release offered it, with the tables of renames of that release, and `tests/baselines/test_baselines.py` fails when
a name is gone: a provider, network, resolution or dataset (a resolution in `RENAMED_RESOLUTIONS` excepted), a parameter
that is neither in its dataset any more nor renamed, through the tables and as many times as it was renamed since, to
one that is, and an entry of the rename tables that was there.

A new name or rename passes. A parameter removed because its upstream source has ended is named in `ACCEPTED_BREAKS` of
`tests/baselines/parameters.py`.

The alias is held by `tests/metadata/test_aliases.py`, with an alias declared in the test, since none is declared yet:
it is taken by every surface above and resolves to the new name, a name that is no alias is refused as before, and each
declaration is checked (`check_alias`): from 1.0.0, ending in a major release after the one that renamed it.

The baseline carries the aliases of the last release, and one that is gone is a break named in `ACCEPTED_BREAKS` with
the release it was to end in, which is where a removal in a major release is made.

Not held by a test: that two minor releases lie between the rename and the end of an alias (the releases between are not
known when the removal is made, so a reviewer counts them from the changelog), and a removal of a name that is not an
alias (the baseline counts a renamed name as kept, and does not know how long ago it was renamed).

</details>

## Provider metadata, licence and credit line

Every answer says where the data comes from and under what terms (`metadata.provider`, and `GET /api/providers`):
`license` with `spdx_id`, `name` and `url`, `attribution`, `copyright`, the names and the country of the provider
(`country_code` is null for a provider of several countries), and, beside `provider` in the block, `processing_note`.
The members are frozen with the answer's model.

<details>
<summary>The members and their values</summary>

The values are what the provider states, taken from its own terms: they change when a provider changes its terms or the
library reads them more closely, which is a fix and not a break; `spdx_id` is null where the terms have none (ECCC,
AEMET, IPMA, NWS), and `license` is null only where a provider states no terms that could be read, which is then named
with its reason in `LICENSE_NOT_STATED` of `tests/ui/test_response_metadata.py` (empty today).

The licence of the data is the provider's, not wetterdienst's. `processing_note` was added as a member (an addition,
after 0.183.0): one fixed text for every answer that holds provider data, longer by a sentence for an answer of
`interpolate` and `summarize`. Its wording may be improved, which is a fix; that an answer carries it is not changed.

ECCC's `license` and `attribution` changed once, to the licence of the data server it is read from (a correction). Every
provider's terms are listed on [licences and credit lines](../data/provider/licenses.md).

`GET /api/providers` gives each network an `extent` (`scope`, `continents`, `country_codes`, `bbox`: where its stations
are, see [Extent](restapi/providers.md#extent)); `GET /api/coverage` gives, of one network, the extent of each dataset.
They are additive members (added after 0.175.0).

Their values are what the station lists show: they change when a list does (a network that reaches a new territory),
which is a fix and not a break. `country_codes` is absent from an answer for a national or a country-less network.

Of the members above, `attribution` is the credit line to cite, and `copyright` is the rights holder's notice, shown for
information (DWD's `attribution` is "Source: Deutscher Wetterdienst", its `copyright` "© Deutscher Wetterdienst (DWD),
Climate Data Center (CDC)"); the descriptions in the OpenAPI document, the MCP tools and `--help` say so, and the values
are unchanged.

`GET /api/providers` is the overview (who has which network, and whether each is `configured`) and `GET /api/coverage`
the detail of one network (its resolutions, datasets and parameters, with `provider` and `network` required): the
resolutions and datasets are not in `providers`, and `coverage` without a provider and network is refused with an error
that names `providers`, both made before 1.0.0 so that 1.0.0 has this shape (see [Migrating](migrating.md#rest-api)).

</details>

<details>
<summary>The date the source states</summary>

The date the source states for the data of an answer is `metadata.data_updated_at` (and the
`X-Wetterdienst-Data-Updated-At` header, `data_updated_at` of the values results and of their `metadata` with
`with_metadata=True`, of a `RadarResult` and of a `DwdWeatherAlertResult`): `null` where the source states none or the
library does not read it for the network.

It was added as a member of the block, which is an addition and leaves `schema_version` at `"1"`: that moves only when a
member the block had changes or is gone.

What the date is depends on the network and is told in [the answer](restapi/answers.md): the `Last-Modified` of the
files read for a network that serves dated files, the model run for a forecast, the newest `sent` for the warnings.

A network gaining a date is an addition, as is a network that has no date today getting one; the kind of date a network
gives (file, run, `sent`) does not change, and a date that was wrong is a fix. A network that states no date is named
with its reason in `DATA_UPDATED_NOT_STATED` of `tests/ui/test_response_metadata.py`.

</details>

## The host: settings, environment, extras

The names of the `Settings` and `Options` fields are frozen, and so are the `WD_*` and `WD_TS_*` variables they read.
Adding a setting is an addition. The optional extras (`[export]`, `[mcp]`, ...) keep their names; what each installs is not promised
beyond what its feature needs. The environment variables, defaults and bounds are in [Settings](settings.md).

## The web app and the image

The web app is released on its own, as `app-v0.x` with a changelog of its own (`CHANGELOG_APP.md`). It is not part of
the 1.0 promise and is not given one: its number stays 0.x. It is a client of the REST API and is paired with a
backend, as the [app page](../web-app/run-your-own.md) says: run versions of the two that were released together, because an app that is
older than its backend can fail on a request the backend has since changed, and a newer one on a route the older
backend lacks. A release of the app that needs a backend change is cut after the backend release that has it.

The Docker image is versioned with the backend. Its default port (7890), the user it runs as and the place of its
cache are in the [Docker page](docker.md); changes to them have been announced as **Breaking**, and are not yet held
by a test.

## Deprecation

One rule for every surface: what is deprecated keeps working for **at least two minor releases** before it is removed,
and it is announced in the changelog under **Deprecated** when it is deprecated, with what to use instead. A removal
is a **Breaking** entry, and from 1.0 it is made only in a major release. How the deprecation shows depends on the
surface:

| Surface | How a deprecated thing tells you |
| --- | --- |
| Python | a `DeprecationWarning` that names the replacement |
| command line | click's `(DEPRECATED: ...)` in the help, and a warning on stderr when it is used; stdout stays what it was |
| REST | `deprecated` in the OpenAPI document, a `Deprecation` header ([RFC 9745](https://www.rfc-editor.org/info/rfc9745/)) on every response that uses it, a `Sunset` header ([RFC 8594](https://www.rfc-editor.org/info/rfc8594/)) where a date is set, a `Link` with `rel="deprecation"`, and a `deprecated-parameter` warning in `metadata` for a parameter; see [Deprecation](restapi/versioning.md#deprecation) |
| MCP | the endpoint of the old version keeps serving for at least two minor releases after the next one appears |

% A table "Deprecated today" (What | Since | Use instead | Removed) goes here while something is deprecated.
% With no row it is no table: a table of a header row alone is a table of nothing, which no reader can use.
Deprecated today: the [old option names](settings.md#renamed-options) on the REST API, since 0.211.0, removed in 1.0.0.
The deprecations before were removed after more than two minor releases:
the `ts_*` settings (deprecated in 0.148.0, removed in 0.160.0), `use_nearby_station_distance` of `summarize`
(deprecated in 0.140.0, removed in 0.158.0), `Wetterdienst(provider, network)` (deprecated in 0.156.0) and
`wetterdienst stripes values` (deprecated in 0.159.0), the last two announced for removal in 1.0.0 and removed
in 0.173.0, earlier than announced.

`Wetterdienst(provider, network)` is a `TypeError` that names `Wetterdienst.resolve`, and `wetterdienst stripes values`
is "No such command".

<details>
<summary>Names never reused, the one exception, and what is not yet held</summary>

The name `stripes values` is **never reused** for other output, and since the climate stripes left the backend (in
0.195.0, GH-4258: the web app draws them itself) the same holds for the whole `stripes` group of the command line, the
`/stripes/...` routes of the REST API and the `stripes_...` tools of MCP: a command, route or tool of that name that
does something else would get another name, as an addition.

Removal is a **Breaking** change, and so a major version from 1.0, with one exception: a provider, a network or a
parameter whose upstream source has ended is removed in a minor release, announced as **Breaking** (see [Which release a
break takes](#which-release-a-break-takes)).

Not yet held by a test: the two minor releases (the code has the mechanism for REST, `ui/deprecation.py`, and a test of
it, but nothing checks the length of a period or that a removal had a deprecation), that every `DeprecationWarning`
names a removal version, and that a removal after 1.0 is in a major release.

The mechanism states the rule and does not enforce it.

</details>

## How a break is announced

1. The changelog entry, a file of `changelog.d/` until the release puts it into `CHANGELOG.md`, marked **Breaking**, says what changed, what it
   means for a caller, what to use instead, and ends with the issue as `(GH-####)`. The
   [migration page](migrating.md) gets a row or a line only
   where many people meet the break.
2. A break of the OpenAPI document is named in `ACCEPTED_BREAKS` with its reason until the next release.
3. The release notes of the GitHub release say which breaking changes need action.
4. A rename is refused by the old name with an error that names the new one, where the old name cannot be kept
   (until 1.0; after it the old name is an alias with a warning, see
   [Parameter names](#parameter-names-units-and-timestamps)).
5. A deprecation is announced when it starts, see above.

Not yet held by a test: that a break has a **Breaking** entry, and that the entry says what to use instead.

## Dependencies and platforms

The supported Python is `>=3.11` (`requires-python`), and the dependency ranges are those of `pyproject.toml`.

- **The floor of Python is a promise.** Raising it is a break, announced as **Breaking** in the changelog (Python 3.10
  was dropped in 0.145.0, **Breaking**), and pip on an older Python keeps resolving the last release that supports it.

  From 1.0 it is made in a **minor** release, not a major, with a **Breaking** entry, and is announced one minor release
  before: the changelog of that release says under **Deprecated** which Python is dropped and in which release.

  The reason is that a major release is kept for the surface a caller writes against, and a caller on the old Python is
  not left without a release: pip keeps resolving the last one that supports it. Nothing detects a raised floor
  (`requires-python`) that was not announced; a reviewer does.

- **The floor of a library is not.** Raising it is a **Changed** entry and not **Breaking** (polars was raised from 1.15
  to 1.43 in 0.132.0, not marked), because what a caller writes does not change, only what the resolver may install.

Marking them the same way every time is a convention, and neither is held by a test.
