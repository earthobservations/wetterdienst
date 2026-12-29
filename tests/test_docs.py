# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the documentation."""

import re
import sys
import tomllib
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
from itertools import takewhile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from wetterdienst import Wetterdienst
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.metadata.renamed_options import OLD_OPTIONS

sys.path.insert(0, str(Path(__file__).parent.parent / "docs" / "_gen"))
import provider_pages

if TYPE_CHECKING:
    from wetterdienst.model.metadata import ResolutionModel
    from wetterdienst.model.unit import UnitConverter

ROOT = Path(__file__).parent.parent
PROVIDER = Path(ROOT / "src" / "wetterdienst" / "provider")
COVERAGE = Path(ROOT / "docs" / "data" / "provider")
README = ROOT / "README.md"
DOCS = ROOT / "docs"

EXCLUDE_PROVIDER_NETWORKS_FILES_STARTSWITH = ["_", ".", "metadata"]

# Networks that expose no `metadata` attribute, and so declare no resolutions for the docs tests to
# compare. Named rather than merely skipped: the skip is keyed on an attribute, so a rename would drop
# a provider out of all four comparisons *and*, because it lands in `skipped`, exempt its published
# pages from the page side of `test_docs_cover_every_resolution` -- all 88 pages could go to none
# checked with every test still passing. `dwd/alerts` is a CAP warnings feed and `dwd/storm_cells` a feed of
# KONRAD3D scans, neither with a timeseries model.
NETWORKS_WITHOUT_A_METADATA_MODEL = {("dwd", "alerts"), ("dwd", "storm_cells")}

# The request classes of the point lookups, which are in no registry: `library/api.md` documents them all the same.
POINT_LOOKUP_CLASSES = {"wetterdienst.provider.dwd.kostra.api.DwdKostraRequest"}

# Providers that are excluded from the docs. "*" is a wildcard.
EXCLUDE_PROVIDER_NETWORKS = {
    "eumetnet": "*",
    "dwd": ["radar"],
}


@pytest.mark.remote
def test_readme() -> None:
    """Test to make sure that the wetterdienst example code in the README works.

    The README has no ``>>>`` prompts, so ``doctest.testfile`` found nothing to run in it and passed whatever
    the example did; the fenced Python blocks are run instead.
    """
    blocks = re.findall(r"^```python\n(.*?)^```", README.read_text(encoding="utf8"), flags=re.DOTALL | re.MULTILINE)
    assert blocks, "the README holds no Python example"
    namespace: dict = {}
    for block in blocks:
        exec(compile(block, str(README), "exec"), namespace)  # noqa: S102
    # the table the example prints, the flood of August 2002 at Zinnwald-Georgenfeld
    assert namespace["values"]["value"].to_list() == [67.9, 312.0, 26.3]


def test_data_coverage() -> None:
    """Test to make sure that the docs correctly cover provider data."""

    def _check_startswith(name: str, startswith: list[str]) -> bool:
        return any(name.startswith(sw) for sw in startswith)

    for provider in PROVIDER.glob("*"):
        if (
            not provider.is_dir()
            or _check_startswith(provider.name, EXCLUDE_PROVIDER_NETWORKS_FILES_STARTSWITH)
            or EXCLUDE_PROVIDER_NETWORKS.get(provider.name) == "*"
        ):
            continue
        assert Path(COVERAGE / provider.name).is_dir()
        provider_readme = Path(COVERAGE / provider.name / "index.md")
        assert provider_readme.exists()
        provider_readme_content = provider_pages.expand(provider_readme.read_text(encoding="utf8"))
        for network in provider.glob("*"):
            if (
                not network.is_dir()
                or _check_startswith(network.name, EXCLUDE_PROVIDER_NETWORKS_FILES_STARTSWITH)
                or network.name in EXCLUDE_PROVIDER_NETWORKS.get(provider.name, [])
            ):
                continue
            assert f"{network.name}/index.md" in provider_readme_content
            assert Path(COVERAGE / provider.name / network.name).is_dir()
            network_readme = Path(COVERAGE / provider.name / network.name / "index.md")
            assert network_readme.exists()
            network_readme_content = provider_pages.expand(network_readme.read_text(encoding="utf8"))
            # check docs consistency
            for resolution in Path(COVERAGE, provider.name, network.name).glob("*"):
                if resolution.name == "index.md":
                    continue
                assert f"{resolution.stem}{resolution.suffix}" in network_readme_content


# The MyST directives whose body is markdown, so a table inside one is documentation: admonitions,
# layout containers, and the table wrappers -- `{table}` exists only to give a markdown table a
# caption, so wrapping a `#### parameters` table in one is the likeliest next step on these pages.
# `_prose_lines` explains why anything unlisted is read as code instead.
_MARKUP_DIRECTIVES = frozenset(
    [
        "admonition",
        "csv-table",
        "figure",
        "list-table",
        "table",
        "toggle",
        "attention",
        "caution",
        "danger",
        "error",
        "hint",
        "important",
        "note",
        "seealso",
        "tip",
        "warning",
        "card",
        "container",
        "div",
        "dropdown",
        "grid",
        "grid-item",
        "grid-item-card",
        "margin",
        "sidebar",
        "tab-item",
        "tab-set",
    ],
)


def _prose_lines(path: Path) -> Iterator[str]:
    """Yield the lines of a docs page that sit outside a fenced code block.

    A ``#`` comment inside a fence is not a heading, and reading one as a level-1 heading would close
    the dataset section it sits in -- dropping every row below it out of its dataset, so that the
    descriptions test silently stops comparing them. Which is the skip this module exists to stop,
    and the reason the fence is stripped here rather than in each parser.

    A fence hides its contents unless it opens one of the markdown containers in
    `_MARKUP_DIRECTIVES`. A table inside a ``:::{note}`` or a `````{note}`` -- both legal -- is
    published documentation and has to be parsed; skipping it dropped the table and reported the
    absence as a missing row somewhere else entirely, which is the authoring trap this guard exists to
    remove rather than add. The backtick spelling is the one this tree writes, four times, in
    `docs/usage` and on `dwd/phenology`'s index; the colon spelling it writes once, in the warning on
    `dwd/road` 15_minutes.

    The list decides the default rather than the exception, because the two mistakes do not cost the
    same. A code body read as markdown puts a ``#`` comment where a level-1 heading goes, which
    closes the dataset section and makes the descriptions test compare *nothing* -- silent, and this
    module exists to stop that. A markdown container left off the list drops its tables instead,
    which the presence tests report. So an unrecognised directive is read as code: ``{code-block}``,
    ``{literalinclude}``, ``{doctest}``, ``{eval-rst}`` and the ``{code-cell}`` this repo
    opens 57 times all hold code, and a name nobody here has used yet is likelier to be another of
    those than another admonition.

    The open fences are a stack, so a code block nested in a directive still hides its own contents,
    and a closing fence is a bare marker at least as long as the one it closes: a three-backtick line
    inside a four-backtick block is content rather than the end of it.
    """
    fences: list[tuple[str, int, bool]] = []
    for line in provider_pages.expand(path.read_text(encoding="utf8")).splitlines():
        marker = re.match(r"\s*(`{3,}|~{3,}|:{3,})\s*(\S*)", line)
        # a backtick fence's info string may hold no backtick, so a line that merely *starts* with a
        # long inline code span is prose, and falls through to be yielded as such. Reading it as a fence
        # pushed one that the run closing that span could not close -- its own info string is not empty
        # -- and swallowed the rest of the page: loud on a resolution page, silent on a network index,
        # where only the glossary test runs. This module's own changelog entries are written that way
        inline_span = marker is not None and marker.group(1)[0] == "`" and "`" in line[marker.end(1) :]
        if marker and not inline_span:
            char, length, info = marker.group(1)[0], len(marker.group(1)), marker.group(2)
            closes = not info and bool(fences) and char == fences[-1][0] and length >= fences[-1][1]
            if closes:
                fences.pop()
            elif not fences or fences[-1][2]:
                name = info[1:].removesuffix("}").casefold() if info.startswith("{") else ""
                directive = name in _MARKUP_DIRECTIVES
                fences.append((char, length, directive))
            # else: a marker inside a code fence is literal content, not a fence of its own. Reading
            # it as one left the stack permanently open and dropped every line below it -- a whole page
            # for a ```text block showing a ~~~ or an unclosed :::{note}
            continue
        if not any(not directive for _, _, directive in fences):
            yield line


def _parameter_rows(path: Path) -> list[list[str]]:
    """Extract the rows of every parameter table in a provider docs page."""
    lines = _prose_lines(path)
    rows = []
    in_table = False
    for line in lines:
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "name" and "original name" in cells:
            in_table = True
            continue
        if in_table and not all(set(cell) <= {"-", ":"} for cell in cells):
            rows.append(cells)
    return rows


def test_docs_parameters_link_to_glossary() -> None:
    """Test that every documented parameter is canonical and links to the glossary.

    This is what keeps the provider tables honest: a parameter renamed in a provider's metadata
    but not in its docs page shows up here rather than silently documenting a name that no longer
    exists.
    """
    errors = []
    for path in sorted(COVERAGE.glob("**/*.md")):
        page = str(path.relative_to(COVERAGE))
        for cells in _parameter_rows(path):
            match = re.fullmatch(r"\{term\}`([a-z0-9_]+)`", cells[0])
            if not match:
                errors.append(f"{page}: {cells[0]!r} does not link to the glossary")
            elif match.group(1) not in PARAMETERS:
                errors.append(f"{page}: {match.group(1)!r} is not a canonical parameter")
    assert not errors, "\n".join(errors)


# the dataset a row is filed under when no `###` section is open. `_heading_datasets` closes the
# section on any heading of level 1 or 2, and this tree has `## Notes` and the like, so a parameter
# table placed after one used to be dropped on the floor -- the last silent skip of the class this
# module is about. Filed under a name the model can never declare, so the orphan check reports it.
_NO_SECTION = "<no dataset section>"


def _is_metadata_heading(line: str) -> bool:
    """Say whether a heading opens a ``metadata`` table, at whatever level and in whatever case.

    `dwd/mosmix` hourly writes ``#### Metadata`` where every other page writes ``#### metadata``, and
    `_heading_datasets` already tolerates that page's capitalisation, so both readers below do too.
    """
    return line.lstrip("#").strip().strip("#").strip().casefold() == "metadata"


def _heading_datasets(line: str, current: list[str]) -> list[str]:
    """Name the datasets a heading opens, for the two parsers below.

    ``### <name>`` opens a dataset section, ``#### parameters`` and the like stay inside the one it
    is in, and anything shallower closes it -- a page carries its own resolution-level ``##
    metadata`` table, whose rows belong to no dataset. Shared so that the two parsers cannot answer
    this differently, which is how one of them came to read that table as a dataset.

    The name is taken by stripping the hashes rather than by slicing past ``### ``, because a closing
    ATX sequence -- ``### data ###`` -- is valid and renders identically, and ``###data`` is too. The
    31 sections that carry no ``#### metadata`` table to name their dataset are the ones that would
    have paid for it.
    """
    level = len(line) - len(line.lstrip("#"))
    if level == 3:
        return [line.lstrip("#").strip().strip("#").strip()]
    if level >= 4:
        return current
    return []


def _section_datasets(path: Path) -> list[list[str]]:
    """Return the datasets each ``###`` section names, one entry per section, in page order.

    A first pass, so that the row parser below does not depend on the ``#### metadata`` table coming
    before the ``#### parameters`` one. A section naming no dataset falls back to its heading text,
    which is the dataset name on the 31 sections that carry no metadata table at all. A ``###``
    outside the page's ``## datasets`` block gets an empty entry rather than none, so that this walk
    and the row parser's stay in step over the same lines -- and so that rows under a prose heading
    are filed under no dataset and reported, rather than under the heading as though it named one.

    By position rather than by heading text, because two sections can share a heading while naming
    different datasets. Keyed by text, the later one won and the earlier one's rows were filed under
    its datasets -- and `_metadata_tables` reads the same page positionally, so the two parsers came
    out disagreeing, which is what sharing `_heading_datasets` is supposed to prevent.
    """
    sections: list[list[str]] = []
    # tracked separately from `sections` being non-empty: a `## Notes` after the last `###` closes the
    # section, and a metadata table under it was renaming that section's dataset -- while
    # `_metadata_tables` kept the right name, so the two parsers came out disagreeing
    section_open = False
    in_datasets = False
    in_metadata = False
    under_metadata = False
    for line in _prose_lines(path):
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            if level <= 2:
                # all 269 dataset sections in the tree sit under a `## datasets`, so a `###` anywhere
                # else is prose -- `metno/frost` already writes `## Notes` -- and calling it a dataset
                # would report the opposite of what happened
                name = line.lstrip("#").strip().strip("#").strip()
                in_datasets = level == 2 and name.casefold() == "datasets"
            if level == 3:
                # an entry per `###` either way, empty for a prose one, so that this walk and the row
                # parser's stay index for index in step over the same `_prose_lines`
                sections.append(_heading_datasets(line, []) if in_datasets else [])
                section_open = in_datasets
            elif level < 3:
                section_open = False
            under_metadata = _is_metadata_heading(line)
            in_metadata = False
            continue
        if not line.startswith("|"):
            in_metadata = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[:1] == ["property"]:
            in_metadata = section_open and under_metadata
            continue
        if in_metadata and cells[:1] == ["name"] and len(cells) >= 2:
            sections[-1] = [name.strip() for name in cells[1].split(",")]
    return sections


