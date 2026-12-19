# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `coverage` over REST, the command line and MCP (GH-4513).

Offline: the coverage of a network is read out of the metadata models, so nothing is stood in for. The text each surface
makes is held to the JSON the REST API answers, through `tests/compact_reader.py` (which shares no code with the
writer), and to the text of the other surfaces; the tool answers it when a call gives no `format`, and cuts it to the
budget by whole datasets.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import coverage, parse
from wetterdienst.io.compact import coverage_text
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.restapi import app

if TYPE_CHECKING:
    import pathlib

SELECTION = {"provider": "dwd", "network": "observation", "resolutions": "daily", "datasets": "climate_summary"}


@pytest.fixture(autouse=True)
def _stable(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    for name in list(os.environ):
        if name.upper().startswith("WD_") and name.upper() != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**(params or SELECTION), **({"format": fmt} if fmt else {})}
    return TestClient(app).get("/api/coverage", params=query)


def _cli(*args: str) -> Any:  # noqa: ANN401
    result = CliRunner().invoke(cli, ["coverage", *args])
    assert result.exit_code == 0, result.output
    return result


def _held_to_json(text: str, **params: Any) -> None:  # noqa: ANN401
    """Read the text and hold every resolution, dataset and parameter of it to the JSON answer of the same request."""
    document = _rest("json", **params).json()["resolutions"]
    read = coverage(parse(text))
    assert read["coverage"] == document
    assert read["rows"] == sum(len(d["parameters"]) for b in document.values() for d in b["datasets"].values())


# --- the REST route ---------------------------------------------------------------------------------------------------


def test_the_rest_route_answers_one_body_in_its_own_media_type() -> None:
    """The text has the media type of the format, its length and the network asked about, and it holds the JSON."""
    response = _rest()

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.text.startswith("# wetterdienst-compact/1 coverage\n# network: dwd/observation\n")
    assert response.content.decode("utf-8") == response.text
    _held_to_json(response.text)


def test_the_text_is_the_json_of_a_whole_network_whatever_its_size() -> None:
    """Not from a tool the answer is not cut: dwd/observation is over the budget of a tool, and is all of it."""
    params = {"provider": "dwd", "network": "observation"}

    response = _rest(**params)

    assert response.status_code == 200
    assert len(response.text) > 40_000 * 0.5
    assert "warning answer-truncated" not in response.text
    _held_to_json(response.text, **params)


def test_the_provider_and_the_network_are_named_as_the_registry_has_them() -> None:
    """A name in capitals or with spaces round it is the network of the registry: the header names that one."""
    response = _rest(provider=" DWD ", network="Observation", resolutions="daily", datasets="climate_summary")

    assert response.status_code == 200, response.text
    assert parse(response.text).get("network") == "dwd/observation"


def test_the_failures_are_those_of_the_json_whatever_the_format() -> None:
    """A network or a dataset that does not exist is the route's 404, a missing network its 400."""
    for params in (
        {"provider": "nope", "network": "observation"},
        {"provider": "dwd", "network": "radar"},
        {**SELECTION, "datasets": "nope"},
        {"provider": "dwd"},
    ):
        compact = _rest("compact", **params)
        as_json = _rest("json", **params)

        assert compact.status_code == as_json.status_code, params
        assert compact.status_code in (400, 404, 422), params


def test_rest_and_the_cli_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None)

    assert response.headers["content-type"].startswith("application/json")
    assert "daily" in response.json()["resolutions"]
    assert (
        "daily"
        in json.loads(_cli("--provider=dwd", "--network=observation", "--resolutions=daily").output)["resolutions"]
    )


def test_a_format_the_route_does_not_render_is_refused() -> None:
    """The format of the route is an enum of the two it renders: a chart or csv is a 422, not an answer."""
    for fmt in ("csv", "png", "geojson", "ndjson"):
        assert _rest(fmt).status_code == 422, fmt


def test_the_text_is_revalidated_like_the_json() -> None:
    """The text has an entity tag and the cache headers of the catalogue: an `If-None-Match` of the tag is a 304."""
    first = _rest()
    etag = first.headers["etag"]
    assert etag != _rest("json").headers["etag"]
    assert first.headers["cache-control"] == _rest("json").headers["cache-control"]

    again = TestClient(app).get(
        "/api/coverage", params={**SELECTION, "format": "compact"}, headers={"If-None-Match": etag}
    )

    assert again.status_code == 304
    assert again.content == b""


