# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `kostra` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.kostra` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand in the
shape of the JSON of `/api/kostra` (the `metadata` block and `DwdKostraResult.to_dict()`), so that every kind of table
(the whole one, one duration, the depth alone of 2010R, a null in a row) and every hostile text of a provider (the
notice and the licence of a version, a warning, the id of a cell) comes back as it went in, and no text of the answer
makes a line of the format that is not one. What the real core makes of the stub tables of DWD is held in
`tests/ui/test_compact_kostra.py`.
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from tests.compact_reader import FormatError, keyed_words, kostra, parse, warning_parts
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact
from wetterdienst.provider.dwd.kostra.metadata import ALL_DURATIONS, ALL_RETURN_PERIODS

PRODUCER = {
    "name": "wetterdienst",
    "version": "0.203.0",
    "repository": "https://github.com/earthobservations/wetterdienst",
    "documentation": "https://wetterdienst.readthedocs.io",
    "doi": "10.5281/zenodo.3960624",
}
PROVIDER = {
    "name_local": "Deutscher Wetterdienst",
    "name_english": "German Weather Service",
    "country": "Germany",
    "copyright": "© Deutscher Wetterdienst (DWD), KOSTRA-DWD-2020",
    "url": "https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/KOSTRA_DWD_2020",
    "license": {
        "spdx_id": "CC-BY-4.0",
        "name": "Creative Commons Attribution 4.0 International",
        "url": "https://creativecommons.org/licenses/by/4.0/",
    },
    "attribution": "Source: Deutscher Wetterdienst",
}
CORNERS = [[53.57265, 9.984907], [53.572636, 10.060374], [53.527706, 10.06031], [53.52772, 9.984922]]
HAMBURG_CELL = {
    "index_rc": "083144",
    "row": 83,
    "column": 144,
    "latitude": 53.550184,
    "longitude": 10.022628,
    "corners": CORNERS,
}
NOTE = "Processed by wetterdienst: the values are DWD's statistics of the cell, not measurements at the point."


