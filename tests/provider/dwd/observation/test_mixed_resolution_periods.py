# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A request for several datasets reads each one the periods it reads asked alone (GH-4976).

The periods are derived once for the window of the whole request. A window wholly after the local midnight of today
reaches `now` alone, which `daily/climate_summary` has no release for: it listed no station and read nothing, while
asked alone it falls back to its newest release.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from freezegun import freeze_time

from tests.provider.value_stubs import stations_result
from wetterdienst import Settings
from wetterdienst.metadata.period import Period
from wetterdienst.model import station_window
from wetterdienst.provider.dwd.observation import DwdObservationMetadata, DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui.response_metadata import result_metadata

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel

BERLIN = ZoneInfo("Europe/Berlin")
# 00:30 in Berlin on 15 June, 22:30 UTC on the 14th: the recent release ended at 00:00, `now` reaches back to the start
# of yesterday
CLOCK = dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
TEN_MINUTES = ("10_minutes", "air_temperature")
DAILY = ("daily", "kl")
DAILY_DATASET = DwdObservationMetadata.daily.climate_summary
TEN_MINUTES_DATASET = DwdObservationMetadata.minute_10.temperature_air


def _request(parameters: list[tuple[str, str]], start: dt.datetime, end: dt.datetime, **kwargs: object):  # noqa: ANN202
    return DwdObservationRequest(
        parameters=parameters,
        start=start.astimezone(dt.UTC),
        end=end.astimezone(dt.UTC),
        settings=Settings(cache_disable=True),
        **kwargs,
    )


def _read_by_dataset(request: DwdObservationRequest) -> dict[str, set[Period]]:
    """Give the periods the request reads of each of its datasets."""
    return {
        f"{parameter.dataset.resolution.name}/{parameter.dataset.name}": request._periods_of(parameter.dataset)  # noqa: SLF001
        for parameter in request.parameters
    }


@freeze_time(CLOCK)
def test_a_window_after_local_midnight_reads_the_newest_release_of_a_dataset_without_now() -> None:
    """The reproduction of GH-4976: the daily dataset of a mixed request reads `recent`, as it does alone."""
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    mixed = _request([TEN_MINUTES, DAILY], start, end)
    ten_minutes = _request([TEN_MINUTES], start, end)
    daily = _request([DAILY], start, end)
    assert mixed.periods == {Period.NOW}
    assert ten_minutes.periods == {Period.NOW}
    assert daily.periods == {Period.RECENT}
    assert _read_by_dataset(mixed) == {
        "10_minutes/temperature_air": {Period.NOW},
        "daily/climate_summary": {Period.RECENT},
    }
    assert _read_by_dataset(mixed)["daily/climate_summary"] == _read_by_dataset(daily)["daily/climate_summary"]
    assert (
        _read_by_dataset(mixed)["10_minutes/temperature_air"]
        == _read_by_dataset(ten_minutes)["10_minutes/temperature_air"]
    )


