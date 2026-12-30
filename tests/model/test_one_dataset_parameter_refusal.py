# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The refusal of an unknown parameter at a resolution with one dataset gives the whole `resolution/dataset/parameter`.

Part 4 of the understanding tests of GH-4417: at Geosphere and another network of one dataset (`daily/data/...`) 12
of 12 runs first wrote a name that is not there, and 2 of the 12 refusals gave the whole corrected string; the others
sent the model to `coverage`. The second measurement of GH-4575 found what the models wrote instead: the parameter,
another provider's
dataset or the network in the place of the dataset (`daily/flow`, `daily/climate_summary`, `daily/observation/flow`)
and the resolution alone (`daily`).

The matching is the base's, unchanged: what is new is the form of its hint where the dataset is no choice (the whole
string), the text of a dataset slot that is no dataset, and the line of a resolution written alone. Where a resolution
has several datasets the caller chooses one and every text is what it was.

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
from wetterdienst.exceptions import InvalidParameterError, MetadataNotFoundError
from wetterdienst.model.metadata import UNKNOWN_NAME_LIMIT, parse_parameters
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli


def _refusal(provider: str, network: str, asked: str | list[str]) -> str:
    with pytest.raises(InvalidParameterError) as raised:
        parse_parameters(asked, Wetterdienst.resolve(provider, network).metadata)
    return str(raised.value)


def _hint(text: str) -> str | None:
    found = re.search(r"Did you mean ((?:'[^']+'(?: or )?)+)\?", text)
    return found.group(1) if found else None


NO_DATASET = "It is no dataset of 'daily', whose one dataset is 'data'."

# NOTE: these are the hints of main's matcher, which this PR does not change, and several are WRONG (knmi `sun` is not
# the relative humidity, aemet `main` is not `tmin`, `water` is not `weather`): the matcher's leniency with short and
# one-word names, and with source codes, is the subject of #4580. They are pinned here as a regression guard for
# "same as main, in the whole form", not as the wanted behaviour: when #4580 changes the matcher, this is the table to
# change with it. A name of a statistic is held to it (GH-4578), so `precipitation_sum` has no hint here.
#
# provider, network, what a caller wrote, the hint main gave (a name, or a source's code) and the whole string of the
# parameter it names
BASE_HINTS = [
    (
        "geosphere",
        "observation",
        "daily/data/precipitaton_amount",
        "precipitation_amount",
        "daily/data/precipitation_amount",
    ),
    ("geosphere", "observation", "daily/data/precipitation", "precipitation_amount", "daily/data/precipitation_amount"),
    ("geosphere", "observation", "daily/data/rrr", "rr", "daily/data/precipitation_amount"),
    ("geosphere", "observation", "daily/data/rf_mittelx", "rf_mittel", "daily/data/humidity_relative_mean"),
    (
        "geosphere",
        "observation",
        "daily/data/temperature_air_foo",
        "temperature_air_min_2m",
        "daily/data/temperature_air_min_2m",
    ),
    (
        "smhi",
        "observation",
        "daily/data/temperature_air_2m",
        "temperature_air_min_2m",
        "daily/data/temperature_air_min_2m",
    ),
    (
        "smhi",
        "observation",
        "daily/data/temprature_air_mean_2m",
        "temperature_air_mean_2m",
        "daily/data/temperature_air_mean_2m",
    ),
    ("knmi", "observation", "monthly/data/precipitation", "precipitation_amount", "monthly/data/precipitation_amount"),
    ("knmi", "observation", "monthly/data/sun", "un", "monthly/data/humidity_relative_min"),
    ("dwd", "poi", "hourly/data/past_weather_", "past_weather_2", "hourly/data/weather_secondary_past"),
    ("dwd", "poi", "hourly/data/past_weather_1x", "past_weather_1", "hourly/data/weather_past"),
    ("dwd", "poi", "hourly/data/water", "weather", "hourly/data/weather"),
    ("dmi", "observation", "daily/data/mean_temp_dew", "mean_temp", "daily/data/temperature_air_mean_2m"),
    ("dmi", "observation", "daily/data/mean_temp_soil", "mean_temp", "daily/data/temperature_air_mean_2m"),
    ("dmi", "observation", "daily/data/mean_tempx", "mean_temp", "daily/data/temperature_air_mean_2m"),
    ("dmi", "observation", "daily/data/mean_vapour_pressur", "mean_vapour_pressure", "daily/data/pressure_vapor_mean"),
    ("dmi", "observation", "daily/data/min_temp_dew", "min_temp", "daily/data/temperature_air_min_2m"),
    (
        "dmi",
        "observation",
        "annual/data/mean_daily_max_wind",
        "mean_daily_max_temp",
        "annual/data/temperature_air_max_2m_mean",
    ),
    ("aemet", "observation", "daily/data/main", "tmin", "daily/data/temperature_air_min_2m"),
    ("aemet", "observation", "daily/data/max", "tmax", "daily/data/temperature_air_max_2m"),
    ("aemet", "observation", "daily/data/tmaxx", "tmax", "daily/data/temperature_air_max_2m"),
    ("chmi", "observation", "daily/data/max", "fmax", "daily/data/wind_gust_max"),
    ("noaa", "ghcn", "daily/data/main", "tmin", "daily/data/temperature_air_min_2m"),
    ("rmi", "observation", "daily/data/sun_duratio", "sun_duration", "daily/data/sunshine_duration"),
]


