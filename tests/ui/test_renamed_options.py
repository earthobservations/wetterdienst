# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The names the options had before GH-5183, on each surface.

Python, the command line and the MCP tools refuse an old name and say what to write; the REST API reads it until 1.0.0
and says so; a `WD_TS_*` variable of an old name is ignored with a warning. Served by the stub DWD network of
`test_surface_parity.py`, which holds three days of May 2020 for each station.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.ui.test_mcp_slim_schemas import _VALUES_CALL, _calls, _stand_in
from tests.ui.test_surface_parity import (  # noqa: F401
    _POINT,
    _cli,
    _no_ambient_settings,
    _rest,
    _serve_dwd,
)
from wetterdienst import Options, Settings
from wetterdienst import options as options_module
from wetterdienst.metadata.renamed_options import RENAMED_OPTIONS
from wetterdienst.ui.cli import cli
from wetterdienst.ui.renamed_query import translate
from wetterdienst.ui.restapi import app

WINDOW = {"timestamp": "2020-05-01/2020-05-31", "stations": "00001,00002"}


@pytest.fixture(autouse=True)
def _tell_old_variables_again() -> None:
    options_module._REPORTED_OLD_VARIABLES.clear()  # noqa: SLF001


def test_the_table_of_renames_is_the_one_of_the_issue() -> None:
    """Every new name is an option, and no old one is."""
    assert set(RENAMED_OPTIONS.values()) <= set(Options.model_fields)
    assert not set(RENAMED_OPTIONS) & set(Options.model_fields)


@pytest.mark.parametrize(("old", "new"), RENAMED_OPTIONS.items())
def test_python_refuses_an_old_name_and_names_the_new_one(old: str, new: str) -> None:
    """The message gives the new name, for `Options` and for the `ts_` setting of the same."""
    with pytest.raises(ValueError, match=f"{old} was renamed to {new}"):
        Options(**{old: None})
    with pytest.raises(ValueError, match=new):
        Settings(**{f"ts_{old}": None})


@pytest.mark.parametrize(
    ("given", "hint"),
    [
        ({"skip_empty": True, "skip_threshold": 0.8}, "write min_coverage=0.8"),
        ({"skip_empty": True}, "write min_coverage=0.95"),
        ({"skip_empty": False}, "leave it out"),
        ({"skip_threshold": 0.5}, "only where WD_TS_SKIP_EMPTY turned it on.*write min_coverage=0.5"),
    ],
)
def test_python_says_what_to_write_for_the_old_skip_options(given: dict, hint: str) -> None:
    """The caller's own values make the hint."""
    with pytest.raises(ValueError, match=hint):
        Options(**given)


