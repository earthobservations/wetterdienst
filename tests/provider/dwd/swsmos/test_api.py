# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for DWD SWSMOS (road weather forecast) provider."""

import bz2
import dataclasses
import datetime as dt
import logging
from io import BytesIO
from typing import cast
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest, api
from wetterdienst.provider.dwd.swsmos.api import _LATEST_FILE, DwdForecastDate, _read_run_csv, _run_url
from wetterdienst.util import network
from wetterdienst.util.network import File
from wetterdienst.util.response_warnings import SkipCause, begin_response, collecting, recorded_warnings

UTC = ZoneInfo("UTC")
_RUN_URL = _run_url(dt.datetime(2026, 7, 31, 7, tzinfo=UTC))


@pytest.fixture(autouse=True)
def _nothing_dropped() -> None:
    """Let each test meet a process that has dropped no copy, which would hold back the next drop of it."""
    network._unreadable_dropped.clear()  # noqa: SLF001


def test_read_run_csv_drops_run_timestamp_line() -> None:
    """A run file's line-2 run timestamp is dropped so the header aligns with the data rows."""
    raw = (
        b"ID;Lat;Lon;YYYYMMDDHHmm;TL;RC;TS\n"
        b"202607310700\n"  # the run-timestamp line between header and data
        b"A006;54.889156;8.908735;202607310800;17.9;1;24.2\n"
        b"A006;54.889156;8.908735;202607310900;17.6;2;25.1\n"
    )
    df = _read_run_csv(bz2.compress(raw), _RUN_URL)
    assert df.columns == ["ID", "Lat", "Lon", "YYYYMMDDHHmm", "TL", "RC", "TS"]
    assert df.height == 2  # only the two data rows, not the run-timestamp line
    assert df["TL"].to_list() == ["17.9", "17.6"]


def test_read_run_csv_too_short() -> None:
    """A file without any data rows yields an empty frame rather than raising."""
    assert _read_run_csv(bz2.compress(b"ID;TL\n202607310700\n"), _RUN_URL).is_empty()


def test_run_url() -> None:
    """The run URL is built from the issue hour (minutes/seconds are always zero)."""
    url = _run_url(dt.datetime(2026, 7, 31, 7, 0, tzinfo=UTC))
    assert url.endswith("/swsmos_20260731070000_opendata.csv.bz2")


def test_issue_defaults_to_latest() -> None:
    """Without an explicit issue, the request targets the latest model run."""
    request = DwdSwsmosRequest(parameters=[("hourly", "data")])
    assert request.issue is DwdForecastDate.LATEST


