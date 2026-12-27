# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""How far `summarize` reads (GH-5169).

It stops once every timestamp of every parameter has a value, and reads further than it did only while a station not
yet read may fill a missing one going by the dates of the station list.

Offline: the stations and their readings are served from memory.
"""

from __future__ import annotations

import datetime as dt
import random
from typing import TYPE_CHECKING, Any

import pytest

from tests.core.test_estimate_reach_warnings import UTC, _serve
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst import Options, Settings
from wetterdienst.core import summarize as summarize_module
from wetterdienst.core.summary_walk import SummaryWalk
from wetterdienst.core.util import (
    collection_is_done,
    extract_station_values,
    parameters_awaiting_a_station,
    parameters_out_of_range,
)
from wetterdienst.exceptions import NoStationsWithElevationError
from wetterdienst.provider.aemet.observation import AemetObservationRequest
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.provider.knmi.observation import KnmiObservationRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    import polars as pl

    from wetterdienst.model.request import TimeseriesRequest

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

POINT = (52.0, 8.0)
TEMPERATURE = "temperature_air_mean_2m"
PRECIPITATION = "precipitation_amount"
HUMIDITY = "humidity_relative_mean"
AT_A_TERMIN = "temperature_air_2m"
DAYS = [dt.datetime(2024, 7, day, tzinfo=UTC) for day in range(1, 11)]


def _stations(count: int) -> dict[str, tuple[float, float, str]]:
    """List stations north of the point, 0.02 degrees (2 km) apart, nearest first."""
    return {f"{n:05d}": (POINT[0] + 0.02 * (n + 1), POINT[1], f"S{n}") for n in range(count)}


def _series(days: list[dt.datetime], base: float = 1.0) -> dict[dt.datetime, float]:
    """Give a reading of each day, each another: a series of one value is flagged as stuck and left out."""
    return {day: base + 0.3 * (n % 7) for n, day in enumerate(days)}


def _read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record the stations read, in order, on top of the readings served."""
    read: list[str] = []
    served = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> Any:  # noqa: ANN401
        read.append(station_id)
        return served(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    return read


def _mark(monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    """Have the request be one a summary does not read on for."""
    if why == "bounds-do-not-hold":
        monkeypatch.setattr(DwdObservationRequest, "_station_list_bounds_hold", False)
    elif why == "forecast":
        monkeypatch.setattr(DwdObservationRequest.metadata, "kind", "forecast")
    elif why == "quota":
        monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", True)


def _summarize(
    parameters: list[str],
    days: list[dt.datetime],
    elevation: float | None = None,
    options: Options | None = None,
    resolution: str = "daily",
    dataset: str = "climate_summary",
) -> pl.DataFrame:
    request = DwdObservationRequest(
        parameters=[f"{resolution}/{dataset}/{name}" for name in parameters],
        start=days[0],
        end=days[-1],
        options=options,
        settings=Settings(cache_disable=True),
    )
    return request.summarize(POINT, elevation=elevation).df


def _values(df: pl.DataFrame, name: str = TEMPERATURE) -> list[float | None]:
    return df.filter(parameter=name)["value"].to_list()


def test_a_timestamp_only_farther_stations_have_is_read_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """The case of the issue: eight near stations report days 1 and 3, four farther ones day 2 as well."""
    stations = _stations(12)
    near = {TEMPERATURE: {DAYS[0]: 1.0, DAYS[2]: 3.0}}
    far = {TEMPERATURE: {DAYS[0]: 1.0, DAYS[1]: 2.0, DAYS[2]: 3.0}}
    _serve(monkeypatch, stations, {station_id: near if int(station_id) < 8 else far for station_id in stations})
    read = _read(monkeypatch)

    df = _summarize([TEMPERATURE], DAYS[:3])

    assert _values(df) == [1.0, 2.0, 3.0]
    assert df["taken_station_id"].to_list() == ["00000", "00008", "00000"]
    assert read == list(stations)[:9]


def test_it_stops_once_every_timestamp_of_every_parameter_has_a_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nearest has temperature, the third adds precipitation: nothing is read after it."""
    stations = _stations(12)
    readings = {station_id: {TEMPERATURE: _series(DAYS)} for station_id in stations}
    readings["00002"] = {PRECIPITATION: _series(DAYS, 2.0)}
    _serve(monkeypatch, stations, readings)
    read = _read(monkeypatch)

    _summarize([TEMPERATURE, PRECIPITATION], DAYS)

    assert read == ["00000", "00001", "00002"]


@pytest.mark.parametrize("listed_to", ["yesterday", "the year's end", "open"])
def test_days_the_source_has_not_published_do_not_send_it_through_every_station(
    monkeypatch: pytest.MonkeyPatch, listed_to: str
) -> None:
    """The last week up to today, of which every station lacks the last three days, whatever its list says."""
    today = dt.datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today - dt.timedelta(days=n) for n in range(7, -1, -1)]
    stations = _stations(19)
    end = {"yesterday": today - dt.timedelta(days=1), "the year's end": today.replace(month=12, day=31), "open": None}
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(days[:-3])} for station_id in stations},
        ended=dict.fromkeys(stations, end[listed_to]),
    )
    read = _read(monkeypatch)

    df = _summarize([TEMPERATURE], days)

    assert _values(df) == [*_series(days[:-3]).values(), None, None, None]
    assert len(read) == 8  # four stations, three additional ones, and the one that shows they are enough


def test_a_day_in_the_future_is_read_for_by_no_station_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window reaching past today reads what it read before, though the lists are open-ended."""
    today = dt.datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today - dt.timedelta(days=60) + dt.timedelta(days=n) for n in range(70)]
    stations = _stations(19)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(days[:61])} for station_id in stations},
    )
    read = _read(monkeypatch)

    _summarize([TEMPERATURE], days)

    assert len(read) == 8


