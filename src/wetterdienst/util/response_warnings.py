# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What an answer is missing but did not fail on, told to the caller with the answer (GH-2561).

A request can be answered in part: an id that no station has is left out, a period the datasets do not
publish is skipped, a station with too few readings is dropped. Each was a line in the server's log, which a
caller of the REST API cannot read. `warn_response` writes the line as before and, where the answer is being
built for a caller (`begin_response`), also records it, so that the `warnings` of the answer's metadata name it
by a stable `code`.

The record is per request: a context variable, which the thread of a REST handler (FastAPI copies the context
into it) and a command of the command line each start empty. A call of the library as a library has no request to
record for, so the calls that make a result (`records_warnings`) record for their own length and give the result what
was said, as its `warnings` (GH-4895): the answer of a REST request and the result of a Python call tell the same.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, is_dataclass, replace
from enum import Enum
from functools import wraps
from itertools import islice
from typing import TYPE_CHECKING, NotRequired, Protocol

from typing_extensions import TypedDict

from wetterdienst.util.ui import shown_text

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Sequence
    from datetime import datetime
    from typing import Concatenate, ParamSpec, TypeVar

    _P = ParamSpec("_P")
    _R = TypeVar("_R")
    _S = TypeVar("_S")


# The same request with these arguments replaced; where `stations` is here, every other selection of stations (`name`,
# `rank`, a point, a box, `sql`, an id of another kind) is dropped, as a request takes one. The rows of the answer and
# of this request are those of the uncut answer, none missing and none twice, while the source has not changed; a soft
# flag of a check that reads a series (`stuck`, `step`, `relations`) may differ where the two meet. Its answer may carry
# a `next` of its own. The docstring is short, as `tools/list` repeats it in the output schema of every tool.
class NextRequest(TypedDict):
    """Arguments to replace in the request to get what was left out; `stations` replaces any station selection."""

    #: the `timestamp` argument to ask with
    timestamp: NotRequired[str]
    #: the stations to name, as the `stations` argument takes them, joined with commas
    stations: NotRequired[list[str]]


class ResponseWarning(TypedDict):
    """One thing an answer is missing, told by a `code` that stays and a `message` that may improve."""

    code: str
    message: str
    #: what the warning is about, where it is about one parameter: `resolution/dataset/parameter`, or
    #: `resolution/dataset` for a whole dataset (`parameter-without-rows`); always `resolution/dataset/parameter` for
    #: `other-window-left-out` and `window-not-closed`
    parameter: NotRequired[str]
    #: the stations the warning is about, as many as it lists (`parameter-without-rows`, `file-skipped`,
    #: `other-window-left-out`, `window-not-closed`, `station-without-rows`, `source-data-left-out`,
    #: and the counted `missing-value-marker`, `calm-wind-direction` and
    #: `rejected-by-plausibility`, whose `message` gives the count at each, GH-4424)
    stations: NotRequired[list[str]]
    #: how to ask for what was left out, where one request gives exactly that (`answer-truncated`, `timeout-partial`;
    #: GH-4780): absent where no request does, which the `message` then words
    next: NotRequired[NextRequest]


#: the attribute of the log record of a response warning, holding its code: what tells the line that qualifies the
#: answer (a file the provider let go, readings a check rejected, a parameter without rows, dates left out for another
#: window) from the log around it,
#: for a handler that lets only these and the errors through (`--quiet` of the command line, GH-3134)
RESPONSE_WARNING_RECORD = "response_warning"

#: the code of the warning that counts the readings the source wrote a marker for, and its message
MISSING_VALUE_MARKER = "missing-value-marker"
MISSING_VALUE_MARKER_MESSAGE = (
    "{count} readings of the source were a marker for a missing value and are null{where}; with drop_nulls they are "
    "not in the answer, without it the text the source wrote is the `raw:` token of their quality_flags."
)

#: the code of the warning a REST answer carries when the request named an option by the name it had before 1.0.0
#: (GH-5183, `ui.renamed_query`), one for all such names of a request
DEPRECATED_OPTION = "deprecated-option"

#: the code of the warning that counts the wind directions the source wrote as a calm (GH-3696): a calm is a state of
#: the wind with no direction, not a reading that is missing, so `missing-value-marker` does not count them
CALM_WIND_DIRECTION = "calm-wind-direction"
CALM_WIND_DIRECTION_MESSAGE = (
    "{count} wind directions were a calm, which the source writes as 0 and which has no direction: they are null"
    "{where}, and no reading is missing; with drop_nulls they are not in the answer, without it `raw:0` in their "
    "quality_flags keeps them."
)

#: the code of the warning that counts the values a hard plausibility check rejected (GH-3682): the source wrote a
#: number there, not a marker, so `missing-value-marker` does not count them. `{details}` is the count per check
REJECTED_BY_PLAUSIBILITY = "rejected-by-plausibility"
REJECTED_BY_PLAUSIBILITY_MESSAGE = (
    "{count} values were numbers a plausibility check rejected ({details}; a value several checks rejected is "
    "counted under each) and are null{where}; with drop_nulls they are not in the answer, without it the number the "
    "source wrote is the `raw:` token of their quality_flags, after `rejected:<check>`. Set the check to `soft` to "
    "keep them."
)

