# Writing the documentation

How the pages are organised, what is checked by a test, and the conventions that keep them one voice.

## Where a page goes

| Group (the `:caption:` of a toctree in `index.md`) | What is in it | Audience |
| --- | --- | --- |
| Get started | the shortest path to a first call on every surface (`usage/quickstart.md`), the words (`usage/concepts.md`), and the page that says which surface to choose (`usage/index.md`) | a new user |
| Guides | how to do one thing: a page per task (the Python examples, interpolation, station history, station ids, units, export, large requests) and the web app's page | a user |
| Reference | what holds for one surface or format, to look up: the Python API, the generated API reference (`library/`), the command line, the REST API, the MCP server, the settings and options, the compact format | a user looking something up |
| Data | what is served: the overview, the parameter glossary, the quality flags, the time zones, one page per provider and network (`data/`) | a user choosing data |
| Run and fix | running it yourself and what to do when it fails: Docker, scheduling, troubleshooting, known issues (problems of one machine) | an operator |
| Project | compatibility and migrating, the changelog, how to work on the code, add a provider and write these pages (`contribution/`), the licence | a contributor, or a user upgrading |

A group says what a page is for, not where its file is. A fact is told once and linked from the other places.

<details>
<summary>

### Groups, the side menu, and pages that move

</summary>

The groups are the root `index.md`'s toctrees, whose captions the app shows as the headings of the side menu; a page is
in exactly one toctree. The app's header for the documentation has four parts, each with a side menu of its own:
**Data** and **Web app** are the toctrees of those sections, **API reference** is the group captioned `Reference`, and
**Guides** is every other group (`app/app/utils/docs-navigation.ts`).

The menu shows at most two levels: the pages below a page appear while the reader is on it or below it, and on a page of
a provider the menu is that provider's. The files stay where they are (most of the pages of the first four groups are in
`usage/`).

A page is a tutorial, a how-to, a reference or an explanation, and says which by what it opens with; do not mix them
within a page where a link will do. The REST API's pages of topics own the problem types and the limits, the settings
page the settings and options, the CLI pages the options of each command.

A page that moves leaves a heading behind, so that the links to its sections still land somewhere: `usage/restapi.md`
keeps the headings it had, each as a fourth-level heading (which the search and "On this page" leave out) with a link to
where its text went (`tests/test_docs_topic_pages.py`), and the README and PyPI link to the pages by name.

</details>

## The page of a REST endpoint

An endpoint has a page under `usage/restapi/` (`values.md` is the pattern, GH-5030), named in the hidden toctree at
the end of `usage/restapi.md`. In this order:

