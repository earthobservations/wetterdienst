# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the reference page of each endpoint to the OpenAPI document (GH-5030).

A page lists its parameters between `<!-- parameters -->` and `<!-- /parameters -->`, one entry each:

    - **`name`** · type · required | default `x` | optional

      One sentence. Example: `name=value`

The name, the type with its allowed values and bounds, and the default are what the document says. A parameter that is
added, removed or retyped fails here until the page follows. The sentences are written by hand.

A parameter that the page of `values` has as well is described in the same words, unless `OWN_WORDS` says that the
endpoint treats it differently.

A page of several routes (the two of the radar, and those of the server) says in `SECTIONS` which of its `##` sections
holds the list of each route.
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

from wetterdienst.api import Wetterdienst
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.metadata.period import Period
from wetterdienst.model.metadata import parse_parameters
from wetterdienst.model.row_selection import ParameterNames, parse_row_selection
from wetterdienst.model.unit import UnitConverter
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.settings import Settings
from wetterdienst.ui.core import (
    AlertsRequest,
    AuthRequest,
    CoverageRequest,
    GlossaryRequest,
    HistoryRequest,
    IssuesRequest,
    KostraRequest,
    ProvidersRequest,
    RadarFrameRequest,
    RadarFramesRequest,
    RestInterpolationRequest,
    RestSummaryRequest,
    RestValuesRequest,
    SettingsRequest,
    StationIdsRequest,
    StationsRequest,
    StatisticsRequest,
    StormCellsRequest,
)
from wetterdienst.ui.problems import PROBLEMS, ProblemKind
from wetterdienst.util.datetime import parse_date_window, timestamp_parts

ROOT = Path(__file__).parent.parent
SNAPSHOT = ROOT / "tests" / "ui" / "openapi.snapshot.json"

_DOCS = ROOT / "docs" / "usage" / "restapi"

#: the page of each endpoint that has one, with the model its requests are read by
PAGES: dict[str, tuple[Path, type[BaseModel]]] = {
    "/api/v1/values": (_DOCS / "values.md", RestValuesRequest),
    "/api/v1/stations": (_DOCS / "stations.md", StationsRequest),
    "/api/v1/history": (_DOCS / "history.md", HistoryRequest),
    "/api/v1/station-ids": (_DOCS / "station-ids.md", StationIdsRequest),
    "/api/v1/interpolate": (_DOCS / "interpolate.md", RestInterpolationRequest),
    "/api/v1/summarize": (_DOCS / "summarize.md", RestSummaryRequest),
    "/api/v1/statistics": (_DOCS / "statistics.md", StatisticsRequest),
    "/api/v1/providers": (_DOCS / "providers.md", ProvidersRequest),
    "/api/v1/coverage": (_DOCS / "coverage.md", CoverageRequest),
    "/api/v1/glossary": (_DOCS / "glossary.md", GlossaryRequest),
    "/api/v1/issues": (_DOCS / "issues.md", IssuesRequest),
    "/api/v1/alerts": (_DOCS / "alerts.md", AlertsRequest),
    "/api/v1/storm-cells": (_DOCS / "storm-cells.md", StormCellsRequest),
    "/api/v1/kostra": (_DOCS / "kostra.md", KostraRequest),
    "/api/v1/radar/frames": (_DOCS / "radar.md", RadarFramesRequest),
    "/api/v1/radar/frame": (_DOCS / "radar.md", RadarFrameRequest),
    "/api/v1/auth": (_DOCS / "server.md", AuthRequest),
}

#: the `##` section that holds the list of a route whose page has more than one route
SECTIONS: dict[str, str] = {
    "/api/v1/radar/frames": "Parameters of the frame list",
    "/api/v1/radar/frame": "Parameters of one image",
    "/api/v1/auth": "Check credentials",
}

#: the routes of the server's page that have no list: the model of those that take a query
_SERVER_ROUTES: dict[str, type[BaseModel] | None] = {
    "/api/v1/version": None,
    "/api/v1/settings": SettingsRequest,
    "/api/v1/auth": AuthRequest,
}

