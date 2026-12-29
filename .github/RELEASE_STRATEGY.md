# Release Strategy

This repository uses a **monorepo structure** with separate release workflows for backend and app.

## Release Types

### Backend (Python Package)
- **Tag format**: `v{major}.{minor}.{patch}` (e.g., `v0.117.0`)
- **Trigger**: GitHub Release with tag matching `v*.*.*`
- **Workflows**: 
  - `.github/workflows/release.yml` - Publishes to PyPI
  - `.github/workflows/docker-publish.yml` - Publishes Docker image to GHCR
- **Docker image**: `ghcr.io/earthobservations/wetterdienst:0.117.0`
- **Command**: `gh release create v0.117.0 --title "v0.117.0" --notes "..."`

### App (Nuxt Application)
- **Tag format**: `app-v{major}.{minor}.{patch}` (e.g., `app-v0.28.0`; the app stays 0.x, see `docs/usage/compatibility.md`)
- **Trigger**: GitHub Release with tag matching `app-v*.*.*` (`app-release.yml` runs on any release whose tag starts with `app-v`)
- **Workflows**: 
  - `.github/workflows/app-release.yml` - Creates GitHub Release artifact
  - `.github/workflows/docker-publish-app.yml` - Publishes Docker image to GHCR
- **Docker image**: `ghcr.io/earthobservations/wetterdienst-app:0.28.0`
- **Deployment**: Coolify, on the release tag (`docker_app_deploy` of `docker-publish-app.yml` calls the Coolify deploy hook once the image has been started, signed and tagged)
- **Command**: `gh release create app-v0.28.0 --title "App v0.28.0" --notes "..."`

> Releases up to and including 0.12.1 originally used the `frontend-` tag prefix and the
> `wetterdienst-frontend` image. The 13 historical tags were renamed to `app-v*` on the remote
> and their GitHub Releases repointed at the new tags, so `frontend-v*` no longer resolves
> anywhere. Release asset *filenames* were left as published (e.g. `frontend-v0.12.1.tar.gz`).

## Docker Images

### Backend Image
- **Triggered by**: `v*.*.*` tags
- **Registry**: `ghcr.io/earthobservations/wetterdienst`
- **Tags**: 
  - `0.117.0` (specific version)
  - `0.117` (major.minor)
  - `latest` (a stable release; `flavor: latest=auto` of the workflow, no tag for a pre-release)

### App Image
- **Triggered by**: `app-v*.*.*` tags
- **Registry**: `ghcr.io/earthobservations/wetterdienst-app`
- **Example**: Tag `app-v0.28.0` creates Docker tags:
  - `0.28.0` (specific version - without "app-" prefix)
  - `0.28` (major.minor)
  - `latest` (a stable release, as for the backend)

**Key point**: Backend releases only build backend images, app releases only build app images.

## Who can release

A tag starts the publishing workflows, and a workflow runs from the commit its tag points to, which can be
a commit on no reviewed branch. The release tags are therefore protected by repository settings, which
this repository does not hold as files (GH-3344):

| Setting | Value | What it stops |
|---|---|---|
| Tag ruleset on `refs/tags/v*` and `refs/tags/app-v*` | creating, updating and deleting are restricted to the bypass team of the `default` branch ruleset | a tag by anyone with write access, and a tag moved to another commit |
| Environment `pypi` | deployment tag pattern `v*` | the `publish` job of `release.yml` (the only job with `id-token: write`) running from a branch or an `app-v*` tag |
| PyPI trusted publisher | bound to the environment `pypi` | a workflow run that does not name that environment publishing to PyPI |
| Environment `production` | deployment tag patterns `v*` and `app-v*`, holding `COOLIFY_API_TOKEN`, `COOLIFY_BACKEND_UUID` and `COOLIFY_APP_UUID` | the two `deploy` jobs of `docker-publish*.yml` running from a branch, and a workflow that does not name the environment reading the Coolify secrets. A manual run on a release tag passes the pattern; what stops it is the `if: github.event_name == 'push'` of every job that publishes, in the workflow file of a tag cut after GH-4905 (see "Deployment") |

`gh release create vX.Y.Z --target <sha>` creates the tag under the account that runs it, so that account
has to be in the bypass team. Neither release workflow creates a tag: `app-release.yml` only uploads a
file to the release that exists. A release that fails with `Cannot create ref due to creations being
restricted` was made by an account outside the bypass team; make it as the maintainer, do not widen the
ruleset. The environments hold no required reviewer, so a release waits for no click: the tag pattern
checks where a run comes from, the ruleset checks who can make the tag.

## Creating Releases

### Release notes are not the changelog

The two are different documents with different jobs, and a release needs both:

- The **`CHANGELOG.md` section** is the record: what changed, what it means for a caller, and
  `(GH-####)`. Terse by convention — see the Changelog section of `AGENTS.md`.
- The **GitHub release body** is the narrative: what this release is about, which breaking changes
  need action and what to do instead, and why anything surprising was done. This is where the
  reasoning belongs, and it is the only place it is written for a reader deciding whether to upgrade.

