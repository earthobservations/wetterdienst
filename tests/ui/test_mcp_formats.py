# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Every format an MCP tool advertises comes back as a valid answer, and the row limit names what helps (GH-3464).

The tools are the routes of the REST API run in process. FastMCP reads a route's answer as JSON: a text body (csv,
ndjson) it passed on without structured content, which the output schema of the tool refuses ("has an output schema
but did not return structured content"). And the refusal of a row limit told an assistant to use `format=ndjson` or
`format=csv`, which it could not. No tool answers a chart (GH-4318, GH-4453), so none answers an image either
(GH-4450).


`format=csv`, which it could not. No tool answers a chart (GH-4318), so none answers an image either (GH-4453).

Offline: the selection of the stations and the reader are stood in for, as in `test_operations.py`.

Building a server and opening a session is most of what a call costs, so a test makes all of its calls in one session.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import TYPE_CHECKING, Any

import pytest

pytest.importorskip("fastmcp")
pytest.importorskip("jsonschema")

import jsonschema
from fastapi import FastAPI, Response
from fastmcp import Client
from mcp_types import TextContent

from tests.ui.test_operations import _VALUES, _no_ambient_settings, _selection_of  # noqa: F401
from tests.ui.test_restapi import _stub_stream, _values_result_of_shape
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.model.processing_note import PROCESSING_NOTE
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import _TOOL_NAMES, _mark_tool_requests, _report_of, _sentence_of, build_mcp_server

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from fastmcp.tools import ToolResult

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


#: what each format of a listing comes back as through a tool (a chart is no format of a tool, GH-4318)
_BLOCK_OF_FORMAT: dict[str, type] = {
    "json": TextContent,
    "geojson": TextContent,
    "csv": TextContent,
    "ndjson": TextContent,
    "compact": TextContent,
}


def _calls(
    app: FastAPI, calls: Sequence[tuple[str, Mapping[str, Any]]]
) -> list[tuple[ToolResult, dict[str, Any] | None]]:
    """Make the calls on one server built from `app`, in one session; give each result with its tool's output schema."""

    async def call() -> list[tuple[ToolResult, dict[str, Any] | None]]:
        async with Client(build_mcp_server(app)) as client:
            schemas = {tool.name: tool.output_schema for tool in await client.list_tools()}
            answers = []
            for tool, arguments in calls:
                result = await client.call_tool(tool, dict(arguments), raise_on_error=False)
                answers.append((result, schemas[tool]))
            return answers

    return asyncio.run(call())


def _call(app: FastAPI, tool: str, arguments: Mapping[str, Any]) -> tuple[ToolResult, dict[str, Any] | None]:
    """Call a tool of the server built from `app`; give the result and the output schema the tool declares."""
    return _calls(app, [(tool, arguments)])[0]


def _every_format(tool: str, arguments: Mapping[str, Any]) -> tuple[dict[str, ToolResult], dict[str, Any] | None]:
    """Call a tool of the real app in each format its input schema offers, in one session.

    Gives the results by format and the output schema of the tool.
    """

    async def call() -> tuple[dict[str, ToolResult], dict[str, Any] | None]:
        async with Client(build_mcp_server(restapi.app)) as client:
            listed = next(t for t in await client.list_tools() if t.name == tool)
            formats = listed.input_schema["properties"]["format"]["enum"]
            answers = {}
            for fmt in formats:
                answers[fmt] = await client.call_tool(tool, {**arguments, "format": fmt}, raise_on_error=False)
            return answers, listed.output_schema

    return asyncio.run(call())


def _warn_then_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have the reader raise a warning of the response before it gives its values."""
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415
    from wetterdienst.util.response_warnings import warn_response  # noqa: PLC0415

    def query(_reader: object) -> Any:  # noqa: ANN401
        warn_response(restapi.log, "station-skipped", "station 00002 is skipped")
        yield _values_result_of_shape("long")

    monkeypatch.setattr(DwdObservationRequest._values, "query", query)  # noqa: SLF001


@pytest.mark.parametrize("tool", ["values", "stations"])
def test_a_tool_that_advertises_a_format_answers_in_it(tool: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each format of `values` and `stations` is an answer without an error whose structured content fits the schema.

    And it says whose data it is: the licence and the attribution, which REST sends in headers for the formats that
    have no body for the `metadata` block, and, for `values`, the warning the reader raised.
    """
    # the stand-in's record is long, with no window: more rows than the default limit of an answer, not the subject
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "500000")
    _stub_stream(monkeypatch, [_values_result_of_shape("long")])
    arguments = {**_VALUES, "parameters": "daily/climate_summary/temperature_air_mean_2m"}
    if tool == "stations":
        arguments = {key: value for key, value in arguments.items() if key != "stations"} | {"all": True}
    else:
        _warn_then_answer(monkeypatch)

    answers, schema = _every_format(tool, arguments)

    # every format the tool offers is answered (`answers` is read from its schema), and these are all it offers: the
    # formats of a chart are REST's alone (GH-4318), so what a tool offers is data; `values` and `stations` have the
    # compact text too (GH-4445, GH-4513)
    assert {"json", "geojson", "csv", "ndjson", *({"compact"} if tool in ("values", "stations") else set())} == set(
        answers
    )
    for fmt, result in answers.items():
        assert not result.is_error, (fmt, result.content)
        assert isinstance(result.content[0], _BLOCK_OF_FORMAT[fmt]), fmt
        assert result.structured_content is not None, fmt
        jsonschema.validate(result.structured_content, schema)
        told = json.dumps(result.structured_content)
        assert "CC-BY-4.0" in told, fmt
        if tool == "values":
            assert "station-skipped" in told, fmt
        if fmt == "compact":
            # the licence, the credit line, the processing note and the warnings are the header of the text itself
            assert "# attribution: Source: Deutscher Wetterdienst" in told, fmt
            assert "# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/" in told, fmt
            assert f"# processing: {PROCESSING_NOTE}" in told, fmt
            if tool == "values":
                assert "# warning station-skipped: station 00002 is skipped" in told, fmt
            assert "The answer is" not in told, fmt
            assert result.structured_content["result"] == result.content[0].text, fmt
            assert result.meta["wetterdienst"]["license"] == "CC-BY-4.0", fmt
        elif fmt not in ("json", "geojson"):
            assert "Attribution: " in told, fmt
            assert result.meta["wetterdienst"]["license"] == "CC-BY-4.0", fmt
            # the `Link` header of the answer is carried, and the sentence names the terms
            assert result.meta["wetterdienst"]["license_url"] == "https://creativecommons.org/licenses/by/4.0/", fmt
            assert "(https://creativecommons.org/licenses/by/4.0/)" in told, fmt
            # what wetterdienst did to the data is carried the same way, from the `X-Wetterdienst-Processing` header
            assert result.meta["wetterdienst"]["processing_note"] == PROCESSING_NOTE, fmt
            assert PROCESSING_NOTE in told, fmt
            if tool == "values":
                assert result.meta["wetterdienst"]["warnings"] == ["station-skipped"], fmt


