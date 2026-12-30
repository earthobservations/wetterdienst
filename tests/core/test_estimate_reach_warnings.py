# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`interpolate` and `summarize` say why their answer is empty or null where the distance is the cause (GH-4548).

With no station of a dataset within the distance of the point the answer was an empty `values` and no word; with
stations that gave values and did not surround the point an `interpolate` answered null rows and no word
either, and a caller took the second for the first. `no-station-within-distance` is told from the station list the
ranking read, `point-not-surrounded` from the stations a parameter took, and a case that is neither (stations in reach
that hold nothing for the window, a group that surrounds the point whose stations have gaps) is told by neither.

Offline: the stations and their readings are served from memory.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from starlette.testclient import TestClient

from tests.ui.test_estimate_left_out import _surfaces
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst import Options, Settings
from wetterdienst.core.reach_warnings import estimated_parameters
from wetterdienst.exceptions import NoStationsWithElevationError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui import restapi
from wetterdienst.util.response_warnings import (
    NO_STATION_WITHIN_DISTANCE,
    PARAMETER_NOT_ESTIMATED,
    POINT_NOT_SURROUNDED,
    begin_response,
    recorded_warnings,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from wetterdienst.model.metadata import ParameterModel

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = dt.UTC
DAY = dt.datetime(2024, 7, 10, tzinfo=UTC)
NEXT_DAY = dt.datetime(2024, 7, 11, tzinfo=UTC)
TEMPERATURE = "daily/climate_summary/temperature_air_mean_2m"
PRECIPITATION = "daily/climate_summary/precipitation_amount"
#: a point in the North Sea
POINT = (54.6, 7.0)
#: the stations south-east of it, 64 to 105 km away: all on one side
SOUTH_EAST = {
    "00001": (54.1, 7.5, "Alpha"),
    "00002": (54.0, 8.0, "Bravo"),
    "00003": (53.9, 7.2, "Charlie"),
    "00004": (53.7, 7.8, "Delta"),
}
#: four stations around 52.0 N 8.0 E, 8 to 14 km from it
AROUND = {
    "10001": (52.1, 8.0, "North"),
    "10002": (52.0, 8.1, "East"),
    "10003": (51.9, 8.0, "South"),
    "10004": (52.0, 7.9, "West"),
}
INSIDE = (52.0, 8.0)


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    stations: Mapping[str, tuple[float, float, str]],
    readings: Mapping[str, Mapping[str, Mapping[dt.datetime, float]]],
    ended: Mapping[str, dt.datetime] | None = None,
    *,
    resolution: str = "daily",
    dataset: str = "climate_summary",
    elevations: Mapping[str, float | None] | None = None,
    started: Mapping[str, dt.datetime | None] | None = None,
) -> None:
    """Serve stations and their readings of a dataset (the daily climate summary), by station, parameter and timestamp.

    A station in `ended` closed then: its list ends there, which a request that cuts the list to the window leaves out.
    """
    ids = list(stations)
    frame = pl.DataFrame(
        {
            "resolution": [resolution] * len(ids),
            "dataset": [dataset] * len(ids),
            "station_id": ids,
            "start_timestamp": [(started or {}).get(i, dt.datetime(1850, 1, 1, tzinfo=UTC)) for i in ids],
            "end_timestamp": [(ended or {}).get(i) for i in ids],
            "latitude": [stations[i][0] for i in ids],
            "longitude": [stations[i][1] for i in ids],
            "elevation": [(elevations or {}).get(i, 10.0) for i in ids],
            "name": [stations[i][2] for i in ids],
            "state": ["X"] * len(ids),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
            "elevation": pl.Float64,
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: frame.lazy())

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        found = getattr(parameter_or_dataset, "dataset", parameter_or_dataset)
        rows = [
            (member.name_original, timestamp, value)
            for member in found
            for timestamp, value in readings.get(station_id, {}).get(member.name, {}).items()
        ]
        return pl.DataFrame(
            {
                "timestamp": [row[1] for row in rows],
                "parameter": [row[0] for row in rows],
                "value": [row[2] for row in rows],
                "quality_flags": ["1"] * len(rows),
                "resolution": [resolution] * len(rows),
                "dataset": [found.name] * len(rows),
            },
            schema={
                "timestamp": pl.Datetime("us", "UTC"),
                "parameter": pl.String,
                "value": pl.Float64,
                "quality_flags": pl.String,
                "resolution": pl.String,
                "dataset": pl.String,
            },
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def _on(stations: Mapping[str, Any], *names: str, days: tuple[dt.datetime, ...] = (DAY,)) -> dict[str, dict[str, Any]]:
    """Give every station a reading of each parameter on each day."""
    return {
        station_id: {name: dict.fromkeys(days, 15.0 + n + 0.1 * i) for n, name in enumerate(names)}
        for i, station_id in enumerate(stations)
    }


def _request(*parameters: str, options: Options | None = None, end: dt.datetime = DAY) -> DwdObservationRequest:
    return DwdObservationRequest(
        parameters=list(parameters),
        start=DAY,
        end=end,
        options=options,
        settings=Settings(cache_disable=True),
    )


def _estimated(request: DwdObservationRequest) -> list[ParameterModel]:
    return estimated_parameters(request, "interpolation")


def _told(code: str) -> list[dict[str, Any]]:
    return [warning for warning in recorded_warnings() if warning["code"] == code]


def _estimate(estimate: str, point: tuple[float, float], *parameters: str, **kwargs: Any) -> Any:  # noqa: ANN401
    begin_response()
    return getattr(_request(*parameters, **kwargs), estimate)(point)


ESTIMATES = ["interpolate", "summarize"]


# --- no station within the distance ------------------------------------------------------------------------------


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_no_station_within_the_distance_is_told_with_the_distance_the_nearest_station_and_the_option(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The answer is empty, and the warning names 40 km, its option, the nearest station and what reaches it."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    result = _estimate(estimate, POINT, TEMPERATURE)

    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert warning["parameter"] == TEMPERATURE
    message = warning["message"]
    option = "estimate_radius_smooth"
    assert message.startswith("No station of daily/climate_summary with a record in the window is within 40 km")
    assert f"`{option}`" in message
    assert "The nearest station with a record in the window, 00001 (Alpha), is 64.4 km away" in message
    # 64.4 km: the option at 65 reaches it, and the text does not say that the station holds a value
    assert f"`{option}` at 65 or more reaches it" in message
    assert "does not say it has a value of the parameter" in message
    assert [w["code"] for w in recorded_warnings()] == [NO_STATION_WITHIN_DISTANCE]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_value_the_warning_names_reaches_the_station_and_the_answer_is_not_empty(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """65 km, as the warning says, reaches the station: a summary has its value, an interpolation is null (below)."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    result = _estimate(estimate, POINT, TEMPERATURE, options=Options(estimate_radius_smooth=65))

    assert not result.df.is_empty()
    assert _told(NO_STATION_WITHIN_DISTANCE) == []
    if estimate == "summarize":
        assert result.df.get_column("taken_station_id").to_list() == ["00001"]


def test_the_distance_of_a_quantity_that_decorrelates_fast_is_the_option_times_the_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Daily precipitation has 20 km times 2: the warning says 40, names the patchy option and the factor."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_amount"))

    _estimate("summarize", POINT, PRECIPITATION)

    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    message = warning["message"]
    assert "within 40 km of the point (the distance for precipitation_amount, set by " in message
    assert "`estimate_radius_patchy`" in message
    # 64.4 km is 32.2 times the factor 2: the option at 33 reaches it
    assert "`estimate_radius_patchy` at 33 or more (the distance is the option times 2 at daily" in message


def test_a_distance_named_for_the_parameter_is_told_as_that_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """A radius set for the parameter by hand is `estimate_radius`, and the warning says what to set it to."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    options = Options(estimate_radius={"temperature_air_mean_2m": 10})

    _estimate("interpolate", POINT, TEMPERATURE, options=options)

    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    message = warning["message"]
    assert "within 10 km of the point (the distance for temperature_air_mean_2m, set by `estimate_radius`)" in message
    assert "`estimate_radius` with temperature_air_mean_2m at 65 or more reaches it" in message


def test_parameters_of_a_dataset_with_the_same_distance_are_told_once_and_others_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two parameters whose distance is set alike are one warning about the dataset; the third has its own option."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m", "humidity_relative_mean"))
    humidity = "daily/climate_summary/humidity_relative_mean"

    _estimate("summarize", POINT, TEMPERATURE, humidity, PRECIPITATION)

    warnings = _told(NO_STATION_WITHIN_DISTANCE)
    assert [
        (w["parameter"], w["message"].count("temperature_air_mean_2m, humidity_relative_mean")) for w in warnings
    ] == [
        ("daily/climate_summary", 1),
        (PRECIPITATION, 0),
    ]


def test_a_parameter_with_a_station_in_reach_is_not_told_while_another_without_one_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The warning is per parameter: the nearest station is 64.4 km away, in reach of 70 km and out of the 40 km."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m", "precipitation_amount"))
    options = Options(estimate_radius={"temperature_air_mean_2m": 70})

    result = _estimate("summarize", POINT, TEMPERATURE, PRECIPITATION, options=options)

    assert result.df.get_column("parameter").unique().to_list() == ["temperature_air_mean_2m"]
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert warning["parameter"] == PRECIPITATION


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_list_with_no_station_says_so_and_names_no_station(monkeypatch: pytest.MonkeyPatch, estimate: str) -> None:
    """Nothing is listed for the dataset: no nearest station is made up, and the text says no distance reaches one."""
    # the core's answer to an empty list, where one is expected (`_expects_stations`, GH-5360)
    monkeypatch.setattr(DwdObservationRequest, "_expects_stations", lambda _self: False)
    _serve(monkeypatch, {}, {})

    _estimate(estimate, POINT, TEMPERATURE)

    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert warning["message"].endswith("holds no station with a position for the dataset, so no distance reaches one.")
    assert " away" not in warning["message"]


