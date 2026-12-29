# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Find stations by the other names of their place: ``Munich`` for ``München``, ``Warsaw`` for ``Warschau`` (GH-5106).

``place_names.csv.gz`` lists the places of GeoNames that go by more than one name, or by one that is spelled in two
ways (``Zürich``, ``Zuerich``): the name GeoNames gives, the English and the German ones, and those in the language of
the country. It is built by
``scripts/build_place_names.py``. GeoNames (https://www.geonames.org) is licensed CC BY 4.0, see ``NOTICE.md``.

A query finds a station by another name where it is, whole, a name of a place; the station's name holds a name of that
place as a run of whole words; and the station stands within `REACH_KM` of it, so that a town of the same name far
away is not meant. The names are only matched, never shown. Nothing is fetched, and the file is read at the first
search.
"""

from __future__ import annotations

import math
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING

import polars as pl
from rapidfuzz import utils as fuzz_utils

from wetterdienst.util.names import fold_name

if TYPE_CHECKING:
    from collections.abc import Mapping

PLACES_FILE = "place_names.csv.gz"
#: how far a station may stand from the place it is named for; the airport of a city is often 30 to 40 km out
REACH_KM = 50.0
_KM_PER_DEGREE = 111.2


def words(name: str) -> str:
    """Return a folded name with its words one space apart, as they are compared: ``Alma-Ata`` -> ``alma ata``."""
    return " ".join(fuzz_utils.default_process(name).split())


def _forms(name: str) -> set[str]:
    """Return the two folded forms of a name (`fold_name`), each as words."""
    return {words(form) for form in fold_name(name)}


@cache
def _places() -> tuple[list[tuple[float, float, int, list[str]]], dict[str, list[int]]]:
    """Return the places (latitude, longitude, population, names) and which of them each folded name is one of."""
    content = files("wetterdienst.util").joinpath(PLACES_FILE).read_bytes()
    df = pl.read_csv(content, comment_prefix="#", schema_overrides={"names": pl.String})
    places = []
    index: dict[str, list[int]] = {}
    for latitude, longitude, population, names in df.select("latitude", "longitude", "population", "names").iter_rows():
        spellings = names.split("|")
        for form in set().union(*map(_forms, spellings)):
            index.setdefault(form, []).append(len(places))
        places.append((latitude, longitude, population, spellings))
    return places, index


def _distance_km(latitude: float, longitude: float, other_latitude: float, other_longitude: float) -> float:
    """Return the distance between two points, good enough for some tens of km."""
    east = (other_longitude - longitude + 180) % 360 - 180
    x = east * math.cos(math.radians((latitude + other_latitude) / 2))
    return _KM_PER_DEGREE * math.hypot(x, other_latitude - latitude)


def match_place_names(
    query: str,
    stations: pl.DataFrame,
    *,
    preference: Mapping[str, tuple[int, ...]] | None = None,
) -> list[str]:
    """Return the ids of the stations the query finds by another name of their place, the best first.

    Args:
        query: The name asked for, in any spelling `fold_name` reads.
        stations: The columns ``station_id``, ``name``, ``latitude`` and ``longitude``.
        preference: A key for each station, the smaller the better, that orders stations of an equal match.

    Returns:
        The station ids: those of the larger place first, of one place those named just as it is, then by
        ``preference``, then the nearer.

    """
    return [station_id for station_id, _ in rank_place_names(query, stations, preference=preference)]


def rank_place_names(
    query: str,
    stations: pl.DataFrame,
    *,
    preference: Mapping[str, tuple[int, ...]] | None = None,
) -> list[tuple[str, tuple[int, bool]]]:
    """Give what `match_place_names` gives, each with its tier: stations of one tier match the query equally well.

    The tier is the population of the place (negated) and whether the station's name is more than the place's.
    """
    preference = preference or {}
    places, index = _places()
    found = sorted({place for form in _forms(query) for place in index.get(form, ())})
    matches: dict[str, tuple[int, bool, tuple[int, ...], float, str]] = {}
    for place in found:
        latitude, longitude, population, spellings = places[place]
        reach_north = REACH_KM / _KM_PER_DEGREE
        reach_east = reach_north / max(math.cos(math.radians(abs(latitude) + reach_north)), 0.01)
        east = (pl.col("longitude") - longitude + 180) % 360 - 180
        near = stations.filter(
            (pl.col("latitude") - latitude).abs() <= reach_north,
            east.abs() <= reach_east,
            pl.col("name").is_not_null(),
        )
        if near.is_empty():
            continue
        names = set().union(*map(_forms, spellings)) - {""}
        for station_id, name, station_latitude, station_longitude in near.select(
            "station_id", "name", "latitude", "longitude"
        ).iter_rows():
            forms = _forms(name)
            if not any(f" {place_name} " in f" {form} " for place_name in names for form in forms):
                continue
            distance = _distance_km(latitude, longitude, station_latitude, station_longitude)
            if distance > REACH_KM:
                continue
            # the station named as the place is, before one of a longer name, then the nearest
            key = (-population, names.isdisjoint(forms), preference.get(station_id, ()), distance, station_id)
            if station_id not in matches or key < matches[station_id]:
                matches[station_id] = key
    return [(station_id, matches[station_id][:2]) for station_id in sorted(matches, key=matches.__getitem__)]