def test_a_gap_no_list_covers_is_not_read_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every station began after the first day, so none can have it: the walk ends where it did before."""
    stations = _stations(19)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(DAYS[1:])} for station_id in stations},
        started=dict.fromkeys(stations, DAYS[1]),
    )
    read = _read(monkeypatch)

    _summarize([TEMPERATURE], DAYS)

    assert len(read) == 8


def test_a_list_end_in_the_last_year_there_is_is_not_moved_past_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The allowance for a lagging end is not added to an end of 9999, which a `datetime` could not hold."""
    stations = _stations(2)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(DAYS)} for station_id in stations},
        ended=dict.fromkeys(stations, dt.datetime(9999, 12, 31, tzinfo=UTC)),
    )

    assert _summarize([TEMPERATURE], DAYS)["value"].null_count() == 0


@pytest.mark.parametrize("why", ["undated", "bounds-do-not-hold", "forecast", "quota"])
@pytest.mark.parametrize("gap", [0, 4, 9])
def test_no_station_is_read_for_a_gap_where_nothing_can_be_told_or_a_read_costs_quota(
    monkeypatch: pytest.MonkeyPatch, why: str, gap: int
) -> None:
    """It reads what it read before GH-5169: a list without usable dates, a forecast, a key with a quota."""
    stations = _stations(19)
    days = [day for n, day in enumerate(DAYS) if n != gap]
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(days)} for station_id in stations},
        started=dict.fromkeys(stations, None if why == "undated" else DAYS[0] - dt.timedelta(days=365)),
    )
    _mark(monkeypatch, why)
    read = _read(monkeypatch)

    _summarize([TEMPERATURE], DAYS)

    assert len(read) == 8


@pytest.mark.parametrize("why", ["bounds-do-not-hold", "forecast", "quota"])
def test_complete_data_stops_early_there_all_the_same(monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    """The nearest station has every day, so no other is read."""
    stations = _stations(19)
    _serve(monkeypatch, stations, {station_id: {TEMPERATURE: _series(DAYS)} for station_id in stations})
    _mark(monkeypatch, why)
    read = _read(monkeypatch)

    _summarize([TEMPERATURE], DAYS)

    assert read == ["00000"]


@pytest.mark.parametrize("request_class", [KnmiObservationRequest, AemetObservationRequest])
def test_the_providers_whose_key_has_a_quota_say_that_a_station_read_costs_it(
    request_class: type[TimeseriesRequest],
) -> None:
    """KNMI's key has a quota by the hour, AEMET's a limit by the minute."""
    assert request_class._station_read_costs_quota  # noqa: SLF001


@pytest.mark.parametrize(("buffer", "filled"), [(None, True), (0, False)])
def test_a_list_end_that_lags_the_data_is_allowed_for_as_the_ranking_does(
    monkeypatch: pytest.MonkeyPatch, buffer: int | None, *, filled: bool
) -> None:
    """Every annual list ends with 2023, and the ninth station has 2024: within the 732 days the ranking allows."""
    years = [dt.datetime(year, 1, 1, tzinfo=UTC) for year in range(2020, 2025)]
    stations = _stations(12)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(years[: 4 if int(station_id) < 8 else 5])} for station_id in stations},
        ended=dict.fromkeys(stations, dt.datetime(2023, 12, 31, tzinfo=UTC)),
        resolution="annual",
    )

    # a window that begins within the lists, so that the ranking keeps them whatever the buffer
    df = _summarize([TEMPERATURE], years, options=Options(station_end_tolerance_days=buffer), resolution="annual")

    assert (df["value"].null_count() == 0) is filled


