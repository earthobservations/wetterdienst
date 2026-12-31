# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for FMI observation provider."""

import datetime as dt
from io import BytesIO
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from tests.provider.fmi.empty_answer import record_answers, skip_if_fmi_answers_empty
from wetterdienst.exceptions import DownloadError
from wetterdienst.model.schema import STATIONS_SCHEMA
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.fmi.observation.api import FmiObservationValues
from wetterdienst.provider.fmi.observation.parser import (
    extract_exception_text,
    parse_fmi_observations,
    parse_fmi_stations,
)
from wetterdienst.util.network import File

HELSINKI_KAISANIEMI = "100971"
UTC = ZoneInfo("UTC")


def test_parse_fmi_observations_trace_sentinel() -> None:
    """FMI's -1 'no precipitation/no snow' sentinel is normalised to 0.0, other values untouched."""
    content = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection
        xmlns:wfs="http://www.opengis.net/wfs/2.0"
        xmlns:BsWfs="http://xml.fmi.fi/schema/wfs/2.0">
      <wfs:member>
        <BsWfs:BsWfsElement>
          <BsWfs:Time>2024-01-01T00:00:00Z</BsWfs:Time>
          <BsWfs:ParameterName>rrday</BsWfs:ParameterName>
          <BsWfs:ParameterValue>-1.0</BsWfs:ParameterValue>
        </BsWfs:BsWfsElement>
      </wfs:member>
      <wfs:member>
        <BsWfs:BsWfsElement>
          <BsWfs:Time>2024-01-01T00:00:00Z</BsWfs:Time>
          <BsWfs:ParameterName>snow</BsWfs:ParameterName>
          <BsWfs:ParameterValue>-1.0</BsWfs:ParameterValue>
        </BsWfs:BsWfsElement>
      </wfs:member>
      <wfs:member>
        <BsWfs:BsWfsElement>
          <BsWfs:Time>2024-01-01T00:00:00Z</BsWfs:Time>
          <BsWfs:ParameterName>tday</BsWfs:ParameterName>
          <BsWfs:ParameterValue>-1.0</BsWfs:ParameterValue>
        </BsWfs:BsWfsElement>
      </wfs:member>
      <wfs:member>
        <BsWfs:BsWfsElement>
          <BsWfs:Time>2024-01-01T00:00:00Z</BsWfs:Time>
          <BsWfs:ParameterName>rrday</BsWfs:ParameterName>
          <BsWfs:ParameterValue>NaN</BsWfs:ParameterValue>
        </BsWfs:BsWfsElement>
      </wfs:member>
    </wfs:FeatureCollection>"""
    df = parse_fmi_observations(content)
    values = {(row["parameter"], row["value"]) for row in df.select("parameter", "value").to_dicts()}
    # -1 sentinel -> 0.0 for precipitation and snow depth
    assert ("rrday", 0.0) in values
    assert ("snow", 0.0) in values
    # -1 is a real reading for temperature and must be preserved
    assert ("tday", -1.0) in values
    # NaN stays null and is never coerced to 0.0
    assert ("rrday", None) in values


def test_parse_fmi_observations_wind_direction_of_0_beside_a_calm_is_null() -> None:
    """A wind direction of 0 beside a speed of 0 is null with `raw:0.0`, north (360) is not (GH-2794, GH-3222).

    Rows as the WFS answers (fmi::observations::weather::simple, checked 2026-10-12): 100971 2025-01-03 09:00 has a
    direction of 0.0 beside a wind speed of 0.0, 101118 2025-01-05 00:00 one of 360.0 beside 3.0 m/s and 12:00 one of
    0.0 beside 0.2 m/s, which stays, as a 0 beside a wind that blows does in every provider. A temperature of 0.0 is a
    reading.
    """

    def member(time: str, name: str, value: str) -> str:
        return (
            "<wfs:member><BsWfs:BsWfsElement>"
            f"<BsWfs:Time>{time}</BsWfs:Time><BsWfs:ParameterName>{name}</BsWfs:ParameterName>"
            f"<BsWfs:ParameterValue>{value}</BsWfs:ParameterValue></BsWfs:BsWfsElement></wfs:member>"
        )

    members = [
        ("2025-01-03T09:00:00Z", "wd_10min", "0.0"),
        ("2025-01-03T09:00:00Z", "ws_10min", "0.0"),
        ("2025-01-03T09:00:00Z", "t2m", "0.0"),
        ("2025-01-05T00:00:00Z", "wd_10min", "360.0"),
        ("2025-01-05T00:00:00Z", "ws_10min", "3.0"),
        ("2025-01-05T12:00:00Z", "wd_10min", "0.0"),
        ("2025-01-05T12:00:00Z", "ws_10min", "0.2"),
    ]
    content = (
        '<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:BsWfs="http://xml.fmi.fi/schema/wfs/2.0">'
        + "".join(member(*row) for row in members)
        + "</wfs:FeatureCollection>"
    ).encode()
    df = parse_fmi_observations(content)
    assert df.select("parameter", "value", "quality_flags").rows() == [
        ("wd_10min", None, "raw:0.0"),
        ("ws_10min", 0.0, None),
        ("t2m", 0.0, None),
        ("wd_10min", 360.0, None),
        ("ws_10min", 3.0, None),
        ("wd_10min", 0.0, None),
        ("ws_10min", 0.2, None),
    ]


def test_extract_exception_text() -> None:
    """An OWS ExceptionReport is detected and its text extracted; a normal response returns None."""
    exception = b"""<?xml version="1.0" encoding="UTF-8"?>
    <ExceptionReport xmlns="http://www.opengis.net/ows/1.1" version="2.0.0">
      <Exception exceptionCode="InvalidParameterValue" locator="fmisid">
        <ExceptionText>No locations found for the query.</ExceptionText>
      </Exception>
    </ExceptionReport>"""
    assert extract_exception_text(exception) == "No locations found for the query."
    empty = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberReturned="0"/>"""
    assert extract_exception_text(empty) is None


