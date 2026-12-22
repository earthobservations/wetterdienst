# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The providers whose read of many files named a good file by the order of the downloads (GH-4957).

`meteofrance/observation` fetches its period buckets through a pool and parses them afterwards, `chmi` reads one
file for each month of an element, and the buckets of a few years ago are kept for good. A real cache and a local
server stand in for the portals; what is held is which copy is gone after a read that fails on one file of many.
"""

from __future__ import annotations

import datetime as dt
import gzip
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.nginx_stub import serving
from tests.provider.value_stubs import stations_result
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation import api as chmi_api
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationRequest
from wetterdienst.provider.meteofrance.observation import api as meteofrance_api
from wetterdienst.provider.smhi.observation import api as smhi_api
from wetterdienst.settings import Settings
from wetterdienst.util import limits, network
from wetterdienst.util.network import cached_copy_is_held, dropping_unreadable_downloads

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from tests.nginx_stub import NginxLike

UTC = dt.UTC


@pytest.fixture(autouse=True)
def _fresh_state() -> Iterator[None]:
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()
    yield
    network._unreadable_dropped.clear()  # noqa: SLF001
    limits.forget()


def _asked(server: NginxLike, path: str) -> int:
    return len([1 for method, asked in server.requests if method == "GET" and asked.split("?")[0] == path])


# meteofrance/observation: the buckets are fetched in a pool, and parsed one after the other


def _bucket(rows: list[dict[str, str]]) -> bytes:
    schema = list(meteofrance_api._CLIMATE_SCHEMAS["daily", "core"])  # noqa: SLF001
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    return gzip.compress("\n".join(lines).encode("utf8"))


def _days(first: int, count: int, year: int) -> list[dict[str, str]]:
    day = {"NUM_POSTE": "07005001", "QDXI": "1", "QFXI": "1"}
    return [
        {**day, "AAAAMMJJ": f"{year}01{first + n:02d}", "TN": "-1.0", "DXI": "250", "FXI": "12.0"} for n in range(count)
    ]


def _meteofrance(
    monkeypatch: pytest.MonkeyPatch, server: NginxLike, tmp_path: Path
) -> tuple[dict[str, str], MeteoFranceObservationRequest, Settings]:
    """Three buckets of a department: two of years ago, kept for good, and the current one, kept for five minutes."""
    titles = {
        "old": "QUOT_departement_07_periode_1950-1999_RR-T-Vent",
        "middle": "QUOT_departement_07_periode_2000-2019_RR-T-Vent",
        "current": f"QUOT_departement_07_periode_2020-{dt.datetime.now(tz=UTC).year + 1}_RR-T-Vent",
    }
    paths = {name: f"/{title}.csv.gz" for name, title in titles.items()}
    resources = [{"title": title, "url": f"{server.base}/{title}.csv.gz"} for title in titles.values()]
    server.contents[paths["old"]] = _bucket(_days(1, 2, 1990))
    server.contents[paths["middle"]] = _bucket(_days(1, 2, 2010))
    server.contents[paths["current"]] = _bucket(_days(1, 2, 2024))
    server.files.update(paths.values())
    monkeypatch.setattr(meteofrance_api, "_get_climate_resources", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(meteofrance_api, "_match_department_resources", lambda *_args, **_kwargs: resources)
    settings = Settings(cache_dir=str(tmp_path / "cache"))
    request = MeteoFranceObservationRequest(
        parameters=[("daily", "core", "temperature_air_min_2m")],
        start=dt.datetime(1990, 1, 1, tzinfo=UTC),
        end=dt.datetime(2024, 1, 5, tzinfo=UTC),
        settings=settings,
    )
    return paths, request, settings


def _held(server: NginxLike, path: str, settings: Settings, ttl: CacheExpiry) -> bool:
    return cached_copy_is_held(f"{server.base}{path}", settings.cache_dir, ttl, settings.fsspec_client_kwargs)


def test_meteofrance_a_bucket_that_cannot_be_unpacked_is_the_one_dropped_and_no_good_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The pool fetched the three buckets and the read took them one after the other: the middle one is named."""
    with serving() as server:
        paths, request, settings = _meteofrance(monkeypatch, server, tmp_path)
        server.contents[paths["middle"]] = gzip.compress(b"x" * 1000)[:-12]
        values = stations_result(request, "daily", "core", "07005001").values()
        with pytest.raises(EOFError):
            values.all()
        assert _held(server, paths["old"], settings, CacheExpiry.INFINITE)
        assert not _held(server, paths["middle"], settings, CacheExpiry.INFINITE)
        assert _held(server, paths["current"], settings, CacheExpiry.FIVE_MINUTES)

        # the provider has written the file again: only the dropped one is fetched
        server.contents[paths["middle"]] = _bucket(_days(1, 2, 2010))
        df = stations_result(request, "daily", "core", "07005001").values().all().df
        assert df.height > 0
        assert [_asked(server, path) for path in paths.values()] == [1, 2, 1]


