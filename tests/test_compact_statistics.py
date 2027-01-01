# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `statistics` (GH-4513): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.statistics` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand, in
the shape of the JSON of `/api/statistics` (`StatisticsResult.series_dicts()` and the `metadata` block), so that the
text of every kind of group (a null mean, a `rank`, dates, the unit of a sum) and every hostile text of a provider (a
station's id and name, a parameter's name, a warning) comes back as it went in, and no text of the answer makes a line
of the format that is not one. What the real core makes is held in `tests/ui/test_compact_statistics.py`.
"""

from __future__ import annotations

import copy
import math
import random
from typing import Any

import pytest

from tests.compact_reader import FormatError, parse, statistics
from tests.test_compact import BLOCK, NASTY, structural
from wetterdienst.io import compact
from wetterdienst.model.plausibility_modes import CHECKS, default_mode

_OPTIONS = {
    "aggregate": ["mean", "max", "count"],
    "filter": None,
    "by": ["year"],
    "per": "station",
    "having": None,
    "sort": None,
    "first": None,
    "year_start": 1,
    "max_missing": 0,
    "max_rows": None,
    "max_missing_run": None,
    "window": None,
    "timezone": None,
    "reference": None,
    "normals": False,
    "trend": False,
    "plausibility": {check: default_mode(check) for check in CHECKS},
    "value_limits": None,
}
_TOTALS = {
    "stations_read": 2,
    "stations_with_values": 2,
    "series": 2,
    "searched": 700,
    "expected": 730,
    "gaps": 30,
    "groups": 4,
    "groups_not_listed": 0,
    "groups_incomplete": 1,
    "groups_matched": 4,
    "groups_returned": 4,
}


def _block(series: list[dict[str, Any]], **options: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build the `metadata` block of an answer of `statistics` for these series (the totals as they are counted)."""
    block = copy.deepcopy(BLOCK)
    groups = sum(len(s["groups"]) for s in series)
    block["request"] = {
        **block["request"],
        "parameters": ["daily/climate_summary/temperature_air_mean_2m"],
        "stations": {"filter": "by_station_id", "count": len(series), "ids": None},
    }
    block["counts"] = {"stations": len(series), "rows": groups}
    block["search"] = {
        "options": {**_OPTIONS, **options},
        "window": {"start": block["request"]["start"], "end": block["request"]["end"]},
        "totals": {**_TOTALS, "series": len(series), "groups": groups, "groups_returned": groups},
    }
    return block


