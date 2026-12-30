# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The snapshot of what the metadata says about the tables generated into provider pages (GH-5029).

A generated table cannot disagree with the metadata it is written from, so a wrong change of a name, a unit or the
order would pass every test of the pages. This file holds them, for every dataset a page asks for with
``{provider-dataset}``, so that such a change shows up in a diff. After an intended change, write it anew with
``uv run poe metadata:snapshot`` and read the diff.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from wetterdienst import Wetterdienst

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "docs" / "_gen"))
import provider_pages  # noqa: E402

SNAPSHOT = Path(__file__).with_name("generated_tables.snapshot.json")


def _tables() -> dict[str, list[str]]:
    """Give each generated dataset table as its rows of ``name | unit | original name``, in the order of the page."""
    tables = {}
    for path in sorted((ROOT / "docs" / "data" / "provider").rglob("*.md")):
        for name, argument, _body in provider_pages.DIRECTIVE.findall(path.read_text(encoding="utf8")):
            if name != "provider-dataset":
                continue
            provider, network, resolution, dataset = argument.split("/")
            metadata = Wetterdienst.resolve(provider, network).metadata
            model = next(d for r in metadata if r.name == resolution for d in r if d.name == dataset)
            tables[argument] = [f"{p.name} | {p.unit} | {p.name_original}" for p in model.parameters]
    return tables


def test_generated_tables_snapshot() -> None:
    """Test that names, units and order of the parameters in the generated tables are those committed."""
    tables = _tables()
    if os.environ.get("WD_METADATA_SNAPSHOT") == "write":
        SNAPSHOT.write_text(json.dumps(tables, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    assert tables == json.loads(SNAPSHOT.read_text(encoding="utf8")), "after an intended change: poe metadata:snapshot"
