# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The page of licences and credit lines, written by `docs/_gen/provider_licenses.py` from the provider metadata.

The rows are collected offline from the registry, so a provider that is added is on the page, and one that cannot be
imported fails the generator (`docs/_gen/generate.py`) rather than leaving it out.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from tests.conftest import ECCC_ATTRIBUTION
from wetterdienst.api import Wetterdienst

_GEN = Path(__file__).resolve().parents[1] / "docs" / "_gen"
_SPEC = importlib.util.spec_from_file_location("provider_licenses", _GEN / "provider_licenses.py")
assert _SPEC is not None
assert _SPEC.loader is not None
provider_licenses = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = provider_licenses  # a dataclass looks its module up
_SPEC.loader.exec_module(provider_licenses)


def _networks() -> list[tuple[str, str]]:
    return [(provider, network) for provider, networks in Wetterdienst.registry.items() for network in networks]


def _terms(provider: str, network: str) -> object:
    if Wetterdienst.is_standalone(provider, network):
        return Wetterdienst.resolve_standalone(provider, network).terms
    return Wetterdienst.resolve(provider, network).metadata


# --- the rows ------------------------------------------------------------------------------------------------------


def test_every_network_of_every_provider_is_on_the_page_once() -> None:
    """Each network of the registry, the standalone ones of DWD (radar, alerts) included, is in exactly one row."""
    rows = provider_licenses.license_rows()

    listed = [(row.provider, network) for row in rows for network in row.networks]

    assert sorted(listed) == sorted(_networks())
    assert {("dwd", "radar"), ("dwd", "alerts")} <= set(listed)
    assert {row.provider for row in rows} == set(Wetterdienst.registry)


def test_the_networks_of_a_provider_share_a_row_while_they_agree() -> None:
    """They do agree (`tests/ui/test_providers.py` holds them to it), so a provider is one row."""
    rows = provider_licenses.license_rows()

    assert len(rows) == len(Wetterdienst.registry)
    dwd = next(row for row in rows if row.provider == "dwd")
    assert set(dwd.networks) == set(Wetterdienst.registry["dwd"])


@pytest.mark.parametrize(("provider", "network"), _networks())
def test_a_row_has_the_terms_the_network_declares(provider: str, network: str) -> None:
    """Licence and credit line are read from the declaration: the page is not a second copy of them."""
    terms = _terms(provider, network)
    row = next(row for row in provider_licenses.license_rows() if row.provider == provider and network in row.networks)

    assert row.license == terms.license  # ty: ignore[unresolved-attribute]
    assert row.attribution == terms.attribution  # ty: ignore[unresolved-attribute]
    assert row.name_english == terms.name_english  # ty: ignore[unresolved-attribute]


def test_the_rows_are_in_the_order_of_the_providers_list() -> None:
    """Sorted by the English name, as `/api/providers` lists them."""
    names = [row.name_english.casefold() for row in provider_licenses.license_rows()]

    assert names == sorted(names)


def test_eccc_is_the_row_of_the_end_use_licence() -> None:
    """The licence of ECCC's data server, linked to its text, with the credit line its section 3 gives as example."""
    row = next(row for row in provider_licenses.license_rows() if row.provider == "eccc")

    assert row.license is not None
    assert row.license.url == "https://eccc-msc.github.io/open-data/licence/readme_en/"
    assert row.attribution == ECCC_ATTRIBUTION


def test_a_network_that_differs_gets_a_row_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """The page cannot hide a disagreement between the networks of a provider."""
    mosmix = Wetterdienst.resolve("dwd", "mosmix").metadata
    monkeypatch.setattr(mosmix, "attribution", "Another credit line")

    rows = [row for row in provider_licenses.license_rows() if row.provider == "dwd"]

    assert len(rows) == 2
    assert {row.attribution for row in rows} == {"Another credit line", "Source: Deutscher Wetterdienst"}
    assert [row.networks for row in rows if row.attribution == "Another credit line"] == [("mosmix",)]


def test_a_network_that_cannot_be_imported_fails_the_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    """A provider left out of the page quietly would be worse than no page: the error names the network."""

    def refuse(provider: str, network: str) -> object:
        msg = f"No module named 'wradlib' ({provider}/{network})"
        raise ImportError(msg)

    monkeypatch.setattr(Wetterdienst, "resolve", staticmethod(refuse))

    with pytest.raises(RuntimeError, match=r"aemet/observation cannot be imported"):
        provider_licenses.license_rows()


def test_the_licence_label_is_the_spdx_identifier_or_else_the_name() -> None:
    """As an answer's `X-Wetterdienst-License` header names it."""
    rows = {row.provider: row for row in provider_licenses.license_rows()}

    assert rows["dwd"].licence_label == "CC-BY-4.0"
    assert rows["eccc"].licence_label == rows["eccc"].license.name  # ty: ignore[unresolved-attribute]


def test_the_table_has_every_licence_link_and_every_credit_line() -> None:
    """The licence URLs are links of the generated page, which the link check reads; the credit lines are text."""
    text = provider_licenses.provider_licenses_markdown()

    for provider, network in _networks():
        terms = _terms(provider, network)
        assert terms.license is None or f"](<{terms.license.url}>)" in text  # ty: ignore[unresolved-attribute]
        assert provider_licenses._cell(network) in text  # noqa: SLF001
        if terms.attribution:  # ty: ignore[unresolved-attribute]
            assert provider_licenses._cell(terms.attribution) in text  # noqa: SLF001  # ty: ignore[unresolved-attribute]
    # the link of each provider to its own page
    for provider in Wetterdienst.registry:
        assert f"]({provider}/index.md)" in text
