# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the CLI command `interpolate`."""

import json
import logging
from io import BytesIO

import pytest
from click.testing import CliRunner
from dirty_equals import IsStr

from tests.conftest import assert_response_metadata, is_html_document
from tests.provider.value_stubs import ghcnh_inventory
from wetterdienst.ui.cli import cli
from wetterdienst.util.network import File


@pytest.mark.remote
def test_cli_interpolate_no_metadata_no_stations() -> None:
    """Test the CLI interpolate command without metadata and stations."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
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
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": 6.6207,
            "distance_mean": 20.61,
            "taken_station_ids": ["00072", "02638", "04703", "04300", "03518"],
        },
        {
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 8.7,
            "distance_mean": 0.0,
            "taken_station_ids": ["00071"],
        },
    ]


@pytest.mark.remote
def test_cli_interpolate_with_metadata_with_stations(metadata: dict) -> None:
    """Test the interpolate command with metadata and stations."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            "--with-metadata=true",
            "--with-stations=true",
        ],
    )
    if result.exit_code != 0:
        raise ChildProcessError(result.stderr)
    response = json.loads(result.stdout)
    assert response.keys() == {"metadata", "settings", "stations", "values"}
    assert_response_metadata(response["metadata"], metadata, with_metadata=True)
    assert response["stations"] == [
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
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "02638",
            "start_timestamp": "1947-01-01T00:00:00.000000+00:00",
            "end_timestamp": IsStr,
            "latitude": 48.1054,
            "longitude": 8.7548,
            "elevation": 974.0,
            "name": "Klippeneck",
            "region": "Baden-Württemberg",
            "wmo_id": "10818",
            "wigos_id": None,
            "icao_id": None,
            "distance": 20.62,
            "elevation_difference": -215.0,
        },
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "03518",
            "start_timestamp": "1971-01-01T00:00:00.000000+00:00",
            "end_timestamp": "1993-12-31T00:00:00.000000+00:00",
            "latitude": 47.976,
            "longitude": 8.9101,
            "elevation": 793.0,
            "name": "Neuhausen ob Eck",
            "region": "Baden-Württemberg",
            "wmo_id": "10921",
            "wigos_id": None,
            "icao_id": None,
            "distance": 27.12,
            "elevation_difference": -34.0,
        },
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "04300",
            "start_timestamp": "1957-02-01T00:00:00.000000+00:00",
            "end_timestamp": IsStr,
            "latitude": 48.1815,
            "longitude": 8.6356,
            "elevation": 589.0,
            "name": "Rottweil",
            "region": "Baden-Württemberg",
            "wmo_id": None,
            "wigos_id": "0-276-3-4300",
            "icao_id": None,
            "distance": 25.69,
            "elevation_difference": 170.0,
        },
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "04703",
            "start_timestamp": "1951-01-01T00:00:00.000000+00:00",
            "end_timestamp": IsStr,
            "latitude": 48.0719,
            "longitude": 9.1943,
            "elevation": 581.0,
            "name": "Sigmaringen-Laiz",
            "region": "Baden-Württemberg",
            "wmo_id": None,
            "wigos_id": "0-276-3-4703",
            "icao_id": None,
            "distance": 22.63,
            "elevation_difference": 178.0,
        },
    ]


@pytest.mark.remote
def test_cli_interpolate_geojson(metadata: dict) -> None:
    """Test the interpolate command with GeoJSON format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=geojson",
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
                "properties": {"station_id": "4fde7164", "name": "interpolation(48.2156,8.9784,759.0m)"},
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
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "02638",
                        "start_timestamp": "1947-01-01T00:00:00.000000+00:00",
                        "end_timestamp": IsStr,
                        "latitude": 48.1054,
                        "longitude": 8.7548,
                        "elevation": 974.0,
                        "name": "Klippeneck",
                        "region": "Baden-Württemberg",
                        "wmo_id": "10818",
                        "wigos_id": None,
                        "icao_id": None,
                        "distance": 20.62,
                        "elevation_difference": -215.0,
                    },
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "03518",
                        "start_timestamp": "1971-01-01T00:00:00.000000+00:00",
                        "end_timestamp": "1993-12-31T00:00:00.000000+00:00",
                        "latitude": 47.976,
                        "longitude": 8.9101,
                        "elevation": 793.0,
                        "name": "Neuhausen ob Eck",
                        "region": "Baden-Württemberg",
                        "wmo_id": "10921",
                        "wigos_id": None,
                        "icao_id": None,
                        "distance": 27.12,
                        "elevation_difference": -34.0,
                    },
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "04300",
                        "start_timestamp": "1957-02-01T00:00:00.000000+00:00",
                        "end_timestamp": IsStr,
                        "latitude": 48.1815,
                        "longitude": 8.6356,
                        "elevation": 589.0,
                        "name": "Rottweil",
                        "region": "Baden-Württemberg",
                        "wmo_id": None,
                        "wigos_id": "0-276-3-4300",
                        "icao_id": None,
                        "distance": 25.69,
                        "elevation_difference": 170.0,
                    },
                    {
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "station_id": "04703",
                        "start_timestamp": "1951-01-01T00:00:00.000000+00:00",
                        "end_timestamp": IsStr,
                        "latitude": 48.0719,
                        "longitude": 9.1943,
                        "elevation": 581.0,
                        "name": "Sigmaringen-Laiz",
                        "region": "Baden-Württemberg",
                        "wmo_id": None,
                        "wigos_id": "0-276-3-4703",
                        "icao_id": None,
                        "distance": 22.63,
                        "elevation_difference": 178.0,
                    },
                ],
                "values": [
                    {
                        "station_id": "4fde7164",
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": "temperature_air_mean_2m",
                        "timestamp": "1986-10-31T00:00:00.000000+00:00",
                        "value": 6.6207,
                        "distance_mean": 20.61,
                        "taken_station_ids": ["00072", "02638", "04703", "04300", "03518"],
                    },
                    {
                        "station_id": "4fde7164",
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": "temperature_air_mean_2m",
                        "timestamp": "1986-11-01T00:00:00.000000+00:00",
                        "value": 8.7,
                        "distance_mean": 0.0,
                        "taken_station_ids": ["00071"],
                    },
                ],
            },
        ],
    }


@pytest.mark.remote
def test_cli_interpolate_interpolation_station_distance() -> None:
    """Test the interpolate command with interpolation station distance."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            '--interpolation-station-distance={"temperature_air_mean_2m": 10}',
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
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": None,
            "distance_mean": None,
            "taken_station_ids": [],
        },
        {
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 8.7,
            "distance_mean": 0.0,
            "taken_station_ids": ["00071"],
        },
    ]


