# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the CLI history command."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from click.testing import CliRunner, Result
from dirty_equals import IsApprox, IsStr

from wetterdienst.model.history import TimeseriesHistory
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui.cli import cli


@pytest.mark.remote
def test_history_dwd_observation() -> None:
    """Test dwd observation parameter."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "history",
            "--provider",
            "dwd",
            "--network",
            "observation",
            "--parameters",
            "daily/climate_summary",
            "--stations",
            "02564",
            # with_metadata/with_stations now default to false; request them explicitly here
            "--with-metadata=true",
            "--with-stations=true",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data.keys() == {"metadata", "stations", "histories"}
    assert len(data["histories"]) == 1
    history = data["histories"][0]
    assert history.keys() == {
        "station_id",
        "resolution",
        "dataset",
        "name",
        "parameter",
        "device",
        "geography",
        "missing_data",
    }
    assert (history["station_id"], history["resolution"], history["dataset"]) == ("02564", "daily", "climate_summary")
    assert len(history["name"]) == 2
    assert history["name"].keys() == {"station", "operator"}
    assert history["name"]["station"][0] == {
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
        "valid_from": "1927-02-01T00:00:00.000000+00:00",
        "valid_to": None,
    }
    assert history["name"]["operator"][0] == {
        "station_id": "02564",
        "operator_name": "Wetterdienst",
        "valid_from": "1927-02-01T00:00:00.000000+00:00",
        "valid_to": "1951-01-16T00:00:00.000000+00:00",
    }
    assert len(history["parameter"]) == 30
    assert history["parameter"][0] == {
        "data_source": "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 "
        "MEZ) generiert aus analogen Registrierungen. Richtungsangaben "
        "in der 32-teiligen Windrose.",
        "description": "Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3",
        "valid_to": "1974-12-31T00:00:00.000000+00:00",
        "extra_info": "arithm.Mittel aus mind. 21 Stundenwerten",
        "literature": "",
        "parameter": "FM",
        "special": "",
        "valid_from": "1974-01-01T00:00:00.000000+00:00",
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
        "unit": "m/sec",
    }
    assert len(history["device"]) == 49
    assert history["device"][0] == {
        "device_height": 31.0,
        "device_type": "Stationsbarometer",
        "valid_to": "2009-11-17T00:00:00.000000+00:00",
        "latitude": 54.38,
        "longitude": 10.14,
        "method": "Luftdruckmessung, konv.",
        "valid_from": "1986-06-01T00:00:00.000000+00:00",
        "station_elevation": 27.0,
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
    }
    assert len(history["geography"]) == 8
    assert history["geography"][0] == {
        "valid_to": "1935-03-31T00:00:00.000000+00:00",
        "latitude": 54.3767,
        "longitude": 10.1601,
        "valid_from": "1927-02-01T00:00:00.000000+00:00",
        "station_elevation": 4.0,
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
    }
    assert len(history["missing_data"]) == 2
    assert history["missing_data"].keys() == {"summary", "periods"}
    assert history["missing_data"]["summary"][0] == {
        "description": "Gesamt_Messzeitraum",
        "valid_to": IsStr,
        "missing_count": IsApprox(147, delta=50),
        "parameter": "TMK",
        "valid_from": "1974-01-01T00:00:00.000000+00:00",
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
    }
    assert len(history["missing_data"]["periods"]) == IsApprox(398, delta=100)
    assert history["missing_data"]["periods"][0] == {
        "description": "",
        "valid_to": "2007-03-12T00:00:00.000000+00:00",
        "missing_count": 1,
        "parameter": "TMK",
        "valid_from": "2007-03-12T00:00:00.000000+00:00",
        "station_id": "02564",
        "station_name": "Kiel-Holtenau",
    }


@pytest.mark.remote
@pytest.mark.parametrize("sections", ["geography,name", "name,geography"])
def test_history_sections(sections: str) -> None:
    """Test --sections keeps only the sections asked for, in the history's own order."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "history",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary",
            "--stations=02564",
            f"--sections={sections}",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert [list(history) for history in data["histories"]] == [
        ["station_id", "resolution", "dataset", "name", "geography"]
    ]


