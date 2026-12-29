# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the option lists of the command line pages to the command line itself (GH-5104).

A page lists options between `<!-- options: command ... -->` and `<!-- /options -->`, in the entries the endpoint pages
have:

    - **`--name`** · type · required | default `x` | optional

      What it does.

An entry may name several options that share type and default. The commands of the block all take each option in it,
with that type and default, and every option of every command is listed exactly once. An option that is added, renamed
or retyped fails here until the page follows. The sentences are written by hand.

The pages of options that several commands share say under each entry which commands take it, as `Commands: ...`.
The formats of `--format` differ by command: they are one entry and a table between `<!-- formats -->` marks.
"""

import re
from pathlib import Path

import click
import pytest

from tests.test_docs_endpoint_pages import _type
from wetterdienst.ui.cli import cli

ROOT = Path(__file__).parent.parent
USAGE = ROOT / "docs" / "usage"
INDEX = USAGE / "cli.md"
PAGES = (INDEX, *sorted((USAGE / "cli").glob("*.md")))

_BLOCK = re.compile(r"^<!-- options: ([\w -]+) -->\n(.*?)^<!-- /options -->$", re.MULTILINE | re.DOTALL)
_ENTRY = re.compile(
    r"^- (?P<names>\*\*`--[\w-]+`\*\*(?:, \*\*`--[\w-]+`\*\*)*) · (?P<type>[^·\n]+) · (?P<default>[^\n]+)$"
)
_NAME = re.compile(r"`(--[\w-]+)`")
# more choices than this would make an entry a wall of names: the page lists them folded, under the block
_LONG_CHOICE = 10


def _type_of(param: click.Parameter) -> str:
    """Name the type of an option in the words of the pages."""
    # the formats differ from command to command: one entry, and a table that is held to each command's choices
    if param.opts[0] == "--format":
        return "one of the formats of the command, see the table"
    kind = param.type
    if getattr(param, "count", False):
        return "flag, once or twice"
    if isinstance(kind, click.types.BoolParamType):
        return _type({"type": "boolean"})
    if isinstance(kind, click.Choice):
        if len(kind.choices) > _LONG_CHOICE:
            return "one of the quantities below"
        return _type({"type": "string", "enum": list(kind.choices)})
    if isinstance(kind, (click.IntRange, click.FloatRange)):
        schema = {"type": "integer" if isinstance(kind, click.IntRange) else "number"}
        if kind.min is not None:
            schema["exclusiveMinimum" if kind.min_open else "minimum"] = kind.min
        if kind.max is not None:
            schema["maximum"] = kind.max
        return _type(schema)
    names = {"text": "string", "integer": "integer", "float": "number"}
    return _type({"type": names[kind.name]})


def _options(command: click.Command) -> dict[str, tuple[str, str]]:
    """Give the type and the default of each option of a command, in the words of the pages."""
    found = {}
    for param in command.params:
        if getattr(param, "hidden", False):
            continue
        if param.required:
            default = "required"
        else:
            value = param.to_info_dict()["default"]
            if value is None or value == () or type(value).__name__ == "Sentinel" or getattr(param, "count", False):
                default = "optional"
            else:
                default = f"default `{str(value).lower() if isinstance(value, bool) else value}`"
        found[param.opts[0]] = (_type_of(param), default)
    return found


def _listed() -> dict[str, list[tuple[str, tuple[str, str], Path]]]:
    """Give what the pages list for each command: the option, its type and default, and the page."""
    listed: dict[str, list[tuple[str, tuple[str, str], Path]]] = {name: [] for name in cli.commands}
    for page in PAGES:
        text = page.read_text(encoding="utf8")
        blocks = _BLOCK.findall(text)
        assert len(blocks) == len(re.findall(r"^<!-- options:", text, re.MULTILINE)), (
            f"{page.name}: a block is not closed"
        )
        for commands, block in blocks:
            items = [line for line in block.splitlines() if line.startswith("- ")]
            assert items, f"{page.name}: a block of {commands} lists nothing"
            for line in items:
                entry = _ENTRY.match(line)
                assert entry, f"{page.name}: an item is no entry: {line}"
                for command in commands.split():
                    assert command in listed, f"{page.name}: no command {command}"
                    listed[command] += [
                        (name, (entry["type"], entry["default"]), page) for name in _NAME.findall(entry["names"])
                    ]
    return listed


@pytest.mark.parametrize("command", sorted(cli.commands))
def test_the_pages_list_the_options_of_the_command(command: str) -> None:
    """Test that every option of the command is listed once, with its type and default, and no other."""
    entries = _listed()[command]
    names = [name for name, _, _ in entries]
    assert len(names) == len(set(names)), f"listed twice: {sorted({n for n in names if names.count(n) > 1})}"
    documented = _options(cli.commands[command])
    assert set(names) == set(documented), (
        f"missing from the pages: {sorted(set(documented) - set(names))}, "
        f"no option of {command}: {sorted(set(names) - set(documented))}"
    )
    assert {name: said for name, said, _ in entries} == documented


@pytest.mark.parametrize("name", ["output.md", "select.md"])
def test_a_shared_option_names_its_commands(name: str) -> None:
    """Test that each entry of a page of shared options names the commands of its block, so a reader sees them."""
    for commands, block in _BLOCK.findall((USAGE / "cli" / name).read_text(encoding="utf8")):
        entries = re.split(r"^(?=- \*\*)", block.split("<!-- /parameters -->")[0], flags=re.MULTILINE)[1:]
        assert entries
        for entry in entries:
            # the table below this entry names its commands
            if entry.startswith("- **`--format`**"):
                continue
            (named,) = re.findall(r"^  Commands: ([^.]+)\.$", entry, re.MULTILINE | re.DOTALL)
            assert re.findall(r"`([\w-]+)`", named) == commands.split(), entry


def test_the_table_of_formats_has_the_choices_of_each_command() -> None:
    """Test that the table names every command with `--format` once, with exactly its choices, in click's order."""
    text = (USAGE / "cli" / "output.md").read_text(encoding="utf8")
    (table,) = re.findall(r"^<!-- formats -->\n(.*?)^<!-- /formats -->$", text, re.MULTILINE | re.DOTALL)
    listed: dict[str, list[str]] = {}
    for row in table.strip().splitlines()[2:]:
        commands, formats = row.strip("|").split("|")
        for command in re.findall(r"`([\w-]+)`", commands):
            assert command not in listed, command
            listed[command] = [choice.strip().removeprefix("`").removesuffix("`") for choice in formats.split(",")]
            assert all(f"`{choice}`" in formats for choice in listed[command]), row
    assert listed == {
        name: list(param.type.choices)
        for name, command in cli.commands.items()
        for param in command.params
        if param.opts[0] == "--format"
    }


def test_a_long_choice_is_listed_in_full() -> None:
    """Test that the quantities of `--unit-type`, too many for an entry, are listed on its page."""
    text = (USAGE / "cli" / "discover.md").read_text(encoding="utf8")
    (listed,) = re.findall(
        r"<summary>The quantities of <code>--unit-type</code></summary>\n(.*?)</details>", text, re.DOTALL
    )
    (option,) = (param for param in cli.commands["glossary"].params if param.name == "unit_type")
    assert re.findall(r"`(\w+)`", listed) == list(option.type.choices)


def test_the_start_page_has_a_row_and_a_toctree_entry_for_each() -> None:
    """Test that every command is in the table of the start page and every page is in its toctree."""
    text = INDEX.read_text(encoding="utf8")
    rows = re.findall(r"^\| `([\w-]+)` \| [^|]+ \| \[[^\]]+\]\((cli/[\w-]+\.md)(?:#[\w-]+)?\) \|$", text, re.MULTILINE)
    assert sorted(name for name, _ in rows) == sorted(cli.commands)
    for page in PAGES[1:]:
        assert re.search(rf"<cli/{page.name}>$", text, re.MULTILINE), page.name
