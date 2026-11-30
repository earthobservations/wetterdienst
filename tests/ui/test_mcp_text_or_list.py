# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The tools take `parameters` and `stations` as a text or as a list, and their description shows a list (GH-4319).

The route takes a query list, which its document spells comma-separated (`explode: false`), and a model that reads
"comma-separated" writes a text where the schema says array: `"parameters": "daily/kl"` is refused by the client
before the server. The input schema of every tool that has `parameters` says string or array of strings
(`ui.mcp._TEXT_OR_LIST`), and a text goes to the route as it is: a single `daily/kl` and a comma-separated
`daily/kl,daily/more_precip` are the request the list is, and so is a text that is the JSON of a list of texts
(`["daily/kl"]`, read by `ui.mcp._read_json_lists`; any other text is left as it is). Only the tools' copy of the
OpenAPI document changes: REST, its snapshot, the command line and Python do not.

`stations` (GH-4318) is the same: `"01048"` and `"01048,04411"` are the request that `["01048"]` and
`["01048", "04411"]` are (the route splits a text at commas and strips each item, as it does for a list of them), and a
text that is the JSON of a list is that list. It may be `null` (it is not required), which stays.

Offline: the REST app is stood in for by one that answers every route with a csv and records the query it got.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastmcp")

from tests.ui.test_mcp_object_argument import _make_calls
from tests.ui.test_mcp_slim_schemas import _query_parameters, _tools
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import (
    _SHORT_DESCRIPTION_OF,
    _TEXT_OR_LIST,
    _TEXT_OR_LIST_OF,
    _accept_text_or_list,
    build_mcp_server,
)

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: the tools whose route has `parameters`
TOOLS = ("history", "interpolate", "stations", "statistics", "summarize", "values")

#: the tools whose route has `stations`, the list of station ids (`interpolate` and `summarize` take one `station`)
STATIONS_TOOLS = ("history", "stations", "statistics", "values")

#: what the tools say of `parameters`: the sentence of the REST text, with a list for "comma-separated"
DESCRIPTION = (
    "Parameters as 'resolution/dataset' (e.g. 'daily/kl') or 'resolution/dataset/parameter' (e.g. "
    "'daily/climate_summary/temperature_air_mean_2m'); multiple allowed, as a list: "
    '["daily/kl", "daily/more_precip"]. '
    "Names differ by provider and network: list them with `coverage`."
)

#: the schema of `parameters` in each tool's input schema
SCHEMA = {
    "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
    "title": "Parameters",
    "description": DESCRIPTION,
}

#: what the tools say of `stations`: the sentence of the REST text, with a list in its example
STATIONS_DESCRIPTION = 'Station ids, as a list, e.g. ["01048"] or ["01048", "04411"].'

#: the schema of `stations` in each tool's input schema: it may be null, which stays
STATIONS_SCHEMA = {
    "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}, {"type": "null"}],
    "title": "Stations",
    "description": STATIONS_DESCRIPTION,
}


def _rest_text(tool: str, option: str = "parameters") -> str:
    parameter = _query_parameters(tool)[option]
    return parameter["schema"].get("description") or parameter.get("description", "")