def test_parse_fmi_stations_active_station_end_timestamp_null() -> None:
    """A trailing concrete endPosition does not override an active station's null end_timestamp."""
    content = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection
        xmlns:wfs="http://www.opengis.net/wfs/2.0"
        xmlns:gml="http://www.opengis.net/gml/3.2"
        xmlns:ef="http://inspire.ec.europa.eu/schemas/ef/4.0">
      <wfs:member>
        <ef:EnvironmentalMonitoringFacility>
          <gml:identifier codeSpace="http://xml.fmi.fi/namespace/stationcode/fmisid">100971</gml:identifier>
          <gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/name">Helsinki Kaisaniemi</gml:name>
          <gml:name codeSpace="http://xml.fmi.fi/namespace/location/region">Helsinki</gml:name>
          <gml:pos>60.17523 24.94459</gml:pos>
          <ef:operationalActivityPeriod>
            <gml:TimePeriod>
              <gml:beginPosition>1844-01-01T00:00:00Z</gml:beginPosition>
              <gml:endPosition indeterminatePosition="now"/>
            </gml:TimePeriod>
          </ef:operationalActivityPeriod>
          <gml:TimePeriod>
            <gml:beginPosition>2000-01-01T00:00:00Z</gml:beginPosition>
            <gml:endPosition>2020-01-01T00:00:00Z</gml:endPosition>
          </gml:TimePeriod>
        </ef:EnvironmentalMonitoringFacility>
      </wfs:member>
    </wfs:FeatureCollection>"""
    df = parse_fmi_stations(content)
    assert df.height == 1
    row = df.to_dicts()[0]
    assert row["station_id"] == "100971"
    # the stamp is naive, the core reads it as UTC (see the test of the operational period below)
    assert row["start_timestamp"] == dt.datetime(1844, 1, 1)  # noqa: DTZ001
    # active station: the indeterminate operational endPosition wins over the later concrete one
    assert row["end_timestamp"] is None


_CATALOGUE_HEAD = b"""<?xml version="1.0" encoding="UTF-8"?>
<wfs:FeatureCollection
    xmlns:wfs="http://www.opengis.net/wfs/2.0"
    xmlns:gml="http://www.opengis.net/gml/3.2"
    xmlns:ef="http://inspire.ec.europa.eu/schemas/ef/4.0">