def test_issue_string_parsed_to_utc_hour() -> None:
    """An ISO issue string is floored to a UTC hour."""
    request = DwdSwsmosRequest(parameters=[("hourly", "data")], issue="2026-07-31T07:34")
    assert request.issue == dt.datetime(2026, 7, 31, 7, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Remote tests -- hit the live DWD opendata server. SWSMOS is a rolling forecast, so values are
# time-dependent; assert structure/ranges. An outage skips the test (the `remote` marker, see
# `tests/conftest.py`).
# ---------------------------------------------------------------------------


@pytest.mark.remote
def test_swsmos_stations() -> None:
    """The road-station catalogue resolves to a populated set of German stations."""
    df = DwdSwsmosRequest(parameters=[("hourly", "data")]).all().df
    assert df.height > 1000
    assert df["resolution"].unique().to_list() == ["hourly"]
    # Germany: latitudes ~47-55 N, longitudes ~6-15 E
    assert df["latitude"].min() > 47.0
    assert df["latitude"].max() < 56.0
    assert df["longitude"].min() > 5.0
    assert df["longitude"].max() < 16.0


@pytest.mark.remote
def test_swsmos_values() -> None:
    """The latest run returns an hourly forecast with the expected parameters and sane ranges."""
    request = DwdSwsmosRequest(parameters=[("hourly", "data")])
    station_id = request.all().df["station_id"][0]
    df = request.filter_by_station_id(station_id).values().all().df
    assert not df.is_empty()
    assert df["resolution"].unique().to_list() == ["hourly"]
    assert set(df["parameter"].unique().to_list()) <= {
        "temperature_air",
        "temperature_dew_point",
        "temperature_surface",
        "precipitation_amount_liquid",
        "precipitation_amount_liquid_last_6h",
        "probability_precipitation_liquid_last_6h",
        "probability_precipitation_amount_gt_5mm_last_6h",
        "road_surface_condition_forecast",
    }
    # the forecast is hourly and lies in the future of the run
    dates = df["timestamp"].unique().sort()
    assert len(dates) > 24  # multi-day hourly horizon
    deltas = dates.diff().drop_nulls().unique().to_list()
    assert deltas == [dt.timedelta(hours=1)]
    # air temperature in a physically plausible range
    air = df.filter(pl.col("parameter") == "temperature_air")["value"].drop_nulls()
    assert air.min() > -40.0
    assert air.max() < 55.0
    # dew point likewise -- swsmos publishes Celsius, unlike MOSMIX's Kelvin, and the whole of
    # Germany reading above 250 would mean we had silently inherited the MOSMIX unit
    dew_point = df.filter(pl.col("parameter") == "temperature_dew_point")["value"].drop_nulls()
    assert dew_point.min() > -40.0
    assert dew_point.max() < 40.0
    # and it cannot exceed the air temperature it is measured against
    assert dew_point.max() <= air.max()


# ---------------------------------------------------------------------------
# One run per request -- GH-1922
# ---------------------------------------------------------------------------


def _stub_stations(station_ids: tuple[str, ...] = ("A006",), settings: Settings | None = None) -> StationsResult:
    """Stand road stations up rather than look them up.

    Asked of the real catalogue, a test about how often the run is read would depend on which
    stations DWD still publishes, and would stop exercising anything the day they change.
    """
    request = DwdSwsmosRequest(parameters=[("hourly", "data")], settings=settings or Settings())
    df_stations = pl.DataFrame(
        [
            {
                "resolution": "hourly",
                "dataset": "data",
                "station_id": station_id,
                "start_timestamp": None,
                "end_timestamp": None,
                "latitude": 54.8892,
                "longitude": 8.9087,
                "elevation": 2.0,
                "name": f"Station {station_id}",
            }
            for station_id in station_ids
        ],
        schema={
            "resolution": pl.String,
            "dataset": pl.String,
            "station_id": pl.String,
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
            "latitude": pl.Float64,
            "longitude": pl.Float64,
            "elevation": pl.Float64,
            "name": pl.String,
        },
        orient="row",
    )
    return StationsResult(
        request=request,
        df=df_stations,
        _df_all=df_stations,
        _stations_filter=StationsFilter.BY_STATION_ID,
    )


def _run_file(*rows: tuple[str, str, str]) -> bytes:
    """Build a run file: header, the run-timestamp line, then ``ID;...;date;TL`` rows."""
    body = "".join(f"{station_id};54.889156;8.908735;{date};{temperature}\n" for station_id, date, temperature in rows)
    return bz2.compress(b"ID;Lat;Lon;YYYYMMDDHHmm;TL\n202607310700\n" + body.encode("latin-1"))


def test_swsmos_parses_the_run_once_for_all_its_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    """One run file holds every station, so it is read for the run and not for each station.

    The collection above this asks for one station at a time, and a run file holds them all -- so
    the run was listed, fetched and parsed once per station, with all but one station's rows thrown
    away each time. Five stations parsed the same 306,612 rows five times, 2.5 s of a 2.7 s
    request; twenty-five took 14.1 s where they now take 0.8 s.
    """
    content = _run_file(
        ("A006", "202607310800", "17.9"),
        ("B999", "202607310800", "9.1"),
        ("C111", "202607310800", "7.4"),
    )
    parses = []
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )
    _read_run_csv_original = api._read_run_csv  # noqa: SLF001
    monkeypatch.setattr(api, "_read_run_csv", lambda c, u: parses.append(1) or _read_run_csv_original(c, u))

    values = _stub_stations(("A006", "B999", "C111")).values()
    dataset = DwdSwsmosRequest.metadata["hourly"]["data"]
    answers = [values._collect_station_parameter_or_dataset(sid, dataset) for sid in ("A006", "B999", "C111")]  # noqa: SLF001

    assert len(parses) == 1, "the run should be parsed once, not once per station"
    # and each station still gets its own forecast out of it (the `station_id` column is the core's to write)
    assert [df.get_column("value").to_list() for df in answers] == [[17.9], [9.1], [7.4]]


def test_swsmos_pins_every_station_to_one_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run published while the request is answered does not reach half of its stations.

    Resolving ``LATEST`` per station is not only a remote round trip per station: the stations
    walked after DWD publishes a new run were answered from it, so the frame quietly mixed two
    model runs. Resolving once pins them all to the run the first station was answered from.
    """
    runs = [
        _run_file(("A006", "202607310800", "17.9"), ("B999", "202607310800", "9.1")),
        # the next run, published between the first station and the second
        _run_file(("A006", "202607310900", "20.0"), ("B999", "202607310900", "11.0")),
    ]
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(runs.pop(0)), status=200),
    )

    values = _stub_stations(("A006", "B999")).values()
    dataset = DwdSwsmosRequest.metadata["hourly"]["data"]
    answers = [values._collect_station_parameter_or_dataset(sid, dataset) for sid in ("A006", "B999")]  # noqa: SLF001

    assert len(runs) == 1, "the second run should never be fetched"
    # the stamp as the run writes it, which carries no zone: the core reads it as the UTC it is
    assert [df.get_column("timestamp").to_list() for df in answers] == [
        [dt.datetime(2026, 7, 31, 8)],  # noqa: DTZ001
        [dt.datetime(2026, 7, 31, 8)],  # noqa: DTZ001
    ]
    assert [df.get_column("value").to_list() for df in answers] == [[17.9], [9.1]]


def test_swsmos_run_that_cannot_be_fetched_is_asked_for_once(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A run DWD does not serve is an empty answer per station, and one attempt for the request."""
    caplog.set_level(logging.WARNING)
    downloads = []
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: (
            downloads.append(kwargs["url"]) or File(url=kwargs["url"], content=FileNotFoundError("404"), status=404)
        ),
    )

    values = _stub_stations(("A006", "B999")).values()
    dataset = DwdSwsmosRequest.metadata["hourly"]["data"]
    answers = [values._collect_station_parameter_or_dataset(sid, dataset) for sid in ("A006", "B999")]  # noqa: SLF001

    assert all(df.is_empty() for df in answers)
    assert len(downloads) == 1, "a run that cannot be fetched is not re-fetched for the next station"
    # and the outage is reported once for the request rather than once per station
    assert len([record for record in caplog.records if "Failed to fetch SWSMOS run" in record.message]) == 1


