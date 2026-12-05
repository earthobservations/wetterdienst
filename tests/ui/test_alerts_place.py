# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The place of the alerts is asked for the same way in REST, MCP and on the command line (GH-4019).

A snapshot is every warning of Germany, over 100 KB, and more than an assistant can read. A place (a point, or a name or
warn cell id) keeps the warnings for it. The snapshot is a few real messages of DWD
(`tests/provider/dwd/alerts/stubs.py`) served in place of the download, so the request, the parser and the renderers
are the ones a live answer goes through.
"""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.provider.dwd.alerts.stubs import (
    CAP_COMMUNITY_KIEL,
    CAP_COMMUNITY_NORDERNEY,
    CAP_COMMUNITY_SEA,
    serve_snapshot,
)
from tests.ui.test_mcp_budget import _client_sees
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

KIEL = {"latitude": 54.3233, "longitude": 10.1228}
MUNICH = {"latitude": 48.1351, "longitude": 11.5820}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Serve three warnings as the snapshot (Kiel's, Norderney's, a sea area's) and give the client of the REST app."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY, CAP_COMMUNITY_SEA)
    return TestClient(restapi.app)


def _names(response_json: dict) -> list[list[str]]:
    return [alert["area_names"] for alert in response_json["alerts"]]


def test_rest_without_a_place_is_every_warning(client: TestClient) -> None:
    """Nothing is filtered for a request that names no place, and nothing is told."""
    data = client.get("/api/alerts").json()
    assert len(data["alerts"]) == 3
    assert data["metadata"]["warnings"] == []


def test_rest_a_point_answers_the_warnings_that_contain_it(client: TestClient) -> None:
    """The point of Kiel is in the one warning that has Kiel's polygon."""
    response = client.get("/api/alerts", params=KIEL)
    assert response.status_code == 200
    data = response.json()
    (names,) = _names(data)
    assert "Stadt Kiel" in names
    assert data["metadata"]["counts"]["rows"] == 1
    assert data["metadata"]["warnings"] == []


def test_rest_a_name_answers_the_warnings_for_that_area(client: TestClient) -> None:
    """A name is matched as words of an area's name, in any case."""
    data = client.get("/api/alerts", params={"name": "norderney"}).json()
    (names,) = _names(data)
    assert "Stadt Norderney" in names


def test_rest_a_warn_cell_answers_the_warnings_for_that_area(client: TestClient) -> None:
    """A warn cell id is a name of digits."""
    data = client.get("/api/alerts", params={"name": "801002000"}).json()
    (names,) = _names(data)
    assert "Stadt Kiel" in names


def test_rest_a_warning_for_the_sea_is_found_by_its_name_and_not_by_a_point(client: TestClient) -> None:
    """The sea warning has no polygon: the name finds it, a point in its waters does not."""
    assert _names(client.get("/api/alerts", params={"name": "Ostfriesische Küste"}).json()) == [["Ostfriesische Küste"]]
    assert client.get("/api/alerts", params={"latitude": 53.9, "longitude": 7.0}).json()["alerts"] == []


def test_rest_a_place_without_a_warning_is_a_200_with_the_reason(client: TestClient) -> None:
    """Munich has no warning: an answer with no alerts, the `no-alerts-for-place` warning and a count of 0."""
    response = client.get("/api/alerts", params=MUNICH)
    assert response.status_code == 200
    data = response.json()
    assert data["alerts"] == []
    assert data["metadata"]["counts"]["rows"] == 0
    (warning,) = data["metadata"]["warnings"]
    assert warning["code"] == "no-alerts-for-place"
    assert "not an error" in warning["message"]
    assert "3 are for other places" in warning["message"]


@pytest.mark.parametrize(("fmt", "key"), [("json", "alerts"), ("geojson", "features")])
def test_rest_the_empty_answer_of_a_place_is_empty_in_each_json_format(client: TestClient, fmt: str, key: str) -> None:
    """JSON and GeoJSON have the reason in their `metadata` block."""
    data = client.get("/api/alerts", params={**MUNICH, "format": fmt}).json()
    assert data[key] == []
    assert [w["code"] for w in data["metadata"]["warnings"]] == ["no-alerts-for-place"]


