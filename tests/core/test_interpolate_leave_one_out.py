# Copyright (c) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The live example's comparison of a station works out in the browser what an interpolation without it gives (GH-5196).

`app/tests/fixtures/live-compare.json` holds what `get_interpolated_df` gave on real DWD data with the station out of
the station list (`app/scripts/record-live-compare.py`), and `app/tests/unit/live-compare.test.ts` holds the browser to
it. Here the backend's own steps are run over the recorded readings, so that a changed rule fails until the fixture is
recorded again and the browser follows.
"""

import datetime as dt
import json
import re
from pathlib import Path

import polars as pl
import pytest
import utm

from wetterdienst import Options
from wetterdienst.core.interpolate import Weights, _listed_at, calculate_interpolation
from wetterdienst.core.summary_walk import listed_dates
from wetterdienst.core.util import BAROMETRIC, _ParameterData, can_answer_at_elevation, reduce_to_elevation
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.request import _END_LAG_DEFAULT

FIXTURE = Path(__file__).parents[2] / "app" / "tests" / "fixtures" / "live-compare.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _day(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text[:10]).replace(tzinfo=dt.UTC)


def test_the_browser_uses_the_backend_s_numbers() -> None:
    """The constants of `live-compare.ts`, which the recorded cases do not all reach."""
    source = (FIXTURE.parents[2] / "app" / "utils" / "live-compare.ts").read_text(encoding="utf-8")

    def number(name: str) -> float:
        return float(re.search(rf"const {name} = ([0-9.]+)", source).group(1))

    options = Options()
    assert number("NEARBY_KM") == options.estimate_nearby_radius
    assert number("END_LAG_DAYS") == _END_LAG_DEFAULT.days
    assert number("LAPSE_RATE") == PARAMETERS["temperature_air_mean_2m"].lapse_rate
    reach = (FIXTURE.parents[2] / "app" / "utils" / "live-estimate.ts").read_text(encoding="utf-8")
    radius = float(re.search(r"const ESTIMATE_REACH_KM = ([0-9.]+)", reach).group(1))
    for parameter in ("temperature_air_mean_2m", "precipitation_amount", "pressure_air_site_mean"):
        assert radius == options.estimate_radius_for(parameter, "daily"), parameter


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_recorded_estimates_without_a_station_are_what_the_backend_gives(case: dict) -> None:
    """Each recorded value and the stations it was made of come out of the recorded readings."""
    request, station, answer = case["request"], case["station"], case["answer"]
    nearby = Options().estimate_nearby_radius
    parameter = request["parameter"]
    correction = BAROMETRIC if PARAMETERS[parameter].barometric else PARAMETERS[parameter].lapse_rate or None
    elevation = request["elevation"]
    x, y, zone, letter = utm.from_latlon(request["latitude"], request["longitude"])
    others = sorted(
        (
            row
            for row in answer["stations"]
            if row["station_id"] != station["id"] and row["distance"] >= nearby and row["name"] != station["name"]
        ),
        key=lambda row: row["distance"],
    )
    candidates = [row for row in others if can_answer_at_elevation(row["elevation"], correction, elevation)]
    days = pl.datetime_range(
        _day(request["start"]), _day(request["end"]), interval="1d", time_zone="UTC", eager=True
    ).rename("timestamp")
    if not candidates:
        assert case["expected"] == []
        return
    dates = listed_dates(
        pl.DataFrame(
            {
                "station_id": [row["station_id"] for row in candidates],
                "resolution": "daily",
                "dataset": "climate_summary",
                "start_timestamp": [_day(row["start_timestamp"]) for row in candidates],
                "end_timestamp": [_day(row["end_timestamp"]) for row in candidates],
            }
        ),
        None,
    )
    listed = _listed_at(days, {key[0]: (value.start, value.end) for key, value in dates.items()}, None)
    readings = pl.DataFrame(days)
    stations = {}
    for row in candidates:
        station_id = row["station_id"]
        of_station = {
            _day(value["timestamp"]): None if "suspect:" in value.get("quality_flags", "") else value["value"]
            for value in answer["values"]
            if value["station_id"] == station_id
        }
        series = pl.Series(station_id, [of_station.get(day) for day in days], dtype=pl.Float64)
        series = reduce_to_elevation(series, correction, row["elevation"], elevation)
        series = pl.select(pl.when(listed[station_id]).then(series)).to_series().rename(station_id)
        if series.null_count() == series.len():
            continue
        readings = readings.with_columns(series)
        position = utm.from_latlon(row["latitude"], row["longitude"], force_zone_number=zone, force_zone_letter=letter)
        stations[station_id] = (position[0], position[1], row["distance"])

    df = calculate_interpolation(
        x,
        y,
        stations,
        {("daily", "climate_summary", parameter): _ParameterData(readings, decimals=4)},
        nearby,
        weights=Weights(stations, (x, y), nearby),
    )

    assert [row["date"] for row in case["expected"]] == [day.date().isoformat() for day in days]
    for expected, row in zip(case["expected"], df.iter_rows(named=True), strict=True):
        assert sorted(row["taken_station_ids"]) == sorted(expected["taken"]), expected["date"]
        assert row["value"] == (None if expected["value"] is None else pytest.approx(expected["value"], abs=1e-4)), (
            expected["date"]
        )
