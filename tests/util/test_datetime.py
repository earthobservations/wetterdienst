# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for datetime utilities."""

from __future__ import annotations

import datetime as dt
import re
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from wetterdienst.exceptions import InvalidTimeIntervalError
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.util import create_date_range, filter_by_date
from wetterdienst.util.datetime import (
    POINT_FORMS,
    TIMESTAMP_FORMS,
    add_months,
    check_bound,
    is_plausible_update,
    mktimerange,
    newest,
    parse_date,
    parse_date_span,
    parse_date_window,
    parse_source_date,
    parse_timestamp_window,
    raster_minutes,
    refuse_span_with_offset,
    round_minutes,
    span_with_offset,
    timestamp_parts,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def test_raster_50min_regular() -> None:
    """Test rastering of minutes."""
    tm = dt.datetime(2010, 1, 1, 0, 56, 56, tzinfo=ZoneInfo("UTC"))
    tm_aligned = raster_minutes(tm, 50)
    assert tm_aligned == dt.datetime(2010, 1, 1, 0, 50, tzinfo=ZoneInfo("UTC"))


def test_raster_50min_wrap() -> None:
    """Test rastering of minutes."""
    tm = dt.datetime(2010, 1, 1, 0, 42, 42, tzinfo=ZoneInfo("UTC"))
    tm_aligned = raster_minutes(tm, 50)
    assert tm_aligned == dt.datetime(2009, 12, 31, 23, 50, tzinfo=ZoneInfo("UTC"))


def test_round_5min() -> None:
    """Test rounding to 5 minutes."""
    tm = dt.datetime(2010, 1, 1, 0, 4, 42, tzinfo=ZoneInfo("UTC"))
    tm_aligned = round_minutes(tm, 5)
    assert tm_aligned == dt.datetime(2010, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))


def test_parse_date() -> None:
    """Test parsing of date strings."""
    assert parse_date("2020") == dt.datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert parse_date("2020-02") == dt.datetime(2020, 2, 1, tzinfo=ZoneInfo("UTC"))
    assert parse_date("2020-02-02") == dt.datetime(2020, 2, 2, tzinfo=ZoneInfo("UTC"))
    assert parse_date("2020-02-02 02") == dt.datetime(2020, 2, 2, 2, tzinfo=ZoneInfo("UTC"))
    assert parse_date("2020-02-02 02:02") == dt.datetime(2020, 2, 2, 2, 2, tzinfo=ZoneInfo("UTC"))
    assert parse_date("2020-02-02 02:02:02") == dt.datetime(2020, 2, 2, 2, 2, 2, tzinfo=ZoneInfo("UTC"))
    with pytest.raises(ValueError, match="date_string '02/02/2020' could not be parsed"):
        parse_date("02/02/2020")
    with pytest.raises(ValueError, match=r"date_string '02\.02\.2020' could not be parsed"):
        parse_date("02.02.2020")


def test_parse_date_span() -> None:
    """A date string names a span as precise as it is written."""
    utc = ZoneInfo("UTC")
    assert parse_date_span("2020") == (dt.datetime(2020, 1, 1, tzinfo=utc), dt.datetime(2021, 1, 1, tzinfo=utc))
    assert parse_date_span("2020-02") == (dt.datetime(2020, 2, 1, tzinfo=utc), dt.datetime(2020, 3, 1, tzinfo=utc))
    assert parse_date_span("2020-02-02") == (dt.datetime(2020, 2, 2, tzinfo=utc), dt.datetime(2020, 2, 3, tzinfo=utc))
    # the basic and week forms name a day as much as the extended one does
    assert parse_date_span("20200202") == (dt.datetime(2020, 2, 2, tzinfo=utc), dt.datetime(2020, 2, 3, tzinfo=utc))
    assert parse_date_span("2020-W06-7") == (dt.datetime(2020, 2, 9, tzinfo=utc), dt.datetime(2020, 2, 10, tzinfo=utc))


