# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `storm_cells` over REST, the command line, Python and MCP (GH-4622).

The scans are the real ones of DWD and the hand-made ones of `tests/provider/dwd/storm_cells/stubs.py`, served in place
of the download, so the route, the tool and the command go through the real request, the real parser and the real
writer. The text each surface makes is held to the JSON the REST API answers for the same request, through
`tests/compact_reader.py` (which shares no code with the writer): the scan, the block, every cell with its nulls and its
track and the warnings come out of the text field by field. Over MCP the tool answers it when a call gives no `format`;
`format=json` is the JSON as it was. The answer is not cut to the budget, as the JSON is not.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import CELL_KEYS, parse, storm_cells, warning_parts
from tests.provider.dwd.storm_cells.stubs import (
    BERLIN,
    EMPTY_SCAN,
    SPLIT_CELLS_SCAN,
    TWO_CELLS_SCAN,
    parts_scan,
    real_cells_scan,
    serve,
    three_cells_scan,
)
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = ZoneInfo("UTC")
THREE = {"KONRAD3D_20260701T120000.xml": three_cells_scan()}
_NOW = "2026-12-05T09:44:00+00:00"
IN_BERLIN = {"latitude": BERLIN[0] + 0.01, "longitude": BERLIN[1]}


@pytest.fixture(autouse=True)
def _every_answer_at_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every answer of this module retrieved at one time, so that two texts of one request are equal."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 7, 1, 12, 6, tzinfo=UTC)
    )


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(restapi.app, raise_server_exceptions=False).get("/api/v1/storm-cells", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(restapi.app), raise_server_exceptions=False).get(
        "/api/v1/storm-cells", params=params
    )


def _invoke(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["storm-cells", *args])


