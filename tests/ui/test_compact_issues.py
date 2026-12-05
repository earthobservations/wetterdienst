# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `issues` over REST, the command line, Python and MCP (GH-4622).

DWD's directory listings are the test's own (the runs of a station as the file names DWD gives them, served through the
real `available_issues`), so the route, the tool and the command go through the real core function, the real
declarations and the real writer. The text each surface makes is held to the JSON the REST API answers for the same
request, through `tests/compact_reader.py` (which shares no code with the writer): the runs, the station, the counts,
the terms and the warnings come out of the text field by field. Over MCP the tool answers it when a call gives no
`format`; no answer of `issues` is cut, as none comes near the budget.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.compact_reader import issues, parse, warning_parts
from tests.ui.test_issues_uncovered_station import _serve as _serve_dwd
from wetterdienst import Settings
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.provider.dwd.mosmix import api as mosmix_api
from wetterdienst.provider.dwd.swsmos import api as swsmos_api
from wetterdienst.ui import restapi
from wetterdienst.ui.budget import ANSWER_BUDGET
from wetterdienst.ui.cli import cli
from wetterdienst.ui.core import IssuesRequest, get_issues_compact, resolve_network
from wetterdienst.ui.mcp import _mark_tool_requests, structured_size
from wetterdienst.ui.restapi import app
from wetterdienst.util.response_warnings import begin_response, record_response_warning

_NOW = "2026-12-05T09:44:00+00:00"
#: the runs of MOSMIX-L of Hamburg-Fuhlsbüttel as DWD names the files of a station's directory: every 6 hours
_HOURS = [(4, 15), (4, 21), (5, 3), (5, 9)]
_RUNS = [f"https://example.com/kml/MOSMIX_L_202612{day:02d}{hour:02d}_10147.kmz" for day, hour in _HOURS]
#: the file of a DMO run of the station, which is named otherwise; one directory is served for both networks
_DMO_RUN = "https://example.com/kmz/ptp_gdmog_10147_078_1_010000.kmz"
#: the files of SWSMOS, one run holding every road station: every 6 hours
_SWSMOS_RUNS = [f"{swsmos_api._BASE_URL}/swsmos_202612{day:02d}{hour:02d}0000_opendata.csv.bz2" for day, hour in _HOURS]  # noqa: SLF001
_SWSMOS = {"provider": "dwd", "network": "swsmos", "station": "A006"}
_MOSMIX = {"provider": "dwd", "network": "mosmix", "station": "10147"}
_UNCOVERED = {"provider": "dwd", "network": "mosmix", "station": "99999"}


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    runs: list[str],
    *,
    by_station: dict[str, list[str]] | None = None,
) -> None:
    """Serve the listings of DWD: the runs of DMO and MOSMIX-L (or one set for each station) and those of SWSMOS."""
    _serve_dwd(monkeypatch, runs)
    monkeypatch.setattr(swsmos_api, "list_remote_files_fsspec", lambda *_args, **_kwargs: _SWSMOS_RUNS)
    if by_station is not None:
        # the station is the directory of the listing: `.../single_stations/<station>/kml/`
        monkeypatch.setattr(
            mosmix_api,
            "list_remote_files_fsspec",
            lambda url, *_args, **_kwargs: by_station.get(url.rstrip("/").rsplit("/", 2)[-2], []),
        )


def _runs(count: int, *, step: int = 6) -> list[str]:
    """Give the files of `count` MOSMIX-L runs, `step` hours apart, the newest at 2026-11-25 21:00 UTC."""
    first = dt.datetime(2026, 11, 25, 21, tzinfo=dt.UTC) - dt.timedelta(hours=step * (count - 1))
    return [
        f"https://example.com/kml/MOSMIX_L_{first + dt.timedelta(hours=step * index):%Y%m%d%H}_10147.kmz"
        for index in range(count)
    ]


