# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Datetime utilities for the wetterdienst package."""

from __future__ import annotations

import calendar
import datetime as dt
import functools
import re
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import InvalidTimeIntervalError, RequestError
from wetterdienst.metadata.resolution import Resolution

if TYPE_CHECKING:
    from collections.abc import Iterable


def round_minutes(timestamp: dt.datetime, step: int) -> dt.datetime:
    """Align timestamp to the given minute mark before tm.

    - https://stackoverflow.com/a/3464000
    Args:
        timestamp: timestamp to align
        step: minute mark to align to

    Returns:
        aligned timestamp

    """
    timestamp = timestamp.replace(second=0, microsecond=0)
    change = dt.timedelta(minutes=timestamp.minute % step)
    return timestamp - change


def raster_minutes(timestamp: dt.datetime, value: int) -> dt.datetime:
    """Align timestamp to the most recent minute mark.

    - https://stackoverflow.com/a/55013608
    - https://stackoverflow.com/a/60709050

    Args:
        timestamp: timestamp to align
        value: minute mark to align to

    Returns:
        aligned timestamp

    """
    timestamp = timestamp.replace(second=0, microsecond=0)

    if timestamp.minute < value:
        timestamp = timestamp - dt.timedelta(hours=1)

    return timestamp.replace(minute=value)


#: the first and the last instant a bound of a time window is kept to (GH-5298): no source holds anything before or
#: after, and what a reader adds to a bound or takes from it (a margin, a decade, a step to UTC or to a local zone)
#: stays within the years 1 to 9999 a `datetime` holds
EARLIEST_BOUND = dt.datetime(1000, 1, 1, tzinfo=dt.UTC)
LATEST_BOUND = dt.datetime(8999, 12, 31, 23, 59, 59, 999999, tzinfo=dt.UTC)


def add_months(timestamp: dt.datetime, months: int) -> dt.datetime:
    """Add calendar months to a timestamp, clamping the day to the end of a shorter month.

    31 January plus one month is the last day of February. The time of day and the ``tzinfo`` are kept as they
    are, so the wall-clock time holds across a change of DST; a repeated local hour is read as its first
    occurrence (``fold=0``), as ``relativedelta`` did. Years are ``12 * n`` months. A result outside the
    years a ``datetime`` holds raises ``ValueError``.

    Args:
        timestamp: the timestamp to start from
        months: the months to add, negative to subtract

    Returns:
        The timestamp ``months`` calendar months later

    """
    year, month_index = divmod(timestamp.year * 12 + timestamp.month - 1 + months, 12)
    month = month_index + 1
    day = min(timestamp.day, calendar.monthrange(year, month)[1])
    return timestamp.replace(year=year, month=month, day=day, fold=0)


def mktimerange(
    resolution: Resolution,
    date_from: dt.datetime,
    date_to: dt.datetime | None = None,
) -> tuple[dt.datetime, dt.datetime]:
    """Compute appropriate time ranges for monthly and annual time resolutions.

    This takes into account to properly floor/ceil the date_from/date_to
    values to respective "begin of month/year" and "end of month/year" values.

    Args:
        resolution: time resolution as enumeration
        date_from: datetime string or object
        date_to: datetime string or object

    Returns:
        Tuple of two Timestamps: "date_from" and "date_to"

    """
    if date_to is None:
        date_to = date_from

    if resolution == Resolution.ANNUAL:
        date_from = date_from.replace(month=1, day=1, fold=0)
        date_to = date_to.replace(month=12, day=31, fold=0)

    elif resolution == Resolution.MONTHLY:
        date_from = date_from.replace(day=1, fold=0)
        date_to = date_to.replace(day=calendar.monthrange(date_to.year, date_to.month)[1], fold=0)

    else:
        msg = "mktimerange only implemented for annual and monthly time ranges"
        raise NotImplementedError(msg)

    return date_from, date_to