def test_history_sections_unknown() -> None:
    """Test a section the history does not have is a usage error, not a traceback."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "history",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary",
            "--stations=02564",
            "--sections=geo",
        ],
    )
    assert result.exit_code == 2
    assert "Input should be 'name', 'parameter', 'device', 'geography' or 'missing_data'" in result.output


def test_history_no_station_selection() -> None:
    """Test a history request with neither --all nor --stations is a usage error, not a traceback."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["history", "--provider=dwd", "--network=observation", "--parameters=daily/climate_summary"],
    )
    assert result.exit_code == 2
    assert "Error: Missing option: one of '--all' or '--stations'." in result.output


class _NoHistories:
    """What `history()` of the stations hands out when no station has a history."""

    _sr = SimpleNamespace(warnings=[])
    to_dict = TimeseriesHistory.to_dict

    def query(self) -> list:
        return []


@dataclass(frozen=True)
class _StationsWithoutHistories(StationsResult):
    def history(self) -> _NoHistories:  # ty: ignore[invalid-method-override]
        return _NoHistories()


def _stations_without_histories() -> StationsResult:
    """Make the stations of a real request, whose `metadata` block is built, with no history to collect."""
    df = pl.DataFrame({"station_id": ["02564"]})
    return _StationsWithoutHistories(
        request=DwdObservationRequest(parameters=[("daily", "climate_summary")]),
        df=df,
        _df_all=df,
        _stations_filter=StationsFilter.BY_STATION_ID,
    )


def _unwritable_history_target(monkeypatch: pytest.MonkeyPatch, target: Path) -> Result:
    """Run history for one station with the fetch stubbed out, writing to `target`."""
    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", lambda **_kwargs: _stations_without_histories())
    runner = CliRunner()
    return runner.invoke(
        cli,
        [
            "history",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary",
            "--stations=02564",
            f"--target={target}",
        ],
    )


def test_history_target_in_missing_directory_is_a_readable_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test a --target in a directory that does not exist is a runtime error naming the option, not a traceback."""
    target = tmp_path / "missing" / "history.json"
    result = _unwritable_history_target(monkeypatch, target)
    assert result.exit_code == 1
    assert "Usage:" not in result.output
    assert "Error: Could not write --target: " in result.output
    assert "No such file or directory" in result.output
    assert not target.exists()


def test_history_target_naming_a_directory_is_a_readable_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test a --target naming a directory is a runtime error naming the option, not a traceback."""
    target = tmp_path / "history.json"
    target.mkdir()
    result = _unwritable_history_target(monkeypatch, target)
    assert result.exit_code == 1
    assert "Usage:" not in result.output
    assert "Error: Could not write --target: " in result.output
    assert target.is_dir()


def _history_to_target(monkeypatch: pytest.MonkeyPatch, target: str) -> Result:
    """Run history for one station with the fetch stubbed out to no histories, writing to `target`."""
    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", lambda **_kwargs: _stations_without_histories())
    return CliRunner().invoke(
        cli,
        [
            "history",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary",
            "--stations=02564",
            f"--target={target}",
        ],
    )