@pytest.mark.parametrize(("provider", "network", "asked", "base", "whole"), BASE_HINTS)
def test_the_hint_is_the_one_of_the_base_written_as_the_whole_string(
    provider: str, network: str, asked: str, base: str, whole: str
) -> None:
    """The name, or the parameter a source's code names, of main's hint is written whole (main's matcher: #4580)."""
    text = _refusal(provider, network, asked)
    assert _hint(text) == f"'{whole}'"
    assert len(text) < UNKNOWN_NAME_LIMIT
    # the base offered `base`: that name, or that code, is the parameter of the whole string
    metadata = Wetterdienst.resolve(provider, network).metadata
    resolution, dataset, _ = asked.split("/")
    parameters = {parameter.name: parameter for parameter in metadata[resolution][dataset].parameters}
    named = parameters[whole.rsplit("/", 1)[1]]
    assert base in {named.name.lower(), named.name_original.lower()}
    # and it resolves
    assert [parameter.name for parameter in parse_parameters(whole, metadata)] == [named.name]
    assert "Write '" not in text


#: where the base gave no hint there is none, and the form is told instead
NO_BASE_HINT = [
    ("geosphere", "observation", "daily/data/precipitation_sum"),
    ("geosphere", "observation", "daily/data/precip"),
    ("geosphere", "observation", "daily/data/precipitation_duration"),
    ("geosphere", "observation", "daily/data/humidity_absolute"),
    ("geosphere", "observation", "daily/data/wind_foo"),
    ("geosphere", "observation", "monthly/data/wind_gust_max"),
    ("geosphere", "observation", "monthly/data/wind_direction"),
    ("knmi", "observation", "monthly/data/precipitation_sum"),
    ("smhi", "observation", "daily/data/wind_direction_gust_max"),
    ("smhi", "observation", "monthly/data/temperature_dew_point_mean_2m"),
    ("chmi", "observation", "hourly/data/temperature_air_2m"),
    ("metno", "frost", "10_minutes/data/wind_speed"),
    ("noaa", "ghcn", "daily/data/distance_to_coast"),
    # main hinted `precipitationtype` (the type of precipitation, no sum): a name of a statistic is held to it (GH-4578)
    ("dwd", "road", "15_minutes/data/precipitation_sum"),
]


@pytest.mark.parametrize(("provider", "network", "asked"), NO_BASE_HINT)
def test_where_the_base_gave_no_hint_there_is_none_and_the_form_is_told(
    provider: str, network: str, asked: str
) -> None:
    """A name is not guessed at where the base did not guess: the list of names says how to write one."""
    text = _refusal(provider, network, asked)
    assert "Did you mean" not in text
    assert f"Write '{asked.split('/', maxsplit=1)[0]}/data/<name>'." in text


