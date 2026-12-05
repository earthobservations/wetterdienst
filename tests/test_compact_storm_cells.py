# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `storm_cells` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.storm_cells` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand in
the shape of the JSON of `/api/storm-cells` (the `metadata` block and `DwdStormCellsResult.to_dict()`), so that every
kind of cell (an outline of several rings, the point of `geometry=centroid`, a null measure, a scan with cells of other
times, a request without `track`) and every hostile text of a provider (an id, a code, a label, a warning, a licence)
comes back as it went in, and no text of the answer makes a line of the format that is not one. What the real parser,
route and tool make of a scan is held in `tests/ui/test_compact_storm_cells.py`.
"""

from __future__ import annotations

import copy
import datetime as dt
import random
from typing import Any

import pytest

from tests.compact_reader import CELL_KEYS, FormatError, parse, storm_cells, warning_parts
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact

PRODUCER = {
    "name": "wetterdienst",
    "version": "0.203.0",
    "repository": "https://github.com/earthobservations/wetterdienst",
    "documentation": "https://wetterdienst.readthedocs.io",
    "doi": "10.5281/zenodo.3960624",
}
SCAN = "2026-07-01T12:00:00.000000+00:00"
BLOCK: dict[str, Any] = {
    "api_version": "1",
    "schema_version": "1",
    "retrieved_at": "2026-12-05T08:31:30.642674+00:00",
    "data_updated_at": "2026-07-01T12:05:10.000000+00:00",
    "provider": {
        "name_local": "Deutscher Wetterdienst",
        "name_english": "German Weather Service",
        "country": "Germany",
        "copyright": "© Deutscher Wetterdienst (DWD), KONRAD3D convective cells",
        "url": "https://opendata.dwd.de/weather/radar/konrad3d",
        "license": {
            "spdx_id": "CC-BY-4.0",
            "name": "Creative Commons Attribution 4.0 International",
            "url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "attribution": "Source: Deutscher Wetterdienst",
    },
    "producer": PRODUCER,
    "processing_note": "Processed by wetterdienst: the cell outlines are closed rings.",
    "request": {
        "provider": "dwd",
        "network": "storm_cells",
        "parameters": [],
        "periods": [],
        "start": None,
        "end": None,
        "stations": None,
    },
    "counts": {"stations": 0, "rows": 0},
    "crs": {"code": "EPSG:4326", "name": "WGS 84", "axis_order": "longitude, latitude", "elevation": "metres"},
    "warnings": [],
}


def _square(latitude: float, longitude: float, half: float = 0.05) -> list[list[float]]:
    """Give a closed ring of GeoJSON, `[longitude, latitude]`, counter-clockwise."""
    ring = [
        [longitude - half, latitude - half],
        [longitude + half, latitude - half],
        [longitude + half, latitude + half],
        [longitude - half, latitude + half],
    ]
    return [*ring, ring[0]]


def _positions(latitude: float, longitude: float, count: int = 2) -> list[dict[str, Any]]:
    return [
        {
            "time": (dt.datetime(2026, 7, 1, 12, tzinfo=dt.UTC) + dt.timedelta(minutes=5 * (step + 1))).isoformat(
                timespec="microseconds"
            ),
            "latitude": round(latitude + 0.05 * (step + 1), 5),
            "longitude": longitude,
            "uncertainty_major_km": 3.0,
            "uncertainty_minor_km": 2.0,
            "uncertainty_angle_degrees": 45.0,
        }
        for step in range(count)
    ]


def _cell(cell_id: str, latitude: float = 50.0, longitude: float = 10.0, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """Give a cell of the JSON, the way `DwdStormCellsResult` writes it: every key, a null for a missing value."""
    return {
        "reference_time": SCAN,
        "cell_id": cell_id,
        "code": f"20260701120000{cell_id}",
        "predecessor_code": None,
        "split_event": False,
        "merge_event": False,
        "first_detection": "2026-07-01T11:45:00.000000+00:00",
        "number_detections": 3,
        "severity": 1,
        "severity_label": "moderate",
        "severity_decimal": 1.2,
        "hail_flag": 0,
        "heavy_rain_flag": 2,
        "gust_flag": 1,
        "centroid_latitude": latitude,
        "centroid_longitude": longitude,
        "cell_speed_kmh": 60.0,
        "direction_degrees": 12.5,
        "covered_area_km2": 30.0,
        "echo_top_msl_m": 9000.0,
        "max_reflectivity_dbz": 58.0,
        "vil_kg_m2": 12.5,
        "max_estimated_gust_kmh": None,
        "heavy_rain_potential_mm": 27.5,
        "geometry": {"type": "Polygon", "coordinates": [_square(latitude, longitude)]},
        "track": _positions(latitude, longitude),
        **fields,
    }


def _answer(*cells: dict[str, Any], scan: str | None = SCAN) -> dict[str, Any]:
    return {"reference_time": scan, "cells": list(cells)}


def _block(count: int, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    block = copy.deepcopy(BLOCK)
    block["counts"]["rows"] = count
    block.update(fields)
    return block


def _time(text: str | None) -> dt.datetime | None:
    return None if text is None else dt.datetime.fromisoformat(text)


def _expected(cell: dict[str, Any], kind: str | None) -> dict[str, Any]:
    """Give a cell of the JSON as the reader gives it back: the times as datetimes, the track always a list."""
    out = {key: cell.get(key) for key in CELL_KEYS}
    for key in ("reference_time", "first_detection"):
        out[key] = _time(out[key])
    out["geometry"] = cell.get("geometry") if kind is not None else None
    out["track"] = [{**position, "time": _time(position["time"])} for position in cell.get("track") or []]
    return out


def _round_trip(block: dict[str, Any], answer: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    text = compact.storm_cells_text(block, answer)
    return text, storm_cells(parse(text))


def _holds(block: dict[str, Any], answer: dict[str, Any], read: dict[str, Any]) -> None:
    """Hold the text read back to the JSON field by field: the block, the scan and every cell with its track."""
    provider = block["provider"]
    assert read["reference_time"] == _time(answer["reference_time"])
    assert read["provider"] == f"{provider['name_english']} (dwd/storm_cells)"
    assert read["attribution"] == (provider["attribution"] or "none stated")
    assert read["source"] == provider["url"]
    assert read["processing"] == block["processing_note"]
    assert read["time"] == "UTC"
    assert read["retrieved"].startswith(_time(block["retrieved_at"]).strftime("%Y-%m-%dT%H:%MZ"))
    assert read["producer"] == f"{PRODUCER['name']} {PRODUCER['version']}, doi {PRODUCER['doi']}"
    assert (read["api_version"], read["schema_version"]) == (block["api_version"], block["schema_version"])
    assert [(code, warning_parts(text)[0]) for code, text in read["warnings"]] == [
        (w["code"], w["message"]) for w in block["warnings"]
    ]
    geometries = {c["geometry"]["type"] for c in answer["cells"] if c.get("geometry")}
    kind = None if not geometries else "centroid" if geometries == {"Point"} else "outline"
    assert read["geometry"] == kind
    assert read["cells"] == [_expected(c, kind) for c in answer["cells"]]
    assert read["rows"] == len(answer["cells"])


# --- the shape ---------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_and_the_tables_in_this_order() -> None:
    """The scan, the cells and their tracks: and the end line counts the cells."""
    answer = _answer(_cell("1"), _cell("2", 52.5, 13.4))
    block = _block(2)

    text, read = _round_trip(block, answer)

    parsed = parse(text)
    assert text.startswith("# wetterdienst-compact/1 storm_cells\n")
    assert [key for key, _ in parsed.header] == [
        "provider",
        "license",
        "attribution",
        "source",
        "processing",
        "time",
        "retrieved",
        "producer",
        "reference_time",
        "geometry",
        "api_version",
        "schema_version",
        "warnings",
    ]
    assert [table.heading for table in parsed.tables] == ["cells", "track"]
    assert parsed.end == "rows=2"
    assert parsed.get("reference_time") == "2026-07-01T12:00Z"
    assert parsed.get("geometry") == "outline"
    _holds(block, answer, read)


def test_a_cell_is_one_row_with_its_id_severity_flags_position_and_measures() -> None:
    """What a model reads about a cell is in its line: the unit is the end of the name of its column."""
    answer = _answer(_cell("40", 48.14, 11.58, severity=3, severity_label="extreme", hail_flag=2))
    block = _block(1)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    row = dict(zip(table.columns, table.rows[0], strict=True))
    assert row["cell_id"] == "40"
    assert (row["severity"], row["severity_label"], row["hail_flag"]) == ("3", "extreme", "2")
    assert (row["centroid_latitude"], row["centroid_longitude"]) == ("48.14", "11.58")
    assert (row["cell_speed_kmh"], row["direction_degrees"], row["covered_area_km2"]) == ("60", "12.5", "30")
    assert (row["echo_top_msl_m"], row["max_reflectivity_dbz"], row["vil_kg_m2"]) == ("9000", "58", "12.5")
    assert row["heavy_rain_potential_mm"] == "27.5"
    # a table of one cell has no attribute: nothing is lifted
    assert table.attributes == []
    assert "max_estimated_gust_kmh" not in table.columns
    _holds(block, answer, read)


def test_the_outline_is_latitude_longitude_pairs_and_the_rings_are_apart() -> None:
    """The JSON has GeoJSON's `[longitude, latitude]`: the text has every position as latitude, then longitude."""
    answer = _answer(_cell("1", 50.0, 10.0))
    block = _block(1)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    outline = table.rows[0][table.columns.index("outline_lat_lon")]
    assert outline == "49.95 9.95;49.95 10.05;50.05 10.05;50.05 9.95;49.95 9.95"
    assert read["cells"][0]["geometry"]["coordinates"][0][0] == [9.95, 49.95]
    _holds(block, answer, read)


