# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The MCP tools describe themselves in fewer words than the REST routes they are made from (GH-4319).

Every session pays for the tool list, and the 15 descriptions were 19,230 characters, written for a reader of the
REST documentation: they repeat the workflow and the example calls of the server's `instructions`, the enums and
defaults of the options' descriptions, and the shape of an answer its schema states. `ui.mcp._TOOL_DESCRIPTIONS`
holds the text of each tool, in the MCP layer only: the REST API's description, `tests/ui/openapi.snapshot.json` and
the docs keep the docstring of the route.

Held here: every tool has exactly one text, written against the REST description it has now; building the server does
not change the REST document; the characters of all the descriptions have a ceiling, so that growth is seen; and the
rules that only a tool description tells a model are still there (the benchmark's cases depend on them).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("fastmcp")

from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import (
    _TOOL_DESCRIPTION_OF,
    _TOOL_DESCRIPTIONS,
    _TOOL_NAMES,
    build_mcp_server,
)

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: the characters of the 15 descriptions, a little above what they have (14,172 when they were shortened; 19,230
#: before; 14,398 with what `kostra` and `station_ids` say of the version and the filters, GH-4593, GH-4319, and what
#: `providers` says of its compact text, GH-4513, and 14,669 with the sentence of `interpolate` and `summarize` that
#: says their default is the compact text and the clause of `summarize` that names where the compact text has the
#: station a reading was taken from: 271 more for the two, GH-4513, and 15,040 with the sentence of `stations` that says
#: its default is the compact text, what its table leaves out, that a `# column: value` line under its heading is no
#: filter and what its `# parameters:` lines are for: 371 more, GH-4513, and 15,051 with the `station_ids` text, and
#: 15,323 with the text of `coverage` that says its default is the compact text, how a parameter is written from its
#: table and what a `# column: value` line is: 272 more, GH-4513, and 15,697 with the
#: sentence of `statistics` that says its default is the compact text, where its groups, series and `over_groups`
#: are, what a `# column: value` line is and that a column `mean(°C)` is the aggregate `mean`: 374 more, GH-4513, and
#: 16,073 with the sentence of `station_ids` that says its default is the compact text, what its header and its tables
#: are and what a `# column: value` line is: 376 more, GH-4622, and 16,491 with the sentence of `history` that says its
#: default is the compact text, where its sections are, that an empty `valid_to` is a record that still holds and what
#: a cut leaves out: 418 more, GH-4622, and 16,680 with the sentence of `kostra` that says its default is the compact
#: text and what its header and its table are: 189 more, and 16,809 with the sentence of `glossary` that says its
#: default is the compact text and that an answer over the budget is cut: 129 more, and 16,928 with the sentence of
#: `alerts` that says its default is the compact text and where the areas of a warning are: 119 more, and 17,009 with
#: the sentence of `storm_cells` that says its default is the compact text and which its tables are: 81 more, and 17,088
#: with the sentence of `issues` that says its default is the compact text: 79 more, GH-4622; 16,397 once the 14
#: descriptions stopped saying "Answers compact text by default (format=json for the JSON)", which the server's
#: instructions say once: 691 fewer, GH-4622), and 16,415 with the clause of `statistics` that names `reference`,
#: GH-4797.
#: Raise it only for a rule a model needs
CEILING = 16_415

#: Claude Code cuts a description at this many characters
CLAUDE_CODE_CUT = 4096


def _rest_descriptions() -> dict[str, tuple[str, str]]:
    """Give the path and the description of each tool's route, as the REST app's OpenAPI document has them."""
    described = {}
    for path, item in restapi.app.openapi()["paths"].items():
        operation = item.get("get", {})
        if (tool := _TOOL_NAMES.get(operation.get("operationId"))) is not None:
            described[tool] = (path, operation["description"])
    return described


def _tool_descriptions() -> dict[str, str]:
    async def listed() -> dict[str, str]:
        return {tool.name: tool.description or "" for tool in await build_mcp_server(restapi.app).list_tools()}

    return asyncio.run(listed())


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_every_tool_has_exactly_one_description() -> None:
    """A tool without an entry would keep its route's docstring, which is the length this change removes."""
    names = [entry.tool for entry in _TOOL_DESCRIPTIONS]
    assert sorted(names) == sorted(_TOOL_NAMES.values())
    assert len(names) == len(set(names))
    assert set(_TOOL_DESCRIPTION_OF) == set(names)


def test_the_tools_carry_these_texts_and_each_is_whole_for_claude_code() -> None:
    """What a client lists is the entry, as it is written, and none is cut at 4,096 characters."""
    described = _tool_descriptions()
    for entry in _TOOL_DESCRIPTIONS:
        assert described[entry.tool] == entry.text, entry.tool
        assert entry.text == entry.text.strip(), entry.tool
        assert len(entry.text) < CLAUDE_CODE_CUT, entry.tool


def test_the_texts_are_shorter_in_all_than_the_route_descriptions_they_replace() -> None:
    """The routes' docstrings, with the advice a tool appended to three of them, are the 19,230 characters it was."""
    rest = sum(len(description) for _, description in _rest_descriptions().values())
    mcp = sum(len(entry.text) for entry in _TOOL_DESCRIPTIONS)
    assert mcp < rest * 0.85, (mcp, rest)


def test_a_text_is_read_again_when_its_rest_description_changes() -> None:
    """Each entry holds the fingerprint of the REST text it was written against: a change fails here, to be read."""
    rest = _rest_descriptions()
    for entry in _TOOL_DESCRIPTIONS:
        fingerprint = hashlib.sha256(rest[entry.tool][1].encode()).hexdigest()[:12]
        assert fingerprint == entry.of, (
            f"the REST description of `{entry.tool}` changed: re-read its MCP text "
            f"(and write {fingerprint} as its `of`)"
        )


def test_the_rest_document_keeps_the_route_descriptions_after_a_server_is_built() -> None:
    """The tools are made from a copy: the REST document keeps the docstring, which the snapshot holds."""
    build_mcp_server(restapi.app)
    snapshot = json.loads((Path(__file__).parent / "openapi.snapshot.json").read_text(encoding="utf-8"))
    for tool, (path, description) in _rest_descriptions().items():
        assert description != _TOOL_DESCRIPTION_OF[tool], tool
        assert snapshot["paths"][path]["get"]["description"] == description, tool


def test_the_descriptions_stay_under_the_ceiling() -> None:
    """Growth of the tool list is seen here: a text that needs more room raises the ceiling on purpose."""
    total = sum(len(entry.text) for entry in _TOOL_DESCRIPTIONS)
    assert total <= CEILING, f"the tool descriptions are {total:,} characters, the ceiling {CEILING:,}"


#: the rules that only a tool description says (the server's `instructions` do not), and the ones a case of
#: `benchmarks/mcp/cases.json` depends on: key phrases, whatever the white space and case
_RULES: dict[str, tuple[str, ...]] = {
    "values": (
        "`quality_flags` is null or the source's own flags",
        "`kind:code` tokens",
        "last `raw:<text>` token",
        "the last row of its compact table",
        "the last item of its group, not of the array",
        "In the compact text, flags are the table's default",
        "cut to 40,000 characters",
        "`metadata.search`",
        "`max_rows`",
    ),
    "coverage": (
        "the JSON has `metadata` and `resolutions`, whose `datasets` hold the `parameters`",
        "`unit` of a parameter",
        "`unit_source`",
        "`aggregation`",
        "`timestamp_position`",
        "`null` means the source does not state it",
    ),
    "auth": (
        "`valid`",
        "treat null as unknown",
        "only `valid` can be null",
        "the one call that probes the provider",
        "`providers` does not probe",
    ),
    "providers": (
        "the operator's country, not the extent of its data",
        "`attribution`",
        "`license`",
        "`configured`",
        "`auth` does",
    ),
    "interpolate": ("ALWAYS `stations` -> `values`", "explicitly asks"),
    "summarize": ("ALWAYS `stations` -> `values`", "explicitly asks", "NOT a plain-language weather summary"),
    "statistics": ("plus `aggregate`", "`complete`", "`max_missing`", "answer-truncated"),
    "alerts": ("no-area-matched", "no all-clear", "answer-truncated", "no-alerts-for-place"),
    "storm_cells": ("no-storm-cells-for-place", "scan-stale", "no all-clear", "every cell of Germany"),
    "kostra": ("`duration`", "not measurements at the point"),
    "station_ids": ("Do not repeat it", "about 9 s", "`matched_by`", "`match`", "`name`"),
    "stations": ("`station_id`", "an empty list is a 200, not an error"),
    "glossary": ("`quality_flags`", "`aggregation`"),
    "history": ("not weather", "needs `parameters`"),
    "issues": ("provider=dwd",),
}


@pytest.mark.parametrize("tool", sorted(_RULES))
def test_the_rules_that_only_the_description_tells_are_still_there(tool: str) -> None:
    """A phrase of a rule a model has from no other text, so that a shortening that drops it fails here."""
    text = _flat(_TOOL_DESCRIPTION_OF[tool]).lower()
    for phrase in _RULES[tool]:
        assert _flat(phrase).lower() in text, (tool, phrase)


def test_no_description_names_a_server_setting_or_an_option_the_tools_lack() -> None:
    """A model cannot set an environment variable, and a tool does not take the options it has left out."""
    for entry in _TOOL_DESCRIPTIONS:
        assert "WD_" not in entry.text, entry.tool
        for option in ("pretty", "skip_empty", "skip_threshold", "min_coverage", "min_coverage_by"):
            assert option not in entry.text, (entry.tool, option)
