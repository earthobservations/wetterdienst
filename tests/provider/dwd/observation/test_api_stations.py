# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for DWD observation stations."""

import datetime as dt
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from dirty_equals import IsDatetime, IsDict
from polars.testing import assert_frame_equal

from tests.conftest import skip_if_upstream_unavailable
from wetterdienst import Settings
from wetterdienst.provider.dwd.observation import (
    DwdObservationMetadata,
)
from wetterdienst.provider.dwd.observation.api import DwdObservationRequest

# the id columns are null for DWD, and a column of nulls only is of no type until it is given one
STATION_ID_DTYPES = {"wmo_id": pl.String, "wigos_id": pl.String, "icao_id": pl.String}


@pytest.fixture
def expected_df() -> pl.DataFrame:
    """Provide expected DataFrame for station."""
    return pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": "00001",
                "start_timestamp": dt.datetime(1937, 1, 1, tzinfo=ZoneInfo("UTC")),
                "end_timestamp": dt.datetime(1986, 6, 30, tzinfo=ZoneInfo("UTC")),
                "latitude": 47.8413,
                "longitude": 8.8493,
                "elevation": 478.0,
                "name": "Aach",
                "region": "Baden-Württemberg",
                "wmo_id": None,
                "wigos_id": None,
                "icao_id": None,
            },
        ],
        schema_overrides=STATION_ID_DTYPES,
        orient="row",
    )


@pytest.fixture
def expected_df_name() -> pl.DataFrame:
    """Provide expected DataFrame for the single best name match of "Aach" (rank defaults to 1)."""
    return pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": "00001",
                "start_timestamp": dt.datetime(1937, 1, 1, tzinfo=ZoneInfo("UTC")),
                "end_timestamp": dt.datetime(1986, 6, 30, tzinfo=ZoneInfo("UTC")),
                "latitude": 47.8413,
                "longitude": 8.8493,
                "elevation": 478.0,
                "name": "Aach",
                "region": "Baden-Württemberg",
                "wmo_id": None,
                "wigos_id": None,
                "icao_id": None,
            },
        ],
        schema_overrides=STATION_ID_DTYPES,
        orient="row",
    )


@pytest.mark.remote
def test_dwd_observations_stations_filter(default_settings: Settings, expected_df: pl.DataFrame) -> None:
    """Test fetching of DWD observation stations with filter by station id."""
    # Existing combination of parameters
    request = DwdObservationRequest(
        parameters=("daily", "climate_summary"),
        periods="historical",
        settings=default_settings,
    ).filter_by_station_id(station_id=("00001",))
    given_df = request.df
    assert_frame_equal(given_df, expected_df)


@pytest.mark.remote
def test_dwd_observations_urban_stations(default_settings: Settings) -> None:
    """Test fetching of DWD observation urban stations."""
    request = DwdObservationRequest(
        parameters=[("hourly", "urban_air_temperature")],
        periods="historical",
        settings=default_settings,
    ).all()
    assert request.station_id.to_list() == ["00399", "13667", "15811", "15818", "19711", "19844"]


@pytest.mark.remote
def test_dwd_observations_stations_filter_name(default_settings: Settings, expected_df_name: pl.DataFrame) -> None:
    """Test fetching of DWD observation stations with filter by name."""
    # Existing combination of parameters
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary")],
        periods="historical",
        settings=default_settings,
    ).filter_by_name(name="Aach")
    given_df = request.df
    assert_frame_equal(given_df, expected_df_name)


@pytest.mark.remote
def test_dwd_observations_stations_filter_name_rank(default_settings: Settings) -> None:
    """A bare place name matches its stations (WRatio) and `rank` caps the number returned."""
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary")],
        periods="historical",
        settings=default_settings,
    ).filter_by_name(name="Kiel", rank=2)
    names = request.df.get_column("name").to_list()
    assert len(names) == 2
    assert all("Kiel" in name for name in names)


# TODO: move this test to test_io.py
@pytest.mark.remote
def test_dwd_observations_stations_geojson(default_settings: Settings) -> None:
    """Test fetching of DWD observation stations."""
    # Existing combination of parameters
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary")],
        periods="historical",
        settings=default_settings,
    ).filter_by_station_id(station_id=("00001",))
    assert not request.df.is_empty()
    geojson = request.to_ogc_feature_collection()
    assert geojson.keys() == {"type", "features"}
    properties = geojson["features"][0]["properties"]
    geometry = geojson["features"][0]["geometry"]
    assert properties == {
        "resolution": "daily",
        "dataset": "climate_summary",
        "station_id": "00001",
        "start_timestamp": "1937-01-01T00:00:00.000000+00:00",
        "end_timestamp": "1986-06-30T00:00:00.000000+00:00",
        "name": "Aach",
        "region": "Baden-Württemberg",
        "wmo_id": None,
        "wigos_id": None,
        "icao_id": None,
    }
    assert geometry == {
        "type": "Point",
        "coordinates": [8.8493, 47.8413, 478.0],
    }


