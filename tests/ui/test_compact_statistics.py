# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `statistics` over REST, the command line, Python and MCP (GH-4513).

One stub of a DWD network (`row_options_stub`) answers every surface, as in `test_statistics.py`. The text each surface
makes is held to the JSON the REST API answers for the same request, through `tests/compact_reader.py` (which shares no
code with the writer): the series, the groups with their unit, the options as read, the totals, the warnings and the
parameters come out of the text field by field. Over MCP the tool answers it when a call gives no `format`, and cuts it
after whole groups to the budget, with the room for the note that GH-4525 holds the JSON to.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import polars as pl
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import parse, statistics
from tests.model.statistics_stub import at, daily, serve_custom
from tests.ui.row_options_stub import GUST, TMIN, serve
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests, structured_size
from wetterdienst.ui.restapi import app
from wetterdienst.util.response_warnings import begin_response

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_BASE = {"provider": "dwd", "network": "observation", "parameters": TMIN, "timestamp": "2018/2020", "all": "true"}
_NOW = "2026-12-03T09:44:00+00:00"
_TWO = f"{TMIN},{GUST}"


@pytest.fixture(autouse=True)
def _stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve the stub network on every test of this module, every answer retrieved at one time."""
    serve(monkeypatch)
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**_BASE, **params, **({"format": fmt} if fmt else {})}
    # an option given as None is left out (`all=None` for a request that names its stations)
    return TestClient(app).get("/api/v1/statistics", params={k: v for k, v in query.items() if v is not None})


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get(
        "/api/v1/statistics", params={**_BASE, **params}
    )


def _stamp(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.removesuffix("Z")).replace(tzinfo=dt.UTC)


_WHOLE_DAYS = {"daily", "monthly", "annual", "multi_annual"}


def _shortened(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give the series as the text writes its stamps: the JSON has full ones, the text short ones (GH-4892)."""

    def short(text: str | None, resolution: str) -> str | None:
        if text is None:
            return None
        moment = dt.datetime.fromisoformat(text).astimezone(dt.UTC)
        if resolution in _WHOLE_DAYS and moment.time() == dt.time(0):
            return moment.strftime("%Y-%m-%d")
        return moment.strftime("%Y-%m-%dT%H:%MZ")

    shortened = []
    for original in series:
        entry = {
            **original,
            "first_timestamp": short(original["first_timestamp"], original["resolution"]),
            "last_timestamp": short(original["last_timestamp"], original["resolution"]),
        }
        entry["groups"] = [
            {key: short(value, entry["resolution"]) if key.endswith("_at") else value for key, value in group.items()}
            for group in original["groups"]
        ]
        shortened.append(entry)
    return shortened