#: the code of the warning that names a requested parameter the source holds no values for, at any station asked about
PARAMETER_WITHOUT_ROWS = "parameter-without-rows"

#: the code of the warning that names the stations a request asked for by id (`stations=`) that returned no rows while
#: other stations of it did (GH-3828): the answer holds none of their rows, which `values` alone does not say
STATION_WITHOUT_ROWS = "station-without-rows"

#: the code of the warning that names the stations whose file the provider let go (`note_skipped_download`), so that a
#: partial answer can be told from a whole one
FILE_SKIPPED = "file-skipped"

#: the code of the warning that names the parameters whose rows of another window the provider left out of the answer
#: (`note_left_out`): for those dates the source has no value of the window the parameter is. Either it holds values
#: of another series (`source_holds`: Frost's 18-18 UTC precipitation beside the 06-06 UTC one, its calendar-day
#: temperature extreme beside the 18-18 UTC one), or it holds only part of the window (the Met Office's daily
#: temperature of a day with one of its two 12 hour halves): no value of the parameter's window, and no value of
#: another window under its name
OTHER_WINDOW_LEFT_OUT = "other-window-left-out"

#: the code of the warning that counts the values whose window had not closed when the request was served (GH-3856):
#: Frost serves the daily, monthly and annual value of a period that is still going on and marks nothing, so a
#: value of a day is left out (`note_open_window`, `returned` false) and one of the month or the year is returned,
#: marked `completeness:Incomplete` in its `quality_flags` (`returned` true); DMI serves the day, the month and the
#: year still running the same way (GH-4087: the day left out, the month and the year marked). The Met Office's
#: daily temperature of 1 January after the last MIDAS Open release has the 09-21Z half ending 21:00 on 31 December and
#: not the 21-09Z half that the next release brings (a 24 hour station has no row of it at all, and the grass
#: minimum's `NA` evening has no value): that day is left out and told with what completes it (`completed_by`,
#: GH-4727, GH-4741). Not missing data: ask again once the window has closed
WINDOW_NOT_CLOSED = "window-not-closed"

#: the code of the warning that counts the rows of a file the provider did not read because the date they carry is no
#: time of day (GH-4859): `noaa/ghcn`'s hourly file of Tokyo holds a row for `2026-04-03T24:00:00` on the third of each
#: month from April to December 2026, beside the rows of the 23:00 and of the next 00:00, with values of neither. One
#: such row must not fail the request of a station. The count is of the rows of the files read, whatever the window
UNREADABLE_TIMESTAMP = "unreadable-timestamp"
UNREADABLE_TIMESTAMP_MESSAGE = (
    "{count} rows of the files read have a date that is no time of day and are not read{where}; the readings of the "
    "hours around them are read as they are, and the rows are no reading of any of them."
)

#: the code of the one warning an estimate (`interpolate`, `summarize`) tells of the source data its walk left out
#: (GH-3848): the stations it read whose file the provider let go (`note_skipped_download`), those whose dates of
#: another series or half a window were left out (`note_left_out`), those whose values of a window that had not
#: closed the provider left out (`note_open_window`, GH-3883) and those with values a hard plausibility check
#: rejected, counted by cause, in one warning for the answer. An estimate reads the stations around a point as
#: candidates, so it tells none of `file-skipped`, `other-window-left-out` and `window-not-closed` of each station, nor
#: `parameter-without-rows`, which a station without a parameter is the ordinary case of
SOURCE_DATA_LEFT_OUT = "source-data-left-out"

#: the code of the warning an MCP tool's `values` or `stations` answer carries when it was cut to the size budget
#: (`ui.budget`, GH-4022): the rows that are not in it, and how to ask for them. Only a tool's answer is ever cut, the
#: REST API, the command line and the library answer all of it. The `message` is the note, which for a CSV is the
#: `X-Wetterdienst-Truncated` header too
ANSWER_TRUNCATED = "answer-truncated"

#: the code of the warning an answer carries that `max_rows` cut: more rows matched what `filter`, `sort` and `first`
#: chose than the answer returns (GH-4411). It says how many of how many, and is no `answer-truncated`, which a tool's
#: size budget raises; where both are told, the `answer-truncated` note counts the rows that `max_rows` left
ROWS_CAPPED = "rows-capped"

#: the code of the warning an answer carries when an extreme it puts first is a reading that is flagged as doubtful
#: (GH-4574): a row `sort` and `first` of `values` chose, or the `min` or `max` of a group of `statistics`, whose
#: `quality_flags` hold `suspect:<check>`, `completeness:Incomplete` or a code the provider words as an estimate
#: (`model/extreme_flags.py`). It names the row, its value and its flag, because an agent that reads a record reads its
#: value and not the flag beside it. Independent of the completeness of a group (`incomplete-groups`): both are told
EXTREME_FLAGGED = "extreme-flagged"