def test_swsmos_latest_asks_for_the_newest_run_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """``LATEST`` resolves to the newest run the listing names, not to the mutable alias.

    How long a run may be cached is a property of the URL rather than of the request, and the two
    URLs are the same bytes -- the server returns one ETag for the alias and the newest timestamped
    file. Asking by name is that answer from a URL that cannot change under its cache entry, where
    caching the alias for twelve hours answered "the latest run" with one up to twelve hours old:
    measured against the live server at 22:57 UTC, the 21:00 run while DWD was serving 22:00.
    """
    content = _run_file(("A006", "202607310800", "17.9"))
    asked = []
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: (
            asked.append((kwargs["url"].rsplit("/", 1)[-1], kwargs["ttl"]))
            or File(url=kwargs["url"], content=BytesIO(content), status=200)
        ),
    )
    dataset = DwdSwsmosRequest.metadata["hourly"]["data"]

    # the alias is published beside the runs, and is not what is asked for
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [
            f"{api._BASE_URL}/{_LATEST_FILE}",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731060000_opendata.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2",  # noqa: SLF001
        ],
    )
    _stub_stations().values()._collect_station_parameter_or_dataset("A006", dataset)  # noqa: SLF001
    # with nothing but the alias to go on it is used, and held only briefly
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    _stub_stations().values()._collect_station_parameter_or_dataset("A006", dataset)  # noqa: SLF001
    # and an explicitly requested run names itself
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2026, 7, 31, 7, tzinfo=UTC)
    stations.values()._collect_station_parameter_or_dataset("A006", dataset)  # noqa: SLF001

    assert asked == [
        ("swsmos_20260731070000_opendata.csv.bz2", CacheExpiry.TWELVE_HOURS),
        (_LATEST_FILE, CacheExpiry.FIVE_MINUTES),
        ("swsmos_20260731070000_opendata.csv.bz2", CacheExpiry.TWELVE_HOURS),
    ]


def test_swsmos_query_asks_for_the_latest_run_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run is pinned for the length of a query and no longer.

    `StationsResult.values` builds a values object per access, so most callers get a fresh run
    either way -- but one that keeps the object and queries it again on a timer is asking for the
    latest run a second time, and would otherwise be answered from the one resolved on its first
    call for as long as it lived.
    """
    runs = [
        _run_file(("A006", "202607310800", "17.9")),
        _run_file(("A006", "202607310900", "20.0")),
    ]
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(runs.pop(0)), status=200),
    )

    values = _stub_stations().values()
    first = values.all().df
    second = values.all().df

    assert first.get_column("value").to_list() == [17.9]
    assert second.get_column("value").to_list() == [20.0], "a second query should see the run published since"


def test_swsmos_run_does_not_outlive_the_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """The parsed run is released when the walk ends, and the result holds no reader that could keep it.

    A request for one station's forecast would otherwise pin the whole network's parsed run, some
    20 MB, for as long as the result a caller keeps lived. `ValuesResult` used to hold the values
    object that produced it, which is what made that matter; it holds the stations and the frame now.
    """
    content = _run_file(("A006", "202607310800", "17.9"))
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )

    values = _stub_stations().values()
    result = values.all()

    assert not result.df.is_empty()
    assert {field.name for field in dataclasses.fields(result)} == {
        "df",
        "stations",
        "data_updated_at",
        "warnings",
        "sources",
        "search",
        "timezone",
    }
    assert values._run_frame_cache is None, "the run should be released with the walk that parsed it"  # noqa: SLF001


def test_swsmos_listing_entry_that_is_not_a_run_is_not_mistaken_for_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run file names itself exactly, and a sidebar published beside the runs is not one.

    Matching a bare ``swsmos_`` prefix also matches a checksum sidecar or a second product, and one
    of those sorts *after* the run it belongs to -- so the newest name would be a file that is not
    a run, handed straight to `bz2.decompress`.
    """
    content = _run_file(("A006", "202607310800", "17.9"))
    asked = []
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2.sha256",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_stationskatalog.csv.bz2",  # noqa: SLF001
        ],
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: (
            asked.append(kwargs["url"].rsplit("/", 1)[-1])
            or File(url=kwargs["url"], content=BytesIO(content), status=200)
        ),
    )

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert asked == ["swsmos_20260731070000_opendata.csv.bz2"]
    assert df.get_column("value").to_list() == [17.9]