def test_rest_the_empty_answer_of_a_place_in_csv_has_the_reason_in_a_header(client: TestClient) -> None:
    """CSV has no block: the header row alone is the body, and `X-Wetterdienst-Warnings` says why."""
    response = client.get("/api/alerts", params={**MUNICH, "format": "csv"})
    assert response.status_code == 200
    assert response.text.count("\n") == 1
    assert response.headers["x-wetterdienst-warnings"] == "no-alerts-for-place"
    assert response.headers["x-wetterdienst-rows"] == "0"


@pytest.mark.parametrize("fmt", ["json", "geojson", "csv"])
def test_rest_a_place_is_smaller_than_the_snapshot(client: TestClient, fmt: str) -> None:
    """What the filter is for: the warnings of one place are fewer than those of the snapshot."""
    everything = len(client.get("/api/alerts", params={"format": fmt}).text)
    kiel = len(client.get("/api/alerts", params={**KIEL, "format": fmt}).text)
    norderney = len(client.get("/api/alerts", params={"name": "Norderney", "format": fmt}).text)
    munich = len(client.get("/api/alerts", params={**MUNICH, "format": fmt}).text)
    assert munich < norderney < everything
    assert munich < kiel < everything


def test_rest_half_a_point_is_a_422_naming_the_missing_one(client: TestClient) -> None:
    """The REST API refuses a latitude without a longitude as it refuses the other rules over fields."""
    response = client.get("/api/alerts", params={"latitude": 54.3})
    assert response.status_code == 422
    assert response.json()["detail"] == "longitude: Field required with latitude"
    response = client.get("/api/alerts", params={"longitude": 10.1})
    assert response.status_code == 422
    assert response.json()["detail"] == "latitude: Field required with longitude"


@pytest.mark.parametrize(
    "params", [{"latitude": 91, "longitude": 10}, {"latitude": 54, "longitude": 181}, {"latitude": "x", "longitude": 1}]
)
def test_rest_a_point_off_the_earth_is_a_422(client: TestClient, params: dict) -> None:
    """The coordinates are bounded as those of `stations` are."""
    assert client.get("/api/alerts", params=params).status_code == 422


def test_rest_a_coordinate_of_zero_is_given(client: TestClient) -> None:
    """The equator is a latitude: `latitude=0` is a point and not a request without one."""
    response = client.get("/api/alerts", params={"latitude": 0, "longitude": 0})
    assert response.status_code == 200
    assert [w["code"] for w in response.json()["metadata"]["warnings"]] == ["no-alerts-for-place"]


_BLANK = ["%20%20", "%20", "%09", "%0A%20", "%C2%A0", "%E3%80%80"]


@pytest.mark.parametrize("name", _BLANK)
def test_rest_a_name_of_only_whitespace_is_a_422_of_the_name(client: TestClient, name: str) -> None:
    """It is neither every warning nor no name: the `name` parameter is refused, as a point off the Earth is."""
    response = client.get(f"/api/alerts?name={name}")
    assert response.status_code == 422
    body = response.json()
    # the message names no field, as the other rules' do: `loc` does
    assert (
        body["detail"] == "name: Must not be only whitespace; give the name or warn cell id of an area, or leave it out"
    )
    (error,) = body["errors"]
    assert error["loc"] == ["query", "name"]
    assert error["type"] == "blank_name"


@pytest.mark.parametrize("name", ["", "%20Norderney%20"])
def test_rest_an_empty_name_is_none_and_a_padded_one_is_stripped(client: TestClient, name: str) -> None:
    """`?name=` is no filter (every warning), as it was; the padding of a name is no part of it."""
    response = client.get(f"/api/alerts?name={name}")
    assert response.status_code == 200
    assert len(response.json()["alerts"]) == (1 if name else 3)


