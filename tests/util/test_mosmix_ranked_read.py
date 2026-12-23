# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for how much of a file a ranked request holds, and how often it looks a run up (GH-5020)."""

from __future__ import annotations

import dataclasses
from io import BytesIO
from zipfile import ZipFile

import polars as pl
import pytest

from tests.provider.dwd.mosmix.test_products import _kml
from tests.provider.value_stubs import _options, _settings, stations_result
from wetterdienst import Options
from wetterdienst.exceptions import DownloadError
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest, access, api
from wetterdienst.provider.dwd.mosmix.access import KMLReader

#: eight stations in the order a ranked walk meets them
STATIONS = [f"0100{i}" for i in range(8)]

DIRECTORY = "https://example.invalid/"


def _run(stations: dict[str, str], element: str = "TTT") -> bytes:
    return _kml({station_id: {element: values} for station_id, values in stations.items()})


def _values_of(station_id: str) -> str:
    return f"27{station_id[-1]}.15 - 27{station_id[-1]}.35"


def _zipped(kml: bytes) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("run.kml", kml)
    return buffer.getvalue()


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Serve a run by any URL, the first five stations with no value in it, and note each download of it."""
    urls: list[str] = []
    run = _zipped(_run({s: "- - -" if i < 5 else _values_of(s) for i, s in enumerate(STATIONS)}))

    def download(_self: KMLReader, url: str) -> BytesIO:
        # a second download of a URL fails, as one of a run that is gone meanwhile does
        if url in urls:
            raise DownloadError(url)
        urls.append(url)
        return BytesIO(run)

    monkeypatch.setattr(KMLReader, "download", download)
    return urls


@pytest.fixture
def parsed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Note each file that is parsed."""
    urls: list[str] = []
    parse = KMLReader._parse  # noqa: SLF001

    def noting(self: KMLReader, url: str, *args: object) -> None:
        urls.append(url)
        parse(self, url, *args)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(KMLReader, "_parse", noting)
    return urls


def _reader(**kwargs: object) -> KMLReader:
    return KMLReader(station_ids=STATIONS, settings=_settings(), **kwargs)  # ty: ignore[invalid-argument-type]


def test_reader_reads_the_file_once_more_for_a_station_it_was_not_read_for(
    fetched: list[str], parsed: list[str]
) -> None:
    """A reader that holds the first stations answers for the others as one that holds all."""
    whole = _reader()
    whole.read(DIRECTORY + "a.kmz")
    expected = {station_id: whole.get_station_forecast(station_id) for station_id in STATIONS}
    fetched.clear()
    parsed.clear()

    reader = _reader(hold_first=3)
    reader.read(DIRECTORY + "a.kmz")
    assert list(reader.data) == STATIONS[:3]
    assert reader.get_station_forecast(STATIONS[2]).equals(expected[STATIONS[2]])
    assert len(parsed) == 1

    assert reader.get_station_forecast(STATIONS[6]).equals(expected[STATIONS[6]])
    assert len(parsed) == 2
    # all of them are held from then on, so that the file is parsed twice at most
    assert list(reader.data) == STATIONS
    for station_id in STATIONS:
        assert reader.get_station_forecast(station_id).equals(expected[station_id])
    assert len(parsed) == 2
    # the second parse is of what was downloaded for the first
    assert len(fetched) == 1


@pytest.mark.usefixtures("fetched")
def test_reader_reads_no_more_for_a_station_it_looked_for_or_was_not_asked_for(parsed: list[str]) -> None:
    """A station that was read for, or is none of the reader's, is no reason to parse the file again."""
    reader = KMLReader(station_ids=["99999", *STATIONS[:2]], settings=_settings(), hold_first=2)
    reader.read(DIRECTORY + "a.kmz")

    # held and not in the file, and no station of the reader
    assert reader.get_station_forecast("99999").is_empty()
    assert reader.get_station_forecast(STATIONS[7]).is_empty()
    assert len(parsed) == 1


