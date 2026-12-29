# GitHub Actions workflows

Every `*.yml` file in this directory is one workflow; `install.sh` is the dependency installer the
Python jobs share, and `check-image-backend.sh` and `check-image-app.sh` start an image and check it (the
image workflows below). The sections below say what the path filters and the app workflows read.

## Path filters

Every `push`/`pull_request` workflow is filtered down to the files that can actually change its
outcome, so a pull request that only touches the app, the notebooks or the Docker setup does not
start the Python test matrix. Each workflow also lists its own file, so a change to a workflow is
always exercised by that workflow.

The filters are drawn from what the commands behind them read, not from what looks related: `ruff`
is restricted to the four trees named in `include` in `pyproject.toml`, `ty` and `deptry` only ever
look at `src/wetterdienst`, and `uv audit` only at the resolved dependency set. The test matrix is
the widest of them, because the suite reaches outside `src/` and `tests/`: `tests/test_docs.py`
checks the provider pages under `docs/data/provider` against the metadata model,
`tests/test_citation.py` ties `CITATION.cff` to `README.md` and `CHANGELOG.md`,
`tests/ui/test_mcp_benchmark_cases.py` and `test_mcp_benchmark_scripts.py` read the manual MCP benchmark
under `benchmarks/mcp`,
`tests/test_docs.py` ties the extras `docker/Dockerfile` installs to `docs/usage/docker.md`,
`tests/test_ci_image_workflows.py` reads the job order, the permissions and the BuildKit pin of the two image workflows, and
`app/tests/e2e/i18n-coverage.spec.ts` checks the app translation catalogs under `app/i18n` and the
app home page against a running backend, so the Python suite no longer reads either.

Being drawn that tightly, the filters have to be maintained with the code: a test that starts
reading a tree nobody listed will simply stop being run on changes to it. When you teach a test to
read something new, add it here.

The entry files of `changelog.d/` have a workflow of their own, `changelog.yml`, which runs
`scripts/changelog.py check` with the runner's Python and nothing installed: a pull request's entry does not start the test
matrix (`CHANGELOG.md` itself does, and a release writes it). `docker/app.Dockerfile` copies `changelog.d/` for the
sitemap's dates, but it is not in the image's filter: an entry file alone is no reason to build the image.

The one deliberate exception is `codeql.yml`. Code scanning is a merge requirement in the repository
ruleset, and that requirement is reported per pull request - a run that never happens leaves the
pull request waiting for a result rather than passing it, so CodeQL keeps running unconditionally.

## Test matrix

`tests.yml` and `coverage.yml` split the suite along whether an outcome can block (GH-4214). The offline
selection (`uv run poe "test:offline"`) has no upstream to be down, so a red there is a regression; the
remote suite meets providers that are down, rate-limited or restructured, so its legs are
`continue-on-error` and a red one blocks nothing. The remote matrix is about 465 runner-minutes, more than
the rest of a push together, and every push to a pull request used to start it, which filled the runners
and left the offline jobs a landing waits for queued.

| Event | `Tests` | `Coverage` |
|---|---|---|
| pull request | `Offline selection on ...` (6 legs), `Minimum dependency versions` (offline selection), one remote leg: `remote (ubuntu-latest, 3.15)` | `coverage` (offline selection) |
| push to `main` | the offline legs and `Minimum dependency versions` (offline); no remote leg | `coverage` (offline selection) |
| nightly (`schedule`, 02:23 UTC for `Tests`, 06:17 for `Coverage`) and `workflow_dispatch` | the whole remote matrix (9 legs) and `Minimum dependency versions` (remote suite); no offline leg on the schedule | `coverage` (whole suite) |

Every job that runs the offline selection runs it as `poe "test:offline"` and `coverage:offline` do: in one worker per core
(`--numprocesses=auto`, 4 on a hosted runner), then the offline tests marked `cflake` alone in one process, as `poe test`
does for the whole suite (GH-4831). In one process the selection took 30 to 49 minutes on the Ubuntu legs and 47 to 60 on the
Windows one, and the coverage job ran into its 45 minutes (26,000 tests, still growing): the Windows leg and the
coverage job were cancelled with every test passed. The guard of `tests/conftest.py` is installed in every worker, which has a cache directory of its own, and the
frame snapshot is only read in a run that is not a write run. The same tests run: the `passed` and `skipped` of the two steps
add up to those of the one process (26,426 tests). `coverage:offline` writes `junit-offline.xml` and
`junit-offline-cflakes.xml`, both uploaded.

