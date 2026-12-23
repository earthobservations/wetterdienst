# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The short ways of the core for a request of one dataset answer as the long ones do (GH-5019)."""

from __future__ import annotations

import datetime as dt
import logging
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from wetterdienst import Settings
from wetterdienst.model.values import TimeseriesValues, _value_as_number
from wetterdienst.provider.dwd.observation import DwdObservationRequest

if TYPE_CHECKING:
    from wetterdienst.model.values import TimeseriesValues as Values

UTC = ZoneInfo("UTC")


@pytest.mark.parametrize(
    "cells",
    [["12.5", " 3 ", "nope", "nan", "", None], [1, 2, None]],
    ids=["text", "integer"],
)
def test_the_cells_that_are_no_number_are_counted_only_where_the_line_is_logged(
    cells: list, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The count reads every cell again, and the numbers are the same with it and without."""
    df = pl.DataFrame({"value": cells})
    counted = []
    select = pl.DataFrame.select

    def counting(frame: pl.DataFrame, *args: object, **kwargs: object) -> pl.DataFrame:
        counted.append(args)
        return select(frame, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    numbers = {}
    for level in (logging.INFO, logging.DEBUG):
        counted.clear()
        caplog.clear()
        caplog.set_level(level, logger="wetterdienst.model.values")
        with monkeypatch.context() as patch:
            patch.setattr(pl.DataFrame, "select", counting)
            expression = _value_as_number(df, "Provider")
        numbers[level] = df.select(expression)
        assert len(counted) == (1 if level == logging.DEBUG else 0)

    assert_frame_equal(numbers[logging.INFO], numbers[logging.DEBUG])
    lines = [record.getMessage() for record in caplog.records]
    # text: "nope" and "nan", a blank is no reading; an integer column loses nothing in the cast
    assert lines == (["Provider: 2 of 6 value cells are no number and are null"] if cells[0] == "12.5" else [])


def test_one_dataset_is_humanized_as_several_are() -> None:
    """The lookup by name answers as the join does: other rows, nulls and names that chain stay as they are."""
    mapping = pl.DataFrame(
        {
            "resolution": ["daily", "daily"],
            "dataset": ["data", "data"],
            # `b` is both a name of the source and what `a` is called: each row is renamed once
            "parameter": ["a", "b"],
            "humanized": ["b", "c"],
        }
    )
    # a second dataset sends the same rows the long way
    both = pl.concat(
        [mapping, pl.DataFrame({"resolution": ["hourly"], "dataset": ["data"], "parameter": ["z"], "humanized": ["y"]})]
    )
    df = pl.DataFrame(
        {
            "resolution": ["daily", "daily", "daily", "10_minutes", "daily", None, "daily"],
            "dataset": ["data", "data", "data", "data", "other", "data", None],
            "parameter": ["a", "b", "unknown", "a", "a", "a", None],
            "value": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
        }
    )

    short = TimeseriesValues._humanize(df, mapping)  # noqa: SLF001

    assert short["parameter"].to_list() == ["b", "c", "unknown", "a", "a", "a", None]
    assert_frame_equal(short, TimeseriesValues._humanize(df, both))  # noqa: SLF001
    # the second dataset's row is renamed where the mapping holds both
    hourly = pl.DataFrame({"resolution": ["hourly"], "dataset": ["data"], "parameter": ["z"], "value": [8.0]})
    assert TimeseriesValues._humanize(hourly, both)["parameter"].to_list() == ["y"]  # noqa: SLF001
    assert TimeseriesValues._humanize(hourly, mapping)["parameter"].to_list() == ["z"]  # noqa: SLF001


def _values(monkeypatch: pytest.MonkeyPatch, parameters: list[tuple[str, str, str]], *, shape: str) -> Values:
    """Stand in DWD observation for a station whose readings come in no order."""
    request = DwdObservationRequest(
        parameters=parameters,
        start="2020-01-01",
        end="2020-01-03",
        settings=Settings(cache_disable=True),
    )
    request.options = request.options.model_copy(update={"shape": shape})
    stations = pl.DataFrame(
        {
            "resolution": [resolution for resolution, _, _ in parameters],
            "dataset": [dataset for _, dataset, _ in parameters],
            "station_id": ["00001"] * len(parameters),
            "start_timestamp": [dt.datetime(2000, 1, 1, tzinfo=UTC)] * len(parameters),
            "end_timestamp": [None] * len(parameters),
            "latitude": [52.0] * len(parameters),
            "longitude": [8.0] * len(parameters),
            "elevation": [10.0] * len(parameters),
            "name": ["a"] * len(parameters),
            "region": ["b"] * len(parameters),
        }
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: stations.lazy())

    def collect(_values: object, station_id: str, parameter_or_dataset: object) -> pl.DataFrame:
        stamps = [dt.datetime(2020, 1, day, tzinfo=UTC) for day in (3, 1, 2)]
        names = [p.name_original for p in parameter_or_dataset]  # ty: ignore[not-iterable]
        return pl.DataFrame(
            {
                "station_id": [station_id] * len(names) * 3,
                "parameter": [name for name in reversed(names) for _ in stamps],
                "timestamp": stamps * len(names),
                "value": ["1"] * len(names) * 3,
                "quality": [None] * len(names) * 3,
            },
            schema_overrides={"quality": pl.Float64},
        )

    values = request.filter_by_station_id("00001").values()
    monkeypatch.setattr(type(values), "_collect_station_parameter_or_dataset", collect)
    return values


@pytest.mark.parametrize("shape", ["long", "wide"])
@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param([("daily", "climate_summary", "temperature_air_mean_2m")], id="one-parameter"),
        pytest.param(
            [
                ("daily", "climate_summary", "temperature_air_mean_2m"),
                ("daily", "climate_summary", "humidity_relative_mean"),
            ],
            id="one-dataset",
        ),
        pytest.param(
            [
                ("hourly", "precipitation", "precipitation_amount"),
                ("daily", "climate_summary", "humidity_relative_mean"),
            ],
            id="two-datasets",
        ),
    ],
)
def test_the_rows_are_sorted_by_resolution_dataset_parameter_and_stamp(
    monkeypatch: pytest.MonkeyPatch, parameters: list[tuple[str, str, str]], shape: str
) -> None:
    """Whether or not a column that holds one value is left out of the sort, and in either shape."""
    df = _values(monkeypatch, parameters, shape=shape).all().df

    keys = (
        ["resolution", "dataset", "parameter", "timestamp"]
        if shape == "long"
        else ["resolution", "dataset", "timestamp"]
    )
    assert df.height == 3 * len(parameters) if shape == "long" else df.height > 0
    assert_frame_equal(df.select(keys), df.select(keys).sort(keys))
