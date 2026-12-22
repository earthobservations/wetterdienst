# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
# ruff: noqa: PT012
"""Each provider that parses one body after another names the file that fails after its read (GH-4957).

The downloads of the provider are answered by a local server through a real cache; the second of two files is one that
polars reads and that fails a step later, and only its copy is to be gone.
"""

from __future__ import annotations

import io
import json
import pickle
import zipfile
from copy import deepcopy
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self

import polars as pl
import pytest

from tests.nginx_stub import serving
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.eumetnet.opera import sites as opera_sites
from wetterdienst.provider.imgw.hydrology import api as hydrology_api
from wetterdienst.provider.imgw.meteorology import api as meteorology_api
from wetterdienst.provider.knmi.observation import stations as knmi_stations
from wetterdienst.provider.meteoswiss.observation import api as meteoswiss_api
from wetterdienst.provider.metoffice.observation import api as metoffice_api
from wetterdienst.provider.metoffice.observation import fileindex as metoffice_fileindex
from wetterdienst.provider.nws.observation import api as nws_api
from wetterdienst.settings import Settings
from wetterdienst.util import limits, network
from wetterdienst.util.network import cached_copy_is_held, download_file, dropping_unreadable_downloads
from wetterdienst.util.polars_util import read_csv_without_header

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path
    from types import ModuleType


@pytest.fixture(autouse=True)
def _fresh_state() -> Iterator[None]:
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()
    yield
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()


class _Portal:
    """Answer the downloads of a provider with the bodies `answer` gives for their urls, through a real cache."""

    def __init__(self, tmp_path: Path, answer: Callable[[str], bytes]) -> None:
        self.answer = answer
        self.settings = Settings(cache_dir=str(tmp_path / "cache"))
        self.served: dict[str, tuple[str, CacheExpiry]] = {}
        self.context = serving()

    def __enter__(self) -> Self:
        self.server = self.context.__enter__()
        return self

    def __exit__(self, *args: object) -> None:
        self.context.__exit__(*args)

    def download(self, url: str, cache_dir: Path, ttl: CacheExpiry, **_: Any) -> network.File:  # noqa: ANN401
        path = self.served[url][0] if url in self.served else f"/file{len(self.served)}"
        self.served[url] = (path, ttl)
        self.server.files.add(path)
        self.server.contents[path] = self.answer(url)
        return download_file(f"{self.server.base}{path}", cache_dir=cache_dir, ttl=ttl)

    def held(self) -> list[bool]:
        return [
            cached_copy_is_held(f"{self.server.base}{path}", self.settings.cache_dir, ttl)
            for path, ttl in self.served.values()
        ]


def _values(cls: type, settings: Settings, **attributes: object) -> Any:  # noqa: ANN401
    values = object.__new__(cls)
    values._sr = SimpleNamespace(request=SimpleNamespace(settings=settings), start=None, end=None)
    for name, value in attributes.items():
        setattr(values, name, value)
    return values


def _dataset(resolution: Resolution, name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name, resolution=SimpleNamespace(value=resolution, name_original="d"))