def test_an_outline_in_parts_is_a_multipolygon_again() -> None:
    """Rings joined by `|`: one ring is a `Polygon`, several a `MultiPolygon` of one ring each."""
    parts = {
        "type": "MultiPolygon",
        "coordinates": [[_square(50.0, 10.0)], [_square(50.5, 10.5)], [_square(49.0, 8.0)]],
    }
    answer = _answer(_cell("7", geometry=parts), _cell("8"))
    block = _block(2)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    assert table.rows[0][table.columns.index("outline_lat_lon")].count("|") == 2
    assert read["cells"][0]["geometry"]["type"] == "MultiPolygon"
    assert read["cells"][1]["geometry"]["type"] == "Polygon"
    _holds(block, answer, read)


def test_geometry_centroid_has_no_outline_column_and_the_point_is_the_centre_columns() -> None:
    """The point of `geometry=centroid` is the `centroid_longitude` and `centroid_latitude` of the row: not repeated."""
    cells = [_cell(str(i), 50.0 + i, 10.0 + i) for i in range(1, 4)]
    for c in cells:
        c["geometry"] = {"type": "Point", "coordinates": [c["centroid_longitude"], c["centroid_latitude"]]}
    answer = _answer(*cells)
    block = _block(3)

    text, read = _round_trip(block, answer)

    parsed = parse(text)
    assert parsed.get("geometry") == "centroid"
    assert "outline_lat_lon" not in parsed.table("cells").columns
    _holds(block, answer, read)