def _malformed_parameter_tables(path: Path) -> list[str]:
    """Return a line per parameter table or row that `_documented_descriptions` cannot read.

    It skips a row whose cell count does not match its header -- the column it wants is either absent
    or shifted -- and a table whose header has no ``description`` column at all. Dropping any of them
    silently made the presence test report the opposite of what happened: a row plainly on the page
    came out as "declares X, which it does not document", or a whole table as "parses to no parameter
    row at all". Forgetting a trailing ``constraints`` cell, leaving an unescaped ``|`` in a
    description, or omitting the column are all likelier slips than omitting a row, so the report has
    to name the real one. Every table in the tree has a ``description`` column and every row matches
    its header today.
    """
    malformed = []
    header = None
    for line in _prose_lines(path):
        if line.startswith("#") or not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] == "name" and "original name" in cells:
            header = cells
            # both columns, because `_documented_column` drops every row of a table that lacks the one
            # it is asked for: a table losing `unit` made the units test compare nothing and no other
            # test noticed, which is the hole this check closes for `description`
            missing = [wanted for wanted in ("description", "unit") if wanted not in cells]
            if missing:
                malformed.append(f"a parameter table has no {missing} column: {cells}")
            continue
        if header is None or all(set(cell) <= {"-", ":"} for cell in cells):
            continue
        if len(cells) != len(header):
            name = re.sub(r"\{term\}`([^`]+)`", r"\1", cells[0])
            malformed.append(f"{name}: {len(cells)} cells against a header of {len(header)}")
    return malformed


def _documented_descriptions(path: Path) -> dict[tuple[str, str, str], list[str]]:
    """Return {(dataset, canonical name, original name): descriptions} for one provider docs page."""
    return _documented_column(path, "description")


def _documented_units(path: Path) -> dict[tuple[str, str, str], list[str]]:
    """Return {(dataset, canonical name, original name): unit cells} for one provider docs page."""
    return _documented_column(path, "unit")


def _parameter_table_rows(path: Path) -> Iterator[tuple[list[str], list[str], list[str]]]:
    """Yield (datasets, header cells, row cells) for every parameter-table row on one docs page.

    Shared by the two parsers below so that they cannot disagree about which rows exist, under which
    dataset, or which rows are malformed enough to skip -- the disagreement `_heading_datasets` was
    extracted to end, one level further in. The dataset resolution is `_documented_column`'s, whose
    docstring explains why it comes from the section's `name` row rather than its heading.
    """
    sections = _section_datasets(path)
    index = -1
    datasets: list[str] = []
    header = None
    for line in _prose_lines(path):
        if line.startswith("#"):
            if len(line) - len(line.lstrip("#")) == 3:
                # the section's own answer, by position; `_heading_datasets` still answers for the
                # `####` headings inside it and for anything that closes it
                index += 1
                datasets = sections[index]
            else:
                datasets = _heading_datasets(line, datasets)
            header = None
            continue
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] == "name" and "original name" in cells:
            header = cells
            continue
        if header is None or all(set(cell) <= {"-", ":"} for cell in cells) or len(cells) != len(header):
            # a row with more cells than its header reads every column shifted, so it is left to
            # `_malformed_parameter_tables` rather than compared as though the cells lined up
            continue
        yield datasets or [_NO_SECTION], header, cells


def _row_names(header: list[str], cells: list[str]) -> tuple[str, str]:
    """Return the (canonical, original) pair a parameter row names, the glossary markup stripped."""
    name = re.sub(r"\{term\}`([^`]+)`", r"\1", cells[header.index("name")])
    return name, cells[header.index("original name")]


def _documented_order(path: Path) -> dict[str, list[tuple[str, str]]]:
    """Return {dataset: [(canonical name, original name)]} in the order the page lists them.

    Ordered where `_documented_column` is keyed, because the order is itself a property the tables
    carry and nothing compared it: 41 of 271 tables listed their rows in an order the model does not
    declare, and each was read by every other test without complaint (GH-1980).
    """
    ordered: dict[str, list[tuple[str, str]]] = {}
    for datasets, header, cells in _parameter_table_rows(path):
        for dataset in datasets:
            ordered.setdefault(dataset, []).append(_row_names(header, cells))
    return ordered


def _documented_column(path: Path, column: str) -> dict[tuple[str, str, str], list[str]]:
    """Return {(dataset, canonical name, original name): cells of `column`} for one docs page.

    A list, not a string: a table can carry the same row twice, which is how `dwd/mosmix` hourly and
    `imgw/meteorology` daily came to hold a stale row beside its replacement. Overwriting would keep
    only the last of them and compare nothing against the rest, so the parser keeps all of them and
    `test_docs_parameter_tables_hold_the_parameters_the_dataset_declares` reports the repeat.

    Keyed by dataset as well: one page can document the same parameter in two datasets with
    different wording, e.g. daily ``snow_depth`` in climate_summary and in water_equivalent.

    The dataset comes from the ``name`` row of the section's own metadata table rather than from
    its ``###`` heading, for two reasons. `dwd/mosmix` heads its sections ``Small`` and ``Large``
    while the datasets are ``small`` and ``large``, so a heading-keyed parse matched nothing on
    that page and every row on it went unchecked. And `dwd/derived` monthly documents
    ``cooling_degreehours_13``, ``_16`` and ``_18`` in one section, saying so in that row, because
    the three carry identical parameters -- keying on it registers the rows under all three rather
    than forcing three copies of the table.

    Resolved in a first pass over the page, by `_section_datasets`, so that a section putting its
    ``#### parameters`` table before its ``#### metadata`` one -- valid, and equally good
    documentation -- is read the same way. A single pass could only use a ``name`` row it had already
    seen, which filed every row of such a section under the raw heading instead: exactly the sort of
    disagreement between the two parsers that sharing `_heading_datasets` was meant to end.
    """
    documented: dict[tuple[str, str, str], list[str]] = {}
    for datasets, header, cells in _parameter_table_rows(path):
        # a table without the column asked for is skipped whole rather than read with a shifted
        # index: losing `unit` made the units test compare nothing, which `_malformed_parameter_tables`
        # now reports
        if column not in header:
            continue
        name, original = _row_names(header, cells)
        for dataset in datasets:
            documented.setdefault((dataset, name, original), []).append(cells[header.index(column)])
    return documented


def _resolution_pages() -> tuple[list[tuple[str, str, object, Path]], set[tuple[str, str]]]:
    """Return ([(provider, network, resolution model, docs page)], the networks that were skipped).

    The page is where it belongs, whether or not it is there -- `test_docs_cover_every_resolution`
    below is what says it is, so that the three tests after it can assume the pages exist and report
    mismatches rather than absences. `dwd/radar` and `dwd/alerts` carry no metadata model at all, so
    they declare no resolutions and do not appear here. `EXCLUDE_PROVIDER_NETWORKS` is applied for
    the same reason `test_data_coverage` applies it -- `dwd/radar` is deliberately undocumented, and
    it already has a `metadata/` package, so the day it grows a metadata model the two tests in this
    module would otherwise contradict each other and one of them would have to fail.

    The networks in `NETWORKS_WITHOUT_A_METADATA_MODEL` come back as skipped beside the pages,
    because a network that was never walked declares nothing here, and the page-side half of
    `test_docs_cover_every_resolution` would otherwise read any resolution page published for it as
    naming a resolution the model does not declare.

    A network that cannot be imported fails here rather than being skipped: a missing package, a
    `metadata.py` that makes `build_metadata_model` raise, or a mistyped import in a provider's
    `api.py` would otherwise excuse that provider from all four tests below.
    """
    from wetterdienst import Wetterdienst  # noqa: PLC0415
    from wetterdienst.ui.core import resolve_network  # noqa: PLC0415

    pages: list[tuple[str, str, object, Path]] = []
    skipped: set[tuple[str, str]] = set()
    for provider, networks in Wetterdienst.registry.items():
        excluded = EXCLUDE_PROVIDER_NETWORKS.get(provider, [])
        if excluded == "*":
            continue
        for network in networks:
            if network in excluded:
                continue
            api = resolve_network(provider, network)
            metadata = getattr(api, "metadata", None)
            if metadata is None:
                if (provider, network) not in NETWORKS_WITHOUT_A_METADATA_MODEL:
                    msg = (
                        f"{provider}/{network} exposes no `metadata`, so none of the docs tests read it. "
                        f"Add it to NETWORKS_WITHOUT_A_METADATA_MODEL if that is intended."
                    )
                    raise AssertionError(msg)
                skipped.add((provider, network))
                continue
            pages.extend(
                (provider, network, resolution, Path(COVERAGE / provider / network / f"{resolution.name}.md"))
                for resolution in metadata
            )
    return pages, skipped


def _documented_resolutions() -> list[tuple[str, str, object, Path]]:
    """Return the pairs of `_resolution_pages` whose page exists."""
    return [entry for entry in _resolution_pages()[0] if entry[3].exists()]


def test_docs_cover_every_resolution() -> None:
    """Test that every resolution the model declares has a docs page.

    The three tests below pair a resolution with its page and can only check the pages that exist, so
    a resolution added without one would be compared by nothing at all -- the same silent skip as a
    page that parses to nothing, which they do report. Asserting the page here keeps that reported
    once, rather than once per test or not at all. The reverse holds for the same reason: those tests
    walk the model, so a page whose resolution the model no longer declares stays published and unread.
    """
    pages, skipped = _resolution_pages()
    errors = [
        f"{provider}/{network}: {path.relative_to(ROOT)} does not exist"
        for provider, network, _, path in pages
        if not path.exists()
    ]
    # and the other way, because the three tests below iterate the model: a page for a resolution the
    # model no longer declares stays published, stays linked from its network index -- which is all
    # `test_data_coverage` asks of it -- and is read by nothing at all
    declared = {path for _, _, _, path in pages}
    for page in sorted(COVERAGE.glob("*/*/*.md")):
        if page.name == "index.md" or page in declared:
            continue
        provider, network = page.parts[-3], page.parts[-2]
        excluded = EXCLUDE_PROVIDER_NETWORKS.get(provider, [])
        if excluded == "*" or network in excluded or (provider, network) in skipped:
            continue
        errors.append(f"{provider}/{network}: {page.relative_to(ROOT)} names a resolution the model does not declare")
    assert not errors, "\n".join(errors)


def test_docs_parameter_descriptions_match_the_model() -> None:
    """Test that the docs description column agrees with the model.

    The model is the source: these descriptions used to live only in the markdown tables, where the
    REST API, MCP and CLI could not reach them and where the two copies drifted apart in both
    directions. Editing a description in the docs alone now fails here.
    """
    mismatches = []
    for provider, network, resolution, path in _documented_resolutions():
        documented = _documented_descriptions(path)
        # a generated table writes a shared part of the descriptions under it and adds to a description
        # (`test_generated_descriptions_keep_what_the_model_says` holds those)
        generated = _generated_dataset_names(path)
        for dataset in resolution:
            if dataset.name in generated:
                continue
            for parameter in dataset.parameters:
                # `quality` is compared like anything else: the presence test below requires the 25
                # rows that exist to be keyed right, so leaving their text alone would have been the
                # one thing about them nothing checked
                for shown in documented.get((dataset.name, parameter.name, parameter.name_original), []):
                    tag = f"{provider}/{network}/{resolution.name} {parameter.name}"
                    # a blank cell and a "-" both say "no text here", so they are read the same way --
                    # and either is still compared where the model has a description, which is the
                    # escape this replaced: no row writes either today and no parameter lacks a
                    # description, so waving them through could only have hidden one being dropped
                    if shown in ("", "-") and not parameter.description:
                        continue
                    if not parameter.description:
                        mismatches.append(f"{tag}: the page describes it, the model does not")
                        continue
                    if shown.rstrip(".") != parameter.description.rstrip("."):
                        mismatches.append(f"{tag}: docs {shown!r} != model {parameter.description!r}")
    assert not mismatches, "\n".join(_capped(mismatches, 20, "the report"))


# Spellings a page uses where the model names the unit differently. All four are questions of notation
# rather than of quantity, and GH-1980 is where they are settled: `kg/m²` and `mm` are equal for water
# and `kg/m²` is what DWD's MOSMIX documentation writes; `-` reads as "no unit" for a coded value whose
# model symbol is the unhelpful `sign [0..95]`; the docs write a Greek mu where the model writes a
# micro sign; and the model's Beaufort symbol is lower case. Listed rather than tolerated wholesale so
# that a cell naming a different *quantity* -- `mm/h` where the model says `millimeter_per_second`, a
# factor of 3600, or `Bft` where it says `meter_per_second` -- fails instead of hiding among them. The
# four cover all 42 cells that disagree; the three named below were the only wrong quantities.
_UNIT_SPELLINGS = frozenset(
    [
        ("kg/m²", "millimeter"),
        ("-", "significant_weather"),
        ("\u03bcS/cm", "microsiemens_per_centimeter"),
        ("Bft", "beaufort"),
    ],
)