1. one sentence;
2. the method and address;
3. one real call with its answer (a fixed past window, run against the hosted server) between `<!-- example -->` and
   `<!-- /example -->`, which a wide screen shows beside the text, with the
   [same request in each way](#one-request-in-several-ways) in it;
4. then the parameters in groups, the answer, the errors, more calls.

Short sentences; what few readers need is folded away in `<details>`.

The parameters stand between `<!-- parameters -->` and `<!-- /parameters -->`, one list entry each:

```markdown
- **`rank`** · whole number, 1 to 1000000 · optional

  The nearest so many stations that have values. Example: `rank=3`
```

`tests/test_docs_endpoint_pages.py` holds name, type, allowed values, bounds and default to the OpenAPI document
(`tests/ui/openapi.snapshot.json`) and each example to the request model: add the page to its `PAGES`. A parameter
that `values` has as well has the same words there, unless `OWN_WORDS` of the test says the endpoint treats it
differently. A test cannot judge a sentence, so read each against the code.

## The pages of the command line

`usage/cli.md` is the start, and the commands are grouped on the pages under `usage/cli/`, named in its hidden toctree.
Its table of commands names the page of each command. An option stands once, on the page where a reader looks for it, in a block that names
every command that has it:

```markdown
<!-- options: values statistics -->
<!-- parameters -->

- **`--region`** · text · optional

  A region as the provider writes it.

<!-- /parameters -->
<!-- /options -->
```

An entry may name several options that share type and default. An option with more than ten choices is typed
`one of the quantities below` and lists them folded. `--format` is one entry on `output.md` with a table of the
formats of each command between `<!-- formats -->` marks. On the pages of shared options (`output.md` and
`select.md`) each entry ends with a line `Commands: ...` naming the block's commands. `tests/test_docs_cli_pages.py` holds the names, types,
allowed values, bounds and defaults to the command line, and requires every option of every command once. A test cannot
judge a sentence, so read each against the code.

## One request in several ways

Where a page shows the same request from Python, the command line, REST or an MCP call, put them between
`<!-- tabs -->` and `<!-- /tabs -->`, each after its label on a line of its own. No HTML is needed, and GitHub, "Copy
page" and `llms-full.txt` show them one after the other, with their labels:

````markdown
<!-- tabs -->

**Python**

```python
...
```

**Command line**

```bash
wetterdienst values ...
```

<!-- /tabs -->
````

In the app they are tabs, and the reader's choice holds for every block of every page. The labels are `**Python**`,
`**Command line**`, `**REST**` and `**MCP**`; the first is shown to a reader who has chosen none, so a guide starts
with Python and an endpoint's page with REST. A variant holds sentences and code blocks (a `{code-cell}` too), at least
one of them; a heading, a note or HTML fails the build of the pages, as does a block that is not closed.
`tests/test_docs_tabs.py` holds the variants of a block to the same provider, network, parameters, stations and time
window, so write each of them out. In the Python of a block `parameters` is a list of strings, also for one entry, on one
line where it fits the narrow column and otherwise one entry a line, which the same test holds:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/climate_summary/precipitation_amount",
    ],
)
```

A few other parts of a page have a layout of their own in the app and are plain Markdown elsewhere: `<!-- example -->`
(the call and answer of an endpoint), and on the home `<!-- intro -->`, `<!-- demo -->`, `<!-- cards -->` and
`<!-- tasks -->`. None of them holds a note or a warning.

The live example of interpolation and summary stands between `<!-- live-estimate interpolation -->` (or `summary`, which it then opens with) and
`<!-- /live-estimate -->`. What stands between the marks is the example as text, a table, which GitHub, "Copy page" and `llms-full.txt` show;
the app shows `DocsLiveEstimate.vue` in its place, which draws its own table. The example opens with a recorded answer of the API
(`app/app/data/live-estimate-example.json`), which `tests/unit/live-estimate-example.test.ts` holds the pages' tables to. To record it anew, run
`uv run wetterdienst restapi --listen 127.0.0.1:7890` and, in `app/`, `node scripts/record-live-estimate.mjs http://127.0.0.1:7890`, then update the
tables.

## Samples

Show the simplest call first and add one idea per sample. The same example data runs through the pages: DWD
observation, the daily `climate_summary`, `temperature_air_mean_2m`, station `01048` (Dresden-Klotzsche), and the
default address of the API, `localhost:7890`.

| Kind | What the tests do with it |
| --- | --- |
| a `{code-cell}` | a Python block whose output the app shows; use it where the output is the point |
| a Python block | run by `tests/test_docs_samples.py` (marker `remote`), in order, in one namespace |
| a `wetterdienst ...` command | parsed by the command line itself, offline |
| an `http` or `curl` request | checked against the OpenAPI document, offline |
| a table printed in a comment | compared with what the statement prints; write only cells the result has |
| a JSON sample on the REST page | has the members the code has (`{...}` leaves an object out) |

A renamed option fails the test, so the pages cannot keep it.

<details>
<summary>

### Cells, extras and statements that are meant to fail

</summary>

