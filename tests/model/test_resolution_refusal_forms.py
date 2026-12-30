# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The refusal of a wrong or a bare resolution says what to write instead (GH-4319).

The analysis of the failed calls of the MCP benchmark found two refusals that left an agent without a way forward:
`hourly/synop` at `meteofrance/synop` (whose one resolution is `subdaily`) was told `Available resolutions (source code
in brackets): subdaily (synop)`, and 15 runs of `providers-brazil` gave up and answered incompletely; and a bare
`daily` at a resolution of several datasets was a parse error that said nothing of the form. The text now keeps what it
said and adds the strings to write (and, for a resolution that was written alone, the datasets), on every surface.

Offline: the names are refused from the metadata before anything is read.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

import wetterdienst.model.metadata as metadata_module
from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import InvalidParameterError, MetadataNotFoundError
from wetterdienst.model.metadata import (
    _FORMS_PLAN,
    UNKNOWN_NAME_LIMIT,
    ParameterSearch,
    _fit_problems,
    _FormsPlan,
    _problem_of,
    _write_resolution_forms,
    parse_parameters,
)
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

#: what a request with other parameters that resolve adds to the text (`TimeseriesRequest.__post_init__`)
ON_UNKNOWN_SUFFIX = ". Pass on_unknown='warn' to skip these and read the others."
PARSE_ERROR = (
    "expected 'resolution/dataset' or 'resolution/dataset/parameter' (separator any of ('/', '.', ':')), or the same "
    "as a tuple of its parts"
)


def _refusal(provider: str, network: str, asked: str | list[str]) -> str:
    with pytest.raises(InvalidParameterError) as raised:
        parse_parameters(asked, Wetterdienst.resolve(provider, network).metadata)
    return str(raised.value)


def test_a_resolution_the_network_does_not_have_names_the_one_it_has() -> None:
    """`hourly/synop` at `meteofrance/synop`: the 38 failed calls of the benchmark. The old text is kept, whole."""
    for asked in ("hourly/synop", "hourly/data", "hourly/data/temperature_air_mean_2m"):
        assert _refusal("meteofrance", "synop", asked) == (
            f"{asked} not found in MeteoFranceSynopMetadata: 'hourly'. "
            "Write 'subdaily/data' or 'subdaily/data/<name>'. "
            "Available resolutions (source code in brackets): subdaily (synop)"
        )


def test_a_resolution_of_several_datasets_names_each_dataset() -> None:
    """The strings of `meteofrance/observation`, whose `daily` has the datasets `core` and `others`."""
    text = _refusal("meteofrance", "observation", "weekly/core")
    assert text.startswith(
        "weekly/core not found in MeteoFranceObservationMetadata: 'weekly'. "
        "Write 'daily/core', 'daily/others' or 'daily/core/<name>'; "
    )
    assert "'monthly/data' or 'monthly/data/<name>'" in text
    assert text.endswith(
        "Available resolutions (source code in brackets): daily (quot), hourly (horaires), monthly (mens), "
        "6_minutes (6 minutes)"
    )


def test_the_closest_resolution_comes_first_and_the_spelling_hint_is_kept() -> None:
    """`dayly` is `daily`, said as it was, and the form of `daily` is the first that follows."""
    text = _refusal("dwd", "observation", "dayly/climate_summary")
    assert "'dayly'. Did you mean 'daily'? Write 'daily/<dataset>' or 'daily/<dataset>/<name>'; " in text
    assert "Available resolutions: daily, " in text
    text = _refusal("smhi", "observation", "5_minutes/data")
    # a word that is a resolution is told the nearest in time first, not the nearest in spelling (GH-4319)
    assert "Did you mean '15_minutes'? Write '1_minute/data' or '1_minute/data/<name>'; '15_minutes/data' or " in text


def test_a_renamed_resolution_is_told_as_what_it_is_now_and_no_other() -> None:
    """`6_hour` is `6_hours`: its rename keeps its text, and the one string to write follows it."""
    assert _refusal("metno", "frost", "6_hour/data").startswith(
        "6_hour/data not found in MetnoFrostMetadata: '6_hour'. It was renamed to '6_hours'. "
        "Write '6_hours/data' or '6_hours/data/<name>'. Available resolutions"
    )


