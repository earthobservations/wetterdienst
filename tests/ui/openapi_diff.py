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
  their types, enum members, union alternatives, and which of them are required;
- wherever a schema stands, the values under the keys that match a pattern (`patternProperties`), what a key of a map
  may be (`propertyNames`) and each position of a tuple (`prefixItems`) (GH-5273).

A request is asked more of when a parameter is newly required, or becomes required, or a member of an object it takes
does, and when a parameter or a member of a request body takes **less** than it did:

- a changed `default`, as what an omitted parameter means is part of the contract (a missing default and a null one
  are the same);
- a type where there was none: a value that took anything (`{}`, a schema of annotations alone, a map's `true`);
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

Two objects or arrays of a union that have one name (the component they refer to, else their title; of an array that
of its items) are one schema, before and after, and are compared member by member (GH-4913). Two that swap their names
are told as changed, though the union takes and gives what it did. Where there is more than one object or array among
them the finding names it (`<_ValuesWithSettingsDict>`), so that an accepted break of one does not accept the same of
another.

An object keyed by any name (`additionalProperties` with a schema) that is an object of fixed members now is a
finding, as a removed member is (GH-4916): a client that read or sent a key finds no place for it. So is, of an
answer, a map whose values are untyped now, and, of either, a named member added beside the keys that is no value of
the map (of the pattern its name matches, where the map has `patternProperties`; a default aside). The reverse, fixed
members that are a map now, is told by the members that are gone. An object that said nothing of the values under its
keys is no map: of a request it may not be closed (`additionalProperties: false`), and an answer of it that has fixed
members now is none. Once its values are held to something they are compared as those of a typed map are (an answer's
`true`, and an object with no `additionalProperties`, are not): a request is told of an enum or a required member, a
request and an answer of a format.

A pattern of keys or a position of a tuple that has no schema of its own any more, or had none before, is compared
with what stands for it: `additionalProperties` or `items`. The keys themselves are compared as a string of the request
or the answer is, so a map that takes fewer keys is a break of a request, and one that may give any key now is a break
of an answer.

A `format` is part of the type of a member (GH-4892): `date-time` makes a generated client read a string as a date, so
one that is added, changed or taken away is a finding, of a request and of a response. The one exception: a request map
whose values take anything now is not told of the format they lost.

Not compared: titles, descriptions and examples, which describe more than they promise, the defaults and bounds of an
answer, and what an answer means. A change of meaning is in the changelog, and the contract tests of the
routes. `info`, `servers` and `tags` are the document's own and are not the contract either.

An approved break is an entry of `ACCEPTED_BREAKS`, with its reason, and is cleared when the baseline is refreshed.
"""

from __future__ import annotations

import json
import re
from typing import Any

#: the members of an answer whose enum is closed at 1.0.0 (GH-3134, decision of 2026-11-09): a new member of it in a
#: response is a break, where a new member of any other response enum passes. They are a parameter's `aggregation`
#: and `timestamp_position` (`coverage`, `glossary`, the `metadata` block).
CLOSED_RESPONSE_ENUMS = frozenset({"aggregation", "timestamp_position"})

#: what an approved break says: the finding as `breaking_changes` words it, then why it is no break of a client
ACCEPTED_BREAKS: dict[str, str] = {
    'GET /api/v1/glossary: parameter unit_type (query): enum members "concentration", "conductivity", '
    '"turbidity", "volume", "volume_per_time" were removed': (
        "only the river networks, removed in 0.212.0 (GH-5282), measured it"
    ),
    "GET / 200: media type text/html was removed": (
        "the index page was never part of the API (docs/usage/compatibility.md): `/` answers JSON instead (GH-5369)"
    ),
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
            old,
            new,
            f"{where}: {name}",
            _as_text(old, old_parameter.get("schema", {})),
            new_parameter.get("schema", {}),
            asked=True,
        )
    found += [
        f"{where}: parameter {key[1]} ({key[0]}) was added and is required"
        for key, parameter in news.items()
        if key not in olds and parameter.get("required", False)
    ]
    return found


def _as_text(document: _Document, schema: dict[str, Any], seen: frozenset[str] = frozenset()) -> dict[str, Any]:
    """Type a parameter's untyped value as the string it arrives as: one that is `str` now takes what was taken.

    A query, path or header value is text whatever the document says of it, and so are a field of a form and each item
    of a list of them.
    """
    if "$ref" in schema:
        # a type that holds itself (`N = int | list[N]`) is left where it comes up again
        if schema["$ref"] in seen:
            return schema
        seen |= {schema["$ref"]}
    node = document.resolve(schema)
    typed = _texts(document, node, seen)
    # one that needs no type stays the reference it is, whose name pairs it with its namesake
    if typed == node:
        return schema
    return {**typed, "title": _name(schema)} if "$ref" in schema else typed


def _texts(document: _Document, node: dict[str, Any], seen: frozenset[str]) -> dict[str, Any]:
    """Type what is untyped in a value of text, or in its alternatives or items."""
    for union in ("anyOf", "oneOf"):
        if alternatives := node.get(union):
            return {**node, union: [_as_text(document, alternative, seen) for alternative in alternatives]}
    if node.get("type") == "array":
        typed = dict(node)
        items, places = node.get("items"), node.get("prefixItems")
        # beside `prefixItems`, no `items` is not a list of anything
        if isinstance(items, dict) or (items in (None, True) and not places):
            typed["items"] = _as_text(document, items if isinstance(items, dict) else {}, seen)
        if places:
            typed["prefixItems"] = [_as_text(document, place, seen) for place in places]
        return typed
    # members of an enum say what they are without a type, as those of `Literal["a", 1]` do
    if _types_of(document, node) or node.keys() & {"enum", "const"}:
        return node
    return {**node, "type": "string"}


def _as_form(document: _Document, media: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Type the untyped fields of a form's body as text, as a parameter's value is; any other body stays."""
    if media not in ("application/x-www-form-urlencoded", "multipart/form-data"):
        return schema
    node = document.resolve(schema)
    typed = dict(node)
    for union in ("anyOf", "oneOf"):
        if alternatives := node.get(union):
            typed[union] = [_as_form(document, media, alternative) for alternative in alternatives]
    if fields := node.get("properties"):
        typed["properties"] = {name: _as_text(document, field) for name, field in fields.items()}
    # the fields a form takes beside those it names
    if (others := node.get("additionalProperties")) is True or isinstance(others, dict):
        typed["additionalProperties"] = _as_text(document, {} if others is True else others)
    if typed == node:
        return schema
    return {**typed, "title": _name(schema)} if "$ref" in schema else typed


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
                _as_form(old, media, old_media.get("schema", {})),
                new_media.get("schema", {}),
                asked=True,
            )
    return found


