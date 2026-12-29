# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Equally good matches of a name are ordered by the records of the station list (GH-4874)."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.model.station_order import describe_other_matches, record_order
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues

_UTC = ZoneInfo("UTC")
NOW = dt.datetime(2026, 12, 29, 12, tzinfo=_UTC)


def _day(year: int, month: int = 1, day: int = 1) -> dt.datetime:
    return dt.datetime(year, month, day, tzinfo=_UTC)


def _list(rows: list[tuple[str, str, dt.datetime | None, dt.datetime | None]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "resolution": ["daily"] * len(rows),
            "dataset": ["climate_summary"] * len(rows),
            "station_id": [row[0] for row in rows],
            "name": [row[1] for row in rows],
            "start_timestamp": [row[2] for row in rows],
            "end_timestamp": [row[3] for row in rows],
            "latitude": [50.0] * len(rows),
            "longitude": [8.6] * len(rows),
            "elevation": [100.0] * len(rows),
            "region": ["Hessen"] * len(rows),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )


def _ordered(df: pl.DataFrame, start: dt.datetime | None = None, end: dt.datetime | None = None) -> list[str]:
    order = record_order(df, start, end, now=NOW)
    return sorted(df.get_column("station_id").unique(maintain_order=True), key=lambda station: order[station])


# 1: closed, long; 2: reporting, short; 3: reporting (its list end lags by two days), longer than 2; 4: closed, short
_RECORDS = [
    ("1", "Frankfurt", _day(1850), _day(1980)),
    ("2", "Frankfurt-Ost", _day(2010), _day(2026, 12, 29)),
    ("3", "Frankfurt-Süd", _day(1990), _day(2026, 12, 27)),
    ("4", "Frankfurt-Nord", _day(1976), _day(1988)),
]


def test_a_station_that_reports_comes_first_then_the_longer_record() -> None:
    """A station still reporting, the longer record first, comes before any that stopped."""
    assert _ordered(_list(_RECORDS)) == ["3", "2", "1", "4"]


def test_with_a_window_in_the_past_the_record_that_covers_more_of_it_comes_first() -> None:
    """The cover of the window decides before whether a station reports."""
    df = _list(_RECORDS)
    assert _ordered(df, _day(1900), _day(2000)) == ["1", "4", "3", "2"]
    # a window each of the reporting ones covers whole is decided by the length
    assert _ordered(df, _day(2020), _day(2020, 12, 31))[:2] == ["3", "2"]


# DWD's records: the one that stopped covers more of 1900 to 2026 than the one that reports
_STUTTGART = [
    ("04933", "Stuttgart-Hohenheim", _day(1900), _day(1977, 12, 31)),
    ("04931", "Stuttgart-Echterdingen", _day(1953), _day(2026, 12, 27)),
]
_KOELN = [
    ("02968", "Köln-Stammheim", _day(1945), _day(2024, 12, 31)),
    ("02667", "Köln/Bonn", _day(1957), _day(2026, 12, 27)),
]


@pytest.mark.parametrize(("rows", "reporting"), [(_STUTTGART, "04931"), (_KOELN, "02667")])
@pytest.mark.parametrize(
    "end", [_day(2026, 12, 31), _day(2030), _day(9999, 12, 31), _day(2026, 12, 29), _day(2026, 12, 23)], ids=str
)
def test_a_window_up_to_today_takes_the_station_that_still_reports(
    rows: list[tuple[str, str, dt.datetime, dt.datetime]], reporting: str, end: dt.datetime
) -> None:
    """The year's end, a later one, today, and a day within the lag of the list's ends."""
    assert _ordered(_list(rows), _day(1900), end)[0] == reporting


def test_a_window_wholly_in_the_past_takes_the_station_that_covers_more_of_it() -> None:
    """Beyond the lag the window is past, and the record that has stopped may cover more of it."""
    assert _ordered(_list(_STUTTGART), _day(1900), _day(2026, 12, 1))[0] == "04933"
    assert _ordered(_list(_STUTTGART), _day(1900), _day(1970))[0] == "04933"


@pytest.mark.parametrize(
    ("resolutions", "first"),
    [(["monthly"], "04931"), (["annual"], "04931"), (["daily"], "04933"), (["daily", "monthly"], "04933")],
)
def test_how_far_back_a_window_still_reaches_up_to_today_depends_on_the_finest_resolution(
    resolutions: list[str], first: str
) -> None:
    """A window ending a month ago is up to today for monthly and annual data, not where daily data are asked for."""
    df = _list(_STUTTGART)
    df = pl.concat([df.with_columns(resolution=pl.lit(resolution)) for resolution in resolutions])
    assert _ordered(df, _day(1900), _day(2026, 11, 30))[0] == first


@pytest.mark.parametrize("window", [(_day(2026), _day(2026, 12, 31)), (_day(2026, 12), _day(2026, 12, 31))])
@pytest.mark.parametrize("end", [_day(2026, 12, 29), None])
def test_how_far_a_list_end_lags_does_not_decide_between_reporting_stations(
    window: tuple[dt.datetime, dt.datetime], end: dt.datetime | None
) -> None:
    """Both cover a window that runs past now, so the longer record decides."""
    df = _list([("1", "A", _day(2024), end), ("2", "A", _day(1900), _day(2026, 12, 27))])
    assert _ordered(df, *window) == ["2", "1"]


@pytest.mark.parametrize(
    ("resolution", "end", "reporting"),
    [("daily", _day(2026, 12, 1), False), ("monthly", _day(2026, 11, 1), True), ("annual", _day(2025, 12, 31), True)],
)
def test_how_long_a_list_end_may_lag_depends_on_the_resolution(
    resolution: str,
    end: dt.datetime,
    reporting: bool,  # noqa: FBT001
) -> None:
    """A list end counts as reporting within the lag the row estimate allows it."""
    df = _list([("1", "A", _day(2000), end)]).with_columns(pl.lit(resolution).alias("resolution"))
    assert record_order(df, None, None, now=NOW)["1"][1] is not reporting


def test_a_list_without_dates_gives_every_station_the_same_key() -> None:
    """Such a list keeps the order of the names."""
    df = _list([("1", "A", None, None), ("2", "B", None, None)])
    assert len(set(record_order(df, None, None, now=NOW).values())) == 1
    assert record_order(df.drop("end_timestamp"), None, None) == {}


def test_the_other_matches_are_named_with_their_years_and_capped() -> None:
    """At most five are named, and how many there are is said."""
    df = _list([(str(number), "A", _day(1976), _day(1988)) for number in range(8)])
    assert describe_other_matches(df, ()) == ""
    assert describe_other_matches(df, ("0",)) == (
        " 1 other station matches the name as well: 0 (1976-1988). Ask for it by id (`stations`)."
    )
    assert describe_other_matches(df, tuple(str(number) for number in range(8))).startswith(
        " 8 other stations match the name as well: 0 (1976-1988), 1 (1976-1988), 2 (1976-1988), 3 (1976-1988), "
        "4 (1976-1988), and 3 more. "
    )


def _serve(monkeypatch: pytest.MonkeyPatch, df: pl.DataFrame) -> None:
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: df.lazy())


