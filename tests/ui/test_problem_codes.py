# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The `code` of a problem names the finer kind of a refusal: on REST, in a tool's error and in Python (GH-4897).

An unknown parameter, a reversed window and a point out of range are all a `request-refused`, as the library raises a
class for each. `compatibility.md` freezes the kind an error is, so the kind a class names has to be said before a split
of it would change a `type`. Held here: every class of the hierarchy names its own kind, the page lists every code with
the type it is answered as, and each exception reaches a REST client and a tool as its code.

Offline: a reader is replaced by one raising the exception, and the request goes through the routes and handlers.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient

import wetterdienst.model.group_statistics
import wetterdienst.model.option_grammar
import wetterdienst.model.row_selection
import wetterdienst.provider.dwd.radar.frames
from wetterdienst import exceptions
from wetterdienst.ui import restapi
from wetterdienst.ui.core import failure_code, failure_status
from wetterdienst.ui.problems import FALLBACK_CODES, PROBLEMS, REST_CODES, ProblemKind

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

DOCS = Path(__file__).resolve().parents[2] / "docs" / "usage" / "restapi" / "errors.md"
_CODE = re.compile(r"[a-z]+(-[a-z]+)*")

#: the classes whose problem is a kind of its own (`limit-exceeded`, `image-too-large`) or a 500: they have a `code`
#: in Python and none in a problem
_NO_CODE_IN_A_PROBLEM = {
    exceptions.WetterdienstError,
    exceptions.ExportRefusedError,
    exceptions.ProviderContractError,
    exceptions.ImageTooLargeError,
    exceptions.ImageTooManyPointsError,
    wetterdienst.model.row_selection.RowsOverLimitError,
    wetterdienst.model.group_statistics.GroupsOverLimitError,
}


def _every_exception() -> Iterator[type[exceptions.WetterdienstError]]:
    seen: set[type] = set()
    stack: list[type[exceptions.WetterdienstError]] = [exceptions.WetterdienstError]
    while stack:
        cls = stack.pop()
        if cls in seen:
            continue
        seen.add(cls)
        stack.extend(cls.__subclasses__())
        yield cls


def _named_here(cls: type) -> bool:
    """Tell whether a class names its kind to a caller: one of `wetterdienst.exceptions`, or a refusal or a miss.

    A reader's own failure below `UpstreamError` (a layout of one provider) is no kind a client tells apart: it
    answers as the class it is a kind of.
    """
    return cls.__module__ == "wetterdienst.exceptions" or issubclass(
        cls, (exceptions.RequestError, exceptions.NotFoundError)
    )


def _built(cls: type[exceptions.WetterdienstError]) -> exceptions.WetterdienstError:
    """Make an instance of a class, with the arguments its constructor wants."""
    builders: dict[type, Callable[[], exceptions.WetterdienstError]] = {
        exceptions.StationLacksParametersError: lambda: exceptions.StationLacksParametersError("01048", ["daily/kl"]),
        exceptions.UnknownRegionError: lambda: exceptions.UnknownRegionError("no such region"),
        exceptions.NoRegionsError: lambda: exceptions.NoRegionsError("no regions"),
        exceptions.StationListingIncompleteError: lambda: exceptions.StationListingIncompleteError("01048", {"d": "x"}),
        exceptions.RegionListingIncompleteError: lambda: exceptions.RegionListingIncompleteError(["x"], {"d": "x"}),
        exceptions.DownloadError: lambda: exceptions.DownloadError("https://opendata.example.org/f", "reason"),
        exceptions.ProviderRateLimitError: lambda: exceptions.ProviderRateLimitError(
            "https://opendata.example.org/f", "the quota is used up"
        ),
        exceptions.UnknownFormatError: lambda: exceptions.UnknownFormatError("x", ["json"]),
        wetterdienst.model.option_grammar.RowSelectionError: lambda: (
            wetterdienst.model.option_grammar.RowSelectionError("filter", "no such name")
        ),
    }
    return builders[cls]() if cls in builders else cls("it cannot be served")


# --- the hierarchy ---------------------------------------------------------------------------------------------