def test_rest_a_name_of_only_whitespace_beside_a_point_is_refused_too(client: TestClient) -> None:
    """The point does not make it a name."""
    assert client.get("/api/alerts?latitude=54.3&longitude=10.1&name=%20").status_code == 422


def test_the_mcp_tool_refuses_a_name_of_only_whitespace() -> None:
    """The tool is the REST route: the call is an error that names the name, and no answer of every warning."""
    result = _client_sees("alerts", {"name": "  "})
    assert result.is_error
    text = " ".join(getattr(block, "text", "") for block in result.content)
    assert "Must not be only whitespace" in text


def test_the_mcp_tool_answers_an_empty_name_as_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty argument is no filter, as it is for REST."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY)
    result = _client_sees("alerts", {"name": "", "format": "json"})
    assert not result.is_error, result.content
    assert len(result.structured_content["result"]["alerts"]) == 2


def test_the_place_parameters_are_in_the_contract(client: TestClient) -> None:
    """The OpenAPI document, and so every MCP tool generated from it, has them, and they are optional."""
    schema = client.get("/openapi.json").json()
    parameters = {p["name"]: p for p in schema["paths"]["/api/v1/alerts"]["get"]["parameters"]}
    for name in ("latitude", "longitude", "name"):
        assert parameters[name]["required"] is False
    operation = schema["paths"]["/api/v1/alerts"]["get"]
    assert "latitude" in operation["description"]
    assert "no-alerts-for-place" in operation["description"]


def test_the_mcp_tool_takes_the_place() -> None:
    """`alerts` of the MCP server has the three parameters in its schema and says to pass them."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def read() -> object:
        tools = await build_mcp_server(restapi.app).list_tools()
        return next(tool for tool in tools if tool.name == "alerts")

    tool = asyncio.run(read())
    assert {"latitude", "longitude", "name"} <= set(tool.parameters["properties"])  # ty: ignore[unresolved-attribute]
    assert "pass" in tool.description  # ty: ignore[unresolved-attribute]


def test_cli_a_point(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--latitude` and `--longitude` keep the warnings that contain the point."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY, CAP_COMMUNITY_SEA)
    result = CliRunner().invoke(cli, ["alerts", "--latitude=54.3233", "--longitude=10.1228"])
    assert result.exit_code == 0, result.output
    (alert,) = json.loads(result.output)["alerts"]
    assert "Stadt Kiel" in alert["area_names"]


def test_cli_a_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--name` keeps the warnings with an area of that name."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY, CAP_COMMUNITY_SEA)
    result = CliRunner().invoke(cli, ["alerts", "--name=Norderney", "--format=csv"])
    assert result.exit_code == 0, result.output
    assert "Stadt Norderney" in result.output
    assert "Stadt Kiel" not in result.output


@pytest.mark.parametrize("name", ["  ", " ", "\t", "\u00a0"])
def test_cli_a_name_of_only_whitespace_is_a_usage_error_of_the_name(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Exit 2 naming `--name`, before the snapshot is fetched, and never the timestamp's fault."""
    served = []
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.alerts.api.download_file", lambda *args, **_kwargs: served.append(args)
    )
    result = CliRunner().invoke(cli, ["alerts", "--name", name])
    assert result.exit_code == 2
    assert "--name" in result.output
    assert "Invalid value for --name: must not be only whitespace;" in result.output
    assert "--timestamp" not in result.output
    assert served == []


