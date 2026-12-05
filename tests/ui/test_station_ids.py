# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The search for a WMO, WIGOS or ICAO id on the REST API, as an MCP tool and on the command line (GH-4075).

The station lists are rows of the test's own (`tests/core/station_search_stubs.py`), so the route, the tool and the
command go through the real core function, the real declarations and the real renderers, and the three surfaces are
held to answer alike. What the core does with the ids is `tests/core/test_station_search.py`'s.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.core.station_search_stubs import KEYED, serve, station
from wetterdienst import Wetterdienst, exceptions
from wetterdienst.core.station_search import COLUMNS
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

if TYPE_CHECKING:
    from fastmcp.tools import ToolResult

#: the networks of DWD that declare a list, and every network of a provider that has none (GH-4319)
DWD_LISTS = {"dwd/observation", "dwd/derived", "dwd/mosmix", "dwd/dmo", "dwd/poi"}

#: Hamburg as three providers list it: the code at DWD's forecasts only, the number at all of them
HAMBURG = {
    "dwd/observation": [station("01975", "Hamburg-Fuhlsbüttel", wmo_id="10147")],
    "dwd/mosmix": [station("10147", "HAMBURG-FU.", wmo_id="10147", icao_id="EDDH")],
    "noaa/ghcn": [station("GM000010147", "HAMBURG FUHLSBUETTEL", wmo_id="10147")],
}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Give the client of the REST app, which answers an unhandled exception with its 500, over the stub lists."""
    serve(monkeypatch, HAMBURG)
    return TestClient(restapi.app, raise_server_exceptions=False)


# --- REST ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("prefix", ["/api/v1", "/api"])
def test_rest_a_wmo_number_is_the_rows_and_the_block_under_both_prefixes(client: TestClient, prefix: str) -> None:
    """The stations of every network that lists the number, and the block that says where they come from."""
    response = client.get(f"{prefix}/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 200, response.text
    data = response.json()
    assert list(data) == ["metadata", "stations"]
    assert [(row["provider"], row["network"], row["station_id"]) for row in data["stations"]] == [
        ("dwd", "mosmix", "10147"),
        ("dwd", "observation", "01975"),
        ("noaa", "ghcn", "GM000010147"),
    ]
    assert list(data["stations"][0]) == COLUMNS
    assert {row["matched_by"] for row in data["stations"]} == {"wmo_id"}
    assert {row["match"] for row in data["stations"]} == {"direct"}


def test_rest_the_block_has_the_licence_of_each_provider_in_the_answer_and_every_network_asked(
    client: TestClient,
) -> None:
    """No one `provider`: a list of them, those with a station in the answer, and `searched` of every network."""
    metadata = client.get("/api/station-ids", params={"icao_id": "eddh"}).json()["metadata"]

    assert "provider" not in metadata
    assert [provider["provider"] for provider in metadata["providers"]] == ["dwd", "noaa"]
    dwd = metadata["providers"][0]
    assert dwd["license"]["spdx_id"] == "CC-BY-4.0"
    assert dwd["attribution"] == "Source: Deutscher Wetterdienst"
    assert metadata["request"] == {
        "wmo_id": [],
        "wigos_id": [],
        "icao_id": ["EDDH"],
        "provider": None,
        "network": None,
        "also_searched": {"wmo_id": ["10147"], "wigos_id": ["0-20000-0-10147"]},
    }
    assert metadata["counts"] == {
        "stations": 3,
        "stations_matched": 3,
        "providers": 2,
        "networks_searched": 18,
        "networks_answered": 18,
    }
    assert len(metadata["searched"]) == 18
    assert metadata["searched"][0] == {
        "provider": "aemet",
        "network": "observation",
        "resolution": "daily",
        "dataset": "data",
        "ids": ["wmo_id"],
        "status": "searched",
        "stations_with_ids": 0,
        "message": None,
    }
    assert metadata["warnings"] == []
    assert "selected from the station list each provider publishes" in metadata["processing_note"]
    assert metadata["api_version"] == "1"


def test_rest_csv_is_the_table_with_the_block_in_the_headers(client: TestClient) -> None:
    """The rows alone, and the providers' licences and credit lines, the note and the count in the headers."""
    response = client.get("/api/station-ids", params={"wmo_id": "10147", "format": "csv"})

    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert list(rows[0]) == COLUMNS
    assert [row["station_id"] for row in rows] == ["10147", "01975", "GM000010147"]
    assert response.headers["X-Wetterdienst-Stations"] == "3"
    providers = unquote(response.headers["X-Wetterdienst-Provider"])
    assert providers.startswith("German Weather Service, National Oceanic")
    # the licences and the credit lines as the headers of every other answer write them, one entry for each provider
    labels = [
        (terms.license.spdx_id or terms.license.name)
        for terms in (
            Wetterdienst.resolve("dwd", "observation").metadata,
            Wetterdienst.resolve("noaa", "ghcn").metadata,
        )
        if terms.license
    ]
    assert unquote(response.headers["X-Wetterdienst-License"]) == ", ".join(dict.fromkeys(labels))
    assert unquote(response.headers["X-Wetterdienst-License"]).startswith("CC-BY-4.0")
    credits_ = [
        terms.attribution
        for terms in (
            Wetterdienst.resolve("dwd", "observation").metadata,
            Wetterdienst.resolve("noaa", "ghcn").metadata,
        )
        if terms.attribution
    ]
    assert unquote(response.headers["X-Wetterdienst-Attribution"]) == "; ".join(dict.fromkeys(credits_))
    assert 'rel="license"' in response.headers["Link"]
    assert "Processed by wetterdienst" in unquote(response.headers["X-Wetterdienst-Processing"])
    assert "X-Wetterdienst-Warnings" not in response.headers


