# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for CLI values command."""

import datetime as dt
import json
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from click.testing import CliRunner, Result
from dirty_equals import IsInstance, IsStr

from tests.conftest import IS_WINDOWS, assert_response_metadata, is_html_document
from wetterdienst.exceptions import (
    DownloadError,
    IssueNotFoundError,
    LocationOutOfRangeError,
    NoParametersFoundError,
    NoStationsWithElevationError,
    ParameterNotCarriedError,
    StationNotFoundError,
    WetterdienstError,
)
from wetterdienst.ui.cli import cli

SETTINGS_VALUES = (
    (
        "dwd",
        "observation",
        ["--parameters=daily/kl", "--timestamp=2020-06-30"],
        "01048",
        "Dresden-Klotzsche",
    ),
    (
        "dwd",
        "mosmix",
        [
            "--parameters=hourly/large",
            f"--timestamp={dt.datetime.strftime(dt.datetime.now(ZoneInfo('UTC')) + dt.timedelta(days=2), '%Y-%m-%d')}",
        ],
        "10488",
        "DRESDEN",
    ),
    (
        "dwd",
        "dmo",
        [
            "--parameters=hourly/icon",
            f"--timestamp={dt.datetime.strftime(dt.datetime.now(ZoneInfo('UTC')) + dt.timedelta(days=2), '%Y-%m-%d')}",
        ],
        "10488",
        "DRESDEN",
    ),
    (
        "dwd",
        "dmo",
        [
            "--parameters=hourly/icon",
            "--lead-time=long",
            f"--timestamp={dt.datetime.strftime(dt.datetime.now(ZoneInfo('UTC')) + dt.timedelta(days=5), '%Y-%m-%d')}",
        ],
        "10488",
        "DRESDEN",
    ),
)


def invoke_wetterdienst_values_static(
    provider: str,
    network: str,
    setting: list,
    station: str,
    fmt: str = "json",
    additional: list | None = None,
) -> Result:
    """Invoke CLI."""
    runner = CliRunner()
    return runner.invoke(
        cli,
        [
            "values",
            f"--provider={provider}",
            f"--network={network}",
            f"--stations={station}",
            f"--format={fmt}",
            "--shape=long",
        ]
        + setting
        + (additional or []),
    )


def invoke_wetterdienst_values_static_wide(
    provider: str,
    network: str,
    setting: list,
    station: str,
    fmt: str = "json",
    additional: list | None = None,
) -> Result:
    """Invoke CLI with wide format."""
    runner = CliRunner()
    return runner.invoke(
        cli,
        [
            "values",
            f"--provider={provider}",
            f"--network={network}",
            f"--stations={station}",
            "--shape=wide",
            f"--format={fmt}",
        ]
        + setting
        + (additional or []),
    )


def invoke_wetterdienst_values_export_wide(
    provider: str,
    network: str,
    setting: list,
    station: str,
    target: str,
) -> Result:
    """Invoke CLI with wide format."""
    runner = CliRunner()
    return runner.invoke(
        cli,
        [
            "values",
            f"--provider={provider}",
            f"--network={network}",
            f"--stations={station}",
            "--shape=wide",
            f"--target={target}",
            *setting,
        ],
    )


def invoke_wetterdienst_values_filter_by_rank(
    provider: str,
    network: str,
    setting: list,
    fmt: str = "json",
    additional: list | None = None,
) -> Result:
    """Invoke CLI with rank filter."""
    runner = CliRunner()
    return runner.invoke(
        cli,
        [
            "values",
            f"--provider={provider}",
            f"--network={network}",
            "--latitude=51.1280",
            "--longitude=13.7543",
            "--rank=10",
            "--shape=wide",
            f"--format={fmt}",
        ]
        + setting
        + (additional or []),
    )


@pytest.mark.remote
@pytest.mark.parametrize(
    "setting",
    SETTINGS_VALUES,
)
def test_cli_values_json_wide(setting: list) -> None:
    """Test JSON export in wide format."""
    provider, network, setting, station_id, _station_name = setting
    result = invoke_wetterdienst_values_static_wide(
        provider=provider,
        network=network,
        setting=setting,
        station=station_id,
        fmt="json",
    )
    response = json.loads(result.stdout)
    station_ids = {reading["station_id"] for reading in response["values"]}
    assert station_id in station_ids
    default_columns = {"station_id", "dataset", "timestamp"}
    first = response["values"][0]
    assert default_columns.issubset(first.keys())
    assert set(first.keys()) - default_columns


@pytest.mark.remote
def test_cli_values_json_multiple_stations() -> None:
    """Test multiple stations."""
    result = invoke_wetterdienst_values_static_wide(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=historical",
        ],
        station="01047,01048",
        fmt="json",
    )
    response = json.loads(result.stdout)
    station_ids = {reading["station_id"] for reading in response["values"]}
    assert {"01047", "01048"}.issubset(station_ids)