def test_parse_date_span_time_names_one_instant() -> None:
    """A date carrying a time names one instant, however the two are written.

    `datetime.fromisoformat` takes any single character between the date and the time, so looking
    for a "T" or a space called `2020-02-02t02` a date and answered it with the 24 hours following
    02:00 -- a day of readings offset by two hours, rather than the reading at 02:00.
    """
    utc = ZoneInfo("UTC")
    for date_string in ("2020-02-02T02", "2020-02-02t02", "2020-02-02 02"):
        assert parse_date_span(date_string) == (dt.datetime(2020, 2, 2, 2, tzinfo=utc), None), date_string
    # a time with an offset is an instant too; a day with an offset is no time and is refused (GH-4553)
    assert parse_date_span("2020-02-02T02:00+02:00") == (
        dt.datetime(2020, 2, 2, 2, tzinfo=dt.timezone(dt.timedelta(hours=2))),
        None,
    )
    with pytest.raises(InvalidTimeIntervalError, match="is a day with an offset"):
        parse_date_span("2020-02-02+02:00")


def test_parse_date_window() -> None:
    """The window covers the span from its first to its last instant."""
    utc = ZoneInfo("UTC")
    last_moment = dt.timedelta(microseconds=1)
    assert parse_date_window("2020-02") == (
        dt.datetime(2020, 2, 1, tzinfo=utc),
        dt.datetime(2020, 3, 1, tzinfo=utc) - last_moment,
    )
    # an instant is a window of itself, so a filter closed on both sides keeps exactly it
    instant = dt.datetime(2020, 2, 2, 2, tzinfo=utc)
    assert parse_date_window("2020-02-02T02") == (instant, instant)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "2026-10-26T06:54:51.123000+00:00", dt.datetime(2026, 10, 26, 6, 54, 51, 123000, tzinfo=dt.UTC), id="utc"
        ),
        pytest.param(
            "2026-10-26T08:54:51+02:00", dt.datetime(2026, 10, 26, 6, 54, 51, tzinfo=dt.UTC), id="another zone is UTC"
        ),
        pytest.param("2026-10-26T06:54:51", dt.datetime(2026, 10, 26, 6, 54, 51, tzinfo=dt.UTC), id="no zone is UTC"),
        pytest.param("2026-10-26T06:54:51Z", dt.datetime(2026, 10, 26, 6, 54, 51, tzinfo=dt.UTC), id="Z"),
        pytest.param("", None, id="empty"),
        pytest.param("yesterday", None, id="no date"),
        pytest.param(None, None, id="none"),
        pytest.param(20261026, None, id="not text"),
        pytest.param("9999-12-31T23:59:59-01:00", None, id="UTC time out of range"),
        pytest.param("0001-01-01T00:00:00+01:00", None, id="UTC time before the first year"),
        pytest.param("1970-01-01T00:00:00+00:00", None, id="the epoch is no date of an update"),
        pytest.param("1989-12-31T23:59:59+00:00", None, id="before 1990"),
        pytest.param("1990-01-01T00:00:00+00:00", dt.datetime(1990, 1, 1, tzinfo=dt.UTC), id="1990"),
    ],
)
def test_parse_source_date(text: object, expected: dt.datetime | None) -> None:
    """The date a source states for an update is read into UTC, and what is no plausible date is none (GH-2567)."""
    assert parse_source_date(text) == expected


def test_is_plausible_update_allows_a_clock_that_is_a_little_ahead() -> None:
    """A source whose clock is a few hours ahead of ours is dated as it says; a day beyond that is not plausible."""
    now = dt.datetime.now(dt.UTC)

    assert is_plausible_update(now - dt.timedelta(days=30))
    assert is_plausible_update(now + dt.timedelta(hours=3))
    assert not is_plausible_update(now + dt.timedelta(days=2))
    assert not is_plausible_update(dt.datetime(1989, 12, 31, tzinfo=dt.UTC))
    assert not is_plausible_update(dt.datetime(9999, 12, 31, tzinfo=dt.UTC))
    assert is_plausible_update(dt.datetime(2026, 1, 1))  # noqa: DTZ001 (read as UTC)


def test_newest() -> None:
    """The newest of some dates, one without a zone read as UTC, none for no date."""
    old = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    new = dt.datetime(2026, 10, 26, 7, tzinfo=dt.timezone(dt.timedelta(hours=1)))

    assert newest([old, new]) == new
    assert newest([dt.datetime(2026, 1, 1)]) == old  # noqa: DTZ001 (read as UTC)
    assert newest([]) is None


# --- the calendar arithmetic that replaced dateutil's `relativedelta` (GH-4349) ---