def test_every_class_of_the_hierarchy_names_its_own_kind() -> None:
    """A class that is added without a `code` of its own would answer as its parent: a split of a kind, silently."""
    named = [cls for cls in _every_exception() if _named_here(cls)]
    assert len(named) > 40
    missing = [cls.__name__ for cls in named if "code" not in vars(cls)]
    assert not missing, f"no `code` of its own (GH-4897): {missing}"

    codes = [cls.code for cls in named]
    assert all(_CODE.fullmatch(code) for code in codes), codes
    assert len(codes) == len(set(codes)), "a code is never reused for another kind"
    assert not set(codes) & {*REST_CODES}, "the API's own codes are no exception's"


def test_a_class_that_a_provider_defines_for_itself_has_the_code_of_the_kind_it_is() -> None:
    """The reader's own classes below `UpstreamError` are no kind a client tells apart: they inherit one."""
    for cls in _every_exception():
        if not _named_here(cls):
            assert _CODE.fullmatch(cls.code), cls


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (exceptions.InvalidParameterError, "invalid-parameter"),
        (exceptions.ReversedTimeIntervalError, "reversed-time-interval"),
        (exceptions.LocationOutOfRangeError, "location-out-of-range"),
    ],
)
def test_the_three_kinds_of_the_decision_have_the_names_it_gave(
    error: type[exceptions.RequestError], code: str
) -> None:
    """The issue names these three: they are what a client of 1.0 writes down."""
    assert error.code == code


# --- the page --------------------------------------------------------------------------------------------------


def _rows_of_the_table() -> dict[str, list[str]]:
    """Read the table of codes of the REST page: the code, and the types it is answered as."""
    text = DOCS.read_text(encoding="utf-8")
    section = text.split("## The `code` of a problem", 1)[1].split("\n## ", 1)[0]
    rows: dict[str, list[str]] = {}
    for line in section.splitlines():
        found = re.match(r"\| `([a-z-]+)` \| ((?:`[a-z-]+`(?: or )?)+) \|", line)
        if found:
            assert found.group(1) not in rows, f"{found.group(1)} is listed twice"
            rows[found.group(1)] = re.findall(r"`([a-z-]+)`", found.group(2))
    return rows


def test_the_page_lists_every_code_a_problem_can_carry() -> None:
    """The codes of the table are those of the classes that have one in a problem, the API's own and the fallbacks."""
    listed = _rows_of_the_table()
    carried = {cls.code for cls in _every_exception() if _named_here(cls) and cls not in _NO_CODE_IN_A_PROBLEM}
    carried |= {*REST_CODES, *FALLBACK_CODES.values()}
    assert set(listed) == carried


def test_the_page_says_for_each_code_a_type_with_the_status_of_its_class() -> None:
    """A code listed as a `request-refused` is raised by a `RequestError` of the 400, and so on down the table."""
    listed = _rows_of_the_table()
    for cls in _every_exception():
        if "code" not in vars(cls) or cls.code not in listed:
            continue
        kinds = [ProblemKind(kind) for kind in listed[cls.code]]
        # a `filter` that names no parameter is a 400 of the hierarchy and the 422 of its option on REST
        status = 422 if cls is wetterdienst.model.option_grammar.RowSelectionError else failure_status(_built(cls))
        assert status in {PROBLEMS[kind].status for kind in kinds}, (cls.__name__, status, kinds)
    for code in (*REST_CODES, *FALLBACK_CODES.values()):
        assert all(ProblemKind(kind) in PROBLEMS for kind in listed[code]), code


# --- the answers -----------------------------------------------------------------------------------------------

_VALUES = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/kl/temperature_air_mean_2m",
    "stations": "01048",
}


@pytest.fixture
def client() -> TestClient:
    """Make a client that answers an unhandled exception as the server does, with its 500."""
    return TestClient(restapi.app, raise_server_exceptions=False)


def _raising(error: BaseException) -> Callable[..., None]:
    def raises(**_kwargs: object) -> None:
        raise error

    return raises


