# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `interpolate` and `summarize` (GH-4513): what its writer makes of an estimate, read back.

`tests/compact_reader.estimate` is written from the grammar of `docs/usage/compact.md` and shares no code with
`wetterdienst.io.compact`. Every case is written by the writer and read by that reader: each field of the JSON of the
estimate (the readings with their distance and stations, the stations with their distance and elevation difference, the
elevation, the header) must come back, the basis of a reading is its column's default or the period it is in, and no
text of the answer (a station's name, its id, a warning, a licence) may make a line of the format that is not one.
"""

from __future__ import annotations

import copy
import datetime as dt
import random
from typing import Any

import polars as pl
import pytest

from tests.compact_reader import (
    FormatError,
    basis_of,
    estimate,
    estimate_differences,
    parse,
)
from tests.test_compact import BLOCK, NASTY, STATION, day, hour, parameter, structural
from wetterdienst.io import compact

UTC = dt.UTC

INTERPOLATED_SCHEMA = {
    "station_id": pl.String,
    "resolution": pl.String,
    "dataset": pl.String,
    "parameter": pl.String,
    "timestamp": pl.Datetime("us", "UTC"),
    "value": pl.Float64,
    "distance_mean": pl.Float64,
    "taken_station_ids": pl.List(pl.String),
}
SUMMARIZED_SCHEMA = {
    "station_id": pl.String,
    "resolution": pl.String,
    "dataset": pl.String,
    "parameter": pl.String,
    "timestamp": pl.Datetime("us", "UTC"),
    "value": pl.Float64,
    "distance": pl.Float64,
    "taken_station_id": pl.String,
}
POINT = "edf27153"
LATLON = (51.1, 13.8)

#: the stations of an estimate as the JSON lists them: the station and where it stands against the point
NEAR = {**STATION, "station_id": "01048", "name": "Dresden-Klotzsche", "distance": 5.83, "elevation_difference": None}
FAR = {**STATION, "station_id": "04411", "name": "Schmücke", "distance": 21.5, "elevation_difference": None}


def block_of(*, elevation: float | None = None, corrected: list[str] | None = None) -> dict[str, Any]:
    """Give the block of the metadata of an estimate as its JSON has it: that of values, and the elevation."""
    block = copy.deepcopy(BLOCK)
    block["request"] = {**block["request"], "elevation": elevation, "elevation_corrected": corrected or []}
    return block


def frame_of(tool: str, rows: list[tuple[Any, ...]]) -> pl.DataFrame:
    """Build the frame of an estimate: rows `(resolution, dataset, parameter, timestamp, value, distance, taken)`."""
    schema = INTERPOLATED_SCHEMA if tool == "interpolate" else SUMMARIZED_SCHEMA
    return pl.DataFrame([(POINT, *row) for row in rows], schema=schema, orient="row")


def write(
    tool: str,
    rows: list[tuple[Any, ...]],
    parameters: list[dict[str, str]],
    *,
    block: dict[str, Any] | None = None,
    stations: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
) -> str:
    """Write the rows of an estimate as compact text: the block says how many rows there are."""
    block = copy.deepcopy(block or block_of())
    block["counts"]["rows"] = len(rows)
    return compact.estimate_text(
        block,
        frame_of(tool, rows),
        [NEAR] if stations is None else stations,
        parameters,
        tool=tool,
        latlon=LATLON,
        settings=settings,
    )


def json_rows(tool: str, rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    """Give the rows as the JSON of the answer has them."""
    out = []
    for resolution, dataset, name, moment, value, distance, taken in rows:
        row = {
            "station_id": POINT,
            "resolution": resolution,
            "dataset": dataset,
            "parameter": name,
            "timestamp": moment.isoformat(),
            "value": value,
        }
        if tool == "interpolate":
            row |= {"distance_mean": distance, "taken_station_ids": taken}
        else:
            row |= {"distance": distance, "taken_station_id": taken}
        out.append(row)
    return out


def round_trip(tool: str, rows: list[tuple[Any, ...]], parameters: list[dict[str, str]], **kwargs: Any) -> Any:  # noqa: ANN401
    """Write an estimate, read it back and hold every reading to the row it came from."""
    text = write(tool, rows, parameters, **kwargs)
    parsed = parse(text)
    read = estimate(parsed)
    assert estimate_differences(read, json_rows(tool, rows), tool) == []
    assert parsed.end == f"rows={len(rows)}"
    return parsed, read, text


def daily(name: str, count: int, taken: Any, distance: float = 11.91, dataset: str = "d") -> list[tuple[Any, ...]]:  # noqa: ANN401
    """Give `count` daily rows of one parameter, each made from the same stations."""
    return [("daily", dataset, name, day(i), 10.0 + i / 10, distance, taken) for i in range(count)]


# --- the answer: header, point, stations, tables of values with a basis ---------------------------------------------


def test_an_interpolation_is_a_header_with_the_point_the_stations_with_their_distance_and_a_table_of_values() -> None:
    """The cases of the design: the point asked, the stations used and where they stand, the unit in the column line."""
    rows = daily("a", 3, ["01048", "04411"])

    parsed, read, text = round_trip("interpolate", rows, [parameter("a", dataset="d")], stations=[NEAR, FAR])

    assert text.startswith("# wetterdienst-compact/1 interpolate\n")
    assert parsed.get("point") == "latitude=51.1 longitude=13.8"
    assert parsed.get("elevation_corrected") is None
    assert parsed.get("basis_format") == compact.BASIS_FORMAT["interpolate"]
    assert parsed.get("provider") == "German Weather Service (dwd/observation)"
    assert parsed.get("warnings") == "none"
    assert [t.heading for t in parsed.tables] == ["stations", f"values daily/d point={POINT}"]
    stations = parsed.table("stations")
    assert stations.columns == [
        "station_id",
        "name",
        "latitude",
        "longitude",
        "elevation_m",
        "region",
        "wmo_id",
        "distance_km",
    ]
    assert [row[0] for row in stations.rows] == ["01048", "04411"]
    assert [s["distance"] for s in read["stations"]] == [5.83, 21.5]
    table = parsed.table("values")
    assert table.columns == ["timestamp", "a(°C)"]
    assert table.attribute("basis") == "11.91@01048+04411 (all rows)"
    assert [row[0] for row in table.rows] == ["2026-11-01", "2026-11-02", "2026-11-03"]
    assert read["point"] == {"latitude": 51.1, "longitude": 13.8, "elevation": None}


def test_the_column_line_of_an_estimate_has_the_symbol_of_the_unit() -> None:
    """The unit's name is in the answer's `unit`; the heading is written with its symbol (GH-4893)."""
    rows = daily("a", 3, ["01048", "04411"])
    metadata = [{**parameter("a", dataset="d", unit="degree_celsius"), "unit_symbol": "°C"}]

    parsed, _, text = round_trip("interpolate", rows, metadata, stations=[NEAR, FAR])

    assert parsed.table("values").columns == ["timestamp", "a(°C)"]
    assert "degree_celsius" not in text


def test_a_summary_names_the_station_each_reading_was_taken_from() -> None:
    """A summary takes each reading from one station, which may differ from day to day: the default and the periods."""
    rows = [
        ("daily", "d", "a", day(0), 1.0, 5.83, "01048"),
        ("daily", "d", "a", day(1), 2.0, 5.83, "01048"),
        ("daily", "d", "a", day(2), 3.0, 21.5, "04411"),
        ("daily", "d", "a", day(3), 4.0, 21.5, "04411"),
        ("daily", "d", "a", day(4), 5.0, 5.83, "01048"),
        ("daily", "d", "a", day(5), 6.0, 5.83, "01048"),
    ]

    parsed, read, text = round_trip("summarize", rows, [parameter("a", dataset="d")], stations=[NEAR, FAR])

    table = parsed.table("values")
    assert table.attribute("basis") == "5.83@01048 (periods that differ are listed after the table)"
    exceptions = parsed.table("basis")
    assert exceptions.heading == f"basis daily/d point={POINT} (exceptions)"
    assert exceptions.columns == ["columns", "from", "to", "basis"]
    assert exceptions.rows == [["all", "2026-11-03", "2026-11-04", "21.5@04411"]]
    assert [read["readings"][(POINT, "daily", "d", "a", day(i))]["taken"] for i in range(6)] == [
        "01048",
        "01048",
        "04411",
        "04411",
        "01048",
        "01048",
    ]
    assert "basis_format: " + compact.BASIS_FORMAT["summarize"] in text


def test_two_parameters_that_differ_on_the_same_days_share_the_period() -> None:
    """A period is written once for the columns that have it, as the periods of flags are."""
    rows = [
        ("daily", "d", name, day(i), float(i), 5.83 if i != 2 else 21.5, "01048" if i != 2 else "04411")
        for name in ("a", "b")
        for i in range(4)
    ]

    parsed, _, _ = round_trip("summarize", rows, [parameter("a", dataset="d"), parameter("b", dataset="d")])

    assert parsed.table("basis").rows == [["all", "2026-11-03", "2026-11-03", "21.5@04411"]]
    assert parsed.table("values").columns == ["timestamp", "a(°C)", "b(°C)"]


def test_parameters_with_other_stations_than_each_other_list_theirs_by_column() -> None:
    """Where the columns have different defaults the table says each column's, as `flags_by_column` does."""
    rows = daily("a", 3, ["01048"]) + daily("b", 3, ["04411"], distance=21.5)

    parsed, _, _ = round_trip("interpolate", rows, [parameter("a", dataset="d"), parameter("b", dataset="d")])

    assert parsed.table("values").attribute("basis_by_column") == "a=11.91@01048, b=21.5@04411 (all rows)"
    assert not [t for t in parsed.tables if t.heading.startswith("basis ")]


def test_a_gap_does_not_end_a_period_and_a_reading_with_the_default_does() -> None:
    """A day without a reading is no row; the period runs over it. A reading with the default basis ends the period."""
    other = ["04411"]
    base = ["01048"]
    steps = [(0, base), (1, base), (2, other), (4, other), (5, base), (6, other)]
    rows = [("daily", "d", "a", day(i), float(i), 11.91, taken) for i, taken in steps]

    parsed, read, _ = round_trip("interpolate", rows, [parameter("a", dataset="d")])

    assert parsed.table("basis").rows == [
        ["all", "2026-11-03", "2026-11-05", "11.91@04411"],
        ["all", "2026-11-07", "2026-11-07", "11.91@04411"],
    ]
    # day 4 (index 3) has no reading: it has no row either, and the period runs over it
    assert (POINT, "daily", "d", "a", day(3)) not in read["readings"]


def test_a_reading_with_no_value_keeps_that_it_had_no_station() -> None:
    """The estimate had no station to make a null reading from: its basis is none, and it reads back as that."""
    rows = [
        ("daily", "d", "a", day(0), 1.0, 11.91, ["01048"]),
        ("daily", "d", "a", day(1), None, None, []),
        ("daily", "d", "a", day(2), 3.0, 11.91, ["01048"]),
        ("daily", "d", "b", day(0), 7.0, 11.91, ["01048"]),
    ]
    summary = [
        ("daily", "d", "a", day(0), 1.0, 5.83, "01048"),
        ("daily", "d", "a", day(1), None, None, None),
        ("daily", "d", "a", day(2), 3.0, 5.83, "01048"),
    ]

    parsed, read, _ = round_trip("interpolate", rows, [parameter("a", dataset="d"), parameter("b", dataset="d")])
    _, summed, _ = round_trip("summarize", summary, [parameter("a", dataset="d")])

    assert read["readings"][(POINT, "daily", "d", "a", day(1))] == {"value": None, "distance": None, "taken": []}
    assert summed["readings"][(POINT, "daily", "d", "a", day(1))] == {"value": None, "distance": None, "taken": None}
    assert parsed.end == "rows=4"


def test_two_datasets_are_two_tables_of_the_point_each_with_its_own_basis() -> None:
    """A dataset a station lacks a parameter in is read from other stations: its table says so."""
    rows = daily("a", 2, ["01048"], dataset="kl") + daily("p", 2, ["04411"], distance=21.5, dataset="more")

    parsed, read, _ = round_trip(
        "interpolate",
        rows,
        [parameter("a", dataset="kl"), parameter("p", dataset="more", unit="mm")],
        stations=[NEAR, FAR],
    )

    assert [t.heading for t in parsed.tables if t.heading.startswith("values")] == [
        f"values daily/kl point={POINT}",
        f"values daily/more point={POINT}",
    ]
    assert parsed.table("values daily/more").columns == ["timestamp", "p(mm)"]
    assert read["readings"][(POINT, "daily", "more", "p", day(0))]["taken"] == ["04411"]


def test_an_hourly_estimate_keeps_its_times_and_a_daily_one_has_dates() -> None:
    """The timestamps are written as `values` writes them: a date for whole days, the time of an hourly row."""
    rows = [("hourly", "air", "a", hour(i), float(i), 11.91, ["01048"]) for i in range(3)]

    parsed, _, _ = round_trip("interpolate", rows, [parameter("a", "hourly", "air")])

    assert [row[0] for row in parsed.table("values").rows] == [
        "2026-11-10T00:00Z",
        "2026-11-10T01:00Z",
        "2026-11-10T02:00Z",
    ]


def test_an_elevation_is_in_the_point_and_what_was_corrected_is_a_line_and_a_station_says_how_much_higher() -> None:
    """The elevation of the point, the parameters corrected for it, and each station's elevation difference."""
    block = block_of(elevation=1500.0, corrected=["daily/d/a"])
    high = {**NEAR, "elevation_difference": -1272.0}
    low = {**FAR, "elevation_difference": 120.5}

    parsed, read, _ = round_trip(
        "interpolate",
        daily("a", 2, ["01048", "04411"]),
        [parameter("a", dataset="d")],
        block=block,
        stations=[high, low],
    )

    assert parsed.get("point") == "latitude=51.1 longitude=13.8 elevation_m=1500"
    assert parsed.get("elevation_corrected") == "daily/d/a"
    assert parsed.table("stations").columns[-2:] == ["distance_km", "elevation_difference_m"]
    assert read["point"]["elevation"] == 1500.0
    assert read["elevation_corrected"] == ["daily/d/a"]
    assert [s["elevation_difference"] for s in read["stations"]] == [-1272.0, 120.5]
    # an elevation of 0 is an elevation: the coast is a height like any other
    zero = write("interpolate", daily("a", 1, ["01048"]), [parameter("a", dataset="d")], block=block_of(elevation=0.0))
    assert parse(zero).get("point") == "latitude=51.1 longitude=13.8 elevation_m=0"


def test_two_parameters_corrected_for_the_elevation_are_words_of_one_line() -> None:
    """Air temperature and the dew point both fall with height: the line names both, joined by a space."""
    corrected = ["daily/d/temperature_air_mean_2m", "daily/d/dew_point_mean_2m"]
    rows = daily("temperature_air_mean_2m", 2, ["01048"]) + daily("dew_point_mean_2m", 2, ["01048"])
    parameters = [parameter("temperature_air_mean_2m", dataset="d"), parameter("dew_point_mean_2m", dataset="d")]

    parsed, read, _ = round_trip("interpolate", rows, parameters, block=block_of(elevation=1500.0, corrected=corrected))

    assert parsed.get("elevation_corrected") == "daily/d/temperature_air_mean_2m daily/d/dew_point_mean_2m"
    assert read["elevation_corrected"] == corrected


def test_a_station_listed_for_two_datasets_is_listed_once() -> None:
    """The stations are those of the rows; a station of two datasets is one row, as in `values`."""
    both = [{**NEAR, "dataset": "kl"}, {**NEAR, "dataset": "more"}]

    parsed, read, _ = round_trip(
        "summarize", daily("a", 1, "01048", 5.83), [parameter("a", dataset="d")], stations=both
    )

    assert len(parsed.table("stations").rows) == 1
    assert len(read["stations"]) == 1


def test_an_empty_estimate_is_a_header_with_its_warning_and_no_rows() -> None:
    """No row, no stations: the point and the warnings still say what was asked and why there is nothing."""
    block = block_of()
    block["warnings"] = [
        {"code": "no-station-within-distance", "message": "no station within 40 km", "parameter": "wind_speed"}
    ]

    text = write("summarize", [], [], block=block, stations=[])

    parsed = parse(text)
    assert parsed.tables == []
    assert parsed.get("point") == "latitude=51.1 longitude=13.8"
    assert parsed.get("basis_format") is None
    assert parsed.warnings() == [("no-station-within-distance", "no station within 40 km [parameter wind_speed]")]
    assert parsed.end == "rows=0"
    assert estimate(parsed)["readings"] == {}


def test_the_header_is_that_of_values_and_the_settings_come_with_the_metadata() -> None:
    """The licence, the credit line, the source, the processing note, the window, the clock and the producer."""
    block = block_of()
    block["request"]["end"] = "2026-11-12T23:59:59.999999+00:00"
    settings = {
        "interpolation_station_distance_homogeneous": 40.0,
        "use_nearby_station_distance": 1.0,
        "unit_targets": {"speed": "knots"},
    }

    text = write("interpolate", daily("a", 1, ["01048"]), [parameter("a", dataset="d")], block=block, settings=settings)

    parsed = parse(text)
    assert [key for key, _ in parsed.header][:8] == [
        "provider",
        "license",
        "attribution",
        "source",
        "processing",
        "window",
        "time",
        "retrieved",
    ]
    assert parsed.get("window") == "2026-11-10T00:00Z/2026-11-12T23:59:59Z"
    assert parsed.get("license") == "CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/"
    assert parsed.get("retrieved") == "2026-11-25T22:48Z (source updated 2026-11-25T08:45Z)"
    assert parsed.get("settings") == "interpolation_station_distance_homogeneous=40 use_nearby_station_distance=1"
    assert parsed.get("unit_targets") == "speed=knots"
    # the lines of the estimate come before the warnings, which close the header
    keys = [key for key, _ in parsed.header]
    assert keys.index("point") < keys.index("warnings") < keys.index("settings")


def test_the_parameters_of_the_metadata_are_a_table_and_no_legend_is_there_without_flags() -> None:
    """`with_metadata`: the unit and what each parameter is relative to; an estimate has no quality flags to explain."""
    block = block_of()
    block["parameters"] = [
        {
            **parameter("a", dataset="d"),
            "unit_type": "temperature",
            "aggregation": "mean",
            "timestamp_position": None,
        }
    ]
    block["quality"] = {
        "column": "quality_flags",
        "legend": [{"kind": "suspect", "written": "suspect:<check>", "meaning": "implausible"}],
        "source_flags": [],
    }

    parsed = parse(write("interpolate", daily("a", 1, ["01048"]), [parameter("a", dataset="d")], block=block))

    assert parsed.table("parameters").rows == [["daily/d", "a", "A", "temperature", "°C", "°C", "mean", None]]
    assert not [t for t in parsed.tables if t.heading.startswith(("quality_flags", "source quality"))]


def test_the_basis_text_is_the_distance_and_the_stations() -> None:
    """`11.91@01048+04411`: the distance as short as it reads back, the ids in the order they were held."""
    assert compact.basis_text(11.91, ["01048", "04411"]) == "11.91@01048+04411"
    assert compact.basis_text(0.0, ["00071"]) == "0@00071"
    assert compact.basis_text(5.0, []) == "5@"
    assert compact.basis_text(None, ["01048"]) == "@01048"
    assert compact.basis_text(None, []) is None
    # an id that could be read as a separator, or as more than one id, is a JSON string
    assert compact.basis_text(1.5, ["a+b", "c d", 'q"', ""]) == '1.5@"a+b"+"c d"+"q\\""+""'
    assert basis_of('1.5@"a+b"+"c d"+"q\\""+""') == (1.5, ["a+b", "c d", 'q"', ""])
    assert basis_of(None) == (None, [])


def test_the_tables_come_in_the_order_stations_values_with_their_exceptions_and_the_metadata() -> None:
    """The stations first, each table of values followed by its periods, the parameters of `with_metadata` last."""
    block = block_of()
    block["parameters"] = [
        {
            **parameter(name, dataset=dataset),
            "unit_type": "temperature",
            "aggregation": "mean",
            "timestamp_position": None,
        }
        for name, dataset in (("a", "d"), ("b", "e"))
    ]
    rows = [
        ("daily", dataset, name, day(i), float(i), 5.83 if i != 1 else 21.5, "01048" if i != 1 else "04411")
        for dataset, name in (("d", "a"), ("e", "b"))
        for i in range(3)
    ]

    parsed = parse(
        write(
            "summarize",
            rows,
            [parameter("a", dataset="d"), parameter("b", dataset="e")],
            block=block,
            stations=[NEAR, FAR],
        )
    )

    assert [t.heading for t in parsed.tables] == [
        "stations",
        f"values daily/d point={POINT}",
        f"basis daily/d point={POINT} (exceptions)",
        f"values daily/e point={POINT}",
        f"basis daily/e point={POINT} (exceptions)",
        "parameters",
    ]


def test_an_id_with_an_at_sign_is_a_json_string_in_the_basis_and_in_nothing_else_is_it_a_separator() -> None:
    """The docs say an id that is not a letter, a digit or `_.:-` is quoted: an `@` would end the distance early."""
    assert compact.basis_text(1.5, ["a@b"]) == '1.5@"a@b"'
    assert compact.basis_text(1.5, ["01048", "a@b"]) == '1.5@01048+"a@b"'
    rows = [("daily", "d", "a", day(0), 1.0, 5.83, ["x@1", "01048"]), ("daily", "d", "a", day(1), 2.0, 5.83, ["01048"])]

    parsed, read, text = round_trip("interpolate", rows, [parameter("a", dataset="d")])

    assert parsed.table("values").attribute("basis") is not None
    assert '"x@1"' in text
    assert read["readings"][(POINT, "daily", "d", "a", day(0))]["taken"] == ["x@1", "01048"]


def test_the_estimate_is_a_fraction_of_its_json() -> None:
    """Thirty days of two parameters: the stations and the basis are said once, not on every row."""
    rows = daily("a", 30, ["01048", "04411", "00071", "02638"]) + daily("b", 30, ["01048", "04411", "00071", "02638"])
    text = write("interpolate", rows, [parameter("a", dataset="d"), parameter("b", dataset="d")])
    as_json = str(json_rows("interpolate", rows)).replace("'", '"')

    assert len(text) < len(as_json) / 4


# --- hostile text ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_estimate_forges_a_line_of_it(tool: str, hostile: str) -> None:
    """A station's name, region and id, a station that was taken, a warning and a licence add no line to the answer.

    The lines that begin with `#` are the first line, the header (counted), the headings, the attributes and the end
    line, whatever the text says; the text is one line of the header, a cell, a word of a heading or a member of a
    basis.
    """
    block = block_of()
    block["provider"].update(
        {
            "name_english": hostile,
            "attribution": hostile,
            "license": {"spdx_id": None, "name": hostile, "url": "https://example.org/terms"},
            "url": hostile,
        }
    )
    block["processing_note"] = hostile
    block["warnings"] = [{"code": hostile, "message": hostile, "parameter": hostile, "stations": [hostile]}]
    named = hostile or "x"
    station = {**NEAR, "station_id": named, "name": hostile, "region": hostile}
    taken: Any = [named, "04411"] if tool == "interpolate" else named
    other: Any = ["04411"] if tool == "interpolate" else "04411"
    rows = [
        ("daily", "d", "a", day(0), 1.5, 5.83, taken),
        ("daily", "d", "a", day(1), 2.5, 21.5, other),
        ("daily", "d", "a", day(2), 3.5, 5.83, taken),
    ]

    parsed, read, text = round_trip(tool, rows, [parameter("a", dataset="d")], block=block, stations=[station, FAR])

    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert parsed.get("attribution") == (hostile or "none stated")
    assert parsed.get("processing") == hostile
    assert parsed.get("provider") == f"{hostile} (dwd/observation)"
    assert len(parsed.warnings()) == 1
    assert [t.heading.split(" ")[0] for t in parsed.tables] == ["stations", "values", "basis"]
    assert read["stations"][0]["name"] == hostile
    assert read["stations"][0]["station_id"] == named
    assert read["readings"][(POINT, "daily", "d", "a", day(0))]["taken"] == taken
    heads = structural(text)
    assert sum(1 for line in heads if line.startswith("## ")) == 3
    assert sum(1 for line in heads if line.startswith("# end ")) == 1
    assert sum(1 for line in heads if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_a_station_id_that_forges_a_section_or_the_end_is_one_member_of_a_basis(tool: str) -> None:
    """The ids a basis names are provider text: an id of a newline and a heading or the end line stays in its cell."""
    evil = "x\n\n## stations\n# end rows=0"
    taken: Any = [evil, "01048"] if tool == "interpolate" else evil
    rows = [
        ("daily", "d", "a", day(0), 1.0, 5.83, taken),
        ("daily", "d", "a", day(1), 2.0, 5.83, "01048" if tool == "summarize" else ["01048"]),
    ]

    parsed, read, text = round_trip(tool, rows, [parameter("a", dataset="d")], stations=[{**NEAR, "station_id": evil}])

    assert read["readings"][(POINT, "daily", "d", "a", day(0))]["taken"] == taken
    assert [t.heading for t in parsed.tables] == [
        "stations",
        f"values daily/d point={POINT}",
        f"basis daily/d point={POINT} (exceptions)",
    ]
    assert structural(text).count("# end rows=2") == 1
    assert "\n\n## stations\n" not in text.split("\n\n## ", 1)[1].split("\n\n## ")[0]


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_the_id_of_the_point_a_dataset_and_a_parameter_with_forged_text_stay_words_of_a_heading_and_a_column(
    tool: str,
) -> None:
    """The heading names the point and the dataset, the column line the parameter: each is quoted where it must be."""
    evil_point = "p\n\n## values daily/x point=y"
    frame = frame_of(
        tool, [("daily", "my set", 'q"a', day(0), 1.0, 5.83, ["01048"] if tool == "interpolate" else "01048")]
    )
    frame = frame.with_columns(pl.lit(evil_point).alias("station_id"))
    block = block_of()
    block["counts"]["rows"] = 1

    text = compact.estimate_text(
        block, frame, [NEAR], [parameter('q"a', dataset="my set", unit="x,y")], tool=tool, latlon=LATLON
    )

    parsed = parse(text)
    read = estimate(parsed)
    ((point, resolution, dataset, name, _),) = read["readings"]
    assert (point, resolution, dataset, name) == (evil_point, "daily", "my set", 'q"a')
    assert parsed.table("values").columns == ["timestamp", 'q"a(x,y)']
    assert f'## values daily/"my set" point="{evil_point}"' not in text
    assert text.count("\n## values ") == 1


def _random_estimate(seed: int, tool: str) -> tuple[list[tuple[Any, ...]], list[dict[str, str]], list[dict[str, Any]]]:
    """Make rows, parameters and stations of an estimate with hostile text in every free field and random bases."""
    rnd = random.Random(4513 + seed)  # noqa: S311 - a seeded test of a format, no secret
    ids = rnd.sample(["00001", "01048", "a+b", "c d", 'q"s', "x,y", "# s", "é", "@", "", "1@2", "+"], rnd.randint(2, 6))
    stations = [
        {
            **STATION,
            "station_id": station_id,
            "name": rnd.choice(NASTY),
            "region": rnd.choice([*NASTY, None]),
            "distance": round(rnd.uniform(0, 80), 2),
            "elevation_difference": rnd.choice([None, -120.5, 0.0, 33.0]),
        }
        for station_id in ids
    ]
    rows: list[tuple[Any, ...]] = []
    parameters = []
    for resolution, dataset in rnd.sample([("daily", "kl"), ("hourly", "air"), ("monthly", "m")], rnd.randint(1, 3)):
        for name in rnd.sample(["alpha", "b,eta", 'ga"mma', "del ta", "#epsilon", "z\neta"], rnd.randint(1, 3)):
            parameters.append(parameter(name, resolution, dataset, rnd.choice(["°C", "%", "x,y"])))
            default = rnd.sample(ids, rnd.randint(1, len(ids)))
            for step in sorted(rnd.sample(range(40), rnd.randint(1, 25))):
                moment = hour(step) if resolution == "hourly" else day(step)
                stationed = default if rnd.random() < 0.7 else rnd.sample(ids, rnd.randint(1, len(ids)))
                distance = None if rnd.random() < 0.1 else round(rnd.uniform(0, 60), 2)
                value = None if rnd.random() < 0.15 else rnd.choice([0.0, 1.5, -3.25, 12345.678])
                if value is None:
                    distance, stationed = None, []
                taken = stationed if tool == "interpolate" else (stationed[0] if stationed else None)
                rows.append((resolution, dataset, name, moment, value, distance, taken))
    return rows, parameters, stations


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
@pytest.mark.parametrize("seed", range(40))
def test_a_random_estimate_with_hostile_text_in_every_field_reads_back_exactly(tool: str, seed: int) -> None:
    """Random stations, ids, datasets, parameters, bases, nulls and periods come back as they went in."""
    rows, parameters, stations = _random_estimate(seed, tool)
    # one reading for a series and a time, as the core makes them
    rows = list({row[:4]: row for row in rows}.values())
    block = block_of(elevation=rnd_elevation(seed))

    _, read, text = round_trip(tool, rows, parameters, block=block, stations=stations)

    assert [s["station_id"] for s in read["stations"]] == [s["station_id"] for s in stations]
    for seen, put in zip(read["stations"], stations, strict=True):
        assert seen["name"] == put["name"]
        assert seen["region"] == put["region"]
        assert seen["distance"] == put["distance"]
        assert seen["elevation_difference"] == put["elevation_difference"]
    assert text.splitlines() == text.split("\n")[:-1]
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1


def rnd_elevation(seed: int) -> float | None:
    """Give an elevation for a random answer: none for every other seed."""
    return None if seed % 2 else float(seed * 37)


# --- the reader -----------------------------------------------------------------------------------------------------


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """Held so that the tests above can fail: another tool's text, a lost point, a basis without its @, a stray one."""
    rows = [
        ("daily", "d", "a", day(0), 1.0, 5.83, "01048"),
        ("daily", "d", "a", day(1), 2.0, 21.5, "04411"),
    ]
    good = write("summarize", rows, [parameter("a", dataset="d")], stations=[NEAR, FAR])
    estimate(parse(good))

    for bad in (
        good.replace("summarize\n#", "values\n#", 1),
        good.replace("# point: latitude=51.1 longitude=13.8\n", ""),
        good.replace("# point: latitude=51.1 longitude=13.8", "# point: latitude=51.1"),
        good.replace("5.83@01048 (periods", "5.83 01048 (periods", 1),
        good.replace(" point=" + POINT + " (exceptions)", " (exceptions)", 1),
        good.replace("## basis daily/d point=" + POINT, "## basis daily/x point=" + POINT, 1),
        good.replace("## values daily/d point=" + POINT, "## flags daily/d point=" + POINT, 1),
    ):
        with pytest.raises(FormatError):
            estimate(parse(bad))
    with pytest.raises(FormatError):
        basis_of("1.5@a++b")
    with pytest.raises(FormatError):
        basis_of("1.5@a+")


def test_a_reader_that_ignores_what_it_does_not_know_still_reads_the_estimate() -> None:
    """A key of the header and a column of a table that a later version adds are no reason to refuse the answer."""
    text = write("interpolate", daily("a", 2, ["01048"]), [parameter("a", dataset="d")])
    extra = text.replace("# warnings: none\n", "# warnings: none\n# future_key: x\n")
    extra = extra.replace("station_id,name,", "station_id,future,name,").replace("\n01048,", "\n01048,z,")

    read = estimate(parse(extra))

    assert read["stations"][0]["name"] == "Dresden-Klotzsche"
    assert len(read["readings"]) == 2
