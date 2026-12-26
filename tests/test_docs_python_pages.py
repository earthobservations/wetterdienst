# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The pages of the Python API name the ways to select stations, result methods, checks and errors (GH-5104)."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from wetterdienst import exceptions
from wetterdienst.model import result
from wetterdienst.model.plausibility_modes import CHECKS, default_mode
from wetterdienst.model.request import TimeseriesRequest

USAGE = Path(__file__).resolve().parents[1] / "docs" / "usage"
PAGES = sorted((USAGE / "python-api").glob("*.md"))


def _text(name: str) -> str:
    return (USAGE / name).read_text(encoding="utf8")


def test_the_start_page_lists_every_page() -> None:
    """Test that each page is in the toctree and in the table of the start page."""
    start = _text("python-api.md")
    toctree = start[start.rindex("```{toctree}") :]
    for page in PAGES:
        assert f"<python-api/{page.name}>" in toctree, page.name
        assert f"](python-api/{page.name})" in start, page.name
    assert PAGES


def test_every_way_to_select_stations_is_on_the_stations_page() -> None:
    """Test that each public selection of a request is named."""
    page = _text("python-api/select.md")
    selections = [name for name in dir(TimeseriesRequest) if name.startswith("filter_by_") or name == "all"]
    assert [name for name in selections if name not in page] == []


def test_every_way_to_write_a_result_is_on_the_results_page() -> None:
    """Test that each `to_*` method of a result is named."""
    page = _text("python-api/results.md")
    methods = {
        name
        for _, cls in inspect.getmembers(result, inspect.isclass)
        if cls.__name__.endswith("Result")
        for name in dir(cls)
        if name.startswith("to_")
    }
    assert [name for name in sorted(methods) if name not in page] == []


@pytest.mark.parametrize("check", CHECKS)
def test_every_check_is_in_the_table_of_its_mode(check: str) -> None:
    """Test that the table of checks names each in the row of its default mode."""
    page = _text("python-api/read.md")
    table = page[page.index("| Check | Mode by default |") :].split("\n\n")[0]
    rows = [row for row in table.splitlines()[2:] if f"`{check}`" in row.split("|")[1]]
    assert len(rows) == 1
    assert rows[0].split("|")[2].strip().startswith(f"`{default_mode(check)}`")


def test_every_kind_of_error_is_on_the_errors_page() -> None:
    """Test that each class directly below `WetterdienstError` that a request can raise has its row."""
    page = _text("python-api/exceptions.md")
    kinds = [
        cls.__name__
        for cls in vars(exceptions).values()
        if inspect.isclass(cls) and cls.__bases__[0] is exceptions.WetterdienstError
    ]
    # `ProviderContractError` is a defect of a provider, no part of the documented surface
    kinds.remove("ProviderContractError")
    assert [name for name in kinds if f"| `{name}` |" not in page] == []
