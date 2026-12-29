# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the command line interface."""

import itertools
import json
import logging
import os
import re
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from textwrap import dedent

import click
import pytest
from click.testing import CliRunner, Result
from pydantic import ValidationError

from tests.conftest import is_no_such_option
from wetterdienst import Settings, Wetterdienst
from wetterdienst.exceptions import (
    InvalidEnumerationError,
    MetaFileNotFoundError,
    RequestError,
    StationNotFoundError,
)
from wetterdienst.model.metadata import parse_parameters
from wetterdienst.options import Options
from wetterdienst.provider.eumetnet.opera.sites import OPERA_CREDIT_LINE
from wetterdienst.ui.cli import cli, wetterdienst_help

# Individual settings for observation and mosmix


def test_cli_help() -> None:
    """Test cli help."""
    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert "--help         Show this message and exit." in result.output
    commands = dedent(
        """
        Commands:
          alerts       Acquire DWD weather alerts (CAP warnings).
          auth         Check whether the credentials for a provider and network are...
          cache        Display cache location.
          coverage     Get the resolutions, datasets and parameters of one network.
          fields       Describe the fields of a dataset's files, from the...
          glossary     Look up what a parameter measures and which unit it is...
          history      Acquire station history.
          info         Display project information.
          interpolate  Interpolate data for a point from the stations around it.
          issues       List available issue (model-run) datetimes for a station.
          kostra       Acquire DWD's design rainfall (KOSTRA: return periods of...
          providers    List the providers and their networks, and describe what...
          radar        List radar stations.
          restapi      Start the Wetterdienst REST API web service.
          station-ids  Find one WMO number, WIGOS identifier or ICAO code at every...
          stations     Acquire stations.
          statistics   Count, average, add up or take the extremes of each...
          storm-cells  Acquire DWD's thunderstorm cells (KONRAD3D).
          summarize    Summarize data for a point: the nearest station's value.
          values       Acquire data.
        """,
    )
    assert commands in result.output


_OPTION = re.compile(r"(?<![\w-])--[a-z][a-z0-9_-]*")


def _commands(command: click.Command, path: tuple[str, ...] = ("wetterdienst",)) -> Iterator[tuple[str, click.Command]]:
    yield " ".join(path), command
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            yield from _commands(sub, (*path, name))


def _declared(command: click.Command) -> set[str]:
    return {opt for param in command.params for opt in (*param.opts, *param.secondary_opts)} | {"--help"}


# the top-level help and each command's own help and examples: every text a user reads options in
_HELP_TEXTS = {
    "wetterdienst": wetterdienst_help,
    **{f"{path} (help)": command.help or "" for path, command in _commands(cli) if path != "wetterdienst"},
    **{f"{path} (examples)": command.epilog for path, command in _commands(cli) if command.epilog},
}


def _examples(text: str) -> Iterator[str]:
    """Yield each `wetterdienst ...` line of a help text, continuation lines joined on."""
    lines = iter(text.splitlines())
    for raw in lines:
        line = re.sub(r'^alias \w+="(wetterdienst .*)"$', r"\1", raw.strip())
        if not line.startswith("wetterdienst "):
            continue
        while line.endswith("\\"):
            line = f"{line[:-1].rstrip()} {next(lines).strip()}"
        yield line


def test_cli_help_names_only_declared_options() -> None:
    """Test every option a command's help names is one that command declares.

    The top-level help named `--si-units` and `--tidy` long after both were gone (GH-2021); it is
    checked against every command, since it speaks of all of them.
    """
    everything = set().union(*(_declared(command) for _, command in _commands(cli))) | {"--version"}
    assert set(_OPTION.findall(wetterdienst_help)) - everything == set()
    for path, command in _commands(cli):
        if command is not cli:
            assert set(_OPTION.findall(command.help or "")) - _declared(command) == set(), path


@pytest.mark.parametrize(
    "example",
    [example for text in _HELP_TEXTS.values() for example in _examples(text)],
)
def test_cli_help_example_resolves(example: str) -> None:
    """Test each example names a command, and only options that command takes."""
    tokens = example.split()[1:]
    command: click.Command = cli
    while tokens and isinstance(command, click.Group) and tokens[0] in command.commands:
        command = command.commands[tokens.pop(0)]
    assert not isinstance(command, click.Group), f"no command {tokens[0]!r}" if tokens else "no command"
    assert set(_OPTION.findall(example)) - _declared(command) == set()


@pytest.mark.parametrize(
    "example",
    [example for text in _HELP_TEXTS.values() for example in _examples(text) if "--parameters=" in example],
)
def test_cli_help_example_parameters_exist(example: str) -> None:
    """Test each parameter an example asks for exists in that network's metadata.

    An example asked for `hourly/precipitation_more`, which DWD has only at daily and coarser
    resolutions; the parameter parsing only logs that and drops it, so the example still ran.
    """
    options = dict(re.findall(r"--(provider|network|parameters)=(\S+)", example))
    metadata = Wetterdienst.resolve(options["provider"], options["network"]).metadata
    for parameter in options["parameters"].split(","):
        assert parse_parameters(parameter, metadata), parameter


@pytest.mark.parametrize(
    "name", [name for name in _HELP_TEXTS if name == "wetterdienst" or name.endswith("(examples)")]
)
def test_cli_help_example_continues(name: str) -> None:
    """Test an example's continuation line follows a backslash, so it pastes into a shell whole.

    Without one the shell runs the first line alone, dropping the options on the second -- which
    five examples did before GH-2021, and which the option check above cannot see.
    """
    lines = _HELP_TEXTS[name].splitlines()
    for previous, line in itertools.pairwise(lines):
        # any indentation: _examples dedents each block, leaving a continuation line at four spaces
        if re.match(r"\s+(--|>)", line):
            assert previous.rstrip().endswith("\\"), previous


def test_cli_parameters() -> None:
    """Test cli coverage of dwd parameters."""
    runner = CliRunner()
    result = runner.invoke(cli, ["coverage", "--provider=dwd", "--network=observation"])
    # resolution
    assert "1_minute" in result.output
    # datasets
    assert "precipitation" in result.output
    assert "temperature_air" in result.output
    assert "weather_phenomena" in result.output
    # parameters
    assert "precipitation_amount" in result.output


@pytest.mark.remote
def test_cli_fields_dwd_observation() -> None:
    """Test cli fields for dwd observation (regression: resolution + dataset args)."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "fields",
            "--provider=dwd",
            "--network=observation",
            "--dataset=precipitation",
            "--resolution=hourly",
            "--period=historical",
        ],
    )
    assert result.exit_code == 0
    assert "parameters" in result.output
    assert "quality_information" in result.output


_FIELDS = ["fields", "--resolution=daily", "--dataset=daily", "--period=historical"]


def test_cli_fields_refuses_other_providers() -> None:
    """Test fields refuses a network without field descriptions, rather than failing on it.

    Its check looked for an option the command does not have, so it never refused, and NOAA GHCN
    ended in an AttributeError traceback.
    """
    runner = CliRunner()
    result = runner.invoke(cli, [*_FIELDS, "--provider=noaa", "--network=ghcn"])
    assert result.exit_code == 2, result.output
    assert (
        "Error: Fields are described for provider 'dwd', network 'observation' only, not noaa/ghcn.\n" in result.output
    )


def test_cli_fields_applies_debug(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test fields applies --debug, which its `**kwargs` used to swallow."""
    levels = []
    monkeypatch.setattr("wetterdienst.ui.cli.set_logging_level", lambda *, debug: levels.append(debug))
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.observation.DwdObservationRequest.describe_fields",
        lambda **_kwargs: {"parameters": {}},
    )
    runner = CliRunner()
    result = runner.invoke(cli, [*_FIELDS, "--provider=dwd", "--network=observation", "--debug"])
    assert result.exit_code == 0, result.output
    assert levels == [True]


def test_cli_fields_prints_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fields are JSON as the other listings are, not the Python repr they were (GH-5115)."""
    described = {"parameters": {"fm": "mean of wind velocity m/s's", "tmk": "°C"}, "quality_information": None}
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.observation.DwdObservationRequest.describe_fields",
        lambda **_kwargs: described,
    )
    result = CliRunner().invoke(cli, [*_FIELDS, "--provider=dwd", "--network=observation"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == described
    assert "°C" in result.stdout


def test_cli_fields_tells_a_refused_request_as_a_usage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A period the dataset lacks is a `RequestError`: one line and exit 2, no traceback (GH-4896)."""

    def refuse(**_kwargs: object) -> dict:
        msg = "Period Period.RECENT not available for dataset daily"
        raise RequestError(msg)

    monkeypatch.setattr("wetterdienst.provider.dwd.observation.DwdObservationRequest.describe_fields", refuse)
    runner = CliRunner()
    result = runner.invoke(cli, [*_FIELDS, "--provider=dwd", "--network=observation"])
    assert result.exit_code == 2, result.output
    assert "Error: Period Period.RECENT not available for dataset daily" in result.output