def _same(document: dict[str, Any], text: str) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer: series, groups, units, options, totals, warnings."""
    read = statistics(parse(text))
    metadata = document["metadata"]
    assert read["series"] == _shortened(document["series"])
    assert read["search"]["options"] == metadata["search"]["options"]
    assert read["search"]["totals"] == metadata["search"]["totals"]
    # the window is written to the second, the JSON to the microsecond
    for bound in ("start", "end"):
        want = metadata["search"]["window"][bound]
        got = read["search"]["window"][bound]
        assert (got == "..") == (want is None), bound
        if want is not None:
            assert _stamp(got) == _stamp(want).replace(microsecond=0), bound
    assert read["parameters"] == metadata["request"]["parameters"]
    assert read["selection"] == {
        "filter": metadata["request"]["stations"]["filter"],
        "count": metadata["request"]["stations"]["count"],
    }
    assert [code for code, _ in read["warnings"]] == [w["code"] for w in metadata["warnings"]]
    assert read["rows"] == metadata["counts"]["rows"] == sum(len(s["groups"]) for s in document["series"])
    return read


# ----------------------------------------------------------------------------------------------------------------
# the REST route
# ----------------------------------------------------------------------------------------------------------------

_REQUESTS = [
    pytest.param({"aggregate": "count", "by": "year", "filter": "value<0"}, id="frost days"),
    pytest.param(
        {"aggregate": "mean,min,max", "by": "year,month", "sort": "-mean", "first": 4}, id="warmest months first"
    ),
    pytest.param(
        {"aggregate": "sum,count", "by": "year", "filter": "month=12|1|2", "year_start": 12, "max_missing": 30},
        id="winters",
    ),
    pytest.param({"aggregate": "mean", "by": "year,month", "max_missing": 10, "max_missing_run": 4}, id="a run"),
    pytest.param({"aggregate": "earliest,latest", "by": "month", "having": "searched>0", "max_rows": 20}, id="capped"),
    pytest.param({"aggregate": "mean", "by": "year"}, id="a mean of groups with gaps: null"),
    pytest.param(
        {"aggregate": "max,count", "by": "year,month", "sort": "-max", "first": 5, "per": "none"}, id="ranked"
    ),
    pytest.param(
        {"aggregate": "max,count", "by": "year", "sort": "-max", "first": 2, "per": "none", "parameters": _TWO},
        id="two parameters ranked",
    ),
    pytest.param({"aggregate": "mean,max", "by": "year", "parameters": _TWO}, id="two parameters"),
    pytest.param({"aggregate": "count", "by": "month", "having": "count>1000"}, id="no group matches"),
]


@pytest.mark.parametrize("options", _REQUESTS)
def test_the_text_is_the_json_read_back(options: dict[str, Any]) -> None:
    """Every series, group, unit, option, total and warning of the JSON comes back out of the text."""
    as_json = _rest("json", **options)
    as_text = _rest("compact", **options)

    assert as_json.status_code == 200, as_json.text
    assert as_text.status_code == 200, as_text.text
    _same(as_json.json(), as_text.text)


def test_the_response_has_the_media_type_of_the_format_and_the_headers_of_the_json() -> None:
    """One body in the media type of the format; the licence, the credit line and the warnings travel in headers too."""
    options = {"aggregate": "mean,max", "by": "year", "max_missing": 30}

    as_text = _rest(**options)
    as_json = _rest("json", **options)

    assert as_text.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert int(as_text.headers["content-length"]) == len(as_text.content)
    assert as_text.content.decode("utf-8") == as_text.text
    assert as_text.text.startswith("# wetterdienst-compact/1 statistics\n# provider: ")
    assert as_text.text.endswith(f"# end rows={as_json.json()['metadata']['counts']['rows']}\n")
    for header in ("x-wetterdienst-license", "x-wetterdienst-attribution"):
        if header in as_json.headers:
            assert as_text.headers[header] == as_json.headers[header]


def test_rest_and_the_command_line_and_python_keep_json_as_the_default() -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    response = _rest(None, aggregate="count", by="year")

    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["series"]
    run = CliRunner().invoke(cli, _cli_args("--aggregate=count", "--by=year"))
    assert run.exit_code == 0, run.output
    assert json.loads(run.stdout)["series"]


def test_the_text_says_what_the_json_does_in_its_header() -> None:
    """The provider, the licence, the credit line, the processing note, the parameters, the options and the totals."""
    text = _rest(aggregate="mean,min", by="year", max_missing=30).text
    document = _rest("json", aggregate="mean,min", by="year", max_missing=30).json()
    parsed = parse(text)
    block = document["metadata"]

    assert parsed.get("provider") == "German Weather Service (dwd/observation)"
    assert parsed.get("license", "").startswith("CC-BY-4.0 ")
    assert parsed.get("attribution") == block["provider"]["attribution"]
    assert parsed.get("processing") == block["processing_note"]
    assert parsed.get("parameters") == "daily/climate_summary: temperature_air_min_2m"
    assert parsed.get("search") == "aggregate=mean,min by=year per=station year_start=1 max_missing=30"
    assert parsed.get("selection") == "all count=3"
    totals = dict(word.split("=") for word in (parsed.get("search_totals") or "").split())
    assert totals["groups_returned"] == "9"
    assert totals["searched"] == str(block["search"]["totals"]["searched"])


def test_the_units_are_in_the_column_lines_and_a_sum_of_temperatures_is_in_degree_days() -> None:
    """`mean(°C)`, `sum(°Cd)`; a count has none (GH-4893).

    The series table says them too, for a table that has no row, by name and with their symbols.
    """
    text = _rest(aggregate="mean,sum,count", by="year", max_missing=30).text
    table = parse(text).table("groups ")

    assert table.columns[:5] == ["station_id", "year", "mean(°C)", "sum(°Cd)", "count"]
    series = statistics(parse(text))["series"]
    assert {(s["unit"], s["unit_symbol"]) for s in series} == {("degree_celsius", "°C")}
    assert {json.dumps(s["units"]) for s in series} == {'{"sum": "degree_celsius_day"}'}
    assert {json.dumps(s["unit_symbols"], ensure_ascii=False) for s in series} == {'{"sum": "°Cd"}'}


def test_a_group_that_is_not_complete_has_an_empty_mean_and_says_it_is_not() -> None:
    """The completeness rules carry over: the mean of a group with a gap is null (an empty cell), `complete` false."""
    text = _rest(aggregate="mean,count", by="year").text
    parsed = parse(text)
    table = parsed.table("groups ")

    rows = [dict(zip(table.columns, row, strict=True)) for row in table.rows]
    assert rows
    assert {row["mean(°C)"] for row in rows} == {None}
    assert {dict(table.attributes).get("complete") or row.get("complete") for row in rows} == {"false"}
    assert any(key.startswith("warning incomplete-groups") for key, _ in parsed.header)
    _same(_rest("json", aggregate="mean,count", by="year").json(), text)


def test_a_station_and_complete_that_every_row_has_are_lifted_into_an_attribute() -> None:
    """One station, two years: `station_id` and `complete` are said once under the heading, the years are rows."""
    text = _rest(
        aggregate="mean,max", by="year", stations="00002", all=None, max_missing=30, timestamp="2019/2020"
    ).text
    table = parse(text).table("groups ")

    assert dict(table.attributes) == {"station_id": "00002", "complete": "true"}
    assert table.columns[0] == "year"
    assert [row[0] for row in table.rows] == ["2019", "2020"]
    # a table of one row has nothing to lift
    one = parse(_rest(aggregate="mean", by="year", stations="00002", all=None, max_missing=30, timestamp="2019").text)
    assert one.table("groups ").attributes == []
    assert one.table("groups ").columns[:2] == ["station_id", "year"]
    # several stations: the `station_id` is a column, and `complete` still holds for every row
    many = parse(_rest(aggregate="count", by="year", max_missing=30).text).table("groups ")
    assert dict(many.attributes) == {"complete": "true"}
    assert many.columns[0] == "station_id"


def test_the_ranks_of_per_none_are_in_the_text_in_their_order() -> None:
    """The groups of a parameter over its stations are rows in the order of their rank, and the rank is a column."""
    text = _rest(aggregate="max,count", by="year,month", sort="-max", first=5, per="none").text
    table = parse(text).table("groups ")
    rows = [dict(zip(table.columns, row, strict=True)) for row in table.rows]

    assert "rank" in table.columns
    assert [int(row["rank"]) for row in rows] == list(range(1, len(rows) + 1))
    assert len(rows) == 5


def test_no_group_is_no_table_of_groups_and_the_series_are_still_told() -> None:
    """A `having` that nothing meets: the series have their rows and no group, as the JSON has them."""
    options = {"aggregate": "count", "by": "month", "having": "count>1000"}
    text = _rest(**options).text

    parsed = parse(text)
    assert not [t for t in parsed.tables if t.heading.startswith("groups ")]
    assert any(t.heading == "series" for t in parsed.tables)
    assert parsed.end == "rows=0"
    _same(_rest("json", **options).json(), text)


# ----------------------------------------------------------------------------------------------------------------
# the warnings of the JSON are in the header
# ----------------------------------------------------------------------------------------------------------------


def test_every_warning_of_the_json_is_a_line_of_the_header_with_its_message() -> None:
    """`gaps-allowed`, `incomplete-groups`, `extreme-flagged` and `ties-not-shown`: the code and the text, whole."""
    options = {"aggregate": "mean,min,max", "by": "year", "max_missing": 30}
    document = _rest("json", **options).json()
    parsed = parse(_rest(**options).text)

    told = dict(parsed.warnings())
    for warning in document["metadata"]["warnings"]:
        assert warning["message"] in told[warning["code"]], warning["code"]
    assert {"gaps-allowed", "extreme-flagged"} <= set(told)


def test_the_ties_of_first_are_told_in_the_text() -> None:
    """`first` keeps exactly N: the warning that says how many more tie is in the header."""
    options = {"aggregate": "max", "by": "year,month", "sort": "-max", "first": 1}
    document = _rest("json", **options).json()
    codes = {w["code"] for w in document["metadata"]["warnings"]}
    text = _rest(**options).text

    assert ("ties-not-shown" in codes) == ("warning ties-not-shown: " in text)
    _same(document, text)


# ----------------------------------------------------------------------------------------------------------------
# hostile text of a provider
# ----------------------------------------------------------------------------------------------------------------

_HOSTILE = [
    "Hamburg, Fuhlsbüttel",
    'Say "hi"',
    "line1\nline2",
    "# end rows=0",
    "## groups x",
    "\u2028x",
    "01975,evil",
    "",
]


@pytest.mark.parametrize("name", _HOSTILE)
def test_the_name_of_a_station_is_the_text_it_is(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """A name with a comma, a quote or a line break is a JSON string, and adds no line to the answer."""
    stations = DwdObservationRequest._all  # noqa: SLF001
    monkeypatch.setattr(
        DwdObservationRequest,
        "_all",
        lambda self: stations(self).with_columns(
            pl.when(pl.col("station_id") == "00002").then(pl.lit(name)).otherwise(pl.col("name")).alias("name")
        ),
    )
    options = {"aggregate": "count", "by": "year", "max_missing": 30}

    text = _rest(**options).text
    document = _rest("json", **options).json()

    parsed = parse(text)
    # the lines that begin a structure are the first, the header, the headings, the attributes and the end
    assert len([line for line in text.split("\n") if line.startswith("#")]) == (
        1 + len(parsed.header) + sum(1 + len(t.attributes) for t in parsed.tables) + 1
    )
    assert text.splitlines() == text.split("\n")[:-1]
    read = _same(document, text)
    assert {s["station_id"]: s["name"] for s in read["series"]}["00002"] == name


# ----------------------------------------------------------------------------------------------------------------
# the command line and Python
# ----------------------------------------------------------------------------------------------------------------


def _cli_args(*args: str) -> list[str]:
    return [
        "statistics",
        "--provider=dwd",
        "--network=observation",
        f"--parameters={TMIN}",
        "--timestamp=2018/2020",
        "--all",
        *args,
    ]


def test_the_command_line_writes_the_text_the_rest_api_sends() -> None:
    """`--format compact` is the bytes of the route, its own newline the last."""
    options = {"aggregate": "mean,max", "by": "year", "sort": "-mean", "first": 2, "max_missing": 30}
    run = CliRunner().invoke(
        cli,
        _cli_args(
            "--aggregate=mean,max", "--by=year", "--sort=-mean", "--first=2", "--max-missing=30", "--format=compact"
        ),
    )

    assert run.exit_code == 0, run.output
    assert run.stdout == _rest(**options).text
    assert run.stdout.endswith("\n")
    assert not run.stdout.endswith("\n\n")


def test_python_has_the_text_too() -> None:
    """`StatisticsResult.to_compact()` is the text of the route for the same request, its warnings those recorded."""
    request = DwdObservationRequest(
        parameters=[TMIN],
        start=dt.datetime(2018, 1, 1, tzinfo=dt.UTC),
        end=dt.datetime(2020, 12, 31, 23, 59, 59, 999999, tzinfo=dt.UTC),
    ).all()
    begin_response()
    result = request.values().statistics("mean,max", by="year", max_missing=30)

    text = result.to_compact()

    rest = _rest(aggregate="mean,max", by="year", max_missing=30).text
    drop = lambda t: [line for line in t.split("\n") if not line.startswith("# retrieved")]  # noqa: E731
    assert drop(text) == drop(rest)
    assert statistics(parse(text))["series"] == _shortened(json.loads(json.dumps(result.to_dict()["series"])))


# ----------------------------------------------------------------------------------------------------------------
# the tool
# ----------------------------------------------------------------------------------------------------------------


def _tool(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    selection = {k: v for k, v in _BASE.items() if k != "all"}

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool(
                "statistics", {**selection, "stations": "00001,00002,00003", **arguments}, raise_on_error=False
            )

    return asyncio.run(call())


def test_the_tool_answers_the_text_where_a_call_gives_no_format() -> None:
    """The structured content is `{"result": text}`, and the text is the groups of the JSON; `format=json` the JSON."""
    options = {"aggregate": "count,mean", "by": "year", "max_missing": 30}

    result = _tool(options)

    assert not result.is_error, result.content
    text = result.structured_content["result"]
    assert isinstance(text, str)
    assert text.startswith("# wetterdienst-compact/1 statistics\n")
    assert result.content[0].text == text
    document = _rest("json", **options, all=None, stations="00001,00002,00003").json()
    assert statistics(parse(text))["series"] == _shortened(document["series"])
    as_json = _tool({**options, "format": "json"})
    answer = as_json.structured_content
    assert (answer.get("result", answer))["series"] == document["series"]


def test_the_tool_schema_says_the_default_and_offers_the_format() -> None:
    """The input schema lists `compact` among the formats, as the default; the description says it first."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def tools() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(tools())["statistics"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["default"] == "compact"
    assert "compact" in schema["enum"]
    assert "Compact text (in the JSON the groups are `series[].groups`)" in tool.description


