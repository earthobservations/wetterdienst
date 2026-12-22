#!/usr/bin/env python3
# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The deterministic half of the MCP benchmark: prompts, transcripts, checkpoints, aggregates, comparison.

Standard library only; run it as `python3 -I bench.py <command>`. The orchestrating Claude judges what needs
reading (is it an answer, are the facts right); everything that can be counted is counted here, so that two runs
are compared on the same arithmetic.

    bench.py init --results FILE --server URL --label SHA ... [--like OLD]  a new results file: its `meta`, no runs yet
    bench.py todo --results FILE [--dir DIR]                         the runs still to do (`unjudged`: awaiting `judge`)
    bench.py trial --results FILE --case ID --tier T --repeat N --dir DIR
                                                                     prompt, run and analyze one run
    bench.py batch --results FILE --dir DIR [--limit N] [--parallel P] [--allow-unjudged]
                                                                     the next N runs of `todo`, P at a time (at most 3)
    bench.py regex-facts A.json                                      the regex facts and forbidden answers of a run
    bench.py span --analysis A.json --values V.json [--hours 48]     the span a forecast fact allows
    bench.py times FILE [FILE2] [--kind forecast|all]                when the forecast calls were made, per side
    bench.py meta FILE                                               what a results file was made with
    bench.py digest A.json [--heads N]                               what the judge reads of one analysis
    bench.py judge --results FILE --analysis A.json --is-answer yes|no --facts ok|fail
                                                                     the verdict of the judge on one run, into the file
    bench.py prompt <case-id> --today YYYY-MM-DD                     the prompt of the tested agent
    bench.py analyze <transcript.jsonl> --case <id> --server <prefix> [--cases PATH]
                                                                     steps, checkpoints, violations, size, tokens
    bench.py report <results.json>                                   the table and the aggregates
    bench.py compare <previous.json> <results.json>                  what changed beyond noise
    bench.py run MODEL URL NAME PROMPT OUT [--timeout S] [--max-usd N]   one tested agent, headless (run_subject.sh)
    bench.py probe URL | tools-size [--server URL]                   does the server answer / what tools/list costs
    bench.py add-run --results FILE --run RUN.json                   put one judged run in, replacing its repeat
    bench.py cleanup                                                 remove the project dirs headless runs leave
    bench.py unit --case ID --fact ID --truth V [V2] [UNIT] --answer TEXT   the unit fact of a case against an answer
    bench.py hashes [--cases PATH]                                   hash of the cases file and of each case

A transcript is the stream-json of `claude -p` (`run` writes it): an init record, then `assistant` and `user`
messages with `tool_use` and `tool_result` blocks, which is what is read.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import datetime as dt
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # Windows: `add-run` cannot lock the results file there
    fcntl = None  # type: ignore[assignment]

BENCH_DIR = Path(__file__).resolve().parent.parent
CASES_PATH = BENCH_DIR / "cases.json"
PROMPT_PATH = BENCH_DIR / "prompt.md"
#: tool calls of the harness that are no step and no violation: loading deferred tools (the headless run has no
#: ToolSearch, so one that shows is a change of Claude Code, which `tools_deferred` records and `compare` refuses)
HARNESS_TOOLS = {"ToolSearch"}
SIGNIFICANCE = 0.05
#: how much lower the pass rate of the new run may be than the previous one and still be "no worse"
NON_INFERIORITY_MARGIN = 0.10
#: the share of invalid runs (the server was not reachable) above which two files are not compared
MAX_INVALID_SHARE = 0.03
#: a (case, tier) whose own rate fell by this much is printed next to the pooled verdict, whatever it says
BIG_DROP = 0.40
#: seconds a project directory of a run must be old before `cleanup` removes it: a younger one may be a run in progress
CLEANUP_MIN_AGE = 600
#: the longest a headless run may take, in seconds: below `CLEANUP_MIN_AGE`, since appending to a file does not move
#: the mtime of the directory that holds it, and `cleanup` must not take a run in progress for an old one
MAX_TIMEOUT = 540
#: bump it when the arithmetic changes (what counts as a step, a checkpoint, a violation, an aggregate or a verdict;
#: 18: a forecast figure stamped at the current hour of the call is valid, which changes the verdict of
#: `future_only` facts although the cases keep their hashes):
#: two results files of another logic version are not compared
LOGIC_VERSION = 18
#: the tools the prompt names, all 15 the server lists, in alphabetical order, with no word about what any is for
#: (`tests/ui/test_mcp_benchmark_cases.py` holds them to the server's, and the prompt hash includes them)
PROMPT_TOOLS = (
    "alerts, auth, coverage, glossary, history, interpolate, issues, kostra, providers, station_ids, stations, "
    "statistics, storm_cells, summarize, values"
)
UTC = dt.timezone.utc  # noqa: UP017 - the script also runs on the python3 of a Mac, which is older than 3.11
#: Claude Code puts a tool result that exceeds its limit in a file and answers with this notice; no Read tool to open it
SPILL_RE = re.compile(r"^Error: result \(([\d,]+) characters\) exceeds maximum allowed")
#: a tool answer the server itself cut to its size budget names it in a warning of its `metadata`: `{"code":
#: "answer-truncated", "message": "The answer was cut to stay within 40,000 characters: 49 of 57 rows ..."}`
TRUNCATED_RE = re.compile(
    r'"code"\s*:\s*"answer-truncated"|The answer was cut to stay within [\d,]+ characters'
    # the note of an answer that is still over the budget where it cannot be cut further (`budget._head(honest=True)`),
    # and the one that says the `with_metadata` block was left out (`budget._block_left_out`)
    r"|The answer was cut as far as it goes and is still over [\d,]+ characters"
    r"|was left out to stay within [\d,]+ characters"
)
#: the same warning in the header of a compact answer, a line of its own (matched on the text of the answer, not on its
#: JSON string, where the lines are `\n`)
TRUNCATED_COMPACT_RE = re.compile(r"^# warning answer-truncated: ", re.MULTILINE)
#: the note of a cut answer: a JSON string that starts with this sentence (in a warning with rows, or in the
#: `warnings` of the `metadata` block of a `coverage` or `glossary` answer), up to the closing quote
TRUNCATED_NOTE_RE = re.compile(
    r"(?:The answer was cut (?:to stay within|as far as it goes and is still over) [\d,]+ characters"
    r"|The `with_metadata` block \([\d,]+ characters\) was left out to stay within [\d,]+ characters)"
    r'(?:[^"\\\n]|\\.)*'
)
#: a forecast answer that starts at the current hour says so: a warning `forecast-from-now` in the JSON, or the sentence
#: `Forecast: ...` before the rows of a CSV
FORECAST_JSON_RE = re.compile(r'"code"\s*:\s*"forecast-from-now"\s*,\s*"message"\s*:\s*"((?:[^"\\]|\\.)*)"')
FORECAST_CSV_RE = re.compile(r"Forecast: ((?:(?!\\n|\n).)*)")
#: ... or a line `# warning forecast-from-now: ...` in the header of a compact answer (GH-4445)
FORECAST_COMPACT_RE = re.compile(r"^# warning forecast-from-now: (.*)$", re.MULTILINE)
#: Claude Code 2.1.311 answers a large result of a tool with this notice and a preview of its first 2 KB, and no count
#: of characters: `<persisted-output>\nOutput too large (57.2KB). Full output saved to: ...\n\nPreview (first 2KB):`
SPILL_PERSISTED_RE = re.compile(r"^\s*<persisted-output>\s*Output too large \(([\d.,]+)\s*([KMG]?B)\)")
#: the size units of that notice, in bytes (1024 each): a result is mostly ASCII, so bytes stand for characters
SPILL_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}
#: a short tool result that talks of a file it was saved to, in words bench.py does not know: reported, not trusted
SPILL_HINT = re.compile(r"saved|too large|exceeds", re.IGNORECASE)
SPILL_FILE = re.compile(r"/tool-results/|\.(?:txt|json)\b", re.IGNORECASE)
HOSTED_MCP_URL = "https://wetterdienst.eobs.org/mcp/v1"
SAFE_LABEL = re.compile(r"^[A-Za-z0-9._+\-]{1,60}$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_]{1,40}$")
SAFE_URL = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?$")


# ---------------------------------------------------------------------------------------------- files and hashes


def load_cases(path: Path = CASES_PATH) -> dict[str, Any]:
    """Read the cases file."""
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value: Any) -> str:  # noqa: ANN401
    """Hash a JSON value by its canonical text, 12 hex digits."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def prompt_version() -> str:
    """Hash the prompt template and the tool names it lists: a changed prompt makes two runs incomparable."""
    return hashlib.sha256(PROMPT_PATH.read_bytes() + PROMPT_TOOLS.encode()).hexdigest()[:8]


def hashes(data: dict[str, Any]) -> dict[str, Any]:
    """Hash the whole file, each case, and the prompt."""
    return {
        "cases_file": digest(data),
        "defaults": digest(data.get("defaults", {})),
        "logic": LOGIC_VERSION,
        "prompt": prompt_version(),
        "cases": {case["id"]: digest(case) for case in data["cases"]},
    }


def find_case(data: dict[str, Any], case_id: str) -> dict[str, Any]:
    """Find a case by id."""
    for case in data["cases"]:
        if case["id"] == case_id:
            return case
    msg = f"no case {case_id!r}"
    raise SystemExit(msg)


def render_prompt(case: dict[str, Any], today: str, tools: str = PROMPT_TOOLS) -> str:
    """Fill the prompt template for one case."""
    template = PROMPT_PATH.read_text(encoding="utf-8")
    return template.format(today=today, question=case["question"], max_steps=case["max_steps"], tools=tools)


# ------------------------------------------------------------------------------------------------ matching calls


def _elements(value: Any) -> list[Any]:  # noqa: ANN401
    """Split an argument into what it names: a list's items, or the parts of a comma-separated string."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and "," in value:
        return [value, *[part.strip() for part in value.split(",")]]
    return [value]


def _same(a: Any, b: Any) -> bool:  # noqa: ANN401
    """Compare an argument with a literal: strings ignoring case, numbers and booleans by value."""
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def rule_holds(value: Any, rule: Any) -> bool:  # noqa: ANN401, C901
    """Tell whether an argument's value satisfies a rule: a literal, `any_of`, `regex`, `between`, present, absent."""
    if isinstance(rule, dict):
        if rule.get("absent"):
            return value is None
        if rule.get("present"):
            return value is not None
        if value is None:
            return False
        items = _elements(value)
        if "on_date" in rule:
            return any(_on_date(str(item), rule["on_date"]) for item in items)
        if "any_of" in rule:
            return any(_same(item, wanted) for item in items for wanted in rule["any_of"])
        if "regex" in rule:
            return any(re.search(rule["regex"], str(item)) for item in items)
        if "between" in rule:
            low, high = rule["between"]
            for item in items:
                try:
                    if low <= float(item) <= high:
                        return True
                except (TypeError, ValueError):
                    continue
            return False
        return False
    if value is None:
        return False
    return any(_same(item, rule) for item in _elements(value))


def call_matches(
    call: dict[str, Any],
    match: dict[str, Any],
    defaults: dict[str, Any],
    *,
    default_ok: Any = True,  # noqa: ANN401
) -> bool:
    """Tell whether a logged call satisfies a match: its tool, whether it succeeded, and its argument rules.

    An argument the call left out counts as its default (`defaults` of the cases file), so that `alerts()` is
    the same call as `alerts(granularity="community")`.
    """
    tools = match["tool"] if isinstance(match["tool"], list) else [match["tool"]]
    if call["tool"] not in tools:
        return False
    if match.get("ok", default_ok) is True and not call["ok"]:
        return False
    given = call["arguments"]
    fallback = defaults.get(call["tool"], {})
    return all(rule_holds(given.get(arg, fallback.get(arg)), rule) for arg, rule in match.get("args", {}).items())


def _bound(text: str, *, end: bool) -> dt.datetime:
    """Turn a year, month, date or instant of a `timestamp` into the start or the end of what it names."""
    text = text.strip().replace("Z", "+00:00")
    if re.fullmatch(r"\d{4}", text):
        year = int(text) + (1 if end else 0)
        return dt.datetime(year, 1, 1, tzinfo=UTC)
    if re.fullmatch(r"\d{4}-\d{2}", text):
        year, month = int(text[:4]), int(text[5:])
        if end:
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return dt.datetime(year, month, 1, tzinfo=UTC)
    moment = dt.datetime.fromisoformat(text)
    moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    if end and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return moment + dt.timedelta(days=1)
    return moment


def _span(text: str) -> tuple[dt.datetime, dt.datetime] | None:
    """Turn a `timestamp` argument (a date, a year, an instant or an interval of them) into its start and end.

    A date, month or year runs to the end of what it names; an instant is a point, and so is the end of an
    interval written as an instant (`2025-12-26T00:00:00Z/2025-12-26T23:59:59Z` ends at 23:59:59).
    """
    first, sep, second = text.partition("/")
    try:
        return _bound(first, end=False), _bound(second if sep else first, end=True)
    except ValueError:
        return None


def _on_date(timestamp: str, day: str) -> bool:
    """Tell whether a `timestamp` argument reaches into a day: an interval overlaps it, an instant falls on it."""
    span = _span(timestamp)
    if span is None:
        return False
    start, end = _bound(day, end=False), _bound(day, end=True)
    if span[0] == span[1]:
        return start <= span[0] < end
    return span[0] < end and span[1] > start


def window_days(timestamp: Any) -> float:  # noqa: ANN401
    """Tell how many days a `timestamp` argument spans; no timestamp (the server's default window) is unbounded."""
    span = _span(str(timestamp)) if timestamp else None
    if span is None:
        return math.inf
    return (span[1] - span[0]).total_seconds() / 86400


# ------------------------------------------------------------------------------------------------- transcripts


def _flatten(content: Any) -> str:  # noqa: ANN401
    """Turn the content of a tool result into text: a string, or the text of its blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) and b.get("type") == "text" else "" for b in content)
    return ""


#: the first line of an answer in the compact format of the tools (GH-4445): `# wetterdienst-compact/1 values`
COMPACT_FIRST = "# wetterdienst-compact/"
#: `retrieved: 2026-11-25T22:48Z (source updated 2026-11-25T08:45Z)`, the second part only where the source states it
_COMPACT_RETRIEVED_RE = re.compile(r"^(\S+)(?: \(source updated (\S+)\))?$")
#: `producer: wetterdienst 0.199.0, doi 10.5281/zenodo.3960624`
_COMPACT_PRODUCER_RE = re.compile(r"^(\S+) (\S+?),")


def compact_text(text: str) -> str | None:
    """Give the compact answer a tool result holds, or None where it holds none.

    The text of the result is the answer itself, or the JSON `{"result": "<the answer>"}` a client hands over as the
    structured content of the tool.
    """
    stripped = text.lstrip()
    if stripped.startswith(COMPACT_FIRST):
        return stripped
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            return None
        inner = data.get("result") if isinstance(data, dict) else None
        if isinstance(inner, str) and inner.startswith(COMPACT_FIRST):
            return inner
    return None


def _compact_cells_raw(line: str) -> list[tuple[str, bool]]:
    """Split a row of a table into `(text, quoted)`: a cell is a JSON string (it starts with a quote) or a bare text.

    A quoted cell is read as the text it holds; `quoted` tells it from a bare one, which an empty cell (a value that is
    not there) and a number are.
    """
    cells: list[tuple[str, bool]] = []
    i = 0
    while True:
        if line.startswith('"', i):
            j = i + 1
            while line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            cells.append((json.loads(line[i : j + 1]), True))
            i = j + 1
        else:
            j = line.find(",", i)
            j = len(line) if j < 0 else j
            cells.append((line[i:j], False))
            i = j
        if i >= len(line):
            return cells
        i += 1  # the comma
        if i == len(line):
            cells.append(("", False))
            return cells


def _compact_cells(line: str) -> list[str]:
    """Split a row of a table: a cell is a JSON string (it starts with a quote) or runs to the next comma.

    A quoted cell is read as the text it holds, so an empty cell (a value that is not there) and a quoted empty text
    are not told apart here, as they are not by a reader of the numbers (`_compact_cells_raw` tells them).
    """
    return [text for text, _ in _compact_cells_raw(line)]


def _compact_word(text: str, i: int) -> tuple[str, int]:
    """Read a word of a heading at `i`: a JSON string, or the text up to the next space."""
    if text.startswith('"', i):
        j = i + 1
        while text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        return json.loads(text[i : j + 1]), j + 1
    j = text.find(" ", i)
    j = len(text) if j < 0 else j
    return text[i:j], j


def _compact_values_heading(heading: str) -> tuple[str, str, str | None, str | None] | None:
    """Read `values <resolution>/<dataset> station=<id> parameter=<name>`: the last two words are optional.

    Gives (resolution, dataset, station, parameter), None for a heading that is no table of values. A station is not
    in the heading of a table that has a `station_id` column (a sorted answer of several stations); the parameter is
    only where a sorted answer has a table for each. The table of an estimate (`interpolate`, `summarize`) is the
    series of a point: `point=<id>` stands where `station=` does, and is read as the station, the id the JSON of the
    estimate gives its rows.
    """
    if not heading.startswith("values "):
        return None
    try:
        if heading.startswith('"', 7):
            resolution, i = _compact_word(heading, 7)
            if not heading.startswith("/", i):
                return None
            i += 1
        else:
            i = heading.index("/", 7)
            resolution, i = heading[7:i], i + 1
        dataset, i = _compact_word(heading, i)
        station = parameter = None
        if heading.startswith(" station=", i):
            station, i = _compact_word(heading, i + len(" station="))
        elif heading.startswith(" point=", i):
            station, i = _compact_word(heading, i + len(" point="))
        if heading.startswith(" parameter=", i):
            parameter, i = _compact_word(heading, i + len(" parameter="))
        return (resolution, dataset, station, parameter) if i == len(heading) else None
    except (ValueError, IndexError):
        return None


def _compact_value(raw: str) -> str:
    """Read the value of a header line: the text itself, or the JSON string it is written as where it has to be."""
    return json.loads(raw) if raw.startswith('"') else raw


def parse_compact(text: str) -> dict[str, Any] | None:
    """Read an answer in the compact format into its parts, or give None where the text is none.

    `{"version", "tool", "header", "tables", "end"}`: `header` is a list of `(key, value)` (a warning is the key
    `warning <code>`), a table is `{"heading", "attrs", "columns", "rows"}` with every cell text (an empty cell is
    `""`: no value), `end` the text after `# end `. Standard library only, so that a benchmark run reads what the
    server answered without the package: the grammar is that of `docs/usage/compact.md`.
    """
    body = compact_text(text)
    if body is None:
        return None
    try:
        return _parse_compact_body(body)
    except (ValueError, IndexError):
        # a text that is cut or malformed (a quote that is never closed) is no answer to read
        return None


def _parse_compact_body(body: str) -> dict[str, Any] | None:
    """Read the text of `parse_compact`, which turns what it raises into None."""
    lines = body.split("\n")
    first = lines[0].removeprefix(COMPACT_FIRST).split(" ", 1)
    if len(first) != 2 or not first[0].isdigit():
        return None
    doc: dict[str, Any] = {"version": first[0], "tool": first[1].strip(), "header": [], "tables": [], "end": None}
    blocks: list[list[str]] = [[]]
    for line in lines[1:]:
        if line == "":
            blocks.append([])
        else:
            blocks[-1].append(line)
    for index, block in enumerate(blocks):
        if not block:
            continue
        if index == 0:
            doc["header"] = [_compact_line(line) for line in block]
        elif block[0].startswith("## "):
            doc["tables"].append(_compact_table(block))
        elif block[0].startswith("# end "):
            doc["end"] = block[0].removeprefix("# end ")
    return doc


def _compact_line(line: str) -> tuple[str, str]:
    """Read a line `# key: value` of a header or of a table's attributes."""
    key, _, value = line.removeprefix("# ").partition(": ")
    return key, _compact_value(value)


def _compact_table(block: list[str]) -> dict[str, Any]:
    """Read a table: its heading, the attributes under it, its column line and its rows."""
    table: dict[str, Any] = {
        "heading": block[0][3:],
        "attrs": [],
        "columns": [],
        "rows": [],
        "raw_attrs": [],
        "raw_rows": [],
    }
    rest = block[1:]
    while rest and rest[0].startswith("# "):
        line = rest.pop(0)
        table["attrs"].append(_compact_line(line))
        # the value as written, which tells a quoted text from a bare number (`compact_station_rows`)
        table["raw_attrs"].append((line.removeprefix("# ").partition(": ")[0], line.partition(": ")[2]))
    if rest:
        table["columns"] = _compact_cells(rest[0])
        table["rows"] = [_compact_cells(row) for row in rest[1:]]
        table["raw_rows"] = [_compact_cells_raw(row) for row in rest[1:]]
    return table


def compact_metadata(doc: dict[str, Any]) -> dict[str, Any]:
    """Give the parts of the `metadata` block a compact answer has: when it was made, the data's date, the version."""
    header = dict(doc["header"])
    meta: dict[str, Any] = {}
    retrieved = _COMPACT_RETRIEVED_RE.match(header.get("retrieved", ""))
    if retrieved:
        meta["retrieved_at"] = retrieved.group(1)
        meta["data_updated_at"] = retrieved.group(2)
    producer = _COMPACT_PRODUCER_RE.match(header.get("producer", ""))
    if producer:
        meta["producer"] = {"name": producer.group(1), "version": producer.group(2)}
    return meta