_ZONES = {
    "naive": None,
    "utc": ZoneInfo("UTC"),
    "berlin": ZoneInfo("Europe/Berlin"),
    "warsaw": ZoneInfo("Europe/Warsaw"),
    "fixed -03:30": dt.timezone(dt.timedelta(hours=-3, minutes=-30)),
}


def _days() -> list[dt.date]:
    """Return the sample of days: every month of six years, on the 1st, the 15th and the last week.

    1900 and 2100 are not leap years though they divide by 4, 2000 is one though it divides by 100. The days 25 to
    31 hold every month end, every leap day and every European change of DST (the last Sunday of March and of
    October), as a start and as a landing day.
    """
    days = []
    for year in (1900, 2000, 2023, 2024, 2025, 2100):
        for month in range(1, 13):
            for day in (1, 15, 25, 26, 27, 28, 29, 30, 31):
                try:
                    days.append(dt.date(year, month, day))
                except ValueError:
                    continue
    return days


def _same(actual: dt.datetime, expected: dt.datetime) -> bool:
    """Whether two timestamps are the same wall-clock time with the same zone object and offset."""
    return (
        actual.isoformat() == expected.isoformat() and actual.tzinfo is expected.tzinfo and actual.fold == expected.fold
    )


def _outcome(call: Callable[[], dt.datetime]) -> dt.datetime | type[Exception]:
    """Return the result of a call, or the type of the error it raised."""
    try:
        return call()
    except (OverflowError, ValueError) as e:
        return type(e)


@pytest.mark.parametrize("zone", list(_ZONES))
def test_add_months_is_relativedelta_over_a_sample_of_days(zone: str) -> None:
    """Test that `add_months` gives what `relativedelta` gave, for months and years, forward and back."""
    relativedelta = pytest.importorskip("dateutil.relativedelta").relativedelta
    tzinfo = _ZONES[zone]
    for day in _days():
        # 02:30 sits in the gap of the spring change and in the repeated hour of the autumn one
        for hour, minute in ((0, 0), (2, 30), (23, 59)):
            for fold in (0, 1):
                start = dt.datetime(day.year, day.month, day.day, hour, minute, 15, 500, tzinfo=tzinfo, fold=fold)
                for months in (1, -1, 2, -2, 12, -12, 13, -13, 24):
                    expected = start + relativedelta(months=months)
                    assert _same(add_months(start, months), expected), (start, months)
                assert _same(add_months(start, 12), start + relativedelta(years=1)), start


@pytest.mark.parametrize("zone", list(_ZONES))
def test_mktimerange_is_relativedelta_over_a_sample_of_days(zone: str) -> None:
    """Test that the first and last day of a month and of a year are what `relativedelta` gave."""
    relativedelta = pytest.importorskip("dateutil.relativedelta").relativedelta
    tzinfo = _ZONES[zone]
    for day in _days():
        start = dt.datetime(day.year, day.month, day.day, 13, 45, 1, tzinfo=tzinfo)
        date_from, date_to = mktimerange(Resolution.ANNUAL, start)
        assert _same(date_from, start + relativedelta(month=1, day=1)), start
        assert _same(date_to, start + relativedelta(month=12, day=31)), start
        date_from, date_to = mktimerange(Resolution.MONTHLY, start)
        assert _same(date_from, start + relativedelta(day=1)), start
        assert _same(date_to, start + relativedelta(day=31)), start


_UTC = ZoneInfo("UTC")


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (dt.datetime(2023, 1, 31, tzinfo=_UTC), 1, dt.datetime(2023, 2, 28, tzinfo=_UTC)),
        (dt.datetime(2024, 1, 31, tzinfo=_UTC), 1, dt.datetime(2024, 2, 29, tzinfo=_UTC)),
        (dt.datetime(2024, 2, 29, tzinfo=_UTC), 12, dt.datetime(2025, 2, 28, tzinfo=_UTC)),
        (dt.datetime(2024, 3, 31, tzinfo=_UTC), -1, dt.datetime(2024, 2, 29, tzinfo=_UTC)),
        (dt.datetime(2024, 1, 1, tzinfo=_UTC), -2, dt.datetime(2023, 11, 1, tzinfo=_UTC)),
        (dt.datetime(2024, 12, 15, tzinfo=_UTC), 2, dt.datetime(2025, 2, 15, tzinfo=_UTC)),
    ],
)
def test_add_months_clamps_to_the_end_of_a_shorter_month(
    start: dt.datetime,
    months: int,
    expected: dt.datetime,
) -> None:
    """Test the cases the clamping is for, without dateutil."""
    assert add_months(start, months) == expected


