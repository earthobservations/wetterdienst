# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the MCP instructions tell a model about the country of a provider and the stations near a place (GH-3456).

A model asked for the forecast for Los Angeles refused it: `dwd/mosmix` is a German provider's, it took it for a
forecast for Germany. The `country` of a provider is its operator's, and says nothing of where its stations are. The
instructions are kept generic (no word about a particular provider or network, whose reach the data and not the text
has to answer), and say two things, which these tests hold to:

- the `country` of a provider is its operator's and no reason to refuse a place, and the same two steps, `stations`
  then `values`, serve a network of every `kind`, for a point and not only a name: by key phrases, not by the exact
  wording, which is improved without a new version, and
- the arguments the example call names are arguments of the tool that takes them.
"""

from __future__ import annotations

import ast
import asyncio
import re
from typing import TYPE_CHECKING, Any

import pytest

from tests.ui.instructions_limit import MAX_INSTRUCTIONS_CHARACTERS
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import INSTRUCTIONS
from wetterdienst.ui.providers import Provider

if TYPE_CHECKING:
    from collections.abc import Callable


def _text(*phrases: str) -> Callable[[str], bool]:
    """Say whether a text holds every phrase, in any case and whatever the white space."""

    def holds(text: str) -> bool:
        flat = " ".join(text.lower().split())
        return all(phrase.lower() in flat for phrase in phrases)

    return holds


@pytest.mark.parametrize(
    ("what", "holds"),
    [
        pytest.param("the country as the operator's", _text("`country`", "operator", "not the extent"), id="country"),
        pytest.param(
            "that it is no reason to refuse a place", _text("never conclude", "cannot serve a place"), id="refusal"
        ),
        pytest.param(
            "what to look at instead",
            _text("`kind`", "its `extent`", "what `stations` returns near the place"),
            id="instead",
        ),
        pytest.param(
            "the same steps for every kind", _text("same two steps", "any `kind`", "`forecast`"), id="every-kind"
        ),
        pytest.param(
            "the providers tool as the one for what reaches a place",
            _text("`providers`", "`extent` of each", "networks reach a place"),
            id="providers",
        ),
        pytest.param(
            "a point for the stations", _text("`latitude`", "`longitude`", "`rank`", "`distance`"), id="point"
        ),
    ],
)
def test_the_instructions_say(what: str, holds: Callable[[str], bool]) -> None:
    """The instructions carry what a model needs to not take the country of a provider for where its data is."""
    assert holds(INSTRUCTIONS), f"the instructions no longer say {what}"


def test_the_instructions_name_no_network_for_its_reach() -> None:
    """They say nothing of where a particular network has stations: that is for the data to answer, and it changes."""
    section = INSTRUCTIONS.partition("The same two steps serve a network")[2].partition("\n\n")[0]
    assert section, "the generic paragraph is gone"
    # a provider/network pair of the registry, named in the paragraph, would be a fact about its reach
    assert not re.search(r"\b(dwd|noaa|eccc|metno|knmi)/\w+", section)
    assert not _text("worldwide")(section)
    assert not _text("global")(section)


def test_the_instructions_stay_compact() -> None:
    """They are read on every connection: the cap is in `instructions_limit.py`, about 25 % under what they were."""
    assert len(INSTRUCTIONS) < MAX_INSTRUCTIONS_CHARACTERS


def test_the_instructions_name_the_tools_that_do_not_answer_compact_text_by_default() -> None:
    """The instructions say "All tools but `auth` answer compact": the exceptions come from the registered tools.

    A tool answers compact text by default if its `format` has `compact` as its default; a tool with no `format`
    (`auth`) answers a small JSON object. A new tool that answers otherwise makes this fail, until the line of the
    instructions names it.
    """
    exceptions = {
        name
        for name, tool in _tools().items()
        if tool.input_schema.get("properties", {}).get("format", {}).get("default") != "compact"
    }
    assert exceptions == {"auth"}
    flat = " ".join(INSTRUCTIONS.split())
    assert "All tools but `auth` answer compact" in flat
    # what the compact text is, said once here and in no tool
    for rule in ("empty cell = null", "(warnings too)", "unit in column line"):
        assert rule in flat, rule
    assert INSTRUCTIONS.count("compact") == 1


def test_the_instructions_are_shown_whole_by_claude_code() -> None:
    """Claude Code passes a server's instructions on cut at about 4,096 characters, marked `[truncated]` (GH-4319).

    What stands after that point never reaches the model (`benchmarks/mcp/README.md`, "What the benchmark sees of the
    instructions"), so the whole text has to be inside it: a rule that must be read goes in before the least
    important ones, and a sentence that does not fit is moved to the description of the tool it concerns.
    """
    assert len(INSTRUCTIONS) < 4096


def test_every_tool_description_is_shown_whole_by_claude_code() -> None:
    """Claude Code caps each MCP tool description at 4,096 characters, as it does the instructions (GH-4319).

    Its limit is `CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH`, 4,096 by default (16,384 for a tool loaded through tool
    search; read in the binary of 2.1.326). What a description says after that point never reaches the model, so a
    sentence that must be read, as the `quality_flags` one of `values`, has to stay inside it.
    """
    too_long = {
        name: len(tool.description or "") for name, tool in _tools().items() if len(tool.description or "") >= 4096
    }
    assert not too_long, f"tool descriptions that Claude Code would cut: {too_long}"


def test_the_most_important_rules_come_first() -> None:
    """The order the maintainer chose (GH-4319): the choice of tool, then `parameters`, then provider/network."""
    positions = [
        INSTRUCTIONS.index("## Choosing a tool"),
        INSTRUCTIONS.index("ALWAYS use `stations` then `values`"),
        INSTRUCTIONS.index("ONLY when the user explicitly asks for an interpolated"),
        INSTRUCTIONS.index("use `statistics`"),
        INSTRUCTIONS.index("- parameters:"),
        INSTRUCTIONS.index("- provider/network:"),
        INSTRUCTIONS.index("Call `providers`"),
        INSTRUCTIONS.index("- periods:"),
        INSTRUCTIONS.index("## Reading results"),
    ]
    assert positions == sorted(positions)


def test_the_country_of_a_provider_is_described_as_the_operators() -> None:
    """The schema, which the REST docs and the MCP tool schemas of `providers` come from, says what `country` is."""
    properties = Provider.model_json_schema()["properties"]
    assert _text("agency that runs", "not the extent of its data")(properties["country"]["description"])
    assert _text("operator's", "not the extent of its data")(properties["country_code"]["description"])


def _tools() -> dict[str, Any]:
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    return asyncio.run(listed())


def test_the_providers_tool_says_what_its_country_is() -> None:
    """The tool a model asks which networks reach a place is described with the operator's country and the extent."""
    description = _tools()["providers"].description or ""

    assert _text("country of the agency that runs it", "not the extent of its data", "`extent`")(description)


def test_the_example_names_arguments_the_tool_takes() -> None:
    """The `stations` call of the instructions, written with placeholders, uses only arguments the tool has."""
    calls = re.findall(r"^\s+stations\((.*<provider>.*)\)\s*$", INSTRUCTIONS, flags=re.MULTILINE)
    assert len(calls) == 1, "the instructions have no single example with placeholders"
    # the placeholders are no Python: read the names of the arguments, as a model would write them
    call = ast.parse(re.sub(r"<(\w+)>", r"\1", f"stations({calls[0]})"), mode="eval").body
    assert isinstance(call, ast.Call)
    named = {keyword.arg for keyword in call.keywords}

    taken = set(_tools()["stations"].input_schema["properties"])

    assert {"provider", "network", "parameters", "latitude", "longitude", "rank"} <= named
    assert named <= taken, f"stations does not take {sorted(named - taken)}"


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_the_station_of_an_estimate_says_it_is_answered_at_its_own_altitude(tool: str) -> None:
    """The instructions no longer say so, to stay compact: the schema of the tool does, where the argument is."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def read() -> Any:  # noqa: ANN401
        tools = await build_mcp_server(restapi.app).list_tools()
        return next(t for t in tools if t.name == tool)

    description = asyncio.run(read()).parameters["properties"]["station"]["description"]

    assert _text("own altitude", "no `elevation` is needed")(description)
