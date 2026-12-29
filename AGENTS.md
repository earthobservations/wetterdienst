# AGENTS.md

Guidance for coding agents (Claude Code reads it through `CLAUDE.md`, which stays the single line `@AGENTS.md`).

**When this file and the code disagree, the code is right: follow it, and say in your reply which sentence here is wrong.**

This file holds what the code cannot tell you. Behaviour lives where it is implemented: module and function docstrings,
`docs/` (`docs/contribution/architecture.md` explains the layers), and the tests that hold it. Read those, and when you
change behaviour, update them. Do not add behaviour prose here.

## Project

Wetterdienst gives unified access to weather and climate data from many national providers
(`src/wetterdienst/provider/`; `uv run wetterdienst providers` lists them). polars is the dataframe library throughout.
`provider/eumetnet/opera` is no provider: it lists the OPERA radar sites for `dwd/radar` and the `radar` command, has no
request class, and is not in the registry.

## Commands

```bash
# Python backend (`uv sync --all-extras`; the maintainer's Mac needs UV_PYTHON=3.13)
uv run poe test                  # full suite, remote tests included (parallel + cflake)
uv run poe "test:offline"        # the offline selection on its own; use it for a new test
uv run poe "test:parallel"       # parallel only
uv run poe format                # ruff format + lint --fix, before every commit
uv run poe lint                  # check only
uv run poe typecheck             # ty; `typecheck:installed` checks tests/typed_caller.py against the built wheel
uv run poe unused                # deptry
uv run poe "docs:generate"       # the generated docs pages (git-ignored .docs-generated/)
uv run pytest tests/provider/dwd/observation/test_api_data.py -vvv   # one file; -k for one test

# App (`cd app`, Nuxt 4 / Vue 3, pnpm)
pnpm install && pnpm dev         # dev server on port 4000
pnpm lint && pnpm typecheck && pnpm test:ci
E2E_BROWSER=chrome pnpm test:e2e # Firefox does not start on the maintainer's Mac; `pnpm test:a11y` on request only

# Run it
uv run wetterdienst restapi --listen 127.0.0.1:7890
docker compose --profile full up # or `backend` (7890) / `app` (4000)
```

## Layers

- Flow: `Wetterdienst` registry (`api.py`) resolves provider and network to a `TimeseriesRequest` (`model/request.py`)
  that gives a `StationsResult`, whose `values()` is the reader (`TimeseriesValues`, `model/values.py`) that gives a
  `ValuesResult` (`model/result.py`). A
  provider implements the hooks of its request and values classes (`provider/<provider>/[<network>/]`: `api.py`,
  `metadata.py`, ...) and the core does the rest (shaping, units, windows, flags, warnings). `core/` has the
  interpolation and summary, `io/` the export, the charts and the compact text.
- Metadata is a nested dict per provider turned into pydantic models by `build_metadata_model()`; copy an existing
  `metadata.py` before writing a new one. Shared enums are in `metadata/`.
- All HTTP goes through `util/network.py` (fsspec, TTL cache, retries); a provider never makes its own client. Its
  failures are `NoInternetError`, `DownloadError` and `ProviderRateLimitError`: a provider that skips a failed file or
  answers from the files that arrived raises a 429 first, and one that reads `file.content` itself raises
  `NoInternetError` rather than answer an empty frame.
- `Settings` (`settings.py`, `WD_*`) is the host's: cache, network client, credentials, server limits. `Options`
  (`options.py`, `WD_TS_*`) is a request's, passed as `options=`. A per-request switch is an `Options` field.
- Surfaces: `ui/core.py` holds the request models and `get_*` functions the surfaces share; `ui/cli.py` (click),
  `ui/restapi.py` (FastAPI, `/api/v1` and the alias `/api`) and `ui/mcp.py` (tools generated from the REST OpenAPI
  document, so a REST change is a tool change; answers cut by `ui/budget.py`) sit on it. The compact text
  (`io/compact.py`, `docs/usage/compact.md`) is the MCP default format. `app/` is a Nuxt app (`ssr: true`: content pages
  are rendered on the server, each tool runs in `<ClientOnly>`; see `docs/contribution/architecture.md`) that calls the
  REST API (`NUXT_API_BASE`); its types are generated from `tests/ui/openapi.snapshot.json`.
- CLI start-up: `--help`, `--version` and completion must stay fast. `import wetterdienst`, `wetterdienst.api` and
  `ui/cli.py` import no polars, pydantic or provider at top level: a command imports what it uses as its first act, and
  `Settings` and `Options` are read lazily. `tests/ui/cli/test_cli_imports.py` names what must stay out.

## Adding or changing a provider

Copy an existing provider; the steps are in `docs/contribution/services.md`. The tests fail until you have:

- `metadata.py` with `extent` (`scope`, `continents` by hand, `country_codes` for a regional network, `bbox`; a national
  network that has a `COUNTRY_BBOX` has that box), `license` (SPDX id or null, name, URL of the terms the provider
  states) and `attribution`. A provider with no stated terms declares `"license": None` and is named with the reason in
  `LICENSE_NOT_STATED` of `tests/ui/test_response_metadata.py`.
- `station_id_list` in the metadata if the station list fills `wmo_id`, `wigos_id` or `icao_id`
  (`tests/metadata/test_station_id_list.py`, `docs/usage/station_ids.md`).
- The source's missing-value sentinel (`-999`, `99.9`, `---`) mapped to null in the reader, before the unit conversion,
  with `null_sentinels` (`model/quality_flags.py`), which keeps the source's text as the last token of
  `quality_flags` (`raw:-999`).
- A stub of the station catalogue (`tests/provider/station_catalogue_stubs.py`), a stub of the values with each `raw:`
  token named in `tokens` (`tests/provider/value_stubs.py`, or the network and the reason in `NO_STUB`), and a frame
  snapshot entry (below).
- Values that sit in the range table of `model/plausibility_ranges.py` (`tests/provider/physical_ranges.py` holds a
  provider test to it; `@pytest.mark.synthetic_values` for a test that serves numbers that are no readings, which also needs
  `Options(plausibility="soft")` where the test wants them returned). A value
  that looks like data (99.9 % humidity, 0 for "not measured") is caught only by reading the source's documentation:
  quote it in the stub.
- A provider page under `docs/data/provider/` and an entry in the overview (`tests/test_docs.py`); the table of
  `docs/data/provider/licenses.md` is built from the licence fields.

## Tests

- Markers: `remote` (needs internet; remote tests run by default locally, skip with `-m "not remote"`), `slow`, `sql`
  (DuckDB, the `sql` extra), `explorer`, `cflake` (flaky under concurrency), `synthetic_values`.
- Offline is enforced: `tests/conftest.py` refuses non-local names and addresses for every test not marked `remote`, so
  a test that reaches upstream needs the marker or a rewrite that does without the network. Check a new test with
  `uv run poe "test:offline"`, not `poe test`: the remote tests warm the cache and the connection an unmarked test
  would then be served from.
- A test not marked `remote`, `slow` or `explorer` that runs 300 s is failed as hung (`_fail_if_hung`); a `remote` test
  has a limit of its own (`_REMOTE_TIME_LIMIT`, `@pytest.mark.time_limit`). A `ProviderRateLimitError` is never rerun.

## Snapshots and baselines

A contract is held by a committed file and a test; after an intended change regenerate it in the same PR and read the
diff.

| After | Run |
| --- | --- |
| a REST, CLI or Python-surface change | `uv run poe "contracts:snapshot"`; for REST also `cd app && pnpm typecheck` (types are generated from the OpenAPI snapshot, so a change the app does not follow fails there) |
| a new offline provider test or fixture, or a change to the core that alters the frames it hands out | `uv run poe "frames:snapshot"` (`tests/provider/frames.snapshot.json`); a refactor must leave its diff empty |
| an intended change of a name, unit or order in a table generated into a provider page | `uv run poe "metadata:snapshot"` (`tests/metadata/generated_tables.snapshot.json`; also part of `contracts:snapshot`) |
| renaming, removing or bringing back a parameter of 0.139.0 | `uv run poe "renames:baseline"` (add a removed name to `REMOVED`) |
| a REST parameter or CLI option of 0.139.0 renamed | the old name goes in `OLD_NAMES_OF_ROUTE` / `RENAMED_REQUEST_PARAMETERS` of `ui/core.py`, which `tests/ui/test_renamed_routes.py` holds to `tests/ui/routes_0_139_0.json` (`uv run poe "routes:baseline"` rebuilds that file from the tag; rarely needed) |
| a release only | `uv run poe "contracts:baseline"`, in the release commit (`.github/RELEASE_STRATEGY.md`) |

## Changelog

One file per change, `changelog.d/backend/<issue>.<category>.md` or `changelog.d/app/...` (`changelog.d/README.md`), not
an edit of `CHANGELOG.md` or `CHANGELOG_APP.md`: a release puts the files into those. Record what a caller can observe:
behaviour, API, dependencies, security, and docs that stated a wrong fact; not tests, test helpers or docs notation.
Say what changed and what it means for a caller, then `(GH-####)`; a breaking change also says what to do instead. Wrap
at 100 columns and keep it to a few lines; the reasoning belongs in the commit body.

## Conventions

- Ruff formats and lints (line length 120); `ty` checks types. Run `uv run poe format` before committing.
- Polars (`pl.DataFrame`, `pl.LazyFrame`) throughout; no pandas in new code.
- Parameters are `"resolution/dataset"` or `"resolution/dataset/parameter"` strings, or `ParameterModel` and
  `DatasetModel` objects.
- Generated pages and generated types are built, never committed (`.docs-generated/`, `app/.generated/`).