def test_docs_parameter_units_name_the_quantity_the_model_declares() -> None:
    """Test that a documented unit is the model's unit, by name or by symbol or by a known spelling.

    The `unit` column was hand-written and compared by nothing, which is how three cells came to name a
    different quantity than the model declares. `dwd/observation` monthly and annual wrote `Bft` for
    `wind_gust_max`, which the model declares `meter_per_second` -- copied, it looks like, from the
    `wind_force_beaufort` row above, and the values are 12 to 28, so the model is right. `dwd/road`
    15_minutes wrote `mm/s` against a declared `millimeter_per_hour`, and there the *model* was the
    side at fault: that parser labels the BUFR units of what it decodes, BUFR gives
    `intensityOfPrecipitation` as `kg m-2 s-1`, and GH-1984 settled the declaration as
    `millimeter_per_second`. Because this test follows the model, that one declaration moved the page
    with it -- which is why it was never a claim that the page was the defect.

    Accepting `_UNIT_SPELLINGS` alongside the model's own name and symbol is what lets this run without
    reflowing 42 cells first: those four notations are real editorial choices for GH-1980 to settle,
    and holding them in a list keeps the check honest about which disagreements are tolerated. What it
    does not tolerate is a cell naming a different quantity, which is the only kind that misleads a
    reader about the numbers.
    """
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415

    converter = UnitConverter()
    wrong = []
    for provider, network, resolution, path in _documented_resolutions():
        documented = _documented_units(path)
        # a generated table leaves the cell of a quantity without a unit empty
        generated = _generated_dataset_names(path)
        for dataset in resolution:
            for parameter in dataset.parameters:
                key = (dataset.name, parameter.name, parameter.name_original)
                unit = converter.get_unit(parameter.unit, parameter.unit_type)
                for shown in documented.get(key, []):
                    if shown in (unit.name, unit.symbol) or (shown, parameter.unit) in _UNIT_SPELLINGS:
                        continue
                    if dataset.name in generated and not shown and unit.symbol == "-":
                        continue
                    wrong.append(
                        f"{provider}/{network}/{resolution.name}/{dataset.name} {parameter.name}: "
                        f"docs {shown!r}, model {unit.name!r} ({unit.symbol!r})",
                    )
    assert not wrong, "\n".join(_capped(wrong, 20, "the report"))


# The one grammar of the `constraints` column: `-` for unconstrained, bounds as `>=lo` and `<=hi` joined by a
# comma, and a set of admissible codes as `∈ {a, b, c}`. The model declares no range for a parameter, so the
# cells are prose, and what a test can hold them to is that one bound is not written two ways (`0-100` beside
# `>=0,<=100`), that an empty cell is no stand-in for `-`, and that a set is not escaped markup (GH-2006).
_CONSTRAINT = re.compile(r"^(?:-|>=-?\d+(?:\.\d+)?(?:,<=-?\d+(?:\.\d+)?)?|<=-?\d+(?:\.\d+)?|∈ \{-?\d+(?:, -?\d+)*\})$")


def test_docs_constraints_are_spelled_one_way() -> None:
    """Test that every `constraints` cell is `-`, bounds like `>=0,<=100`, or a set like `∈ {0, 1}`."""
    wrong = []
    for provider, network, resolution, path in _documented_resolutions():
        for (dataset, name, _original), shown in _documented_column(path, "constraints").items():
            wrong.extend(
                f"{provider}/{network}/{resolution.name}/{dataset} {name}: {cell!r}"
                for cell in shown
                if not _CONSTRAINT.match(cell)
            )
    assert not wrong, "\n".join(_capped(sorted(set(wrong)), 20, "the report"))


def test_docs_change_parameters_are_not_constrained_to_be_positive() -> None:
    """Test that a documented `*_delta_*` parameter is not constrained to `>=0`.

    A change is negative when the quantity falls: the 3-hour pressure change of GHCNh reads -6.8 to 7.4 hPa at
    Anchorage in 2023 (GH-2874), yet its row said `>=0`, which holds for an air pressure.
    """
    wrong = []
    for provider, network, resolution, path in _documented_resolutions():
        constraints = _documented_column(path, "constraints")
        for dataset in resolution:
            for parameter in dataset.parameters:
                if "_delta_" not in parameter.name:
                    continue
                key = (dataset.name, parameter.name, parameter.name_original)
                wrong.extend(
                    f"{provider}/{network}/{resolution.name}/{dataset.name} {parameter.name}: docs {shown!r}"
                    for shown in constraints.get(key, [])
                    if ">=0" in shown
                )
    assert not wrong, "\n".join(_capped(wrong, 20, "the report"))


def test_docs_stage_parameters_are_not_constrained_to_be_positive() -> None:
    """Test that a documented `stage*` parameter is not constrained to `>=0`.

    A stage is read against the datum of its gauge, so it is negative when the water stands below it: on
    2026-10-22 nine of the 737 `wsv/pegel` gauges with a reading were below zero (Schillig -250 cm, Rotterdam
    -35 cm), yet the row said `>=0` (GH-3242).
    """
    wrong = []
    for provider, network, resolution, path in _documented_resolutions():
        constraints = _documented_column(path, "constraints")
        for dataset in resolution:
            for parameter in dataset.parameters:
                if not parameter.name.startswith("stage"):
                    continue
                key = (dataset.name, parameter.name, parameter.name_original)
                wrong.extend(
                    f"{provider}/{network}/{resolution.name}/{dataset.name} {parameter.name}: docs {shown!r}"
                    for shown in constraints.get(key, [])
                    if ">=0" in shown
                )
    assert not wrong, "\n".join(_capped(wrong, 20, "the report"))


def _documented_unit_spellings(
    resolution: "ResolutionModel",
    path: Path,
    converter: "UnitConverter",
) -> tuple[dict[str, list[str]], dict[str, dict[str, list[str]]]]:
    """Return how one docs page spells its units, as (rows per notation style, rows per notation).

    Walks the page's rows rather than the model's parameters, because a section naming several
    datasets registers one physical row under each of them: counting per parameter reported
    `dwd/derived` monthly's six long-form cells as twelve, and a maintainer acts on that number.

    Both maps hold `dataset/parameter` labels rather than counts, because the count alone does not say
    which rows to edit. `dwd/observation` hourly carries a `quality` row in four of its datasets, and
    those four were its whole long-form minority, so a report naming only the parameter spent its
    entire sample on four copies of `quality 'dimensionless'` and named none of the tables holding
    them.
    """
    declared = {
        (dataset.name, parameter.name, parameter.name_original): parameter
        for dataset in resolution
        for parameter in dataset.parameters
    }
    styles: dict[str, list[str]] = {"name": [], "symbol": []}
    notations: dict[str, dict[str, list[str]]] = {}
    for datasets, header, cells in _parameter_table_rows(path):
        if "unit" not in header:
            continue
        name, original = _row_names(header, cells)
        keys = [(dataset, name, original) for dataset in datasets]
        # the dataset that answers for the row, which is where a reader finds it: a section naming
        # several declares the same unit in each, so any of them locates the one physical table
        key = next((key for key in keys if key in declared), None)
        if key is None:
            # a row the resolution does not declare, which
            # `test_docs_parameter_tables_hold_the_parameters_the_dataset_declares` reports
            continue
        parameter = declared[key]
        unit = converter.get_unit(parameter.unit, parameter.unit_type)
        shown = cells[header.index("unit")]
        row = f"{key[0]}/{parameter.name}"
        notations.setdefault(unit.name, {}).setdefault(shown, []).append(row)
        if unit.name == unit.symbol:
            # no unit declares one string for both today; were one to, its cells could not be read as
            # either notation rather than the other, so they are left out of the style tally
            continue
        if shown == unit.name:
            styles["name"].append(f"{row} {unit.name!r}")
        elif shown == unit.symbol:
            styles["symbol"].append(f"{row} {unit.symbol!r}")
    return styles, notations


def test_docs_parameter_units_keep_one_spelling_per_page() -> None:
    """Test that a page's `unit` column writes a unit one way, in the model's names or its symbols.

    Two ways a page can contradict itself, both settled here. A page can write one unit two ways, so
    that the same quantity appears as `dimensionless` in one row and `-` in the next and a reader
    cannot tell whether the difference means anything. And a page can write most units as symbols and
    one of them long-form, which is the same inconsistency a column apart: the notation stops being
    the page's and starts depending on the row.

    Which of the two notations a page uses is a house style and stays the page's own: 22 pages are
    long-form throughout -- every `aemet`, `meteofrance`, `meteoswiss` and `metno/frost` resolution,
    20 between them, plus `dwd/phenology` annual and `dwd/derived` hourly -- and nothing here asks
    them to change.

    10 of the 88 pages failed one of the two, in 67 cells, every page symbol-majority with a
    long-form minority (GH-1980). 59 of them are the first defect, all `dimensionless` on the eight
    `dwd/observation` pages, which wrote that unit both ways. Only 13 of those 59 had the two
    notations in one table, a row or two apart; the other 46 sit in a table carrying no `-` at all, on
    a page that writes `-` for the same unit in another table. Both are the same contradiction to a
    reader working down a page, which is why this check is scoped to the page and a per-table one
    would have let 46 of the 59 stand. The remaining 8 cells are the second defect, on pages carrying
    no other notation of that unit anywhere: six `dimensionless` on `dwd/derived` monthly against `%`,
    `mm`, `°C`, `cm`, `°Cd` and `°Ch`, and two `percent` on `eccc/observation` daily against `°C`,
    `°Cd`, `mm`, `cm`, `km/h` and `°`, where only the page's notation style says they are wrong. Each
    was made to match the page it sits on rather than a convention chosen here.

    Page-scoped is also the limit of what this can hold. `dwd/derived` monthly now writes `-` for the
    dimensionless quantities it counts in, where its own hourly sibling writes `dimensionless` for the
    two it has -- both `quality` rows, and no parameter is on both pages -- so one network's two pages
    disagree and no test here can see it. Closing that means rewriting hourly's two `dimensionless`
    cells, or all six of its unit cells to make the page symbol-style throughout, although nothing on
    it is inconsistent with itself: the tree-wide fiat this change declined to make.

    The check also runs one way only, from a unit to its notations, and not back. A page writing one
    notation for two units passes, which `dwd/mosmix` hourly and `dwd/dmo` hourly do: both write `-`
    for `dimensionless` and, `_UNIT_SPELLINGS` tolerating it, for `significant_weather` as well. That
    is not an omission to tidy up here, because the model declares `-` as the symbol of `dimensionless`
    and of `decimal` both, so a page documenting those two follows the model exactly and would still
    write one glyph for two quantities. Settling it means giving one of them a symbol of its own, in
    `UnitConverter` rather than in a docs page.

    The one-unit-one-way half is what covers a notation that is neither the name nor the symbol:
    `dwd/mosmix` writes `kg/m²` for a declared `millimeter` throughout, which `_UNIT_SPELLINGS`
    tolerates, and turning some of those rows into `mm` would be this test's own defect while the
    name/symbol tally saw nothing -- it records no `name` cell, so it finds no mix.

    This is deliberately about one page's internal consistency and not about which spelling the tree
    prefers. `test_docs_parameter_units_name_the_quantity_the_model_declares` is what holds a cell to
    the model at all, and it accepts either spelling, which is what leaves the choice open.

    The `-` this settles on for a dimensionless unit is the model's own symbol, and it is the same
    glyph the `constraints` column uses for "unconstrained", so a row can read `| - | - |`. That is
    the cost of the choice: the two columns are headed separately and each `-` is read in its own
    column's terms, where the alternative -- long form everywhere -- would contradict the 66 pages
    that write symbols and the symbol the model declares.
    """
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415

    converter = UnitConverter()
    mixed = []
    for provider, network, resolution, path in _documented_resolutions():
        styles, notations = _documented_unit_spellings(resolution, path, converter)
        page = f"{provider}/{network}/{resolution.name}"
        found = []
        if styles["name"] and styles["symbol"]:
            named, symboled = len(styles["name"]), len(styles["symbol"])
            fewer = min(styles, key=lambda key: len(styles[key]))
            # on a tie there is no minority to point at, and which notation the page means is then
            # the editor's call rather than something this test can read off the page -- but both
            # sides are still named, since one of them is what has to be edited either way
            minority = (
                f"an even split, so the page's own notation is not on the page: "
                f"{styles['name'][:2]} against {styles['symbol'][:2]}"
                if named == symboled
                else f"the {len(styles[fewer])} in the minority are {styles[fewer][:4]}"
            )
            found.append(
                f"{page}: the unit is named in {_cells(named)} and given as its symbol in "
                f"{_cells(symboled)}; {minority}",
            )
        # after the page's own notation, so that the per-page cap below takes the per-unit mixes and
        # not the one finding that weighs the whole page and names both sides of it
        for unit_name, shown_as in sorted(notations.items()):
            if len(shown_as) > 1:
                written = "; ".join(f"{shown!r} in {len(rows)}, {rows[:2]}" for shown, rows in sorted(shown_as.items()))
                found.append(f"{page}: {unit_name} is written {len(shown_as)} ways -- {written}")
        # capped per page before the report is: a page documenting twenty datasets can mix twenty
        # units, which on a flat cap alone would report one page's rewrite as the whole corpus'
        mixed.extend(_capped(found, 3, page))
    assert not mixed, "\n".join(_capped(mixed, 20, "the report"))


def test_docs_descriptions_do_not_misstate_a_parameter_count() -> None:
    """Test that a description naming a parameter count names the number the dataset declares.

    `dwd/mosmix` hourly describes `small` and `large` by how many parameters they carry, and a count
    written into prose is exactly the fact whose drift set this change off: the page said 115 where the
    model declared 122, for long enough that three other pages still say it. Tying the number to
    `len(dataset.parameters)` is what stops the same sentence going stale again -- adding a parameter to
    `large` would otherwise leave `discover`, the REST API, MCP and the page all saying 122 of 123, with
    every other test green. Two descriptions name a count today.
    """
    wrong = []
    # every declared resolution, not only the documented ones: the claim is about the model alone, so
    # gating it on a page existing would let deleting `dwd/mosmix/hourly.md` stop the only two
    # count-bearing descriptions being checked at all
    for provider, network, resolution, _ in _resolution_pages()[0]:
        for dataset in resolution:
            wrong.extend(
                f"{provider}/{network}/{resolution.name}/{dataset.name}: the description says "
                f"{count} parameters, the dataset declares {len(dataset.parameters)}"
                for count in re.findall(r"(\d+) parameters", dataset.description or "")
                if int(count) != len(dataset.parameters)
            )
    assert not wrong, "\n".join(_capped(wrong, 20, "the report"))