def _value(duration: int, period: int, depth: float | None = 35.7, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """Give a row of the JSON, the way the core writes it: every key, a null where DWD has no value."""
    return {
        "duration_minutes": duration,
        "return_period_years": period,
        "depth_mm": depth,
        "intensity_l_s_ha": 99.2,
        "uncertainty_percent": 22.0,
        **fields,
    }


def _answer(
    values: list[dict[str, Any]],
    *,
    version: str = "2020",
    edition: str = "KOSTRA-DWD-2020",
    cell: dict[str, Any] | None = None,
    warnings: list[dict[str, Any]] | None = None,
    provider: dict[str, Any] | None = None,
    note: str = NOTE,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build the `metadata` block and the answer of `kostra`, as the route's JSON has them."""
    block = {
        "api_version": "1",
        "schema_version": "1",
        "retrieved_at": "2026-12-05T12:38:47.396941+00:00",
        "data_updated_at": "2022-12-12T17:12:06.000000+00:00",
        "provider": provider or copy.deepcopy(PROVIDER),
        "producer": PRODUCER,
        "processing_note": note,
        "request": {
            "provider": "dwd",
            "network": "kostra",
            "parameters": [],
            "periods": [],
            "start": None,
            "end": None,
            "stations": None,
            "version": version,
            "edition": edition,
        },
        "counts": {"stations": 0, "rows": len(values)},
        "crs": {"code": "EPSG:4326", "name": "WGS 84", "axis_order": "longitude, latitude", "elevation": "m"},
        "warnings": warnings or [],
    }
    answer = {"version": version, "edition": edition, "cell": cell or copy.deepcopy(HAMBURG_CELL), "values": values}
    return block, answer


def _whole() -> list[dict[str, Any]]:
    return [_value(d, t, depth=d / 10 + t / 3) for d in ALL_DURATIONS for t in ALL_RETURN_PERIODS]


def _round_trip(block: dict[str, Any], answer: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    text = compact.kostra_text(block, answer)
    return text, kostra(parse(text))


def _holds(block: dict[str, Any], answer: dict[str, Any], read: dict[str, Any]) -> None:
    """Hold the text read back to the JSON field by field: the block, the cell, the terms and every row."""
    provider = block["provider"]
    license_ = provider["license"]
    assert read["request"] == {"version": block["request"]["version"], "edition": block["request"]["edition"]}
    assert read["cell"] == answer["cell"]
    assert read["license"] == (
        f"{license_['spdx_id'] or license_['name']} {license_['url']}" if license_ else None
    ) or (license_ is None and read["license"] == "not stated by the provider")
    assert read["attribution"] == (provider["attribution"] or "none stated")
    assert read["copyright"] == provider["copyright"]
    assert read["source"] == provider["url"]
    assert (
        read["provider"] == f"{provider['name_english']} ({block['request']['provider']}/{block['request']['network']})"
    )
    assert read["counts"] == block["counts"]
    assert read["processing"] == block["processing_note"]
    assert read["retrieved"] == "2026-12-05T12:38Z (source updated 2022-12-12T17:12Z)"
    assert read["producer"] == {key: block["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (block["api_version"], block["schema_version"])
    assert read["warnings"] == [(w["code"], w["message"]) for w in block["warnings"]]
    assert read["values"] == answer["values"]
    assert read["rows"] == len(answer["values"])


# --- the shape ---------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_and_one_table_in_this_order() -> None:
    """The terms, the version, the cell, what was done; then `values`; and the end line counts its rows."""
    block, answer = _answer([_value(60, 100)])

    text = compact.kostra_text(block, answer)

    assert text.split("\n")[0] == "# wetterdienst-compact/1 kostra"
    parsed = parse(text)
    assert [key for key, _ in parsed.header] == [
        "provider",
        "license",
        "attribution",
        "copyright",
        "source",
        "request",
        "cell",
        "corners",
        "counts",
        "processing",
        "retrieved",
        "producer",
        "api_version",
        "schema_version",
        "warnings",
    ]
    assert [table.heading for table in parsed.tables] == ["values"]
    assert parsed.tables[0].columns == [
        "duration_minutes",
        "return_period_years",
        "depth_mm",
        "intensity_l_s_ha",
        "uncertainty_percent",
    ]
    assert parsed.end == "rows=1"
    assert text.endswith("60,100,35.7,99.2,22\n\n# end rows=1\n")


def test_the_cell_a_model_copies_is_in_the_header_with_its_id_as_text() -> None:
    """`index_rc` keeps its leading zero (DWD's name of the cell), the position is named latitude and longitude."""
    block, answer = _answer([_value(60, 100)])

    parsed = parse(compact.kostra_text(block, answer))

    assert parsed.get("cell") == "index_rc=083144 row=83 column=144 latitude=53.550184 longitude=10.022628"
    assert parsed.get("corners") == (
        "nw=53.57265,9.984907 ne=53.572636,10.060374 se=53.527706,10.06031 sw=53.52772,9.984922 (latitude,longitude)"
    )
    assert parsed.get("request") == "version=2020 edition=KOSTRA-DWD-2020"


def test_the_terms_of_the_data_are_in_the_header() -> None:
    """The licence with the URL of its terms, the credit line, the notice of the version and the source."""
    block, answer = _answer([_value(60, 100)])

    parsed = parse(compact.kostra_text(block, answer))

    assert parsed.get("license") == "CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/"
    assert parsed.get("attribution") == "Source: Deutscher Wetterdienst"
    assert parsed.get("copyright") == "© Deutscher Wetterdienst (DWD), KOSTRA-DWD-2020"
    assert parsed.get("source", "").endswith("KOSTRA_DWD_2020")
    assert parsed.get("processing") == NOTE
    assert parsed.get("time") is None


def test_every_row_has_its_duration_and_return_period_even_where_every_row_has_the_same() -> None:
    """A model reads the value of 60 minutes and 100 years off one line: nothing is lifted into an attribute."""
    values = [
        _value(60, period, depth=period / 2, intensity_l_s_ha=3.0, uncertainty_percent=10.0) for period in (1, 2, 3)
    ]
    block, answer = _answer(values)

    text, read = _round_trip(block, answer)

    table = parse(text).tables[0]
    assert table.attributes == []
    assert table.rows[0][:2] == ["60", "1"]
    assert all(row[0] == "60" for row in table.rows)
    _holds(block, answer, read)


def test_the_whole_table_of_a_cell_is_one_table_of_198_rows() -> None:
    """22 durations and 9 return periods, in the order of the JSON."""
    block, answer = _answer(_whole())

    text, read = _round_trip(block, answer)

    assert len(read["values"]) == 198
    assert parse(text).end == "rows=198"
    _holds(block, answer, read)


def test_a_column_that_is_null_in_every_row_is_left_out_and_reads_back_as_null() -> None:
    """The uncertainty of 2010R is null in every row: the JSON has the key, the text no column."""
    values = [_value(d, 100, depth=d / 5, uncertainty_percent=None) for d in (5, 10)]
    block, answer = _answer(values, version="2010R", edition="KOSTRA-DWD-2010R")

    text, read = _round_trip(block, answer)

    assert parse(text).tables[0].columns == ["duration_minutes", "return_period_years", "depth_mm", "intensity_l_s_ha"]
    assert [row["uncertainty_percent"] for row in read["values"]] == [None, None]
    _holds(block, answer, read)


def test_a_null_in_one_row_is_an_empty_cell() -> None:
    """Not what DWD publishes (a cell is all or none of its values), but the writer holds what the JSON can hold."""
    values = [_value(5, 1), _value(5, 2, depth=None, intensity_l_s_ha=None), _value(5, 3)]
    block, answer = _answer(values)

    text, read = _round_trip(block, answer)

    assert "\n5,2,,,22\n" in text
    assert read["values"][1]["depth_mm"] is None
    _holds(block, answer, read)


def test_numbers_are_written_as_short_as_they_read_back() -> None:
    """A whole number has no `.0`; a decimal is as the JSON has it."""
    block, answer = _answer([_value(10080, 100, depth=268.1, intensity_l_s_ha=4.4, uncertainty_percent=25.0)])

    text, read = _round_trip(block, answer)

    assert "\n10080,100,268.1,4.4,25\n" in text
    _holds(block, answer, read)


def test_a_provider_without_a_licence_or_a_credit_line_says_so() -> None:
    """As in `values`: `not stated by the provider` and `none stated`."""
    provider = {**copy.deepcopy(PROVIDER), "license": None, "attribution": None}
    block, answer = _answer([_value(60, 100)], provider=provider)

    parsed = parse(compact.kostra_text(block, answer))

    assert parsed.get("license") == "not stated by the provider"
    assert parsed.get("attribution") == "none stated"


def test_the_source_of_the_date_is_left_out_where_the_block_has_none() -> None:
    """`retrieved` says when the answer was made, and when the source was updated only where it is known."""
    block, answer = _answer([_value(60, 100)])
    block["data_updated_at"] = None

    parsed = parse(compact.kostra_text(block, answer))

    assert parsed.get("retrieved") == "2026-12-05T12:38Z"


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """One `warning <code>` line each, in the order of the JSON, and no `warnings: none` beside them."""
    warnings = [
        {"code": "answer-truncated", "message": "cut: ask for less"},
        {"code": "other-warning", "message": "second, with a comma", "parameter": "depth_mm"},
    ]
    block, answer = _answer([_value(60, 100)], warnings=warnings)

    text, read = _round_trip(block, answer)

    parsed = parse(text)
    assert parsed.get("warnings") is None
    assert [(code, warning_parts(line)[0]) for code, line in read["warnings"]] == [
        ("answer-truncated", "cut: ask for less"),
        ("other-warning", "second, with a comma"),
    ]
    assert warning_parts(read["warnings"][1][1])[1] == "depth_mm"


def test_an_answer_without_a_row_has_the_header_and_no_table() -> None:
    """A table with no row is left out and the end line says 0 (the core refuses such a cell: this is the writer's)."""
    block, answer = _answer([])

    text, read = _round_trip(block, answer)

    assert parse(text).tables == []
    assert read["rows"] == 0
    assert read["values"] == []


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """The text of another tool, a time line, a lifted table, a word it cannot place, a column the JSON lacks."""
    block, answer = _answer([_value(60, 100)])
    text = compact.kostra_text(block, answer)

    with pytest.raises(FormatError):
        kostra(parse(text.replace("kostra\n", "stations\n", 1)))
    with pytest.raises(FormatError):
        kostra(parse(text.replace("# source:", "# time: UTC\n# source:", 1)))
    with pytest.raises(FormatError):
        kostra(parse(text.replace("## values\n", "## values\n# depth_mm: 35.7\n", 1)))
    with pytest.raises(FormatError):
        kostra(parse(text.replace("depth_mm,", "depth_cm,", 1)))
    with pytest.raises(FormatError):
        kostra(parse(text.replace("edition=KOSTRA-DWD-2020", "edition=KOSTRA-DWD-2020 color=red", 1)))
    with pytest.raises(FormatError):
        keyed_words("a=1 a=2")
    with pytest.raises(FormatError):
        keyed_words('a="1"x')


# --- hostile text ----------------------------------------------------------------------------------------------


def _random_answer(seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Make an answer with hostile text in every free field: the terms, the version, the cell id, the warnings."""
    rnd = random.Random(4622_1 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem"])

    def word() -> str:
        return rnd.choice([item for item in NASTY if item] + ["2020", "x1"])

    def maybe(value: Any) -> Any:  # noqa: ANN401
        return rnd.choice([None, value])

    provider = {
        "name_local": text(),
        "name_english": text(),
        "country": text(),
        "copyright": text(),
        "url": text(),
        "license": {
            "spdx_id": rnd.choice([None, "CC-BY-4.0", "CC0-1.0"]),
            "name": rnd.choice([text() or "n", "Creative Commons"]),
            "url": text(),
        }
        if rnd.random() < 0.7
        else None,
        "attribution": maybe(text()),
    }
    values = []
    for _ in range(rnd.randint(0, 8)):
        values.append(
            _value(
                rnd.choice(ALL_DURATIONS),
                rnd.choice(ALL_RETURN_PERIODS),
                depth=maybe(rnd.choice([0.1, 35.7, 268.1, 1e-7, 1234.5])),
                intensity_l_s_ha=maybe(rnd.choice([99.2, 0.0, 683.3])),
                uncertainty_percent=maybe(rnd.choice([22.0, 10.0, 25.5])),
            )
        )
    cell = {
        "index_rc": word(),
        "row": rnd.randint(0, 299),
        "column": rnd.randint(0, 299),
        "latitude": rnd.choice([53.55, -12.5, 0.0, 1e-7]),
        "longitude": rnd.choice([10.02, -170.25, 180.0]),
        "corners": [[rnd.choice([53.5, -1.25e-5, 0.0]), rnd.choice([9.98, -170.0, 1e-7])] for _ in range(4)],
    }
    block, answer = _answer(
        values,
        version=word(),
        edition=word(),
        cell=cell,
        warnings=[
            {"code": "some-warning", "message": text(), "parameter": maybe("depth_mm"), "stations": []}
            for _ in range(rnd.randint(0, 3))
        ],
        provider=provider,
        note=text(),
    )
    return block, answer


@pytest.mark.parametrize("seed", range(80))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random terms, versions, cell ids, nulls and warnings, a forged line included: all come back."""
    block, answer = _random_answer(seed)
    for warning in block["warnings"]:
        # a parameter the message says is not written after it: the reader takes the message as it was written
        if warning.get("parameter") and warning["parameter"] in warning["message"]:
            warning["parameter"] = None

    text, read = _round_trip(block, answer)

    # a parameter the message does not say is written after it
    said = [
        (w["code"], w["message"] + (f" [parameter {w['parameter']}]" if w.get("parameter") else ""))
        for w in block["warnings"]
    ]
    assert read["cell"] == answer["cell"]
    assert read["request"] == {"version": block["request"]["version"], "edition": block["request"]["edition"]}
    assert read["copyright"] == block["provider"]["copyright"]
    assert read["source"] == block["provider"]["url"]
    assert read["processing"] == block["processing_note"]
    assert read["warnings"] == said
    assert read["values"] == answer["values"]
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A licence, a credit line, a notice, a note, a warning, a version and a cell id come back as the text they are."""
    word = hostile or "x"
    provider = {
        **copy.deepcopy(PROVIDER),
        "name_english": hostile,
        "attribution": word,
        "copyright": hostile,
        "license": {"spdx_id": None, "name": word, "url": hostile},
        "url": hostile,
    }
    cell = {**HAMBURG_CELL, "index_rc": hostile}
    block, answer = _answer(
        [_value(60, 100)],
        version=hostile,
        edition=hostile,
        cell=cell,
        warnings=[{"code": "some-warning", "message": hostile}],
        provider=provider,
        note=hostile,
    )

    text, read = _round_trip(block, answer)

    assert read["request"] == {"version": hostile, "edition": hostile}
    assert read["cell"] == answer["cell"]
    assert read["copyright"] == hostile
    assert read["attribution"] == word
    assert read["source"] == hostile
    assert read["processing"] == hostile
    assert read["warnings"] == [("some-warning", hostile)]
    parsed = parse(text)
    # every line that starts a structure is the format's: the first line, the header, the heading, the end line
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize(
    "hostile", ["2020 x", "A,B", '"quoted"', "x=y", "tab\there", "#", "é", "a b,c d", "back\\slash"]
)
def test_a_version_or_cell_id_with_a_space_or_a_quote_is_a_json_string_in_its_line(hostile: str) -> None:
    """A word of `request` or `cell` is `key=word`: one that could end a word is quoted, and reads back."""
    block, answer = _answer([_value(60, 100)], version=hostile, cell={**HAMBURG_CELL, "index_rc": hostile})

    text, read = _round_trip(block, answer)

    assert read["request"]["version"] == hostile
    assert read["cell"]["index_rc"] == hostile
    assert text.splitlines() == text.split("\n")[:-1]
