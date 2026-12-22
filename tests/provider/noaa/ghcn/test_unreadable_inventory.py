# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An inventory that is no inventory is not kept in the cache for its time (GH-4957), through a real download."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.nginx_stub import serving
from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.noaa.ghcn import api
from wetterdienst.util.network import cached_copy_is_held

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PATH = "/ghcnh-inventory.txt"
INVENTORY = (
    b"GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
    b"ACM00078861 1893      0     0    57    54    57    55    57    56    56    57    54    55\n"
)


@pytest.fixture
def noaa(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[object, Settings, str]]:
    """Stand in for the server of NOAA's hourly inventory, with one file in it."""
    api._HOURLY_STARTS.clear()  # noqa: SLF001
    with serving() as server:
        url = f"{server.base}{PATH}"
        monkeypatch.setattr(api, "_HOURLY_INVENTORY_URL", url)
        server.files.add(PATH)
        yield server, Settings(cache_dir=str(tmp_path / "cache")), url
    api._HOURLY_STARTS.clear()  # noqa: SLF001


@pytest.mark.parametrize("body", [b"<html>Service unavailable</html>", b"GHCNh_ID    YEAR    JAN\n"])
def test_a_body_that_is_no_inventory_is_asked_for_again(noaa: tuple[object, Settings, str], body: bytes) -> None:
    """It would be served for the whole of the day the catalogue is kept, and every station list fail on it."""
    server, settings, url = noaa
    server.contents[PATH] = body  # ty: ignore[unresolved-attribute]
    with pytest.raises(DownloadError):
        api.read_hourly_inventory(settings)
    assert not cached_copy_is_held(url, settings.cache_dir, CacheExpiry.METAINDEX, settings.fsspec_client_kwargs)

    server.contents[PATH] = INVENTORY  # ty: ignore[unresolved-attribute]
    assert api.read_hourly_inventory(settings).height == 1
    assert len([1 for method, path in server.requests if method == "GET" and path == PATH]) == 2  # ty: ignore[unresolved-attribute]
    assert cached_copy_is_held(url, settings.cache_dir, CacheExpiry.METAINDEX, settings.fsspec_client_kwargs)


def test_an_inventory_that_stays_bad_is_asked_for_once_in_five_minutes(noaa: tuple[object, Settings, str]) -> None:
    """93 MB: a provider that serves a bad body for a while is not asked by every request."""
    server, settings, url = noaa
    server.contents[PATH] = b"<html>Service unavailable</html>"  # ty: ignore[unresolved-attribute]
    for _ in range(4):
        with pytest.raises(DownloadError):
            api.read_hourly_inventory(settings)
    asked = len([1 for method, path in server.requests if method == "GET" and path == PATH])  # ty: ignore[unresolved-attribute]
    assert asked == 2
    assert cached_copy_is_held(url, settings.cache_dir, CacheExpiry.METAINDEX, settings.fsspec_client_kwargs)
