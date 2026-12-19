# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A result carries its warnings, and `to_dict(with_metadata=True)` has the `metadata` block of the REST API (GH-4895).

A caller of the library could not tell that `values().all()` had left rows out, and the `metadata` of `to_dict` was a
smaller thing than the block of the same name that REST writes. Held here: the warnings a request says are the
`warnings` of its result, the library records for the length of a call and keeps no state between two, and the block a
result writes is the one the REST API writes for the same request.

Served as `test_surface_parity.py` serves it: a small DWD network whose index and files are stubs.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Any

import pytest

from tests.ui.test_surface_parity import (  # noqa: F401
    PARAMETER,
    _no_ambient_settings,
    _request,
    _rest,
    _serve_dwd,
)
from wetterdienst.exceptions import ExportRefusedError
from wetterdienst.model.result import HistoryResult, StationsResult, ValuesResult
from wetterdienst.util import response_warnings
from wetterdienst.util.response_warnings import begin_response, count_response_warning, recorded_warnings

WINDOW = {"start": "2020-05-01", "end": "2020-05-03"}
UNKNOWN = "unknown-station"


@pytest.fixture(autouse=True)
def _no_response_begun() -> None:
    """Start each test outside a response, as the library is used: an earlier test's `begin_response` is forgotten."""
    response_warnings._RECORDED.set(None)  # noqa: SLF001
    response_warnings._COUNTED.set(None)  # noqa: SLF001


class _Block(dict):
    """A block without the time it was made at, which no two requests share, that tells which member differs."""

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, dict):
            return NotImplemented
        differing = sorted(key for key in {*self, *other} if self.get(key) != other.get(key))
        assert not differing, f"the members {differing} of the blocks differ"
        return True

    __hash__ = None  # ty: ignore[invalid-assignment]


def _without_time(block: dict[str, Any]) -> _Block:
    return _Block({**block, "retrieved_at": ""})


def _codes(warnings: list[dict[str, Any]]) -> list[str]:
    return [warning["code"] for warning in warnings]


# --- the warnings ------------------------------------------------------------------------------------------------


def test_the_stations_of_an_unknown_id_say_so_in_their_warnings() -> None:
    """`unknown-station` is what a REST answer says of an id no station has: the result says it too."""
    stations = _request().filter_by_station_id(["00001", "99999"])

    assert [warning["code"] for warning in stations.warnings] == [UNKNOWN]
    assert "99999" in stations.warnings[0]["message"]


def test_the_values_of_a_result_say_what_their_stations_said() -> None:
    """The warnings of a walk begin with those of the stations it reads, as a response's record does."""
    values = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().all()

    assert isinstance(values, ValuesResult)
    assert _codes(values.warnings) == [UNKNOWN]


def test_a_request_that_says_nothing_has_no_warnings() -> None:
    """An empty list, not an absence: the field is there for every result."""
    stations = _request().filter_by_station_id("00001")

    assert stations.warnings == []
    assert _request(**WINDOW).filter_by_station_id("00001").values().all().warnings == []


def test_the_library_keeps_no_record_between_two_calls() -> None:
    """The record is for the length of a call: nothing is kept outside one, and a result leaves none to the next."""
    first = _request().filter_by_station_id("99999")
    assert recorded_warnings() == []
    second = _request().filter_by_station_id("00001")

    assert _codes(first.warnings) == [UNKNOWN]
    assert second.warnings == []
    assert recorded_warnings() == []


def test_a_response_that_has_begun_is_joined_and_not_reset() -> None:
    """Inside a REST request or a command (`begin_response`) a call adds to the record of the response."""
    begin_response()
    stations = _request().filter_by_station_id("99999")

    assert _codes(recorded_warnings()) == [UNKNOWN]
    assert _codes(stations.warnings) == [UNKNOWN]


def test_two_results_of_one_response_each_carry_only_their_own_warnings() -> None:
    """After one `begin_response` a later result never repeats an earlier one's warnings; the response has them all."""
    begin_response()
    first = _request().filter_by_station_id("99999")
    second = _request().filter_by_station_id("00001")
    third = _request().filter_by_station_id("99998")

    assert _codes(first.warnings) == [UNKNOWN]
    assert second.warnings == []
    assert _codes(third.warnings) == [UNKNOWN]
    assert "99998" in third.warnings[0]["message"]
    assert "99999" not in third.warnings[0]["message"]
    assert _codes(recorded_warnings()) == [UNKNOWN, UNKNOWN]


def test_a_warning_the_response_has_told_before_is_told_again_by_the_call_that_tells_it() -> None:
    """The response has each warning once; a result carries what its own call told, repeated or not."""
    begin_response()
    first = _request().filter_by_station_id("99999")
    again = _request().filter_by_station_id("99999")

    assert _codes(first.warnings) == _codes(again.warnings) == [UNKNOWN]
    assert _codes(recorded_warnings()) == [UNKNOWN]


def test_a_seed_is_not_told_twice_by_a_call_that_tells_it_again() -> None:
    """The warnings of the stations come first in the values, and a call that says one of them again adds none."""
    stations = _request(**WINDOW).filter_by_station_id(["00001", "99999"])
    begin_response()
    values = stations.values().all()

    assert _codes(values.warnings) == [UNKNOWN]
    assert _codes(stations.values().all().warnings) == [UNKNOWN]


