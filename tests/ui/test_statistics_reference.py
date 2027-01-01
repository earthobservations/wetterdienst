# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`reference` and `normals` of `statistics` over REST and the command line (GH-4797)."""

from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from tests.model.statistics_stub import at, serve_custom
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui.cli import cli
from wetterdienst.ui.limits import _count_second_files
from wetterdienst.ui.restapi import app

if TYPE_CHECKING:
    from collections.abc import Mapping

client = TestClient(app)
ID = "01048"
PARAMS: Mapping[str, str] = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary/temperature_air_mean_2m",
    "stations": ID,
    "aggregate": "mean",
    "reference": "1991/2020",
}


@pytest.fixture(autouse=True)
def served(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve 1.0 on every day of the reference years and 2.0 in July 2024."""
    days = [dt.date(1991, 1, 1) + dt.timedelta(days=n) for n in range(10958)]
    readings = {at(d.year, d.month, d.day): 1.0 for d in days}
    readings |= {at(2024, 7, day): 2.0 for day in range(1, 32)}
    serve_custom(monkeypatch, {ID: readings})


def test_rest_answers_the_anomaly() -> None:
    """The group holds the normal and the anomaly, the block what was asked, the series how complete it is."""
    response = client.get("/api/v1/statistics", params={**PARAMS, "by": "year,month", "timestamp": "2024-07"})
    assert response.status_code == 200, response.text
    body = response.json()
    [series] = body["series"]
    [group] = series["groups"]
    assert (group["mean"], group["normal"], group["anomaly"]) == (2.0, 1.0, 1.0)
    assert series["reference"]["years_used_min"] == 30
    assert body["metadata"]["search"]["options"]["reference"] == "1991/2020"
    assert "not homogenised" in body["metadata"]["processing_note"]


def test_rest_answers_the_normals_alone() -> None:
    """The stations are chosen by the reference years, and the window of the block is those."""
    response = client.get("/api/v1/statistics", params={**PARAMS, "by": "month", "normals": "true"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert [group["normal"] for group in body["series"][0]["groups"]] == [1.0] * 12
    assert body["metadata"]["request"]["start"].startswith("1991-01-01")
    assert body["metadata"]["request"]["end"].startswith("2020-12-31")


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"by": "month", "normals": "true", "timestamp": "2024"}, 422),
        ({"by": "month"}, 422),
        ({"by": "year", "reference": "1991-2020"}, 422),
    ],
)
def test_rest_refuses(params: dict[str, Any], status: int) -> None:
    """A text that cannot be read or options that do not go together are refused with a 422."""
    response = client.get("/api/v1/statistics", params={**PARAMS, **params})
    assert response.status_code == status, response.text


def test_the_command_line_takes_both() -> None:
    """`--reference` and `--normals` are those of REST."""
    result = CliRunner().invoke(
        cli,
        [
            "statistics",
            "--provider=dwd",
            "--network=observation",
            f"--parameters={PARAMS['parameters']}",
            f"--stations={ID}",
            "--aggregate=mean",
            "--by=month",
            "--reference=1991/2020",
            "--normals",
        ],
    )
    assert result.exit_code == 0, result.output
    assert [group["normal"] for group in json.loads(result.stdout)["series"][0]["groups"]] == [1.0] * 12


@pytest.mark.parametrize(("variable", "limit"), [("WD_RESTAPI_MAX_STREAM_ROWS", "500"), ("WD_RESTAPI_MAX_ROWS", "500")])
def test_the_reference_years_count_against_the_rows(monkeypatch: pytest.MonkeyPatch, variable: str, limit: str) -> None:
    """A month of 2024 is within 500 rows, its reference years are not."""
    monkeypatch.setenv(variable, limit)
    if variable == "WD_RESTAPI_MAX_ROWS":
        monkeypatch.setenv("WD_RESTAPI_MAX_STREAM_ROWS", limit)
    params = {**PARAMS, "by": "year,month", "timestamp": "2024-07"}
    without = {key: value for key, value in params.items() if key != "reference"}
    assert client.get("/api/v1/statistics", params=without).status_code == 200
    response = client.get("/api/v1/statistics", params=params)
    assert response.status_code == 400, response.text
    assert response.json()["type"].endswith("limit-exceeded")
    assert "reference" in response.json()["detail"]


def test_rest_normals_with_periods() -> None:
    """`periods` does not narrow the reference years."""
    response = client.get(
        "/api/v1/statistics", params={**PARAMS, "by": "month", "normals": "true", "periods": "recent"}
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["series"][0]["groups"]) == 12


def test_compact_says_how_complete_the_reference_is() -> None:
    """The series table holds what `series[].reference` of the JSON does."""
    response = client.get(
        "/api/v1/statistics", params={**PARAMS, "by": "year,month", "timestamp": "2024-07", "format": "compact"}
    )
    assert "years_needed,years_used_min,years_used_max,reference_complete" in response.text
    assert "24,30,30,true" in response.text


def test_the_reference_years_of_a_station_that_is_not_read_are_not_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nine stations of an area closed after 2019: the request reads one, and is held to its rows alone."""
    days = [dt.date(1991, 1, 1) + dt.timedelta(days=n) for n in range(13149)]
    readings = {at(d.year, d.month, d.day): 1.0 for d in days}
    serve_custom(monkeypatch, {f"{number:05d}": readings for number in range(1, 11)})
    catalogue = DwdObservationRequest._all  # noqa: SLF001
    end = pl.when(pl.col("station_id") == "00001").then(pl.lit(at(2026, 12, 31))).otherwise(pl.lit(at(2019, 12, 31)))
    monkeypatch.setattr(
        DwdObservationRequest,
        "_all",
        lambda self: catalogue(self).with_columns(end.cast(pl.Datetime("us", "UTC")).alias("end_timestamp")),
    )
    monkeypatch.setenv("WD_RESTAPI_MAX_STREAM_ROWS", "30000")
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "1000")
    params = {key: value for key, value in PARAMS.items() if key != "stations"}
    area = {"latitude": 53.5, "longitude": 10.0, "distance": 100, "by": "year,month", "timestamp": "2024-07"}
    response = client.get("/api/v1/statistics", params={**params, **area})
    assert response.status_code == 200, response.text
    assert [series["station_id"] for series in response.json()["series"]] == ["00001"]