def test_rest_pretty_indents(client: TestClient) -> None:
    """`pretty` is the 4 spaces of every other route."""
    compact = client.get("/api/station-ids", params={"wmo_id": "10147"}).text
    pretty = client.get("/api/station-ids", params={"wmo_id": "10147", "pretty": "true"}).text

    assert "\n" not in compact
    assert pretty.startswith('{\n    "metadata"')


def test_rest_a_list_of_ids_is_comma_separated_and_read_in_the_notation_of_the_column(client: TestClient) -> None:
    """`1001` is `01001`, `eddh` is `EDDH`, and each kind of id may be given beside another."""
    response = client.get("/api/station-ids", params={"wmo_id": "10147,1001", "icao_id": "eddh,edxx"})

    assert response.status_code == 200
    assert response.json()["metadata"]["request"]["wmo_id"] == ["10147", "01001"]
    assert response.json()["metadata"]["request"]["icao_id"] == ["EDDH", "EDXX"]


def test_rest_an_empty_answer_is_a_200(client: TestClient) -> None:
    """No listed station has the number: no rows, and every network is told as asked."""
    response = client.get("/api/station-ids", params={"wmo_id": "99999"})

    assert response.status_code == 200
    assert response.json()["stations"] == []
    assert response.json()["metadata"]["counts"]["stations"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"format": "json"},
        {"wmo_id": "abc"},
        {"wmo_id": "123456"},
        {"wigos_id": "10381"},
        {"icao_id": "EDD"},
        {"wmo_id": "10147", "format": "geojson"},
        {"wmo_id": "10147", "bogus": "x"},
        {"wmo_id": "10147", "providers": "dwd"},
    ],
)
def test_rest_a_request_that_is_not_one_is_refused_before_anything_is_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, params: dict[str, Any]
) -> None:
    """No id, an id that is none, a format the route has not, a parameter of another route: a 422 and no read."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        msg = "a refused request reached the search"
        raise AssertionError(msg)

    monkeypatch.setattr(restapi, "find_stations_by_id", refuse)

    response = client.get("/api/station-ids", params=params)

    assert response.status_code == 422, response.text
    assert response.headers["content-type"].startswith("application/problem+json")


def test_rest_a_request_with_no_id_names_the_three(client: TestClient) -> None:
    """The problem says which parameters to give."""
    response = client.get("/api/station-ids")

    assert "`wmo_id`, `wigos_id` and `icao_id`" in response.text


def test_rest_a_network_that_fails_is_a_warning_in_the_block_and_the_header(monkeypatch: pytest.MonkeyPatch) -> None:
    """The route answers with the others' rows (a 200), and says which network is missing and why."""
    serve(
        monkeypatch, {**HAMBURG, "dmi/observation": exceptions.NoInternetError("https://opendataapi.dmi.dk/ is down")}
    )
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 200
    assert len(response.json()["stations"]) == 3
    warnings = response.json()["metadata"]["warnings"]
    assert [w["code"] for w in warnings] == ["network-failed"]
    assert "dmi/observation" in warnings[0]["message"]
    assert response.headers["X-Wetterdienst-Warnings"] == "network-failed"
    dmi = next(n for n in response.json()["metadata"]["searched"] if n["provider"] == "dmi")
    assert (dmi["status"], dmi["stations_with_ids"]) == ("failed", None)
    assert response.json()["metadata"]["counts"]["networks_answered"] == 17