@pytest.mark.remote
def test_cli_values_json_multiple_datasets() -> None:
    """Test multiple datasets."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl,daily/more_precip",
            "--timestamp=2020-06-30",
        ],
        station="01048",
        fmt="json",
    )
    response = json.loads(result.stdout)
    item = response["values"][12]
    assert item == {
        "station_id": "01048",
        "resolution": "daily",
        "dataset": "climate_summary",
        "parameter": "wind_gust_max",
        "timestamp": "2020-06-30T00:00:00.000000+00:00",
        "value": 15.3,
        "quality_flags": "10",
    }


@pytest.mark.remote
@pytest.mark.parametrize(("provider", "network", "setting", "station_id", "station_name"), SETTINGS_VALUES)
def test_cli_values_json(
    provider: str,
    network: str,
    setting: list,
    station_id: str,
    station_name: str,  # noqa: ARG001
) -> None:
    """Test JSON export."""
    result = invoke_wetterdienst_values_static(
        provider=provider,
        network=network,
        setting=setting,
        station=station_id,
        fmt="json",
    )
    response = json.loads(result.output)
    first = response["values"][0]
    assert station_id in first.values()
    assert set(first.keys()).issuperset(
        {
            "station_id",
            "timestamp",
            "parameter",
            "value",
            "quality_flags",
        },
    )


@pytest.mark.remote
def test_cli_values_json_with_metadata_with_stations(metadata: dict) -> None:
    """Test JSON export with metadata and stations."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=historical",
        ],
        station="01047,01048",
        fmt="json",
        additional=[
            "--with-metadata=true",
            "--with-stations=true",
        ],
    )
    response = json.loads(result.output)
    assert response.keys() == {"values", "metadata", "settings", "stations"}
    assert_response_metadata(response["metadata"], metadata, with_metadata=True)
    assert response["stations"] == [
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "01047",
            "start_timestamp": "1828-01-01T00:00:00.000000+00:00",
            "end_timestamp": "1915-12-31T00:00:00.000000+00:00",
            "latitude": 51.0557,
            "longitude": 13.7274,
            "elevation": 112.0,
            "name": "Dresden (Mitte)",
            "region": "Sachsen",
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "station_id": "01048",
            "start_timestamp": "1934-01-01T00:00:00.000000+00:00",
            "end_timestamp": IsStr,
            "latitude": 51.1278,
            "longitude": 13.7543,
            "elevation": 228.0,
            "name": "Dresden-Klotzsche",
            "region": "Sachsen",
            "wmo_id": "10488",
            "wigos_id": None,
            "icao_id": None,
        },
    ]


def _indents_of(json_dumps_mock: MagicMock) -> list[int | None]:
    """Give the `indent` of each call of the patched `json.dumps` that has one, in order.

    The patch wraps the real function, as other code calls it too (the cache writes the date of a file with it, with no
    indent), and a test that took the last call would be reading that.
    """
    indents = [call.kwargs["indent"] for call in json_dumps_mock.call_args_list if "indent" in call.kwargs]
    assert indents, "the answer was not written with json.dumps and an indent"
    return indents


@pytest.mark.remote
@mock.patch("json.dumps", create=True, wraps=json.dumps)
def test_cli_values_json_indent_false(json_dumps_mock: MagicMock) -> None:
    """Test pretty print."""
    invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="json",
        additional=[
            "--pretty=false",
        ],
    )
    assert _indents_of(json_dumps_mock)[-1] is None


@pytest.mark.remote
@mock.patch("json.dumps", create=True, wraps=json.dumps)
def test_cli_values_json_indent_true(json_dumps_mock: MagicMock) -> None:
    """Test pretty print."""
    invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="json",
        additional=[
            "--pretty=true",
        ],
    )
    assert _indents_of(json_dumps_mock)[-1] == 4


@pytest.mark.remote
def test_cli_values_geojson(metadata: dict) -> None:
    """Test GeoJSON export."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="geojson",
        # with_metadata now defaults to false; request it explicitly to test the metadata block
        additional=["--with-metadata=true"],
    )
    response = json.loads(result.output)
    assert response.keys() == {"type", "metadata", "settings", "features"}
    assert_response_metadata(response["metadata"], metadata, with_metadata=True)
    assert {key: response[key] for key in ("type", "features")} == {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "resolution": "daily",
                    "dataset": "climate_summary",
                    "station_id": "01048",
                    "name": "Dresden-Klotzsche",
                    "region": "Sachsen",
                    "wmo_id": "10488",
                    "wigos_id": None,
                    "icao_id": None,
                    "start_timestamp": "1934-01-01T00:00:00.000000+00:00",
                    "end_timestamp": IsStr,
                },
                "geometry": {"type": "Point", "coordinates": [13.7543, 51.1278, 228.0]},
                "values": IsInstance(list),
            },
        ],
    }


@pytest.mark.remote
def test_cli_values_geojson_no_metadata() -> None:
    """Test GeoJSON export without metadata."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="geojson",
        additional=[
            "--with-metadata=false",
        ],
    )
    response = json.loads(result.output)
    assert response.keys() == {"type", "metadata", "features"}


@pytest.mark.remote
@mock.patch("json.dumps", create=True, wraps=json.dumps)
def test_cli_values_geojson_pretty_false(json_dumps_mock: MagicMock) -> None:
    """Test pretty print."""
    invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="geojson",
        additional=[
            "--pretty=false",
        ],
    )
    assert _indents_of(json_dumps_mock)[-1] is None


@pytest.mark.remote
@mock.patch("json.dumps", create=True, wraps=json.dumps)
def test_cli_values_geojson_pretty_true(json_dumps_mock: MagicMock) -> None:
    """Test pretty print."""
    invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--periods=recent",
        ],
        station="01048",
        fmt="geojson",
        additional=[
            "--pretty=true",
        ],
    )
    assert _indents_of(json_dumps_mock)[-1] == 4