@pytest.mark.usefixtures("fetched")
def test_reader_reads_each_file_it_holds_once_more_at_most(parsed: list[str]) -> None:
    """Of two files held, each is parsed again once, when one of the rest is asked of it."""
    reader = _reader(hold_first=1, keep_parsed=2)
    first, second = DIRECTORY + "a.kmz", DIRECTORY + "b.kmz"
    reader.read(first)
    reader.read(second)
    reader.read(first)
    assert not reader.get_station_forecast(STATIONS[5]).is_empty()
    assert parsed == [first, second, first]
    reader.read(second)
    assert not reader.get_station_forecast(STATIONS[5]).is_empty()
    reader.read(first)
    assert not reader.get_station_forecast(STATIONS[6]).is_empty()
    assert parsed == [first, second, first, second]


@pytest.mark.usefixtures("fetched")
def test_reader_notes_the_steps_again_when_it_reads_once_more(parsed: list[str]) -> None:
    """`skip_empty` measures against the steps of the file after the second parse as before it."""
    reader = _reader(hold_first=1)
    url = DIRECTORY + "a.kmz"
    reader.read(url, steps_of=["TTT"])
    steps = reader.given_timesteps(url, "TTT")
    reader.get_station_forecast(STATIONS[7])

    assert len(parsed) == 2
    assert steps
    assert reader.given_timesteps(url, "TTT") == steps


@pytest.fixture
def lookups(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Give a newer run at every lookup, as if DWD published one in between each."""
    asked: list[str] = []

    def get_url_for_date(_self: api.DwdMosmixValues, url: str, _date: object, **_kwargs: object) -> str:
        asked.append(url)
        return f"{DIRECTORY}{len(asked)}.kmz"

    monkeypatch.setattr(api.DwdMosmixValues, "get_url_for_date", get_url_for_date)
    return asked


def _stations(
    dataset: str, rank: int | None, options: Options | None = None, parameter: tuple[str, ...] = (), **kwargs: str
) -> StationsResult:
    request = DwdMosmixRequest(
        parameters=[("hourly", dataset, *parameter)],
        settings=_settings(),
        options=options or _options(drop_nulls=True),
        **kwargs,  # ty: ignore[invalid-argument-type]
    )
    result = stations_result(request, "hourly", dataset, STATIONS[0])
    df = pl.concat([result.df.with_columns(station_id=pl.lit(station_id)) for station_id in STATIONS])
    if rank is None:
        return dataclasses.replace(result, df=df, _df_all=df)
    return dataclasses.replace(result, df=df, _df_all=df, _stations_filter=StationsFilter.BY_RANK, _rank=rank)


@pytest.mark.parametrize(
    ("dataset", "kwargs"),
    [("small", {}), ("snow", {}), ("large", {"station_group": "all_stations"})],
)
def test_run_of_a_file_with_every_station_is_looked_up_once_for_each_walk(
    fetched: list[str],
    lookups: list[str],
    dataset: str,
    kwargs: dict[str, str],
) -> None:
    """A run published during a walk is not mixed into it, and the next walk reads it."""
    values = _stations(dataset, rank=None, **kwargs).values()

    values.all()
    assert len(lookups) == 1
    assert fetched == [f"{DIRECTORY}1.kmz"]

    # a later walk of the same values finds the run published since
    values.all()
    assert len(lookups) == 2
    assert fetched == [f"{DIRECTORY}1.kmz", f"{DIRECTORY}2.kmz"]


@pytest.mark.usefixtures("fetched")
def test_run_of_a_single_station_is_looked_up_at_each_station(lookups: list[str]) -> None:
    """A directory of one station names that station's runs only, so each is looked up."""
    _stations("large", rank=None).values().all()

    assert len(lookups) == len(set(lookups)) == len(STATIONS)


def test_ranked_walk_past_the_stations_first_held_gives_the_same_answer(
    monkeypatch: pytest.MonkeyPatch,
    fetched: list[str],
    parsed: list[str],
    lookups: list[str],
) -> None:
    """The walk parses the file again where it goes past them, of the download it began with."""
    expected = _stations("small", rank=1).values().all().df
    assert expected["station_id"].unique().to_list() == [STATIONS[5]]
    assert len(parsed) == 1
    for noted in (fetched, parsed, lookups):
        noted.clear()

    # four times the rank of one station are held, and the walk finds the first with values at the sixth
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)
    values = _stations("small", rank=1).values()
    df = values.all().df

    assert df.equals(expected)
    assert fetched == [f"{DIRECTORY}1.kmz"]
    assert parsed == [f"{DIRECTORY}1.kmz"] * 2
    assert len(lookups) == 1


