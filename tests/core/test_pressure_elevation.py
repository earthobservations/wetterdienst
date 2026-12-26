# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A pressure at station height is brought to the elevation of the point with the barometric formula (GH-5153).

The stations and their readings are stubbed below `query()`, so nothing leaves the machine. Every station reads the
pressure the standard atmosphere has at its own height, times one factor for the weather of the hour: brought to any
elevation they all read the same, which is the answer to expect.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst.core.util import falls_with_height, reduce_to_elevation
from wetterdienst.exceptions import NoStationsWithElevationError, RequestError
from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.judge import ELEVATION_PRESSURE, standard_station_pressure
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues

if TYPE_CHECKING:
    from collections.abc import Iterator

pytest.importorskip("shapely")
pytest.importorskip("utm")

UTC = ZoneInfo("UTC")
LATITUDE, LONGITUDE = 47.5, 11.0
HOUR = dt.datetime(2022, 1, 1, tzinfo=UTC)
#: latitude and longitude offsets from the point, and elevation; the four surround the point
STATIONS = {
    "00001": (-0.03, -0.045, 700.0),
    "00002": (-0.03, 0.046, 2956.0),
    "00003": (0.031, 0.047, 450.0),
    "00004": (0.032, -0.048, 1500.0),
}
#: the factor of the hour: what the pressure is of that of the standard atmosphere
WEATHER = 0.99
NAMES = ("pressure_air_site", "pressure_air_sea_level")


def _reading(station_id: str, name: str) -> float:
    """Give what a station reads, in hPa."""
    if name == "pressure_air_sea_level":
        return 1000.0 + int(station_id)
    return WEATHER * standard_station_pressure(STATIONS[station_id][2])


@pytest.fixture
def elevations() -> dict[str, float | None]:
    """Give the elevations the station list states, for a test to change."""
    return {station_id: elevation for station_id, (_, _, elevation) in STATIONS.items()}


@pytest.fixture(autouse=True)
def stubbed(monkeypatch: pytest.MonkeyPatch, elevations: dict[str, float | None]) -> None:
    """Serve the stations and their readings in place of the provider's."""

    def _all(self: DwdObservationRequest) -> StationsResult:
        stations = pl.DataFrame(
            [
                {
                    "resolution": "hourly",
                    "dataset": "pressure",
                    "station_id": station_id,
                    "latitude": LATITUDE + d_lat,
                    "longitude": LONGITUDE + d_lon,
                    "elevation": elevations[station_id],
                    "name": f"Station {station_id}",
                    "region": "Bayern",
                    "start_timestamp": dt.datetime(1990, 1, 1, tzinfo=UTC),
                    "end_timestamp": None,
                }
                for station_id, (d_lat, d_lon, _) in STATIONS.items()
            ],
            schema_overrides={"elevation": pl.Float64, "end_timestamp": pl.Datetime("us", "UTC")},
        )
        return StationsResult(request=self, df=stations, _df_all=stations, _stations_filter=StationsFilter.ALL)

    def _query(self: DwdObservationValues) -> Iterator[SimpleNamespace]:
        converter = self._unit_converter
        for station_id in STATIONS:
            rows = []
            for parameter in self._sr.request.parameters:
                value = _reading(station_id, parameter.name)
                if self._sr.options.convert_units:
                    value = converter._get_lambda(parameter.unit, converter.targets["pressure"].name)(value)  # noqa: SLF001
                rows.append(
                    {
                        "station_id": station_id,
                        "resolution": "hourly",
                        "dataset": "pressure",
                        "parameter": parameter.name,
                        "timestamp": HOUR,
                        "value": value,
                        "quality_flags": "10",
                    }
                )
            yield SimpleNamespace(df=pl.DataFrame(rows), data_updated_at=None)

    monkeypatch.setattr(DwdObservationRequest, "all", _all)
    monkeypatch.setattr(DwdObservationValues, "query", _query)


def _request(**options: object) -> DwdObservationRequest:
    """Ask for the station pressure and the pressure at sea level of one hour."""
    return DwdObservationRequest(
        parameters=[("hourly", "pressure", name) for name in NAMES], start=HOUR, end=HOUR, options=options or None
    )


def _values(df: pl.DataFrame) -> dict[str, float | None]:
    """Give the value of each parameter of an answer of one hour."""
    return dict(df.select("parameter", "value").iter_rows())


@pytest.mark.parametrize("estimate", ["interpolate", "summarize"])
def test_station_pressure_is_brought_to_the_elevation_of_the_point(estimate: str) -> None:
    """Every station brought to the point reads the same, and the pressure at sea level is left alone."""
    result = getattr(_request(), estimate)((LATITUDE, LONGITUDE), elevation=1000.0)
    values = _values(result.df)

    assert values["pressure_air_site"] == pytest.approx(WEATHER * standard_station_pressure(1000.0), abs=0.001)
    # a pressure at sea level is the same at every elevation of the point
    plain = _values(getattr(_request(), estimate)((LATITUDE, LONGITUDE)).df)
    assert values["pressure_air_sea_level"] == plain["pressure_air_sea_level"]