def test_rest_the_networks_that_need_a_key_are_named_and_no_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without credentials the three keyed networks are `not-configured`, and the answer is a 200."""
    serve(
        monkeypatch,
        {**HAMBURG, **{name: exceptions.CredentialMissingError(f"{name}: set WD_AUTH__X") for name in KEYED}},
    )
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 200
    metadata = response.json()["metadata"]
    assert {w["code"] for w in metadata["warnings"]} == {"network-not-configured"}
    assert [n["network"] for n in metadata["searched"] if n["status"] == "not-configured"] == [
        name.split("/")[1] for name in KEYED
    ]
    assert metadata["counts"]["networks_answered"] == 15


@pytest.mark.parametrize(
    ("error", "status"),
    [
        pytest.param(exceptions.ProviderRateLimitError("https://x/", "rate limited", 7), 503, id="rate-limit"),
        pytest.param(exceptions.RequestError("a request that is none"), 400, id="request-error"),
        pytest.param(ValueError("a defect"), 500, id="plain-value-error"),
    ],
)
def test_rest_a_failure_of_the_search_is_answered_by_the_hierarchy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, error: BaseException, status: int
) -> None:
    """A 429 of a provider is the 503 with `Retry-After`, never a warning; the rest is the status of its place."""

    def raising(**_kwargs: object) -> None:
        raise error

    monkeypatch.setattr(restapi, "find_stations_by_id", raising)

    response = client.get("/api/v1/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    if status == 503:
        assert "Retry-After" in response.headers


def test_rest_the_route_is_described_in_the_openapi_document(client: TestClient) -> None:
    """The ids are optional parameters, and the description says what is found, how, and how long it takes."""
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/station-ids"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}

    assert operation["tags"] == ["Stations"]
    assert set(parameters) == {"wmo_id", "wigos_id", "icao_id", "provider", "network", "format", "pretty"}
    assert not any(parameter["required"] for parameter in parameters.values())
    for text in ("0-20000-0-10381", "matched_by", "`match`", "about 9 s", "longer on a slow", "network-failed"):
        assert text in operation["description"]
    assert "/api/station-ids" not in schema["paths"]  # the alias is no part of the document
    assert "optional filters" in operation["description"]


@pytest.mark.parametrize(
    ("params", "networks"),
    [
        pytest.param({"provider": "dwd"}, DWD_LISTS, id="provider"),
        pytest.param({"provider": "dwd", "network": "mosmix"}, {"dwd/mosmix"}, id="provider-and-network"),
        pytest.param({"network": "ghcn"}, {"noaa/ghcn"}, id="network-alone"),
    ],
)
def test_rest_a_provider_and_a_network_are_filters_and_only_those_networks_are_asked(
    monkeypatch: pytest.MonkeyPatch, params: dict[str, str], networks: set[str]
) -> None:
    """The networks the stubs were asked for are counted, and `searched` and the rows are those of the filter."""
    asked = serve(monkeypatch, HAMBURG)

    response = TestClient(restapi.app).get("/api/v1/station-ids", params={"wmo_id": "10147", **params})

    assert response.status_code == 200, response.text
    data = response.json()
    assert set(asked) == networks
    assert len(asked) == len(networks)
    assert {f"{row['provider']}/{row['network']}" for row in data["metadata"]["searched"]} == networks
    assert data["metadata"]["counts"]["networks_searched"] == len(networks)
    assert {f"{row['provider']}/{row['network']}" for row in data["stations"]} <= networks


def test_rest_an_icao_code_is_resolved_whatever_the_filter_and_the_filters_are_echoed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`icao_id=EDDH provider=dwd network=observation` finds 01975, no empty answer of no such station (GH-4319)."""
    serve(monkeypatch, HAMBURG)
    client = TestClient(restapi.app)

    data = client.get(
        "/api/v1/station-ids", params={"icao_id": "EDDH", "provider": "dwd", "network": "observation"}
    ).json()
    noaa = client.get("/api/v1/station-ids", params={"icao_id": "EDDH", "provider": "noaa"}).json()
    nowhere = client.get(
        "/api/v1/station-ids", params={"icao_id": "EDDB", "provider": "dwd", "network": "observation"}
    ).json()

    assert [(row["station_id"], row["match"]) for row in data["stations"]] == [("01975", "equivalent")]
    assert data["metadata"]["request"]["provider"] == "dwd"
    assert data["metadata"]["request"]["network"] == "observation"
    assert [row["station_id"] for row in noaa["stations"]] == ["GM000010147"]
    assert noaa["metadata"]["request"]["network"] is None
    assert nowhere["stations"] == []