#: the code of the warning an MCP tool's `values` answer for a forecast network carries when it starts at now
#: (`ui.forecast_start`, GH-4025): the rows of the model run stamped before the current hour are left out, and the
#: `message` says which `timestamp` window asks for them. Only a tool's answer is cut so; the REST API, the command
#: line and the library answer the whole run. The `message` is the note, which for a CSV is the
#: `X-Wetterdienst-Forecast-From-Now` header too
FORECAST_FROM_NOW = "forecast-from-now"

#: the code of the warning a search by place (`rank`, `distance`, a bounding box, and so `interpolate` and `summarize`
#: by a point) carries on a network whose source gives its stations no position (`dwd/pollen`, GH-4088): the answer is
#: empty by the nature of the network, not because no station is near, and the `message` names the way to find them,
#: by name or id. Not told for a search by name or id
POSITIONS_UNAVAILABLE = "positions-unavailable"

#: the code of the warning that names the stations whose file the provider read from its secondary source because the
#: first one failed (`noaa/ghcn`, GH-4230: NCEI's by_station files, then the AWS mirror, whose files of some stations
#: are older): the answer holds the values of the mirror, which may lack the most recent days. One for the request,
#: with the number of stations and the first of them (`note_source_fallback`); a 429 is never one
SOURCE_FALLBACK = "source-fallback"

#: the code of the warning that tells a selection was cut by the window (`model.station_window`, GH-4426): the stations
#: whose list ends more than the lag before the window (366 days, 732 for annual data) or begins after it are not read,
#: and the answer holds none of their rows. It says how many, and names the first ten. Not told for a `rank` or a
#: `name`, which the rule does not cut, nor for stations named by id, which its end does not cut
STATIONS_OUTSIDE_WINDOW = "stations-outside-window"

#: the code of the warning a values answer carries when its walk ran to its end and read no station (GH-4510): every
#: station of the selection was left out because its list begins after the window (named by id, a `rank`, ECCC, whose
#: list start says nothing), or the selection holds no station (a name, a box, a distance, a region or an SQL filter
#: matching none). The answer has no rows because of that, not because the request failed. Not told where
#: `stations-outside-window`, `unknown-station` or `positions-unavailable` already explains it, nor for an estimate
#: (`interpolate`, `summarize`)
NO_STATION_READ = "no-station-read"

#: the code of the warning a REST or MCP answer of `values` or `statistics` carries when the request ran out of time
#: and is answered with what was read instead of a 504 (`model/partial_answer.py`, GH-4676): it says how many of how
#: many stations were read, names the stations not read as the `stations=` that asks for them next, and, for rows that
#: `sort`/`first` chose or groups that `statistics` ranks, that they are the best of the stations read. The
#: `stations` member is the stations that ask names. Only a request that was held to a timeout and read a station is
#: one; the library and the command line have no deadline, and a request that read none is the 504 as before. The
#: `message` is also the header `X-Wetterdienst-Timeout-Partial`, for a CSV has no block to carry it
TIMEOUT_PARTIAL = "timeout-partial"

#: the code of the warning an estimate (`interpolate`, `summarize`) carries for a parameter that no station of its
#: dataset with a record in the window is within the distance of (GH-4548): the answer has no rows for it because the
#: ranking finds nothing inside the radius, which is read off the station list before any value is read. The `message`
#: names the distance and the option that set it, the nearest station with a record in the window and how far it is
#: (not that it holds the parameter, which the list does not say), and the value of the option that reaches it; where
#: no station of the list has a record in the window, or the distance is the option times a factor of 0, it says that
#: and suggests no distance. Every surface ranks only the stations whose list record reaches the window (GH-4557),
#: so a station in reach whose record ended before it is neither counted nor named (ECCC's list is not cut). Not told
#: for a parameter whose stations are in reach and hold no value (the answer is empty for another cause), nor where
#: `positions-unavailable` explains it
NO_STATION_WITHIN_DISTANCE = "no-station-within-distance"

#: the code of the warning an `interpolate` carries for a parameter whose stations in reach, or those of them that
#: gave a value, do not surround the point (GH-4548): the answer holds a row for each timestamp, all null, which is no
#: "no station in reach". Not told where they surround it at some time (the nulls are gaps then), nor for `summarize`
POINT_NOT_SURROUNDED = "point-not-surrounded"

#: the code of the warning an estimate (`interpolate`, `summarize`) carries for a parameter it does not estimate
#: (GH-4768): the parameter is not one of the list of that estimate (`interpolatable_parameters`, or the wider
#: `summarizable_parameters` of a summary, GH-4812: a category such as `precipitation_form` is left out of an
#: interpolation only, a water temperature of both), so the walk leaves it out and the answer has no rows for it, or is
#: empty, before any station is ranked, where every parameter asked for is one. One warning for the request names
#: every such parameter and points to `stations` and then `values`, which serve any parameter. Told for a parameter
#: that is no value to estimate, never for one that has no station in reach (`no-station-within-distance`)
PARAMETER_NOT_ESTIMATED = "parameter-not-estimated"