def _responses(
    old: _Document, new: _Document, where: str, old_responses: dict[str, Any], new_responses: dict[str, Any]
) -> list[str]:
    found = []
    for status, old_raw in old_responses.items():
        new_raw = new_responses.get(status)
        if new_raw is None:
            found.append(f"{where}: response {status} was removed")
            continue
        old_response, new_response = old.resolve(old_raw), new.resolve(new_raw)
        place = f"{where} {status}"
        found.extend(
            f"{place}: header {header} was removed"
            for header in old_response.get("headers", {})
            if header not in new_response.get("headers", {})
        )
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
    bare: bool = True,
) -> list[str]:
    """Compare two schemas; `asked` says the schema is a request's, whose new requirements break, not a response's.

    `bare` says the two stand for a whole value, so that a type the value gained is told. An alternative of a union
    is only a part of one, which the union has been asked about, and so is a key that a map of patterns refused.
    """
    if "$ref" in old_node and "$ref" in new_node:
        pair = (old_node["$ref"], new_node["$ref"])
        if pair in seen:
            return []
        seen |= {pair}
    # a node that stands in for a union has the title of its field, which is not the name of a component, and its
    # default, which is compared here and is none of an alternative's
    raw_old, raw_new = (
        {k: v for k, v in node.items() if k not in ("title", "default")} for node in (old_node, new_node)
    )
    old_node, new_node = old.resolve(old_node), new.resolve(new_node)
    old_alternatives = old_node.get("anyOf") or old_node.get("oneOf")
    new_alternatives = new_node.get("anyOf") or new_node.get("oneOf")
    found = _default(where, old_node, new_node) if asked else []
    if old_alternatives or new_alternatives:
        # (a value that took anything is told that it has a type now, not that a union lacks "anything")
        if asked and bare and (typed := _typed_now(old, new, where, old_node, new_node)):
            return found + typed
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
    told = _members(where, old_node, new_node, asked=asked)
    told += _object(old, new, where, old_node, new_node, asked=asked, seen=seen)
    old_items = old_node.get("items")
    # a list of a request that said nothing of its items took any
    if asked and old_items in (None, True) and "prefixItems" not in old_node and "array" in _as_set(old_type or ""):
        old_items = {}
    if isinstance(old_items, dict) and isinstance(new_node.get("items"), dict):
        told += _schema(old, new, f"{where}[]", old_items, new_node["items"], asked=asked, seen=seen)
    told += _tuple(old, new, where, old_node, new_node, asked=asked, seen=seen)
    return found + (told or (_typed_now(old, new, where, old_node, new_node) if asked and bare else []))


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
    namesakes = {
        position: index
        for position, index in _namesakes(old_alternatives, new_alternatives).items()
        if _is_container(old.resolve(old_alternatives[position]))
    }
    containers = sum(_is_container(old.resolve(a)) for a in old_alternatives)
    # one that is paired by name is the counterpart of its namesake, and of no alternative that was dropped
    unpaired_old = [a for position, a in enumerate(old_alternatives) if position not in namesakes]
    unpaired_new = [a for index, a in enumerate(new_alternatives) if index not in namesakes.values()]
    for position, alternative in enumerate(old_alternatives):
        if position in namesakes:
            index = namesakes[position]
            place = f"{where}<{_name(alternative)}>" if containers > 1 else where
            result = _schema(old, new, place, alternative, new_alternatives[index], asked=asked, seen=seen, bare=False)
            # a component that was renamed and whose old name another took is still offered under its new one
            if result and not any(
                not _schema(old, new, where, alternative, candidate, asked=asked, seen=seen, bare=False)
                for other, candidate in enumerate(new_alternatives)
                if other not in namesakes.values()
            ):
                told.add(index)
                found += result
            continue
        results = [
            _schema(old, new, where, alternative, c, asked=asked, seen=seen, bare=False) for c in new_alternatives
        ]
        if not all(results):
            continue
        # an alternative that has a single counterpart of its type says what changed of it
        old_type = _as_set(_type_of(old.resolve(alternative)) or "")
        same_type = [
            (index, result)
            for index, (candidate, result) in enumerate(zip(new_alternatives, results, strict=True))
            if index not in namesakes.values() and old_type == _as_set(_type_of(new.resolve(candidate)) or "")
        ]
        if not asked and _alternative_is_gone(old, new, alternative, unpaired_old, unpaired_new, seen):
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
            and (
                # (one that holds its value to nothing differs from no other, and is new where none did before)
                (
                    len(new_alternatives) > 1
                    and not _says_something(new, candidate)
                    and not _takes_anything(old, old_alternatives)
                    and all(_says_something(old, a) for a in old_alternatives)
                )
                or all(
                    _schema(old, new, where, alternative, candidate, asked=False, seen=seen, bare=False)
                    for alternative in old_alternatives
                )
            )
        ]
    return found


