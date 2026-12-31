# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The readers that ask for a file per stretch of time ask for none before the record or after now (GH-5309)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace
from io import BytesIO
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.provider.value_stubs import stations_result
from wetterdienst.provider.aemet.observation import AemetObservationRequest
from wetterdienst.provider.aemet.observation import api as aemet_api
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation import api as chmi_api
from wetterdienst.provider.dmi.observation import DmiObservationRequest
from wetterdienst.provider.dmi.observation import api as dmi_api
from wetterdienst.provider.eccc.observation import EcccObservationRequest
from wetterdienst.provider.eccc.observation import api as eccc_api
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.geosphere.observation import GeosphereObservationRequest
from wetterdienst.provider.geosphere.observation import api as geosphere_api
from wetterdienst.provider.lhmt.observation import LhmtObservationRequest
from wetterdienst.provider.lhmt.observation import api as lhmt_api
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest
from wetterdienst.provider.metoffice.observation import api as metoffice_api
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest
from wetterdienst.provider.nrcs.snotel import api as nrcs_api
from wetterdienst.settings import Settings
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable

FAR_PAST = "1000-01-01"
FAR_FUTURE = "8999-12-31"
#: the years an address names, by `UTC_YEAR=2020`, a date such as `2020-01-01` or `20200101`, or `-202001.csv`
YEARS = re.compile(r"(?:UTC_YEAR=|datetime=|fechaini/|anioini/|aniofin/|starttime=|start=|end=|/observations/)(\d{4})")


def _request(cls: type, parameters: list, **kwargs: Any) -> Any:  # noqa: ANN401
    auth = {"aemet": "stub", "ceda": ("stub", "stub")}
    settings = Settings(cache_disable=True, auth=auth)
    return cls(parameters=parameters, start=FAR_PAST, end=FAR_FUTURE, settings=settings, **kwargs)


def _downloads(monkeypatch: pytest.MonkeyPatch, module: Any, body: Callable[[str], bytes], status: int = 200) -> list:  # noqa: ANN401
    urls: list[str] = []

    def download_file(*args: str, url: str | None = None, **_: object) -> File:
        urls.append(url or args[0])
        content = BytesIO(body(urls[-1])) if status == 200 else FileNotFoundError(urls[-1])
        return File(url=urls[-1], content=content, status=status)

    monkeypatch.setattr(module, "download_file", download_file)
    return urls


def _years(urls: list[str]) -> set[int]:
    return {int(year) for url in urls for year in YEARS.findall(url)}


def _assert_within(years: set[int], first: int) -> None:
    assert min(years) >= first, years
    # the next year begins within the margin on 31 December
    assert max(years) <= dt.datetime.now(dt.UTC).year + 1, max(years)


def test_fmi_asks_for_no_window_outside_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window of thousands of years is the windows of the record."""
    body = b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"></wfs:FeatureCollection>'
    urls = _downloads(monkeypatch, fmi_api, lambda _: body)
    monkeypatch.setattr(fmi_api, "_AGAIN_AFTER_SECONDS", 0.0)
    request = _request(FmiObservationRequest, [("daily", "data")])

    stations_result(request, "daily", "data", "100971").values().all()

    _assert_within(_years(urls), 1800)


def test_lhmt_asks_for_no_day_outside_the_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file a day, and none of the days before the archive began."""
    urls = _downloads(monkeypatch, lhmt_api, lambda _: b"", status=404)
    request = _request(LhmtObservationRequest, [("hourly", "data")])

    stations_result(request, "hourly", "data", "vilniaus-ams").values().all()

    _assert_within(_years(urls), 2012)
    assert len(urls) < 366 * (dt.datetime.now(dt.UTC).year - 2010)


def test_eccc_asks_from_the_first_row_of_the_station_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dates of the station list are no bound, so the first row is asked for once."""

    def body(url: str) -> bytes:
        row = b'{"properties": {"LOCAL_DATE": "1990-01-01 00:00:00"}}' if "sortby" in url else b""
        return b'{"features": [' + row + b"]}"

    urls = _downloads(monkeypatch, eccc_api, body)
    request = _request(EcccObservationRequest, [("daily", "data")])

    stations_result(request, "daily", "data", "1731").values().all()

    _assert_within(_years(urls), 1990)
    assert sum("sortby" in url for url in urls) == 1


@pytest.mark.parametrize("parameters", [[("daily", "data")], [("monthly", "data")]])
def test_aemet_asks_for_no_chunk_outside_the_record(monkeypatch: pytest.MonkeyPatch, parameters: list) -> None:
    """Both endpoints cut the window into chunks."""
    urls: list[str] = []
    monkeypatch.setattr(aemet_api, "_fetch_datos", lambda url, *_, **__: urls.append(url) or b"[]")
    request = _request(AemetObservationRequest, parameters)

    stations_result(request, parameters[0][0], "data", "3195").values().all()

    _assert_within(_years(urls), 1850)


def test_nrcs_asks_for_no_chunk_outside_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """The daily values are asked for by stretches of years."""
    asked: list[str] = []

    def download(_self: object, _station_id: str, *, begin: str, end: str, **_: object) -> None:
        asked.extend((begin, end))

    monkeypatch.setattr(nrcs_api.NrcsSnotelValues, "_download", download)
    request = _request(NrcsSnotelRequest, [("daily", "temperature_air")])

    stations_result(request, "daily", "temperature_air", "713").values().all()

    _assert_within({int(bound[:4]) for bound in asked}, 1930)


def test_geosphere_asks_for_no_slice_outside_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """The window is cut into slices by the data points each may hold."""
    values = b'"rr": {"data": [0.3]}, "rr_flag": {"data": [20]}'
    body = (
        b'{"timestamps": ["2024-01-08T00:00+00:00"], "features": [{"properties": {"parameters": {' + values + b"}}}]}"
    )
    urls = _downloads(monkeypatch, geosphere_api, lambda _: body)
    request = _request(GeosphereObservationRequest, [("daily", "data", "precipitation_amount")])

    stations_result(request, "daily", "data", "5904").values().all()

    # one day is added on each side of the window
    _assert_within(_years(urls), 1773)


def test_metoffice_asks_for_no_year_outside_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file a year."""
    urls: list[str] = []
    cls = metoffice_api.MetOfficeObservationValues
    monkeypatch.setattr(cls, "_token", lambda *_: "token")
    monkeypatch.setattr(cls, "_station_slug_and_county", lambda *_, **__: ("foula", "shetland"))
    monkeypatch.setattr(cls, "_download", lambda _self, url, *_, **__: urls.append(url))
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_, **__: "202507")
    request = _request(MetOfficeObservationRequest, [("daily", "rain")])

    stations_result(request, "daily", "rain", "00001").values().all()

    years = {int(url.split("?")[0].rsplit("_", 1)[1].removesuffix(".csv")) for url in urls if "qcv-" in url}
    _assert_within(years, 1850)