@pytest.mark.remote
@pytest.mark.parametrize(
    ("provider", "network", "setting", "station_id", "station_name"),
    SETTINGS_VALUES,
)
def test_cli_values_csv(
    provider: str,
    network: str,
    setting: list,
    station_id: str,
    station_name: str,  # noqa: ARG001
) -> None:
    """Test CSV export."""
    result = invoke_wetterdienst_values_static_wide(
        provider=provider,
        network=network,
        setting=setting,
        station=station_id,
        fmt="csv",
    )
    assert station_id in result.output


@pytest.mark.remote
@pytest.mark.parametrize(
    ("provider", "network", "setting", "station_id", "station_name"),
    SETTINGS_VALUES,
)
def test_cli_values_excel(
    provider: str,
    network: str,
    setting: list,
    station_id: str,
    station_name: str,  # noqa: ARG001
    tmp_path: Path,
) -> None:
    """Test Excel export."""
    filename = Path("values.xlsx")
    if not IS_WINDOWS:
        filename = tmp_path.joinpath(filename)
    _ = invoke_wetterdienst_values_export_wide(
        provider=provider,
        network=network,
        setting=setting,
        station=station_id,
        target=f"file://{filename}",
    )
    df = pl.read_excel(filename, sheet_name="Sheet1", infer_schema_length=0)
    if IS_WINDOWS:
        filename.unlink(missing_ok=True)
    assert "station_id" in df.columns
    # every row is this station's: MOSMIX and DMO are hourly, and `--timestamp` names a day, so the
    # export holds that day's readings rather than the single one at midnight
    assert df.get_column("station_id").unique().to_list() == [station_id]


@pytest.mark.parametrize(
    ("provider", "network", "setting", "station_id", "station_name"),
    SETTINGS_VALUES,
)
def test_cli_values_format_unknown(
    provider: str,
    network: str,
    setting: list,
    station_id: str,
    station_name: str,  # noqa: ARG001
) -> None:
    """Test unknown format."""
    result = invoke_wetterdienst_values_static_wide(
        provider=provider,
        network=network,
        setting=setting,
        station=station_id,
        fmt="foobar",
    )
    assert "Error: Invalid value for '--format': 'foobar' is not one of 'json', 'geojson', 'csv'" in result.output


@pytest.mark.remote
@pytest.mark.parametrize(
    ("provider", "network", "setting", "station_id", "station_name"),
    SETTINGS_VALUES,
)
def test_cli_values_filter_by_rank(
    provider: str,
    network: str,
    setting: list,
    station_id: str,
    station_name: str,  # noqa: ARG001
) -> None:
    """Test filtering by rank."""
    result = invoke_wetterdienst_values_filter_by_rank(provider=provider, network=network, setting=setting, fmt="json")
    response = json.loads(result.output)
    station_ids = {reading["station_id"] for reading in response["values"]}
    assert station_id in station_ids


@pytest.mark.remote
def test_cli_values_custom_units() -> None:
    """Test custom units."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--timestamp=2022-01-01",
        ],
        station="01048",
        fmt="json",
        additional=['--unit-targets={"temperature":"degree_fahrenheit"}'],
    )
    data = json.loads(result.output)
    first = data["values"][0]
    assert first == {
        "station_id": "01048",
        "resolution": "daily",
        "dataset": "climate_summary",
        "parameter": "temperature_air_mean_2m",
        "timestamp": "2022-01-01T00:00:00.000000+00:00",
        "value": 52.52,
        "quality_flags": "10",
    }


@pytest.mark.remote
@pytest.mark.parametrize(
    "fmt",
    [
        "png",
        "jpg",
        "svg",
    ],
)
def test_cli_values_image(fmt: str) -> None:
    """Test image formats."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--timestamp=2020-06-30",
        ],
        station="01048",
        fmt=fmt,
    )
    assert result.exit_code == 0


@pytest.mark.remote
def test_cli_values_image_html() -> None:
    """Test image output in HTML format."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--timestamp=2020-06-30",
        ],
        station="01048",
        fmt="html",
    )
    assert result.exit_code == 0
    assert is_html_document(result.output)


@pytest.mark.remote
def test_cli_values_image_pdf() -> None:
    """Test PDF export."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--timestamp=2020-06-30",
        ],
        station="01048",
        fmt="pdf",
    )
    assert result.exit_code == 0


@pytest.mark.remote
def test_cli_values_start_date_end_date() -> None:
    """Test --start/--end as alternative to --timestamp interval."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--start=2020-06-30",
            "--end=2020-06-30",
        ],
        station="01048",
        fmt="json",
    )
    assert result.exit_code == 0
    response = json.loads(result.output)
    first = response["values"][0]
    assert first["station_id"] == "01048"
    assert first["timestamp"].startswith("2020-06-30")


@pytest.mark.remote
def test_cli_values_start_date_only() -> None:
    """Test --start without --end (single-point date)."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--start=2020-06-30",
        ],
        station="01048",
        fmt="json",
    )
    assert result.exit_code == 0
    response = json.loads(result.output)
    assert response["values"]


@pytest.mark.remote
def test_cli_values_end_date_only() -> None:
    """Test --end without --start (treated as single-point date)."""
    result = invoke_wetterdienst_values_static(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl",
            "--end=2020-06-30",
        ],
        station="01048",
        fmt="json",
    )
    assert result.exit_code == 0
    response = json.loads(result.output)
    assert response["values"][0]["timestamp"].startswith("2020-06-30")