def test_a_cell_without_a_geometry_has_an_empty_outline() -> None:
    """DWD gave no outline: null in the JSON, an empty cell in the text."""
    answer = _answer(_cell("1", geometry=None), _cell("2"))
    block = _block(2)

    _, read = _round_trip(block, answer)

    assert read["cells"][0]["geometry"] is None
    _holds(block, answer, read)


def test_a_track_is_a_table_of_positions_with_the_id_of_its_cell() -> None:
    """A row for each forecast position, the id of its cell first, the times in UTC: DWD's forecast."""
    answer = _answer(_cell("1", track=_positions(53.55, 10.0, 12)), _cell("2", track=_positions(52.5, 13.4, 3)))
    block = _block(2)

    text, read = _round_trip(block, answer)

    track = parse(text).table("track")
    assert track.columns == [
        "cell_id",
        "time",
        "latitude",
        "longitude",
        "uncertainty_major_km",
        "uncertainty_minor_km",
        "uncertainty_angle_degrees",
    ]
    assert [row[0] for row in track.rows] == ["1"] * 12 + ["2"] * 3
    assert track.rows[0][1] == "2026-07-01T12:05Z"
    _holds(block, answer, read)


def test_a_request_without_a_track_has_no_track_table() -> None:
    """`track=false` leaves the key out of the JSON and the table out of the text."""
    cells = [_cell("1"), _cell("2")]
    for c in cells:
        del c["track"]
    answer = _answer(*cells)
    block = _block(2)

    text, read = _round_trip(block, answer)

    assert [table.heading for table in parse(text).tables] == ["cells"]
    _holds(block, answer, read)