# How much of an instant a date string actually names. "2019" names a year, "2019-12" a month and
# "2019-12-28" a day; only a string carrying a time names a single instant.
_YEAR = "year"
_MONTH = "month"
_DAY = "day"
_INSTANT = "instant"


def date_only(date_string: str) -> dt.date | None:
    """Return the day a string names where it is a date and nothing else, else ``None``.

    "2020-05-01", "20200501" or "2020-W01-1" each name a whole day. Asking `date` rather than looking
    for a separator is what tells them from a datetime -- `datetime.fromisoformat` takes any single
    character between the two, so "2020-05-01t12" is a time of day however unusually it is written, and
    "2020-05-01+02:00", which it reads as 02:00, is refused (`span_with_offset`, GH-4553).
    A month ("2020-05") or a year ("2020") is no day, and is ``None`` too.

    Args:
        date_string: Date string to read

    Returns:
        The day, or ``None`` where the string is no date without a time

    """
    try:
        return dt.date.fromisoformat(date_string)
    except ValueError:
        return None


# a year, a month or a day followed by an offset (`+02:00`, `-0500`, `+02`, and as `datetime.fromisoformat` reads them
# `+02:00:00` and `+02:00:00.5`) or `Z`
_SPAN_WITH_OFFSET = re.compile(
    r"(?P<span>.+?)(?P<offset>Z|[+-](?:[01]\d|2[0-3])(?::?[0-5]\d(?::?[0-5]\d(?:[.,]\d+)?)?)?)"
)


def span_with_offset(date_string: str) -> str | None:
    """Tell what is wrong with a day, a month or a year written with an offset, `2025-07-16+02:00`; null for any other.

    Such a string names no span the way a time names an instant, and it was read as a time of day
    (`datetime.fromisoformat` takes the offset's sign for the separator and its hours for the time:
    `2025-07-16+02:00` is 02:00 UTC), so the answer was a window that is none of the day, with no hint (GH-4553).
    A month and a year with an offset were refused as no date; the three are refused alike, with what to write
    instead. A time with an offset is not one of them.

    Args:
        date_string: Date string to check

    Returns:
        What is wrong with it and what to write instead, as the end of a sentence that names the string; null where it
        is no span with an offset

    """
    # a plain day, month or year first: `2025-07-16` is the month 2025-07 and the offset -16 to the pattern, and
    # `2025-07` the year 2025 and -07, which they are not
    if _parse_span(date_string) is not None:
        return None
    match = _SPAN_WITH_OFFSET.fullmatch(date_string)
    if match is None:
        return None
    span, offset = match["span"], match["offset"]
    parsed = _parse_span(span)
    if parsed is None:
        return None
    precision, first = parsed
    if precision == _YEAR and offset[0] == "-" and len(offset) == 3:
        # `2020-13` is a month that is none, not the year 2020 at -13 hours
        return None
    return (
        f"is a {precision} with an offset, which only a time takes: a {precision} is read in UTC, so write {span!r}, "
        f"or write the time with its offset, '{first}T00:00{offset}'."
    )


def refuse_span_with_offset(text: str, name: str, error: type[RequestError] = InvalidTimeIntervalError) -> None:
    """Raise where a text is a day, a month or a year with an offset, for the readers that use `fromisoformat`.

    `datetime.fromisoformat` reads `2025-07-16+02:00` as 02:00 UTC, so the `timestamp` of `alerts` and `storm_cells`,
    the `start` and `end` of `radar`, the `time` and `run` of its frames and the `issue` of the forecast networks asked
    for an instant that is none of the day, with no word (GH-4553, GH-4565). What else each takes is left to it.

    Args:
        text: what the caller gave
        name: the name of the option, for the text
        error: the class to raise, which is the reader's own refusal

    Raises:
        RequestError: `error` (`InvalidTimeIntervalError` by default): the text is a day, month or year with an offset

    """
    wrong = span_with_offset(text)
    if wrong is not None:
        msg = f"{name} {text!r} {wrong}"
        raise error(msg)