def test_meteofrance_the_first_bucket_that_fails_is_dropped_whatever_arrived_last(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With a good bucket after it, the one kept for good that was parsed first and failed is the one that goes."""
    with serving() as server:
        paths, request, settings = _meteofrance(monkeypatch, server, tmp_path)
        server.contents[paths["old"]] = gzip.compress(b"x" * 1000)[:-12]
        with pytest.raises(EOFError):
            stations_result(request, "daily", "core", "07005001").values().all()
        assert not _held(server, paths["old"], settings, CacheExpiry.INFINITE)
        assert _held(server, paths["middle"], settings, CacheExpiry.INFINITE)
        assert _held(server, paths["current"], settings, CacheExpiry.FIVE_MINUTES)


# chmi/observation: one file for each month, read one after the other


@pytest.mark.parametrize(
    "bad",
    [
        # cut inside the timestamp of the last row: `read_csv` reads it, the conversion of the column fails
        b"STATION,ELEMENT,DT,VALUE,FLAG,QUALITY,\n0-X,T,2020-02-01T00:00Z,-2.8,,0.0,\n0-X,T,2020-02-0",
        # an outage page of several lines without a comma: `read_csv` reads it, the column `DT` is not there
        b"<html>\n<body>\nService unavailable\n</body>\n</html>\n",
    ],
    ids=["cut", "page"],
)
def test_chmi_a_file_of_many_months_that_cannot_be_read_is_the_only_one_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bad: bytes
) -> None:
    """Three months of an element: the second fails in the real parser, and the files of the others are kept."""
    station = "0-20000-0-11406"
    good = b"STATION,ELEMENT,DT,VALUE,FLAG,QUALITY,\n0-X,T,2020-01-01T00:00Z,-2.8,,0.0,\n"
    paths = [f"/data/10min/temperature/2020/10m-{station}-T-2020{month:02d}.csv" for month in (1, 2, 3)]
    with serving() as server:
        monkeypatch.setattr(chmi_api, "_BASE_URL", server.base)
        for path in paths:
            server.files.add(path)
            server.contents[path] = good
        server.contents[paths[1]] = bad
        settings = Settings(cache_dir=str(tmp_path / "cache"))
        request = ChmiObservationRequest(
            parameters=[("10_minutes", "data", "temperature_air_2m")],
            start=dt.datetime(2020, 1, 1, tzinfo=UTC),
            end=dt.datetime(2020, 3, 15, tzinfo=UTC),
            settings=settings,
        )
        with pytest.raises(pl.exceptions.PolarsError):
            stations_result(request, Resolution.MINUTE_10.value, "data", station).values().all()
        ttl = CacheExpiry.TWELVE_HOURS
        assert [_held(server, path, settings, ttl) for path in paths] == [True, False, False]
        # the third was never asked for: the read ended on the second
        assert [_asked(server, path) for path in paths] == [1, 1, 0]


# smhi/observation: a block that does not parse is skipped, and its copy is dropped where it is skipped


def test_smhi_a_block_that_does_not_parse_is_dropped_and_the_read_goes_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The reader catches the failure of a file and goes on without it: the copy was kept as long as the data are."""
    archive = (
        "Från Datum Tid (UTC);Till Datum Tid (UTC);Representativt dygn;Lufttemperatur;Kvalitet\n"
        "2025-03-29 00:00:01;2025-03-30 00:00:00;2025-03-29;8.8;Y\n"
    )
    # a header with no date column that its resolution has
    broken = "Tid (UTC);Lufttemperatur;Kvalitet\n12:00:00;1.0;G\n"
    base = "/api/version/1.0/parameter/1/station/98230/period"
    paths = {
        "corrected-archive": f"{base}/corrected-archive/data.csv",
        "latest-months": f"{base}/latest-months/data.csv",
    }
    with serving() as server:
        monkeypatch.setattr(smhi_api, "_BASE_URL", f"{server.base}/api/version/1.0")
        for path in paths.values():
            server.files.add(path)
        server.contents[paths["corrected-archive"]] = archive.encode()
        server.contents[paths["latest-months"]] = broken.encode()
        settings = Settings(cache_dir=str(tmp_path / "cache"))
        with dropping_unreadable_downloads():
            df = smhi_api.SmhiObservationValues._read_series("98230", "1", Resolution.DAILY, settings)  # noqa: SLF001
        assert df.height == 1
        assert _held(server, paths["corrected-archive"], settings, smhi_api._CORRECTED_ARCHIVE_TTL)  # noqa: SLF001
        assert not _held(server, paths["latest-months"], settings, smhi_api._SERIES_TTL)  # noqa: SLF001
