# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`issues` refuses a lead time the product publishes no run for, as `values` does, on every surface (GH-4552).

`icon_eu` publishes the 078 run alone. `values` with `lead_time=long` is refused with a `ParameterNotCarriedError`
(a 400); `issues` answered an empty list and a log line, which reads as "no runs were issued". Each case here is
refused before anything is listed, so these are real requests: nothing is downloaded.
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst import Settings
from wetterdienst.exceptions import ParameterNotCarriedError
from wetterdienst.provider.dwd.dmo import DwdDmoRequest, api
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.ui.core import failure_status

_REFUSAL = "DWD DMO's icon_eu publishes no 168 h run, lead_time='long'; it publishes: short"
_PARAMS = {"provider": "dwd", "network": "dmo", "station": "01001", "dataset": "icon_eu", "lead_time": "long"}


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Serve the REST app in process."""
    return TestClient(restapi.app)


def _no_listing(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every directory asked for, so that a test can show that a refusal asked for none."""
    asked: list[str] = []

    def listing(url: str, *_args: object, **_kwargs: object) -> list[str]:
        asked.append(url)
        return []

    monkeypatch.setattr(api, "list_remote_files_fsspec", listing)
    return asked


def test_library_available_issues_refuses_as_values_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """The one rule: the text and the class of `values`' refusal, raised before the directory is listed."""
    asked = _no_listing(monkeypatch)
    eu = DwdDmoRequest(parameters="hourly/icon_eu/wind_gust_max_last_3h", lead_time="long")
    with pytest.raises(ParameterNotCarriedError) as values:
        api._refuse_parameters_the_run_does_not_carry(eu.parameters, eu.lead_time)  # noqa: SLF001  # ty: ignore[invalid-argument-type]
    with pytest.raises(ParameterNotCarriedError) as issues:
        DwdDmoRequest.available_issues("01001", Settings(), dataset="icon_eu", lead_time="long")
    assert str(issues.value) == str(values.value) == _REFUSAL
    assert asked == []


@pytest.mark.parametrize("lead_time", ["long", api.DwdDmoLeadTime.LONG])
@pytest.mark.parametrize("dataset", ["icon_eu", DwdDmoRequest.metadata["hourly"]["icon_eu"]])
@pytest.mark.parametrize("station_group", [None, "single_stations", "all_stations"])
def test_library_available_issues_refuses_every_spelling_of_the_choice(
    monkeypatch: pytest.MonkeyPatch, dataset: object, lead_time: object, station_group: str | None
) -> None:
    """The product by name or as its dataset, the lead time as text or as the member, either station group."""
    asked = _no_listing(monkeypatch)
    with pytest.raises(ParameterNotCarriedError, match=r"icon_eu publishes no 168 h run.*publishes: short"):
        DwdDmoRequest.available_issues(
            "01001",
            Settings(),
            dataset=dataset,  # ty: ignore[invalid-argument-type]
            lead_time=lead_time,  # ty: ignore[invalid-argument-type]
            station_group=station_group,
        )
    assert asked == []


@pytest.mark.parametrize(
    ("dataset", "lead_time"),
    [
        ("icon_eu", "short"),
        ("icon_eu", None),
        ("icon", "short"),
        ("icon", "long"),
        ("icon", None),
    ],
)
def test_library_available_issues_still_answers_where_the_run_is_published(
    monkeypatch: pytest.MonkeyPatch, dataset: str, lead_time: str | None
) -> None:
    """Only the choice `values` refuses is refused: every other is listed, as it was, and `None` is every run."""
    listing = [
        "https://example.com/kmz/ptp_gdmog_01001_078_1_010000.kmz",
        "https://example.com/kmz/ptp_gdmog_01001_168_3_011200.kmz",
    ]
    monkeypatch.setattr(api, "list_remote_files_fsspec", lambda *_args, **_kwargs: listing)
    issues = DwdDmoRequest.available_issues("01001", Settings(), dataset=dataset, lead_time=lead_time)
    expected = {"short": [0], "long": [12], None: [0, 12]}[lead_time]
    assert sorted(issue.hour for issue in issues) == expected
    assert all(isinstance(issue, dt.datetime) for issue in issues)


def test_rest_issues_refuses_with_the_status_values_gives(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A 400, as a `ParameterNotCarriedError` of `values` is, with its text, and nothing is listed."""
    asked = _no_listing(monkeypatch)
    response = client.get("/api/issues", params=_PARAMS)
    assert response.status_code == failure_status(ParameterNotCarriedError("x")) == 400
    assert response.json()["detail"] == _REFUSAL
    assert asked == []


def test_rest_issues_still_answers_the_short_run_of_icon_eu(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The product's own run is not refused."""
    monkeypatch.setattr(
        api, "list_remote_files_fsspec", lambda *_a, **_k: ["https://example.com/kmz/ptp_gdmog_01001_078_1_010000.kmz"]
    )
    response = client.get("/api/issues", params={**_PARAMS, "lead_time": "short"})
    assert response.status_code == 200, response.text
    assert len(response.json()["issues"]) == 1


def test_cli_issues_refuses_with_a_usage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command line says it in one line, exit 2, as for any request the caller can rephrase."""
    asked = _no_listing(monkeypatch)
    result = CliRunner().invoke(
        cli,
        ["issues", "--provider=dwd", "--network=dmo", "--station=01001", "--dataset=icon_eu", "--lead-time=long"],
    )
    assert result.exit_code == 2, result.output
    assert _REFUSAL in result.output.replace("\n", " ")
    assert asked == []


def test_cli_issues_still_lists_the_short_run_of_icon_eu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the default lead time nor `short` is refused for `icon_eu`."""
    monkeypatch.setattr(
        api, "list_remote_files_fsspec", lambda *_a, **_k: ["https://example.com/kmz/ptp_gdmog_01001_078_1_010000.kmz"]
    )
    for extra in ([], ["--lead-time=short"]):
        result = CliRunner().invoke(
            cli, ["issues", "--provider=dwd", "--network=dmo", "--station=01001", "--dataset=icon_eu", *extra]
        )
        assert result.exit_code == 0, result.output


def test_mcp_issues_tool_refuses_with_the_rest_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tool gives the 400 of the route, which names what the product does publish."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    asked = _no_listing(monkeypatch)
    mcp = build_mcp_server(restapi.app)

    async def _call() -> None:
        async with Client(mcp) as mcp_client:
            await mcp_client.call_tool("issues", dict(_PARAMS))

    with pytest.raises(ToolError, match="HTTP error 400") as error:
        asyncio.run(_call())
    assert _REFUSAL in str(error.value)
    assert asked == []