def _parse_span(date_string: str) -> tuple[str, str] | None:
    """Read a text that is a day, a month or a year and nothing else as its precision and its first day, else null."""
    day = date_only(date_string)
    if day is not None:
        return _DAY, day.isoformat()
    for fmt, precision in (("%Y-%m", _MONTH), ("%Y", _YEAR)):
        try:
            first = dt.datetime.strptime(date_string, fmt)  # noqa: DTZ007
        except ValueError:
            continue
        return precision, first.date().isoformat()
    return None


def _parse_date_with_precision(date_string: str) -> tuple[dt.datetime, str]:
    """Parse a date string to its first instant and the precision it was written with.

    Args:
        date_string: Date string to parse

    Returns:
        The first instant the string names and one of the precisions above

    Raises:
        InvalidTimeIntervalError: the string is no year, month, day or time, or is one of the first three with an offset

    """
    day = date_only(date_string)
    if day is not None:
        return _as_utc(dt.datetime.combine(day, dt.time())), _DAY
    wrong = span_with_offset(date_string)
    if wrong is not None:
        msg = f"date_string {date_string!r} {wrong}"
        raise InvalidTimeIntervalError(msg)
    try:
        date_parsed = dt.datetime.fromisoformat(date_string)
    except ValueError:
        pass
    else:
        return _as_utc(date_parsed), _INSTANT
    for fmt, precision in (("%Y-%m", _MONTH), ("%Y", _YEAR)):
        try:
            date_parsed = dt.datetime.strptime(date_string, fmt)  # noqa: DTZ007
        except ValueError:
            continue
        return _as_utc(date_parsed), precision
    msg = f"date_string {date_string!r} could not be parsed"
    raise InvalidTimeIntervalError(msg)


# The forms a `timestamp` of the REST API, the command line and the MCP tools accepts, as every error of one says them
# (GH-4541): what `_parse_date_with_precision` reads, one or two of them with a slash between. The tests of
# `tests/util/test_datetime.py` hold each example to the parser.
TIMESTAMP_FORMS = (
    "Accepted: a year ('2020'), a month ('2020-05'), a day ('2020-05-01'), a time ('2020-05-01T12:00:00Z', or "
    "'2020-05-01T12:00+02:00' with an offset: only a time takes one) "
    "or a closed range of two of these, start/end ('2020-05-01/2020-05-05', '2019/2020'): both ends are required."
)
_ROLES = ("start", "end")
_SLASHED_DAY = re.compile(r"\d{1,4}/\d{1,2}/\d{1,4}")
# the forms of one end of the command line's --start / --end, which is one point and no range
POINT_FORMS = (
    "Accepted: a year ('2020'), a month ('2020-05'), a day ('2020-05-01') or a time ('2020-05-01T12:00:00Z', or "
    "'2020-05-01T12:00+02:00' with an offset: only a time takes one)."
)


