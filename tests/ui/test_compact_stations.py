# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `stations` over REST, the command line, Python and MCP (GH-4513).

The getters are stood in for with listings of the shape the core hands out (`tests/ui/test_mcp_budget.py`), so nothing
reaches the network. The text each surface makes is held to the JSON the REST API answers for the same request,
through `tests/compact_reader.py` (which shares no code with the writer), and to the text of the other surfaces; over
MCP the tool answers it when a call gives no `format`, cut after whole stations to the budget.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from click.testing import CliRunner

from tests.compact_reader import parse, station_differences, stations
from tests.ui.test_mcp_budget import (
    _A_RANK,
    _STATIONS,
    _client_sees,
    _compact,
    _received,
    _rest_client,
    _stations_by_rank,
    _stations_of,
    _stub_stations,
    _tool_client,
)
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import ExportRefusedError, UnknownFormatError
from wetterdienst.io.export import ExportMixin
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.model.result import StationsResult
from wetterdienst.ui import budget, restapi
from wetterdienst.ui import cli as cli_module
from wetterdienst.ui.budget import ANSWER_BUDGET

if TYPE_CHECKING:
    from wetterdienst.model.result import StationsResult as Result

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: a call that gives no `format`, which the tool answers in the compact text: the budget tests' `_STATIONS` names json
_NO_FORMAT = {key: value for key, value in _STATIONS.items() if key != "format"}

_NOW = "2026-12-03T09:44:00+00:00"


@pytest.fixture(autouse=True)
def _time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have every answer retrieved at one time, so that the texts of two surfaces can be compared."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _listing(count: int = 5) -> Result:
    """Give `count` stations of one dataset with their start and end, as an `all` selects them."""
    base = _stations_of(count, with_umlaut=True)
    return StationsResult(
        request=base.request,
        df=base.df.with_columns(
            start_timestamp=pl.col("start_timestamp").dt.offset_by("1d"),
            wmo_id=pl.when(pl.col("station_id") == "00001").then(pl.lit("10147")).otherwise(pl.lit(None, pl.String)),
        ),
        _df_all=base._df_all,  # noqa: SLF001
        _stations_filter=base._stations_filter,  # noqa: SLF001
    )


_STATES = ("Baden-Württemberg", "Bayern", "Niedersachsen", "Nordrhein-Westfalen", "Sachsen-Anhalt", "Thüringen")


def _wide_request() -> Any:  # noqa: ANN401
    """Give a request that asked for whole datasets: the JSON lists every parameter of them, and so does the text."""
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    return DwdObservationRequest(
        parameters=[("daily", "climate_summary"), ("hourly", "temperature_air"), ("hourly", "wind")]
    )


def _realistic(count: int, *, by: str = "all", rank: int | None = None, wide: bool = False) -> Result:
    """Give `count` stations with rows as long as a real list's: a place's name, its state, its dates and a WMO number.

    `by` is how they were selected: `rank` and `distance` list them nearest first, each with its distance in km.
    """
    base = _stations_of(count)
    ids = pl.Series("station_id", [f"{i:05d}" for i in range(count)])
    frame = base.df.with_columns(
        ids,
        name=pl.Series([f"Burg-Hohenstein (Flugplatz) {i}" for i in range(count)]),
        region=pl.Series([_STATES[i % len(_STATES)] for i in range(count)]),
        latitude=pl.Series([47.0 + i * 0.0137 for i in range(count)]),
        longitude=pl.Series([6.0 + i * 0.0211 for i in range(count)]),
        elevation=pl.Series([float(i % 900) for i in range(count)]),
        wmo_id=pl.Series([f"{10000 + i}" if i % 7 == 0 else None for i in range(count)], dtype=pl.String),
    )
    if by != "all":
        frame = frame.with_columns(distance=pl.Series([0.4 + i * 1.5 for i in range(count)]))
    result = StationsResult(
        request=_wide_request() if wide else base.request,
        df=frame,
        _df_all=frame,
        _stations_filter=base._stations_filter,  # noqa: SLF001
    )
    if by == "rank":
        return _stations_by_rank_of(result, rank or count)
    if by == "distance":
        return _stations_by_distance_of(result)
    return result


def _stations_by_rank_of(result: Result, rank: int) -> Result:
    from dataclasses import replace  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415

    return replace(result, _stations_filter=StationsFilter.BY_RANK, _rank=rank)