def test_rest_without_a_filter_every_network_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unchanged: the eighteen, and the rows of all three providers."""
    asked = serve(monkeypatch, HAMBURG)

    data = TestClient(restapi.app).get("/api/v1/station-ids", params={"wmo_id": "10147"}).json()

    assert len(asked) == 18
    assert len(data["stations"]) == 3


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"provider": "nope"}, id="unknown-provider"),
        pytest.param({"provider": "dwd", "network": "nope"}, id="unknown-network"),
        pytest.param({"provider": "imgw"}, id="provider-without-list"),
        pytest.param({"provider": "dwd", "network": "radar"}, id="standalone-network"),
    ],
)
def test_rest_a_provider_or_network_without_a_list_is_the_404_of_an_unknown_network(
    monkeypatch: pytest.MonkeyPatch, params: dict[str, str]
) -> None:
    """The problem of the other routes (`unknown-network`), which names the networks that can be searched."""
    asked = serve(monkeypatch, HAMBURG)

    response = TestClient(restapi.app).get("/api/v1/station-ids", params={"wmo_id": "10147", **params})

    assert response.status_code == 404, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"].endswith("unknown-network")
    assert "dwd/observation" in response.json()["detail"]
    assert "/api/providers" in response.json()["detail"]
    assert asked == []


# --- the MCP tool ----------------------------------------------------------------------------------------------------


def _tool_call(arguments: dict[str, Any]) -> ToolResult:
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> ToolResult:
        async with Client(build_mcp_server(restapi.app)) as session:
            return await session.call_tool("station_ids", arguments, raise_on_error=False)

    return asyncio.run(call())


def test_the_mcp_tool_says_what_it_finds_and_what_it_costs() -> None:
    """The title and annotations, the three optional ids, and the cold latency in the description."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def read() -> Any:  # noqa: ANN401
        tools = await build_mcp_server(restapi.app).list_tools()
        return next(tool for tool in tools if tool.name == "station_ids")

    tool = asyncio.run(read())

    assert tool.title == "Find a station by WMO, WIGOS or ICAO id"
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.open_world_hint is True
    assert {"wmo_id", "wigos_id", "icao_id", "provider", "network", "format"} == set(tool.parameters["properties"])
    assert tool.parameters.get("required", []) == []
    assert "about 9 s" in tool.description
    assert "longer on a slow" in tool.description
    assert "Do not repeat it" in tool.description
    assert "optional filters" in tool.description
    assert "takes no `provider`" not in tool.description
    assert len(tool.description) < 4096


@pytest.mark.parametrize(
    ("arguments", "networks"),
    [
        pytest.param({"provider": "dwd"}, DWD_LISTS, id="provider"),
        pytest.param({"provider": "dwd", "network": "observation"}, {"dwd/observation"}, id="provider-and-network"),
    ],
)
def test_the_mcp_tool_takes_a_provider_and_a_network_as_filters(
    monkeypatch: pytest.MonkeyPatch, arguments: dict[str, str], networks: set[str]
) -> None:
    """The call that 13 of 20 Haiku runs made (GH-4319) is answered, from the networks of the filter only."""
    asked = serve(monkeypatch, HAMBURG)

    result = _tool_call({"wmo_id": "10147", "format": "json", **arguments})

    assert not result.is_error, result.content
    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    assert set(asked) == networks
    assert len(asked) == len(networks)
    assert {row["station_id"] for row in data["stations"]} == ({"10147", "01975"} if len(networks) > 1 else {"01975"})


def test_the_mcp_tool_resolves_an_icao_code_whatever_the_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The call of the benchmark's models: `icao_id=EDDH provider=dwd` finds Hamburg, and so does a network of it."""
    serve(monkeypatch, HAMBURG)

    result = _tool_call({"icao_id": "EDDH", "provider": "dwd", "network": "observation", "format": "json"})
    nowhere = _tool_call({"icao_id": "EDDB", "provider": "dwd", "format": "json"})

    assert not result.is_error, result.content
    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    assert [row["station_id"] for row in data["stations"]] == ["01975"]
    assert data["metadata"]["request"]["provider"] == "dwd"
    assert not nowhere.is_error
    assert (nowhere.structured_content or {}).get("result", nowhere.structured_content)["stations"] == []


def test_the_mcp_tool_without_a_filter_asks_every_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unchanged."""
    asked = serve(monkeypatch, HAMBURG)

    result = _tool_call({"icao_id": "EDDH"})

    assert not result.is_error, result.content
    assert len(asked) == 18


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"provider": "nope"}, id="unknown-provider"),
        pytest.param({"provider": "imgw"}, id="provider-without-list"),
        pytest.param({"provider": "dwd", "network": "radar"}, id="standalone-network"),
    ],
)
def test_the_mcp_tool_refuses_a_provider_without_a_list_and_names_the_networks_that_have_one(
    monkeypatch: pytest.MonkeyPatch, arguments: dict[str, str]
) -> None:
    """The tool's error is the 404 of the route: the networks that can be searched, and nothing was read."""
    asked = serve(monkeypatch, HAMBURG)

    result = _tool_call({"wmo_id": "10381", **arguments})

    assert result.is_error
    text = result.content[0].text
    assert "dwd/observation" in text
    assert "are not arguments" not in text
    assert asked == []