class SkipCause(Enum):
    """Why a provider let a file go (`note_skipped_download`), which decides what `file-skipped` advises.

    Each member holds the clause the warning gives for it (`reason`), the noun of the grouped advice (`noun`, as
    `source-data-left-out` words it) and whether the cause can heal (`may_heal`): a download that failed, a file
    withdrawn since the listing, an error page or an empty body and a directory found empty may be back, so asking
    again is worth it; a download refused (for its size, its time, an unannounced compression, an off-host redirect, or
    a request the server turns down for good) and a file that would not parse mostly stay as they are, and a caller who
    retries them gets the same.
    """

    #: the download failed (a reset, a timeout, a 5xx, a 408 or 425; not a 429, which no provider lets go: it is the
    #: `ProviderRateLimitError`, GH-4053)
    FAILED = ("the download failed", "a failed download", True)
    #: the file the listing named is not on the server (a 404)
    WITHDRAWN = ("the file was gone", "a withdrawn file", True)
    #: a body that is no answer: a maintenance or error page, a server-side exception report, an empty 200
    MAINTENANCE = ("an error page or an empty body came in its place", "an error page or an empty answer", True)
    #: the directory that was to list the files came back empty or missing
    EMPTY_DIRECTORY = ("the directory was found empty", "an empty directory", True)
    #: the download was refused, and would be again: too large, too slow, compressed while its name says it is not, an
    #: off-host redirect, or a request the server turns down for good (a 4xx other than 404, 408, 425 and 429, and an
    #: exception report that names a request error)
    REFUSED = ("the download was refused", "a refused download", False)
    #: the file arrived and would not parse, or held what the reader cannot use
    UNPARSEABLE = ("it would not parse", "a file that would not parse", False)
    #: the file arrived and was read, and holds nothing of the station: a place or region the source has renamed or
    #: dropped (`dwd/uvi`'s table names a place and `dwd/pollen`'s a region that the file no longer lists)
    NO_FORECAST = ("the file holds no forecast of it", "a file with no forecast of the station", False)

    def __init__(self, reason: str, noun: str, may_heal: bool) -> None:  # noqa: FBT001
        """Keep the clause of the warning, the noun of the advice and whether the cause can heal."""
        self.reason = reason
        self.noun = noun
        self.may_heal = may_heal


def _joined(phrases: Sequence[str], conjunction: str = "and") -> str:
    """Join phrases as prose: `a`, `a and b`, `a, b and c`."""
    if len(phrases) <= 1:
        return "".join(phrases)
    return f"{', '.join(phrases[:-1])} {conjunction} {phrases[-1]}"


def tell_skip_causes(causes: Iterable[SkipCause]) -> str:
    """Give why files were let go, as a clause of `file-skipped`: `the download failed or it would not parse`."""
    wanted = set(causes)
    return _joined([cause.reason for cause in SkipCause if cause in wanted], "or")


def advise_on_skip_causes(causes: Iterable[SkipCause]) -> str:
    """Give what a caller can do about files let go for `causes`, as `file-skipped` says it.

    Only the causes that can heal are told to try again later. A refused download or a file that would not parse
    mostly stays as it is, so the advice is to report it to the provider; where both kinds occurred the two are
    grouped as the warning of an estimate (`source-data-left-out`) groups them, naming the causes that occurred.
    """
    wanted = set(causes)
    healing = [cause.noun for cause in SkipCause if cause in wanted and cause.may_heal]
    lasting = [cause.noun for cause in SkipCause if cause in wanted and not cause.may_heal]
    if not lasting:
        return "Try again later."
    if not healing:
        return (
            f"{_joined(lasting).capitalize()} is unlikely to change, so trying again will not help; if it keeps "
            "happening, report it to the provider."
        )
    return (
        f"{_joined(healing).capitalize()} may be back later, so try again; {_joined(lasting)} mostly stays as it is, "
        "and is worth reporting to the provider."
    )


#: the parameters a warning names while a walk collects one station (`collecting`), which the response warnings of
#: the request cannot tell where nothing is recorded (the library as a library)
_NAMED: ContextVar[set[str] | None] = ContextVar("wetterdienst_named_parameters", default=None)
_RECORDED: ContextVar[list[ResponseWarning] | None] = ContextVar("wetterdienst_response_warnings", default=None)
#: how many stations a counted warning names, with the count at each; the others are told as `and N more stations`
#: (a request for a hundred stations must not make the warning a hundred names long)
COUNTED_STATIONS_LISTED = 5


@dataclass
class _Counted:
    """What a warning that counts something across the request has added up: the total, the details, the stations."""

    message: str
    count: int = 0
    #: the count by detail (`{details}` in the message, as `range 3, stuck 2`)
    details: dict[str, int] = field(default_factory=dict)
    #: the count at each station that has one, in the order the walk read them: the station's name (or None) and count
    stations: dict[str, tuple[str | None, int]] = field(default_factory=dict)

    def text(self) -> str:
        """Give the message with the total, the details and where (`{count}`, `{details}`, `{where}`)."""
        return self.message.format(count=self.count, details=tell_details(self.details), where=self._where())

    def listed(self) -> list[str]:
        """Give the ids of the stations the message names."""
        return list(islice(self.stations, COUNTED_STATIONS_LISTED))

    def _where(self) -> str:
        """Give `, at 01975 Hamburg-Fuhlsbüttel (18), 01048 (3) and 95 more stations`, or nothing without a station.

        The first stations of the walk with their count, as many as `COUNTED_STATIONS_LISTED`, and then how many more
        there are: the total is in front of it, and the stations that are not named add up to the rest.
        """
        if not self.stations:
            return ""
        named = [
            f"{station} {name} ({number})" if name and name != station else f"{station} ({number})"
            for station, (name, number) in islice(self.stations.items(), COUNTED_STATIONS_LISTED)
        ]
        rest = len(self.stations) - len(named)
        if rest:
            named.append(f"{rest} more station{'' if rest == 1 else 's'}")
        return f", at {_joined(named)}"