@pytest.mark.remote
def test_cli_interpolate_dont_use_nearby_station() -> None:
    """Test the interpolate command with don't use nearby station."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            "--use-nearby-station-distance=0",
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
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": 6.6207,
            "distance_mean": 20.61,
            "taken_station_ids": ["00072", "02638", "04703", "04300", "03518"],
        },
        {
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 8.7,
            "distance_mean": 0.0,
            "taken_station_ids": ["00071"],
        },
    ]


@pytest.mark.remote
def test_cli_interpolate_custom_units() -> None:
    """Test CLI interpolate with custom units."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            """--unit-targets={"temperature": "degree_fahrenheit"}""",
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
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-10-31T00:00:00.000000+00:00",
            "value": 43.9172,
            "distance_mean": 20.61,
            "taken_station_ids": ["00072", "02638", "04703", "04300", "03518"],
        },
        {
            "station_id": "4fde7164",
            "resolution": "daily",
            "dataset": "climate_summary",
            "parameter": "temperature_air_mean_2m",
            "timestamp": "1986-11-01T00:00:00.000000+00:00",
            "value": 47.66,
            "distance_mean": 0.0,
            "taken_station_ids": ["00071"],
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
def test_cli_interpolate_image(fmt: str) -> None:
    """Test the interpolate command with image format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31/1986-11-01",
            "--format=json",
            f"--format={fmt}",
        ],
    )
    assert result.exit_code == 0


@pytest.mark.remote
def test_cli_interpolate_image_html() -> None:
    """Test the interpolate command with HTML format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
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
def test_cli_interpolate_image_pdf() -> None:
    """Test the interpolate command with PDF format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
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
def test_cli_interpolate_start_date_end_date() -> None:
    """Test --start/--end as alternative to --timestamp interval in interpolate."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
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
def test_cli_interpolate_end_date_only() -> None:
    """Test --end without --start (treated as single-point date) in interpolate."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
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


def test_cli_interpolate_negative_radius() -> None:
    """Test that a negative radius is reported as a bad parameter, not as a traceback."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31",
            "--interpolation-station-distance-homogeneous=-1",
        ],
    )
    assert result.exit_code != 0
    assert "greater than or equal to 0" in result.output


def test_cli_interpolate_unknown_station_distance_parameter() -> None:
    """Test that a station distance for a name that is not a canonical parameter is reported.

    It used to be accepted and never read, so the parameter the user meant kept its default radius.
    """
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31",
            '--interpolation-station-distance={"temperature_air_median": 10}',
        ],
    )
    assert result.exit_code != 0
    assert "not in the canonical parameters" in result.output


def test_cli_interpolate_missing_date() -> None:
    """Test that interpolate raises an error when no date is provided."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
        ],
    )
    assert result.exit_code != 0
    assert "Provide either --timestamp or --start" in result.output


def test_cli_interpolate_date_and_start_date_conflict() -> None:
    """Test that --timestamp and --start together raise an error in interpolate."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "interpolate",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--station=00071",
            "--timestamp=1986-10-31",
            "--start=1986-10-31",
        ],
    )
    assert result.exit_code != 0
    assert "Use either --timestamp or --start" in result.output


@pytest.mark.parametrize("command", ["interpolate", "summarize"])
def test_cli_estimate_at_a_station_without_position(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, command: str
) -> None:
    """An estimate at a station without a position is refused in one line, not a traceback (GH-2380).

    BOGUS AUSTRIAN, as `ghcnh-station-list.csv` lists it, has no position since GH-2380.
    """
    station_list = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        "AUM00011158,47.117,13.733,-999.0,,BOGUS AUSTRIAN,,,11158,,AT\n"
    )

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = {
            "ghcnh-station-list.csv": station_list,
            "ghcnh-inventory.txt": ghcnh_inventory(station_list).decode(),
        }
        return File(url=url, content=BytesIO(content[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                command,
                "--provider=noaa",
                "--network=ghcn",
                "--parameters=hourly/data/temperature_air_2m",
                "--station=AUM00011158",
                "--timestamp=1938-01-02",
            ],
        )
    # a usage error, as the REST API answers it with a 4xx (GH-2426)
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith("\n\nError: station AUM00011158 has no position to interpolate or summarize at\n")
    assert not caplog.records
