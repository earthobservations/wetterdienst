# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The readers that take `datetime.fromisoformat` refuse a day, month or year with an offset too (GH-4553, GH-4565).

`2025-07-16+02:00` was read as 02:00 UTC by the `timestamp` of `alerts` and `storm_cells`, the `start` and `end` of
`dwd/radar`, the `time` and `run` of the radar frames and the `issue` of the forecast networks, so each asked for an
instant that is none of the day, with no word. They refuse it as `timestamp` of the values does
(`tests/ui/test_span_with_offset_refusal.py`). Each case is refused before anything is downloaded.
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst.exceptions import InvalidTimeIntervalError, RequestError
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest
from wetterdienst.provider.dwd.dmo import DwdDmoRequest
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.radar import DwdRadarSite, DwdRadarValues
from wetterdienst.provider.dwd.radar.api import DwdRadarParameter
from wetterdienst.provider.dwd.radar.frames import parse_instant
from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli


def _wrong(kind: str, plain: str, with_time: str) -> str:
    """Give what the refusal says of a span with an offset, after the name and the value."""
    return (
        f"is a {kind} with an offset, which only a time takes: a {kind} is read in UTC, so write {plain!r}, "
        f"or write the time with its offset, {with_time!r}."
    )


#: the spans with an offset, and what the refusal says of each after the name and the value
_OFFSETS = [
    ("2025-07-16+02:00", _wrong("day", "2025-07-16", "2025-07-16T00:00+02:00")),
    ("2025-07-16-05:00", _wrong("day", "2025-07-16", "2025-07-16T00:00-05:00")),
    ("2025-07+02:00", _wrong("month", "2025-07", "2025-07-01T00:00+02:00")),
    ("2025+0200", _wrong("year", "2025", "2025-01-01T00:00+0200")),
    ("2025-07-16+02:00:00", _wrong("day", "2025-07-16", "2025-07-16T00:00+02:00:00")),
    ("2025-07-16-05:00:00.5", _wrong("day", "2025-07-16", "2025-07-16T00:00-05:00:00.5")),
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Serve the REST app in process."""
    return TestClient(restapi.app)


def _mcp_call(tool: str, arguments: dict[str, object]) -> str:
    """Call a tool of the MCP server and give the text of its refusal."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def _call() -> None:
        async with Client(build_mcp_server(restapi.app)) as mcp_client:
            await mcp_client.call_tool(tool, arguments)

    with pytest.raises(ToolError, match="HTTP error 400") as error:
        asyncio.run(_call())
    return str(error.value)


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize(
    ("request_class", "kwargs"),
    [(DwdWeatherAlertRequest, {}), (DwdStormCellsRequest, {})],
    ids=["alerts", "storm_cells"],
)
def test_the_timestamp_of_alerts_and_storm_cells_is_refused_in_python(
    request_class: type, kwargs: dict[str, object], value: str, wrong: str
) -> None:
    """A `RequestError` (a 400 everywhere) naming the value and what to write."""
    with pytest.raises(RequestError) as raised:
        request_class(timestamp=value, **kwargs)
    assert str(raised.value) == f"timestamp {value!r} {wrong}"


@pytest.mark.parametrize(
    ("request_class", "text"),
    [(DwdWeatherAlertRequest, "2025-07-16T00:00+02:00"), (DwdStormCellsRequest, "2025-07-16T00:00:00Z")],
    ids=["alerts", "storm_cells"],
)
def test_the_other_forms_of_the_timestamp_of_alerts_and_storm_cells_are_unchanged(
    request_class: type[DwdWeatherAlertRequest | DwdStormCellsRequest], text: str
) -> None:
    """A time with an offset or a `Z` keeps its instant, a naive one is UTC, an empty one is none."""
    parsed = request_class._parse_timestamp(text)  # noqa: SLF001
    assert parsed is not None
    assert parsed.utcoffset() == dt.timedelta(0)
    naive = request_class._parse_timestamp("2025-07-16T12:00")  # noqa: SLF001
    assert naive is not None
    assert naive.hour == 12
    assert request_class._parse_timestamp("  ") is None  # noqa: SLF001
    with pytest.raises(RequestError):
        request_class._parse_timestamp("yesterday")  # noqa: SLF001


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize("route", ["/api/alerts", "/api/storm-cells"])
def test_rest_refuses_the_timestamp_of_alerts_and_storm_cells(
    client: TestClient, route: str, value: str, wrong: str
) -> None:
    """A 400 with the text of the library."""
    response = client.get(route, params={"timestamp": value})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == f"timestamp {value!r} {wrong}"


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize("command", ["alerts", "storm-cells"])
def test_cli_refuses_the_timestamp_of_alerts_and_storm_cells(command: str, value: str, wrong: str) -> None:
    """A usage error (exit 2) that names the value and what to write."""
    result = CliRunner().invoke(cli, [command, f"--timestamp={value}"])
    assert result.exit_code == 2, result.output
    assert f"timestamp {value!r} {wrong}" in result.output.replace("\n", " ")


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS[:2])
@pytest.mark.parametrize("tool", ["alerts", "storm_cells"])
def test_mcp_refuses_the_timestamp_of_alerts_and_storm_cells(tool: str, value: str, wrong: str) -> None:
    """The tools give the 400 of the route."""
    assert f"timestamp {value!r} {wrong}" in _mcp_call(tool, {"timestamp": value})


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize("name", ["time", "run"])
def test_the_time_and_run_of_a_radar_frame_are_refused(client: TestClient, name: str, value: str, wrong: str) -> None:
    """`/api/radar/frame` is a 400 for either, and the reader of Python a `RequestError`."""
    with pytest.raises(RequestError) as raised:
        parse_instant(value, name=name)
    assert str(raised.value) == f"{name} {value!r} {wrong}"
    params = {"time": "2025-07-16T12:00:00Z", "run": "2025-07-16T11:00:00Z", name: value}
    response = client.get("/api/radar/frame", params=params)
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == f"{name} {value!r} {wrong}"
    assert parse_instant("2025-07-16T12:00+02:00", name=name).hour == 10


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize("bound", ["start", "end"])
def test_the_start_and_end_of_dwd_radar_are_refused(bound: str, value: str, wrong: str) -> None:
    """The library-only `start` and `end` of `DwdRadarValues` refuse it, as `InvalidTimeIntervalError`."""
    kwargs = {"start": "2025-07-16T00:00", "end": "2025-07-16T01:00", bound: value}
    with pytest.raises(InvalidTimeIntervalError) as raised:
        DwdRadarValues(parameter=DwdRadarParameter.DX_REFLECTIVITY, site=DwdRadarSite.BOO, **kwargs)  # ty: ignore[invalid-argument-type]
    assert str(raised.value) == f"{bound} {value!r} {wrong}"