def test_swsmos_run_that_cannot_be_read_falls_back_to_the_one_before_it(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A run still being written is answered with the hour before it, not with a traceback.

    The listing is deliberately uncached, so it names a run the moment it appears -- and a body
    that is not the bz2 a run file should be raises out of `bz2.decompress`, where nothing between
    there and the caller catches. It is cached for twelve hours too, so a single bad download would
    have ended every request in the same traceback for half a day.
    """
    caplog.set_level(logging.WARNING)
    bodies = {
        "swsmos_20260731080000_opendata.csv.bz2": b"\x42\x5a\x68truncated",  # still being written
        "swsmos_20260731070000_opendata.csv.bz2": _run_file(("A006", "202607310800", "17.9")),
    }
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/{name}" for name in bodies],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(bodies[kwargs["url"].rsplit("/", 1)[-1]]), status=200),
    )

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.get_column("value").to_list() == [17.9]  # the 07:00 run, the 08:00 one being unreadable
    assert "Failed to read SWSMOS run" in caplog.text
    assert "swsmos_20260731080000_opendata.csv.bz2" in caplog.text


def test_swsmos_run_that_arrives_empty_falls_back_like_one_that_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A zero-byte run is the same window as a truncated one, and takes the same way out.

    `bz2.decompress(b"")` returns `b""` rather than raising, so a zero-byte 200 -- the first
    instant of the file the uncached listing has just named -- parses to a frame of no rows and no
    columns. Read as a run that simply holds nothing, that frame was the request's answer and the
    run before it was never tried: the window the fallback exists for, one byte-count away from the
    truncation it does catch.
    """
    caplog.set_level(logging.WARNING)
    bodies = {
        "swsmos_20260731080000_opendata.csv.bz2": b"",  # published, not yet written
        "swsmos_20260731070000_opendata.csv.bz2": _run_file(("A006", "202607310800", "17.9")),
    }
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/{name}" for name in bodies],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(bodies[kwargs["url"].rsplit("/", 1)[-1]]), status=200),
    )

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.get_column("value").to_list() == [17.9]  # the 07:00 run
    assert "holds no readings (0 compressed bytes)" in caplog.text
    # the second line is the re-ask, and says so rather than reading as the
    # per-station repetition this provider exists to have stopped doing
    warnings = [record.message for record in caplog.records if "holds no readings" in record.message]
    assert len(warnings) == 2
    assert "(asked again)" in warnings[1]
    assert "(asked again)" not in warnings[0]


def test_swsmos_unreadable_run_is_asked_for_again_where_nothing_stands_behind_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pinned run that cannot be read is dropped and asked for once more.

    A body that cannot be read is held under its URL for twelve hours like a good one, so a run DWD
    has since finished writing would be answered from the half of it that was cached. Where there
    is nothing behind the candidate -- an explicitly pinned `issue` names one run and no fallback
    -- the re-ask is the only path to any data at all.
    """
    good = _run_file(("A006", "202607310900", "20.0"))
    asked = []

    def download(**kwargs: object) -> File:
        asked.append((cast("str", kwargs["url"]).rsplit("/", 1)[-1], kwargs["ttl"]))
        # the cached body is half-written; asked again the run is complete
        body = good if len(asked) > 1 else b"\x42\x5a\x68truncated"
        return File(url=cast("str", kwargs["url"]), content=BytesIO(body), status=200)

    monkeypatch.setattr(api, "download_file", download)
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2026, 7, 31, 8, tzinfo=UTC)

    df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert asked == [
        ("swsmos_20260731080000_opendata.csv.bz2", CacheExpiry.TWELVE_HOURS),
        ("swsmos_20260731080000_opendata.csv.bz2", CacheExpiry.TWELVE_HOURS),
    ]
    assert df.get_column("value").to_list() == [20.0]


def test_swsmos_unreadable_run_with_a_fallback_is_still_asked_for_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fallback does not settle whether the newest run is readable; only the server does.

    A body that cannot be read is held under its URL for twelve hours, so what the cache hands back
    says nothing about what the server has now. Answering from the run before it without asking
    would mean an hour of yesterday's hour while the run the caller asked for sits complete on the
    server -- so the newest is dropped and asked for again first, and the fallback answers only while
    it really is unreadable.
    """
    newest = "swsmos_20260731080000_opendata.csv.bz2"
    older = "swsmos_20260731070000_opendata.csv.bz2"
    asked = []

    def download(**kwargs: object) -> File:
        name = cast("str", kwargs["url"]).rsplit("/", 1)[-1]
        asked.append((name, kwargs["ttl"]))
        body = b"\x42\x5a\x68truncated" if name == newest else _run_file(("A006", "202607310800", "17.9"))
        return File(url=cast("str", kwargs["url"]), content=BytesIO(body), status=200)

    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/{name}" for name in (newest, older)],  # noqa: SLF001
    )
    monkeypatch.setattr(api, "download_file", download)

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert asked == [
        (newest, CacheExpiry.TWELVE_HOURS),
        (newest, CacheExpiry.TWELVE_HOURS),  # the server is asked before the fallback answers
        (older, CacheExpiry.TWELVE_HOURS),
    ]
    assert df.get_column("value").to_list() == [17.9]