def test_a_network_of_one_resolution_with_many_datasets_writes_the_placeholder() -> None:
    """DWD's phenology has 110 datasets at `annual`: the placeholder, which `coverage` fills in."""
    assert _refusal("dwd", "phenology", "monthly/x") == (
        "monthly/x not found in DwdPhenologyMetadata: 'monthly'. Write 'annual/<dataset>' or "
        "'annual/<dataset>/<name>'. Available resolutions: annual"
    )


def test_the_forms_are_those_of_the_resolution_asked_for_not_of_a_dataset_or_a_parameter() -> None:
    """A resolution that is there keeps the texts of its dataset slot and its parameter slot (GH-4575)."""
    for asked in ("subdaily/zzz", "subdaily/data/zzz"):
        text = _refusal("meteofrance", "synop", asked)
        assert "Write 'subdaily/data' or" not in text
        assert "Write 'subdaily/data/<name>'." in text
    # a bare name that is no resolution of the network is the parse error it was
    assert (
        _refusal("meteofrance", "synop", "hourly")
        == f"'hourly' could not be parsed as a parameter: 'hourly': {PARSE_ERROR}"
    )
    assert (
        _refusal("dwd", "observation", "dayly") == f"'dayly' could not be parsed as a parameter: 'dayly': {PARSE_ERROR}"
    )


def test_coverage_names_a_resolution_as_it_did() -> None:
    """The `resolutions` argument of `coverage` is no parameter string, so `resolution/dataset` does not fit it."""
    request = Wetterdienst.resolve("meteofrance", "synop")
    with pytest.raises(MetadataNotFoundError) as raised:
        request.discover(resolutions="hourly")  # ty: ignore[unresolved-attribute]
    assert "Write '" not in str(raised.value)
    assert str(raised.value).endswith("Available resolutions (source code in brackets): subdaily (synop)")


def test_a_resolution_written_alone_at_several_datasets_names_the_form_and_the_datasets() -> None:
    """The parse error is kept, and the form follows it with the datasets, as `#4576` does for one dataset."""
    assert _refusal("meteofrance", "observation", "daily") == (
        f"'daily' could not be parsed as a parameter: 'daily': {PARSE_ERROR}. "
        "'daily' is a resolution of this network; write 'daily/core' (datasets: core, others) or 'daily/core/<name>'."
    )
    text = _refusal("dwd", "observation", "daily")
    assert text.endswith(
        ". 'daily' is a resolution of this network; write 'daily/climate_summary' (datasets: climate_summary, "
        "precipitation_more, solar, temperature_soil, water_equivalent, weather_phenomena, weather_phenomena_more) "
        "or 'daily/climate_summary/<name>'."
    )
    assert _refusal("metoffice", "observation", "daily").endswith(
        "'daily' is a resolution of this network; write 'daily/rain' (datasets: rain, temperature, weather) or "
        "'daily/rain/<name>'."
    )


def test_the_datasets_of_a_resolution_with_very_many_are_cut_and_counted() -> None:
    """The first datasets and how many more there are, where `coverage` lists them."""
    text = _refusal("dwd", "observation", "hourly")
    assert "write 'hourly/cloud_type' (datasets: cloud_type, cloudiness, " in text
    assert re.search(r", and 8 more; `coverage` lists them all\) or 'hourly/cloud_type/<name>'\.$", text)
    assert len(text) < UNKNOWN_NAME_LIMIT


def test_a_resolution_of_one_dataset_written_alone_keeps_the_text_of_the_one_dataset_refusal() -> None:
    """GH-4575 is not changed by this: `Write 'daily/data/<name>'` and the parameters."""
    text = _refusal("smhi", "observation", "daily")
    assert ". Write 'daily/data/<name>'. Available parameters (source code in brackets): " in text
    assert "is a resolution of this network" not in text


def test_several_resolutions_written_alone_say_the_form_each_and_the_datasets_once() -> None:
    """The datasets are listed by the first of a request, as the parameters are for one dataset."""
    text = _refusal("meteofrance", "observation", ["daily/", "hourly/"])
    assert text.count("(datasets: core, others)") == 1
    assert "write 'daily/core' (datasets: core, others) or 'daily/core/<name>'." in text
    assert "write 'hourly/core' or 'hourly/core/<name>'." in text