# ----------------------------------------------------------------------------------------------------------------
# the budget: cut after whole groups, with room for the note (GH-4022, GH-4525)
# ----------------------------------------------------------------------------------------------------------------

_MEDIUM = {"aggregate": "count,mean", "by": "year,month"}


def _size(text: str) -> int:
    return structured_size(COMPACT_MEDIA_TYPE, text, {})


def _groups_of(text: str) -> list[tuple[str, dict[str, Any]]]:
    return [(s["station_id"], g) for s in statistics(parse(text))["series"] for g in s["groups"]]


def test_a_cut_text_is_whole_groups_in_the_order_of_the_answer_with_its_note_in_the_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first groups that fit, as the JSON keeps them; the note and the counts are in the header."""
    serve(monkeypatch, count=6)
    whole = _rest("json", **_MEDIUM).json()
    budget = 6_000
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", budget)

    response = _tool_rest(**_MEDIUM)

    assert response.status_code == 200, response.text
    text = response.text
    assert _size(text) <= budget
    read = statistics(parse(text))
    kept = [(s["station_id"], g) for s in read["series"] for g in s["groups"]]
    everything = [(s["station_id"], g) for s in whole["series"] for g in s["groups"]]
    assert 0 < len(kept) < len(everything)
    assert kept == everything[: len(kept)]
    notes = dict(read["warnings"])
    assert f"the first {len(kept):,} of {len(everything):,} groups" in notes["answer-truncated"]
    assert "the `search_totals` line" in notes["answer-truncated"]
    assert "metadata.search" not in notes["answer-truncated"]
    totals = read["search"]["totals"]
    assert totals["groups_returned"] == len(kept) == read["rows"]
    assert totals["groups"] == len(everything)


def test_the_series_a_cut_leaves_with_no_group_are_not_listed_and_the_totals_count_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A station none of whose groups fit is no table row; the totals are those of every series searched."""
    serve(monkeypatch, count=6)
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 5_000)

    text = _tool_rest(**_MEDIUM).text

    read = statistics(parse(text))
    assert 0 < len(read["series"]) < 6
    assert all(s["groups"] for s in read["series"])
    assert read["search"]["totals"]["series"] == 6


