# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The MCP pages name the tools, their formats and the options left out as the server has them (GH-5104)."""

from __future__ import annotations

import asyncio
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client

from wetterdienst.ui import mcp as mcp_module
from wetterdienst.ui import restapi

USAGE = Path(__file__).resolve().parents[1] / "docs" / "usage"


@cache
def _tools() -> dict[str, Any]:
    """Give the tools the server lists, by name, with their input schemas."""

    async def listed() -> list[Any]:
        async with Client(mcp_module.build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    return {tool.name: tool.input_schema for tool in asyncio.run(listed())}


def _rows(page: str, after: str) -> list[list[str]]:
    """Give the cells of the rows of the table that follows `after` on a page."""
    text = (USAGE / page).read_text(encoding="utf8")
    table = re.search(r"^(\|.*\|\n)+", text[text.index(after) :], re.MULTILINE).group()
    return [row.strip("|\n").split("|") for row in table.splitlines(keepends=True)[2:]]


def test_the_start_page_names_each_tool_once() -> None:
    """Test that the table of tools is the tools of the server, each with its REST page."""
    named = []
    for _, tool, _ in _rows("mcp.md", "## The tools"):
        (name, page) = re.fullmatch(r" \[`(\w+)`\]\(([^)]+)\) ", tool).groups()
        assert (USAGE / page).is_file(), page
        named.append(name)
    assert sorted(named) == sorted(_tools())


def test_the_table_of_formats_has_the_choices_of_each_tool() -> None:
    """Test that the table names every tool with `format` once, with exactly the formats it offers."""
    listed: dict[str, list[str]] = {}
    for tools, formats in _rows("mcp/answers.md", "<!-- formats -->"):
        for tool in re.findall(r"`(\w+)`", tools):
            assert tool not in listed, tool
            listed[tool] = [choice.strip().strip("`") for choice in formats.split(",")]
    assert listed == {
        name: schema["properties"]["format"]["enum"]
        for name, schema in _tools().items()
        if "format" in schema["properties"]
    }


def test_the_page_says_which_tools_default_to_compact() -> None:
    """Test that every tool with a `format` answers compact unless told otherwise, and only `auth` has none."""
    without = [name for name, schema in _tools().items() if "format" not in schema["properties"]]
    assert without == ["auth"]
    assert {
        schema["properties"]["format"]["default"] for schema in _tools().values() if "format" in schema["properties"]
    } == {"compact"}


def test_the_list_of_options_left_out_is_the_server_s() -> None:
    """Test that the list names every option that no tool takes, and no other."""
    page = (USAGE / "mcp/arguments.md").read_text(encoding="utf8")
    block = page.partition("<!-- not-taken -->")[2].partition("<!-- /not-taken -->")[0]
    named = {
        name
        for item in block.strip().split("\n- ")
        for name in re.findall(r"`(\w+)`", item.partition(":")[0])
        if name != "format"
    }
    assert named == set(mcp_module._REST_ONLY_ARGUMENTS) | set(mcp_module._CHART_FORMATS)  # noqa: SLF001
    for name, schema in _tools().items():
        assert not named & set(schema["properties"]), name
