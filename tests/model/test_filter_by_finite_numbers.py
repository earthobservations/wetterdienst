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


def test_a_negative_distance_is_refused_with_the_error_of_a_non_finite_one() -> None:
    """One argument, one error type (GH-4809): a negative distance was a plain `ValueError`, a NaN one was not."""
    with pytest.raises(exceptions.LocationOutOfRangeError, match="at least 0"):
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=-1)


def test_the_refusals_are_value_errors_as_a_negative_distance_was() -> None:
    """A caller that catches the `ValueError` of a negative distance still catches it, and every other refusal."""
    for distance, text in ((-1, "at least 0"), (math.nan, "finite"), (math.inf, "finite")):
        with pytest.raises(ValueError, match=text):
            _request().filter_by_distance(latlon=(51.0, 13.7), distance=distance)


def test_the_error_of_a_negative_distance_is_a_400_like_the_others() -> None:
    """`failure_status` answers a `RequestError` 400; a plain `ValueError` would have been the 500 of "our bug"."""
    from wetterdienst.ui.core import failure_status  # noqa: PLC0415

    with pytest.raises(exceptions.LocationOutOfRangeError) as negative:
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=-1)
    with pytest.raises(exceptions.LocationOutOfRangeError) as nan:
        _request().filter_by_distance(latlon=(51.0, 13.7), distance=math.nan)

    assert failure_status(negative.value) == failure_status(nan.value) == 400
    assert failure_status(ValueError("a plain one")) == 500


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


# --- the thunderstorm cells take a distance as the stations do (GH-4809) ----------------------------------------------

_STORM_POINT = {"latitude": "52.52", "longitude": "13.40"}


@pytest.mark.parametrize("spelling", [*_SPELLINGS, "-1"])
def test_rest_answers_a_distance_of_the_storm_cells_that_is_no_length_with_422(spelling: str) -> None:
    """Infinity passed the field and was a 400 of the place check; it is the 422 NaN and a negative one already were."""
    client = TestClient(restapi.app, raise_server_exceptions=False)

    response = client.get("/api/v1/storm-cells", params={**_STORM_POINT, "distance": spelling})

    assert response.status_code == 422, response.text
    assert "distance" in response.json()["detail"]


@pytest.mark.parametrize("spelling", [*_SPELLINGS, "-1"])
def test_the_command_line_refuses_a_distance_of_the_storm_cells_that_is_no_length(spelling: str) -> None:
    """A usage error, exit 2, as for the stations."""
    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    result = CliRunner().invoke(
        cli, ["storm-cells", *(f"--{k}={v}" for k, v in _STORM_POINT.items()), f"--distance={spelling}"]
    )

    assert result.exit_code == 2, result.output
    assert "distance" in result.output
    if spelling == "inf":
        assert "finite number" in result.output


def test_the_tool_refuses_a_negative_distance_of_the_storm_cells() -> None:
    """The MCP tool is the route: the same refusal, before any scan is read.

    A tool call is JSON, which has no infinity or NaN: a client cannot send one, so only a negative one is asked.
    """
    import asyncio  # noqa: PLC0415

    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> object:
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.call_tool("storm_cells", {**_STORM_POINT, "distance": -1.0})

    with pytest.raises(ToolError, match="distance"):
        asyncio.run(call())
