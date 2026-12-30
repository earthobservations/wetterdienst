# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A station's daily minimum temperature with flagged readings, as CHMI's reader hands it on, from memory (GH-4574).

One station with 15 days of May 1999. The lowest reading is the -5 °C of the 17th, which is marked as resting on a
period that had not ended (the token every network shares); the second lowest is a clean 0.02 and the third an
estimated 0.04 (CHMI's code 3), so that a test can ask for the top row alone (flagged), and, with the -5 left
out by a ``filter``, for a flagged row that is not the top one (the second of the rest). The numbers are made up and
written here and nowhere else, so a test works its expectation out of them and not out of the code it holds to
account. What stands in for the source is the station list and the frame of the reader, so no file of CHMI is read.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import polars as pl

from wetterdienst.provider.chmi.observation.api import ChmiObservationRequest, ChmiObservationValues

if TYPE_CHECKING:
    import pytest

STATION = "0-20000-0-11406"
PARAMETERS = "daily/data/temperature_air_min_2m"
WINDOW = "1999-05-10/1999-05-24"
LOW_DAY = "1999-05-17"
ESTIMATED_DAY = "1999-05-12"
CLEAN_LOW_DAY = "1999-05-20"
#: the flags of a reading as the reader writes them, by its quality and completeness
CLEAN_FLAGS = "0"
INCOMPLETE_FLAGS = "0,completeness:Incomplete"
ESTIMATED_FLAGS = "3"
#: (day of May 1999, value, quality, completeness): the readings, by their days; the lowest is the faulty -5
Readings = tuple[tuple[int, float, str, str | None], ...]
READINGS: Readings = (
    (10, 1.2, "Good", "Complete"),
    (11, 1.1, "Good", "Complete"),
    (12, 0.04, "Estimated", "Complete"),
    (13, 0.9, "Good", "Complete"),
    (14, 0.8, "Good", "Complete"),
    (15, 0.7, "Good", None),
    (16, 0.6, "Good", "Complete"),
    (17, -5.0, "Good", "Incomplete"),
    (18, 0.5, "Good", "Complete"),
    (19, 0.45, "Good", "Complete"),
    (20, 0.02, "Good", "Complete"),
    (21, 0.4, "Good", "Complete"),
    (22, 0.35, "Good", "Complete"),
    (23, 0.3, "Good", "Complete"),
    (24, 0.25, "Good", "Complete"),
)


def _flags(quality: str, completeness: str | None) -> str:
    if quality == "Estimated":
        return ESTIMATED_FLAGS
    return INCOMPLETE_FLAGS if completeness == "Incomplete" else CLEAN_FLAGS


def serve(monkeypatch: pytest.MonkeyPatch, readings: Readings = READINGS) -> None:
    """Serve the station and its readings (`READINGS`, or the ones given) in place of CHMI's files."""

    def stations(request: ChmiObservationRequest) -> pl.LazyFrame:
        rows = [
            {
                "resolution": resolution,
                "dataset": dataset,
                "station_id": STATION,
                "start_timestamp": dt.datetime(1990, 1, 1, tzinfo=dt.UTC),
                "end_timestamp": dt.datetime(2000, 1, 1, tzinfo=dt.UTC),
                "latitude": 50.07,
                "longitude": 12.39,
                "elevation": 471.0,
                "name": "Cheb",
                "region": None,
            }
            for resolution, dataset in request._requested_datasets  # noqa: SLF001
        ]
        return pl.LazyFrame(rows, schema_overrides={"region": pl.String})

    def collect(_values: ChmiObservationValues, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        return pl.DataFrame(
            {
                "station_id": station_id,
                "resolution": "daily",
                "dataset": "data",
                "parameter": "TMI",
                "timestamp": [dt.datetime(1999, 5, day, tzinfo=dt.UTC) for day, *_ in readings],
                "value": [value for _, value, *_ in readings],
                "quality_flags": [_flags(quality, completeness) for *_, quality, completeness in readings],
            }
        )

    monkeypatch.setattr(ChmiObservationRequest, "_all", stations)
    monkeypatch.setattr(ChmiObservationValues, "_collect_station_parameter_or_dataset", collect)