def test_a_cell_with_no_position_has_no_row_in_the_track_and_an_empty_track_is_a_missing_one() -> None:
    """The text does not tell a cell with `track: []` from one with no `track`: neither has a row."""
    answer = _answer(_cell("1", track=[]), _cell("2"))
    block = _block(2)

    text, read = _round_trip(block, answer)

    assert {row[0] for row in parse(text).table("track").rows} == {"2"}
    _holds(block, answer, read)


def test_a_missing_measure_is_a_column_that_is_left_out_and_a_null_is_an_empty_cell() -> None:
    """A measure that is null in every cell is no column; one that is null in some cells is empty there."""
    answer = _answer(
        _cell("1", max_estimated_gust_kmh=None, vil_kg_m2=None),
        _cell("2", max_estimated_gust_kmh=None, vil_kg_m2=14.0),
    )
    block = _block(2)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    assert "max_estimated_gust_kmh" not in table.columns
    assert [row[table.columns.index("vil_kg_m2")] for row in table.rows] == [None, "14"]
    assert read["cells"][0]["max_estimated_gust_kmh"] is None
    _holds(block, answer, read)


def test_what_no_cell_has_a_value_of_is_left_out_but_the_id_and_the_code_stay() -> None:
    """A cell of nothing but nulls is a row of commas, never a blank line (which would end the table)."""
    empty = dict.fromkeys(CELL_KEYS)
    answer = _answer({**empty, "geometry": None})
    block = _block(1)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    assert table.columns == ["cell_id", "code"]
    assert table.rows == [[None, None]]
    assert text.splitlines() == text.split("\n")[:-1]
    assert read["cells"][0]["cell_id"] is None


def test_the_tracking_flags_are_attributes_where_every_cell_has_the_same_and_stay_in_the_row_otherwise() -> None:
    """`split_event` and `merge_event` are false for most cells: said once. Every other column is in every row."""
    same = _answer(_cell("1"), _cell("2"))
    block = _block(2)

    text, read = _round_trip(block, same)

    table = parse(text).table("cells")
    assert table.attribute("split_event") == "false"
    assert table.attribute("merge_event") == "false"
    assert table.attribute("severity") is None
    assert "split_event" not in table.columns
    assert read["cells"][0]["split_event"] is False
    _holds(block, same, read)

    differ = _answer(_cell("1", merge_event=True), _cell("2"))
    text, read = _round_trip(block, differ)

    table = parse(text).table("cells")
    assert table.attribute("merge_event") is None
    assert [row[table.columns.index("merge_event")] for row in table.rows] == ["true", "false"]
    assert table.attribute("split_event") == "false"
    _holds(block, differ, read)


