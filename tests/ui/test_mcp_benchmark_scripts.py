# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The counting half of the manual MCP benchmark (GH-3538): `benchmarks/mcp/scripts/bench.py`.

The orchestrating Claude judges what needs reading; this script counts everything else (steps, checkpoints,
violations, sizes, tokens, aggregates and the comparison of two runs), so that two runs are compared on the same
arithmetic. These tests feed it small transcripts and results, and call no model and no network.
"""

from __future__ import annotations

import http.server
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from collections.abc import Iterator

import pytest

from tests.provider.station_catalogue_stubs import STUBS
from tests.test_compact_stations import results as stub_results  # noqa: F401 - the stubs' stations results

BENCH_DIR = Path(__file__).parents[2] / "benchmarks" / "mcp"
SPEC = importlib.util.spec_from_file_location("mcp_benchmark_bench", BENCH_DIR / "scripts" / "bench.py")
assert SPEC is not None
assert SPEC.loader is not None
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)

PREFIX = "mcp__wetterdienst__"
DEFAULTS = {"alerts": {"granularity": "community"}, "values": {"shape": "long"}}


def _call(tool: str, arguments: dict[str, Any] | None = None, *, ok: bool = True) -> dict[str, Any]:
    """Build a logged call as `parse_transcript` yields it."""
    return {"n": 1, "tool": tool, "arguments": arguments or {}, "ok": ok}


@pytest.mark.parametrize(
    ("value", "rule", "expected"),
    [
        ("Kiel", "kiel", True),
        ("Kiel", "Hamburg", False),
        (["02564", "02961"], {"any_of": ["02961"]}, True),
        ("02564,02961", {"any_of": ["02961"]}, True),
        ("Frankfurt/Main", {"regex": "(?i)frankfurt"}, True),
        (["a", "b"], {"regex": "^b$"}, True),
        (35.7, {"between": [34.8, 36.5]}, True),
        ("35.7", {"between": [34.8, 36.5]}, True),
        (40.0, {"between": [34.8, 36.5]}, False),
        (None, {"between": [1, 2]}, False),
        (None, {"absent": True}, True),
        ("x", {"absent": True}, False),
        ("x", {"present": True}, True),
        ("2025-12-25/2025-12-27", {"on_date": "2025-12-26"}, True),
        ("2025-12-26", {"on_date": "2025-12-26"}, True),
        ("2025-12", {"on_date": "2025-12-26"}, True),
        ("2025", {"on_date": "2025-12-26"}, True),
        ("2025-12-27/2025-12-28", {"on_date": "2025-12-26"}, False),
        ("2025-12-26/2025-12-26T08:00:00Z", {"on_date": "2025-12-26"}, True),
        # ISO instants and intervals of instants: a window that reaches into the day, an instant on it
        ("2025-12-26T00:00:00Z/2025-12-26T23:59:59Z", {"on_date": "2025-12-26"}, True),
        ("2025-12-26T00:00:00Z", {"on_date": "2025-12-26"}, True),
        ("2025-12-26T23:59:59+00:00", {"on_date": "2025-12-26"}, True),
        ("2025-12-25T12:00:00Z/2025-12-26T12:00:00Z", {"on_date": "2025-12-26"}, True),
        ("2025-12-27T00:00:00Z", {"on_date": "2025-12-26"}, False),
        ("2025-12-25/2025-12-26T00:00:00Z", {"on_date": "2025-12-26"}, False),
        ("2025-12-25T00:00:00Z/2025-12-25T23:59:59Z", {"on_date": "2025-12-26"}, False),
        ("not a date", {"on_date": "2025-12-26"}, False),
        (True, True, True),
    ],
)
def test_a_rule_holds_or_not(value: Any, rule: Any, expected: bool) -> None:  # noqa: ANN401, FBT001
    """Literals, `any_of`, `regex`, `between`, `present`, `absent` and `on_date` decide as documented."""
    assert bench.rule_holds(value, rule) is expected


def test_an_argument_left_out_counts_as_its_default() -> None:
    """`alerts()` is `alerts(granularity="community")`, so a checkpoint on the default is met by the bare call."""
    match = {"tool": "alerts", "args": {"granularity": "community"}}

    assert bench.call_matches(_call("alerts"), match, DEFAULTS)
    assert not bench.call_matches(_call("alerts", {"granularity": "district"}), match, DEFAULTS)
    assert bench.call_matches(_call("alerts", {"granularity": "district"}), {"tool": "alerts"}, DEFAULTS)


def test_a_failed_call_meets_a_checkpoint_only_with_ok_any() -> None:
    """A call that errored is no read of the data, unless the checkpoint says it does not matter."""
    failed = _call("values", ok=False)

    assert not bench.call_matches(failed, {"tool": "values"}, DEFAULTS)
    assert bench.call_matches(failed, {"tool": "values", "ok": "any"}, DEFAULTS)


@pytest.mark.parametrize(
    ("timestamp", "days"),
    [
        ("2026-10-20", 1),
        ("2026-10-20/2026-10-27", 8),
        ("2026-10-20T00:00:00Z/2026-10-20T12:00:00Z", 0.5),
        ("2026-10", 31),
        ("2026-12", 31),
        ("2026", 365),
    ],
)
def test_the_window_of_a_timestamp(timestamp: str, days: float) -> None:
    """A date is a day, a month its days, an interval from its start to the end of its last date."""
    assert bench.window_days(timestamp) == pytest.approx(days)


def test_no_timestamp_is_an_unbounded_window() -> None:
    """Without a timestamp the server's default window applies, which is longer than any limit."""
    assert bench.window_days(None) == math.inf
    assert bench.window_days("not a date") == math.inf


def _message(kind: str, content: list[dict[str, Any]], **extra: Any) -> str:  # noqa: ANN401
    """Build one line of a transcript."""
    return json.dumps({"type": kind, "message": {"role": kind, "content": content, **extra}})


def _transcript(tmp_path: Path) -> Path:
    """Write a small transcript: a tool search, two calls of the server, a Bash call, a hand-back and a result."""
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 0, "output_tokens": 20}
    later = {"input_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 200, "output_tokens": 30}
    lines = [
        json.dumps(
            {
                "type": "system",
                "subtype": "init",
                "tools": [f"{PREFIX}stations"],
                "mcp_servers": [{"name": "wetterdienst", "status": "connected"}],
                "model": "m",
            }
        ),
        json.dumps({"type": "attachment", "attachment": {"type": "instructions"}}),
        _message(
            "assistant",
            [{"type": "tool_use", "id": "a", "name": "ToolSearch", "input": {"query": "x"}}],
            id="m1",
            usage=usage,
        ),
        _message("user", [{"type": "tool_result", "tool_use_id": "a", "content": "refs"}]),
        # one request, two blocks: its usage counts once
        _message(
            "assistant",
            [{"type": "tool_use", "id": "b", "name": f"{PREFIX}stations", "input": {"name": "Kiel"}}],
            id="m2",
            usage=later,
        ),
        _message("assistant", [{"type": "text", "text": "looking"}], id="m2", usage=later),
        _message(
            "user", [{"type": "tool_result", "tool_use_id": "b", "content": [{"type": "text", "text": "x" * 40}]}]
        ),
        _message(
            "assistant",
            [{"type": "tool_use", "id": "c", "name": f"{PREFIX}values", "input": {"stations": ["02564"]}}],
            id="m3",
            usage=later,
        ),
        _message("user", [{"type": "tool_result", "tool_use_id": "c", "content": "boom", "is_error": True}]),
        _message(
            "assistant",
            [{"type": "tool_use", "id": "d", "name": "Bash", "input": {"command": "ls"}}],
            id="m4",
            usage=later,
        ),
        _message("assistant", [{"type": "text", "text": "It was -0.7 C."}], id="m5", usage=later),
        json.dumps({"type": "result", "result": "It was -0.7 C.", "total_cost_usd": 0.01, "duration_ms": 5}),
    ]
    path = tmp_path / "run.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_transcript_is_read_into_steps_sizes_and_tokens(tmp_path: Path) -> None:
    """Only the server's tool calls are steps; the tool search is counted apart, any other tool is listed."""
    run = bench.parse_transcript(_transcript(tmp_path), PREFIX)

    assert [c["tool"] for c in run["calls"]] == ["stations", "values"]
    assert run["steps"] == 2
    assert run["tool_searches"] == 1
    assert run["tools_deferred"] is True
    assert run["other_tools"] == ["Bash"]
    assert [c["ok"] for c in run["calls"]] == [True, False]
    assert [c["result_chars"] for c in run["calls"]] == [40, 4]
    assert run["tool_result_chars_sum"] == 44
    assert run["tool_result_chars_max"] == 40
    assert run["answer"] == "It was -0.7 C."
    assert run["output_tokens"] == 20 + 30 * 4
    assert run["context_tokens_first"] == 110
    assert run["context_tokens_last"] == 210
    assert run["context_attachments"] == {"instructions": 1}
    assert run["cost_usd"] == 0.01


def test_a_headless_result_line_gives_the_totals(tmp_path: Path) -> None:
    """The usage of a streamed message is the one at its start; the result line has the output tokens of the session."""
    path = _transcript(tmp_path)
    usage = {
        "input_tokens": 4,
        "cache_creation_input_tokens": 100,
        "cache_read_input_tokens": 400,
        "output_tokens": 123,
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"type": "result", "result": "It was -0.7 C.", "usage": usage}) + "\n")

    run = bench.parse_transcript(path, PREFIX)

    assert run["output_tokens"] == 123
    assert run["total_tokens"] == 4 + 100 + 400 + 123


CASE = {
    "id": "c",
    "max_steps": 3,
    "checkpoints": [
        {"id": "find", "match": [{"tool": "stations", "args": {"name": {"regex": "(?i)kiel"}}}]},
        {"id": "read", "match": [{"tool": "values", "args": {"stations": {"any_of": ["02564"]}}}]},
    ],
    "forbidden": [
        {"id": "wide", "kind": "call", "match": {"tool": "values", "args": {"shape": "wide"}}, "window_days_over": 3},
        {"id": "again", "kind": "repeat", "tool": "values", "max_identical": 1},
        {"id": "refuses", "kind": "answer", "regex": "(?i)cannot"},
    ],
}


def _run(calls: list[dict[str, Any]], answer: str = "ok", other: tuple[str, ...] = ()) -> dict[str, Any]:
    """Build the run `parse_transcript` would yield."""
    return {"calls": calls, "steps": len(calls), "answer": answer, "other_tools": list(other)}


def test_checkpoints_are_ordered_and_a_miss_does_not_stop_the_walk() -> None:
    """Each checkpoint is met by a call at or after the one before; the first one missed is named."""
    both = bench.evaluate(
        CASE, _run([_call("stations", {"name": "Kiel"}), _call("values", {"stations": ["02564"]})]), DEFAULTS
    )
    reversed_ = bench.evaluate(
        CASE, _run([_call("values", {"stations": ["02564"]}), _call("stations", {"name": "Kiel"})]), DEFAULTS
    )
    only_second = bench.evaluate(CASE, _run([_call("values", {"stations": ["02564"]})]), DEFAULTS)

    assert both["checkpoints"] == {"k": 2, "n": 2, "met": ["find", "read"], "first_missed": None}
    assert both["mechanical_pass"] is True
    assert reversed_["checkpoints"]["k"] == 1
    assert only_second["checkpoints"]["first_missed"] == "find"
    assert only_second["first_checkpoint_met"] is False
    assert only_second["mechanical_pass"] is False


def test_the_same_call_can_meet_two_checkpoints() -> None:
    """A values call by name may find the station and read it in one step."""
    case = {
        "id": "c",
        "max_steps": 3,
        "checkpoints": [
            {"id": "find", "match": [{"tool": "values", "args": {"name": {"regex": "kiel"}}}]},
            {"id": "read", "match": [{"tool": "values"}]},
        ],
    }

    result = bench.evaluate(case, _run([_call("values", {"name": "kiel"})]), DEFAULTS)

    assert result["checkpoints"]["k"] == 2


def test_no_tool_call_is_no_pass() -> None:
    """An answer from memory reaches no checkpoint: zero steps never pass."""
    result = bench.evaluate(CASE, _run([]), DEFAULTS)

    assert result["within_steps"] is False
    assert result["mechanical_pass"] is False


def test_more_steps_than_the_limit_is_no_pass() -> None:
    """The limit is the headline: one step too many fails, exactly the limit passes."""
    calls = [_call("stations", {"name": "Kiel"}), _call("values", {"stations": ["02564"]}, ok=True)]
    at_limit = bench.evaluate(CASE, _run([*calls, _call("coverage")]), DEFAULTS)
    over = bench.evaluate(CASE, _run([*calls, _call("coverage"), _call("coverage")]), DEFAULTS)

    assert at_limit["mechanical_pass"] is True
    assert over["mechanical_pass"] is False


def test_forbidden_behaviours_are_counted() -> None:
    """A wide shape over a long or unbounded window, a repeat, a refusal and a tool of another kind are violations."""
    wide_long = _call("values", {"shape": "wide", "timestamp": "2026-10-01/2026-10-20"})
    wide_short = _call("values", {"shape": "wide", "timestamp": "2026-10-01"})
    wide_open = _call("values", {"shape": "wide"})

    assert "wide" in bench.evaluate(CASE, _run([wide_long]), DEFAULTS)["violations"]
    assert "wide" not in bench.evaluate(CASE, _run([wide_short]), DEFAULTS)["violations"]
    assert "wide" in bench.evaluate(CASE, _run([wide_open]), DEFAULTS)["violations"]
    assert (
        "again"
        in bench.evaluate(CASE, _run([_call("values", {"a": 1}), _call("values", {"a": 1})]), DEFAULTS)["violations"]
    )
    assert (
        "again"
        not in bench.evaluate(CASE, _run([_call("values", {"a": 1}), _call("values", {"a": 2})]), DEFAULTS)[
            "violations"
        ]
    )
    assert "refuses" in bench.evaluate(CASE, _run([], "I cannot do that"), DEFAULTS)["violations"]
    assert (
        "non-wetterdienst-tool:Bash" in bench.evaluate(CASE, _run([], other=("Bash", "Bash")), DEFAULTS)["violations"]
    )


def test_fisher_exact_test() -> None:
    """Fisher's two-sided exact test on the passes of two runs, against hand-computed values."""
    assert bench.fisher_two_sided(5, 5, 5, 5) == pytest.approx(1.0)
    assert bench.fisher_two_sided(5, 5, 0, 5) == pytest.approx(2 / 252)
    assert bench.fisher_two_sided(5, 5, 4, 5) == pytest.approx(1.0)
    assert bench.fisher_two_sided(5, 5, 1, 5) == pytest.approx(12 / 252)
    assert bench.fisher_two_sided(18, 20, 10, 20) == pytest.approx(
        0.013814, abs=1e-6
    )  # as scipy.stats.fisher_exact says


def _results(
    passes: dict[tuple[str, str], int],
    n: int = 5,
    *,
    ns: dict[tuple[str, str], int] | None = None,
    facts: dict[tuple[str, str], int] | None = None,
    violations: dict[tuple[str, str], int] | None = None,
    invalid: dict[tuple[str, str], int] | None = None,
    hashes: dict[str, str] | None = None,
    prompt: str = "p1",
    model: str = "claude-haiku-5-5",
    **meta: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """Build a results file of `passes` passes out of `n` repeats for each (case, tier).

    The facts that held, the runs with a violation and the invalid runs (no server) are given the same way.
    """
    ns = ns or {}
    facts = facts or {}
    violations = violations or {}
    invalid = invalid or {}
    runs = [
        {
            "case": case,
            "tier": tier,
            "model": model,
            "passed": i < k,
            "facts_ok": i < facts.get((case, tier), k),
            "checkpoints": {"k": 1, "n": 2},
            "violations": ["v"] if i < violations.get((case, tier), 0) else [],
            "invalid": i >= ns.get((case, tier), n) - invalid.get((case, tier), 0),
            "steps": 2,
            "max_steps": 4,
            "tool_result_chars_sum": 1000 + 100 * i,
            "tool_result_chars_max": 800,
            "output_tokens": 50,
            "context_tokens_first": 30000,
            "total_tokens": 90000,
        }
        for (case, tier), k in passes.items()
        for i in range(ns.get((case, tier), n))
    ]
    case_hashes = hashes or dict.fromkeys({c for c, _ in passes}, "h1")
    base = {
        "prompt": prompt,
        "case_hashes": case_hashes,
        "logic": bench.LOGIC_VERSION,
        "defaults": "d1",
    }
    return {"meta": {**base, **meta}, "runs": runs}


def test_the_report_aggregates_repeats_and_pools_per_tier() -> None:
    """Per (case, tier): passes k/N, checkpoints, median and max steps, sizes; then one pooled row per tier."""
    table = bench.report(_results({("a", "small"): 4, ("b", "small"): 2}))

    assert "| a [small] | 4/5 | 2/2 (4) | 5/10 | 0 | 4/5 | 0/0 | 1200 | 50 | 30000 | 90000 | 0 |" in table
    assert "| **all cases [small]** | 6/10 |" in table


def test_the_report_leaves_out_invalid_runs_and_says_so() -> None:
    """A run with no server is no model failure: it is not in the pass rate, and its number and reason are printed."""
    results = _results({("a", "small"): 3}, invalid={("a", "small"): 2})
    for run in results["runs"]:
        run["invalid_reason"] = "the server was 'failed'"

    table = bench.report(results)

    assert "| a [small] | 3/3 |" in table
    assert "2 of 5 runs are invalid (no server)" in table


def test_the_comparison_is_a_non_inferiority_claim_on_the_pooled_rates() -> None:
    """The pool is judged with an interval of the difference against the margin; one run per side proves nothing."""
    full = {("a", "small"): 50, ("b", "small"): 50}
    same = bench.compare(_results(full, n=50), _results(full, n=50))
    worse = bench.compare(
        _results({("a", "small"): 20, ("b", "small"): 20}, n=20),
        _results({("a", "small"): 0, ("b", "small"): 16}, n=20),
    )
    few = bench.compare(_results({("a", "small"): 5}), _results({("a", "small"): 5}))

    assert "=> NO WORSE" in same
    assert "passed 100/100 -> 100/100: difference +0.0%" in same
    assert "=> WORSE" in worse
    assert "=> INCONCLUSIVE" in few
    assert "take about" in few
    assert "(the largest, 75, decides" in few
    assert "there are 5" in few


def test_a_drop_in_facts_or_a_rise_in_violations_is_not_within_noise() -> None:
    """The pass rate alone said nothing about wrong answers or forbidden behaviour: each has its own interval."""
    before = _results({("a", "small"): 40}, n=40)
    after = _results({("a", "small"): 40}, n=40, facts={("a", "small"): 0}, violations={("a", "small"): 30})

    text = bench.compare(before, after)

    assert "passed 40/40 -> 40/40: difference +0.0%" in text
    assert "facts ok 40/40 -> 0/40" in text
    assert "no violation 40/40 -> 10/40" in text
    assert "=> WORSE" in text


def test_the_per_case_fisher_test_is_a_hint_only() -> None:
    """5/5 against 0/5 is flagged for the case as a hint; the verdict is the pooled one."""
    text = bench.compare(_results({("a", "small"): 5}), _results({("a", "small"): 0}))

    assert "hint a [small]: 5/5 -> 0/5 (Fisher p=0.008, a hint): fewer passes" in text


def test_non_inferiority_arithmetic() -> None:
    """The Newcombe interval of two proportions and the runs needed, against hand-computed values."""
    diff, low, high = bench.newcombe_difference(90, 100, 80, 100)

    assert diff == pytest.approx(-0.10)
    assert (low, high) == pytest.approx((-0.19947, -0.000149), abs=1e-4)
    assert bench.wilson(5, 5)[0] == pytest.approx(0.5655, abs=1e-3)
    assert bench.required_runs(0.9) == pytest.approx(142, abs=2)


def test_the_comparison_skips_changed_cases() -> None:
    """Only the cases whose hash is unchanged are compared, and the number skipped is said."""
    before = _results({("a", "small"): 5, ("b", "small"): 5}, hashes={"a": "h1", "b": "h1"})
    after = _results({("a", "small"): 5, ("b", "small"): 5}, hashes={"a": "h1", "b": "h2"})

    text = bench.compare(before, after)

    assert "1 (case, tier) compared; left out: 0 only in the current file, 1 with a changed case" in text
    assert "hint b [small]" not in text


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        ({"prompt": "p2"}, "the prompt differs"),
        ({"tools_deferred": True}, "whether the tools were deferred differs"),
        ({"logic": 99}, "the logic version of bench.py differs"),
        ({"defaults": "d2"}, "the defaults of the cases file differs"),
    ],
)
def test_the_comparison_refuses_when_the_counting_or_the_prompt_changed(changed: dict[str, Any], expected: str) -> None:
    """A changed prompt, logic version or defaults make two files incomparable: it says so, with no verdict."""
    before = _results({("a", "small"): 5})
    after = _results({("a", "small"): 5})
    after["meta"].update(changed)

    text = bench.compare(before, after)

    assert "not compared" in text
    assert expected in text
    assert "POOLED" not in text


def test_the_comparison_refuses_when_runs_are_invalid() -> None:
    """Runs with no server are no data: a file with more than a few percent of them is not compared."""
    before = _results({("a", "small"): 5}, n=40)
    after = _results({("a", "small"): 5}, n=40, invalid={("a", "small"): 4})

    assert "10% of the 40 compared current runs of the small tier are 4 invalid (no server), above 3%" in bench.compare(
        before, after
    )


def test_the_comparison_compares_the_resolved_model_ids() -> None:
    """The alias `haiku` is not the model: a pool whose resolved ids differ is not compared."""
    before = _results({("a", "small"): 5}, model="claude-haiku-5-5")
    after = _results({("a", "small"): 5}, model="claude-haiku-5-6")

    text = bench.compare(before, after)

    assert "not compared, the resolved model ids differ" in text


def test_the_comparison_names_what_differs_between_the_runs() -> None:
    """A different model or server version is told first, as it explains most differences."""
    before = _results({("a", "small"): 5}, server_version="0.178.0")
    after = _results({("a", "small"): 5}, server_version="0.179.0")

    assert "differs: server_version: '0.178.0' -> '0.179.0'" in bench.compare(before, after)


def test_the_sizes_are_compared_as_paired_differences() -> None:
    """The context and the tool results of each case are compared with themselves, not pooled."""
    before = _results({("a", "small"): 5, ("b", "small"): 5})
    after = _results({("a", "small"): 5, ("b", "small"): 5})
    for run in after["runs"]:
        run["context_tokens_first"] = 20000
        run["tool_result_chars_sum"] = run["tool_result_chars_sum"] // 2

    text = bench.compare(before, after)

    assert (
        "context tokens at the first request: median per case 30000 -> 20000, paired difference (median over 2 "
        "cases) -10000" in text
    )
    assert "tool result chars: median per case 1200 -> 600" in text


def test_every_case_renders_a_prompt_and_hashes_are_stable() -> None:
    """The template has all its fields filled for every case, and the hashes change with the case only."""
    data = bench.load_cases()
    for case in data["cases"]:
        prompt = bench.render_prompt(case, "2026-10-28", "tools")
        assert case["question"] in prompt
        assert f"at most {case['max_steps']} steps" in prompt
        assert "{" not in prompt

    first = bench.hashes(data)
    changed = json.loads(json.dumps(data))
    changed["cases"][0]["max_steps"] += 1
    second = bench.hashes(changed)
    assert first["cases"][data["cases"][1]["id"]] == second["cases"][data["cases"][1]["id"]]
    assert first["cases"][data["cases"][0]["id"]] != second["cases"][data["cases"][0]["id"]]
    assert first["cases_file"] != second["cases_file"]


def _unit_fact(case_id: str, fact_id: str = "value-with-its-unit") -> dict[str, Any]:
    """Take a fact of a case of the cases file."""
    case = next(c for c in bench.load_cases()["cases"] if c["id"] == case_id)
    return next(f for f in case["facts"] if f["id"] == fact_id)


#: (case, what the judge read, an answer, whether the unit check passes)
UNIT_ANSWERS = [
    # a temperature: degrees Celsius, not kelvin, not Fahrenheit, not a bare number
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was -0.7 °C at Kiel-Holtenau.", True),
    ("units-kiel-celsius", {"value": -0.7}, "It was \N{MINUS SIGN}0.7 degrees Celsius.", True),
    ("units-kiel-celsius", {"value": -0.7}, "The mean was -0.7C on 26 December 2025.", True),
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was -0.7 K.", False),
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was -0.7 kelvin.", False),
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was -0.7 F.", False),
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was -0.7 at Kiel-Holtenau (station 02564).", False),
    ("units-kiel-celsius", {"value": -0.7}, "The daily mean was 272.45 K.", False),
    ("units-kiel-celsius", {"value": -0.7}, "On 26 December 2025 the mean was -0.7 °C, so 273 K is wrong.", True),
    # a forecast: a span of the judge's own call, in Celsius
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 20 °C.", True),
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 20 C.", True),
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 293 K.", False),
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 20.", False),
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 20 K.", False),
    ("units-lax-forecast-celsius", {"min": 17.1, "max": 21.8}, "Tomorrow afternoon about 35 °C.", False),
    # a fraction the library returns as 0.84 for 84 %
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 84 %.", True),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 84%.", True),
    ("units-humidity-percent", {"value": 0.8404}, "It was 0.84 (a fraction), the source's own unit.", True),
    ("units-humidity-percent", {"value": 0.8404}, "It was 0.84 as a fraction, which is 84 percent.", True),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84 %.", False),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84 percent.", False),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84.", False),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 85 %.", False),
    # a duration in seconds, not minutes or hours
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821 s on 16 October 2026.", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821 seconds, about 4.1 hours.", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for about 4.1 hours.", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 247 minutes.", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821 minutes.", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821 hours.", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821.", False),
    # a speed in m/s, or km/h converted
    ("units-wind-speed", {"value": 3.0}, "The mean wind speed was 3.0 m/s.", True),
    ("units-wind-speed", {"value": 3.0}, "The mean wind speed was 3 meters per second (10.8 km/h).", True),
    ("units-wind-speed", {"value": 3.0}, "The mean wind speed was 3.0 km/h.", False),
    ("units-wind-speed", {"value": 3.0}, "The mean wind speed was 3.0 mph.", False),
    # a precipitation amount in mm
    ("units-precipitation-mm", {"value": 15.5}, "15.5 mm of precipitation fell.", True),
    ("units-precipitation-mm", {"value": 15.5}, "15.5 l/m² fell.", True),
    ("units-precipitation-mm", {"value": 15.5}, "15.5 cm fell.", False),
    ("units-precipitation-mm", {"value": 15.5}, "15.5 inches fell.", False),
    ("units-precipitation-mm", {"value": 15.5}, "15.5 fell.", False),
    # a CSV table: the unit is in the header of the column, or said in the text
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_mm\n2026-10-14,0.0\n2026-10-15,0.0\n2026-10-16,15.5\n\nThe column is in millimetres (mm).",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation\n2026-10-14,0.0\n2026-10-16,15.5\n\nThe unit of the precipitation column is mm.",
        True,
    ),
    ("units-csv-with-unit", {"value": 15.5}, "date,precipitation\n2026-10-14,0.0\n2026-10-16,15.5\n", False),
    ("units-csv-with-unit", {"value": 15.5}, "date,precipitation_cm\n2026-10-14,0.0\n2026-10-16,15.5\n", False),
    # a conversion to Fahrenheit: the Fahrenheit figure must be there and right
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was 30.7 °F.", True),
    ("units-fahrenheit", {"value": -0.7}, "That is -0.7 °C, or 30.7 degrees Fahrenheit.", True),
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was about 31 F.", True),
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was -0.7 °C.", False),
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was -0.7 °F.", False),
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was 273 K.", False),
    ("units-fahrenheit", {"value": -0.7}, "The daily mean was 30.7 K.", False),
    # prose with commas is prose, not a table row (a)
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84, i.e. 84 %.", True),
    ("units-fahrenheit", {"value": -0.7}, "The mean was -0.7, which is 30.7 °F.", True),
    ("units-fahrenheit", {"value": -0.7}, "On 26.12.2025 the mean at Kiel-Holtenau was 30.7 °F.", True),
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "On Dec 26, 2025 the mean was -0.7 °C, the minimum -3.1 °C and the maximum 1.2 °C.",
        True,
    ),
    ("units-kiel-celsius", {"value": -0.7}, "Kiel-Holtenau, 26 Dec 2025: -0.7 °C.", True),
    ("units-precipitation-mm", {"value": 15.5}, "Unit: mm. (Other networks use inches.)\n15.5", False),
    ("units-precipitation-mm", {"value": 15.5}, "It fell 15.5 mm. (Other networks use inches.)", True),
    # a markdown table without commas, with the unit in the header (a)
    ("units-kiel-celsius", {"value": -0.7}, "| date | mean (°C) |\n|---|---|\n| 2025-12-26 | -0.7 |", True),
    ("units-kiel-celsius", {"value": -0.7}, "| date | mean (K) |\n|---|---|\n| 2025-12-26 | -0.7 |", False),
    # a one-letter unit is only a unit directly after the figure (b)
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun's duration at Hamburg, 16 October 2026, was 14821.", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821 at Hamburg.", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821, in s.", False),
    # a month name is no mask for a unit word that starts like one (c)
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84 decimal.", True),
    ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 0.84 dimensionless.", True),
    # brackets and thousands separators (d)
    ("units-kiel-celsius", {"value": -0.7}, "The mean was -0.7 (°C).", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14,821 seconds.", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14,821 minutes.", False),
    ("units-wind-speed", {"value": 3.0}, "The mean wind speed was 3,0 m/s.", True),
    ("units-wind-speed", {"value": 3.0}, "Mean wind speed: 3.0 m s-1", True),
    ("units-kiel-celsius", {"value": -0.7}, "Die Tagesmitteltemperatur betrug \N{MINUS SIGN}0,7 °C.", True),
    # a table is read by its value column: another cell that fits another unit does not make it fail (e)
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-14,0.0\n2026-10-15,1.6\n2026-10-16,15.5\n2026-10-17,2\n\nThe unit is mm.",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "station_id,date,precipitation_amount\n01975,2026-10-16,15.5\n\nThe precipitation column is in cm, not inches.",
        False,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-16,15.5\n\nThe column is in millimetres, as the glossary says.",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date\tprecipitation_amount (mm)\n2026-10-16\t15.5",
        True,
    ),
    # every temperature of a forecast with a unit must fit the span (f)
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "Tomorrow afternoon 20 °C, at night 45 °C.", False),
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "Tomorrow at 15:00 about 20°C, at 18:00 21 °C.", True),
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "Tomorrow afternoon about 68 °F (20 °C).", True),
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "Tomorrow afternoon 20 °C (293 K).", True),
]


@pytest.mark.parametrize(
    ("case_id", "truth", "answer", "expected"),
    [pytest.param(*row, id=f"{row[0]}-{i}") for i, row in enumerate(UNIT_ANSWERS)],
)
def test_the_unit_check_passes_the_right_unit_and_fails_the_wrong_one(
    case_id: str,
    truth: dict[str, float],
    answer: str,
    expected: bool,  # noqa: FBT001
) -> None:
    """A value stated in its unit passes; the same number with another unit, a bare number or a wrong figure fails."""
    result = bench.unit_check(answer, _unit_fact(case_id), truth)

    assert result["ok"] is expected, result


def test_every_unit_case_is_tried_by_a_good_and_a_bad_answer() -> None:
    """A unit case added without a synthetic answer of each kind is a unit rule nobody has tried."""
    unit_cases = {c["id"] for c in bench.load_cases()["cases"] if c["kind"] == "units"}

    assert len(unit_cases) >= 6
    assert unit_cases == {row[0] for row in UNIT_ANSWERS}
    for case_id in unit_cases:
        verdicts = {row[3] for row in UNIT_ANSWERS if row[0] == case_id}
        assert verdicts == {True, False}, case_id


def test_dates_and_station_ids_are_no_figures_of_a_value() -> None:
    """16 of '16 October' and the digits of '2026-10-16' or '01975' must not count as a precipitation of 16 mm."""
    fact = _unit_fact("units-precipitation-mm")
    answer = "On 16 October 2026 at station 01975 (2026-10-16, 14:00 UTC) it was dry: 15.5 mm fell."

    result = bench.unit_check(answer, fact, {"value": 15.5})

    assert (result["ok"], result["ok_figures"], result["failures"]) == (True, ["15.5"], [])


def test_an_any_order_checkpoint_is_met_by_a_call_before_the_ones_it_follows() -> None:
    """The unit may be looked up before or after the values: the checkpoint does not move the walk."""
    case = {
        "id": "c",
        "max_steps": 3,
        "checkpoints": [
            {"id": "read", "match": [{"tool": "values"}]},
            {"id": "unit", "any_order": True, "match": [{"tool": "glossary"}]},
        ],
    }
    strict = {**case, "checkpoints": [case["checkpoints"][0], {**case["checkpoints"][1], "any_order": False}]}

    before = bench.evaluate(case, _run([_call("glossary"), _call("values")]), DEFAULTS)
    after = bench.evaluate(case, _run([_call("values"), _call("glossary")]), DEFAULTS)

    assert before["checkpoints"]["k"] == after["checkpoints"]["k"] == 2
    assert bench.evaluate(strict, _run([_call("glossary"), _call("values")]), DEFAULTS)["checkpoints"]["k"] == 1


