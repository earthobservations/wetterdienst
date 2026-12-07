# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The input schemas of the MCP tools write an optional option as its plain type, not as `anyOf` with `null` (GH-4318).

FastAPI writes `anyOf: [<type>, {"type": "null"}]` for every option that may be left out: 114 of them in the 15 tools,
3,144 characters of the schemas of every client (the transform also takes the `default: false` of `all` into the plain
type and the `null` out of the two-type options of `parameters`, `stations` and the like). A missing option is an option
not given, and so is a `null` one, since FastMCP sends no query parameter whose argument is `null`: the last test
here sends every optional option both ways to the real routes' stand-in and holds the two requests to be equal.
"""

from __future__ import annotations

import asyncio
import functools
import json
from typing import Any

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client

from tests.ui.test_mcp_formats import _argument_for
from tests.ui.test_mcp_slim_schemas import _query_parameters, _stand_in
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui import mcp, restapi
from wetterdienst.ui.mcp import _NULL_IS_A_VALUE, _slim_for_tools, _without_null_members, build_mcp_server

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_NULL = {"type": "null"}


def _listed() -> dict[str, Any]:
    return _server()["tools"]


@functools.cache
def _server() -> dict[str, Any]:
    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {
                "tools": {tool.name: tool for tool in await client.list_tools()},
                "instructions": client.instructions,
            }

    return asyncio.run(listed())


def _members_of_null(node: Any, path: str = "") -> list[str]:  # noqa: ANN401
    """Name every schema in a JSON value whose `anyOf` has a `{"type": "null"}` member (written apart from the code)."""
    found: list[str] = []
    if isinstance(node, dict):
        if _NULL in (node.get("anyOf") or []):
            found.append(path)
        for key, value in node.items():
            found += _members_of_null(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _members_of_null(value, f"{path}[{index}]")
    return found


# the transform


def test_a_single_type_is_inlined_and_keeps_its_description_and_bounds() -> None:
    """One member left is the option itself, with its bounds and its description."""
    schema = {"anyOf": [{"type": "integer", "minimum": 1}, _NULL], "description": "How many."}

    assert _without_null_members(schema) == {"type": "integer", "minimum": 1, "description": "How many."}


def test_the_options_own_description_and_default_win_over_the_members() -> None:
    """Where both have a description or a default, the option's own is the one that is kept."""
    schema = {
        "anyOf": [{"type": "boolean", "description": "of the member", "default": True}, _NULL],
        "description": "of the option",
        "default": False,
    }

    assert _without_null_members(schema) == {"type": "boolean", "description": "of the option", "default": False}


def test_several_types_stay_an_any_of_without_the_null() -> None:
    """Two members left stay the `anyOf` of those two."""
    schema = {
        "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}, _NULL],
        "description": "Ids.",
    }

    assert _without_null_members(schema) == {
        "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
        "description": "Ids.",
    }


def test_a_ref_member_is_inlined_beside_the_description() -> None:
    """A `$ref` member is inlined: the reference stands beside the option's description."""
    schema = {"anyOf": [{"$ref": "#/$defs/Mode"}, _NULL], "description": "The mode."}

    assert _without_null_members(schema) == {"$ref": "#/$defs/Mode", "description": "The mode."}


def test_an_enum_and_an_object_member_are_inlined_whole() -> None:
    """An enum and an object member keep everything they have."""
    enum = {"anyOf": [{"enum": ["soft", "hard"], "type": "string"}, _NULL]}
    mapping = {"anyOf": [{"type": "object", "additionalProperties": {"type": "string"}}, _NULL], "description": "x"}

    assert _without_null_members(enum) == {"enum": ["soft", "hard"], "type": "string"}
    assert _without_null_members(mapping) == {
        "type": "object",
        "additionalProperties": {"type": "string"},
        "description": "x",
    }


def test_a_null_default_is_dropped_and_another_default_is_kept() -> None:
    """A `default` of `null` goes with the member, any other default stays."""
    assert _without_null_members({"anyOf": [{"type": "string"}, _NULL], "default": None}) == {"type": "string"}
    assert _without_null_members({"anyOf": [{"type": "string"}, {"type": "integer"}, _NULL], "default": None}) == {
        "anyOf": [{"type": "string"}, {"type": "integer"}]
    }
    assert _without_null_members({"anyOf": [{"type": "boolean"}, _NULL], "default": False}) == {
        "type": "boolean",
        "default": False,
    }


