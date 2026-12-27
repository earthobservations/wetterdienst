# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which of the parameters a request names the source held no values for (GH-3539).

A request for a parameter at a station that has none of it is answered with a header and no rows, which is what the
source holds (Los Angeles has no `TX` in MOSMIX, Paris no `tx24` in the synop reports) and reads exactly like a
request that failed. `ParameterRows` watches the walk of `TimeseriesValues.query` and, when it is over, says so by a
`parameter-without-rows` warning that names the parameter and the stations, so that a caller knows that the request
did not fail and that what it asked for is not in the source at the moment. A monthly or annual parameter whose window
lies inside one month or year is told otherwise (`_period_without_a_stamp`, GH-4910): the answer is empty whatever the
source holds, as such a value is dated at the first moment of its period, and the message names the period to ask.

When it fires, for each parameter of the request:

- a parameter asked for by its name (`resolution/dataset/parameter`) has a warning when no station of the answer has a
  row of it in the window, and not when any one has. The stations named are the ones the walk read.
- a dataset asked for whole (`resolution/dataset`) has a warning only when no station has a row of any parameter of it.
  A dataset that has rows is not told parameter by parameter: that would be dozens of lines about what the source
  does not hold for one of its stations.
- one warning for each parameter or dataset, with all its stations, not one for each station.

A row is a row of the answer, so a parameter whose readings were all null and left with `drop_nulls` has none. A station
counts only for the datasets its index lists it for, and only if the window reaches its record (`start_timestamp`),
and one skipped for having too few readings (`min_coverage`) had rows.

It is not told where it would say what is not so:

- the walk was not read to its end, or the request failed and raised;
- a station whose file the provider let go (`note_skipped_download`) is not one of the stations it names, as its
  missing values may be missing for that: the other stations still count, and where none is left nothing is said;
- a parameter another warning already names (`parameter-ended`);
- a parameter whose values the provider left out because they are of another window (`note_left_out`): the source has
  values of another series for them (`metno/frost`) or only part of the window (`metoffice/observation`), and
  `other-window-left-out` says which, once, with the stations and the dates, for the dataset asked for whole as for
  the parameter asked for by its name;