def test_a_threshold_beside_a_skip_switched_off_still_says_what_calls_need(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A call that sent `skip_empty=true` used the variable's share, whatever the host's switch said."""
    monkeypatch.setenv("WD_TS_SKIP_EMPTY", "false")
    monkeypatch.setenv("WD_TS_SKIP_THRESHOLD", "0.8")

    with caplog.at_level(logging.WARNING):
        Options()

    (record,) = [record for record in caplog.records if "WD_TS_SKIP_THRESHOLD" in record.getMessage()]
    assert "give such a call min_coverage=0.8" in record.getMessage()
    assert "so remove the variable" in record.getMessage()


@pytest.mark.parametrize(
    ("variable", "value", "told"),
    [
        ("WD_TS_GEO_STATION_DISTANCE_HOMOGENEOUS", "60", "WD_TS_ESTIMATE_RADIUS_SMOOTH"),
        ("WD_TS_GEO_STATION_DISTANCE__PRECIPITATION_AMOUNT", "5", "WD_TS_ESTIMATE_RADIUS__PRECIPITATION_AMOUNT"),
        ("WD_TS_LIMITS", '{"temperature_air_mean_2m": [-30, 45]}', "WD_TS_VALUE_LIMITS"),
        ("WD_TS_SKIP_CRITERIA", "max", "WD_TS_MIN_COVERAGE_BY"),
        ("WD_TS_SKIP_EMPTY", "true", "WD_TS_MIN_COVERAGE=0.95"),
        ("WD_TS_SKIP_THRESHOLD", "0.8", "so give such a call min_coverage=0.8"),
    ],
)
def test_an_old_variable_is_ignored_and_told_once(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    variable: str,
    value: str,
    told: str,
) -> None:
    """Flat, nested and JSON values alike."""
    monkeypatch.setenv(variable, value)

    with caplog.at_level(logging.WARNING):
        options = Options()
        Options()

    assert options.model_dump() == Options.model_construct().model_dump()
    (record,) = [record for record in caplog.records if variable in record.getMessage()]
    assert told in record.getMessage()
    assert "is ignored" in record.getMessage()


def test_an_old_variable_of_the_env_file_is_told(tmp_path: Any, caplog: pytest.LogCaptureFixture) -> None:  # noqa: ANN401
    """The `.env` file is read as the environment is."""
    (tmp_path / ".env").write_text("WD_TS_STATION_WINDOW_END_BUFFER=3\n")

    with caplog.at_level(logging.WARNING):
        Options()

    assert "WD_TS_STATION_END_TOLERANCE_DAYS" in caplog.text


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["values", "--skip-empty=true", "--skip-threshold=0.8"], "write --min-coverage=0.8"),
        (["values", "--skip-empty"], "write --min-coverage=0.95"),
        (["values", "--skip-criteria=min"], "--skip-criteria was renamed to --min-coverage-by"),
        (["values", "--limits=a=1:2"], "--limits was renamed to --value-limits"),
        (["stations", "--station-window-end-buffer=1"], "was renamed to --station-end-tolerance-days"),
        (
            ["interpolate", "--interpolation-station-distance-homogeneous=3"],
            "was renamed to --estimate-radius-smooth",
        ),
        (["interpolate", "--use-nearby-station-distance=3"], "was renamed to --estimate-nearby-radius"),
        (["summarize", "--summary-station-distance-heterogeneous=3"], "was renamed to --estimate-radius-patchy"),
    ],
)
def test_the_command_line_refuses_an_old_option(arguments: list[str], message: str) -> None:
    """A usage error that names the new option."""
    result = CliRunner().invoke(cli, arguments)

    assert result.exit_code == 2, result.output
    assert message in result.output


@pytest.mark.parametrize("skip_empty", [None, "true", "false"])
@pytest.mark.parametrize("skip_threshold", [None, "0.05", "0.5", "1"])
def test_rest_answers_the_old_skip_options_as_it_did(skip_empty: str | None, skip_threshold: str | None) -> None:
    """The stations are skipped where `skip_empty` is true, below the threshold (0.95 unless given), else none is."""
    old = {name: value for name, value in (("skip_empty", skip_empty), ("skip_threshold", skip_threshold)) if value}
    new = {"min_coverage": skip_threshold or "0.95"} if skip_empty == "true" else {}

    with_old = _rest("/api/v1/values", **WINDOW, **old)
    with_new = _rest("/api/v1/values", **WINDOW, **new)

    assert with_old.status_code == with_new.status_code == 200, with_old.text
    assert with_old.json()["values"] == with_new.json()["values"]
    assert ("deprecation" in with_old.headers) == bool(old)
    assert "deprecation" not in with_new.headers


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ({"skip_empty": "false"}, {"min_coverage": "0"}),
        ({"skip_empty": "true"}, {"min_coverage": "0.6"}),
        ({"skip_empty": "true", "skip_threshold": "0.8"}, {"min_coverage": "0.8"}),
        ({"skip_threshold": "0.8"}, {"min_coverage": "0.8"}),
    ],
)
def test_rest_reads_the_old_skip_options_against_the_servers_coverage(
    monkeypatch: pytest.MonkeyPatch,
    given: dict,
    expected: dict,
) -> None:
    """A server that skips below 0.6 is one whose `skip_empty` was true and whose threshold was 0.6."""
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.6")

    pairs, messages = translate("values", list(given.items()))

    assert dict(pairs) == expected
    assert messages


@pytest.mark.parametrize(
    ("path", "old", "new"),
    [
        ("/api/v1/interpolate", "interpolation_station_distance_homogeneous", "estimate_radius_smooth"),
        ("/api/v1/interpolate", "interpolation_station_distance_heterogeneous", "estimate_radius_patchy"),
        ("/api/v1/interpolate", "use_nearby_station_distance", "estimate_nearby_radius"),
        ("/api/v1/summarize", "summary_station_distance_homogeneous", "estimate_radius_smooth"),
        ("/api/v1/values", "station_window_end_buffer", "station_end_tolerance_days"),
    ],
)
def test_rest_takes_an_old_name_and_says_so(path: str, old: str, new: str) -> None:
    """The answer is that of the new name, with a `Deprecation` header and a warning."""
    params: dict[str, str] = {"with_metadata": "true"}
    if path.endswith("values"):
        params |= WINDOW
    else:
        params |= {"timestamp": "2020-05-02", "latitude": str(_POINT[0]), "longitude": str(_POINT[1])}

    with_old = _rest(path, **params, **{old: "2"})
    with_new = _rest(path, **params, **{new: "2"})

    assert with_old.status_code == with_new.status_code == 200, with_old.text
    assert with_old.json()["values"] == with_new.json()["values"]
    assert with_old.headers["deprecation"]
    (warning,) = [w for w in with_old.json()["metadata"]["warnings"] if w["code"] == "deprecated-option"]
    assert warning["message"] == f"{old} was renamed to {new}; the old names are removed in 1.0.0"
    assert not [w for w in with_new.json()["metadata"].get("warnings", []) if w["code"] == "deprecated-option"]


@pytest.mark.parametrize(
    ("given", "refused"),
    [
        ({"limits": "{}", "value_limits": "{}"}, "limits was renamed to value_limits"),
        ({"skip_empty": "true", "min_coverage": "0.5"}, "skip_empty was replaced by min_coverage"),
        ({"skip_empty": "banana"}, "skip_empty was replaced by min_coverage"),
    ],
)
def test_rest_refuses_an_old_name_it_cannot_read(given: dict, refused: str) -> None:
    """Given beside the new one, or with no boolean to read."""
    response = _rest("/api/v1/values", **WINDOW, **given)

    assert response.status_code == 422, response.text
    assert refused in response.json()["detail"]


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"skip_empty": True, "skip_threshold": 0.8}, "min_coverage=0.8"),
        ({"skip_criteria": "max"}, "skip_criteria was renamed to min_coverage_by"),
        ({"limits": "{}"}, "limits was renamed to value_limits"),
        ({"station_window_end_buffer": 1}, "station_window_end_buffer was renamed to station_end_tolerance_days"),
    ],
)
def test_a_tool_refuses_an_old_argument_and_names_the_new_one(given: dict, message: str) -> None:
    """A model that learned the old name is told the new one."""
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, **given})])

    assert result.is_error
    assert message in result.content[0].text
    assert not seen


@pytest.fixture
def client() -> TestClient:
    """Give a client of the REST API."""
    return TestClient(app)


def test_several_old_names_are_one_warning() -> None:
    """One line for them all, so that the other warnings of an answer stay in sight."""
    pairs = [("interpolation_station_distance_homogeneous", "50"), ("use_nearby_station_distance", "2")]

    _, messages = translate("interpolate", pairs)

    assert messages == [
        "interpolation_station_distance_homogeneous was renamed to estimate_radius_smooth",
        "use_nearby_station_distance was renamed to estimate_nearby_radius",
    ]


@pytest.mark.parametrize(("other", "refused"), [("50", False), ("60", True)])
def test_the_two_old_distances_of_settings_are_one_value(client: TestClient, other: str, refused: bool) -> None:  # noqa: FBT001
    """`/api/settings` took one of each estimate: the same value twice is one, another is refused by the new name."""
    response = client.get(
        "/api/v1/settings",
        params={
            "interpolation_station_distance_homogeneous": "50",
            "summary_station_distance_homogeneous": other,
        },
    )

    assert response.status_code == (422 if refused else 200), response.text
    if refused:
        assert "summary_station_distance_homogeneous was renamed to estimate_radius_smooth" in response.text


def test_settings_names_the_new_option_for_a_threshold_it_cannot_translate(client: TestClient) -> None:
    """A share out of range is left to the route, which names `min_coverage`."""
    response = client.get("/api/v1/settings", params={"skip_threshold": "5"})

    assert response.status_code == 422, response.text
    assert "skip_threshold was replaced by min_coverage" in response.text


def test_skip_empty_off_leaves_the_estimates_of_settings_the_servers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`interpolate` and `summarize` never had `skip_empty`, so it does not change what they report."""
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.6")

    reported = client.get("/api/v1/settings", params={"skip_empty": "false"}).json()

    assert reported["values"]["min_coverage"] is None
    assert reported["interpolate"].get("min_coverage", 0.6) == 0.6
    assert reported["summarize"].get("min_coverage", 0.6) == 0.6


@pytest.mark.parametrize(("host", "told"), [(None, "leaves out no station"), ("0.6", "less than 0.6 of the window")])
def test_a_tool_says_what_the_server_does_where_nothing_was_to_be_skipped(
    monkeypatch: pytest.MonkeyPatch, host: str | None, told: str
) -> None:
    """`skip_empty=false` needs no REST call: the call without it is the answer, and the server may skip anyway."""
    if host:
        monkeypatch.setenv("WD_TS_MIN_COVERAGE", host)
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "skip_empty": False})])

    assert result.is_error
    assert told in result.content[0].text
    assert "REST API" not in result.content[0].text
    assert seen == []


