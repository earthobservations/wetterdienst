# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The refusal of an unknown parameter at a resolution with one dataset gives the whole `resolution/dataset/parameter`.

Part 4 of the understanding tests of GH-4417: at Geosphere and the EA (`daily/data/...`) 12 of 12 runs first wrote a
name that is not there, and 2 of the 12 refusals gave the whole corrected string; the others sent the model to
`coverage`. There the dataset is no choice, so what is wrong is the parameter, and what to write is all three parts
(GH-4575). Where a resolution has several datasets the caller chooses one and the bare name stays (`test_...`).

Offline: the names are refused from the metadata before anything is read, on every surface.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import InvalidParameterError
from wetterdienst.model.metadata import UNKNOWN_NAME_LIMIT, parse_parameters
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

#: provider, network, what a caller wrote, the string the refusal gives
CASES = [
    # the name of another statistic that is the only precipitation of the dataset
    ("geosphere", "observation", "daily/data/precipitation_sum", "daily/data/precipitation_amount"),
    # the start of a word
    ("geosphere", "observation", "daily/data/precip", "daily/data/precipitation_amount"),
    # a near spelling
    ("geosphere", "observation", "daily/data/precipitaton_amount", "daily/data/precipitation_amount"),
    # the source's own code, mistyped: the name to write is the parameter's own
    ("geosphere", "observation", "daily/data/rrr", "daily/data/precipitation_amount"),
    ("ea", "hydrology", "daily/data/discharge_mea", "daily/data/discharge_mean"),
]


def _refusal(provider: str, network: str, asked: str) -> str:
    with pytest.raises(InvalidParameterError) as raised:
        parse_parameters(asked, Wetterdienst.resolve(provider, network).metadata)
    return str(raised.value)


def _hint(text: str) -> str | None:
    found = re.search(r"Did you mean ((?:'[^']+'(?: or )?)+)\?", text)
    return found.group(1) if found else None


@pytest.mark.parametrize(("provider", "network", "asked", "whole"), CASES)
def test_the_library_gives_the_whole_string(provider: str, network: str, asked: str, whole: str) -> None:
    """The first string of the hint is a request that resolves."""
    text = _refusal(provider, network, asked)
    hint = _hint(text)
    assert hint, text
    first = hint.split(" or ")[0].strip("'")
    assert first == whole
    assert len(text) < UNKNOWN_NAME_LIMIT
    metadata = Wetterdienst.resolve(provider, network).metadata
    assert [parameter.name for parameter in parse_parameters(first, metadata)] == [whole.rsplit("/", 1)[1]]


def test_old_and_new_text_of_the_refusal_at_geosphere() -> None:
    """The names are listed after the whole string as before, closest first."""
    assert _refusal("geosphere", "observation", "daily/data/precipitation_sum").startswith(
        "daily/data/precipitation_sum not found in GeosphereObservationMetadata: 'precipitation_sum'. "
        "Did you mean 'daily/data/precipitation_amount'? "
        "Closest parameters (source code in brackets): precipitation_amount (rr), "
    )


def test_a_rename_keeps_its_text_and_is_followed_by_the_whole_string() -> None:
    """The rename texts are read by clients: `It was renamed to ...` is as it was, the whole string comes after."""
    text = _refusal("geosphere", "observation", "daily/data/temperature_air_mean_2m")
    assert (
        "'temperature_air_mean_2m'. It was renamed to 'temperature_air_mean_minmax_2m' in this dataset. "
        "Write 'daily/data/temperature_air_mean_minmax_2m'. Closest parameters"
    ) in text


def test_several_close_names_are_offered_together_and_a_lone_best_one_is_not_padded() -> None:
    """`discharge` is as near to the maximum as to the minimum: both are offered. A typo of the mean has one answer."""
    text = _refusal("ea", "hydrology", "daily/data/discharge")
    assert _hint(text) == "'daily/data/discharge_max' or 'daily/data/discharge_min'"
    text = _refusal("smhi", "observation", "daily/data/temprature_air_mean_2m")
    assert _hint(text) == "'daily/data/temperature_air_mean_2m'"


def test_none_close_gives_no_guess_and_says_how_to_write_a_name() -> None:
    """`flow` is a synonym of nothing the metadata knows: no string is guessed, the names and the form are told."""
    text = _refusal("ea", "hydrology", "daily/data/flow")
    assert "Did you mean" not in text
    assert (
        "'flow'. Write 'daily/data/<name>'. Available parameters (source code in brackets): discharge_mean "
        "(flow-m-86400), "
    ) in text
    # a name of a group (`wind_...` is two parameters) is not guessed either
    text = _refusal("geosphere", "observation", "daily/data/wind_foo")
    assert "Did you mean" not in text
    assert "Write 'daily/data/<name>'." in text


