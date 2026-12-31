# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The check the live tests of FMI's values are skipped by (GH-5423). No network."""

from __future__ import annotations

from io import BytesIO

import polars as pl
import pytest

from tests.provider.fmi import empty_answer
from wetterdienst.provider.fmi.observation import api
from wetterdienst.util.network import File

URL = (
    "https://opendata.fmi.fi/wfs?storedquery_id=fmi%3A%3Aobservations%3A%3Aweather%3A%3Asimple&fmisid=100971"
    "&starttime=2024-01-01T00%3A00%3A00Z&endtime=2024-01-02T00%3A00%3A00Z"
)
COLLECTION = (
    b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberReturned="%d">%s</wfs:FeatureCollection>'
)
EMPTY = COLLECTION % (0, b"")
DATA = COLLECTION % (1, b"<wfs:member/>")
ERROR = b'<ExceptionReport xmlns="http://www.opengis.net/ows/1.1"><Exception/></ExceptionReport>'


def _file(body: bytes | Exception, status: int = 200) -> File:
    return File(url=URL, content=BytesIO(body) if isinstance(body, bytes) else body, status=status)


def _serve(monkeypatch: pytest.MonkeyPatch, answer: File) -> list[str]:
    asked: list[str] = []

    def download(*, url: str, **_: object) -> File:
        asked.append(url)
        return answer

    monkeypatch.setattr(empty_answer, "download_file", download)
    return asked


def _check(first: File) -> None:
    empty_answer.skip_if_fmi_answers_empty(pl.DataFrame(), [first])


def test_empty_for_both_periods_skips(monkeypatch: pytest.MonkeyPatch) -> None:
    """The other period is the same days a year earlier."""
    asked = _serve(monkeypatch, _file(EMPTY))
    with pytest.raises(pytest.skip.Exception, match="GH-5423"):
        _check(_file(EMPTY))
    assert asked == [URL.replace("starttime=2024", "starttime=2023").replace("endtime=2024", "endtime=2023")]


@pytest.mark.parametrize(
    "other",
    [_file(DATA), _file(ERROR), _file(b"<html/>"), _file(ConnectionError(), 500), _file(FileNotFoundError(), 400)],
    ids=["data", "error body", "page", "http error", "refused"],
)
def test_no_list_without_observations_for_the_other_period_fails(monkeypatch: pytest.MonkeyPatch, other: File) -> None:
    """Readings, an error or a failed request: the test is not skipped."""
    _serve(monkeypatch, other)
    with pytest.raises(pytest.fail.Exception):
        _check(_file(EMPTY))


@pytest.mark.parametrize(
    "first",
    [_file(DATA), _file(ERROR), _file(FileNotFoundError(), 400)],
    ids=["readings not read", "error body", "refused"],
)
def test_no_list_without_observations_at_first_fails(monkeypatch: pytest.MonkeyPatch, first: File) -> None:
    """Then FMI is not asked again."""
    asked = _serve(monkeypatch, _file(EMPTY))
    with pytest.raises(pytest.fail.Exception):
        _check(first)
    assert asked == []


def test_values_are_left_to_the_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """A frame with rows, right or wrong, is for the test's own assertions."""
    asked = _serve(monkeypatch, _file(EMPTY))
    empty_answer.skip_if_fmi_answers_empty(pl.DataFrame({"value": [1.0]}), [])
    assert asked == []


def test_the_answers_for_observations_are_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The station list is none of them."""
    monkeypatch.setattr(api, "download_file", lambda **_: _file(EMPTY))
    answers = empty_answer.record_answers(monkeypatch)
    api.download_file(url=URL)
    api.download_file(url="https://opendata.fmi.fi/wfs?storedquery_id=fmi%3A%3Aef%3A%3Astations")
    assert len(answers) == 1
