# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`statistics` of values the source flags as suspect (GH-5391), from a stubbed by-station file of GHCN daily."""

from __future__ import annotations

from typing import Any

import pytest

from tests.model.statistics_stub import DAILY, at, serve_custom
from tests.provider.value_stubs import ghcnd_by_station, serve
from wetterdienst import Options, Settings
from wetterdienst.model import source_flags
from wetterdienst.model.source_flags import SourceCode, SourceFlags
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest
from wetterdienst.provider.noaa.ghcn import api as ghcn_api
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

_STATION = "USS0054K01S"


def _groups(monkeypatch: pytest.MonkeyPatch, **options: Any) -> tuple[dict[str, Any], list[str]]:  # noqa: ANN401
    """Give January's frost days of five readings: a clean one, two with a `QFLAG`, two with other flags."""
    rows = [
        (_STATION, "20240101", "TMIN", "-10", "", "", "T"),
        (_STATION, "20240102", "TMIN", "-20", "", "I", "T"),
        (_STATION, "20240103", "TMIN", "-30", "", "X", "T"),
        (_STATION, "20240104", "TMIN", "-40", "P", "", "T"),
        (_STATION, "20240105", "TMIN", "-50", "", "", "S"),
    ]
    serve(
        monkeypatch,
        ghcn_api,
        {
            "ghcnd-stations": b"USS0054K01S  59.0800 -154.2800   42.7 AK MCNEIL RIVER SGS          \n",
            "ghcnd-inventory": b"USS0054K01S  59.0800 -154.2800 TMIN 2019 2026\n",
            f"by_station/{_STATION}": ghcnd_by_station(rows),
        },
    )
    begin_response()
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "temperature_air_min_2m")],
        start="2024-01-01",
        end="2024-01-05",
        settings=Settings(cache_disable=True),
        options=Options(**options),
    ).filter_by_station_id(_STATION)
    result = request.values().statistics("count", filter="value<0", max_missing=5, max_missing_run=5)
    (group,) = result.series_dicts()[0]["groups"]
    return group, [warning["code"] for warning in recorded_warnings()]


def test_a_value_with_a_qflag_is_counted_without_the_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """By default the value is returned, flagged."""
    group, _ = _groups(monkeypatch)
    assert (group["count"], group["searched"]) == (5, 5)


@pytest.mark.parametrize("options", [{"plausibility": {"source": "hard"}}, {"plausibility": "hard"}])
def test_a_value_with_a_qflag_counts_as_missing_where_the_source_check_is_hard(
    options: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The two readings with a `QFLAG` are missing, in all and in a row; the `MFLAG` and the source flag are not."""
    group, codes = _groups(monkeypatch, **options)
    assert (group["count"], group["searched"], group["expected"], group["missing_run"]) == (3, 3, 5, 2)
    assert "source-flags-unknown" not in codes


def test_a_dataset_without_a_verdict_of_its_source_is_said_to_leave_out_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DWD's `QN` is a level of quality control, no verdict, so the check `source` has nothing to read there."""
    serve_custom(monkeypatch, {"00001": {at(2024, 1, 1): -1.0}})
    options = Options(plausibility={"source": "hard"})
    begin_response()
    request = DwdObservationRequest(parameters=[DAILY], options=options).all()
    result = request.values().statistics("count")
    assert result.series_dicts()[0]["groups"][0]["count"] == 1
    (warned,) = [w["message"] for w in recorded_warnings() if w["code"] == "source-flags-unknown"]
    assert "daily/climate_summary of dwd/observation" in warned
    begin_response()
    DwdObservationRequest(parameters=[DAILY]).all().values().statistics("count")
    assert "source-flags-unknown" not in {w["code"] for w in recorded_warnings()}


def test_a_parameter_no_code_is_worded_for_is_named_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dataset with codes for some of its parameters names the others."""
    codes = SourceFlags(
        datasets=("daily/climate_summary",),
        codes=(SourceCode("9", "wrong"),),
        url="https://example.invalid",
        quote="9 wrong",
        parameters=("temperature_air_max_2m",),
    )
    monkeypatch.setitem(source_flags.SOURCE_FLAGS, "dwd/observation", (codes,))
    serve_custom(monkeypatch, {"00001": {at(2024, 1, 1): -1.0}})
    begin_response()
    request = DwdObservationRequest(
        parameters=[DAILY, "daily/climate_summary/temperature_air_max_2m"],
        options=Options(plausibility={"source": "hard"}),
    ).all()
    request.values().statistics("count")
    (warned,) = [w["message"] for w in recorded_warnings() if w["code"] == "source-flags-unknown"]
    assert "daily/climate_summary/temperature_air_mean_2m of" in warned
