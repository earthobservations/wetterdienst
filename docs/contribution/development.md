# Development sandbox

## Introduction

From a fresh clone to a pull request: set up, run the tests, update the snapshots a change moves, open the pull request.

```bash
git clone https://github.com/earthobservations/wetterdienst
cd wetterdienst
uv sync --all-extras --all-groups --no-group eccodes-library
uv run poe "test:offline"
```

| To | Go to |
| --- | --- |
| install what you need | [Acquire sources and prerequisites](#acquire-sources-and-prerequisites) |
| run tests | [Run tests](#run-tests) |
| update a snapshot | [The contract snapshots](#the-contract-snapshots) |
| build an image | [Build OCI images](#build-oci-images) |
| open a pull request and see it land | [Contributing](#contributing) |
| add a provider | [Services](services.md) |

### Acquire sources and prerequisites

You need git, Python (3.11 or newer) and [uv](https://github.com/astral-sh/uv/releases):

```bash
# Mac
brew install git python uv
# Linux
sudo apt install git python3 python3-venv uv
# Windows: install via chocolatey or manually
```

Then clone, and install the dependencies with `uv` (the tasks below are shortcuts of
[poe](https://github.com/nat-n/poethepoet)):

```bash
git clone https://github.com/earthobservations/wetterdienst
cd wetterdienst
uv sync --all-extras --all-groups --no-group eccodes-library
```

If you cannot install all the packages, leave out some of the `extras` dependency groups.

<details>
<summary>

### The ecCodes library for the BUFR tests

</summary>

The BUFR tests (DWD road weather) need the ecCodes library. The command above leaves it to your system
(`brew install eccodes`, `apt install libeccodes0 libeccodes-data`), and those tests skip without one.

The CI jobs take it from the `eccodeslib` wheel instead, through the `eccodes-library` group, which has wheels for
x86-64 and arm64 Linux (glibc 2.28 or newer) and macOS 15 or newer only: add `--group eccodes-library` in place of the
`--no-group` if yours is one of them.

The group exists because uv locks `eccodes` without the library, so `--extra bufr` alone leaves none:
[ecmwf/eccodes-python#150](https://github.com/ecmwf/eccodes-python/issues/150).

</details>

## Run tests

| Command | Runs |
| --- | --- |
| `uv run poe "test:offline"` | everything that needs no internet, as CI does on a pull request |
| `uv run poe test` | the whole suite, the tests that need the internet included |
| `uv run poe "test:remote"` | the tests that need the internet alone, as CI's live leg does on a pull request |
| `uv run pytest -k test_cli` | tests by module or function name |
| `uv run pytest -m "not (remote or slow)"` | tests by marker |

A test that needs the internet is marked `@pytest.mark.remote`. Every other test runs with non-local names and addresses
refused, so one that reaches upstream fails at once rather than passing on a warm cache.

<details>
<summary>

### What the offline selection does

</summary>

`-m "not remote"` is the offline selection and the suite holds itself to it: every test that is not marked `remote` runs
with non-local names and addresses refused, so one that reaches upstream fails at once, naming what it tried to reach,
rather than passing on a warm cache. A new test that needs the internet therefore wants `@pytest.mark.remote`; one that
only needs an object a request would have downloaded is better built from a `StationsResult` over a literal frame, as the
provider tests do.

What the guard catches is a connection being made, not one already open or made before the per-test fixture is in place
-- `tests/conftest.py` says what that leaves out.

`poe test:offline` runs the selection on its own, which is how CI asks the question: everything `-m "not remote"`
selects, less `explorer`, which no job here runs and which nothing in the tree is marked with.

It runs in two steps, as `poe test` does: the selection in one worker per core, then its tests that are marked `cflake`
alone in one process. It takes no further arguments (the steps are `test:offline:parallel` and `test:offline:cflakes`,
which do: `uv run poe "test:offline:parallel" -k name`).

</details>

<details>
<summary>

### Why `poe test` ignores a `-k` behind it

</summary>

`poe test` is a sequence of two pytest runs and drops what follows it, so a `-k` or `-m` behind it still runs the whole
suite. A red parallel run does not stop it: the serial `cflake` run follows, and the task exits non-zero at the end if
either was red. A Ctrl-C ends the run in hand and the next one starts, so press it twice to stop. To run only specific
tests, call pytest.

</details>

## The contract snapshots

Some behaviour is committed as a snapshot that a test holds the code to. After an intended change, regenerate the
snapshot in the same pull request, where its diff is read.

| You changed | Run | Snapshot |
| --- | --- | --- |
| a REST option or answer | `uv run poe openapi:snapshot`, then `cd app && pnpm typecheck` | `tests/ui/openapi.snapshot.json` |
| the command line | `uv run poe cli:snapshot` | `tests/ui/cli/help.snapshot.txt` (the `--help` of every command) |
| the Python API | `uv run poe surface:snapshot` | `tests/public_surface.snapshot.json` |
| the metadata of a provider | `uv run poe metadata:snapshot` | `tests/metadata/generated_tables.snapshot.json` |
| what the core or a provider test hands out | `uv run poe "frames:snapshot"` | `tests/provider/frames.snapshot.json` |

`uv run poe contracts:snapshot` runs the first four.

<details>
<summary>

### The comparison with the last release

</summary>

Every contract is also compared with what the last release offered, which a snapshot does not do: the OpenAPI document
(`tests/ui/openapi.baseline.json`), the options of the command line, the Python surface, the MCP tools and the
parameters of every dataset (`tests/baselines/*.baseline.json`) are committed as they were released.

A removed or renamed path, option, name, argument or parameter, a changed type, default or bound that asks more of a
call, fails its test even with the snapshot regenerated; an addition passes. A break that is meant is named, with its
reason, in the `ACCEPTED_BREAKS` of that surface.

See `.github/RELEASE_STRATEGY.md` for what each baseline compares and for how they are refreshed, once in the release
commit, with `uv run poe contracts:baseline`.

</details>

## Build OCI images

The image is built from the sources in the working tree, so no wheel is needed first:

```bash
docker build \
  --tag=local/wetterdienst \
  --file=docker/Dockerfile \
  .
```

For another platform than `linux/amd64` add `--platform`, for example `--platform=linux/arm64`. The published image is
built for `linux/amd64` and `linux/arm64` only.

<details>
<summary>

### Build settings and how the image is put together

</summary>

`docker/Dockerfile` installs the sources with `uv sync` against `uv.lock`. The image suits Docker, Podman, Kubernetes
and friends. To force BuildKit and plain progress output, set these before the build:

```bash
export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1
export BUILDKIT_PROGRESS=plain
```

</details>

## Contributing

1. Open an issue, or pick one. Its number goes into the changelog entry.
2. Make the change on a branch, with its tests. Regenerate the [snapshots](#the-contract-snapshots) it moves.
3. For what a caller can observe, add a file to `changelog.d/backend/` or `changelog.d/app/` (see `changelog.d/README.md`)
   and check it with `uv run poe changelog check`.
4. Before committing, format and lint:

   ```bash
   uv run poe format     # ruff formatting and autofixes
   uv run poe lint       # lint checking
   uv run poe typecheck  # ty
   ```

5. Push and open a pull request. The template asks what it does, which issue it closes and what you checked.
6. CI runs the checks of the paths you touched. Wait for our feedback: we will probably come back to you in a few days.
7. A maintainer squash-merges it.

<details>
<summary>

### Changes to the web app

</summary>

In `app/`:

```bash
pnpm install && pnpm dev                        # dev server on port 4000
pnpm lint && pnpm typecheck && pnpm test:ci
pnpm test:e2e
```

The API types are generated from `tests/ui/openapi.snapshot.json`, so a REST change the app does not follow fails
`pnpm typecheck`.

</details>
