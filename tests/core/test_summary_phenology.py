# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A summary of a phenological date is the nearest station's `Jultag`, as DWD writes it (GH-4812).

Interpolating the dates of two stations would blend two counts that mean different things (`Jultag` is the day of the
year only inside the reference year, and negative before it), so an interpolation leaves them out. A summary takes the
nearest station's number whole: a negative one is kept, nothing is turned into a day of the year.

Offline: the two files of one plant are served as DWD writes them, with the catalogue of two stations.
"""

from __future__ import annotations

import datetime as dt
from io import BytesIO

import polars as pl
import pytest

from tests.provider.dwd.phenology.test_values_frame import _HISTORICAL, _RECENT, _URL
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst import Settings
from wetterdienst.provider.dwd.phenology import DwdPhenologyRequest
from wetterdienst.provider.dwd.phenology import api as phenology_api
from wetterdienst.util.network import File
from wetterdienst.util.response_warnings import PARAMETER_NOT_ESTIMATED, begin_response, recorded_warnings

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = dt.UTC
FLOWERING = "annual/annual_common_hazel/phenology_flowering_beginning"
#: Goosefeld (7521) and a second station, 7650, 12 km to the south of it
CATALOGUE = {"07521": (54.40, 9.85), "07650": (54.29, 9.85)}


def _serve(monkeypatch: pytest.MonkeyPatch) -> None:
    historical = f"{_URL}/historical/PH_Jahresmelder_Wildwachsende_Pflanze_Hasel_1979_2024_hist.txt"
    files = {historical: _HISTORICAL, f"{_URL}/recent/PH_Jahresmelder_Wildwachsende_Pflanze_Hasel_akt.txt": _RECENT}

    def download_file(*, url: str, **_: object) -> File:
        return File(url=url, content=BytesIO(files[url]), status=200)

    monkeypatch.setattr(phenology_api, "download_file", download_file)
    monkeypatch.setattr(phenology_api, "list_remote_files_fsspec", lambda *_args, **_kwargs: [historical])
    frame = pl.DataFrame(
        {
            "resolution": ["annual"] * 2,
            "dataset": ["annual_common_hazel"] * 2,
            "station_id": list(CATALOGUE),
            "start_timestamp": [dt.datetime(1950, 1, 1, tzinfo=UTC)] * 2,
            "end_timestamp": [None, None],
            "latitude": [lat for lat, _ in CATALOGUE.values()],
            "longitude": [lon for _, lon in CATALOGUE.values()],
            "elevation": [30.0, 30.0],
            "name": ["Goosefeld", "Sued"],
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )
    monkeypatch.setattr(DwdPhenologyRequest, "_all", lambda _self: frame.lazy())


def _request(parameter: str) -> DwdPhenologyRequest:
    year = dt.datetime(2024, 1, 1, tzinfo=UTC)
    return DwdPhenologyRequest(parameters=[parameter], start=year, end=year, settings=Settings(cache_disable=True))


def test_a_summary_gives_the_jultag_of_the_nearest_station_with_its_sign(monkeypatch: pytest.MonkeyPatch) -> None:
    """The southern station's 2024 date is -3 (29 December 2023): kept as DWD writes it, not read as a day of year."""
    _serve(monkeypatch)
    begin_response()

    near_goosefeld = _request(FLOWERING).summarize((54.41, 9.85)).df.row(0, named=True)
    near_south = _request(FLOWERING).summarize((54.28, 9.85)).df.row(0, named=True)

    assert (near_goosefeld["value"], near_goosefeld["taken_station_id"]) == (27.0, "07521")
    assert (near_south["value"], near_south["taken_station_id"]) == (-3.0, "07650")
    assert recorded_warnings() == []


def test_an_interpolation_leaves_the_date_out_and_names_the_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same request to `interpolate` answers nothing, and says that `summarize` answers it."""
    pytest.importorskip("scipy")
    _serve(monkeypatch)
    begin_response()

    result = _request(FLOWERING).interpolate((54.41, 9.85))

    assert result.df.is_empty()
    (warning,) = recorded_warnings()
    assert warning["code"] == PARAMETER_NOT_ESTIMATED
    assert f"`summarize` answers {FLOWERING} with the value of the nearest station." in warning["message"]
