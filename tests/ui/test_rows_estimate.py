# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The rows a request is estimated at: a forecast without a window (GH-4939) and the files a provider reads (GH-4946).

Offline: stations are stood in for by a selection of the stub (`tests.ui.test_operations`) with the request of the
provider, so that the estimate reads its real metadata and hooks.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.ui.test_operations import _selection_of, _values_result_of_shape
from wetterdienst import Settings, Wetterdienst
from wetterdienst.metadata.period import Period
from wetterdienst.metadata.resolution import count_readings
from wetterdienst.model.request import local_date_end_key
from wetterdienst.model.result import StationsFilter
from wetterdienst.model.station_order import counted_end
from wetterdienst.provider.dwd.dmo import DwdDmoRequest
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.pollen import DwdPollenRequest
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest
from wetterdienst.provider.dwd.uvi import DwdUviRequest
from wetterdienst.provider.eccc.observation import EcccObservationRequest
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest
from wetterdienst.settings import RESTAPI_MAX_ROWS_IN_FLIGHT
from wetterdienst.ui import restapi
from wetterdienst.ui.limits import (
    READ_CELL_WEIGHT,
    _station_ids_read,
    check_rows,
    estimate_largest_station_rows_read,
    estimate_rows,
    limits_of,
)
from wetterdienst.ui.problems import ProblemError
from wetterdienst.ui.row_budget import RowBudget, RowTicket, uncounted_rows

if TYPE_CHECKING:
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.result import StationsResult