def test_the_instructions_of_the_server_send_an_id_to_the_tool() -> None:
    """One line of the instructions says when to use `station_ids`."""
    from wetterdienst.ui.mcp import INSTRUCTIONS  # noqa: PLC0415

    line = next(line for line in INSTRUCTIONS.splitlines() if "`station_ids`" in line)
    assert "WMO, WIGOS or ICAO id" in line


def test_the_mcp_tool_answers_as_the_route_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows and the block, as the route's JSON (json asked: the tool's default is the compact text, GH-4622)."""
    serve(monkeypatch, HAMBURG)

    result = _tool_call({"icao_id": "EDDH", "format": "json"})

    assert not result.is_error, result.content
    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    assert [(row["station_id"], row["match"]) for row in data["stations"]] == [
        ("10147", "direct"),
        ("01975", "equivalent"),
        ("GM000010147", "equivalent"),
    ]
    assert data["metadata"]["providers"][0]["license"]["spdx_id"] == "CC-BY-4.0"


def test_the_mcp_tool_refuses_a_call_with_no_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """The refusal is the tool's error, with the reason."""
    serve(monkeypatch, HAMBURG)

    result = _tool_call({})

    assert result.is_error
    assert "wmo_id" in json.dumps([block.model_dump() for block in result.content])


# --- the command line ------------------------------------------------------------------------------------------------


def _invoke(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["station-ids", *args])


def test_cli_the_answer_is_the_one_of_the_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """The JSON the route answers: the block and the stations."""
    serve(monkeypatch, HAMBURG)

    result = _invoke("--icao-id=EDDH")

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert list(data) == ["metadata", "stations"]
    assert [row["station_id"] for row in data["stations"]] == ["10147", "01975", "GM000010147"]
    assert data["metadata"]["request"]["also_searched"]["wmo_id"] == ["10147"]
    assert data["metadata"]["providers"][1]["provider"] == "noaa"


def test_cli_csv_is_the_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows alone."""
    serve(monkeypatch, HAMBURG)

    result = _invoke("--wmo-id=10147", "--format=csv")

    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    assert result.exit_code == 0, result.output
    assert list(rows[0]) == COLUMNS
    assert [row["station_id"] for row in rows] == ["10147", "01975", "GM000010147"]


def test_cli_a_network_that_fails_is_a_warning_and_the_exit_code_is_0(monkeypatch: pytest.MonkeyPatch) -> None:
    """Told on stderr and in the block, as every partial answer is."""
    serve(
        monkeypatch, {**HAMBURG, "dmi/observation": exceptions.NoInternetError("https://opendataapi.dmi.dk/ is down")}
    )

    result = _invoke("--wmo-id=10147")

    assert result.exit_code == 0, result.output
    assert [w["code"] for w in json.loads(result.stdout)["metadata"]["warnings"]] == ["network-failed"]


@pytest.mark.parametrize(
    ("args", "networks"),
    [
        pytest.param(["--provider=dwd"], DWD_LISTS, id="provider"),
        pytest.param(["--provider=dwd", "--network=mosmix"], {"dwd/mosmix"}, id="provider-and-network"),
        pytest.param(["--network=ghcn"], {"noaa/ghcn"}, id="network-alone"),
    ],
)
def test_cli_a_provider_and_a_network_are_filters_and_only_those_networks_are_asked(
    monkeypatch: pytest.MonkeyPatch, args: list[str], networks: set[str]
) -> None:
    """The networks the stubs were asked for are counted, and the block says which were searched."""
    asked = serve(monkeypatch, HAMBURG)

    result = _invoke("--wmo-id=10147", *args)

    assert result.exit_code == 0, result.output
    assert set(asked) == networks
    assert len(asked) == len(networks)
    data = json.loads(result.stdout)
    assert {f"{row['provider']}/{row['network']}" for row in data["metadata"]["searched"]} == networks


def test_cli_an_icao_code_is_resolved_whatever_the_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--icao-id=EDDH --provider=dwd --network=observation` finds 01975; a code in no list is still empty."""
    serve(monkeypatch, HAMBURG)

    found = json.loads(_invoke("--icao-id=EDDH", "--provider=dwd", "--network=observation").stdout)
    noaa = json.loads(_invoke("--icao-id=EDDH", "--provider=noaa").stdout)
    nowhere = json.loads(_invoke("--icao-id=EDDB", "--provider=dwd").stdout)

    assert [(row["station_id"], row["match"]) for row in found["stations"]] == [("01975", "equivalent")]
    assert found["metadata"]["request"]["provider"] == "dwd"
    assert [row["station_id"] for row in noaa["stations"]] == ["GM000010147"]
    assert nowhere["stations"] == []