#: the warnings that count something across the whole request, by code
_COUNTED: ContextVar[dict[str, _Counted] | None] = ContextVar("wetterdienst_counted_warnings", default=None)


#: what a provider tells when it reads the file of the station being collected from its secondary source because the
#: first one failed (`note_source_fallback`): the cause, the name of the primary and of the secondary, set like
#: `_SKIPPING`
_FELL_BACK: ContextVar[Callable[[SkipCause, str, str], None] | None] = ContextVar(
    "wetterdienst_fell_back", default=None
)
#: what a provider tells when it lets a file of the station being collected go (`note_skipped_download`): set by the
#: walk of the values around the collection of one station, and `None` outside it
_SKIPPING: ContextVar[Callable[[bool, SkipCause], None] | None] = ContextVar("wetterdienst_skipping", default=None)
#: what a provider tells when it leaves the rows of another window out of the station being collected
#: (`note_left_out`), set like `_SKIPPING`
_LEFT_OUT: ContextVar[Callable[[str, int, str, bool], None] | None] = ContextVar("wetterdienst_left_out", default=None)


class _OpenWindowNote(Protocol):
    """What `ParameterRows` takes for the values of a window that had not closed: the flags go by keyword."""

    def __call__(
        self, parameter: str, count: int, closes: datetime | None, *, returned: bool, completed_by: str | None
    ) -> None: ...


#: what a provider tells when the station being collected has values of a window that had not closed
#: (`note_open_window`), set like `_SKIPPING`
_OPEN_WINDOW: ContextVar[_OpenWindowNote | None] = ContextVar("wetterdienst_open_window", default=None)


@contextmanager
def collecting(
    note: Callable[[bool, SkipCause], None],
    named: set[str] | None = None,
    left_out: Callable[[str, int, str, bool], None] | None = None,
    open_window: _OpenWindowNote | None = None,
    fell_back: Callable[[SkipCause, str, str], None] | None = None,
) -> Generator[None]:
    """Have `note` told what a provider lets go while the block runs, which is the collection of one station.

    The `parameter` of every warning raised meanwhile is added to `named`, for a walk that must not say again what
    another warning has said of a parameter (`parameter-without-rows` after `parameter-ended`): the warnings of the
    request are not kept outside a response, but the log lines are written all the same, and would repeat. Both are
    the block's alone, so that walks that overlap (interleaved, or one in the other's collection) keep to their own.
    `left_out` is told the rows of another window that the provider left out (`note_left_out`), `open_window` the
    values of a window that had not closed (`note_open_window`), `fell_back` the station whose file was read from the
    secondary source of the provider (`note_source_fallback`).
    """
    falling = _FELL_BACK.set(fell_back)
    skipping = _SKIPPING.set(note)
    watching = _NAMED.set(named)
    leaving = _LEFT_OUT.set(left_out)
    opening = _OPEN_WINDOW.set(open_window)
    try:
        yield
    finally:
        _FELL_BACK.reset(falling)
        _OPEN_WINDOW.reset(opening)
        _LEFT_OUT.reset(leaving)
        _NAMED.reset(watching)
        _SKIPPING.reset(skipping)


def note_left_out(parameter: str, count: int, because: str, *, source_holds: bool = True) -> None:
    """Tell that the provider left `count` dates of `parameter` out of the station being collected: another window's.

    For a source whose value for a date is not of the window the parameter is, so that the date is left out, as a
    value of another window under this parameter's name would be wrong, and the answer then has no row for it:
    `OTHER_WINDOW_LEFT_OUT` says so once the walk is over (`ParameterRows.warn`), which is the difference to a
    parameter the source holds nothing of (`parameter-without-rows`, which does not name a parameter this was told
    of). Two kinds of source do that, which the message tells apart by ``source_holds``:

    - the source holds more than one series of a parameter that differ in the window they sum or extremise and the
      provider returns one (Frost's `PT6H` and `PT18H` precipitation, `PT0H` and `PT18H` temperature extremes, `PT0H`
      and `PT6H` mean temperature): a date that only the other series has is left out, and the source does have
      values for it (``source_holds`` true, the default);
    - the source holds only part of the window (the Met Office's daily temperature is the 24 hours ending 09Z, and a
      day with one of its two 12 hour halves and no 24 hour row has no value of that window): the source has no value
      of the window for the date (``source_holds`` false).

    ``parameter`` is `resolution/dataset/parameter`, ``because`` says which series or half was left out and which
    window is returned, as a clause of the warning. Nothing happens outside the collection of a station.
    """
    note = _LEFT_OUT.get()
    if note is not None and count > 0:
        note(parameter, count, because, bool(source_holds))


