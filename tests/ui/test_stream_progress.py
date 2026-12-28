# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
# ruff: noqa: F811 (the fixtures imported from `test_work_stops_at_timeout` are arguments of the tests)
"""`with_progress` writes a line between the stations of an NDJSON answer of `values`, and nothing else (GH-5219).

Offline, with the stub provider of `test_work_stops_at_timeout`: the route, the walk and the stream are the real ones.
"""

from __future__ import annotations

import io
import json
import re
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from tests.ui.test_work_stops_at_timeout import STATIONS, SlowProvider, _params, slow, time_out_at  # noqa: F401
from wetterdienst.ui import restapi, streaming

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")


def _get(stations: list[str], **more: str) -> Any:  # noqa: ANN401
    with TestClient(restapi.app) as client:
        return client.get("/api/v1/values", params=_params(stations, format="ndjson", **more))


def _lines(content: bytes) -> list[dict]:
    return [json.loads(line) for line in content.splitlines()]


def _progress(done: int, total: int) -> dict:
    return {"progress": {"stations_done": done, "stations_total": total}}


def _timeless(content: bytes) -> bytes:
    """Take the one thing of an answer that differs between two requests, when it was retrieved."""
    return re.sub(rb'"retrieved_at":"[^"]*"', b'"retrieved_at":""', content)


def test_without_the_parameter_the_stream_is_as_it_was(slow: SlowProvider) -> None:
    """The lines are the head, the rows and the end, byte for byte, also where the parameter is given as false."""
    slow.outside_window(STATIONS[1])
    plain = _get(STATIONS[:3])
    false = _get(STATIONS[:3], with_progress="false")
    with_progress = _get(STATIONS[:3], with_progress="true")

    assert plain.status_code == 200
    assert _timeless(plain.content) == _timeless(false.content)
    head, *rows, end = plain.content.splitlines(keepends=True)
    assert head.startswith(b'{"metadata":')
    assert rows == [
        b'{"station_id":"%s","resolution":"daily","dataset":"climate_summary","parameter":"temperature_air_mean_2m",'
        b'"timestamp":"2000-01-02T00:00:00.000000+00:00","value":0.1,"quality_flags":null}\n' % station.encode()
        for station in (STATIONS[0], STATIONS[2])
    ]
    assert end.startswith(b'{"end":{"counts":{"stations":2,"rows":2},"warnings":[{"code":"station-without-rows",')
    # what progress adds are whole lines: without them the two answers are the same bytes
    kept = [line for line in with_progress.content.splitlines(keepends=True) if not line.startswith(b'{"progress":')]
    assert _timeless(b"".join(kept)) == _timeless(plain.content)


class _Terminal(io.StringIO):
    encoding = "utf-8"

    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize("with_progress", ["false", "true"])
def test_the_server_draws_no_bar_whatever_the_setting(
    slow: SlowProvider, monkeypatch: pytest.MonkeyPatch, with_progress: str
) -> None:
    """`WD_PROGRESS` is for scripts: the counted stream and the bar of the library are two things (GH-5212)."""
    slow.outside_window(STATIONS[1])
    answers = []
    for setting in ("false", "true"):
        monkeypatch.setenv("WD_PROGRESS", setting)
        terminal = _Terminal()
        monkeypatch.setattr(sys, "stderr", terminal)
        answers.append(_timeless(_get(STATIONS[:3], with_progress=with_progress).content))
        assert "station" not in terminal.getvalue()

    assert answers[0] == answers[1]
    assert (b'{"progress":' in answers[0]) is (with_progress == "true")


def test_a_line_before_the_first_station_and_after_each_one_with_rows_or_without(slow: SlowProvider) -> None:
    """An empty station in the middle moves the count on."""
    slow.outside_window(STATIONS[1])
    lines = _lines(_get(STATIONS[:3], with_progress="true").content)

    assert [line if "progress" in line else line.get("station_id", next(iter(line))) for line in lines] == [
        "metadata",
        _progress(0, 3),
        STATIONS[0],
        _progress(1, 3),
        _progress(2, 3),
        STATIONS[2],
        _progress(3, 3),
        "end",
    ]


def test_the_count_reaches_the_total_where_the_last_station_is_empty(slow: SlowProvider) -> None:
    """The last line of progress follows the last station, which sends nothing."""
    slow.outside_window(STATIONS[1])
    lines = _lines(_get(STATIONS[:2], with_progress="true").content)

    assert lines[-2] == _progress(2, 2)
    assert "end" in lines[-1]


@pytest.mark.usefixtures("slow")
def test_a_station_min_coverage_skips_is_counted() -> None:
    """A skipped station sends no row and is done all the same."""
    lines = _lines(_get(STATIONS[:2], with_progress="true", min_coverage="0.9").content)

    assert [line["progress"]["stations_done"] for line in lines if "progress" in line] == [0, 1, 2]
    assert [line for line in lines if "station_id" in line] == []


def test_a_rank_counts_the_stations_that_gave_values(slow: SlowProvider) -> None:
    """A rank walk replaces an empty station, so the count is of the stations that gave values, of the rank."""
    slow.outside_window(STATIONS[0])
    with TestClient(restapi.app) as client:
        params = _params([], format="ndjson", with_progress="true", latitude="50", longitude="8", rank="2")
        del params["stations"]
        lines = _lines(client.get("/api/v1/values", params=params).content)

    assert [line["progress"] for line in lines if "progress" in line] == [
        {"stations_done": done, "stations_total": 2} for done in (0, 0, 1, 2)
    ]


def test_a_failure_on_the_first_station_is_the_error_line(slow: SlowProvider) -> None:
    """The response has begun before the station is read, where without progress lines it is a status."""
    slow.fail(STATIONS[0])

    assert _get(STATIONS[:2]).status_code == 500
    answer = _get(STATIONS[:2], with_progress="true")
    assert answer.status_code == 200
    lines = _lines(answer.content)
    assert lines[1] == _progress(0, 2)
    assert lines[-1]["error"]["status"] == 500
    assert len(lines) == 3


def test_the_first_station_is_held_to_the_timeout_after_the_response_began(
    slow: SlowProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A first station over the timeout ends the answer with the error line of a 504."""
    time_out_at(slow, monkeypatch, STATIONS[0], module=streaming)
    answer = _get(STATIONS[:2], with_progress="true")

    assert answer.status_code == 200
    lines = _lines(answer.content)
    assert lines[1] == _progress(0, 2)
    assert lines[-1]["error"]["status"] == 504


@pytest.mark.parametrize(
    ("more", "told"),
    [
        ({"format": "json"}, "format=ndjson"),
        ({"format": "csv"}, "format=ndjson"),
        ({"sort": "value"}, "sort"),
        ({"first": "1"}, "first"),
    ],
)
def test_progress_is_refused_where_there_is_nothing_to_count(slow: SlowProvider, more: dict, told: str) -> None:
    """A format without lines and an answer read whole first are refused."""
    with TestClient(restapi.app) as client:
        params = _params(STATIONS[:2], **{"format": "ndjson", "with_progress": "true", **more})
        answer = client.get("/api/v1/values", params=params)

    assert answer.status_code == 422
    assert told in str(answer.json())
    assert slow.snapshot() == []
