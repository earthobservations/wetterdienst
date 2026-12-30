# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The served OpenAPI document offers all that the last release offered (GH-3131).

See `tests/ui/openapi_baseline.py` for the baseline and the command that refreshes it, and `tests/ui/openapi_diff.py`
for what is compared. The cases below are the differ's own tests: each kind of break is found, and each kind of
addition passes.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

import pytest

from tests.ui.openapi_baseline import RELEASE, project_version, read_baseline
from tests.ui.openapi_diff import ACCEPTED_BREAKS, CLOSED_RESPONSE_ENUMS, breaking_changes, unaccepted
from tests.ui.openapi_snapshot import build_document, installed_versions, locked_versions

if TYPE_CHECKING:
    from collections.abc import Callable

_BREAK = (
    "The served OpenAPI document no longer offers what the last release did (tests/ui/openapi.baseline.json). "
    "A client written against that release breaks on it: restore it, or, for a change that is meant, name it in "
    "ACCEPTED_BREAKS of tests/ui/openapi_diff.py with the reason, add a **Breaking** entry to the changelog, and say "
    "what to do instead. The baseline itself is refreshed only in a release commit (`uv run poe contracts:baseline`)."
)


def test_the_document_offers_all_the_last_release_offered() -> None:
    """A path, parameter, status, member or enum member of the last release is still there, with its type."""
    # the document differs in detail between versions of FastAPI and pydantic, as the snapshot test says
    if installed_versions() != locked_versions():
        pytest.skip(f"the baseline is compared with the versions {locked_versions()}, {installed_versions()} installed")

    found = unaccepted(breaking_changes(read_baseline(), build_document()))

    assert not found, f"{_BREAK}\n" + "\n".join(found[:40])


def test_the_baseline_is_the_document_of_the_release_in_pyproject() -> None:
    """The release commit refreshes the baseline: `x-release` is the version `pyproject.toml` has when it is made."""
    assert read_baseline()[RELEASE] == project_version(), (
        "run `uv run poe contracts:baseline` in the release commit, see .github/RELEASE_STRATEGY.md"
    )


def test_every_approved_break_says_why() -> None:
    """An entry of `ACCEPTED_BREAKS` is a finding as the differ words it, and a reason."""
    for finding, reason in ACCEPTED_BREAKS.items():
        assert finding.split(" ")[0] in {"GET", "PUT", "POST", "DELETE", "PATCH"} or finding.startswith("/"), finding
        assert len(reason) > 20, finding


# --- the differ ----------------------------------------------------------------------------------


def _document() -> dict[str, Any]:
    """Make a small document with a parameter, an enum, a union and an object in a response."""
    return {
        "openapi": "3.1.0",
        "paths": {
            "/api/v1/things": {
                "get": {
                    "operationId": "things_api_things_get",
                    "parameters": [
                        {
                            "name": "kind",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "enum": ["a", "b"]},
                        },
                        {
                            "name": "ids",
                            "in": "query",
                            "required": False,
                            "style": "form",
                            "explode": False,
                            "schema": {"type": "array", "items": {"type": "string"}},
                        },
                        {
                            "name": "limit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "integer", "default": 10, "minimum": 1, "maximum": 100},
                        },
                        {
                            "name": "code",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "pattern": "^[a-z]+$", "maxLength": 8},
                        },
                        {
                            "name": "size",
                            "in": "query",
                            "required": False,
                            "schema": {
                                "anyOf": [{"type": "integer", "exclusiveMinimum": 0}, {"type": "null"}],
                                "default": None,
                            },
                        },
                    ],
                    "requestBody": {
                        "required": False,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Filter"}}},
                    },
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Things"}}},
                        },
                        "404": {"description": "none", "headers": {"Retry-After": {"schema": {"type": "integer"}}}},
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "Things": {
                    "type": "object",
                    "required": ["id", "kind"],
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string", "enum": ["a", "b"]},
                        "size": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                        "tags": {"type": "array", "items": {"$ref": "#/components/schemas/Tag"}},
                    },
                },
                "Filter": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string", "minLength": 1, "maxLength": 20},
                        "mode": {"type": "string", "enum": ["x", "y"], "default": "x"},
                        "ids": {"type": "array", "items": {"type": "string"}, "maxItems": 50},
                    },
                },
                "Tag": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}},
            }
        },
    }


def _changed(edit: Any) -> list[str]:  # noqa: ANN401
    """Edit a copy of the document and say what the edit breaks."""
    current = copy.deepcopy(_document())
    edit(current)
    return breaking_changes(_document(), current)


_OP = ("paths", "/api/v1/things", "get")
_FILTER = ("components", "schemas", "Filter")
_THINGS = ("components", "schemas", "Things")


def _at(document: dict[str, Any], *path: str) -> Any:  # noqa: ANN401
    for part in path:
        document = document[part]
    return document


def _parameter(document: dict[str, Any], name: str) -> dict[str, Any]:
    """Give the schema of a parameter of the operation by its name."""
    return next(p for p in _at(document, *_OP)["parameters"] if p["name"] == name)["schema"]