def timestamp_parts(timestamp: str) -> list[str]:
    """Split a `timestamp` into the one date it is, or the start and the end of the range it is, and check each.

    Everything that is wrong with it is told in one message that names the value as given, quoted so that an empty
    part shows, and the forms that are accepted (`TIMESTAMP_FORMS`): a range of more than two parts, an open range
    (`2020/` or `/2020`, which has no end or no start), a part that is no date and a day, month or year with an
    offset (`2020-05-01+02:00`, GH-4553), which is told what to write instead. It raises
    `InvalidTimeIntervalError`, as the parts do alone.

    Args:
        timestamp: the text of the request, e.g. `2020`, `2020-05-01T12:00:00Z` or `2020/2021`

    Returns:
        One part for a date or a time, two for a range

    """
    parts = timestamp.split("/")
    if len(parts) > 2:
        # `02/02/2020` and `2020/05/01` are a day written with slashes, which a caller may mean
        hint = " (a day is written '2020-05-01')" if _SLASHED_DAY.fullmatch(timestamp) else ""
        what = f"has {len(parts)} parts, a range has exactly two, start/end{hint}"
        msg = f"timestamp {timestamp!r} {what}. {TIMESTAMP_FORMS}"
        raise InvalidTimeIntervalError(msg)
    if len(parts) == 1 and not timestamp:
        msg = f"timestamp {timestamp!r} is empty. {TIMESTAMP_FORMS}"
        raise InvalidTimeIntervalError(msg)
    if len(parts) == 2:
        missing = [role for role, part in zip(_ROLES, parts, strict=True) if not part]
        if missing:
            what = f"its {' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} empty"
            msg = f"timestamp {timestamp!r} is an open range, {what}. {TIMESTAMP_FORMS}"
            raise InvalidTimeIntervalError(msg)
    for role, part in zip(_ROLES, parts, strict=False):
        try:
            _parse_date_with_precision(part)
        except InvalidTimeIntervalError as e:
            # a day, month or year with an offset is told what to write instead (GH-4553)
            wrong = span_with_offset(part)
            if len(parts) == 1:
                msg = f"timestamp {timestamp!r} {wrong or 'could not be parsed.'} {TIMESTAMP_FORMS}"
            else:
                msg = (
                    f"timestamp {timestamp!r}: its {role} {part!r} {wrong or 'could not be parsed.'} {TIMESTAMP_FORMS}"
                )
            raise InvalidTimeIntervalError(msg) from e
    return parts


def check_bound(value: str, option: str) -> None:
    """Check one value of the command line's `--start` or `--end`, which is a date or a time and no range.

    `--start=2020 --end=2021` is the range; a `/` inside either would make a range of one end, or of three
    parts, which the caller never wrote as a `timestamp`. The refusal names the option and the value as given.

    Args:
        value: what the option was given
        option: its name with the dashes, e.g. `--start`

    Raises:
        InvalidTimeIntervalError: the value holds a `/`, is no date or time, or is a day, month or year with an offset

    """
    if "/" in value:
        msg = (
            f"{option} {value!r} must be one date or time, not a range: give the range as --start and --end. "
            f"{POINT_FORMS}"
        )
        raise InvalidTimeIntervalError(msg)
    try:
        _parse_date_with_precision(value)
    except InvalidTimeIntervalError as e:
        msg = f"{option} {value!r} {span_with_offset(value) or 'could not be parsed.'} {POINT_FORMS}"
        raise InvalidTimeIntervalError(msg) from e


def _as_utc(date_parsed: dt.datetime) -> dt.datetime:
    """Read a timestamp without a zone as UTC."""
    if not date_parsed.tzinfo:
        return date_parsed.replace(tzinfo=ZoneInfo("UTC"))
    return date_parsed


def parse_date(date_string: str) -> dt.datetime:
    """Parse date string to datetime object.

    Supported formats:
    - iso formats supported by datetime
    - year month format e.g. 2020-10
    - year format e.g. 2020

    The first instant of what the string names, so "2020-10" is the 1st of October. Use
    ``parse_date_span`` where the rest of the month is meant too.

    Args:
        date_string: Date string to parse

    Returns:
        datetime object

    """
    return _parse_date_with_precision(date_string)[0]


def parse_date_span(date_string: str) -> tuple[dt.datetime, dt.datetime | None]:
    """Parse a date string into the span of time it names.

    A date string names an instant only as precisely as it is written: "2019" is a year, "2019-12"
    a month and "2019-12-28" a day, each of which covers everything measured within it. Reading
    them as their first instant instead answers "2019-12" with the 1st of December alone, and for
    anything measured more often than daily, with midnight alone.

    Args:
        date_string: Date string to parse

    Returns:
        The first instant of the span and the first instant after it, or ``None`` for the end where
        the string carries a time and so names one instant rather than a span

    """
    start, precision = _parse_date_with_precision(date_string)
    if precision == _INSTANT:
        return start, None
    try:
        if precision == _DAY:
            return start, start + dt.timedelta(days=1)
        if precision == _MONTH:
            return start, add_months(start, 1)
        return start, add_months(start, 12)
    except (OverflowError, ValueError) as e:
        # a span reaching past year 9999, the last a datetime holds: `9999`, `9999-12`, `9999-12-31`
        raise InvalidTimeIntervalError(str(e)) from e


