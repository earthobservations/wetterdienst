# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for interpolation."""

import dataclasses
import datetime as dt
import logging
import math
import random
from collections.abc import Iterator
from queue import Queue
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal
from scipy.interpolate import LinearNDInterpolator

from wetterdienst import Options, Settings
from wetterdienst.core.interpolate import (
    apply_interpolation,
    get_valid_station_groups,
)
from wetterdienst.exceptions import NoStationsWithElevationError, StationNotFoundError
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.schema import INTERPOLATED_SCHEMA
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

pytest.importorskip("shapely")

pytestmark = pytest.mark.slow


def _interpolate_row(
    row: dict,
    stations_dict: dict,
    valid_station_groups: Queue,
    *,
    parameter: str,
    utm_x: float,
    utm_y: float,
    nearby_stations: list[str],
) -> tuple[float | None, list[str]]:
    """Interpolate the readings of one timestamp, and give the value and the stations taken."""
    df = apply_interpolation(
        pl.DataFrame({station_id: [value] for station_id, value in row.items()}),
        stations_dict,
        valid_station_groups,
        parameter=parameter,
        utm_x=utm_x,
        utm_y=utm_y,
        nearby_stations=nearby_stations,
    )
    return df.item(0, "value"), df.get_column("taken_station_ids").to_list()[0]


# ---------------------------------------------------------------------------
# Shared geometry for occurrence-threshold unit tests
# ---------------------------------------------------------------------------
# Four stations forming a 20 km x 20 km square in UTM-like coordinates.
# Station D (NW corner) is the only one that ever records a positive value.
# The target point is placed in the SW quadrant (close to A/B, away from D)
# so that it falls inside the Delaunay triangle whose nodes are ALL zero-value
# stations → occurrence index < 0.5 → zeroing is triggered for the sparse case.
# No network traffic is needed for these tests.
_STATIONS_DICT: dict = {
    "A": (490_000.0, 5_490_000.0, 14.14),  # SW corner
    "B": (510_000.0, 5_490_000.0, 14.14),  # SE corner
    "C": (510_000.0, 5_510_000.0, 14.14),  # NE corner
    "D": (490_000.0, 5_510_000.0, 14.14),  # NW corner — positive station
}
# Off-centre target, inside the triangle formed by A-B-C (all zero-value):
# occurrence index at this point ≈ 0.25 for the 1-of-4 case.
_UTM_X = 495_000.0
_UTM_Y = 5_495_000.0


def test_occurrence_threshold_zeroes_sparse_precipitation() -> None:
    """Interpolated precipitation must be zeroed when occurrence index < 0.5.

    Fewer than half of surrounding stations recorded a positive value triggers zeroing.
    """
    valid_groups = get_valid_station_groups(_STATIONS_DICT, _UTM_X, _UTM_Y)
    # Only 1 of 4 stations has precipitation → occurrence index ≈ 0.25 at centre
    row = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 5.0}
    value, _ = _interpolate_row(
        row,
        _STATIONS_DICT,
        valid_groups,
        parameter="precipitation_amount",
        utm_x=_UTM_X,
        utm_y=_UTM_Y,
        nearby_stations=[],
    )
    assert value == 0.0, "Expected zero when fewer than half of stations have precipitation"


def test_occurrence_threshold_preserves_majority_precipitation() -> None:
    """Interpolated precipitation must be kept when the majority of surrounding stations recorded a positive value.

    Occurrence index >= 0.5 preserves the interpolated value.
    """
    valid_groups = get_valid_station_groups(_STATIONS_DICT, _UTM_X, _UTM_Y)
    # 3 of 4 stations have precipitation → occurrence index ≈ 0.75 at centre
    row = {"A": 5.0, "B": 5.0, "C": 5.0, "D": 0.0}
    value, _ = _interpolate_row(
        row,
        _STATIONS_DICT,
        valid_groups,
        parameter="precipitation_amount",
        utm_x=_UTM_X,
        utm_y=_UTM_Y,
        nearby_stations=[],
    )
    assert value is not None
    assert value > 0.0, "Expected positive value when majority of stations have precipitation"


def test_occurrence_threshold_not_applied_to_temperature() -> None:
    """The occurrence threshold must NOT be applied to continuous parameters such as temperature.

    A non-zero interpolated value must be preserved even when only one station has a positive reading.
    """
    valid_groups = get_valid_station_groups(_STATIONS_DICT, _UTM_X, _UTM_Y)
    row = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 5.0}
    value, _ = _interpolate_row(
        row,
        _STATIONS_DICT,
        valid_groups,
        parameter="temperature_air_mean_2m",
        utm_x=_UTM_X,
        utm_y=_UTM_Y,
        nearby_stations=[],
    )
    assert value is not None
    assert value > 0.0, "Temperature must not be zeroed by occurrence threshold"


def test_occurrence_threshold_applies_to_snow_depth_new() -> None:
    """The occurrence threshold must apply to snow_depth_new.

    snow_depth_new shares the zero-inflated character of precipitation.
    """
    valid_groups = get_valid_station_groups(_STATIONS_DICT, _UTM_X, _UTM_Y)
    row = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 3.0}
    value, _ = _interpolate_row(
        row,
        _STATIONS_DICT,
        valid_groups,
        parameter="snow_depth_new",
        utm_x=_UTM_X,
        utm_y=_UTM_Y,
        nearby_stations=[],
    )
    assert value == 0.0, "Expected zero for snow_depth_new when fewer than half of stations have new snow"


def test_occurrence_based_parameters_set_contains_all_precipitation_variants() -> None:
    """Smoke-test that the zero-inflated flag covers core precipitation and new-snow parameters."""
    required = {
        "precipitation_amount",
        "precipitation_amount_liquid",
        "precipitation_amount_last_1h",
        "precipitation_amount_last_24h",
        "precipitation_duration",
        "precipitation_intensity",
        "snow_depth_new",
        "water_equivalent_snow_depth_new",
    }
    missing = sorted(name for name in required if not PARAMETERS[name].zero_inflated)
    assert not missing, f"not marked zero_inflated in the canonical parameter table: {missing}"


@pytest.fixture
def df_interpolated_empty() -> pl.DataFrame:
    """Provide empty DataFrame for interpolated values."""
    return pl.DataFrame(schema=INTERPOLATED_SCHEMA)


