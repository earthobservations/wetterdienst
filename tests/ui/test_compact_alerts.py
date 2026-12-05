# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `alerts` over REST, the command line, Python and MCP (GH-4622).

The warnings are real messages of DWD (`tests/provider/dwd/alerts/stubs.py`), served in place of the snapshot, so the
route, the tool and the command go through the real provider, the real filters and the real writer. The text each
surface makes is held to the JSON the REST API answers for the same request, through `tests/compact_reader.py` (which
shares no code with the writer): the request, the snapshot, every field of every warning, its areas, parameters,
translations and polygon and the warnings come out of the text field by field. Over MCP the tool answers the text when
a call gives no `format`, and cuts it to the budget in the steps of the JSON (the polygon and the areas first, then the
areas that match a broad name, then the least severe warnings), measured on the text, with the note as a header
warning.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import alerts, parse
from tests.provider.dwd.alerts.stubs import (
    CAP_COMMUNITY_KIEL,
    CAP_COMMUNITY_NORDERNEY,
    CAP_COMMUNITY_SEA,
    CAP_DISTRICT_KIEL,
    CAP_MUL,
    serve_snapshot,
)
from tests.test_compact_alerts import _holds
from tests.ui.test_mcp_budget import _client_sees, _received
from tests.ui.test_mcp_budget_alerts import _a_coast, _many, _variant
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest
from wetterdienst.ui import budget
from wetterdienst.ui.budget import ANSWER_BUDGET, AREA_CAP
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.ui.restapi import app

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_NOW = "2026-12-05T09:44:00+00:00"
_KIEL = {"latitude": 54.3233, "longitude": 10.1228}
_SNAPSHOT = (CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY, CAP_COMMUNITY_SEA)


@pytest.fixture(autouse=True)
def _every_answer_at_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every answer of this module retrieved at one time, so that two texts of one request are equal."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


@pytest.fixture
def snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the three warnings of 2026-11-12 (Kiel, Norderney, the sea)."""
    serve_snapshot(monkeypatch, *_SNAPSHOT)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/alerts", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get("/api/v1/alerts", params=params)


def _tool_call(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    return _client_sees("alerts", arguments)


def _asked(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "granularity": params.get("granularity", "community"),
        "language": params.get("language", "en"),
        "latitude": params.get("latitude"),
        "longitude": params.get("longitude"),
        "name": params.get("name"),
        "timestamp": params.get("timestamp"),
    }


def _held_to_json(text: str, document: dict[str, Any], asked: dict[str, Any]) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer of the same request: the block and the warnings."""
    read = alerts(parse(text))
    metadata = document["metadata"]
    _holds(metadata, {"snapshot": document["snapshot"], "alerts": document["alerts"]}, asked, read)
    return read


CALLS = [
    pytest.param(_KIEL, id="point"),
    pytest.param({"name": "Norderney"}, id="name"),
    pytest.param({"name": "801002000"}, id="warn-cell"),
    pytest.param({**_KIEL, "name": "Kiel"}, id="point-and-name"),
    pytest.param({"name": "Wentorf bei Hamburg"}, id="name-with-spaces-no-match"),
    pytest.param({"latitude": 50.0, "longitude": 8.0}, id="no-warning-for-the-place"),
    pytest.param({}, id="the-whole-snapshot"),
    pytest.param({"granularity": "community", "language": "de"}, id="german"),
]


# --- the REST route ---------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("snapshot")
@pytest.mark.parametrize("params", CALLS)
def test_the_text_is_the_json_of_the_same_request_field_by_field(params: dict[str, Any]) -> None:
    """Every warning, field, area, parameter, polygon and the block of the JSON is in the text, as it is there."""
    response = _rest(**params)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert response.text.startswith("# wetterdienst-compact/1 alerts\n")
    _held_to_json(response.text, _rest("json", **params).json(), _asked(params))


def test_a_district_snapshot_and_a_warning_with_holes_read_back_exactly(monkeypatch: pytest.MonkeyPatch) -> None:
    """The district product (polygons with holes, one warning for the sea) is the same JSON field by field."""
    serve_snapshot(monkeypatch, CAP_DISTRICT_KIEL, CAP_COMMUNITY_SEA)

    _held_to_json(
        _rest(granularity="district").text,
        _rest("json", granularity="district").json(),
        _asked({"granularity": "district"}),
    )