def _serve_area(monkeypatch: pytest.MonkeyPatch, open_station: str, until: dt.datetime) -> None:
    """Serve nine stations, of which all but `open_station` end `until`."""
    days = [dt.date(1991, 1, 1) + dt.timedelta(days=n) for n in range(13149)]
    readings = {at(d.year, d.month, d.day): 1.0 for d in days}
    serve_custom(monkeypatch, {f"{number:05d}": readings for number in range(1, 10)})
    catalogue = DwdObservationRequest._all  # noqa: SLF001
    end = pl.when(pl.col("station_id") == open_station).then(pl.lit(at(2026, 12, 31))).otherwise(pl.lit(until))
    monkeypatch.setattr(
        DwdObservationRequest,
        "_all",
        lambda self: catalogue(self).with_columns(end.cast(pl.Datetime("us", "UTC")).alias("end_timestamp")),
    )
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "1000")


@pytest.mark.parametrize(
    "selection",
    [
        {"stations": ",".join(f"{number:05d}" for number in range(1, 10))},
        {"latitude": 53.5, "longitude": 10.0, "rank": 3},
    ],
)
def test_the_reference_years_of_closed_stations_are_not_counted(
    monkeypatch: pytest.MonkeyPatch, selection: dict[str, Any]
) -> None:
    """Named or ranked, a station with no rows in the window is not read for the reference years."""
    _serve_area(monkeypatch, "00001", at(2019, 12, 31))
    monkeypatch.setenv("WD_RESTAPI_MAX_STREAM_ROWS", "30000")
    params = {key: value for key, value in PARAMS.items() if key != "stations"}
    response = client.get(
        "/api/v1/statistics", params={**params, **selection, "by": "year,month", "timestamp": "2024-07"}
    )
    assert response.status_code == 200, response.text


def test_a_ranked_request_is_charged_the_reference_years_of_the_station_it_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The nearest station ends in 1991: it takes no place, and the next one's thirty years are counted."""
    _serve_area(monkeypatch, "00002", at(1991, 12, 31))
    monkeypatch.setenv("WD_RESTAPI_MAX_STREAM_ROWS", "5000")
    params = {key: value for key, value in PARAMS.items() if key != "stations"}
    area = {"latitude": 53.5, "longitude": 10.0, "rank": 1, "by": "year,month", "timestamp": "2024-07"}
    response = client.get("/api/v1/statistics", params={**params, **area})
    assert response.status_code == 400, response.text
    assert "reference years" in response.text


@pytest.mark.parametrize(
    ("window", "counted"),
    [
        ((1995, 2024), 4),
        ((1981, 2030), 0),
        ((2024, 2024), 30),
        # the window ends at the start of its last day, so that year is counted again: too many, never too few
        ((2000, 2010), 20),
    ],
)
def test_the_files_of_the_years_both_windows_hold_are_counted_once(window: tuple[int, int], counted: int) -> None:
    """A reader of one file a year asks a shared year once, whichever window it is in."""

    class Values:
        def _count_files(self, ids: list[str], start: dt.datetime, end: dt.datetime) -> int:
            return len(ids) * (end.year - start.year + 1)

    also = SimpleNamespace(df=pl.DataFrame({"station_id": [ID]}), start=at(1991, 1, 1), end=at(2020, 12, 31))
    also.values = Values
    assert _count_second_files(also, at(window[0], 1, 1), at(window[1], 12, 31)) == counted