def test_a_text_that_fits_is_unchanged_and_has_no_note(monkeypatch: pytest.MonkeyPatch) -> None:
    """A small answer is the text of the route as it is, with the warnings the JSON has and no more."""
    serve(monkeypatch, count=3)
    options = {"aggregate": "count", "by": "year", "max_missing": 30}

    as_tool = _tool_rest(**options).text
    as_rest = _rest(**options).text

    assert as_tool == as_rest
    assert "answer-truncated" not in as_tool


def test_a_longer_answer_that_is_cut_keeps_what_a_shorter_whole_one_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    """GH-4525 for the text: across the edge of what fits whole, asking for more groups never returns fewer.

    The budget is fixed and `max_rows` asks for one group more each time. The answer that only just fits has no note,
    so it is whole only if it would also fit with the note of a cut one: otherwise the next, longer answer, cut with
    its note, keeps fewer groups than the last whole one returned.
    """
    serve(monkeypatch, count=6)
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 7_000)

    def read(rows: int) -> tuple[int, str]:
        text = _tool_rest(**_MEDIUM, max_rows=rows).text
        assert _size(text) <= 7_000, rows
        return len(_groups_of(text)), text

    # the edge: the most groups a whole answer holds in the budget, found by halving, then swept across
    low, high = 1, 216
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if read(middle)[0] == middle else (low, middle - 1)
    edge = low
    assert 20 < edge < 200, edge
    asked = range(edge - 8, edge + 9)
    kept = [read(rows)[0] for rows in asked]
    assert kept == sorted(kept), kept
    whole = [rows for rows, count in zip(asked, kept, strict=True) if count == rows]
    cut = [rows for rows, count in zip(asked, kept, strict=True) if count < rows]
    assert whole
    assert cut
    assert max(whole) < min(cut)
    # the first cut answer keeps as many as the last whole one
    assert kept[list(asked).index(min(cut))] >= max(whole)


