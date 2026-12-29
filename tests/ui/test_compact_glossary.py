# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `glossary` over REST, the command line, Python and MCP (GH-4622).

Offline: the vocabulary is the table of canonical parameters, so nothing is stood in for. The text each surface makes is
held to the JSON the REST API answers, through `tests/compact_reader.py` (which shares no code with the writer), and to
the text of the other surfaces; the tool answers it when a call gives no `format`, as `{"result": <text>}`, and the
JSON when it is asked for it.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import glossary, parse, warning_parts
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.metadata.aliases import PARAMETER_ALIASES, ParameterAlias
from wetterdienst.ui.cli import cli
from wetterdienst.ui.core import compact_glossary, get_glossary, get_glossary_compact
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.ui.restapi import app

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: a text that three names hold and none is the whole of, so no entry lists its networks
ONE = {"parameter": "temperature_air_mean_2", "limit": 3}


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**(params or ONE), **({"format": fmt} if fmt else {})}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/glossary", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get("/api/v1/glossary", params=params)


def _cli(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["glossary", *args])


def _without_time(answer: dict[str, Any]) -> dict[str, Any]:
    """Give the answer as it is but for the time it was made, which differs between two asks."""
    return {**answer, "metadata": {**answer["metadata"], "retrieved_at": None}}


def _held_to_json(text: str, **params: Any) -> None:  # noqa: ANN401
    """Read the text and hold every entry of it to the JSON answer of the same request."""
    document = _rest("json", **(params or ONE)).json()["parameters"]
    read = glossary(parse(text))
    assert read["entries"] == document
    assert read["rows"] == len(document)


# --- the REST route ---------------------------------------------------------------------------------------------------


def test_the_rest_route_answers_one_body_in_its_own_media_type() -> None:
    """The text has the media type of the format and its length, and it holds the JSON entry by entry."""
    response = _rest()

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.text.startswith("# wetterdienst-compact/1 glossary\n# warnings: none\n")
    assert response.content.decode("utf-8") == response.text
    _held_to_json(response.text)


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"parameter": "radiation"},
        {"parameter": " Temperature_Air_Mean ", "limit": 7},
        {"unit_type": "speed"},
        {"unit_type": "temperature", "parameter": "min", "limit": 4},
        {"parameter": "no-such-parameter"},
    ],
)
def test_the_text_is_the_json_of_the_same_request_field_by_field(params: dict[str, Any]) -> None:
    """The whole vocabulary, a filter by name and quantity, a limit and an empty answer: all read back."""
    response = _rest(**params) if params else _rest(limit=700)

    assert response.status_code == 200, response.text
    _held_to_json(response.text, **(params or {"limit": 700}))


def test_rest_and_the_cli_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None)

    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["parameters"][0]["name"] == "temperature_air_mean_2m"
    assert _without_time(json.loads(_cli("--parameter=temperature_air_mean_2", "--limit=3").stdout)) == _without_time(
        response.json()
    )


def test_a_format_the_route_does_not_render_is_refused() -> None:
    """The format of the route is an enum of the two it renders: a chart or csv is a 422, not an answer."""
    for fmt in ("csv", "png", "geojson", "ndjson", "COMPACT"):
        assert _rest(fmt).status_code == 422, fmt


def test_the_failures_are_those_of_the_json_whatever_the_format() -> None:
    """An unknown `unit_type` or a `limit` of zero is the route's 422 in both formats."""
    for params in ({"unit_type": "nope"}, {"limit": 0}, {"limit": -1}):
        assert _rest("compact", **params).status_code == _rest("json", **params).status_code == 422, params


def test_the_text_is_revalidated_like_the_json() -> None:
    """The text has an entity tag and the cache headers of the catalogue: an `If-None-Match` of the tag is a 304."""
    first = _rest()
    etag = first.headers["etag"]
    assert etag != _rest("json").headers["etag"]
    assert first.headers["cache-control"] == _rest("json").headers["cache-control"]
    assert first.headers["last-modified"] == _rest("json").headers["last-modified"]

    again = TestClient(app).get(
        "/api/v1/glossary", params={**ONE, "format": "compact"}, headers={"If-None-Match": etag}
    )

    assert again.status_code == 304
    assert again.content == b""