def test_a_threshold_of_none_is_not_told_to_be_written() -> None:
    """`min_coverage=None` skips nothing, so it is no way to skip below a share."""
    with pytest.raises(ValueError, match="leave it out") as error:
        Options(skip_threshold=None)

    assert "write min_coverage" not in str(error.value)


@pytest.mark.parametrize("host", [None, "0.6"])
def test_python_takes_a_share_of_0_for_skip_nothing(monkeypatch: pytest.MonkeyPatch, host: str | None) -> None:
    """Given with a request it turns off the server's share, as `None` does."""
    if host:
        monkeypatch.setenv("WD_TS_MIN_COVERAGE", host)

    assert Options(min_coverage=0).min_coverage is None


def test_a_variable_of_0_skips_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """`WD_TS_MIN_COVERAGE=0` reads as not set."""
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0")

    assert Options().min_coverage is None


@pytest.mark.parametrize("given", [{"min_coverage": "0"}, {"skip_empty": "false"}])
def test_rest_skips_nothing_for_0_on_a_server_that_skips(monkeypatch: pytest.MonkeyPatch, given: dict) -> None:
    """Three days of a month are less than 0.6 of it, so the server's share leaves every station out, and 0 none."""
    without_share = _rest("/api/v1/values", **WINDOW).json()["values"]
    assert without_share
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.6")

    assert _rest("/api/v1/values", **WINDOW).json()["values"] == []
    assert _rest("/api/v1/values", **WINDOW, **given).json()["values"] == without_share


