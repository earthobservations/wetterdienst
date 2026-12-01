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
import difflib
import re
from types import SimpleNamespace
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import InvalidParameterError, MetadataNotFoundError
from wetterdienst.model.metadata import (
    _SECOND_HINT_MARGIN,
    UNKNOWN_NAME_LIMIT,
    _as_statistic,
    _closest_parameters,
    _only_one_of_the_quantity,
    parse_parameters,
)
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
    # the source's own code (of 5 letters or more), mistyped: the name to write is the parameter's own
    ("geosphere", "observation", "daily/data/rf_mittelx", "daily/data/humidity_relative_mean"),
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
    """`discharge` is as near to the mean, the maximum and the minimum: all three, the mean first (it has no statistic).

    A typo of the mean has one answer, and the plain name of a statistic-less caller starts with the mean at SMHI too.
    """
    text = _refusal("ea", "hydrology", "daily/data/discharge")
    assert _hint(text) == "'daily/data/discharge_mean' or 'daily/data/discharge_max' or 'daily/data/discharge_min'"
    # the list starts with the names the hint offers, in its order
    assert text.split("Available parameters (source code in brackets): ")[1].startswith(
        "discharge_mean (flow-m-86400), discharge_max (flow-max-86400), discharge_min ("
    )
    text = _refusal("smhi", "observation", "daily/data/temperature_air_2m")
    assert _hint(text) == (
        "'daily/data/temperature_air_mean_2m' or 'daily/data/temperature_air_max_2m' "
        "or 'daily/data/temperature_air_min_2m'"
    )
    text = _refusal("smhi", "observation", "daily/data/temprature_air_mean_2m")
    assert _hint(text) == "'daily/data/temperature_air_mean_2m'"


def _models(*names: str) -> list[Any]:
    return [SimpleNamespace(name=name, name_original=name) for name in names]


def test_a_name_is_offered_beside_the_closest_only_inside_the_margin() -> None:
    """Of one quantity with three statistics: 0.938 and 0.923 are inside the margin, 0.882 is outside."""
    item = "abcdefghijklmnopqrstuvwxyzabcd"
    scores = {
        suffix: difflib.SequenceMatcher(None, f"{item}_{suffix}", item).ratio() for suffix in ("max", "mean", "maximum")
    }
    first, inside, outside = scores["max"], scores["mean"], scores["maximum"]
    assert first - inside < _SECOND_HINT_MARGIN < first - outside
    models = _models(f"{item}_maximum", f"{item}_mean", f"{item}_max")
    # the mean first, the name has no statistic
    assert _closest_parameters(item, models, 3) == [f"{item}_mean", f"{item}_max"]


def test_a_cut_hint_offers_what_it_is_told_to() -> None:
    """While the lists of several names are fitted the hint is one name (`hints=1`), as before."""
    models = _models("discharge_mean", "discharge_max", "discharge_min")
    assert _closest_parameters("discharge", models, 1) == ["discharge_mean"]
    assert len(_closest_parameters("discharge", models, 2)) == 3


#: a name that only starts like a parameter is another quantity, unit or statistic: the base gave no hint for any
STARTS_ALIKE = [
    ("chmi", "observation", "hourly/data/temperature_air_2m"),
    ("smhi", "observation", "monthly/data/temperature_dew_point_mean_2m"),
    ("smhi", "observation", "monthly/data/temperature_soil_mean_2m"),
    ("metno", "frost", "10_minutes/data/wind_speed"),
    ("metno", "frost", "10_minutes/data/wind_direction"),
    ("geosphere", "observation", "monthly/data/wind_gust_max"),
    ("geosphere", "observation", "monthly/data/wind_direction"),
    ("smhi", "observation", "hourly/data/wind_direction_gust_max"),
    ("geosphere", "observation", "daily/data/precipitation_duration"),
    ("geosphere", "observation", "daily/data/precipitation_form"),
    ("geosphere", "observation", "daily/data/precipitation_snow"),
    ("geosphere", "observation", "daily/data/precipitation_max"),
    ("geosphere", "observation", "daily/data/humidity_absolute"),
    ("geosphere", "observation", "daily/data/radiation_sky_short_wave_diffuse"),
    ("noaa", "ghcn", "daily/data/distance_to_coast"),
]


@pytest.mark.parametrize(("provider", "network", "asked"), STARTS_ALIKE)
def test_a_name_that_only_starts_alike_gets_no_whole_string(provider: str, network: str, asked: str) -> None:
    """A hint to another quantity, unit or statistic is a wrong answer that looks right: the form is told instead."""
    text = _refusal(provider, network, asked)
    assert "Did you mean" not in text
    assert f"Write '{asked.rsplit('/', 1)[0]}/<name>'." in text


