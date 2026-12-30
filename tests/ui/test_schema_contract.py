# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the schemas of the answers promise a generated client (GH-4889, GH-4892, GH-4893).

An answer schema is open (a client ignores a member it does not know), every timestamp member of the document is a
`date-time` and an answer holds exactly that, and a unit is the unit's name with its symbol beside it.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.ui.row_options_stub import STATIONS, TMIN, serve
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui.restapi import app

#: the members of the answers that are a point in time, by name: each of them is a `date-time`
_TIMESTAMP_MEMBERS = frozenset(
    {
        "timestamp",
        "start_timestamp",
        "end_timestamp",
        "first_timestamp",
        "last_timestamp",
        "valid_from",
        "valid_to",
        "retrieved_at",
        "data_updated_at",
        "snapshot",
        "reference_time",
        "time",
        "run",
        "start",
        "end",
    }
)


def _walk(node: Any):  # noqa: ANN202, ANN401
    """Give every dict below a node, itself included."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def test_no_schema_of_the_document_is_closed() -> None:
    """A member that a later release adds must not make a generated client refuse the answer (GH-4889)."""
    closed = [
        name
        for name, schema in app.openapi()["components"]["schemas"].items()
        if any(node.get("additionalProperties") is False for node in _walk(schema))
    ]

    assert closed == []


def test_no_schema_of_a_tool_is_closed() -> None:
    """The schemas of the tools' answers are the document's, so they are as open (GH-4889)."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def schemas() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: (tool.input_schema, tool.output_schema) for tool in await client.list_tools()}

    found = asyncio.run(schemas())

    assert found
    closed = [
        name
        for name, schemas_of_tool in found.items()
        for schema in schemas_of_tool
        if any(node.get("additionalProperties") is False for node in _walk(schema))
    ]
    assert closed == []


def test_every_member_named_for_a_time_is_a_date_time() -> None:
    """A timestamp in the document that has no format reads as text in a generated client (GH-4892)."""
    without = []
    for name, schema in app.openapi()["components"]["schemas"].items():
        for node in _walk(schema):
            for member, described in (node.get("properties") or {}).items():
                if (member in _TIMESTAMP_MEMBERS or member.endswith(("_at", "_timestamp"))) and (
                    '"format": "date-time"' not in json.dumps(described)
                ):
                    without.append(f"{name}.{member}")

    # the `timestamp` argument of a request, to ask with: a date or a `start/end` window, not one time (GH-4780)
    assert without == ["NextRequest.timestamp"]


# ----------------------------------------------------------------------------------------------------------------
# what an answer holds is what the schema declares
# ----------------------------------------------------------------------------------------------------------------


def _resolve(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = document["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    return schema


def _date_times(document: dict[str, Any], schema: dict[str, Any], value: Any, path: str = "$") -> list[tuple[str, str]]:  # noqa: ANN401
    """Give the (path, text) of every string in `value` whose schema says `date-time`."""
    schema = _resolve(document, schema)
    found: list[tuple[str, str]] = []
    for branch in schema.get("anyOf") or schema.get("oneOf") or []:
        found += _date_times(document, branch, value, path)
    if isinstance(value, str) and schema.get("format") == "date-time":
        found.append((path, value))
    elif isinstance(value, dict):
        for member, described in (schema.get("properties") or {}).items():
            if member in value:
                found += _date_times(document, described, value[member], f"{path}.{member}")
    elif isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += _date_times(document, schema["items"], item, f"{path}[{index}]")
    return found


def _answer_schema(document: dict[str, Any], route: str) -> dict[str, Any]:
    return document["paths"][route]["get"]["responses"]["200"]["content"]["application/json"]["schema"]


@pytest.mark.parametrize(
    ("route", "params"),
    [
        ("/api/v1/values", {"with_metadata": "true"}),
        ("/api/v1/stations", {}),
        ("/api/v1/statistics", {"aggregate": "min,max,earliest,latest", "by": "year"}),
        ("/api/v1/values", {"sort": "value", "first": 2}),
    ],
)
def test_the_timestamps_an_answer_holds_are_the_date_times_its_schema_declares(
    monkeypatch: pytest.MonkeyPatch, route: str, params: dict[str, str]
) -> None:
    """Every string the schema declares a `date-time` is an ISO 8601 stamp with its offset, in the answer itself."""
    serve(monkeypatch)
    query = {
        "provider": "dwd",
        "network": "observation",
        "parameters": TMIN,
        "timestamp": "2018-01-01/2018-02-28",
        "stations": ",".join(STATIONS),
        **params,
    }
    if route.endswith("statistics"):
        query["timestamp"] = "2018/2020"

    response = TestClient(app).get(route, params=query)

    assert response.status_code == 200, response.text
    document = app.openapi()
    found = _date_times(document, _answer_schema(document, route), response.json())
    assert found
    assert any(path.endswith(".timestamp") or "_at" in path or "retrieved_at" in path for path, _ in found)
    for path, text in found:
        parsed = dt.datetime.fromisoformat(text)
        assert parsed.tzinfo is not None, f"{path}: {text} has no offset"
