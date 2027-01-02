# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`expected` of values stamped off the step: by where in their steps the values sit (GH-5446)."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from tests.model.statistics_stub import at, serve_custom
from wetterdienst.model.series_report import searched_of, window_steps
from wetterdienst.options import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

HOURLY = ("hourly", "air_temperature", "temperature_air_2m")
DAILY = ("daily", "climate_summary", "temperature_air_mean_2m")
ID = "01048"


def _hour(hour: int, minute: int) -> dt.datetime:
    return at(2024, 1, 1, hour).replace(minute=minute)


def _june(day: int) -> dt.datetime:
    return at(2024, 6, day, 6)


#: values of the series, the window, how many it can hold (None: not known)
CASES = {
    "the step the window ends in": (
        HOURLY,
        [_hour(h, 53) for h in range(5)],
        (_hour(0, 5), _hour(3, 6)),
        3,
    ),
    "the step the window begins in, missing": (
        HOURLY,
        [_hour(h, 53) for h in range(1, 6)],
        (_hour(0, 30), _hour(5, 53)),
        6,
    ),
    "a day of 06 UTC after the end": (
        DAILY,
        [_june(d) for d in range(1, 8)],
        (at(2024, 6, 1), _june(5) - dt.timedelta(hours=1)),
        4,
    ),
    "a day of 06 UTC missing at the start": (
        DAILY,
        [_june(d) for d in range(2, 8)],
        (_june(1) - dt.timedelta(hours=1), at(2024, 6, 5, 23)),
        5,
    ),
    "a missing day at a clock change, Berlin midnight": (
        DAILY,
        [at(2024, 3, 28, 23), at(2024, 3, 29, 23), at(2024, 3, 31, 22), at(2024, 4, 1, 22), at(2024, 4, 2, 22)],
        (at(2024, 3, 29, 20), at(2024, 4, 2, 22)),
        5,
    ),
    "a missing hour among minutes that vary": (
        HOURLY,
        [_hour(0, 56), _hour(1, 53), _hour(3, 53)],
        (_hour(0, 50), _hour(3, 55)),
        4,
    ),
    "a missing hour the window may or may not hold": (
        HOURLY,
        [_hour(1, 53), _hour(2, 56), _hour(3, 53)],
        (_hour(0, 54), _hour(3, 55)),
        None,
    ),
}


