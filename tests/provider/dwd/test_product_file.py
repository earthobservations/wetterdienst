# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A data file of DWD that is none raises a `DownloadError`, and its copy is not kept (GH-5363)."""

from __future__ import annotations

import datetime as dt
import gzip
import io
import threading
import time
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.provider.value_stubs import stations_result
from tests.util.test_network_conditional import _Server
from wetterdienst import Period, Settings
from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.dwd.derived import DwdDerivedRequest
from wetterdienst.provider.dwd.derived import api as derived_api
from wetterdienst.provider.dwd.derived import download as derived_download
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api
from wetterdienst.provider.dwd.observation import download as observation_download
from wetterdienst.provider.dwd.phenology import DwdPhenologyRequest
from wetterdienst.provider.dwd.phenology import api as phenology_api
from wetterdienst.provider.dwd.product_file import check_header
from wetterdienst.util import network
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

HTML = b'<!DOCTYPE html>\n<html lang="en">\n<body>Service unavailable; try again</body>\n</html>\n'


@pytest.fixture
def dropped(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Tell which copies of the cache are dropped, without a cache."""
    urls: list[str] = []

    def drop(copy: network._Copy, _error: Exception) -> bool:
        urls.append(copy.url)
        return True

    monkeypatch.setattr(network, "_drop_copy", drop)
    return urls


def _served(url: str, body: bytes) -> File:
    """Give a download whose copy the cache holds, as `download_file` does."""
    copy = network._Copy(url, Path(), CacheExpiry.FIVE_MINUTES, None, cache_disable=False, use_certifi=False)  # noqa: SLF001
    return File(url=url, content=network._ServedBody(body, copy=copy, url=url), status=200)  # noqa: SLF001


def _zip(product: bytes) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        archive.writestr("produkt_x.txt", product)
    return body.getvalue()


def _day(day: int) -> dt.datetime:
    return dt.datetime(2025, 4, day, tzinfo=dt.UTC)


def _observation(monkeypatch: pytest.MonkeyPatch, product: bytes) -> pl.DataFrame:
    url = "https://example.invalid/x_akt.zip"
    monkeypatch.setattr(observation_api, "create_file_list_for_climate_observations", lambda *_, **__: pl.Series([url]))
    monkeypatch.setattr(observation_download, "download_files", lambda **_: [_served(url, _zip(product))])
    request = DwdObservationRequest(
        parameters=[("daily", "climate_summary")],
        periods={Period.RECENT},
        start=_day(9),
        end=_day(10),
        settings=Settings(cache_disable=True),
    )
    return stations_result(request, "daily", "climate_summary", "00044").values().all().df


def _derived(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    body: bytes,
    dataset: tuple[str, str],
    station_id: str,
) -> pl.DataFrame:
    monkeypatch.setattr(derived_api, "create_file_list_for_climate_derived", lambda *_, **__: pl.Series([url]))
    monkeypatch.setattr(derived_download, "download_files", lambda **_: [_served(url, body)])
    request = DwdDerivedRequest(
        parameters=[dataset],
        periods={Period.RECENT},
        start=_day(9),
        end=_day(10),
        settings=Settings(cache_disable=True),
    )
    return stations_result(request, *dataset, station_id).values().all().df


def _radiation(monkeypatch: pytest.MonkeyPatch, product: bytes) -> pl.DataFrame:
    url = "https://example.invalid/x_akt.zip"
    return _derived(monkeypatch, url, _zip(product), ("hourly", "radiation_global"), "18001")


def _soil(monkeypatch: pytest.MonkeyPatch, product: bytes) -> pl.DataFrame:
    url = "https://example.invalid/derived_germany_soil_daily_recent_v2_1001.txt.gz"
    return _derived(monkeypatch, url, gzip.compress(product), ("daily", "soil"), "01001")


def _phenology(monkeypatch: pytest.MonkeyPatch, product: bytes) -> pl.DataFrame:
    monkeypatch.setattr(phenology_api, "download_file", lambda *, url, **_: _served(url, product))
    monkeypatch.setattr(phenology_api, "_file_url", lambda *_, **__: "https://example.invalid/hazel.txt")
    request = DwdPhenologyRequest(
        parameters=[("annual", "annual_common_hazel")], periods="recent", settings=Settings(cache_disable=True)
    )
    return stations_result(request, "annual", "annual_common_hazel", "07521").values().all().df


def _list_april(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the listing that names the months DWD has a technical file of."""
    monkeypatch.setattr(
        derived_api,
        "list_remote_files_fsspec",
        lambda url, **_: [f"{url.rstrip('/')}/gradtage_deutschland_202504.csv"],
    )


def _technical(monkeypatch: pytest.MonkeyPatch, product: bytes) -> pl.DataFrame:
    _list_april(monkeypatch)
    monkeypatch.setattr(derived_api, "download_file", lambda url, **_: _served(url, product))
    request = DwdDerivedRequest(
        parameters=[("monthly", "heating_degreedays")],
        periods={Period.RECENT},
        start=_day(1),
        end=_day(30),
        settings=Settings(cache_disable=True),
    )
    return stations_result(request, "monthly", "heating_degreedays", "01001").values().all().df


# the reader, the header of its files, and what a file may have above it
READERS = [
    pytest.param(_observation, b"STATIONS_ID;MESS_DATUM;QN_4; TMK;eor", b"", id="observation"),
    pytest.param(_radiation, b"STATIONS_ID;MESS_DATUM;QN_952;FG_DUETT;FG_UN_DUETT;eor", b"", id="radiation"),
    pytest.param(_soil, b"Stationsindex;Datum;TS05;ZFUMI;VPGFAO;eor", b"", id="soil"),
    pytest.param(
        _phenology,
        b"Stations_id; Referenzjahr; Qualitaetsniveau; Objekt_id; Phase_id; Eintrittsdatum; Jultag; eor;",
        b"",
        id="phenology",
    ),
    pytest.param(_technical, b"#ID;Name;Monatsgradtage;Anzahl Heiztage", b"a\nb\nc\n", id="technical"),
]


@pytest.mark.parametrize(("read", "header", "above"), READERS)
@pytest.mark.parametrize(
    "broken",
    [
        pytest.param(lambda _header, _above: b"", id="empty"),
        pytest.param(lambda _header, _above: HTML, id="error page"),
        pytest.param(lambda header, above: above + header[:9], id="header cut short"),
        pytest.param(lambda header, above: above + header, id="header without its line end"),
    ],
)
def test_a_file_that_is_none_raises_and_is_not_kept(
    monkeypatch: pytest.MonkeyPatch,
    dropped: list[str],
    read: Callable[[pytest.MonkeyPatch, bytes], pl.DataFrame],
    header: bytes,
    above: bytes,
    broken: Callable[[bytes, bytes], bytes],
) -> None:
    """The source failed (a 502 of the REST API), and the next request asks it again."""
    with pytest.raises(DownloadError, match="what arrived"):
        read(monkeypatch, broken(header, above))
    assert len(dropped) == 1


@pytest.mark.parametrize(("read", "header", "above"), READERS)
@pytest.mark.parametrize("below", [b"\n", b"\n\n"], ids=["header only", "a blank line below"])
def test_a_file_with_a_header_and_no_rows_is_one_without_readings(
    monkeypatch: pytest.MonkeyPatch,
    dropped: list[str],
    read: Callable[[pytest.MonkeyPatch, bytes], pl.DataFrame],
    header: bytes,
    above: bytes,
    below: bytes,
) -> None:
    """It is a normal answer, and the copy stays."""
    assert read(monkeypatch, above + header + below).is_empty()
    assert dropped == []


def test_a_derived_file_that_is_not_there_is_no_fault(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 404 of a month's file is skipped, as before."""
    _list_april(monkeypatch)
    monkeypatch.setattr(
        derived_api,
        "download_file",
        lambda url, **_: File(url=url, content=FileNotFoundError(url), status=404),
    )
    request = DwdDerivedRequest(
        parameters=[("monthly", "heating_degreedays")],
        periods={Period.RECENT},
        start=_day(1),
        end=_day(30),
        settings=Settings(cache_disable=True),
    )
    assert stations_result(request, "monthly", "heating_degreedays", "01001").values().all().df.is_empty()


@pytest.mark.parametrize(
    "line",
    [
        b"STATIONS_ID;MESS_DATUM\r\n",
        b'"Stations_ID" ; " mess_datum_beginn ";NEW_COLUMN;\n',
        b"  STATIONS_ID;A_COLUMN_OF_ITS_OWN;MESS_DATUM\n1;2;3\n",
        b"\r\n\nSTATIONS_ID;MESS_DATUM\n",
    ],
)
def test_a_header_with_the_columns_needed_passes(line: bytes) -> None:
    """Whatever else it names, and however it pads them."""
    check_header(line, "https://example.invalid/x", {"stations_id"}, {"mess_datum", "mess_datum_beginn"})


@pytest.mark.parametrize(
    "line",
    [b"STATIONS_ID;QN\n", b"MESS_DATUM;QN\n", b"\n\n", b"\nSTATIONS_ID;MESS_DATUM", b"  \nSTATIONS_ID;MESS_DATUM\n"],
)
def test_a_header_without_a_column_needed_is_refused(line: bytes) -> None:
    """Each set of names is needed, in the first line that is not empty."""
    with pytest.raises(DownloadError, match="what arrived is no data file"):
        check_header(line, "https://example.invalid/x", {"stations_id"}, {"mess_datum"})


@pytest.fixture
def server() -> Generator[_Server]:
    """Serve one file with an `ETag` and a date, and answer a request that names them with a 304."""
    instance = _Server()
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


@pytest.mark.parametrize(
    ("dataset", "station_id", "broken", "good"),
    [
        pytest.param(
            ("daily", "climate_summary"),
            "00044",
            _zip(HTML),
            _zip(b"STATIONS_ID;MESS_DATUM;QN_4; TMK;eor\n"),
            id="observation",
        ),
        pytest.param(
            ("daily", "soil"),
            "01001",
            gzip.compress(HTML),
            gzip.compress(b"Stationsindex;Datum;TS05;ZFUMI;VPGFAO;eor\n"),
            id="derived",
        ),
        pytest.param(
            ("annual", "annual_common_hazel"),
            "07521",
            HTML,
            b"Stations_id; Referenzjahr; Qualitaetsniveau; Objekt_id; Phase_id; Eintrittsdatum; Jultag; eor;\n",
            id="phenology",
        ),
    ],
)
def test_a_refused_file_is_not_confirmed_by_a_304(
    monkeypatch: pytest.MonkeyPatch,
    server: _Server,
    tmp_path: Path,
    dataset: tuple[str, str],
    station_id: str,
    broken: bytes,
    good: bytes,
) -> None:
    """Neither a copy that was dropped nor one the cooldown keeps is asked about with its `ETag` or date (GH-5365)."""
    url = server.url("/x.txt.gz" if dataset == ("daily", "soil") else "/x.zip")
    real_time, later = time.time, [0.0]
    monkeypatch.setattr(time, "time", lambda: real_time() + later[0])
    monkeypatch.setattr(network, "_unreadable_dropped", {})
    settings = Settings(cache_dir=tmp_path, cache_disable=False)
    if dataset[1] == "climate_summary":
        monkeypatch.setattr(
            observation_api, "create_file_list_for_climate_observations", lambda *_, **__: pl.Series([url])
        )
        request = DwdObservationRequest(parameters=[dataset], periods="recent", settings=settings)
    elif dataset[1] == "soil":
        monkeypatch.setattr(derived_api, "create_file_list_for_climate_derived", lambda *_, **__: pl.Series([url]))
        request = DwdDerivedRequest(parameters=[dataset], periods="recent", settings=settings)
    else:
        monkeypatch.setattr(phenology_api, "_file_url", lambda *_, **__: url)
        request = DwdPhenologyRequest(parameters=[dataset], periods="recent", settings=settings)

    def read() -> pl.DataFrame:
        return stations_result(request, *dataset, station_id).values().all().df

    server.body = broken
    # the first is dropped and so fetched again, the second is kept for the cooldown
    for _ in range(2):
        with pytest.raises(DownloadError, match="what arrived is no data file"):
            read()
    assert server.answered == [200, 200]
    # the same `ETag` and date: a request that names them would be told that the copy is current
    server.body = good
    # past the term of every copy, and short of the age from which none is asked about
    later[0] = 13 * 3600.0
    assert read().is_empty()
    assert server.answered == [200, 200, 200]
    assert not {"if-none-match", "if-modified-since"} & set(server.asked[-1])
