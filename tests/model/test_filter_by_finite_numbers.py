# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`filter_by_distance` and `filter_by_bbox` refuse a number that is NaN or infinite (GH-4770).

A NaN distance compares false with everything, and polars' `distance <= NaN` is true for every row, so every station was
returned; a box with a NaN border returned none and no word. A NaN latitude was refused already
(`LocationOutOfRangeError`). REST answered the 422 of a malformed parameter for a NaN distance and for a border that is
NaN or infinite; an infinite distance passed its field and returned every station, and is a 422 now too.

Offline: the station list raises where it would be built, so a request that gets that far is a failure.
"""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from wetterdienst import exceptions
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import restapi

_NON_FINITE = [math.nan, math.inf, -math.inf]
_SPELLINGS = {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}
_OBSERVATION = {"provider": "dwd", "network": "observation", "parameters": "daily/kl/temperature_air_mean_2m"}
_BORDERS = {"left": 12.0, "bottom": 51.0, "right": 14.0, "top": 52.0}


@pytest.fixture(autouse=True)
def _no_station_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail a request that reaches the station list: a refused number is refused before one is built."""

    def all_(*_: object, **__: object) -> None:
        msg = "the station list was built"
        raise AssertionError(msg)

    monkeypatch.setattr(DwdObservationRequest, "all", all_)
    monkeypatch.setattr(DwdObservationRequest, "_all", all_)


def _request() -> DwdObservationRequest:
    return DwdObservationRequest(parameters="daily/kl/temperature_air_mean_2m", start="2020-01-01", end="2020-01-10")


@pytest.mark.parametrize("distance", _NON_FINITE, ids=_SPELLINGS)
def test_a_non_finite_distance_is_refused_as_a_non_finite_point_is(distance: float) -> None:
    """The error a NaN latitude gets, naming the distance, and no station list built."""
    with pytest.raises(exceptions.LocationOutOfRangeError, match=r"distance .* not a finite number"):
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=distance)


@pytest.mark.parametrize("border", _BORDERS)
@pytest.mark.parametrize("value", _NON_FINITE, ids=_SPELLINGS)
def test_a_non_finite_border_of_a_box_is_refused_and_named(border: str, value: float) -> None:
    """Each of the four borders is held to it, whichever way the others lie."""
    with pytest.raises(exceptions.LocationOutOfRangeError, match=rf"bbox {border} border .* not a finite number"):
        _request().filter_by_bbox(**{**_BORDERS, border: value})


def test_the_refusals_are_value_errors_as_a_negative_distance_is() -> None:
    """A caller that catches the `ValueError` of a negative distance catches these."""
    with pytest.raises(ValueError, match="at least 0"):
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=-1)
    with pytest.raises(ValueError, match="finite"):
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=math.nan)


@pytest.mark.parametrize("spelling", _SPELLINGS)
def test_rest_answers_a_non_finite_distance_or_border_with_422(spelling: str) -> None:
    """NaN and a border were refused by the field already; infinity of a distance is since GH-4770."""
    client = TestClient(restapi.app, raise_server_exceptions=False)

    by_distance = client.get(
        "/api/v1/stations", params={**_OBSERVATION, "latitude": 51, "longitude": 13.7, "distance": spelling}
    )
    by_bbox = client.get("/api/v1/stations", params={**_OBSERVATION, **_BORDERS, "left": spelling})

    assert by_distance.status_code == 422, by_distance.text
    assert by_bbox.status_code == 422, by_bbox.text