def test_a_document_is_not_a_break_of_itself() -> None:
    """The differ finds nothing where nothing changed."""
    assert breaking_changes(_document(), _document()) == []


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        pytest.param(lambda d: d["paths"].pop("/api/v1/things"), "/api/v1/things was removed", id="path-removed"),
        pytest.param(
            lambda d: _at(d, "paths", "/api/v1/things").pop("get"), "GET /api/v1/things was removed", id="operation"
        ),
        pytest.param(lambda d: _at(d, *_OP).update(operationId="things_get"), "operationId changed", id="operation-id"),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"].pop(0), "parameter kind (query) was removed", id="param-removed"
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"][0].update(name="type"),
            "parameter kind (query) was removed",
            id="param-renamed",
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"][0].update(required=True),
            "parameter kind (query) became required",
            id="required",
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"].append({"name": "x", "in": "query", "required": True, "schema": {}}),
            "parameter x (query) was added and is required",
            id="new-required",
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"][0]["schema"]["enum"].remove("b"),
            'enum members "b" were removed',
            id="param-enum-removed",
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"][0]["schema"].update(type="integer"),
            "type changed from string to integer",
            id="param-type",
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"][1].update(explode=True),
            "explode changed from False to True",
            id="explode",
        ),
        pytest.param(lambda d: _at(d, *_OP)["responses"].pop("404"), "response 404 was removed", id="status-removed"),
        pytest.param(
            lambda d: _at(d, *_OP)["responses"]["404"]["headers"].clear(), "header Retry-After was removed", id="header"
        ),
        pytest.param(
            lambda d: _at(d, *_OP)["responses"]["200"].update(content={"text/csv": {}}),
            "media type application/json was removed",
            id="media-type",
        ),
        pytest.param(lambda d: _at(d, *_THINGS)["properties"].pop("id"), "member id was removed", id="member-removed"),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(identifier=_at(d, *_THINGS)["properties"].pop("id")),
            "member id was removed",
            id="member-renamed",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["id"].update(type="integer"),
            "type changed from string to integer",
            id="member-type",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["required"].remove("id"),
            "member id is no longer always there",
            id="required-gone",
        ),
        # what a request takes may not be one thing less (a response may, GH-3889)
        pytest.param(
            lambda d: _parameter(d, "size")["anyOf"].pop(0),
            "integer is no longer one of the alternatives",
            id="request-union-alternative-removed",
        ),
        pytest.param(
            lambda d: _parameter(d, "size").update(anyOf=[{"type": "integer", "exclusiveMinimum": 0}]),
            "null is no longer one of the alternatives",
            id="request-became-not-nullable",
        ),
        # an enum of a response that is a free string now is a type change for a typed client (GH-3889)
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(kind={"type": "string"}),
            'the enum members "a", "b" became a free string',
            id="response-enum-became-a-free-string",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(
                kind={"anyOf": [{"type": "string"}, {"type": "null"}]},
            ),
            'the enum members "a", "b" became a free string',
            id="response-enum-became-a-nullable-free-string",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["kind"].update(type=["string", "null"]),
            "type changed from string to ['string', 'null']",
            id="response-type-list-widened",
        ),
        # a client typed from the document handles each alternative of a response and no other (GH-3869)
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["size"]["anyOf"].append({"type": "string"}),
            "string was added to the alternatives of the answer",
            id="response-union-alternative-added",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(
                tags={"anyOf": [_at(d, *_THINGS)["properties"]["tags"], {"type": "null"}]}
            ),
            "null was added to the alternatives of the answer",
            id="response-array-became-nullable",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(id={"anyOf": [{"type": "string"}, {"type": "null"}]}),
            "null was added to the alternatives of the answer",
            id="response-member-became-nullable",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["tags"].update(
                items={"anyOf": [{"$ref": "#/components/schemas/Tag"}, {"type": "string"}]}
            ),
            "string was added to the alternatives of the answer",
            id="response-items-became-a-union",
        ),
        pytest.param(
            lambda d: _at(d, "components", "schemas", "Tag")["properties"].pop("name"),
            "member name was removed",
            id="through-a-reference",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["tags"].update(items={"type": "string"}),
            "type changed from object to string",
            id="items",
        ),
        pytest.param(
            lambda d: _parameter(d, "limit").update(default=20), "default changed from 10 to 20", id="default-changed"
        ),
        pytest.param(
            lambda d: _parameter(d, "limit").pop("default"), "default changed from 10 to null", id="default-removed"
        ),
        pytest.param(
            lambda d: _parameter(d, "kind").update(default="a"), 'default changed from null to "a"', id="default-added"
        ),
        pytest.param(
            lambda d: _parameter(d, "size").update(default=5), "default changed from null to 5", id="union-default"
        ),
        pytest.param(lambda d: _parameter(d, "limit").update(minimum=2), "minimum became >= 2 (was >= 1)", id="min"),
        pytest.param(
            lambda d: _parameter(d, "limit").update(maximum=50), "maximum became <= 50 (was <= 100)", id="max"
        ),
        pytest.param(
            lambda d: _parameter(d, "limit").update(exclusiveMinimum=1), "minimum became > 1 (was >= 1)", id="min-open"
        ),
        pytest.param(
            lambda d: _parameter(d, "kind").update(maximum=9, type="string"), "maximum became <= 9", id="bound-added"
        ),
        pytest.param(
            lambda d: _parameter(d, "code").update(maxLength=4), "maxLength became 4 (was 8)", id="max-length"
        ),
        pytest.param(lambda d: _parameter(d, "code").update(minLength=3), "minLength became 3", id="min-length-added"),
        pytest.param(
            lambda d: _parameter(d, "size")["anyOf"][0].update(exclusiveMinimum=5),
            "minimum became > 5 (was > 0)",
            id="bound-of-an-alternative",
        ),
        pytest.param(
            lambda d: _parameter(d, "code").update(pattern="^[a-c]+$"),
            "pattern changed from ^[a-z]+$ to ^[a-c]+$",
            id="pattern-changed",
        ),
        pytest.param(
            lambda d: _parameter(d, "kind").update(pattern="^a"), "now has the pattern ^a", id="pattern-added"
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["name"].update(maxLength=10),
            "request body application/json.name: maxLength became 10 (was 20)",
            id="body-max-length",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["name"].update(minLength=2),
            "request body application/json.name: minLength became 2 (was 1)",
            id="body-min-length",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["mode"].update(default="y"),
            "request body application/json.mode: default changed",
            id="body-default",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["mode"]["enum"].remove("y"),
            'request body application/json.mode: enum members "y" were removed',
            id="body-enum",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["ids"].update(maxItems=5),
            "ids: maxItems became 5 (was 50)",
            id="body-max-items",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["ids"].update(minItems=1),
            "ids: minItems became 1",
            id="body-min-items",
        ),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"]["ids"]["items"].update(pattern="^[0-9]+$"),
            "ids[]: now has the pattern ^[0-9]+$",
            id="body-pattern-of-the-items",
        ),
    ],
)
def test_a_break_is_found(edit: Any, expected: str) -> None:  # noqa: ANN401
    """Each thing the last release offered is found missing or different, down to the member of a member."""
    found = _changed(edit)

    assert any(expected in finding for finding in found), found


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda d: d["paths"].update({"/api/v1/new": {"get": {"responses": {}}}}), id="path"),
        pytest.param(lambda d: _at(d, "paths", "/api/v1/things").update(post={"responses": {}}), id="operation"),
        pytest.param(
            lambda d: _at(d, *_OP)["parameters"].append({"name": "x", "in": "query", "schema": {"type": "string"}}),
            id="optional-parameter",
        ),
        pytest.param(lambda d: _at(d, *_OP)["parameters"][0]["schema"]["enum"].append("c"), id="parameter-enum-member"),
        pytest.param(lambda d: _at(d, *_OP)["responses"].update({"500": {"description": "bug"}}), id="status"),
        pytest.param(lambda d: _at(d, *_OP)["responses"]["200"]["content"].update({"text/csv": {}}), id="media-type"),
        pytest.param(lambda d: _at(d, *_THINGS)["properties"].update(extra={"type": "string"}), id="member"),
        pytest.param(lambda d: _at(d, *_THINGS)["required"].append("size"), id="member-now-required-in-a-response"),
        pytest.param(lambda d: _at(d, *_THINGS)["properties"]["kind"]["enum"].append("c"), id="response-enum-member"),
        # an enum of a response may lose members, as a union an alternative; of a request it may not (GH-3889)
        pytest.param(lambda d: _at(d, *_THINGS)["properties"]["kind"]["enum"].remove("a"), id="response-enum-removed"),
        # an answer may be one thing less (`number | null` that is `number`): the client handles it already (GH-3889)
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["size"]["anyOf"].pop(0), id="response-union-alternative-removed"
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(size={"type": "integer"}),
            id="response-union-became-its-alternative",
        ),
        # a new alternative that is only an enum member of an enum string is the enum gaining a member (GH-3889)
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(
                kind={"anyOf": [_at(d, *_THINGS)["properties"]["kind"], {"const": "c"}]}
            ),
            id="response-enum-member-as-a-const-alternative",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"].update(
                kind={"anyOf": [_at(d, *_THINGS)["properties"]["kind"], {"type": "string", "enum": ["c", "d"]}]}
            ),
            id="response-enum-members-as-an-enum-alternative",
        ),
        # what a request takes may be a free string now: looser, an addition
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"].update(mode={"type": "string", "default": "x"}),
            id="request-free-string",
        ),
        # what a request takes may be one more thing (the opposite of a response, which must not: GH-3869)
        pytest.param(lambda d: _parameter(d, "size")["anyOf"].append({"type": "string"}), id="request-union"),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"].update(
                ids={"anyOf": [_at(d, *_FILTER)["properties"]["ids"], {"type": "null"}]}
            ),
            id="request-body-array-became-nullable",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["size"]["anyOf"][0].update(description="how many", minimum=0),
            id="response-alternative-of-the-same-type",
        ),
        pytest.param(
            lambda d: _at(d, *_THINGS)["properties"]["id"].update(
                description="the id", title="Id", default="x", minLength=3, pattern="^a", examples=["abc"]
            ),
            id="description-title-and-constraints-of-an-answer",
        ),
        pytest.param(lambda d: _parameter(d, "limit").update(minimum=0), id="looser-minimum"),
        pytest.param(lambda d: _parameter(d, "limit").update(maximum=500), id="looser-maximum"),
        pytest.param(lambda d: _parameter(d, "limit").pop("minimum"), id="minimum-dropped"),
        pytest.param(
            lambda d: _parameter(d, "limit").update(exclusiveMaximum=500), id="an-exclusive-bound-beyond-the-maximum"
        ),
        pytest.param(lambda d: _parameter(d, "code").update(maxLength=64, minLength=0), id="looser-length"),
        pytest.param(lambda d: _parameter(d, "code").pop("pattern"), id="pattern-dropped"),
        pytest.param(lambda d: _parameter(d, "size")["anyOf"][0].pop("exclusiveMinimum"), id="bound-of-an-alternative"),
        pytest.param(lambda d: _parameter(d, "limit").update(description="how many", title="Limit"), id="describing"),
        pytest.param(lambda d: _at(d, *_FILTER)["properties"]["name"].update(maxLength=40), id="body-looser-length"),
        pytest.param(lambda d: _at(d, *_FILTER)["properties"]["mode"]["enum"].append("z"), id="body-enum-member"),
        pytest.param(lambda d: _at(d, *_FILTER)["properties"]["ids"].update(maxItems=500, minItems=0), id="body-items"),
        pytest.param(
            lambda d: _at(d, *_FILTER)["properties"].update(extra={"type": "string", "minLength": 4, "default": "q"}),
            id="body-new-member-with-constraints",
        ),
        pytest.param(lambda d: d.update(info={"title": "Wetterdienst"}, servers=[], tags=[]), id="info"),
        pytest.param(lambda d: _at(d, *_OP).update(deprecated=True), id="deprecated"),
    ],
)
def test_an_addition_is_not_a_break(edit: Any) -> None:  # noqa: ANN401
    """New paths, operations, optional parameters, statuses, media types, members and enum members pass."""
    assert _changed(edit) == []


def _with_format(document: dict[str, Any], where: tuple[str, ...], member: str, value: str | None) -> None:
    node = _at(document, *where)["properties"][member]
    if value is None:
        node.pop("format", None)
    else:
        node["format"] = value


@pytest.mark.parametrize(("where", "label"), [(_THINGS, "200 application/json"), (_FILTER, "request body")])
def test_a_format_that_is_added_changed_or_taken_away_is_a_finding_of_an_answer_and_of_a_request(
    where: tuple[str, ...], label: str
) -> None:
    """`date-time` makes a generated client read a date, so the `format` of a member is part of its type (GH-4892)."""
    before = _document()
    member = next(iter(_at(before, *where)["properties"]))
    added = copy.deepcopy(before)
    _with_format(added, where, member, "date-time")
    found = breaking_changes(before, added)
    assert len(found) == 1
    assert label in found[0]
    assert found[0].endswith(f".{member}: format changed from none to date-time")
    # taken away, and changed from one to another
    assert breaking_changes(added, before)[0].endswith(f".{member}: format changed from date-time to none")
    changed = copy.deepcopy(added)
    _with_format(changed, where, member, "date")
    assert breaking_changes(added, changed)[0].endswith(f".{member}: format changed from date-time to date")
    assert breaking_changes(added, copy.deepcopy(added)) == []


def test_a_reference_that_moved_is_not_a_break() -> None:
    """The same response written inline or as a reference to a component compares alike."""
    inline = _document()["paths"]["/api/v1/things"]["get"]["responses"]["404"]

    def move(document: dict[str, Any]) -> None:
        document["components"]["responses"] = {"NotFound": inline}
        _at(document, *_OP)["responses"]["404"] = {"$ref": "#/components/responses/NotFound"}

    assert _changed(move) == []


def test_a_recursive_schema_ends() -> None:
    """A schema that holds itself is compared once."""
    baseline = _document()
    baseline["components"]["schemas"]["Tag"]["properties"]["children"] = {
        "type": "array",
        "items": {"$ref": "#/components/schemas/Tag"},
    }

    assert breaking_changes(baseline, copy.deepcopy(baseline)) == []


def test_an_approved_break_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """A finding named in `ACCEPTED_BREAKS` does not fail the check, and any other still does."""
    finding = "GET /y 200: media type application/json was removed"
    monkeypatch.setitem(ACCEPTED_BREAKS, finding, "a reason")

    assert unaccepted([finding, "GET /x was removed"]) == ["GET /x was removed"]