def _tools_that_offer(fmt: str) -> list[dict[str, Any]]:
    """Give the input schemas of the tools of the real server that offer `fmt`."""

    async def tools() -> list[Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    return [
        {"name": tool.name, "schema": tool.input_schema, "output": tool.output_schema}
        for tool in asyncio.run(tools())
        if fmt in tool.input_schema.get("properties", {}).get("format", {}).get("enum", ())
    ]


def _argument_for(schema: dict[str, Any]) -> Any:  # noqa: ANN401
    """Give a value that a property of an input schema takes, for the arguments a tool requires."""
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind is None:
        kind = next(option["type"] for option in schema["anyOf"] if option.get("type") not in (None, "null"))
    return {"string": "x", "integer": 1, "number": 1.0, "boolean": True, "array": ["x"], "object": {}}[kind]


#: the media type each text format is answered in
_TEXT_FORMATS = [
    ("csv", "text/csv"),
    ("ndjson", "application/x-ndjson"),
]


@pytest.mark.parametrize(("fmt", "media_type"), _TEXT_FORMATS)
def test_the_body_of_data_reaches_a_client_that_reads_the_structured_content_alone(fmt: str, media_type: str) -> None:
    """Every tool that offers csv or ndjson has the body in the structured content, and in the content block (GH-4017).

    Claude Code hands the model the structured content of a result that has some, and not the content blocks, so a
    sentence about the csv there (and the csv in the block) left the model with a notice and no rows. The REST app
    is stood in for by one that answers every route with the same body, so what is held is the transport of each
    tool.
    """
    body = "station_id,name\n01048,Dresden-Klotzsche\n02564,Kiel-Holtenau\n"
    stand_in = FastAPI()
    stand_in.openapi = restapi.app.openapi  # ty: ignore[invalid-assignment]

    @stand_in.api_route("/{path:path}", methods=["GET"])
    def answer(path: str) -> Response:  # noqa: ARG001
        return Response(body, media_type=media_type, headers={"X-Wetterdienst-License": "CC-BY-4.0"})

    offering = _tools_that_offer(fmt)
    assert {"values", "stations"} <= {t["name"] for t in offering}
    calls = [
        (
            tool["name"],
            {
                name: _argument_for(tool["schema"]["properties"][name])
                for name in tool["schema"].get("required", ())
                if name != "format"
            }
            | {"format": fmt},
        )
        for tool in offering
    ]

    for (result, schema), (tool, _) in zip(_calls(stand_in, calls), calls, strict=True):
        assert not result.is_error, (tool, result.content)
        assert result.content[0].text == body, tool
        if schema is None:
            continue
        jsonschema.validate(result.structured_content, schema)
        told = result.structured_content["result"]
        assert "Licence: CC-BY-4.0." in told, tool
        assert told.endswith(f"\n\n{body}"), tool
        assert "and follows below" in told, tool
        assert "sent as" not in told, tool


def test_each_kind_of_body_arrives_as_its_own_content(monkeypatch: pytest.MonkeyPatch) -> None:
    """Text is the content of the result as the REST API sends it, and csv and ndjson follow the sentence structured.

    A json answer stays structured. Data (csv, ndjson) is repeated in the structured content.
    """
    # the stand-in's record is long, with no window: more rows than the default limit of an answer, not the subject
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "500000")
    _stub_stream(monkeypatch, [_values_result_of_shape("long")])

    (csv, _), (ndjson, _), (json_, _) = _calls(
        restapi.app, [("values", {**_VALUES, "format": fmt}) for fmt in ("csv", "ndjson", "json")]
    )

    assert csv.content[0].text.splitlines()[0].startswith("station_id,resolution,")
    assert csv.content[0].text.splitlines()[1].startswith("01048,daily,")
    # the rows follow the sentence, for a client that hands the model the structured content alone (GH-4017)
    assert csv.structured_content["result"].endswith(f"\n\n{csv.content[0].text}")
    assert ndjson.structured_content["result"].endswith(f"\n\n{ndjson.content[0].text}")
    assert csv.structured_content["result"].startswith(
        f"The answer is text/csv ({len(csv.content[0].text.encode()):,} bytes) and follows below "
        "(it is also the text content of this result)."
    )
    lines = ndjson.content[0].text.splitlines()
    assert '"metadata"' in lines[0]
    assert lines[-1].startswith('{"end"')
    assert json_.structured_content["result"]["values"][0]["station_id"] == "01048"


