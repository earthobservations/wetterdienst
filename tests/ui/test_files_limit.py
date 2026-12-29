# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The REST API refuses a request that would ask a provider for too many files, before the first (GH-5316)."""

from __future__ import annotations

import datetime as dt
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest
from starlette.testclient import TestClient

from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.ui.limits import _days_that_fit
from wetterdienst.ui.restapi import app
from wetterdienst.util.network import File

#: one station with hourly data since 1959, one file a week
PARAMETERS = {"provider": "fmi", "network": "observation", "parameters": "hourly/data/temperature_air_2m"}
STATION = {"station_id": "100971", "resolution": "hourly", "dataset": "data", "name": "Stub", "state": None}


@pytest.fixture
def urls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Serve the station list and empty answers, and give the addresses that are asked for."""
    asked: list[str] = []

    def stations(_self: Any) -> pl.LazyFrame:  # noqa: ANN401
        row = STATION | {
            "start_timestamp": dt.datetime(1959, 1, 1, tzinfo=dt.UTC),
            "end_timestamp": dt.datetime.now(dt.UTC),
            "latitude": 60.17,
            "longitude": 24.94,
            "elevation": 2.0,
        }
        return pl.LazyFrame([row, row | {"station_id": "100972", "latitude": 60.3}])

    def download_file(*args: str, url: str | None = None, **_: object) -> File:
        asked.append(url or args[0])
        body = b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"></wfs:FeatureCollection>'
        return File(url=asked[-1], content=BytesIO(body), status=200)

    monkeypatch.setattr(FmiObservationRequest, "_all", stations)
    monkeypatch.setattr(fmi_api, "download_file", download_file)
    return asked


@pytest.mark.parametrize(
    ("route", "query"),
    [
        ("values", {"stations": "100971"}),
        ("values", {"stations": "100971", "format": "csv"}),
        ("statistics", {"stations": "100971", "aggregate": "mean", "by": "year"}),
        ("values", {"stations": "100971,100972", "timestamp": "2000-01-01/2012-01-01"}),
    ],
)
def test_a_request_of_too_many_files_is_refused_before_the_first(urls: list[str], route: str, query: dict) -> None:
    """The refusal names the files, the limit and the longest window that would fit."""
    params = PARAMETERS | {"timestamp": "1971-01-01/2020-01-01"} | query

    response = TestClient(app).get(f"/api/{route}", params=params)

    assert response.status_code == 400, response.text
    problem = response.json()
    assert (problem["limit"], problem["maximum"]) == ("files", 1000)
    assert problem["requested"] > 1000
    assert f"at most {problem['fits_days']:,} days" in problem["detail"]
    assert urls == []


def test_the_window_the_refusal_names_fits(urls: list[str]) -> None:
    """A week to a file: 1,000 files are about 19 years."""
    client = TestClient(app)
    params = PARAMETERS | {"stations": "100971", "timestamp": "1971-01-01/2020-01-01", "format": "csv"}
    days = client.get("/api/values", params=params).json()["fits_days"]

    assert 6900 < days <= 7000
    window = f"{dt.date(2020, 1, 1) - dt.timedelta(days=days - 1)}/2020-01-01"
    response = client.get("/api/values", params=params | {"timestamp": window})

    assert response.status_code == 200, response.text
    assert 990 <= len(urls) <= 1000


@pytest.mark.parametrize("route", ["interpolate", "summarize"])
def test_a_point_counts_the_nearest_stations_it_needs(urls: list[str], route: str) -> None:
    """An interpolation reads both stations here, a summary needs one."""
    params = PARAMETERS | {"latitude": 60.2, "longitude": 24.9, "timestamp": "2005-01-01/2020-01-01"}

    response = TestClient(app).get(f"/api/{route}", params=params)

    if route == "interpolate":
        assert response.json()["limit"] == "files", response.text
        assert urls == []
    else:
        assert response.status_code == 200, response.text


def test_no_limit_and_a_short_window_are_read(urls: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """0 switches the limit off."""
    monkeypatch.setenv("WD_RESTAPI_MAX_FILES", "0")
    params = PARAMETERS | {"stations": "100971", "timestamp": "2000-01-01/2020-01-01", "format": "csv"}

    response = TestClient(app).get("/api/values", params=params)

    assert response.status_code == 200, response.text
    assert len(urls) > 1000


def test_the_library_has_no_limit(urls: list[str]) -> None:
    """Python reads what it is asked for."""
    request = FmiObservationRequest(parameters=[("hourly", "data")], start="2000-01-01", end="2020-01-01")

    request.filter_by_station_id("100971").values().all()

    assert len(urls) > 1000


def test_a_request_without_dates_is_told_the_window_that_fits() -> None:
    """The whole record is read: the window named ends at the latest end the list states."""
    listed = pl.DataFrame({"station_id": ["1"], "end_timestamp": [dt.datetime(2020, 1, 1, tzinfo=dt.UTC)]})
    stations = SimpleNamespace(df=listed, start=None, end=None)
    values = SimpleNamespace(_count_files=lambda _ids, start, end: (end - start).days // 7)

    assert _days_that_fit(values, stations, ["1"], 1000) == 7006  # ty: ignore[invalid-argument-type]


@pytest.mark.usefixtures("urls")
def test_a_station_beside_the_point_is_interpolated_alone() -> None:
    """One station within the nearby radius answers, so its files are counted and not those of four."""
    params = PARAMETERS | {"latitude": 60.17, "longitude": 24.94, "timestamp": "2005-01-01/2020-01-01"}

    response = TestClient(app).get("/api/interpolate", params=params)

    assert response.status_code == 200, response.text