def test_an_abbreviation_of_several_parameters_is_not_guessed() -> None:
    """`disch` starts three names of the EA: none of them is the one meant."""
    text = _refusal("ea", "hydrology", "daily/data/disch")
    assert "Did you mean" not in text
    assert "Write 'daily/data/<name>'." in text


def test_only_the_statistic_of_a_name_may_differ_from_the_one_parameter() -> None:
    """`maximum` and `max` are one, `sum` and `amount` are one, `max` and `amount` are not."""
    assert _hint(_refusal("ea", "hydrology", "daily/data/discharge_maximum")) == "'daily/data/discharge_max'"
    assert _only_one_of_the_quantity("precipitation_sum", _models("precipitation_amount", "snow_depth")) == [
        "precipitation_amount"
    ]
    assert _only_one_of_the_quantity("precipitation_max", _models("precipitation_amount", "snow_depth")) == []
    assert _only_one_of_the_quantity("precipitation_form", _models("precipitation_amount")) == []
    # a name that is a shorter one is no more the parameter than a longer one: snow is no precipitation
    assert _only_one_of_the_quantity("precipitation", _models("precipitation_snow")) == []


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


NO_DATASET = "It is no dataset of 'daily', whose one dataset is 'data'."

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
        "ea", "hydrology", "daily/data/discharge", "Did you mean 'daily/data/discharge_mean' or ", id="ea-hint"
    ),
    pytest.param("ea", "hydrology", "daily/data/flow", "Write 'daily/data/<name>'.", id="ea-form"),
    pytest.param("geosphere", "observation", "daily/data/zzz", "Write 'daily/data/<name>'.", id="geosphere-form"),
    # what the measurement of GH-4575 found the models wrote: the parameter, another provider's dataset or the network
    # in the place of the dataset, and the resolution alone
    pytest.param("ea", "hydrology", "daily/flow", NO_DATASET + " Write 'daily/data/<name>'.", id="ea-flow-as-dataset"),
    pytest.param(
        "ea",
        "hydrology",
        "daily/hydrology/flow",
        NO_DATASET + " Write 'daily/data/<name>'.",
        id="ea-network-as-dataset",
    ),
    pytest.param("ea", "hydrology", "daily", "Write 'daily/data/<name>'.", id="ea-bare-resolution"),
    pytest.param(
        "ea",
        "hydrology",
        "daily/discharge_mea",
        "Did you mean 'daily/data/discharge_mean'?",
        id="ea-typo-as-dataset",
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
        "daily/hydrology/precipitation_sum",
        "Did you mean 'daily/data/precipitation_amount'?",
        id="geosphere-network-as-dataset",
    ),
    pytest.param("geosphere", "observation", "daily", "Write 'daily/data/<name>'.", id="geosphere-bare-resolution"),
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
    assert detail == _refusal(provider, network, asked.split("/"))  # ty: ignore[invalid-argument-type]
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
    "Available datasets: climate_summary, precipitation_more, solar, temperature_soil, water_equivalent, "
    "weather_phenomena, weather_phenomena_more"
)


def test_a_parameter_written_as_the_dataset_is_read_as_a_parameter_of_the_one_dataset() -> None:
    """`daily/flow`, whose last part is no dataset: the parameters of `daily/data` are listed, with how to write one."""
    text = _refusal("ea", "hydrology", "daily/flow")
    assert text == (
        "daily/flow not found in EAHydrologyMetadata: 'flow'. It is no dataset of 'daily', whose one dataset is "
        "'data'. Write 'daily/data/<name>'. Available parameters (source code in brackets): discharge_mean "
        "(flow-m-86400), discharge_max (flow-max-86400), discharge_min (flow-min-86400), stage_max "
        "(level-max-86400), stage_min (level-min-86400)"
    )


def test_the_network_written_as_the_dataset_leaves_the_parameter_after_it_to_be_matched() -> None:
    """`daily/hydrology/flow`: no dataset, so the last part is the parameter, and it is matched as one."""
    assert _refusal("ea", "hydrology", "daily/hydrology/flow") == _refusal("ea", "hydrology", "daily/flow").replace(
        "daily/flow not found in EAHydrologyMetadata: 'flow'.",
        "daily/hydrology/flow not found in EAHydrologyMetadata: 'hydrology'.",
    )
    text = _refusal("ea", "hydrology", "daily/hydrology/discharge_mea")
    assert _hint(text) == "'daily/data/discharge_mean'"