def test_the_further_languages_of_a_mul_snapshot_are_a_table_of_translations(monkeypatch: pytest.MonkeyPatch) -> None:
    """Eight blocks of one message: the first language is the row, the other seven are the translations."""
    serve_snapshot(monkeypatch, CAP_MUL)

    response = _rest(language="mul", granularity="district")
    document = _rest("json", language="mul", granularity="district").json()

    read = _held_to_json(response.text, document, _asked({"language": "mul", "granularity": "district"}))
    (alert,) = read["alerts"]
    assert len(alert["translations"]) == 7
    table = parse(response.text).table("translations alert=1")
    assert table.columns[:5] == ["language", "event", "headline", "description", "instruction"]
    assert [row[0] for row in table.rows] == ["en", "fr", "es", "ar", "ru", "tr", "pl"]


@pytest.mark.usefixtures("snapshot")
def test_what_a_model_reads_of_a_warning_is_in_the_text() -> None:
    """The event, the severity, urgency and certainty, the times, the three texts and the areas that matched."""
    document = _rest("json", name="Norderney").json()
    text = _rest(name="Norderney").text

    (alert,) = document["alerts"]
    table = parse(text).table("alerts")
    row = dict(zip(table.columns, table.rows[0], strict=True))
    for key in ("event", "severity", "urgency", "certainty", "status", "headline", "description", "instruction"):
        assert row[key] == alert[key], key
    for key in ("onset", "expires", "sent"):
        assert row[key] == dt.datetime.fromisoformat(alert[key]).strftime("%Y-%m-%dT%H:%MZ"), key
    names = [row[0] for row in parse(text).table("area_names alert=1").rows]
    cells = [row[0] for row in parse(text).table("warncell_ids alert=1").rows]
    assert names == alert["area_names"]
    assert cells == alert["warncell_ids"]
    assert "Stadt Norderney" in names
    assert "803452020" in cells
    # what was asked, the terms of the data and what wetterdienst did
    assert parse(text).get("request") == "granularity=community language=en name=Norderney"
    assert document["metadata"]["provider"]["license"]["url"] in text
    assert document["metadata"]["provider"]["attribution"] in text
    assert document["metadata"]["processing_note"] in text


@pytest.mark.usefixtures("snapshot")
def test_a_point_is_in_the_request_line_as_the_call_gives_it() -> None:
    """A point is a `latitude=` and a `longitude=` word of the request line."""
    text = _rest(**_KIEL).text

    assert parse(text).get("request") == "granularity=community language=en latitude=54.3233 longitude=10.1228"


@pytest.mark.usefixtures("snapshot")
def test_no_warning_for_a_place_is_a_warning_line_and_an_end_line_of_none() -> None:
    """An empty answer is an answer: the `no-alerts-for-place` line says in the words of what was asked."""
    response = _rest(latitude=50.0, longitude=8.0)

    parsed = parse(response.text)
    assert parsed.tables == []
    # the zone of the `snapshot` and the `retrieved` time, which the header has whatever the table holds
    assert parsed.get("time") == "UTC"
    assert parsed.end == "rows=0"
    ((code, message),) = parsed.warnings()
    assert code == "no-alerts-for-place"
    assert "the point 50.0, 8.0" in message
    assert response.headers["x-wetterdienst-warnings"] == "no-alerts-for-place"


@pytest.mark.usefixtures("snapshot")
def test_rest_and_the_cli_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None, **_KIEL)
    via_cli = CliRunner().invoke(cli, ["alerts", "--latitude=54.3233", "--longitude=10.1228"])

    assert response.headers["content-type"].startswith("application/json")
    assert list(response.json()) == ["metadata", "snapshot", "alerts"]
    assert via_cli.exit_code == 0, via_cli.output
    assert list(json.loads(via_cli.stdout)) == ["metadata", "snapshot", "alerts"]


