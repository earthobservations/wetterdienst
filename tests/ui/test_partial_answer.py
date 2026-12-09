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

from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from tests.ui.test_mcp_budget import _client_sees
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from tests.ui.test_row_options_timeout import PARAMETERS, STATIONS, Walk, _params
from wetterdienst.model.partial_answer import MAX_NAMED, partial_message
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.util import cancellation
from wetterdienst.util.cancellation import Cancellation, answer_margin, cancellable, partial_answers
from wetterdienst.util.response_warnings import begin_response, recorded_warnings

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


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


def test_statistics_answer_in_part_too(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The groups of `statistics` are those of the stations read, and the warning says a group may rank higher."""
    _slow(walk, monkeypatch, 20)

    response = _rest().get(
        "/api/v1/statistics",
        params={
            "provider": "dwd",
            "network": "observation",
            "parameters": PARAMETERS,
            "stations": ",".join(ASKED),
            "timestamp": "2000-01-01/2000-01-10",
            "aggregate": "max",
            "by": "year",
        },
    )

    assert response.status_code == 200, response.text
    answer = response.json()
    warning = _partial_of(answer)
    assert f"stations={','.join(LEFT)}" in warning["message"]
    assert "a station not read may hold a group that ranks higher" in warning["message"]
    assert warning["stations"] == LEFT
    stations = {series["station_id"] for series in answer["series"]}
    assert stations == set(THREE)
    assert "x-wetterdienst-timeout-partial" in response.headers


def test_a_request_that_read_no_station_in_time_is_still_the_504(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The deadline passes in the first station: it is read to its end, or the timeout is the 504, as it was."""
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


def test_the_clock_is_the_one_a_test_replaces() -> None:
    """The deadline reads `util.cancellation.now`, the monotonic clock unless replaced."""
    assert isinstance(cancellation.now(), float)
    clock = Cancellation()
    assert clock.limit is None
    assert not clock.answer_is_due()
