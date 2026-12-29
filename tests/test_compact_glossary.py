# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `glossary` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.glossary` is written from the grammar of `docs/usage/compact.md`. The whole vocabulary and the
answer of every `unit_type` are written and read back, and the JSON they stand for comes out of the text entry by entry,
so that every name, unit and quantity a call copies is one the text has; random answers with hostile text in every free
field (a text that is a forged line, a number, a bool) come back as they went in, and no text of the answer makes a line
of the format that is not one. What the route, the command and the tool make of it is held in
`tests/ui/test_compact_glossary.py`.
"""

from __future__ import annotations

import json
import random
import re
from typing import Any, get_args

import pytest

from tests.compact_reader import FormatError, glossary, parse, warning_parts
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.metadata.unit_type import UnitType
from wetterdienst.ui.core import get_glossary
from wetterdienst.ui.mcp import structured_size

ENTRY = {
    "name": "temperature_air_mean_2m",
    "unit_type": "temperature",
    "unit": "degree_celsius",
    "unit_symbol": "°C",
    "description": "Mean air temperature at 2 m above ground.",
    "aggregation": "mean",
}
#: texts that read as a number, a bool or the word of a number, which no cell of the glossary may be unquoted
NUMBERLIKE = ["1", "-1", "0.5", "1e3", "true", "false", "nan", "inf", "1_0", "+7", ".5"]


def _round_trip(
    entries: list[dict[str, Any]], warnings: list[dict[str, Any]] | None = None
) -> tuple[str, dict[str, Any]]:
    text = compact.glossary_text(entries, warnings or [])
    return text, glossary(parse(text))


def _size(entries: list[dict[str, Any]]) -> tuple[int, int]:
    """Give the characters a client receives of the JSON and of the text: `{"result": ...}` of each."""
    as_json = len(json.dumps({"result": entries}, separators=(",", ":"), ensure_ascii=False))
    return as_json, structured_size(COMPACT_MEDIA_TYPE, compact.glossary_text(entries), {})


# --- the vocabulary --------------------------------------------------------------------------------------------------


def test_the_reader_recovers_every_entry_of_the_whole_vocabulary() -> None:
    """All of the several hundred parameters, every key of each, in the order of the table."""
    entries = list(get_glossary())
    assert len(entries) > 400

    text, read = _round_trip(entries)

    assert read["entries"] == entries
    assert read["rows"] == len(entries)
    assert read["warnings"] == []
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("unit_type", get_args(UnitType))
def test_the_answer_of_every_unit_type_is_read_back(unit_type: str) -> None:
    """The filter of the tool (`unit_type=`) gives the entries of one quantity; its text is the JSON of them."""
    entries = list(get_glossary(unit_type=unit_type))

    _, read = _round_trip(entries)

    assert read["entries"] == entries


@pytest.mark.parametrize("needle", ["radiation", "temperature", "humidity_relative", "wind", "zzz-nothing"])
def test_the_answer_of_a_search_by_name_is_read_back(needle: str) -> None:
    """The filter `parameter=` gives the entries whose name holds the text; its text is the JSON of them."""
    entries = list(get_glossary(parameter=needle))

    _, read = _round_trip(entries)

    assert read["entries"] == entries


def test_every_name_a_call_copies_is_in_the_text_as_written_with_its_unit_and_quantity() -> None:
    """The lesson of `stations`: a name, a quantity and a unit that a model copies are whole in every row.

    Read as a model reads it, with no code of ours: the first cell of a row after the column line is the name, and the
    cells of `unit_type`, `unit` and `unit_symbol` are in the same row (never an attribute above the table).
    """
    entries = list(get_glossary(unit_type="temperature"))
    text = compact.glossary_text(entries)

    lines = text.split("\n")
    at = lines.index("## parameters")
    columns = next(line for line in lines[at + 1 :] if not line.startswith("#")).split(",")
    rows = lines[lines.index(",".join(columns)) + 1 :]
    rows = rows[: rows.index("")]
    assert columns[:4] == ["name", "unit_type", "unit", "unit_symbol"]
    assert [row.split(",")[:4] for row in rows if row.count('"') == 0] == [
        [e["name"], e["unit_type"], e["unit"], e["unit_symbol"]] for e in entries if "," not in e["description"]
    ]
    assert not any(line.startswith(("# unit:", "# unit_type:", "# unit_symbol:")) for line in lines)


def test_the_text_is_less_than_the_json_of_a_list_of_many_entries() -> None:
    """A list of a hundred and more entries is under 70 % of the JSON, as the client receives each."""
    for entries in (list(get_glossary(parameter="temperature")), list(get_glossary())):
        as_json, as_text = _size(entries)
        assert as_text < 0.7 * as_json, (len(entries), as_json, as_text)
    for unit_type in ("speed", "pressure"):
        as_json, as_text = _size(list(get_glossary(unit_type=unit_type)))
        assert as_text < 0.8 * as_json, (unit_type, as_json, as_text)


def test_a_small_answer_is_no_more_than_the_json_and_a_lone_entry_no_more_than_80_characters_over() -> None:
    """The first line, the warnings line and the column line are 90 characters: three entries already pay for them."""
    for entries in (
        list(get_glossary(parameter="temperature_air_mean_2m", limit=3)),
        list(get_glossary(limit=5)),
    ):
        as_json, as_text = _size(entries)
        assert as_text <= as_json, (len(entries), as_json, as_text)
    as_json, as_text = _size(list(get_glossary(parameter="temperature_air_mean_2m", limit=1)))
    assert as_text <= as_json + 80, (as_json, as_text)


# --- the grammar -----------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_a_table_and_the_end_line() -> None:
    """The header keys in order, one table `parameters`, the end line."""
    # a text that no name is the whole of: an entry named in full has a table of networks besides
    entries = list(get_glossary(parameter="temperature_air_mean_2", limit=3))

    text, read = _round_trip(entries)

    parsed = parse(text)
    assert text.split("\n")[0] == "# wetterdienst-compact/1 glossary"
    assert [key for key, _ in parsed.header] == ["warnings"]
    assert parsed.get("warnings") == "none"
    assert [t.heading for t in parsed.tables] == ["parameters"]
    assert parsed.tables[0].columns[:4] == ["name", "unit_type", "unit", "unit_symbol"]
    assert text.endswith("\n\n# end rows=3\n")
    assert read["entries"] == entries


def test_a_value_every_row_shares_is_an_attribute_but_the_name_the_quantity_and_the_unit_stay_in_the_row() -> None:
    """`aggregation` of three means is one line under the heading; the quantity and its unit are not lifted."""
    entries = [{**ENTRY, "name": f"p{i}", "description": f"d{i}"} for i in range(3)]

    text, read = _round_trip(entries)

    table = parse(text).tables[0]
    assert table.attributes == [("aggregation", "mean")]
    assert table.columns == ["name", "unit_type", "unit", "unit_symbol", "description"]
    assert read["entries"] == entries


def test_a_column_that_is_null_in_every_row_is_left_out_and_an_empty_cell_is_null() -> None:
    """A plain name states no `aggregation`: null, an empty cell, or no column where no row has one."""
    plain = {**ENTRY, "name": "plain", "aggregation": None, "description": "a"}
    mean = {**ENTRY, "name": "mean_one", "aggregation": "mean", "description": "b"}
    max_ = {**ENTRY, "name": "max_one", "aggregation": "max", "description": "c"}

    mixed_text, mixed = _round_trip([plain, mean, max_])
    none_text, none = _round_trip([plain, {**plain, "name": "plain2", "description": "d"}])

    assert "aggregation" in parse(mixed_text).tables[0].columns
    assert mixed["entries"] == [plain, mean, max_]
    assert "aggregation" not in parse(none_text).tables[0].columns
    assert parse(none_text).tables[0].attributes == []
    assert none["entries"] == [plain, {**plain, "name": "plain2", "description": "d"}]


def test_an_answer_of_one_entry_has_no_attribute() -> None:
    """A single row would be said twice as an attribute and as a cell: it is the cell alone."""
    text, read = _round_trip([ENTRY])

    table = parse(text).tables[0]
    assert table.attributes == []
    assert table.columns == ["name", "unit_type", "unit", "unit_symbol", "aggregation", "description"]
    assert read["entries"] == [ENTRY]


def test_an_answer_with_no_entry_is_a_header_and_no_table() -> None:
    """An empty list is an answer, as `/api/glossary`'s 200 is: no table, and the end line says 0."""
    text, read = _round_trip([])

    assert parse(text).tables == []
    assert text == "# wetterdienst-compact/1 glossary\n# warnings: none\n\n# end rows=0\n"
    assert read["entries"] == []


