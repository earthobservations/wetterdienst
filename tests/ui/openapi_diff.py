# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Find what a change to the OpenAPI document breaks for a client that was written against an earlier one (GH-3131).

`tests/ui/test_openapi_snapshot.py` shows every change of the contract as a diff, and a diff can be approved by
accident. This compares the served document with that of the last release (`tests/ui/openapi.baseline.json`) and
names each thing the release offered that is gone or different, so that an approved removal fails a check.

The rule is that **the document must still offer all the baseline offered**, and must not ask more of a request.
What is offered is, by operation:

- the path and the method, and the `operationId`;
- each parameter by name and place, its type, its enum members, the members of an object, the items of an array, the
  alternatives of a union, and the `style` and `explode` of a list;
- each status of the responses, each media type and header of it, and the schema of its body down to its members,
  their types, enum members, union alternatives, and which of them are required.

A request is asked more of when a parameter is newly required, or becomes required, or a member of an object it takes
does, and when a parameter or a member of a request body takes **less** than it did:

- a changed `default`, as what an omitted parameter means is part of the contract (a missing default and a null one
  are the same);
- a tighter bound: a larger `minimum`, `exclusiveMinimum`, `minLength` or `minItems`, a smaller `maximum`,
  `exclusiveMaximum`, `maxLength` or `maxItems`, or a bound where there was none;
- a `pattern` that was added or changed (which of two patterns is the tighter cannot be told);
- an enum that dropped members, or one where there was none.

A response may not become **more** than it was either: a client generated from the document handles each alternative
of a union and no other, so a new alternative of a response (`array` that is now `array | null`, a member that may now
be `null`) is a finding, where the same widening of what a request takes is an addition (GH-3869). A response that
becomes **less** than it was is none: a typed client already handles the alternative that no longer comes (`number |
null` that is now `number`; GH-3889). An enum that is now a free string is a finding, a type change for a typed client;
a new enum member is not, except for the two enums that are closed (`CLOSED_RESPONSE_ENUMS`), and nor is a new
alternative that is only a constant or enum of a type the response already had (`{"const": "c"}` beside a string
enum), where one of another type (`{"const": null}`) is a new alternative (GH-3889). An enum that lost members is a
break of a request and none of a response (GH-3889).

Everything else is additive and passes: a new path, operation, optional parameter, member, status, enum member or
media type, a new alternative of what a request takes, and a looser bound or no pattern. The by-convention rule of the
compatibility policy is that a tighter default or bound is a break, and this is what holds it.

A `format` is part of the type of a member (GH-4892): `date-time` makes a generated client read a string as a date, so
one that is added, changed or taken away is a finding, of a request and of a response.

Not compared: titles, descriptions and examples, which describe more than they promise, the defaults and bounds of an
answer, and what an answer means. A change of meaning is in the changelog, and the contract tests of the
routes. `info`, `servers` and `tags` are the document's own and are not the contract either.

