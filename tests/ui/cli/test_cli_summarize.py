# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for CLI summarize command."""

import json

import pytest
from click.testing import CliRunner

from tests.conftest import assert_response_metadata, is_html_document
from wetterdienst.ui.cli import cli


@pytest.mark.remote
def test_cli_summarize_no_metadata_no_stations() -> None:
    """Test the CLI summarize command without metadata and stations."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            "--with-metadata=false",
            "--with-stations=false",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.stderr)
    response = json.loads(result.stdout)
    assert response.keys() == {"metadata", "values"}
    assert response["values"] == [
        {
            "station_id": "96a83f47",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": 6.8275,
            "distance": 6.97,
            "taken_station_id": "00072",
        },
        {
            "station_id": "96a83f47",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 8.7,
            "distance": 0.0,
            "taken_station_id": "00071",
        },
    ]


@pytest.mark.remote
def test_cli_summarize_geojson(metadata: dict) -> None:
    """Test CLI summarize with GeoJSON output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=geojson",
            # with_metadata now defaults to false; request it explicitly to test the metadata block
            "--with-metadata=true",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.stderr)
    response = json.loads(result.stdout)
    assert response.keys() == {"type", "metadata", "settings", "features"}
    assert_response_metadata(response["metadata"], metadata, with_metadata=True)
    assert {key: response[key] for key in ("type", "features")} == {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"station_id": "96a83f47", "name": "summary(48.2156,8.9784,759.0m)"},
                "geometry": {"type": "Point", "coordinates": [8.9784, 48.2156, 759.0]},
                "stations": [
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "00071",
                        "start_timestamp": "1986-11-01T00:00:00.000000+00:00",
                        "end_timestamp": "2019-12-31T00:00:00.000000+00:00",
                        "latitude": 48.2156,
                        "longitude": 8.9784,
                        "elevation": 759.0,
                        "name": "Albstadt-Badkap",
                        "region": "Baden-Württemberg",
                        "wmo_id": None,
                        "wigos_id": None,
                        "icao_id": None,
                        "distance": 0.0,
                        "elevation_difference": 0.0,
                    },
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "00072",
                        "start_timestamp": "1978-09-01T00:00:00.000000+00:00",
                        "end_timestamp": "1995-05-31T00:00:00.000000+00:00",
                        "latitude": 48.2766,
                        "longitude": 9.0001,
                        "elevation": 794.0,
                        "name": "Albstadt-Onstmettingen",
                        "region": "Baden-Württemberg",
                        "wmo_id": None,
                        "wigos_id": None,
                        "icao_id": None,
                        "distance": 6.97,
                        "elevation_difference": -35.0,
                    },
                ],
                "values": [
                    {
                        "station_id": "96a83f47",
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": "temperature_air_mean_2m",
                        "timestamp": "1986-10-31T00:00:00.000000+00:00",
                        "value": 6.8275,
                        "distance": 6.97,
                        "taken_station_id": "00072",
                    },
                    {
                        "station_id": "96a83f47",
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": "temperature_air_mean_2m",
                        "timestamp": "1986-11-01T00:00:00.000000+00:00",
                        "value": 8.7,
                        "distance": 0.0,
                        "taken_station_id": "00071",
                    },
                ],
            },
        ],
    }


@pytest.mark.remote
def test_cli_summarize_custom_units() -> None:
    """Test CLI summarize with custom units."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            '--unit-targets={"temperature": "degree_fahrenheit"}',
            "--with-metadata=false",
            "--with-stations=false",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.stderr)
    response = json.loads(result.stdout)
    assert response.keys() == {"metadata", "values"}
    assert response["values"] == [
        {
            "station_id": "96a83f47",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": 44.2895,
            "distance": 6.97,
            "taken_station_id": "00072",
        },
        {
            "station_id": "96a83f47",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 47.66,
            "distance": 0.0,
            "taken_station_id": "00071",
        },
    ]


@pytest.mark.remote
@pytest.mark.parametrize(
    "fmt",
    [
        "png",
        "jpg",
        "svg",
    ],
)
def test_cli_summarize_image(fmt: str) -> None:
    """Test the summarize command with image formats."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            f"--format={fmt}",
        ],
    )
    assert result.exit_code == 0


@pytest.mark.remote
def test_cli_summarize_image_html() -> None:
    """Test the summarize command with HTML format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--timestamp=2020-06-30",
            "--station=01048",
            "--format=html",
        ],
    )
    assert result.exit_code == 0
    assert is_html_document(result.output)


@pytest.mark.remote
def test_cli_summarize_image_pdf() -> None:
    """Test the summarize command with PDF format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--timestamp=2020-06-30",
            "--station=01048",
            "--format=pdf",
        ],
    )
    assert result.exit_code == 0


@pytest.mark.remote
def test_cli_summarize_start_date_end_date() -> None:
    """Test --start/--end as alternative to --timestamp interval in summarize."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--start=1986-10-31",
            "--end=1986-11-01",
            "--format=json",
            "--with-metadata=false",
            "--with-stations=false",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.output)
    response = json.loads(result.stdout)
    dates = [v["timestamp"][:10] for v in response["values"]]
    assert "1986-10-31" in dates
    assert "1986-11-01" in dates


@pytest.mark.remote
def test_cli_summarize_end_date_only() -> None:
    """Test --end without --start (treated as single-point date) in summarize."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--end=1986-11-01",
            "--format=json",
            "--with-metadata=false",
            "--with-stations=false",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.output)
    response = json.loads(result.stdout)
    assert response["values"][0]["timestamp"].startswith("1986-11-01")


def test_cli_summarize_missing_date() -> None:
    """Test that summarize raises an error when no date is provided."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
        ],
    )
    assert result.exit_code != 0
    assert "Provide either --timestamp or --start" in result.output


def test_cli_summarize_date_and_start_date_conflict() -> None:
    """Test that --timestamp and --start together raise an error in summarize."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "summarize",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31",
            "--start=1986-10-31",
        ],
    )
    assert result.exit_code != 0
    assert "Use either --timestamp or --start" in result.output
