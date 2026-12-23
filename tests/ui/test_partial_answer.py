# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A request that runs out of time answers with the stations it read and names the stations left (GH-4676).

A `values` or `statistics` request that held its whole answer in one body was a 504 when the server's timeout came
first. It is now a 200 with the stations read and the warning `timeout-partial`, which says how many of how many and
names the exact `stations=` that asks for the rest, where the walk found the time (a margin before the timeout, 6 of
60 seconds) over between two stations and had read one. A request that read none stays the 504.

Offline, and no test waits for the time: the stations of a stub DWD observation are read in order (`Walk` of
`test_row_options_timeout.py`) and each one's collection makes a fake clock move, which `util.cancellation.now` reads in
place of the real one. The server's timeout is 60 seconds, so the walk is due to stop at 54 seconds of that clock.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import polars as pl
import pytest
from fastapi.testclient import TestClient

from tests.ui.test_mcp_budget import _client_sees
from tests.ui.test_operations import _async_client, _no_ambient_settings  # noqa: F401
from tests.ui.test_row_options_timeout import PARAMETERS, STATIONS, Walk, _params
from wetterdienst.model.partial_answer import HEADER_LIMIT, MAX_NAMED, header_note, partial_message, replaced_selection
from wetterdienst.model.result import StationsFilter
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.util import cancellation
from wetterdienst.util.cancellation import Cancellation, answer_margin, cancellable, partial_answers
from wetterdienst.util.response_warnings import (
    SkipCause,
    begin_response,
    note_open_window,
    note_skipped_download,
    note_source_fallback,
    recorded_warnings,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: the real clock of the deadline, which every test of `ui` has stopped (`tests/ui/conftest.py`)
_REAL_NOW = cancellation.now


@pytest.fixture
def walk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Walk]:
    """Give the stub provider, and let every held station go at the end so that no thread outlives the test."""
    provider = Walk(monkeypatch, tmp_path)
    try:
        yield provider
    finally:
        provider.release()


#: the stations of the requests: the first eight of the stub's twelve
ASKED = STATIONS[:8]


class Clock:
    """The clock of the deadline: it moves when a station is read, by `step` seconds, and at no other time."""

    def __init__(self, step: float) -> None:
        """Start at 0, moving `step` seconds for each station read."""
        self.seconds = 0.0
        self.step = step

    def __call__(self) -> float:
        """Give the time, as `util.cancellation.now` does."""
        return self.seconds

    def pace(self, _station: str) -> None:
        """Let the time of one station pass."""
        self.seconds += self.step


def _slow(walk: Walk, monkeypatch: pytest.MonkeyPatch, step: float, *, timeout: str = "60") -> Clock:
    """Make each station read take `step` seconds of a clock the deadline reads, under a server timeout of `timeout`."""
    clock = Clock(step)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = clock.pace
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", timeout)
    return clock


def _rest() -> TestClient:
    return TestClient(restapi.app, raise_server_exceptions=False)


def _tool() -> TestClient:
    return TestClient(_mark_tool_requests(restapi.app), raise_server_exceptions=False)


def _partial_of(answer: dict[str, Any]) -> dict[str, Any]:
    found = [w for w in answer["metadata"]["warnings"] if w["code"] == "timeout-partial"]
    assert len(found) == 1, answer["metadata"]["warnings"]
    return found[0]


def _ids_of(answer: dict[str, Any]) -> list[str]:
    return sorted({row["station_id"] for row in answer["values"]})


# 20 seconds a station and 54 of 60 to read in: three stations are read, the fourth is not begun
THREE = ASKED[:3]
LEFT = ASKED[3:]


