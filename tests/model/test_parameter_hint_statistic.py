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
from types import SimpleNamespace
from typing import Any

import pytest

from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import InvalidParameterError
from wetterdienst.model.metadata import (
    UNKNOWN_NAME_LIMIT,
    _carries_the_statistic,
    _stated_statistic,
    _without_statistics,
    parse_parameters,
)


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
        # a `min` after something else than a number is the minimum
        ("wind_speed_last_min", "min"),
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
        # a `min` after a number is minutes
        "wind_speed_10_min",
        "precipitation_duration_10_min",
        "wind_speed_mean_last_5_min",
        "wind_speed_mean_last_10min",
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
        # a parameter that declares no aggregation and has no statistic word carries a stated mean, and none else
        ("rmi", "observation", "daily/data/wind_speed", "mean", True),
        ("rmi", "observation", "daily/data/wind_speed", "max", False),
        ("rmi", "observation", "daily/data/wind_speed", "min", False),
        ("rmi", "observation", "daily/data/wind_speed", "sum", False),
        # one that has a statistic word, or an aggregation, carries that one
        ("metno", "frost", "daily/data/temperature_air_max_2m", "mean", False),
        # the minutes of `last_10_min` are no minimum
        ("smhi", "observation", "hourly/data/wind_speed_mean_last_10min", "min", False),
        # a reading the source declares (`instant`) is no statistic; one that declares nothing may be the mean
        ("aemet", "observation", "hourly/data/temperature_air_2m", "mean", False),
        ("dwd", "poi", "hourly/data/temperature_air_2m", "mean", True),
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
    # a parameter that declares no aggregation is no maximum, no minimum and no sum
    ("rmi", "observation", "daily/data/wind_speed_max", "daily/data/wind_speed"),
    ("rmi", "observation", "daily/data/pressure_min", "daily/data/pressure_air_site"),
    ("imgw", "hydrology", "daily/hydrology/discharge_sum", "daily/hydrology/discharge"),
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
    # the `_min` of minutes (`10_min`) is no minimum: main's hint stays
    ("smhi", "observation", "hourly/data/wind_speed_mean_last_10_min", "'hourly/data/wind_speed_mean_last_10min'"),
    (
        "smhi",
        "observation",
        "hourly/data/wind_direction_mean_last_10_min",
        "'hourly/data/wind_direction_mean_last_10min'",
    ),
    ("dwd", "observation", "10_minutes/precipitation/precipitation_duration_10_min", "'precipitation_duration'"),
    ("ipma", "observation", "hourly/data/wind_speed_10_min", "'hourly/data/wind_speed'"),
    # a stated mean is carried by a parameter that declares no aggregation: main's hint stays
    ("rmi", "observation", "daily/data/wind_speed_mean", "'daily/data/wind_speed'"),
    ("rmi", "observation", "daily/data/pressure_mean", "'daily/data/pressure_air_site'"),
    ("imgw", "hydrology", "daily/hydrology/discharge_mean", "'daily/hydrology/discharge'"),
    ("imgw", "hydrology", "daily/hydrology/stage_mean", "'daily/hydrology/stage'"),
    ("ipma", "observation", "hourly/data/wind_speed_mean", "'hourly/data/wind_speed'"),
    ("geosphere", "observation", "hourly/data/temperature_air_mean", "'hourly/data/temperature_air_2m'"),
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


def _declared(name: str, code: str, aggregation: str | None) -> Any:  # noqa: ANN401
    """Build a parameter as far as the rule reads one: its names and its aggregation."""
    return SimpleNamespace(name=name, name_original=code, effective_aggregation=aggregation)


@pytest.mark.parametrize(
    ("name", "code", "aggregation", "statistic", "carries"),
    [
        # no aggregation and no statistic word: a stated mean only
        ("wind_speed", "ff", None, "mean", True),
        ("wind_speed", "ff", None, "max", False),
        # no aggregation, a statistic word of the code that is not the mean: the word decides, not the absence
        ("wind_speed", "max(ff P1D)", None, "mean", False),
        ("wind_speed", "max(ff P1D)", None, "max", True),
        # an aggregation that is declared decides
        ("wind_speed", "ff", "instant", "mean", False),
        ("wind_speed", "ff", "sum", "sum", True),
    ],
)
def test_a_parameter_of_no_aggregation_carries_a_stated_mean_only_where_it_has_no_statistic_word(
    name: str,
    code: str,
    aggregation: str | None,
    statistic: str,
    carries: bool,  # noqa: FBT001
) -> None:
    """The absence of a declaration counts for the mean, and only where nothing else in the names says otherwise."""
    assert _carries_the_statistic(_declared(name, code, aggregation), statistic) is carries


@pytest.mark.parametrize(
    ("name", "stripped"),
    [
        ("temperature_air_min_2m", "temperature_air_2m"),
        ("temperature_air_max_2m_mean", "temperature_air_2m"),
        # the minutes of a window are no statistic word of the name
        ("wind_speed_10_min", "wind_speed_10_min"),
        ("precipitation_amount_last_5_min", "precipitation_amount_last_5_min"),
    ],
)
def test_a_name_loses_its_statistic_words_and_not_its_minutes(name: str, stripped: str) -> None:
    """The twin of a parameter is found by the name without `min`, `max`, `mean` and `sum`, not without `10_min`."""
    assert _without_statistics(_declared(name, name, None)) == stripped