Do **not** pass `--notes-file CHANGELOG.md`. That publishes the whole file — 3300+ lines — rather
than the section for the version being released.

### A breaking change and the migration page

Every breaking change gets its **Breaking** entry in the changelog, with what to do instead. It gets a row or a line in
`docs/usage/migrating.md` **only when many people meet it**: a default, a common option, parameter or column, an
environment variable that is now ignored, or data that changes without an error. The page stays short; the changelog is
the full list. `tests/test_docs_migrating_page.py` holds its length and its links.

### A change that lands while a release is prepared

Its entry file merges into the release branch without a conflict, and the release section does not have it. So the
commit to be tagged is checked first: `uv run poe changelog pending backend` (or `app`), on a checkout of that commit,
has to pass. If it does not, take the changelog and the entry files back to where the release was not yet written, and
write it again (`CHANGELOG_APP.md changelog.d/app` for the app). The late files stay, as the checkout removes none.

- Before the release pull request has landed: merge `main` into its branch, then
  `git checkout origin/main -- CHANGELOG.md changelog.d/backend`.
- After it has landed, on a branch from `main`, for a second pull request before the tag:
  `git checkout <landed release commit>^ -- CHANGELOG.md changelog.d/backend`.

Then run the `release` command again, with `--date` of the first run (`CITATION.cff` has it), and redo what was edited
in the section by hand.

### Backend Release
```bash
# 1. Update version in pyproject.toml
# 2. Write the release's CHANGELOG.md section from the entry files of changelog.d/backend/ (and anything
#    written under [Unreleased] by hand): the command adds "## [x.y.z] - YYYY-MM-DD" and its compare link,
#    repoints [Unreleased] and deletes the files. `preview backend` shows the section without writing
uv run poe changelog release backend 0.118.0
# 3. Update version and date-released in CITATION.cff (tests/test_citation.py enforces this)
# 3b. Refresh the contract baselines: the OpenAPI document, the CLI options, the Python surface, the
#    MCP tools and the parameters of every dataset as of this release, which later pull requests are
#    checked against (tests/ui/test_openapi_baseline.py and tests/baselines/test_baselines.py enforce
#    that x-release in each is the version of pyproject.toml, and that no ACCEPTED_BREAKS entry is
#    left that the refreshed baseline does not need). Empty every ACCEPTED_BREAKS (tests/ui/openapi_diff.py
#    and tests/baselines/{cli,surface,mcp,parameters}.py) in the same commit
uv run poe contracts:baseline
# 4. Commit changes
git add -A CHANGELOG.md changelog.d
git commit -am "chore(backend): release 0.118.0"
git push

# 5. Create and push tag
uv run poe changelog pending backend && git tag v0.118.0 && git push origin v0.118.0

# 6. Create GitHub release, with the narrative as its body
#    Write it to a scratch file first -- it is prose, not a paste of the changelog section
gh release create v0.118.0 --title "v0.118.0" --notes-file /tmp/v0.118.0-notes.md

#    For a release with nothing to explain, the commit list will do:
#    gh release create v0.118.0 --title "v0.118.0" --generate-notes
```

### App Release
```bash
# 1. Update version in app/package.json (optional)
# 2. Write the release's CHANGELOG_APP.md section from changelog.d/app/, as for the backend
uv run poe changelog release app 1.1.0
# 3. Commit changes
git add -A CHANGELOG_APP.md changelog.d
git commit -am "chore(app): release 1.1.0"
git push

# 4. Create and push tag
uv run poe changelog pending app && git tag app-v1.1.0 && git push origin app-v1.1.0

# 5. Create GitHub release
gh release create app-v1.1.0 --title "App v1.1.0" --notes "Release notes..."
```

The tag also records the outputs of the documentation's code cells (job `docs_outputs` of `docker-publish-app.yml`),
with the code of the tagged commit, and builds them into the image. It never stops the release; read the summary of
the job afterwards. It says how many cells have an output and why the others have none. The pages of those cells show
their code alone until the next app release; re-running the whole run of the newest release records again, and
republishes and redeploys it (see "Deployment").

### The contract checks

Three contracts are held by snapshots, so that a change to one is a diff in the pull request that makes it:

| Contract | Snapshot | Regenerate after an intended change |
| --- | --- | --- |
| the OpenAPI document of the REST API | `tests/ui/openapi.snapshot.json` | `uv run poe openapi:snapshot` |
| the `--help` of every command | `tests/ui/cli/help.snapshot.txt` | `uv run poe cli:snapshot` |
| the public surface of the Python API | `tests/public_surface.snapshot.json` | `uv run poe surface:snapshot` |

`uv run poe contracts:snapshot` does all three. The OpenAPI snapshot leaves out `info.version`, so the first
regeneration after a release does not rewrite that line. A snapshot shows a change; it does not refuse one. So each
contract is also checked against what the **last release** offered: a baseline is that surface as released, a test
fails when the code no longer offers something the baseline does, and additions always pass.