@pytest.fixture(autouse=True)
def _every_answer_at_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every answer of this module retrieved at one time, so that two texts of one request are equal."""
    monkeypatch.setattr("wetterdienst.ui.response_metadata._retrieved_at", lambda: _NOW)


def _rest(fmt: str | None = "compact", **params: Any) -> Any:  # noqa: ANN401
    query = {**params, **({"format": fmt} if fmt else {})}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/issues", params=query)


def _tool_rest(**params: Any) -> Any:  # noqa: ANN401
    """Make the request of a tool, as the REST app gets it: the scope that says so, no more."""
    return TestClient(_mark_tool_requests(app), raise_server_exceptions=False).get("/api/v1/issues", params=params)


def _invoke(*args: str) -> Any:  # noqa: ANN401
    return CliRunner().invoke(cli, ["issues", *args])


def _tool_call(arguments: dict[str, Any]) -> Any:  # noqa: ANN401
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as session:
            return await session.call_tool("issues", arguments, raise_on_error=False)

    return asyncio.run(call())


def _python(**params: str) -> str:
    """Ask for the compact text in Python: the function of the library that the route and the command line share."""
    request = IssuesRequest(**params)
    return get_issues_compact(resolve_network(request.provider, request.network), request, Settings())


def _held_to_json(text: str, document: dict[str, Any]) -> dict[str, Any]:
    """Read the text and hold all of it to the JSON answer of the same request: the block and the runs."""
    read = issues(parse(text))
    metadata = document["metadata"]
    provider = metadata["provider"]
    assert read["issues"] == document["issues"]
    request = metadata["request"]
    assert read["provider"] == f"{provider['name_english']} ({request['provider']}/{request['network']})"
    assert read["rows"] == len(document["issues"]) == metadata["counts"]["rows"]
    assert read["counts"] == metadata["counts"]
    assert read["station"] == ",".join(metadata["request"]["stations"]["ids"])
    assert read["processing"] == metadata["processing_note"]
    assert read["attribution"] == provider["attribution"]
    assert read["source"] == provider["url"]
    assert read["license"] == f"{provider['license']['spdx_id']} {provider['license']['url']}"
    assert read["retrieved"] == dt.datetime.fromisoformat(metadata["retrieved_at"]).strftime("%Y-%m-%dT%H:%MZ")
    assert read["producer"] == {key: metadata["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (metadata["api_version"], metadata["schema_version"])
    # a warning that names stations its message does not say has them after the message, in brackets
    assert [(code, warning_parts(line)[0]) for code, line in read["warnings"]] == [
        (w["code"], w["message"]) for w in metadata["warnings"]
    ]
    return read


# --- the REST route ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "count"),
    [
        pytest.param(_MOSMIX, 4, id="mosmix-large"),
        pytest.param({**_MOSMIX, "dataset": "large"}, 4, id="mosmix-large-named"),
        pytest.param({"provider": "dwd", "network": "dmo", "station": "10147", "dataset": "icon"}, 1, id="dmo"),
        pytest.param(_SWSMOS, 4, id="swsmos"),
        pytest.param(_UNCOVERED, 0, id="uncovered-station"),
    ],
)
def test_the_text_is_the_json_of_the_same_request_field_by_field(
    monkeypatch: pytest.MonkeyPatch,
    params: dict[str, str],
    count: int,
) -> None:
    """Every run, the station, the terms, the counts and the warning of the JSON are in the text, as they are there."""
    _serve(monkeypatch, [*_RUNS, _DMO_RUN])

    response = _rest(**params)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert response.text.startswith("# wetterdienst-compact/1 issues\n")
    document = _rest("json", **params).json()
    read = _held_to_json(response.text, document)
    assert len(read["issues"]) == count


def test_what_a_model_copies_into_its_next_call_is_in_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station id, every run to the minute, the licence and the credit line: as the JSON has them."""
    _serve(monkeypatch, _RUNS)
    document = _rest("json", **_MOSMIX).json()

    text = _rest(**_MOSMIX).text

    assert "\n# station: 10147\n" in text
    rows = text.split("## issues\nissue\n")[1].split("\n\n")[0].split("\n")
    assert rows == ["2026-12-04T15:00Z", "2026-12-04T21:00Z", "2026-12-05T03:00Z", "2026-12-05T09:00Z"]
    for run, row in zip(document["issues"], rows, strict=True):
        assert dt.datetime.fromisoformat(run).strftime("%Y-%m-%dT%H:%MZ") == row
    provider = document["metadata"]["provider"]
    assert provider["license"]["url"] in text
    assert provider["attribution"] in text
    assert document["metadata"]["processing_note"] in text
    assert "\n# time: UTC\n" in text