def test_ranked_walk_with_skip_empty_judges_what_it_reads_past_the_stations_first_held(
    monkeypatch: pytest.MonkeyPatch,
    fetched: list[str],
    parsed: list[str],
    lookups: list[str],
) -> None:
    """The steps of the file are noted again at the second parse, and the walk skips and picks as before."""
    options = Options(skip_empty=True, skip_threshold=0.5, drop_nulls=True)
    expected = _stations("small", rank=1, options=options, parameter=("ttt",)).values().all().df
    assert expected["station_id"].unique().to_list() == [STATIONS[5]]
    for noted in (fetched, parsed, lookups):
        noted.clear()

    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)
    values = _stations("small", rank=1, options=options, parameter=("ttt",)).values()

    assert values.all().df.equals(expected)
    assert len(parsed) == 2
    assert values.kml.given_timesteps(parsed[0], "TTT")


@pytest.mark.usefixtures("fetched")
def test_stations_first_held_are_counted_once_each(monkeypatch: pytest.MonkeyPatch, lookups: list[str]) -> None:
    """The stations have a row per dataset, and four stations are four stations."""
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)
    result = _stations("small", rank=1, station_group="all_stations")
    snow = result.df.with_columns(dataset=pl.lit("large"))
    df = pl.concat([result.df, snow]).sort("station_id", maintain_order=True)
    values = dataclasses.replace(result, df=df, _df_all=df).values()

    assert values.kml._held == frozenset(STATIONS[:4])  # noqa: SLF001
    assert lookups == []


@pytest.mark.parametrize(
    ("kwargs", "held"),
    [({}, STATIONS), ({"station_group": "all_stations"}, STATIONS[:4])],
)
def test_single_station_files_are_held_whole(
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, str],
    held: list[str],
) -> None:
    """A single station's file of MOSMIX-L has that station alone: nothing is left out to be read again."""
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)

    assert _stations("large", rank=1, **kwargs).values().kml._held == frozenset(held)  # noqa: SLF001


def test_only_a_ranked_request_holds_a_part_of_the_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stations that are all read are all held; a rank holds four times as many, or `_HELD_AT_FIRST`."""
    monkeypatch.setattr(access, "_HELD_AT_FIRST", 1)

    assert _stations("small", rank=None).values().kml._held == frozenset(STATIONS)  # noqa: SLF001
    assert _stations("small", rank=1).values().kml._held == frozenset(STATIONS[:4])  # noqa: SLF001
    assert _stations("small", rank=2).values().kml._held == frozenset(STATIONS)  # noqa: SLF001


def test_each_dataset_has_its_own_run_looked_up(fetched: list[str], lookups: list[str]) -> None:
    """Two files of one request are two runs, each looked up once."""
    result = _stations("small", rank=None)
    request = DwdMosmixRequest(
        parameters=[("hourly", "small"), ("hourly", "snow")], settings=_settings(), options=_options(drop_nulls=True)
    )
    df = pl.concat([result.df, result.df.with_columns(dataset=pl.lit("snow"))]).sort("station_id", maintain_order=True)
    dataclasses.replace(result, request=request, df=df, _df_all=df).values().all()

    assert len(lookups) == len(set(lookups)) == 2
    assert fetched == [f"{DIRECTORY}1.kmz", f"{DIRECTORY}2.kmz"]
