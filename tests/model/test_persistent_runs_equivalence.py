# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""``_persistent_runs`` does not expand a run of a value its rule exempts; every verdict stays what it was (GH-4676).

A run of 0.0 mm (a dry spell), of a calm wind or of no snow is exempt: it never counts, and it ends the runs on either
side. ``_persistent_runs`` used to explode and tier every run as long as the shortest limit of the rule, exempt or not,
which on a daily precipitation series was 28 % of the readings. It now leaves the runs of a value that no band of the
rule counts at any step out of the candidates. This module keeps the old function as the reference and holds the two to
the same hits on generated series: dry spells beside runs of every kind of value, gaps, nulls, several parameters in
one frame, three resolutions, series reported in whole, half and tenths of the unit, runs across a year's end, and a
year of one value (whose step ``_with_reporting_step`` reads off the rows of the candidates).
"""

from __future__ import annotations

import datetime as dt
import math
import random

import polars as pl
import pytest

from wetterdienst import Wetterdienst
from wetterdienst.model.judge import (
    DECIMALS,
    Plan,
    _limit_of,
    _no_hits,
    _persistent_runs,
    _with_reporting_step,
    plan_for,
)
from wetterdienst.model.persistence import shortest_run

UTC = dt.UTC
NETWORK = "dwd/observation"
DATASETS = [
    ("daily", "precipitation_more"),
    ("daily", "climate_summary"),
    ("daily", "water_equivalent"),
    ("hourly", "wind"),
    ("hourly", "temperature_air"),
    ("hourly", "pressure"),
    ("10_minutes", "wind"),
    ("10_minutes", "urban_pressure"),
]
SEEDS = range(25)
STEPS = {"10_minutes": dt.timedelta(minutes=10), "hourly": dt.timedelta(hours=1), "daily": dt.timedelta(days=1)}
#: values that sit on and around the floors of the rules, and plain ones of every step
#: (4.0 is the non-strict floor of the daily gust, 0.5 and 1.0 those of the wind, 1.0 and 5.0 the strict ones of rain)
POOL = (
    *(0.0, 0.0, 0.0, 0.1, 0.3, 0.5, 0.9, 1.0, 1.1, 1.5, 2.0, 3.0, 3.9, 4.0, 4.0, 4.1, 4.9, 5.0, 5.1, 5.5),
    *(8.0, 12.3, -1.0, 7.0, 996.4),
)
#: the year a DWD series turns from whole degrees to tenths (hourly temperature, 1981): the step changes between years
STEP_CHANGE_YEAR = 1981


def _reference(df: pl.DataFrame, plan: Plan) -> pl.Series:
    """Give the hits ``_persistent_runs`` gave before GH-4676: every run as long as the shortest limit expanded."""
    rules = dict(plan.persistence)
    readings = (
        df.select("parameter", "timestamp", "value")
        .with_row_index("_row")
        .filter(pl.col("parameter").is_in(list(rules)) & pl.col("value").is_not_null() & pl.col("value").is_not_nan())
        .with_columns(_v=pl.col("value").round(DECIMALS), _year=pl.col("timestamp").dt.year())
        .sort("parameter", "timestamp", "_row")
    )
    if readings.is_empty():
        return _no_hits(df)
    readings = readings.with_columns(
        _start=(
            pl.col("parameter").ne(pl.col("parameter").shift())
            | pl.col("_v").ne(pl.col("_v").shift())
            | (pl.col("timestamp").diff() > plan.persistence_gap)
        ).fill_null(value=True)
    )
    first = readings.get_column("_start").arg_true()
    last = first.shift(-1).fill_null(readings.height)
    long_enough = (last - first) >= readings.get_column("parameter").gather(first).replace_strict(
        {name: shortest_run(rule) for name, rule in rules.items()}, return_dtype=pl.Int64
    )
    if not long_enough.any():
        return _no_hits(df)
    first, last = first.filter(long_enough), last.filter(long_enough)
    spans = pl.DataFrame({"_run": pl.int_range(first.len(), eager=True), "_first": first, "_last": last})
    rows = spans.select(
        "_run", _at=pl.int_ranges("_first", "_last"), _length=pl.col("_last") - pl.col("_first")
    ).explode("_at")
    candidates = readings[rows.get_column("_at")].with_columns(
        _run=rows.get_column("_run"), _length=rows.get_column("_length")
    )
    runs = _with_reporting_step(candidates, readings.filter(pl.col("_start"))).with_columns(
        _tier=pl.col("_tier").first().over("_run")
    )
    limit = pl.coalesce(*[pl.when(pl.col("parameter").eq(name)).then(_limit_of(rule)) for name, rule in rules.items()])
    hits = runs.filter(pl.col("_length") >= limit).get_column("_row")
    if hits.is_empty():
        return _no_hits(df)
    return pl.repeat(value=False, n=df.height, dtype=pl.Boolean, eager=True).scatter(hits, True).alias("hit")  # noqa: FBT003


def _plan(resolution: str, dataset: str) -> Plan:
    for res in Wetterdienst.resolve("dwd", "observation").metadata:
        for candidate in res:
            if (res.name, candidate.name) == (resolution, dataset):
                return plan_for(NETWORK, candidate)
    message = f"{NETWORK} has no {resolution}/{dataset}"
    raise AssertionError(message)


def _next_run(rng: random.Random, style: str, last: float | None, shortest: int, target: int) -> tuple[float, int]:
    """Choose the value of the next run of a series and how many readings it holds."""
    long_runs = [shortest - 1, shortest, shortest + 1, 2 * shortest, 3 * shortest, 1, 2, 3, 7]
    if style == "one_value":
        return (0.0 if rng.random() < 0.5 else rng.choice(POOL)), target
    if style == "dry_year":
        # a long dry spell (0.0, exempt) with a stretch of a value that counts running into it from the year before
        return rng.choice((0.0, 0.0, 0.0, rng.choice(POOL))), rng.choice((*long_runs, 400, 520, 640))
    exempt = 0.85 if style == "mostly_exempt" else 0.4
    value = 0.0 if rng.random() < exempt else rng.choice(POOL)
    while value == last:
        value = rng.choice(POOL)
    length = rng.choice(long_runs) if rng.random() < 0.8 else rng.randint(1, 4 * shortest)
    if rng.random() < 0.03:
        length = rng.randint(500, 700)  # MIN_ROWS: a sensor that has stopped, whatever the step
    return value, length


def _series(rng: random.Random, name: str, step: dt.timedelta, shortest: int) -> pl.DataFrame:
    """Generate one parameter's readings: runs of every kind of value, gaps, nulls, a year's end, a step of its own."""
    style = rng.choice(("mixed", "mixed", "mostly_exempt", "one_value", "dry_year"))
    rounding = rng.choice((1, 0.5, 0.1))  # the unit the series is written in: whole, half, tenths
    # a series that changes its step at a year's end: whole before 1981, tenths after
    changing = rng.random() < 0.3
    values: list[float | None] = []
    stamps: list[dt.datetime] = []
    target = rng.randint(300, 1800)
    # the series starts before a year's end and crosses it, whatever the resolution
    year = STEP_CHANGE_YEAR if changing else rng.randint(1971, 2021)
    now = dt.datetime(year, 1, 1, tzinfo=UTC) - step * rng.randint(target * 3 // 10, target * 7 // 10)
    last = None
    while len(values) < target:
        value, length = _next_run(rng, style, last, shortest, target)
        if changing:
            rounding = 1 if now.year < STEP_CHANGE_YEAR else 0.1
        value = round(round(value / rounding) * rounding, 4) if rng.random() < 0.9 else value
        last = value
        for _ in range(length):
            roll = rng.random()
            now += step * (1 + (rng.randint(1, 3) if roll < 0.03 else 0) + (6 if roll > 0.995 else 0))
            if roll < 0.02:
                values.append(None)
            elif roll < 0.025:
                values.append(math.nan)
            else:
                values.append(value)
            stamps.append(now)
            if len(values) >= target and style != "one_value":
                break
    if rng.random() < 0.2 and stamps:  # two readings of one timestamp: `_row` breaks the tie
        stamps[len(stamps) // 2] = stamps[len(stamps) // 2 - 1]
    return pl.DataFrame(
        {"parameter": name, "timestamp": stamps, "value": values, "quality_flags": None},
        schema_overrides={"value": pl.Float64, "quality_flags": pl.String},
    )


def _frame(seed: int, resolution: str, dataset: str) -> tuple[pl.DataFrame, Plan]:
    """Generate the frame of one seed: the persistence parameters of a dataset in one frame, in no promised order."""
    plan = _plan(resolution, dataset)
    rng = random.Random(f"{resolution}/{dataset}/{seed}")  # noqa: S311
    step = STEPS[resolution]
    frames = [
        _series(rng, name, step, shortest_run(rule))
        for name, rule in plan.persistence
        if rng.random() < 0.85 or name == plan.persistence[0][0]
    ]
    df = pl.concat(frames)
    if rng.random() < 0.5:  # the frame is in no order the core promises
        df = df.sample(fraction=1.0, shuffle=True, seed=seed)
    return df, plan


@pytest.mark.parametrize(("resolution", "dataset"), DATASETS)
def test_the_hits_are_those_of_the_reference(resolution: str, dataset: str) -> None:
    """Every generated frame has the hits of the reference, and the series are not vacuous: some runs do count."""
    hits = 0
    for seed in SEEDS:
        df, plan = _frame(seed, resolution, dataset)
        expected = _reference(df, plan)
        got = _persistent_runs(df, plan)
        # not `==` of two lists: a failure would be a diff of thousands of booleans
        assert got.equals(expected), f"{resolution}/{dataset} seed {seed}: {got.sum()} hits, expected {expected.sum()}"
        hits += int(expected.sum())
    # the generator is no vacuous test: the series it makes do have runs that count
    assert hits > 0


def test_a_run_of_an_exempt_value_still_ends_the_runs_beside_it() -> None:
    """3.0 mm on 11 days is a run of 10; with a dry day in the middle it is two runs of 5 and none."""
    plan = _plan("daily", "precipitation_more")
    step = dt.timedelta(days=1)
    start = dt.datetime(2020, 1, 1, tzinfo=UTC)
    name = "rs"
    split = [3.0] * 5 + [0.0] + [3.0] * 5
    whole = [3.0] * 11
    for values, expected in ((split, 0), (whole, 11)):
        df = pl.DataFrame(
            {"parameter": name, "timestamp": [start + step * i for i in range(len(values))], "value": values}
        )
        got = _persistent_runs(df, plan)
        assert int(got.sum()) == expected
        assert got.to_list() == _reference(df, plan).to_list()


def test_a_series_of_an_exempt_value_alone_has_no_hit() -> None:
    """700 dry days in a row are a dry spell and no stuck sensor, however long."""
    plan = _plan("daily", "precipitation_more")
    df = pl.DataFrame(
        {
            "parameter": "rs",
            "timestamp": [dt.datetime(2000, 1, 1, tzinfo=UTC) + dt.timedelta(days=i) for i in range(700)],
            "value": 0.0,
        }
    )
    assert not _persistent_runs(df, plan).any()
    assert not _reference(df, plan).any()
