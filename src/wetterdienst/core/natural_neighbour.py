# Copyright (c) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Natural neighbour (Sibson) weights of one point among stations in a plane (GH-5191).

The Voronoi cell the point would have among the stations is taken out of their cells: a station's weight is the share
of the point's cell that was its own before. Only the natural neighbours of the point have one. The weights are at
least 0 and sum to 1, reproduce a plane exactly, are the barycentric weights where there are three stations, change
continuously with the point and with the stations, and are 1 for a station the point stands on.

The areas are those of polygons cut by straight lines, so no triangulation is built: stations on one circle or on one
line are no special case.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

Point = tuple[float, float]
#: a corner of a convex polygon and the label of the edge that leaves it, -1 for the box the cutting started from
Corner = tuple[float, float, int]

#: stations this close together, or to the point, are in one place (in the unit of the coordinates, metres here)
_SAME_PLACE = 0.5
#: a point whose widest gap between two directions to stations is within this of a straight angle stands on the edge
#: of the stations' hull, where its cell has no end and the weights are those along the edge
_ON_EDGE_RADIANS = 1e-6
#: a weight below this is the rounding of an area that is nothing
_NO_WEIGHT = 1e-9


def natural_neighbour_weights(stations: Sequence[Point], point: Point) -> dict[int, float] | None:
    """Give the Sibson weight of each natural neighbour of the point, by its index in `stations`.

    Stations in one place share one weight equally. The result does not depend on the order of the stations, but for
    the last bits of a float.

    Returns:
        The weights, each above 0 and together 1; None where the stations do not surround the point, which is where it
        lies outside their convex hull.

    """
    places: list[Point] = []
    members: list[list[int]] = []
    # sorted, so that which of two near stations gives the place does not depend on their order
    for x, y, index in sorted((x - point[0], y - point[1], i) for i, (x, y) in enumerate(stations)):
        # only the places just west of the station can be near enough, and they are the last ones
        same = None
        for place in range(len(places) - 1, -1, -1):
            px, py = places[place]
            if x - px > _SAME_PLACE:
                break
            if math.hypot(x - px, y - py) <= _SAME_PLACE:
                same = place
        if same is None:
            places.append((x, y))
            members.append([index])
        else:
            members[same].append(index)
    weights = _weights_of_places(places)
    if weights is None:
        return None
    return {
        index: weight / len(members[place]) for place, weight in sorted(weights.items()) for index in members[place]
    }


def _weights_of_places(places: list[Point]) -> dict[int, float] | None:
    """Give the weights of distinct places, as seen from the point, which is the origin."""
    distances = [math.hypot(x, y) for x, y in places]
    on = [place for place, distance in enumerate(distances) if distance <= _SAME_PLACE]
    if on:
        return {min(on, key=distances.__getitem__): 1.0}
    if len(places) < 2:
        return None
    directions = sorted((math.atan2(y, x), place) for place, (x, y) in enumerate(places))
    following = [*directions[1:], (directions[0][0] + 2 * math.pi, directions[0][1])]
    gap, before, after = max((b - a, i, j) for (a, i), (b, j) in zip(directions, following, strict=True))
    if gap > math.pi + _ON_EDGE_RADIANS:
        return None
    if gap >= math.pi - _ON_EDGE_RADIANS:
        return _weights_on_edge(directions, distances, before, after)
    return _weights_inside(places, distances)


def _weights_on_edge(
    directions: list[tuple[float, int]], distances: list[float], before: int, after: int
) -> dict[int, float]:
    """Weigh linearly the nearest station on each side of a point on the edge of the hull."""
    angle_of = {place: angle for angle, place in directions}

    def nearest_towards(corner: int) -> int:
        return min(
            (
                place
                for angle, place in directions
                if abs(math.remainder(angle - angle_of[corner], 2 * math.pi)) <= _ON_EDGE_RADIANS
            ),
            key=distances.__getitem__,
        )

    a, b = nearest_towards(before), nearest_towards(after)
    total = distances[a] + distances[b]
    return {a: distances[b] / total, b: distances[a] / total}


def _weights_inside(places: list[Point], distances: list[float]) -> dict[int, float]:
    """Weigh the neighbours of a point inside the hull by the areas its cell takes from theirs."""
    order = sorted(range(len(places)), key=lambda p: (distances[p], places[p]))
    # cut out of a small box first, and of a larger one while the cell reaches its sides: the corners of a large box
    # would cost the areas their last digits
    side = 2 * max(distances)
    while True:
        cell: list[Corner] = [(-side, -side, -1), (side, -side, -1), (side, side, -1), (-side, side, -1)]
        for place in order:
            # the bisector of a station twice as far as the farthest corner cannot cut the cell
            if distances[place] / 2 > max(math.hypot(x, y) for x, y, _ in cell):
                break
            x, y = places[place]
            cell = _cut(cell, x, y, (x * x + y * y) / 2, place)
        if all(label >= 0 for _, _, label in cell):
            break
        side *= 100
    neighbours = sorted({label for _, _, label in cell if label >= 0})
    areas = {}
    for i in neighbours:
        part = cell
        xi, yi = places[i]
        for j in neighbours:
            if i != j:
                xj, yj = places[j]
                # nearer to i than to j
                part = _cut(part, xj - xi, yj - yi, (xj * xj + yj * yj - xi * xi - yi * yi) / 2, j)
        areas[i] = _area(part)
    total = math.fsum(areas.values())
    weights = {place: area / total for place, area in areas.items() if area > _NO_WEIGHT * total}
    total = math.fsum(weights.values())
    return {place: weight / total for place, weight in weights.items()}


def _cut(polygon: list[Corner], a: float, b: float, c: float, label: int) -> list[Corner]:
    """Keep the part of a convex polygon with `a*x + b*y <= c`; the edge the line leaves gets the label."""
    result: list[Corner] = []
    for k, (x, y, edge) in enumerate(polygon):
        nx, ny, _ = polygon[(k + 1) % len(polygon)]
        here, there = a * x + b * y - c, a * nx + b * ny - c
        if here <= 0:
            result.append((x, y, edge))
        if (here < 0 < there) or (there < 0 < here):
            t = here / (here - there)
            # leaving the half plane the next edge runs along the line, entering it along the old edge
            result.append((x + (nx - x) * t, y + (ny - y) * t, label if here < 0 else edge))
        elif here == 0 and there > 0:
            result[-1] = (x, y, label)
    return result


def _area(polygon: list[Corner]) -> float:
    """Give the area of a polygon whose corners run anticlockwise."""
    if len(polygon) < 3:
        return 0.0
    x0, y0, _ = polygon[0]
    return (
        math.fsum((ax - x0) * (by - y0) - (bx - x0) * (ay - y0) for (ax, ay, _), (bx, by, _) in pairwise(polygon[1:]))
        / 2
    )