def test_the_forms_of_a_network_of_many_resolutions_are_the_closest_ones_within_a_budget() -> None:
    """DWD's observation has 8 resolutions: the strings of the closest few, and the list of all of them follows."""
    text = _refusal("dwd", "observation", "weekly/x")
    written = text.split(" Write ", maxsplit=1)[1].split(". Available resolutions", maxsplit=1)[0]
    assert len(written) <= 260
    assert 2 <= written.count("/<name>") < 8
    assert written.startswith("'daily/<dataset>' or 'daily/<dataset>/<name>'; ")
    assert text.endswith(
        "Available resolutions: daily, hourly, monthly, subdaily, annual, 1_minute, 5_minutes, 10_minutes"
    )


EIGHT = ["hourly/x", "daily/x", "monthly/x", "annual/x", "subdaily/x", "10_minutes/x", "1_minute/x", "5_minutes/x"]


def _without_forms(monkeypatch: pytest.MonkeyPatch, asked: list[str], provider: str, network: str) -> str:
    """Give the text of the request as it was before the strings to write: the sentence is switched off."""
    with monkeypatch.context() as patch:
        patch.setattr(metadata_module, "_write_resolution_forms", lambda *_args, **_kwargs: "")
        return _refusal(provider, network, asked)


def _kept(text: str) -> dict[str, int]:
    """Count what a text of a request holds that the fit may cut: entries, hints, lists and the cut entries."""
    return {
        "entries": len(re.findall(r" not found in | could not be parsed", text)),
        "hints": text.count("Did you mean"),
        "lists": text.count("Available datasets") + text.count("Available parameters") + text.count("Closest "),
        "resolution lists": text.count("Available resolutions"),
        "cut": len(re.findall(r"and \d+ more unknown names", text)),
    }


def test_the_strings_give_way_first_where_a_request_of_several_names_does_not_fit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every entry, hint and list the text keeps without the strings is kept with them, on every network (GH-4319)."""
    holding = 0
    for provider, network in _networks():
        try:
            metadata = Wetterdienst.resolve(provider, network).metadata
        except ImportError:
            continue
        asked = [
            EIGHT,
            [f"{word}/{metadata.resolutions[0].datasets[0].name}" for word in EIGHT[:6]],
            [f"week{n}/zzz" for n in range(8)],
        ]
        for probe in asked:
            before = _without_forms(monkeypatch, probe, provider, network)
            after = _refusal(provider, network, probe)
            assert _kept(after) == _kept(before), (provider, network, probe)
            assert len(after) + len(ON_UNKNOWN_SUFFIX) <= UNKNOWN_NAME_LIMIT
            holding += " Write '" in after
    # and they are still told where there is room: the probes of a few entries hold them
    assert holding > 20


def test_a_request_of_several_wrong_resolutions_keeps_the_strings_of_the_first_entry_alone_where_it_must() -> None:
    """DWD's observation: 4 wrong resolutions fit with the strings of the first, and the other lists as they are."""
    text = _refusal("dwd", "observation", [f"week{n}/zzz" for n in range(4)])
    assert len(text) + len(ON_UNKNOWN_SUFFIX) <= UNKNOWN_NAME_LIMIT
    assert text.count(" Write '") == 1
    assert text.count("Available resolutions") == 4
    assert text.startswith("week0/zzz not found in DwdObservationMetadata: 'week0'. Write '")
    # nothing is left of a form in the middle: a problem ends where the next begins
    assert ".;" not in text


def test_a_request_that_fits_tells_each_entry_the_resolutions_not_yet_told() -> None:
    """Two wrong resolutions at DWD's observation: the second is told the four the first left out."""
    text = _refusal("dwd", "observation", ["week0/zzz", "week1/zzz"])
    first, second = (
        re.findall(r"'([^']+)/<dataset>/<name>'|'([^']+)/precipitation/<name>'", part) for part in text.split("; week1")
    )
    told = [name for found in (first, second) for pair in found for name in pair if name]
    assert len(told) == 8
    assert len(set(told)) == 8


