# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Sphinx extension rendering the licence and credit line of every provider as one table (GH-2567).

Provides a ``provider-licenses`` directive so ``docs/data/provider/licenses.md`` builds its table from the provider
metadata at build time: what the answers of the library report as ``metadata.provider.license`` and ``attribution`` is
what the page says, because it is read from the same declarations. Nothing generated is committed.

The table has a row for every provider and the terms its networks declare: the networks of a provider that agree
(they all do, which ``tests/ui/test_providers.py`` holds them to) share a row, and a network that did not would get a
row of its own, so that the page cannot hide a disagreement. The standalone networks of DWD (radar, alerts, storm_cells),
which have no metadata model, are read from their ``ProviderTerms``. A network that cannot be imported fails the build: a
provider left out of the page quietly would be a worse page than none.

The licence column links the page of the licence, or of the provider's own terms where it has no licence of its own,
so the link check of the docs (``uv run poe "docs:linkcheck"``) reaches each of them.

The table is made by ``provider_licenses_markdown``, which knows nothing of Sphinx: the directive parses its text, and the
generator of the app's pages (``docs/_gen/generate.py``, GH-3419) writes it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from sphinx.errors import ExtensionError
from sphinx.util.docutils import SphinxDirective

from wetterdienst.api import Wetterdienst

if TYPE_CHECKING:
    from collections.abc import Sequence

    from docutils import nodes
    from sphinx.application import Sphinx

    from wetterdienst.model.metadata import LicenseModel, MetadataModel, ProviderTerms

_COLUMNS = ("Provider", "Networks", "Licence", "Credit line")


@dataclass(frozen=True)
class LicenseRow:
    """The terms of one provider, for the networks that declare these."""

    provider: str
    name_english: str
    networks: tuple[str, ...]
    license: LicenseModel | None
    attribution: str | None

    @property
    def licence_label(self) -> str:
        """Name the licence as an answer does: its SPDX identifier where it has one, else its name."""
        if self.license is None:
            return ""
        return self.license.spdx_id or self.license.name


def _terms(provider: str, network: str) -> MetadataModel | ProviderTerms:
    """Read what a network says of its provider: its metadata model, or the terms of a standalone network."""
    try:
        if Wetterdienst.is_standalone(provider, network):
            return Wetterdienst.resolve_standalone(provider, network).terms
        return Wetterdienst.resolve(provider, network).metadata
    except ImportError as e:
        msg = (
            f"provider-licenses: {provider}/{network} cannot be imported, so its terms cannot be listed ({e}); "
            "the docs are built with the extras of the `docs` flavour of .github/workflows/install.sh"
        )
        raise ExtensionError(msg) from e


def license_rows() -> list[LicenseRow]:
    """Collect the terms of every network of the registry, one row for each provider and each set of terms.

    Sorted by the English name of the provider, as `/api/providers` is. The networks of a row are in the order of the
    registry.
    """
    grouped: dict[tuple[str, str | None, str | None], list[str]] = {}
    declared: dict[tuple[str, str | None, str | None], LicenseRow] = {}
    for provider, networks in Wetterdienst.registry.items():
        for network in networks:
            terms = _terms(provider, network)
            key = (
                provider,
                terms.license.model_dump_json() if terms.license else None,
                terms.attribution,
            )
            grouped.setdefault(key, []).append(network)
            declared.setdefault(
                key,
                LicenseRow(
                    provider=provider,
                    name_english=terms.name_english,
                    networks=(),
                    license=terms.license,
                    attribution=terms.attribution,
                ),
            )
    rows = [
        LicenseRow(
            provider=row.provider,
            name_english=row.name_english,
            networks=tuple(grouped[key]),
            license=row.license,
            attribution=row.attribution,
        )
        for key, row in declared.items()
    ]
    return sorted(rows, key=lambda row: row.name_english.casefold())


#: the characters of a cell that Markdown would read as markup: the text of a provider is text, never markup
_MARKUP = str.maketrans({char: f"\\{char}" for char in "\\`*_[]<>{}|&~"})


def _cell(value: str | None, *, missing: str = "") -> str:
    """Write a cell of plain text on one line, which is never read as markup; `missing` stands for a null."""
    return " ".join((value if value else missing).split()).translate(_MARKUP)


def _licence_cell(row: LicenseRow) -> str:
    """Link the licence, to its text or to the provider's own terms, with its name where an identifier stands for it."""
    if row.license is None:
        return _cell(None, missing="None stated by the provider")
    cell = f"[{_cell(row.licence_label)}](<{row.license.url}>)"
    # the name beside an identifier that stands for it, which the identifier alone does not tell
    if row.license.spdx_id:
        cell += f" - {_cell(row.license.name)}"
    return cell


def provider_licenses_markdown(rows: Sequence[LicenseRow] | None = None) -> str:
    """Write the licence and the credit line of every provider as a Markdown table.

    The provider is a link of the page to its own page, which keeps its clauses: relative to the folder of
    ``docs/data/provider/licenses.md``, which is where the table stands.
    """
    lines = [f"| {' | '.join(_COLUMNS)} |", f"| {' | '.join('---' for _ in _COLUMNS)} |"]
    for row in license_rows() if rows is None else rows:
        cells = (
            f"[{_cell(row.name_english)}]({row.provider}/index.md)",
            _cell(", ".join(row.networks)),
            _licence_cell(row),
            _cell(row.attribution, missing="None stated"),
        )
        lines.append(f"| {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"


class ProviderLicensesDirective(SphinxDirective):
    """Render the licence and the credit line of every provider as a table."""

    has_content = False
    option_spec: ClassVar[dict[str, Any]] = {}

    def run(self) -> list[nodes.Node]:
        """Build the table from the metadata of every network."""
        return self.parse_text_to_nodes(provider_licenses_markdown(_ROWS))


#: the rows, collected once in the process that builds, before Sphinx forks the workers that read the pages in
#: parallel (`-j`): a worker that imported the providers itself died on macOS, where a native module of one (eccodes,
#: radar) does not survive the fork
_ROWS: list[LicenseRow] | None = None


def _collect_rows(app: Sphinx) -> None:  # noqa: ARG001
    """Read the terms of every network, once, when the builder is made and nothing has been forked yet."""
    global _ROWS  # noqa: PLW0603
    _ROWS = license_rows()


def setup(app: Sphinx) -> dict[str, Any]:
    """Register the directive, and the collection of the rows before the pages are read."""
    app.connect("builder-inited", _collect_rows)
    app.add_directive("provider-licenses", ProviderLicensesDirective)
    return {"version": "1.0", "parallel_read_safe": True, "parallel_write_safe": True}
