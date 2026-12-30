# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for IPMA (Portugal) observation provider."""

import datetime as dt
import logging
from io import BytesIO
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.model.schema import STATIONS_SCHEMA
from wetterdienst.provider.ipma.observation import IpmaObservationRequest
from wetterdienst.provider.ipma.observation import api as ipma_api
from wetterdienst.provider.ipma.observation.parser import (
    extract_ipma_station_observations,
    parse_ipma_observations,
    parse_ipma_observations_feed,
    parse_ipma_stations,
)
from wetterdienst.settings import Settings
from wetterdienst.util.network import File

UTC = ZoneInfo("UTC")


def test_parse_ipma_stations() -> None:
    """The GeoJSON catalogue maps to one row per station; coordinates come from the geometry."""
    content = (
        b'[{"geometry": {"type": "Point", "coordinates": [-9.1333, 38.7667]}, "type": "Feature", '
        b'"properties": {"idEstacao": 1200579, "localEstacao": "Lisboa (Geof\xc3\xadsico)"}}]'
    )
    df = parse_ipma_stations(content)
    assert df.to_dicts() == [
        {
            "station_id": "1200579",
            "name": "Lisboa (Geofísico)",
            "latitude": 38.7667,
            "longitude": -9.1333,
        },
    ]


def test_parse_ipma_stations_feature_collection() -> None:
    """A standard GeoJSON FeatureCollection wrapper is accepted as well as the bare array."""
    content = (
        b'{"type": "FeatureCollection", "features": [{"geometry": {"type": "Point", '
        b'"coordinates": [-9.1333, 38.7667]}, "type": "Feature", '
        b'"properties": {"idEstacao": 1200579, "localEstacao": "Lisboa"}}]}'
    )
    df = parse_ipma_stations(content)
    assert df.to_dicts() == [
        {"station_id": "1200579", "name": "Lisboa", "latitude": 38.7667, "longitude": -9.1333},
    ]


def _stations_of(monkeypatch: pytest.MonkeyPatch, catalogue: bytes) -> pl.DataFrame:
    """Give the stations the core hands out for a `stations.json` of this content."""
    monkeypatch.setattr(
        ipma_api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(catalogue), status=200),
    )
    return IpmaObservationRequest(parameters=[("hourly", "data")], settings=Settings(cache_disable=True)).all().df