@pytest.mark.remote
def test_dwd_observations_stations_minute_1(default_settings: Settings) -> None:
    """Test fetching of DWD observation stations."""
    # Existing combination of parameters
    request = DwdObservationRequest(
        parameters=[("minute_1", "precipitation")],
        periods="historical",
        settings=default_settings,
    ).filter_by_station_id("00003")
    given_df = request.df
    expected_df = pl.DataFrame(
        [
            {
                "resolution": "1_minute",
                "dataset": "precipitation",
                "station_id": "00003",
                "start_timestamp": dt.datetime(1829, 6, 1, tzinfo=ZoneInfo("UTC")),
                "end_timestamp": dt.datetime(2012, 4, 6, tzinfo=ZoneInfo("UTC")),
                "latitude": 50.7827,
                "longitude": 6.0941,
                "elevation": 202.0,
                "name": "Aachen",
                "region": "Nordrhein-Westfalen",
                "wmo_id": "10501",
                "wigos_id": None,
                "icao_id": None,
            },
        ],
        schema_overrides=STATION_ID_DTYPES,
        orient="row",
    )
    assert_frame_equal(given_df, expected_df)


@pytest.mark.remote
def test_dwd_observations_stations_name_with_comma() -> None:
    """Test fetching of DWD observation stations."""
    request = DwdObservationRequest(
        parameters=[("monthly", "kl")],
        periods="recent",
    )
    stations = request.all()
    stations = stations.df.filter(pl.col("station_id").is_in(["00314", "03164", "06272"]))
    assert stations.to_dicts() == [
        IsDict(
            {
                "resolution": "monthly",
                "dataset": "climate_summary",
                "station_id": "00314",
                "start_timestamp": dt.datetime(1881, 1, 1, 0, 0, tzinfo=ZoneInfo(key="UTC")),
                "end_timestamp": IsDatetime,
                "latitude": 51.1604,
                "longitude": 14.5042,
                "elevation": 234.0,
                "name": "Kubschütz, Kr. Bautzen",
                "region": "Sachsen",
                "wmo_id": None,
                "wigos_id": "0-276-3-314",
                "icao_id": None,
            },
        ),
        IsDict(
            {
                "resolution": "monthly",
                "dataset": "climate_summary",
                "station_id": "03164",
                "start_timestamp": dt.datetime(1881, 1, 1, 0, 0, tzinfo=ZoneInfo(key="UTC")),
                "end_timestamp": IsDatetime,
                "latitude": 50.8492,
                "longitude": 8.7745,
                "elevation": 187.0,
                "name": "Cölbe, Kr. Marburg-Biedenkopf",
                "region": "Hessen",
                "wmo_id": None,
                "wigos_id": "0-276-3-3164",
                "icao_id": None,
            },
        ),
        IsDict(
            {
                "resolution": "monthly",
                "dataset": "climate_summary",
                "station_id": "06272",
                "start_timestamp": dt.datetime(2004, 10, 1, 0, 0, tzinfo=ZoneInfo(key="UTC")),
                "end_timestamp": IsDatetime,
                "latitude": 50.8426,
                "longitude": 10.2518,
                "elevation": 284.0,
                "name": "Salzungen, Bad-Gräfen-Nitzendorf",
                "region": "Thüringen",
                "wmo_id": None,
                "wigos_id": "0-276-3-6272",
                "icao_id": None,
            },
        ),
    ]


@pytest.mark.remote
def test_dwd_observation_stations() -> None:
    """Test fetching of DWD observation stations."""
    skip_resolutions = [DwdObservationMetadata.minute_1]
    failed = []
    outages = []
    for resolution in DwdObservationMetadata:
        if resolution in skip_resolutions:
            continue
        for dataset in resolution:
            try:
                with skip_if_upstream_unavailable():
                    DwdObservationRequest(parameters=dataset).all()
            except pytest.skip.Exception:
                # collected rather than let out: a skip here would also drop the datasets that failed
                # for a reason of their own before it, and never ask for the ones after it
                outages.append(f"{resolution} - {dataset}")
            except Exception:  # noqa: BLE001
                failed.append(f"{resolution} - {dataset}")
    assert not failed
    if outages:
        pytest.skip(f"upstream did not answer for {outages}")
