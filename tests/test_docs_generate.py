# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The pages the code makes for the app (GH-3419).

The functions of ``docs/_gen`` that write the glossary and the tables, and the generator (``docs/_gen/generate.py``)
that writes them with the API reference. The generator imports griffe, of the ``docs`` group: without it the whole
file is skipped.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import textwrap
from pathlib import Path

import pytest

from wetterdienst.metadata.parameter_table import PARAMETER_TABLE
from wetterdienst.util.warning_codes import WARNING_CODES, WARNING_GROUPS

# before the modules are loaded, which import them: a collection error would fail the whole run without the group
pytest.importorskip("griffe")

ROOT = Path(__file__).resolve().parents[1]
_GEN = ROOT / "docs" / "_gen"
# the modules import each other by name (`mosmix_elements` imports `mosmix_cadence`)
sys.path.insert(0, str(_GEN))


def _load(name: str, folder: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # a dataclass looks its module up
    spec.loader.exec_module(module)
    return module


parameter_glossary = _load("parameter_glossary", _GEN)
provider_licenses = _load("provider_licenses", _GEN)
mosmix_elements = _load("mosmix_elements", _GEN)
warning_codes_page = _load("warning_codes_page", _GEN)
api_reference = _load("api_reference", _GEN)
generate = _load("generate", _GEN)


# --- the glossary --------------------------------------------------------------------------------------------------


def test_the_glossary_has_an_entry_for_every_canonical_parameter() -> None:
    """A heading for each canonical name (the app links to them), in the order of the table, each paragraph in it."""
    entries = parameter_glossary.glossary_entries()
    names = [parameter.name for parameter in PARAMETER_TABLE]

    assert [entry.name for entry in entries] == names
    markdown = parameter_glossary.parameter_glossary_markdown(entries)
    assert re.findall(r"^### (.+)$", markdown, flags=re.MULTILINE) == names
    for entry in entries:
        for paragraph in entry.paragraphs:
            assert paragraph in markdown


def test_a_quality_mark_is_a_term_that_says_it_is_no_parameter() -> None:
    """It has no unit and no interpolation sentence, and points to the page of the flags."""
    entry = next(entry for entry in parameter_glossary.glossary_entries() if entry.name == "quality_wind")

    assert len(entry.paragraphs) == 2
    assert "[Quality flags](quality-flags.md)" in entry.paragraphs[1]


def test_a_parameter_has_a_unit_and_an_interpolation_sentence() -> None:
    """A parameter says its unit type and what it is interpolated by."""
    entry = next(entry for entry in parameter_glossary.glossary_entries() if entry.name == "temperature_air_mean_2m")

    assert entry.paragraphs[1].startswith("Unit type `temperature`, returned in `")
    assert any(paragraph.startswith("Interpolatable, using stations up to ") for paragraph in entry.paragraphs)


def test_the_definitions_are_tables_with_a_row_for_each_member() -> None:
    """The two closed sets of the answers are tables of their members."""
    aggregation = parameter_glossary.aggregation_definitions_markdown().splitlines()
    position = parameter_glossary.timestamp_position_definitions_markdown().splitlines()

    assert aggregation[0] == "| `aggregation` | meaning |"
    assert len(aggregation) == 2 + len(parameter_glossary.AGGREGATION_DEFINITIONS)
    assert position[0] == "| `timestamp_position` | meaning |"
    assert len(position) == 2 + len(parameter_glossary.TIMESTAMP_POSITION_DEFINITIONS)


# --- the tables of the extensions ----------------------------------------------------------------------------------


def test_the_licence_table_has_a_row_for_each_provider_and_reads_its_text_as_text() -> None:
    """A row for each provider, the licence a link to its text, the name its identifier stands for told below."""
    rows = provider_licenses.license_rows()
    lines = provider_licenses.provider_licenses_markdown(rows).splitlines()

    table = [line for line in lines if line.startswith("|")]
    assert table[0] == "| Provider | Networks | Licence | Credit line |"
    assert len(table) == 2 + len(rows)
    dwd = next(line for line in table if "(dwd/index.md)" in line)
    assert "[CC-BY-4.0](<https://" in dwd
    assert lines.count("- CC-BY-4.0: Creative Commons Attribution 4.0 International") == 1
    # the box the app's styles find the table by, with the blank lines that leave its inside Markdown
    assert lines[:2] == ["<!-- licences -->", ""]
    assert lines[-2:] == ["", "<!-- /licences -->"]


def test_a_cell_of_markup_characters_is_escaped_and_on_one_line() -> None:
    """What a provider wrote is text: the characters Markdown reads are escaped, the lines are one."""
    row = provider_licenses.LicenseRow(
        provider="x",
        name_english="A | B *c*",
        networks=("n1", "n2"),
        license=None,
        attribution="line one\nline `two` [x](y) <b> {term}",
    )

    line = provider_licenses.provider_licenses_markdown([row]).splitlines()[4]

    assert line == (
        "| [A \\| B \\*c\\*](x/index.md) | n1, n2 | None stated by the provider | "
        "line one line \\`two\\` \\[x\\](y) \\<b\\> \\{term\\} |"
    )


def test_the_mosmix_table_has_a_row_for_each_element_with_the_parameter_as_a_term() -> None:
    """A row for each element, and the parameter of each a `{term}` the glossary page answers."""
    rows = mosmix_elements.element_rows()
    lines = mosmix_elements.mosmix_elements_markdown(rows).splitlines()

    assert lines[0].startswith("| Element | Parameter | Window | Steps (UTC) | Product |")
    assert len(lines) == 2 + len(rows)
    assert all(f"{{term}}`{row.parameter}`" in line for row, line in zip(rows, lines[2:], strict=True))


# --- the warning codes ---------------------------------------------------------------------------------------------


def test_the_warning_codes_page_has_a_heading_for_each_code_under_the_heading_of_its_group() -> None:
    """The anchor of a code is the code: a heading of level 3 of its text, in the order of the registry."""
    markdown = warning_codes_page.warning_codes_markdown()

    assert re.findall(r"^## (.+)$", markdown, flags=re.MULTILINE) == [group.title for group in WARNING_GROUPS]
    assert re.findall(r"^### `(.+)`$", markdown, flags=re.MULTILINE) == [entry.code for entry in WARNING_CODES]
    for entry in WARNING_CODES:
        for text in (entry.meaning, entry.what_to_do, entry.where):
            assert text in markdown


def test_an_entry_says_what_to_do_and_where_it_is_told_and_links_the_pages_from_the_page() -> None:
    """The links of an entry are from the root of `docs/`, as the API reference writes them, wherever it is placed."""
    entry = next(entry for entry in WARNING_CODES if entry.code == "timeout-partial")

    lines = warning_codes_page.entry_markdown(entry)

    assert lines[0] == "### `timeout-partial`"
    assert f"**What to do.** {entry.what_to_do}" in lines
    assert f"**Told by.** {entry.where}" in lines
    assert lines[-2] == "See [An answer in part](docs:usage/restapi/limits.md#an-answer-in-part)."


def test_a_group_with_no_entry_is_not_written() -> None:
    """A heading with nothing under it is no group of the page."""
    only = [entry for entry in WARNING_CODES if entry.group == "places"]

    markdown = warning_codes_page.warning_codes_markdown(only)

    assert re.findall(r"^## (.+)$", markdown, flags=re.MULTILINE) == ["Alerts, storm cells and radar"]


# --- the generator -------------------------------------------------------------------------------------------------


def _package(tmp_path: Path) -> tuple[Path, Path]:
    """Make a package of a module and a class with docstrings of both kinds, and a docs folder that asks for them."""
    src = tmp_path / "src"
    (src / "wetterdienst" / "sub").mkdir(parents=True)
    (src / "wetterdienst" / "__init__.py").write_text("", encoding="utf8")
    (src / "wetterdienst" / "sub" / "__init__.py").write_text("", encoding="utf8")
    (src / "wetterdienst" / "sub" / "thing.py").write_text(
        textwrap.dedent(
            '''\
            """The things."""

            from __future__ import annotations


            class Thing:
                """A thing, as :class:`~wetterdienst.sub.thing.Other` is another.

                Attributes:
                    size: how big
                """

                size: int = 3

                def grow(self, by: int, other: Other | None = None) -> Other:
                    """Make it bigger.

                    Args:
                        by: how much, in
                            two lines
                        other: the one to take from | or none

                    Returns:
                        the other one

                    Raises:
                        ValueError: where it is negative
                    """

                def _hidden(self) -> None:
                    """Not documented."""


            class Other:
                """Another thing."""


            def make(kind: str) -> Thing:
                """Make a thing.

                :param kind: what kind
                :returns: the thing
                """
            ''',
        ),
        encoding="utf8",
    )
    docs = tmp_path / "docs"
    (docs / "library").mkdir(parents=True)
    (docs / "library" / "api.md").write_text(
        '# API\n\n```{autodoc2-object} wetterdienst.sub.thing.Thing\nrender_plugin = "myst"\n```\n\n'
        "```{autodoc2-object} wetterdienst.sub.thing\n```\n",
        encoding="utf8",
    )
    (docs / "library" / "other.md").write_text(
        "```{autodoc2-object} wetterdienst.sub.thing.Other\n```\n", encoding="utf8"
    )
    (docs / "_gen").mkdir()
    (docs / "_gen" / "skipped.md").write_text("```{autodoc2-object} wetterdienst.nowhere\n```\n", encoding="utf8")
    return docs, src


def test_the_objects_of_the_pages_are_found_in_the_order_of_the_files(tmp_path: Path) -> None:
    """The ``{autodoc2-object}`` blocks of the pages, none of a folder that starts with an underscore."""
    docs, _ = _package(tmp_path)

    found = api_reference.requested_objects(docs)

    assert [(item.page, item.path) for item in found] == [
        ("library/api.md", "wetterdienst.sub.thing.Thing"),
        ("library/api.md", "wetterdienst.sub.thing"),
        ("library/other.md", "wetterdienst.sub.thing.Other"),
    ]


def test_the_reference_has_a_table_for_each_section_and_links_the_objects_of_its_pages(tmp_path: Path) -> None:
    """A table for each section of a docstring, Google or Sphinx, and a link for each object the pages have."""
    docs, src = _package(tmp_path)
    out = tmp_path / "api"

    written = api_reference.write_reference(docs, src, out)

    assert written == ["wetterdienst.sub.thing.Thing", "wetterdienst.sub.thing", "wetterdienst.sub.thing.Other"]
    thing = (out / "wetterdienst.sub.thing.Thing.md").read_text(encoding="utf8")
    assert thing.startswith("## `wetterdienst.sub.thing.Thing`\n")
    # the role of the docstring is a link to the first page that has the object (the module of the first page holds it)
    # and the headings are the dotted path
    assert "[`Other`](docs:library/api.md#wetterdienstsubthingother)" in thing
    assert "### `wetterdienst.sub.thing.Thing.grow`" in thing
    assert "_hidden" not in thing
    assert "| `by` | int | how much, in two lines |" in thing
    # a name of an annotation that the reference documents is a link, the bar of a union is escaped for the cell
    assert (
        "| `other` | [`Other`](docs:library/api.md#wetterdienstsubthingother) \\| None | the one to take from \\| or none |"  # noqa: E501
        in thing
    )
    assert "| ValueError | where it is negative |" in thing
    assert "| `size` | int | how big |" in thing
    module = (out / "wetterdienst.sub.thing.md").read_text(encoding="utf8")
    assert "### `wetterdienst.sub.thing.make`" in module
    # a Sphinx field list is a table as well
    assert "| `kind` | str | what kind |" in module


def test_an_object_a_page_asks_for_that_is_not_there_is_an_error(tmp_path: Path) -> None:
    """A page that names an object the package does not have is an error, not a page without it."""
    docs, src = _package(tmp_path)
    (docs / "library" / "bad.md").write_text(
        "```{autodoc2-object} wetterdienst.sub.thing.Nothing\n```\n", encoding="utf8"
    )

    with pytest.raises(LookupError, match=r"wetterdienst\.sub\.thing\.Nothing is no object of the package"):
        api_reference.write_reference(docs, src, tmp_path / "api")


def test_the_anchor_of_an_object_is_its_path_without_the_dots() -> None:
    """The id the heading of an object gets in the app."""
    assert (
        api_reference.anchor("wetterdienst.core.interpolate.get_interpolated_df")
        == "wetterdienstcoreinterpolateget_interpolated_df"
    )


def test_the_generator_writes_every_directive_and_every_object_of_the_docs(tmp_path: Path) -> None:
    """Over the real docs and source: the six directives of the extensions and the 49 objects of the library pages."""
    manifest = generate.generate(tmp_path)

    assert manifest["directives"] == [
        "aggregation-definitions",
        "mosmix-elements",
        "parameter-glossary",
        "provider-licenses",
        "timestamp-position-definitions",
        "warning-codes",
    ]
    for name in manifest["directives"]:
        assert (tmp_path / f"{name}.md").read_text(encoding="utf8").strip()
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf8")) == manifest
    asked = {item.path for item in api_reference.requested_objects(ROOT / "docs")}
    assert set(manifest["api"]) == asked
    assert len(asked) >= 49
    assert all(
        (tmp_path / "api" / f"{path}.md").read_text(encoding="utf8").startswith(f"## `{path}`\n") for path in asked
    )


def test_the_generator_fails_for_an_empty_page_and_for_a_docs_folder_that_asks_for_no_object(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The docs stage of the app image stops where a page came out empty or no object is asked for."""
    monkeypatch.setattr(parameter_glossary, "parameter_glossary_markdown", lambda *_: "  \n")
    with pytest.raises(RuntimeError, match=r"generated pages are empty: \['parameter-glossary'\]"):
        generate.generate(tmp_path / "a")
    assert generate.main(["--out", str(tmp_path / "b")]) == 1

    monkeypatch.undo()
    docs, src = _package(tmp_path)
    (docs / "library" / "api.md").write_text("# API\n", encoding="utf8")
    (docs / "library" / "other.md").write_text("# Other\n", encoding="utf8")
    with pytest.raises(RuntimeError, match="asks for an object of the API reference"):
        generate.generate(tmp_path / "c", docs=docs, src=src)
