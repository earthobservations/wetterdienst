# Copyright (c) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests of the natural neighbour weights (GH-5191)."""

import json
import math
import os
import random
from pathlib import Path

import pytest

from wetterdienst.core.natural_neighbour import natural_neighbour_weights

SQUARE = [(0.0, 0.0), (10_000.0, 0.0), (10_000.0, 10_000.0), (0.0, 10_000.0)]


def _random_stations(seed: int, count: int) -> list[tuple[float, float]]:
    rng = random.Random(seed)  # noqa: S311
    return [(rng.uniform(-40_000, 40_000), rng.uniform(-40_000, 40_000)) for _ in range(count)]


def _blend(weights: dict[int, float] | None, values: list[float]) -> float:
    assert weights is not None
    return sum(weight * values[i] for i, weight in weights.items())


def _raster_weights(stations: list[tuple[float, float]], point: tuple[float, float], side: int = 700) -> dict:
    """Weigh by counting the cells of a raster that the point takes from each station, an independent way."""
    np = pytest.importorskip("numpy")
    xy = np.array(stations) - point
    # half the distance to the farthest corner of the point's cell, taken from a coarse raster and widened until the
    # cell lies well inside
    half = float(np.abs(xy).max())
    while True:
        axis = np.linspace(-half, half, side)
        x, y = np.meshgrid(axis, axis)
        nearest = np.full(x.shape, np.inf)
        owner = np.zeros(x.shape, dtype=int)
        for i, (sx, sy) in enumerate(xy):
            distance = (x - sx) ** 2 + (y - sy) ** 2
            closer = distance < nearest
            owner[closer] = i
            nearest[closer] = distance[closer]
        taken = x**2 + y**2 < nearest
        if taken[0].any() or taken[-1].any() or taken[:, 0].any() or taken[:, -1].any():
            half *= 2
            continue
        columns = np.flatnonzero(taken.any(axis=0))
        rows = np.flatnonzero(taken.any(axis=1))
        extent = max(abs(axis[columns[[0, -1]]]).max(), abs(axis[rows[[0, -1]]]).max())
        if extent < half / 3:
            half = float(extent) * 1.5
            continue
        counts = np.bincount(owner[taken], minlength=len(stations))
        return {i: count / counts.sum() for i, count in enumerate(counts) if count}


@pytest.mark.parametrize("seed", range(40))
def test_weights_are_those_of_a_raster_of_the_cells(seed: int) -> None:
    """The areas agree with counted cells, and the weights are at least 0, sum to 1 and reproduce a plane."""
    stations = _random_stations(seed, 3 + seed % 20)
    point = _random_stations(seed + 1000, 1)[0]
    point = (point[0] / 3, point[1] / 3)
    weights = natural_neighbour_weights(stations, point)
    if weights is None:
        return
    assert all(weight > 0 for weight in weights.values())
    assert math.fsum(weights.values()) == pytest.approx(1)
    plane = [3 + 2e-4 * x - 5e-4 * y for x, y in stations]
    assert _blend(weights, plane) == pytest.approx(3 + 2e-4 * point[0] - 5e-4 * point[1], abs=1e-6)
    raster = _raster_weights(stations, point)
    for i in set(weights) | set(raster):
        assert weights.get(i, 0) == pytest.approx(raster.get(i, 0), abs=0.01)


def test_three_stations_give_the_barycentric_weights() -> None:
    """With three stations the weights are those of linear interpolation in their triangle."""
    stations = [(0.0, 0.0), (9000.0, 0.0), (0.0, 6000.0)]
    assert natural_neighbour_weights(stations, (3000.0, 2000.0)) == pytest.approx({0: 1 / 3, 1: 1 / 3, 2: 1 / 3})
    assert natural_neighbour_weights(stations, (900.0, 1200.0)) == pytest.approx({0: 0.7, 1: 0.1, 2: 0.2})


@pytest.mark.parametrize(
    "point",
    [
        (-1.0, 5000.0),
        (5000.0, 10_001.0),
        (20_000.0, 20_000.0),
    ],
)
def test_no_weights_outside_the_hull(point: tuple[float, float]) -> None:
    """A point the stations do not surround has no weights."""
    assert natural_neighbour_weights(SQUARE, point) is None


@pytest.mark.parametrize("count", [0, 1])
def test_no_weights_with_too_few_stations(count: int) -> None:
    """No station, or one somewhere else, surrounds nothing."""
    assert natural_neighbour_weights(SQUARE[:count], (5.0, 5.0)) is None


