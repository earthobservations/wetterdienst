# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `interpolate` and `summarize` over REST, the command line, Python and MCP (GH-4513).

The getters are stood in for with estimates of the shape the core hands out (`tests/ui/test_mcp_budget_estimates.py`),
so nothing reaches the network. The text each surface makes is held to the JSON the REST API answers for the same
request, through `tests/compact_reader.py` (which shares no code with the writer), and to the text of the other
surfaces; over MCP the tools answer it when a call gives no `format`, cut after whole timestamps to the budget.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from click.testing import CliRunner

from tests.compact_reader import estimate, estimate_differences, parse
from tests.ui.test_mcp_budget import _client_sees, _received, _rest_client, _tool_client
from tests.ui.test_mcp_budget_estimates import _ESTIMATE, _START, _estimate_of, _stub
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui import cli as cli_module
from wetterdienst.ui import restapi
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.util.response_warnings import (
    NO_STATION_WITHIN_DISTANCE,
    POINT_NOT_SURROUNDED,
    record_response_warning,
)

if TYPE_CHECKING:
    from wetterdienst.model.result import InterpolatedValuesResult, SummarizedValuesResult

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

TOOLS = ["interpolate", "summarize"]
_NOW = "2026-12-03T09:44:00+00:00"
_TEMPERATURE = "daily/climate_summary/temperature_air_mean_2m"
_SECOND = {"station_id": "04411", "name": "Schmücke", "latitude": 50.65, "longitude": 10.77, "elevation": 937.0}


@pytest.fixture(autouse=True)
def _time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have every answer retrieved at one time, so that the texts of two surfaces can be compared."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _varied(
    tool: str, days: int = 6, *, elevation: float | None = None
) -> InterpolatedValuesResult | SummarizedValuesResult:
    """Give an estimate whose stations change from day to day, from two stations that stand at other distances."""
    result = replace(_estimate_of(tool, days), elevation=elevation)
    stations = result.stations.df
    second = stations.with_columns(
        [pl.lit(value).alias(key) for key, value in _SECOND.items()]
        + [
            pl.lit(21.5).alias("distance"),
            pl.lit(None if elevation is None else -709.0, dtype=pl.Float64).alias("elevation_difference"),
        ]
    )
    stations = pl.concat([stations, second])
    if elevation is not None:
        stations = stations.with_columns(
            pl.when(pl.col("station_id") == "01048")
            .then(pl.lit(-1272.0))
            .otherwise(pl.col("elevation_difference"))
            .alias("elevation_difference")
        )
    stamp = pl.col("timestamp")
    other = (stamp >= _START + dt.timedelta(days=2)) & (stamp < _START + dt.timedelta(days=4))
    if tool == "interpolate":
        df = result.df.with_columns(
            pl.when(other)
            .then(pl.lit(["04411", "01048"]))
            .otherwise(pl.col("taken_station_ids"))
            .alias("taken_station_ids"),
            pl.when(other).then(pl.lit(15.31)).otherwise(pl.col("distance_mean")).alias("distance_mean"),
        )
    else:
        df = result.df.with_columns(
            pl.when(other).then(pl.lit("04411")).otherwise(pl.col("taken_station_id")).alias("taken_station_id"),
            pl.when(other).then(pl.lit(21.5)).otherwise(pl.col("distance")).alias("distance"),
        )
    return replace(result, df=df, stations=replace(result.stations, df=stations))


def _get(tool: str, **params: Any) -> Any:  # noqa: ANN401
    return _rest_client().get(f"/api/{tool}", params={**_ESTIMATE, **params})


def _held_to_json(tool: str, text: str, **params: Any) -> dict[str, Any]:  # noqa: ANN401
    """Read the text and hold every field of it to the JSON answer of the same request."""
    answer = _get(tool, format="json", with_stations=True, **params).json()
    parsed = parse(text)
    read = estimate(parsed)
    assert estimate_differences(read, answer["values"], tool) == []
    assert parsed.end == f"rows={answer['metadata']['counts']['rows']}"
    assert len(read["readings"]) >= len(answer["values"])
    # the stations the JSON lists (a row for each dataset), each once, with its distance and elevation difference
    wanted = {}
    for station in answer["stations"]:
        wanted.setdefault(station["station_id"], station)
    assert [s["station_id"] for s in read["stations"]] == list(wanted)
    for seen in read["stations"]:
        put = wanted[seen["station_id"]]
        for key in (
            "name",
            "latitude",
            "longitude",
            "elevation",
            "region",
            "wmo_id",
            "wigos_id",
            "icao_id",
            "distance",
            "elevation_difference",
        ):
            assert seen[key] == put[key], (seen["station_id"], key)
    metadata = answer["metadata"]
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
    assert read["elevation_corrected"] == metadata["request"]["elevation_corrected"]
    assert read["point"]["elevation"] == metadata["request"]["elevation"]
    return answer