def test_a_name_that_was_renamed_is_a_warning_line_of_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """An old name finds the entries of the new one; the JSON says so in a header, the text in its own header."""
    old = "temperature_air_200"
    alias = ParameterAlias(new="temperature_air_mean_2m", since="1.3.0", date=dt.date(2027, 3, 1), until="2.0.0")
    monkeypatch.setitem(PARAMETER_ALIASES, old, alias)

    with pytest.warns(DeprecationWarning, match="was renamed to"):
        response = _rest(parameter=old, limit=1)

    assert response.status_code == 200, response.text
    parsed = parse(response.text)
    [(code, text)] = parsed.warnings()
    assert code == "deprecated-parameter"
    assert warning_parts(text)[0].startswith(f"'{old}' was renamed to 'temperature_air_mean_2m' in 1.3.0")
    assert parsed.get("warnings") is None
    assert [e["name"] for e in glossary(parsed)["entries"]] == ["temperature_air_mean_2m"]
    # the answer after it has no warning: what was recorded belongs to the request that recorded it
    assert parse(_rest().text).get("warnings") == "none"


OLD_NAME = "temperature_air_200"


@pytest.fixture
def _renamed(monkeypatch: pytest.MonkeyPatch) -> str:
    """Give `temperature_air_mean_2m` an old name, which the glossary finds by its new one and tells."""
    alias = ParameterAlias(new="temperature_air_mean_2m", since="1.3.0", date=dt.date(2027, 3, 1), until="2.0.0")
    monkeypatch.setitem(PARAMETER_ALIASES, OLD_NAME, alias)
    return OLD_NAME


def _tells_the_rename(text: str) -> None:
    parsed = parse(text)
    [(code, message)] = parsed.warnings()
    assert code == "deprecated-parameter"
    assert warning_parts(message)[0].startswith(f"'{OLD_NAME}' was renamed to 'temperature_air_mean_2m' in 1.3.0")
    assert parsed.get("warnings") is None
    assert [e["name"] for e in glossary(parsed)["entries"]] == ["temperature_air_mean_2m"]


@pytest.mark.usefixtures("_renamed")
@pytest.mark.filterwarnings("ignore:.*was renamed to:DeprecationWarning")
def test_the_rename_is_a_warning_of_the_block_of_the_json_on_every_surface() -> None:
    """The JSON has a place for it now (GH-4890): `metadata.warnings`, which the bare list had none of."""
    route = _rest("json", parameter=OLD_NAME, limit=1).json()
    tool = _call({"parameter": OLD_NAME, "limit": 1, "format": "json"}).structured_content["result"]
    via_cli = json.loads(_cli(f"--parameter={OLD_NAME}", "--limit=1").stdout)

    for answer in (route, tool, via_cli):
        [warning] = answer["metadata"]["warnings"]
        assert warning["code"] == "deprecated-parameter"
        assert warning["message"].startswith(f"'{OLD_NAME}' was renamed to 'temperature_air_mean_2m' in 1.3.0")
        assert [entry["name"] for entry in answer["parameters"]] == ["temperature_air_mean_2m"]
        assert answer["metadata"]["request"]["parameter"] == OLD_NAME
    # the answer after it has none: what was recorded belongs to the request that recorded it
    assert _rest("json").json()["metadata"]["warnings"] == []
    assert route["metadata"]["warnings"] == tool["metadata"]["warnings"] == via_cli["metadata"]["warnings"]


@pytest.mark.usefixtures("_renamed")
@pytest.mark.filterwarnings("ignore:.*was renamed to:DeprecationWarning")
def test_the_rename_is_told_by_the_tool_the_command_and_python_as_by_the_route() -> None:
    """The warning of a renamed name is a header line on every surface, and the text is the route's, byte for byte."""
    route = _rest(parameter=OLD_NAME, limit=1).text
    tool = _call({"parameter": OLD_NAME, "limit": 1})
    via_cli = _cli(f"--parameter={OLD_NAME}", "--limit=1", "--format=compact")
    python = get_glossary_compact(parameter=OLD_NAME, limit=1)

    assert not tool.is_error, tool.content
    assert via_cli.exit_code == 0, via_cli.output
    for text in (route, tool.structured_content["result"], tool.content[0].text, via_cli.stdout, python):
        _tells_the_rename(text)
    assert tool.structured_content["result"] == route == via_cli.stdout == python


@pytest.mark.usefixtures("_renamed")
@pytest.mark.filterwarnings("ignore:.*was renamed to:DeprecationWarning")
def test_the_python_call_keeps_what_it_did_and_nothing_of_another_response() -> None:
    """`get_glossary_compact` begins its own response: no warning of an earlier call, and none left for the next."""
    told = get_glossary_compact(parameter=OLD_NAME, limit=1)
    after = get_glossary_compact(parameter="temperature_air_mean_2m", limit=1)

    _tells_the_rename(told)
    assert parse(after).get("warnings") == "none"
    # the writer takes the warnings it is given and reads no record of its own
    entries = list(get_glossary(parameter="temperature_air_mean_2m", limit=1))
    assert parse(compact_glossary(entries)).get("warnings") == "none"
    given = [{"code": "x", "message": "y"}]
    assert parse(compact_glossary(entries, given)).warnings() == [("x", "y")]


