# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for NOAA GHCN stations."""

import datetime as dt
import logging
from collections.abc import Callable
from io import BytesIO
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests.provider.value_stubs import ghcnd_by_station, ghcnh_inventory
from wetterdienst import Settings
from wetterdienst.core.util import one_row_per_station
from wetterdienst.exceptions import (
    DownloadError,
    LocationOutOfRangeError,
    NoInternetError,
    StationLacksParametersError,
    StationNotFoundError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.noaa.ghcn import NoaaGhcnMetadata, NoaaGhcnRequest
from wetterdienst.provider.noaa.ghcn import api as ghcn_api
from wetterdienst.provider.noaa.ghcn.api import LOST_LATITUDE_SIGN_STATIONS, LOST_LONGITUDE_SIGN_STATIONS
from wetterdienst.util.network import File, download_file
from wetterdienst.util.response_warnings import begin_response, recorded_warnings


def _hourly_list_and_inventory(station_list: str) -> Callable[..., File]:
    """Serve an hourly station list, and the inventory beside it with a row for each of its stations."""

    def download_file(url: str, **_kwargs: object) -> File:
        content = ghcnh_inventory(station_list) if url.endswith("ghcnh-inventory.txt") else station_list.encode("utf8")
        return File(url=url, content=BytesIO(content), status=200)

    return download_file


@pytest.mark.remote
def test_noaa_ghcn_stations(default_settings: Settings) -> None:
    """Test fetching of NOAA GHCN stations."""
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df.head(5)
    df_expected = pl.DataFrame(
        [
            {
                "resolution": "daily",
                "dataset": "data",
                "station_id": "ACW00011604",
                "start_timestamp": dt.datetime(1949, 1, 1, tzinfo=ZoneInfo("UTC")),
                "elevation": 10.1,
                "latitude": 17.1167,
                "longitude": -61.7833,
                "name": "ST JOHNS COOLIDGE FLD",
                "region": None,
                "wmo_id": None,
                "wigos_id": None,
                "icao_id": None,
            },
            {
                "resolution": "daily",
                "dataset": "data",
                "station_id": "ACW00011647",
                "start_timestamp": dt.datetime(1957, 1, 1, tzinfo=ZoneInfo("UTC")),
                "elevation": 19.2,
                "latitude": 17.1333,
                "longitude": -61.7833,
                "name": "ST JOHNS",
                "region": None,
                "wmo_id": None,
                "wigos_id": None,
                "icao_id": None,
            },
            {
                "resolution": "daily",
                "dataset": "data",
                "station_id": "AE000041196",
                "start_timestamp": dt.datetime(1944, 1, 1, tzinfo=ZoneInfo("UTC")),
                "elevation": 34.0,
                "latitude": 25.333,
                "longitude": 55.517,
                "name": "SHARJAH INTER. AIRP",
                "region": None,
                "wmo_id": "41196",
                "wigos_id": None,
                "icao_id": None,
            },
            {
                "resolution": "daily",
                "dataset": "data",
                "station_id": "AEM00041194",
                "start_timestamp": dt.datetime(1983, 1, 1, tzinfo=ZoneInfo("UTC")),
                "elevation": 10.4,
                "latitude": 25.255,
                "longitude": 55.364,
                "name": "DUBAI INTL",
                "region": None,
                "wmo_id": "41194",
                "wigos_id": None,
                "icao_id": None,
            },
            {
                "resolution": "daily",
                "dataset": "data",
                "station_id": "AEM00041217",
                "start_timestamp": dt.datetime(1983, 1, 1, tzinfo=ZoneInfo("UTC")),
                "elevation": 26.8,
                "latitude": 24.433,
                "longitude": 54.651,
                "name": "ABU DHABI INTL",
                "region": None,
                "wmo_id": "41217",
                "wigos_id": None,
                "icao_id": None,
            },
        ],
        schema={
            "resolution": pl.String,
            "dataset": pl.String,
            "station_id": pl.String,
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "latitude": pl.Float64,
            "longitude": pl.Float64,
            "elevation": pl.Float64,
            "name": pl.String,
            "region": pl.String,
            "wmo_id": pl.String,
            "wigos_id": pl.String,
            "icao_id": pl.String,
        },
        orient="row",
    )
    assert_frame_equal(df.drop("end_timestamp"), df_expected)


def test_noaa_ghcn_daily_stations_missing_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station that `ghcnd-stations.txt` lists at -999.9, its missing value, has a null elevation (GH-2247).

    The rows are copied from `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA publishes them.
    """
    stations = (
        "ACW00011604  17.1167  -61.7833   10.1    ST JOHNS COOLIDGE FLD                       \n"
        "ASN00001011 -16.0497  124.9500 -999.9    PANTA DOWNS                                 \n"
    )
    inventory = "ACW00011604  17.1167  -61.7833 TMAX 1949 1949\nASN00001011 -16.0497  124.9500 PRCP 1966 1969\n"
    contents = {"ghcnd-stations.txt": stations, "ghcnd-inventory.txt": inventory}

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [("ACW00011604", 10.1), ("ASN00001011", None)]


def _serve_ghcnd(monkeypatch: pytest.MonkeyPatch, stations: str, inventory: str) -> None:
    contents = {"ghcnd-stations.txt": stations, "ghcnd-inventory.txt": inventory}

    def fake_download_file(url: str, **_kwargs: object) -> File:
        return File(url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)


_ELEMENT_STATIONS = (
    "AA000000001  50.0000   10.0000   10.0    TAVG AND PRCP                               \n"
    "AA000000002  51.0000   10.0000   10.0    RANGE                                       \n"
    "AA000000003  52.0000   10.0000   10.0    TMAX ONLY                                   \n"
    "AA000000004  53.0000   10.0000   10.0    APART                                       \n"
    "AA000000005  54.0000   10.0000   10.0    SNOW ONLY                                   \n"
    "AA000000006  55.0000   10.0000   10.0    NO LINE                                     \n"
)
_ELEMENT_INVENTORY = (
    "AA000000001  50.0000   10.0000 TAVG 1990 2000\n"
    "AA000000001  50.0000   10.0000 PRCP 1950 2020\n"
    "AA000000002  51.0000   10.0000 TMAX 1950 1999\n"
    "AA000000002  51.0000   10.0000 TMIN 1960 2010\n"
    "AA000000003  52.0000   10.0000 TMAX 1900 2010\n"
    "AA000000004  53.0000   10.0000 TMAX 1900 1950\n"
    "AA000000004  53.0000   10.0000 TMIN 1960 2000\n"
    "AA000000004  53.0000   10.0000 TAVG 1970 1980\n"
    "AA000000005  54.0000   10.0000 SNOW 1980 2026\n"
)


def _daily_stations(parameters: list[tuple[str, str, str]] | list[tuple[str, str]], settings: Settings) -> pl.DataFrame:
    return NoaaGhcnRequest(parameters=parameters, settings=settings).all().df.sort("station_id")


def _spans(df: pl.DataFrame) -> dict[str, tuple[int, int | None]]:
    return {
        row["station_id"]: (row["start_timestamp"].year, row["end_timestamp"].year if row["end_timestamp"] else None)
        for row in df.iter_rows(named=True)
    }


def test_noaa_ghcn_daily_stations_hold_the_stations_of_the_requested_elements(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A request for some parameters lists the stations whose inventory has one, with the span of those (GH-4270)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    # the first year is the 1 January, the last the 31 December, and an element that ends this year has no end
    precipitation = _daily_stations([("daily", "data", "precipitation_amount")], default_settings)
    assert _spans(precipitation) == {"AA000000001": (1950, 2020)}
    assert precipitation.get_column("start_timestamp").to_list() == [dt.datetime(1950, 1, 1, tzinfo=ZoneInfo("UTC"))]
    assert precipitation.get_column("end_timestamp").to_list() == [dt.datetime(2020, 12, 31, tzinfo=ZoneInfo("UTC"))]
    snow = _daily_stations([("daily", "data", "snow_depth_new")], default_settings)
    assert _spans(snow) == {"AA000000005": (1980, None)}
    # the other columns are those of the whole dataset's list
    assert precipitation.columns == _daily_stations([("daily", "data")], default_settings).columns


def test_noaa_ghcn_daily_stations_span_of_several_elements(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """Several elements of one request give the span from the earliest first to the latest last year (GH-4270)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    df = _daily_stations(
        [("daily", "data", "precipitation_amount"), ("daily", "data", "temperature_air_mean_2m")], default_settings
    )
    assert _spans(df) == {"AA000000001": (1950, 2020), "AA000000004": (1970, 1980)}
    # the same request, given in another order
    again = _daily_stations(
        [("daily", "data", "temperature_air_mean_2m"), ("daily", "data", "precipitation_amount")], default_settings
    )
    assert _spans(again) == _spans(df)


def test_noaa_ghcn_daily_stations_max_and_min_are_any_of_them(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """TMAX and TMIN named together list a station that has either, over the span of those it has (GH-4270).

    No element counts with another: the stations of the minimum and of the maximum are the union, and a station with
    both has the earliest first and the latest last year. The list of the temperature that the climate stripes read
    is made of the lists of TAVG, TMAX and TMIN, which the app combines.
    """
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    both = _daily_stations(
        [("daily", "data", "temperature_air_max_2m"), ("daily", "data", "temperature_air_min_2m")], default_settings
    )
    assert _spans(both) == {"AA000000002": (1950, 2010), "AA000000003": (1900, 2010), "AA000000004": (1900, 2000)}
    maximum = _daily_stations([("daily", "data", "temperature_air_max_2m")], default_settings)
    assert _spans(maximum) == {"AA000000002": (1950, 1999), "AA000000003": (1900, 2010), "AA000000004": (1900, 1950)}
    minimum = _daily_stations([("daily", "data", "temperature_air_min_2m")], default_settings)
    assert _spans(minimum) == {"AA000000002": (1960, 2010), "AA000000004": (1960, 2000)}
    mean = _daily_stations([("daily", "data", "temperature_air_mean_2m")], default_settings)
    assert _spans(mean) == {"AA000000001": (1990, 2000), "AA000000004": (1970, 1980)}


def test_noaa_ghcn_daily_stations_all_parameters_but_one_are_filtered(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """Every parameter of the dataset but one is a request for some, whose stations have one of them (GH-4270)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    parameters = NoaaGhcnMetadata["daily"]["data"].parameters
    without_snow = _daily_stations(
        [("daily", "data", parameter.name) for parameter in parameters if parameter.name_original != "snow"],
        default_settings,
    )
    # the station that has only SNOW is the one left out, and the others have the span of all their elements
    assert _spans(without_snow) == {
        "AA000000001": (1950, 2020),
        "AA000000002": (1950, 2010),
        "AA000000003": (1900, 2010),
        "AA000000004": (1900, 2000),
    }


def test_noaa_ghcn_daily_stations_the_whole_dataset_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The whole dataset lists every station that has a line in the inventory, with the span of all its elements."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    whole = _daily_stations([("daily", "data")], default_settings)
    assert _spans(whole) == {
        "AA000000001": (1950, 2020),
        "AA000000002": (1950, 2010),
        "AA000000003": (1900, 2010),
        "AA000000004": (1900, 2000),
        "AA000000005": (1980, None),
    }
    # every parameter of the dataset, named one by one, is the whole dataset
    metadata = NoaaGhcnMetadata["daily"]["data"]
    each = _daily_stations([("daily", "data", parameter.name) for parameter in metadata.parameters], default_settings)
    assert each.equals(whole)


def _serve_daily_and_hourly(monkeypatch: pytest.MonkeyPatch) -> None:
    # the hourly list has no elevation for the two stations (9999.0 is a placeholder there), and the daily list has 10.0
    hourly = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,WMO_ID,ICAO\n"
        "AA000000003,52.0,10.0,9999.0,,TMAX ONLY,,\n"
        "AA000000006,55.0,10.0,9999.0,,NO LINE,,\n"
    )
    contents = {
        "ghcnd-stations.txt": _ELEMENT_STATIONS,
        "ghcnd-inventory.txt": _ELEMENT_INVENTORY,
        "ghcnh-station-list.csv": hourly,
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")
    monkeypatch.setattr(
        "wetterdienst.provider.noaa.ghcn.api.download_file",
        lambda url, **_kwargs: File(
            url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200
        ),
    )


def test_noaa_ghcn_stations_of_some_daily_parameters_and_hourly_keep_the_daily_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The daily rows a request leaves out still give the hourly rows their elevation (GH-4270).

    Neither station has a daily row for the precipitation: the one has no PRCP and the other (as 147 of the real
    list) no line in the inventory at all. Both keep their hourly row, with the elevation the daily list gives
    (GH-3260), as they do for the whole daily dataset.
    """
    _serve_daily_and_hourly(monkeypatch)
    some = (
        NoaaGhcnRequest(
            parameters=[("daily", "data", "precipitation_amount"), ("hourly", "data", "temperature_air_2m")],
            settings=default_settings,
        )
        .all()
        .df
    )
    assert some.select("resolution", "station_id", "elevation").rows() == [
        ("daily", "AA000000001", 10.0),
        ("hourly", "AA000000003", 10.0),
        ("hourly", "AA000000006", 10.0),
    ]
    whole = (
        NoaaGhcnRequest(
            parameters=[("daily", "data"), ("hourly", "data", "temperature_air_2m")], settings=default_settings
        )
        .all()
        .df.filter(pl.col("resolution") == "hourly")
    )
    assert whole.select("station_id", "elevation").rows() == [("AA000000003", 10.0), ("AA000000006", 10.0)]


def test_noaa_ghcn_values_by_id_of_a_station_without_the_parameter_tell_unknown_station(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station asked for by id that has none of the parameters is an empty answer with `unknown-station` (GH-4270)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "precipitation_amount")], start="2000", end="2001", settings=default_settings
    )
    begin_response()
    stations = request.filter_by_station_id("AA000000003")
    assert stations.df.is_empty()
    (warning,) = [w for w in recorded_warnings() if w["code"] == "unknown-station"]
    assert "AA000000003" in warning["message"]
    # the station that has it is found
    assert request.filter_by_station_id("AA000000001").df.get_column("station_id").to_list() == ["AA000000001"]


@pytest.mark.parametrize("method", ["interpolate_by_station_id", "summarize_by_station_id"])
def test_noaa_ghcn_interpolate_and_summarize_by_id_of_a_station_without_the_parameter_say_so(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, method: str
) -> None:
    """A station that exists and lacks the parameter is not "no station found": the parameters are named (GH-4272)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "precipitation_amount"), ("daily", "data", "snow_depth")],
        start="2000",
        end="2001",
        settings=default_settings,
    )
    with pytest.raises(StationLacksParametersError) as excinfo:
        getattr(request, method)("AA000000003")
    assert not isinstance(excinfo.value, StationNotFoundError)
    assert excinfo.value.station_id == "AA000000003"
    assert excinfo.value.parameters == ["daily/data/precipitation_amount", "daily/data/snow_depth"]
    assert str(excinfo.value) == (
        "Station AA000000003 exists but has none of the requested parameters "
        "(daily/data/precipitation_amount, daily/data/snow_depth). Change the parameters, not the station."
    )


@pytest.mark.parametrize("method", ["interpolate_by_station_id", "summarize_by_station_id"])
@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param([("daily", "data", "precipitation_amount")], id="some-parameters"),
        pytest.param([("daily", "data")], id="whole-dataset"),
    ],
)
def test_noaa_ghcn_interpolate_and_summarize_by_id_of_a_station_with_no_element_is_not_found(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    method: str,
    parameters: list[tuple[str, str, str]] | list[tuple[str, str]],
) -> None:
    """A station with no line in the inventory has no element at all: other parameters would not find it (GH-4272).

    It is not found for the whole dataset, as it was before the list depended on the parameters, and it is not
    found for some of them either: "change the parameters" would be advice that cannot work.
    """
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    request = NoaaGhcnRequest(parameters=parameters, start="2000", end="2001", settings=default_settings)
    with pytest.raises(StationNotFoundError, match="no station found for AA000000006") as excinfo:
        getattr(request, method)("AA000000006")
    assert not isinstance(excinfo.value, StationLacksParametersError)


@pytest.mark.parametrize("method", ["interpolate_by_station_id", "summarize_by_station_id"])
@pytest.mark.parametrize(
    ("parameters", "error"),
    [
        # the hourly list is the same for every parameter: a station it lacks is not found, though the daily
        # inventory has it, and the inventory is not read for it
        pytest.param([("hourly", "data", "temperature_air_2m")], StationNotFoundError, id="hourly-only"),
        pytest.param(
            [("daily", "data", "precipitation_amount"), ("hourly", "data", "temperature_air_2m")],
            StationLacksParametersError,
            id="daily-and-hourly",
        ),
    ],
)
def test_noaa_ghcn_interpolate_and_summarize_by_id_asks_the_inventory_for_a_daily_dataset_only(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    method: str,
    parameters: list[tuple[str, str, str]],
    error: type[Exception],
) -> None:
    """AA000000005 has SNOW in the daily inventory and no hourly row: only a daily dataset makes it a known one."""
    _serve_daily_and_hourly(monkeypatch)
    request = NoaaGhcnRequest(parameters=parameters, start="2000", end="2001", settings=default_settings)
    with pytest.raises(error) as excinfo:
        getattr(request, method)("AA000000005")
    assert type(excinfo.value) is error


@pytest.mark.parametrize("method", ["interpolate_by_station_id", "summarize_by_station_id"])
def test_noaa_ghcn_interpolate_and_summarize_by_id_of_an_unknown_station_find_none(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, method: str
) -> None:
    """An id that no list of the dataset holds is still a station not found, whatever the parameters (GH-4272)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "precipitation_amount")], start="2000", end="2001", settings=default_settings
    )
    with pytest.raises(StationNotFoundError, match="no station found for AA000000099: no station of this request"):
        getattr(request, method)("AA000000099")


@pytest.mark.parametrize(
    "error",
    [
        NoInternetError("No internet connection: could not reach https://noaa-ghcn-pds.s3.amazonaws.com/x"),
        OSError("reset"),
    ],
)
@pytest.mark.parametrize("parameters", [[("daily", "data", "precipitation_amount")], [("daily", "data")]])
def test_noaa_ghcn_daily_stations_an_inventory_that_cannot_be_read_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    error: Exception,
    parameters: list[tuple[str, str, str]],
) -> None:
    """A list the inventory filters is never unfiltered or empty where the inventory is not there (GH-4270)."""

    def download(url: str, **_kwargs: object) -> File:
        if url.endswith("ghcnd-inventory.txt"):
            return File(url=url, content=error, status=503)
        return File(url=url, content=BytesIO(_ELEMENT_STATIONS.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", download)
    with pytest.raises((NoInternetError, DownloadError)):
        NoaaGhcnRequest(parameters=parameters, settings=default_settings).all()


def test_noaa_ghcn_daily_stations_west_longitude(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """Bordeaux, Caen and Valencia are west of Greenwich whichever sign the list gives (GH-2645).

    The rows are copied from `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA publishes them: an east
    longitude of 0.6914, 0.4558 and 0.3664 where the other catalogues have -0.70, -0.456 and -0.38. Tarbes,
    at 0.0, and Hamburg, east of Greenwich, are left as listed.
    """
    stations = (
        "FR000007510  44.8306    0.6914   47.0    BORDEAUX-MERIGNAC                      07510\n"
        "FRE00104044  49.1800    0.4558   67.0    CAEN-CARPIQUET                         07027\n"
        "FRE00104116  43.1881    0.0000  360.0    TARBES - OSSUN                         07621\n"
        "GM000010147  53.6350    9.9900   11.0    HAMBURG FUHLSBUETTEL           GSN     10147\n"
        "SP000008416  39.4806    0.3664   11.0    VALENCIA                               08285\n"
    )
    inventory = (
        "FR000007510  44.8306    0.6914 TMAX 1906 2026\n"
        "FRE00104044  49.1800    0.4558 TMAX 1945 2026\n"
        "FRE00104116  43.1881    0.0000 TMAX 1946 2026\n"
        "GM000010147  53.6350    9.9900 TMAX 1891 2026\n"
        "SP000008416  39.4806    0.3664 TMAX 1935 2026\n"
    )
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.sort("station_id").select("station_id", "latitude", "longitude").rows() == [
        ("FR000007510", 44.8306, -0.6914),
        ("FRE00104044", 49.18, -0.4558),
        ("FRE00104116", 43.1881, 0.0),
        ("GM000010147", 53.635, 9.99),
        ("SP000008416", 39.4806, -0.3664),
    ]


def test_noaa_ghcn_daily_stations_west_longitude_corrected_list(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A list in which NOAA has put the sign right is read as it is, not turned east again (GH-2645).

    The row is the Bordeaux row of `ghcnd-stations.txt` with the sign of its longitude restored.
    """
    stations = "FR000007510  44.8306   -0.6914   47.0    BORDEAUX-MERIGNAC                      07510\n"
    inventory = "FR000007510  44.8306   -0.6914 TMAX 1906 2026\n"
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.select("station_id", "longitude").rows() == [("FR000007510", -0.6914)]


GHCND_LOST_SIGN_ROWS = (
    "FRE00106203  43.9094    0.5003   59.0    MONT-DE-MARSAN                         07607",
    "SPE00101035  38.2828    0.5706   43.0    ALICANTE EL ALTET                           ",
    "SPE00101043  38.3725    0.4942   81.0    ALICANTE                                    ",
    "SPE00119999  39.9500    0.0714   35.0    CASTELLON                              08286",
    "SPE00120008  39.9892    0.0406   25.0    CASTELLON DE LA PLANA                       ",
    "SPE00120161  42.0831    0.3264  541.0    HUESCA                                      ",
    "SPE00120341  37.7889    0.8031    4.0    MURCIA/SAN JAVIER                           ",
    "SPE00120584  39.4867    0.4731   69.0    VALENCIA/AEROPUERTO                         ",
    "UK000003377  53.1658    0.5239   68.0    WADDINGTON                     GSN     03377",
    "UKE00105915  51.5608    0.1789  137.0    HAMPSTEAD                                   ",
    "UKE00105919  50.7808    0.6758    7.0    BOGNOR REGIS                                ",
    "UKE00105926  50.7839    0.9839    4.0    HAYLING ISLAND                              ",
    "UKE00107650  51.4789    0.4489   25.0    HEATHROW                                    ",
    "UKE00156848  53.0306    0.5017   63.0    CRANWELL                                    ",
    "UKE00156888  52.0142    0.5942   89.0    WOBURN                                      ",
    "UKW00015034  52.3500    0.1167   40.2    WYTON                                       ",
    "UKW00015035  53.1667    0.5167   72.2    WADDINGTON                                  ",
    "UKW00015041  53.3667    0.6833   21.0    STURGATE                                    ",
    "UV000005503  12.3500    1.5200  304.0    OUAGADOUGOU                                 ",
    "UVM00065505  12.4670    3.4830  300.0    DEDOUGOU                               65505",
    "AGE00135039  35.7297    0.6500   50.0    ORAN-HOPITAL MILITAIRE                      ",
    "AGE00147714  35.7700    0.8000   78.0    ORAN-CAP FALCON                             ",
    "AGE00147717  35.2000    0.6300  476.0    SIDI-BEL-ABBES                              ",
    "FRE00104957  43.2481    0.1550  312.0    ESPOEY                                      ",
    "UKE00100808  53.7667    0.3667    2.0    HULL                                        ",
    "UKE00105894  54.1050    0.6417  175.0    HIGH MOWTHORPE                              ",
    "UKE00105900  51.8067    0.3581  128.0    ROTHAMSTED                                  ",
    "UKE00156864  52.4008    0.2353   41.0    MONKS WOOD                                  ",
    "UKE00156884  51.3103    0.4744   38.0    WISLEY                                      ",
    "SP000007038  37.9769    0.7106    1.0    TORREVIEJA                             08433",
    "UKE00105927  51.1767    0.8481  115.0    ALICE HOLT LODGE                            ",
    "UKW00015014  52.3833    0.4167   74.1    MOLESWORTH                                  ",
    "UKW00015015  52.3000    0.5333   92.0    CHELVESTON                                  ",
    "UKW00015018  52.1000    0.0500   30.2    BASSINGBOURN                                ",
    "UKW00015033  52.3667    0.2167   49.1    HUNTINGTON                                  ",
)


def test_noaa_ghcn_daily_stations_west_longitude_more_stations(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The 35 stations of GH-2886 are read west of Greenwich, as the other catalogues have them.

    The rows are copied from `ghcnd-stations.txt` as NOAA publishes them, each with an east longitude where the
    station lies west of it. Lowestoft, which does lie east of Greenwich, is left as listed (GH-2886).
    """
    lowestoft = "UKE00105899  52.4889    1.7500   25.0    LOWESTOFT                                   "
    stations = "\n".join((*GHCND_LOST_SIGN_ROWS, lowestoft)) + "\n"
    inventory = "".join(
        f"{row[:11]} {row[12:20]} {row[21:30]} TMAX 1950 2026\n" for row in (*GHCND_LOST_SIGN_ROWS, lowestoft)
    )
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    expected = {row[:11]: -float(row[21:30]) for row in GHCND_LOST_SIGN_ROWS}
    expected["UKE00105899"] = 1.75
    assert dict(df.select("station_id", "longitude").rows()) == expected
    assert df.filter(pl.col("station_id") == "UKE00156848").select("latitude").item() == 53.0306
    # every id of the table is pinned by a raw row, here or in the Bordeaux, Caen and Valencia test above, and the
    # position the table guards on is the one of that row
    pinned = {row[:11]: (float(row[12:20]), float(row[21:30])) for row in GHCND_LOST_SIGN_ROWS} | {
        "FR000007510": (44.8306, 0.6914),
        "FRE00104044": (49.18, 0.4558),
        "SP000008416": (39.4806, 0.3664),
    }
    # the ten hourly-only ids are pinned by the raw rows of the hourly test below
    pinned |= GHCNH_ONLY_LOST_SIGN_POSITIONS
    assert pinned == LOST_LONGITUDE_SIGN_STATIONS


def test_noaa_ghcn_daily_stations_lost_sign_guard(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """A row is turned only while it lists the position that was checked; a moved row is read as it is (GH-3384).

    Chelveston is listed with its checked position, Huntington with a latitude NOAA has moved by 0.01, Wyton with
    a longitude NOAA has moved by 0.01 and still east: those two are no longer the rows the correction was
    verified on, and Molesworth is listed with the sign put right.
    """
    rows = (
        "UKW00015015  52.3000    0.5333   92.0    CHELVESTON                                  ",
        "UKW00015033  52.3767    0.2167   49.1    HUNTINGTON                                  ",
        "UKW00015034  52.3500    0.1267   40.2    WYTON                                       ",
        "UKW00015014  52.3833   -0.4167   74.1    MOLESWORTH                                  ",
    )
    stations = "\n".join(rows) + "\n"
    inventory = "".join(f"{row[:11]} {row[12:20]} {row[21:30]} TMAX 1950 2026\n" for row in rows)
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert dict(df.select("station_id", "longitude").rows()) == {
        "UKW00015015": -0.5333,
        "UKW00015033": 0.2167,
        "UKW00015034": 0.1267,
        "UKW00015014": -0.4167,
    }


GHCNH_LOST_SIGN_LIST = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "UKI0000EGXW,53.1667,-0.5238,70.0,,WADDINGTON,,,03377,EGXW,GB\n"
    "UKW00015015,52.3,0.5333,92.0,WI,CHELVESTON,,,,,GB\n"
    "UKW00015033,52.3667,0.2167,47.9,EN,HUNTINGTON,,,,EGWZ,GB\n"
    "UKW00015034,52.35,-0.1167,40.2,EN,WYTON,,,,,GB\n"
    "UKW00015041,53.3667,0.7,21.0,EN,STURGATE,,,,,GB\n"
)


def test_noaa_ghcn_hourly_stations_lost_sign(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """Chelveston and Huntington (Alconbury) are west of Greenwich in the hourly list too (GH-3384).

    The rows of Chelveston and Huntington are copied from `ghcnh-station-list.csv` as NOAA publishes it, read
    2026-10-24: the longitude is listed east (0.5333, 0.2167) where ISD, OpenStreetMap and Wikipedia put it at
    -0.5333 and -0.217. Waddington is a close copy of its row, listed right. Wyton and Sturgate are made up: Wyton
    is in the table but listed with the sign put right, and Sturgate with a longitude that is not the one
    checked; both are read as listed.
    """
    monkeypatch.setattr(
        "wetterdienst.provider.noaa.ghcn.api.download_file",
        _hourly_list_and_inventory(GHCNH_LOST_SIGN_LIST),
    )
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert dict(df.select("station_id", "longitude").rows()) == {
        "UKI0000EGXW": -0.5238,
        "UKW00015015": -0.5333,
        "UKW00015033": -0.2167,
        "UKW00015034": -0.1167,
        "UKW00015041": 0.7,
    }


GHCNH_ONLY_LOST_SIGN_ROWS = (
    "AGUG0060517,35.1,1.85,83.0,,NEMOURS,,,,,DZ",
    "CMU55-00161,8.49,13.15,68.0,,FREETOWN,,,,,CM",
    "ICM00004102,63.2993,20.5995,36.0,,SURTSEY,,,04102,,IS",
    "MOI0000GMMK,32.859,6.9454,780.9,,KHOURIBGA MILITARY ARPT,,,,GMMK,MA",
    "RSU025594-5,64.38,173.23,4.0,,BUHTAPROVIDENJA,,,,,RU",
    "SPM00008164,41.0578,0.1414,334.0,,ALCANIZ,,,08164,,ES",
    "SPM00008165,41.5217,0.1742,357.0,,BUJARALOZ,,,08165,,ES",
    "SPM00008166,40.9467,0.2378,480.0,,CALANDA,,,08166,,ES",
    "SPM00008282,38.9289,0.0956,5.0,,OLIVA,,,08282,,ES",
    "USL000KNOH1,21.2833,157.8667,-11.0,HI,KILO NALU OBS (WAVE SENSOR),,,,,US",
)
GHCNH_ONLY_LOST_SIGN_POSITIONS = {
    row.split(",")[0]: (float(row.split(",")[1]), float(row.split(",")[2])) for row in GHCNH_ONLY_LOST_SIGN_ROWS
}


def test_noaa_ghcn_hourly_stations_lost_sign_hourly_only(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The ten stations that only the hourly list has with an east longitude are west of Greenwich (GH-2886).

    Nemours (Ghazaouet), Freetown, Surtsey, Khouribga, Buhta Providenja, Alcaniz, Bujaraloz, Calanda, Oliva and Kilo
    Nalu. The rows are copied from `ghcnh-station-list.csv` as NOAA publishes it, read 2026-10-31 and 2026-11-01: the
    longitude is listed east where ECA&D, ISD, OpenStreetMap, Wikipedia and the hourly list's own other rows put each
    of them west, 16 to 4,571 km away. The daily list has Nemours (AGE00147716) and the hourly list has Khouribga
    (MOM00060178), Bujaraloz (SPN0009576C), Calanda (SPN0009569A), Surtsey (ICU92-00102), Freetown (SLUeetown-2) and
    Buhta Providenja (RSU025594-4) right under other ids, and those are read as listed. Lowestoft is listed east and
    lies east, as do Shemya (USW00045715; one old ISD row, 999999-45715, lists it west, wrongly) and Geçitkale
    (CYI0000LCGK), and they are read as listed. A second Freetown row, CMU55-00162 (8.3, 13.14), is left as listed
    too: it is as certainly misplaced, but no second source puts it anywhere, so it is not in the table. Neither is
    Yulinu (RSM00025187, 68.333, 177.717), whose side of the date line the sources do not settle.
    """
    rows = (
        *GHCNH_ONLY_LOST_SIGN_ROWS,
        "AGU0517-0-1,35.1,-1.85,83.0,,NEMOURS(GHAZAOUET),,,,,DZ",
        "MOM00060178,32.8667,-6.9667,781.0,,KHOURIBGA,,,60178,,MA",
        "SPN0009576C,41.523,-0.174,357.0,,BUJARALOZ,,,400,,ES",
        "UKU91-00001,52.4889,1.75,25.0,,LOWESTOFT,,,,,GB",
        'SLUeetown-2,8.49,-13.15,68.0,,"FREETOWN,SIERRALEONE",,,,,SL',
        "ICU92-00102,63.299,-20.599,36.0,,SURTSEY,,,,,IS",
        "SPN0009569A,40.947,-0.238,466.0,,CALANDA,,,400,,ES",
        "RSU025594-4,64.38,-173.23,39.0,,BUHTAPROVIDENJA,,,,,RU",
        "USW00045715,52.7167,174.1,37.2,AK,SHEMYA AFB,,,70414,PASY,US",
        "CYI0000LCGK,35.2333,33.7333,45.0,,GECITKALE,,,,LCGK,CY",
    )
    text = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n" + "\n".join(
        rows
    )
    monkeypatch.setattr(
        "wetterdienst.provider.noaa.ghcn.api.download_file",
        _hourly_list_and_inventory(text),
    )
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    longitudes = dict(df.select("station_id", "longitude").rows())
    assert {station_id: longitudes[station_id] for station_id in GHCNH_ONLY_LOST_SIGN_POSITIONS} == {
        "AGUG0060517": -1.85,
        "CMU55-00161": -13.15,
        "ICM00004102": -20.5995,
        "MOI0000GMMK": -6.9454,
        "RSU025594-5": -173.23,
        "SPM00008164": -0.1414,
        "SPM00008165": -0.1742,
        "SPM00008166": -0.2378,
        "SPM00008282": -0.0956,
        "USL000KNOH1": -157.8667,
    }
    assert longitudes["AGU0517-0-1"] == -1.85
    assert longitudes["SPN0009576C"] == -0.174
    assert longitudes["UKU91-00001"] == 1.75
    assert {
        station_id: longitudes[station_id]
        for station_id in ("SLUeetown-2", "ICU92-00102", "SPN0009569A", "RSU025594-4")
    } == {"SLUeetown-2": -13.15, "ICU92-00102": -20.599, "SPN0009569A": -0.238, "RSU025594-4": -173.23}
    # east of Greenwich and west of the date line, where Wikipedia and the maps put them
    assert {station_id: longitudes[station_id] for station_id in ("USW00045715", "CYI0000LCGK")} == {
        "USW00045715": 174.1,
        "CYI0000LCGK": 33.7333,
    }
    # the latitude is never touched
    assert dict(df.select("station_id", "latitude").rows())["CMU55-00161"] == 8.49
    assert df.filter(pl.col("station_id") == "MOI0000GMMK").select("latitude").item() == 32.859


GHCND_LOST_LATITUDE_ROWS = (
    "GB000004551   0.7200   10.2200   82.0    LAMBARENE                                   ",
    "GB000004560   0.8300   12.7200  483.0    LASTOURSVILLE                               ",
)
GHCNH_LOST_LATITUDE_ROWS = (
    "ASU34-00001,34.92,138.6,0.0,,AUSTRALIA-ADELAIDE_SBDY,,,,,AU",
    "GLUHALLEY-2,75.52,-26.0,9999.0,,HALLEY,,,,,GL",
    "GLUHALLEY-3,75.5,-26.0,9999.0,,HALLEY,,,,,GL",
    "GLUHALLEY-4,75.6,-26.0,9999.0,,HALLEY,,,,,GL",
    "TNU55-00239,21.12,-175.2,32.0,,NUKUALOFA,,,,,TO",
)
LOST_LATITUDE_SIGN_POSITIONS = {
    **{row[:11]: (float(row[12:20]), float(row[21:30])) for row in GHCND_LOST_LATITUDE_ROWS},
    **{row.split(",")[0]: (float(row.split(",")[1]), float(row.split(",")[2])) for row in GHCNH_LOST_LATITUDE_ROWS},
}


def test_noaa_ghcn_daily_stations_south_latitude(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """Lambarene and Lastoursville are south of the equator, as the other catalogues have them.

    The rows are copied from `ghcnd-stations.txt` as NOAA publishes it, read 2026-10-31: the latitude is listed north
    where ISD, OpenStreetMap and Wikipedia put each of them south. Port Gentil (GBM00064550) is made up, listed south
    as it lies; Lambarene (GBM00064551) is listed right in its other row. The longitude is not touched (GH-3662).
    """
    right = (
        "GBM00064551  -0.7040   10.2460   25.0    LAMBARENE                              64551",
        "GBM00064550  -0.7120    8.7540    4.0    PORT GENTIL                            64550",
    )
    stations = "\n".join((*GHCND_LOST_LATITUDE_ROWS, *right)) + "\n"
    inventory = "".join(
        f"{row[:11]} {row[12:20]} {row[21:30]} TMAX 1950 2026\n" for row in (*GHCND_LOST_LATITUDE_ROWS, *right)
    )
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert dict(df.select("station_id", "latitude").rows()) == {
        "GB000004551": -0.72,
        "GB000004560": -0.83,
        "GBM00064551": -0.704,
        "GBM00064550": -0.712,
    }
    assert dict(df.select("station_id", "longitude").rows())["GB000004551"] == 10.22


def test_noaa_ghcn_daily_stations_lost_latitude_sign_guard(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A row is turned only while it lists the position that was checked; a moved row is read as it is (GH-3662).

    Lambarene is listed with a latitude NOAA has moved by 0.01, Lastoursville with a longitude NOAA has moved by 0.01,
    both still north: those two are no longer the rows the correction was verified on.
    """
    rows = (
        "GB000004551   0.7300   10.2200   82.0    LAMBARENE                                   ",
        "GB000004560   0.8300   12.7300  483.0    LASTOURSVILLE                               ",
    )
    stations = "\n".join(rows) + "\n"
    inventory = "".join(f"{row[:11]} {row[12:20]} {row[21:30]} TMAX 1950 2026\n" for row in rows)
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert dict(df.select("station_id", "latitude").rows()) == {
        "GB000004551": 0.73,
        "GB000004560": 0.83,
    }


def test_noaa_ghcn_daily_stations_south_latitude_corrected_list(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A list in which NOAA has put the sign of the latitude right is not turned back north (GH-3662)."""
    stations = "GB000004551  -0.7200   10.2200   82.0    LAMBARENE                                   \n"
    inventory = "GB000004551  -0.7200   10.2200 TMAX 1950 1980\n"
    _serve_ghcnd(monkeypatch, stations, inventory)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.select("station_id", "latitude", "longitude").rows() == [("GB000004551", -0.72, 10.22)]


def test_noaa_ghcn_hourly_stations_south_latitude(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """Adelaide, Halley (three rows) and Nuku'alofa are south of the equator in the hourly list too (GH-3662).

    The rows are copied from `ghcnh-station-list.csv` as NOAA publishes it, read 2026-10-31: the latitude is listed
    north where ISD, OpenStreetMap and Wikipedia put each of them south, 4,700 to 16,800 km away. The rows beside them
    that have the sign right (ASU88-00084, AYUHALLEY-1, TNU55-00238) are read as listed. Lambarene (GBI0000FOGR) is
    listed south, and the table has no entry for it.
    """
    right = (
        "ASU88-00084,-34.92,138.6,46.0,,ADELAIDE_WYATT,,,,,AU",
        "AYUHALLEY-1,-75.58,-26.0,9999.0,,HALLEY,,,,,AQ",
        "TNU55-00238,-21.12,-175.2,3.0,,NUKUALOFA,,,,,TO",
        "GBI0000FOGR,-0.7044,10.2457,25.0,,LAMBARENE,,,,FOGR,GA",
    )
    text = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n" + "\n".join(
        (*GHCNH_LOST_LATITUDE_ROWS, *right)
    )
    monkeypatch.setattr(
        "wetterdienst.provider.noaa.ghcn.api.download_file",
        _hourly_list_and_inventory(text),
    )
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert dict(df.select("station_id", "latitude").rows()) == {
        "ASU34-00001": -34.92,
        "GLUHALLEY-2": -75.52,
        "GLUHALLEY-3": -75.5,
        "GLUHALLEY-4": -75.6,
        "TNU55-00239": -21.12,
        "ASU88-00084": -34.92,
        "AYUHALLEY-1": -75.58,
        "TNU55-00238": -21.12,
        "GBI0000FOGR": -0.7044,
    }
    assert dict(df.select("station_id", "longitude").rows())["TNU55-00239"] == -175.2


def test_noaa_ghcn_lost_latitude_sign_table_is_pinned_by_the_rows() -> None:
    """Every id of the table is pinned by a raw row above, at the position the table guards on."""
    assert LOST_LATITUDE_SIGN_POSITIONS == LOST_LATITUDE_SIGN_STATIONS
    # no station is in both tables: each is turned in one coordinate only
    assert not set(LOST_LATITUDE_SIGN_STATIONS) & set(LOST_LONGITUDE_SIGN_STATIONS)


def test_noaa_ghcn_stations_hourly_and_daily_lost_sign_take_the_daily_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """Huntington's hourly row, now placed beside the daily one, takes the daily elevation (GH-3384).

    The rows are copied from `ghcnh-station-list.csv` and `ghcnd-stations.txt`: 47.9 m hourly, 49.1 m daily. The
    daily row was west of Greenwich already (GH-2886) while the hourly one was 29 km east, too far to be the same
    place, so each kept its own height; with both west they are one station and the hourly row gets 49.1 m. A
    request for the hourly list alone keeps 47.9 m.
    """
    contents = {
        "ghcnh-station-list.csv": (
            "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
            "UKW00015033,52.3667,0.2167,47.9,EN,HUNTINGTON,,,,EGWZ,GB\n"
        ),
        "ghcnd-stations.txt": "UKW00015033  52.3667    0.2167   49.1    HUNTINGTON                                  \n",
        "ghcnd-inventory.txt": "UKW00015033  52.3667    0.2167 TMAX 1950 2026\n",
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        return File(url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    both = NoaaGhcnRequest(parameters=[("hourly", "data"), ("daily", "data")], settings=default_settings).all().df
    assert sorted(both.select("resolution", "longitude", "elevation").rows()) == [
        ("daily", -0.2167, 49.1),
        ("hourly", -0.2167, 49.1),
    ]
    hourly = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert hourly.select("longitude", "elevation").rows() == [(-0.2167, 47.9)]


GHCNH_STATION_LIST = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD   ANTIGUA (AUX.,,,78861,,AG\n"
    "AGM00060350,37.083,6.45,-999.0,,BOGUS ALGERIAN,,,60350,,DZ\n"
    "AOM00066116,-5.8667,13.4333,-999.9,,NOQUI,,,66116,,AO\n"
)
GHCND_STATIONS = "ACW00011604  17.1167  -61.7833   10.1    ST JOHNS COOLIDGE FLD                       \n"
GHCND_INVENTORY = "ACW00011604  17.1167  -61.7833 TMAX 1949 1949\n"


def _fake_ghcn_download_file(url: str, **_kwargs: object) -> File:
    """Serve the GHCN station lists from the fixtures in this module, by file name."""
    contents = {
        "ghcnh-station-list.csv": GHCNH_STATION_LIST,
        "ghcnh-inventory.txt": ghcnh_inventory(GHCNH_STATION_LIST).decode("utf8"),
        "ghcnd-stations.txt": GHCND_STATIONS,
        "ghcnd-inventory.txt": GHCND_INVENTORY,
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")
    content = contents[url.rsplit("/", 1)[-1]]
    return File(url=url, content=BytesIO(content.encode("utf8")), status=200)


def test_noaa_ghcn_hourly_stations_missing_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station that `ghcnh-station-list.csv` lists at -999.9 or -999.0 has a null elevation (GH-2260, GH-2352).

    The rows are copied from `ghcnh-station-list.csv` as NOAA publishes it. NOAA's GHCNh
    documentation names only -999.9 as missing, but -999.0, on BOGUS ALGERIAN and 92 other rows, is
    a placeholder too.
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [
        ("ACM00078861", 10.0),
        ("AGM00060350", None),
        ("AOM00066116", None),
    ]


def test_noaa_ghcn_stations_hourly_and_daily(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """A request for both resolutions lists the stations of each, each with the dates its inventory gives (GH-2267).

    The stub's hourly inventory gives every station a first month of 1900, and the hourly list has no end (GH-4569);
    the dates of the daily rows are those of the daily inventory.
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data"), ("daily", "data")], settings=default_settings).all().df
    utc = ZoneInfo("UTC")
    assert df.select("resolution", "station_id", "start_timestamp", "end_timestamp", "elevation").rows() == [
        ("hourly", "ACM00078861", dt.datetime(1900, 1, 1, tzinfo=utc), None, 10.0),
        ("hourly", "AGM00060350", dt.datetime(1900, 1, 1, tzinfo=utc), None, None),
        ("hourly", "AOM00066116", dt.datetime(1900, 1, 1, tzinfo=utc), None, None),
        ("daily", "ACW00011604", dt.datetime(1949, 1, 1, tzinfo=utc), dt.datetime(1949, 12, 31, tzinfo=utc), 10.1),
    ]


def test_noaa_ghcn_daily_station_reporting_this_year_has_no_end(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station whose last inventory year is this one has a null end, not 31 December, which is ahead (GH-2643).

    The inventory gives only the year of the last observation, copied here as NOAA publishes it
    (`GM000010147  53.6350    9.9900 TMAX 1891 2026`). A station that stopped in an earlier year, last year
    included, ends on 31 December of that year, as it did.
    """
    this_year = ghcn_api._utc_now().year  # noqa: SLF001
    contents = {
        "ghcnd-stations.txt": (
            "GM000010147  53.6350    9.9900   11.0    HAMBURG FUHLSBUETTEL           GSN     10147\n"
            "ACW00011604  17.1167  -61.7833   10.1    ST JOHNS COOLIDGE FLD                       \n"
            "ACW00011647  17.1333  -61.7833   19.2    ST JOHNS                                    \n"
        ),
        "ghcnd-inventory.txt": (
            f"GM000010147  53.6350    9.9900 TMAX 1891 {this_year}\n"
            f"GM000010147  53.6350    9.9900 PRCP 1891 {this_year - 1}\n"
            "ACW00011604  17.1167  -61.7833 TMAX 1949 1949\n"
            f"ACW00011647  17.1333  -61.7833 TMAX 1957 {this_year - 1}\n"
        ),
    }

    def fake_download_file(url: str, **_kwargs: object) -> File:
        return File(url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    utc = ZoneInfo("UTC")
    assert df.select("station_id", "start_timestamp", "end_timestamp").rows() == [
        ("GM000010147", dt.datetime(1891, 1, 1, tzinfo=utc), None),
        ("ACW00011604", dt.datetime(1949, 1, 1, tzinfo=utc), dt.datetime(1949, 12, 31, tzinfo=utc)),
        ("ACW00011647", dt.datetime(1957, 1, 1, tzinfo=utc), dt.datetime(this_year - 1, 12, 31, tzinfo=utc)),
    ]


def test_noaa_ghcn_daily_stations_without_an_inventory_line_are_left_out(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """A station of the list that the inventory has no line for has no data, and is not a station of the catalogue.

    The two station rows are copied as NOAA publishes them (2026-10-22): `CAN03010010` has no line in the
    inventory and its data file is a 404 (`access/CAN03010010.csv` of NCEI then, `csv.gz/by_station/CAN03010010.csv.gz`
    of the AWS bucket on 2026-11-18), as are those of 145 more. `USC00144840` has a file, with PRCP flagged `Z` in every
    row, and no inventory line. 147 of the 133,039 stations are in this case (GH-3260).
    """
    _serve_ghcnd(
        monkeypatch,
        stations=(
            "GM000010147  53.6350    9.9900   11.0    HAMBURG FUHLSBUETTEL           GSN     10147\n"
            "CAN03010010  54.2833 -112.9667  664.0 AB ABEE AGDM                              71285\n"
            "USC00144840  39.2911  -96.2303  290.5 KS LOUISVILLE 5 NE                             \n"
        ),
        inventory="GM000010147  53.6350    9.9900 TMAX 1891 1990\n",
    )
    request = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings)
    assert request.all().df.get_column("station_id").to_list() == ["GM000010147"]
    with caplog.at_level(logging.INFO):
        found = request.filter_by_station_id(["CAN03010010", "USC00144840"]).df
    assert found.is_empty()
    assert "No station with station_id CAN03010010, USC00144840" in caplog.text


def test_noaa_ghcn_stations_hourly_and_daily_without_an_inventory_line_keep_the_hourly_row(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station with hourly data and no inventory line keeps its hourly row, with the daily list's elevation (GH-3260).

    Only its daily row is left out: the hourly list writes `CAN03010010` at -999.9 where the daily list gives
    664.0, and the elevation is settled before the daily row goes.
    """
    contents = {
        "ghcnh-station-list.csv": (
            "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
            "CAN03010010,54.2833,-112.9667,-999.9,AB,ABEE AGDM,,,,,CA\n"
        ),
        "ghcnd-stations.txt": "CAN03010010  54.2833 -112.9667  664.0 AB ABEE AGDM                              71285\n",
        "ghcnd-inventory.txt": "GM000010147  53.6350    9.9900 TMAX 1891 1990\n",
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        return File(url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data"), ("daily", "data")], settings=default_settings).all().df
    assert df.select("resolution", "station_id", "elevation").rows() == [("hourly", "CAN03010010", 664.0)]


def test_noaa_ghcn_hourly_stations_placeholder_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The hourly list's 9999.0 and 8191.0 are null elevations, and the daily list's height stays (GH-2336).

    The rows are copied from `ghcnh-station-list.csv`, `ghcnd-stations.txt` and `ghcnd-inventory.txt`
    as NOAA publishes them. ELBE NO. 1 is a lightship in the North Sea, and the daily list puts
    DNEPRODZERJINSK at 148.0 m where the hourly list gives 9999.0. Requested at both resolutions,
    DNEPRODZERJINSK's hourly row takes the daily list's height.
    """
    contents = {
        "ghcnh-station-list.csv": (
            "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
            "GMMU0010434,54.02,8.22,8191.0,,ELBE NO. 1 GERMANY,,,10434,,DE\n"
            "UPM00033732,48.5,34.6,9999.0,,DNEPRODZERJINSK,,,33732,,UA\n"
        ),
        "ghcnd-stations.txt": "UPM00033732  48.5000   34.6000  148.0    DNEPRODZERJINSK                        33732\n",
        "ghcnd-inventory.txt": "UPM00033732  48.5000   34.6000 PRCP 1965 1990\n",
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [("GMMU0010434", None), ("UPM00033732", None)]
    df = NoaaGhcnRequest(parameters=[("hourly", "data"), ("daily", "data")], settings=default_settings).all().df
    assert df.select("resolution", "station_id", "elevation").rows() == [
        ("hourly", "GMMU0010434", None),
        ("hourly", "UPM00033732", 148.0),
        ("daily", "UPM00033732", 148.0),
    ]


# rows copied from `ghcnh-station-list.csv`, `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA
# publishes them (2026-10-04): the hourly list puts KUPINO at 1168.0 m, the daily one at 115.0 m; the
# daily list gives SMITHTON AERODROME no elevation (-999.9), the hourly one 107.3 m
GHCN_STATION_LISTS_DISAGREEING = {
    "ghcnh-station-list.csv": (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        "ASN00091224,-40.8333,145.0833,107.3,,SMITHTON AERODROME,,,94952,,AU\n"
        'RSM00029706,54.37,77.28,1168.0,,"KUPINO,AMSG",,,29706,,RU\n'
    ),
    "ghcnd-stations.txt": (
        "ASN00091224 -40.8333  145.0833 -999.9    SMITHTON AERODROME                          \n"
        "RSM00029706  54.3670   77.2830  115.0    KUPINO                                 29706\n"
    ),
    "ghcnd-inventory.txt": (
        "ASN00091224 -40.8333  145.0833 PRCP 1961 1998\nRSM00029706  54.3670   77.2830 TMAX 1948 2025\n"
    ),
}


def _fake_ghcn_download_file_disagreeing(url: str, **_kwargs: object) -> File:
    """Serve the disagreeing GHCN station lists above, by file name."""
    file_name = url.rsplit("/", 1)[-1]
    if file_name == "ghcnh-inventory.txt":
        content = ghcnh_inventory(GHCN_STATION_LISTS_DISAGREEING["ghcnh-station-list.csv"]).decode("utf8")
    else:
        content = GHCN_STATION_LISTS_DISAGREEING[file_name]
    return File(url=url, content=BytesIO(content.encode("utf8")), status=200)


def test_noaa_ghcn_stations_carry_the_wmo_number(monkeypatch: pytest.MonkeyPatch, default_settings: Settings) -> None:
    """A station's WMO number is a column of the station list, from the daily and the hourly list (GH-2019).

    The daily rows are copied from `ghcnd-stations.txt` (columns 81 to 85) and the hourly ones from
    `ghcnh-station-list.csv` (`WMO_ID`) as NOAA publishes them; a station without a number has none in
    either list. The hourly list also writes `400` (445 Spanish stations) and `open` where there is no
    number, which are no WMO numbers.
    """
    stations = (
        "GM000010147  53.6350    9.9900   11.0    HAMBURG FUHLSBUETTEL           GSN     10147\n"
        "ACW00011604  17.1167  -61.7833   10.1    ST JOHNS COOLIDGE FLD                       \n"
    )
    inventory = "GM000010147  53.6350    9.9900 TMAX 1891 2026\nACW00011604  17.1167  -61.7833 TMAX 1949 1949\n"
    hourly = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        "GMI0000EDDH,53.6304,9.9882,16.1,,HAMBURG,,,,EDDH,DE\n"
        "ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD   ANTIGUA (AUX.,,,78861,,AG\n"
        "SPN00000293,42.0,3.2,200.0,,BEGUR (CAP),,,400,,ES\n"
        "BPU40-00001,-3.0,30.0,800.0,,OPEN STATION,,,open,,BI\n"
    )
    contents = {
        "ghcnd-stations.txt": stations,
        "ghcnd-inventory.txt": inventory,
        "ghcnh-station-list.csv": hourly,
        "ghcnh-inventory.txt": ghcnh_inventory(hourly).decode("utf8"),
    }

    def fake_download_file(url: str, **_kwargs: object) -> File:
        return File(url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data"), ("daily", "data")], settings=default_settings).all().df
    assert df.select("resolution", "station_id", "wmo_id").rows() == [
        ("hourly", "GMI0000EDDH", None),
        ("hourly", "ACM00078861", "78861"),
        ("hourly", "SPN00000293", None),
        ("hourly", "BPU40-00001", None),
        ("daily", "GM000010147", "10147"),
        ("daily", "ACW00011604", None),
    ]


@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param([("hourly", "data"), ("daily", "data")], id="hourly-first"),
        pytest.param([("daily", "data"), ("hourly", "data")], id="daily-first"),
    ],
)
def test_noaa_ghcn_stations_hourly_and_daily_take_the_daily_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, parameters: list[tuple[str, str]]
) -> None:
    """A station in both lists has the daily list's elevation on its hourly row, or its own where the daily has none.

    Whichever resolution the parameters name first, so the lookup by id reads the same elevation
    either way, and so does the interpolate/summarize walk whichever of a station's rows it ranks
    first (GH-2336).
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file_disagreeing)
    request = NoaaGhcnRequest(parameters=parameters, settings=default_settings)
    df = request.all().df
    assert sorted(df.select("resolution", "station_id", "elevation").rows()) == [
        ("daily", "ASN00091224", None),
        ("daily", "RSM00029706", 115.0),
        ("hourly", "ASN00091224", 107.3),
        ("hourly", "RSM00029706", 115.0),
    ]
    assert request._get_position_by_station_id("RSM00029706")[2] == 115.0  # noqa: SLF001
    assert request._get_position_by_station_id("ASN00091224")[2] == 107.3  # noqa: SLF001
    for ranked in (df, df.reverse()):
        assert sorted(one_row_per_station(ranked).select("station_id", "elevation").rows()) == [
            ("ASN00091224", 107.3),
            ("RSM00029706", 115.0),
        ]


@pytest.mark.parametrize(
    ("resolution", "expected"),
    [
        pytest.param("hourly", [("ASN00091224", 107.3), ("RSM00029706", 1168.0)], id="hourly"),
        pytest.param("daily", [("ASN00091224", None), ("RSM00029706", 115.0)], id="daily"),
    ],
)
def test_noaa_ghcn_stations_one_resolution_keeps_its_own_elevation(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    resolution: str,
    expected: list[tuple[str, float | None]],
) -> None:
    """A request for one resolution lists each station's elevation as that resolution's list gives it (GH-2336)."""
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file_disagreeing)
    df = NoaaGhcnRequest(parameters=[(resolution, "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == expected


def test_noaa_ghcn_daily_stations_brazilian_zero_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A Brazilian (BR0) station the daily list puts at 0.0 has a null elevation; a 0.0 elsewhere stays (GH-2362).

    The rows are copied from `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA publishes them
    (2026-10-04). ALFENAS lies at about 880 m in Minas Gerais; DE KOOG is on the Dutch island of Texel.
    """
    contents = {
        "ghcnd-stations.txt": (
            "BR002145042 -21.4500  -45.9400    0.0    ALFENAS                                     \n"
            "NLE00101883  53.1000    4.7667    0.0    DE KOOG                                     \n"
        ),
        "ghcnd-inventory.txt": (
            "BR002145042 -21.4500  -45.9400 PRCP 1983 1999\nNLE00101883  53.1000    4.7667 PRCP 1950 2026\n"
        ),
    }

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [("BR002145042", None), ("NLE00101883", 0.0)]


# rows copied from `ghcnh-station-list.csv`, `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA
# publishes them (2026-10-04). MXM00076840 is ARRIAGA on the Chiapas coast in the hourly list (and in
# its hourly data), TEMOSACHI in Chihuahua, 2007 km away, in the daily one. GORYACHKOVKA is 229.0 m
# in the hourly list and 0.0 m in the daily one, 9.4 km apart. The reef light KELP REEFS has no
# elevation in the hourly list (-999.9) and 0.0 m in the daily one, at the same place
GHCNH_FAR_APART_OR_ZERO = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "CAN01013998,48.548,-123.237,-999.9,,KELP REEFS,,,,CWZO,CA\n"
    "MXM00076840,16.2333,-93.9,48.0,,ARRIAGA  CHIS.,,,76840,,MX\n"
    "UPM00033676,48.333,28.75,229.0,,GORYACHKOVKA,,,33676,,UA\n"
)
GHCND_STATIONS_FAR_APART_OR_ZERO = (
    "CAN01013998  48.5477 -123.2370    0.0 BC KELP REEFS                                  \n"
    "MXM00076840  28.9500 -107.8167 1931.8    TEMOSACHI (OBS)                        76840\n"
    "UPM00033676  48.3670   28.8670    0.0    GORYACHKOVKA                           33676\n"
)
GHCND_INVENTORY_FAR_APART_OR_ZERO = (
    "CAN01013998  48.5477 -123.2370 WDFG 2018 2026\n"
    "MXM00076840  28.9500 -107.8167 TMAX 1961 2026\n"
    "UPM00033676  48.3670   28.8670 TMAX 1979 1984\n"
)


@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param([("hourly", "data"), ("daily", "data")], id="hourly-first"),
        pytest.param([("daily", "data"), ("hourly", "data")], id="daily-first"),
    ],
)
@pytest.mark.parametrize(
    "ghcnh_station_list",
    [
        pytest.param(GHCNH_FAR_APART_OR_ZERO, id="as-listed"),
        # GORYACHKOVKA's hourly row moved onto the daily list's position, so that the 5 km rule
        # passes it and only the 0.0 rule keeps its height
        pytest.param(GHCNH_FAR_APART_OR_ZERO.replace("48.333,28.75,", "48.367,28.867,"), id="at-daily-position"),
    ],
)
def test_noaa_ghcn_stations_hourly_and_daily_keep_their_own_elevation(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    parameters: list[tuple[str, str]],
    ghcnh_station_list: str,
) -> None:
    """A station the lists put over 5 km apart, or at 0.0 m in the daily one, keeps its hourly height (GH-2336).

    ARRIAGA's hourly row is not given TEMOSACHI's 1931.8 m, and GORYACHKOVKA's not the daily list's
    0.0 m (GH-2362), in either order of the parameters. KELP REEFS, which the hourly list gives no
    height, takes the daily 0.0 m.
    """
    contents = {
        "ghcnh-station-list.csv": ghcnh_station_list,
        "ghcnd-stations.txt": GHCND_STATIONS_FAR_APART_OR_ZERO,
        "ghcnd-inventory.txt": GHCND_INVENTORY_FAR_APART_OR_ZERO,
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=parameters, settings=default_settings).all().df
    assert sorted(df.select("resolution", "station_id", "elevation").rows()) == [
        ("daily", "CAN01013998", 0.0),
        ("daily", "MXM00076840", 1931.8),
        ("daily", "UPM00033676", 0.0),
        ("hourly", "CAN01013998", 0.0),
        ("hourly", "MXM00076840", 48.0),
        ("hourly", "UPM00033676", 229.0),
    ]


# rows copied from `ghcnh-station-list.csv` as NOAA publishes it (2026-10-04). BOGUS ARGENTINEAN and
# NAME AND LOC UNKN are listed at 0.0, 0.0; BOGUS AUSTRIAN at 47.117, 13.733, between MARIAPFARR and
# MAUTERNDORF. GREENWICH ROYAL OBSERVATORY (longitude 0.0) and PONTIANAK BORNEO (latitude 0.0) are
# real places on the prime meridian and the equator
GHCNH_WITHOUT_POSITION = (
    "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    "ARM00087500,0.0,0.0,-999.0,,BOGUS ARGENTINEAN,,,87500,,AR\n"
    "ARM00087869,0.0,0.0,-999.0,,NAME AND LOC UNKN,,,87869,,AR\n"
    "AUM00011158,47.117,13.733,-999.0,,BOGUS AUSTRIAN,,,11158,,AT\n"
    "AUM00011162,47.1333,13.6833,1115.0,,MAUTERNDORF,,,11162,,AT\n"
    "AUM00011348,47.15,13.75,1151.0,,MARIAPFARR,,,11348,,AT\n"
    "GHU00065408,4.88,-1.77,8.0,,TAKORADI GHANA,,,,,GH\n"
    "IDU00096583,0.0,109.33,3.0,,PONTIANAK BORNEO,,,,,ID\n"
    "UKU68-00010,51.48,0.0,48.5,,GREENWICH ROYAL OBSERVATORY,,,,,GB\n"
)
GHCNH_WITHOUT_POSITION_IDS = {"ARM00087500", "ARM00087869", "AUM00011158"}


def _ghcnh_hourly_data(station_id: str) -> str:
    """Write a GHCNh data file of one row, at 1938-01-02 06:00, giving only the temperature.

    The -11.1 degC is BOGUS AUSTRIAN's first reading as `GHCNh_AUM00011158_por.psv` gives it.
    """
    from tests.provider.value_stubs import ghcnh_psv  # noqa: PLC0415

    parameters = [parameter.name_original for parameter in NoaaGhcnMetadata.hourly.data]
    return ghcnh_psv(station_id, parameters, [("1938-01-02T06:00:00", {"temperature": "-11.1"})]).decode("utf8") + "\n"


def _fake_ghcn_download_file_without_position(url: str, **_kwargs: object) -> File:
    """Serve the hourly list above, and a data file for each of its stations, by file name."""
    file_name = url.rsplit("/", 1)[-1]
    if file_name == "ghcnh-station-list.csv":
        content = GHCNH_WITHOUT_POSITION
    elif file_name == "ghcnh-inventory.txt":
        content = ghcnh_inventory(GHCNH_WITHOUT_POSITION).decode("utf8")
    else:
        content = _ghcnh_hourly_data(file_name.removeprefix("GHCNh_").removesuffix("_por.psv"))
    return File(url=url, content=BytesIO(content.encode("utf8")), status=200)


def test_noaa_ghcn_hourly_stations_without_position(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station the hourly list puts at 0.0, 0.0, or names BOGUS, has no position (GH-2380).

    Only 0.0 on both axes is no position: a station on the equator or the prime meridian keeps its
    own.
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file_without_position)
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert df.select("station_id", "latitude", "longitude").rows() == [
        ("ARM00087500", None, None),
        ("ARM00087869", None, None),
        ("AUM00011158", None, None),
        ("AUM00011162", 47.1333, 13.6833),
        ("AUM00011348", 47.15, 13.75),
        ("GHU00065408", 4.88, -1.77),
        ("IDU00096583", 0.0, 109.33),
        ("UKU68-00010", 51.48, 0.0),
    ]


@pytest.mark.parametrize(
    ("latlon", "nearest"),
    [
        pytest.param((47.117, 13.733), "AUM00011348", id="bogus-austrian"),
        pytest.param((0.0, 0.0), "GHU00065408", id="null-island"),
    ],
)
def test_noaa_ghcn_hourly_stations_without_position_not_ranked(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    latlon: tuple[float, float],
    nearest: str,
) -> None:
    """No distance search picks a station without a position (GH-2380).

    A rank search put BOGUS AUSTRIAN first at its listed position, and the two stations listed at
    0.0, 0.0 first there. Without a position, a rank search leaves them out rather than sorting
    their null distance first, and neither a search by distance nor one by bounding box picks them.
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file_without_position)
    request = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings)
    ranked = request.filter_by_rank(latlon=latlon, rank=2).df
    # MARIAPFARR 3.9 km from BOGUS AUSTRIAN's listed position, TAKORADI GHANA 577 km from 0.0, 0.0
    assert ranked.get_column("station_id").first() == nearest
    # the five stations with a position, each with a distance
    assert ranked.height == 5
    assert GHCNH_WITHOUT_POSITION_IDS.isdisjoint(ranked.get_column("station_id"))
    assert ranked.get_column("distance").null_count() == 0
    nearby = request.filter_by_distance(latlon=latlon, distance=20000).df
    assert GHCNH_WITHOUT_POSITION_IDS.isdisjoint(nearby.get_column("station_id"))
    everywhere = request.filter_by_bbox(left=-180, bottom=-90, right=180, top=90).df
    assert GHCNH_WITHOUT_POSITION_IDS.isdisjoint(everywhere.get_column("station_id"))


@pytest.mark.parametrize("station_id", sorted(GHCNH_WITHOUT_POSITION_IDS))
def test_noaa_ghcn_hourly_stations_without_position_fetched_by_id(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, station_id: str
) -> None:
    """A station without a position is still listed and its values fetched by id (GH-2380).

    Its GeoJSON feature has a null geometry, and an estimate at its position is refused by name
    rather than failing on the missing coordinates.
    """
    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", _fake_ghcn_download_file_without_position)
    request = NoaaGhcnRequest(
        parameters=[NoaaGhcnMetadata.hourly.data.temperature_air_2m],
        start=dt.datetime(1938, 1, 1, tzinfo=ZoneInfo("UTC")),
        end=dt.datetime(1938, 1, 31, tzinfo=ZoneInfo("UTC")),
        settings=default_settings,
    )
    stations = request.filter_by_station_id(station_id)
    assert stations.df.select("station_id", "latitude", "longitude").rows() == [(station_id, None, None)]
    (feature,) = stations.to_ogc_feature_collection()["features"]
    assert feature["geometry"] is None
    values = stations.values().all().df
    assert values.select("station_id", "timestamp", "value").rows() == [
        (station_id, dt.datetime(1938, 1, 2, 6, tzinfo=ZoneInfo("UTC")), -11.1),
    ]
    with pytest.raises(LocationOutOfRangeError, match=f"station {station_id} has no position"):
        request.interpolate_by_station_id(station_id)
    with pytest.raises(LocationOutOfRangeError, match=f"station {station_id} has no position"):
        request.summarize_by_station_id(station_id)


@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param([("hourly", "data"), ("daily", "data")], id="hourly-first"),
        pytest.param([("daily", "data"), ("hourly", "data")], id="daily-first"),
    ],
)
def test_noaa_ghcn_stations_position_by_id_from_the_row_that_has_one(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, parameters: list[tuple[str, str]]
) -> None:
    """A station whose hourly row has no position takes its daily row's, whichever is named first (GH-2380).

    No id in the lists has this today -- BOGUS AUSTRIAN is not in the daily list -- so the daily row
    is made up, at the position the hourly list gives.
    """
    contents = {
        "ghcnh-station-list.csv": GHCNH_WITHOUT_POSITION,
        "ghcnd-stations.txt": "AUM00011158  47.1170   13.7330 1100.0    BOGUS AUSTRIAN                         11158\n",
        "ghcnd-inventory.txt": "AUM00011158  47.1170   13.7330 TMAX 1938 1943\n",
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    request = NoaaGhcnRequest(parameters=parameters, settings=default_settings)
    assert request._get_position_by_station_id("AUM00011158") == (47.117, 13.733, 1100.0)  # noqa: SLF001


def test_noaa_ghcn_daily_values_are_stamped_though_the_first_row_has_no_position(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A station's daily values are stamped at 00:00 UTC though its hourly row, named first, has no position (GH-2380).

    The daily reader looked up the station's time zone by position to put a day's midnight in it, and so
    needed the row that has one; it stamps the date at 00:00 UTC now (GH-2683) and needs no position. As
    above, the daily row is made up; the daily reading is -5.0 degC.
    """
    contents = {
        "ghcnh-station-list.csv": GHCNH_WITHOUT_POSITION,
        "ghcnd-stations.txt": "AUM00011158  47.1170   13.7330 1100.0    BOGUS AUSTRIAN                         11158\n",
        "ghcnd-inventory.txt": "AUM00011158  47.1170   13.7330 TMAX 1938 1943\n",
        "AUM00011158.csv.gz": ghcnd_by_station([("AUM00011158", "19380102", "TMAX", "-50", "", "", "E")]),
        "GHCNh_AUM00011158_por.psv": _ghcnh_hourly_data("AUM00011158"),
    }
    contents["ghcnh-inventory.txt"] = ghcnh_inventory(contents["ghcnh-station-list.csv"]).decode("utf8")

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(
            url=url, content=BytesIO(content if isinstance(content, bytes) else content.encode("utf8")), status=200
        )

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    request = NoaaGhcnRequest(
        parameters=[
            NoaaGhcnMetadata.hourly.data.temperature_air_2m,
            NoaaGhcnMetadata.daily.data.temperature_air_max_2m,
        ],
        settings=default_settings,
        start="1938-01-01",
        end="1938-12-31",
    )
    df = request.filter_by_station_id("AUM00011158").values().all().df
    assert sorted(df.select(pl.col("resolution"), "timestamp", "value").rows()) == [
        ("daily", dt.datetime(1938, 1, 2, tzinfo=ZoneInfo("UTC")), -5.0),
        ("hourly", dt.datetime(1938, 1, 2, 6, tzinfo=ZoneInfo("UTC")), -11.1),
    ]


def test_noaa_ghcn_rank_without_any_position_says_so(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """A rank search over stations of which none has a position finds none, and says so (GH-2380)."""
    station_list = "\n".join(GHCNH_WITHOUT_POSITION.splitlines()[:4]) + "\n"

    def fake_download_file(url: str, **_kwargs: object) -> File:
        # the inventory beside the list, which has a row for every station of it
        content = ghcnh_inventory(station_list) if url.endswith("ghcnh-inventory.txt") else station_list.encode("utf8")
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    request = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings)
    assert request.all().df.get_column("station_id").to_list() == sorted(GHCNH_WITHOUT_POSITION_IDS)
    with caplog.at_level(logging.INFO):
        ranked = request.filter_by_rank(latlon=(47.117, 13.733), rank=1)
    assert ranked.df.is_empty()
    assert "None of the stations has a position to be ranked by" in caplog.text


def test_noaa_ghcn_hourly_stations_minus_99_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The hourly list's -99.0 is a null elevation, while a real height below sea level stays (GH-2377).

    The rows are copied from `ghcnh-station-list.csv` as NOAA publishes it (2026-10-05). GJBAKKI, in
    southwestern Iceland, is the only row listed at -99.0; SALTON SEA NAAF lies about 69 m below sea level.
    """
    station_list = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        "ICM00004919,64.2481,-21.023,-99.0,,GJBAKKI,,,04919,,IS\n"
        "USW00093118,33.2,-115.8333,-68.9,CA,SALTON SEA NAAF,,,,,US\n"
    )

    def fake_download_file(url: str, **_kwargs: object) -> File:
        # the inventory beside the list, which has a row for every station of it
        content = ghcnh_inventory(station_list) if url.endswith("ghcnh-inventory.txt") else station_list.encode("utf8")
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [("ICM00004919", None), ("USW00093118", -68.9)]


def test_noaa_ghcn_daily_stations_minus_100_elevation(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The daily list's -100.0 is a null elevation, while a real height below sea level stays (GH-2418).

    The rows are copied from `ghcnd-stations.txt` and `ghcnd-inventory.txt` as NOAA publishes them
    (2026-10-06). SKJOMEN_SLETTJORD, by a fjord near Narvik, is one of the four rows listed at -100.0;
    DEATH VALLEY NP lies about 59 m below sea level.
    """
    contents = {
        "ghcnd-stations.txt": (
            "SWE00140942  68.2900   17.3097 -100.0    SKJOMEN_SLETTJORD                           \n"
            "USC00042319  36.4625 -116.8672  -59.1 CA DEATH VALLEY NP                    HCN      \n"
        ),
        "ghcnd-inventory.txt": (
            "SWE00140942  68.2900   17.3097 PRCP 1971 2011\nUSC00042319  36.4625 -116.8672 PRCP 1961 2026\n"
        ),
    }

    def fake_download_file(url: str, **_kwargs: object) -> File:
        content = contents[url.rsplit("/", 1)[-1]]
        return File(url=url, content=BytesIO(content.encode("utf8")), status=200)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    df = NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all().df
    assert df.select("station_id", "elevation").rows() == [("SWE00140942", None), ("USC00042319", -59.1)]


def test_noaa_ghcn_daily_stations_are_fetched_over_https(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The station list and the inventory come from the bucket over https, as does the URL it names (GH-2766)."""
    fetched: list[str] = []

    def fake_download_file(url: str, **kwargs: object) -> File:
        fetched.append(url)
        return _fake_ghcn_download_file(url, **kwargs)

    monkeypatch.setattr("wetterdienst.provider.noaa.ghcn.api.download_file", fake_download_file)
    NoaaGhcnRequest(parameters=[("daily", "data")], settings=default_settings).all()
    assert sorted(url.rsplit("/", 1)[-1] for url in fetched) == ["ghcnd-inventory.txt", "ghcnd-stations.txt"]
    assert all(url.startswith("https://") for url in fetched)
    assert NoaaGhcnMetadata.url.startswith("https://")


def _listed_rows(default_settings: Settings, url: str) -> dict[str, tuple[float, float]]:
    """Read a station list as NOAA publishes it today and return the (latitude, longitude) it lists for each id."""
    file = download_file(
        url=url,
        cache_dir=default_settings.cache_dir,
        ttl=CacheExpiry.NO_CACHE,
        client_kwargs=default_settings.fsspec_client_kwargs,
        cache_disable=True,
        use_certifi=default_settings.use_certifi,
    )
    file.raise_if_exception()
    text = file.content.read().decode("utf8")  # ty: ignore[possibly-missing-attribute]
    if url.endswith(".csv"):
        rows = [line.split(",") for line in text.splitlines()[1:]]
        return {row[0]: (float(row[1]), float(row[2])) for row in rows}
    return {line[:11]: (float(line[12:20]), float(line[21:30])) for line in text.splitlines()}


@pytest.mark.remote
def test_noaa_ghcn_lost_sign_table_entries_are_not_dead(default_settings: Settings) -> None:
    """Every entry of the table still matches the live daily list or has been corrected there (GH-3384).

    An entry whose row NOAA has moved, but not corrected, is a no-op that leaves the station on the wrong side of
    Greenwich: this fails with the id and both rows, so it is looked at and the table updated.
    """
    daily = _listed_rows(default_settings, "https://noaa-ghcn-pds.s3.amazonaws.com/ghcnd-stations.txt")
    dead = {
        station_id: (recorded, daily.get(station_id))
        for station_id, recorded in LOST_LONGITUDE_SIGN_STATIONS.items()
        if station_id not in GHCNH_ONLY_LOST_SIGN_POSITIONS
        and daily.get(station_id) != recorded
        and not (daily.get(station_id) or (0.0, 0.0))[1] < 0
    }
    assert not dead, f"entries that match no row and are not corrected, id: (recorded, listed): {dead}"


@pytest.mark.remote
def test_noaa_ghcn_lost_sign_table_entries_are_not_dead_hourly(default_settings: Settings) -> None:
    """The hourly rows of GH-3384 and GH-2886 still match the live hourly list or have been corrected there."""
    hourly = _listed_rows(
        default_settings,
        "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-station-list.csv",
    )
    dead = {
        station_id: (LOST_LONGITUDE_SIGN_STATIONS[station_id], hourly.get(station_id))
        for station_id in ("UKW00015015", "UKW00015033", *GHCNH_ONLY_LOST_SIGN_POSITIONS)
        if hourly.get(station_id) != LOST_LONGITUDE_SIGN_STATIONS[station_id]
        and not (hourly.get(station_id) or (0.0, 0.0))[1] < 0
    }
    assert not dead, f"entries that match no row and are not corrected, id: (recorded, listed): {dead}"


@pytest.mark.remote
def test_noaa_ghcn_lost_latitude_sign_table_entries_are_not_dead(default_settings: Settings) -> None:
    """Every entry of the latitude table still matches its live list or has been corrected there (GH-3662).

    An entry whose row NOAA has moved, but not corrected, is a no-op that leaves the station on the wrong side of
    the equator: this fails with the id and both rows, so it is looked at and the table updated.
    """
    daily = _listed_rows(default_settings, "https://noaa-ghcn-pds.s3.amazonaws.com/ghcnd-stations.txt")
    hourly = _listed_rows(
        default_settings,
        "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-station-list.csv",
    )
    dead = {}
    for station_id, recorded in LOST_LATITUDE_SIGN_STATIONS.items():
        listed = (daily if station_id in {row[:11] for row in GHCND_LOST_LATITUDE_ROWS} else hourly).get(station_id)
        if listed != recorded and not (listed or (0.0, 0.0))[0] * recorded[0] < 0:
            dead[station_id] = (recorded, listed)
    assert not dead, f"entries that match no row and are not corrected, id: (recorded, listed): {dead}"


def test_noaa_ghcn_daily_parameters_that_no_station_measures_are_an_empty_list(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """Narrowed to an element that is in no line of the inventory, the list holds no station, truly (GH-5360)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, _ELEMENT_INVENTORY)

    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "temperature_soil_max_brome_grass_0_1m")], settings=default_settings
    )

    assert request.all().df.is_empty()


def test_noaa_ghcn_daily_list_narrowed_from_an_inventory_of_no_station_is_an_error(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A page in place of the inventory parses and matches no station: there was nothing to narrow (GH-5360)."""
    _serve_ghcnd(monkeypatch, _ELEMENT_STATIONS, "<html>\n<body>error</body>\n</html>\n")
    request = NoaaGhcnRequest(parameters=[("daily", "data", "precipitation_amount")], settings=default_settings)

    with pytest.raises(DownloadError, match="holds no station"):
        request.all()


def test_noaa_ghcn_narrowed_daily_list_excuses_no_hourly_one(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """The hourly list is never narrowed: empty beside a truly empty daily one, it still raises (GH-5360)."""
    header = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,WMO_ID,ICAO\n"
    contents = {
        "ghcnd-stations.txt": _ELEMENT_STATIONS,
        "ghcnd-inventory.txt": _ELEMENT_INVENTORY,
        "ghcnh-station-list.csv": header,
        "ghcnh-inventory.txt": ghcnh_inventory(header + "AA000000003,52.0,10.0,1.0,,A,,\n").decode("utf8"),
    }
    monkeypatch.setattr(
        "wetterdienst.provider.noaa.ghcn.api.download_file",
        lambda url, **_kwargs: File(
            url=url, content=BytesIO(contents[url.rsplit("/", 1)[-1]].encode("utf8")), status=200
        ),
    )
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "temperature_soil_max_brome_grass_0_1m"), ("hourly", "data")],
        settings=default_settings,
    )

    with pytest.raises(DownloadError, match="holds no station"):
        request.all()


@pytest.mark.parametrize(
    ("now", "open_since"),
    [
        (dt.datetime(2026, 12, 31, 23, 30, tzinfo=dt.UTC), 2026),
        (dt.datetime(2027, 1, 1, 0, 30, tzinfo=dt.UTC), 2026),
        (dt.datetime(2027, 2, 15, tzinfo=dt.UTC), 2026),
        (dt.datetime(2027, 3, 31, 23, 59, tzinfo=dt.UTC), 2026),
        (dt.datetime(2027, 4, 1, tzinfo=dt.UTC), 2027),
    ],
)
def test_the_year_before_is_still_reporting_until_the_end_of_march(
    monkeypatch: pytest.MonkeyPatch, now: dt.datetime, open_since: int
) -> None:
    """The inventory states years only, and on 1 January no station has reported in the new one (GH-5438)."""
    monkeypatch.setattr(ghcn_api, "_utc_now", lambda: now)
    years = pl.DataFrame({"first_year": [1900, 1900, 1900], "last_year": [2025, 2026, 2027]})

    df = ghcn_api._years_to_timestamps(years, "first_year", "last_year")  # noqa: SLF001

    ends = [end and (end.year, end.month, end.day) for end in df.get_column("end_timestamp")]
    assert ends == [None if year >= open_since else (year, 12, 31) for year in (2025, 2026, 2027)]