def test_a_nested_null_is_a_value_and_stays() -> None:
    """Only the option's own `anyOf` is read: a `null` inside it (an item, a property, a definition) is kept."""
    schema = {
        "anyOf": [{"type": "array", "items": {"anyOf": [{"type": "string"}, _NULL]}}, _NULL],
        "description": "x",
    }
    nested = {
        "type": "object",
        "properties": {"a": {"anyOf": [{"type": "number"}, _NULL]}},
        "$defs": {"Thing": {"anyOf": [{"type": "integer"}, _NULL]}},
    }

    assert _without_null_members(schema) == {
        "type": "array",
        "items": {"anyOf": [{"type": "string"}, _NULL]},
        "description": "x",
    }
    assert _without_null_members(nested) == nested
    # an object option that is an `anyOf` of its own keeps the nullable property it has
    option = {"anyOf": [nested, _NULL]}
    assert _without_null_members(option) == nested


def test_a_schema_that_has_only_null_stays_and_a_default_or_an_enum_is_data() -> None:
    """Nothing is left to write for a lone `null`; a default or an enum that holds the member is data."""
    only_null = {"anyOf": [_NULL]}
    assert _without_null_members(only_null) == only_null
    # an option that is called `anyOf`, and a default or an enum that holds the member, are data
    data = {
        "properties": {"anyOf": {"type": "string"}},
        "default": {"anyOf": [{"type": "string"}, _NULL]},
        "enum": [{"anyOf": [{"type": "string"}, _NULL]}],
    }
    assert _without_null_members(data) == data


def test_the_argument_is_not_changed() -> None:
    """The transform is pure: the schema it is given is the one it had."""
    schema = {"anyOf": [{"type": "string"}, _NULL], "default": None}

    _without_null_members(schema)

    assert schema == {"anyOf": [{"type": "string"}, _NULL], "default": None}


def _document(*, required: bool = False) -> dict[str, Any]:
    parameter = {
        "name": "latitude",
        "in": "query",
        "required": required,
        "schema": {"anyOf": [{"type": "number"}, _NULL], "title": "Latitude", "description": "Where."},
    }
    return {
        "paths": {"/api/v1/stations": {"get": {"operationId": "stations_api_stations_get", "parameters": [parameter]}}}
    }


def _slimmed(document: dict[str, Any]) -> dict[str, Any]:
    return _slim_for_tools(document)["paths"]["/api/v1/stations"]["get"]["parameters"][0]["schema"]


def test_an_optional_query_parameter_is_slimmed_and_the_document_it_came_from_is_not() -> None:
    """`_slim_for_tools` slims an optional query parameter of its copy and leaves the document alone."""
    document = _document()

    assert _slimmed(document) == {"type": "number", "description": "Where."}
    assert document == _document()


def test_a_required_option_keeps_its_null() -> None:
    """An option that is asked for is not left out, so a `null` of it is an answer of its own."""
    assert _NULL in _slimmed(_document(required=True))["anyOf"]


def test_an_option_whose_null_is_a_value_keeps_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The table of exceptions is what holds a `null` that is not an option left out; it is empty today."""
    monkeypatch.setattr(mcp, "_NULL_IS_A_VALUE", frozenset({("stations", "latitude")}))

    assert _NULL in _slimmed(_document())["anyOf"]
    # and an option of another tool is slimmed
    other = _document()
    other["paths"]["/api/v1/stations"]["get"]["operationId"] = "values_api_values_get"
    assert _slimmed(other) == {"type": "number", "description": "Where."}


def test_no_option_of_a_tool_is_an_exception_and_why() -> None:
    """Every option is a query parameter, which FastMCP does not send as `null`: none keeps its `null`."""
    assert frozenset() == _NULL_IS_A_VALUE


# the tools


def test_no_input_schema_of_a_tool_has_a_null_member_left() -> None:
    """No input schema of a tool lists `null` as a member, but for the table of exceptions (empty)."""
    for name, tool in _listed().items():
        left = [
            path for path in _members_of_null(tool.input_schema) if (name, path.split("/")[2]) not in _NULL_IS_A_VALUE
        ]
        assert left == [], name


def test_an_option_a_tool_asks_for_is_still_required_and_the_options_are_the_same() -> None:
    """What a tool requires is what its route requires: a required option is no optional one."""
    for name, tool in _listed().items():
        route = _query_parameters(name)
        required = {option for option, parameter in route.items() if parameter.get("required")}
        assert set(tool.input_schema.get("required", [])) == required, name


def _without_the_transform() -> dict[str, Any]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(mcp, "_without_null_members", lambda schema: schema)
        return _server.__wrapped__()


def _stripped_of_null(option: dict[str, Any]) -> dict[str, Any]:
    """Give an option's schema without the null member of its own `anyOf` (written apart from the code under test)."""
    members = option.get("anyOf")
    if not isinstance(members, list) or _NULL not in members:
        return option
    rest = [member for member in members if member != _NULL]
    slim = {key: value for key, value in option.items() if key != "anyOf"}
    return {**rest[0], **slim} if len(rest) == 1 else {**slim, "anyOf": rest}