def _arguments(tool: str, parameters: Any, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Give a call of the tool that needs nothing but a `parameters` of the given form, in csv, and `more`."""
    schema = _tools()[tool].input_schema
    arguments: dict[str, Any] = {}
    for name in schema.get("required", ()):
        if name == "parameters":
            arguments[name] = parameters
        else:
            arguments[name] = _tools()[tool].input_schema["properties"][name].get("enum", ["x"])[0]
    if "format" in schema["properties"]:
        arguments["format"] = "csv"
    return {**arguments, **more}


def test_every_tool_with_parameters_is_listed_and_no_other_is() -> None:
    """A tool that later gets `parameters` is a decision: it fails here until it is listed or left out on purpose."""
    with_parameters = {name for name, tool in _tools().items() if "parameters" in tool.input_schema["properties"]}

    assert with_parameters == set(TOOLS)
    assert {tool for entry in _TEXT_OR_LIST if entry.option == "parameters" for tool in entry.tools} == set(TOOLS)


def test_every_tool_with_stations_is_listed_and_no_other_is() -> None:
    """`stations` is the list of ids of four tools; the single `station` of interpolate and summarize is no list."""
    with_stations = {name for name, tool in _tools().items() if "stations" in tool.input_schema["properties"]}

    assert with_stations == set(STATIONS_TOOLS)
    assert {tool for entry in _TEXT_OR_LIST if entry.option == "stations" for tool in entry.tools} == set(
        STATIONS_TOOLS
    )
    for tool in ("interpolate", "summarize"):
        assert "station" in _tools()[tool].input_schema["properties"]


@pytest.mark.parametrize("tool", TOOLS)
def test_the_schema_of_parameters_is_a_text_or_a_list_and_describes_a_list(tool: str) -> None:
    """The type is a string or an array of strings and the description gives a list, in each tool."""
    schema = _tools()[tool].input_schema

    assert schema["properties"]["parameters"] == SCHEMA
    assert "parameters" in schema["required"]
    assert _TEXT_OR_LIST_OF[tool, "parameters"] == DESCRIPTION


@pytest.mark.parametrize("tool", TOOLS)
def test_parameters_says_its_names_differ_and_come_from_coverage(tool: str) -> None:
    """The sentence is appended to the REST one, not put before it (a bare example first tripled unquoted calls).

    The pointer is only as good as the tool it names: `coverage` takes the `provider` and `network` whose parameters
    it lists (GH-4318, GH-4319).
    """
    description = _tools()[tool].input_schema["properties"]["parameters"]["description"]

    assert description.startswith("Parameters as 'resolution/dataset' (e.g. 'daily/kl')")
    assert description.endswith("Names differ by provider and network: list them with `coverage`.")
    assert {"provider", "network"} <= set(_tools()["coverage"].input_schema["properties"])


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_the_schema_of_stations_is_a_text_or_a_list_or_null_and_describes_a_list(tool: str) -> None:
    """The type is a string, an array of strings or null and the description gives a list, in each tool."""
    schema = _tools()[tool].input_schema

    assert schema["properties"]["stations"] == STATIONS_SCHEMA
    assert "stations" not in schema.get("required", ())
    assert _TEXT_OR_LIST_OF[tool, "stations"] == STATIONS_DESCRIPTION


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_the_description_of_stations_changes_only_the_example(tool: str) -> None:
    """The REST sentence is `Station ids, comma-separated, e.g. ...`: the opening is kept, the example is a list."""
    rest = _rest_text(tool, "stations")

    assert rest == "Station ids, comma-separated, e.g. '01048' or '01048,04411'."
    assert STATIONS_DESCRIPTION.startswith("Station ids, ")
    assert "comma-separated" not in STATIONS_DESCRIPTION
    assert len(STATIONS_DESCRIPTION) <= len(rest) + 10


def test_the_description_keeps_the_sentence_of_the_rest_text_and_opens_with_it() -> None:
    """The structure of the REST sentence stays: a text that opened with a bare example tripled the unquoted values."""
    for tool in TOOLS:
        rest = _rest_text(tool)
        assert rest.endswith("multiple allowed, comma-separated."), tool
        prefix = rest.removesuffix("comma-separated.")
        assert DESCRIPTION.startswith(prefix), tool
        assert DESCRIPTION.startswith("Parameters as 'resolution/dataset'")
        assert "comma-separated" not in DESCRIPTION


def test_the_example_names_datasets_of_dwd_observation_that_exist() -> None:
    """`daily/kl` and `daily/more_precip` are datasets of dwd/observation, named as a request writes them."""
    from wetterdienst import Wetterdienst  # noqa: PLC0415

    request = Wetterdienst.resolve("dwd", "observation")
    names = {
        dataset.name_original
        for resolution in request.metadata
        if resolution.name == "daily"
        for dataset in resolution.datasets
    }

    assert {"kl", "more_precip"} <= names


def test_a_text_is_read_again_when_the_rest_text_changes() -> None:
    """The entry holds the fingerprint of the REST text it was written against: a change fails here, to be read."""
    for entry in _TEXT_OR_LIST:
        for tool in entry.tools:
            fingerprint = hashlib.sha256(_rest_text(tool, entry.option).encode()).hexdigest()[:12]
            assert fingerprint == entry.of, (
                f"the REST text of `{tool}.{entry.option}` changed: re-read the text of `_TEXT_OR_LIST` "
                f"(and write {fingerprint} as its `of`)"
            )


def test_rest_keeps_its_array_and_its_snapshot_after_a_server_is_built() -> None:
    """The REST document, its snapshot included, says array and comma-separated still: the tools use a copy."""
    build_mcp_server(restapi.app)
    snapshot = json.loads((Path(__file__).parent / "openapi.snapshot.json").read_text(encoding="utf-8"))
    for tool in TOOLS:
        live = _query_parameters(tool)["parameters"]
        pinned = next(
            p
            for p in snapshot["paths"][f"/api/v1/{tool.replace('_', '-')}"]["get"]["parameters"]
            if p["name"] == "parameters"
        )
        assert live["schema"]["type"] == "array", tool
        assert live["schema"]["items"] == {"type": "string"}, tool
        assert live["explode"] is False, tool
        assert live["schema"]["description"].endswith("comma-separated."), tool
        assert live == pinned, tool


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_rest_keeps_the_array_of_stations_and_its_snapshot_after_a_server_is_built(tool: str) -> None:
    """The REST document says array, `explode: false` and comma-separated for `stations` still: the tools use a copy."""
    build_mcp_server(restapi.app)
    snapshot = json.loads((Path(__file__).parent / "openapi.snapshot.json").read_text(encoding="utf-8"))
    live = _query_parameters(tool)["stations"]
    pinned = next(
        p
        for p in snapshot["paths"][f"/api/v1/{tool.replace('_', '-')}"]["get"]["parameters"]
        if p["name"] == "stations"
    )

    assert [member.get("type") for member in live["schema"]["anyOf"]] == ["array", "null"]
    assert live["schema"]["anyOf"][0]["items"] == {"type": "string"}
    assert live["explode"] is False
    assert live["schema"]["description"] == "Station ids, comma-separated, e.g. '01048' or '01048,04411'."
    assert live == pinned


@pytest.mark.parametrize("tool", TOOLS)
def test_a_text_a_comma_separated_text_and_a_list_are_one_request(tool: str) -> None:
    """The route gets one `parameters` for a text and for the list of it, for one dataset and for two."""
    calls = [
        (tool, _arguments(tool, "daily/kl")),
        (tool, _arguments(tool, ["daily/kl"])),
        (tool, _arguments(tool, "daily/kl,daily/more_precip")),
        (tool, _arguments(tool, ["daily/kl", "daily/more_precip"])),
    ]

    results, seen, counts = _make_calls(calls)

    # a result is `None` where the stand-in's csv is no answer of the tool's schema: the route was asked all the same
    assert counts == [1, 1, 1, 1]
    assert all(result is None or not result.is_error for result in results), results
    assert [query["parameters"] for query in seen] == [
        "daily/kl",
        "daily/kl",
        "daily/kl,daily/more_precip",
        "daily/kl,daily/more_precip",
    ]
    # nothing else differs between a text and a list
    assert seen[0] == seen[1]
    assert seen[2] == seen[3]


@pytest.mark.parametrize("tool", TOOLS)
def test_a_json_text_of_a_list_of_texts_is_the_list(tool: str) -> None:
    """A text that is a JSON array of strings is read as that list, in each tool: the request is the list's."""
    forms = [
        '["daily/kl"]',
        ' ["daily/kl"] ',
        '["daily/kl", "daily/more_precip"]',
        '["daily/kl","daily/more_precip"]',
        '[\n  "daily/kl",\n  "daily/more_precip"\n]',
    ]

    _, seen, counts = _make_calls([(tool, _arguments(tool, form)) for form in forms])
    _, listed, _ = _make_calls([(tool, _arguments(tool, ["daily/kl", "daily/more_precip"]))])

    assert counts == [1] * len(forms)
    assert [query["parameters"] for query in seen] == [
        "daily/kl",
        "daily/kl",
        "daily/kl,daily/more_precip",
        "daily/kl,daily/more_precip",
        "daily/kl,daily/more_precip",
    ]
    assert seen[2] == seen[3] == seen[4] == listed[0]


@pytest.mark.parametrize("tool", TOOLS)
def test_a_text_that_is_no_json_array_of_texts_is_left_as_it_is(tool: str) -> None:
    """A JSON array of numbers, a broken one, an object and a plain text are sent unchanged.

    The route then reads them as it reads any text and answers them itself: `[1, 2]` is the parameters `[1` and `2]`,
    which it refuses as a resolution not found, `[not json` as a parameter it cannot parse (both a 400 of the route).
    """
    texts = ["[1, 2]", "[not json", '["daily/kl", 1]', '{"a": "b"}', '[["daily/kl"]]', "daily/kl, daily/more_precip"]

    _, seen, counts = _make_calls([(tool, _arguments(tool, text)) for text in texts])

    assert counts == [1] * len(texts)
    assert [query["parameters"] for query in seen] == texts


def test_only_the_options_of_the_table_are_read_as_json() -> None:
    """Another argument that is a text of a JSON array (`region`) is left alone by the tool that takes it."""
    arguments = _arguments("values", "daily/kl", region='["Bayern"]')

    _, seen, _ = _make_calls([("values", arguments)])

    assert seen[0]["region"] == '["Bayern"]'


#: what a model writes for `stations`, and the `stations` the route is sent (a list is joined with commas)
_STATIONS_FORMS = [
    ("01975", "01975"),
    (["01975"], "01975"),
    ("01975,00433", "01975,00433"),
    (["01975", "00433"], "01975,00433"),
    ('["01975"]', "01975"),
    ('["01975", "00433"]', "01975,00433"),
    ('["01975","00433"]', "01975,00433"),
    (' ["01975", "00433"] ', "01975,00433"),
    ('[\n  "01975",\n  "00433"\n]', "01975,00433"),
]


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_stations_as_a_text_a_comma_text_a_list_and_a_json_text_are_one_request(tool: str) -> None:
    """The route gets one `stations` for the text, the comma-separated text, the list and the JSON text of it."""
    calls = [(tool, _arguments(tool, "daily/kl", stations=given)) for given, _ in _STATIONS_FORMS]

    results, seen, counts = _make_calls(calls)

    assert counts == [1] * len(calls)
    assert all(result is None or not result.is_error for result in results), results
    assert [query["stations"] for query in seen] == [sent for _, sent in _STATIONS_FORMS]
    # nothing else differs between the forms
    others = [{k: v for k, v in query.items() if k != "stations"} for query in seen]
    assert all(other == others[0] for other in others)


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_stations_left_out_or_null_is_not_sent(tool: str) -> None:
    """`null` is what a model that has no ids sends: nothing is sent to the route for it."""
    calls = [(tool, _arguments(tool, "daily/kl")), (tool, _arguments(tool, "daily/kl", stations=None))]

    _, seen, counts = _make_calls(calls)

    assert counts == [1, 1]
    assert "stations" not in seen[0]
    assert "stations" not in seen[1]


@pytest.mark.parametrize("tool", STATIONS_TOOLS)
def test_a_stations_text_that_is_no_json_array_of_texts_is_left_as_it_is(tool: str) -> None:
    """A JSON array of numbers, a broken one and a nested one are sent unchanged, for the route to answer."""
    texts = ["[1975]", "[not json", '["01975", 1]', '[["01975"]]']

    _, seen, counts = _make_calls([(tool, _arguments(tool, "daily/kl", stations=text)) for text in texts])

    assert counts == [1] * len(texts)
    assert [query["stations"] for query in seen] == texts


def test_the_route_reads_a_text_of_station_ids_as_the_list_of_them() -> None:
    """The request models of the four routes split a text at commas and strip each id, as the list of them reads."""
    from wetterdienst.ui.core import HistoryRequest, StationsRequest, StatisticsRequest, ValuesRequest  # noqa: PLC0415

    for model in (StationsRequest, HistoryRequest, ValuesRequest, StatisticsRequest):
        assert model.validate_stations("01975") == ["01975"], model
        assert model.validate_stations("01975,00433") == ["01975", "00433"], model
        assert model.validate_stations("01975, 00433") == ["01975", "00433"], model
        assert model.validate_stations(["01975", "00433"]) == ["01975", "00433"], model
        assert model.validate_stations(None) is None, model


def test_the_rest_schema_of_each_option_is_an_array_of_texts() -> None:
    """The fingerprint holds the REST text only: the type the tools replace is held here, so it is an array."""
    for entry in _TEXT_OR_LIST:
        for tool in entry.tools:
            schema = _query_parameters(tool)[entry.option]["schema"]
            # the REST schema stays an array (or an array or null): it must not become text-or-list
            assert {member.get("type") for member in schema.get("anyOf", [schema])} <= {"array", "null"}, (
                tool,
                entry.option,
            )
            # an option that may be null is an `anyOf` of the array and null
            array = next(member for member in schema.get("anyOf", [schema]) if member.get("type") == "array")
            assert array["items"] == {"type": "string"}, (tool, entry.option)


def test_the_instructions_say_an_argument_that_takes_several_takes_a_list() -> None:
    """The instructions no longer say "comma-separated", which a model wrote as a bare text."""
    from wetterdienst.ui.mcp import INSTRUCTIONS  # noqa: PLC0415

    assert "is plural and takes a list." in INSTRUCTIONS
    assert "comma-separated" not in INSTRUCTIONS
    assert len(INSTRUCTIONS) < 7800


def test_no_option_has_a_short_description_and_a_text_or_list_entry() -> None:
    """An option is changed by one table: `_slim_for_tools` would apply the second silently over the first."""
    assert not set(_TEXT_OR_LIST_OF) & set(_SHORT_DESCRIPTION_OF)


def test_an_option_that_may_be_null_stays_so() -> None:
    """The members of an existing `anyOf` that say null are kept beside the text and the array."""
    parameter = {
        "name": "x",
        "in": "query",
        "schema": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}], "description": "old"},
        "description": "old",
    }

    _accept_text_or_list(parameter, "new")

    assert parameter["schema"]["anyOf"] == [
        {"type": "string"},
        {"type": "array", "items": {"type": "string"}},
        {"type": "null"},
    ]
    assert parameter["schema"]["description"] == parameter["description"] == "new"