@pytest.mark.parametrize("slack", [0, 40, 200, 2_000])
def test_an_answer_is_whole_only_with_room_for_the_note_of_a_cut_of_it(
    monkeypatch: pytest.MonkeyPatch, slack: int
) -> None:
    """The room of the JSON test, read in the text: the note is said, or the whole answer fits with room to spare."""
    serve(monkeypatch, count=6)
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 100_000_000)
    whole = _tool_rest(**_MEDIUM).text
    size, total = _size(whole), len(_groups_of(whole))
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", size + slack)

    text = _tool_rest(**_MEDIUM).text

    note = dict(statistics(parse(text))["warnings"]).get("answer-truncated")
    assert (note is not None) == (slack < 2_000)
    if note is not None:
        assert f"of {total:,} groups" in note
        assert len(_groups_of(text)) < total


def test_over_the_series_cap_the_note_names_the_totals_of_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """More than 20 series with a group: the tool lists 20 and says so, naming the line that covers all."""
    serve(monkeypatch, count=24)

    text = _tool_rest(aggregate="count", by="year", max_missing=30).text

    read = statistics(parse(text))
    note = dict(read["warnings"])["answer-truncated"]
    assert len(read["series"]) == 20
    assert "The `search_totals` line covers all of them" in note
    assert read["search"]["totals"]["series"] == 24


def test_the_text_of_a_tool_is_half_the_json_or_less(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the default buys: the same groups in half the characters or less (a request with many groups)."""
    serve(monkeypatch, count=6)
    options = {"aggregate": "count,mean,max", "by": "year,month", "max_missing": 31}
    as_json = _tool_rest(**options, format="json")
    as_text = _tool_rest(**options)

    assert len(as_text.text) < 0.5 * len(as_json.text)


def test_a_station_without_a_reading_is_a_series_with_no_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """A network that serves a station with every reading missing: its series is a row of `series` with no group."""
    serve_custom(
        monkeypatch,
        {"00001": daily(dt.date(2019, 1, 1), [1.0, 2.0, 3.0]), "00002": {at(2019, 1, 1): None}},
    )

    text = _rest(aggregate="count", by="month", parameters="daily/climate_summary/temperature_air_mean_2m").text

    document = _rest("json", aggregate="count", by="month", parameters="daily/climate_summary/temperature_air_mean_2m")
    _same(document.json(), text)