An approved break is an entry of `ACCEPTED_BREAKS`, with its reason, and is cleared when the baseline is refreshed.
"""

# ruff: noqa: E501 (the approved breaks are findings worded as `breaking_changes` words them, each on a line of its own)

from __future__ import annotations

import json
from typing import Any

#: the members of an answer whose enum is closed at 1.0.0 (GH-3134, decision of 2026-11-09): a new member of it in a
#: response is a break, where a new member of any other response enum passes. They are a parameter's `aggregation`
#: and `timestamp_position` (`coverage`, `glossary`, the `metadata` block).
CLOSED_RESPONSE_ENUMS = frozenset({"aggregation", "timestamp_position"})

#: the reasons of the approved breaks below, before 1.0 (GH-4892, GH-4893, GH-4894)
_DATE_TIME = "GH-4892, decided on 2026-12-18 before 1.0: every timestamp member of the document is a `date-time`, so that a generated client reads a date from the first release of 1.0 on; the text of the member is what it was, an ISO 8601 stamp"
_AGGREGATION_MEMBERS = "GH-4894, decided on 2026-12-18 before 1.0: `quantile`, `median` and `std` join the `aggregation` enum before it is closed at 1.0.0, so that the closed enum is complete; no parameter has one yet"
_UNIT_TYPE = "GH-4893, decided on 2026-12-18 before 1.0: `quantity` of a parameter in the `metadata` block is `unit_type`, as `coverage` and `glossary` name it, and `unit` is the unit's name with `unit_symbol` beside it"
_SERIES_DATES = "GH-4892, decided on 2026-12-18 before 1.0: the dates of a series searched are `first_timestamp` and `last_timestamp` in `values` and in `statistics` alike, one name pair"
_CHANGED_ALTERNATIVE = "a consequence of the accepted changes of the member it contains (a `date-time`, the name of a member, and for a GeoJSON collection the `type` and `features` at its top where a `data` member held them, GH-4891): a schema that changed inside is another alternative to the differ, one gone and one added, with nothing else different"
_GLOSSARY_ENVELOPE = "GH-4890, decided on 2026-12-18 before 1.0: the glossary answers the envelope of every data answer, a `metadata` block and `parameters`, no longer the bare list; a **Breaking** entry of the changelog"

#: what an approved break says: the finding as `breaking_changes` words it, then why it is no break of a client
ACCEPTED_BREAKS: dict[str, str] = {
    "GET /api/v1/glossary 200 application/json: type changed from array to object": _GLOSSARY_ENVELOPE,
    "GET /api/v1/history 200 application/json.histories[].device[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].device[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].geography[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].geography[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].missing_data.periods[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].missing_data.periods[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].missing_data.summary[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].missing_data.summary[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].name.operator[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].name.operator[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].name.station[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].name.station[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].parameter[].valid_from: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.histories[].parameter[].valid_to: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.data_updated_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.request.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.request.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.search.window.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.metadata.search.window.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.stations[].end_timestamp: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/history 200 application/json.stations[].start_timestamp: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.issues[]: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.data_updated_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.request.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.request.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.search.window.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/issues 200 application/json.metadata.search.window.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.data_updated_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.request.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.request.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.search.window.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/kostra 200 application/json.metadata.search.window.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/providers 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.frames[].run: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.frames[].time: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.data_updated_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.request.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.request.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.search.window.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.metadata.search.window.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/radar/frames 200 application/json.run: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/station-ids 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.data_updated_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.request.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.request.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.retrieved_at: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.search.window.end: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.metadata.search.window.start: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.series[].first_timestamp: format changed from none to date-time": _DATE_TIME,
    "GET /api/v1/statistics 200 application/json.series[].last_timestamp: format changed from none to date-time": _DATE_TIME,
    'GET /api/v1/coverage 200 application/json{}.datasets{}.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/glossary 200 application/json[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/history 200 application/json.metadata.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/issues 200 application/json.metadata.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/kostra 200 application/json.metadata.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/radar/frames 200 application/json.metadata.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    'GET /api/v1/statistics 200 application/json.metadata.parameters[].aggregation: the closed enum gained the members "median", "quantile", "std"': _AGGREGATION_MEMBERS,
    "GET /api/v1/history 200 application/json.metadata.parameters[]: member quantity was removed": _UNIT_TYPE,
    "GET /api/v1/issues 200 application/json.metadata.parameters[]: member quantity was removed": _UNIT_TYPE,
    "GET /api/v1/kostra 200 application/json.metadata.parameters[]: member quantity was removed": _UNIT_TYPE,
    "GET /api/v1/radar/frames 200 application/json.metadata.parameters[]: member quantity was removed": _UNIT_TYPE,
    "GET /api/v1/statistics 200 application/json.metadata.parameters[]: member quantity was removed": _UNIT_TYPE,
    "GET /api/v1/history 200 application/json.metadata.search.series[]: member first was removed": _SERIES_DATES,
    "GET /api/v1/history 200 application/json.metadata.search.series[]: member last was removed": _SERIES_DATES,
    "GET /api/v1/issues 200 application/json.metadata.search.series[]: member first was removed": _SERIES_DATES,
    "GET /api/v1/issues 200 application/json.metadata.search.series[]: member last was removed": _SERIES_DATES,
    "GET /api/v1/kostra 200 application/json.metadata.search.series[]: member first was removed": _SERIES_DATES,
    "GET /api/v1/kostra 200 application/json.metadata.search.series[]: member last was removed": _SERIES_DATES,
    "GET /api/v1/radar/frames 200 application/json.metadata.search.series[]: member first was removed": _SERIES_DATES,
    "GET /api/v1/radar/frames 200 application/json.metadata.search.series[]: member last was removed": _SERIES_DATES,
    "GET /api/v1/alerts 200 application/json: _AlertsWithMetadataDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/alerts 200 application/json: _AlertsWithMetadataDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/alerts 200 application/json: _AlertsWithMetadataOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/alerts 200 application/json: _AlertsWithMetadataOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/interpolate 200 application/json: _InterpolatedValuesWithSettingsDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/interpolate 200 application/json: _InterpolatedValuesWithSettingsDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/interpolate 200 application/json: _InterpolatedValuesWithSettingsOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/interpolate 200 application/json: _InterpolatedValuesWithSettingsOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/stations 200 application/json: _StationsWithMetadataDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/stations 200 application/json: _StationsWithMetadataDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/stations 200 application/json: _StationsWithMetadataOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/stations 200 application/json: _StationsWithMetadataOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/storm-cells 200 application/json: _StormCellsWithMetadataDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/storm-cells 200 application/json: _StormCellsWithMetadataDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/storm-cells 200 application/json: _StormCellsWithMetadataOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/storm-cells 200 application/json: _StormCellsWithMetadataOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/summarize 200 application/json: _SummarizedValuesWithSettingsDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/summarize 200 application/json: _SummarizedValuesWithSettingsDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/summarize 200 application/json: _SummarizedValuesWithSettingsOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/summarize 200 application/json: _SummarizedValuesWithSettingsOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/values 200 application/json: _ValuesWithSettingsDict is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/values 200 application/json: _ValuesWithSettingsDict was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
    "GET /api/v1/values 200 application/json: _ValuesWithSettingsOgcFeatureCollection is no longer one of the alternatives": _CHANGED_ALTERNATIVE,
    "GET /api/v1/values 200 application/json: _ValuesWithSettingsOgcFeatureCollection was added to the alternatives of the answer": _CHANGED_ALTERNATIVE,
}

_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})


class _Document:
    """An OpenAPI document that can resolve its own references."""

    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document

    def resolve(self, node: dict[str, Any]) -> dict[str, Any]:
        """Follow `$ref` until there is none, keeping the other members of a node that has them."""
        seen: set[str] = set()
        while "$ref" in node:
            reference = node["$ref"]
            if reference in seen:
                msg = f"circular reference {reference}"
                raise ValueError(msg)
            seen.add(reference)
            target: Any = self.document
            for part in reference.removeprefix("#/").split("/"):
                target = target[part]
            node = {**target, **{key: value for key, value in node.items() if key != "$ref"}}
        return node


def breaking_changes(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Name each thing that `baseline` offers and `current` does not, or asks more of a request for."""
    old, new = _Document(baseline), _Document(current)
    found: list[str] = []
    for path, old_item in baseline.get("paths", {}).items():
        new_item = current.get("paths", {}).get(path)
        if new_item is None:
            found.append(f"{path} was removed")
            continue
        for method, old_operation in old_item.items():
            if method not in _METHODS:
                continue
            where = f"{method.upper()} {path}"
            new_operation = new_item.get(method)
            if new_operation is None:
                found.append(f"{where} was removed")
                continue
            found += _operation(old, new, where, old_operation, new_operation)
    return sorted(found)


