# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The spelling hint of an unknown parameter is held to the statistic the name states (GH-4578).

The matcher kept the quantity (`_keeps_the_quantity`) and not the statistic, and it read a statistic only as a token
of its own: Frost's codes write one as a function (`min(relative_humidity P1D)`), so `min(relative` was no statistic
word and the minimum was answered with the mean. A name that states a statistic (a leading `min(`, `max(`, `mean(` or
`sum(`, or a last token `_min`, `_max`, `_mean` or `_sum`) is answered with a parameter that has it as a word of its
name or of its source code, or with none.

Offline: the names are refused from the metadata before anything is read.
"""

from __future__ import annotations

import re

import pytest

from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import InvalidParameterError
from wetterdienst.model.metadata import UNKNOWN_NAME_LIMIT, _carries_the_statistic, _stated_statistic, parse_parameters


def _refusal(provider: str, network: str, asked: str) -> str:
    with pytest.raises(InvalidParameterError) as raised:
        parse_parameters(asked, Wetterdienst.resolve(provider, network).metadata)
    return str(raised.value)


def _hint(text: str) -> str | None:
    found = re.search(r"Did you mean ((?:'[^']+'(?: or )?)+)\?", text)
    return found.group(1) if found else None


@pytest.mark.parametrize(
    ("item", "statistic"),
    [
        ("min(relative_humidity", "min"),
        ("max(surface_air_pressur", "max"),
        ("mean(air_temperature", "mean"),
        ("sum(precipitation_amount", "sum"),
        ("humidity_rel_shelter_max", "max"),
        ("precip_quantity_max", "max"),
        ("discharge_min", "min"),
        ("temperature_mean", "mean"),
        ("rainfall_sum", "sum"),
        # a function wins over a last token
        ("max(wind_speed P1D)_min", "max"),
    ],
)
def test_a_name_states_a_statistic_as_a_function_or_a_last_token(item: str, statistic: str) -> None:
    """The four words are read as a leading function or as the last token, and nowhere else."""
    assert _stated_statistic(item) == statistic


@pytest.mark.parametrize(
    "item",
    [
        # a misspelled statistic is none
        "temperature_air_maxx",
        "temperature_air_mxa",
        "maximum(air_temperature",
        # a statistic in the middle or at the start is not read (the quantity rules of #4580 are not these)
        "temperature_air_max_2m",
        "max_temperature",
        "mean_temp_dew",
        "tmax",
        "air_temperature",
        "",
    ],
)
def test_a_name_that_states_no_statistic_is_held_to_none(item: str) -> None:
    """What the matcher does not read as a statistic it holds to none, as before."""
    assert _stated_statistic(item) is None


@pytest.mark.parametrize(
    ("provider", "network", "where", "statistic", "carries"),
    [
        # a word of the name, of the source code, or the declared aggregation
        ("metno", "frost", "daily/data/humidity_relative_mean", "mean", True),
        ("metno", "frost", "daily/data/humidity_relative_mean", "max", False),
        ("metno", "frost", "daily/data/temperature_air_max_2m", "max", True),
        ("metno", "frost", "daily/data/wind_speed_rolling_mean_max", "mean", True),
        ("metno", "frost", "daily/data/precipitation_amount", "sum", True),
        ("metno", "frost", "daily/data/precipitation_amount", "max", False),
        # a reading is no statistic
        ("dwd", "poi", "hourly/data/temperature_air_2m", "mean", False),
        # a word of its own, not a part of one (`last_10min`)
        ("dmi", "observation", "hourly/data/wind_direction_mean_last_10min", "min", False),
        ("dmi", "observation", "hourly/data/wind_direction_mean_last_10min", "mean", True),
    ],
)
def test_a_parameter_carries_a_statistic_as_a_word_a_code_or_an_aggregation(
    provider: str,
    network: str,
    where: str,
    statistic: str,
    carries: bool,  # noqa: FBT001
) -> None:
    """The word of the name or of the code, not a part of one (`10min`), or what the parameter is by its aggregation."""
    (model,) = parse_parameters(where, Wetterdienst.resolve(provider, network).metadata)
    assert _carries_the_statistic(model, statistic) is carries


#: the cases of GH-4578: the quantity is right, the statistic is not, and the base hinted the mean (or the amount)
NO_HINT = [
    ("metno", "frost", "daily/data/min(relative_humidity", "daily/data/humidity_relative_mean"),
    ("metno", "frost", "daily/data/max(surface_air_pressur", "daily/data/pressure_air_site_mean"),
    ("rmi", "observation", "daily/data/humidity_rel_shelter_max", "daily/data/humidity_relative_mean"),
    ("rmi", "observation", "daily/data/precip_quantity_max", "daily/data/precipitation_amount"),
    ("rmi", "observation", "hourly/data/precip_quantity_max", "hourly/data/precipitation_amount"),
    ("rmi", "observation", "hourly/data/humidity_rel_shelter_max", "hourly/data/humidity_relative_mean"),
    # other statistics, found by the sweep of GH-4578: the minimum for the maximum, the mean for the sum
    ("rmi", "observation", "daily/data/temperature_air_sum", "daily/data/temperature_air_min_2m"),
    ("rmi", "observation", "daily/data/temp_avg_max", "daily/data/temperature_air_mean_2m"),
    # several datasets: the statistic rule is the only thing that changes there
    ("dwd", "observation", "daily/climate_summary/wind_gust_min", "wind_gust_max"),
    # no parameter that differs from the first guess only in its statistic: a reading, or a name of two statistics
    ("geosphere", "observation", "hourly/data/temperature_air_min", "hourly/data/temperature_air_2m"),
    (
        "geosphere",
        "observation",
        "daily/data/temperature_air_mean_daily_max",
        "daily/data/temperature_air_mean_minmax_2m",
    ),
    ("dmi", "observation", "hourly/data/wind_speed_max", "hourly/data/wind_speed_mean"),
    # a name of two statistics (the mean of the daily maxima) is not turned into the one it ends with
    ("knmi", "observation", "daily/data/temperature_air_mean_daily_max", "daily/data/temperature_air_mean_2m"),
    ("metno", "frost", "daily/data/wind_speed_max", "daily/data/wind_speed_mean"),
]


@pytest.mark.parametrize(("provider", "network", "asked", "base_hint"), NO_HINT)
def test_a_name_of_a_statistic_is_not_answered_with_another_statistic(
    provider: str, network: str, asked: str, base_hint: str
) -> None:
    """The refusal has no hint, still lists the names, and the one the base hinted is among them."""
    text = _refusal(provider, network, asked)
    assert _hint(text) is None, text
    assert "Did you mean" not in text
    assert len(text) < UNKNOWN_NAME_LIMIT
    # the names are still listed, and the one the base hinted is among them, though no longer first
    assert base_hint.rsplit("/", 1)[-1] in text


#: where the statistic is the right one the hint stays: a function, a last token, and a parameter whose code says it
KEPT_HINT = [
    ("metno", "frost", "daily/data/max(air_temperatur", "'daily/data/temperature_air_max_2m'"),
    ("metno", "frost", "daily/data/min(air_temperatur", "'daily/data/temperature_air_min_2m'"),
    ("metno", "frost", "daily/data/mean(surface_air_pressur", "'daily/data/pressure_air_site_mean'"),
    # `precipitation_amount` states no statistic, its Frost code `sum(precipitation_amount P1D)` does
    ("metno", "frost", "daily/data/sum(precipitation_amoun", "'daily/data/precipitation_amount'"),
    ("ea", "hydrology", "daily/data/discharg_max", "'daily/data/discharge_max'"),
    ("dwd", "observation", "daily/climate_summary/temperature_air_max", "'temperature_air_max_2m'"),
    ("dwd", "observation", "daily/climate_summary/temperature_air_mean", "'temperature_air_mean_2m'"),
    ("rmi", "observation", "daily/data/temperature_air_max", "'daily/data/temperature_air_max_2m'"),
]

#: the guess was the right quantity of another statistic: the hint is the same parameter with the stated one (the
#: base hinted `humidity_relative_min` for `max(humidity_relative`, the mean for the sum, a reading for the minimum)
TWIN_HINT = [
    ("aemet", "observation", "daily/data/max(humidity_relative", "'daily/data/humidity_relative_max'"),
    ("knmi", "observation", "daily/data/max(temperature_air", "'daily/data/temperature_air_max_2m'"),
    ("geosphere", "observation", "monthly/data/max(precipitation_amount", "'monthly/data/precipitation_amount_max'"),
    # `precipitation_amount` is a sum by its aggregation, and is what the name of the sum is answered with
    ("geosphere", "observation", "monthly/data/sum(precipitation_amount_ma", "'monthly/data/precipitation_amount'"),
    # several datasets: written as the base wrote it
    ("meteofrance", "observation", "hourly/core/max(temperature_air_2m", "'temperature_air_max_2m'"),
]


@pytest.mark.parametrize(("provider", "network", "asked", "hint"), TWIN_HINT)
def test_a_name_of_another_statistic_is_answered_with_the_same_parameter_of_the_one_stated(
    provider: str, network: str, asked: str, hint: str
) -> None:
    """The guess is replaced by the parameter that differs from it only in its statistic, never by another one."""
    assert _hint(_refusal(provider, network, asked)) == hint


@pytest.mark.parametrize(("provider", "network", "asked", "hint"), KEPT_HINT)
def test_a_name_of_the_right_statistic_keeps_its_hint(provider: str, network: str, asked: str, hint: str) -> None:
    """The hint is what it was where it has the statistic."""
    assert _hint(_refusal(provider, network, asked)) == hint


def test_a_name_that_states_no_statistic_is_hinted_as_before() -> None:
    """The base answered a quantity without a statistic with the closest name, whatever its statistic."""
    assert _hint(_refusal("metno", "frost", "daily/data/relative_humidity")) == "'daily/data/humidity_relative_mean'"
    assert _hint(_refusal("geosphere", "observation", "daily/data/precipitaton_amount")) == (
        "'daily/data/precipitation_amount'"
    )