@pytest.mark.remote
def test_cli_values_name_filter() -> None:
    """Test --name filtering in values without a prior stations lookup."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl",
            "--name=Dresden-Klotzsche",
            "--timestamp=2020-06-30",
            "--format=json",
        ],
    )
    assert result.exit_code == 0
    response = json.loads(result.output)
    station_ids = {v["station_id"] for v in response["values"]}
    assert "01048" in station_ids


def test_cli_values_date_and_start_date_conflict() -> None:
    """Test that --timestamp and --start together raise an error."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl",
            "--stations=01048",
            "--timestamp=2020-06-30",
            "--start=2020-06-30",
        ],
    )
    assert result.exit_code != 0
    assert "Use either --timestamp or --start" in result.output


def test_cli_values_date_and_end_date_conflict() -> None:
    """Test that --timestamp and --end together raise an error."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl",
            "--stations=01048",
            "--timestamp=2020-06-30",
            "--end=2020-06-30",
        ],
    )
    assert result.exit_code != 0
    assert "Use either --timestamp or --start" in result.output


def test_cli_values_without_the_bufr_reader_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A network that needs an optional reader says so, rather than ending in a traceback.

    `require_bufr` raises `BufrReaderMissingError` at the request, and the CLI caught `ValueError`
    -- which that is not -- so the message naming the extra to install, the whole of what a caller
    can do about it, arrived as the last line of a stack trace.

    Raised from a stubbed `get_values` rather than by asking DWD for a road station: this is about
    what the CLI does with the error, and the real path downloads a station list on the way to it,
    which would make an offline run fail here for a reason that has nothing to do with the test.
    """
    from wetterdienst.exceptions import BufrReaderMissingError  # noqa: PLC0415

    msg = (
        "DWD road weather data is published as BUFR, which needs eccodes and pdbufr to read: "
        '`pip install "wetterdienst[bufr]"` installs both.'
    )

    def refuse(**_kwargs: object) -> None:
        raise BufrReaderMissingError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_values", refuse)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                "values",
                "--provider=dwd",
                "--network=road",
                "--parameters=15_minutes/data/temperature_air",
                "--stations=A006",
                "--start=2024-01-01",
                "--end=2024-01-02",
            ],
        )
    assert result.exit_code == 1
    assert 'pip install "wetterdienst[bufr]"' in caplog.text
    # handled rather than propagated: the command chose to exit, and the error did not escape it.
    # `CliRunner` never renders a traceback into `output`, so looking for one there proves nothing
    assert isinstance(result.exception, SystemExit)


@pytest.mark.remote
@pytest.mark.parametrize(
    ("given", "expected"),
    [
        pytest.param([], "replace", id="default"),
        pytest.param(["--if-exists=append"], "append", id="append"),
        pytest.param(["--if-exists=skip"], "skip", id="skip"),
    ],
)
@mock.patch("wetterdienst.io.export.ExportMixin.to_target")
def test_cli_values_target_passes_if_exists_to_the_sink(
    to_target: MagicMock,
    given: list[str],
    expected: str,
) -> None:
    """What the option says has to arrive at the sink, which is the whole of what was missing.

    `to_target` has taken `if_exists` since it was written, but the CLI called it with the target
    alone, so every scheduled export replaced what the last run wrote -- a nightly timer pointed at
    `duckdb:///obs.duckdb?table=weather` held one run's rows rather than a history.
    """
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--periods=recent",
            "--stations=01048",
            "--target=duckdb:///obs.duckdb?table=weather",
            *given,
        ],
    )

    assert result.exit_code == 0, result.output
    assert to_target.call_args.kwargs["if_exists"] == expected


