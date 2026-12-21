# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A monthly or annual window that holds no first of its period does not blame the source (GH-4910).

A monthly or annual value is dated on the first moment of its month or year and kept only if that date is in the window,
so `2023-06` asked of an annual parameter answers nothing, and the answer said the source has no values. It says now
that the window holds no date of such a value and names the window to ask. A window whose period really has no value
at the source, and a window that returns rows, keep what they said and said nothing of.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import freezegun
import polars as pl
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst.model.parameter_rows import _period_without_a_stamp
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

UTC = dt.UTC
_CODE = "parameter-without-rows"
_ANNUAL = "annual/climate_summary/temperature_air_mean_2m"
_MONTHLY = "monthly/climate_summary/temperature_air_mean_2m"
_DAILY = "daily/climate_summary/temperature_air_mean_2m"
#: the dates the stubbed source holds a value on, by resolution: the first moment of the period
_STAMPS = {
    "monthly": [dt.datetime(2023, 12, 1, tzinfo=UTC), dt.datetime(2024, 1, 1, tzinfo=UTC)],
    "annual": [dt.datetime(2022, 1, 1, tzinfo=UTC), dt.datetime(2023, 1, 1, tzinfo=UTC)],
    "daily": [dt.datetime(2023, 6, 10, tzinfo=UTC)],
}


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:  # noqa: ANN401
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    import os  # noqa: PLC0415

    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