| Baseline | File | What must still be offered |
| --- | --- | --- |
| the OpenAPI document | `tests/ui/openapi.baseline.json` | paths, operations, parameters and their types, enum members, members of requests and answers, statuses, headers; a request must not be asked more of: a new required parameter, a changed default, a tighter bound, a new pattern |
| the command line | `tests/baselines/cli.baseline.json` | commands, every spelling of every option, its type, choices, range, default, `nargs`, `multiple`, flag and required-ness, and the exit codes |
| the Python surface | `tests/baselines/surface.baseline.json` | what `tests/public_surface.snapshot.json` holds: `__all__`, `Period`, `Resolution`, the fields of `Settings` and `Options`, the signatures of `Wetterdienst` and `TimeseriesRequest`, the registry's networks and request constructors, and the request class each provider package exports |
| the MCP tools | `tests/baselines/mcp.baseline.json` | each tool and each argument of it, with type, enum members, default and bounds |
| the parameters of the datasets | `tests/baselines/parameters.baseline.json` | each provider/network/resolution/dataset/parameter name, which must still be there or be renamed (`wetterdienst.metadata.renamed`), and each rename entry |

The tests are `tests/ui/test_openapi_baseline.py` and `tests/baselines/test_baselines.py`; what is compared is
described in `tests/ui/openapi_diff.py` and in the module of each surface under `tests/baselines`.

- **A break is not made by regenerating the snapshot.** The baseline stays the surface of the last release, so it
  fails whether or not the snapshot moved. A break that is meant (before 1.0, or an error such as a wrong media type)
  is named in the `ACCEPTED_BREAKS` of that surface, with its reason, together with a **Breaking** entry in the
  changelog that says what to do instead. From 1.0 a break of `/api/v1` is not made: it is `/api/v2`, and a rename of
  a parameter keeps the old name (a removal is a major).
- **At a release** the baselines are refreshed in the release commit (step 3b above): `uv run poe contracts:baseline`
  writes each with `x-release` set to the version of `pyproject.toml`, and every `ACCEPTED_BREAKS` is emptied, as the
  baselines now hold what those entries changed. A test per surface fails a release that forgot to refresh, and one
  that left an entry the baseline no longer needs (`test_no_accepted_break_is_stale`).
- The OpenAPI document, the MCP tools and the help depend on the versions of FastAPI, pydantic, FastMCP and click:
  where the installed ones are not the locked ones, the OpenAPI, MCP and `--help` comparisons are skipped (as the
  snapshots are).

## The v1.0.0 tag day