def _takes_anything(document: _Document, alternatives: list[dict[str, Any]]) -> bool:
    """Say whether a union holds a value to nothing: an alternative for each type, and none that says more than that."""
    nodes = [document.resolve(alternative) for alternative in alternatives]
    plain = all(
        node.keys() - _ANNOTATIONS <= {"type", "items", "additionalProperties"}
        and not _says_something(document, node.get("items"))
        and not _says_something(document, node.get("additionalProperties"))
        for node in nodes
    )
    return plain and frozenset().union(*(_types_of(document, node) for node in nodes)) >= _ALL_TYPES


def _is_container(node: dict[str, Any]) -> bool:
    """Say whether a schema is of an object or an array, which have members to compare."""
    return bool({"object", "array"} & _as_set(_type_of(node) or ""))


def _name(node: dict[str, Any]) -> str | None:
    """Give the name of an alternative: of the component it refers to, else its title, of an array that of its items."""
    if "$ref" in node:
        return node["$ref"].rsplit("/", 1)[-1]
    if "title" not in node and isinstance(node.get("items"), dict) and (items := _name(node["items"])):
        return f"{items}[]"
    return node.get("title")


def _namesakes(old_alternatives: list[dict[str, Any]], new_alternatives: list[dict[str, Any]]) -> dict[int, int]:
    """Pair the alternatives that have a name no other of their union has, by position before and after (GH-4913)."""
    olds, news = [_name(a) for a in old_alternatives], [_name(a) for a in new_alternatives]
    return {
        position: news.index(name)
        for position, name in enumerate(olds)
        if name is not None and olds.count(name) == 1 and news.count(name) == 1
    }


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


