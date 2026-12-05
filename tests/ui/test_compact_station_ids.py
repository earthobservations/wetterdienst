# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `station_ids` over REST, the command line, Python and MCP (GH-4622).

The station lists are rows of the test's own (`tests/core/station_search_stubs.py`), so the route, the tool and the
command go through the real core function, the real declarations and the real writer. The text each surface makes is
held to the JSON the REST API answers for the same request, through `tests/compact_reader.py` (which shares no code with
the writer): the request, the counts, every row with its nulls, the providers with their licences, the networks asked
and the warnings come out of the text field by field. Over MCP the tool answers it when a call gives no `format`, and
cuts it after whole stations to the budget, with the room for the note that GH-4525 holds the JSON to.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import parse, station_ids, warning_parts
from tests.core.station_search_stubs import KEYED, serve, station
from tests.ui.test_mcp_budget_listed_ids import _first_cut, _whole_then_cut
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from tests.ui.test_station_ids import HAMBURG, _invoke, _tool_call
from wetterdienst import exceptions
from wetterdienst.core.station_search import find_stations_by_id
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests, structured_size
from wetterdienst.ui.restapi import app

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_NOW = "2026-12-05T09:44:00+00:00"
KEYS = ("wmo_id", "wigos_id", "icao_id", "provider", "network")


@pytest.fixture(autouse=True)
def _every_answer_at_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every answer of this module retrieved at one time, so that two texts of one request are equal."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/station-ids", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get("/api/v1/station-ids", params=params)


def _held_to_json(text: str, document: dict[str, Any]) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer of the same request: the block and the rows."""
    read = station_ids(parse(text))
    metadata = document["metadata"]
    assert read["request"] == {key: metadata["request"][key] for key in KEYS}
    assert read["also_searched"] == metadata["request"]["also_searched"]
    assert read["counts"] == metadata["counts"]
    assert read["processing"] == metadata["processing_note"]
    assert read["retrieved"] == dt.datetime.fromisoformat(metadata["retrieved_at"]).strftime("%Y-%m-%dT%H:%MZ")
    assert read["producer"] == {key: metadata["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (metadata["api_version"], metadata["schema_version"])
    # a warning that names stations its message does not say has them after the message, in brackets
    assert [(code, warning_parts(text)[0]) for code, text in read["warnings"]] == [
        (w["code"], w["message"]) for w in metadata["warnings"]
    ]
    assert read["providers"] == metadata["providers"]
    assert read["searched"] == metadata["searched"]
    assert read["stations"] == document["stations"]
    assert read["rows"] == len(document["stations"])
    return read


CALLS = [
    pytest.param({"icao_id": "EDDH"}, id="icao"),
    pytest.param({"wmo_id": "10147"}, id="wmo"),
    pytest.param({"wmo_id": "10147,10381"}, id="two-numbers-one-found"),
    pytest.param({"icao_id": "EDDH", "provider": "dwd"}, id="provider"),
    pytest.param({"wmo_id": "10147", "provider": "dwd", "network": "observation"}, id="provider-and-network"),
    pytest.param({"wigos_id": "0-20000-0-10147"}, id="wigos"),
    pytest.param({"icao_id": "EDDB"}, id="nothing-found"),
]


# --- the REST route ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("params", CALLS)
def test_the_text_is_the_json_of_the_same_request_field_by_field(monkeypatch: pytest.MonkeyPatch, params: Any) -> None:  # noqa: ANN401
    """Every row, id, name, provider, licence, network and warning of the JSON is in the text, as it is there."""
    serve(monkeypatch, HAMBURG)

    response = _rest(**params)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert response.text.startswith("# wetterdienst-compact/1 station_ids\n")
    _held_to_json(response.text, _rest("json", **params).json())


def test_what_a_model_copies_into_its_next_call_is_a_cell_of_a_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """The provider, the network, the station id and each id of a row are in the line of the row, in every row."""
    serve(monkeypatch, HAMBURG)
    document = _rest("json", icao_id="EDDH").json()

    text = _rest(icao_id="EDDH").text

    table = parse(text).table("stations")
    assert table.columns[:3] == ["provider", "network", "station_id"]
    lines = text.split("\n")
    for row in document["stations"]:
        head = f"{row['provider']},{row['network']},{row['station_id']},"
        (line,) = [line for line in lines if line.startswith(head)]
        for key in ("wmo_id", "wigos_id", "icao_id"):
            if row[key] is not None:
                assert row[key] in line.split(","), (key, line)
    # and the terms of the data
    for provider in document["metadata"]["providers"]:
        assert provider["license"]["url"] in text
        assert provider["attribution"] in text
    assert document["metadata"]["processing_note"] in text


def test_rest_and_the_cli_keep_json_as_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    serve(monkeypatch, HAMBURG)

    response = _rest(None, icao_id="EDDH")
    via_cli = _invoke("--icao-id=EDDH")

    assert response.headers["content-type"].startswith("application/json")
    assert list(response.json()) == ["metadata", "stations"]
    assert via_cli.exit_code == 0, via_cli.output
    assert list(json.loads(via_cli.stdout)) == ["metadata", "stations"]


def test_the_failures_of_a_search_are_header_lines_and_rows_of_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    """A network that failed or needs a key is left out: told by a warning line and by its row, as the JSON tells it."""
    serve(
        monkeypatch,
        {
            **HAMBURG,
            "dmi/observation": exceptions.NoInternetError("https://opendataapi.dmi.dk/ is down"),
            **{name: exceptions.CredentialMissingError(f"{name}: set WD_AUTH__X") for name in KEYED},
        },
    )

    response = _rest(wmo_id="10147")

    document = _rest("json", wmo_id="10147").json()
    read = _held_to_json(response.text, document)
    codes = [code for code, _ in read["warnings"]]
    assert codes.count("network-failed") == 1
    assert codes.count("network-not-configured") == 3
    parsed = parse(response.text)
    assert parsed.get("warnings") is None
    failed = [row for row in read["searched"] if row["status"] != "searched"]
    assert sorted((row["provider"], row["status"]) for row in failed) == [
        ("aemet", "not-configured"),
        ("dmi", "failed"),
        ("knmi", "not-configured"),
        ("metno", "not-configured"),
    ]
    assert all(row["message"] for row in failed)


def test_a_warning_that_names_stations_names_them_in_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """`station-file-unchecked` of the real core: every station it names is in the header line, as it is in the JSON."""
    unchecked = ["GMM00010628", "GMM00010629", "GMM00010630"]
    serve(
        monkeypatch,
        {"noaa/ghcn": [station(number, wmo_id="10628") for number in unchecked]},
        files={number: exceptions.NoInternetError("https://ncei.noaa.gov/ is down") for number in unchecked},
    )

    document = _rest("json", wmo_id="10628").json()
    text = _rest(wmo_id="10628").text

    read = _held_to_json(text, document)
    (warning,) = [w for w in document["metadata"]["warnings"] if w["code"] == "station-file-unchecked"]
    ((_, line),) = [(code, text) for code, text in read["warnings"] if code == "station-file-unchecked"]
    message, _, named = warning_parts(line)
    assert message == warning["message"]
    assert all(number in message or number in named for number in warning["stations"])
    assert set(warning["stations"]) == set(unchecked)


def test_a_search_that_found_nothing_has_the_header_and_the_networks_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row means no listed station has the id: the text says so by its end line and keeps `searched`."""
    serve(monkeypatch, HAMBURG)

    text = _rest(icao_id="EDDB").text

    parsed = parse(text)
    assert [table.heading for table in parsed.tables] == ["searched"]
    assert parsed.end == "rows=0"
    assert parsed.get("counts", "").startswith("stations=0 stations_matched=0 providers=0 networks_searched=18")