def schema_breaks(
    baseline: dict[str, Any], current: dict[str, Any], where: str, old_node: dict[str, Any], new_node: dict[str, Any]
) -> list[str]:
    """Compare a schema a caller sends, as a request's: the MCP tools take their arguments as one (GH-3131).

    The two documents resolve the `$ref` of the nodes, so that a schema with its own `$defs` is compared whole.
    """
    return _schema(_Document(baseline), _Document(current), where, old_node, new_node, asked=True)


def unaccepted(findings: list[str]) -> list[str]:
    """Leave out the findings that `ACCEPTED_BREAKS` approves."""
    return [finding for finding in findings if finding not in ACCEPTED_BREAKS]


def _operation(old: _Document, new: _Document, where: str, old_op: dict[str, Any], new_op: dict[str, Any]) -> list[str]:
    found = []
    if old_op.get("operationId") != new_op.get("operationId"):
        found.append(f"{where}: operationId changed from {old_op.get('operationId')} to {new_op.get('operationId')}")
    found += _parameters(old, new, where, old_op.get("parameters", []), new_op.get("parameters", []))
    found += _request_body(old, new, where, old_op.get("requestBody"), new_op.get("requestBody"))
    found += _responses(old, new, where, old_op.get("responses", {}), new_op.get("responses", {}))
    return found


