# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The search finds a station by the other names of its place (GH-5106)."""

import datetime as dt
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.util import place_names
from wetterdienst.util.names import fold_name
from wetterdienst.util.place_names import match_place_names

# each row: the station id, its name, latitude and longitude
_STATIONS = [
    ("01", "MUENCHEN STADT", 48.16, 11.54),
    ("02", "MUENCHEN-FL.", 48.35, 11.79),
    ("03", "WARSCHAU", 52.16, 20.97),
    ("04", "MILANO/LINATE", 45.45, 9.28),
    ("05", "ALMA-ATA", 43.23, 76.93),
    ("06", "Köln/Bonn", 50.86, 7.16),
    ("07", "Wien Unterlaa", 48.12, 16.42),
    # a town of the same name, far from the place
    ("08", "Muenchen", 51.0, 10.0),
    ("09", "Kölnisch Hof", 50.9, 7.0),
]


def _frame(rows: list[tuple[str, str, float, float]] = _STATIONS) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=["station_id", "name", "latitude", "longitude"], orient="row")


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Munich", ["01", "02"]),
        ("Warsaw", ["03"]),
        ("Milan", ["04"]),
        ("Almaty", ["05"]),
        ("Cologne", ["06"]),
        ("cologne", ["06"]),
        ("Vienna", ["07"]),
        ("Atlantis", []),
        # a part of a name is no place's name
        ("Muni", []),
        ("", []),
    ],
)
def test_match_place_names(query: str, expected: list[str]) -> None:
    """A station is found where its name holds a name of the place, and it stands near it."""
    assert match_place_names(query, _frame()) == expected


@pytest.mark.parametrize(("query", "name"), [("Zurich", "ZUERICH/KLOTEN"), ("Lubeck", "LUEBECK-BLANKENSEE")])
def test_a_place_of_one_name_with_two_spellings_is_found(query: str, name: str) -> None:
    """``Zürich`` is the only name of the place: the query without the umlaut finds the station that writes it out."""
    position = {"Zurich": (47.48, 8.54), "Lubeck": (53.8, 10.7)}[query]
    assert match_place_names(query, _frame([("01", name, *position)])) == ["01"]


def test_a_station_without_a_position_or_a_name_is_not_matched() -> None:
    """Neither can be said to be of the place."""
    rows = [("01", "MUENCHEN", None, None), ("02", None, 48.16, 11.54)]
    assert match_place_names("Munich", _frame(rows)) == []


def _request(monkeypatch: pytest.MonkeyPatch, rows: list[tuple[str, str, float, float]]) -> DwdObservationRequest:
    utc = ZoneInfo("UTC")
    stations = _frame(rows).with_columns(
        pl.lit("daily").alias("resolution"),
        pl.lit("climate_summary").alias("dataset"),
        pl.lit(dt.datetime(1934, 1, 1, tzinfo=utc)).alias("start_timestamp"),
        pl.lit(dt.datetime(2026, 10, 1, tzinfo=utc)).alias("end_timestamp"),
        pl.lit(10.0).alias("elevation"),
        pl.lit("Bayern").alias("region"),
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: stations.lazy())
    return DwdObservationRequest(parameters=[("daily", "climate_summary")], settings=Settings())


def test_filter_by_name_takes_a_name_that_holds_the_query_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name that holds the query as words comes first; the other names follow it; 1 asks for the name."""
    request = _request(monkeypatch, [("01", "Muenchen", 48.16, 11.54), ("02", "Munich Grove", 30.0, -90.0)])

    def found(**kwargs: float) -> list[str]:
        return request.filter_by_name("Munich", **kwargs).df.get_column("station_id").to_list()

    assert found() == ["02"]
    assert found(rank=5) == ["02", "01"]
    assert found(rank=5, threshold=1) == []


def test_filter_by_name_takes_the_other_name_before_a_similar_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """``Cologne`` is Köln, not Boulogne: also where only the first station is taken."""
    rows = [("01", "Boulogne", 50.73, 1.63), ("02", "Köln/Bonn", 50.86, 7.16), ("03", "Cologne (Gers)", 43.7, 0.9)]
    request = _request(monkeypatch, rows)

    def found(rank: int) -> list[str]:
        return request.filter_by_name("Cologne", rank=rank).df.get_column("station_id").to_list()

    assert found(1) == ["03"]
    assert found(3) == ["03", "02", "01"]
    assert _request(monkeypatch, rows[:2]).filter_by_name("Cologne").df.get_column("station_id").to_list() == ["02"]


def test_the_file_of_the_places() -> None:
    """Each place has a position and names that the matching tells apart."""
    places, index = place_names._places()  # noqa: SLF001
    assert len(places) > 10_000
    for latitude, longitude, population, names in places:
        assert -90 <= latitude <= 90
        assert -180 <= longitude <= 180
        assert population >= 1000
        assert len(set().union(*(set(fold_name(name)) for name in names))) > 1
    assert "munich" in index
