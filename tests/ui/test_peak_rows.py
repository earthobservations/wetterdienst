# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What the rows budget reserves where a provider's reader holds more than the rows returned (GH-4997, GH-4998).

Offline: stations are stood in for by a selection of the stub with the request of the provider.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from dataclasses import replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from tests.provider.hungaromet.observation import fixtures
from tests.provider.hungaromet.observation.test_api import _serve_hourly, _values
from tests.provider.meteoswiss.observation import test_window as meteoswiss
from tests.ui.test_rows_estimate import _stations_of
from wetterdienst.metadata.period import Period
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.dwd.derived import DwdDerivedRequest
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.phenology import DwdPhenologyRequest
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest
from wetterdienst.provider.hungaromet.observation import api as hungaromet_api
from wetterdienst.provider.imgw.meteorology import ImgwMeteorologyRequest
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationRequest
from wetterdienst.provider.meteofrance.synop import MeteoFranceSynopRequest
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationRequest
from wetterdienst.provider.meteoswiss.observation import api as meteoswiss_api
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest
from wetterdienst.provider.noaa.ghcn import api as ghcn_api
from wetterdienst.provider.smhi.observation import SmhiObservationRequest
from wetterdienst.settings import RESTAPI_MAX_ROWS_IN_FLIGHT
from wetterdienst.ui import restapi
from wetterdienst.ui.limits import (
    estimate_largest_station_rows_read,
    estimate_point_rows_read,
    limits_of,
)
from wetterdienst.ui.row_budget import RowBudget, RowTicket, ticketed
from wetterdienst.util.row_claim import claim_rows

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


def _day(year: int, month: int = 1, day: int = 1) -> dt.datetime:
    return dt.datetime(year, month, day, tzinfo=_UTC)


def _read(
    api: type[TimeseriesRequest],
    parameters: list[tuple[str, ...]],
    *,
    since: int,
    window: tuple[int, int] = (2015, 2015),
    reporting: bool = False,
) -> int:
    """Estimate for stations whose record ends in 2025, or, `reporting`, that no list has closed."""
    request = api(parameters=parameters, start=_day(window[0], 6, 1), end=_day(window[1], 6, 2))
    stations = _stations_of(request, start=_day(since), end=_day(2025))
    if reporting:
        stations = replace(
            stations,
            df=stations.df.with_columns(pl.lit(None, stations.df.schema["end_timestamp"]).alias("end_timestamp")),
        )
    return estimate_largest_station_rows_read(stations)


@pytest.mark.parametrize(
    ("api", "parameters", "since", "low", "high"),
    [
        # the measured peaks over idle, in rows of about 1 KB, lie in or under these
        (NoaaGhcnRequest, [("hourly", "data", "temperature_air_2m")], 2005, 170_000, 180_000),
        (NoaaGhcnRequest, [("hourly", "data")], 1890, 420_000, 425_000),
        (NoaaGhcnRequest, [("daily", "data", "temperature_air_max_2m")], 1975, 195_000, 205_000),
        (SmhiObservationRequest, [("hourly", "data", "temperature_air_2m")], 1965, 310_000, 320_000),
        (ChmiObservationRequest, [("daily", "data")], 1925, 200_000, 300_000),
        (DwdDerivedRequest, [("hourly", "radiation_global")], 1980, 390_000, 410_000),
        (DwdSwsmosRequest, [("hourly", "data")], 2010, 240_000, 240_000),
        (MeteoFranceObservationRequest, [("hourly", "core")], 1990, 400_000, 400_000),
        (MeteoFranceObservationRequest, [("daily", "core")], 1990, 300_000, 300_000),
        (MeteoFranceSynopRequest, [("subdaily", "data")], 2000, 250_000, 250_000),
    ],
)
def test_a_large_read_is_counted_by_its_measured_peak(
    api: type[TimeseriesRequest], parameters: list[tuple[str, ...]], since: int, low: int, high: int
) -> None:
    """A day of a long record reserves what reading it holds, not the few rows returned."""
    assert low <= _read(api, parameters, since=since) <= high