#: the formats a tool answers, and the media types the REST API answers them in: what the transport carries
_DATA_FORMATS = {"json", "geojson", "csv", "ndjson", "compact"}
_DATA_MEDIA_TYPES = {"application/json", "text/csv", "application/x-ndjson", COMPACT_MEDIA_TYPE}


def _formats_of(schema: dict[str, Any]) -> set[str]:
    """Give the formats a tool's input schema offers, which must be said as an enum of the argument itself.

    The refusal of a format the tool does not offer reads that enum (`ui.mcp._refused_formats`). An argument that
    says its formats another way (a nullable one is an `anyOf` of the enum and `null`) has none there, and a tool
    made so would refuse nothing: it fails here instead.
    """
    argument = schema.get("properties", {}).get("format")
    if argument is None:
        return set()
    assert "enum" in argument, f"the format of a tool is not an enum of its own, so no format is refused: {argument}"
    return set(argument["enum"])


def test_a_format_that_is_not_an_enum_of_its_own_is_found() -> None:
    """A nullable format (an `anyOf`, as pydantic writes `Literal[...] | None`) fails the check of the formats."""
    nullable = {"properties": {"format": {"anyOf": [{"enum": ["json", "png"], "type": "string"}, {"type": "null"}]}}}

    with pytest.raises(AssertionError, match="not an enum of its own"):
        _formats_of(nullable)
    assert _formats_of({"properties": {"format": {"enum": ["json", "csv"], "type": "string"}}}) == {"json", "csv"}
    assert _formats_of({"properties": {}}) == set()