@pytest.mark.parametrize(
    ("start", "end", "mixed_periods"),
    [
        # begins before the local midnight, which `recent` holds up to: both releases are reached
        (
            dt.datetime(2026, 6, 14, 23, 50, tzinfo=BERLIN),
            dt.datetime(2026, 6, 15, 0, 20, tzinfo=BERLIN),
            {Period.RECENT, Period.NOW},
        ),
        # the midnight itself belongs to both (the interval of `recent` is closed)
        (
            dt.datetime(2026, 6, 15, 0, 0, tzinfo=BERLIN),
            dt.datetime(2026, 6, 15, 0, 20, tzinfo=BERLIN),
            {Period.RECENT, Period.NOW},
        ),
        # a second after it, `now` alone
        (
            dt.datetime(2026, 6, 15, 0, 0, 1, tzinfo=BERLIN),
            dt.datetime(2026, 6, 15, 0, 20, tzinfo=BERLIN),
            {Period.NOW},
        ),
        # wholly before it
        (
            dt.datetime(2026, 6, 14, 23, 0, tzinfo=BERLIN),
            dt.datetime(2026, 6, 14, 23, 59, 59, tzinfo=BERLIN),
            {Period.RECENT, Period.NOW},
        ),
    ],
    ids=["across-midnight", "at-midnight", "just-after-midnight", "just-before-midnight"],
)
@freeze_time(CLOCK)
def test_each_dataset_of_a_mixed_request_reads_what_it_reads_alone(
    start: dt.datetime, end: dt.datetime, mixed_periods: set[Period]
) -> None:
    """Around the local midnight a mixed request and the single ones agree on the periods of each dataset."""
    mixed = _request([TEN_MINUTES, DAILY], start, end)
    assert mixed.periods == mixed_periods
    alone = {
        "10_minutes/temperature_air": _request([TEN_MINUTES], start, end),
        "daily/climate_summary": _request([DAILY], start, end),
    }
    read = _read_by_dataset(mixed)
    for key, request in alone.items():
        assert read[key] == _read_by_dataset(request)[key]
        assert read[key], f"{key} reads nothing"


@freeze_time(CLOCK)
def test_periods_asked_for_by_name_are_not_widened() -> None:
    """A dataset that has none of the periods the caller named reads nothing, as it did."""
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    mixed = _request([TEN_MINUTES, DAILY], start, end, periods="now")
    assert _read_by_dataset(mixed) == {
        "10_minutes/temperature_air": {Period.NOW},
        "daily/climate_summary": set(),
    }


@freeze_time(CLOCK)
def test_a_window_in_the_future_reads_no_period() -> None:
    """A window that reaches no release has nothing to read in any dataset, as before."""
    start, end = dt.datetime(2026, 7, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 7, 15, 0, 30, tzinfo=BERLIN)
    mixed = _request([TEN_MINUTES, DAILY], start, end)
    assert mixed.periods == set()
    assert _read_by_dataset(mixed) == {"10_minutes/temperature_air": set(), "daily/climate_summary": set()}


def _serve_stations(
    monkeypatch: pytest.MonkeyPatch, served: dict[tuple[str, Period], list[str]]
) -> list[tuple[str, Period]]:
    """Serve a description and a file index for the periods of each dataset, and note each one the reader asks for."""
    asked: list[tuple[str, Period]] = []

    def meta_index(dataset: DatasetModel, period: Period, _settings: object, **_: object) -> pl.LazyFrame:
        asked.append((dataset.name, period))
        return pl.LazyFrame(
            {
                "station_id": served[(dataset.name, period)],
                "resolution": dataset.resolution.name,
                "dataset": dataset.name,
                # every list has the dates, whatever they say
                "start_timestamp": None,
                "end_timestamp": None,
            },
            schema={
                "station_id": pl.String,
                "resolution": pl.String,
                "dataset": pl.String,
                "start_timestamp": pl.Datetime("us", "UTC"),
                "end_timestamp": pl.Datetime("us", "UTC"),
            },
        )

    def file_index(dataset: DatasetModel, period: Period, _settings: object) -> pl.LazyFrame:
        return pl.LazyFrame({"station_id": served[(dataset.name, period)]}, schema={"station_id": pl.String})

    monkeypatch.setattr(observation_api, "create_meta_index_for_climate_observations", meta_index)
    monkeypatch.setattr(observation_api, "create_file_index_for_climate_observations", file_index)
    monkeypatch.setattr(observation_api, "with_wmo_id", lambda df, _settings: df)
    monkeypatch.setattr(observation_api, "with_oscar_wigos_id", lambda df, _settings, _scheme: df)
    return asked


def _listed(request: DwdObservationRequest) -> set[tuple[str, str]]:
    frame = request._all().collect()  # noqa: SLF001
    return set(zip(frame.get_column("dataset"), frame.get_column("station_id"), strict=True))