@pytest.mark.usefixtures("snapshot")
def test_a_refused_request_is_the_same_error_in_every_format() -> None:
    """A point without its longitude and a name of only whitespace are the request's, whatever the format."""
    for fmt in ("json", "compact"):
        assert _rest(fmt, latitude=54.3).status_code == 422, fmt
        assert _rest(fmt, name="  ").status_code == 422, fmt


# --- the command line and Python ----------------------------------------------------------------------------------


def _invoke(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["alerts", *args])


@pytest.mark.usefixtures("snapshot")
@pytest.mark.parametrize(
    ("params", "args"),
    [
        pytest.param(_KIEL, ["--latitude=54.3233", "--longitude=10.1228"], id="point"),
        pytest.param({"name": "Norderney"}, ["--name=Norderney"], id="name"),
        pytest.param({}, [], id="all"),
        pytest.param(
            {"latitude": 50.0, "longitude": 8.0}, ["--latitude=50.0", "--longitude=8.0"], id="no-warning-for-the-place"
        ),
        pytest.param({"name": "Munich"}, ["--name=Munich"], id="a-name-that-matches-nothing"),
    ],
)
def test_rest_cli_and_python_write_the_same_text(params: dict[str, Any], args: list[str]) -> None:
    """The same bytes from the route, the command and `to_compact()` of the result."""
    rest = _rest(**params).text
    via_cli = _invoke(*args, "--format=compact")
    python = DwdWeatherAlertRequest(**params).query().to_compact()

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == python
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")


@pytest.mark.usefixtures("snapshot")
def test_python_tells_a_place_without_a_warning_as_the_route_does() -> None:
    """The library has no response to record the warning in, so its result carries it: the header has the line."""
    python = DwdWeatherAlertRequest(latitude=50.0, longitude=8.0).query().to_compact()

    ((code, message),) = parse(python).warnings()
    assert code == "no-alerts-for-place"
    assert "the point 50.0, 8.0" in message
    # a request that has a warning for its place says none
    assert parse(DwdWeatherAlertRequest(**_KIEL).query().to_compact()).get("warnings") == "none"