def note_open_window(
    parameter: str, count: int, closes: datetime | None, *, returned: bool, completed_by: str | None = None
) -> None:
    """Tell that `count` values of `parameter` at the station being collected are of a window that had not closed.

    For a source that serves the value of a period that is still going on and does not mark it (Frost: the day's
    extreme, sum or mean before the window ends, the month so far; DMI: the day, the month and the year so far): a
    daily value of it is a partial extreme, sum or mean that comes back looking like the day's. ``returned`` is
    whether the provider handed the values over (marked in their `quality_flags`) or left them out of the answer.
    `WINDOW_NOT_CLOSED` says so once the walk is over (`ParameterRows.warn`), with the number of values and the time
    the earliest window closes, ``closes``, which is UTC. A parameter whose values were left out is no "the source has
    no values" (`parameter-without-rows`).

    A window that no clock closes is the second kind (``completed_by``, ``closes`` None): the source holds part of it,
    or none, and the rest comes with an event, which the warning names in the provider's words (the Met Office's day
    stamped 1 January after the last MIDAS Open release, whose 09-21Z half ending 21:00 on 31 December is in it and
    whose 21-09Z half comes with the next release, as does the 24 hour row of a station that reports one a day). The
    provider words the event without a date it does not know, and such a value is always left out (``returned``
    false): the library has no mark for a value that is half of its window.

    ``parameter`` is `resolution/dataset/parameter`. Nothing happens outside the collection of a station.
    """
    if (closes is None) == (completed_by is None):
        msg = "a window is closed by a time (`closes`) or completed by an event (`completed_by`), and by one of them"
        raise ValueError(msg)
    if completed_by is not None and returned:
        msg = "the value of a window that an event has yet to complete is left out (`returned` is false)"
        raise ValueError(msg)
    note = _OPEN_WINDOW.get()
    if note is not None and count > 0:
        note(parameter, count, closes, returned=returned, completed_by=completed_by)


def source_fallback_message(
    where: str, *, many: bool, primary: str, secondary: str, causes: Iterable[SkipCause]
) -> str:
    """Word the warning `source-fallback`: which files were read from the secondary source, why, and what it costs.

    ``where`` names the stations as the warning lists them (`station X`, `3 stations, the first 10 of them ...`),
    ``primary`` and ``secondary`` the two sources as the provider names them. The advice follows the causes, as
    `file-skipped`'s does: a failure that can heal is told to be tried again later, a refusal is not.
    """
    what = f"The files of {where} were" if many else f"The file of {where} was"
    return (
        f"{what} not read from {primary} ({tell_skip_causes(causes)}) and come{'' if many else 's'} from "
        f"{secondary} instead, whose files may be older: the most recent days of "
        f"{'these stations' if many else 'this station'} may be missing. {advise_on_skip_causes(causes)}"
    )


def note_source_fallback(station_id: str, cause: SkipCause, *, primary: str, secondary: str) -> None:
    """Tell that the provider read the file of the station being collected from its secondary source, and why.

    For a provider with a second source for the same files that may be older (`noaa/ghcn` `daily`: NCEI, then the AWS
    mirror, GH-4230). The walk tells the stations once it is over (`ParameterRows.warn`, `EstimateLeftOut.warn`):
    one `source-fallback` warning for the request with their number and the first of them, and a station read so is
    not one `parameter-without-rows` and `station-without-rows` say the source holds nothing for, as the secondary's
    file may simply end earlier than the primary's. Outside a walk (a provider's reader called by itself) there is
    nothing to tell it to, and the warning is raised at once for the station. ``cause`` is why the primary was not read.
    """
    note = _FELL_BACK.get()
    if note is not None:
        note(cause, primary, secondary)
        return
    warn_response(
        logging.getLogger(__name__),
        SOURCE_FALLBACK,
        source_fallback_message(
            f"station {station_id}", many=False, primary=primary, secondary=secondary, causes=[cause]
        ),
        stations=[station_id],
    )


def note_skipped_download(cause: SkipCause, *, whole_request: bool = False) -> None:
    """Tell that the provider let a file go and answers without it: a station's readings may be missing for that.

    For the places where a provider gives up on a file it expected to be there and goes on with the others: a
    download that failed for good (a refusal, a file withdrawn since the listing, a timestamp not published), a body
    that is an error in the guise of an answer (a maintenance page, an exception report), a file that would not
    parse. The station being collected is then no evidence that the source holds nothing, and
    `parameter-without-rows` does not count it (`whole_request` for a file that every station of the request is read
    from). ``cause`` is why (`SkipCause`), which `file-skipped` words its advice by. It is required: a call that left
    it out would send a caller to retry what cannot heal.

    Not for an answer that says there is nothing (a 404 for a station that does not report the parameter, Frost's
    412), nor for a download that failed and was made again with success. Nothing happens outside the collection of
    a station.

    What is told is the other side of that: once the walk is over, `file-skipped` names the stations whose file was
    let go (`ParameterRows.warn`), one warning for the request. A provider that lets a file go without calling this
    says nothing.
    """
    note = _SKIPPING.get()
    if note is not None:
        note(whole_request, cause)


