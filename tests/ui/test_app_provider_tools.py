# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the networks the app's provider pages link a tool for (GH-4878) to the registry."""

from __future__ import annotations

import re
from pathlib import Path

from wetterdienst import Wetterdienst

TOOLS = Path(__file__).parents[2] / "app" / "app" / "utils" / "provider-tools.ts"


def test_the_networks_of_the_tools_are_in_the_registry() -> None:
    """Each tool's provider and network is one the library has, so that a rename does not quietly drop a link."""
    named = re.findall(r"provider: '([^']+)', network: '([^']+)'", TOOLS.read_text())
    assert named
    registry = {(provider, network) for provider, networks in Wetterdienst.registry.items() for network in networks}
    assert set(named) - registry == set()