def test_mktimerange_ends_a_month_on_its_last_day() -> None:
    """Test the last day of 30-day months and of February, without dateutil."""
    for month, last in ((4, 30), (2, 28), (12, 31)):
        _, date_to = mktimerange(Resolution.MONTHLY, dt.datetime(2023, month, 10, tzinfo=_UTC))
        assert date_to == dt.datetime(2023, month, last, tzinfo=_UTC)
    _, date_to = mktimerange(Resolution.MONTHLY, dt.datetime(2024, 2, 10, tzinfo=_UTC))
    assert date_to == dt.datetime(2024, 2, 29, tzinfo=_UTC)


def test_add_months_keeps_the_wall_clock_across_a_change_of_dst() -> None:
    """Test that the same local time comes back after the clocks changed, with the zone it had."""
    berlin = ZoneInfo("Europe/Berlin")
    start = dt.datetime(2024, 3, 15, 12, 0, tzinfo=berlin)
    result = add_months(start, 1)
    assert result.tzinfo is berlin
    assert (result.hour, result.utcoffset()) == (12, dt.timedelta(hours=2))


@pytest.mark.parametrize("zone", list(_ZONES))
def test_add_months_outside_the_years_a_datetime_holds_is_relativedelta_too(zone: str) -> None:
    """Test that a result past year 9999 or before year 1 is the same error as it was, ``ValueError``."""
    relativedelta = pytest.importorskip("dateutil.relativedelta").relativedelta
    tzinfo = _ZONES[zone]
    starts = [
        dt.datetime(*ymd, tzinfo=tzinfo)
        for ymd in ((9999, 12, 31), (9999, 12, 1), (9999, 11, 30), (9998, 12, 31), (1, 1, 1), (1, 2, 28))
    ]
    for start in starts:
        for months in (1, -1, 2, -2, 12, -12, 24):
            expected = _outcome(lambda start=start, months=months: start + relativedelta(months=months))
            actual = _outcome(lambda start=start, months=months: add_months(start, months))
            if isinstance(expected, type):
                assert actual is expected, (start, months)
            else:
                assert not isinstance(actual, type), (start, months)
                assert _same(actual, expected), (start, months)


@pytest.mark.parametrize("text", ["9999", "9999-12", "9999-12-31"])
def test_parse_date_span_past_year_9999_is_an_invalid_time_interval(text: str) -> None:
    """Test that a span reaching past year 9999 is still told as `InvalidTimeIntervalError`."""
    with pytest.raises(InvalidTimeIntervalError):
        parse_date_span(text)


#: every form `TIMESTAMP_FORMS` names, and the others a `timestamp` takes, with the parts they split into
_ACCEPTED_TIMESTAMPS = [
    ("2020", ["2020"]),
    ("2020-05", ["2020-05"]),
    ("2020-05-01", ["2020-05-01"]),
    ("20200501", ["20200501"]),
    ("2020-05-01T12", ["2020-05-01T12"]),
    ("2020-05-01T12:00:00Z", ["2020-05-01T12:00:00Z"]),
    ("2020-05-01T12:00:00+02:00", ["2020-05-01T12:00:00+02:00"]),
    ("2020-05-01T12:00+02:00", ["2020-05-01T12:00+02:00"]),
    ("2020-05-01T12:00-05:00", ["2020-05-01T12:00-05:00"]),
    ("2020-05-01T12:00+0200", ["2020-05-01T12:00+0200"]),
    ("2025-07-16T00:00+02:00/2025-07-17T00:00+02:00", ["2025-07-16T00:00+02:00", "2025-07-17T00:00+02:00"]),
    ("2020-05-01 12:00", ["2020-05-01 12:00"]),
    ("2020-05-01/2020-05-05", ["2020-05-01", "2020-05-05"]),
    ("2019/2020", ["2019", "2020"]),
    ("2017-01/2019-12", ["2017-01", "2019-12"]),
    ("2020-05-01T00:00/2020-05-01T12:00", ["2020-05-01T00:00", "2020-05-01T12:00"]),
]