def test_the_dataset_of_another_provider_is_named_as_no_dataset_and_the_parameters_are_listed() -> None:
    """`daily/climate_summary` is DWD's: Geosphere has the one dataset `data`, and its parameters follow."""
    text = _refusal("geosphere", "observation", "daily/climate_summary")
    assert text.startswith(
        "daily/climate_summary not found in GeosphereObservationMetadata: 'climate_summary'. "
        "It is no dataset of 'daily', whose one dataset is 'data'. Write 'daily/data/<name>'. "
        "Closest parameters (source code in brackets): "
    )
    assert "Did you mean" not in text
    assert text.endswith("(16 in all; `coverage` lists them all)")


def test_the_form_is_told_after_the_parse_error_of_a_resolution_alone() -> None:
    """`daily` stays the `InvalidParameterError` it was, with its text, and says how to write a parameter."""
    text = _refusal("ea", "hydrology", "daily")
    assert text == (
        "'daily' could not be parsed as a parameter: 'daily': expected 'resolution/dataset' or "
        "'resolution/dataset/parameter' (separator any of ('/', '.', ':')), or the same as a tuple of its parts. "
        "Write 'daily/data/<name>'."
    )
    # the same for a trailing separator and for the parts a route hands over; a name that is no resolution, and a
    # resolution of several datasets, keep the text they had
    assert _refusal("ea", "hydrology", "daily/").endswith("Write 'daily/data/<name>'.")
    assert _refusal("ea", "hydrology", ["daily"]).endswith("Write 'daily/data/<name>'.")
    assert not _refusal("ea", "hydrology", "dayly").endswith("<name>'.")
    assert not _refusal("dwd", "observation", "daily").endswith("<name>'.")


def test_the_forms_are_refused_by_the_request_in_the_same_words() -> None:
    """A request raises the text of the library, with the hint to pass `on_unknown` after it where others resolve."""
    request = Wetterdienst.resolve("ea", "hydrology")
    for asked in ("daily/flow", "daily/hydrology/flow", "daily"):
        with pytest.raises(InvalidParameterError) as raised:
            request(parameters=[asked])
        assert "Write 'daily/data/<name>'." in str(raised.value)


@pytest.mark.parametrize(
    ("asked", "item"), [("daily/flow", "flow"), ("daily/hydrology/flow", "hydrology")], ids=["flow", "network"]
)
def test_a_resolution_with_several_datasets_keeps_the_text_of_the_dataset_slot(asked: str, item: str) -> None:
    """At DWD `daily` the caller chooses a dataset: the refusal is what the base said, but for the datasets' order."""
    head, listed = _refusal("dwd", "observation", asked).split(" Available datasets: ")
    assert head == f"{asked} not found in DwdObservationMetadata: '{item}'."
    assert sorted(listed.split(", ")) == sorted(_DWD_DAILY_DATASETS.removeprefix("Available datasets: ").split(", "))


def test_a_source_code_does_not_make_another_quantity_pass() -> None:
    """`precipitationType` is the source's code of `precipitation_type_flags`: no `precipitation_sum`, as its name."""
    for asked in ("15_minutes/data/precipitation_sum", "15_minutes/precipitation_sum"):
        # the one hint is the precipitation, not the type or the intensity of it, whose codes are one word
        assert _hint(_refusal("dwd", "road", asked)) == "'15_minutes/data/precipitation_amount'"


def test_a_name_in_the_place_of_the_dataset_is_matched_more_strictly_than_a_parameter() -> None:
    """`observation` is near RMI's `sun_duration` (0.57 by spelling, as the source's name): nothing is guessed."""
    text = _refusal("rmi", "observation", "daily/observation")
    assert "Did you mean" not in text
    assert "Write 'daily/data/<name>'." in text
    # a typo is a hint in that place as well
    assert _hint(_refusal("ea", "hydrology", "daily/discharge_mea")) == "'daily/data/discharge_mean'"


def test_coverage_asks_for_a_dataset_and_is_not_read_as_a_request() -> None:
    """`coverage` takes dataset names, not parameters: its refusal of `flow` is the list of datasets it was."""
    request = Wetterdienst.resolve("geosphere", "observation")
    for kwargs in ({"datasets": "flow"}, {"datasets": "flow", "resolutions": "daily"}):
        with pytest.raises(MetadataNotFoundError) as raised:
            request.discover(**kwargs)  # ty: ignore[unresolved-attribute]
        assert str(raised.value).endswith(" Available datasets: data")


def test_a_hint_is_not_followed_by_the_form_nor_by_the_sentence_of_no_dataset() -> None:
    """Where the whole string is given the parameters are listed, and nothing says it again."""
    text = _refusal("ea", "hydrology", "daily/discharge_mea")
    assert "Write '" not in text
    assert "It is no dataset" not in text
    assert "Available parameters (source code in brackets): discharge_mean (flow-m-86400), " in text