def test_the_values_of_a_response_carry_the_stations_and_their_own_walk_only() -> None:
    """The warnings of values are those of the stations they were read for and of their walk, not of an earlier call."""
    begin_response()
    _request().filter_by_station_id("99998")
    values = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().all()

    assert _codes(values.warnings) == [UNKNOWN]
    assert "99999" in values.warnings[0]["message"]
    assert "99998" not in values.warnings[0]["message"]


def test_a_count_is_told_in_the_message_of_the_call_that_made_it() -> None:
    """A counted warning's message is built for one call (`gaps-allowed`): a later call does not get the first's."""
    begin_response()
    with response_warnings.recording() as first:
        count_response_warning("gaps-allowed", 3, "{count} groups, max_missing 1")
    with response_warnings.recording() as second:
        count_response_warning("gaps-allowed", 2, "{count} groups, max_missing 5")

    assert [w["message"] for w in first.warnings()] == ["3 groups, max_missing 1"]
    assert [w["message"] for w in second.warnings()] == ["2 groups, max_missing 5"]
    assert [w["message"] for w in recorded_warnings()] == ["5 groups, max_missing 1"]


def test_a_count_of_a_response_is_split_between_the_calls_that_added_to_it() -> None:
    """A counted warning tells, in a result, the part its call added; the response has the sum."""
    begin_response()
    count_response_warning("missing-value-marker", 3, "{count} markers{where}", station="00001")
    with response_warnings.recording() as call:
        count_response_warning("missing-value-marker", 2, "{count} markers{where}", station="00002")
        count_response_warning("calm-wind-direction", 4, "{count} calms{where}", station="00002")
        told = call.warnings()

    assert [(w["code"], w["message"]) for w in told] == [
        ("missing-value-marker", "2 markers, at 00002 (2)"),
        ("calm-wind-direction", "4 calms, at 00002 (4)"),
    ]
    assert [w["message"] for w in recorded_warnings()] == [
        "5 markers, at 00001 (3) and 00002 (2)",
        "4 calms, at 00002 (4)",
    ]


def test_warnings_are_no_part_of_what_a_result_holds() -> None:
    """Two results of the same stations are equal whatever was said while they were made."""
    said = _request().filter_by_station_id("00001")
    quiet = dataclasses.replace(said, warnings=[])
    loud = dataclasses.replace(said, warnings=[{"code": "file-skipped", "message": "x"}])

    assert quiet == loud == said


# --- the block ---------------------------------------------------------------------------------------------------


def test_the_stations_block_is_the_block_of_the_rest_answer() -> None:
    """The members, the values and the warnings of `metadata` are those a REST client reads for the same request."""
    ids = "00001,99999"
    rest = _rest("/api/stations", stations=ids, with_metadata="true").json()["metadata"]
    python = _request().filter_by_station_id(ids.split(",")).to_dict(with_metadata=True)["metadata"]

    assert _without_time(python) == _without_time(rest)
    assert _codes(python["warnings"]) == [UNKNOWN]


def test_the_values_block_is_the_block_of_the_rest_answer() -> None:
    """The block of `values` with its `request`, `counts`, `parameters` and `quality`, as REST writes it."""
    rest = _rest("/api/values", stations="00001,99999", timestamp="2020-05-01/2020-05-03", with_metadata="true").json()
    values = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().all()
    data = values.to_dict(with_metadata=True)

    assert list(data) == ["metadata", "values"]
    assert _without_time(data["metadata"]) == _without_time(rest["metadata"])
    assert {"parameters", "quality"} <= set(data["metadata"])
    assert data["values"] == rest["values"]


def test_the_block_of_a_geojson_is_the_block_of_the_rest_answer() -> None:
    """`to_ogc_feature_collection(with_metadata=True)` carries the same block, between its type and its features."""
    rest = _rest("/api/stations", stations="00001", format="geojson", with_metadata="true").json()["metadata"]
    python = _request().filter_by_station_id("00001").to_ogc_feature_collection(with_metadata=True)

    assert list(python) == ["type", "metadata", "features"]
    assert _without_time(python["metadata"]) == _without_time(rest)


def test_the_block_of_an_estimate_is_the_block_of_the_rest_answer() -> None:
    """`summarize` and `interpolate` have the `request.elevation` and the derived `processing_note` of their block."""
    rest = _rest("/api/summarize", station="00001", timestamp="2020-05-01/2020-05-03", with_metadata="true").json()
    summary = _request(**WINDOW).summarize_by_station_id("00001")
    block = summary.to_dict(with_metadata=True)["metadata"]

    assert _without_time(block) == _without_time(rest["metadata"])
    assert "calculated" in block["processing_note"]