#: the pages of a topic whose calls go to a route that has a page of its own
TOPIC_PAGES: dict[str, str] = {"choose-the-rows.md": "/api/v1/values"}

#: the routes that answer for one point between stations
_ESTIMATES = ("/api/v1/interpolate", "/api/v1/summarize")

#: the parameters of `values` that an endpoint treats differently, so that its page has words of its own for them
OWN_WORDS: dict[str, set[str]] = {
    "/api/v1/stations": {
        "name",
        "rank",
        "all",
        "timestamp",
        "station_end_tolerance_days",
        "format",  # Parquet is of `values` alone
        "with_metadata",
    },
    "/api/v1/history": {"parameters", "format", "with_stations", "with_metadata", "pretty"},
    "/api/v1/station-ids": {"wmo_id", "wigos_id", "icao_id", "provider", "network", "format", "pretty"},
    "/api/v1/interpolate": {"timestamp", "latitude", "format", "with_stations", "with_metadata"},
    "/api/v1/summarize": {"timestamp", "latitude", "format", "with_stations", "with_metadata"},
    "/api/v1/statistics": {
        "timestamp",
        "timezone",
        "filter",
        "sort",
        "first",
        "by",
        "max_rows",
        "format",
        "pretty",
    },
    "/api/v1/providers": {"format", "pretty", "provider"},
    "/api/v1/coverage": {"format", "pretty"},
    "/api/v1/glossary": {"format"},
    "/api/v1/issues": {"format", "lead_time"},
    "/api/v1/alerts": {"format", "latitude", "name", "timestamp"},
    "/api/v1/storm-cells": {"distance", "format", "latitude", "timestamp"},
    "/api/v1/kostra": {"format", "latitude", "pretty"},
    "/api/v1/radar/frames": {"pretty"},
}

_LIST = re.compile(r"^<!-- parameters -->\n(.*?)^<!-- /parameters -->$", re.MULTILINE | re.DOTALL)
_ENTRY = re.compile(r"^- \*\*`(?P<name>\w+)`\*\* · (?P<type>[^·\n]+) · (?P<default>[^\n]+)$", re.MULTILINE)
_EXAMPLE = re.compile(r"Example: `([^`]+)`")


#: the keys of a parameter's schema that the type and the default of an entry say, or need not
_WORDED = {"type", "enum", "items", "minimum", "exclusiveMinimum", "maximum", "default", "title", "description"}
#: `uniqueItems` needs no words: a value given twice is read once
_WORDED |= {"additionalProperties", "uniqueItems"}
#: `deprecated` is said by the description of its entry
_WORDED |= {"deprecated"}


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


def _type(schema: dict) -> str:
    """Name the type of a parameter as the pages write it, with its allowed values or its bounds."""
    if "anyOf" in schema:
        (option,) = (option for option in schema["anyOf"] if option.get("type") != "null")
        schema = {key: value for key, value in schema.items() if key != "anyOf"} | option
    if "const" in schema:
        schema = {key: value for key, value in schema.items() if key != "const"} | {"enum": [schema["const"]]}
    # a constraint there are no words for must not go missing from a page without a word
    unknown = set(schema) - _WORDED
    assert not unknown, f"no words for {sorted(unknown)} of {schema}"
    items = schema.get("items", {})
    assert set(items) <= {"type", "enum"}, f"no words for the items of {schema}"
    if "enum" in items:
        return "list of " + ", ".join(f"`{value}`" for value in items["enum"])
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


def _entries(page: Path, route: str | None = None) -> list[tuple[str, str, str, str]]:
    """Give each entry of a page, or of the section of `route`: name, type, default and the text below it."""
    found = []
    text = page.read_text(encoding="utf8")
    if route in SECTIONS:
        (text,) = (part for part in re.split(r"^## ", text, flags=re.MULTILINE) if part.startswith(SECTIONS[route]))
    for block in _LIST.findall(text):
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
    entries = _entries(page, route)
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