def test_the_formats_the_tools_offer_are_answered_as_data() -> None:
    """Every `format` of every tool is one of the four data formats, and each is answered as JSON, csv or ndjson.

    What this holds is the offer, not the answers: a chart format (html, png, jpg, webp, svg, pdf) is no format of a
    tool, and a call that gives one, by `format` or inside an object for another argument, is refused before its route
    is called (GH-4318, GH-4453; `test_mcp_slim_schemas.py`, `test_mcp_object_argument.py`). The transport carries
    csv and ndjson as text and answers an error for any other 2xx that is not JSON (`ui.mcp._carry_bodies_as_json`),
    so no tool answers an image, a pdf or markup and none of them is built as content (GH-4450).
    """

    async def tools() -> list[Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    offered = set()
    for tool in asyncio.run(tools()):
        formats = _formats_of(tool.input_schema)
        assert formats <= _DATA_FORMATS, tool.name
        offered |= formats

    assert offered == _DATA_FORMATS
    # the media type the REST API answers each of them in: JSON where none is named
    assert {restapi._MEDIA_TYPES.get(fmt, "application/json") for fmt in offered} == _DATA_MEDIA_TYPES  # noqa: SLF001


def test_no_route_a_tool_is_made_from_declares_a_2xx_that_is_not_data() -> None:
    """The OpenAPI document of the REST API declares JSON, csv or ndjson for every 2xx of the routes of the tools.

    That is what the document says; a route answers what it is not declared to (a chart format has no entry in it), so
    it holds no more than the declarations. The transport's own guard and the refusals of the arguments hold the rest.
    """
    operations = [
        (path, operation)
        for path, item in restapi.app.openapi()["paths"].items()
        for operation in item.values()
        if isinstance(operation, dict) and operation.get("operationId") in _TOOL_NAMES
    ]

    assert len(operations) == len(_TOOL_NAMES)
    for path, operation in operations:
        for status, response in operation["responses"].items():
            if status.startswith("2"):
                assert set(response.get("content", {})) <= _DATA_MEDIA_TYPES, (path, status)


def test_every_tool_with_a_format_that_is_no_json_admits_a_string_for_it() -> None:
    """The structured content of such an answer is a sentence, which the output schema of the tool has to admit.

    The tools of the other routes (`interpolate`, `summarize`, `alerts`) are checked by their schema:
    their routes have the `str` of csv in the response model, as `values` has.
    """

    async def tools() -> list[Any]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    checked = []
    for tool in asyncio.run(tools()):
        formats = set(tool.input_schema.get("properties", {}).get("format", {}).get("enum", ()))
        if not formats - {"json", "geojson"}:
            continue
        checked.append(tool.name)
        if tool.output_schema is not None:
            jsonschema.validate({"result": "a sentence"}, tool.output_schema)
    assert {"values", "stations", "interpolate", "summarize", "alerts"} <= set(checked)


def _app_with_answers() -> FastAPI:
    """Build a REST app with a route that declares no output schema.

    It answers what `format` names, to try the transport on each kind of answer.
    """
    app = FastAPI()
    answers = {
        "csv": lambda: Response(b"a,b\n1,2\n", media_type="text/csv"),
        "ndjson": lambda: Response(b'{"a": 1}\n', media_type="application/x-ndjson"),
        "licensed_csv": lambda: Response(
            b"a,b\n1,2\n",
            media_type="text/csv",
            headers={
                "X-Wetterdienst-License": "CC-BY-4.0",
                "Link": "<https://creativecommons.org/licenses/by/4.0/>; rel=license",
                "X-Wetterdienst-Attribution": "Deutscher%20Wetterdienst",
            },
        ),
        "plain_4xx": lambda: Response(b"nope", status_code=400, media_type="text/plain"),
        "no_content_type": lambda: Response(b'{"a": 1}'),
        "geo_json": lambda: Response(b'{"type": "FeatureCollection"}', media_type="application/geo+json"),
        "latin1": lambda: Response(b"caf\xe9", headers={"content-type": "text/csv; charset=latin-1"}),
        "broken_utf8": lambda: Response(b"a\xffb", media_type="text/csv"),
        "unknown_charset": lambda: Response(b"abc", headers={"content-type": "text/csv; charset=nonsense"}),
    }

    @app.get("/api/glossary", response_class=Response)
    def glossary(format: str) -> Response:  # noqa: A002
        return answers[format]()

    return app


def test_the_transport_carries_what_is_not_json_and_leaves_the_rest_alone() -> None:
    """Without an output schema the body is the content alone; a failure, JSON and a body of no type are as they were.

    A text body is decoded with the charset of its media type, and none that is invalid or unknown is an error.
    """
    names = [
        "csv",
        "ndjson",
        "licensed_csv",
        "plain_4xx",
        "no_content_type",
        "geo_json",
        "latin1",
        "broken_utf8",
        "unknown_charset",
    ]

    answers = _calls(_app_with_answers(), [("glossary", {"format": name}) for name in names])
    (csv, schema), (ndjson, _), (licensed, _) = answers[:3]
    (refused, _), (typeless, _), (geo, _), (latin1, _), (broken, _), (unknown, _) = answers[3:]

    assert schema is None
    assert not csv.is_error
    assert csv.content[0].text == "a,b\n1,2\n"
    assert csv.structured_content is None
    assert not ndjson.is_error
    assert ndjson.content[0].text == '{"a": 1}\n'
    # a csv has no `metadata` block, so its report is what the headers of the route say (GH-3581)
    report = licensed.meta["wetterdienst"]
    assert report["license"] == "CC-BY-4.0"
    assert report["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert report["attribution"] == "Deutscher Wetterdienst"
    # a 400 in text is the tool's error, with the text of the answer and not the envelope
    assert refused.is_error
    assert "400" in refused.content[0].text
    assert "nope" in refused.content[0].text
    assert "x-wetterdienst-body" not in refused.content[0].text
    # nothing says it is not JSON, so FastMCP reads it as it always did
    assert not typeless.is_error
    assert typeless.structured_content == {"a": 1}
    # `application/geo+json` is JSON, not a binary body
    assert not geo.is_error
    assert geo.structured_content == {"type": "FeatureCollection"}
    for result, text in ((latin1, "caf\xe9"), (broken, "a�b"), (unknown, "abc")):
        assert not result.is_error
        assert result.content[0].text == text


def _headers(attribution: str, link: str) -> dict[str, str]:
    """Write the headers of an answer as `response_headers` does: text percent-encoded, the names in lower case."""
    from wetterdienst.ui.response_metadata import _header_text  # noqa: PLC0415

    return {
        "x-wetterdienst-license": _header_text("Licence Ouverte v2.0 (Etalab) é"),
        "link": link,
        "x-wetterdienst-attribution": _header_text(attribution),
        "x-wetterdienst-warnings": "station-skipped, parameter-without-rows",
    }


def test_the_report_and_the_sentence_read_what_the_headers_write() -> None:
    """The licence with its URL (the first Link, a deprecation's after it), the attribution and the warnings."""
    link = (
        '<https://www.etalab.gouv.fr/licence>; rel="license", '
        '<https://wetterdienst.eobs.org/api/v1/values>; rel="successor-version"'
    )

    report = _report_of(_headers("© Météo-France", link))

    assert report == {
        "license": "Licence Ouverte v2.0 (Etalab) é",
        "license_url": "https://www.etalab.gouv.fr/licence",
        "attribution": "© Météo-France",
        "warnings": ["station-skipped", "parameter-without-rows"],
    }
    assert _sentence_of("text/csv", 1234, report) == (
        "The answer is text/csv (1,234 bytes) and follows below (it is also the text content of this result). "
        "Licence: Licence Ouverte v2.0 (Etalab) é (https://www.etalab.gouv.fr/licence). "
        "Attribution: © Météo-France. Warnings: station-skipped, parameter-without-rows."
    )


def test_an_attribution_that_ends_in_a_period_does_not_get_a_second() -> None:
    """IMGW's attribution ends in a period, which the sentence's own is not added to."""
    report = _report_of(_headers("Source: IMGW-PIB.", '<https://example.org/licence>; rel="license"'))

    assert "Attribution: Source: IMGW-PIB. Warnings" in _sentence_of("text/csv", 1, report)


def test_an_answer_without_a_licence_or_warnings_has_a_plain_sentence() -> None:
    """A report that is empty adds nothing to the sentence."""
    assert _report_of({}) == {}
    assert _sentence_of("text/csv", 3, {}) == (
        "The answer is text/csv (3 bytes) and follows below (it is also the text content of this result)."
    )


def test_the_sentence_of_a_repeated_body_says_it_follows_and_does_not_send_a_reader_to_a_block() -> None:
    """A reader of the structured content alone is told the answer follows, not that it was sent as content."""
    sentence = _sentence_of("text/csv", 1234, {"license": "CC-BY-4.0"})

    assert sentence == (
        "The answer is text/csv (1,234 bytes) and follows below (it is also the text content of this result). "
        "Licence: CC-BY-4.0."
    )


def test_the_tool_wrapper_sets_vega_to_the_cdn_for_its_request_only() -> None:
    """The handler sees the CDN, and the caller's context has the default again once the request is done."""
    import httpx2  # noqa: PLC0415

    from wetterdienst.io.export import HTML_INLINE  # noqa: PLC0415

    app = FastAPI()
    seen: list[bool] = []

    @app.get("/page")
    def page() -> dict[str, str]:
        seen.append(HTML_INLINE.get())
        return {}

    async def request() -> bool:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=_mark_tool_requests(app)), base_url="http://t"
        ) as client:
            await client.get("/page")
        return HTML_INLINE.get()

    after = asyncio.run(request())

    assert seen == [False]
    assert after is True


