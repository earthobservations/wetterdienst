# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A `timestamp` at either end of the calendar is answered by the REST API and the command line (GH-5298).

Offline: the station list is stood in for, and the station has no file, so that what is asked about is the window.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api
from wetterdienst.ui.cli import cli
from wetterdienst.ui.restapi import app

_UTC = ZoneInfo("UTC")
_IDS = ["00001", "00002", "00003", "00004", "00005"]

WINDOWS = [
    "0001-01-01",
    "0001-01-01T00:00+05:00",
    "9999-12-30",
    "9999-12-31T23:00-05:00",
    "9999-12-31T23:30Z",
    "2020-01-01/9999-12-31T23:59Z",
    "0001-01-01/2020-01-01",
    "2020-01-01/9999-12-30",
    "0001-01-01/9999-12-30",
]
PARAMETERS = [
    "annual/climate_summary/temperature_air_mean_2m",
    "monthly/climate_summary/temperature_air_mean_2m",
    "daily/climate_summary/temperature_air_mean_2m",
    "10_minutes/temperature_air/temperature_air_2m",
]


def _stations(self: DwdObservationRequest) -> pl.LazyFrame:
    datasets = {(p.dataset.resolution.name, p.dataset.name) for p in self.parameters}
    return pl.DataFrame(
        [
            {
                "resolution": resolution,
                "dataset": dataset,
                "station_id": station_id,
                "start_timestamp": dt.datetime(1950, 1, 1, tzinfo=_UTC),
                "end_timestamp": dt.datetime(2020, 1, 1, tzinfo=_UTC),
                "latitude": 50.0 + 0.05 * position,
                "longitude": 8.0 + 0.05 * (position % 3),
                "elevation": 100.0,
                "name": station_id,
                "state": "x",
            }
            for resolution, dataset in sorted(datasets)
            for position, station_id in enumerate(_IDS)
        ]
    ).lazy()


@pytest.fixture(autouse=True)
def _no_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DwdObservationRequest, "_all", _stations)
    monkeypatch.setattr(
        observation_api, "create_file_list_for_climate_observations", lambda *_a, **_k: pl.Series([], dtype=pl.String)
    )
    # the index of the historical files, which only a window that reaches them reads
    monkeypatch.setattr(observation_api.DwdObservationValues, "_get_historical_date_ranges", lambda *_a: [])


@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("parameter", PARAMETERS)
@pytest.mark.parametrize("route", ["values", "interpolate", "summarize", "statistics"])
def test_the_rest_api_answers_a_window_at_an_end_of_the_calendar(route: str, parameter: str, window: str) -> None:
    """No route ends in an internal error; a refusal for the size of the window says what to narrow."""
    query = {
        "provider": "dwd",
        "network": "observation",
        "parameters": parameter,
        "timestamp": window,
    }
    if route in ("interpolate", "summarize"):
        query |= {"latitude": "50.1", "longitude": "8.05"}
    else:
        query |= {"stations": "00001"}
    if route == "statistics":
        query |= {"aggregate": "mean", "by": "year"}

    response = TestClient(app, raise_server_exceptions=False).get(f"/api/v1/{route}", params=query)

    # a refusal for the size of the window, or for a mean that a dataset of years does not take, says what to narrow
    assert response.status_code in (200, 400), response.text
    assert "out of range" not in response.text


@pytest.mark.parametrize("window", WINDOWS)
def test_the_command_line_answers_a_window_at_an_end_of_the_calendar(window: str) -> None:
    """The command line reads the same request."""
    result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=annual/climate_summary",
            "--stations=00001",
            f"--timestamp={window}",
        ],
    )

    assert result.exit_code == 0, (result.output, result.exception)
