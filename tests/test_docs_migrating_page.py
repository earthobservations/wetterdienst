# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The migration page stays short, names every renamed environment variable and links the full guide (GH-5215)."""

from __future__ import annotations

from pathlib import Path

from wetterdienst.metadata.renamed_options import COVERAGE_OPTIONS, RENAMED_OPTIONS

PAGE = (Path(__file__).resolve().parents[1] / "docs" / "usage" / "migrating.md").read_text(encoding="utf8")

#: the full guide is the page as it was at the last tag that had it, so it never moves
FULL_GUIDE = "https://github.com/earthobservations/wetterdienst/blob/v0.211.0/docs/usage/migrating.md"


def test_the_page_stays_short() -> None:
    """Test that the page does not grow back into a list of every break: that is the changelog."""
    assert len(PAGE.split()) < 2000


def test_the_page_links_the_full_guide() -> None:
    """Test that the full list of the breaks up to 0.211.0 is one link away."""
    assert f"({FULL_GUIDE})" in PAGE


def test_every_renamed_variable_is_listed_with_its_new_name() -> None:
    """Test that an ignored `WD_TS_*` variable, which fails without an error, has its row."""
    section = PAGE.split("\n### Environment variables\n")[1].split("\n## ")[0]
    # "- `OLD` ... → `NEW`", wrapped after the arrow
    rows = [item.split("→") for item in section.split("\n- ")[1:]]
    expected = dict(RENAMED_OPTIONS) | dict.fromkeys(COVERAGE_OPTIONS, "min_coverage")
    for old, new in expected.items():
        assert any(
            f"WD_TS_{old.upper()}`" in cells[0] or f"WD_TS_{old.upper()}=" in cells[0]
            for cells in rows
            if f"`WD_TS_{new.upper()}`" in cells[1].split("\n\n")[0]
        ), old