def _shared_document() -> dict[str, Any]:
    """Build a document whose component `Shared` is a member of both the request body and the answer."""
    document = _document()
    document["components"]["schemas"]["Shared"] = {
        "type": "object",
        "properties": {"v": {"type": "integer"}, "w": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
    }
    for name in ("Filter", "Things"):
        _at(document, "components", "schemas", name)["properties"]["shared"] = {"$ref": "#/components/schemas/Shared"}
    return document


def _shared_changed(edit: Any) -> list[str]:  # noqa: ANN401
    current = copy.deepcopy(_shared_document())
    edit(current)
    return breaking_changes(_shared_document(), current)


def test_a_component_in_a_request_and_an_answer_is_judged_by_each_use() -> None:
    """Widening a shared component is one finding, at the answer: a request that takes more is an addition (GH-3869)."""
    nullable = {"anyOf": [{"type": "integer"}, {"type": "null"}]}

    found = _shared_changed(lambda d: _at(d, "components", "schemas", "Shared")["properties"].update(v=nullable))

    assert found == [
        "GET /api/v1/things 200 application/json.shared.v: null was added to the alternatives of the answer"
    ]


def test_a_response_type_list_that_lost_a_type_is_narrowed_and_one_that_gained_is_a_finding() -> None:
    """`["number", "null"]` written as a list of types follows the rule of the union written as `anyOf` (GH-3889)."""
    wide = _document()
    _at(wide, *_THINGS)["properties"]["size"] = {"type": ["integer", "null"]}
    narrow = copy.deepcopy(wide)
    _at(narrow, *_THINGS)["properties"]["size"] = {"type": "integer"}

    assert breaking_changes(wide, narrow) == []
    assert breaking_changes(narrow, wide) == [
        "GET /api/v1/things 200 application/json.size: type changed from integer to ['integer', 'null']"
    ]


def test_a_response_enum_that_is_a_free_string_in_a_union_is_a_finding() -> None:
    """An enum string that is a free string beside `null` now is told as the enum, not as a string that was added."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["kind"] = {
        "anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]
    }
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["kind"]["anyOf"][0] = {"type": "string"}

    assert breaking_changes(baseline, current) == [
        'GET /api/v1/things 200 application/json.kind: the enum members "a", "b" became a free string'
    ]


def test_a_new_enum_member_beside_a_nullable_enum_is_not_a_break() -> None:
    """The members may grow as an alternative of their own, beside `null`, without a string that was added."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["kind"] = {
        "anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]
    }
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["kind"]["anyOf"].insert(1, {"type": "string", "const": "c"})

    assert breaking_changes(baseline, current) == []


def test_a_new_alternative_that_is_not_an_enum_member_is_still_a_finding_beside_an_enum() -> None:
    """Only an enum member is let through: a string that is free, or an object, is a new alternative."""
    for alternative in ({"type": "string"}, {"type": "object"}, {"type": "integer", "const": 1}):
        current = copy.deepcopy(_document())
        kind = _at(current, *_THINGS)["properties"]["kind"]
        _at(current, *_THINGS)["properties"]["kind"] = {"anyOf": [kind, alternative]}

        found = breaking_changes(_document(), current)

        assert len(found) == 1
        assert "was added to the alternatives of the answer" in found[0]


def test_dropping_one_of_several_object_alternatives_of_a_response_is_not_a_break() -> None:
    """A removed object among objects is a removed alternative, not a member that was removed of the one left."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["shape"] = {
        "oneOf": [
            {"type": "object", "properties": {"a": {"type": "string"}}},
            {"type": "object", "properties": {"b": {"type": "string"}}},
        ]
    }
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["shape"]["oneOf"].pop(0)

    assert breaking_changes(baseline, current) == []


def test_an_enum_that_became_a_free_string_in_a_component_of_a_request_and_an_answer_is_one_finding() -> None:
    """A shared component's enum that is free now is a looser request, an addition, and a type change of the answer."""
    baseline = _shared_document()
    _at(baseline, "components", "schemas", "Shared")["properties"]["e"] = {"type": "string", "enum": ["a", "b"]}
    current = copy.deepcopy(baseline)
    _at(current, "components", "schemas", "Shared")["properties"]["e"] = {"type": "string"}

    assert breaking_changes(baseline, current) == [
        'GET /api/v1/things 200 application/json.shared.e: the enum members "a", "b" became a free string'
    ]


def test_a_new_enum_member_of_a_component_of_a_request_and_an_answer_is_not_a_break() -> None:
    """A shared enum may grow, as a member or as an alternative of its own, at both uses."""
    baseline = _shared_document()
    _at(baseline, "components", "schemas", "Shared")["properties"]["e"] = {"type": "string", "enum": ["a", "b"]}
    grown = copy.deepcopy(baseline)
    _at(grown, "components", "schemas", "Shared")["properties"]["e"]["enum"].append("c")
    alternative = copy.deepcopy(baseline)
    _at(alternative, "components", "schemas", "Shared")["properties"]["e"] = {
        "anyOf": [{"type": "string", "enum": ["a", "b"]}, {"const": "c"}]
    }

    assert breaking_changes(baseline, grown) == []
    assert breaking_changes(baseline, alternative) == []


def test_a_union_that_lost_an_alternative_in_a_component_of_a_request_and_an_answer_is_a_finding_at_the_request() -> (
    None
):
    """A shared alternative that goes breaks the caller that sends it, and not the one that reads it (GH-3889)."""
    found = _shared_changed(
        lambda d: _at(d, "components", "schemas", "Shared")["properties"].update(w={"type": "string"})
    )

    assert found == [
        "GET /api/v1/things: request body application/json.shared.w: null is no longer one of the alternatives"
    ]


def test_a_request_type_list_that_lost_a_type_is_a_finding() -> None:
    """What a request takes may not be a type less, written as a list of types either (GH-3889)."""
    baseline = _document()
    _parameter(baseline, "limit")["type"] = ["integer", "null"]
    current = copy.deepcopy(baseline)
    _parameter(current, "limit")["type"] = "integer"

    found = breaking_changes(baseline, current)

    assert found == ["GET /api/v1/things: parameter limit (query): type changed from ['integer', 'null'] to integer"]


@pytest.mark.parametrize(
    "alternative",
    [
        pytest.param({"const": None}, id="const-null"),
        pytest.param({"enum": [None]}, id="enum-null"),
        pytest.param({"const": 1}, id="const-integer"),
        pytest.param({"const": {"k": 1}}, id="const-object"),
        pytest.param({"enum": ["c", None]}, id="enum-with-a-null"),
    ],
)
def test_an_alternative_without_a_type_is_an_enum_member_only_of_the_type_of_the_enum(
    alternative: dict[str, Any],
) -> None:
    """`{"const": null}` beside a string enum makes the answer nullable, the break GH-3869 made of it."""
    current = copy.deepcopy(_document())
    kind = _at(current, *_THINGS)["properties"]["kind"]
    _at(current, *_THINGS)["properties"]["kind"] = {"anyOf": [kind, alternative]}

    found = breaking_changes(_document(), current)

    assert len(found) == 1
    assert "was added to the alternatives of the answer" in found[0]