def _serve(monkeypatch: pytest.MonkeyPatch, *, without: tuple[str, ...] = ()) -> None:
    """Stand in for DWD's index and files: one station with a value on each date of `_STAMPS`, bar `without`."""
    resolutions = list(_STAMPS)
    begin = dt.datetime(1900, 1, 1, tzinfo=UTC)
    df = pl.DataFrame(
        {
            "resolution": resolutions,
            "dataset": ["climate_summary"] * len(resolutions),
            "station_id": ["00001"] * len(resolutions),
            "start_timestamp": [begin] * len(resolutions),
            "end_timestamp": [dt.datetime(2030, 1, 1, tzinfo=UTC)] * len(resolutions),
            "latitude": [51.0] * len(resolutions),
            "longitude": [13.0] * len(resolutions),
            "elevation": [100.0] * len(resolutions),
            "name": ["Dresden"] * len(resolutions),
            "region": ["Sachsen"] * len(resolutions),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda self: df.lazy())  # noqa: ARG005

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        dataset = getattr(parameter_or_dataset, "dataset", parameter_or_dataset)
        resolution = dataset.resolution.name
        names = [parameter.name_original for parameter in dataset]
        stamps = [] if resolution in without else _STAMPS[resolution]
        return pl.DataFrame(
            {
                "timestamp": [stamp for stamp in stamps for _ in names],
                "parameter": names * len(stamps),
                "value": [1.0] * (len(stamps) * len(names)),
                "quality_flags": ["1"] * (len(stamps) * len(names)),
                "resolution": [resolution] * (len(stamps) * len(names)),
                "dataset": [dataset.name] * (len(stamps) * len(names)),
            },
            schema_overrides={"timestamp": pl.Datetime(time_zone="UTC")},
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def _told(parameters: list[str] | str, start: str, end: str | None = None) -> tuple[list[dict[str, Any]], int]:
    """Read the values in the library: the warnings `parameter-without-rows` and the number of rows of the answer."""
    begin_response()
    request = DwdObservationRequest(parameters=parameters, start=start, end=end or start)
    rows = request.filter_by_station_id(["00001"]).values().all().df.height
    return [warning for warning in recorded_warnings() if warning["code"] == _CODE], rows


def test_an_annual_window_inside_its_year_names_the_year_and_blames_no_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """`2022-06` holds no 1 January: the answer says so and names `2022`, which returns the value."""
    _serve(monkeypatch)

    (warning,) = _told([_ANNUAL], "2022-06")[0]

    assert warning["parameter"] == _ANNUAL
    assert warning["stations"] == ["00001"]
    assert warning["message"] == (
        f"No value of {_ANNUAL} at station 00001 from 2022-06-01 to 2022-06-30: an annual value is dated "
        "00:00 UTC on the first day of its year, and the window does not hold that moment. Ask for the year `2022`."
    )
    assert "source" not in warning["message"]
    assert _told([_ANNUAL], "2022") == ([], 1)


def test_a_monthly_window_inside_its_month_names_the_month(monkeypatch: pytest.MonkeyPatch) -> None:
    """A day of January: the month `2024-01` is what to ask, and it returns the value."""
    _serve(monkeypatch)

    (warning,) = _told([_MONTHLY], "2024-01-10")[0]

    assert warning["message"] == (
        f"No value of {_MONTHLY} at station 00001 on 2024-01-10: a monthly value is dated "
        "00:00 UTC on the first day of its month, and the window does not hold that moment. "
        "Ask for the month `2024-01`."
    )
    assert _told([_MONTHLY], "2024-01") == ([], 1)


def test_a_window_of_hours_or_of_another_zone_names_its_month_in_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hours of the 1st after its midnight, and a month that begins at midnight west of UTC, hold no first moment."""
    _serve(monkeypatch)

    (hours,) = _told([_MONTHLY], "2024-01-01T10:00", "2024-01-01T12:00")[0]
    (west,) = _told([_MONTHLY], "2023-12-01T00:00-05:00", "2023-12-31T18:00-05:00")[0]

    assert hours["message"] == (
        f"No value of {_MONTHLY} at station 00001 from 2024-01-01 10:00 to 2024-01-01 12:00 UTC: a monthly value is "
        "dated 00:00 UTC on the first day of its month, and the window does not hold that moment. "
        "Ask for the month `2024-01`."
    )
    assert "from 2023-12-01 05:00 to 2023-12-31 23:00 UTC" in west["message"]
    assert west["message"].endswith("Ask for the month `2023-12`.")


def test_a_window_that_holds_the_first_gets_what_it_holds_and_no_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """From 15 December to 15 January the 1st of January is in: its value comes back and December is not told."""
    _serve(monkeypatch)

    assert _told([_MONTHLY], "2023-12-15", "2024-01-15") == ([], 1)


def test_a_window_whose_period_has_no_value_at_the_source_says_what_it_always_said(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window holds its first and the source has none: the source is the reason, and it is told so."""
    _serve(monkeypatch, without=("monthly", "annual"))

    (monthly,) = _told([_MONTHLY], "2024-01")[0]
    (annual,) = _told([_ANNUAL], "2022", "2023")[0]

    assert monthly["message"] == (
        f"The source has no values for {_MONTHLY} at station 00001 from 2024-01-01 to 2024-01-31. "
        "Leave it out, or try another station or window."
    )
    assert annual["message"].startswith(f"The source has no values for {_ANNUAL} at station 00001 from 2022-01-01")


def test_a_period_that_has_not_begun_is_not_suggested(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing can be held of 2999: asking for `2999` would answer nothing, so the window is not named."""
    _serve(monkeypatch)

    (warning,) = _told([_ANNUAL], "2999-06")[0]

    assert warning["message"].startswith(f"The source has no values for {_ANNUAL} at station 00001")


def test_each_parameter_is_told_by_the_resolution_it_is_of(monkeypatch: pytest.MonkeyPatch) -> None:
    """An annual and a daily parameter over a window of June: only the annual one lacks a date, not the source."""
    _serve(monkeypatch, without=("daily",))

    told, rows = _told([_ANNUAL, _DAILY, _MONTHLY], "2023-06")

    assert rows == 0
    by_parameter = {warning["parameter"]: warning["message"] for warning in told}
    assert by_parameter[_ANNUAL].startswith(f"No value of {_ANNUAL}")
    assert by_parameter[_ANNUAL].endswith("Ask for the year `2023`.")
    assert by_parameter[_MONTHLY].startswith(f"The source has no values for {_MONTHLY}")
    assert by_parameter[_DAILY].startswith(f"The source has no values for {_DAILY}")


def test_a_whole_dataset_is_told_as_the_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dataset asked for whole says it by its name, as it does for the source."""
    _serve(monkeypatch)

    (warning,) = _told("annual/climate_summary", "2022-06")[0]

    assert warning["parameter"] == "annual/climate_summary"
    assert warning["message"].startswith("No value of any parameter of annual/climate_summary at station 00001")
    assert warning["message"].endswith("Ask for the year `2022`.")


def test_what_narrowed_the_request_is_told_with_the_window_to_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    """`periods` that left a period out is said, as it is for the source, and the way back is kept beside the window."""
    _serve(monkeypatch)
    begin_response()
    request = DwdObservationRequest(parameters=[_ANNUAL], start="2022-06", end="2022-06", periods="recent")

    request.filter_by_station_id(["00001"]).values().all()
    (warning,) = [w for w in recorded_warnings() if w["code"] == _CODE]

    assert " in the periods asked for (recent): an annual value is dated 00:00 UTC" in warning["message"]
    assert warning["message"].endswith("Ask for the year `2022`. Try without `periods`.")


@freezegun.freeze_time("2024-03-15 12:00:00")
def test_a_period_that_is_not_over_says_the_source_may_not_hold_it_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    """March 2024, asked on 15 March: the month is named, and so is that its value may not be there yet."""
    _serve(monkeypatch)

    (warning,) = _told([_MONTHLY], "2024-03-05")[0]

    assert warning["message"].endswith(
        "Ask for the month `2024-03`. The month is not over, so the source may not hold its value yet."
    )
    (closed,) = _told([_MONTHLY], "2024-02-05")[0]
    assert closed["message"].endswith("Ask for the month `2024-02`.")


@pytest.mark.parametrize(
    ("resolution", "start", "end", "expected"),
    [
        ("annual", "2022-06-01", "2022-06-30", ("an annual", "year", "2022", False)),
        ("annual", "2022-01-01", "2022-12-31", None),
        ("annual", "2022-12-31", "2023-01-01", None),
        ("monthly", "2024-01-01T00:00:01", "2024-01-31T23:59", ("a monthly", "month", "2024-01", False)),
        ("monthly", "2024-12-10", "2024-12-20", ("a monthly", "month", "2024-12", False)),
        ("monthly", "2023-12-31T23:00", "2024-01-01T00:00", None),
        ("monthly", "2024-01-01", "2024-01-01", None),
        ("daily", "2024-01-10T10:00", "2024-01-10T11:00", None),
        ("monthly", "2999-01-10", "2999-01-12", None),
    ],
)
def test_the_period_a_window_lies_in(
    resolution: str, start: str, end: str, expected: tuple[str, str, str, bool] | None
) -> None:
    """Only a window between two firsts names its period, and only where the period has begun."""
    assert (
        _period_without_a_stamp(
            resolution,
            dt.datetime.fromisoformat(start).replace(tzinfo=UTC),
            dt.datetime.fromisoformat(end).replace(tzinfo=UTC),
        )
        == expected
    )


def test_the_command_line_and_rest_say_what_the_library_says(monkeypatch: pytest.MonkeyPatch) -> None:
    """The message is the same in the command line's JSON, in REST's and in the compact text."""
    _serve(monkeypatch)
    (library,) = _told([_ANNUAL], "2022-06")[0]
    assert library["message"].endswith("Ask for the year `2022`.")
    arguments = {
        "provider": "dwd",
        "network": "observation",
        "parameters": _ANNUAL,
        "stations": "00001",
        "timestamp": "2022-06",
    }

    cli_result = CliRunner().invoke(cli, ["values", *(f"--{name}={value}" for name, value in arguments.items())])
    assert cli_result.exit_code == 0, cli_result.output
    rest = TestClient(restapi.app, raise_server_exceptions=False).get("/api/values", params=arguments)
    compact = TestClient(restapi.app, raise_server_exceptions=False).get(
        "/api/values", params={**arguments, "format": "compact"}
    )

    assert json.loads(cli_result.stdout)["metadata"]["warnings"] == [library]
    assert rest.json()["metadata"]["warnings"] == [library]
    assert f"# warning {_CODE}: {library['message']}" in compact.text


def test_the_mcp_tool_answers_in_compact_text_with_the_same_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tool's default format, the compact text, carries the warning of the library word for word."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    _serve(monkeypatch)
    (library,) = _told([_ANNUAL], "2022-06")[0]
    assert library["message"].endswith("Ask for the year `2022`.")

    async def call() -> str:
        async with Client(build_mcp_server(restapi.app)) as client:
            result = await client.call_tool(
                "values",
                {
                    "provider": "dwd",
                    "network": "observation",
                    "parameters": _ANNUAL,
                    "stations": "00001",
                    "timestamp": "2022-06",
                },
            )
            return result.content[0].text  # ty: ignore[unresolved-attribute]

    assert f"# warning {_CODE}: {library['message']}" in asyncio.run(call())