_ANSWERED_WITH_A_CODE = [
    cls
    for cls in sorted(_every_exception(), key=lambda cls: cls.__name__)
    if _named_here(cls) and cls not in _NO_CODE_IN_A_PROBLEM and cls is not exceptions.NoStationPositionsError
]


@pytest.mark.parametrize("cls", _ANSWERED_WITH_A_CODE, ids=lambda cls: cls.__name__)
def test_every_exception_reaches_a_rest_client_as_its_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, cls: type[exceptions.WetterdienstError]
) -> None:
    """The problem a route answers has the `code` of the class that was raised, whatever its type."""
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(_built(cls)))

    response = client.get("/api/v1/values", params=_VALUES)

    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == cls.code
    assert body["type"].removeprefix("urn:wetterdienst:problem:") in {p.value for p in PROBLEMS}


@pytest.mark.parametrize(
    ("error", "code"),
    [(OverflowError("date value out of range"), "date-out-of-range"), (NotImplementedError("no"), "not-implemented")],
)
def test_the_python_errors_that_are_refusals_have_a_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, error: Exception, code: str
) -> None:
    """An `OverflowError` and a `NotImplementedError` are answered as refusals, and named as such."""
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))

    assert client.get("/api/v1/values", params=_VALUES).json()["code"] == code
    assert failure_code(error) == code


def test_a_defect_has_no_code(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The 500 is a fixed sentence: it names no kind, whatever class of the hierarchy it was."""
    for error in (RuntimeError("/srv/secret/path"), exceptions.WetterdienstError("unplaced")):
        monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(error))
        response = client.get("/api/v1/values", params=_VALUES)
        assert response.status_code == 500
        assert "code" not in response.json()
        assert failure_code(error) is None


def test_the_problems_the_api_makes_itself_have_a_code(client: TestClient) -> None:
    """The refusals no exception of the library stands behind: a coverage without a network, an option, ndjson."""
    assert client.get("/api/v1/coverage").json()["code"] == "network-required"
    assert client.get("/api/v1/nope").json()["code"] == "not-found"
    answer = client.get("/api/v1/values", params={**_VALUES, "format": "ndjson", "with_stations": "true"})
    assert (answer.status_code, answer.json()["code"]) == (400, "ndjson-refused")
    refused = client.get("/api/v1/values", params={**_VALUES, "unit_targets": json.dumps({"temperature": "furlong"})})
    assert refused.status_code == 400
    assert refused.json()["code"] == "invalid-option"


def test_a_kind_that_names_itself_has_no_code(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """`charts-disabled`, `limit-exceeded` and the 422 of a validation have a `type` and need no code."""
    monkeypatch.setenv("WD_RESTAPI_PLOTTING", "false")
    assert "code" not in client.get("/api/v1/glossary", params={"limit": 0}).json()
    disabled = client.get("/api/v1/values", params={**_VALUES, "format": "png"})
    assert disabled.json()["type"].endswith("charts-disabled")
    assert "code" not in disabled.json()


def test_a_refusal_that_names_no_finer_kind_has_the_code_of_its_type(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `RequestError` that is no subclass is `invalid-request`: no `request-refused` is left without a code."""
    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", _raising(exceptions.RequestError("plain")))

    assert client.get("/api/v1/values", params=_VALUES).json()["code"] == "invalid-request"


# --- the tools -------------------------------------------------------------------------------------------------


def test_a_tool_error_ends_with_the_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tool's error is the text of the problem alone, so the code is its last words."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    monkeypatch.setattr(
        "wetterdienst.ui.restapi.get_glossary",
        _raising(exceptions.ReversedTimeIntervalError("the interval ends before it starts")),
    )

    async def call(tool: str, arguments: dict[str, Any]) -> str:
        async with Client(build_mcp_server(restapi.app)) as mcp:
            with pytest.raises(ToolError) as error:
                await mcp.call_tool(tool, arguments)
        return str(error.value)

    message = asyncio.run(call("glossary", {}))
    assert message.endswith("(code: reversed-time-interval)")
    assert asyncio.run(call("coverage", {})).endswith("(code: network-required)")