#: a provider's, a network's or a statistic's word, or a short one: no parameter, and no whole string is given for it
NOT_A_PARAMETER = [
    ("knmi", "observation", "monthly/sun"),
    ("knmi", "observation", "monthly/data/sun"),
    ("geosphere", "observation", "hourly/dwd"),
    ("aemet", "observation", "daily/main"),
    ("fmi", "observation", "daily/main"),
    ("noaa", "ghcn", "daily/main"),
    ("geosphere", "observation", "monthly/ipma"),
    ("geosphere", "observation", "10_minutes/chmi"),
    ("dwd", "poi", "hourly/water"),
    ("dmi", "observation", "daily/moisture"),
    ("aemet", "observation", "daily/max"),
    ("chmi", "observation", "daily/max"),
    ("aemet", "observation", "daily/min"),
    ("ea", "hydrology", "daily/mean"),
    ("geosphere", "observation", "daily/sum"),
    # the same words in the place of the parameter
    ("aemet", "observation", "daily/data/max"),
    # the source's own name is not looked for in the place of the dataset: a provider's word is the usual input there
    ("geosphere", "observation", "daily/rf_mittelx"),
    # a code of 2 letters is not reached by one edit of a word of 3
    ("geosphere", "observation", "daily/data/rrr"),
    ("geosphere", "observation", "daily/data/mean_max"),
]


@pytest.mark.parametrize(("provider", "network", "asked"), NOT_A_PARAMETER)
def test_a_word_that_is_no_parameter_gets_no_whole_string(provider: str, network: str, asked: str) -> None:
    """A single edit reaches a 2 to 4 letter source code from a short word, and a statistic fits any quantity."""
    text = _refusal(provider, network, asked)
    assert "Did you mean" not in text
    assert f"Write '{asked.split('/', maxsplit=1)[0]}/data/<name>'." in text


#: a misspelling of a source's own name of several words reaches its parameter
MISSPELLED_CODES = [
    ("rmi", "observation", "daily/data/sun_duratio", "daily/data/sunshine_duration"),
    ("noaa", "ghcn", "hourly/data/dew_point_temperaturex", "hourly/data/temperature_dew_point_2m"),
    ("aemet", "observation", "monthly/data/tm_mesx", "monthly/data/temperature_air_mean_2m"),
    ("aemet", "observation", "hourly/data/pres_nma", "hourly/data/pressure_air_sea_level"),
    ("dmi", "observation", "daily/data/mean_vapour_pressur", "daily/data/pressure_vapor_mean"),
    ("dmi", "observation", "daily/data/mean_tempx", "daily/data/temperature_air_mean_2m"),
    ("dwd", "poi", "hourly/data/past_weather_1x", "hourly/data/weather_past"),
    # a letter too many in the word of a statistic
    ("aemet", "observation", "monthly/data/tm_maxx", "monthly/data/temperature_air_max_2m_mean"),
    # a hyphen for an underscore, and the code with a stray separator
    ("dwd", "observation", "1_minute/precipitation/rs-ind-01", "1_minute/precipitation/precipitation_index"),
    ("aemet", "observation", "daily/data/tmax_", "daily/data/temperature_air_max_2m"),
]


@pytest.mark.parametrize(("provider", "network", "asked", "whole"), MISSPELLED_CODES)
def test_a_misspelled_source_name_reaches_its_parameter(provider: str, network: str, asked: str, whole: str) -> None:
    """The base gave the bare code; the whole string is the parameter that code names, and no other."""
    assert _hint(_refusal(provider, network, asked)) == f"'{whole}'"


def test_a_code_of_another_quantity_does_not_come_with_a_name_that_shares_its_first_word() -> None:
    """`precipitation_sum` shares its first word with `precipitationType`, a code of one word: that is no way in."""
    text = _refusal("dwd", "road", "15_minutes/data/precipitation_sum")
    assert _hint(text) == "'15_minutes/data/precipitation_amount'"


def test_a_code_of_four_letters_is_reached_by_one_edit_and_not_by_a_neighbour() -> None:
    """`tmaxx` is `tmax`, the code of the maximum air temperature, not `hrmax`, that of the relative humidity."""
    assert _hint(_refusal("aemet", "observation", "daily/data/tmaxx")) == "'daily/data/temperature_air_max_2m'"
    assert "Did you mean" not in _refusal("aemet", "observation", "daily/data/tmx")