def _parameters(
    old: _Document,
    new: _Document,
    where: str,
    old_parameters: list[dict[str, Any]],
    new_parameters: list[dict[str, Any]],
) -> list[str]:
    found = []
    olds = {(p["in"], p["name"]): p for p in (old.resolve(p) for p in old_parameters)}
    news = {(p["in"], p["name"]): p for p in (new.resolve(p) for p in new_parameters)}
    for key, old_parameter in olds.items():
        name = f"parameter {key[1]} ({key[0]})"
        new_parameter = news.get(key)
        if new_parameter is None:
            found.append(f"{where}: {name} was removed")
            continue
        if new_parameter.get("required", False) and not old_parameter.get("required", False):
            found.append(f"{where}: {name} became required")
        # a list in a query is `form` and exploded unless the document says otherwise
        for member, default in (("style", "form"), ("explode", True)):
            before, after = old_parameter.get(member, default), new_parameter.get(member, default)
            if before != after:
                found.append(f"{where}: {name} {member} changed from {before} to {after}")
        found += _schema(
            old, new, f"{where}: {name}", old_parameter.get("schema", {}), new_parameter.get("schema", {}), asked=True
        )
    found += [
        f"{where}: parameter {key[1]} ({key[0]}) was added and is required"
        for key, parameter in news.items()
        if key not in olds and parameter.get("required", False)
    ]
    return found


def _request_body(
    old: _Document, new: _Document, where: str, old_body: dict[str, Any] | None, new_body: dict[str, Any] | None
) -> list[str]:
    if old_body is None:
        return [f"{where}: a request body was added and is required"] if new_body and new_body.get("required") else []
    if new_body is None:
        return [f"{where}: the request body was removed"]
    old_body, new_body = old.resolve(old_body), new.resolve(new_body)
    found = []
    if new_body.get("required", False) and not old_body.get("required", False):
        found.append(f"{where}: the request body became required")
    for media, old_media in old_body.get("content", {}).items():
        new_media = new_body.get("content", {}).get(media)
        if new_media is None:
            found.append(f"{where}: request media type {media} was removed")
        else:
            found += _schema(
                old,
                new,
                f"{where}: request body {media}",
                old_media.get("schema", {}),
                new_media.get("schema", {}),
                asked=True,
            )
    return found


def _responses(
    old: _Document, new: _Document, where: str, old_responses: dict[str, Any], new_responses: dict[str, Any]
) -> list[str]:
    found = []
    for status, old_response in old_responses.items():
        new_response = new_responses.get(status)
        if new_response is None:
            found.append(f"{where}: response {status} was removed")
            continue
        old_response, new_response = old.resolve(old_response), new.resolve(new_response)
        place = f"{where} {status}"
        for header in old_response.get("headers", {}):
            if header not in new_response.get("headers", {}):
                found.append(f"{place}: header {header} was removed")
        for media, old_media in old_response.get("content", {}).items():
            new_media = new_response.get("content", {}).get(media)
            if new_media is None:
                found.append(f"{place}: media type {media} was removed")
                continue
            found += _schema(
                old, new, f"{place} {media}", old_media.get("schema", {}), new_media.get("schema", {}), asked=False
            )
    return found


def _label(node: dict[str, Any]) -> str:
    """Name a schema for a finding: its reference, else its type, else what it is."""
    if "$ref" in node:
        return node["$ref"].rsplit("/", 1)[-1]
    if "type" in node:
        return str(node["type"])
    return json.dumps(node, sort_keys=True)[:60]


