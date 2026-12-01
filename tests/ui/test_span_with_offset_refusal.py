# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A day, a month or a year with an offset is refused with what to write instead, on every surface (GH-4553).

`2025-07-16+02:00` was read as a time of day (02:00 UTC), so the answer was an empty window with no hint, where
`2025-07+02:00` and `2025+02:00` were refused since GH-4541. The parser's own cases are in
`tests/util/test_datetime.py`; these are the surfaces that reach it. Each is refused before anything is downloaded.
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst.exceptions import InvalidTimeIntervalError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.util.datetime import POINT_FORMS, TIMESTAMP_FORMS

_OBSERVATION = {"provider": "dwd", "network": "observation", "parameters": "daily/kl/temperature_air_mean_2m"}

_DAY_WRONG = (
    "is a day with an offset, which only a time takes: a day is read in UTC, so write '2025-07-16', "
    "or write the time with its offset, '2025-07-16T00:00+02:00'."
)
_MONTH_WRONG = (
    "is a month with an offset, which only a time takes: a month is read in UTC, so write '2025-07', "
    "or write the time with its offset, '2025-07-01T00:00+02:00'."
)
_YEAR_WRONG = (
    "is a year with an offset, which only a time takes: a year is read in UTC, so write '2025', "
    "or write the time with its offset, '2025-01-01T00:00+02:00'."
)

#: (timestamp, the text the refusal gives for it)
_REFUSED = [
    ("2025-07-16+02:00", f"timestamp '2025-07-16+02:00' {_DAY_WRONG} {TIMESTAMP_FORMS}"),
    ("2025-07+02:00", f"timestamp '2025-07+02:00' {_MONTH_WRONG} {TIMESTAMP_FORMS}"),
    ("2025+02:00", f"timestamp '2025+02:00' {_YEAR_WRONG} {TIMESTAMP_FORMS}"),
    (
        "2025-07-16-05:00",
        (
            "timestamp '2025-07-16-05:00' is a day with an offset, which only a time takes: a day is read in UTC, "
            f"so write '2025-07-16', or write the time with its offset, '2025-07-16T00:00-05:00'. {TIMESTAMP_FORMS}"
        ),
    ),
    (
        "2025-07-16+0200",
        (
            "timestamp '2025-07-16+0200' is a day with an offset, which only a time takes: a day is read in UTC, "
            f"so write '2025-07-16', or write the time with its offset, '2025-07-16T00:00+0200'. {TIMESTAMP_FORMS}"
        ),
    ),
    (
        "2025-07-16Z",
        (
            "timestamp '2025-07-16Z' is a day with an offset, which only a time takes: a day is read in UTC, "
            f"so write '2025-07-16', or write the time with its offset, '2025-07-16T00:00Z'. {TIMESTAMP_FORMS}"
        ),
    ),
    (
        "2025-07-16/2025-07-18+02:00",
        (
            "timestamp '2025-07-16/2025-07-18+02:00': its end '2025-07-18+02:00' is a day with an offset, which only "
            "a time takes: a day is read in UTC, so write '2025-07-18', or write the time with its offset, "
            f"'2025-07-18T00:00+02:00'. {TIMESTAMP_FORMS}"
        ),
    ),
    (
        "2025-07-16+02:00/2025-07-18",
        (
            "timestamp '2025-07-16+02:00/2025-07-18': its start '2025-07-16+02:00' is a day with an offset, which "
            "only a time takes: a day is read in UTC, so write '2025-07-16', or write the time with its offset, "
            f"'2025-07-16T00:00+02:00'. {TIMESTAMP_FORMS}"
        ),
    ),
]