_UTC = dt.UTC


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:  # noqa: ANN401
    for name in list(__import__("os").environ):
        if name.startswith("WD_"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


def _stations_of(
    request: TimeseriesRequest,
    n: int = 2,
    *,
    start: dt.datetime | None = None,
    end: dt.datetime | None = None,
) -> StationsResult:
    """Give `n` stations of the first dataset of the request, with the record `start` to `end` where given."""
    dataset = request.parameters[0].dataset
    df = _selection_of(n, start=start, end=end, unbounded=start is None).with_columns(
        pl.lit(dataset.resolution.name).alias("resolution"), pl.lit(dataset.name.lower()).alias("dataset")
    )
    if start is None:
        df = df.drop("start_timestamp", "end_timestamp", strict=False)
    return replace(_values_result_of_shape("long").stations, request=request, df=df)


# --- a forecast without a window (GH-4939) --------------------------------------------------------------------------

#: the forecast datasets of the registry and how far a run reaches, in hours, as their sources state it: the estimate
#: counts both ends of the run (a run of 240 hours has 241 hourly steps)
_HORIZON_HOURS = {
    ("dwd", "mosmix", "hourly", "small"): 240,
    ("dwd", "mosmix", "hourly", "large"): 247,
    ("dwd", "mosmix", "hourly", "snow"): 48,
    ("dwd", "dmo", "hourly", "icon"): 78,
    ("dwd", "dmo", "hourly", "icon_eu"): 78,
    ("dwd", "swsmos", "hourly", "data"): 167,
    ("dwd", "uvi", "daily", "data"): 48,
    ("dwd", "pollen", "daily", "data"): 48,
}


def _forecast_datasets() -> dict[tuple[str, str, str, str], tuple[type[TimeseriesRequest], Any]]:
    found = {}
    for provider in Wetterdienst.get_provider_names():
        for network in Wetterdienst.get_network_names(provider):
            try:
                request_class = Wetterdienst.resolve(provider, network)
            except Exception:  # noqa: BLE001, S112 (a standalone network has no request)
                continue
            for resolution in request_class.metadata:
                for dataset in resolution.datasets:
                    if set(dataset.periods) == {Period.FUTURE}:
                        found[provider, network, resolution.name, dataset.name] = (request_class, dataset)
    return found


def test_every_forecast_dataset_of_the_registry_states_its_horizon() -> None:
    """A new network of forecasts fails here until its horizon is looked up: the default would only overestimate."""
    found = _forecast_datasets()

    assert set(found) == set(_HORIZON_HOURS)
    for key, (request_class, dataset) in found.items():
        request = request_class.__new__(request_class)
        hours = _HORIZON_HOURS[key]
        assert request._forecast_horizon_of(dataset) == dt.timedelta(hours=hours)  # noqa: SLF001


@pytest.mark.parametrize(
    ("request_class", "parameters", "kwargs", "hours"),
    [
        (DwdMosmixRequest, "hourly/large", {}, 247),
        (DwdMosmixRequest, "hourly/small", {}, 240),
        (DwdMosmixRequest, "hourly/snow", {}, 48),
        (DwdDmoRequest, "hourly/icon", {}, 78),
        (DwdDmoRequest, "hourly/icon", {"lead_time": "long"}, 90),
        (DwdDmoRequest, "hourly/icon_eu", {}, 78),
        (DwdSwsmosRequest, "hourly/data", {}, 167),
    ],
)
def test_an_hourly_forecast_without_a_window_is_the_steps_of_its_run(
    request_class: type[TimeseriesRequest], parameters: str, kwargs: dict[str, Any], hours: int
) -> None:
    """Steps (both ends) times the parameters times the stations: 100 stations of MOSMIX-L are over 2 million rows."""
    request = request_class(parameters=parameters, **kwargs)
    stations = _stations_of(request, 100)

    rows = estimate_rows(stations)

    assert rows == (hours + 1) * len(request.parameters) * 100


@pytest.mark.parametrize("request_class", [DwdUviRequest, DwdPollenRequest])
def test_a_daily_forecast_without_a_window_is_today_and_two_days(request_class: type[TimeseriesRequest]) -> None:
    """UV index and pollen: three days (today, tomorrow, the day after) for each parameter."""
    request = request_class(parameters="daily/data")

    assert estimate_rows(_stations_of(request, 5)) == 3 * len(request.parameters) * 5


def test_a_hundred_stations_of_mosmix_large_are_refused_by_the_rows_limit_and_held_by_the_budget() -> None:
    """The issue's request: 100 stations of every parameter of `hourly/large` passed both with no rows (GH-4939)."""
    stations = _stations_of(DwdMosmixRequest(parameters="hourly/large"), 100)
    limits = limits_of(Settings())

    rows = estimate_rows(stations)

    assert rows > 2_000_000
    with pytest.raises(ProblemError) as error:
        check_rows(rows, limits, streamed=False)
    assert error.value.status_code == 400
    # a stream reads one station at a time: the largest station is what it holds, and is no longer 0
    assert restapi._rows_held(  # noqa: SLF001
        stations, limits, one_body=False, chooses=False, first=None, max_rows=None
    ) == 248 * len(stations.request.parameters)


def test_a_forecast_with_a_window_is_counted_from_the_window_as_before() -> None:
    """A window names the steps asked for, a day of hourly steps is 25 with both ends."""
    window = {"start": dt.datetime(2026, 12, 22, tzinfo=_UTC), "end": dt.datetime(2026, 12, 23, tzinfo=_UTC)}
    request = DwdMosmixRequest(parameters="hourly/large/temperature_air_2m", **window)

    assert estimate_rows(_stations_of(request, 3)) == 3 * 25


def test_a_forecast_dataset_that_reads_a_record_is_not_read_as_a_run() -> None:
    """Only a dataset of `future` periods alone is a run: the others keep the record or the window they have."""
    request = DwdObservationRequest(parameters="daily/climate_summary/temperature_air_mean_2m", periods="recent")
    stations = _stations_of(
        request, 1, start=dt.datetime(1934, 1, 1, tzinfo=_UTC), end=dt.datetime(2026, 10, 20, tzinfo=_UTC)
    )

    assert estimate_rows(stations) == count_readings(
        request.parameters[0].dataset.resolution.value,
        dt.datetime(2026, 10, 20, tzinfo=_UTC) - dt.timedelta(days=731),
        dt.datetime(2026, 10, 20, tzinfo=_UTC),
    )


# --- the rows a provider reads whole (GH-4946) ----------------------------------------------------------------------

#: a station that still reports: one that closed has no `recent` release some years later
_TODAY = dt.datetime.now(_UTC).replace(hour=0, minute=0, second=0, microsecond=0)
_RECORD = {"start": dt.datetime(1936, 1, 1, tzinfo=_UTC), "end": _TODAY}


def _week_of(parameters: str, year: int, **kwargs: Any) -> StationsResult:  # noqa: ANN401
    request = DwdObservationRequest(
        parameters=parameters,
        start=dt.datetime(year, 6, 1, tzinfo=_UTC),
        end=dt.datetime(year, 6, 7, tzinfo=_UTC),
        **kwargs,
    )
    return _stations_of(request, 1, **_RECORD)


def _cells(dataset_parameters: int, start: dt.datetime, end: dt.datetime, resolution: Any) -> int:  # noqa: ANN401
    return math.ceil(count_readings(resolution, start, end) * dataset_parameters * READ_CELL_WEIGHT)


def test_a_week_of_one_parameter_of_a_long_record_reads_the_record_it_is_in() -> None:
    """The station's `historical` file is counted whole: 7 rows returned, the record of the file read (GH-4946)."""
    stations = _week_of("daily/climate_summary/temperature_air_mean_2m", 2000)
    dataset = stations.request.parameters[0].dataset

    assert estimate_rows(stations) == 7
    assert estimate_rows(stations, held=True) == 7
    assert estimate_largest_station_rows_read(stations) == _cells(
        len(dataset.parameters), _RECORD["start"], _RECORD["end"], dataset.resolution.value
    )


def test_the_recent_release_is_read_for_a_window_that_only_it_holds() -> None:
    """A week of this year reads the `recent` archive, which holds about 500 days: the span of the estimate."""
    # the period is named: which one a window of fixed dates reaches changes with the clock
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m",
        periods="recent",
        start=dt.datetime(2026, 12, 1, tzinfo=_UTC),
        end=dt.datetime(2026, 12, 7, tzinfo=_UTC),
    )
    assert request.periods == {Period.RECENT}
    stations = _stations_of(request, 1, **_RECORD)
    dataset = request.parameters[0].dataset

    read = estimate_largest_station_rows_read(stations)

    assert read == _cells(
        len(dataset.parameters), _RECORD["end"] - dt.timedelta(days=731), _RECORD["end"], dataset.resolution.value
    )
    assert read <= uncounted_rows(500_000) * 2
    assert estimate_rows(stations) == 7