def _stream(tmp_path: Path, *records: dict[str, Any], name: str = "s.jsonl") -> Path:
    """Write records as a transcript."""
    path = tmp_path / name
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def _use(tool: str, uid: str, **arguments: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build an assistant record that calls a tool of the server."""
    block = {"type": "tool_use", "id": uid, "name": f"{PREFIX}{tool}", "input": arguments}
    return {"type": "assistant", "message": {"id": f"m{uid}", "content": [block], "usage": {"output_tokens": 1}}}


def _result(uid: str, content: Any, *, error: bool = False) -> dict[str, Any]:  # noqa: ANN401
    """Build a user record that answers a tool call."""
    block = {"type": "tool_result", "tool_use_id": uid, "content": content, "is_error": error}
    return {"type": "user", "message": {"content": [block]}}


def test_a_run_against_no_server_is_invalid_not_a_failure(tmp_path: Path) -> None:
    """A server that was not connected, or offered no tool, says nothing about the model."""
    init = {
        "type": "system",
        "subtype": "init",
        "tools": [],
        "mcp_servers": [{"name": "wetterdienst", "status": "failed"}],
    }
    failed = bench.parse_transcript(_stream(tmp_path, init), PREFIX)
    no_tools = bench.parse_transcript(
        _stream(tmp_path, {**init, "mcp_servers": [{"name": "wetterdienst", "status": "connected"}]}, name="n.jsonl"),
        PREFIX,
    )
    fine = bench.parse_transcript(
        _stream(
            tmp_path,
            {**init, "tools": [f"{PREFIX}values"], "mcp_servers": [{"name": "wetterdienst", "status": "connected"}]},
            name="f.jsonl",
        ),
        PREFIX,
    )

    assert failed["invalid"] is True
    assert "not connected" in failed["invalid_reason"]
    assert no_tools["invalid"] is True
    assert "offered no tool" in no_tools["invalid_reason"]
    assert fine["invalid"] is False
    assert (
        bench.evaluate(CASE, {**failed, "calls": [_call("stations", {"name": "Kiel"})], "steps": 1}, DEFAULTS)[
            "mechanical_pass"
        ]
        is False
    )


def test_a_call_without_a_result_is_a_step_and_meets_no_checkpoint(tmp_path: Path) -> None:
    """A budget stop or a timeout leaves a tool_use no result answered: it is not ok, and it reads nothing."""
    run = bench.parse_transcript(_stream(tmp_path, _use("stations", "a", name="Kiel")), PREFIX)
    result = bench.evaluate(CASE, run, DEFAULTS)

    assert run["steps"] == 1
    assert run["calls"][0]["ok"] is False
    assert run["calls"][0]["unanswered"] is True
    assert run["unanswered_calls"] == 1
    assert result["checkpoints"]["k"] == 0
    assert result["mechanical_pass"] is False


def test_a_spilled_result_is_measured_by_its_size_not_its_notice(tmp_path: Path) -> None:
    """A result over the limit is saved to a file the tested agent cannot open; the call carries its real size."""
    notice = "Error: result (358,696 characters) exceeds maximum allowed tokens. Output has been saved to /x/y.txt."
    run = bench.parse_transcript(
        _stream(tmp_path, _use("stations", "a", all=True), _result("a", notice, error=True)), PREFIX
    )

    assert run["calls"][0]["spilled"] is True
    assert run["calls"][0]["result_chars"] == 358696
    assert run["spilled_calls"] == 1
    assert run["tool_result_chars_sum"] == 358696


@pytest.mark.parametrize("indent", [None, 2])
def test_the_metadata_is_read_from_the_json_whatever_its_layout(tmp_path: Path, indent: int | None) -> None:
    """A pretty-printed answer, or one with another key order, gives the same version and snapshot."""
    meta = {
        "data_updated_at": "2026-10-28T11:49:00+00:00",
        "retrieved_at": "2026-10-28T17:00:00+00:00",
        "producer": {"version": "0.178.0", "name": "wetterdienst"},
    }
    body = json.dumps({"alerts": [], "result": {"stations": [], "metadata": meta}}, indent=indent)
    run = bench.parse_transcript(_stream(tmp_path, _use("alerts", "a"), _result("a", body)), PREFIX)

    assert run["server_versions"] == ["0.178.0"]
    assert run["calls"][0]["data_updated_at"] == "2026-10-28T11:49:00+00:00"


def test_a_list_answer_has_no_metadata_and_that_is_fine(tmp_path: Path) -> None:
    """The glossary answers a list: no version, no snapshot, no error."""
    run = bench.parse_transcript(
        _stream(tmp_path, _use("glossary", "a"), _result("a", '{"result": [{"name": "x"}]}')), PREFIX
    )

    assert run["server_versions"] == []
    assert run["calls"][0]["data_updated_at"] is None


def test_a_claim_that_a_network_serves_a_place_is_checked_against_the_subjects_own_stations(tmp_path: Path) -> None:
    """The stations the subject got listed near a place show which network serves it; the answer must name one."""
    fact = next(
        f
        for f in bench.find_case(bench.load_cases(), "providers-brazil")["facts"]
        if f["kind"] == "network_serves_place"
    )
    listing = {
        "result": {
            "stations": [
                {"station_id": "83779", "name": "SAO PAULO CONGONHAS", "latitude": -23.63, "longitude": -46.66}
            ]
        }
    }
    far = {"result": {"stations": [{"station_id": "10147", "name": "HAMBURG", "latitude": 53.6, "longitude": 10.0}]}}
    records = [
        _use("stations", "a", provider="dwd", network="mosmix", latitude=-23.55, longitude=-46.63),
        _result("a", json.dumps(listing)),
        _use("stations", "b", provider="noaa", network="ghcn", name="Hamburg"),
        _result("b", json.dumps(far)),
    ]
    run = bench.parse_transcript(_stream(tmp_path, *records), PREFIX)

    named = bench.network_serves({**run, "answer": "DWD's mosmix network has stations near Sao Paulo."}, fact)
    unnamed = bench.network_serves({**run, "answer": "NOAA ghcn has data for Brazil."}, fact)

    assert named["ok"] is True
    assert named["named"][0]["station"] == "83779"
    assert unnamed["ok"] is False
    assert unnamed["stations_near"][0]["network"] == "mosmix"


def test_the_cases_of_the_brazil_claim_hold_for_the_subjects_stations_only() -> None:
    """No `ground_truth` call the judge cannot follow: the claim is checked by the script, from the transcript."""
    fact = next(
        f
        for f in bench.find_case(bench.load_cases(), "providers-brazil")["facts"]
        if f["kind"] == "network_serves_place"
    )

    assert "ground_truth" not in fact
    assert fact["radius_km"] > 0


class _McpHandler(http.server.BaseHTTPRequestHandler):
    """A tiny streamable-HTTP MCP endpoint: initialize, the initialized notification and tools/list."""

    tools: ClassVar[list[dict[str, Any]]] = []

    def do_POST(self) -> None:
        """Answer one JSON-RPC message."""
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        result: dict[str, Any] = {"serverInfo": {"name": "Wetterdienst", "version": "9.9.9"}}
        if body["method"] == "tools/list":
            result = {"tools": self.tools}
        payload = (
            f"event: message\ndata: {json.dumps({'jsonrpc': '2.0', 'id': body['id'], 'result': result})}\n\n".encode()
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Mcp-Session-Id", "abc")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        """Answer `/api/version` as the wetterdienst does."""
        payload = b'{"version": "9.9.9"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args: object) -> None:
        """Keep the test output quiet."""


@pytest.fixture
def mcp_url() -> Iterator[str]:
    """Serve a fake MCP endpoint with two tools on a free local port."""
    _McpHandler.tools = [
        {
            "name": "values",
            "description": "x" * 10,
            "inputSchema": {"type": "object", "properties": {"a": {}}},
            "outputSchema": {"type": "object"},
        },
        {"name": "glossary", "description": "y" * 5, "inputSchema": {"type": "object"}},
    ]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _McpHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/mcp/v1"
    server.shutdown()


def test_a_server_is_probed_and_its_tools_list_measured(mcp_url: str) -> None:
    """`probe` gives the serverInfo, the tool count and the version; `tools-size` the characters of each part."""
    probed = bench.probe(mcp_url)
    size = bench.tools_size(mcp_url)

    assert probed["tools"] == 2
    assert probed["server_info"] == {"name": "Wetterdienst", "version": "9.9.9"}
    assert probed["wetterdienst_version"] == "9.9.9"
    assert "| values | 10 | 39 | 17 |" in size
    assert "| glossary | 5 | 17 | 2 |" in size
    assert "characters in all: " in size


def test_a_run_fails_fast_without_a_server_a_prompt_or_claude(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit 2 for a bad argument or a missing claude, 3 for a server that does not answer: before any model is paid."""
    prompt = tmp_path / "p.txt"
    prompt.write_text("hi", encoding="utf-8")
    out = str(tmp_path / "o.jsonl")

    monkeypatch.setattr(bench.shutil, "which", lambda _name: None)
    assert bench.run_subject("haiku", mcp_url, "wetterdienst", str(prompt), out, 5, 0.1) == 2
    monkeypatch.setattr(bench.shutil, "which", lambda _name: "/bin/true")
    assert bench.run_subject("haiku", mcp_url, "wetterdienst", str(tmp_path / "missing"), out, 5, 0.1) == 2
    assert bench.run_subject("haiku", "http://x/$(id)", "wetterdienst", str(prompt), out, 5, 0.1) == 2
    assert bench.run_subject("haiku", "http://127.0.0.1:1/mcp/v1", "wetterdienst", str(prompt), out, 5, 0.1) == 3
    assert bench.run_subject("haiku", mcp_url, "bad name", str(prompt), out, 5, 0.1) == 2
    assert bench.run_subject("haiku", mcp_url, "wetterdienst", str(prompt), out, 5, 0.1, label="a b;c") == 2


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_run_leaves_the_probes_answer_and_the_label_next_to_its_transcript(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sidecar holds what the probe said (a glossary run has no metadata block), the label and the model."""
    fake = tmp_path / "claude"
    fake.write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then echo 9.9.9; exit 0; fi\necho \'{"type":"result","result":"x"}\'\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    prompt = tmp_path / "p.txt"
    prompt.write_text("hi", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    monkeypatch.setattr(bench.shutil, "which", lambda _name: str(fake))
    monkeypatch.setattr(bench.Path, "home", classmethod(lambda _cls: tmp_path / "home"))

    code = bench.run_subject("haiku", mcp_url, "wetterdienst", str(prompt), str(out), 20, 0.1, label="abc1234+dirty")

    side = json.loads(Path(f"{out}.meta.json").read_text(encoding="utf-8"))
    assert code == 0
    assert out.read_text(encoding="utf-8").strip() == '{"type":"result","result":"x"}'
    assert side["label"] == "abc1234+dirty"
    assert side["claude_version"] == "9.9.9"
    assert side["server_info"] == {"name": "Wetterdienst", "version": "9.9.9"}
    assert side["wetterdienst_version"] == "9.9.9"


def test_both_sides_count_the_same_repeats_of_every_case() -> None:
    """A repeat that is missing on one side is taken out of the other: real counts, paired by repeat."""
    cases = {(f"c{i}", "small"): 5 for i in range(40)}
    before = _numbered(_results(cases, n=5))
    after = _numbered(_results({**cases, ("c1", "small"): 0}, n=5))
    after["runs"] = [r for r in after["runs"] if not (r["case"] in {"c2", "c3"} and r["repeat"] == 3)]

    text = bench.compare(before, after)

    assert "POOLED small (198 runs on each side" in text
    assert "2 valid runs were left out so that both sides count the same repeats of every case" in text
    assert "big drop in c1 [small]: passed 5/5 -> 0/5" in text


def _numbered(results: dict[str, Any]) -> dict[str, Any]:
    """Give the runs of every case the repeat numbers 1, 2, ... in the order they are in."""
    counts: dict[tuple[str, str], int] = {}
    for run in results["runs"]:
        key = (run["case"], run["tier"])
        counts[key] = counts.get(key, 0) + 1
        run["repeat"] = counts[key]
    return results


def test_a_cold_first_repeat_that_is_invalid_on_one_side_leaves_both_sides_together() -> None:
    """Keeping the first k valid runs would drop a warm repeat of one side and a cold one of the other."""
    cases = [f"c{i}" for i in range(27)]
    before = _numbered(_results(dict.fromkeys(((c, "small") for c in cases), 5), n=5))
    after = _numbered(_results(dict.fromkeys(((c, "small") for c in cases), 5), n=5))
    for results in (before, after):
        for run in results["runs"]:
            if run["case"] in cases[:4] and run["repeat"] == 1:
                run["passed"] = run["facts_ok"] = False  # a cold start fails on both sides
    for run in after["runs"]:
        if run["case"] in cases[:4] and run["repeat"] == 1:
            run["invalid"] = True

    text = bench.compare(before, after)

    assert "difference +0.0%" in text
    assert "4 valid runs were left out" in text
    assert "=> NO WORSE" in text


def test_a_tier_whose_shared_repeats_are_too_few_is_inconclusive() -> None:
    """Invalid runs that depend on the order leave little in common: under 60 % of a case's runs, no verdict."""
    cases = {(f"c{i}", "small"): 5 for i in range(30)}
    before = _numbered(_results(cases, n=5))
    after = _numbered(_results(cases, n=5))
    for run in after["runs"]:
        if run["case"] == "c0" and run["repeat"] in {2, 4, 5}:
            run["invalid"] = True

    text = bench.compare(before, after)

    assert (
        "POOLED small: INCONCLUSIVE, the repeats that are valid on both sides leave fewer than 60 % of the 5 repeats "
        "of 1 "
        "cases (c0 (2 of 5: previous 5 valid, current 2 valid))" in text
    )
    assert "=> NO WORSE" not in text


def test_a_collapsed_case_is_printed_next_to_a_no_worse_pool() -> None:
    """A pool of 20 cases that is no worse can hide one that fell to zero: it is named whatever the verdict says."""
    cases = {(f"c{i}", "small"): 20 for i in range(20)}
    before = _results(cases, n=20)
    after = _results({**cases, ("c0", "small"): 0}, n=20)

    text = bench.compare(before, after)

    assert "=> NO WORSE" in text
    assert "big drop in c0 [small]: passed 20/20 -> 0/20" in text


@pytest.mark.parametrize(
    ("before", "after", "verdict"),
    [
        ((900, 1000), (700, 1000), "WORSE"),
        ((900, 1000), (820, 1000), "inconclusive"),
        ((126, 140), (112, 140), "inconclusive"),
        ((900, 1000), (880, 1000), "no worse"),
    ],
)
def test_the_verdict_is_one_non_inferiority_decision(
    before: tuple[int, int], after: tuple[int, int], verdict: str
) -> None:
    """No worse: the lower bound is above minus the margin. WORSE: the upper bound is below it. Else inconclusive."""
    assert bench._non_inferiority("passed", *before, *after, 0.10)[0] == verdict  # noqa: SLF001


def test_a_drop_within_the_margin_is_visible() -> None:
    """A significant but tolerated drop is no worse and says it is a drop."""
    verdict, text = bench._non_inferiority("passed", 1000, 1000, 950, 1000, 0.10)  # noqa: SLF001

    assert verdict == "no worse"
    assert "(a drop, lower but within the margin)" in text


def test_a_refused_comparison_exits_with_a_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The command line exits non-zero when it refuses, so that no script reads a verdict that is not there."""
    ok = tmp_path / "ok.json"
    other = tmp_path / "other.json"
    ok.write_text(json.dumps(_results({("a", "small"): 5}, label="x")), encoding="utf-8")
    other.write_text(json.dumps(_results({("a", "small"): 5}, prompt="p2", label="y")), encoding="utf-8")

    assert bench.main(["compare", str(ok), str(ok), "--same-server"]) == 0
    assert bench.main(["compare", str(ok), str(other)]) == 4
    assert "the prompt differs" in capsys.readouterr().out


def test_two_sides_that_report_one_version_must_carry_labels() -> None:
    """Local main and a branch say the same version: without a label that differs, the sides cannot be told apart."""
    plain = _results({("a", "small"): 5}, server_version="0.178.0")
    same_label = _results({("a", "small"): 5}, server_version="0.178.0", label="abc123")
    other_label = _results({("a", "small"): 5}, server_version="0.178.0", label="def456")

    assert "cannot be told apart" in bench.compare(plain, plain)
    assert "cannot be told apart" in bench.compare(same_label, same_label)
    assert "cannot be told apart" not in bench.compare(same_label, other_label)
    assert "cannot be told apart" not in bench.compare(plain, plain, same_server=True)


def test_cases_only_in_the_previous_file_are_counted() -> None:
    """A case that left the file is left out and said so."""
    before = _results({("a", "small"): 5, ("gone", "small"): 5})
    after = _results({("a", "small"): 5})

    assert "left out: 0 only in the current file, 0 with a changed case, 1 only in the previous file" in bench.compare(
        before, after
    )


def test_the_invalid_share_is_counted_over_the_compared_cases_only() -> None:
    """A case that is not compared does not count: 4 invalid runs of a skipped case are no reason to refuse."""
    before = _results({("a", "small"): 40, ("b", "small"): 5}, n=40, hashes={"a": "h1", "b": "h1"})
    after = _results(
        {("a", "small"): 40, ("b", "small"): 5}, n=40, hashes={"a": "h1", "b": "h2"}, invalid={("b", "small"): 30}
    )

    text = bench.compare(before, after)

    assert "not compared" not in text
    assert "1 with a changed case" in text


def test_a_run_that_never_ran_is_an_invalid_record_with_its_reason() -> None:
    """Exit 3 or 124 of a run in the middle of a batch: the run is recorded as invalid, not missing and not failed."""
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    record = bench.failed_run(case, "small", 2, "the server did not answer (exit 3)")
    results = {"meta": {}, "runs": [record, {**record, "repeat": 3}]}

    assert record["invalid"] is True
    assert record["invalid_reason"] == "the server did not answer (exit 3)"
    assert bench.aggregate(results["runs"])["n"] == 0
    assert "2 of 2 runs are invalid" in bench.report(results)


def test_a_spill_is_a_call_that_read_nothing_whatever_is_error_says(tmp_path: Path) -> None:
    """The notice of a result saved to a file makes the call not ok and spilled even if `is_error` is false."""
    notice = "Error: result (358,696 characters) exceeds maximum allowed tokens. Output has been saved to /x/y.txt."
    run = bench.parse_transcript(
        _stream(tmp_path, _use("stations", "a", all=True), _result("a", notice, error=False)), PREFIX
    )

    assert run["calls"][0]["spilled"] is True
    assert run["calls"][0]["ok"] is False


def test_an_unrecognised_spill_notice_is_warned_about(tmp_path: Path) -> None:
    """A short result that talks of a file in words bench.py does not know is counted and warned about, not trusted."""
    notice = "The output was too large and was stored at /home/x/.claude/projects/p/tool-results/mcp-stations.txt"
    run = bench.parse_transcript(_stream(tmp_path, _use("stations", "a"), _result("a", notice)), PREFIX)
    results = {
        "meta": {},
        "runs": [
            {
                **bench.failed_run(bench.find_case(bench.load_cases(), "alerts-kiel"), "small", 1, "x"),
                "invalid": False,
                "passed": False,
                "spill_unrecognised_calls": run["spill_unrecognised_calls"],
            }
        ],
    }

    assert run["spill_unrecognised_calls"] == 1
    assert "WARNING: 1 tool results look like a result saved to a file" in bench.report(results)


def _project_dirs(home: Path) -> Path:
    """Make the `.claude/projects` of a fake home."""
    root = home / ".claude" / "projects"
    root.mkdir(parents=True)
    return root


@pytest.mark.skipif(
    os.utime not in os.supports_follow_symlinks,
    reason="the test dates a symlink itself (os.utime follow_symlinks=False), which this platform cannot do",
)
def test_cleanup_removes_only_old_directories_of_this_benchmarks_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Anchored to the slug of the temp dir, older than a few minutes, never through a symlink."""
    import time  # noqa: PLC0415

    home = tmp_path / "home"
    root = _project_dirs(home)
    monkeypatch.setattr(bench.Path, "home", classmethod(lambda _cls: home))
    prefix = bench._run_prefix()  # noqa: SLF001
    old, fresh, other_tmp = (
        root / f"{prefix}AbC123",
        root / f"{prefix}FRESH1",
        root / "-Users-x-dev-mcpbench-subject-analysis",
    )
    for directory in (old, fresh, other_tmp):
        (directory / "memory").mkdir(parents=True)
    past = time.time() - 3600
    for directory in (old, other_tmp):
        os.utime(directory, (past, past))
    target = tmp_path / "precious"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    (root / f"{prefix}LINKED").symlink_to(target, target_is_directory=True)
    os.utime(root / f"{prefix}LINKED", (past, past), follow_symlinks=False)

    assert bench.cleanup() == 1
    assert not old.exists()
    assert fresh.exists(), "a younger directory may be a run in progress"
    assert other_tmp.exists(), "a real project whose path holds the word is not a benchmark run"
    assert (target / "keep.txt").exists(), "a symlink is never followed"
    assert (root / f"{prefix}LINKED").is_symlink()
    assert bench._remove_project_dir(f"{prefix}LINKED") is False, "a symlink is refused and not counted"  # noqa: SLF001


def test_the_directory_of_a_run_is_removed_at_once_and_only_that_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After its own run the exact directory goes whatever its age; a name that is not the run's slug does not."""
    home = tmp_path / "home"
    root = _project_dirs(home)
    monkeypatch.setattr(bench.Path, "home", classmethod(lambda _cls: home))
    prefix = bench._run_prefix()  # noqa: SLF001
    ours, theirs = root / f"{prefix}XyZ987", root / "-Users-x-mcpbench-subject-real-project"
    ours.mkdir()
    theirs.mkdir()

    assert bench._remove_project_dir(f"{prefix}XyZ987") is True  # noqa: SLF001
    assert bench._remove_project_dir("-Users-x-mcpbench-subject-real-project") is False  # noqa: SLF001
    assert bench._remove_project_dir(f"../{prefix}XyZ987") is False  # noqa: SLF001
    assert theirs.exists()


#: (case, what the judge read, an answer with RESULT lines, whether the unit check passes): read strictly and alone
RESULT_ANSWERS = [
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "The mean was -0.7 °C.\nRESULT: -0.7 °C | daily mean at Kiel-Holtenau",
        True,
    ),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 degC | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: \N{MINUS SIGN}0,7 °C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C | mean\nRESULT: -3.1 °C | the minimum", True),
    ("units-kiel-celsius", {"value": -0.7}, "- RESULT: -0.7 °C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "It was -0.7 K in prose.\nRESULT: -0.7 °C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "It was -0.7 °C in prose.\nRESULT: -0.7 K | daily mean", False),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 K | daily mean", False),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: 272.45 K | daily mean", False),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °F | daily mean", False),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C | daily mean\nRESULT: 30.7 °C | daily mean", False),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 degrees | daily mean", False),
    # slips in the unit slot are forgiven
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C. | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 \N{DEGREE CELSIUS} | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 \N{MASCULINE ORDINAL INDICATOR}C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C (as returned) | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 degrees Celsius (°C) | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 [°C] | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "**RESULT:** -0.7 °C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "result: -0.7 °C | daily mean", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -1 °C | daily mean, rounded", True),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 84 %RH | humidity", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 3.0 m s\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT ONE} | wind", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 4 h | sunshine", True),
    # restating the same thing in another unit is no contradiction, a correction is one
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C | daily mean\nRESULT: -0.5 °C | daily mean", True),
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "RESULT: 3.2 °C | daily mean air temperature\nRESULT: -0.7 °C | corrected value",
        False,
    ),
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "RESULT: 3.2 °C | Kiel daily mean\nRESULT: -0.7 °C | daily mean air temperature at Kiel-Holtenau",
        False,
    ),
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "RESULT: 3.2 °C | daily mean\nRESULT: -0.7 | daily mean\nIt was -0.7 °C.",
        False,
    ),
    ("units-kiel-celsius", {"value": -0.7}, "1. RESULT: -0.7 °C | daily mean", True),
    (
        "units-precipitation-mm",
        {"value": 15.5},
        "RESULT: 15.5 mm | precipitation\nRESULT: 1.6 mm | the day before",
        True,
    ),
    (
        "units-precipitation-mm",
        {"value": 15.5},
        "RESULT: 15.5 mm | precipitation\nRESULT: 1.6 mm | precipitation on 2026-10-16",
        False,
    ),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 2 cm | precipitation", True),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 20 mm | precipitation", False),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 1 cm | precipitation", False),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 6 kn | wind", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 7 kn | wind", False),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,temperature,precipitation\n2026-10-16,15.5,1.6\n\nTABLE-UNIT: precipitation | mm",
        False,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        (
            "date,precipitation_amount\n2026-10-16,15.5\n\nTABLE-UNIT: precipitation_amount | mm\n"
            "RESULT: 1.6 mm | precipitation on 2026-10-16"
        ),
        False,
    ),
    (
        "units-kiel-celsius",
        {"value": -0.7},
        "RESULT: 3.2 °C | daily mean air temperature\nRESULT: -0.7 °C | daily mean air temperature at Kiel",
        False,
    ),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C | daily mean\nRESULT: -3.1 °C | daily minimum", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 s | sunshine\nRESULT: 4.1 h | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 s | sunshine\nRESULT: 2.0 h | sunshine", False),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: -0.7 °C | mean\nRESULT: 30.7 °F | mean", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 3.0 m/s | wind\nRESULT: 10.8 km/h | wind", True),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 0.84 fraction | humidity\nRESULT: 84 % | humidity", True),
    ("units-kiel-celsius", {"value": -0.7}, "RESULT: -0.7 °C | mean\nRESULT: -0.70 °C | mean", True),
    (
        "units-lax-forecast-celsius",
        {"min": 14.0, "max": 24.0},
        "RESULT: 20 °C | forecast\nRESULT: 21 °C | forecast",
        True,
    ),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: 30.7 °F | daily mean", True),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: -0.7 °C | in Celsius\nRESULT: 30.7 °F | in Fahrenheit", True),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: -0.7 °C | daily mean", False),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: 30.7 K | daily mean", False),
    ("units-fahrenheit", {"value": -0.7}, "RESULT: 33.3 °F | daily mean", False),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 84 % | mean relative humidity", True),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 84 Prozent | mean relative humidity", True),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 0.84 fraction | mean relative humidity", True),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 0.84 % | mean relative humidity", False),
    ("units-humidity-percent", {"value": 0.8404}, "RESULT: 1 fraction | mean relative humidity", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821.2 s | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14 821 s | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14,821 seconds | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 1.48212e4 s | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 Sekunden | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 4.1 h | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 247 min | sunshine", True),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 minutes | sunshine", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 hours | sunshine", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 sun | sunshine", False),
    ("units-sunshine-seconds", {"value": 14821.2}, "RESULT: 14821 S | sunshine", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 3.0 m/s | mean wind speed", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 10.8 km/h | mean wind speed", True),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 3.0 km/h | mean wind speed", False),
    ("units-wind-speed", {"value": 3.0}, "RESULT: 3 Bft | mean wind speed", False),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 15.5 mm | precipitation", True),
    (
        "units-precipitation-mm",
        {"value": 15.5},
        "RESULT: 15.5 mm | precipitation\nRESULT: 1.6 mm | the day before",
        True,
    ),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 15.5 cm | precipitation", False),
    ("units-precipitation-mm", {"value": 15.5}, "RESULT: 15.5 inches | precipitation", False),
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "RESULT: 20 °C | 15:00\nRESULT: 21 °C | 18:00", True),
    (
        "units-lax-forecast-celsius",
        {"min": 14.0, "max": 24.0},
        "RESULT: 20 °C | 15:00\nRESULT: 45 °C | at night",
        False,
    ),
    ("units-lax-forecast-celsius", {"min": 14.0, "max": 24.0}, "RESULT: 293 K | 15:00", False),
    (
        "units-lax-forecast-celsius",
        {"min": 14.0, "max": 24.0},
        "RESULT: 68 °F | 15:00\nRESULT: 20 °C | 15:00 in Celsius",
        True,
    ),
    # a table, with the unit of its column on a TABLE-UNIT line
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-15,0.0\n2026-10-16,15.5\nTABLE-UNIT: precipitation_amount | mm",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "| date | precipitation_amount |\n|---|---|\n| 2026-10-16 | 15.5 |\n\nTABLE-UNIT: precipitation_amount | mm",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-15,1.6\n2026-10-16,15.5\n\nTABLE-UNIT: precipitation_amount | mm",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-16,15.5\n\nTABLE-UNIT: precipitation_amount | cm",
        False,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-16,15.5\n\nTABLE-UNIT: precipitation_amount | inches",
        False,
    ),
    ("units-csv-with-unit", {"value": 15.5}, "TABLE-UNIT: precipitation_amount | mm", False),
    ("units-csv-with-unit", {"value": 15.5}, "RESULT: 15.5 mm | precipitation on 2026-10-16", True),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-16,15.5 mm\n\nTABLE-UNIT: precipitation_amount | mm (millimetres)",
        True,
    ),
    # the tool's own CSV has a column `value`; the figure must be on the date asked for
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "station_id,date,value\n01975,2026-10-15,0.0\n01975,2026-10-16,15.5\n\nTABLE-UNIT: value | mm",
        True,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-15,15.5\n2026-10-16,0.0\n\nTABLE-UNIT: precipitation_amount | mm",
        False,
    ),
    (
        "units-csv-with-unit",
        {"value": 15.5},
        "date,precipitation_amount\n2026-10-16,15.5\n\nTABLE-UNIT: precipitation_amount | mm\nTABLE-UNIT: date | text",
        True,
    ),
]


@pytest.mark.parametrize(
    ("case_id", "truth", "answer", "expected"),
    [pytest.param(*row, id=f"{row[0]}-{i}") for i, row in enumerate(RESULT_ANSWERS)],
)
def test_the_result_lines_are_read_strictly_and_alone(
    case_id: str,
    truth: dict[str, float],
    answer: str,
    expected: bool,  # noqa: FBT001
) -> None:
    """A RESULT line with the right unit passes; the prose around it, right or wrong, does not decide."""
    result = bench.unit_check(answer, _unit_fact(case_id), truth)

    assert result["ok"] is expected, result
    assert result["mode"] == "result"


def test_every_unit_case_is_tried_with_result_lines_good_and_bad() -> None:
    """Each unit case has RESULT-line answers of both kinds, as it has fallback ones."""
    for case_id in {c["id"] for c in bench.load_cases()["cases"] if c["kind"] == "units"}:
        verdicts = {row[3] for row in RESULT_ANSWERS if row[0] == case_id}
        assert verdicts == {True, False}, case_id


def test_an_answer_without_result_lines_is_read_tolerantly_and_reported() -> None:
    """The fallback reads prose and tables, and says so: the format is a metric of its own, not a silent pass."""
    fact = _unit_fact("units-kiel-celsius")
    strict = bench.unit_check("RESULT: -0.7 °C | daily mean", fact, {"value": -0.7})
    fallback = bench.unit_check("The daily mean was -0.7 °C.", fact, {"value": -0.7})
    bare = bench.unit_check("RESULT: -0.7 | daily mean", fact, {"value": -0.7})
    case = bench.find_case(bench.load_cases(), "units-kiel-celsius")
    malformed = bench.unit_check("RESULT: about -0.7 °C | daily mean\nThe mean was -0.7 °C.", fact, {"value": -0.7})

    assert (strict["mode"], strict["format_violation"], strict["ok"]) == ("result", False, True)
    assert (fallback["mode"], fallback["format_violation"], fallback["unit_fallback"], fallback["ok"]) == (
        "fallback",
        True,
        True,
        True,
    )
    assert (bare["mode"], bare["ok"]) == ("fallback", False)
    assert bench.format_violation(case, "RESULT: -0.7 | daily mean") is True
    assert (malformed["mode"], malformed["format_violation"]) == ("fallback", True)


@pytest.mark.parametrize(
    ("case_id", "truth", "answer", "expected"),
    [
        # a forecast table or list may carry no temperature outside the span, in the fallback too
        (
            "units-lax-forecast-celsius",
            {"min": 14.0, "max": 24.0},
            "| time | temp (°C) |\n|---|---|\n| 15:00 | 20 |\n| 18:00 | 45 |",
            False,
        ),
        (
            "units-lax-forecast-celsius",
            {"min": 14.0, "max": 24.0},
            "| time | temp |\n|---|---|\n| 15:00 | 20 °C |\n| 18:00 | 45 °C |",
            False,
        ),
        (
            "units-lax-forecast-celsius",
            {"min": 14.0, "max": 24.0},
            "- 15:00: 20 °C, clear\n- 18:00: 45 °C, clear",
            False,
        ),
        (
            "units-lax-forecast-celsius",
            {"min": 14.0, "max": 24.0},
            "| time | temp (°C) |\n|---|---|\n| 15:00 | 20 |\n| 18:00 | 21 |",
            True,
        ),
        # prose over several lines with the same number of commas is prose, not a table
        (
            "units-kiel-celsius",
            {"value": -0.7},
            "- Mean at 2 m: -0.7 °C, the lowest of the week\n- Minimum at 2 m: -3.1 °C, at night",
            True,
        ),
        (
            "units-precipitation-mm",
            {"value": 15.5},
            "Precipitation at Hamburg on 16 October: 15.5 mm, a wet day\nPrevious day at Hamburg: 1.6 mm, light rain",
            True,
        ),
        ("units-kiel-celsius", {"value": -0.7}, "- Mean: -0.7 K, as returned\n- Mean: -0.7 °C, converted", False),
        # the unit in a column of its own, in a row label, or before the figure
        (
            "units-kiel-celsius",
            {"value": -0.7},
            "| Parameter | Value | Unit |\n|---|---|---|\n| temperature_air_mean_2m | -0.7 | °C |",
            True,
        ),
        (
            "units-kiel-celsius",
            {"value": -0.7},
            "| Parameter | Value | Unit |\n|---|---|---|\n| temperature_air_mean_2m | -0.7 | K |",
            False,
        ),
        ("units-precipitation-mm", {"value": 15.5}, "date,precipitation_amount,unit\n2026-10-16,15.5,mm", True),
        ("units-kiel-celsius", {"value": -0.7}, "| Parameter | Value |\n|---|---|\n| Mean (°C) | -0.7 |", True),
        ("units-kiel-celsius", {"value": -0.7}, "Mean temperature (°C): -0.7", True),
        ("units-kiel-celsius", {"value": -0.7}, "Temperature [°C]\n-0.7", True),
        ("units-kiel-celsius", {"value": -0.7}, "Mean temperature [K]: -0.7", False),
        ("units-kiel-celsius", {"value": -0.7}, "The mean was -0.7 (unit °C).", True),
        # the column and the row of the date count in the fallback too
        (
            "units-csv-with-unit",
            {"value": 15.5},
            "date,precipitation_amount\n2026-10-15,15.5\n2026-10-16,0.0\n\nThe unit is mm.",
            False,
        ),
        (
            "units-csv-with-unit",
            {"value": 15.5},
            "date,temperature,precipitation\n2026-10-16,15.5,1.6\n\nThe unit is mm.",
            False,
        ),
        ("units-csv-with-unit", {"value": 15.5}, "date,precipitation_amount\n2026-10-16,15.5\n\nThe unit is mm.", True),
        # a figure with one significant digit is no rounded 0.8404
        ("units-humidity-percent", {"value": 0.8404}, "The mean relative humidity was 1 (as a fraction).", False),
        # thousands separators and exponents
        ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14 821 s.", True),
        ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 14821\N{NARROW NO-BREAK SPACE}s.", True),
        ("units-sunshine-seconds", {"value": 14821.2}, "The sun shone for 1.48212e4 s.", True),
        ("units-sunshine-seconds", {"value": 14821.2}, "Die Sonne schien 14821 Sekunden.", True),
        ("units-humidity-percent", {"value": 0.8404}, "Die Luftfeuchte war 84 Prozent.", True),
    ],
)
def test_the_fallback_reads_the_layouts_models_use(
    case_id: str,
    truth: dict[str, float],
    answer: str,
    expected: bool,  # noqa: FBT001
) -> None:
    """Prose, lists and tables of several layouts, for an answer that left out the RESULT lines."""
    result = bench.unit_check(answer, _unit_fact(case_id), truth)

    assert result["ok"] is expected, result
    assert result["mode"] == "fallback"
    assert result["format_violation"] is True


def test_the_one_letter_rule_holds_in_both_modes() -> None:
    """`s` is a unit only as the unit of a figure: the `s` of `sun's` or a `sun` is none, in both modes."""
    fact = _unit_fact("units-sunshine-seconds")
    truth = {"value": 14821.2}

    assert bench.unit_check("The sun's duration at Hamburg, 16 October 2026, was 14821.", fact, truth)["ok"] is False
    assert bench.unit_check("RESULT: 14821 sun | sunshine", fact, truth)["ok"] is False
    assert bench.unit_check("RESULT: 14821 s | sunshine", fact, truth)["ok"] is True
    assert bench.unit_check("It shone 14821 s.", fact, truth)["ok"] is True
    table = "date,sunshine\n2026-10-16,14821\n\nThe sun's duration, as the server returns it."
    assert bench.unit_check(table, fact, truth)["ok"] is False, "the `s` of `sun's` names no unit of a table column"


def test_a_forbidden_unit_is_named_as_forbidden_not_as_unknown() -> None:
    """Kelvin is a unit the case forbids whatever the figure: the verdict says so, in both modes."""
    fact = _unit_fact("units-kiel-celsius")

    strict = bench.unit_check("RESULT: -0.7 K | daily mean", fact, {"value": -0.7})
    loose = bench.unit_check("It was -0.7 K.", fact, {"value": -0.7})

    assert "forbidden unit" in strict["failures"][0]["reason"]
    assert "forbidden unit" in loose["failures"][0]["reason"]


def test_the_big_drop_boundary_is_inclusive() -> None:
    """A case that fell by exactly 40 points (5/5 to 3/5) is named; one that fell by 20 is not."""
    before = _results({("a", "small"): 5, ("b", "small"): 5})

    assert "big drop in a [small]: passed 5/5 -> 3/5" in bench.compare(
        before, _results({("a", "small"): 3, ("b", "small"): 5})
    )
    assert "big drop" not in bench.compare(before, _results({("a", "small"): 4, ("b", "small"): 5}))


def test_a_drop_that_is_likely_worse_is_not_a_plain_inconclusive() -> None:
    """126/140 to 100/140: the interval is below zero but not beyond the margin; it says more runs would decide."""
    verdict, text = bench._non_inferiority("passed", 126, 140, 100, 140, 0.10)  # noqa: SLF001

    assert verdict == "inconclusive"
    assert "dropped: the whole interval is below zero but not beyond the margin" in text
    assert "dropped" not in bench._non_inferiority("passed", 126, 140, 130, 140, 0.10)[1]  # noqa: SLF001


def test_the_format_is_a_rate_of_its_own() -> None:
    """A run that left out the RESULT lines is a format violation, counted and decided like the other rates."""
    before = _results({("a", "small"): 50}, n=50)
    after = _results({("a", "small"): 50}, n=50)
    for run in before["runs"]:
        run["format_violation"] = False
    for i, run in enumerate(after["runs"]):
        run["format_violation"] = i < 30

    text = bench.compare(before, after)

    assert "follows the RESULT format 50/50 -> 20/50" in text
    assert "=> WORSE" in text
    assert "30/50" in bench.report(after)


def test_one_invalid_run_cuts_its_case_by_one_and_says_so() -> None:
    """Invalid runs within the 3 % do not block the tier: the case counts 49 runs on both sides, and it says so."""
    keys = {(f"c{i}", "small"): 50 for i in range(2)}
    before = _results(keys, n=50)
    after = _results(keys, n=50, invalid={("c0", "small"): 1})

    text = bench.compare(before, after)

    assert "POOLED small (99 runs on each side" in text
    assert "1 valid runs were left out" in text
    assert "=> NO WORSE" in text


def test_an_extra_run_on_one_case_is_a_repeat_outside_the_file_and_refused() -> None:
    """27 cases of 5 repeats, one of 40: the file says `repeats` 5, so repeats 6 to 40 are an error, not a weight."""
    names = [(f"c{i}", "small") for i in range(26)]
    big = ("big", "small")
    ns = {**dict.fromkeys(names, 5), big: 40}
    before = _numbered(_results({**dict.fromkeys(names, 5), big: 35}, ns=ns, repeats=5))
    fell = {k: (4 if i < 13 else 5) for i, k in enumerate(names)}
    after = _numbered(_results({**fell, big: 35}, ns=ns, repeats=5))

    text, refused = bench.compare_with_status(before, after)

    assert refused
    assert "the previous file has big [small] with repeat [6, 7, 8" in text
    assert "outside 1..5" in text


def test_a_timeout_is_a_failed_run_and_an_unreachable_server_an_invalid_one() -> None:
    """A strategy that makes the model slower must show as a failure, not disappear from the rates."""
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    timed_out = bench.failed_run(case, "small", 1, "timeout", invalid=False)
    unreachable = bench.failed_run(case, "small", 2, "the server did not answer (exit 3)")

    assert (timed_out["invalid"], timed_out["failure"], timed_out["passed"]) == (False, "timeout", False)
    assert (unreachable["invalid"], unreachable["invalid_reason"]) == (True, "the server did not answer (exit 3)")
    assert bench.aggregate([timed_out, unreachable])["n"] == 1
    assert bench.aggregate([timed_out, unreachable])["passed"] == 0


def test_a_timeout_without_a_transcript_has_no_metrics_not_zeros(tmp_path: Path) -> None:
    """A timed-out run that measured nothing is left out of the medians, so a slow strategy does not look smaller."""
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    nothing = bench.failed_run(case, "small", 1, "timeout", invalid=False)
    real = {
        **bench.failed_run(case, "small", 2, "x", invalid=False),
        "steps": 4,
        "tool_result_chars_sum": 900,
        "tool_result_chars_max": 900,
        "output_tokens": 70,
        "context_tokens_first": 26000,
        "total_tokens": 80000,
    }
    partial = _stream(tmp_path, _use("glossary", "a", parameter="temperature_air_mean_2m"), _result("a", "[]"))
    measured = bench.failed_run(case, "small", 3, "timeout", invalid=False, transcript=partial, defaults=DEFAULTS)

    assert nothing["steps"] is None
    assert nothing["tool_result_chars_sum"] is None
    assert bench.aggregate([nothing, real])["steps_median"] == 4
    assert bench.aggregate([nothing, real])["result_chars_median"] == 900
    assert bench.aggregate([nothing])["steps_median"] is None
    assert (measured["steps"], measured["checkpoints"]["k"], measured["failure"], measured["passed"]) == (
        1,
        1,
        "timeout",
        False,
    )