- a parameter whose values the provider left out because their window had not closed when the request was served
  (`note_open_window`, `returned` false): the source has them, or has half of the window and the next release the
  rest (`metoffice/observation`'s 1 January), and `window-not-closed` says so, once, with the stations and the
  number of values.

What it says is limited to what is known: the window, and what narrowed the request (`periods`, a run, a lead time,
for the datasets they narrowed). It says nothing of the source being behind for a window that reaches the present:
the library cannot tell a source that is late from one that never reports the parameter (Paris `tx24`), and a
hint of the first invites the retry the warning is there to stop.

The stations whose file the provider let go are told by a `file-skipped` warning (GH-3552), one for the request, which
does invite the retry: what is missing there may well be there later. The stations `parameter-without-rows` leaves
out are those, so it does not repeat `file-skipped`. Which stations it names:

- every station whose file was let go (every collected station for a file all of them are read from), whether the
  station came back empty or `min_coverage` dropped it below its threshold: it is missing for the failure, not for
  lack of
  data, and a station may carry `station-skipped` besides, for a different cause;
- except the stations a rank walk (`filter_by_rank`) passed over for the next ones, when it filled its `rank`: the
  answer holds as many stations as were asked for, and the ones replaced are not a gap in it. A rank walk that ends
  short (an outage that emptied most of the candidates) names them all.

A request that names its stations by id (`stations=`, `filter_by_station_id`) has a third warning,
`station-without-rows` (GH-3828): the ids that returned no rows while other stations of the request did.
Its message names the window and what narrowed the request, as `parameter-without-rows` does, and does not say what
the other stations have: at least one returned rows, and the stations named had none.

- It is told for that selection alone (a point, a box, a name or a rank has empty stations as the ordinary case, and a
  ranked walk stops early), after a walk read to its end, so that a station never read is never named.
- The stations are in the order of the walk, capped as the other warnings cap theirs. Where it names stations that were
  not read too (the last bullet), the ones read come first, then the others, under one cap of ten.
- A station is named when the answer holds none of its rows: the source holds no readings of it in the window, or all
  of them were null and `drop_nulls` left them out (with `drop_nulls=False` the
  station has rows).
- It leaves out the stations another warning explains, those of `file-skipped`, `station-skipped`,
  `other-window-left-out` (the source holds values of them, of another series, or only part of the window) and
  `window-not-closed` (of a window that had not closed, left out), and the ones with
  a row of any requested parameter (a parameter with no row at a station that has others is `parameter-without-rows`'s,
  if no station has it).
- Nothing is told where every station is empty, which `parameter-without-rows` tells where it can, nor for an id the
  network has no station for (`unknown-station`).
- A named station the walk does not read, its list beginning after the window (GH-4522), is named too, with that
  reason, where at least one station was read, with rows or not. Where none was read `no-station-read` names them, and
  a station is never named by both. The message says how many of each kind, and names those among the first ten.

An estimate (`interpolate`, `summarize`) reads the stations around a point as candidates and none of the above applies
to it: a station without a parameter is the ordinary case, and a walk that stops once it has enough stations never
reaches `warn`. What its walk left out at the stations it read is told by `EstimateLeftOut`, as one
`source-data-left-out` warning for the answer, with the cause and how many stations (GH-3848).
"""

from __future__ import annotations

import datetime as dt
import functools
import logging
import re
from typing import TYPE_CHECKING

from wetterdienst.metadata.period import Period
from wetterdienst.model.metadata import ParameterModel
from wetterdienst.util.response_warnings import (
    FILE_SKIPPED,
    OTHER_WINDOW_LEFT_OUT,
    PARAMETER_WITHOUT_ROWS,
    SOURCE_DATA_LEFT_OUT,
    SOURCE_FALLBACK,
    STATION_WITHOUT_ROWS,
    WINDOW_NOT_CLOSED,
    advise_on_skip_causes,
    collecting,
    source_fallback_message,
    tell_details,
    tell_skip_causes,
    warn_response,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from contextlib import AbstractContextManager

    import polars as pl

    from wetterdienst.model.metadata import DatasetModel
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.util.response_warnings import SkipCause

log = logging.getLogger(__name__)

#: how many stations the warning lists; a request for a whole network that holds none of a parameter has hundreds
MAX_STATIONS_LISTED = 10

#: the phrase of `_narrowed_by` that names the periods asked for, of which each dataset of a request may give a set
_PERIODS_PHRASE = re.compile(r"the periods asked for \((.+)\)")


def _window(start: dt.datetime | None, end: dt.datetime | None) -> str:
    """Write the window as days where it is whole days of UTC, else as the minutes of its ends, and nothing if none."""
    if start is None or end is None:
        return ""
    start, end = start.astimezone(dt.UTC), end.astimezone(dt.UTC)
    if (start.hour, start.minute) == (0, 0) and (end.hour, end.minute) == (23, 59):
        if start.date() == end.date():
            return f" on {start:%Y-%m-%d}"
        return f" from {start:%Y-%m-%d} to {end:%Y-%m-%d}"
    return f" from {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC"


#: what a month and a year are called and how a window of one is written (`2023-06`, `2023`), by resolution: a value of
#: either is dated on the first moment of its period, whichever provider it comes from (`tests/provider/timestamps.py`)
_PERIODS = {"monthly": ("a monthly", "month", "%Y-%m"), "annual": ("an annual", "year", "%Y")}


def _period_without_a_stamp(
    resolution: str, start: dt.datetime | None, end: dt.datetime | None
) -> tuple[str, str, str, bool] | None:
    """Name the month or year a window lies in, if it holds no moment a value of the resolution is dated at (GH-4910).

    A monthly or annual value is dated at the first moment of its period (00:00 UTC on its first day), and the core
    keeps it only if that moment is in the window. A window that touches two periods holds the first moment of the later
    one, so one that holds none lies inside one period, and that period, asked for as the `timestamp`, is the window
    that can return its value. Gives the value as the message names it (`a monthly`), what the period is called
    (`month`), how it is written as a window (`2023-06`) and whether the period is still running (the source may not
    hold its value yet), or None for another resolution, a window that holds the moment, a request without a window and
    a period that has not begun (the source cannot hold a value of it).
    """
    period = _PERIODS.get(resolution)
    if period is None or start is None or end is None:
        return None
    start, end = start.astimezone(dt.UTC), end.astimezone(dt.UTC)
    first = dt.datetime(start.year, start.month if resolution == "monthly" else 1, 1, tzinfo=dt.UTC)
    now = dt.datetime.now(dt.UTC)
    if first >= start or first > now:
        return None
    year, month = (start.year, start.month + 1) if resolution == "monthly" else (start.year + 1, 1)
    following = dt.datetime(year + (month - 1) // 12, (month - 1) % 12 + 1, 1, tzinfo=dt.UTC)
    if following <= end:
        return None
    return period[0], period[1], f"{first:{period[2]}}", following > now


def _end_text(end: dt.datetime) -> str:
    """Write the end of the window as a day where it is the end of one, else with its minutes."""
    end = end.astimezone(dt.UTC)
    if (end.hour, end.minute) in {(0, 0), (23, 59)}:
        return f"{end:%Y-%m-%d}"
    return f"{end:%Y-%m-%d %H:%M} UTC"


class ParameterRows:
    """What a walk over the stations of a request read, to tell what of the request has no rows in it."""

    def __init__(
        self,
        request: TimeseriesRequest,
        start: dt.datetime | None,
        end: dt.datetime | None,
        *,
        enabled: bool = True,
        asked: Sequence[str] | None = None,
        late: Sequence[str] = (),
        nulls_dropped: bool = True,
        left_out: EstimateLeftOut | None = None,
    ) -> None:
        """Hold the request's parameters and the window of the walk; `enabled` False reads nothing and says nothing.

        `asked` is the stations of a request that named them by id, in the order of the walk, and None for any other
        selection (`station-without-rows`); `late` is those of them the walk did not read because their list begins
        after the window (GH-4522), which `station-without-rows` names with that reason, apart from the ones read;
        `nulls_dropped` is whether the answer leaves rows without a value out
        (`drop_nulls` in the long shape), which a station named in it may have been emptied by. `left_out` is the
        tally of an estimate, told what each station collected lets go, whether `enabled` or not.
        """
        self._request = request
        self._enabled = enabled
        self._start = start
        self._end = end
        #: the stations the request named by id, and those the walk handed to the answer (`returned`) or told another
        #: warning of (`explained`: `station-skipped`, `other-window-left-out`)
        self._asked = None if asked is None else list(asked)
        self._late = [station for station in late if self._asked is not None and station in self._asked]
        self._nulls_dropped = nulls_dropped
        self._estimate = left_out
        self._returned: set[str] = set()
        self._explained: set[str] = set()
        #: the stations whose file the provider let go, in the order they came (a dict for the order): no evidence that
        #: the source holds nothing, and the stations `file-skipped` names
        self._skipped: dict[str, None] = {}
        #: why the provider let go the files of each station, and the file every station is read from, in the order the
        #: causes came (dicts for the order): what the advice of `file-skipped` is worded by
        self._skip_causes: dict[str, dict[SkipCause, None]] = {}
        self._skip_causes_of_all: dict[SkipCause, None] = {}
        #: the stations whose file was read from the provider's secondary source (`note_source_fallback`), and why,
        #: in the order they came, and the names of the two sources: what `source-fallback` tells. The secondary's file
        #: may end earlier than the primary's, so these stations say nothing of what the source holds
        self._fell_back: dict[str, dict[SkipCause, None]] = {}
        self._fallback_sources: tuple[str, str] | None = None
        #: the stations the walk collected, which a file that serves every station of the request was let go for
        self._collected: dict[str, None] = {}
        #: the candidates a rank walk passed over for the next one (an empty frame, or below `min_coverage`)
        self._passed_over: set[str] = set()
        #: whether the provider let go a file that every station of the request is read from
        self._skipped_all = False
        #: the parameters another warning named while the walk went on (`parameter-ended`)
        self._named: set[str] = set()
        #: the stations the walk read, by the dataset they were read for, in the order they came
        self._examined: dict[tuple[str, str], list[str]] = {}
        #: `(resolution, dataset, parameter)` of every row the walk found in the window
        self._with_rows: set[tuple[str, str, str]] = set()
        #: the dates a provider left out for the rows of another window (`note_left_out`), by parameter
        #: (`resolution/dataset/parameter`) and then by station, and the clause that says which series it was
        self._left_out: dict[str, dict[str, int]] = {}
        self._left_out_because: dict[str, str] = {}
        #: whether the source holds values for the dates of the parameter (another series) or none of its window
        self._left_out_held: dict[str, bool] = {}
        #: the values a provider found of a window that had not closed (`note_open_window`), by parameter and then by
        #: station, the earliest time a window of them closes, and whether the provider returned them (marked) or left
        #: them out
        self._open: dict[str, dict[str, int]] = {}
        self._open_closes: dict[str, dt.datetime] = {}
        self._open_returned: dict[str, bool] = {}
        #: for a window an event completes instead of a clock closing it, what completes it as the provider words it
        #: (`note_open_window`'s ``completed_by``), by parameter: it takes the place of the closing time
        self._open_completed_by: dict[str, str] = {}

    def examine(self, station_id: str, datasets: Iterator[DatasetModel] | list[DatasetModel]) -> None:
        """Note that the station is read for these datasets, which the station index lists it for."""
        if not self._enabled:
            return
        for dataset in datasets:
            stations = self._examined.setdefault((dataset.resolution.name, dataset.name), [])
            if station_id not in stations:
                stations.append(station_id)

    def collecting(self, station_id: str) -> AbstractContextManager[None]:
        """Watch the collection of one station for a file the provider lets go (`note_skipped_download`)."""

        def skipped(whole_request: bool, cause: SkipCause) -> None:  # noqa: FBT001
            if whole_request:
                self._skipped_all = True
                self._skip_causes_of_all[cause] = None
            else:
                self._skipped[station_id] = None
                self._skip_causes.setdefault(station_id, {})[cause] = None
            if self._estimate is not None:
                self._estimate.skipped(station_id, cause, whole_request=whole_request)

        def left_out(parameter: str, count: int, because: str, source_holds: bool) -> None:  # noqa: FBT001
            stations = self._left_out.setdefault(parameter, {})
            stations[station_id] = stations.get(station_id, 0) + count
            self._left_out_because[parameter] = because
            self._left_out_held[parameter] = source_holds
            if self._estimate is not None:
                self._estimate.left_out(station_id, parameter, count, source_holds=source_holds)
            # the source has values of another window there, or part of this one: `parameter-without-rows` must not
            # say it has none, nor `station-without-rows` that the station has no values of it:
            # `other-window-left-out` says why
            self._named.add(parameter)
            self._explained.add(station_id)

        self._collected[station_id] = None
        if self._estimate is not None:
            self._estimate.collected(station_id)

        return collecting(
            skipped,
            self._named,
            left_out,
            functools.partial(self._open_window, station_id),
            functools.partial(self._fall_back, station_id),
        )

    def _open_window(
        self,
        station_id: str,
        parameter: str,
        count: int,
        closes: dt.datetime | None,
        *,
        returned: bool,
        completed_by: str | None,
    ) -> None:
        """Note that the station has values of a window that had not closed (`note_open_window`)."""
        stations = self._open.setdefault(parameter, {})
        stations[station_id] = stations.get(station_id, 0) + count
        if closes is not None:
            self._open_closes[parameter] = min(closes, self._open_closes.get(parameter, closes))
        if completed_by is not None:
            self._open_completed_by[parameter] = completed_by
        self._open_returned[parameter] = returned
        if not returned and self._estimate is not None:
            self._estimate.open_window(station_id, parameter, count, completed_by=completed_by)
        if not returned:
            # the source has values there, left out: no `parameter-without-rows`, no `station-without-rows`
            self._named.add(parameter)
            self._explained.add(station_id)

    def _fall_back(self, station_id: str, cause: SkipCause, primary: str, secondary: str) -> None:
        """Note that the file of the station was read from the provider's secondary source (`note_source_fallback`)."""
        self._fell_back.setdefault(station_id, {})[cause] = None
        self._fallback_sources = (primary, secondary)
        if self._estimate is not None:
            self._estimate.fell_back(station_id, cause, primary, secondary)

    def rejected(self, station_id: str, count: int, by_check: dict[str, int]) -> None:
        """Tell an estimate how many values of the station a hard plausibility check made null, by check."""
        if self._estimate is not None:
            self._estimate.rejected(station_id, count, by_check)

    def passed_over(self, station_id: str) -> None:
        """Note that a rank walk passed the station over for the next one (an empty frame, or below the threshold).

        `file-skipped` leaves it out if the walk went on to fill its rank (`warn`); only a rank walk replaces a station.
        `parameter-without-rows` leaves it out if its file was let go all the same.
        """
        self._passed_over.add(station_id)

    def returned(self, station_id: str) -> None:
        """Note that the station has rows in the answer: the walk hands them over."""
        self._returned.add(station_id)

    def explained(self, station_id: str) -> None:
        """Note that another warning tells why the station is not in the answer (`station-skipped` and the like)."""
        self._explained.add(station_id)

    def note(self, df: pl.DataFrame) -> None:
        """Note the parameters that a station's rows of the answer are of, in the long form the provider handed over."""
        if not self._enabled or df.is_empty():
            return
        self._with_rows.update(df.select("resolution", "dataset", "parameter").unique().iter_rows())

    def warn(self, *, rank_filled: bool = False, partial: bool = False) -> None:
        """Tell the stations whose file was let go, and each parameter and dataset that no station read had a row of.

        `rank_filled` is whether a rank walk collected as many stations as it was asked for: the candidates it passed
        over are then replaced, not missing.

        `partial` is a walk that stopped for the time of its request with stations unread (`timeout-partial`, GH-4676):
        what it tells of the stations it read stands (`file-skipped`, `source-fallback`, `other-window-left-out`,
        `window-not-closed`, and `station-without-rows` for a named station that was read and returned nothing), but
        `parameter-without-rows` is not told, since a station not read may hold the parameter, and a named station
        that was not read is not named as one without rows.
        """
        if not self._enabled:
            return
        self._warn_skipped(rank_filled=rank_filled)
        self._warn_fell_back(rank_filled=rank_filled)
        self._warn_left_out()
        self._warn_open_window()
        if not self._skipped_all and not partial:
            self._warn_without_rows()
        self._warn_stations_without_rows(partial=partial)

    def _warn_stations_without_rows(self, *, partial: bool = False) -> None:
        """Tell the stations named by id that have no rows in the answer, once others have (GH-3828).

        Only an explicit list of ids: for a point, a box, a name or a rank an empty station is the ordinary case and a
        ranked walk stops early. Only after a walk read to its end or one that stopped for time (`partial`,
        `timeout-partial`, GH-4676: it names the stations it read and none it did not get to), so a station never read
        is never named, but for the stations whose list begins after the window (`late`, GH-4522), which
        the walk did not read for that reason: they are named with it where any station was read, rows or none, and
        by `no-station-read` where none was. Stations read are not named when no station has rows, which
        `parameter-without-rows` tells where it can (a station that has rows of one parameter and none of another has
        rows, and is not named). Left out are the
        stations another warning already explains: the file of which was let go (`file-skipped`), and one `min_coverage`
        dropped (`station-skipped`), or whose values were left out for another window (`other-window-left-out`); an id
        the network has no station for was never in the walk (`unknown-station`).

        The message says nothing of the other stations, but what narrowed the request (`periods`, a run, a lead time) as
        `parameter-without-rows` does, since the values may be in what it left out. `there` refers to the window or to
        what narrowed the request, so a request with neither says none.
        """
        if self._asked is None:
            return
        left_go = (set(self._collected) if self._skipped_all else set(self._skipped)) | set(self._fell_back)
        # the stations not read for their list's start are told here where a station was read, and by `no-station-read`
        # where none was
        late = self._late if self._collected else []
        stations = (
            [
                station
                for station in self._asked
                if station not in self._returned
                and station not in self._explained
                and station not in left_go
                and station not in self._late
                # a walk that stopped for time names the stations it read, not those it did not get to
                and (not partial or station in self._collected)
            ]
            if self._returned
            else []
        )
        if not stations and not late:
            return
        # one cap over both groups, the ones read first: `stations` holds the first ten, and each group's text names
        # those of its own among them and says how many it has
        shown = {*[*stations, *late][:MAX_STATIONS_LISTED]}
        parts = []
        if stations:
            many = len(stations) > 1
            window = _window(self._start, self._end)
            phrases, hints = self._narrowing()
            narrow = f" in {' and in '.join(phrases)}" if phrases else ""
            why = f"The source holds no values of {'them' if many else 'it'}{' there' if window or phrases else ''}"
            if self._nulls_dropped:
                why += f", or {'all of them were' if many else 'every value was'} null and left out (`drop_nulls`)"
            advice = f" {' or '.join(hints).capitalize()}." if hints else ""
            parts.append(f"No rows for {self._where_shown(stations, shown)}{window}{narrow}. {why}.{advice}")
        if late:
            parts.append(self._late_message(late, shown))
        warn_response(log, STATION_WITHOUT_ROWS, " ".join(parts), stations=[*stations, *late][:MAX_STATIONS_LISTED])

    @staticmethod
    def _where_shown(stations: list[str], shown: set[str]) -> str:
        """Name the stations of one group as `_where` does, but only those of them in `shown`, and how many there are.

        For a warning that holds two groups under one cap: a group that is all shown reads as `_where` reads it.
        """
        listed = [station for station in stations if station in shown]
        count = len(stations)
        if len(listed) == count:
            return ParameterRows._where(stations)
        if not listed:
            return f"{count} station{'s' if count > 1 else ''}"
        return f"{count} stations, the first {len(listed)} of them {', '.join(listed)}"

    def _late_message(self, late: list[str], shown: set[str]) -> str:
        """Say that stations named by id were not read, because their list begins after the window (GH-4522)."""
        where = self._where_shown(late, shown)
        one = len(late) == 1
        end = f"'s end, {_end_text(self._end)}" if self._end is not None else ""
        return (
            f"{where[0].upper()}{where[1:]} {'was' if one else 'were'} not read: "
            f"{'its' if one else 'their'} station list begins after the window{end}, so by the list "
            f"{'it has' if one else 'they have'} no data in it. Naming {'it' if one else 'them'} by id does not read "
            f"{'it' if one else 'them'}."
        )

    def _narrowing(self) -> tuple[list[str], list[str]]:
        """Give what narrowed the request for any of its datasets, as phrases and hints, each once (`_narrowed_by`).

        The periods that datasets were each narrowed to are one phrase, naming all of them.
        """
        phrases: dict[str, None] = {}
        periods: set[Period] = set()
        hints: dict[str, None] = {}
        seen: set[tuple[str, str]] = set()
        for parameter in self._request.parameters:
            if not isinstance(parameter, ParameterModel):
                continue
            key = (parameter.dataset.resolution.name, parameter.dataset.name)
            if key in seen:
                continue
            seen.add(key)
            for narrowed, hint in self._request._narrowed_by(parameter.dataset):  # noqa: SLF001
                phrase = narrowed
                if match := _PERIODS_PHRASE.fullmatch(narrowed):
                    periods.update(Period(name) for name in match.group(1).split(", "))
                    phrase = "the periods asked for"
                phrases[phrase] = None
                if hint:
                    hints[hint] = None
        if "the periods asked for" in phrases:
            named = ", ".join(period.value for period in sorted(periods))
            phrases = {
                (f"the periods asked for ({named})" if phrase == "the periods asked for" else phrase): None
                for phrase in phrases
            }
        return list(phrases), list(hints)

    def _warn_left_out(self) -> None:
        """Tell, for each parameter a provider left the rows of another window out of, the stations and the dates.

        The source has no value of the parameter's window for those dates, and the answer has no row for them: what
        the source holds is another window's and would be wrong under the parameter's name. What the message says of
        the source depends on the cause (`note_left_out`'s ``source_holds``): where the source holds values of another
        series (`metno/frost`) they are not missing there; where it holds only part of the window
        (`metoffice/observation`: one of the two 12 hour halves of a day) it has no value of the window and there is
        no value to read. One warning for each parameter, with the stations (the first ten) and the dates counted at
        each. A station whose rows were the candidate of a rank walk that passed it over for the next is still named:
        the dates were left out of its frame.
        """
        for parameter, stations in self._left_out.items():
            listed = list(stations)[:MAX_STATIONS_LISTED]
            dates = ", ".join(f"{station} {stations[station]}" for station in listed)
            more = f", and {len(stations) - len(listed)} more" if len(stations) > len(listed) else ""
            total = sum(stations.values())
            if self._left_out_held[parameter]:
                these = "dates that are" if total != 1 else "date that is"
                message = (
                    f"The source has values of {parameter} on {total} {these} not in the answer ({dates}{more}): "
                    f"{self._left_out_because[parameter]}. They are not missing at the source, and the answer has no "
                    "row for them rather than a value of another window under this name."
                )
            else:
                these = "dates" if total != 1 else "date"
                message = (
                    f"The source has no value of {parameter} on {total} {these} that the answer leaves out "
                    f"({dates}{more}): {self._left_out_because[parameter]}. The answer has no row for them rather than "
                    "a value of another window under this name."
                )
            warn_response(log, OTHER_WINDOW_LEFT_OUT, message, parameter=parameter, stations=listed)

    def _warn_open_window(self) -> None:
        """Tell, for each parameter whose values are of a window that had not closed, the stations and the values.

        The source serves the value of a period that is still going on and marks nothing (`note_open_window`): it may
        still change. A value left out is not missing at the source, and a value returned is marked in its
        `quality_flags`. One warning for each parameter, with the stations (the first ten) and the values counted at
        each, and the time the earliest of the windows closes (UTC). A window that no clock closes (`completed_by`: the
        Met Office's day that the next release completes) says what completes it instead of a time, and that the source
        does not hold all of it (half of it, or none).
        """
        for parameter, stations in self._open.items():
            listed = list(stations)[:MAX_STATIONS_LISTED]
            counts = ", ".join(f"{station} {stations[station]}" for station in listed)
            more = f", and {len(stations) - len(listed)} more" if len(stations) > len(listed) else ""
            total = sum(stations.values())
            one = total == 1
            if parameter in self._open_completed_by:
                completed_by = self._open_completed_by[parameter]
                message = (
                    f"{total} {'value' if one else 'values'} of {parameter} ({counts}{more}) "
                    f"{'is' if one else 'are'} left out of the answer: the window had not closed in the source when "
                    f"the request was served, and what is missing of it comes with {completed_by}. Until then the "
                    f"source does not hold all of {'it' if one else 'them'}, which is no value of the window. "
                    f"{'It is' if one else 'They are'} not missing for good: ask again once it is out."
                )
                warn_response(log, WINDOW_NOT_CLOSED, message, parameter=parameter, stations=listed)
                continue
            closes = self._open_closes[parameter].astimezone(dt.UTC)
            when = f"{closes:%Y-%m-%d %H:%M} UTC"
            if self._open_returned[parameter]:
                message = (
                    f"{total} {'value' if total == 1 else 'values'} of {parameter} ({counts}{more}) "
                    f"{'is' if total == 1 else 'are'} of a window that had not closed when the request was served "
                    f"(the earliest closes at {when}): {'it is' if total == 1 else 'they are'} in the answer, marked "
                    "`completeness:Incomplete` in `quality_flags`, and may still change. The source does not mark "
                    "them. Ask again once the window has closed for the final value."
                )
            else:
                message = (
                    f"{total} {'value' if total == 1 else 'values'} of {parameter} ({counts}{more}) "
                    f"{'is' if total == 1 else 'are'} left out of the answer: the window had not closed when the "
                    f"request was served (the earliest closes at {when}), so {'it is' if total == 1 else 'they are'} "
                    "partial and may still change, and the source does not mark them. They are not missing at the "
                    "source: ask again once the window has closed."
                )
            warn_response(log, WINDOW_NOT_CLOSED, message, parameter=parameter, stations=listed)

    def _warn_without_rows(self) -> None:
        """Tell each parameter and dataset of the request that no station read had a row of, once."""
        request = self._request
        named = request._requested_named  # noqa: SLF001
        whole = request._requested_whole  # noqa: SLF001
        named_datasets = {key[:2] for key in named}
        # a parameter another warning already names (`parameter-ended`) is explained, and not told again
        # (named while this walk collected its stations: the warnings of the response besides are other walks',
        # `parameter-without-rows` among them, and would silence this one)
        explained = self._named
        told_whole: set[tuple[str, str]] = set()
        for parameter in request.parameters:
            if not isinstance(parameter, ParameterModel):
                continue
            key = (parameter.dataset.resolution.name, parameter.dataset.name)
            stations = self._stations_read(parameter.dataset)
            if not stations:
                continue
            if (*key, parameter.name_original) in named:
                if (*key, parameter.name_original) not in self._with_rows:
                    name = f"{key[0]}/{key[1]}/{parameter.name}"
                    if name not in explained:
                        self._tell(name, name, stations, parameter.dataset)
            elif key in whole and key not in told_whole and key not in named_datasets:
                told_whole.add(key)
                # a parameter of it that has values the answer left out (`other-window-left-out`) is a dataset the
                # source holds values of
                held_back = any(
                    name.startswith(f"{key[0]}/{key[1]}/")
                    for name in (*self._left_out, *(name for name, back in self._open_returned.items() if not back))
                )
                if not held_back and not any(row[:2] == key for row in self._with_rows):
                    name = f"{key[0]}/{key[1]}"
                    self._tell(name, f"any parameter of {name}", stations, parameter.dataset)

    def _warn_skipped(self, *, rank_filled: bool) -> None:
        """Tell the stations whose file the provider let go, once: the answer may be missing their values (GH-3552).

        The other side of `parameter-without-rows`, which leaves those stations out because their values may be
        missing for that. A file that serves every station of the request (`whole_request`) is every collected
        station's. The datasets are the ones the walk read at those stations, since the provider says which station
        and not which of its datasets or files; it logs the file itself at level `WARNING`. Nothing is told when no
        file was let go, nor for the candidates a rank walk replaced when it `rank_filled`.
        """
        replaced = self._passed_over if rank_filled else set()
        stations = [
            station for station in (self._collected if self._skipped_all else self._skipped) if station not in replaced
        ]
        if not stations:
            return
        datasets = [
            f"{resolution}/{dataset}"
            for (resolution, dataset), read in self._examined.items()
            if set(stations).intersection(read)
        ]
        causes = [
            *self._skip_causes_of_all,
            *(cause for station in stations for cause in self._skip_causes.get(station, ())),
        ]
        of = f" ({', '.join(datasets)})" if datasets else ""
        many = len(stations) > 1
        where = f"{self._where(stations)}{of}"
        if self._skipped_all:
            what = f"A file that every station of the request is read from ({where}) was not used"
        elif many:
            what = f"Files of {where} were not used"
        else:
            what = f"A file of {where} was not used"
        warn_response(
            log,
            FILE_SKIPPED,
            f"{what}: {tell_skip_causes(causes)}. The values of "
            f"{'these stations' if many else 'this station'} may be missing from the answer, which is partial. "
            f"{advise_on_skip_causes(causes)}",
            stations=stations[:MAX_STATIONS_LISTED],
        )

    def _warn_fell_back(self, *, rank_filled: bool) -> None:
        """Tell the stations whose file was read from the provider's secondary source, once, as `file-skipped` does.

        One warning for the request: how many stations and the first ten, and that the secondary's files may be older
        than the primary's (GH-4230). Not for the candidates a rank walk replaced when it `rank_filled`.
        """
        replaced = self._passed_over if rank_filled else set()
        stations = [station for station in self._fell_back if station not in replaced]
        if not stations or self._fallback_sources is None:
            return
        primary, secondary = self._fallback_sources
        causes = [cause for station in stations for cause in self._fell_back[station]]
        warn_response(
            log,
            SOURCE_FALLBACK,
            source_fallback_message(
                self._where(stations), many=len(stations) > 1, primary=primary, secondary=secondary, causes=causes
            ),
            stations=stations[:MAX_STATIONS_LISTED],
        )

    @staticmethod
    def _where(stations: list[str]) -> str:
        """Name the stations as a warning lists them: all up to the limit, else how many and the first ones."""
        count = len(stations)
        listed = stations[:MAX_STATIONS_LISTED]
        if count == 1:
            return f"station {listed[0]}"
        if count <= MAX_STATIONS_LISTED:
            return f"stations {', '.join(listed)}"
        return f"{count} stations, the first {MAX_STATIONS_LISTED} of them {', '.join(listed)}"

    def _stations_read(self, dataset: DatasetModel) -> list[str]:
        """Give the stations the walk read for a dataset, those whose file was let go left out.

        A station whose file was let go says nothing of what the source holds, nor one read from a secondary source
        whose file may end earlier (`source-fallback`). (A dataset that needs a window never
        gets here without one: the reader refuses the request, GH-3562.)
        """
        key = (dataset.resolution.name, dataset.name)
        return [
            station
            for station in self._examined.get(key, [])
            if station not in self._skipped and station not in self._fell_back
        ]

    def _tell(self, parameter: str, subject: str, stations: list[str], dataset: DatasetModel) -> None:
        """Say that the source has no values for `subject` at `stations`, in the window and as the request narrows.

        Where the window holds no moment a monthly or annual value is dated at, it says that and names the window to
        ask instead of blaming the source: the answer is empty whatever the source holds (GH-4910).
        """
        listed = stations[:MAX_STATIONS_LISTED]
        where = self._where(stations)
        window = _window(self._start, self._end)
        narrowed = self._request._narrowed_by(dataset)  # noqa: SLF001
        narrow = f" in {' and in '.join(phrase for phrase, _ in narrowed)}" if narrowed else ""
        hints = [hint for _, hint in narrowed if hint]
        if (period := _period_without_a_stamp(dataset.resolution.name, self._start, self._end)) is not None:
            value, what, asked, running = period
            advice = f"Ask for the {what} `{asked}`."
            if running:
                advice += f" The {what} is not over, so the source may not hold its value yet."
            if hints:
                advice += f" {' or '.join(hints).capitalize()}."
            message = (
                f"No value of {subject} at {where}{window}{narrow}: {value} value is dated 00:00 UTC on the first day "
                f"of its {what}, and the window does not hold that moment. {advice}"
            )
        else:
            advice = (
                f"{' or '.join(hints).capitalize()}." if hints else "Leave it out, or try another station or window."
            )
            message = f"The source has no values for {subject} at {where}{window}{narrow}. {advice}"
        warn_response(log, PARAMETER_WITHOUT_ROWS, message, parameter=parameter, stations=listed)


#: what a window of a resolution is called in the warning of an estimate, by the resolution of the parameter
_OPEN_WINDOWS = {"daily": "today", "monthly": "this month", "annual": "this year"}


class EstimateLeftOut:
    """What the walk of an estimate left out at the stations it read, told as one warning for the answer (GH-3848).

    `interpolate` and `summarize` read the stations around a point as candidates, nearest first, until they have enough,
    and neither `file-skipped` nor `other-window-left-out` is told of a station there (`ParameterRows.warn` is reached
    by a walk read to its end, which an estimate stops). The walk hands each station it reads to this (the
    `ParameterRows` of `TimeseriesValues.query`, as `ParameterRows.collecting` is told by the provider) and the
    estimate calls `warn` once the walk is over, so that the answer says that source data was left out, by which cause
    and at how many stations, and never once for each station:

    - `file-skipped`'s cause: the provider let a file go (a refused or failed download, a file withdrawn since the
      listing, a maintenance page, a file that would not parse, a directory found empty), so the station's values may be
      missing; a file that every station is read from (`whole_request`) is every station's.
    - `other-window-left-out`'s: dates of a parameter for which the source has no value of its window: it has only
      another series (`metno/frost`, no missing data) or only part of the window (`metoffice/observation`, no value
      of the window in the release read, and none in the next: a half-window day whose other half the next release
      brings is `window-not-closed`'s). They are left out so that a value of another window is not given under
      this parameter's name; counted in dates for each parameter.
    - `window-not-closed`'s, for the values the provider left out of the answer (`note_open_window`, `returned`
      false): values of a window that had not closed yet (today, this month, this year), counted in values for each
      resolution. An estimate cannot carry the incomplete mark of a value the source serves before its window
      closes, so the provider leaves those out of an estimate (`metno/frost`: the month and the year too, which
      `values` returns marked) and they are told here (GH-3883). The days a later release completes
      (`completed_by`: `metoffice/observation`'s 1 January after the last MIDAS Open release, GH-4727) are counted
      in values for each event, in a sentence of their own.
    - `rejected-by-plausibility`'s: values a hard plausibility check made null (`REJECTED_TOKEN`), counted in values and
      by check. What a soft check flags (`suspect:`) is left out by the estimate itself, whatever the mode, and is not
      counted here.

    One warning holds the causes: a caller of an estimate asks one question of it (is the answer made from all that
    the source holds?), and the warning is for that question; a values request keeps its codes. It carries the stations
    that were affected, the first ten.

    An interpolation stops at the first station it reads that it does not need (`collection_is_done`), and that station
    was read all the same: `forget` leaves it out, as the answer is not made of it. So is a station read after the
    answer was complete that the walk passed over for want of rows (the usual shape of a lost file), which never reaches
    the estimate: `mark` and `forget_since` leave out those of the stations read since the last one the estimate used.
    A summary stops before a station rather than at one (`core.summary_walk`), so it forgets none.
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        self._collected: dict[str, None] = {}
        #: the stations that let go a file, and why (`SkipCause`, in the order they came), which the advice is worded by
        self._files: dict[str, dict[SkipCause, None]] = {}
        #: the stations that let go a file every station is read from, and why: it is every station's while one of
        #: them stays
        self._files_of_all: dict[str, dict[SkipCause, None]] = {}
        #: the stations whose file was read from the provider's secondary source, and why, and the names of the two
        #: sources (`note_source_fallback`): told once, as `source-fallback`, never for each candidate
        self._fell_back: dict[str, dict[SkipCause, None]] = {}
        self._fallback_sources: tuple[str, str] | None = None
        #: the dates left out, by parameter (`resolution/dataset/parameter`) and then by station
        self._dates: dict[str, dict[str, int]] = {}
        #: whether the source holds values for the dates of a parameter (another series) or none of its window
        self._dates_held: dict[str, bool] = {}
        #: the values a hard check made null, by station: the count, and the count by check
        self._rejected: dict[str, tuple[int, dict[str, int]]] = {}
        #: the values of a window that had not closed that the provider left out, by what the window is (`today`, ...)
        #: and then by station
        self._open: dict[str, dict[str, int]] = {}
        #: the values of a window that an event has yet to complete (`note_open_window`'s ``completed_by``), by what
        #: completes it as the provider words it and then by station
        self._awaiting: dict[str, dict[str, int]] = {}

    def collected(self, station_id: str) -> None:
        """Note that the walk reads the station, which a file that serves every station was let go for."""
        self._collected[station_id] = None

    def skipped(self, station_id: str, cause: SkipCause, *, whole_request: bool) -> None:
        """Note that the provider let a file go while the station was read, and why."""
        (self._files_of_all if whole_request else self._files).setdefault(station_id, {})[cause] = None

    def fell_back(self, station_id: str, cause: SkipCause, primary: str, secondary: str) -> None:
        """Note that the file of the station was read from the provider's secondary source, and why."""
        self._fell_back.setdefault(station_id, {})[cause] = None
        self._fallback_sources = (primary, secondary)

    def left_out(self, station_id: str, parameter: str, count: int, *, source_holds: bool = True) -> None:
        """Note that the provider left `count` dates of `parameter` out of the station: they are of another window.

        ``source_holds`` is whether the source holds values for them, of another series, or has none of the window.
        """
        # one network's parameter is always left out for the one cause, so the last call's answer is the answer
        self._dates_held[parameter] = bool(source_holds)
        stations = self._dates.setdefault(parameter, {})
        stations[station_id] = stations.get(station_id, 0) + count

    def open_window(self, station_id: str, parameter: str, count: int, *, completed_by: str | None = None) -> None:
        """Note that the provider left `count` values of `parameter` out of the station: their window had not closed.

        ``parameter`` is `resolution/dataset/parameter`, and its resolution says which window it was. A window that an
        event completes (``completed_by``) is counted by that event, not by the resolution.
        """
        if completed_by is not None:
            stations = self._awaiting.setdefault(completed_by, {})
            stations[station_id] = stations.get(station_id, 0) + count
            return
        window = _OPEN_WINDOWS.get(parameter.split("/", maxsplit=1)[0], "the current period")
        stations = self._open.setdefault(window, {})
        stations[station_id] = stations.get(station_id, 0) + count

    def rejected(self, station_id: str, count: int, by_check: dict[str, int]) -> None:
        """Note that a hard plausibility check made `count` values of the station null, `by_check` for each check."""
        if count > 0:
            self._rejected[station_id] = (count, dict(by_check))

    def mark(self) -> int:
        """Give the number of stations read so far, for `forget_since`."""
        return len(self._collected)

    def forget_since(self, mark: int, is_done: Callable[[str], bool]) -> None:
        """Leave out each station read since `mark` for which the estimate was done, as it was at that station.

        The walk hands the estimate the stations that have rows. One that has none is read and passed over, and stands
        between the last station the estimate used (`mark` was taken after it) and the one it stopped at, or the end of
        the walk. Where `is_done` holds for such a station, as it does for the one the walk stopped at, the walk would
        have stopped there had it had rows, and its loss is none to the answer. A station passed over before that
        stays counted: the answer was not complete, and it may have been the one to complete it.
        """
        for station in list(self._collected)[mark:]:
            if is_done(station):
                self.forget(station)

    def forget(self, station_id: str) -> None:
        """Leave out a station the walk read and the estimate did not use, as it lost the answer nothing.

        That is the station the estimate stopped at, and, through `forget_since`, a station passed over for want of rows
        once the answer was complete.
        """
        self._collected.pop(station_id, None)
        self._files.pop(station_id, None)
        self._files_of_all.pop(station_id, None)
        self._fell_back.pop(station_id, None)
        self._rejected.pop(station_id, None)
        for stations in self._dates.values():
            stations.pop(station_id, None)
        self._dates = {parameter: stations for parameter, stations in self._dates.items() if stations}
        for stations in self._open.values():
            stations.pop(station_id, None)
        self._open = {window: stations for window, stations in self._open.items() if stations}
        for stations in self._awaiting.values():
            stations.pop(station_id, None)
        self._awaiting = {event: stations for event, stations in self._awaiting.items() if stations}

    def warn(self) -> None:
        """Tell, in one warning, what was left out and at how many of the stations read; nothing if nothing was.

        The stations whose file came from the secondary source are told by a warning of their own, `source-fallback`,
        once, with their number: nothing is left out there, the answer may only lack the most recent days.
        """
        self._warn_fell_back()
        files = list(self._collected if self._files_of_all else self._files)
        other = [station for station in self._collected if any(station in dates for dates in self._dates.values())]
        rejected = [station for station in self._collected if station in self._rejected]
        open_ = [station for station in self._collected if any(station in windows for windows in self._open.values())]
        awaiting = [
            station for station in self._collected if any(station in events for events in self._awaiting.values())
        ]
        affected = [
            station
            for station in self._collected
            if station in files or station in other or station in rejected or station in open_ or station in awaiting
        ]
        if not affected:
            return
        read = len(self._collected)
        sentences = [f"Source data was left out of this estimate at {len(affected)} of the {read} stations it read."]
        for held in (True, False):
            parameters = [parameter for parameter in self._dates if self._dates_held[parameter] is held]
            stations = [
                station for station in other if any(station in self._dates[parameter] for parameter in parameters)
            ]
            if not stations:
                continue
            dates = ", ".join(f"{sum(self._dates[parameter].values())} of {parameter}" for parameter in parameters)
            if held:
                sentences.append(
                    f"Dates of another series of the source were left out at {self._count(stations)}: {dates}. "
                    "The source holds values for them, so nothing is missing there, but they are not read: a value of "
                    "another window would be wrong under the parameter's name."
                )
            else:
                sentences.append(
                    f"Dates for which the source has only part of the parameter's window were left out at "
                    f"{self._count(stations)}: {dates}. There is no value of the window there, and a value "
                    "of another window would be wrong under the parameter's name."
                )
        if open_:
            total = sum(sum(stations.values()) for stations in self._open.values())
            windows = ", ".join(f"{sum(stations.values())} for {window}" for window, stations in self._open.items())
            one = total == 1
            sentences.append(
                f"{total} {'value' if one else 'values'} at {self._count(open_)} "
                f"{'was' if one else 'were'} of a window that had not closed yet ({windows}) and "
                f"{'is' if one else 'are'} left out: {'it is' if one else 'they are'} partial and may "
                f"still change, and the source does not mark {'it' if one else 'them'}. "
                f"{'It is' if one else 'They are'} not missing at the source and {'comes' if one else 'come'} back "
                "once the window has closed."
            )
        sentences.extend(self._awaiting_sentences(awaiting))
        if rejected:
            total = sum(self._rejected[station][0] for station in rejected)
            checks: dict[str, int] = {}
            for station in rejected:
                for check, number in self._rejected[station][1].items():
                    checks[check] = checks.get(check, 0) + number
            sentences.append(
                f"{total} values at {self._count(rejected)} were numbers a plausibility check rejected "
                f"({tell_details(checks)}; a value several checks rejected is counted under each) and are not used."
            )
        if files:
            # the causes of the stations named, and of the file every station is read from, as `file-skipped` has them
            causes = [
                *(cause for held in self._files_of_all.values() for cause in held),
                *(cause for station in files for cause in self._files.get(station, ())),
            ]
            sentences.append(
                f"A file the provider could not use was left out at {self._count(files)}: {tell_skip_causes(causes)}. "
                f"The values of {'these stations' if len(files) > 1 else 'this station'} may be missing from the "
                f"estimate. {advise_on_skip_causes(causes)}"
            )
        warn_response(log, SOURCE_DATA_LEFT_OUT, " ".join(sentences), stations=affected[:MAX_STATIONS_LISTED])

    def _awaiting_sentences(self, awaiting: list[str]) -> list[str]:
        """Word, for each event that completes a window, the values left out of it at the stations that have them."""
        sentences = []
        for event, held in self._awaiting.items():
            stations = [station for station in awaiting if station in held]
            total = sum(held.values())
            one = total == 1
            sentences.append(
                f"{total} {'value' if one else 'values'} at {self._count(stations)} {'was' if one else 'were'} of a "
                f"window that had not closed in the source yet and {'is' if one else 'are'} left out: what is "
                f"missing of {'it' if one else 'them'} comes with {event}, and until then the source does not hold "
                f"all of {'it' if one else 'them'}, which is no value of the window. "
                f"{'It is' if one else 'They are'} not missing for good: ask again once it is out."
            )
        return sentences

    def _warn_fell_back(self) -> None:
        """Tell the stations read from the secondary source that the estimate used, once (`source-fallback`)."""
        stations = [station for station in self._collected if station in self._fell_back]
        if not stations or self._fallback_sources is None:
            return
        primary, secondary = self._fallback_sources
        causes = [cause for station in stations for cause in self._fell_back[station]]
        warn_response(
            log,
            SOURCE_FALLBACK,
            source_fallback_message(
                ParameterRows._where(stations),  # noqa: SLF001
                many=len(stations) > 1,
                primary=primary,
                secondary=secondary,
                causes=causes,
            ),
            stations=stations[:MAX_STATIONS_LISTED],
        )

    @staticmethod
    def _count(stations: list[str]) -> str:
        """Give the number of stations and name them: all up to the limit, else the first ones."""
        count = len(stations)
        listed = ", ".join(stations[:MAX_STATIONS_LISTED])
        if count == 1:
            return f"1 station ({listed})"
        if count <= MAX_STATIONS_LISTED:
            return f"{count} stations ({listed})"
        return f"{count} stations (the first {MAX_STATIONS_LISTED} of them {listed})"
