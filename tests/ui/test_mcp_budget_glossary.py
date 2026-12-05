# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The size budget of the `glossary` tool: its answer is cut to 40,000 characters after whole entries (GH-4622).

`fit_glossary` is held to the budget at the character: an answer of exactly the budget is whole, one character more is
cut, in the compact text (measured on `{"result": text}`, the note a header warning) and in the JSON (measured on
`{"result": [...]}`, the note the start of the first `description`, the bare list having no other place for it). A whole
answer keeps no room for the note of a cut of it. The tool is cut and the route, the command and Python are not.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import glossary, parse
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io import compact
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET, _glossary_note, fit_glossary
from wetterdienst.ui.cli import cli
from wetterdienst.ui.core import get_glossary
from wetterdienst.ui.mcp import structured_size
from wetterdienst.ui.restapi import app

if TYPE_CHECKING:
    from collections.abc import Sequence

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


def _entries(count: int, pad: int = 0) -> list[dict[str, Any]]:
    """Make `count` entries of plain text (a character is one of either format), `pad` more of it spread on them."""
    entries = [
        {
            "name": f"parameter_{i:04d}",
            "unit_type": "temperature",
            "unit": "degree_celsius",
            "unit_symbol": "°C",
            "description": (f"a plain description {i:04d} of the parameter " * 3).strip(),
            "aggregation": "mean" if i % 2 else None,
        }
        for i in range(count)
    ]
    for i, entry in enumerate(entries):
        entry["description"] += "x" * (pad // count + (pad % count if i == count - 1 else 0))
    return entries


def _size(entries: Sequence[Any], fmt: str, warnings: Sequence[Any] = ()) -> int:
    if fmt == "compact":
        return structured_size(COMPACT_MEDIA_TYPE, compact.glossary_text(entries, warnings), {})
    return len(json.dumps(list(entries), separators=(",", ":"), ensure_ascii=False)) + len('{"result":}')


def _exactly(count: int, size: int, fmt: str) -> list[dict[str, Any]]:
    """Make `count` entries whose answer in `fmt` is exactly `size` characters, by the length of their texts."""
    base = _size(_entries(count), fmt)
    entries = _entries(count, size - base)
    assert _size(entries, fmt) == size
    return entries


# --- the budget at the character ---------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["json", "compact"])
@pytest.mark.parametrize("size", [ANSWER_BUDGET - 1, ANSWER_BUDGET])
def test_an_answer_of_the_budget_or_less_is_whole_with_no_room_kept_for_a_note(fmt: str, size: int) -> None:
    """Exactly 40,000 characters is whole: the note of a cut of it would not fit beside it, and it is not asked for."""
    entries = _exactly(120, size, fmt)

    kept, warnings = fit_glossary(entries, fmt, [])

    assert kept == entries
    assert warnings == []


@pytest.mark.parametrize("fmt", ["json", "compact"])
def test_an_answer_one_character_over_is_cut_after_whole_entries_with_its_note(fmt: str) -> None:
    """40,001 characters: the first entries that fit with the note, the most there are, in the order of the table."""
    entries = _exactly(120, ANSWER_BUDGET + 1, fmt)

    kept, warnings = fit_glossary(entries, fmt, [])

    shown = len(kept)
    assert 0 < shown < len(entries)
    note = _glossary_note(shown=shown, total=len(entries))
    if fmt == "compact":
        assert kept == entries[:shown]
        assert [(w["code"], w["message"]) for w in warnings] == [("answer-truncated", note)]
        assert _size(kept, fmt, warnings) <= ANSWER_BUDGET
        # the next entry would not fit with its note
        again = [{"code": "answer-truncated", "message": _glossary_note(shown=shown + 1, total=len(entries))}]
        assert _size(entries[: shown + 1], fmt, again) > ANSWER_BUDGET
    else:
        assert [e["name"] for e in kept] == [e["name"] for e in entries[:shown]]
        assert kept[0]["description"] == f"{note}\n\n{entries[0]['description']}"
        assert kept[1:] == entries[1:shown]
        assert warnings == []
        assert _size(kept, fmt) <= ANSWER_BUDGET
        noted = [{**entries[0], "description": f"{_glossary_note(shown=shown + 1, total=len(entries))}\n\n"}]
        noted[0]["description"] += entries[0]["description"]
        assert _size([*noted, *entries[1 : shown + 1]], fmt) > ANSWER_BUDGET


def test_the_note_says_how_many_are_left_out_and_how_to_narrow_the_request() -> None:
    """The route takes `parameter`, `unit_type` and `limit`: the first two narrow, the last keeps a head."""
    note = _glossary_note(shown=256, total=656)

    assert note == (
        "The answer was cut to stay within 40,000 characters: the first 256 of 656 entries are returned, in the order "
        "of the glossary (400 left out); narrow the request with `parameter` (a text the name holds, e.g. radiation) "
        "or `unit_type` (one quantity), as `limit` only keeps the first entries."
    )
    assert "the first of 656 entries is returned" in _glossary_note(shown=1, total=656)
    assert {"parameter", "unit_type", "limit"} <= {
        p["name"] for p in app.openapi()["paths"]["/api/v1/glossary"]["get"]["parameters"]
    }


@pytest.mark.parametrize("fmt", ["json", "compact"])
def test_an_entry_that_alone_is_over_the_budget_is_kept_and_the_note_says_it_is_still_over(fmt: str) -> None:
    """Not even the first entry fits: it is kept (nothing is refused) and the note is honest about it."""
    entries = _entries(3)
    entries[0]["description"] = "y" * (ANSWER_BUDGET + 5)

    kept, warnings = fit_glossary(entries, fmt, [])

    assert [e["name"] for e in kept] == ["parameter_0000"]
    note = (
        kept[0]["description"].split("\n\n")[0]
        if fmt == "json"
        else next(w["message"] for w in warnings if w["code"] == "answer-truncated")
    )
    assert note.startswith("The answer was cut as far as it goes and is still over 40,000 characters: ")


def test_the_warnings_of_the_request_stay_in_the_text_beside_the_note() -> None:
    """A renamed name's warning and the note are both header lines, and both are in the size."""
    warning = {"code": "deprecated-parameter", "message": "'old' was renamed to 'new'"}
    entries = _exactly(120, ANSWER_BUDGET + 1, "compact")

    kept, warnings = fit_glossary(entries, "compact", [warning])

    assert [w["code"] for w in warnings] == ["deprecated-parameter", "answer-truncated"]
    assert _size(kept, "compact", warnings) <= ANSWER_BUDGET
    assert [code for code, _ in parse(compact.glossary_text(kept, warnings)).warnings()] == [
        "deprecated-parameter",
        "answer-truncated",
    ]


# --- the real table ------------------------------------------------------------------------------------------------


def _call(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("glossary", arguments, raise_on_error=False)

    return asyncio.run(call())


def _client_size(result: Any) -> int:  # noqa: ANN401
    return len(json.dumps(result.structured_content, separators=(",", ":"), ensure_ascii=False))


def test_the_tool_cuts_the_whole_table_in_the_compact_text_with_a_header_warning() -> None:
    """656 entries are 97,392 characters of text: the first that fit, the note one warning line of the header."""
    whole = list(get_glossary())

    result = _call({})

    assert not result.is_error, result.content
    assert _client_size(result) <= ANSWER_BUDGET
    text = result.structured_content["result"]
    assert result.structured_content == {"result": text}
    assert result.content[0].text == text
    parsed = parse(text)
    [(code, note)] = parsed.warnings()
    assert code == "answer-truncated"
    read = glossary(parsed)
    shown = len(read["entries"])
    assert 0 < shown < len(whole)
    assert read["entries"] == whole[:shown]
    assert note == _glossary_note(shown=shown, total=len(whole))


def test_the_tool_cuts_the_whole_table_in_the_json_with_the_note_in_the_first_description() -> None:
    """The bare list has no `metadata` block: the note is the start of the first `description`, the rest as it was."""
    whole = list(get_glossary())

    result = _call({"format": "json"})

    assert not result.is_error, result.content
    assert _client_size(result) <= ANSWER_BUDGET
    entries = result.structured_content["result"]
    shown = len(entries)
    assert 0 < shown < len(whole)
    note = _glossary_note(shown=shown, total=len(whole))
    assert entries[0]["description"] == f"{note}\n\n{whole[0]['description']}"
    assert entries[0] | {"description": None} == whole[0] | {"description": None}
    assert entries[1:] == whole[1:shown]
    assert json.loads(result.content[0].text) == {"result": entries}


def test_the_text_keeps_more_entries_than_the_json_of_the_same_call() -> None:
    """The text is smaller, so the same budget holds more of the table, in whole entries."""
    compact_kept = len(glossary(parse(_call({}).structured_content["result"]))["entries"])
    json_kept = len(_call({"format": "json"}).structured_content["result"])

    assert compact_kept > json_kept


def test_a_request_that_fits_is_not_cut_and_says_nothing() -> None:
    """`parameter=temperature` is over the budget in the JSON (45,552) and whole in the text (28,803)."""
    as_text = _call({"parameter": "temperature"})
    small = _call({"parameter": "temperature_air_mean_2m", "limit": 3})
    small_json = _call({"parameter": "temperature_air_mean_2m", "limit": 3, "format": "json"})

    assert parse(as_text.structured_content["result"]).get("warnings") == "none"
    assert len(glossary(parse(as_text.structured_content["result"]))["entries"]) == len(
        list(get_glossary(parameter="temperature"))
    )
    assert parse(small.structured_content["result"]).get("warnings") == "none"
    assert "answer was cut" not in json.dumps(small_json.structured_content)
    cut = _call({"parameter": "temperature", "format": "json"})
    assert "answer was cut" in cut.structured_content["result"][0]["description"]


def test_the_route_the_command_and_python_are_never_cut() -> None:
    """Only a tool's request is cut: 656 entries in both formats from REST, the command line and the library."""
    whole = list(get_glossary())
    client = TestClient(app)

    as_json = client.get("/api/v1/glossary", params={"format": "json"}).json()
    as_text = client.get("/api/v1/glossary", params={"format": "compact"})
    via_cli = CliRunner().invoke(cli, ["glossary", "--format=compact"])

    assert as_json == whole
    assert "answer was cut" not in json.dumps(as_json)
    assert glossary(parse(as_text.text))["entries"] == whole
    assert parse(as_text.text).get("warnings") == "none"
    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == as_text.text
    assert len(as_text.text) > ANSWER_BUDGET