@pytest.fixture(params=list(CASES), ids=list(CASES))
def case(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> tuple:
    """Serve the values of a case, and give what is asked of them."""
    (resolution, dataset, parameter), stamps, window, expected = CASES[request.param]
    serve_custom(
        monkeypatch, {ID: dict.fromkeys(stamps, 1.0)}, resolution=resolution, dataset=dataset, parameter=parameter
    )
    return (resolution, dataset, parameter), window, expected


def _request(parameters: tuple, window: tuple, **options: float) -> DwdObservationRequest:
    return DwdObservationRequest(
        parameters=parameters, start=window[0], end=window[1], options=Options(**options)
    ).filter_by_station_id(ID)


def test_statistics_and_the_report_expect_what_the_window_can_hold(case: tuple) -> None:
    """A group and its series count the same; where no number is the right one, `expected` is null."""
    parameters, window, expected = case
    [group] = _request(parameters, window).values().statistics("mean").df.to_dicts()
    assert group["expected"] == expected
    assert group["mean"] == (1.0 if group["searched"] == expected else None) or expected is None
    frame = _request(parameters, window).values().all().df
    [report] = searched_of(frame, window).to_dicts()
    assert report["expected"] == expected


def test_min_coverage_of_1_keeps_a_station_only_where_nothing_can_be_missing(case: tuple) -> None:
    """A step that may or may not lie in the window counts as expected: the share is not told as complete."""
    parameters, window, expected = case
    held = _request(parameters, window, min_coverage=1.0).values().all().df
    values = _request(parameters, window).values().all().df.height
    assert (not held.is_empty()) == (values == expected)


@pytest.mark.parametrize(("by", "counted"), [("month", [None, 3]), ("day", [3, None])])
def test_only_the_groups_with_an_unsure_step_are_unknown(
    monkeypatch: pytest.MonkeyPatch, by: str, counted: list[int | None]
) -> None:
    """The other groups keep their number."""
    stamps = [at(2024, 1, 31, 23).replace(minute=53), at(2024, 2, 1, 0).replace(minute=56)]
    stamps += [at(2024, 2, 1, h).replace(minute=53) for h in (1, 2)]
    serve_custom(
        monkeypatch, {ID: dict.fromkeys(stamps, 1.0)}, resolution="hourly", dataset=HOURLY[1], parameter=HOURLY[2]
    )
    window = (at(2024, 1, 31, 22).replace(minute=54), at(2024, 2, 1, 2).replace(minute=55))
    rows = _request(HOURLY, window).values().statistics("count", by=by).df.to_dicts()
    assert [row["expected"] for row in rows] == counted


def test_values_on_the_step_are_counted_as_before() -> None:
    """The first step at or after the start, the last at or before the end."""
    stamps = pl.Series([at(2024, 6, 3)], dtype=pl.Datetime("us", "UTC"))
    steps = window_steps("daily", (at(2024, 6, 1, 6), at(2024, 6, 5, 23)), stamps)
    assert (steps.low, steps.high, steps.sure) == (at(2024, 6, 2), at(2024, 6, 5), True)


@pytest.mark.parametrize("stamps_at", [[(0, 6)], [(0, 0), (1, 53)]], ids=["06 UTC", "places from 0"])
def test_a_window_that_ends_after_the_last_step_counts_that_step(
    monkeypatch: pytest.MonkeyPatch, stamps_at: list[tuple[int, int]]
) -> None:
    """The report's `expected` of a running or ended station is that of the group, not one fewer or unknown."""
    if len(stamps_at) == 1:
        parameters, stamps = DAILY, [at(2024, 6, day, 6) for day in range(1, 11)]
    else:
        parameters, stamps = HOURLY, [_hour(h, 53 * (h % 2)) for h in range(20)]
    serve_custom(
        monkeypatch,
        {ID: dict.fromkeys(stamps, 1.0)},
        resolution=parameters[0],
        dataset=parameters[1],
        parameter=parameters[2],
    )
    window = (stamps[0], at(2030, 1, 1))
    result = _request(parameters, window).values().statistics("mean")
    [group], [series] = result.df.to_dicts(), result.series_dicts()
    assert group["expected"] is not None
    assert (series["expected"], group["mean"]) == (group["expected"], None)


def test_a_group_that_surely_lacks_values_is_incomplete_without_a_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """One step the window may or may not hold does not make a group with a long gap complete."""
    stamps = [_hour(1, 53), _hour(2, 56), _hour(9, 53)]
    serve_custom(
        monkeypatch, {ID: dict.fromkeys(stamps, 1.0)}, resolution=HOURLY[0], dataset=HOURLY[1], parameter=HOURLY[2]
    )
    result = _request(HOURLY, (_hour(0, 54), _hour(9, 55))).values().statistics("mean", max_missing=3)
    [group] = result.df.to_dicts()
    assert (group["expected"], group["complete"], group["mean"]) == (None, False, None)


def test_readings_finer_than_the_steps_stay_unknown_beside_an_unsure_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unsure step on one day says nothing of the next, which has more readings than the series has steps."""
    stamps = [at(2024, 6, 1, h).replace(minute=m) for h in range(3, 20) for m in (0, 20, 40)] + [at(2024, 6, 2, 5)]
    serve_custom(
        monkeypatch, {ID: dict.fromkeys(stamps, 1.0)}, resolution=HOURLY[0], dataset=HOURLY[1], parameter=HOURLY[2]
    )
    window = (at(2024, 6, 1, 1).replace(minute=10), at(2024, 6, 2, 8).replace(minute=45))
    rows = _request(HOURLY, window).values().statistics("mean", by="day").df.to_dicts()
    assert [row["expected"] for row in rows] == [None, None]


def test_the_report_and_the_group_agree_where_the_window_begins_in_the_last_step_that_is_over() -> None:
    """The step the window begins in holds the value of :53, so the window has a past to be missing."""
    frame = pl.DataFrame(
        {
            "station_id": [ID],
            "resolution": ["hourly"],
            "dataset": [HOURLY[1]],
            "parameter": [HOURLY[2]],
            "timestamp": [at(2024, 1, 5, 12).replace(minute=53)],
            "value": [1.0],
        }
    )
    window = (at(2024, 1, 5, 11).replace(minute=10), at(2024, 1, 5, 23))
    [report] = searched_of(frame, window, now=at(2024, 1, 5, 12).replace(minute=58)).to_dicts()
    assert (report["expected"], report["gaps"]) == (2, 0)


def test_gaps_allowed_counts_the_rows_of_the_answer_where_a_step_is_unsure(monkeypatch: pytest.MonkeyPatch) -> None:
    """`first` leaves out groups with gaps: they are not said to be in the answer."""
    start = dt.datetime(2024, 1, 1, tzinfo=dt.UTC)
    stamps = [
        start + dt.timedelta(hours=h, minutes=53 if h % 2 else 56)
        for h in range(1, 96)
        if h not in (5, 6, 7, 30, 31, 80)
    ]
    serve_custom(
        monkeypatch, {ID: dict.fromkeys(stamps, 1.0)}, resolution=HOURLY[0], dataset=HOURLY[1], parameter=HOURLY[2]
    )
    window = (start.replace(minute=54), at(2024, 1, 4, 23).replace(minute=59))
    result = _request(HOURLY, window).values().statistics("mean", by="day", max_missing=5, sort="-mean", first=1)
    assert result.df.height == 1
    [warning] = [w for w in result.warnings if w["code"] == "gaps-allowed"]
    assert warning["message"].startswith("1 group lacks")
    assert "_lacked" not in result.df.columns