def test_the_old_and_the_new_text_of_the_refusal_at_geosphere() -> None:
    """The names are listed after the whole string as before, closest first."""
    text = _refusal("geosphere", "observation", "daily/data/precipitaton_amount")
    assert text.startswith(
        "daily/data/precipitaton_amount not found in GeosphereObservationMetadata: 'precipitaton_amount'. "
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


def test_where_none_is_hinted_the_list_says_how_to_write_a_name() -> None:
    """`flow` is a synonym of nothing the base knows: no string is guessed, the names and the form are told."""
    text = _refusal("lhmt", "observation", "hourly/data/flow")
    assert "Did you mean" not in text
    assert (
        "'flow'. Write 'hourly/data/<name>'. Available parameters (source code in brackets): snow_depth (snowDepth), "
    ) in text


def test_a_resolution_with_several_datasets_keeps_the_bare_name() -> None:
    """At DWD `daily` the caller chooses a dataset: the hint and the list are as they were."""
    text = _refusal("dwd", "observation", "daily/kl/temperature_air_mean_2")
    assert "Did you mean 'temperature_air_mean_2m'? Available parameters (source code in brackets): " in text
    assert "Write '" not in text
    text = _refusal("dwd", "observation", "daily/kl/precipitation_height")
    assert "'precipitation_height'. It was renamed to 'precipitation_amount'. Available parameters" in text


def test_the_request_tells_the_whole_string_in_the_same_words() -> None:
    """`Request(parameters=...)` raises the text of the library, with the hint to pass `on_unknown` after it."""
    request = Wetterdienst.resolve("geosphere", "observation")
    with pytest.raises(InvalidParameterError) as raised:
        request(parameters=["daily/data/precipitaton_amount"])
    assert "Did you mean 'daily/data/precipitation_amount'?" in str(raised.value)


def test_several_unknown_names_at_one_resolution_stay_under_the_limit() -> None:
    """Each problem says how to write a name; the limit of a tool error is still held, where the names are cut first."""
    asked = [f"daily/data/zzz{n}" for n in range(8)] + ["daily/data/precipitaton_amount", "daily"]
    text = _refusal("geosphere", "observation", asked)
    assert len(text) + len(". Pass on_unknown='warn' to skip these and read the others.") <= UNKNOWN_NAME_LIMIT
    assert "daily/data/precipitation_amount" in text


#: provider, network, a parameter that is not there, and what the refusal says of it on every surface
SURFACES = [
    pytest.param(
        "geosphere",
        "observation",
        "daily/data/precipitaton_amount",
        "Did you mean 'daily/data/precipitation_amount'?",
        id="geosphere-hint",
    ),
    pytest.param(
        "smhi",
        "observation",
        "daily/data/temperature_air_mean_2",
        "Did you mean 'daily/data/temperature_air_mean_2m'?",
        id="smhi-hint",
    ),
    pytest.param("smhi", "observation", "daily/data/flow", "Write 'daily/data/<name>'.", id="smhi-form"),
    pytest.param("geosphere", "observation", "daily/data/zzz", "Write 'daily/data/<name>'.", id="geosphere-form"),
    # what the measurement of GH-4575 found the models wrote: the parameter, another provider's dataset or the network
    # in the place of the dataset, and the resolution alone
    pytest.param(
        "smhi", "observation", "daily/flow", NO_DATASET + " Write 'daily/data/<name>'.", id="smhi-flow-as-dataset"
    ),
    pytest.param(
        "smhi",
        "observation",
        "daily/observation/flow",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="smhi-network-as-dataset",
    ),
    pytest.param(
        "smhi",
        "observation",
        "daily",
        "Write 'daily/data/<name>'. Available parameters (source code in brackets): ",
        id="smhi-bare-resolution",
    ),
    pytest.param(
        "smhi",
        "observation",
        "daily/temperature_air_mean_2m",
        "Did you mean 'daily/data/temperature_air_mean_2m'?",
        id="smhi-name-as-dataset",
    ),
    pytest.param(
        "smhi",
        "observation",
        "daily/temperature_air_mean_2",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="smhi-typo-as-dataset",
    ),
    pytest.param(
        "geosphere",
        "observation",
        "daily/main",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="geosphere-main-as-dataset",
    ),
    pytest.param(
        "geosphere",
        "observation",
        "daily/climate_summary",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="geosphere-other-providers-dataset",
    ),
    pytest.param(
        "geosphere",
        "observation",
        "daily/flow",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="geosphere-flow-as-dataset",
    ),
    pytest.param(
        "geosphere",
        "observation",
        "daily/observation/precipitation_amount",
        "Did you mean 'daily/data/precipitation_amount'?",
        id="geosphere-network-as-dataset",
    ),
    pytest.param(
        "geosphere",
        "observation",
        "daily",
        "Write 'daily/data/<name>'. Available parameters (source code in brackets): ",
        id="geosphere-bare-resolution",
    ),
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
    # the route hands the request over as its parts, which is how a refusal of a bare resolution quotes it
    assert detail == _refusal(provider, network, asked.split("/"))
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


_DWD_DAILY_DATASETS = (
    "climate_summary, precipitation_more, solar, temperature_soil, water_equivalent, "
    "weather_phenomena, weather_phenomena_more"
)


def test_a_parameter_written_as_the_dataset_is_refused_as_no_dataset_with_the_parameters_listed() -> None:
    """`daily/flow`, whose last part is no dataset: the parameters of `daily/data` are listed, with how to write one."""
    text = _refusal("smhi", "observation", "daily/flow")
    assert text == (
        "daily/flow not found in SmhiObservationMetadata: 'flow'. It is no dataset of 'daily', whose one dataset is "
        "'data'. Write 'daily/data/<name>'. Available parameters (source code in brackets): snow_depth (8), "
        "precipitation_amount (5), temperature_air_max_2m (20), temperature_air_mean_2m (2), temperature_air_min_2m "
        "(19)"
    )


def test_the_network_written_as_the_dataset_leaves_the_parameter_after_it_to_be_matched() -> None:
    """`daily/observation/flow`: no dataset, so the last part is the parameter, and the base's matcher reads it."""
    assert _refusal("smhi", "observation", "daily/observation/flow") == _refusal(
        "smhi", "observation", "daily/flow"
    ).replace(
        "daily/flow not found in SmhiObservationMetadata: 'flow'.",
        "daily/observation/flow not found in SmhiObservationMetadata: 'observation'.",
    )
    assert (
        _hint(_refusal("smhi", "observation", "daily/observation/temperature_air_mean_2m"))
        == "'daily/data/temperature_air_mean_2m'"
    )


def test_a_slot_that_is_no_dataset_is_never_read_as_a_parameter_by_spelling() -> None:
    """A parameter named exactly in the place of the dataset is said; nothing else is."""
    assert (
        _hint(_refusal("smhi", "observation", "daily/temperature_air_mean_2m"))
        == "'daily/data/temperature_air_mean_2m'"
    )
    assert (
        _hint(_refusal("smhi", "observation", "daily/observation/temperature_air_mean_2m"))
        == "'daily/data/temperature_air_mean_2m'"
    )
    for provider, network, asked in (
        ("smhi", "observation", "daily/temperature_air_mean_2"),
        ("geosphere", "observation", "daily/precipitaton_amount"),
        ("geosphere", "observation", "daily/climate_summary"),
        ("geosphere", "observation", "daily/flow"),
        ("smhi", "observation", "daily/flow"),
    ):
        text = _refusal(provider, network, asked)
        assert "Did you mean" not in text
        assert NO_DATASET in text


#: a provider's, a network's, a statistic's or a short word in the place of the dataset: the usual input there, and on
#: main "Available datasets": it is no dataset and no parameter, whatever main's matcher makes of it as a parameter
IN_THE_PLACE_OF_THE_DATASET = [
    ("aemet", "observation", "daily/main"),
    ("fmi", "observation", "daily/main"),
    ("noaa", "ghcn", "daily/main"),
    ("geosphere", "observation", "hourly/dwd"),
    ("geosphere", "observation", "monthly/ipma"),
    ("geosphere", "observation", "10_minutes/chmi"),
    ("knmi", "observation", "monthly/sun"),
    ("knmi", "observation", "monthly/observation/sun"),
    ("dwd", "poi", "hourly/water"),
    ("dmi", "observation", "daily/moisture"),
    ("aemet", "observation", "daily/max"),
    ("chmi", "observation", "daily/max"),
    ("rmi", "observation", "daily/observation"),
    ("smhi", "observation", "daily/flow"),
    ("smhi", "observation", "daily/observation/flow"),
]


@pytest.mark.parametrize(("provider", "network", "asked"), IN_THE_PLACE_OF_THE_DATASET)
def test_a_word_in_the_place_of_the_dataset_gets_the_structural_text_and_no_hint(
    provider: str, network: str, asked: str
) -> None:
    """The refusal says there is one dataset and how to write a name, and lists the parameters."""
    text = _refusal(provider, network, asked)
    assert "Did you mean" not in text
    assert f"It is no dataset of '{asked.split('/', maxsplit=1)[0]}'" in text
    assert f"Write '{asked.split('/', maxsplit=1)[0]}/data/<name>'." in text
    assert "Available parameters" in text or "Closest parameters" in text


def test_the_dataset_of_another_provider_is_named_as_no_dataset_and_the_parameters_are_listed() -> None:
    """`daily/climate_summary` is DWD's: Geosphere has the one dataset `data`, and its parameters follow."""
    text = _refusal("geosphere", "observation", "daily/climate_summary")
    assert text.startswith(
        "daily/climate_summary not found in GeosphereObservationMetadata: 'climate_summary'. "
        "It is no dataset of 'daily', whose one dataset is 'data'. Write 'daily/data/<name>'. "
        "Closest parameters (source code in brackets): "
    )
    assert text.endswith("(16 in all; `coverage` lists them all)")


def test_the_form_and_the_parameters_are_told_after_the_parse_error_of_a_resolution_alone() -> None:
    """`daily` stays the `InvalidParameterError` it was, with its text, and says how to write a parameter."""
    text = _refusal("smhi", "observation", "daily")
    assert text == (
        "'daily' could not be parsed as a parameter: 'daily': expected 'resolution/dataset' or "
        "'resolution/dataset/parameter' (separator any of ('/', '.', ':')), or the same as a tuple of its parts. "
        "Write 'daily/data/<name>'. Available parameters (source code in brackets): "
        "temperature_air_mean_2m (2), temperature_air_max_2m (20), temperature_air_min_2m (19), precipitation_amount "
        "(5), snow_depth (8)"
    )
    # a cut list is `Available`, as it is not ranked by a name
    text = _refusal("geosphere", "observation", "daily")
    assert ". Write 'daily/data/<name>'. Available parameters (source code in brackets): " in text
    assert text.endswith("(16 in all; `coverage` lists them all)")
    assert "Closest" not in text
    assert len(text) < UNKNOWN_NAME_LIMIT
    # the same for a trailing separator and for the parts a route hands over; a name that is no resolution keeps the
    # text it had, and a resolution of several datasets keeps it and adds its own form (GH-4319)
    assert "Write 'daily/data/<name>'." in _refusal("smhi", "observation", "daily/")
    assert "Write 'daily/data/<name>'." in _refusal("smhi", "observation", ["daily"])
    assert "Write '" not in _refusal("smhi", "observation", "dayly")
    assert "Write '" not in _refusal("dwd", "observation", "daily")
    assert "tuple of its parts. 'daily' is a resolution of this network; write 'daily/climate_summary'" in _refusal(
        "dwd", "observation", "daily"
    )


def test_the_parameters_of_a_resolution_written_alone_are_listed_by_the_first_of_a_request() -> None:
    """Several of them say the form each, and list the parameters once."""
    text = _refusal("smhi", "observation", ["daily/", "daily:", "monthly/"])
    assert text.count("Write 'daily/data/<name>'.") == 2
    assert text.count("Write 'monthly/data/<name>'.") == 1
    assert text.count("Available parameters") == 1
    assert text.count("could not be parsed") == 3


def test_the_forms_are_refused_by_the_request_in_the_same_words() -> None:
    """A request raises the text of the library, with the hint to pass `on_unknown` after it where others resolve."""
    request = Wetterdienst.resolve("smhi", "observation")
    for asked in ("daily/flow", "daily/observation/flow", "daily"):
        with pytest.raises(InvalidParameterError) as raised:
            request(parameters=[asked])
        assert "Write 'daily/data/<name>'." in str(raised.value)


@pytest.mark.parametrize(
    ("asked", "item"), [("daily/flow", "flow"), ("daily/observation/flow", "observation")], ids=["flow", "network"]
)
def test_a_resolution_with_several_datasets_keeps_the_text_of_the_dataset_slot(asked: str, item: str) -> None:
    """At DWD `daily` the caller chooses a dataset: the refusal is what the base said, but for the datasets' order."""
    head, listed = _refusal("dwd", "observation", asked).split(" Available datasets: ")
    assert head == f"{asked} not found in DwdObservationMetadata: '{item}'."
    assert sorted(listed.split(", ")) == sorted(_DWD_DAILY_DATASETS.split(", "))


def test_coverage_asks_for_a_dataset_and_is_not_read_as_a_request() -> None:
    """`coverage` takes dataset names, not parameters: its refusal of `flow` is the list of datasets it was."""
    request = Wetterdienst.resolve("geosphere", "observation")
    for kwargs in ({"datasets": "flow"}, {"datasets": "flow", "resolutions": "daily"}):
        with pytest.raises(MetadataNotFoundError) as raised:
            request.discover(**kwargs)  # ty: ignore[unresolved-attribute]
        assert str(raised.value).endswith(" Available datasets: data")


def test_a_hint_is_not_followed_by_the_form_nor_by_the_sentence_of_no_dataset() -> None:
    """Where the whole string is given the parameters are listed, and nothing says it again."""
    text = _refusal("smhi", "observation", "daily/data/temperature_air_mean_2")
    assert "Write '" not in text
    assert "It is no dataset" not in text
    assert "Available parameters (source code in brackets): " in text