def test_a_time_with_an_offset_is_still_a_bound_of_dwd_radar() -> None:
    """The other forms of a bound keep their instant."""
    request = DwdRadarValues(
        parameter=DwdRadarParameter.DX_REFLECTIVITY,
        site=DwdRadarSite.BOO,
        start="2025-07-16T12:00+02:00",
        end="2025-07-16T13:00+02:00",
    )
    assert isinstance(request.start, dt.datetime)
    assert request.start.hour in (9, 10)  # the files are aligned to the raster of 5 minutes, on the UTC clock


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize(
    ("request_class", "parameters"),
    [
        (DwdDmoRequest, "hourly/icon/temperature_air_2m"),
        (DwdMosmixRequest, "hourly/small/temperature_air_2m"),
        (DwdSwsmosRequest, "hourly/data/temperature_air"),
    ],
    ids=["dmo", "mosmix", "swsmos"],
)
def test_the_issue_of_the_forecast_networks_is_refused_in_python(
    request_class: type, parameters: str, value: str, wrong: str
) -> None:
    """`issue` is refused as `InvalidTimeIntervalError`, which names the option and the value (GH-4565)."""
    with pytest.raises(InvalidTimeIntervalError) as raised:
        request_class(parameters=parameters, issue=value)
    assert str(raised.value) == f"issue {value!r} {wrong}"


@pytest.mark.parametrize(
    ("request_class", "parameters"),
    [
        (DwdDmoRequest, "hourly/icon/temperature_air_2m"),
        (DwdMosmixRequest, "hourly/small/temperature_air_2m"),
        (DwdSwsmosRequest, "hourly/data/temperature_air"),
    ],
    ids=["dmo", "mosmix", "swsmos"],
)
def test_the_other_forms_of_the_issue_are_unchanged(request_class: type, parameters: str) -> None:
    """A time with an offset is converted to UTC and floored to the run, `latest` is the latest run."""
    request = request_class(parameters=parameters, issue="2025-07-16T14:30+02:00")
    assert request.issue.hour in (12, 0)  # the hour of the run: DMO and MOSMIX run at 0 and 12 or every hour
    assert request_class(parameters=parameters, issue="latest").issue is not None


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
@pytest.mark.parametrize(
    "request_params",
    [
        {"provider": "dwd", "network": "dmo", "parameters": "hourly/icon/temperature_air_2m", "stations": "10382"},
        {"provider": "dwd", "network": "mosmix", "parameters": "hourly/small/temperature_air_2m", "stations": "10382"},
        {"provider": "dwd", "network": "swsmos", "parameters": "hourly/data/temperature_air", "stations": "A006"},
    ],
    ids=["dmo", "mosmix", "swsmos"],
)
def test_rest_and_the_tools_refuse_the_issue(
    client: TestClient, request_params: dict[str, str], value: str, wrong: str
) -> None:
    """`values` answers 400 with the text of the library; the tool gives it too."""
    response = client.get("/api/values", params={**request_params, "issue": value})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == f"issue {value!r} {wrong}"
    if value in {"2025-07-16+02:00", "2025-07+02:00"}:
        assert f"issue {value!r} {wrong}" in _mcp_call("values", {**request_params, "issue": value})