def test_history_target_relative_file_uri(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test the documented `--target file://history.json` writes history.json in the working directory."""
    monkeypatch.chdir(tmp_path)
    result = _history_to_target(monkeypatch, "file://history.json")
    assert result.exit_code == 0, result.output
    assert json.loads((tmp_path / "history.json").read_text())["histories"] == []
    # not a file inside a directory `file:`, which is where the unstripped URI pointed
    assert not (tmp_path / "file:").exists()


def test_history_target_absolute_file_uri(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test a `file://` URI holding an absolute path writes to that path."""
    target = tmp_path / "history.json"
    result = _history_to_target(monkeypatch, f"file://{target}")
    assert result.exit_code == 0, result.output
    assert json.loads(target.read_text())["histories"] == []


def test_history_target_is_written_as_utf8(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test the file is written with an encoding named, not the locale's (Python 3.15 made UTF-8 the default)."""
    encodings = []
    write_text = Path.write_text

    def _record(self: Path, data: str, encoding: str | None = None, errors: str | None = None, **kwargs: object) -> int:
        encodings.append(encoding)
        return write_text(self, data, encoding=encoding, errors=errors, **kwargs)

    monkeypatch.setattr(Path, "write_text", _record)
    result = _history_to_target(monkeypatch, f"file://{tmp_path / 'history.json'}")
    assert result.exit_code == 0, result.output
    assert encodings == ["utf-8"]


def test_history_target_file_uri_without_json_suffix(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test the `.json` check still applies to a `file://` URI, read on the path it names."""
    monkeypatch.chdir(tmp_path)
    result = _history_to_target(monkeypatch, "file://history.txt")
    assert result.exit_code == 2
    assert "--target for history endpoint must end with .json" in result.output
    assert list(tmp_path.iterdir()) == []


def test_history_unknown_parameter_is_a_usage_error() -> None:
    """Test a parameter the network does not have is a one-line usage error, not a traceback (GH-2426)."""
    result = CliRunner().invoke(
        cli,
        ["history", "--provider=dwd", "--network=observation", "--parameters=daily/nonexistent", "--stations=01048"],
    )

    assert result.exit_code == 2, result.output
    # the unknown name, with the datasets that would have matched, in one line (GH-2636)
    error = result.stderr.split("\n\nError: ")[-1]
    assert error.startswith(
        "daily/nonexistent not found in DwdObservationMetadata: 'nonexistent'. Available datasets: "
    )
    assert error.count("\n") == 1


def test_history_keeps_the_traceback_for_an_upstream_failure(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test a station lookup failing upstream is logged with its traceback and exits 1, unlike a refusal (GH-2426)."""

    def get_stations(**_kwargs: object) -> None:
        msg = "upstream station list unreachable"
        raise FileNotFoundError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", get_stations)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli, ["history", "--provider=dwd", "--network=observation", "--parameters=daily/kl", "--stations=01048"]
        )

    assert result.exit_code == 1, result.output
    assert "Usage:" not in result.output
    assert "Failed to get stations for history." in caplog.text
    assert "FileNotFoundError: upstream station list unreachable" in caplog.text


@pytest.mark.parametrize("target", ["s3://bucket/history.json", "duckdb:///history.json"])
def test_history_target_with_other_scheme_is_refused_before_the_fetch(
    monkeypatch: pytest.MonkeyPatch,
    target: str,
) -> None:
    """Test a --target with a scheme other than `file://` is a usage error before any station is fetched."""

    def _no_fetch(**_kwargs: object) -> None:
        msg = "history fetched its stations before refusing the target"
        raise AssertionError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", _no_fetch)
    result = CliRunner().invoke(
        cli,
        [
            "history",
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/climate_summary",
            "--all",
            f"--target={target}",
        ],
    )
    assert result.exit_code == 2, result.output
    assert "--target only supports a local path or a file:// URI for history." in result.output


def test_history_network_without_history_is_a_usage_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test a network without station history is a one-line usage error, not a traceback (GH-2465)."""

    def get_stations(**_kwargs: object) -> StationsResult:
        # the station lookup succeeds; MOSMIX has no history to collect for it
        request = DwdMosmixRequest(parameters=[("hourly", "large")])
        return StationsResult(
            request=request, df=pl.DataFrame(), _df_all=pl.DataFrame(), _stations_filter=StationsFilter.BY_STATION_ID
        )

    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", get_stations)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli, ["history", "--provider=dwd", "--network=mosmix", "--parameters=hourly/large", "--stations=01001"]
        )

    assert result.exit_code == 2, result.output
    assert result.stderr.endswith("\n\nError: History not implemented for DwdMosmixRequest\n")
    assert not caplog.records


def test_history_target_percent_encoded_file_uri(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test a `file://` URI as `Path.as_uri()` gives it, `%20` for a space, writes to the path it names (GH-2454)."""
    directory = tmp_path / "my data"
    directory.mkdir()
    target = directory / "history.json"
    result = _history_to_target(monkeypatch, target.as_uri())
    assert result.exit_code == 0, result.output
    assert json.loads(target.read_text())["histories"] == []
    assert not (tmp_path / "my%20data").exists()