def _metadata_tables(path: Path) -> Iterator[dict[str, str]]:
    """Yield the property/value rows of each "#### metadata" table on one provider docs page.

    ``name`` starts as the enclosing ``###`` heading and is replaced by the table's own ``name``
    row where it has one, which is the key the model declares. `dwd/mosmix` heads its sections
    ``Small`` and ``Large`` against datasets ``small`` and ``large``, so keying on the heading
    matched nothing there and left the whole page uncompared.

    The table has to sit under the section's own ``metadata`` heading. Taking any property/value table
    inside a ``###`` section made a second one -- a ``#### source file`` or ``#### periods``, both
    plausible -- read as a repeated metadata table, so correct documentation was reported as "carries 2
    metadata tables" and its rows compared against the model besides. All 238 such tables in the tree
    are under that heading today, so nothing is lost by asking.

    Which section a table belongs to is `_section_datasets`' answer, taken by position, rather than this
    walk's own reading of the heading. Reading it here as well is how the two came to disagree: this one
    had no notion of the ``## datasets`` block, so a ``#### metadata`` table under a prose ``###``
    elsewhere on the page was read as a dataset -- reported as one the model does not declare, or, if
    the prose heading reused a real dataset's name, as that dataset carrying two metadata tables. Taking
    the answer from one place is the invariant the rest of this module is built on.
    """
    sections = _section_datasets(path)
    index = -1
    datasets: list[str] = []
    under_metadata = False
    prop: dict[str, str] | None = None
    for line in _prose_lines(path):
        if not line.startswith("|"):
            # flushed before the heading moves on, so a table not separated from the next `###` by a
            # blank line is still yielded under the dataset it belongs to
            if prop is not None:
                # under a sentinel where no dataset section encloses it, so that a `#### metadata`
                # table under a prose `###` is reported rather than dropped -- the parameter rows in
                # that position already are. Its own `name` row still wins, so one naming a real
                # dataset is reported as that dataset's second description rather than as an orphan
                yield {"name": datasets[0] if datasets else _NO_SECTION, **prop}
            prop = None
            if line.startswith("#"):
                if len(line) - len(line.lstrip("#")) == 3:
                    index += 1
                    datasets = sections[index]
                else:
                    datasets = _heading_datasets(line, datasets)
                under_metadata = _is_metadata_heading(line)
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[:1] == ["property"]:
            # `index >= 0` means a `###` has opened, which keeps the page's own resolution-level
            # `## metadata` table out: it sits above them all and belongs to no dataset
            prop = {} if under_metadata and index >= 0 else None
        elif prop is not None and len(cells) >= 2 and not all(set(cell) <= {"-", ":"} for cell in cells):
            prop[cells[0]] = cells[1]
    if prop is not None:
        yield {"name": datasets[0] if datasets else _NO_SECTION, **prop}
    yield from _generated_datasets(path)


def _generated_dataset_names(path: Path) -> set[str]:
    """Give the datasets of a page whose table of parameters is generated."""
    directives = provider_pages.DIRECTIVE.findall(path.read_text(encoding="utf8"))
    return {argument.rsplit("/", 1)[1] for name, argument, _ in directives if name == "provider-dataset"}


def _generated_datasets(path: Path) -> Iterator[dict[str, str]]:
    """Give the same rows for the datasets of a generated page, read from the text its directives write."""
    for name, argument, body in provider_pages.DIRECTIVE.findall(path.read_text(encoding="utf8")):
        if name == "provider-dataset":
            yield {"name": argument.rsplit("/", 1)[1], **_generated_description(name, argument, body)}


def _generated_description(name: str, argument: str, body: str) -> dict[str, str]:
    """Give the description a provider directive writes: the paragraph under its first, where that is no table.

    A dataset that is alone at its resolution is described in the lead of the page instead, after its name.
    """
    if name == "provider-dataset":
        lead = provider_pages.render("provider-resolution", argument.rsplit("/", 1)[0]).split("\n\n")[0]
        if lead.startswith("One dataset, "):
            text = lead.partition("`. ")[2].strip()
            return {"description": text} if text else {}
    paragraphs = provider_pages.render(name, argument, body).split("\n\n")
    if len(paragraphs) > 1 and not paragraphs[1].startswith(("|", "<!--", "The source calls")):
        return {"description": paragraphs[1].strip()}
    return {}


def _documented_resolution_description(path: Path) -> str | None:
    """Return the ``## metadata`` description a provider docs page opens with, if it has one.

    The resolution's own table, above the first ``###`` dataset section -- which is why
    `_metadata_tables` skips it, and why nothing compared it until now. `RESOLUTION_DESCRIPTIONS`
    carries the model side, so this is the last of the three description tables to be held in both
    directions; three pages have one today.

    Read from under the page's ``## metadata`` heading rather than from any property table above the
    first section, and reset per table, so that a second one added later -- under a ``## Notes`` or
    ``## periods``, say -- is not compared against the resolution's description and the author sent to
    the wrong table.
    """
    prop: dict[str, str] = {}
    under_metadata = False
    in_table = False
    for line in _prose_lines(path):
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            if level == 3:
                break
            under_metadata = level == 2 and _is_metadata_heading(line)
            in_table = False
            continue
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[:1] == ["property"]:
            in_table = under_metadata
            if in_table:
                # reset on entering a table this reads, never on skipping one -- resetting on every
                # property table let a later `## Notes` table wipe the description it must not read
                prop = {}
            continue
        if in_table and len(cells) >= 2 and not all(set(cell) <= {"-", ":"} for cell in cells):
            prop[cells[0]] = cells[1]
    for name, argument, body in provider_pages.DIRECTIVE.findall(path.read_text(encoding="utf8")):
        if name == "provider-resolution":
            prop.update(_generated_description(name, argument, body))
    return prop.get("description")


def test_docs_resolution_descriptions_match_the_model() -> None:
    """Test that the ``## metadata`` description a page opens with agrees with the model.

    Same contract as the dataset and parameter tables, for the one description table neither reaches:
    the resolution's own, which sits above the first dataset section. Held in both directions, so the
    text cannot drift and neither side can quietly drop it. Three pages carry one, and the model
    carries the same three.
    """
    mismatches = []
    for provider, network, resolution, path in _documented_resolutions():
        tag = f"{provider}/{network}/{resolution.name}"
        shown = _documented_resolution_description(path)
        model = resolution.description
        # a `-` says "no text here", as on the dataset and parameter sides
        if shown in (None, "", "-") and not model:
            continue
        if not shown:
            mismatches.append(f"{tag}: the model describes the resolution, the page does not")
        elif not model:
            mismatches.append(f"{tag}: the page describes the resolution, the model does not")
        else:
            text = re.sub(r"\s*\(\[[^\]]+\]\([^)]*\)\)\s*$", "", shown).strip().rstrip(".")
            if text != model.rstrip("."):
                mismatches.append(f"{tag}: docs {text!r} != model {model!r}")
    assert not mismatches, "\n".join(_capped(mismatches, 20, "the report"))


def _documented_dataset_sections(path: Path) -> dict[str, int]:
    """Return {dataset: how many "#### metadata" tables name it} for one provider docs page.

    Separate from the descriptions below because a stale section is worth reporting whether or not it
    carries a `description` row, and `dwd/derived` monthly legitimately names three datasets in one
    table, which counts as one section for each of them rather than three for any.
    """
    counts: dict[str, int] = {}
    for table in _metadata_tables(path):
        for dataset in table["name"].split(","):
            counts[dataset.strip()] = counts.get(dataset.strip(), 0) + 1
    return counts


def _documented_dataset_descriptions(path: Path) -> dict[str, list[tuple[str, bool]]]:
    """Return {dataset: [(description, came from a table naming several datasets)]} for one page.

    A list for the same reason `_documented_descriptions` returns one: a page can carry two sections
    for one dataset, and overwriting would leave only the last of them compared while the other went
    on being rendered. The repeat is reported by the test below.

    The flag rides with each description rather than with the dataset, because the exemption belongs
    to the table. `dwd/derived` monthly documents `cooling_degreehours_13`, `_16` and `_18` in one
    section and says so: the three carry identical parameters and differ only in the reference
    temperature, so one `description` cell cannot equal three model descriptions, and the model is
    right to carry one per dataset since `discover`, the REST API and MCP report them one at a time.
    Exempting the dataset *name* instead would have let a dedicated `### cooling_degreehours_13`
    section go uncompared too, on a page that documented it both ways -- the silent skip this module
    exists to close, let back in by the side door.
    """
    documented: dict[str, list[tuple[str, bool]]] = {}
    for table in _metadata_tables(path):
        if not table.get("description"):
            continue
        names = [dataset.strip() for dataset in table["name"].split(",")]
        for dataset in names:
            documented.setdefault(dataset, []).append((table["description"], len(names) > 1))
    return documented


def _dataset_description_problems(
    resolution: object,
    documented: dict[str, list[tuple[str, bool]]],
    dataset: object,
) -> Iterator[str]:
    """Yield what is wrong between one dataset's model description and the page's, if anything.

    Presence in both directions, then the text of each description the page carries for it -- except
    where that description's table names several datasets, which `_shared_description_repeat` answers
    instead.
    """
    shown = documented.get(dataset.name, [])
    # a `-` cell says "no text here", as it does for a parameter row, so a dataset the model does not
    # describe and the page writes `-` for is not reported as described by the page. Where the model
    # does describe it, the `-` is still compared and still fails, again as on the parameter side
    substantive = [text for text, _ in shown if text not in ("", "-")]
    if not dataset.description and not substantive:
        return
    if not shown:
        yield "the model describes it, the page does not"
        return
    if not dataset.description:
        yield "the page describes it, the model does not"
        return
    for shown_text, from_shared_table in shown:
        if from_shared_table:
            yield from _shared_description_problems(resolution, documented, shown_text, dataset.name)
            continue
        text = re.sub(r"\s*\(\[[^\]]+\]\([^)]*\)\)\s*$", "", shown_text).strip().rstrip(".")
        if text != dataset.description.rstrip("."):
            yield f"docs {text!r} != model {dataset.description!r}"


def _common_prefix(names: list[str]) -> str:
    """Return the longest string every name starts with (`os.path.commonprefix`, deprecated in Python 3.15)."""
    return "".join(chars[0] for chars in takewhile(lambda chars: len(set(chars)) == 1, zip(*names, strict=False)))


def _distinguishing_tokens(names: list[str]) -> list[str]:
    """Return what is left of each name once the part they all share is removed.

    `cooling_degreehours_13`, `_16` and `_18` distinguish themselves by `13`, `16` and `18`. Used to
    ask whether a cell documenting several datasets at once names each of them.

    The shared part is cut back to the last `_` before it ends, so that the token is the whole segment
    that differs rather than however many characters happen to be left: those three share the prefix
    `cooling_degreehours_1`, and `3`, `6` and `8` would be matched by almost any prose.
    """
    head = _common_prefix(names)
    head = head[: head.rfind("_") + 1]
    tail = _common_prefix([name[::-1] for name in names])[::-1]
    tail = tail[tail.find("_") :] if "_" in tail else ""
    return [name[len(head) : len(name) - len(tail)] for name in names]


def _shared_description_problems(
    resolution: object,
    documented: dict[str, list[tuple[str, bool]]],
    text: str,
    first_of: str,
) -> Iterator[str]:
    """Yield what is wrong with one description cell that documents several datasets, if anything.

    Its text cannot equal any single one of their model descriptions, so it is not compared against
    them -- but two things are still asked of it. The model's descriptions have to differ from each
    other, a copied entry being the likeliest error the exemption hides. And the cell has to name what
    tells the datasets apart -- `13`, `16` and `18` for the three `cooling_degreehours_*` -- so that a
    blurb saying "13, 16 and 20" is reported rather than read. What stays unchecked is the prose
    between those tokens, which is the price of documenting several datasets in one section and the
    reason this exemption is kept as narrow as it is.

    Reported once, from the first of the datasets, rather than once per dataset.
    """
    sharing = [
        dataset for dataset in resolution if dataset.description and (text, True) in documented.get(dataset.name, [])
    ]
    if not sharing or sharing[0].name != first_of:
        return
    names = [dataset.name for dataset in sharing]
    tokens = _distinguishing_tokens(names)
    described = [dataset.description for dataset in sharing]
    if len(set(described)) != len(described):
        yield f"{names} are documented by one description and the model repeats one of theirs"
    missing = [token for token in tokens if token and token not in text]
    if missing:
        yield f"{names} are documented by one description that does not name {missing}"
    # and each model description has to name its own dataset's token. Without this the exemption asked
    # only that the three differ from each other and that the docs cell list all three, so moving the
    # 18-degree dataset to the 20-degree sentence satisfied both and nothing else reads these
    for dataset, token in zip(sharing, tokens, strict=True):
        if token and token not in dataset.description:
            yield f"{dataset.name} is described as {dataset.description!r}, which does not name {token!r}"


def test_docs_dataset_descriptions_match_the_model() -> None:
    """Test that the docs dataset metadata tables agree with the model, and are there at all.

    Same reason as the parameter descriptions: the text used to live only in markdown. The docs
    append a "([details](url))" pointer that is page formatting rather than part of the
    description, so it is ignored here.

    Presence is asserted in both directions, because comparing only the datasets described on both
    sides means either side alone going unread. A deleted `description` row -- or a whole missing
    `#### metadata` table -- was answered by comparing nothing, and so was text living only in the
    markdown, where the REST API, MCP and CLI never see it: `dwd/mosmix` hourly described `large` as
    "Local forecast of 115 parameters" on a page nothing compared, while the model declares 122. All
    217 described datasets now document it and vice versa; the 54 that document none describe none
    either, so nothing is demanded that does not exist.
    """
    mismatches = []
    for provider, network, resolution, path in _documented_resolutions():
        documented = _documented_dataset_descriptions(path)
        sections = _documented_dataset_sections(path)
        for dataset in resolution:
            tag = f"{provider}/{network}/{resolution.name}/{dataset.name}"
            # counted before the presence branches, so a repeat is reported for the 54 datasets no
            # description names as much as for the 217 that do -- and counted from the sections rather
            # than the descriptions, so a second table with no `description` row, which
            # `_documented_dataset_descriptions` drops, is reported as well
            if sections.get(dataset.name, 0) > 1:
                mismatches.append(f"{tag}: carries {sections[dataset.name]} metadata tables")
            mismatches.extend(
                f"{tag}: {problem}" for problem in _dataset_description_problems(resolution, documented, dataset)
            )
    assert not mismatches, "\n".join(_capped(mismatches, 20, "the report"))