def test_cli_the_filters_complete_like_the_other_commands() -> None:
    """`--provider` and `--network` of `station-ids` have the shell completion of the other commands (GH-4319)."""
    from wetterdienst.ui.cli import _complete_network, _complete_provider  # noqa: PLC0415

    options = {param.name: param for param in cli.commands["station-ids"].params}

    assert options["provider"]._custom_shell_complete is _complete_provider  # noqa: SLF001
    assert options["network"]._custom_shell_complete is _complete_network  # noqa: SLF001


def test_cli_without_a_filter_every_network_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unchanged."""
    asked = serve(monkeypatch, HAMBURG)

    result = _invoke("--wmo-id=10147")

    assert result.exit_code == 0, result.output
    assert len(asked) == 18


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--provider=nope"], id="unknown-provider"),
        pytest.param(["--provider=dwd", "--network=nope"], id="unknown-network"),
        pytest.param(["--provider=imgw"], id="provider-without-list"),
        pytest.param(["--provider=dwd", "--network=radar"], id="standalone-network"),
    ],
)
def test_cli_a_provider_or_network_without_a_list_is_a_usage_error_that_names_the_ones_with_one(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    """Exit 2, as the other commands refuse a provider that does not exist, with the hint, and nothing was read."""
    asked = serve(monkeypatch, HAMBURG)

    result = _invoke("--wmo-id=10147", *args)

    assert result.exit_code == 2, result.output
    assert "dwd/observation" in result.output
    assert "wetterdienst providers" in result.output
    assert asked == []


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--format=csv"],
        ["--wmo-id=abc"],
        ["--wigos-id=10381"],
        ["--icao-id=EDD"],
        ["--wmo-id=10147", "--format=geojson"],
    ],
)
def test_cli_a_request_that_is_not_one_is_a_usage_error(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """No id, an id that is none, a format the command has not: exit 2, refused before any list is read."""
    asked = serve(monkeypatch, HAMBURG)

    result = _invoke(*args)

    assert result.exit_code == 2, result.output
    assert asked == []


def test_cli_a_network_that_answers_429_is_a_warning_and_the_others_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """One provider's 429 is no error (GH-4303): the rows of the others, and the warning in the block."""
    serve(monkeypatch, {**HAMBURG, "noaa/ghcn": exceptions.ProviderRateLimitError("https://x/", "rate limited", 7)})

    result = _invoke("--wmo-id=10147")

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert len(data["stations"]) == 2
    assert [w["code"] for w in data["metadata"]["warnings"]] == ["network-rate-limited"]


def test_cli_when_every_network_that_was_asked_is_rate_limited_it_is_an_error_and_no_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exit 1 and nothing on stdout, as for a 429 of a single request."""
    keyed = {name: exceptions.CredentialMissingError("set WD_AUTH__X") for name in KEYED}
    limits = {
        f"{provider}/{network}": exceptions.ProviderRateLimitError("https://x/", "rate limited", 7)
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network)
        and f"{provider}/{network}" not in KEYED
        and Wetterdienst.resolve(provider, network).metadata.station_id_list is not None
    }
    serve(monkeypatch, {**limits, **keyed})

    result = _invoke("--wmo-id=10147")

    assert result.exit_code == 1
    assert result.stdout == ""


# --- every network failed ---------------------------------------------------------------------------------------------


def _all_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    keyed = {name: exceptions.CredentialMissingError("set WD_AUTH__X") for name in KEYED}
    declared = [
        f"{provider}/{network}"
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network)
        and Wetterdienst.resolve(provider, network).metadata.station_id_list is not None
    ]
    failing = {
        name: exceptions.NoInternetError(f"https://{name}.example/ is down") for name in declared if name not in keyed
    }
    serve(monkeypatch, {**failing, **keyed})


@pytest.mark.parametrize("prefix", ["/api/v1", "/api"])
def test_rest_when_every_network_that_was_asked_fails_it_is_a_502(monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    """An outage is no `200` with no rows: the problem of an upstream failure."""
    _all_fail(monkeypatch)
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get(f"{prefix}/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 502, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "Retry-After" in response.headers
    assert response.json()["type"] == "urn:wetterdienst:problem:upstream-failed"
    # the problem does not repeat the provider's text, as for every upstream failure: the log and the error name them


def test_rest_an_icao_search_whose_every_icao_list_failed_is_a_502_whatever_the_others_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`icao_id=EDDH provider=noaa` with the lists that hold codes down is no `200` with no rows (GH-4598)."""
    icao_lists = {
        "dwd/mosmix": exceptions.NoInternetError("https://mosmix.example/ is down"),
        "dwd/dmo": exceptions.NoInternetError("https://dmo.example/ is down"),
        "dwd/poi": exceptions.NoInternetError("https://poi.example/ is down"),
        "fmi/observation": exceptions.NoInternetError("https://fmi.example/ is down"),
    }
    serve(monkeypatch, {**icao_lists, "noaa/ghcn": [station("GM000010147", wmo_id="10147")]})
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/v1/station-ids", params={"icao_id": "EDDH", "provider": "noaa"})

    assert response.status_code == 502, response.text
    assert response.json()["type"] == "urn:wetterdienst:problem:upstream-failed"
    assert "Retry-After" in response.headers

    # with a WMO number as well the other network answers, and the lists that failed are warnings
    response = client.get("/api/v1/station-ids", params={"icao_id": "EDDH", "wmo_id": "10147", "provider": "noaa"})

    assert response.status_code == 200, response.text
    assert [row["station_id"] for row in response.json()["stations"]] == ["GM000010147"]
    assert {w["code"] for w in response.json()["metadata"]["warnings"]} == {"network-failed"}