# --- the command line and Python -----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text() -> None:
    """The same bytes from the route, the command and `get_glossary_compact`, the Python call."""
    rest = _rest().text
    via_cli = _cli("--parameter=temperature_air_mean_2", "--limit=3", "--format=compact")
    python = get_glossary_compact(parameter="temperature_air_mean_2", limit=3)

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == python
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")


def test_rest_and_the_cli_write_the_same_text_for_the_whole_vocabulary_and_for_an_empty_answer() -> None:
    """The bytes are the route's for a list of 656, one of a quantity and an answer of no entry."""
    for params, args in (
        ({"limit": 700}, ["--limit=700"]),
        ({"unit_type": "pressure"}, ["--unit-type=pressure"]),
        ({"parameter": "no-such-parameter"}, ["--parameter=no-such-parameter"]),
    ):
        via_cli = _cli(*args, "--format=compact")

        assert via_cli.exit_code == 0, via_cli.output
        assert via_cli.stdout == _rest(**params).text, args


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `glossary` is json or compact; nothing else is offered, so nothing else is accepted."""
    helped = _cli("--help").output
    assert "compact" in helped
    refused = _cli("--format=csv")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_a_mistake_as_it_does_for_json() -> None:
    """An unknown quantity is the command line's mistake, whatever the format."""
    assert _cli("--unit-type=nope", "--format=compact").exit_code == _cli("--unit-type=nope").exit_code == 2


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`glossary` lists `compact` and declares its media type; the JSON stays the default."""
    operation = app.openapi()["paths"]["/api/v1/glossary"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


def _call(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("glossary", arguments, raise_on_error=False)

    return asyncio.run(call())


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked() -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    default = _call(ONE)
    text = _call({**ONE, "format": "compact"})
    as_json = _call({**ONE, "format": "json"})

    assert not default.is_error, default.content
    assert not text.is_error, text.content
    assert default.content[0].text == _rest().text
    # the structured content is `{"result": <the text>}` and nothing besides, as the client counts it
    assert default.structured_content == {"result": _rest().text}
    assert default.structured_content == text.structured_content
    assert not as_json.is_error, as_json.content
    assert _without_time(as_json.structured_content["result"]) == _without_time(_rest("json").json())
    _held_to_json(default.structured_content["result"])


def test_a_tool_that_asks_for_json_gets_the_envelope_of_the_rest_route() -> None:
    """The JSON of the tool is the answer of the route, `metadata` and `parameters`, key by key (GH-4890)."""
    result = _call({**ONE, "format": "json"})

    answer = result.structured_content["result"]
    assert list(answer) == ["metadata", "parameters"]
    entries = answer["parameters"]
    assert [list(entry) for entry in entries] == [
        ["name", "unit_type", "unit", "unit_symbol", "description", "aggregation"]
    ] * 3
    assert entries == list(get_glossary(**ONE))
    assert answer["metadata"]["request"] == {"parameter": "temperature_air_mean_2", "unit_type": None, "limit": 3}
    assert answer["metadata"]["counts"] == {"parameters": 3}
    # the structured content is wrapped by the tool as `{"result": ...}` in its content too
    assert json.loads(result.content[0].text) == {"result": answer}


def test_the_tool_refuses_a_format_it_does_not_offer() -> None:
    """The formats of the tool are the two of the route: a `csv` or a chart is refused with what it answers."""
    for fmt in ("csv", "png"):
        result = _call({**ONE, "format": fmt})

        assert result.is_error
        assert f"format={fmt} is not offered by the tool glossary, which answers json or compact." in (
            result.content[0].text
        )


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the two, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["glossary"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "compact"]
    assert schema["default"] == "compact"
    assert "chart" not in schema["description"].lower()
    description = " ".join((tool.description or "").split())
    assert "Compact text: tables `parameters`, `networks`." in description
    assert len(tool.description) < 4096
    assert {"string"} <= {member.get("type") for member in tool.output_schema["properties"]["result"]["anyOf"]}
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/glossary"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json() -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    assert _tool_rest(**ONE).headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(**ONE, format="json").headers["content-type"].startswith("application/json")
    assert _rest(None).headers["content-type"].startswith("application/json")


def test_the_text_of_the_tool_is_the_text_of_the_route_for_every_unit_type_of_a_filter() -> None:
    """The tool's text of a quantity is the route's, and keeps the quantity and the unit in every row."""
    for unit_type in ("temperature", "speed", "pressure"):
        result = _call({"unit_type": unit_type})

        assert not result.is_error, result.content
        text = result.structured_content["result"]
        assert text == _rest(unit_type=unit_type).text
        read = glossary(parse(text))
        assert {e["unit_type"] for e in read["entries"]} == {unit_type}
        assert all(e["unit"] and e["unit_symbol"] for e in read["entries"])