def test_a_request_that_runs_out_of_time_answers_with_the_stations_it_read(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 200 with three of eight stations and the warning that names the five left, as the `stations=` to ask next."""
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/values", params=_params(ASKED))

    assert response.status_code == 200, response.text
    answer = response.json()
    assert _ids_of(answer) == THREE
    assert walk.snapshot() == THREE
    warning = _partial_of(answer)
    assert f"stations={','.join(LEFT)}" in warning["message"]
    assert "3 of 8 stations" in warning["message"]
    assert "5 stations were not read" in warning["message"]
    assert "60 seconds" in warning["message"]
    # the stations the warning names are exactly those left, in the order of the request
    assert warning["stations"] == LEFT
    assert answer["metadata"]["counts"]["stations"] == 3
    # nothing about the stations not read is said as if they were read and empty
    assert [w["code"] for w in answer["metadata"]["warnings"]] == ["timeout-partial"]
    assert response.headers["x-wetterdienst-warnings"] == "timeout-partial"
    assert unquote(response.headers["x-wetterdienst-timeout-partial"]) == warning["message"]


def test_the_stations_to_ask_next_are_the_answer_to_the_rest(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking for the `stations=` of the warning gives the stations the first answer did not, which are the whole."""
    _slow(walk, monkeypatch, 20)
    client = _rest()
    first = client.get("/api/v1/values", params=_params(ASKED)).json()
    ask = _partial_of(first)["message"].split("stations=")[1].split(".")[0]
    assert ask == ",".join(LEFT)

    # the clock starts again: three of the five, and the warning of that names the last two
    _slow(walk, monkeypatch, 20)
    second = client.get("/api/v1/values", params=_params(ask.split(","))).json()

    assert _ids_of(second) == LEFT[:3]
    assert _partial_of(second)["stations"] == LEFT[3:]
    assert set(_ids_of(first)) | set(_ids_of(second)) | set(_partial_of(second)["stations"]) == set(ASKED)


def test_a_request_in_time_is_whole_and_says_nothing(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the time is not over at the last station, the answer is the one it was and has no such warning."""
    _slow(walk, monkeypatch, 5)

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _ids_of(answer) == ASKED
    assert answer["metadata"]["warnings"] == []


def test_compact_carries_the_warning_with_the_stations_to_ask(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The compact text has the warning as a line of its header, with the whole `stations=` in it."""
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/values", params={**_params(ASKED), "format": "compact"})

    assert response.status_code == 200, response.text
    lines = [line for line in response.text.splitlines() if line.startswith("# warning timeout-partial: ")]
    assert len(lines) == 1
    assert f"stations={','.join(LEFT)}" in lines[0]
    # the stations are in the message: the compact writer does not say them again
    assert "[stations" not in lines[0]
    assert "00004" not in response.text.split("## values", 1)[1].split("\n\n", 1)[0].replace(lines[0], "")


@pytest.mark.parametrize("choice", [{}, {"sort": "-value", "first": "1"}])
def test_a_csv_of_a_whole_read_carries_the_warning_in_a_header(
    walk: Walk, monkeypatch: pytest.MonkeyPatch, choice: dict[str, str]
) -> None:
    """A CSV that is answered after the last station is read (rows chosen) has the note in a header; a stream has none.

    A csv without `sort` or `first` is a stream, which sends what it has read as it reads and holds the timeout
    between its chunks: it is not cut short, so the stations are all read and no deadline is told.
    """
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/values", params={**_params(ASKED, **choice), "format": "csv"})

    assert response.status_code == 200, response.text
    if not choice:
        assert walk.snapshot() == ASKED
        assert "x-wetterdienst-timeout-partial" not in response.headers
        return
    assert walk.snapshot() == THREE
    header = unquote(response.headers["x-wetterdienst-timeout-partial"])
    assert f"stations={','.join(LEFT)}" in header
    assert response.headers["x-wetterdienst-warnings"] == "timeout-partial"
    # the stations of the rows are of the stations read
    assert {line.split(",")[0] for line in response.text.splitlines()[1:]} <= set(THREE)


def test_the_tool_answers_in_part_by_default(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """A tool's `values`, which is compact unless a `format` is given, has the warning in its header lines."""
    _slow(walk, monkeypatch, 20)

    result = _client_sees(
        "values",
        {
            "provider": "dwd",
            "network": "observation",
            "parameters": PARAMETERS,
            "stations": ",".join(ASKED),
            "timestamp": "2000-01-01/2000-01-10",
        },
    )

    assert not result.is_error, result.content
    text = result.structured_content["result"]
    warning = next(line for line in text.splitlines() if line.startswith("# warning timeout-partial: "))
    assert f"stations={','.join(LEFT)}" in warning
    assert walk.snapshot() == THREE


@pytest.mark.parametrize("fmt", ["csv", "ndjson"])
def test_the_tool_says_it_in_the_sentence_of_a_format_with_no_block(
    walk: Walk, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """A CSV or NDJSON of a tool has no block: the note is in the sentence that comes before the body."""
    _slow(walk, monkeypatch, 20)

    result = _client_sees(
        "values",
        {
            "provider": "dwd",
            "network": "observation",
            "parameters": PARAMETERS,
            "stations": ",".join(ASKED),
            "timestamp": "2000-01-01/2000-01-10",
            "format": fmt,
        },
    )

    sentence = result.structured_content["result"]
    assert "Warnings: timeout-partial." in sentence
    assert f" Partial: The request ran out of time" in sentence  # noqa: F541
    assert f"stations={','.join(LEFT)}" in sentence


def test_sort_and_first_choose_among_the_stations_read(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The highest value over the stations is the highest of those read, and the warning says a better may be left.

    One station is read (it takes the whole of the time). Its highest value is 0.4 and the stations left hold 0.6, so
    that the row that comes back is the best of the one read and not of the request, as the warning says.
    """
    _slow(walk, monkeypatch, 100)

    response = _rest().get("/api/v1/values", params=_params(ASKED, sort="-value", first="1", by="year"))

    assert response.status_code == 200, response.text
    answer = response.json()
    assert [row["station_id"] for row in answer["values"]] == [ASKED[0]]
    assert [row["value"] for row in answer["values"]] == [pytest.approx(0.4)]
    warning = _partial_of(answer)
    assert "are the best of the stations read: a station not read may hold a better one" in warning["message"]
    assert f"stations={','.join(ASKED[1:])}" in warning["message"]
    assert answer["metadata"]["search"]["totals"]["stations_read"] == 1


def _statistics_params(**more: str) -> dict[str, str]:
    return {
        "provider": "dwd",
        "network": "observation",
        "parameters": PARAMETERS,
        "stations": ",".join(ASKED),
        "timestamp": "2000-01-01/2000-01-10",
        "aggregate": "max",
        "by": "year",
        **more,
    }


def test_statistics_answer_in_part_too(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The groups of `statistics` are those of the stations read; a station's own groups need no ranking warning."""
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/statistics", params=_statistics_params())

    assert response.status_code == 200, response.text
    answer = response.json()
    warning = _partial_of(answer)
    assert f"stations={','.join(LEFT)}" in warning["message"]
    assert "ranking" not in warning["message"]
    assert warning["stations"] == LEFT
    assert {series["station_id"] for series in answer["series"]} == set(THREE)
    assert "x-wetterdienst-timeout-partial" in response.headers


def test_a_ranking_of_statistics_across_stations_is_said_to_be_of_the_stations_read(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`per=none` ranks over the stations: the warning says a station not read may hold a group that ranks higher."""
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/statistics", params=_statistics_params(per="none", sort="-max", first="2"))

    assert response.status_code == 200, response.text
    message = _partial_of(response.json())["message"]
    assert "ranking of the groups across stations (`per=none`) is that of the stations read" in message
    assert "a station not read may hold a group that ranks higher" in message


def test_a_request_that_read_no_station_in_time_is_still_the_504(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The deadline passes in the first station: it is read to its end, or the timeout is the 504, as it was.

    The clock moves to a time far past the deadline as the first station begins and the station is held for longer than
    the timeout (the middleware's own timer is the event loop's), so it does not matter how fast the runner is.
    """
    clock = Clock(0)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = lambda _station: setattr(clock, "seconds", 1000.0)
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.3")
    walk.hold(ASKED[0])
    try:
        response = _rest().get("/api/v1/values", params=_params(ASKED))
        assert response.status_code == 504
        assert response.json()["type"] == "urn:wetterdienst:problem:request-timeout"
    finally:
        walk.release()


def test_the_deadline_before_the_first_station_reads_that_one_and_answers_with_it(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deadline that is over as the walk begins is not asked about until a station is read: one is, then it ends."""
    clock = Clock(0)
    monkeypatch.setattr(cancellation, "now", clock)
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "60")

    def late(_station: str) -> None:
        clock.seconds = 1000

    walk.pace = late

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _ids_of(answer) == ASKED[:1]
    assert _partial_of(answer)["stations"] == ASKED[1:]


def test_a_server_with_no_timeout_answers_whole(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """`WD_RESTAPI_TIMEOUT=0` holds a request to no time: it has no deadline, however long the stations take."""
    _slow(walk, monkeypatch, 1000, timeout="0")

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _ids_of(answer) == ASKED
    assert answer["metadata"]["warnings"] == []


def test_the_library_has_no_deadline(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """Python reads every station however long they take: no `Cancellation`, no opt-in, no warning."""
    clock = Clock(1000)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = clock.pace
    begin_response()

    request = DwdObservationRequest(parameters=PARAMETERS, start="2000-01-01", end="2000-01-10")
    values = request.filter_by_station_id(ASKED).values().all()

    assert values.df["station_id"].unique().sort().to_list() == ASKED
    assert recorded_warnings() == []


def test_a_request_that_did_not_opt_in_reads_every_station_too(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """A stream has the deadline and never asks it: the opt-in is the handler's."""
    clock = Clock(1000)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = clock.pace
    begin_response()
    deadline = Cancellation()
    deadline.answer_within(60)

    request = DwdObservationRequest(parameters=PARAMETERS, start="2000-01-01", end="2000-01-10")
    with cancellable(deadline):
        values = request.filter_by_station_id(ASKED).values().all()
    assert values.df["station_id"].unique().sort().to_list() == ASKED
    assert recorded_warnings() == []

    # and with it, the walk stops after the station that took the time, which the library tells in the same warning
    begin_response()
    with cancellable(deadline), partial_answers():
        values = request.filter_by_station_id(ASKED).values().all()
    assert values.df["station_id"].unique().sort().to_list() == ASKED[:1]
    assert [w["code"] for w in recorded_warnings()] == ["timeout-partial"]


def test_a_ranked_walk_names_no_more_stations_than_it_has_places_left(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Of the stations a `rank` reads, the warning names the ones that fill its places and no more."""
    clock = Clock(100)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = clock.pace
    begin_response()
    deadline = Cancellation()
    deadline.answer_within(60)

    request = DwdObservationRequest(parameters=PARAMETERS, start="2000-01-01", end="2000-01-10")
    with cancellable(deadline), partial_answers():
        request.filter_by_rank((50.0, 8.0), 4).values().all()

    (warning,) = recorded_warnings()
    assert warning["stations"] == STATIONS[1:4]


# --- the words ------------------------------------------------------------------------------------------------------


def test_the_margin_is_a_tenth_of_the_timeout_and_five_seconds_at_least_and_half_at_most() -> None:
    """60 seconds of timeout leave 6 for the answer, 20 leave 5, 8 leave 4, and none is more than half."""
    assert answer_margin(60) == pytest.approx(6)
    assert answer_margin(600) == pytest.approx(60)
    assert answer_margin(20) == pytest.approx(5)
    assert answer_margin(8) == pytest.approx(4)
    assert answer_margin(0.3) == pytest.approx(0.15)


def test_a_long_list_of_stations_is_named_as_far_as_a_request_may_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    """The next request names as many stations as the server allows one (100 by default) and says how many follow."""
    unread = [f"{index:05d}" for index in range(250)]

    message, named = partial_message(read=5, unread=unread, limit_seconds=60, chosen=False, ranked_groups=False)

    assert named == unread[:100]
    assert f"stations={','.join(unread[:100])} (the first 100 of them; 150 more follow them in the order" in message
    assert "5 of 255 stations" in message

    monkeypatch.setenv("WD_RESTAPI_MAX_STATIONS", "0")
    _, named = partial_message(read=5, unread=unread, limit_seconds=60, chosen=False, ranked_groups=False)
    assert named == unread[:MAX_NAMED]


def test_one_station_left_is_worded_in_the_singular() -> None:
    """`1 station was not read: ask for it next with stations=`."""
    message, named = partial_message(read=7, unread=["00007"], limit_seconds=2.5, chosen=False, ranked_groups=False)

    assert named == ["00007"]
    assert "7 of 8 stations" in message
    assert "1 station was not read: ask for it next with stations=00007." in message
    assert "2.5 seconds" in message


# --- what the stations read have to say stands ----------------------------------------------------------------------

#: 14 seconds a station: the walk reads four (the clock is at 56 when it asks again, the deadline at 54)
FOUR = ASKED[:4]


def _codes(answer: dict[str, Any]) -> list[str]:
    return [w["code"] for w in answer["metadata"]["warnings"]]


def _warning(answer: dict[str, Any], code: str) -> dict[str, Any]:
    found = [w for w in answer["metadata"]["warnings"] if w["code"] == code]
    assert len(found) == 1, answer["metadata"]["warnings"]
    return found[0]


def _at_station(clock: Clock, station: str, then: Callable[[], None]) -> Callable[[str], None]:
    """Make the time of a station pass and, at `station`, do `then` inside its collection."""

    def pace(read: str) -> None:
        clock.pace(read)
        if read == station:
            then()

    return pace


def test_a_file_the_provider_let_go_at_a_station_read_is_told(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """Station 3 of 8 lost a file, the deadline comes at the fifth: `file-skipped` names it, and it is not asked for."""
    clock = _slow(walk, monkeypatch, 14)
    walk.pace = _at_station(clock, ASKED[2], lambda: note_skipped_download(SkipCause.FAILED))

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert walk.snapshot() == FOUR
    assert _warning(answer, "file-skipped")["stations"] == [ASKED[2]]
    assert _warning(answer, "timeout-partial")["stations"] == ASKED[4:]
    assert ASKED[2] not in _warning(answer, "timeout-partial")["stations"]
    # the first warning is the one that the answer is in part
    assert _codes(answer)[0] == "timeout-partial"


def test_a_source_that_fell_back_at_a_station_read_is_told(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The mirror a station's file was read from is told, though the walk stopped before the last station."""
    clock = _slow(walk, monkeypatch, 14)
    walk.pace = _at_station(
        clock,
        ASKED[1],
        lambda: note_source_fallback(ASKED[1], SkipCause.FAILED, primary="NCEI", secondary="the AWS mirror"),
    )

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _warning(answer, "source-fallback")["stations"] == [ASKED[1]]
    assert _warning(answer, "timeout-partial")["stations"] == ASKED[4:]


def test_values_of_a_window_that_had_not_closed_at_a_station_read_are_told(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A value marked incomplete at a station read is told by `window-not-closed`, as for a walk read to its end."""
    clock = _slow(walk, monkeypatch, 14)
    closes = dt.datetime(2100, 1, 1, tzinfo=dt.UTC)
    walk.pace = _at_station(
        clock,
        ASKED[3],
        lambda: note_open_window(f"daily/climate_summary/{PARAMETERS.split('/')[-1]}", 1, closes, returned=True),
    )

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _warning(answer, "window-not-closed")["stations"] == [ASKED[3]]
    assert _warning(answer, "timeout-partial")["stations"] == ASKED[4:]


def test_a_named_station_that_begins_after_the_window_is_told_and_not_asked_for(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A station named by id whose list begins after the window is not read: `station-without-rows` says so."""
    _slow(walk, monkeypatch, 14)
    original = DwdObservationRequest._all  # noqa: SLF001
    late = ASKED[1]

    def with_a_late_station(self: DwdObservationRequest) -> pl.LazyFrame:
        return original(self).with_columns(
            pl.when(pl.col("station_id") == late)
            .then(pl.lit(dt.datetime(2020, 1, 1, tzinfo=dt.UTC), pl.Datetime("us", "UTC")))
            .otherwise(pl.col("start_timestamp"))
            .alias("start_timestamp")
        )

    monkeypatch.setattr(DwdObservationRequest, "_all", with_a_late_station)

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert late not in walk.snapshot()
    assert late in _warning(answer, "station-without-rows")["stations"]
    assert late not in _warning(answer, "timeout-partial")["stations"]


def test_a_named_station_read_with_no_rows_is_told_and_one_not_read_is_not(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A station read that returned nothing while others did is named by `station-without-rows`, none unread is."""
    _slow(walk, monkeypatch, 14)
    walk.empty.add(ASKED[1])

    answer = _rest().get("/api/v1/values", params=_params(ASKED)).json()

    assert _warning(answer, "station-without-rows")["stations"] == [ASKED[1]]
    assert _warning(answer, "timeout-partial")["stations"] == ASKED[4:]
    # no parameter is said to be without rows: the stations not read may hold it
    assert "parameter-without-rows" not in _codes(answer)


# --- the ask that follows the warning ----------------------------------------------------------------------------


def _ask_of(message: str) -> list[str]:
    match = re.search(r"stations=([0-9A-Za-z,]+)", message)
    assert match is not None, message
    return match.group(1).split(",")


def test_a_ranked_request_is_told_to_ask_in_place_of_its_selection_and_the_ask_is_accepted(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A point and a `rank` cannot be combined with `stations`: the warning says to drop them, and the ask is a 200."""
    _slow(walk, monkeypatch, 20)
    params = {
        "provider": "dwd",
        "network": "observation",
        "parameters": PARAMETERS,
        "timestamp": "2000-01-01/2000-01-10",
    }
    client = _rest()

    first = client.get("/api/v1/values", params={**params, "latitude": "50", "longitude": "8", "rank": "8"})

    assert first.status_code == 200, first.text
    message = _partial_of(first.json())["message"]
    assert "in place of `rank` with `latitude` and `longitude`" in message
    # no total that the walk does not know: it says what was asked for, how many were found and that fewer may fill
    assert "3 stations were read" in message
    assert "of 8 stations" not in message
    assert "The 8 nearest stations with values were asked for and 3 found" in message
    assert "may fill fewer than the 5 places left" in message
    ask = _ask_of(message)
    assert ask == ASKED[3:]

    _slow(walk, monkeypatch, 1)
    second = client.get("/api/v1/values", params={**params, "stations": ",".join(ask)})

    assert second.status_code == 200, second.text
    assert _ids_of(second.json()) == ask
    assert [w["code"] for w in second.json()["metadata"]["warnings"]] == []


def test_a_request_of_stations_is_not_told_to_replace_anything(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """`stations` is what the ask uses: nothing is dropped."""
    _slow(walk, monkeypatch, 20)

    message = _partial_of(_rest().get("/api/v1/values", params=_params(ASKED)).json())["message"]

    assert "in place of" not in message


@pytest.mark.parametrize(
    ("filter_", "named"),
    [
        (StationsFilter.BY_WMO_ID, "`wmo_id`"),
        (StationsFilter.BY_NAME, "`name` (and its `rank`)"),
        (StationsFilter.BY_BBOX, "`left`, `bottom`, `right` and `top`"),
        (StationsFilter.BY_DISTANCE, "`distance` with `latitude` and `longitude`"),
        (StationsFilter.ALL, "`all`"),
        (StationsFilter.BY_STATION_ID, None),
    ],
)
def test_every_selection_that_stations_cannot_be_combined_with_is_named(
    filter_: StationsFilter, named: str | None
) -> None:
    """Each way to select the stations has the words of the request for it, and `stations` has none."""
    assert replaced_selection(filter_) == named


# --- a station that outlasts the timeout --------------------------------------------------------------------------


def test_a_station_that_outlasts_the_timeout_is_the_504_with_no_partial_answer(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A station read, then one so slow that the timeout comes first: the 504, one response, and the walk ends.

    The second station begins past the deadline (the clock moves there as it begins) and is held for longer than the
    timeout, which the event loop's own timer ends. When the station is let go the walk finds its answer gone and ends,
    before it asks about the deadline, so no answer in part follows. On a slow runner the timeout can come before the
    second station begins, or the first; the walk then ends sooner.
    """
    clock = Clock(0)
    monkeypatch.setattr(cancellation, "now", clock)
    walk.pace = _at_station(clock, ASKED[1], lambda: setattr(clock, "seconds", 1000.0))
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0.5")
    walk.hold(ASKED[1])

    async def run() -> Any:  # noqa: ANN401
        async with _async_client() as client:
            response = await client.get("/api/v1/values", params=_params(ASKED))
            walk.release()
            await walk.until_ended()
            return response

    response = asyncio.run(run())

    assert response.status_code == 504
    assert response.json()["type"] == "urn:wetterdienst:problem:request-timeout"
    assert "timeout-partial" not in response.text
    assert walk.snapshot() in (ASKED[:0], ASKED[:1], ASKED[:2])
    assert walk.completed == 0


# --- the header ---------------------------------------------------------------------------------------------------


def test_a_long_note_is_cut_for_the_header_and_says_where_the_rest_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """The header holds at most 1,000 characters: the first stations, how many more, and where the warning is."""
    # a server with no limit on the stations of a request: the warning names up to 200
    monkeypatch.setenv("WD_RESTAPI_MAX_STATIONS", "0")
    unread = [f"{index:05d}" for index in range(200)]
    message, named = partial_message(
        read=5, unread=unread, limit_seconds=60, chosen=True, ranked_groups=False, replaces="`all`"
    )
    assert len(message) > HEADER_LIMIT

    note = header_note(message, named)

    assert len(note) <= HEADER_LIMIT
    assert note.startswith(message.split("stations=")[0] + "stations=00000,00001,")
    shown = note.split("stations=")[1].split(" and ")[0].split(",")
    assert shown == unread[: len(shown)]
    assert 10 < len(shown) < 200
    assert note.endswith(f" and {200 - len(shown)} more: see the answer's warning.")


def test_a_note_whose_stations_all_fit_the_header_says_where_the_rest_of_it_is() -> None:
    """With the default of 100 stations, they all fit: what is cut is the rest of the words."""
    unread = [f"{index:05d}" for index in range(250)]
    message, named = partial_message(
        read=5, unread=unread, limit_seconds=60, chosen=True, ranked_groups=False, replaces="`all`"
    )
    assert len(message) > HEADER_LIMIT

    note = header_note(message, named)

    assert len(note) <= HEADER_LIMIT
    assert f"stations={','.join(named)} (the rest of the note: see the answer's warning)." in note


def test_a_short_note_is_the_whole_message_in_the_header() -> None:
    """Where the message fits, the header is the message."""
    message, named = partial_message(read=3, unread=["00003"], limit_seconds=60, chosen=False, ranked_groups=False)

    assert header_note(message, named) == message


def test_the_header_of_a_long_ask_is_cut_over_rest(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The REST answer's header is no longer than the cap, with the warning of the body whole."""
    monkeypatch.setattr("wetterdienst.model.partial_answer.HEADER_LIMIT", 300)
    _slow(walk, monkeypatch, 20)

    response = _rest().get("/api/v1/values", params=_params(ASKED, sort="-value", first="1", by="year"))

    header = unquote(response.headers["x-wetterdienst-timeout-partial"])
    assert len(header) <= 300
    assert header.endswith("(the rest of the note: see the answer's warning).")
    warning = _partial_of(response.json())
    assert len(warning["message"]) > 300
    assert f"stations={','.join(LEFT)}" in warning["message"]


#: eleven characters, as NOAA's station ids are
def _many_stations(walk: Walk, monkeypatch: pytest.MonkeyPatch, count: int) -> list[str]:
    """Make the stub's station list `count` stations of eleven-character ids, and give the ids."""
    ids = [f"{index:011d}" for index in range(count)]
    original = DwdObservationRequest._all  # noqa: SLF001

    def many(self: DwdObservationRequest) -> pl.LazyFrame:
        template = original(self).collect().head(1)
        return pl.concat(
            [
                template.with_columns(pl.lit(station).alias("station_id"), pl.lit(station).alias("name"))
                for station in ids
            ]
        ).lazy()

    monkeypatch.setattr(DwdObservationRequest, "_all", many)
    # no limit on the stations of a request: the warning names up to 200, which are more than a header may hold
    monkeypatch.setenv("WD_RESTAPI_MAX_STATIONS", "0")
    # one second a station: 54 are read before the deadline of 54 seconds
    _slow(walk, monkeypatch, 1)
    return ids


def test_a_tools_csv_names_every_station_left_and_a_rest_csv_does_not_say_what_is_not_there(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tool is given the whole note, though 100 eleven-character ids are more than a header may hold over HTTP.

    The CSV of the REST API has no block to point to, so its cut header says to ask for JSON; the answer with a block
    says to see its warning.
    """
    ids = _many_stations(walk, monkeypatch, 160)
    left = ids[54:]
    assert len(left) == 106
    arguments = {
        "provider": "dwd",
        "network": "observation",
        "parameters": PARAMETERS,
        "stations": ",".join(ids),
        "timestamp": "2000-01-01/2000-01-10",
        "format": "csv",
    }

    tool = _client_sees("values", arguments)

    sentence = tool.structured_content["result"].split("\n\n", 1)[0]
    assert f"stations={','.join(left)}" in sentence
    assert "Partial: The request ran out of time" in sentence
    assert "see the answer's warning" not in sentence

    over_http = _rest().get("/api/v1/values", params={**_params(ids, sort="value", first="1"), "format": "csv"})

    header = unquote(over_http.headers["x-wetterdienst-timeout-partial"])
    assert len(header) < 1100
    assert "see the answer's warning" not in header
    assert header.endswith("ask for json, which has the whole warning.")
    shown = header.split("stations=")[1].split(" and ")[0].split(",")
    assert shown == left[: len(shown)]
    assert f" and {len(left) - len(shown)} more: " in header

    with_block = _rest().get("/api/v1/values", params={**_params(ids), "format": "json"})

    header = unquote(with_block.headers["x-wetterdienst-timeout-partial"])
    assert header.endswith("see the answer's warning.")
    assert _partial_of(with_block.json())["stations"] == left


def test_a_name_is_told_plainly_and_a_point_is_told_its_rank(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """`filter_by_name` sets a rank of its own: a name has no "nearest stations ... candidates" in its warning."""
    _slow(walk, monkeypatch, 20)
    params = {
        "provider": "dwd",
        "network": "observation",
        "parameters": PARAMETERS,
        "timestamp": "2000-01-01/2000-01-10",
        "name": "0000",
        "rank": "8",
    }

    response = _rest().get("/api/v1/values", params=params)

    assert response.status_code == 200, response.text
    message = _partial_of(response.json())["message"]
    assert "in place of `name` (and its `rank`)" in message
    assert "nearest" not in message
    assert "candidate" not in message
    assert "stations were read and it holds what they returned" in message


def test_the_clock_is_the_one_a_test_replaces() -> None:
    """The deadline reads `util.cancellation.now`, the monotonic clock unless replaced (as every test of `ui` does)."""
    assert abs(_REAL_NOW() - time.monotonic()) < 5
    assert cancellation.now() == 0.0
    clock = Cancellation()
    assert clock.limit is None
    assert not clock.answer_is_due()
