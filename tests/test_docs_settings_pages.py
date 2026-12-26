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

#: an entry of the lists: name, environment variable, default; the meaning follows on its own line
ENTRY = re.compile(
    r"^- \*\*`(?P<name>[\w.]+)`\*\* · `(?P<variable>\w+)` · (?:default (?P<default>.+)|no default)\n\n  \S",
    re.MULTILINE,
)


def _rows(section: str) -> list[tuple[str, str, str]]:
    """Give name, variable and default of every entry under a `##` section of the page."""
    text = PAGE.split(f"\n## {section}\n")[1].split("\n## ")[0]
    rows = [(m["name"], m["variable"], m["default"] or "") for m in ENTRY.finditer(text)]
    # an entry the pattern does not read is one nobody checks
    assert len(rows) == len(re.findall(r"^- \*\*`", text, flags=re.MULTILINE))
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
    rows = {name: variable for name, variable, _ in _rows(section)}
    assert len(rows) == len(_rows(section))
    expected = set(model.model_fields)
    if model is Settings:
        expected = expected - {"auth"} | {f"auth.{name}" for name in Auth.model_fields}
    assert set(rows) == expected
    for name, variable in rows.items():
        assert variable == f"{prefix}{name.upper().replace('.', '__')}", name


@pytest.mark.parametrize(("section", "model"), [("Options", Options), ("Settings", Settings)])
def test_every_default_is_the_models(section: str, model: type) -> None:
    """Test that a default written as code is the model's own."""
    wrong = []
    checked = 0
    for name, _, cell in _rows(section):
        shown = _default(cell)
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
    defaults = {name: default for name, _, default in _rows("Settings")}
    assert settings["max_download_bytes"].default == 256 * 1024**2
    assert defaults["max_download_bytes"] == "256 MiB"
    assert settings["fsspec_client_kwargs"].get_default(call_default_factory=True)["timeout"] == 30
    assert defaults["fsspec_client_kwargs"] == "User-Agent, `timeout` 30"


@pytest.mark.parametrize(
    ("kind", "model"),
    [("interpolation", RestInterpolationRequest), ("summary", RestSummaryRequest)],
)
def test_the_rule_for_the_names_of_the_estimates_holds(kind: str, model: type) -> None:
    """Test the page's rule: a `geo_station_distance…` takes the name of the estimate, the others drop `geo_`."""
    for option in (name for name in Options.model_fields if name.startswith("geo_")):
        if option == "geo_station_distance_resolution_factors" or (
            option == "geo_use_nearby_station_distance" and kind == "summary"
        ):
            # environment and Python only, and `interpolate` only, as their entries say
            assert option.removeprefix("geo_") not in model.model_fields
            continue
        rest = option.removeprefix("geo_")
        expected = f"{kind}_{rest}" if rest.startswith("station_distance") else rest
        assert expected in model.model_fields, option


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
