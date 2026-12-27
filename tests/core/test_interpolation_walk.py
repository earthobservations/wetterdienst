# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which stations an interpolation reads and weighs (GH-5191)."""

from __future__ import annotations

import datetime as dt
import math
import random
from typing import TYPE_CHECKING, Any

import pytest

from tests.core.test_estimate_reach_warnings import UTC, _serve
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst import Settings
from wetterdienst.core import interpolate as interpolate_module
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.util.response_warnings import POINT_NOT_SURROUNDED, begin_response, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Callable

    import polars as pl

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

POINT = (52.0, 8.0)
NAME = "temperature_air_mean_2m"
DAYS = [dt.datetime(2024, 7, day, tzinfo=UTC) for day in range(1, 11)]


def _at(angle: float, distance: float) -> tuple[float, float, str]:
    """Place a station `distance` degrees of latitude from the point, `angle` degrees from north."""
    north, east = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    latitude = POINT[0] + distance * north
    return latitude, POINT[1] + distance * east / math.cos(math.radians(POINT[0])), f"{angle:.0f}/{distance}"


def _rings(*rings: tuple[int, float]) -> dict[str, tuple[float, float, str]]:
    """List rings of `count` stations `distance` degrees from the point, nearest ring first."""
    stations = [
        _at(360 * n / count + 7 * ring, distance) for ring, (count, distance) in enumerate(rings) for n in range(count)
    ]
    return {f"{n:05d}": station for n, station in enumerate(stations)}


def _series(days: list[dt.datetime], base: float) -> dict[dt.datetime, float]:
    return {day: base + 0.3 * (n % 7) for n, day in enumerate(days)}


def _read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    read: list[str] = []
    served = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> Any:  # noqa: ANN401
        read.append(station_id)
        return served(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    return read


def _interpolate(days: list[dt.datetime] = DAYS) -> pl.DataFrame:
    request = DwdObservationRequest(
        parameters=[f"daily/climate_summary/{NAME}"],
        start=days[0],
        end=days[-1],
        settings=Settings(cache_disable=True),
    )
    return request.interpolate(POINT).df


def _everything(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have the walk ask for every candidate at once, as reading all stations in the radius would."""
    walk: Callable[..., set[str]] = interpolate_module._stations_wanted  # noqa: SLF001

    def every(plans: Any, readings: Any, read: set[str], weigh: Any, surrounds: Any) -> set[str]:  # noqa: ANN401
        walk(plans, readings, read, weigh, surrounds)
        return {station_id for plan in plans for station_id in plan.station_ids if station_id not in read}

    monkeypatch.setattr(interpolate_module, "_stations_wanted", every)


@pytest.mark.parametrize("seed", range(60))
def test_the_answer_is_that_of_all_stations_in_the_radius(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    """Stations with gaps, late starts and early ends: reading only the neighbours changes no value."""
    rng = random.Random(seed)  # noqa: S311
    stations = {f"{n:05d}": _at(rng.uniform(0, 360), rng.uniform(0.03, 0.35)) for n in range(rng.randint(3, 18))}
    stations = dict(sorted(stations.items(), key=lambda item: math.dist(item[1][:2], POINT)))
    share = rng.choice([0.4, 0.8, 1.0])
    readings = {
        station_id: {NAME: {day: round(rng.uniform(1, 30), 1) for day in DAYS if rng.random() < share}}
        for station_id in stations
    }
    started = {
        station_id: rng.choice([DAYS[0], DAYS[3], dt.datetime(1900, 1, 1, tzinfo=UTC)]) for station_id in stations
    }
    _serve(monkeypatch, stations, readings, started=started)
    read = _read(monkeypatch)

    walked = _interpolate()

    assert len(read) == len(set(read))
    with monkeypatch.context() as patch:
        _everything(patch)
        complete = _interpolate()
    assert walked.to_dicts() == complete.to_dicts()


def test_only_the_neighbours_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """A ring of five near the point hides a ring farther out."""
    stations = _rings((5, 0.1), (5, 0.3))
    _serve(monkeypatch, stations, {s: {NAME: _series(DAYS, 10.0 + int(s))} for s in stations})
    read = _read(monkeypatch)

    df = _interpolate()

    assert sorted(read) == ["00000", "00001", "00002", "00003", "00004"]
    assert [sorted(ids) for ids in df["taken_station_ids"].to_list()] == [sorted(read)] * len(DAYS)


def test_a_gap_of_a_neighbour_brings_in_the_stations_behind_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """One neighbour lacks a day: the stations that take its share are read, and weighed on that day alone."""
    stations = _rings((5, 0.1), (5, 0.3))
    readings = {s: {NAME: _series(DAYS, 10.0 + int(s))} for s in stations}
    del readings["00000"][NAME][DAYS[2]]
    _serve(monkeypatch, stations, readings)
    read = _read(monkeypatch)

    df = _interpolate()

    taken = df["taken_station_ids"].to_list()
    behind = {station_id for station_id in taken[2] if int(station_id) >= 5}
    assert behind
    assert "00000" not in taken[2]
    assert behind <= set(read)
    assert all(set(ids) == {"00000", "00001", "00002", "00003", "00004"} for day, ids in enumerate(taken) if day != 2)


def test_a_station_is_weighed_within_the_dates_of_its_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station whose list begins on the fourth day has no weight before, whatever its file holds."""
    stations = _rings((4, 0.1))
    readings = {s: {NAME: _series(DAYS, 10.0 + int(s))} for s in stations}
    _serve(monkeypatch, stations, readings, started={"00000": DAYS[3]})

    taken = _interpolate()["taken_station_ids"].to_list()

    assert ["00000" in ids for ids in taken] == [False] * 3 + [True] * 7


@pytest.mark.parametrize(("costs", "expected"), [(False, 16), (True, 12)])
def test_a_read_that_costs_quota_weighs_the_twelve_nearest_listed(
    monkeypatch: pytest.MonkeyPatch, *, costs: bool, expected: int
) -> None:
    """Sixteen stations of a ring are all neighbours of its centre; under a quota the twelve nearest are."""
    monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", costs)
    stations = {f"{n:05d}": _at(360 * n / 16, 0.1 + 0.001 * n) for n in range(16)}
    _serve(monkeypatch, stations, {s: {NAME: _series(DAYS, 10.0)} for s in stations})
    read = _read(monkeypatch)

    _interpolate()

    assert sorted(read) == sorted(stations)[:expected]


def test_stations_that_do_not_surround_the_point_are_told_and_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the list alone shows that no value can come, no station is read."""
    stations = {f"{n:05d}": _at(30 * n, 0.1) for n in range(5)}
    _serve(monkeypatch, stations, {s: {NAME: _series(DAYS, 10.0)} for s in stations})
    read = _read(monkeypatch)
    begin_response()

    df = _interpolate()

    assert read == []
    assert df["value"].to_list() == [None] * len(DAYS)
    (warning,) = [w for w in recorded_warnings() if w["code"] == POINT_NOT_SURROUNDED]
    assert "5 stations listed" in warning["message"]