def test_meteoswiss_a_page_read_as_a_table_is_dropped_and_the_answer_stays(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Beside a good file a page gives no rows and no error: the copy is dropped where the column is missed."""
    names = ["ogd-smn_ber_d_historical.csv", "ogd-smn_ber_d_recent.csv"]
    item = {"assets": {name: {"href": f"https://data.geo.admin.ch/{name}"} for name in names}}

    def answer(url: str) -> bytes:
        if url.endswith(names[1]):
            return b"<html>\n<body>\nService unavailable\n</body>\n</html>\n"
        if url.endswith(names[0]):
            return b"station_abbr;reference_timestamp;tre200d0\nBER;01.01.2020 00:00;1.5\n"
        return json.dumps(item).encode()

    with _Portal(tmp_path, answer) as portal:
        monkeypatch.setattr(meteoswiss_api, "download_file", portal.download)
        values = _values(meteoswiss_api.MeteoswissObservationValues, portal.settings)
        values._note_files_with_rows = lambda df, _: df  # noqa: SLF001
        with dropping_unreadable_downloads():
            df = values._collect_station_parameter_or_dataset("BER", _dataset(Resolution.DAILY, "data"))  # noqa: SLF001
        assert df.filter(pl.col("parameter") == "tre200d0", pl.col("value") == "1.5").height == 1
        assert portal.held() == [True, True, False]


def test_nws_a_page_whose_time_is_none_is_the_one_dropped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The second page is read and its time is no time."""

    def page(stamp: str, following: str | None) -> bytes:
        properties = {"station": "KBOS", "timestamp": stamp}
        return json.dumps({"pagination": {"next": following}, "features": [{"properties": properties}]}).encode()

    def answer(url: str) -> bytes:
        if url.endswith("first"):
            return page("2025-01-02T00:00:00+00:00", "second")
        return page("no time", None)

    monkeypatch.setattr(nws_api, "_PAGE_SIZE", 1)
    with _Portal(tmp_path, answer) as portal:
        monkeypatch.setattr(nws_api, "download_file", portal.download)
        values = _values(nws_api.NwsObservationValues, portal.settings)
        values._build_url = lambda _: "first"  # noqa: SLF001
        values._next_page = lambda url, _: url  # noqa: SLF001
        with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
            values._collect_station_parameter_or_dataset("KBOS", _dataset(Resolution.HOURLY, "data"))  # noqa: SLF001
        assert portal.held() == [True, False]


def _zip(name: str, content: bytes) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        archive.writestr(name, content)
    return body.getvalue()


@pytest.mark.parametrize(
    ("module", "cls"),
    [
        (hydrology_api, hydrology_api.ImgwHydrologyValues),
        (meteorology_api, meteorology_api.ImgwMeteorologyValues),
    ],
    ids=["hydrology", "meteorology"],
)
def test_imgw_an_archive_with_a_table_of_too_few_columns_is_the_one_dropped(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    module: ModuleType,
    cls: type,
) -> None:
    """The table is read and the columns are missed afterwards; the archive before it gives no rows and stays."""
    schema = {"column_1": "station_id", "column_2": "year", "column_3": "value"}
    if cls is hydrology_api.ImgwHydrologyValues:
        schema = {"column_1": "station_id", "column_2": "year", "column_3": "month"}

    def answer(url: str) -> bytes:
        rows = b"y,2020,1\n" if url == "one" else b"<html>\n"
        return _zip("data.csv", rows)

    with _Portal(tmp_path, answer) as portal:
        monkeypatch.setattr(
            module,
            "download_archives",
            lambda _, settings: [
                portal.download(url, settings.cache_dir, CacheExpiry.METAINDEX) for url in ("one", "two")
            ],
        )
        values = _values(cls, portal.settings)
        values._get_archives = lambda *_: {}  # noqa: SLF001
        values._file_schema = {Resolution.DAILY: {"data": {r"data\.csv": schema}}}  # noqa: SLF001
        if cls is meteorology_api.ImgwMeteorologyValues:
            monkeypatch.setattr(cls, "_parse_csv", staticmethod(_parse_first_columns))
        with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
            values._collect_station_parameter_or_dataset("x", _dataset(Resolution.DAILY, "data"))  # noqa: SLF001
        assert portal.held() == [True, False]


def _parse_first_columns(file: bytes, **_: object) -> pl.DataFrame:
    """Read a table and take three columns of it, as `_parse_csv` does with the columns of its schema."""
    df = read_csv_without_header(file, infer_schema_length=0)
    df.select("column_1", "column_2", "column_3")
    return pl.DataFrame()


def test_metoffice_a_year_whose_time_is_none_is_the_one_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The second year is read and its time is no time."""

    def answer(url: str) -> bytes:
        stamp = "no time" if "2021" in url else "2020-01-01 00:00:00"
        return f"Conventions,G,BADC-CSV\ndata\nob_date,prcp_amt,prcp_amt_q\n{stamp},1.0,0\nend data\n".encode()

    with _Portal(tmp_path, answer) as portal:
        monkeypatch.setattr(metoffice_api, "download_file", portal.download)
        monkeypatch.setattr(metoffice_api, "_station_path_url", lambda *_, year, **__: f"year-{year}")
        values = _values(metoffice_api.MetOfficeObservationValues, portal.settings)

        def collect(year: int) -> None:
            values._collect_year(  # noqa: SLF001
                "uk-daily-rain-obs",
                "202507",
                "county",
                "1",
                "slug",
                year=year,
                config={"time_column": "ob_date", "period_count_column": None},
                columns=["prcp_amt"],
                granularity="1d",
                settings=portal.settings,
                token=None,
            )

        with pytest.raises(pl.exceptions.PolarsError), dropping_unreadable_downloads():
            collect(2020)
            collect(2021)
        assert portal.held() == [True, False]


def test_metoffice_a_release_listing_that_is_none_is_dropped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The listing is read as no release, and is not kept for that."""
    with _Portal(tmp_path, lambda _: b"<html>Service unavailable</html>") as portal:
        monkeypatch.setattr(metoffice_fileindex, "download_file", portal.download)
        assert metoffice_fileindex.latest_release_version(portal.settings, "token") is None
        assert portal.held() == [False]


@pytest.mark.parametrize(
    ("catalogue", "raises"),
    [(b"data\nfoo,bar\n1,2\nend data\n", True), (b"<html>Service unavailable</html>", False)],
    ids=["columns", "page"],
)
def test_metoffice_a_station_catalogue_that_is_none_is_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, catalogue: bytes, *, raises: bool
) -> None:
    """The release listing is read first, so the catalogue is the second body; a page gives no station and no error."""
    listing = json.dumps({"items": [{"name": "00README_catalogue_and_licence.txt"}]}).encode()
    with _Portal(tmp_path, lambda url: listing if url == "listing" else catalogue) as portal:
        monkeypatch.setattr(metoffice_api, "download_file", portal.download)
        monkeypatch.setattr(metoffice_api, "_station_metadata_url", lambda *_: "catalogue")
        monkeypatch.setattr(metoffice_api, "get_ceda_token", lambda _: "token")

        def version(settings: Settings, _: str) -> str:
            portal.download("listing", settings.cache_dir, CacheExpiry.METAINDEX).content.read()  # ty: ignore[unresolved-attribute]
            return "202507"

        monkeypatch.setattr(metoffice_api, "latest_release_version", version)
        request = metoffice_api.MetOfficeObservationRequest(parameters=[("daily", "rain")], settings=portal.settings)
        if raises:
            with pytest.raises(pl.exceptions.PolarsError):
                request.all()
        else:
            assert request.all().df.is_empty()
        assert portal.held() == [True, False]