def test_cli_fields_tells_a_dataset_without_a_description_as_the_upstream_gap_it_is(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """DWD publishes no description: one line in the log and exit 1, no usage error and no traceback (GH-4896)."""

    def gap(**_kwargs: object) -> dict:
        msg = "No en field description found for dataset climate_urban"
        raise MetaFileNotFoundError(msg)

    monkeypatch.setattr("wetterdienst.provider.dwd.observation.DwdObservationRequest.describe_fields", gap)
    runner = CliRunner()
    result = runner.invoke(cli, [*_FIELDS, "--provider=dwd", "--network=observation"])
    assert result.exit_code == 1, result.output
    assert "Traceback" not in result.output
    assert "No en field description found for dataset climate_urban" in caplog.text + result.output


def test_cli_fields_tells_an_empty_directory_as_the_upstream_gap_it_is(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """An empty or missing directory at DWD: one line in the log and exit 1, no traceback (GH-4920)."""
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.observation.fileindex.list_remote_files_fsspec",
        lambda *_args, **_kwargs: [],
    )

    runner = CliRunner()
    args = ["fields", "--provider=dwd", "--network=observation"]
    result = runner.invoke(cli, [*args, "--resolution=daily", "--dataset=climate_summary", "--period=recent"])

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert [record.getMessage().endswith("does not have a list of files") for record in errors] == [True]
    assert errors[0].exc_info is None


@pytest.mark.parametrize(
    "args",
    [["--resolution=daily", "--dataset=nope"], ["--resolution=nope", "--dataset=climate_summary"]],
    ids=["dataset", "resolution"],
)
def test_cli_fields_tells_an_unknown_dataset_as_a_usage_error(args: list[str]) -> None:
    """An unknown dataset or resolution is one usage line and exit 2, not a `KeyError` traceback (GH-5234)."""
    result = CliRunner().invoke(cli, ["fields", "--provider=dwd", "--network=observation", "--period=recent", *args])

    assert result.exit_code == 2, result.output
    assert isinstance(result.exception, SystemExit)
    assert "Error: 'nope'. " in result.output
    assert "Available " in result.output


@pytest.fixture
def package_logger() -> Iterator[logging.Logger]:
    """Give the logger `wetterdienst`, whose level a command sets, back as it was after the test."""
    logger = logging.getLogger("wetterdienst")
    level = logger.level
    yield logger
    logger.setLevel(level)


def _debug_lines_of_the_models(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Make the models log the debug line of a value that is no number, and give the debug lines that arrived."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.values import _value_as_number  # noqa: PLC0415

    caplog.clear()
    df = pl.DataFrame({"value": ["12.5", "nope"]})
    df.select(_value_as_number(df, "X"))
    return [r.getMessage() for r in caplog.records if r.name == "wetterdienst.model.values" and r.levelno == 10]


@pytest.mark.parametrize(
    "argv",
    [
        ["providers", "--provider=smhi", "--debug"],
        ["restapi", "--debug"],
    ],
    ids=["providers", "restapi"],
)
def test_debug_shows_the_debug_lines_of_the_whole_package(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    package_logger: logging.Logger,
    argv: list[str],
) -> None:
    """`--debug` sets the logger `wetterdienst` and not the one module it was written in (GH-3388).

    A debug line of the models, which this command never logs itself, is shown; those of other libraries are not.
    """
    started = []
    monkeypatch.setattr("wetterdienst.ui.restapi.start_service", lambda *args, **_kwargs: started.append(args))
    package_logger.setLevel(logging.INFO)
    others = {name: logging.getLogger(name).level for name in ("", "fsspec", "aiohttp", "urllib3", "asyncio")}

    result = CliRunner().invoke(cli, argv)

    assert result.exit_code == 0, result.output
    assert package_logger.level == logging.DEBUG
    assert logging.getLogger("wetterdienst.provider.dwd.road.api").isEnabledFor(logging.DEBUG)
    assert _debug_lines_of_the_models(caplog) == ["X: 1 of 2 value cells are no number and are null"]
    assert {name: logging.getLogger(name).level for name in others} == others, "the loggers of other packages stay"
    assert bool(started) == (argv[0] == "restapi")


def test_without_debug_the_level_of_the_package_is_left_alone(
    caplog: pytest.LogCaptureFixture, package_logger: logging.Logger
) -> None:
    """A command without `--debug` leaves the level the host configured as it is (GH-3388)."""
    package_logger.setLevel(logging.WARNING)

    result = CliRunner().invoke(cli, ["providers", "--provider=smhi"])

    assert result.exit_code == 0, result.output
    assert package_logger.level == logging.WARNING
    assert _debug_lines_of_the_models(caplog) == []


def test_no_combination_of_provider_and_network() -> None:
    """Test an unknown provider/network is a usage error naming where the available ones are listed (GH-2426)."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stations",
            "--provider=dwd",
            "--network=abc",
            "--parameters=daily/climate_summary/precipitation_amount",
            "--all",
        ],
    )
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(
        "\n\nError: No API available for provider dwd and network abc. "
        "`wetterdienst providers` lists the available ones.\n"
    )


def test_coverage() -> None:
    """Test coverage."""
    runner = CliRunner()
    result = runner.invoke(cli, ["coverage", "--provider=dwd", "--network=observation"])
    assert result.exit_code == 0
    answer = json.loads(result.stdout)
    assert list(answer) == ["metadata", "resolutions"]
    assert answer["metadata"]["request"] == {
        "provider": "dwd",
        "network": "observation",
        "resolutions": None,
        "datasets": None,
    }
    assert answer["metadata"]["counts"]["parameters"] == sum(
        len(dataset["parameters"]) for body in answer["resolutions"].values() for dataset in body["datasets"].values()
    )
    response = answer["resolutions"]
    assert "1_minute" in response
    assert "precipitation" in response["1_minute"]["datasets"]
    assert len(response["1_minute"]["datasets"]["precipitation"]["parameters"]) > 0
    parameters = [p["name"] for p in response["1_minute"]["datasets"]["precipitation"]["parameters"]]
    assert parameters == [
        "precipitation_amount",
        "precipitation_amount_droplet",
        "precipitation_amount_rocker",
        "precipitation_index",
    ]


@pytest.mark.parametrize("network", ["alerts", "radar"])
def test_coverage_standalone_network_reports_cleanly(network: str) -> None:
    """Test coverage for a metadata-less standalone network is a one-line usage error (GH-2465)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["coverage", "--provider=dwd", f"--network={network}"])
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(f"\n\nError: Coverage is not available for provider 'dwd' and network '{network}'.\n")


def test_coverage_resolution_1_minute() -> None:
    """Test coverage for resolution 1_minute."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["coverage", "--provider=dwd", "--network=observation", "--resolutions=1_minute"],
    )
    assert result.exit_code == 0
    answer = json.loads(result.stdout)
    assert answer["resolutions"].keys() == {"1_minute"}
    assert answer["metadata"]["request"]["resolutions"] == ["1_minute"]


@pytest.mark.parametrize(
    ("option", "message"),
    [
        ("--resolutions=foo", "Resolution 'foo' not found in DwdObservationMetadata. Available resolutions: "),
        ("--datasets=foo", "Dataset 'foo' not found in DwdObservationMetadata. Closest datasets: "),
        (
            "--datasets=air_temperature --resolutions=daily",
            (
                "Dataset 'air_temperature' not found in DwdObservationMetadata for resolutions daily. "
                "'temperature_air' (written 'air_temperature') is a dataset of 10_minutes, hourly and subdaily. "
                "Available datasets: "
            ),
        ),
    ],
)
def test_coverage_of_a_resolution_or_dataset_that_does_not_exist_is_a_usage_error(option: str, message: str) -> None:
    """Test a name the network does not have is a one-line usage error, not an empty answer (GH-2636)."""
    result = CliRunner().invoke(cli, ["coverage", "--provider=dwd", "--network=observation", *option.split()])

    assert result.exit_code == 2, result.output
    error = result.stderr.split("\n\nError: ")[-1]
    assert error.startswith(message)
    assert error.count("\n") == 1


def test_coverage_dataset_climate_summary() -> None:
    """Test coverage for dataset climate_summary."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["coverage", "--provider=dwd", "--network=observation", "--datasets=climate_summary"],
    )
    assert result.exit_code == 0
    response = json.loads(result.stdout)["resolutions"]
    assert response.keys() == {"daily", "monthly", "annual"}
    assert response["daily"]["datasets"].keys() == {"climate_summary"}
    assert response["monthly"]["datasets"].keys() == {"climate_summary"}
    assert response["annual"]["datasets"].keys() == {"climate_summary"}


def test_cli_radar_stations_opera() -> None:
    """Test cli radar stations."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radar", "--odim-code=ukdea"])
    response = json.loads(result.stdout)
    assert isinstance(response, dict)
    assert response["location"] == "Dean Hill"


def test_cli_radar_stations_opera_wmo_code() -> None:
    """Test cli radar stations looked up by WMO code, which the sites hold as an integer."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radar", "--wmo-code=11038"])
    assert result.exit_code == 0
    response = json.loads(result.stdout)
    assert response["odimcode"] == "atrau"
    assert response["wmocode"] == 11038


def test_cli_radar_stations_opera_not_found() -> None:
    """Test cli radar stations reports a code no site carries as an error, not a traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radar", "--wmo-code=99999"])
    assert result.exit_code == 1
    assert "Error: Radar site not found" in result.output
    assert not isinstance(result.exception, KeyError)


def test_cli_radar_stations_opera_malformed_code() -> None:
    """Test an ODIM code of the wrong shape is a usage error, not a traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radar", "--odim-code=de"])
    assert result.exit_code == 2
    assert "ODIM code must be three or five letters" in result.output
    assert not isinstance(result.exception, ValueError)