def test_an_alternative_without_a_type_that_is_an_enum_member_of_a_number_enum_passes() -> None:
    """An integer constant is a member of a number enum."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["kind"] = {"type": "number", "enum": [0.5, 1.5]}
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["kind"] = {
        "anyOf": [copy.deepcopy(_at(baseline, *_THINGS)["properties"]["kind"]), {"const": 2}]
    }

    assert breaking_changes(baseline, current) == []


def test_a_member_that_changed_in_an_object_alternative_is_found_where_another_was_dropped() -> None:
    """`oneOf[{x: string}, {y: string}]` that is `oneOf[{x: integer, y: string}]` has changed `x`, not dropped it."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["shape"] = {
        "oneOf": [
            {"type": "object", "properties": {"x": {"type": "string"}}},
            {"type": "object", "properties": {"y": {"type": "string"}}},
        ]
    }
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["shape"] = {
        "oneOf": [{"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "string"}}}]
    }

    assert breaking_changes(baseline, current) == [
        "GET /api/v1/things 200 application/json.shape.x: type changed from string to integer"
    ]


def test_a_recursive_schema_whose_union_is_narrowed_ends_and_passes() -> None:
    """`child: Node | null` that is `child: Node` is a narrowed response, and compares in finite time (GH-3889)."""
    baseline = _document()
    node = {
        "type": "object",
        "properties": {"child": {"anyOf": [{"$ref": "#/components/schemas/Node"}, {"type": "null"}]}},
    }
    baseline["components"]["schemas"]["Node"] = node
    _at(baseline, *_THINGS)["properties"]["root"] = {"$ref": "#/components/schemas/Node"}
    current = copy.deepcopy(baseline)
    current["components"]["schemas"]["Node"] = {
        "type": "object",
        "properties": {"child": {"$ref": "#/components/schemas/Node"}},
    }

    assert breaking_changes(baseline, current) == []
    assert breaking_changes(current, baseline) == [
        "GET /api/v1/things 200 application/json.root.child: null was added to the alternatives of the answer"
    ]


def _closed_baseline(member: str) -> dict[str, Any]:
    """Make a document whose answer has a nullable enum `member` and a nullable enum `kind`, both of two members."""
    baseline = _document()
    properties = _at(baseline, *_THINGS)["properties"]
    properties[member] = {"anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]}
    properties["kind"] = {"anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]}
    return baseline


def test_the_closed_response_enums_are_the_two_of_the_answers() -> None:
    """Only a parameter's `aggregation` and `timestamp_position` are closed at 1.0.0 (maintainer, 2026-11-09)."""
    assert {"aggregation", "timestamp_position"} == CLOSED_RESPONSE_ENUMS


@pytest.mark.parametrize("member", ["aggregation", "timestamp_position"])
@pytest.mark.parametrize("as_alternative", [False, True], ids=["in-the-enum", "as-an-alternative"])
def test_a_new_member_of_a_closed_response_enum_is_a_break(*, member: str, as_alternative: bool) -> None:
    """`aggregation` and `timestamp_position` are closed at 1.0.0: a member added to either in an answer is a break."""
    baseline = _closed_baseline(member)
    current = copy.deepcopy(baseline)
    alternatives = _at(current, *_THINGS)["properties"][member]["anyOf"]
    if as_alternative:
        alternatives.insert(1, {"type": "string", "const": "c"})
    else:
        alternatives[0]["enum"].append("c")

    found = breaking_changes(baseline, current)

    assert found, "a new member of a closed enum passed"
    assert all(member in finding for finding in found)


@pytest.mark.parametrize("member", ["aggregation", "timestamp_position"])
@pytest.mark.parametrize("as_alternative", [False, True], ids=["in-the-enum", "as-an-alternative"])
def test_a_new_member_of_another_response_enum_still_passes(*, member: str, as_alternative: bool) -> None:
    """Only the two are closed: `kind`, beside them in the same answer, may gain a member in a minor release."""
    baseline = _closed_baseline(member)
    current = copy.deepcopy(baseline)
    alternatives = _at(current, *_THINGS)["properties"]["kind"]["anyOf"]
    if as_alternative:
        alternatives.insert(1, {"type": "string", "const": "c"})
    else:
        alternatives[0]["enum"].append("c")

    assert breaking_changes(baseline, current) == []


def test_a_closed_response_enum_may_lose_a_member() -> None:
    """The closure is of additions: a response enum that loses a member is none, as for every other."""
    baseline = _closed_baseline("aggregation")
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["aggregation"]["anyOf"][0]["enum"].remove("b")

    assert breaking_changes(baseline, current) == []


def _grown(baseline: dict[str, Any], *path: str) -> dict[str, Any]:
    """Copy a document and add a member `c` to the enum at `path`."""
    current = copy.deepcopy(baseline)
    _at(current, *path)["enum"].append("c")
    return current


def test_a_new_member_of_a_request_member_called_aggregation_is_an_addition() -> None:
    """The closure is of the answers: a request body member of that name may take more, as every enum of a request."""
    baseline = _document()
    _at(baseline, *_FILTER)["properties"]["aggregation"] = {"type": "string", "enum": ["a", "b"]}

    assert breaking_changes(baseline, _grown(baseline, *_FILTER, "properties", "aggregation")) == []


def test_a_response_aggregation_that_was_a_free_string_and_is_an_enum_now_is_no_break() -> None:
    """A free string that becomes an enum is narrowed, not grown: no member was added to a closed set."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"]["aggregation"] = {"type": "string"}
    current = copy.deepcopy(baseline)
    _at(current, *_THINGS)["properties"]["aggregation"] = {"type": "string", "enum": ["a", "b"]}

    assert breaking_changes(baseline, current) == []


@pytest.mark.parametrize(
    ("name", "node"),
    [
        pytest.param(
            "aggregation_method", {"type": "string", "enum": ["a", "b"]}, id="a-name-that-only-starts-with-it"
        ),
        pytest.param("unaggregation", {"type": "string", "enum": ["a", "b"]}, id="a-name-that-only-ends-with-it"),
        pytest.param(
            "aggregation",
            {"type": "object", "properties": {"mode": {"type": "string", "enum": ["a", "b"]}}},
            id="an-enum-under-an-object-called-so",
        ),
    ],
)
def test_a_new_member_of_another_enum_that_has_the_name_in_it_passes(name: str, node: dict[str, Any]) -> None:
    """Only the member that is called `aggregation` or `timestamp_position` itself is closed, not one near it."""
    baseline = _document()
    _at(baseline, *_THINGS)["properties"][name] = node
    path = ("properties", name) if "enum" in node else ("properties", name, "properties", "mode")

    assert breaking_changes(baseline, _grown(baseline, *_THINGS, *path)) == []


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/components/schemas/{name}"}


def _union_document() -> dict[str, Any]:
    """Build a document whose answer and request body are a union of two named objects, as a `json | geojson` one is."""
    document = _document()
    schemas = document["components"]["schemas"]
    schemas["Dict"] = {
        "type": "object",
        "required": ["values"],
        "properties": {"values": {"type": "array", "items": {"type": "number"}}, "unit": {"type": "string"}},
    }
    schemas["Features"] = {
        "type": "object",
        "required": ["features"],
        "properties": {"features": {"type": "array", "items": {"type": "string"}}},
    }
    operation = _at(document, *_OP)
    for content in (operation["responses"]["200"]["content"], operation["requestBody"]["content"]):
        content["application/json"]["schema"] = {"anyOf": [_ref("Dict"), _ref("Features")]}
    return document


_ANSWER = "GET /api/v1/things 200 application/json"
_ASKED = "GET /api/v1/things: request body application/json"


def _union_changed(edit: Any) -> list[str]:  # noqa: ANN401
    current = copy.deepcopy(_union_document())
    edit(current["components"]["schemas"])
    return breaking_changes(_union_document(), current)


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        pytest.param(
            lambda s: s["Dict"]["properties"].pop("unit"),
            [f"{_ANSWER}<Dict>: member unit was removed", f"{_ASKED}<Dict>: member unit was removed"],
            id="member-removed",
        ),
        pytest.param(
            lambda s: s["Dict"]["properties"]["values"]["items"].update(type="string"),
            [
                f"{_ANSWER}<Dict>.values[]: type changed from number to string",
                f"{_ASKED}<Dict>.values[]: type changed from number to string",
            ],
            id="member-type",
        ),
        pytest.param(
            lambda s: s["Dict"].pop("required"),
            [f"{_ANSWER}<Dict>: member values is no longer always there"],
            id="answer-member-may-be-missing",
        ),
        pytest.param(
            lambda s: s["Features"].update(required=["features", "extra"], properties={"extra": {"type": "string"}}),
            [
                f"{_ANSWER}<Features>: member features was removed",
                f"{_ASKED}<Features>: member extra became required",
                f"{_ASKED}<Features>: member features was removed",
            ],
            id="the-other-alternative",
        ),
        # the changed `Dict` has no member `unit` and `Features` would take it as it is: the name tells it apart
        pytest.param(
            lambda s: (
                s["Features"]["properties"].update(copy.deepcopy(s["Dict"]["properties"])),
                s["Features"].update(required=["features", "values"]),
                s["Dict"]["properties"].pop("unit"),
            ),
            [
                f"{_ANSWER}<Dict>: member unit was removed",
                f"{_ASKED}<Dict>: member unit was removed",
                f"{_ASKED}<Features>: member values became required",
            ],
            id="another-alternative-has-all-the-members",
        ),
    ],
)
def test_a_change_inside_a_named_alternative_is_told_member_by_member(edit: Any, expected: list[str]) -> None:  # noqa: ANN401
    """A change inside `values` or `stations` answers is not a swap of the alternative (GH-4913)."""
    found = _union_changed(edit)
    # a request that asks for less is told by the baseline rules too; no alternative is told as swapped
    assert not [finding for finding in found if "alternatives" in finding], found
    assert found == expected


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda s: s["Dict"]["properties"].update(extra={"type": "string"}), id="member-added"),
        pytest.param(lambda s: s["Dict"].update(description="the values", title="Values"), id="described"),
        pytest.param(
            lambda s: s["Features"]["properties"].update(more={"type": "integer"}), id="member-added-to-the-other"
        ),
    ],
)
def test_an_addition_inside_a_named_alternative_is_not_a_break(edit: Any) -> None:  # noqa: ANN401
    """A new member of either alternative passes, in the answer and in the request."""
    assert _union_changed(edit) == []


def test_an_alternative_that_was_renamed_and_whose_name_another_took_is_not_a_break_of_it() -> None:
    """The old `Dict` is offered as `Old`; the new `Dict` is one more alternative of the answer."""

    def rename(document: dict[str, Any]) -> None:
        schemas = document["components"]["schemas"]
        schemas["Old"] = schemas["Dict"]
        schemas["Dict"] = {"type": "object", "properties": {"other": {"type": "string"}}}
        operation = _at(document, *_OP)
        for content in (operation["responses"]["200"]["content"], operation["requestBody"]["content"]):
            content["application/json"]["schema"]["anyOf"].insert(0, _ref("Old"))

    current = copy.deepcopy(_union_document())
    rename(current)

    assert breaking_changes(_union_document(), current) == [
        f"{_ANSWER}: Dict was added to the alternatives of the answer"
    ]


def test_an_object_that_became_a_union_is_compared_with_its_namesake() -> None:
    """A component that is one of two alternatives now is told its changes, and the other as added."""
    baseline = _union_document()
    _at(baseline, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = _ref("Dict")
    current = _union_document()
    current["components"]["schemas"]["Dict"]["properties"].pop("unit")

    assert [f for f in breaking_changes(baseline, current) if f.startswith(_ANSWER)] == [
        f"{_ANSWER}: Features was added to the alternatives of the answer",
        f"{_ANSWER}: member unit was removed",
    ]


_MAP = {"type": "object", "additionalProperties": {"$ref": "#/components/schemas/Tag"}}
_FIXED = {"type": "object", "properties": {"metadata": {"type": "string"}, "resolutions": _MAP}}


def _map_change(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Put `before` and then `after` into the answer and into the request body and give the findings of each."""
    findings = []
    for content_of in (lambda o: o["responses"]["200"], lambda o: o["requestBody"]):
        documents = []
        for schema in (before, after):
            document = _document()
            content_of(_at(document, *_OP))["content"]["application/json"]["schema"] = copy.deepcopy(schema)
            documents.append(document)
        findings.append(breaking_changes(*documents))
    return findings[0], findings[1]


def test_a_map_that_became_an_object_of_fixed_members_is_a_finding() -> None:
    """`/coverage` was keyed by resolution and is `metadata` and `resolutions`: `answer["daily"]` breaks (GH-4916)."""
    answer, asked = _map_change(_MAP, _FIXED)

    assert answer == [f"{_ANSWER}: is no longer an object of any key"]
    assert asked == [f"{_ASKED}: is no longer an object of any key"]


def test_an_object_of_fixed_members_that_became_a_map_is_a_finding_by_its_members() -> None:
    """The reverse is told as the members that are gone."""
    answer, asked = _map_change(_FIXED, _MAP)

    assert answer == [f"{_ANSWER}: member metadata was removed", f"{_ANSWER}: member resolutions was removed"]
    assert asked == [f"{_ASKED}: member metadata was removed", f"{_ASKED}: member resolutions was removed"]


@pytest.mark.parametrize(
    ("after", "expected_answer", "expected_asked"),
    [
        pytest.param(
            {"type": "object", "additionalProperties": False},
            ["is no longer an object of any key"],
            ["is no longer an object of any key"],
            id="closed",
        ),
        pytest.param({"type": "object"}, ["the values under its keys are no longer typed"], [], id="free"),
        pytest.param(
            {"type": "object", "additionalProperties": True},
            ["the values under its keys are no longer typed"],
            [],
            id="open",
        ),
        pytest.param(
            {**_MAP, "properties": {"metadata": {"type": "string"}}},
            ["member metadata is no value of the map it was added to"],
            ["member metadata is no value of the map it was added to"],
            id="a-member-of-another-type-beside-the-keys",
        ),
    ],
)
def test_a_map_that_lost_what_it_said_of_a_key_is_a_finding(
    after: dict[str, Any], expected_answer: list[str], expected_asked: list[str]
) -> None:
    """A map that is closed, untyped or has a key of another type now is another object to a client."""
    answer, asked = _map_change(_MAP, after)

    assert answer == [f"{_ANSWER}: {finding}" for finding in expected_answer]
    assert asked == [f"{_ASKED}: {finding}" for finding in expected_asked]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(
            _MAP,
            {**_MAP, "properties": {"daily": {"$ref": "#/components/schemas/Tag"}}},
            id="a-key-of-the-map-type-is-named",
        ),
        pytest.param(_MAP, {**_MAP, "title": "Resolutions"}, id="described"),
        pytest.param({"type": "object"}, _FIXED, id="a-free-object-got-members"),
        pytest.param(
            {"type": "object", "additionalProperties": True},
            {"type": "object", "properties": {"a": {"type": "string"}}},
            id="an-open-object-got-members",
        ),
    ],
)
def test_an_addition_to_an_object_that_is_no_break(before: dict[str, Any], after: dict[str, Any]) -> None:
    """Naming a key with the value of the map, or giving members to an object that said nothing, takes nothing away."""
    answer, asked = _map_change(before, after)

    assert answer == []
    assert asked == []


def test_a_change_inside_an_array_alternative_is_told_by_the_name_of_its_items() -> None:
    """`values` is a list of long rows or of wide ones: a member that goes from one is not a swap of the list."""
    baseline = _union_document()
    rows = {"anyOf": [{"type": "array", "items": _ref("Dict")}, {"type": "array", "items": _ref("Features")}]}
    _at(baseline, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = rows
    current = copy.deepcopy(baseline)
    current["components"]["schemas"]["Features"]["properties"]["features"]["items"] = {"type": "integer"}

    assert [f for f in breaking_changes(baseline, current) if f.startswith(_ANSWER)] == [
        f"{_ANSWER}<Features[]>[].features[]: type changed from string to integer"
    ]


_STRINGS = {"type": "object", "additionalProperties": {"type": "string"}}
#: the wide rows of `values`: a map of numbers, with members and keys of a pattern that are strings
_WIDE = {
    "type": "object",
    "properties": {"station_id": {"type": "string"}},
    "patternProperties": {"_quality_flags$": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
    "additionalProperties": {"anyOf": [{"type": "number"}, {"type": "null"}]},
}


def _with_member(schema: dict[str, Any], name: str, member: dict[str, Any]) -> dict[str, Any]:
    return {**schema, "properties": {**schema.get("properties", {}), name: member}}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(_STRINGS, _with_member(_STRINGS, "unit", {"type": "string", "default": "C"}), id="default"),
        pytest.param(
            {"type": "object", "additionalProperties": {"type": "string", "default": "C"}},
            _with_member(
                {"type": "object", "additionalProperties": {"type": "string", "default": "C"}},
                "unit",
                {"type": "string"},
            ),
            id="default-of-the-values",
        ),
        pytest.param(
            _WIDE,
            _with_member(_WIDE, "x_quality_flags", {"anyOf": [{"type": "string"}, {"type": "null"}]}),
            id="a-key-of-the-pattern-is-named",
        ),
    ],
)
def test_a_member_beside_the_keys_that_is_a_value_of_its_key_passes(
    before: dict[str, Any], after: dict[str, Any]
) -> None:
    """The member is held to what its key held before, the pattern it matches or the map, a default aside."""
    assert _map_change(before, after) == ([], [])


def test_a_descriptive_column_added_to_the_wide_rows_is_a_finding() -> None:
    """Every key of a wide row that is no member was a number, so a typed reader of the columns meets a string."""
    answer, asked = _map_change(_WIDE, _with_member(_WIDE, "station_name", {"type": "string"}))

    assert answer == [f"{_ANSWER}: member station_name is no value of the map it was added to"]
    assert asked == [f"{_ASKED}: member station_name is no value of the map it was added to"]


@pytest.mark.parametrize(
    "before",
    [
        pytest.param({"type": "object", "additionalProperties": True}, id="true"),
        pytest.param({"type": "object", "additionalProperties": {}}, id="empty"),
        pytest.param({"type": "object"}, id="absent"),
    ],
)
def test_an_open_object_that_is_closed_is_a_finding_of_a_request(before: dict[str, Any]) -> None:
    """A caller that sent a key of its own is refused; an answer that has no other keys is none."""
    answer, asked = _map_change(before, {"type": "object", "additionalProperties": False})

    assert answer == []
    assert asked == [f"{_ASKED}: is no longer an object of any key"]


def test_a_map_that_is_null_now_has_no_keys_to_speak_of() -> None:
    """An answer that became less is no break, as for an object of fixed members."""
    answer, _ = _map_change({**_STRINGS, "type": ["object", "null"]}, {"type": "null"})

    assert answer == []


def test_a_closed_enum_beside_objects_in_a_union_is_still_told_as_grown() -> None:
    """Only objects and arrays are paired by name: a named enum is told by its member, whose name closes it."""
    baseline = _union_document()
    baseline["components"]["schemas"]["Aggregation"] = {"type": "string", "enum": ["a", "b"]}
    union = {"anyOf": [_ref("Aggregation"), _ref("Dict"), _ref("Features")]}
    _at(baseline, *_THINGS)["properties"]["aggregation"] = union
    _at(baseline, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = _ref("Things")

    assert breaking_changes(baseline, _grown(baseline, "components", "schemas", "Aggregation")) == [
        f'{_ANSWER}.aggregation: the closed enum gained the members "c"'
    ]


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(_ref("Node"), id="a-map-of-itself"),
        pytest.param({"anyOf": [{"type": "string"}, _ref("Node")]}, id="a-union-with-itself"),
    ],
)
def test_a_key_named_in_a_recursive_map_ends_and_passes(value: dict[str, Any]) -> None:
    """A key of a map that holds itself may be named with the map's value, and the comparison ends."""
    node = {"type": "object", "additionalProperties": value}
    documents = []
    for properties in ({}, {"child": value}):
        document = _document()
        document["components"]["schemas"]["Node"] = {**node, "properties": copy.deepcopy(properties)}
        _at(document, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = _ref("Node")
        documents.append(document)

    assert breaking_changes(*documents) == []


def test_values_that_are_only_described_are_no_types() -> None:
    """A schema of a title alone holds a value to nothing: it is no type of a map's values."""
    described = {"type": "object", "additionalProperties": {"title": "Anything"}}
    fixed = {"type": "object", "properties": {"a": {"type": "string"}}}

    assert _map_change(described, fixed) == ([], [])
    assert _map_change(_STRINGS, described)[0] == [f"{_ANSWER}: the values under its keys are no longer typed"]


@pytest.mark.parametrize(
    ("value", "member", "findings"),
    [
        # a value may be a string and the named member may not: a request refuses what it took
        pytest.param(
            {"anyOf": [{"type": "string"}, _ref("Node")]}, _ref("Node"), ([], ["refused"]), id="narrower-member"
        ),
        # `child: Node | None` adds a null to what an answer's values may be
        pytest.param(_ref("Node"), {"anyOf": [_ref("Node"), {"type": "null"}]}, (["new null"], []), id="nullable"),
    ],
)
def test_a_key_named_in_a_recursive_map_unlike_its_values_ends(
    value: dict[str, Any], member: dict[str, Any], findings: tuple[list[str], list[str]]
) -> None:
    """The comparison ends where the named key and the map's values are not the same schema, too."""
    documents = []
    for properties in ({}, {"child": member}):
        document = _document()
        document["components"]["schemas"]["Node"] = {
            "type": "object",
            "additionalProperties": value,
            "properties": copy.deepcopy(properties),
        }
        _at(document, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = _ref("Node")
        _at(document, *_OP)["requestBody"]["content"]["application/json"]["schema"] = _ref("Node")
        documents.append(document)

    found = breaking_changes(*documents)

    answers, asked = findings
    assert found == [f"{_ANSWER}: member child is no value of the map it was added to" for _ in answers] + [
        f"{_ASKED}: member child is no value of the map it was added to" for _ in asked
    ]


@pytest.mark.parametrize(
    "anything",
    [
        pytest.param(_ref("JsonValue"), id="reference-to-an-untyped-component"),
        pytest.param({"anyOf": [{}, {"type": "null"}]}, id="any-or-null"),
        pytest.param({"anyOf": [{}, {"type": "null"}], "example": 1, "x-unit": "C"}, id="annotated-any-or-null"),
    ],
)
def test_a_map_of_any_value_behind_a_reference_or_a_union_is_untyped(anything: dict[str, Any]) -> None:
    """`dict[str, JsonValue]` and `dict[str, Any | None]` hold a value to nothing, as `{}` does."""
    untyped = {"type": "object", "additionalProperties": anything}
    fixed = {"type": "object", "properties": {"a": {"type": "string"}}}
    documents = []
    for schema in (_STRINGS, untyped, fixed, {"type": "object", "additionalProperties": True}):
        document = _document()
        document["components"]["schemas"]["JsonValue"] = {}
        _at(document, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = schema
        documents.append(document)
    strings, map_of_anything, members, open_map = documents

    assert breaking_changes(strings, map_of_anything) == [f"{_ANSWER}: the values under its keys are no longer typed"]
    assert breaking_changes(map_of_anything, members) == []
    assert breaking_changes(map_of_anything, open_map) == []


def test_a_type_beside_a_union_types_the_values_of_a_map() -> None:
    """A `type` beside alternatives of annotations alone holds a value by itself."""
    typed = {"type": "object", "additionalProperties": {"type": "string", "anyOf": [{"title": "A"}, {"title": "B"}]}}

    answers, _ = _map_change(typed, {"type": "object", "additionalProperties": True})

    assert answers == [f"{_ANSWER}: the values under its keys are no longer typed"]


@pytest.mark.parametrize(
    "anything",
    [
        pytest.param(True, id="true"),
        pytest.param({}, id="empty"),
        pytest.param({"x-unit": "C", "default": "b"}, id="annotated"),
    ],
)
def test_a_request_map_of_any_value_that_is_held_to_something_is_a_finding(anything: Any) -> None:  # noqa: ANN401
    """A request that took any value under its keys asks more once the values are of an enum; an answer asks nothing."""
    untyped = {"type": "object", "additionalProperties": anything}
    of_one = {"type": "object", "additionalProperties": {"type": "string", "enum": ["a"]}}

    assert _map_change(untyped, of_one) == ([], [f'{_ASKED}{{}}: now takes only the enum members "a"'])


def test_a_format_of_values_that_were_of_any_type_is_a_finding_of_an_answer_and_a_request() -> None:
    """`dict[str, JsonValue]` that is `dict[str, datetime]`: a generated client reads a date where it read a string."""
    untyped = {"type": "object", "additionalProperties": {}}
    dates = {"type": "object", "additionalProperties": {"type": "string", "format": "date-time"}}

    assert _map_change(untyped, dates) == (
        [f"{_ANSWER}{{}}: format changed from none to date-time"],
        [f"{_ASKED}{{}}: format changed from none to date-time"],
    )


def test_a_default_beside_a_union_is_not_held_against_a_value() -> None:
    """A named member with a default beside `str | null` values, and values that lose a default, are no findings."""
    values = {"anyOf": [{"type": "string"}, {"type": "null"}]}
    of_strings = {"type": "object", "additionalProperties": values}

    assert _map_change(of_strings, _with_member(of_strings, "a", {"default": 5})) == ([], [])
    defaulted = {"type": "object", "additionalProperties": {**values, "default": "b"}}
    assert _map_change(defaulted, of_strings)[1] == []


@pytest.mark.parametrize(
    "rest",
    [
        pytest.param({"type": "object", "additionalProperties": True}, id="map"),
        pytest.param({"type": "string"}, id="string"),
        pytest.param({"type": "array", "items": _ref("Settings")}, id="list"),
    ],
)
def test_a_field_titled_like_a_component_is_not_taken_for_it(rest: dict[str, Any]) -> None:
    """`settings: Settings | str` that is `settings: str` is a narrowed answer, though pydantic titles it `Settings`."""
    documents = []
    for settings in ({"anyOf": [_ref("Settings"), rest]}, rest):
        document = _document()
        document["components"]["schemas"]["Settings"] = {"type": "object", "properties": {"x": {"type": "string"}}}
        _at(document, *_OP)["responses"]["200"]["content"]["application/json"]["schema"] = {
            "type": "object",
            "properties": {"settings": {**copy.deepcopy(settings), "title": "Settings"}},
        }
        documents.append(document)

    assert breaking_changes(*documents) == []


def _both(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Put a schema of its own into the answer and the request body, before and after, and give the findings of each."""
    answers, asked = _map_change(before, after)
    return sorted(f.removeprefix(_ANSWER) for f in answers), sorted(f.removeprefix(_ASKED) for f in asked)


_NUMBERS = {"type": "object", "additionalProperties": {"type": "number"}}
_FLAGGED = {**_NUMBERS, "patternProperties": {"_flags$": {"type": "string"}}}
_OPEN = {"type": "object"}
_OPEN_FLAGGED = {**_OPEN, "patternProperties": {"_flags$": {"type": "string"}}}


@pytest.mark.parametrize(
    ("before", "after", "answers", "asked"),
    [
        pytest.param(
            _FLAGGED,
            _NUMBERS,
            ["{_flags$}: type changed from string to number"],
            ["{_flags$}: type changed from string to number"],
            id="dropped-for-the-values-of-the-map",
        ),
        pytest.param(
            _NUMBERS,
            _FLAGGED,
            ["{_flags$}: type changed from number to string"],
            ["{_flags$}: type changed from number to string"],
            id="added-over-the-values-of-the-map",
        ),
        pytest.param(
            _FLAGGED,
            {**_NUMBERS, "patternProperties": {"_flags$": {"type": "integer"}}},
            ["{_flags$}: type changed from string to integer"],
            ["{_flags$}: type changed from string to integer"],
            id="changed",
        ),
        pytest.param(_OPEN_FLAGGED, _OPEN, ["{_flags$}: is no longer typed"], [], id="dropped-for-nothing"),
        pytest.param(
            _OPEN,
            _OPEN_FLAGGED,
            [],
            [" keys: now has the pattern _flags$", "{_flags$}: was untyped and takes only string now"],
            id="added-over-nothing",
        ),
        pytest.param(
            _OPEN,
            {**_OPEN, "patternProperties": {"_flags$": {"type": "string", "enum": ["a"]}}},
            [],
            [" keys: now has the pattern _flags$", '{_flags$}: now takes only the enum members "a"'],
            id="added-over-nothing-with-an-enum",
        ),
        pytest.param(
            _OPEN_FLAGGED,
            {**_OPEN, "additionalProperties": False},
            ["{_flags$}: is no longer given"],
            [": is no longer an object of any key", "{_flags$}: is no longer taken"],
            id="closed",
        ),
    ],
)
def test_a_change_of_the_values_of_a_pattern_of_keys(
    before: dict[str, Any], after: dict[str, Any], answers: list[str], asked: list[str]
) -> None:
    """What stands under the keys of a pattern is compared, or what stands for them where the pattern is gone."""
    assert _both(before, after) == (answers, asked)


def _keyed(names: dict[str, Any] | None) -> dict[str, Any]:
    return _NUMBERS if names is None else {**_NUMBERS, "propertyNames": names}


@pytest.mark.parametrize(
    ("before", "after", "answers", "asked"),
    [
        pytest.param(
            {"enum": ["a", "b"], "type": "string"},
            {"enum": ["a"], "type": "string"},
            [],
            [' keys: enum members "b" were removed'],
            id="fewer-keys",
        ),
        pytest.param({"enum": ["a"], "type": "string"}, {"enum": ["a", "b"], "type": "string"}, [], [], id="more-keys"),
        pytest.param(
            None, {"enum": ["a"], "type": "string"}, [], [' keys: now takes only the enum members "a"'], id="restricted"
        ),
        pytest.param(
            {"enum": ["a"], "type": "string"},
            None,
            [' keys: the enum members "a" became a free string'],
            [],
            id="freed",
        ),
        pytest.param(
            None, {"type": "string", "pattern": "^a"}, [], [" keys: now has the pattern ^a"], id="names-patterned"
        ),
    ],
)
def test_a_change_of_what_a_key_may_be(
    before: dict[str, Any] | None, after: dict[str, Any] | None, answers: list[str], asked: list[str]
) -> None:
    """A map that takes fewer keys breaks a request, and one that gives any key now breaks an answer."""
    assert _both(_keyed(before), _keyed(after)) == (answers, asked)


def _tuple_of(*types: str, **rest: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"type": "array", "prefixItems": [{"type": type_} for type_ in types], **rest}


@pytest.mark.parametrize(
    ("before", "after", "answers", "asked"),
    [
        pytest.param(
            _tuple_of("number", "number"),
            _tuple_of("number", "string"),
            ["[1]: type changed from number to string"],
            ["[1]: type changed from number to string"],
            id="changed",
        ),
        pytest.param(
            _tuple_of("number", "number", maxItems=2),
            _tuple_of("number", maxItems=1),
            ["[1]: is no longer given"],
            [": maxItems became 1 (was 2)", "[1]: is no longer taken"],
            id="shorter",
        ),
        pytest.param(
            _tuple_of("number"),
            _tuple_of("number", "string"),
            [],
            ["[1]: was untyped and takes only string now"],
            id="longer-where-anything-could-follow",
        ),
        pytest.param(_tuple_of("string"), {"type": "array"}, ["[0]: is no longer typed"], [], id="untyped"),
        pytest.param(
            {"type": "array"}, _tuple_of("string"), [], ["[0]: was untyped and takes only string now"], id="typed"
        ),
        pytest.param(
            _tuple_of("string", "string"),
            {"type": "array", "items": {"type": "string"}},
            [],
            [],
            id="a-list-of-the-same",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "string"}},
            _tuple_of("string", "number"),
            ["[1]: type changed from string to number"],
            ["[1]: type changed from string to number"],
            id="a-list-that-is-a-tuple",
        ),
    ],
)
def test_a_change_of_a_position_of_a_tuple(
    before: dict[str, Any], after: dict[str, Any], answers: list[str], asked: list[str]
) -> None:
    """Each position is compared, with `items` where one side has no schema of its own for it."""
    assert _both(before, after) == (answers, asked)


_TREE = "#/components/schemas/Tree"
_ONE_MEMBER = {"type": "object", "properties": {"unit": {"type": "string"}}}


@pytest.mark.parametrize(
    ("untyped", "tree"),
    [
        pytest.param(_OPEN, {"type": "object", "patternProperties": {"^x": {"$ref": _TREE}}}, id="pattern"),
        pytest.param({"type": "array"}, {"type": "array", "prefixItems": [{"$ref": _TREE}]}, id="position"),
    ],
)
def test_an_untyped_place_that_gains_a_schema_that_holds_itself_ends(
    untyped: dict[str, Any], tree: dict[str, Any]
) -> None:
    """A schema that holds itself is compared once where the old document typed nothing."""
    before, after = _document(), _document()
    after["components"]["schemas"]["Tree"] = tree
    before["components"]["schemas"]["Filter"]["properties"]["tree"] = untyped
    after["components"]["schemas"]["Filter"]["properties"]["tree"] = {"$ref": _TREE}

    # the comparison ends; a map of the pattern takes fewer keys than the object did, and a place that is typed
    # now takes less than anything
    told = ("keys: now has the pattern ^x", "was untyped and takes only")
    assert all(any(part in finding for part in told) for finding in breaking_changes(before, after))


@pytest.mark.parametrize(
    ("before", "after", "answers", "asked"),
    [
        pytest.param({**_NUMBERS, "propertyNames": True}, _NUMBERS, [], [], id="keys-true"),
        pytest.param(
            _NUMBERS,
            {**_NUMBERS, "propertyNames": False},
            [" keys: is no longer given"],
            [" keys: is no longer taken"],
            id="keys-false",
        ),
        pytest.param(
            {**_OPEN, "additionalProperties": True, "propertyNames": {"enum": ["a"]}},
            {**_OPEN, "properties": {"a": {}}, "additionalProperties": False},
            [],
            [": is no longer an object of any key"],
            id="keys-to-fixed-members",
        ),
        pytest.param(
            {**_OPEN, "properties": {"a": {"type": "number"}}, "additionalProperties": False},
            {
                **_OPEN,
                "properties": {"a": {"type": "number"}},
                "additionalProperties": {"type": "number"},
                "propertyNames": {"enum": ["a", "b"]},
            },
            [],
            [],
            id="closed-opened-to-some-keys",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "number"}, "maxItems": 2},
            {**_tuple_of("number", "number", "string"), "maxItems": 3},
            [],
            [],
            id="a-position-that-was-not-there",
        ),
        pytest.param(
            _tuple_of("number"),
            _tuple_of("number", items=False),
            ["[1]: is no longer given"],
            ["[1]: is no longer taken"],
            id="nothing-may-follow",
        ),
        pytest.param(
            {"type": "object", "patternProperties": {"^a": {"type": "number"}}},
            _ONE_MEMBER,
            ["{^a}: is no longer given"],
            ["{^a}: is no longer taken"],
            id="pattern-map-to-fixed-members",
        ),
    ],
)
def test_the_corners_of_the_keywords(
    before: dict[str, Any], after: dict[str, Any], answers: list[str], asked: list[str]
) -> None:
    """Boolean schemas, objects closed to their members and positions beyond the end of a list."""
    assert _both(before, after) == (answers, asked)


def _of_pattern(pattern: str, type_: str = "number") -> dict[str, Any]:
    """Give a map of constrained keys as pydantic writes it: `patternProperties` alone."""
    return {"type": "object", "patternProperties": {pattern: {"type": type_}}}


@pytest.mark.parametrize(
    ("before", "after", "answers", "asked"),
    [
        pytest.param(_NUMBERS, _of_pattern("^a"), [], [" keys: now has the pattern ^a"], id="keys-held-to-a-pattern"),
        pytest.param(
            {"type": "object", "additionalProperties": True},
            _of_pattern("^a"),
            [],
            [" keys: now has the pattern ^a", "{^a}: was untyped and takes only number now"],
            id="any-value-held-to-a-pattern",
        ),
        pytest.param(
            _of_pattern("^a"),
            _of_pattern("^b"),
            ["{^a}: is no longer typed"],
            [" keys: pattern changed from ^a to ^b"],
            id="another-pattern",
        ),
        pytest.param(_of_pattern("^a"), _NUMBERS, [], [], id="keys-freed"),
        pytest.param(
            _NUMBERS,
            _of_pattern("^a", "string"),
            ["{^a}: type changed from number to string"],
            [" keys: now has the pattern ^a", "{^a}: type changed from number to string"],
            id="another-value-under-the-pattern",
        ),
        pytest.param(
            {**_NUMBERS, "propertyNames": {"type": "integer", "enum": [1, 2]}},
            _NUMBERS,
            [" keys: the enum members 1, 2 became a free integer"],
            [],
            id="integer-keys-freed",
        ),
    ],
)
def test_a_change_of_the_pattern_or_type_of_keys(
    before: dict[str, Any], after: dict[str, Any], answers: list[str], asked: list[str]
) -> None:
    """A map of constrained keys takes no other key, and integer keys are not compared as strings."""
    assert _both(before, after) == (answers, asked)


_NOW_STRING = ["{}: was untyped and takes only string now"]


@pytest.mark.parametrize(
    "anything", [{}, {"description": "Any value"}, {"x-unit": "C"}], ids=["empty", "described", "x"]
)
@pytest.mark.parametrize(
    ("place", "asked"),
    [
        pytest.param(lambda s: s, [": was untyped and takes only string now"], id="itself"),
        pytest.param(
            lambda s: {"type": "object", "properties": {"v": s}},
            [".v: was untyped and takes only string now"],
            id="member",
        ),
        pytest.param(
            lambda s: {"type": "array", "items": s}, ["[]: was untyped and takes only string now"], id="items"
        ),
        pytest.param(lambda s: {"type": "object", "additionalProperties": s}, _NOW_STRING, id="values-of-a-map"),
    ],
)
def test_an_untyped_request_value_that_gains_a_type_is_a_finding(
    anything: dict[str, Any],
    place: Callable[[dict[str, Any]], dict[str, Any]],
    asked: list[str],
) -> None:
    """A caller that sent a number is refused now; an answer that is typed now gives no more than it did."""
    assert _both(place(anything), place({"type": "string"})) == ([], asked)


def test_a_map_of_true_that_is_typed_now_is_a_finding_of_a_request() -> None:
    """`additionalProperties: true` takes any value, as `{}` does."""
    any_value = {"type": "object", "additionalProperties": True}
    assert _both(any_value, {"type": "object", "additionalProperties": {"type": "string"}}) == ([], _NOW_STRING)


def test_an_untyped_parameter_that_gains_a_type_is_a_finding() -> None:
    """A parameter is compared as a member of a request body is."""
    before, after = _document(), _document()
    for document, schema in ((before, {}), (after, {"type": "integer"})):
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update(schema)

    assert breaking_changes(before, after) == [
        "GET /api/v1/things: parameter kind (query): type changed from string to integer"
    ]


def test_an_untyped_request_value_that_is_one_of_several_types_now_is_a_finding() -> None:
    """A union holds a value to something where each of its alternatives does."""
    union = {"anyOf": [{"type": "string"}, {"type": "null"}]}
    assert _both({}, union) == ([], [": was untyped and takes only null or string now"])


@pytest.mark.parametrize(
    "after",
    [
        pytest.param({"description": "Any value"}, id="described"),
        pytest.param({"anyOf": [{"type": "string"}, {}]}, id="beside-an-alternative-that-takes-anything"),
        pytest.param({"type": ["string", "number", "boolean", "object", "array", "null"]}, id="all-types"),
    ],
)
def test_an_untyped_request_value_that_still_takes_anything_passes(after: dict[str, Any]) -> None:
    """Nothing is refused that was taken."""
    assert _both({}, after) == ([], [])


def _object_of(name: str, type_: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"title": name, "type": "object", "properties": {"v": {"type": type_}}, **more}


_A, _B = _object_of("A", "number"), _object_of("B", "string")


@pytest.mark.parametrize("before", [[_A, _B], [_B, _A]], ids=["last", "first"])
def test_a_dropped_alternative_is_not_told_as_the_change_of_another(before: list[dict[str, Any]]) -> None:
    """`A` is still there, paired by its name: only `B` was dropped, which a request misses and an answer does not."""
    assert _both({"anyOf": before}, {"anyOf": [_A]}) == ([], [": object is no longer one of the alternatives"])


def test_a_dropped_alternative_is_named_by_its_component() -> None:
    """The same where the alternatives refer to components."""
    documents = []
    for names in (("A", "B"), ("A",)):
        document = _document()
        document["components"]["schemas"].update(A=_A, B=_B)
        union = {"anyOf": [{"$ref": f"#/components/schemas/{name}"} for name in names]}
        document["components"]["schemas"]["Filter"]["properties"]["either"] = union
        documents.append(document)

    assert [f.rpartition(".either")[2] for f in breaking_changes(*documents)] == [
        ": B is no longer one of the alternatives"
    ]


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        pytest.param(
            [_object_of("A", "string"), _B],
            ["<A>.v: type changed from number to string"],
            id="the-namesake-changed",
        ),
        pytest.param(
            [_A, _object_of("C", "number")],
            [".v: type changed from string to number"],
            id="renamed-and-changed",
        ),
    ],
)
def test_a_changed_alternative_beside_one_paired_by_name_is_still_told(
    after: list[dict[str, Any]], expected: list[str]
) -> None:
    """Only an alternative that has no name of its own left to be paired with counts as dropped."""
    assert _both({"anyOf": [_A, _B]}, {"anyOf": after}) == (expected, expected)


@pytest.mark.parametrize("items", [pytest.param({}, id="none"), pytest.param({"items": True}, id="true")])
def test_the_items_of_a_request_list_that_gain_a_type_are_a_finding(items: dict[str, Any]) -> None:
    """A list that said nothing of its items took any."""
    strings = {"type": "array", "items": {"type": "string"}}
    assert _both({"type": "array", **items}, strings) == ([], ["[]: was untyped and takes only string now"])


@pytest.mark.parametrize(
    ("before", "after", "asked"),
    [
        pytest.param({}, {"allOf": [{"type": "string"}]}, [": was untyped and takes only string now"], id="all-of"),
        pytest.param(
            {},
            {"type": "object", "anyOf": [{"required": []}, {"required": []}]},
            [": was untyped and takes only object now"],
            id="a-type-beside-a-union",
        ),
        pytest.param(
            {"minimum": 0},
            {"type": "integer", "minimum": 0},
            [": was untyped and takes only integer now"],
            id="a-bound-without-a-type",
        ),
    ],
)
def test_a_request_value_without_a_type_that_gains_one_is_a_finding(
    before: dict[str, Any], after: dict[str, Any], asked: list[str]
) -> None:
    """A schema without a type takes values of any, whatever else it says, and one may give its type in parts."""
    assert _both(before, after)[1] == asked


@pytest.mark.parametrize("names", [{}, {"description": "A key"}, {"minLength": 1}], ids=["empty", "described", "bound"])
def test_keys_that_are_said_to_be_strings_are_what_they_were(names: dict[str, Any]) -> None:
    """A key is a string, whether or not the schema of the keys says so."""
    of_strings = {**names, "type": "string"}
    assert _both({**_NUMBERS, "propertyNames": names}, {**_NUMBERS, "propertyNames": of_strings}) == ([], [])


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(
            {**_of_pattern("^a"), "propertyNames": {"minLength": 1}},
            {
                **_of_pattern("^a"),
                "patternProperties": {"^a": {"type": "number"}, "^b": {"type": "string", "enum": ["x"]}},
                "propertyNames": {"minLength": 1},
            },
            id="keys-named-beside-the-patterns",
        ),
        pytest.param(
            _of_pattern("^x"),
            {
                "type": "object",
                "patternProperties": {"^x": {"type": "number"}, "_f$": {"type": "string", "enum": ["x"]}},
                "additionalProperties": True,
            },
            id="any-key-beside-the-patterns-now",
        ),
    ],
)
def test_a_new_pattern_over_keys_that_were_taken_is_compared(before: dict[str, Any], after: dict[str, Any]) -> None:
    """A key that the old map took and the new pattern matches is held to more now."""
    asked = _both(before, after)[1]
    assert any("now takes only the enum members" in finding for finding in asked), asked


@pytest.mark.parametrize("anything", [{}, {"title": "Anything"}], ids=["empty", "titled"])
def test_an_answer_alternative_that_takes_anything_is_new_beside_a_scalar(anything: dict[str, Any]) -> None:
    """The answer may be anything now, though the string of the union says nothing against it."""
    before = {"anyOf": [_A, {"type": "string"}]}
    after = {"anyOf": [_A, anything, {"type": "string"}]}
    assert any("was added to the alternatives" in finding for finding in _both(before, after)[0])
    assert _both(after, after) == ([], [])


_EITHER_REQUIRED = [{"required": ["a"]}, {"required": ["b"]}]
_ANY_TYPE = [{"type": type_} for type_ in ("string", "number", "boolean", "null", "array", "object")]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param({}, {"anyOf": _ANY_TYPE}, id="a-union-of-all-types"),
        pytest.param(
            {"type": "object", "additionalProperties": True},
            {"type": "object", "additionalProperties": {"anyOf": _ANY_TYPE}},
            id="values-of-all-types",
        ),
        pytest.param({"type": "object", "anyOf": _EITHER_REQUIRED}, {"type": "object"}, id="a-type-beside-a-union"),
        pytest.param(
            {"anyOf": [{"type": "object", "anyOf": _EITHER_REQUIRED}, {"type": "null"}]},
            {"anyOf": [{"type": "object"}, {"type": "null"}]},
            id="the-same-nullable",
        ),
        pytest.param(
            {"allOf": [{"type": "object"}], "anyOf": _EITHER_REQUIRED},
            {"type": "object", "anyOf": _EITHER_REQUIRED},
            id="an-all-of-beside-a-union",
        ),
        pytest.param(
            _of_pattern("^x"),
            {
                **_of_pattern("^x"),
                "patternProperties": {"^x": {"type": "number"}, "^y": {"type": "string"}},
                "additionalProperties": True,
            },
            id="a-pattern-map-that-is-opened",
        ),
    ],
)
def test_a_request_that_takes_no_less_is_no_finding(before: dict[str, Any], after: dict[str, Any]) -> None:
    """A part of a value without a type of its own is not a value that took anything."""
    assert _both(before, after)[1] == []


def test_a_pattern_that_is_split_is_compared() -> None:
    """A key of the old pattern that a new one holds to more is found, though the keys are the same."""
    before = _of_pattern("a|b", "string")
    after = {"type": "object", "patternProperties": {"a": {"type": "string"}, "b": {"type": "string", "enum": ["x"]}}}
    assert _both(before, after)[1] == ['{b}: now takes only the enum members "x"']


def test_integer_keys_told_by_their_enum_alone_are_no_change_of_type() -> None:
    """The side that names no type has the one the other side gives its keys."""
    assert _both({**_NUMBERS, "propertyNames": {}}, {**_NUMBERS, "propertyNames": {"enum": [1, 2]}})[0] == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param({}, {"type": "string"}, id="str"),
        pytest.param(
            {"default": "a"}, {"anyOf": [{"type": "string"}, {"type": "null"}], "default": "a"}, id="nullable"
        ),
        pytest.param({"type": "array", "items": {}}, {"type": "array", "items": {"type": "string"}}, id="list"),
        pytest.param(
            {"anyOf": [{"type": "array", "items": {}}, {"type": "null"}]},
            {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]},
            id="nullable-list",
        ),
    ],
)
def test_an_untyped_parameter_that_is_a_string_now_takes_what_it_took(
    before: dict[str, Any], after: dict[str, Any]
) -> None:
    """A value of a query is text, whatever the document says of it."""
    documents = [_document(), _document()]
    for document, schema in zip(documents, (before, after), strict=True):
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update(schema)

    assert breaking_changes(*documents) == []


@pytest.mark.parametrize(
    ("names", "asked"),
    [
        pytest.param(
            {"anyOf": [{"type": "integer"}, {"type": "string", "pattern": "^a"}]},
            [" keys: now has the pattern ^a"],
            id="a-string-or-an-integer",
        ),
        pytest.param(
            {"anyOf": [{"type": "string", "enum": ["a"]}, {"type": "null"}]},
            [' keys: now takes only the enum members "a"'],
            id="a-string-or-null",
        ),
    ],
)
def test_keys_of_several_types_that_take_fewer_strings_are_a_finding(names: dict[str, Any], asked: list[str]) -> None:
    """A key is a string, so a map that takes fewer of them breaks a request."""
    assert any(finding.endswith(asked[0]) for finding in _both(_NUMBERS, {**_NUMBERS, "propertyNames": names})[1])


def test_an_answer_of_every_type_that_is_said_to_be_anything_gives_no_more() -> None:
    """`str | int | ... | list | dict | None` that is `Any | None` can hold what it held."""
    before = {"anyOf": [*_ANY_TYPE[:4], {"type": "array", "items": {}}, {"type": "object"}]}
    assert _both(before, {"anyOf": [{}, {"type": "null"}]})[0] == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(
            {"type": "string", "default": "a"},
            {"anyOf": [{"type": "string"}, {"type": "integer"}], "default": "a"},
            id="gains-an-alternative",
        ),
        pytest.param(
            {"anyOf": [{"type": "boolean"}, {"type": "null"}], "default": False},
            {"default": False},
            id="takes-anything",
        ),
    ],
)
def test_a_default_beside_a_looser_union_is_no_change(before: dict[str, Any], after: dict[str, Any]) -> None:
    """The default is the node's, which is compared once, and not one of an alternative's."""
    assert _both(before, after)[1] == []


def test_keys_that_were_anything_are_no_narrower_for_the_types_they_are_said_to_have() -> None:
    """A map whose keys become `str | int` takes and gives no key it did not before."""
    after = {**_NUMBERS, "propertyNames": {"anyOf": [{"type": "string", "pattern": "^a"}, {"type": "integer"}]}}

    assert _both(_NUMBERS, after)[0] == []
    assert _both(after, _NUMBERS)[1] == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param({"minLength": 1}, {"type": "string", "minLength": 1}, id="bound"),
        pytest.param(
            {"type": "array", "prefixItems": [{}, {}], "minItems": 2, "maxItems": 2},
            {"type": "array", "prefixItems": [{"type": "string"}] * 2, "minItems": 2, "maxItems": 2},
            id="tuple",
        ),
        pytest.param({"type": "array", "items": True}, {"type": "array", "items": True}, id="true-items"),
        pytest.param(
            {"type": "array", "prefixItems": [{"type": "number"}], "items": False},
            {"type": "array", "prefixItems": [{"type": "number"}], "items": False},
            id="false-items",
        ),
        pytest.param({"enum": ["a", 1]}, {"enum": ["a", 1]}, id="mixed-enum"),
    ],
)
def test_a_parameter_is_read_as_text_only_where_it_has_no_type(before: dict[str, Any], after: dict[str, Any]) -> None:
    """What is added to a parameter's schema to read it is no finding by itself."""
    documents = [_document(), _document()]
    for document, schema in zip(documents, (before, after), strict=True):
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update(schema)

    assert breaking_changes(*documents) == []


def test_an_untyped_nullable_parameter_that_gains_a_type_is_a_finding() -> None:
    """`Any | None` that is `int | None` now takes no text any more."""
    documents = [_document(), _document()]
    for document, value in zip(documents, ({}, {"type": "integer"}), strict=True):
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update({"anyOf": [value, {"type": "null"}]})

    assert breaking_changes(*documents) == [
        "GET /api/v1/things: parameter kind (query): string is no longer one of the alternatives"
    ]


@pytest.mark.parametrize("key_format", ["date", "date-time"])
def test_a_format_that_the_keys_of_a_map_gain_or_lose_is_a_finding(key_format: str) -> None:
    """`dict[str, V]` and `dict[date, V]` differ for a generated client."""
    dated = {**_NUMBERS, "propertyNames": {"format": key_format}}

    assert _both(_NUMBERS, dated)[0] == [f" keys: format changed from none to {key_format}"]
    assert _both(dated, _NUMBERS)[1] == [f" keys: format changed from {key_format} to none"]


def test_a_parameter_of_a_type_that_holds_itself_is_compared() -> None:
    """`N = int | list[N]` as a query parameter, which FastAPI writes as a component."""
    document = _document()
    document["components"]["schemas"]["N"] = {
        "anyOf": [{"type": "integer"}, {"type": "array", "items": {"$ref": "#/components/schemas/N"}}]
    }
    _parameter(document, "kind").clear()
    _parameter(document, "kind").update({"$ref": "#/components/schemas/N"})

    assert breaking_changes(document, document) == []


def test_a_tuple_parameter_that_takes_a_list_now_is_no_change() -> None:
    """`tuple[int, int]` that is `list[int]` takes what was taken."""
    pair = {"type": "array", "prefixItems": [{"type": "integer"}] * 2, "minItems": 2, "maxItems": 2}
    documents = [_document(), _document()]
    for document, schema in zip(documents, (pair, {"type": "array", "items": {"type": "integer"}}), strict=True):
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update(schema)

    assert breaking_changes(*documents) == []


@pytest.mark.parametrize("media", ["application/x-www-form-urlencoded", "multipart/form-data"])
def test_an_untyped_form_field_that_is_a_string_now_takes_what_it_took(media: str) -> None:
    """A field of a form is text, as a value of a query is."""
    documents = [_document(), _document()]
    for document, field in zip(documents, ({}, {"type": "string"}), strict=True):
        body = {"type": "object", "properties": {"x": field}}
        document["paths"]["/api/v1/things"]["get"]["requestBody"] = {"content": {media: {"schema": body}}}

    assert breaking_changes(*documents) == []


def test_two_named_lists_of_a_parameter_keep_their_names() -> None:
    """`L | K` with `L = list[int]` and `K = list[str]`: a finding says which list it is of."""
    documents = [_document(), _document()]
    for document, numbers in zip(documents, ("integer", "boolean"), strict=True):
        document["components"]["schemas"] |= {
            "L": {"type": "array", "items": {"type": numbers}},
            "K": {"type": "array", "items": {"type": "string"}},
        }
        _parameter(document, "kind").clear()
        _parameter(document, "kind").update(
            {"anyOf": [{"$ref": "#/components/schemas/L"}, {"$ref": "#/components/schemas/K"}]}
        )

    assert breaking_changes(*documents) == [
        "GET /api/v1/things: parameter kind (query)<L>[]: type changed from integer to boolean"
    ]


@pytest.mark.parametrize(
    "form",
    [
        pytest.param(lambda x: {"anyOf": [{"type": "object", "properties": {"x": x}}]}, id="union"),
        pytest.param(lambda x: {"type": "object", "additionalProperties": x or True}, id="extra"),
    ],
)
def test_the_other_fields_of_a_form_are_text_too(form: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Fields of a union of forms, and those beside the named ones."""
    documents = [_document(), _document()]
    for document, field in zip(documents, ({}, {"type": "string"}), strict=True):
        content = {"application/x-www-form-urlencoded": {"schema": form(field)}}
        document["paths"]["/api/v1/things"]["get"]["requestBody"] = {"content": content}

    assert breaking_changes(*documents) == []


def test_the_formats_of_keys_that_were_of_several_types_are_read() -> None:
    """`dict[date | datetime, V]` under a named alias, against `dict[str, V]`."""
    dated = {
        **_NUMBERS,
        "propertyNames": {
            "anyOf": [{"type": "string", "format": "date"}, {"type": "string", "format": "date-time"}],
        },
    }

    assert _both(dated, _NUMBERS)[1] == [" keys: format changed from date or date-time to none"]