@freeze_time(CLOCK)
def test_the_stations_of_a_mixed_request_are_those_of_the_single_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    """The daily dataset lists its stations from `recent` in the mixed request, as it does alone (GH-4976)."""
    asked = _serve_stations(
        monkeypatch,
        {
            ("temperature_air", Period.NOW): ["00003"],
            ("climate_summary", Period.RECENT): ["00001", "00002"],
        },
    )
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    ten_minutes = _listed(_request([TEN_MINUTES], start, end))
    daily = _listed(_request([DAILY], start, end))
    asked.clear()
    mixed = _listed(_request([TEN_MINUTES, DAILY], start, end))
    assert daily == {("climate_summary", "00001"), ("climate_summary", "00002")}
    assert ten_minutes == {("temperature_air", "00003")}
    assert mixed == ten_minutes | daily
    assert sorted(asked, key=str) == sorted(
        [("temperature_air", Period.NOW), ("climate_summary", Period.RECENT)], key=str
    )


@freeze_time(CLOCK)
def test_the_values_of_a_mixed_request_read_the_periods_of_each_dataset() -> None:
    """The reader of the values is given the periods of the dataset too, so a station id asked for is found."""
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    mixed = _request([TEN_MINUTES, DAILY], start, end)
    values = DwdObservationValues(stations_result(mixed, "daily", "climate_summary", "00001"))
    settings = Settings(cache_disable=True)
    assert values._periods_and_date_ranges("00001", DAILY_DATASET, settings) == [(Period.RECENT, None)]  # noqa: SLF001
    assert values._periods_and_date_ranges("00001", TEN_MINUTES_DATASET, settings) == [(Period.NOW, None)]  # noqa: SLF001


@freeze_time(CLOCK)
def test_the_periods_read_are_those_of_all_datasets_and_the_request_keeps_its_own() -> None:
    """The response says it read `recent` for the daily dataset, while the 10-minute one does not read it."""
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    mixed = _request([TEN_MINUTES, DAILY], start, end)
    assert mixed.periods == {Period.NOW}
    assert mixed._periods_read() == {Period.RECENT, Period.NOW}  # noqa: SLF001
    assert _request([TEN_MINUTES], start, end)._periods_read() == {Period.NOW}  # noqa: SLF001
    assert _request([TEN_MINUTES, DAILY], start, end, periods="now")._periods_read() == {Period.NOW}  # noqa: SLF001
    future = _request([TEN_MINUTES, DAILY], start + dt.timedelta(days=30), end + dt.timedelta(days=30))
    assert future._periods_read() == set()  # noqa: SLF001


@freeze_time(CLOCK)
def test_the_response_metadata_names_the_periods_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """`metadata.request.periods` says `recent`, which the daily dataset of the request reads (GH-4976)."""
    _serve_stations(
        monkeypatch,
        {("temperature_air", Period.NOW): ["00003"], ("climate_summary", Period.RECENT): ["00001"]},
    )
    start, end = dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN), dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN)
    stations = _request([TEN_MINUTES, DAILY], start, end).all()
    block = result_metadata(stations, provider="dwd", network="observation", heavy=False)
    assert block.request.periods == ["recent", "now"]


@freeze_time(CLOCK)
def test_an_empty_list_is_told_with_the_periods_read() -> None:
    """The daily dataset reads `recent`, which `periods` does not hold, so the warning names both (GH-4990)."""
    request = _request(
        [TEN_MINUTES, DAILY],
        dt.datetime(2026, 6, 15, 0, 10, tzinfo=BERLIN),
        dt.datetime(2026, 6, 15, 0, 30, tzinfo=BERLIN),
    )
    assert request.periods == {Period.NOW}

    assert station_window._lists_no_station(request) == (  # noqa: SLF001
        "dwd/observation lists no station for the requested parameters in the periods recent, now"
    )