def test_a_table_of_one_cell_lifts_nothing() -> None:
    """As in the other tables, an attribute is for two rows or more."""
    text, _ = _round_trip(_block(1), _answer(_cell("1")))

    table = parse(text).table("cells")
    assert table.attributes == []
    assert "split_event" in table.columns


def test_the_ids_are_text_whatever_they_look_like() -> None:
    """`1`, `007` and `1e3` are cell ids, not numbers: the reader takes the column for a text."""
    answer = _answer(_cell("1"), _cell("007"), _cell("1e3", code="0042", predecessor_code="12"))
    block = _block(3)

    _, read = _round_trip(block, answer)

    assert [c["cell_id"] for c in read["cells"]] == ["1", "007", "1e3"]
    assert read["cells"][2]["predecessor_code"] == "12"
    assert read["cells"][2]["code"] == "0042"
    _holds(block, answer, read)


def test_a_cell_of_another_time_than_the_scan_has_a_reference_time_and_so_has_its_track() -> None:
    """A scan holds several times (`cells` blocks): `reference_time` is a column of both tables, and says which cell."""
    other = "2026-07-01T12:05:00.000000+00:00"
    answer = _answer(_cell("7"), _cell("7", 49.0, 8.0, reference_time=other, code="20260701120500007"))
    block = _block(2)

    text, read = _round_trip(block, answer)

    parsed = parse(text)
    assert parsed.table("cells").columns[0] == "reference_time"
    assert parsed.table("track").columns[:2] == ["cell_id", "reference_time"]
    assert [c["reference_time"] for c in read["cells"]] == [_time(SCAN), _time(other)]
    _holds(block, answer, read)


def test_every_cell_of_the_scans_time_has_no_reference_time_column() -> None:
    """The header says the time of the scan once, and a cell of that time does not repeat it."""
    text, _ = _round_trip(_block(2), _answer(_cell("1"), _cell("2")))

    assert "reference_time" not in parse(text).table("cells").columns
    assert "reference_time" not in parse(text).table("track").columns


def test_an_empty_scan_is_the_header_with_its_time_and_no_table() -> None:
    """No cell: most scans. The text still says which scan it is of, which is what makes it an answer."""
    answer = _answer()
    block = _block(0)

    text, read = _round_trip(block, answer)

    parsed = parse(text)
    assert parsed.tables == []
    assert parsed.get("reference_time") == "2026-07-01T12:00Z"
    assert parsed.get("geometry") is None
    assert parsed.end == "rows=0"
    assert parsed.get("warnings") == "none"
    _holds(block, answer, read)


def test_a_scan_with_no_time_has_no_reference_time_line() -> None:
    """A null `reference_time` is a line that is not there."""
    block = _block(1)

    text, read = _round_trip(block, _answer(_cell("1", reference_time=None), scan=None))

    assert parse(text).get("reference_time") is None
    assert read["reference_time"] is None
    assert read["cells"][0]["reference_time"] is None


def test_times_have_seconds_and_a_fraction_only_where_they_are_not_zero() -> None:
    """The writer's `stamp`: `12:00Z`, `12:00:30Z`, `12:00:30.25Z`."""
    answer = _answer(
        _cell(
            "1",
            first_detection="2026-07-01T11:45:30.250000+00:00",
            track=[{**_positions(50, 10)[0], "time": "2026-07-01T12:05:30.000000+00:00"}],
        )
    )
    block = _block(1)

    text, read = _round_trip(block, answer)

    table = parse(text).table("cells")
    assert table.rows[0][table.columns.index("first_detection")] == "2026-07-01T11:45:30.25Z"
    assert parse(text).table("track").rows[0][1] == "2026-07-01T12:05:30Z"
    _holds(block, answer, read)


