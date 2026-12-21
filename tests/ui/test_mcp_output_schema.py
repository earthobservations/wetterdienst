# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Every tool advertises an output schema, so a result carries the structured content the schema asks for (GH-4923).

FastMCP 4.2.10 gives a tool no output schema where a success response of its route can answer a body that is not
JSON. A route declares the compact text beside its JSON, so every tool lost its schema, the JSON answers came as the
bare object and the compact text as no structured content at all. The copy of the REST document the tools are made
from (`_slim_for_tools`) declares the JSON alone for a 2xx, which is what FastMCP before 4.2.10 read.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastmcp")

from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import _TOOL_FORMAT_DEFAULTS, _TOOL_NAMES, _slim_for_tools


def _tool_operations(spec: dict) -> dict:
    return {
        _TOOL_NAMES[operation["operationId"]]: operation
        for item in spec["paths"].values()
        for operation in item.values()
        if isinstance(operation, dict) and operation.get("operationId") in _TOOL_NAMES
    }


def test_the_tools_copy_declares_json_alone_for_a_success_where_the_rest_document_has_the_compact_text() -> None:
    """The REST document keeps the compact text as a media type of the route; the tools' copy has none."""
    rest = _tool_operations(restapi.app.openapi())
    tools = _tool_operations(_slim_for_tools(restapi.app.openapi()))
    assert set(tools) == set(_TOOL_NAMES.values())
    assert any(COMPACT_MEDIA_TYPE in operation["responses"]["200"]["content"] for operation in rest.values())
    for name, operation in tools.items():
        for status, response in operation["responses"].items():
            if status.startswith("2") and response.get("content"):
                assert set(response["content"]) == {"application/json"}, name


def test_every_tool_advertises_an_output_schema_and_one_that_answers_text_admits_a_string() -> None:
    """A tool lists with its output schema, and one whose default is the compact text has a string in it."""
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tools = asyncio.run(listed())
    assert set(tools) == set(_TOOL_NAMES.values())
    for name, tool in tools.items():
        assert tool.output_schema is not None, name
        if name in _TOOL_FORMAT_DEFAULTS:
            assert "string" in str(tool.output_schema), name