def parse_date_window(date_string: str) -> tuple[dt.datetime, dt.datetime]:
    """Parse a date string into a window closed on both sides.

    The span of ``parse_date_span``, given as the first and the last instant it covers, for callers
    that filter inclusively -- a request window does. Timestamps are stored to the microsecond, so
    stepping back one from the start of the next span leaves nothing between the two.

    Args:
        date_string: Date string to parse

    Returns:
        The first and last instant the string covers

    """
    start, end_exclusive = parse_date_span(date_string)
    if end_exclusive is None:
        return start, start
    return start, end_exclusive - dt.timedelta(microseconds=1)


def _offset(stamp: dt.datetime, zone: ZoneInfo) -> dt.timedelta:
    """Give how far the clock of `zone` is ahead of UTC at an instant."""
    return stamp.astimezone(zone).utcoffset() or dt.timedelta()


def _change_between(low: dt.datetime, high: dt.datetime, zone: ZoneInfo) -> dt.datetime:
    """Give the instant, to the second, at which the offset of `zone` stops being that at `low`, before `high`."""
    before = _offset(low, zone)
    while high - low > dt.timedelta(seconds=1):
        middle = low + dt.timedelta(seconds=(high - low) // dt.timedelta(seconds=2))
        if _offset(middle, zone) == before:
            low = middle
        else:
            high = middle
    return high


@functools.lru_cache(maxsize=4096)
def _offsets_of_year(zone: str, year: int) -> tuple[tuple[dt.datetime, dt.timedelta], ...]:
    """Give the offsets of a zone in a year of UTC: the one it begins with, then each change and the one after it."""
    rules = ZoneInfo(zone)
    stamp = dt.datetime(year, 1, 1, tzinfo=dt.UTC)
    # the first and the last year a `datetime` holds have no instant beside them to ask the clock about
    if year in (dt.MINYEAR, dt.MAXYEAR):
        return ((stamp, _offset(dt.datetime(year, 7, 1, tzinfo=dt.UTC), rules)),)
    found = [(stamp, _offset(stamp, rules))]
    # to the first instant of the next year: a zone may change its clock in the last hours of one
    while stamp.year == year:
        later = stamp + dt.timedelta(hours=6)
        if _offset(later, rules) != found[-1][1]:
            since = _change_between(stamp, later, rules)
            found.append((since, _offset(since, rules)))
        stamp = later
    return tuple(found)


def wall_clock(stamps: pl.Series, zone: str) -> pl.Series:
    """Give what the clock of a time zone showed at each of some instants, as times without a zone.

    The rules are those of `zoneinfo` (the system's zone database, else the `tzdata` package), which are kept current
    where those built into polars are as old as its release.

    Args:
        stamps: instants in UTC
        zone: the name of a time zone, such as `Europe/Berlin`

    Returns:
        The local date and time of each, in the order given

    """
    years = stamps.dt.year().unique().drop_nulls().sort().to_list()
    if not years:
        return stamps.dt.replace_time_zone(None)
    table = [entry for year in years for entry in _offsets_of_year(zone, year)]
    since = pl.Series([entry[0] for entry in table], dtype=stamps.dtype)
    offsets = pl.Series([entry[1] for entry in table], dtype=pl.Duration("us"))
    # a stamp that is null sorts before every entry of the table, and stays null whatever offset it is given
    index = (since.search_sorted(stamps, side="right").cast(pl.Int64) - 1).clip(lower_bound=0)
    return (stamps + offsets.gather(index)).dt.replace_time_zone(None).alias(stamps.name)


def localize(wall: dt.datetime, zone: str) -> dt.datetime:
    """Give the instant a wall clock time names in a time zone, in UTC.

    A time the clock shows twice (it was set back) is the earlier of the two. A time it never shows (it was set forward
    over it) is the instant of that change.

    Args:
        wall: a date and time without a zone
        zone: the name of a time zone, such as `Europe/Berlin`

    Returns:
        The instant, in UTC; `wall` read as UTC where that instant is outside the years a `datetime` holds

    """
    rules = ZoneInfo(zone)
    try:
        earlier, later = (wall.replace(tzinfo=rules, fold=fold).astimezone(ZoneInfo("UTC")) for fold in (0, 1))
        if earlier.astimezone(rules).replace(tzinfo=None) == wall:
            return earlier
        # a skipped time: the two readings lie on either side of the change, which is the instant asked for
        # from a whole second, as the change is: a fraction of the time asked for is none of it
        low, high = sorted((earlier.replace(microsecond=0), later.replace(microsecond=0)))
        return _change_between(low, high, rules).astimezone(ZoneInfo("UTC"))
    except OverflowError:
        return wall.replace(tzinfo=ZoneInfo("UTC"))


def _bound_in(part: str, value: dt.datetime, zone: str) -> dt.datetime:
    """Read a bound of a `timestamp`, parsed as UTC, in `zone` where its text names no offset."""
    try:
        if dt.datetime.fromisoformat(part).tzinfo is not None:
            return value
    except ValueError:
        # a year or a month, which takes no offset
        pass
    return localize(value.replace(tzinfo=None), zone)


def parse_timestamp_window(timestamp: str, zone: str | None = None) -> tuple[dt.datetime, dt.datetime]:
    """Read a `timestamp` of a request into the window it names, closed on both sides.

    The one date or the range `timestamp_parts` allows: the window opens with the span the first part names and closes
    with that of the last (`parse_date_window`). It raises `InvalidTimeIntervalError` as they do.

    Args:
        timestamp: the text of the request, e.g. `2020`, `2020-05-01T12:00:00Z` or `2020/2021`
        zone: the time zone a bound without an offset is read in; None reads it in UTC

    Returns:
        The first and last instant the text covers

    """
    parts = timestamp_parts(timestamp)
    if zone is None:
        start, _ = parse_date_window(parts[0])
        _, end = parse_date_window(parts[-1])
        return start, end
    start, _ = parse_date_span(parts[0])
    last, after = parse_date_span(parts[-1])
    # the window closes on the instant before the first one after the span, which the zone places
    end = (
        _bound_in(parts[-1], last, zone)
        if after is None
        else _bound_in(parts[-1], after, zone) - dt.timedelta(microseconds=1)
    )
    first = _bound_in(parts[0], start, zone)
    # a day the clock skipped whole (Samoa, 30 December 2011) is the one instant of that change; a range that is
    # written the wrong way round stays so, and is refused
    if first - end == dt.timedelta(microseconds=1) and after is not None and start < after:
        end = first
    return first, end


def _parse_datetime_from_formats(string: str, formats: list[str]) -> dt.datetime:
    """Parse datetime from a string given a number of possible formats."""
    for fmt in formats:
        try:
            return dt.datetime.strptime(string, fmt)  # noqa: DTZ007
        except ValueError:
            pass
    msg = f"datetime could not be parsed from {string} given the formats {formats}"
    raise ValueError(msg)


# One way of writing a timestamp in every body the library hands out as text (JSON, GeoJSON, CSV),
# whichever result it comes from: ISO 8601, to the microsecond, in UTC with its offset, such as
# `2026-09-01T00:00:00.000000+00:00`. A JSON consumer then reads the same field the same way from
# values, stations, history and alerts, REST, CLI and MCP.


def format_timestamp(value: dt.datetime) -> str:
    """Write a timestamp as text in the one format of the library, e.g. `2026-09-01T00:00:00.000000+00:00`.

    A timestamp in another zone is converted to UTC, and one without a zone is read as UTC, as it is
    everywhere else in the library.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC).isoformat(timespec="microseconds")


def newest(dates: Iterable[dt.datetime]) -> dt.datetime | None:
    """Give the newest of some dates, null for none; a date without a zone is read as UTC, as everywhere else."""
    return max((d if d.tzinfo else d.replace(tzinfo=dt.UTC) for d in dates), default=None)


#: the earliest date taken for the date of an update: what a source gives before it is no date of one (an epoch, a
#: year 1 default), and an answer must not be dated by it
EARLIEST_UPDATE = dt.datetime(1990, 1, 1, tzinfo=dt.UTC)


def is_plausible_update(date: dt.datetime) -> bool:
    """Tell whether a date a source states can be the date of an update: from 1990 to a day beyond now.

    A source's clock may be a little ahead, so a day is allowed, and no more: a date that misleads is worse than none.
    """
    if date.tzinfo is None:
        date = date.replace(tzinfo=dt.UTC)
    return EARLIEST_UPDATE <= date <= dt.datetime.now(dt.UTC) + dt.timedelta(days=1)


def parse_source_date(text: object) -> dt.datetime | None:
    """Read the date a source states for an update as ISO 8601 text into UTC; null where it is no such date.

    A text that is no ISO 8601 date, one whose UTC time is out of range (`9999-12-31T23:59:59-01:00`) and one before
    1990 give none, so that a source's mistake does not fail the request. Whether the date is too late to be one of
    an update is for the one who takes it (`is_plausible_update`), which a date that is not read from text passes too.
    """
    if not isinstance(text, str):
        return None
    try:
        value = dt.datetime.fromisoformat(text)
        value = value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)
    except (ValueError, OverflowError):
        return None
    return None if value < EARLIEST_UPDATE else value


#: Slack allowed to a server whose clock runs ahead of ours, before a `Last-Modified` in the future is no date
_CLOCK_SLACK = dt.timedelta(minutes=5)


def parse_http_date(text: object) -> dt.datetime | None:
    """Read the `Last-Modified` of a response (an HTTP-date, RFC 7231) into UTC; null for anything that is not one.

    Null for no header, for text that is no date, for a date before 1990 (the epoch a static server falls back to when
    it does not know, `Thu, 01 Jan 1970 00:00:00 GMT`), and for a date in the future, which a file cannot have been
    written at: none of them is a date the source states, and a made-up one is worse than none (GH-2567). Never the
    time of the request.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        value = parsedate_to_datetime(text.strip())
    except (TypeError, ValueError, IndexError):
        return None
    # an HTTP-date is GMT, which a parser that finds no zone leaves out
    value = value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)
    if value < EARLIEST_UPDATE or value > dt.datetime.now(dt.UTC) + _CLOCK_SLACK:
        return None
    return value


def timestamps_to_string(df: pl.DataFrame, columns: Iterable[str] | None = None) -> pl.DataFrame:
    """Write the datetime columns of a frame as text in the format of `format_timestamp`, nulls staying null.

    Args:
        df: the frame
        columns: the columns to write, which have to be datetimes; every datetime column when not given

    Returns:
        The frame with those columns as `String`.

    """
    wanted = None if columns is None else set(columns)
    expressions = []
    for name, dtype in df.schema.items():
        if not isinstance(dtype, pl.Datetime) or (wanted is not None and name not in wanted):
            continue
        # a stamp without a zone is read as UTC, as everywhere in the library
        in_utc = (
            pl.col(name).dt.replace_time_zone("UTC")
            if dtype.time_zone is None
            else pl.col(name).dt.convert_time_zone("UTC")
        )
        expressions.append(in_utc.dt.cast_time_unit("us").dt.to_string("iso:strict"))
    return df.with_columns(expressions)