@pytest.mark.parametrize(
    ("api", "parameters", "since"),
    [
        (NoaaGhcnRequest, [("hourly", "data", "temperature_air_2m")], 2016),
        (NoaaGhcnRequest, [("daily", "data", "temperature_air_max_2m")], 2005),
        (SmhiObservationRequest, [("daily", "data", "temperature_air_mean_2m")], 1900),
        # two rows a day, and no hourly series beside them
        (SmhiObservationRequest, [("hourly", "temperature_extreme", "temperature_air_min_2m_last_12h")], 1965),
        (ChmiObservationRequest, [("daily", "data", "temperature_air_mean_2m")], 1925),
        (MeteoswissObservationRequest, [("hourly", "data", "temperature_air_mean_2m")], 1980),
        # the second read, which only some parameters need, is claimed as it happens
        (HungaroMetObservationRequest, [("10_minutes", "data", "pressure_air_site")], 2005),
    ],
)
def test_a_read_under_about_100_mb_is_not_counted(
    api: type[TimeseriesRequest], parameters: list[tuple[str, ...]], since: int
) -> None:
    """What stays under 100,000 rows is left to the cap of requests."""
    assert _read(api, parameters, since=since) == 0


def test_meteoswiss_counts_the_decades_its_window_reads() -> None:
    """One decade and the year that runs for a day of 2015; three decades for a window over them; more for more."""
    one = [("10_minutes", "data", "temperature_air_2m")]
    decade = _read(MeteoswissObservationRequest, one, since=1980)
    assert 340_000 <= decade <= 400_000
    assert _read(MeteoswissObservationRequest, one, since=1980, window=(1995, 2015)) > 2.5 * decade
    assert _read(MeteoswissObservationRequest, [("10_minutes", "data")], since=1980) > 1.5 * decade


def test_phenology_counts_the_historical_file_alone() -> None:
    """The `historical` file of a plant holds the whole network, the `recent` one little."""
    parameters = [("annual", "annual_common_hazel")]
    # the year of the provider, whose periods go by it: UTC is a year behind for the first hour of January (GH-5438)
    now = dt.datetime.now(ZoneInfo("Europe/Berlin")).year
    assert _read(DwdPhenologyRequest, parameters, since=1925) == 300_000
    assert _read(DwdPhenologyRequest, parameters, since=1925, window=(now, now)) == 0


def test_meteofrance_counts_the_recent_daily_files_as_nothing() -> None:
    """The daily files of the last two years are small, the ones up to 2024 are not."""
    now = dt.datetime.now(_UTC).year
    daily = [("daily", "core")]
    assert _read(MeteoFranceObservationRequest, daily, since=1950, window=(now, now), reporting=True) == 0


@pytest.mark.parametrize(
    "window",
    [(_day(1, 1, 2), _day(2015)), (_day(2015), _day(9999, 12, 30)), (_day(1, 1, 2), _day(9999, 12, 30))],
)
@pytest.mark.parametrize(
    ("api", "parameters"),
    [
        (MeteoswissObservationRequest, [("10_minutes", "data", "temperature_air_2m")]),
        (ImgwMeteorologyRequest, [("daily", "climate")]),
        (NoaaGhcnRequest, [("hourly", "data", "temperature_air_2m")]),
        (MeteoFranceSynopRequest, [("subdaily", "data")]),
    ],
)
def test_a_window_of_any_year_is_estimated(
    api: type[TimeseriesRequest], parameters: list[tuple[str, ...]], window: tuple[dt.datetime, dt.datetime]
) -> None:
    """A window reaching the ends of the calendar is counted by what there can be, and raises nothing."""
    request = api(parameters=parameters, start=window[0], end=window[1])
    assert estimate_largest_station_rows_read(_stations_of(request, start=_day(1980), end=_day(2025))) < 5_000_000


@pytest.mark.parametrize(
    ("api", "parameters", "long"),
    [
        (NoaaGhcnRequest, [("hourly", "data", "temperature_air_2m")], 165_000),
        (MeteoswissObservationRequest, [("10_minutes", "data", "temperature_air_2m")], 700_000),
    ],
)
def test_the_rows_of_a_long_window_come_on_top_of_what_the_file_holds(
    api: type[TimeseriesRequest], parameters: list[tuple[str, ...]], long: int
) -> None:
    """Their readers hold little of the file for a day, and the more the longer the window is."""
    day = _read(api, parameters, since=2000, window=(2001, 2001))
    decades = _read(api, parameters, since=2000, window=(2001, 2024))
    assert decades - day > long