def test_cli_an_empty_name_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--name=` is no filter, as `?name=` is."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL, CAP_COMMUNITY_NORDERNEY)
    result = CliRunner().invoke(cli, ["alerts", "--name="])
    assert result.exit_code == 0, result.output
    assert len(json.loads(result.output)["alerts"]) == 2


def test_cli_a_place_without_a_warning_says_so_in_its_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer for Munich is an empty list and the warning that says why, exit 0."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL)
    result = CliRunner().invoke(cli, ["alerts", "--latitude=48.1351", "--longitude=11.582"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["alerts"] == []
    assert [w["code"] for w in data["metadata"]["warnings"]] == ["no-alerts-for-place"]


def test_cli_half_a_point_is_a_usage_error() -> None:
    """A latitude without a longitude is the command line's to fix: exit 2, naming both."""
    result = CliRunner().invoke(cli, ["alerts", "--latitude=54.3"])
    assert result.exit_code == 2
    assert "--latitude and --longitude" in result.output


def test_cli_a_point_off_the_earth_is_a_usage_error() -> None:
    """The latitude is bounded by click, as it is by the REST API."""
    result = CliRunner().invoke(cli, ["alerts", "--latitude=91", "--longitude=10"])
    assert result.exit_code == 2


@pytest.mark.parametrize("point", [["--latitude=nan", "--longitude=10"], ["--latitude=54", "--longitude=nan"]])
def test_cli_a_coordinate_that_is_not_a_number_is_blamed_on_the_point_and_not_the_timestamp(point: list[str]) -> None:
    """Click lets NaN through its range; it is no place on Earth, and the error names the point's options."""
    result = CliRunner().invoke(cli, ["alerts", *point])
    assert result.exit_code == 2
    assert "--latitude/--longitude" in result.output
    assert "--timestamp" not in result.output


def test_cli_help_names_the_place_options() -> None:
    """`alerts --help` lists them with an example."""
    output = CliRunner().invoke(cli, ["alerts", "--help"]).output
    for option in ("--latitude", "--longitude", "--name"):
        assert option in output


@pytest.mark.parametrize("params", [{}, KIEL, {"name": "Kiel"}, MUNICH])
def test_rest_the_date_of_the_data_is_that_of_the_whole_snapshot(client: TestClient, params: dict) -> None:
    """With a match, with none and without a place, `data_updated_at` is the newest `sent` of the snapshot (08:44)."""
    data = client.get("/api/alerts", params=params).json()
    assert data["metadata"]["data_updated_at"] == "2026-11-12T08:44:00.000000+00:00"
    csv = client.get("/api/alerts", params={**params, "format": "csv"})
    assert csv.headers["x-wetterdienst-data-updated-at"] == "2026-11-12T08:44:00.000000+00:00"


def _wetterdienst_log(caplog: pytest.LogCaptureFixture) -> str:
    """Everything the library's loggers wrote, formatted as a handler would write it, with the traceback."""
    return "\n".join(
        f"{record.name} {record.getMessage()} {record.exc_text or ''} {record.__dict__.get('response_warning', '')}"
        for record in caplog.records
        if record.name.startswith("wetterdienst")
    )


# what the point of a request is written as, however it is formatted: no log line of the library holds it
_POINT_TEXTS = ["48.1351", "11.582", "48.14", "54.3233", "10.1228", "53.9", "latitude", "longitude"]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param(MUNICH, id="point"),
        pytest.param({**MUNICH, "name": "Munich"}, id="point-and-name"),
        pytest.param({"latitude": 53.9, "longitude": 7.0}, id="point-at-sea"),
        pytest.param(KIEL, id="point-with-a-warning"),
    ],
)
def test_rest_the_point_of_a_request_is_in_no_log_line_and_in_the_answer(
    client: TestClient, caplog: pytest.LogCaptureFixture, params: dict
) -> None:
    """The point is the requester's location: the answer may say it back, the server's log does not (CodeQL 47)."""
    caplog.set_level(logging.DEBUG)
    response = client.get("/api/alerts", params=params)
    assert response.status_code == 200
    logged = _wetterdienst_log(caplog)
    assert logged
    for text in _POINT_TEXTS:
        assert text not in logged
    if not response.json()["alerts"]:
        # the answer has the full text, with the point, and the log a fixed one without it
        assert str(params["latitude"]) in _message(response.json())
        assert "no-alerts-for-place" in {getattr(r, "response_warning", None) for r in caplog.records}
        assert "no warning of the snapshot is for the requested place" in logged


def test_the_point_of_the_python_request_is_in_no_log_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The same for the library as a library: the request, its warning and the log it writes."""
    from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest  # noqa: PLC0415
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL)
    caplog.set_level(logging.DEBUG)
    begin_response()
    DwdWeatherAlertRequest(latitude=48.1351, longitude=11.582, name="Munich").query()
    for text in ("48.1351", "11.582"):
        assert text not in _wetterdienst_log(caplog)
        assert text in recorded_warnings()[0]["message"]


def test_cli_the_point_of_a_request_is_in_no_log_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The command line prints the answer, with the response warning, to its requester and logs nothing of the point."""
    serve_snapshot(monkeypatch, CAP_COMMUNITY_KIEL)
    caplog.set_level(logging.DEBUG)
    result = CliRunner().invoke(cli, ["alerts", "--latitude=48.1351", "--longitude=11.582"])
    assert result.exit_code == 0, result.output
    assert "48.1351" in result.output  # the answer's warning, which is the requester's own
    logged = _wetterdienst_log(caplog)
    for text in ("48.1351", "11.582"):
        assert text not in logged


def test_a_message_recorded_for_the_answer_is_not_logged() -> None:
    """`record_response_warning` writes no line: the recorded text reaches no logger."""
    from wetterdienst.util.response_warnings import (  # noqa: PLC0415
        begin_response,
        record_response_warning,
        recorded_warnings,
    )

    class Handler(logging.Handler):
        def __init__(self) -> None:
            super().__init__(logging.DEBUG)
            self.records: list[logging.LogRecord] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.records.append(record)

    handler = Handler()
    logging.getLogger().addHandler(handler)
    try:
        begin_response()
        record_response_warning("some-code", "the point 1.5, 2.5")
    finally:
        logging.getLogger().removeHandler(handler)
    assert handler.records == []
    assert recorded_warnings() == [{"code": "some-code", "message": "the point 1.5, 2.5"}]


def _message(response_json: dict) -> str:
    (warning,) = response_json["metadata"]["warnings"]
    assert warning["code"] == "no-alerts-for-place"
    return warning["message"]


def test_rest_a_point_and_a_name_of_two_warnings_are_counted_each(client: TestClient) -> None:
    """The point of Kiel is in one warning and Norderney is in another: none has both, and the message counts each."""
    response = client.get("/api/alerts", params={**KIEL, "name": "Norderney"})
    assert response.status_code == 200
    data = response.json()
    assert data["alerts"] == []
    assert "1 warning contains the point and 1 warning lists the name, but none does both" in _message(data)


def test_rest_a_point_at_sea_is_told_of_the_warnings_without_a_polygon(client: TestClient) -> None:
    """53.9 N 7.0 E is in the North Sea, where the community product has a warning with no polygon."""
    data = client.get("/api/alerts", params={"latitude": 53.9, "longitude": 7.0}).json()
    assert data["alerts"] == []
    message = _message(data)
    assert "have no polygon (the sea)" in message
    assert "ask for them by name, or with granularity=district" in message


def test_rest_a_name_at_sea_finds_what_a_point_does_not(client: TestClient) -> None:
    """The name of the sea area is found, so no warning is told."""
    data = client.get("/api/alerts", params={"name": "Ostfriesische Küste"}).json()
    assert len(data["alerts"]) == 1
    assert data["metadata"]["warnings"] == []


@pytest.mark.parametrize("params", [MUNICH, {"name": "Munich"}, {**MUNICH, "name": "Munich"}])
def test_rest_a_place_in_an_empty_snapshot_is_a_true_all_clear(monkeypatch: pytest.MonkeyPatch, params: dict) -> None:
    """No warning is in force anywhere: told so, for a point, a name and both, and the header of a CSV has the code."""
    serve_snapshot(monkeypatch)
    api = TestClient(restapi.app)
    data = api.get("/api/alerts", params=params).json()
    assert _message(data).startswith("No warning is in force anywhere (the snapshot holds none)")
    assert "spelling" not in _message(data)
    csv = api.get("/api/alerts", params={**params, "format": "csv"})
    assert csv.headers["x-wetterdienst-warnings"] == "no-alerts-for-place"
