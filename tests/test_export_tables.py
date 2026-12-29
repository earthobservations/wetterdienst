# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The file a `duckdb://` target names, the table names the SQL sinks take, `if_exists` of several stations (GH-4856).

A DuckDB target with two slashes wrote to a file named `dwd`, the table name was put into DuckDB's SQL as it was
written, and `if_exists="skip"` of `TimeseriesValues.to_target` appended every station after the first to the table it
was to leave alone. The sinks run in process (DuckDB, SQLite); the SQL of DuckDB is only reached inside the project's
`uv run` environment.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import nullcontext
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst.exceptions import ExportRefusedError
from wetterdienst.io.export import ExportMixin
from wetterdienst.io.sinks import TargetExistsError
from wetterdienst.model.values import TimeseriesValues

if TYPE_CHECKING:
    from collections.abc import Iterator
    from contextlib import AbstractContextManager
    from pathlib import Path


def _station(station_id: str) -> ExportMixin:
    """Give the smallest frame a sink writes, of one station."""
    return ExportMixin(
        df=pl.DataFrame(
            {
                "station_id": [station_id],
                "resolution": ["daily"],
                "dataset": ["climate_summary"],
                "parameter": ["temperature_air_mean_2m"],
                "timestamp": [dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC"))],
                "value": [1.0],
                "quality_flags": ["1"],
            }
        )
    )


class _Walk:
    """The part of a `TimeseriesValues` that `to_target` uses: the stations it reads one after the other."""

    def __init__(self, stations: list[str]) -> None:
        self.read: list[str] = []
        self._sr = type("Stations", (), {"station_id": stations})()
        self._stations = stations

    def _progress_bar(self, _description: str) -> None:
        return None

    def _showing_progress(self, _bar: None) -> AbstractContextManager[None]:
        return nullcontext()

    def query(self) -> Iterator[ExportMixin]:
        for station in self._stations:
            self.read.append(station)
            yield _station(station)

    def to_target(self, target: str, if_exists: str) -> None:
        TimeseriesValues.to_target(self, target, if_exists=if_exists)  # ty: ignore[invalid-argument-type]


def _duckdb_stations(path: Path, table: str = "w") -> list[str]:
    duckdb = pytest.importorskip("duckdb")
    connection = duckdb.connect(str(path), read_only=True)
    try:
        return [
            row[0]
            for row in connection.execute(f'SELECT station_id FROM "{table}" ORDER BY station_id').fetchall()  # noqa: S608
        ]
    finally:
        connection.close()


def _sqlite_stations(path: Path, table: str = "w") -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [
            row[0]
            for row in connection.execute(f'SELECT station_id FROM "{table}" ORDER BY station_id').fetchall()  # noqa: S608
        ]
    finally:
        connection.close()


# -- the file a duckdb:// target names


def test_a_duckdb_target_with_two_slashes_writes_the_file_it_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`duckdb://weather.duckdb?table=w` exited 0 and wrote `./dwd`."""
    pytest.importorskip("duckdb")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dir").mkdir()

    _station("00001").to_target("duckdb://weather.duckdb?table=w")
    _station("00002").to_target("duckdb://dir/obs.duckdb?table=w")

    assert sorted(path.name for path in tmp_path.iterdir() if path.is_file()) == ["weather.duckdb"]
    assert (tmp_path / "dir" / "obs.duckdb").is_file()
    assert _duckdb_stations(tmp_path / "weather.duckdb") == ["00001"]
    assert _duckdb_stations(tmp_path / "dir" / "obs.duckdb") == ["00002"]


# -- the table name


@pytest.mark.parametrize(
    "table",
    ["my-table", "select", "we ather", "1abc", "a.b", 'quo"te', "weather;DROP TABLE x", "origin", "tables", "Mixed"],
)
def test_a_table_name_is_a_name_for_duckdb_as_it_is_for_sqlite(tmp_path: Path, table: str) -> None:
    """The name was SQL: these failed with a parser error where SQLite takes them, and after a `;` a statement ran."""
    duckdb = pytest.importorskip("duckdb")
    from urllib.parse import quote  # noqa: PLC0415

    database = tmp_path / "t.duckdb"
    target = f"duckdb:///{database}?table={quote(table)}"
    _station("00001").to_target(target)
    _station("00002").to_target(target, if_exists="append")
    # a name that is there is there: `skip` leaves it, `fail` says so
    _station("00003").to_target(target, if_exists="skip")
    with pytest.raises(ExportRefusedError, match="already exists"):
        _station("00004").to_target(target, if_exists="fail")
    _station("00005").to_target(target, if_exists="replace")

    connection = duckdb.connect(str(database), read_only=True)
    try:
        quoted = table.replace(chr(34), chr(34) * 2)
        assert connection.execute(f'SELECT station_id FROM "{quoted}"').fetchall() == [("00005",)]  # noqa: S608
        # and nothing else was made of the name: one table, no `x`
        assert [
            row[0] for row in connection.execute("SELECT table_name FROM information_schema.tables").fetchall()
        ] == [table]
    finally:
        connection.close()


def test_a_table_is_found_without_regard_to_the_case_duckdb_finds_it_by(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """`weather` after `Weather` is the same table to DuckDB, so `skip` skips and `fail` refuses."""
    pytest.importorskip("duckdb")
    database = tmp_path / "t.duckdb"
    _station("00001").to_target(f"duckdb:///{database}?table=Weather")

    _station("00002").to_target(f"duckdb:///{database}?table=weather", if_exists="skip")
    assert [(r.levelname, r.getMessage()) for r in caplog.records if "nothing was written" in r.getMessage()] == [
        ("WARNING", "Table weather exists: nothing was written (if_exists='skip').")
    ]
    with pytest.raises(ExportRefusedError, match="already exists"):
        _station("00003").to_target(f"duckdb:///{database}?table=weather", if_exists="fail")

    assert _duckdb_stations(database, "Weather") == ["00001"]


# -- if_exists over several stations


def _old(target: str) -> None:
    _station("OLD").to_target(target)


def test_a_skipped_walk_names_the_table_and_no_password(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A password may stand in the query, where nothing hides it: the warning names the table only."""

    def there(_self: object, _target: str, **_kwargs: object) -> None:
        msg = "Table 'w' already exists in the database, aborting write due to if_exists='fail'."
        raise TargetExistsError(msg)

    monkeypatch.setattr(ExportMixin, "to_target", there)

    TimeseriesValues.to_target(
        _Walk(["00001"]), "postgresql://localhost/dwd?user=u&password=SECRET&table=w", if_exists="skip"
    )

    said = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert said == ["Table w exists: nothing was written (if_exists='skip')."]


@pytest.mark.parametrize("sink", ["duckdb", "sqlite"])
@pytest.mark.parametrize(
    ("if_exists", "stations_after", "read", "refused"),
    [
        pytest.param("skip", ["OLD"], ["b"], False, id="skip"),
        pytest.param("fail", ["OLD"], ["b"], True, id="fail"),
        pytest.param("replace", ["b", "c", "d"], ["b", "c", "d"], False, id="replace"),
        pytest.param("append", ["OLD", "b", "c", "d"], ["b", "c", "d"], False, id="append"),
    ],
)
def test_if_exists_of_several_stations_where_the_table_is_there(
    tmp_path: Path,
    sink: str,
    if_exists: str,
    stations_after: list[str],
    read: list[str],
    refused: bool,  # noqa: FBT001
) -> None:
    """`skip` appended every station after the first to the table it was to leave alone (OLD, c, d)."""
    if sink == "duckdb":
        pytest.importorskip("duckdb")
        target, stations = f"duckdb:///{tmp_path / 't.duckdb'}?table=w", _duckdb_stations
        database = tmp_path / "t.duckdb"
    else:
        target, stations = f"sqlite:///{tmp_path / 't.sqlite'}?table=w", _sqlite_stations
        database = tmp_path / "t.sqlite"
    _old(target)
    walk = _Walk(["b", "c", "d"])

    if refused:
        with pytest.raises(ExportRefusedError, match="already exists"):
            walk.to_target(target, if_exists)
    else:
        walk.to_target(target, if_exists)

    assert stations(database) == stations_after
    # the walk is not read further than it must be: a target that is there is told by the first station
    assert walk.read == read


@pytest.mark.parametrize("sink", ["duckdb", "sqlite"])
@pytest.mark.parametrize("if_exists", ["skip", "fail", "replace", "append"])
def test_if_exists_of_several_stations_where_the_table_is_not_there(tmp_path: Path, sink: str, if_exists: str) -> None:
    """Whatever the word, a table that is not there is written with every station."""
    if sink == "duckdb":
        pytest.importorskip("duckdb")
        target, stations, database = (
            f"duckdb:///{tmp_path / 't.duckdb'}?table=w",
            _duckdb_stations,
            tmp_path / "t.duckdb",
        )
    else:
        target, stations, database = (
            f"sqlite:///{tmp_path / 't.sqlite'}?table=w",
            _sqlite_stations,
            tmp_path / "t.sqlite",
        )
    walk = _Walk(["b", "c", "d"])

    walk.to_target(target, if_exists)

    assert stations(database) == ["b", "c", "d"]
    assert walk.read == ["b", "c", "d"]


def test_skip_is_not_taken_for_every_refusal() -> None:
    """Only a target that is there is skipped: a word the sink does not take is refused with `skip` as with `fail`."""
    walk = _Walk(["b", "c"])
    with pytest.raises(ExportRefusedError, match="if_exists='skip' is not supported for InfluxDB"):
        walk.to_target("influxdb://localhost/?database=dwd&table=weather", "skip")
    assert walk.read == ["b"]


def test_skip_of_a_file_that_is_there_reads_one_station(tmp_path: Path) -> None:
    """The same for a file target: it is there, nothing is written and nothing more is read."""
    filename = tmp_path / "data.csv"
    filename.write_text("kept")
    walk = _Walk(["b", "c", "d"])

    walk.to_target(f"file://{filename}", "skip")

    assert filename.read_text() == "kept"
    assert walk.read == ["b"]


def test_a_dot_in_the_table_name_is_part_of_the_name_and_no_schema(tmp_path: Path) -> None:
    """`?table=archive.weather` was `weather` of the schema `archive`: it is one table name, as it is in SQLite."""
    duckdb = pytest.importorskip("duckdb")
    database = tmp_path / "t.duckdb"
    connection = duckdb.connect(str(database))
    connection.execute("CREATE SCHEMA archive")
    connection.execute("CREATE TABLE archive.weather (station_id VARCHAR)")
    connection.close()

    _station("00001").to_target(f"duckdb:///{database}?table=archive.weather", if_exists="replace")

    connection = duckdb.connect(str(database), read_only=True)
    try:
        assert connection.execute("SELECT COUNT(*) FROM archive.weather").fetchone() == (0,)
        assert connection.execute('SELECT station_id FROM main."archive.weather"').fetchall() == [("00001",)]
    finally:
        connection.close()


def test_tables_that_differ_in_a_letter_beyond_ascii_are_two_tables_as_duckdb_has_them(tmp_path: Path) -> None:
    """SQL's `lower()` says `Ä` is `ä`, the catalog does not: `ä` is not there and is written, not skipped."""
    duckdb = pytest.importorskip("duckdb")
    database = tmp_path / "t.duckdb"
    _station("00001").to_target(f"duckdb:///{database}?table=%C3%84")

    for if_exists in ("append", "fail", "skip"):
        _station("00002").to_target(f"duckdb:///{database}?table=%C3%A4", if_exists=if_exists)  # ty: ignore[invalid-argument-type]
        connection = duckdb.connect(str(database))
        connection.execute('DROP TABLE "ä"')
        connection.close()