- A `{code-cell}` is a Python block whose output the app shows, as recorded when `tests/test_docs_samples.py` runs it
  (see [below](#cells-that-fail)). Recording needs the network.
- A cell that calls something an extra brings (`filtered_by_sql`, `interpolate`, wradlib) needs that extra where it is
  run: `.github/workflows/install.sh testing`, which the test jobs run, installs them, and a test fails until it lists
  the extra a cell calls.
- Every Python block of a page is run in order and in one namespace, as the notebook pages are, so a block may use what
  an earlier one defined.
- A statement that is meant to fail says so in the comment before it, `# raises InvalidParameterError`; a block that
  cannot run (an InfluxDB that is not there) is named in `NOT_RUN` of that test, with the reason.

</details>

## What is tested, so that it need not be re-read

`tests/test_docs.py` holds the provider pages to the metadata (resolutions, datasets, parameters, units, descriptions),
the limits table to the settings, the environment variables and extras named to those that exist, the formatter table
to the signatures and the overview to the registry. `tests/test_docs_settings_pages.py` holds the lists of settings and
options to `Settings` and `Options` (names, variables and defaults), and `tests/test_docs_samples.py` the samples. Add
a check to one of them when you write a table of something the code knows; prefer that to a sentence that has to be
remembered.

## Numbers and names

- Do not write a count that changes without a change of ours: the stations of a provider, the files of a source. Say
  "more than 5000" or leave it out. A count the code states (providers, parameters of a dataset) is tested or derived.
- Use the canonical parameter names and the vocabulary of the REST API (underscores) and the command line (hyphens),
  see [one vocabulary](../usage/restapi/requests.md#one-vocabulary).
- State what the code does, not what was meant: check the sentence against the code before it goes in, and re-read the
  whole claim when you edit one that is there.

## Links

Link pages by their path (`[Settings](settings.md#options)`), and to a heading no deeper than the third level, which
are the ones with an anchor. External links are checked weekly by `docs.yml` (lychee, over `docs/**/*.md` and the
README; the address of your own machine and the hosts of examples are left out there); a pull request converts every
page, so a broken link to a page or an anchor, or an unreadable directive, is a red check.

## Cells that fail

The app does not execute a cell: it shows the output recorded for it, where the cell's code is still the code that
printed it, and none where nothing was recorded. The release of the app records them:

```bash
WD_DOCS_RECORD=<file> uv run pytest -m remote tests/test_docs_samples.py -k record_the_outputs
```

A provider that is down costs its own cells their output and does not stop the release.

<details>
<summary>

### Limits, what a recording holds and the nightly run

</summary>

The job `docs_outputs` of `docker-publish-app.yml` runs the command on the tagged commit and hands the file to the
image's build. Nothing of it is committed.

A cell has 90 seconds; the file is written after every cell; only the pages that have a cell are run; the job's step has
15 minutes and keeps what was recorded by then. A provider that does not answer costs its own cells their output: the
summary of the job lists the cells without one (`python -m tests.docs_outputs_report <file>`), with a warning where less
than 80 % have one.

The paths of the machine are taken out of the text, an output that still names one is not shown, and the build cuts an
output at 60 lines or 8000 characters. A frame is recorded as a table of ASCII characters that keeps each row on one
line, as the web font of the pages has no box-drawing characters and a browser would draw them from a font of another
width.

A recorded cell that raises fails the test, an outage of a provider included; the file keeps it with its error and no
output. A statement that is meant to fail says so in the comment before it (`# raises InvalidParameterError`) and is not
a failure.

Every Python block of every page is also run, in order and in one namespace, by `test_python_samples_run` of the same
file, which the nightly remote run of `tests.yml` starts (its matrix is `continue-on-error`, so a red run is read, not
blocking).

</details>

## Building

```bash
uv run pytest tests/test_docs.py tests/test_docs_samples.py            # offline
uv run pytest -m remote tests/test_docs_samples.py                     # runs the Python samples
```

### The pages in the app

The app converts this Markdown and serves it at `https://wetterdienst.eobs.org/docs` (GH-3419); there is no other build of
the pages. Nothing it reads is committed:

```bash
uv run poe "docs:generate"   # the API reference, the parameter glossary and the tables, into .docs-generated/
cd app && pnpm install && pnpm dev    # the pages are at http://localhost:4000/docs/usage/restapi
```

An edit of a page needs a restart of `pnpm dev`. Links, anchors and generated pages are checked by
`pnpm exec vitest run --project unit tests/unit/docs-tree.test.ts`.

<details>
<summary>

### Where generated pages are missing, the strict check and outputs

</summary>

Where `.docs-generated/` is not there (a local `pnpm dev` that did not run the generator), the pages that need it say so;
the app image (`prod` target) never lacks it: its `docs` stage (`docker/app.Dockerfile`, Python in a build stage only,
the `docs` group without extras) runs the generator and fails the image build where a page is missing. The `dev` target
of `compose.yml` has no docs stage and no `docs/` (its pages are the one that says the documentation is not part of the
build), so read the pages with `pnpm dev` from a checkout.

Every link, anchor, `{term}`, `{ref}` and generated page of every page is checked by the test above, with
`WD_DOCS_STRICT=1` as `docs.yml` runs it: then a page that asks for a generated page that is not there fails it too. A
link to another page is a relative path of the file, as above; the generator writes `docs:library/core.md#anchor` for the
objects of the API reference, which is the same from the root of `docs/`.

The outputs of the `{code-cell}` blocks are what
`WD_DOCS_RECORD=.docs-generated/outputs.json uv run pytest -m remote tests/test_docs_samples.py -k record_the_outputs`
writes, which the release of the app does ([Cells that fail](#cells-that-fail)); run it by hand to see the outputs in
`pnpm dev`. A build without the file, a pull request's image included, shows the code alone.

</details>

## Changelog

A changelog entry (a file of `changelog.d/backend/`, see its `README.md`) is for a page that stated something wrong,
not for a new or reorganised page.
