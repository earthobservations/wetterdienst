# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the reference page of each endpoint to the OpenAPI document (GH-5030).

A page lists its parameters between `<!-- parameters -->` and `<!-- /parameters -->`, one entry each:

    - **`name`** · type · required | default `x` | optional

      One sentence. Example: `name=value`

The name, the type with its allowed values and bounds, and the default are what the document says. A parameter that is
added, removed or retyped fails here until the page follows. The sentences are written by hand.
"""

import datetime as dt
import itertools
import json
import re
import shlex
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from pydantic import BaseModel

from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.metadata.period import Period
from wetterdienst.model.metadata import parse_parameters
from wetterdienst.model.row_selection import ParameterNames, parse_row_selection
from wetterdienst.model.unit import UnitConverter
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.settings import Settings
from wetterdienst.ui.core import ValuesRequest, timestamp_parts
from wetterdienst.ui.problems import PROBLEMS, ProblemKind
from wetterdienst.util.datetime import parse_date_window

ROOT = Path(__file__).parent.parent
SNAPSHOT = ROOT / "tests" / "ui" / "openapi.snapshot.json"

#: the page of each endpoint that has one, with the model its requests are read by
PAGES: dict[str, tuple[Path, type[BaseModel]]] = {
    "/api/v1/values": (ROOT / "docs" / "usage" / "restapi" / "values.md", ValuesRequest),
}

_LIST = re.compile(r"^<!-- parameters -->\n(.*?)^<!-- /parameters -->$", re.MULTILINE | re.DOTALL)
_ENTRY = re.compile(r"^- \*\*`(?P<name>\w+)`\*\* · (?P<type>[^·\n]+) · (?P<default>[^\n]+)$", re.MULTILINE)
_EXAMPLE = re.compile(r"Example: `([^`]+)`")


#: the keys of a parameter's schema that the type and the default of an entry say, or need not
_WORDED = {"type", "enum", "items", "minimum", "exclusiveMinimum", "maximum", "default", "title", "description"}
_WORDED |= {"additionalProperties"}


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


def _type(schema: dict) -> str:
    """Name the type of a parameter as the pages write it, with its allowed values or its bounds."""
    if "anyOf" in schema:
        (option,) = (option for option in schema["anyOf"] if option.get("type") != "null")
        schema = {key: value for key, value in schema.items() if key != "anyOf"} | option
    # a constraint there are no words for must not go missing from a page without a word
    unknown = set(schema) - _WORDED
    assert not unknown, f"no words for {sorted(unknown)} of {schema}"
    assert set(schema.get("items", {})) <= {"type"}, f"no words for the items of {schema}"
    if "enum" in schema:
        return "one of " + ", ".join(f"`{value}`" for value in schema["enum"])
    name = {
        "string": "text",
        "array": "list",
        "boolean": "true or false",
        "integer": "whole number",
        "number": "number",
        "object": "JSON object",
    }[schema["type"]]
    low, above, high = (schema.get(key) for key in ("minimum", "exclusiveMinimum", "maximum"))
    if low is not None and high is not None:
        return f"{name}, {_number(low)} to {_number(high)}"
    if above is not None:
        return f"{name}, above {_number(above)}" + (f", at most {_number(high)}" if high is not None else "")
    if low is not None:
        return f"{name}, {_number(low)} or more"
    assert high is None, f"no words for a parameter with a maximum alone: {schema}"
    return name


def _default(parameter: dict) -> str:
    if parameter.get("required"):
        return "required"
    default = parameter["schema"].get("default")
    if default is None:
        return "optional"
    return f"default `{json.dumps(default) if isinstance(default, bool) else default}`"


def _documented(route: str) -> dict[str, tuple[str, str]]:
    document = json.loads(SNAPSHOT.read_text(encoding="utf8"))
    return {
        parameter["name"]: (_type(parameter["schema"]), _default(parameter))
        for parameter in document["paths"][route]["get"]["parameters"]
    }


def _entries(page: Path) -> list[tuple[str, str, str, str]]:
    """Give each entry of a page: name, type, default and the text below its first line."""
    found = []
    for block in _LIST.findall(page.read_text(encoding="utf8")):
        matches = list(_ENTRY.finditer(block))
        # a line that starts an item and is no entry would be a parameter the test does not see
        assert len(matches) == len(re.findall(r"^- ", block, re.MULTILINE)), f"an item is no entry in:\n{block}"
        ends = [match.start() for match in matches[1:]] + [len(block)]
        found += [
            (match["name"], match["type"], match["default"], block[match.end() : end])
            for match, end in zip(matches, ends, strict=True)
        ]
    return found


@pytest.mark.parametrize("route", PAGES)
def test_the_page_lists_the_parameters_of_the_document(route: str) -> None:
    """Test that the page has one entry for each parameter, with its type and default, and no other."""
    page, _ = PAGES[route]
    entries = _entries(page)
    names = [name for name, *_ in entries]
    assert len(names) == len(set(names)), "a parameter is listed twice"
    documented = _documented(route)
    assert set(names) == set(documented), (
        f"missing from the page: {sorted(set(documented) - set(names))}, "
        f"no parameter of {route}: {sorted(set(names) - set(documented))}"
    )
    assert {name: (kind, default) for name, kind, default, _ in entries} == documented


#: what a request needs beside the parameter of an example for it to be one the server takes
_STATIONS = {"stations": "05779"}
_POINT = {"latitude": "50.73", "longitude": "13.75", "rank": "1"}
_BOX = {"left": "13", "bottom": "50", "right": "15", "top": "51"}
_SELECTING = ("stations", "name", "wmo_id", "wigos_id", "icao_id", "region", "all")


def _request_for(name: str, value: str) -> dict[str, str]:
    base = {"provider": "dwd", "network": "observation", "parameters": "daily/kl"}
    if name in _SELECTING:
        selection = {}
    elif name in _POINT or name == "distance":
        selection = dict(_POINT)
        if name == "distance":
            del selection["rank"]
    elif name in _BOX:
        selection = dict(_BOX)
    elif name == "name_threshold":
        selection = {"name": "Dresden"}
    else:
        selection = dict(_STATIONS)
    if name in ("first", "by"):
        selection |= {"sort": "value", "first": "1"}
    return base | selection | {name: value}


def _check_content(name: str, value: str) -> None:
    """Check what the request model takes as text and reads later: names of parameters, units, columns and times."""
    metadata = DwdObservationRequest.metadata
    daily = parse_parameters(["daily/climate_summary"], metadata)
    if name == "parameters":
        assert parse_parameters(value.split(","), metadata)
    elif name == "periods":
        assert [Period(period) for period in value.split(",")]
    elif name == "timestamp":
        assert [parse_date_window(part) for part in timestamp_parts(value)]
    elif name == "issue":
        dt.datetime.fromisoformat(value)
    elif name == "unit_targets":
        UnitConverter().update_targets(json.loads(value))
    elif name == "limits":
        assert set(json.loads(value)) <= set(PARAMETERS)
    elif name in ("filter", "sort", "by"):
        options = {"sort": "value", "first": "1"} if name == "by" else {}
        names = ParameterNames.of(daily, humanize=True)
        assert parse_row_selection(**options | {name: value}, parameters=names)


@pytest.mark.parametrize("route", PAGES)
def test_the_errors_of_the_page_are_kinds_with_that_status(route: str) -> None:
    """Test that each row of the error table names kinds of problem the API answers with that status."""
    page, _ = PAGES[route]
    rows = re.findall(r"^\| ([\d, ]+) \| (.+?) \| [^|]+ \|$", page.read_text(encoding="utf8"), re.MULTILINE)
    assert rows, "the page has no error table"
    for statuses, kinds in rows:
        given = {int(status) for status in statuses.split(",")}
        found = set()
        for kind in re.findall(r"`([\w-]+…?)`", kinds):
            if kind == "rate-limited":  # the web app's own, which the backend does not answer
                found.add(429)
            elif kind.endswith("…"):
                matching = [spec.status for name, spec in PROBLEMS.items() if name.value.startswith(kind[:-1])]
                assert matching, kind
                found.update(matching)
            else:
                found.add(PROBLEMS[ProblemKind(kind)].status)
        assert given <= found, (kinds, given, found)
        # a row that names a family by its start holds the statuses of the family it speaks of
        assert found <= given or "…" in kinds, (kinds, given, found)


def test_the_limits_of_the_page_are_the_defaults() -> None:
    """Test that the limits the page states for the hosted server are those a server has unless told otherwise."""
    settings = Settings()
    text = " ".join(PAGES["/api/v1/values"][0].read_text(encoding="utf8").split())
    for stated in (
        f"up to {settings.restapi_max_stations} stations",
        f"up to {settings.restapi_max_rows:,} rows as one body",
        f"{settings.restapi_max_stream_rows:,} as a stream",
        f"has {settings.restapi_timeout:g} seconds",
    ):
        assert stated in text, stated


@pytest.mark.parametrize("route", PAGES)
def test_each_example_of_a_parameter_is_accepted(route: str) -> None:
    """Test that every entry has an example, of its own parameter, which the request model accepts."""
    page, model = PAGES[route]
    for name, _, _, text in _entries(page):
        example = _EXAMPLE.search(text)
        assert example, f"{name} has no example"
        given, _, value = example[1].partition("=")
        assert given == name, f"the example of {name} is one of {given}"
        model.model_validate(_request_for(name, value))
        _check_content(name, value)


@pytest.mark.parametrize("route", PAGES)
def test_each_call_of_the_page_is_accepted(route: str) -> None:
    """Test that every `curl` call of the page asks for something the request model accepts."""
    page, model = PAGES[route]
    text = page.read_text(encoding="utf8").replace("\\\n", " ")
    calls = [line for line in text.splitlines() if line.startswith("curl ")]
    assert calls, "the page has no call"
    for call in calls:
        words = shlex.split(call)
        (url,) = (word for word in words if word.startswith("https://"))
        assert urlsplit(url).path == route, call
        query = parse_qsl(urlsplit(url).query)
        for flag, word in itertools.pairwise(words):
            if flag == "-d":
                query += parse_qsl(word)
            elif flag == "--data-urlencode":
                query.append(tuple(word.split("=", 1)))
        model.model_validate(dict(query))