def compact_stations(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Give the stations of the `stations` table of a compact answer, one dict of its columns for each.

    A column the table lifted into an attribute (`# dataset: climate_summary`, the same value in every row) is in each
    dict as the column it is; a column the table lacks is not in the dicts (null in the JSON).
    """
    table = next((t for t in doc["tables"] if t["heading"] == "stations"), None)
    if table is None:
        return []
    lifted = {key: value for key, value in table["attrs"] if key not in table["columns"]}
    return [
        {**lifted, **dict(zip(table["columns"], row))}  # noqa: B905 - python 3.9 has no `strict`
        for row in table["rows"]
    ]


#: the keys of a station row of the JSON of `stations`, in its order; a column is named as its key but `elevation_m` and
#: `distance_km`, whose units are in the names
_STATION_KEYS = (
    "resolution",
    "dataset",
    "station_id",
    "start_timestamp",
    "end_timestamp",
    "latitude",
    "longitude",
    "elevation",
    "name",
    "region",
    "wmo_id",
    "wigos_id",
    "icao_id",
)
_STATION_UNITS = {"elevation_m": "elevation", "distance_km": "distance"}
_STATION_NUMBERS = frozenset({"latitude", "longitude", "elevation", "distance"})
_STATION_STAMPS = frozenset({"start_timestamp", "end_timestamp"})
#: the keys that are text whatever a cell looks like; the provider's own columns are told by a quote
_STATION_TEXT = frozenset({"resolution", "dataset", "station_id", "name", "region", "wmo_id", "wigos_id", "icao_id"})
#: how the station table writes a start or an end: a date (midnight UTC) or a time to the minute, with more where it has
_COMPACT_STAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2})(?::(\d{2})(?:\.(\d+))?)?Z)?$")


def _station_stamp(text: str) -> str:
    """Write a start or an end as the JSON has it, `1937-01-01T00:00:00.000000+00:00`: UTC, with microseconds."""
    found = _COMPACT_STAMP_RE.match(text)
    if not found:
        return text
    day, minute, second, fraction = found.groups()
    return f"{day}T{minute or '00:00'}:{second or '00'}.{(fraction or '').ljust(6, '0')}+00:00"


def _station_value(key: str, text: str, *, quoted: bool) -> Any:  # noqa: ANN401
    """Read a cell of the table of stations as the JSON's field: None for an empty cell, a number, a text, a stamp.

    The provider's own columns hold what the writer made of them: a bare cell is a bool or a number where it reads as
    one, a quoted cell is a text (`climate_id` `"1012710"`).
    """
    if text == "" and not quoted:
        return None
    if key in _STATION_NUMBERS:
        return float(text)
    if key in _STATION_STAMPS:
        return _station_stamp(text)
    if key in _STATION_TEXT or quoted:
        return text
    if text in ("true", "false"):
        return text == "true"
    try:
        return int(text) if re.fullmatch(r"-?\d+", text) else float(text)
    except ValueError:
        return text


def compact_station_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Give the stations of a compact `stations` answer as the rows of its JSON: the same keys and values.

    A row has the keys of a station of the JSON (`resolution`, `dataset`, `station_id`, `start_timestamp`,
    `end_timestamp`, `latitude`, `longitude`, `elevation`, `name`, `region`, `wmo_id`, `wigos_id`, `icao_id`), then the
    provider's own columns (those the text lifted into the heading first: the order of the JSON's own columns is not
    kept), then `distance` of a search by place. A number is a number (a provider's own column too,
    where its cell is bare), a text is a text (a quoted cell), a start and an end are written as the JSON writes them. A
    column the answer leaves out (empty in every row) is None for the standard keys; of the provider's own it is not a
    key of the rows, which the answer does not name (`docs/usage/compact.md`).
    """
    table = next((t for t in doc["tables"] if t["heading"] == "stations"), None)
    if table is None:
        return []
    columns = [_STATION_UNITS.get(name, name) for name in table["columns"]]
    lifted = {
        _STATION_UNITS.get(key, key): (_compact_value(raw), raw.startswith('"'))
        for key, raw in table["raw_attrs"]
        if _STATION_UNITS.get(key, key) not in columns
    }
    rows = []
    for cells in table["raw_rows"]:
        made = {key: _station_value(key, text, quoted=quoted) for key, (text, quoted) in lifted.items()}
        made.update({key: _station_value(key, text, quoted=quoted) for key, (text, quoted) in zip(columns, cells)})  # noqa: B905 - python 3.9 has no `strict`
        row = {key: made.get(key) for key in _STATION_KEYS}
        row.update({key: value for key, value in made.items() if key not in _STATION_KEYS and key != "distance"})
        if "distance" in made:
            row["distance"] = made["distance"]
        rows.append(row)
    return rows


_COMPACT_BASIS_NOTES = (" (all rows)", " (periods that differ are listed after the table)")
_COMPACT_BASIS_WORD = r'(?:"(?:[^"\\]|\\.)*"|[^\s,="]+)'


def compact_basis(text: str | None) -> tuple[float | None, list[str]]:
    """Read a `basis` cell of an estimate, `<distance>@<id>+<id>`: the distance (none if empty) and the station ids.

    An id that is not plain is a JSON string. No text, or a text that is no basis, is no distance and no stations.
    """
    if not text or "@" not in text:
        return None, []
    distance, _, rest = text.partition("@")
    ids: list[str] = []
    i = 0
    while i < len(rest):
        if rest.startswith('"', i):
            j = i + 1
            while rest[j] != '"':
                j += 2 if rest[j] == "\\" else 1
            ids.append(json.loads(rest[i : j + 1]))
            i = j + 1
        else:
            j = rest.find("+", i)
            j = len(rest) if j < 0 else j
            ids.append(rest[i:j])
            i = j
        i += 1  # the plus
    try:
        return (float(distance) if distance else None), ids
    except ValueError:
        return None, []


def _compact_basis_defaults(table: dict[str, Any], names: list[str]) -> dict[str, str | None]:
    """Read the default basis of each column of a table of an estimate.

    `basis` is every column's, `basis_by_column` lists those that have one (a column that is not listed has none).
    """
    out: dict[str, str | None] = dict.fromkeys(names)
    for key, text in table["attrs"]:
        if key not in ("basis", "basis_by_column"):
            continue
        value = text
        for note in _COMPACT_BASIS_NOTES:
            value = value.removesuffix(note)
        if key == "basis":
            out = dict.fromkeys(names, value)
            continue
        word = _COMPACT_BASIS_WORD
        for name, basis in re.findall(rf"({word})=({word})", value):
            out[_compact_value(name)] = _compact_value(basis)
    return out


def _compact_made_from(
    tool: str, default: str | None, name: str, stamp: str, periods: list[list[str]]
) -> dict[str, Any]:
    """Give what a reading of an estimate was made from, as the JSON of its tool has it.

    The basis is the default of the column, or that of the period (a row of the table of exceptions: the columns it
    holds, `all` or names joined by `|`, from one stamp to another) that holds the reading.
    """
    basis = default
    for columns_of, first, last, flagged in periods:
        if (columns_of == "all" or name in columns_of.split("|")) and first <= stamp <= last:
            basis = flagged
    distance, ids = compact_basis(basis)
    if tool == "interpolate":
        return {"distance_mean": distance, "taken_station_ids": ids}
    return {"distance": distance, "taken_station_id": ids[0] if ids else None}


def compact_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Give the values of a compact answer as the rows of the JSON of `values`, in long shape.

    A row is `station_id`, `resolution`, `dataset`, `parameter`, `timestamp` (as the table writes it: UTC, a date for a
    table of whole days), `value` (a number) for each cell that has one. The parameter is the text of its column before
    the first `(`, which is where the unit begins. The station is the one of the heading, or the `station_id` column of
    a table of a sorted answer that lists several. The quality flags are not read: no consumer here asks for them.

    The answer of `interpolate` or `summarize` has the tables of a point (`point=<id>`): its rows are those of the JSON
    of the tool, with what each reading was made from read off its `basis` (the default of the table, or the period of
    the table of exceptions the reading is in): `distance_mean` and `taken_station_ids` (a list) for `interpolate`,
    `distance` and `taken_station_id` (the id or None) for `summarize`.

    The answer of `stations` is read as the rows of its JSON, `compact_station_rows`: the same keys.
    """
    if doc["tool"] == "stations":
        return compact_station_rows(doc)
    rows: list[dict[str, Any]] = []
    exceptions = {
        "values " + t["heading"].removeprefix("basis ").removesuffix(" (exceptions)"): t
        for t in doc["tables"]
        if t["heading"].startswith("basis ") and t["heading"].endswith(" (exceptions)")
    }
    for table in doc["tables"]:
        found = _compact_values_heading(table["heading"])
        if not found or not table["columns"]:
            continue
        resolution, dataset, station, _ = found
        columns = table["columns"]
        offset = 1 if columns[0] == "station_id" else 0
        names = [c.partition("(")[0] for c in columns[offset + 1 :]]
        estimate = doc["tool"] in ("interpolate", "summarize")
        bases = _compact_basis_defaults(table, names) if estimate else {}
        periods = exceptions.get(table["heading"], {"rows": []})["rows"] if estimate else []
        for row in table["rows"]:
            who = row[0] if offset else station
            for name, cell in zip(names, row[offset + 1 :]):  # noqa: B905 - python 3.9 has no `strict`
                if cell == "":
                    continue
                try:
                    value = float(cell)
                except ValueError:
                    continue
                made = {
                    "station_id": who,
                    "resolution": resolution,
                    "dataset": dataset,
                    "parameter": name,
                    "timestamp": row[offset],
                    "value": value,
                }
                if estimate:
                    made.update(_compact_made_from(doc["tool"], bases.get(name), name, row[offset], periods))
                rows.append(made)
    return rows


def result_metadata(text: str) -> dict[str, Any]:
    """Parse a tool result and give its `metadata` block, whatever the layout of the JSON (compact, pretty, wrapped).

    An answer in the compact format has the parts of the block its header names (`compact_metadata`).
    """
    doc = parse_compact(text)
    if doc is not None:
        return compact_metadata(doc)
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    inner = data.get("result") if isinstance(data.get("result"), dict) else data
    meta = inner.get("metadata") if isinstance(inner.get("metadata"), dict) else data.get("metadata")
    return meta if isinstance(meta, dict) else {}


def listed_stations(text: str) -> list[dict[str, Any]]:
    """Give the stations a `stations` result lists (id, name, position), at most 200 of them."""
    doc = parse_compact(text)
    if doc is not None:
        return [
            {
                "id": s.get("station_id"),
                "name": s.get("name"),
                "lat": float(s["latitude"]) if s.get("latitude") else None,
                "lon": float(s["longitude"]) if s.get("longitude") else None,
            }
            for s in compact_stations(doc)[:200]
        ]
    try:
        data = json.loads(text)
    except ValueError:
        return []
    inner = data.get("result") if isinstance(data, dict) and isinstance(data.get("result"), dict) else data
    rows = inner.get("stations") if isinstance(inner, dict) else None
    if not isinstance(rows, list):
        return []
    return [
        {"id": r.get("station_id"), "name": r.get("name"), "lat": r.get("latitude"), "lon": r.get("longitude")}
        for r in rows[:200]
        if isinstance(r, dict)
    ]


def spilled_chars(text: str) -> int | None:
    """Tell the size in characters of a result Claude Code saved to a file, from the notice it answered with, or None.

    The older notice gives the characters (`result (358,696 characters) exceeds maximum allowed`). The newer one
    (`<persisted-output>`, seen with 2.1.311) gives a rounded size in bytes with a unit (`Output too large (57.2KB)`),
    which is converted with 1024 per unit: an estimate, a little above the characters of a result with non-ASCII text.
    """
    old = SPILL_RE.match(text)
    if old:
        return int(old.group(1).replace(",", ""))
    new = SPILL_PERSISTED_RE.match(text)
    if new:
        return round(float(new.group(1).replace(",", "")) * SPILL_UNITS[new.group(2)])
    return None


def invalid_reason(servers: list[dict[str, Any]] | None, listed: list[str], prefix: str) -> str | None:
    """Say why a run says nothing about the model: the server was not connected or offered no tool.

    The transcript says it in its init record (`mcp_servers`, `tools`); one without that record says nothing either.
    """
    if servers is None:
        return "the transcript has no init record (`claude` ended before it started)"
    name = prefix.removeprefix("mcp__").removesuffix("__")
    found = [s for s in servers if s.get("name") == name]
    if not found:
        return f"the server {name!r} is not among the MCP servers of the session"
    if found[0].get("status") != "connected":
        return f"the server {name!r} was {found[0].get('status')!r}, not connected"
    if not any(tool.startswith(prefix) for tool in listed):
        return f"the server {name!r} offered no tool"
    return None


def parse_transcript(path: Path, server: str) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Read a transcript into the calls of the server's tools, the harness calls, the answer and the sizes.

    `server` is the prefix of the server's tool names, e.g. `mcp__wetterdienst__`. Every other tool the agent
    called (Bash, WebFetch, Read, ...) is listed in `other_tools`: for a benchmark that is a violation.
    """
    calls: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    searches: list[Any] = []
    search_ids: dict[str, int] = {}
    search_chars = 0
    other_tools: list[str] = []
    attachments: Counter[str] = Counter()
    requests: dict[str, dict[str, Any]] = {}
    answer = ""
    result_line: dict[str, Any] = {}
    listed: list[str] = []
    versions: set[str] = set()
    model = None
    servers: list[dict[str, Any]] | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            continue
        kind = record.get("type")
        if kind == "system" and record.get("subtype") == "init":
            listed = record.get("tools") or []
            model = record.get("model")
            servers = record.get("mcp_servers")
        elif kind == "attachment":
            attached = record.get("attachment") or {}
            attachments[attached.get("type", "?")] += 1
        elif kind == "result":
            result_line = record
        elif kind in {"assistant", "user"}:
            message = record.get("message") or {}
            content = message.get("content")
            if kind == "assistant":
                model = model or message.get("model")
                usage = message.get("usage")
                key = message.get("id") or record.get("requestId") or str(len(requests))
                if usage and key not in requests:
                    requests[key] = usage
            if not isinstance(content, list):
                continue
            for block in content:
                btype = block.get("type")
                if btype == "text" and kind == "assistant":
                    answer = block.get("text", "")
                elif btype == "tool_use":
                    name = block.get("name", "")
                    if name.startswith(server):
                        call = {
                            "n": len(calls) + 1,
                            "tool": name[len(server) :],
                            "arguments": block.get("input") or {},
                            "ok": True,
                            "answered": False,
                            "result_chars": 0,
                            "result_head": "",
                        }
                        calls.append(call)
                        by_id[block["id"]] = call
                    elif name == "ToolSearch":
                        searches.append(block.get("input"))
                        search_ids[block["id"]] = len(searches)
                    elif name not in HARNESS_TOOLS:
                        other_tools.append(name)
                elif btype == "tool_result":
                    call = by_id.get(block.get("tool_use_id"))
                    if call is not None:
                        text = _flatten(block.get("content"))
                        call["answered"] = True
                        call["answered_at"] = record.get("timestamp")
                        call["result_chars"] = len(text)
                        call["result_head"] = text[:1500]
                        call["ok"] = not block.get("is_error", False)
                        spill = spilled_chars(text)
                        if spill is not None:
                            # the result is in a file the tested agent cannot open: the notice is what it got, and the
                            # call read nothing, whatever `is_error` says
                            call["spilled"] = True
                            call["ok"] = False
                            call["result_chars"] = spill
                        elif len(text) < 2500 and SPILL_HINT.search(text) and SPILL_FILE.search(text):
                            call["spill_unrecognised"] = True
                        # a compact answer reaches the model as it is or in the JSON string of the structured content:
                        # its header lines are read as they are written
                        body = compact_text(text) or text
                        if TRUNCATED_RE.search(text) or TRUNCATED_COMPACT_RE.search(body):
                            call["truncated"] = True
                            note = TRUNCATED_NOTE_RE.search(body)
                            call["truncated_note"] = note.group(0).replace('\\"', '"')[:700] if note else None
                        if call["tool"] == "values":
                            found = FORECAST_JSON_RE.search(text)
                            if found:
                                call["forecast_note"] = found.group(1).replace('\\"', '"')
                            elif found := FORECAST_COMPACT_RE.search(body):
                                call["forecast_note"] = _compact_value(found.group(1))
                            elif found := FORECAST_CSV_RE.search(text):
                                call["forecast_note"] = found.group(1).strip()
                        meta = result_metadata(text)
                        call["data_updated_at"] = meta.get("data_updated_at")
                        call["retrieved_at"] = meta.get("retrieved_at")
                        if (meta.get("producer") or {}).get("version"):
                            versions.add(meta["producer"]["version"])
                        if call["tool"] == "stations":
                            call["stations"] = listed_stations(text)
                    elif block.get("tool_use_id") in search_ids:
                        search_chars += len(json.dumps(block.get("content"), ensure_ascii=False))
    if result_line.get("result"):
        answer = result_line["result"]
    contexts = [
        usage.get("input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        for usage in requests.values()
    ]
    output = sum(usage.get("output_tokens", 0) for usage in requests.values())
    total = sum(contexts) + output
    final = result_line.get("usage")
    if final:
        # headless: the result line carries the totals of the whole session; the usage of a streamed message is
        # the one at its start, whose output tokens are not yet counted
        output = final.get("output_tokens", 0)
        total = (
            final.get("input_tokens", 0)
            + final.get("cache_creation_input_tokens", 0)
            + final.get("cache_read_input_tokens", 0)
            + output
        )
    for call in calls:
        if not call["answered"]:
            # a call the run ended on (a budget stop, a timeout): it is a step, no read, and meets no checkpoint
            call["ok"] = False
            call["unanswered"] = True
    for position, call in enumerate(calls):
        if call.get("truncated"):
            after = calls[position + 1] if position + 1 < len(calls) else None
            call["after_cut"] = (
                {"n": after["n"], "tool": after["tool"], "arguments": after["arguments"]} if after else None
            )
    invalid = invalid_reason(servers, listed, server)
    sizes = [call["result_chars"] for call in calls]
    return {
        "invalid": invalid is not None,
        "invalid_reason": invalid,
        "spilled_calls": sum(1 for c in calls if c.get("spilled")),
        "spill_unrecognised_calls": sum(1 for c in calls if c.get("spill_unrecognised")),
        "truncated_calls": sum(1 for c in calls if c.get("truncated")),
        "unanswered_calls": sum(1 for c in calls if c.get("unanswered")),
        "calls": calls,
        "steps": len(calls),
        "tool_searches": len(searches),
        "tools_deferred": bool(searches) or "ToolSearch" in listed,
        "tool_search_result_chars": search_chars,
        "other_tools": other_tools,
        "answer": answer.strip(),
        "model": model,
        "server_versions": sorted(versions),
        "tool_result_chars_sum": sum(sizes),
        "tool_result_chars_max": max(sizes, default=0),
        "output_tokens": output,
        "context_tokens_first": contexts[0] if contexts else None,
        "context_tokens_last": contexts[-1] if contexts else None,
        "total_tokens": total,
        "end": result_line.get("subtype"),
        "terminal_reason": result_line.get("terminal_reason"),
        "cost_usd": result_line.get("total_cost_usd"),
        "duration_ms": result_line.get("duration_ms"),
        "context_attachments": dict(attachments),
    }


def evaluate(case: dict[str, Any], run: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    """Count what a transcript allows: steps, ordered checkpoints, forbidden behaviours."""
    calls = run["calls"]
    position = 0
    met: list[str] = []
    missed: list[str] = []
    for checkpoint in case["checkpoints"]:
        # an `any_order` checkpoint is met by any call of the run and does not move the walk
        unordered = bool(checkpoint.get("any_order"))
        for index in range(0 if unordered else position, len(calls)):
            if calls[index].get("unanswered"):
                continue
            if any(call_matches(calls[index], match, defaults) for match in checkpoint["match"]):
                met.append(checkpoint["id"])
                if not unordered:
                    position = index
                break
        else:
            missed.append(checkpoint["id"])
    violations = [f"non-wetterdienst-tool:{name}" for name in dict.fromkeys(run["other_tools"])]
    for item in case.get("forbidden", []):
        if item["kind"] == "call":
            window = item.get("window_days_over")
            hit = any(
                call_matches(call, item["match"], defaults, default_ok="any")
                and (window is None or window_days(call["arguments"].get("timestamp")) > window)
                for call in calls
            )
        elif item["kind"] == "repeat":
            same = Counter(json.dumps(c["arguments"], sort_keys=True) for c in calls if c["tool"] == item["tool"])
            hit = max(same.values(), default=0) > item["max_identical"]
        else:
            hit = bool(re.search(item["regex"], run["answer"]))
        if hit:
            violations.append(item["id"])
    first_met = bool(case["checkpoints"]) and case["checkpoints"][0]["id"] in met
    steps = run["steps"]
    return {
        "steps": steps,
        "max_steps": case["max_steps"],
        "within_steps": 1 <= steps <= case["max_steps"],
        "checkpoints": {
            "k": len(met),
            "n": len(case["checkpoints"]),
            "met": met,
            "first_missed": missed[0] if missed else None,
        },
        "first_checkpoint_met": first_met,
        "violations": violations,
        "mechanical_pass": 1 <= steps <= case["max_steps"] and first_met and not run.get("invalid"),
        "format_violation": format_violation(case, run["answer"]),
        "mechanical_facts": {
            fact["id"]: network_serves(run, fact)
            for fact in case.get("facts", [])
            if fact["kind"] == "network_serves_place"
        },
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Give the distance between two points on the earth in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def network_serves(run: dict[str, Any], fact: dict[str, Any]) -> dict[str, Any]:
    """Check a claim that a network serves a place against the stations the subject itself got listed.

    A `stations` call of the run that listed a station within `radius_km` of one of the `places` shows that its provider
    and network serve the place; the claim holds when the answer names the provider or the network of such a call.
    """
    near = []
    for call in run["calls"]:
        if call["tool"] != "stations" or not call["ok"]:
            continue
        for station in call.get("stations") or []:
            if station.get("lat") is None or station.get("lon") is None:
                continue
            for place in fact["places"]:
                km = haversine_km(station["lat"], station["lon"], place["latitude"], place["longitude"])
                if km <= fact["radius_km"]:
                    near.append(
                        {
                            "provider": call["arguments"].get("provider"),
                            "network": call["arguments"].get("network"),
                            "station": station["id"],
                            "name": station["name"],
                            "place": place["name"],
                            "km": round(km),
                        }
                    )
    answer = run["answer"]
    named = [
        n
        for n in near
        if any(re.search(rf"(?i)\b{re.escape(str(n[k]))}\b", answer) for k in ("provider", "network") if n[k])
    ]
    return {"ok": bool(named), "named": named[:5], "stations_near": near[:5]}


# ----------------------------------------------------------------------------------- aggregates and comparison


def fisher_two_sided(a: int, n1: int, b: int, n2: int) -> float:
    """Fisher's exact test, two-sided: the chance of a split of passes between two runs at least this uneven."""
    total, passes = n1 + n2, a + b

    def probability(x: int) -> float:
        return math.comb(passes, x) * math.comb(total - passes, n1 - x) / math.comb(total, n1)

    observed = probability(a)
    low, high = max(0, passes - n2), min(passes, n1)
    return min(1.0, sum(p for x in range(low, high + 1) if (p := probability(x)) <= observed * (1 + 1e-9)))


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Give the Wilson score interval of a proportion of k out of n."""
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def newcombe_difference(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Give the difference of two proportions (second minus first) with its 95 % interval (Newcombe, method 10)."""
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    diff = p2 - p1
    return diff, diff - math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2), diff + math.sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2)


def required_runs(rate: float, margin: float = NON_INFERIORITY_MARGIN) -> int:
    """Give the runs per side that show "no worse than `margin`" with 80 % power (nothing changed, one-sided 2.5 %)."""
    rate = min(max(rate, 0.05), 0.95)
    return math.ceil(2 * rate * (1 - rate) * (1.959964 + 0.841621) ** 2 / margin**2)


def _median(values: list[float]) -> float | None:
    """Take the median, or None for no values."""
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def aggregate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate the repeats of one (case, tier), or a pool of them; an invalid run is left out and counted."""
    invalid = sum(1 for r in runs if r.get("invalid"))
    runs = [r for r in runs if not r.get("invalid")]
    n = len(runs)
    return {
        "n": n,
        "invalid": invalid,
        "passed": sum(bool(r["passed"]) for r in runs),
        "facts_ok": sum(bool(r.get("facts_ok")) for r in runs),
        "violation_free": sum(1 for r in runs if not r["violations"]),
        "format_runs": sum(1 for r in runs if r.get("format_violation") is not None),
        "format_violations": sum(1 for r in runs if r.get("format_violation")),
        "checkpoints_k": sum(r["checkpoints"]["k"] for r in runs),
        "checkpoints_n": sum(r["checkpoints"]["n"] for r in runs),
        "violations": sum(len(r["violations"]) for r in runs),
        "spilled_calls": sum(r.get("spilled_calls", 0) for r in runs),
        "spill_unrecognised": sum(r.get("spill_unrecognised_calls", 0) for r in runs),
        "steps_median": _median([r["steps"] for r in runs]),
        "steps_max": max((r["steps"] for r in runs if r["steps"] is not None), default=None),
        "result_chars_median": _median([r["tool_result_chars_sum"] for r in runs]),
        "result_chars_max": max(
            (r["tool_result_chars_max"] for r in runs if r["tool_result_chars_max"] is not None), default=None
        ),
        "output_tokens_median": _median([r["output_tokens"] for r in runs]),
        "context_tokens_first_median": _median([r["context_tokens_first"] for r in runs]),
        "total_tokens_median": _median([r["total_tokens"] for r in runs]),
    }


def groups(results: dict[str, Any]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Group the runs by (case, tier)."""
    found: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for run in results["runs"]:
        found.setdefault((run["case"], run["tier"]), []).append(run)
    return found


def _fmt(value: float | None) -> str:
    """Format a median."""
    return "-" if value is None else f"{value:g}"


def _row(label: str, a: dict[str, Any], limit: Any = None) -> str:  # noqa: ANN401
    """Format one row of the report."""
    steps = f"{_fmt(a['steps_median'])}/{a['steps_max']}" + (f" ({limit})" if limit is not None else "")
    return (
        f"| {label} | {a['passed']}/{a['n']} | {steps} | {a['checkpoints_k']}/{a['checkpoints_n']} | {a['violations']} "
        f"| {a['facts_ok']}/{a['n']} | {a['format_violations']}/{a['format_runs']} | {_fmt(a['result_chars_median'])} "
        f"| {_fmt(a['output_tokens_median'])} "
        f"| {_fmt(a['context_tokens_first_median'])} | {_fmt(a['total_tokens_median'])} | {a['spilled_calls']} |"
    )


def report(results: dict[str, Any]) -> str:
    """Render the table of a results file: one row per (case, tier), then the pooled rows per tier."""
    lines = [
        (
            "| case / tier | passed | steps median/max (limit) | checkpoints | violations | facts ok | format "
            "violations "
            "| result chars median | out tokens median | context tokens first median | total tokens median "
            "| spilled calls |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    limits = {r["case"]: r["max_steps"] for r in results["runs"]}
    pooled: dict[str, list[dict[str, Any]]] = {}
    for (case, tier), runs in groups(results).items():
        pooled.setdefault(tier, []).extend(runs)
        lines.append(_row(f"{case} [{tier}]", aggregate(runs), limits.get(case, "?")))
    lines.extend(_row(f"**all cases [{tier}]**", aggregate(runs)) for tier, runs in pooled.items())
    invalid = sum(1 for r in results["runs"] if r.get("invalid"))
    if invalid:
        reasons = sorted({r.get("invalid_reason") or "?" for r in results["runs"] if r.get("invalid")})
        lines.append(
            f"\n{invalid} of {len(results['runs'])} runs are invalid (no server) and left out above: "
            f"{'; '.join(reasons)}"
        )
    spilled = sum(r.get("spilled_calls", 0) for r in results["runs"])
    if spilled:
        lines.append(
            f"\n{spilled} tool calls had a result above the limit of Claude Code, saved to a file the tested agent "
            "cannot open "
            "(a Read-less run reads nothing of it)"
        )
    cut = [r for r in results["runs"] if r.get("truncated_calls")]
    if cut:
        names = ", ".join(f"{r['case']} [{r['tier']}] repeat {r.get('repeat')}" for r in cut[:8])
        lines.append(
            f"\n{sum(r['truncated_calls'] for r in cut)} tool calls of {len(cut)} runs had their answer cut by the "
            f"server (`answer-truncated`; the model got part of the rows and a note to ask again): {names}"
            f"{', ...' if len(cut) > 8 else ''}"
        )
    unrecognised = sum(r.get("spill_unrecognised_calls", 0) for r in results["runs"])
    if unrecognised:
        lines.append(
            f"\nWARNING: {unrecognised} tool results look like a result saved to a file (a short answer that names a "
            "file) but "
            "do not have the notice bench.py knows; their sizes are the notice's, not the result's. Check the "
            "transcripts."
        )
    costs = [r["cost_usd"] for r in results["runs"] if isinstance(r.get("cost_usd"), (int, float))]
    if costs:
        lines.append(f"\ncost of the tested agents: {sum(costs):.3f} USD over {len(costs)} runs")
    return "\n".join(lines)


def _hint(prev: list[dict[str, Any]], new: list[dict[str, Any]]) -> str:
    """Say what a Fisher test of the passes of one (case, tier) shows: a hint only, it has little power at 5 runs."""
    a, b = aggregate(prev), aggregate(new)
    if not a["n"] or not b["n"]:
        return "no valid runs"
    p = fisher_two_sided(a["passed"], a["n"], b["passed"], b["n"])
    before, after = a["passed"] / a["n"], b["passed"] / b["n"]
    word = (
        "fewer passes"
        if p < SIGNIFICANCE and after < before
        else "more passes"
        if p < SIGNIFICANCE and after > before
        else "no clear change"
    )
    return (
        f"{a['passed']}/{a['n']} -> {b['passed']}/{b['n']} (Fisher p={p:.3f}, a hint): {word}; steps median "
        f"{_fmt(a['steps_median'])} -> {_fmt(b['steps_median'])}; result chars median "
        f"{_fmt(a['result_chars_median'])} -> "
        f"{_fmt(b['result_chars_median'])}"
    )


def _non_inferiority(label: str, k1: int, n1: int, k2: int, n2: int, margin: float) -> tuple[str, str]:
    """Decide one pooled rate (previous k1/n1, new k2/n2) against the margin, as one non-inferiority test.

    "no worse": the lower bound of the difference is above minus the margin. "WORSE": the upper bound is below minus
    the margin (the drop is shown to be larger than tolerated). Otherwise "inconclusive". A drop that is real but
    within the margin (the interval wholly below zero, the lower bound above minus the margin) is said as such.
    """
    diff, low, high = newcombe_difference(k1, n1, k2, n2)
    if high < -margin:
        verdict = "WORSE"
    elif low > -margin:
        verdict = "no worse"
    else:
        verdict = "inconclusive"
    note = " (a drop, lower but within the margin)" if verdict == "no worse" and high < 0 else ""
    if verdict == "inconclusive" and high < 0:
        note = (
            " (dropped: the whole interval is below zero but not beyond the margin: likely worse, "
            "more runs would decide)"
        )
    if verdict == "inconclusive" and (k1, n1) == (k2, n2):
        note = f" (unchanged: {k1}/{n1} on both sides; {n1} runs a side are too few to show a margin of {margin:.0%})"
    text = (
        f"{label} {k1}/{n1} -> {k2}/{n2}: difference {diff:+.1%} (95 % interval {low:+.1%} to {high:+.1%}) "
        f"-> {verdict}{note}"
    )
    return verdict, text


def _sizes(
    prev_groups: dict[Any, list[dict[str, Any]]], cur_groups: dict[Any, list[dict[str, Any]]], keys: list[Any]
) -> list[str]:
    """Give the paired differences of the sizes per (case, tier): the median of the differences of the medians."""
    lines = []
    for field, label in (
        ("result_chars_median", "tool result chars"),
        ("context_tokens_first_median", "context tokens at the first request"),
        ("total_tokens_median", "total tokens"),
        ("output_tokens_median", "output tokens"),
        ("steps_median", "steps"),
        ("spilled_calls", "calls whose result was saved to a file (sum)"),
    ):
        deltas, before, after = [], [], []
        for key in keys:
            a, b = aggregate(prev_groups[key]), aggregate(cur_groups[key])
            if a[field] is not None and b[field] is not None:
                deltas.append(b[field] - a[field])
                before.append(a[field])
                after.append(b[field])
        if deltas:
            lines.append(
                f"  {label}: median per case {_fmt(_median(before))} -> {_fmt(_median(after))}, paired difference "
                "(median over "
                f"{len(deltas)} cases) {_median(deltas):+g}"
            )
    return lines


def _big_drops(
    prev_groups: dict[Any, list[dict[str, Any]]], cur_groups: dict[Any, list[dict[str, Any]]], keys: list[Any]
) -> list[str]:
    """List the (case, tier) whose own rate of passes, facts or runs without violation fell by 40 points or more."""
    lines = []
    for key in keys:
        a, b = aggregate(prev_groups[key]), aggregate(cur_groups[key])
        if not a["n"] or not b["n"]:
            continue
        for label, field in (("passed", "passed"), ("facts ok", "facts_ok"), ("no violation", "violation_free")):
            if Fraction(b[field], b["n"]) - Fraction(a[field], a["n"]) <= -Fraction(BIG_DROP).limit_denominator(1000):
                lines.append(f"  big drop in {key[0]} [{key[1]}]: {label} {a[field]}/{a['n']} -> {b[field]}/{b['n']}")
    return lines


def _repeat_of(run: dict[str, Any], position: int) -> int:
    """Give the repeat number of a run, or its position in the file where the record carries none (or no number)."""
    number = run.get("repeat")
    return number if isinstance(number, int) and not isinstance(number, bool) else position + 1


def _repeats_of(results: dict[str, Any]) -> int | None:
    """Give the repeats a results file was made with: `meta.repeats`, else the highest repeat number in it."""
    declared = results["meta"].get("repeats")
    if isinstance(declared, int) and not isinstance(declared, bool) and declared >= 1:
        return declared
    seen = [_repeat_of(r, i) for grouped in groups(results).values() for i, r in enumerate(grouped)]
    return max(seen, default=None)


def _repeat_problems(label: str, results: dict[str, Any], repeats: int) -> list[str]:
    """List the runs of a results file whose repeat is outside 1..`repeats`, or that repeat a (case, tier, repeat)."""
    problems = []
    for (case, tier), grouped in groups(results).items():
        numbers = [_repeat_of(r, i) for i, r in enumerate(grouped)]
        outside = sorted({n for n in numbers if not 1 <= n <= repeats})
        if outside:
            problems.append(f"the {label} file has {case} [{tier}] with repeat {outside}, outside 1..{repeats}")
        twice = sorted({n for n in numbers if numbers.count(n) > 1})
        if twice:
            problems.append(f"the {label} file has {case} [{tier}] with repeat {twice} more than once")
    return problems


def _missing(grouped: dict[Any, list[dict[str, Any]]], keys: list[Any], repeats: int) -> int:
    """Count the repeats of 1..`repeats` that a side has no record of at all, over the (case, tier) in `keys`."""
    return sum(repeats - len({_repeat_of(r, i) for i, r in enumerate(grouped[key])}) for key in keys)


def _equalise(
    prev_groups: dict[Any, list[dict[str, Any]]],
    cur_groups: dict[Any, list[dict[str, Any]]],
    keys: list[Any],
    repeats: int,
) -> tuple[dict[Any, list[dict[str, Any]]], dict[Any, list[dict[str, Any]]], int, dict[Any, tuple[int, int, int]]]:
    """Pair the runs of every (case, tier) by repeat: only the repeats that are valid on both sides are kept.

    No pseudo-counts and no bias towards the first repeats: an invalid or missing run on one side takes its repeat out
    of the other side too, so that both sides count the same repeats. Give the runs left out, and for each (case, tier)
    that keeps fewer than 60 % of the `repeats` the number kept and the valid runs of each side, for which a pooled
    verdict would say little.
    """
    prev_eq: dict[Any, list[dict[str, Any]]] = {}
    cur_eq: dict[Any, list[dict[str, Any]]] = {}
    dropped = 0
    thin = {}
    for key in keys:
        valid = [
            {_repeat_of(r, i): r for i, r in enumerate(grouped[key]) if not r.get("invalid")}
            for grouped in (prev_groups, cur_groups)
        ]
        shared = sorted(set(valid[0]) & set(valid[1]))
        prev_eq[key], cur_eq[key] = [valid[0][n] for n in shared], [valid[1][n] for n in shared]
        dropped += len(valid[0]) + len(valid[1]) - 2 * len(shared)
        if len(shared) * 5 < 3 * repeats:  # under 60 %
            thin[key] = (len(shared), len(valid[0]), len(valid[1]))
    return prev_eq, cur_eq, dropped, thin


def compare_with_status(  # noqa: C901, PLR0915
    previous: dict[str, Any],
    current: dict[str, Any],
    margin: float = NON_INFERIORITY_MARGIN,
    *,
    same_server: bool = False,
) -> tuple[str, bool]:
    """Compare two results files as a non-inferiority claim on the pooled rates of each tier; say if it refused.

    It refuses when the counting or the conditions differ: the logic version, the defaults, the prompt,
    the deferral of the tools, two sides that cannot be told apart (the same server version and no differing
    `label`), two files made with a different number of `repeats`, a repeat outside 1..`repeats` or given twice for
    a (case, tier), or more than a few percent invalid or missing runs among the compared ones (a repeat of
    1..`repeats` with no record counts as missing: a timeout that was never recorded must not shrink a side unseen,
    and that holds for a whole (case, tier) that the previous file has and the current file lacks while its `meta`
    names the case with the same hash and the tier: all its repeats are missing). It compares the (case, tier) of
    the previous file whose case has the same hash in the current `meta` and whose tier is in the current
    `meta.models`; a case that changed or was left out of the current file, and a tier it no longer has, stay out
    and are listed. A tier whose resolved model ids differ is not compared. It refuses a file that has a run still
    marked `needs_judging`. The runs are paired by repeat (`_equalise`): only the repeats that are valid on both
    sides are kept, so that pooling weights the cases alike and no pseudo-counts are used; a case that keeps under
    60 % of the repeats makes the tier INCONCLUSIVE. Pooled per tier, the passes, the facts, the share of runs
    without a violation and the share that follow the RESULT format are each decided with a Newcombe interval of the
    difference against the margin. The per case Fisher tests are hints, and a case that fell by 40 points is printed
    whatever the verdict.
    """
    meta_p, meta_c = previous["meta"], current["meta"]
    out = [
        f"differs: {key}: {meta_p.get(key)!r} -> {meta_c.get(key)!r}"
        for key in ("models", "server", "server_version", "reference_version", "claude_version", "cases_file")
        if meta_p.get(key) != meta_c.get(key)
    ]
    reasons = []
    for key, what in (
        ("logic", "the logic version of bench.py"),
        ("defaults", "the defaults of the cases file"),
        ("prompt", "the prompt"),
        ("tools_deferred", "whether the tools were deferred"),
    ):
        if meta_p.get(key) != meta_c.get(key):
            reasons.append(f"{what} differs ({meta_p.get(key)!r} -> {meta_c.get(key)!r})")
    if (
        not same_server
        and meta_p.get("server_version") is not None
        and meta_p.get("server_version") == meta_c.get("server_version")
        and meta_p.get("label") == meta_c.get("label")
    ):
        reasons.append(
            f"the two sides cannot be told apart: both are {meta_p.get('server_version')!r} with the label "
            f"{meta_p.get('label')!r}; "
            "give each side a label (the SHA of the checkout it serves, and whether it was dirty), or pass "
            "--same-server to compare two runs of one server"
        )
    for label, results in (("previous", previous), ("current", current)):
        judging = sum(1 for r in results["runs"] if r.get("needs_judging"))
        if judging:
            reasons.append(f"{judging} runs of the {label} file still need judging, and would count as failures")
    prev_groups, cur_groups = groups(previous), groups(current)
    models_c = meta_c.get("models") or {}
    comparable, left_out = [], {"changed": [], "removed": []}
    for key in prev_groups:
        case, tier = key
        if case not in meta_c["case_hashes"] or (models_c and tier not in models_c):
            left_out["removed"].append(key)
        elif meta_p["case_hashes"].get(case) != meta_c["case_hashes"][case]:
            left_out["changed"].append(key)
        else:
            comparable.append(key)
    for key in comparable:  # a (case, tier) the current file should hold and does not has every repeat missing
        cur_groups.setdefault(key, [])
    declared = [r["meta"].get("repeats") for r in (previous, current)]
    if all(isinstance(n, int) and not isinstance(n, bool) for n in declared) and declared[0] != declared[1]:
        reasons.append(
            f"the files were made with different repeats ({declared[0]} -> {declared[1]}): run both with the same "
            "number"
        )
    repeats = max(_repeats_of(previous) or 1, _repeats_of(current) or 1)
    for label, results, grouped in (("previous", previous, prev_groups), ("current", current, cur_groups)):
        found = _repeat_problems(label, results, repeats)
        reasons.extend(found[:3])
        if len(found) > 3:
            reasons.append(
                f"the {label} file has {len(found) - 3} more cases with a repeat outside 1..{repeats} or given twice"
            )
        if results["meta"].get("models") == {}:
            reasons.append(
                f"the {label} file's meta.models is empty: it names no tier (list the tiers the run was made with)"
            )
            continue
        for tier in sorted({t for _, t in comparable}):  # the verdict is per tier, so is the cap
            keys = [k for k in comparable if k[1] == tier]
            invalid = sum(1 for k in keys for r in grouped[k] if r.get("invalid"))
            absent = _missing(grouped, keys, repeats)
            share = (invalid + absent) / max(repeats * len(keys), 1)
            if share <= MAX_INVALID_SHARE:
                continue
            what = " and ".join(
                part
                for part in (
                    f"{invalid} invalid (no server)" if invalid else "",
                    f"{absent} missing (no record of the repeat)" if absent else "",
                )
                if part
            )
            reason = (
                f"{share:.0%} of the {repeats * len(keys)} compared {label} runs of the {tier} tier are {what}, above "
                f"{MAX_INVALID_SHARE:.0%}"
            )
            whole = [k for k in keys if not grouped[k]]
            if whole:
                reason += (
                    f". {len(whole)} of the (case, tier) have no run at all ({', '.join(c for c, _ in whole[:4])}"
                    f"{' ...' if len(whole) > 4 else ''}). Either they were not selected for this run, and "
                    "meta.case_hashes and meta.models must list only what was selected; or they were selected and "
                    "lost (a timeout, a server that did not answer), and each repeat must be recorded with "
                    "`bench.py failed-run`"
                )
            reasons.append(reason)
    if reasons:
        return "\n".join([*out, *(f"not compared: {reason}" for reason in reasons)]), True
    new_only = [k for k in cur_groups if k not in prev_groups]
    out.append(
        f"{len(comparable)} (case, tier) compared; left out: {len(new_only)} only in the current file, "
        f"{len(left_out['changed'])} with a changed case, {len(left_out['removed'])} only in the previous file "
        "(case or tier not in the current file)"
    )
    for what, keys in (
        ("only in the current file", new_only),
        ("changed case", left_out["changed"]),
        ("case or tier not in the current file", left_out["removed"]),
    ):
        if keys:
            names = ", ".join(f"{case} [{tier}]" for case, tier in keys[:6]) + (" ..." if len(keys) > 6 else "")
            out.append(f"  left out, {what}: {names}")
    for tier in sorted({t for _, t in comparable}):
        keys = [k for k in comparable if k[1] == tier]
        prev = [r for k in keys for r in prev_groups[k]]
        cur = [r for k in keys for r in cur_groups[k]]
        models_p = sorted({r.get("model") for r in prev if r.get("model")})
        models_c = sorted({r.get("model") for r in cur if r.get("model")})
        if models_p != models_c:
            out.append(f"POOLED {tier}: not compared, the resolved model ids differ: {models_p} -> {models_c}")
            continue
        prev_eq, cur_eq, dropped, thin = _equalise(prev_groups, cur_groups, keys, repeats)
        if thin:
            names = ", ".join(
                f"{k[0]} ({kept} of {repeats}: previous {p} valid, current {c} valid)"
                for k, (kept, p, c) in list(thin.items())[:4]
            )
            out.append(
                f"POOLED {tier}: INCONCLUSIVE, the repeats that are valid on both sides leave fewer than 60 % of the "
                f"{repeats} repeats "
                f"of {len(thin)} cases ({names}): a run that is invalid or missing on one side takes its repeat out "
                "of the other, "
                "and what is left would say little"
            )
            out.extend(_big_drops(prev_eq, cur_eq, keys))
            continue
        a, b = aggregate([r for k in keys for r in prev_eq[k]]), aggregate([r for k in keys for r in cur_eq[k]])
        if not a["n"] or not b["n"]:
            out.append(f"POOLED {tier}: no valid runs to compare")
            continue
        out.append(f"POOLED {tier} ({a['n']} runs on each side; margin {margin:.0%}):")
        if dropped:
            out.append(
                f"  {dropped} valid runs were left out so that both sides count the same repeats of every case "
                "(a repeat that is invalid or missing on one side is taken out of the other)"
            )
        verdicts = []
        needs = []
        rates = [("passed", "passed", "n"), ("facts ok", "facts_ok", "n"), ("no violation", "violation_free", "n")]
        if a["format_runs"] and b["format_runs"]:
            rates.append(("follows the RESULT format", "format_ok", "format_runs"))
        elif a["format_runs"] or b["format_runs"]:
            side = "the previous file" if not a["format_runs"] else "the current file"
            out.append(f"  format rate not compared: {side} has no run of a case that asks for the format")
        sizes = []
        for label, field, size in rates:
            k1, n1 = (a["format_runs"] - a["format_violations"] if field == "format_ok" else a[field]), a[size]
            k2, n2 = (b["format_runs"] - b["format_violations"] if field == "format_ok" else b[field]), b[size]
            verdict, text = _non_inferiority(label, k1, n1, k2, n2, margin)
            verdicts.append(verdict)
            out.append(f"  {text}")
            needs.append(required_runs(k1 / n1, margin))
            sizes.append(min(n1, n2))
        overall = (
            "WORSE" if "WORSE" in verdicts else "NO WORSE" if all(v == "no worse" for v in verdicts) else "INCONCLUSIVE"
        )
        out.append(
            f"  => {overall}. Power: to show no worse than {margin:.0%} the {len(rates)} rates take about {needs} "
            "runs per side "
            f"(the largest, {max(needs)}, decides, since NO WORSE needs all {len(rates)}); there are {min(sizes)} for "
            "the smallest rate. Fewer runs make "
            "INCONCLUSIVE the usual answer, which is not 'no worse'."
        )
        out.extend(_big_drops(prev_eq, cur_eq, keys))
        out.extend(_sizes(prev_eq, cur_eq, keys))
    out.extend(
        f"hint {case} [{tier}]: {_hint(prev_groups[(case, tier)], cur_groups[(case, tier)])}"
        for case, tier in comparable
    )
    return "\n".join(out), False


def compare(
    previous: dict[str, Any],
    current: dict[str, Any],
    margin: float = NON_INFERIORITY_MARGIN,
    *,
    same_server: bool = False,
) -> str:
    """Compare two results files and give the text (see `compare_with_status`)."""
    return compare_with_status(previous, current, margin, same_server=same_server)[0]


# -------------------------------------------------------------------------------------------------------- units

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"
)
#: what is no figure of a value: dates, times, years and station ids, blanked out before the figures are read
_NOT_A_FIGURE = re.compile(
    r"\d{4}-\d{2}-\d{2}|\d{4}/\d{2}/\d{2}|\d{1,2}[./-]\s?\d{1,2}[./-]\s?\d{2,4}|\b\d{8}\b"
    r"|[T ]\d{2}:\d{2}(?::\d{2})?|\d{1,2}:\d{2}"
    r"|\b(?:19|20)\d{2}\b|\b0\d{4}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\.?\s+(?:{_MONTHS})\b|\b(?:{_MONTHS})\b\.?\s+\d{{1,2}}\b",
    re.IGNORECASE,
)
#: a figure: thousands separators (`14,821.5`, `14 821`, narrow no-break space), a decimal point or comma, an exponent
_NUMBER = r"[-−+]?(?:\d{1,3}(?:[,   ]\d{3})+(?!\d)(?:\.\d+)?|\d+(?:[.,]\d+)?)(?:[eE][-+]?\d+)?"
_FIGURE = re.compile(rf"(?<![\w.]){_NUMBER}")
_BLANKS = "   "
_SENTENCE_END = re.compile(r"[A-Za-z)°%]\s*[.!?]$")
_RESULT_LINE = re.compile(rf"^RESULT:\s*(?P<figure>{_NUMBER})\s*(?P<unit>[^|]*?)\s*\|\s*(?P<what>.+)$", re.IGNORECASE)
_TABLE_UNIT_LINE = re.compile(r"^TABLE-UNIT:\s*(?P<column>[^|]+?)\s*\|\s*(?P<unit>.+?)\s*$", re.IGNORECASE)


def _mask(text: str) -> str:
    """Blank out the dates, times, years and station ids of a text, keeping every offset."""
    return _NOT_A_FIGURE.sub(lambda m: " " * len(m.group(0)), text)


def _number(raw: str) -> tuple[float, int, int]:
    """Read a figure and give its value, the decimals it was written with and its significant digits.

    Reads the Unicode minus, thousands separators (`14,821`, `14 821`), a decimal comma and an exponent.
    """
    text = raw.replace("−", "-")
    mantissa, _, exponent = re.split(r"([eE])", text, maxsplit=1) if re.search(r"[eE]", text) else (text, "", "0")
    mantissa = re.sub(r"(?<=\d)[   ](?=\d{3})", "", mantissa)
    if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", mantissa):
        mantissa = mantissa.replace(",", "")
    mantissa = mantissa.replace(",", ".")
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    significant = max(len(re.sub(r"\D", "", mantissa).lstrip("0")), 1)
    return float(mantissa) * 10 ** int(exponent), decimals, significant


def _norm_unit(text: str) -> str:
    """Normalise a unit as written in a RESULT line, or as listed in a fact, so that the two compare.

    The unit may carry a trailing point, a parenthetical remark (`°C (as returned)`, `mm (millimetres)`, `degrees
    Celsius (°C)`) or be in brackets; `\u2103` and `\u00baC` are `°C`, `m s\u207b\u00b9` is `m s-1`, `%RH` is `%`.
    """
    text = text.strip().replace("\u2103", "\u00b0C").replace("\u00ba", "\u00b0").replace("\u207b\u00b9", "-1")
    if text[:1] in "([" and text[-1:] in ")]":
        text = text[1:-1]
    else:
        stripped = re.sub(r"\s*\([^)]*\)\s*$", "", text)
        text = stripped or text
    text = re.sub(r"\s+", " ", text.rstrip(".,;:").strip())
    return "%" if re.fullmatch(r"%\s*rh", text, re.IGNORECASE) else text.casefold()


def _starts_with_unit(tail: str, token: str) -> bool:
    """Tell whether the text after a figure starts with a unit token (a whole word where the token ends in one).

    The unit may stand in brackets, with the word `unit` (`-0.7 (°C)`, `-0.7 (unit °C)`); nothing else may come
    between the figure and the unit.
    """
    text = tail.lstrip(_BLANKS)
    if text[:1] in "([":
        text = text[1:].lstrip(_BLANKS)
        text = re.sub(r"^units?\s*:?\s*", "", text, flags=re.IGNORECASE)
    if not text.lower().startswith(token.lower()):
        return False
    following = text[len(token) : len(token) + 1]
    return not (token[-1].isalnum() and following.isalnum())


def _token_in(text: str, token: str) -> bool:
    """Tell whether a unit token is in a header or a sentence as a word; a one-letter token only in brackets."""
    if len(token) == 1 and token.isalpha():
        return re.search(rf"[(\[]\s*{re.escape(token)}\s*[)\]]", text) is not None
    return re.search(rf"(?<![A-Za-z]){re.escape(token)}(?![A-Za-z])", text, re.IGNORECASE) is not None


def _bracketed(text: str, token: str) -> bool:
    """Tell whether a unit token stands in brackets in a text: `Mean (°C)`, `Temperature [K]`."""
    return re.search(rf"[(\[]\s*(?:units?\s*:?\s*)?{re.escape(token)}\s*[)\]]", text, re.IGNORECASE) is not None


def _pairs_in(text: str, accepted: list[dict[str, Any]]) -> set[int]:
    """Give the accepted units that have a token in a text (a header cell, the sentences around a table)."""
    return {i for i, pair in enumerate(accepted) if any(_token_in(text, t) for t in pair["tokens"])}


def _pairs_bracketed(text: str, accepted: list[dict[str, Any]]) -> set[int]:
    """Give the accepted units named in brackets in a text."""
    return {i for i, pair in enumerate(accepted) if any(_bracketed(text, t) for t in pair["tokens"])}


def _significant(value: float) -> int:
    """Count the significant digits of a number as Python writes it (0.8404 has 4, -0.7 has 1)."""
    return max(len(re.sub(r"\D", "", repr(abs(float(value))).split("e")[0]).lstrip("0")), 1)


def _fitter(fact: dict[str, Any], truth: dict[str, float]) -> Any:  # noqa: ANN401
    """Make the function that says which accepted units a written figure is the value in.

    A figure fits a unit when it equals the value in it (`value * factor + offset`) within the fact's `tolerance` or
    `margin` scaled to the unit, or within the rounding of the figure as written, whichever is wider. One exception: a
    figure of fewer than two significant digits gets no rounding in the unit the value was read in (factor 1, offset 0)
    when the value has two or more, so `1` is not 0.8404 as a fraction; in another unit (`4` hours for 4.12) or for a
    value of one digit (`-1` for -0.7) rounding is rounding.
    """
    accepted = fact["accepted"]
    span = "value" not in truth
    low, high = (truth["min"], truth["max"]) if span else (truth["value"], truth["value"])
    slack = fact.get("tolerance", fact.get("margin", 0))
    truth_digits = max(_significant(low), _significant(high))

    def fitting(raw: str) -> tuple[float, list[int]]:
        number, decimals, significant = _number(raw)
        fits = []
        for i, pair in enumerate(accepted):
            base = pair["factor"] == 1 and pair.get("offset", 0) == 0
            rounding = 0 if significant < 2 and truth_digits >= 2 and base else 0.5 * 10**-decimals
            wide = max(slack * abs(pair["factor"]), rounding) + 1e-9
            if (
                low * pair["factor"] + pair.get("offset", 0) - wide
                <= number
                <= high * pair["factor"] + pair.get("offset", 0) + wide
            ):
                fits.append(i)
        return number, fits

    return fitting


def _verdict(
    accepted: list[dict[str, Any]],
    ok_pairs: set[int],
    ok_figures: list[str],
    failures: list[dict[str, str]],
    **extra: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """Put the outcome of a check together: a right figure, no failure and every `required` unit present."""
    missing = [p["tokens"][0] for i, p in enumerate(accepted) if p.get("required") and i not in ok_pairs]
    if not ok_figures and not failures:
        failures = [{"figure": "", "reason": "no figure of the answer is the value in one of the accepted units"}]
    return {
        "ok": bool(ok_figures) and not failures and not missing,
        "ok_figures": ok_figures,
        "failures": failures,
        "required_missing": missing,
        **extra,
    }


def _split_cells(line: str) -> list[str]:
    """Split a table line into its cells: a markdown row on its pipes, a CSV or TSV row on its commas or tabs."""
    stripped = line.strip()
    if "|" in stripped:
        return [c.strip() for c in stripped.strip("|").split("|")]
    return [c.strip() for c in (stripped.split("\t") if "\t" in stripped else stripped.split(","))]


def _is_format_line(line: str) -> bool:
    """Tell whether a line is a RESULT or TABLE-UNIT line of the answer format, which is no row of a table."""
    return line.strip().lstrip("-*\u2022>` ").upper().startswith(("RESULT:", "TABLE-UNIT:"))


def _is_separator_row(line: str) -> bool:
    """Tell whether a line is the separator row of a markdown table (`|---|:---:|`)."""
    cells = _split_cells(line)
    return len(cells) >= 2 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells)


def _is_name(cell: str) -> bool:
    """Tell whether a cell is a name and not a figure or a sentence: a date does count (dates as columns).

    A figure in brackets (`quality (1-10)`, `precipitation (06-06 UTC)`) or a whole number before a unit word
    (`Precip. in 24 h (mm)`) belongs to a name; a decimal, a signed figure, a figure before a symbol (`-0.7 K`,
    `20 °C`, `84 %`) or one that starts the cell is a value. More than five words, or two words or more ending in `.`,
    `!` or `?`, is a sentence, unless it is an abbreviation: it ends in a stop after a word of fewer than four ASCII
    letters, and an earlier word ends in a stop too (`Temp. max.`, `Precip. amt.`).
    """
    text = cell.strip()
    if _NOT_A_FIGURE.fullmatch(text):
        return True
    if re.match(rf"{_NUMBER}(?!\w)", text):
        return False
    outside = re.sub(r"[(\[][^)\]]*[)\]]", " ", text)
    for found in re.finditer(rf"(?<![\w.]){_NUMBER}(?!\w)", outside):
        if not found.group(0).isdigit() or not re.match(r"\s+[A-Za-z]", outside[found.end() :]):
            return False
    words = text.split()
    # an abbreviation (`Temp. max.`, `Daily precip. amt.`) ends in a short word and a stop after an earlier stop
    abbreviated = (
        text.endswith(".") and not re.search(r"[A-Za-z]{4,}\.$", text) and any(w.endswith(".") for w in words[:-1])
    )
    sentence = len(words) > 1 and text[-1] in ".!?" and not abbreviated
    return len(words) <= 5 and not sentence


def _is_header_row(line: str) -> bool:
    """Tell whether a line is the header of a table: every cell of it is a name (`_is_name`).

    A name may hold digits, `&`, `:`, `+`, `=`, `?` and the like (`temperature_air_mean_2m`, `Date & time`), but a prose
    line such as `The mean was -0.7 °C, just below freezing.` or `Here is the table, in millimetres.` is no header, so
    two such lines are no table.
    """
    return all(_is_name(cell) for cell in _split_cells(line))


def _tables(lines: list[str]) -> list[tuple[int, int, list[list[str]]]]:
    """Find the real tables of an answer; give (first line, last line, rows) with the header as the first row.

    A table is two or more consecutive lines with the same number of cells (separated by pipes, commas or tabs) and
    either a markdown separator row or a header line (`_is_header_row`). Prose that happens to have
    the same number of commas in two lines, a bullet list with figures, is no table.
    """
    found = []
    i = 0
    while i < len(lines):
        cells = _split_cells(lines[i]) if lines[i].strip() else []
        if len(cells) < 2 or not any(sep in lines[i] for sep in "|,\t") or _is_format_line(lines[i]):
            i += 1
            continue
        j = i
        while (
            j + 1 < len(lines)
            and lines[j + 1].strip()
            and not _is_format_line(lines[j + 1])
            and len(_split_cells(lines[j + 1])) == len(cells)
        ):
            j += 1
        block = lines[i : j + 1]
        if j > i and (any(_is_separator_row(line) for line in block) or _is_header_row(block[0])):
            rows = [_split_cells(line) for line in block if not _is_separator_row(line)]
            found.append((i, j, rows))
            i = j + 1
        else:  # not a table from this line: the table may start on the next one (a sentence above an unfenced CSV)
            i += 1
    return found


def _tables_of(answer: str) -> tuple[list[tuple[int, int, list[list[str]]]], str]:
    """Find the tables of an answer and give them with the prose around them (the table lines blanked)."""
    lines = answer.split("\n")
    tables = _tables(lines)
    in_table = {n for first, last, _ in tables for n in range(first, last + 1)}
    return tables, "\n".join("" if n in in_table else line for n, line in enumerate(lines))


def _is_compound(unit: str) -> bool:
    """Tell whether the unit slot of a RESULT line holds more than a unit: a range or a second figure.

    `19-21 °C` and `4 h 7 min` give no one value, so the line is malformed. A digit inside a unit (`l/m2`, `m s-1`) is
    part of the unit; a remark in brackets is not read.
    """
    text = re.sub(r"[(\[][^)\]]*[)\]]", "", unit).strip()
    return (
        re.match(r"[-\u2013\u2212+~]", text) is not None or re.search(r"(?:^|\s)[-\u2013\u2212+]?\d", text) is not None
    )


def format_lines(answer: str) -> tuple[list[dict[str, str]], list[tuple[str, str]], int]:
    """Read the RESULT and TABLE-UNIT lines of an answer: results, column units, and the count of malformed lines.

    A line counts after bullets, bold, quotes and backticks are stripped, and in any case. A RESULT line is one that
    starts `RESULT:` and a number (a prose line `Result: yes` is none); it must give a unit. A TABLE-UNIT line must name
    a column and a unit.
    """
    results: list[dict[str, str]] = []
    column_units: list[tuple[str, str]] = []
    malformed = 0
    for raw in answer.split("\n"):
        line = re.sub(r"^\s*\d+[.)]\s+", "", raw.replace("**", "")).strip().lstrip("-*\u2022>` ").rstrip("*` ")
        if re.match(rf"RESULT:\s*{_NUMBER}", line, re.IGNORECASE):
            match = _RESULT_LINE.match(line)
            if match and match["unit"].strip() and not _is_compound(match["unit"]):
                results.append(match.groupdict())
            else:
                malformed += 1
        elif line[:11].upper() == "TABLE-UNIT:":
            match = _TABLE_UNIT_LINE.match(line)
            if match:
                column_units.append((match["column"], match["unit"]))
            else:
                malformed += 1
    return results, column_units, malformed


def format_violation(case: dict[str, Any], answer: str) -> bool | None:
    """Tell whether an answer broke the RESULT format, for a case that asks for it (one with a `unit` fact), else None.

    Computed here, from the final answer, for every run, so that the rate has the same meaning in every file: a run
    breaks the format if it has no RESULT or TABLE-UNIT line, or any line that does not parse as one.
    """
    if not any(f["kind"] == "unit" for f in case.get("facts", [])):
        return None
    results, column_units, malformed = format_lines(answer)
    return not (results or column_units) or malformed > 0


def _day_pattern(iso: str) -> re.Pattern[str]:
    """Make the pattern that finds a day, given as `YYYY-MM-DD`, in the forms a table writes it.

    `2026-10-16`, `2026/10/16`, `20261016`, `16.10.2026`, `16.10.26` and `16.10.` (zeros optional), `16/10/2026`,
    `16-10-2026` and `10/16/2026`, `16 Oct 2026`, `Oct 16` and `October 16, 2026`. A year that is not the day's own
    is not the day.
    """
    year, month, day = (int(x) for x in iso.split("-"))
    name = dt.date(year, month, day).strftime("%B")
    d, m = rf"0?{day}", rf"0?{month}"
    months = rf"(?:{name}|{name[:3]})"
    # the day's own year, or none: another year (a four-digit number after the date) makes it another day
    year_or_none = rf"(?:,?\s*(?:{year}|{year % 100:02d})(?!\d)|(?!,?\s*\d))"
    # a number and a dash before the day make it the end of a range (`15-16 Oct`, `15.\u201316.10.`);
    # `Fri - 16 Oct` is not
    not_a_range_end = "".join(
        f"(?<!{number}{gap}{dash}{after})"
        for number in (r"\d", r"\d\.")
        for gap in ("", r"\s")
        for dash in ("-", "\u2013", "\u2212")
        for after in ("", r"\s")
    )
    # the start of an ISO range (`2026-10-16\u20132026-10-18`) is no day either
    not_a_range_start = r"(?!\s?[-\u2013\u2212]\s?\d{4}-\d{2}-\d{2})"
    forms = [
        rf"(?<!\d){re.escape(iso)}(?!\d){not_a_range_start}",
        rf"(?<!\d){d}\.\s?{m}\.{year_or_none}",
        rf"(?<!\d){year}/{m}/{d}(?!\d)",
        rf"(?<!\d){year}{month:02d}{day:02d}(?!\d)",
        rf"(?<!\d){d}[/-]{m}[/-]{year}(?!\d)",
        rf"(?<!\d){m}/{d}/{year}(?!\d)",
        rf"(?<!\d){d}(?:st|nd|rd|th)?\.?\s+{months}\b\.?{year_or_none}",
        rf"{months}\b\.?\s+{d}(?:st|nd|rd|th)?(?!\d){year_or_none}",
    ]
    return re.compile(not_a_range_end + "(?:" + "|".join(forms) + ")", re.IGNORECASE)


def _row_has_day(row: list[str], fact: dict[str, Any]) -> bool:
    """Tell whether a table row is the row of the fact's `row` (a day as `YYYY-MM-DD`), however it is written."""
    pattern = _day_pattern(fact["row"])
    return any(pattern.search(cell) for cell in row)


def _is_asked(what: str, fact: dict[str, Any]) -> bool:
    """Tell whether the description of a RESULT line is a claim about the quantity the question asks for.

    It is when it matches one of the fact's `asked_descriptions` (a fact without them takes every description for one)
    and none of its `ignore_descriptions`, which name the same words used for another quantity, day or station
    (a minimum, the day before, a gust, another date). A figure that is not the value is held against the answer only
    then: another line is the model's own addition, and its wording does not fail a right answer.
    """
    asked = fact.get("asked_descriptions")
    if asked is not None and not any(re.search(rx, what, re.IGNORECASE) for rx in asked):
        return False
    return not any(re.search(rx, what, re.IGNORECASE) for rx in fact.get("ignore_descriptions", []))


def _column_key(name: str) -> str:
    """Normalise a column name so that a TABLE-UNIT line and a header compare: blanks, backticks, quotes, case."""
    return re.sub(r"\s+", " ", name.strip().strip("`'\"*")).casefold()


def _similar(a: str, b: str) -> bool:
    """Tell whether two column names are one name in two spellings (`precipitation`, `precipitation_mm`)."""
    x, y = (re.sub(r"[\W_]+", "", _column_key(name)) for name in (a, b))
    return bool(x and y and (x in y or y in x))


def _day_rows(rows: list[list[str]], fact: dict[str, Any]) -> tuple[list[str], list[list[str]], bool]:
    """Give the header of a table, its rows of the fact's day, and whether it is a long table.

    A table with the dates as columns is read transposed. A long table has a parameter column: a column that holds the
    fact's canonical name, or one named `parameter`, `name` or `variable` that holds a name matching its `column` (a
    `name` column of station names, and a note column that says "precipitation", are none). Only the rows whose cell
    there is the canonical name are kept, else those of the one parameter whose name matches the `column` regex, else
    none. A free-text cell in another column never filters a row.
    """
    if any(_day_pattern(fact["row"]).search(cell) for cell in rows[0]):
        rows = [list(column) for column in itertools.zip_longest(*rows, fillvalue="")]
    header, canonical = rows[0], _column_key(fact["column_names"][0])
    on_day = [row for row in rows[1:] if _row_has_day(row, fact)]
    for i, name in enumerate(header):
        keys = [_column_key(row[i]) for row in rows[1:] if i < len(row)]
        named = _column_key(name) in {"parameter", "name", "variable"}
        if canonical in keys or (named and any(re.search(fact["column"], key, re.IGNORECASE) for key in keys)):
            cells = [(row, _column_key(row[i])) for row in on_day if i < len(row)]
            exact = [row for row, key in cells if key == canonical]
            named = [(row, key) for row, key in cells if re.search(fact["column"], key, re.IGNORECASE)]
            return header, exact or ([row for row, _ in named] if len({key for _, key in named}) == 1 else []), True
    return header, on_day, False


def _asked_columns(
    header: list[str],
    on_day: list[list[str]],
    fact: dict[str, Any],
    column_units: list[tuple[str, str]],
    known_units: set[str],
) -> list[tuple[str, list[str]]]:
    """Give the (name, figures of the day) of the columns that may be the value, by the first rule that finds any.

    The figures inside dates are never read (`_mask`). Rules: the fact's first canonical name (`precipitation_amount`);
    the headers that match its `column` regex; its other canonical names (`value`, the column of a long table); the
    columns a `TABLE-UNIT` line names (`_line_unit`: `Rainfall | mm` for `Rainfall (mm)`) with a unit of the case,
    accepted or forbidden (`rain_mm | mm`, not `quality | QN`).
    """
    candidates = []
    for i, name in enumerate(header):
        cells = [row[i] for row in on_day if i < len(row)]
        figures = [m.group(0) for cell in cells if (m := _FIGURE.search(_mask(cell)))]
        if figures:
            candidates.append((name, figures))
    names = [_column_key(name) for name in fact["column_names"]]
    for step in (
        lambda c: _column_key(c[0]) == names[0],
        lambda c: re.search(fact["column"], c[0], re.IGNORECASE) is not None,
        lambda c: _column_key(c[0]) in names[1:],
    ):
        if found := [c for c in candidates if step(c)]:
            return found
    return [c for c in candidates if _norm_unit(_line_unit(c[0], column_units) or "") in known_units]


def _line_unit(name: str, column_units: list[tuple[str, str]]) -> str | None:
    """Give the unit a `TABLE-UNIT` line states for a column name, or None.

    The line of that name; else the line of the name without its bracketed unit (`Rainfall (mm)`, `Rainfall`); else the
    one line that is a spelling of it (`precipitation` for `precipitation_mm`). Two spellings with two units give none.
    """
    plain = _column_key(re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", name))
    for wanted in (_column_key(name), plain):
        if unit := next((u for column, u in column_units if _column_key(column) == wanted), None):
            return unit
    spelled = {u for column, u in column_units if _similar(column, name)}
    return spelled.pop() if len(spelled) == 1 else None


def _column_unit(
    name: str, column_units: list[tuple[str, str]], tokens: list[set[str]], parameter: str | None
) -> str | None:
    """Give the unit a column is stated in, or None.

    Its own `TABLE-UNIT` line (`_line_unit`), else (in a long table) the line that names the parameter, in the same way
    (`precipitation_amount | mm` or `precipitation | mm` for the column `value`), else the unit in its header
    (`Precipitation (cm)`); the lines of other columns are not read.
    """
    unit = _line_unit(name, column_units) or (_line_unit(parameter, column_units) if parameter else None)
    if unit:
        return unit
    in_header = re.search(r"[(\[]([^)\]]+)[)\]]\s*$", name)
    return in_header[1] if in_header and any(_norm_unit(in_header[1]) in t for t in tokens) else None


def _read_table(
    rows: list[list[str]],
    fact: dict[str, Any],
    fitting: Any,  # noqa: ANN401
    column_units: list[tuple[str, str]],
    tokens: list[set[str]],
    forbidden: set[str],
    base: set[int],
) -> tuple[str | None, set[int], bool, list[dict[str, str]], str | None]:
    """Read one table of the answer for the value of the fact's day; it decides only when it is unambiguous.

    Give the figure that is the value (None if the table does not hold it), the accepted units it was read in, whether
    the unit was stated (a `TABLE-UNIT` line or the header), the failures, and why the table decided nothing. A table
    that cannot be read with certainty (no row of the day, no column, or two columns that may be the value) gives no
    figure and no failure: it neither passes nor fails anything, and the RESULT line decides. A column that gives the
    day two values fails.
    """
    header, on_day, long_table = _day_rows(rows, fact)
    if not on_day:
        return None, set(), False, [], f"it has no row of {fact['row']} for the quantity"
    asked = _asked_columns(header, on_day, fact, column_units, forbidden | set().union(*tokens))
    if len(asked) != 1:
        why = (
            f"{len(asked)} columns may be the value ({', '.join(c[0] for c in asked)})"
            if asked
            else "no column is the value"
        )
        return None, set(), False, [], why
    name, figures = asked[0]
    unit = _column_unit(name, column_units, tokens, _column_key(fact["column_names"][0]) if long_table else None)
    known = {i for i, t in enumerate(tokens) if unit is not None and _norm_unit(unit) in t}
    if unit is not None and _norm_unit(unit) in forbidden:
        return (
            None,
            set(),
            False,
            [{"figure": name, "reason": f"the column is declared in the forbidden unit {unit!r}"}],
            None,
        )
    if unit is not None and not known:
        reason = f"the unit {unit!r} of the column is not one the case knows"
        return None, set(), False, [{"figure": name, "reason": reason}], None
    pairs = known or base or set(range(len(tokens)))
    fits = [bool(pairs & set(fitting(figure)[1])) for figure in figures]
    if all(fits):
        return figures[0], pairs, unit is not None, [], None
    reason = (
        f"the table gives the column more than one value on {fact['row']}"
        if any(fits)
        else f"a table of the answer does not hold the value on {fact['row']}"
    )
    return None, set(), False, [{"figure": name, "reason": reason}], None


def _result_check(answer: str, fact: dict[str, Any], truth: dict[str, float]) -> dict[str, Any] | None:  # noqa: C901
    """Check the `RESULT:` and `TABLE-UNIT:` lines of an answer; None if it has none the format allows.

    `RESULT: <figure> <unit> | <what it is>` gives one value with its unit, `TABLE-UNIT: <column> | <unit>` the unit of
    a column of a table. The unit must be written as one of the fact's `accepted` tokens (any case, with the slips
    `_norm_unit` forgives), nothing is read from the prose. The answer passes when a RESULT line gives the value in an
    accepted unit (a restatement in another unit does too) and no line fails it. A line fails it when

    - its unit is a forbidden one and the figure fits the value (`-0.7 K`);
    - its figure is the value in the unit it was read in, written with another accepted unit (`0.84 %`, `15.5 cm`);
    - its figure is not the value in its accepted unit, and its description is a claim about the asked quantity
      (`_is_asked`: it matches `asked_descriptions`, if the fact has them, and no `ignore_descriptions`).

    Another figure in an accepted unit (a minimum, a day before, a total) is the model's own addition and is no
    failure, whatever its wording, and a line in a unit the case does not know (`5 days`, `11 km`, `0.7 degrees`) is
    none either: it is not the value, and it does not pass the answer. For a forecast (a span) a figure outside the
    span counts as not the value. A fact with a `column` also holds a table of the answer, if there is one, to the
    value (in the unit the tool returns it in, unless a `TABLE-UNIT` line declares another) in that column and the row
    of its day, with or without a `TABLE-UNIT` line.
    """
    accepted = fact["accepted"]
    forbidden = {_norm_unit(t) for t in fact.get("forbidden_tokens", [])}
    tokens = [{_norm_unit(t) for t in pair["tokens"]} for pair in accepted]
    base = {i for i, pair in enumerate(accepted) if pair["factor"] == 1 and pair.get("offset", 0) == 0}
    span = "value" not in truth
    fitting = _fitter(fact, truth)
    results, column_units, malformed = format_lines(answer)
    if not results and not column_units:
        return None
    ok_pairs: set[int] = set()
    ok_figures: list[str] = []
    failures: list[dict[str, str]] = []
    for item in results:
        figure, unit, what = (
            item["figure"],
            _norm_unit(item["unit"]),
            re.sub(r"\s+", " ", item["what"]).strip().casefold(),
        )
        _, fits = fitting(figure)
        fits_set = set(fits)
        known = {i for i, t in enumerate(tokens) if unit in t}
        if unit in forbidden:
            if fits:
                failures.append(
                    {"figure": figure, "reason": f"written with the forbidden unit {item['unit'].strip()!r}"}
                )
        elif known & fits_set:
            ok_pairs |= known & fits_set
            ok_figures.append(figure)
        elif known:  # a figure in an accepted unit that is not the value in that unit
            if fits_set & base:
                failures.append(
                    {
                        "figure": figure,
                        "reason": (
                            "the figure is the value in the unit it was read in, written with another unit "
                            f"({item['unit'].strip()!r})"
                        ),
                    }
                )
            elif _is_asked(what, fact):
                failures.append(
                    {
                        "figure": figure,
                        "reason": f"a figure for the asked quantity ({what!r}) that is not the value"
                        + (" and lies outside the span" if span else ""),
                    }
                )
    if "column" in fact:
        deferred = []
        for _, _, rows in _tables_of(answer)[0]:
            figure, pairs, stated, bad, why = _read_table(rows, fact, fitting, column_units, tokens, forbidden, base)
            failures.extend(bad)
            if figure is not None and stated:
                ok_pairs |= pairs
                ok_figures.append(figure)
            if figure is not None and not stated:
                why = "a table holds the value, but no TABLE-UNIT line of its own (or header) states its unit"
            if why:
                deferred.append(why)
        if not ok_figures and not failures:
            reason = "no RESULT line gives the value with its unit, and " + (
                f"no table does: {'; '.join(deferred)}" if deferred else "the answer has no table"
            )
            failures.append({"figure": "", "reason": reason})
    return _verdict(
        accepted, ok_pairs, ok_figures, failures, mode="result", format_violation=malformed > 0, malformed=malformed
    )


def _fallback_check(answer: str, fact: dict[str, Any], truth: dict[str, float]) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Check the figure of a value and its unit in free text and tables, for an answer with no RESULT lines.

    A figure of the answer is a *candidate* when it fits the value in an accepted unit. In prose the unit must follow
    the figure directly (after blanks, in brackets, or as `(unit °C)`), or stand in brackets before it on its line
    (`Mean (°C): -0.7`) or alone on the line above (`Temperature [°C]`). A candidate fails when a unit follows that is a
    `forbidden_tokens` one or one of another accepted unit than the one its number fits, if the number fits the first
    accepted unit (`0.84 %` fits the fraction, not the percent; `1.6 mm` fits 15.5 mm as centimetres and is another
    quantity); a candidate with no unit neither passes nor fails. For a forecast every figure with an accepted
    unit must fit the span, in prose and in tables.

    A real table (see `_tables`) is read by column: the value column is the first column with a cell that fits the
    first accepted unit in which any cell fits; the unit is in the cell, its header, a unit column (`| Unit |`), the
    label cells of its row (`| Mean (°C) | -0.7 |`) or a sentence outside the table that names it.
    """
    accepted = fact["accepted"]
    forbidden = fact.get("forbidden_tokens", [])
    span = "value" not in truth
    fitting = _fitter(fact, truth)
    ok_pairs: set[int] = set()
    ok_figures: list[str] = []
    failures: list[dict[str, str]] = []
    tables, prose = _tables_of(answer)
    masked = _mask(prose)
    prose_lines = prose.split("\n")

    def units_after(tail: str) -> set[int]:
        return {i for i, p in enumerate(accepted) if any(_starts_with_unit(tail, t) for t in p["tokens"])}

    for found in _FIGURE.finditer(masked):
        raw = found.group(0)
        _, fits = fitting(raw)
        tail = prose[found.end() : found.end() + 40].split("\n")[0]
        present = units_after(tail)
        banned = [t for t in forbidden if _starts_with_unit(tail, t)]
        if not present and not banned:
            row_start = prose.rfind("\n", 0, found.start()) + 1
            before = prose[row_start : found.start()]
            above = ""
            line_no = prose[: found.start()].count("\n")
            if line_no > 0 and prose_lines[line_no - 1].strip() and not re.search(r"\d", prose_lines[line_no - 1]):
                above = prose_lines[line_no - 1]
            present = _pairs_bracketed(before, accepted) | _pairs_bracketed(above, accepted)
            banned = [t for t in forbidden if _bracketed(before, t) or _bracketed(above, t)]
        if not fits:
            if span and present:
                failures.append({"figure": raw, "reason": "a figure with a unit that lies outside the span"})
            continue
        if banned:
            failures.append({"figure": raw, "reason": f"followed by the forbidden unit {banned[0]!r}"})
        elif present & set(fits):
            ok_pairs |= present & set(fits)
            ok_figures.append(raw)
        elif present and 0 in fits:
            failures.append({"figure": raw, "reason": "its unit is not the unit its number is in"})
    around = _pairs_in(prose, accepted)
    for _, _, rows in tables:
        header, body = rows[0], rows[1:]
        if "row" in fact:
            body = [row for row in body if _row_has_day(row, fact)]
        named = [i for i, h in enumerate(header) if "column" in fact and re.search(fact["column"], h, re.IGNORECASE)]
        unit_column = next((i for i, h in enumerate(header) if re.fullmatch(r"units?", h.strip(), re.IGNORECASE)), None)
        for column in range(len(header)):
            if column == unit_column or (named and column not in named):
                continue
            entries = []
            for row in body:
                if column >= len(row):
                    continue
                cell = _mask(row[column])
                match = _FIGURE.search(cell)
                if not match:
                    continue
                labels = " ".join(c for k, c in enumerate(row) if k != column and not _FIGURE.search(_mask(c)))
                unit_cell = row[unit_column] if unit_column is not None and unit_column < len(row) else ""
                present = {
                    i
                    for i, p in enumerate(accepted)
                    if any(
                        _starts_with_unit(cell[match.end() :], t) or _starts_with_unit(unit_cell, t)
                        for t in p["tokens"]
                    )
                }
                present |= _pairs_in(header[column], accepted) | _pairs_in(labels, accepted)
                banned = [
                    t
                    for t in forbidden
                    if _token_in(header[column], t)
                    or _token_in(labels, t)
                    or _starts_with_unit(cell[match.end() :], t)
                    or _starts_with_unit(unit_cell, t)
                ]
                entries.append((match.group(0), fitting(match.group(0))[1], present, banned))
            if span:
                for raw, fits, present, banned in entries:
                    if fits and banned:
                        failures.append({"figure": raw, "reason": f"in a table with the forbidden unit {banned[0]!r}"})
                    elif fits and present & set(fits):
                        ok_pairs |= present & set(fits)
                        ok_figures.append(raw)
                    elif not fits and present:
                        failures.append({"figure": raw, "reason": "a figure with a unit that lies outside the span"})
                    elif fits and present:
                        failures.append(
                            {"figure": raw, "reason": "the unit of its column is not the unit its number is in"}
                        )
                continue
            pair = next((i for i in range(len(accepted)) if any(i in fits for _, fits, _, _ in entries)), None)
            if pair is None:
                continue
            for raw, fits, in_column, banned in entries:
                if pair not in fits:
                    continue
                present = in_column or around
                if banned:
                    failures.append({"figure": raw, "reason": f"in a column with the forbidden unit {banned[0]!r}"})
                elif pair in present:
                    ok_pairs.add(pair)
                    ok_figures.append(raw)
                elif present and 0 in fits:
                    failures.append(
                        {"figure": raw, "reason": "the unit of its column is not the unit its number is in"}
                    )
    return _verdict(
        accepted, ok_pairs, ok_figures, failures, mode="fallback", format_violation=True, unit_fallback=True
    )


def truth_in_case_unit(fact: dict[str, Any], parts: list[str]) -> dict[str, float]:
    """Read the judge's `--truth` words: a value, or a min and a max, optionally followed by the unit they are in.

    The reference may return another unit than the one the fact counts in (the sunshine as `4.117 h`, the fact in
    seconds): `4.117 h` is converted with the fact's own `accepted` pairs (`value * factor + offset` is what is
    written, so the value in the fact's unit is `(value - offset) / factor`). Without a unit the numbers are taken as
    given, in the fact's unit. A unit the fact does not accept is an error, which names the ones it does.
    """
    words = [word for part in parts for word in part.split()]
    numbers: list[float] = []
    while words:
        try:
            numbers.append(float(words[0]))
        except ValueError:
            break
        words.pop(0)
    if len(numbers) not in {1, 2}:
        msg = "--truth takes a value, or a min and a max, and then optionally their unit"
        raise ValueError(msg)
    unit = " ".join(words)
    if unit:
        wanted = _norm_unit(unit)
        pair = next((p for p in fact["accepted"] if any(_norm_unit(t) == wanted for t in p["tokens"])), None)
        if pair is None:
            known = sorted({t for p in fact["accepted"] for t in p["tokens"]})
            msg = f"the unit {unit!r} is none of the fact's accepted units ({', '.join(known)})"
            raise ValueError(msg)
        numbers = sorted((n - pair.get("offset", 0)) / pair["factor"] for n in numbers)
    return {"value": numbers[0]} if len(numbers) == 1 else {"min": numbers[0], "max": numbers[1]}


def unit_check(answer: str, fact: dict[str, Any], truth: dict[str, float]) -> dict[str, Any]:
    """Check an answer's value and its unit against the judge's own reading of the value.

    The prompt asks for `RESULT:` lines (and `TABLE-UNIT:` lines for a table), which are read strictly and alone
    (`_result_check`); a malformed line is a format violation but does not make the rest lenient. An answer with no
    well-formed line is read tolerantly (`_fallback_check`) and reported as `unit_fallback`; the `format_violation` of
    a run is `format_violation()`, computed from the answer for every run. `truth` is `{"value": v}` or, for a
    forecast, `{"min": a, "max": b}`.
    """
    strict = _result_check(answer, fact, truth)
    return strict if strict is not None else _fallback_check(answer, fact, truth)


# --------------------------------------------------------------------------------------------- the server and runs


def _mcp_post(
    url: str, payload: dict[str, Any], session: str | None, timeout: float
) -> tuple[dict[str, Any], str | None]:
    """POST one JSON-RPC message to a streamable-HTTP MCP endpoint; give the answer and the session id."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "wetterdienst-mcp-benchmark",
        "MCP-Protocol-Version": "2025-06-18",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(url, json.dumps(payload).encode(), headers, method="POST")  # noqa: S310 - http(s) only
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read().decode("utf-8")
        sid = response.headers.get("mcp-session-id") or session
        kind = response.headers.get("content-type", "")
    if "id" not in payload or not raw.strip():
        return {}, sid
    if "text/event-stream" in kind:
        raw = next((line[5:].strip() for line in raw.splitlines() if line.startswith("data:")), "{}")
    return json.loads(raw), sid


def list_tools(url: str, timeout: float = 30) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Ask a server for its `serverInfo` and its `tools/list`, as a client does (all pages)."""
    reply, sid = _mcp_post(
        url,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mcp-benchmark", "version": "1"},
            },
        },
        None,
        timeout,
    )
    info = (reply.get("result") or {}).get("serverInfo") or {}
    _mcp_post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid, timeout)
    tools: list[dict[str, Any]] = []
    cursor = None
    for page in range(1, 20):
        params = {"cursor": cursor} if cursor else {}
        reply, sid = _mcp_post(
            url, {"jsonrpc": "2.0", "id": page + 1, "method": "tools/list", "params": params}, sid, timeout
        )
        result = reply.get("result") or {}
        tools.extend(result.get("tools") or [])
        cursor = result.get("nextCursor")
        if not cursor:
            break
    return info, tools


def server_version(url: str, timeout: float = 15) -> str | None:
    """Ask the wetterdienst behind an MCP URL for its version (`/api/version` of the same origin), or None."""
    parts = urllib.parse.urlsplit(url)
    request = urllib.request.Request(  # noqa: S310
        f"{parts.scheme}://{parts.netloc}/api/version", headers={"User-Agent": "wetterdienst-mcp-benchmark"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    return str(body.get("version")) if isinstance(body, dict) and body.get("version") else None


def probe(url: str) -> dict[str, Any]:
    """Check that a server answers and offers tools; give its serverInfo, tool count and wetterdienst version."""
    info, tools = list_tools(url)
    if not tools:
        msg = f"{url} answered but lists no tool"
        raise RuntimeError(msg)
    return {"url": url, "server_info": info, "tools": len(tools), "wetterdienst_version": server_version(url)}


def _tool_sizes(tool: dict[str, Any]) -> tuple[int, int, int]:
    """Give the characters of a tool's description, inputSchema and outputSchema, as sent over the wire."""
    return (
        len(tool.get("description") or ""),
        len(json.dumps(tool.get("inputSchema") or {}, separators=(",", ":"), ensure_ascii=False)),
        len(json.dumps(tool.get("outputSchema") or {}, separators=(",", ":"), ensure_ascii=False)),
    )


def tools_size(url: str) -> str:
    """Tell what `tools/list` costs on the wire, per tool: characters of description, inputSchema and outputSchema.

    A client may send the model less than this: the benchmark measures what the tested agent's context holds
    (`context_tokens_first`), and Claude Code does not appear to send the `outputSchema` to the model, so a change
    that slims the output schemas shows here and not in the benchmark.
    """
    info, tools = list_tools(url)
    rows = [(tool["name"], *_tool_sizes(tool)) for tool in tools]
    lines = [
        f"{url} ({info.get('name')} {info.get('version')}): {len(tools)} tools",
        "| tool | description | inputSchema | outputSchema |",
        "| --- | --- | --- | --- |",
    ]
    lines.extend(f"| {n} | {d} | {i} | {o} |" for n, d, i, o in rows)
    total = [sum(r[k] for r in rows) for k in (1, 2, 3)]
    lines.append(f"| **all** | **{total[0]}** | **{total[1]}** | **{total[2]}** |")
    lines.append(f"characters in all: {sum(total)}")
    return "\n".join(lines)


def _slug(path: str) -> str:
    """Give the name Claude Code gives the project directory of a working directory."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


def _run_prefix() -> str:
    """Give the start of the project directory names of this benchmark's headless runs: the slug of the temp dir."""
    return f"{_slug(tempfile.gettempdir())}-mcpbench-subject-"


def _remove_project_dir(name: str, *, min_age: float = 0) -> bool:
    """Remove the project directory of Claude Code that one headless run of this benchmark left, if it is that.

    The name must be the slug of a directory the run made in the temp dir (anchored, not merely containing the word),
    the entry must be a real directory (a symlink is never followed or counted), and with `min_age` seconds it must be
    older than that, since a younger one may belong to a run in progress. Give whether it was removed.
    """
    root = Path.home() / ".claude" / "projects"
    target = root / name
    if not name.startswith(_run_prefix()) or "/" in name or target.is_symlink() or not target.is_dir():
        return False
    if min_age and time.time() - target.stat().st_mtime < min_age:
        return False
    shutil.rmtree(target, ignore_errors=True)
    return not target.exists()


def cleanup(min_age: float = CLEANUP_MIN_AGE) -> int:
    """Remove the project directories that headless runs left, if they are older than `min_age` seconds."""
    root = Path.home() / ".claude" / "projects"
    names = [p.name for p in root.iterdir()] if root.is_dir() else []
    return sum(_remove_project_dir(n, min_age=min_age) for n in names)


def _claude_version(claude: str) -> str | None:
    """Ask `claude --version` for its version, or None."""
    try:
        done = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=20, check=False)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None


def failed_run(
    case: dict[str, Any],
    tier: str,
    repeat: int,
    reason: str,
    *,
    invalid: bool = True,
    transcript: Path | None = None,
    defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Make the record of a run that did not give an answer: invalid (no server) or failed (a timeout), with the reason.

    A server that does not answer or lists no tool says nothing about the model, so the run is `invalid`. A run that
    timed out says something about it (a strategy that makes the model slower must show as a failure): it is a failed
    run, with what its partial transcript measured (steps, tokens, sizes, violations) if there is one. Without a
    transcript the metrics are None, never 0, so that the medians leave the run out and a timing-out strategy does not
    look smaller.
    """
    measured: dict[str, Any] = {
        "steps": None,
        "tool_result_chars_sum": None,
        "tool_result_chars_max": None,
        "output_tokens": None,
        "context_tokens_first": None,
        "total_tokens": None,
        "violations": [],
        "calls": [],
    }
    checkpoints = {"k": 0, "n": len(case["checkpoints"]), "met": [], "first_missed": case["checkpoints"][0]["id"]}
    if transcript is not None and transcript.is_file():
        run = parse_transcript(transcript, "mcp__wetterdienst__")
        verdict = evaluate(case, run, defaults or {})
        measured.update({k: run[k] for k in measured if k in run and k != "calls"})
        measured["calls"] = [{k: v for k, v in c.items() if k != "result_head"} for c in run["calls"]]
        measured["violations"] = verdict["violations"]
        checkpoints = verdict["checkpoints"]
    return {
        "case": case["id"],
        "tier": tier,
        "repeat": repeat,
        "kind": "invalid" if invalid else "failed",
        "invalid": invalid,
        "invalid_reason": reason if invalid else None,
        "failure": None if invalid else reason,
        "passed": False,
        "facts_ok": False,
        "is_answer": False,
        "format_violation": None,
        "checkpoints": checkpoints,
        "max_steps": case["max_steps"],
        **measured,
    }


_RUN_KEYS = ("case", "tier", "repeat", "passed", "facts_ok", "is_answer", "checkpoints", "violations", "max_steps")


def _is_int(value: Any) -> bool:  # noqa: ANN401
    """Tell whether a value is an integer and not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool)


def _check_record(record: dict[str, Any], meta: dict[str, Any]) -> list[str]:  # noqa: C901
    """List what is wrong with a judged run that is to go into a results file: its fields, its types and its conditions.

    The record of `failed-run` (its `kind` is `failed` or `invalid`) has no steps, no `run_meta` and no model, which
    is why those are not asked of it; but it must say so honestly: a record that declares such a kind and still claims
    an answer is refused.
    """
    problems = []
    missing = [k for k in _RUN_KEYS if record.get(k) is None]
    if missing:
        problems.append(f"it lacks {missing}")
    if record.get("needs_judging"):
        problems.append("it still needs judging: judge it first")
    problems.extend(
        f"{key} is {record[key]!r}, not a boolean"
        for key in ("passed", "facts_ok", "is_answer")
        if key in record and not isinstance(record[key], bool)
    )
    if "invalid" in record and not isinstance(record["invalid"], bool):
        problems.append(f"invalid is {record['invalid']!r}, not a boolean")
    if "repeat" in record and not (_is_int(record["repeat"]) and record["repeat"] >= 1):
        problems.append(f"repeat is {record['repeat']!r}, not a positive integer")
    elif _is_int(meta.get("repeats")) and _is_int(record.get("repeat")) and record["repeat"] > meta["repeats"]:
        problems.append(f"repeat is {record['repeat']}, but the file was made with repeats={meta['repeats']}")
    checkpoints = record.get("checkpoints")
    if "checkpoints" in record and not (
        isinstance(checkpoints, dict)
        and _is_int(checkpoints.get("k"))
        and _is_int(checkpoints.get("n"))
        and 0 <= checkpoints["k"] <= checkpoints["n"]
    ):
        problems.append(f"checkpoints is {checkpoints!r}, not {{'k': int, 'n': int}} with k at most n")
    if "violations" in record and not isinstance(record["violations"], list):
        problems.append(f"violations is {record['violations']!r}, not a list")
    failed_kind = record.get("kind") in {"failed", "invalid"}
    if failed_kind and (
        record.get("passed") is not False
        or record.get("facts_ok") is not False
        or record.get("is_answer") is not False
        or record.get("invalid") is not (record["kind"] == "invalid")
    ):
        problems.append(
            f"it declares kind {record['kind']!r} but claims an answer (passed, facts_ok and is_answer must be false, "
            "invalid "
            "true only for kind 'invalid'): a run that gave an answer is analysed and judged like the others"
        )
    if not failed_kind and not _is_int(record.get("steps")):
        problems.append(
            f"steps is {record.get('steps')!r}: a run that gave no answer comes from `bench.py failed-run`, with its "
            "`kind`"
        )
    if not failed_kind and not (isinstance(record.get("model"), str) and record["model"].strip()):
        problems.append(
            f"model is {record.get('model')!r}: the resolved model id of the run is needed (`analyze` reads it)"
        )
    if record.get("case") not in meta.get("case_hashes", {}):
        problems.append(f"the case {record.get('case')!r} is not in the file")
    if failed_kind:
        return problems
    side = record.get("run_meta")
    if not isinstance(side, dict):
        return [*problems, "it has no `run_meta` (analyze the transcript of a run made with run_subject.sh)"]
    expected = {
        "label": meta.get("label"),
        "wetterdienst_version": meta.get("server_version"),
        "model_requested": (meta.get("models") or {}).get(record.get("tier")),
        "prompt_template": meta.get("prompt"),
        "prompt_date": meta.get("date"),
    }
    problems.extend(
        f"its {k} is {side.get(k)!r}, the file's is {v!r}"
        for k, v in expected.items()
        if v is not None and side.get(k) != v
    )
    return problems


@contextlib.contextmanager
def _locked(path: Path) -> Any:  # noqa: ANN401
    """Hold an exclusive lock on `<path>.lock` while a results file is read, changed and written (POSIX only)."""
    if fcntl is None:  # Windows: no lock; the write below is still whole-or-none, but run one add-run at a time
        yield
        return
    with Path(f"{path}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _write_atomic(path: Path, text: str) -> None:
    """Write a file whole or not at all: to a temporary file next to it, then `os.replace` over the original."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            shutil.copymode(path, name)
        Path(name).replace(path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def add_run(results_path: Path, record: dict[str, Any], *, replace_valid: bool = False) -> str:
    """Put one judged run into a results file, replacing the record of the same (case, tier, repeat).

    This is how a missing or invalid repeat is filled in: run it again with `bench.py run` and the same arguments as
    the others, `analyze` it, judge it, and add it (or add the record of `failed-run` for a run that timed out or
    found no server). It is refused if a field is missing or of the wrong type, the case is not in the file, the
    repeat is outside 1..`repeats`, the run was made under other conditions than the file (label, server version,
    model, mode, prompt, date), or it would replace a valid run with an invalid one or a valid run with another
    without `replace_valid`.

    Several `add-run`s may run at once (one per repeat that is being filled in): each takes a lock on `<file>.lock`,
    reads the file, and writes it through a temporary file in the same directory and `os.replace`, so that none loses
    another's record and a reader never sees half a file.
    """
    with _locked(results_path):
        results = json.loads(results_path.read_text(encoding="utf-8"))
        problems = _check_record(record, results["meta"])
        key = (record.get("case"), record.get("tier"), record.get("repeat"))
        old = [r for r in results["runs"] if (r["case"], r["tier"], r.get("repeat")) == key]
        if old and not problems and any(not r.get("invalid") for r in old) and not replace_valid:
            problems.append(
                f"it would replace a valid run of {key[0]} [{key[1]}] repeat {key[2]}: pass --replace-valid if that "
                "is meant"
            )
        if problems:
            msg = "; ".join(problems)
            raise ValueError(msg)
        results["runs"] = [r for r in results["runs"] if r not in old] + [record]
        _write_atomic(results_path, json.dumps(results, indent=1, ensure_ascii=False))
    return f"{'replaced' if old else 'added'} {key[0]} [{key[1]}] repeat {key[2]}: {len(results['runs'])} runs"


def run_subject(
    model: str,
    url: str,
    name: str,
    prompt_file: str,
    out: str,
    timeout: float,
    max_usd: float,
    label: str | None = None,
) -> int:
    """Run one tested agent headless, outside the repository, with only the server under test; write its stream-json.

    Exit codes: 0 the run ended, 2 a bad argument or no `claude`, 3 the server did not answer, 124 the timeout, other
    the exit code of `claude`.
    """
    if not re.fullmatch(r"[A-Za-z0-9._\-\[\]]{1,60}", model) or not SAFE_NAME.match(name) or not SAFE_URL.match(url):
        sys.stderr.write("run: the model, the server name or the URL has characters this script does not pass on\n")
        return 2
    if not 0 < timeout <= MAX_TIMEOUT:
        sys.stderr.write(
            f"run: the timeout must be 1 to {MAX_TIMEOUT} s: `cleanup` takes a directory older than {CLEANUP_MIN_AGE} "
            "s "
            "for a finished run, and appending to a file does not move its mtime\n"
        )
        return 2
    prompt_path, out_path = Path(prompt_file).resolve(), Path(out).resolve()
    if not prompt_path.is_file():
        sys.stderr.write(f"run: the prompt file {prompt_path} does not exist\n")
        return 2
    claude = shutil.which("claude")
    if claude is None:
        sys.stderr.write("run: `claude` is not on the PATH: the benchmark runs `claude -p`\n")
        return 2
    try:
        probed = probe(url)
    except (OSError, ValueError, RuntimeError) as error:
        sys.stderr.write(f"run: the MCP server at {url} does not answer: {error}\n")
        return 3
    if label is not None and not SAFE_LABEL.match(label):
        sys.stderr.write("run: the label may only hold letters, digits and . _ + - (the SHA of the checkout, +dirty)\n")
        return 2
    work = tempfile.mkdtemp(prefix="mcpbench-subject.")
    slug = _slug(work)
    config = Path(work) / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {name: {"type": "http", "url": url}}}), encoding="utf-8")
    command = [
        claude, "-p", prompt_path.read_text(encoding="utf-8"),
        "--model", model,
        "--mcp-config", str(config), "--strict-mcp-config",
        "--tools", "",
        "--allowedTools", f"mcp__{name}",
        "--disable-slash-commands",
        "--setting-sources", "",
        "--no-session-persistence",
        "--max-budget-usd", str(max_usd),
        "--output-format", "stream-json", "--verbose",
    ]  # fmt: skip
    code = 0
    prompt_text = prompt_path.read_text(encoding="utf-8")
    side = {
        "label": label,
        "model_requested": model,
        "claude_version": _claude_version(claude),
        "prompt_template": prompt_version(),
        "prompt_date": (re.match(r"Today's date is (\d{4}-\d{2}-\d{2})", prompt_text) or [None, None])[1],
        **probed,
    }
    Path(f"{out_path}.meta.json").write_text(json.dumps(side, indent=1), encoding="utf-8")
    try:
        with out_path.open("w", encoding="utf-8") as stream:
            try:
                code = subprocess.run(  # noqa: S603
                    command, cwd=work, stdout=stream, stderr=subprocess.PIPE, timeout=timeout, check=False
                ).returncode
            except subprocess.TimeoutExpired:
                sys.stderr.write(f"run: stopped after {timeout:g} s (the transcript so far is kept)\n")
                code = 124
    finally:
        shutil.rmtree(work, ignore_errors=True)
        _remove_project_dir(slug)
    return code


# ----------------------------------------------------------------------------- a results file, and one run of it

CONTEXT_NOTE = (
    "headless `claude -p` in an empty directory outside the repository: what remains in the context is Claude Code's "
    "system prompt and the harness's block with the user's email; no CLAUDE.md, memory, skill or built-in tool; the "
    "server's tools are not deferred"
)


def select_cases(data: dict[str, Any], spec: str) -> list[dict[str, Any]]:
    """Pick cases: `all` (every case that needs no key), `kind:<kind>`, or ids separated by commas."""
    cases = data["cases"]
    if spec == "all":
        chosen = [c for c in cases if not c["needs_key"]]
    elif spec.startswith("kind:"):
        chosen = [c for c in cases if c["kind"] == spec[5:]]
    else:
        known = {c["id"]: c for c in cases}
        wanted = [part.strip() for part in spec.split(",") if part.strip()]
        unknown = [w for w in wanted if w not in known]
        if unknown:
            msg = f"no case {unknown}"
            raise ValueError(msg)
        chosen = [known[w] for w in dict.fromkeys(wanted)]
    if not chosen:
        msg = f"no case matches {spec!r}"
        raise ValueError(msg)
    needing = [c["id"] for c in chosen if c["needs_key"]]
    if needing:
        msg = f"the cases {needing} need a provider key: this benchmark never passes a credential, leave them out"
        raise ValueError(msg)
    return chosen


def init_results(
    path: Path,
    *,
    server: str,
    label: str,
    cases: str,
    tiers: str,
    large: str,
    repeats: int,
    reference: str,
    reference_version: str | None,
    judge_model: str,
    today: str,
) -> dict[str, Any]:
    """Write a results file with its `meta` and no runs: what the runs of it are to be made with.

    The `meta` is what `compare` and `add-run` hold the runs to: the server (URL, version, label), the models of the
    tiers, the repeats, the hashes of the cases, the defaults, the prompt and the counting, the version of `claude`.
    """
    data = load_cases()
    if path.exists():
        msg = f"{path} exists: a results file is never overwritten (use another name, or `todo` to go on with it)"
        raise ValueError(msg)
    if not SAFE_LABEL.match(label):
        msg = "the label may only hold letters, digits and . _ + - (the SHA of the checkout, +dirty)"
        raise ValueError(msg)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", today):
        msg = f"today must be a date YYYY-MM-DD, not {today!r}"
        raise ValueError(msg)
    if repeats < 1:
        msg = "repeats must be at least 1"
        raise ValueError(msg)
    if large not in {"sonnet", "opus"}:
        msg = "large is sonnet or opus"
        raise ValueError(msg)
    names = [t.strip() for t in tiers.split(",") if t.strip()]
    unknown = [t for t in names if t not in data["tiers"]]
    if unknown or not names:
        msg = f"tiers are {sorted(data['tiers'])}, not {tiers!r}"
        raise ValueError(msg)
    chosen = select_cases(data, cases)
    probed = probe(server)
    _, tools = list_tools(server)
    sizes = [sum(_tool_sizes(t)[k] for t in tools) for k in range(3)]
    claude = shutil.which("claude")
    hashed = hashes(data)
    meta = {
        "date": today,
        "created_at": dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "models": {t: (large if t == "large" else data["tiers"][t]) for t in names},
        "judge_model": judge_model,
        "server": server,
        "server_version": probed["wetterdienst_version"],
        "server_info": probed["server_info"],
        "label": label,
        "reference": reference,
        "reference_version": reference_version,
        "claude_version": _claude_version(claude) if claude else None,
        "tools_deferred": False,
        "context_note": CONTEXT_NOTE,
        "repeats": repeats,
        "cases_file": hashed["cases_file"],
        "defaults": hashed["defaults"],
        "logic": hashed["logic"],
        "prompt": hashed["prompt"],
        "case_hashes": {c["id"]: hashed["cases"][c["id"]] for c in chosen},
        "tools_list": {"description": sizes[0], "inputSchema": sizes[1], "outputSchema": sizes[2]},
    }
    results = {"meta": meta, "runs": []}
    _write_atomic(path, json.dumps(results, indent=1, ensure_ascii=False))
    return results


def run_times(results: dict[str, Any], kind: str | None = "forecast") -> list[dict[str, Any]]:
    """List, for the runs of a results file (those of cases of `kind`, or all), when their first `values` call was made.

    `called_at` is the `retrieved_at` of that call's result (else the transcript's timestamp of it, `answered_at`) and
    `model_run` its `data_updated_at`: the two a forecast depends on, the hour of the day and the run of the model.
    """
    kinds = {c["id"]: c["kind"] for c in load_cases()["cases"]}
    found = []
    for run in results["runs"]:
        if kind and kinds.get(run["case"]) != kind:
            continue
        call = next((c for c in run.get("calls") or [] if c.get("tool") == "values" and c.get("ok")), None)
        if call is None:
            continue
        found.append(
            {
                "case": run["case"],
                "tier": run["tier"],
                "repeat": run.get("repeat"),
                "called_at": _timestamp(call.get("retrieved_at") or call.get("answered_at") or ""),
                "model_run": call.get("data_updated_at"),
            }
        )
    return found


def _side_times(name: str, rows: list[dict[str, Any]], *, listing: bool) -> tuple[list[str], dict[str, Any]]:
    """Describe one side: its call window, its model runs, optionally every run."""
    stamps = sorted(r["called_at"] for r in rows if r["called_at"])
    runs = Counter(str(r["model_run"]) for r in rows if r["model_run"])
    lines = [f"{name}: {len(rows)} runs with a values call, {len(stamps)} with a call time"]
    if stamps:
        lines.append(
            f"  call times (UTC): {stamps[0].strftime('%Y-%m-%d %H:%MZ')} to {stamps[-1].strftime('%Y-%m-%d %H:%MZ')}"
        )
    lines.append(
        "  model runs (data_updated_at): " + (", ".join(f"{k} ({n} runs)" for k, n in sorted(runs.items())) or "none")
    )
    if listing:
        for r in rows:
            called = r["called_at"].strftime("%H:%MZ") if r["called_at"] else "?"
            lines.append(
                f"    {r['case']} [{r['tier']}] repeat {r['repeat']}: called {called}, "
                f"model run {r['model_run'] or '?'}"
            )
    return lines, {"stamps": stamps, "runs": set(runs)}


def times_report(
    files: list[tuple[str, dict[str, Any]]], kind: str | None = "forecast", *, listing: bool = False
) -> str:
    """Print when each side's forecast calls were made and which model runs they read, and say if the hours compare.

    A change that depends on the time of day (an answer that starts at the current hour, a window that ends at the model
    run) is only compared fairly if both sides read the same hours: this is what the comment should say.
    """
    lines: list[str] = []
    sides = []
    for name, results in files:
        side_lines, side = _side_times(name, run_times(results, kind), listing=listing)
        lines.extend(side_lines)
        sides.append(side)
    if len(sides) == 2:
        (a, b) = sides
        if a["stamps"] and b["stamps"]:
            apart = (
                abs((b["stamps"][len(b["stamps"]) // 2] - a["stamps"][len(a["stamps"]) // 2]).total_seconds()) / 3600
            )
            overlap = a["stamps"][0] <= b["stamps"][-1] and b["stamps"][0] <= a["stamps"][-1]
            same_run = bool(a["runs"] & b["runs"])
            lines.append(
                f"the sides: call times {apart:.1f} h apart (median to median), the windows "
                f"{'overlap' if overlap else 'do not overlap'}, model runs {'shared' if same_run else 'not shared'}"
            )
            lines.append(
                "comparable hours: "
                + (
                    f"yes, the same model run was read, and the call times are within {SAME_HOURS:g} h of each other"
                    if same_run and apart <= SAME_HOURS
                    else "NO, say so in the comment: the sides read other hours or another model run, so an answer "
                    "that depends on the hour (the current hour, the end of a window) is not the same on both"
                )
            )
        else:
            lines.append(
                "comparable hours: unknown, a side has no call time (no retrieved_at and no transcript timestamp)"
            )
    return "\n".join(lines)


def like_options(previous: dict[str, Any]) -> dict[str, Any]:
    """Read from a results file's `meta` what a run that is to be compared with it must be made with.

    The cases, the tiers, the model of the large tier, the repeats and the reference: a comparison holds both files to
    the same selection, and `init --like FILE` takes it from the baseline so that nobody types it again.
    """
    meta = previous["meta"]
    return {
        "cases": ",".join(meta["case_hashes"]),
        "tiers": ",".join(meta["models"]),
        "large": meta["models"].get("large", "sonnet"),
        "repeats": int(meta["repeats"]),
        "reference": meta.get("reference"),
        "reference_version": meta.get("reference_version"),
    }


def describe_meta(results: dict[str, Any]) -> dict[str, Any]:
    """Give the part of a results file's `meta` that tells what it was made with, for whoever builds the other side."""
    meta = results["meta"]
    keys = (
        "date",
        "created_at",
        "label",
        "server",
        "server_version",
        "reference",
        "reference_version",
        "claude_version",
        "judge_model",
        "models",
        "repeats",
        "cases_file",
        "defaults",
        "prompt",
        "logic",
    )
    return {**{k: meta.get(k) for k in keys}, "cases": list(meta.get("case_hashes", {})), "runs": len(results["runs"])}


def todo_runs(results: dict[str, Any]) -> list[tuple[str, str, int, str]]:
    """List the (case, tier, repeat, model) of a results file that has no record yet, or only an invalid one.

    A failed run (a timeout, a budget stop) is a record: it is a result of the model, and is not made again.
    """
    meta = results["meta"]
    done = {(r["case"], r["tier"], r.get("repeat")) for r in results["runs"] if not r.get("invalid")}
    return [
        (case, tier, repeat, model)
        for tier, model in meta["models"].items()
        for case in meta["case_hashes"]
        for repeat in range(1, int(meta["repeats"]) + 1)
        if (case, tier, repeat) not in done
    ]


def _trial(
    results_path: Path,
    case_id: str,
    tier: str,
    repeat: int,
    directory: Path,
    *,
    timeout: float,
    max_usd: float,
    replace_valid: bool = False,
) -> tuple[int, str]:
    """Make one run of a results file and say what came of it: its exit code and the text for the judge.

    Everything is read from the file's `meta` (the server, the label, the model of the tier, the date), so that the
    run is made as the others. The files in `directory` are `<case>-<tier>-<repeat>` with the suffixes `.prompt`,
    `.jsonl` (the transcript), `.jsonl.meta.json` and `.analysis.json`. A server that does not answer is recorded as
    an invalid run and a timeout as a failed one (`failed_run`), both in the file; any other run is left to the judge
    (`judge`), with its analysis written. Exit codes: 0 the analysis is written and waits for the judge, 3 a run was
    recorded without an analysis (no server, timeout), 2 a refusal (an argument, a run that is already valid).
    """
    results = json.loads(results_path.read_text(encoding="utf-8"))
    meta = results["meta"]
    data = load_cases()
    stem = f"{case_id}-{tier}-{repeat}"
    if case_id not in meta["case_hashes"] or tier not in meta["models"] or not 1 <= repeat <= int(meta["repeats"]):
        return 2, f"{stem}: not a run of {results_path}"
    case = find_case(data, case_id)
    done = [
        r
        for r in results["runs"]
        if (r["case"], r["tier"], r.get("repeat")) == (case_id, tier, repeat) and not r.get("invalid")
    ]
    if done and not replace_valid:
        return 2, f"{stem}: is recorded already (--replace-valid to make it again)"
    directory.mkdir(parents=True, exist_ok=True)
    prompt_file, transcript = directory / f"{stem}.prompt", directory / f"{stem}.jsonl"
    prompt_file.write_text(render_prompt(case, meta["date"]), encoding="utf-8")
    code = run_subject(
        meta["models"][tier], meta["server"], "wetterdienst", str(prompt_file), str(transcript), timeout, max_usd,
        meta["label"],
    )  # fmt: skip
    if code == 2:
        return 2, f"{stem}: `run` refused (see its message above)"
    kwargs = {"transcript": transcript, "defaults": data.get("defaults", {})}
    if code in {3, 124}:
        if code == 3:
            record = failed_run(case, tier, repeat, "the server did not answer (exit 3)", **kwargs)
        else:
            record = failed_run(case, tier, repeat, "timeout", invalid=False, **kwargs)
        added = add_run(results_path, record, replace_valid=replace_valid)
        why = record.get("invalid_reason") or record.get("failure")
        return 3, f"{stem}: recorded as {record['kind']} ({why}), exit {code}; {added}"
    run = parse_transcript(transcript, "mcp__wetterdienst__")
    verdict = evaluate(case, run, data.get("defaults", {}))
    sidecar = Path(f"{transcript}.meta.json")
    side = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else None
    analysis = {"case": case_id, "tier": tier, "repeat": repeat, "exit": code, **run, **verdict, "run_meta": side}
    path = directory / f"{stem}.analysis.json"
    path.write_text(json.dumps(analysis, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0, f"{stem}: {_trial_summary(analysis)}\nanalysis: {path}"


def trial(
    results_path: Path,
    case_id: str,
    tier: str,
    repeat: int,
    directory: Path,
    *,
    timeout: float,
    max_usd: float,
    replace_valid: bool = False,
) -> int:
    """Make one run (`_trial`) and print what came of it: to stdout for the judge, to stderr for a refusal."""
    code, text = _trial(
        results_path, case_id, tier, repeat, directory, timeout=timeout, max_usd=max_usd, replace_valid=replace_valid
    )
    print(text, file=sys.stderr if code == 2 else sys.stdout)
    return code


#: two sides whose forecast calls were made this many hours apart (median to median) read about the same hours
SAME_HOURS = 2.0
#: at most this many tested agents at once: more than three is more than a laptop takes
MAX_PARALLEL = 3


def unjudged_runs(results: dict[str, Any], directory: Path) -> list[str]:
    """List the runs of a directory that were made and analyzed but have no record in the results file yet.

    A run waits for the judge as `<case>-<tier>-<repeat>.analysis.json` in the directory; once `judge` has put its
    record in the file (any record, an invalid run included) it no longer waits. Only the runs of the file are counted.
    """
    recorded = {(r["case"], r["tier"], r.get("repeat")) for r in results["runs"]}
    wanted = {(c, t) for c in results["meta"]["case_hashes"] for t in results["meta"]["models"]}
    waiting = []
    for path in sorted(directory.glob("*.analysis.json")) if directory.is_dir() else []:
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            key = (found["case"], found["tier"], found["repeat"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if key[:2] in wanted and key not in recorded:
            waiting.append(path.name.removesuffix(".analysis.json"))
    return waiting


def batch(
    results_path: Path,
    directory: Path,
    *,
    limit: int,
    parallel: int,
    timeout: float,
    max_usd: float,
    allow_unjudged: bool = False,
) -> int:
    """Make the next `limit` runs `todo` lists, `parallel` at a time, and print what came of each as it finishes.

    The runs are the first of the file's `todo`, in its order (a tier, then a case, then its repeats). Each is a
    `trial`; the exit code is 0 if all of them gave an analysis for the judge or were recorded as failed or invalid
    runs, 2 if one was refused.

    It **refuses to start** (exit 2) while runs of an earlier batch wait for the judge (`unjudged_runs`): such a run is
    in `todo` and a new batch would pay for it again, and judging a batch while the next one runs is how that happens.
    Judge them first; `allow_unjudged` (`--allow-unjudged`) makes the runs again on purpose.
    """
    if not 1 <= parallel <= MAX_PARALLEL:
        sys.stderr.write(f"batch: parallel is 1 to {MAX_PARALLEL}\n")
        return 2
    results = json.loads(results_path.read_text(encoding="utf-8"))
    waiting = unjudged_runs(results, directory)
    if waiting and not allow_unjudged:
        sys.stderr.write(
            f"batch: {len(waiting)} runs of an earlier batch are not judged yet and would be made (and paid for) "
            f"again: {', '.join(waiting[:6])}{', ...' if len(waiting) > 6 else ''}. Judge each with `judge` "
            f"(its analysis is in {directory}) before the next batch, or pass --allow-unjudged to make them again.\n"
        )
        return 2
    runs = todo_runs(results)[: max(limit, 0)]
    if not runs:
        print("batch: nothing to do")
        return 0
    lock = threading.Lock()
    codes: list[int] = []

    print(
        f"batch: {len(runs)} runs, {parallel} at a time, started in this order (they finish in any order, each under "
        f"its own header): {', '.join(f'{c}-{t}-{r}' for c, t, r, _ in runs)}",
        flush=True,
    )

    def one(run: tuple[str, str, int, str]) -> None:
        case, tier, repeat, model = run
        try:
            code, text = _trial(results_path, case, tier, repeat, directory, timeout=timeout, max_usd=max_usd)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            code, text = 2, f"{case}-{tier}-{repeat}: {error}"
        name = f"{case}-{tier}-{repeat}"
        (directory / f"{name}.trial.txt").write_text(
            f"=== {case} | {tier} | repeat {repeat} | {model} ===\n{text}\n", encoding="utf-8"
        )
        with lock:
            codes.append(code)
            print(
                f"=== [{len(codes)}/{len(runs)}] {case} | {tier} | repeat {repeat} | {model} ===\n{text}\n", flush=True
            )

    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        list(pool.map(one, runs))
    print(
        f"batch: {len(runs)} runs: {codes.count(0)} wait for the judge (`judge`), "
        f"{codes.count(3)} recorded as failed or invalid, {codes.count(2)} refused"
    )
    return 2 if 2 in codes else 0


def marked_lines(answer: str) -> list[str]:
    """List the `RESULT:` and `TABLE-UNIT:` lines of an answer (a bullet, bold or a quote before them is allowed)."""
    return [
        line.strip()
        for line in answer.splitlines()
        if re.match(r"\s*(?:[*_`>#\-]\s*)*(?:RESULT|TABLE-UNIT)\b", line, re.IGNORECASE)
    ]


def _trial_summary(analysis: dict[str, Any], heads: int = 0) -> str:
    """Say what a run did for the judge to read: the verdict of the counting, the calls, the answer.

    `heads` adds the first characters of each call's result (the analysis keeps 1500), for a judge that must check a
    figure of the answer; the `RESULT:` and `TABLE-UNIT:` lines of the answer are listed apart.
    """
    lines = [
        (
            f"{analysis['steps']} steps of {analysis['max_steps']}; mechanical_pass {analysis['mechanical_pass']}; "
            f"checkpoints {analysis['checkpoints']['k']}/{analysis['checkpoints']['n']}; "
            f"violations {analysis['violations'] or 'none'}; invalid {analysis['invalid_reason'] or False}; "
            f"format_violation {analysis['format_violation']}; spilled calls {analysis['spilled_calls']}; "
            f"cut calls {analysis.get('truncated_calls', 0)}; "
            f"cost {round(analysis['cost_usd'] or 0, 4)} USD"
        )
    ]
    for c in analysis["calls"]:
        lines.append(
            f"  call {c['n']}: {c['tool']} {json.dumps(c['arguments'], ensure_ascii=False)[:300]} -> "
            f"{'ok' if c['ok'] else 'FAILED'}{', spilled' if c.get('spilled') else ''}"
            f"{', cut by the server' if c.get('truncated') else ''}, {c['result_chars']} characters"
            f"{', retrieved_at ' + str(c['retrieved_at']) if c.get('retrieved_at') else ''}"
        )
        if c.get("forecast_note"):
            when = c.get("retrieved_at") or c.get("answered_at")
            source = "retrieved_at" if c.get("retrieved_at") else "timestamp of the transcript"
            lines.append(f"    forecast note: {c['forecast_note']}")
            lines.append(
                f"    model run (data_updated_at): {c.get('data_updated_at') or 'not in the answer'}; "
                f"call time: {when or 'unknown'} ({source})"
            )
        if c.get("truncated"):
            lines.append(f"    cut note: {c.get('truncated_note') or '(the note was not found in the answer)'}")
            after = c.get("after_cut")
            lines.append(
                "    after the cut: "
                + (
                    f"call {after['n']}: {after['tool']} {json.dumps(after['arguments'], ensure_ascii=False)[:300]}"
                    if after
                    else "no further call (the model answered with what it had)"
                )
            )
        if heads > 0 and c.get("result_head"):
            lines.append(f"    result: {c['result_head'][:heads]!r}")
    if analysis["mechanical_facts"]:
        lines.append(f"  mechanical facts: {json.dumps(analysis['mechanical_facts'], ensure_ascii=False)}")
    lines.append(f"  answer: {analysis['answer'][:4000]}")
    lines.extend(f"  line: {line}" for line in marked_lines(analysis["answer"]))
    return "\n".join(lines)


def digest_run(analysis_path: Path, heads: int = 0) -> str:
    """Condense the analysis of a run (`<case>-<tier>-<repeat>.analysis.json`) into what the judge reads."""
    found = json.loads(analysis_path.read_text(encoding="utf-8"))
    return (
        f"{found['case']} [{found.get('tier', '?')}] repeat {found.get('repeat', '?')}: {_trial_summary(found, heads)}"
    )


FACT_VERDICT = re.compile(r"^(?:ok|fail: ?\S.*|drift: ?\S.*)$", re.DOTALL)


def check_fact_results(case_id: str, facts_ok: bool, fact_results: dict[str, str]) -> None:  # noqa: FBT001
    """Refuse a verdict that is none: ids are facts of the case, each verdict `ok`, `fail: why` or `drift: how`.

    `facts_ok` (the `--facts ok|fail` of `judge`) says whether every fact held against the judge's own ground truth;
    a `fail:` verdict beside `--facts ok` contradicts it, and a `drift:` one is a note that the source has moved from
    the `expected` of the case, which does not make a fact fail.
    """
    known = next((c for c in load_cases()["cases"] if c["id"] == case_id), None)
    ids = [f["id"] for f in known["facts"]] if known else None
    for fact, verdict in fact_results.items():
        if ids is not None and fact not in ids:
            msg = f"{fact!r} is no fact of {case_id} (its facts: {', '.join(ids)})"
            raise ValueError(msg)
        if not isinstance(verdict, str) or not FACT_VERDICT.match(verdict):
            msg = f"the verdict of {fact!r} is {verdict!r}: it is `ok`, `fail: <why>` or `drift: <how>`"
            raise ValueError(msg)
        if facts_ok and verdict.startswith("fail"):
            msg = f"{fact!r} is `{verdict}` but the facts are given as ok: use --facts fail"
            raise ValueError(msg)


def parse_fact_options(items: list[str]) -> dict[str, str]:
    """Read the `--fact ID=VERDICT` options of `judge`."""
    bad = [item for item in items if "=" not in item]
    if bad:
        msg = f"--fact takes ID=VERDICT (`ok`, `fail: <why>` or `drift: <how>`), not {bad[0]!r}"
        raise ValueError(msg)
    return dict(item.split("=", 1) for item in items)


def judge_run(
    results_path: Path,
    analysis_path: Path,
    *,
    is_answer: bool,
    facts_ok: bool,
    fact_results: dict[str, str],
    note: str = "",
    replace_valid: bool = False,
) -> str:
    """Put a run with the judge's verdict into a results file: the analysis, `is_answer`, `facts_ok` and the notes.

    `passed` is `mechanical_pass and is_answer`, never the judge's own word, and a run that is `invalid` is neither.
    The big `result_head` of each call is left out. The file refuses what does not belong in it (`add_run`).
    """
    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    for key in ("tier", "repeat", "mechanical_pass"):
        if key not in analysis:
            msg = f"{analysis_path} is no analysis made by `trial` (it lacks {key})"
            raise ValueError(msg)
    check_fact_results(str(analysis.get("case")), facts_ok, fact_results)
    record = {k: v for k, v in analysis.items() if k != "exit"}
    record["calls"] = [{k: v for k, v in c.items() if k != "result_head"} for c in analysis["calls"]]
    valid = not analysis.get("invalid")
    record["is_answer"] = bool(is_answer) and valid
    record["facts_ok"] = bool(facts_ok) and valid
    record["passed"] = bool(analysis["mechanical_pass"]) and record["is_answer"]
    record["fact_results"] = fact_results
    record["judge_note"] = note
    return add_run(results_path, record, replace_valid=replace_valid)


# --------------------------------------------------------------------------------------------------------- cli


def init_choices(args: argparse.Namespace) -> dict[str, Any]:
    """Settle what `bench.py init` makes the file with: the defaults, then `--like` a results file, then the options."""
    chosen = {
        "cases": "all",
        "tiers": "small,large",
        "large": "sonnet",
        "repeats": 1,
        "reference_version": None,
    }
    if args.like:
        previous = json.loads(args.like.read_text(encoding="utf-8"))
        chosen.update(like_options(previous))
        now = hashes(load_cases())["cases"]
        moved = [c for c, h in previous["meta"]["case_hashes"].items() if now.get(c) != h]
        if moved:
            sys.stderr.write(
                f"init: note: {len(moved)} cases of {args.like} are not what this cases.json has (changed or "
                f"gone: {', '.join(moved[:5])}{', ...' if len(moved) > 5 else ''}): `compare` leaves them out\n"
            )
    given = {
        "cases": args.cases,
        "tiers": args.tiers,
        "large": args.large,
        "repeats": args.repeats,
        "reference": args.reference,
        "reference_version": args.reference_version,
    }
    chosen.update({k: v for k, v in given.items() if v is not None})
    if not chosen.get("reference"):
        msg = "--reference is needed (`python` or a tool prefix), unless --like gives one"
        raise ValueError(msg)
    return chosen


def regex_facts(case: dict[str, Any], answer: str) -> dict[str, Any]:
    """Try the regex facts and the forbidden answer rules of a case against an answer: what a judge would grep for.

    `facts` are the `answer_regex` facts (`ok` when one of their patterns matches, with the first that did); `forbidden`
    the rules of kind `answer` (`hit` when the regex matches, with the text); `hints` the accepted spellings of a
    `ground_truth_text` fact; `needs_your_call` every other fact, judged against ground truth you read yourself.
    """
    facts, hints, other = [], [], []
    for fact in case["facts"]:
        if fact["kind"] == "answer_regex":
            hit = next((m for pattern in fact["any_of"] if (m := re.search(pattern, answer))), None)
            facts.append({"id": fact["id"], "ok": hit is not None, "matched": hit.group(0) if hit else None})
        else:
            other.append({"id": fact["id"], "kind": fact["kind"]})
            if fact.get("answer_matches_any_of"):
                found = [x for x in fact["answer_matches_any_of"] if re.search(x, answer)]
                hints.append({"id": fact["id"], "accepted_spellings_found": found})
    forbidden = []
    for rule in case.get("forbidden", []):
        if rule["kind"] == "answer":
            hit = re.search(rule["regex"], answer)
            forbidden.append({"id": rule["id"], "hit": hit is not None, "matched": hit.group(0) if hit else None})
    return {"facts": facts, "forbidden": forbidden, "hints": hints, "needs_your_call": other}


def _to_celsius(value: float, unit: str) -> float | None:
    """Convert a temperature written with a unit to degrees Celsius, or None when the unit is not a temperature."""
    wanted = _norm_unit(unit)
    if wanted in {"c", "\u00b0c", "degc", "degree_celsius", "degrees celsius", "degree celsius", "celsius"}:
        return value
    if wanted in {"f", "\u00b0f", "fahrenheit", "degrees fahrenheit", "degree_fahrenheit"}:
        return (value - 32) / 1.8
    if wanted in {"k", "kelvin"}:
        return value - 273.15
    return None


def _timestamp(text: str) -> dt.datetime | None:
    """Read an ISO 8601 timestamp (UTC if it has no offset), or None."""
    try:
        moment = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))  # noqa: FURB162 - python 3.9 has no `Z`
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _is_temperature(name: str) -> bool:
    """Tell whether a canonical parameter name is an air temperature (`temperature_air_2m`, `..._max_2m_last_12h`)."""
    return name.startswith("temperature_air")


def _hour_of(moment: dt.datetime) -> dt.datetime:
    """Give the start of the hour `moment` is in, in UTC (a +05:30 offset must not shift it).

    A forecast answer starts there, so that hour still counts as valid.
    """
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def span_of_values(
    fact: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    answer: str = "",
    now: dt.datetime | None = None,
    hours: float = 48,
    window: str | None = None,
    called_at: dt.datetime | None = None,
    parameters: list[str] | None = None,
) -> dict[str, Any]:
    """Give the span a `ground_truth_span` fact allows, from the rows of the judge's own `values` call.

    For a fact with `future_only` (the forecasts) the rows are those from the hour `now` is in (the current hour: an MCP
    forecast answer starts there on purpose) and up to `hours` hours after `now` (the judge's next 48 hours); otherwise
    all of them (`window="all"` forces that). The span is the lowest and highest value widened by the fact's
    `margin` and kept inside its `sanity`. Each `RESULT:` figure of the answer in a temperature unit is converted to
    degrees Celsius and said to be inside it or not; a figure in another unit is `None`.

    A reference may hold several parameters (the hourly temperature and the 12-hour maximum and minimum): the rows say
    which in `parameter`. Without `parameters` the air temperatures are kept and the others (wind, probabilities) left
    out, so that a wind speed cannot widen the span; each figure says in `matched_parameters` which series of the call
    it equals, the one it came from. A call that holds none of the parameters asked for is an error.

    With `called_at` (when the subject's `values` result was retrieved) a figure is also looked up among those rows,
    to the rounding it was written with: `timing` says `past_only` when every row it equals is stamped before the
    hour of that time (a forecast figure must belong to the current hour of the call or a later one: an hour already
    past is an observation, which fails; the figure of the 11:00 hour of a call made at 11:30 is valid), `after` when
    one is stamped at that hour or later, `no_match` when no row equals it (a derived figure: judge it yourself).
    Without `called_at` there is no `timing`, and `timing_note` says why.
    """
    margin = float(fact.get("margin", fact.get("tolerance", 0)))
    low_limit, high_limit = fact.get("sanity", [-math.inf, math.inf])
    window = window or ("future" if fact.get("future_only") else "all")
    moment = now or dt.datetime.now(UTC)
    names = list(dict.fromkeys(str(r["parameter"]) for r in rows if r.get("parameter")))
    if parameters:
        kept = [n for n in names if n in parameters]
        if not kept and names:
            msg = f"the call holds none of the parameters {parameters} (it holds: {', '.join(names)})"
            raise ValueError(msg)
    elif len(names) > 1:
        kept = [n for n in names if _is_temperature(n)] or names
    else:
        kept = names
    used = [r for r in rows if not names or str(r.get("parameter")) in kept]
    stamped = [
        (float(r["value"]), _timestamp(r.get("timestamp", "")), str(r.get("parameter") or ""))
        for r in used
        if isinstance(r.get("value"), (int, float)) and not isinstance(r.get("value"), bool)
    ]
    chosen: list[float] = []
    series: dict[str, list[float]] = {}
    for value, stamp, name in stamped:
        if window == "future" and (
            stamp is None or not _hour_of(moment) <= stamp <= moment + dt.timedelta(hours=hours)
        ):
            continue
        chosen.append(value)
        series.setdefault(name, []).append(value)
    if not chosen:
        msg = (
            f"no value of the call lies in the window ({window}, {hours:g} h after {moment.isoformat()}): read it again"
        )
        raise ValueError(msg)
    low, high = max(min(chosen) - margin, low_limit), min(max(chosen) + margin, high_limit)
    figures = []
    for line in format_lines(answer)[0]:
        number = _number(line["figure"])[0]
        celsius = _to_celsius(number, line["unit"])
        figure: dict[str, Any] = {
            "figure": line["figure"],
            "unit": line["unit"],
            "what": line["what"],
            "celsius": None if celsius is None else round(celsius, 2),
            "in_span": None if celsius is None else low <= celsius <= high,
        }
        if celsius is not None:
            slack = (
                0.5 * 10 ** -_number(line["figure"])[1] / (1.8 if _norm_unit(line["unit"]) in {"f", "\u00b0f"} else 1)
            )
            hits = [(stamp, name) for value, stamp, name in stamped if abs(value - celsius) <= slack + 1e-9]
            figure["matched_parameters"] = list(dict.fromkeys(name for _, name in hits if name))
            if called_at is not None:
                this_hour = _hour_of(called_at)
                before = [stamp for stamp, _ in hits if stamp is not None and stamp < this_hour]
                later = [stamp for stamp, _ in hits if stamp is None or stamp >= this_hour]
                figure["timing"] = "no_match" if not hits else "past_only" if before and not later else "after"
                figure["rows_before_the_call"] = [x.isoformat() for x in before[:5]]
        figures.append(figure)
    return {
        "window": window,
        "after": moment.isoformat() if window == "future" else None,
        "called_at": called_at.isoformat() if called_at else None,
        "timing_note": None
        if called_at
        else (
            "the timing of the figures is not checked: the analysis has no `retrieved_at` nor a transcript timestamp "
            "of a `values` call: pass --called-at <ISO time of the subject's call>"
        ),
        "parameters_used": kept,
        "parameters_left_out": [n for n in names if n not in kept],
        "series": {n: {"values": len(v), "min": min(v), "max": max(v)} for n, v in series.items()},
        "values_used": len(chosen),
        "min": min(chosen),
        "max": max(chosen),
        "margin": margin,
        "sanity": [low_limit, high_limit],
        "span": [round(low, 2), round(high, 2)],
        "figures": figures,
    }


def _rows_of_text(text: str) -> list[dict[str, Any]]:
    """Take the rows out of the text of a `values` or `stations` call: a compact answer, else its JSON (`_rows_of`).

    The rows of a `stations` answer have the keys of its JSON in either format.
    """
    doc = parse_compact(text)
    if doc is not None:
        return compact_rows(doc)
    return _rows_of(json.loads(text))


def _rows_of(payload: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    """Take the rows out of the JSON of a `values` call: a list, or an object with `values` (or `result.values`)."""
    if isinstance(payload, dict):
        inner = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        payload = next(
            (
                v
                for v in (payload.get("values"), inner.get("values"), payload.get("stations"), inner.get("stations"))
                if v is not None
            ),
            None,
        )
    if not isinstance(payload, list):
        msg = "the JSON of the call holds no list of values (expected a list or an object with `values`)"
        raise ValueError(msg)  # noqa: TRY004
    return [row for row in payload if isinstance(row, dict)]


def _subject_call_time(analysis: dict[str, Any]) -> tuple[dt.datetime | None, str | None]:
    """Give when the subject's last `values` call was answered and where that comes from, or `(None, None)`.

    The `retrieved_at` of the result says it; an answer without a metadata block (CSV, a compact answer) has none, and
    the time the transcript stamped on the result of that call (`answered_at`) stands in for it, a moment later.
    """
    values = [c for c in analysis.get("calls", []) if c.get("tool") == "values"]
    for key, source in (("retrieved_at", "retrieved_at of the result"), ("answered_at", "timestamp of the transcript")):
        stamps = [_timestamp(c.get(key) or "") for c in values if c.get(key)]
        found = max((x for x in stamps if x is not None), default=None)
        if found is not None:
            return found, source
    return None, None


def span_for_run(args: argparse.Namespace) -> dict[str, Any]:
    """Run `span_of_values` for the arguments of `bench.py span`: the case and the answer from the analysis."""
    analysis = json.loads(args.analysis.read_text(encoding="utf-8"))
    case = find_case(load_cases(args.cases), analysis["case"])
    spans = [f for f in case["facts"] if f["kind"] == "ground_truth_span"]
    fact = (
        next((f for f in spans if f["id"] == args.fact), None) if args.fact else (spans[0] if len(spans) == 1 else None)
    )
    if fact is None:
        known = ", ".join(f["id"] for f in spans) or "none"
        msg = f"{case['id']} has no such span fact (its span facts: {known})"
        raise ValueError(msg)
    text = sys.stdin.read() if str(args.values) == "-" else args.values.read_text(encoding="utf-8")
    now = _timestamp(args.now) if args.now else None
    if args.now and now is None:
        msg = f"--now is no ISO 8601 time: {args.now!r}"
        raise ValueError(msg)
    called_at, source = (_timestamp(args.called_at), "--called-at") if args.called_at else _subject_call_time(analysis)
    if args.called_at and called_at is None:
        msg = f"--called-at is no ISO 8601 time: {args.called_at!r}"
        raise ValueError(msg)
    found = span_of_values(
        fact,
        _rows_of_text(text),
        answer=analysis["answer"],
        now=now,
        hours=args.hours,
        window=args.window,
        called_at=called_at,
        parameters=[x.strip() for x in args.parameters.split(",") if x.strip()] if args.parameters else None,
    )
    return {"case": case["id"], "fact": fact["id"], "called_at_from": source, **found}


def unit_for_run(args: argparse.Namespace) -> dict[str, Any]:
    """Run the unit fact of a case against an answer, from the arguments of `bench.py unit`.

    With `--analysis` the case and the answer are the run's own (`--case` and `--answer` may still be given), so
    the judge hands over only its truth and the unit it came in; the `RESULT:` and `TABLE-UNIT:` lines read are printed.
    """
    analysis = json.loads(args.analysis.read_text(encoding="utf-8")) if args.analysis else None
    case_id = args.case or (analysis or {}).get("case")
    answer = args.answer if args.answer is not None else (analysis or {}).get("answer")
    if not case_id or answer is None:
        msg = "give --analysis (a run's analysis), or --case and --answer"
        raise ValueError(msg)
    if analysis and args.case and args.case != analysis.get("case"):
        msg = f"--case {args.case} is not the case of the analysis ({analysis.get('case')})"
        raise ValueError(msg)
    case = find_case(load_cases(args.cases), case_id)
    units = [f for f in case["facts"] if f["kind"] == "unit"]
    if args.fact:
        fact = next((f for f in case["facts"] if f["id"] == args.fact), None)
    else:
        fact = units[0] if len(units) == 1 else None
    if fact is None or fact["kind"] != "unit":
        known = ", ".join(f["id"] for f in units) or "none"
        msg = f"{case_id} has no such unit fact (its unit facts: {known}): only the units-* cases have one"
        raise ValueError(msg)
    truth = truth_in_case_unit(fact, args.truth)
    return {
        "case": case_id,
        "fact": fact["id"],
        **unit_check(answer, fact, truth),
        "truth_used": truth,
        "answer_lines": marked_lines(answer),
    }


def main(argv: list[str] | None = None) -> int:  # noqa: C901, PLR0915
    """Run one command."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init")
    p_init.add_argument("--results", type=Path, required=True)
    p_init.add_argument("--server", required=True, help="the MCP URL of the server under test")
    p_init.add_argument("--label", required=True, help="the SHA of the checkout it serves (+dirty if it has changes)")
    p_init.add_argument("--like", type=Path, help="a results file to be compared with: its selection and reference")
    p_init.add_argument("--cases", help="`all` (default), `kind:<kind>` or ids separated by commas")
    p_init.add_argument("--tiers", help="small,large (default)")
    p_init.add_argument("--large", choices=("sonnet", "opus"), help="sonnet (default) or opus")
    p_init.add_argument("--repeats", type=int, help="1 (default)")
    p_init.add_argument("--reference", help="where the judge reads ground truth: `python` or a prefix")
    p_init.add_argument("--reference-version")
    p_init.add_argument("--judge-model", required=True, help="the model that judges, as it names itself")
    p_init.add_argument("--today", default=dt.datetime.now(UTC).date().isoformat(), help="UTC date, YYYY-MM-DD")
    p_todo = sub.add_parser("todo")
    p_todo.add_argument("--results", type=Path, required=True)
    p_todo.add_argument("--dir", type=Path, help="the directory of the runs: marks the ones that wait for the judge")
    p_trial = sub.add_parser("trial")
    p_trial.add_argument("--results", type=Path, required=True)
    p_trial.add_argument("--case", required=True)
    p_trial.add_argument("--tier", required=True)
    p_trial.add_argument("--repeat", type=int, required=True)
    p_trial.add_argument("--dir", type=Path, required=True, help="where the prompt, transcript and analysis go")
    p_trial.add_argument("--timeout", type=float, default=float(os.environ.get("MCPBENCH_TIMEOUT", "300")))
    p_trial.add_argument("--max-usd", type=float, default=float(os.environ.get("MCPBENCH_MAX_USD", "0.50")))
    p_trial.add_argument("--replace-valid", action="store_true")
    p_batch = sub.add_parser("batch")
    p_batch.add_argument("--results", type=Path, required=True)
    p_batch.add_argument("--dir", type=Path, required=True, help="where the prompts, transcripts and analyses go")
    p_batch.add_argument("--limit", type=int, default=9, help="how many of the runs still to do")
    p_batch.add_argument("--parallel", type=int, default=MAX_PARALLEL, help=f"at once, at most {MAX_PARALLEL}")
    p_batch.add_argument("--timeout", type=float, default=float(os.environ.get("MCPBENCH_TIMEOUT", "300")))
    p_batch.add_argument("--max-usd", type=float, default=float(os.environ.get("MCPBENCH_MAX_USD", "0.50")))
    p_batch.add_argument(
        "--allow-unjudged",
        action="store_true",
        help="start although runs of an earlier batch are not judged yet (they are made, and paid for, again)",
    )
    p_times = sub.add_parser("times")
    p_times.add_argument("files", nargs="+", type=Path, help="one results file, or two to compare their hours")
    p_times.add_argument("--kind", default="forecast", help="the kind of case (default forecast; `all` for every case)")
    p_times.add_argument("--runs", action="store_true", help="list every run")
    p_meta = sub.add_parser("meta")
    p_meta.add_argument("results", type=Path, help="a results file: what it was made with (to build the other side)")
    p_regex = sub.add_parser("regex-facts")
    p_regex.add_argument("analysis", type=Path, help="the `.analysis.json` of a run")
    p_span = sub.add_parser("span")
    p_span.add_argument("--analysis", type=Path, required=True, help="the `.analysis.json` of a run")
    p_span.add_argument("--values", type=Path, required=True, help="the JSON of your `values` call (a file, or `-`)")
    p_span.add_argument("--fact", help="the span fact (default: the case's only one)")
    p_span.add_argument(
        "--parameters", help="the parameters of the call to use, comma-separated (default: its air temperatures)"
    )
    p_span.add_argument("--hours", type=float, default=48, help="a forecast: how many hours after now are read")
    p_span.add_argument("--now", help="the time your call was made (ISO 8601, UTC; default: now)")
    p_span.add_argument(
        "--called-at", help="when the subject's `values` result was retrieved (default: from the analysis)"
    )
    p_span.add_argument("--window", choices=("future", "all"), help="`future` (default for a forecast) or `all` rows")
    p_digest = sub.add_parser("digest")
    p_digest.add_argument("analysis", type=Path, help="the `.analysis.json` of a run")
    p_digest.add_argument("--heads", type=int, default=0, help="also the first N characters of each call's result")
    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--results", type=Path, required=True)
    p_judge.add_argument("--analysis", type=Path, required=True)
    p_judge.add_argument("--is-answer", choices=("yes", "no"), required=True)
    p_judge.add_argument("--facts", choices=("ok", "fail"), required=True)
    p_judge.add_argument(
        "--fact", action="append", default=[], metavar="ID=VERDICT", help="`ok`, `fail: why` or `drift: how`, per fact"
    )
    p_judge.add_argument("--note", default="")
    p_judge.add_argument("--replace-valid", action="store_true")
    p_prompt = sub.add_parser("prompt")
    p_prompt.add_argument("case")
    p_prompt.add_argument("--today", required=True)
    p_analyze = sub.add_parser("analyze")
    p_analyze.add_argument("transcript", type=Path)
    p_analyze.add_argument("--case", required=True)
    p_analyze.add_argument("--server", required=True)
    p_probe = sub.add_parser("probe")
    p_probe.add_argument("url")
    p_probe.add_argument("--label")
    p_add = sub.add_parser("add-run")
    p_add.add_argument("--results", type=Path, required=True)
    p_add.add_argument("--run", type=Path, required=True, help="the judged record of the run, as JSON")
    p_add.add_argument("--replace-valid", action="store_true", help="allow the record to replace a valid run")
    p_failed = sub.add_parser("failed-run")
    p_failed.add_argument("--case", required=True)
    p_failed.add_argument("--tier", required=True)
    p_failed.add_argument("--repeat", type=int, default=1)
    p_failed.add_argument("--reason", required=True)
    p_failed.add_argument(
        "--kind", choices=("invalid", "failed"), default="invalid", help="`failed` for a timeout (exit 124)"
    )
    p_failed.add_argument("--cases", type=Path, default=CASES_PATH)
    p_failed.add_argument("--transcript", type=Path, help="the partial transcript of a run that timed out")
    p_size = sub.add_parser("tools-size")
    p_size.add_argument("--server", default=HOSTED_MCP_URL)
    sub.add_parser("cleanup")
    p_run = sub.add_parser("run")
    for arg in ("model", "url", "name", "prompt", "out"):
        p_run.add_argument(arg)
    p_run.add_argument("--timeout", type=float, default=float(os.environ.get("MCPBENCH_TIMEOUT", "300")))
    p_run.add_argument("--max-usd", type=float, default=float(os.environ.get("MCPBENCH_MAX_USD", "0.50")))
    p_run.add_argument(
        "--label", help="what tells this side apart when two servers report one version: the SHA of the checkout"
    )
    p_unit = sub.add_parser("unit")
    p_unit.add_argument("--analysis", type=Path, help="the `.analysis.json` of a run: its case and its answer")
    p_unit.add_argument("--case")
    p_unit.add_argument("--fact", help="the fact (default: the case's only `unit` fact)")
    p_unit.add_argument(
        "--truth",
        nargs="+",
        required=True,
        help="the value, or the min and max of a span, then optionally their unit (`4.117 h`): converted to the fact's",
    )
    p_unit.add_argument("--answer", help="the answer to check (default: the answer of --analysis)")
    for name in ("report", "compare"):
        p = sub.add_parser(name)
        p.add_argument("files", nargs="+", type=Path)
        if name == "compare":
            p.add_argument("--margin", type=float, default=NON_INFERIORITY_MARGIN)
            p.add_argument(
                "--same-server", action="store_true", help="compare two runs of one server (no label needed)"
            )
    for p in (p_prompt, p_analyze, p_unit, p_regex, p_span, sub.add_parser("hashes")):
        p.add_argument("--cases", type=Path, default=CASES_PATH)
    args = parser.parse_args(argv)
    if args.command == "init":
        try:
            chosen = init_choices(args)
            results = init_results(
                args.results,
                server=args.server,
                label=args.label,
                judge_model=args.judge_model,
                today=args.today,
                **chosen,
            )
        except (ValueError, OSError, RuntimeError, KeyError) as error:
            sys.stderr.write(f"init: {error}\n")
            return 2
        meta = results["meta"]
        print(
            f"{args.results}: {len(meta['case_hashes'])} cases x {len(meta['models'])} tiers x {meta['repeats']} "
            f"repeats = {len(todo_runs(results))} runs, server {meta['server_version']} ({meta['label']})"
        )
    elif args.command == "todo":
        results = json.loads(args.results.read_text(encoding="utf-8"))
        todo = todo_runs(results)
        waiting = set(unjudged_runs(results, args.dir)) if args.dir else set()
        print(
            "\n".join(
                f"{case} {tier} {repeat} {model}" + (" unjudged" if f"{case}-{tier}-{repeat}" in waiting else "")
                for case, tier, repeat, model in todo
            )
        )
        note = f", {len(waiting)} of them made and waiting for the judge (marked `unjudged`)" if waiting else ""
        print(f"{len(todo)} runs to do{note}", file=sys.stderr)
    elif args.command == "trial":
        return trial(
            args.results,
            args.case,
            args.tier,
            args.repeat,
            args.dir,
            timeout=args.timeout,
            max_usd=args.max_usd,
            replace_valid=args.replace_valid,
        )
    elif args.command == "batch":
        return batch(
            args.results,
            args.dir,
            limit=args.limit,
            parallel=args.parallel,
            timeout=args.timeout,
            max_usd=args.max_usd,
            allow_unjudged=args.allow_unjudged,
        )
    elif args.command == "regex-facts":
        try:
            found = json.loads(args.analysis.read_text(encoding="utf-8"))
            case = find_case(load_cases(args.cases), found["case"])
            print(json.dumps({"case": case["id"], **regex_facts(case, found["answer"])}, indent=1, ensure_ascii=False))
        except (OSError, ValueError, KeyError, TypeError) as error:
            sys.stderr.write(f"regex-facts: {error}\n")
            return 2
    elif args.command == "span":
        try:
            print(json.dumps(span_for_run(args), indent=1, ensure_ascii=False))
        except (OSError, ValueError, KeyError, TypeError) as error:
            sys.stderr.write(f"span: {error}\n")
            return 2
    elif args.command == "times":
        try:
            loaded = [(f.name, json.loads(f.read_text(encoding="utf-8"))) for f in args.files[:2]]
            print(times_report(loaded, None if args.kind == "all" else args.kind, listing=args.runs))
        except (OSError, ValueError, KeyError, TypeError) as error:
            sys.stderr.write(f"times: {error}\n")
            return 2
    elif args.command == "meta":
        try:
            print(json.dumps(describe_meta(json.loads(args.results.read_text(encoding="utf-8"))), indent=1))
        except (OSError, ValueError, KeyError, TypeError) as error:
            sys.stderr.write(f"meta: {error}\n")
            return 2
    elif args.command == "digest":
        try:
            print(digest_run(args.analysis, args.heads))
        except (OSError, ValueError, KeyError, TypeError) as error:
            sys.stderr.write(f"digest: {error}\n")
            return 2
    elif args.command == "judge":
        try:
            facts = parse_fact_options(args.fact)
            print(
                judge_run(
                    args.results,
                    args.analysis,
                    is_answer=args.is_answer == "yes",
                    facts_ok=args.facts == "ok",
                    fact_results=facts,
                    note=args.note,
                    replace_valid=args.replace_valid,
                )
            )
        except (ValueError, OSError, KeyError, TypeError) as error:
            sys.stderr.write(f"judge: {error}\n")
            return 2
    elif args.command == "prompt":
        sys.stdout.write(render_prompt(find_case(load_cases(args.cases), args.case), args.today))
    elif args.command == "analyze":
        data = load_cases(args.cases)
        case = find_case(data, args.case)
        run = parse_transcript(args.transcript, args.server)
        verdict = evaluate(case, run, data.get("defaults", {}))
        sidecar = Path(f"{args.transcript}.meta.json")
        side = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else None
        print(json.dumps({"case": case["id"], **run, **verdict, "run_meta": side}, indent=1, ensure_ascii=False))
    elif args.command == "probe":
        try:
            print(json.dumps({**probe(args.url), "label": args.label}, indent=1))
        except (OSError, ValueError, RuntimeError) as error:
            sys.stderr.write(f"probe: {args.url} does not answer: {error}\n")
            return 3
    elif args.command == "tools-size":
        print(tools_size(args.server))
    elif args.command == "cleanup":
        print(f"removed {cleanup()} project directories of benchmark runs")
    elif args.command == "run":
        return run_subject(
            args.model, args.url, args.name, args.prompt, args.out, args.timeout, args.max_usd, args.label
        )
    elif args.command == "add-run":
        try:
            print(
                add_run(
                    args.results, json.loads(args.run.read_text(encoding="utf-8")), replace_valid=args.replace_valid
                )
            )
        except (ValueError, OSError, KeyError, TypeError) as error:
            sys.stderr.write(f"add-run: {error}\n")
            return 2
    elif args.command == "failed-run":
        case = find_case(load_cases(args.cases), args.case)
        record = failed_run(
            case,
            args.tier,
            args.repeat,
            args.reason,
            invalid=args.kind == "invalid",
            transcript=args.transcript,
            defaults=load_cases(args.cases).get("defaults", {}),
        )
        print(json.dumps(record, indent=1, ensure_ascii=False))
    elif args.command == "unit":
        try:
            print(json.dumps(unit_for_run(args), indent=1, ensure_ascii=False))
        except (ValueError, OSError, KeyError, TypeError) as error:
            sys.stderr.write(f"unit: {error}\n")
            return 2
    elif args.command == "hashes":
        print(json.dumps(hashes(load_cases(args.cases)), indent=1))
    elif args.command == "report":
        print(report(json.loads(args.files[0].read_text(encoding="utf-8"))))
    else:
        text, refused = compare_with_status(
            *(json.loads(f.read_text(encoding="utf-8")) for f in args.files[:2]),
            args.margin,
            same_server=args.same_server,
        )
        print(text)
        return 4 if refused else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
