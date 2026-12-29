# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the networks the app's provider pages link a tool for (GH-4878) to the registry."""

from __future__ import annotations

import re
from pathlib import Path

from wetterdienst import Wetterdienst
from wetterdienst.ui.providers import get_providers

TOOLS = Path(__file__).parents[2] / "app" / "app" / "utils" / "provider-tools.ts"


def test_the_networks_of_the_tools_are_in_the_registry() -> None:
    """Each tool's provider and network is one the library has, so that a rename does not quietly drop a link."""
    text = TOOLS.read_text(encoding="utf-8")
    named = re.findall(r"provider: '([^']+)', network: '([^']+)'", text)
    # every entry of the table is read: one written another way would otherwise go unchecked
    assert len(named) == len(re.findall(r"\{ key: '", text)) > 0
    registry = {(provider, network) for provider, networks in Wetterdienst.registry.items() for network in networks}
    assert set(named) - registry == set()


def test_the_networks_a_provider_page_must_tell_apart_have_a_name_in_words() -> None:
    """Where a provider has several observation networks and none named `observation`, each has a label in the app."""
    block = re.search(r"NETWORK_LABELS[^{]*\{([^}]*)\}", TOOLS.read_text(encoding="utf-8"))
    assert block
    labelled = set(re.findall(r"^\s*(\w+):", block.group(1), re.MULTILINE))
    told_apart = set()
    for provider in get_providers().providers:
        networks = [network.network for network in provider.networks if network.kind == "observation"]
        if len(networks) > 1 and "observation" not in networks:
            told_apart |= set(networks)
    assert told_apart
    assert told_apart - labelled == set()