`Minimum dependency versions` stays non-blocking (`continue-on-error`) although its pull request run is offline:
`UV_RESOLUTION: lowest-direct` resolves against PyPI on every run, so it is not deterministic per commit.

The one leg of a pull request is the one that holds the KNMI EDR key. The key goes to exactly one leg of a
run (its quota is 1,000 requests an hour, GH-4046), so the nightly matrix gives it to that leg too. The
price is that a regression that only the remote tests catch, or that only one OS or one Python has, shows
in the nightly run a day after the merge, not on the pull request. Read the nightly run of `Tests` and
`Coverage` on `main` (the Actions tab, `event: schedule`) rather than the checks of a pull request, and run
the whole matrix on request (*Run workflow*, on a branch) before a change that is aimed at one OS.

`tests.yml` makes the matrix an expression (`strategy.matrix: ${{ fromJSON(...) }}`), because a job-level
`if` cannot see the matrix: the legs a pull request does not want are never created, so they are not
skipped checks either. A new leg is added to the list for the schedule; it is added to the pull request's
list only if it must block or show there.

## Pinning

Every `uses:` line is pinned to the full commit SHA of a release, with the release tag in a trailing
comment (`uses: actions/checkout@<sha> # v7.0.1`), and the base images of `docker/` carry their
digest after the tag (`python:3.15-slim-trixie@sha256:...`). A tag is something the owner of an
action can move to other code; a commit and a digest are not. Dependabot (`github-actions` and
`docker` in `.github/dependabot.yml`) reads the comment and the tag and proposes the next release
with its new SHA and digest, so the pin does not freeze the version; every ecosystem has a seven-day
`cooldown`, so a release is not proposed until it has been out for a week (security updates are not
delayed). zizmor runs with no rule disabled, and in CI with a GitHub token (`GH_TOKEN`, GH-4818), so
its online audits run too: `impostor-commit` checks that a pinned SHA belongs to the action's
repository, `ref-version-mismatch` that the tag comment names that SHA, `known-vulnerable-actions`
the version. An advisory is published against a pin that does not change, so `zizmor.yml` also runs
weekly on `main`; read that run in the Actions tab (`event: schedule`), as the nightly `Tests`. A
run, a pull request's included, can go red on a change that does not touch the pins: update the
action it names, or, where no fixed release exists yet, replace it or accept the red run and track
it in an issue until one does (no rule is turned off). The online audits ask api.github.com, so an
outage there fails the run too; run it again. zizmor takes its token from `GH_TOKEN`, `GITHUB_TOKEN`
or `ZIZMOR_GITHUB_TOKEN`; without one it runs offline and skips these audits (it says so), and with
one of them exported for another tool it uses that, whatever its scopes. Locally, after `uv sync`,
give it a fine-grained token that has no permissions (reading public repositories needs none), read
from a prompt so that it stays out of the shell history, and for this one command only, in a
subshell: `( read -rs GH_TOKEN && export GH_TOKEN && uv run --no-sync poe zizmor )`. What protects
the token is that it can do nothing: the command runs the checked-out branch's task and environment,
which a branch under review controls, and `gh auth token` would hand them every scope of your `gh`
login (`no-sync` only keeps a sync from building the project with it). Its `unpinned-uses` rule
fails a new action that is referenced by a tag or a branch. When you add an action, resolve the tag
with
`gh api repos/<owner>/<repo>/git/ref/tags/<tag>` (an annotated tag has to be dereferenced to its
commit) and write the SHA and the tag. The `mcr.microsoft.com/playwright` job container of
`app-accessibility.yml` carries its digest too, but Dependabot does not read it: tag and digest are
kept in step with `@playwright/test` by hand.

`vulnerable.yml` is path-filtered for pull requests (only the manifest and the lock change what
`uv audit` finds) and also runs weekly on `main`, because an advisory is published against a lock
that does not change.

It starts with `uv lock --check` (GH-4906), the one place that fails where `uv.lock` is not the lock of
`pyproject.toml`: every other job runs a bare `uv sync`, which resolves again on the runner when the two disagree and
passes. It is a step of this job, which runs on every change of either file, and not `UV_LOCKED` in the `env` of every
workflow, because `Minimum dependency versions` resolves again on purpose (`UV_RESOLUTION: lowest-direct`, which a locked
sync refuses), and because the steps that hold the provider keys run after a `uv sync` that has already settled the
lock (the keys are on the test steps alone, and those run with `UV_NO_SYNC`, see "Credentials"), so they resolve
nothing. The image's `uv sync --frozen` reads the lock as it is.