@pytest.mark.parametrize("given", [{"min_coverage": "0"}, {"skip_empty": "false"}])
def test_settings_reports_that_0_skips_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, given: dict
) -> None:
    """`/api/settings` gives the share in effect, which is none."""
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.6")

    response = client.get("/api/v1/settings", params=given)

    assert response.status_code == 200, response.text
    assert response.json()["values"]["min_coverage"] is None


def test_the_command_line_skips_nothing_for_0_on_a_server_that_skips(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--min-coverage=0` turns off `WD_TS_MIN_COVERAGE`."""
    command = ["values", f"--timestamp={WINDOW['timestamp']}", f"--stations={WINDOW['stations']}"]
    without_share = json.loads(_cli(*command).stdout)["values"]
    assert without_share
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.6")

    assert json.loads(_cli(*command).stdout)["values"] == []
    assert json.loads(_cli(*command, "--min-coverage=0").stdout)["values"] == without_share


@pytest.mark.parametrize(("host", "refused"), [(None, False), ("0", False), ("0.6", True)])
def test_a_tool_takes_0_where_the_server_skips_nothing(
    monkeypatch: pytest.MonkeyPatch,
    host: str | None,
    refused: bool,  # noqa: FBT001
) -> None:
    """The tools have no `min_coverage`: 0 is let through where it is what the server does, and refused elsewhere."""
    if host:
        monkeypatch.setenv("WD_TS_MIN_COVERAGE", host)
    app, seen = _stand_in()

    ((result, _),) = _calls(app, [("values", {**_VALUES_CALL, "min_coverage": 0})])

    assert result.is_error is refused
    assert bool(seen) is not refused
