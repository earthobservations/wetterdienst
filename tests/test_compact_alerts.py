# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `alerts` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.alerts` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand, in the
shape of the JSON of `/api/alerts` (the `metadata` block and `DwdWeatherAlertResult.to_dict()`), so that every kind of
warning (one with no polygon, a cut one with the areas that match a name, one with translations, one with a text that is
null) and every hostile text of DWD's (an event, a headline, a description with line breaks, an area name, a warning)
comes back as it went in, and no text of the answer makes a line of the format that is not one. What the real core makes
of DWD's messages is held in `tests/ui/test_compact_alerts.py`.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import random
from typing import Any

import pytest

from tests.compact_reader import ALERT_KEYS, FormatError, alerts, id_words, parse
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact

PRODUCER = {
    "name": "wetterdienst",
    "version": "0.203.0",
    "repository": "https://github.com/earthobservations/wetterdienst",
    "documentation": "https://wetterdienst.eobs.org/docs",
    "doi": "10.5281/zenodo.3960624",
}
DESCRIPTION = (
    "There is a risk of wind gusts (level 1 of 4).\nMax. gusts: < 55 km/h; Wind direction: west then north-west; "
    "Increased gusts: near showers and in exposed locations < 70 km/h"
)
INSTRUCTION = (
    "Hazard(s) to expect: light objects flying through the air. \n"
    "Recommendations for what to do: \nSecure loose objects."
)
POLYGON = {
    "type": "MultiPolygon",
    "coordinates": [[[[10.1, 54.3], [10.2, 54.3], [10.2, 54.4], [10.1, 54.3]]]],
}