@pytest.mark.parametrize(
    ("resolution", "dataset", "days"),
    [
        ("monthly", "climate_summary", [dt.datetime(2020, month, 1, tzinfo=UTC) for month in range(1, 5)]),
        ("annual", "climate_summary", [dt.datetime(year, 1, 1, tzinfo=UTC) for year in range(2017, 2021)]),
    ],
)
def test_a_list_that_begins_within_a_month_or_year_covers_it(
    monkeypatch: pytest.MonkeyPatch, resolution: str, dataset: str, days: list[dt.datetime]
) -> None:
    """Ten near stations lack the first month or year; two farther ones, listed from its middle on, have it."""
    stations = _stations(12)
    near, far = _series(days[1:]), _series(days)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: near if int(station_id) < 10 else far} for station_id in stations},
        started={station_id: days[0] + dt.timedelta(days=14) for station_id in stations},
        resolution=resolution,
        dataset=dataset,
    )

    df = _summarize([TEMPERATURE], days, resolution=resolution)

    assert df["taken_station_id"].to_list() == ["00010", "00000", "00000", "00000"]


@pytest.mark.parametrize("started", [dt.datetime(1850, 1, 1, tzinfo=UTC), None], ids=["dated", "dateless"])
def test_hours_no_station_reports_are_not_read_for(
    monkeypatch: pytest.MonkeyPatch, started: dt.datetime | None
) -> None:
    """A subdaily grid is hourly and DWD reads three times a day: complete data reads what it read before."""
    days = [dt.datetime(2010, 7, day, hour, tzinfo=UTC) for day in range(1, 11) for hour in (6, 12, 18)]
    stations = _stations(19)
    _serve(
        monkeypatch,
        stations,
        {station_id: {AT_A_TERMIN: _series(days)} for station_id in stations},
        started=dict.fromkeys(stations, started),
        resolution="subdaily",
        dataset="temperature_air",
    )
    read = _read(monkeypatch)

    df = _summarize([AT_A_TERMIN], days, resolution="subdaily", dataset="temperature_air")

    assert df["value"].drop_nulls().len() == len(days)
    assert len(read) == 8


def test_an_hour_the_near_stations_lack_in_a_single_day_is_read_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """In a window of a day each time of day comes once, so a gap is a time with no value yet."""
    hours = [dt.datetime(2024, 7, 1, hour, tzinfo=UTC) for hour in range(24)]
    stations = _stations(12)
    near = _series([hour for hour in hours if hour.hour != 5])
    _serve(
        monkeypatch,
        stations,
        {station_id: {AT_A_TERMIN: near if int(station_id) < 10 else _series(hours)} for station_id in stations},
        resolution="hourly",
        dataset="temperature_air",
    )

    df = _summarize([AT_A_TERMIN], hours, resolution="hourly", dataset="temperature_air")

    assert df["value"].null_count() == 0
    assert df.filter(timestamp=hours[5])["taken_station_id"].to_list() == ["00010"]


