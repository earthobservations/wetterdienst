# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A time window at either end of the calendar is answered, for every reader that a stub stands in for (GH-5298)."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest

from tests.provider.value_stubs import STUBS
from wetterdienst.exceptions import ReversedTimeIntervalError
from wetterdienst.metadata.resolution import Resolution, count_readings
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.ui import limits
from wetterdienst.util.datetime import EARLIEST_BOUND, LATEST_BOUND

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tests.provider.value_stubs import ValueStub
    from wetterdienst.model.result import ValuesResult

_UTC = ZoneInfo("UTC")
_FIRST = dt.datetime(1, 1, 1, tzinfo=_UTC)
_LAST = dt.datetime(9999, 12, 31, 23, 59, 59, 999999, tzinfo=_UTC)


@pytest.mark.parametrize(
    ("bound", "read_as"),
    [
        (_FIRST, EARLIEST_BOUND),
        (_LAST, LATEST_BOUND),
        ("0001-01-01", EARLIEST_BOUND),
        ("9999-12-30", LATEST_BOUND),
        ("9999-12-31T23:59", LATEST_BOUND),
        # the step to UTC would leave the calendar
        ("0001-01-01T00:00+05:00", EARLIEST_BOUND),
        ("9999-12-31T23:00-05:00", LATEST_BOUND),
        (dt.datetime(2020, 1, 1, 12, tzinfo=_UTC), dt.datetime(2020, 1, 1, 12, tzinfo=_UTC)),
    ],
)
def test_a_bound_is_kept_within_the_calendar(bound: str | dt.datetime, read_as: dt.datetime) -> None:
    """What a reader adds to a bound or takes from it stays within the years a `datetime` holds."""
    assert TimeseriesRequest._convert_timestamps(bound, None) == (read_as, read_as)  # noqa: SLF001


@pytest.mark.parametrize(("start", "end"), [("9500", "9200"), ("0900", "0800"), ("9500-01-01", "2020")])
def test_a_window_beyond_an_end_of_the_calendar_that_ends_before_it_starts_is_refused(start: str, end: str) -> None:
    """Two bounds beyond the same end are one instant once kept within it, but were not in order."""
    with pytest.raises(ReversedTimeIntervalError):
        TimeseriesRequest._convert_timestamps(start, end)  # noqa: SLF001


@pytest.mark.parametrize(
    ("resolution", "count"),
    [(Resolution.ANNUAL, 0), (Resolution.MONTHLY, 0), (Resolution.DAILY, 1), (Resolution.HOURLY, 24)],
)
def test_the_readings_of_the_last_day_of_the_calendar_are_counted(resolution: Resolution, count: int) -> None:
    """No month or year follows the last one."""
    start = dt.datetime(9999, 12, 31, 0, 0, tzinfo=_UTC)
    assert count_readings(resolution, start, _LAST) == count


@pytest.mark.parametrize("bound", [_FIRST, _LAST], ids=["first", "last"])
@pytest.mark.parametrize("stub", STUBS, ids=[stub.provider for stub in STUBS])
def test_a_window_at_the_end_of_the_calendar_is_answered(
    monkeypatch: pytest.MonkeyPatch,
    stub: ValueStub,
    bound: dt.datetime,
) -> None:
    """The reader of each stub reads the window, and the estimates of the server count its rows."""
    convert = TimeseriesRequest._convert_timestamps  # noqa: SLF001
    monkeypatch.setattr(TimeseriesRequest, "_convert_timestamps", staticmethod(lambda *_: convert(bound, bound)))
    walked: list[TimeseriesValues] = []
    query = TimeseriesValues.query

    def watched(values: TimeseriesValues, **rows: Any) -> Iterator[ValuesResult]:  # noqa: ANN401
        walked.append(values)
        yield from query(values, **rows)

    monkeypatch.setattr(TimeseriesValues, "query", watched)

    stub.build(monkeypatch)

    for values in walked:
        limits.estimate_rows(values._sr)  # noqa: SLF001
        limits.estimate_largest_station_rows_read(values._sr)  # noqa: SLF001
