# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A snapshot that is no archive is not kept in the cache for its time (GH-4957), through a real download."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.nginx_stub import serving
from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest
from wetterdienst.util.network import cached_copy_is_held

from .stubs import CAP_MUL, make_zip

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PATH = "/weather/alerts/cap/COMMUNEUNION_DWD_STAT/Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_COMMUNEUNION_EN.zip"


@pytest.fixture
def dwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[object, Settings]]:
    """Stand in for the snapshot directory of DWD's alerts, with one file in it."""
    with serving() as server:
        monkeypatch.setattr(
            "wetterdienst.provider.dwd.alerts.api.DWD_ALERTS_BASE_URL", f"{server.base}/weather/alerts/cap"
        )
        server.files.add(PATH)
        yield server, Settings(cache_dir=str(tmp_path / "cache"))


def test_a_snapshot_that_is_no_archive_is_asked_for_again(dwd: tuple[object, Settings]) -> None:
    """An outage page answered with a 200 would be read as a snapshot, and fail so, until the copy expires."""
    server, settings = dwd
    url = f"{server.base}{PATH}"  # ty: ignore[unresolved-attribute]
    server.contents[PATH] = b"<html>Service unavailable</html>"  # ty: ignore[unresolved-attribute]
    with pytest.raises(DownloadError, match="not a valid zip"):
        DwdWeatherAlertRequest(settings=settings).query()
    assert not cached_copy_is_held(url, settings.cache_dir, CacheExpiry.FIVE_MINUTES, settings.fsspec_client_kwargs)

    server.contents[PATH] = make_zip(CAP_MUL).getvalue()  # ty: ignore[unresolved-attribute]
    assert DwdWeatherAlertRequest(settings=settings).query().df.height > 0
    assert len([1 for method, path in server.requests if method == "GET" and path == PATH]) == 2  # ty: ignore[unresolved-attribute]
    # and the good one is kept
    assert cached_copy_is_held(url, settings.cache_dir, CacheExpiry.FIVE_MINUTES, settings.fsspec_client_kwargs)