_ALL_TYPES = frozenset({"array", "boolean", "null", "number", "object", "string"})


def _typed_now(
    old: _Document, new: _Document, where: str, old_node: dict[str, Any], new_node: dict[str, Any]
) -> list[str]:
    """Find a request value that took anything and has a type now, where nothing else has said what it takes."""
    types = _types_of(new, new_node)
    # a value of one of all the types is any value
    if _types_of(old, old_node) or not types or types >= _ALL_TYPES:
        return []
    return [f"{where}: was untyped and takes only {' or '.join(sorted(types))} now"]


def _types_of(document: _Document, node: dict[str, Any], seen: frozenset[str] = frozenset()) -> frozenset[str]:
    """Give the types a value of a schema may have, or none where any passes.

    Those of a union are those of its alternatives, those of an `allOf` those of the first part that has some, and a
    `type` that stands beside either says it by itself.
    """
    if "$ref" in node:
        if node["$ref"] in seen:
            return frozenset()
        seen |= {node["$ref"]}
    node = document.resolve(node)
    if "type" not in node and (alternatives := node.get("anyOf") or node.get("oneOf")):
        types = [_types_of(document, alternative, seen) for alternative in alternatives]
        if all(types):
            return frozenset().union(*types)
    if type_ := _type_of(node):
        return _as_set(type_)
    return next((types for part in node.get("allOf", []) if (types := _types_of(document, part, seen))), frozenset())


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
    found += _map(old, new, where, old_node, new_node, asked=asked, seen=seen)
    found += _pattern_keys(old, new, where, old_node, new_node, asked=asked, seen=seen)
    found += _key_names(old, new, where, old_node, new_node, asked=asked, seen=seen)
    return found