@pytest.mark.parametrize(("timestamp", "parts"), _ACCEPTED_TIMESTAMPS)
def test_timestamp_parts_accepts_the_forms(timestamp: str, parts: list[str]) -> None:
    """The forms the refusal lists, and the others the parser reads, are split and not refused."""
    assert timestamp_parts(timestamp) == parts


def test_timestamp_forms_examples_are_accepted() -> None:
    """The examples of the refusal's text are held to the parser, so the text claims no form that is refused."""
    examples = re.findall(r"'([^']+)'", TIMESTAMP_FORMS)
    assert examples == [
        "2020",
        "2020-05",
        "2020-05-01",
        "2020-05-01T12:00:00Z",
        "2020-05-01T12:00+02:00",
        "2020-05-01/2020-05-05",
        "2019/2020",
    ]
    for example in examples:
        assert timestamp_parts(example)


@pytest.mark.parametrize(
    ("timestamp", "wrong"),
    [
        ("2020/", "timestamp '2020/' is an open range, its end is empty. "),
        ("/2020", "timestamp '/2020' is an open range, its start is empty. "),
        ("/", "timestamp '/' is an open range, its start and end are empty. "),
        ("", "timestamp '' is empty. "),
        ("foo", "timestamp 'foo' could not be parsed. "),
        (
            "02/02/2020",
            "timestamp '02/02/2020' has 3 parts, a range has exactly two, start/end (a day is written '2020-05-01'). ",
        ),
        (
            "2020/05/01",
            "timestamp '2020/05/01' has 3 parts, a range has exactly two, start/end (a day is written '2020-05-01'). ",
        ),
        ("2020/2021/2022", "timestamp '2020/2021/2022' has 3 parts, a range has exactly two, start/end. "),
        ("2020-13", "timestamp '2020-13' could not be parsed. "),
        ("2020-02-30", "timestamp '2020-02-30' could not be parsed. "),
        (" 2020", "timestamp ' 2020' could not be parsed. "),
        ("foo/2020", "timestamp 'foo/2020': its start 'foo' could not be parsed. "),
        ("2020/foo", "timestamp '2020/foo': its end 'foo' could not be parsed. "),
    ],
)
def test_timestamp_parts_refusal_names_the_value_and_the_forms(timestamp: str, wrong: str) -> None:
    """A refused timestamp is quoted as given, says what is wrong and lists the accepted forms, in one text."""
    with pytest.raises(InvalidTimeIntervalError) as raised:
        timestamp_parts(timestamp)
    assert str(raised.value) == wrong + TIMESTAMP_FORMS


def test_timestamp_refusal_reaches_the_python_readers() -> None:
    """`create_date_range` and `filter_by_date` of the Python API refuse as the REST route does."""
    frame = pl.DataFrame({"timestamp": []}, schema={"timestamp": pl.Datetime("us", "UTC")})
    for call in (lambda date: create_date_range(date, Resolution.DAILY), lambda date: filter_by_date(frame, date)):
        with pytest.raises(InvalidTimeIntervalError) as raised:
            call("2020/")
        assert str(raised.value) == f"timestamp '2020/' is an open range, its end is empty. {TIMESTAMP_FORMS}"


def test_a_reversed_range_is_not_refused_by_the_parser() -> None:
    """The order of a range is the request's to refuse (`ReversedTimeIntervalError`), not the text's."""
    assert timestamp_parts("2021/2020") == ["2021", "2020"]


@pytest.mark.parametrize(
    "value", ["2020", "2020-05", "2020-05-01", "2020-05-01T12:00:00Z", "2020-05-01T12", "2020-05-01T12:00+02:00"]
)
def test_check_bound_accepts_the_forms_of_one_point(value: str) -> None:
    """A year, a month, a day and a time are the forms `--start` and `--end` take, each held by the examples."""
    check_bound(value, "--start")
    examples = re.findall(r"'([^']+)'", POINT_FORMS)
    assert examples == ["2020", "2020-05", "2020-05-01", "2020-05-01T12:00:00Z", "2020-05-01T12:00+02:00"]
    for example in examples:
        check_bound(example, "--end")