def test_the_block_of_a_statistics_result_is_the_block_of_the_rest_answer() -> None:
    """`statistics` is asked for a count of the readings of May, and its block has `search` and the warnings."""
    rest = _rest(
        "/api/statistics", stations="00001,99999", timestamp="2020-05-01/2020-05-03", aggregate="count", by="month"
    ).json()
    result = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().statistics("count", by="month")
    data = result.to_dict(with_metadata=True)

    assert list(data) == ["metadata", "series"]
    assert _without_time(data["metadata"]) == _without_time(rest["metadata"])
    assert data["series"] == rest["series"]
    assert _codes(result.warnings) == _codes(rest["metadata"]["warnings"])


def test_the_block_of_a_history_is_that_of_its_stations_with_the_histories_as_rows() -> None:
    """A history has the block of REST: that of its stations, with the histories counted as its rows."""
    from wetterdienst.model.history import History  # noqa: PLC0415

    history = History.model_validate(
        {
            "station_id": "00001",
            "resolution": "daily",
            "dataset": "climate_summary",
            "name": {"station": [], "operator": []},
        }
    )
    stations = _request().filter_by_station_id("00001")
    result = HistoryResult(stations=stations, history=history)
    block = result.to_dict(with_metadata=True)["metadata"]

    assert block["counts"] == {"stations": 1, "rows": 1}
    assert block["request"]["provider"] == "dwd"
    assert "parameters" in block


def test_a_result_of_an_unnamed_request_has_no_block_to_write() -> None:
    """A request the registry does not name has no provider and network to put in the block: that is refused."""
    stations = _request().filter_by_station_id("00001")

    class Mine:
        metadata = stations.request.metadata

    mine = StationsResult(
        request=Mine(),  # ty: ignore[invalid-argument-type]
        df=stations.df,
        _df_all=stations.df,
        _stations_filter=stations._stations_filter,  # noqa: SLF001
    )
    assert mine.to_dict() == stations.to_dict()
    with pytest.raises(ExportRefusedError, match="has no provider to describe"):
        mine.to_dict(with_metadata=True)


def test_the_block_says_the_warnings_of_the_response_when_one_is_going_on() -> None:
    """Inside a response the block has its whole record, which is longer than what the result held when it was made."""
    begin_response()
    stations = _request().filter_by_station_id("00001")
    response_warnings.record_response_warning("file-skipped", "a file was let go")

    block = stations.to_dict(with_metadata=True)["metadata"]

    assert stations.warnings == []
    assert _codes(block["warnings"]) == ["file-skipped"]


# --- the paths a review found (GH-4895) ---------------------------------------------------------------------------


def test_a_statistics_of_a_result_you_hold_tells_its_warnings_too() -> None:
    """`ValuesResult.statistics` records as `values().statistics` does: the stations' warnings are in the answer."""
    held = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().all()
    from_result = held.statistics("count", by="month")
    from_reader = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().statistics("count", by="month")

    assert _codes(from_result.warnings) == _codes(from_reader.warnings)
    assert UNKNOWN in _codes(from_result.warnings)


def test_the_rows_a_held_result_selects_carry_the_warnings_of_the_selection() -> None:
    """`selected_rows` records what the choice says (`rows-capped`) and keeps what was said before."""
    held = _request(**WINDOW).filter_by_station_id(["00001", "99999"]).values().all()
    chosen = held.selected_rows(max_rows=1)

    assert _codes(chosen.warnings) == [UNKNOWN, "rows-capped"]
    assert _codes(held.warnings) == [UNKNOWN]
    assert recorded_warnings() == []


def test_a_text_of_its_own_leaves_no_record_for_the_next_call() -> None:
    """`get_issues_compact` and `get_glossary_compact` begin a response of their own, which ends with the call."""
    from wetterdienst.ui.core import get_glossary_compact  # noqa: PLC0415

    get_glossary_compact(parameter="temperature_air_mean_2m", limit=1)
    first = _request().filter_by_station_id("99999")
    second = _request().filter_by_station_id("00001")

    assert _codes(first.warnings) == [UNKNOWN]
    assert second.warnings == []


def test_a_failure_in_a_stream_has_the_code_of_its_problem() -> None:
    """The line that ends a stream is the problem the same error would have been before it began, `code` included."""
    from wetterdienst.exceptions import StationNotFoundError  # noqa: PLC0415
    from wetterdienst.ui import restapi  # noqa: PLC0415

    fail = restapi._stream_failure(object(), "stream values")  # noqa: SLF001
    body = fail(StationNotFoundError("Station 99999 does not exist"))

    assert body["code"] == "station-not-found"
    assert body["status"] == 404


def test_a_history_collected_in_a_call_tells_what_the_walk_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """A warning raised while the histories are read is in the block of `TimeseriesHistory.to_dict`, as in REST."""
    from wetterdienst.util.response_warnings import warn_response  # noqa: PLC0415

    def collect(self: object, station_id: str, datasets: object) -> Any:  # noqa: ANN401, ARG001
        warn_response(logging.getLogger(__name__), "file-skipped", "a file was let go")
        return iter(())

    stations = _request().filter_by_station_id("00001")
    history = stations.history()
    monkeypatch.setattr(type(history), "_collect_station_history", collect)

    block = history.to_dict(with_metadata=True)["metadata"]

    assert _codes(block["warnings"]) == ["file-skipped"]
    assert recorded_warnings() == []
