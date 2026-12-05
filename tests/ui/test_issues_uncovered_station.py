# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`issues` of a station the product does not cover says so, as `values` of that station does (GH-4566).

`values` of a station that DMO's `icon_eu` or MOSMIX-L does not cover answers empty with an `unknown-station` warning.
`issues` answered `[]` with a log line, which reads as "no runs were issued". Nothing is downloaded here: the listings
are served by the test.
"""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.provider.dwd import issue_coverage
from wetterdienst.provider.dwd.dmo import DwdDmoRequest
from wetterdienst.provider.dwd.dmo import api as dmo_api
from wetterdienst.provider.dwd.issue_coverage import warn_if_station_not_covered
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.mosmix import api as mosmix_api
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

_COVERED = ("01001", "01025", "10147")
_RUN = "https://example.com/kmz/ptp_gdmog_01001_078_1_010000.kmz"
_MOSMIX_RUN = "https://example.com/kml/MOSMIX_L_2026111703_01001.kmz"

_DMO = {"provider": "dwd", "network": "dmo", "dataset": "icon_eu"}
_MOSMIX = {"provider": "dwd", "network": "mosmix", "dataset": "large"}


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Serve the REST app in process."""
    return TestClient(restapi.app)


class _Server:
    """What DWD lists: the stations a product covers, and the runs of those that have any."""

    def __init__(self, runs: list[str], covered: tuple[str, ...] = _COVERED) -> None:
        self.runs = runs
        self.covered = covered
        self.station_listings: list[str] = []

    def files(self, url: str, *_args: object, **_kwargs: object) -> list[str]:
        """List a station's runs, which a station that is not covered has no directory for."""
        station = url.rstrip("/").rsplit("/", 2)[-2]
        return self.runs if station in self.covered else []

    def directories(self, url: str, *_args: object, **_kwargs: object) -> list[dict]:
        """List the stations of a product, one directory each."""
        self.station_listings.append(url)
        return [{"name": f"{url.rstrip('/')}/{station}/", "type": "directory"} for station in self.covered]


def _serve(monkeypatch: pytest.MonkeyPatch, runs: list[str], covered: tuple[str, ...] = _COVERED) -> _Server:
    server = _Server(runs, covered)
    for module in (dmo_api, mosmix_api):
        monkeypatch.setattr(module, "list_remote_files_fsspec", server.files)
    monkeypatch.setattr(dmo_api, "list_remote_directory_fsspec", server.directories)
    # the helper's own listing, which MOSMIX relies on
    monkeypatch.setattr(issue_coverage, "list_remote_directory_fsspec", server.directories)
    return server


def _warnings() -> list[dict]:
    return [dict(warning) for warning in recorded_warnings()]


# --- the library -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dataset", "directory"),
    [("icon_eu", "dmo/icon-eu/single_stations"), ("icon", "dmo/icon/single_stations")],
)
def test_library_dmo_uncovered_station_is_told_unknown(
    monkeypatch: pytest.MonkeyPatch, dataset: str, directory: str
) -> None:
    """An empty list and the warning `values` gives for a station the product has none of, naming the station."""
    server = _serve(monkeypatch, [_RUN])
    begin_response()
    assert DwdDmoRequest.available_issues("99999", Settings(), dataset=dataset) == []
    (warning,) = _warnings()
    assert warning["code"] == "unknown-station"
    assert warning["stations"] == ["99999"]
    assert f"DWD DMO's {dataset}" in warning["message"]
    assert warning["message"].startswith("No station with station_id 99999 for ")
    assert "does not cover it" in warning["message"]
    # the stations of the product's own directory, which is the one `values` narrows its stations by
    assert server.station_listings == [f"https://opendata.dwd.de/weather/local_forecasts/{directory}"]