def test_ipma_observation_stations_have_a_position_and_no_period_or_elevation(monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalogue gives a name and a position: the rest of the stations frame is null (GH-2627)."""
    df = _stations_of(
        monkeypatch,
        b'[{"geometry": {"type": "Point", "coordinates": [-9.1333, 38.7667]}, "type": "Feature", '
        b'"properties": {"idEstacao": 1200579, "localEstacao": "Lisboa"}}]',
    )
    assert df.schema == STATIONS_SCHEMA
    assert df.to_dicts() == [
        {
            "resolution": "hourly",
            "dataset": "data",
            "station_id": "1200579",
            "start_timestamp": None,
            "end_timestamp": None,
            "latitude": 38.7667,
            "longitude": -9.1333,
            "elevation": None,
            "name": "Lisboa",
            "region": None,
            "wmo_id": None,
            "wigos_id": None,
            "icao_id": None,
        },
    ]


@pytest.mark.parametrize("catalogue", [b"[]", b'{"type": "FeatureCollection", "features": []}', b'"nothing"'])
def test_ipma_observation_stations_of_a_catalogue_without_a_feature_are_a_download_error(
    monkeypatch: pytest.MonkeyPatch,
    catalogue: bytes,
) -> None:
    """A catalogue that lists no station is no answer (GH-5360)."""
    with pytest.raises(DownloadError, match="holds no station"):
        _stations_of(monkeypatch, catalogue)


def _read(df: pl.DataFrame) -> pl.DataFrame:
    """Read the value of the parser's frame as the core does: the parser hands over the text of the feed."""
    return df.with_columns(pl.col("value").cast(pl.Float64, strict=False))


def test_parse_ipma_observations_feed_extract_multiple_stations() -> None:
    """The feed is deserialised once and reused to extract each station independently."""
    content = b'{"2026-07-29T14:00": {"1200579": {"temperatura": 27.5}, "1210881": {"temperatura": 19.0}}}'
    feed = parse_ipma_observations_feed(content)
    assert set(feed["2026-07-29T14:00"]) == {"1200579", "1210881"}
    first = _read(extract_ipma_station_observations(feed, station_id="1200579"))
    second = _read(extract_ipma_station_observations(feed, station_id="1210881"))
    assert first.filter(pl.col("parameter") == "temperatura")["value"].to_list() == [27.5]
    assert second.filter(pl.col("parameter") == "temperatura")["value"].to_list() == [19.0]


def test_parse_ipma_observations_feed_rejects_non_object() -> None:
    """A payload that is not a JSON object yields an empty feed rather than raising."""
    assert parse_ipma_observations_feed(b"[]") == {}


def test_parse_ipma_observations_sentinel_and_wind_code() -> None:
    """-99 sentinels become null and the wind-direction code is converted to degrees."""
    content = (
        b'{"2026-07-29T14:00": {"1200579": {'
        b'"temperatura": 27.5, "humidade": 54.0, "pressao": 1018.6, '
        b'"intensidadeVento": 3.1, "intensidadeVentoKM": 11.2, "idDireccVento": 4, '
        b'"precAcumulada": -99.0, "radiacao": 3151.3}}}'
    )
    df = _read(parse_ipma_observations(content, station_id="1200579"))
    by_param = {row["parameter"]: row["value"] for row in df.to_dicts()}
    assert by_param["temperatura"] == 27.5
    assert by_param["humidade"] == 54.0
    assert by_param["pressao"] == 1018.6
    assert by_param["intensidadeVento"] == 3.1
    assert by_param["idDireccVento"] == 135.0  # code 4 == SE == 135°
    assert by_param["precAcumulada"] is None  # -99 sentinel -> null
    assert by_param["radiacao"] == 3151.3
    # intensidadeVentoKM is not a mapped parameter -> not emitted
    assert "intensidadeVentoKM" not in by_param
    assert df["timestamp"].to_list() == [dt.datetime(2026, 7, 29, 14, 0, tzinfo=UTC)] * len(df)


@pytest.mark.parametrize(
    ("code", "expected_degrees"),
    [
        (0, None),  # "sem rumo" (no direction) -> null (not 0°)
        (1, 360.0),  # N, written 360 as 0 is the calm
        (2, 45.0),  # NE
        (3, 90.0),  # E
        (4, 135.0),  # SE
        (5, 180.0),  # S
        (6, 225.0),  # SW
        (7, 270.0),  # W
        (8, 315.0),  # NW
        (9, 360.0),  # N (alias of 1)
    ],
)
def test_parse_ipma_observations_wind_direction_codes(code: int, expected_degrees: float | None) -> None:
    """Every IPMA wind-direction code 0-9 maps to the expected degrees (0/sem rumo -> null, 1 and 9 are north, 360)."""
    content = f'{{"2026-07-29T14:00": {{"1200579": {{"idDireccVento": {code}}}}}}}'.encode()
    df = _read(parse_ipma_observations(content, station_id="1200579"))
    wind = df.filter(pl.col("parameter") == "idDireccVento")
    assert wind["value"].to_list() == [expected_degrees]


def test_parse_ipma_observations_skips_absent_station() -> None:
    """A station that reported nothing for a timestamp is skipped."""
    content = b'{"2026-07-29T14:00": {"9999999": {"temperatura": 20.0}}}'
    df = parse_ipma_observations(content, station_id="1200579")
    assert df.is_empty()


def test_ipma_observation_values_of_a_station_absent_from_the_feed_are_the_empty_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station the feed holds no reading of answers with no rows (GH-2627)."""
    stations = (
        b'[{"geometry": {"type": "Point", "coordinates": [-9.1, 38.7]}, "type": "Feature", '
        b'"properties": {"idEstacao": 1200579, "localEstacao": "Lisboa"}}]'
    )
    feed = b'{"2026-10-10T12:00": {"9999999": {"temperatura": 20.0}}}'

    def download_file(url: str, **_: object) -> File:
        return File(url=url, content=BytesIO(feed if url.endswith("observations.json") else stations), status=200)

    monkeypatch.setattr(ipma_api, "download_file", download_file)
    result = (
        IpmaObservationRequest(
            parameters=[("hourly", "data")],
            start=dt.datetime(2026, 10, 10, 11, tzinfo=UTC),
            end=dt.datetime(2026, 10, 10, 14, tzinfo=UTC),
            settings=Settings(cache_disable=True),
        )
        .filter_by_station_id("1200579")
        .values()
        .all()
    )
    assert result.df.is_empty()
    assert result.df.schema["value"] == pl.Float64


def test_ipma_observation_a_text_or_nan_value_is_null_and_the_station_kept(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A value cell that is a text and no number, or a JSON NaN, is null and counted; the station's readings stay.

    `float("n/a")` raised and failed the request (GH-3222). The parser hands the text over to the
    core, which reads it as a number and says in one debug line how many cells were none.
    """
    stations = (
        b'[{"geometry": {"type": "Point", "coordinates": [-9.1, 38.7]}, "type": "Feature", '
        b'"properties": {"idEstacao": 1200579, "localEstacao": "Lisboa"}}]'
    )
    feed = (
        b'{"2026-10-10T12:00": {"1200579": {"temperatura": "n/a", "humidade": NaN, "pressao": 1018.6, '
        b'"idDireccVento": "x"}}}'
    )

    def download_file(url: str, **_: object) -> File:
        return File(url=url, content=BytesIO(feed if url.endswith("observations.json") else stations), status=200)

    monkeypatch.setattr(ipma_api, "download_file", download_file)
    with caplog.at_level(logging.DEBUG, logger="wetterdienst.model.values"):
        df = (
            IpmaObservationRequest(
                parameters=[("hourly", "data")],
                start=dt.datetime(2026, 10, 10, 11, tzinfo=UTC),
                end=dt.datetime(2026, 10, 10, 14, tzinfo=UTC),
                settings=Settings(cache_disable=True),
            )
            .filter_by_station_id("1200579")
            .values()
            .all()
            .df
        )
    # the pressure, the one reading of the four
    assert df.get_column("value").to_list() == [pytest.approx(1018.6)]
    assert "IpmaObservationValues: 3 of 7 value cells are no number and are null" in caplog.text


# ---------------------------------------------------------------------------
# Remote tests -- hit the live (key-less) IPMA feed. It is a rolling ~1-day window, so values
# are time-dependent; assert structure/ranges rather than exact numbers. An outage skips the test
# (the `remote` marker, see `tests/conftest.py`).
# ---------------------------------------------------------------------------


@pytest.mark.remote
def test_ipma_observation_stations() -> None:
    """The station catalogue resolves to a populated set of Portuguese stations."""
    df = IpmaObservationRequest(parameters=[("hourly", "data")]).all().df
    assert df.height > 100
    assert df["resolution"].unique().to_list() == ["hourly"]
    # mainland Portugal + Azores/Madeira: latitudes ~30-42 N, longitudes ~-32 to -6 E
    assert df["latitude"].min() > 29.0
    assert df["latitude"].max() < 43.0
    assert df["longitude"].min() > -32.0
    assert df["longitude"].max() < -5.0


@pytest.mark.remote
def test_ipma_observation_values() -> None:
    """A station returns recent hourly values with sane ranges and 45°-quantised wind direction."""
    request = IpmaObservationRequest(
        parameters=[("hourly", "data")],
        start=dt.datetime.now(UTC) - dt.timedelta(hours=24),
        end=dt.datetime.now(UTC),
    )
    station_id = request.all().df["station_id"][0]
    df = request.filter_by_station_id(station_id).values().all().df
    assert not df.is_empty()
    assert df["resolution"].unique().to_list() == ["hourly"]
    assert set(df["parameter"].unique().to_list()) <= {
        "temperature_air_mean_2m",
        "humidity_relative_mean",
        "pressure_air_sea_level_mean",
        "wind_speed",
        "wind_direction",
        "precipitation_amount",
        "radiation_global",
    }
    # wind direction is emitted in degrees, quantised to the 8-point compass (multiples of 45), north being 360
    wind = df.filter(pl.col("parameter") == "wind_direction").drop_nulls("value")
    assert all(v % 45 == 0 and 0 < v <= 360 for v in wind["value"].to_list())


def test_ipma_descriptions_state_what_the_field_list_states() -> None:
    """Every IPMA row says the height and the period its field list gives, and none claims a statistic it does not.

    The field list says "média da hora" of three fields, "valor acumulado da hora" of the precipitation, a height of
    10 m for the wind and 1.5 m for the rest, and nothing about a statistic or a period of the wind and the radiation
    (GH-3136). The canonical sentences these rows read before say neither.
    """
    descriptions = {
        parameter.name_original: parameter.description
        for parameter in IpmaObservationRequest.metadata["hourly"]["data"]
    }
    for field in ("temperatura", "humidade"):
        assert "1.5 m" in descriptions[field], field
        assert "hourly mean" in descriptions[field], field
    assert "hourly mean" in descriptions["pressao"]
    assert "10 m" in descriptions["intensidadeVento"]
    assert "10 m" in descriptions["idDireccVento"]
    # the wind and the radiation state no statistic, so none of them says a mean
    for field in ("intensidadeVento", "idDireccVento", "radiacao"):
        assert "mean" not in descriptions[field], field
    assert descriptions["idDireccVento"].startswith("Class of the predominant wind direction")
    assert "1.5 m" in descriptions["precAcumulada"]
    assert "over the hour" in descriptions["precAcumulada"]
    # the radiation's sentence is the unit and no more of what the source says
    assert "states neither a period" in descriptions["radiacao"]
