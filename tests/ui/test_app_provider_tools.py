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
    text = TOOLS.read_text(encoding="utf-8")
    named = re.findall(r"provider: '([^']+)', network: '([^']+)'", text)
    # every entry of the table is read: one written another way would otherwise go unchecked
    assert len(named) == len(re.findall(r"\{ key: '", text)) > 0
    registry = {(provider, network) for provider, networks in Wetterdienst.registry.items() for network in networks}
    assert set(named) - registry == set()