def test_a_text_that_reads_as_a_number_or_a_bool_is_a_json_string_in_every_cell() -> None:
    """No key of an entry is a number: `1`, `true`, `nan`, `1e3` are texts, and the text says so by their quotes."""
    entries = [
        {**ENTRY, "name": value, "unit": value, "unit_symbol": value, "description": value, "aggregation": value}
        for value in NUMBERLIKE
    ]

    text, read = _round_trip(entries)

    assert read["entries"] == entries
    for row in parse(text).tables[0].raw_rows:
        assert all(cell == "" or cell.startswith('"') or cell == "temperature" for cell in row.split(","))
    # as an attribute too: all of one value
    two = [{**ENTRY, "name": f"p{i}", "description": f"d{i}", "aggregation": "1e3"} for i in range(2)]
    same, again = _round_trip(two)
    assert parse(same).tables[0].raw_attributes == [("aggregation", '"1e3"')]
    assert again["entries"][0]["aggregation"] == "1e3"


def test_the_text_does_not_read_as_a_number_where_it_is_a_symbol() -> None:
    """`-` of a dimensionless unit, `%` and `°`: bare, as they read as the text they are."""
    entries = [
        {**ENTRY, "name": "a", "unit_symbol": "-", "description": "a"},
        {**ENTRY, "name": "b", "unit_symbol": "%", "description": "b"},
        {**ENTRY, "name": "c", "unit_symbol": "°", "description": "c"},
    ]

    text, read = _round_trip(entries)

    assert ",-," in text
    assert read["entries"] == entries