def test_imgw_counts_the_yearly_archives_and_no_more_for_the_monthly_ones() -> None:
    """Ten years of the monthly archives are read one at a time; the years before 2001 add what is kept of each."""
    parameters = [("daily", "climate")]
    assert _read(ImgwMeteorologyRequest, parameters, since=1951, window=(2010, 2024)) == 100_000
    assert _read(ImgwMeteorologyRequest, parameters, since=1951, window=(1991, 2000)) == 370_000


def test_derived_counts_the_periods_it_reads() -> None:
    """`periods=recent` reads the recent files alone."""
    request = DwdDerivedRequest(
        parameters=[("hourly", "radiation_global")], periods={Period.RECENT}, start=_day(2024), end=_day(2024, 1, 2)
    )
    assert estimate_largest_station_rows_read(_stations_of(request, start=_day(1980), end=_day(2025))) == 0


def test_smhi_counts_the_speed_read_beside_a_direction() -> None:
    """A wind direction holds the series of its speed as well."""
    direction = _read(SmhiObservationRequest, [("hourly", "data", "wind_direction_mean_last_10min")], since=1965)
    assert direction > 1.4 * _read(SmhiObservationRequest, [("hourly", "data", "temperature_air_2m")], since=1965)


def test_smhi_counts_the_15_minute_records_from_1995_at_the_earliest() -> None:
    """Four readings an hour, 0.6 a reading for one parameter, over at most 32 years (GH-4783)."""
    parameters = [("15_minutes", "data", "precipitation_amount")]
    assert _read(SmhiObservationRequest, parameters, since=1900) == round(32 * 35040 * 0.6)


@pytest.mark.parametrize(
    ("api", "parameters"),
    [
        (DwdPhenologyRequest, [("annual", "annual_common_hazel")]),
        (MeteoFranceObservationRequest, [("hourly", "core")]),
        (MeteoFranceSynopRequest, [("subdaily", "data")]),
        (ImgwMeteorologyRequest, [("daily", "climate")]),
    ],
)
def test_a_window_still_to_come_is_not_counted(api: type[TimeseriesRequest], parameters: list[tuple[str, ...]]) -> None:
    """No file is read for it."""
    year = dt.datetime.now(_UTC).year + 4
    assert _read(api, parameters, since=1950, window=(year, year), reporting=True) == 0


def test_meteofrance_counts_a_window_later_this_year() -> None:
    """The files are chosen by year, so tomorrow's window reads this year's file."""
    now = dt.datetime.now(_UTC)
    later = min(now + dt.timedelta(days=1), dt.datetime(now.year, 12, 31, 23, tzinfo=_UTC))
    request = MeteoFranceObservationRequest(parameters=[("hourly", "core")], start=later, end=later)
    assert estimate_largest_station_rows_read(_stations_of(request, start=_day(1990), end=now)) == 400_000


def test_imgw_counts_nothing_before_its_archives() -> None:
    """They begin in 1951."""
    assert _read(ImgwMeteorologyRequest, [("daily", "climate")], since=1900, window=(1900, 1940)) == 0


def test_ghcn_daily_counts_the_whole_file_where_the_list_states_one_elements_span() -> None:
    """The file holds every element since the station began, whenever the element asked for began."""
    request = NoaaGhcnRequest(parameters=[("daily", "data", "wind_speed_mean")], start=_day(2015), end=_day(2015, 1, 2))
    stations = _stations_of(request, start=_day(2005), end=_day(2025))
    assert estimate_largest_station_rows_read(stations) == 0
    ids = stations.df.get_column("station_id").sort()

    def years_of_files(first: int, last: int) -> pl.DataFrame:
        return pl.DataFrame({"station_id": ids}).with_columns(first_year=pl.lit(first), last_year=pl.lit(last))

    request._years_of_files = years_of_files(1869, dt.datetime.now(_UTC).year)  # noqa: SLF001
    assert estimate_largest_station_rows_read(stations) > 600_000
    # a station that closed long ago holds what its years held
    request._years_of_files = years_of_files(1893, 1910)  # noqa: SLF001
    assert estimate_largest_station_rows_read(stations) == 0