def _series(station: str = "00001", **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    """One series of the JSON: a daily mean temperature with two years of groups, the second not complete."""
    entry: dict[str, Any] = {
        "station_id": station,
        "name": "Alpha",
        "resolution": "daily",
        "dataset": "climate_summary",
        "parameter": "temperature_air_mean_2m",
        "unit": "degree_celsius",
        "unit_symbol": "°C",
        "first_timestamp": "2024-01-01",
        "last_timestamp": "2025-11-30",
        "searched": 700,
        "expected": 730,
        "gaps": 30,
        "over_groups": {
            "mean": {"groups": 2, "usable": 1, "min": 9.5, "max": 9.5, "mean": 9.5},
            "max": {"groups": 2, "usable": 1, "min": 34.1, "max": 34.1, "mean": 34.1},
            "count": {"groups": 2, "usable": 1, "min": 365, "max": 365, "mean": 365},
        },
        "groups": [
            {
                "year": 2024,
                "mean": 9.5,
                "max": 34.1,
                "max_at": "2024-07-19",
                "count": 365,
                "searched": 366,
                "expected": 366,
                "complete": True,
            },
            {
                "year": 2025,
                "mean": None,
                "max": 33.0,
                "max_at": "2025-08-13",
                "count": 300,
                "searched": 334,
                "expected": 365,
                "complete": False,
            },
        ],
    }
    entry.update(changes)
    return entry


def _round_trip(series: list[dict[str, Any]], **options: Any) -> tuple[str, dict[str, Any]]:  # noqa: ANN401
    text = compact.statistics_text(_block(series, **options), series)
    return text, statistics(parse(text))


def test_a_series_with_a_null_mean_and_the_unit_in_the_column_line_comes_back() -> None:
    """The groups, the series, the statistics over the groups: every field of the JSON, and the options and totals."""
    series = [_series("00001"), _series("00002", name="Beta")]

    text, read = _round_trip(series, first=2)

    assert read["series"] == series
    assert read["search"]["options"] == {**_OPTIONS, "first": 2}
    assert read["search"]["totals"]["groups_incomplete"] == 1
    assert read["rows"] == 4
    assert read["selection"] == {"filter": "by_station_id", "count": 2}
    assert read["parameters"] == ["daily/climate_summary/temperature_air_mean_2m"]
    assert "station_id,year,mean(°C),max(°C),max_at,count,searched,expected,complete" in text
    # a null is an empty cell, and `complete` is not lifted where it differs
    assert "00001,2025,,33,2025-08-13,300,334,365,false\n" in text


def test_plausibility_modes_off_their_default_and_value_limits_come_back() -> None:
    """The `search` line has the checks set otherwise than by default, and the bounds on a line of their own."""
    options = {
        "plausibility": {**_OPTIONS["plausibility"], "range": "soft", "stuck": "hard"},
        "value_limits": {
            "daily/climate_summary/temperature_air_mean_2m": [-30.0, None],
            "daily/data/max(air_temperature p1d)": [None, 40.0],
        },
    }

    text, read = _round_trip([_series()], **options)

    assert read["search"]["options"] == {**_OPTIONS, **options}
    assert "plausibility=range:soft,stuck:hard" in text
    assert (
        '# search_value_limits: {"daily/climate_summary/temperature_air_mean_2m":[-30.0,null],'
        '"daily/data/max(air_temperature p1d)":[null,40.0]}\n'
    ) in text


def test_the_text_has_what_the_grammar_says_of_it() -> None:
    """The first line, the header lines in order, a group table before the series, the end line counting the groups."""
    text = compact.statistics_text(_block([_series()]), [_series()])
    lines = text.split("\n")

    assert lines[0] == "# wetterdienst-compact/1 statistics"
    header = [line.split(":", 1)[0] for line in lines[1 : lines.index("")]]
    assert header[-5:] == ["# selection", "# parameters", "# search", "# search_totals", "# warnings"]
    assert text.index("## groups ") < text.index("## series") < text.index("## over_groups")
    assert lines[-2:] == ["# end rows=2", ""]


def test_a_unit_that_differs_for_an_aggregate_is_in_its_column_line_and_in_the_series() -> None:
    """The `units` of the JSON (a sum in degree days): the column line has the symbol, the series' cell the name."""
    series = [
        _series(
            units={"sum": "degree_celsius_day"},
            unit_symbols={"sum": "°Cd"},
            over_groups={},
            groups=[{"year": 2024, "sum": 3100.5, "count": 366, "searched": 366, "expected": 366, "complete": True}],
        )
    ]

    text, read = _round_trip(series, aggregate=["sum", "count"])

    assert "year,sum(°Cd),count" in text
    assert read["series"] == series
    assert read["series"][0]["units"] == {"sum": "degree_celsius_day"}
    assert read["series"][0]["unit_symbols"] == {"sum": "°Cd"}


def test_a_series_whose_unit_has_a_comma_or_a_quote_is_a_json_string_in_the_column_line() -> None:
    """A unit is text: the column line is a row, so a unit with a separator is written as a JSON string."""
    series = [_series(unit="W, m-2", unit_symbol="W, m-2")]

    text, read = _round_trip(series)

    assert '"mean(W, m-2)"' in text
    assert read["series"][0]["unit"] == "W, m-2"
    assert read["series"] == series


def test_the_ranks_of_per_none_are_written_in_their_order_and_the_series_come_back_in_theirs() -> None:
    """With `per=none` the groups of a parameter are in the order of their rank, the series in that of their best."""
    first = _series(
        "00002",
        name="Beta",
        over_groups={},
        groups=[
            {
                "rank": 1,
                "year": 2022,
                "max": 38.0,
                "max_at": "2022-07-19",
                "searched": 365,
                "expected": 365,
                "complete": True,
            },
            {
                "rank": 3,
                "year": 2019,
                "max": 36.0,
                "max_at": "2019-07-25",
                "searched": 365,
                "expected": 365,
                "complete": True,
            },
        ],
    )
    second = _series(
        "00001",
        over_groups={},
        groups=[
            {
                "rank": 2,
                "year": 2003,
                "max": 37.0,
                "max_at": "2003-08-12",
                "searched": 365,
                "expected": 365,
                "complete": True,
            }
        ],
    )

    text, read = _round_trip([first, second], aggregate=["max"], sort="-max", first=3, per="none")

    table = parse(text).table("groups ")
    assert table.columns[:3] == ["station_id", "rank", "year"]
    assert [row[1] for row in table.rows] == ["1", "2", "3"]
    assert [row[0] for row in table.rows] == ["00002", "00001", "00002"]
    assert read["series"] == [first, second]


def test_groups_of_two_parameters_are_two_tables_and_every_name_is_whole() -> None:
    """A table of groups for each parameter, headed `groups <resolution>/<dataset>/<parameter>`, as `parameters` has."""
    wind = _series(
        parameter="wind_gust_max",
        unit="meter_per_second",
        unit_symbol="m/s",
        over_groups={},
        groups=[
            {"year": 2024, "max": 31.0, "max_at": "2024-02-09", "searched": 366, "expected": 366, "complete": True}
        ],
    )
    series = [_series(), wind]

    text, read = _round_trip(series)

    headings = [t.heading for t in parse(text).tables if t.heading.startswith("groups ")]
    assert headings == [
        "groups daily/climate_summary/temperature_air_mean_2m",
        "groups daily/climate_summary/wind_gust_max",
    ]
    assert "max(m/s)" in text
    assert read["series"] == series


def test_a_series_without_a_group_has_a_row_of_the_series_and_no_table_of_groups() -> None:
    """The JSON lists a series with no group; so does the text, the end line counting the groups there are."""
    empty = _series(
        "00009", name=None, over_groups={}, groups=[], first_timestamp=None, last_timestamp=None, searched=0
    )

    text, read = _round_trip([empty])

    assert not [t for t in parse(text).tables if t.heading.startswith("groups ")]
    assert read["series"] == [{**empty, "gaps": 30}]
    assert read["rows"] == 0


def test_a_nan_or_an_infinity_is_a_null_cell_as_in_the_json() -> None:
    """A float that is no number is nothing in JSON (null); it is an empty cell here, never the word `nan`."""
    group = {
        "year": 2024,
        "mean": math.nan,
        "max": math.inf,
        "max_at": None,
        "searched": 1,
        "expected": 1,
        "complete": True,
    }
    series = [_series(over_groups={}, groups=[group])]

    text, read = _round_trip(series)

    assert "nan" not in text.lower().replace("none", "")
    assert "inf" not in text.lower()
    assert read["series"][0]["groups"] == [{**group, "mean": None, "max": None}]


def test_a_value_every_row_shares_is_said_once_but_an_aggregate_never_is() -> None:
    """`complete`, the station and a calendar column are lifted; a mean, a max or a count that repeats is a column."""
    group = {"year": 2024, "mean": 5.0, "max": 20.0, "max_at": "2024-01-01", "count": 3, "searched": 3, "expected": 3}
    series = [
        _series(
            "00001", over_groups={}, groups=[{**group, "complete": True}, {**group, "year": 2025, "complete": True}]
        )
    ]

    text, read = _round_trip(series)

    table = parse(text).table("groups ")
    assert dict(table.attributes) == {"station_id": "00001", "expected": "3", "complete": "true"}
    assert {"mean(°C)", "max(°C)", "count", "searched", "year"} <= set(table.columns)
    assert read["series"] == series


# --- hostile text of a provider -------------------------------------------------------------------------------------


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A station's id and name, a parameter's name, a dataset, a unit and a warning come back as the text they are.

    The lines that begin with `#` are the first line, the header (counted), the headings, the attributes and the end
    line, whatever the text says, and the text is a line of the header, a cell, or a word of a heading.
    """
    group = {"year": 2024, "mean": 1.5, "max": 2.5, "max_at": "2024-01-02", "count": 2, "searched": 2, "expected": 2}
    series = [
        _series(
            station,
            name=hostile,
            resolution="daily",
            dataset=hostile or "x",
            parameter=hostile or "x",
            unit=hostile,
            unit_symbol=hostile,
            groups=[{**group, "complete": True}, {**group, "year": 2025, "complete": True}],
        )
        for station in (hostile or "x", "00002")
    ]
    block = _block(series)
    block["warnings"] = [{"code": hostile, "message": hostile, "parameter": hostile, "stations": [hostile]}]
    block["provider"] = {**block["provider"], "name_english": hostile, "attribution": hostile}
    block["processing_note"] = hostile

    text = compact.statistics_text(block, series)

    parsed = parse(text)
    assert text.splitlines() == text.split("\n")[:-1]
    assert len(structural(text)) == 1 + len(parsed.header) + sum(1 + len(t.attributes) for t in parsed.tables) + 1
    read = statistics(parsed)
    assert read["series"] == series


# --- random answers ------------------------------------------------------------------------------------------------


def _random_answer(rng: random.Random) -> list[dict[str, Any]]:
    """Make series of one to three parameters and one to four stations, with random groups, nulls and hostile names."""
    words = [*NASTY, "plain", "00123", "x y", "a/b", "c:d"]
    parameters = [
        (
            rng.choice(["daily", "hourly", "monthly"]),
            rng.choice(["climate_summary", rng.choice(words) or "d"]),
            rng.choice(words) or "p",
        )
        for _ in range(rng.randint(1, 3))
    ]
    aggregates = rng.sample(
        ["count", "mean", "sum", "min", "max", "earliest", "latest", "longest_run"], rng.randint(1, 4)
    )
    series = []
    for resolution, dataset, parameter in dict.fromkeys(parameters):
        unit = rng.choice(["°C", "mm", "m/s", "", "%", "W, m-2"])
        # the text writes a stamp short, as a day for whole days and else to the minute: these are its own fixed points
        end = "T00:00Z" if resolution == "hourly" else ""
        for station in rng.sample(["00001", "00002", "9", rng.choice(words) or "s"], rng.randint(1, 4)):
            groups = []
            for year in range(rng.randint(0, 5)):
                group: dict[str, Any] = {"year": 2000 + year}
                for name in aggregates:
                    group[name] = rng.choice(
                        [None, rng.randint(0, 400)]
                        if name in ("count", "longest_run")
                        else [None, round(rng.uniform(-30, 40), 3)]
                    )
                    if name in ("min", "max", "earliest", "latest", "longest_run"):
                        group[f"{name}_at"] = rng.choice([None, f"2024-05-06{end}"])
                group.update(
                    searched=rng.randint(0, 366), expected=rng.choice([None, 366]), complete=rng.random() < 0.7
                )
                groups.append(group)
            series.append(
                {
                    "station_id": station,
                    "name": rng.choice([None, *words]),
                    "resolution": resolution,
                    "dataset": dataset,
                    "parameter": parameter,
                    "unit": unit,
                    "unit_symbol": unit,
                    **(
                        {"units": {"sum": symbol}, "unit_symbols": {"sum": symbol}}
                        if "sum" in aggregates and rng.random() < 0.5 and (symbol := rng.choice(words) or "u")
                        else {}
                    ),
                    "first_timestamp": rng.choice([None, f"2000-01-01{end}"]),
                    "last_timestamp": rng.choice([None, f"2024-12-31{end}"]),
                    "searched": rng.randint(0, 5000),
                    "expected": rng.choice([None, 5000]),
                    "gaps": rng.choice([None, 12]),
                    "over_groups": {
                        name: {"groups": len(groups), "usable": 0, "min": None, "max": None, "mean": None}
                        for name in aggregates
                        if name not in ("earliest", "latest")
                    },
                    "groups": groups,
                }
            )
    return series


@pytest.mark.parametrize("seed", range(40))
def test_random_answers_with_hostile_text_come_back_as_they_went_in(seed: int) -> None:
    """The series of random answers: ids, names, parameters, datasets and units of every kind, nulls in every column."""
    rng = random.Random(seed)  # noqa: S311
    series = _random_answer(rng)
    # a series is told by its station and parameter: two the same would be one in the reader
    keys = [(s["station_id"], s["resolution"], s["dataset"], s["parameter"]) for s in series]
    assert len(set(keys)) == len(keys)
    block = _block(
        series,
        aggregate=[
            k
            for k in ("count", "mean", "sum", "min", "max", "earliest", "latest", "longest_run")
            if k in series[0]["groups"][0]
        ]
        if series[0]["groups"]
        else ["count"],
    )

    text = compact.statistics_text(block, series)

    parsed = parse(text)
    assert text.splitlines() == text.split("\n")[:-1]
    assert len(structural(text)) == 1 + len(parsed.header) + sum(1 + len(t.attributes) for t in parsed.tables) + 1
    assert statistics(parsed)["series"] == series


def test_the_reader_refuses_an_answer_of_another_tool() -> None:
    """A reader that is given the text of `values` is told so, not handed an empty answer."""
    text = compact.coverage_text({}, network="dwd/observation")

    with pytest.raises(FormatError):
        statistics(parse(text))