def test_the_later_stations_are_looked_through_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A gap no list covers is found to be one once, not anew at each of the stations left."""
    stations = _stations(19)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(DAYS[1:])} for station_id in stations},
        started=dict.fromkeys(stations, DAYS[1]),
    )
    asked: list[str] = []
    listed_over = SummaryWalk._listed_over  # noqa: SLF001

    def counting(self: SummaryWalk, station_id: str, *args: Any) -> bool:  # noqa: ANN401
        asked.append(station_id)
        return listed_over(self, station_id, *args)

    monkeypatch.setattr(SummaryWalk, "_listed_over", counting)

    _summarize([TEMPERATURE], DAYS)

    # the stations from the ninth on, each once
    assert len(asked) == len(set(asked))


def test_the_options_still_say_how_far_it_reads_while_a_value_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """`geo_num_additional_stations` moves how far it reads where a value stays missing."""
    stations = _stations(19)
    _serve(
        monkeypatch,
        stations,
        {station_id: {TEMPERATURE: _series(DAYS[1:])} for station_id in stations},
        started=dict.fromkeys(stations, DAYS[1]),
    )
    read = _read(monkeypatch)

    _summarize([TEMPERATURE], DAYS, options=Options(geo_num_additional_stations=0))

    assert len(read) == 5


# every value the nearest station's that has one, and none lost against the rule of before


def _rule_of_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have the summary walk and take stations as it did before GH-5169."""

    def passes_over(self: SummaryWalk, station_id: str) -> bool:
        distance = self._stations_by_id[station_id]["distance"]
        return collection_is_done(
            self._param_dict,
            parameters_awaiting_a_station(self._counts, self._param_dict, self._options, self._elevation, distance),
            parameters_out_of_range(self._param_dict, self._options, distance),
        )

    def take(param_data: Any, series: pl.Series, options: Options) -> bool:  # noqa: ANN401
        return not param_data.finished and extract_station_values(
            param_data,
            series,
            options.geo_min_gain_of_value_pairs,
            options.geo_num_additional_stations,
            valid_station_groups_exists=True,
        )

    monkeypatch.setattr(SummaryWalk, "passes_over", passes_over)
    monkeypatch.setattr(summarize_module, "_take_station_values", take)


def _random_case(seed: int) -> tuple[dict, dict, dict, dict, dict]:
    """Draw stations with heights, list dates and readings of three parameters, some of them no readings at all.

    The list dates cover every reading. A value of -500 is one the range check nulls, and the farthest station is the
    only one with the last day.
    """
    rng = random.Random(seed)  # noqa: S311
    stations = _stations(rng.randint(1, 16))
    share = rng.choice([0.05, 0.3, 0.9])
    elevations = {station_id: None if rng.random() < 0.3 else rng.uniform(0, 800) for station_id in stations}
    readings: dict[str, dict[str, dict[dt.datetime, float]]] = {}
    for station_id in stations:
        readings[station_id] = {
            name: {
                day: -500.0 if rng.random() < 0.1 else round(rng.uniform(1, 30), 1)
                for day in DAYS[:-1]
                if rng.random() < share
            }
            for name in (TEMPERATURE, PRECIPITATION, HUMIDITY)
            if rng.random() < 0.8
        }
    farthest = list(stations)[-1]
    readings[farthest].setdefault(TEMPERATURE, {})[DAYS[-1]] = 12.0
    held = {station_id: [day for series in readings[station_id].values() for day in series] for station_id in stations}
    started = {station_id: min(days, default=DAYS[0]) for station_id, days in held.items()}
    ended = {station_id: max(days, default=DAYS[-1]) for station_id, days in held.items()}
    return stations, readings, elevations, started, ended


def _nearest_reading(
    stations: Mapping, readings: Mapping, name: str, day: dt.datetime, elevations: Mapping, elevation: float | None
) -> str | None:
    """Give the nearest station with a reading of the day that is one, and a height where the answer needs it."""
    needs_height = elevation is not None and name == TEMPERATURE
    for station_id in stations:
        value = readings[station_id].get(name, {}).get(day)
        if value is not None and value != -500.0 and not (needs_height and elevations[station_id] is None):
            return station_id
    return None


@pytest.mark.parametrize("seed", range(120))
def test_only_values_that_were_missing_change(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    """Every value the rule of before gave stands, and each value is the nearest station's that has one."""
    stations, readings, elevations, started, ended = _random_case(seed)
    elevation = 300.0 if seed % 2 else None
    names = [TEMPERATURE, PRECIPITATION, HUMIDITY]
    _serve(monkeypatch, stations, readings, elevations=elevations, started=started, ended=ended)

    def summarized() -> dict[tuple[str, dt.datetime], tuple[float | None, str | None]]:
        try:
            df = _summarize(names, DAYS, elevation=elevation)
        except NoStationsWithElevationError:
            return {}
        return {
            (row["parameter"], row["timestamp"]): (row["value"], row["taken_station_id"])
            for row in df.iter_rows(named=True)
        }

    new = summarized()
    with monkeypatch.context() as patch:
        _rule_of_before(patch)
        old = summarized()

    for key, (value, station_id) in old.items():
        if value is not None:
            assert new[key] == (value, station_id), key
    for name in names:
        for day in DAYS:
            nearest = _nearest_reading(stations, readings, name, day, elevations, elevation)
            assert new.get((name, day), (None, None))[1] == nearest, (name, day)