def _alert(number: int = 1, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """Give a warning as the JSON has it, the way the parser writes it: every key, a null for what the message lacks."""
    return {
        "alert_id": f"2.49.0.0.276.0.DWD.PVW.{number}.ENG",
        "status": "Actual",
        "msg_type": "Alert",
        "category": "Met",
        "event": "wind gusts",
        "event_code": "51",
        "groups": ["WIND"],
        "response_type": "Prepare",
        "urgency": "Immediate",
        "severity": "Minor",
        "certainty": "Likely",
        "effective": "2026-11-11T16:59:00.000000+00:00",
        "onset": "2026-11-12T11:00:00.000000+00:00",
        "expires": "2026-11-12T17:00:00.000000+00:00",
        "sent": "2026-11-11T16:59:00.000000+00:00",
        "headline": "Official WARNING of WIND GUSTS",
        "description": DESCRIPTION,
        "instruction": INSTRUCTION,
        "sender_name": "Deutscher Wetterdienst",
        "web": "https://dwd.de/warnungen",
        "contact": "Deutscher Wetterdienst",
        "area_color": "255 235 59",
        "parameters": [{"name": "gusts", "value": "<55 [km/h]"}, {"name": "wind direction", "value": "west"}],
        "warncell_ids": ["801002000", "801060028"],
        "area_names": ["Stadt Kiel", "Gemeinde Groß Kummerfeld"],
        "geometry": POLYGON,
        "references": None,
        "language": "en",
        "translations": [],
        **fields,
    }


def _block(warnings: list[dict[str, Any]] | None = None, rows: int = 1, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build the `metadata` block of an answer of `alerts`, as `metadata_to_dict` writes it."""
    return {
        "api_version": "1",
        "schema_version": "1",
        "retrieved_at": "2026-12-05T13:58:21.237349+00:00",
        "data_updated_at": "2026-11-12T08:44:00.000000+00:00",
        "provider": {
            "name_local": "Deutscher Wetterdienst",
            "name_english": "German Weather Service",
            "country": "Germany",
            "copyright": "© Deutscher Wetterdienst (DWD), weather warnings (CAP)",
            "url": "https://opendata.dwd.de/weather/alerts/cap",
            "license": {
                "spdx_id": "CC-BY-4.0",
                "name": "Creative Commons Attribution 4.0 International",
                "url": "https://creativecommons.org/licenses/by/4.0/",
            },
            "attribution": "Source: Deutscher Wetterdienst",
        },
        "producer": PRODUCER,
        "processing_note": "Processed by wetterdienst: the provider's data was reshaped into a uniform table.",
        "request": {
            "provider": "dwd",
            "network": "alerts",
            "parameters": [],
            "periods": [],
            "start": None,
            "end": None,
            "stations": None,
        },
        "counts": {"stations": 0, "rows": rows},
        "crs": {"code": "EPSG:4326", "name": "WGS 84", "axis_order": "longitude, latitude"},
        "warnings": warnings or [],
        **fields,
    }


ASKED = {"granularity": "community", "language": "en", "latitude": 54.3233, "longitude": 10.1228, "name": None}


def _answer(*warnings: dict[str, Any], snapshot: str | None = None) -> dict[str, Any]:
    return {"snapshot": snapshot, "alerts": list(warnings)}


def _round_trip(
    block: dict[str, Any], answer: dict[str, Any], asked: dict[str, Any] | None = None
) -> tuple[str, dict[str, Any]]:
    """Write an answer as compact text and read it back."""
    text = compact.alerts_text(block, answer, asked or ASKED)
    return text, alerts(parse(text))


def _minute(text: str) -> str:
    """Give a time of the block as the header writes it: UTC, to the minute."""
    return dt.datetime.fromisoformat(text).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%MZ")


def _time(text: str | None) -> dt.datetime | None:
    return None if text is None else dt.datetime.fromisoformat(text)


def _holds(block: dict[str, Any], answer: dict[str, Any], asked: dict[str, Any], read: dict[str, Any]) -> None:
    """Hold the text read back to the JSON field by field: the block, the request, the warnings and what each has."""
    assert read["asked"] == {
        **{key: asked.get(key) for key in ("granularity", "language", "latitude", "longitude", "name")},
        "timestamp": _time(asked.get("timestamp")),
    }
    assert read["snapshot"] == _time(answer["snapshot"])
    assert read["processing"] == block["processing_note"]
    assert read["retrieved"] == _minute(block["retrieved_at"])
    assert read["source_updated"] == (_minute(block["data_updated_at"]) if block.get("data_updated_at") else None)
    assert read["producer"] == {key: block["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (block["api_version"], block["schema_version"])
    assert read["warnings"] == [(w["code"], w["message"]) for w in block["warnings"]]
    assert read["rows"] == len(answer["alerts"])
    assert len(read["alerts"]) == len(answer["alerts"])
    for got, want in zip(read["alerts"], answer["alerts"], strict=True):
        for key in ALERT_KEYS:
            if key in ("effective", "onset", "expires", "sent"):
                assert got[key] == _time(want[key]), key
            else:
                assert got[key] == want[key], key
        for key in ("warncell_ids", "area_names", "parameters", "translations", "geometry"):
            assert got[key] == want[key], key


# --- the shape ---------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_the_warnings_and_the_tables_of_what_each_has() -> None:
    """The header, the warnings, then areas, parameters and polygon of warning 1; the end line counts warnings."""
    answer = _answer(_alert())
    text = compact.alerts_text(_block(), answer, ASKED)

    lines = text.split("\n")
    assert lines[0] == "# wetterdienst-compact/1 alerts"
    headings = [line for line in lines if line.startswith("## ")]
    assert headings == [
        "## alerts",
        "## area_names alert=1",
        "## warncell_ids alert=1",
        "## parameters alert=1",
        "## geometry alert=1",
    ]
    assert lines[-2] == "# end rows=1"
    assert text.endswith("\n")
    parsed = parse(text)
    assert [key for key, _ in parsed.header] == [
        "provider",
        "license",
        "attribution",
        "source",
        "processing",
        "time",
        "retrieved",
        "producer",
        "api_version",
        "schema_version",
        "request",
        "snapshot",
        "warnings",
    ]
    assert parsed.get("time") == "UTC"
    assert parsed.get("provider") == "German Weather Service (dwd/alerts)"
    assert parsed.get("retrieved") == "2026-12-05T13:58Z (source updated 2026-11-12T08:44Z)"
    assert parsed.get("request") == "granularity=community language=en latitude=54.3233 longitude=10.1228"
    assert parsed.get("snapshot") == "latest"


def test_what_a_model_reads_of_a_warning_is_a_cell_of_its_row() -> None:
    """The event, how bad, how soon, how sure, the times, the three texts and the status are in the row."""
    text = compact.alerts_text(_block(), _answer(_alert(), _alert(2, severity="Severe", event="frost")), ASKED)

    table = parse(text).table("alerts")
    for column in ("event", "severity", "urgency", "certainty", "status", "onset", "expires", "sent"):
        assert column in table.columns
    for column in ("headline", "description", "instruction"):
        assert column in table.columns
    rows = [dict(zip(table.columns, row, strict=True)) for row in table.rows]
    assert [row["event"] for row in rows] == ["wind gusts", "frost"]
    assert [row["severity"] for row in rows] == ["Minor", "Severe"]
    assert rows[0]["onset"] == "2026-11-12T11:00Z"
    assert rows[0]["expires"] == "2026-11-12T17:00Z"
    assert rows[0]["sent"] == "2026-11-11T16:59Z"
    assert rows[0]["description"] == DESCRIPTION
    assert rows[0]["instruction"] == INSTRUCTION


def test_the_long_texts_are_json_strings_in_one_line_each() -> None:
    """A description with line breaks is one cell of one line, escaped as a JSON string."""
    text = compact.alerts_text(_block(), _answer(_alert()), ASKED)

    (line,) = [line for line in text.split("\n") if "There is a risk of wind gusts" in line]
    assert "\\n" in line
    assert line.count("\n") == 0
    assert text.splitlines() == text.split("\n")[:-1]


def test_what_every_row_shares_is_an_attribute_and_the_columns_a_reader_needs_stay_in_every_row() -> None:
    """Two warnings of one sender and language say them once; the event, severity and times stay in the rows."""
    text = compact.alerts_text(_block(rows=2), _answer(_alert(), _alert(2)), ASKED)

    table = parse(text).table("alerts")
    lifted = dict(table.attributes)
    assert lifted["sender_name"] == "Deutscher Wetterdienst"
    assert lifted["language"] == "en"
    assert lifted["contact"] == "Deutscher Wetterdienst"
    assert lifted["category"] == "Met"
    for column in ("event", "severity", "urgency", "certainty", "status", "onset", "expires", "sent", "alert_id"):
        assert column in table.columns, column
        assert column not in lifted
    # a single warning has nothing to lift: its row holds all of it
    single = parse(compact.alerts_text(_block(), _answer(_alert()), ASKED)).table("alerts")
    assert single.attributes == []
    assert "sender_name" in single.columns


def test_a_column_that_is_null_in_every_row_is_left_out_and_reads_back_as_null() -> None:
    """`references` is null in DWD's full snapshots: no column, and a reader finds null."""
    block, answer = _block(), _answer(_alert())
    text, read = _round_trip(block, answer)

    assert "references" not in parse(text).table("alerts").columns
    assert read["alerts"][0]["references"] is None
    _holds(block, answer, ASKED, read)


def test_a_warning_with_no_polygon_has_no_geometry_table() -> None:
    """A warning for the sea is given by its areas alone."""
    block, answer = _block(), _answer(_alert(geometry=None))
    text, read = _round_trip(block, answer)

    assert "## geometry" not in text
    assert read["alerts"][0]["geometry"] is None
    _holds(block, answer, ASKED, read)


def test_the_polygon_is_one_cell_of_geojson_text_with_its_crs_in_the_table() -> None:
    """Coordinates as GeoJSON has them: the text of the JSON, longitude first, said so by the table."""
    text = compact.alerts_text(_block(), _answer(_alert()), ASKED)

    table = parse(text).table("geometry alert=1")
    assert table.attribute("format") == compact.GEOMETRY_NOTE
    assert "EPSG:4326" in compact.GEOMETRY_NOTE
    assert json.loads(table.rows[0][0] or "") == POLYGON


def test_the_names_and_the_warn_cells_of_the_areas_are_two_tables_of_their_own() -> None:
    """A cut answer has the areas that match: names alone for a name, cells alone for an id."""
    by_name = _alert(warncell_ids=[], area_names=["Stadt Kiel"], geometry=None)
    by_cell = _alert(2, warncell_ids=["801002000"], area_names=[], geometry=None)
    block, answer = _block(rows=2), _answer(by_name, by_cell)
    text, read = _round_trip(block, answer)

    assert parse(text).table("area_names alert=1").rows == [["Stadt Kiel"]]
    assert parse(text).table("warncell_ids alert=2").rows == [["801002000"]]
    assert "warncell_ids alert=1" not in text
    assert "area_names alert=2" not in text
    _holds(block, answer, ASKED, read)


def test_lists_of_areas_of_unequal_length_are_not_paired() -> None:
    """The parser does not pair them (an area with two warn cells, or one with no name): no row holds a pair."""
    alert = _alert(warncell_ids=["1", "2", "3", "4"], area_names=["Zwei Zellen", "Stadt B"], geometry=None)
    block, answer = _block(), _answer(alert)
    text, read = _round_trip(block, answer)

    assert parse(text).table("warncell_ids alert=1").columns == ["warncell_id"]
    assert parse(text).table("area_names alert=1").columns == ["area_name"]
    assert len(parse(text).table("warncell_ids alert=1").rows) == 4
    assert len(parse(text).table("area_names alert=1").rows) == 2
    assert read["alerts"][0]["warncell_ids"] == ["1", "2", "3", "4"]
    assert read["alerts"][0]["area_names"] == ["Zwei Zellen", "Stadt B"]
    _holds(block, answer, ASKED, read)


def test_a_warning_with_no_area_has_no_area_tables() -> None:
    """A warning with no area has no area table and reads back with two empty lists."""
    block, answer = _block(), _answer(_alert(warncell_ids=[], area_names=[]))
    text, read = _round_trip(block, answer)

    assert "## area_names" not in text
    assert "## warncell_ids" not in text
    assert read["alerts"][0]["warncell_ids"] == [] == read["alerts"][0]["area_names"]
    _holds(block, answer, ASKED, read)


def test_the_parameters_keep_a_name_that_repeats_in_their_order() -> None:
    """DWD's `parameters` is a list because a name may repeat."""
    parameters = [
        {"name": "wind direction", "value": "west"},
        {"name": "wind direction", "value": "north-west"},
        {"name": "gusts", "value": "<55 [km/h]"},
    ]
    block, answer = _block(), _answer(_alert(parameters=parameters))
    _, read = _round_trip(block, answer)

    assert read["alerts"][0]["parameters"] == parameters
    _holds(block, answer, ASKED, read)


def test_a_translation_is_written_whole_and_the_json_that_leaves_a_text_out_is_read_back() -> None:
    """The four texts of each further language; where the JSON has none for a field it is the first block's."""
    translations = [
        {"language": "en", "event": "wind gusts", "headline": "WARNING of GUSTS", "description": "en text"},
        {"language": "fr", "event": "rafales", "instruction": None},
    ]
    alert = _alert(
        event="Windböen", headline="WARNUNG", description="de", instruction="de-i", translations=translations
    )
    block, answer = _block(), _answer(alert)
    text, read = _round_trip(block, answer)

    table = parse(text).table("translations alert=1")
    assert table.columns[:5] == ["language", "event", "headline", "description", "instruction"]
    rows = {row[0]: dict(zip(table.columns, row, strict=True)) for row in table.rows}
    # `en` has no `instruction` in the JSON, so the first block's is written; `fr` has it null
    assert rows["en"]["instruction"] == "de-i"
    assert rows["fr"]["instruction"] is None
    assert read["alerts"][0]["translations"] == translations
    _holds(block, answer, ASKED, read)


def test_a_field_besides_the_four_texts_that_a_translation_has_is_a_column_of_its_own() -> None:
    """A field of a translation beyond the four texts is a column, empty where the translation lacks it."""
    alert = _alert(translations=[{"language": "en", "event": "x", "area_color": "1 2 3"}, {"language": "fr"}])
    block, answer = _block(), _answer(alert)
    text, read = _round_trip(block, answer)

    assert "area_color" in parse(text).table("translations alert=1").columns
    _holds(block, answer, ASKED, read)


def test_the_parameters_of_a_translation_are_written_where_it_has_them() -> None:
    """The Russian text of a unit differs, so that translation has the `parameters`: they are not dropped (GH-5428)."""
    parameters = [{"name": "hail", "value": "<2 [см]"}]
    alert = _alert(translations=[{"language": "en", "event": "x"}, {"language": "ru", "parameters": parameters}])
    block, answer = _block(), _answer(alert)
    text, _ = _round_trip(block, answer)

    table = parse(text).table("translations alert=1")
    column = table.columns.index("parameters")
    assert [row[column] for row in table.rows] == [None, '[{"name":"hail","value":"<2 [см]"}]']


def test_the_request_says_a_point_and_a_name_as_the_call_gives_them() -> None:
    """Granularity and language always, the point and the name where the request had them; a name may need quotes."""
    block, answer = _block(), _answer(_alert())

    text, read = _round_trip(
        block, answer, {**ASKED, "latitude": None, "longitude": None, "name": "Wentorf bei Hamburg"}
    )

    assert parse(text).get("request") == 'granularity=community language=en name="Wentorf bei Hamburg"'
    assert read["asked"]["name"] == "Wentorf bei Hamburg"
    assert read["asked"]["latitude"] is None
    text, read = _round_trip(block, answer, {"granularity": "district", "language": "mul"})
    assert parse(text).get("request") == "granularity=district language=mul"


def test_the_request_says_the_timestamp_the_call_gave() -> None:
    """A `timestamp` is a word of the request line, in UTC, and reads back."""
    block, answer = _block(), _answer(_alert(), snapshot="2026-11-12T08:40:00+00:00")
    asked = {**ASKED, "timestamp": "2026-11-12T09:41:30+01:00"}

    text, read = _round_trip(block, answer, asked)

    assert parse(text).get("request") == (
        "granularity=community language=en timestamp=2026-11-12T08:41:30Z latitude=54.3233 longitude=10.1228"
    )
    _holds(block, answer, asked, read)


def test_the_snapshot_is_the_time_dwd_produced_it_or_latest() -> None:
    """The snapshot line is the production time of the snapshot, or `latest` for the newest."""
    block = _block()
    text, read = _round_trip(block, _answer(_alert(), snapshot="2026-11-12T08:40:00+00:00"))

    assert parse(text).get("snapshot") == "2026-11-12T08:40Z"
    assert read["snapshot"] == dt.datetime(2026, 11, 12, 8, 40, tzinfo=dt.UTC)


def test_a_time_has_seconds_only_where_there_are_some() -> None:
    """A time is to the minute, with seconds and a fraction only where there are some."""
    alert = _alert(sent="2026-11-11T16:59:30.500000+00:00", onset="2026-11-12T11:00:00+00:00")
    block, answer = _block(), _answer(alert)
    text, read = _round_trip(block, answer)

    row = dict(zip(parse(text).table("alerts").columns, parse(text).table("alerts").rows[0], strict=True))
    assert row["sent"] == "2026-11-11T16:59:30.5Z"
    assert row["onset"] == "2026-11-12T11:00Z"
    _holds(block, answer, ASKED, read)


def test_a_time_in_another_zone_is_written_in_utc() -> None:
    """A time that has an offset is written in UTC."""
    alert = _alert(onset="2026-11-12T12:00:00+01:00")
    block, answer = _block(), _answer(alert)
    _, read = _round_trip(block, answer)

    assert read["alerts"][0]["onset"] == dt.datetime(2026, 11, 12, 11, 0, tzinfo=dt.UTC)


def test_an_answer_with_no_warning_is_the_header_and_the_end_line() -> None:
    """No warning is an answer: the header with the `no-alerts-for-place` warning, no table, `# end rows=0`."""
    warning = {"code": "no-alerts-for-place", "message": "No warning of the snapshot is for the point 54.3, 10.1."}
    block, answer = _block([warning], rows=0), _answer()
    text, read = _round_trip(block, answer)

    assert "## " not in text
    # the `retrieved` and `snapshot` times have their zone, whatever the table holds
    assert parse(text).get("time") == "UTC"
    assert text.endswith("\n# end rows=0\n")
    assert read["warnings"] == [("no-alerts-for-place", warning["message"])]
    _holds(block, answer, ASKED, read)


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """`answer-truncated` and `no-area-matched` are warnings of the answer like any other: one line each."""
    warnings = [
        {
            "code": "no-area-matched",
            "message": "No area of any warning in force is named 'Munich', so the name matched",
        },
        {
            "code": "answer-truncated",
            "message": "Cut to the budget: the polygon is left out.\nAsk for a smaller place.",
        },
    ]
    block, answer = _block(warnings, rows=0), _answer()
    text, read = _round_trip(block, answer)

    assert [line.split(":")[0] for line in text.split("\n") if line.startswith("# warning ")] == [
        "# warning no-area-matched",
        "# warning answer-truncated",
    ]
    _holds(block, answer, ASKED, read)


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """The text of another tool, a table of a warning that is not there, a word of the request it cannot place."""
    block, answer = _block(), _answer(_alert())
    text = compact.alerts_text(block, answer, ASKED)
    with pytest.raises(FormatError):
        alerts(parse(text.replace("alerts\n", "stations\n", 1)))
    with pytest.raises(FormatError):
        alerts(parse(text.replace("## area_names alert=1", "## area_names alert=7", 1)))
    with pytest.raises(FormatError):
        alerts(parse(text.replace("language=en", "language=en color=red", 1)))
    with pytest.raises(FormatError):
        id_words("name=a name=b")


# --- hostile text ----------------------------------------------------------------------------------------------


def _random_answer(seed: int) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Make an answer with hostile text in every free field: the texts of a warning, its areas, parameters, warnings."""
    rnd = random.Random(4622_1 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem", "Windböen\nline two"])

    def word() -> str:
        # a word of a closed set, joined by `|` where a cell lists several (`groups`)
        return rnd.choice([item for item in NASTY if item and "|" not in item] + ["WIND", "FROST"])

    def maybe(value: Any) -> Any:  # noqa: ANN401
        return rnd.choice([None, value])

    def moment() -> str:
        base = dt.datetime(2026, 11, rnd.randint(1, 28), rnd.randint(0, 23), rnd.randint(0, 59), tzinfo=dt.UTC)
        if rnd.random() < 0.3:
            base = base.replace(second=rnd.randint(1, 59), microsecond=rnd.choice([0, 500000, 123456]))
        return base.astimezone(dt.timezone(dt.timedelta(hours=rnd.choice([0, 1, -5])))).isoformat()

    warnings = []
    for number in range(rnd.randint(0, 5)):
        translations = [
            {"language": word(), **{key: maybe(text()) for key in rnd.sample(["event", "headline", "description"], 2)}}
            for _ in range(rnd.randint(0, 3))
        ]
        warnings.append(
            _alert(
                number,
                alert_id=maybe(text() or "x"),
                status=maybe(text()),
                msg_type=maybe(text()),
                category=maybe(text()),
                event=maybe(text()),
                event_code=maybe(rnd.choice(["51", "5", text()])),
                groups=[word() for _ in range(rnd.randint(0, 3))],
                response_type=maybe(text()),
                urgency=maybe(text()),
                severity=maybe(rnd.choice(["Minor", "Severe", text()])),
                certainty=maybe(text()),
                effective=maybe(moment()),
                onset=maybe(moment()),
                expires=maybe(moment()),
                sent=maybe(moment()),
                headline=maybe(text()),
                description=maybe(text()),
                instruction=maybe(text()),
                sender_name=maybe(text()),
                web=maybe(text()),
                contact=maybe(text()),
                area_color=maybe(text()),
                references=maybe(text()),
                language=maybe(text()),
                parameters=[{"name": maybe(text()), "value": maybe(text())} for _ in range(rnd.randint(0, 4))],
                warncell_ids=[text() for _ in range(rnd.randint(0, 5))],
                area_names=[text() for _ in range(rnd.randint(0, 5))],
                geometry=maybe(POLYGON),
                translations=translations,
            )
        )
    block = _block(
        [{"code": "answer-truncated", "message": text()} for _ in range(rnd.randint(0, 3))],
        rows=len(warnings),
    )
    block["processing_note"] = text()
    block["provider"]["attribution"] = maybe(text())
    asked = {
        "granularity": rnd.choice(["community", "district"]),
        "language": rnd.choice(["en", "de", "mul"]),
        "latitude": maybe(54.3233),
        "longitude": 10.1228,
        "name": maybe(text() or "x"),
        "timestamp": maybe("2026-11-12T09:41:30+01:00"),
    }
    if asked["latitude"] is None:
        asked["longitude"] = None
    return block, _answer(*warnings, snapshot=maybe("2026-11-12T08:40:00+00:00")), asked


@pytest.mark.parametrize("seed", range(120))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random warnings, nulls, areas, parameters, translations and warnings, a forged line included: all come back."""
    block, answer, asked = _random_answer(seed)
    # the text holds a translation as the parser makes it (a text that is the first block's is left out of the JSON), so
    # a translation whose text equals the warning's own is not what the parser writes
    for alert in answer["alerts"]:
        alert["translations"] = [
            {key: value for key, value in t.items() if key == "language" or value != alert.get(key)}
            for t in alert["translations"]
        ]

    text, read = _round_trip(block, answer, asked)

    _holds(block, answer, asked, read)
    assert text.splitlines() == text.split("\n")[:-1]
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """An event, a headline, a description, an area, a parameter, a name and a warning come back as written."""
    word = hostile or "x"
    alert = _alert(
        event=hostile,
        headline=hostile,
        description=hostile,
        instruction=hostile,
        area_color=hostile,
        area_names=[hostile],
        warncell_ids=[hostile],
        parameters=[{"name": hostile, "value": hostile}],
        translations=[{"language": word, "event": hostile + "?", "description": hostile + "!"}],
    )
    block = _block([{"code": "answer-truncated", "message": hostile}])
    block["processing_note"] = hostile
    asked = {**ASKED, "name": word}

    text, read = _round_trip(block, _answer(alert), asked)

    _holds(block, _answer(alert), asked, read)
    parsed = parse(text)
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    headings = [line for line in structural(text) if line.startswith("## ")]
    assert headings == [
        "## alerts",
        "## area_names alert=1",
        "## warncell_ids alert=1",
        "## parameters alert=1",
        "## translations alert=1",
        "## geometry alert=1",
    ]
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]


def test_the_answer_a_test_holds_is_not_changed_by_the_writer() -> None:
    """The writer reads the dicts it is given and changes none of them."""
    block, answer = _block(), _answer(_alert(translations=[{"language": "fr", "event": "x"}]))
    before = copy.deepcopy((block, answer))

    compact.alerts_text(block, answer, ASKED)

    assert (block, answer) == before
