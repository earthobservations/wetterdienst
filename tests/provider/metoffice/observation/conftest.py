# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Fixtures of the Met Office tests."""

import pytest


@pytest.fixture(autouse=True)
def _ceda_credentials(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure stand-in CEDA credentials, without which a request raises `CredentialMissingError`.

    A remote test keeps the real ones, or is skipped without any.
    """
    if not request.node.get_closest_marker("remote"):
        monkeypatch.setenv("WD_AUTH__CEDA", "ceda-user:ceda-pass")