#: what `statistics` needs beside the parameter of an example
_STATISTICS_BESIDE = {
    "year_start": {"by": "year"},
    "max_missing_run": {"max_missing": "10"},
    "sort": {"by": "year"},
    "first": {"sort": "count"},
    "per": {"sort": "count", "first": "1"},
    "reference": {"by": "year", "aggregate": "mean"},
    "normals": {"reference": "1991/2020", "by": "month", "aggregate": "mean"},
    "trend": {"by": "year", "aggregate": "mean"},
}


#: what the routes that do not select stations need beside the parameter of an example
_BESIDE: dict[str, dict[str, str]] = {
    "/api/v1/station-ids": {"wmo_id": "10381"},
    "/api/v1/providers": {},
    "/api/v1/coverage": {"provider": "dwd", "network": "observation"},
    "/api/v1/glossary": {},
    "/api/v1/issues": {"provider": "dwd", "network": "mosmix", "station": "10147"},
    "/api/v1/alerts": {},
    "/api/v1/storm-cells": {},
    "/api/v1/kostra": {"latitude": "52.52", "longitude": "13.4"},
    "/api/v1/radar/frames": {},
    "/api/v1/radar/frame": {"time": "2026-12-24T17:50:00Z"},
    "/api/v1/auth": {"provider": "metno", "network": "frost"},
}
#: the point an example of the warnings or storm cells needs
_POINT_OF_A_PLACE = {"latitude": "50.0", "longitude": "8.9"}
#: the parameters that only come together
_TOGETHER = (("latitude", "longitude"), ("left", "bottom", "right", "top"))


#: what an example's parameter is refused without
_NEEDED_BY = {"with_progress": {"format": "ndjson"}}


def _request_beside(route: str, name: str) -> dict[str, str]:
    """Give what a route that selects no stations needs beside the parameter `name` of an example."""
    beside = dict(_BESIDE[route])
    if name in ("wigos_id", "icao_id"):
        del beside["wmo_id"]
    if route in ("/api/v1/alerts", "/api/v1/storm-cells"):
        for group in _TOGETHER:
            if name in group:
                beside |= _POINT_OF_A_PLACE if "latitude" in group else _BOX
        if name == "distance":
            beside |= _POINT_OF_A_PLACE
    if route == "/api/v1/issues" and name == "lead_time":
        beside["network"] = "dmo"
    return beside


def _request_for(route: str, name: str, value: str) -> dict[str, str]:
    if route in _BESIDE:
        return _request_beside(route, name) | {name: value}
    base = {"provider": "dwd", "network": "observation", "parameters": "daily/kl"}
    if route in _ESTIMATES:
        point = {} if name == "station" else {"latitude": "50.0", "longitude": "8.9"}
        return base | {"timestamp": "2022-01-02"} | point | {name: value}
    if route == "/api/v1/statistics":
        base |= {"aggregate": "count"} | _STATISTICS_BESIDE.get(name, {})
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
    if name in ("first", "by") and route != "/api/v1/statistics":
        selection |= {"sort": "value", "first": "1"}
    selection |= _NEEDED_BY.get(name, {})
    return base | selection | {name: value}


def _check_instant(name: str, value: str) -> None:
    """Check an instant that is text to the request model, and a frame's time, which lies on the 5 minutes."""
    instant = dt.datetime.fromisoformat(value)
    if name != "issue":
        assert (instant.minute % 5, instant.second, instant.microsecond) == (0, 0, 0), value


def _check_content(route: str, name: str, value: str) -> None:
    """Check what the request model takes as text and reads later: names of parameters, units, columns and times."""
    metadata = DwdObservationRequest.metadata
    daily = parse_parameters(["daily/climate_summary"], metadata)
    if name in ("provider", "network"):
        given = {"provider": "dwd", "network": "observation"} | _BESIDE.get(route, {}) | {name: value}
        assert Wetterdienst.resolve(given["provider"], given["network"])
    elif name in ("resolutions", "datasets"):
        names = {resolution.value.value for resolution in metadata} | {d.name for r in metadata for d in r}
        assert set(value.split(",")) <= names
    elif name == "parameters":
        assert parse_parameters(value.split(","), metadata)
    elif name == "periods":
        assert [Period(period) for period in value.split(",")]
    elif name == "timestamp":
        assert [parse_date_window(part) for part in timestamp_parts(value)]
    elif name == "issue" or (route == "/api/v1/radar/frame" and name in ("time", "run")):
        _check_instant(name, value)
    elif name == "unit_targets":
        UnitConverter().update_targets(json.loads(value))
    elif name == "limits":
        assert set(json.loads(value)) <= set(PARAMETERS)
    elif name in ("filter", "sort", "by") and route != "/api/v1/statistics":
        options = {"sort": "value", "first": "1"} if name == "by" else {}
        names = ParameterNames.of(daily, humanize=True)
        assert parse_row_selection(**options | {name: value}, parameters=names)


