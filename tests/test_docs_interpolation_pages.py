# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The interpolation pages, held to the code."""

import re
from pathlib import Path

import pytest

from wetterdienst import Options
from wetterdienst.core.interpolate import MAX_STATION_GROUPS, STATIONS_NEEDED
from wetterdienst.metadata.parameter_table import PARAMETER_TABLE
from wetterdienst.options import _STATION_DISTANCE_RESOLUTION_FACTORS

ROOT = Path(__file__).parents[1] / "docs" / "usage"
START = (ROOT / "interpolation.md").read_text(encoding="utf-8")
METHOD = (ROOT / "interpolation" / "method.md").read_text(encoding="utf-8")
ANSWERS = (ROOT / "interpolation" / "answers.md").read_text(encoding="utf-8")

# `| minutes (`1_minute` to `15_minutes`) | 0.75 | 15 km |`
FACTOR_ROW = re.compile(r"^\| (.*`.*?) \| ([\d.]+) \| (\d+) km \|$", re.MULTILINE)


def test_every_estimate_option_is_on_the_pages() -> None:
    """Each option of an estimate is named on these pages."""
    text = START + METHOD + ANSWERS
    assert [
        name for name in Options.model_fields if name.startswith(("estimate_", "geo_")) and f"`{name}`" not in text
    ] == []


def test_the_resolution_factors_are_those_of_the_code() -> None:
    """The table of factors and radii is the one the options apply."""
    options = Options()
    rows = FACTOR_ROW.findall(METHOD)
    assert len(rows) == 4
    seen = set()
    for label, factor, radius in rows:
        names = re.findall(r"`(\w+)`", label)
        if " to " in label:
            keys = list(_STATION_DISTANCE_RESOLUTION_FACTORS)
            names = keys[keys.index(names[0]) : keys.index(names[1]) + 1]
        for name in names:
            assert _STATION_DISTANCE_RESOLUTION_FACTORS[name] == float(factor), name
            assert options.estimate_radius_for("precipitation_amount", name) == float(radius), name
        seen.update(names)
    assert seen == set(_STATION_DISTANCE_RESOLUTION_FACTORS)


def test_the_search_is_capped_as_the_page_says() -> None:
    """The page names the number of stations whose groups fit."""
    stations = STATIONS_NEEDED
    while _combinations(stations + 1) <= MAX_STATION_GROUPS:
        stations += 1
    assert f"the nearest {stations} stations" in METHOD


def _combinations(stations: int) -> int:
    return stations * (stations - 1) * (stations - 2) * (stations - 3) // 24


@pytest.mark.parametrize(
    "parameter", [p for p in PARAMETER_TABLE if p.summary and not p.interpolation], ids=lambda p: p.name
)
def test_a_summarized_only_parameter_is_named(parameter) -> None:  # noqa: ANN001
    """What only a summary answers is listed, by name or by the start of its family."""
    listed = re.search(r"\*\*Summarized only\*\*.*?(?=\n\n|\Z)", METHOD, re.DOTALL).group()
    patterns = [name.replace("*", r"\w*") for name in re.findall(r"`([\w*]+)`", listed)]
    assert any(re.fullmatch(pattern, parameter.name) for pattern in patterns), parameter.name
