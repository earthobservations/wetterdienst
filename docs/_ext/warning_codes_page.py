# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The warning codes of an answer as the reference page ``docs/usage/warnings.md`` (GH-3419).

The ``warning-codes`` directive of that page is the text of ``warning_codes_markdown``, made from the registry of
``wetterdienst.util.warning_codes``: a heading of level 2 for each group, and under it a heading of level 3 for each code,
whose text is the code, so that the page gives it the anchor ``#<code>`` (``#timeout-partial``) that a link, a message of an
answer or a search can name. A test holds the registry to the codes the library tells (``tests/test_warning_codes_documented.py``): the set of
codes, not the words of an entry, which are written from the place that tells the code.

The generator of the app's pages (``docs/_gen/generate.py``) writes it to ``.docs-generated/``; nothing generated is committed.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from wetterdienst.util.warning_codes import WARNING_CODES, WARNING_GROUPS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from wetterdienst.util.warning_codes import WarningCode

#: where the page lives under ``docs/``, which the links of the entries are made relative to
PAGE_FOLDER = "usage"


def link_to(path: str) -> str:
    """Make the link from the page to ``path``, given from the root of ``docs/`` (``usage/restapi.md#errors``)."""
    target, hash_, anchor = path.partition("#")
    return posixpath.relpath(target, PAGE_FOLDER) + hash_ + anchor


def entry_markdown(entry: WarningCode) -> list[str]:
    """Write one code: its heading, what it means, what to do, where it is told, and the pages that say more."""
    lines = [
        f"### `{entry.code}`",
        "",
        entry.meaning,
        "",
        f"**What to do.** {entry.what_to_do}",
        "",
        f"**Told by.** {entry.where}",
        "",
    ]
    if entry.see:
        links = ", ".join(f"[{title}]({link_to(path)})" for title, path in entry.see)
        lines += [f"See {links}.", ""]
    return lines


def warning_codes_markdown(codes: Sequence[WarningCode] | None = None) -> str:
    """Write the codes as Markdown, a group at a time in the order of the registry, a heading for each code."""
    entries = WARNING_CODES if codes is None else codes
    lines: list[str] = []
    for group in WARNING_GROUPS:
        members = [entry for entry in entries if entry.group == group.slug]
        if not members:
            continue
        lines += [f"## {group.title}", "", group.intro, ""]
        for entry in members:
            lines += entry_markdown(entry)
    return "\n".join(lines).rstrip() + "\n"