# --- the command line and Python -----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text() -> None:
    """The same bytes from the route, the command and `coverage_text` of what `discover()` returns."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    rest = _rest().text
    cli_text = _cli(
        "--provider=dwd",
        "--network=observation",
        "--resolutions=daily",
        "--datasets=climate_summary",
        "--format=compact",
    ).output
    cov = Wetterdienst.resolve("dwd", "observation").discover(resolutions="daily", datasets="climate_summary")

    assert cli_text == rest == coverage_text(cov, network="dwd/observation")


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `coverage` is json or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["coverage", "--help"]).output
    assert "compact" in helped
    refused = CliRunner().invoke(cli, ["coverage", "--provider=dwd", "--network=observation", "--format=csv"])
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_a_mistake_as_it_does_for_json() -> None:
    """A dataset that does not exist is the command line's mistake, whatever the format."""
    for args in (["--datasets=nope"], ["--provider=nope"]):
        full = ["--provider=dwd", "--network=observation", *args]
        result = CliRunner().invoke(cli, ["coverage", *full, "--format=compact"])
        as_json = CliRunner().invoke(cli, ["coverage", *full])

        assert result.exit_code == as_json.exit_code != 0, args


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`coverage` lists `compact` and declares its media type; the JSON stays as it was."""
    operation = app.openapi()["paths"]["/api/v1/coverage"]["get"]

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
            return await client.call_tool("coverage", arguments, raise_on_error=False)

    return asyncio.run(call())


def _size(result: Any) -> int:  # noqa: ANN401
    return len(json.dumps(result.structured_content, separators=(",", ":"), ensure_ascii=False))


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked() -> None:
    """The default of the tool is the text (GH-4513): the content and the structured content; `format=json` is JSON."""
    default = _call(SELECTION)
    text = _call({**SELECTION, "format": "compact"})
    as_json = _call({**SELECTION, "format": "json"})

    assert not default.is_error, default.content
    assert not text.is_error, text.content
    assert default.content[0].text == default.structured_content["result"] == _rest().text
    assert default.structured_content == text.structured_content
    assert not as_json.is_error, as_json.content
    answer = as_json.structured_content["result"]
    assert answer["resolutions"] == _rest("json").json()["resolutions"]
    assert answer["metadata"]["warnings"] == []
    _held_to_json(default.content[0].text)


def test_a_network_over_the_budget_in_json_is_whole_in_the_text_where_that_fits() -> None:
    """noaa/ghcn: 58,000 characters of JSON, which the tool cuts to one dataset; its text of 33,000 is whole."""
    params = {"provider": "noaa", "network": "ghcn"}

    default = _call(params)
    as_json = _call({**params, "format": "json"})

    assert not default.is_error, default.content
    assert _size(default) <= ANSWER_BUDGET
    text = default.structured_content["result"]
    assert "answer-truncated" not in text
    assert coverage(parse(text))["coverage"] == _rest("json", **params).json()["resolutions"]
    # the JSON the tool gives has its descriptions left out, and a note
    cut = as_json.structured_content["result"]
    [warning] = cut["metadata"]["warnings"]
    assert warning["code"] == "answer-truncated"
    assert "answer was cut" in warning["message"]


def test_a_network_over_the_budget_in_the_text_keeps_every_dataset_without_the_descriptions_first() -> None:
    """dwd/observation is 59,000 characters of text: the tool leaves the descriptions out and no dataset."""
    default = _call({"provider": "dwd", "network": "observation"})

    assert not default.is_error, default.content
    assert _size(default) <= ANSWER_BUDGET
    parsed = parse(default.structured_content["result"])
    [(code, note)] = parsed.warnings()
    assert code == "answer-truncated"
    assert note.startswith("The answer was cut to stay within 40,000 characters: the `description` of each parameter")
    assert "datasets=<name>" in note
    read = coverage(parsed)
    whole = _rest("json", provider="dwd", network="observation").json()["resolutions"]
    # every dataset and parameter with its names, units and aggregation, and a null where the description was
    for resolution, body in whole.items():
        for name, dataset in body["datasets"].items():
            kept = read["coverage"][resolution]["datasets"][name]
            assert [p["name"] for p in kept["parameters"]] == [p["name"] for p in dataset["parameters"]]
            assert {p["description"] for p in kept["parameters"]} == {None}
            assert kept["description"] == dataset["description"]
            assert kept["extent"] == dataset["extent"]


def test_a_network_over_the_budget_without_descriptions_is_cut_to_whole_datasets_with_the_note_in_the_header() -> None:
    """dwd/phenology is over the budget without descriptions too: whole datasets, those left out named."""
    params = {"provider": "dwd", "network": "phenology"}

    default = _call(params)

    assert not default.is_error, default.content
    assert _size(default) <= ANSWER_BUDGET
    parsed = parse(default.structured_content["result"])
    [(code, note)] = parsed.warnings()
    assert code == "answer-truncated"
    assert note.startswith("The answer was cut to stay within 40,000 characters: ")
    read = coverage(parsed)
    whole = _rest("json", **params).json()["resolutions"]
    kept = [(r, d) for r, b in read["coverage"].items() for d in b["datasets"]]
    every = [(r, d) for r, b in whole.items() for d in b["datasets"]]
    assert kept == every[: len(kept)]
    assert 0 < len(kept) < len(every)
    # the datasets it kept are whole, and the names of every dataset it left out are in its note
    for resolution, dataset in every[len(kept) :]:
        assert f"{resolution}/{dataset}" in note
    assert read["note"] == note


def test_one_dataset_of_a_big_network_is_whole() -> None:
    """The answer the note asks for (`datasets=<name>`) is the dataset with every description, and no cut."""
    default = _call(
        {"provider": "dwd", "network": "observation", "datasets": "climate_summary", "resolutions": "daily"}
    )

    assert not default.is_error, default.content
    assert parse(default.structured_content["result"]).get("warnings") == "none"
    _held_to_json(default.structured_content["result"])


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the two, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tools = asyncio.run(listed())
    schema = tools["coverage"].input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "compact"]
    assert schema["default"] == "compact"
    assert "chart" not in schema["description"].lower()
    description = " ".join((tools["coverage"].description or "").split())
    assert "Compact text (the JSON has `metadata` and `resolutions`" in description
    assert "`<resolution>/<dataset>/<name>`" in description
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/coverage"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"