def test_knmi_an_answer_that_is_no_coverage_is_dropped(tmp_path: Path) -> None:
    """The station ends are read as unknown, and the answer is not kept for that."""
    with _Portal(tmp_path, lambda _: b"<html>Service unavailable</html>") as portal:
        file = portal.download("ends", portal.settings.cache_dir, CacheExpiry.METAINDEX)
        assert knmi_stations._last_stamps(file, "ends") == {}  # noqa: SLF001
        assert portal.held() == [False]


def test_opera_a_list_of_sites_that_is_none_is_dropped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The list of radar sites is read outside any request."""
    with _Portal(tmp_path, lambda _: b"<html>Service unavailable</html>") as portal:
        monkeypatch.setattr(opera_sites, "download_file", portal.download)
        monkeypatch.setattr(opera_sites, "Settings", lambda: portal.settings)
        sites = object.__new__(opera_sites.OperaRadarSitesGenerator)
        with pytest.raises(json.JSONDecodeError):
            sites.get_opera_radar_sites()
        assert portal.held() == [False]


@pytest.mark.parametrize("copy", [deepcopy, lambda body: pickle.loads(pickle.dumps(body))], ids=["deepcopy", "pickle"])  # noqa: S301
def test_a_copy_of_a_body_is_its_bytes_alone(tmp_path: Path, copy: Callable[[Any], Any]) -> None:
    """The client's settings, credentials among them, do not leave with a `RadarResult.data` that is sent on."""
    with _Portal(tmp_path, lambda _: b"abc") as portal:
        path = "/file"
        portal.server.files.add(path)
        portal.server.contents[path] = b"abc"
        url = f"{portal.server.base}{path}"
        kwargs = {"headers": {"Authorization": "Bearer secret-token"}}
        with dropping_unreadable_downloads():
            body = download_file(url, portal.settings.cache_dir, CacheExpiry.FIVE_MINUTES, client_kwargs=kwargs).content
            assert isinstance(body, io.BytesIO)
            body.seek(1)
            copied = copy(body)
            assert network._READ.get().last is None  # noqa: SLF001
    assert type(copied) is io.BytesIO
    assert copied.tell() == 1
    assert copied.getvalue() == b"abc"
    assert b"secret-token" not in pickle.dumps(body)
