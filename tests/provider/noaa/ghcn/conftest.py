# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The stubs of this directory list 2026 as the running year: the clock of the station list stands in it (GH-5438)."""

import datetime as dt

import pytest

from wetterdienst.provider.noaa.ghcn import api


@pytest.fixture(autouse=True)
def _clock_of_the_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_utc_now", lambda: dt.datetime(2026, 6, 15, tzinfo=dt.UTC))