def test_rest_a_network_that_answers_429_is_a_warning_and_the_others_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """One provider's 429 is a 200 with the others' rows and a warning that names it and its wait (GH-4303)."""
    serve(
        monkeypatch,
        {
            **HAMBURG,
            "aemet/observation": exceptions.ProviderRateLimitError("https://aemet.example/", "rate limited", 42),
        },
    )
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/v1/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 200, response.text
    assert len(response.json()["stations"]) == 3
    metadata = response.json()["metadata"]
    (warning,) = metadata["warnings"]
    assert warning["code"] == "network-rate-limited"
    assert "aemet/observation" in warning["message"]
    assert "retry after 42 s" in warning["message"]
    assert response.headers["X-Wetterdienst-Warnings"] == "network-rate-limited"
    aemet = next(n for n in metadata["searched"] if n["provider"] == "aemet")
    assert (aemet["status"], aemet["stations_with_ids"]) == ("rate-limited", None)
    assert metadata["counts"]["networks_answered"] < metadata["counts"]["networks_searched"]


@pytest.mark.parametrize("prefix", ["/api/v1", "/api"])
def test_rest_when_every_network_that_was_asked_is_rate_limited_it_is_the_429_answer(
    monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    """As a 429 of a single request: the 503 of `upstream-quota-exhausted` with the longest `Retry-After`."""
    names = [
        f"{provider}/{network}"
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network)
        and Wetterdienst.resolve(provider, network).metadata.station_id_list is not None
    ]
    limits: dict[str, Any] = {
        name: exceptions.ProviderRateLimitError(f"https://{name}.example/", "rate limited", 10 + index)
        for index, name in enumerate(n for n in names if n not in KEYED)
    }
    keyed = {name: exceptions.CredentialMissingError(f"{name}: set WD_AUTH__X") for name in KEYED}
    serve(monkeypatch, {**limits, **keyed})
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get(f"{prefix}/station-ids", params={"wmo_id": "10147"})

    assert response.status_code == 503, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["Retry-After"] == str(10 + len(limits) - 1)
    assert response.json()["type"] == "urn:wetterdienst:problem:upstream-quota-exhausted"


def test_cli_when_every_network_that_was_asked_fails_it_is_an_error_and_no_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exit 1, as any upstream failure, and nothing on stdout."""
    _all_fail(monkeypatch)

    result = _invoke("--wmo-id=10147")

    assert result.exit_code == 1
    assert result.stdout == ""


# --- the budget of a tool's answer ------------------------------------------------------------------------------------

#: a station for each of 400 WMO numbers, with the long names of a list
MANY = [str(10000 + index) for index in range(400)]


def _many(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(
        monkeypatch,
        {
            "dwd/mosmix": [
                station(number, f"A STATION WITH A LONG NAME NUMBER {number}", wmo_id=number) for number in MANY
            ]
        },
    )


def _client_size(result: ToolResult) -> int:
    """Count the characters a client receives of a tool's answer, as `ui.budget` counts them."""
    assert result.structured_content is not None
    return len(json.dumps(result.structured_content, separators=(",", ":"), ensure_ascii=False))


def test_rest_an_answer_is_not_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a tool's answer is cut: the REST API answers every station."""
    _many(monkeypatch)
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/station-ids", params={"wmo_id": ",".join(MANY)})

    assert response.status_code == 200
    assert len(response.json()["stations"]) == len(MANY)
    assert len(response.text) > 40_000
    assert "answer-truncated" not in [w["code"] for w in response.json()["metadata"]["warnings"]]