@pytest.mark.parametrize("page", [page for page, _ in PAGES.values()] + [_DOCS / name for name in TOPIC_PAGES])
def test_the_errors_of_the_page_are_kinds_with_that_status(page: Path) -> None:
    """Test that each row of the error table names kinds of problem the API answers with that status."""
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


def _stated_limits(text: str) -> dict[str, list[str]]:
    """Give the numbers a page states as limits of the hosted server, by the setting each is the default of."""
    patterns = {
        "restapi_max_stations": r"up to ([\d,]+) stations",
        "restapi_max_rows": r"up to ([\d,]+) rows",
        "restapi_max_stream_rows": r"([\d,]+) (?:as a stream|estimated readings)",
        "restapi_max_groups": r"up to ([\d,]+) groups",
        "restapi_timeout": r"has ([\d,]+) seconds",
    }
    return {setting: re.findall(pattern, text) for setting, pattern in patterns.items()}


@pytest.mark.parametrize("route", PAGES)
def test_the_limits_of_the_page_are_the_defaults(route: str) -> None:
    """Test that the limits a page states for the hosted server are those a server has unless told otherwise."""
    settings = Settings()
    stated = _stated_limits(" ".join(PAGES[route][0].read_text(encoding="utf8").split()))
    for setting, numbers in stated.items():
        for number in numbers:
            assert float(number.replace(",", "")) == getattr(settings, setting), f"{setting}: the page says {number}"
    estimate = {"restapi_max_stations", "restapi_max_rows", "restapi_timeout"}
    expected = {
        "/api/v1/values": set(stated) - {"restapi_max_groups"},
        "/api/v1/interpolate": estimate,
        "/api/v1/summarize": estimate,
        "/api/v1/statistics": {
            "restapi_max_stations",
            "restapi_max_stream_rows",
            "restapi_max_groups",
            "restapi_timeout",
        },
        "/api/v1/stations": {"restapi_max_rows", "restapi_max_stream_rows", "restapi_timeout"},
        "/api/v1/history": {"restapi_max_stations", "restapi_timeout"},
        "/api/v1/station-ids": set(),
    }.get(route, set())
    # a sentence reworded so that its number is no longer read would leave the number held by nothing
    assert {setting for setting, numbers in stated.items() if numbers} == expected


@pytest.mark.parametrize("name", TOPIC_PAGES)
def test_the_limits_of_a_topic_page_are_the_defaults(name: str) -> None:
    """Test the limits a page about a topic states for the hosted server, as those of the endpoint pages."""
    settings = Settings()
    stated = _stated_limits(" ".join((_DOCS / name).read_text(encoding="utf8").split()))
    assert any(stated.values()), "no limit is read"
    for setting, numbers in stated.items():
        for number in numbers:
            assert float(number.replace(",", "")) == getattr(settings, setting), f"{setting}: the page says {number}"


@pytest.mark.parametrize("name", TOPIC_PAGES)
def test_the_entries_of_a_topic_page_are_parameters_of_its_route(name: str) -> None:
    """Test that the parameters a page about a topic lists have the type, default and examples of its route."""
    route = TOPIC_PAGES[name]
    entries = _entries(_DOCS / name)
    assert entries, "the page lists no parameter"
    assert len(entries) == len({entry for entry, *_ in entries}), "a parameter is listed twice"
    documented = _documented(route)
    assert {entry: (kind, default) for entry, kind, default, _ in entries} == {
        entry: documented[entry] for entry, *_ in entries
    }
    _check_examples(_DOCS / name, route, PAGES[route][1])