# --- the warnings ----------------------------------------------------------------------------------------------------


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """The one writer of a warning line: `warnings: none` gives way to a line for each warning, in order."""
    warnings = [
        {"code": "deprecated-parameter", "message": "temperature_air_200 was renamed to temperature_air_mean_2m"},
        {"code": "other-code", "message": "something else", "parameter": "p", "stations": ["01975"]},
    ]

    text, read = _round_trip([ENTRY], warnings)

    parsed = parse(text)
    assert parsed.get("warnings") is None
    assert parsed.warnings() == [
        ("deprecated-parameter", "temperature_air_200 was renamed to temperature_air_mean_2m"),
        ("other-code", "something else [parameter p; stations 01975]"),
    ]
    assert read["warnings"] == parsed.warnings()
    assert [warning_parts(text)[0] for _, text in read["warnings"]] == [w["message"] for w in warnings]
    assert [key for key, _ in parsed.header] == ["warning deprecated-parameter", "warning other-code"]
    assert read["entries"] == [ENTRY]


# --- the reader ------------------------------------------------------------------------------------------------------


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """The text of another tool, a table of another kind, warnings both none and listed, a bare number."""
    text = compact.glossary_text([ENTRY, {**ENTRY, "name": "b", "description": "other"}])

    with pytest.raises(FormatError, match="not an answer of glossary"):
        glossary(parse(text.replace("compact/1 glossary", "compact/1 values")))
    with pytest.raises(FormatError, match="a table `parameters`"):
        glossary(parse(text.replace("## parameters", "## stations")))
    with pytest.raises(FormatError, match="never both"):
        glossary(parse(text.replace("# warnings: none", "# warnings: none\n# warning x: y")))
    with pytest.raises(FormatError, match="never both"):
        glossary(parse(text.replace("# warnings: none\n", "")))
    with pytest.raises(FormatError, match="reads as a number"):
        glossary(parse(text.replace("\nb,", "\n1,")))
    with pytest.raises(FormatError, match="also an attribute"):
        glossary(parse(text.replace("# aggregation: mean", "# aggregation: mean\n# name: x")))


# --- hostile text ----------------------------------------------------------------------------------------------------


def _random_entries(seed: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Make entries and warnings with hostile text in every free field."""
    rnd = random.Random(4622_5 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, *NUMBERLIKE, "plain text", "© A, B", "Źródłem", "J/cm²"])

    shared = {
        "unit_type": rnd.choice(["temperature", text()]),
        "unit": rnd.choice(["degree_celsius", text()]),
        "unit_symbol": rnd.choice(["°C", text()]),
        "aggregation": rnd.choice([None, "mean", text()]),
    }
    entries = [
        {
            "name": text() if rnd.random() < 0.5 else f"p{index}",
            "unit_type": shared["unit_type"] if rnd.random() < 0.6 else text(),
            "unit": shared["unit"] if rnd.random() < 0.6 else text(),
            "unit_symbol": shared["unit_symbol"] if rnd.random() < 0.6 else text(),
            "description": text(),
            "aggregation": shared["aggregation"] if rnd.random() < 0.6 else rnd.choice([None, text()]),
        }
        for index in range(rnd.randint(0, 7))
    ]
    warnings = [
        {"code": text(), "message": text() or "x", **({"parameter": text()} if rnd.random() < 0.3 else {})}
        for _ in range(rnd.randint(0, 3))
    ]
    return entries, warnings


@pytest.mark.parametrize("seed", range(80))
def test_random_entries_with_hostile_text_in_every_field_read_back_exactly(seed: int) -> None:
    """Random names, units, descriptions and warnings, a text that is a forged line or a number included."""
    entries, warnings = _random_entries(seed)

    text, read = _round_trip(entries, warnings)

    assert read["entries"] == entries
    assert read["rows"] == len(entries)
    assert [code for code, _ in read["warnings"]] == [
        re.sub(r"[^A-Za-z0-9_.-]", "_", w["code"]) or "_" for w in warnings
    ]
    assert [warning_parts(message)[0] for _, message in read["warnings"]] == [w["message"] for w in warnings]
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A name, a unit, a description and a warning come back as the text they are, and add no line."""
    entries = [
        {"name": f"{hostile}{i}", "unit_type": hostile, "unit": hostile, "unit_symbol": hostile, "description": hostile}
        | {"aggregation": hostile if i else None}
        for i in range(3)
    ]

    text, read = _round_trip(entries, [{"code": hostile, "message": hostile or "x"}])

    parsed = parse(text)
    assert read["entries"] == entries
    assert [t.heading for t in parsed.tables] == ["parameters"]
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:]) == 1
    assert text.splitlines() == text.split("\n")[:-1]