#: what was said of the request before its handler began its record, such as an old query parameter that was read
_CARRIED: ContextVar[tuple[ResponseWarning, ...]] = ContextVar("wetterdienst_carried_warnings", default=())


def carry_warnings(warnings: Sequence[ResponseWarning]) -> None:
    """Have the next `begin_response` of this context start with `warnings`."""
    _CARRIED.set(tuple(warnings))


def begin_response() -> None:
    """Start recording the warnings of the request being served, forgetting those of an earlier one.

    Whatever served the request before is forgotten too: the lists belong to the context the request runs
    in, which is a thread of the server for each request and the process for the command line. What was carried to
    the request (`carry_warnings`) begins the record.
    """
    _RECORDED.set([*_CARRIED.get()])
    _COUNTED.set({})


@contextmanager
def fresh_response() -> Generator[None]:
    """Begin a response of its own for the length of the block, and put back what was there after it.

    For a call of the library that tells its warnings in a text of its own (`get_glossary_compact`,
    `get_issues_compact`): it forgets those of an earlier response as `begin_response` does, and leaves none behind
    for the next call, which would otherwise join this record and carry its warnings (GH-4895).
    """
    recorded = _RECORDED.set([])
    counted = _COUNTED.set({})
    try:
        yield
    finally:
        _COUNTED.reset(counted)
        _RECORDED.reset(recorded)


class _Call:
    """What one call of the library has told: the warnings of its `seed`, then those told while it ran.

    The call keeps a record of its own, fed beside the response's (`record_response_warning`,
    `count_response_warning`), so that where a response is going on (REST, a command, `begin_response`) the result of a
    call carries what that call told and not what an earlier call of the same response did, whether or not the
    response's own record already had it (GH-4895). A counted warning is the count the call added, in the call's own
    first message.
    """

    def __init__(self, seed: Sequence[ResponseWarning]) -> None:
        self.recorded: list[ResponseWarning] = []
        for warning in seed:
            if warning not in self.recorded:
                self.recorded.append(warning)
        self.counted: dict[str, _Counted] = {}

    def warnings(self) -> list[ResponseWarning]:
        """Give the warnings of the call, as they stand."""
        return [*self.recorded, *(_counted_warning(code, entry) for code, entry in self.counted.items())]


#: the calls of the library that are running in this context, outermost first: each is told what is recorded
_CALLS: ContextVar[tuple[_Call, ...]] = ContextVar("wetterdienst_calls", default=())


@contextmanager
def recording(seed: Sequence[ResponseWarning] = ()) -> Generator[_Call]:
    """Record the warnings of what is done inside, for the call of a library that is no request.

    The call yielded has the warnings told inside the block (`warnings()`, read inside), after those of the `seed`
    (what the step before this one said, as the stations a values walk reads). Where a response is being recorded (a
    REST request, a command, `begin_response`) the response's record is left as it is and also has them. Otherwise the
    block has a record of its own, forgotten at the end, so that the library keeps no state between two calls.
    """
    call = _Call(seed)
    calls = _CALLS.set((*_CALLS.get(), call))
    if _RECORDED.get() is not None:
        try:
            yield call
        finally:
            _CALLS.reset(calls)
        return
    recorded = _RECORDED.set([*call.recorded])
    counted = _COUNTED.set({})
    try:
        yield call
    finally:
        _COUNTED.reset(counted)
        _RECORDED.reset(recorded)
        _CALLS.reset(calls)


def warnings_of(held: Sequence[ResponseWarning]) -> list[ResponseWarning]:
    """Give the warnings of a `metadata` block as they stand: those of the response that is still going on, else `held`.

    The block of an answer read inside the request it was made in (a REST answer, a command) is told with that
    request's record, which is longer than what the result held when it was made: a count that grew, a warning of the
    answer itself. It is the response's, as `recorded_warnings()` is; the `warnings` of a result are those of the call
    that made it. One read after the call (the library as a library) has the warnings it was given.
    """
    return recorded_warnings() if _RECORDED.get() is not None else list(held)


def records_warnings(
    seed: Callable[[_S], Sequence[ResponseWarning]] | None = None,
) -> Callable[[Callable[Concatenate[_S, _P], _R]], Callable[Concatenate[_S, _P], _R]]:
    """Make a method that returns a result record its warnings and give the result what was said (GH-4895).

    The result is replaced by a copy with its `warnings` set to those of this call alone (`recording`), the warnings
    of the `seed` first, also where a response is going on and has told more before: `seed(self)` is what the object
    the method is called on knows of the response it belongs to, a values walk's stations, say. A result without a
    `warnings` field is returned as it is.
    """

    def decorate(method: Callable[Concatenate[_S, _P], _R]) -> Callable[Concatenate[_S, _P], _R]:
        @wraps(method)
        def recorded(self: _S, *args: _P.args, **kwargs: _P.kwargs) -> _R:
            with recording(seed(self) if seed is not None else ()) as call:
                result = method(self, *args, **kwargs)
                warnings = call.warnings()
            if is_dataclass(result) and "warnings" in getattr(result, "__dataclass_fields__", {}):
                # `replace` takes a dataclass instance, which `is_dataclass` narrows to the type, not the instance
                return replace(result, warnings=warnings)  # ty: ignore[invalid-argument-type]
            return result

        return recorded

    return decorate