def test_ghcn_daily_takes_the_years_of_a_file_from_the_inventory_over_all_elements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The list is filtered by the element asked for, and the file it names holds all of them."""
    ids = ["USW00000009", "USC00000001", "ASN00000005"]  # not in the order the lookup needs
    listing = "\n".join(
        f"{station_id}  {40.0:7.4f}  {-80.0:8.4f}  {100.0:5.1f}    {'STATION':<30}".ljust(86) for station_id in ids
    )
    spans = [(station_id, element) for station_id in ids for element in ("TMAX", "PRCP")]
    inventory = pl.DataFrame(
        {
            "station_id": [station_id for station_id, _ in spans],
            "element": [element for _, element in spans],
            "start_timestamp": [2005 if element == "TMAX" else 1869 for _, element in spans],
            "end_timestamp": [2025] * len(spans),
        }
    )
    file = SimpleNamespace(content=io.BytesIO(listing.encode()), raise_if_exception=lambda: None)
    monkeypatch.setattr(ghcn_api, "download_file", lambda **_kwargs: file)
    monkeypatch.setattr(ghcn_api, "read_daily_inventory", lambda _settings: inventory)
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "temperature_air_max_2m")], start=_day(2015), end=_day(2015, 1, 2)
    )
    listed = request.all().df
    assert listed.get_column("start_timestamp").dt.year().unique().to_list() == [2005]
    assert [request._years_of_file(station_id) for station_id in ids] == [(1869, 2025)] * 3  # noqa: SLF001
    assert request._years_of_file("AAA00000000") is None  # noqa: SLF001
    assert request._years_of_file("ZZZ00000000") is None  # noqa: SLF001


def _point(api: type[TimeseriesRequest], parameters: list[tuple[str, ...]], n: int) -> StationsResult:
    request = api(parameters=parameters, start=_day(2015, 6, 1), end=_day(2015, 6, 2))
    return _stations_of(request, n=n, start=_day(1950), end=_day(2025))


def test_a_point_request_counts_the_largest_station_file_it_reads() -> None:
    """One station's read, a quarter more where an interpolation reads several, never the sum of those in reach."""
    stations = _point(DwdObservationRequest, [("hourly", "temperature_air", "temperature_air_2m")], 40)
    one = estimate_largest_station_rows_read(stations)
    assert one > 100_000
    assert estimate_point_rows_read(stations, interpolated=False) == one
    assert estimate_point_rows_read(stations, interpolated=True) == -(-one * 5 // 4)
    alone = _point(DwdObservationRequest, [("hourly", "temperature_air", "temperature_air_2m")], 1)
    assert estimate_point_rows_read(alone, interpolated=True) == one


@pytest.mark.parametrize("interpolated", [True, False])
def test_a_point_request_looks_at_the_nearest_stations(interpolated: bool) -> None:  # noqa: FBT001
    """A long record far down the ranking, which the walk does not get to, is not what is reserved."""
    stations = _point(NoaaGhcnRequest, [("hourly", "data", "temperature_air_2m")], 12)
    young = pl.lit(_day(2014))
    far = stations.df.with_columns(
        pl.when(pl.int_range(pl.len()) < 9).then(young).otherwise(pl.col("start_timestamp")).alias("start_timestamp")
    )
    assert estimate_point_rows_read(replace(stations, df=far), interpolated=interpolated) == 0


@pytest.mark.parametrize("interpolated", [True, False])
def test_a_dense_dataset_does_not_push_a_sparse_one_out_of_a_point_request(interpolated: bool) -> None:  # noqa: FBT001
    """The walk goes on until the sparse dataset has its stations too, and reads their files."""
    parameters = [
        ("daily", "precipitation_more", "precipitation_amount"),
        ("10_minutes", "temperature_air", "temperature_air_2m"),
    ]
    stations = _point(DwdObservationRequest, parameters, 20)
    dataset = stations.request.parameters[1].dataset
    sparse = stations.df.with_columns(
        pl.lit(dataset.resolution.name).alias("resolution"), pl.lit(dataset.name.lower()).alias("dataset")
    )
    one = estimate_largest_station_rows_read(replace(stations, df=sparse))
    assert one > 100_000
    # the 10 minute dataset begins at the 11th station
    both = pl.concat([stations.df, sparse.slice(10)])
    assert estimate_point_rows_read(replace(stations, df=both), interpolated=interpolated) >= one


def test_the_point_routes_reserve_the_station_read_where_it_is_more_than_the_window() -> None:
    """A day at a point over long hourly records holds more than its 24 rows of the budget."""
    budget = RowBudget()
    ticket = RowTicket(budget, None)
    limits = limits_of(restapi.Settings())
    stations = _point(DwdObservationRequest, [("hourly", "temperature_air", "temperature_air_2m")], 4)
    # a ranking around a point says how far each station is
    stations = replace(stations, df=stations.df.with_columns(pl.lit(5.0).alias("distance")))
    with ticketed(ticket):
        restapi._geo_reach_check(limits, "estimate_radius", "interpolation", [24])(stations)  # noqa: SLF001
    assert budget.held == estimate_point_rows_read(stations, interpolated=True)
    assert budget.held > 100_000


def test_a_claim_is_taken_at_once_and_holds_the_others_back() -> None:
    """A reader that reads again raises what its request holds without waiting, past the budget if need be."""
    total = RESTAPI_MAX_ROWS_IN_FLIGHT
    limits = limits_of(restapi.Settings())
    budget = RowBudget()
    first, second = RowTicket(budget, None), RowTicket(budget, None)
    for ticket in (first, second):
        ticket.reserve(200_000, limits)
    with ticketed(first):
        claim_rows(2 * total)
    with ticketed(second):
        claim_rows(400_000)
    # no wait, though the two pass the budget together, and the claim of one request is the budget at most
    assert (first.held, second.held, budget.held) == (total, 400_000, total + 400_000)
    first.release()
    second.release()
    assert budget.held == 0


def test_a_claim_counts_for_a_request_that_reserved_nothing() -> None:
    """A request that was too small to be counted when it began counts once it reads much."""
    limits = limits_of(restapi.Settings())
    budget = RowBudget()
    ticket = RowTicket(budget, None)
    ticket.reserve(24, limits)
    ticket.claim(1_000)
    assert budget.held == 0
    ticket.claim(300_000)
    assert budget.held == 300_000
    # a claim does not lower what is held
    ticket.claim(200_000)
    assert budget.held == 300_000
    ticket.release()
    ticket.claim(300_000)
    assert budget.held == 0


def test_a_claim_without_a_server_is_nothing() -> None:
    """The library and the command line have no budget."""
    claim_rows(10**9)


@pytest.mark.parametrize(("constant", "claimed"), [(True, 1), (False, 0)])
def test_the_rows_budget_is_told_before_the_whole_archives_are_read_again(
    monkeypatch: pytest.MonkeyPatch,
    *,
    constant: bool,
    claimed: int,
) -> None:
    """A pressure that never changes is read again with every row, which the server is told of first (GH-4997)."""
    january = dt.datetime(2026, 1, 1, tzinfo=_UTC)
    values = {january + dt.timedelta(hours=hour): 1012.0 if constant else 990.0 + hour % 7 for hour in range(2000)}
    fixtures.serve(monkeypatch)
    _serve_hourly(monkeypatch, values, "p")
    calls = []
    monkeypatch.setattr(hungaromet_api, "_claim_whole_archives", lambda archives: calls.append(len(archives)))

    _values([("hourly", "data", "pressure_air_site")], "2026-02-01", "2026-02-02", "13711")

    assert len(calls) == claimed


def test_a_claim_is_the_size_of_the_archives_unpacked(monkeypatch: pytest.MonkeyPatch) -> None:
    """About 1 KB of memory for 500 bytes of CSV, and nothing for what stays under about 100 MB."""
    claims = []
    monkeypatch.setattr(hungaromet_api, "claim_rows", claims.append)

    def archive(size: int) -> tuple[None, None, bytes]:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zipped:
            zipped.writestr("x.csv", b"0" * size)
        return None, None, buffer.getvalue()

    hungaromet_api._claim_whole_archives([archive(1_000_000)])  # noqa: SLF001
    hungaromet_api._claim_whole_archives([archive(60_000_000), archive(1_000_000), (None, None, b"<html>busy</html>")])  # noqa: SLF001

    assert claims == [122_000]


def test_reading_every_meteoswiss_row_again_is_claimed_from_the_rows_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pressure that stays the same for years is judged by the whole record, which the request did not reserve."""
    claimed: list[int] = []
    monkeypatch.setattr(meteoswiss_api, "claim_rows", claimed.append)
    stamps = meteoswiss._hours(dt.datetime(2001, 1, 1, tzinfo=_UTC), dt.datetime(2013, 1, 1, tzinfo=_UTC))  # noqa: SLF001
    body = meteoswiss._csv([(stamp, meteoswiss._cells("5.5", stamp, "951.3")) for stamp in stamps])  # noqa: SLF001
    meteoswiss._values(monkeypatch, ["pressure_air_site_mean"], meteoswiss.JUNE, meteoswiss.JUNE, body)  # noqa: SLF001
    assert claimed == [body.count(b"\n") - 1]