# `quality` itself is declared by 58 datasets and documented by 25, so a *declared* `quality` need
# not be documented -- that inconsistency is real and it is its own change. The exclusion stops
# there rather than covering every `quality*` name, to match what the descriptions test above skips:
# the other five (`quality_general`, `quality_precipitation`, `quality_wind`, `quality_3`,
# `quality_6`) are all documented, and holding them here is what says so.
#
# It is applied to the declared side alone, because the gap runs one way: no page carries a `quality`
# row for a dataset that has no quality flag, and exempting the documented side too would let one in
# -- along with a wrong `name_original` on any of those 25 rows, which the descriptions test skips as
# well, so nothing else would check them at all.
def _declared_to_document(keys: Iterable[tuple[str, str, str]]) -> set[tuple[str, str, str]]:
    """Drop the plain `quality` rows from a set of (dataset, name, original name) keys."""
    return {key for key in keys if key[1] != "quality"}


def test_docs_parameter_tables_list_their_rows_in_declaration_order() -> None:
    """Test that a parameter table lists its rows in the order its dataset declares them.

    GH-1978 adopted that as the convention and restored it for the tables it touched, but nothing held
    it, so it drifted: 41 of the 271 documented tables listed their rows in an order the model does not
    declare, and every other test in this module read them without complaint, being keyed by parameter
    rather than by position. A reader comparing a page against the model -- or against the sibling page
    of another resolution -- is the only thing that noticed.

    Omissions are allowed and the order still holds, which is what makes this checkable at all: 33 of
    the 271 tables document fewer parameters than their dataset declares, so the comparison is against
    the declared order *restricted to the rows the page keeps*, not against the whole declaration.

    The 41 were three habits and nine one-offs, which is why they could be fixed in one change rather
    than argued table by table: 25 put `quality` last where every dataset declares it first, five
    `wsv/pegel` tables opened with `chlorid_concentration` (as it was then) ahead of `stage`, two `geosphere` ones
    inverted `pressure_air_site` and `pressure_air_sea_level`, and ten of the 41 were simply
    alphabetical. Only the row order changed -- every cell of every row kept its own text (GH-1980).
    """
    wrong = []
    for provider, network, resolution, path in _documented_resolutions():
        ordered = _documented_order(path)
        for dataset in resolution:
            rows = ordered.get(dataset.name)
            if not rows:
                continue
            declared = [(parameter.name, parameter.name_original) for parameter in dataset.parameters]
            expected = [row for row in declared if row in set(rows)]
            if rows == expected:
                continue
            tag = f"{provider}/{network}/{resolution.name}/{dataset.name}"
            if len(rows) != len(expected):
                repeated = sorted({row[0] for row in rows if rows.count(row) > 1})
                wrong.append(f"{tag}: documents {repeated} more than once, so it has no single order")
                continue
            position = next(
                index for index, (shown, want) in enumerate(zip(rows, expected, strict=True)) if shown != want
            )
            wrong.append(
                f"{tag}: row {position + 1} is {rows[position][0]!r} "
                f"where the model declares {expected[position][0]!r}",
            )
    assert not wrong, "\n".join(_capped(wrong, 20, "the report"))


def test_docs_parameter_tables_hold_the_parameters_the_dataset_declares() -> None:
    """Test that a documented parameter exists and a declared parameter is documented.

    The descriptions test compares the *text* of rows that appear on both sides and says nothing
    about a row appearing on one side alone, in either direction. So a table could advertise a
    parameter no request can ask for -- `dwd/dmo` hourly documented `cloud_base_convective` and
    `cloud_cover_below_7km` under `icon_eu`, which the model declares for `icon` alone, and asking
    for either raised `NoParametersFoundError` while the docs said it was there (GH-1971) -- or
    quietly omit one a request can, which is how `imgw/meteorology` monthly `synop` came to
    document none of its four precipitation parameters.

    A row written twice is reported too, because the parse keys on (dataset, name, original name) and
    would otherwise keep only the last of them -- which is exactly the shape of the two defects above,
    a stale row left in place beside the one that replaced it.

    Both directions are asserted here, so neither survives a parameter rename, a dataset split or
    a copied table again.
    """
    errors: list[str] = []
    for provider, network, resolution, path in _documented_resolutions():
        documented = _documented_descriptions(path)
        tag = f"{provider}/{network}/{resolution.name}"
        malformed = [f"{tag}: {problem}" for problem in _malformed_parameter_tables(path)]
        if not documented:
            # Collected rather than asserted, so one unparseable page does not hide every other page's
            # findings -- and skipped rather than compared, because otherwise it contributes one error
            # per declared parameter and fills the report the same way an abort emptied it.
            #
            # The cause comes first where there is one: a page whose only table is the broken one used
            # to report nothing but the symptom, which is the message `_malformed_parameter_tables`
            # exists to replace. Capped as the path below is, since one page with an extra header
            # column reports every row of it.
            errors.extend(_capped([*malformed, f"{tag}: {path.name} parses to no parameter row at all"], 10, tag))
            continue
        declared = {
            (dataset.name, parameter.name, parameter.name_original)
            for dataset in resolution
            for parameter in dataset.parameters
        }
        found = []
        # unioned with the metadata tables, because a section left behind when its dataset was dropped
        # from the model need not still carry a `#### parameters` table, and the description test
        # walks the model's datasets so it never reaches one
        sections = (
            {key[0] for key in documented}
            | set(_documented_dataset_sections(path))
            # and the headings, because both of the above are derived from tables: a `###` section
            # carrying neither a `#### metadata` nor a `#### parameters` table named no dataset at all,
            # so a page could advertise one no request can ask for -- the GH-1971 defect this test
            # exists to report -- and be read by nothing
            | {name for entry in _section_datasets(path) for name in entry}
        )
        found.extend(malformed)
        for orphan in sorted(sections - {dataset.name for dataset in resolution}):
            if orphan == _NO_SECTION:
                found.append(f"{tag}: has a table that no `###` dataset section encloses")
            else:
                found.append(f"{tag}: documents a dataset {orphan!r} that the model does not declare")
        for dataset, name, name_original in sorted(set(documented) - declared):
            found.append(f"{tag}/{dataset}: documents {name}/{name_original!r}, which it does not declare")
        for dataset, name, name_original in sorted(_declared_to_document(declared) - set(documented)):
            found.append(f"{tag}/{dataset}: declares {name}/{name_original!r}, which it does not document")
        for (dataset, name, name_original), shown in sorted(documented.items()):
            if len(shown) > 1:
                found.append(f"{tag}/{dataset}: documents {name}/{name_original!r} {len(shown)} times")
        errors.extend(_capped(found, 10, f"{tag}"))
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


def _cells(count: int) -> str:
    """Return `count` with its noun, so a report reads "1 cell" and not "1 cells"."""
    return f"{count} cell" if count == 1 else f"{count} cells"


def _capped(lines: list[str], limit: int, what: str) -> list[str]:
    """Return at most `limit` of `lines`, saying how many were left out.

    One page can produce an error per parameter on both sides -- a single mistyped dataset `name` row
    does, since nothing then matches -- which is enough to push every page after it past a flat cap
    and report a corpus-wide problem as a local one. So each page is capped before the report is, and
    the count is stated either way: a truncated list that does not say it was truncated reads exactly
    like a complete one.
    """
    if len(lines) <= limit:
        return lines
    return [*lines[:limit], f"{what}: ... and {len(lines) - limit} more"]


TIME_REFERENCE = ROOT / "docs" / "data" / "time_reference.md"
TIME_REFERENCE_PAGES = TIME_REFERENCE.with_suffix("")

# A `reference time` cell is read by the reader's words it begins with: a position, `differs` (by parameter, period or
# station; `mixed` below) or `not stated` (`unverified` below). The latter holds no guess, and what a comparison of the
# data shows stands behind it, as `found by comparing the data: ...`.
_REFERENCE_TIMES = frozenset(["start", "end", "middle", "instant", "mixed", "unverified"])
# the ones of them that say where the stamp sits, which is what `timestamp_position` of the metadata can be (GH-3134)
_POSITIONS = _REFERENCE_TIMES - {"mixed", "unverified"}


def _answer(cell: str) -> str:
    """Give the answer of `_REFERENCE_TIMES` a cell begins with, or "" if it begins with none."""
    if cell.startswith("not stated"):
        return "unverified"
    if cell.startswith("differs"):
        return "mixed"
    position = re.match(r"(start|end|middle|instant)\b", cell)
    return position.group(1) if position else ""


# What a cell that begins with one answer says when it covers some of the parameters of its datasets only: the others
# are not qualified, not stated, not compared, unverified, partly one thing, an exception, or the answer is given for
# some parameters only or for a list of them. A dataset declares one position for all its parameters, so such a cell
# is `mixed (...)`, never the answer alone.
_QUALIFIED_ANSWER = re.compile(
    r"not qualified|not stated|not compared|unverified|partly|except|\bonly\b",
)

# `dwd/radar` is left out of the other docs pages and of `_resolution_pages` on purpose, but its stamps
# are file names and BUFR times that can be read wrongly like any other, so the table has a row for it,
# with the resolution `n/a` as for the networks that declare none (`NETWORKS_WITHOUT_A_METADATA_MODEL`).
# The coverage test fails the day radar gains a metadata model, as this entry has then to go.
_TIME_REFERENCE_WITHOUT_RESOLUTION = {("dwd", "radar")}


def _unescape(cell: str) -> str:
    """Undo the backslash escapes a cell of the time reference tables is written with."""
    return re.sub(r"\\(.)", r"\1", cell.strip())