def test_a_nan_or_an_infinity_is_null_as_it_is_in_the_json() -> None:
    """The JSON writes none of them; neither does the text."""
    answer = _answer(_cell("1", cell_speed_kmh=float("nan"), echo_top_msl_m=float("inf")))
    block = _block(1)

    text, _ = _round_trip(block, answer)

    table = parse(text).table("cells")
    assert "cell_speed_kmh" not in table.columns
    assert "echo_top_msl_m" not in table.columns
    assert "nan" not in text.lower().split("## cells")[1]


# --- the header -----------------------------------------------------------------------------------------------


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """The warnings of an empty answer are what tells it from a quiet sky."""
    block = _block(
        0,
        warnings=[
            {
                "code": "no-storm-cells-for-place",
                "message": "No storm cell of the scan is over the point 52.5, 13.4. 3 cells of the scan left out.",
            },
            {"code": "scan-stale", "message": "The newest scan is 35 minutes older than the time asked for."},
        ],
    )

    text, read = _round_trip(block, _answer())

    parsed = parse(text)
    assert [code for code, _ in parsed.warnings()] == ["no-storm-cells-for-place", "scan-stale"]
    assert parsed.get("warnings") is None
    assert "\n# warning scan-stale: The newest scan is 35 minutes older than the time asked for.\n" in text
    _holds(block, _answer(), read)


def test_the_header_is_that_of_values_and_the_terms_are_the_providers() -> None:
    """The licence with its URL, the credit line, the source, what wetterdienst did, the clock: as for every tool."""
    text, _ = _round_trip(_block(0), _answer())

    parsed = parse(text)
    assert parsed.get("provider") == "German Weather Service (dwd/storm_cells)"
    assert parsed.get("license") == "CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/"
    assert parsed.get("attribution") == "Source: Deutscher Wetterdienst"
    assert parsed.get("source") == "https://opendata.dwd.de/weather/radar/konrad3d"
    assert parsed.get("retrieved") == "2026-12-05T08:31Z (source updated 2026-07-01T12:05Z)"
    assert parsed.get("time") == "UTC"
    assert parsed.get("window") is None


# --- the reader ------------------------------------------------------------------------------------------------


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """The text of another tool, a geometry it cannot place, a position of a cell that is not there."""
    answer = _answer(_cell("1"))
    text = compact.storm_cells_text(_block(1), answer)
    with pytest.raises(FormatError):
        storm_cells(parse(text.replace("storm_cells\n", "stations\n", 1)))
    with pytest.raises(FormatError):
        storm_cells(parse(text.replace("# geometry: outline", "# geometry: circle", 1)))
    with pytest.raises(FormatError):
        storm_cells(parse(text.replace("\n1,2026-07-01T12:05Z", "\n9,2026-07-01T12:05Z", 1)))


# --- hostile text ----------------------------------------------------------------------------------------------

_TIMES = ["2026-07-01T12:00:00.000000+00:00", "2026-07-01T12:05:00.000000+00:00", "2026-07-01T12:00:30.250000+00:00"]