# --- the REST route -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", TOOLS)
def test_the_rest_route_answers_one_body_in_its_own_media_type_with_the_headers_of_the_block(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """The text is not streamed: one body with its length, the licence and the credit line in the headers too."""
    _stub(monkeypatch, tool, _varied(tool))

    response = _get(tool, format="compact")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert "transfer-encoding" not in response.headers
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["x-wetterdienst-license"] == "CC-BY-4.0"
    assert response.headers["x-wetterdienst-rows"] == "12"
    assert response.text.startswith(f"# wetterdienst-compact/1 {tool}\n")
    assert response.text.endswith("# end rows=12\n")
    assert response.content.decode("utf-8") == response.text


@pytest.mark.parametrize("tool", TOOLS)
def test_the_text_holds_every_field_of_the_json_and_the_point(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """Readings, stations and distances, the stations each reading came from, the header: all of the JSON."""
    _stub(monkeypatch, tool, _varied(tool))

    text = _get(tool, format="compact").text

    answer = _held_to_json(tool, text)
    parsed = parse(text)
    assert [t.heading for t in parsed.tables if not t.heading.startswith("basis")] == [
        "stations",
        "values daily/climate_summary point=edf27153",
        "values daily/precipitation_more point=edf27153",
    ]
    assert [t.heading for t in parsed.tables if t.heading.startswith("basis")] == [
        "basis daily/climate_summary point=edf27153 (exceptions)",
        "basis daily/precipitation_more point=edf27153 (exceptions)",
    ]
    # the two days made from the other stations are the one period the table of each dataset lists
    for exceptions in (t for t in parsed.tables if t.heading.startswith("basis")):
        assert exceptions.columns == ["columns", "from", "to", "basis"]
        assert [row[:3] for row in exceptions.rows] == [["all", "2024-01-03", "2024-01-04"]]
    assert parsed.get("point") == "latitude=51.1 longitude=13.8"
    assert parse(text).get("basis_format") is not None
    # a day the JSON has for each of two parameters is a cell of each
    assert len(answer["values"]) == 12


@pytest.mark.parametrize("tool", TOOLS)
def test_rest_keeps_json_as_its_default_and_a_format_it_does_not_render_is_refused(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """Only the tool changed its default; ndjson, which these routes never had (no stations to stream), is refused."""
    _stub(monkeypatch, tool, _varied(tool))

    assert _get(tool).headers["content-type"].startswith("application/json")
    assert _get(tool).json()["values"]
    assert _get(tool, format="ndjson").status_code == 422


@pytest.mark.parametrize("tool", TOOLS)
def test_the_openapi_document_offers_the_text_where_it_is_answered(tool: str) -> None:
    """The route lists `compact` among its data formats and declares its media type; the JSON stays as it was."""
    operation = restapi.app.openapi()["paths"][f"/api/v1/{tool}"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == [
        "json",
        "geojson",
        "csv",
        "compact",
        "html",
        "png",
        "jpg",
        "svg",
        "pdf",
    ]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


@pytest.mark.parametrize("tool", TOOLS)
def test_an_elevation_is_in_the_point_and_what_was_corrected_in_a_line(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """The elevation of the point, the parameters corrected for it and how far above each station it stands."""
    _stub(monkeypatch, tool, _varied(tool, elevation=1500.0))

    text = _get(tool, format="compact", elevation=1500).text

    _held_to_json(tool, text, elevation=1500)
    parsed = parse(text)
    assert parsed.get("point") == "latitude=51.1 longitude=13.8 elevation_m=1500"
    assert parsed.get("elevation_corrected") == _TEMPERATURE
    assert parsed.table("stations").columns[-2:] == ["distance_km", "elevation_difference_m"]
    assert [row[-1] for row in parsed.table("stations").rows] == ["-1272", "-709"]


@pytest.mark.parametrize("tool", TOOLS)
def test_the_warnings_of_the_answer_are_lines_of_its_header(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """A warning about the distance or the surrounding stations is told as it is in the JSON, code and message."""
    result = _varied(tool)

    def getter(**_kwargs: object) -> Any:  # noqa: ANN401
        record_response_warning(
            NO_STATION_WITHIN_DISTANCE, "No station within 40 km of the point.", parameter="wind_speed"
        )
        record_response_warning(POINT_NOT_SURROUNDED, "Four stations do not surround the point.", parameter="pressure")
        return result

    monkeypatch.setattr(restapi, f"get_{tool}", getter)

    text = _get(tool, format="compact").text
    as_json = _get(tool, format="json").json()

    parsed = parse(text)
    assert [code for code, _ in parsed.warnings()] == [NO_STATION_WITHIN_DISTANCE, POINT_NOT_SURROUNDED]
    assert parsed.get("warnings") is None
    assert [w["code"] for w in as_json["metadata"]["warnings"]] == [NO_STATION_WITHIN_DISTANCE, POINT_NOT_SURROUNDED]
    assert parsed.warnings()[0][1] == "No station within 40 km of the point. [parameter wind_speed]"


@pytest.mark.parametrize("tool", TOOLS)
def test_with_metadata_adds_the_distances_it_was_made_with_and_the_parameters(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """The distance options are header lines, the parameters a table, as `with_metadata` adds them to `values`."""
    _stub(monkeypatch, tool, _varied(tool))
    plain = _get(tool, format="compact").text

    rich = _get(tool, format="compact", with_metadata="true").text

    assert "# settings: " not in plain
    assert "## parameters" not in plain
    parsed = parse(rich)
    distance = "interpolation" if tool == "interpolate" else "summary"
    settings = parsed.get("settings") or ""
    assert f"{distance}_station_distance_homogeneous=40" in settings
    assert f"{distance}_station_distance_heterogeneous=20" in settings
    assert "num_additional_stations=3" in settings
    assert "temperature=degree_celsius" in (parsed.get("unit_targets") or "")
    assert {row[1]: row[4] for row in parsed.table("parameters").rows} == {
        "temperature_air_mean_2m": "°C",
        "precipitation_amount": "mm",
    }
    assert "description" not in parsed.table("parameters").columns
    _held_to_json(tool, rich, with_metadata="true")
    assert len(rich) < len(_get(tool, format="json", with_metadata="true").text) / 2


@pytest.mark.parametrize("tool", TOOLS)
def test_the_text_is_a_fraction_of_the_json(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """A month of two parameters: the stations and their distance are said once, not on every row."""
    _stub(monkeypatch, tool, _varied(tool, 31))

    compact = _get(tool, format="compact").text
    as_json = _get(tool, format="json").text

    assert len(compact) < len(as_json) / 4


# --- the command line and Python --------------------------------------------------------------------------------------


def _cli(tool: str, monkeypatch: pytest.MonkeyPatch, result: Any, *args: str) -> Any:  # noqa: ANN401
    monkeypatch.setattr(cli_module, f"get_{tool}", lambda **_kwargs: result)
    return CliRunner().invoke(
        cli_module.cli,
        [
            tool,
            "--provider=dwd",
            "--network=observation",
            f"--parameters={_ESTIMATE['parameters']}",
            "--latitude=51.1",
            "--longitude=13.8",
            "--timestamp=2024",
            *args,
        ],
    )


@pytest.mark.parametrize("tool", TOOLS)
def test_rest_cli_and_python_write_the_same_text(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """The three surfaces render through one function: the same bytes for the same request, with or without metadata."""
    result = _varied(tool)
    _stub(monkeypatch, tool, result)

    for with_metadata in (False, True):
        rest = _get(tool, format="compact", with_metadata=str(with_metadata).lower()).text
        args = ["--format=compact", *(["--with-metadata"] if with_metadata else [])]
        command = _cli(tool, monkeypatch, result, *args)
        assert command.exit_code == 0, command.output
        assert command.stdout == rest
        assert result.to_compact(with_metadata=with_metadata) == rest
        assert result.to_format("COMPACT", with_metadata=with_metadata) == rest


@pytest.mark.parametrize("tool", TOOLS)
def test_the_cli_lists_the_text_in_its_help_keeps_json_and_refuses_ndjson(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """`--format` offers `compact` and json stays the default; ndjson, which these commands never had, is refused."""
    helped = CliRunner().invoke(cli_module.cli, [tool, "--help"]).output
    assert "compact" in helped
    assert "ndjson" not in helped.split("--format", 1)[1].split("--width", 1)[0]
    result = _varied(tool)
    assert json.loads(_cli(tool, monkeypatch, result).stdout)["values"]
    refused = _cli(tool, monkeypatch, result, "--format=ndjson")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


@pytest.mark.parametrize("tool", TOOLS)
def test_the_stations_of_an_estimate_have_a_text_of_their_own_and_a_result_of_another_kind_refuses_it(
    tool: str,
) -> None:
    """The stations of an estimate have the text of a listing (GH-4513); a result that has none refuses it."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.io.export import ExportMixin  # noqa: PLC0415

    result = _varied(tool)

    assert result.stations.to_format("compact").startswith("# wetterdienst-compact/1 stations\n")
    with pytest.raises(ValueError, match="compact"):
        ExportMixin(df=pl.DataFrame({"a": [1]})).to_format("compact")


# --- MCP --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_answers_the_text_without_a_format_and_json_when_asked_with_the_body_twice_and_no_sentence(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """The default of the tool is the text (GH-4513): the content and the structured content; `format=json` is JSON."""
    _stub(monkeypatch, tool, _varied(tool))

    default = _client_sees(tool, _ESTIMATE)
    text = _client_sees(tool, {**_ESTIMATE, "format": "compact"})
    as_json = _client_sees(tool, {**_ESTIMATE, "format": "json"})

    assert not default.is_error, default.content
    assert not as_json.is_error, as_json.content
    assert default.content[0].text == default.structured_content["result"]
    assert default.structured_content == text.structured_content
    assert default.structured_content["result"] == _get(tool, format="compact").text
    assert "The answer is" not in default.structured_content["result"]
    answer = as_json.structured_content["result"]
    assert [value["parameter"] for value in answer["values"]][:1] == ["temperature_air_mean_2m"]
    assert json.loads(as_json.content[0].text)["result"]["values"] == answer["values"]
    # what the text says is what the JSON says
    assert estimate_differences(estimate(parse(default.structured_content["result"])), answer["values"], tool) == []


@pytest.mark.parametrize("tool", TOOLS)
def test_the_tool_schema_offers_the_text_as_its_default_and_no_chart(tool: str) -> None:
    """The format is an enum of the data formats with the default and a short description; so is `stations`'s."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {t.name: t for t in await client.list_tools()}

    tools = asyncio.run(listed())
    schema = tools[tool].input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "geojson", "csv", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    assert "chart" not in schema["description"].lower()
    assert "format=json for the JSON" in (tools[tool].description or "")
    assert "the stations used, then a table of values per dataset" in (tools[tool].description or "")
    assert tools["stations"].input_schema["properties"]["format"]["default"] == "compact"


def test_the_texts_of_the_tools_say_where_the_stations_are_in_each_format() -> None:
    """The JSON names them in the ids of its rows, the compact text in `basis`; the instructions name the tools."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import INSTRUCTIONS, build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {t.name: t for t in await client.list_tools()}

    tools = asyncio.run(listed())
    for tool in TOOLS:
        said = tools[tool].input_schema["properties"]["with_stations"]["description"]
        assert "taken_station_id" in said
        assert "`basis`" in said
        assert "The rows' ids say which gave a value" not in said
    assert "`basis`" in tools["summarize"].description
    assert "taken_station_id" in tools["summarize"].description
    flat = " ".join(INSTRUCTIONS.split())
    assert "`values`, `stations`, `interpolate`, `summarize` answer `compact` by default" in flat
    assert len(INSTRUCTIONS) < 4_000


@pytest.mark.parametrize("tool", TOOLS)
def test_an_estimate_over_the_budget_is_cut_after_whole_timestamps_and_says_so(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """The text a client receives, `{"result": text}`, is within the budget; every table ends at the same timestamp."""
    _stub(monkeypatch, tool, _estimate_of(tool, 2600))

    result = _client_sees(tool, _ESTIMATE)

    assert not result.is_error, result.content
    seen = result.structured_content["result"]
    assert ANSWER_BUDGET - 1_500 < _received(result) <= ANSWER_BUDGET
    parsed = parse(seen)
    last = {t.heading: t.rows[-1][0] for t in parsed.tables if t.heading.startswith("values ")}
    assert len(set(last.values())) == 1
    kept = len(parsed.table("values daily/climate_summary").rows)
    assert 0 < kept < 2600
    # a row for each of the two parameters of every timestamp that was kept, no cell cut
    assert parsed.end == f"rows={2 * kept}"
    assert all(row[1] is not None for t in parsed.tables if t.heading.startswith("values ") for row in t.rows)
    (warning,) = [text for code, text in parsed.warnings() if code == "answer-truncated"]
    assert f"{2 * kept:,} of 5,200 rows are returned" in warning
    next_window = (_START + dt.timedelta(days=kept)).isoformat()
    assert f"`timestamp={next_window}/2024`" in warning
    # the estimate has no wide shape and the text is smaller than the CSV: neither is offered
    assert "format=csv" not in warning
    assert "shape" not in warning
    # the stations of the rows that are left are listed
    assert [row[0] for row in parsed.table("stations").rows] == ["01048"]


@pytest.mark.parametrize("tool", TOOLS)
def test_an_answer_within_the_budget_is_left_as_it_is(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """Nothing is cut or noted where the answer fits, with room for the note of a cut of it."""
    _stub(monkeypatch, tool, _varied(tool, 30))

    result = _client_sees(tool, _ESTIMATE)

    parsed = parse(result.structured_content["result"])
    assert parsed.get("warnings") == "none"
    assert parsed.end == "rows=60"
    assert "truncated" not in result.meta["wetterdienst"]


@pytest.mark.parametrize("tool", TOOLS)
def test_a_longer_window_keeps_at_least_the_timestamps_of_a_shorter_whole_one(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """GH-4525: the answer that only just fits is whole with room for its note, so the next window keeps no fewer."""
    kept = []
    for days in range(1_100, 1_180, 2):
        _stub(monkeypatch, tool, _estimate_of(tool, days))
        result = _client_sees(tool, _ESTIMATE)
        assert _received(result) <= ANSWER_BUDGET, days
        parsed = parse(result.structured_content["result"])
        kept.append(len(parsed.table("values daily/climate_summary").rows))
        # whole or cut, the answer is within the budget and a cut one says it is
        assert (kept[-1] == days) == (parsed.get("warnings") == "none"), days
    assert kept == sorted(kept), kept
    assert kept[0] == 1_100
    assert kept[-1] < 1_178


@pytest.mark.parametrize("tool", TOOLS)
def test_one_timestamp_over_the_budget_is_cut_after_whole_series_never_through_one(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """Where one timestamp alone is more than the budget the series of it that fit are kept, each with its cells."""
    result = _estimate_of(tool, 1)
    datasets = [f"dataset_{'x' * 120}_{n}" for n in range(400)]
    rows = result.df.head(1)
    many = pl.concat([rows.with_columns(pl.lit(name).alias("dataset")) for name in datasets])
    stations = pl.concat([result.stations.df.head(1).with_columns(pl.lit(name).alias("dataset")) for name in datasets])
    _stub(monkeypatch, tool, replace(result, df=many, stations=replace(result.stations, df=stations)))

    seen = _client_sees(tool, {**_ESTIMATE, "parameters": ",".join(f"daily/{name}" for name in datasets[:2])})

    assert not seen.is_error, seen.content
    parsed = parse(seen.structured_content["result"])
    tables = [t for t in parsed.tables if t.heading.startswith("values ")]
    assert 0 < len(tables) < 400
    assert all(len(t.rows) == 1 and t.rows[0][1] is not None for t in tables)
    assert parsed.end == f"rows={len(tables)}"
    assert any(code == "answer-truncated" for code, _ in parsed.warnings())
    assert _received(seen) <= ANSWER_BUDGET


@pytest.mark.parametrize("tool", TOOLS)
def test_the_rest_api_answers_all_of_an_estimate_in_the_text_too(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """The same request, not from a tool, comes back whole: no note, no header; the budget is not even asked."""

    def never(*_args: object, **_kwargs: object) -> None:
        msg = "the budget is for a tool's request alone"
        raise AssertionError(msg)

    monkeypatch.setattr(restapi, "fit_values", never)
    _stub(monkeypatch, tool, _estimate_of(tool, 2600))

    response = _get(tool, format="compact")

    assert response.status_code == 200
    assert len(response.text) > ANSWER_BUDGET
    assert parse(response.text).end == "rows=5200"
    assert "answer-truncated" not in response.text
    assert "x-wetterdienst-truncated" not in response.headers


@pytest.mark.parametrize("tool", TOOLS)
def test_the_tool_request_is_the_only_one_whose_default_is_the_text(monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """The route answers a request that came from a tool in the text where it names no format; any other in JSON."""
    _stub(monkeypatch, tool, _varied(tool))

    from_a_tool = _tool_client().get(f"/api/{tool}", params=_ESTIMATE)
    from_json = _tool_client().get(f"/api/{tool}", params={**_ESTIMATE, "format": "json"})

    assert from_a_tool.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert from_json.headers["content-type"].startswith("application/json")
    assert _rest_client().get(f"/api/{tool}", params=_ESTIMATE).headers["content-type"].startswith("application/json")
