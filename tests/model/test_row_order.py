# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The same request answers in the same order each time it is made (GH-5268).

A `unique` or a `group_by` of polars that does not keep the order gives another one on every call. Where the frame
reaches the answer, as the series of `metadata.search` (in the order the rows first name them) or the warnings (in
the order they were noted), so did the order of the answer.
"""

from __future__ import annotations

import datetime as dt
import zipfile
from io import BytesIO
from typing import TYPE_CHECKING

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests.provider.value_stubs import STUBS
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model import open_window
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.imgw.meteorology.api import ImgwMeteorologyValues
from wetterdienst.provider.metno.frost import api as frost_api
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from wetterdienst.model.result import StationsResult

#: enough calls that an order left to chance comes out another way in at least one of them
REPEATS = 10


@pytest.mark.parametrize(
    "name",
    [
        "noaa/ghcn daily/data",
        "noaa/ghcn daily/gusts",
        "noaa/ghcn daily/gust not reported",
        "imgw/hydrology daily/hydrology",
    ],
)
def test_a_repeated_request_lists_rows_and_series_in_one_order(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows chosen and the series searched come in the same order every time."""
    stations: list[StationsResult] = []
    read_all = TimeseriesValues.all

    def keep_the_stations(self: TimeseriesValues, **rows: object) -> object:
        stations.append(self._sr)
        return read_all(self, **rows)  # type: ignore[arg-type]

    monkeypatch.setattr(TimeseriesValues, "all", keep_the_stations)
    next(stub for stub in STUBS if stub.provider == name).build(monkeypatch)
    request = stations[-1]

    first, *others = [request.values().all(sort="-timestamp", max_rows=50) for _ in range(REPEATS)]

    assert first.search is not None
    assert first.search.series.height > 1
    for other in others:
        assert other.search is not None
        assert_frame_equal(other.search.series, first.search.series)
        assert_frame_equal(other.df, first.df)


def test_a_monthly_file_of_imgw_is_read_in_one_order_each_time() -> None:
    """The rows of a meteorological archive, several parameters a day, come in the order of the file."""
    lines = []
    for day in range(1, 29):
        fields = [""] * 16
        fields[0], fields[2], fields[3], fields[4] = "249180020", "2010", "02", f"{day:02d}"
        fields[5], fields[8], fields[10] = "1.0", "2", "3"
        lines.append(",".join(fields))
    content = BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("o_d_02_2010.csv", "\n".join(lines).encode("latin-1"))

    def read() -> pl.DataFrame:
        return ImgwMeteorologyValues._parse_file(  # noqa: SLF001
            ImgwMeteorologyValues.__new__(ImgwMeteorologyValues),
            file=File(url="https://example.invalid/2010_02_o.zip", content=BytesIO(content.getvalue()), status=200),
            station_id="249180020",
            resolution=Resolution.DAILY,
            file_schema=ImgwMeteorologyValues._file_schema[Resolution.DAILY]["precipitation"],  # noqa: SLF001
        )

    first, *others = [read() for _ in range(REPEATS)]

    assert first.get_column("parameter").n_unique() > 1
    for other in others:
        assert_frame_equal(other, first)


#: parameters enough that a grouping that keeps no order does not give the same one by chance
_PARAMETERS = [f"parameter_{number:02d}" for number in range(12)]
_DAY = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def test_open_windows_are_told_in_one_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning of the windows not closed names the parameters in the same order each time."""
    noted: list[str] = []
    monkeypatch.setattr(open_window, "note_open_window", lambda name, *_args, **_kwargs: noted.append(name))
    frame = pl.DataFrame(
        {"parameter": _PARAMETERS[::-1], "timestamp": [_DAY] * 12, "closes": [_DAY] * 12},
    )

    for _ in range(REPEATS):
        open_window.tell_open_window(frame, {name: name for name in _PARAMETERS}, _DAY, _DAY, returned=True)

    assert noted == _PARAMETERS * REPEATS


def test_dates_left_out_by_frost_are_told_in_one_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning of the dates of another series names the parameters in the same order each time."""
    noted: list[str] = []
    monkeypatch.setattr(frost_api, "note_left_out", lambda name, *_args, **_kwargs: noted.append(name))
    monkeypatch.setattr(frost_api, "_LEFT_OUT_BECAUSE", dict.fromkeys(_PARAMETERS, "another series"))
    left_out = pl.DataFrame({"parameter": _PARAMETERS[::-1], "timestamp": [_DAY] * 12})

    for _ in range(REPEATS):
        frost_api._tell_left_out(  # noqa: SLF001
            left_out,
            pl.DataFrame(),
            {name: name for name in _PARAMETERS},
            start=_DAY,
            end=_DAY,
            resolution="daily",
        )

    assert noted == _PARAMETERS * REPEATS