@pytest.mark.parametrize("station", range(4))
def test_a_point_on_a_station_is_that_station(station: int) -> None:
    """The weight of a station the point stands on is 1, on the hull's corner too."""
    assert natural_neighbour_weights(SQUARE, SQUARE[station]) == {station: 1.0}


def test_weight_of_a_station_goes_to_one_as_the_point_nears_it() -> None:
    """No jump at a station."""
    stations = [*SQUARE, (4000.0, 6000.0)]
    for distance, least in ((1000.0, 0.7), (100.0, 0.97), (10.0, 0.997), (1.0, 0.9997)):
        weights = natural_neighbour_weights(stations, (4000.0 + distance, 6000.0))
        assert weights is not None
        assert weights[4] > least


def test_a_point_on_the_edge_of_the_hull_is_linear_along_it() -> None:
    """On the hull the two ends of the edge alone count, and just inside the weights are nearly theirs."""
    stations = [*SQUARE, (5000.0, 5000.0)]
    assert natural_neighbour_weights(stations, (2500.0, 0.0)) == pytest.approx({0: 0.75, 1: 0.25})
    inside = natural_neighbour_weights(stations, (2500.0, 0.1))
    assert inside is not None
    assert inside[0] == pytest.approx(0.75, abs=1e-3)
    assert inside[1] == pytest.approx(0.25, abs=1e-3)


def test_stations_on_a_circle() -> None:
    """Cocircular stations, which no triangulation splits in one way only, are weighed by symmetry."""
    centre = natural_neighbour_weights(SQUARE, (5000.0, 5000.0))
    assert centre == pytest.approx({0: 0.25, 1: 0.25, 2: 0.25, 3: 0.25})
    ring = [(1000 * math.cos(k * math.pi / 8), 1000 * math.sin(k * math.pi / 8)) for k in range(16)]
    assert natural_neighbour_weights(ring, (0.0, 0.0)) == pytest.approx(dict.fromkeys(range(16), 1 / 16))


def test_stations_on_a_line() -> None:
    """A point on the line is weighed between its two nearest, one beside or beyond the line not at all."""
    line = [(0.0, 0.0), (1000.0, 0.0), (3000.0, 0.0), (4000.0, 0.0)]
    assert natural_neighbour_weights(line, (1500.0, 0.0)) == pytest.approx({1: 0.75, 2: 0.25})
    assert natural_neighbour_weights(line, (1500.0, 10.0)) is None
    assert natural_neighbour_weights(line, (5000.0, 0.0)) is None


def test_stations_in_one_place_share_their_weight() -> None:
    """Two stations in one place weigh what one would, half each."""
    stations = [(0.0, 0.0), (9000.0, 0.0), (0.0, 6000.0), (9000.0, 0.0)]
    assert natural_neighbour_weights(stations, (3000.0, 2000.0)) == pytest.approx(
        {0: 1 / 3, 1: 1 / 6, 2: 1 / 3, 3: 1 / 6}
    )


@pytest.mark.parametrize("seed", range(10))
def test_continuous_along_a_line(seed: int) -> None:
    """Across the edges and circles of the triangulation the blend does not jump."""
    stations = _random_stations(seed, 15)
    values = [random.Random(seed + i).uniform(0, 10) for i in range(15)]  # noqa: S311
    before = None
    for step in range(4000):
        weights = natural_neighbour_weights(stations, (-10_000.0 + 5 * step, 1234.0))
        if weights is None:
            before = None
            continue
        value = _blend(weights, values)
        if before is not None:
            # 5 m of 80 km: a jump between two groups of stations would be a part of the 10 the values span
            assert abs(value - before) < 0.05
        before = value


@pytest.mark.parametrize("seed", range(10))
def test_continuous_as_a_station_becomes_a_neighbour(seed: int) -> None:
    """A station moving in from afar gains its weight from 0."""
    stations = _random_stations(seed, 8)
    before = None
    for step in range(2000):
        moving = (60_000.0 - 30 * step, 2000.0)
        weights = natural_neighbour_weights([*stations, moving], (0.0, 0.0))
        if weights is None:
            continue
        weight = weights.get(8, 0.0)
        if before is not None and math.hypot(*moving) > 3000:
            assert abs(weight - before) < 0.05
        before = weight