def _tool_call(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as session:
            return await session.call_tool("storm_cells", arguments, raise_on_error=False)

    return asyncio.run(call())


def _time(text: str | None) -> dt.datetime | None:
    return None if text is None else dt.datetime.fromisoformat(text)


def _held_to_json(text: str, document: dict[str, Any]) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer of the same request: the scan, the block and the cells."""
    read = storm_cells(parse(text))
    metadata = document["metadata"]
    provider = metadata["provider"]
    assert read["reference_time"] == _time(document["reference_time"])
    assert read["provider"] == f"{provider['name_english']} (dwd/storm_cells)"
    assert read["license"] == f"{provider['license']['spdx_id']} {provider['license']['url']}"
    assert read["attribution"] == provider["attribution"]
    assert read["source"] == provider["url"]
    assert read["processing"] == metadata["processing_note"]
    assert read["retrieved"] == (
        f"{_time(metadata['retrieved_at']):%Y-%m-%dT%H:%MZ} (source updated "
        f"{_time(metadata['data_updated_at']):%Y-%m-%dT%H:%MZ})"
    )
    producer = metadata["producer"]
    assert read["producer"] == f"{producer['name']} {producer['version']}, doi {producer['doi']}"
    assert (read["api_version"], read["schema_version"]) == (metadata["api_version"], metadata["schema_version"])
    assert [(code, warning_parts(text)[0]) for code, text in read["warnings"]] == [
        (w["code"], w["message"]) for w in metadata["warnings"]
    ]
    kind = None
    for cell in document["cells"]:
        if cell["geometry"] is not None:
            kind = "centroid" if cell["geometry"]["type"] == "Point" else "outline"
            break
    assert read["geometry"] == kind
    expected = []
    for cell in document["cells"]:
        out = {key: cell[key] for key in CELL_KEYS}
        for key in ("reference_time", "first_detection"):
            out[key] = _time(out[key])
        out["geometry"] = cell["geometry"]
        out["track"] = [{**p, "time": _time(p["time"])} for p in cell.get("track") or []]
        expected.append(out)
    assert read["cells"] == expected
    assert read["rows"] == len(document["cells"]) == metadata["counts"]["rows"]
    return read


CALLS = [
    pytest.param({}, id="every-cell"),
    pytest.param(IN_BERLIN, id="point"),
    pytest.param({"latitude": 50.0, "longitude": 8.0, "distance": 900}, id="point-and-distance"),
    pytest.param({"left": 9, "bottom": 47, "right": 14, "top": 53}, id="box"),
    pytest.param({"min_severity": 2}, id="min-severity"),
    pytest.param({"track": "false"}, id="no-track"),
    pytest.param({"geometry": "centroid", "track": "false"}, id="centroid"),
    pytest.param({"latitude": 50.0, "longitude": 8.0}, id="no-cell-for-the-place"),
]


# --- the REST route ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("params", CALLS)
def test_the_text_is_the_json_of_the_same_request_field_by_field(
    monkeypatch: pytest.MonkeyPatch,
    params: dict[str, Any],
) -> None:
    """Every cell, id, flag, measure, outline, position, licence and warning of the JSON is in the text."""
    serve(monkeypatch, THREE)

    response = _rest(**params)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert response.text.startswith("# wetterdienst-compact/1 storm_cells\n")
    _held_to_json(response.text, _rest("json", **params).json())


@pytest.mark.parametrize(
    ("name", "files"),
    [
        pytest.param("empty", {"KONRAD3D_20261115T222000.xml": EMPTY_SCAN}, id="real-empty-scan"),
        pytest.param("two", {"KONRAD3D_20261117T221500.xml": TWO_CELLS_SCAN}, id="real-two-cells"),
        pytest.param("split", {"KONRAD3D_20261117T202500.xml": SPLIT_CELLS_SCAN}, id="real-split-cells"),
        pytest.param("parts", {"KONRAD3D_20260701T120000.xml": parts_scan()}, id="outline-in-parts-two-times"),
    ],
)
def test_the_scans_dwd_published_come_back_as_the_json_has_them(
    monkeypatch: pytest.MonkeyPatch,
    name: str,  # noqa: ARG001
    files: dict[str, bytes],
) -> None:
    """Real outlines of dozens of vertices, a predecessor, a split, DWD's missing values, cells of two times."""
    monkeypatch.setattr("wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 12, 31, tzinfo=UTC))
    serve(monkeypatch, files)

    text = _rest().text

    document = _rest("json").json()
    read = _held_to_json(text, document)
    assert read["rows"] == len(document["cells"])


def test_what_a_model_copies_into_its_next_call_is_a_cell_of_a_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """The id, the severity and the position of a cell are in the line of the cell, in every row."""
    serve(monkeypatch, THREE)
    document = _rest("json").json()

    text = _rest().text

    table = parse(text).table("cells")
    assert table.columns[0] == "cell_id"
    for row, cell in zip(table.rows, document["cells"], strict=True):
        record = dict(zip(table.columns, row, strict=True))
        assert record["cell_id"] == cell["cell_id"]
        assert record["severity"] == str(cell["severity"])
        assert record["severity_label"] == cell["severity_label"]
        assert float(record["centroid_latitude"]) == cell["centroid_latitude"]
        assert float(record["centroid_longitude"]) == cell["centroid_longitude"]
    # and the terms of the data
    assert document["metadata"]["provider"]["license"]["url"] in text
    assert document["metadata"]["provider"]["attribution"] in text
    assert document["metadata"]["processing_note"] in text


def test_rest_and_the_cli_keep_json_as_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    serve(monkeypatch, THREE)

    response = _rest(None)
    via_cli = _invoke()

    assert response.headers["content-type"].startswith("application/json")
    assert list(response.json()) == ["metadata", "reference_time", "cells"]
    assert via_cli.exit_code == 0, via_cli.output
    assert list(json.loads(via_cli.stdout)) == ["metadata", "reference_time", "cells"]


def test_an_empty_scan_and_a_place_that_has_no_cell_say_so_in_the_header(monkeypatch: pytest.MonkeyPatch) -> None:
    """What tells a quiet sky from a place with none: the scan's time, and the warning of a filter that left none."""
    serve(monkeypatch, THREE)

    left_none = parse(_rest(latitude=50.0, longitude=8.0).text)

    assert left_none.tables == []
    assert left_none.end == "rows=0"
    assert left_none.get("reference_time") == "2026-07-01T12:00Z"
    ((code, message),) = left_none.warnings()
    assert code == "no-storm-cells-for-place"
    assert "No storm cell of the scan is over the point 50.0, 8.0" in message
    assert "3 cells of the scan left out" in message

    serve(monkeypatch, {"KONRAD3D_20261115T222000.xml": EMPTY_SCAN})
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 11, 15, 22, 25, tzinfo=UTC)
    )

    quiet = parse(_rest().text)

    assert quiet.tables == []
    assert quiet.get("warnings") == "none"
    assert quiet.get("reference_time") == "2026-11-15T22:20Z"


