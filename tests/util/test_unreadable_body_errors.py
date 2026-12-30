# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A body that cannot be unpacked or is not what its name says is the source that failed (GH-5315)."""

from __future__ import annotations

import bz2
import datetime as dt
import gzip
import pickle
import tarfile
import zipfile
import zlib
from io import BytesIO
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.provider.value_stubs import stations_result
from wetterdienst.exceptions import DownloadError, ProductFileNotFoundError, UpstreamError
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.dwd.derived import api as derived_api
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.mosmix import api as mosmix_api
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api
from wetterdienst.provider.dwd.observation import download as observation_download
from wetterdienst.provider.dwd.road import DwdRoadRequest
from wetterdienst.provider.dwd.road import api as road_api
from wetterdienst.settings import Settings
from wetterdienst.ui.core import failure_status
from wetterdienst.util.archive import bunzip2
from wetterdienst.util.network import File, dropping_unreadable_downloads, naming_unreadable_download

if TYPE_CHECKING:
    from collections.abc import Callable

URL = "https://example.invalid/produkt.zip"
HTML = b"<!DOCTYPE html><html><body>Service temporarily unavailable</body></html>"


def _zip(*members: str) -> bytes:
    body = BytesIO()
    with zipfile.ZipFile(body, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in members:
            archive.writestr(name, b"STATIONS_ID;MESS_DATUM;eor\n" * 20)
    return body.getvalue()


def _damaged_zip() -> bytes:
    body = bytearray(_zip("produkt_x.txt"))
    start = 30 + len("produkt_x.txt")
    body[start : start + 10] = b"\xff" * 10
    return bytes(body)


@pytest.mark.parametrize(
    ("read", "original"),
    [
        (lambda: zipfile.ZipFile(BytesIO(HTML)), zipfile.BadZipFile),
        (lambda: zipfile.ZipFile(BytesIO(_damaged_zip())).read("produkt_x.txt"), zlib.error),
        (lambda: tarfile.open(fileobj=BytesIO(HTML), mode="r:"), tarfile.ReadError),  # noqa: SIM115
        (lambda: gzip.decompress(HTML), gzip.BadGzipFile),
        (lambda: gzip.decompress(gzip.compress(HTML)[:-12]), EOFError),
        (lambda: bz2.decompress(HTML), OSError),
    ],
    ids=["zip", "deflate", "tar", "gzip", "cut", "bz2"],
)
def test_a_body_that_does_not_unpack_is_a_download_error_and_what_it_was(
    read: Callable[[], object], original: type[Exception]
) -> None:
    """Each way a body fails to unpack goes on as a `DownloadError` that is still the class it was."""
    with pytest.raises(DownloadError) as caught, dropping_unreadable_downloads():
        read()
    assert isinstance(caught.value, original)
    assert isinstance(caught.value.__cause__, original)
    assert failure_status(caught.value) == 502
    assert str(caught.value).startswith("Failed to download")
    again = pickle.loads(pickle.dumps(caught.value))  # noqa: S301
    assert type(again) is type(caught.value)
    assert str(again) == str(caught.value)


@pytest.mark.parametrize("error", [ValueError("x"), KeyError("x"), OSError(28, "no space"), FileNotFoundError("x")])
def test_any_other_failure_goes_on_as_it_was(error: Exception) -> None:
    """A failure that is not of unpacking is not the source's."""
    with pytest.raises(type(error)) as caught, dropping_unreadable_downloads():
        raise error
    assert caught.value is error


def test_a_parse_named_outside_a_read_is_a_download_error_of_its_file() -> None:
    """`dwd/radar` names its files without a read round it."""
    file = File(url=URL, content=BytesIO(HTML), status=200)
    with pytest.raises(DownloadError, match=r"produkt\.zip"), naming_unreadable_download(file):
        gzip.decompress(HTML)


def test_a_parse_named_inside_a_read_keeps_its_class_for_the_reader() -> None:
    """A reader may catch what it raised; the read that goes on to fail with it raises it as a `DownloadError`."""
    file = File(url=URL, content=BytesIO(HTML), status=200)
    seen: list[type] = []

    def read() -> None:
        try:
            with naming_unreadable_download(file):
                gzip.decompress(HTML)
        except gzip.BadGzipFile as error:
            seen.append(type(error))
            raise

    with pytest.raises(DownloadError, match=r"produkt\.zip"), dropping_unreadable_downloads():
        read()
    assert seen == [gzip.BadGzipFile]


@pytest.mark.parametrize("cache_disable", [False, True])
@pytest.mark.parametrize(
    ("body", "raised"),
    [
        (b"", zipfile.BadZipFile),
        (HTML, zipfile.BadZipFile),
        (_zip("produkt_x.txt")[:40], zipfile.BadZipFile),
        (_damaged_zip(), zlib.error),
        (_zip("readme.txt"), ProductFileNotFoundError),
    ],
    ids=["empty", "html", "cut", "damaged", "no product file"],
)
def test_observation_values_of_a_broken_zip_are_the_source_that_failed(
    monkeypatch: pytest.MonkeyPatch, body: bytes, raised: type[Exception], *, cache_disable: bool
) -> None:
    """Cached or not."""
    monkeypatch.setattr(
        observation_api, "create_file_list_for_climate_observations", lambda *_a, **_k: pl.Series([URL])
    )
    monkeypatch.setattr(
        observation_download,
        "download_files",
        lambda *_a, **_k: [File(url=URL, content=BytesIO(body), status=200)],
    )
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary")], periods="recent", settings=Settings(cache_disable=cache_disable)
    )
    with pytest.raises(UpstreamError) as caught:
        stations_result(request, "daily", "climate_summary", "00044").values().all()
    assert isinstance(caught.value, raised)
    assert failure_status(caught.value) == 502