def test_the_plan_of_the_strings_cuts_the_later_entries_to_one_resolution() -> None:
    """`first`: the first entry as `all`, each later one one resolution not yet written; `first-only`: no more."""
    metadata = Wetterdienst.resolve("dwd", "observation").metadata
    ranked = list(metadata.resolutions)
    plan = _FormsPlan("first")
    first = _write_resolution_forms("week0", ranked, plan)
    second = _write_resolution_forms("week1", ranked, plan)
    third = _write_resolution_forms("week2", ranked, plan)
    assert first.count("/<name>'") == 4
    assert second.count("/<name>'") == 1
    assert third.count("/<name>'") == 1
    assert len({*re.findall(r"'([^'/]+)/", first + second + third)}) == 6
    plan = _FormsPlan("first-only")
    assert _write_resolution_forms("week0", ranked, plan).count("/<name>'") == 4
    assert _write_resolution_forms("week1", ranked, plan) == ""
    assert _write_resolution_forms("week0", ranked, _FormsPlan("none")) == ""


def test_a_resolution_is_written_once_in_a_text() -> None:
    """DWD's MOSMIX has one resolution: seven entries say `Write 'hourly/small', ...` once, not seven times."""
    text = _refusal("dwd", "mosmix", ["daily/x", "monthly/x", "annual/x", "subdaily/x"])
    assert text.count("Write '") == 1
    assert text.count("not found in") == 4
    text = _refusal("meteofrance", "synop", ["hourly/data", "daily/data", "hourly/synop"])
    assert text.count("Write 'subdaily/data' or 'subdaily/data/<name>'") == 1
    assert text.count("not found in") == 3
    # a request that fits keeps what it said for each entry: the other resolutions' strings are not repeated either
    text = _refusal("meteofrance", "observation", ["annual/x", "subdaily/x"])
    pieces = re.findall(r"'[^']+' or '[^']+/<name>'", text)
    assert len(pieces) == len(set(pieces))