def _random_answer(seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Make an answer with hostile text in every free field: ids, codes, labels, warnings, licence, credit line."""
    rnd = random.Random(4622_1 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem"])

    def maybe(value: Any) -> Any:  # noqa: ANN401
        return rnd.choice([None, value])

    def number() -> float:
        return rnd.choice([0.0, 1.5, -3.25, 1e-7, 123456.789, 9000.0])

    scan = rnd.choice([*_TIMES, None])
    cells = []
    for index in range(rnd.randint(0, 6)):
        latitude, longitude = rnd.uniform(-80, 80), rnd.uniform(-170, 170)
        kind = rnd.choice(["outline", "multi", "none"])
        rings = [[[round(longitude + i, 4), round(latitude + j, 4)] for i, j in ((0, 0), (1, 0), (1, 1), (0, 0))]]
        if kind == "multi":
            rings.append([[1.5, 2.5], [3.5, 2.5], [3.5, 4.5], [1.5, 2.5]])
        geometry = (
            None
            if kind == "none"
            else {"type": "Polygon", "coordinates": rings}
            if len(rings) == 1
            else {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}
        )
        # a cell that has no time of its own, in a scan that has one, has no key of its own: the JSON can hold what the
        # text cannot tell, so the cells of a scan with a time have one
        when = rnd.choice(_TIMES) if scan is not None else rnd.choice([None, *_TIMES])
        fields = {
            "cell_id": f"{text()}{index}",
            "code": maybe(text()),
            "predecessor_code": maybe(text()),
            "split_event": maybe(rnd.random() < 0.5),
            "merge_event": rnd.choice([False, False, True]),
            "reference_time": when,
            "first_detection": maybe(rnd.choice(_TIMES)),
            "number_detections": maybe(rnd.randint(1, 300)),
            "severity": maybe(rnd.randint(0, 3)),
            "severity_label": maybe(text()),
            "severity_decimal": maybe(number()),
            "hail_flag": maybe(rnd.randint(0, 2)),
            "heavy_rain_flag": maybe(rnd.randint(0, 2)),
            "gust_flag": maybe(rnd.randint(0, 2)),
            "centroid_latitude": maybe(latitude),
            "centroid_longitude": maybe(longitude),
            **{key: maybe(number()) for key in CELL_KEYS[16:]},
            "geometry": geometry,
        }
        track = [
            {
                "time": maybe(rnd.choice(_TIMES)),
                "latitude": maybe(number()),
                "longitude": maybe(number()),
                "uncertainty_major_km": maybe(number()),
                "uncertainty_minor_km": maybe(number()),
                "uncertainty_angle_degrees": maybe(number()),
            }
            for _ in range(rnd.randint(0, 4))
        ]
        cells.append({**fields, **({"track": track} if rnd.random() < 0.85 else {})})
    block = _block(len(cells))
    block["provider"].update(
        {
            "name_english": text() or "n",
            "attribution": maybe(text()),
            "url": text() or "u",
            "license": rnd.choice(
                [None, {"spdx_id": rnd.choice([None, "CC-BY-4.0"]), "name": text() or "n", "url": maybe(text())}]
            ),
        }
    )
    block["processing_note"] = text() or "p"
    block["warnings"] = [{"code": "scan-stale", "message": text() or "w"} for _ in range(rnd.randint(0, 3))]
    return block, _answer(*cells, scan=scan)


@pytest.mark.parametrize("seed", range(120))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random ids, codes, labels, nulls, rings, times, tracks, licences and warnings, a forged line included."""
    block, answer = _random_answer(seed)
    keys = [(c["cell_id"], c["reference_time"] or answer["reference_time"]) for c in answer["cells"]]
    assert len(set(keys)) == len(keys), "the ids of the answer end in their index: no two cells are twins"

    text, read = _round_trip(block, answer)

    _holds(block, answer, read)
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """An id, a code, a label, a licence, a credit line and a warning come back as the text they are."""
    word = hostile or "x"
    answer = _answer(
        _cell(word, code=hostile, predecessor_code=hostile, severity_label=hostile),
        _cell(word + "2", code=hostile, predecessor_code=hostile, severity_label=hostile),
    )
    block = _block(2, warnings=[{"code": "scan-stale", "message": hostile}], processing_note=hostile)
    block["provider"].update(
        {
            "name_english": word,
            "attribution": hostile,
            "url": word,
            "license": {"spdx_id": None, "name": word, "url": hostile},
        }
    )

    text, read = _round_trip(block, answer)

    _holds(block, answer, read)
    parsed = parse(text)
    # every line that starts a structure is the format's: the first line, the header, the headings, the end line
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 2
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]
