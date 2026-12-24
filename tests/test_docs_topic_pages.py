# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the pages of the topics of the REST API reference, and the headings the REST page had before (GH-5030).

The REST page was one long page. Its text went to pages under `usage/restapi/`, and the page is an
index that keeps every heading it had, so that a link to one of its sections still lands there and says where the
section went.
"""

import re
import shlex
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.test_docs_endpoint_pages import SNAPSHOT

ROOT = Path(__file__).parent.parent
USAGE = ROOT / "docs" / "usage"
INDEX = USAGE / "restapi.md"

#: the anchor of each heading the REST page had, to where its link of the index leads
MOVED: dict[str, str] = {
    "web-app": "../web-app/index.md",
    "what-every-endpoint-shares": "restapi/answers.md#geojson",
    "versioning": "restapi/versioning.md",
    "deprecation": "restapi/versioning.md#deprecation",
    "response-metadata": "restapi/answers.md",
    "the-openapi-document": "restapi/versioning.md#the-openapi-document",
    "one-vocabulary": "restapi/requests.md#one-vocabulary",
    "examples": "#endpoints",
    "providers": "restapi/providers.md",
    "coverage": "restapi/coverage.md",
    "extent": "restapi/providers.md#extent",
    "glossary": "restapi/glossary.md",
    "settings": "restapi/server.md#settings",
    "stations": "restapi/stations.md",
    "station-ids-a-wmo-wigos-or-icao-id-at-every-provider": "restapi/station-ids.md",
    "issues-available-model-run-datetimes": "restapi/issues.md",
    "history": "restapi/history.md",
    "alerts": "restapi/alerts.md",
    "storm-cells": "restapi/storm-cells.md",
    "precipitation-radar": "restapi/radar.md",
    "kostra": "restapi/kostra.md",
    "values": "restapi/values.md",
    "interpolate-and-summarize": "restapi/interpolate.md",
    "choose-the-rows": "restapi/choose-the-rows.md",
    "the-grammar": "restapi/choose-the-rows.md#the-grammar",
    "what-the-options-do": "restapi/choose-the-rows.md#what-the-options-do",
    "parameters-as-columns": "restapi/choose-the-rows.md#parameters-as-columns",
    "what-was-searched": "restapi/choose-the-rows.md#what-was-searched",
    "limits-and-streaming": "restapi/choose-the-rows.md#limits-and-streaming",
    "what-is-not-evaluated": "restapi/choose-the-rows.md#what-is-not-evaluated",
    "statistics": "restapi/statistics.md",
    "how-complete-a-group-is": "restapi/statistics.md#how-complete-a-group-is",
    "which-aggregate-for-which-parameter": "restapi/statistics.md#which-aggregate-for-which-parameter",
    "the-answer": "restapi/statistics.md#the-answer",
    "examples-1": "restapi/statistics.md#more-examples",
    "sql-filters": "restapi/sql-filters.md",
    "charts": "restapi/charts.md",
    "image-size": "restapi/charts.md#image-size",
    "limits": "restapi/limits.md",
    "compact": "restapi/answers.md#compact-text",
    "streaming": "restapi/streaming.md",
    "caching": "restapi/caching.md",
    "timeout": "restapi/limits.md#timeout",
    "a-client-that-stops-reading": "restapi/limits.md#a-client-that-stops-reading",
    "an-answer-in-part": "restapi/limits.md#an-answer-in-part",
    "concurrency": "restapi/limits.md#a-busy-server",
    "rows-in-flight": "restapi/running.md#rows-in-flight",
    "allowed-hosts": "restapi/running.md#allowed-hosts",
    "running-it-for-others": "restapi/running.md",
    "health-and-readiness": "restapi/server.md#health-and-readiness",
    "errors": "restapi/errors.md",
    "the-code-of-a-problem": "restapi/errors.md#the-code-of-a-problem",
    "mcp-endpoint": "mcp.md",
}

#: the pages of a topic, whose text the REST page held
TOPICS = (
    "requests",
    "answers",
    "partial-answers",
    "errors",
    "limits",
    "streaming",
    "caching",
    "charts",
    "sql-filters",
    "versioning",
    "running",
)

_HEADING = re.compile(r"^(#{1,6}) (.+)$")


def _sections(page: Path) -> list[tuple[str, int, str]]:
    """Give the anchor, level and text of each heading of a page, a repeated anchor numbered as the pages number it."""
    found: list[list] = []
    seen: dict[str, int] = {}
    fence = False
    for line in page.read_text(encoding="utf8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        heading = None if fence else _HEADING.match(line)
        if not heading:
            if found:
                found[-1][2] += line + "\n"
            continue
        anchor = re.sub(r"[^\w\s-]", "", heading[2].replace("`", "").lower())
        anchor = re.sub(r"[\s-]+", "-", anchor).strip("-")
        count = seen.get(anchor, 0)
        seen[anchor] = count + 1
        found.append([f"{anchor}-{count}" if count else anchor, len(heading[1]), ""])
    return [(anchor, level, text) for anchor, level, text in found]


def _anchors(page: Path) -> set[str]:
    return {anchor for anchor, _, _ in _sections(page)}


@pytest.mark.parametrize("anchor", MOVED)
def test_each_old_heading_of_the_rest_page_leads_to_its_text(anchor: str) -> None:
    """Test that the index keeps the heading, out of the search, and links to where the section went."""
    ((level, text),) = [(level, text) for found, level, text in _sections(INDEX) if found == anchor]
    assert level == 4, "a fourth-level heading is in neither the search nor 'On this page'"
    links = re.findall(r"\]\(([^)]+)\)", text)
    target = MOVED[anchor]
    assert target in links, f"{anchor} links to {links}, not {target}"
    for link in links:
        path, _, fragment = link.partition("#")
        page = (INDEX.parent / path) if path else INDEX
        assert page.is_file(), link
        assert not fragment or fragment in _anchors(page), link


def test_the_index_has_a_row_for_every_page() -> None:
    """Test that a page of the REST API is listed by the index, in a table and in its toctree."""
    text = INDEX.read_text(encoding="utf8")
    for page in sorted((USAGE / "restapi").glob("*.md")):
        assert re.search(rf"^\| \[[^\]]+\]\(restapi/{page.name}\) \|", text, re.MULTILINE), page.name
        assert re.search(rf"^restapi/{page.name}$", text, re.MULTILINE), page.name


#: the topic pages that show a `curl` call; the others have none to check
TOPICS_WITH_CALLS = ("requests", "answers", "limits", "streaming", "caching", "charts", "versioning")


@pytest.mark.parametrize("name", TOPICS_WITH_CALLS)
def test_the_calls_of_a_topic_page_go_to_routes_the_api_has(name: str) -> None:
    """Test that each `curl` call of a topic's page asks a route of the document, with parameters that route has."""
    import json  # noqa: PLC0415

    paths = json.loads(SNAPSHOT.read_text(encoding="utf8"))["paths"]
    text = (USAGE / "restapi" / f"{name}.md").read_text(encoding="utf8").replace("\\\n", " ")
    calls = [line for line in text.splitlines() if line.startswith("curl ")]
    assert calls
    for call in calls:
        words = shlex.split(call)
        (url,) = (word for word in words if word.startswith("https://"))
        route = paths[urlsplit(url).path]["get"]
        known = {parameter["name"] for parameter in route.get("parameters", [])}
        asked = {word.split("=", 1)[0] for flag, word in pairwise(words) if flag == "-d"}
        assert asked <= known, call
