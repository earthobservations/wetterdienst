# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A request for a network removed with the river gauges is refused, and told where the data is now (GH-5282)."""

from __future__ import annotations

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst import Wetterdienst
from wetterdienst.exceptions import ApiNotFoundError
from wetterdienst.options import Options
from wetterdienst.ui.cli import cli
from wetterdienst.ui.restapi import app

REMOVED = [
    ("wsv", "pegel", "de_pegelonline"),
    ("ea", "hydrology", "uk_ea"),
    ("eaufrance", "hubeau", "fr_hubeau"),
    ("imgw", "hydrology", "pl_imgw"),
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Serve the REST API in process."""
    return TestClient(app)


def _told(text: str, retriever: str) -> None:
    assert "was removed in 0.212.0" in text, text
    assert "RivRetrieve" in text, text
    assert retriever in text, text


@pytest.mark.parametrize(("provider", "network", "retriever"), REMOVED)
def test_python_says_what_became_of_the_network(provider: str, network: str, retriever: str) -> None:
    """Python refuses the network as an unknown one, whatever the case it is written in."""
    with pytest.raises(ApiNotFoundError) as refused:
        Wetterdienst.resolve(provider.upper(), network)
    _told(str(refused.value), retriever)


@pytest.mark.parametrize(
    ("provider", "retriever"), [("wsv", "de_pegelonline"), ("ea", "uk_ea"), ("eaufrance", "fr_hubeau")]
)
def test_a_provider_alone_says_it_too(client: TestClient, provider: str, retriever: str) -> None:
    """A provider whose one network went says the same, in Python and in the listing of the REST API."""
    with pytest.raises(ApiNotFoundError) as refused:
        Wetterdienst.get_network_names(provider)
    _told(str(refused.value), retriever)

    response = client.get("/api/v1/providers", params={"provider": provider})

    assert response.status_code == 404
    _told(response.json()["detail"], retriever)


@pytest.mark.parametrize(("provider", "network", "retriever"), REMOVED)
@pytest.mark.parametrize("route", ["coverage", "auth", "stations", "values", "history"])
def test_the_rest_api_says_it_as_for_an_unknown_network(
    client: TestClient, route: str, provider: str, network: str, retriever: str
) -> None:
    """Every route answers the 404 of an unknown network, with the message."""
    params = {"provider": provider, "network": network}
    if route in ("stations", "values", "history"):
        params["parameters"] = "daily/data"
    if route == "stations":
        params["all"] = "true"
    if route in ("values", "history"):
        params["stations"] = "1"

    response = client.get(f"/api/v1/{route}", params=params)

    assert response.status_code == 404, response.text
    assert response.json()["type"] == "urn:wetterdienst:problem:unknown-network"
    _told(response.json()["detail"], retriever)


@pytest.mark.parametrize(("provider", "network", "retriever"), REMOVED)
@pytest.mark.parametrize("command", [["coverage"], ["auth"], ["stations", "--parameters=daily/data", "--all"]])
def test_the_command_line_says_it(command: list[str], provider: str, network: str, retriever: str) -> None:
    """The command line refuses it as a usage error, with the message."""
    result = CliRunner().invoke(cli, [*command, f"--provider={provider}", f"--network={network}"])

    assert result.exit_code == 2, result.output
    _told(result.output, retriever)


@pytest.mark.parametrize("tool", ["coverage", "stations"])
def test_the_mcp_tool_says_it(tool: str) -> None:
    """A tool of the MCP server answers an error with the message."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    arguments = {"provider": "wsv", "network": "pegel"}
    if tool == "stations":
        arguments |= {"parameters": "daily/data", "all": True}

    async def call() -> str:
        async with Client(build_mcp_server(app)) as mcp:
            result = await mcp.call_tool(tool, arguments, raise_on_error=False)
            assert result.is_error
            return result.content[0].text

    _told(asyncio.run(call()), "de_pegelonline")


@pytest.mark.parametrize(("network", "retriever"), [("pegel", "de_pegelonline"), ("hubeau", "fr_hubeau")])
def test_the_search_by_id_says_it_for_a_network_named_alone(client: TestClient, network: str, retriever: str) -> None:
    """A network name only a removed provider had says so where no provider is named."""
    response = client.get("/api/v1/station-ids", params={"network": network, "wmo_id": "10147"})

    _told(response.json()["detail"], retriever)


def test_a_network_that_stays_is_refused_as_before() -> None:
    """A network a remaining provider never had is not told as removed."""
    with pytest.raises(ApiNotFoundError) as refused:
        Wetterdienst.resolve("imgw", "nowhere")
    assert "removed" not in str(refused.value)


def test_a_unit_target_of_a_removed_unit_type_is_left_out() -> None:
    """The web app of the last release names every unit type it knows in each request, the removed ones among them."""
    options = Options(unit_targets={"turbidity": "x", "volume": "y", "speed": "knots"})

    assert options.unit_targets == {"speed": "knots"}