def test_cli_radar_stations_dwd() -> None:
    """Test cli radar stations."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radar", "--dwd"])
    response = json.loads(result.stdout)
    assert isinstance(response, list)
    assert len(response) == 20


@pytest.mark.parametrize("argv", [["--odim-code=ukdea"], ["--wmo-code=11038"], ["--country-name=france"], ["--dwd"]])
def test_cli_radar_credits_eumetnet_opera_on_stderr(argv: list[str]) -> None:
    """The credit of the OPERA sites and its source page go to stderr; stdout stays the JSON (GH-4200)."""
    result = CliRunner().invoke(cli, ["radar", *argv])
    assert result.exit_code == 0
    assert result.stderr == f"{OPERA_CREDIT_LINE}\n"
    assert OPERA_CREDIT_LINE.startswith("Radar sites: EUMETNET OPERA, https://www.eumetnet.eu/")
    # stdout is the JSON alone, as it was before the credit
    assert result.stdout == json.dumps(json.loads(result.stdout), indent=4) + "\n"


def test_cli_radar_error_carries_no_credit() -> None:
    """A lookup that finds no site answers no list, so it carries no credit."""
    result = CliRunner().invoke(cli, ["radar", "--wmo-code=99999"])
    assert result.exit_code == 1
    assert OPERA_CREDIT_LINE not in result.stderr


@pytest.mark.remote
def test_issues_dwd_mosmix() -> None:
    """Test issues command for DWD MOSMIX returns sorted UTC ISO datetimes."""
    runner = CliRunner()
    result = runner.invoke(cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=10147"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "issues" in data
    issues = data["issues"]
    assert len(issues) > 0
    assert issues == sorted(issues)
    assert all(issue.endswith("+00:00") for issue in issues)


@pytest.mark.remote
def test_issues_dwd_dmo() -> None:
    """Test issues command for DWD DMO returns sorted UTC ISO datetimes."""
    runner = CliRunner()
    result = runner.invoke(cli, ["issues", "--provider=dwd", "--network=dmo", "--station=10147"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "issues" in data
    issues = data["issues"]
    assert len(issues) > 0
    assert issues == sorted(issues)
    assert all(issue.endswith("+00:00") for issue in issues)


def test_issues_unsupported_provider() -> None:
    """Test issues for a network without an issue listing is a one-line usage error (GH-2426)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["issues", "--provider=dwd", "--network=observation", "--station=00011"])
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(
        "\n\nError: Issue listing is only supported for DWD MOSMIX, DMO and SWSMOS (got DwdObservationRequest)\n"
    )


def test_issues_refuses_a_station_that_is_no_id_as_a_usage_error() -> None:
    """The station is a segment of the path DWD is asked to list: one that is no id is a usage error (GH-3084)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=../.."])
    assert result.exit_code == 2, result.output
    assert "not a station id" in result.stderr
    assert "Traceback" not in result.stderr


def test_cli_glossary() -> None:
    """Test that the glossary reports what a parameter measures and its returned unit."""
    runner = CliRunner()
    result = runner.invoke(cli, ["glossary", "--parameter=radiation_global_intensity_mean"])
    assert result.exit_code == 0
    answer = json.loads(result.stdout)
    assert list(answer) == ["metadata", "parameters"]
    assert answer["metadata"]["counts"] == {"parameters": 1}
    assert answer["metadata"]["warnings"] == []
    entries = answer["parameters"]
    # asked for by its whole name, the entry lists who has it
    assert entries[0].pop("networks")
    assert entries == [
        {
            "name": "radiation_global_intensity_mean",
            "unit_type": "power_per_area",
            "unit": "watt_per_square_meter",
            "unit_symbol": "W/m²",
            "description": (
                "Mean global irradiance on a horizontal surface over the period, reported as power rather than energy."
            ),
            "aggregation": "mean",
        },
    ]


def test_cli_glossary_unit_type() -> None:
    """Test that filtering by unit type returns only parameters of that quantity."""
    runner = CliRunner()
    result = runner.invoke(cli, ["glossary", "--unit-type=time"])
    assert result.exit_code == 0
    entries = json.loads(result.stdout)["parameters"]
    assert [entry["name"] for entry in entries] == ["true_local_time_offset"]


def test_cli_glossary_no_match(caplog: pytest.LogCaptureFixture) -> None:
    """Test that a filter matching nothing is an empty list and exit 0, as the REST endpoint's 200 is (GH-2635).

    An empty result is an answer, not a failure: the sentence goes to stderr and stdout holds what
    `/api/glossary` sends, so a script reads one thing from either.
    """
    runner = CliRunner()
    with caplog.at_level(logging.WARNING):
        result = runner.invoke(cli, ["glossary", "--parameter=not_a_parameter"])
    assert result.exit_code == 0
    answer = json.loads(result.output)
    assert answer["parameters"] == []
    assert answer["metadata"]["counts"] == {"parameters": 0}
    # said once, with the hint, as the `unknown-parameter` warning of the answer
    assert "No parameter has 'not_a_parameter' in its name." in caplog.text
    assert "No parameter matches the given filters." not in caplog.text


def test_cli_glossary_unknown_unit_type() -> None:
    """Test that an unknown unit type is a usage error listing the valid ones.

    click.Choice turns the closed vocabulary into a message naming every option, so a typo tells
    the user what to type instead of returning nothing.
    """
    runner = CliRunner()
    result = runner.invoke(cli, ["glossary", "--unit-type=celsius"])
    assert result.exit_code == 2
    assert "'celsius' is not one of" in result.output
    assert "temperature" in result.output


def test_cli_glossary_limit() -> None:
    """Test that --limit bounds the output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["glossary", "--limit=3"])
    assert result.exit_code == 0
    assert len(json.loads(result.stdout)["parameters"]) == 3