"""
_CATALOGUE_FOOT = b"</wfs:FeatureCollection>"


def _facility(station_id: str, name: str, begin: str, end: bytes) -> bytes:
    return (
        b"<wfs:member><ef:EnvironmentalMonitoringFacility>"
        b'<gml:identifier codeSpace="http://xml.fmi.fi/namespace/stationcode/fmisid">%s</gml:identifier>'
        b'<gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/name">%s</gml:name>'
        b'<gml:name codeSpace="http://xml.fmi.fi/namespace/location/region">Uusimaa</gml:name>'
        b"<gml:pos>60.17523 24.94459</gml:pos>"
        b"<ef:operationalActivityPeriod><gml:TimePeriod>"
        b"<gml:beginPosition>%s</gml:beginPosition>%s"
        b"</gml:TimePeriod></ef:operationalActivityPeriod>"
        b"</ef:EnvironmentalMonitoringFacility></wfs:member>"
    ) % (station_id.encode(), name.encode(), begin.encode(), end)


def _stations_of(monkeypatch: pytest.MonkeyPatch, *facilities: bytes) -> pl.DataFrame:
    """Give the stations the core hands out for a catalogue of these facilities."""
    catalogue = _CATALOGUE_HEAD + b"".join(facilities) + _CATALOGUE_FOOT
    monkeypatch.setattr(
        fmi_api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(catalogue), status=200),
    )
    return FmiObservationRequest(parameters=[("hourly", "data", "temperature_air_2m")]).all().df


def test_fmi_observation_stations_read_the_operational_period_as_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """The period of a station is UTC, an indeterminate end (a station still reporting) is null (GH-2627)."""
    df = _stations_of(
        monkeypatch,
        _facility(
            "100971", "Helsinki Kaisaniemi", "1844-01-01T00:00:00Z", b'<gml:endPosition indeterminatePosition="now"/>'
        ),
        _facility(
            "100972", "Closed", "1950-03-01T06:30:00Z", b"<gml:endPosition>1999-12-31T23:00:00Z</gml:endPosition>"
        ),
    )
    assert df.schema == STATIONS_SCHEMA
    assert df.sort("station_id").to_dicts() == [
        {
            "resolution": "hourly",
            "dataset": "data",
            "station_id": "100971",
            "start_timestamp": dt.datetime(1844, 1, 1, tzinfo=UTC),
            "end_timestamp": None,
            "latitude": 60.17523,
            "longitude": 24.94459,
            "elevation": None,  # the catalogue has none
            "name": "Helsinki Kaisaniemi",
            "region": "Uusimaa",
            "wmo_id": None,
            "wigos_id": "0-246-0-100971",  # OSCAR holds it (the stub of tests/model/oscar_rows.py),
            "icao_id": None,
        },
        {
            "resolution": "hourly",
            "dataset": "data",
            "station_id": "100972",
            "start_timestamp": dt.datetime(1950, 3, 1, 6, 30, tzinfo=UTC),
            "end_timestamp": dt.datetime(1999, 12, 31, 23, tzinfo=UTC),
            "latitude": 60.17523,
            "longitude": 24.94459,
            "elevation": None,
            "name": "Closed",
            "region": "Uusimaa",
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
    ]


def test_fmi_observation_stations_of_a_catalogue_without_a_facility_are_a_download_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A catalogue that lists no facility is no answer: FMI has stations (GH-5360)."""
    with pytest.raises(DownloadError, match="holds no station"):
        _stations_of(monkeypatch)


