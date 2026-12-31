# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the table of cache lifetimes on the data-use page to the code (GH-5390).

It holds who is named in a row, not which files: the providers whose modules use a lifetime are those the row names.
`CacheExpiry.METAINDEX`, the catalogues' twelve hours, has its own name and is not counted.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PACKAGE = ROOT / "src" / "wetterdienst"
PAGE = ROOT / "docs" / "data" / "provider" / "data-use.md"

#: a directory of `provider/` (or a module outside it that downloads with a lifetime of its own) as the table names it
NAMES = {
    "aemet": "AEMET",
    "chmi": "CHMI",
    "dwd": "DWD",
    "fmi": "FMI",
    "hungaromet": "HungaroMet",
    "imgw": "IMGW",
    "knmi": "KNMI",
    "lhmt": "LHMT",
    "meteofrance": "Météo-France",
    "meteoswiss": "MeteoSwiss",
    "metno": "MET Norway",
    "metoffice": "Met Office",
    "noaa": "NOAA",
    "nrcs": "NRCS",
    "oscar": "OSCAR",
    "smhi": "SMHI",
}


def _users(lifetime: str) -> set[str]:
    modules = {path: path.relative_to(PACKAGE / "provider").parts[0] for path in (PACKAGE / "provider").rglob("*.py")}
    modules[PACKAGE / "model" / "oscar.py"] = "oscar"
    pattern = re.compile(rf"CacheExpiry\.{lifetime}\b")
    return {owner for path, owner in modules.items() if pattern.search(path.read_text(encoding="utf-8"))}


@pytest.mark.parametrize(
    ("row", "lifetime"),
    [
        ("for good", "INFINITE"),
        ("one week", "ONE_WEEK"),
        ("twelve hours", "TWELVE_HOURS"),
        ("one hour", "ONE_HOUR"),
        ("one minute", "ONE_MINUTE"),
    ],
)
def test_cache_lifetime_table_names_the_providers_that_use_it(row: str, lifetime: str) -> None:
    """Each row names the providers whose code uses its lifetime, and no other."""
    cell = next(
        line.split("|")[2] for line in PAGE.read_text(encoding="utf-8").splitlines() if line.startswith(f"| {row} |")
    )
    named = {owner for owner, name in NAMES.items() if name in cell}
    assert named == _users(lifetime)