def test_a_stale_scan_is_a_warning_line_of_the_header(monkeypatch: pytest.MonkeyPatch) -> None:
    """`scan-stale`: an empty answer from a scan that is much older than the time asked for is no all-clear."""
    serve(monkeypatch, THREE)
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 7, 1, 13, 30, tzinfo=UTC)
    )

    parsed = parse(_rest().text)

    assert [code for code, _ in parsed.warnings()] == ["scan-stale"]
    assert parsed.get("warnings") is None


def test_a_refused_request_is_the_same_error_in_every_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """A time before the window and a box with its edges the wrong way are the request's 400, whatever the format."""
    serve(monkeypatch, THREE)

    for fmt in ("json", "compact"):
        assert _rest(fmt, timestamp="2020-01-01T00:00:00").status_code == 400, fmt
        assert _rest(fmt, left=14, bottom=47, right=9, top=53).status_code == 400, fmt


# --- the command line and Python ----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same bytes from the route, the command and `to_compact()` of the result, a newline at the end and no more."""
    serve(monkeypatch, THREE)

    rest = _rest().text
    via_cli = _invoke("--format=compact")
    python = DwdStormCellsRequest().query().to_compact()
    via_format = DwdStormCellsRequest().query().to_format("compact")

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == python == via_format
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")


@pytest.mark.parametrize(
    ("params", "options"),
    [
        pytest.param({"track": "false", "geometry": "centroid"}, ["--track=false", "--geometry=centroid"], id="small"),
        pytest.param(
            IN_BERLIN, [f"--latitude={IN_BERLIN['latitude']}", f"--longitude={IN_BERLIN['longitude']}"], id="point"
        ),
        pytest.param({"latitude": 50.0, "longitude": 8.0}, ["--latitude=50", "--longitude=8"], id="no-cell"),
    ],
)
def test_the_same_request_is_the_same_bytes_on_every_surface(
    monkeypatch: pytest.MonkeyPatch, params: dict[str, Any], options: list[str]
) -> None:
    """The options of a request change what is asked, never the text that comes back."""
    serve(monkeypatch, THREE)

    rest = _rest(**params).text
    via_cli = _invoke(*options, "--format=compact")
    tool = _tool_call({**{k: (v == "true" if v in ("true", "false") else v) for k, v in params.items()}})

    assert via_cli.stdout == rest
    assert tool.structured_content == {"result": rest}
    assert tool.content[0].text == rest


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `storm-cells` is json, geojson, csv or compact; nothing else is offered."""
    helped = CliRunner().invoke(cli, ["storm-cells", "--help"]).output
    assert "compact" in helped
    refused = CliRunner().invoke(cli, ["storm-cells", "--format=ndjson"])
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_a_file_target_is_the_extensions_and_compact_is_none_of_them(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The extension decides what a file holds: `--format=compact` with `--target x.json` is a usage error."""
    serve(monkeypatch, THREE)

    refused = _invoke("--format=compact", f"--target={tmp_path / 'cells.json'}")

    assert refused.exit_code == 2
    assert "does not match .json" in refused.output
    assert not (tmp_path / "cells.json").exists()