def test_issues_dmo_passes_the_product_and_lead_time_through(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command that says which issues exist has to answer for the request it is about.

    A DMO run belongs to a product and a lead time, and this listed one product's directory
    whatever the caller went on to ask for -- so it named issues the values path then rejected
    (GH-1956).
    """
    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415

    asked = {}

    def available_issues(station_id: str, _settings: object, **kwargs: object) -> list:
        asked.update({"station_id": station_id, **kwargs})
        return []

    monkeypatch.setattr(DwdDmoRequest, "available_issues", available_issues)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["issues", "--provider=dwd", "--network=dmo", "--station=01001", "--dataset=icon_eu", "--lead-time=long"],
    )

    assert result.exit_code == 0
    assert asked == {"station_id": "01001", "dataset": "icon_eu", "lead_time": "long"}


@pytest.mark.parametrize("dataset", ["large", "small", "snow"])
def test_issues_mosmix_passes_the_product_through(monkeypatch: pytest.MonkeyPatch, dataset: str) -> None:
    """`--dataset` names the MOSMIX product whose runs are listed, and none names MOSMIX-L (GH-4093)."""
    from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest  # noqa: PLC0415

    asked: dict[str, object] = {}

    def available_issues(station_id: str, _settings: object, **kwargs: object) -> list:
        asked.update({"station_id": station_id, **kwargs})
        return []

    monkeypatch.setattr(DwdMosmixRequest, "available_issues", available_issues)
    result = CliRunner().invoke(
        cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=Z914", f"--dataset={dataset}"]
    )

    assert result.exit_code == 0, result.output
    assert asked == {"station_id": "Z914", "dataset": dataset}


def test_issues_mosmix_without_a_dataset_leaves_the_product_to_mosmix_l(monkeypatch: pytest.MonkeyPatch) -> None:
    """No `--dataset` passes none on, so the answer is the one callers had before the product could be named."""
    from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest  # noqa: PLC0415

    asked: dict[str, object] = {}

    def available_issues(station_id: str, _settings: object, **kwargs: object) -> list:
        asked.update({"station_id": station_id, **kwargs})
        return []

    monkeypatch.setattr(DwdMosmixRequest, "available_issues", available_issues)
    result = CliRunner().invoke(cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=10147"])

    assert result.exit_code == 0, result.output
    assert asked == {"station_id": "10147"}


@pytest.mark.parametrize(
    ("network", "station", "dataset", "message"),
    [
        ("dmo", "10147", "snow", "dataset 'snow' is a DWD MOSMIX product; DWD DMO lists icon or icon_eu"),
        ("mosmix", "10147", "icon", "dataset 'icon' is a DWD DMO product; DWD MOSMIX lists large, small or snow"),
        ("swsmos", "A006", "small", "dataset does not apply to DWD SWSMOS"),
    ],
)
def test_issues_refuses_a_product_of_the_other_network(network: str, station: str, dataset: str, message: str) -> None:
    """A product of MOSMIX asked of DMO is refused, as one of DMO asked of MOSMIX is, and none is SWSMOS's (GH-4093)."""
    result = CliRunner().invoke(
        cli, ["issues", "--provider=dwd", f"--network={network}", f"--station={station}", f"--dataset={dataset}"]
    )

    assert result.exit_code == 2, result.output
    assert message in result.stderr


def test_issues_mosmix_says_the_dmo_options_do_not_apply() -> None:
    """Named rather than ignored: answering a different question than the one asked is the fault here."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["issues", "--provider=dwd", "--network=mosmix", "--station=10147", "--lead-time=long"],
    )

    assert result.exit_code == 2
    assert "lead_time applies to DWD DMO only" in result.stderr


def test_every_export_command_can_say_what_to_do_with_an_existing_target() -> None:
    """A command that writes to a target offers `--if-exists`, or its schedule can only replace.

    `to_target` has taken `if_exists` since it was written and the export docs advertise it, but no
    command passed it, so every CLI export replaced -- a nightly timer pointed at a database held
    one run's rows. This walks the command tree rather than naming the four commands, because the
    gap was a command gaining `--target` without the option that says what a second run does.

    Two commands are excluded because their `--target` never reaches a sink: `alerts` and
    `history` write text with `Path.write_text`. There is nothing for them to ask what to do with an existing target.
    """
    import click  # noqa: PLC0415

    writes_directly = {"alerts", "history"}

    def walk(command: click.Command, path: tuple[str, ...] = ()) -> list[tuple[str, click.Command]]:
        here = (*path, command.name)
        if isinstance(command, click.Group):
            return [entry for sub in command.commands.values() for entry in walk(sub, here)]
        return [(" ".join(here[1:]), command)]

    missing = []
    for name, command in walk(cli):
        options = {option.name for option in command.params}
        if "target" in options and name not in writes_directly and "if_exists" not in options:
            missing.append(name)

    assert not missing, f"commands exporting through to_target without --if-exists: {missing}"


@pytest.mark.parametrize("command", ["stations", "values", "interpolate", "summarize"])
def test_if_exists_defaults_to_replace(command: str) -> None:
    """The default is what the CLI did before the option existed, so no schedule changes under it."""
    from wetterdienst.ui.cli import cli as root  # noqa: PLC0415

    subcommand = root.commands[command]
    option = next(param for param in subcommand.params if param.name == "if_exists")

    assert option.default == "replace"
    assert set(option.type.choices) == {"replace", "append", "fail", "skip"}


_DWD_KL = ["--provider=dwd", "--network=observation", "--parameters=daily/kl"]


_RADAR_ONE_OF = "Missing option: one of '--dwd', '--all', '--odim-code', '--wmo-code' or '--country-name'."


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (
            ["stations", *_DWD_KL],
            (
                "Error: Missing option: one of '--all', '--stations', '--wmo-id', '--wigos-id', '--icao-id', "
                "'--name', '--region', ('--latitude' and '--longitude'), ('--left', '--bottom', '--right' and '--top') "
                "or '--sql'.\n"
            ),
        ),
        (
            ["stations", *_DWD_KL, "--stations=01048", "--name=Hamburg"],
            (
                "Error: Options '--stations' and '--name' cannot be used together, give exactly one of '--all', "
                "'--stations', '--wmo-id', '--wigos-id', '--icao-id', '--name', '--region', "
                "('--latitude' and '--longitude'), "
                "('--left', '--bottom', '--right' and '--top') or '--sql'.\n"
            ),
        ),
        (
            ["values", *_DWD_KL, "--latitude=51.0", "--rank=5"],
            "Error: Missing option '--longitude'. Required with '--latitude'.\n",
        ),
        (
            ["values", *_DWD_KL, "--latitude=51.0", "--longitude=13.7"],
            "Error: Missing option: one of '--rank' or '--distance', required with '--latitude' and '--longitude'.\n",
        ),
        (
            ["values", *_DWD_KL, "--latitude=51.0", "--longitude=13.7", "--rank=5", "--distance=25"],
            (
                "Error: Options '--rank' and '--distance' cannot be used together, "
                "give exactly one of '--rank' or '--distance'.\n"
            ),
        ),
        (
            ["stations", *_DWD_KL, "--left=13", "--top=52"],
            (
                "Error: Missing option '--bottom'. Required with '--left' and '--top'.\n"
                "Missing option '--right'. Required with '--left' and '--top'.\n"
            ),
        ),
        (
            ["stations", *_DWD_KL, "--stations=01048", "--rank=5"],
            "Error: Option '--rank' requires ('--latitude' and '--longitude') or '--name'.\n",
        ),
        (
            ["stations", *_DWD_KL, "--name=Dresden", "--distance=25"],
            "Error: Option '--distance' requires '--latitude' and '--longitude'.\n",
        ),
        (["history", *_DWD_KL], "Error: Missing option: one of '--all' or '--stations'.\n"),
        (
            ["interpolate", *_DWD_KL, "--timestamp=2020-06-30", "--station=01048", "--latitude=51", "--longitude=13.7"],
            (
                "Error: Options '--station' and '--latitude' cannot be used together, "
                "give exactly one of '--station' or ('--latitude' and '--longitude').\n"
            ),
        ),
        (
            ["summarize", *_DWD_KL, "--timestamp=2020-06-30"],
            "Error: Missing option: one of '--station' or ('--latitude' and '--longitude').\n",
        ),
        (["radar"], f"Error: {_RADAR_ONE_OF}\n"),
        (
            ["radar", "--dwd", "--all"],
            (
                "Error: Options '--dwd' and '--all' cannot be used together, give exactly one of '--dwd', '--all', "
                "'--odim-code', '--wmo-code' or '--country-name'.\n"
            ),
        ),
        # an empty value, e.g. from an unset shell variable, selects nothing
        (["radar", "--odim-code="], f"Error: {_RADAR_ONE_OF}\n"),
        (["radar", "--country-name="], f"Error: {_RADAR_ONE_OF}\n"),
        # a single value's error is told as click tells an invalid value, with the value refused;
        # --sections is a set, so the position pydantic gives within it points nowhere and is left out
        (
            ["values", *_DWD_KL, "--stations=01048", "--distance=-1"],
            "Error: Invalid value for '--distance': Input should be greater than or equal to 0 (got -1.0).\n",
        ),
        (
            ["history", *_DWD_KL, "--stations=01048", "--sections=name,foo"],
            (
                "Error: Invalid value for '--sections': Input should be 'name', 'parameter', 'device', 'geography' "
                "or 'missing_data' (got 'foo').\n"
            ),
        ),
        (
            ["values", *_DWD_KL, "--stations=01048", '--unit-targets={"temperature": 5}'],
            "Error: Invalid value for '--unit-targets': temperature: Input should be a valid string (got 5).\n",
        ),
        # a field validator's ValueError, told without pydantic's "Value error, " in front of it
        (
            ["values", *_DWD_KL, "--stations=01048", "--unit-targets={bad"],
            (
                "Error: Invalid value for '--unit-targets': Expecting property name enclosed in double quotes: "
                "line 1 column 2 (char 1) (got '{bad').\n"
            ),
        ),
        (
            ["fields", "--provider=dwd", "--network=observation", "--resolution=daily", "--dataset=kl"],
            "Error: Missing option '--period'.",
        ),
    ],
)
def test_cli_refuses_selection(args: list[str], message: str) -> None:
    """Test each rule over several options is a usage error, before anything is fetched."""
    runner = CliRunner()
    result = runner.invoke(cli, args)
    assert result.exit_code == 2, result.output
    assert message in result.output
    # one line per problem, without pydantic's echo of every option the command took
    assert "input_value" not in result.output


def test_cli_values_refuses_unknown_unit_targets_quantity() -> None:
    """Test a unit target for a quantity the converter does not know is a usage error, not a traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["values", *_DWD_KL, "--stations=01048", '--unit-targets={"foo": "bar"}'])
    assert result.exit_code == 2, result.output
    assert (
        "Error: Invalid value for '--unit-targets': Invalid unit targets: quantities not supported: foo."
        in result.output
    )
    # one line, without pydantic's echo of the input
    assert "input_value" not in result.output


def test_cli_values_refuses_every_bad_unit_target_in_one_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """The usage error names every wrong entry, a unit of one quantity and a quantity that is none (GH-4319)."""
    monkeypatch.delenv("WD_TS_UNIT_TARGETS", raising=False)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "values",
            *_DWD_KL,
            "--stations=01048",
            '--unit-targets={"speed": "knot", "duration": "minute", "pressure": "bar", "foo": "x"}',
        ],
    )
    assert result.exit_code == 2, result.output
    assert "Unit knot not supported for type speed. Supported units are: meter_per_second" in result.output
    assert "Unit bar not supported for type pressure." in result.output
    assert "quantities not supported: foo. Supported quantities are: angle" in result.output
    assert "Unit minute" not in result.output


def test_cli_values_does_not_blame_the_command_line_for_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a WD_* environment variable Settings refuses is not told as a bad --unit-targets."""
    monkeypatch.setenv("WD_CACHE_DISABLE", "notabool")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["values", *_DWD_KL, "--stations=01048", '--unit-targets={"temperature": "degree_fahrenheit"}']
    )
    assert result.exit_code == 1, result.output
    assert "Error: WD_CACHE_DISABLE is invalid: " in result.output
    assert "--unit-targets" not in result.output


def test_cli_values_does_not_blame_an_absent_unit_targets_for_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a WD_TS_UNIT_TARGETS that Settings refuses is not told as a bad --unit-targets nobody gave."""
    monkeypatch.setenv("WD_TS_UNIT_TARGETS", '{"foo": "bar"}')
    runner = CliRunner()
    result = runner.invoke(cli, ["values", *_DWD_KL, "--stations=01048"])
    assert result.exit_code == 1, result.output
    assert "Error: WD_TS_UNIT_TARGETS is invalid: " in result.output
    assert "--unit-targets" not in result.output


_POINT_ARGS = [
    "--provider=dwd",
    "--network=observation",
    "--parameters=daily/kl/temperature_air_mean_2m",
    "--station=00071",
    "--timestamp=1986-10-31",
]