def test_rest_and_the_cli_keep_json_as_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the tool changed its default: a request without `format` is JSON everywhere else."""
    _serve(monkeypatch, _RUNS)

    response = _rest(None, **_MOSMIX)
    via_cli = _invoke("--provider=dwd", "--network=mosmix", "--station=10147")

    assert response.headers["content-type"].startswith("application/json")
    assert list(response.json()) == ["metadata", "issues"]
    assert via_cli.exit_code == 0, via_cli.output
    assert list(json.loads(via_cli.stdout)) == ["metadata", "issues"]


def test_the_compact_answer_carries_the_headers_of_the_json_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy that reads no body knows the licence and the warnings in either format."""
    _serve(monkeypatch, _RUNS)

    as_json = _rest("json", **_UNCOVERED)
    as_text = _rest(**_UNCOVERED)

    assert as_text.headers["X-Wetterdienst-Warnings"] == as_json.headers["X-Wetterdienst-Warnings"] == "unknown-station"
    assert as_text.headers["X-Wetterdienst-License"] == as_json.headers["X-Wetterdienst-License"]


def test_a_refused_request_is_the_same_error_in_every_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """A network with no listing is a 400 and an unknown one a 404, whatever the format."""
    _serve(monkeypatch, _RUNS)
    refused = {"provider": "dwd", "network": "mosmix", "station": "10147", "lead_time": "long"}
    unknown = {"provider": "dwd", "network": "nothing", "station": "10147"}

    for fmt in ("json", "compact"):
        assert _rest(fmt, **refused).status_code == 400, fmt
        assert _rest(fmt, **unknown).status_code in {404, 422}, fmt
    # the problem document is the same, but for the id of the request
    problems = [
        {k: v for k, v in _rest(fmt, **refused).json().items() if "id" not in k and k != "instance"}
        for fmt in ("json", "compact")
    ]
    assert problems[0] == problems[1]


# --- the command line and Python ----------------------------------------------------------------------------------


@pytest.mark.parametrize("params", [_MOSMIX, _UNCOVERED], ids=["covered", "uncovered-with-a-warning"])
def test_rest_cli_and_python_write_the_same_text(monkeypatch: pytest.MonkeyPatch, params: dict[str, str]) -> None:
    """The same bytes from the route, the command and the function of Python, the warnings of the call included."""
    _serve(monkeypatch, _RUNS)

    rest = _rest(**params).text
    via_cli = _invoke(*(f"--{key}={value}" for key, value in params.items()), "--format=compact")
    python = _python(**params)

    assert via_cli.exit_code == 0, via_cli.output
    assert via_cli.stdout == rest == python
    assert rest.endswith("\n")
    assert not rest.endswith("\n\n")
    assert ("# warning unknown-station: " in rest) == (params is _UNCOVERED)


def test_python_carries_its_own_warnings_and_not_those_of_another_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """A warning recorded for an earlier answer of the process is not in the text of a call that has none of its own."""
    _serve(monkeypatch, _RUNS)
    begin_response()
    record_response_warning("some-earlier-warning", "an answer of another request had this")

    text = _python(**_MOSMIX)

    assert "some-earlier-warning" not in text
    assert "\n# warnings: none\n" in text
    # and the one the call itself raises is in it
    assert "# warning unknown-station: " in _python(**_UNCOVERED)


def test_the_cli_lists_the_text_in_its_help_and_refuses_a_format_it_does_not_render() -> None:
    """`--format` of `issues` is json or compact; nothing else is offered, so nothing else is accepted."""
    helped = CliRunner().invoke(cli, ["issues", "--help"]).output
    assert "compact" in helped
    refused = _invoke("--provider=dwd", "--network=mosmix", "--station=10147", "--format=csv")
    assert refused.exit_code != 0
    assert "Invalid value for '--format'" in refused.output


