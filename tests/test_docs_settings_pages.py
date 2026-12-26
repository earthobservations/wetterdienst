# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The page of settings and options names each of them, with its variable and default (GH-5104)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from wetterdienst.options import Options
from wetterdienst.settings import Auth, Settings
from wetterdienst.ui.core import RestInterpolationRequest, RestSummaryRequest

USAGE = Path(__file__).resolve().parents[1] / "docs" / "usage"
PAGE = (USAGE / "settings.md").read_text(encoding="utf8")

#: the head of each table of settings and options
HEAD = "| Name | Environment variable | Default | What it does |"

#: the names the estimating requests give the options they take under other names
REQUEST_NAMES = {
    "geo_station_distance": "{kind}_station_distance",
    "geo_station_distance_homogeneous": "{kind}_station_distance_homogeneous",
    "geo_station_distance_heterogeneous": "{kind}_station_distance_heterogeneous",
    "geo_use_nearby_station_distance": "use_nearby_station_distance",
    "geo_num_additional_stations": "num_additional_stations",
    "geo_min_gain_of_value_pairs": "min_gain_of_value_pairs",
}


def _rows(section: str) -> list[list[str]]:
    """Give the cells of the rows of every table of names under a `##` section of the page."""
    text = PAGE.split(f"\n## {section}\n")[1].split("\n## ")[0]
    rows = []
    for table in text.split(HEAD + "\n")[1:]:
        lines = table.split("\n\n")[0].splitlines()[1:]
        rows += [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines]
    return rows


def _default(cell: str) -> object:
    """Read the default a table writes as code (`True`, `0.95`, `"long"`, `{}`), or `...` where it is in words."""
    if not cell.startswith("`"):
        return ...
    text = cell.strip("`")
    if text in ("True", "False", "None"):
        return {"True": True, "False": False, "None": None}[text]
    if text == "{}":
        return {}
    if re.fullmatch(r"-?\d+(\.\d+)?", text):
        return float(text) if "." in text else int(text)
    return text.strip('"')


@pytest.mark.parametrize(
    ("section", "model", "prefix"),
    [("Options", Options, "WD_TS_"), ("Settings", Settings, "WD_")],
)
def test_every_field_has_its_row(section: str, model: type, prefix: str) -> None:
    """Test that the tables hold each field once, with its environment variable."""
    rows = {row[0].strip("`"): row for row in _rows(section)}
    assert len(rows) == len(_rows(section))
    expected = set(model.model_fields)
    if model is Settings:
        expected = expected - {"auth"} | {f"auth.{name}" for name in Auth.model_fields}
    assert set(rows) == expected
    for name, row in rows.items():
        assert row[1] == f"`{prefix}{name.upper().replace('.', '__')}`", name


@pytest.mark.parametrize(("section", "model"), [("Options", Options), ("Settings", Settings)])
def test_every_default_is_the_models(section: str, model: type) -> None:
    """Test that a default written as code is the model's own."""
    wrong = []
    checked = 0
    for row in _rows(section):
        name, shown = row[0].strip("`"), _default(row[2])
        if shown is ... or name.startswith("auth."):
            continue
        checked += 1
        field = model.model_fields[name]
        actual = field.get_default(call_default_factory=True)
        # `1` and `1.0` are the one number, `True` and `1` are not
        if shown != actual or isinstance(shown, bool) is not isinstance(actual, bool):
            wrong.append(f"{name}: the page says {shown!r}, the model {actual!r}")
    assert checked >= 12
    assert not wrong, "\n".join(wrong)


def test_the_defaults_given_in_words_are_the_models() -> None:
    """Test the defaults that are no literal: the size of a download and the client arguments."""
    settings = Settings.model_fields
    assert settings["max_download_bytes"].default == 256 * 1024**2
    assert "| `WD_MAX_DOWNLOAD_BYTES` | 256 MiB |" in PAGE
    assert settings["fsspec_client_kwargs"].get_default(call_default_factory=True)["timeout"] == 30
    assert "| `WD_FSSPEC_CLIENT_KWARGS` | User-Agent, `timeout` 30 |" in PAGE


@pytest.mark.parametrize(
    ("column", "kind", "model"),
    [(1, "interpolation", RestInterpolationRequest), (2, "summary", RestSummaryRequest)],
)
def test_the_names_of_the_estimates_are_the_requests(column: int, kind: str, model: type) -> None:
    """Test that the table of other names holds each `geo_*` option under the name the request takes."""
    table = PAGE.split("| Option | Name of `interpolate` | Name of `summarize` |\n")[1].split("\n\n")[0]
    rows = {
        cells[0].strip("`"): cells[column].strip("`")
        for cells in ([cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines()[1:])
    }
    assert set(rows) == {name for name in Options.model_fields if name.startswith("geo_")}
    for option, name in rows.items():
        expected = REQUEST_NAMES.get(option, "").format(kind=kind)
        if expected in model.model_fields:
            assert name == expected, option
        else:
            assert name in ("none", "environment only"), option


def test_the_page_prints_nothing_of_the_machine_that_builds_it() -> None:
    """Test that no cell of the pages shows the settings, whose cache directory and User-Agent are the machine's."""
    for page in (USAGE / "settings.md", USAGE / "settings" / "cache.md"):
        cells = re.findall(r"```\{code-cell\}\n(.*?)```", page.read_text(encoding="utf8"), flags=re.DOTALL)
        assert not [cell for cell in cells if "Settings" in cell or "cache_dir" in cell], page.name


def test_the_start_page_lists_every_page() -> None:
    """Test that each page below it is in its toctree."""
    toctree = PAGE[PAGE.rindex("```{toctree}") :]
    pages = sorted((USAGE / "settings").glob("*.md"))
    assert pages
    for page in pages:
        assert f"<settings/{page.name}>" in toctree, page.name
