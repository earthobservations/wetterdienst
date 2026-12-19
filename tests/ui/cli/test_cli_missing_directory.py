# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A `--target` in a directory that is not there is one line and exit 1, told before the fetch (GH-4860).

`wetterdienst values ... --target=file://nodir/kl.csv` downloaded the request and ended in thirty lines of frames and a
`FileNotFoundError`. No writer makes the directory of its file, and the answer does not depend on the data.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from wetterdienst.ui.cli import cli

if TYPE_CHECKING:
    from pathlib import Path

_COMMANDS = [
    ("stations", "get_stations", ["--parameters=daily/kl", "--all"]),
    ("values", "get_values", ["--parameters=daily/kl/temperature_air_mean_2m", "--stations=01048"]),
    (
        "interpolate",
        "get_interpolate",
        ["--parameters=daily/kl/temperature_air_mean_2m", "--latitude=51", "--longitude=13", "--timestamp=2020-01-01"],
    ),
    (
        "summarize",
        "get_summarize",
        ["--parameters=daily/kl/temperature_air_mean_2m", "--latitude=51", "--longitude=13", "--timestamp=2020-01-01"],
    ),
]


@pytest.mark.parametrize(("command", "getter", "arguments"), _COMMANDS)
@pytest.mark.parametrize(
    "scheme",
    ["file://{}/out.csv", "duckdb:///{}/out.duckdb?table=w", "sqlite:///{}/out.sqlite?table=w"],
    ids=["file", "duckdb", "sqlite"],
)
def test_a_target_in_a_missing_directory_is_refused_before_the_fetch(
    command: str,
    getter: str,
    arguments: list[str],
    scheme: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One line that names the directory, exit 1, and nothing is downloaded or made."""
    fetched: list[str] = []

    def _fetch(**_kwargs: object) -> None:
        fetched.append(command)
        msg = "the request was fetched"
        raise AssertionError(msg)

    monkeypatch.setattr(f"wetterdienst.ui.cli.{getter}", _fetch)
    missing = tmp_path / "nodir"
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(
            cli,
            [command, "--provider=dwd", "--network=observation", *arguments, f"--target={scheme.format(missing)}"],
        )

    assert fetched == []
    assert result.exit_code == 1
    assert f"The directory '{missing}' of the target does not exist: create it first" in caplog.text
    assert "Traceback" not in caplog.text
    assert "Failed to export" not in caplog.text
    assert not missing.exists()


def test_a_target_in_a_directory_that_is_there_or_in_the_working_directory_is_not_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The refusal is for a directory that is not there: a bare name, a name in `.` and a directory made are fine."""
    from wetterdienst.io.sinks import refuse_missing_directory  # noqa: PLC0415
    from wetterdienst.util.url import ConnectionString  # noqa: PLC0415

    monkeypatch.chdir(tmp_path)
    (tmp_path / "there").mkdir()
    for target in (
        "file://out.csv",
        "file://./out.csv",
        "file://there/out.csv",
        f"file://{tmp_path}/there/out.csv",
        "duckdb:///out.duckdb?table=w",
        "duckdb:///there/out.duckdb?table=w",
        "sqlite:///there/out.sqlite?table=w",
        "file://out/new/obs.zarr",
        "file://~/kl.csv",
        "file://~kl.csv",
        "sqlite:///file:out/obs.sqlite?uri=true&table=w",
        "duckdb:///~/obs.duckdb?table=w",
        "sqlite://",
        "sqlite:///:memory:",
        "postgresql://u:p@localhost/dwd?table=w",
        "influxdb://localhost/?database=dwd&table=weather",
    ):
        refuse_missing_directory(ConnectionString(target))


def test_a_directory_that_cannot_be_looked_at_is_left_to_the_writer(monkeypatch: pytest.MonkeyPatch) -> None:
    """No right to look, or a name too long: `is_dir` raises, and the writer says what it met."""
    from pathlib import Path  # noqa: PLC0415

    from wetterdienst.io.sinks import refuse_missing_directory  # noqa: PLC0415
    from wetterdienst.util.url import ConnectionString  # noqa: PLC0415

    def is_dir(_self: Path) -> bool:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "is_dir", is_dir)
    refuse_missing_directory(ConnectionString("file://there/out.csv"))


def test_a_target_that_is_no_url_is_told_by_the_export_as_it_always_was(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A plain name has no scheme: the check does not answer for it."""
    from wetterdienst.ui.cli import _refuse_missing_directory  # noqa: PLC0415

    monkeypatch.chdir(tmp_path)
    _refuse_missing_directory("values.csv")
    _refuse_missing_directory("duckdb://[x/obs.duckdb")
    _refuse_missing_directory(None)