def _schema(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]] = frozenset(),
) -> list[str]:
    """Compare two schemas; `asked` says the schema is a request's, whose new requirements break, not a response's."""
    if "$ref" in old_node and "$ref" in new_node:
        pair = (old_node["$ref"], new_node["$ref"])
        if pair in seen:
            return []
        seen |= {pair}
    raw_old, raw_new = old_node, new_node
    old_node, new_node = old.resolve(old_node), new.resolve(new_node)
    old_alternatives = old_node.get("anyOf") or old_node.get("oneOf")
    new_alternatives = new_node.get("anyOf") or new_node.get("oneOf")
    found = _default(where, old_node, new_node) if asked else []
    if old_alternatives or new_alternatives:
        return found + _union(
            old, new, where, old_alternatives or [raw_old], new_alternatives or [raw_new], asked=asked, seen=seen
        )
    old_type, new_type = _type_of(old_node), _type_of(new_node)
    # a response whose types are fewer now (`["number", "null"]` that is `"number"`) is narrowed, not changed
    narrowed = (
        not asked
        and old_type is not None
        and new_type is not None
        and _as_set(new_type) < _as_set(old_type) | ({"integer"} if "number" in _as_set(old_type) else set())
    )
    if old_type is not None and new_type is not None and _as_set(old_type) != _as_set(new_type) and not narrowed:
        return [*found, f"{where}: type changed from {old_type} to {new_type}"]
    found += _members(where, old_node, new_node, asked=asked)
    found += _object(old, new, where, old_node, new_node, asked=asked, seen=seen)
    if isinstance(old_node.get("items"), dict) and isinstance(new_node.get("items"), dict):
        found += _schema(old, new, f"{where}[]", old_node["items"], new_node["items"], asked=asked, seen=seen)
    return found