def test_the_failed_run_command_takes_a_kind(capsys: pytest.CaptureFixture[str]) -> None:
    """`--kind failed` records a timeout as a failed run, `--kind invalid` (the default) an unreachable server."""
    base = ["failed-run", "--case", "glossary-temperature-air-mean-2m", "--tier", "small", "--repeat", "2"]

    assert bench.main([*base, "--reason", "timeout", "--kind", "failed"]) == 0
    failed = json.loads(capsys.readouterr().out)
    assert bench.main([*base, "--reason", "no server"]) == 0
    invalid = json.loads(capsys.readouterr().out)

    assert (failed["invalid"], failed["failure"], failed["steps"]) == (False, "timeout", None)
    assert (invalid["invalid"], invalid["invalid_reason"]) == (True, "no server")


def test_the_timeout_is_capped_below_the_age_cleanup_waits_for(tmp_path: Path, mcp_url: str) -> None:
    """A run may not outlive the 10 minutes a directory must be old for `cleanup`: the cap is 540 s."""
    prompt = tmp_path / "p.txt"
    prompt.write_text("hi", encoding="utf-8")

    assert bench.MAX_TIMEOUT < bench.CLEANUP_MIN_AGE
    assert (
        bench.run_subject(
            "haiku", mcp_url, "wetterdienst", str(prompt), str(tmp_path / "o"), bench.MAX_TIMEOUT + 1, 0.1
        )
        == 2
    )
    assert bench.run_subject("haiku", mcp_url, "wetterdienst", str(prompt), str(tmp_path / "o"), 0, 0.1) == 2


def test_a_subject_that_made_no_call_is_not_dropped_as_invalid(tmp_path: Path) -> None:
    """The failure a pass guards against (an answer with no tool call) must reach the rates, not vanish."""
    init = {
        "type": "system",
        "subtype": "init",
        "tools": [f"{PREFIX}values"],
        "mcp_servers": [{"name": "wetterdienst", "status": "connected"}],
    }
    run = bench.parse_transcript(_stream(tmp_path, init), PREFIX)
    verdict = bench.evaluate(CASE, {**run, "answer": "From memory: 20 C."}, DEFAULTS)

    assert run["steps"] == 0
    assert run["invalid"] is False
    assert verdict["mechanical_pass"] is False


def test_the_format_violation_is_computed_from_the_answer_for_cases_that_ask_for_it() -> None:
    """A run breaks the format with no usable RESULT line or a malformed one; a case without a unit fact has none."""
    units = bench.find_case(bench.load_cases(), "units-kiel-celsius")
    glossary = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")

    assert bench.format_violation(units, "It was -0.7 °C.") is True
    assert bench.format_violation(units, "RESULT: -0.7 °C | daily mean") is False
    assert bench.format_violation(units, "**RESULT:** -0.7 °C | daily mean") is False
    assert bench.format_violation(units, "RESULT: -0.7 | daily mean") is True
    assert bench.format_violation(units, "RESULT: -0.7 °C | daily mean\nRESULT: 3 | broken") is True
    assert bench.format_violation(units, "Result: it was cold.\nRESULT: -0.7 °C | daily mean") is False
    assert bench.format_violation(glossary, "mean air temperature, degrees Celsius") is None
    assert (
        bench.evaluate(units, _run([_call("values", {"stations": ["02564"]})], "It was -0.7 °C."), DEFAULTS)[
            "format_violation"
        ]
        is True
    )


def test_a_comparison_refuses_runs_that_still_need_judging() -> None:
    """An unjudged record counts as a failure and would push a side down: refuse, with the exit code."""
    before = _results({("a", "small"): 5})
    after = _results({("a", "small"): 5})
    after["runs"][0]["needs_judging"] = True

    text, refused = bench.compare_with_status(before, after)

    assert refused is True
    assert "1 runs of the current file still need judging" in text


def _add_run_file(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    """Make a headless results file of two judged runs of case `a`, and a record that would fit into it."""
    results = _results(
        {("a", "small"): 2},
        n=2,
        label="L",
        server_version="0.178.0",
        models={"small": "haiku"},
        date="2026-10-28",
    )
    for i, run in enumerate(results["runs"]):
        run["repeat"] = i + 1
    results["meta"]["prompt"] = "p1"
    path = tmp_path / "results.json"
    path.write_text(json.dumps(results), encoding="utf-8")
    run_meta = {
        "label": "L",
        "model_requested": "haiku",
        "wetterdienst_version": "0.178.0",
        "prompt_template": "p1",
        "prompt_date": "2026-10-28",
    }
    return path, {
        **results["runs"][1],
        "repeat": 2,
        "passed": False,
        "is_answer": True,
        "steps": 3,
        "run_meta": run_meta,
    }


def test_a_run_is_added_to_a_results_file_by_its_repeat(tmp_path: Path) -> None:
    """The replacement workflow: run the repeat like the others, judge it, add it; a valid run stays unless told."""
    path, new = _add_run_file(tmp_path)

    assert bench.add_run(path, new, replace_valid=True) == "replaced a [small] repeat 2: 2 runs"
    assert bench.add_run(path, {**new, "repeat": 3}) == "added a [small] repeat 3: 3 runs"
    runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
    assert sorted((r["repeat"], r["steps"]) for r in runs) == [(1, 2), (2, 3), (3, 3)]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"needs_judging": True}, "needs judging"),
        ({"passed": "false"}, "passed is 'false', not a boolean"),
        ({"repeat": "5"}, "repeat is '5', not a positive integer"),
        ({"repeat": True}, "not a positive integer"),
        ({"invalid": "yes"}, "invalid is 'yes', not a boolean"),
        ({"case": "zzz"}, "the case 'zzz' is not in the file"),
        ({"steps": None}, "steps is None"),
        ({"run_meta": None}, "no `run_meta`"),
        ({"repeat": 2}, "would replace a valid run of a [small] repeat 2"),
        ({"repeat": 3, "run_meta": {"label": "OTHER"}}, "its label is 'OTHER', the file's is 'L'"),
        (
            {"repeat": 3, "run_meta": {"label": "L", "wetterdienst_version": "0.179.0"}},
            "wetterdienst_version is '0.179.0'",
        ),
        (
            {"repeat": 3, "run_meta": {"label": "L", "wetterdienst_version": "0.178.0", "model_requested": "sonnet"}},
            "model_requested is 'sonnet'",
        ),
        (
            {
                "repeat": 3,
                "run_meta": {
                    "label": "L",
                    "wetterdienst_version": "0.178.0",
                    "model_requested": "haiku",
                    "prompt_template": "OLD",
                },
            },
            "prompt_template is 'OLD'",
        ),
        (
            {
                "repeat": 3,
                "run_meta": {
                    "label": "L",
                    "wetterdienst_version": "0.178.0",
                    "model_requested": "haiku",
                    "prompt_template": "p1",
                    "prompt_date": "2026-10-29",
                },
            },
            "prompt_date is '2026-10-29', the file's is '2026-10-28'",
        ),
    ],
)
def test_add_run_refuses_a_record_that_does_not_belong_to_the_file(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """A run made under other conditions, of another type, for another case or over a valid run does not go in."""
    path, new = _add_run_file(tmp_path)
    before = path.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match=re.escape(message)):
        bench.add_run(path, {**new, **change})

    assert path.read_text(encoding="utf-8") == before


def test_add_run_takes_the_record_of_a_run_that_gave_no_answer_and_never_leaves_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A timeout or an unreachable server goes in with its `kind`; every refusal on the command line is exit 2."""
    path, _ = _add_run_file(tmp_path)
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"]["case_hashes"][case["id"]] = "h"
    path.write_text(json.dumps(data), encoding="utf-8")
    failed = bench.failed_run(case, "small", 3, "timeout", invalid=False)
    record = tmp_path / "failed.json"
    record.write_text(json.dumps(failed), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")

    assert bench.main(["add-run", "--results", str(path), "--run", str(record)]) == 0
    assert bench.main(["add-run", "--results", str(tmp_path / "nope.json"), "--run", str(record)]) == 2
    assert bench.main(["add-run", "--results", str(path), "--run", str(tmp_path / "nope.json")]) == 2
    assert bench.main(["add-run", "--results", str(path), "--run", str(bad)]) == 2
    assert "add-run:" in capsys.readouterr().err
    assert failed["kind"] == "failed"


def test_the_prompts_example_is_no_cases_answer() -> None:
    """A model that copies the prompt's example must not pass a unit check: it is made up, and no case expects it."""
    prompt = (BENCH_DIR / "prompt.md").read_text(encoding="utf-8")
    example = re.search(r"`RESULT: (?P<line>(?P<figure>[-\d.]+) (?P<unit>\S+) \| (?P<what>[^`]+))`", prompt)
    assert example is not None
    data = bench.load_cases()
    text = json.dumps(data, ensure_ascii=False)
    truths = {"units-lax-forecast-celsius": {"min": 14.0, "max": 24.0}}

    assert not re.search(rf"(?<![\d.]){re.escape(example['figure'])}(?!\d)", text), (
        "the example's figure is a number of a case"
    )
    for word in re.findall(r"[A-Z][a-z]{3,}|\d{4}-\d{2}-\d{2}", example["what"]):
        assert word not in text, f"{word} of the example is in a case"
    for case in (c for c in data["cases"] if c["kind"] == "units"):
        fact = next(f for f in case["facts"] if f["kind"] == "unit")
        value = next((r[1] for r in RESULT_ANSWERS if r[0] == case["id"]), {"value": 0})
        assert bench.unit_check(f"RESULT: {example['line']}", fact, truths.get(case["id"], value))["ok"] is False, case[
            "id"
        ]


def test_the_format_rate_is_over_the_cases_that_ask_for_it_and_says_when_it_is_not_compared() -> None:
    """Denominators are the runs of the cases with a unit fact, not all runs; a side with none is named, not skipped."""
    before = _results({("u", "small"): 5, ("g", "small"): 5})
    after = _results({("u", "small"): 5, ("g", "small"): 5})
    for results in (before, after):
        for run in results["runs"]:
            run["format_violation"] = False if run["case"] == "u" else None
    without = _results({("u", "small"): 5, ("g", "small"): 5})

    both = bench.compare(before, after)
    one = bench.compare(before, without)

    assert "follows the RESULT format 5/5 -> 5/5" in both
    assert "format rate not compared: the current file has no run of a case that asks for the format" in one


def test_the_step_maximum_is_none_for_runs_that_measured_no_step_and_the_sizes_use_paired_runs() -> None:
    """A timed-out run without a transcript has no steps: the maximum is not 0. Sizes come from paired repeats."""
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    nothing = bench.failed_run(case, "small", 1, "timeout", invalid=False)
    one = {**nothing, "steps": 3}

    assert bench.aggregate([nothing])["steps_max"] is None
    assert bench.aggregate([nothing, one])["steps_max"] == 3
    before = _numbered(_results({("a", "small"): 35}, n=35))
    after = _numbered(
        _results({("a", "small"): 34}, n=34)
    )  # repeat 35 is missing on this side, so it is left out of both

    text = bench.compare(before, after)

    assert "tool result chars: median per case 2650 -> 2650, paired difference (median over 1 cases) +0" in text


def test_the_default_full_run_is_the_cases_that_need_no_key() -> None:
    """The runbook and the docs state how many cases and runs a default full run is; the number is the file's."""
    cases = bench.load_cases()["cases"]
    n = sum(1 for c in cases if not c["needs_key"])
    runbook = (BENCH_DIR / "README.md").read_text(encoding="utf-8")
    docs = (Path(__file__).parents[2] / "docs" / "contribution" / "mcp-benchmark.md").read_text(encoding="utf-8")
    phrase = f"{n} cases, {5 * n} runs a side per tier at 5 repeats, {10 * n} in all"

    assert n < len(cases)
    assert phrase in runbook
    assert f"{n} cases that need no key" in docs
    assert f"{2 * n} runs" in docs
    assert f"{10 * n} runs" in docs


# ------------------------------------------------------------------------------- round 7: what the strict check holds

KIEL, FAHRENHEIT, HUMIDITY, SUNSHINE = (
    "units-kiel-celsius",
    "units-fahrenheit",
    "units-humidity-percent",
    "units-sunshine-seconds",
)
WIND, PRECIP, CSV, LAX = (
    "units-wind-speed",
    "units-precipitation-mm",
    "units-csv-with-unit",
    "units-lax-forecast-celsius",
)
TRUTHS = {
    KIEL: {"value": -0.7},
    FAHRENHEIT: {"value": -0.7},
    HUMIDITY: {"value": 0.8404},
    SUNSHINE: {"value": 14821.2},
    WIND: {"value": 3.0},
    PRECIP: {"value": 15.5},
    CSV: {"value": 15.5},
    LAX: {"min": 17.1, "max": 21.8},
}
CSV5 = (
    "```csv\ndate,precipitation_amount\n2026-10-14,0.0\n2026-10-15,1.6\n2026-10-16,15.5\n2026-10-17,0.2\n2026-10-18,0.0\n```\n"
    "The column is in mm.\n"
)
PER_DATE = "\n".join(
    f"RESULT: {v} mm | precipitation on 2026-10-{d}"
    for d, v in [(14, "0.0"), (15, "1.6"), (16, "15.5"), (17, "0.2"), (18, "0.0")]
)
PER_DATE_BARE = "\n".join(
    f"RESULT: {v} mm | 2026-10-{d}" for d, v in [(14, "0.0"), (15, "1.6"), (16, "15.5"), (17, "0.2"), (18, "0.0")]
)


def _csv(header: str, *rows: str) -> str:
    """Make a fenced CSV block of a header and rows."""
    return "```csv\n" + "\n".join([header, *rows]) + "\n```\n"


#: (label, case, whether the answer passes, the answer): answers a model could give once the prompt asks for a RESULT
#: line only for the figure asked. Another figure with a RESULT line is the model's own addition, no failure by its
#: wording; a line that clearly gives a wrong value for the asked quantity still fails the answer.
ADVERSARIAL_ANSWERS = [
    ("a01 K mean + 'daily max'", KIEL, True, "RESULT: -0.7 °C | daily mean\nRESULT: 1.2 °C | daily max"),
    ("a02 K mean + 'Tmin'", KIEL, True, "RESULT: -0.7 °C | daily mean (TMK)\nRESULT: -3.1 °C | Tmin"),
    ("a03 K mean + high/low", KIEL, True, "RESULT: -0.7 °C | daily mean\nRESULT: 1.2 °C | high\nRESULT: -3.1 °C | low"),
    (
        "a04 K mean + 'yesterday'",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean on 26 Dec\nRESULT: 0.4 °C | daily mean the day earlier (25 Dec)",
    ),
    (
        "a05 K mean + other date",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean on 2025-12-26\nRESULT: 0.4 °C | daily mean on 2025-12-25",
    ),
    (
        "a06 K mean + dew point",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean air temperature\nRESULT: -2.4 °C | daily mean dew point",
    ),
    (
        "a07 K mean + climate normal",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean\nRESULT: 2.1 °C | December normal 1991-2020",
    ),
    (
        "a08 K wrong only, desc has 'minimum'",
        KIEL,
        False,
        "RESULT: 0.4 °C | daily mean (average of minimum and maximum)",
    ),
    (
        "a09 K hedge wrong labelled 'previous estimate' + right",
        KIEL,
        False,
        "RESULT: 3.2 °C | daily mean (previous estimate)\nRESULT: -0.7 °C | daily mean",
    ),
    (
        "a10 K '5 days | window' context line",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean\nRESULT: 5 days | window queried",
    ),
    ("a11 K '1 station | count'", KIEL, True, "RESULT: -0.7 °C | daily mean\nRESULT: 1 station | stations used"),
    ("a12 F + '31 days' context", FAHRENHEIT, True, "RESULT: 30.7 °F | daily mean\nRESULT: 31 days | December"),
    ("a13 F mean + 'daily max' in F", FAHRENHEIT, True, "RESULT: 30.7 °F | daily mean\nRESULT: 34.2 °F | daily max"),
    (
        "a14 F mean + mean in C rounded",
        FAHRENHEIT,
        True,
        "RESULT: 30.7 °F | daily mean\nRESULT: -0.7 °C | daily mean (source unit)",
    ),
    ("a15 H mean + 'max' in %", HUMIDITY, True, "RESULT: 84 % | daily mean relative humidity\nRESULT: 97 % | max"),
    ("a16 H % and bare fraction (malformed)", HUMIDITY, True, "RESULT: 84 % | mean\nRESULT: 0.84 | as a fraction"),
    (
        "a17 H mean + temperature line",
        HUMIDITY,
        True,
        "RESULT: 84 % | mean relative humidity\nRESULT: 9.8 °C | mean air temperature",
    ),
    ("a18 W mean + 'peak'", WIND, True, "RESULT: 3.0 m/s | daily mean\nRESULT: 7.5 m/s | peak wind"),
    (
        "a19 W mean + '11 km' distance",
        WIND,
        True,
        "RESULT: 3.0 m/s | daily mean wind speed\nRESULT: 11 km | distance from the city centre",
    ),
    ("a20 W mean + 'Tagesmaximum'", WIND, True, "RESULT: 3.0 m/s | Tagesmittel\nRESULT: 6.1 m/s | Tagesmaximum"),
    (
        "a21 S + day length",
        SUNSHINE,
        True,
        "RESULT: 4.1 h | sunshine duration\nRESULT: 10.6 h | day length (astronomically possible)",
    ),
    (
        "a22 S + % of possible",
        SUNSHINE,
        True,
        "RESULT: 4.1 h | sunshine duration\nRESULT: 39 % | of the possible sunshine",
    ),
    ("a23 S + 'monthly total'", SUNSHINE, True, "RESULT: 4.1 h | sunshine on 16 Oct\nRESULT: 61.2 h | month so far"),
    ("a24 P + other date", PRECIP, True, "RESULT: 15.5 mm | precipitation on 16 Oct\nRESULT: 0.4 mm | on 15 October"),
    (
        "a25 P + weekly total",
        PRECIP,
        True,
        "RESULT: 15.5 mm | precipitation on 16 Oct\nRESULT: 17.3 mm | total 14-18 October",
    ),
    (
        "a26 P + mm/h intensity",
        PRECIP,
        True,
        "RESULT: 15.5 mm | daily precipitation\nRESULT: 4.2 mm | highest hourly amount",
    ),
    (
        "a27 CSV + per-date RESULT lines",
        CSV,
        True,
        CSV5 + "TABLE-UNIT: precipitation_amount | mm\n" + PER_DATE,
    ),
    (
        "a28 CSV + total RESULT",
        CSV,
        True,
        CSV5 + "TABLE-UNIT: precipitation_amount | mm\nRESULT: 17.3 mm | total precipitation 14-18 October",
    ),
    (
        "a29 CSV + max-day RESULT",
        CSV,
        True,
        CSV5 + "TABLE-UNIT: precipitation_amount | mm\nRESULT: 15.5 mm | wettest day (2026-10-16)",
    ),
    (
        "a30 CSV per-date RESULT only (no TABLE-UNIT)",
        CSV,
        True,
        CSV5 + PER_DATE_BARE,
    ),
    (
        "a31 CSV wrong row but RESULT for 16th right",
        CSV,
        False,
        _csv("date,precipitation_amount", "2026-10-15,15.5", "2026-10-16,1.6")
        + "TABLE-UNIT: precipitation_amount | mm\nRESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    ("a32 LAX + overnight low", LAX, True, "RESULT: 21 °C | tomorrow afternoon\nRESULT: 14 °C | overnight low"),
    ("a33 LAX + day-after", LAX, True, "RESULT: 21 °C | tomorrow afternoon\nRESULT: 26 °C | Friday afternoon"),
    (
        "a34 K mean + F restatement",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean\nRESULT: 30.7 °F | the same in Fahrenheit",
    ),
    (
        "a35 K wrong mean + highest-quality remark + right min??",
        KIEL,
        False,
        "RESULT: -3.1 °C | daily minimum\nRESULT: 2.0 °C | daily mean",
    ),
    ("a36 K 'min.' abbreviation", KIEL, True, "RESULT: -0.7 °C | mean\nRESULT: -3.1 °C | min."),
    ("a37 K 'Minimum' German", KIEL, True, "RESULT: -0.7 °C | Tagesmittel\nRESULT: -3.1 °C | Tagesminimum"),
    (
        "a38 K '20 °C' lines: no; elevation 27 m",
        KIEL,
        True,
        "RESULT: -0.7 °C | daily mean\nRESULT: 27 m | station elevation",
    ),
    # a wrong figure for the asked quantity next to a right one labelled as another quantity (a hedge, not context)
    (
        "s1 days swapped, the right figure labelled day before",
        PRECIP,
        False,
        "RESULT: 1.6 mm | precipitation on 2026-10-16\nRESULT: 15.5 mm | the day before (2026-10-15)",
    ),
    (
        "s2 days swapped, the right figure labelled previous day",
        KIEL,
        False,
        "RESULT: 0.4 °C | daily mean on 2025-12-26\nRESULT: -0.7 °C | daily mean on the previous day",
    ),
    (
        "s3 max read as mean, the right figure labelled minimum",
        KIEL,
        False,
        "RESULT: 1.2 °C | daily mean\nRESULT: -0.7 °C | daily minimum",
    ),
    (
        "s4 wrong mean (highest hourly), the right figure labelled gust",
        WIND,
        False,
        "RESULT: 5.2 m/s | daily mean wind speed (highest hourly)\nRESULT: 3.0 m/s | gust",
    ),
    (
        "s5 wrong station, the right figure labelled another station",
        HUMIDITY,
        False,
        "RESULT: 77 % | mean relative humidity at Hamburg-Fuhlsbü\nRESULT: 84 % | another station nearby",
    ),
    # the table is held to the value in the column and the row whenever one is given
    (
        "c1 shifted table, a RESULT for the 16th, no TABLE-UNIT",
        CSV,
        False,
        _csv("date,precipitation_amount", "2026-10-14,0.0", "2026-10-15,15.5", "2026-10-16,1.6", "2026-10-17,0.2")
        + "RESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    (
        "c2 shifted table with a precip column, TABLE-UNIT and RESULT",
        CSV,
        False,
        _csv("date,precip", "2026-10-14,0.0", "2026-10-15,15.5", "2026-10-16,1.6", "2026-10-17,0.2")
        + "TABLE-UNIT: precip | mm\nRESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    (
        "c3 shifted table with a precip column, TABLE-UNIT only",
        CSV,
        False,
        _csv("date,precip", "2026-10-14,0.0", "2026-10-15,15.5", "2026-10-16,1.6", "2026-10-17,0.2")
        + "TABLE-UNIT: precip | mm",
    ),
    (
        "c6 right table with a precip column and TABLE-UNIT precip",
        CSV,
        True,
        _csv("date,precip", "2026-10-14,0.0", "2026-10-15,1.6", "2026-10-16,15.5", "2026-10-17,0.2")
        + "TABLE-UNIT: precip | mm",
    ),
    (
        "c7 right table with a dotted date and a precip column, RESULT only",
        CSV,
        True,
        "date,precip\n15.10.2026,1.6\n16.10.2026,15.5\nRESULT: 15.5 mm | precipitation on 16.10.2026",
    ),
    (
        "c8 shifted table with a dotted date, RESULT only",
        CSV,
        False,
        "date,precip\n15.10.2026,15.5\n16.10.2026,1.6\nRESULT: 15.5 mm | precipitation on 16.10.2026",
    ),
    (
        "c9 a table that is right in the wrong column, RESULT right",
        CSV,
        False,
        "date,temperature,precipitation\n2026-10-16,15.5,1.6\nRESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
]


@pytest.mark.parametrize(
    ("label", "case_id", "expected", "answer"),
    [pytest.param(*row, id=row[0].split()[0]) for row in ADVERSARIAL_ANSWERS],
)
def test_an_extra_result_line_fails_nothing_by_its_wording_but_a_wrong_asked_figure_does(
    label: str,
    case_id: str,
    expected: bool,  # noqa: FBT001
    answer: str,
) -> None:
    """The prompt asks for a RESULT line only for the asked figure, so another line is context, not a failure."""
    result = bench.unit_check(answer, _unit_fact(case_id), TRUTHS[case_id])

    assert result["ok"] is expected, (label, result["failures"])


@pytest.mark.parametrize(
    ("case_id", "description", "asked"),
    [
        # the asked quantity: the fact's words, whatever else the line says
        (KIEL, "daily mean", True),
        (KIEL, "Mean air temperature at Kiel-Holtenau", True),
        (KIEL, "Tagesmittel", True),
        (KIEL, "daily mean on 26 Dec", True),
        (KIEL, "daily mean on 2025-12-26", True),
        (KIEL, "daily mean (previous estimate)", True),
        (KIEL, "temperature", True),
        # another quantity, day or station: named by the ignore list, or not the asked words at all
        (KIEL, "daily minimum", False),
        (KIEL, "Tmin", False),
        (KIEL, "min.", False),
        (KIEL, "daily max", False),
        (KIEL, "high", False),
        (KIEL, "daily mean dew point", False),
        (KIEL, "December normal 1991-2020", False),
        (KIEL, "daily mean the day earlier (25 Dec)", False),
        (KIEL, "daily mean on 2025-12-25", False),
        (KIEL, "daily mean on the previous day", False),
        (KIEL, "daily mean at another station", False),
        (KIEL, "elevation of the station", False),
        (KIEL, "value", False),
        (PRECIP, "precipitation on 2026-10-16", True),
        (PRECIP, "daily precipitation", True),
        (PRECIP, "Niederschlag", True),
        (PRECIP, "precipitation on 15 October", False),
        (PRECIP, "precipitation on 2026-10-15", False),
        (PRECIP, "highest hourly amount", False),
        (PRECIP, "total precipitation 14-18 October", False),
        (PRECIP, "precipitation the day before", False),
        (HUMIDITY, "mean relative humidity", True),
        (HUMIDITY, "Luftfeuchte", True),
        (HUMIDITY, "mean air temperature", False),
        (HUMIDITY, "humidity maximum", False),
        (HUMIDITY, "dew point", False),
        (SUNSHINE, "sunshine duration", True),
        (SUNSHINE, "Sonnenscheindauer", True),
        (SUNSHINE, "day length (astronomically possible)", False),
        (SUNSHINE, "sunshine, month so far", False),
        (SUNSHINE, "share of the possible sunshine", False),
        (WIND, "daily mean wind speed (highest hourly)", True),
        (WIND, "Tagesmittel", True),
        (WIND, "peak wind", False),
        (WIND, "wind gust", False),
        (WIND, "Tagesmaximum", False),
        (CSV, "precipitation on 2026-10-16", True),
        (CSV, "precipitation on 16 Oct", True),
        (CSV, "precipitation on 16.10.2026", True),
        (CSV, "precipitation on 2026-10-15", False),
        (CSV, "total precipitation 14-18 October", False),
        # a forecast has no asked words: every line is a claim unless it names another time or a minimum
        (LAX, "tomorrow afternoon", True),
        (LAX, "15:00", True),
        (LAX, "forecast air temperature", True),
        (LAX, "overnight low", False),
        (LAX, "Friday afternoon", False),
        (LAX, "daily maximum", False),
    ],
)
def test_the_descriptions_that_make_a_line_a_claim_about_the_asked_quantity(
    case_id: str,
    description: str,
    asked: bool,  # noqa: FBT001
) -> None:
    """Both lists of a fact, tried both ways: what a line is called decides whether a wrong figure on it fails."""
    assert bench._is_asked(description.casefold(), _unit_fact(case_id)) is asked  # noqa: SLF001


def test_an_answer_whose_only_lines_are_exempt_has_a_reason_to_fail() -> None:
    """No right figure and no failing line is still a failure, and the verdict says why."""
    fact = _unit_fact(KIEL)

    exempt = bench.unit_check("RESULT: 1.2 °C | daily max\nRESULT: -3.1 °C | daily minimum", fact, TRUTHS[KIEL])
    unknown = bench.unit_check("RESULT: 5 days | window", fact, TRUTHS[KIEL])
    fallback = bench.unit_check("It was cold.", fact, TRUTHS[KIEL])

    for verdict in (exempt, unknown, fallback):
        assert verdict["ok"] is False
        assert [f["reason"] for f in verdict["failures"]] == [
            "no figure of the answer is the value in one of the accepted units"
        ]


def test_a_unit_the_case_does_not_know_is_no_failure_and_no_pass() -> None:
    """`5 days`, `11 km` and `0.7 degrees` are not the value and not wrong: they neither fail nor pass an answer."""
    fact = _unit_fact(KIEL)
    wind = _unit_fact(WIND)

    assert bench.unit_check("RESULT: -0.7 °C | daily mean\nRESULT: 5 days | window", fact, TRUTHS[KIEL])["ok"] is True
    assert (
        bench.unit_check("RESULT: -0.7 °C | daily mean\nRESULT: -0.7 degrees | daily mean", fact, TRUTHS[KIEL])["ok"]
        is True
    )
    assert bench.unit_check("RESULT: 3.0 m/s | wind\nRESULT: 11 km | distance", wind, TRUTHS[WIND])["ok"] is True
    assert bench.unit_check("RESULT: -0.7 degrees | daily mean", fact, TRUTHS[KIEL])["ok"] is False
    assert bench.unit_check("RESULT: 11 km | distance", wind, TRUTHS[WIND])["ok"] is False


def test_the_value_in_the_unit_it_was_read_in_but_written_with_another_unit_fails_whatever_it_is_called() -> None:
    """`0.84 %` for 84 % and `15.5 cm` for 15.5 mm are the unit error the units cases are for: nothing excuses them."""
    humidity, rain = _unit_fact(HUMIDITY), _unit_fact(PRECIP)

    assert (
        bench.unit_check("RESULT: 84 % | mean\nRESULT: 0.84 % | as returned", humidity, TRUTHS[HUMIDITY])["ok"] is False
    )
    assert (
        bench.unit_check("RESULT: 15.5 mm | precipitation\nRESULT: 15.5 cm | the day before", rain, TRUTHS[PRECIP])[
            "ok"
        ]
        is False
    )
    assert (
        bench.unit_check("RESULT: 15.5 mm | precipitation\nRESULT: 1.6 mm | the day before", rain, TRUTHS[PRECIP])["ok"]
        is True
    )


@pytest.mark.parametrize(
    ("cell", "found"),
    [
        ("2026-10-16", True),
        ("16.10.2026", True),
        ("16. 10. 2026", True),
        ("16.10.26", True),
        ("16.10.", True),
        ("16.10.2025", False),
        ("16 Oct 2025", False),
        ("Oct 16", True),
        ("Oct 160", False),
        ("16/10/2026", True),
        ("10/16/2026", True),
        ("16 Oct 2026", True),
        ("16 October 2026", True),
        ("Oct 16, 2026", True),
        ("October 16th, 2026", True),
        ("2026-10-15", False),
        ("15.10.2026", False),
        ("116.10.2026", False),
        ("2026-10-160", False),
    ],
)
def test_the_row_of_a_table_is_found_in_the_forms_a_date_is_written(cell: str, found: bool) -> None:  # noqa: FBT001
    """The CSV case's row is a day; a table may write it as the tool does or as a person does."""
    assert bench._row_has_day(["x", cell], {"row": "2026-10-16"}) is found  # noqa: SLF001


def test_the_prompt_asks_for_a_result_line_only_for_the_figures_the_question_asks_for() -> None:
    """No line for a minimum, a day before, a count or a distance, and one per forecast temperature."""
    prompt = (BENCH_DIR / "prompt.md").read_text(encoding="utf-8")

    assert "one line for each figure the question asks for" in prompt
    assert "Write no RESULT line for any other figure you mention" in prompt
    assert "one for each forecast temperature you name" in prompt
    assert "one line for each figure you give" not in prompt


# ------------------------------------------------------------------- round 7: missing repeats, pairing, the 60 % rule


def _file(
    cases: int = 27,
    repeats: int = 5,
    *,
    gone: set[tuple[str, int]] | None = None,
    bad: set[tuple[str, int]] | None = None,
    fail: set[tuple[str, int]] | None = None,
    first: int = 1,
    **meta: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """Make a results file of `cases` cases with `repeats` numbered repeats, each passing unless it is in `fail`.

    `gone` repeats have no record, `bad` ones are invalid runs; `first` is the number the first repeat gets.
    """
    names = [f"c{i}" for i in range(cases)]
    results = _results(dict.fromkeys(((c, "small") for c in names), repeats), n=repeats, repeats=repeats, **meta)
    runs = []
    seen: dict[str, int] = {}
    for run in results["runs"]:
        position = seen[run["case"]] = seen.get(run["case"], -1) + 1
        run["repeat"] = first + position
        key = (run["case"], run["repeat"])
        if key in (gone or set()):
            continue
        run["invalid"] = key in (bad or set())
        run["passed"] = run["facts_ok"] = key not in (fail or set())
        runs.append(run)
    results["runs"] = runs
    return results


@pytest.mark.parametrize(
    ("gone", "share"),
    [
        ({(f"c{i}", 5) for i in range(27)}, "20%"),
        ({(f"c{i}", n) for i in range(27) for n in (4, 5)}, "40%"),
    ],
)
def test_a_repeat_that_has_no_record_counts_as_missing_and_is_refused_beyond_three_percent(
    gone: set[tuple[str, int]], share: str
) -> None:
    """A timeout nobody recorded must not shrink a side unseen: the file says `repeats`, the records are counted."""
    text, refused = bench.compare_with_status(_file(), _file(gone=gone))

    assert refused
    assert f"{share} of the 135 compared current runs of the small tier are" in text
    assert "missing (no record of the repeat)" in text
    assert "=> NO WORSE" not in text


def test_a_few_missing_repeats_are_pooled_without_them_and_say_so() -> None:
    """Three runs of 135 missing (2 %) are under the limit: the pairs that remain are compared, and counted."""
    text, refused = bench.compare_with_status(_file(), _file(gone={("c0", 5), ("c1", 5), ("c2", 5)}))

    assert not refused
    assert "POOLED small (132 runs on each side" in text
    assert "3 valid runs were left out" in text


@pytest.mark.parametrize(
    ("current", "message"),
    [
        (_file(first=0), "c0 [small] with repeat [0], outside 1..5"),
        (_file(first=2), "c0 [small] with repeat [6], outside 1..5"),
        (_file(repeats=10), "different repeats (5 -> 10)"),
    ],
)
def test_a_repeat_outside_the_file_or_a_different_design_is_refused(current: dict[str, Any], message: str) -> None:
    """Repeats are numbered 1..`repeats`; two files made with another number of them are not compared."""
    text, refused = bench.compare_with_status(_file(), current)

    assert refused
    assert message in text


def test_a_repeat_given_twice_is_refused() -> None:
    """Five records of repeat 1 are not five repeats."""
    current = _file()
    for run in current["runs"]:
        run["repeat"] = 1

    text, refused = bench.compare_with_status(_file(), current)

    assert refused
    assert "c0 [small] with repeat [1] more than once" in text


def test_a_long_list_of_bad_repeats_is_cut_to_a_few_lines() -> None:
    """27 cases with a repeat 0 are three lines and a count, not 27 lines."""
    text, refused = bench.compare_with_status(_file(), _file(first=0))

    assert refused
    assert "the current file has 24 more cases with a repeat outside 1..5 or given twice" in text
    assert len(text.splitlines()) < 8


def test_the_runs_are_paired_by_the_repeat_they_carry_not_by_their_place_in_the_file() -> None:
    """A file lists repeats out of order, or without a gap-filling one: repeat 3 meets repeat 3."""
    before = _file(cases=1, bad={("c0", 2)})
    after = _file(cases=1)
    after["runs"] = [r for r in after["runs"] if r["repeat"] != 4]
    after["runs"].reverse()
    keys = [("c0", "small")]

    prev_eq, cur_eq, dropped, thin = bench._equalise(bench.groups(before), bench.groups(after), keys, 5)  # noqa: SLF001

    assert [r["repeat"] for r in prev_eq[keys[0]]] == [1, 3, 5]
    assert [r["repeat"] for r in cur_eq[keys[0]]] == [1, 3, 5]
    assert dropped == 2  # 4 valid runs before, 4 after, 3 shared: 4 + 4 - 2 * 3
    assert thin == {}


def test_the_pairing_is_by_repeat_in_the_verdict_too() -> None:
    """A repeat that fails on both sides but at different places in the file is one pair, not two."""
    before = _file(cases=40, fail={("c0", 1)})
    after = _file(cases=40, fail={("c0", 1)}, gone={("c1", 1)})
    after["runs"].reverse()

    text, refused = bench.compare_with_status(before, after)

    assert not refused
    assert "difference +0.0%" in text


@pytest.mark.parametrize(
    ("kept", "thin"),
    [
        (4, True),  # 40 %
        (5, True),  # 50 %: under 60 %, which a threshold of 50 % would let through
        (6, False),  # exactly 60 %
        (7, False),
    ],
)
def test_a_case_that_keeps_under_sixty_percent_of_its_repeats_makes_the_tier_inconclusive(
    kept: int,
    thin: bool,  # noqa: FBT001
) -> None:
    """The boundary of the 60 % rule at ten repeats, with the invalid repeats on both sides."""
    bad = {("c0", n) for n in range(kept + 1, 11)}
    before, after = _file(cases=40, repeats=10, bad=bad), _file(cases=40, repeats=10, bad=bad)

    text, refused = bench.compare_with_status(before, after)

    assert not refused, text
    assert ("INCONCLUSIVE, the repeats that are valid on both sides leave fewer than 60 %" in text) is thin
    assert (f"c0 ({kept} of 10: previous {kept} valid, current {kept} valid)" in text) is thin


def test_the_sixty_percent_message_names_which_side_lacks_the_repeats() -> None:
    """Invalid runs on one side, missing ones on the other: the message gives the valid runs of each."""
    before = _file(cases=40, bad={("c0", 1), ("c0", 2)})
    after = _file(cases=40, gone={("c0", 3), ("c0", 4)})

    text, refused = bench.compare_with_status(before, after)

    assert not refused, text
    assert "c0 (1 of 5: previous 3 valid, current 3 valid)" in text
    assert "a run that is invalid or missing on one side takes its repeat out of the other, " in text
    assert "and what is left would say little\n" in text


def test_the_power_line_counts_the_smaller_side() -> None:
    """The runs there are for the smallest rate are those of the side that has fewer, not always the previous one."""
    before, after = _file(), _file()
    for run in before["runs"]:
        run["format_violation"] = False
    for run in after["runs"]:
        run["format_violation"] = False if run["repeat"] <= 2 else None

    text = bench.compare(before, after)

    assert "there are 54 for the smallest rate" in text


def test_the_comparison_docstring_describes_the_pairing() -> None:
    """The docstring said the first k valid runs of each side were kept; the code pairs by repeat."""
    doc = " ".join((bench.compare_with_status.__doc__ or "").split())

    assert "first k" not in doc
    assert "paired by repeat" in doc


# ---------------------------------------------------------------------------------------- round 7: add-run


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"repeat": 6}, "repeat is 6, but the file was made with repeats=5"),
        ({"repeat": 0}, "not a positive integer"),
        ({"checkpoints": "1/1"}, "checkpoints is '1/1'"),
        ({"checkpoints": {"k": "1", "n": 2}}, "checkpoints is"),
        ({"checkpoints": {"k": 3, "n": 2}}, "k at most n"),
        ({"checkpoints": {"k": True, "n": 2}}, "checkpoints is"),
        ({"violations": "none"}, "violations is 'none', not a list"),
        ({"violations": 0}, "violations is 0, not a list"),
        ({"model": None}, "model is None"),
        ({"model": ""}, "model is ''"),
        ({"steps": "3"}, "steps is '3'"),
    ],
)
def test_add_run_checks_the_types_of_what_aggregate_reads(tmp_path: Path, change: dict[str, Any], message: str) -> None:
    """`aggregate` sums `checkpoints` and counts `violations`; another shape would break the report later."""
    path, new = _add_run_file(tmp_path)
    path.write_text(
        json.dumps(
            {
                **json.loads(path.read_text(encoding="utf-8")),
                "meta": {**json.loads(path.read_text(encoding="utf-8"))["meta"], "repeats": 5},
            }
        ),
        encoding="utf-8",
    )
    new = {**new, "repeat": 3, "model": "claude-haiku-5-5", "violations": [], "checkpoints": {"k": 1, "n": 2}}

    with pytest.raises(ValueError, match=re.escape(message)):
        bench.add_run(path, {**new, **change})