@pytest.mark.parametrize(
    ("value", "wrong"),
    [
        ("2020/", "must be one date or time, not a range: give the range as --start and --end. "),
        ("/2020", "must be one date or time, not a range: give the range as --start and --end. "),
        ("2019/2020", "must be one date or time, not a range: give the range as --start and --end. "),
        ("foo", "could not be parsed. "),
        ("2020-13", "could not be parsed. "),
    ],
)
@pytest.mark.parametrize("option", ["--start", "--end"])
def test_check_bound_refusal_names_the_option_and_the_value(option: str, value: str, wrong: str) -> None:
    """A refused bound is named by its option, quoted as given, with the forms of one point."""
    with pytest.raises(InvalidTimeIntervalError) as raised:
        check_bound(value, option)
    assert str(raised.value) == f"{option} {value!r} {wrong}{POINT_FORMS}"


def test_a_timestamp_is_utc_unless_a_time_carries_an_offset() -> None:
    """What the `timestamp` of the tools says (GH-4319): a day, month or year is UTC, a time may have an offset."""
    utc = dt.UTC
    assert parse_date_window("2025-07-16") == (
        dt.datetime(2025, 7, 16, tzinfo=utc),
        dt.datetime(2025, 7, 16, 23, 59, 59, 999999, tzinfo=utc),
    )
    assert parse_date_window("2025-07-16T00:00:00")[0] == dt.datetime(2025, 7, 16, tzinfo=utc)
    local = parse_date_window("2025-07-16T00:00:00+02:00")[0]
    assert local == dt.datetime(2025, 7, 15, 22, tzinfo=utc)
    # each end of a range may carry one
    start, end = (
        parse_date_window(part)[0] for part in timestamp_parts("2025-07-16T00:00:00+02:00/2025-07-17T00:00:00+02:00")
    )
    assert (start, end) == (dt.datetime(2025, 7, 15, 22, tzinfo=utc), dt.datetime(2025, 7, 16, 22, tzinfo=utc))
    # a day, a month and a year take none
    for text in ("2025-07-16+02:00", "2025-07+02:00", "2025+02:00"):
        with pytest.raises(InvalidTimeIntervalError):
            parse_date_window(text)


#: a day, a month and a year with an offset, each written as the offset can be: `+hh:mm`, `-hh:mm`, `+hhmm`, `+hh`, `Z`
_SPANS_WITH_OFFSET = [
    ("2025-07-16+02:00", "day", "2025-07-16", "2025-07-16T00:00+02:00"),
    ("2025-07-16-05:00", "day", "2025-07-16", "2025-07-16T00:00-05:00"),
    ("2025-07-16+0200", "day", "2025-07-16", "2025-07-16T00:00+0200"),
    ("2025-07-16-0500", "day", "2025-07-16", "2025-07-16T00:00-0500"),
    ("2025-07-16+02", "day", "2025-07-16", "2025-07-16T00:00+02"),
    ("2025-07-16Z", "day", "2025-07-16", "2025-07-16T00:00Z"),
    ("2025-07-16+02:00:00", "day", "2025-07-16", "2025-07-16T00:00+02:00:00"),
    ("2025-07-16-05:00:00", "day", "2025-07-16", "2025-07-16T00:00-05:00:00"),
    ("2025-07-16+02:00:00.5", "day", "2025-07-16", "2025-07-16T00:00+02:00:00.5"),
    ("2025-07-16+020000", "day", "2025-07-16", "2025-07-16T00:00+020000"),
    ("2025-07+02:00:00", "month", "2025-07", "2025-07-01T00:00+02:00:00"),
    ("2025+02:00:00", "year", "2025", "2025-01-01T00:00+02:00:00"),
    ("20250716+02:00", "day", "20250716", "2025-07-16T00:00+02:00"),
    ("2025-07+02:00", "month", "2025-07", "2025-07-01T00:00+02:00"),
    ("2025-07Z", "month", "2025-07", "2025-07-01T00:00Z"),
    ("2025+02:00", "year", "2025", "2025-01-01T00:00+02:00"),
    ("2025Z", "year", "2025", "2025-01-01T00:00Z"),
]


def _day_with_offset_text(kind: str, plain: str, with_time: str) -> str:
    """Give the sentence that says what is wrong with a span written with an offset and what to write."""
    return (
        f"is a {kind} with an offset, which only a time takes: a {kind} is read in UTC, so write {plain!r}, "
        f"or write the time with its offset, {with_time!r}."
    )


