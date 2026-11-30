# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An unparsable `timestamp` is refused with the accepted forms, on the command line and by the tools (GH-4541).

The REST route's own cases are in `test_restapi.py` and the parser's in `tests/util/test_datetime.py`.
"""

from __future__ import annotations

import asyncio

import pytest
from click.testing import CliRunner

from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.util.datetime import POINT_FORMS, TIMESTAMP_FORMS

_OBSERVATION = {"provider": "dwd", "network": "observation", "parameters": "daily/kl/temperature_air_mean_2m"}

_REFUSALS = [
    ("2020/", f"timestamp '2020/' is an open range, its end is empty. {TIMESTAMP_FORMS}"),
    ("/2020", f"timestamp '/2020' is an open range, its start is empty. {TIMESTAMP_FORMS}"),
    ("foo", f"timestamp 'foo' could not be parsed. {TIMESTAMP_FORMS}"),
]


@pytest.mark.parametrize(("timestamp", "detail"), _REFUSALS)
@pytest.mark.parametrize("command", ["values", "stations"])
def test_cli_refuses_an_unparsable_timestamp_with_the_forms(command: str, timestamp: str, detail: str) -> None:
    """`--timestamp` is a usage error (exit 2) with the same text as the REST route."""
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


@pytest.mark.parametrize(("timestamp", "detail"), _REFUSALS)
def test_mcp_tool_refuses_an_unparsable_timestamp_with_the_forms(timestamp: str, detail: str) -> None:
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


_RANGE_NOT_ONE = "must be one date or time, not a range: give the range as --start and --end."


@pytest.mark.parametrize(
    ("arguments", "detail"),
    [
        (["--start=foo", "--end=2020"], f"--start 'foo' could not be parsed. {POINT_FORMS}"),
        (["--start=2020", "--end=foo"], f"--end 'foo' could not be parsed. {POINT_FORMS}"),
        (["--end=foo"], f"--end 'foo' could not be parsed. {POINT_FORMS}"),
        (["--start=foo"], f"--start 'foo' could not be parsed. {POINT_FORMS}"),
        (["--end=2020/"], f"--end '2020/' {_RANGE_NOT_ONE} {POINT_FORMS}"),
        (["--start=/2020", "--end=2021"], f"--start '/2020' {_RANGE_NOT_ONE} {POINT_FORMS}"),
        (["--start=2019", "--end=2019/2020"], f"--end '2019/2020' {_RANGE_NOT_ONE} {POINT_FORMS}"),
    ],
)
@pytest.mark.parametrize("command", ["values", "stations"])
def test_cli_start_and_end_are_refused_by_option_not_as_a_joined_timestamp(
    command: str, arguments: list[str], detail: str
) -> None:
    """`--start` and `--end` are checked one by one: the refusal names the option and the value the caller gave."""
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
    assert f"Error: {detail}" in result.output.replace("\n", " ")
    assert "timestamp '" not in result.output
