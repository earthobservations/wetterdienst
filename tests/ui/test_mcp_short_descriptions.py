# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The input schemas of the MCP tools describe their options in fewer words than the REST API does (GH-4318).

Every session pays for the tool list, and 34,000 characters of it were the descriptions of the options, which the
REST API writes for a reader of its documentation: the enum, the default and the bounds that the schema says already,
the server's environment variables and the reasons. `ui.mcp._SHORT_DESCRIPTIONS` holds a shorter text for the long
ones, in the MCP layer's copy of the OpenAPI document only: the REST API's own document,
`tests/ui/openapi.snapshot.json` and the docs keep the full text.

Held here: each entry names an option its tool has, with the one long text its short one replaces, and is shorter than
it; the REST document is not changed by building the server; and the characters of all the descriptions have a
ceiling, so that growth is seen.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("fastmcp")

from tests.ui.test_mcp_slim_schemas import _query_parameters, _tools
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import (
    _SHORT_DESCRIPTION_OF,
    _SHORT_DESCRIPTIONS,
    _TEXT_OR_LIST_OF,
    _TOOL_NAMES,
    _without_dropped_names,
    build_mcp_server,
)

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: the characters of the descriptions of every option of every tool, a little above what the short texts reach (26,940
#: when they were written; the REST texts are 34,378 of the same options; 27,531 with the list that `parameters` of six
#: tools shows, 27,780 with what `unit_targets` says of its quantities, GH-4319, 27,784 with the list that
#: `stations` of four shows, GH-4318, and 28,663 with the facts the schemas lacked: the lead times of `issues`, the
#: default of `min_severity`, the time zone of `timestamp` and that a `csv` has no unit, GH-4319, 28,861 with
#: the `version` of `kostra` and what 2010R stops at in its `duration`, GH-4593, 28,978 with the `provider` and
#: `network` that `station_ids` takes, which 13 of 20 Haiku runs passed and were refused, GH-4319, and 29,079 with the
#: `format` of `providers`, whose default is the compact text, GH-4513, and 29,499 with the `format` of `interpolate`
#: and `summarize`, whose default is the compact text too, and what their `with_stations` says of the stations in the
#: JSON and in the compact text: 420 more for the two, GH-4513, and 29,616 with the `format` of `stations`, whose
#: default is the compact text too: 117 more, and 29,725 with the one of `coverage`: 109 more, GH-4513, and 29,784 with
#: the one of `statistics`: 59 more, GH-4513; 26,601 once the tools dropped 12 options, GH-4318, and 26,652 with the one
#: of `station_ids`: 51 more, GH-4622, and 26,776 with the `format` of `history`: 124 more, GH-4622, and 26,848 with the
#: one of `kostra`: 72 more, and 26,918 with the `format` of `glossary`, which had none: 70 more, and 26,929 with the
#: one of `alerts`: 11 more, and 26,971 with the one of `storm_cells`: 42 more, and 27,041 with the one of `issues`: 70
#: more, GH-4622; 26,220 once the `format` of the 14 tools that answer compact text stopped repeating "Default of this
#: tool: compact; pass json only when the JSON is needed", which the server's instructions say once: 821 fewer,
#: GH-4622; 25,385 once the `timestamp` of five tools said in 206 characters what took 373: 835 fewer, GH-4318).
#: 25,486 with `plausibility` of `statistics`, a text of its own about its groups, GH-5379.
#: 25,642 with the median and the percentiles of `aggregate` and of `max_missing`, GH-4778.
#: 25,807 with `timezone` of `statistics`, GH-4779.
#: 26,004 with `reference` and `normals` of `statistics`, GH-4797.
#: 26,066 with `trend` of `statistics`, GH-4796.
#: 26,230 with `timezone` of `values`, GH-5426.
#: Raise it only for a text a model needs
CEILING = 26_230


def _rest_description(tool: str, option: str) -> str:
    """Give the description of an option as the REST route of the tool writes it, which the tool's schema is made from.

    The `description` of the parameter itself adds the sentence that says which of the options a request needs
    (`Exactly one of ...`), which a tool's input schema does not carry.
    """
    parameter = _query_parameters(tool)[option]
    return parameter["schema"].get("description") or parameter.get("description", "")


def _mcp_descriptions() -> dict[tuple[str, str], str]:
    """Give the description of every option of every tool, as its input schema says it."""
    return {
        (name, option): schema.get("description", "")
        for name, tool in _tools().items()
        for option, schema in tool.input_schema.get("properties", {}).items()
    }


def test_each_entry_names_an_option_of_its_tools() -> None:
    """A rename or a removal of an option leaves its entry with nothing to say, which fails here."""
    taken = set()
    for entry in _SHORT_DESCRIPTIONS:
        assert entry.tools, entry
        for tool in entry.tools:
            assert tool in _TOOL_NAMES.values(), (tool, entry.option)
            assert entry.option in _tools()[tool].input_schema.get("properties", {}), (tool, entry.option)
            assert (tool, entry.option) not in taken, f"{tool}.{entry.option} has two short descriptions"
            taken.add((tool, entry.option))
    assert taken == set(_SHORT_DESCRIPTION_OF)


def test_an_entry_replaces_one_long_text_and_is_shorter_than_it() -> None:
    """The tools of an entry say the same of the option, so that one text is true of each; the short one is shorter."""
    for entry in _SHORT_DESCRIPTIONS:
        longs = {_rest_description(tool, entry.option) for tool in entry.tools}
        assert len(longs) == 1, (entry.option, entry.tools, longs)
        (long,) = longs
        assert long, (entry.option, entry.tools)
        assert len(entry.text) < len(long), (entry.option, entry.tools)


def test_the_input_schemas_carry_the_short_texts_and_the_rest_the_route_text() -> None:
    """An option with an entry has its short text in the schema of the tool; one without keeps the REST text."""
    described = _mcp_descriptions()
    for (tool, option), text in _SHORT_DESCRIPTION_OF.items():
        assert described[tool, option] == text, (tool, option)
    # no entry: the text of the route as it is, but for the clause about a chart that `format` loses
    for (tool, option), text in described.items():
        # `parameters` has its own text, which shows a list (GH-4319, `tests/ui/test_mcp_text_or_list.py`)
        if (
            (tool, option) not in _SHORT_DESCRIPTION_OF
            and (tool, option) not in _TEXT_OR_LIST_OF
            and option not in {"format", "with_metadata"}
        ):
            # the name of an option the tool does not take, in parentheses, is left out of the tool's copy (GH-4318)
            assert text == _without_dropped_names(_rest_description(tool, option)), (tool, option)


def test_every_short_text_is_a_sentence_without_the_servers_environment() -> None:
    """A short text names no environment variable of the server: a model cannot set one."""
    for (tool, option), text in _SHORT_DESCRIPTION_OF.items():
        assert "WD_" not in text, (tool, option)
        assert text == text.strip(), (tool, option)
        assert text.endswith((".", "}", "`")), (tool, option, text[-20:])


def test_a_short_text_is_read_again_when_its_rest_text_changes() -> None:
    """Each entry holds the fingerprint of the REST text it was written against: a change fails here, to be read."""
    for entry in _SHORT_DESCRIPTIONS:
        for tool in entry.tools:
            fingerprint = hashlib.sha256(_rest_description(tool, entry.option).encode()).hexdigest()[:12]
            assert fingerprint == entry.of, (
                f"the REST text of `{tool}.{entry.option}` changed: re-read its short text "
                f"(and write {fingerprint} as its `of`)"
            )


def test_the_rest_document_keeps_the_long_descriptions_after_a_server_is_built() -> None:
    """The tools are made from a copy: the REST document keeps the full text, which the snapshot holds."""
    build_mcp_server(restapi.app)
    snapshot = json.loads((Path(__file__).parent / "openapi.snapshot.json").read_text(encoding="utf-8"))
    for (tool, option), text in _SHORT_DESCRIPTION_OF.items():
        rest = _rest_description(tool, option)
        assert rest != text, (tool, option)
        parameters = snapshot["paths"][f"/api/v1/{tool.replace('_', '-')}"]["get"]["parameters"]
        schema = next(p for p in parameters if p["in"] == "query" and p["name"] == option)["schema"]
        assert schema["description"] == rest, (tool, option)


def test_the_descriptions_of_the_options_stay_under_the_ceiling() -> None:
    """Growth of the tool list is seen here: a text that needs more room raises the ceiling on purpose."""
    mcp = sum(len(text) for text in _mcp_descriptions().values())
    rest = sum(len(_rest_description(tool, option)) for tool, option in _mcp_descriptions())
    assert mcp <= CEILING, f"the descriptions of the options are {mcp} characters, the ceiling is {CEILING}"
    # about a quarter less than the REST ones, which are written for a reader of the documentation; the options that
    # select stations keep their REST texts (GH-4318)
    assert mcp < 0.8 * rest, (mcp, rest)


def test_the_descriptions_state_the_facts_the_explain_tasks_found_missing() -> None:
    """The lead times of `issues`, the default of `min_severity`, the time zone of `timestamp`, the unit of a `csv`.

    The understanding tests (GH-4415, GH-4416) found each missing from the schema; a model that reads it can say them
    (the time zone of `timestamp` in its short form, GH-4318)
    (the facts themselves are held where they are made: `DwdDmoLeadTime`, `min_severity=None`, `parse_date_window`
    and the CSV header of `values`).
    """
    from wetterdienst.provider.dwd.dmo.api import DwdDmoLeadTime  # noqa: PLC0415

    described = _mcp_descriptions()
    lead_time = described["issues", "lead_time"]
    assert (
        f"'short' is the {DwdDmoLeadTime.SHORT.value} h run, 'long' the {DwdDmoLeadTime.LONG.value} h run" in lead_time
    )
    assert "Without it, cells of every severity" in described["storm_cells", "min_severity"]
    for tool in ("stations", "values", "statistics", "interpolate", "summarize"):
        assert "UTC unless an offset (`+hh:mm` or `Z`) is given" in described[tool, "timestamp"], tool
    for tool in ("alerts", "storm_cells"):
        assert "UTC if no offset" in described[tool, "timestamp"], tool
    for tool in ("values", "statistics", "interpolate", "summarize"):
        assert "A `csv` carries no unit." in described[tool, "format"], tool
        assert "A `csv` carries no unit." in _rest_description(tool, "format"), tool


def test_the_timestamp_of_the_five_window_tools_is_short_in_the_tools_and_long_in_rest() -> None:
    """Five tools say the window in 206 characters, not the REST 373 (GH-4318); `stations` keeps its tail."""
    described = _mcp_descriptions()
    short = "ISO 8601 date or range, e.g. '2020-05-01' or '2020-05-01/2020-05-05'."
    for tool in ("values", "statistics", "interpolate", "summarize"):
        text = described[tool, "timestamp"]
        assert text.startswith(short), tool
        assert len(text) == 206, (tool, len(text))
        assert text.endswith("UTC unless an offset (`+hh:mm` or `Z`) is given."), tool
        assert _rest_description(tool, "timestamp").startswith("Single date or interval in ISO 8601"), tool
        assert len(_rest_description(tool, "timestamp")) == 373, tool
    stations = described["stations", "timestamp"]
    assert stations.startswith(described["values", "timestamp"] + " Given, only the stations whose record overlaps it")
    assert stations.endswith("A station whose start or end is not published is kept.")
    assert _rest_description("stations", "timestamp").startswith("Single date or interval in ISO 8601")
    # the two tools whose `timestamp` is an instant keep their own short texts
    assert described["alerts", "timestamp"].startswith("Instant in ISO 8601")
    assert described["storm_cells", "timestamp"].startswith("Instant in ISO 8601")
