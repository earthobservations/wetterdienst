# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A stream writes the frame of a station in batches of rows, and the bytes are those of one batch (GH-4940)."""

# ruff: noqa: F811 (the fixtures imported from the other tests are arguments of these)
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.ui.test_metrics import _series, fresh_mcp, served  # noqa: F401
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from tests.ui.test_work_stops_at_timeout import STATIONS, SlowProvider, _params, slow  # noqa: F401
from wetterdienst.model.result import ValuesResult
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import streaming
from wetterdienst.util.datetime import timestamps_to_string

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi.testclient import TestClient

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_UTC = dt.UTC


def _frame(station: str, rows: int) -> pl.DataFrame:
    """Give rows with what `json` and polars write differently, or could lose: a tiny number, a null, a NaN."""
    numbers = [0.00005, 1e16, -0.0, None, float("nan"), 100.0, 0.1]
    return pl.DataFrame(
        {
            "station_id": [station] * rows,
            "timestamp": [dt.datetime(2000, 1, 1, tzinfo=_UTC) + dt.timedelta(days=i) for i in range(rows)],
            "value": [numbers[i % len(numbers)] for i in range(rows)],
            "quality_flags": [None if i % 3 else "raw:-999,é" for i in range(rows)],
        },
        schema={
            "station_id": pl.String,
            "timestamp": pl.Datetime("us", "UTC"),
            "value": pl.Float64,
            "quality_flags": pl.String,
        },
    )


def _ndjson(frames: list[pl.DataFrame]) -> list[bytes]:
    return list(
        streaming.ndjson_stream(
            {"metadata": {}},
            iter(frames),
            lambda df: timestamps_to_string(df, ["timestamp"]).to_dicts(),
            lambda stations, rows: {"counts": {"stations": stations, "rows": rows}},
            lambda e: {"detail": str(e)},
        )
    )


def _csv(frames: list[pl.DataFrame], schema: pl.Schema | None = None) -> list[bytes]:
    return list(
        streaming.csv_stream(
            iter(frames),
            lambda df, header: df.write_csv(include_header=header),
            lambda: _frame("00000", 0),
            lambda _e: None,
            schema,
        )
    )


@pytest.mark.parametrize("stream", [_ndjson, _csv])
@pytest.mark.parametrize("size", [1, 3, 4, 7])
@pytest.mark.parametrize(
    "heights",
    [(10,), (0,), (0, 5), (5, 0, 8), (4, 4)],
    ids=lambda heights: "-".join(map(str, heights)),
)
def test_batches_change_no_byte(
    monkeypatch: pytest.MonkeyPatch,
    stream: Any,  # noqa: ANN401
    size: int,
    heights: tuple[int, ...],
) -> None:
    """The answer written in batches is the answer written station by station, a header and an empty station too."""
    frames = [_frame(f"{index:05d}", rows) for index, rows in enumerate(heights)]
    monkeypatch.setattr(streaming, "ROWS_BATCH", 1_000)
    whole = stream(frames)
    monkeypatch.setattr(streaming, "ROWS_BATCH", size)
    batched = stream(frames)

    assert b"".join(batched) == b"".join(whole)


@pytest.mark.parametrize("stream", [_ndjson, _csv])
def test_a_long_station_is_written_in_chunks_of_the_batch(monkeypatch: pytest.MonkeyPatch, stream: Any) -> None:  # noqa: ANN401
    """No chunk holds more rows than a batch, so that no more than that is built at once."""
    monkeypatch.setattr(streaming, "ROWS_BATCH", 4)
    chunks = stream([_frame("00000", 10)])

    lines = [chunk.count(b"\n") for chunk in chunks]
    # ndjson: the head, the batches, the end; csv: the batches, the first with the header
    assert lines == ([1, 4, 4, 2, 1] if stream is _ndjson else [5, 4, 2])


def test_the_next_batch_is_not_built_before_it_is_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows of a batch are made when its chunk is asked for, so a stream that is given up builds no more."""
    monkeypatch.setattr(streaming, "ROWS_BATCH", 4)
    built: list[int] = []

    def to_rows(df: pl.DataFrame) -> list[dict[str, Any]]:
        built.append(df.height)
        return ValuesResult._to_dict(df)  # type: ignore[return-value]  # noqa: SLF001

    chunks = streaming.ndjson_stream({}, iter([_frame("00000", 10)]), to_rows, lambda _s, _r: {}, lambda _e: {})
    next(chunks)
    assert built == []
    next(chunks)
    assert built == [4]
    chunks.close()
    assert built == [4]


def test_a_stream_of_many_batches_is_counted_as_one_request(
    served: tuple[TestClient, Callable[[], str], int],
    slow: SlowProvider,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The metrics count a request once, however many chunks each of its stations is written in."""

    def five_days(*_args: object, **_kwargs: object) -> pl.DataFrame:
        days = [dt.datetime(2000, 1, day, tzinfo=_UTC) for day in range(1, 6)]
        return pl.DataFrame(
            {"timestamp": days, "parameter": ["tmk"] * 5, "value": [0.1] * 5},
            schema_overrides={"timestamp": pl.Datetime("us", "UTC")},
        )

    monkeypatch.setattr(DwdObservationRequest._values, "_collect_station_parameter_or_dataset", five_days)  # noqa: SLF001
    monkeypatch.setattr(streaming, "ROWS_BATCH", 2)
    client, scrape, _ = served

    response = client.get("/api/v1/values", params=_params(STATIONS[:3], format="ndjson"))

    assert response.status_code == 200
    # the head, five rows of each of three stations, the end
    assert len(response.content.splitlines()) == 17
    requests = _series(scrape(), "wetterdienst_requests_total")
    assert list(requests.values()) == [1]
    assert 'status="200"' in next(iter(requests))