@pytest.mark.parametrize(("text", "kind", "plain", "with_time"), _SPANS_WITH_OFFSET)
def test_a_day_month_or_year_with_an_offset_is_refused(text: str, kind: str, plain: str, with_time: str) -> None:
    """A day with an offset was read as a time of day (`2025-07-16+02:00` is 02:00 UTC), an empty answer (GH-4553).

    Refused like a month and a year with one since GH-4541, by every reader of a date: the text says what is
    wrong, and what to write instead, and the instant it suggests is accepted.
    """
    wrong = _day_with_offset_text(kind, plain, with_time)
    for read in (parse_date, parse_date_span, parse_date_window):
        with pytest.raises(InvalidTimeIntervalError) as raised:
            read(text)
        assert str(raised.value) == f"date_string {text!r} {wrong}"
    # what it suggests is a time, which is an instant, and the plain form is the span
    assert parse_date_span(with_time)[1] is None
    assert parse_date_span(plain)[1] is not None


@pytest.mark.parametrize(("text", "kind", "plain", "with_time"), _SPANS_WITH_OFFSET)
def test_timestamp_parts_refuses_a_span_with_an_offset_and_says_what_to_write(
    text: str, kind: str, plain: str, with_time: str
) -> None:
    """`timestamp` names the value as given, what is wrong and the accepted forms, alone and as an end of a range."""
    wrong = _day_with_offset_text(kind, plain, with_time)
    with pytest.raises(InvalidTimeIntervalError) as raised:
        timestamp_parts(text)
    assert str(raised.value) == f"timestamp {text!r} {wrong} {TIMESTAMP_FORMS}"
    with pytest.raises(InvalidTimeIntervalError) as raised:
        timestamp_parts(f"2025-01-01/{text}")
    assert str(raised.value) == f"timestamp '2025-01-01/{text}': its end {text!r} {wrong} {TIMESTAMP_FORMS}"
    with pytest.raises(InvalidTimeIntervalError) as raised:
        timestamp_parts(f"{text}/2026-01-01")
    assert str(raised.value) == f"timestamp '{text}/2026-01-01': its start {text!r} {wrong} {TIMESTAMP_FORMS}"


@pytest.mark.parametrize(("text", "kind", "plain", "with_time"), _SPANS_WITH_OFFSET)
@pytest.mark.parametrize("option", ["--start", "--end"])
def test_check_bound_refuses_a_span_with_an_offset(
    option: str, text: str, kind: str, plain: str, with_time: str
) -> None:
    """`--start` and `--end` name their option and the value as given, as for any other value that is refused."""
    with pytest.raises(InvalidTimeIntervalError) as raised:
        check_bound(text, option)
    assert str(raised.value) == f"{option} {text!r} {_day_with_offset_text(kind, plain, with_time)} {POINT_FORMS}"


@pytest.mark.parametrize(
    "text",
    [
        "2025-07",
        "2025-07-16",
        "2025-07-16T00:00+02:00",
        "2025-07-16T00:00-05:00",
        "2025-07-16T00:00+0200",
        "2025-07-16T00+02",
        "2025-07-16T00:00Z",
        "2025-07-16T00Z",
        "2025-07-16T00:00+02:00:00",
        "2025-07-16 12:00",
        "2025-07-16t02",
    ],
)
def test_what_is_not_a_span_with_an_offset_is_left_alone(text: str) -> None:
    """A month is not the year 2025 with the offset -07; a time with an offset or a zone stays accepted (GH-4553)."""
    parse_date_window(text)
    assert timestamp_parts(text) == [text]
    check_bound(text, "--start")


def test_a_time_with_an_offset_keeps_its_instant() -> None:
    """`2025-07-16T00:00+02:00` is 22:00 UTC of the day before, as it was."""
    assert parse_date_window("2025-07-16T00:00+02:00") == (
        dt.datetime(2025, 7, 15, 22, tzinfo=dt.UTC),
        dt.datetime(2025, 7, 15, 22, tzinfo=dt.UTC),
    )