@pytest.mark.remote
def test_cli_values_target_reports_a_pairing_the_sink_refuses(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Appending to a file is not implemented, and a schedule needs to be told so in one line.

    The option offers all four values because which ones a sink takes is the sink's business, so
    the refusal arrives as an exception from `to_target`. Unhandled it would be a traceback, which
    for an unattended run is the failure buried in the noise rather than reported.
    """
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--periods=recent",
            "--stations=01048",
            f"--target=file://{tmp_path / 'kl.csv'}",
            "--if-exists=append",
        ],
    )

    assert result.exit_code == 1
    assert "Append mode is not supported for file exports." in caplog.text
    assert not isinstance(result.exception, NotImplementedError)
    assert not (tmp_path / "kl.csv").exists()


@pytest.mark.remote
def test_cli_values_target_reports_a_sink_failure_that_is_not_about_if_exists(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Appending onto a table whose columns have changed is the likeliest way this option fails.

    `--shape=wide` puts one column per parameter, so a second run asking for a different set of
    parameters names a column the table does not have, and DuckDB answers `Binder Error: Table
    "weather" does not have a column with name "precipitation_amount"`. That derives from `Exception`
    alone, so it is not an `ExportRefusedError` and must not be reported as one -- an unattended run
    would otherwise end in a traceback out of click rather than a logged failure naming the target.
    """
    target = f"duckdb:///{tmp_path / 'obs.duckdb'}?table=weather"
    runner = CliRunner()
    common = [
        "values",
        "--provider=dwd",
        "--network=observation",
        "--periods=recent",
        "--stations=01048",
        "--shape=wide",
        f"--target={target}",
    ]

    first = runner.invoke(cli, [*common, "--parameters=daily/kl/temperature_air_mean_2m"])
    assert first.exit_code == 0, first.output

    second = runner.invoke(
        cli,
        [*common, "--parameters=daily/kl/temperature_air_mean_2m,daily/kl/precipitation_amount", "--if-exists=append"],
    )

    assert second.exit_code == 1
    assert f"Failed to export to {target}" in caplog.text


@pytest.mark.remote
@pytest.mark.parametrize("given", [[], ["--if-exists=fail"], ["--if-exists=skip"]])
def test_cli_values_target_reports_an_unwritable_format_the_same_way_in_every_mode(
    given: list[str],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An extension nothing writes is a refusal, and `--if-exists` has no bearing on it.

    It used to depend on the mode, because the CLI inferred a refusal from the exception class and
    `KeyError` was on the list: with `--if-exists=fail` this printed one line, and without it the
    same command printed a traceback. `ExportRefusedError` says which it is, so the mode cannot
    change the answer.
    """
    target = f"file://{tmp_path / 'out.txt'}"
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            "--periods=recent",
            "--stations=01048",
            f"--target={target}",
            *given,
        ],
    )

    assert result.exit_code == 1
    assert f"Unknown export file type for target '{target}'" in caplog.text
    # a refusal, so no traceback and no "Failed to export" preamble
    assert "Traceback" not in caplog.text
    assert "Failed to export" not in caplog.text


@pytest.mark.parametrize("target", [None, "values.csv"])
def test_cli_values_a_value_error_from_the_values_exits_1(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    target: str | None,
) -> None:
    """A `ValueError` raised while collecting the values is logged, and the CLI exits 1.

    `core.get_values`, which the REST API shares, raises it rather than exiting itself (GH-2218);
    the CLI's own handler reports it, with or without a `--target`, which collects the same way.
    """
    msg = "can only call '.item()' if the dataframe has a single element"

    def fail() -> None:
        raise ValueError(msg)

    stations = SimpleNamespace(values=lambda: SimpleNamespace(all=fail))
    monkeypatch.setattr("wetterdienst.ui.core.get_stations", lambda **_kwargs: stations)
    given = [f"--target={tmp_path / target}"] if target else []

    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                "values",
                "--provider=dwd",
                "--network=observation",
                "--parameters=daily/kl",
                "--stations=01048",
                "--timestamp=2020-06-30",
                *given,
            ],
        )

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    [record] = caplog.records
    assert record.getMessage() == "Error during data acquisition"
    assert record.exc_info is not None
    assert str(record.exc_info[1]) == msg
    if target:
        assert not (tmp_path / target).exists()


def test_cli_export_failure_names_the_target_without_its_password(caplog: pytest.LogCaptureFixture) -> None:
    """A sink that breaks is logged with the target it was writing to, its password left out."""
    from wetterdienst.ui.cli import _export_or_exit  # noqa: PLC0415

    result = MagicMock()
    result.to_target.side_effect = RuntimeError("connection refused")

    with pytest.raises(SystemExit):
        _export_or_exit(result, "postgresql+psycopg2://scott:tiger-secret@localhost/dwd?table=weather", "replace")

    assert "tiger-secret" not in caplog.text
    assert "Failed to export to postgresql+psycopg2://scott:***@localhost/dwd?table=weather" in caplog.text


@pytest.mark.parametrize(
    "target",
    [
        pytest.param("influxdb2://acme:tok3n-HEAD@tok3n-TAIL@localhost/?database=dwd", id="influxdb2-at"),
        pytest.param("postgresql://scott:pw-HEAD@ss:pw-TAIL@localhost/dwd?table=weather", id="sql-at-then-colon"),
    ],
)
def test_cli_export_refuses_an_unencoded_password_without_printing_it(
    target: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The refusal is printed as advice, with no traceback, and no piece of the password is logged."""
    from wetterdienst.io.export import ExportMixin  # noqa: PLC0415
    from wetterdienst.ui.cli import _export_or_exit  # noqa: PLC0415

    with caplog.at_level(logging.DEBUG, logger="wetterdienst"), pytest.raises(SystemExit):
        _export_or_exit(ExportMixin(df=pl.DataFrame({"station_id": ["01048"]})), target, "replace")

    assert "%40" in caplog.text
    assert "Traceback" not in caplog.text
    assert "Failed to export" not in caplog.text
    for piece in ("tok3n-HEAD", "tok3n-TAIL", "pw-HEAD", "pw-TAIL"):
        assert piece not in caplog.text


@pytest.mark.remote
def test_cli_values_image_wide() -> None:
    """A wide result is drawn as a long one is, rather than failing on its `parameter` column (GH-2330)."""
    result = invoke_wetterdienst_values_static_wide(
        provider="dwd",
        network="observation",
        setting=[
            "--parameters=daily/kl/temperature_air_mean_2m,daily/more_precip/precipitation_amount",
            "--timestamp=2020-01-01/2020-01-05",
        ],
        station="01048",
        fmt="html",
    )
    assert result.exit_code == 0, result.output
    assert is_html_document(result.output)
    # the page holds the Vega-Lite specification as JSON, which writes the degree sign as an escape
    spec = result.output.replace("\\u00b0", "°")
    assert "temperature_air_mean_2m (°C)" in spec
    assert "precipitation_amount (mm)" in spec


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(ParameterNotCarriedError("precipitation_amount is not carried by lead_time short"), id="carried"),
        pytest.param(NoStationsWithElevationError("no station in reach reports an elevation"), id="elevation"),
        pytest.param(LocationOutOfRangeError("latitude 85.0 is beyond the latitudes UTM covers"), id="location"),
        pytest.param(NoParametersFoundError("No valid parameters could be parsed"), id="parameters"),
        pytest.param(StationNotFoundError("no station 99999"), id="station"),
        pytest.param(IssueNotFoundError("no run at 2020-01-01T00:00"), id="issue"),
    ],
)
def test_cli_values_tells_a_refusal_in_one_line(
    refusal: Exception, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test `values` reports a request the caller can rephrase as a usage error, exit 2 (GH-2426).

    The REST API answers each with a 4xx: the three `values` named itself, a refusal it logged with a
    traceback (a `ValueError`) and one it let escape (a `StationNotFoundError`).
    """

    def refuse(**_kwargs: object) -> None:
        raise refusal

    monkeypatch.setattr("wetterdienst.ui.cli.get_values", refuse)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli, ["values", "--provider=dwd", "--network=observation", "--parameters=daily/kl", "--stations=01048"]
        )

    assert result.exit_code == 2, result.output
    # click's usage header, then the refusal in one line
    assert result.stderr.endswith(f"\n\nError: {refusal}\n")
    assert not caplog.records


def test_cli_values_unknown_parameter_is_a_usage_error() -> None:
    """Test a parameter the network does not have is a one-line usage error, not a traceback (GH-2426)."""
    result = CliRunner().invoke(
        cli,
        ["values", "--provider=dwd", "--network=observation", "--parameters=daily/nonexistent", "--stations=01048"],
    )

    assert result.exit_code == 2, result.output
    # the unknown name, with the datasets that would have matched, in one line (GH-2636)
    error = result.stderr.split("\n\nError: ")[-1]
    assert error.startswith(
        "daily/nonexistent not found in DwdObservationMetadata: 'nonexistent'. Available datasets: "
    )
    assert error.count("\n") == 1


def test_cli_values_leaves_an_upstream_failure_its_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a failure that is not the caller's is not told as a usage error, and still exits 1 (GH-2426)."""

    def fail(**_kwargs: object) -> None:
        msg = "upstream file unreachable"
        raise FileNotFoundError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_values", fail)
    result = CliRunner().invoke(
        cli, ["values", "--provider=dwd", "--network=observation", "--parameters=daily/kl", "--stations=01048"]
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, FileNotFoundError)
    assert "Usage:" not in result.output


@pytest.mark.parametrize(
    ("command", "entry_point"),
    [
        pytest.param(["values", "--stations=01048"], "get_values", id="values"),
        pytest.param(["stations", "--all"], "get_stations", id="stations"),
        pytest.param(["interpolate", "--station=01048", "--start=2020-01-01"], "get_interpolate", id="interpolate"),
        pytest.param(["summarize", "--station=01048", "--start=2020-01-01"], "get_summarize", id="summarize"),
    ],
)
def test_cli_an_unreachable_provider_is_one_logged_line_and_exit_1(
    command: list[str],
    entry_point: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test no connection to the provider is told in the one line it is, naming the URL, exit 1 (GH-2640).

    Not a traceback, which is for a defect, not a usage error (exit 2), which says the command line
    was wrong, and not `No data available for given constraints`, which says nothing about why.
    """
    from wetterdienst.exceptions import NoInternetError  # noqa: PLC0415

    msg = "No internet connection: could not reach https://opendata.dwd.de/some/dir/ (Cannot connect)"

    def offline(**_kwargs: object) -> None:
        raise NoInternetError(msg)

    monkeypatch.setattr(f"wetterdienst.ui.cli.{entry_point}", offline)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                command[0],
                "--provider=dwd",
                "--network=observation",
                "--parameters=daily/kl/temperature_air_mean_2m",
                *command[1:],
            ],
        )

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == [msg]
    assert all(record.exc_info is None for record in caplog.records)
    assert "Usage:" not in result.output
    assert "No data available" not in caplog.text


class _UnplacedError(WetterdienstError):
    """An exception of the library that nobody has given a kind."""


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(DownloadError("https://example.com/a", "timed out"), id="upstream"),
        pytest.param(_UnplacedError("not placed in the hierarchy"), id="unplaced"),
    ],
)
def test_cli_values_leaves_a_wetterdienst_error_that_is_no_refusal_its_traceback(
    failure: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test an `UpstreamError`, and a `WetterdienstError` no kind was given, keep the traceback, exit 1 (GH-2634).

    The command line asks the class what the REST API asks, so a class added to the hierarchy without
    a kind is a defect to show, as it is a 500 there.
    """

    def fail(**_kwargs: object) -> None:
        raise failure

    monkeypatch.setattr("wetterdienst.ui.cli.get_values", fail)
    result = CliRunner().invoke(
        cli, ["values", "--provider=dwd", "--network=observation", "--parameters=daily/kl", "--stations=01048"]
    )

    assert result.exit_code == 1
    assert result.exception is failure
    assert "Usage:" not in result.output


@pytest.mark.parametrize("given", ["{old}=2020", "{old} 2020", "{old}"])
@pytest.mark.parametrize(("old", "new"), [("--start-date", "--start"), ("--end-date", "--end")])
@pytest.mark.parametrize("command", ["values", "interpolate", "summarize"])
def test_cli_refuses_a_renamed_window_option_by_its_new_name(command: str, old: str, new: str, given: str) -> None:
    """Test the old window options name the new one rather than click's bare no-such-option (GH-2437).

    Given with or without a value: alone, it is not refused for the value it lacks. `stations` had no window in
    0.139.0, so it is no rename there (GH-3869, `tests/ui/test_renamed_routes.py`).
    """
    result = CliRunner().invoke(
        cli,
        [
            command,
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl",
            "--stations=01048" if command == "values" else "--station=01048",
            # last, so that alone it has nothing to take for a value
            *given.format(old=old).split(),
        ],
    )

    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(f"\n\nError: {old} was renamed to {new}.\n")
    # still refused, but no longer offered
    assert old not in CliRunner().invoke(cli, [command, "--help"]).output


@pytest.mark.parametrize(
    "window",
    [["--timestamp=2020-06-30/2020-06-01"], ["--start=2020-06-30", "--end=2020-06-01"]],
    ids=["timestamp", "start-end"],
)
@pytest.mark.parametrize(
    "command",
    [
        ["values", "--stations=01048"],
        ["interpolate", "--latitude=49.9195", "--longitude=8.9671"],
        ["summarize", "--latitude=49.9195", "--longitude=8.9671"],
    ],
    ids=["values", "interpolate", "summarize"],
)
def test_cli_refuses_a_reversed_window_in_terms_of_its_options(
    command: list[str], window: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    """Test a window that ends before it starts is refused naming the options, once (GH-2513).

    The request words it in terms of `start` and `end`; the command line spells the window
    `--timestamp` or `--start` / `--end`, and click already puts `Error: ` before a usage error.
    """
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [*command, "--provider=dwd", "--network=observation", "--parameters=daily/kl", *window],
        )

    assert result.exit_code == 2, result.output
    assert result.stderr.endswith("\n\nError: the interval in --timestamp or --start / --end ends before it starts\n")
    assert not caplog.records


def test_cli_refuses_a_dataset_queried_by_a_window_given_none_naming_its_options(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test a dataset queried by a window, given none, is refused naming the options, once (GH-2514).

    The request words it in terms of "start and end date"; the command line spells the window
    `--timestamp` or `--start` / `--end`.
    """
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            ["values", "--stations=x", "--provider=eccc", "--network=observation", "--parameters=hourly/data"],
        )

    assert result.exit_code == 2, result.output
    assert result.stderr.endswith("\n\nError: --timestamp or --start / --end is required for this dataset\n")
    assert not caplog.records


def test_cli_values_without_an_optional_package_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Any optional package that is not installed is one logged line and exit 1, as the BUFR reader is (GH-2637).

    `--sql` without DuckDB ended in a traceback out of `filter_by_sql`. `MissingDependencyError` is
    the base of the BUFR reader's error and of every other optional import's, so the command catches
    the one class.

    Raised from a stubbed `get_values`, as the BUFR test above does, to test what the command makes
    of the error and not how it arrives.
    """
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    msg = 'Filtering with SQL requires duckdb, which is not installed. Install it with: pip install "wetterdienst[sql]"'

    def refuse(**_kwargs: object) -> None:
        raise MissingDependencyError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_values", refuse)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                "values",
                "--provider=dwd",
                "--network=observation",
                "--parameters=daily/kl",
                "--stations=00011",
                "--periods=recent",
            ],
        )

    assert result.exit_code == 1
    assert [record.getMessage() for record in caplog.records] == [msg]
    assert all(record.exc_info is None for record in caplog.records)
    assert isinstance(result.exception, SystemExit)


def test_cli_stations_without_an_optional_package_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`stations --sql` without DuckDB is one logged line and exit 1, not a traceback (GH-2637)."""
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    msg = 'Filtering with SQL requires duckdb, which is not installed. Install it with: pip install "wetterdienst[sql]"'

    def refuse(**_kwargs: object) -> None:
        raise MissingDependencyError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", refuse)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            ["stations", "--provider=dwd", "--network=observation", "--parameters=daily/kl", "--sql=true"],
        )

    assert result.exit_code == 1
    assert [record.getMessage() for record in caplog.records] == [msg]
    assert all(record.exc_info is None for record in caplog.records)
    assert isinstance(result.exception, SystemExit)


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        pytest.param("ftp://host/out.csv", "Unknown export protocol 'ftp'", id="protocol-nothing-writes"),
        pytest.param("sqlite:///out.sqlite?table=t", "requires sqlalchemy, which is not installed", id="no-sqlalchemy"),
    ],
)
def test_cli_target_nothing_can_write_is_one_logged_line(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    target: str,
    expected: str,
) -> None:
    """A target that cannot be written for want of a protocol or a package is one line, not a traceback (GH-2637).

    `--target=ftp://...` ended in SQLAlchemy's `NoSuchModuleError` and its traceback, though the docs
    promise a refusal for "a protocol nothing here writes".
    """
    from wetterdienst.io.export import ExportMixin  # noqa: PLC0415
    from wetterdienst.ui.cli import _export_or_exit  # noqa: PLC0415

    if target.startswith("sqlite"):
        monkeypatch.setitem(sys.modules, "sqlalchemy", None)

    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit) as excinfo:
        _export_or_exit(ExportMixin(df=pl.DataFrame({"station_id": ["01048"], "value": [1.0]})), target, "replace")

    assert excinfo.value.code == 1
    assert len(caplog.records) == 1
    assert expected in caplog.records[0].getMessage()
    assert caplog.records[0].exc_info is None


def test_cli_a_package_missing_after_the_values_were_collected_is_one_line(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Rendering an image without altair is one logged line and exit 1, wherever the command reached for it (GH-2637).

    `--format=png` calls `to_format` after the values were collected, outside every handler of the
    command, so the error reached the user as a traceback.
    """
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    msg = 'Plotting requires altair, which is not installed. Install it with: pip install "wetterdienst[plotting]"'

    def render(**_kwargs: object) -> None:
        raise MissingDependencyError(msg)

    values = SimpleNamespace(df=pl.DataFrame({"value": [1.0]}), to_format=render)
    monkeypatch.setattr("wetterdienst.ui.cli.get_values", lambda **_kwargs: values)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [
                "values",
                "--provider=dwd",
                "--network=observation",
                "--parameters=daily/kl",
                "--stations=00011",
                "--periods=recent",
                "--format=png",
            ],
        )

    assert result.exit_code == 1, result.output
    assert [record.getMessage() for record in caplog.records] == [msg]
    assert all(record.exc_info is None for record in caplog.records)


