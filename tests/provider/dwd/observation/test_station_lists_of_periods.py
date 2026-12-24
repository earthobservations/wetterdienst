# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A station read from the lists of several periods has the dates of all of them (GH-5033)."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.metadata.period import Period
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel


def _day(text: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC) if text else None


def _serve(monkeypatch: pytest.MonkeyPatch, lists: dict[Period, list[tuple[str, str | None, str | None, str]]]) -> None:
    """Stand in for the lists of each period, rows of ``(station_id, start, end, name)``, each with a file."""

    def _meta_index(dataset: DatasetModel, period: Period, _settings: Settings, **_: object) -> pl.LazyFrame:
        rows = lists[period]
        return pl.LazyFrame(
            {
                "station_id": [row[0] for row in rows],
                "start_timestamp": [_day(row[1]) for row in rows],
                "end_timestamp": [_day(row[2]) for row in rows],
                "name": [row[3] for row in rows],
                "resolution": [dataset.resolution.name] * len(rows),
                "dataset": [dataset.name] * len(rows),
            },
            schema_overrides={
                "station_id": pl.String,
                "name": pl.String,
                "resolution": pl.String,
                "dataset": pl.String,
                "start_timestamp": pl.Datetime("us", "UTC"),
                "end_timestamp": pl.Datetime("us", "UTC"),
            },
        )

    def _file_index(_dataset: DatasetModel, period: Period, _settings: Settings) -> pl.LazyFrame:
        return pl.LazyFrame({"station_id": [row[0] for row in lists[period]]}, schema={"station_id": pl.String})

    monkeypatch.setattr(observation_api, "create_meta_index_for_climate_observations", _meta_index)
    monkeypatch.setattr(observation_api, "create_file_index_for_climate_observations", _file_index)
    monkeypatch.setattr(observation_api, "with_wmo_id", lambda stations, _settings: stations)
    monkeypatch.setattr(observation_api, "with_oscar_wigos_id", lambda stations, *_: stations)


def _stations(**kwargs: object) -> pl.DataFrame:
    return (
        DwdObservationRequest(
            parameters=[("5_minutes", "precipitation")], settings=Settings(cache_disable=True), **kwargs
        )
        .all()
        .df
    )


def _bounds(df: pl.DataFrame) -> list[tuple]:
    return df.select("station_id", "start_timestamp", "end_timestamp", "name").rows()


def test_a_station_has_the_earliest_start_and_latest_end_of_the_periods_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Station 00554: the `recent` list begins 21 years after the `historical` one, and the newest keeps the name."""
    _serve(
        monkeypatch,
        {
            Period.HISTORICAL: [("00554", "1994-07-01", "2026-06-23", "Old name"), ("00600", None, None, "Unknown")],
            Period.RECENT: [
                ("00554", "2015-04-21", "2026-12-23", "New name"),
                ("00600", "2001-01-01", "2002-01-01", "B"),
            ],
            Period.NOW: [("00554", "2015-04-21", "2026-07-21", "Newest name")],
        },
    )

    assert _bounds(_stations()) == [
        ("00554", _day("1994-07-01"), _day("2026-12-23"), "Newest name"),
        # a date that a list gives is not lost to one that leaves it out
        ("00600", _day("2001-01-01"), _day("2002-01-01"), "B"),
    ]


def test_an_end_the_newest_list_leaves_out_stays_null(monkeypatch: pytest.MonkeyPatch) -> None:
    """A null states nothing: an older end, older than the newest period's files, does not overrule it."""
    _serve(
        monkeypatch,
        {
            Period.HISTORICAL: [("00554", "1994-07-01", "2026-06-23", "A")],
            Period.RECENT: [("00554", "2015-04-21", None, "A")],
            Period.NOW: [],
        },
    )

    assert _bounds(_stations()) == [("00554", _day("1994-07-01"), None, "A")]


@pytest.mark.parametrize(
    ("periods", "read"),
    [(["historical", "recent"], ["00554"]), (["recent"], [])],
)
def test_a_window_before_the_recent_list_reads_the_station_only_where_historical_is_read(
    monkeypatch: pytest.MonkeyPatch, periods: list[str], read: list[str]
) -> None:
    """The dates are those of the periods the request reads: `recent` alone has none of 2000 to offer."""
    _serve(
        monkeypatch,
        {
            Period.HISTORICAL: [("00554", "1994-07-01", "2026-06-23", "A")],
            Period.RECENT: [("00554", "2015-04-21", "2026-12-23", "A")],
        },
    )
    request = DwdObservationRequest(
        parameters=[("5_minutes", "precipitation")],
        periods=periods,
        start="2000-01-01",
        end="2000-01-03",
        settings=Settings(cache_disable=True),
    )

    df = request.filter_by_name("A").df

    assert df.get_column("station_id").to_list() == read
