# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `kostra` over REST, the command line, Python and MCP (GH-4622).

The tables are the real rows of DWD (`tests/provider/dwd/kostra/stubs.py`) served in place of the download, so the
route, the tool and the command go through the real request, the real reader and the real writer. The text each
surface makes is held to the JSON the REST API answers for the same request, through `tests/compact_reader.py` (which
shares no code with the writer): the version, the cell with its corners, the terms, the counts, the warnings and every
row come out of the text field by field. Over MCP the tool answers it when a call gives no `format`; the answer is
never cut, since the largest one fits the budget as it is.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import kostra, parse, warning_parts
from tests.provider.dwd.kostra.stubs import BERLIN, HAMBURG, MUNICH, NORTH_SEA, serve
from tests.ui.test_kostra import _tool_call
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.provider.dwd.kostra import DwdKostraRequest
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests, structured_size
from wetterdienst.ui.restapi import app

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_NOW = "2026-12-05T12:38:47.396941+00:00"


@pytest.fixture(autouse=True)
def _every_answer_at_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every answer of this module retrieved at one time, so that two texts of one request are equal."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)
    serve(monkeypatch)


def _point(point: tuple[float, float] = BERLIN, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"latitude": point[0], "longitude": point[1], **more}


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/kostra", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get("/api/v1/kostra", params=params)


def _held_to_json(text: str, document: dict[str, Any]) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer of the same request: the block, the cell and the rows."""
    read = kostra(parse(text))
    metadata = document["metadata"]
    provider = metadata["provider"]
    assert read["request"] == {"version": document["version"], "edition": document["edition"]}
    assert (metadata["request"]["version"], metadata["request"]["edition"]) == (
        document["version"],
        document["edition"],
    )
    assert read["cell"] == document["cell"]
    assert read["license"] == f"{provider['license']['spdx_id']} {provider['license']['url']}"
    assert read["attribution"] == provider["attribution"]
    assert read["copyright"] == provider["copyright"]
    assert read["source"] == provider["url"]
    assert read["provider"] == f"{provider['name_english']} (dwd/kostra)"
    assert read["counts"] == metadata["counts"]
    assert read["processing"] == metadata["processing_note"]
    assert read["retrieved"] == "2026-12-05T12:38Z (source updated 2022-12-12T17:12Z)"
    assert read["producer"] == {key: metadata["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (metadata["api_version"], metadata["schema_version"])
    assert [(code, warning_parts(text)[0]) for code, text in read["warnings"]] == [
        (w["code"], w["message"]) for w in metadata["warnings"]
    ]
    assert read["values"] == document["values"]
    assert read["rows"] == len(document["values"]) == metadata["counts"]["rows"]
    return read


CALLS = [
    pytest.param(_point(duration=60, return_period=100), id="one-value"),
    pytest.param(_point(duration=60), id="one-duration"),
    pytest.param(_point(return_period=100), id="one-return-period"),
    pytest.param(_point(), id="whole-table"),
    pytest.param(_point(HAMBURG, duration=60, return_period=100), id="hamburg"),
    pytest.param(_point(MUNICH, version="2010R"), id="2010r-whole-table"),
    pytest.param(_point(duration=60, return_period=100, version="2010R"), id="2010r-one-value"),
]


# --- the REST route ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("params", CALLS)
def test_the_text_is_the_json_of_the_same_request_field_by_field(params: dict[str, Any]) -> None:
    """The cell, the version, the licence, every row and warning of the JSON are in the text, as they are there."""
    response = _rest(**params)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert response.text.startswith("# wetterdienst-compact/1 kostra\n")
    _held_to_json(response.text, _rest("json", **params).json())


def test_what_a_model_copies_is_in_the_text_with_its_unit() -> None:
    """The depth and the intensity of the benchmark's question, in the row of 60 minutes and 100 years, with units."""
    text = _rest(**_point(HAMBURG, duration=60, return_period=100)).text

    parsed = parse(text)
    table = parsed.table("values")
    assert table.columns == [
        "duration_minutes",
        "return_period_years",
        "depth_mm",
        "intensity_l_s_ha",
        "uncertainty_percent",
    ]
    assert table.rows == [["60", "100", "35.7", "99.2", "22"]]
    assert parsed.get("cell", "").startswith("index_rc=083144 row=83 column=144 ")
    assert "CC-BY-4.0" in (parsed.get("license") or "")
    assert parsed.get("attribution") == "Source: Deutscher Wetterdienst"
    assert parsed.get("time") is None
    assert (parsed.get("api_version"), parsed.get("schema_version")) == ("1", "1")