def test_the_cli_names_a_mistake_as_it_does_for_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A DMO-only option on MOSMIX is the command line's mistake in one line, whatever the format."""
    _serve(monkeypatch, _RUNS)
    arguments = ("--provider=dwd", "--network=mosmix", "--station=10147", "--lead-time=long")

    as_compact = _invoke(*arguments, "--format=compact")
    as_json = _invoke(*arguments)

    assert as_compact.exit_code == as_json.exit_code != 0
    assert as_compact.output == as_json.output


def test_the_openapi_document_offers_the_text_where_it_is_answered() -> None:
    """`issues` lists `compact` and declares its media type; the JSON stays the default."""
    operation = app.openapi()["paths"]["/api/v1/issues"]["get"]

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["format"]["schema"]["enum"] == ["json", "compact"]
    assert parameters["format"]["schema"]["default"] == "json"
    content = operation["responses"]["200"]["content"]
    assert COMPACT_MEDIA_TYPE in content
    assert "application/json" in content


# --- MCP --------------------------------------------------------------------------------------------------------------


def test_a_tool_answers_the_text_without_a_format_and_json_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default of the tool is the text (GH-4622): the content and the structured content; `format=json` is JSON."""
    _serve(monkeypatch, _RUNS)

    default = _tool_call(_MOSMIX)
    text = _tool_call({**_MOSMIX, "format": "compact"})
    as_json = _tool_call({**_MOSMIX, "format": "json"})

    assert not default.is_error, default.content
    rest = _rest(**_MOSMIX).text
    # the structured content is the one key `result` and nothing besides, whose text is the body of the route
    assert default.structured_content == {"result": rest}
    assert default.content[0].text == rest
    assert text.structured_content == default.structured_content
    assert not as_json.is_error, as_json.content
    document = _rest("json", **_MOSMIX).json()
    assert as_json.structured_content == {"result": document}
    _held_to_json(default.content[0].text, document)


def test_a_tool_that_asks_for_json_gets_the_json_of_the_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """`format=json` is the JSON of REST, the keys and the runs the same, in the `result` of the structured content."""
    _serve(monkeypatch, _RUNS)

    result = _tool_call({**_MOSMIX, "format": "json"})

    assert list(result.structured_content) == ["result"]
    body = result.structured_content["result"]
    assert list(body) == ["metadata", "issues"]
    assert body["issues"] == _rest("json", **_MOSMIX).json()["issues"]
    assert len(body["issues"]) == 4


def test_the_tool_schema_offers_the_text_as_its_default() -> None:
    """The format is an enum of the two, with the default and a short description; the REST route keeps json."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def listed() -> dict[str, Any]:
        async with Client(build_mcp_server(app)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    tool = asyncio.run(listed())["issues"]
    schema = tool.input_schema["properties"]["format"]
    assert schema["enum"] == ["json", "compact"]
    assert schema["default"] == "compact"
    assert schema["description"] == "Default of this tool: compact; pass json only when the JSON is needed."
    description = " ".join((tool.description or "").split())
    assert description.endswith("Answers compact text (a table `issues`) by default; format=json for the JSON.")
    rest = {p["name"]: p for p in app.openapi()["paths"]["/api/v1/issues"]["get"]["parameters"]}
    assert rest["format"]["schema"]["default"] == "json"


def test_a_tool_request_without_a_format_is_the_text_and_one_that_asks_for_json_is_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The route decides by the scope of the request: the tool's marker, and no `format` given."""
    _serve(monkeypatch, _RUNS)

    assert _tool_rest(**_MOSMIX).headers["content-type"].startswith(COMPACT_MEDIA_TYPE)
    assert _tool_rest(**_MOSMIX, format="json").headers["content-type"].startswith("application/json")
    assert _rest(None, **_MOSMIX).headers["content-type"].startswith("application/json")


# --- the budget -------------------------------------------------------------------------------------------------------


def test_a_tool_answer_is_not_cut_because_no_answer_of_issues_comes_near_the_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """1,000 runs (about six weeks of hourly ones, 20 times the longest listing of DWD today) fit in both formats.

    This guards the size of a run and of the header against growth in the text, so that the tool's answer has no cut and
    no `answer-truncated`. It does not know how long DWD's listings will grow: the largest are about 48 runs today
    (MOSMIX-S, MOSMIX-SNOW, SWSMOS), and a listing that grows past the budget makes the cut a decision. The compact text
    holds about 1.9 times as many runs in the budget as the JSON does (19 and 35 characters a run).
    """
    _serve(monkeypatch, _runs(1000, step=1))

    text = _tool_rest(**_MOSMIX)
    as_json = _tool_rest(**_MOSMIX, format="json")

    assert len(issues(parse(text.text))["issues"]) == 1000
    assert len(as_json.json()["issues"]) == 1000
    assert "answer-truncated" not in text.text
    assert "answer-truncated" not in as_json.text
    assert structured_size(COMPACT_MEDIA_TYPE, text.text, {}) < ANSWER_BUDGET
    assert len(json.dumps({"result": as_json.json()}, separators=(",", ":"), ensure_ascii=False)) < ANSWER_BUDGET


@pytest.mark.parametrize(
    ("count", "in_json", "in_text"),
    [(0, 1254, 656), (8, 1533, 808), (24, 2094, 1114), (100, 4755, 2560), (1000, 36256, 19662)],
)
def test_the_sizes_the_docs_name_are_those_of_the_stub(
    monkeypatch: pytest.MonkeyPatch, count: int, in_json: int, in_text: int
) -> None:
    """`docs/usage/compact.md` measures a stub of MOSMIX-L runs every 6 hours, in the characters a client receives."""
    _serve(monkeypatch, _runs(count))

    as_json = _tool_rest(**_MOSMIX, format="json").json()
    text = _tool_rest(**_MOSMIX).text

    assert len(json.dumps({"result": as_json}, separators=(",", ":"), ensure_ascii=False)) == in_json
    assert structured_size(COMPACT_MEDIA_TYPE, text, {}) == in_text


def test_the_text_of_the_docs_is_the_text_of_the_eight_runs_of_the_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """The example of `docs/usage/compact.md` (the benchmark case): its rows, from the first to the last."""
    _serve(monkeypatch, _runs(8))

    text = _rest(**_MOSMIX).text

    rows = text.split("## issues\nissue\n")[1].split("\n\n")[0].split("\n")
    assert rows == [
        "2026-11-24T03:00Z",
        "2026-11-24T09:00Z",
        "2026-11-24T15:00Z",
        "2026-11-24T21:00Z",
        "2026-11-25T03:00Z",
        "2026-11-25T09:00Z",
        "2026-11-25T15:00Z",
        "2026-11-25T21:00Z",
    ]
    assert (
        "\n# station: 10147\n# counts: stations=1 rows=8\n# api_version: 1\n# schema_version: 1\n# warnings: none\n"
        in text
    )
    assert text.endswith("\n# end rows=8\n")


def test_each_station_has_the_runs_of_its_own_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    """MOSMIX-L has a directory for each station: the answer of a station is that listing, in the JSON and the text."""
    listings = {
        "10147": _runs(4),
        "01001": _runs(2, step=12),
        "01025": _runs(1),
    }
    _serve(monkeypatch, [], by_station=listings)

    for station, files in listings.items():
        params = {**_MOSMIX, "station": station}
        document = _rest("json", **params).json()
        read = _held_to_json(_rest(**params).text, document)
        assert read["station"] == station
        assert len(read["issues"]) == len(files)
        expected = [dt.datetime.strptime(url.split("_")[-2], "%Y%m%d%H").replace(tzinfo=dt.UTC) for url in files]
        assert [dt.datetime.fromisoformat(run) for run in read["issues"]] == expected
    # the three listings are three different answers
    assert len({tuple(_rest("json", **{**_MOSMIX, "station": s}).json()["issues"]) for s in listings}) == 3
