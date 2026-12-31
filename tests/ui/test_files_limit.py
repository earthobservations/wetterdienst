# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The REST API refuses a request that would ask a provider for too many files, before the first (GH-5316)."""

from __future__ import annotations

import datetime as dt
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest
from starlette.testclient import TestClient

from wetterdienst.api import Wetterdienst
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation.api import ChmiObservationValues
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.ui.limits import _days_that_fit, check_files
from wetterdienst.ui.problems import ProblemError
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
    # an empty answer is asked for once more after a pause, which no test of the count waits for
    monkeypatch.setattr(fmi_api, "_AGAIN_AFTER_SECONDS", 0.0)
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
    # the files of the request: a few empty answers are asked for twice, under one address
    assert 990 <= len(set(urls)) <= 1000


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


def _count(case: dict, monkeypatch: pytest.MonkeyPatch) -> int:
    """Count the files of a case as `check_files` does, over a station list of its records."""
    # keys that two providers ask for before they list their stations: nothing is sent anywhere
    monkeypatch.setenv("WD_AUTH__AEMET", "stub")
    monkeypatch.setenv("WD_AUTH__CEDA", "user:password")
    request_class = Wetterdienst.resolve(case["provider"], case["network"])
    resolution = request_class.metadata[case["resolution"]]
    dataset = resolution[case["dataset"]] if "dataset" in case else resolution[0]
    names = case["parameters"] or [dataset.parameters[0].name]
    ids = [str(100000 + number) for number in range(len(case["stations"]))]

    def day(text: str | None) -> dt.datetime | None:
        return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC) if text else None

    rows = [
        {
            "station_id": station_id,
            "resolution": case["resolution"],
            "dataset": dataset.name,
            "name": "Stub",
            "state": None,
            "start_timestamp": day(record["start"]),
            "end_timestamp": day(record["end"]),
            "latitude": 60.0,
            "longitude": 25.0,
            "elevation": 1.0,
        }
        for station_id, record in zip(ids, case["stations"], strict=True)
    ]
    schema = {"start_timestamp": pl.Datetime("us", "UTC"), "end_timestamp": pl.Datetime("us", "UTC")}
    monkeypatch.setattr(request_class, "_all", lambda _: pl.LazyFrame(rows, schema_overrides=schema))
    parameters = [(case["resolution"], dataset.name, name) for name in names]
    dates = {"start": case["startDate"], "end": case["endDate"]} if case["startDate"] else {}
    stations = request_class(parameters=parameters, **dates).filter_by_station_id(ids)
    return stations.values()._count_files(ids, stations.start, stations.end)  # noqa: SLF001


#: the cases the app counts too (`app/app/utils/file-window.ts`), with the server's counts as its test reads them
COUNTED = json.loads((Path(__file__).parents[2] / "app" / "tests" / "fixtures" / "file-counts.json").read_text())


@pytest.mark.parametrize("case", COUNTED, ids=[case["name"] for case in COUNTED])
def test_the_app_counts_the_files_as_the_server_does(case: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app sizes its own date ranges by these counts, so they are the server's for stations of any records."""
    assert _count(case, monkeypatch) == case["files"]


@pytest.mark.parametrize(
    ("parameters", "files"),
    [
        # the gust's speed is read with its direction
        ([("data", "wind_direction_gust_max")], 2),
        ([("data", "wind_gust_max"), ("data", "wind_direction_gust_max")], 2),
    ],
)
def test_chmi_counts_the_gust_speed_read_with_its_daily_direction(
    parameters: list[tuple[str, str]], files: int
) -> None:
    """A daily gust direction is read with the speed's file, which is counted once."""
    request = ChmiObservationRequest(parameters=[("daily", *parameter) for parameter in parameters])
    values = ChmiObservationValues.__new__(ChmiObservationValues)
    values._sr = SimpleNamespace(request=request)  # noqa: SLF001  # ty: ignore[invalid-assignment]
    dataset = request.parameters[0].dataset

    assert values._files_of("0-20000-0-11518", dataset, list(dataset.parameters), None, None) == files  # noqa: SLF001


@pytest.mark.parametrize(
    ("dataset", "start", "files"),
    [
        # the first day of a climatological year is built from the last row of the year before
        ("temperature", "2015-01-01", 7),
        ("temperature", "2015-01-02", 6),
        ("rain", "2015-01-01", 6),
    ],
)
def test_metoffice_counts_the_year_before_a_climatological_year(
    dataset: str, start: str, files: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A daily temperature from 1 January reads the file of the year before as well."""
    case = {
        "provider": "metoffice",
        "network": "observation",
        "resolution": "daily",
        "dataset": dataset,
        "parameters": [],
        "stations": [{"start": "1990-01-01", "end": "2025-12-31"}],
        "startDate": start,
        "endDate": "2020-12-31",
    }

    assert _count(case, monkeypatch) == files


def test_a_refusal_does_not_advise_a_shorter_window_where_one_day_is_too_many() -> None:
    """Files that hold the whole record are asked for whatever the window is."""
    values = SimpleNamespace(_count_files=lambda _ids, _start, _end: 1100, _files_by_parameter=True)
    day = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    stations = SimpleNamespace(
        df=pl.DataFrame({"station_id": ["1"]}), values=lambda: values, start=day, end=day + dt.timedelta(days=1)
    )

    limits = SimpleNamespace(max_files=1000)

    with pytest.raises(ProblemError) as refused:
        check_files(stations, limits, nearest=1)  # ty: ignore[invalid-argument-type]

    assert str(refused.value.detail).endswith("Ask for fewer datasets or parameters.")