@pytest.fixture
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the WD_* variables and the `.env` of whoever runs the tests out of the settings.

    The cache directory the test session gives each worker is kept.
    """
    for name in list(os.environ):
        if name.startswith("WD_") and name != "WD_CACHE_DIR":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


class _SettingsTaken(Exception):  # noqa: N818
    """Raised in place of fetching, carrying the options a command built."""


def _settings_of(monkeypatch: pytest.MonkeyPatch, args: list[str], env: dict[str, str]) -> Options:
    """Run a command up to its fetch, and return the options it would fetch with."""

    def take(_get: object, *, options: Options, **_kwargs: object) -> None:
        raise _SettingsTaken(options)

    monkeypatch.setattr("wetterdienst.ui.cli._collect_or_exit", take)
    result = CliRunner().invoke(cli, args, env=env)
    assert isinstance(result.exception, _SettingsTaken), result.output
    return result.exception.args[0]


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_values_leaves_a_setting_no_option_was_given_for_to_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test the WD_TS_* variables set what `values` was given no option for, and an option given outranks one."""
    env = {
        "WD_TS_SHAPE": "wide",
        "WD_TS_HUMANIZE": "false",
        "WD_TS_CONVERT_UNITS": "false",
        "WD_TS_UNIT_TARGETS": '{"temperature": "degree_fahrenheit"}',
        "WD_TS_MIN_COVERAGE": "0.5",
        "WD_TS_MIN_COVERAGE_BY": "max",
        "WD_TS_DROP_NULLS": "false",
    }
    options = _settings_of(monkeypatch, ["values", *_DWD_KL, "--stations=01048"], env)
    assert options.shape == "wide"
    assert options.humanize is False
    assert options.convert_units is False
    assert options.unit_targets == {"temperature": "degree_fahrenheit"}
    assert options.min_coverage == 0.5
    assert options.min_coverage_by == "max"
    assert options.drop_nulls is False
    # an option given at its default value is given all the same
    options = _settings_of(
        monkeypatch,
        [
            "values",
            *_DWD_KL,
            "--stations=01048",
            "--shape=long",
            "--humanize=true",
            "--convert-units=true",
            "--min-coverage=0.95",
            "--min-coverage-by=min",
            "--drop-nulls=true",
        ],
        env,
    )
    assert options.shape == "long"
    assert options.humanize is True
    assert options.convert_units is True
    assert options.min_coverage == 0.95
    assert options.min_coverage_by == "min"
    assert options.drop_nulls is True


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize("command", ["interpolate", "summarize"])
def test_cli_estimate_leaves_a_setting_no_option_was_given_for_to_the_environment(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    """Test the WD_TS_* variables set what `interpolate` and `summarize` were given no option for."""
    env = {
        "WD_TS_HUMANIZE": "false",
        "WD_TS_CONVERT_UNITS": "false",
        "WD_TS_ESTIMATE_RADIUS_SMOOTH": "60",
        "WD_TS_ESTIMATE_RADIUS_PATCHY": "15",
        "WD_TS_ESTIMATE_NEARBY_RADIUS": "0",
    }
    options = _settings_of(monkeypatch, [command, *_POINT_ARGS], env)
    assert options.humanize is False
    assert options.convert_units is False
    assert options.estimate_radius_smooth == 60
    assert options.estimate_radius_patchy == 15
    assert options.estimate_nearby_radius == 0
    options = _settings_of(
        monkeypatch,
        [
            command,
            *_POINT_ARGS,
            "--humanize=true",
            "--convert-units=true",
            "--estimate-radius-smooth=40",
            "--estimate-radius-patchy=20",
            # a summary has no such option, it takes the nearest station with data
            *(["--estimate-nearby-radius=0.5"] if command == "interpolate" else []),
        ],
        env,
    )
    assert options.humanize is True
    assert options.convert_units is True
    assert options.estimate_radius_smooth == 40
    assert options.estimate_radius_patchy == 20
    assert options.estimate_nearby_radius == (0.5 if command == "interpolate" else 0)


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (
            ["interpolate", *_POINT_ARGS, '--estimate-radius={"temperature_air_median": 10}'],
            (
                "Error: Invalid value for '--estimate-radius': Invalid parameters in "
                "estimate_radius: ['temperature_air_median'] not in the canonical parameters "
                "(got {'temperature_air_median': 10.0}).\n"
            ),
        ),
        (
            ["summarize", *_POINT_ARGS, '--estimate-radius={"temperature_air_mean_2m": -1}'],
            (
                "Error: Invalid value for '--estimate-radius': temperature_air_mean_2m: "
                "Input should be greater than or equal to 0 (got -1).\n"
            ),
        ),
        (
            ["summarize", *_POINT_ARGS, '--unit-targets={"foo": "bar"}'],
            "Error: Invalid value for '--unit-targets': Invalid unit targets: ",
        ),
    ],
)
def test_cli_estimate_refuses_a_setting_by_its_option(args: list[str], message: str) -> None:
    """Test a setting an option of `interpolate` or `summarize` gives is refused by that option, in a line."""
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2, result.output
    assert message in result.output
    assert "input_value" not in result.output
    assert "Value error, " not in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    ("env", "option"),
    [
        ({"WD_CACHE_DISABLE": "notabool"}, '--unit-targets={"temperature": "degree_fahrenheit"}'),
        # merged into the dict the option gives, so where pydantic locates the error does not tell
        ({"WD_TS_ESTIMATE_RADIUS": '{"foo": 5}'}, '--estimate-radius={"precipitation_amount": 5}'),
        ({"WD_TS_UNIT_TARGETS": '{"foo": "bar"}'}, '--unit-targets={"temperature": "degree_fahrenheit"}'),
    ],
)
@pytest.mark.parametrize(("command", "kind"), [("interpolate", "interpolation"), ("summarize", "summary")])
def test_cli_estimate_does_not_blame_the_command_line_for_the_environment(
    env: dict[str, str],
    option: str,
    command: str,
    kind: str,
) -> None:
    """Test a WD_* variable Settings refuses is not told as a usage error of `interpolate` or `summarize`."""
    result = CliRunner().invoke(cli, [command, *_POINT_ARGS, option.replace("KIND", kind)], env=env)
    assert result.exit_code == 1, result.output
    assert "Usage:" not in result.output
    (variable,) = env
    assert f"Error: {variable} is invalid: " in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_values_does_not_blame_a_given_unit_targets_for_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a WD_TS_UNIT_TARGETS that Settings refuses is not told as a bad --unit-targets given beside it."""
    monkeypatch.setenv("WD_TS_UNIT_TARGETS", '{"foo": "bar"}')
    result = CliRunner().invoke(
        cli, ["values", *_DWD_KL, "--stations=01048", '--unit-targets={"temperature": "degree_fahrenheit"}']
    )
    assert result.exit_code == 1, result.output
    assert "Error: WD_TS_UNIT_TARGETS is invalid: " in result.output
    assert "--unit-targets" not in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    "args",
    [["values", *_DWD_KL, "--stations=01048"], ["interpolate", *_POINT_ARGS], ["summarize", *_POINT_ARGS]],
)
def test_cli_passes_settings_no_option_was_given_for(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Test a command left its options out passes Settings nothing, which the environment then sets.

    Among them are the host settings no option sets at all, such as `cache_dir`.
    """
    calls: list[dict] = []

    def record(**kwargs: object) -> Settings:
        calls.append(kwargs)
        return Settings(**kwargs)

    # the commands read `Settings` from the package when they run, not when the command line is imported (GH-3809)
    monkeypatch.setattr("wetterdienst.Settings", record)
    _settings_of(monkeypatch, args, {})
    assert calls
    assert all(not kwargs for kwargs in calls)


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_values_option_outranks_a_malformed_variable_for_its_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test an option given on the command line replaces a WD_TS_* variable Options would refuse."""
    options = _settings_of(
        monkeypatch, ["values", *_DWD_KL, "--stations=01048", "--shape=long"], {"WD_TS_SHAPE": "bogus"}
    )
    assert options.shape == "long"


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_estimate_refuses_an_option_with_the_value_it_gave(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a refused dict is shown as the option gave it, not merged with the environment's."""
    monkeypatch.setenv("WD_TS_ESTIMATE_RADIUS", '{"precipitation_amount": 5}')
    result = CliRunner().invoke(cli, ["summarize", *_POINT_ARGS, '--estimate-radius={"foo": 1}'])
    assert result.exit_code == 2, result.output
    assert (
        "Error: Invalid value for '--estimate-radius': Invalid parameters in estimate_radius: "
        "['foo'] not in the canonical parameters (got {'foo': 1.0}).\n"
    ) in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_values_refuses_an_option_beside_a_malformed_variable_another_option_replaces() -> None:
    """Test a malformed WD_TS_* variable an option replaces does not stand in for another option's error."""
    result = CliRunner().invoke(
        cli,
        ["values", *_DWD_KL, "--stations=01048", "--shape=long", '--unit-targets={"foo": "bar"}'],
        env={"WD_TS_SHAPE": "bogus"},
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--unit-targets': Invalid unit targets: " in result.output


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["values", *_DWD_KL, "--stations=01048"], id="values"),
        pytest.param(["interpolate", *_DWD_KL, "--station=01048", "--timestamp=2020-06-30"], id="interpolate"),
        pytest.param(["summarize", *_DWD_KL, "--station=01048", "--timestamp=2020-06-30"], id="summarize"),
    ],
)
def test_cli_refuses_unknown_unit_targets_unit(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Test a unit the converter has none of is a usage error before anything is fetched (GH-2306).

    It was refused only once the stations had been fetched, with a traceback and exit status 1.
    """
    monkeypatch.delenv("WD_TS_UNIT_TARGETS", raising=False)
    runner = CliRunner()
    result = runner.invoke(cli, [*args, '--unit-targets={"temperature": "furlong"}'])
    assert result.exit_code == 2, result.output
    assert "Invalid unit targets: Unit furlong not supported for type temperature." in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_summarize_has_no_estimate_nearby_radius(monkeypatch: pytest.MonkeyPatch) -> None:
    """`summarize` has no `--estimate-nearby-radius`, which no summary read (GH-3077); `interpolate` has it."""

    def run(args: list[str]) -> Result:
        def take(_get: object, *, options: Options, **_kwargs: object) -> None:
            raise _SettingsTaken(options)

        monkeypatch.setattr("wetterdienst.ui.cli._collect_or_exit", take)
        return CliRunner().invoke(cli, args, env={})

    refused = run(["summarize", *_POINT_ARGS, "--estimate-nearby-radius=0.5"])
    assert refused.exit_code == 2, refused.output
    assert is_no_such_option(refused.output, "--estimate-nearby-radius")
    taken = run(["interpolate", *_POINT_ARGS, "--estimate-nearby-radius=0.5"])
    assert isinstance(taken.exception, _SettingsTaken), taken.output
    assert taken.exception.args[0].estimate_nearby_radius == 0.5


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["cache"], id="cache"),
        pytest.param(["info"], id="info"),
        pytest.param(["providers"], id="providers"),
        pytest.param(["coverage", "--provider=dwd", "--network=observation"], id="coverage-one-network"),
        pytest.param(["radar", "--dwd"], id="radar"),
        pytest.param(["auth", "--provider=aemet", "--network=observation"], id="auth"),
        pytest.param(["stations", *_DWD_KL, "--all"], id="stations"),
        pytest.param(["values", *_DWD_KL, "--stations=01048"], id="values"),
        pytest.param(["history", *_DWD_KL, "--stations=01048"], id="history"),
        pytest.param(["issues", "--provider=dwd", "--network=mosmix", "--station=10147"], id="issues"),
        pytest.param(["interpolate", *_POINT_ARGS], id="interpolate"),
        pytest.param(["summarize", *_POINT_ARGS], id="summarize"),
        pytest.param(["alerts"], id="alerts"),
    ],
)
def test_cli_tells_a_malformed_setting_by_its_variable(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Test a malformed WD_* setting is told by its variable, without its value, and exits 1 (GH-2335).

    It used to end in pydantic's traceback, which names the field and repeats the value, or, where a
    command builds its settings inside a catch-all, in that handler's log of the traceback.
    """
    monkeypatch.setenv("WD_CACHE_DISABLE", "secret-ish")
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1, result.output
    assert "Error: WD_CACHE_DISABLE is invalid: Input should be a valid boolean" in result.output
    assert "secret-ish" not in result.output
    assert not isinstance(result.exception, ValidationError)


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["coverage", "--provider=dwd", "--network=radar"], id="coverage-no-discover"),
        pytest.param(["coverage", "--provider=nope", "--network=nope"], id="coverage-unknown-network"),
        pytest.param(["coverage", "--provider=dwd"], id="coverage-missing-network"),
        pytest.param(["radar", "--odim-code=x"], id="radar-bad-code"),
        pytest.param(["radar"], id="radar-no-selector"),
    ],
)
def test_cli_tells_a_usage_error_before_a_malformed_setting(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """Test a usage error of `coverage` or `radar` is still exit 2 beside a malformed setting (GH-2619).

    As in `stations` and `values`, the command line is checked before the environment is told.
    """
    monkeypatch.setenv("WD_CACHE_DISABLE", "secret-ish")
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2, result.output
    assert "WD_CACHE_DISABLE" not in result.output


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_leaves_another_models_error_beside_a_malformed_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test an error of a model other than the settings is not told as the environment's (GH-2335).

    An option can override a malformed variable, and the command then runs on; an error it meets
    later is its own, and was replaced by the variable's line.
    """
    from pydantic import BaseModel  # noqa: PLC0415

    from wetterdienst.ui.cli import _Cli  # noqa: PLC0415

    class Other(BaseModel):
        number: int

    group = _Cli()

    @group.command()
    def boom() -> None:
        Other.model_validate({"number": "x"})

    monkeypatch.setenv("WD_CACHE_DISABLE", "secret-ish")
    result = CliRunner().invoke(group, ["boom"])
    assert isinstance(result.exception, ValidationError)
    assert result.exception.title == "Other"
    assert "WD_CACHE_DISABLE" not in result.output


def test_cli_values_refuses_a_min_coverage_from_the_environment_outside_zero_to_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test a WD_TS_MIN_COVERAGE above 1 is refused by its setting, not run into "No data" (GH-2334).

    `values` reads it when --min-coverage is not given; one above 1 used to skip every station.
    It is told by its variable with status 1 (GH-2335): a usage error blaming the option nobody gave
    would be status 2 instead.
    """

    def take(_get: object, *, settings: Settings, **_kwargs: object) -> None:
        raise _SettingsTaken(settings)

    # settings that got through would be fetched with; stop there rather than reach DWD
    monkeypatch.setattr("wetterdienst.ui.cli._collect_or_exit", take)
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "5")
    runner = CliRunner()
    result = runner.invoke(cli, ["values", *_DWD_KL, "--stations=01048"])
    assert result.exit_code == 1, result.output
    assert "Error: WD_TS_MIN_COVERAGE is invalid: Input should be less than or equal to 1" in result.output