def test_library_dmo_covered_station_is_listed_and_the_stations_are_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station with runs costs no listing of the stations and carries no warning."""
    server = _serve(monkeypatch, [_RUN])
    begin_response()
    assert len(DwdDmoRequest.available_issues("01001", Settings(), dataset="icon_eu")) == 1
    assert _warnings() == []
    assert server.station_listings == []


def test_library_dmo_covered_station_without_runs_has_no_unknown_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A station the product covers whose directory is empty is an empty answer, and not an unknown station."""
    _serve(monkeypatch, [])
    begin_response()
    with caplog.at_level(logging.WARNING):
        assert DwdDmoRequest.available_issues("01001", Settings(), dataset="icon_eu") == []
    assert _warnings() == []
    assert "No DMO run listed" in caplog.text


def test_library_dmo_missing_station_listing_keeps_the_old_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the product's directory is not there nothing is claimed about the station: `[]` and the log line."""
    _serve(monkeypatch, [_RUN])

    missing = FileNotFoundError("not there")

    def failing(*_args: object, **_kwargs: object) -> list[dict]:
        raise missing

    monkeypatch.setattr(dmo_api, "list_remote_directory_fsspec", failing)
    begin_response()
    assert DwdDmoRequest.available_issues("99999", Settings(), dataset="icon_eu") == []
    assert _warnings() == []


