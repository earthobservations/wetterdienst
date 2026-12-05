# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A tool's `storm_cells` answer is cut to the size budget, in JSON and in the compact text (GH-4622).

A real cell is 1,900 characters of compact text and 3,900 of JSON, and a day of storms has hundreds, so a tool's answer
keeps the most severe cells that fit, whole (the outline and the track go with a cell), in the order of the answer, and
a warning says how many are left out and how to ask for fewer. The REST API, the command line and the library answer
every cell. The scans are the stubs of `tests/provider/dwd/storm_cells/stubs.py`; the budget is the module's constant,
set to the size of an answer where a test needs the edge.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import parse, storm_cells
from tests.provider.dwd.storm_cells.stubs import cell_xml, real_cells_scan, scan_xml, serve
from tests.ui.test_compact_storm_cells import _tool_call
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest
from wetterdienst.ui import budget, restapi
from wetterdienst.ui.cli import cli

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = ZoneInfo("UTC")
#: the severities of the cells 1 to 8 of the scan of these tests
SEVERITIES = [0, 3, 1, 2, 3, 0, 1, 2]


@pytest.fixture(autouse=True)
def _a_fresh_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 7, 1, 12, 6, tzinfo=UTC)
    )


def _serve_severities(monkeypatch: pytest.MonkeyPatch, severities: list[int] = SEVERITIES) -> None:
    cells = [
        cell_xml(str(n + 1), latitude=48.0 + 0.5 * n, longitude=10.0, severity=str(severity))
        for n, severity in enumerate(severities)
    ]
    serve(monkeypatch, {"KONRAD3D_20260701T120000.xml": scan_xml(("2026-07-01T12:00:00Z", cells))})


def _structured_size(fmt: str) -> int:
    """Count the answer of a tool call as a client receives it: the structured content, as compact JSON."""
    return len(json.dumps(_tool_call({"format": fmt}).structured_content, ensure_ascii=False, separators=(",", ":")))


def _answer(fmt: str, **options: Any) -> tuple[list[str], list[str], Any]:  # noqa: ANN401
    """Call the tool: the ids of the cells returned, the warnings of the answer, and what the format reads back."""
    result = _tool_call({"format": fmt, **options})
    assert not result.is_error, result.content
    body = result.structured_content["result"]
    if fmt == "json":
        return [c["cell_id"] for c in body["cells"]], [w["message"] for w in body["metadata"]["warnings"]], body
    read = storm_cells(parse(body))
    return [c["cell_id"] for c in read["cells"]], [text for _, text in read["warnings"]], read


def _most_severe(count: int) -> list[str]:
    """Give the ids of the `count` most severe cells of `SEVERITIES` (ties: the first), in the order of the answer."""
    ranked = sorted(range(len(SEVERITIES)), key=lambda n: (-SEVERITIES[n], n))[:count]
    return [str(n + 1) for n in sorted(ranked)]