def test_the_result_renders_compact_through_to_format_and_to_compact_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """`to_format` takes the arguments of every format and gives compact none: its header is the block."""
    serve(monkeypatch, THREE)
    result = DwdStormCellsRequest().query()

    assert result.to_format("COMPACT", with_metadata=True) == result.to_compact()
    assert result.to_compact().startswith("# wetterdienst-compact/1 storm_cells\n")


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`storm-cells` lists `compact` and declares its media type; the JSON stays the default."""
    operation = restapi.app.openapi()["paths"]["/api/v1/storm-cells"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "geojson", "csv", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    serve(monkeypatch, THREE)

    default = _tool_call({})
    text = _tool_call({"format": "compact"})
    as_json = _tool_call({"format": "json"})

    rest = _rest().text
    assert not default.is_error, default.content
    # the structured content is the text under one key and nothing else, the content block is the text itself
    assert default.structured_content == {"result": rest}
    assert default.content[0].text == rest
    assert text.structured_content == default.structured_content
    assert not as_json.is_error, as_json.content
    assert set(as_json.structured_content) == {"result"}
    assert as_json.structured_content["result"] == _rest("json").json()
    assert list(as_json.structured_content["result"]) == ["metadata", "reference_time", "cells"]
    _held_to_json(default.content[0].text, as_json.structured_content["result"])


def test_the_tool_still_answers_geojson_and_csv_as_it_did(monkeypatch: pytest.MonkeyPatch) -> None:
    """The other formats of the tool are as they were."""
    serve(monkeypatch, THREE)

    geojson = _tool_call({"format": "geojson"})
    csv = _tool_call({"format": "csv"})

    assert not geojson.is_error, geojson.content
    assert geojson.structured_content["result"]["type"] == "FeatureCollection"
    assert not csv.is_error, csv.content
    assert "cell_id,code" in csv.structured_content["result"]


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the four, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["storm_cells"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "geojson", "csv", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    description = " ".join((tool.description or "").split())
    assert "Compact text by default (format=json for the JSON): tables `cells` and `track`." in description
    assert len(tool.description) < 4096
    rest = {p["name"]: p for p in restapi.app.openapi()["paths"]["/api/v1/storm-cells"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    serve(monkeypatch, THREE)

    assert _tool_rest().headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(format="json").headers["content-type"].startswith("application/json")
    assert _tool_rest(format="geojson").json()["type"] == "FeatureCollection"
    assert _rest(None).headers["content-type"].startswith("application/json")


# --- no cut ----------------------------------------------------------------------------------------------------------


def test_a_long_answer_is_not_cut_in_either_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """The route and the tool never cut the cells: 60 cells are 60 rows, and no `answer-truncated` is told."""
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(60)})

    text = _tool_call({}).structured_content["result"]
    as_json = _tool_call({"format": "json"}).structured_content["result"]

    parsed = parse(text)
    assert parsed.end == "rows=60"
    assert len(parsed.table("cells").rows) == len(as_json["cells"]) == 60
    assert parsed.get("warnings") == "none"
    assert "answer-truncated" not in text
    assert len(text) > 40_000


def test_the_text_is_much_smaller_than_the_json_of_the_same_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Measured as a tool's structured content has it: the text as `{"result": <text>}`, the JSON as FastMCP has it.

    The numbers of `docs/usage/compact.md`: a scan with no cell (the real file of 2026-11-15), and the cells of the real
    scan of 2026-11-17, each with an outline of dozens of vertices and a track of 12 positions, 1, 2 and 20 of them.
    """

    def size(arguments: dict[str, Any]) -> int:
        return len(json.dumps(_tool_call(arguments).structured_content, ensure_ascii=False, separators=(",", ":")))

    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 11, 15, 22, 25, tzinfo=UTC)
    )
    serve(monkeypatch, {"KONRAD3D_20261115T222000.xml": EMPTY_SCAN})
    # the JSON has `retrieved_at` to the microsecond, which the clock of this module (`_NOW`) has not: 7 characters
    assert (size({"format": "json"}) + 7, size({})) == (1514, 886)
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 11, 17, 22, 19, tzinfo=UTC)
    )
    for count, sizes in ((2, (9367, 5062)), (20, (80065, 38038))):
        serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(count)})
        assert (size({"format": "json"}) + 7, size({})) == sizes, count
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(20)})
    assert size({"track": False, "geometry": "centroid"}) < 0.3 * size({"format": "json"})
