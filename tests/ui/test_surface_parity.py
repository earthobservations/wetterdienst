# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The same request gives the same answer in the library, on the command line and on the REST API (GH-2635).

Each test serves a small DWD network from a stub of the station index and of the files the values are read
from, so that the whole of a request runs -- parameter parsing, the station selection, the collection and the
rendering -- and nothing but the network is stood in for. A request is then made on each surface and the
answers are held to each other.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import logging
import re
from typing import TYPE_CHECKING, Any

import click
import freezegun
import polars as pl
import pytest
from click.testing import CliRunner, Result
from fastapi.testclient import TestClient

from tests.conftest import is_no_such_option
from wetterdienst.exceptions import StationNotFoundError
from wetterdienst.io.formats import BINARY_FORMATS
from wetterdienst.model.request import DEFAULT_NAME_RANK, DEFAULT_NAME_RANK_LISTING
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui import cli as cli_module
from wetterdienst.ui import core, restapi
from wetterdienst.ui.cli import cli
from wetterdienst.ui.mcp import _NEVER_TOOL_ARGUMENTS, _REST_ONLY_ARGUMENTS, _TEXT_OR_LIST
from wetterdienst.util import response_warnings
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

if TYPE_CHECKING:
    import pathlib

    from pydantic import BaseModel

UTC = dt.UTC
PARAMETER = "daily/kl/temperature_air_mean_2m"
_TODAY = dt.datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
# an index lists the last day it holds, which for a station still reporting is yesterday's
_YESTERDAY = _TODAY - dt.timedelta(days=1)