## Docs CI

`docs.yml` holds the documentation the app serves (`app/modules/docs`, `/docs`): it tests the generators of the
pages the code makes (`docs/_gen`: the API reference, the parameter glossary, the tables), and converts
every page of `docs/` with the app's converter, so a broken toctree, a link to a missing anchor or a `{term}` that does
not resolve is a red check on the pull request that made it. There is no Sphinx build and no PDF. The page filter is
`docs/**`, the README, changelog and licence the pages include, `src/**` (the API pages and the parameter glossary are
written from it) and the dependency files. A third job checks the external links of `docs/**/*.md` and the README
with lychee (`lycheeverse/lychee-action`, its arguments in the workflow: what it leaves out, and why) on a weekly
schedule and on request only: a site that is down for an hour is not a reason to fail a pull request. The code samples
are run by `tests/test_docs_samples.py` (the command line and REST samples offline, the Python ones under the `remote`
marker), which `tests.yml` and `coverage.yml` start on a change to `docs/**`.

## Concurrency

A push to a pull request cancels the run it supersedes (`cancel-in-progress` is true for the
`pull_request` event only; `codeql.yml` has the group too, and still no path filter: the ruleset reads the head
commit of the pull request, so the cancelled run of an older commit is not one it waits for; its group is the
commit for every other event, so each push to `main` and the schedule is analysed and none replaces another).
A run on `main`, on a tag, on a schedule or started by hand is never
cancelled once it has started. The nightly and the manual run of `tests.yml` and `coverage.yml` have a
group of their own (`-full` after the ref, the pushes `-ci`), or a run of two hours would hold the pushes to
`main` back, a group running one at a time. GitHub still replaces a run that is *waiting* for the group with a newer
one, so of several pushes that arrive to `main` while one run is going, the first and the last get a
result and the ones in between do not; a release tag has a group of its own and is never replaced.

## Docker images