def test_a_name_of_no_quantity_the_dataset_has_is_refused_without_a_guess() -> None:
    """No name of the dataset is of the quantity of `foo_bar`: the list is the answer, and nothing breaks on it."""
    text = _refusal("ea", "hydrology", "daily/data/foo_bar")
    assert "Did you mean" not in text
    assert "'foo_bar'. Write 'daily/data/<name>'. Available parameters" in text


def test_a_resolution_with_several_datasets_keeps_the_bare_name() -> None:
    """At DWD `daily` has several datasets: the caller chooses one, so the hint and the list are as they were."""
    text = _refusal("dwd", "observation", "daily/kl/temperature_air_mean_2")
    assert "Did you mean 'temperature_air_mean_2m'? Available parameters (source code in brackets): " in text
    assert "Write '" not in text
    text = _refusal("dwd", "observation", "daily/climate_summary/precipitaton_height")
    assert "Did you mean" not in text
    assert "Write '" not in text
    text = _refusal("dwd", "observation", "daily/kl/precipitation_height")
    assert "'precipitation_height'. It was renamed to 'precipitation_amount'. Available parameters" in text


def test_the_request_tells_the_whole_string_in_the_same_words() -> None:
    """`Request(parameters=...)` raises the text of the library, with the hint to pass `on_unknown` after it."""
    request = Wetterdienst.resolve("geosphere", "observation")
    with pytest.raises(InvalidParameterError) as raised:
        request(parameters=["daily/data/precipitation_sum"])
    assert "Did you mean 'daily/data/precipitation_amount'?" in str(raised.value)


def test_several_unknown_names_at_one_resolution_stay_under_the_limit() -> None:
    """Each problem says how to write a name; the limit of a tool error is still held, where the names are cut first."""
    asked = [f"daily/data/zzz{n}" for n in range(8)] + ["daily/data/precipitation_sum"]
    text = _refusal("geosphere", "observation", asked)  # ty: ignore[invalid-argument-type]
    assert len(text) + len(". Pass on_unknown='warn' to skip these and read the others.") <= UNKNOWN_NAME_LIMIT
    assert "daily/data/precipitation_amount" in text


#: provider, network, a parameter that is not there, and what the refusal says of it on every surface
SURFACES = [
    pytest.param(
        "geosphere",
        "observation",
        "daily/data/precipitation_sum",
        "Did you mean 'daily/data/precipitation_amount'?",
        id="geosphere-hint",
    ),
    pytest.param(
        "ea", "hydrology", "daily/data/discharge", "Did you mean 'daily/data/discharge_max' or ", id="ea-hint"
    ),
    pytest.param("ea", "hydrology", "daily/data/flow", "Write 'daily/data/<name>'.", id="ea-form"),
    pytest.param("geosphere", "observation", "daily/data/zzz", "Write 'daily/data/<name>'.", id="geosphere-form"),
]


@pytest.mark.parametrize(("provider", "network", "asked", "says"), SURFACES)
@pytest.mark.parametrize("endpoint", ["/api/values", "/api/stations"])
def test_rest_answers_400_with_the_text_of_the_library(
    endpoint: str, provider: str, network: str, asked: str, says: str
) -> None:
    """The status and the error class are as they were: a 400 whose `detail` is the library's text."""
    params = {"provider": provider, "network": network, "parameters": asked}
    params |= {"stations": "1"} if endpoint == "/api/values" else {"all": "true"}
    response = TestClient(restapi.app, raise_server_exceptions=False).get(endpoint, params=params)
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail == _refusal(provider, network, asked)
    assert says in detail


@pytest.mark.parametrize(("provider", "network", "asked", "says"), SURFACES)
def test_cli_is_a_usage_error_with_the_text_of_the_library(provider: str, network: str, asked: str, says: str) -> None:
    """The exit code is that of a usage error, as for every refusal of a parameter."""
    result = CliRunner().invoke(
        cli,
        ["values", f"--provider={provider}", f"--network={network}", f"--parameters={asked}", "--stations=1"],
    )
    assert result.exit_code == 2, result.output
    assert says in " ".join(result.output.split())


def _tool_error(tool: str, arguments: dict[str, Any]) -> str:
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> str:
        async with Client(build_mcp_server(restapi.app)) as client:
            with pytest.raises(ToolError) as error:
                await client.call_tool(tool, arguments)
        return str(error.value)

    return asyncio.run(call())


@pytest.mark.parametrize(("provider", "network", "asked", "says"), SURFACES)
def test_mcp_tool_error_carries_the_text_of_the_library(provider: str, network: str, asked: str, says: str) -> None:
    """The text of the tool error is the REST `detail` in the frame of fastmcp, and the whole of it fits."""
    message = _tool_error("values", {"provider": provider, "network": network, "parameters": asked, "stations": "1"})
    assert "HTTP error 400" in message
    assert says in message
    assert "(truncated)" not in message