@pytest.mark.remote
def test_interpolation_temperature_air_2m_hourly_by_coords(default_settings: Settings) -> None:
    """Test that the interpolation works with hourly data."""
    request = DwdObservationRequest(
        parameters=[("hourly", "temperature_air", "temperature_air_2m")],
        start=dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    result = request.interpolate(latlon=(50.0, 8.9))
    assert result.df.shape[0] == 18001
    assert result.df.drop_nulls().shape[0] == 17914
    given_df = result.filtered_by_date("2022-01-02 00:00:00+00:00").df
    expected_df = pl.DataFrame(
        [
            {
                "station_id": "f674568e",
                "resolution": "hourly",
                "dataset": "temperature_air",
                "parameter": "temperature_air_2m",
                "timestamp": dt.datetime(2022, 1, 2, tzinfo=ZoneInfo("UTC")),
                "value": 4.5644,
                "distance_mean": 13.37,
                "taken_station_ids": ["02480", "04411", "07341", "00917"],
            },
        ],
        orient="row",
    )
    assert_frame_equal(given_df, expected_df)


@pytest.mark.remote
def test_interpolation_temperature_air_mean_2m_daily_by_station_id(default_settings: Settings) -> None:
    """Test that the interpolation works with daily data."""
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=dt.datetime(1986, 10, 31, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(1986, 11, 1, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    expected_df = pl.DataFrame(
        [
            {
                "station_id": "6754d04d",
                "resolution": "daily",
                "dataset": "climate_summary",
                "parameter": "temperature_air_mean_2m",
                "timestamp": dt.datetime(1986, 10, 31, tzinfo=ZoneInfo("UTC")),
                "value": 6.3732,
                "distance_mean": 16.99,
                "taken_station_ids": ["00072", "02074", "02638", "04703"],
            },
            {
                "station_id": "6754d04d",
                "resolution": "daily",
                "dataset": "climate_summary",
                "parameter": "temperature_air_mean_2m",
                "timestamp": dt.datetime(1986, 11, 1, tzinfo=ZoneInfo("UTC")),
                "value": 8.7,
                "distance_mean": 0.0,
                "taken_station_ids": ["00071"],
            },
        ],
        orient="row",
    )
    given_df = request.interpolate(latlon=(48.2156, 8.9784)).df
    assert given_df.shape[0] == 2
    assert given_df.drop_nulls().shape[0] == 2
    assert_frame_equal(given_df, expected_df)

    # by station id the answer is at the station's own altitude, which the result says outright --
    # a surer contract than comparing two live interpolations, which can draw on different stations
    # under a slow or partial upstream and then differ for reasons of their own
    elevation = request.all().df.filter(pl.col("station_id").eq("00071")).get_column("elevation").item()
    assert request.interpolate_by_station_id(station_id="00071").elevation == elevation


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
@pytest.mark.parametrize(
    ("resolution", "dataset", "expected_distance"),
    [
        ("minute_10", "precipitation", 15.0),
        ("hourly", "precipitation", 20.0),
        ("daily", "climate_summary", 40.0),
    ],
)
def test_search_radius_reaches_the_request(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    resolution: str,
    dataset: str,
    expected_distance: float,
) -> None:
    """Test that the radius a request searches is the one the resolution asks for.

    The options answer this correctly on their own, and every other test of the scaling asks them
    directly -- so nothing would notice if `interpolate` and `summarize` stopped consulting them
    and went back to a single number. This catches the station search in the act, without a
    request leaving the machine.
    """

    class _StopError(Exception):
        """Raised once the distance has been seen, so no data is fetched."""

    seen = []

    def _record(
        self: DwdObservationRequest,  # noqa: ARG001
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> None:
        seen.append(distance)
        raise _StopError

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _record)
    # the request lists its stations before the search starts, which would otherwise be a request
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda _self: pl.LazyFrame())
    request = DwdObservationRequest(
        parameters=[(resolution, dataset, "precipitation_amount")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 2, tzinfo=ZoneInfo("UTC")),
    )
    with pytest.raises(_StopError):
        getattr(request, method)(latlon=(50.0, 8.9))
    assert seen == [expected_distance]


@pytest.mark.remote
def test_interpolation_precipitation_amount_minute_10(default_settings: Settings) -> None:
    """Test that the interpolation works with precipitation."""
    request = DwdObservationRequest(
        parameters=[("minute_10", "precipitation", "precipitation_amount")],
        start=dt.datetime(2021, 10, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2021, 10, 5, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    result = request.interpolate(latlon=(50.0, 8.9))
    assert result.df.shape[0] == 577
    assert result.df.drop_nulls().shape[0] == 577
    given_df = result.filtered_by_date("2021-10-05 00:00:00+00:00").df
    expected_df = pl.DataFrame(
        [
            {
                "station_id": "f674568e",
                "resolution": "10_minutes",
                "dataset": "precipitation",
                "parameter": "precipitation_amount",
                "timestamp": dt.datetime(2021, 10, 5, tzinfo=ZoneInfo("UTC")),
                "value": 0.0294,
                "distance_mean": 9.38,
                "taken_station_ids": ["04230", "02480", "04411", "07341"],
            },
        ],
        orient="row",
    )
    assert_frame_equal(given_df, expected_df)


@pytest.mark.remote
def test_interpolation_sunshine_duration_daily(default_settings: Settings) -> None:
    """Test that sunshine_duration can be interpolated (issue #1651)."""
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "sunshine_duration")],
        start=dt.datetime(2021, 6, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2021, 6, 10, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    result = request.interpolate(latlon=(50.0, 8.9))
    assert result.df.shape[0] > 0, "Expected interpolated sunshine_duration values but got none"
    assert result.df.drop_nulls().shape[0] > 0


@pytest.mark.remote
def test_interpolation_snow_depth_new_daily(default_settings: Settings) -> None:
    """Test that snow_depth_new can be interpolated and that the occurrence threshold is applied.

    Result must never be negative or spuriously positive when surrounding stations had no new snow.
    """
    request = DwdObservationRequest(
        parameters=[("daily", "precipitation_more", "snow_depth_new")],
        start=dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2021, 2, 10, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    result = request.interpolate(latlon=(50.0, 8.9))
    assert result.df.shape[0] > 0, "Expected interpolated snow_depth_new values but got none"
    # occurrence threshold must prevent negative or NaN values
    values = result.df.drop_nulls().get_column("value")
    assert (values >= 0).all(), "snow_depth_new interpolated values must be non-negative"


def test_valid_station_groups_ignore_the_order_the_stations_are_held_in() -> None:
    """Four stations surrounding a point are a valid group however they are ordered.

    The stations are held in the order they were ranked by distance from the point, which says
    nothing about the order *around* it, so drawing a polygon through them in that order describes
    a self-intersecting shape about half the time -- and `covers` on an invalid polygon is
    undefined. Over random groups ordered as these are, one in six disagreed with its own convex
    hull, every time by rejecting a group that does surround the point and that
    `LinearNDInterpolator` can answer for.

    The coordinates are chosen so that the old predicate actually rejects them, which the first
    version of this test failed to do: a ring can be self-intersecting and still be covered
    according to GEOS, so `is_valid` being False does not by itself make a discriminating case.
    """
    from shapely.geometry import Point, Polygon  # noqa: PLC0415

    # in distance order from the point at the origin, which makes a bowtie of the four
    stations = {
        "a": (-2.13, -6.59, 6.93),
        "b": (0.04, 9.64, 9.64),
        "c": (9.66, 1.86, 9.84),
        "d": (-9.13, 4.07, 10.0),
    }
    coords = [(x, y) for x, y, _ in stations.values()]
    # what the check used to do, kept here so the test fails if the fix is reverted
    assert not Polygon(coords).covers(Point(0.0, 0.0))

    groups = get_valid_station_groups(stations, 0.0, 0.0)
    assert groups.get_nowait() == ("a", "b", "c", "d")
    assert groups.empty()
    groups.put(("a", "b", "c", "d"))
    row = {"a": 1.0, "b": 3.0, "c": 4.0, "d": 2.0}
    value, taken = _interpolate_row(
        row,
        stations,
        groups,
        parameter="temperature_air_mean_2m",
        utm_x=0.0,
        utm_y=0.0,
        nearby_stations=[],
    )
    assert value is not None
    assert sorted(taken) == ["a", "b", "c", "d"]


def test_reduce_to_elevation_brings_a_reading_to_the_point() -> None:
    """A reading is corrected by the rate its quantity falls at, over the difference in elevation."""
    from wetterdienst.core.util import reduce_to_elevation  # noqa: PLC0415

    values = pl.Series("00001", [10.0, 12.0])
    # 500 m above the station, at 0.65 K per 100 m, is 3.25 K colder
    corrected = reduce_to_elevation(values, 0.0065, station_elevation=100.0, target_elevation=600.0)
    assert corrected.to_list() == pytest.approx([6.75, 8.75])
    # and below it, warmer
    corrected = reduce_to_elevation(values, 0.0065, station_elevation=600.0, target_elevation=100.0)
    assert corrected.to_list() == pytest.approx([13.25, 15.25])


def test_lapse_rate_follows_the_unit_the_values_are_in() -> None:
    """The rate is declared per kelvin, and the values need not be.

    A step of a degree Fahrenheit is 1.8 times a step of a kelvin, so a rate left in kelvin would
    move a Fahrenheit series by 8.45 where 15.21 is meant -- and the unit targets are a documented
    setting rather than a corner.
    """
    from wetterdienst.core.util import lapse_rate_for  # noqa: PLC0415
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation import DwdObservationMetadata  # noqa: PLC0415

    parameter = DwdObservationMetadata["daily"]["kl"]["temperature_air_mean_2m"]
    converter = UnitConverter()
    assert lapse_rate_for(parameter, converter, convert_units=True) == pytest.approx(0.0065)
    converter.update_targets({"temperature": "degree_fahrenheit"})
    assert lapse_rate_for(parameter, converter, convert_units=True) == pytest.approx(0.0065 * 1.8)
    # 1300 m at the Fahrenheit rate is the 15.21 the Celsius answer comes to
    assert 1300 * lapse_rate_for(parameter, converter, convert_units=True) == pytest.approx(15.21, abs=0.01)
    # left unconverted the values keep the source's unit, which for DWD is Celsius
    assert lapse_rate_for(parameter, converter, convert_units=False) == pytest.approx(0.0065)


def test_near_ground_air_temperatures_carry_no_lapse_rate() -> None:
    """The 5 cm readings are made in the air but governed by the ground radiating beneath them.

    That is the same reason the soil and concrete temperatures carry no rate, so the grass minimum
    and its kin do not get the free-atmosphere one either.
    """
    for name in ("temperature_air_min_0_05m", "temperature_air_max_0_05m", "temperature_air_0_1m"):
        assert PARAMETERS[name].lapse_rate is None, name


def test_reduce_to_elevation_leaves_alone_what_it_cannot_correct() -> None:
    """Without a target, or for a quantity that does not fall with height, the readings stand.

    A soil temperature follows the ground rather than the air, precipitation does not lapse at all,
    and with no elevation for the target there is nothing to correct towards -- an elevation taken from
    the interpolation itself cancels out of it exactly.
    """
    from wetterdienst.core.util import reduce_to_elevation  # noqa: PLC0415

    values = pl.Series("00001", [10.0, 12.0])
    assert reduce_to_elevation(values, 0.0065, 100.0, None).to_list() == [10.0, 12.0]
    # no rate: a quantity that does not fall with height
    assert reduce_to_elevation(values, None, 100.0, 600.0).to_list() == [10.0, 12.0]


def test_reduce_to_elevation_leaves_out_a_station_it_cannot_place() -> None:
    """A station with no elevation of its own cannot answer a question about an elevation.

    Thirteen providers have such stations -- every one of FMI's, IPMA's and the Environment
    Agency's, and a scattering of ECCC's and met.no's. Letting the readings through uncorrected
    would place them at their own altitude while their neighbours are moved to the caller's, which
    mixes two vertical references in one interpolation.
    """
    from wetterdienst.core.util import reduce_to_elevation  # noqa: PLC0415

    values = pl.Series("00001", [10.0, 12.0])
    assert reduce_to_elevation(values, 0.0065, None, 600.0) is None
    # but with no elevation asked for there is nothing to place it against, so it contributes
    assert reduce_to_elevation(values, 0.0065, None, None).to_list() == [10.0, 12.0]
    # and a quantity that does not fall with height needs no placing either
    assert reduce_to_elevation(values, None, None, 600.0).to_list() == [10.0, 12.0]


def test_a_parameter_no_station_answered_gives_no_rows() -> None:
    """A parameter with a date grid and no station behind it is no rows, not rows of nulls.

    Concatenating an empty result horizontally pads the grid, and the rows come back with no
    resolution, dataset or parameter either -- noise wearing the shape of an answer. It is
    reachable where every station is turned away for having no elevation, which is every station a
    few providers have.
    """
    from wetterdienst.core.interpolate import calculate_interpolation  # noqa: PLC0415
    from wetterdienst.core.summarize import calculate_summary  # noqa: PLC0415
    from wetterdienst.core.util import _ParameterData, build_date_grid  # noqa: PLC0415
    from wetterdienst.metadata.resolution import Resolution  # noqa: PLC0415

    grid = build_date_grid(
        Resolution.DAILY,
        dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        dt.datetime(2022, 1, 3, tzinfo=ZoneInfo("UTC")),
    )
    param_dict = {("daily", "kl", "temperature_air_mean_2m"): _ParameterData(grid)}
    assert calculate_interpolation(0.0, 0.0, {}, param_dict, None).is_empty()
    assert calculate_summary({}, param_dict).is_empty()


def test_extract_station_values_says_whether_it_took_the_column() -> None:
    """A parameter that has what it needs turns a station away, and says so.

    The caller counts the stations an answer draws on from this, and a station counted without a
    column of its own goes into the hull that decides whether four of them surround the point.
    """
    from wetterdienst.core.util import _ParameterData, extract_station_values  # noqa: PLC0415

    param_data = _ParameterData(pl.DataFrame({"timestamp": [1, 2, 3]}))
    taken = extract_station_values(
        param_data,
        pl.Series("00001", [1.0, 2.0, 3.0]),
        min_gain_of_value_pairs=0.1,
        num_additional_stations=3,
        valid_station_groups_exists=True,
    )
    assert taken
    assert "00001" in param_data.values.columns

    # a parameter with its four stations, no gain from a fifth, and no room for another extra
    full = _ParameterData(
        pl.DataFrame({"timestamp": [1, 2, 3], "a": [1.0] * 3, "b": [1.0] * 3, "c": [1.0] * 3, "d": [1.0] * 3}),
        additional_station_counter=3,
    )
    taken = extract_station_values(
        full,
        pl.Series("00002", [None, None, None], dtype=pl.Float64),
        min_gain_of_value_pairs=0.1,
        num_additional_stations=3,
        valid_station_groups_exists=True,
    )
    assert not taken
    assert "00002" not in full.values.columns
    assert full.finished


def test_lapse_rates_are_declared_for_the_air_and_nothing_else() -> None:
    """The rate belongs to quantities measured in the free air, not in or on the ground."""
    for name in ("temperature_air_mean_2m", "temperature_air_max_2m", "temperature_air_min_2m"):
        assert PARAMETERS[name].lapse_rate == 0.0065, name
    # a dew point falls more slowly, the air keeping proportionally more of its moisture as it rises
    assert PARAMETERS["temperature_dew_point_mean_2m"].lapse_rate == 0.002
    for name in ("temperature_soil_mean_0_05m", "temperature_concrete_mean_0m", "temperature_surface_mean"):
        assert PARAMETERS[name].lapse_rate is None, name
    # pressure falls exponentially and wants the barometric formula, so it carries no linear rate
    assert PARAMETERS["pressure_air_site"].lapse_rate is None


def test_has_valid_station_group_agrees_with_enumerating_them() -> None:
    """Whether a covering group exists is the hull of all the stations, without enumerating groups.

    Asked once per station collected, where enumerating C(N,4) groups to find out costs seconds for
    the 40 stations a wide radius reaches. If the point is inside the hull of all of them, three of
    them contain it and any fourth widens that group's hull, so a covering group exists.
    """
    from itertools import combinations  # noqa: PLC0415

    from shapely.geometry import MultiPoint, Point  # noqa: PLC0415

    from wetterdienst.core.interpolate import _covers, has_valid_station_group  # noqa: PLC0415

    rng = random.Random(4)  # noqa: S311
    for _ in range(50):
        stations = {str(index): (rng.uniform(-10, 10), rng.uniform(-10, 10), 1.0) for index in range(rng.randint(3, 8))}
        utm_x, utm_y = rng.uniform(-12, 12), rng.uniform(-12, 12)
        point = Point(utm_x, utm_y)
        enumerated = any(
            _covers(MultiPoint([(stations[s][0], stations[s][1]) for s in group]).convex_hull, point)
            for group in combinations(stations, 4)
        )
        assert has_valid_station_group(stations, utm_x, utm_y) == enumerated


def test_collinear_stations_are_no_valid_group() -> None:
    """Stations on a line are no group, however close the point lies to that line.

    Their hull has no width. It still covers a point lying on it, so `covers` alone called such a
    group valid -- and a valid group stops the collection of further stations, which is how a set
    that cannot be interpolated at all would end a search that might have found one that can.
    """
    from wetterdienst.core.interpolate import has_valid_station_group  # noqa: PLC0415

    on_a_line = {"a": (0.0, 0.0, 1.0), "b": (1.0, 0.0, 2.0), "c": (2.0, 0.0, 3.0), "d": (3.0, 0.0, 4.0)}
    assert get_valid_station_groups(on_a_line, 1.5, 0.0).empty()
    assert not has_valid_station_group(on_a_line, 1.5, 0.0)


def test_apply_interpolation_with_collinear_stations_gives_no_value() -> None:
    """Stations on a line have no triangle to interpolate over, and scipy says so by raising.

    Their hull is a line, which covers a point lying on it, so such a group can reach the
    interpolator -- where it answers with a `QhullError` rather than with NaN.
    """
    stations = {"a": (0.0, 0.0, 1.0), "b": (1.0, 0.0, 2.0), "c": (2.0, 0.0, 3.0), "d": (3.0, 0.0, 4.0)}
    groups = Queue()
    groups.put(("a", "b", "c", "d"))
    row = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 4.0}
    value, station_ids = _interpolate_row(
        row,
        stations,
        groups,
        parameter="temperature_air_mean_2m",
        utm_x=1.5,
        utm_y=0.0,
        nearby_stations=[],
    )
    assert value is None
    assert station_ids == []


def _interpolate_one_by_one(
    frame: pl.DataFrame,
    stations: dict,
    groups: Queue,
    *,
    parameter: str,
    point: tuple[float, float],
    nearby_stations: list[str],
) -> list[tuple[float | None, float | None, list[str]]]:
    """Interpolate each row on its own, with a scipy interpolator for every one of them."""
    rows = []
    for row in frame.iter_rows(named=True):
        readings = {station_id: value for station_id, value in row.items() if value is not None}
        nearby = [station_id for station_id in readings if station_id in nearby_stations]
        if nearby:
            rows.append((readings[nearby[0]], stations[nearby[0]][2], [nearby[0]]))
            continue
        group = next((list(group) for group in groups.queue if set(group) <= set(readings)), None)
        if group is None:
            rows.append((None, None, []))
            continue
        points = [stations[station_id][:2] for station_id in group]
        values = [readings[station_id] for station_id in group]
        value = float(LinearNDInterpolator(points, values)(*point))
        if math.isnan(value):
            rows.append((None, None, []))
            continue
        if PARAMETERS[parameter].zero_inflated:
            occurrence = LinearNDInterpolator(points, [float(v > 0) for v in values])(*point)
            value = value if occurrence >= 0.5 else 0.0
        rows.append((value, sum(stations[station_id][2] for station_id in group) / len(group), group))
    return rows


@pytest.mark.parametrize("parameter", ["temperature_air_mean_2m", "precipitation_amount"])
@pytest.mark.parametrize("seed", range(30))
def test_apply_interpolation_gives_what_scipy_gives_row_by_row(parameter: str, seed: int) -> None:
    """The rows share their triangulation by the stations that have a reading, and no value may change by that.

    Random stations, some of them at one place or with the point on one of them, and readings with gaps, so that
    the stations differ from one row to the next.
    """
    r = random.Random(seed)  # noqa: S311
    stations = {}
    for i in range(r.randint(4, 9)):
        x, y = r.uniform(-1e4, 1e4), r.uniform(-1e4, 1e4)
        if stations and r.random() < 0.2:
            x, y, _ = r.choice(list(stations.values()))
        stations[f"s{i}"] = (x, y, math.hypot(x, y) / 1000)
    point = r.choice([(0.0, 0.0), r.choice(list(stations.values()))[:2]])
    groups = get_valid_station_groups(stations, *point)
    nearby_stations = [s for s, (_, _, distance) in stations.items() if distance < r.choice([0.0, 5.0])]
    gap = r.choice([0.02, 0.2, 0.5])
    frame = pl.DataFrame(
        {
            station_id: pl.Series(
                [None if r.random() < gap else r.choice([0.0, r.uniform(-30, 30)]) for _ in range(100)],
                dtype=pl.Float64,
            )
            for station_id in stations
        }
    )

    df = apply_interpolation(
        frame,
        stations,
        groups,
        parameter=parameter,
        utm_x=point[0],
        utm_y=point[1],
        nearby_stations=nearby_stations,
    )

    # exact, not approximate: the same weights in the same order
    assert df.rows() == _interpolate_one_by_one(
        frame, stations, groups, parameter=parameter, point=point, nearby_stations=nearby_stations
    )


def test_apply_interpolation_of_no_rows_gives_no_rows() -> None:
    """A window that holds no timestamp has a column of each station and nothing in it."""
    frame = pl.DataFrame(schema=dict.fromkeys(_STATIONS_DICT, pl.Float64))

    df = apply_interpolation(
        frame,
        _STATIONS_DICT,
        get_valid_station_groups(_STATIONS_DICT, _UTM_X, _UTM_Y),
        parameter="temperature_air_mean_2m",
        utm_x=_UTM_X,
        utm_y=_UTM_Y,
        nearby_stations=[],
    )

    assert df.is_empty()
    assert df.schema == pl.Schema(
        {"value": pl.Float64, "distance_mean": pl.Float64, "taken_station_ids": pl.List(pl.String)}
    )


def test_valid_station_groups_still_reject_a_point_outside_them() -> None:
    """Stations that do not surround the point are no group for it."""
    stations = {"a": (1.0, 1.0, 1.0), "b": (2.0, 1.0, 2.0), "c": (3.0, 2.0, 3.0), "d": (2.0, 3.0, 2.5)}
    assert get_valid_station_groups(stations, -50.0, -50.0).empty()


def test_apply_interpolation_without_an_answer_gives_no_value() -> None:
    """An interpolation with no answer is a gap, not a zero.

    `LinearNDInterpolator` answers NaN for a point outside the stations it was given. Read through
    the occurrence test that suppresses a drizzle nobody recorded, `NaN >= 0.5` is False and the
    NaN came back as a confident zero -- a precipitation of exactly none, at a point the
    interpolation could not answer for at all.
    """
    stations = {"a": (1.0, 1.0, 1.0), "b": (2.0, 1.0, 2.0), "c": (3.0, 2.0, 3.0), "d": (2.0, 3.0, 2.5)}
    groups = Queue()
    groups.put(("a", "b", "c", "d"))
    row = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 4.0}
    # the point lies well outside the four, so the interpolation has nothing to say
    value, station_ids = _interpolate_row(
        row,
        stations,
        groups,
        parameter="precipitation_amount",
        utm_x=-50.0,
        utm_y=-50.0,
        nearby_stations=[],
    )
    assert PARAMETERS["precipitation_amount"].zero_inflated
    assert value is None
    assert station_ids == []


@pytest.mark.remote
def test_not_interpolatable_parameter(default_settings: Settings, df_interpolated_empty: pl.DataFrame) -> None:
    """Test that a parameter that cannot be interpolated is handled correctly."""
    request = DwdObservationRequest(
        parameters=[("hourly", "wind", "wind_direction_mean")],
        start=dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    given_df = request.interpolate(latlon=(50.0, 8.9)).df
    assert given_df.shape[0] == 0
    assert given_df.drop_nulls().shape[0] == 0
    assert_frame_equal(
        given_df,
        df_interpolated_empty,
    )


@pytest.mark.remote
def test_not_interpolatable_dataset(default_settings: Settings, df_interpolated_empty: pl.DataFrame) -> None:
    """Test that a dataset that cannot be interpolated is handled correctly."""
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "precipitation_form")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 2, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    given_df = request.interpolate(latlon=(50.0, 8.9)).df
    assert given_df.shape[0] == 0
    assert given_df.drop_nulls().shape[0] == 0
    assert_frame_equal(
        given_df,
        df_interpolated_empty,
    )


@pytest.mark.remote
def test_provider_dwd_mosmix(default_settings: Settings) -> None:
    """Test a MOSMIX request with date filter."""
    request = DwdMosmixRequest(
        parameters=[("hourly", "small", "temperature_air_2m")],
        start=dt.datetime.now(tz=ZoneInfo("UTC")) + dt.timedelta(days=1),
        end=dt.datetime.now(tz=ZoneInfo("UTC")) + dt.timedelta(days=8),
        settings=default_settings,
    )
    given_df = request.interpolate(latlon=(50.0, 8.9)).df
    assert given_df.get_column("value").min() >= -40  # equals -40.0°C


def test_interpolation_temperature_air_mean_2m_daily_three_floats(default_settings: Settings) -> None:
    """Test that the interpolation works with three floats."""
    stations = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    with pytest.raises(ValueError, match="too many values to unpack"):
        stations.interpolate(latlon=(0, 1, 2))


def test_interpolation_temperature_air_mean_2m_daily_one_floats(default_settings: Settings) -> None:
    """Test that an error is raised when not enough values are provided."""
    stations = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    with pytest.raises(ValueError, match="not enough values to unpack"):
        stations.interpolate(latlon=(0,))


@pytest.mark.remote
def test_interpolation_temperature_air_mean_2m_daily_no_station_found(default_settings: Settings) -> None:
    """Test that an error is raised when no station is found."""
    stations = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    with pytest.raises(StationNotFoundError, match="no station found for 00000"):
        stations.interpolate_by_station_id(station_id="00")


@pytest.mark.remote
def test_interpolation_increased_station_distance() -> None:
    """Test that the interpolation works with increased station distance."""
    options = Options(geo_station_distance={"precipitation_amount": 25})
    request = DwdObservationRequest(
        parameters=[("hourly", "precipitation", "precipitation_amount")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 20, tzinfo=ZoneInfo("UTC")),
        options=options,
    )
    values = request.interpolate(latlon=(52.8, 12.9))
    assert values.df.get_column("value").sum() == pytest.approx(21.0518)


@pytest.mark.remote
def test_interpolation_at_an_elevation(default_settings: Settings) -> None:
    """A point's elevation moves the answer by the lapse rate over the difference in elevation.

    Around Garmisch the stations within 40 km span 630 m to 2956 m, which is 15 K of air
    temperature interpolated as though it were horizontal structure. Naming the elevation is what
    tells the valley from the summit.
    """
    request = DwdObservationRequest(
        parameters=[("daily", "kl", "temperature_air_mean_2m")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 5, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    valley = request.interpolate(latlon=(47.48, 11.06), elevation=200.0).df.get_column("value")
    summit = request.interpolate(latlon=(47.48, 11.06), elevation=1500.0).df.get_column("value")
    uncorrected = request.interpolate(latlon=(47.48, 11.06)).df.get_column("value")
    # 1300 m apart at 0.65 K per 100 m is 8.45 K, whatever the readings themselves are
    assert (valley - summit).drop_nulls().to_list() == pytest.approx([8.45] * valley.drop_nulls().len(), abs=0.01)
    # left out, nothing is corrected: the readings sit between the two, at the altitudes the
    # stations themselves stand at
    lower, upper = min(valley.mean(), summit.mean()), max(valley.mean(), summit.mean())
    assert lower < uncorrected.mean() < upper


def _blank_station_elevations(monkeypatch: pytest.MonkeyPatch, keeps_its_elevation: pl.Expr) -> None:
    """Make a DWD request look like a provider that reports elevations for only some of its stations.

    FMI, IPMA and the Environment Agency publish no elevation for any station, and eleven more
    providers for some of theirs. Borrowing DWD's data and taking the elevations away exercises the
    same path without a second provider's outages deciding whether this test passes. The frame is
    ranked by distance, so the expression picks by how near the station is.
    """
    original = DwdObservationRequest._filter_by_distance  # noqa: SLF001

    def without_elevations(self: DwdObservationRequest, *args: object, **kwargs: object) -> object:
        stations_ranked = original(self, *args, **kwargs)
        return dataclasses.replace(
            stations_ranked,
            df=stations_ranked.df.with_columns(
                pl.when(keeps_its_elevation).then(pl.col("elevation")).otherwise(None).alias("elevation"),
            ),
        )

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", without_elevations)


@pytest.mark.remote
def test_interpolation_at_an_elevation_none_of_the_stations_can_answer(
    default_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An elevation that empties the request says so instead of coming back empty.

    A station of unknown elevation cannot be placed against the elevation asked about, and where that is
    every station in reach there is nothing left to interpolate. That used to be an empty frame
    with the reason in a server-side log -- the one place the caller cannot look.
    """
    request = DwdObservationRequest(
        parameters=[("daily", "kl", "temperature_air_mean_2m")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 5, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    _blank_station_elevations(monkeypatch, pl.lit(value=False))
    downloads = 0
    original_query = TimeseriesValues.query

    def counting_query(self: TimeseriesValues) -> object:
        nonlocal downloads
        downloads += 1
        return original_query(self)

    monkeypatch.setattr(TimeseriesValues, "query", counting_query)
    with pytest.raises(
        NoStationsWithElevationError,
        match=r"nothing can be brought to 200\.0 m for daily/climate_summary/temperature_air_mean_2m",
    ):
        request.interpolate(latlon=(47.48, 11.06), elevation=200.0)
    # and not one station's values were fetched to arrive at that: the ranking already said no
    # station in reach reports an elevation, and every quantity asked for needs one
    assert downloads == 0
    # without an elevation the same stations answer as they always did
    monkeypatch.setattr(TimeseriesValues, "query", original_query)
    assert not request.interpolate(latlon=(47.48, 11.06)).df.is_empty()


@pytest.mark.remote
def test_interpolation_at_an_elevation_names_the_parameter_it_lost(
    default_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A parameter emptied beside one that answered is named, and the rest of the result stands.

    Precipitation does not fall with height in the sense the correction means, so it keeps every
    station a temperature loses.
    """
    request = DwdObservationRequest(
        parameters=[("daily", "kl", "temperature_air_mean_2m"), ("daily", "kl", "precipitation_amount")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 5, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    _blank_station_elevations(monkeypatch, pl.lit(value=False))
    with caplog.at_level(logging.WARNING):
        values = request.interpolate(latlon=(47.48, 11.06), elevation=200.0)
    # of the values that are there, not of the rows: a parameter with a station collected for it
    # gets rows either way, so this is what says the other parameter really was answered
    assert values.df.drop_nulls("value").get_column("parameter").unique().to_list() == ["precipitation_amount"]
    assert "daily/climate_summary/temperature_air_mean_2m" in caplog.text


def test_interpolation_error_no_start_date() -> None:
    """Test that an error is raised when start_date is missing."""
    request = DwdObservationRequest(
        parameters=[("hourly", "precipitation", "precipitation_amount")],
    )
    with pytest.raises(ValueError, match="start and end are required for interpolation"):
        request.interpolate(latlon=(52.8, 12.9))


@pytest.mark.remote
def test_interpolation_at_an_elevation_too_few_stations_left_to_interpolate(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stations left over that cannot interpolate are named, the answer being null either way.

    An interpolation wants four that surround the point, so two of known elevation among neighbours of
    unknown elevation hold columns and still come back null. Whether keeping the other eight would
    have helped is not something a count can say -- they may not have surrounded the point either
    -- so it is said in the log rather than raised over the caller's result.
    """
    options = Options(geo_use_nearby_station_distance=0.0)
    request = DwdObservationRequest(
        parameters=[("daily", "kl", "temperature_air_mean_2m")],
        start=dt.datetime(2022, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(2022, 1, 5, tzinfo=ZoneInfo("UTC")),
        options=options,
    )
    _blank_station_elevations(monkeypatch, pl.int_range(pl.len()) < 2)
    with caplog.at_level(logging.WARNING):
        values = request.interpolate(latlon=(47.48, 11.06), elevation=200.0)
    assert values.df.drop_nulls("value").is_empty()
    assert "daily/climate_summary/temperature_air_mean_2m" in caplog.text


def test_decimals_for_rounds_as_values_does() -> None:
    """An interpolated or summarized value is rounded to what `values` rounds a converted reading to.

    That is four decimals plus one per order of magnitude the conversion to the target shrinks a
    value by, so a snow depth under a `mile` target keeps what it has where a fixed two decimals
    made 5 cm a 0.0. A value left in its source unit, which `values` does not round, is rounded as
    one converted into it from the target would be: four here, a mile converting into a larger
    number of centimetres.
    """
    from wetterdienst.core.util import decimals_for  # noqa: PLC0415
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415

    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "snow_depth"), ("daily", "climate_summary", "cloud_cover_total_mean")],
    )
    snow_depth, cloud_cover = request.parameters
    unit_converter = UnitConverter()
    unit_converter.update_targets({"length_short": "mile"})
    decimals = decimals_for(snow_depth, unit_converter, convert_units=True)
    assert decimals == unit_converter.decimals("centimeter", "mile")
    assert round(5 / 160934.4, decimals) != 0.0
    assert decimals_for(snow_depth, unit_converter, convert_units=False) == 4
    assert decimals_for(cloud_cover, unit_converter, convert_units=True) == 4


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_interpolate_and_summarize_keep_the_precision_values_returns(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """Interpolating or summarizing a reading keeps the decimals `values` gave it, per parameter.

    Both rounded every value to two decimals after `values` had converted it, so under a `mile`
    target 5 cm of snow came back as 0.0, and under a `decimal` target a cloud cover of 7/8,
    0.875 from `values`, came back as 0.88. Four stations around the point all report the same
    readings, so whichever of them a result is drawn from, it is what `values` returned. The
    stations and their readings are stubbed, so nothing leaves the machine.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    unit_converter = UnitConverter()
    unit_converter.update_targets({"length_short": "mile", "fraction": "decimal"})
    # 5 cm of snow and 7/8 of cloud cover as `values` converts and rounds them, under a `mile` target
    # and a `decimal` one for a fraction (the default, percent, keeps 87.5 whole)
    snow_depth = round(
        unit_converter.get_lambda("centimeter", "length_short")(5.0), unit_converter.decimals("centimeter", "mile")
    )
    cloud_cover = round(
        unit_converter.get_lambda("one_eighth", "fraction")(7.0), unit_converter.decimals("one_eighth", "decimal")
    )
    assert snow_depth != 0.0
    assert cloud_cover == 0.875

    latitude, longitude = 50.0, 8.9
    offsets = {"00001": (-0.03, -0.03), "00002": (-0.03, 0.03), "00003": (0.03, 0.03), "00004": (0.03, -0.03)}
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": 100.0,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )
    timestamps = [dt.datetime(2021, 2, day, tzinfo=ZoneInfo("UTC")) for day in (1, 2, 3)]

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: DwdObservationValues) -> Iterator[object]:  # noqa: ARG001
        for station_id in offsets:
            df = pl.DataFrame(
                [
                    {
                        "station_id": station_id,
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": parameter,
                        "timestamp": timestamp,
                        "value": value,
                        "quality_flags": "10",
                    }
                    for parameter, value in (("snow_depth", snow_depth), ("cloud_cover_total_mean", cloud_cover))
                    for timestamp in timestamps
                ],
            )
            yield SimpleNamespace(df=df)

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "query", _query)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "snow_depth"), ("daily", "climate_summary", "cloud_cover_total_mean")],
        start=timestamps[0],
        end=timestamps[-1],
        options=Options(unit_targets={"length_short": "mile", "fraction": "decimal"}),
    )
    get_df = get_interpolated_df if method == "interpolate" else get_summarized_df
    df = get_df(request, latitude, longitude)
    assert df.height == 6
    values = dict(df.group_by("parameter").agg(pl.col("value").unique()).iter_rows())
    assert values == {"snow_depth": [snow_depth], "cloud_cover_total_mean": [cloud_cover]}


def test_decimals_for_keeps_a_reading_in_a_small_source_unit_when_units_are_not_converted() -> None:
    """A value left in its source unit is rounded as finely as one converted into it from the target.

    `dwd/road` publishes a precipitation intensity in mm/s, where 0.1 mm/h is 0.0000278. A fixed four
    decimals rounded that to 0.0; seven, what a value converted from mm/h into mm/s is rounded to,
    keep it. A source unit whose numbers run no smaller than the target's keeps four.
    """
    from wetterdienst.core.util import decimals_for  # noqa: PLC0415
    from wetterdienst.model.unit import UnitConverter  # noqa: PLC0415
    from wetterdienst.provider.dwd.road import DwdRoadRequest  # noqa: PLC0415

    (intensity,) = DwdRoadRequest(parameters=[("15_minutes", "data", "precipitation_intensity")]).parameters
    temperature, snow_depth = DwdObservationRequest(
        parameters=[
            ("daily", "climate_summary", "temperature_air_mean_2m"),
            ("daily", "climate_summary", "snow_depth"),
        ],
    ).parameters
    unit_converter = UnitConverter()
    assert intensity.unit == "millimeter_per_second"
    decimals = decimals_for(intensity, unit_converter, convert_units=False)
    assert decimals == unit_converter.decimals("millimeter_per_hour", "millimeter_per_second") == 7
    assert round(0.1 / 3600, decimals) == pytest.approx(0.1 / 3600, rel=1e-3)
    # a conversion to mm/h makes the reading larger, so `values` rounds it to four
    assert decimals_for(intensity, unit_converter, convert_units=True) == 4
    assert decimals_for(temperature, unit_converter, convert_units=False) == 4
    assert decimals_for(snow_depth, unit_converter, convert_units=False) == 4


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_interpolate_and_summarize_keep_a_reading_in_a_small_source_unit_when_units_are_not_converted(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """With `convert_units` off, a reading published in mm/s is not rounded away.

    `values` returns 0.1 mm/h of `dwd/road` precipitation intensity as the 0.0000278 mm/s it was
    published as. Both rounded every unconverted value to four decimals, so it came back as 0.0, and
    0.5 mm/h (0.000139 mm/s) as 0.0001, 28 % off. Four stations around the point all report the same
    readings, so whichever of them a result is drawn from, it is what `values` returned. The
    stations and their readings are stubbed, so nothing leaves the machine.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.road import DwdRoadRequest  # noqa: PLC0415
    from wetterdienst.provider.dwd.road import api as road_api  # noqa: PLC0415

    latitude, longitude = 52.5, 13.4
    offsets = {"A001": (-0.03, -0.03), "A002": (-0.03, 0.03), "A003": (0.03, 0.03), "A004": (0.03, -0.03)}
    stations = pl.DataFrame(
        [
            {
                "resolution": "15_minutes",
                "dataset": "data",
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": 40.0,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )
    # 0.1 mm/h and 0.5 mm/h as published, in mm/s, which is what `values` returns unconverted
    readings = {
        dt.datetime(2025, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC")): 0.1 / 3600,
        dt.datetime(2025, 1, 1, 0, 15, tzinfo=ZoneInfo("UTC")): 0.5 / 3600,
    }

    def _filter_by_distance(
        self: DwdRoadRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: road_api.DwdRoadValues) -> Iterator[object]:  # noqa: ARG001
        for station_id in offsets:
            df = pl.DataFrame(
                [
                    {
                        "station_id": station_id,
                        "resolution": "15_minutes",
                        "dataset": "data",
                        "parameter": "precipitation_intensity",
                        "timestamp": timestamp,
                        "value": value,
                        "quality_flags": None,
                    }
                    for timestamp, value in readings.items()
                ],
                schema_overrides={"quality_flags": pl.String},
            )
            yield SimpleNamespace(df=df)

    # the readings are stubbed, so nothing needs the BUFR decoder this network otherwise asks for
    monkeypatch.setattr(road_api, "require_bufr", lambda _what: None)
    monkeypatch.setattr(DwdRoadRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(road_api.DwdRoadValues, "query", _query)
    request = DwdRoadRequest(
        parameters=[("15_minutes", "data", "precipitation_intensity")],
        start=min(readings),
        end=max(readings),
        options=Options(convert_units=False),
    )
    get_df = get_interpolated_df if method == "interpolate" else get_summarized_df
    df = get_df(request, latitude, longitude)
    assert df.get_column("timestamp").to_list() == list(readings)
    assert df.get_column("value").to_list() == pytest.approx(list(readings.values()), rel=1e-3)


@pytest.mark.parametrize(
    ("centre_latitude", "d_latitude", "d_longitude"),
    [(50.0, 0.01, -0.05), (50.0, 0.01, 0.05), (0.0, 0.01, -0.05), (0.0, -0.01, -0.05)],
    ids=["zone_32", "zone_33", "zone_32_north_of_the_equator", "zone_32_south_of_the_equator"],
)
def test_interpolation_places_stations_across_a_utm_zone_boundary_in_the_point_s_frame(
    monkeypatch: pytest.MonkeyPatch,
    centre_latitude: float,
    d_latitude: float,
    d_longitude: float,
) -> None:
    """Stations either side of a UTM zone boundary are placed in the frame of the point.

    Zones 32 and 33 meet at 12 deg E. Each station was projected into its own zone, so at 50 deg N
    the two stations at 12.1 deg E sat some 415 km west of the two at 11.9 deg E, the point fell
    outside every group of four, and the interpolation came back empty, on whichever side of the
    boundary the point lies. At the equator the two stations across it from the point were also
    10000 km off, by the false northing of the southern hemisphere. The readings rise linearly,
    by 20 per degree east and 10 per degree north from 10 at the centre, 12 deg E, which a linear
    interpolation over a few kilometres reproduces at the point up to the curvature of the
    projection. The stations and their readings are stubbed, so nothing leaves the machine.
    """
    import utm  # noqa: PLC0415

    from wetterdienst.core.interpolate import get_interpolated_df, request_stations  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    latitude, longitude = centre_latitude + d_latitude, 12 + d_longitude

    def reading(lat: float, lon: float) -> float:
        return 10 + 20 * (lon - 12) + 10 * (lat - centre_latitude)

    offsets = {"00001": (-0.05, -0.1), "00002": (-0.05, 0.1), "00003": (0.05, 0.1), "00004": (0.05, -0.1)}
    corners = {station_id: (centre_latitude + d_lat, 12 + d_lon) for station_id, (d_lat, d_lon) in offsets.items()}
    distances = {"00001": 7.0, "00002": 8.0, "00003": 9.0, "00004": 10.0}
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": lat,
                "longitude": lon,
                "elevation": 100.0,
                "distance": distances[station_id],
            }
            for station_id, (lat, lon) in corners.items()
        ],
    )
    timestamp = dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC"))

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: DwdObservationValues) -> Iterator[object]:  # noqa: ARG001
        for station_id, (lat, lon) in corners.items():
            yield SimpleNamespace(
                df=pl.DataFrame(
                    [
                        {
                            "station_id": station_id,
                            "resolution": "daily",
                            "dataset": "climate_summary",
                            "parameter": "temperature_air_mean_2m",
                            "timestamp": timestamp,
                            "value": reading(lat, lon),
                            "quality_flags": "10",
                        },
                    ],
                ),
            )

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "query", _query)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=timestamp,
        end=timestamp,
    )
    df = get_interpolated_df(request, latitude, longitude)
    assert df.height == 1
    row = df.row(0, named=True)
    # 9.1 at 0.01 deg north of the centre and 11.95 deg E, 11.1 at 12.05 deg E, 8.9 at 0.01 deg south
    assert row["value"] == pytest.approx(reading(latitude, longitude), abs=0.01)
    assert row["distance_mean"] == 8.5
    assert sorted(row["taken_station_ids"]) == list(corners)
    # a caller of `request_stations` that does not pass the zone gets the point's zone all the same
    utm_x, utm_y, zone_number, zone_letter = utm.from_latlon(latitude, longitude)
    placed = request_stations(request, latitude, longitude, utm_x=utm_x, utm_y=utm_y)[0]
    assert (
        placed
        == request_stations(request, latitude, longitude, utm_x=utm_x, utm_y=utm_y, zone=(zone_number, zone_letter))[0]
    )


def test_interpolation_leaves_out_a_station_beyond_what_utm_covers(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A station south of 80 deg S, in reach of a point north of it, is left out of the interpolation.

    UTM ends at 80 deg S, so projecting such a station raised `OutOfRangeError` and failed the whole
    interpolation for a point that UTM does cover. The nearest station lies beyond, the other four
    surround the point, and the readings are all the same, so the answer is theirs. The stations and
    their readings are stubbed, so nothing leaves the machine.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    latitude, longitude = -79.98, 165.0
    coordinates = {
        "00000": (-80.01, 165.0),
        "00001": (-80.0, 164.8),
        "00002": (-80.0, 165.2),
        "00003": (-79.9, 165.2),
        "00004": (-79.9, 164.8),
    }
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": lat,
                "longitude": lon,
                "elevation": 100.0,
                "distance": 3.0 + index,
            }
            for index, (station_id, (lat, lon)) in enumerate(coordinates.items())
        ],
    )
    timestamp = dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC"))

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: DwdObservationValues) -> Iterator[object]:  # noqa: ARG001
        for station_id in coordinates:
            yield SimpleNamespace(
                df=pl.DataFrame(
                    [
                        {
                            "station_id": station_id,
                            "resolution": "daily",
                            "dataset": "climate_summary",
                            "parameter": "temperature_air_mean_2m",
                            "timestamp": timestamp,
                            "value": -20.0,
                            "quality_flags": "10",
                        },
                    ],
                ),
            )

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "query", _query)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")],
        start=timestamp,
        end=timestamp,
    )
    with caplog.at_level(logging.INFO, logger="wetterdienst.core.interpolate"):
        df = get_interpolated_df(request, latitude, longitude)
    assert "station 00000 lies beyond the 80 deg S to 84 deg N UTM covers and is left out" in caplog.text
    assert df.height == 1
    row = df.row(0, named=True)
    assert row["value"] == -20.0
    assert sorted(row["taken_station_ids"]) == ["00001", "00002", "00003", "00004"]
    assert row["distance_mean"] == 5.5


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
@pytest.mark.parametrize(
    "options",
    [
        {"humanize": False},
        {"shape": "wide"},
        {"humanize": False, "shape": "wide"},
    ],
)
def test_interpolate_and_summarize_answer_whatever_shape_and_naming_the_options_ask_for(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    options: dict,
) -> None:
    """`humanize=False` and `shape="wide"` still give an estimate, named as the caller asked.

    Both picked a parameter's rows by its canonical name and read a `value` column, so with
    `humanize=False` -- the rows named `tmk` -- nothing matched and the result came back empty,
    and a wide frame, which has no `value` column, raised `ColumnNotFoundError` (GH-2331). The
    stations and their readings are stubbed below `query()`, so the naming and shaping it applies
    still run and nothing leaves the machine.
    """
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    latitude, longitude = 50.0, 8.9
    offsets = {"00001": (-0.03, -0.03), "00002": (-0.03, 0.03), "00003": (0.03, 0.03), "00004": (0.03, -0.03)}
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": 100.0,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )
    timestamps = [dt.datetime(2021, 2, day, tzinfo=ZoneInfo("UTC")) for day in (1, 2, 3)]

    def _all(self: DwdObservationRequest) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.ALL)

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _collect_station_data(
        self: DwdObservationValues,  # noqa: ARG001
        station_id: str,
        available_datasets: list,  # noqa: ARG001
    ) -> pl.DataFrame:
        # named by the source, as `query()` has them before it humanizes and widens the frame
        return pl.DataFrame(
            [
                {
                    "station_id": station_id,
                    "resolution": "daily",
                    "dataset": "climate_summary",
                    "parameter": parameter,
                    "timestamp": timestamp,
                    "value": value,
                    "quality_flags": "10",
                }
                for parameter, value in (("tmk", 10.0), ("txk", 12.0))
                for timestamp in timestamps
            ],
        )

    monkeypatch.setattr(DwdObservationRequest, "all", _all)
    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "_collect_station_data", _collect_station_data)
    request = DwdObservationRequest(
        parameters=[
            ("daily", "climate_summary", "temperature_air_mean_2m"),
            ("daily", "climate_summary", "temperature_air_max_2m"),
        ],
        start=timestamps[0],
        end=timestamps[-1],
        options=options,
    )
    df = getattr(request, method)(latlon=(latitude, longitude)).df
    humanize = options.get("humanize", True)
    # sorted by the names the frame carries, as `values` sorts them: `txk` follows `tmk`, while
    # `temperature_air_max_2m` comes before `temperature_air_mean_2m`
    expected = (
        [("temperature_air_max_2m", 12.0), ("temperature_air_mean_2m", 10.0)]
        if humanize
        else [("tmk", 10.0), ("txk", 12.0)]
    )
    assert df.get_column("parameter").to_list() == [name for name, _ in expected for _ in timestamps]
    assert df.get_column("timestamp").to_list() == timestamps * 2
    assert df.get_column("value").to_list() == [value for _, value in expected for _ in timestamps]
    # read on a copy: the caller's request keeps the options it was given
    assert request.options.humanize is humanize
    assert request.options.shape == options.get("shape", "long")


@pytest.mark.parametrize("hourly_first", [True, False], ids=["hourly_first", "daily_first"])
@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_interpolate_and_summarize_take_an_elevation_any_resolution_of_a_station_knows(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    *,
    hourly_first: bool,
) -> None:
    """A station ranked once per requested resolution answers with an elevation any of its rows knows.

    Two resolutions' station lists can disagree about a station: NOAA GHCN's hourly list gives no
    elevation for hundreds of the stations its daily list does. Both the walk and the count taken
    before it kept the nearest of a station's rows, so with the hourly row nearer every station here
    stood without an elevation and the request at one was refused -- and answered with the daily row
    nearer. Each station stands at the elevation asked about, so the readings come back as they are.
    The stations and their readings are stubbed, so nothing leaves the machine.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    latitude, longitude = 50.0, 8.9
    offsets = {"00001": (-0.03, -0.03), "00002": (-0.03, 0.03), "00003": (0.03, 0.03), "00004": (0.03, -0.03)}
    datasets = [("hourly", "temperature_air", None), ("daily", "climate_summary", 100.0)]
    # the hourly reading is named for a moment, the daily one for the day's mean
    parameter_of = {"hourly": "temperature_air_2m", "daily": "temperature_air_mean_2m"}
    if not hourly_first:
        datasets.reverse()
    stations = pl.DataFrame(
        [
            {
                "resolution": resolution,
                "dataset": dataset,
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": elevation,
                # the first-ranked row is the nearer one, as where the two lists round a position
                # differently
                "distance": 4.0 + index / 10 + rank / 100,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
            for rank, (resolution, dataset, elevation) in enumerate(datasets)
        ],
        schema={
            "resolution": pl.String,
            "dataset": pl.String,
            "station_id": pl.String,
            "latitude": pl.Float64,
            "longitude": pl.Float64,
            "elevation": pl.Float64,
            "distance": pl.Float64,
        },
        orient="row",
    )
    timestamp = dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC"))

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: DwdObservationValues) -> Iterator[object]:  # noqa: ARG001
        for station_id in offsets:
            yield SimpleNamespace(
                df=pl.DataFrame(
                    [
                        {
                            "station_id": station_id,
                            "resolution": resolution,
                            "dataset": dataset,
                            "parameter": parameter_of[resolution],
                            "timestamp": timestamp,
                            "value": 5.0,
                            "quality_flags": "10",
                        }
                        for resolution, dataset, _ in datasets
                    ],
                ),
            )

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "query", _query)
    request = DwdObservationRequest(
        parameters=[(resolution, dataset, parameter_of[resolution]) for resolution, dataset, _ in datasets],
        start=timestamp,
        end=timestamp,
    )
    get_df = get_interpolated_df if method == "interpolate" else get_summarized_df
    df = get_df(request, latitude, longitude, 100.0)
    assert dict(df.select("resolution", "value").iter_rows()) == {"hourly": 5.0, "daily": 5.0}


def _stub_four_stations_one_at(
    monkeypatch: pytest.MonkeyPatch,
    request_class: type,
    values_class: type,
    dataset: str,
    elevation: float,
    readings: dict[str, float],
    *,
    others: float = 100.0,
) -> tuple[object, float, float, dt.datetime]:
    """Stub the stations and the readings of a request class: four around a point, "00001" nearest and at `elevation`.

    The others stand at `others` (100 m). Nothing leaves the machine: the ranking and `query()` are replaced, so the
    lapse correction of `interpolate` and `summarize` runs on what is given here.
    """
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415

    latitude, longitude = 50.0, 8.9
    offsets = {"00001": (-0.03, -0.03), "00002": (-0.03, 0.03), "00003": (0.03, 0.03), "00004": (0.03, -0.03)}
    timestamp = dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC"))
    request = request_class(
        parameters=[("daily", dataset, "temperature_air_mean_2m")],
        start=timestamp,
        end=timestamp,
    )
    (parameter,) = request.parameters
    stations = pl.DataFrame(
        [
            {
                "resolution": parameter.dataset.resolution.name,
                "dataset": parameter.dataset.name,
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": elevation if station_id == "00001" else others,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )

    def _filter_by_distance(
        self: object,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: object) -> Iterator[object]:  # noqa: ARG001
        for station_id in offsets:
            yield SimpleNamespace(
                df=pl.DataFrame(
                    [
                        {
                            "station_id": station_id,
                            "resolution": parameter.dataset.resolution.name,
                            "dataset": parameter.dataset.name,
                            "parameter": parameter.name,
                            "timestamp": timestamp,
                            "value": readings[station_id],
                            "quality_flags": "10",
                        }
                    ],
                ),
            )

    monkeypatch.setattr(request_class, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(values_class, "query", _query)
    return request, latitude, longitude, timestamp


@pytest.mark.parametrize(
    ("network", "elevation", "corrected"),
    [
        pytest.param("noaa_ghcn", 0.0, False, id="ghcn-0.0-is-unknown"),
        pytest.param("noaa_ghcn", 12.0, True, id="ghcn-12.0-is-a-height"),
        pytest.param("dwd_observation", 0.0, True, id="dwd-0.0-is-a-coast"),
    ],
)
def test_summarize_takes_a_zero_elevation_of_ghcn_for_none(
    monkeypatch: pytest.MonkeyPatch,
    network: str,
    elevation: float,
    *,
    corrected: bool,
) -> None:
    """A station of a network that lists 0.0 for an elevation it does not know is left out of an elevation (GH-3708).

    `ELEVATION_ZERO_IS_UNKNOWN` names the networks. The nearest station reads 5.0 and the next 7.0, at 100 m, and
    the point is at 100 m. The nearest is lapse-corrected at 12.0 m in GHCN and at 0.0 m in DWD (a coast), and
    left out, as a station of no elevation is, at 0.0 m in GHCN, which leaves the 7.0 of the next.
    """
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn.api import NoaaGhcnValues  # noqa: PLC0415

    request_class, values_class, dataset = {
        "noaa_ghcn": (NoaaGhcnRequest, NoaaGhcnValues, "data"),
        "dwd_observation": (DwdObservationRequest, DwdObservationValues, "climate_summary"),
    }[network]
    request, latitude, longitude, _ = _stub_four_stations_one_at(
        monkeypatch,
        request_class,
        values_class,
        dataset,
        elevation,
        {"00001": 5.0, "00002": 7.0, "00003": 7.0, "00004": 7.0},
    )
    df = get_summarized_df(request, latitude, longitude, 100.0)
    (value,) = df.get_column("value").to_list()
    if corrected:
        assert value == pytest.approx(5.0 - 0.0065 * (100.0 - elevation), abs=1e-3)
    else:
        assert value == 7.0
        assert df.get_column("taken_station_id").to_list() == ["00002"]


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_a_neighbourhood_of_ghcn_stations_all_at_0_0_is_refused_before_a_download(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """Stations in reach all at 0.0 have no elevation to correct from: refused, nothing downloaded (GH-3708).

    The count taken off the ranking reads the elevations as the walk does, so the refusal of a request that no
    station in reach can answer at an elevation comes before the first reading is fetched.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn.api import NoaaGhcnValues  # noqa: PLC0415

    request, latitude, longitude, _ = _stub_four_stations_one_at(
        monkeypatch,
        NoaaGhcnRequest,
        NoaaGhcnValues,
        "data",
        0.0,
        dict.fromkeys(("00001", "00002", "00003", "00004"), 5.0),
        others=0.0,
    )
    stubbed_query = NoaaGhcnValues.query
    downloads = 0

    def counting_query(self: NoaaGhcnValues) -> Iterator[object]:
        nonlocal downloads
        downloads += 1
        return stubbed_query(self)

    monkeypatch.setattr(NoaaGhcnValues, "query", counting_query)
    get_df = get_interpolated_df if method == "interpolate" else get_summarized_df
    with pytest.raises(NoStationsWithElevationError):
        get_df(request, latitude, longitude, 100.0)
    assert downloads == 0


@pytest.mark.parametrize(
    ("network", "elevation", "corrected"),
    [
        pytest.param("noaa_ghcn", 0.0, False, id="ghcn-0.0-is-unknown"),
        pytest.param("noaa_ghcn", 12.0, True, id="ghcn-12.0-is-a-height"),
        pytest.param("dwd_observation", 0.0, True, id="dwd-0.0-is-a-coast"),
    ],
)
def test_interpolate_takes_a_zero_elevation_of_ghcn_for_none(
    monkeypatch: pytest.MonkeyPatch,
    network: str,
    elevation: float,
    *,
    corrected: bool,
) -> None:
    """A station of a network that lists 0.0 for an elevation it does not know is left out of an elevation (GH-3708).

    Four stations read 5.0, all but the nearest at 100 m, and the point is at 100 m. A station lapse-corrected from
    its own height reads lower there, so the interpolation is under 5.0; one left out as a station of no elevation
    leaves three, which surround nothing, and the answer is null.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest  # noqa: PLC0415
    from wetterdienst.provider.noaa.ghcn.api import NoaaGhcnValues  # noqa: PLC0415

    request_class, values_class, dataset = {
        "noaa_ghcn": (NoaaGhcnRequest, NoaaGhcnValues, "data"),
        "dwd_observation": (DwdObservationRequest, DwdObservationValues, "climate_summary"),
    }[network]
    request, latitude, longitude, _ = _stub_four_stations_one_at(
        monkeypatch,
        request_class,
        values_class,
        dataset,
        elevation,
        dict.fromkeys(("00001", "00002", "00003", "00004"), 5.0),
    )
    # the point is near the station that differs, which weighs most there
    values = get_interpolated_df(request, latitude - 0.02, longitude - 0.02, 100.0).get_column("value").to_list()
    if corrected:
        (value,) = values
        assert value is not None
        assert 5.0 - 0.0065 * (100.0 - elevation) < value < 4.8
    else:
        assert values in ([], [None])


@pytest.mark.parametrize("method", ["interpolate", "summarize"])
def test_interpolate_and_summarize_collect_the_dates_of_the_stations_that_gave_a_value(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """The dates the source states for the stations an estimate is made from are handed back for the answer (GH-2567).

    Each of four stations around the point has a date of its own, by the id of the station.
    """
    from wetterdienst.core.interpolate import get_interpolated_df  # noqa: PLC0415
    from wetterdienst.core.summarize import get_summarized_df  # noqa: PLC0415
    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    latitude, longitude = 50.0, 8.9
    offsets = {"00001": (-0.03, -0.03), "00002": (-0.03, 0.03), "00003": (0.03, 0.03), "00004": (0.03, -0.03)}
    # the nearest station is not the newest
    dates = {
        station_id: dt.datetime(2026, 10, day, tzinfo=ZoneInfo("UTC"))
        for station_id, day in zip(offsets, (20, 23, 21, 22), strict=True)
    }
    stations = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "climate_summary",
                "station_id": station_id,
                "latitude": latitude + d_lat,
                "longitude": longitude + d_lon,
                "elevation": 100.0,
                "distance": 4.0 + index / 10,
            }
            for index, (station_id, (d_lat, d_lon)) in enumerate(offsets.items())
        ],
    )
    timestamp = dt.datetime(2021, 2, 1, tzinfo=ZoneInfo("UTC"))

    def _filter_by_distance(
        self: DwdObservationRequest,
        latlon: tuple[float, float],  # noqa: ARG001
        distance: float,  # noqa: ARG001
        df_all: pl.DataFrame | None = None,  # noqa: ARG001
    ) -> StationsResult:
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.BY_DISTANCE)

    def _query(self: DwdObservationValues) -> Iterator[object]:  # noqa: ARG001
        for station_id in offsets:
            df = pl.DataFrame(
                [
                    {
                        "station_id": station_id,
                        "resolution": "daily",
                        "dataset": "climate_summary",
                        "parameter": "temperature_air_mean_2m",
                        "timestamp": timestamp,
                        "value": 5.0,
                        "quality_flags": "10",
                    }
                ],
            )
            yield SimpleNamespace(df=df, data_updated_at=dates[station_id])

    monkeypatch.setattr(DwdObservationRequest, "_filter_by_distance", _filter_by_distance)
    monkeypatch.setattr(DwdObservationValues, "query", _query)
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary", "temperature_air_mean_2m")], start=timestamp, end=timestamp
    )
    get_df = get_interpolated_df if method == "interpolate" else get_summarized_df
    updated: dict[str, dt.datetime] = {}

    df = get_df(request, latitude, longitude, data_updated=updated)

    assert df.height == 1
    # the dates of the stations that gave a value, by their ids
    assert updated == dates

    # and the result has the newest of the stations it names: all four of an interpolation, the nearest of a summary
    result = (
        request._interpolate((latitude, longitude), None, df_all=stations)  # noqa: SLF001
        if method == "interpolate"
        else request._summarize((latitude, longitude), None, df_all=stations)  # noqa: SLF001
    )
    named = set(result.df_stations.get_column("station_id"))
    assert named
    assert result.data_updated_at == max(dates[station_id] for station_id in named)
    if method == "summarize":
        # all four gave a value and were noted, and the three that are not named in the result, one of which is newer
        # than the nearest, do not date it
        assert named == {"00001"}
        assert max(dates.values()) > dates["00001"]
        assert result.data_updated_at == dates["00001"]