def _suggested(message: str) -> float:
    """Read the value of the option the warning suggests ("at 65 or more")."""
    return float(re.search(r" at (\d+) or more", message).group(1))  # ty: ignore[unresolved-attribute]


@pytest.mark.parametrize(
    ("parameter", "name", "option", "tool"),
    [
        (TEMPERATURE, "temperature_air_mean_2m", "estimate_radius_smooth", "summarize"),
        (PRECIPITATION, "precipitation_amount", "estimate_radius_patchy", "summarize"),
        (TEMPERATURE, "temperature_air_mean_2m", "estimate_radius_smooth", "interpolate"),
    ],
    ids=["homogeneous", "heterogeneous, times the factor of daily", "interpolate"],
)
def test_the_value_the_warning_suggests_reaches_the_station_and_one_less_does_not(
    monkeypatch: pytest.MonkeyPatch, parameter: str, name: str, option: str, tool: str
) -> None:
    """The suggested value, taken into the option, puts the nearest station in reach (the factor of daily too)."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, name))
    _estimate(tool, POINT, parameter)
    suggested = _suggested(_told(NO_STATION_WITHIN_DISTANCE)[0]["message"])

    _estimate(tool, POINT, parameter, options=Options(**{option: suggested}))
    assert _told(NO_STATION_WITHIN_DISTANCE) == []

    _estimate(tool, POINT, parameter, options=Options(**{option: suggested - 1}))
    assert len(_told(NO_STATION_WITHIN_DISTANCE)) == 1


def test_a_factor_of_zero_for_the_resolution_gets_no_number_and_the_request_still_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The distance is the option times 0: no value of the option reaches a station, and nothing divides by 0."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_amount"))
    options = Options(estimate_radius_factors={"daily": 0})

    result = _estimate("summarize", POINT, PRECIPITATION, options=options)

    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    message = warning["message"]
    assert "within 0 km of the point" in message
    assert "00001 (Alpha), is 64.4 km away, but no value of `estimate_radius_patchy` reaches it" in message
    assert "the option times 0 at daily resolution (`estimate_radius_factors`)" in message
    assert "or more" not in message


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_an_infinite_radius_times_a_factor_of_zero_is_0_and_not_unbounded(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """`inf * 0` is NaN, read as unbounded; a factor of 0 reaches no station, and that is what is told (GH-4809)."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_amount"))
    options = Options(estimate_radius_patchy=math.inf, estimate_radius_factors={"daily": 0})

    assert options.estimate_radius_for("precipitation_amount", "daily") == 0.0
    # the option is not 0 at another resolution, and a factor that is infinite does not make a 0 radius unbounded either
    assert options.estimate_radius_for("precipitation_amount", "hourly") == math.inf
    assert (
        Options(estimate_radius_patchy=0, estimate_radius_factors={"daily": math.inf}).estimate_radius_for(
            "precipitation_amount", "daily"
        )
        == 0.0
    )

    result = _estimate(estimate, POINT, PRECIPITATION, options=options)

    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert "within 0 km of the point" in warning["message"]
    assert "the option times 0 at daily resolution" in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_an_option_of_zero_times_an_infinite_factor_asks_for_more_than_zero(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The reverse: an option of 0 is 0 whatever the factor, and the text says any value above 0 reaches the station."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_amount"))
    options = Options(estimate_radius_patchy=0, estimate_radius_factors={"daily": math.inf})

    result = _estimate(estimate, POINT, PRECIPITATION, options=options)

    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert "within 0 km of the point" in warning["message"]
    assert "`estimate_radius_patchy` above 0" in warning["message"]
    assert "or more" not in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_nan_factor_with_an_option_of_zero_is_still_unbounded_and_answers(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """A NaN stays unbounded, as it was read: the request is answered, with no text built from the NaN."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_amount"))
    options = Options(estimate_radius_patchy=0, estimate_radius_factors={"daily": math.nan})

    result = _estimate(estimate, POINT, PRECIPITATION, options=options)

    assert not result.df.is_empty()
    assert _told(NO_STATION_WITHIN_DISTANCE) == []


# --- stations that closed before the window ---------------------------------------------------------------------

CLOSED = {"09999": (54.65, 7.1, "Closed")}
BEFORE = {"09999": dt.datetime(1990, 1, 1, tzinfo=UTC)}


def _with_a_closed_station_near(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the four stations south-east and a station 8 km from the point that closed in 1990."""
    stations = {**SOUTH_EAST, **CLOSED}
    _serve(monkeypatch, stations, _on(SOUTH_EAST, "temperature_air_mean_2m"), ended=BEFORE)


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_library_does_not_count_a_station_in_reach_that_closed_before_the_window(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The library cuts the ranking to the window as REST does: 09999 (8 km, closed in 1990) is not "within reach"."""
    _with_a_closed_station_near(monkeypatch)

    result = _estimate(estimate, POINT, TEMPERATURE)

    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert "The nearest station with a record in the window, 00001 (Alpha), is 64.4 km away" in warning["message"]
    assert "09999" not in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_station_that_closed_before_the_window_is_told_alike_on_every_surface(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The library, the command line, REST and the tool rank and tell the same where the nearest station is closed."""
    _with_a_closed_station_near(monkeypatch)

    told = _surfaces(
        lambda: getattr(_request(TEMPERATURE), estimate)(POINT),
        _arguments(TEMPERATURE, POINT),
        estimate,
    )

    (warning,) = told["rest"]
    assert warning["code"] == NO_STATION_WITHIN_DISTANCE
    assert "00001 (Alpha), is 64.4 km away" in warning["message"]
    assert told["cli"] == told["rest"] == told["mcp"] == told["library"]


def test_the_ranking_is_cut_to_the_window_with_or_without_a_check_of_the_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One rule: the library (no check) and a server (a check) hold the same stations, and the check counts them."""
    from wetterdienst.core.util import hold_stations_in_reach  # noqa: PLC0415

    _with_a_closed_station_near(monkeypatch)
    request = _request(TEMPERATURE)
    ranked = request.filter_by_distance(latlon=POINT, distance=120)
    assert "09999" in ranked.df.get_column("station_id").to_list()

    without_check = hold_stations_in_reach(request, ranked, _estimated(request))
    counted: list[int] = []
    request._check_reach = lambda stations: counted.append(stations.df.get_column("station_id").n_unique())  # noqa: SLF001
    with_check = hold_stations_in_reach(request, ranked, _estimated(request))

    assert without_check.df.get_column("station_id").to_list() == with_check.df.get_column("station_id").to_list()
    assert sorted(without_check.df.get_column("station_id").to_list()) == sorted(SOUTH_EAST)
    assert counted == [4]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_rest_names_the_window_where_the_only_station_in_reach_closed_before_it(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """A reach check cuts the list to the window: 09999 (8 km, closed in 1990) is not counted, and the text says so."""
    _with_a_closed_station_near(monkeypatch)

    answer = (
        TestClient(restapi.app, raise_server_exceptions=False)
        .get(f"/api/{estimate}", params=_arguments(TEMPERATURE, POINT))
        .json()
    )

    (warning,) = answer["metadata"]["warnings"]
    assert warning["code"] == NO_STATION_WITHIN_DISTANCE
    message = warning["message"]
    assert message.startswith("No station of daily/climate_summary with a record in the window is within 40 km")
    # the nearest named is the nearest with a record in the window, not the closed one
    assert "The nearest station with a record in the window, 00001 (Alpha), is 64.4 km away" in message
    assert "09999" not in message


@pytest.mark.parametrize("estimate", ESTIMATES)
@pytest.mark.parametrize("surface", ["library", "rest"])
def test_no_station_with_a_record_in_the_window_says_the_window_and_suggests_no_distance(
    monkeypatch: pytest.MonkeyPatch, estimate: str, surface: str
) -> None:
    """Stations with a position exist and all closed before the window: the list is not empty, and no distance helps."""
    _serve(
        monkeypatch,
        SOUTH_EAST,
        _on(SOUTH_EAST, "temperature_air_mean_2m"),
        ended=dict.fromkeys(SOUTH_EAST, BEFORE["09999"]),
    )

    if surface == "library":
        _estimate(estimate, POINT, TEMPERATURE)
        (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    else:
        answer = (
            TestClient(restapi.app, raise_server_exceptions=False)
            .get(f"/api/{estimate}", params=_arguments(TEMPERATURE, POINT))
            .json()
        )
        (warning,) = answer["metadata"]["warnings"]

    message = warning["message"]
    assert message.endswith(
        "No station of the list has a record in the window, so no distance reaches one: ask for another window."
    )
    assert "with a position" not in message
    assert "or more" not in message


# --- the answer is empty or null for another reason ------------------------------------------------------------


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_stations_in_reach_that_hold_nothing_for_the_window_are_told_by_neither_code(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Four stations 8 to 14 km away and not one reading: they were read, so no station is "not within" anything."""
    _serve(monkeypatch, AROUND, {})

    result = _estimate(estimate, INSIDE, TEMPERATURE)

    # an interpolation has a null row for every timestamp, as the list holds stations for it
    assert result.df.get_column("value").drop_nulls().is_empty()
    assert recorded_warnings() == []


def test_stations_that_do_not_surround_the_point_are_told_as_such_and_not_as_out_of_reach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Widened to 120 km the four stations are in reach, all on one side: the row is null, and the warning says why."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    result = _estimate("interpolate", POINT, TEMPERATURE, options=Options(estimate_radius_smooth=120))

    assert result.df.get_column("value").to_list() == [None]
    assert result.df.get_column("taken_station_ids").to_list() == [[]]
    assert _told(NO_STATION_WITHIN_DISTANCE) == []
    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert warning["parameter"] == TEMPERATURE
    message = warning["message"]
    assert "the 4 stations listed within 120 km (the nearest 64.4 km away) do not surround the point" in message
    assert "an interpolation needs three that do" in message
    assert "`estimate_radius_smooth`" in message
    assert "`summarize` takes the nearest station's value" in message


def test_one_station_is_told_in_the_singular(monkeypatch: pytest.MonkeyPatch) -> None:
    """A single station listed: the text does not say stations."""
    one = {"00001": SOUTH_EAST["00001"]}
    _serve(monkeypatch, one, {"00001": {"temperature_air_mean_2m": {DAY: 15.0}}})

    _estimate("interpolate", POINT, TEMPERATURE, options=Options(estimate_radius_smooth=120))

    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "the one station listed within 120 km (64.4 km away) does not surround the point" in warning["message"]


def test_stations_of_which_those_with_a_value_do_not_surround_the_point_are_told_as_such(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The four listed surround the point, and two of them, on one side of it, give a value."""
    _serve(monkeypatch, AROUND, _on(dict(list(AROUND.items())[:2]), "temperature_air_mean_2m"))

    result = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert result.df.get_column("value").to_list() == [None]
    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "those of the 4 stations listed within 40 km" in warning["message"]
    assert "that gave a value do not surround the point" in warning["message"]


def test_a_station_at_the_point_without_readings_is_told_where_the_others_do_not_surround_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It alone is read, having the whole weight, and the others, all on one side, are not worth reading (GH-5191)."""
    stations = {"00000": (*INSIDE, "Here"), "10001": AROUND["10001"], "10002": AROUND["10002"]}
    _serve(monkeypatch, stations, _on(dict(list(stations.items())[1:]), "temperature_air_mean_2m"))

    result = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert result.df.get_column("value").to_list() == [None]
    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "without those that gave no value, the 3 stations listed within 40 km" in warning["message"]
    assert "do not surround the point" in warning["message"]


@pytest.mark.parametrize("surrounded", [True, False])
def test_under_a_quota_the_warning_speaks_of_the_nearest_stations_it_weighs(
    monkeypatch: pytest.MonkeyPatch, *, surrounded: bool
) -> None:
    """Twelve stations north of the point fill the number; three farther out would surround it (GH-5191)."""
    stations = {f"2{i:04}": (52.05 + 0.002 * i, 7.9 + 0.02 * i, f"N{i}") for i in range(12)}
    if surrounded:
        stations |= {"30000": (51.8, 7.8, "A"), "30001": (51.8, 8.2, "B")}
    else:
        stations |= {"30000": (52.2, 8.0, "A"), "30001": (52.21, 8.1, "B")}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"))
    monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", True)

    _estimate("interpolate", INSIDE, TEMPERATURE)

    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "the nearest of the 14 stations listed within 40 km" in warning["message"]
    assert "only the nearest are weighed" in warning["message"]
    assert "A wider distance" not in warning["message"]
    assert "`summarize` takes the nearest station's value" in warning["message"]


def test_under_a_quota_twelve_listed_are_all_that_are_weighed_and_no_wider_distance_is_advised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station farther out than the twelve would not be weighed (GH-5191)."""
    stations = {f"2{i:04}": (52.05 + 0.002 * i, 7.9 + 0.02 * i, f"N{i}") for i in range(12)}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"))
    monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", True)

    _estimate("interpolate", INSIDE, TEMPERATURE)

    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "A wider distance" not in warning["message"]
    assert "are weighed" not in warning["message"]


def test_under_a_quota_an_empty_station_at_the_point_is_told_though_stations_never_weighed_lie_behind_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The two to the south are the thirteenth and fourteenth nearest, and are never read."""
    stations = {f"2{i:04}": (52.05 + 0.002 * i, 7.9 + 0.02 * i, f"N{i}") for i in range(11)}
    stations |= {"00000": (*INSIDE, "Here"), "30000": (51.8, 7.8, "A"), "30001": (51.8, 8.2, "B")}
    _serve(monkeypatch, stations, _on([s for s in stations if s != "00000"], "temperature_air_mean_2m"))
    monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", True)

    result = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert result.df.get_column("value").to_list() == [None]
    assert len(_told(POINT_NOT_SURROUNDED)) == 1


def test_under_a_quota_empty_stations_in_front_of_others_that_are_never_weighed_are_told_by_neither(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The twelve nearest hold nothing, and the ring behind them is not asked (GH-5191)."""
    near = {
        f"2{i:04}": (52.0 + 0.05 * math.cos(i * math.pi / 6), 8.0 + 0.08 * math.sin(i * math.pi / 6), f"N{i}")
        for i in range(12)
    }
    ring = {"30000": (52.3, 8.0, "A"), "30001": (51.7, 7.7, "B"), "30002": (51.7, 8.3, "C")}
    _serve(monkeypatch, near | ring, _on(ring, "temperature_air_mean_2m"))
    monkeypatch.setattr(DwdObservationRequest, "_station_read_costs_quota", True)

    result = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert result.df.get_column("value").to_list() == [None]
    assert _told(POINT_NOT_SURROUNDED) == []


def test_a_station_left_out_for_its_height_is_named_and_not_counted_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Four are listed within the distance, and the one that would surround the point has no elevation (GH-5191)."""
    stations = {"1": (52.1, 7.9, "A"), "2": (52.1, 8.1, "B"), "3": (52.15, 8.0, "C"), "4": (51.9, 8.0, "D")}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"), elevations={"4": None})

    begin_response()
    _request(TEMPERATURE).interpolate(INSIDE, elevation=100.0)

    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert "the 3 stations listed within 40 km" in warning["message"]
    assert "1 more within that distance is left out, having no elevation" in warning["message"]


def test_stations_that_surround_the_point_but_hold_no_readings_at_one_time_are_told_by_neither(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two neighbouring stations read on one day and the other two on the next: the gaps are the cause."""
    readings = {
        station_id: {"temperature_air_mean_2m": {(DAY, NEXT_DAY)[i // 2]: 10.0 + i}}
        for i, station_id in enumerate(AROUND)
    }
    _serve(monkeypatch, AROUND, readings)

    result = _estimate("interpolate", INSIDE, TEMPERATURE, end=NEXT_DAY)

    assert result.df.get_column("value").to_list() == [None, None]
    assert recorded_warnings() == []


# a parameter with stations of its own on one side of the point, and the stations of another around it (GH-4556)
#: eight stations north of INSIDE, 3 to 29 km away: none of them, nor all, surround it
NORTH = {
    "20001": (52.03, 8.00, "N1"),
    "20002": (52.04, 8.02, "N2"),
    "20003": (52.05, 7.98, "N3"),
    "20004": (52.055, 8.01, "N4"),
    "20005": (52.20, 8.00, "N5"),
    "20006": (52.22, 8.05, "N6"),
    "20007": (52.24, 7.95, "N7"),
    "20008": (52.26, 8.00, "N8"),
}
#: three stations south of it, 32 to 36 km away, further than the eight northern ones: with them they surround it
SOUTH = {"20009": (51.70, 8.0, "S1"), "20010": (51.72, 7.9, "S2"), "20011": (51.68, 8.1, "S3")}
#: four stations close around INSIDE, which with AROUND are eight stations that hold humidity: more than the four it
#: needs and the three it takes in addition, so the eighth is turned away and humidity is finished
CLOSE = {
    "10005": (52.02, 8.03, "c1"),
    "10006": (51.98, 7.97, "c2"),
    "10007": (52.01, 7.96, "c3"),
    "10008": (51.97, 8.04, "c4"),
}
HUMIDITY = "daily/climate_summary/humidity_relative_mean"


def _value_of(result: Any, name: str) -> float | None:  # noqa: ANN401
    return result.df.filter(pl.col("parameter").eq(name)).get_column("value").to_list()[0]


def test_a_parameter_whose_own_stations_lie_on_one_side_keeps_taking_stations_and_has_the_value_it_has_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Humidity's stations surround the point from the start, temperature's do not until the southern ones: GH-4556.

    The walk used to call temperature finished once it had its stations and any four of the request surrounded the
    point, which humidity's did: temperature was null, and with no word. It takes the southern stations now, and has
    the value it has when asked for on its own.
    """
    readings = {
        **_on(NORTH, "temperature_air_mean_2m"),
        **_on(SOUTH, "temperature_air_mean_2m"),
        **_on(AROUND, "humidity_relative_mean"),
        **_on(CLOSE, "humidity_relative_mean"),
    }
    _serve(monkeypatch, {**NORTH, **SOUTH, **AROUND, **CLOSE}, readings)

    together = _estimate("interpolate", INSIDE, TEMPERATURE, HUMIDITY)
    alone = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert _value_of(alone, "temperature_air_mean_2m") is not None
    assert _value_of(together, "temperature_air_mean_2m") == _value_of(alone, "temperature_air_mean_2m")
    assert _value_of(together, "humidity_relative_mean") is not None
    assert recorded_warnings() == []


def test_each_parameter_reads_and_takes_the_stations_it_does_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Temperature reads on to the south; humidity takes none of those stations and none north (GH-4556)."""
    readings = {
        **_on(NORTH, "temperature_air_mean_2m"),
        **_on(SOUTH, "temperature_air_mean_2m"),
        **_on(AROUND, "humidity_relative_mean"),
        **_on(CLOSE, "humidity_relative_mean"),
    }
    _serve(monkeypatch, {**NORTH, **SOUTH, **AROUND, **CLOSE}, readings)
    downloaded = _downloaded(monkeypatch)

    def walk(*parameters: str) -> tuple[set[str], dict[str, set[str]]]:
        downloaded.clear()
        result = _estimate("interpolate", INSIDE, *parameters)
        taken = {name: set(ids) for name, ids in result.df.select("parameter", "taken_station_ids").iter_rows()}
        return set(downloaded), taken

    read_for_humidity, taken_for_humidity = walk(HUMIDITY)
    read_for_temperature, taken_for_temperature = walk(TEMPERATURE)
    read_together, taken = walk(TEMPERATURE, HUMIDITY)

    assert read_together == read_for_temperature | read_for_humidity
    assert taken == {**taken_for_temperature, **taken_for_humidity}
    assert taken["temperature_air_mean_2m"] & set(SOUTH)
    assert not taken["humidity_relative_mean"] & (set(SOUTH) | set(NORTH))


def test_a_station_that_holds_two_parameters_is_asked_about_the_stations_of_each(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Humidity is held at the four northernmost stations too: its stations surround the point, temperature's do not.

    At the last of them humidity (asked first, still taking its three additional stations) has a group of its own and
    temperature, which has taken its own three, has none: what is asked of one is not what is asked of the other, so
    the answer is kept per set of stations, and temperature goes on to the southern ones.
    """
    far_north = [k for k in NORTH if k > "20004"]
    readings = {
        **_on(NORTH, "temperature_air_mean_2m"),
        **_on(SOUTH, "temperature_air_mean_2m"),
        **_on(CLOSE, "humidity_relative_mean"),
    }
    for station_id in far_north:
        readings[station_id] = {**readings[station_id], "humidity_relative_mean": {DAY: 40.0 + int(station_id[-1])}}
    _serve(monkeypatch, {**NORTH, **SOUTH, **CLOSE}, readings)

    together = _estimate("interpolate", INSIDE, HUMIDITY, TEMPERATURE)
    alone = _estimate("interpolate", INSIDE, TEMPERATURE)

    assert _value_of(alone, "temperature_air_mean_2m") is not None
    assert _value_of(together, "temperature_air_mean_2m") == _value_of(alone, "temperature_air_mean_2m")
    assert recorded_warnings() == []


def _downloaded(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Give the list the ids of the stations a download is made for are put into, in the order of the downloads."""
    downloaded: list[str] = []
    served = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: DwdObservationValues, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        downloaded.append(station_id)
        return served(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    return downloaded


def test_a_parameter_that_can_take_no_station_further_out_does_not_keep_the_walk_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Precipitation has 15 km and stations only north of the point, so it has no group and never finishes.

    The stations beyond 15 km, 24 of them, are no stations it can take: the walk reads what the parameters read alone.
    """
    far = {
        f"4{i:03d}": (52.0 + 0.30 * math.cos(math.pi * i / 12), 8.0 + 0.48 * math.sin(math.pi * i / 12), f"F{i}")
        for i in range(24)
    }
    north = {
        **{k: v for k, v in NORTH.items() if k <= "20004"},
        "20005": (52.07, 8.00, "N5"),
        "20006": (52.08, 8.03, "N6"),
        "20007": (52.09, 7.97, "N7"),
        "20008": (52.10, 8.00, "N8"),
    }
    stations = {**north, **AROUND, **CLOSE, **far}
    readings = {
        **_on(north, "precipitation_amount"),
        **_on(AROUND, "temperature_air_mean_2m"),
        **_on(CLOSE, "temperature_air_mean_2m"),
        **_on(far, "temperature_air_mean_2m", "precipitation_amount"),
    }
    _serve(monkeypatch, stations, readings)
    downloaded = _downloaded(monkeypatch)
    options = Options(estimate_radius={"precipitation_amount": 15.0})

    def read(*parameters: str) -> set[str]:
        downloaded.clear()
        _estimate("interpolate", INSIDE, *parameters, options=options)
        return set(downloaded)

    together = read(TEMPERATURE, PRECIPITATION)
    alone = read(TEMPERATURE) | read(PRECIPITATION)

    assert together <= alone
    assert len(together) < len(stations)
    # precipitation, with no group of its own within 15 km, is told as such, where it was silent when it was null
    assert [w["parameter"] for w in _told(POINT_NOT_SURROUNDED)] == [PRECIPITATION]


def test_the_loss_of_a_station_read_after_the_walk_was_done_by_the_radius_is_not_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The walk is done once temperature is finished and precipitation, with 15 km, has no station left to take.

    Precipitation has four stations north of the point within 15 km and no group, so it never finishes; the station
    after them, 22 km out, has lost its file. That station was read once the answer was complete, and the answer is
    not made of it: what it lost is not told (`source-data-left-out`), as for a station read after the answer was done
    by a finished parameter.
    """
    from tests.ui.test_surface_parity import _withdrawing  # noqa: PLC0415

    near_north = {k: v for k, v in NORTH.items() if k <= "20004"}
    stations = {**NORTH, **AROUND, **CLOSE}
    readings = {
        **_on(near_north, "precipitation_amount"),
        **_on({k: v for k, v in NORTH.items() if k > "20004"}, "precipitation_amount"),
        **_on(AROUND, "temperature_air_mean_2m"),
        **_on(CLOSE, "temperature_air_mean_2m"),
    }
    _serve(monkeypatch, stations, readings)
    _withdrawing(monkeypatch, "20005")
    options = Options(estimate_radius={"precipitation_amount": 15.0})

    _estimate("interpolate", INSIDE, TEMPERATURE, PRECIPITATION, options=options)

    assert [w for w in recorded_warnings() if w["code"] in ("source-data-left-out", "file-skipped")] == []


def test_a_station_exactly_at_the_radius_is_still_taken_and_the_walk_does_not_stop_before_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The radius is the distance of the farthest of the four stations around the point: it is within it.

    A parameter is out of range only for a station beyond its radius, so the walk goes on to that one.
    """
    _serve(monkeypatch, AROUND, _on(AROUND, "temperature_air_mean_2m"))
    ranked = _request(TEMPERATURE).filter_by_distance(latlon=INSIDE, distance=40)
    distances = dict(zip(ranked.df.get_column("station_id"), ranked.df.get_column("distance"), strict=True))
    farthest = max(distances, key=distances.__getitem__)
    options = Options(estimate_radius={"temperature_air_mean_2m": distances[farthest]})

    result = _estimate("interpolate", INSIDE, TEMPERATURE, options=options)

    assert _value_of(result, "temperature_air_mean_2m") is not None
    assert farthest in result.df.get_column("taken_station_ids").to_list()[0]
    assert recorded_warnings() == []


#: four stations around INSIDE, 27 to 28 km away: further out than the eight stations that finish temperature, within
#: the 40 km of temperature and of precipitation (20 km times 2 at daily resolution) alike
RING = {
    "50001": (52.25, 8.00, "R1"),
    "50002": (52.00, 8.40, "R2"),
    "50003": (51.75, 8.00, "R3"),
    "50004": (52.00, 7.60, "R4"),
}


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_parameter_whose_stations_are_all_further_out_holds_the_walk_open_and_has_the_value_it_has_alone(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Temperature is finished by the eight stations near the point, precipitation is held by the four of the ring.

    The walk used to end at the first station after the eight: precipitation had met no station, so it had no entry
    and held nothing open, and came back with no value where the stations within its distance hold one (GH-4567).
    """
    readings = {
        **_on(AROUND, "temperature_air_mean_2m"),
        **_on(CLOSE, "temperature_air_mean_2m"),
        **_on(RING, "precipitation_amount"),
    }
    _serve(monkeypatch, {**AROUND, **CLOSE, **RING}, readings)

    together = _estimate(estimate, INSIDE, TEMPERATURE, PRECIPITATION)
    alone = _estimate(estimate, INSIDE, PRECIPITATION)
    alone_temperature = _estimate(estimate, INSIDE, TEMPERATURE)

    assert _value_of(alone, "precipitation_amount") is not None
    # with the walk ended early the parameter has no rows at all
    assert not together.df.filter(pl.col("parameter").eq("precipitation_amount")).is_empty()
    assert _value_of(together, "precipitation_amount") == _value_of(alone, "precipitation_amount")
    assert _value_of(together, "temperature_air_mean_2m") == _value_of(alone_temperature, "temperature_air_mean_2m")
    assert recorded_warnings() == []


def test_parameters_held_by_the_same_stations_are_read_once_and_no_further_station_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Three parameters of the eight stations near the point: their neighbours are read, none of the ring beyond."""
    names = ("temperature_air_mean_2m", "humidity_relative_mean", "precipitation_amount")
    eight = {**AROUND, **CLOSE}
    _serve(monkeypatch, {**eight, **RING}, {**_on(eight, *names), **_on(RING, *names)})
    downloaded = _downloaded(monkeypatch)

    _estimate("interpolate", INSIDE, TEMPERATURE, HUMIDITY, PRECIPITATION)

    assert set(downloaded) <= set(eight)
    # once for each station, the one dataset of the three parameters
    assert len(downloaded) == len(set(downloaded))


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_parameter_that_no_station_within_its_radius_holds_does_not_keep_the_walk_reading(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Precipitation has 40 km and every station within it holds only temperature: it is waited for no further.

    The stations are in its radius, so the walk reads on to the end of it, as precipitation does asked alone; but
    stations beyond 40 km, which the 90 km of temperature ranks, are no stations it waits for.
    """
    beyond = {
        f"6{i:03d}": (52.0 + 0.5 * math.cos(math.pi * i / 3), 8.0 + 0.8 * math.sin(math.pi * i / 3), f"B{i}")
        for i in range(6)
    }
    readings = {
        **_on(AROUND, "temperature_air_mean_2m"),
        **_on(CLOSE, "temperature_air_mean_2m"),
        **_on(beyond, "temperature_air_mean_2m"),
    }
    _serve(monkeypatch, {**AROUND, **CLOSE, **beyond}, readings)
    downloaded = _downloaded(monkeypatch)
    options = Options(estimate_radius={"temperature_air_mean_2m": 90.0})

    def read(*parameters: str) -> set[str]:
        downloaded.clear()
        _estimate(estimate, INSIDE, *parameters, options=options)
        return set(downloaded)

    together = read(TEMPERATURE, PRECIPITATION)
    alone = read(TEMPERATURE) | read(PRECIPITATION)

    # precipitation holds the walk to 40 km, which is as far as the eight stations near the point: the six beyond it
    # are read for nothing but the one that tells the walk it is done, as when the parameters are asked alone
    assert together <= alone
    assert len(together) < len(AROUND) + len(CLOSE) + len(beyond)


#: ECCC lists a station from the day of its first value of the whole list, not of the parameter: 27174 lists 2013 and
#: holds precipitation from 2007, so its list says nothing of the window (`_station_list_bounds_hold = False`)
ECCC = "hourly/data/precipitation_amount"
ECCC_WINDOW = (dt.datetime(2010, 6, 1, tzinfo=UTC), dt.datetime(2010, 6, 2, tzinfo=UTC))


def _eccc_list(monkeypatch: pytest.MonkeyPatch, *starts: dt.datetime) -> None:
    """Serve two ECCC stations near 49.0 N 123.0 W, listed from `starts`."""
    from wetterdienst.provider.eccc.observation import EcccObservationRequest  # noqa: PLC0415

    frame = pl.DataFrame(
        {
            "resolution": ["hourly"] * 2,
            "dataset": ["data"] * 2,
            "station_id": ["27174", "11111"],
            "start_timestamp": list(starts),
            "end_timestamp": [None, None],
            "latitude": [49.0, 49.1],
            "longitude": [-123.0, -123.1],
            "elevation": [10.0, 10.0],
            "name": ["A", "B"],
            "state": ["BC", "BC"],
        },
        schema_overrides={"end_timestamp": pl.Datetime(time_zone="UTC")},
    )
    monkeypatch.setattr(EcccObservationRequest, "_all", lambda _self: frame.lazy())


def _eccc_request() -> Any:  # noqa: ANN401
    from wetterdienst.provider.eccc.observation import EcccObservationRequest  # noqa: PLC0415

    return EcccObservationRequest(
        parameters=ECCC, start=ECCC_WINDOW[0], end=ECCC_WINDOW[1], settings=Settings(cache_disable=True)
    )


def test_a_network_whose_list_bounds_state_nothing_is_not_cut_to_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both stations are held, with or without the check of the number that REST and MCP set."""
    from wetterdienst.core.util import hold_stations_in_reach  # noqa: PLC0415

    _eccc_list(monkeypatch, dt.datetime(2013, 12, 10, tzinfo=UTC), dt.datetime(1950, 1, 1, tzinfo=UTC))
    request = _eccc_request()
    ranked = request.filter_by_distance(latlon=(49.0, -123.0), distance=40)
    assert request._station_list_bounds_hold is False  # noqa: SLF001

    library = hold_stations_in_reach(request, ranked, _estimated(request))
    counted: list[int] = []
    request._check_reach = lambda stations: counted.append(stations.df.get_column("station_id").n_unique())  # noqa: SLF001
    checked = hold_stations_in_reach(request, ranked, _estimated(request))

    assert library.df.get_column("station_id").to_list() == ["27174", "11111"]
    assert checked.df.get_column("station_id").to_list() == ["27174", "11111"]
    assert counted == [2]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_network_whose_list_bounds_state_nothing_is_told_alike_on_every_surface(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Both stations list 2013 and the window is 2010: not cut, so the nearest is named, not "no record"."""
    _eccc_list(monkeypatch, dt.datetime(2013, 12, 10, tzinfo=UTC), dt.datetime(2013, 12, 10, tzinfo=UTC))
    point = (50.0, -123.0)
    arguments = {
        "provider": "eccc",
        "network": "observation",
        "parameters": ECCC,
        "latitude": str(point[0]),
        "longitude": str(point[1]),
        "timestamp": "2010-06-01/2010-06-02",
    }

    told = _surfaces(lambda: getattr(_eccc_request(), estimate)(point), arguments, estimate)

    (warning,) = told["rest"]
    assert warning["code"] == NO_STATION_WITHIN_DISTANCE
    assert "The nearest station with a record in the window, 11111 (B), is" in warning["message"]
    assert "No station of the list has a record in the window" not in warning["message"]
    assert told["cli"] == told["rest"] == told["mcp"] == told["library"]


def test_a_parameter_with_no_group_of_its_own_in_reach_is_told_as_such_whatever_the_others_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Temperature has eight stations, all north of the point, and humidity four around it: the ordinary warning."""
    readings = {
        **_on(NORTH, "temperature_air_mean_2m"),
        **_on(AROUND, "humidity_relative_mean"),
    }
    _serve(monkeypatch, {**NORTH, **AROUND}, readings)

    result = _estimate("interpolate", INSIDE, TEMPERATURE, HUMIDITY)

    assert _value_of(result, "temperature_air_mean_2m") is None
    assert _value_of(result, "humidity_relative_mean") is not None
    (warning,) = _told(POINT_NOT_SURROUNDED)
    assert warning["parameter"] == TEMPERATURE
    message = warning["message"]
    # the four of humidity are listed for temperature too, whose dataset they are of, and have none of it
    assert "those of the 12 stations listed within 40 km (the nearest 3.3 km away) that gave a value" in message


def test_a_parameter_whose_stations_surround_the_point_but_not_at_one_time_is_told_by_neither(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The four around the point each read on one day only, six more stand north-east: the gaps are the cause."""
    east = {
        "30001": (52.10, 8.10, "E1"),
        "30002": (52.11, 8.12, "E2"),
        "30003": (52.12, 8.14, "E3"),
        "30004": (52.13, 8.16, "E4"),
        "30005": (52.14, 8.18, "E5"),
        "30006": (52.15, 8.20, "E6"),
    }
    days = (DAY, NEXT_DAY)
    readings = {
        **{station_id: {"temperature_air_mean_2m": {days[i // 2]: 10.0 + i}} for i, station_id in enumerate(AROUND)},
        **{station_id: {"temperature_air_mean_2m": {DAY: 20.0 + i}} for i, station_id in enumerate(east)},
    }
    _serve(monkeypatch, {**AROUND, **east}, readings)

    result = _estimate("interpolate", INSIDE, TEMPERATURE, end=NEXT_DAY)

    assert result.df.get_column("value").drop_nulls().is_empty()
    assert recorded_warnings() == []


def _utm(point: tuple[float, float]) -> dict[str, float]:
    import utm  # noqa: PLC0415

    utm_x, utm_y = utm.from_latlon(*point)[:2]
    return {"utm_x": utm_x, "utm_y": utm_y}


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_an_answer_that_has_values_carries_neither_code(monkeypatch: pytest.MonkeyPatch, estimate: str) -> None:
    """Four stations around the point with a reading each: a value, and nothing said."""
    _serve(monkeypatch, AROUND, _on(AROUND, "temperature_air_mean_2m"))

    result = _estimate(estimate, INSIDE, TEMPERATURE)

    assert result.df.get_column("value").drop_nulls().len() == 1
    assert recorded_warnings() == []


def test_an_interpolation_answered_at_one_timestamp_is_not_told_for_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """Some row has a value: the parameter is answered, and nothing is said of the null one."""
    readings = _on(AROUND, "temperature_air_mean_2m", days=(DAY, NEXT_DAY))
    del readings["10004"]["temperature_air_mean_2m"][DAY]
    _serve(monkeypatch, AROUND, readings)

    result = _estimate("interpolate", INSIDE, TEMPERATURE, end=NEXT_DAY)

    assert result.df.get_column("value").drop_nulls().len() == 1
    assert recorded_warnings() == []


def test_the_library_logs_the_warning_as_it_does_every_one_without_a_response(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """No response being built (`begin_response` not called): a log line at WARNING, carrying the code."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    with caplog.at_level("WARNING"):
        _request(TEMPERATURE).summarize(POINT)

    assert [record.response_warning for record in caplog.records if hasattr(record, "response_warning")] == [
        NO_STATION_WITHIN_DISTANCE
    ]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_network_without_positions_is_told_by_its_own_code_and_not_as_out_of_reach(estimate: str) -> None:
    """`dwd/pollen` gives its regions no position: `positions-unavailable` says so, and no distance is "too short"."""
    from wetterdienst.provider.dwd.pollen import DwdPollenRequest  # noqa: PLC0415

    begin_response()
    request = DwdPollenRequest(
        parameters=[("daily", "data", "pollen_load_birch")],
        start=dt.datetime(2026, 11, 17, tzinfo=UTC),
        end=dt.datetime(2026, 11, 19, tzinfo=UTC),
        settings=Settings(cache_disable=True),
    )

    getattr(request, estimate)(INSIDE)

    # a pollen class is given for regions that have no position, so no estimate covers it (GH-4768): both answer empty
    # before they rank a station (GH-4808), say so, and tell too that the regions have no position, which needs no list
    assert [w["code"] for w in recorded_warnings()] == [PARAMETER_NOT_ESTIMATED, "positions-unavailable"]


# --- every surface -----------------------------------------------------------------------------------------------


def _arguments(parameters: str, point: tuple[float, float], extra: Mapping[str, str] | None = None) -> dict[str, str]:
    return {
        "provider": "dwd",
        "network": "observation",
        "parameters": parameters,
        "latitude": str(point[0]),
        "longitude": str(point[1]),
        "timestamp": "2024-07-10",
        **(extra or {}),
    }


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_warning_is_told_alike_on_the_library_the_command_line_rest_and_the_tool(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The four carry the one warning, and REST names its code in the header."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    told = _surfaces(
        lambda: getattr(_request(TEMPERATURE), estimate)(POINT),
        _arguments(TEMPERATURE, POINT),
        estimate,
    )

    (warning,) = told["rest"]
    assert warning["code"] == NO_STATION_WITHIN_DISTANCE
    assert "`estimate_radius_smooth`" in warning["message"]
    assert told["cli"] == told["rest"] == told["mcp"] == told["library"]
    assert told["header"] == [{"code": NO_STATION_WITHIN_DISTANCE}]


def test_rest_answers_an_empty_list_with_the_warning_and_the_widened_answer_with_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The flow of the benchmark's task: no station within 40 km, then 120 km and a null row, each says what it is."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    client = TestClient(restapi.app, raise_server_exceptions=False)

    first = client.get("/api/interpolate", params=_arguments(TEMPERATURE, POINT)).json()
    widened = client.get(
        "/api/interpolate",
        params=_arguments(TEMPERATURE, POINT, {"estimate_radius_smooth": "120"}),
    ).json()

    assert first["values"] == []
    assert [w["code"] for w in first["metadata"]["warnings"]] == [NO_STATION_WITHIN_DISTANCE]
    assert [row["value"] for row in widened["values"]] == [None]
    assert [w["code"] for w in widened["metadata"]["warnings"]] == [POINT_NOT_SURROUNDED]


def test_the_point_not_surrounded_warning_is_told_alike_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The distance is the host's default here (`WD_TS_ESTIMATE_RADIUS_SMOOTH`), which every surface reads."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    monkeypatch.setenv("WD_TS_ESTIMATE_RADIUS_SMOOTH", "120")

    told = _surfaces(
        lambda: _request(TEMPERATURE).interpolate(POINT),
        _arguments(TEMPERATURE, POINT),
        "interpolate",
    )

    (warning,) = told["rest"]
    assert warning["code"] == POINT_NOT_SURROUNDED
    assert "the 4 stations listed within 120 km" in warning["message"]
    assert told["cli"] == told["rest"] == told["mcp"] == told["library"]
    assert told["header"] == [{"code": POINT_NOT_SURROUNDED}]


# --- a parameter an estimate does not cover (GH-4768, GH-4812) -----------------------------------------------------

#: a category: no quantity to blend, so an interpolation leaves it out, but a summary answers it with the nearest value
FORM = "daily/climate_summary/precipitation_form"
#: a count, the same
COUNT = "annual/weather_phenomena/count_weather_type_fog"
#: what neither covers: an angle the station computes from its own position, and an offset of the same kind
ZENITH = "hourly/solar/sun_zenith_angle"
OFFSET = "hourly/solar/true_local_time_offset"
#: what each estimate leaves out, a first and a second
UNCOVERED = {"interpolate": (FORM, COUNT), "summarize": (ZENITH, OFFSET)}
VERB = {"interpolate": "interpolated", "summarize": "summarized"}


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_parameter_an_estimate_does_not_cover_is_told_and_the_answer_is_empty(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Asked alone it was an empty 200 with no word: now one warning names it and points to `stations`, `values`."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))
    left_out = UNCOVERED[estimate][0]

    result = _estimate(estimate, INSIDE, left_out)

    assert result.df.is_empty()
    (warning,) = recorded_warnings()
    assert warning["code"] == PARAMETER_NOT_ESTIMATED
    assert warning["parameter"] == left_out
    assert warning["message"].startswith(f"{left_out} cannot be {VERB[estimate]} and is left out of the answer")
    assert "Ask `stations`" in warning["message"]
    assert "then `values`" in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_parameter_that_is_covered_keeps_its_row_and_only_the_other_is_named(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The temperature comes back, the other is told, and the warning is one for the request, not one per station."""
    _serve(monkeypatch, AROUND, _on(AROUND, "temperature_air_mean_2m", "precipitation_form"))
    left_out = UNCOVERED[estimate][0]

    result = _estimate(estimate, INSIDE, left_out, TEMPERATURE)

    assert result.df.get_column("parameter").unique().to_list() == ["temperature_air_mean_2m"]
    (warning,) = recorded_warnings()
    assert warning["code"] == PARAMETER_NOT_ESTIMATED
    assert left_out in warning["message"]
    assert TEMPERATURE not in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_several_parameters_are_named_in_one_warning_with_no_single_parameter(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Both are in the one text, and the warning is about no one of them."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))
    first, second = UNCOVERED[estimate]

    _estimate(estimate, INSIDE, first, second)

    (warning,) = recorded_warnings()
    assert "parameter" not in warning
    assert f"{first}, {second} cannot be" in warning["message"]
    assert "are left out of the answer" in warning["message"]
    assert "then `values` for them" in warning["message"]


@pytest.mark.parametrize(
    ("estimate", "dataset"), [("interpolate", "daily/climate_summary"), ("summarize", "hourly/solar")]
)
def test_a_dataset_asked_for_whole_names_the_parameters_of_it_that_are_left_out(
    monkeypatch: pytest.MonkeyPatch, estimate: str, dataset: str
) -> None:
    """A whole dataset spells no parameter, and the ones left out are told all the same, those covered not."""
    _serve(monkeypatch, AROUND, _on(AROUND, "temperature_air_mean_2m"))

    _estimate(estimate, INSIDE, dataset)

    (warning,) = _told(PARAMETER_NOT_ESTIMATED)
    assert UNCOVERED[estimate][0] in warning["message"]
    assert TEMPERATURE not in warning["message"]
    assert "radiation_global" not in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_parameter_that_is_covered_is_not_told_as_not_estimated(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The quantities a request estimates carry no such warning, with a value or with none in reach."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    _estimate(estimate, POINT, TEMPERATURE)

    assert _told(PARAMETER_NOT_ESTIMATED) == []


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_warning_is_told_alike_on_every_surface_and_the_answer_stays_a_200(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The library, the command line, REST and the tool carry the one warning; REST names its code in the header."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))
    left_out = UNCOVERED[estimate][0]

    told = _surfaces(
        lambda: getattr(_request(left_out), estimate)(INSIDE),
        _arguments(left_out, INSIDE),
        estimate,
    )

    (warning,) = told["rest"]
    assert warning["code"] == PARAMETER_NOT_ESTIMATED
    assert warning["parameter"] == left_out
    assert told["cli"] == told["rest"] == told["mcp"] == told["library"]
    assert told["header"] == [{"code": PARAMETER_NOT_ESTIMATED}]


# --- the summary answers what an interpolation cannot (GH-4812) --------------------------------------------------

#: nearer to the east station (6.8 km) than to the west one (14 km)
NEAR_EAST = (52.0, 8.05)


def _categories() -> dict[str, dict[str, Any]]:
    """Give the four stations a precipitation form each, apart enough to tell whose one is taken."""
    return {
        station_id: {
            "precipitation_form": {DAY: float(form)},
        }
        for station_id, form in (("10001", 1), ("10002", 3), ("10003", 6), ("10004", 7))
    }


def test_a_summary_takes_the_value_of_the_nearest_station_of_a_category_and_a_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`precipitation_form` comes back as the nearest station has it, taken whole and never blended."""
    _serve(monkeypatch, AROUND, _categories())

    form = _estimate("summarize", NEAR_EAST, FORM).df.row(0, named=True)

    assert (form["parameter"], form["value"], form["taken_station_id"]) == ("precipitation_form", 3.0, "10002")
    assert _told(PARAMETER_NOT_ESTIMATED) == []


def test_a_summary_takes_the_count_of_the_nearest_station_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """A count of days of the year is the station's own, not the mean of the stations around."""
    year = dt.datetime(2024, 1, 1, tzinfo=UTC)
    counts = {
        station_id: {"count_weather_type_fog": {year: float(count)}}
        for station_id, count in (("10001", 11), ("10002", 13), ("10003", 16), ("10004", 17))
    }
    _serve(monkeypatch, AROUND, counts, resolution="annual", dataset="weather_phenomena")
    begin_response()
    request = DwdObservationRequest(parameters=[COUNT], start=year, end=year, settings=Settings(cache_disable=True))

    count = request.summarize(NEAR_EAST).df.row(0, named=True)

    assert (count["parameter"], count["value"], count["taken_station_id"]) == ("count_weather_type_fog", 13.0, "10002")
    assert _told(PARAMETER_NOT_ESTIMATED) == []


def test_an_interpolation_still_leaves_the_category_out_and_says_a_summary_answers_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same request to `interpolate` is empty, and the warning names `summarize` for what it can answer."""
    _serve(monkeypatch, AROUND, _categories())

    result = _estimate("interpolate", NEAR_EAST, FORM)

    assert result.df.is_empty()
    (warning,) = recorded_warnings()
    assert "cannot be interpolated" in warning["message"]
    assert f"`summarize` answers {FORM} with the value of the nearest station." in warning["message"]


def test_the_summary_hint_names_only_what_a_summary_covers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Of two parameters an interpolation leaves out, the one a summary leaves out too is not offered to it."""
    _serve(monkeypatch, AROUND, _categories())

    _estimate("interpolate", NEAR_EAST, FORM, ZENITH)

    (warning,) = recorded_warnings()
    assert f"`summarize` answers {FORM} with" in warning["message"]
    assert f"`summarize` answers {FORM}, {ZENITH}" not in warning["message"]
    assert ZENITH in warning["message"].split("`summarize` answers")[0]


def test_a_category_is_summarized_within_the_radius_of_its_class(monkeypatch: pytest.MonkeyPatch) -> None:
    """A form of precipitation decorrelates as precipitation does: 20 km at hourly resolution, the table's class."""
    options = Options()

    assert options.estimate_radius_for("precipitation_form", "hourly") == 20.0
    assert options.estimate_radius_for("uv_index_max", "hourly") == 40.0
    assert options.estimate_radius_for("count_days_frost", "monthly") == 40.0
    # a category outside the radius of its class is not taken from a station beyond it
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "precipitation_form"))
    result = _estimate("summarize", POINT, FORM, options=Options(estimate_radius_patchy=5))
    assert result.df.is_empty()
    (warning,) = _told(NO_STATION_WITHIN_DISTANCE)
    assert "set by `estimate_radius_patchy`" in warning["message"]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_request_of_only_uncovered_parameters_ranks_no_station_and_reads_no_value(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The answer is empty and the warning told before the station list is built, a station ranked or a value read."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))

    def never(*_: object, **__: object) -> None:
        msg = "reached the stations"
        raise AssertionError(msg)

    monkeypatch.setattr(DwdObservationRequest, "_all", never)
    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", never)
    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", never)
    reached: list[int] = []
    begin_response()
    request = _request(*UNCOVERED[estimate])
    request._check_reach = lambda stations: reached.append(stations.df.get_column("station_id").n_unique())  # noqa: SLF001

    result = getattr(request, estimate)(INSIDE)

    assert result.df.is_empty()
    assert result.stations.df.is_empty()
    # the columns of the network's own stations, so that one of them can still be selected
    base = list(request._base_columns)  # noqa: SLF001
    assert result.stations.df.columns[: len(base)] == base
    assert reached == []
    assert [w["code"] for w in recorded_warnings()] == [PARAMETER_NOT_ESTIMATED]


def test_a_station_named_by_id_is_still_looked_up_but_no_station_is_ranked_or_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`*_by_station_id` needs the station's position, so the list is built, and then the answer is empty."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))

    def never(*_: object, **__: object) -> None:
        msg = "reached the stations"
        raise AssertionError(msg)

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", never)
    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", never)
    begin_response()

    result = _request(FORM).interpolate_by_station_id("10001")

    assert result.df.is_empty()
    assert [w["code"] for w in recorded_warnings()] == [PARAMETER_NOT_ESTIMATED]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_the_radius_and_the_count_of_stations_read_the_parameters_that_are_estimated_alone(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """A radius of 500 km for a parameter left out does not widen the ranking, so REST and MCP count nothing of it."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    left_out = UNCOVERED[estimate][0].rsplit("/", 1)[1]
    reached: list[int] = []
    begin_response()
    request = _request(UNCOVERED[estimate][0], TEMPERATURE, options=Options(estimate_radius={left_out: 500.0}))
    request._check_reach = lambda stations: reached.append(stations.df.get_column("station_id").n_unique())  # noqa: SLF001

    getattr(request, estimate)(POINT)

    # the four stations are 64 to 105 km away: the 40 km of the temperature reaches none of them
    assert reached == [0]
    assert {w["code"] for w in recorded_warnings()} == {PARAMETER_NOT_ESTIMATED, NO_STATION_WITHIN_DISTANCE}


def _answers(arguments: dict[str, str], estimate: str) -> dict[str, dict[str, Any]]:
    """Ask the command line, REST and the MCP tool the same estimate, and give the JSON each answers."""
    import asyncio  # noqa: PLC0415
    import json  # noqa: PLC0415

    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    result = CliRunner().invoke(
        cli, [estimate, *(f"--{key}={value}" for key, value in arguments.items()), "--with-metadata=true"]
    )
    assert result.exit_code == 0, result.output
    rest = TestClient(restapi.app, raise_server_exceptions=False).get(f"/api/{estimate}", params=arguments)
    assert rest.status_code == 200, rest.text

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as client:
            return (await client.call_tool(estimate, {**arguments, "format": "json"})).structured_content

    answer = asyncio.run(call())
    return {"cli": json.loads(result.stdout), "rest": rest.json(), "mcp": answer.get("result", answer)}


def test_a_category_is_summarized_and_not_interpolated_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command line, REST and the tool answer `summarize` with the nearest form, `interpolate` with none."""
    _serve(monkeypatch, AROUND, _categories())
    arguments = _arguments(FORM, NEAR_EAST)

    summarized = _answers(arguments, "summarize")
    interpolated = _answers(arguments, "interpolate")

    for surface, answer in summarized.items():
        assert [(row["value"], row["taken_station_id"]) for row in answer["values"]] == [(3.0, "10002")], surface
        assert answer["metadata"]["warnings"] == [], surface
    for surface, answer in interpolated.items():
        assert answer["values"] == [], surface
        assert [w["code"] for w in answer["metadata"]["warnings"]] == [PARAMETER_NOT_ESTIMATED], surface
        assert "`summarize` answers" in answer["metadata"]["warnings"][0]["message"], surface


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_request_of_only_uncovered_parameters_is_no_row_limit_refusal(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """REST counted the rows of a parameter that has none: a long window of one was a 400 and no warning (GH-4808)."""
    _serve(monkeypatch, AROUND, _on(AROUND, "precipitation_form"))
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "100")
    client = TestClient(restapi.app, raise_server_exceptions=False)
    left_out = UNCOVERED[estimate][0]
    long_window = {"timestamp": "2020-01-01/2024-12-31"}

    covered = client.get(f"/api/{estimate}", params=_arguments(TEMPERATURE, POINT, long_window))
    uncovered = client.get(f"/api/{estimate}", params=_arguments(left_out, POINT, long_window))
    mixed = client.get(f"/api/{estimate}", params=_arguments(f"{left_out},{TEMPERATURE}", POINT, long_window))

    # the readings of the estimated parameter are counted, the ones left out are not
    assert covered.status_code == mixed.status_code == 400
    assert uncovered.status_code == 200, uncovered.text
    assert uncovered.json()["values"] == []
    assert [w["code"] for w in uncovered.json()["metadata"]["warnings"]] == [PARAMETER_NOT_ESTIMATED]
    assert mixed.json()["limit"] == "rows"


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_an_infinite_radius_still_reaches_every_station(monkeypatch: pytest.MonkeyPatch, estimate: str) -> None:
    """`filter_by_distance` refuses an infinite distance (GH-4770); the options' radius is capped for the ranking."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))

    result = _estimate(estimate, POINT, TEMPERATURE, options=Options(estimate_radius_smooth=math.inf))

    assert not result.df.is_empty()
    assert _told(NO_STATION_WITHIN_DISTANCE) == []


def test_the_warning_is_told_before_the_ranking_can_refuse_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refusal of the ranking (REST and MCP count the stations) leaves the warning recorded, not lost with it."""
    _serve(monkeypatch, AROUND, _on(AROUND, "temperature_air_mean_2m"))

    def refuse(*_: object, **__: object) -> None:
        msg = "too many stations"
        raise RuntimeError(msg)

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", refuse)
    begin_response()
    with pytest.raises(RuntimeError, match="too many"):
        _request(FORM, TEMPERATURE).interpolate(INSIDE)

    assert [w["code"] for w in recorded_warnings()] == [PARAMETER_NOT_ESTIMATED]


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_nan_radius_is_not_taken_for_a_distance_the_caller_gave(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """The options do not refuse NaN; it is read as unbounded, as before, and not refused as a NaN `distance`."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m"))
    options = Options(estimate_radius={"temperature_air_mean_2m": math.nan})

    result = _estimate(estimate, POINT, TEMPERATURE, options=options)

    assert not result.df.is_empty()


def test_a_nan_radius_after_another_does_not_cut_the_ranking_to_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """`max(40, nan)` is 40: the NaN radius is unbounded wherever it stands, so the station 64 km away is ranked."""
    _serve(monkeypatch, SOUTH_EAST, _on(SOUTH_EAST, "temperature_air_mean_2m", "precipitation_amount"))
    options = Options(estimate_radius={"precipitation_amount": math.nan})

    result = _estimate("summarize", POINT, TEMPERATURE, PRECIPITATION, options=options)

    assert result.df.get_column("parameter").unique().to_list() == ["precipitation_amount"]


# --- a dataset without a covered parameter (GH-4827) -------------------------------------------------------------


def _serve_two_datasets(monkeypatch: pytest.MonkeyPatch, lists: Mapping[tuple[str, str], list[dict]]) -> list[tuple]:
    """Serve a station list of several datasets, and give the (station, dataset) pairs read from it.

    `lists` gives the stations of each (resolution, dataset) as `station_id`, position and elevation. Every station
    read has a temperature of 15 on `DAY`.
    """
    rows = [
        {
            "resolution": resolution,
            "dataset": dataset,
            "start_timestamp": dt.datetime(1850, 1, 1, tzinfo=UTC),
            **station,
        }
        for (resolution, dataset), stations in lists.items()
        for station in stations
    ]
    frame = pl.DataFrame(rows).with_columns(
        pl.lit(None, pl.Datetime(time_zone="UTC")).alias("end_timestamp"),
        pl.col("station_id").alias("name"),
        pl.lit("X").alias("state"),
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: frame.lazy())
    read: list[tuple] = []

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        found = getattr(parameter_or_dataset, "dataset", parameter_or_dataset)
        read.append((station_id, f"{found.resolution.name}/{found.name}"))
        return pl.DataFrame(
            {
                "timestamp": [DAY],
                "parameter": [
                    next((p for p in found if p.name == "temperature_air_mean_2m"), next(iter(found))).name_original
                ],
                "value": [15.0],
                "quality_flags": ["1"],
                "resolution": [found.resolution.name],
                "dataset": [found.name],
            }
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    return read


def _listed(station_id: str, latitude: float, longitude: float, elevation: float | None = 10.0) -> dict:
    return {"station_id": station_id, "latitude": latitude, "longitude": longitude, "elevation": elevation}


@pytest.mark.parametrize("estimate", ESTIMATES)
def test_a_station_of_an_uncovered_dataset_is_not_ranked_counted_or_read(
    monkeypatch: pytest.MonkeyPatch, estimate: str
) -> None:
    """Five solar stations nearer than the one temperature station: the answer can hold nothing of theirs."""
    read = _serve_two_datasets(
        monkeypatch,
        {
            ("hourly", "solar"): [_listed(f"2000{i}", 52.0, 8.0 + i / 100) for i in range(1, 6)],
            ("daily", "climate_summary"): [_listed("10001", 52.1, 8.0)],
        },
    )
    reached: list[int] = []
    begin_response()
    request = _request(ZENITH, TEMPERATURE)
    request._check_reach = lambda stations: reached.append(stations.df.get_column("station_id").n_unique())  # noqa: SLF001

    getattr(request, estimate)(INSIDE)

    assert reached == [1]
    # one station surrounds nothing, so an interpolation reads none
    assert read == ([] if estimate == "interpolate" else [("10001", "daily/climate_summary")])


def test_the_elevation_only_the_list_of_an_uncovered_dataset_knows_still_serves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station's elevation is its own, whichever of its lists gives it."""
    _serve_two_datasets(
        monkeypatch,
        {
            ("hourly", "solar"): [_listed("10001", 52.1, 8.0, 80.0)],
            ("daily", "climate_summary"): [_listed("10001", 52.1, 8.0, None)],
        },
    )
    begin_response()
    request = _request(ZENITH, TEMPERATURE)

    result = request.summarize(INSIDE, elevation=80.0)

    assert result.df.get_column("value").to_list() == [15.0]


# an elevation and stations of unknown height, at every count (GH-5170)


def _serve_heights(monkeypatch: pytest.MonkeyPatch, listed: int, unknown: int) -> None:
    """Serve the first `listed` of the stations around the point, the last `unknown` of them without a height."""
    stations = dict(list(AROUND.items())[:listed])
    _serve(
        monkeypatch,
        stations,
        _on(stations, "temperature_air_mean_2m", "precipitation_amount"),
        elevations=dict.fromkeys(list(stations)[listed - unknown :]),
    )


@pytest.mark.parametrize("listed", [1, 2, 3, 4])
@pytest.mark.parametrize("estimate", ESTIMATES)
def test_an_elevation_no_station_in_reach_has_a_height_for_is_refused_whatever_their_number(
    monkeypatch: pytest.MonkeyPatch, estimate: str, listed: int
) -> None:
    """`interpolate` with one to three stations is refused as with four, and as `summarize` is."""
    _serve_heights(monkeypatch, listed, unknown=listed)
    begin_response()

    with pytest.raises(NoStationsWithElevationError) as error:
        getattr(_request(TEMPERATURE), estimate)(INSIDE, elevation=500.0)

    assert ("needs three stations" in str(error.value)) == (estimate == "interpolate" and listed < 3)


@pytest.mark.parametrize(("estimate", "listed"), [("summarize", 1), ("summarize", 3), ("interpolate", 4)])
def test_a_parameter_that_takes_no_station_beside_one_that_answers_is_told_and_not_refused(
    monkeypatch: pytest.MonkeyPatch, estimate: str, listed: int
) -> None:
    """Precipitation is not corrected for height: the rest of the result is kept and temperature is named."""
    _serve_heights(monkeypatch, listed, unknown=listed)
    begin_response()

    result = getattr(_request(TEMPERATURE, PRECIPITATION), estimate)(INSIDE, elevation=500.0)

    (warning,) = _told("elevation-unknown")
    assert TEMPERATURE in warning["message"]
    assert result.df.drop_nulls("value")["parameter"].to_list() == ["precipitation_amount"]


@pytest.mark.parametrize("listed", [1, 3])
def test_an_interpolation_that_answers_nothing_else_is_refused(monkeypatch: pytest.MonkeyPatch, listed: int) -> None:
    """Too few stations for precipitation too: nothing is answered and temperature has no station, so refused."""
    _serve_heights(monkeypatch, listed, unknown=listed)

    with pytest.raises(NoStationsWithElevationError, match="temperature_air_mean_2m"):
        _request(TEMPERATURE, PRECIPITATION).interpolate(INSIDE, elevation=500.0)


@pytest.mark.parametrize(("listed", "unknown"), [(2, 1), (3, 1), (3, 2), (4, 2), (4, 3)])
def test_fewer_than_three_stations_of_known_height_are_told_as_elevation_unknown(
    monkeypatch: pytest.MonkeyPatch, listed: int, unknown: int
) -> None:
    """Some stations are left and too few: null rows, with `elevation-unknown` and no other word (GH-5170)."""
    _serve_heights(monkeypatch, listed, unknown)
    begin_response()

    result = _request(TEMPERATURE).interpolate(INSIDE, elevation=500.0)

    assert result.df["value"].to_list() == [None]
    (warning,) = recorded_warnings()
    assert warning["code"] == "elevation-unknown"
    assert TEMPERATURE in warning["message"]
    assert ("needs three stations" in warning["message"]) == (listed < 3)


def test_a_nearby_station_left_out_beside_others_that_do_not_surround_the_point_is_told_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The station under the point would have answered alone: its height is the cause, and the only one told."""
    stations = {**SOUTH_EAST, "00005": (POINT[0], POINT[1] + 0.005, "Echo")}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"), elevations={"00005": None})
    begin_response()

    _request(TEMPERATURE, options=Options(estimate_radius_smooth=200)).interpolate(POINT, elevation=500.0)

    assert [warning["code"] for warning in recorded_warnings()] == ["elevation-unknown"]


def test_a_walk_that_stops_before_all_stations_in_reach_does_not_call_them_too_few(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Temperature has five stations in reach, none with a height: the walk ends before it has seen four."""
    stations = {**AROUND, "00009": (52.25, 8.0, "Far")}
    readings = _on(stations, "temperature_air_mean_2m", "precipitation_amount")
    del readings["00009"]["precipitation_amount"]
    _serve(monkeypatch, stations, readings, elevations=dict.fromkeys(stations))
    begin_response()

    _request(TEMPERATURE, PRECIPITATION).interpolate(INSIDE, elevation=500.0)

    (warning,) = _told("elevation-unknown")
    assert "needs three stations" not in warning["message"]


@pytest.mark.parametrize(("distance", "advised"), [(0.005, False), (0.05, True)])
def test_a_station_near_enough_to_answer_alone_is_not_called_too_few(
    monkeypatch: pytest.MonkeyPatch, distance: float, *, advised: bool
) -> None:
    """Without the elevation the station 0.3 km from the point answers, the one 3 km from it does not."""
    stations = {"00001": (INSIDE[0], INSIDE[1] + distance, "Echo")}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"), elevations={"00001": None})

    with pytest.raises(NoStationsWithElevationError) as error:
        _request(TEMPERATURE).interpolate(INSIDE, elevation=500.0)

    assert ("needs three stations" in str(error.value)) == advised


def test_four_stations_of_known_height_that_do_not_surround_the_point_are_told_as_such(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station without a height beside four that lie on one side: they are what the nulls come from."""
    stations = {**SOUTH_EAST, "00005": (53.6, 7.6, "Echo")}
    _serve(monkeypatch, stations, _on(stations, "temperature_air_mean_2m"), elevations={"00005": None})
    begin_response()

    result = _request(TEMPERATURE, options=Options(estimate_radius_smooth=200)).interpolate(POINT, elevation=500.0)

    assert result.df["value"].to_list() == [None]
    (warning,) = recorded_warnings()
    assert warning["code"] == "point-not-surrounded"


# --- no station in reach reports a height (GH-5179) --------------------------------------------------------------

#: one station 11 km north of INSIDE, and one 33 km north of it, neither with a height
ONE_NEAR_ONE_FAR = {"60001": (52.1, 8.0, "Near"), "60002": (52.3, 8.0, "Far")}


@pytest.mark.parametrize("estimate", ESTIMATES)
@pytest.mark.parametrize("answered", [True, False])
def test_a_parameter_no_station_in_reach_has_a_height_for_is_told_also_where_the_walk_stops_before_them(
    monkeypatch: pytest.MonkeyPatch, estimate: str, *, answered: bool
) -> None:
    """Temperature has no station with a height in reach, and the walk turns none away for it.

    Precipitation, at 20 km, ends the walk before the farther station, or neither station holds a reading. It is told
    from the list: warned about where something else is answered, refused where nothing is, and once.
    """
    readings = {
        "60001": {"precipitation_amount": {DAY: 1.0} if answered else {}},
        # with nothing answered the walk reads this one too: empty, or it would turn it away for its height itself
        "60002": {"temperature_air_mean_2m": {DAY: 15.0} if answered else {}},
    }
    _serve(monkeypatch, ONE_NEAR_ONE_FAR, readings, elevations={"60001": None, "60002": None})
    begin_response()
    options = Options(estimate_radius={"precipitation_amount": 20.0}, estimate_nearby_radius=15.0)
    request = _request(TEMPERATURE, PRECIPITATION, options=options)

    if not answered:
        with pytest.raises(NoStationsWithElevationError, match="temperature_air_mean_2m"):
            getattr(request, estimate)(INSIDE, elevation=500)
        return
    result = getattr(request, estimate)(INSIDE, elevation=500)

    assert _value_of(result, "precipitation_amount") == 1.0
    [warning] = _told("elevation-unknown")
    assert TEMPERATURE in warning["message"]
    assert PRECIPITATION not in warning["message"]