def test_swsmos_listing_naming_no_run_says_so(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A listing that names nothing is a provider restructure, not a day without data.

    Every other way a run can fail says so; this one answered every station with an empty frame and
    no diagnostic at all. The listing is retried and re-raises, so an empty one means the server
    genuinely named nothing.
    """
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [])

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.is_empty()
    assert "No SWSMOS run listed within" in caplog.text


def test_swsmos_unreadable_run_is_not_asked_for_again_where_there_is_no_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The re-ask exists to get past a cached bad body, and with caching off there is none.

    `cache_disable` did not always say that. It named nothing in `NetworkFilesystemManager`'s
    registry key, which went by TTL and client kwargs alone and registered a filesystem only
    where that key was new -- so a request made with caching disabled was served by whatever had
    been registered first in that thread, cache and all, and the re-ask had to be made anyway.
    GH-1947 put the flag in that key, so it now decides what is built, and asking again would
    fetch the same bytes down the same wire.
    """
    good = _run_file(("A006", "202607310900", "20.0"))
    asked = []

    def download(**kwargs: object) -> File:
        asked.append((cast("str", kwargs["url"]).rsplit("/", 1)[-1], kwargs["ttl"]))
        body = good if kwargs["ttl"] is CacheExpiry.NO_CACHE else b"\x42\x5a\x68truncated"
        return File(url=cast("str", kwargs["url"]), content=BytesIO(body), status=200)

    monkeypatch.setattr(api, "download_file", download)
    stations = _stub_stations(settings=Settings(cache_disable=True))
    stations.request.issue = dt.datetime(2026, 7, 31, 8, tzinfo=UTC)

    df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert asked == [("swsmos_20260731080000_opendata.csv.bz2", CacheExpiry.TWELVE_HOURS)]
    # and the unreadable body is what the caller is left with, rather than a second fetch of it
    assert df.is_empty()


@pytest.mark.parametrize(
    "issue",
    [
        pytest.param("2026-10-01T11:00", id="naive-string"),
        pytest.param(dt.datetime(2026, 10, 1, 11, 40), id="naive-datetime"),  # noqa: DTZ001
        pytest.param("2026-10-01T13:00+02:00", id="whole-hour-offset-string"),
        pytest.param(dt.datetime(2026, 10, 1, 13, 20, tzinfo=ZoneInfo("Europe/Berlin")), id="zone-datetime"),
        pytest.param("2026-10-01T16:30+05:30", id="half-hour-offset"),
        pytest.param("2026-10-01T06:00-05:00", id="negative-offset"),
        pytest.param(dt.datetime(2026, 10, 1, 11, tzinfo=UTC), id="utc"),
    ],
)
def test_swsmos_issue_is_converted_to_utc_before_it_is_floored(issue: str | dt.datetime) -> None:
    """A naive issue means UTC and an aware one is converted before it is floored (GH-2288).

    `13:00+02:00` used to keep its wall-clock hour and be relabelled UTC, so the 13 UTC run was read
    for an issue that names the 11 UTC one.
    """
    request = DwdSwsmosRequest(parameters=[("hourly", "data")], issue=issue)

    assert request.issue == dt.datetime(2026, 10, 1, 11, tzinfo=UTC)
    assert isinstance(request.issue, dt.datetime)
    assert request.issue.utcoffset() == dt.timedelta(0)


def test_swsmos_unparseable_issue_is_an_invalid_time_interval() -> None:
    """An issue that is no ISO date is refused as MOSMIX and DMO refuse it, not as a bare ValueError (GH-2299)."""
    from wetterdienst.exceptions import InvalidTimeIntervalError  # noqa: PLC0415

    with pytest.raises(InvalidTimeIntervalError, match="Invalid isoformat string: 'foo'"):
        DwdSwsmosRequest(parameters=[("hourly", "data")], issue="foo")


# ---------------------------------------------------------------------------
# Listing the runs, and a run asked for that DWD does not hold -- GH-2319, GH-2324
# ---------------------------------------------------------------------------


def test_swsmos_available_issues_lists_the_timestamped_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The runs are listed as UTC datetimes, oldest first, without the alias or a non-run file (GH-2319)."""
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/{_LATEST_FILE}",  # noqa: SLF001
            f"{api._BASE_URL}/swsKatalog.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731060000_opendata.csv.bz2.sha256",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731060000_opendata.csv.bz2",  # noqa: SLF001
        ],
    )

    assert DwdSwsmosRequest.available_issues(Settings()) == [
        dt.datetime(2026, 7, 31, 6, tzinfo=UTC),
        dt.datetime(2026, 7, 31, 7, tzinfo=UTC),
    ]


def test_swsmos_available_issues_of_a_listing_naming_no_run_says_so(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A listing naming no run is answered with no issues, and a warning (GH-2319)."""
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001

    assert DwdSwsmosRequest.available_issues(Settings()) == []
    assert "No SWSMOS run listed within" in caplog.text


def test_swsmos_issue_the_server_does_not_hold_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """An issue naming a run DWD does not hold raises, as MOSMIX and DMO do, rather than answering nothing (GH-2324).

    An empty frame per station could not be told from a run holding nothing for that station.
    """
    from wetterdienst.exceptions import IssueNotFoundError  # noqa: PLC0415

    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2"],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError(kwargs["url"]), status=404),
    )
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2020, 1, 1, tzinfo=UTC)

    with pytest.raises(IssueNotFoundError, match=r"swsmos_20200101000000_opendata\.csv\.bz2"):
        stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
            "A006",
            DwdSwsmosRequest.metadata["hourly"]["data"],
        )