`docker-publish.yml` and `docker-publish-app.yml` build, push, check, sign, tag and deploy on the push of a `v*.*.*` /
`app-v*.*.*` tag, and only then: every job that publishes has `github.event_name == 'push'` (GH-4905). A pull
request and a run started by hand (`workflow_dispatch`, on a branch or on a tag, an old release's too) only build and
smoke-test the image, without pushing, tagging, signing or deploying it, so a manual run on an old tag cannot
republish that release, move `latest` back to it or redeploy it. There is no scheduled build: the image of a release
carries the base image pinned on that day, a newer base image reaches the live site with the next release
(Dependabot proposes the digest bumps of `docker/` weekly), and the Coolify deploy hook, the `deploy` job of each
publish workflow, runs only then. The jobs of the backend workflow (`build_and_test`, `build`, `merge`, `check`,
`attest`, `tag`, `deploy`; the app's are `build_and_test_app`, `docker_meta`, `docker_app_build`, `docker_app_merge`,
`docker_app_check`, `docker_app_attest`, `docker_app_tag`, `docker_app_deploy`, and `docs_outputs` beside them):

| Event | Backend workflow | App workflow |
|---|---|---|
| pull request (path filter) | `build_and_test`, cache on; the rest skipped | `build_and_test_app`, cache on; the rest skipped |
| push to `main` | no run | no run |
| tag push `v*.*.*` | all seven jobs, no cache | no run |
| tag push `app-v*.*.*` | no run | all nine jobs, no cache |
| `workflow_dispatch` on `main` or a branch | `build_and_test`, cache on; the rest skipped | `build_and_test_app`, cache on, and `docs_outputs`; the rest skipped |
| `workflow_dispatch` on a tag | `build_and_test` without cache; the rest skipped | `build_and_test_app` without cache, and `docs_outputs`; the rest skipped |
| re-run of a failed job of a release run | the same run, event and ref again: the failed jobs and the jobs that waited for them | likewise |

A re-run takes the workflow file of the commit of the tag, not of `main`, and so does a manual run on a tag: the
gate protects the releases cut after GH-4905 (the first backend and the first app release that follow it), and a
manual run on an older tag still runs the file that tag carries. Nor does it help against a full re-run: "Re-run all
jobs" of the run of an old release is still a push of its tag and republishes it, moves `latest` back and redeploys, so
re-run only the failed jobs, and only of the newest release.

The BuildKit layer cache of the Actions cache is read and written on pull requests and branches and never on a tag
(`no-cache`, no `cache-from`, no `cache-to`): a job on `main` can write to it, and a release image takes no layer from
it, as the wheel of `release.yml` does not. A tag reads the caches of the default
branch and its own only, and the default branch holds none of them (checked on 2026-12-21 with `gh cache list`), so the
release builds were cold before as well, except for the backend's amd64 job, which found the layers its own
`build_and_test` had written a few minutes earlier. That job now takes the 4.5 to 7 minutes of a cold build (1 to 1.5
minutes in the last four releases); the arm64 job beside it takes about 6, so dropping the cache costs a release at most about a minute
and a half and the app's, whose jobs were cold, nothing (the `check` and `tag` jobs add about two minutes: an estimate from the step times of `build_and_test`, not measured on a release). The price is that the amd64 image that is pushed is a
second build of the same files, not the layers of the image `build_and_test` started and checked: the apt packages
come from the day of each build. That is why the pushed image is started again, on both platforms, before it is signed
(`check`, below).

Both builds push each platform with a BuildKit provenance (`mode=max`) and an SBOM, made by
`docker/buildkit-syft-scanner` pinned by tag and digest in the `attests` input (Dependabot does not
read it: move it by hand). The registry holds them as extra untagged manifests (`unknown/unknown`)
of that platform's index; the merge job's `imagetools create` carries them into the manifest list.

Every `setup-buildx-action` of the two workflows starts its builder from the BuildKit image pinned in their
`BUILDKIT_IMAGE` env, by version and digest like the base images (GH-4952; the action would take
`moby/buildkit:buildx-stable-1`, a tag that moves). Dependabot does not read it: move both by hand (the comment on the
line says how); `tests/test_ci_image_workflows.py` holds the two to one value.

`docs_outputs` (GH-5178) records what the `{code-cell}` blocks of the documentation print, with the code of the
tagged commit, and uploads one JSON file, which `docker_app_build` puts into the build context
(`.docs-outputs.json`, git-ignored; `app/modules/docs/outputs.ts` reads it as data). It runs the project's code and
dependencies with the network open, so it has `contents: read` and nothing else: no secret, no environment, no cache.
No release waits on how it went: its steps are all `continue-on-error` with limits of their own (15 minutes for the
recording, which keeps what it has written), and since a job whose `if` names no status function is skipped where any
job before it failed, `docker_app_build` and every job after it name what they need (`!cancelled()` and the success of
the jobs they take from; `tests/test_ci_image_workflows.py` holds the conditions). A pull request does not record: its
image has no outputs. A `workflow_dispatch` run records as a trial, and nothing uses the file.

The order of a release is `build` (each platform, by digest) → `merge` → `check` → `attest` → `tag` → `deploy`, and
the tags move last (GH-4950): until `tag` has run, `docker pull` of a version or of `latest` gets the previous release,
and so does the live site.

- `merge` pushes the manifest list by its digest alone (`imagetools create -t <image>@<digest>`: a reference with no tag
  is stored under the digest of its bytes; buildx documents no option for it, so the digest is worked out first from
  `--dry-run` and compared with what the push reports and the registry holds). Neither this nor any earlier job moves a
  version tag.
- `check` (one job per platform, on a native runner: arm64 is the image production runs) pulls that digest and starts it
  with the checks `build_and_test` runs on its own image, in the one script both use (`check-image-backend.sh`,
  `check-image-app.sh`; GH-4951). It also fails if the runner pulled another architecture than the one it stands for.
- `attest` signs a build provenance of that digest (`actions/attest`, with the GitHub Actions identity of the workflow
  through Sigstore, pushed next to the image). It alone has `id-token` and `attestations` and runs no project code.
- `tag` copies the signed digest to `X.Y.Z` and, for a stable release, `X.Y` and `latest`, with `packages: write` and nothing
  else, and reads each tag back from the registry: a tag that resolves to another digest than the signed one fails the
  job. The copy is a registry operation, so nothing is built again.
- `deploy` holds the Coolify secrets in its own job with no token at all, after `tag`: Coolify pulls the new version.

A release whose check or attestation fails is therefore neither pulled nor deployed, whatever the reason (a Sigstore
or attestations API outage included), until the failed job is run again (`.github/RELEASE_STRATEGY.md`,
"Deployment"). A failed deploy hook, on the other hand, skips nothing: the tags have moved before it.

The daily Docker cleanup keeps these manifests: `snok/container-retention-policy` protects every
child digest of a tagged index, attestation manifests included (it lists `wetterdienst` only, not
the app image). Until `tag` has run, the manifest list has no tag, and the cleanup deletes untagged images of the
backend after two days (`cut-off: 2d`, GH-4950; it was `0d`, which took a release that was not tagged by midnight):
run a failed release job again within two days, or cut the release again. A manual
run of `docker-cleanup.yml` is a dry run, but its listing counts package versions, not platforms, so it cannot show an
attestation manifest. Once a release with
them is more than two days old (younger versions are left out of the run before it counts), list the children of its index with `docker buildx imagetools inspect --raw <image>:<tag>`
(two images and two `unknown/unknown` attestation manifests) and check that the run, started before
the next midnight run, protects at least that many digests.

## Timeouts

Every job carries a `timeout-minutes`, in place of GitHub's six hours: a hung run leaves its check
pending, which blocks a landing, until the next push cancels it or six hours of runner time are spent.
The limits sit at 2x or more of the longest passing run in the job durations of recent runs (the
remote legs are the exception, below): the Python 3.15
leg of the offline selection up to 27 (60), the minimum-versions job up to 53 (120), the backend
image's smoke build up to 30 (60), the coverage job up to 52 (120), the accessibility scan up to 50
and growing (120), the app's E2E shards up to 23 (45), its gate job a few minutes (15), the offline run of the minimum-versions job up to
42 (90), the daily Docker cleanup 31 (90); lint, unused, typecheck and the pages build take
a few minutes and have 15 to 30, the link check 45. The remote matrix has 90 minutes for its Ubuntu and Windows legs
and 120 for its macOS legs; it had 180. A normal Ubuntu leg takes about 25 to 40 minutes and a Windows leg up to about
50. In a run that DWD serves slowly its downloads crawl in every worker at once: on 2026-12-24 and 25 at least eight
pull request legs were cancelled at the former 60 minutes with 39 to 96 % of the tests done (GH-5112). At the speed
seen most of them would have ended within 90, the slowest would not. A macOS leg is slower. Except on Windows, the
call of a remote test is held to 10 minutes, or what the test names (`tests/conftest.py`, GH-5205). What that does
not stop (a hang on Windows or in native code) is stopped by the job's limit: such a leg no longer holds its runner for
three hours (`macos-26-intel` once for 216 minutes, with the queue behind it). The offline coverage job has 45. The time spent queued for a runner does not count. When a job legitimately outgrows
its limit, raise it in the workflow and here.

## Credentials

A secret goes in the `env:` of the step that reads it, never of the job or the workflow: `uv sync`,
the package managers and third-party actions run code that is not ours and would be handed it. The
provider keys (`WD_AUTH__*`) are therefore on the test steps of `tests.yml` and `coverage.yml`
only, and those steps run with `UV_NO_SYNC: "1"`: `uv run` would otherwise sync the environment first, which builds
packages of the lock (h5py and pyyaml from source on Python 3.15) with the keys in its environment (GH-4949).
The step of `coverage.yml` that runs after a failed step is conditioned on the outcome of the install step, not on
`always()`. In `release.yml` the `build` job runs the project's build code and has no `id-token`; the
`publish` job has it and runs only the PyPA publish action (which signs a PEP 740 attestation of
each file and uploads it with the file) on the artifact `build` uploaded. `app-release.yml`
is split the same way: `build` installs and builds the app without a token that can write, `upload`
has `contents: write` and runs only `gh release upload` on the tarball `build` uploaded. The two
release workflows tell their tags apart differently: `app-release.yml` by an `if:` on its `build`
job (the tag starts with `app-v`), so a backend release shows it as skipped, and `release.yml` by
the strict `^v[0-9]+\.[0-9]+\.[0-9]+$` check job, which guards the PyPI publish.

### Environments

The jobs that hold a publishing credential name an environment, so that the repository can say which refs
may use it (GH-3344): `publish` in `release.yml` is in `pypi` (deployment tag pattern `v*`, and the PyPI
trusted publisher is bound to that name), and the two `deploy` jobs of `docker-publish.yml` and
`docker-publish-app.yml` are in `production` (patterns `v*` and `app-v*`; the Coolify secrets are
environment secrets there). A release is a tag, so a run from a branch or a pull request is
refused the environment and does not read the secrets or mint the token. A manual run on a release tag is not
refused, since its ref is a tag: that is what `if: github.event_name == 'push'` on the publishing jobs is for
(GH-4905, "Docker images" above). The tags themselves are guarded by
a tag ruleset; `.github/RELEASE_STRATEGY.md` ("Who can release") lists the settings. A job that needs
a new credential names an environment of its own rather than a repository secret, and every workflow keeps
its top-level `permissions: {}`: the repository default of the token is read-only, so a workflow that forgets
the line has no write access.

## App CI

The app has two workflows, split along what each of them reads.

### `app-tests.yml`

Runs on changes to `app/**`, the backend files the vitest suite reads, `NOTICE.md` (its note on the pictures of
the About panels, GH-4824), and the OpenAPI document `tests/ui/openapi.snapshot.json`, which the type check
generates the app's types from.

**Jobs:**
1. **typecheck** - `pnpm typecheck`: `openapi-typescript` writes the types of the document to the
   git-ignored `app/.generated/`, then `scripts/typecheck.mjs`: `nuxt typecheck` (vue-tsc, on its own
   TypeScript 6.0.3, for the `.vue` files) and `tsc` 7 on the `.ts` code, the unit and e2e tests and
   `playwright.config.ts` included (the `tests` project, which Nuxt has none for); either failing
   fails the job (GH-3908, GH-4342, GH-4360)
2. **lint** - ESLint and Oxlint checks
3. **unit-tests** - Vitest unit and component tests

### `app-e2e.yml`

Runs on changes to `app/**` *and* to the backend - `src/wetterdienst/**`, `pyproject.toml`,
`uv.lock` - because the Playwright suite drives the app against a real backend started from the
working tree. A REST API change that breaks the app is caught here, which is why this is the one
workflow whose filter spans both sides of the repository.

**E2E Test Flow** (GH-4932): the suite is split over four runners with Playwright's sharding
(`--shard=i/4`), one worker on each, since the layout, print and scroll specs measure pixels and timing.
Every shard (job `e2e-shard`, named `E2E shard 1/4` ... `E2E shard 4/4`):
1. Install Node.js, pnpm, and Playwright with Firefox and Chromium
2. Setup Python and install backend with uv
3. Start backend API server on port 7890
4. Run its share of the E2E tests against the live backend (Playwright builds and serves the app), with the
   `blob` reporter
5. Upload its blob report, and on a failure its backend log (`backend-logs-<n>`)
6. Cleanup backend process

The job `E2E Tests` (`e2e-tests`) runs after all shards, also after a failed one: it merges the blob reports
into one HTML report (`playwright merge-reports`), uploads it, and fails unless every shard succeeded
(a cancelled or skipped shard fails it too). It is the one check the landing scripts and the ruleset look for, so
its name stays and the shards' names are not to be required.

**Caching:**
- pnpm store cached for faster installs
- Playwright's browsers are installed on every run, they are not cached

**Artifacts:**
- Playwright HTML report of all shards, merged (retained for 7 days)
- blob report of each shard (1 day), backend log of a failed shard (3 days)

### `app-accessibility.yml`

The axe scan of every page (`app/tests/e2e/accessibility.spec.ts`), **on request only**: it takes ten
minutes and more, so `app-e2e.yml` leaves it out (`playwright.config.ts` ignores it unless `A11Y=1`).
It runs from the Actions tab (*Run workflow*), or on a pull request that carries the `a11y` label - when
the label is added and on every push after it. A pull request without the label gets a skipped job.

It has no path filter, and it is not, and must not be made, a required check. It needs no backend: the
spec answers every `/api/*` request itself. It runs in the Playwright image the baseline was recorded in
(`mcr.microsoft.com/playwright`, tag and digest to be kept in step with `@playwright/test`), builds and serves the
production build, scans, holds the
app to `app/tests/e2e/accessibility/baseline.json` (a violation outside it fails the run, and so does a
baseline entry that is no longer found), and writes the baseline's size and this run's result to the
run's summary page; the scans' results are uploaded as an artifact, to re-record the baseline from. See
`app/ACCESSIBILITY.md`.