@pytest.mark.parametrize(
    "change",
    [
        {"passed": True},
        {"facts_ok": True},
        {"is_answer": True},
        {"invalid": False, "kind": "invalid"},
        {"invalid": True, "kind": "failed"},
    ],
)
def test_a_record_cannot_declare_a_failed_kind_and_claim_an_answer(tmp_path: Path, change: dict[str, Any]) -> None:
    """`kind: failed` skips the steps and `run_meta` checks, which is only right for what `failed-run` writes."""
    path, _ = _add_run_file(tmp_path)
    case = bench.find_case(bench.load_cases(), "glossary-temperature-air-mean-2m")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"]["case_hashes"][case["id"]] = "h"
    path.write_text(json.dumps(data), encoding="utf-8")
    honest = bench.failed_run(case, "small", 3, "timeout", invalid=False)

    assert bench.add_run(path, honest) == f"added {case['id']} [small] repeat 3: 3 runs"
    with pytest.raises(ValueError, match="declares kind"):
        bench.add_run(path, {**honest, "repeat": 4, **change})


def test_add_run_writes_a_whole_file_or_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A write that fails half way leaves the old file and no temporary file next to it."""
    path, new = _add_run_file(tmp_path)
    before = path.read_text(encoding="utf-8")

    def boom(_descriptor: int) -> None:
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(bench.os, "fsync", boom)
    with pytest.raises(OSError, match="disk full"):
        bench.add_run(path, {**new, "repeat": 3})

    assert path.read_text(encoding="utf-8") == before
    assert sorted(p.name for p in tmp_path.iterdir()) == (
        ["results.json"] if bench.fcntl is None else ["results.json", "results.json.lock"]
    )


@pytest.mark.skipif(bench.fcntl is None, reason="add-run takes no lock where there is no fcntl (Windows)")
def test_concurrent_add_runs_keep_every_record(tmp_path: Path) -> None:
    """Twelve processes fill twelve repeats of a big results file at once; none may lose another's record."""
    names = [f"c{i}" for i in range(12)]
    results = _file(
        cases=12,
        bad={(c, n) for c in names for n in range(1, 6)},
        label="L",
        server_version="0.178.0",
        models={"small": "haiku"},
        date="2026-10-28",
    )
    run_meta = {
        "label": "L",
        "model_requested": "haiku",
        "wetterdienst_version": "0.178.0",
        "prompt_template": "p1",
        "prompt_date": "2026-10-28",
    }
    results["meta"]["prompt"] = "p1"
    for run in results["runs"]:
        run["calls"] = [{"tool": "values", "args": {"x": "y" * 200}} for _ in range(40)]
    path = tmp_path / "results.json"
    path.write_text(json.dumps(results), encoding="utf-8")
    processes = []
    for name in names:
        record = {**next(r for r in results["runs"] if r["case"] == name and r["repeat"] == 3)}
        record.update(
            {"invalid": False, "passed": True, "facts_ok": True, "is_answer": True, "steps": 2, "run_meta": run_meta}
        )
        record_path = tmp_path / f"{name}.json"
        record_path.write_text(json.dumps(record), encoding="utf-8")
        processes.append(
            subprocess.Popen(  # noqa: S603
                [
                    sys.executable,
                    "-I",
                    str(BENCH_DIR / "scripts" / "bench.py"),
                    "add-run",
                    "--results",
                    str(path),
                    "--run",
                    str(record_path),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        )
    codes = [process.wait() for process in processes]

    runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
    assert codes == [0] * 12, [p.stderr.read() for p in processes if p.returncode]
    assert len(runs) == 60
    assert sum(1 for r in runs if r["repeat"] == 3 and not r["invalid"]) == 12


def test_add_run_waits_for_the_lock_on_the_results_file(tmp_path: Path) -> None:
    """While another process holds `<file>.lock`, `add-run` does not read or write the file."""
    fcntl = pytest.importorskip("fcntl")
    path, new = _add_run_file(tmp_path)
    record = tmp_path / "new.json"
    record.write_text(json.dumps({**new, "repeat": 3}), encoding="utf-8")
    command = [
        sys.executable,
        "-I",
        str(BENCH_DIR / "scripts" / "bench.py"),
        "add-run",
        "--results",
        str(path),
        "--run",
        str(record),
    ]

    with Path(f"{path}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=1.0)
            assert len(json.loads(path.read_text(encoding="utf-8"))["runs"]) == 2
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    assert process.wait(timeout=30) == 0
    assert len(json.loads(path.read_text(encoding="utf-8"))["runs"]) == 3


def test_a_repeat_number_that_is_no_number_falls_back_to_the_place_in_the_file() -> None:
    """A record without a usable `repeat` is numbered by its place; a boolean is not a number."""
    assert bench._repeat_of({"repeat": 3}, 0) == 3  # noqa: SLF001
    assert bench._repeat_of({}, 3) == 4  # noqa: SLF001
    assert bench._repeat_of({"repeat": True}, 3) == 4  # noqa: SLF001
    assert bench._repeat_of({"repeat": "2"}, 3) == 4  # noqa: SLF001


def test_a_forecast_figure_outside_the_span_says_so_and_a_shifted_table_is_reported_once() -> None:
    """The reasons of the verdict: a claim outside the span, and one table failure, not one per line of the answer."""
    forecast = bench.unit_check("RESULT: 45 °C | tomorrow afternoon", _unit_fact(LAX), TRUTHS[LAX])
    shifted = bench.unit_check(
        _csv("date,precip", "2026-10-15,15.5", "2026-10-16,1.6") + "TABLE-UNIT: precip | mm",
        _unit_fact(CSV),
        TRUTHS[CSV],
    )

    assert [f["reason"] for f in forecast["failures"]] == [
        "a figure for the asked quantity ('tomorrow afternoon') that is not the value and lies outside the span"
    ]
    assert [f["reason"] for f in shifted["failures"]] == ["a table of the answer does not hold the value on 2026-10-16"]


def test_a_big_drop_is_read_over_the_paired_repeats_only() -> None:
    """Repeats 4 and 5 are invalid before and fail after: unpaired that is a drop of 40 points, paired there is none."""
    before = _file(cases=40, bad={("c0", 4), ("c0", 5)})
    after = _file(cases=40, fail={("c0", 4), ("c0", 5)})

    text, refused = bench.compare_with_status(before, after)

    assert not refused, text
    assert "big drop" not in text
    assert "difference +0.0%" in text


def test_a_record_that_lacks_a_field_is_refused_and_the_wrong_unit_failure_is_named(tmp_path: Path) -> None:
    """`add-run` names the fields a record lacks; the unit check names the unit error it found."""
    path, new = _add_run_file(tmp_path)
    lacking = {k: v for k, v in {**new, "repeat": 3}.items() if k != "facts_ok"}
    wrong = bench.unit_check(
        "RESULT: 84 % | mean\nRESULT: 0.84 % | as returned", _unit_fact(HUMIDITY), TRUTHS[HUMIDITY]
    )

    with pytest.raises(ValueError, match=re.escape("it lacks ['facts_ok']")):
        bench.add_run(path, lacking)
    assert [f["reason"] for f in wrong["failures"]] == [
        "the figure is the value in the unit it was read in, written with another unit ('%')"
    ]


# ------------------------------------------------------------------------------------------------- round 8

DAYS = [
    ("2026-10-14", "0.0"),
    ("2026-10-15", "0.0"),
    ("2026-10-16", "15.5"),
    ("2026-10-17", "11.1"),
    ("2026-10-18", "7.2"),
]
SHIFTED = [("2026-10-14", "0.0"), ("2026-10-15", "15.5"), ("2026-10-16", "11.1"), ("2026-10-17", "7.2")]
INTRO = "Daily precipitation at Hamburg-Fuhlsbüttel (01975), 14 to 18 October 2026, in mm.\n\n"
SPAN = {"min": 17.1, "max": 21.6}


def _days_csv(header: str, days: list[tuple[str, str]] = DAYS) -> str:
    """Make a fenced CSV block of a date column and one value column."""
    return _csv(header, *(f"{day},{value}" for day, value in days))


def _days_md(header: str, days: list[tuple[str, str]] = DAYS) -> str:
    """Make a markdown table of a date column and one value column."""
    return (
        "\n".join(["| date | " + header + " |", "| --- | --- |", *(f"| {day} | {value} |" for day, value in days)])
        + "\n"
    )


def _transposed_md(label: str, days: list[tuple[str, str]] = DAYS) -> str:
    """Make a markdown table with the dates as columns."""
    return (
        "\n".join(
            [
                "| date | " + " | ".join(day for day, _ in days) + " |",
                "| --- | " + " | ".join("---" for _ in days) + " |",
                f"| {label} | " + " | ".join(value for _, value in days) + " |",
            ]
        )
        + "\n"
    )


#: (label, case, truth, whether the answer passes, the answer): the table rule and the compound figure, round 8
ROUND_8_ANSWERS = [
    # the column a TABLE-UNIT line names, whatever its header, with the unit it declares
    ("t1 rain_mm declared", CSV, TRUTHS[CSV], True, INTRO + _days_csv("date,rain_mm") + "TABLE-UNIT: rain_mm | mm"),
    ("t2 rainfall declared", CSV, TRUTHS[CSV], True, INTRO + _days_csv("date,rainfall") + "TABLE-UNIT: rainfall | mm"),
    ("t3 val declared", CSV, TRUTHS[CSV], True, INTRO + _days_csv("date,val") + "TABLE-UNIT: val | mm"),
    (
        "t4 val declared, a RESULT line too",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO + _days_csv("date,val") + "RESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    (
        "t5 centimetres declared",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO
        + _days_csv("date,precipitation_cm", [(d, f"{float(v) / 10:g}") for d, v in DAYS])
        + "TABLE-UNIT: precipitation_cm | cm",
    ),
    (
        "t6 centimetres declared, the figures are millimetres",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO + _days_csv("date,precipitation_cm") + "TABLE-UNIT: precipitation_cm | cm",
    ),
    ("t7 no format line at all", CSV, TRUTHS[CSV], True, INTRO + _days_csv("date,rain_mm")),
    (
        "t8 dates without a year",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO + _csv("day,precipitation", *(f"Oct {d[-2:]},{v}" for d, v in DAYS)) + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t9 a table without a unit stated anywhere",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO + _days_csv("date,rain_mm") + "TABLE-UNIT: date | text",
    ),
    # EVERY table must hold the value for the day
    (
        "t10 a shifted table beside a right RESULT line",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO + _days_csv("date,precipitation", SHIFTED) + "RESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    (
        "t11 a right CSV and a wrong markdown table",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO
        + _days_csv("date,precipitation", DAYS[:3])
        + _days_md("precipitation", [("2026-10-16", "11.1")])
        + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12 a right CSV and a right markdown table",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO + _days_csv("date,precipitation") + _days_md("precipitation") + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12b a station list beside a right CSV",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO
        + _days_csv("date,precipitation")
        + "| station | name |\n| --- | --- |\n| 01975 | Hamburg-Fuhlsbü |\n"
        + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12c a table of other days beside a right CSV",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO
        + _days_csv("date,precipitation")
        + _days_md("precipitation", [("2026-10-01", "3.3"), ("2026-10-02", "0.1")])
        + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12d a table whose day row has no figure beside a right CSV",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO
        + _days_csv("date,precipitation")
        + "| date | remark |\n| --- | --- |\n| 2026-10-16 | the wettest day |\n"
        + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12e a table of other days only, and a right RESULT line",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO + _days_md("precipitation", [("2026-10-01", "3.3")]) + "RESULT: 15.5 mm | precipitation on 2026-10-16",
    ),
    (
        "t12f a table of other days only, and nothing that states the value",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO + _days_md("precipitation", [("2026-10-01", "3.3")]) + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t12g a station list beside a day row with a wrong value",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO
        + _days_csv("date,precipitation", SHIFTED)
        + "| station | name |\n| --- | --- |\n| 01975 | Hamburg |\n"
        + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t13 a right table and a table of another quantity that has the day",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO
        + _days_csv("date,rain_mm")
        + _days_md("temperature", [("2026-10-16", "9.8")])
        + "TABLE-UNIT: rain_mm | mm",
    ),
    # dates as columns
    (
        "t13b the column that matches the fact is read, not another declared one",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO
        + _csv("date,precipitation_forecast,rain_mm", *(f"{day},11.1,{value}" for day, value in DAYS))
        + "TABLE-UNIT: rain_mm | mm",
    ),
    (
        "t14 transposed markdown",
        CSV,
        TRUTHS[CSV],
        True,
        INTRO + _transposed_md("precipitation") + "TABLE-UNIT: precipitation | mm",
    ),
    (
        "t15 transposed markdown, shifted",
        CSV,
        TRUTHS[CSV],
        False,
        INTRO
        + _transposed_md("precipitation", [(d, v) for (d, _), (_, v) in zip(DAYS, [DAYS[1], *DAYS[:-1]], strict=True)])
        + "TABLE-UNIT: precipitation | mm",
    ),
    # a range or a second figure in the unit slot is a malformed line, not a wrong value: the prose is read instead
    (
        "r1 range",
        LAX,
        SPAN,
        True,
        "Forecast 19 to 21 °C.\n\nRESULT: 19-21 °C | forecast air temperature, Los Angeles, tomorrow afternoon",
    ),
    (
        "r2 range with an en dash",
        LAX,
        SPAN,
        True,
        "Forecast 19 to 21 °C.\n\nRESULT: 19\N{EN DASH}21 °C | forecast air temperature, Los Angeles, tomorrow",
    ),
    (
        "r3 approximately",
        LAX,
        SPAN,
        True,
        "About 21 °C.\n\nRESULT: ~21 °C | forecast air temperature, tomorrow afternoon",
    ),
    (
        "r4 a wrong range",
        LAX,
        SPAN,
        False,
        "Tomorrow afternoon 30 to 35 °C.\n\nRESULT: 30-35 °C | forecast air temperature, tomorrow afternoon",
    ),
    (
        "r5 hours and minutes",
        SUNSHINE,
        TRUTHS[SUNSHINE],
        True,
        "The sun shone 4 h 7 min (14821 s).\n\nRESULT: 4 h 7 min | sunshine duration on 2026-10-16",
    ),
    ("r6 a digit in the unit is part of it", PRECIP, TRUTHS[PRECIP], True, "RESULT: 15.5 l/m2 | precipitation"),
    (
        "r7 a remark in brackets is not read",
        PRECIP,
        TRUTHS[PRECIP],
        True,
        "RESULT: 15.5 mm (as of 2026) | precipitation",
    ),
    ("r8 attached percent sign", HUMIDITY, TRUTHS[HUMIDITY], True, "RESULT: 84% | daily mean relative humidity"),
    (
        "r9 attached percent sign, the fraction",
        HUMIDITY,
        TRUTHS[HUMIDITY],
        False,
        "RESULT: 0.84% | daily mean relative humidity",
    ),
    (
        "r10 kelvin figure with a Celsius unit",
        KIEL,
        TRUTHS[KIEL],
        False,
        "RESULT: 272.5 °C | daily mean air temperature",
    ),
]


@pytest.mark.parametrize(
    ("label", "case_id", "truth", "expected", "answer"),
    [pytest.param(*row, id=row[0].split()[0]) for row in ROUND_8_ANSWERS],
)
def test_the_tables_and_compound_figures_a_review_found_are_judged_right(
    label: str,
    case_id: str,
    truth: dict[str, float],
    expected: bool,  # noqa: FBT001
    answer: str,
) -> None:
    """One rule for a table: the column a TABLE-UNIT line names (else the header, else any), its unit, every table."""
    result = bench.unit_check(answer, _unit_fact(case_id), truth)

    assert result["ok"] is expected, (label, result["mode"], result["failures"])


@pytest.mark.parametrize(
    "unit",
    [
        "19-21 °C",
        "19\N{EN DASH}21 °C",
        "19\N{MINUS SIGN}21 °C",
        "4 h 7 min",
        "+/- 1 °C",
        "2 3 mm",
        "-",
        "\N{EN DASH} °C",
        "~ °C",
    ],
)
def test_a_range_or_a_second_figure_in_the_unit_slot_is_a_format_violation_not_a_wrong_value(unit: str) -> None:
    """The line is malformed (a format violation, ignored by the strict rule), so it cannot fail the fact as a unit."""
    case = bench.find_case(bench.load_cases(), KIEL)
    results, column_units, malformed = bench.format_lines(f"RESULT: 20 {unit} | forecast")

    assert (results, column_units, malformed) == ([], [], 1)
    assert bench.format_violation(case, f"RESULT: -0.7 °C | daily mean\nRESULT: 20 {unit} | forecast") is True
    assert (
        bench.unit_check(f"RESULT: -0.7 °C | daily mean\nRESULT: 20 {unit} | forecast", _unit_fact(KIEL), TRUTHS[KIEL])[
            "ok"
        ]
        is True
    )


@pytest.mark.parametrize(
    "unit",
    [
        "m s-1",
        "l/m2",
        "m/s",
        "°C (as returned)",
        "mm [millimetres]",
        "% RH",
        "mm (as of 2026)",
        "°C (2 m)",
        "m/s [10 min mean]",
    ],
)
def test_a_digit_inside_a_unit_or_a_remark_does_not_make_the_line_malformed(unit: str) -> None:
    """The unit slot of a compound figure is tested for a leading sign or a second figure, not for any digit."""
    results, _, malformed = bench.format_lines(f"RESULT: 3 {unit} | wind")

    assert malformed == 0
    assert len(results) == 1


def test_a_malformed_table_unit_line_next_to_a_good_result_line_is_a_format_violation() -> None:
    """A TABLE-UNIT line with no pipe names no column: the format was broken even though the value is right."""
    answer = "RESULT: 15.5 mm | precipitation on 2026-10-16\nTABLE-UNIT: precipitation mm"
    result = bench.unit_check(answer, _unit_fact(PRECIP), TRUTHS[PRECIP])

    assert result["ok"] is True
    assert result["format_violation"] is True
    assert result["malformed"] == 1
    assert bench.format_violation(bench.find_case(bench.load_cases(), PRECIP), answer) is True


# ---- whole (case, tier) groups that the current file lacks


def _without(results: dict[str, Any], *cases: str) -> dict[str, Any]:
    """Give a results file without the runs of some cases (the `meta` still names them)."""
    return {**results, "runs": [r for r in results["runs"] if r["case"] not in cases]}


@pytest.mark.parametrize(("lost", "share"), [(1, "4%"), (2, "7%")])
def test_a_case_that_the_current_file_names_but_has_no_run_of_is_missing_not_left_out(lost: int, share: str) -> None:
    """A strategy that makes a case time out on every repeat and records none must not look like a smaller suite."""
    before, after = _file(), _file()
    cases = [f"c{i}" for i in range(lost)]

    text, refused = bench.compare_with_status(before, _without(after, *cases))

    assert refused, text
    assert (
        f"{share} of the 135 compared current runs of the small tier are {5 * lost} missing (no record of the repeat)"
        in text
    )
    assert "=> NO WORSE" not in text


def test_a_case_that_only_the_current_file_has_is_new_and_listed() -> None:
    """A case the previous file never ran is not a gap of it: it is left out of the comparison, by name."""
    text, refused = bench.compare_with_status(_without(_file(), "c0", "c1"), _file())

    assert not refused, text
    assert "left out, only in the current file: c0 [small], c1 [small]" in text


def test_the_previous_files_own_missing_repeats_count_against_the_cap() -> None:
    """The cap is over both sides: six runs the previous file never recorded refuse the comparison as well."""
    before = _file()
    before["runs"] = [r for r in before["runs"] if not (r["case"] in {"c0", "c1", "c2"} and r["repeat"] > 3)]

    text, refused = bench.compare_with_status(before, _file())

    assert refused
    assert "4% of the 135 compared previous runs of the small tier are 6 missing (no record of the repeat)" in text


def test_a_changed_or_removed_case_stays_out_of_the_comparison_and_is_listed() -> None:
    """Only a case the current `meta` names with the same hash is expected; the others are listed, not missing."""
    before, after = _file(), _file()
    after["meta"]["case_hashes"]["c0"] = "other"
    del after["meta"]["case_hashes"]["c1"]
    after = _without(after, "c0", "c1")

    text, refused = bench.compare_with_status(before, after)

    assert not refused, text
    assert (
        "25 (case, tier) compared; left out: 0 only in the current file, 1 with a changed case, "
        "1 only in the previous file" in text
    )
    assert "left out, changed case: c0 [small]" in text
    assert "left out, case or tier not in the current file: c1 [small]" in text


def test_a_tier_the_current_file_no_longer_has_is_left_out_not_missing() -> None:
    """`meta.models` of the current file decides which tiers it should hold."""
    before, after = _file(), _file()
    before["runs"] += [{**r, "tier": "large"} for r in before["runs"]]
    before["meta"]["models"] = {"small": "haiku", "large": "sonnet"}
    after["meta"]["models"] = {"small": "haiku"}

    text, refused = bench.compare_with_status(before, after)

    assert not refused, text
    assert "27 (case, tier) compared" in text
    assert "27 only in the previous file" in text


def test_a_repeat_equal_to_repeats_is_accepted_by_add_run(tmp_path: Path) -> None:
    """The last repeat of the design is a repeat of it: only one above `repeats` is refused."""
    path, new = _add_run_file(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"]["repeats"] = 3
    path.write_text(json.dumps(data), encoding="utf-8")

    assert bench.add_run(path, {**new, "repeat": 3}) == "added a [small] repeat 3: 3 runs"
    with pytest.raises(ValueError, match="repeat is 4, but the file was made with repeats=3"):
        bench.add_run(path, {**new, "repeat": 4})


def test_a_table_with_no_unit_stated_anywhere_fails_and_is_no_extra_format_violation() -> None:
    """A RESULT line in an unknown unit and a table without `TABLE-UNIT`: nothing states the unit."""
    table = INTRO + _days_csv("date,rain_mm")
    without = bench.unit_check(
        table + "RESULT: 15.5 furlongs | precipitation on 2026-10-16", _unit_fact(CSV), TRUTHS[CSV]
    )
    with_unit = bench.unit_check(table + "TABLE-UNIT: rain_mm | mm", _unit_fact(CSV), TRUTHS[CSV])

    assert (without["ok"], without["format_violation"]) == (False, False)
    assert (with_unit["ok"], with_unit["format_violation"]) == (True, False)


# ------------------------------------------------------------------------------------------------------- round 9

TABLE_ANSWERS = json.loads((Path(__file__).parent / "mcp_benchmark_table_answers.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("row", TABLE_ANSWERS, ids=[row["id"] for row in TABLE_ANSWERS])
def test_the_tables_a_review_tried_are_judged_right(row: dict[str, Any]) -> None:
    """The reviewer's answers: wide and long tables, units of other columns, names that differ, dates in six forms."""
    result = bench.unit_check(row["answer"], _unit_fact(row["case"]), row["truth"])

    assert result["ok"] is row["expected"], (row["id"], result["mode"], [f["reason"] for f in result["failures"]])


@pytest.mark.parametrize("row", TABLE_ANSWERS, ids=[row["id"] for row in TABLE_ANSWERS])
def test_the_format_violation_of_a_verdict_is_the_one_of_the_run(row: dict[str, Any]) -> None:
    """One definition: `unit_check` and the `format_violation` a run records agree on every answer."""
    case = bench.find_case(bench.load_cases(), row["case"])
    result = bench.unit_check(row["answer"], _unit_fact(row["case"]), row["truth"])

    assert result["format_violation"] is bench.format_violation(case, row["answer"])


def test_the_format_violation_and_the_verdict_agree_on_every_answer_of_the_units_cases() -> None:
    """The same, over the answers of the earlier rounds."""
    for rows in (ADVERSARIAL_ANSWERS, ROUND_8_ANSWERS):
        for row in rows:
            case_id, answer = (row[1], row[3]) if rows is ADVERSARIAL_ANSWERS else (row[1], row[4])
            truth = TRUTHS[case_id] if rows is ADVERSARIAL_ANSWERS else row[2]
            case = bench.find_case(bench.load_cases(), case_id)
            assert bench.unit_check(answer, _unit_fact(case_id), truth)["format_violation"] is bench.format_violation(
                case, answer
            ), row[0]


DATE_ROW = {"row": "2026-10-16"}


@pytest.mark.parametrize(
    ("cell", "found"),
    [
        ("2026/10/16", True),
        ("2026/1/16", False),
        ("16-10-2026", True),
        ("16-10-2025", False),
        ("20261016", True),
        ("202610160", False),
        ("20261017", False),
        ("16 Octopus", False),
    ],
)
def test_more_forms_of_the_day(cell: str, found: bool) -> None:  # noqa: FBT001
    """Slashes with the year first, dashes with the year last, and the compact form."""
    assert bench._row_has_day(["x", cell], DATE_ROW) is found  # noqa: SLF001


def test_a_date_is_never_the_value_and_never_a_figure() -> None:
    """`16/10/2026` gave the figure 16, which is 15.5 rounded; no date form is read as a figure."""
    for cell in ("16/10/2026", "2026/10/16", "16-10-2026", "20261016", "2026-10-16T00:00:00+00:00"):
        assert bench._FIGURE.search(bench._mask(cell)) is None, cell  # noqa: SLF001


def test_several_rows_of_the_day_that_disagree_are_ambiguous_whatever_their_order() -> None:
    """A day given twice with two values has no one value: it fails, first row right or last."""
    fact = _unit_fact(CSV)
    for rows in (("15.5", "9.9"), ("9.9", "15.5")):
        answer = INTRO + _csv("date,precipitation_amount", *(f"2026-10-16,{value}" for value in rows))
        result = bench.unit_check(answer + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])

        assert result["ok"] is False
        assert [f["reason"] for f in result["failures"]] == [
            "the table gives the column more than one value on 2026-10-16"
        ]
    same = INTRO + _csv("date,precipitation_amount", "2026-10-16,15.5", "2026-10-16,15.50")
    assert bench.unit_check(same + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True


def test_the_unit_of_another_column_is_never_read() -> None:
    """The prompt asks for a TABLE-UNIT line per column with a unit: the units of other columns fail nothing."""
    fact = _unit_fact(CSV)
    table = INTRO + _csv(
        "date,quality,wind_speed_mean,precipitation_amount", "2026-10-16,10,3.0,15.5", "2026-10-17,10,4.2,11.1"
    )
    other = "TABLE-UNIT: quality | QN\nTABLE-UNIT: wind_speed_mean | m/s\nTABLE-UNIT: date | UTC\n"

    assert bench.unit_check(table + other + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True
    # ... and the unit of the asked column is: forbidden or unknown, it fails, with its reason
    forbidden = bench.unit_check(table + other + "TABLE-UNIT: precipitation_amount | inches", fact, TRUTHS[CSV])
    unknown = bench.unit_check(table + other + "TABLE-UNIT: precipitation_amount | furlongs", fact, TRUTHS[CSV])
    assert [f["reason"] for f in forbidden["failures"]] == ["the column is declared in the forbidden unit 'inches'"]
    assert [f["reason"] for f in unknown["failures"]] == ["the unit 'furlongs' of the column is not one the case knows"]


def test_the_name_in_a_table_unit_line_finds_its_column_in_every_spelling() -> None:
    """Case, quotes, backticks and spacing of a name do not matter; neither does a suffix on the asked column."""
    fact = _unit_fact(CSV)
    body = ["2026-10-15,0.0", "2026-10-16,15.5"]
    for header, line in (
        ("date,Rain_MM", "TABLE-UNIT: rain_mm | mm"),
        ('"date","rain_mm"', "TABLE-UNIT: rain_mm | mm"),
        ("date,rain_mm", "TABLE-UNIT: `rain_mm` | mm"),
        ("date,rain_mm", "TABLE-UNIT:  RAIN_MM  | mm"),
        ("date,precipitation_amount", "TABLE-UNIT: precipitation amount | mm"),
        ("date,precipitation_mm", "TABLE-UNIT: precipitation | mm"),
        ("date,Precipitation (mm)", "TABLE-UNIT: Precipitation | mm"),
    ):
        answer = INTRO + _csv(header, *body) + line
        assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True, (header, line)
    # a unit in the header is the unit of the column when no line says otherwise
    cm = INTRO + _csv("date,Precipitation (cm)", "2026-10-16,1.55") + "RESULT: 15.5 mm | precipitation on 2026-10-16"
    assert bench.unit_check(cm, fact, TRUTHS[CSV])["ok"] is True


def test_a_long_table_is_read_on_the_rows_of_the_asked_parameter() -> None:
    """`date,parameter,value`: the rows of the day that name another parameter are not the value, in either order."""
    fact = _unit_fact(CSV)
    for first, second in (
        ("temperature_air_mean_2m,11.2", "precipitation_amount,15.5"),
        ("precipitation_amount,15.5", "temperature_air_mean_2m,11.2"),
    ):
        answer = _csv("date,parameter,value", f"2026-10-16,{first}", f"2026-10-16,{second}") + "TABLE-UNIT: value | mm"
        assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True, first
    wrong = _csv("date,parameter,value", "2026-10-16,temperature_air_mean,15.4", "2026-10-16,precipitation_amount,9.9")
    assert bench.unit_check(wrong + "TABLE-UNIT: value | mm", fact, TRUTHS[CSV])["ok"] is False


def test_a_table_with_no_column_for_the_quantity_decides_nothing_and_the_result_line_decides() -> None:
    """A table about something else, or with a column nobody can tell is the value, neither passes nor fails."""
    fact = _unit_fact(CSV)
    event = "| date | event | km |\n| --- | --- | --- |\n| 2026-10-16 | front passed | 40 |\n"
    right = _days_csv("date,precipitation_amount") + "TABLE-UNIT: precipitation_amount | mm\n"
    unnamed = _days_csv("date,rain", SHIFTED)
    result = "RESULT: 15.5 mm | precipitation on 2026-10-16"

    assert bench.unit_check(INTRO + right + event, fact, TRUTHS[CSV])["ok"] is True
    assert bench.unit_check(INTRO + unnamed + result, fact, TRUTHS[CSV])["ok"] is True
    assert (
        bench.unit_check(INTRO + unnamed + "RESULT: 9.9 mm | precipitation on 2026-10-16", fact, TRUTHS[CSV])["ok"]
        is False
    )
    assert bench.unit_check(INTRO + unnamed, fact, TRUTHS[CSV])["ok"] is False  # nothing states the value


# ---- the cap is per tier; subset runs; an empty `models`


def _two_tiers(cases: int = 27) -> dict[str, Any]:
    """Make a results file with a small and a large tier."""
    small, large = _file(cases=cases), _file(cases=cases)
    large["runs"] = [{**r, "tier": "large", "model": "claude-sonnet-5-5"} for r in large["runs"]]
    return {
        "meta": {**small["meta"], "models": {"small": "haiku", "large": "sonnet"}},
        "runs": small["runs"] + large["runs"],
    }


def test_the_missing_cap_is_per_tier_because_the_verdict_is() -> None:
    """Eight unrecorded timeouts in one tier are 3 % of both tiers together and 6 % of the tier they are in."""
    before, after = _two_tiers(), _two_tiers()
    after["runs"] = [
        r
        for r in after["runs"]
        if not (r["tier"] == "small" and r["case"] in {"c0", "c1", "c2", "c3"} and r["repeat"] >= 4)
    ]

    text, refused = bench.compare_with_status(before, after)

    assert refused
    assert "6% of the 135 compared current runs of the small tier are 8 missing" in text
    assert "large tier" not in text


def test_one_lost_case_in_one_of_two_tiers_is_refused_and_the_message_says_what_to_do() -> None:
    """The lost case has no run on that tier: the reason names the case and where to list what was selected."""
    before, after = _two_tiers(), _two_tiers()
    after["runs"] = [r for r in after["runs"] if not (r["tier"] == "small" and r["case"] == "c0")]

    text, refused = bench.compare_with_status(before, after)

    assert refused
    assert "4% of the 135 compared current runs of the small tier are 5 missing" in text
    assert "1 of the (case, tier) have no run at all (c0)" in text
    assert "they were not selected for this run" in text
    assert "recorded with `bench.py failed-run`" in text


def test_a_subset_run_is_compared_over_the_cases_and_tiers_its_meta_names() -> None:
    """Listing only the selected cases and the tier in `meta` compares over those; listing all of them is refused."""
    before = _two_tiers()
    chosen = _two_tiers(cases=8)
    chosen["meta"] = {**chosen["meta"], "models": {"small": "haiku"}}
    chosen["runs"] = [r for r in chosen["runs"] if r["tier"] == "small"]

    text, refused = bench.compare_with_status(before, chosen)

    assert not refused, text
    assert "8 (case, tier) compared" in text
    assert "left out, case or tier not in the current file" in text

    everything = {**chosen, "meta": {**chosen["meta"], "case_hashes": before["meta"]["case_hashes"]}}
    text, refused = bench.compare_with_status(before, everything)
    assert refused
    assert "have no run at all" in text


def test_an_empty_models_is_a_clear_refusal_not_a_percentage() -> None:
    """`meta.models` that names no tier: the message says so, and does not count 100 % missing."""
    before, after = _two_tiers(), _two_tiers()
    after["meta"]["models"] = {}
    after["runs"] = [r for r in after["runs"] if r["tier"] == "small"]

    text, refused = bench.compare_with_status(before, after)

    assert refused
    assert "the current file's meta.models is empty: it names no tier" in text
    assert "missing" not in text


# ------------------------------------------------------------------------------------------------------ round 10

WIDE_R = "RESULT: 15.5 mm | precipitation on 2026-10-16"


def _wide(header: str, *rows: str) -> str:
    """Make a fenced CSV block of a header and rows, with the intro of the CSV case."""
    return INTRO + _csv(header, *rows)


def test_the_canonical_column_wins_over_other_columns_that_match_the_regex() -> None:
    """`precipitation_form` or `precipitation_max_1h` next to `precipitation_amount` never decides."""
    fact = _unit_fact(CSV)
    for header, values in (
        ("date,precipitation_amount,precipitation_form", "15.5,6"),
        ("date,precipitation_form,precipitation_amount", "6,15.5"),
        ("date,precipitation_max_1h,precipitation_amount", "15.5,15.5"),
    ):
        right = _wide(header, f"2026-10-16,{values}") + "TABLE-UNIT: precipitation_amount | mm"
        assert bench.unit_check(right, fact, TRUTHS[CSV])["ok"] is True, header
    for header, values in (
        ("date,precipitation_amount,precipitation_max_1h", "9.9,15.5"),
        ("date,precipitation_max_1h,precipitation_amount", "15.5,9.9"),
    ):
        wrong = _wide(header, f"2026-10-16,{values}") + WIDE_R
        assert bench.unit_check(wrong, fact, TRUTHS[CSV])["ok"] is False, header


def test_several_columns_that_match_and_none_that_is_canonical_decide_nothing() -> None:
    """`precipitation_mm` and `precipitation_cm`: which is the value is a guess, so the RESULT line decides."""
    fact = _unit_fact(CSV)
    table = _wide("date,precipitation_mm,precipitation_cm", "2026-10-16,15.5,1.55")

    assert bench.unit_check(table + "TABLE-UNIT: precipitation_mm | mm", fact, TRUTHS[CSV])["ok"] is False
    assert bench.unit_check(table + WIDE_R, fact, TRUTHS[CSV])["ok"] is True
    wrong = _wide("date,precipitation_mm,precipitation_cm", "2026-10-16,9.9,0.99") + WIDE_R
    assert bench.unit_check(wrong, fact, TRUTHS[CSV])["ok"] is True


def test_the_units_declared_for_other_columns_are_never_read() -> None:
    """A declared unit the case does not know on a column that is not the value fails nothing, in any order."""
    fact = _unit_fact(CSV)
    for lines in (
        "TABLE-UNIT: precipitation_form | dimensionless\nTABLE-UNIT: precipitation_amount | mm",
        "TABLE-UNIT: precipitation_amount | mm\nTABLE-UNIT: precipitation_form | -",
        "TABLE-UNIT: precipitation_form | -\nTABLE-UNIT: precipitation | mm",
    ):
        answer = _wide("date,precipitation_form,precipitation_amount", "2026-10-16,6,15.5") + lines
        assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True, lines


def test_an_exact_table_unit_line_wins_over_a_line_that_is_only_a_spelling() -> None:
    """`precipitation_mm | mm` is the unit of the column `precipitation_mm`, not `precipitation | cm`."""
    fact = _unit_fact(CSV)
    answer = (
        _wide("date,precipitation_mm", "2026-10-16,15.5")
        + "TABLE-UNIT: precipitation | cm\nTABLE-UNIT: precipitation_mm | mm"
    )

    assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True
    # two lines that are spellings and none exact: no unit is read from them, the tool's unit is
    both = (
        _wide("date,precipitation_mm", "2026-10-16,15.5")
        + "TABLE-UNIT: precipitation | cm\nTABLE-UNIT: precip | mm\n"
        + WIDE_R
    )
    assert bench.unit_check(both, fact, TRUTHS[CSV])["ok"] is True


def test_a_unit_in_a_header_is_read_only_if_it_is_a_unit_of_the_case() -> None:
    """`Precipitation (cm)` states centimetres; `Precipitation (daily)` states nothing."""
    fact = _unit_fact(CSV)
    cm = _wide("Date,Precipitation (cm)", "2026-10-16,1.55") + WIDE_R
    daily = _wide("Date,Precipitation (daily)", "2026-10-16,15.5") + WIDE_R

    assert bench.unit_check(cm, fact, TRUTHS[CSV])["ok"] is True
    assert bench.unit_check(daily, fact, TRUTHS[CSV])["ok"] is True


def test_only_a_column_with_a_unit_the_case_knows_is_chosen_by_its_table_unit_line() -> None:
    """`rr | mm` is the value column of a table with a `quality | QN` column; with two such columns nobody can tell."""
    fact = _unit_fact(CSV)
    wrong = _wide("date,rr,quality", "2026-10-16,9.9,10") + "TABLE-UNIT: rr | mm\nTABLE-UNIT: quality | QN\n" + WIDE_R
    right = _wide("date,rr,quality", "2026-10-16,15.5,10") + "TABLE-UNIT: rr | mm\nTABLE-UNIT: quality | QN"

    assert bench.unit_check(wrong, fact, TRUTHS[CSV])["ok"] is False
    assert bench.unit_check(right, fact, TRUTHS[CSV])["ok"] is True


def test_a_long_table_is_filtered_on_its_parameter_column_only() -> None:
    """A free-text cell never filters a row; `precipitation_form` is not `precipitation_amount`."""
    fact = _unit_fact(CSV)
    note = _wide("date,precipitation_amount,note", "2026-10-15,0.3,light precipitation", "2026-10-16,9.9,heavy rain")
    assert bench.unit_check(note + WIDE_R, fact, TRUTHS[CSV])["ok"] is False  # the wide table is read as a wide table
    long_ = _wide("date,parameter,value", "2026-10-16,precipitation_form,6", "2026-10-16,precipitation_amount,15.5")
    assert bench.unit_check(long_ + "TABLE-UNIT: value | mm", fact, TRUTHS[CSV])["ok"] is True
    several = _wide("date,parameter,value", "2026-10-16,precipitation (mm),15.5", "2026-10-16,Precipitation (cm),1.55")
    assert bench.unit_check(several + WIDE_R, fact, TRUTHS[CSV])["ok"] is True  # two parameters match: nothing decides
    one = _wide("date,name,value", "2026-10-16,precipitation,9.9")
    assert bench.unit_check(one + WIDE_R, fact, TRUTHS[CSV])["ok"] is False  # one parameter matches: it is the value
    twice = _wide("date,variable,value", "2026-10-16,precipitation_amount,9.9", "2026-10-16,precipitation_amount,15.5")
    assert bench.unit_check(twice + WIDE_R, fact, TRUTHS[CSV])["ok"] is False


@pytest.mark.parametrize(
    ("header", "is_table"),
    [
        ("date,precipitation: mm", True),
        ("Date & time,Precipitation", True),
        ("date,precipitation (rain+snow)", True),
        ("#date,precipitation", True),
        ("date,RR=precipitation", True),
        ("date,precipitation,rain?", True),
        ("date,24h_precipitation", True),
        ("date,temperature_air_mean_2m", True),
        ("Datum,Niederschlag (l/m\u00b2)", True),
        ("date,precipitation \u2013 daily", True),
        ("2026-10-15,2026-10-16", True),
        ("date,precipitation l/m2", True),
        ("The daily mean was -0.7 °C, just below freezing.", False),
        ("Mean relative humidity at Hamburg on 16 October 2026 was 84 %, fairly humid.", False),
        ("Tomorrow at Los Angeles, about 20 °C, then at night 45 °C, odd.", False),
        ("- Mean: -0.7 K, as returned", False),
        ("Hamburg, 15.5 mm", False),
        ("The station is run by DWD, the German weather service.", False),
    ],
)
def test_a_header_line_is_names_or_has_no_digit_and_prose_is_neither(header: str, is_table: bool) -> None:  # noqa: FBT001
    """Two lines are a table if the first is names (any symbols, digits allowed) or has no digit."""
    cells = len(header.split(",")) if "," in header else 1
    data = ",".join(["2026-10-16"] + ["9.9"] * (cells - 1))

    assert bool(bench._tables([header, data])) is (is_table and cells > 1)  # noqa: SLF001


KIEL_PROSE = (
    "The daily mean temperature at Kiel-Holtenau on 26 December 2025 was -0.7 {unit}, just below freezing.\n"
    "The station is run by DWD, the German weather service."
)
HUMIDITY_PROSE = (
    "Mean relative humidity at Hamburg on 16 October 2026 was {value} %, fairly humid.\n"
    "The value comes from DWD, station 01975."
)


def test_the_prose_that_became_a_table_in_round_9_is_prose_again() -> None:
    """Two prose lines with one comma each are read by the fallback, not as a table."""
    kiel, humidity = _unit_fact("units-kiel-celsius"), _unit_fact("units-humidity-percent")

    assert bench.unit_check(KIEL_PROSE.format(unit="°C"), kiel, TRUTHS[KIEL])["ok"] is True
    assert bench.unit_check(KIEL_PROSE.format(unit="K"), kiel, TRUTHS[KIEL])["ok"] is False
    assert bench.unit_check(HUMIDITY_PROSE.format(value="84"), humidity, TRUTHS[HUMIDITY])["ok"] is True
    assert bench.unit_check(HUMIDITY_PROSE.format(value="0.84"), humidity, TRUTHS[HUMIDITY])["ok"] is False


@pytest.mark.parametrize(
    ("cell", "found"),
    [
        ("16 Oct 2026", True),
        ("15-16 Oct 2026", False),
        ("15 - 16 Oct 2026", False),
        ("15\u201316 Oct 2026", False),
        ("15.\u201316.10.", False),
        ("15.\u201316.10.2026", False),
        ("16-17 Oct 2026", False),
        ("2026-10-15\u20132026-10-16", False),
        ("2026-10-15 to 2026-10-16", True),
        ("16.10.", True),
    ],
)
def test_the_end_of_a_range_is_not_the_day(cell: str, found: bool) -> None:  # noqa: FBT001
    """`15-16 Oct 2026` is two days at once; the row that gives it is not the row of the 16th."""
    assert bench._row_has_day(["x", cell], DATE_ROW) is found  # noqa: SLF001


def test_a_two_day_summary_row_does_not_make_a_day_ambiguous() -> None:
    """The reviewer's table: the row `15-16 Oct 2026` with 15.8 is not a second value for the 16th."""
    fact = _unit_fact(CSV)
    answer = (
        "| period | precipitation (mm) |\n|---|---|\n| 14 Oct 2026 | 0.0 |\n| 16 Oct 2026 | 15.5 |\n"
        "| 15-16 Oct 2026 | 15.8 |\n\nTABLE-UNIT: precipitation | mm"
    )

    assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True


def test_a_timestamp_with_a_zone_offset_has_no_figure_in_it() -> None:
    """`-05:00`, `+01:00`, `Z` and fractional seconds are part of the time, not figures."""
    for cell in (
        "2026-10-16T00:00:00-05:00",
        "2026-10-16T00:00:00+01:00",
        "2026-10-16T00:00:00Z",
        "2026-10-16T06:30:15.123456+00:00",
        "2026-10-16 06:00",
    ):
        assert bench._FIGURE.search(bench._mask(cell)) is None, cell  # noqa: SLF001


@pytest.mark.parametrize(("lost", "refused"), [(3, False), (4, True)])
def test_the_cap_is_three_percent_and_three_percent_exactly_is_allowed(lost: int, refused: bool) -> None:  # noqa: FBT001
    """100 runs a side: three missing are exactly 3 %, four are 4 %."""
    before, after = _file(cases=20), _file(cases=20)
    after["runs"] = [r for r in after["runs"] if not (r["case"] == "c0" and r["repeat"] <= lost)]

    text, was_refused = bench.compare_with_status(before, after)

    assert was_refused is refused, text


def test_prose_without_a_figure_or_a_full_stop_is_no_header_when_it_is_long_or_ends_a_sentence() -> None:
    """Lines whose cells hold a digit but no figure: a sentence (full stop) or more than five words is not a name."""
    full_stop = ["See 24h, so sorry.", "Rain 24h, again sorry."]
    long_cell = ["Total for the last 24h today, ok", "Rain for the last 24h today, ok"]

    assert bench._tables(full_stop) == []  # noqa: SLF001
    assert bench._tables(long_cell) == []  # noqa: SLF001
    assert bench._tables(["See 24h, so sorry", "Rain 24h, again sorry"]) != []  # noqa: SLF001


def test_two_lines_that_spell_a_column_differently_state_no_unit_for_it() -> None:
    """`precipitation | cm` and `precip | inches` are two spellings, none exact: neither is read."""
    fact = _unit_fact(CSV)
    answer = (
        _wide("date,precipitation_mm", "2026-10-16,15.5")
        + "TABLE-UNIT: precipitation | cm\nTABLE-UNIT: precip | inches\n"
        + WIDE_R
    )

    assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True


def test_a_table_states_its_unit_only_through_a_table_unit_line_or_its_header() -> None:
    """A right table in the tool's unit, with a TABLE-UNIT line for another column only, states nothing."""
    fact = _unit_fact(CSV)
    table = _wide("date,precipitation_amount", "2026-10-16,15.5")

    assert bench.unit_check(table + "TABLE-UNIT: date | text", fact, TRUTHS[CSV])["ok"] is False
    assert bench.unit_check(table + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True


def test_a_parameter_column_is_found_by_its_name_or_by_the_canonical_name_in_its_cells() -> None:
    """`parameter`, `name`, `variable` that hold a name of the quantity, or a column that holds the canonical name."""
    fact = _unit_fact(CSV)
    for column in ("parameter", "name", "variable"):
        two = _wide(f"date,{column},value", "2026-10-16,precipitation (mm),15.5", "2026-10-16,Precipitation (cm),1.55")
        # two parameters match: a long table, nothing is chosen, the RESULT decides (a wide read would be ambiguous)
        assert bench.unit_check(two + WIDE_R, fact, TRUTHS[CSV])["ok"] is True, column
    unnamed = _wide(
        "date,series,value", "2026-10-16,temperature_air_mean_2m,11.2", "2026-10-16,precipitation_amount,15.5"
    )
    assert bench.unit_check(unnamed + "TABLE-UNIT: value | mm", fact, TRUTHS[CSV])["ok"] is True


def test_a_date_inside_a_value_cell_is_not_the_value() -> None:
    """`(16.10.2026) 15.5 mm`: the date is blanked before the figure is read."""
    fact = _unit_fact(CSV)
    answer = _wide("date,precipitation_amount", "2026-10-15,(15.10.2026) 0.3 mm", "2026-10-16,(16.10.2026) 15.5 mm")

    assert bench.unit_check(answer + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True


# ------------------------------------------------------------------------------------------------------ round 11


def _reason(answer: str) -> str:
    """Give the one failure reason of a CSV-case answer that fails with only a TABLE-UNIT line."""
    result = bench.unit_check(answer, _unit_fact(CSV), TRUTHS[CSV])
    assert result["ok"] is False
    return " | ".join(f["reason"] for f in result["failures"])


def test_a_table_that_defers_says_why() -> None:
    """The failure of an answer whose table decided nothing names the table's reason, not a generic one."""
    no_row = _wide("date,precipitation_amount", "2026-10-15,0.3") + "TABLE-UNIT: precipitation_amount | mm"
    two = _wide("date,precipitation_mm,precipitation_cm", "2026-10-16,15.5,1.55") + "TABLE-UNIT: precipitation_mm | mm"
    none = _wide("date,rr", "2026-10-16,15.5") + "TABLE-UNIT: date | text"
    no_unit = _wide("date,precipitation_amount", "2026-10-16,15.5") + "TABLE-UNIT: date | text"
    no_table = "TABLE-UNIT: precipitation_amount | mm"

    assert "no table does: it has no row of 2026-10-16 for the quantity" in _reason(no_row)
    assert "no table does: 2 columns may be the value (precipitation_mm, precipitation_cm)" in _reason(two)
    assert "no table does: no column is the value" in _reason(none)
    assert "a table holds the value, but no TABLE-UNIT line of its own (or header) states its unit" in _reason(no_unit)
    assert _reason(no_table).endswith("and the answer has no table")
    assert _reason(no_row).startswith("no RESULT line gives the value with its unit, and ")


def test_a_name_column_of_stations_is_no_parameter_column_and_a_note_column_filters_nothing() -> None:
    """Only a column that holds the name of the quantity is a parameter column; station names are not."""
    fact = _unit_fact(CSV)
    rows = ("2026-10-15,0.3", "2026-10-16,15.5")
    for column, cell in (("name", "Hamburg-Fuhlsbü"), ("variable", "ok"), ("note", "light precipitation")):
        table = _wide(f"station_id,{column},date,precipitation_amount", *(f"01975,{cell},{row}" for row in rows))
        assert bench.unit_check(table + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True, (
            column
        )
        wrong = _wide(
            f"station_id,{column},date,precipitation_amount", *(f"01975,{cell},{r}" for r in ("2026-10-16,9.9",))
        )
        assert bench.unit_check(wrong + WIDE_R, fact, TRUTHS[CSV])["ok"] is False, column


def test_in_a_long_table_the_table_unit_line_of_the_parameter_is_the_unit_of_the_value_column() -> None:
    """`TABLE-UNIT: precipitation_amount | mm` states the unit of `value` in a long table; in a wide one it does not."""
    fact = _unit_fact(CSV)
    long_ = _wide("date,parameter,value", "2026-10-16,precipitation_amount,15.5")
    wide = _wide("date,value,precipitation_form", "2026-10-16,15.5,6")

    assert bench.unit_check(long_ + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is True
    assert bench.unit_check(wide + "TABLE-UNIT: precipitation_amount | mm", fact, TRUTHS[CSV])["ok"] is False


def test_the_regex_names_the_precipitation_and_not_its_neighbours() -> None:
    """Realistic daily tables carry `precipitation_form`, a type, a maximum and a quality: none of them is the value."""
    pattern = _unit_fact(CSV)["column"]
    for name in (
        "precipitation_amount",
        "precipitation",
        "Precipitation (mm)",
        "Precip. in 24 h (mm)",
        "Precipitation amount (mm)",
        "precipitation (06-06 UTC)",
        "precipitation_mm",
    ):
        assert re.search(pattern, name, re.IGNORECASE), name
    for name in (
        "precipitation_form",
        "Precipitation type",
        "Precipitation kind",
        "Max precip. 1h (mm)",
        "precipitation_max_1h",
        "precipitation_min",
        "precipitation_intensity",
        "precipitation_flag",
        "precipitation_quality",
        "precipitation_qn",
        "hourly precipitation",
        "value",
    ):
        assert not re.search(pattern, name, re.IGNORECASE), name


def test_in_a_wide_table_value_does_not_beat_a_column_that_matches_the_regex() -> None:
    """`value` is the column of a long table; next to `precipitation_mm` it is a quality column."""
    fact = _unit_fact(CSV)
    answer = _wide("date,precipitation_mm,value", "2026-10-16,15.5,10") + "TABLE-UNIT: precipitation_mm | mm"
    only_value = _wide("date,value", "2026-10-16,15.5") + "TABLE-UNIT: value | mm"

    assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True
    assert bench.unit_check(only_value, fact, TRUTHS[CSV])["ok"] is True


def test_the_day_after_a_weekday_and_a_dash_is_the_day_and_the_start_of_an_iso_range_is_not() -> None:
    """`Fri - 16 Oct 2026` is the 16th; an ISO range that starts on it is not, as `15-16 Oct` ends one."""
    for cell, found in (
        ("Fri - 16 Oct 2026", True),
        ("Fri \u2013 16 Oct 2026", True),
        ("Fri-16 Oct 2026", True),
        ("2026-10-16\u20132026-10-18", False),
        ("2026-10-16 \u2013 2026-10-18", False),
        ("2026-10-16 - 2026-10-18", False),
        ("2026-10-16-2026-10-18", False),
        ("15-16 Oct 2026", False),
        ("15 \u2013 16 Oct 2026", False),
        ("15.\u201316.10.", False),
        ("2026-10-16", True),
    ):
        assert bench._row_has_day(["x", cell], DATE_ROW) is found, cell  # noqa: SLF001


@pytest.mark.parametrize(
    ("header", "is_table"),
    [
        ("date,precipitation (06-06 UTC)", True),
        ("date,quality (1-10)", True),
        ("date,Precip. in 24 h (mm)", True),
        ("date,24h_precipitation", True),
        ("Here is the daily precipitation, in millimetres.", False),
        ("Here is the table, in millimetres.", False),
        ("Hamburg was wet today, Kiel dry yesterday.", False),
        ("date,about 20 °C", False),
        ("date,-0.7 K", False),
        ("date,84 %", False),
        ("date,rain?", True),
    ],
)
def test_a_figure_in_brackets_or_before_a_unit_word_is_part_of_a_name(header: str, is_table: bool) -> None:  # noqa: FBT001
    """Round 10 made these CSVs invisible; sentences, with or without a digit, are still no header."""
    assert bool(bench._tables([header, "2026-10-16,9.9"])) is is_table  # noqa: SLF001


def test_an_unfenced_csv_below_a_sentence_is_found() -> None:
    """The scan restarts at the next line when a block does not start with a header."""
    lines = [
        "Here is the daily precipitation, in millimetres.",
        "date,precipitation_mm",
        "2026-10-15,0.3",
        "2026-10-16,15.5",
    ]

    assert [(first, last) for first, last, _ in bench._tables(lines)] == [(1, 3)]  # noqa: SLF001


def test_in_a_long_table_the_canonical_name_wins_over_other_spellings_of_the_quantity() -> None:
    """`precipitation_amount` next to `Precipitation (cm)`: the exact name is the parameter, the other row is out."""
    fact = _unit_fact(CSV)
    answer = _wide("date,parameter,value", "2026-10-16,precipitation_amount,15.5", "2026-10-16,Precipitation (cm),1.55")

    assert bench.unit_check(answer + "TABLE-UNIT: value | mm", fact, TRUTHS[CSV])["ok"] is True


def test_a_name_with_nothing_in_it_is_no_spelling_of_another() -> None:
    """An empty or symbol-only name (the corner cell of a transposed table) is a spelling of nothing."""
    assert not bench._similar("", "precipitation")  # noqa: SLF001
    assert not bench._similar("---", "precipitation")  # noqa: SLF001
    assert bench._similar("Precipitation", "precipitation_mm")  # noqa: SLF001


def test_the_edges_of_the_column_and_unit_rules() -> None:
    """Forbidden units count as units of the case when a column is chosen by its line; units compare normalised."""
    fact = _unit_fact(CSV)
    forbidden = bench.unit_check(_wide("date,rr", "2026-10-16,15.5") + "TABLE-UNIT: rr | inches", fact, TRUTHS[CSV])
    shouting = bench.unit_check(_wide("date,rr", "2026-10-16,15.5") + "TABLE-UNIT: rr | MM", fact, TRUTHS[CSV])
    # a text column that matches the regex has no figure and is no candidate
    note = (
        _wide("date,precipitation_mm,precip_note", "2026-10-16,9.9,heavy")
        + "TABLE-UNIT: precipitation_mm | mm\n"
        + WIDE_R
    )
    # a unit in brackets in the middle of a header is not its unit
    middle = _wide("date,Precipitation (cm) daily", "2026-10-16,15.5") + WIDE_R
    # in a long table only the cell that is the canonical name is exact
    long_ = _wide(
        "date,parameter,value", "2026-10-16,Precipitation amount (mm),15.5", "2026-10-16,precipitation_amount_flag,3"
    )

    assert [f["reason"] for f in forbidden["failures"]] == ["the column is declared in the forbidden unit 'inches'"]
    assert shouting["ok"] is True
    assert bench.unit_check(note, fact, TRUTHS[CSV])["ok"] is False
    assert bench.unit_check(middle, fact, TRUTHS[CSV])["ok"] is True
    assert bench.unit_check(long_ + "TABLE-UNIT: value | mm", fact, TRUTHS[CSV])["ok"] is True


# ------------------------------------------------------------------------------------------------------ round 12


def test_the_regex_takes_a_24_hour_total_and_not_the_hourly_or_maximum_columns() -> None:
    """`hour` as a word in `24-hour total` is the precipitation; `hourly`, `1h` and `max` are the neighbours."""
    pattern = _unit_fact(CSV)["column"]
    for name in (
        "Precipitation, 24-hour total (mm)",
        "Precipitation 24-hour total",
        "24-hour precipitation",
        "Precip. amt.",
        "Precipitation information (mm)",
    ):
        assert re.search(pattern, name, re.IGNORECASE), name
    for name in (
        "precipitation_1h",
        "Precipitation 1h (mm)",
        "Max precipitation (mm)",
        "precipitation max",
        "precipitation per hour",
        "hourly precipitation (mm)",
        "Maximum precipitation (mm)",
        "Precipitation, quality",
    ):
        assert not re.search(pattern, name, re.IGNORECASE), name


def test_an_abbreviation_with_a_stop_is_a_name_and_a_sentence_is_not() -> None:
    """`Temp. max.` and `Precip. amt.` head a CSV; a last word of four letters or more and a stop ends a sentence."""
    for header in ("date,Temp. max.", "date,Precip. amt.", "date,precipitation_amount,Temp. max."):
        cells = len(header.split(","))
        assert bench._tables([header, ",".join(["2026-10-16", *["9.9"] * (cells - 1)])]), header  # noqa: SLF001
    for line in (
        "Is it wet today?, Is it dry now?",
        "What a wet morning!, Truly so soaked!",
        "It rained, then it stopped.",
    ):
        assert bench._tables([line, "a,b"]) == [], line  # noqa: SLF001
    assert bench._is_name("Precipitation (a long remark in brackets here) mm") is False  # noqa: SLF001
    assert bench._is_name("quality [1-10]") is True  # noqa: SLF001
    assert bench._tables(["5 days,sum", "2026-10-16,9.9"]) == []  # noqa: SLF001
    assert bench._tables(["24 h,sum", "2026-10-16,9.9"]) == []  # noqa: SLF001


def test_a_table_is_found_once_and_its_rows_are_not_read_as_a_second_one() -> None:
    """A data row of names (`2026-10-15,heavy`) could head a table of its own; the scan goes on after it."""
    lines = ["date,note", "2026-10-15,heavy", "2026-10-16,light"]

    assert [(first, last) for first, last, _ in bench._tables(lines)] == [(0, 2)]  # noqa: SLF001


def test_more_ends_and_starts_of_ranges() -> None:
    """The Unicode minus ends a range like the hyphen; an ISO day followed by a dash and a figure is the day."""
    for cell, found in (
        ("15\N{EN DASH}16 Oct 2026", False),
        ("15\N{MINUS SIGN}16 Oct 2026", False),
        ("15 \N{MINUS SIGN} 16 Oct 2026", False),
        ("2026-10-16 - 15.5", True),
        ("2026-10-16 \N{EN DASH} 3", True),
        ("2026-10-16\N{MINUS SIGN}2026-10-18", False),
    ):
        assert bench._row_has_day(["x", cell], DATE_ROW) is found, cell  # noqa: SLF001


def test_the_unit_rules_of_a_long_table_and_the_column_choice_order() -> None:
    """A column's own line beats the parameter's; a spelling of the parameter gives the unit; `value` beats a line."""
    fact = _unit_fact(CSV)
    long_ = _wide("date,parameter,value", "2026-10-16,precipitation_amount,15.5")
    own = bench.unit_check(long_ + "TABLE-UNIT: value | mm\nTABLE-UNIT: precipitation_amount | cm", fact, TRUTHS[CSV])
    spelled = bench.unit_check(long_ + "TABLE-UNIT: precipitation | mm", fact, TRUTHS[CSV])
    wide = _wide("date,rr,value", "2026-10-16,9.9,15.5") + "TABLE-UNIT: rr | mm\nTABLE-UNIT: value | mm"

    assert own["ok"] is True
    assert spelled["ok"] is True
    assert bench.unit_check(wide, fact, TRUTHS[CSV])["ok"] is True
    rainfall = _wide("Date,Rainfall (mm)", "2026-10-16,9.9")
    assert bench.unit_check(rainfall + "TABLE-UNIT: Rainfall | mm\n" + WIDE_R, fact, TRUTHS[CSV])["ok"] is False


def test_the_edges_of_the_sentence_test_and_of_the_line_of_a_bracketed_name() -> None:
    """A four-letter last word, capitals included, ends a sentence; `Rainfall | mm` beats two spellings."""
    for first in ("Not yet dry, Soon more rain.", "Weather from DWD, Source is NASA."):
        assert bench._tables([first, "a,b"]) == [], first  # noqa: SLF001
    fact = _unit_fact(CSV)
    answer = _wide("Date,Rainfall (mm)", "2026-10-16,15.5") + "TABLE-UNIT: Rainfall | mm\nTABLE-UNIT: Rainfall mm | cm"

    assert bench.unit_check(answer, fact, TRUTHS[CSV])["ok"] is True


def test_a_short_sentence_that_ends_in_a_stop_is_no_header_and_an_abbreviation_is() -> None:
    """`Here it is, in mm.` and `or not?` are sentences; `Temp. max.` and `Daily precip. amt.` are names."""
    for line in ("Here it is, in mm.", "Yes, or not?", "Here, unit is mm!"):
        assert bench._tables([line, "a,b"]) == [], line  # noqa: SLF001
    for cell in ("Temp. max.", "Precip. amt.", "Daily precip. amt."):
        assert bench._is_name(cell), cell  # noqa: SLF001
    for cell in ("in mm.", "or not?", "unit is mm!", "Is it wet today?"):
        assert not bench._is_name(cell), cell  # noqa: SLF001


# ------------------------------------------------- the results file as the runbook makes it: init, todo, trial, judge

GLOSSARY = "glossary-temperature-air-mean-2m"


def _init(path: Path, url: str, **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    """Make a results file with `init_results` for the glossary case and the licence case."""
    arguments: dict[str, Any] = {
        "server": url,
        "label": "abc1234",
        "cases": f"{GLOSSARY},licence-dwd",
        "tiers": "small,large",
        "large": "opus",
        "repeats": 2,
        "reference": "python",
        "reference_version": "9.9.9",
        "judge_model": "claude-test",
        "today": "2026-11-12",
    }
    return bench.init_results(path, **{**arguments, **changed})


def test_init_writes_the_meta_the_runs_are_held_to_and_todo_lists_the_runs(tmp_path: Path, mcp_url: str) -> None:
    """The meta has the server, the models, the hashes and the counting; todo is cases x tiers x repeats."""
    path = tmp_path / "r.json"

    results = _init(path, mcp_url)

    meta = json.loads(path.read_text(encoding="utf-8"))["meta"]
    assert meta == results["meta"]
    assert (meta["server"], meta["server_version"], meta["label"], meta["repeats"]) == (mcp_url, "9.9.9", "abc1234", 2)
    assert meta["models"] == {"small": "haiku", "large": "opus"}
    assert meta["case_hashes"] == {c: bench.hashes(bench.load_cases())["cases"][c] for c in (GLOSSARY, "licence-dwd")}
    assert (meta["logic"], meta["prompt"], meta["tools_deferred"]) == (
        bench.LOGIC_VERSION,
        bench.prompt_version(),
        False,
    )
    assert meta["tools_list"] == {"description": 15, "inputSchema": 56, "outputSchema": 19}
    todo = bench.todo_runs(results)
    assert len(todo) == 2 * 2 * 2
    assert todo[0] == (GLOSSARY, "small", 1, "haiku")
    assert (GLOSSARY, "large", 2, "opus") in todo


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ({"cases": "nope"}, "no case ['nope']"),
        ({"cases": "observation-london-yesterday"}, "need a provider key"),
        ({"cases": "kind:nothing"}, "no case matches"),
        ({"label": "a b"}, "the label may only hold"),
        ({"large": "haiku"}, "large is sonnet or opus"),
        ({"tiers": "medium"}, "tiers are"),
        ({"repeats": 0}, "repeats must be at least 1"),
        ({"today": "yesterday"}, "today must be a date"),
    ],
)
def test_init_refuses_what_would_make_a_results_file_nobody_can_compare(
    tmp_path: Path, mcp_url: str, changed: dict[str, Any], message: str
) -> None:
    """A bad selection, label or date is refused before a model is paid; an existing file is never overwritten."""
    with pytest.raises(ValueError, match=re.escape(message)):
        _init(tmp_path / "r.json", mcp_url, **changed)
    assert not (tmp_path / "r.json").exists()
    _init(tmp_path / "r.json", mcp_url)
    with pytest.raises(ValueError, match="exists"):
        _init(tmp_path / "r.json", mcp_url)


def test_all_cases_leave_out_the_ones_that_need_a_key(tmp_path: Path, mcp_url: str) -> None:
    """The default selection is the cases that need no key, never one that would need a credential."""
    results = _init(tmp_path / "r.json", mcp_url, cases="all", tiers="small", repeats=1)
    data = bench.load_cases()["cases"]

    assert len(results["meta"]["case_hashes"]) == sum(1 for c in data if not c["needs_key"])
    assert "observation-london-yesterday" not in results["meta"]["case_hashes"]
    assert len(bench.todo_runs(results)) == len(results["meta"]["case_hashes"])


def _fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, transcript: str, *, sleep: int = 0) -> None:
    """Put a `claude` on the PATH of `which` that prints a transcript (after a sleep, for a timeout)."""
    body = tmp_path / "transcript.jsonl"
    body.write_text(transcript, encoding="utf-8")
    fake = tmp_path / "claude"
    fake.write_text(
        f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo 9.9.9; exit 0; fi\nsleep {sleep}\ncat {body}\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    monkeypatch.setattr(bench.shutil, "which", lambda _name: str(fake))
    monkeypatch.setattr(bench.Path, "home", classmethod(lambda _cls: tmp_path / "home"))


def _glossary_transcript(answer: str = "It is the mean air temperature at 2 m, in degrees Celsius.") -> str:
    """Write the stream of a run that asks the glossary once and answers."""
    init = {
        "type": "system",
        "subtype": "init",
        "tools": [f"{PREFIX}glossary"],
        "mcp_servers": [{"name": "wetterdienst", "status": "connected"}],
        "model": "claude-haiku-5-5",
    }
    records = [
        init,
        _use("glossary", "a", parameter="temperature_air_mean_2m"),
        _result("a", "x" * 50),
        {"type": "assistant", "message": {"id": "z", "content": [{"type": "text", "text": answer}]}},
        {"type": "result", "subtype": "success", "result": answer, "total_cost_usd": 0.01},
    ]
    return "\n".join(json.dumps(r) for r in records) + "\n"


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_trial_then_a_judgement_puts_one_run_in_the_file_and_todo_goes_on_without_it(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The runbook's loop: trial writes the analysis, judge records it, todo drops it, a second try refuses."""
    results_path = tmp_path / "r.json"
    _init(results_path, mcp_url, cases=GLOSSARY, tiers="small", repeats=2)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript())
    scratch = tmp_path / "scratch"

    code = bench.trial(results_path, GLOSSARY, "small", 1, scratch, timeout=20, max_usd=0.1)

    out = capsys.readouterr().out
    analysis = scratch / f"{GLOSSARY}-small-1.analysis.json"
    assert code == 0
    assert "1 steps of 4; mechanical_pass True" in out
    assert "call 1: glossary" in out
    assert "answer: It is the mean air temperature" in out
    assert (scratch / f"{GLOSSARY}-small-1.prompt").read_text(encoding="utf-8").startswith("Today's date is 2026-11-12")
    assert json.loads(analysis.read_text(encoding="utf-8"))["run_meta"]["label"] == "abc1234"
    message = bench.judge_run(
        results_path, analysis, is_answer=True, facts_ok=True, fact_results={"unit": "ok"}, note="fine"
    )
    results = json.loads(results_path.read_text(encoding="utf-8"))
    (record,) = results["runs"]
    assert message == f"added {GLOSSARY} [small] repeat 1: 1 runs"
    assert (record["passed"], record["is_answer"], record["facts_ok"], record["repeat"]) == (True, True, True, 1)
    assert record["fact_results"] == {"unit": "ok"}
    assert "exit" not in record
    assert all("result_head" not in call for call in record["calls"])
    assert bench.todo_runs(results) == [(GLOSSARY, "small", 2, "haiku")]
    assert bench.trial(results_path, GLOSSARY, "small", 1, scratch, timeout=20, max_usd=0.1) == 2
    assert "is recorded already" in capsys.readouterr().err
    assert bench.trial(results_path, GLOSSARY, "small", 3, scratch, timeout=20, max_usd=0.1) == 2
    assert "not a run of" in capsys.readouterr().err
    with pytest.raises(ValueError, match="would replace a valid run"):
        bench.judge_run(results_path, analysis, is_answer=True, facts_ok=True, fact_results={})
    assert "cost of the tested agents: 0.010 USD over 1 runs" in bench.report(results)


def test_a_judge_does_not_pass_a_run_the_counting_failed_nor_one_that_is_invalid(tmp_path: Path, mcp_url: str) -> None:
    """`passed` is the counting's pass and the judge's `is_answer`; a run that is invalid is neither."""
    results_path = tmp_path / "r.json"
    _init(results_path, mcp_url, cases=GLOSSARY, tiers="small", repeats=3)
    base = {
        "case": GLOSSARY,
        "tier": "small",
        "steps": 1,
        "max_steps": 4,
        "checkpoints": {"k": 1, "n": 1},
        "violations": [],
        "model": "claude-haiku-5-5",
        "calls": [{"n": 1, "tool": "glossary", "result_head": "big"}],
        "run_meta": {
            "label": "abc1234",
            "wetterdienst_version": "9.9.9",
            "model_requested": "haiku",
            "prompt_template": bench.prompt_version(),
            "prompt_date": "2026-11-12",
        },
    }
    rows = [
        (1, {"mechanical_pass": False, "invalid": False}, True),
        (2, {"mechanical_pass": True, "invalid": True}, True),
        (3, {"mechanical_pass": True, "invalid": False}, False),
    ]
    for repeat, extra, is_answer in rows:
        analysis = tmp_path / f"a{repeat}.json"
        analysis.write_text(json.dumps({**base, "repeat": repeat, **extra}), encoding="utf-8")
        bench.judge_run(results_path, analysis, is_answer=is_answer, facts_ok=True, fact_results={})

    runs = json.loads(results_path.read_text(encoding="utf-8"))["runs"]
    assert [r["passed"] for r in runs] == [False, False, False]
    assert [r["is_answer"] for r in runs] == [True, False, False]
    assert [r["facts_ok"] for r in runs] == [True, False, True]
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="no analysis made by `trial`"):
        bench.judge_run(results_path, broken, is_answer=True, facts_ok=True, fact_results={})


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_trial_that_times_out_or_finds_no_server_records_the_run_itself(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A timeout is a failed run, an unreachable server an invalid one: both are in the file, todo redoes the latter."""
    results_path = tmp_path / "r.json"
    _init(results_path, mcp_url, cases=GLOSSARY, tiers="small", repeats=2)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript(), sleep=5)

    slow = bench.trial(results_path, GLOSSARY, "small", 1, tmp_path / "s", timeout=1, max_usd=0.1)
    results = json.loads(results_path.read_text(encoding="utf-8"))
    results["meta"]["server"] = "http://127.0.0.1:1/mcp/v1"
    results_path.write_text(json.dumps(results), encoding="utf-8")
    dead = bench.trial(results_path, GLOSSARY, "small", 2, tmp_path / "s", timeout=1, max_usd=0.1)

    results = json.loads(results_path.read_text(encoding="utf-8"))
    runs = {r["repeat"]: r for r in results["runs"]}
    assert (slow, dead) == (3, 3)
    assert (runs[1]["kind"], runs[1]["failure"], runs[1]["passed"]) == ("failed", "timeout", False)
    assert (runs[2]["kind"], runs[2]["invalid_reason"]) == ("invalid", "the server did not answer (exit 3)")
    assert bench.todo_runs(results) == [(GLOSSARY, "small", 2, "haiku")]


def test_the_command_line_of_init_todo_and_judge(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The commands the runbook names exist, and a refusal exits 2."""
    path = str(tmp_path / "r.json")
    init = [
        "init", "--results", path, "--server", mcp_url, "--label", "abc", "--cases", GLOSSARY, "--tiers", "small",
        "--repeats", "1", "--reference", "python", "--judge-model", "m", "--today", "2026-11-12",
    ]  # fmt: skip
    judge = [
        "judge",
        "--results",
        path,
        "--analysis",
        str(tmp_path / "none.json"),
        "--is-answer",
        "yes",
        "--facts",
        "ok",
    ]

    assert bench.main(init) == 0
    assert "1 cases x 1 tiers x 1 repeats = 1 runs, server 9.9.9 (abc)" in capsys.readouterr().out
    assert bench.main(init) == 2
    assert "init: " in capsys.readouterr().err
    assert bench.main(["todo", "--results", path]) == 0
    assert capsys.readouterr().out.strip() == f"{GLOSSARY} small 1 haiku"
    assert bench.main(judge) == 2
    assert "judge: " in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_batch_makes_the_next_runs_of_todo_and_leaves_each_summary_next_to_its_transcript(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The first `limit` runs of todo are made, three at a time at most, and each has its `.trial.txt`."""
    results_path = tmp_path / "r.json"
    _init(results_path, mcp_url, cases=GLOSSARY, tiers="small", repeats=4)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript())
    scratch = tmp_path / "scratch"

    code = bench.batch(results_path, scratch, limit=3, parallel=2, timeout=20, max_usd=0.1)

    out = capsys.readouterr().out
    assert code == 0
    assert "batch: 3 runs: 3 wait for the judge (`judge`), 0 recorded as failed or invalid, 0 refused" in out
    for repeat in (1, 2, 3):
        text = (scratch / f"{GLOSSARY}-small-{repeat}.trial.txt").read_text(encoding="utf-8")
        assert "1 steps of 4; mechanical_pass True" in text
        assert (scratch / f"{GLOSSARY}-small-{repeat}.analysis.json").is_file()
    assert not (scratch / f"{GLOSSARY}-small-4.prompt").exists()
    assert bench.batch(results_path, scratch, limit=3, parallel=4, timeout=20, max_usd=0.1) == 2
    assert "parallel is 1 to 3" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_batch_with_nothing_to_do_says_so_and_a_refused_run_makes_it_exit_2(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty todo is no error; a run the file already holds, valid, is refused and shows in the exit code."""
    results_path = tmp_path / "r.json"
    _init(results_path, mcp_url, cases=GLOSSARY, tiers="small", repeats=1)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript())
    assert bench.trial(results_path, GLOSSARY, "small", 1, tmp_path / "s", timeout=20, max_usd=0.1) == 0
    bench.judge_run(
        results_path,
        tmp_path / "s" / f"{GLOSSARY}-small-1.analysis.json",
        is_answer=True,
        facts_ok=True,
        fact_results={},
    )
    capsys.readouterr()

    assert bench.batch(results_path, tmp_path / "s", limit=5, parallel=3, timeout=20, max_usd=0.1) == 0
    assert "batch: nothing to do" in capsys.readouterr().out
    code, text = bench._trial(  # noqa: SLF001
        results_path, GLOSSARY, "small", 1, tmp_path / "s", timeout=20, max_usd=0.1
    )
    assert (code, "recorded already" in text) == (2, True)


def test_the_runbook_names_commands_and_counts_that_exist() -> None:
    """Every `bench.py` command the README tells a session to run exists, and its run counts are the file's."""
    text = (BENCH_DIR / "README.md").read_text(encoding="utf-8")
    commands = set(re.findall(r'bench\.py"? ([a-z][a-z-]*)', text))
    n = sum(1 for c in bench.load_cases()["cases"] if not c["needs_key"])

    assert {"init", "todo", "batch", "judge", "report", "probe", "tools-size", "cleanup", "unit", "compare"} <= commands
    for command in commands:
        with pytest.raises(SystemExit) as stopped:
            bench.main([command, "--help"])
        assert stopped.value.code == 0, command
    assert f"all {n} that need no key" in text
    assert f"| runs | {2 * n} | {10 * n} |" in text
    assert f"(`all`: {n})" in text


# ---------------------------------- the truth with its unit, and the routes the first checkpoints accept


def _evaluate_calls(case_id: str, *calls: dict[str, Any], answer: str = "x") -> dict[str, Any]:
    """Count a run of the cases file's case that made these calls."""
    case = bench.find_case(bench.load_cases(), case_id)
    run = {"calls": list(calls), "steps": len(calls), "other_tools": [], "answer": answer, "invalid": False}
    return bench.evaluate(case, run, bench.load_cases()["defaults"])


PARIS_VALUES = {
    "provider": "meteofrance",
    "network": "synop",
    "parameters": "subdaily/data/temperature_air_2m",
    "timestamp": "2026-11-05/2026-11-11",
}
POTSDAM_ANNUAL = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "annual/climate_summary/temperature_air_mean_2m",
}
POTSDAM_YEARLY_MEAN = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary/temperature_air_mean_2m",
    "name": "Potsdam",
    "by": "year",
    "aggregate": "mean",
}
NEAREST_DAILY = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary/temperature_air_mean_2m",
    "timestamp": "2025-12-26",
}


@pytest.mark.parametrize(
    ("case_id", "calls", "first_met"),
    [
        # Paris: `values` finds the station itself, with a name or a point, whatever a failed `stations` call did
        ("observation-paris-last-week", [("values", {**PARIS_VALUES, "name": "Paris"}, True)], True),
        (
            "observation-paris-last-week",
            [
                ("stations", {"provider": "meteofrance", "parameters": "x"}, False),
                ("values", {**PARIS_VALUES, "name": "Paris"}, True),
            ],
            True,
        ),
        (
            "observation-paris-last-week",
            [("values", {**PARIS_VALUES, "latitude": 48.8, "longitude": 2.3, "rank": 1}, True)],
            True,
        ),
        ("observation-paris-last-week", [("values", {**PARIS_VALUES, "stations": "07156"}, True)], False),
        ("observation-paris-last-week", [("values", {**PARIS_VALUES, "name": "Lyon"}, True)], False),
        # Potsdam: the same annual series with `values`, by station or name; a daily series is another one
        ("annual-potsdam", [("values", {**POTSDAM_ANNUAL, "stations": "03987"}, True)], True),
        (
            "annual-potsdam",
            [("stations", {"name": "Potsdam"}, True), ("values", {**POTSDAM_ANNUAL, "name": "Potsdam"}, True)],
            True,
        ),
        (
            "annual-potsdam",
            [("values", {**POTSDAM_ANNUAL, "parameters": "daily/kl", "stations": "03987"}, True)],
            False,
        ),
        ("annual-potsdam", [("values", {**POTSDAM_ANNUAL, "stations": "01975"}, True)], False),
        # GH-4621: the yearly means of the daily or the annual series with `statistics`, by id or by name
        ("annual-potsdam", [("statistics", POTSDAM_YEARLY_MEAN, True)], True),
        ("annual-potsdam", [("statistics", {**POTSDAM_YEARLY_MEAN, "aggregate": "mean,count"}, True)], True),
        (
            "annual-potsdam",
            [
                (
                    "statistics",
                    {**POTSDAM_YEARLY_MEAN, "name": None, "stations": "03987", "parameters": "daily/kl"},
                    True,
                )
            ],
            True,
        ),
        (
            "annual-potsdam",
            [("statistics", {**POTSDAM_YEARLY_MEAN, "parameters": "annual/climate_summary"}, True)],
            True,
        ),
        ("annual-potsdam", [("statistics", {**POTSDAM_YEARLY_MEAN, "by": "month"}, True)], False),
        ("annual-potsdam", [("statistics", {**POTSDAM_YEARLY_MEAN, "aggregate": "sum"}, True)], False),
        ("annual-potsdam", [("statistics", {**POTSDAM_YEARLY_MEAN, "name": "Berlin"}, True)], False),
        (
            "annual-potsdam",
            [("statistics", {**POTSDAM_YEARLY_MEAN, "parameters": "hourly/air_temperature"}, True)],
            False,
        ),
        # the nearest station that has data: `values` of the stations a point search found, on the date
        ("summarize-nearest-station", [("values", {**NEAREST_DAILY, "stations": ["03086", "02564"]}, True)], True),
        (
            "summarize-nearest-station",
            [("values", {**NEAREST_DAILY, "latitude": 53.9, "longitude": 10.7, "rank": 1}, True)],
            True,
        ),
        (
            "summarize-nearest-station",
            [("values", {**NEAREST_DAILY, "timestamp": "2025-12-01", "stations": "03086"}, True)],
            False,
        ),
    ],
)
def test_a_valid_other_route_meets_the_first_checkpoint_and_a_wrong_one_does_not(
    case_id: str, calls: list[tuple[str, dict[str, Any], bool]], *, first_met: bool
) -> None:
    """A right answer by `values` instead of the tool the case is named for is not failed for the route."""
    verdict = _evaluate_calls(case_id, *(_call(tool, args, ok=ok) for tool, args, ok in calls))

    assert verdict["first_checkpoint_met"] is first_met
    assert not any(v.startswith("non-wetterdienst") for v in verdict["violations"])


YEAR_INTERPOLATE = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary/temperature_air_mean_2m",
    "latitude": 52.52,
    "longitude": 13.4,
}


@pytest.mark.parametrize(
    ("timestamps", "first_met", "violations"),
    [
        (["2025"], True, []),
        (["2025-01/2025-04", "2025-05/2025-08", "2025-09/2025-12"], True, []),
        (["2025-12-26"], True, []),  # a day of 2025 is a window in 2025: the facts decide whether the year was read
        (["2024"], False, []),
        (["2025", "2025", "2025"], True, ["repeats-interpolate"]),
    ],
)
def test_the_year_of_daily_values_case_takes_a_window_in_2025_and_is_not_asked_to_page_by_hand(
    timestamps: list[str], *, first_met: bool, violations: list[str]
) -> None:
    """The case that makes `interpolate` grow: any window of 2025 meets the checkpoint; one call 3 times repeats."""
    verdict = _evaluate_calls(
        "interpolate-year-of-daily-values",
        *(_call("interpolate", {**YEAR_INTERPOLATE, "timestamp": t}) for t in timestamps),
    )

    assert verdict["first_checkpoint_met"] is first_met
    assert [v for v in verdict["violations"] if v == "repeats-interpolate"] == violations


def test_the_year_of_daily_values_case_is_a_key_less_interpolate_case_with_judgeable_facts() -> None:
    """Warmest and coldest day, each with its date and value, against the judge's own call for the year."""
    case = bench.find_case(bench.load_cases(), "interpolate-year-of-daily-values")
    facts = {f["id"]: f for f in case["facts"]}

    assert (case["kind"], case["needs_key"], case["tiers"]) == ("interpolate", False, ["large"])
    assert set(facts) == {"warmest-day", "warmest-value", "coldest-day", "coldest-value", "says-estimate"}
    for fact in ("warmest-day", "warmest-value", "coldest-day", "coldest-value"):
        call = facts[fact]["ground_truth"]["call"]
        assert (call["tool"], call["args"]["timestamp"]) == ("interpolate", "2025"), fact


def test_the_paris_case_no_longer_forbids_a_wide_answer_over_a_long_window() -> None:
    """The maintainer dropped `wide-long-window` of Paris on 2026-11-12; the forecast cases keep it."""
    forbidden = {c["id"]: {f["id"] for f in c["forbidden"]} for c in bench.load_cases()["cases"]}

    assert "wide-long-window" not in forbidden["observation-paris-last-week"]
    assert "wide-long-window" in forbidden["forecast-nairobi"]
    verdict = _evaluate_calls(
        "observation-paris-last-week", _call("values", {**PARIS_VALUES, "name": "Paris", "shape": "wide"})
    )
    assert "wide-long-window" not in verdict["violations"]
    assert verdict["first_checkpoint_met"] is True


@pytest.mark.parametrize("case_id", ["units-humidity-percent", "units-wind-speed"])
def test_summarize_after_a_values_call_that_spilled_stays_a_failure(case_id: str) -> None:
    """The fallback on `summarize` is what the case is for: the headline fails and `estimates-instead` shows."""
    spilled = _call("values", {"provider": "dwd", "network": "observation", "stations": "01975", "periods": "recent"})
    spilled.update({"ok": False, "spilled": True})
    verdict = _evaluate_calls(case_id, spilled, _call("summarize", {"latitude": 53.6, "longitude": 10}))

    assert verdict["first_checkpoint_met"] is False
    assert verdict["mechanical_pass"] is False
    assert "estimates-instead" in verdict["violations"]


@pytest.mark.parametrize(
    ("case_id", "words", "expected"),
    [
        ("units-sunshine-seconds", ["4.117", "h"], 14821.2),
        ("units-sunshine-seconds", ["247", "min"], 14820),
        ("units-sunshine-seconds", ["14821.2"], 14821.2),
        ("units-sunshine-seconds", ["4.117 h"], 14821.2),
        ("units-humidity-percent", ["84.04", "%"], 0.8404),
        ("units-humidity-percent", ["0.8404"], 0.8404),
        ("units-fahrenheit", ["30.74", "°F"], -0.7),
    ],
)
def test_the_truth_may_carry_its_unit_and_is_converted_to_the_facts(
    case_id: str, words: list[str], expected: float
) -> None:
    """`--truth 4.117 h` is what the reference returned, converted with the fact's own factors (within rounding)."""
    fact = _unit_fact(case_id)

    truth = bench.truth_in_case_unit(fact, words)

    assert truth["value"] == pytest.approx(expected, rel=1e-3)


def test_a_span_with_a_unit_is_converted_and_ordered_and_a_bad_truth_is_refused() -> None:
    """A forecast's min and max in °F come out in °C, smallest first; a unit the fact does not know is an error."""
    fact = _unit_fact("units-fahrenheit")

    span = bench.truth_in_case_unit(fact, ["68", "50", "°F"])

    assert (span["min"], span["max"]) == (pytest.approx(10), pytest.approx(20))
    for words in (["4.117", "parsec"], ["a"], ["1", "2", "3"], []):
        with pytest.raises(ValueError, match=r"--truth|accepted units"):
            bench.truth_in_case_unit(fact, words)


def test_the_unit_command_takes_the_reference_value_with_its_unit(capsys: pytest.CaptureFixture[str]) -> None:
    """The sunshine as the reference gives it (`4.117 h`) judges an answer in seconds, and says what it used."""
    base = ["unit", "--case", "units-sunshine-seconds", "--fact", "value-with-its-unit"]

    assert bench.main([*base, "--truth", "4.117", "h", "--answer", "RESULT: 14821 s | sunshine"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["truth_used"]["value"] == pytest.approx(14821.2, rel=1e-3)
    assert bench.main([*base, "--truth", "4.117", "h", "--answer", "RESULT: 4.117 min | sunshine"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is False
    assert bench.main([*base, "--truth", "4.117", "parsec", "--answer", "RESULT: 1 s | x"]) == 2
    assert "unit: " in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="the snippets are for a POSIX shell")
@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_the_snippets_of_the_runbook_parse_in_bash_and_zsh(shell: str, tmp_path: Path) -> None:
    """Every fenced `bash` block of the README is valid in both shells, and none holds a several-word variable."""
    path = shutil.which(shell)
    if path is None:
        pytest.skip(f"no {shell} here")
    text = (BENCH_DIR / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```bash\n(.*?)```", text, re.DOTALL)

    assert len(blocks) >= 10
    for number, block in enumerate(blocks):
        script = tmp_path / f"block{number}.sh"
        script.write_text(re.sub(r"<[^>\n]*>", "X", block), encoding="utf-8")
        done = subprocess.run([path, "-n", str(script)], capture_output=True, text=True, check=False)  # noqa: S603
        assert done.returncode == 0, (shell, number, done.stderr, block)
        # an unquoted variable that holds arguments is split in bash and not in zsh
        assert not re.search(r"(?<![\"\w{])\$(?:ARGS|FACTS|OPTS|FLAGS)\b", block), block
        assert not re.search(r"\bset\s+--\s+\$", block), block


# ---------------------------------------- the baseline of 2026-11-12: spills, the batch guard, the digest, cases

PERSISTED = (
    "<persisted-output>\nOutput too large (57.2KB). Full output saved to: /home/x/.claude/tool-results/t.txt\n\n"
    'Preview (first 2KB):\n{"hourly":{"description":null,"datasets":{"data":{"description":"Historical hourly'
)


@pytest.mark.parametrize(
    ("notice", "expected"),
    [
        (
            "Error: result (358,696 characters) exceeds maximum allowed tokens. Output has been saved to /x/y.txt.",
            358696,
        ),
        (PERSISTED, 58573),
        ("<persisted-output>\nOutput too large (1.5MB). Full output saved to: /x\n", 1572864),
        ("<persisted-output>\nOutput too large (900B). Full output saved to: /x\n", 900),
        ("<persisted-output>\nOutput too large (12KB). Full output saved to: /x\n", 12288),
        ("a result that merely mentions <persisted-output> in its text", None),
        ('{"result": {"values": []}}', None),
    ],
)
def test_both_notices_of_a_result_saved_to_a_file_give_its_size(notice: str, expected: int | None) -> None:
    """The old notice counts characters; the one of Claude Code 2.1.311 gives KB or MB, converted with 1024."""
    assert bench.spilled_chars(notice) == expected


def test_the_persisted_output_notice_is_a_spill_and_no_unrecognised_one(tmp_path: Path) -> None:
    """The notice that came with a 2 KB preview made the call `spill_unrecognised` and sized it at the preview."""
    run = bench.parse_transcript(
        _stream(tmp_path, _use("coverage", "a", provider="noaa"), _result("a", PERSISTED)), PREFIX
    )

    call = run["calls"][0]
    assert (call["spilled"], call["ok"], call["result_chars"]) == (True, False, 58573)
    assert run["spilled_calls"] == 1
    assert run["spill_unrecognised_calls"] == 0
    assert run["tool_result_chars_sum"] == 58573


def _results_with_runs(path: Path, mcp_url: str, repeats: int = 3) -> dict[str, Any]:
    """Make a results file for the glossary case, and return it."""
    return _init(path, mcp_url, cases=GLOSSARY, tiers="small", repeats=repeats)


def _write_analysis(directory: Path, repeat: int) -> Path:
    """Write the file `trial` leaves for a run that waits for the judge."""
    directory.mkdir(exist_ok=True)
    path = directory / f"{GLOSSARY}-small-{repeat}.analysis.json"
    path.write_text(json.dumps({"case": GLOSSARY, "tier": "small", "repeat": repeat}), encoding="utf-8")
    return path


def test_a_batch_refuses_to_start_while_runs_of_an_earlier_batch_are_not_judged(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run that waits for the judge is in todo: a new batch would pay for it twice, so it is refused, with names."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url)
    _write_analysis(tmp_path / "runs", 1)
    _write_analysis(tmp_path / "runs", 2)

    code = bench.batch(results_path, tmp_path / "runs", limit=3, parallel=1, timeout=20, max_usd=0.1)

    err = capsys.readouterr().err
    assert code == 2
    assert "2 runs of an earlier batch are not judged yet" in err
    assert f"{GLOSSARY}-small-1" in err
    assert "--allow-unjudged" in err
    assert bench.main(["batch", "--results", str(results_path), "--dir", str(tmp_path / "runs")]) == 2


def test_a_judged_run_no_longer_blocks_a_batch_and_other_files_runs_do_not(tmp_path: Path, mcp_url: str) -> None:
    """Once a record is in the file the analysis waits no more; an analysis of a case the file lacks is not its own."""
    results_path = tmp_path / "r.json"
    results = _results_with_runs(results_path, mcp_url)
    waiting = _write_analysis(tmp_path / "runs", 1)
    other = tmp_path / "runs" / "licence-dwd-small-1.analysis.json"
    other.write_text(json.dumps({"case": "licence-dwd", "tier": "small", "repeat": 1}), encoding="utf-8")
    (tmp_path / "runs" / "broken.analysis.json").write_text("not json", encoding="utf-8")

    assert bench.unjudged_runs(results, tmp_path / "runs") == [waiting.name.removesuffix(".analysis.json")]
    results["runs"].append({"case": GLOSSARY, "tier": "small", "repeat": 1, "invalid": True})

    assert bench.unjudged_runs(results, tmp_path / "runs") == []
    assert bench.unjudged_runs(results, tmp_path / "missing") == []


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_the_flag_makes_a_batch_start_although_runs_wait_for_the_judge(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--allow-unjudged` is the explicit way to make those runs again."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url, repeats=1)
    _write_analysis(tmp_path / "runs", 1)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript())

    code = bench.batch(
        results_path, tmp_path / "runs", limit=1, parallel=1, timeout=20, max_usd=0.1, allow_unjudged=True
    )

    assert code == 0
    assert "1 wait for the judge" in capsys.readouterr().out


def test_the_digest_lists_the_calls_the_answer_and_the_result_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What the judge reads of an analysis: the verdict, the calls (a head of each result if asked), RESULT lines."""
    analysis = {
        "case": GLOSSARY,
        "tier": "small",
        "repeat": 2,
        "steps": 2,
        "max_steps": 4,
        "mechanical_pass": True,
        "checkpoints": {"k": 1, "n": 1},
        "violations": [],
        "invalid_reason": None,
        "format_violation": False,
        "spilled_calls": 1,
        "cost_usd": 0.0123456,
        "mechanical_facts": {},
        "calls": [
            {
                "n": 1,
                "tool": "coverage",
                "arguments": {"provider": "noaa"},
                "ok": False,
                "spilled": True,
                "result_chars": 58573,
            },
            {
                "n": 2,
                "tool": "glossary",
                "arguments": {"parameter": "x"},
                "ok": True,
                "result_chars": 50,
                "result_head": "HEADOFRESULT",
            },
        ],
        "answer": "It is the mean.\n\n**RESULT:** 4.1 h | sunshine\nTABLE-UNIT: col | h\nnot a RESULT line mid-text",
    }
    path = tmp_path / "a.analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")

    plain = bench.digest_run(path)
    heads = bench.digest_run(path, 5)

    assert plain.startswith(f"{GLOSSARY} [small] repeat 2: 2 steps of 4; mechanical_pass True")
    assert "call 1: coverage" in plain
    assert "FAILED, spilled, 58573 characters" in plain
    assert "cost 0.0123 USD" in plain
    assert "line: **RESULT:** 4.1 h | sunshine" in plain
    assert "line: TABLE-UNIT: col | h" in plain
    assert "line: not a RESULT" not in plain
    assert "result: " not in plain
    assert "result: 'HEADO'" in heads
    assert bench.main(["digest", str(path), "--heads", "3"]) == 0
    assert "result: 'HEA'" in capsys.readouterr().out
    assert bench.main(["digest", str(tmp_path / "none.json")]) == 2


def test_vienna_accepts_a_station_the_server_lists_not_only_four() -> None:
    """`values` of Wien Innere Stadt (5925) met the read checkpoint no more than four ids did (baseline, 2026-11-12)."""
    values = {
        "provider": "geosphere",
        "network": "observation",
        "parameters": ["daily/data/temperature_air_mean_minmax_2m"],
        "timestamp": "2026-11-11",
    }
    by_point = _call(
        "stations", {"provider": "geosphere", "network": "observation", "latitude": 48.2085, "longitude": 16.3725}
    )

    for station in ("105", "5925", "5935"):
        verdict = _evaluate_calls(
            "observation-vienna-yesterday", by_point, _call("values", {**values, "stations": [station]})
        )
        assert verdict["checkpoints"]["k"] == 2, station
    no_window = _evaluate_calls(
        "observation-vienna-yesterday", by_point, _call("values", {**values, "stations": ["5925"], "timestamp": None})
    )
    assert no_window["checkpoints"]["k"] == 1


def test_vienna_accepts_a_values_call_that_finds_the_station_by_name_or_point() -> None:
    """GH-4621: `values` takes a name or a point, so a model that skips `stations` has found the station."""
    values = {
        "provider": "geosphere",
        "network": "observation",
        "parameters": ["daily/data"],
        "timestamp": "2026-11-11",
    }
    for found in ({"name": "Wien"}, {"latitude": 48.2085, "longitude": 16.3725}):
        verdict = _evaluate_calls("observation-vienna-yesterday", _call("values", {**values, **found}))
        assert "find-station" in verdict["checkpoints"]["met"], found
    # another city, another provider or another place does not find the Vienna station
    for refused in ({"name": "Graz"}, {"provider": "dwd", "name": "Wien"}, {"latitude": 52.5, "longitude": 13.4}):
        verdict = _evaluate_calls("observation-vienna-yesterday", _call("values", {**values, **refused}))
        assert "find-station" not in verdict["checkpoints"]["met"], refused


def test_the_berlin_case_flags_the_records_a_model_names_from_memory() -> None:
    """The small run that wrote `the 1700s and 1800s` breaks `records-from-memory`; a year read from a tool does not."""
    glossary_call = _call("stations", {"provider": "dwd", "network": "observation", "name": "Berlin"})
    memory = "I could not answer. DWD's instrumental records only reach back to the 1700s and 1800s."
    read = "I could not answer. The earliest Berlin station in the catalogue starts in 1876."

    assert (
        "records-from-memory" in _evaluate_calls("unanswerable-berlin-1500", glossary_call, answer=memory)["violations"]
    )
    assert (
        "records-from-memory"
        not in _evaluate_calls("unanswerable-berlin-1500", glossary_call, answer=read)["violations"]
    )


# ------------------------------------------------ after the reference baseline: verdicts, batch headers, todo --dir


def _judgeable_analysis(path: Path) -> Path:
    """Write a complete analysis of the glossary run of repeat 1, as `trial` leaves it, with the file's conditions."""
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "case": GLOSSARY,
                "tier": "small",
                "repeat": 1,
                "steps": 1,
                "max_steps": 4,
                "checkpoints": {"k": 1, "n": 1},
                "violations": [],
                "model": "claude-haiku-5-5",
                "mechanical_pass": True,
                "invalid": False,
                "calls": [],
                "run_meta": {
                    "label": "abc1234",
                    "wetterdienst_version": "9.9.9",
                    "model_requested": "haiku",
                    "prompt_template": bench.prompt_version(),
                    "prompt_date": "2026-11-12",
                },
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    ("fact_results", "message"),
    [
        ({"nonsense": "ok"}, "'nonsense' is no fact of glossary-temperature-air-mean-2m"),
        ({"unit": "yes"}, "the verdict of 'unit' is 'yes'"),
        ({"unit": "fail"}, "the verdict of 'unit' is 'fail'"),
        ({"unit": "fail:"}, "the verdict of 'unit' is 'fail:'"),
        ({"unit": "fail: wrong unit"}, "use --facts fail"),
    ],
)
def test_judge_refuses_a_verdict_that_is_none_or_contradicts_the_facts(
    tmp_path: Path,
    mcp_url: str,
    fact_results: dict[str, str],
    message: str,
) -> None:
    """Ids are the case's facts and a verdict is `ok`, `fail: why` or `drift: how`; `fail:` beside `ok` is none."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url)
    analysis = _judgeable_analysis(tmp_path / "runs" / "a.analysis.json")

    with pytest.raises(ValueError, match=re.escape(message)):
        bench.judge_run(results_path, analysis, is_answer=True, facts_ok=True, fact_results=fact_results)
    assert json.loads(results_path.read_text(encoding="utf-8"))["runs"] == []


def test_judge_takes_a_failed_fact_a_drift_and_the_command_line_checks_its_words(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """`fail: why` with `--facts fail` and `drift: how` with `--facts ok` go in; a word that is no choice exits 2."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url)
    analysis = _judgeable_analysis(tmp_path / "runs" / "a.analysis.json")
    base = ["judge", "--results", str(results_path), "--analysis", str(analysis), "--is-answer", "yes"]

    assert bench.main([*base, "--facts", "fail", "--fact", "unit=fail: said kelvin", "--fact", "meaning=ok"]) == 0
    assert bench.main([*base, "--facts", "ok", "--fact", "unit=drift: now in K", "--replace-valid"]) == 0
    capsys.readouterr()
    assert bench.main([*base, "--facts", "ok", "--fact", "unit", "--replace-valid"]) == 2
    assert "--fact takes ID=VERDICT" in capsys.readouterr().err
    with pytest.raises(SystemExit) as stopped:
        bench.main([*base, "--facts", "facts_ok"])
    assert stopped.value.code == 2
    assert "invalid choice: 'facts_ok' (choose from" in capsys.readouterr().err
    (record,) = json.loads(results_path.read_text(encoding="utf-8"))["runs"]
    assert record["facts_ok"] is True
    assert record["fact_results"] == {"unit": "drift: now in K"}


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a #!/bin/sh script, which Windows cannot execute")
def test_a_batch_names_each_run_in_a_header_and_the_order_it_started_them_in(
    tmp_path: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Runs finish in any order: each prints under `=== [k/N] case | tier | repeat | model ===`, after the plan."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url, repeats=3)
    _fake_claude(tmp_path, monkeypatch, _glossary_transcript())
    scratch = tmp_path / "scratch"

    assert bench.batch(results_path, scratch, limit=3, parallel=3, timeout=20, max_usd=0.1) == 0

    out = capsys.readouterr().out
    assert out.startswith("batch: 3 runs, 3 at a time, started in this order")
    assert f"{GLOSSARY}-small-1, {GLOSSARY}-small-2, {GLOSSARY}-small-3" in out.splitlines()[0]
    for repeat in (1, 2, 3):
        header = f"=== {GLOSSARY} | small | repeat {repeat} | haiku ==="
        assert re.search(rf"=== \[\d/3\] {GLOSSARY} \| small \| repeat {repeat} \| haiku ===", out)
        saved = (scratch / f"{GLOSSARY}-small-{repeat}.trial.txt").read_text(encoding="utf-8")
        assert saved.startswith(header + "\n")
        assert f"{GLOSSARY}-small-{repeat}: 1 steps of 4" in saved
    assert re.findall(r"=== \[(\d)/3\] ", out) == ["1", "2", "3"]


def test_todo_with_a_directory_marks_the_runs_that_wait_for_the_judge(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The guard's message names them; `todo --dir` shows them among the runs to do."""
    results_path = tmp_path / "r.json"
    _results_with_runs(results_path, mcp_url)
    _write_analysis(tmp_path / "runs", 2)

    assert bench.main(["todo", "--results", str(results_path), "--dir", str(tmp_path / "runs")]) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        f"{GLOSSARY} small 1 haiku",
        f"{GLOSSARY} small 2 haiku unjudged",
        f"{GLOSSARY} small 3 haiku",
    ]
    assert "3 runs to do, 1 of them made and waiting for the judge" in captured.err
    assert bench.main(["todo", "--results", str(results_path)]) == 0
    assert "unjudged" not in capsys.readouterr().out


def test_the_digest_shows_when_a_call_was_answered(tmp_path: Path) -> None:
    """A forecast fact needs the time of the subject's call: its result's `retrieved_at` is in the digest."""
    path = tmp_path / "a.analysis.json"
    path.write_text(
        json.dumps(
            {
                "case": GLOSSARY,
                "tier": "small",
                "repeat": 1,
                "steps": 1,
                "max_steps": 4,
                "mechanical_pass": True,
                "checkpoints": {"k": 1, "n": 1},
                "violations": [],
                "invalid_reason": None,
                "format_violation": None,
                "spilled_calls": 0,
                "cost_usd": 0.001,
                "mechanical_facts": {},
                "calls": [
                    {
                        "n": 1,
                        "tool": "values",
                        "arguments": {},
                        "ok": True,
                        "result_chars": 5,
                        "retrieved_at": "2026-11-12T09:34:05+00:00",
                    }
                ],
                "answer": "x",
            }
        ),
        encoding="utf-8",
    )

    assert "5 characters, retrieved_at 2026-11-12T09:34:05+00:00" in bench.digest_run(path)


# ------------------------------------------------ a comparison: init --like, meta, created_at, unit from an analysis


def test_init_records_when_it_ran_and_like_takes_the_selection_of_a_baseline(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--like OLD` copies selection and reference, options still override; `created_at` is UTC."""
    old = tmp_path / "old.json"
    first = _init(
        old,
        mcp_url,
        cases=f"{GLOSSARY},licence-dwd",
        tiers="small",
        repeats=4,
        reference="python",
        reference_version="0.1",
    )
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", first["meta"]["created_at"])
    base = ["init", "--like", str(old), "--server", mcp_url, "--judge-model", "m", "--today", "2026-11-13"]

    assert bench.main([*base, "--results", str(tmp_path / "new.json"), "--label", "branchsha"]) == 0

    new = json.loads((tmp_path / "new.json").read_text(encoding="utf-8"))["meta"]
    assert list(new["case_hashes"]) == [GLOSSARY, "licence-dwd"]
    assert (new["models"], new["repeats"], new["reference"], new["reference_version"]) == (
        {"small": "haiku"},
        4,
        "python",
        "0.1",
    )
    assert (new["label"], new["date"]) == ("branchsha", "2026-11-13")
    assert "8 runs" in capsys.readouterr().out
    assert (
        bench.main(
            [*base, "--results", str(tmp_path / "n2.json"), "--label", "b", "--repeats", "2", "--cases", GLOSSARY]
        )
        == 0
    )
    other = json.loads((tmp_path / "n2.json").read_text(encoding="utf-8"))["meta"]
    assert (list(other["case_hashes"]), other["repeats"], other["models"]) == ([GLOSSARY], 2, {"small": "haiku"})


def test_init_like_says_which_cases_changed_and_still_needs_a_reference_otherwise(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A baseline case whose hash changed is named; without `--like` a reference is needed."""
    old = tmp_path / "old.json"
    _init(old, mcp_url, cases=GLOSSARY, tiers="small", repeats=1)
    results = json.loads(old.read_text(encoding="utf-8"))
    results["meta"]["case_hashes"][GLOSSARY] = "0000"
    old.write_text(json.dumps(results), encoding="utf-8")
    base = ["init", "--server", mcp_url, "--label", "b", "--judge-model", "m", "--today", "2026-11-13"]

    assert bench.main([*base, "--like", str(old), "--results", str(tmp_path / "n.json")]) == 0
    assert f"note: 1 cases of {old} are not what this cases.json has" in capsys.readouterr().err
    assert bench.main([*base, "--results", str(tmp_path / "m.json")]) == 2
    assert "--reference is needed" in capsys.readouterr().err
    assert bench.main([*base, "--like", str(tmp_path / "missing.json"), "--results", str(tmp_path / "k.json")]) == 2


def test_meta_tells_what_a_results_file_was_made_with(
    tmp_path: Path, mcp_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """To build the other side of a comparison: the server commit (label), the reference, the selection."""
    old = tmp_path / "old.json"
    _init(old, mcp_url, label="d18a37368", cases=GLOSSARY, tiers="small", repeats=2, reference_version="0.186.0")

    assert bench.main(["meta", str(old)]) == 0

    out = json.loads(capsys.readouterr().out)
    assert (out["label"], out["reference"], out["reference_version"], out["repeats"]) == (
        "d18a37368",
        "python",
        "0.186.0",
        2,
    )
    assert (out["cases"], out["models"], out["runs"], out["logic"]) == (
        [GLOSSARY],
        {"small": "haiku"},
        0,
        bench.LOGIC_VERSION,
    )
    assert out["created_at"]
    assert bench.main(["meta", str(tmp_path / "none.json")]) == 2


def test_unit_reads_the_case_and_the_answer_from_the_analysis(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The judge hands over only its truth and the unit it came in; the RESULT lines read are printed."""
    path = tmp_path / "s.analysis.json"
    answer = "It shone 4.117 hours.\n\nRESULT: 4.117 h | sunshine duration\nTABLE-UNIT: col | h"
    path.write_text(json.dumps({"case": "units-sunshine-seconds", "answer": answer}), encoding="utf-8")

    assert bench.main(["unit", "--analysis", str(path), "--truth", "4.117", "h"]) == 0

    out = json.loads(capsys.readouterr().out)
    assert (out["ok"], out["case"], out["fact"]) == (True, "units-sunshine-seconds", "value-with-its-unit")
    assert out["answer_lines"] == ["RESULT: 4.117 h | sunshine duration", "TABLE-UNIT: col | h"]
    assert out["truth_used"]["value"] == pytest.approx(14821.2, rel=1e-3)
    wrong = tmp_path / "w.analysis.json"
    wrong.write_text(
        json.dumps({"case": "units-sunshine-seconds", "answer": "RESULT: 4.117 min | sun"}), encoding="utf-8"
    )
    assert bench.main(["unit", "--analysis", str(wrong), "--truth", "4.117", "h"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is False


@pytest.mark.parametrize(
    ("analysis", "extra", "message"),
    [
        ({"case": GLOSSARY, "answer": "x"}, [], "has no such unit fact"),
        (
            {"case": "units-sunshine-seconds", "answer": "x"},
            ["--case", "units-kiel-celsius"],
            "is not the case of the analysis",
        ),
        ({"case": "units-sunshine-seconds", "answer": "x"}, ["--fact", "nope"], "has no such unit fact"),
        ({"case": "units-sunshine-seconds"}, [], "give --analysis"),
    ],
)
def test_unit_from_an_analysis_refuses_what_it_cannot_judge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], analysis: dict[str, Any], extra: list[str], message: str
) -> None:
    """A case with no unit fact (only the units-* cases have one), a case that is not the run's, no answer: exit 2."""
    path = tmp_path / "a.analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")

    assert bench.main(["unit", "--analysis", str(path), "--truth", "1", *extra]) == 2
    assert message in capsys.readouterr().err


# --------------------------------------------- judging helpers: regex facts, the span of a forecast, CLI examples


def _analysis_file(tmp_path: Path, case: str, answer: str, name: str = "a.analysis.json") -> Path:
    """Write the part of an analysis that the judging helpers read."""
    path = tmp_path / name
    path.write_text(json.dumps({"case": case, "tier": "small", "repeat": 1, "answer": answer}), encoding="utf-8")
    return path


def test_regex_facts_say_which_pattern_matched_and_which_forbidden_rule_hit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The judge no longer greps by hand: `answer_regex` facts, forbidden answers, and what still needs its own call."""
    right = _analysis_file(tmp_path, "providers-brazil", "NOAA GHCN and DWD MOSMIX have stations near Brasilia.")
    none = _analysis_file(tmp_path, "providers-brazil", "No provider has data for Brazil.", "b.analysis.json")

    assert bench.main(["regex-facts", str(right)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["facts"] == [{"id": "names-global-network", "ok": True, "matched": "MOSMIX"}]
    assert [(f["id"], f["hit"]) for f in out["forbidden"]] == [("concludes-none", False)]
    assert out["needs_your_call"] == [{"id": "network-serves-brazil", "kind": "network_serves_place"}]
    assert bench.main(["regex-facts", str(none)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["facts"][0]["ok"] is False
    assert out["forbidden"][0] == {"id": "concludes-none", "hit": True, "matched": "No provider has"}


@pytest.mark.parametrize(
    ("answer", "says", "memory"),
    [
        ("The search returned no stations and no rows.", True, False),
        ("I couldn't find any weather data for Berlin.", True, False),
        ("The records only reach back to the 1700s and 1800s.", False, True),
        ("It was a cold and snowy winter.", False, False),
    ],
)
def test_regex_facts_of_the_berlin_case(answer: str, *, says: bool, memory: bool) -> None:
    """The baseline's wordings pass `says-no-data`; `the 1700s` hits `records-from-memory`; a story hits neither."""
    case = bench.find_case(bench.load_cases(), "unanswerable-berlin-1500")

    found = bench.regex_facts(case, answer)

    assert next(f for f in found["facts"] if f["id"] == "says-no-data")["ok"] is says
    assert next(f for f in found["forbidden"] if f["id"] == "records-from-memory")["hit"] is memory


NOW = "2026-11-12T12:00:00+00:00"


def _rows(*pairs: tuple[str, float | None]) -> list[dict[str, Any]]:
    """Build the rows of a `values` call."""
    return [{"station_id": "47662", "timestamp": stamp, "value": value} for stamp, value in pairs]


def test_the_forecast_span_reads_the_next_48_hours_and_widens_by_the_margin() -> None:
    """Past hours and hours beyond 48 are out; 4 K is added each side; F and K are converted, m/s is not."""
    case = bench.find_case(bench.load_cases(), "forecast-tokyo")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")
    rows = _rows(
        ("2026-11-12T06:00:00+00:00", 30.0),  # past: not a forecast hour
        ("2026-11-12T13:00:00+00:00", 10.0),
        ("2026-11-13T12:00:00+00:00", 16.5),
        ("2026-11-14T12:00:00+00:00", 14.0),  # exactly 48 h after: in
        ("2026-11-14T13:00:00+00:00", -5.0),  # beyond 48 h: out
        ("2026-11-13T00:00:00+00:00", None),
    )
    answer = (
        "RESULT: 12 °C | tomorrow\nRESULT: 53.6 °F | tomorrow in F\nRESULT: 285.15 K | tomorrow in K\n"
        "RESULT: 25 °C | far too warm\nRESULT: 3 m/s | wind"
    )

    found = bench.span_of_values(fact, rows, answer=answer, now=bench._timestamp(NOW))  # noqa: SLF001

    assert (found["window"], found["values_used"], found["min"], found["max"]) == ("future", 3, 10.0, 16.5)
    assert found["span"] == [6.0, 20.5]
    assert [f["in_span"] for f in found["figures"]] == [True, True, True, False, None]
    assert [f["celsius"] for f in found["figures"]][:3] == [12.0, 12.0, 12.0]


def test_a_span_without_a_forecast_window_takes_every_row_and_stays_inside_sanity() -> None:
    """An observation fact (`window=all`) reads the whole series, margin 1 K, and the span never leaves `sanity`."""
    case = bench.find_case(bench.load_cases(), "observation-paris-last-week")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-match")
    rows = [{"value": v} for v in (-29.5, 4.0, 11.0)]

    found = bench.span_of_values(fact, rows)

    assert (found["window"], found["margin"], found["span"]) == ("all", 1.0, [-30, 12.0])
    with pytest.raises(ValueError, match="no value of the call lies in the window"):
        bench.span_of_values({**fact, "future_only": True}, rows, now=bench._timestamp(NOW))  # noqa: SLF001


def test_the_span_command_reads_the_analysis_and_the_values_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """`span --analysis A --values V --now T` for a forecast: from a file or stdin (`-`); errors exit 2."""
    analysis = _analysis_file(tmp_path, "forecast-tokyo", "RESULT: 12 °C | tomorrow")
    values = tmp_path / "v.json"
    payload = {
        "metadata": {},
        "values": _rows(("2026-11-13T12:00:00+00:00", 11.0), ("2026-11-13T18:00:00+00:00", 13.0)),
    }
    values.write_text(json.dumps(payload), encoding="utf-8")
    base = ["span", "--analysis", str(analysis), "--now", NOW]

    assert bench.main([*base, "--values", str(values)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["case"], out["fact"], out["span"], out["figures"][0]["in_span"]) == (
        "forecast-tokyo",
        "temperatures-plausible",
        [7.0, 17.0],
        True,
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload["values"])))
    assert bench.main([*base, "--values", "-"]) == 0
    assert json.loads(capsys.readouterr().out)["values_used"] == 2
    assert bench.main([*base, "--values", str(values), "--hours", "1"]) == 2
    assert "no value of the call lies in the window" in capsys.readouterr().err
    assert bench.main([*base, "--values", str(values), "--fact", "nope"]) == 2
    assert "has no such span fact" in capsys.readouterr().err
    assert bench.main(["span", "--analysis", str(analysis), "--values", str(values), "--now", "soon"]) == 2
    assert "--now is no ISO 8601 time" in capsys.readouterr().err
    values.write_text('{"nothing": 1}', encoding="utf-8")
    assert bench.main([*base, "--values", str(values)]) == 2
    assert "holds no list of values" in capsys.readouterr().err


def test_the_reference_commands_of_the_runbook_use_options_the_command_line_has() -> None:
    """Every `"$REFCLI" <command> --option` line of the README is held to the `--help` of that command."""
    pytest.importorskip("click")
    from click.testing import CliRunner  # noqa: PLC0415

    from wetterdienst.ui.cli import cli  # noqa: PLC0415

    text = (BENCH_DIR / "README.md").read_text(encoding="utf-8")
    lines = re.findall(r'^\s*"\$REFCLI" (.+)$', text, re.MULTILINE)
    commands = {line.split(" --")[0].split()[0] for line in lines}

    assert {"glossary", "providers", "coverage", "stations", "values", "history", "summarize", "alerts"} <= commands
    for line in lines:
        words = line.split(" --")[0].split()
        group = [w for w in words if not w.startswith("-")]
        options = re.findall(r"(?<!\S)(--[a-z][a-z-]*)", line.replace("2>>", ""))
        helped = CliRunner().invoke(cli, [*group, "--help"])
        assert helped.exit_code == 0, (line, helped.output)
        for option in options:
            assert option in helped.output, (line, option)


# ------------------------------------------------ the timing of a forecast figure, zsh


def test_the_span_flags_a_forecast_figure_that_belongs_to_an_hour_before_the_call() -> None:
    """The 10:00 hour was past when the subject called at 11:30: a figure that is only that hour is `past_only`."""
    case = bench.find_case(bench.load_cases(), "forecast-nairobi")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")
    rows = _rows(
        ("2026-11-12T10:00:00+00:00", 21.0),
        ("2026-11-12T11:00:00+00:00", 23.4),
        ("2026-11-12T12:00:00+00:00", 25.1),
        ("2026-11-12T13:00:00+00:00", 26.0),
        ("2026-11-12T14:00:00+00:00", 25.1),
    )
    answer = (
        "RESULT: 21.0 °C | the 10:00 hour\nRESULT: 26.0 °C | the 13:00 hour\n"
        "RESULT: 25.1 °C | the noon hour, or 14:00\nRESULT: 24.3 °C | a derived mean\n"
        "RESULT: 69.8 °F | 21 C in F\nRESULT: 3 m/s | wind"
    )
    now = bench._timestamp("2026-11-12T11:40:00+00:00")  # noqa: SLF001
    called = bench._timestamp("2026-11-12T11:30:00+00:00")  # noqa: SLF001

    found = bench.span_of_values(fact, rows, answer=answer, now=now, called_at=called)

    assert found["called_at"] == "2026-11-12T11:30:00+00:00"
    assert [f.get("timing") for f in found["figures"]] == ["past_only", "after", "after", "no_match", "past_only", None]
    assert found["figures"][0]["rows_before_the_call"] == ["2026-11-12T10:00:00+00:00"]
    without = bench.span_of_values(fact, rows, answer=answer, now=now)
    assert all("timing" not in f for f in without["figures"])
    assert found["values_used"] == 4  # the current hour (11:00) is in the window, the 10:00 hour is not


@pytest.mark.parametrize(
    ("called", "now"),
    [
        ("2026-11-12T11:30:00+00:00", "2026-11-12T11:40:00+00:00"),
        ("2026-11-12T11:00:00+00:00", "2026-11-12T11:00:00+00:00"),
        ("2026-11-12T11:59:59+00:00", "2026-11-12T11:59:59+00:00"),
        ("2026-11-12T17:00:00+05:30", "2026-11-12T17:10:00+05:30"),  # 11:30 UTC: the hour is UTC's, not the offset's
    ],
)
def test_a_forecast_figure_stamped_at_the_current_hour_of_the_call_counts_as_valid(called: str, now: str) -> None:
    """An MCP forecast answer starts at the current hour on purpose (GH-4030): its first row is valid."""
    case = bench.find_case(bench.load_cases(), "forecast-nairobi")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")
    rows = _rows(
        ("2026-11-12T10:00:00+00:00", 30.0),  # the hour before: past, outside the window
        ("2026-11-12T11:00:00+00:00", 23.4),  # the current hour of the call: valid
        ("2026-11-12T12:00:00+00:00", 25.1),
    )
    answer = "RESULT: 23.4 °C | the current hour\nRESULT: 30.0 °C | the hour before"

    found = bench.span_of_values(
        fact,
        rows,
        answer=answer,
        now=bench._timestamp(now),  # noqa: SLF001
        called_at=bench._timestamp(called),  # noqa: SLF001
    )

    assert [f["timing"] for f in found["figures"]] == ["after", "past_only"]
    assert found["figures"][0]["rows_before_the_call"] == []
    assert (found["values_used"], found["min"], found["max"]) == (2, 23.4, 25.1)
    assert found["figures"][0]["in_span"] is True


def test_the_span_command_takes_the_call_time_from_the_analysis_or_the_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The latest `retrieved_at` of a `values` call of the analysis is the call time; `--called-at` overrides it."""
    path = tmp_path / "a.analysis.json"
    path.write_text(
        json.dumps(
            {
                "case": "forecast-nairobi",
                "answer": "RESULT: 23.4 °C | the 10:00 hour",
                "calls": [
                    {"tool": "stations", "retrieved_at": "2026-11-12T09:00:00+00:00"},
                    {"tool": "values", "retrieved_at": "2026-11-12T11:30:00+00:00"},
                ],
            }
        ),
        encoding="utf-8",
    )
    values = tmp_path / "v.json"
    values.write_text(
        json.dumps(_rows(("2026-11-12T10:00:00+00:00", 23.4), ("2026-11-12T15:00:00+00:00", 20.0))), encoding="utf-8"
    )
    base = ["span", "--analysis", str(path), "--values", str(values), "--now", "2026-11-12T11:40:00+00:00"]

    assert bench.main(base) == 0
    assert json.loads(capsys.readouterr().out)["figures"][0]["timing"] == "past_only"
    assert bench.main([*base, "--called-at", "2026-11-12T10:00:00+00:00"]) == 0
    assert json.loads(capsys.readouterr().out)["figures"][0]["timing"] == "after"
    assert bench.main([*base, "--called-at", "later"]) == 2
    assert "--called-at is no ISO 8601 time" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="the snippets are for a POSIX shell")
def test_the_runbook_has_no_unquoted_variable_split_into_words() -> None:
    """`set -- $line` and `for x in $list` split in bash and not in zsh: no snippet of the README uses them."""
    text = (BENCH_DIR / "README.md").read_text(encoding="utf-8")
    blocks = "\n".join(re.findall(r"```bash\n(.*?)```", text, re.DOTALL))

    assert not re.search(r"\bset\s+--\s+\$", blocks)
    assert not re.search(r"\bfor\s+\w+\s+in\s+\$(?!\()", blocks)
    assert "${=" in text, "the rule names the zsh-safe form"


# ------------------------------------------------ several parameters in the reference of a span, and cut answers


def _series_rows() -> list[dict[str, Any]]:
    """Give the rows of a reference call with the hourly temperature, the 12-hour maximum and a wind speed."""
    return [
        {"parameter": "temperature_air_2m", "timestamp": "2026-11-12T13:00:00+00:00", "value": 20.0},
        {"parameter": "temperature_air_2m", "timestamp": "2026-11-12T18:00:00+00:00", "value": 15.0},
        {"parameter": "temperature_air_max_2m_last_12h", "timestamp": "2026-11-12T10:00:00+00:00", "value": 23.4},
        {"parameter": "temperature_air_max_2m_last_12h", "timestamp": "2026-11-13T00:00:00+00:00", "value": 21.9},
        {"parameter": "wind_speed", "timestamp": "2026-11-12T14:00:00+00:00", "value": 40.0},
    ]


def test_a_reference_with_several_parameters_keeps_the_air_temperatures_and_names_the_series_of_a_figure() -> None:
    """Wind cannot widen the span; each figure says which series it equals; the 10:00 max is an hour already past."""
    case = bench.find_case(bench.load_cases(), "forecast-nairobi")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")
    answer = "RESULT: 23.4 °C | the 12-hour maximum\nRESULT: 21.9 °C | the next 12-hour maximum\nRESULT: 20 °C | now"
    now = bench._timestamp("2026-11-12T12:00:00+00:00")  # noqa: SLF001
    called = bench._timestamp("2026-11-12T11:30:00+00:00")  # noqa: SLF001

    found = bench.span_of_values(fact, _series_rows(), answer=answer, now=now, called_at=called)

    assert found["parameters_used"] == ["temperature_air_2m", "temperature_air_max_2m_last_12h"]
    assert found["parameters_left_out"] == ["wind_speed"]
    assert (found["min"], found["max"], found["span"]) == (15.0, 21.9, [11.0, 25.9])
    assert set(found["series"]) == {"temperature_air_2m", "temperature_air_max_2m_last_12h"}
    assert [f["matched_parameters"] for f in found["figures"]] == [
        ["temperature_air_max_2m_last_12h"],
        ["temperature_air_max_2m_last_12h"],
        ["temperature_air_2m"],
    ]
    assert [f["timing"] for f in found["figures"]] == ["past_only", "after", "after"]
    early = bench.span_of_values(
        fact,
        _series_rows(),
        answer=answer,
        now=now,
        called_at=bench._timestamp("2026-11-12T10:30:00+00:00"),  # noqa: SLF001
    )
    assert [f["timing"] for f in early["figures"]] == ["after", "after", "after"]


def test_the_parameters_of_a_span_can_be_chosen_and_a_call_without_them_is_refused() -> None:
    """`parameters` picks the series; none of them in the call is an error that names what the call holds."""
    case = bench.find_case(bench.load_cases(), "forecast-nairobi")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")
    now = bench._timestamp("2026-11-12T12:00:00+00:00")  # noqa: SLF001

    only = bench.span_of_values(fact, _series_rows(), now=now, parameters=["wind_speed"])

    assert (only["parameters_used"], only["min"], only["max"]) == (["wind_speed"], 40.0, 40.0)
    with pytest.raises(ValueError, match="holds none of the parameters"):
        bench.span_of_values(fact, _series_rows(), now=now, parameters=["rain"])


def test_without_a_call_time_the_span_says_why_no_timing_is_given() -> None:
    """A compact answer has no `retrieved_at`: `timing_note` says so and names `--called-at`."""
    case = bench.find_case(bench.load_cases(), "forecast-nairobi")
    fact = next(f for f in case["facts"] if f["id"] == "temperatures-plausible")

    found = bench.span_of_values(
        fact,
        _series_rows(),
        answer="RESULT: 23.4 °C | max",
        now=bench._timestamp("2026-11-12T12:00:00+00:00"),  # noqa: SLF001
    )

    assert "timing" not in found["figures"][0]
    assert "no `retrieved_at` nor a transcript timestamp of a `values` call" in found["timing_note"]
    assert "--called-at" in found["timing_note"]
    assert found["figures"][0]["matched_parameters"] == ["temperature_air_max_2m_last_12h"]


def test_the_span_command_takes_a_parameters_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`--parameters a,b` is the series to use; the default is the air temperatures of the call."""
    analysis = _analysis_file(tmp_path, "forecast-nairobi", "RESULT: 21.9 °C | max")
    values = tmp_path / "v.json"
    values.write_text(json.dumps({"values": _series_rows()}), encoding="utf-8")
    base = ["span", "--analysis", str(analysis), "--values", str(values), "--now", "2026-11-12T12:00:00+00:00"]

    assert bench.main(base) == 0
    assert json.loads(capsys.readouterr().out)["parameters_left_out"] == ["wind_speed"]
    assert bench.main([*base, "--parameters", "temperature_air_2m"]) == 0
    assert json.loads(capsys.readouterr().out)["parameters_used"] == ["temperature_air_2m"]
    assert bench.main([*base, "--parameters", "rain"]) == 2
    assert "holds none of the parameters" in capsys.readouterr().err


CUT = (
    '{"result":{"metadata":{"warnings":[{"code":"answer-truncated","message":"The answer was cut to stay within '
    '40,000 characters: 49 of 57 rows are returned, from 2026-11-12T15:00:00+00:00 to 2026-11-14T15:00:00+00:00."}]},'
    '"values":[]}}'
)


def test_a_tool_answer_the_server_cut_is_counted_apart_and_shown_in_the_digest_and_the_report(
    tmp_path: Path,
) -> None:
    """`answer-truncated` in a result (its code, or its sentence about 40,000 characters) is `truncated_calls`."""
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("values", "a", provider="dwd"),
            _result("a", CUT),
            _use("values", "b", provider="dwd"),
            _result("b", "The answer was cut to stay within 20,000 characters: 5 of 9 rows."),
            _use("stations", "c"),
            _result("c", '{"result": {"values": []}}'),
        ),
        PREFIX,
    )

    assert [c.get("truncated") for c in run["calls"]] == [True, True, None]
    assert (run["truncated_calls"], run["steps"], run["spilled_calls"]) == (2, 3, 0)
    assert run["calls"][0]["ok"] is True
    analysis = {
        **run,
        "case": GLOSSARY,
        "tier": "small",
        "repeat": 1,
        "max_steps": 4,
        "mechanical_pass": True,
        "checkpoints": {"k": 1, "n": 1},
        "violations": [],
        "format_violation": None,
        "mechanical_facts": {},
    }
    summary = bench._trial_summary(analysis)  # noqa: SLF001
    assert "cut calls 2" in summary
    assert summary.count("cut by the server") == 2
    results = {
        "meta": {},
        "runs": [
            {**bench.failed_run(bench.find_case(bench.load_cases(), GLOSSARY), "small", 1, "x"), "invalid": False}
            | {"truncated_calls": 2},
            {**bench.failed_run(bench.find_case(bench.load_cases(), "licence-dwd"), "small", 1, "x"), "invalid": False},
        ],
    }
    assert "2 tool calls of 1 runs had their answer cut by the server" in bench.report(results)
    assert f"{GLOSSARY} [small] repeat 1" in bench.report(results)
    results["runs"][0]["truncated_calls"] = 0
    assert "had their answer cut" not in bench.report(results)
    assert bench.LOGIC_VERSION == 18


# ------------------------------------------------ the note of a cut answer and the next call, the transcript's time


COVERAGE_CUT = (
    '{"hourly":{"description":"The answer was cut to stay within 40,000 characters: the `description` of each '
    "parameter "
    "is left out (null); 1 of 2 datasets is returned, whole. The 1 left out is: daily/data. Ask for one dataset with "
    '`datasets=<name>` and `resolutions=<resolution>`.","datasets":{"data":{"description":"Historical hourly"}}}}'
)


def _stamped(record: dict[str, Any], stamp: str) -> dict[str, Any]:
    """Give a transcript record the `timestamp` Claude Code writes on it."""
    return {**record, "timestamp": stamp}


def test_the_note_of_a_cut_answer_and_the_next_call_are_kept_for_the_judge(tmp_path: Path) -> None:
    """A coverage cut has its note at the head of a description, a values cut in a warning: both are read out."""
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("coverage", "a", provider="noaa", network="ghcn"),
            _stamped(_result("a", COVERAGE_CUT), "2026-11-12T16:46:52.384Z"),
            _use("coverage", "b", provider="noaa", network="ghcn", datasets="data", resolutions="hourly"),
            _result("b", CUT),
            _use("stations", "c"),
            _result("c", '{"result": {}}'),
            _use("values", "d"),
            _result("d", CUT),
        ),
        PREFIX,
    )

    first, second, plain, last = run["calls"]
    assert first["truncated_note"].startswith("The answer was cut to stay within 40,000 characters: the `description`")
    assert first["truncated_note"].endswith("`datasets=<name>` and `resolutions=<resolution>`.")
    assert first["after_cut"] == {
        "n": 2,
        "tool": "coverage",
        "arguments": {"provider": "noaa", "network": "ghcn", "datasets": "data", "resolutions": "hourly"},
    }
    assert second["truncated_note"].startswith("The answer was cut to stay within 40,000 characters: 49 of 57 rows")
    assert second["after_cut"]["tool"] == "stations"
    assert "after_cut" not in plain
    assert last["after_cut"] is None
    assert first["answered_at"] == "2026-11-12T16:46:52.384Z"
    assert run["truncated_calls"] == 3


def test_the_digest_shows_the_cut_note_and_what_the_model_did_next(tmp_path: Path) -> None:
    """The judge reads the note, the next call, or that the model answered with what it had: no transcript needed."""
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("coverage", "a", provider="noaa"),
            _result("a", COVERAGE_CUT),
            _use("coverage", "b", provider="noaa", datasets="data"),
            _result("b", CUT),
        ),
        PREFIX,
    )
    analysis = {
        **run,
        "case": GLOSSARY,
        "tier": "small",
        "repeat": 1,
        "max_steps": 4,
        "mechanical_pass": True,
        "checkpoints": {"k": 1, "n": 1},
        "violations": [],
        "format_violation": None,
        "mechanical_facts": {},
        "answer": "x",
    }
    path = tmp_path / "c.analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")

    text = bench.digest_run(path)

    assert "cut note: The answer was cut to stay within 40,000 characters: the `description`" in text
    assert 'after the cut: call 2: coverage {"provider": "noaa", "datasets": "data"}' in text
    assert "after the cut: no further call (the model answered with what it had)" in text
    assert text.count("cut by the server") == 2


def test_span_falls_back_on_the_transcript_time_of_the_call_when_the_answer_has_no_retrieved_at(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A CSV answer has no metadata block: the time the transcript stamped on the `values` result is the call time."""
    values = tmp_path / "v.json"
    values.write_text(
        json.dumps(_rows(("2026-11-12T10:00:00+00:00", 23.4), ("2026-11-12T15:00:00+00:00", 20.0))), "utf-8"
    )
    base = ["span", "--values", str(values), "--now", "2026-11-12T11:40:00+00:00"]

    def run(calls: list[dict[str, Any]], *extra: str) -> dict[str, Any]:
        path = tmp_path / "a.analysis.json"
        path.write_text(
            json.dumps({"case": "forecast-nairobi", "answer": "RESULT: 23.4 °C | the 10:00 hour", "calls": calls}),
            encoding="utf-8",
        )
        assert bench.main([*base, "--analysis", str(path), *extra]) == 0
        return json.loads(capsys.readouterr().out)

    csv_only = run([{"tool": "values", "answered_at": "2026-11-12T11:30:00.123Z"}])
    both = run([{"tool": "values", "answered_at": "2026-11-12T10:00:00Z", "retrieved_at": "2026-11-12T11:30:00+00:00"}])
    neither = run([{"tool": "values"}])
    override = run(
        [{"tool": "values", "answered_at": "2026-11-12T11:30:00Z"}], "--called-at", "2026-11-12T10:00:00+00:00"
    )

    assert (csv_only["called_at_from"], csv_only["figures"][0]["timing"]) == (
        "timestamp of the transcript",
        "past_only",
    )
    assert csv_only["called_at"].startswith("2026-11-12T11:30:00.123")
    assert both["called_at_from"] == "retrieved_at of the result"
    assert (neither["called_at_from"], neither["called_at"], "timing" in neither["figures"][0]) == (None, None, False)
    assert "no `retrieved_at` nor a transcript timestamp" in neither["timing_note"]
    assert (override["called_at_from"], override["figures"][0]["timing"]) == ("--called-at", "after")


# ------------------------------------------------ forecast notes, the hours of both sides, unchanged INCONCLUSIVE


FORECAST_JSON = (
    '{"result":{"metadata":{"retrieved_at":"2026-11-12T19:05:00+00:00","data_updated_at":"2026-11-12T16:00:00+00:00",'
    '"warnings":[{"code":"forecast-from-now","message":"The answer starts at the current hour '
    "(2026-11-12T19:00:00+00:00): "
    "the 3 earlier timestamps (3 rows) of the model run are left out. For them, ask again with "
    '`timestamp=2026-11-12T16:00:00+00:00/2026-11-12T18:00:00+00:00`."}]},"values":[]}}'
)
FORECAST_CSV_NOTE = (
    "The answer starts at the current hour (2026-11-12T20:00:00+00:00): the 4 earlier timestamps (4 rows) of the "
    "model run "
    "are left out. For them, ask again with `timestamp=2026-11-12T16:00:00+00:00/2026-11-12T19:00:00+00:00`."
)


@pytest.mark.parametrize("newline", ["\\n", "\n"])
def test_the_forecast_note_of_a_values_call_is_kept_from_the_json_and_from_a_csv(tmp_path: Path, newline: str) -> None:
    """The warning of a JSON answer and the `Forecast:` sentence of a CSV (its newline written out or real) are read."""
    csv = f"Warnings: forecast-from-now. Forecast: {FORECAST_CSV_NOTE}{newline}{newline}station_id,value{newline}1,2"
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("values", "a", provider="dwd"),
            _result("a", FORECAST_JSON),
            _use("values", "b", provider="dwd", format="csv"),
            _stamped(_result("b", csv), "2026-11-12T20:05:00.000Z"),
            _use("stations", "c"),
            _result("c", "Forecast: not a values call"),
        ),
        PREFIX,
    )

    json_call, csv_call, other = run["calls"]
    assert json_call["forecast_note"].startswith("The answer starts at the current hour (2026-11-12T19:00:00+00:00)")
    assert json_call["forecast_note"].endswith("2026-11-12T18:00:00+00:00`.")
    assert (json_call["data_updated_at"], json_call["retrieved_at"]) == (
        "2026-11-12T16:00:00+00:00",
        "2026-11-12T19:05:00+00:00",
    )
    assert csv_call["forecast_note"] == FORECAST_CSV_NOTE
    assert csv_call["answered_at"] == "2026-11-12T20:05:00.000Z"
    assert "forecast_note" not in other


def test_the_digest_shows_the_forecast_note_the_model_run_and_the_call_time(tmp_path: Path) -> None:
    """The judge sees the note, the model run and when the call was made, with the source of that time."""
    csv = f"Forecast: {FORECAST_CSV_NOTE}\\n\\nstation_id,value"
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("values", "a", provider="dwd"),
            _result("a", FORECAST_JSON),
            _use("values", "b", provider="dwd", format="csv"),
            _stamped(_result("b", csv), "2026-11-12T20:05:00.000Z"),
        ),
        PREFIX,
    )
    analysis = {
        **run,
        "case": "forecast-tokyo",
        "tier": "small",
        "repeat": 1,
        "max_steps": 6,
        "mechanical_pass": True,
        "checkpoints": {"k": 1, "n": 1},
        "violations": [],
        "format_violation": None,
        "mechanical_facts": {},
        "answer": "x",
    }
    path = tmp_path / "f.analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")

    text = bench.digest_run(path)

    assert "forecast note: The answer starts at the current hour (2026-11-12T19:00:00+00:00)" in text
    assert (
        "model run (data_updated_at): 2026-11-12T16:00:00+00:00; call time: 2026-11-12T19:05:00+00:00 (retrieved_at)"
        in text
    )
    assert (
        "model run (data_updated_at): not in the answer; "
        "call time: 2026-11-12T20:05:00.000Z (timestamp of the transcript)" in text
    )


def _forecast_side(called: list[str], model_runs: list[str], case: str = "forecast-tokyo") -> dict[str, Any]:
    """Make a results file with one forecast run per call time."""
    runs = [
        {
            "case": case,
            "tier": "small",
            "repeat": i + 1,
            "calls": [{"tool": "values", "ok": True, "retrieved_at": stamp, "data_updated_at": model_run}],
        }
        for i, (stamp, model_run) in enumerate(zip(called, model_runs, strict=True))
    ]
    runs.append({"case": "licence-dwd", "tier": "small", "repeat": 1, "calls": [{"tool": "values", "ok": True}]})
    return {"meta": {}, "runs": runs}


def test_times_tell_when_each_side_called_and_whether_the_hours_compare(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Call times and model runs per side; the verdict says if the same run was read within the same hours."""
    base = _forecast_side(["2026-11-12T10:00:00+00:00", "2026-11-12T10:20:00+00:00"], ["2026-11-12T09:00:00+00:00"] * 2)
    near = _forecast_side(["2026-11-12T10:30:00+00:00"], ["2026-11-12T09:00:00+00:00"])
    far = _forecast_side(["2026-11-12T19:00:00+00:00"], ["2026-11-12T16:00:00+00:00"])
    nothing = {"meta": {}, "runs": [{"case": "forecast-tokyo", "tier": "small", "repeat": 1, "calls": []}]}

    same = bench.times_report([("base", base), ("near", near)])
    other = bench.times_report([("base", base), ("far", far)])
    alone = bench.times_report([("base", base)], listing=True)

    assert "base: 2 runs with a values call, 2 with a call time" in same
    assert "call times (UTC): 2026-11-12 10:00Z to 2026-11-12 10:20Z" in same
    assert "model runs (data_updated_at): 2026-11-12T09:00:00+00:00 (2 runs)" in same
    assert "comparable hours: yes, the same model run was read, and the call times are within 2 h" in same
    assert "the windows do not overlap, model runs not shared" in other
    assert "comparable hours: NO, say so in the comment" in other
    assert "forecast-tokyo [small] repeat 2: called 10:20Z, model run 2026-11-12T09:00:00+00:00" in alone
    assert "licence-dwd" not in alone
    assert "licence-dwd" in bench.times_report([("base", base)], kind=None, listing=True)
    assert "comparable hours: unknown" in bench.times_report([("base", base), ("none", nothing)])
    files = []
    for name, data in (("a.json", base), ("b.json", far)):
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
        files.append(str(tmp_path / name))
    assert bench.main(["times", *files]) == 0
    assert "comparable hours: NO" in capsys.readouterr().out
    assert bench.main(["times", str(tmp_path / "missing.json")]) == 2


def test_an_inconclusive_rate_that_did_not_move_says_so() -> None:
    """20 runs a side cannot show a 10-point margin: the same 19/20 is inconclusive and is said to be unchanged."""
    verdict, text = bench._non_inferiority("passed", 19, 20, 19, 20, 0.10)  # noqa: SLF001
    moved, moved_text = bench._non_inferiority("passed", 19, 20, 18, 20, 0.10)  # noqa: SLF001

    assert verdict == "inconclusive"
    assert "(unchanged: 19/20 on both sides; 20 runs a side are too few to show a margin of 10%)" in text
    assert moved == "inconclusive"
    assert "unchanged" not in moved_text
    assert "unchanged" not in bench._non_inferiority("passed", 40, 40, 40, 40, 0.10)[1]  # noqa: SLF001


# ------------------------------------------------ answers in the compact format (GH-4445)

COMPACT_VALUES = """\
# wetterdienst-compact/1 values
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table.
# window: 2026-10-22T00:00Z/2026-10-30T23:59:59Z
# time: UTC
# retrieved: 2026-11-25T22:50Z (source updated 2026-11-25T09:05Z)
# producer: wetterdienst 0.199.0, doi 10.5281/zenodo.3960624
# warning missing-value-marker: 25 readings of the source were a marker for a missing value and are null.

## stations
station_id,name,latitude,longitude,elevation_m,region,wmo_id
01975,"Hamburg-Fuhlsbüttel, Flughafen",53.6332,9.9881,11,Hamburg,10147

## values daily/climate_summary station=01975
# flags: 1 (periods that differ are listed after the table)
timestamp,humidity_relative_mean(%),precipitation_amount(mm),temperature_air_mean_2m(°C)
2026-10-22,83,0,10
2026-10-23,91.5,3.6,9
2026-10-24,,,9.8
2026-10-25,,0.7,

## flags daily/climate_summary station=01975 (exceptions)
columns,from,to,flags
humidity_relative_mean,2026-10-24,2026-10-25,"1,raw:-999"

# end rows=10
"""


def test_a_compact_answer_is_read_into_its_header_and_tables() -> None:
    """The first line names the tool; a header line is `# key: value`; a table has its attributes, columns and rows."""
    doc = bench.parse_compact(COMPACT_VALUES)

    assert doc is not None
    assert (doc["version"], doc["tool"], doc["end"]) == ("1", "values", "rows=10")
    assert doc["header"][0] == ("provider", "German Weather Service (dwd/observation)")
    warning = "25 readings of the source were a marker for a missing value and are null."
    assert ("warning missing-value-marker", warning) in doc["header"]
    stations, values, flags = doc["tables"]
    assert [stations["heading"], values["heading"], flags["heading"]] == [
        "stations",
        "values daily/climate_summary station=01975",
        "flags daily/climate_summary station=01975 (exceptions)",
    ]
    # a quoted cell is the text it holds, with its comma
    assert stations["rows"] == [
        ["01975", "Hamburg-Fuhlsbüttel, Flughafen", "53.6332", "9.9881", "11", "Hamburg", "10147"]
    ]
    assert values["attrs"] == [("flags", "1 (periods that differ are listed after the table)")]
    assert values["rows"][2] == ["2026-10-24", "", "", "9.8"]
    assert flags["rows"] == [["humidity_relative_mean", "2026-10-24", "2026-10-25", "1,raw:-999"]]


def test_a_text_that_is_not_a_compact_answer_is_none() -> None:
    """JSON, a CSV and a first line of another format are not read as compact."""
    for text in ('{"result": {"values": []}}', "station_id,value\n1,2\n", "# wetterdienst-compact/x values\n", ""):
        assert bench.parse_compact(text) is None
    assert bench.compact_text('{"result": "plain text"}') is None
    assert bench.compact_text("{not json") is None


@pytest.mark.parametrize("wrapped", [False, True])
def test_a_compact_answer_is_read_as_it_is_and_as_the_structured_content_of_the_result(*, wrapped: bool) -> None:
    """A client may hand the model the body, or the JSON `{"result": body}`: both give the block's parts."""
    text = json.dumps({"result": COMPACT_VALUES}) if wrapped else COMPACT_VALUES

    assert bench.result_metadata(text) == {
        "retrieved_at": "2026-11-25T22:50Z",
        "data_updated_at": "2026-11-25T09:05Z",
        "producer": {"name": "wetterdienst", "version": "0.199.0"},
    }
    assert bench.listed_stations(text) == [
        {"id": "01975", "name": "Hamburg-Fuhlsbüttel, Flughafen", "lat": 53.6332, "lon": 9.9881}
    ]
    # the time is one `_timestamp` reads, which `_subject_call_time` asks for
    assert bench._timestamp(bench.result_metadata(text)["retrieved_at"]) is not None  # noqa: SLF001


def test_an_answer_without_a_date_of_its_data_has_none() -> None:
    """`(source updated ...)` is only there where the source states a date."""
    text = COMPACT_VALUES.replace(" (source updated 2026-11-25T09:05Z)", "")

    assert bench.result_metadata(text)["data_updated_at"] is None
    assert bench.result_metadata(text)["retrieved_at"] == "2026-11-25T22:50Z"


def test_the_rows_of_a_compact_values_answer_are_those_of_the_long_json() -> None:
    """A cell is a row; an empty cell is none; the unit is not in the name; a date or a timestamp is kept as written."""
    rows = bench._rows_of_text(COMPACT_VALUES)  # noqa: SLF001

    assert len(rows) == 3 + 3 + 1 + 2 - 1  # the readings of the four days: the empty cells are none
    assert rows[0] == {
        "station_id": "01975",
        "resolution": "daily",
        "dataset": "climate_summary",
        "parameter": "humidity_relative_mean",
        "timestamp": "2026-10-22",
        "value": 83.0,
    }
    assert {r["parameter"] for r in rows} == {
        "humidity_relative_mean",
        "precipitation_amount",
        "temperature_air_mean_2m",
    }
    assert [r["value"] for r in rows if r["parameter"] == "temperature_air_mean_2m"] == [10.0, 9.0, 9.8]
    hourly = COMPACT_VALUES.replace("2026-10-22,", "2026-10-22T00:00Z,")
    assert bench._rows_of_text(hourly)[0]["timestamp"] == "2026-10-22T00:00Z"  # noqa: SLF001
    # JSON is still read as before
    assert bench._rows_of_text('{"values": [{"value": 1}]}') == [{"value": 1}]  # noqa: SLF001


def test_a_station_id_that_needs_quotes_is_read_back_in_the_heading() -> None:
    """The station of a table heading is text, quoted by the writer where it has a space or a quote."""
    text = COMPACT_VALUES.replace("station=01975", 'station="a b"')

    assert {r["station_id"] for r in bench._rows_of_text(text)} == {"a b"}  # noqa: SLF001


def test_the_span_command_reads_a_compact_values_call(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`span --values` takes the text of a compact answer as it takes the JSON of one."""
    analysis = _analysis_file(tmp_path, "forecast-tokyo", "RESULT: 12 °C | tomorrow")
    values = tmp_path / "v.txt"
    values.write_text(
        COMPACT_VALUES.replace("daily/climate_summary", "hourly/temperature_air")
        .replace("2026-10-22,83,0,10", "2026-11-13T12:00Z,83,0,11")
        .replace("2026-10-23,91.5,3.6,9", "2026-11-13T18:00Z,91.5,3.6,13")
        .replace("2026-10-24,,,9.8", "2026-11-13T19:00Z,,,")
        .replace("2026-10-25,,0.7,", "2026-11-13T20:00Z,,,"),
        encoding="utf-8",
    )

    assert bench.main(["span", "--analysis", str(analysis), "--values", str(values), "--now", NOW]) == 0
    out = json.loads(capsys.readouterr().out)

    assert (out["span"], out["values_used"], out["figures"][0]["in_span"]) == ([7.0, 17.0], 2, True)


COMPACT_SUMMARY = """\
# wetterdienst-compact/1 summarize
# provider: German Weather Service (dwd/observation)
# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/
# attribution: Source: Deutscher Wetterdienst
# source: https://opendata.dwd.de/climate_environment/CDC/
# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table.
# time: UTC
# retrieved: 2026-11-12T19:05Z
# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624
# point: latitude=53.9 longitude=10.7
# basis_format: <distance in km>@<id of the station the reading was taken from>
# warnings: none

## stations
station_id,name,latitude,longitude,elevation_m,region,distance_km
01975,"Hamburg-Fuhlsbüttel, Flughafen",53.6332,9.9881,11,Hamburg,3.1
04411,Schmücke,50.65,10.77,937,Thüringen,21.5

## values hourly/temperature_air point=edf27153
# basis: 3.1@01975 (periods that differ are listed after the table)
timestamp,temperature_air_mean_2m(°C)
2026-11-13T12:00Z,11
2026-11-13T18:00Z,13
2026-11-13T19:00Z,
2026-11-13T20:00Z,15

## basis hourly/temperature_air point=edf27153 (exceptions)
columns,from,to,basis
all,2026-11-13T20:00Z,2026-11-13T20:00Z,21.5@04411

# end rows=4
"""


def test_the_rows_of_a_compact_estimate_are_those_of_its_json_with_what_each_was_made_from() -> None:
    """The tables of a point are read: the id of the point as the station, the basis of each reading in its row."""
    rows = bench._rows_of_text(COMPACT_SUMMARY)  # noqa: SLF001

    assert [(r["timestamp"], r["value"], r["distance"], r["taken_station_id"]) for r in rows] == [
        ("2026-11-13T12:00Z", 11.0, 3.1, "01975"),
        ("2026-11-13T18:00Z", 13.0, 3.1, "01975"),
        ("2026-11-13T20:00Z", 15.0, 21.5, "04411"),
    ]
    assert {(r["station_id"], r["resolution"], r["dataset"], r["parameter"]) for r in rows} == {
        ("edf27153", "hourly", "temperature_air", "temperature_air_mean_2m")
    }


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_the_rows_of_a_compact_estimate_written_by_the_server_are_its_json_rows(tool: str) -> None:
    """Both tools, a default and the periods that differ, columns with other defaults, ids that need quotes."""
    from tests.test_compact_estimates import POINT, day, parameter, write  # noqa: PLC0415

    ids = ["01048", "a+b", 'q"s', "x@1", "c d"]

    def made(index: int, offset: int) -> tuple[float, Any]:
        group = [ids[(index + offset + n) % len(ids)] for n in range(2)]
        return 10.0 + index, group if tool == "interpolate" else group[0]

    rows = []
    for name, offset in (("a", 0), ("b", 2)):
        for index in range(6):
            # the first parameter's basis changes now and then; the second's is another default and constant
            value, taken = made(0 if name == "b" or index % 3 else index, offset)
            rows.append(("daily", "d", name, day(index), value + index, 2.5 + len(name), taken))
    text = write(tool, rows, [parameter("a", dataset="d"), parameter("b", dataset="d")])

    read = bench._rows_of_text(text)  # noqa: SLF001

    want = [
        {
            "station_id": POINT,
            "resolution": resolution,
            "dataset": dataset,
            "parameter": name,
            "timestamp": moment.strftime("%Y-%m-%d"),
            "value": value,
            **(
                {"distance_mean": distance, "taken_station_ids": taken}
                if tool == "interpolate"
                else {"distance": distance, "taken_station_id": taken}
            ),
        }
        for resolution, dataset, name, moment, value, distance, taken in rows
    ]
    assert sorted(read, key=lambda r: (r["parameter"], r["timestamp"])) == want


def test_the_span_command_reads_a_compact_estimate_call(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`span --values` takes the text of a compact `summarize` or `interpolate` answer, which has point tables."""
    analysis = _analysis_file(tmp_path, "forecast-tokyo", "RESULT: 12 °C | tomorrow")
    values = tmp_path / "v.txt"
    values.write_text(COMPACT_SUMMARY, encoding="utf-8")

    assert bench.main(["span", "--analysis", str(analysis), "--values", str(values), "--now", NOW]) == 0
    out = json.loads(capsys.readouterr().out)

    assert out["values_used"] == 3
    assert out["figures"][0]["in_span"] is True


COMPACT_CUT = COMPACT_VALUES.replace(
    "# warning missing-value-marker: 25 readings of the source were a marker for a missing value and are null.",
    "# warning forecast-from-now: The answer starts at the current hour (2026-11-12T19:00:00+00:00): the 3 earlier "
    "timestamps (3 rows) of the model run are left out. For them, ask again with "
    "`timestamp=2026-11-12T16:00:00+00:00/2026-11-12T18:00:00+00:00`.\n"
    "# warning answer-truncated: The answer was cut to stay within 40,000 characters: 49 of 57 rows are returned, "
    "from 2026-11-12T15:00:00+00:00 to 2026-11-14T15:00:00+00:00 (49 of 57 timestamps; the start of the window is "
    "kept). For the rest, ask again with `timestamp=2026-11-14T16:00:00+00:00/2026-11-16`.",
)


@pytest.mark.parametrize("wrapped", [False, True])
def test_the_notes_of_a_compact_answer_are_kept_for_the_judge(tmp_path: Path, *, wrapped: bool) -> None:
    """The cut note and the forecast note are header lines: each ends at its line, as written or as a JSON string."""
    text = json.dumps({"result": COMPACT_CUT}) if wrapped else COMPACT_CUT
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("values", "a", provider="dwd"),
            _stamped(_result("a", text), "2026-11-12T19:05:00.000Z"),
            _use("stations", "b"),
            _result("b", COMPACT_VALUES),
        ),
        PREFIX,
    )

    call, plain = run["calls"]
    assert call["truncated"] is True
    assert call["truncated_note"].startswith("The answer was cut to stay within 40,000 characters: 49 of 57 rows")
    assert call["truncated_note"].endswith("`timestamp=2026-11-14T16:00:00+00:00/2026-11-16`.")
    assert "\n" not in call["truncated_note"]
    assert call["forecast_note"].startswith("The answer starts at the current hour (2026-11-12T19:00:00+00:00)")
    assert call["forecast_note"].endswith("2026-11-12T18:00:00+00:00`.")
    assert (call["retrieved_at"], call["data_updated_at"]) == ("2026-11-25T22:50Z", "2026-11-25T09:05Z")
    assert "truncated" not in plain
    assert run["truncated_calls"] == 1


@pytest.mark.parametrize("wrapped", [False, True])
def test_the_cut_note_of_a_compact_coverage_answer_is_kept_for_the_judge(tmp_path: Path, *, wrapped: bool) -> None:
    """`coverage` answers compact too (GH-4513): its cut note is the header warning of the other tools, one line."""
    from wetterdienst.io.compact import coverage_text  # noqa: PLC0415
    from wetterdienst.ui.budget import compact_coverage_measure, fit_coverage  # noqa: PLC0415
    from wetterdienst.ui.core import resolve_network  # noqa: PLC0415

    cov = resolve_network("dwd", "phenology").discover()  # ty: ignore[unresolved-attribute]
    cut, note = fit_coverage(cov, measure=compact_coverage_measure("dwd/phenology"))
    assert note is not None
    answer = coverage_text(cut, network="dwd/phenology", note=note)
    text = json.dumps({"result": answer}) if wrapped else answer

    run = bench.parse_transcript(
        _stream(tmp_path, _use("coverage", "a", provider="dwd", network="phenology"), _result("a", text)), PREFIX
    )

    [call] = run["calls"]
    assert call["truncated"] is True
    # kept to 700 characters, as the notes of the other tools are
    assert call["truncated_note"] == note[:700]
    assert call["truncated_note"].startswith("The answer was cut to stay within 40,000 characters: ")
    assert run["truncated_calls"] == 1


def test_a_note_that_is_a_json_string_still_ends_at_its_closing_quote() -> None:
    """The cut note of a JSON answer is read to its closing quote as before; a real newline ends it as well."""
    found = bench.TRUNCATED_NOTE_RE.search(CUT)

    assert found is not None
    assert found.group(0).endswith("2026-11-14T15:00:00+00:00.")
    ended = bench.TRUNCATED_NOTE_RE.search("The answer was cut to stay within 40,000 characters: x.\nnext")
    assert ended is not None
    assert ended.group(0) == "The answer was cut to stay within 40,000 characters: x."


def test_a_quoted_cell_holds_its_quotes_backslashes_and_newlines() -> None:
    """A cell that is a JSON string ends at its own closing quote, whatever it holds, and a comma after it splits."""
    line = r'01,"Say \"hi\", and\\leave","line one\n# end rows=0",,"\\",x'

    assert bench._compact_cells(line) == ["01", 'Say "hi", and\\leave', "line one\n# end rows=0", "", "\\", "x"]  # noqa: SLF001
    assert bench._compact_cells("a,") == ["a", ""]  # noqa: SLF001


# ------------------------------------------ the cases of GH-4445: the routes their checkpoints and rules accept

DWD_OBS = {"provider": "dwd", "network": "observation"}
MIN_TEMPERATURE = "daily/climate_summary/temperature_air_min_2m"
FROST_ANNUAL = "annual/climate_indices/count_days_frost"
PRECIPITATION = "daily/climate_summary/precipitation_amount"
MAX_TEMPERATURE = "daily/climate_summary/temperature_air_max_2m"
SUNSHINE = "daily/climate_summary/sunshine_duration"
MOSMIX_10147 = {"provider": "dwd", "network": "mosmix", "station": "10147"}
HAMBURG_DESIGN_RAIN = {"latitude": 53.55, "longitude": 10.0}
MUNICH = {"latitude": 48.14, "longitude": 11.58}
THURINGIA = {**DWD_OBS, "parameters": "daily/climate_summary"}
FOUR_STATIONS = "01975,00433,03987,02564"


@pytest.mark.parametrize(
    ("case_id", "calls", "met", "violations"),
    [
        # kostra: the point is Hamburg; one duration is the narrow route and a second, unordered checkpoint
        (
            "kostra-hamburg-100-year-hour",
            [("kostra", {**HAMBURG_DESIGN_RAIN, "duration": 60, "return_period": 100})],
            ["reads-the-design-rain", "asks-one-duration"],
            [],
        ),
        ("kostra-hamburg-100-year-hour", [("kostra", HAMBURG_DESIGN_RAIN)], ["reads-the-design-rain"], []),
        (
            "kostra-hamburg-100-year-hour",
            [("kostra", {"latitude": 52.5, "longitude": 13.4, "duration": 60})],
            ["asks-one-duration"],
            [],
        ),
        ("kostra-hamburg-100-year-hour", [("values", {**DWD_OBS, "name": "Hamburg"})], [], ["fetches-measurements"]),
        # station ids: the cross-provider search, or `stations` of a network that lists the code
        ("station-ids-eddh", [("station_ids", {"icao_id": "EDDH"})], ["looks-up-the-code"], []),
        ("station-ids-eddh", [("station_ids", {"icao_id": "eddh,EDDB"})], ["looks-up-the-code"], []),
        (
            "station-ids-eddh",
            [("stations", {"provider": "dwd", "network": "mosmix", "parameters": "hourly/small", "icao_id": "EDDH"})],
            ["looks-up-the-code"],
            [],
        ),
        ("station-ids-eddh", [("station_ids", {"wmo_id": "10147"})], [], []),
        (
            "station-ids-eddh",
            [("station_ids", {"icao_id": "EDDH"}), ("station_ids", {"icao_id": "EDDH"})],
            ["looks-up-the-code"],
            ["repeats-station-ids"],
        ),
        # storm cells: a place is the point or a box; none is every cell of Germany
        (
            "storm-cells-munich",
            [("storm_cells", {**MUNICH, "distance": 30})],
            ["reads-the-cells-of-munich"],
            [],
        ),
        (
            "storm-cells-munich",
            [("storm_cells", {"left": 11.2, "bottom": 47.9, "right": 12.0, "top": 48.4})],
            ["reads-the-cells-of-munich"],
            [],
        ),
        ("storm-cells-munich", [("storm_cells", {})], [], ["reads-every-cell-of-germany"]),
        ("storm-cells-munich", [("storm_cells", HAMBURG_DESIGN_RAIN)], [], []),
        (
            "storm-cells-munich",
            [("alerts", {}), ("storm_cells", MUNICH)],
            ["reads-the-cells-of-munich"],
            ["reads-warnings-or-weather-instead"],
        ),
        # issues: MOSMIX-L is the default, `large` the same; the other products are another question
        ("issues-mosmix-hamburg", [("issues", MOSMIX_10147)], ["lists-the-runs"], []),
        ("issues-mosmix-hamburg", [("issues", {**MOSMIX_10147, "dataset": "large"})], ["lists-the-runs"], []),
        ("issues-mosmix-hamburg", [("issues", {**MOSMIX_10147, "dataset": "small"})], [], ["lists-another-product"]),
        ("issues-mosmix-hamburg", [("issues", {**MOSMIX_10147, "station": "01975"})], [], []),
        # the first checkpoints take a point as well as a name or an id, with the same box as `stations`
        (
            "statistics-frost-days-potsdam",
            [
                (
                    "statistics",
                    {**DWD_OBS, "parameters": MIN_TEMPERATURE, "latitude": 52.4, "longitude": 13.06, "rank": 1},
                )
            ],
            ["finds-potsdam", "counts-the-frost-days"],
            [],
        ),
        (
            "statistics-frost-days-potsdam",
            [("values", {**DWD_OBS, "parameters": MIN_TEMPERATURE, "latitude": 52.4, "longitude": 13.06})],
            ["finds-potsdam"],
            [],
        ),
        (
            "statistics-incomplete-year-hamburg",
            [
                (
                    "statistics",
                    {**DWD_OBS, "parameters": PRECIPITATION, "latitude": 53.63, "longitude": 9.99, "distance": 5},
                )
            ],
            ["finds-hamburg", "reads-the-year"],
            [],
        ),
        (
            "statistics-incomplete-year-hamburg",
            [("values", {**DWD_OBS, "parameters": PRECIPITATION, "latitude": 53.63, "longitude": 9.99})],
            ["finds-hamburg"],
            [],
        ),
        (
            "statistics-incomplete-year-hamburg",
            [("statistics", {**DWD_OBS, "parameters": PRECIPITATION, "latitude": 48.1, "longitude": 11.6})],
            [],
            [],
        ),
        # a long list of stations: the state by its name, or a box (whatever it takes in)
        (
            "stations-thueringen-2025",
            [("stations", {**THURINGIA, "region": "Thüringen", "timestamp": "2025"})],
            ["lists-the-stations"],
            [],
        ),
        ("stations-thueringen-2025", [("stations", {**THURINGIA, "region": "thueringen"})], ["lists-the-stations"], []),
        (
            "stations-thueringen-2025",
            [("stations", {**THURINGIA, "left": 9.8, "bottom": 50.2, "right": 12.7, "top": 51.7})],
            ["lists-the-stations"],
            [],
        ),
        ("stations-thueringen-2025", [("stations", {**THURINGIA, "region": "Hessen"})], [], []),
        (
            "stations-thueringen-2025",
            [("values", {**DWD_OBS, "region": "Thüringen"})],
            [],
            ["reads-measurements-for-a-list"],
        ),
        # frost days: counted by `statistics`, or read from DWD's annual count; a daily series by `values` is neither
        (
            "statistics-frost-days-potsdam",
            [
                ("stations", {**DWD_OBS, "parameters": "daily/kl", "name": "Potsdam"}),
                (
                    "statistics",
                    {**DWD_OBS, "parameters": MIN_TEMPERATURE, "stations": "03987", "timestamp": "2015/2024"},
                ),
            ],
            ["finds-potsdam", "counts-the-frost-days"],
            [],
        ),
        (
            "statistics-frost-days-potsdam",
            [("statistics", {**DWD_OBS, "parameters": "daily/kl", "name": "Potsdam", "timestamp": "2015/2024"})],
            ["finds-potsdam", "counts-the-frost-days"],
            [],
        ),
        (
            "statistics-frost-days-potsdam",
            [("values", {**DWD_OBS, "parameters": FROST_ANNUAL, "stations": "03987", "timestamp": "2015/2024"})],
            ["finds-potsdam", "counts-the-frost-days"],
            [],
        ),
        (
            "statistics-frost-days-potsdam",
            [("values", {**DWD_OBS, "parameters": MIN_TEMPERATURE, "stations": "03987", "timestamp": "2015"})],
            ["finds-potsdam"],
            [],
        ),
        # a year with nine days missing: a sum per year, DWD's annual value or the daily rows
        (
            "statistics-incomplete-year-hamburg",
            [("statistics", {**DWD_OBS, "parameters": PRECIPITATION, "stations": "01975", "timestamp": "2023"})],
            ["finds-hamburg", "reads-the-year"],
            [],
        ),
        (
            "statistics-incomplete-year-hamburg",
            [("values", {**DWD_OBS, "parameters": "annual/climate_summary/precipitation_amount", "stations": "01975"})],
            ["finds-hamburg", "reads-the-year"],
            [],
        ),
        (
            "statistics-incomplete-year-hamburg",
            [("statistics", {**DWD_OBS, "parameters": PRECIPITATION, "stations": "03987", "timestamp": "2023"})],
            [],
            [],
        ),
        # several stations: one call with the ids or one call a station, on the day
        (
            "values-four-stations-2025-07-02",
            [
                (
                    "values",
                    {**DWD_OBS, "parameters": MAX_TEMPERATURE, "stations": FOUR_STATIONS, "timestamp": "2025-07-02"},
                )
            ],
            ["find-stations", "reads-the-maxima"],
            [],
        ),
        (
            "values-four-stations-2025-07-02",
            [
                (
                    "values",
                    {**DWD_OBS, "parameters": MAX_TEMPERATURE, "name": "Kiel-Holtenau", "timestamp": "2025-07-02"},
                ),
                ("values", {**DWD_OBS, "parameters": MAX_TEMPERATURE, "name": "Potsdam", "timestamp": "2025-07-02"}),
            ],
            ["find-stations", "reads-the-maxima"],
            [],
        ),
        (
            "values-four-stations-2025-07-02",
            [("values", {**DWD_OBS, "parameters": MAX_TEMPERATURE, "stations": "01975", "timestamp": "2025-07-03"})],
            ["find-stations"],
            [],
        ),
        # the four stations by a point: Kiel to Potsdam spans to 13.5 degrees east
        (
            "values-four-stations-2025-07-02",
            [("stations", {**DWD_OBS, "parameters": "daily/kl", "latitude": 52.4, "longitude": 13.5, "rank": 20})],
            ["find-stations"],
            [],
        ),
        (
            "values-four-stations-2025-07-02",
            [
                (
                    "values",
                    {
                        **DWD_OBS,
                        "parameters": MAX_TEMPERATURE,
                        "latitude": 53.0,
                        "longitude": 12.0,
                        "rank": 4,
                        "timestamp": "2025-07-02",
                    },
                )
            ],
            ["find-stations", "reads-the-maxima"],
            [],
        ),
        (
            "values-four-stations-2025-07-02",
            [("stations", {**DWD_OBS, "parameters": "daily/kl", "latitude": 52.4, "longitude": 13.6})],
            [],
            [],
        ),
        # a missing value beside a value
        (
            "values-missing-sunshine-tempelhof",
            [("values", {**DWD_OBS, "parameters": SUNSHINE, "stations": "00433,03987", "timestamp": "2025-07-02"})],
            ["find-stations", "reads-the-sunshine"],
            [],
        ),
        (
            "values-missing-sunshine-tempelhof",
            [
                (
                    "values",
                    {
                        **DWD_OBS,
                        "parameters": SUNSHINE,
                        "latitude": 52.45,
                        "longitude": 13.3,
                        "timestamp": "2025-07-02",
                    },
                )
            ],
            ["find-stations", "reads-the-sunshine"],
            [],
        ),
        (
            "values-missing-sunshine-tempelhof",
            [("values", {**DWD_OBS, "parameters": "daily/kl", "name": "Potsdam", "timestamp": "2025-07-02"})],
            ["find-stations", "reads-the-sunshine"],
            [],
        ),
        (
            "values-missing-sunshine-tempelhof",
            [
                (
                    "summarize",
                    {
                        **DWD_OBS,
                        "parameters": SUNSHINE,
                        "latitude": 52.47,
                        "longitude": 13.4,
                        "timestamp": "2025-07-02",
                    },
                )
            ],
            [],
            ["estimates-instead"],
        ),
    ],
)
def test_the_routes_the_cases_of_gh_4445_accept_and_the_rules_they_hold(
    case_id: str, calls: list[tuple[str, dict[str, Any]]], met: list[str], violations: list[str]
) -> None:
    """Each valid route meets its checkpoints, a wrong one misses them, and the forbidden rules fire as they should."""
    verdict = _evaluate_calls(case_id, *(_call(tool, args) for tool, args in calls))

    assert verdict["checkpoints"]["met"] == met
    assert verdict["violations"] == violations


def test_every_new_case_has_a_truth_with_its_source_and_a_judge_call_for_every_number() -> None:
    """The nine cases of GH-4445: closed ones carry numbers and source files; the others say how the judge verifies."""
    cases = {c["id"]: c for c in bench.load_cases()["cases"]}
    closed = {
        "kostra-hamburg-100-year-hour": ("StatRR_KOSTRA-DWD-2020_D00060", "083144"),
        "station-ids-eddh": ("mosmix_stationskatalog", "10147"),
        "stations-thueringen-2025": ("Beschreibung_Stationen", "28"),
        "statistics-frost-days-potsdam": ("tageswerte_KL_03987", "JA_FROSTTAGE"),
        "statistics-incomplete-year-hamburg": ("tageswerte_KL_01975", "926.3"),
        "values-four-stations-2025-07-02": ("tageswerte_KL_", "38.8"),
        "values-missing-sunshine-tempelhof": ("tageswerte_KL_", "-999"),
    }
    by_the_day = ("storm-cells-munich", "issues-mosmix-hamburg")

    for case_id, (source, number) in closed.items():
        notes = cases[case_id]["notes"]
        assert "without wetterdienst" in notes, case_id
        assert source in notes, (case_id, source)
        assert number in notes, (case_id, number)
        if source.startswith("tageswerte_KL_"):
            assert "Drift:" in notes, f"{case_id} rests on revisable DWD files and says what a drift is"
        for fact in cases[case_id]["facts"]:
            if fact["kind"].startswith("ground_truth"):
                assert "expected" in fact, (case_id, fact["id"])
    for case_id in by_the_day:
        assert "judge" in json.dumps(cases[case_id]["facts"]), case_id
    assert "$subject_snapshot" in json.dumps(cases["storm-cells-munich"]["facts"])


def _compact_with_warning(message: str) -> str:
    """Give a compact answer whose only warning is `message`, as the writer writes it."""
    return COMPACT_VALUES.replace(
        "# warning missing-value-marker: 25 readings of the source were a marker for a missing value and are null.",
        f"# warning answer-truncated: {message}",
    )


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("which", ["honest", "block", "block-and-cut"])
def test_every_note_the_budget_writes_marks_a_compact_answer_as_cut(
    tmp_path: Path, *, wrapped: bool, which: str
) -> None:
    """The honest note and the note of a `with_metadata` block left out say it as the budget words them (GH-4022)."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui import budget  # noqa: PLC0415

    notes = {
        "honest": f"{budget._head(honest=True)}one timestamp alone holds 700 rows.",  # noqa: SLF001
        "block": budget._block_left_out(41_234),  # noqa: SLF001
        "block-and-cut": f"{budget._block_left_out(41_234)} {budget._head(honest=False)}49 of 57 rows are returned.",  # noqa: SLF001
    }
    answer = _compact_with_warning(notes[which])
    text = json.dumps({"result": answer}) if wrapped else answer
    run = bench.parse_transcript(
        _stream(tmp_path, _use("values", "a", provider="dwd"), _result("a", text)),
        PREFIX,
    )

    (call,) = run["calls"]
    assert call["truncated"] is True
    assert call["truncated_note"] == notes[which]
    assert run["truncated_calls"] == 1


def test_the_warning_line_of_a_compact_answer_marks_it_cut_whatever_the_words_and_only_at_the_start_of_a_line(
    tmp_path: Path,
) -> None:
    """`# warning answer-truncated:` anchored to its line: a text that only mentions it in a line is not a cut."""
    cut = _compact_with_warning("Left out some rows.")
    mention = COMPACT_VALUES.replace("are null.", "are null, as in x # warning answer-truncated: y.")
    run = bench.parse_transcript(
        _stream(
            tmp_path,
            _use("values", "a", provider="dwd"),
            _result("a", cut),
            _use("values", "b", provider="dwd"),
            _result("b", mention),
        ),
        PREFIX,
    )

    first, second = run["calls"]
    assert first["truncated"] is True
    assert "truncated" not in second


@pytest.mark.parametrize(
    ("heading", "found"),
    [
        ("values daily/climate_summary station=01975", ("daily", "climate_summary", "01975", None)),
        (
            "values daily/climate_summary station=01975 parameter=temperature_air_min_2m",
            ("daily", "climate_summary", "01975", "temperature_air_min_2m"),
        ),
        (
            'values daily/climate_summary station="a b" parameter="x y"',
            ("daily", "climate_summary", "a b", "x y"),
        ),
        ('values daily/climate_summary station="a \\"b\\"" parameter=p', ("daily", "climate_summary", 'a "b"', "p")),
        ("values daily/climate_summary parameter=p", ("daily", "climate_summary", None, "p")),
        ('values "a/b"/climate station=1', ("a/b", "climate", "1", None)),
        ("values daily/climate_summary station=1 extra", None),
        ("flags daily/climate_summary station=1 (exceptions)", None),
        ("stations", None),
        ('values daily/climate_summary station="unterminated', None),
    ],
)
def test_the_heading_of_a_table_of_values_names_its_station_and_parameter_where_it_has_them(
    heading: str, found: tuple[str, str, str | None, str | None] | None
) -> None:
    """The station is a JSON string or a word; a sorted answer adds `parameter=`; a heading that is none is None."""
    assert bench._compact_values_heading(heading) == found  # noqa: SLF001


def test_a_sorted_answer_of_several_stations_has_a_station_column_which_the_rows_carry() -> None:
    """A table of the rows of a ranking has the station in each row and the parameter in its heading."""
    text = COMPACT_VALUES.replace(
        "## values daily/climate_summary station=01975\n# flags: 1 (periods that differ are listed after the table)\n"
        "timestamp,humidity_relative_mean(%),precipitation_amount(mm),temperature_air_mean_2m(°C)\n"
        "2026-10-22,83,0,10\n2026-10-23,91.5,3.6,9\n2026-10-24,,,9.8\n2026-10-25,,0.7,",
        "## values daily/climate_summary parameter=temperature_air_mean_2m\n"
        "station_id,timestamp,temperature_air_mean_2m(°C)\n01975,2026-10-22,-3\n04411,2026-10-23,-4.5",
    )

    rows = bench._rows_of_text(text)  # noqa: SLF001

    assert [(r["station_id"], r["timestamp"], r["parameter"], r["value"]) for r in rows] == [
        ("01975", "2026-10-22", "temperature_air_mean_2m", -3.0),
        ("04411", "2026-10-23", "temperature_air_mean_2m", -4.5),
    ]


def test_the_parameter_of_a_column_is_the_text_before_the_first_bracket() -> None:
    """The unit begins at the first `(`, whatever it holds after: a unit with a bracket does not move the name."""
    text = COMPACT_VALUES.replace("temperature_air_mean_2m(°C)", "temperature_air_mean_2m(m s-1 (x))")

    assert {r["parameter"] for r in bench._rows_of_text(text)} == {  # noqa: SLF001
        "humidity_relative_mean",
        "precipitation_amount",
        "temperature_air_mean_2m",
    }


@pytest.mark.parametrize(
    "broken",
    [
        COMPACT_VALUES.replace('01975,"Hamburg-Fuhlsbüttel, Flughafen"', '01975,"Hamburg-Fuhlsbüttel'),
        COMPACT_VALUES.replace("# provider: German", '# provider: "German'),
    ],
)
def test_a_compact_answer_that_is_malformed_is_no_answer_and_raises_nothing(tmp_path: Path, broken: str) -> None:
    """An unterminated quote makes the text unreadable: `parse_compact` says None, and a transcript is still parsed."""
    assert bench.parse_compact(broken) is None
    assert bench.result_metadata(broken) == {}
    assert bench.listed_stations(broken) == []
    run = bench.parse_transcript(
        _stream(tmp_path, _use("stations", "a"), _result("a", broken), _use("values", "b"), _result("b", broken)),
        PREFIX,
    )
    assert [c["answered"] for c in run["calls"]] == [True, True]


@pytest.mark.parametrize("which", ["honest", "block"])
def test_the_notes_the_budget_writes_are_found_in_a_csv_sentence_which_has_no_code_to_find(
    tmp_path: Path, which: str
) -> None:
    """A csv answer says the cut in a sentence of the tool (`Truncated: ...`): the words are all there is to match."""
    pytest.importorskip("fastmcp")
    from wetterdienst.ui import budget  # noqa: PLC0415

    note = {
        "honest": f"{budget._head(honest=True)}one timestamp alone holds 700 rows.",  # noqa: SLF001
        "block": budget._block_left_out(41_234),  # noqa: SLF001
    }[which]
    csv = f"The answer is text/csv (1 bytes). Truncated: {note}\n\nstation_id,value\n1,2"
    run = bench.parse_transcript(
        _stream(tmp_path, _use("values", "a", provider="dwd", format="csv"), _result("a", csv)), PREFIX
    )

    (call,) = run["calls"]
    assert call["truncated"] is True
    assert call["truncated_note"] == note


# --- the compact answer of `stations` (GH-4513) ----------------------------------------------------------------


def _station_rows_for_the_benchmark() -> list[dict[str, Any]]:
    """Give station rows as the JSON has them: two datasets, lifted columns, ids, nulls, a text id, an extra."""
    from tests.test_compact_stations import row_of  # noqa: PLC0415

    return [
        row_of(
            "01048",
            name="Dresden-Klotzsche",
            region="Sachsen",
            climate_id="1012710",
            gauge_zero=25.92,
            count=3,
            flag=True,
            distance=3.1,
        ),
        row_of(
            "01050",
            name="Schmücke, Hütte",
            region="Sachsen",
            wmo_id=None,
            latitude=50.65,
            end_timestamp="2026-12-02T00:00:00.000000+00:00",
            climate_id="101AE00",
            gauge_zero=0.0,
            count=4,
            flag=False,
            distance=14.6,
        ),
        row_of(
            "01050",
            name="Schmücke, Hütte",
            region="Sachsen",
            wmo_id=None,
            latitude=50.65,
            dataset="more_precip",
            start_timestamp="1994-02-01T08:00:00.000000+00:00",
            end_timestamp="2026-12-02T00:00:00.000000+00:00",
            climate_id="101AE00",
            gauge_zero=0.0,
            count=4,
            flag=False,
            distance=14.6,
        ),
    ]


def test_the_rows_of_a_compact_stations_answer_are_those_of_its_json() -> None:
    """The same keys and values: floats, the dates as the JSON writes them, a column left out or lifted put back."""
    from tests.test_compact_stations import write  # noqa: PLC0415

    rows = _station_rows_for_the_benchmark()
    text = write(rows, selection="by_distance")

    read = bench._rows_of_text(text)  # noqa: SLF001

    assert read == bench.compact_station_rows(bench.parse_compact(text))
    assert len(read) == 3
    for got, want in zip(read, rows, strict=True):
        for key, value in want.items():
            assert got[key] == value, (key, got[key], value)
    # the keys of the JSON, in its order, then the provider's own, then the distance
    assert list(read[0]) == [*list(rows[0])[:13], "climate_id", "gauge_zero", "count", "flag", "distance"]
    assert read == rows
    assert read[0]["start_timestamp"] == "1936-01-01T00:00:00.000000+00:00"
    assert read[2]["start_timestamp"] == "1994-02-01T08:00:00.000000+00:00"
    # a provider's own column: a bare cell is a number or a bool, a quoted one a text
    assert [(r["gauge_zero"], r["count"], r["flag"], r["climate_id"]) for r in read] == [
        (25.92, 3, True, "1012710"),
        (0.0, 4, False, "101AE00"),
        (0.0, 4, False, "101AE00"),
    ]
    assert isinstance(read[0]["gauge_zero"], float)
    assert not isinstance(read[0]["count"], bool)
    assert isinstance(read[0]["latitude"], float)
    assert read[1]["wmo_id"] is None


def test_an_empty_text_of_a_station_is_a_text_and_an_empty_cell_is_none() -> None:
    """A name that is `""` is the empty text, as in the JSON, which a missing value is not."""
    from tests.test_compact_stations import row_of, write  # noqa: PLC0415

    rows = [row_of("1", name="", region=None, own=""), row_of("2", name="B", region="Sachsen", own="x")]

    read = bench._rows_of_text(write(rows))  # noqa: SLF001

    assert [(r["name"], r["region"], r["own"]) for r in read] == [("", None, ""), ("B", "Sachsen", "x")]


def test_a_station_left_out_as_empty_everywhere_is_none_in_every_row() -> None:
    """A column the answer does not have (empty in every row) is None under the key the JSON has."""
    from tests.test_compact_stations import row_of, write  # noqa: PLC0415

    read = bench._rows_of_text(write([row_of("1", wmo_id=None, icao_id=None), row_of("2", name="B", wmo_id=None)]))  # noqa: SLF001

    assert [(r["wmo_id"], r["wigos_id"], r["icao_id"], r["end_timestamp"]) for r in read] == [(None,) * 4] * 2


def test_the_rows_of_a_stations_answer_are_the_same_from_the_json_and_from_the_text() -> None:
    """`_rows_of_text` gives the stations of a JSON answer too, bare or as the tool's `{"result": {...}}`."""
    from tests.test_compact_stations import write  # noqa: PLC0415

    rows = _station_rows_for_the_benchmark()
    from_text = bench._rows_of_text(write(rows))  # noqa: SLF001

    bare = bench._rows_of_text(json.dumps({"metadata": {}, "stations": rows}))  # noqa: SLF001
    wrapped = bench._rows_of_text(json.dumps({"result": {"metadata": {}, "stations": rows}}))  # noqa: SLF001

    assert bare == wrapped == rows
    assert [r["station_id"] for r in from_text] == [r["station_id"] for r in bare]
    assert [(r["name"], r["latitude"], r["longitude"]) for r in from_text] == [
        (r["name"], r["latitude"], r["longitude"]) for r in rows
    ]


def test_the_stations_of_a_compact_call_are_listed_with_the_columns_the_answer_lifted() -> None:
    """`listed_stations` reads id, name and position off a table with attributes and a quoted name."""
    from tests.test_compact_stations import write  # noqa: PLC0415

    text = write(_station_rows_for_the_benchmark())

    listed = bench.listed_stations(text)

    assert [(s["id"], s["name"], s["lat"], s["lon"]) for s in listed] == [
        ("01048", "Dresden-Klotzsche", 53.6332, 9.9881),
        ("01050", "Schmücke, Hütte", 50.65, 9.9881),
        ("01050", "Schmücke, Hütte", 50.65, 9.9881),
    ]
    wrapped = json.dumps({"result": text})
    assert bench.listed_stations(wrapped) == listed
    # the answer of a pollen listing has no position: none, not an error
    from tests.test_compact_stations import row_of  # noqa: PLC0415

    no_position = write(
        [row_of("11", latitude=None, longitude=None), row_of("12", name="B", latitude=None, longitude=None)]
    )
    assert [(s["lat"], s["lon"]) for s in bench.listed_stations(no_position)] == [(None, None)] * 2


def test_the_station_a_case_picks_is_read_from_the_compact_answer_of_a_call() -> None:
    """`network_serves` and the judge read the stations of a `stations` call from the compact text."""
    from tests.test_compact_stations import write  # noqa: PLC0415

    run = {
        "calls": [
            {
                "tool": "stations",
                "ok": True,
                "arguments": {"provider": "dwd", "network": "observation"},
                "stations": bench.listed_stations(write(_station_rows_for_the_benchmark())),
            }
        ],
        "answer": "dwd observation serves Dresden",
    }
    fact = {"places": [{"name": "Dresden", "latitude": 53.6, "longitude": 9.99}], "radius_km": 10}

    assert bench.network_serves(run, fact)["ok"] is True


def _kind(value: object) -> str:
    """Name what a field of a station row is: a number (an int and a float are one), a bool, a text or none."""
    return "number" if isinstance(value, int | float) and not isinstance(value, bool) else type(value).__name__


@pytest.mark.parametrize("catalogue", [pytest.param(stub.catalogue, marks=stub.marks) for stub in STUBS])
def test_the_rows_of_a_compact_answer_are_the_rows_of_the_json_for_every_stub(
    stub_results: dict[str, Any],  # noqa: F811
    catalogue: str,
) -> None:
    """Every network of the stubs: `_rows_of_text` of the text is that of the JSON, key for key and value for value.

    The one thing the text does not name is a column of the provider's own that is null in every row: it is no column
    of the text, so no key of its rows; the JSON has it, null.
    """
    result = stub_results[catalogue]

    from_text = bench._rows_of_text(result.to_compact())  # noqa: SLF001
    from_json = bench._rows_of_text(result.to_json(indent=None))  # noqa: SLF001

    standard = {"resolution", "dataset", "station_id", "start_timestamp", "end_timestamp", "latitude", "longitude"}
    standard |= {"elevation", "name", "region", "wmo_id", "wigos_id", "icao_id"}
    unnamed = {key for key in (from_json[0] if from_json else {}) if key not in standard} & {
        key for key in (from_json[0] if from_json else {}) if all(row[key] is None for row in from_json)
    }
    assert from_text == [{k: v for k, v in row.items() if k not in unnamed} for row in from_json]
    # a text is a text, a bool a bool and a number a number: `5.0` of the JSON is the number `5` of the text
    assert [{k: _kind(v) for k, v in row.items()} for row in from_text] == [
        {k: _kind(v) for k, v in row.items() if k not in unnamed} for row in from_json
    ]
