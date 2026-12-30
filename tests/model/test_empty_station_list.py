# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A station list without a station is a failed download, except where the request can expect none (GH-5360)."""

from __future__ import annotations

import datetime as dt
import logging

import polars as pl
import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.provider.dwd.observation import DwdObservationRequest, api
from wetterdienst.settings import Settings
from wetterdienst.util.response_warnings import FILE_SKIPPED, warn_response

PARAMETERS = [("daily", "climate_summary")]
log = logging.getLogger(__name__)


def _description_without_a_station(*_args: object, **_kwargs: object) -> pl.LazyFrame:
    return pl.LazyFrame(
        schema={
            "resolution": pl.String,
            "dataset": pl.String,
            "station_id": pl.String,
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        }
    )


def _file_index(*_args: object) -> pl.LazyFrame:
    return pl.LazyFrame(schema={"station_id": pl.String})


def _empty_all(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: pl.LazyFrame())


def test_an_empty_station_list_is_a_download_error_that_names_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where no file was read, the error names the list it is about."""
    _empty_all(monkeypatch)

    with pytest.raises(DownloadError, match="the station list of dwd/observation holds no station") as raised:
        DwdObservationRequest(parameters=PARAMETERS).all()

    assert raised.value.url == "the station list of dwd/observation"


def test_a_filter_raises_as_the_full_list_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """A selection is made from the full list, so it cannot answer from one that holds nothing."""
    _empty_all(monkeypatch)

    with pytest.raises(DownloadError):
        DwdObservationRequest(parameters=PARAMETERS).filter_by_station_id("01048")


def test_a_lookup_that_said_what_it_went_without_keeps_its_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing that came back empty is told by `file-skipped`, and the list is what is left."""

    def all_stations(self: DwdObservationRequest) -> pl.LazyFrame:
        self._gaps_of_lookup = {"recent/": object()}
        warn_response(log, FILE_SKIPPED, "the listing came back empty")
        return pl.LazyFrame()

    monkeypatch.setattr(DwdObservationRequest, "_all", all_stations)

    result = DwdObservationRequest(parameters=PARAMETERS).all()

    assert result.df.is_empty()
    assert [warning["code"] for warning in result.warnings] == [FILE_SKIPPED]


def test_a_list_with_a_station_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """One station is a list."""
    rows = pl.LazyFrame(
        {
            "resolution": ["daily"],
            "dataset": ["climate_summary"],
            "station_id": ["01048"],
            "start_timestamp": [dt.datetime(1934, 1, 1, tzinfo=dt.UTC)],
        }
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: rows)

    result = DwdObservationRequest(parameters=PARAMETERS, settings=Settings(cache_disable=True)).all()

    assert result.df.get_column("station_id").to_list() == ["01048"]


def test_no_register_is_read_for_a_list_without_a_station(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ids come from other sources, which the error would name and whose good copies it would drop."""

    def refuse(*_args: object) -> None:
        pytest.fail("a register was read for an empty list")

    monkeypatch.setattr(api, "with_wmo_id", refuse)
    monkeypatch.setattr(api, "with_oscar_wigos_id", refuse)
    monkeypatch.setattr(api, "create_meta_index_for_climate_observations", _description_without_a_station)
    monkeypatch.setattr(api, "create_file_index_for_climate_observations", _file_index)

    with pytest.raises(DownloadError):
        DwdObservationRequest(parameters=PARAMETERS, periods="historical").all()