def test_chmi_asks_for_no_month_before_the_month_files_began(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station list dates the whole archive, older than the month files."""
    urls = _downloads(monkeypatch, chmi_api, lambda _: b"", status=404)
    request = _request(ChmiObservationRequest, [("hourly", "data", "precipitation_amount")])

    stations_result(request, "hourly", "data", "0-20000-0-11406").values().all()

    years = {int(url.rsplit("-", 1)[1][:4]) for url in urls if url.endswith(".csv") and "/data/" in url}
    _assert_within(years, 2018)


def test_dmi_asks_for_no_window_outside_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """The long ranges of DMI are read window by window."""
    urls = _downloads(monkeypatch, dmi_api, lambda _: b'{"type": "FeatureCollection", "features": []}')
    request = _request(DmiObservationRequest, [("daily", "data")])

    stations_result(request, "daily", "data", "06180").values().all()

    years = {int(year) for url in urls for year in re.findall(r"datetime=(\d{4})", url)}
    _assert_within(years, 1849)


def test_metoffice_reads_the_year_before_the_first_day_of_a_climatological_year(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 09-09Z day of 1 January begins in the file of the year before, which the cut keeps."""
    urls: list[str] = []
    cls = metoffice_api.MetOfficeObservationValues
    monkeypatch.setattr(cls, "_token", lambda *_: "token")
    monkeypatch.setattr(cls, "_station_slug_and_county", lambda *_, **__: ("foula", "shetland"))
    monkeypatch.setattr(cls, "_download", lambda _self, url, *_, **__: urls.append(url))
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_, **__: "202507")
    settings = Settings(cache_disable=True, auth={"ceda": ("stub", "stub")})
    request = MetOfficeObservationRequest(
        parameters=[("daily", "temperature")], start="2000-01-01", end="2000-01-03", settings=settings
    )

    stations_result(request, "daily", "temperature", "00001").values().all()

    years = {int(url.split("?")[0].rsplit("_", 1)[1].removesuffix(".csv")) for url in urls if "qcv-" in url}
    assert years == {1999, 2000}


@pytest.mark.parametrize(
    ("window", "listed", "expected"),
    [
        # ten years before the station's first are read, and nothing past now
        (("1000-01-01", "8999-12-31"), dt.datetime(1990, 6, 1, tzinfo=dt.UTC), (1980, None)),
        (("2020-03-01", "2020-04-01"), dt.datetime(1990, 6, 1, tzinfo=dt.UTC), (2020, 2020)),
        (("1000-01-01", "2020-04-01"), None, (1900, 2020)),
        (("1000-01-01", "1500-01-01"), None, None),
        (("8000-01-01", "8999-01-01"), None, None),
    ],
)
def test_the_window_that_is_read(window: tuple, listed: dt.datetime | None, expected: tuple | None) -> None:
    """What is read of a window, by the start the station list gives."""
    request = FmiObservationRequest(parameters=[("daily", "data")], start=window[0], end=window[1])
    result = stations_result(request, "daily", "data", "1")
    df = result.df.with_columns(pl.lit(listed, dtype=pl.Datetime(time_zone="UTC")).alias("start_timestamp"))
    result = replace(result, df=df)

    read = result.values()._read_window("1", result.start, result.end, first_year=1900)  # noqa: SLF001

    if expected is None:
        assert read is None
        return
    assert read[0].year == expected[0]
    if expected[1] is None:
        assert read[1] <= dt.datetime.now(dt.UTC) + dt.timedelta(hours=15)
        assert read[1] >= dt.datetime.now(dt.UTC) + dt.timedelta(hours=13)
    else:
        assert read[1] == result.end


def test_a_dataset_without_a_start_is_not_dated_by_another_of_the_station() -> None:
    """A station has a row per dataset in the list."""
    request = FmiObservationRequest(parameters=[("daily", "data")], start="1950-01-01", end="2005-01-01")
    result = stations_result(request, "daily", "data", "1")
    start = pl.Series("start_timestamp", [dt.datetime(2000, 1, 1, tzinfo=dt.UTC), None])
    result = replace(result, df=pl.concat([result.df, result.df]).with_columns(start))

    read = result.values()._read_window("1", result.start, result.end, first_year=1900)  # noqa: SLF001

    assert read[0].year == 1950