def test_swsmos_issue_not_found_where_the_listing_names_no_run_is_not_the_callers(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 404 with no run listed is the directory moved, not the issue missing, as MOSMIX tells them apart (GH-2324)."""
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError(kwargs["url"]), status=404),
    )
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2026, 7, 31, 7, tzinfo=UTC)

    df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.is_empty()
    assert "Failed to fetch SWSMOS run" in caplog.text


def test_swsmos_latest_run_gone_since_the_listing_falls_back_to_the_one_before_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """For ``LATEST`` a 404 is a run gone between listing and fetch, and the run before it answers (GH-2324)."""
    good = _run_file(("A006", "202607310700", "17.9"))
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [
            f"{api._BASE_URL}/swsmos_20260731060000_opendata.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2",  # noqa: SLF001
        ],
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: (
            File(url=kwargs["url"], content=FileNotFoundError(kwargs["url"]), status=404)
            if "2026073107" in kwargs["url"]
            else File(url=kwargs["url"], content=BytesIO(good), status=200)
        ),
    )

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.get_column("value").to_list() == [17.9]


@pytest.mark.remote
def test_swsmos_available_issues_remote() -> None:
    """DWD lists SWSMOS runs, each of which an ``issue`` can name (GH-2319)."""
    issues = DwdSwsmosRequest.available_issues(Settings())

    assert issues
    assert issues == sorted(set(issues))
    assert all(issue.tzinfo is not None and issue.utcoffset() == dt.timedelta(0) for issue in issues)
    assert all((issue.minute, issue.second) == (0, 0) for issue in issues)


def test_swsmos_issue_the_listing_names_is_not_refused_when_its_fetch_404s(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A run the listing names is the server's to serve, so a 404 on it is warned about, not refused (GH-2324).

    The listing alone decides whether a run exists; refusing a listed run would have `wetterdienst issues` offer a run
    that `values` then calls the caller's mistake.
    """
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2"],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError("404 Not Found"), status=404),
    )
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2026, 7, 31, 7, tzinfo=UTC)

    df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.is_empty()
    assert "Failed to fetch SWSMOS run" in caplog.text


def test_swsmos_issue_not_found_is_raised_for_every_station(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused issue leaves no empty run cached behind it, so the next station is refused too (GH-2324)."""
    from wetterdienst.exceptions import IssueNotFoundError  # noqa: PLC0415

    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2"],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError(kwargs["url"]), status=404),
    )
    stations = _stub_stations(("A006", "B999"))
    stations.request.issue = dt.datetime(2020, 1, 1, tzinfo=UTC)
    # one values object, as one walk over the stations has: `.values()` builds a new one per call
    values = stations.values()
    dataset = DwdSwsmosRequest.metadata["hourly"]["data"]

    for station_id in ("A006", "B999"):
        with pytest.raises(IssueNotFoundError):
            values._collect_station_parameter_or_dataset(station_id, dataset)  # noqa: SLF001


def test_swsmos_issue_whose_run_is_served_asks_no_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pinned run that is fetched, or read from the cache, is answered without listing the directory (GH-2324).

    So a listing that fails, or one that has since dropped the run, cannot refuse a run that is there to be read.
    """

    def listing(*_args: object, **_kwargs: object) -> list[str]:
        msg = "a served run should not be listed for"
        raise AssertionError(msg)

    content = _run_file(("A006", "202607310800", "17.9"))
    monkeypatch.setattr(api, "list_remote_files_fsspec", listing)
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2026, 7, 31, 7, tzinfo=UTC)

    df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.get_column("value").to_list() == [17.9]