# id, name, latitude, longitude, start, end; the names are alike on purpose: a fuzzy match on "Dresden" finds six
_STATIONS = [
    ("00001", "Dresden-Klotzsche", 51.13, 13.75, dt.datetime(1934, 1, 1, tzinfo=UTC), _YESTERDAY),
    ("00002", "Dresden-Hosterwitz", 51.02, 13.85, dt.datetime(1950, 1, 1, tzinfo=UTC), _YESTERDAY),
    ("00003", "Dresden-Strehlen", 51.03, 13.76, dt.datetime(1960, 1, 1, tzinfo=UTC), _YESTERDAY),
    ("00004", "Dresden-Pillnitz", 51.00, 13.88, dt.datetime(1970, 1, 1, tzinfo=UTC), _YESTERDAY),
    ("00005", "Dresden-Gohlis", 51.07, 13.70, dt.datetime(1980, 1, 1, tzinfo=UTC), _YESTERDAY),
    ("00006", "Dresden-Neustadt", 51.06, 13.74, dt.datetime(1990, 1, 1, tzinfo=UTC), _YESTERDAY),
    # nearest of all to the point asked about, and closed a century ago
    ("00007", "Altstadt", 51.05, 13.74, dt.datetime(1901, 1, 1, tzinfo=UTC), dt.datetime(1920, 12, 31, tzinfo=UTC)),
    ("00008", "Leipzig", 51.30, 12.40, dt.datetime(1940, 1, 1, tzinfo=UTC), _YESTERDAY),
]
_DRESDEN = {f"0000{number}" for number in range(1, 7)}
_POINT = (51.05, 13.74)


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings."""
    import os  # noqa: PLC0415

    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def _serve_dwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for DWD's station index and for its files, which hold three days of May 2020 for each station."""
    df = pl.DataFrame(
        {
            "resolution": ["daily"] * len(_STATIONS),
            "dataset": ["climate_summary"] * len(_STATIONS),
            "station_id": [row[0] for row in _STATIONS],
            "start_timestamp": [row[4] for row in _STATIONS],
            "end_timestamp": [row[5] for row in _STATIONS],
            "latitude": [row[2] for row in _STATIONS],
            "longitude": [row[3] for row in _STATIONS],
            "elevation": [100.0] * len(_STATIONS),
            "name": [row[1] for row in _STATIONS],
            "region": ["Sachsen"] * len(_STATIONS),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda self: df.lazy())  # noqa: ARG005

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        dataset = getattr(parameter_or_dataset, "dataset", parameter_or_dataset)
        names = [parameter.name_original for parameter in dataset]
        # a reading of 1 hPa is no pressure: the core judges what the stub hands over, as it would the reader's
        pressures = {parameter.name_original for parameter in dataset if parameter.name.startswith("pressure_air_s")}
        days = [dt.datetime(2020, 5, day, tzinfo=UTC) for day in range(1, 4)]
        return pl.DataFrame(
            {
                "timestamp": [day for day in days for _ in names],
                "parameter": names * len(days),
                "value": [1000.0 if name in pressures else 1.0 for _ in days for name in names],
                "quality_flags": ["1"] * (len(days) * len(names)),
                "resolution": ["daily"] * (len(days) * len(names)),
                "dataset": [dataset.name] * (len(days) * len(names)),
            },
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def _request(**kwargs: Any) -> DwdObservationRequest:  # noqa: ANN401
    """Make the library's request for the one parameter."""
    return DwdObservationRequest(parameters=[PARAMETER], **kwargs)


def _cli(*args: str) -> Result:
    """Run a command of the command line on the parameter."""
    command, *rest = args
    return CliRunner().invoke(
        cli, [command, "--provider=dwd", "--network=observation", f"--parameters={PARAMETER}", *rest]
    )


def _rest(path: str, **params: str) -> Any:  # noqa: ANN401
    """Make a request to the REST API on the parameter."""
    client = TestClient(restapi.app, raise_server_exceptions=False)
    return client.get(path, params={"provider": "dwd", "network": "observation", "parameters": PARAMETER, **params})


def _untimed(text: str) -> str:
    """Give an answer without the time it was made at, which no two requests share."""
    return re.sub(r'"retrieved_at": "[^"]*"', '"retrieved_at": ""', text)


def _json(text: str) -> Any:  # noqa: ANN401
    """Read the JSON of an answer but for the time it was made at."""
    return json.loads(_untimed(text))


def _versioned(path: str) -> str:
    """Give the path the OpenAPI document lists an endpoint under: the alias is served, but not documented."""
    return path.replace("/api/", "/api/v1/", 1)


def _ids(stations: Any) -> set[str]:  # noqa: ANN401
    """Name the stations of a listing."""
    return {station["station_id"] for station in stations["stations"]}


# the one way to ask each surface for the stations a selection names, giving the ids it answers with
def _library_stations(**selection: str) -> set[str]:
    request = _request()
    if "name" in selection:
        rank = {"rank": int(selection["rank"])} if "rank" in selection else {}
        result = request.filter_by_name(selection["name"], **rank)
    else:
        result = request.filter_by_station_id(selection["stations"].split(","))
    return set(result.df.get_column("station_id"))


def _cli_stations(**selection: str) -> set[str]:
    result = _cli("stations", *(f"--{key}={value}" for key, value in selection.items()))
    assert result.exit_code == 0, result.output
    return _ids(json.loads(result.stdout))


def _rest_stations(**selection: str) -> set[str]:
    response = _rest("/api/stations", **selection)
    assert response.status_code == 200, response.text
    return _ids(response.json())


SURFACES = {"library": _library_stations, "cli": _cli_stations, "rest": _rest_stations}


def test_a_name_lists_the_same_best_five_on_the_command_line_and_rest_as_in_the_library() -> None:
    """A listing for a name offers its best five on both surfaces, which the library gives for `rank=5`."""
    assert (DEFAULT_NAME_RANK_LISTING, DEFAULT_NAME_RANK) == (5, 1)
    library = _library_stations(name="Dresden", rank=str(DEFAULT_NAME_RANK_LISTING))
    cli_ids, rest_ids = _cli_stations(name="Dresden"), _rest_stations(name="Dresden")

    # six stations are called Dresden-something, and five of them are listed
    assert cli_ids == rest_ids == library
    assert len(library) == DEFAULT_NAME_RANK_LISTING
    assert library <= _DRESDEN


def test_a_name_fetches_the_one_best_match_on_every_surface() -> None:
    """The values of a name come from the one station it matches best -- in the library, as on the other two.

    The command line and REST read five stations' values for a name, where the library read one.
    """
    library = set(_request().filter_by_name("Dresden").values().all().df.get_column("station_id"))
    cli_values = _cli("values", "--name=Dresden", "--timestamp=2020-05")
    rest_values = _rest("/api/values", name="Dresden", timestamp="2020-05")

    assert cli_values.exit_code == 0, cli_values.output
    assert rest_values.status_code == 200
    assert {item["station_id"] for item in json.loads(cli_values.stdout)["values"]} == library
    assert {item["station_id"] for item in rest_values.json()["values"]} == library
    assert len(library) == DEFAULT_NAME_RANK == 1


@pytest.mark.parametrize("surface", SURFACES)
def test_an_explicit_rank_is_the_number_of_matches_everywhere(surface: str) -> None:
    """A rank given gives that many matches, wherever the name is looked up."""
    assert len(SURFACES[surface](name="Dresden", rank="2")) == 2


def test_the_rank_of_a_name_is_described_with_the_numbers_it_defaults_to() -> None:
    """The request models, which the OpenAPI schema and the MCP tools describe, say what a name defaults to."""
    openapi = TestClient(restapi.app).get("/openapi.json").json()
    parameters = {
        parameter["name"]: parameter for parameter in openapi["paths"]["/api/v1/stations"]["get"]["parameters"]
    }
    assert f"default {DEFAULT_NAME_RANK_LISTING} for `stations`" in parameters["rank"]["description"]
    assert f"{DEFAULT_NAME_RANK} for `values`" in parameters["rank"]["description"]


# an empty result: what the library hands back, the REST API answers with a 200, and the command line with exit 0


def test_a_window_without_readings_is_an_empty_result_on_every_surface(caplog: pytest.LogCaptureFixture) -> None:
    """A window in which a station has no reading is an empty frame, a 200 and exit 0, all with the same body.

    The command line exited 1, as for a failure, so a schedule asking for a value before it is published failed.
    """
    window = {"timestamp": "1930-06-01"}
    library = _request(start="1930-06-01", end="1930-06-01").filter_by_station_id("00001").values().all().df
    with caplog.at_level(logging.WARNING):
        cli_result = _cli("values", "--stations=00001", "--timestamp=1930-06-01")
    rest_response = _rest("/api/values", stations="00001", **window)

    assert library.is_empty()
    assert cli_result.exit_code == 0, cli_result.output
    assert rest_response.status_code == 200
    assert _json(cli_result.stdout) == _json(rest_response.text)
    assert _json(cli_result.stdout)["values"] == []
    # said once, on stderr, where the logs go -- and not on stdout, which is the answer
    said = [
        record.getMessage()
        for record in caplog.records
        if record.name == "wetterdienst.ui.cli" and record.levelno == logging.WARNING
    ]
    assert said == ["No data available for given constraints"]
    assert "No data available" not in cli_result.stdout


def test_an_empty_csv_is_the_header_on_both_surfaces() -> None:
    """The CSV of an empty result is its header, as the REST API sends it."""
    cli_result = _cli("values", "--stations=00001", "--timestamp=1930-06-01", "--format=csv")
    rest_response = _rest("/api/values", stations="00001", timestamp="1930-06-01", format="csv")

    assert cli_result.exit_code == 0, cli_result.output
    assert cli_result.stdout.strip() == rest_response.text.strip()
    assert cli_result.stdout.startswith("station_id,resolution,dataset,parameter,timestamp,value")


def test_no_station_found_is_an_empty_listing_on_every_surface(caplog: pytest.LogCaptureFixture) -> None:
    """A name nothing is called is an empty listing: exit 0 beside the 200, and the same body."""
    assert _request().filter_by_name("Nowhereville").df.is_empty()
    with caplog.at_level(logging.WARNING):
        cli_result = _cli("stations", "--name=Nowhereville")
    rest_response = _rest("/api/stations", name="Nowhereville")

    assert cli_result.exit_code == 0, cli_result.output
    assert rest_response.status_code == 200
    assert _json(cli_result.stdout) == _json(rest_response.text)
    assert _json(cli_result.stdout)["stations"] == []
    assert "No stations available for given constraints" in caplog.text


def test_an_empty_result_leaves_a_target_as_it_is(tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture) -> None:
    """Nothing to write is nothing written: a table a schedule keeps is not replaced with an empty one."""
    target = tmp_path / "values.csv"
    target.write_text("kept")
    with caplog.at_level(logging.WARNING):
        result = _cli("values", "--stations=00001", "--timestamp=1930-06-01", f"--target=file://{target}")

    assert result.exit_code == 0, result.output
    assert target.read_text() == "kept"
    assert "Nothing was written to --target" in caplog.text


def _response_warnings(caplog: pytest.LogCaptureFixture) -> dict[str, list[str]]:
    """Give the lines of the log that qualify the answer, as the `--quiet` filter tells them, by their code."""
    lines: dict[str, list[str]] = {}
    for record in caplog.records:
        code = getattr(record, response_warnings.RESPONSE_WARNING_RECORD, None)
        if code is not None:
            lines.setdefault(code, []).append(record.getMessage())
    return lines


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
def test_the_command_line_says_the_values_a_check_rejected_with_their_count_also_in_a_csv(
    quiet: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    """A CSV has no `metadata.warnings`: what a check rejected is one line on stderr, with `--quiet` as without it."""
    with caplog.at_level(logging.INFO):
        result = _cli(
            "values",
            "--stations=00001",
            "--timestamp=2020-05",
            "--value-limits=temperature_air_mean_2m=2:3",
            "--format=csv",
            *quiet,
        )

    assert result.exit_code == 0, result.output
    # the three days of the stub are 1.0, outside 2 to 3: null, and the CSV has them as such
    assert result.stdout.startswith("station_id,resolution,dataset,parameter,timestamp,value")
    lines = _response_warnings(caplog)
    assert len(lines["rejected-by-plausibility"]) == 1
    assert lines["rejected-by-plausibility"][0].startswith(
        "3 values were numbers a plausibility check rejected (limits 3;"
    )


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
def test_the_command_line_says_the_stations_skip_empty_left_out_also_under_quiet(
    quiet: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    """A station `skip_empty` leaves out is a line on stderr (it is logged at INFO), with `--quiet` as without it."""
    with caplog.at_level(logging.INFO):
        result = _cli(
            "values",
            "--stations=00001,00002",
            "--timestamp=2020-05",
            "--value-limits=temperature_air_mean_2m=2:3",
            "--min-coverage=0.95",
            "--format=csv",
            *quiet,
        )

    assert result.exit_code == 0, result.output
    skipped = _response_warnings(caplog)["station-skipped"]
    assert sorted(line.split()[1] for line in skipped) == ["00001", "00002"]


def test_a_library_call_logs_no_counted_warning(caplog: pytest.LogCaptureFixture) -> None:
    """The sums are the command line's to log at the end: the library and REST carry them in the answer alone."""
    with caplog.at_level(logging.INFO):
        response = _rest(
            "/api/values", stations="00001", timestamp="2020-05", value_limits='{"temperature_air_mean_2m": [2, 3]}'
        )

    assert response.status_code == 200, response.text
    # the answer has the sum, in its block
    assert "rejected-by-plausibility" in response.text
    assert "rejected-by-plausibility" not in _response_warnings(caplog)


def test_quiet_still_says_that_nothing_was_written_to_a_target(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A scheduled run that wrote nothing must not look like one that did: `--quiet` keeps that sentence only."""
    target = tmp_path / "values.csv"
    target.write_text("kept")
    with caplog.at_level(logging.INFO):
        result = _cli("values", "--stations=00001", "--timestamp=1930-06-01", f"--target=file://{target}", "--quiet")

    assert result.exit_code == 0, result.output
    assert target.read_text() == "kept"
    assert "Nothing was written to --target" in caplog.text
    assert "No data available" not in caplog.text


def test_quiet_still_says_that_a_listing_wrote_nothing_to_a_target(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The same for `stations`: the sentence stays under `--quiet`, the one about the empty listing does not."""
    target = tmp_path / "stations.csv"
    target.write_text("kept")
    with caplog.at_level(logging.INFO):
        result = _cli("stations", "--name=Nowhereville", f"--target=file://{target}", "--quiet")

    assert result.exit_code == 0, result.output
    assert target.read_text() == "kept"
    assert "Nothing was written to --target" in caplog.text
    assert "No stations available" not in caplog.text


def test_a_failure_is_still_an_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exit 1 is for failure: a request that cannot be answered is not told as an empty result."""
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    def refuse(**_kwargs: object) -> None:
        msg = 'pip install "wetterdienst[bufr]"'
        raise MissingDependencyError(msg)

    monkeypatch.setattr(cli_module, "get_values", refuse)
    result = _cli("values", "--stations=00001", "--timestamp=2020-05")
    assert result.exit_code == 1


# unknown ids in a station list


@pytest.mark.parametrize("surface", SURFACES)
def test_an_unknown_station_id_in_a_list_is_left_out_and_named(surface: str, caplog: pytest.LogCaptureFixture) -> None:
    """The stations that exist are listed, and a warning names the id that does not -- on every surface."""
    with caplog.at_level(logging.WARNING):
        found = SURFACES[surface](stations="00001,99999")

    assert found == {"00001"}
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert any("99999" in message and "00001" not in message for message in warnings), warnings


@pytest.mark.parametrize("surface", SURFACES)
def test_only_unknown_station_ids_are_an_empty_listing(surface: str, caplog: pytest.LogCaptureFixture) -> None:
    """A list of ids none of which exists is an empty result and a warning, not an error."""
    with caplog.at_level(logging.WARNING):
        found = SURFACES[surface](stations="99998,99999")

    assert found == set()
    assert any("99998, 99999" in record.getMessage() for record in caplog.records)


def test_unknown_station_ids_give_empty_values_and_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    """The values of ids that do not exist are empty on the library, the command line and REST, with the warning."""
    with caplog.at_level(logging.WARNING):
        library = _request().filter_by_station_id("99999").values().all().df
        cli_result = _cli("values", "--stations=99999", "--timestamp=2020-05")
        rest_response = _rest("/api/values", stations="99999", timestamp="2020-05")

    assert library.is_empty()
    assert cli_result.exit_code == 0, cli_result.output
    assert rest_response.status_code == 200
    assert _json(cli_result.stdout) == _json(rest_response.text)
    assert _json(cli_result.stdout)["values"] == []
    assert caplog.text.count("No station with station_id 99999") == 3
    # the answer says it too, by a code that stays: a caller of REST cannot read the log
    warnings = rest_response.json()["metadata"]["warnings"]
    assert [warning["code"] for warning in warnings] == ["unknown-station"]
    assert "99999" in warnings[0]["message"]
    assert rest_response.headers["X-Wetterdienst-Warnings"] == "unknown-station"


def test_the_reference_station_of_a_summary_keeps_its_404(caplog: pytest.LogCaptureFixture) -> None:
    """The one station an estimate is made at is a lookup, not a list: unknown, it is still an error everywhere."""
    request = _request(start="2020-05-01", end="2020-05-03")
    with pytest.raises(StationNotFoundError):
        request.summarize_by_station_id("99999")
    with caplog.at_level(logging.WARNING):
        cli_result = _cli("summarize", "--station=99999", "--timestamp=2020-05")
        rest_response = _rest("/api/summarize", station="99999", timestamp="2020-05")

    assert cli_result.exit_code == 2, cli_result.output
    assert rest_response.status_code == 404


# a window for the listing of stations


def test_stations_take_a_window_and_keep_those_that_overlap_it() -> None:
    """A nearest-three listing for 2020 leaves out the station that closed in 1920, on the command line and REST."""
    point = {"latitude": str(_POINT[0]), "longitude": str(_POINT[1]), "rank": "3"}
    # the closed station is the nearest, so without a window it is listed
    assert "00007" in _cli_stations(**point)
    assert "00007" in _rest_stations(**point)

    with_window = {**point, "timestamp": "2020-05"}
    cli_ids, rest_ids = _cli_stations(**with_window), _rest_stations(**with_window)

    assert cli_ids == rest_ids
    assert "00007" not in cli_ids
    assert len(cli_ids) == 3


def test_a_window_before_a_station_started_leaves_it_out() -> None:
    """A station that began after the window ended cannot have a reading in it."""
    cli_result = _cli("stations", "--all", "--timestamp=1910")
    rest_ids = _rest_stations(all="true", timestamp="1910")

    assert _ids(json.loads(cli_result.stdout)) == rest_ids == {"00007"}


def test_a_window_of_today_keeps_the_stations_that_report_it() -> None:
    """The end an index publishes lags: a station still reporting ends yesterday, and is not left out of today."""
    today = _TODAY.date().isoformat()
    cli_result = _cli("stations", "--all", f"--timestamp={today}")
    rest_ids = _rest_stations(all="true", timestamp=today)

    assert _ids(json.loads(cli_result.stdout)) == rest_ids
    # all but the one that closed in 1920
    assert rest_ids == {row[0] for row in _STATIONS} - {"00007"}


def test_a_window_can_be_given_as_start_and_end_as_for_values() -> None:
    """`--start` and `--end` are the other way to name the window, as for `values`."""
    by_timestamp = _cli("stations", "--all", "--timestamp=1910-01-01/1912-01-01")
    by_start_end = _cli("stations", "--all", "--start=1910-01-01", "--end=1912-01-01")

    assert by_timestamp.exit_code == by_start_end.exit_code == 0
    assert _untimed(by_timestamp.stdout) == _untimed(by_start_end.stdout)
    assert _ids(json.loads(by_start_end.stdout)) == {"00007"}


def test_a_window_both_ways_is_refused_as_for_values() -> None:
    """`--timestamp` with `--start` is a usage error, as for `values`."""
    result = _cli("stations", "--all", "--timestamp=2020", "--start=2020-01-01")
    assert result.exit_code == 2
    assert "not both" in result.output


def test_a_reversed_window_is_refused_on_both_surfaces() -> None:
    """A window that ends before it starts is the request's mistake: a usage error, and a 400."""
    cli_result = _cli("stations", "--all", "--timestamp=2020-06/2020-05")
    rest_response = _rest("/api/stations", all="true", timestamp="2020-06/2020-05")

    assert cli_result.exit_code == 2, cli_result.output
    assert rest_response.status_code == 400


# the same rendering


def _stubbed_result(monkeypatch: pytest.MonkeyPatch, endpoint: str) -> None:
    """Answer an estimate with a result of one row, on the command line as on the REST API."""
    from tests.ui.test_restapi import _FETCH_OF_ENDPOINT, _stub_result  # noqa: PLC0415

    _stub_result(monkeypatch, endpoint)
    name = _FETCH_OF_ENDPOINT[endpoint]
    monkeypatch.setattr(cli_module, name, getattr(restapi, name))


_COMMAND = {"/api/values": "values", "/api/interpolate": "interpolate", "/api/summarize": "summarize"}


@pytest.mark.parametrize("fmt", ["json", "geojson"])
@pytest.mark.parametrize("endpoint", ["/api/values", "/api/interpolate", "/api/summarize"])
def test_the_command_line_renders_what_the_rest_api_does(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    fmt: str,
) -> None:
    """With `with_metadata`, the command line writes the `settings` block too: the one function renders for both."""
    _stubbed_result(monkeypatch, endpoint)
    extra = {} if endpoint == "/api/values" else {"timestamp": "2026-01-01"}
    station = "stations" if endpoint == "/api/values" else "station"
    rest_response = _rest(endpoint, **{station: "01048"}, format=fmt, with_metadata="true", humanize="false", **extra)
    cli_result = _cli(
        _COMMAND[endpoint],
        f"--{station}=01048",
        f"--format={fmt}",
        "--with-metadata=true",
        "--humanize=false",
        *(f"--{key}={value}" for key, value in extra.items()),
    )

    assert rest_response.status_code == 200, rest_response.text
    assert cli_result.exit_code == 0, cli_result.output
    payload = json.loads(cli_result.stdout)
    # a GeoJSON text is a FeatureCollection, which says so first (RFC 7946 3.3)
    assert list(payload)[: 3 if fmt == "geojson" else 2] == [
        *(["type"] if fmt == "geojson" else []),
        "metadata",
        "settings",
    ]
    assert payload["settings"]["humanize"] is False
    assert _json(cli_result.stdout) == _json(rest_response.text)


def test_the_values_of_the_stubbed_network_are_rendered_alike() -> None:
    """The values read through the stubbed network are the same text on the command line and over REST."""
    cli_result = _cli("values", "--stations=00001", "--timestamp=2020-05", "--with-metadata=true", "--pretty")
    rest_response = _rest("/api/values", stations="00001", timestamp="2020-05", with_metadata="true", pretty="true")

    assert cli_result.exit_code == 0, cli_result.output
    assert "settings" in json.loads(cli_result.stdout)
    assert _untimed(cli_result.stdout.rstrip("\n")) == _untimed(rest_response.text)


def test_a_chart_is_written_as_the_image_the_rest_api_sends() -> None:
    """A chart is the bytes of the image on stdout, not the `repr` of them that `print` wrote."""
    cli_result = _cli("stations", "--all", "--format=png")
    rest_response = _rest("/api/stations", all="true", format="png")

    assert cli_result.exit_code == 0, cli_result.output
    assert rest_response.status_code == 200
    assert cli_result.stdout_bytes == rest_response.content
    assert cli_result.stdout_bytes.startswith(b"\x89PNG")


def test_a_vector_chart_is_text_on_stdout() -> None:
    """An SVG is written as the markup it is, which `print` wrote as the `repr` of its bytes."""
    result = _cli("stations", "--all", "--format=svg")
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("<svg ")


# one spelling of --pretty


def _commands(group: click.Group, prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], click.Command]]:
    """Walk the commands of a group, the groups' own."""
    found = []
    for name, command in group.commands.items():
        if isinstance(command, click.Group):
            found.extend(_commands(command, (*prefix, name)))
        else:
            found.append(((*prefix, name), command))
    return found


def test_every_command_spells_pretty_the_same() -> None:
    """Each command that writes JSON has `--pretty` as one option: bare to turn it on, or given a boolean."""
    with_pretty = {
        " ".join(path): next(param for param in command.params if param.name == "pretty")
        for path, command in _commands(cli)
        if any(param.name == "pretty" for param in command.params)
    }

    # stations, history, values, statistics, interpolate and summarize, alerts, storm cells, KOSTRA and the search for
    # an id
    assert set(with_pretty) == {
        "stations",
        "history",
        "values",
        "statistics",
        "interpolate",
        "summarize",
        "alerts",
        "storm-cells",
        "kostra",
        "station-ids",
    }
    spellings = {
        (tuple(param.opts), param.type.name, param.is_flag, param.flag_value, param.default)
        for param in with_pretty.values()
    }
    assert spellings == {(("--pretty",), "boolean", False, "true", False)}


@pytest.mark.parametrize("endpoint", ["/api/values", "/api/interpolate", "/api/summarize"])
def test_pretty_is_a_flag_and_a_boolean_on_every_command(monkeypatch: pytest.MonkeyPatch, endpoint: str) -> None:
    """`--pretty` and `--pretty=true` do the same and `--pretty=false` leaves the JSON compact, interpolate included."""
    _stubbed_result(monkeypatch, endpoint)
    extra = ["--timestamp=2026-01-01"] if endpoint != "/api/values" else []

    def run(*pretty: str) -> str:
        station = "--stations=01048" if endpoint == "/api/values" else "--station=01048"
        result = _cli(_COMMAND[endpoint], station, *extra, *pretty)
        assert result.exit_code == 0, result.output
        return result.stdout

    bare, valued, off, default = run("--pretty"), run("--pretty=true"), run("--pretty=false"), run()

    assert _untimed(bare) == _untimed(valued)
    assert _untimed(off) == _untimed(default)
    assert _untimed(bare) != _untimed(off)
    assert "\n    " in bare
    assert "\n" not in off.rstrip("\n")


def test_a_bare_pretty_does_not_swallow_the_option_after_it() -> None:
    """`--pretty` followed by another option is a flag: it takes that option's place, not its text."""
    result = _cli("stations", "--stations=00001", "--pretty", "--format=json")
    assert result.exit_code == 0, result.output
    assert "\n    " in result.stdout


def test_a_name_is_matched_among_the_stations_of_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The best matches of a name for a window are taken among the stations that have a record in it.

    The five best matches of "Berlin" (stations of exactly that name) are closed, and the sixth is not: matched
    first and windowed after, the listing came back empty, as a window of today, while a current station matches the
    name.
    """
    closed = [
        (f"1000{n}", "Berlin", dt.datetime(1900, 1, 1, tzinfo=UTC), dt.datetime(1950, 1, 1, tzinfo=UTC))
        for n in range(5)
    ]
    current = [("20000", "Berlin-Tempelhof-Flughafen-Wetterwarte", dt.datetime(1950, 1, 1, tzinfo=UTC), _YESTERDAY)]
    rows = [*closed, *current]
    df = pl.DataFrame(
        {
            "resolution": ["daily"] * len(rows),
            "dataset": ["climate_summary"] * len(rows),
            "station_id": [row[0] for row in rows],
            "start_timestamp": [row[2] for row in rows],
            "end_timestamp": [row[3] for row in rows],
            "latitude": [52.5] * len(rows),
            "longitude": [13.4] * len(rows),
            "elevation": [50.0] * len(rows),
            "name": [row[1] for row in rows],
            "region": ["Berlin"] * len(rows),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )
    monkeypatch.setattr(DwdObservationRequest, "_all", lambda self: df.lazy())  # noqa: ARG005

    # the closed ones are the best matches: without a window they are what is listed
    assert "20000" not in _cli_stations(name="Berlin", rank="5")
    window = {"name": "Berlin", "rank": "5", "timestamp": "2020-05"}
    assert _cli_stations(**window) == _rest_stations(**window) == {"20000"}


def test_an_empty_listing_leaves_a_target_as_it_is(tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture) -> None:
    """A listing that finds no station writes nothing to its target either."""
    target = tmp_path / "stations.csv"
    target.write_text("kept")
    with caplog.at_level(logging.WARNING):
        result = _cli("stations", "--name=Nowhereville", f"--target=file://{target}")

    assert result.exit_code == 0, result.output
    assert target.read_text() == "kept"
    assert "Nothing was written to --target" in caplog.text


# one vocabulary: a request is spelled the same on the command line, the REST API and the MCP tools (GH-2561)

#: each request model, with the command, the endpoint and the MCP tool that take it. The REST API's query
#: parameters are the model's fields, and the tools are generated from the endpoints, so what is checked is
#: that the command line has them as options, by the one rule that makes a field an option: hyphens
#: for underscores
_SURFACES = {
    core.StationsRequest: (("stations",), "/api/stations", "stations"),
    core.RestValuesRequest: (("values",), "/api/values", "values"),
    core.InterpolationRequest: (("interpolate",), "/api/interpolate", "interpolate"),
    core.SummaryRequest: (("summarize",), "/api/summarize", "summarize"),
    core.HistoryRequest: (("history",), "/api/history", "history"),
    core.IssuesRequest: (("issues",), "/api/issues", "issues"),
    core.AlertsRequest: (("alerts",), "/api/alerts", "alerts"),
    core.AuthRequest: (("auth",), "/api/auth", "auth"),
    core.CoverageRequest: (("coverage",), "/api/coverage", "coverage"),
    core.GlossaryRequest: (("glossary",), "/api/glossary", "glossary"),
    core.ProvidersRequest: (("providers",), "/api/providers", "providers"),
    core.SettingsRequest: (None, "/api/settings", None),
}

#: what a surface has beside the fields of the request, and why: the short list a new parameter cannot join
#: by being forgotten
#: the options of a command that are no setting of a request: click's own `--help` and `--version`, told by their
#: name and not by `expose_value`, which `--quiet` (a log level that hands the command no value) would not pass
_NOT_REQUEST_OPTIONS = {"help", "version"}
_CLI_ONLY = {
    "target": "writes the result to a file or a database instead of stdout, where REST answers the caller",
    "if_exists": "what --target does with data already there",
    "debug": "the log level of the command's own process; a request no longer sets that of a server (GH-3336)",
    "quiet": "the log level of the command's own process, the other end of --debug",
    "verbose": "what the command writes to stderr, as --quiet and --debug say",
    "start": "with --end, the window as two options, read as the one `timestamp`",
    "end": "with --start, the window as two options, read as the one `timestamp`",
}
_NO_SQL_ON_A_SERVER = (
    "the command's caller is the host's own user, who could run the SQL on their own DuckDB; the REST API and the MCP "
    "tools take none, as it ran a caller's text in DuckDB on the server"
)
_CLI_ONLY_OF = {
    ("stations",): {"sql": _NO_SQL_ON_A_SERVER},
    ("values",): {"sql": _NO_SQL_ON_A_SERVER, "sql_values": _NO_SQL_ON_A_SERVER},
    ("interpolate",): {"sql_values": _NO_SQL_ON_A_SERVER},
    ("summarize",): {"sql_values": _NO_SQL_ON_A_SERVER},
    ("alerts",): {
        "with_metadata": "writes <file>.metadata.json beside the --target file; a REST answer carries the block always"
    },
}
_REST_ONLY_OF = {
    core.CoverageRequest: {"pretty": "the command line always indents"},
    core.ProvidersRequest: {"pretty": "the command line always indents"},
    core.RestValuesRequest: {"with_progress": "a command writes its NDJSON at once, with no answer to wait for"},
}
_NO_COMMAND = {
    core.SettingsRequest: "the settings of the server are reported by REST alone, and are no tool",
}


def _cli_command(path: tuple[str, ...]) -> click.Command:
    command: click.Command = cli
    for name in path:
        command = command.commands[name]  # ty: ignore[unresolved-attribute]
    return command


def _cli_options(path: tuple[str, ...]) -> dict[str, click.Option]:
    """Give each option of a command by the field of the request it sets, which is its name with underscores."""
    return {
        param.opts[0].removeprefix("--").replace("-", "_"): param
        for param in _cli_command(path).params
        if isinstance(param, click.Option) and param.name not in _NOT_REQUEST_OPTIONS and not param.hidden
    }


def _tools() -> dict[str, dict[str, Any]]:
    """Give the input schema of each MCP tool."""
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def list_tools() -> dict[str, dict[str, Any]]:
        async with Client(build_mcp_server(restapi.app)) as client:
            return {tool.name: tool.input_schema for tool in await client.list_tools()}

    return asyncio.run(list_tools())


def _kind(schema: dict[str, Any]) -> str:
    """Name the JSON type of a field's schema, a reference to an enumeration being a string."""
    options = schema.get("anyOf") or [schema]
    kinds = {option.get("type", "string" if "$ref" in option else None) for option in options}
    (kind,) = kinds - {None, "null"}
    return kind


def _cli_kind(param: click.Option) -> str:
    """Name the JSON type a command line option is read as: a list or a mapping is written as one string."""
    if param.type is click.BOOL:
        return "boolean"
    if isinstance(param.type, click.types.IntParamType):
        return "integer"
    if isinstance(param.type, click.types.FloatParamType):
        return "number"
    return "string"


@pytest.mark.parametrize("model", _SURFACES, ids=lambda model: model.__name__)
def test_every_field_of_a_request_is_an_option_and_an_mcp_argument(model: type[BaseModel]) -> None:
    """Each field has an option of the name and the type on the command line and an argument of them in the MCP tool.

    A parameter then cannot be added to one surface and forgotten on another: the fields of the request model,
    the query parameters of its endpoint and the arguments of its tool are one list, and the command line's
    options are that list with underscores as hyphens, but for the few that are written down above with the
    reason they have no counterpart.
    """
    path, endpoint, tool = _SURFACES[model]
    fields = model.model_fields
    schema = model.model_json_schema()["properties"]

    # the endpoint takes the fields, and the tool is the endpoint
    parameters = {p["name"]: p for p in restapi.app.openapi()["paths"][_versioned(endpoint)]["get"]["parameters"]}
    # the estimates take and ignore what is gone until 1.0, which the library does not take (GH-5191)
    assert set(parameters) - set(core.IGNORED_ESTIMATE_PARAMETERS) == set(fields) - set(
        core.IGNORED_ESTIMATE_PARAMETERS
    )
    if tool is not None:
        arguments = _tools()[tool]["properties"]
        # but for the options that only the REST API needs (GH-4318): the tool is the endpoint without them
        assert set(arguments) == set(fields) - _REST_ONLY_ARGUMENTS - _NEVER_TOOL_ARGUMENTS
        # and for a list that the tool takes as a text too (`parameters` GH-4319, `stations` GH-4318): the model's
        # list is its array
        text_or_list = {entry.option for entry in _TEXT_OR_LIST if tool in entry.tools}
        for name in text_or_list:
            assert {option["type"] for option in arguments[name]["anyOf"]} - {"null"} == {"string", "array"}, name
            assert _kind(schema[name]) == "array", name
        assert {name: _kind(argument) for name, argument in arguments.items() if name not in text_or_list} == {
            name: _kind(schema[name]) for name in arguments if name not in text_or_list
        }

    if path is None:
        assert model in _NO_COMMAND
        return
    options = _cli_options(path)
    rest_only = _REST_ONLY_OF.get(model, {})
    cli_only = {**_CLI_ONLY, **_CLI_ONLY_OF.get(path, {})}
    assert set(fields) - set(options) == set(rest_only), "a field without an option is written down with its reason"
    assert set(options) - set(fields) <= set(cli_only), "an option without a field is written down with its reason"
    for name in set(fields) & set(options):
        param = options[name]
        assert _cli_kind(param) == {"array": "string", "object": "string"}.get(_kind(schema[name]), _kind(schema[name]))
        # a choice of the command line is the choice of the request
        choices = next((o["enum"] for o in schema[name].get("anyOf", [schema[name]]) if "enum" in o), None)
        if isinstance(param.type, click.Choice) and choices is not None:
            # but for a format that is a file (GH-4781): the command line writes it with `--target`
            written = set(BINARY_FORMATS) if name == "format" else set()
            assert {c.lower() for c in param.type.choices} == {c.lower() for c in choices} - written, name


def test_every_cli_only_entry_is_an_option_some_command_has_without_a_field() -> None:
    """An entry of the lists above is an option of a command that has no field of the name, or it is deleted.

    The test above holds each command's options to the lists (`<=`), so an entry whose option was renamed or removed
    kept passing, with its reason, for as long as nobody read the list. `_CLI_ONLY` is for all commands: each of its
    names is a command-only option of at least one of them. `_CLI_ONLY_OF` is for one command, which must be a command
    of a surface, and must not repeat what `_CLI_ONLY` already says.
    """
    only = {
        path: set(_cli_options(path)) - set(model.model_fields)
        for model, (path, _, _) in _SURFACES.items()
        if path is not None
    }
    assert set(_CLI_ONLY) - set().union(*only.values()) == set(), "an entry of _CLI_ONLY that no command has"
    assert set(_CLI_ONLY_OF) <= set(only), "an entry of _CLI_ONLY_OF for a command that is no surface"
    for path, entries in _CLI_ONLY_OF.items():
        assert set(entries) <= only[path], f"{' '.join(path)}: an entry for an option the command lacks"
        assert not set(entries) & set(_CLI_ONLY), f"{' '.join(path)}: an entry that _CLI_ONLY has already"


def _options_of_every_command() -> list[tuple[tuple[str, ...], click.Option]]:
    return [
        (path, param)
        for path, command in _commands(cli)
        for param in command.params
        if isinstance(param, click.Option) and param.name not in _NOT_REQUEST_OPTIONS and not param.hidden
    ]


def test_no_option_of_the_command_line_has_an_underscore() -> None:
    """The command line spells an option with hyphens, and REST and MCP the same parameter with underscores (GH-2561).

    The mapping is the one this module tests the options against: `--name-threshold` is `name_threshold`.
    """
    spelled = [(" ".join(path), opt) for path, param in _options_of_every_command() for opt in param.opts]
    assert spelled
    assert [(command, opt) for command, opt in spelled if "_" in opt] == []


@pytest.mark.parametrize(
    ("path", "option"),
    [
        pytest.param(path, param.opts[0], id=f"{' '.join(path)} {param.opts[0]}")
        for path, param in _options_of_every_command()
        if "-" in param.opts[0].removeprefix("--")
        # only a command that spelled it with an underscore in 0.139.0 was renamed (GH-3869, test_renamed_routes.py)
        and param.opts[0].removeprefix("--").replace("-", "_") in core.old_underscore_options_of_route("_".join(path))
    ],
)
@pytest.mark.parametrize("given", ["{old}=x", "{old} x", "{old}"])
def test_an_option_by_its_underscored_name_is_refused_naming_the_hyphenated_one(
    path: tuple[str, ...], option: str, given: str
) -> None:
    """The names the command line had, with underscores, are refused naming the new one, not read (GH-2561).

    Not an alias: a hard rename, as the other renames of the 1.0 series are, with or without a value.
    """
    old = "--" + option.removeprefix("--").replace("-", "_")
    result = CliRunner().invoke(cli, [*path, *given.format(old=old).split()])

    assert result.exit_code == 2, result.output
    assert f"Error: {old} was renamed to {option}." in result.output


# a list is plural on every surface: what the singular was is refused naming the plural, on the routes that had the
# singular in 0.139.0 (`stations` took `--parameters` and `--periods` then: GH-3869, tests/ui/test_renamed_routes.py)
_SINGULARS = [((command,), "--station", "--stations") for command in ("stations", "values", "history")]


@pytest.mark.parametrize(
    ("path", "old", "new"), _SINGULARS, ids=lambda value: " ".join(value) if isinstance(value, tuple) else value
)
@pytest.mark.parametrize("given", ["{old}=x", "{old} x", "{old}"])
def test_an_option_by_the_singular_of_its_list_is_refused_naming_the_plural(
    path: tuple[str, ...], old: str, new: str, given: str
) -> None:
    """A parameter that takes a list is plural on the command line as it is over REST and MCP (GH-2561)."""
    result = CliRunner().invoke(cli, [*path, *given.format(old=old).split()])

    assert result.exit_code == 2, result.output
    assert f"Error: {old} was renamed to {new}." in result.output


@pytest.mark.parametrize(
    ("endpoint", "old", "new"),
    [(endpoint, "station", "stations") for endpoint in ("/api/stations", "/api/values", "/api/history")],
)
def test_the_singular_of_a_list_is_refused_over_rest_naming_the_plural(endpoint: str, old: str, new: str) -> None:
    """Over REST, as on the command line, the old name fails with the new one in the answer (GH-2561)."""
    response = _rest(endpoint, **{old: "x"})

    assert response.status_code == 422, response.text
    assert f"{old} was renamed to {new}" in response.json()["detail"]
    assert [error["type"] for error in response.json()["errors"] if error["loc"] == ["query", old]] == ["renamed"]


@pytest.mark.parametrize(
    ("tool", "old", "new"),
    [
        ("values", "station", "stations"),
        ("stations", "station", "stations"),
        ("history", "station", "stations"),
    ],
)
def test_the_singular_of_a_list_is_refused_by_the_mcp_tool_naming_the_plural(tool: str, old: str, new: str) -> None:
    """The MCP tools take the plural, and refuse the singular by naming it, as the endpoints do (GH-2561)."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> None:
        async with Client(build_mcp_server(restapi.app)) as client:
            await client.call_tool(tool, {"provider": "dwd", "network": "observation", old: "x"})

    with pytest.raises(ToolError, match=f"{old} was renamed to {new}"):
        asyncio.run(call())


def test_the_one_reference_station_of_an_estimate_stays_singular_on_every_surface() -> None:
    """`interpolate` and `summarize` take one `station`, not a list, and the plural is not an alias of it (GH-2561)."""
    for endpoint, path in (("/api/interpolate", ("interpolate",)), ("/api/summarize", ("summarize",))):
        assert "station" in {
            p["name"] for p in restapi.app.openapi()["paths"][_versioned(endpoint)]["get"]["parameters"]
        }
        assert "station" in _cli_options(path)
        assert "stations" not in _cli_options(path)
    response = _rest("/api/interpolate", stations="00001", timestamp="2020-05")
    assert response.status_code == 422
    assert "renamed" not in response.text


# lists are comma-separated by contract


def test_the_openapi_document_has_each_list_as_one_comma_separated_value() -> None:
    """A list in a query is documented as `?parameters=a,b`, and the repeated key is left out of it (GH-2561)."""
    lists = [
        (path, parameter)
        for path, operations in restapi.app.openapi()["paths"].items()
        for operation in operations.values()
        for parameter in operation.get("parameters", [])
        if any(option.get("type") == "array" for option in parameter["schema"].get("anyOf", [parameter["schema"]]))
    ]
    assert {parameter["name"] for _, parameter in lists} >= {"parameters", "periods", "stations", "sections"}
    assert [(path, parameter["name"]) for path, parameter in lists if parameter.get("explode") is not False] == []
    assert {parameter.get("style") for _, parameter in lists} == {"form"}


@pytest.mark.parametrize("surface", ["cli", "rest"])
def test_a_list_is_read_comma_separated_and_repeated_alike(surface: str) -> None:
    """The comma-separated list is the contract; the repeated key is read as the same, and not documented (GH-2561)."""
    if surface == "rest":
        client = TestClient(restapi.app, raise_server_exceptions=False)
        base = {"provider": "dwd", "network": "observation", "parameters": PARAMETER}
        comma = client.get("/api/stations", params={**base, "stations": "00001,00002"})
        repeated = client.get("/api/stations", params={**base, "stations": ["00001", "00002"]})
        assert comma.status_code == repeated.status_code == 200, (comma.text, repeated.text)
        assert _json(comma.text) == _json(repeated.text)
        assert _ids(comma.json()) == {"00001", "00002"}
    else:
        comma = _cli("stations", "--stations=00001,00002")
        repeated = _cli("stations", "--stations=00001", "--stations=00002")
        # an option given twice is the last one given: a list is comma-separated here, and not repeated
        assert comma.exit_code == 0, comma.output
        assert _ids(json.loads(comma.stdout)) == {"00001", "00002"}
        assert _ids(json.loads(repeated.stdout)) == {"00002"}


# one boolean spelling

_TRUE = ["true", "1", "yes", "on", "t", "y", "TRUE", "True"]
_FALSE = ["false", "0", "no", "off", "f", "n", "FALSE", "False"]
_NOT_BOOLEAN = ["maybe", "2", "truee", "nope"]


@pytest.mark.parametrize("spelling", [*_TRUE, *_FALSE, *_NOT_BOOLEAN])
def test_a_boolean_is_spelled_the_same_on_the_command_line_and_over_rest(spelling: str) -> None:
    """`true`, `1`, `yes`, `on`, `t`, `y` and their opposites are a boolean on both, and nothing else is (GH-2561)."""
    rest = _rest("/api/stations", all="true", pretty=spelling)
    cli_result = _cli("stations", "--all", f"--pretty={spelling}")

    if spelling in _NOT_BOOLEAN:
        assert (rest.status_code, cli_result.exit_code) == (422, 2)
        return
    assert (rest.status_code, cli_result.exit_code) == (200, 0), (rest.text, cli_result.output)
    # the one value decides the same, whichever surface reads it
    assert ("\n" in rest.text) == ("\n" in cli_result.stdout.rstrip("\n")) == (spelling in _TRUE)


def test_every_boolean_option_is_one_option_whatever_the_command() -> None:
    """Each boolean option is on bare, and takes `=true` or `=false`: no flag takes no value (GH-2561)."""
    booleans = [(path, param) for path, param in _options_of_every_command() if param.type is click.BOOL]
    assert {param.opts[0] for _, param in booleans} >= {
        "--all",
        "--debug",
        "--pretty",
        "--with-metadata",
        "--humanize",
    }
    assert [
        (" ".join(path), param.opts[0])
        for path, param in booleans
        if (param.is_flag, param.flag_value) != (False, "true") or param.default not in {True, False}
    ] == []
    # the options that are no boolean take a value, so none is a bare flag of another kind
    assert [(" ".join(path), param.opts[0]) for path, param in _options_of_every_command() if param.is_flag] == []


@pytest.mark.parametrize("command", [["stations", "--all"], ["values", "--all", "--timestamp=2020-05"]])
def test_a_bare_boolean_is_on_and_a_boolean_with_a_value_is_that_value(command: list[str]) -> None:
    """`--with-metadata` is `--with-metadata=true`, as `--pretty` and `--all` are theirs (GH-2561)."""
    bare = _cli(*command, "--with-metadata")
    valued = _cli(*command, "--with-metadata=true")
    off = _cli(*command, "--with-metadata=false")

    assert bare.exit_code == valued.exit_code == off.exit_code == 0, (bare.output, off.output)
    assert _untimed(bare.stdout) == _untimed(valued.stdout)
    assert _untimed(bare.stdout) != _untimed(off.stdout)
    assert "parameters" in json.loads(bare.stdout)["metadata"]
    assert "parameters" not in json.loads(off.stdout)["metadata"]


# exclusive selections are one rule: the same error type, and the alternatives named


@pytest.mark.parametrize(
    ("selection", "error_type"),
    [
        pytest.param({}, "missing_one_of", id="none"),
        pytest.param({"stations": "00001", "name": "Dresden"}, "mutually_exclusive", id="stations-and-name"),
        pytest.param(
            {"latitude": "51", "longitude": "13", "rank": "2", "distance": "9"},
            "mutually_exclusive",
            id="rank-distance",
        ),
    ],
)
def test_a_bad_station_selection_is_the_same_refusal_on_every_surface(
    selection: dict[str, str], error_type: str
) -> None:
    """None, two or half of a station selection is the one error, which names the alternatives, everywhere (GH-2561)."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    rest = _rest("/api/values", **selection)
    assert rest.status_code == 422, rest.text
    assert {error["type"] for error in rest.json()["errors"]} == {error_type}
    named = "rank or distance" if "rank" in selection else "all, stations, wmo_id, wigos_id, icao_id, name, region"
    assert f"xactly one of {named}" in rest.json()["detail"]

    cli_result = _cli("values", *(f"--{key}={value}" for key, value in selection.items()))
    assert cli_result.exit_code == 2, cli_result.output
    option_names = (
        "'--rank' or '--distance'"
        if "rank" in selection
        else "'--all', '--stations', '--wmo-id', '--wigos-id', '--icao-id', '--name', '--region'"
    )
    assert f"one of {option_names}" in cli_result.output

    async def call() -> None:
        async with Client(build_mcp_server(restapi.app)) as client:
            await client.call_tool(
                "values", {"provider": "dwd", "network": "observation", "parameters": PARAMETER, **selection}
            )

    with pytest.raises(ToolError) as tool_error:
        asyncio.run(call())
    assert f"xactly one of {named}" in str(tool_error.value)


# the exclusive selections are stated in the OpenAPI document, from the definition the refusal is made by (GH-3134)

#: the operations that state a selection, each with the request model it is made of and the parameters the
#: request needs besides the selection
_SELECTION_ROUTES: dict[str, tuple[type[BaseModel], dict[str, str]]] = {
    "/api/v1/stations": (core.StationsRequest, {"provider": "dwd", "network": "observation", "parameters": PARAMETER}),
    "/api/v1/values": (core.ValuesRequest, {"provider": "dwd", "network": "observation", "parameters": PARAMETER}),
    "/api/v1/history": (core.HistoryRequest, {"provider": "dwd", "network": "observation", "parameters": PARAMETER}),
    "/api/v1/statistics": (
        core.StatisticsRequest,
        {"provider": "dwd", "network": "observation", "parameters": PARAMETER, "aggregate": "count"},
    ),
    "/api/v1/interpolate": (
        core.RestInterpolationRequest,
        {"provider": "dwd", "network": "observation", "parameters": PARAMETER, "timestamp": "2020-05-02"},
    ),
    "/api/v1/summarize": (
        core.RestSummaryRequest,
        {"provider": "dwd", "network": "observation", "parameters": PARAMETER, "timestamp": "2020-05-02"},
    ),
}


#: the tools of the MCP server that are these operations
_SELECTION_TOOLS = {"stations", "values", "history", "interpolate", "summarize"}


def _operation(path: str) -> dict[str, Any]:
    """Give the operation of the served OpenAPI document that answers `path`."""
    return restapi.app.openapi()["paths"][path]["get"]


def _as_query(value: Any) -> str:  # noqa: ANN401
    """Write the value of a parameter as a client writes it in a query: a list comma-separated (`explode: false`)."""
    if isinstance(value, list):
        return ",".join(value)
    return str(value).lower() if isinstance(value, bool) else str(value)


def _example_query(*names: str, path: str) -> dict[str, str]:
    """Give the examples the document has for the parameters `names` of an operation, as a query."""
    examples = {p["name"]: p["examples"]["example"]["value"] for p in _operation(path)["parameters"] if "examples" in p}
    return {name: _as_query(examples[name]) for name in names}


def _alternatives(path: str) -> list[dict[str, str]]:
    """Give each alternative the document states for an operation as a query of its examples, the point with a rank."""
    selection = _operation(path)["x-wetterdienst-selection"]
    point_asks = [then["when"] for then in selection.get("then", [])]
    return [
        _example_query(*group, *(["rank"] if list(group) in point_asks else []), path=path)
        for group in selection["exactly_one_of"]
    ]


def test_the_operations_that_state_a_selection_are_the_ones_whose_request_has_one() -> None:
    """An operation has `x-wetterdienst-selection` when its request model has a selection, and none else does."""
    document = restapi.app.openapi()
    stated = {
        path: operation["get"]["x-wetterdienst-selection"]
        for path, operation in document["paths"].items()
        if "get" in operation and "x-wetterdienst-selection" in operation["get"]
    }
    assert stated.keys() == _SELECTION_ROUTES.keys()
    for path, (model, _) in _SELECTION_ROUTES.items():
        assert stated[path] == model.selection.document()


@pytest.mark.parametrize("path", _SELECTION_ROUTES)
def test_the_document_says_what_the_refusal_of_no_selection_says(path: str) -> None:
    """The alternatives of an operation, and the sentence of each parameter, are what the server refuses with."""
    _, base = _SELECTION_ROUTES[path]
    operation = _operation(path)
    selection = operation["x-wetterdienst-selection"]

    refused = TestClient(restapi.app, raise_server_exceptions=False).get(path, params=base)

    assert refused.status_code == 422, refused.text
    (error,) = refused.json()["errors"]
    assert error["type"] == "missing_one_of"
    assert error["ctx"]["one_of"] == selection["exactly_one_of"]
    described = {p["name"]: p["description"] for p in operation["parameters"]}
    named = [name for group in selection["exactly_one_of"] for name in group]
    for name in named:
        assert f"{error['msg']}." in described[name], name
    # every parameter it names is one the operation takes, with an example
    assert set(named) <= {p["name"] for p in operation["parameters"] if "examples" in p}


@pytest.mark.parametrize("path", ["/api/v1/stations", "/api/v1/values"])
def test_the_document_says_what_the_refusal_of_a_point_without_a_measure_says(path: str) -> None:
    """A point needs a `rank` or a `distance`, which are not given alone: the document says what is refused."""
    _, base = _SELECTION_ROUTES[path]
    operation = _operation(path)
    selection = operation["x-wetterdienst-selection"]
    described = {p["name"]: p["description"] for p in operation["parameters"]}
    client = TestClient(restapi.app, raise_server_exceptions=False)

    point = client.get(path, params={**base, **_example_query("latitude", "longitude", path=path)})
    (error,) = point.json()["errors"]
    assert point.status_code == 422
    assert error["type"] == "missing_one_of"
    assert error["ctx"]["one_of"] == selection["then"][0]["exactly_one_of"]
    assert selection["then"][0]["when"] == ["latitude", "longitude"]
    for name in ("latitude", "longitude", "rank", "distance"):
        assert f"{error['msg']}." in described[name], name

    for name in ("rank", "distance"):
        alone = client.get(path, params={**base, "all": "true", **_example_query(name, path=path)})
        (error,) = alone.json()["errors"]
        assert alone.status_code == 422
        assert error["type"] == "requires"
        assert error["ctx"]["requires"] == selection["requires"][name]
        assert f"{error['msg']}." in described[name]


@pytest.mark.parametrize("path", _SELECTION_ROUTES)
def test_every_alternative_the_document_states_is_made_by_its_examples_and_no_two_are_allowed(path: str) -> None:
    """The examples of an alternative are a request the model accepts, and two alternatives together are refused."""
    model, base = _SELECTION_ROUTES[path]
    alternatives = _alternatives(path)
    assert len(alternatives) == len(model.selection.exactly_one_of)

    for alternative in alternatives:
        model.model_validate({**base, **alternative})
    for i, first in enumerate(alternatives):
        for second in alternatives[i + 1 :]:
            with pytest.raises(core.ValidationError) as refused:
                model.model_validate({**base, **first, **second})
            assert {error["type"] for error in refused.value.errors()} == {"mutually_exclusive"}


@pytest.mark.parametrize("path", _SELECTION_ROUTES)
def test_each_example_of_a_selection_is_a_value_its_parameter_takes(path: str) -> None:
    """An example is a value of the schema of its parameter, so a generated client is given a valid one."""
    jsonschema = pytest.importorskip("jsonschema")
    for parameter in _operation(path)["parameters"]:
        if "examples" in parameter:
            jsonschema.validate(parameter["examples"]["example"]["value"], parameter["schema"])


@pytest.mark.parametrize("path", ["/api/v1/stations", "/api/v1/values"])
def test_the_server_answers_the_examples_of_each_alternative_on_a_small_network(path: str) -> None:
    """The examples of each alternative pass the validation and the lookup of a network of 8 stations (not refused).

    That is all it shows. A real network is larger, and a server refuses a request that reads more stations than it
    allows (`all=true` on `values` over DWD reads 573 and is a 400 at the default limit). `history` reads the network's
    metadata from upstream, which the stand-in does not serve; it, `interpolate` and `summarize` are not run here, only
    held to the model and to the schemas of their parameters.
    """
    _, base = _SELECTION_ROUTES[path]
    client = TestClient(restapi.app, raise_server_exceptions=False)

    for alternative in _alternatives(path):
        answered = client.get(path, params={**base, **alternative})
        if "region" in alternative:
            # the stand-in's stations are all in one region, which is not an example's: refused with the ones there are
            assert answered.status_code == 400, (alternative, answered.text[:300])
            assert "The regions there are: Sachsen." in answered.json()["detail"]
            assert client.get(path, params={**base, "region": "sachsen"}).status_code == 200
            continue
        # the stand-in network has no station by the name or at the place of an example: an empty answer, still a 200
        assert answered.status_code == 200, (alternative, answered.text[:300])


#: what each operation takes, written out here and not read from the document or the model, so that the tests below
#: hold both to it from outside (GH-3134)
_STATION_GROUPS = [
    ["all"],
    ["stations"],
    ["wmo_id"],
    ["wigos_id"],
    ["icao_id"],
    ["name"],
    ["region"],
    ["latitude", "longitude"],
    ["left", "bottom", "right", "top"],
]
# fewer than `values`: no bounding box and no list of WMO, WIGOS or ICAO ids (GH-4412)
_STATISTICS_GROUPS = [["all"], ["stations"], ["name"], ["region"], ["latitude", "longitude"]]
_EXPECTED_GROUPS = {
    "/api/v1/stations": _STATION_GROUPS,
    "/api/v1/values": _STATION_GROUPS,
    "/api/v1/history": [["all"], ["stations"]],
    "/api/v1/statistics": _STATISTICS_GROUPS,
    "/api/v1/interpolate": [["station"], ["latitude", "longitude"]],
    "/api/v1/summarize": [["station"], ["latitude", "longitude"]],
}
#: parameters to combine, as a client writes them
_ATOMS = {
    "all": {"all": "true"},
    "stations": {"stations": "01048"},
    "wmo_id": {"wmo_id": "10381"},
    "wigos_id": {"wigos_id": "0-20000-0-10381"},
    "icao_id": {"icao_id": "EDDH"},
    "name": {"name": "Dresden"},
    "region": {"region": "Sachsen"},
    "point": {"latitude": "51.05", "longitude": "13.74"},
    "latitude": {"latitude": "51.05"},
    "box": {"left": "13", "bottom": "50", "right": "14", "top": "52"},
    "box without top": {"left": "13", "bottom": "50", "right": "14"},
    "station": {"station": "01048"},
    "rank": {"rank": "3"},
    "distance": {"distance": "25"},
}


def _is_accepted(path: str, keys: set[str]) -> bool:
    """Say, from the rules as written for a client, whether a request giving `keys` makes exactly one selection."""
    made = [group for group in _EXPECTED_GROUPS[path] if keys & set(group)]
    if len(made) != 1 or not set(made[0]) <= keys:
        return False
    if _EXPECTED_GROUPS[path] in (_STATION_GROUPS, _STATISTICS_GROUPS):
        point = {"latitude", "longitude"} <= keys
        # a point wants a rank or a distance, not both; a distance wants a point, a rank a point or a name
        if point and len(keys & {"rank", "distance"}) != 1:
            return False
        if "distance" in keys and not point:
            return False
        if "rank" in keys and not (point or "name" in keys):
            return False
    return True


@pytest.mark.parametrize("path", _SELECTION_ROUTES)
def test_the_document_and_the_refusal_are_the_rules_as_written_for_a_client(path: str) -> None:
    """The groups of the document, and the requests the model takes, are those the rules say, over 3 parameters at most.

    The expectation is written above and does not come from the `Selection` that the document and the model are made
    of, so a change to it that was not meant fails here (GH-3134).
    """
    model, base = _SELECTION_ROUTES[path]
    assert _operation(path)["x-wetterdienst-selection"]["exactly_one_of"] == _EXPECTED_GROUPS[path]
    taken = set(model.model_fields)
    atoms = {name: query for name, query in _ATOMS.items() if set(query) <= taken}

    checked = 0
    for size in range(4):
        for names in itertools.combinations(atoms, size):
            queries = [atoms[name] for name in names]
            keys = [key for query in queries for key in query]
            if len(keys) != len(set(keys)):
                continue
            try:
                model.model_validate({**base, **{key: value for query in queries for key, value in query.items()}})
                accepted = True
            except core.ValidationError:
                accepted = False
            assert accepted == _is_accepted(path, set(keys)), names
            checked += 1
    assert checked > len(atoms)


@pytest.mark.parametrize("path", _SELECTION_ROUTES)
def test_what_the_document_says_a_parameter_needs_is_refused_when_it_is_missing(path: str) -> None:
    """Every `then` and `requires` of the document is enforced by the model of its operation, not only stated."""
    model, base = _SELECTION_ROUTES[path]
    selection = _operation(path)["x-wetterdienst-selection"]
    first = _example_query(*selection["exactly_one_of"][0], path=path)

    for field, needs in selection.get("requires", {}).items():
        lacking = {key: value for key, value in first.items() if key not in {n for group in needs for n in group}}
        with pytest.raises(core.ValidationError) as refused:
            model.model_validate({**base, **lacking, **_example_query(field, path=path)})
        assert {error["type"] for error in refused.value.errors()} == {"requires"}, field
    for then in selection.get("then", []):
        point = _example_query(*then["when"], path=path)
        with pytest.raises(core.ValidationError) as refused:
            model.model_validate({**base, **point})
        assert {error["type"] for error in refused.value.errors()} == {"missing_one_of"}


def test_the_tools_of_the_mcp_server_do_not_carry_the_selection_examples() -> None:
    """The examples and the sentences are on the parameters of the document, not on the schemas of the tools (#3546)."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def tools() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as client:
            return await client.list_tools()

    selection_tools = [tool for tool in asyncio.run(tools()) if tool.name in _SELECTION_TOOLS]

    assert {tool.name for tool in selection_tools} == _SELECTION_TOOLS
    for tool in selection_tools:
        for name, schema in tool.input_schema["properties"].items():
            assert "example" not in schema, (tool.name, name)
            assert "examples" not in schema, (tool.name, name)
            assert "is required" not in schema.get("description", ""), (tool.name, name)


@pytest.mark.parametrize("given", [["00001", "00002"], "00001,00002"])
def test_an_mcp_list_argument_is_a_list_or_one_comma_separated_string(given: list[str] | str) -> None:
    """A tool takes a list as the JSON array its schema says, and as the comma-separated string (GH-2561)."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as client:
            result = await client.call_tool(
                "stations",
                {
                    "provider": "dwd",
                    "network": "observation",
                    "parameters": PARAMETER,
                    "stations": given,
                    "format": "json",
                },
            )
            return result.structured_content

    answer = asyncio.run(call())
    assert _ids(answer.get("result", answer)) == {"00001", "00002"}


@pytest.mark.parametrize(
    ("command", "option"),
    [("history", "--section"), ("values", "--start_date"), ("stations", "--statio")],
)
def test_an_option_that_was_never_renamed_is_clicks_own_refusal(command: str, option: str) -> None:
    """Only a name an option had is told as a rename: a typo, or a name a refusal answers for, is click's (GH-2561)."""
    result = CliRunner().invoke(cli, [command, f"{option}=x"])
    assert result.exit_code == 2, result.output
    assert "was renamed" not in result.output
    assert is_no_such_option(result.output, option)


@pytest.mark.parametrize("option", ["--lead-time", "--issue"])
def test_stations_on_the_command_line_do_not_take_the_run(option: str) -> None:
    """`stations` has no `--lead-time` and `--issue`, the run being chosen for `values`, which has them (GH-3056).

    0.156.0 added them to satisfy the parity test, and they changed nothing in the list.
    """
    result = _cli("stations", "--all", f"{option}=long")
    assert result.exit_code == 2, result.output
    assert is_no_such_option(result.output, option)
    assert {"lead_time", "issue"} <= set(_cli_options(("values",)))


@pytest.mark.parametrize("name", ["lead_time", "issue"])
def test_stations_over_rest_refuse_the_run(name: str) -> None:
    """`/api/stations` answers a run with a 422, as it does any parameter it does not take (GH-3056, GH-3061).

    0.156.0 took the pair onto `stations` to satisfy this file, and they changed nothing in the list;
    the command line and the tool dropped them in GH-3056, REST now does too.
    """
    response = TestClient(restapi.app).get(
        _versioned("/api/stations"),
        params={"provider": "dwd", "network": "observation", "parameters": "daily/kl", "all": "true", name: "long"},
    )
    assert response.status_code == 422, response.text
    assert name in response.text
    parameters = restapi.app.openapi()["paths"][_versioned("/api/stations")]["get"]["parameters"]
    assert name not in {p["name"] for p in parameters}
    assert {"lead_time", "issue"} <= {
        p["name"] for p in restapi.app.openapi()["paths"][_versioned("/api/values")]["get"]["parameters"]
    }


@pytest.mark.parametrize("name", ["lead_time", "issue"])
def test_the_stations_tool_refuses_the_run(name: str) -> None:
    """The MCP `stations` tool does not take the run, and a call giving it is refused, as for any other argument."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    async def call() -> None:
        async with Client(build_mcp_server(restapi.app)) as client:
            await client.call_tool("stations", {"provider": "dwd", "network": "observation", name: "long"})

    with pytest.raises(ToolError, match=f"{name} is not an argument of stations"):
        asyncio.run(call())
    # the tools that read a run keep it
    assert {"lead_time", "issue"} <= set(_tools()["values"]["properties"])


# a failure is the same classification on REST and in the MCP tools (GH-2561, GH-2984)


def _classified_failures() -> list[Any]:
    from wetterdienst import exceptions  # noqa: PLC0415

    timeout = exceptions.DownloadError("https://opendata.example.org/file.zip", "timed out")
    timeout.__cause__ = TimeoutError()
    return [
        pytest.param(exceptions.RequestError("the request cannot be served"), 400, id="request"),
        pytest.param(exceptions.StationNotFoundError("no such station"), 404, id="not-found"),
        pytest.param(exceptions.CredentialRejectedError("WD_AUTH__X was rejected"), 501, id="credential"),
        pytest.param(exceptions.MissingDependencyError("pip install x"), 501, id="dependency"),
        pytest.param(exceptions.DownloadError("https://opendata.example.org/file.zip", "503"), 502, id="download"),
        pytest.param(
            exceptions.NoInternetError("No internet connection: could not reach https://x"), 503, id="offline"
        ),
        pytest.param(timeout, 504, id="timeout"),
        pytest.param(RuntimeError("/srv/secret/path"), 500, id="bug"),
    ]


@pytest.mark.parametrize(("error", "status"), _classified_failures())
def test_a_failure_is_classified_alike_over_rest_and_through_the_mcp_tool(
    monkeypatch: pytest.MonkeyPatch, error: BaseException, status: int
) -> None:
    """One exception gets one status and one sentence on REST and as a tool error, not each surface's own (GH-2561).

    The tool error is made from the REST API's problem, so it carries the status and the `detail`
    over, and whatever the REST API leaves out of the `detail` -- a path, a URL, a setting -- is
    left out of the tool error too. An exception no endpoint handled is covered by
    `test_an_unhandled_exception_is_the_fixed_500_over_http_and_through_mcp` (GH-2984).
    """
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.exceptions import ToolError  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    def raises(**_kwargs: object) -> None:
        raise error

    monkeypatch.setattr("wetterdienst.ui.restapi.get_values", raises)
    arguments = {"provider": "dwd", "network": "observation", "parameters": PARAMETER, "stations": "00001"}

    rest = _rest("/api/values", stations="00001")
    assert rest.status_code == status, rest.text
    assert rest.headers["content-type"] == "application/problem+json"
    detail = rest.json()["detail"]

    async def call() -> None:
        async with Client(build_mcp_server(restapi.app)) as client:
            await client.call_tool("values", arguments)

    with pytest.raises(ToolError) as tool_error:
        asyncio.run(call())
    message = str(tool_error.value)
    assert f"HTTP error {status}" in message
    assert detail in message
    for secret in ("/srv/secret/path", "opendata.example.org", "WD_AUTH__X"):
        assert secret not in message or secret in detail, secret


# the metadata block says what the request resolved to


def test_the_stations_selected_by_id_are_told_as_such() -> None:
    """A selection by `station_id` is told as that, with the ids that are in the answer and not those that are not."""
    metadata = _rest("/api/stations", stations="00001,99999").json()["metadata"]

    assert metadata["request"]["stations"] == {"filter": "by_station_id", "count": 1, "ids": ["00001"]}
    assert metadata["request"]["provider"] == "dwd"
    assert [warning["code"] for warning in metadata["warnings"]] == ["unknown-station"]


def test_readings_dropped_for_being_a_missing_value_marker_are_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """The readings that are a marker for a missing value leave with the nulls, and the answer says how many."""
    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def marked(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        df = original(self, station_id, parameter_or_dataset)
        return df.with_columns(
            pl.when(pl.col("timestamp") == dt.datetime(2020, 5, 1, tzinfo=UTC))
            .then(None)
            .otherwise(pl.col("value"))
            .alias("value"),
            pl.when(pl.col("timestamp") == dt.datetime(2020, 5, 1, tzinfo=UTC))
            .then(pl.lit("raw:-999"))
            .otherwise(pl.col("quality_flags"))
            .alias("quality_flags"),
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", marked)

    dropped = _rest("/api/values", stations="00001,00002", timestamp="2020-05").json()
    kept = _rest("/api/values", stations="00001,00002", timestamp="2020-05", drop_nulls="false").json()

    assert [warning["code"] for warning in dropped["metadata"]["warnings"]] == ["missing-value-marker"]
    assert dropped["metadata"]["warnings"][0]["message"].startswith("2 readings")
    assert "2020-05-01" not in {row["timestamp"][:10] for row in dropped["values"]}
    # kept as null, the readings carry the marker in their flags, and are counted all the same
    assert {row["quality_flags"] for row in kept["values"] if row["value"] is None} == {"raw:-999"}
    assert kept["metadata"]["warnings"][0]["message"].startswith("2 readings")


# a requested parameter the source holds no values for is told as such, once, on every surface (GH-3539)

_EMPTY = "daily/kl/sunshine_duration"
_EMPTY_NAME = "daily/climate_summary/sunshine_duration"
_FULL = "daily/kl/temperature_air_mean_2m"
_CODE = "parameter-without-rows"


def _all_of_the_dataset() -> list[str]:
    """Name every parameter of `daily/kl` as the source does."""
    return [parameter.name_original for parameter in DwdObservationRequest.metadata["daily"]["kl"]]


def _holding_none_of(monkeypatch: pytest.MonkeyPatch, *names: str, stations: set[str] | None = None) -> None:
    """Have the source hold nothing of the parameters `names` (their original names), at `stations` if named."""
    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        df = original(self, station_id, parameter_or_dataset)
        if stations is not None and station_id not in stations:
            return df
        return df.filter(~pl.col("parameter").is_in(names))

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def _told(
    parameters: list[str] | str,
    stations: list[str],
    *,
    window: tuple[str, str] = ("2020-05-01", "2020-05-03"),
    **kwargs: Any,  # noqa: ANN401
) -> list[dict[str, Any]]:
    """Read the values in the library and give the warnings `parameter-without-rows` the answer would carry."""
    begin_response()
    request = DwdObservationRequest(parameters=parameters, start=window[0], end=window[1], **kwargs)
    request.filter_by_station_id(stations).values().all()
    return [warning for warning in recorded_warnings() if warning["code"] == _CODE]


def test_a_named_parameter_without_a_row_is_told_with_the_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer says the source holds none of it, naming the parameter and the stations, one warning for both."""
    _holding_none_of(monkeypatch, "sdk")

    (warning,) = _told([_EMPTY, _FULL], ["00001", "00002"])

    assert warning["parameter"] == _EMPTY_NAME
    assert warning["stations"] == ["00001", "00002"]
    assert warning["message"] == (
        "The source has no values for daily/climate_summary/sunshine_duration at stations 00001, 00002 "
        "from 2020-05-01 to 2020-05-03. Leave it out, or try another station or window."
    )
    assert len(warning["message"]) <= 250


def test_a_parameter_with_rows_is_not_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parameter that came back with rows has no warning, nor have the others of the request."""
    assert _told([_FULL], ["00001"]) == []
    _holding_none_of(monkeypatch, "sdk")
    assert [w["parameter"] for w in _told([_EMPTY, _FULL], ["00001"])] == [_EMPTY_NAME]


def test_a_parameter_that_one_of_the_stations_has_is_not_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """One station with a row is the source holding it: the warning is for a parameter no station has."""
    _holding_none_of(monkeypatch, "sdk", stations={"00001"})

    assert _told([_EMPTY], ["00001", "00002"]) == []
    assert [w["stations"] for w in _told([_EMPTY], ["00001"])] == [["00001"]]


def test_a_dataset_is_not_told_by_its_parameters_but_when_it_has_no_row_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dataset asked for whole has a warning only when none of its parameters has a row, and then one."""
    _holding_none_of(monkeypatch, "sdk", "rsk")
    assert _told("daily/kl", ["00001"]) == []

    _holding_none_of(monkeypatch, *_all_of_the_dataset())
    (warning,) = _told("daily/kl", ["00001", "00002"])
    assert warning["parameter"] == "daily/climate_summary"
    assert warning["stations"] == ["00001", "00002"]
    assert "any parameter of daily/climate_summary" in warning["message"]


def test_a_parameter_named_in_an_empty_dataset_is_told_by_its_own_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parameter asked for by name beside its whole dataset keeps its warning, and the dataset adds none."""
    _holding_none_of(monkeypatch, *_all_of_the_dataset())

    assert [w["parameter"] for w in _told(["daily/kl", _EMPTY], ["00001"])] == [_EMPTY_NAME]


def test_readings_all_null_and_dropped_are_no_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parameter whose readings are all null has no row once `drop_nulls` has dropped them; kept, it has rows."""
    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def nulls(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        df = original(self, station_id, parameter_or_dataset)
        return df.with_columns(
            pl.when(pl.col("parameter") == "sdk").then(None).otherwise(pl.col("value")).alias("value")
        )

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", nulls)

    assert [w["parameter"] for w in _told([_EMPTY, _FULL], ["00001"])] == [_EMPTY_NAME]
    assert _told([_EMPTY, _FULL], ["00001"], options={"drop_nulls": False}) == []


def test_a_station_the_window_precedes_is_not_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station that begins after the window ends was not read, and another warning or none explains it."""
    _holding_none_of(monkeypatch, "sdk")
    begin_response()
    request = DwdObservationRequest(parameters=[_EMPTY], start="1935-01-01", end="1935-01-31")
    request.filter_by_station_id(["00001", "00005"]).values().all()

    (warning,) = [w for w in recorded_warnings() if w["code"] == _CODE]
    assert warning["stations"] == ["00001"]


def test_a_list_of_stations_is_cut_and_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parameter that a whole network lacks does not list every station: the first ones, and how many there are."""
    _holding_none_of(monkeypatch, "sdk")
    monkeypatch.setattr("wetterdienst.model.parameter_rows.MAX_STATIONS_LISTED", 2)

    (warning,) = _told([_EMPTY], ["00001", "00002", "00003"])

    assert warning["stations"] == ["00001", "00002"]
    assert "3 stations, the first 2 of them 00001, 00002" in warning["message"]


def test_an_estimate_does_not_tell_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A summary reads the stations around a point, most of which lack a parameter, and it does not warn of that."""
    _holding_none_of(monkeypatch, "sdk")
    begin_response()

    DwdObservationRequest(parameters=[_EMPTY], start="2020-05-01", end="2020-05-03").summarize(_POINT)

    assert [w for w in recorded_warnings() if w["code"] == _CODE] == []


def _surfaces(parameters: str) -> dict[str, list[dict[str, Any]]]:
    """Ask the library, the command line, REST (JSON and NDJSON) and the MCP tool for the values of one station."""
    pytest.importorskip("fastmcp")
    import asyncio  # noqa: PLC0415

    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    begin_response()
    request = DwdObservationRequest(parameters=parameters, start="2020-05-01", end="2020-05-31 23:59:59")
    request.filter_by_station_id("00001").values().all()
    library = recorded_warnings()
    cli_result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=observation",
            f"--parameters={parameters}",
            "--stations=00001",
            "--timestamp=2020-05",
        ],
    )
    assert cli_result.exit_code == 0, cli_result.output
    rest_response = _rest("/api/values", parameters=parameters, stations="00001", timestamp="2020-05")
    assert rest_response.status_code == 200, rest_response.text
    streamed = _rest("/api/values", parameters=parameters, stations="00001", timestamp="2020-05", format="ndjson")
    assert streamed.status_code == 200, streamed.text

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(restapi.app)) as client:
            result = await client.call_tool(
                "values",
                {
                    "provider": "dwd",
                    "network": "observation",
                    "parameters": parameters,
                    "stations": "00001",
                    "timestamp": "2020-05",
                    "format": "json",
                },
            )
            return result.structured_content

    answer = asyncio.run(call())
    lines = [json.loads(line) for line in streamed.text.splitlines()]
    assert _json(cli_result.stdout)["metadata"] == _json(rest_response.text)["metadata"]
    return {
        "library": library,
        "cli": json.loads(cli_result.stdout)["metadata"]["warnings"],
        "rest": rest_response.json()["metadata"]["warnings"],
        "ndjson": lines[-1]["end"]["warnings"],
        "mcp": answer.get("result", answer)["metadata"]["warnings"],
    }


def test_a_parameter_without_rows_is_told_alike_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The library, the command line, REST (JSON and NDJSON) and the MCP tool say the same; REST sets the header."""
    _holding_none_of(monkeypatch, "sdk")

    told = _surfaces(_EMPTY)

    assert [w["parameter"] for w in told["rest"]] == [_EMPTY_NAME]
    assert told["rest"][0]["stations"] == ["00001"]
    assert told["rest"][0]["message"].startswith("The source has no values for daily/climate_summary/sunshine")
    assert told["cli"] == told["rest"] == told["ndjson"] == told["mcp"] == told["library"]
    rest = _rest("/api/values", parameters=_EMPTY, stations="00001", timestamp="2020-05")
    assert rest.headers["X-Wetterdienst-Warnings"] == _CODE
    assert rest.json()["metadata"]["counts"]["rows"] == 0


def test_a_dataset_with_rows_is_told_of_nothing_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """A whole dataset one of whose parameters is empty has no warning, which is what the REST plumbing keeps of it."""
    _holding_none_of(monkeypatch, "sdk")

    assert _surfaces("daily/kl") == {surface: [] for surface in ("library", "cli", "rest", "ndjson", "mcp")}


def test_a_dataset_without_rows_is_told_once_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """A whole dataset the source holds nothing of is one warning whatever the number of its parameters."""
    _holding_none_of(monkeypatch, *_all_of_the_dataset())

    told = _surfaces("daily/kl")

    assert [w["parameter"] for w in told["rest"]] == ["daily/climate_summary"]
    assert told["cli"] == told["rest"] == told["ndjson"] == told["mcp"] == told["library"]


def test_an_interpolation_does_not_tell_it_either(monkeypatch: pytest.MonkeyPatch) -> None:
    """An interpolation reads the stations around a point as a summary does, and does not warn of one that lacks it."""
    _holding_none_of(monkeypatch, "tmk")
    begin_response()

    DwdObservationRequest(parameters=[_FULL], start="2020-05-01", end="2020-05-03").interpolate(_POINT)

    assert [w for w in recorded_warnings() if w["code"] == _CODE] == []


def test_rows_outside_the_window_are_no_rows_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parameter the source holds, but not in the window, has none in the answer, and the warning says the window."""
    # the stub holds May 2020 for every parameter
    told = _told([_EMPTY, _FULL], ["00001"], window=("2020-06-01", "2020-06-02"))

    assert [w["parameter"] for w in told] == [_EMPTY_NAME, "daily/climate_summary/temperature_air_mean_2m"]
    assert all("from 2020-06-01 to 2020-06-02." in w["message"] for w in told)
    assert _told([_FULL], ["00001"]) == []
    del monkeypatch


def test_a_station_that_is_not_listed_for_a_dataset_is_not_read_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The index lists the station for `climate_summary` only: a parameter of another is not its to lack."""
    _holding_none_of(monkeypatch, "sdk", "rs")
    more_precip = "daily/precipitation_more/precipitation_amount"

    told = _told([_EMPTY, more_precip], ["00001"])

    assert [w["parameter"] for w in told] == [_EMPTY_NAME]


def test_periods_that_hold_back_the_source_are_said_to_be_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request narrowed by `periods` says the answer is of those, and what to ask instead."""
    _holding_none_of(monkeypatch, "sdk")

    (narrowed,) = _told([_EMPTY], ["00001"], periods="recent")
    (all_periods,) = _told([_EMPTY], ["00001"], periods=["recent", "historical"])
    (unnarrowed,) = _told([_EMPTY], ["00001"])

    assert narrowed["message"] == (
        "The source has no values for daily/climate_summary/sunshine_duration at station 00001 from 2020-05-01 to "
        "2020-05-03 in the periods asked for (recent). Try without `periods`."
    )
    assert "periods" not in all_periods["message"]
    assert "periods" not in unnarrowed["message"]
    # the same over REST
    rest = _rest("/api/values", parameters=_EMPTY, stations="00001", timestamp="2020-05", periods="recent")
    assert rest.json()["metadata"]["warnings"][0]["message"] == narrowed["message"].replace("2020-05-03", "2020-05-31")


def test_the_periods_are_said_to_narrow_only_the_datasets_they_narrowed() -> None:
    """`periods` of historical and recent leave out nothing of `daily/kl` and the `now` of the one-minute data."""
    request = DwdObservationRequest(
        parameters=[_EMPTY, "1_minute/precipitation/precipitation_amount"], periods=["historical", "recent"]
    )
    daily = request.metadata["daily"]["climate_summary"]
    minute = request.metadata["1_minute"]["precipitation"]

    assert request._narrowed_by(daily) == []  # noqa: SLF001
    assert request._narrowed_by(minute) == [  # noqa: SLF001
        ("the periods asked for (historical, recent)", "try without `periods`")
    ]


def _rows_of(request: Any, dataset: Any, window: tuple[dt.datetime, dt.datetime] | None = None) -> list[dict[str, Any]]:  # noqa: ANN401
    """Give the warning a walk over one station that found no row of the request's only parameter tells."""
    from wetterdienst.model.parameter_rows import ParameterRows  # noqa: PLC0415

    begin_response()
    rows = ParameterRows(request, *(window or (None, None)))
    rows.examine("10001", [dataset])
    rows.warn()
    return recorded_warnings()


def test_a_run_and_a_lead_time_that_hold_back_the_source_are_named() -> None:
    """A forecast request for one run, or one lead time, says so; one that named neither does not (GH-3539)."""
    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415
    from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest  # noqa: PLC0415
    from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest  # noqa: PLC0415

    issue = dt.datetime(2026, 10, 28, 9, tzinfo=UTC)
    parameter = "hourly/large/temperature_air_max_2m_last_12h"
    mosmix = DwdMosmixRequest(parameters=parameter, issue=issue)
    swsmos = DwdSwsmosRequest(parameters="hourly/data", issue=issue)
    dmo_parameter = "hourly/icon/temperature_air_2m"
    asked = DwdDmoRequest(parameters=dmo_parameter, issue=issue, lead_time="short")
    default = DwdDmoRequest(parameters=dmo_parameter)

    large = mosmix.metadata["hourly"]["large"]
    icon = asked.metadata["hourly"]["icon"]
    assert mosmix._narrowed_by(large) == [("the run issued 2026-10-28 09 UTC", None)]  # noqa: SLF001
    assert swsmos._narrowed_by(swsmos.metadata["hourly"]["data"]) == [  # noqa: SLF001
        ("the run issued 2026-10-28 09 UTC", None)
    ]
    # DMO runs at 00 and 12 UTC
    assert asked._narrowed_by(icon) == [  # noqa: SLF001
        ("the run issued 2026-10-28 00 UTC", None),
        ("the lead time asked for (short)", "try the other `lead_time`"),
    ]
    # the short run is what a request reads where it named no lead time, which is no asking
    assert default._narrowed_by(icon) == []  # noqa: SLF001
    assert DwdMosmixRequest(parameters=parameter)._narrowed_by(large) == []  # noqa: SLF001

    # through the warning: a run is named without a hint to ask for another (no run has Los Angeles' TX), a lead time
    # with one, a request that named neither says neither
    (told,) = _rows_of(mosmix, large)
    assert told["message"] == (
        "The source has no values for hourly/large/temperature_air_max_2m_last_12h at station 10001 in the run issued "
        "2026-10-28 09 UTC. Leave it out, or try another station or window."
    )
    (told,) = _rows_of(asked, icon)
    assert "in the run issued 2026-10-28 00 UTC and in the lead time asked for (short)." in told["message"]
    assert told["message"].endswith("Try the other `lead_time`.")
    (told,) = _rows_of(default, icon)
    assert "lead time" not in told["message"]
    assert len(told["message"]) <= 250


@pytest.mark.parametrize(
    "window",
    [
        pytest.param(("2020-05-01", "2020-05-03"), id="past"),
        pytest.param(("2099-05-01", "2099-05-03"), id="future"),
        pytest.param((_TODAY.strftime("%Y-%m-%d"), _TODAY.strftime("%Y-%m-%d")), id="today"),
    ],
)
def test_a_window_that_reaches_the_present_is_told_as_any_other(
    monkeypatch: pytest.MonkeyPatch, window: tuple[str, str]
) -> None:
    """Nothing is said of the source being behind: a late source cannot be told from one that never reports it."""
    _holding_none_of(monkeypatch, "sdk")

    (warning,) = _told([_EMPTY], ["00001"], window=window)

    assert "Leave it out, or try another station or window." in warning["message"]
    assert "published" not in warning["message"]
    assert "later" not in warning["message"]
    assert len(warning["message"]) <= 250


def test_a_window_of_a_day_or_of_minutes_is_written_as_such() -> None:
    """A window of whole days is told in days, one of hours in minutes of UTC."""
    from wetterdienst.model.parameter_rows import _window  # noqa: PLC0415

    day = dt.datetime(2020, 5, 1, tzinfo=UTC)
    assert _window(day, day.replace(hour=23, minute=59)) == " on 2020-05-01"
    assert _window(day, day.replace(day=3, hour=23, minute=59)) == " from 2020-05-01 to 2020-05-03"
    assert _window(day.replace(hour=6), day.replace(hour=12)) == " from 2020-05-01 06:00 to 2020-05-01 12:00 UTC"
    assert _window(None, None) == ""


# a file the provider lets go drops its station from the warning, and no other


def _letting_go(monkeypatch: pytest.MonkeyPatch, stations: set[str], *, whole_request: bool = False) -> None:
    """Have the source hold nothing of `sdk`, and the provider let go a file of each of `stations` on the way."""
    from wetterdienst.util.response_warnings import SkipCause, note_skipped_download  # noqa: PLC0415

    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        df = original(self, station_id, parameter_or_dataset)
        if station_id in stations:
            note_skipped_download(SkipCause.FAILED, whole_request=whole_request)
        return df.filter(pl.col("parameter") != "sdk")

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def test_a_station_whose_file_was_let_go_is_not_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The other stations still count: one that failed does not take the parameter's warning from the rest."""
    _letting_go(monkeypatch, {"00001"})

    (warning,) = _told([_EMPTY], ["00001", "00002", "00003"])

    assert warning["stations"] == ["00002", "00003"]
    assert _told([_EMPTY], ["00001"]) == []


def test_a_file_that_every_station_is_read_from_silences_the_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run that could not be read is every station's: nobody is named."""
    _letting_go(monkeypatch, {"00001"}, whole_request=True)

    assert _told([_EMPTY], ["00001", "00002"]) == []


def test_a_file_let_go_outside_the_collection_of_a_station_is_nothing() -> None:
    """The note is the collection's: a provider that calls it outside one (listing the stations) changes nothing."""
    from wetterdienst.util.response_warnings import SkipCause, note_skipped_download  # noqa: PLC0415

    note_skipped_download(SkipCause.FAILED)
    note_skipped_download(SkipCause.FAILED, whole_request=True)


def test_the_lead_time_that_was_asked_for_survives_a_replaced_or_copied_request() -> None:
    """`dataclasses.replace` hands over the lead time a request resolved to: a default must stay no asking (GH-3539)."""
    import copy  # noqa: PLC0415
    import dataclasses  # noqa: PLC0415

    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415

    parameter = "hourly/icon/temperature_air_2m"
    default = DwdDmoRequest(parameters=parameter)
    asked = DwdDmoRequest(parameters=parameter, lead_time="long")
    icon = default.metadata["hourly"]["icon"]

    for made in (dataclasses.replace(default), copy.copy(default), copy.deepcopy(default)):
        assert made._narrowed_by(icon) == []  # noqa: SLF001
    for made in (dataclasses.replace(asked), copy.copy(asked), copy.deepcopy(asked)):
        assert made._narrowed_by(icon) == [  # noqa: SLF001
            ("the lead time asked for (long)", "try the other `lead_time`")
        ]


@pytest.mark.parametrize(
    ("arguments", "named"), [([], None), (["--lead-time=short"], "short"), (["--lead-time=long"], "long")]
)
def test_the_command_line_names_no_lead_time_unless_it_is_asked_for(
    monkeypatch: pytest.MonkeyPatch, arguments: list[str], named: str | None
) -> None:
    """The option defaults to `short`, which is no asking: only a lead time that was typed is in the request."""
    seen: list[Any] = []

    def get_values(*, request: Any, **_kwargs: object) -> None:  # noqa: ANN401
        seen.append(request.lead_time)
        msg = "stop"
        raise click.ClickException(msg)

    monkeypatch.setattr(cli_module, "get_values", get_values)
    result = CliRunner().invoke(
        cli,
        [
            "values",
            "--provider=dwd",
            "--network=dmo",
            "--parameters=hourly/icon/temperature_air_2m",
            "--stations=10384",
            *arguments,
        ],
    )

    assert result.exit_code == 1, result.output
    assert seen == [named]


def test_the_other_lead_time_is_a_hint_only_for_a_product_that_publishes_it() -> None:
    """`icon_eu` publishes the short run alone: asking for the other would be a 500, so it is not suggested."""
    from wetterdienst.exceptions import ParameterNotCarriedError  # noqa: PLC0415
    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415
    from wetterdienst.provider.dwd.dmo.api import _refuse_parameters_the_run_does_not_carry  # noqa: PLC0415

    icon = DwdDmoRequest(parameters="hourly/icon/temperature_air_2m", lead_time="short")
    eu = DwdDmoRequest(parameters="hourly/icon_eu/wind_gust_max_last_3h", lead_time="short")

    assert icon._narrowed_by(icon.metadata["hourly"]["icon"]) == [  # noqa: SLF001
        ("the lead time asked for (short)", "try the other `lead_time`")
    ]
    assert eu._narrowed_by(eu.metadata["hourly"]["icon_eu"]) == [("the lead time asked for (short)", None)]  # noqa: SLF001

    # and a lead time that a product does not publish is refused with a 400, not met as an IndexError later
    long = DwdDmoRequest(parameters="hourly/icon_eu/wind_gust_max_last_3h", lead_time="long")
    with pytest.raises(ParameterNotCarriedError, match=r"icon_eu publishes no 168 h run.*publishes: short"):
        _refuse_parameters_the_run_does_not_carry(long.parameters, long.lead_time)  # ty: ignore[invalid-argument-type]
    _refuse_parameters_the_run_does_not_carry(eu.parameters, eu.lead_time)  # ty: ignore[invalid-argument-type]


def test_periods_that_change_nothing_are_not_said_to_be_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """`periods` the window would have read anyway are no reason: `try without periods` would answer the same."""
    _holding_none_of(monkeypatch, "sdk")

    # the `historical` release runs to the start of the current year: the clock stands where 2026-10 is `recent` alone
    with freezegun.freeze_time("2026-10-29"):
        (recent_for_recent,) = _told([_EMPTY], ["00001"], window=("2026-10-01", "2026-10-03"), periods="recent")
    (historical_for_2020,) = _told([_EMPTY], ["00001"], periods="historical")
    (recent_for_2020,) = _told([_EMPTY], ["00001"], periods="recent")

    assert "periods" not in recent_for_recent["message"]
    assert "periods" not in historical_for_2020["message"]
    # the window of 2020 is read from `historical`, which `recent` leaves out
    assert "in the periods asked for (recent). Try without `periods`." in recent_for_2020["message"]
    assert "Leave it out, or try another station or window." in recent_for_recent["message"]


# walks that overlap keep to their own parameters named (`parameter-ended`) and their own stations


def _parameter_rows_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "wetterdienst.model.parameter_rows"]


def _walk(stations: list[str], parameters: list[str]) -> Any:  # noqa: ANN401
    request = DwdObservationRequest(parameters=parameters, start="2020-05-01", end="2020-05-03")
    return request.filter_by_station_id(stations).values().query()


def _start_recording(mode: str) -> None:
    """Start the way the library is used (nothing recorded) or the way a response is made (`begin_response`)."""
    if mode == "response":
        begin_response()
    else:
        response_warnings._RECORDED.set(None)  # noqa: SLF001


@pytest.mark.parametrize("mode", ["library", "response"])
def test_walks_that_are_interleaved_each_tell_their_parameters(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    """Two generators read alternately: neither walk's warning silences the other's, recorded or only logged."""
    import itertools  # noqa: PLC0415

    _holding_none_of(monkeypatch, "sdk")
    _start_recording(mode)
    with caplog.at_level(logging.INFO):
        for _ in itertools.zip_longest(_walk(["00001"], [_EMPTY, _FULL]), _walk(["00001", "00002"], [_EMPTY, _FULL])):
            # a warning that names the parameter between the collections belongs to the stations of neither walk
            response_warnings.warn_response(logging.getLogger(__name__), "another", "m", parameter=_EMPTY_NAME)

    lines = _parameter_rows_lines(caplog)
    assert len(lines) == 2
    assert any("station 00001 " in line for line in lines)
    assert any("stations 00001, 00002 " in line for line in lines)
    if mode == "response":
        assert [w["code"] for w in recorded_warnings()].count(_CODE) == 2


@pytest.mark.parametrize("mode", ["library", "response"])
def test_a_walk_in_the_collection_of_another_does_not_silence_it(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    """A provider that reads values of its own while it collects a station: both walks tell their parameter."""
    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001
    inside = []

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        if not inside:
            inside.append(station_id)
            list(_walk(["00002"], [_EMPTY]))
        return original(self, station_id, parameter_or_dataset).filter(pl.col("parameter") != "sdk")

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    _start_recording(mode)
    with caplog.at_level(logging.INFO):
        list(_walk(["00001"], [_EMPTY]))

    lines = _parameter_rows_lines(caplog)
    assert len(lines) == 2
    assert any("station 00002 " in line for line in lines)
    assert any("station 00001 " in line for line in lines)
    if mode == "response":
        assert [w["code"] for w in recorded_warnings()].count(_CODE) == 2


def test_two_requests_in_one_response_each_tell_the_parameter_they_lack(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two reads made while one response is being built (the earlier one's warning is in it): both are told."""
    _holding_none_of(monkeypatch, "sdk")
    begin_response()

    for end in ("2020-05-02", "2020-05-03"):
        request = DwdObservationRequest(parameters=[_EMPTY, _FULL], start="2020-05-01", end=end)
        request.filter_by_station_id(["00001", "00002"]).values().all()

    told = [w for w in recorded_warnings() if w["code"] == _CODE]
    assert [w["parameter"] for w in told] == [_EMPTY_NAME, _EMPTY_NAME]
    assert told[0]["message"] != told[1]["message"]


# the stations whose file the provider let go are told alike on every surface, and not by an estimate (GH-3552)

_FILE_SKIPPED = "file-skipped"


def _withdrawing(monkeypatch: pytest.MonkeyPatch, *stations: str) -> None:
    """Have the file of `stations` be one the index lists and DWD has withdrawn, through the provider's own download."""
    from wetterdienst.provider.dwd.observation import download  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: DwdObservationValues, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        if station_id in stations:
            url = f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/{station_id}.zip"
            download.download_climate_observations_data(pl.Series([url]), self._sr.request.settings)
            return pl.DataFrame()
        return original(self, station_id, parameter_or_dataset)

    def withdrawn(urls: list[str], **_: object) -> list[File]:
        return [File(url=url, content=FileNotFoundError(url), status=404) for url in urls]

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    monkeypatch.setattr(download, "download_files", withdrawn)


def test_a_file_let_go_is_told_alike_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The library, the command line, REST (JSON and NDJSON) and the MCP tool say the same; REST sets the header."""
    _withdrawing(monkeypatch, "00001")

    told = _surfaces(_FULL)

    (warning,) = told["rest"]
    assert warning["code"] == _FILE_SKIPPED
    assert warning["stations"] == ["00001"]
    assert warning["message"].startswith("A file of station 00001 (daily/climate_summary) was not used")
    assert told["cli"] == told["rest"] == told["ndjson"] == told["mcp"] == told["library"]
    rest = _rest("/api/values", parameters=_FULL, stations="00001", timestamp="2020-05")
    assert rest.headers["X-Wetterdienst-Warnings"] == _FILE_SKIPPED
    assert rest.json()["metadata"]["counts"]["rows"] == 0


def test_a_file_let_go_is_not_told_again_as_a_parameter_without_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station let go is the warning's, the one the source holds nothing at is `parameter-without-rows`'s."""
    _holding_none_of(monkeypatch, "tmk")
    _withdrawing(monkeypatch, "00001")
    begin_response()

    request = DwdObservationRequest(parameters=[_FULL], start="2020-05-01", end="2020-05-03")
    assert request.filter_by_station_id(["00001", "00002"]).values().all().df.is_empty()

    assert [(w["code"], w["stations"]) for w in recorded_warnings()] == [
        (_FILE_SKIPPED, ["00001"]),
        (_CODE, ["00002"]),
    ]


# the dates a provider leaves out for another window are told alike on every surface (GH-3832)

_OTHER_WINDOW = "other-window-left-out"


def _leaving_out(monkeypatch: pytest.MonkeyPatch, station: str, count: int) -> None:
    """Have the provider answer nothing for `station` and tell that it left `count` dates of another window out."""
    from wetterdienst.util.response_warnings import note_left_out  # noqa: PLC0415

    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: DwdObservationValues, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        if station_id == station:
            note_left_out("daily/climate_summary/temperature_air_mean_2m", count, "these dates are of another series")
            return pl.DataFrame()
        return original(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)


def test_dates_left_out_for_another_window_are_told_alike_on_every_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """The library, the command line, REST (JSON and NDJSON) and the MCP tool say the same; REST sets the header.

    The parameter is not told as one the source holds no values for: it has them, of another window.
    """
    _leaving_out(monkeypatch, "00001", 3)

    told = _surfaces(_FULL)

    (warning,) = told["rest"]
    assert warning["code"] == _OTHER_WINDOW
    assert warning["parameter"] == "daily/climate_summary/temperature_air_mean_2m"
    assert warning["stations"] == ["00001"]
    assert "on 3 dates that are not in the answer (00001 3): these dates are of another series" in warning["message"]
    assert told["cli"] == told["rest"] == told["ndjson"] == told["mcp"] == told["library"]
    rest = _rest("/api/values", parameters=_FULL, stations="00001", timestamp="2020-05")
    assert rest.headers["X-Wetterdienst-Warnings"] == _OTHER_WINDOW


def test_nothing_let_go_is_told_of_on_any_surface() -> None:
    """A request whose files were all read has no `file-skipped` warning on any surface."""
    assert _surfaces(_FULL) == {surface: [] for surface in ("library", "cli", "rest", "ndjson", "mcp")}


@pytest.mark.parametrize(
    ("estimate", "lost", "read"),
    # an interpolation reads the three neighbours of the point, and no further once those left after two are lost do
    # not surround it; a summary has every day at the nearest one with a file, and stops there
    [("interpolate", ["00006", "00003"], 3), ("summarize", ["00006", "00003"], 3)],
)
def test_an_estimate_tells_a_file_let_go_once_and_not_of_each_station(
    monkeypatch: pytest.MonkeyPatch, estimate: str, lost: list[str], read: int
) -> None:
    """An estimate reads the stations around a point as candidates: `file-skipped` is not told of each, the summary is.

    The two stations whose file was let go are one `source-data-left-out` warning (GH-3848).
    """
    _withdrawing(monkeypatch, *lost)
    begin_response()

    getattr(DwdObservationRequest(parameters=[_FULL], start="2020-05-01", end="2020-05-03"), estimate)(_POINT)

    assert [w for w in recorded_warnings() if w["code"] == _FILE_SKIPPED] == []
    (summary,) = [w for w in recorded_warnings() if w["code"] == "source-data-left-out"]
    assert summary["stations"] == lost
    # 00007, the nearest, closed a century ago and is not ranked (GH-4557)
    assert f"at 2 of the {read} stations it read." in summary["message"]


def test_a_station_a_rank_walk_passed_over_is_not_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nearest station's file is let go and the walk goes on to the next ones: the answer is theirs, not partial."""
    _withdrawing(monkeypatch, "00007")
    begin_response()

    request = DwdObservationRequest(parameters=[_FULL], start="2020-05-01", end="2020-05-03")
    df = request.filter_by_rank(_POINT, rank=2).values().all().df

    assert set(df["station_id"]) <= _DRESDEN
    assert df["station_id"].n_unique() == 2
    assert [w for w in recorded_warnings() if w["code"] == _FILE_SKIPPED] == []


# a rank walk that replaced a station names it only if it did not fill its rank, any other pick always does (GH-3552)

_EVERY_STATION = [station[0] for station in _STATIONS]


def _partly_let_go(monkeypatch: pytest.MonkeyPatch, *stations: str) -> None:
    """Have `stations` lose a file and come back with one day of three, which is 33 % of the window."""
    from wetterdienst.provider.dwd.observation import download  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    original = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collect(self: DwdObservationValues, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401
        df = original(self, station_id, parameter_or_dataset)
        if station_id not in stations:
            return df
        url = f"https://opendata.dwd.de/climate_environment/CDC/observations_germany/{station_id}.zip"
        download.download_climate_observations_data(pl.Series([url]), self._sr.request.settings)
        return df.filter(pl.col("timestamp") == dt.datetime(2020, 5, 1, tzinfo=UTC))

    def withdrawn(urls: list[str], **_: object) -> list[File]:
        return [File(url=url, content=FileNotFoundError(url), status=404) for url in urls]

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    monkeypatch.setattr(download, "download_files", withdrawn)


def _skipping_request() -> DwdObservationRequest:
    """Make the request for the one parameter that skips a station below 60 % of the window."""
    return DwdObservationRequest(
        parameters=[_FULL],
        start="2020-05-01",
        end="2020-05-03",
        options={"min_coverage": 0.6},
    )


def _file_skipped_stations() -> list[list[str]]:
    return [w["stations"] for w in recorded_warnings() if w["code"] == _FILE_SKIPPED]


def test_a_below_threshold_candidate_a_filled_rank_walk_replaced_is_not_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nearest station lost a file and is below the threshold; the walk filled its rank with the next ones."""
    _partly_let_go(monkeypatch, "00007")
    begin_response()

    df = _skipping_request().filter_by_rank(_POINT, rank=2).values().all().df

    assert df["station_id"].n_unique() == 2
    assert "00007" not in set(df["station_id"])
    assert _file_skipped_stations() == []
    assert [w["code"] for w in recorded_warnings()] == ["station-skipped"]


def test_a_rank_walk_that_lost_every_file_names_every_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    """An outage that empties the walk leaves the answer empty: nothing was replaced, and all walked are told."""
    _withdrawing(monkeypatch, *_EVERY_STATION)
    begin_response()

    df = _skipping_request().filter_by_rank(_POINT, rank=2).values().all().df

    assert df.is_empty()
    (stations,) = _file_skipped_stations()
    assert set(stations) <= set(_EVERY_STATION)
    assert {"00007", "00006", "00003"} <= set(stations)


def test_a_rank_walk_that_ends_short_names_the_candidates_it_passed_over(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only one station is left to fill two slots: the ones whose file was lost were not replaced, and are told."""
    _withdrawing(monkeypatch, *(station for station in _EVERY_STATION if station != "00001"))
    begin_response()

    df = _skipping_request().filter_by_rank(_POINT, rank=2).values().all().df

    assert set(df["station_id"]) == {"00001"}
    (stations,) = _file_skipped_stations()
    assert "00001" not in stations
    assert {"00007", "00006", "00003"} <= set(stations)


def test_skip_empty_with_ids_names_a_station_emptied_by_a_lost_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station is missing from the answer because its file failed, not for lack of data: it is told."""
    _withdrawing(monkeypatch, "00001")
    begin_response()

    df = _skipping_request().filter_by_station_id(["00001", "00002"]).values().all().df

    assert set(df["station_id"]) == {"00002"}
    assert _file_skipped_stations() == [["00001"]]


def test_skip_empty_with_ids_names_a_station_below_the_threshold_after_a_lost_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Skipped for too few readings (`station-skipped`) because its file failed: this is told as well."""
    _partly_let_go(monkeypatch, "00001")
    begin_response()

    df = _skipping_request().filter_by_station_id(["00001", "00002"]).values().all().df

    assert set(df["station_id"]) == {"00002"}
    assert _file_skipped_stations() == [["00001"]]
    assert [w["code"] for w in recorded_warnings()] == ["station-skipped", _FILE_SKIPPED]