def test_a_code_that_is_another_code_and_a_letter_away_is_not_the_one_written() -> None:
    """`tmaxx` is 0.73 from `hrmaxx`: with no code of its own in the dataset it is no hint, as one edit (0.9) is."""
    models: Any = [SimpleNamespace(name="humidity_relative_max", name_original="hrmaxx")]
    assert _closest_parameters("tmaxx", models, 2) == []
    assert _closest_parameters("hrmaxxx", models, 2) == ["humidity_relative_max"]


def test_a_name_of_statistics_alone_is_no_hint_even_where_a_code_is_near() -> None:
    """`maximum` is 0.92 from a code of 6 letters of another quantity: a statistic fits any of them."""
    models: Any = [SimpleNamespace(name="wind_speed_max", name_original="maximu")]
    assert _closest_parameters("maximum", models, 2) == []
    assert _closest_parameters("maximu_x", models, 2) == []


#: DMI's codes start with a statistic (`mean_temp`): a name that begins with it alone is of another quantity
BEGINS_LIKE_A_CODE = [
    "daily/data/mean_temp_dew",
    "hourly/data/mean_temp_dew",
    "annual/data/mean_temp_dew",
    "daily/data/min_temp_dew",
    # several soil depths and the grass have codes of their own (`temp_soil_10`, `temp_soil_30`, `temp_grass`):
    # none is reached from the air temperature, and the name is too short of them to say which
    "daily/data/mean_temp_soil",
    "daily/data/mean_temp_gras",
    "annual/data/mean_daily_max_wind",
]


@pytest.mark.parametrize("asked", BEGINS_LIKE_A_CODE)
def test_a_name_that_begins_like_a_code_of_a_statistic_is_not_that_code(asked: str) -> None:
    """The first word of `mean_temp_dew` is a statistic, and the words after it are not those of `mean_temp`."""
    text = _refusal("dmi", "observation", asked)
    assert "Did you mean" not in text
    assert f"Write '{asked.split('/', maxsplit=1)[0]}/data/<name>'." in text


def test_a_code_that_starts_with_a_statistic_is_reached_by_its_own_misspelling() -> None:
    """`mean_tempx` and `mean_vapour_pressur` are `mean_temp` and `mean_vapour_pressure`; the statistic the same."""
    assert _hint(_refusal("dmi", "observation", "daily/data/mean_tempx")) == "'daily/data/temperature_air_mean_2m'"
    assert _hint(_refusal("dmi", "observation", "daily/data/mean_vapour_pressur")) == "'daily/data/pressure_vapor_mean'"
    # not the minimum for a name of the mean, though it is a letter away
    models: Any = [SimpleNamespace(name="temperature_air_min_2m", name_original="min_temperx")]
    assert _closest_parameters("max_temperx", models, 2) == []


@pytest.mark.parametrize(
    ("provider", "network", "asked", "only"),
    [
        ("geosphere", "observation", "hourly/data/temperature", "'hourly/data/temperature_air_2m'"),
        ("eccc", "observation", "hourly/data/temperature", "'hourly/data/temperature_air_2m'"),
        ("rmi", "observation", "hourly/data/temperature", "'hourly/data/temperature_air_mean_2m'"),
        ("geosphere", "observation", "monthly/data/snow_depth", "'monthly/data/snow_depth_new'"),
    ],
)
def test_a_second_hint_is_the_same_quantity_with_another_statistic_or_none(
    provider: str, network: str, asked: str, only: str
) -> None:
    """The second and third hint of a one-word name are no other quantity (`temperature_soil_1m`, `..._humidex`)."""
    assert _hint(_refusal(provider, network, asked)) == only


def test_the_second_hint_differs_from_the_first_by_a_statistic_only() -> None:
    """The mean, the maximum and the minimum of one quantity are offered together, and what else is near is not."""
    models: Any = _models("temperature_air_mean_2m", "temperature_air_max_2m", "temperature_air_min_2m")
    models += _models("temperature_soil_mean_1m", "temperature_air_2m_humidex")
    assert _closest_parameters("temperature", models, 2) == [
        "temperature_air_mean_2m",
        "temperature_air_max_2m",
        "temperature_air_min_2m",
    ]


def test_a_statistic_is_a_word_with_a_letter_more_and_not_a_near_word() -> None:
    """`maxx` is `max`; `main` and `tmax` are 0.86 from `min` and `max` and are not."""
    tokens = ("maxx", "minx", "summ", "meanx", "maxxx", "main", "tmax", "temp", "ma")
    assert [_as_statistic(token) for token in tokens] == [
        "max",
        "min",
        "sum",
        "mean",
        "maxxx",
        "main",
        "tmax",
        "temp",
        "ma",
    ]