def test_swsmos_issue_whose_fetch_fails_otherwise_is_not_refused_but_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a 404 says the server lacks the run; a server error is no refusal of the issue but an outage (GH-2461).

    It used to be warned about and answered with an empty frame, which read as a run holding nothing for the station.
    """
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2"],  # noqa: SLF001
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=OSError("500 Internal Server Error"), status=500),
    )
    stations = _stub_stations()
    stations.request.issue = dt.datetime(2020, 1, 1, tzinfo=UTC)

    with pytest.raises(DownloadError, match=r"swsmos_20200101000000_opendata\.csv\.bz2: 500 Internal Server Error"):
        stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
            "A006",
            DwdSwsmosRequest.metadata["hourly"]["data"],
        )


def test_swsmos_latest_run_pruned_since_the_listing_is_not_refused(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``LATEST`` names no run of its own, so a listed run pruned before its fetch is not the caller's (GH-2324)."""
    caplog.set_level(logging.WARNING)
    listings = [
        [f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2"],  # noqa: SLF001
        # by the time the run is fetched, DWD has replaced it
        [f"{api._BASE_URL}/swsmos_20260731080000_opendata.csv.bz2"],  # noqa: SLF001
    ]
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: listings.pop(0))
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=FileNotFoundError(kwargs["url"]), status=404),
    )

    values = _stub_stations().values()
    df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
        "A006",
        DwdSwsmosRequest.metadata["hourly"]["data"],
    )

    assert df.is_empty()
    assert "Failed to fetch SWSMOS run" in caplog.text


def test_swsmos_latest_run_failing_with_a_server_error_is_raised_not_fallen_back_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The run before ``LATEST`` answers for a newest run that is gone (a 404), not for one that fails (GH-2461).

    A 5xx after the retries is an outage; falling back would answer with an hour-old forecast and read as healthy.
    """
    good = _run_file(("A006", "202607310700", "17.9"))
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [
            f"{api._BASE_URL}/swsmos_20260731060000_opendata.csv.bz2",  # noqa: SLF001
            f"{api._BASE_URL}/swsmos_20260731070000_opendata.csv.bz2",  # noqa: SLF001
        ],
    )
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: (
            File(url=kwargs["url"], content=OSError("503 Service Unavailable"), status=503)
            if "2026073107" in kwargs["url"]
            else File(url=kwargs["url"], content=BytesIO(good), status=200)
        ),
    )

    with pytest.raises(DownloadError, match=r"swsmos_20260731070000_opendata\.csv\.bz2: 503 Service Unavailable"):
        _stub_stations().values()._collect_station_parameter_or_dataset(  # noqa: SLF001
            "A006",
            DwdSwsmosRequest.metadata["hourly"]["data"],
        )


def test_swsmos_names_the_air_temperature_the_dew_point_and_the_road_condition_for_what_the_sheet_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`TL`, `TD` and `RC` arrive as `temperature_air`, `temperature_dew_point` and `road_surface_condition_forecast`.

    DWD's sheet says "Lufttemperatur" and "Taupunkttemperatur" and no height, so the `_2m` they had was ours; the `RC`
    codes (1 dry, 2 moist, 3 snow, ...) are not the BUFR ones of `dwd/road`, where 2 is wet, which keeps
    `road_surface_condition` (GH-3263).
    """
    raw = b"ID;Lat;Lon;YYYYMMDDHHmm;TL;TD;RC\n202607310700\nA006;54.889156;8.908735;202607310800;17.9;12.1;2\n"
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(bz2.compress(raw)), status=200),
    )

    df = _stub_stations().values().all().df

    assert dict(zip(df["parameter"].to_list(), df["value"].to_list(), strict=True)) == {
        "temperature_air": 17.9,
        "temperature_dew_point": 12.1,
        "road_surface_condition_forecast": 2.0,
    }
    assert DwdSwsmosRequest.metadata["hourly"]["data"]["road_surface_condition_forecast"].name_original == "RC"


def test_swsmos_tells_the_readings_the_run_wrote_a_marker_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """A text that is no number in the run file is null with its `raw:` token, and the answer counts it (GH-3555).

    `query()` is overridden here to pin the run, and goes on through the core's walk, which counts the markers of the
    stations it keeps: two `---` of the run are two readings of the warning (under the default options).
    """
    content = _run_file(
        ("A006", "202607310800", "17.9"),
        ("A006", "202607310900", "---"),
        ("A006", "202607311000", "---"),
    )
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [f"{api._BASE_URL}/{_LATEST_FILE}"])  # noqa: SLF001
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(content), status=200),
    )
    begin_response()

    df = _stub_stations().values().all().df

    assert df["value"].to_list() == [17.9]
    warnings = recorded_warnings()
    assert [warning["code"] for warning in warnings] == ["missing-value-marker"]
    assert warnings[0]["message"].startswith("2 readings of the source")


# the cause that `file-skipped` tells when no run could be read is that of the newest candidate (GH-3892)

_NEWEST = "swsmos_20260731080000_opendata.csv.bz2"
_BEFORE = "swsmos_20260731070000_opendata.csv.bz2"
_GONE = None
_UNREADABLE = b"\x42\x5a\x68truncated"