def count_response_warning(
    code: str,
    count: int,
    message: str,
    *,
    details: dict[str, int] | None = None,
    station: str | None = None,
    station_name: str | None = None,
) -> None:
    """Add `count` to the warning `code` of the request being served, whose `message` has `{count}` for the total.

    For what happens many times in a request, once for each station: the answer tells it once, with the sum.
    `details` splits the count by a reason (the check that rejected a value), summed the same way, and a `message`
    with `{details}` tells it, largest first. `station` is the station the count is of, and `station_name` its name
    where it is at hand, which is the source's text and is cleaned of control characters and cut here (`shown_text`):
    a `message` with `{where}` tells the first stations with their counts (`, at 01975 Hamburg (18), 01048 (3) and 95
    more stations`, GH-4424), which the answer's `stations` lists too. Nothing is recorded outside a request.
    """
    counted = _COUNTED.get()
    if counted is None or count <= 0:
        return
    for into in (counted, *(call.counted for call in _CALLS.get())):
        entry = into.setdefault(code, _Counted(message))
        entry.count += count
        for detail, number in (details or {}).items():
            entry.details[detail] = entry.details.get(detail, 0) + number
        if station is not None:
            known_name, known = entry.stations.get(station, (None, 0))
            entry.stations[station] = (shown_text(station_name) if station_name else known_name, known + count)


def warn_response(
    log: logging.Logger,
    code: str,
    message: str,
    *,
    level: int = logging.WARNING,
    parameter: str | None = None,
    stations: Sequence[str] | None = None,
    next_request: NextRequest | None = None,
) -> None:
    """Log `message` as `log` does at `level`, and record it under `code` for the answer of the request being served.

    A warning about one `parameter` and its `stations` carries them as members beside the code and the message.
    A warning recorded twice, as an estimate asks the same stations for each parameter, is told once.
    """
    log.log(level, message, extra={RESPONSE_WARNING_RECORD: code})
    record_response_warning(code, message, parameter=parameter, stations=stations, next_request=next_request)


def record_response_warning(
    code: str,
    message: str,
    *,
    parameter: str | None = None,
    stations: Sequence[str] | None = None,
    next_request: NextRequest | None = None,
) -> None:
    """Record the warning `code` for the answer of the request being served, and write nothing to a log.

    `warn_response` is this and the log line. A message that holds what the requester asked for and is no business of
    the server's log (the point of a request for the warnings of a place, GH-4019) is recorded with this, the log line
    being the caller's own, a fixed text: the answer, which is the requester's own, keeps the full `message`, and no
    path leads from `message` to a logger.
    """
    named = _NAMED.get()
    # not the warning of this very code, which is raised after a walk, and must not silence another one
    if named is not None and parameter is not None and code != PARAMETER_WITHOUT_ROWS:
        named.add(parameter)
    recorded = _RECORDED.get()
    warning: ResponseWarning = {"code": code, "message": message}
    if parameter is not None:
        warning["parameter"] = parameter
    if stations is not None:
        warning["stations"] = list(stations)
    if next_request is not None:
        warning["next"] = next_request
    if recorded is not None and warning not in recorded:
        recorded.append(warning)
    for call in _CALLS.get():
        if warning not in call.recorded:
            call.recorded.append(warning)


def log_counted_warnings(log: logging.Logger) -> None:
    """Log each warning that counts something across the request, once, with its total, as the command line does.

    `warn_response` logs as it records, but a counted warning (`count_response_warning`: the values a check rejected,
    the markers of the source, the calms) is only added up for the answer's `metadata`, and a CSV or a file target has
    no place for that block. The command line calls this when the walk is over, so that what it says is the whole
    count, in one line each, marked as `warn_response` marks its lines (`RESPONSE_WARNING_RECORD`, which `--quiet`
    lets through). A library call and a REST answer carry the same counts in `warnings` and log nothing here.
    """
    for code, entry in (_COUNTED.get() or {}).items():
        log.warning(entry.text(), extra={RESPONSE_WARNING_RECORD: code})


def recorded_warnings() -> list[ResponseWarning]:
    """Give the warnings recorded since `begin_response`, in the order they were raised, the counted ones last."""
    counted = [_counted_warning(code, entry) for code, entry in (_COUNTED.get() or {}).items()]
    return [*(_RECORDED.get() or []), *counted]


def _counted_warning(code: str, entry: _Counted) -> ResponseWarning:
    """Make the warning of a count: its text, and the stations the text names, as the other warnings carry them."""
    warning = ResponseWarning(code=code, message=entry.text())
    if entry.stations:
        warning["stations"] = entry.listed()
    return warning


def tell_details(details: dict[str, int]) -> str:
    """Give the counts by reason as `range 3, stuck 2`: the largest first, ties by name."""
    return ", ".join(
        f"{detail} {number}" for detail, number in sorted(details.items(), key=lambda item: (-item[1], item[0]))
    )