def test_the_mcp_tool_cuts_a_long_answer_to_the_budget_with_a_note(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first stations that fit, and an `answer-truncated` warning that says how many there are and what to do."""
    _many(monkeypatch)

    result = _tool_call({"wmo_id": ",".join(MANY), "format": "json"})

    assert not result.is_error, result.content
    assert _client_size(result) <= 40_000
    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    kept = len(data["stations"])
    assert 0 < kept < len(MANY)
    assert [row["station_id"] for row in data["stations"]] == sorted(MANY)[:kept]
    (warning,) = [w for w in data["metadata"]["warnings"] if w["code"] == "answer-truncated"]
    assert f"the first {kept:,} of {len(MANY):,} stations are returned" in warning["message"]
    assert "fewer ids" in warning["message"]
    assert data["metadata"]["counts"]["stations"] == kept


def test_the_mcp_tool_cuts_a_csv_too_and_says_so_in_its_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CSV is cut by the characters the client receives, the note in the headers and so in the sentence."""
    _many(monkeypatch)

    result = _tool_call({"wmo_id": ",".join(MANY), "format": "csv"})

    assert not result.is_error, result.content
    assert _client_size(result) <= 40_000
    assert "answer-truncated" in json.dumps(result.structured_content)


def test_the_mcp_tool_leaves_a_short_answer_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """Within the budget nothing is cut and nothing is told."""
    serve(monkeypatch, HAMBURG)

    result = _tool_call({"wmo_id": "10147", "format": "json"})

    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    assert len(data["stations"]) == 3
    assert [w["code"] for w in data["metadata"]["warnings"]] == []


# --- how many stations the search found, whatever cut the answer (GH-4472) ------------------------------------------


def test_rest_the_counts_say_how_many_stations_were_found(client: TestClient) -> None:
    """Nothing is cut: three are listed and three were found, in the block and in the headers of a CSV."""
    answer = client.get("/api/station-ids", params={"wmo_id": "10147"}).json()
    assert answer["metadata"]["counts"]["stations"] == 3
    assert answer["metadata"]["counts"]["stations_matched"] == 3

    csv_answer = client.get("/api/station-ids", params={"wmo_id": "10147", "format": "csv"})
    assert csv_answer.headers["X-Wetterdienst-Stations-Matched"] == "3"


def test_rest_an_answer_that_is_not_cut_has_every_station_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """The REST API is never cut: 400 are listed and 400 were found."""
    _many(monkeypatch)
    client = TestClient(restapi.app, raise_server_exceptions=False)

    counts = client.get("/api/station-ids", params={"wmo_id": ",".join(MANY)}).json()["metadata"]["counts"]

    assert counts["stations"] == counts["stations_matched"] == len(MANY)


def test_the_mcp_tool_says_how_many_stations_were_found_when_it_cuts_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first stations that fit are listed, and the counts say that all 400 were found."""
    _many(monkeypatch)

    result = _tool_call({"wmo_id": ",".join(MANY), "format": "json"})

    assert result.structured_content is not None
    data = result.structured_content.get("result", result.structured_content)
    counts = data["metadata"]["counts"]
    assert 0 < counts["stations"] < len(MANY)
    assert counts["stations"] == len(data["stations"])
    assert counts["stations_matched"] == len(MANY)


def test_the_mcp_tool_says_how_many_stations_were_found_in_the_sentence_of_a_csv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A CSV has no block: the sentence and the `_meta` carry the number, for a cut answer and a whole one."""
    _many(monkeypatch)
    cut = _tool_call({"wmo_id": ",".join(MANY), "format": "csv"})
    serve(monkeypatch, HAMBURG)
    whole = _tool_call({"wmo_id": "10147", "format": "csv"})

    assert cut.structured_content is not None
    assert f" Stations matched: {len(MANY)}." in cut.structured_content["result"]
    assert whole.structured_content is not None
    assert " Stations matched: 3." in whole.structured_content["result"]
    assert whole.meta is not None
    assert whole.meta["wetterdienst"]["stations_matched"] == "3"


def test_a_cut_csv_says_how_many_stations_were_found_in_its_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CSV has no block: the headers carry the stations returned and the stations found."""
    from wetterdienst.ui.mcp import _mark_tool_requests  # noqa: PLC0415

    _many(monkeypatch)
    client = TestClient(_mark_tool_requests(restapi.app), raise_server_exceptions=False)

    response = client.get("/api/station-ids", params={"wmo_id": ",".join(MANY), "format": "csv"})

    assert 0 < int(response.headers["X-Wetterdienst-Stations"]) < len(MANY)
    assert response.headers["X-Wetterdienst-Stations-Matched"] == str(len(MANY))
