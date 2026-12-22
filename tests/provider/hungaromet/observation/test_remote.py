# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A few requests to the Meteorological Data Repository of HungaroMet, small ones: a station and a few days.

The numbers are those of the files as they were read on 2026-12-21 (``files/``), which the repository keeps for the
dates they are of (an archive of the `recent` release moves into the `historical` one once a year, with its values).
"""

from __future__ import annotations

import polars as pl
import pytest

from wetterdienst import Options, Settings
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest

pytestmark = pytest.mark.remote


def _request(parameters: list[tuple[str, ...]], start: str, end: str) -> HungaroMetObservationRequest:
    return HungaroMetObservationRequest(parameters=parameters, start=start, end=end, settings=Settings())


def test_the_stations_of_the_daily_data_are_those_of_the_automatic_list() -> None:
    """The list has 342 stations (2026-12-21); the daily data of this year has an archive for 296 and more of them."""
    df = _request([("daily", "data")], "2026-12-01", "2026-12-05").all().df

    ids = set(df.get_column("station_id").to_list())
    assert {"13711", "13704", "36100"} <= ids
    assert 250 <= len(ids) <= 350
    row = df.filter(pl.col("station_id") == "13711").row(0, named=True)
    assert row["name"] == "Fertőrákos"
    assert row["region"] == "Győr-Moson-Sopron"
    assert row["latitude"] == pytest.approx(47.7147, abs=1e-3)


def test_daily_values_of_a_station_are_those_of_its_file() -> None:
    """13711, 2026-12-01 to 05: the mean temperature of the lines of the file, and the rain of the 3rd and 4th."""
    request = _request(
        [("daily", "data", "temperature_air_mean"), ("daily", "data", "precipitation_amount")],
        "2026-12-01",
        "2026-12-05",
    )

    df = request.filter_by_station_id("13711").values().all().df

    mean = df.filter(pl.col("parameter") == "temperature_air_mean").sort("timestamp")
    assert mean.get_column("value").to_list() == [-2.5, -6.9, -5.2, -1.4, -1.3]
    rain = df.filter(pl.col("parameter") == "precipitation_amount").sort("timestamp")
    assert rain.get_column("value").to_list() == [0.0, 0.0, 0.4, 0.2, 0.0]


def test_the_rain_gauge_of_sopron_reports_the_snow_depth_with_its_codes() -> None:
    """13600, January 2009: -3 (patches) is null with its text, 1 and 15 cm are depths (the `historical` release)."""
    request = HungaroMetObservationRequest(
        parameters=[("daily", "rain", "snow_depth")],
        start="2009-01-13",
        end="2009-01-16",
        settings=Settings(),
        options=Options(drop_nulls=False),
    )

    df = request.filter_by_station_id("13600").values().all().df.sort("timestamp")

    assert df.get_column("value").to_list() == [None, None, 1.0, None]
    assert df.get_column("quality_flags").to_list() == ["raw:-3", "raw:-3", None, "raw:-3"]


def test_the_ten_minute_wind_of_a_wind_station_is_in_range() -> None:
    """36100 (Siófok), the 10 minutes of a day of last year: 144 stamps of a mean wind of at most 60 m/s."""
    request = _request([("10_minutes", "wind", "wind_speed_mean")], "2025-06-01", "2025-06-01 23:50")

    df = request.filter_by_station_id("36100").values().all().df

    assert 100 <= df.height <= 144
    assert df.get_column("value").min() >= 0
    assert df.get_column("value").max() < 60