def _skip_causes(
    monkeypatch: pytest.MonkeyPatch,
    listed: list[str],
    bodies: dict[str, bytes | None],
    *,
    issue: dt.datetime | None = None,
) -> list[tuple[bool, SkipCause]]:
    """Read the run of a request that lists `listed` and serves `bodies` (None: a 404), and give what it let go."""
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/{name}" for name in listed],  # noqa: SLF001
    )

    def download(**kwargs: object) -> File:
        url = cast("str", kwargs["url"])
        body = bodies[url.rsplit("/", 1)[-1]]
        if body is None:
            return File(url=url, content=FileNotFoundError("404"), status=404)
        return File(url=url, content=BytesIO(body), status=200)

    monkeypatch.setattr(api, "download_file", download)
    stations = _stub_stations()
    if issue is not None:
        stations.request.issue = issue
    told: list[tuple[bool, SkipCause]] = []
    with collecting(lambda whole_request, cause: told.append((whole_request, cause))):
        df = stations.values()._collect_station_parameter_or_dataset(  # noqa: SLF001
            "A006",
            DwdSwsmosRequest.metadata["hourly"]["data"],
        )
    assert df.is_empty()
    return told


def test_swsmos_tells_a_run_that_is_a_404_as_withdrawn(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run the listing named and the server no longer has is a withdrawn file, which may be back."""
    told = _skip_causes(monkeypatch, [_NEWEST, _BEFORE], {_NEWEST: _GONE, _BEFORE: _GONE})
    assert told == [(True, SkipCause.WITHDRAWN)]


def test_swsmos_tells_a_run_that_would_not_parse_as_unparseable(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unreadable body is no download that failed: it heals only where DWD was still writing it."""
    told = _skip_causes(monkeypatch, [_NEWEST, _BEFORE], {_NEWEST: _UNREADABLE, _BEFORE: _UNREADABLE})
    assert told == [(True, SkipCause.UNPARSEABLE)]


def test_swsmos_tells_a_run_that_arrives_empty_as_an_empty_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """A zero-byte 200 is a run still being written, told as `dwd/poi` and `metno/frost` tell an empty 200."""
    told = _skip_causes(monkeypatch, [_NEWEST, _BEFORE], {_NEWEST: b"", _BEFORE: b""})
    assert told == [(True, SkipCause.MAINTENANCE)]


def test_swsmos_tells_a_pinned_run_that_would_not_parse_as_unparseable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pinned `issue` has one candidate, and a corrupt one stays so (the entry is held for twelve hours)."""
    told = _skip_causes(monkeypatch, [_NEWEST], {_NEWEST: _UNREADABLE}, issue=dt.datetime(2026, 7, 31, 8, tzinfo=UTC))
    assert told == [(True, SkipCause.UNPARSEABLE)]


@pytest.mark.parametrize(
    ("newest", "before", "cause"),
    [
        pytest.param(_UNREADABLE, _GONE, SkipCause.UNPARSEABLE, id="newest unreadable, the one before gone"),
        pytest.param(_GONE, _UNREADABLE, SkipCause.WITHDRAWN, id="newest gone, the one before unreadable"),
    ],
)
def test_swsmos_tells_the_cause_of_the_newest_run_when_both_fail_differently(
    monkeypatch: pytest.MonkeyPatch, newest: bytes | None, before: bytes | None, cause: SkipCause
) -> None:
    """The run before is a stand-in for the newest: what met the newest is what the next request meets."""
    assert _skip_causes(monkeypatch, [_NEWEST, _BEFORE], {_NEWEST: newest, _BEFORE: before}) == [(True, cause)]


def test_swsmos_tells_nothing_when_the_run_before_serves_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fallback that answers is no file let go, as before: the causes of the runs it passed over are not told."""
    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_a, **_k: [f"{api._BASE_URL}/{n}" for n in (_NEWEST, _BEFORE)],  # noqa: SLF001
    )
    bodies = {_NEWEST: _UNREADABLE, _BEFORE: _run_file(("A006", "202607310800", "17.9"))}
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(bodies[kwargs["url"].rsplit("/", 1)[-1]]), status=200),
    )
    told: list[tuple[bool, SkipCause]] = []
    values = _stub_stations().values()
    with collecting(lambda whole_request, cause: told.append((whole_request, cause))):
        df = values._collect_station_parameter_or_dataset(  # noqa: SLF001
            "A006", DwdSwsmosRequest.metadata["hourly"]["data"]
        )
    assert df.get_column("value").to_list() == [17.9]
    assert told == []


def test_swsmos_tells_a_directory_that_lists_nothing_as_found_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty or missing directory is the cause of an empty listing, which may be filled again."""
    assert _skip_causes(monkeypatch, [], {}) == [(True, SkipCause.EMPTY_DIRECTORY)]


def test_swsmos_tells_a_directory_that_lists_no_run_as_a_file_the_reader_cannot_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Files and no run is a restructure, which stays: not a cause that a retry would heal."""
    told = _skip_causes(monkeypatch, ["swsmos_renamed_20260731.csv.bz2", "swsKatalog.csv.bz2"], {})
    assert told == [(True, SkipCause.UNPARSEABLE)]
