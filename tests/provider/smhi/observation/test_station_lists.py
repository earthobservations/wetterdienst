# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which stations SMHI's datasets have, and which series files are asked for (GH-4783)."""

import json
import re
from io import BytesIO

import pytest

from wetterdienst import Settings
from wetterdienst.provider.smhi.observation import SmhiObservationRequest
from wetterdienst.provider.smhi.observation import api as smhi_api
from wetterdienst.provider.smhi.observation.metadata import SmhiObservationMetadata
from wetterdienst.util.network import File

# the stations of each parameter's list: 2 is a radiation station, 3 measures temperature as well as sunshine, and the
# list of every parameter not named here has station 1 alone
_LISTED = {"1": [1, 3], "3": [1], "4": [1], "10": [2, 3], "11": [2], "24": [2]}


@pytest.fixture
def requested(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Serve the station lists above and 404 for every series, naming (parameter, station, period) of each."""
    series: list[tuple[str, str, str]] = []

    def station(key: int) -> dict[str, object]:
        # a list that lags: `to` of long ago, which is not looked at
        return {
            "id": key,
            "name": f"S{key}",
            "latitude": 60.0,
            "longitude": 18.0,
            "height": 1.0,
            "from": 0,
            "to": 86_400_000,
        }

    def download_files(urls: list[str], **_: object) -> list[File]:
        files = []
        for url in urls:
            name = url.rsplit("/", 1)[1].removesuffix(".json")
            body = json.dumps({"station": [station(key) for key in _LISTED.get(name, [1])]}).encode()
            files.append(File(url=url, content=BytesIO(body), status=200))
        return files

    def download_file(url: str, **_: object) -> File:
        found = re.search(r"/parameter/(\d+)/station/(\d+)/period/([a-z-]+)/", url)
        assert found
        series.append((found[1], found[2], found[3]))
        return File(url=url, content=FileNotFoundError(url), status=404)

    monkeypatch.setattr(smhi_api, "download_files", download_files)
    monkeypatch.setattr(smhi_api, "download_file", download_file)
    # the files fetched ahead of the walk go through the same names
    monkeypatch.setattr(smhi_api.SmhiObservationValues, "_files_ahead", lambda *_: None)
    return series


def _request(*parameters: tuple[str, ...]) -> SmhiObservationRequest:
    return SmhiObservationRequest(parameters=list(parameters), settings=Settings(cache_disable=True))


def test_a_radiation_station_is_no_station_of_the_data_dataset(requested: list) -> None:  # noqa: ARG001
    """A station that measures radiation alone is one of `solar`, and not of `data` (GH-4783)."""
    data = _request(("hourly", "data")).all().df
    solar = _request(("hourly", "solar")).all().df
    assert sorted(data["station_id"]) == ["1", "3"]
    assert sorted(solar["station_id"]) == ["2", "3"]


def test_a_request_for_data_asks_for_what_it_did_before() -> None:
    """The new hourly parameters are in datasets of their own (GH-4783)."""
    data = SmhiObservationMetadata["hourly"]["data"]
    assert [parameter.name_original for parameter in data] == ["1", "39", "4", "3", "21", "7", "6", "9", "16", "12"]


def test_no_series_is_asked_for_that_the_station_list_does_not_have(requested: list) -> None:
    """Only the parameters whose list has the station are asked for, both periods, whatever the list's dates say."""
    _request(("hourly", "data"), ("hourly", "solar")).filter_by_station_id("3").values().all()
    assert sorted(set(requested)) == [
        (parameter, "3", period) for parameter in ("1", "10") for period in ("corrected-archive", "latest-months")
    ]


def test_the_speed_beside_a_direction_is_asked_for_though_its_list_was_not_read(requested: list) -> None:
    """A direction asked for alone reads the speed's series, whose list `_all` had no reason to read."""
    _request(("hourly", "data", "wind_direction_mean_last_10min")).filter_by_station_id("1").values().all()
    # the direction has no file here, so the walk goes no further
    assert {parameter for parameter, _, _ in requested} == {"3"}
    request = _request(("hourly", "data", "wind_direction_mean_last_10min"))
    request.all()
    assert request._lists("4", "1")  # noqa: SLF001
    assert not request._lists("3", "2")  # noqa: SLF001