def test_the_tests_of_the_command_line_run_with_the_rest_setting_as_the_host_has_it() -> None:
    """The hook of `tests/ui/conftest.py` switches the REST API's charts on for its tests, not for these (GH-4461)."""
    import os  # noqa: PLC0415

    from tests.ui.conftest import AMBIENT_PLOTTING  # noqa: PLC0415

    assert os.environ.get("WD_RESTAPI_PLOTTING") == AMBIENT_PLOTTING


@pytest.mark.parametrize("fmt", ["png", "html"])
def test_cli_draws_a_chart_with_the_charts_of_the_rest_api_off(monkeypatch: pytest.MonkeyPatch, fmt: str) -> None:
    """`WD_RESTAPI_PLOTTING` is the REST API's: with it false the command line draws a chart as ever (GH-4461).

    The image is stood in for; what is held is that the command asks `to_format` for it and exits 0.
    """
    monkeypatch.setenv("WD_RESTAPI_PLOTTING", "false")
    asked: list[dict[str, object]] = []

    def render(**kwargs: object) -> bytes:
        asked.append(kwargs)
        return b"<html></html>" if kwargs["fmt"] == "html" else b"\x89PNG"

    values = SimpleNamespace(df=pl.DataFrame({"value": [1.0]}), to_format=render)
    monkeypatch.setattr("wetterdienst.ui.cli.get_values", lambda **_kwargs: values)

    result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl",
            "--stations=00011",
            "--periods=recent",
            f"--format={fmt}",
        ],
    )

    assert result.exit_code == 0, result.output
    assert [call["fmt"] for call in asked] == [fmt]


