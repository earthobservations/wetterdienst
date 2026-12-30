# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the InfluxDB sink hands its client, for each version, without a server (GH-4942)."""

from __future__ import annotations

import datetime as dt
import logging
import sys
from unittest import mock

import polars as pl
import pytest

from wetterdienst.exceptions import ExportRefusedError, MissingDependencyError
from wetterdienst.model.result import ValuesResult

pytest.importorskip("influxdb")
pytest.importorskip("influxdb_client")
pytest.importorskip("influxdb_client_3")

from influxdb_client.client.write_api import SYNCHRONOUS
from influxdb_client_3.write_client.client.write_api import WriteType

V1 = "influxdb://localhost/?database=dwd&table=weather"
V2 = "influxdb2://localhost/?database=dwd&table=weather"
V3 = "influxdb3://localhost/?database=dwd&table=weather"


def _result(df: pl.DataFrame) -> ValuesResult:
    return ValuesResult(stations=None, df=df)  # ty: ignore[invalid-argument-type]


def _frame(**columns: list) -> pl.DataFrame:
    rows = len(next(iter(columns.values())))
    return pl.DataFrame(
        {
            "station_id": ["01048"] * rows,
            "resolution": ["daily"] * rows,
            "dataset": ["kl"] * rows,
            "timestamp": [dt.datetime(2025, 1, day + 1, tzinfo=dt.UTC) for day in range(rows)],
            **columns,
        }
    )


# one reading with flags and one without
LONG = _frame(parameter=["wind_speed", "wind_speed"], value=[1.5, 2.5], quality_flags=["E", None])
# flags are columns of their parameters, a `raw:` one written where its value is; a column `quality_flags` of its own
# belongs to no reading and is not written
WIDE = _frame(wind_speed=[1.5], wind_speed_quality_flags=["3,raw:x"], quality_flags=["9"])

_TAGS = {"station_id": "01048", "resolution": "daily", "dataset": "kl"}
_LONG_POINTS = [
    {
        "measurement": "weather",
        "time": "2025-01-01T00:00:00+00:00",
        "tags": {**_TAGS, "parameter": "wind_speed"},
        "fields": {"value": 1.5, "quality_flags": "E"},
    },
    {
        "measurement": "weather",
        "time": "2025-01-02T00:00:00+00:00",
        "tags": {**_TAGS, "parameter": "wind_speed"},
        "fields": {"value": 2.5},
    },
]
_WIDE_POINTS = [
    {
        "measurement": "weather",
        "time": "2025-01-01T00:00:00+00:00",
        "tags": _TAGS,
        "fields": {"wind_speed": 1.5, "wind_speed_quality_flags": "3,raw:x"},
    },
]
_LONG_LINES = [
    (
        'weather,dataset=kl,parameter=wind_speed,resolution=daily,station_id=01048 quality_flags="E",value=1.5 '
        "1735689600000000000"
    ),
    "weather,dataset=kl,parameter=wind_speed,resolution=daily,station_id=01048 value=2.5 1735776000000000000",
]
_WIDE_LINES = [
    (
        'weather,dataset=kl,resolution=daily,station_id=01048 wind_speed=1.5,wind_speed_quality_flags="3,raw:x" '
        "1735689600000000000"
    ),
]


@pytest.mark.parametrize(("df", "points"), [(LONG, _LONG_POINTS), (WIDE, _WIDE_POINTS)], ids=["long", "wide"])
def test_influxdb1_creates_the_database_and_writes_dicts(df: pl.DataFrame, points: list[dict]) -> None:
    """The database first, then every point in batches."""
    with mock.patch("influxdb.InfluxDBClient") as client:
        _result(df).to_target(V1)
    assert [name for name, _, _ in client.return_value.method_calls] == ["create_database", "write_points"]
    client.return_value.create_database.assert_called_once_with("dwd")
    client.return_value.write_points.assert_called_once_with(points=points, batch_size=50000)


@pytest.mark.parametrize(("df", "lines"), [(LONG, _LONG_LINES), (WIDE, _WIDE_LINES)], ids=["long", "wide"])
def test_influxdb2_writes_points_at_once_and_closes(df: pl.DataFrame, lines: list[str]) -> None:
    """Synchronously, so that the write has happened when the call returns."""
    with mock.patch("influxdb_client.InfluxDBClient") as client:
        _result(df).to_target(V2)
    client.assert_called_once_with(url="http://localhost:8086", org="", token="")
    client.return_value.write_api.assert_called_once_with(write_options=SYNCHRONOUS)
    write_api = client.return_value.write_api.return_value
    assert [name for name, _, _ in write_api.method_calls] == ["write", "close"]
    assert write_api.write.call_args.kwargs["bucket"] == "dwd"
    records = write_api.write.call_args.kwargs["record"]
    assert [point.to_line_protocol() for point in records] == lines


@pytest.mark.parametrize(("df", "lines"), [(LONG, _LONG_LINES), (WIDE, _WIDE_LINES)], ids=["long", "wide"])
def test_influxdb3_writes_points(df: pl.DataFrame, lines: list[str]) -> None:
    """The points are the lines of InfluxDB 2."""
    with mock.patch("influxdb_client_3.InfluxDBClient3") as client:
        _result(df).to_target(V3)
    # the client reads `write_options` and so passes this by; synchronous is its default all the same
    assert client.call_args.kwargs["write_client_options"]["WriteOptions"].write_type == WriteType.synchronous
    records = client.return_value.write.call_args.kwargs["record"]
    assert [point.to_line_protocol() for point in records] == lines


def test_an_unknown_version_is_refused() -> None:
    """Any protocol that starts with `influxdb` reaches the sink."""
    with pytest.raises(ExportRefusedError, match="Unknown protocol variant 'influxdb4' for InfluxDB"):
        _result(LONG).to_target("influxdb4://localhost/?database=dwd")


@pytest.mark.parametrize(
    ("target", "client", "version"),
    [
        (V1, "influxdb.InfluxDBClient", 1),
        (V2, "influxdb_client.InfluxDBClient", 2),
        (V3, "influxdb_client_3.InfluxDBClient3", 3),
    ],
)
def test_the_start_and_the_end_of_a_write_are_logged(
    caplog: pytest.LogCaptureFixture, target: str, client: str, version: int
) -> None:
    """With the version, the database and the table."""
    with caplog.at_level(logging.INFO, logger="wetterdienst.io.sinks"), mock.patch(client):
        _result(LONG).to_target(target)
    assert [record.getMessage() for record in caplog.records if record.name == "wetterdienst.io.sinks"] == [
        f"Writing to InfluxDB version {version}. database=dwd, table=weather",
        "Writing to InfluxDB finished",
    ]


@pytest.mark.parametrize(
    ("target", "module", "version"), [(V1, "influxdb", 1), (V2, "influxdb_client", 2), (V3, "influxdb_client_3", 3)]
)
def test_a_missing_client_names_the_extra(
    monkeypatch: pytest.MonkeyPatch, target: str, module: str, version: int
) -> None:
    """Each version imports a client of its own."""
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(MissingDependencyError, match=rf"Writing to InfluxDB {version}.*\[influxdb\]"):
        _result(LONG).to_target(target)