def test_fmi_observation_stations_of_a_catalogue_without_any_period_keep_their_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A facility that states no period has no start and no end (the columns are all null, not missing)."""
    facility = (
        b"<wfs:member><ef:EnvironmentalMonitoringFacility>"
        b'<gml:identifier codeSpace="http://xml.fmi.fi/namespace/stationcode/fmisid">100971</gml:identifier>'
        b'<gml:name codeSpace="http://xml.fmi.fi/namespace/locationcode/name">Helsinki Kaisaniemi</gml:name>'
        b"<gml:pos>60.17523 24.94459</gml:pos>"
        b"</ef:EnvironmentalMonitoringFacility></wfs:member>"
    )
    df = _stations_of(monkeypatch, facility)
    assert df.schema == STATIONS_SCHEMA
    assert df.select("station_id", "start_timestamp", "end_timestamp", "region").rows() == [
        ("100971", None, None, None)
    ]


@pytest.mark.remote
def test_fmi_observation_stations() -> None:
    """Station metadata for Helsinki Kaisaniemi matches the FMI station catalogue."""
    request = FmiObservationRequest(
        parameters=[("hourly", "data", "temperature_air_2m")],
    ).filter_by_station_id(HELSINKI_KAISANIEMI)
    df = request.df
    assert df.select(
        pl.exclude("latitude", "longitude", "start_timestamp", "end_timestamp", "elevation")
    ).to_dicts() == [
        {
            "resolution": "hourly",
            "dataset": "data",
            "station_id": HELSINKI_KAISANIEMI,
            "name": "Helsinki Kaisaniemi",
            "region": "Helsinki",
            "wmo_id": "02978",
            "wigos_id": "0-246-0-100971",
            "icao_id": None,
        },
    ]
    # assert coordinates with a tolerance -- FMI may adjust these slightly over time
    assert df["latitude"].item() == pytest.approx(60.17523)
    assert df["longitude"].item() == pytest.approx(24.94459)


@pytest.mark.remote
def test_fmi_observation_values_hourly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hourly values at Helsinki Kaisaniemi for 2024-01-01 00:00 match the FMI reference values."""
    answers = record_answers(monkeypatch)
    df = (
        FmiObservationRequest(
            parameters=[("hourly", "data")],
            start=dt.datetime(2024, 1, 1, tzinfo=UTC),
            end=dt.datetime(2024, 1, 1, tzinfo=UTC),
        )
        .filter_by_station_id(HELSINKI_KAISANIEMI)
        .values()
        .all()
        .df
    )
    skip_if_fmi_answers_empty(df, answers)
    assert df["station_id"].unique().to_list() == [HELSINKI_KAISANIEMI]
    assert df["resolution"].unique().to_list() == ["hourly"]

    def value_at(parameter: str, hour: int) -> float:
        date = dt.datetime(2024, 1, 1, hour, tzinfo=UTC)
        return df.filter(pl.col("parameter").eq(parameter), pl.col("timestamp").eq(date)).get_column("value").item()

    assert value_at("temperature_air_2m", 0) == pytest.approx(-14.6)
    assert value_at("temperature_dew_point_2m", 0) == pytest.approx(-16.6)
    assert value_at("wind_speed_mean_last_10min", 0) == pytest.approx(2.7)
    # WG_10MIN, the strongest gust of the last 10 minutes
    assert value_at("wind_gust_max_last_10min", 0) == pytest.approx(5.0)
    assert value_at("wind_direction_mean_last_10min", 0) == pytest.approx(36.0)
    assert value_at("precipitation_amount", 0) == pytest.approx(0.0)
    # humidity is reported by FMI as percent, and returned as percent
    assert value_at("humidity_relative", 0) == pytest.approx(84.0)
    assert value_at("pressure_air_sea_level", 0) == pytest.approx(1020.1)
    assert value_at("visibility", 0) == pytest.approx(10730.0)