def _time_reference_page(path: Path) -> tuple[list[list[str]], list[str]]:
    """Give the rows of the tables of one provider's page, the network and heading before the cells, and its notes."""
    network = resolution = ""
    table: list[list[str]] = []
    bullets: list[str] = []
    in_note = False
    for line in _prose_lines(path):
        if line.startswith("- **"):
            bullets.append(_unescape(line[2:]))
            in_note = True
        elif in_note and line.startswith("  "):
            bullets[-1] += " " + _unescape(line)
        elif line.strip():
            in_note = False
            if line.startswith("## "):
                network, resolution = line[3:].strip(), ""
            elif line.startswith("### "):
                resolution = line[4:].lower() if line[4:] in ("Hourly", "Subdaily", "Daily") else ""
            elif line.startswith("|"):
                cells = [_unescape(cell) for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
                if cells[0] != "data" and not all(set(cell) <= {"-", ":"} for cell in cells):
                    table.append([network, resolution, *cells])
    return table, bullets


def _rows_of_the_notes(provider: str, bullets: list[str]) -> Iterator[tuple[str | None, str]]:
    """Give (label, note) for each table row the notes are about, in order.

    A note that covers several rows of a table lists what sets them apart: `Rows: a; b.`
    """
    for note in bullets:
        listed = re.search(r" Rows: (.*?)\.(?= |$)", note)
        labels = listed.group(1).split("; ") if listed else [None]
        assert len(labels) == len(set(labels)), f"{provider}: a note names a row twice: {labels}"
        for label in labels:
            yield label, note


def _time_reference_tables() -> tuple[list[tuple[str, list[str]]], dict[str, list[str]]]:
    """Read the rows of the time reference tables and the notes written for them, from the page of each provider.

    Returns the rows as (provider, cells) in page order, and per provider the notes, one for each row. A provider is a
    page of `time_reference/`, a `##` heading of it is the network of the tables below, and a note is a bullet that
    begins with `- **`, with the indented paragraphs that follow it. A table has the columns `data` and `reference
    time`. `data` is the resolutions, separated by commas, then behind a colon the datasets, where the row is not about
    all of them, then in brackets what sets the row apart from the others of its data; under a heading `Hourly`,
    `Subdaily` or `Daily` it leaves the resolution out. A note says `Source time zone: ....` and `Verified: ....`, and
    may list the parameters of a row it covers: `Parameters, <the row's brackets>: a, b.`. The cells are (network,
    resolution, datasets, source time zone, reference time, verified, what sets the row apart with its parameters),
    one row for each resolution.
    """
    rows: list[tuple[str, list[str]]] = []
    notes: dict[str, list[str]] = {}
    for path in sorted(TIME_REFERENCE_PAGES.glob("*.md")):
        provider = path.stem
        table, bullets = _time_reference_page(path)
        covered = list(_rows_of_the_notes(provider, bullets))
        assert len(table) == len(covered), f"{provider}: {len(table)} rows but notes for {len(covered)}"
        notes[provider] = []
        for (network, heading, cell, reference), (label, note) in zip(table, covered, strict=True):
            data, _, apart = cell.partition(" (")
            apart = apart.removesuffix(")")
            assert label in (None, apart), f"{provider}: the row {data!r} ({apart}) has the note of {label!r}"
            if heading:
                resolutions, datasets = heading, data
            else:
                resolutions, _, datasets = data.partition(": ")
            listed = re.search(rf" Parameters, {re.escape(apart)}: (.*?)\.(?= |$)", note) if apart else None
            names = f"{apart}: {listed.group(1)}" if listed else apart
            stated = re.search(r" Source time zone: (.*?)\. Verified: (\w+)\.", note)
            zone, verified = stated.groups() if stated else ("", "")
            for resolution in resolutions.split(", "):
                rows.append((provider, [network, resolution, datasets or "all", zone, reference, verified, names]))
                notes[provider].append(note)
    return rows, notes


def test_every_daily_page_says_which_day_a_value_covers() -> None:
    """A daily value covers other hours from network to network, so each daily page says which (GH-4865)."""
    pages, _ = _resolution_pages()
    daily = [(provider, path) for provider, _, resolution, path in pages if path.stem == "daily"]
    assert daily

    for provider, path in daily:
        section = re.search(
            r"^## Which day a value covers\n(.*?)(?=^## )",
            path.read_text(encoding="utf8"),
            flags=re.DOTALL | re.MULTILINE,
        )
        assert section, f"{path}: no section 'Which day a value covers'"
        assert f"](../../../time_reference/{provider}.md)" in section.group(1), f"{path}: no link to the time reference"
        # a parameter or dataset the section names is one of the page's own, not one of another resolution
        named = set(re.findall(r"`([a-z][a-z0-9_]+)`", section.group(1)))
        page = provider_pages.expand(path.read_text(encoding="utf8"))
        own = set(re.findall(r"^\| *\{term\}`([a-z0-9_]+)`|^### ([a-z0-9_]+)$", page, flags=re.MULTILINE))
        unknown = named - {name for pair in own for name in pair}
        assert not unknown, f"{path}: the section names {sorted(unknown)}, which the page does not have"


def test_time_reference_has_a_row_for_every_resolution() -> None:
    """Test that the time reference table covers every provider, network, resolution and dataset.

    A timestamp that is an hour off is never an error, so the table of what each provider's stamp
    means is only worth anything if a resolution cannot be added without being asked the question
    (GH-2617). The reverse is checked as well: a row for something the model no longer declares is
    read by nothing else.
    """
    rows, _ = _time_reference_tables()
    documented: dict[tuple[str, str, str], set[str]] = {}
    errors = []
    for provider, cells in rows:
        if len(cells) != 7:
            errors.append(f"{provider}: a row has {len(cells)} cells, not 7: {cells[:3]}")
            continue
        network, resolution, datasets = cells[:3]
        documented.setdefault((provider, network, resolution), set()).update(
            name.strip() for name in datasets.split(",")
        )
    from wetterdienst.ui.core import resolve_network  # noqa: PLC0415

    for provider, network in _TIME_REFERENCE_WITHOUT_RESOLUTION:
        assert getattr(resolve_network(provider, network), "metadata", None) is None, (
            f"{provider}/{network} declares resolutions now, which need rows of their own: "
            "remove it from _TIME_REFERENCE_WITHOUT_RESOLUTION and document them"
        )
    pages, skipped = _resolution_pages()
    declared = {(provider, network, "n/a") for provider, network in skipped | _TIME_REFERENCE_WITHOUT_RESOLUTION}
    for provider, network, resolution, _ in pages:
        key = (provider, network, resolution.name)
        declared.add(key)
        shown = documented.get(key)
        if shown is None:
            errors.append(f"{provider}/{network}/{resolution.name} has no row")
            continue
        names = {dataset.name for dataset in resolution}
        errors.extend(
            f"{provider}/{network}/{resolution.name} names the dataset {name!r}, which it does not declare"
            for name in sorted(shown - names - {"all"})
        )
        if "all" not in shown:
            errors.extend(
                f"{provider}/{network}/{resolution.name} has no row for the dataset {name!r}"
                for name in sorted(names - shown)
            )
    errors.extend(f"{'/'.join(key)} has no row" for key in sorted(declared - set(documented)))
    errors.extend(f"{'/'.join(key)} has a row but is not declared" for key in sorted(set(documented) - declared))
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


def _time_reference_verified_problems(tag: str, zone: str, verified: str, answers: set[str]) -> list[str]:
    """Return what `Verified` of a note contradicts in its zone and the answers of the rows it covers."""
    # the reference time of a note is unverified only if it is in every row the note covers
    unverified = zone.startswith("not stated") + (answers == {"unverified"})
    problems = []
    if verified not in ("yes", "partly", "no"):
        problems.append(f"{tag}: verified is {verified!r}")
    elif (
        (verified == "yes" and unverified)
        or (verified == "no" and unverified != 2)
        or (verified == "partly" and unverified == 2)
    ):
        problems.append(
            f"{tag}: verified is {verified!r} but {unverified} of the zone and the reference time are unverified"
        )
    return problems


def _time_reference_row_problems(provider: str, cells: list[str], note: str, answers: set[str]) -> list[str]:
    """Return what is missing from one row of the time reference tables and from its note."""
    if len(cells) != 7:
        return [f"{provider}: a row has {len(cells)} cells, not 7: {cells[:3]}"]
    network, resolution, datasets, zone, reference, verified, _ = cells
    tag = f"{provider}/{network}/{resolution}"
    problems = []
    named = re.match(r"\*\*([\w]+)/([^(*]+?)(?: \((.*?)\))?\*\*", note)
    if (
        not named
        or (named.group(1), named.group(3)) != (network, None if datasets == "all" else datasets)
        or resolution not in named.group(2).split(", ")
    ):
        problems.append(f"{tag}: the note {note[:40]!r} does not belong to the row")
    if not zone:
        problems.append(f"{tag}: no source time zone")
    if not _answer(reference):
        problems.append(f"{tag}: the reference time {reference!r} begins with no answer")
    problems.extend(_time_reference_verified_problems(tag, zone, verified, answers))
    # the note's text of a long cell says what the cells say: their one answer, or `differs`
    problems.extend(
        f"{tag}: the cells say {sorted(answers)}, the text in full {full!r}"
        for full in re.findall(r" In full: (\w+(?: stated)?)", note)
        if _answer(full) != "mixed" and answers != {_answer(full)}
    )
    if "Library:" not in note or "Source:" not in note:
        problems.append(f"{tag}: the note lacks what the library does or its source")
    elif "http" not in note.split("Source:", 1)[1] and verified != "no":
        problems.append(f"{tag}: the note gives no address for a row that is {verified!r}")
    return problems


def test_time_reference_rows_are_complete() -> None:
    """Test that every row states its zone and reference time, or says `not stated`, and has its notes.

    The notes below a table hold a bullet per row, or one for several rows of the same data, in the order of the rows:
    what the library does, and the provider's own sentence with its address. A note is tied to its rows by the network,
    resolution and datasets it names, and by the `Rows:` it lists.
    """
    rows, notes = _time_reference_tables()
    errors = []
    for provider in dict.fromkeys(provider for provider, _ in rows):
        provider_rows = [cells for p, cells in rows if p == provider]
        covered = list(zip(provider_rows, notes[provider], strict=True))
        for cells, note in covered:
            answers = {_answer(other[4]) for other, text in covered if text == note}
            errors.extend(_time_reference_row_problems(provider, cells, note, answers))
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


def _declared_datasets() -> Iterator[tuple[str, str, str, object]]:
    """Give (provider, network, resolution, dataset model) for every dataset the registry's networks declare."""
    pages, _ = _resolution_pages()
    for provider, network, resolution, _page in pages:
        for dataset in resolution:
            yield provider, network, resolution.name, dataset


def _time_reference_cells(
    rows: list[tuple[str, list[str]]],
) -> dict[tuple[str, str, str, str], list[list[str]]]:
    """Give, per (provider, network, resolution, dataset), the rows of the page that name it."""
    return {
        (provider, network, resolution, dataset.name): [
            cells
            for row_provider, cells in rows
            if row_provider == provider
            and cells[0] == network
            and cells[1] == resolution
            and (cells[2] == "all" or dataset.name in [name.strip() for name in cells[2].split(",")])
        ]
        for provider, network, resolution, dataset in _declared_datasets()
    }


def _time_reference_tokens(rows: list[tuple[str, list[str]]]) -> dict[tuple[str, str, str, str], list[str]]:
    """Give, per (provider, network, resolution, dataset), the answer of each of its rows."""
    return {key: [_answer(cells[4]) for cells in named] for key, named in _time_reference_cells(rows).items()}


_CELL_WORDS = re.compile(r"[\s,;:()\[\]'\"`]+")


def _cell_segments(cell: str, apart: str = "") -> list[tuple[str | None, str, int]]:
    """Give (position, text, shortest name) for the answer of a row and the text that can name its parameters.

    A row whose `reference time` cell begins with a position gives it to the parameters it names; one that begins
    with `not stated` or `differs` names parameters that have no answer (None). The parameters are named in the cell,
    in the brackets of the `data` cell, or in the note's `Parameters` of the row (`apart`).
    The shortest name is the length a word must have to be taken as a name where only the absence of an answer is at
    stake (a letter of prose is not a parameter), so that `n` is read where `instant` answers.
    """
    answer = _answer(cell)
    text = f"{cell}; {apart}"
    if answer in _POSITIONS:
        return [(answer, text, 1)]
    return [(None, text, 2)]


def _mixed_positions(cell: str) -> set[str]:
    """Give the positions a `differs` cell mentions."""
    return set(re.findall(r"\b(start|end|middle|instant)\b", cell)) if _answer(cell) == "mixed" else set()


def _named_by(text: str, parameters: Iterable[object], shortest: int) -> tuple[set[str], set[str]]:
    """Give the names of the parameters a text names as they are, and those a pattern with `*` names.

    A word names a parameter when it is the parameter's name or its original name in any case, or one side of a
    `/` in the original name (`evaporation/evapotranspiration_last_24_hours`); a word with `*` or `?` (`N*`,
    `precipitation_amount_last_*`, `R1??`) names those of which it is the pattern.
    """
    exact: set[str] = set()
    wild: set[str] = set()
    words = {word.strip(".").lower() for word in _CELL_WORDS.split(text)}
    words |= {part for word in words for part in word.split("/")}
    for parameter in parameters:
        spellings = {parameter.name.lower(), parameter.name_original.lower()}
        spellings |= set(parameter.name_original.lower().split("/"))
        for word in words:
            if len(word) < shortest or word.startswith("-"):
                continue
            if "*" in word or "?" in word:
                if any(fnmatchcase(spelling, word) for spelling in spellings):
                    wild.add(parameter.name)
            elif word in spellings:
                exact.add(parameter.name)
    return exact, wild


def _page_positions(cells: list[list[str]], dataset: object) -> dict[str, set[str | None]]:
    """Give, per parameter a row of the dataset names, the answers the page gives it (None: it has none).

    A parameter named as it is outranks one a pattern names (`ww` is an instant, `ww*` the probabilities of the
    windows); a parameter a page names twice with two answers has two, which the test calls a page that disagrees
    with itself.
    """
    exact: dict[str, set[str | None]] = {}
    wild: dict[str, set[str | None]] = {}
    for row in cells:
        for position, text, shortest in _cell_segments(row[4], row[6]):
            names, patterns = _named_by(text, dataset.parameters, shortest)
            for name in names:
                exact.setdefault(name, set()).add(position)
            for name in patterns:
                wild.setdefault(name, set()).add(position)
    return {**wild, **exact}


def test_the_positions_of_the_metadata_are_those_of_the_time_reference_page() -> None:
    """Test that `timestamp_position` of the metadata and the `reference time` of the page say the same (GH-3134).

    The token a caller reads is declared once, in the provider's metadata (a dataset, and a parameter where the
    dataset is mixed); the page keeps the evidence, the quoted sentence and the observation. This holds the two
    together, by the first word of the cell of each row that names a dataset (`all` names every dataset of its
    resolution):

    - one answer in all of a dataset's rows (`start`, `end`, `instant`, `middle`): the dataset declares it, and no
      parameter of it declares another;
    - `not stated` (`unverified`) in all of them: the dataset declares nothing, unless the library builds the stamp
      itself (`LIBRARY_BUILT_START`), where it declares `start`; no parameter declares anything;
    - rows that disagree, mix `not stated` with an answer, or say `differs` (`mixed`): the dataset declares nothing, and
      a parameter declares only an answer a row of its dataset gives, which for a `differs` cell is a position it
      mentions (`_mixed_positions`); `test_the_parameters_the_page_names_have_the_positions_it_gives` holds each
      parameter a row names to it.
    """
    from tests.provider.timestamps import LIBRARY_BUILT_START  # noqa: PLC0415

    rows, _ = _time_reference_tables()
    tokens = _time_reference_tokens(rows)
    cells_of = _time_reference_cells(rows)
    errors = []
    built = set()
    for provider, network, resolution, dataset in _declared_datasets():
        tag = f"{provider}/{network}/{resolution}/{dataset.name}"
        found = tokens[provider, network, resolution, dataset.name]
        named_rows = cells_of[provider, network, resolution, dataset.name]
        answers = {token for token in found if token in _POSITIONS}
        entry = LIBRARY_BUILT_START.get((provider, network, resolution))
        library_built = entry is not None and (entry[0] is None or dataset.name in entry[0])
        if library_built:
            built.add((provider, network, resolution))
            if set(found) != {"unverified"}:
                errors.append(
                    f"{tag}: is listed in LIBRARY_BUILT_START but its rows say {sorted(set(found))}; "
                    "a row that states the position backs the declaration, so the entry goes"
                )
            expected = "start"
        else:
            expected = next(iter(answers)) if len(set(found)) == 1 and answers else None
        if dataset.timestamp_position != expected:
            errors.append(f"{tag}: declares {dataset.timestamp_position!r} but its rows say {sorted(set(found))}")
        allowed = answers.union(*(_mixed_positions(cells[4]) for cells in named_rows))
        for parameter in dataset.parameters:
            if expected is not None:
                if parameter.effective_timestamp_position != expected:
                    errors.append(
                        f"{tag}/{parameter.name}: {parameter.effective_timestamp_position!r}, not {expected!r}"
                    )
            elif parameter.timestamp_position is not None and parameter.timestamp_position not in allowed:
                errors.append(
                    f"{tag}/{parameter.name}: declares {parameter.timestamp_position!r} but its rows say "
                    f"{sorted(set(found))}"
                )
    errors.extend(
        f"LIBRARY_BUILT_START has {'/'.join(key)}, which no dataset has"
        for key in sorted(set(LIBRARY_BUILT_START) - built)
    )
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


def test_the_parameters_the_page_names_have_the_positions_it_gives() -> None:
    """Test that a dataset without a position of its own declares, per parameter, what its rows name (GH-3134).

    The rows of a dataset that is mixed, or has several rows, name the parameters they answer for, in the cell, in the
    brackets of the `data` cell or in the note's `Parameters` of the row (`_cell_segments`, `_named_by`: a name is a
    parameter's name or original name in any case, `*` or `?` a pattern, and a parameter named as it is outranks one a
    pattern names). The parameter then declares exactly that answer, and None where the row that names it says `not
    stated` or `differs`. A parameter no row names declares nothing, a value on it is an error (what the page does not
    state is not guessed), and the test of `test_the_positions_of_the_metadata_are_those_of_the_time_reference_page`
    sees to it that what is declared is one of the answers of the rows. A dataset with one answer for all its rows
    declares it itself, and every other dataset is held here, of every provider.
    """
    rows, _ = _time_reference_tables()
    cells_of = _time_reference_cells(rows)
    errors = []
    for provider, network, resolution, dataset in _declared_datasets():
        if dataset.timestamp_position is not None:
            continue
        declared = {parameter.name: parameter.timestamp_position for parameter in dataset.parameters}
        tag = f"{provider}/{network}/{resolution}/{dataset.name}"
        named = _page_positions(cells_of[provider, network, resolution, dataset.name], dataset)
        for name, answers in named.items():
            if len(answers) != 1:
                errors.append(f"{tag}/{name}: the page gives it {sorted(map(str, answers))}, not one answer")
            elif declared[name] != next(iter(answers)):
                errors.append(f"{tag}/{name}: declares {declared[name]!r} but the page gives {next(iter(answers))!r}")
        errors.extend(
            f"{tag}/{name}: declares {position!r} but no row names it"
            for name, position in declared.items()
            if position is not None and name not in named
        )
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


def test_a_cell_that_gives_one_answer_for_some_parameters_only_is_mixed() -> None:
    """Test that a cell standing for a whole dataset does not limit its answer to some parameters (GH-3134).

    The metadata declares a dataset's position from the first word of the cell, for every parameter of the dataset,
    so `instant (TT_10, TM5_10; RF/PP/TD not qualified)` would give the humidity and the pressure a position the
    page does not state. Such a cell is two rows, `instant` for the ones and `not stated` for the others, so that
    the dataset declares null and the parameters the page covers declare their own. A cell that is one of several
    rows of a dataset says which parameters it is about by design and is left to the check of
    `test_the_positions_of_the_metadata_are_those_of_the_time_reference_page`. A position that is stated for the
    dataset but of a doubtful place inside the stamp (the reading's minute, which window) is no limit on the
    parameters and stays an answer.
    """
    rows, _ = _time_reference_tables()
    errors = []
    for (provider, network, resolution, dataset), named in _time_reference_cells(rows).items():
        if len({_answer(cells[4]) for cells in named}) != 1:
            continue
        errors.extend(
            f"{provider}/{network}/{resolution}/{dataset}: {cells[4]!r} gives {_answer(cells[4])} for some "
            "parameters only, so the cell begins with `differs`"
            for cells in named
            if _answer(cells[4]) in _POSITIONS and _QUALIFIED_ANSWER.search(cells[4])
        )
    assert not errors, "\n".join(_capped(sorted(set(errors)), 40, "the report"))


def test_the_positions_are_the_answers_the_page_allows() -> None:
    """Test that the `Literal` of the model and the answers of the page, less `mixed` and `unverified`, are the same."""
    from typing import get_args  # noqa: PLC0415

    from wetterdienst.model.metadata import TimestampPosition  # noqa: PLC0415

    assert set(get_args(TimestampPosition)) == _POSITIONS
    assert _REFERENCE_TIMES - {"mixed", "unverified"} == _POSITIONS


def test_time_reference_links_match_the_issues_it_lists() -> None:
    """Test that the issues the pages list are the ones its rows link, and the other way round.

    A row that deviates from its source says so by linking the issue that tracks it, so a reader takes
    a row without a link as correct. An issue listed but linked from no row would be a deviation the
    table does not show, and a link to an issue the list does not name would be one nobody explains.
    """
    pattern = r"\[(#\d+)\]\(https://github\.com/earthobservations/wetterdienst/issues/(\d+)\)"
    text = "".join(path.read_text(encoding="utf8") for path in sorted(TIME_REFERENCE_PAGES.glob("*.md")))
    listed = {number for number, _ in re.findall(rf"^- {pattern}", text, flags=re.MULTILINE)}
    _, notes = _time_reference_tables()
    linked = {number for bullets in notes.values() for note in bullets for number, _ in re.findall(pattern, note)}
    assert listed, "the page lists no issue"
    # a list of deviations is short in the open and whole below, so each issue stands in both
    for path in sorted(TIME_REFERENCE_PAGES.glob("*.md")):
        section = path.read_text(encoding="utf8").partition("\n## Known deviations\n")[2].partition("\n## ")[0]
        short, _, whole = section.partition("<details>")
        short_list, whole_list = (
            set(re.findall(rf"^- {pattern}", part, flags=re.MULTILINE)) for part in (short, whole)
        )
        assert short_list == whole_list, f"{path}: the short and the whole list differ: {short_list ^ whole_list}"
    wrong = [f"{number} links to issue {url}" for number, url in re.findall(pattern, text) if number[1:] != url]
    assert not wrong, "\n".join(wrong)
    assert listed == linked, (
        f"listed but not linked: {sorted(listed - linked)}; linked but not listed: {sorted(linked - listed)}"
    )


def _prose_files() -> list[Path]:
    """Give the hand-written pages of the documentation and the README.

    Not the changelog, which records variables and options that no longer exist, nor ``apidocs`` and
    ``_build``, which the Sphinx build wrote (a checkout that ran it may still have them).
    """
    return [
        README,
        *(
            path
            for path in sorted(DOCS.rglob("*.md"))
            if path != DOCS / "changelog.md" and not {"_build", "apidocs"} & set(path.relative_to(DOCS).parts)
        ),
    ]


def _environment_variables() -> set[str]:
    """Give every environment variable that `Settings` and `Options` read."""
    from wetterdienst.options import Options  # noqa: PLC0415
    from wetterdienst.settings import Auth, Settings  # noqa: PLC0415

    variables = {f"WD_{name}".upper() for name in Settings.model_fields if name != "auth"}
    variables |= {f"WD_AUTH__{name}".upper() for name in Auth.model_fields}
    variables |= {f"WD_TS_{name}".upper() for name in Options.model_fields}
    return variables


# written on purpose by a page that shows a variable `Settings` ignores
_MISSPELT_ON_PURPOSE = {"WD_CACHE_DIABLE"}
# a setting that was removed, which a page names to say so (`removed_settings` in `settings.py`)
_REMOVED = {"WD_RESTAPI_SQL", "WD_TS_GEO_MIN_GAIN_OF_VALUE_PAIRS", "WD_TS_GEO_NUM_ADDITIONAL_STATIONS"}
# read by the build of the pages (`app/modules/docs`) and the run that records the outputs of their cells
# (`tests/test_docs_samples.py`), not by the library (GH-3419)
_DOCS_BUILD = {"WD_DOCS_DIR", "WD_DOCS_GENERATED", "WD_DOCS_OUTPUTS", "WD_DOCS_RECORD", "WD_DOCS_STRICT"}


def test_docs_name_only_environment_variables_that_exist() -> None:
    """Test that every ``WD_*`` variable the documentation names is one that `Settings` or `Options` reads.

    A variable that does not exist is not refused when set -- the environment is open -- so a page naming
    one reads as a working switch and does nothing. A bare prefix (``WD_TS_``, ``WD_AUTH__``) names a
    family, and ``WD_TS_UNIT_TARGETS__TEMPERATURE`` a key within a variable that exists.
    """
    variables = _environment_variables()
    errors = []
    for path in _prose_files():
        # the migration page names the old variables beside the new ones
        former = {f"WD_TS_{option}".upper() for option in OLD_OPTIONS} if path.name == "migrating.md" else set()
        text = provider_pages.expand(path.read_text(encoding="utf8"))
        for token in set(re.findall(r"(?<![A-Za-z0-9_])WD_[A-Z0-9_]+", text)):
            name = token if token.startswith("WD_AUTH__") else token.split("__")[0]
            if name in former:
                continue
            if (
                token.endswith("_")
                or name in variables
                or token in _MISSPELT_ON_PURPOSE
                or token in _REMOVED
                or token in _DOCS_BUILD
            ):
                continue
            errors.append(f"{path.relative_to(ROOT)}: {token} is not a setting or an option")
    assert not errors, "\n".join(errors)


def test_docs_run_only_poe_tasks_that_exist_and_pass_arguments_only_to_a_command() -> None:
    """Test that every ``poe`` task a page shows is one of `pyproject.toml`, and takes the arguments it is given.

    A task that is a sequence (``test = ["test:parallel", "test:cflakes"]``) drops what follows it without a
    word, so ``poe test -k test_cli`` runs the whole suite, and a page that shows it promises a selection it does
    not make.
    """
    tasks = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["tool"]["poe"]["tasks"]
    errors = []
    for path in _prose_files():
        for match in re.finditer(r"\bpoe\s+\"?([\w:-]+)\"?([^\n`#]*)", path.read_text(encoding="utf8")):
            name, arguments = match.group(1), match.group(2).strip()
            if name not in tasks:
                # prose such as "poe is run by uv", which names no task
                if arguments or not name.isalpha():
                    errors.append(f"{path.relative_to(ROOT)}: `poe {name}` is not a task of pyproject.toml")
                continue
            if arguments and isinstance(tasks[name], list):
                errors.append(f"{path.relative_to(ROOT)}: `poe {name} {arguments}`, a sequence, drops the arguments")
    assert not errors, "\n".join(errors)


def test_readme_counts_the_providers() -> None:
    """Test that the number of national services the README opens with is the number of providers."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    match = re.search(r"from (\d+) national services", README.read_text(encoding="utf8"))
    assert match, "the README no longer states how many services it covers"
    assert int(match.group(1)) == len(Wetterdienst.discover())


def test_docs_home_counts_the_providers() -> None:
    """Test that the number of services the home page of the documentation opens with is the number of providers."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    match = re.search(r"from (\d+) national services", (DOCS / "index.md").read_text(encoding="utf8"))
    assert match, "the home page no longer states how many services it covers"
    assert int(match.group(1)) == len(Wetterdienst.discover())


def test_docs_name_only_extras_that_exist() -> None:
    """Test that the extras the documentation names are the ones `pyproject.toml` declares and the image installs."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
    extras = set(pyproject["project"]["optional-dependencies"])

    readme = README.read_text(encoding="utf8")
    match = re.search(r"^Extras: (.*?)\.\n", readme, flags=re.DOTALL | re.MULTILINE)
    assert match, "the README no longer lists the extras"
    assert set(re.findall(r"`(\w+)`", match.group(1))) == extras

    errors = []
    for path in _prose_files():
        for listed in re.findall(r"wetterdienst\[([^\]]+)\]", path.read_text(encoding="utf8")):
            errors.extend(
                f"{path.relative_to(ROOT)}: wetterdienst[{name}] is not an extra"
                for name in listed.split(",")
                if name.strip() not in extras
            )
    assert not errors, "\n".join(errors)

    dockerfile = (ROOT / "docker" / "Dockerfile").read_text(encoding="utf8")
    installed = {name for line in dockerfile.splitlines() for name in re.findall(r"--extra (\w+)", line)}
    docker_page = (DOCS / "usage" / "docker.md").read_text(encoding="utf8")
    listed = set(re.findall(r"^- (\w+)$", docker_page.split("## Acquire image")[0], flags=re.MULTILINE))
    assert listed == installed


def test_the_documentation_resolves_a_network_with_resolve() -> None:
    """The constructor form `Wetterdienst(provider, network)` is removed, so no page shows it (GH-3045, GH-3128)."""
    errors = [
        f"{path.relative_to(ROOT)}: {line.strip()}"
        for path in [*_prose_files(), *(ROOT / "examples").rglob("*.py")]
        for line in path.read_text(encoding="utf8").splitlines()
        if re.search(r"\bWetterdienst\((?:provider=|[\"'])", line)
    ]
    assert not errors, "\n".join(errors)


def test_docs_restapi_limits_table_gives_the_defaults_of_the_settings() -> None:
    """Test that the limits table of the Limits page names the setting of each limit and its default."""
    from wetterdienst.settings import Settings  # noqa: PLC0415

    text = (DOCS / "usage" / "restapi" / "limits.md").read_text(encoding="utf8")
    _, _, rest = text.partition("| `limit` | Default | What it bounds | Setting |")
    rows = [line for line in rest.splitlines()[1:] if line.startswith("|") and not line.startswith("| ---")][:3]
    assert len(rows) == 3
    for row in rows:
        _, default, _, variable = (cell.strip() for cell in row.strip().strip("|").split("|", maxsplit=3))
        name = variable.strip("`").removeprefix("WD_").lower()
        assert int(default.replace(",", "")) == getattr(Settings(), name), name


#: how `data/overview.md` names each provider of the registry
_OVERVIEW_NAMES = {
    "aemet": "AEMET",
    "chmi": "CHMI",
    "dmi": "DMI",
    "dwd": "DWD",
    "ea": "EA",
    "eaufrance": "Eaufrance",
    "eccc": "ECCC",
    "fmi": "FMI",
    "geosphere": "Geosphere",
    "hungaromet": "HungaroMet",
    "imgw": "IMGW",
    "ipma": "IPMA",
    "knmi": "KNMI",
    "lhmt": "LHMT",
    "meteofrance": "Météo-France",
    "meteoswiss": "MeteoSwiss",
    "metno": "MET Norway",
    "metoffice": "Met Office",
    "noaa": "NOAA",
    "nrcs": "NRCS",
    "nws": "NWS",
    "rmi": "RMI",
    "smhi": "SMHI",
    "wsv": "WSV",
}


def test_docs_overview_names_every_provider() -> None:
    """Test that `data/overview.md` has an entry for each provider of the registry, and for each DWD network."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    coverage = Wetterdienst.discover()
    text = (DOCS / "data" / "overview.md").read_text(encoding="utf8")
    assert set(_OVERVIEW_NAMES) == set(coverage), "a provider was added or removed: name it here and in the overview"
    assert not [name for name in _OVERVIEW_NAMES.values() if f"- {name} (" not in text and f"- {name}\n" not in text]
    lowered = text.lower()
    dwd = [network for network in coverage["dwd"] if not re.search(rf"\b{network}\b", lowered)]
    assert not dwd, f"the overview does not name the DWD networks {dwd}"


def test_docs_api_reference_lists_the_class_of_every_network() -> None:
    """Test that `library/api.md` documents the request class of every network of the registry, and only those."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    classes = set()
    for provider, networks in Wetterdienst.discover().items():
        for network in networks:
            api = (
                Wetterdienst.resolve_standalone(provider, network)
                if Wetterdienst.is_standalone(provider, network)
                else Wetterdienst.resolve(provider, network)
            )
            classes.add(f"{api.__module__}.{api.__qualname__}")
    text = (DOCS / "library" / "api.md").read_text(encoding="utf8")
    documented = set(re.findall(r"^```\{autodoc2-object\} (\S+)$", text, flags=re.MULTILINE))
    # a point lookup is no network of the registry (no stations, no values, listed by no `providers`), and its class is
    # documented all the same
    classes |= POINT_LOOKUP_CLASSES
    assert documented == classes, (
        f"missing: {sorted(classes - documented)}, not a network class: {sorted(documented - classes)}"
    )


def test_docs_formatter_table_gives_the_keywords_of_each_formatter() -> None:
    """Test that the table of formatters on the page of the results is the keywords the results' methods take."""
    import inspect  # noqa: PLC0415

    from wetterdienst.model import result  # noqa: PLC0415

    text = (DOCS / "usage" / "python-api" / "results.md").read_text(encoding="utf8")
    _, _, rest = text.partition("| Method | `StationsResult` |")
    rows = list(takewhile(lambda line: line.startswith("|"), rest.splitlines()[2:]))
    groups = (
        (1, [result.StationsResult]),
        (2, [result.ValuesResult, result.InterpolatedValuesResult, result.SummarizedValuesResult]),
        (3, [result.HistoryResult]),
    )
    wrong = []
    for row in rows:
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        method = cells[0].strip("`")
        for column, classes in groups:
            shown = cells[column]
            documented = None if shown == "none" else shown
            for cls in classes:
                function = getattr(cls, method, None)
                if function is None:
                    if shown != "none":
                        wrong.append(f"{cls.__name__} has no {method}, the page lists {shown}")
                    continue
                keywords = [name for name in inspect.signature(function).parameters if name != "self"]
                if any(name == "kwargs" for name in keywords):
                    continue  # open arguments: `to_csv`, `to_image`, which the page words
                listed = [] if documented is None else re.findall(r"`(\w+)`", shown)
                if keywords != listed:
                    wrong.append(f"{cls.__name__}.{method}({', '.join(keywords)}): the page lists {shown}")
    assert len(rows) == 9, "the table of formatters changed shape"
    assert not wrong, "\n".join(wrong)


def test_docs_compatibility_page_counts_the_tool_names() -> None:
    """Test that the number of tool names the compatibility page states is the number the server has (GH-4652)."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import _TOOL_NAMES  # noqa: PLC0415

    text = " ".join((DOCS / "usage" / "compatibility.md").read_text(encoding="utf8").split())
    match = re.search(r"The (\d+) names of the tools \(`_TOOL_NAMES`", text)
    assert match, "the compatibility page no longer states the number of tool names"
    assert int(match.group(1)) == len(set(_TOOL_NAMES.values()))


def test_docs_quickstart_lists_every_extra() -> None:
    """Test that the table of extras of the quickstart names each extra `pyproject.toml` declares, and no other."""
    extras = set(
        tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]["optional-dependencies"]
    )
    text = (DOCS / "usage" / "quickstart.md").read_text(encoding="utf8")
    _, _, rest = text.partition("| Extra | What it adds |")
    rows = list(takewhile(lambda line: line.startswith("|"), rest.splitlines()[2:]))
    listed = {name for row in rows for name in re.findall(r"`(\w+)`", row.strip().strip("|").split("|")[0])}
    assert listed == extras


def _split_cells(line: str) -> list[str]:
    """Split a markdown table row into its cells: on every ``|`` that is not escaped, without the outer pipes."""
    row = line.strip()
    row = row.removeprefix("|")
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return re.split(r"(?<!\\)\|", row)


def _ragged_table_rows(path: Path) -> list[str]:
    """Give the rows of the tables on a page whose cell count differs from the header's, with the counts.

    A row with more cells than the header is rendered without the surplus ones, so a cell that a writer
    meant for a fifth column vanishes from the page and nothing fails (GH-3321: the release of a migration
    row). A row with fewer is padded with empty ones, which hides a cell that was never written.
    A table is a line of cells followed by a delimiter row of dashes; a code block is not read. Only rows
    that begin with a pipe are read, which is how every table of this tree is written.
    """
    problems = []
    header: list[str] | None = None
    in_table = False
    previous = ""
    for line in _prose_lines(path):
        if not line.lstrip().startswith("|"):
            header, in_table, previous = None, False, ""
            continue
        cells = _split_cells(line)
        is_delimiter = all(re.fullmatch(r"\s*:?-+:?\s*", cell) for cell in cells)
        if in_table and header is not None:
            if len(cells) != len(header):
                problems.append(f"{_cells(len(cells))} under {len(header)}: {line.strip()[:100]}")
        elif is_delimiter and previous:
            header, in_table = _split_cells(previous), True
            if len(cells) != len(header):
                # the renderer shows no table at all then
                problems.append(f"the delimiter has {_cells(len(cells))} under {len(header)}: {previous.strip()[:100]}")
        previous = line
    return problems


def test_docs_table_rows_have_as_many_cells_as_their_header(tmp_path: Path) -> None:
    """Test that no table of the documentation or the README has a row with more or fewer cells than its header."""
    sample = tmp_path / "sample.md"
    sample.write_text(
        "| a | b |\n| --- | --- |\n| 1 | 2 |\n| 1 | 2 | 3 |\n| 1 |\n| `x\\|y` | 2 |\n\n```text\n| 1 | 2 | 3 |\n```\n\n"
        "| a | b |\n| --- | --- | --- |\n",
        encoding="utf8",
    )
    assert _ragged_table_rows(sample) == [
        "3 cells under 2: | 1 | 2 | 3 |",
        "1 cell under 2: | 1 |",
        "the delimiter has 3 cells under 2: | a | b |",
    ]
    errors = [f"{path.relative_to(ROOT)}: {problem}" for path in _prose_files() for problem in _ragged_table_rows(path)]
    assert not errors, "\n".join(_capped(errors, 40, "the report"))


#: a link to the published documentation (the app's `/docs`), as the README and the code write it
_PUBLISHED = re.compile(
    r"https://wetterdienst\.eobs\.org/docs(?:/(?P<path>[\w./-]*?))?(?:#(?P<anchor>[\w-]+))?(?=[\s)\"'>`,]|$)"
)

#: the routes under `/docs` that are no page of `docs/`: Swagger UI, which is the REST API's own
_NOT_PAGES = ("rest-api/",)


def _anchor(heading: str) -> str:
    """Give the anchor MyST makes of a heading: lower case, the punctuation gone, the spaces hyphens."""
    heading = re.sub(r"[`*_]|\{[^}]*\}", "", heading.lower().strip())
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading))


def test_links_to_the_published_documentation_name_a_page_and_a_heading_that_exist() -> None:
    """Test that a link to wetterdienst.eobs.org/docs in the README, the code or the app is a page of `docs/`.

    These links are external to the conversion, so neither the converter nor the link check of the schedule finds one
    that a renamed page or heading broke: it is a 404, or a page that opens at its top, until someone follows it. A link
    is checked against the file of its page, and a fragment against the headings of that file.
    """
    sources = [
        README,
        *(ROOT / "src" / "wetterdienst").rglob("*.py"),
        *(ROOT / "app" / "app").rglob("*.vue"),
        *(ROOT / "app" / "app").rglob("*.ts"),
    ]
    found = [(path, match) for path in sources for match in _PUBLISHED.finditer(path.read_text(encoding="utf8"))]
    assert len(found) >= 20, "the pattern finds the links of the README and the code"
    wrong = []
    for path, match in found:
        where, target, anchor = path.relative_to(ROOT), (match["path"] or "").strip("/"), match["anchor"]
        if target.startswith(_NOT_PAGES):
            continue
        if target.endswith(".html"):
            wrong.append(f"{where}: {match[0]} has an address of Read the Docs, the app's has no `.html`")
            continue
        page = DOCS / f"{target}.md" if target else DOCS / "index.md"
        if not page.is_file():
            page = DOCS / target / "index.md"
        if not page.is_file():
            wrong.append(f"{where}: {match[0]} has no source {page.relative_to(ROOT)}")
        elif anchor:
            headings = {
                _anchor(heading["title"])
                for heading in re.finditer(r"^#{1,3} (?P<title>.+)$", page.read_text(encoding="utf8"), re.MULTILINE)
            }
            if anchor not in headings:
                wrong.append(f"{where}: {match[0]} names no heading of {page.relative_to(ROOT)}")
    assert not wrong, "\n".join(wrong)


def test_generated_provider_parts_are_under_their_own_headings() -> None:
    """Test that a `{provider-dataset}` stands under the heading of its dataset, on the page of its resolution."""
    wrong = []
    for path in sorted(COVERAGE.glob("**/*.md")):
        page = path.relative_to(COVERAGE).with_suffix("").as_posix()
        heading = None
        text = path.read_text(encoding="utf8")
        for match in re.finditer(r"^### (\S+)$|^```\{(provider-[a-z]+)\} (\S+)$", text, flags=re.MULTILINE):
            if match[1]:
                heading = match[1]
                continue
            if match[2] == "provider-licenses":
                continue
            own = {
                "provider-facts": page.removesuffix("/index"),
                "provider-matrix": page.removesuffix("/index"),
                "provider-resolution": page,
                "provider-dataset": f"{page}/{heading}",
            }[match[2]]
            if match[3] != own:
                wrong.append(f"{page}: {{{match[2]}}} {match[3]}, where it stands for {own}")
    assert not wrong, "\n".join(wrong)


def test_provider_facts_name_the_setting_of_every_network_that_needs_a_key() -> None:
    """Test that the generated key facts name a setting that exists for every network with a key, and no other."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415
    from wetterdienst.settings import Auth  # noqa: PLC0415

    needs_key = {
        f"{provider}/{network}"
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network) and Wetterdienst.resolve(provider, network).metadata.auth
    }
    assert set(provider_pages.AUTH_FIELDS) == needs_key
    assert set(provider_pages.AUTH_FIELDS.values()) <= set(Auth.model_fields)