def test_a_refused_request_is_the_same_error_in_every_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """A provider with no list is a 404 and a call with no id a 422, whatever the format: nothing is read."""
    asked = serve(monkeypatch, HAMBURG)

    for fmt in ("json", "compact"):
        assert _rest(fmt, wmo_id="10147", provider="imgw").status_code == 404, fmt
        assert _rest(fmt).status_code == 422, fmt
    assert asked == []


# --- the command line and Python ----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same bytes from the route, the command and `to_compact()` of the result."""
    serve(monkeypatch, HAMBURG)

    rest = _rest(icao_id="EDDH").text
    via_cli = _invoke("--icao-id=EDDH", "--format=compact")
    python = find_stations_by_id(icao_id="EDDH").to_compact()

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == python
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `station-ids` is json, csv or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["station-ids", "--help"]).output
    assert "compact" in helped
    refused = CliRunner().invoke(cli, ["station-ids", "--icao-id=EDDH", "--format=ndjson"])
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_a_mistake_as_it_does_for_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A provider that publishes no ids is the command line's mistake, whatever the format."""
    serve(monkeypatch, HAMBURG)

    as_compact = _invoke("--wmo-id=10147", "--provider=imgw", "--format=compact")
    as_json = _invoke("--wmo-id=10147", "--provider=imgw")

    assert as_compact.exit_code == as_json.exit_code == 2


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`station-ids` lists `compact` and declares its media type; the JSON stays the default."""
    operation = app.openapi()["paths"]["/api/v1/station-ids"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "csv", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    serve(monkeypatch, HAMBURG)

    default = _tool_call({"icao_id": "EDDH"})
    text = _tool_call({"icao_id": "EDDH", "format": "compact"})
    as_json = _tool_call({"icao_id": "EDDH", "format": "json"})

    assert not default.is_error, default.content
    assert default.content[0].text == default.structured_content["result"] == _rest(icao_id="EDDH").text
    assert default.structured_content == text.structured_content
    assert not as_json.is_error, as_json.content
    assert as_json.structured_content["result"] == _rest("json", icao_id="EDDH").json()
    _held_to_json(default.content[0].text, as_json.structured_content["result"])


def test_the_tool_still_answers_a_csv_with_its_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    """The other format of the tool is as it was."""
    serve(monkeypatch, HAMBURG)

    result = _tool_call({"wmo_id": "10147", "format": "csv"})

    assert not result.is_error, result.content
    assert " Stations matched: 3." in result.structured_content["result"]
    assert "provider,network,resolution,dataset,station_id" in result.structured_content["result"]


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the three, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["station_ids"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "csv", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    description = " ".join((tool.description or "").split())
    assert "Answers compact text by default (format=json for the JSON" in description
    assert len(tool.description) < 4096
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/station-ids"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    serve(monkeypatch, HAMBURG)

    assert _tool_rest(icao_id="EDDH").headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(icao_id="EDDH", format="json").headers["content-type"].startswith("application/json")
    assert _rest(None, icao_id="EDDH").headers["content-type"].startswith("application/json")


# --- the budget -------------------------------------------------------------------------------------------------------


def _many(monkeypatch: pytest.MonkeyPatch, count: int = 600) -> list[str]:
    """Serve one MOSMIX list of `count` stations with the long names of a list, and give their WMO numbers."""
    numbers = [str(10000 + index) for index in range(count)]
    serve(
        monkeypatch,
        {"dwd/mosmix": [station(n, f"A STATION WITH A LONG NAME NUMBER {n}", wmo_id=n) for n in numbers]},
    )
    return numbers


def _tool_text(numbers: list[str]) -> str:
    response = _tool_rest(wmo_id=",".join(numbers))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    return response.text


def test_a_long_answer_is_cut_after_whole_stations_with_the_note_in_the_header(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first stations that fit, in the order of the answer, and the note as a warning line of the header."""
    numbers = _many(monkeypatch, 400)

    text = _tool_text(numbers)

    assert structured_size(COMPACT_MEDIA_TYPE, text, {}) <= ANSWER_BUDGET
    read = station_ids(parse(text))
    kept = len(read["stations"])
    assert 0 < kept < len(numbers)
    assert [row["station_id"] for row in read["stations"]] == sorted(numbers)[:kept]
    assert read["rows"] == kept
    assert read["counts"]["stations"] == kept
    assert read["counts"]["stations_matched"] == len(numbers)
    ((code, note),) = read["warnings"]
    assert code == "answer-truncated"
    assert f"the first {kept:,} of {len(numbers):,} stations are returned" in note
    assert "fewer ids" in note
    assert text.count("# warning answer-truncated: ") == 1
    assert parse(text).get("warnings") is None


