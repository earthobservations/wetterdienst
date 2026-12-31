# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`format=parquet` of the REST API's `values` (GH-4781): the file, what it says about itself, and where it is refused.

One stub of a DWD network (`row_options_stub`) answers. The rows of the file are held to those of the JSON answer of
the same request, and the metadata of the file to the block of that answer and to the headers.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
from typing import Any
from urllib.parse import unquote

import polars as pl
import pytest
from fastapi.testclient import TestClient

from tests.ui.row_options_stub import TMAX, TMIN, serve
from wetterdienst.io.formats import PARQUET_MEDIA_TYPE
from wetterdienst.ui.restapi import app

pytestmark = pytest.mark.usefixtures("_stub")

_BASE = {
    "provider": "dwd",
    "network": "observation",
    "parameters": f"{TMIN},{TMAX}",
    "timestamp": "2018-01-01/2018-01-20",
    "stations": "00001,00002",
}
_NOW = "2026-11-26T09:44:00+00:00"


@pytest.fixture
def _stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the stub network, and have every answer retrieved at one time, so that answers can be compared."""
    serve(monkeypatch)
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _get(fmt: str = "parquet", **params: Any) -> Any:  # noqa: ANN401
    return TestClient(app).get("/api/v1/values", params={**_BASE, "format": fmt, **params})


def _rows_of_json(response: Any) -> list[tuple]:  # noqa: ANN401
    return [
        (row["station_id"], row["parameter"], dt.datetime.fromisoformat(row["timestamp"]), row["value"])
        for row in response.json()["values"]
    ]


def test_the_file_holds_the_rows_of_the_json_answer() -> None:
    """One body of the Parquet media type, whose rows polars reads back are those of the JSON."""
    response = _get()

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == PARQUET_MEDIA_TYPE
    frame = pl.read_parquet(io.BytesIO(response.content))
    assert frame.schema["timestamp"] == pl.Datetime("us", "UTC")
    assert frame.schema["value"] == pl.Float64
    read = list(frame.select("station_id", "parameter", "timestamp", "value").iter_rows())
    assert read == _rows_of_json(_get("json"))
    assert len(read) > 0


def test_the_file_and_the_headers_say_what_the_answer_is() -> None:
    """The key-value metadata has the keys of the export and the JSON's block; the headers say the same."""
    response = _get()
    block = _get("json").json()["metadata"]
    written = pl.read_parquet_metadata(io.BytesIO(response.content))

    assert json.loads(written["wetterdienst_metadata"]) == block
    assert written["license"] == "CC-BY-4.0"
    assert written["license_url"] == block["provider"]["license"]["url"]
    assert written["attribution"] == block["provider"]["attribution"]
    assert written["provider"] == block["provider"]["name_english"]
    assert written["processing_note"] == block["processing_note"]
    assert written["retrieved_at"] == _NOW
    assert response.headers["x-wetterdienst-license"] == "CC-BY-4.0"
    assert unquote(response.headers["x-wetterdienst-attribution"]) == block["provider"]["attribution"]
    assert response.headers["x-wetterdienst-retrieved-at"] == _NOW
    assert 'rel="license"' in response.headers["link"]


def test_with_metadata_adds_the_units_to_the_block_of_the_file() -> None:
    """`with_metadata` puts the units in the file's block, as it does in the JSON."""
    plain = json.loads(pl.read_parquet_metadata(io.BytesIO(_get().content))["wetterdienst_metadata"])
    heavy = json.loads(pl.read_parquet_metadata(io.BytesIO(_get(with_metadata=True).content))["wetterdienst_metadata"])

    assert heavy == _get("json", with_metadata=True).json()["metadata"]
    assert heavy != plain


def test_a_wide_shape_and_an_empty_answer_are_files_too() -> None:
    """The file is the frame: one column per parameter with `shape=wide`, and no row with its columns if none is."""
    wide = pl.read_parquet(io.BytesIO(_get(shape="wide").content))
    empty = _get(timestamp="2030-01-01/2030-01-03")

    assert {"temperature_air_min_2m", "temperature_air_max_2m"} <= set(wide.columns)
    assert empty.status_code == 200
    frame = pl.read_parquet(io.BytesIO(empty.content))
    assert frame.height == 0
    assert "value" in frame.columns


def test_pandas_reads_the_file() -> None:
    """Pandas reads the rows and the timestamps with their zone."""
    pytest.importorskip("pandas")
    import pandas as pd  # noqa: PLC0415

    response = _get()
    frame = pd.read_parquet(io.BytesIO(response.content))

    assert len(frame) == len(_rows_of_json(_get("json")))
    assert str(frame["timestamp"].dt.tz) == "UTC"


@pytest.mark.sql
def test_duckdb_reads_the_file_and_its_metadata(tmp_path: Any) -> None:  # noqa: ANN401
    """DuckDB reads the rows and the key-value metadata of a file saved from the answer."""
    duckdb = pytest.importorskip("duckdb")
    path = tmp_path / "values.parquet"
    path.write_bytes(_get().content)

    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        (count,) = connection.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()
        rows = connection.execute("SELECT key, value FROM parquet_kv_metadata(?)", [str(path)]).fetchall()

    assert count == len(_rows_of_json(_get("json")))
    assert {key.decode(): value.decode() for key, value in rows}["license"] == "CC-BY-4.0"


def test_a_result_above_rows_is_refused_and_told_of_the_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parquet is one body, held to `rows`; the refusal names `ndjson` and `csv`, which allow more."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "10")
    monkeypatch.setenv("WD_RESTAPI_MAX_STREAM_ROWS", "1000")

    response = _get()

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "more than the 10 this server sends as one answer" in detail
    assert "`format=ndjson` or `format=csv`" in detail
    assert _get("csv").status_code == 200


@pytest.mark.parametrize("route", ["stations", "interpolate", "summarize"])
def test_no_other_route_offers_it(route: str) -> None:
    """Parquet is `values`' alone."""
    response = TestClient(app).get(f"/api/v1/{route}", params={**_BASE, "format": "parquet"})

    assert response.status_code == 422
    assert "parquet" not in app.openapi()["paths"][f"/api/v1/{route}"]["get"]["responses"]["200"]["content"]


@pytest.mark.parametrize("fmt", ["parquet", "PARQUET"])
def test_the_values_tool_refuses_it_and_says_where_it_is_written(fmt: str) -> None:
    """A tool carries text: the call is refused before the route, and names the REST API."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> None:
        async with Client(build_mcp_server(app)) as client:
            tool = {tool.name: tool for tool in await client.list_tools()}["values"]
            assert "parquet" not in json.dumps(tool.input_schema["properties"]["format"])
            await client.call_tool("values", {**_BASE, "format": fmt})

    with pytest.raises(ToolError, match=r"/api/v1/values, format=parquet"):
        asyncio.run(call())