@pytest.mark.parametrize(
    ("parameters", "year", "begin", "finish", "columns", "index"),
    [
        # a decade of 10 minute readings: the archive 2000-2009 and a day of margin on each side
        (
            "10_minutes/temperature_air/temperature_air_2m",
            2005,
            dt.datetime(1999, 12, 31, tzinfo=_UTC),
            dt.datetime(2010, 1, 2, tzinfo=_UTC),
            6,
            0,
        ),
        # a month of 1 minute readings: four columns of readings (the quality is none) and the index of every archive
        (
            "1_minute/precipitation/precipitation_amount",
            2015,
            dt.datetime(2015, 5, 31, tzinfo=_UTC),
            dt.datetime(2015, 7, 2, tzinfo=_UTC),
            4,
            175_000,
        ),
    ],
)
def test_a_high_resolution_reads_the_archives_that_overlap_the_window(
    parameters: str, year: int, begin: dt.datetime, finish: dt.datetime, columns: int, index: int
) -> None:
    """DWD cuts these into archives of a decade (10 minutes) or a month (1 and 5): the window's archives are read."""
    stations = _week_of(parameters, year)
    dataset = stations.request.parameters[0].dataset

    assert estimate_largest_station_rows_read(stations) == index + _cells(
        columns, begin, finish, dataset.resolution.value
    )


def test_a_window_over_two_archives_reads_both() -> None:
    """The first week of 2010 is in the archives 2000-2009 and 2010-2019."""
    request = DwdObservationRequest(
        parameters="10_minutes/temperature_air/temperature_air_2m",
        start=dt.datetime(2009, 12, 28, tzinfo=_UTC),
        end=dt.datetime(2010, 1, 3, tzinfo=_UTC),
    )
    dataset = request.parameters[0].dataset

    assert estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD)) == _cells(
        len(dataset.parameters),
        dt.datetime(1999, 12, 31, tzinfo=_UTC),
        dt.datetime(2020, 1, 2, tzinfo=_UTC),
        dataset.resolution.value,
    )


def test_a_station_whose_record_is_not_published_is_read_from_the_start_its_dataset_assumes() -> None:
    """The record is counted as the rows returned count it: from 1950 where the station publishes none."""
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m",
        start=dt.datetime(2000, 6, 1, tzinfo=_UTC),
        end=dt.datetime(2000, 6, 7, tzinfo=_UTC),
    )
    dataset = request.parameters[0].dataset
    stations = _stations_of(request, 1)
    stations = replace(
        stations,
        df=stations.df.with_columns(
            pl.lit(dt.datetime(2026, 12, 21, tzinfo=_UTC), pl.Datetime("us", "UTC")).alias("end_timestamp"),
            pl.lit(None, pl.Datetime("us", "UTC")).alias("start_timestamp"),
        ),
    )

    assert estimate_largest_station_rows_read(stations) == _cells(
        len(dataset.parameters),
        dt.datetime(1950, 1, 1, tzinfo=_UTC),
        dt.datetime(2026, 12, 21, tzinfo=_UTC),
        dataset.resolution.value,
    )


def test_a_provider_that_reads_no_whole_file_reads_no_more_than_it_returns() -> None:
    """MOSMIX reads a run, not a file of a record: nothing is read beyond the rows returned."""
    request = DwdMosmixRequest(parameters="hourly/large")

    assert request._reads_whole_files is False  # noqa: SLF001
    assert estimate_largest_station_rows_read(_stations_of(request, 4)) == 0


def test_the_budget_reserves_the_larger_of_the_rows_returned_and_read() -> None:
    """A week is counted by its file and a whole record by its rows, in every shape of the request."""
    limits = limits_of(Settings())
    week = _week_of("daily/climate_summary/temperature_air_mean_2m", 2000)
    whole = _stations_of(DwdObservationRequest(parameters="daily/climate_summary", periods="historical"), 1, **_RECORD)
    read = estimate_largest_station_rows_read(week)

    for chooses in (False, True):
        for one_body in (False, True):
            held = restapi._rows_held(  # noqa: SLF001
                week, limits, one_body=one_body, chooses=chooses, first=None, max_rows=None
            )
            assert held == read
    # the rows a whole record returns are far more than its file holds
    assert estimate_rows(whole, held=True) > estimate_largest_station_rows_read(whole)
    assert restapi._rows_held(  # noqa: SLF001
        whole, limits, one_body=True, chooses=False, first=None, max_rows=None
    ) == estimate_rows(whole, held=True)


def test_the_rows_limit_stays_on_the_rows_returned() -> None:
    """No request is refused for what it reads: a week of a decade file passes a limit that holds its own rows."""
    week = _week_of("10_minutes/temperature_air/temperature_air_2m", 2005)
    rows = estimate_rows(week)
    limits = limits_of(Settings()).model_copy(update={"max_rows": rows, "max_stream_rows": rows})

    assert estimate_largest_station_rows_read(week) > 100 * rows
    check_rows(rows, limits, streamed=False)
    with pytest.raises(ProblemError):
        check_rows(rows + 1, limits, streamed=False)


