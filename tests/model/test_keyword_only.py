# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The arguments of a request and the options of a filter are told by name (GH-4896).

Station lists are served from memory, so nothing leaves the machine.
"""

import dataclasses
import datetime as dt
from collections.abc import Callable
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import MissingDependencyError, RequestError
from wetterdienst.model.regions import search_regions
from wetterdienst.model.station_ids import search_icao_id, search_wigos_id, search_wmo_id
from wetterdienst.provider.dwd.observation import DwdObservationRequest

_UTC = ZoneInfo("UTC")


@pytest.fixture
def request_(monkeypatch: pytest.MonkeyPatch) -> DwdObservationRequest:
    """Build a request over two stations whose list is served from memory."""
    stations = pl.DataFrame(
        {
            "resolution": ["daily", "daily"],
            "dataset": ["climate_summary", "climate_summary"],
            "station_id": ["00001", "00002"],
            "start_timestamp": [dt.datetime(1934, 1, 1, tzinfo=_UTC)] * 2,
            "end_timestamp": [dt.datetime(2026, 10, 1, tzinfo=_UTC)] * 2,
            "latitude": [54.0, 51.0],
            "longitude": [10.0, 13.7],
            "elevation": [10.0, 120.0],
            "name": ["Kiel", "Dresden"],
            "region": ["Schleswig-Holstein", "Sachsen"],
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: stations.lazy())
    return DwdObservationRequest(parameters="daily/climate_summary", settings=Settings())


def _provider_requests() -> list[type]:
    """List the request class of every provider network that has one."""
    classes = []
    for provider in Wetterdienst.get_provider_names():
        for network in Wetterdienst.get_network_names(provider):
            if Wetterdienst.is_standalone(provider, network):
                continue
            try:
                classes.append(Wetterdienst.resolve(provider, network))
            except (MissingDependencyError, ImportError):
                continue  # the extra of this network is not installed
    return classes


@pytest.mark.parametrize("request_class", _provider_requests(), ids=lambda cls: cls.__module__)
def test_no_argument_of_any_request_is_positional(request_class: type) -> None:
    """A provider adds its own fields after the shared ones, so none of them is told by position."""
    fields = [field for field in dataclasses.fields(request_class) if field.init]
    assert [field.name for field in fields if not field.kw_only] == []


def test_the_name_a_filter_is_about_stays_positional(request_: DwdObservationRequest) -> None:
    """The station, the name and the point are what a filter is about; its options are keywords."""
    assert request_.filter_by_station_id("00001").df.get_column("station_id").to_list() == ["00001"]
    assert request_.filter_by_name("Dresden").df.get_column("station_id").to_list() == ["00002"]
    assert request_.filter_by_rank((54.0, 10.0), 1).df.get_column("station_id").to_list()[0] == "00001"
    assert request_.filter_by_distance((54.0, 10.0), 20, unit="km").df.get_column("station_id").to_list() == ["00001"]
    assert request_.filter_by_bbox(left=9.0, bottom=53.0, right=11.0, top=55.0).df.height == 1


def test_the_options_of_a_filter_are_not_positional(request_: DwdObservationRequest) -> None:
    """A second positional argument of `filter_by_name` or `filter_by_distance` was the rank or the unit."""
    with pytest.raises(TypeError, match="positional"):
        request_.filter_by_name("Kiel", 3)  # ty: ignore[too-many-positional-arguments]
    with pytest.raises(TypeError, match="positional"):
        request_.filter_by_distance((54.0, 10.0), 20, "km")  # ty: ignore[too-many-positional-arguments]
    with pytest.raises(TypeError, match="positional"):
        request_.filter_by_bbox(9.0, 53.0, 11.0, 55.0)  # ty: ignore[too-many-positional-arguments]


def test_the_station_list_a_caller_holds_is_no_argument_of_a_public_filter(request_: DwdObservationRequest) -> None:
    """`df_all` is for the library's own callers; the public filter does not take it."""
    with pytest.raises(TypeError, match="df_all"):
        request_.filter_by_rank((54.0, 10.0), 1, df_all=pl.DataFrame())  # ty: ignore[unknown-argument]


@pytest.mark.parametrize("rank", [0, -1])
def test_a_rank_below_one_is_a_request_error(request_: DwdObservationRequest, rank: int) -> None:
    """The refusal is the library's kind, which a REST call answers with a 400, and still a `ValueError`."""
    with pytest.raises(RequestError, match="rank"):
        request_.filter_by_rank((54.0, 10.0), rank)
    with pytest.raises(ValueError, match="rank"):
        request_.filter_by_rank((54.0, 10.0), rank)


def test_the_reader_of_the_stations_is_private(request_: DwdObservationRequest) -> None:
    """`all()` and `query()` are the public way to values; the station result the reader holds is not."""
    reader = request_.filter_by_station_id("00001").values()
    assert hasattr(reader, "_sr")
    assert not hasattr(reader, "sr")
    assert not hasattr(reader, "unit_converter")
    assert not hasattr(reader, "from_stations")


@pytest.mark.parametrize(
    "search",
    [search_wmo_id, search_wigos_id, search_icao_id],
    ids=["wmo", "wigos", "icao"],
)
def test_an_id_of_the_wrong_notation_is_a_request_error(search: Callable[[str], list[str]]) -> None:
    """The search refuses a notation with the library's kind, which is still a `ValueError`."""
    with pytest.raises(RequestError):
        search("not an id !")


def test_a_blank_region_is_a_request_error() -> None:
    """A region that is only blanks names nothing."""
    with pytest.raises(RequestError):
        search_regions(" ")