def test_the_input_schemas_differ_by_the_null_members_alone() -> None:
    """No type, enum, bound, `required` or description changes; descriptions and instructions are the ones they were."""
    before = _without_the_transform()
    after = _listed()

    assert set(before["tools"]) == set(after)
    # the stand-in for the old behaviour does hold the null members: 114 options, the same number of schemas
    assert sum(len(_members_of_null(tool.input_schema)) for tool in before["tools"].values()) == 114
    for name, tool in after.items():
        old = before["tools"][name]
        expected = {
            **old.input_schema,
            "properties": {
                option: _stripped_of_null(schema) for option, schema in old.input_schema["properties"].items()
            },
        }
        # a `default` of `null` goes with the member (FastAPI writes none, and the table of the tool has none)
        assert tool.input_schema == expected, name
        assert tool.description == old.description, name
        assert tool.output_schema == old.output_schema, name
    assert before["instructions"] == _server()["instructions"] == mcp.INSTRUCTIONS


# REST


def test_the_rest_document_keeps_the_null_members_of_every_option() -> None:
    """Only the tools' copy of the document is slimmed: `/openapi.json` and the app's types keep what they had."""
    assert _listed()
    held = sum(len(_members_of_null(_query_parameters(name))) for name in _listed())
    assert held >= 114, held
    latitude = _query_parameters("stations")["latitude"]["schema"]
    assert _NULL in latitude["anyOf"]


def test_building_the_tools_does_not_touch_the_rest_document() -> None:
    """Building the server leaves the REST app's own document as it was."""
    before = json.dumps(restapi.app.openapi(), sort_keys=True)

    build_mcp_server(restapi.app)

    assert json.dumps(restapi.app.openapi(), sort_keys=True) == before


# `null` is the same call as a missing option


def _optional_options() -> list[tuple[str, str]]:
    """Name every `(tool, option)` of the real tools that is not required."""
    return [
        (name, option)
        for name, tool in _listed().items()
        for option in tool.input_schema.get("properties", {})
        if option not in tool.input_schema.get("required", [])
    ]


def test_an_option_sent_as_null_is_the_request_it_would_be_if_missing() -> None:
    """Every optional option of every tool, sent as `null`, makes the route the request that a missing one makes.

    The REST app is stood in for by one that answers each route with a csv and records the query it got, so what is held
    is what the tool sends: a client that sends `null` for an option the schema no longer lists as nullable is answered
    as before, and a call is not refused for it either.
    """
    options = _optional_options()
    assert len(options) > 114
    tools = _listed()
    app, seen = _stand_in()

    async def check() -> None:
        async with Client(build_mcp_server(app)) as client:
            for tool, option in options:
                schema = tools[tool].input_schema
                base = {name: _argument_for(schema["properties"][name]) for name in schema.get("required", ())}
                seen.clear()
                missing = await client.call_tool(tool, base, raise_on_error=False)
                asked = list(seen)
                seen.clear()
                null = await client.call_tool(tool, {**base, option: None}, raise_on_error=False)
                assert list(seen) == asked, (tool, option)
                assert asked, (tool, option)
                assert bool(null.is_error) == bool(missing.is_error), (tool, option)

    asyncio.run(check())