def _union(
    old: _Document,
    new: _Document,
    where: str,
    old_alternatives: list[dict[str, Any]],
    new_alternatives: list[dict[str, Any]],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Find each alternative that was offered and is not any more in a request, and each that is new in a response.

    A request that may now be one more thing is a looser request, an addition, and one that may be one thing less is
    narrowed. A response is the other way round: one that may now be one more thing (`array` that may be `null`, a
    string that may be an object) is a break, since a client generated from the document types the answer by its
    alternatives and must now handle the new one (GH-3869); one that may be one thing less (`number | null` that is
    `number`) is none, since the client handles the case that no longer comes (GH-3889). What changed of an
    alternative that is still there is a finding of either.
    """
    found = []
    told: set[int] = set()
    for alternative in old_alternatives:
        results = [_schema(old, new, where, alternative, c, asked=asked, seen=seen) for c in new_alternatives]
        if not all(results):
            continue
        # an alternative that has a single counterpart of its type says what changed of it
        old_type = _as_set(_type_of(old.resolve(alternative)) or "")
        same_type = [
            (index, result)
            for index, (candidate, result) in enumerate(zip(new_alternatives, results, strict=True))
            if old_type == _as_set(_type_of(new.resolve(candidate)) or "")
        ]
        if not asked and _alternative_is_gone(old, new, alternative, old_alternatives, new_alternatives, seen):
            continue
        if len(same_type) == 1:
            told.add(same_type[0][0])
            found += same_type[0][1]
        else:
            found.append(f"{where}: {_label(alternative)} is no longer one of the alternatives")
    if not asked:
        # a counterpart that was told as the change of an alternative (an enum that is a free string now) is not new
        found += [
            f"{where}: {_label(candidate)} was added to the alternatives of the answer"
            for index, candidate in enumerate(new_alternatives)
            if index not in told
            and all(
                _schema(old, new, where, alternative, candidate, asked=False, seen=seen)
                for alternative in old_alternatives
            )
        ]
    return found


def _alternative_is_gone(
    old: _Document,
    new: _Document,
    alternative: dict[str, Any],
    old_alternatives: list[dict[str, Any]],
    new_alternatives: list[dict[str, Any]],
    seen: frozenset[tuple[str, str]],
) -> bool:
    """Say whether a response alternative that nothing of the new union accepts has been taken away, not changed.

    It is gone where the new union has fewer alternatives of its type than the old one (no one of its type, or one of
    several objects), and none of those it has says something else of a member they share: a changed alternative is
    told by its counterpart, a removed one is not a finding. Which of two objects was changed and which was dropped
    cannot be told in general, as a counterpart may be a match of another alternative that was also changed; the
    shared members are what is compared, so that a member that has another type now is found and a member the
    counterpart does not have is not.
    """
    old_type = _as_set(_type_of(old.resolve(alternative)) or "")
    before = sum(old_type == _as_set(_type_of(old.resolve(a)) or "") for a in old_alternatives)
    counterparts = [c for c in new_alternatives if old_type == _as_set(_type_of(new.resolve(c)) or "")]
    if len(counterparts) >= before:
        return False
    properties = old.resolve(alternative).get("properties", {})
    for candidate in counterparts:
        shared = properties.keys() & new.resolve(candidate).get("properties", {}).keys()
        if any(
            _schema(old, new, "", properties[name], new.resolve(candidate)["properties"][name], asked=False, seen=seen)
            for name in shared
        ):
            return False
    return True


def _type_of(node: dict[str, Any]) -> Any:  # noqa: ANN401
    """Give the `type` of a schema, or for an enum or a constant without one the types of its values, or None.

    `{"const": null}` is a `null` and `{"enum": ["c"]}` a `string`: beside a string enum the first makes the answer
    nullable, a break, and the second is the enum gaining a member, which is none (GH-3889).
    """
    if "type" in node:
        return node["type"]
    members = node.get("enum", [node["const"]] if "const" in node else [])
    types = sorted({_json_type(member) for member in members})
    return types[0] if len(types) == 1 else (types or None)


def _json_type(value: Any) -> str:  # noqa: ANN401
    """Give the JSON Schema type of a value of an enum or a constant."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    return {float: "number", str: "string", list: "array", dict: "object"}[type(value)]


def _members(where: str, old_node: dict[str, Any], new_node: dict[str, Any], *, asked: bool) -> list[str]:
    """Compare what a value of the schema may be: its enum members and, of a request's, its bounds and its pattern."""
    found = []
    old_members = _enum(old_node)
    new_members = _enum(new_node)
    if asked and old_members and new_members and (gone := sorted(old_members - new_members)):
        found.append(f"{where}: enum members {', '.join(gone)} were removed")
    elif asked and not old_members and new_members:
        found.append(f"{where}: now takes only the enum members {', '.join(sorted(new_members))}")
    elif not asked and old_members and not new_members:
        found.append(f"{where}: the enum members {', '.join(sorted(old_members))} became a free {_label(new_node)}")
    if (
        not asked
        and old_members
        and where.rsplit(".", 1)[-1] in CLOSED_RESPONSE_ENUMS
        and (added := sorted(new_members - old_members))
    ):
        found.append(f"{where}: the closed enum gained the members {', '.join(added)}")
    found += _format(where, old_node, new_node)
    if asked:
        found += _bounds(where, old_node, new_node)
        found += _pattern(where, old_node, new_node)
    return found


def _format(where: str, old_node: dict[str, Any], new_node: dict[str, Any]) -> list[str]:
    """Find a `format` that was added, changed or taken away (GH-4892).

    A generated client types a string by its format: `date-time` becomes a date in the SDKs of most languages, `uri` a
    URL, `binary` bytes. So a format that appears after a client was generated turns its `str` into another type, in a
    request as in a response, and one that goes breaks the code that read the member as that type.
    """
    before, after = old_node.get("format"), new_node.get("format")
    if before == after:
        return []
    return [f"{where}: format changed from {before or 'none'} to {after or 'none'}"]


def _object(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    found = []
    old_properties, new_properties = old_node.get("properties", {}), new_node.get("properties", {})
    for name, old_property in old_properties.items():
        if name not in new_properties:
            found.append(f"{where}: member {name} was removed")
            continue
        found += _schema(old, new, f"{where}.{name}", old_property, new_properties[name], asked=asked, seen=seen)
    old_required, new_required = set(old_node.get("required", ())), set(new_node.get("required", ()))
    if asked:
        found += [f"{where}: member {name} became required" for name in sorted(new_required - old_required)]
    else:
        found += [
            f"{where}: member {name} is no longer always there"
            for name in sorted(old_required - new_required)
            if name in new_properties
        ]
    if isinstance(old_node.get("additionalProperties"), dict) and isinstance(
        new_node.get("additionalProperties"), dict
    ):
        found += _schema(
            old,
            new,
            f"{where}{{}}",
            old_node["additionalProperties"],
            new_node["additionalProperties"],
            asked=asked,
            seen=seen,
        )
    return found


def _default(where: str, old_node: dict[str, Any], new_node: dict[str, Any]) -> list[str]:
    """Find a default that changed: a request that leaves the parameter out means something else now."""
    before, after = old_node.get("default"), new_node.get("default")
    if json.dumps(before, sort_keys=True) == json.dumps(after, sort_keys=True):
        return []
    return [f"{where}: default changed from {json.dumps(before)} to {json.dumps(after)}"]


#: the bounds of a schema from below and from above, each with the keyword that holds an exclusive one
_LOWER = (("minimum", False), ("exclusiveMinimum", True))
_UPPER = (("maximum", False), ("exclusiveMaximum", True))
_COUNTS = (("minLength", "maxLength"), ("minItems", "maxItems"), ("minProperties", "maxProperties"))


def _limit(node: dict[str, Any], keywords: tuple[tuple[str, bool], ...], *, lower: bool) -> tuple[float, bool] | None:
    """Give the bound a schema sets as its value and whether the value itself is out, or None where there is none.

    OpenAPI 3.0 writes an exclusive bound as a boolean beside `minimum`; 3.1 as a number, which is read here.
    """
    found = [
        (node[keyword], exclusive)
        for keyword, exclusive in keywords
        if isinstance(node.get(keyword), (int, float)) and not isinstance(node.get(keyword), bool)
    ]
    if not found:
        return None
    # the tightest of them: the largest lower bound, the smallest upper one, an exclusive one winning a tie
    return max(found, key=lambda bound: (bound[0] if lower else -bound[0], bound[1]))


def _bounds(where: str, old_node: dict[str, Any], new_node: dict[str, Any]) -> list[str]:
    """Find a bound that became tighter, or was added: a value that was taken may be refused now."""
    found = []
    for lower, keywords in ((True, _LOWER), (False, _UPPER)):
        before, after = _limit(old_node, keywords, lower=lower), _limit(new_node, keywords, lower=lower)
        if after is None:
            continue
        if before is None:
            tighter = True
        elif lower:
            tighter = after[0] > before[0] or (after[0] == before[0] and after[1] and not before[1])
        else:
            tighter = after[0] < before[0] or (after[0] == before[0] and after[1] and not before[1])
        if tighter:
            word = "minimum" if lower else "maximum"
            found.append(f"{where}: {word} became {_bound(after, lower=lower)}" + _was(before, lower=lower))
    for minimum, maximum in _COUNTS:
        for keyword, lower in ((minimum, True), (maximum, False)):
            before, after = old_node.get(keyword), new_node.get(keyword)
            if (
                after is None
                or (lower and after == 0)
                or (before is not None and (after <= before if lower else after >= before))
            ):
                continue
            found.append(f"{where}: {keyword} became {after}" + (f" (was {before})" if before is not None else ""))
    return found


def _bound(bound: tuple[float, bool], *, lower: bool) -> str:
    value, exclusive = bound
    return f"{'>' if lower else '<'}{'' if exclusive else '='} {value}"


def _was(bound: tuple[float, bool] | None, *, lower: bool) -> str:
    return "" if bound is None else f" (was {_bound(bound, lower=lower)})"


def _pattern(where: str, old_node: dict[str, Any], new_node: dict[str, Any]) -> list[str]:
    """Find a pattern that was added or changed; which of two is the tighter cannot be told, so a change is one."""
    before, after = old_node.get("pattern"), new_node.get("pattern")
    if after is None or before == after:
        return []
    return [f"{where}: pattern changed from {before} to {after}" if before else f"{where}: now has the pattern {after}"]


def _as_set(type_: Any) -> frozenset[str]:  # noqa: ANN401
    return frozenset(type_ if isinstance(type_, list) else [type_])


def _enum(node: dict[str, Any]) -> set[str]:
    """Give the members an enum or a constant allows, as text."""
    members = node.get("enum", [node["const"]] if "const" in node else [])
    return {json.dumps(member) for member in members}