The checklist for the release that makes 0.x into 1.0.0, in the order to do it. It is what #2625 (the library),
#2561 (REST, CLI, MCP) and the issues under them promise for the tag; every file named is in the repository. The
release steps above (and the release commit of the last 0.x release, which did them last) are the
mechanics; this list adds what only 1.0.0 needs. The app stays 0.x (`docs/usage/compatibility.md`, "The web app and
the image"), so its release after this one is the next 0.x app version (after 0.72.0 today), not `app-v1.0.0`.

### 0. What must be true first

- [x] #3128 is down to the two shims, removed in 0.173.0 (#3348): `Settings(ts_*)` was removed in 0.160.0, and
  `StationsResult._df_all`, `_stations_filter` and `_rank` are private (`src/wetterdienst/model/result.py`).
- [x] The compatibility page (`docs/usage/compatibility.md`), the migration note (`docs/usage/migrating.md`) and the
  links from `README.md` and `docs/usage/index.md` exist (#3130); the three contract checks exist (#3131):
  `tests/ui/test_openapi_baseline.py`, `tests/ui/cli/help.snapshot.txt`, `tests/baselines/test_baselines.py`.
  Both issues stay open until step 5 closes them with the tag.
- [x] The decisions the page leaves open are made and written down (see "Decisions" below). The alias for renames and
  the floor of Python are made and are on the page.
- [ ] No pull request that changes a frozen surface is open or planned for the tag: the `ACCEPTED_BREAKS` of
  `tests/ui/openapi_diff.py` and `tests/baselines/{cli,surface,mcp,parameters}.py` are empty, apart from the one
  step 1 adds.
- [ ] The newest completed **Tests** run on `main` (`.github/workflows/tests.yml`) is read job by job. A push to
  `main` runs the offline jobs only and the nightly run (`event: schedule`) may predate the release commit, so the
  remote matrix is read from a `workflow_dispatch` run of **Tests** on the release commit itself (or a nightly run
  on that exact commit), started before the tag. The remote matrix is
  `continue-on-error`, so a red job does not block anything and the run reports success: what must be green is the
  `Offline selection` jobs, `Lint`, `Typecheck`, `Docs`, `Unused` and `Vulnerable`. A red matrix job is
  acceptable only when it is an upstream outage or a missing credential (`WD_AUTH__METNO_FROST`, `WD_AUTH__AEMET`,
  `WD_AUTH__KNMI_EDR`, `WD_AUTH__CEDA` are secrets of this repository, not of a fork) and a rerun the same day does not
  clear it; anything else is read as a regression.
- [ ] `App E2E` and `App Tests` are green on `main`.
- [ ] The `Docs` workflow is green (the generators of the pages and the conversion of every page, where a broken link
  to a page or an anchor is an error), and its scheduled `Check the external links` job (lychee, needs the internet)
  has no broken link: a timeout of a site that blocks bots is not one (the `--exclude` lines of the job name those that
  are refused), a moved page is fixed.

### 1. The pre-tag pull request: remove the two announced shims

Done in 0.173.0 by #3348, earlier than 1.0.0: the boxes it did are ticked; the rest stays to do.

Both are dated "removed 1.0.0" in `docs/usage/compatibility.md` (table "Deprecated today") and
`docs/usage/migrating.md`, so this is the last change to a surface before the baselines are taken. It is a
**Breaking** change, so it goes in as an ordinary PR with an issue (#3128 is it) and merges before the release PR.

- [x] `src/wetterdienst/api.py`: delete `Wetterdienst.__new__` (the `DeprecationWarning`), and the imports it leaves
  unused (`warnings`, `StandaloneRequest` if nothing else uses them; `uv run poe lint` says). `Wetterdienst(...)`
  is then a plain call of an empty class. (#3348 instead replaced it with a `__new__` that raises a `TypeError`
  naming `resolve` and `resolve_standalone`.) The Python-surface baseline skips underscore names, so
  `tests/baselines/surface.baseline.json` does not see this removal.
- [x] `src/wetterdienst/ui/cli.py`: delete the `stripes.add_command(_Command("values", ...))` block and the comment
  above it at the end of the file. `_Command` stays: it is the `command_class` of `_Group`.
- [x] `tests/test_api.py`: replace `test_the_constructor_form_is_deprecated_and_still_returns_the_class` with a test
  that `Wetterdienst("dwd", "observation")` raises `TypeError`. `tests/test_docs.py`
  (`test_the_documentation_resolves_a_network_with_resolve`) stays: it keeps the form out of the docs and examples.
- [x] `tests/ui/cli/test_cli_stripes.py`: replace `test_stripes_values_is_the_deprecated_name_of_the_image` with a
  test that `stripes values` exits 2 with "No such command". `tests/ui/cli/test_cli.py`
  (`writes_directly` has `"stripes values"`) and `tests/ui/test_surface_parity.py` (`_NO_COMMAND` says
  `stripes values` is the deprecated name of the image) lose that name.
- [x] `tests/baselines/cli.py`: `ACCEPTED_BREAKS` gets
  `"wetterdienst stripes values was removed"` with the reason (announced since 0.159.0, GH-3035, removed at 1.0.0 as
  `docs/usage/compatibility.md` says). The finding text is the one `breaking_changes` writes for a removed command;
  run `uv run pytest tests/baselines` to see it if it differs.
- [x] `uv run poe "contracts:snapshot"`: rewrites `tests/ui/cli/help.snapshot.txt` (the `values` line under
  `stripes` goes). The OpenAPI snapshot and the MCP baseline do not change: `stripes_values` is the REST tool, not
  the command.
- [x] `docs/usage/compatibility.md`: "Deprecated today" has no rows; replace the paragraph "Both are removed at 1.0.0,
  with the tag. ..." by one that says they were removed in 1.0.0, that `wetterdienst stripes values` is "No such
  command", and keep "the name is **never reused**".
- [x] `docs/usage/migrating.md`: the intro paragraph ("Two things still work in 0.162.0 and are removed at 1.0.0"),
  the `Wetterdienst(provider, network)` row of "The request" and the `stripes values` row of "Command line" say
  "removed in 1.0.0" and what to write instead, with `1.0.0, GH-3128` as the release.
- [x] `docs/usage/python-api.md` (the paragraph after the `resolve_standalone` example, "`Wetterdienst(provider,
  network)` is deprecated and removed in 1.0.0") becomes a statement that it was removed, or goes.
- [ ] `src/wetterdienst/ui/deprecation.py` (module docstring: "Before the tag a deprecation names the version that
  removes it") and `tests/public_surface.py` ("From 1.0 ...") are written in the present tense of 1.0.
- [x] `CHANGELOG.md`, `[Unreleased]`, **Removed** or **Breaking** entries (a few lines each, `(GH-3128)`, what to
  use instead): `Wetterdienst(provider, network)` is a `TypeError`, write `Wetterdienst.resolve(provider, network)`
  (`resolve_standalone` for `dwd/radar` and `dwd/alerts`); `wetterdienst stripes values` is "No such command", write
  `wetterdienst stripes image`.
- [ ] `uv run poe format`, `uv run poe lint`, `uv run poe typecheck`, `uv run poe "test:offline"`, `uv run poe "docs:generate"`.
- [ ] Land it. Close nothing yet: #3128 closes with the tag.

### 2. The release pull request, `chore: release 1.0.0`

The files the release commit of the last 0.x release touched, plus the 1.0 ones. Backend only; the app is step 6.

- [ ] `pyproject.toml`: `version = "1.0.0"`, and `uv.lock`: the `wetterdienst` entry (`uv lock`; commit nothing else
  it changes).
- [ ] `pyproject.toml`: `"Development Status :: 4 - Beta"` becomes `"Development Status :: 5 - Production/Stable"`.
- [ ] `CITATION.cff`: `version: 1.0.0` and `date-released` (`tests/test_citation.py` holds both to
  `pyproject.toml` and `CHANGELOG.md`).
- [ ] `CHANGELOG.md`: `uv run poe changelog release backend 1.0.0` writes `## [1.0.0] - YYYY-MM-DD` from
  `changelog.d/backend/`, with its compare link (from the tag of the last 0.x release, `v<last 0.x>...v1.0.0`) and
  `[Unreleased]` at `v1.0.0...HEAD` (`tests/test_changelog.py`).
  The section opens (moved there by hand, the command orders by category and issue) with an entry that says 1.0.0 is the first release that carries the promise of
  `docs/usage/compatibility.md`.
- [ ] `README.md`: delete the `> [!WARNING]` block ("This library is a work in progress! Breaking changes should be
  expected until a 1.0 release, ..."). Keep its last sentence's links somewhere: the "Upgrade" bullet further down
  already links Compatibility and Migrating, so nothing else is needed. If a notice is wanted, one line: "From 1.0.0
  the surfaces listed in [Compatibility](...) are stable; see [Migrating from 0.139.0](...) to upgrade."
- [ ] `.github/RELEASE_STRATEGY.md`: the two "currently" lines under "Version Management" (backend `1.0.0`, app still
  the 0.x version it has until step 6).
- [ ] `uv run poe "contracts:baseline"` (OpenAPI, CLI, Python surface, MCP, parameters): `x-release` becomes `1.0.0`.
  **Empty every `ACCEPTED_BREAKS`** (`tests/ui/openapi_diff.py`, `tests/baselines/{cli,surface,mcp,parameters}.py`),
  including the entry step 1 added; `test_no_accepted_break_is_stale` fails the release otherwise.
- [ ] `docs/usage/compatibility.md`: "The baselines are those of <the last 0.x> until the next release" becomes 1.0.0
  (nothing tests this sentence; the last release commit did it by hand), and the statements that are dated by the tag
  change as follows (found by the sentence, which the table quotes; line numbers drift):

  | Says | Becomes |
  | --- | --- |
  | "Wetterdienst is 0.x until the 1.0.0 tag, and until then any release may break any surface below ... This page is the promise that 1.0.0 makes." | "Wetterdienst is 1.x: a break of a frozen surface takes a major release. Releases before 1.0.0 broke surfaces freely; the [changelog](../changelog.md) lists what." This page is the promise 1.0.0 made. |
  | "every release; from 1.0.0 as semantic versioning says" | "every release, as semantic versioning says" |
  | column "Frozen from 1.0" | "Frozen" |
  | "and from 1.0 it is the rule" (a correction of data is marked Breaking) | "and it is the rule" |
  | "From 1.0.0 a break of a frozen surface takes a **major** release" | "A break of a frozen surface takes a **major** release" |
  | "From 1.0.0 a break of `/api/v1` is not made" | "A break of `/api/v1` is not made" |
  | "**Until 1.0 a rename is a hard break, with a hint.**" | "**A rename made in a 0.x release is a hard break, with a hint.**" |
  | "**From 1.0 a rename keeps the old name as an alias.** ..." (the alias is built, `wetterdienst.metadata.aliases`; no alias is declared yet) | "**A rename keeps the old name as an alias.**" |
  | "The alias is held by `tests/metadata/test_aliases.py`, with an alias declared in the test, since none is declared yet: ..." | unchanged: it stays true until the first real alias is declared |
  | "from 1.0 it is made only in a major release" | "it is made only in a major release" |
  | "and that a removal after 1.0 is in a major release" | "and that a removal is in a major release" |
  | "(until 1.0; after it the old name is an alias with a warning ...)" | "(for the names renamed in 0.x; since then the old name is an alias ...)" |
  | "From 1.0 it is made in a **minor** release, ..." (raising the floor of Python: the decision is written) | unchanged: it is not dated by the tag |

  The same wording is in `docs/usage/restapi/versioning.md` (the sentence "From 1.0.0 an endpoint or parameter of `/api/v1` is
  removed only ..."). `grep -rn "1\.0" docs/usage` finds them.
- [ ] `docs/usage/migrating.md`: the intro ("or a later 0.x release") says up to 1.0.0; "What still works until 1.0"
  becomes what 1.0.0 removed; "Full guide" stays (the old names' list ends at 0.211.0, the changelog goes on), and
  "Web app and backend" names the app of step 6. `docs/usage/index.md` ("Migrating from 0.139.0") keeps its text.
- [ ] `uv run poe format`, `lint`, `typecheck`, `"test:offline"`, `docs`; `uv run poe "contracts:baseline"` a second time
  changes nothing.
- [ ] The Offline jobs of the PR are green; land it (squash).

### 3. Tag and publish the backend

- [ ] Fresh `main`, the release commit is `HEAD`, the checkout is clean. Compare with `git log -1`.
- [ ] `uv run poe changelog pending backend` passes on the commit; then
  `git tag v1.0.0 && git push origin v1.0.0`. The tag starts `.github/workflows/docker-publish.yml`
  (trigger: a `v*.*.*` tag push).
- [ ] Write the narrative of the release to a scratch file (not the changelog, see "Release notes are not the
  changelog"): what 1.0.0 promises and links Compatibility, which breaking changes since 0.139.0 need action and the
  link to Migrating, the two shims (removed in 0.173.0, so among them), that the app is 0.x and paired (step 6).
- [ ] `gh release create v1.0.0 --title "v1.0.0" --notes-file <scratch file>`. The published release starts
  `.github/workflows/release.yml` (build, then the PyPA publish action by trusted publishing, which uploads a
  PEP 740 attestation with each file).
- [ ] `release.yml` finished: `pip index versions wetterdienst` (or the PyPI page) lists 1.0.0; in a fresh
  environment `uvx --from wetterdienst==1.0.0 wetterdienst --version` prints 1.0.0 and `wetterdienst info` runs.
- [ ] The PyPI files are attested: `uvx pypi-attestations verify pypi --repository
  https://github.com/earthobservations/wetterdienst pypi:wetterdienst-1.0.0-py3-none-any.whl` succeeds (also for
  the sdist, `pypi:wetterdienst-1.0.0.tar.gz`).
- [ ] Docker: the `Release Docker Backend` run for the tag finished; `ghcr.io/earthobservations/wetterdienst:1.0.0`
  and `:1.0` exist (the workflow's tags are `{{version}}` and `{{major}}.{{minor}}`; there is no `:1`) and
  `docker run --rm ghcr.io/earthobservations/wetterdienst:1.0.0 wetterdienst --version` prints 1.0.0.
  `docs/usage/docker.md` and `README.md` pull the image without a tag: check that `:latest` points to the same digest
  as `:1.0.0` (`docker buildx imagetools inspect`); `latest` is not in the workflow's tag list, the workflow sets
  `flavor: latest=auto`, which `docker/metadata-action` turns into `latest` for a release version that is no
  pre-release (it did so before the line was written: `latest` was `0.206.0` on 2026-12-21).
- [ ] The image is attested (`tag` and `deploy` waited for it): the `attest` job of the run is green, `gh attestation verify
  oci://ghcr.io/earthobservations/wetterdienst:1.0.0 --repo earthobservations/wetterdienst` succeeds, and
  `docker buildx imagetools inspect ghcr.io/earthobservations/wetterdienst:1.0.0 --format '{{json .SBOM}}'` prints
  an SBOM. Then, once the release is more than two days old, start `docker-cleanup.yml` by hand (a dry run) before the
  next midnight run and read `.github/workflows/README.md` ("Docker images") for what to compare.
- [ ] The documentation at https://wetterdienst.eobs.org/docs shows 1.0.0: the app is released after its backend
  (the release of the app builds the pages of `docs/` at the tag), and the links in `README.md` need no change.
- [ ] The GitHub release is archived on Zenodo with a new version DOI (`CITATION.cff` and the README badge use the
  concept DOI, so nothing to change; the Zenodo integration is not configured in this repository, so check the
  record).

### 4. The app against the tagged backend

The e2e suite of `.github/workflows/app-e2e.yml` starts the backend from `src/` of the checkout, not from PyPI, so the
run on `main` proves the commit, not the published wheel.

- [ ] Run the workflow on the tag: `gh workflow run app-e2e.yml --ref v1.0.0` (it has `workflow_dispatch`); green.
- [ ] And once against the published wheel, on a machine: `uvx --from "wetterdienst[restapi]==1.0.0" wetterdienst
  restapi --listen 0.0.0.0:7890`, then `cd app && pnpm install && BACKEND_URL=http://localhost:7890 pnpm test:e2e`
  (`app/tests/e2e/global-setup.ts` reads `BACKEND_URL` and checks `/health`; Playwright starts the app itself).
  `pnpm test:ci` and `pnpm lint` pass as on `main`.
- [ ] The app reads `/api/version` (`app/app/app.vue`) and calls the `/api` alias; `curl localhost:7890/api/version`
  reports `version` 1.0.0 and `api_version` `v1`, and the app footer shows it.

### 5. Close the issues

- [ ] Close #3128 (the shims, step 1; the result fields were done before), #3130 (compatibility page and migration
  note), #3131 (contract checks) and #2625 (the library tracker), each with a comment that names the release and the
  test or file that holds it. #2561 (REST, CLI, MCP tracker) closes with them once its list says nothing
  is left: its remaining items were #3129 (closed), #3130, #3131, the CORS stance (the threat model, #3211) and the exit codes,
  which `docs/usage/compatibility.md` and `docs/usage/cli.md` freeze as 0, 1 and 2.
- [ ] Stays open, none of it blocks the tag: #2607 (the app review; #2606, the backend security review, closed on
  2026-10-23 and its threat model merged as #3211, corrected by #3353); #2621 (docs samples, numbers and links: this list and the link check are a part of it, not all); #2628
  (its deferred findings are additive); #3134 (additions after v1), #3136 and #3137 (provider data checks).
- [ ] Move the milestone `v1.0.0` to closed once the above are closed, and open a milestone for 1.1.

### 6. The app release, after its backend is on PyPI and GHCR

An app that ships against a backend it was not run with is how app 0.21.0 got a 422 from 0.155.0; the app is
released after step 3, never in the same PR as the backend.
The backend's `deploy` job has to be green (it waits for the check, the attestation and the tags, see "Deployment") and the hosted backend has to
report the new version: the packages being on PyPI and GHCR does not say the hosted backend runs them.

- [ ] `app/package.json` `version` the next 0.x app version after 0.59.0 (`X.Y.Z` below); `CHANGELOG_APP.md` gets its
  `## [X.Y.Z] - YYYY-MM-DD` section (`uv run poe changelog release app X.Y.Z`); `.github/RELEASE_STRATEGY.md` "currently" line for the
  app; `docs/usage/migrating.md` ("Web app and backend") names `app-vX.Y.Z` with 1.0.0. Land it.
- [ ] `uv run poe changelog pending app` passes on the commit; then
  `git tag app-vX.Y.Z && git push origin app-vX.Y.Z` (starts `docker-publish-app.yml`), then
  `gh release create app-vX.Y.Z --title "App vX.Y.Z" --notes-file <scratch file>` (starts `app-release.yml`, which
  attaches `app-vX.Y.Z.tar.gz`). The notes say it is paired with backend 1.0.0.
- [ ] `ghcr.io/earthobservations/wetterdienst-app:X.Y.Z` and `:X.Y` exist, and `compose.yml --profile full` (or the
  `docker run` pair in `docs/web-app/run-your-own.md`) starts the two images against each other.
- [ ] The app image is attested: `gh attestation verify oci://ghcr.io/earthobservations/wetterdienst-app:X.Y.Z
  --repo earthobservations/wetterdienst` succeeds.
- [ ] Coolify deploys the new image (the `Deploy to Coolify` job of `docker-publish-app.yml`, see "Deployment"); check
  that `https://wetterdienst.eobs.org` shows the backend 1.0.0 in its footer.

### 7. After the tag

- [ ] `[Unreleased]` of `CHANGELOG.md` is empty and its compare link reads `v1.0.0...HEAD`.
- [ ] The `ACCEPTED_BREAKS` stay empty, and the first change that needs one is a major (`/api/v2`) or an
  announced exception (a correction of data, an ended upstream source).
- [ ] Announce: the release body is the text; link it from the places the project has (the issue trackers above).

### Decisions made by the maintainer

Decided on 2026-11-08 and recorded on #2625 and #3137.

- **The app number**: the app stays 0.x, as `docs/usage/compatibility.md` says. Its release after the tag is the
  next 0.x app version (step 6).
- **A last 0.x release before the tag**: the remaining breaking items (#3536 step 2, the compact `providers` answer
  by default, among them) go out in a last 0.x release. It runs live for a few days, and then step 2 makes
  `1.0.0` from a clean changelog. The shims of step 1 were already removed in 0.173.0.
- **`dwd/mosmix` `TM`**: if DWD has not answered by the tag which 24 hours `TM` covers,
  `temperature_air_mean_2m_last_24h` keeps its name. Its description and `docs/data/time_reference/dwd.md` say the
  window is unconfirmed, and which way the measurement points. An answer before the tag decides instead.

## Version Management

- **Backend**: Version in `pyproject.toml` (currently `0.211.0`)
- **App**: Version in `app/package.json` (currently `0.72.0`; the package is also marked `private`)
- Both can be versioned independently
- Consider semantic versioning for both

## Deployment

The hosted instance (`https://wetterdienst.eobs.org`) runs on one self-hosted Coolify. Nothing deploys from `main`: a
release tag does. The `deploy` job of `docker-publish.yml` (backend, `v*`) and the `docker_app_deploy` job of
`docker-publish-app.yml` (app, `app-v*`) call Coolify's deploy hook after the image has been started, signed and tagged, in the environment `production` that holds the
Coolify secrets and accepts only those tag patterns (see "Who can release"). So the
app is deployed by pushing its tag, and a backend and an app released as a pair are deployed by their two tags. The
app's container health check asks `/robots.txt`, not `/` (see `docs/web-app/run-your-own.md`).

What a run of the image workflows does depends on its event (`.github/workflows/README.md`, "Docker images", has the
table): only the **push of a release tag** builds the two platforms, pushes, tags, signs and deploys. A pull request,
and a manual run (`workflow_dispatch`) on a branch or on a tag, only build and smoke-test the image, so a manual run
on the tag of a release cut after GH-4905 cannot republish it, move `latest` back to it or redeploy it. The condition
is in the workflow file of the tag the run is on: a manual run on a tag cut before that change still runs the older
file, which has no such condition. A required reviewer on `production` (which every release would then wait for)
would hold back only the redeploy of such a run: its pushes and the move of `latest` name no environment. Never
"Re-run all jobs" of the run of an old release either: it is still a push of its tag and republishes it; re-run the
failed jobs only, and only of the newest release. The release builds use no shared build cache (`no-cache`), as the
wheel build does not, so the amd64 image that is pushed is no longer built from the layers of the smoke-tested one
(`build_and_test`): it is a second, cold build of the same files, and is started again before it is signed (`check`).

**The tags move last.** A release runs `build` (each platform, pushed by digest) → `merge` (the manifest list, pushed by
its digest, with no tag) → `check` (amd64 and arm64 each start that digest on a native runner: `wetterdienst info`, the
BUFR bindings and the health check for the backend, the pages and the health check for the app) → `attest` (signs the
digest) → `tag` (copies the signed digest to `X.Y.Z` and, for a stable release, `X.Y` and `latest`, and reads each tag back)
→ `deploy` (the Coolify hook, which pulls the new version). Until `tag` has run, `docker pull` of a version or of `latest`
and the live site keep the previous release; a failure of any step before it, for any reason (Sigstore or the GitHub
attestations API down, a token that could not be minted, an image that does not start on arm64), leaves it so. Do not
redeploy by hand in Coolify meanwhile: it would pull the previous release again, or, if it pulled the digest, an image
that was not signed. The `deploy` job only asks Coolify to deploy: a green job is not a running release (`/api/version`).

Recover by running the failed jobs again (`gh run rerun <run id> --failed`), which also runs the jobs after them; after
`build` nothing is built again, because the later jobs read the digests the earlier ones recorded. Only of the newest release, and only
while no newer one has been tagged: `tag` moves `latest` and `X.Y` to the release of its run, so re-running an older
run after a newer release moves them back, and `deploy` redeploys it. Leave such a run failed:

```bash
gh run list --workflow docker-publish.yml --limit 3     # or docker-publish-app.yml; take the run of the tag
gh run rerun <run id> --failed
```

| Failed | What is in the registry | Recover |
|---|---|---|
| `build` (one platform) | the other platform's image, untagged | run it again; `merge` and the rest follow (not after a day: the other platform's digest has expired, and `merge` stops) |
| `merge` | the per-platform digests, maybe the list, untagged | run it again |
| `check` (one platform) | the list, untagged; no tag | read the log (`wetterdienst info`, BUFR or health check, or the wrong architecture): a bug in the image is a new release; a runner hiccup is run again, the failed platform alone |
| `attest` | the list, untagged | run it again once Sigstore and the attestations API answer |
| `tag` | some tags may be on the new release and some on the old one | run it again: it copies the same digest and checks every tag; `deploy` has not run |
| `deploy` | everything is tagged and signed | run it again, or deploy in Coolify (the image is signed) |

Do it within two days: the daily Docker cleanup deletes untagged backend images older than two days (the list and the
per-platform images are untagged until `tag`), and the digests that `build` uploads, which a re-run of `build` or `merge`
reads, expire after a day (`merge` then stops, counting two digests); later, cut a new release (the app image is not in
that cleanup, so only a re-run of `docker_app_build` or `docker_app_merge` is limited by the artifact). A re-run of a job
whose image the cleanup took fails at that job's first registry call. There is no switch to deploy without the
attestation: if it cannot be made and the release has to go live, the way out is to tag the digest by hand with every
tag the `tag` job would move (`docker buildx imagetools create -t <image>:X.Y.Z -t <image>:X.Y -t <image>:latest
<image>@<digest>`; the last two only for a stable release) and deploy in Coolify, and that image is then unattested.

A backend and an app released as a pair (step 6 of the 1.0.0 list, and every pair) are two runs: the app's `deploy`
does not wait for the backend's. With the backend's attestation failed, the old backend stays live, and an app tag
pushed meanwhile goes live against it, the mismatch of app 0.21.0. Push the app tag only when the `deploy` job of the
backend's run is green and the hosted backend reports the new version (`/api/version`).

## Why Monorepo?

✅ **Kept together because**:
- Shared development workflow (E2E tests start backend locally)
- App proxies `/api` to backend - tight coupling
- Atomic API changes with app updates
- Simplified dependency management

✅ **Separate releases because**:
- Different deployment targets (PyPI vs Coolify)
- Independent versioning needs
- App can update without backend release
- Clear changelog separation
- **No cross-contamination**: Backend releases don't trigger app Docker builds and vice versa

