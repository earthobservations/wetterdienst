# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for how often `dwd/dmo` looks a run up and parses it, and how much of it a ranked request holds (GH-5022)."""

from __future__ import annotations

import dataclasses
from io import BytesIO
from zipfile import ZipFile

import polars as pl
import pytest

from tests.provider.dwd.mosmix.test_products import _kml
from tests.provider.value_stubs import _options, _settings, stations_result
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.dmo import DwdDmoRequest, api
from wetterdienst.provider.dwd.mosmix import access

#: eight stations in the order a ranked walk meets them, the first five with no value in the run
STATIONS = [f"0100{i}" for i in range(8)]
PRODUCTS = ("icon", "icon_eu")


def _run() -> bytes:
    values = {s: "- - -" if i < 5 else f"27{i}.15 - 27{i}.35" for i, s in enumerate(STATIONS)}
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("run.kml", _kml({station_id: {"TTT": text} for station_id, text in values.items()}))
    return buffer.getvalue()


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Serve a run by any URL, and note each download."""
    urls: list[str] = []
    run = _run()

    def download(_self: access.KMLReader, url: str) -> BytesIO:
        urls.append(url)
        return BytesIO(run)

    monkeypatch.setattr(access.KMLReader, "download", download)
    return urls


@pytest.fixture
def parsed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Note each file that is parsed."""
    urls: list[str] = []
    parse = access.KMLReader._parse  # noqa: SLF001

    def noting(self: access.KMLReader, url: str, *args: object) -> None:
        urls.append(url)
        parse(self, url, *args)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(access.KMLReader, "_parse", noting)
    return urls


@pytest.fixture
def lookups(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Give a newer run of a directory at every lookup, as if DWD published one in between each."""
    asked: list[str] = []

    def get_url_for_date(_self: api.DwdDmoValues, url: str, _date: object) -> str:
        asked.append(url)
        product = "icon_eu" if "/icon-eu/" in url else "icon"
        return f"https://example.invalid/{product}/{asked.count(url)}.kmz"

    monkeypatch.setattr(api.DwdDmoValues, "get_url_for_date", get_url_for_date)
    return asked


def _stations(
    rank: int | None = None, station_group: str = "all_stations", products: tuple[str, ...] = ("icon",)
) -> StationsResult:
    request = DwdDmoRequest(
        parameters=[("hourly", product, "temperature_air_2m") for product in products],
        station_group=station_group,  # ty: ignore[invalid-argument-type]
        lead_time="short",
        settings=_settings(),
        options=_options(drop_nulls=True),
    )
    result = stations_result(request, "hourly", products[0], STATIONS[0])
    # as a station list has them: the rows of a station, one per product, side by side
    df = pl.concat(
        [
            result.df.with_columns(station_id=pl.lit(station_id), dataset=pl.lit(product))
            for station_id in STATIONS
            for product in products
        ]
    )
    if rank is None:
        return dataclasses.replace(result, df=df, _df_all=df)
    return dataclasses.replace(result, df=df, _df_all=df, _stations_filter=StationsFilter.BY_RANK, _rank=rank)


@pytest.mark.parametrize("products", [("icon",), ("icon_eu",), PRODUCTS], ids=["icon", "icon-eu", "both"])
def test_each_run_is_looked_up_and_parsed_once_for_each_walk(
    fetched: list[str],
    parsed: list[str],
    lookups: list[str],
    products: tuple[str, ...],
) -> None:
    """A run published during a walk is not mixed into it, and the next walk reads it."""
    values = _stations(products=products).values()

    values.all()
    assert len(lookups) == len(products)
    assert parsed == fetched == [f"https://example.invalid/{product}/1.kmz" for product in products]

    # a later walk of the same values finds the runs published since
    for noted in (fetched, parsed):
        noted.clear()
    values.all()
    assert len(lookups) == 2 * len(products)
    assert parsed == fetched == [f"https://example.invalid/{product}/2.kmz" for product in products]


@pytest.mark.usefixtures("fetched")
def test_run_of_a_single_station_is_looked_up_at_each_station(lookups: list[str]) -> None:
    """A directory of one station names that station's runs only, so each is looked up."""
    _stations(station_group="single_stations").values().all()

    assert len(lookups) == len(set(lookups)) == len(STATIONS)


def test_ranked_walk_past_the_stations_first_held_gives_the_same_answer(
    monkeypatch: pytest.MonkeyPatch,
    fetched: list[str],
    parsed: list[str],
    lookups: list[str],
) -> None:
    """The walk parses the file again where it goes past them, of the download it began with."""
    expected = _stations(rank=1).values().all().df
    assert expected["station_id"].unique().to_list() == [STATIONS[5]]
    assert len(parsed) == 1
    for noted in (fetched, parsed, lookups):
        noted.clear()

    # four times the rank of one station are held, and the walk finds the first with values at the sixth
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)
    df = _stations(rank=1).values().all().df

    assert df.equals(expected)
    assert len(fetched) == len(lookups) == 1
    assert parsed == fetched * 2


@pytest.mark.parametrize(
    ("rank", "station_group", "held"),
    [
        (1, "all_stations", STATIONS[:4]),
        (None, "all_stations", STATIONS),
        # a single station's file has that station alone: nothing is left out to be read again
        (1, "single_stations", STATIONS),
    ],
)
def test_only_a_ranked_request_of_all_stations_holds_a_part_of_them(
    monkeypatch: pytest.MonkeyPatch,
    rank: int | None,
    station_group: str,
    held: list[str],
) -> None:
    """Stations are counted once each, though they have a row per product."""
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)

    values = _stations(rank=rank, station_group=station_group, products=PRODUCTS).values()

    assert values.kml._held == frozenset(held)  # noqa: SLF001


def test_a_lookup_that_finds_no_run_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty listing is asked for again at the next station, as before."""
    asked: list[str] = []
    monkeypatch.setattr(api.DwdDmoValues, "get_url_for_date", lambda _self, url, _date: asked.append(url))

    assert _stations().values().all().df.is_empty()
    assert len(asked) == len(STATIONS)