def _sentences(page: Path, route: str | None = None) -> dict[str, str]:
    """Give what a page says of each parameter, without its example."""
    return {name: " ".join(text.split("Example:")[0].split()) for name, _, _, text in _entries(page, route)}


@pytest.mark.parametrize("route", [route for route in PAGES if route != "/api/v1/values"])
def test_a_shared_parameter_has_the_words_of_values(route: str) -> None:
    """Test that a parameter `values` has as well is described as there, or is listed as one with its own words."""
    reference = _sentences(PAGES["/api/v1/values"][0])
    own = _sentences(PAGES[route][0], route)
    differing = {name for name in set(own) & set(reference) if own[name] != reference[name]}
    assert differing == OWN_WORDS.get(route, set())


@pytest.mark.parametrize("route", PAGES)
def test_each_example_of_a_parameter_is_accepted(route: str) -> None:
    """Test that every entry has an example, of its own parameter, which the request model accepts."""
    page, model = PAGES[route]
    _check_examples(page, route, model)


def _check_examples(page: Path, route: str, model: type[BaseModel]) -> None:
    for name, _, _, text in _entries(page, route):
        example = _EXAMPLE.search(text)
        assert example, f"{name} has no example"
        given, _, value = example[1].partition("=")
        assert given == name, f"the example of {name} is one of {given}"
        model.model_validate(_request_for(route, name, value))
        _check_content(route, name, value)


@pytest.mark.parametrize("route", PAGES)
def test_each_call_of_the_page_is_accepted(route: str) -> None:
    """Test that every `curl` call of the page asks for something the request model accepts."""
    page, model = PAGES[route]
    _check_calls(page, route, model)


@pytest.mark.parametrize("name", TOPIC_PAGES)
def test_each_call_of_a_topic_page_is_accepted(name: str) -> None:
    """Test that the calls of a page about a topic are accepted by the route they go to."""
    route = TOPIC_PAGES[name]
    _check_calls(_DOCS / name, route, PAGES[route][1])


def _path_of(call: str) -> str:
    (url,) = (word for word in shlex.split(call) if word.startswith("https://"))
    return urlsplit(url).path


def test_the_calls_of_the_server_page_are_accepted() -> None:
    """Test the calls of the routes the server's page has no list for, which `_check_calls` does not reach."""
    text = PAGES["/api/v1/auth"][0].read_text(encoding="utf8").replace("\\\n", " ")
    calls = [line for line in text.splitlines() if line.startswith("curl ")]
    assert {_path_of(call) for call in calls} == set(_SERVER_ROUTES)
    for call in calls:
        words = shlex.split(call)
        model = _SERVER_ROUTES[_path_of(call)]
        query = [pair for flag, word in itertools.pairwise(words) if flag == "-d" for pair in parse_qsl(word)]
        query += [tuple(word.split("=", 1)) for flag, word in itertools.pairwise(words) if flag == "--data-urlencode"]
        if model is None:
            assert not query, call
        else:
            model.model_validate(dict(query))


def _check_calls(page: Path, route: str, model: type[BaseModel]) -> None:
    text = page.read_text(encoding="utf8").replace("\\\n", " ")
    calls = [line for line in text.splitlines() if line.startswith("curl ")]
    assert calls, "the page has no call"
    shared = [other for other, (where, _) in PAGES.items() if where == page] + (
        list(_SERVER_ROUTES) if page == PAGES["/api/v1/auth"][0] else []
    )
    if route in SECTIONS:
        calls = [call for call in calls if _path_of(call) == route]
        assert calls, f"the page has no call of {route}"
        assert all(_path_of(line) in shared for line in text.splitlines() if line.startswith("curl "))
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
        asked = dict(query)
        model.model_validate(asked)
        # the model takes the names as text: a call that misspells a network or a dataset would be refused later
        if "provider" in asked and "network" in asked:
            metadata = Wetterdienst.resolve(asked["provider"], asked["network"]).metadata
            if "parameters" in asked:
                assert parse_parameters(asked["parameters"].split(","), metadata), call
