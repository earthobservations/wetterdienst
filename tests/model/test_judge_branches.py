# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Each branch of `judge` on a plan made for it, so that one that is changed is told (GH-4942).

The checks themselves are held by `test_plausibility_core.py`, `test_relations.py` and their like on the plans of real
datasets; a real plan has no case for some of the conditions that say whether a check runs at all.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.model.judge import SOURCE, Beside, Bound, Conversion, Plan, Rule, StuckPeriod, judge
from wetterdienst.model.plausibility import Plausibility
from wetterdienst.model.relations import Relation
from wetterdienst.model.source_flags import SourceCode, SourceFlags

UTC = ZoneInfo("UTC")
_HOUR = dt.timedelta(hours=1)
_START = dt.datetime(2024, 1, 1, tzinfo=UTC)

_ERRONEOUS = SourceFlags(datasets=("a/b",), codes=(SourceCode("X", "failed"),), url="u", quote="q")


def _plan(*names: str, **kwargs: Any) -> Plan:  # noqa: ANN401
    """Give a plan of parameters that are named alike by the source and by us, all in degrees."""
    parameters = {name: Conversion(name, "degree_celsius", "temperature", "degree_celsius", None) for name in names}
    return Plan("a/b", parameters, kwargs.pop("ranges", {}), by_name={name: name for name in names}, **kwargs)


def _frame(
    rows: list[tuple[str, int, float | None]],
    flags: list[str | None] | None = None,
) -> pl.DataFrame:
    """Give rows of (parameter, hour, value) with the flags, if any."""
    values = [value for _, _, value in rows]
    return pl.DataFrame(
        {
            "parameter": [name for name, _, _ in rows],
            "timestamp": [_START + _HOUR * hour for _, hour, _ in rows],
            "value": values,
            "quality_flags": flags or [None] * len(rows),
            SOURCE: values,
        },
        schema_overrides={"value": pl.Float64, "quality_flags": pl.String, SOURCE: pl.Float64},
    )


def _flags(df: pl.DataFrame, plan: Plan, *rules: Rule, **limits: tuple[float, float]) -> list[str | None]:
    """Judge with the default modes and give the flags; the keywords are the caller's limits by parameter."""
    return judge(df, plan, Plausibility(), rules=rules, limits=limits).get_column("quality_flags").to_list()


def test_a_plan_without_a_check_hands_the_frame_back() -> None:
    """A dataset no check applies to is not looked at."""
    df = _frame([("a", 0, -1000.0)])
    assert judge(df, _plan("a"), Plausibility()) is df


def test_the_range_of_an_amount_written_below_zero_starts_at_zero() -> None:
    """Whatever the table says of a reading, a model's amount further below 0 than round-off is out of range."""
    plan = _plan("a", ranges={"a": (-10.0, 100.0)}, floors={"a": 0.2})
    df = _frame([("a", 0, -0.5), ("a", 1, -0.1)])
    assert _flags(df, plan) == ["rejected:range,raw:-0.5", "rejected:floor,raw:-0.1"]


def test_an_amount_further_below_zero_than_its_tolerance_is_no_round_off() -> None:
    """It is rejected by its range, not set to 0 by `floor`."""
    plan = _plan("a", floors={"a": 0.2})
    out = judge(_frame([("a", 0, -0.5)]), plan, Plausibility())
    assert out.get_column("value").to_list() == [None]
    assert out.get_column("quality_flags").to_list() == ["rejected:range,raw:-0.5"]


def test_a_bound_of_a_station_narrows_the_range_and_never_widens_it() -> None:
    """A rule names one end or both; the other end stays the table's."""
    plan = _plan("a", ranges={"a": (-90.0, 60.0)})
    df = _frame([("a", 0, -5.0), ("a", 1, 70.0), ("a", 2, 5.0)])
    assert _flags(df, plan, Bound(low=0.0, names=("a",))) == [
        "rejected:range,raw:-5",
        "rejected:range,raw:70",
        None,
    ]
    assert _flags(df, plan, Bound(low=-200.0, high=200.0, names=("a",))) == [None, "rejected:range,raw:70", None]


def test_a_limit_of_one_parameter_says_nothing_of_another() -> None:
    """A parameter without a limit is not held to any, a value below 0 included."""
    plan = _plan("a", "b")
    df = _frame([("a", 0, 5.0), ("b", 0, -5.0)])
    assert _flags(df, plan, a=(0.0, 1.0)) == ["rejected:limits,raw:5", None]


def test_a_period_of_a_parameter_that_is_not_in_the_dataset_is_no_check() -> None:
    """A rule of a station may name a parameter the dataset does not declare."""
    rule = StuckPeriod("other", dt.date(2024, 1, 1), dt.date(2024, 1, 1))
    assert _flags(_frame([("a", 0, 1.0)]), _plan("a", ranges={"a": (0.0, 9.0)}), rule) == [None]


def test_a_period_ends_with_its_last_day() -> None:
    """The first reading of the day after is not of it."""
    rule = StuckPeriod("a", dt.date(2024, 1, 1), dt.date(2024, 1, 1))
    df = _frame([("a", 23, 1.0), ("a", 24, 1.0)])
    assert _flags(df, _plan("a"), rule) == ["suspect:stuck", None]


def test_a_reading_without_a_value_gets_no_verdict() -> None:
    """A period is told by its time, and a null is no reading."""
    rule = StuckPeriod("a", dt.date(2024, 1, 1), dt.date(2024, 1, 1))
    df = _frame([("a", 0, None), ("a", 1, 1.0)])
    assert _flags(df, _plan("a"), rule) == [None, "suspect:stuck"]


def test_a_run_of_one_value_is_judged_where_either_kind_of_run_is_asked_for() -> None:
    """The quantities that hold still and the ones that rest at zero are two lists, and either is enough."""
    df = _frame([("a", hour, 1.5) for hour in range(30)])
    for plan in (_plan("a", runs=(("a",), None)), _plan("a", runs_from_zero=("a",))):
        assert _flags(df, plan) == ["suspect:stuck"] * 30


def test_a_neighbour_that_is_not_in_the_dataset_is_no_check() -> None:
    """A rule naming a target or a partner the dataset does not declare stands aside."""
    plan = _plan("a", ranges={"a": (0.0, 9.0)})
    for rule in (
        Beside("other", "a", lambda target, _: target > 0),
        Beside("a", "other", lambda target, _: target > 0),
    ):
        assert _flags(_frame([("a", 0, 1.0)]), plan, rule) == [None]


def test_a_partner_out_of_range_is_no_partner_where_the_rule_wants_a_plausible_one() -> None:
    """The range check, made before, says which readings of the partner count."""
    plan = _plan("a", "b", ranges={"b": (0.0, 9.0)})
    rule = Beside("a", "b", lambda target, partner: target < partner, partner_plausible=True)
    df = _frame([("a", 0, 1.0), ("b", 0, 50.0), ("a", 1, 1.0), ("b", 1, 5.0)])
    assert _flags(df, plan, rule) == [None, "rejected:range,raw:50", "rejected:consistency,raw:1", None]


def test_a_reading_the_source_flags_is_no_partner_of_a_relation() -> None:
    """A verdict on the series made before the relations counts for them as a row-wise check does."""
    plan = _plan("high", "low", relations=(Relation("high", "low", 0.0, "extremes"),), source=(_ERRONEOUS,))
    df = _frame([("high", 0, 1.0), ("low", 0, 5.0)], ["X", None])
    assert _flags(df, plan) == ["X,suspect:source", None]