@pytest.mark.usefixtures("snapshot")
def test_a_timestamp_is_in_the_request_line_of_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The instant the call gave, in UTC, beside the snapshot DWD produced for it."""
    produced = dt.datetime(2026, 11, 12, 8, 40, tzinfo=dt.UTC)
    monkeypatch.setattr(DwdWeatherAlertRequest, "_resolve_snapshot", lambda self: (self.url, produced))
    params = {"timestamp": "2026-11-12T09:50:00+01:00", "name": "Norderney"}

    rest = _rest(**params).text
    via_cli = _invoke("--timestamp=2026-11-12T09:50:00+01:00", "--name=Norderney", "--format=compact")
    python = DwdWeatherAlertRequest(**params).query().to_compact()

    assert via_cli.stdout == rest == python
    assert parse(rest).get("request") == "granularity=community language=en timestamp=2026-11-12T08:50Z name=Norderney"
    assert parse(rest).get("snapshot") == "2026-11-12T08:40Z"
    _held_to_json(rest, _rest("json", **params).json(), _asked(params))


@pytest.mark.usefixtures("snapshot")
def test_python_renders_the_text_through_to_format_in_any_case() -> None:
    """`to_format` renders the text in any case, as the bytes of `to_compact`."""
    result = DwdWeatherAlertRequest(name="Norderney").query()

    assert result.to_format("COMPACT") == result.to_compact()


@pytest.mark.usefixtures("snapshot")
def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `alerts` is json, geojson, csv or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["alerts", "--help"]).output
    assert "compact" in helped
    refused = _invoke("--format=ndjson")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`alerts` lists `compact` and declares its media type; the JSON stays the default."""
    operation = app.openapi()["paths"]["/api/v1/alerts"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "geojson", "csv", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("snapshot")
def test_a_tool_answers_the_text_without_a_format_and_json_when_asked() -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    default = _tool_call(_KIEL)
    text = _tool_call({**_KIEL, "format": "compact"})
    as_json = _tool_call({**_KIEL, "format": "json"})

    assert not default.is_error, default.content
    # the structured content is the wrapper `{"result": <text>}`, and the content block the text itself
    assert list(default.structured_content) == ["result"]
    assert default.content[0].text == default.structured_content["result"] == _rest(**_KIEL).text
    assert default.structured_content == text.structured_content
    assert not as_json.is_error, as_json.content
    assert list(as_json.structured_content) == ["result"]
    assert as_json.structured_content["result"] == _rest("json", **_KIEL).json()
    _held_to_json(default.content[0].text, as_json.structured_content["result"], _asked(_KIEL))


@pytest.mark.usefixtures("snapshot")
def test_the_tool_still_answers_geojson_and_csv_as_they_were() -> None:
    """The other formats of the tool are as they were: GeoJSON as its feature collection, CSV with its sentence."""
    geojson = _tool_call({**_KIEL, "format": "geojson"})
    csv = _tool_call({**_KIEL, "format": "csv"})

    assert not geojson.is_error, geojson.content
    assert geojson.structured_content["result"] == _rest("geojson", **_KIEL).json()
    assert not csv.is_error, csv.content
    assert list(csv.structured_content) == ["result"]
    assert "alert_id,status,msg_type,category,event" in csv.structured_content["result"]


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the four, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["alerts"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "geojson", "csv", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    description = " ".join((tool.description or "").split())
    assert (
        "Answers compact text (format=json: JSON); `area_names alert=<n>` and `warncell_ids alert=<n>`" in description
    )
    assert "list warning n's areas." in description
    assert len(tool.description) < 4096
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/alerts"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


@pytest.mark.usefixtures("snapshot")
def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json() -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    assert _tool_rest(**_KIEL).headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(**_KIEL, format="json").headers["content-type"].startswith("application/json")
    assert _tool_rest(**_KIEL, format="geojson").headers["content-type"].startswith("application/json")
    assert _rest(None, **_KIEL).headers["content-type"].startswith("application/json")


@pytest.mark.usefixtures("snapshot")
def test_a_name_that_matches_no_area_is_a_header_line_of_the_text() -> None:
    """An empty answer for a name is no all-clear: both warnings of the tool are header lines."""
    text = _tool_rest(name="Munich").text

    codes = [code for code, _ in parse(text).warnings()]
    assert codes == ["no-alerts-for-place", "no-area-matched"]
    (message,) = [message for code, message in parse(text).warnings() if code == "no-area-matched"]
    assert "'Munich'" in message
    assert 'not "no warning"' in message
    assert parse(text).get("request") == "granularity=community language=en name=Munich"
    # the REST API does not tell the unmatched name apart
    assert [code for code, _ in parse(_rest(name="Munich").text).warnings()] == ["no-alerts-for-place"]


# --- the budget -------------------------------------------------------------------------------------------------------


def _tool_text(arguments: dict[str, Any]) -> tuple[str, int]:
    """Give the text a tool call answers and the characters the client receives of it, with the checks of both."""
    result = _tool_call(arguments)
    assert not result.is_error, result.content
    text = result.structured_content["result"]
    assert isinstance(text, str)
    assert result.content[0].text == text
    return text, _received(result)


def _note_of(text: str) -> str:
    notes = [message for code, message in parse(text).warnings() if code == "answer-truncated"]
    assert len(notes) == 1
    return notes[0]


@pytest.fixture
def kiel_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve one warning for a whole coast: 1,650 areas and 30 polygons, over the budget as it is."""
    serve_snapshot(monkeypatch, _a_coast())


@pytest.fixture
def broad(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve three warnings for a coast (1,650 areas each) of three severities, the least severe first."""
    serve_snapshot(monkeypatch, *(_variant(_a_coast(), severity) for severity in ("Minor", "Extreme", "Moderate")))


@pytest.fixture
def many(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve 80 warnings of every severity: slimmed, they are still more than the budget."""
    serve_snapshot(monkeypatch, *_many(80))


@pytest.mark.usefixtures("snapshot")
@pytest.mark.parametrize("params", [{}, {"name": "Norderney"}, _KIEL])
def test_an_answer_within_the_budget_is_what_the_rest_api_answers(params: dict[str, Any]) -> None:
    """Nothing is cut that fits: the tool's bytes are the REST API's, the polygon and the areas included."""
    text, size = _tool_text(params)

    assert text == _rest(**params).text
    assert size <= ANSWER_BUDGET
    assert "answer-truncated" not in text


@pytest.mark.usefixtures("kiel_only")
def test_a_warning_over_the_budget_leaves_out_the_polygon_and_the_areas_first() -> None:
    """Step 1: the text of one warning for a coast is over the budget as the route answers it; slimmed it fits."""
    whole = _rest(**_KIEL).text
    assert len(whole) > ANSWER_BUDGET

    text, size = _tool_text(_KIEL)

    assert size <= ANSWER_BUDGET
    read = alerts(parse(text))
    (alert,) = read["alerts"]
    assert alert["geometry"] is None
    assert alert["area_names"] == [] == alert["warncell_ids"]
    # the rest of the warning is whole
    assert alert["event"] == "wind gusts"
    assert alert["description"]
    assert alert["instruction"]
    assert alert["severity"] == "Minor"
    # what the cut leaves out is the polygon and the areas: DWD's `parameters` of the warning stay
    assert [t.heading for t in parse(text).tables] == ["alerts", "parameters alert=1"]
    note = _note_of(text)
    assert "the polygon (the table `geometry`) and the areas (the tables `area_names` and `warncell_ids`)" in note
    assert "The warning is returned." in note
    # not the JSON's words for what is left out
    assert "lists of areas" not in note
    # the note is the only warning, and one of the header
    assert text.count("# warning ") == 1
    assert parse(text).end == "rows=1"


@pytest.mark.usefixtures("kiel_only")
def test_the_areas_that_match_the_name_are_kept_and_the_note_says_so() -> None:
    """Step 2: for a name the area it asked for is kept (Stadt Kiel of 1,650), for a warn cell id the cell."""
    text, size = _tool_text({"name": "Kiel"})

    assert size <= ANSWER_BUDGET
    (alert,) = alerts(parse(text))["alerts"]
    assert alert["area_names"] == ["Stadt Kiel"]
    assert alert["warncell_ids"] == []
    assert alert["geometry"] is None
    assert "the areas that match the name are kept" in _note_of(text)
    assert parse(text).table("area_names alert=1").rows == [["Stadt Kiel"]]
    assert "warncell_ids alert=1" not in text

    by_cell, _ = _tool_text({"name": "801002000"})
    (alert,) = alerts(parse(by_cell))["alerts"]
    assert alert["warncell_ids"] == ["801002000"]
    assert alert["area_names"] == []


@pytest.mark.usefixtures("broad")
def test_a_broad_name_keeps_all_its_warnings_with_a_capped_list_of_areas() -> None:
    """Step 3: `Gemeinde` is in 1,644 areas of each of three warnings: capped to the first `AREA_CAP`, all are kept."""
    whole = _rest(name="Gemeinde")
    # even slimmed of the polygon, the areas that match are over the budget: that is what the cap is for
    assert len(whole.text) > 3 * ANSWER_BUDGET

    text, size = _tool_text({"name": "Gemeinde"})

    assert size <= ANSWER_BUDGET
    read = alerts(parse(text))
    assert [alert["severity"] for alert in read["alerts"]] == ["Extreme", "Moderate", "Minor"]
    assert [len(alert["area_names"]) for alert in read["alerts"]] == [AREA_CAP] * 3
    assert all(name.startswith("Gemeinde") for alert in read["alerts"] for name in alert["area_names"])
    note = _note_of(text)
    assert f"the first {AREA_CAP} of the areas that match the name are kept for each warning" in note
    assert "wind gusts (1,644 match), wind gusts (1,644 match), wind gusts (1,644 match) have more" in note
    assert "All 3 warnings are returned." in note
    assert parse(text).end == "rows=3"


@pytest.mark.usefixtures("many")
def test_the_least_severe_warnings_are_dropped_last_and_named() -> None:
    """Step 4: of 80 warnings the worst are kept, whole, and the others are named and counted in the note."""
    text, size = _tool_text({})

    assert size <= ANSWER_BUDGET
    kept = alerts(parse(text))["alerts"]
    full = alerts(parse(_rest().text))["alerts"]
    assert 0 < len(kept) < len(full) == 80
    ranks = [("Extreme", "Severe", "Moderate", "Minor").index(alert["severity"]) for alert in kept]
    assert ranks == sorted(ranks)
    left_out = [a for a in full if a["alert_id"] not in {k["alert_id"] for k in kept}]
    assert max(ranks) <= min(("Extreme", "Severe", "Moderate", "Minor").index(a["severity"]) for a in left_out)
    for alert in kept:
        assert alert["geometry"] is None
        assert alert["area_names"] == [] == alert["warncell_ids"]
        assert alert["description"]
    note = _note_of(text)
    assert f"Of 80 warnings the first {len(kept):,} warnings are returned, the most severe first" in note
    assert f"The {80 - len(kept):,} left out are: " in note
    assert "Pass a place" in note
    assert parse(text).end == f"rows={len(kept)}"


@pytest.mark.usefixtures("many")
def test_the_cut_text_keeps_more_warnings_than_the_cut_json() -> None:
    """Measured on the text, the same budget holds more warnings than the JSON's."""
    text, _ = _tool_text({})
    as_json = _tool_call({"format": "json"}).structured_content["result"]

    assert len(alerts(parse(text))["alerts"]) > len(as_json["alerts"])


@pytest.mark.usefixtures("kiel_only")
def test_where_not_even_one_warning_fits_the_worst_is_kept_and_the_note_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A budget no warning fits is no reason for an empty answer: one warning is kept, and the note is honest."""
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 1_000)

    text = _tool_rest(**_KIEL).text

    assert alerts(parse(text))["rows"] == 1
    assert _note_of(text).startswith("The answer was cut as far as it goes and is still over 1,000 characters")


@pytest.mark.usefixtures("many")
def test_a_place_that_is_over_the_budget_says_how_to_narrow_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """For a place the advice is a smaller one, and for a point a name added to it."""
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 9_000)

    by_name = _note_of(_tool_rest(name="Kiel").text)
    by_point = _note_of(_tool_rest(**_KIEL).text)

    assert "Ask for a smaller place: a more specific `name`, one area or its warn cell id." in by_name
    assert "add a `name` of one area to the point (both must hold)" in by_point


@pytest.mark.usefixtures("many")
def test_a_cut_text_is_a_whole_document_that_reads_back() -> None:
    """The reader finds the header, the table and the end line of a cut text, and `rows` is what is shown."""
    text, size = _tool_text({})

    read = alerts(parse(text))
    assert read["rows"] == len(read["alerts"])
    assert read["asked"] == {
        "granularity": "community",
        "language": "en",
        "latitude": None,
        "longitude": None,
        "name": None,
        "timestamp": None,
    }
    assert text.endswith(f"# end rows={read['rows']}\n")
    assert size <= ANSWER_BUDGET


@pytest.mark.usefixtures("kiel_only")
def test_the_rest_api_answers_all_of_the_alerts_as_text_and_is_never_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """The REST API never asks for the cut, and its text has the polygon and the 1,650 areas, as its JSON has."""

    def refuse(*_args: Any, **_kwargs: Any) -> None:  # noqa: ANN401
        msg = "the REST API's answer must not be cut"
        raise AssertionError(msg)

    monkeypatch.setattr("wetterdienst.ui.restapi.fit_alerts", refuse)

    text = _rest(**_KIEL).text

    (alert,) = alerts(parse(text))["alerts"]
    assert alert["geometry"]["type"] == "MultiPolygon"
    assert len(alert["area_names"]) == 1_650
    assert "answer-truncated" not in text
    assert re.search(r"^# warnings: none$", text, re.MULTILINE)


@pytest.mark.usefixtures("kiel_only")
def test_python_and_the_command_line_answer_all_of_the_alerts_as_text() -> None:
    """The library and the command line write the polygon and every area as text, with no note."""
    via_cli = _invoke("--latitude=54.3233", "--longitude=10.1228", "--format=compact")
    python = DwdWeatherAlertRequest(**_KIEL).query().to_compact()

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == python
    assert len(alerts(parse(python))["alerts"][0]["area_names"]) == 1_650
