# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `history` over REST, the command line, Python and MCP (GH-4622).

The histories of `tests/ui/history_stub.py` answer every surface: the station lookup is stood in for with DWD's
description file and the provider yields the histories of Kiel-Holtenau and Hamburg-Fuhlsbüttel, so the metadata block,
the serialisation, the route and the tool are the real ones. The text each surface makes is held to the JSON the REST
API answers for the same request, through `tests/compact_reader.py` (which shares no code with the writer). Over MCP the
tool answers it when a call gives no `format`, and cuts it after whole sections to the budget, with the room for the
note that GH-4525 holds the other tools to; the JSON of the tool, and every answer of REST, the command line and Python,
is not cut.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import history, parse
from tests.ui import history_stub
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _mark_tool_requests, structured_size
from wetterdienst.ui.restapi import app

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

_BASE = {**history_stub.REQUEST, "stations": history_stub.KIEL}
_BIG = ",".join(history_stub.BIG)


@pytest.fixture(autouse=True)
def _stub(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Serve the stub of DWD on every test of this module, and keep the `WD_*` of whoever runs it out."""
    for name in list(os.environ):
        if name.upper().startswith("WD_") and name.upper() != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    history_stub.install(monkeypatch, tmp_path)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**_BASE, **params, **({"format": fmt} if fmt else {})}
    return TestClient(app).get("/api/v1/history", params={k: v for k, v in query.items() if v is not None})


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get(
        "/api/v1/history", params={k: v for k, v in {**_BASE, **params}.items() if v is not None}
    )


def _same(document: dict[str, Any], text: str) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer: histories, parameters, selection, warnings."""
    read = history(parse(text))
    metadata = document["metadata"]
    assert read["histories"] == document["histories"]
    assert read["parameters"] == metadata["request"]["parameters"]
    assert read["selection"] == {
        "filter": metadata["request"]["stations"]["filter"],
        "count": metadata["request"]["stations"]["count"],
    }
    assert [code for code, _ in read["warnings"]] == [w["code"] for w in metadata["warnings"]]
    assert read["rows"] == metadata["counts"]["rows"] == len(document["histories"])
    return read


def _size(text: str) -> int:
    return structured_size(COMPACT_MEDIA_TYPE, text, {})


# --- the REST route ----------------------------------------------------------------------------------------------

_REQUESTS = [
    pytest.param({}, id="kiel, every section"),
    pytest.param({"sections": "geography"}, id="the elevation, as the benchmark asks"),
    pytest.param({"sections": "name,geography"}, id="name and geography"),
    pytest.param({"sections": "missing_data"}, id="missing data"),
    pytest.param({"stations": "02564,01975"}, id="two stations"),
    pytest.param({"stations": "01975", "with_stations": "true"}, id="with the stations"),
    pytest.param({"stations": "01975", "with_metadata": "true"}, id="with the parameters"),
    pytest.param({"stations": None, "all": "true", "sections": "name"}, id="all stations, the names"),
]


@pytest.mark.parametrize("options", _REQUESTS)
def test_the_text_is_the_json_read_back(options: dict[str, Any]) -> None:
    """Every history, record and field of the JSON comes back out of the text, and the parameters and the selection."""
    as_json = _rest("json", **options)
    as_text = _rest("compact", **options)

    assert as_json.status_code == 200, as_json.text
    assert as_text.status_code == 200, as_text.text
    _same(as_json.json(), as_text.text)


def test_the_route_answers_one_body_in_its_own_media_type() -> None:
    """The media type, its length, the headers of the JSON's block and the first line, which names the tool."""
    response = _rest()

    assert response.status_code == 200
    assert response.headers["content-type"] == f"{COMPACT_MEDIA_TYPE}; charset=utf-8"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.text.startswith("# wetterdienst-compact/1 history\n# provider: German Weather Service (dwd/")
    assert response.headers["x-wetterdienst-license"] == _rest("json").headers["x-wetterdienst-license"]
    assert response.content.decode("utf-8") == response.text


def test_the_text_keeps_what_a_model_copies_into_its_next_call() -> None:
    """The station id, the resolution and dataset, the dates, the elevations, the positions and the parameter names."""
    text = _rest().text

    assert "\n## histories\nstation_id,resolution,dataset\n02564,daily,climate_summary\n" in text
    # the parameters of the request, whole, as `values` is called with them
    assert "# parameters: daily/climate_summary: wind_gust_max, wind_speed_mean," in text
    assert "temperature_air_min_0_05m" in text
    assert "1986-06-01,2001-12-31,27,54.38,10.14\n" in text
    assert "2013-01-01,,28.41,54.3767,10.1601\n" in text
    assert "Kiel-Holtenau" in text
    assert "\n# station_name: Kiel-Holtenau\n" in text
    # the DWD's own codes of a parameter and the dates of its record
    assert "\n1974-01-01,1974-12-31,FM,Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3,m/sec," in text
    assert '\n# special: ""\n' in text


def test_rest_keeps_json_as_the_default_and_does_not_cut_the_text() -> None:
    """Only the tool changed its default; REST answers the whole text, over the budget a tool is held to."""
    default = _rest(None)
    assert default.headers["content-type"].startswith("application/json")
    assert "histories" in default.json()

    text = _rest(stations=_BIG).text

    assert _size(text) > ANSWER_BUDGET
    assert "answer-truncated" not in text
    assert [h["station_id"] for h in history(parse(text))["histories"]] == list(history_stub.BIG)


def test_a_format_the_route_does_not_render_is_refused() -> None:
    """The format of the route is an enum of the two it renders: csv or a chart is a 422, not an answer."""
    for fmt in ("csv", "png", "geojson", "ndjson"):
        assert _rest(fmt).status_code == 422, fmt


def test_the_failures_are_those_of_the_json_whatever_the_format() -> None:
    """A request without stations, an unknown parameter and a network with no history are the route's refusals."""
    for params in (
        {"stations": None},
        {"parameters": "daily/nonexistent"},
        {"provider": "dwd", "network": "mosmix", "parameters": "hourly/large"},
        {"sections": "geo"},
    ):
        compact = _rest("compact", **params)
        as_json = _rest("json", **params)

        assert compact.status_code == as_json.status_code, params
        assert compact.status_code in (400, 404, 422, 501), params
        assert compact.json()["type"] == as_json.json()["type"], params


def test_the_text_is_revalidated_like_the_json_and_its_time_is_left_out_of_the_tag() -> None:
    """The text has an entity tag of its own that the time of the answer does not change, and a 304 where it is held."""
    first = _rest()
    etag = first.headers["etag"]
    assert etag != _rest("json").headers["etag"]
    assert first.headers["cache-control"] == _rest("json").headers["cache-control"]

    again = TestClient(app).get(
        "/api/v1/history", params={**_BASE, "format": "compact"}, headers={"If-None-Match": etag}
    )

    assert again.status_code == 304
    assert again.content == b""


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`history` lists `compact` and declares its media type; the JSON stays as it was."""
    operation = app.openapi()["paths"]["/api/v1/history"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- the command line and Python -----------------------------------------------------------------------------------


def _cli(*args: str) -> Any:  # noqa: ANN401
    arguments = [
        "history",
        *(f"--{k.replace('_', '-')}={v}" for k, v in {**_BASE, **dict(a.split("=", 1) for a in args)}.items()),
    ]
    return CliRunner().invoke(cli, arguments)


def test_the_command_line_writes_the_text_the_rest_api_sends() -> None:
    """`--format compact` is the bytes of the route, its own newline the last, and the default is JSON."""
    run = _cli("format=compact", "sections=geography")

    assert run.exit_code == 0, run.output
    drop = lambda t: [line for line in t.split("\n") if not line.startswith("# retrieved")]  # noqa: E731
    assert drop(run.stdout) == drop(_rest(sections="geography").text)
    assert run.stdout.endswith("\n")
    assert not run.stdout.endswith("\n\n")
    assert json.loads(_cli("sections=geography").stdout)["histories"][0]["geography"]


def test_the_command_line_writes_the_text_to_a_txt_file_and_json_to_a_json_file(tmp_path: Path) -> None:
    """`--target` ends in `.txt` for the text and `.json` for the JSON, and each is refused for the other."""
    text_file, json_file = tmp_path / "history.txt", tmp_path / "history.json"

    compact = _cli("format=compact", f"target={text_file}")
    as_json = _cli(f"target={json_file}")
    refused_text = _cli("format=compact", f"target={json_file}")
    refused_json = _cli(f"target={text_file}")

    assert compact.exit_code == 0, compact.output
    assert as_json.exit_code == 0, as_json.output
    assert text_file.read_text(encoding="utf-8").startswith("# wetterdienst-compact/1 history\n")
    assert json.loads(json_file.read_text(encoding="utf-8"))["histories"]
    assert refused_text.exit_code == 2
    assert "must end with .txt" in refused_text.output
    assert refused_json.exit_code == 2
    assert "must end with .json" in refused_json.output


def test_the_command_line_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `history` is json or compact; nothing else is offered, so nothing else is accepted."""
    refused = _cli("format=csv")

    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output
    assert "compact" in CliRunner().invoke(cli, ["history", "--help"]).output


def test_python_has_the_text_too() -> None:
    """`to_compact` of the collector and of one result, and `to_format("compact")`, are the text of the route."""
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415
    from wetterdienst.util.response_warnings import begin_response  # noqa: PLC0415

    stations = DwdObservationRequest(parameters=[("daily", "climate_summary")]).filter_by_station_id("02564")
    begin_response()

    collected = stations.history().to_compact(sections={"geography"})
    one = next(stations.history().query())

    rest = _rest(sections="geography").text
    drop = lambda t: [line for line in t.split("\n") if not line.startswith("# retrieved")]  # noqa: E731
    assert drop(collected) == drop(rest)
    assert history(parse(one.to_compact()))["histories"] == _rest("json").json()["histories"]
    assert drop(one.to_format("COMPACT", sections={"geography"})) == drop(rest)
    # the JSON of a result is what it was
    assert json.loads(one.to_format("json"))["histories"] == _rest("json").json()["histories"]
    stations_text = stations.history().to_compact(with_stations=True, with_metadata=True)
    assert "\n## stations\n" in stations_text
    assert "\n## parameters\n" in stations_text


# --- the tool ----------------------------------------------------------------------------------------------------


def _tool(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("history", {**_BASE, **arguments}, raise_on_error=False)

    return asyncio.run(call())


def test_the_tool_answers_the_text_where_a_call_gives_no_format_and_the_json_where_it_is_asked() -> None:
    """The structured content is `{"result": text}`, which holds the histories of the JSON; `format=json` the JSON."""
    result = _tool({"sections": "geography"})

    assert not result.is_error, result.content
    text = result.structured_content["result"]
    assert isinstance(text, str)
    assert text.startswith("# wetterdienst-compact/1 history\n")
    assert result.content[0].text == text
    document = _rest("json", sections="geography").json()
    assert history(parse(text))["histories"] == document["histories"]
    as_json = _tool({"sections": "geography", "format": "json"})
    assert as_json.structured_content["result"]["histories"] == document["histories"]


def test_the_tool_schema_says_the_default_and_the_description_says_how_to_read_it() -> None:
    """The input schema offers `compact` as the default; the description says what a table, a null and a cut are."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def tools() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(tools())["history"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "compact"]
    assert schema["default"] == "compact"
    assert "Default of this tool: compact" in schema["description"]
    description = " ".join((tool.description or "").split())
    assert "Answers compact text by default (format=json for the JSON)" in description
    assert "an empty `valid_to` is a record that still holds" in description
    assert "ask for them with `sections`" in description
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/history"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


# --- the budget: cut a section at a time, with room for the note (GH-4022, GH-4525) -----------------------------


def test_an_answer_that_fits_is_whole() -> None:
    """Kiel with every section is 27,000 characters of text: whole, with no note."""
    text = _tool_rest().text

    assert _size(text) < ANSWER_BUDGET
    assert "answer-truncated" not in text
    assert history(parse(text))["histories"] == _rest("json").json()["histories"]


def test_three_stations_over_the_budget_lose_the_last_sections_of_all_and_say_which() -> None:
    """Three histories of Kiel's size are 80,000 characters; the missing data and the parameters go, the rest stays."""
    text = _tool_rest(stations=_BIG).text

    assert _size(text) <= ANSWER_BUDGET
    parsed = parse(text)
    [(code, note)] = parsed.warnings()
    assert code == "answer-truncated"
    assert note.startswith(
        f"The answer was cut to stay within {ANSWER_BUDGET:,} characters: the sections `parameter`, `missing_data` of "
        "every history are left out; ask for them with `sections` (`sections=parameter,missing_data`), a station at a "
        "time."
    )
    read = history(parsed)
    whole = _rest("json", stations=_BIG).json()["histories"]
    assert [h["station_id"] for h in read["histories"]] == [h["station_id"] for h in whole]
    for kept, full in zip(read["histories"], whole, strict=True):
        assert set(kept) == set(full) - {"parameter", "missing_data"}
        assert {key: kept[key] for key in kept} == {key: full[key] for key in kept}
    assert read["rows"] == 3
    assert "history missing_data" not in text
    assert "history parameter" not in text
    assert "history device" in text


def test_a_budget_that_fits_fewer_sections_drops_each_that_does_not_fit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Under a budget of 6,000 one Kiel keeps the names and the positions, which come first, and loses the rest."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 6_000)

    text = _tool_rest(stations="02564").text

    read = history(parse(text))
    [(_, note)] = parse(text).warnings()
    assert _size(text) <= 6_000
    assert set(read["histories"][0]) == {"station_id", "resolution", "dataset", "name", "geography"}
    assert "the sections `device`, `parameter`, `missing_data` of every history are left out" in note
    assert "`sections=device,parameter,missing_data`" in note


def test_a_single_section_over_the_budget_keeps_the_first_histories_and_counts_them() -> None:
    """The missing data of three stations alone is over the budget: the first histories that fit are kept."""
    text = _tool_rest(stations=_BIG, sections="missing_data").text

    parsed = parse(text)
    [(code, note)] = parsed.warnings()
    read = history(parsed)
    whole = _rest("json", stations=_BIG, sections="missing_data").json()["histories"]
    assert code == "answer-truncated"
    assert 0 < len(read["histories"]) < 3
    assert len(read["histories"]) == 1
    assert "the first of 3 histories is returned, in the order of the answer" in note
    assert read["histories"] == whole[: len(read["histories"])]
    assert _size(text) <= ANSWER_BUDGET
    assert read["rows"] == len(read["histories"])


def test_an_answer_is_over_the_budget_even_with_one_history_and_the_note_says_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where not even the first history fits with its first section the answer is that and says it is still over."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 3_000)

    text = _tool_rest(stations=_BIG, sections="missing_data").text

    [(_, note)] = parse(text).warnings()
    assert note.startswith("The answer was cut as far as it goes and is still over 3,000 characters: ")
    assert note.endswith(
        "the `missing_data` of the first history alone is more than that, and no request through this tool returns it "
        "whole: a request for one station and one dataset cannot be made smaller."
    )
    assert len(history(parse(text))["histories"]) == 1


def test_one_station_with_a_section_over_the_budget_says_why_and_what_helps_in_the_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The case the cut's own advice leads to: no `sections` and no format makes it whole; the note says so."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 6_000)

    text = _tool_rest(stations="02564").text

    [(_, note)] = parse(text).warnings()
    assert (
        "ask for them with `sections` (`sections=device,parameter,missing_data`), a station at a time "
        "(`device`, `parameter`, `missing_data` alone is more than 6,000 characters for one station, so no request "
        "through this tool returns it whole: a request for one station and one dataset cannot be made smaller)"
    ) in note
    assert not note.endswith(": .")


def test_a_cut_advises_no_section_that_is_more_than_the_budget_alone_without_saying_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whatever the budget and the format, each section a note advises fits for one station, or the note says it not."""
    for budget in (3_000, 6_000, 12_000, 20_000, 30_000):
        monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", budget)
        for fmt in ("compact", "json"):
            response = _tool_rest(stations="02564", format=fmt)
            note = (
                dict(parse(response.text).warnings()).get("answer-truncated")
                if fmt == "compact"
                else _note_of(response)
            )
            advised = re.findall(r"`sections=([a-z_,]+)`", note or "")
            warned = (note or "").partition(" alone is more than ")[0].rpartition("(")[2]
            for name in advised[0].split(",") if advised else []:
                alone = _tool_rest(stations="02564", sections=name, format=fmt)
                size = _json_size(alone) if fmt == "json" else _size(alone.text)
                assert size <= budget or f"`{name}`" in warned, (budget, fmt, name, note)


def test_an_answer_that_fits_the_budget_to_the_character_is_whole_and_one_character_less_is_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No room is kept for the note (a section is taken from every history, so none would buy a promise)."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 100_000_000)
    whole = _tool_rest().text
    size = _size(whole)

    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", size)
    at_the_edge = _tool_rest().text
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", size - 1)
    over = _tool_rest().text

    assert "answer-truncated" not in at_the_edge
    assert history(parse(at_the_edge))["histories"] == history(parse(whole))["histories"]
    assert "history missing_data" not in over
    assert dict(parse(over).warnings())["answer-truncated"].startswith("The answer was cut to stay within ")


def test_a_longer_answer_is_cut_by_sections_and_keeps_the_names_and_positions_that_fit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One station whole in a budget, two in the same budget: nothing is promised, `name` and `geography` stay."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 100_000_000)
    one = _tool_rest(stations="02564").text
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", _size(one) + 5_000)

    two = _tool_rest(stations="02564,00044").text

    kept = history(parse(two))["histories"]
    assert len(kept) == 2
    assert all({"name", "geography"} <= set(h) for h in kept)


def test_the_answers_of_rest_are_not_cut_in_either_format() -> None:
    """Three Kiels are 350,000 characters of JSON and 80,000 of text: whole for REST, which has no budget."""
    rest_json = _rest("json", stations=_BIG)
    rest_text = _rest("compact", stations=_BIG)

    assert len(rest_json.json()["histories"]) == 3
    assert "answer-truncated" not in rest_json.text
    assert "answer-truncated" not in rest_text.text
    assert len(rest_json.text) > 100_000
    assert _size(rest_text.text) > ANSWER_BUDGET


# --- the JSON of the tool is cut the same way, measured as the other JSON cuts are ------------------------------


def _json_size(response: Any) -> int:  # noqa: ANN401
    """Count what a client receives of a JSON answer: its compact JSON as the `result` of the structured content."""
    return len(json.dumps(response.json(), separators=(",", ":"), ensure_ascii=False)) + len('{"result":}')


def _note_of(response: Any) -> str | None:  # noqa: ANN401
    notes = [w["message"] for w in response.json()["metadata"]["warnings"] if w["code"] == "answer-truncated"]
    assert len(notes) <= 1
    return notes[0] if notes else None


def test_the_json_of_an_answer_that_fits_is_whole() -> None:
    """Kiel's geography alone is 3,600 characters of JSON: whole, with no note."""
    one = _tool_rest(stations="02564", sections="geography", format="json")

    assert _json_size(one) < ANSWER_BUDGET
    assert _note_of(one) is None
    assert one.json()["histories"] == _rest("json", sections="geography").json()["histories"]


def test_the_json_of_a_station_over_the_budget_loses_the_last_sections_and_says_which() -> None:
    """Kiel's JSON is 114,860 characters: the missing data are most of it and go, a whole section."""
    cut = _tool_rest(format="json")
    whole = _rest("json").json()["histories"][0]

    assert cut.status_code == 200, cut.text
    assert _json_size(cut) <= ANSWER_BUDGET
    (kept,) = cut.json()["histories"]
    assert set(kept) == set(whole) - {"missing_data"}
    assert {key: kept[key] for key in kept} == {key: whole[key] for key in kept}
    note = _note_of(cut)
    assert note == (
        f"The answer was cut to stay within {ANSWER_BUDGET:,} characters: the section `missing_data` of every history "
        "is left out; ask for it with `sections` (`sections=missing_data`), a station at a time (`missing_data` alone "
        f"is more than {ANSWER_BUDGET:,} characters for one station: ask for it with `format=compact`, which is "
        "smaller)."
    )
    assert cut.json()["metadata"]["counts"]["rows"] == 1


def test_the_json_and_the_text_of_a_tool_are_cut_by_one_rule_in_one_order() -> None:
    """The JSON is larger, so it keeps no more than the text; what it keeps is a prefix of the same order."""
    order = ["name", "geography", "device", "parameter", "missing_data"]
    for params in ({"stations": _BIG}, {"stations": "02564,00044"}, {"stations": _BIG, "sections": "name,device"}):
        as_json = _tool_rest(format="json", **params)
        as_text = _tool_rest(**params)

        read = history(parse(as_text.text))["histories"]
        assert _json_size(as_json) <= ANSWER_BUDGET
        assert _size(as_text.text) <= ANSWER_BUDGET
        for kept_json, kept_text in zip(as_json.json()["histories"], read, strict=False):
            sections_json = [s for s in order if s in kept_json]
            assert sections_json == [s for s in order if s in kept_text][: len(sections_json)], params
        assert len(as_json.json()["histories"]) <= len(read), params


def test_a_single_section_of_the_json_over_the_budget_keeps_the_first_histories() -> None:
    """The devices of four stations are 50,000 characters of JSON: the first histories that fit."""
    stations = f"{_BIG},02564"
    cut = _tool_rest(stations=stations, sections="device", format="json")

    histories = cut.json()["histories"]
    whole = _rest("json", stations=stations, sections="device").json()["histories"]
    assert 0 < len(histories) < 4
    assert histories == whole[: len(histories)]
    assert f"the first {len(histories)} of 4 histories are returned, in the order of the answer" in _note_of(cut)
    assert _json_size(cut) <= ANSWER_BUDGET
    assert cut.json()["metadata"]["counts"]["rows"] == len(histories)


def test_the_json_over_the_budget_even_with_one_history_says_it_is_still_over(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not even the first history with its first section fits: that is the answer, and the note says so."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 3_000)

    cut = _tool_rest(stations=_BIG, sections="missing_data", format="json")

    assert _note_of(cut).startswith("The answer was cut as far as it goes and is still over 3,000 characters: ")
    assert "the first of 3 histories is returned" in _note_of(cut)
    assert len(cut.json()["histories"]) == 1


def test_the_json_that_fits_the_budget_to_the_character_is_whole_and_one_character_less_is_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The edge of the budget in the JSON: no room is kept for the note, so an answer that fits is whole."""
    options = {"stations": "02564", "sections": "geography,device,name", "format": "json"}
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 100_000_000)
    whole = _tool_rest(**options)
    size = _json_size(whole)

    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", size)
    at_the_edge = _tool_rest(**options)
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", size - 1)
    over = _tool_rest(**options)

    assert _note_of(at_the_edge) is None
    assert at_the_edge.json()["histories"] == whole.json()["histories"]
    assert "device" not in over.json()["histories"][0]
    assert "`device`" in _note_of(over)
    assert _json_size(over) <= size - 1


def test_one_station_with_a_section_over_the_budget_says_why_and_what_helps_in_the_json() -> None:
    """The reviewer's case: `sections=missing_data` for Kiel is 83,000 characters of JSON, and the note says why."""
    cut = _tool_rest(sections="missing_data", format="json")

    assert _json_size(cut) > ANSWER_BUDGET
    assert _note_of(cut) == (
        f"The answer was cut as far as it goes and is still over {ANSWER_BUDGET:,} characters: the `missing_data` of "
        "the first history alone is more than that; `format=compact` is smaller."
    )
    assert len(cut.json()["histories"]) == 1
    # and what it advises fits: the text of the same request is whole
    as_text = _tool_rest(sections="missing_data")
    assert _size(as_text.text) <= ANSWER_BUDGET
    assert "answer-truncated" not in as_text.text


def test_a_longer_json_is_cut_by_sections_and_keeps_the_names_and_positions_that_fit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One station whole in a budget, two in the same budget: nothing is promised, `name` and `geography` stay."""
    options = {"sections": "name,geography,device", "format": "json"}
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", 100_000_000)
    one = _tool_rest(stations="02564", **options)
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", _json_size(one) + 5_000)

    two = _tool_rest(stations="02564,00044", **options)

    kept = two.json()["histories"]
    assert len(kept) == 2
    assert all({"name", "geography"} <= set(h) for h in kept)


@pytest.mark.parametrize(("fmt", "budget"), [("json", ANSWER_BUDGET), ("compact", 9_000)])
def test_the_table_of_the_stations_is_cut_with_the_histories_and_the_note_says_so(
    monkeypatch: pytest.MonkeyPatch, fmt: str, budget: int
) -> None:
    """`with_stations` lists the stations of the histories that are returned, and says how many it leaves out."""
    monkeypatch.setattr("wetterdienst.ui.budget.ANSWER_BUDGET", budget)
    options = {"stations": None, "all": "true", "sections": "device", "with_stations": "true"}
    whole = _rest("json", **options).json()
    assert len(whole["stations"]) == len(whole["histories"]) == 5

    cut = _tool_rest(**options, format=fmt)

    if fmt == "json":
        kept = [h["station_id"] for h in cut.json()["histories"]]
        listed = [s["station_id"] for s in cut.json()["stations"]]
        note = _note_of(cut)
    else:
        read = history(parse(cut.text))
        kept = [h["station_id"] for h in read["histories"]]
        listed = [s["station_id"] for s in read["stations"]]
        note = dict(parse(cut.text).warnings())["answer-truncated"]
    assert 0 < len(kept) < 5
    assert kept == [h["station_id"] for h in whole["histories"]][: len(kept)]
    assert sorted(listed) == sorted(kept)
    assert (
        f"the table of the stations lists those of the histories returned ({len(kept)} of 5; {5 - len(kept)} left out)"
    ) in note


def test_the_tool_cuts_the_json_it_returns_and_its_structured_content_is_within_the_budget() -> None:
    """Over MCP, `format=json`: the structured content of three stations is within the budget and says the cut."""
    result = _tool({"stations": _BIG, "format": "json"})

    assert not result.is_error, result.content
    assert len(json.dumps(result.structured_content, separators=(",", ":"), ensure_ascii=False)) <= ANSWER_BUDGET
    answer = result.structured_content["result"]
    assert [w["code"] for w in answer["metadata"]["warnings"]] == ["answer-truncated"]


def test_the_tool_cuts_the_text_it_returns_and_its_structured_content_is_within_the_budget() -> None:
    """Over MCP: the structured content of three stations is within the budget and says the cut."""
    result = _tool({"stations": _BIG})

    assert not result.is_error, result.content
    assert len(json.dumps(result.structured_content, separators=(",", ":"), ensure_ascii=False)) <= ANSWER_BUDGET
    assert "answer-truncated" in result.structured_content["result"]
