# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `providers` over REST, the command line, Python and MCP (GH-4513).

Offline: the answer is read out of the metadata models, so nothing is stood in for but the time. The text each surface
makes is held to the JSON the REST API answers, through `tests/compact_reader.py` (which shares no code with the
writer), and to the text of the other surfaces; the tool answers it when a call gives no `format`.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import parse, providers
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.providers import get_providers
from wetterdienst.ui.restapi import app
from wetterdienst.util.response_warnings import begin_response

if TYPE_CHECKING:
    import pathlib

_NOW = "2026-12-02T21:01:11.548191+00:00"


@pytest.fixture(autouse=True)
def _stable(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings, and fix the time."""
    for name in list(os.environ):
        if name.upper().startswith("WD_") and name.upper() != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)
    # the warnings of a response are recorded for the process: those of the test before are not this answer's
    begin_response()


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(app).get("/api/providers", params=query)


def _cli(*args: str) -> Any:  # noqa: ANN401
    result = CliRunner().invoke(cli, ["providers", *args])
    assert result.exit_code == 0, result.output
    return result


def _held_to_json(text: str, **params: Any) -> None:  # noqa: ANN401
    """Read the text and hold every provider and network of it to the JSON answer of the same request."""
    document = _rest("json", **params).json()
    read = providers(parse(text))
    assert read["providers"] == document["providers"]
    assert read["metadata"]["counts"] == document["metadata"]["counts"]
    assert parse(text).end == f"rows={sum(len(p['networks']) for p in document['providers'])}"


# --- the REST route ---------------------------------------------------------------------------------------------------


def test_the_rest_route_answers_one_body_in_its_own_media_type_with_the_headers_of_the_block() -> None:
    """The text has the media type of the format, its length and the catalogue's headers, and it holds the JSON."""
    response = _rest()

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["x-wetterdienst-api-version"] == "1"
    assert response.headers["x-wetterdienst-retrieved-at"] == _NOW
    assert response.text.startswith("# wetterdienst-compact/1 providers\n")
    assert "# retrieved: 2026-12-02T21:01Z\n" in response.text
    assert response.content.decode("utf-8") == response.text
    _held_to_json(response.text)


def test_one_provider_is_the_json_of_that_provider() -> None:
    """The filter works as it does for JSON: the one provider, its licence, its networks."""
    response = _rest(provider="dwd")

    assert response.status_code == 200
    text = response.text
    assert "counts: providers=1 networks=13" in text
    _held_to_json(text, provider="dwd")
    assert parse(text).table("providers").rows[0][0] == "dwd"


def test_an_unknown_provider_is_the_404_of_the_json() -> None:
    """The failure is the route's, whatever the format, a problem that names the listing."""
    compact = _rest(provider="nope")
    as_json = _rest("json", provider="nope")

    assert compact.status_code == as_json.status_code == 404
    assert compact.json()["detail"] == as_json.json()["detail"]


def test_the_text_is_revalidated_like_the_json_and_its_time_is_not_part_of_its_tag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An `If-None-Match` of the tag is a 304; the minute it was made in is not part of the tag."""
    first = _rest()
    etag = first.headers["etag"]
    assert etag != _rest("json").headers["etag"]
    assert first.headers["cache-control"] == _rest("json").headers["cache-control"]

    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: "2026-12-02T23:45:59.000001+00:00")
    again = TestClient(app).get("/api/providers", params={"format": "compact"}, headers={"If-None-Match": etag})

    assert again.status_code == 304
    assert again.content == b""


def test_rest_and_the_cli_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None)

    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["providers"]
    assert json.loads(_cli().output)["providers"]


def test_a_format_the_route_does_not_render_is_refused() -> None:
    """The format of the route is an enum of the two it renders: a chart or csv is a 422, not an answer."""
    for fmt in ("csv", "png", "geojson", "ndjson"):
        assert _rest(fmt).status_code == 422, fmt


# --- the command line and Python -----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text() -> None:
    """The same bytes from the route, the command and `ProvidersAnswer.to_compact`, for one provider and for all."""
    for provider in ("dwd", None):
        params = {"provider": provider} if provider else {}
        args = [f"--provider={provider}"] if provider else []
        rest = _rest(**params).text
        cli_text = _cli(*args, "--format=compact").output
        python_text = get_providers(provider).to_compact()

        assert cli_text == rest == python_text, provider


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `providers` is json or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["providers", "--help"]).output
    assert "compact" in helped
    refused = CliRunner().invoke(cli, ["providers", "--format=csv"])
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_an_unknown_provider_as_it_does_for_json() -> None:
    """The mistake is the command line's, whatever the format."""
    result = CliRunner().invoke(cli, ["providers", "--provider=nope", "--format=compact"])

    assert result.exit_code != 0
    assert "List them with: wetterdienst providers" in result.output


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`providers` lists `compact` and declares its media type; the JSON stays as it was."""
    operation = app.openapi()["paths"]["/api/v1/providers"]["get"]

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
            return await client.call_tool("providers", arguments, raise_on_error=False)

    return asyncio.run(call())


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked_with_the_body_twice_and_no_sentence() -> None:
    """The default of the tool is the text (GH-4513): the content and the structured content; `format=json` is JSON."""
    default = _call({})
    text = _call({"format": "compact"})
    as_json = _call({"format": "json"})

    assert not default.is_error, default.content
    assert not text.is_error, text.content
    assert default.content[0].text == default.structured_content["result"] == _rest().text
    assert default.structured_content == text.structured_content
    assert "The answer is" not in default.structured_content["result"]
    assert not as_json.is_error, as_json.content
    assert as_json.structured_content["result"]["providers"]
    assert (
        json.loads(as_json.content[0].text)["result"]["providers"] == as_json.structured_content["result"]["providers"]
    )
    _held_to_json(default.content[0].text)


def test_a_tool_answers_one_provider_in_the_text_too() -> None:
    """The filter and the default compose: `provider=dwd` without a `format` is the text of that provider."""
    answer = _call({"provider": "dwd"})

    assert not answer.is_error, answer.content
    assert answer.content[0].text == _rest(provider="dwd").text
    assert _call({"provider": "nope"}).is_error


def test_the_tool_answer_is_whole_inside_the_budget_of_a_tool() -> None:
    """No cut applies to `providers`: the structured content a client receives is a third of the 40,000 characters."""
    answer = _call({})

    size = len(json.dumps(answer.structured_content, separators=(",", ":"), ensure_ascii=False))
    assert size < ANSWER_BUDGET * 0.4
    assert "answer-truncated" not in answer.content[0].text


def test_the_providers_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the two, with the default and a short description; `stations` still defaults to json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tools = asyncio.run(listed())
    schema = tools["providers"].input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    assert "format=json for the JSON" in tools["providers"].description
    assert tools["stations"].input_schema["properties"]["format"]["default"] == "compact"