@pytest.mark.remote
def test_fmi_observation_values_daily(monkeypatch: pytest.MonkeyPatch) -> None:
    """Daily values at Helsinki Kaisaniemi for 2024-01-01 match the FMI reference values."""
    answers = record_answers(monkeypatch)
    df = (
        FmiObservationRequest(
            parameters=[("daily", "data")],
            start=dt.datetime(2024, 1, 1, tzinfo=UTC),
            end=dt.datetime(2024, 1, 1, tzinfo=UTC),
        )
        .filter_by_station_id(HELSINKI_KAISANIEMI)
        .values()
        .all()
        .df
    )
    skip_if_fmi_answers_empty(df, answers)
    assert df["station_id"].unique().to_list() == [HELSINKI_KAISANIEMI]
    assert df["resolution"].unique().to_list() == ["daily"]
    assert df["timestamp"].unique().to_list() == [dt.datetime(2024, 1, 1, tzinfo=UTC)]

    def value_of(parameter: str) -> float:
        return df.filter(pl.col("parameter").eq(parameter)).get_column("value").item()

    assert value_of("temperature_air_mean_2m") == pytest.approx(-15.8)
    assert value_of("temperature_air_max_2m") == pytest.approx(-13.7)
    assert value_of("temperature_air_min_2m") == pytest.approx(-17.4)


def test_fmi_observation_values_window_in_helsinki_time_across_the_clock_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window in a named zone is sent upstream and cut in UTC, across a clock change (GH-2682).

    2025-03-30 is the day Helsinki moves to summer time: its midnight is 22:00 UTC on the 29th (UTC+2) and its
    23:00 is 20:00 UTC (UTC+3). The provider converted the bounds it sends itself, so the request reached the
    window filter, which compared them with the UTC timestamps as they were and raised a polars `SchemaError`.
    """
    helsinki = ZoneInfo("Europe/Helsinki")
    sent: list[tuple[dt.datetime, dt.datetime]] = []
    stations = pl.DataFrame(
        {
            "resolution": ["hourly"],
            "dataset": ["data"],
            "station_id": [HELSINKI_KAISANIEMI],
            "start_timestamp": [dt.datetime(1950, 1, 1, tzinfo=UTC)],
            "end_timestamp": [None],
            "latitude": [60.17523],
            "longitude": [24.94459],
            "elevation": [4.0],
            "name": ["Helsinki Kaisaniemi"],
            "region": ["Helsinki"],
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
        schema_overrides={"end_timestamp": pl.Datetime("us", "UTC")},
    )
    monkeypatch.setattr(FmiObservationRequest, "_all", lambda self: stations.lazy())  # noqa: ARG005

    def collect_window(self, **kwargs: object) -> pl.DataFrame:  # noqa: ANN001, ARG001
        start, end = kwargs["start"], kwargs["end"]
        sent.append((start, end))
        hours = pl.datetime_range(start, end, interval="1h", eager=True)
        return pl.DataFrame(
            {"timestamp": hours, "parameter": "t2m", "value": 1.0, "quality_flags": None},
            schema_overrides={"timestamp": pl.Datetime("us", "UTC"), "quality_flags": pl.String},
        )

    monkeypatch.setattr(FmiObservationValues, "_collect_window", collect_window)

    df = (
        FmiObservationRequest(
            parameters=[("hourly", "data", "temperature_air_2m")],
            start=dt.datetime(2025, 3, 30, 0, tzinfo=helsinki),
            end=dt.datetime(2025, 3, 30, 23, tzinfo=helsinki),
        )
        .filter_by_station_id(HELSINKI_KAISANIEMI)
        .values()
        .all()
        .df
    )

    assert sent == [(dt.datetime(2025, 3, 29, 22, tzinfo=UTC), dt.datetime(2025, 3, 30, 20, tzinfo=UTC))]
    assert df.height == 23
    assert df["timestamp"].min() == dt.datetime(2025, 3, 29, 22, tzinfo=UTC)
    assert df["timestamp"].max() == dt.datetime(2025, 3, 30, 20, tzinfo=UTC)