@pytest.mark.parametrize(("value", "wrong"), _OFFSETS)
def test_cli_refuses_the_issue(value: str, wrong: str) -> None:
    """`--issue` is a usage error (exit 2) with the text of the library."""
    result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=dmo",
            "--parameters=hourly/icon/temperature_air_2m",
            "--stations=10382",
            f"--issue={value}",
        ],
    )
    assert result.exit_code == 2, result.output
    assert f"issue {value!r} {wrong}" in result.output.replace("\n", " ")


#: what the readers take besides a time: the days 01 to 23 are a month and an offset to a pattern that looks for one
_PLAIN = ["2025-07-01", "2025-07-12", "2025-07-16", "2025-07-23", "2025-07-31", "2025-07", "2025", "20250716"]


@pytest.mark.parametrize("text", _PLAIN)
@pytest.mark.parametrize("request_class", [DwdWeatherAlertRequest, DwdStormCellsRequest], ids=["alerts", "storm_cells"])
def test_a_plain_date_is_still_the_timestamp_of_alerts_and_storm_cells(
    request_class: type[DwdWeatherAlertRequest | DwdStormCellsRequest], text: str
) -> None:
    """A date, as `fromisoformat` reads it (the first instant, UTC), is not refused: only a span with an offset is."""
    if text in {"2025-07", "2025"}:
        # a month and a year are no date to `fromisoformat` of Python 3.11: refused as they were, as no ISO 8601 time
        with pytest.raises(RequestError, match="Invalid isoformat string") as raised:
            request_class._parse_timestamp(text)  # noqa: SLF001
        assert "with an offset" not in str(raised.value)
        return
    parsed = request_class._parse_timestamp(text)  # noqa: SLF001
    assert parsed is not None
    assert (parsed.year, parsed.month) == (2025, 7)
    assert parsed.utcoffset() == dt.timedelta(0)


@pytest.mark.parametrize("text", _PLAIN)
@pytest.mark.parametrize("route", ["/api/alerts", "/api/storm-cells"])
def test_rest_does_not_refuse_a_plain_date_as_the_timestamp_of_alerts_and_storm_cells(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, route: str, text: str
) -> None:
    """The request is built and goes on to its query (stopped here), where it was a 400 for the days 01 to 23."""
    for request_class in (DwdWeatherAlertRequest, DwdStormCellsRequest):
        monkeypatch.setattr(request_class, "query", _stopped)
    response = client.get(route, params={"timestamp": text})
    assert "with an offset" not in response.text
    if text not in {"2025-07", "2025"}:
        assert response.status_code != 400, response.text


def _stopped(*_args: object, **_kwargs: object) -> None:
    """Stand for the query, which would go to the network."""
    msg = "stopped before the query"
    raise RuntimeError(msg)


@pytest.mark.parametrize("text", _PLAIN)
def test_a_plain_date_is_still_the_time_and_run_of_a_radar_frame(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """`parse_instant` reads it as it did, and `/api/radar/frame` is not a 400 for it."""
    from wetterdienst.provider.dwd.radar.frames import DwdRadarFrames  # noqa: PLC0415

    if text not in {"2025-07", "2025"}:
        assert parse_instant(text).year == 2025
    monkeypatch.setattr(DwdRadarFrames, "frame", _stopped)
    response = client.get("/api/radar/frame", params={"time": text, "run": text})
    assert "with an offset" not in response.text
    if text not in {"2025-07", "2025"}:
        assert response.status_code != 400, response.text


@pytest.mark.parametrize("text", _PLAIN)
@pytest.mark.parametrize("bound", ["start", "end"])
def test_a_plain_date_is_still_a_bound_of_dwd_radar(bound: str, text: str) -> None:
    """The bound is read as it was: refused or not by `fromisoformat`, never as a span with an offset."""
    kwargs = {"start": "2025-07-15T00:00", "end": "2025-07-17T00:00", bound: text}
    refusal = ""
    try:
        DwdRadarValues(parameter=DwdRadarParameter.DX_REFLECTIVITY, site=DwdRadarSite.BOO, **kwargs)  # ty: ignore[invalid-argument-type]
    except ValueError as e:
        refusal = str(e)
    assert "with an offset" not in refusal


@pytest.mark.parametrize("text", _PLAIN)
@pytest.mark.parametrize(
    ("request_class", "parameters"),
    [
        (DwdDmoRequest, "hourly/icon/temperature_air_2m"),
        (DwdMosmixRequest, "hourly/small/temperature_air_2m"),
        (DwdSwsmosRequest, "hourly/data/temperature_air"),
    ],
    ids=["dmo", "mosmix", "swsmos"],
)
def test_a_plain_date_is_still_the_issue_of_the_forecast_networks(
    request_class: type, parameters: str, text: str
) -> None:
    """The issue is read as before: a day is that day's first run, and never refused as a span with an offset."""
    refusal = ""
    try:
        request = request_class(parameters=parameters, issue=text)
    except InvalidTimeIntervalError as e:
        refusal = str(e)
    else:
        assert request.issue.year == 2025
        assert request.issue.month == 7
    assert "with an offset" not in refusal