def test_issues_dwd_swsmos(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test the issues command lists the dwd/swsmos runs rather than refusing the network (GH-2319)."""
    from wetterdienst.provider.dwd.swsmos import api  # noqa: PLC0415

    monkeypatch.setattr(
        api,
        "list_remote_files_fsspec",
        lambda *_args, **_kwargs: [f"{api._BASE_URL}/swsmos_20261004060000_opendata.csv.bz2"],  # noqa: SLF001
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["issues", "--provider=dwd", "--network=swsmos", "--station=A006"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["issues"] == ["2026-10-04T06:00:00.000000+00:00"]


def test_issues_help_says_what_the_lead_time_does() -> None:
    """Test `issues` describes --lead-time as refused for MOSMIX and SWSMOS (GH-2347).

    The help said "ignored by other networks", which `values` says of its own --lead-time and is true
    there, but `issues` refuses the option for MOSMIX and SWSMOS. The default it names is the one
    `available_issues` lists when the option is left out.
    """
    import inspect  # noqa: PLC0415

    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415

    help_text = next(param.help for param in cli.commands["issues"].params if param.name == "lead_time")
    assert "; DMO only, refused for MOSMIX and SWSMOS." in help_text
    default = inspect.signature(DwdDmoRequest.available_issues).parameters["lead_time"].default
    # an enum member for lead_time (SHORT = 78), named on the command line by its lowercased name
    assert help_text.endswith(f"Default: {getattr(default, 'name', default).lower()}")


def test_issues_help_says_which_products_the_dataset_names() -> None:
    """Test `issues` names the product of each network and the default `available_issues` lists (GH-4093)."""
    import inspect  # noqa: PLC0415

    from wetterdienst.provider.dwd.dmo import DwdDmoRequest  # noqa: PLC0415
    from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest  # noqa: PLC0415

    option = next(param for param in cli.commands["issues"].params if param.name == "dataset")
    assert list(option.type.choices) == ["icon", "icon_eu", "large", "small", "snow"]
    dmo_default = inspect.signature(DwdDmoRequest.available_issues).parameters["dataset"].default
    mosmix_default = inspect.signature(DwdMosmixRequest.available_issues).parameters["dataset"].default
    assert f"icon or icon_eu (default {dmo_default})" in option.help
    assert f"large, small or snow (default {mosmix_default})" in option.help


@pytest.mark.parametrize(("network", "station"), [("mosmix", "10147"), ("swsmos", "A006")])
def test_issues_refuses_the_lead_time_for_mosmix_and_swsmos(network: str, station: str) -> None:
    """Test `issues` refuses --lead-time for MOSMIX and SWSMOS, as its help says (GH-2347).

    --dataset is refused by what the network accepts: `test_issues_refuses_a_product_of_the_other_network`.
    """
    result = CliRunner().invoke(
        cli,
        ["issues", "--provider=dwd", f"--network={network}", f"--station={station}", "--lead-time=long"],
    )
    assert result.exit_code == 2, result.output
    assert "lead_time applies to DWD DMO only" in result.stderr


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(InvalidEnumerationError("lead_time applies to DWD DMO only (got DwdMosmixRequest)"), id="option"),
        pytest.param(StationNotFoundError("no station 99999"), id="station"),
    ],
)
def test_issues_tells_a_refusal_in_one_line(
    refusal: Exception, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test `issues` reports a refusal the caller can rephrase as a usage error, not a traceback (GH-2368).

    The refusals are read from the check `/api/issues` uses to tell a 400 from a 500: a DMO-only option
    on MOSMIX is the one `get_issues` raises today, and a second member of the set stands for the rest.
    """

    def get_issues(**_kwargs: object) -> list[str]:
        raise refusal

    monkeypatch.setattr("wetterdienst.ui.cli.get_issues", get_issues)
    result = CliRunner().invoke(cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=10147"])

    assert result.exit_code == 2, result.output
    # click's usage header, then the refusal in one line
    assert result.stderr.endswith(f"\n\nError: {refusal}\n")
    assert "Traceback" not in caplog.text


def test_issues_keeps_the_traceback_for_an_upstream_failure(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test `issues` logs an upstream failure with its traceback and exits 1, unlike a refusal (GH-2368)."""
    import logging  # noqa: PLC0415

    def get_issues(**_kwargs: object) -> list[str]:
        msg = "upstream listing unreachable"
        raise FileNotFoundError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_issues", get_issues)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(cli, ["issues", "--provider=dwd", "--network=mosmix", "--station=10147"])

    assert result.exit_code == 1, result.output
    assert "Failed to get issues." in caplog.text
    assert "Traceback" in caplog.text
    assert "FileNotFoundError: upstream listing unreachable" in caplog.text


@pytest.mark.usefixtures("_no_ambient_settings")
def test_cli_tells_a_numeric_auth_setting_by_its_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test a WD_AUTH__CEDA the environment decodes as a number is told by its variable, in one line (GH-2379).

    It used to end in a bare `TypeError` traceback that named nothing.
    """
    monkeypatch.setenv("WD_AUTH__CEDA", "5")
    result = CliRunner().invoke(cli, ["cache"])
    assert result.exit_code == 1, result.output
    assert "Error: WD_AUTH__CEDA is invalid: Input should be a valid tuple" in result.output.splitlines()
    assert "Traceback" not in result.output


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["values", *_DWD_KL, "--stations=01048"], id="values"),
        pytest.param(["interpolate", *_DWD_KL, "--station=01048"], id="interpolate"),
        pytest.param(["summarize", *_DWD_KL, "--station=01048"], id="summarize"),
        pytest.param(["alerts"], id="alerts"),
    ],
)
def test_cli_date_is_refused_naming_timestamp(args: list[str]) -> None:
    """Test --date, renamed to --timestamp, is refused by naming it, where click knew no such option (GH-2438).

    Only on the commands that had it in 0.139.0: `stations` never did (GH-3869, `tests/ui/test_renamed_routes.py`).
    """
    for date in ("--date=2020-06-30", "--date"):
        result = CliRunner().invoke(cli, [*args, date])
        assert result.exit_code == 2, result.output
        assert "Error: --date was renamed to --timestamp." in result.output
    # the old name is no option to offer
    help_ = CliRunner().invoke(cli, [args[0], "--help"])
    assert "--timestamp" in help_.output
    assert "--date " not in help_.output