# --- an answer that fails is a tool error, not a short answer ------------------------------------------------------


def test_a_failure_while_collecting_is_a_tool_error_not_a_partial_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tool's body is built before the response begins, so a station that fails fails the call.

    A stream answered 200 and was cut: through a tool that was a successful, complete-looking answer.
    """
    record = _selection_of(2)
    _stub_stream(monkeypatch, [_values_result_of_shape("long")], error=RuntimeError("boom"), stations_df=record)

    answers = _calls(
        restapi.app, [("values", {**_VALUES, "stations": "00000,00001", "format": fmt}) for fmt in ("csv", "ndjson")]
    )

    assert all(result.is_error for result, _ in answers)


def test_a_timeout_while_collecting_is_a_tool_error_that_names_no_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request that outlasts the timeout is a 504 through a tool in csv too, without the advice to stream."""
    import time  # noqa: PLC0415

    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    # the stand-in's record is long, with no window: more rows than the default limit of an answer, not the subject
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "500000")
    # the two requests are of as many rows as the budget has: the second would wait for the first, and be told so
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS_IN_FLIGHT", "0")
    _stub_stream(monkeypatch, [_values_result_of_shape("long")])
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.3")

    woke = []

    def slow(_reader: object) -> Any:  # noqa: ANN401
        time.sleep(1.5)
        woke.append(1)
        yield _values_result_of_shape("long")

    monkeypatch.setattr(DwdObservationRequest._values, "query", slow)  # noqa: SLF001

    answers = _calls(restapi.app, [("values", {**_VALUES, "format": fmt}) for fmt in ("csv", "ndjson")])

    for result, _ in answers:
        assert result.is_error
        text = result.content[0].text
        assert "request timeout of 0.3 seconds" in text
        for streaming in ("ndjson", "csv", "stream"):
            assert streaming not in text

    # a request that timed out is abandoned, not stopped: its thread is still in `slow`, or has not reached it yet.
    # The reader is put back when the test ends, and a thread that reaches it then reads DWD's server, which the
    # next test is failed for (the guard of the network). Wait until both are past it
    deadline = time.monotonic() + 15
    while len(woke) < len(answers) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(woke) == len(answers)