def test_a_span_with_an_offset_is_refused_by_the_python_readers() -> None:
    """`create_date_range` and `filter_by_date` refuse it as the REST route does, an end of a range included."""
    frame = pl.DataFrame({"timestamp": []}, schema={"timestamp": pl.Datetime("us", "UTC")})
    wrong = _day_with_offset_text("day", "2025-07-16", "2025-07-16T00:00+02:00")
    for call in (lambda date: create_date_range(date, Resolution.DAILY), lambda date: filter_by_date(frame, date)):
        with pytest.raises(InvalidTimeIntervalError) as raised:
            call("2025-07-16+02:00")
        assert str(raised.value) == f"timestamp '2025-07-16+02:00' {wrong} {TIMESTAMP_FORMS}"
        with pytest.raises(InvalidTimeIntervalError, match="its end '2025-07-16\\+02:00' is a day with an offset"):
            call("2025-07-01/2025-07-16+02:00")


@pytest.mark.parametrize("month", ["2025-01", "2025-07", "2025-12", "2020-13", "2020-23", "2020-24"])
def test_a_month_is_not_a_year_with_an_offset(month: str) -> None:
    """`2025-07` reads as the year 2025 at -07 hours to a pattern that looks for an offset: the month is a month.

    The rule that holds it is the year's, which takes a `-hh` for no offset (`span_with_offset`); a month that is
    none (`2020-13`, `2020-23`) is no date, and is told so rather than as an offset. The test fails where the rule
    is removed: `2025-07` would be refused as a year with an offset.
    """
    assert span_with_offset(month) is None
    if month.endswith(("-13", "-23", "-24")):
        with pytest.raises(InvalidTimeIntervalError, match="could not be parsed"):
            parse_date_window(month)
    else:
        assert parse_date_window(month)[1] > parse_date_window(month)[0]


def test_a_year_with_a_plus_offset_or_minutes_is_one() -> None:
    """The year's `-hh` rule is for `-hh` alone: `2025+07` and `2025-07:00` are a year with an offset."""
    for text, kind in (("2025+07", "year"), ("2025-07:00", "year")):
        assert span_with_offset(text) is not None
        assert f"is a {kind} with an offset" in str(span_with_offset(text))


#: every plain form of a year, a month and a day that the pattern for an offset could split into a span and an offset
_PLAIN_SPANS = [
    "2025-07-16",
    "2025-07-01",
    "2025-07-23",
    "2025-07-31",
    "2025-07",
    "2025-12",
    "2025",
    "20250716",
    "2025-W07",
    "2025-W07-3",
    "2025-016",
    "2025-07-16T12",
    "2025-07-16T12:00",
    "2025-07-16 12:00",
]


@pytest.mark.parametrize("text", _PLAIN_SPANS)
def test_a_plain_span_is_not_a_span_with_an_offset(text: str) -> None:
    """`2025-07-16` is the month 2025-07 and the offset -16 to the pattern, and is neither (GH-4553).

    Held for the helper every reader asks, so that none can refuse a plain day, week or ordinal date. It fails where
    the whole text is not read as a span first.
    """
    assert span_with_offset(text) is None
    refuse_span_with_offset(text, "timestamp")


def test_every_day_of_a_leap_year_is_not_a_span_with_an_offset() -> None:
    """Days 01 to 23 are a month and an offset to the pattern, 24 to 31 are not an offset: none is refused."""
    day = dt.date(2024, 1, 1)
    while day.year == 2024:
        assert span_with_offset(day.isoformat()) is None, day
        assert span_with_offset(day.strftime("%Y%m%d")) is None, day
        day += dt.timedelta(days=1)


@pytest.mark.parametrize("text", ["2025-07-16-05:00", "2025-07-16-05", "2025-07-23+01", "2025-07+02:00"])
def test_a_span_with_an_offset_is_refused_by_the_helper_every_reader_asks(text: str) -> None:
    """The refusal the readers share, with the class they ask for."""
    assert span_with_offset(text) is not None
    with pytest.raises(InvalidTimeIntervalError, match="with an offset"):
        refuse_span_with_offset(text, "issue")


@pytest.mark.parametrize(
    ("timestamp", "first", "last"),
    [
        ("2020-05", "2020-05", "2020-05"),
        ("2019/2020-02", "2019", "2020-02"),
        ("2020-05-01T12:00:00Z", "2020-05-01T12:00:00Z", "2020-05-01T12:00:00Z"),
    ],
)
def test_parse_timestamp_window(timestamp: str, first: str, last: str) -> None:
    """A window opens with the span of the first part of a `timestamp` and closes with that of the last (GH-4983)."""
    assert parse_timestamp_window(timestamp) == (parse_date_window(first)[0], parse_date_window(last)[1])