@pytest.mark.parametrize("network", ["alerts", "radar"])
@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["stations", "--all"], id="stations"),
        pytest.param(["values", "--stations=1"], id="values"),
        pytest.param(["history", "--all"], id="history"),
        pytest.param(["interpolate", "--station=1", "--timestamp=2020-01-01"], id="interpolate"),
        pytest.param(["summarize", "--station=1", "--timestamp=2020-01-01"], id="summarize"),
    ],
)
def test_cli_timeseries_command_refuses_a_standalone_network(args: list[str], network: str) -> None:
    """A network without a metadata model has no stations or values: a usage error, not a traceback (GH-2492)."""
    result = CliRunner().invoke(cli, [args[0], "--provider=dwd", f"--network={network}", "--parameters=x", *args[1:]])
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(
        f"\n\nError: Provider 'dwd' and network '{network}' have no stations or values to request. "
        "`wetterdienst providers` lists the available ones.\n"
    )


def test_cli_history_refuses_a_network_without_history_before_the_station_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A network without station history is refused before its catalogue is downloaded to find out (GH-2492)."""

    def get_stations(*_args: object, **_kwargs: object) -> None:
        msg = "the station lookup was reached"
        raise AssertionError(msg)

    monkeypatch.setattr("wetterdienst.ui.cli.get_stations", get_stations)
    result = CliRunner().invoke(
        cli, ["history", "--provider=dwd", "--network=mosmix", "--parameters=hourly/small", "--all"]
    )
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith("\n\nError: History not implemented for DwdMosmixRequest\n")


_COVERAGE_NEEDS_A_NETWORK = (
    "Error: coverage describes one network, so both provider and network are required. "
    "To list the providers and their networks, use `wetterdienst providers`.\n"
)


@pytest.mark.parametrize(
    "args",
    [
        pytest.param([], id="neither"),
        pytest.param(["--provider=", "--network="], id="empty"),
        pytest.param(["--provider=dwd"], id="provider-only"),
        pytest.param(["--network=observation"], id="network-only"),
        pytest.param(["--resolutions=daily"], id="resolutions"),
        pytest.param(["--datasets=climate_summary"], id="datasets"),
        pytest.param(["--resolutions=daily", "--datasets=climate_summary"], id="both"),
        pytest.param(["--network=observation", "--datasets=climate_summary"], id="network-and-datasets"),
        pytest.param(["--provider=dwd", "--datasets=climate_summary"], id="provider-and-datasets"),
    ],
)
def test_coverage_without_provider_and_network_is_a_usage_error_that_names_providers(args: list[str]) -> None:
    """`coverage` listed every provider until 1.0.0; the error says it is `providers` now (GH-3996)."""
    result = CliRunner().invoke(cli, ["coverage", *args])
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(f"\n\n{_COVERAGE_NEEDS_A_NETWORK}")
    assert result.stdout == ""


def test_providers_lists_every_provider() -> None:
    """`providers` without --provider lists every provider and its networks, each with `configured`."""
    result = CliRunner().invoke(cli, ["providers"])
    assert result.exit_code == 0, result.output
    answer = json.loads(result.stdout)
    assert {provider["provider"] for provider in answer["providers"]} == set(Wetterdienst.registry)
    assert all("configured" in network for provider in answer["providers"] for network in provider["networks"])


def _stub_the_frost_probe(monkeypatch: pytest.MonkeyPatch, content: object, status: int) -> list[str]:
    """Answer the probe of `metno/frost` with `content` and `status`, offline; return the URLs asked."""
    from wetterdienst.util.network import File  # noqa: PLC0415

    asked: list[str] = []

    def download_file(**kwargs: str) -> File:
        asked.append(kwargs["url"])
        return File(url=kwargs["url"], content=content, status=status)

    monkeypatch.setattr("wetterdienst.provider.metno.frost.api.download_file", download_file)
    return asked


def _auth(*args: str) -> dict[str, object]:
    """Run `auth` for `metno/frost` (or the given options), and return the JSON it printed."""
    result = CliRunner().invoke(cli, ["auth", *(args or ("--provider=metno", "--network=frost"))])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


@pytest.mark.usefixtures("_no_ambient_settings")
def test_auth_of_a_network_without_credentials_is_valid_without_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A network that needs no credentials is configured and valid, and nothing is asked of its provider."""

    def probe(_api: object) -> None:
        pytest.fail("the provider was probed")

    monkeypatch.setattr(Wetterdienst, "is_valid", staticmethod(probe))
    assert _auth("--provider=dwd", "--network=observation") == {
        "provider": "dwd",
        "network": "observation",
        "auth": False,
        "configured": True,
        "valid": True,
    }


@pytest.mark.usefixtures("_no_ambient_settings")
def test_auth_without_a_credential_is_not_valid_and_does_not_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Credentials that are not configured are not valid, and a probe cannot be made without them."""
    asked = _stub_the_frost_probe(monkeypatch, Exception("must not be asked"), 500)
    assert _auth() == {"provider": "metno", "network": "frost", "auth": True, "configured": False, "valid": False}
    assert asked == []


@pytest.mark.usefixtures("_no_ambient_settings")
@pytest.mark.parametrize(
    ("content", "status", "valid"),
    [
        pytest.param(BytesIO(b"{}"), 200, True, id="accepted"),
        pytest.param(Exception("401, message='Unauthorized'"), 401, False, id="rejected"),
        pytest.param(OSError("certificate verify failed"), 500, None, id="could-not-tell"),
    ],
)
def test_auth_tells_what_the_probe_could_tell(
    monkeypatch: pytest.MonkeyPatch, content: object, status: int, *, valid: bool | None
) -> None:
    """`valid` is true, false or null as the probe's answer is accepted, rejected or no telling, with exit 0."""
    monkeypatch.setenv("WD_AUTH__METNO_FROST", "client-id")
    asked = _stub_the_frost_probe(monkeypatch, content, status)
    assert _auth() == {"provider": "metno", "network": "frost", "auth": True, "configured": True, "valid": valid}
    assert len(asked) == 1


def test_auth_of_an_unknown_network_is_a_usage_error() -> None:
    """An unknown provider or network is a usage error pointing at the coverage listing, as a 404 is for REST."""
    result = CliRunner().invoke(cli, ["auth", "--provider=dwd", "--network=abc"])
    assert result.exit_code == 2, result.output
    assert result.stderr.endswith(
        "\n\nError: No API available for provider dwd and network abc. "
        "`wetterdienst providers` lists the available ones.\n"
    )
    assert result.stdout == ""