def test_a_row_of_the_whole_table_is_found_by_its_duration_and_return_period() -> None:
    """In the 198 rows each pair is once, in the order of the JSON, with the value of DWD's table."""
    document = _rest("json", **_point()).json()

    read = kostra(parse(_rest(**_point()).text))

    pairs = [(row["duration_minutes"], row["return_period_years"]) for row in read["values"]]
    assert len(pairs) == len(set(pairs)) == 198
    assert pairs == [(row["duration_minutes"], row["return_period_years"]) for row in document["values"]]
    by_pair = dict(zip(pairs, read["values"], strict=True))
    assert by_pair[(60, 100)]["depth_mm"] == 48.9
    assert by_pair[(60, 100)]["intensity_l_s_ha"] == 135.8


def test_2010r_has_no_uncertainty_column_and_says_its_version() -> None:
    """The depth alone: its intensity is derived and its uncertainty null in every row, so the column is left out."""
    text = _rest(**_point(duration=60, version="2010R")).text

    parsed = parse(text)
    assert parsed.table("values").columns == ["duration_minutes", "return_period_years", "depth_mm", "intensity_l_s_ha"]
    assert parsed.get("request") == "version=2010R edition=KOSTRA-DWD-2010R"
    assert "KOSTRA-DWD-2010R" in (parsed.get("copyright") or "")
    assert "DERIVED" in (parsed.get("processing") or "")
    assert all(row["uncertainty_percent"] is None for row in kostra(parsed)["values"])


def test_rest_and_the_cli_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None, **_point(duration=60))
    via_cli = CliRunner().invoke(cli, ["kostra", "--latitude=52.52", "--longitude=13.40", "--duration=60"])

    assert response.headers["content-type"].startswith("application/json")
    assert list(response.json()) == ["metadata", "version", "edition", "cell", "values"]
    assert via_cli.exit_code == 0, via_cli.output
    assert list(json.loads(via_cli.stdout)) == ["metadata", "version", "edition", "cell", "values"]


def test_a_refused_request_is_the_same_error_in_every_format() -> None:
    """A point in the sea is a 400 and a duration DWD has no table for a 422, whatever the format."""
    for fmt in ("json", "csv", "compact"):
        assert _rest(fmt, **_point(NORTH_SEA, duration=60)).status_code == 400, fmt
        assert _rest(fmt, **_point(duration=61)).status_code == 422, fmt


def test_the_response_headers_carry_the_block_as_for_the_other_formats() -> None:
    """A proxy that reads no body knows the licence and the warnings of the text too."""
    compact = _rest(**_point(duration=60))
    as_json = _rest("json", **_point(duration=60))

    for header in ("x-wetterdienst-license", "x-wetterdienst-attribution", "x-wetterdienst-rows"):
        assert compact.headers[header] == as_json.headers[header]


# --- the command line and Python --------------------------------------------------------------------------------------


def _invoke(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["kostra", *args])


def test_rest_cli_and_python_write_the_same_bytes() -> None:
    """The same bytes from the route, the command, `to_compact()` and `to_format("compact")` of the result."""
    rest = _rest(**_point(duration=60)).text
    via_cli = _invoke("--latitude=52.52", "--longitude=13.40", "--duration=60", "--format=compact")
    result = DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60).query()

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == result.to_compact() == result.to_format("COMPACT")
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `kostra` is json, csv or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["kostra", "--help"]).output
    assert "compact" in helped
    refused = _invoke("--latitude=52.52", "--longitude=13.40", "--format=ndjson")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_a_point_outside_the_area_as_it_does_for_json() -> None:
    """A usage error with the reason, and nothing on stdout, whatever the format."""
    for fmt in ("json", "compact"):
        result = _invoke(
            f"--latitude={NORTH_SEA[0]}", f"--longitude={NORTH_SEA[1]}", "--duration=60", f"--format={fmt}"
        )

        assert result.exit_code == 2, fmt
        assert "no KOSTRA-DWD-2020 values" in result.output
        assert result.stdout == ""