def _map(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Compare what stands under any key of an object, of a map: one with a schema for `additionalProperties`.

    `true`, `{}`, a schema of annotations alone and no `additionalProperties` at all say nothing of a value, so such an
    object is no map: it may become one of fixed members. What the values of `{}`, of annotations alone or of a
    request's `true` are held to now is still compared (GH-4916).
    """
    values, new_values = old_node.get("additionalProperties"), new_node.get("additionalProperties")
    new_type = _type_of(new_node)
    # an answer that is no object any more (`object | null` that is `null`) has no keys to speak of
    if new_type is not None and "object" not in _as_set(new_type):
        return []
    if not _says_something(old, values):
        # a request that took any key and takes none now
        if asked and values is not False and new_values is False:
            return [f"{where}: is no longer an object of any key"]
        # a request's `true` took what `{}` takes; an answer's is left alone, as it was before GH-4916
        before = {} if values is True and asked else values
        if not isinstance(before, dict) or not _says_something(new, new_values):
            return []
        # values that were held to nothing and are held to something now
        return _values(old, new, f"{where}{{}}", before, new_values, asked=asked, seen=seen)
    new_properties = new_node.get("properties", {})
    found = []
    if _says_something(new, new_values):
        found += _values(old, new, f"{where}{{}}", values, new_values, asked=asked, seen=seen)
    elif new_values is False or (new_properties and new_values is None):
        return [f"{where}: is no longer an object of any key"]
    elif not asked and not _is_of_patterns(new_node):
        # (where the keys are of a pattern now, `_pattern_keys` compares their values)
        found.append(f"{where}: the values under its keys are no longer typed")
    return found + _named_keys(old, new, where, old_node, new_node, asked=asked, seen=seen)


def _named_keys(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Hold each member added beside a map's keys to what its key held before (GH-4916)."""
    values, patterns = old_node["additionalProperties"], old_node.get("patternProperties", {})
    old_properties, new_properties = old_node.get("properties", {}), new_node.get("properties", {})
    found = []
    # a key that has a member of its own now: whoever reads or sends the map meets it as one of the values
    for name in sorted(new_properties.keys() - old_properties.keys()):
        value = next((schema for pattern, schema in patterns.items() if re.search(pattern, name)), values)
        if _values(old, new, where, value, new_properties[name], asked=asked, seen=seen):
            found.append(f"{where}: member {name} is no value of the map it was added to")
    return found


def _pattern_keys(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Compare what stands under the keys that match a pattern of `patternProperties`, before and after (GH-5273)."""
    before, after = old_node.get("patternProperties", {}), new_node.get("patternProperties", {})
    # what stands for a pattern that a side does not have: an object closed to its members takes no key of one
    old_other = old_node.get("additionalProperties", False if _is_closed(old_node) else None)
    # a map of constrained keys took no other key either, so a type under a new pattern of it takes nothing away
    constrained = _is_of_patterns(old_node) and "propertyNames" not in old_node
    new_other = new_node.get("additionalProperties", False if _is_closed(new_node) else None)
    new_type = _type_of(new_node)
    if new_type is not None and "object" not in _as_set(new_type):
        return []
    found = []
    for pattern in sorted(before.keys() | after.keys()):
        found += _stands_for(
            old,
            new,
            f"{where}{{{pattern}}}",
            before.get(pattern, old_other),
            after.get(pattern, new_other),
            asked=asked,
            seen=seen,
            bare=pattern in before or not constrained,
        )
    return found


def _tuple(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Compare each position that `prefixItems` types, before or after (GH-5273)."""
    before, after = old_node.get("prefixItems", []), new_node.get("prefixItems", [])
    new_type = _type_of(new_node)
    if new_type is not None and "array" not in _as_set(new_type):
        return []
    found = []
    # an `items` that lets nothing follow is compared one past the longer prefix: `_schema` compares no False
    positions = max(len(before), len(after))
    for position in range(positions + bool(positions and new_node.get("items") is False)):
        value = before[position] if position < len(before) else old_node.get("items")
        new_value = after[position] if position < len(after) else new_node.get("items")
        # a position beyond a `maxItems` cannot be filled
        if old_node.get("maxItems", position + 1) <= position:
            value = False
        if new_node.get("maxItems", position + 1) <= position:
            new_value = False
        found += _stands_for(old, new, f"{where}[{position}]", value, new_value, asked=asked, seen=seen)
    return found


def _stands_for(
    old: _Document,
    new: _Document,
    where: str,
    value: Any,  # noqa: ANN401
    new_value: Any,  # noqa: ANN401
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
    bare: bool = True,
) -> list[str]:
    """Compare the schemas of one place: of a key or a position, its own or the one for all the others.

    None or a schema of annotations alone holds the value to nothing, and False lets none stand there.
    """
    if value is False:
        return []
    if new_value is False:
        return [f"{where}: is no longer {'taken' if asked else 'given'}"]
    if not _says_something(new, new_value):
        # a request takes anything now, a looser one; an answer that was typed is not any more
        return [f"{where}: is no longer typed"] if not asked and _says_something(old, value) else []
    if not _says_something(old, value):
        # an answer that is typed now is narrowed
        if not asked:
            return []
        value = value if isinstance(value, dict) else {}
        # an untyped old side has no `$ref` for `_schema` to end a schema that holds itself by
        step = ("untyped", json.dumps(new_value, sort_keys=True))
        if step in seen:
            return []
        seen = seen | {step}
    return _values(old, new, where, value, new_value, asked=asked, seen=seen, bare=bare)


def _key_names(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
) -> list[str]:
    """Compare what a key of an object may be, as a value that is sent or given (GH-5273).

    `propertyNames` says it, or, where there is none, the patterns of an object typed by `patternProperties` alone:
    pydantic writes a map of constrained keys so, and refuses any other key.
    """
    before, after = _names_of(old_node), _names_of(new_node)
    if before is None and after is None:
        return []
    new_type = _type_of(new_node)
    if new_type is not None and "object" not in _as_set(new_type):
        return []
    # an object closed to its members has no keys of any name, whether they were never there or are not any more
    if any("propertyNames" not in node and _is_closed(node) for node in (old_node, new_node)):
        return []
    if before is False:
        return []
    if after is False:
        return [f"{where} keys: is no longer {'taken' if asked else 'given'}"]
    # a side that names none takes any key, of the type the other side gives them: `dict[int, V]` has no
    # `propertyNames` where `dict[IntEnum, V]` has one of integers
    named = [(new, after), (old, before)]
    types = [_types_of(document, names) for document, names in named if isinstance(names, dict)]
    # (keys that may be of several types are strings, where a string is one of them)
    any_key = {"type": next(("string" if "string" in found else min(found) for found in types if found), "string")}

    def held(document: _Document, names: Any) -> dict[str, Any]:  # noqa: ANN401
        """Give what a key is held to with its type: a key has one, whether or not the schema of the keys says it."""
        if not _says_something(document, names):
            return any_key
        return names if _types_of(document, names) else {**any_key, **names}

    # keys that may be anything take no less than any others, and an answer that had them may give nothing more,
    # whatever types the other side says its keys are of
    if not (_says_something(new, after) if asked else _says_something(old, before)):
        # (the format of a key is told all the same: a generated client types its keys by it)
        return _format(f"{where} keys", _formats(old, held(old, before)), _formats(new, held(new, after)))
    return _schema(old, new, f"{where} keys", held(old, before), held(new, after), asked=asked, seen=seen)


def _formats(document: _Document, schema: dict[str, Any]) -> dict[str, str]:
    """Give the formats of a schema, or of its alternatives, as the one `format` that `_format` compares."""
    node = document.resolve(schema)
    alternatives = node.get("anyOf") or node.get("oneOf") or []
    found = {named for part in (node, *map(document.resolve, alternatives)) if (named := part.get("format"))}
    return {"format": " or ".join(sorted(found))} if found else {}


def _names_of(node: dict[str, Any]) -> Any:  # noqa: ANN401
    """Give the schema a key of an object is held to, None where it names none."""
    if "propertyNames" in node or not _is_of_patterns(node):
        return node.get("propertyNames")
    return {"type": "string", "pattern": "|".join(sorted(node["patternProperties"]))}


def _is_of_patterns(node: dict[str, Any]) -> bool:
    """Tell whether an object is typed by `patternProperties` alone."""
    return bool(node.get("patternProperties")) and "additionalProperties" not in node and "properties" not in node


def _is_closed(node: dict[str, Any]) -> bool:
    """Tell whether an object takes no key but the members it names, as `_map` reads it."""
    others = node.get("additionalProperties")
    return others is False or (others is None and "properties" in node and "patternProperties" not in node)


def _values(
    old: _Document,
    new: _Document,
    where: str,
    old_node: dict[str, Any],
    new_node: dict[str, Any],
    *,
    asked: bool,
    seen: frozenset[tuple[str, str]],
    bare: bool = True,
) -> list[str]:
    """Compare what stands under a key of a map, before and after, their defaults aside.

    A default says what stands for a member that is left out, not what a value of it may be. The references are left to
    `_schema`, whose guard ends the comparison of a recursive schema.
    """
    old_node, new_node = ({k: v for k, v in node.items() if k != "default"} for node in (old_node, new_node))
    return _schema(old, new, where, old_node, new_node, asked=asked, seen=seen, bare=bare)


# the keywords of a schema that hold a value to nothing, beside those of an `x-` name
_ANNOTATIONS = frozenset(
    {"title", "description", "examples", "example", "default", "deprecated", "readOnly", "writeOnly", "$comment"}
)


def _says_something(document: _Document, values: Any) -> bool:  # noqa: ANN401
    """Say whether an `additionalProperties` holds a value to anything: a schema of more than annotations.

    A reference is followed (pydantic writes `JsonValue` as a component `{}`), and a union with no keyword beside it
    holds a value to something only if each of its alternatives does.
    """
    if not isinstance(values, dict):
        return False
    node = document.resolve(values)
    keywords = {key for key in node.keys() - _ANNOTATIONS if not key.startswith("x-")}
    # a keyword beside the union (a `type`, an `enum`) holds a value by itself
    if keywords in ({"anyOf"}, {"oneOf"}):
        return all(_says_something(document, alternative) for alternative in node[next(iter(keywords))])
    return bool(keywords)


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