def test_a_request_that_reads_a_small_file_is_not_counted_and_a_long_record_is() -> None:
    """The threshold of the uncounted is on what is read: a week of the recent release never waits, a record may."""
    limits = limits_of(Settings())
    budget = RowBudget()

    def reserved(stations: StationsResult) -> int:
        ticket = RowTicket(budget, None)
        ticket.reserve(
            restapi._rows_held(stations, limits, one_body=True, chooses=False, first=None, max_rows=None),  # noqa: SLF001
            limits,
        )
        return ticket.held

    recent = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m",
        periods="recent",
        start=dt.datetime(2026, 12, 1, tzinfo=_UTC),
        end=dt.datetime(2026, 12, 7, tzinfo=_UTC),
    )
    assert reserved(_stations_of(recent, 1, **_RECORD)) == 0
    assert reserved(_week_of("daily/climate_summary/temperature_air_mean_2m", 2000)) > 0
    assert Period.HISTORICAL in _week_of("daily/climate_summary", 2000).request.periods


@pytest.mark.parametrize(
    "parameters",
    ["1_minute/precipitation/precipitation_amount", "5_minutes/precipitation/precipitation_amount"],
)
def test_a_window_over_historical_and_recent_reads_the_recent_archive_too(parameters: str) -> None:
    """The cut `historical` archives of the window, and the whole `recent` one beside them."""
    window = {"start": dt.datetime(2025, 10, 1, tzinfo=_UTC), "end": dt.datetime(2025, 10, 7, tzinfo=_UTC)}

    def read(periods: str | list[str]) -> int:
        request = DwdObservationRequest(parameters=parameters, periods=periods, **window)
        return estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD))

    assert read(["historical", "recent"]) >= read("historical") + read("recent") - 1
    # the index of the `historical` archives is counted with them (GH-5004)
    assert read("recent") > 5 * (read("historical") - 175_000)


@pytest.mark.parametrize(
    "parameters", ["10_minutes/temperature_air/temperature_air_2m", "1_minute/precipitation/precipitation_amount"]
)
@pytest.mark.parametrize(
    ("start", "end"),
    [((1, 1, 1), (2026, 1, 1)), ((2020, 1, 1), (9998, 12, 31)), ((1, 1, 1), (1, 12, 31))],
)
def test_a_window_of_any_year_is_estimated(parameters: str, start: tuple, end: tuple) -> None:
    """The bounds of the archives are those of the window within the record: no year overflows."""
    request = DwdObservationRequest(
        parameters=parameters,
        periods="historical",
        start=dt.datetime(*start, tzinfo=_UTC),
        end=dt.datetime(*end, tzinfo=_UTC),
    )

    assert estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD)) >= 0


def test_an_urban_dataset_of_10_minutes_is_one_archive_of_the_whole_record() -> None:
    """DWD does not cut `climate_urban` by decade."""
    parameters = "10_minutes/urban_temperature_air"

    read = estimate_largest_station_rows_read(_week_of(parameters, 2019))

    dataset = DwdObservationRequest(parameters=parameters).parameters[0].dataset
    assert read == _cells(len(dataset.parameters), _RECORD["start"], _RECORD["end"], dataset.resolution.value)


