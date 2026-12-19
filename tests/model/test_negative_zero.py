# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A negative zero is zero: `-0.0` of a source or a rounded small negative number is no reading below 0 (GH-4864).

SMHI writes `"-0.0"` (parameter 19, station 98230, 2026-12-07: 2 of 131 values of the file); `to_json()` gave
`"value": -0.0` and `to_csv()` `-0.0`. Any source that writes it does the same, and the rounding of a small negative
value makes one.
"""

from __future__ import annotations

import math
import re

import polars as pl
import pytest

from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util.polars_util import number_without_negative_zero, without_negative_zero


def _signs(values: list[float | None]) -> list[float | None]:
    return [None if value is None else math.copysign(1.0, value) for value in values]


def test_a_negative_zero_becomes_zero_and_nothing_else_changes() -> None:
    """Zero, the sign of everything else, a null and a NaN stay as they are."""
    frame = pl.DataFrame({"value": [-0.0, 0.0, -0.04, 1.5, None, float("nan"), float("-inf")]})
    out = frame.select(without_negative_zero(pl.col("value")).alias("value")).to_series().to_list()
    assert out[:5] == [0.0, 0.0, -0.04, 1.5, None]
    assert _signs(out[:2]) == [1.0, 1.0]
    assert math.isnan(out[5])
    assert out[6] == float("-inf")
    assert number_without_negative_zero(-0.0) == 0.0
    assert math.copysign(1.0, number_without_negative_zero(-0.0)) == 1.0
    assert number_without_negative_zero(-3.5) == -3.5


@pytest.mark.parametrize("convert_units", [True, False])
def test_a_negative_zero_of_a_source_and_a_rounded_one_are_zero_in_every_output(
    monkeypatch: pytest.MonkeyPatch,
    convert_units: bool,  # noqa: FBT001
) -> None:
    """Both are in the readings: the source's `-0.0`, and (converted units round) `-1e-9` that rounds to `-0.0`."""
    serve_custom(
        monkeypatch,
        {"00001": {at(2020, 1, 1): -0.0, at(2020, 1, 2): -1e-9, at(2020, 1, 3): -1.5, at(2020, 1, 4): 0.0}},
    )
    request = DwdObservationRequest(
        parameters=[DAILY], start=at(2020, 1, 1), end=at(2020, 1, 4), options=Options(convert_units=convert_units)
    ).all()
    result = request.values().all()

    values = result.df.sort("timestamp").get_column("value").to_list()
    assert _signs(values)[0] == 1.0
    assert _signs(values)[3] == 1.0
    assert values[2] == -1.5
    if convert_units:
        # rounded to the decimals of the unit, -1e-9 is -0.0
        assert values[1] == 0.0
        assert _signs(values)[1] == 1.0
    for text in (result.to_csv(), result.to_json()):
        assert not re.search(r"-0\.0(?![0-9])", text), text


def test_the_sum_and_the_mean_of_a_statistic_that_round_to_a_negative_zero_are_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rounded to six decimals where it is made: a sum of `-1e-9` is `-0.0` there."""
    serve_custom(monkeypatch, {"00001": {at(2020, 1, 1): -1e-9, at(2020, 1, 2): -1e-9, at(2020, 1, 3): -1e-9}})
    request = DwdObservationRequest(
        parameters=[DAILY], start=at(2020, 1, 1), end=at(2020, 1, 3), options=Options(convert_units=False)
    ).all()
    result = request.values().statistics("sum,mean,min,max", by="year", max_missing=400)

    (series,) = result.series_dicts()
    (group,) = series["groups"]
    for name in ("sum", "mean"):
        assert group[name] == 0.0
        assert math.copysign(1.0, group[name]) == 1.0


def test_a_summary_that_rounds_to_a_negative_zero_is_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """The weighted value of `summarize` is rounded to the decimals of its parameter, and `-1e-9` is `-0.0` there."""
    serve_custom(monkeypatch, {"00001": {at(2020, 1, 1): -1e-9}, "00002": {at(2020, 1, 1): -2e-9}})
    request = DwdObservationRequest(parameters=[DAILY], start=at(2020, 1, 1), end=at(2020, 1, 1))
    result = request.summarize(latlon=(53.6, 10.0))

    values = result.df.get_column("value").to_list()
    assert values
    assert values[0] == 0.0
    assert math.copysign(1.0, values[0]) == 1.0