def test_each_warning_of_a_request_in_warn_mode_says_the_strings_to_write_whole(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A resolution is written once in a text, and each warning is a text: the second says it as the first does."""
    metadata = Wetterdienst.resolve("meteofrance", "synop").metadata
    with caplog.at_level("WARNING", logger="wetterdienst.model.metadata"):
        found = parse_parameters(
            ["hourly/synop", "hourly/data", "subdaily/data/temperature_air_2m"], metadata, on_unknown="warn"
        )
    assert [parameter.name for parameter in found] == ["temperature_air_2m"]
    warned = [record.getMessage() for record in caplog.records if "not found in" in record.getMessage()]
    assert len(warned) == 2
    for text in warned:
        assert "Write 'subdaily/data' or 'subdaily/data/<name>'." in text
    # and raised, the one text says it once
    raised = _refusal("meteofrance", "synop", ["hourly/synop", "hourly/data"])
    assert raised.count("Write 'subdaily/data' or 'subdaily/data/<name>'") == 1


def test_the_plan_of_the_strings_does_not_outlive_the_fit() -> None:
    """A direct caller of `_fit_problems` that has to give up every list is left with no plan set."""
    metadata = Wetterdienst.resolve("dwd", "observation").metadata
    asked = [f"week{n}/zzz" for n in range(12)]
    unknown = {place: ParameterSearch.parse(name) for place, name in enumerate(asked)}
    problems = [
        f"{search.concat()} not found in {metadata.name}: {_problem_of(search, metadata, 400, 2)}"
        for search in unknown.values()
    ]
    assert _FORMS_PLAN.get() is None
    fitted = _fit_problems(problems, unknown, metadata)
    assert len("; ".join(fitted)) < UNKNOWN_NAME_LIMIT
    # the texts as they were: without strings, since no level that has them fits
    assert not any("Write '" in text for text in fitted)
    assert _FORMS_PLAN.get() is None


def test_the_resolutions_of_a_time_word_are_told_nearest_in_time_first() -> None:
    """`hourly` at IMGW: `daily` is the nearer, though `monthly` is spelt the nearer (GH-4319)."""
    text = _refusal("imgw", "meteorology", "hourly/data")
    assert (
        "Write 'daily/climate', 'daily/precipitation', 'daily/synop' or 'daily/climate/<name>'; 'monthly/climate'"
        in text
    )
    # the list of names after it is as it was
    assert text.endswith("Available resolutions (source code in brackets): monthly (miesieczne), daily (dobowe)")
    text = _refusal("dwd", "observation", "10_minutes/x")
    assert "Write" not in text
    text = _refusal("metno", "frost", "15_minutes/data")
    assert "Write '10_minutes/data' or '10_minutes/data/<name>'; 'hourly/data' or " in text


def test_a_word_that_is_no_resolution_is_told_in_the_order_of_its_spelling() -> None:
    """`dayly` is `daily` by spelling: the hint and the strings follow it, not the time."""
    text = _refusal("imgw", "meteorology", "dayly/data")
    assert "Did you mean 'daily'? Write 'daily/climate'" in text


def test_the_request_raises_the_text_of_the_library() -> None:
    """`Request(parameters=...)` is refused in the same words."""
    request = Wetterdienst.resolve("meteofrance", "synop")
    with pytest.raises(InvalidParameterError) as raised:
        request(parameters=["hourly/data"])
    assert "Write 'subdaily/data' or 'subdaily/data/<name>'." in str(raised.value)


# --- every network -------------------------------------------------------------------------------------------------

#: what a caller writes in the place of a resolution: the usual wrong words, with the names of the networks
WRONG = ["hourly", "daily", "10_minutes", "subdaily", "monthly", "annual", "minutely", "dayly", "zzz"]


def _networks() -> list[tuple[str, str]]:
    return [
        (provider, network)
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network)
    ]


def _resolution_probes(metadata: Any) -> list[str | list[str]]:  # noqa: ANN401
    names = list(
        dict.fromkeys(
            [resolution.name for resolution in metadata.resolutions]
            + [resolution.name_original for resolution in metadata.resolutions]
            + WRONG
        )
    )
    probes: list[str | list[str]] = []
    for name in names:
        probes += [name, f"{name}/zzz", f"{name}/zzz/zzz", [name, f"{name}/zzz/zzz"], [f"{name}/zzz", "zzz/zzz"]]
    return probes


def _strings_written(text: str) -> list[str]:
    """Give the strings a text says to write: those quoted in a `Write ...` sentence, without the `<name>` ones."""
    strings: list[str] = []
    for sentence in re.findall(r"(?<![\w'])[Ww]rite ((?:'[^']+'(?:, | or |; )?)+)", text):
        strings += [string for string in re.findall(r"'([^']+)'", sentence) if "<" not in string]
    return strings


def test_every_string_a_refusal_says_to_write_is_a_request_that_resolves() -> None:
    """On every network and every probe of the resolution slot: what the text says to write is accepted."""
    told = 0
    for provider, network in _networks():
        try:
            metadata = Wetterdienst.resolve(provider, network).metadata
        except ImportError:
            continue
        for probe in _resolution_probes(metadata):
            try:
                parse_parameters(probe, metadata)
            except InvalidParameterError as e:
                for string in _strings_written(str(e)):
                    told += 1
                    if string.count("/") == 1:
                        assert parse_parameters(string, metadata), (provider, network, probe, string)
    assert told > 1000


def test_every_text_of_the_resolution_slot_of_every_network_is_under_the_limit() -> None:
    """The longest, with what a request adds, on every network: the cut of a tool error is 1,000 characters."""
    longest = (0, "")
    for provider, network in _networks():
        try:
            metadata = Wetterdienst.resolve(provider, network).metadata
        except ImportError:
            continue
        for probe in _resolution_probes(metadata):
            try:
                parse_parameters(probe, metadata)
            except InvalidParameterError as e:
                text = f"{e}{ON_UNKNOWN_SUFFIX}"
                longest = max(longest, (len(text), f"{provider}/{network}: {probe!r}"))
    assert longest[0] < UNKNOWN_NAME_LIMIT, longest


# --- the surfaces --------------------------------------------------------------------------------------------------

SURFACES = [
    pytest.param(
        "meteofrance",
        "synop",
        "hourly/synop",
        "Write 'subdaily/data' or 'subdaily/data/<name>'.",
        id="synop-hourly",
    ),
    pytest.param(
        "meteofrance",
        "synop",
        "hourly/data",
        "Write 'subdaily/data' or 'subdaily/data/<name>'.",
        id="synop-hourly-data",
    ),
    pytest.param(
        "meteofrance",
        "observation",
        "daily",
        "'daily' is a resolution of this network; write 'daily/core' (datasets: core, others) or 'daily/core/<name>'.",
        id="observation-bare-daily",
    ),
    pytest.param(
        "dwd",
        "observation",
        "daily",
        "write 'daily/climate_summary' (datasets: climate_summary, ",
        id="dwd-bare-daily",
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