@pytest.mark.parametrize("seed", range(20))
def test_order_of_the_stations_does_not_matter(seed: int) -> None:
    """The same stations in another order give each station the same weight."""
    stations = _random_stations(seed, 12)
    order = random.Random(seed).sample(range(12), 12)  # noqa: S311
    weights = natural_neighbour_weights(stations, (0.0, 0.0))
    shuffled = natural_neighbour_weights([stations[i] for i in order], (0.0, 0.0))
    if weights is None:
        assert shuffled is None
        return
    assert shuffled is not None
    assert {order[i]: weight for i, weight in shuffled.items()} == pytest.approx(weights, abs=1e-12)


@pytest.mark.parametrize("seed", range(20))
def test_a_station_without_weight_can_be_left_out(seed: int) -> None:
    """Only natural neighbours count, which is what lets a walk stop before it has read every station."""
    stations = _random_stations(seed, 30)
    weights = natural_neighbour_weights(stations, (0.0, 0.0))
    if weights is None:
        return
    neighbours = sorted(weights)
    of_neighbours = natural_neighbour_weights([stations[i] for i in neighbours], (0.0, 0.0))
    assert of_neighbours is not None
    assert {neighbours[i]: weight for i, weight in of_neighbours.items()} == pytest.approx(weights, abs=1e-12)


#: the cases the TypeScript port of the app is held to (`app/tests/unit/natural-neighbour.test.ts`)
_PORT_FIXTURE = Path(__file__).parents[2] / "app" / "tests" / "fixtures" / "natural-neighbour.json"


def _port_cases() -> list[tuple[str, tuple[float, float], list[tuple[float, float]]]]:
    """Give stations of each kind the weights know, from a fixed seed."""
    rng = random.Random(5191)  # noqa: S311
    cases = []
    for number in range(60):
        stations = [(rng.uniform(-4e4, 4e4), rng.uniform(-4e4, 4e4)) for _ in range(rng.randint(2, 12))]
        point = (rng.uniform(-2e4, 2e4), rng.uniform(-2e4, 2e4))
        cases.append((f"scattered {number}", point, stations))
    grid = [(x * 1000.0, y * 1000.0) for x in range(-2, 3) for y in range(-2, 3)]
    for number in range(30):
        stations = rng.sample(grid, rng.randint(3, 14))
        point = (rng.randrange(-3, 4) * 500.0, rng.randrange(-3, 4) * 500.0)
        cases.append((f"grid {number}", point, stations))
    for number in range(20):
        stations = [(rng.uniform(-4e4, 4e4), rng.uniform(-4e4, 4e4)) for _ in range(5)]
        stations += [(x + rng.uniform(-0.2, 0.2), y) for x, y in stations[:2]]
        cases.append((f"two stations in one place {number}", (0.0, 0.0), stations))
    cases += [
        ("on a station", (10.0, 10.0), [(10.0, 10.2), (500.0, 0.0), (0.0, 500.0)]),
        ("on the edge", (0.0, 0.0), [(-1000.0, 0.0), (3000.0, 0.0), (-2000.0, 0.0), (0.0, 1000.0)]),
        ("between two", (0.0, 0.0), [(-1000.0, 0.0), (3000.0, 0.0)]),
        ("one station", (0.0, 0.0), [(1000.0, 0.0)]),
        ("on a line", (0.0, 500.0), [(-1000.0, 0.0), (0.0, 0.0), (1000.0, 0.0)]),
    ]
    return cases


def test_the_cases_of_the_typescript_port_are_what_the_function_gives() -> None:
    """The app's port is held to these weights; `UPDATE_PORT_FIXTURE=1` writes them again (GH-5191)."""
    cases = []
    for name, point, stations in _port_cases():
        weights = natural_neighbour_weights(stations, point)
        cases.append(
            {
                "name": name,
                "point": list(point),
                "stations": [list(station) for station in stations],
                "weights": None if weights is None else [weights.get(i, 0.0) for i in range(len(stations))],
            }
        )
    if os.environ.get("UPDATE_PORT_FIXTURE"):
        _PORT_FIXTURE.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")

    recorded = json.loads(_PORT_FIXTURE.read_text(encoding="utf-8"))

    assert [case["name"] for case in recorded] == [case["name"] for case in cases]
    for case, held in zip(cases, recorded, strict=True):
        assert held["stations"] == case["stations"], case["name"]
        assert held["point"] == case["point"], case["name"]
        assert held["weights"] == (None if case["weights"] is None else pytest.approx(case["weights"], abs=1e-9)), case[
            "name"
        ]