def test_the_text_keeps_more_stations_than_the_json_of_the_same_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """The point of the format: the 40,000 characters hold more rows (384 of 400 against 87 here)."""
    numbers = _many(monkeypatch, 400)

    text = _tool_text(numbers)
    as_json = _tool_rest(wmo_id=",".join(numbers), format="json").json()

    assert len(station_ids(parse(text))["stations"]) > 2 * len(as_json["stations"])


def test_a_whole_answer_has_room_for_the_note_of_a_cut_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """An answer within the note of the budget is cut, so the cut one after it keeps what a whole one did (GH-4525).

    What this holds is the edge: the answers up to it are whole, and the answers just past it, which are cut with their
    note, keep at least the stations of the last whole one. Not promised, as for the JSON: a longer list of
    ids keeps no fewer. The ids asked are in the `request` line (their WIGOS identifiers in `also_searched`), so each
    id added costs a few characters, and a cut answer far past the edge can keep one station fewer than one before it.
    """
    numbers = _many(monkeypatch, 600)

    def kept_of(count: int) -> int:
        text = _tool_text(numbers[:count])
        assert structured_size(COMPACT_MEDIA_TYPE, text, {}) <= ANSWER_BUDGET, count
        return len(station_ids(parse(text))["stations"])

    edge = _first_cut(kept_of, 8)
    asked = range(edge - 8, edge + 5)
    kept = [kept_of(count) for count in asked]

    whole = [count for count, ask in zip(kept, asked, strict=True) if count == ask]
    assert whole == list(range(edge - 8, edge))
    assert all(count >= edge - 1 for count, ask in zip(kept, asked, strict=True) if edge <= ask <= edge + 2), kept
    assert _whole_then_cut(kept, asked) >= 1, kept


def test_a_search_that_fits_is_not_cut_and_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Within the budget nothing is cut and nothing is told."""
    serve(monkeypatch, HAMBURG)

    text = _tool_text(["10147"])

    parsed = parse(text)
    assert parsed.get("warnings") == "none"
    assert parsed.end == "rows=3"
    assert "answer-truncated" not in text


def test_a_route_is_never_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a tool's answer is cut: the REST text holds every station."""
    numbers = _many(monkeypatch, 400)

    text = _rest(wmo_id=",".join(numbers)).text

    assert len(text) > 40_000
    assert parse(text).end == f"rows={len(numbers)}"
    assert "answer-truncated" not in text