def _stations_by_distance_of(result: Result) -> Result:
    from dataclasses import replace  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415

    return replace(result, _stations_filter=StationsFilter.BY_DISTANCE, _rank=None)


def _parameters_of(result: Result) -> list[str]:
    """Give the parameters a result's request resolved as the JSON's `request.parameters` writes them."""
    return [f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}" for p in result.parameters]


def _size_of_the_text(response: Any) -> int:  # noqa: ANN401
    """Count the characters a client receives of a tool's compact answer: `{"result": text}`, as FastMCP sends it."""
    return len(json.dumps({"result": response.text}, separators=(",", ":"), ensure_ascii=False))


def _get(**params: Any) -> Any:  # noqa: ANN401
    return _rest_client().get("/api/stations", params={**_STATIONS, **params})


def _cli(monkeypatch: pytest.MonkeyPatch, result: Any, *args: str) -> Any:  # noqa: ANN401
    monkeypatch.setattr(cli_module, "get_stations", lambda **_kwargs: result)
    return CliRunner().invoke(
        cli_module.cli,
        ["stations", "--provider=dwd", "--network=observation", "--parameters=daily/climate_summary", *args],
    )


def _held_to_json(text: str, **params: Any) -> dict[str, Any]:  # noqa: ANN401
    """Read the text and hold every field of it to the JSON answer of the same request."""
    answer = _get(format="json", **params).json()
    parsed = parse(text)
    read = stations(parsed)
    assert station_differences(read, answer["stations"]) == []
    metadata = answer["metadata"]
    assert read["selection"] == {
        "filter": metadata["request"]["stations"]["filter"],
        "matched": metadata["counts"]["stations_matched"],
    }
    assert read["parameters"] == metadata["request"]["parameters"]
    provider = metadata["provider"]
    assert (
        parsed.get("provider")
        == f"{provider['name_english']} ({metadata['request']['provider']}/{metadata['request']['network']})"
    )
    assert parsed.get("license") == f"{provider['license']['spdx_id']} {provider['license']['url']}"
    assert parsed.get("attribution") == provider["attribution"]
    assert parsed.get("source") == provider["url"]
    assert parsed.get("processing") == metadata["processing_note"]
    assert parsed.get("retrieved") == "2026-12-03T09:44Z"
    producer = metadata["producer"]
    assert parsed.get("producer") == f"{producer['name']} {producer['version']}, doi {producer['doi']}"
    assert parsed.end == f"rows={metadata['counts']['rows']}"
    return answer


# --- the REST route -----------------------------------------------------------------------------------------------


def test_the_rest_route_answers_one_body_in_its_own_media_type_with_the_headers_of_the_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The text is not streamed: one body with its length, the licence and the credit line in the headers too."""
    _stub_stations(monkeypatch, _listing())

    response = _get(format="compact")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert "transfer-encoding" not in response.headers
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["x-wetterdienst-license"] == "CC-BY-4.0"
    assert response.headers["x-wetterdienst-rows"] == "5"
    assert response.text.startswith("# wetterdienst-compact/1 stations\n")
    assert response.text.endswith("# end rows=5\n")
    assert response.content.decode("utf-8") == response.text


def test_the_text_holds_every_field_of_the_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each station, with its start, its WMO number and the selection of the block: all of the JSON."""
    _stub_stations(monkeypatch, _listing())

    text = _get(format="compact").text

    answer = _held_to_json(text)
    parsed = parse(text)
    assert [t.heading for t in parsed.tables] == ["stations"]
    assert parsed.get("selection") == "all matched=5"
    assert len(answer["stations"]) == 5
    table = parsed.table("stations")
    assert dict(table.attributes)["resolution"] == "daily"
    assert dict(table.attributes)["dataset"] == "climate_summary"
    assert table.columns[:4] == ["station_id", "name", "latitude", "longitude"]
    assert "wmo_id" in table.columns