@pytest.mark.parametrize("command", ["auth", "coverage"])
def test_a_network_whose_extra_is_missing_is_one_logged_line_on_auth_and_coverage(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, command: str
) -> None:
    """`auth` and `coverage` for a network whose extra is not installed print what to install (GH-2788).

    The same line and exit 1 as the data commands, not a traceback and not a usage error: the command
    line was right, the environment lacks the package.
    """
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    msg = (
        "Reading radar HDF5 requires h5netcdf, which is not installed. "
        'Install it with: pip install "wetterdienst[radar]"'
    )

    def resolve(*_args: object) -> None:
        raise MissingDependencyError(msg)

    monkeypatch.setattr(Wetterdienst, "resolve", resolve)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(cli, [command, "--provider=knmi", "--network=observation"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == [msg]
    assert all(record.exc_info is None for record in caplog.records)
    assert result.stdout == ""


@pytest.mark.parametrize("args", [["--provider=metno"], ["--network=frost"], []])
def test_auth_requires_provider_and_network(args: list[str]) -> None:
    """Both options are required: there is no listing of every network to fall back to."""
    result = CliRunner().invoke(cli, ["auth", *args])
    assert result.exit_code == 2, result.output
    assert "Missing option" in result.stderr


_FIELDS_DWD = [
    "fields",
    "--provider=dwd",
    "--network=observation",
    "--resolution=daily",
    "--dataset=daily",
    "--period=historical",
]


def test_cli_fields_without_pypdf_is_one_logged_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Test fields without pypdf prints what to install in one line, exit 1, and no traceback (GH-2667).

    The command logged "Could not retrieve fields." and the whole traceback for any `ImportError`,
    which `MissingDependencyError` is.
    """
    from wetterdienst.exceptions import MissingDependencyError  # noqa: PLC0415

    msg = 'Reading a PDF requires pypdf, which is not installed. Install it with: pip install "wetterdienst[pdf]"'

    def describe_fields(**_kwargs: object) -> None:
        raise MissingDependencyError(msg)

    monkeypatch.setattr("wetterdienst.provider.dwd.observation.DwdObservationRequest.describe_fields", describe_fields)
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(cli, _FIELDS_DWD)

    assert result.exit_code == 1
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == [msg]
    assert all(record.exc_info is None for record in caplog.records)


def _fail_to_import(monkeypatch: pytest.MonkeyPatch, *, provider: str, network: str) -> None:
    """Make one network fail to import, as a broken install of a package it needs does."""
    resolve = Wetterdienst.resolve

    def failing(requested_provider: str, requested_network: str) -> object:
        if (requested_provider, requested_network) == (provider, network):
            msg = f"Module wetterdienst.provider.{provider}.{network} failed to import: lxml.etree not found."
            raise ImportError(msg)
        return resolve(requested_provider, requested_network)

    monkeypatch.setattr(Wetterdienst, "resolve", failing)


def test_providers_leaves_out_a_network_that_fails_to_import(monkeypatch: pytest.MonkeyPatch) -> None:
    """The listing of every network does not list one it cannot import, and says so as a warning (GH-2801)."""
    _fail_to_import(monkeypatch, provider="dwd", network="dmo")
    result = CliRunner().invoke(cli, ["providers", "--provider=dwd"])

    assert result.exit_code == 0, result.output
    answer = json.loads(result.stdout)
    networks = [network["network"] for network in answer["providers"][0]["networks"]]
    assert "dmo" not in networks
    assert "observation" in networks
    assert "network-not-importable" in {warning["code"] for warning in answer["metadata"]["warnings"]}


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["coverage"], id="coverage"),
        pytest.param(["auth"], id="auth"),
        pytest.param(["stations", "--parameters=hourly/icon", "--all"], id="stations"),
    ],
)
def test_a_network_that_fails_to_import_is_the_import_error_not_an_unknown_network(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    """A listed network whose module fails to import is a failure with its own message, not a usage error (GH-2800).

    A usage error, exit 2, pointing at the listing of networks is what an unknown network is told as, and
    the network is in that listing. The import error keeps its traceback, as it does for the REST API's 500.
    """
    _fail_to_import(monkeypatch, provider="dwd", network="dmo")
    result = CliRunner().invoke(cli, [*args, "--provider=dwd", "--network=dmo"])

    assert result.exit_code == 1, result.output
    assert type(result.exception) is ImportError
    assert "lxml.etree not found" in str(result.exception)
    assert "Usage:" not in result.output
    assert "lists the available ones" not in result.output


def _cli_commands() -> dict[str, click.Command]:
    """Give the plain commands of the CLI by name, the groups left aside."""
    return {name: command for name, command in cli.commands.items() if not isinstance(command, click.Group)}


def _options(command: click.Command, *, hidden: bool | None = None) -> set[str]:
    """Give the long options of a command, only the hidden ones or only the offered ones if `hidden` is given."""
    return {
        opt
        for param in command.params
        if isinstance(param, click.Option) and (hidden is None or bool(param.hidden) is hidden)
        for opt in (*param.opts, *param.secondary_opts)
        if opt.startswith("--")
    }


@pytest.mark.parametrize("name", sorted(_cli_commands()))
def test_cli_usage_error_never_suggests_an_option_it_refuses(name: str) -> None:
    """A refused option is not offered by "Did you mean", and a renamed one is refused with the new one (GH-3167).

    `--end-date` is hidden, so as to be refused by its new name, but click guessed among every option a
    command registered, and answered `--lead-time` with `--end-date`, which says it is gone. Every long option
    any command has is given to every command as well: the ones it lacks (`--lead-time` for `stations`) must
    get no refused option as a suggestion, and the hidden ones must name an option the command offers.
    """
    command = _cli_commands()[name]
    refused = _options(command, hidden=True)
    offered = _options(command, hidden=False)
    every = {opt for other in _cli_commands().values() for opt in _options(other)} - {"--help", "--version"}
    assert refused.isdisjoint(offered)
    for option in sorted(every - offered):
        result = CliRunner().invoke(cli, [name, option])
        assert result.exit_code == 2, f"{name} {option}: {result.output}"
        error = result.output.split("Error:", 1)[1]
        if option in refused and f"{option} was removed: " in error:
            continue
        if option in refused:
            # renamed, or a name that was never an option and has what to use instead (`--limit`, GH-4411)
            match = re.search(rf"{re.escape(option)} was renamed to (--[a-z-]+)\.", error) or re.search(
                rf"{re.escape(option)} is not an option of {name}: .*?(--[a-z-]+)", error
            )
            assert match, f"{name} {option}: {error}"
            assert match.group(1) in offered, f"{name} {option} names {match.group(1)}, which is not offered"
        else:
            suggested = (
                set(re.findall(r"'(--[a-z-]+)'", error.split("Did you mean", 1)[-1]))
                if "Did you mean" in error
                else set()
            )
            assert not suggested & refused, f"{name} {option} suggests a refused option: {error}"


def test_cli_stations_lead_time_is_not_answered_with_end_date() -> None:
    """The case of GH-3167: `stations --lead-time` names no refused option."""
    result = CliRunner().invoke(cli, ["stations", "--lead-time=long"])
    assert result.exit_code == 2, result.output
    # click before 8.4 writes `No such option: --lead-time`, from 8.4 on `No such option '--lead-time'`
    assert "No such option" in result.output
    assert "--lead-time" in result.output
    assert "--end-date" not in result.output


_MOVED_FROM_ABOUT = ["auth", "coverage", "fields", "glossary", "providers"]


@pytest.mark.parametrize("command", _MOVED_FROM_ABOUT)
@pytest.mark.parametrize("options", [[], ["--provider=dwd", "--network=observation"], ["--help"]])
def test_about_command_moved_to_the_top_level_is_a_usage_error_that_names_it(command: str, options: list[str]) -> None:
    """`wetterdienst about <command>` is refused, with any options, naming `wetterdienst <command>` (GH-4000)."""
    result = CliRunner().invoke(cli, ["about", command, *options])

    assert result.exit_code == 2, result.output
    assert f"`wetterdienst about {command}` moved to `wetterdienst {command}`" in result.output
    # the old path is no alias: nothing was run, and nothing of the command's own is printed
    assert "Usage: wetterdienst [OPTIONS]" in result.output


@pytest.mark.parametrize("args", [[], ["--help"], ["--provider=dwd"], ["info"], ["nope"]])
def test_about_alone_is_a_usage_error_that_names_the_commands_that_moved(args: list[str]) -> None:
    """`wetterdienst about` is no group any more: it names the five commands that were its own (GH-4000)."""
    result = CliRunner().invoke(cli, ["about", *args])

    assert result.exit_code == 2, result.output
    for command in _MOVED_FROM_ABOUT:
        assert f"`wetterdienst {command}`" in result.output


def test_the_moved_commands_are_top_level_commands_and_about_is_none() -> None:
    """The five commands are in the top-level help, and `about` is neither listed nor hidden (GH-4000)."""
    assert set(_MOVED_FROM_ABOUT) <= set(cli.commands)
    assert "about" not in cli.commands
    assert "about" not in cli.list_commands(click.Context(cli))
    assert len(cli.commands) == 20

    help_text = CliRunner().invoke(cli, ["--help"]).output
    assert "about" not in help_text.split("Commands:", 1)[1]


@pytest.mark.parametrize("command", ["interpolate", "summarize"])
@pytest.mark.parametrize("option", ["--min-gain-of-value-pairs=0.2", "--num-additional-stations=5"])
def test_cli_refuses_an_estimate_option_that_is_gone_with_the_reason(command: str, option: str) -> None:
    """Refused in one sentence that says why (GH-5191)."""
    result = CliRunner().invoke(cli, [command, option])

    assert result.exit_code == 2
    assert (
        f"{option.split('=', maxsplit=1)[0]} was removed: how many stations an estimate reads follows from"
        in result.output
    )