def test_the_python_result_still_refuses_the_formats_it_does_not_render() -> None:
    """`to_format` renders json, csv and compact, and tells an unknown one the formats there are."""
    from wetterdienst.exceptions import UnknownFormatError  # noqa: PLC0415

    result = DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60).query()

    with pytest.raises(UnknownFormatError) as refused:
        result.to_format("geojson")
    assert refused.value.supported == ("json", "csv", "compact")
    assert json.loads(result.to_format("json"))["values"] == json.loads(result.to_json())["values"]


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`kostra` lists `compact` and declares its media type; the JSON stays the default."""
    operation = app.openapi()["paths"]["/api/v1/kostra"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "csv", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked() -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    arguments = {**_point(), "duration": 60}

    default = _tool_call(arguments)
    text = _tool_call({**arguments, "format": "compact"})
    as_json = _tool_call({**arguments, "format": "json"})

    assert not default.is_error, default.content
    # the structured content is exactly {"result": <text>}, which is the text of the content block, and the route's
    assert default.structured_content == {"result": default.content[0].text}
    assert default.content[0].text == _rest(**_point(duration=60)).text
    assert default.structured_content == text.structured_content
    assert not as_json.is_error, as_json.content
    assert list(as_json.structured_content) == ["result"]
    assert as_json.structured_content["result"] == _rest("json", **_point(duration=60)).json()
    _held_to_json(default.content[0].text, as_json.structured_content["result"])


def test_the_tool_still_answers_a_csv_with_its_sentence() -> None:
    """The other format of the tool is as it was."""
    result = _tool_call({**_point(), "duration": 60, "format": "csv"})

    assert not result.is_error, result.content
    assert "duration_minutes,return_period_years,depth_mm" in result.structured_content["result"]


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the three, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["kostra"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "csv", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    description = " ".join((tool.description or "").split())
    assert "Answers compact text by default (format=json for the JSON)" in description
    assert "a table `values`, a row per duration and return period" in description
    assert len(tool.description) < 4096
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/kostra"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json() -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    assert _tool_rest(**_point(duration=60)).headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(**_point(duration=60), format="json").headers["content-type"].startswith("application/json")
    assert _rest(None, **_point(duration=60)).headers["content-type"].startswith("application/json")


def test_the_tool_refuses_a_point_in_the_sea_with_the_reason_whatever_its_format() -> None:
    """The refusal is the tool's error, with the reason, for the default and for `format=json`."""
    for arguments in ({}, {"format": "json"}):
        result = _tool_call({**_point(NORTH_SEA), "duration": 60, **arguments})

        assert result.is_error
        assert "KOSTRA-DWD-2020" in json.dumps([block.model_dump() for block in result.content])


# --- the budget -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [_point(), _point(MUNICH, version="2010R"), _point(return_period=100)],
    ids=["2020-whole-table", "2010r-whole-table", "all-durations"],
)
def test_the_largest_answers_fit_the_budget_without_a_cut(params: dict[str, Any]) -> None:
    """The tool has no cut (GH-4022): its whole table is 198 rows, which fit in either format as they are."""
    compact_response = _tool_rest(**params)
    json_response = _tool_rest(**params, format="json")

    assert structured_size(COMPACT_MEDIA_TYPE, compact_response.text, {}) <= ANSWER_BUDGET
    assert len(json.dumps({"result": json_response.json()}, separators=(",", ":"), ensure_ascii=False)) <= ANSWER_BUDGET
    assert "answer-truncated" not in compact_response.text
    assert len(compact_response.text) < len(json_response.text)