def test_a_dataset_without_a_requested_period_is_read_from_its_newest_release(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window that only `now` holds reads `recent` of a daily dataset, not its whole record (GH-4976)."""
    request = DwdObservationRequest(
        parameters=["daily/climate_summary/temperature_air_mean_2m"],
        start=dt.datetime(2000, 1, 1, tzinfo=_UTC),
        end=dt.datetime(2000, 1, 7, tzinfo=_UTC),
    )
    monkeypatch.setattr(request, "periods", {Period.NOW})
    dataset = request.parameters[0].dataset

    assert estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD)) == _cells(
        len(dataset.parameters), _RECORD["end"] - dt.timedelta(days=731), _RECORD["end"], dataset.resolution.value
    )


@pytest.mark.parametrize("parameters", ["hourly/temperature_air", "10_minutes/temperature_air"])
def test_a_station_whose_record_ends_before_the_window_still_reads_a_file(parameters: str) -> None:
    """A station named by id is read whatever its record says."""
    request = DwdObservationRequest(
        parameters=parameters,
        periods="historical",
        start=dt.datetime(1995, 6, 1, tzinfo=_UTC),
        end=dt.datetime(1995, 6, 7, tzinfo=_UTC),
    )
    closed = _stations_of(
        request, 1, start=dt.datetime(1936, 1, 1, tzinfo=_UTC), end=dt.datetime(1990, 1, 1, tzinfo=_UTC)
    )

    closed = replace(closed, _stations_filter=StationsFilter.BY_STATION_ID)

    assert estimate_largest_station_rows_read(closed) > 0


def test_a_dataset_with_one_file_for_every_period_is_counted_once_for_each_read() -> None:
    """The solar data have no `recent` release: the same file is parsed for `historical` and for `recent`."""

    def read(periods: list[str]) -> int:
        request = DwdObservationRequest(parameters="hourly/solar", periods=periods)
        return estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD))

    assert read(["historical", "recent"]) >= 2 * read(["historical"]) - 1


def test_a_subdaily_file_is_counted() -> None:
    """`subdaily` names no interval, so its rows returned are uncounted, but its file is held."""
    assert estimate_largest_station_rows_read(_week_of("subdaily/moisture", 2000)) > 10_000


def test_a_window_at_the_end_of_a_decade_reads_both_archives() -> None:
    """The archive of 2000 begins at 22:00 UTC of the last day of 1999."""
    request = DwdObservationRequest(
        parameters="10_minutes/temperature_air/temperature_air_2m",
        start=dt.datetime(1999, 12, 25, tzinfo=_UTC),
        end=dt.datetime(1999, 12, 31, 23, tzinfo=_UTC),
    )
    dataset = request.parameters[0].dataset

    assert estimate_largest_station_rows_read(_stations_of(request, 1, **_RECORD)) == _cells(
        len(dataset.parameters),
        dt.datetime(1989, 12, 31, tzinfo=_UTC),
        dt.datetime(2010, 1, 2, tzinfo=_UTC),
        dataset.resolution.value,
    )


@pytest.mark.parametrize("selection", [StationsFilter.BY_NAME, StationsFilter.BY_RANK])
def test_a_station_that_began_after_the_window_reads_no_file(selection: StationsFilter) -> None:
    """The walk skips it, so nothing is reserved."""
    request = DwdObservationRequest(
        parameters="hourly/solar",
        periods="historical",
        start=dt.datetime(1950, 6, 1, tzinfo=_UTC),
        end=dt.datetime(1950, 6, 7, tzinfo=_UTC),
    )
    stations = _stations_of(request, 1, start=dt.datetime(1990, 1, 1, tzinfo=_UTC), end=_RECORD["end"])

    assert estimate_largest_station_rows_read(replace(stations, _stations_filter=selection, _rank=1)) == 0


@pytest.mark.parametrize(
    "parameters", ["1_minute/precipitation/precipitation_amount", "10_minutes/temperature_air/temperature_air_2m"]
)
def test_a_station_closed_long_ago_has_no_recent_file(parameters: str) -> None:
    """Named by id it is read all the same, and finds no `recent` archive to parse."""
    request = DwdObservationRequest(parameters=parameters, periods="recent")
    closed = _stations_of(
        request, 1, start=dt.datetime(1995, 1, 1, tzinfo=_UTC), end=dt.datetime(2010, 1, 1, tzinfo=_UTC)
    )

    assert estimate_largest_station_rows_read(replace(closed, _stations_filter=StationsFilter.BY_STATION_ID)) == 0


#: the end of the record the cases below were measured with, 2026-12-23, so that they do not move with the clock
_MEASURED_ON = dt.datetime(2026, 12, 23, tzinfo=_UTC)


def _read_as_measured(parameters: str, first: dt.datetime, periods: str, record_start: dt.datetime) -> int:
    """Estimate what a week from `first` reads, for a station whose record ends when the sizes were measured."""
    request = DwdObservationRequest(
        parameters=parameters, periods=periods, start=first, end=first + dt.timedelta(days=6)
    )
    return estimate_largest_station_rows_read(_stations_of(request, 1, start=record_start, end=_MEASURED_ON))


@pytest.mark.parametrize(
    ("resolution", "record_start", "first", "periods", "measured_mb"),
    [
        # a current week of station 01975 reads the `recent` archive, from 2023
        ("5_minutes", dt.datetime(2008, 4, 29, tzinfo=_UTC), dt.datetime(2026, 12, 10, tzinfo=_UTC), "recent", 160),
        ("1_minute", dt.datetime(2008, 4, 29, tzinfo=_UTC), dt.datetime(2026, 12, 10, tzinfo=_UTC), "recent", 823),
        # a month of 2020 reads one small archive, and the index of every one
        ("5_minutes", dt.datetime(2008, 4, 29, tzinfo=_UTC), dt.datetime(2020, 6, 1, tzinfo=_UTC), "historical", 145),
        ("1_minute", dt.datetime(2008, 4, 29, tzinfo=_UTC), dt.datetime(2020, 6, 1, tzinfo=_UTC), "historical", 100),
        # station 19912, which began in June 2026
        ("5_minutes", dt.datetime(2026, 6, 24, tzinfo=_UTC), dt.datetime(2026, 12, 10, tzinfo=_UTC), "recent", 16),
        ("1_minute", dt.datetime(2026, 6, 24, tzinfo=_UTC), dt.datetime(2026, 12, 10, tzinfo=_UTC), "recent", 63),
    ],
)
def test_the_estimate_of_1_and_5_minute_data_covers_what_was_measured(
    resolution: str, record_start: dt.datetime, first: dt.datetime, periods: str, measured_mb: int
) -> None:
    """At least a fifth over the memory each request added beside others (GH-5004), a row being about 1 KB.

    The current 5 minute week added 125 to 176 MB: 160 here, the highest of a quiet machine; 176 leaves a seventh.
    """
    read = _read_as_measured(f"{resolution}/precipitation/precipitation_amount", first, periods, record_start)

    assert read >= 1.2 * measured_mb * 1_000


def test_two_current_5_minute_requests_are_served_side_by_side() -> None:
    """A week of the current 5 minute data takes under half of the default budget, so it is not served alone."""
    read = _read_as_measured(
        "5_minutes/precipitation/precipitation_amount",
        dt.datetime(2026, 12, 10, tzinfo=_UTC),
        "recent",
        dt.datetime(2008, 4, 29, tzinfo=_UTC),
    )

    assert 2 * read <= RESTAPI_MAX_ROWS_IN_FLIGHT


def test_the_row_limit_still_reads_the_recent_release_of_1_minute_data_as_eight_years() -> None:
    """The measured begin of the release is for what is read, not for the rows returned without a window."""
    request = DwdObservationRequest(parameters="1_minute/precipitation/precipitation_amount", periods="recent")
    stations = _stations_of(request, 1, start=dt.datetime(2008, 4, 29, tzinfo=_UTC), end=_MEASURED_ON)

    assert estimate_rows(stations) > 8 * 365 * 1440


@pytest.mark.parametrize("periods", [None, "historical"])
@pytest.mark.parametrize("resolution", ["1_minute", "5_minutes"])
def test_the_index_of_the_archives_is_counted_without_a_window(resolution: str, periods: str | None) -> None:
    """A request with no `timestamp` finds the monthly archives too, whatever little its station holds (GH-5004)."""
    request = DwdObservationRequest(parameters=f"{resolution}/precipitation/precipitation_amount", periods=periods)
    stations = _stations_of(
        request, 1, start=dt.datetime(2015, 6, 1, tzinfo=_UTC), end=dt.datetime(2015, 7, 1, tzinfo=_UTC)
    )

    assert estimate_largest_station_rows_read(stations) >= 175_000


def test_the_whole_5_minute_dataset_counts_more_than_one_of_its_parameters() -> None:
    """Every parameter requested is shaped over the whole file: 266 MB a request beside others (GH-5004)."""
    record_start = dt.datetime(2008, 4, 29, tzinfo=_UTC)
    first = dt.datetime(2026, 12, 10, tzinfo=_UTC)

    one = _read_as_measured("5_minutes/precipitation/precipitation_amount", first, "recent", record_start)
    whole = _read_as_measured("5_minutes/precipitation", first, "recent", record_start)

    assert whole >= 1.2 * 266 * 1_000
    assert whole > one


# --- a ranked walk reads past a station without data (GH-5002) ------------------------------------------------------


def _ranked(records: list[tuple[dt.datetime, dt.datetime]], rank: int, window: tuple[int, int]) -> StationsResult:
    """Give stations by distance with these records, for a window of the years `window` of daily temperature."""
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m",
        start=dt.datetime(window[0], 1, 1, tzinfo=_UTC),
        end=dt.datetime(window[1], 12, 31, tzinfo=_UTC),
    )
    stations = _stations_of(request, len(records), **_RECORD)
    df = stations.df.with_columns(
        pl.Series("start_timestamp", [start for start, _ in records], dtype=stations.df.schema["start_timestamp"]),
        pl.Series("end_timestamp", [end for _, end in records], dtype=stations.df.schema["end_timestamp"]),
    )
    return replace(stations, df=df, _stations_filter=StationsFilter.BY_RANK, _rank=rank)


_CLOSED = (dt.datetime(1937, 1, 1, tzinfo=_UTC), dt.datetime(1986, 6, 30, tzinfo=_UTC))
_OPEN = (dt.datetime(1950, 1, 1, tzinfo=_UTC), dt.datetime(2026, 1, 1, tzinfo=_UTC))
_YOUNG = (dt.datetime(2020, 1, 1, tzinfo=_UTC), dt.datetime(2026, 1, 1, tzinfo=_UTC))


@pytest.mark.parametrize(
    ("records", "rank", "years", "counted"),
    [
        # the nearest closed before the window: the next one is read and counted
        ([_CLOSED, _OPEN, _OPEN], 1, (2000, 2000), 366),
        # the nearest began after it, which the walk skips
        ([_YOUNG, _OPEN, _OPEN], 1, (2000, 2000), 366),
        # two places, of which the closed station takes none
        ([_OPEN, _CLOSED, _OPEN, _OPEN], 2, (2000, 2000), 2 * 366),
        # fewer stations with data than places
        ([_CLOSED, _OPEN], 2, (2000, 2000), 366),
        # none
        ([_CLOSED, _CLOSED], 1, (2000, 2000), 0),
        # a window every station has a record in: the first `rank`
        ([_OPEN, _OPEN, _OPEN], 2, (2000, 2000), 2 * 366),
    ],
)
def test_the_rows_of_a_rank_are_those_of_the_stations_its_walk_reads(
    records: list[tuple[dt.datetime, dt.datetime]], rank: int, years: tuple[int, int], counted: int
) -> None:
    """Count the stations up to the `rank`-th with a record in the window, each by what it can return."""
    assert estimate_rows(_ranked(records, rank, years)) == counted


def test_the_files_of_a_station_past_the_rank_are_counted() -> None:
    """The station the walk reads for the closed one has the longer record, and so the larger file."""
    stations = _ranked([_CLOSED, _OPEN], 1, (2000, 2000))
    dataset = stations.request.parameters[0].dataset

    assert estimate_largest_station_rows_read(stations) == _cells(
        len(dataset.parameters), _OPEN[0], _OPEN[1], dataset.resolution.value
    )


_JUST_CLOSED = (dt.datetime(1950, 1, 1, tzinfo=_UTC), dt.datetime(1999, 12, 31, tzinfo=_UTC))


def test_a_station_that_closed_just_before_the_window_takes_no_place() -> None:
    """A listing keeps it for two days, but the rows are counted to its end: the next station is the one counted."""
    assert estimate_rows(_ranked([_JUST_CLOSED, _OPEN], 1, (2000, 2000))) == 366


def test_a_station_whose_list_end_lags_takes_a_place() -> None:
    """A list that ends yesterday is of a station that still reports: a window of today counts no station past it."""
    now = dt.datetime.now(dt.UTC)
    lagging = (_OPEN[0], now - dt.timedelta(days=1))
    stations = _ranked([lagging, _OPEN], 1, (2000, 2000))
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m", start=now, end=now + dt.timedelta(days=1)
    )

    today = replace(stations, request=request)

    assert _station_ids_read(today, today.df).len() == 1


def test_without_a_window_a_station_closed_before_the_release_takes_no_place() -> None:
    """`periods=recent` has no file of it: the walk reads the next one, and only that one returns rows."""
    request = DwdObservationRequest(parameters="daily/climate_summary/temperature_air_mean_2m", periods="recent")
    open_ = (_OPEN[0], dt.datetime.now(_UTC).replace(hour=0, minute=0, second=0, microsecond=0))
    stations = replace(_ranked([_CLOSED, _CLOSED, open_], 1, (2000, 2000)), request=request)
    alone = replace(_ranked([open_], 1, (2000, 2000)), request=request)

    assert _station_ids_read(stations, stations.df).len() == 3
    assert estimate_rows(stations) == estimate_rows(alone) > 0


def test_a_station_with_several_datasets_does_not_cut_the_walk_short() -> None:
    """The first row of a station that has a record may come after another station's in the list."""
    stations = _ranked([_CLOSED, _OPEN, _OPEN], 2, (2000, 2000))
    df = stations.df.with_columns(pl.Series("station_id", ["x", "y", "x"]))

    assert _station_ids_read(stations, df).to_list() == ["x", "y"]


# --- the end a station list states lags the data of a station that still reports (GH-5149) --------------------------


def _reporting(
    resolution: str, parameters: str, record_end: dt.datetime, window: tuple[dt.datetime, dt.datetime]
) -> StationsResult:
    """Give one DWD station with a record from 2000 to `record_end`, asked for the window."""
    request = DwdObservationRequest(parameters=f"{resolution}/{parameters}", start=window[0], end=window[1])
    return _stations_of(request, 1, start=dt.datetime(2000, 1, 1, tzinfo=_UTC), end=record_end)


@pytest.mark.parametrize("lag_days", [0, 1, 6])
def test_a_window_past_a_lagging_list_end_is_counted_to_now(lag_days: int) -> None:
    """A list that ends today or some days ago is of a station that still reports: the days past it are counted."""
    window = (_TODAY - dt.timedelta(days=9), _TODAY - dt.timedelta(microseconds=1))
    stations = _reporting("10_minutes", "temperature_air", _TODAY - dt.timedelta(days=lag_days), window)

    assert estimate_rows(stations) == 9 * 144 * len(stations.parameters)


def test_a_window_wholly_after_a_lagging_list_end_is_not_counted_as_empty() -> None:
    """The list ends three days ago and the window is yesterday: it was estimated at 0."""
    window = (_TODAY - dt.timedelta(days=1), _TODAY - dt.timedelta(microseconds=1))
    stations = _reporting("10_minutes", "temperature_air", _TODAY - dt.timedelta(days=3), window)

    assert estimate_rows(stations) == 144 * len(stations.parameters)


def test_the_rows_of_a_station_that_still_reports_are_not_counted_past_now() -> None:
    """A window that reaches years ahead holds no reading there."""
    window = (_TODAY, _TODAY + dt.timedelta(days=3650))
    stations = _reporting("hourly", "temperature_air", _TODAY, window)

    assert 0 < estimate_rows(stations) <= 25 * len(stations.parameters)


def test_the_day_a_station_list_ends_on_is_counted_whole() -> None:
    """An end at midnight is a date: the station that closed on it has readings all day."""
    day = dt.datetime(2020, 3, 1, tzinfo=_UTC)
    stations = _reporting("hourly", "temperature_air", day, (day, day.replace(hour=23)))

    assert estimate_rows(stations) == 24 * len(stations.parameters)


def test_a_station_that_closed_longer_ago_than_the_lag_is_counted_to_its_end() -> None:
    """Nothing is added for a station that closed: a window past its end holds no row."""
    window = (_TODAY - dt.timedelta(days=20), _TODAY)
    stations = _reporting("hourly", "temperature_air", _TODAY - dt.timedelta(days=30), window)

    assert estimate_rows(stations) == 0


@pytest.mark.parametrize(
    ("resolution", "end", "counted"),
    [
        ("10_minutes", dt.datetime(2026, 12, 21, tzinfo=_UTC), dt.datetime(2026, 12, 28, 12, tzinfo=_UTC)),
        (
            "10_minutes",
            dt.datetime(2026, 12, 20, tzinfo=_UTC),
            dt.datetime(2026, 12, 20, 23, 59, 59, 999999, tzinfo=_UTC),
        ),
        # an end with a time of day is that instant
        ("hourly", dt.datetime(2026, 1, 1, 5, tzinfo=_UTC), dt.datetime(2026, 1, 1, 5, tzinfo=_UTC)),
        ("monthly", dt.datetime(2026, 11, 30, tzinfo=_UTC), dt.datetime(2026, 12, 28, 12, tzinfo=_UTC)),
        ("monthly", dt.datetime(2026, 9, 30, tzinfo=_UTC), dt.datetime(2026, 9, 30, 23, 59, 59, 999999, tzinfo=_UTC)),
        ("annual", dt.datetime(2025, 12, 31, tzinfo=_UTC), dt.datetime(2026, 12, 28, 12, tzinfo=_UTC)),
        ("annual", dt.datetime(2023, 12, 31, tzinfo=_UTC), dt.datetime(2023, 12, 31, 23, 59, 59, 999999, tzinfo=_UTC)),
        ("daily", None, None),
    ],
)
def test_the_end_rows_are_counted_to(resolution: str, end: dt.datetime | None, counted: dt.datetime | None) -> None:
    """By resolution: now within the lag of it, else the end, a date to the end of its day."""
    df = pl.DataFrame(
        {"end_timestamp": [end], "resolution": [resolution]},
        schema={"end_timestamp": pl.Datetime("us", "UTC"), "resolution": pl.String},
    )

    assert df.select(counted_end(dt.datetime(2026, 12, 28, 12, tzinfo=_UTC))).item() == counted


def test_the_files_of_the_station_past_one_that_may_have_closed_are_counted() -> None:
    """A list that ended five days ago takes the place of a rank, but the station may be closed: the next is read."""
    recent = (_TODAY - dt.timedelta(days=300), _TODAY - dt.timedelta(days=5))
    window = (_TODAY - dt.timedelta(days=1), _TODAY)
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_mean_2m", start=window[0], end=window[1]
    )
    reporting = (_OPEN[0], _TODAY)
    longer = (dt.datetime(1890, 1, 1, tzinfo=_UTC), _TODAY)
    stations = replace(_ranked([recent, reporting, longer], 1, (2000, 2000)), request=request)
    second_alone = replace(_ranked([reporting], 1, (2000, 2000)), request=request)

    # the walk the list ends give reads on to the second station and stops there
    assert _station_ids_read(stations, stations.df, by_list_end=True).len() == 2
    assert estimate_largest_station_rows_read(stations) == estimate_largest_station_rows_read(second_alone) > 0
    assert estimate_rows(stations) == 2