#: the routes that take a `timestamp`, each with what it needs besides
_ROUTES = [
    ("/api/values", {**_OBSERVATION, "stations": "01048"}),
    ("/api/stations", {**_OBSERVATION, "all": "true"}),
    ("/api/interpolate", {**_OBSERVATION, "latitude": 50.0, "longitude": 10.0}),
    ("/api/summarize", {**_OBSERVATION, "latitude": 50.0, "longitude": 10.0}),
    ("/api/statistics", {**_OBSERVATION, "stations": "01048", "aggregate": "count", "by": "year"}),
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Serve the REST app in process."""
    return TestClient(restapi.app)


@pytest.mark.parametrize(("timestamp", "detail"), _REFUSED)
@pytest.mark.parametrize(("route", "params"), _ROUTES)
def test_rest_refuses_a_span_with_an_offset(
    client: TestClient, route: str, params: dict[str, object], timestamp: str, detail: str
) -> None:
    """Every route that takes a `timestamp` answers 400 with the value, what is wrong, what to write and the forms."""
    response = client.get(route, params={**params, "timestamp": timestamp})  # ty: ignore[invalid-argument-type]
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(("timestamp", "detail"), _REFUSED)
@pytest.mark.parametrize("command", ["values", "stations"])
def test_cli_refuses_a_span_with_an_offset_in_timestamp(command: str, timestamp: str, detail: str) -> None:
    """`--timestamp` is a usage error (exit 2) with the REST route's text."""
    extra = ["--all"] if command == "stations" else ["--stations=01048"]
    result = CliRunner().invoke(
        cli,
        [
            command,
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            *extra,
            f"--timestamp={timestamp}",
        ],
    )
    assert result.exit_code == 2, result.output
    assert f"Error: {detail}" in result.output.replace("\n", " ")


@pytest.mark.parametrize(
    ("arguments", "option", "value", "wrong"),
    [
        (["--start=2025-07-16+02:00"], "--start", "2025-07-16+02:00", _DAY_WRONG),
        (["--end=2025-07-16+02:00"], "--end", "2025-07-16+02:00", _DAY_WRONG),
        (["--start=2025-07-01", "--end=2025-07-16+02:00"], "--end", "2025-07-16+02:00", _DAY_WRONG),
        (["--start=2025-07+02:00", "--end=2025-08"], "--start", "2025-07+02:00", _MONTH_WRONG),
        (["--start=2025", "--end=2026+02:00"], "--end", "2026+02:00", _YEAR_WRONG.replace("2025", "2026")),
    ],
)
@pytest.mark.parametrize("command", ["values", "stations"])
def test_cli_refuses_a_span_with_an_offset_in_start_and_end(
    command: str, arguments: list[str], option: str, value: str, wrong: str
) -> None:
    """`--start` and `--end` name their option and the value the caller gave, as for any bound that is refused."""
    extra = ["--all"] if command == "stations" else ["--stations=01048"]
    result = CliRunner().invoke(
        cli,
        [
            command,
            "--provider=dwd",
            "--network=observation",
            "--parameters=daily/kl/temperature_air_mean_2m",
            *extra,
            *arguments,
        ],
    )
    assert result.exit_code == 2, result.output
    text = result.output.replace("\n", " ")
    assert f"Error: {option} {value!r} {wrong} {POINT_FORMS}" in text
    assert "timestamp '" not in text


def test_cli_still_takes_a_time_with_an_offset() -> None:
    """A full datetime with an offset is not refused as `--start` and `--end` (no request is made here)."""
    from wetterdienst.ui.cli import _resolve_timestamp  # noqa: PLC0415

    assert (
        _resolve_timestamp(None, "2025-07-16T00:00+02:00", "2025-07-17T00:00+02:00")
        == "2025-07-16T00:00+02:00/2025-07-17T00:00+02:00"
    )


@pytest.mark.parametrize(("timestamp", "detail"), _REFUSED)
def test_mcp_tool_refuses_a_span_with_an_offset(timestamp: str, detail: str) -> None:
    """The tools give the REST route's 400 text, which a model can correct itself from."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    mcp = build_mcp_server(restapi.app)

    async def _call() -> None:
        async with Client(mcp) as client:
            await client.call_tool("values", {**_OBSERVATION, "stations": "01048", "timestamp": timestamp})

    with pytest.raises(ToolError, match="HTTP error 400") as error:
        asyncio.run(_call())
    assert detail in str(error.value)


@pytest.mark.parametrize("bound", ["start", "end"])
@pytest.mark.parametrize(
    ("value", "wrong"),
    [
        ("2025-07-16+02:00", _DAY_WRONG),
        ("2025-07+02:00", _MONTH_WRONG),
        ("2025+02:00", _YEAR_WRONG),
    ],
)
def test_python_request_refuses_a_span_with_an_offset(bound: str, value: str, wrong: str) -> None:
    """The bounds of a request in Python are refused with the value, what is wrong and the forms of a bound."""
    with pytest.raises(InvalidTimeIntervalError) as raised:
        DwdObservationRequest(parameters=_OBSERVATION["parameters"], **{bound: value})  # ty: ignore[invalid-argument-type]
    text = str(raised.value)
    # one full stop, the sentence's own, before the forms that follow a `;`
    assert text.startswith(f"{bound}={value!r} is refused: date_string {value!r} {wrong.removesuffix('.')}; ")
    assert ".;" not in text
    assert "a day, month or year takes no offset" in text


def test_python_request_still_takes_a_time_with_an_offset() -> None:
    """A full datetime with an offset is accepted, and keeps its instant in UTC."""
    request = DwdObservationRequest(
        parameters=_OBSERVATION["parameters"], start="2025-07-16T00:00+02:00", end="2025-07-17T00:00+02:00"
    )
    assert request.start == dt.datetime(2025, 7, 15, 22, tzinfo=dt.UTC)
    assert request.end == dt.datetime(2025, 7, 16, 22, tzinfo=dt.UTC)