@pytest.mark.parametrize(
    "failure",
    [DownloadError("https://example.com/", "502 Bad Gateway"), NoInternetError("offline")],
    ids=["outage", "offline"],
)
def test_library_listing_failed_upstream_is_raised_not_read_as_no_runs(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """An outage of the station listing is raised, as every download failure is: `[]` would read as a fact."""
    _serve(monkeypatch, [_RUN])

    def failing(*_args: object, **_kwargs: object) -> list[dict]:
        raise failure

    monkeypatch.setattr(dmo_api, "list_remote_directory_fsspec", failing)
    monkeypatch.setattr(issue_coverage, "list_remote_directory_fsspec", failing)
    with pytest.raises(type(failure)):
        DwdDmoRequest.available_issues("99999", Settings(), dataset="icon_eu")
    with pytest.raises(type(failure)):
        DwdMosmixRequest.available_issues("99999", Settings())


def test_library_dmo_listing_that_names_no_station_claims_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tree that stops being one directory per station (an empty listing) is no list of stations."""
    _serve(monkeypatch, [_RUN], covered=())
    begin_response()
    assert DwdDmoRequest.available_issues("99999", Settings(), dataset="icon_eu") == []
    assert _warnings() == []


def test_library_dmo_all_stations_asks_no_station(monkeypatch: pytest.MonkeyPatch) -> None:
    """The all-stations directory is no station's: nothing is said of one."""
    server = _serve(monkeypatch, [], covered=())
    begin_response()
    assert DwdDmoRequest.available_issues("99999", Settings(), dataset="icon_eu", station_group="all_stations") == []
    assert server.station_listings == []
    assert _warnings() == []


def test_library_mosmix_large_uncovered_station_is_told_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """MOSMIX-L has a directory per station, so the same applies."""
    server = _serve(monkeypatch, [_MOSMIX_RUN])
    begin_response()
    assert DwdMosmixRequest.available_issues("99999", Settings()) == []
    (warning,) = _warnings()
    assert warning["code"] == "unknown-station"
    assert warning["stations"] == ["99999"]
    assert "DWD MOSMIX-L" in warning["message"]
    assert server.station_listings == ["https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/"]


def test_library_mosmix_large_covered_station_is_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station with runs is listed, with no warning and no listing of the stations."""
    server = _serve(monkeypatch, [_MOSMIX_RUN])
    begin_response()
    assert len(DwdMosmixRequest.available_issues("01001", Settings())) == 1
    assert _warnings() == []
    assert server.station_listings == []


@pytest.mark.parametrize("dataset", ["small", "snow"])
def test_library_mosmix_all_stations_products_are_not_asked(monkeypatch: pytest.MonkeyPatch, dataset: str) -> None:
    """One run is every station's for MOSMIX-S and MOSMIX-SNOW, so no station is uncovered by it."""
    server = _serve(monkeypatch, [])
    monkeypatch.setattr(mosmix_api, "list_remote_files_fsspec", lambda *_a, **_k: [])
    begin_response()
    assert DwdMosmixRequest.available_issues("99999", Settings(), dataset=dataset) == []
    assert server.station_listings == []
    assert _warnings() == []


def test_the_helper_raises_what_the_next_request_meets_too() -> None:
    """No connection and a rate limit are raised, not read as a station the product does not cover."""
    from wetterdienst.exceptions import NoInternetError, ProviderRateLimitError  # noqa: PLC0415

    for failure in (NoInternetError("offline"), ProviderRateLimitError("https://example.com/", "limit")):

        def failing(*_args: object, failure: Exception = failure, **_kwargs: object) -> list[dict]:
            raise failure

        with pytest.raises(type(failure)):
            warn_if_station_not_covered("99999", "DWD DMO's icon_eu", "https://example.com/", Settings(), failing)


# --- the surfaces ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "product"),
    [({**_DMO, "station": "99999"}, "DWD DMO's icon_eu"), ({**_MOSMIX, "station": "99999"}, "DWD MOSMIX-L")],
    ids=["dmo", "mosmix"],
)
def test_rest_uncovered_station_is_a_200_with_the_warning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, params: dict[str, str], product: str
) -> None:
    """Empty, as `values` of the station is, with the warning in the `metadata` and in the header."""
    _serve(monkeypatch, [_RUN, _MOSMIX_RUN])
    response = client.get("/api/issues", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["issues"] == []
    (warning,) = body["metadata"]["warnings"]
    assert warning["code"] == "unknown-station"
    assert warning["stations"] == ["99999"]
    assert product in warning["message"]
    assert response.headers["X-Wetterdienst-Warnings"] == "unknown-station"


def test_rest_covered_station_has_no_warning(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning belongs to the uncovered station alone."""
    _serve(monkeypatch, [_RUN])
    response = client.get("/api/issues", params={**_DMO, "station": "01001"})
    assert response.status_code == 200, response.text
    assert len(response.json()["issues"]) == 1
    assert response.json()["metadata"]["warnings"] == []


def test_rest_warning_of_one_request_is_not_carried_to_the_next(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each answer holds its own warnings."""
    _serve(monkeypatch, [_RUN])
    uncovered = client.get("/api/issues", params={**_DMO, "station": "99999"})
    covered = client.get("/api/issues", params={**_DMO, "station": "01001"})
    assert len(uncovered.json()["metadata"]["warnings"]) == 1
    assert covered.json()["metadata"]["warnings"] == []


@pytest.mark.parametrize(
    "args",
    [
        ["--provider=dwd", "--network=dmo", "--dataset=icon_eu", "--station=99999"],
        ["--provider=dwd", "--network=mosmix", "--station=99999"],
    ],
    ids=["dmo", "mosmix"],
)
def test_cli_uncovered_station_is_exit_0_with_the_warning(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    """The command answers as the route does: empty, exit 0, the warning in the `metadata` it prints."""
    _serve(monkeypatch, [_RUN, _MOSMIX_RUN])
    result = CliRunner().invoke(cli, ["issues", *args])
    assert result.exit_code == 0, result.output
    body = json.loads(result.stdout)
    assert body["issues"] == []
    (warning,) = body["metadata"]["warnings"]
    assert warning["code"] == "unknown-station"
    assert warning["stations"] == ["99999"]


def test_mcp_issues_tool_carries_the_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tool answers what the route does."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    _serve(monkeypatch, [_RUN])
    mcp = build_mcp_server(restapi.app)

    async def _call() -> str:
        async with Client(mcp) as mcp_client:
            result = await mcp_client.call_tool("issues", {**_DMO, "station": "99999", "format": "json"})
            return result.content[0].text  # ty: ignore[unresolved-attribute]

    # the structured content of a tool that offers the compact text is `{"result": ...}` (GH-4622)
    body = json.loads(asyncio.run(_call()))["result"]
    assert body["issues"] == []
    assert [warning["code"] for warning in body["metadata"]["warnings"]] == ["unknown-station"]