# --- the refusal of a row limit -----------------------------------------------------------------------------------


def _over_the_row_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "1000")
    record = _selection_of(1, start=dt.datetime(1950, 1, 1, tzinfo=dt.UTC), end=dt.datetime(2020, 1, 1, tzinfo=dt.UTC))
    _stub_stream(monkeypatch, [_values_result_of_shape("long")], stations_df=record)


def test_a_tool_is_held_to_the_rows_limit_in_every_format_and_told_what_works(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tool answers one body: json, csv and ndjson over `rows` are refused, csv and ndjson being under `stream_rows`.

    It is told a shorter window, fewer parameters or fewer stations, and not to stream (GH-3464).
    """
    _over_the_row_limit(monkeypatch)

    answers = _calls(restapi.app, [("values", {**_VALUES, "format": fmt}) for fmt in ("json", "csv", "ndjson")])

    for result, _ in answers:
        assert result.is_error
        text = result.content[0].text
        assert "more than the 1,000 this server sends as one answer" in text
        assert "Ask for a shorter `timestamp` window, fewer `parameters` or fewer stations." in text
        for streaming in ("ndjson", "csv", "stream"):
            assert streaming not in text


def test_a_tool_is_held_to_the_rows_limit_in_the_compact_format_as_in_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The text is one body held to `rows`, asked for by name or by default, with the same refusal (GH-4445)."""
    _over_the_row_limit(monkeypatch)
    by_name = {**_VALUES, "format": "compact"}
    by_default = {key: value for key, value in _VALUES.items() if key != "format"}

    answers = _calls(restapi.app, [("values", by_name), ("values", by_default)])
    asked_as_json = _calls(restapi.app, [("values", {**_VALUES, "format": "json"})])

    for result, _ in answers:
        assert result.is_error
        text = result.content[0].text
        assert "more than the 1,000 this server sends as one answer" in text
        assert "Ask for a shorter `timestamp` window, fewer `parameters` or fewer stations." in text
        for streaming in ("ndjson", "csv", "stream"):
            assert streaming not in text
    assert answers[0][0].content[0].text == answers[1][0].content[0].text == asked_as_json[0][0].content[0].text


def test_the_stations_tool_is_held_to_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing through a tool is one body too: over `rows` it is refused in csv and ndjson, saying what works."""
    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "10")
    _stub_stream(monkeypatch, [_values_result_of_shape("long")], stations_df=_selection_of(80))
    arguments = {key: value for key, value in _VALUES.items() if key != "stations"} | {"all": True}

    answers = _calls(restapi.app, [("stations", {**arguments, "format": fmt}) for fmt in ("csv", "ndjson")])

    for result, _ in answers:
        assert result.is_error
        # a listing may have five times the rows of readings (a row of it is a station)
        assert "more than the 50 this server sends as one answer" in result.content[0].text
        for word in ("ndjson", "csv", "stream"):
            assert word not in result.content[0].text


@pytest.mark.parametrize("fmt", ["csv", "ndjson"])
def test_a_stream_over_http_is_held_to_stream_rows_still(monkeypatch: pytest.MonkeyPatch, fmt: str) -> None:
    """REST keeps streaming csv and ndjson up to `stream_rows`."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    _over_the_row_limit(monkeypatch)

    response = TestClient(restapi.app, raise_server_exceptions=False).get(
        "/api/v1/values", params={**_VALUES, "format": fmt}
    )

    assert response.status_code == 200


def test_the_timeout_through_a_tool_does_not_advise_a_stream() -> None:
    """The 504 text names a stream for REST and not for a tool."""
    from wetterdienst.ui.middleware import timeout_detail  # noqa: PLC0415

    assert "format=ndjson or csv" in timeout_detail(30)
    tool = timeout_detail(30, tool=True)
    assert "a shorter `timestamp` window, fewer stations or parameters." in tool
    assert "ndjson" not in tool
    assert "csv" not in tool


def test_the_refusal_over_http_still_advises_the_stream_and_keeps_its_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    """REST and CLI keep their advice, and the problem keeps `limit`, `maximum` and `requested`."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    _over_the_row_limit(monkeypatch)

    response = TestClient(restapi.app, raise_server_exceptions=False).get("/api/v1/values", params=_VALUES)

    body = response.json()
    assert (body["limit"], body["maximum"]) == ("rows", 1000)
    assert body["requested"] > 1000
    assert "or use `format=ndjson` or `format=csv`" in body["detail"]


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_the_point_tools_are_told_a_window_or_fewer_parameters_only(tool: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """`interpolate` and `summarize` name no stations and offer no stream: the refusal says what they take (GH-3576)."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    monkeypatch.setenv("WD_RESTAPI_MAX_ROWS", "100")
    arguments = {
        "provider": "dwd",
        "network": "observation",
        "parameters": "daily/climate_summary/temperature_air_mean_2m",
        "station": "01048",
        "timestamp": "2000/2020",
    }

    result, _ = _call(restapi.app, tool, arguments)
    response = TestClient(restapi.app, raise_server_exceptions=False).get(f"/api/v1/{tool}", params=arguments)

    expected = "Ask for a shorter `timestamp` window or fewer `parameters`."
    assert result.is_error
    text = result.content[0].text
    assert "more than the 100 this server sends as one answer" in text
    assert expected in text
    assert response.status_code == 400
    body = response.json()
    assert (body["limit"], body["maximum"]) == ("rows", 100)
    assert body["requested"] > 100
    assert body["detail"].endswith(expected)
    for advice in ("stations", "ndjson", "csv", "stream", "format"):
        assert advice not in text
        assert advice not in body["detail"]


@pytest.mark.parametrize("tool", ["interpolate", "summarize"])
def test_the_point_tools_are_told_a_window_or_fewer_parameters_on_a_timeout(
    tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 504 of `interpolate` and `summarize` names a window or parameters, through a tool and over HTTP (GH-3590)."""
    import time  # noqa: PLC0415

    from fastapi.testclient import TestClient  # noqa: PLC0415

    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.3")

    def slow(*_args: object, **_kwargs: object) -> None:
        time.sleep(1.5)

    monkeypatch.setattr(DwdObservationRequest, "interpolate_by_station_id", slow)
    monkeypatch.setattr(DwdObservationRequest, "summarize_by_station_id", slow)
    arguments = {
        "provider": "dwd",
        "network": "observation",
        "parameters": "daily/climate_summary/temperature_air_mean_2m",
        "station": "01048",
        "timestamp": "2020-01-01/2020-01-10",
    }

    result, _ = _call(restapi.app, tool, arguments)
    client = TestClient(restapi.app, raise_server_exceptions=False)
    responses = [client.get(f"/api/{prefix}{tool}", params=arguments) for prefix in ("v1/", "")]

    expected = "Narrow the request: a shorter `timestamp` window or fewer `parameters`. "
    assert result.is_error
    texts = [result.content[0].text, *(response.json()["detail"] for response in responses)]
    assert [response.status_code for response in responses] == [504, 504]
    for text in texts:
        assert "request timeout of 0.3 seconds" in text
        assert expected in text
        for advice in ("stations", "ndjson", "csv", "stream", "format"):
            assert advice not in text


def test_the_timeout_text_of_the_other_routes_is_unchanged() -> None:
    """Only `interpolate` and `summarize` are worded for a point: `values` keeps its advice (GH-3590)."""
    from wetterdienst.ui.middleware import is_point_route, timeout_detail  # noqa: PLC0415

    assert all(is_point_route(path) for path in ("/api/v1/interpolate", "/api/summarize", "/api/v1/summarize/"))
    assert not any(is_point_route(path) for path in ("/api/v1/values", "/api/v1/stations", "/api/v1/interpolate/x"))
    assert "fewer stations or parameters, or format=ndjson or csv" in timeout_detail(30)
    assert "fewer stations or parameters." in timeout_detail(30, tool=True)