def test_a_name_selects_the_station_that_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station that stopped in 1988 has the lower id and is not chosen."""
    _serve(
        monkeypatch,
        _list(
            [
                ("01415", "Frankfurt (07W)", _day(1976), _day(1988)),
                ("01420", "Frankfurt/Main", _day(1949), None),
            ]
        ),
    )
    request = DwdObservationRequest(parameters=("daily", "climate_summary"), settings=Settings())
    assert request.filter_by_name("Frankfurt").df.get_column("station_id").to_list() == ["01420"]


def test_a_place_of_another_name_selects_the_station_that_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    """The order holds for a station found by another name of its place."""
    df = _list([("1", "München-Riem", _day(1940), _day(1992)), ("2", "München-Stadt", _day(1954), None)]).with_columns(
        latitude=pl.lit(48.14), longitude=pl.lit(11.58)
    )
    _serve(monkeypatch, df)
    request = DwdObservationRequest(parameters=("daily", "climate_summary"), settings=Settings())
    assert request.filter_by_name("Munich").df.get_column("station_id").to_list() == ["2"]


def test_a_station_without_the_parameter_names_the_other_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning names what to ask instead, where there is another match."""
    _serve(
        monkeypatch,
        _list(
            [
                ("01415", "Frankfurt (07W)", _day(1976), _day(1988)),
                ("01420", "Frankfurt/Main", _day(1949), None),
            ]
        ),
    )
    monkeypatch.setattr(
        DwdObservationValues, "_collect_station_parameter_or_dataset", lambda *_args, **_kwargs: pl.DataFrame()
    )
    request = DwdObservationRequest(
        parameters="daily/climate_summary/temperature_air_max_2m",
        start="2020-05-01",
        end="2020-05-03",
        settings=Settings(),
    )
    result = request.filter_by_name("Frankfurt", rank=1).values().all()
    # the closed station is outside the window and no match; without one it is named
    assert [warning["code"] for warning in result.warnings] == ["parameter-without-rows"]
    assert "the name as well" not in result.warnings[0]["message"]

    whole = DwdObservationRequest(parameters="daily/climate_summary/temperature_air_max_2m", settings=Settings())
    result = whole.filter_by_name("Frankfurt").values().all()
    assert "1 other station matches the name as well: 01415 (1976-1988)." in result.warnings[0]["message"]


def test_a_record_without_an_end_is_not_said_to_run_to_now() -> None:
    """A list that states no end does not say that the station reports."""
    assert "1 (from 1950)." in describe_other_matches(_list([("1", "A", _day(1950), None)]), ("1",))


def test_the_other_matches_are_named_once_in_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every parameter has its own warning; the list of other stations is not repeated in each."""
    _serve(monkeypatch, _list([("1", "A", _day(1949), None), ("2", "A", _day(1976), _day(1988))]))
    monkeypatch.setattr(
        DwdObservationValues, "_collect_station_parameter_or_dataset", lambda *_args, **_kwargs: pl.DataFrame()
    )
    request = DwdObservationRequest(
        parameters=[
            "daily/climate_summary/temperature_air_max_2m",
            "daily/climate_summary/temperature_air_min_2m",
        ],
        settings=Settings(),
    )
    messages = [warning["message"] for warning in request.filter_by_name("A").values().all().warnings]
    assert len(messages) == 2
    assert sum("the name as well" in message for message in messages) == 1


def test_a_local_date_end_keeps_the_year_the_list_states() -> None:
    """The last day of a station west of Greenwich ends in UTC's next day, and here in its next year."""
    end = dt.datetime(1988, 12, 31, 5, tzinfo=_UTC)
    df = _list([("1", "A", _day(1976), end)]).with_columns(pl.lit("hourly").alias("resolution"))
    local_date_ends = frozenset({f"1@{int(end.timestamp() * 1_000_000)}"})
    assert "1 (1976-1988)." in describe_other_matches(df, ("1",), local_date_ends=local_date_ends)