def test_without_an_elevation_the_pressures_stand_as_read() -> None:
    """With no elevation nothing is corrected."""
    result = _request().summarize((LATITUDE, LONGITUDE))

    for name, value, station_id in result.df.select("parameter", "value", "taken_station_id").iter_rows():
        assert value == pytest.approx(_reading(station_id, name), abs=0.001)


def test_the_answer_says_that_the_pressure_was_corrected() -> None:
    """`elevation_corrected` names the station pressure and not the pressure at sea level."""
    result = _request().interpolate((LATITUDE, LONGITUDE), elevation=1000.0)

    block = json.loads(result.to_json(with_metadata=True))["metadata"]["request"]
    assert block["elevation_corrected"] == ["hourly/pressure/pressure_air_site"]


def test_the_docs_count_the_quantities_that_are_corrected() -> None:
    """The number the docs give is the number of the table."""
    corrected = [name for name in PARAMETERS if falls_with_height(name)]

    docs = Path(__file__).parents[2] / "docs" / "usage" / "interpolation" / "method.md"
    assert f"({len(corrected)}\nparameters:" in docs.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("options", "per_hectopascal"),
    [
        ({"unit_targets": {"pressure": "kilopascal"}}, 0.1),
        ({"unit_targets": {"pressure": "pascal"}}, 100.0),
        ({"convert_units": False}, 1.0),
    ],
)
def test_the_factor_holds_in_every_unit(options: dict, per_hectopascal: float) -> None:
    """A factor needs no unit, converted or not."""
    values = _values(_request(**options).interpolate((LATITUDE, LONGITUDE), elevation=1000.0).df)

    expected = WEATHER * standard_station_pressure(1000.0) * per_hectopascal
    assert values["pressure_air_site"] == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("elevation", [None, -999.0, 99999.0])
def test_a_station_of_unknown_height_is_left_out_of_the_pressure(
    elevation: float | None, elevations: dict[str, float | None]
) -> None:
    """A missing-value code is no height, and above 44 km the formula would give no number at all."""
    elevations["00001"] = elevation
    result = _request().summarize((LATITUDE - 0.03, LONGITUDE - 0.045), elevation=1000.0)
    taken = dict(result.df.select("parameter", "taken_station_id").iter_rows())

    assert taken["pressure_air_site"] != "00001"
    assert taken["pressure_air_sea_level"] == "00001"


@pytest.mark.parametrize("estimate", ["interpolate", "summarize"])
@pytest.mark.parametrize("elevation", [-501.0, 9001.0, 50_000.0])
def test_an_elevation_no_place_has_is_refused_for_a_station_pressure(estimate: str, elevation: float) -> None:
    """The formula is not used outside the elevations of the land."""
    with pytest.raises(RequestError, match="barometric formula"):
        getattr(_request(), estimate)((LATITUDE, LONGITUDE), elevation=elevation)


@pytest.mark.parametrize("estimate", ["interpolate", "summarize"])
def test_stations_of_a_missing_value_height_are_refused_before_any_is_read(
    estimate: str, elevations: dict[str, float | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The count off the station list takes a height no land has for none, as the walk does."""
    elevations.update(dict.fromkeys(elevations, -999.0))
    monkeypatch.setattr(DwdObservationValues, "query", lambda _: pytest.fail("a station was read"))
    request = DwdObservationRequest(parameters=[("hourly", "pressure", NAMES[0])], start=HOUR, end=HOUR)

    with pytest.raises(NoStationsWithElevationError):
        getattr(request, estimate)((LATITUDE, LONGITUDE), elevation=1000.0)


@pytest.mark.parametrize("estimate", ["interpolate_by_station_id", "summarize_by_station_id"])
def test_a_named_station_of_a_missing_value_height_asks_without_an_elevation(
    estimate: str, elevations: dict[str, float | None]
) -> None:
    """The caller gave no elevation, so there is none to refuse: the readings stand as they came."""
    elevations["00001"] = -999.0
    result = getattr(_request(), estimate)("00001")

    assert result.elevation is None
    assert _values(result.df)["pressure_air_site"] == pytest.approx(_reading("00001", "pressure_air_site"), abs=0.001)


def test_the_table_and_the_plausibility_check_name_the_same_station_pressures() -> None:
    """One list of names, held in two places."""
    assert {name for name, parameter in PARAMETERS.items() if parameter.barometric} == set(ELEVATION_PRESSURE)
    assert not any(PARAMETERS[name].lapse_rate for name in ELEVATION_PRESSURE)


def test_reduce_to_elevation_multiplies_a_pressure() -> None:
    """A pressure is multiplied, and a gap stays a gap."""
    values = pl.Series("00001", [800.0, None])

    reduced = reduce_to_elevation(values, "barometric", 2000.0, 0.0)
    assert reduced[0] == pytest.approx(800.0 * 1013.25 / standard_station_pressure(2000.0))
    assert reduced[1] is None