@pytest.mark.parametrize("body", [b"", HTML], ids=["empty", "html"])
def test_a_monthly_csv_of_derived_that_is_no_data_is_the_source_that_failed(
    monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    """An empty body or a page is not a month without data."""
    monkeypatch.setattr(
        derived_api.DwdDerivedValues,
        "_filter_date_range_for_period",
        lambda *_a, **_k: [dt.datetime(2025, 1, 1, tzinfo=dt.UTC)],
    )
    monkeypatch.setattr(
        derived_api, "download_file", lambda **kwargs: File(url=kwargs["url"], content=BytesIO(body), status=200)
    )
    request = derived_api.DwdDerivedRequest(
        parameters=[("monthly", "heating_degreedays")],
        periods="recent",
        start=dt.datetime(2025, 1, 1, tzinfo=dt.UTC),
        end=dt.datetime(2025, 1, 31, tzinfo=dt.UTC),
        settings=Settings(cache_disable=True),
    )
    with pytest.raises(DownloadError):
        stations_result(request, "monthly", "heating_degreedays", "00044").values().all()


def test_a_mosmix_archive_that_holds_no_file_is_the_source_that_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """It was an `IndexError`."""
    empty = BytesIO()
    zipfile.ZipFile(empty, "w").close()
    monkeypatch.setattr(mosmix_api.DwdMosmixValues, "get_url_for_date", lambda *_a, **_k: URL)
    monkeypatch.setattr(mosmix_api.KMLReader, "download", lambda *_a: BytesIO(empty.getvalue()))
    request = DwdMosmixRequest(parameters=[("hourly", "small")], settings=Settings(cache_disable=True))
    with pytest.raises(ProductFileNotFoundError):
        stations_result(request, "hourly", "small", "01001").values().all()


class GribInternalError(Exception):
    """Stand in for ecCodes' base class, told by its name."""


class PrematureEndOfFileError(GribInternalError):
    """Stand in for the one a cut file raises."""


class DecodingError(GribInternalError):
    """Stand in for the one of a table that ecCodes does not have."""


def _road(monkeypatch: pytest.MonkeyPatch, *bodies: bytes) -> pl.DataFrame:
    urls = [f"https://example.invalid/{n}.bin" for n in range(len(bodies))]
    timestamps = [dt.datetime(2025, 1, 2, tzinfo=dt.UTC)] * len(bodies)
    monkeypatch.setattr(road_api, "require_bufr", lambda *_a: None)
    monkeypatch.setattr(
        road_api.DwdRoadValues,
        "_create_file_index_for_dwd_road_weather_station",
        lambda *_a: pl.DataFrame({"filename": urls, "timestamp": timestamps}),
    )
    monkeypatch.setattr(
        road_api,
        "download_files",
        lambda **_k: [File(url=url, content=BytesIO(body), status=200) for url, body in zip(urls, bodies, strict=True)],
    )

    def parse(file: File, _parameters: list) -> pl.DataFrame:
        if file.content.getvalue().endswith(b"cut"):
            raise PrematureEndOfFileError
        if file.content.getvalue().endswith(b"tables"):
            raise DecodingError
        return pl.DataFrame({"url": [file.url]})

    monkeypatch.setattr(road_api.DwdRoadValues, "_DwdRoadValues__parse_dwd_road_weather_data", staticmethod(parse))
    request = DwdRoadRequest(
        parameters=[("15_minutes", "data")],
        start=dt.datetime(2025, 1, 1, tzinfo=dt.UTC),
        end=dt.datetime(2025, 1, 3, tzinfo=dt.UTC),
        settings=Settings(cache_disable=True),
    )
    values = StationsResult(
        request=request, df=pl.DataFrame(), _df_all=pl.DataFrame(), _stations_filter=StationsFilter.BY_STATION_ID
    ).values()
    return values._DwdRoadValues__collect_data_by_station_group(  # noqa: SLF001
        road_api.DwdRoadStationGroup.DD, []
    )


@pytest.mark.parametrize(
    "body",
    [b"", HTML * 5, HTML, bz2.compress(bytes(range(256))), b"BUFR" + bytes(200) + b"cut"],
    ids=["empty", "html", "short page", "packed", "cut"],
)
def test_a_road_file_that_is_no_bufr_file_is_not_no_data(monkeypatch: pytest.MonkeyPatch, body: bytes) -> None:
    """Where no file of a group can be read."""
    with pytest.raises(DownloadError, match="no readable BUFR file"):
        _road(monkeypatch, body)


def test_road_files_that_hold_reports_are_read_beside_a_broken_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """The broken one is left out."""
    df = _road(monkeypatch, HTML * 5, b"BUFR" + bytes(200), b"empty report")
    assert df.get_column("url").to_list() == ["https://example.invalid/1.bin"]


def test_a_cut_road_file_does_not_take_the_others_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The decode of the cut one fails alone."""
    df = _road(monkeypatch, b"BUFR" + bytes(200) + b"cut", b"BUFR" + bytes(200))
    assert df.get_column("url").to_list() == ["https://example.invalid/1.bin"]


def test_an_error_of_eccodes_that_is_not_of_the_file_stays_what_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """A table it does not have is the installation's, and drops nothing as if the file were broken."""
    with pytest.raises(DecodingError):
        _road(monkeypatch, b"BUFR" + bytes(200) + b"tables")


def test_a_cut_bz2_stream_is_the_source_that_failed_and_a_value_error() -> None:
    """`dwd/swsmos` catches the `ValueError` of a cut one."""
    with pytest.raises(DownloadError) as caught, dropping_unreadable_downloads():
        bunzip2(bz2.compress(bytes(1000))[:-8], url=URL)
    assert isinstance(caught.value, ValueError)


def test_an_os_error_that_is_not_of_bz2_stays_what_it_is() -> None:
    """A shared library that does not load raises an `OSError` without a number too."""
    error = OSError("cannot open shared object file")
    with pytest.raises(OSError, match="shared object") as caught, dropping_unreadable_downloads():
        raise error
    assert caught.value is error