@pytest.mark.parametrize(
    ("provider", "network", "parameters", "setting"),
    [
        ("knmi", "observation", "daily/data/temperature_air_mean_2m", "WD_AUTH__KNMI_EDR"),
        ("aemet", "observation", "daily/data/temperature_air_mean_2m", "WD_AUTH__AEMET"),
        ("metno", "frost", "hourly/data/temperature_air_2m", "WD_AUTH__METNO_FROST"),
    ],
)
@pytest.mark.parametrize(
    ("command", "options"),
    [
        ("stations", ["--all"]),
        ("values", ["--stations=1", "--start=2020-01-01", "--end=2020-01-02"]),
        ("interpolate", ["--station=1", "--start=2020-01-01", "--end=2020-01-02"]),
        ("summarize", ["--station=1", "--start=2020-01-01", "--end=2020-01-02"]),
    ],
)
def test_cli_without_a_credential_says_which_setting_to_change(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    command: str,
    options: list[str],
    provider: str,
    network: str,
    parameters: str,
    setting: str,
) -> None:
    """A provider that needs a key none is configured for is told in one line, exit 1 (GH-2638).

    The command line's user is the one who can set the variable, so the provider's message is the
    answer. It arrived as a traceback; it is not a usage error either, the options were right.
    """
    monkeypatch.delenv(setting, raising=False)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        cli,
        [command, f"--provider={provider}", f"--network={network}", f"--parameters={parameters}", *options],
    )
    assert result.exit_code == 1, result.output
    assert setting in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stderr.startswith("Error: ")
    assert len(result.stderr.splitlines()) == 1


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize(
    ("command", "options"),
    [
        ("stations", ["--all"]),
        ("values", ["--stations=SN18700", "--start=2020-01-01", "--end=2020-01-02"]),
        ("interpolate", ["--station=SN18700", "--start=2020-01-01", "--end=2020-01-02"]),
        ("summarize", ["--station=SN18700", "--start=2020-01-01", "--end=2020-01-02"]),
    ],
)
def test_cli_with_a_rejected_credential_says_which_setting_to_replace(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    command: str,
    options: list[str],
    status: int,
) -> None:
    """A client ID Frost refuses is told in one line, exit 1, naming the setting and not the ID (GH-2665).

    As for a missing key, the command line's user is the one who can replace it; it arrived as a
    traceback, and the options were right, so it is no usage error either.
    """
    from wetterdienst.provider.metno.frost import api as frost_api  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    client_id = "frost-client-id-4f9a"

    def download_file(*, url: str, **_kwargs: object) -> File:
        return File(url=url, content=OSError(f"{status}, message='Unauthorized'"), status=status)

    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.setenv("WD_AUTH__METNO_FROST", client_id)
    monkeypatch.setattr(frost_api, "download_file", download_file)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        cli,
        [command, "--provider=metno", "--network=frost", "--parameters=hourly/data/temperature_air_2m", *options],
    )
    assert result.exit_code == 1, result.output
    assert f"HTTP {status}" in result.stderr
    assert "WD_AUTH__METNO_FROST" in result.stderr
    assert client_id not in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stderr.startswith("Error: ")
    assert len(result.stderr.splitlines()) == 1