def test_generated_descriptions_keep_what_the_model_says() -> None:
    """Test that a cell of a generated table, with the note it is marked with, says what the model says."""
    wrong = []
    for path in sorted(COVERAGE.glob("**/*.md")):
        for name, argument, body in provider_pages.DIRECTIVE.findall(path.read_text(encoding="utf8")):
            if name != "provider-dataset":
                continue
            text = provider_pages.render(name, argument, body)
            notes = {line[0]: line[2:] for line in text.splitlines() if line and line[0] in provider_pages.NOTE_MARKS}
            cells = dict(re.findall(r"^\| \{term\}`([a-z0-9_]+)` \| (.*?) \|", text, flags=re.MULTILINE))
            added = dict(line.split(": ", 1) for line in body.splitlines() if line.strip())
            provider, network, resolution, dataset = argument.split("/")
            metadata = Wetterdienst.resolve(provider, network).metadata
            model = next(d for r in metadata if r.name == resolution for d in r if d.name == dataset)
            for parameter in model.parameters:
                cell = cells[parameter.name].removesuffix(added.get(parameter.name, "")).strip()
                said = " ".join((parameter.description or "").split()).replace("|", "\\|")
                if cell and cell[-1] in notes:
                    note = notes[cell[-1]]
                    cell = f"{cell[:-1].removesuffix('.')}: {note[0].lower()}{note[1:]}"
                    ok = cell.casefold() == said.casefold()
                else:
                    ok = cell.rstrip(".") == said.rstrip(".")
                if not ok:
                    wrong.append(f"{argument} {parameter.name}: {cell!r} for {said!r}")
    assert not wrong, "\n".join(wrong)