# --- the edge -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["json", "compact"])
def test_an_answer_of_exactly_the_budget_is_whole_and_one_character_below_it_is_cut(
    monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """Whole with no note at the budget, with no room kept for one; a cut one has a note and is within the budget."""
    _serve_severities(monkeypatch)
    size = _structured_size(fmt)
    ids, notes, _ = _answer(fmt)
    assert ids == [str(n) for n in range(1, 9)]
    assert notes == []

    monkeypatch.setattr(budget, "ANSWER_BUDGET", size)
    assert _answer(fmt)[:2] == (ids, [])
    assert _structured_size(fmt) == size

    monkeypatch.setattr(budget, "ANSWER_BUDGET", size - 1)
    cut_ids, cut_notes, _ = _answer(fmt)
    assert 0 < len(cut_ids) < 8
    assert len(cut_notes) == 1
    assert _structured_size(fmt) <= size - 1


@pytest.mark.parametrize("fmt", ["json", "compact", "geojson"])
def test_the_most_severe_cells_are_kept_and_returned_in_the_order_of_the_answer(
    monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """From the whole answer down, every cut keeps the cells of the highest severity, ties by position."""
    _serve_severities(monkeypatch)
    whole = _structured_size("json" if fmt == "geojson" else fmt)
    seen = set()
    for room in range(whole, 0, -400):
        monkeypatch.setattr(budget, "ANSWER_BUDGET", room)
        if fmt == "geojson":
            features = _tool_call({"format": fmt}).structured_content["result"]["features"]
            ids = [f["properties"]["cell_id"] for f in features]
        else:
            ids = _answer(fmt)[0]
        assert ids == _most_severe(len(ids)), (room, ids)
        seen.add(len(ids))
    assert len(seen) >= 3


def test_a_cut_answer_keeps_the_cells_with_their_tracks(monkeypatch: pytest.MonkeyPatch) -> None:
    """A track is a part of its cell: the cells that are left out take their positions with them."""
    _serve_severities(monkeypatch)
    json_size = _structured_size("json")
    monkeypatch.setattr(budget, "ANSWER_BUDGET", _structured_size("compact") - 1)

    ids, _, read = _answer("compact")
    text = _tool_call({"format": "compact"}).structured_content["result"]
    rows = parse(text).table("track").rows

    assert ids == _most_severe(len(ids))
    assert sorted({row[0] for row in rows}) == sorted(ids)
    assert all(len(cell["track"]) == 2 for cell in read["cells"])
    assert len(rows) == 2 * len(ids)

    monkeypatch.setattr(budget, "ANSWER_BUDGET", json_size - 1)
    _, _, body = _answer("json")
    assert all(len(cell["track"]) == 2 for cell in body["cells"])
    assert body["metadata"]["counts"]["rows"] == len(body["cells"])


# --- the note --------------------------------------------------------------------------------------------------

_PLACE = "a place (`latitude`, `longitude` and `distance`, or `left`, `bottom`, `right` and `top`)"
_ADVICE = f"ask for {_PLACE} or `min_severity` for fewer cells, `geometry=centroid` or `track=false` for smaller ones"


def test_the_note_says_how_many_cells_are_returned_what_is_left_out_and_how_to_ask_for_less(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The text of the warning, a line of the compact header and a warning of the JSON's `metadata`."""
    _serve_severities(monkeypatch)
    json_size = _structured_size("json")
    geojson_size = _structured_size("geojson")
    budget_ = _structured_size("compact") - 1
    monkeypatch.setattr(budget, "ANSWER_BUDGET", budget_)

    ids, (note,), _ = _answer("compact")
    left = 8 - len(ids)
    gone = [SEVERITIES[n] for n in range(8) if str(n + 1) not in ids]
    low, high = min(gone), max(gone)
    kind = f"severity {low}" if low == high else f"severity {low} to {high}"
    assert note == (
        f"The answer was cut to stay within {budget_:,} characters: the {len(ids)} most severe of 8 cells are "
        f"returned, each with its outline and track, in the order of the answer. The {left} left out are of {kind}. "
        f"To see them, {_ADVICE}."
    )
    text = _tool_call({"format": "compact"}).structured_content["result"]
    assert f"\n# warning answer-truncated: {note}\n" in text
    assert parse(text).end == f"rows={len(ids)}"

    monkeypatch.setattr(budget, "ANSWER_BUDGET", json_size - 1)
    _, (json_note,), _ = _answer("json")
    assert json_note.endswith(f"To see them, {_ADVICE}; `format=compact` is smaller.")
    assert (
        " most severe of 8 cells are returned, each with its outline and track, in the order of the answer. "
        in json_note
    )

    monkeypatch.setattr(budget, "ANSWER_BUDGET", geojson_size - 1)
    geojson = _tool_call({"format": "geojson"}).structured_content["result"]
    assert geojson["metadata"]["warnings"][0]["message"].endswith("; `format=compact` is smaller.")


def test_the_most_severe_cell_alone_over_the_budget_is_kept_and_the_note_says_it_is_still_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not even one cell fits: it is kept, and the answer says it is still over, as `history` does."""
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(3)})
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 1_000)

    ids, (note,), _ = _answer("compact")

    assert ids == ["1"]
    assert note == (
        "The answer was cut as far as it goes and is still over 1,000 characters: the most severe of 3 cells is "
        "returned, each with its outline and track, and it alone with this note is more than that. The 2 left out "
        f"are of severity 1. To see them, {_ADVICE}."
    )
    assert _structured_size("compact") > 1_000


def test_the_only_cell_over_the_budget_is_kept_and_the_note_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """One cell, more than the budget: nothing is left out, and it is told what makes it smaller, and only that."""
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(1)})
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 1_000)

    ids, (note,), _ = _answer("json")

    assert ids == ["1"]
    assert note == (
        "The answer was cut as far as it goes and is still over 1,000 characters: the only cell, with its outline "
        "and track, is more than that. To make it smaller, ask for `geometry=centroid` or `track=false`; "
        "`format=compact` is smaller."
    )


#: what a request that took an option already is told: the note describes what each cell holds, and advises only
#: what would narrow the answer further. `(arguments, what each cell holds, advice of a cut, advice of the only cell)`
_TAKEN = [
    pytest.param(
        {"track": False},
        ", each with its outline",
        f"ask for {_PLACE} or `min_severity` for fewer cells, `geometry=centroid` for smaller ones",
        "ask for `geometry=centroid`",
        id="no-track",
    ),
    pytest.param(
        {"geometry": "centroid"},
        ", each with its track",
        f"ask for {_PLACE} or `min_severity` for fewer cells, `track=false` for smaller ones",
        "ask for `track=false`",
        id="centroid",
    ),
    pytest.param(
        {"track": False, "geometry": "centroid"},
        "",
        f"ask for {_PLACE} or `min_severity` for fewer cells",
        "no request through this tool can make it smaller",
        id="no-track-and-centroid",
    ),
    pytest.param(
        {"min_severity": 1},
        ", each with its outline and track",
        f"ask for {_PLACE} or a higher `min_severity` for fewer cells, `geometry=centroid` or `track=false` for "
        "smaller ones",
        "ask for `geometry=centroid` or `track=false`",
        id="min-severity",
    ),
    pytest.param(
        {"latitude": 48.0, "longitude": 10.0, "distance": 500},
        ", each with its outline and track",
        "ask for a smaller place or `min_severity` for fewer cells, `geometry=centroid` or `track=false` for "
        "smaller ones",
        "ask for `geometry=centroid` or `track=false`",
        id="place",
    ),
    pytest.param(
        {"left": 9, "bottom": 47, "right": 14, "top": 53, "min_severity": 0, "track": False},
        ", each with its outline",
        "ask for a smaller place or a higher `min_severity` for fewer cells, `geometry=centroid` for smaller ones",
        "ask for `geometry=centroid`",
        id="box-severity-no-track",
    ),
]


_PLACE_OPTIONS = ("latitude", "longitude", "distance", "left", "bottom", "right", "top")


@pytest.mark.parametrize(("options", "holds", "advice", "only"), _TAKEN)
def test_the_note_describes_what_the_request_took_and_advises_only_what_narrows_further(
    monkeypatch: pytest.MonkeyPatch, options: dict[str, Any], holds: str, advice: str, only: str
) -> None:
    """`track=false`, `geometry=centroid`, a `min_severity` and a place are not advised again, nor described wrongly."""
    _serve_severities(monkeypatch)
    total = len(_answer("compact", **options)[0])
    monkeypatch.setattr(budget, "ANSWER_BUDGET", _structured_size_of({"format": "compact", **options}) - 1)

    ids, (note,), _ = _answer("compact", **options)

    assert 0 < len(ids) < total
    assert f"the {len(ids)} most severe of {total} cells are returned{holds}, in the order of the answer." in note
    assert note.endswith(f"To see them, {advice}.")

    # the only cell of a scan, over the budget alone: what is said of it is what it holds, and what makes it smaller
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(1)})
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 300)
    without_place = {key: value for key, value in options.items() if key not in _PLACE_OPTIONS}

    _, (alone,), _ = _answer("compact", **without_place)

    assert alone.endswith(f"To make it smaller, {only}.")
    cell = "the only cell" + (f", with its {holds.removeprefix(', each with its ')}," if holds else "")
    assert f": {cell} is more than that." in alone


def _structured_size_of(arguments: dict[str, Any]) -> int:
    return len(json.dumps(_tool_call(arguments).structured_content, ensure_ascii=False, separators=(",", ":")))


def test_a_request_for_the_highest_severity_is_not_told_to_ask_for_a_higher_one() -> None:
    """`min_severity` of 3 is the most there is; a smaller one is told to be raised, none at all to be given."""
    left = pl.DataFrame({"severity": [3, 3]}, schema={"severity": pl.Int64})
    everything = {"track": False, "geometry": "centroid"}

    note = budget._storm_cells_note(  # noqa: SLF001
        shown=1, left_out=left, fmt="compact", asked=budget.StormCellsAsked(min_severity=3, placed=True, **everything)
    )
    again = budget._storm_cells_note(  # noqa: SLF001
        shown=1, left_out=left, fmt="compact", asked=budget.StormCellsAsked(min_severity=2, **everything)
    )

    assert note.endswith("To see them, ask for a smaller place for fewer cells.")
    assert again.endswith(
        "To see them, ask for a place (`latitude`, `longitude` and `distance`, or `left`, `bottom`, `right` and "
        "`top`) or a higher `min_severity` for fewer cells."
    )


def test_the_cells_left_out_that_have_no_severity_are_told_so() -> None:
    """None of them has a stated severity, or some of them do: the note says each, and never `are. To see them`."""
    asked = budget.StormCellsAsked()
    none = pl.DataFrame({"severity": [None, None]}, schema={"severity": pl.Int64})
    mixed = pl.DataFrame({"severity": [None, 0, 1, None, None]}, schema={"severity": pl.Int64})
    one = pl.DataFrame({"severity": [None]}, schema={"severity": pl.Int64})

    note_none = budget._storm_cells_note(  # noqa: SLF001
        shown=3, left_out=none, fmt="compact", asked=asked
    )
    note_mixed = budget._storm_cells_note(  # noqa: SLF001
        shown=3, left_out=mixed, fmt="compact", asked=asked
    )
    note_one = budget._storm_cells_note(  # noqa: SLF001
        shown=1, left_out=one, fmt="compact", asked=asked
    )

    assert "The 2 left out are of no stated severity. To see them," in note_none
    assert "The 5 left out are of severity 0 to 1, and 3 of no stated severity. To see them," in note_mixed
    assert "of 2 cells is returned" in note_one
    assert "The 1 left out is of no stated severity. To see them," in note_one


def test_an_answer_that_fits_says_nothing_and_an_empty_scan_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Within the budget nothing is cut and nothing is told."""
    _serve_severities(monkeypatch)
    assert _answer("compact")[1] == []
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 10)
    serve(monkeypatch, {"KONRAD3D_20260701T120000.xml": scan_xml(("2026-07-01T12:00:00Z", []))})

    ids, notes, _ = _answer("compact")

    assert ids == []
    assert notes == []


# --- only a tool's answer is cut ----------------------------------------------------------------------------------


def test_the_route_the_command_and_python_answer_every_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    """REST, the CLI and the library keep every cell of a scan that a tool's answer is cut for."""
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(30)})
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 11, 17, 22, 19, tzinfo=UTC)
    )
    client = TestClient(restapi.app)

    as_json = client.get("/api/v1/storm-cells").json()
    as_text = client.get("/api/v1/storm-cells", params={"format": "compact"}).text
    via_cli = CliRunner().invoke(cli, ["storm-cells", "--format=compact"]).stdout
    python = DwdStormCellsRequest().query()

    assert len(as_json["cells"]) == 30
    assert as_json["metadata"]["warnings"] == []
    assert parse(as_text).end == "rows=30"
    assert "answer-truncated" not in as_text
    assert len(as_text) > 40_000
    assert via_cli.count("\n# end rows=30\n") == 1
    assert len(python.to_dict()["cells"]) == 30
    # the tool of the same scan is cut
    tool_ids, (note,), _ = _answer("compact")
    assert 0 < len(tool_ids) < 30
    assert note.startswith("The answer was cut to stay within 40,000 characters: the ")


def test_the_cut_text_keeps_about_twice_the_cells_of_the_cut_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Real cells: the 40,000 characters hold 20 of them as text and 9 as JSON (of 100)."""
    serve(monkeypatch, {"KONRAD3D_20261117T221500.xml": real_cells_scan(100)})
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.storm_cells.api._now", lambda: dt.datetime(2026, 11, 17, 22, 19, tzinfo=UTC)
    )

    text_ids, _, _ = _answer("compact")
    json_ids, _, _ = _answer("json")

    assert (len(text_ids), len(json_ids)) == (20, 9)
    assert re.fullmatch(r"\d+", text_ids[0])
    assert _structured_size("compact") <= 40_000
    assert _structured_size("json") <= 40_000