@pytest.mark.parametrize("local_date", [True, False], ids=["date", "instant"])
@pytest.mark.parametrize(
    ("request_class", "parameters", "end", "window"),
    [
        # the last local day of a station in Eastern Standard Time, and of one in Pacific Standard Time
        (
            EcccObservationRequest,
            "hourly/data",
            dt.datetime(2013, 6, 11, 5, tzinfo=_UTC),
            (dt.datetime(2013, 6, 11, 6, tzinfo=_UTC), dt.datetime(2013, 6, 12, 4, tzinfo=_UTC)),
        ),
        (
            NrcsSnotelRequest,
            "hourly/snowpack",
            dt.datetime(2013, 6, 11, 8, tzinfo=_UTC),
            (dt.datetime(2013, 6, 11, 9, tzinfo=_UTC), dt.datetime(2013, 6, 12, 7, tzinfo=_UTC)),
        ),
    ],
    ids=["eccc", "snotel"],
)
def test_the_last_local_day_of_a_closed_station_is_counted(
    request_class: type[TimeseriesRequest],
    parameters: str,
    end: dt.datetime,
    window: tuple[dt.datetime, dt.datetime],
    local_date: bool,  # noqa: FBT001
) -> None:
    """A list that writes a local date ends where the last day begins, and the day holds readings (GH-5231)."""
    request = request_class(parameters=parameters, start=window[0], end=window[1])
    stations = _stations_of(request, 1, start=dt.datetime(2000, 1, 1, tzinfo=_UTC), end=end)
    if local_date:
        request._local_date_ends = frozenset({local_date_end_key(stations.df["station_id"].item(), end)})  # noqa: SLF001

    assert estimate_rows(stations) == (23 * len(stations.parameters) if local_date else 0)


def test_a_day_of_a_daily_list_of_local_dates_is_not_counted_twice() -> None:
    """A daily reading is stamped at midnight UTC of its date, so the end of the list already holds it (GH-5231)."""
    end = dt.datetime(2013, 6, 11, 8, tzinfo=_UTC)
    window = (dt.datetime(2013, 6, 12, tzinfo=_UTC), dt.datetime(2013, 6, 20, tzinfo=_UTC))
    request = NrcsSnotelRequest(parameters="daily/snowpack", start=window[0], end=window[1])
    stations = _stations_of(request, 1, start=dt.datetime(2000, 1, 1, tzinfo=_UTC), end=end)
    request._local_date_ends = frozenset({local_date_end_key(stations.df["station_id"].item(), end)})  # noqa: SLF001

    assert estimate_rows(stations) == 0
