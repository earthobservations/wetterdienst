# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which networks have a parameter, as `glossary` says it for the parameter asked for by its whole name (GH-4875).

Offline: the networks are the metadata of the registry, so nothing is stood in for and nothing is downloaded. The
answer is held to a walk of the metadata, over REST, the command line, Python and MCP.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import glossary, parse
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.api import Wetterdienst
from wetterdienst.ui.cli import cli
from wetterdienst.ui.core import get_glossary, get_glossary_compact
from wetterdienst.ui.restapi import app
from wetterdienst.util.response_warnings import fresh_response, recorded_warnings

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


def _walked(parameter: str) -> dict[tuple[str, str], set[str]]:
    """Give the resolutions of each network whose metadata has `parameter`, read without the code under test."""
    found: dict[tuple[str, str], set[str]] = {}
    for provider, networks in Wetterdienst.registry.items():
        for network in networks:
            if Wetterdienst.is_standalone(provider, network):
                continue
            for resolution in Wetterdienst.resolve(provider, network).metadata:
                for dataset in resolution:
                    if parameter in [p.name for p in dataset]:
                        found.setdefault((provider, network), set()).add(resolution.name)
    return found


def _rest(**params: Any) -> dict[str, Any]:  # noqa: ANN401
    response = TestClient(app).get("/api/v1/glossary", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("parameter", ["snow_depth", "temperature_air_mean_2m"])
def test_the_entry_named_in_full_lists_every_network_that_has_it_once(parameter: str) -> None:
    """One row for a network, whatever the number of its datasets and resolutions that have the parameter."""
    entries = {entry["name"]: entry for entry in get_glossary(parameter=parameter.upper())}

    networks = entries[parameter]["networks"]
    keys = [(n["provider"], n["network"]) for n in networks]
    assert keys == sorted(set(keys))
    assert {key: set(n["resolutions"]) for key, n in zip(keys, networks, strict=True)} == _walked(parameter)
    assert all(len(n["resolutions"]) == len(set(n["resolutions"])) for n in networks)
    assert [name for name, entry in entries.items() if "networks" in entry] == [parameter]


def test_a_network_that_splits_a_parameter_over_resolutions_is_told_once_with_each() -> None:
    """The question of the issue, for snow depth: MeteoSwiss has it at three resolutions, in one row."""
    (networks,) = [e["networks"] for e in get_glossary(parameter="snow_depth") if e["name"] == "snow_depth"]

    (meteoswiss,) = [n for n in networks if n["provider"] == "meteoswiss"]
    assert meteoswiss == {
        "provider": "meteoswiss",
        "network": "observation",
        "resolutions": ["10_minutes", "hourly", "daily"],
    }


@pytest.mark.parametrize("limit", [-1, 0, 1, 3])
def test_limit_keeps_the_entry_named_in_full(limit: int) -> None:
    """Names that only hold the text stand before `snow_depth` in the table, and do not push it out."""
    entries = get_glossary(parameter="snow_depth", limit=limit)

    # a limit below 1, which only Python takes, answers one entry
    assert len(entries) == max(limit, 1)
    assert entries[-1]["name"] == "snow_depth"
    assert entries[-1]["networks"]


def test_a_long_or_breaking_name_is_shown_as_messages_show_one() -> None:
    """Cut with an ellipsis and no control character, so that the hint does not repeat what looks like the name."""
    longest = max((entry["name"] for entry in get_glossary()), key=len)

    (warning,) = _rest(parameter=longest + "x\n\x1b")["metadata"]["warnings"]

    assert "\u2026' in its name." in warning["message"]
    assert "\n" not in warning["message"]
    assert "\x1b" not in warning["message"]


@pytest.mark.parametrize("params", [{}, {"parameter": "radiation"}, {"unit_type": "temperature"}, {"limit": 3}])
def test_no_entry_lists_networks_unless_one_is_named_in_full(params: dict[str, Any]) -> None:
    """The full vocabulary and a search by a part of a name are as they were."""
    assert not any("networks" in entry for entry in _rest(**params)["parameters"])


def test_rest_compact_command_line_and_python_answer_the_same() -> None:
    """The JSON of the route, its compact text and the command line name the same networks."""
    document = _rest(parameter="snow_depth")["parameters"]
    assert document == get_glossary(parameter="snow_depth")

    text = TestClient(app).get("/api/v1/glossary", params={"parameter": "snow_depth", "format": "compact"}).text
    assert glossary(parse(text))["entries"] == document
    assert "## networks\n# parameter: snow_depth\nprovider,network,resolutions\n" in text
    assert get_glossary_compact(parameter="snow_depth") == text

    result = CliRunner().invoke(cli, ["glossary", "--parameter=snow_depth"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["parameters"] == document


def test_the_tool_names_the_networks_in_its_compact_text() -> None:
    """The MCP tool answers the text of the route, the table of networks in it."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> str:
        result = await build_mcp_server(app).call_tool("glossary", {"parameter": "snow_depth"})
        assert result.structured_content is not None
        return result.structured_content["result"]

    text = asyncio.run(call())

    assert glossary(parse(text))["entries"] == get_glossary(parameter="snow_depth")


def test_a_parameter_no_network_has_lists_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name that no network maps says so with an empty list and a table with no row, not by leaving it out."""
    monkeypatch.setattr(Wetterdienst, "registry", {})

    (entry,) = [e for e in get_glossary(parameter="snow_depth") if e["name"] == "snow_depth"]

    assert entry["networks"] == []
    text = get_glossary_compact(parameter="snow_depth")
    assert glossary(parse(text))["entries"] == get_glossary(parameter="snow_depth")


def test_a_network_that_cannot_be_imported_is_left_out_and_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning names the module that is missing, and none of the paths the error's text has."""
    resolve = Wetterdienst.resolve

    def broken(provider: str, network: str) -> Any:  # noqa: ANN401
        if (provider, network) == ("dwd", "observation"):
            msg = "No module named 'h5py' in /srv/secret"
            raise ModuleNotFoundError(msg, name="h5py")
        return resolve(provider, network)

    monkeypatch.setattr(Wetterdienst, "resolve", broken)

    answer = _rest(parameter="snow_depth")

    (entry,) = [e for e in answer["parameters"] if e["name"] == "snow_depth"]
    assert ("dwd", "observation") not in [(n["provider"], n["network"]) for n in entry["networks"]]
    (warning,) = answer["metadata"]["warnings"]
    assert warning["code"] == "network-not-importable"
    assert warning["message"].endswith("cannot be imported on this server: the module 'h5py' is missing")


def test_a_name_no_parameter_has_is_told_with_a_hint() -> None:
    """An answer of no entry says why, with the closest name, and names the glossary as where the names are."""
    answer = _rest(parameter="snow_debth")

    assert answer["parameters"] == []
    (warning,) = answer["metadata"]["warnings"]
    assert warning["code"] == "unknown-parameter"
    assert "Did you mean 'snow_depth'?" in warning["message"]
    # no network was asked about, so `coverage`, which lists one network's names, is not named
    assert "`coverage`" not in warning["message"]


def test_the_command_line_tells_the_unknown_name_once(caplog: pytest.LogCaptureFixture) -> None:
    """One line with the hint and no second one that nothing matched, and the answer on stdout stays JSON."""
    result = CliRunner().invoke(cli, ["glossary", "--parameter=snow_debth"])

    assert result.exit_code == 0
    told = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert [message.split(" in its name")[0] for message in told] == ["No parameter has 'snow_debth'"]
    assert json.loads(result.stdout)["parameters"] == []


@pytest.mark.parametrize(
    "params", [{"parameter": "snow_depth", "unit_type": "temperature"}, {"unit_type": "temperature"}]
)
def test_a_filter_that_leaves_a_known_name_out_is_no_unknown_name(params: dict[str, Any]) -> None:
    """The name is one; that no entry of the quantity has it is an empty answer and no more."""
    with fresh_response():
        get_glossary(**params)

        assert not recorded_warnings()