def test_a_search_by_place_has_the_distance_of_each_station(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nearest three of the listing, each with its distance in km, and how many matched."""
    _stub_stations(monkeypatch, _stations_by_rank(9, 3, with_umlaut=True))

    text = _get(format="compact", all="false", latitude=52.52, longitude=13.4, rank=3).text

    _held_to_json(text, all="false", latitude=52.52, longitude=13.4, rank=3)
    parsed = parse(text)
    assert parsed.table("stations").columns[-1] == "distance_km"
    assert parsed.get("selection") == "by_rank matched=9"
    assert parsed.end == "rows=3"
    assert len(parsed.table("stations").rows) == 3


def test_rest_keeps_json_as_its_default_and_the_streams_as_they_were(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the tool changed its default; csv and ndjson are streamed by REST as before, compact is one body."""
    _stub_stations(monkeypatch, _listing())

    assert _get().headers["content-type"].startswith("application/json")
    assert _get().json()["stations"]
    # a stream has no length to tell, one body has
    assert "content-length" not in _get(format="ndjson").headers
    assert "content-length" not in _get(format="csv").headers
    assert "content-length" in _get(format="compact").headers


def test_a_chart_is_still_a_403_unless_the_server_draws_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """`compact` is no chart: the setting that gates the chart formats gates nothing of it."""
    _stub_stations(monkeypatch, _listing())
    monkeypatch.setenv("WD_RESTAPI_PLOTTING", "false")

    assert _get(format="png").status_code == 403
    assert _get(format="html").json()["type"] == "urn:wetterdienst:problem:charts-disabled"
    assert _get(format="compact").status_code == 200
    assert _get(format="json").status_code == 200


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """The route lists `compact` among its formats and declares its media type; the JSON stays as it was."""
    operation = restapi.app.openapi()["paths"]["/api/v1/stations"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == [
        "json",
        "geojson",
        "csv",
        "ndjson",
        "compact",
        "html",
        "png",
        "jpg",
        "svg",
        "pdf",
    ]
    assert "`compact`" in parameters["format"]["schema"]["description"]
    content = operation["responses"]["200"]["content"]
    assert content[COMPACT_MEDIA_TYPE]["schema"] == {"type": "string"}
    assert content[COMPACT_MEDIA_TYPE]["example"].startswith("# wetterdienst-compact/1 stations\n")
    assert "application/json" in content
    assert "application/x-ndjson" in content


def test_the_rows_limit_holds_a_compact_listing_as_it_holds_the_other_one_body_formats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The text is one body: it is held to `rows`, where csv and ndjson are streamed up to the larger limit."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "3")
    _stub_stations(monkeypatch, _listing(5))

    assert _get(format="compact").status_code == 400
    assert _get(format="json").status_code == 400
    assert _get(format="csv").status_code == 200


# --- the command line and Python ----------------------------------------------------------------------------------


def test_rest_cli_and_python_write_the_same_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The three surfaces render through one function: the same bytes for the same request, with or without metadata."""
    result = _listing()
    _stub_stations(monkeypatch, result)

    for with_metadata in (False, True):
        rest = _get(format="compact", with_metadata=str(with_metadata).lower()).text
        args = ["--all", "--format=compact", *(["--with-metadata"] if with_metadata else [])]
        command = _cli(monkeypatch, result, *args)
        assert command.exit_code == 0, command.output
        assert command.stdout == rest
        assert result.to_compact(with_metadata=with_metadata) == rest
        assert result.to_format("COMPACT", with_metadata=with_metadata) == rest


def test_with_metadata_adds_the_parameters_as_a_table_and_nothing_of_the_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    """The units of a listing's parameters are a table; the legend of the flags has no reading to explain."""
    result = _listing()
    _stub_stations(monkeypatch, result)

    text = _get(format="compact", with_metadata="true").text

    parsed = parse(text)
    assert [t.heading for t in parsed.tables] == ["stations", "parameters"]
    assert "quality_flags" not in text
    assert stations(parsed)["rows"] == 5


def test_the_cli_lists_the_text_in_its_help_and_keeps_json_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--format` offers `compact` beside ndjson; json stays the default; a format that is none is refused."""
    helped = CliRunner().invoke(cli_module.cli, ["stations", "--help"]).output
    assert "compact" in helped
    assert "ndjson" in helped
    result = _listing()
    assert json.loads(_cli(monkeypatch, result, "--all").stdout)["stations"]
    refused = _cli(monkeypatch, result, "--all", "--format=yaml")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_an_empty_listing_is_a_header_and_the_end_line_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """No station is an answer, exit 0: the text has no table, and says nothing matched."""
    empty = _listing()
    empty = StationsResult(
        request=empty.request,
        df=empty.df.head(0),
        _df_all=empty._df_all,  # noqa: SLF001
        _stations_filter=empty._stations_filter,  # noqa: SLF001
    )
    _stub_stations(monkeypatch, empty)

    rest = _get(format="compact").text
    command = _cli(monkeypatch, empty, "--all", "--format=compact")

    assert command.exit_code == 0, command.output
    assert command.stdout == rest
    parsed = parse(rest)
    assert parsed.tables == []
    assert parsed.end == "rows=0"
    assert parsed.get("selection") == "all matched=0"


def test_a_result_with_no_provider_to_describe_refuses_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The registry says which provider and network the data is from: without it the header would not say whose."""
    monkeypatch.setattr(Wetterdienst, "_network_of", classmethod(lambda _cls, _request_class: ""))

    with pytest.raises(ExportRefusedError, match="registry of Wetterdienst names"):
        _listing().to_compact()


def test_a_result_of_another_kind_still_refuses_the_text() -> None:
    """The results that have no compact text refuse it as they refuse any format they do not render."""
    with pytest.raises(UnknownFormatError, match="compact"):
        ExportMixin(df=pl.DataFrame({"a": [1]})).to_format("compact")
    assert not StationsResult._FORMATS_NOT_RENDERED  # noqa: SLF001


# --- MCP ----------------------------------------------------------------------------------------------------------


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked_with_the_body_twice_and_no_sentence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The default of the tool is the text (GH-4513): the content and the structured content; `format=json` is JSON."""
    _stub_stations(monkeypatch, _listing())

    default = _client_sees("stations", _NO_FORMAT)
    text = _client_sees("stations", {**_STATIONS, "format": "compact"})
    as_json = _client_sees("stations", {**_STATIONS, "format": "json"})
    as_csv = _client_sees("stations", {**_STATIONS, "format": "csv"})

    assert not default.is_error, default.content
    assert not as_json.is_error, as_json.content
    assert default.content[0].text == default.structured_content["result"]
    assert default.structured_content == text.structured_content
    assert default.structured_content["result"] == _get(format="compact").text
    assert "The answer is" not in default.structured_content["result"]
    # the JSON is what it was: the answer in `result` of the structured content, and the object as the text content
    assert list(as_json.structured_content) == ["result"]
    answer = as_json.structured_content["result"]
    assert answer["metadata"]["counts"]["stations"] == 5
    assert json.loads(as_json.content[0].text) == {"result": answer}
    assert list(as_csv.structured_content) == ["result"]
    assert as_csv.structured_content["result"].startswith("The answer is text/csv")
    # what the text says is what the JSON says
    assert station_differences(stations(parse(default.structured_content["result"])), answer["stations"]) == []


def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart() -> None:
    """The format is an enum of the data formats with the default and a short description."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import INSTRUCTIONS, build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {t.name: t for t in await client.list_tools()}

    tools = asyncio.run(listed())
    schema = tools["stations"].input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "geojson", "csv", "ndjson", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    description = tools["stations"].description or ""
    assert "Answers compact text by default (format=json for the JSON)" in description
    assert "a row for each station and dataset" in description
    assert "A `# column: value` line under the heading" in description
    assert "is a value every listed station has, not a filter" in description
    assert "`# parameters: hourly/small: a, b` lines give the names for `values` (`hourly/small/a`)" in " ".join(
        description.split()
    )
    flat = " ".join(INSTRUCTIONS.split())
    assert (
        '`values`, `stations`, `interpolate`, `summarize` answer `compact` by default (format="json" for JSON)' in flat
    )
    # the REST route keeps its default
    rest = {p["name"]: p for p in restapi.app.openapi()["paths"]["/api/v1/stations"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"
    assert all(
        tools[name].input_schema["properties"]["format"]["default"] == "compact"
        for name in ("values", "stations", "interpolate", "summarize", "providers")
    )


def test_the_tool_request_is_the_only_one_whose_default_is_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """A call that gives no `format` is answered in the tool's default only by the tool's own request."""
    _stub_stations(monkeypatch, _listing())

    assert _tool_client().get("/api/stations", params=_NO_FORMAT).headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert (
        _tool_client()
        .get("/api/stations", params={**_STATIONS, "format": "json"})
        .headers["content-type"]
        .startswith("application/json")
    )
    assert _get().headers["content-type"].startswith("application/json")


# --- the budget -------------------------------------------------------------------------------------------------------


def _stations_of_the_text(result: Any) -> tuple[dict[str, Any], str]:  # noqa: ANN401
    """Give the stations of the text a client received, and the text."""
    assert not result.is_error, result.content
    text = result.structured_content["result"]
    return stations(parse(text)), text


def test_a_listing_over_the_budget_is_cut_after_whole_stations_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """A thousand stations: the first that fit, every row whole, the note a header line, `matched` all of them."""
    _stub_stations(monkeypatch, _realistic(1000))

    result = _client_sees("stations", _NO_FORMAT)

    read, text = _stations_of_the_text(result)
    assert ANSWER_BUDGET - 400 < _received(result) <= ANSWER_BUDGET
    kept = len(read["stations"])
    assert 0 < kept < 1000
    # the first stations of the list, whole rows: the table ends where the budget did, with its end line
    assert [s["station_id"] for s in read["stations"]] == [f"{i:05d}" for i in range(kept)]
    parsed = parse(text)
    assert parsed.end == f"rows={kept}"
    assert read["selection"] == {"filter": "all", "matched": 1000}
    notes = [value for code, value in parsed.warnings() if code == "answer-truncated"]
    assert len(notes) == 1
    assert f"the first {kept:,} of 1,000 stations are returned" in notes[0]
    assert "csv" not in notes[0]
    assert text.endswith(f"\n# end rows={kept}\n")


def test_the_parameters_of_a_wide_request_are_whole_in_a_cut_answer_and_cost_stations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lines count toward the 40,000 characters, so the answer keeps fewer stations; none of them is cut."""
    kept, lengths = {}, {}
    for wide in (False, True):
        _stub_stations(monkeypatch, _realistic(1000, wide=wide))
        result = _client_sees("stations", _NO_FORMAT)
        read, text = _stations_of_the_text(result)
        assert _received(result) <= ANSWER_BUDGET
        assert read["parameters"] == _parameters_of(_realistic(1, wide=wide))
        assert "answer-truncated" in text
        kept[wide] = len(read["stations"])
        lengths[wide] = sum(len(line) + 1 for line in text.split("\n") if line.startswith("# parameters: "))
    assert lengths[True] > 3 * lengths[False]
    assert kept[True] < kept[False]


def test_the_text_keeps_more_than_twice_the_stations_of_the_json_in_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the format is for: the same budget holds more of the list."""
    _stub_stations(monkeypatch, _realistic(1000))

    compact_kept = len(_stations_of_the_text(_client_sees("stations", _NO_FORMAT))[0]["stations"])
    json_kept = len(_client_sees("stations", {**_STATIONS, "format": "json"}).structured_content["result"]["stations"])

    assert compact_kept > 2 * json_kept


def test_a_listing_within_the_budget_is_left_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing that fits, with room for a note, is answered whole with no warning."""
    _stub_stations(monkeypatch, _realistic(40))

    read, text = _stations_of_the_text(_client_sees("stations", _NO_FORMAT))

    assert len(read["stations"]) == 40
    assert "answer-truncated" not in text
    assert parse(text).get("warnings") == "none"


@pytest.mark.parametrize("wide", [False, True])
def test_a_rank_keeps_at_least_the_stations_of_a_smaller_one_whole_or_cut(
    monkeypatch: pytest.MonkeyPatch, *, wide: bool
) -> None:
    """GH-4525 for the text: an answer is whole only if it would also fit with the note of a cut of it.

    The ranks swept cross the edge of what fits whole; a larger rank never returns fewer stations, and the sweep has a
    whole answer followed by a cut one, which is the pair the note's room is for. The rows of the answer are of a real
    list's length, so the edge is a few hundred stations in. With `wide` the request asked for whole datasets: the
    `parameters` lines are long, count toward the budget, and are whole in every answer, cut or not.
    """
    probe = _tool_client().get
    kept, sizes = [], []
    # where the whole answer stops fitting is found from the size of the whole text of `n` stations, then swept across
    low, high = 1, 700
    while low < high:
        middle = (low + high + 1) // 2
        text = _realistic(middle, by="rank", rank=middle, wide=wide).to_compact()
        if len(json.dumps({"result": text}, separators=(",", ":"), ensure_ascii=False)) <= ANSWER_BUDGET:
            low = middle
        else:
            high = middle - 1
    edge = low
    assert 150 < edge < 600, edge
    ranks = range(edge - 12, edge + 12)
    for rank in ranks:
        monkeypatch.setattr(
            restapi, "get_stations", lambda rank=rank, **_kwargs: _realistic(700, by="rank", rank=rank, wide=wide)
        )
        response = probe("/api/stations", params={**_A_RANK, "rank": rank, "format": "compact"})
        assert response.status_code == 200, response.text
        sizes.append(_size_of_the_text(response))
        read = stations(parse(response.text))
        kept.append(len(read["stations"]))
        # the parameters are those the request resolved, every one, cut or not
        assert read["parameters"] == _parameters_of(_realistic(1, wide=wide)), rank
    assert max(sizes) <= ANSWER_BUDGET, sizes
    assert kept == sorted(kept), kept
    whole = [rank for rank, count in zip(ranks, kept, strict=True) if count == rank]
    cut = [rank for rank, count in zip(ranks, kept, strict=True) if count < rank]
    # the edge of what is whole is in the sweep: some ranks are whole and the ones after them are cut
    assert whole
    assert cut
    assert max(whole) < min(cut)
    # the first cut answer keeps as many as the last whole one
    assert kept[list(ranks).index(min(cut))] >= max(whole)


def test_a_distance_is_cut_to_the_nearest_stations_in_the_text_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """A distance of hundreds of stations keeps the nearest that fit, nearest first, and says how many lie within it."""
    _stub_stations(monkeypatch, _realistic(900, by="distance"))
    params = {k: v for k, v in _NO_FORMAT.items() if k != "all"} | {
        "latitude": 52.52,
        "longitude": 13.4,
        "distance": 500,
    }

    result = _client_sees("stations", params)

    read, text = _stations_of_the_text(result)
    kept = len(read["stations"])
    assert 0 < kept < 900
    assert [s["distance"] for s in read["stations"]] == sorted(s["distance"] for s in read["stations"])
    assert read["selection"] == {"filter": "by_distance", "matched": 900}
    assert "lie within 500 km of the point" in text
    assert _received(result) <= ANSWER_BUDGET


def test_a_station_of_two_datasets_is_one_station_of_the_cut_and_both_its_rows_stay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cut counts stations, not rows: a station of two datasets is kept with both rows or left out with both."""
    base = _realistic(600)
    other = base.df.with_columns(dataset=pl.lit("precipitation_more"))
    both = StationsResult(
        request=base.request,
        df=pl.concat([base.df, other]).sort("station_id", "dataset"),
        _df_all=base._df_all,  # noqa: SLF001
        _stations_filter=base._stations_filter,  # noqa: SLF001
    )
    _stub_stations(monkeypatch, both)

    read, _ = _stations_of_the_text(_client_sees("stations", _NO_FORMAT))

    ids = [s["station_id"] for s in read["stations"]]
    assert 0 < len(ids) < 1200
    assert len(ids) % 2 == 0
    assert all(ids.count(i) == 2 for i in set(ids))
    assert read["selection"] == {"filter": "all", "matched": 600}


def test_the_note_of_a_compact_answer_does_not_offer_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    """A text is smaller than a csv (a station's row is about the size of a csv row); nothing tells to use one."""
    _stub_stations(monkeypatch, _realistic(1000))

    text = _client_sees("stations", _NO_FORMAT).structured_content["result"]

    assert "csv" not in text.split("\n\n", 1)[0].lower()
    request = type("R", (), {"format": "compact"})()
    assert "csv" not in budget._narrowing(request)  # noqa: SLF001


def test_a_name_is_never_cut_and_a_block_over_the_budget_is_left_out_in_the_text_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One station is left as it is; only a `with_metadata` block that is over the budget on its own is left out."""
    _stub_stations(monkeypatch, _stations_of(1))

    read, text = _stations_of_the_text(_client_sees("stations", {**_NO_FORMAT, "with_metadata": True}))

    assert len(read["stations"]) == 1
    assert parse(text).table("parameters")
    assert _compact(json.dumps({"result": text})) <= ANSWER_BUDGET
