# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The size budget of an MCP tool's answer of rows (GH-4022, GH-4024).

The answers it holds are those of `values`, `stations`, `interpolate`, `summarize`,
`station_ids` (`fit_station_ids`: the stations that fit, with a note), `coverage` (which is no rows but nested:
`fit_coverage`, in the JSON or, measured on the text, in the compact format, GH-4513), `history` (`fit_history`,
GH-4622: a station's history is sections of records, of which the last go first, in either format), `glossary`
(`fit_glossary`, GH-4622: the first entries that fit, in either format), `storm_cells` (`fit_storm_cells`, GH-4622: the
most severe cells whole, with their tracks) and `alerts` (`fit_alerts`, GH-4338: a warning is mostly polygon and areas,
which go first, then the least severe warnings).

An assistant reads a tool's answer in its context, and a client saves one of more than 50,000 characters to a file
instead of handing it over (Claude Code does, whatever its tokens). Two calls spilled in the transcripts: a forecast
with no window (90,000 characters and more) and a listing of every station in a bounding box (1.7 million). Neither
limit of the REST API fires for them. So a tool's answer of `values` or `stations` is cut to `ANSWER_BUDGET`
characters, and says it was, in a warning of its `metadata` block (`answer-truncated`) that names what is left out and
the `timestamp` window to ask for it. Nothing is refused: the answer keeps what fits.

The answers of `interpolate` and `summarize` are series of timestamps as those of `values` are, and are cut the same
way (`fit_values`; their `timestamp` is required, so the start of their window is the part kept). A `with_metadata`
block is kept, and the stations or timestamps are cut to make room for it; one with which not even one station or
timestamp fits is left out (when one fits without it), and so is the block of a name or of a single station, whose rows
are not cut, where it is what makes the answer over the budget.

Only a tool's request is cut (`ui.mcp.is_tool_request`). The REST API, the command line and the library answer all of
it: the app lists every station of a network, and a script reads a whole series.

The budget holds for what the client receives (`ui.mcp.structured_size`): the JSON of the answer, and for CSV and
NDJSON the JSON of the structured content, the sentence the tool puts in front of the body (it carries the licence,
the processing note and this note) and the body, with each newline and quote written as the escape it is there
(GH-4029). The note is in what is measured, so a cut answer is not over the budget by its own note.

An answer is whole only if it would also fit with the note of a cut of it (GH-4525). Without that, the answer of a
rank that only just fits has no note, and the next rank, whose cut must carry one (about as large as a station), keeps
fewer stations than the rank before it returned; so the room of the note is reserved (`_ROOM_FOR_DIGITS` for the
digits the note and the block gain with the next rank), and one station less is the price of an answer within about a
row of the budget. Where not even the smallest cut fits with its note, the whole answer is kept as it was.

What that promises, and no more: the cut answer of the next `rank` (one more station) keeps at least the stations of a
whole answer before it, and so does the cut answer of a window with one more timestamp, or of a list of rows with one
more row, for the timestamps and rows of the whole one; and, for `statistics`, one more group of an answer that is
listed per station. It does not hold between two cut answers where the digits of the note grow (999 is 1,000: two
characters), nor for `statistics` under `per=none`, whose groups are ranked across the stations, nor for
`station_ids`, where an added id can sort before the others and bring the licence and credit line of its provider.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import logging
import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, cast

import polars as pl

from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.model.partial_answer import MAX_NAMED, replaced_selection
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.model.row_selection import MAX_TOOL_SERIES
from wetterdienst.model.station_window import (
    NOT_RULED,
    can_have_data_in_window,
    rule_applies,
)
from wetterdienst.settings import Settings
from wetterdienst.ui.mcp import structured_size
from wetterdienst.ui.response_metadata import (
    MAX_LISTED_STATION_IDS,
    Counts,
    coverage_answer,
    glossary_answer,
    listed_stations,
    response_headers,
    response_metadata,
    station_ids_headers,
)
from wetterdienst.util.datetime import parse_timestamp_window
from wetterdienst.util.response_warnings import (
    ANSWER_TRUNCATED,
    TIMEOUT_PARTIAL,
    ResponseWarning,
    record_response_warning,
    recorded_warnings,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    #: counts what a client receives of a `coverage` answer and its note (`fit_coverage`)
    CoverageMeasure = Callable[..., int]

    from wetterdienst.core.station_search import StationIdSearchResult
    from wetterdienst.model.group_statistics import SeriesStatistics, StatisticsPlan, StatisticsResult
    from wetterdienst.model.result import InterpolatedValuesResult, SummarizedValuesResult, ValuesResult
    from wetterdienst.provider.dwd.alerts.api import DwdWeatherAlertResult
    from wetterdienst.provider.dwd.storm_cells.api import DwdStormCellsResult
    from wetterdienst.ui.core import InterpolationRequest, StationsRequest, SummaryRequest, ValuesRequest
    from wetterdienst.ui.response_metadata import ResponseMetadata, StationIdsMetadata, StatisticsMetadata
    from wetterdienst.util.response_warnings import NextRequest

    _SeriesResult = ValuesResult | InterpolatedValuesResult | SummarizedValuesResult
    _SeriesRequest = ValuesRequest | InterpolationRequest | SummaryRequest
    _ListRequest = StationsRequest

log = logging.getLogger(__name__)

#: the characters of what a client receives of a tool's `values` or `stations` answer, the `metadata` block and the
#: sentence of a CSV included. A constant, not a setting: 40,000 is under the 50,000 a client spills at, with room for
#: what the client adds, and the same for every host
ANSWER_BUDGET = 40_000

#: the formats whose body a model reads as data, which the budget holds: the formats of a tool. A chart (html, svg,
#: png, jpg, pdf) is none of them, and is refused before the route is called (`ui.mcp`, GH-4318)
BUDGETED_FORMATS = frozenset({"json", "geojson", "csv", "ndjson", "compact"})

#: the media types of the formats whose body is carried as text (`ui.mcp.structured_size`): csv and ndjson have a
#: sentence in front of it, the compact text none (GH-4445), and the size is that of `{"result": text}`
_MEDIA_TYPES = {"csv": "text/csv", "ndjson": "application/x-ndjson", "compact": COMPACT_MEDIA_TYPE}

#: the characters FastMCP adds around the JSON answer of a tool: `{"result":` and `}`
_RESULT_WRAPPER = len('{"result":}')

#: the characters the next rank, or the next window, adds to what a cut of the answer says, on top of the note that
#: is built for the answer as it is (GH-4525): `rank`, `matched` and the counts of the block, and the numbers of the
#: note, each gain a digit with it (999 is 1,000: two characters, with the separator), a dozen numbers in all, which
#: the sentence of a CSV or the structured content may say twice; and a `distance` that is longer (`1,234.5`) by up to
#: a dozen. Less than a quarter of a station's row, and so of what a whole answer within it of the budget costs
_ROOM_FOR_DIGITS = 64

#: what the warning that carries a note adds to an answer besides the text of the note: `{"code":"answer-truncated",
#: "message":}` and a comma, with the room of a space or two
_WARNING_OBJECT = 60

#: the selections that are small: a name asks for a few stations, so it is never cut. A distance and a rank are not
#: among them: a wide distance lists hundreds of stations (983 within 500 km of Berlin), and a large rank asks for as
#: many (700), so both are cut to the nearest that fit (GH-4029, GH-4036)
_SMALL_SELECTIONS = frozenset({StationsFilter.BY_NAME})


@dataclass(frozen=True)
class _Attempt:
    """One cut of the answer: what it would be, and how many characters a client would receive of it."""

    content: str | bytes
    metadata: ResponseMetadata
    size: int
    note: str
    next_request: NextRequest | None = None


@dataclass(frozen=True)
class _Selection:
    """How the rows a cut of `values` at a timestamp leaves out are asked for (GH-4780)."""

    #: whether the next request names its stations with `stations`: a shorter window may pick others (`varies`), or the
    #: walk read only some of those asked for (`timeout-partial`)
    pins: bool
    #: whether the selection of the request may pick other stations over a shorter window: a `rank` or a `name`, or a
    #: search by place of a network that narrows it to the window (`_stations_to_search`)
    varies: bool
    #: the selection `stations` takes the place of (`replaced_selection`), None where the request named `stations`
    replaces: str | None
    #: the most stations one request may name
    limit: int
    #: whether the window and the stations give exactly the rows left out, as far as the whole request tells
    exact: bool
    #: the stations of the selection, a row for each station and dataset
    stations: StationsResult
    #: whether the request names its `periods`, which the next request then reads too
    periods_named: bool

    def same_releases(self, rest: str) -> bool:
        """Say whether the next request, for `rest`, reads the releases that hold the rows of `rest`.

        A provider with releases infers them from the window (`_get_periods`), in its own timezone, while a row of the
        first day of a release may be of the one before by its timestamp: a window that begins within a day after a
        release ended reads other releases than the cut request did for those rows. Asked of the provider's own
        function, with the window and with one a day longer, so that no date rule stands here.
        """
        if self.periods_named:
            return True
        # the end of `rest` is the request's own, which the copy holds within the bounds the request reads (`9999`)
        follow = copy.copy(self.stations.request)
        if follow.end is None:
            # no window on the request to ask the releases by
            return False
        follow.start, _ = parse_timestamp_window(rest)
        earlier = copy.copy(follow)
        earlier.start = follow.start - dt.timedelta(days=1)
        return follow._get_periods() == earlier._get_periods()  # noqa: SLF001

    def reads(self, ids: Sequence[str], rest: str) -> bool:
        """Say whether the next request, for `rest`, reads each of `ids` as this one did: the same datasets of them."""
        listed = self.stations.df.filter(pl.col("station_id").is_in(list(ids)))
        if self.pins:
            # `stations` names a station with every dataset the list has of it, where the selection may have held some
            # alone. `all` holds them all; a WMO, WIGOS or ICAO id may not
            if self.stations._stations_filter in (StationsFilter.BY_STATION_ID, StationsFilter.ALL):  # noqa: SLF001
                return True
            asked = {(p.dataset.resolution.name, p.dataset.name) for p in self.stations.parameters}
            held: dict[str, set[tuple[str, str]]] = {}
            for station_id, resolution, dataset in listed.select("station_id", "resolution", "dataset").iter_rows():
                held.setdefault(station_id, set()).add((resolution, dataset))
            return all(asked <= held.get(station_id, set()) for station_id in ids)
        if not rule_applies(self.stations):
            return True
        # the rule of the stations a window reads, by the start of the window left: it may pass over a station whose
        # list end lags its data
        start, _ = parse_timestamp_window(rest)
        passing = listed.filter(can_have_data_in_window(listed, start, cast("dt.datetime", self.stations.end)))
        return set(ids) <= set(passing.get_column("station_id").to_list())


def _selection_of(result: _SeriesResult, request: _SeriesRequest) -> _Selection | None:
    """Say how a cut of `result` is continued, or None for an estimate, whose stations depend on the window."""
    if not _has_shape(request):
        return None
    stations = result.stations
    selection = stations._stations_filter  # noqa: SLF001
    varies = selection in NOT_RULED or (
        # the two searches by place that look among `_stations_to_search` and are not in `NOT_RULED`
        selection in (StationsFilter.BY_DISTANCE, StationsFilter.BY_BBOX)
        and type(stations.request)._stations_to_search is not TimeseriesRequest._stations_to_search  # noqa: SLF001
    )
    timeouts = [warning for warning in recorded_warnings() if warning["code"] == TIMEOUT_PARTIAL]
    pins = varies or bool(timeouts)
    limit = Settings().restapi_max_stations
    plausibility = stations.options.plausibility
    exact = (
        # without a window the whole record is read, which a window need not read: other releases of the source
        # (`periods`), and no station that the list says began later
        bool(request.timestamp)
        # a new run of a forecast may land between the two requests
        and stations.request.metadata.kind != "forecast"
        # a station's share is measured against the window
        and stations.options.min_coverage is None
        # these judge a reading by those around it, which a shorter window may not read (`relations` passes over a
        # reading that `stuck` found)
        and "hard" not in (plausibility.step, plausibility.stuck, plausibility.relations)
        # a row without a timestamp is in no window
        and result.df.get_column("timestamp").null_count() == 0
        # where stations are left unread too, the two `next` are only of use together
        and all("next" in warning for warning in timeouts)
    )
    return _Selection(
        pins=pins,
        varies=varies,
        replaces=replaced_selection(selection) if pins else None,
        limit=min(limit or MAX_NAMED, MAX_NAMED),
        exact=exact,
        stations=stations,
        periods_named=bool(getattr(request, "periods", None)),
    )


def _text(content: str | bytes) -> str:
    return content if isinstance(content, str) else content.decode("utf-8")


def answer_size(content: str | bytes, request: _ListRequest | _SeriesRequest, metadata: ResponseMetadata) -> int:
    """Count the characters a client receives of an answer in `request.format`, the sentence of a CSV included."""
    return _size_in(content, request.format, metadata)


def _size_in(content: str | bytes, fmt: str, metadata: ResponseMetadata) -> int:
    """Count the characters a client receives of an answer in `fmt`, the sentence of a CSV included."""
    text = _text(content)
    if fmt in _MEDIA_TYPES:
        # the budget is a tool's: its headers are read in process, whole
        headers = {name.lower(): value for name, value in response_headers(metadata, for_tool=True).items()}
        return structured_size(_MEDIA_TYPES[fmt], text, headers)
    # the structured content is the JSON FastMCP parsed and hands on compact, as the `result` of an object (the schema
    # of the tool is a union): the body may be indented (`pretty`), have a space after each of its separators (the
    # REST API writes `, ` and `: `) or have written each character that is not ASCII as an escape (`json`)
    return len(json.dumps(json.loads(text), separators=(",", ":"), ensure_ascii=False)) + _RESULT_WRAPPER


def _bisect(low: int, high: int, fits: Callable[[int], bool], guess: int) -> int | None:
    """Find the largest `n` between `low` and `high` for which `fits(n)` is true, None if there is none.

    `fits` is true for the small and false for the large. The first probe is at `guess`, which a proportion of the
    sizes gives, so that an answer that is twice the budget does not begin by cutting at its middle.
    """
    best = None
    first = True
    while low <= high:
        probe = min(max(guess, low), high) if first else (low + high) // 2
        first = False
        if fits(probe):
            best = probe
            low = probe + 1
        else:
            high = probe - 1
    return best


def _largest(
    low: int,
    high: int,
    fits: Callable[[int], bool],
    guess: int,
    *,
    listed: Callable[[int], bool] | None = None,
) -> int | None:
    """Find the largest `n` between `low` and `high` for which `fits(n)` is true, None if there is none.

    `fits` is true for the small and false for the large, except where the block of the answer lists the ids of the
    stations kept (`MAX_LISTED_STATION_IDS`, GH-3061): the ids are written for the cut of `n` that has that many
    stations or fewer, so the answer of the last such `n` is bigger than the one of the next, and `fits` may be false
    below the step and true above it. `listed(n)` says whether the cut of `n` lists them: true for the small and false
    for the large, as the stations of a cut only grow with `n`. The two sides of the step are searched in turn, the
    large side first, so that the answer is the most that fits and a larger `n` is never refused for a smaller one
    that fits (GH-4520). Without `listed` the block has no step and one search is made.
    """
    if listed is None or low > high or not listed(low) or listed(high):
        return _bisect(low, high, fits, guess)
    # `listed(low)` held and `listed(high)` did not, so the step is in `low..high - 1`
    step = _bisect(low, high - 1, listed, high - 1) or low
    # beyond the step the block has no ids, and `fits` is monotone: the first probe, the next `n`, is the one that
    # fits if any does, which spares the search of the large side where the budget falls below the step
    if fits(step + 1):
        return _bisect(step + 2, high, fits, guess) or step + 1
    return _bisect(low, step, fits, guess)


def _note_room(note: str) -> int:
    """Give a bound of the characters a note adds to a whole answer in any format, and of the room kept for digits.

    The note is in the warnings of the block, and in the sentence of a CSV or NDJSON answer (which a client receives as
    the JSON of a string) and again in the body of an NDJSON answer: at most four times (an NDJSON answer measured 3.5),
    each as the escaped JSON string it is there; `tests/ui/test_mcp_budget_listed_ids.py` holds the bound to what every
    format adds. Where the answer plus this is within the budget the answer is whole with room, with no second
    rendering.
    """
    escaped = len(json.dumps(json.dumps(note, ensure_ascii=False), ensure_ascii=False))
    return 4 * escaped + _WARNING_OBJECT + _ROOM_FOR_DIGITS


def _iso(value: dt.datetime) -> str:
    """Write a timestamp as the `timestamp` argument takes it, in UTC with its offset."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC).isoformat()


def _start_is_nearer_now(first: dt.datetime, last: dt.datetime) -> bool:
    """Tell whether the first timestamp of an answer is nearer to now than its last: a forecast, not a record."""
    now = dt.datetime.now(dt.UTC)
    first, last = (value if value.tzinfo else value.replace(tzinfo=dt.UTC) for value in (first, last))
    return abs(first - now) <= abs(last - now)


def _block(result: StationsResult | _SeriesResult, request: _ListRequest | _SeriesRequest) -> ResponseMetadata:
    """Build the `metadata` block of the answer to `request`."""
    return response_metadata(result, request)


def _without_next(warnings: Sequence[ResponseWarning]) -> list[ResponseWarning]:
    """Give the warnings without the `next` of a `timeout-partial`, for an answer that is cut with none of its own.

    The stations not read would complete only what the walk read, of which the cut left out what nothing asks for.
    """
    return [
        # the required keys are among those copied, which `ty` cannot see through a comprehension
        ResponseWarning(**{k: v for k, v in warning.items() if k != "next"})  # ty: ignore[missing-typed-dict-key]
        if warning["code"] == TIMEOUT_PARTIAL
        else warning
        for warning in warnings
    ]


def _noted(
    result: StationsResult | _SeriesResult,
    request: _ListRequest | _SeriesRequest,
    note: str,
    next_request: NextRequest | None = None,
    *,
    rows_cut: bool,
) -> ResponseMetadata:
    """Build the `metadata` block of a cut answer: its own counts, and the note beside the warnings the walk raised."""
    metadata = _block(result, request)
    warning = ResponseWarning(code=ANSWER_TRUNCATED, message=note)
    if next_request is not None:
        warning["next"] = next_request
    # a whole answer whose `with_metadata` block alone was left out is as complete as its `next` says
    earlier = _without_next(metadata.warnings) if rows_cut and next_request is None else metadata.warnings
    return metadata.model_copy(update={"warnings": [*earlier, warning]})


def _has_shape(request: _ListRequest | _SeriesRequest) -> bool:
    """Tell whether the request can ask for the wide shape: `values` can, `interpolate` and `summarize` cannot."""
    return hasattr(request, "shape")


def _wide_csv_hint(request: _ListRequest | _SeriesRequest) -> bool:
    """Tell whether `format=csv` with `shape=wide` is still something to suggest: not where the request is that.

    Nor for a compact answer, which is smaller than that and has no shape (GH-4445).
    """
    return (
        _has_shape(request)
        and request.format != "compact"
        and not (request.format == "csv" and getattr(request, "shape", None) == "wide")
    )


def _narrowing(request: _ListRequest | _SeriesRequest) -> str:
    """Write the ways to get less in one answer, leaving out the one the request already took.

    An estimate (`interpolate`, `summarize`) has no wide shape, and its CSV is about half the size of its JSON; its
    compact text is smaller than either, so a compact answer is offered neither (GH-4513).
    """
    if not _has_shape(request):
        if request.format in ("csv", "compact"):
            return "To get less at a time, narrow the `timestamp` window or ask for fewer parameters."
        return (
            "To get less at a time, narrow the `timestamp` window, ask for fewer parameters, or use `format=csv`, "
            "which is about half the size."
        )
    if _wide_csv_hint(request):
        return (
            "To get less at a time, narrow the `timestamp` window, ask for fewer parameters, or use `format=csv` "
            "with `shape=wide`, which is several times smaller."
        )
    return "To get less at a time, narrow the `timestamp` window or ask for fewer parameters."


def _head(*, honest: bool) -> str:
    """Begin a note: that the answer was cut to the budget, or, where it cannot be, that it is still over it."""
    if honest:
        return f"The answer was cut as far as it goes and is still over {ANSWER_BUDGET:,} characters: "
    return f"The answer was cut to stay within {ANSWER_BUDGET:,} characters: "


def _block_left_out(characters: int) -> str:
    """Write the note of a `with_metadata` block that was left out of the answer, which is more than the budget."""
    return (
        f"The `with_metadata` block ({characters:,} characters) was left out to stay within {ANSWER_BUDGET:,} "
        "characters; read units with `coverage` or `glossary`."
    )


def _ask_for(
    rest: str | None, selection: _Selection | None, left_stations: Sequence[str], *, cut_through: bool
) -> tuple[str, str, NextRequest | None]:
    """Word how the window `rest` is asked for, with what ends the sentence, and give the `next` of the warning.

    `left_stations` are the stations with rows in `rest`, named where `selection` pins them and one request may name so
    many. `next` is None where no request gives exactly the rows left out: no `rest`, a timestamp `cut_through`, too
    many stations to name, stations it would read otherwise, or what `selection` says of the whole request.
    """
    ask = f"`timestamp={rest}`"
    if rest is None or selection is None:
        return ask, ".", None
    named: list[str] = []
    after = "."
    if selection.pins:
        if len(left_stations) > selection.limit or not left_stations:
            return ask, ". A shorter window may select other stations than these." if selection.varies else ".", None
        named = list(left_stations)
        ask += f" and `stations={','.join(named)}`"
        if selection.replaces:
            why = " (a shorter window may select other stations)" if selection.varies else ""
            after = f" in place of {selection.replaces}{why}."
    if not (
        selection.exact and not cut_through and selection.reads(left_stations, rest) and selection.same_releases(rest)
    ):
        return ask, after, None
    return ask, after, {"timestamp": rest, **({"stations": named} if named else {})}


def _values_note(
    *,
    request: _SeriesRequest,
    kept: int,
    total: int,
    stamps: list[dt.datetime],
    count: int,
    start: bool,
    window: str | None,
    within: int | None = None,
    lead: str = "",
    honest: bool = False,
    selection: _Selection | None = None,
    left_stations: Sequence[str] = (),
) -> tuple[str, NextRequest | None]:
    """Write the note of a `values` answer cut to its first (`start`) or last `count` of `stamps` timestamps.

    `within` is the number of rows of the single timestamp that was cut through, where one timestamp alone is more
    than the budget. The next window is a `timestamp` the tool accepts: it begins at the first timestamp left out and
    ends where the caller's window did (or with the last timestamp of the answer, where they gave none). `lead` is
    what was said of the `with_metadata` block that was left out, `honest` that even so the answer is over the budget.

    `left_stations` are the stations with rows among those left out. Where the request has to name them (`selection`),
    the note says so with the window, and `next` carries both; `next` is None where no one request gives exactly the
    rows left out: a timestamp cut through, more stations than a request may name, or what `selection` says.
    """
    total_stamps = len(stamps)
    kept_stamps = stamps[:count] if start else stamps[total_stamps - count :]
    left_out = total_stamps - count
    if left_out:
        if start:
            rest = f"{_iso(stamps[count])}/{window.split('/')[-1] if window else _iso(stamps[-1])}"
        else:
            rest = f"{_iso(stamps[0])}/{_iso(stamps[left_out - 1])}"
    else:
        rest = None
    ask, after, next_request = _ask_for(rest, selection, left_stations, cut_through=within is not None)
    head = f"{lead} {_head(honest=honest)}" if lead else _head(honest=honest)
    if within is not None:
        returned = "only the first row is" if kept == 1 else f"only the first {kept:,} rows are"
        hint = (
            ", or use `format=csv` with `shape=wide`, which is several times smaller" if _wide_csv_hint(request) else ""
        )
        text = (
            f"{head}one timestamp ({_iso(kept_stamps[0])}) alone holds {within:,} rows and {returned} returned, "
            f"of {total:,} rows in all. A `timestamp` window cannot split a timestamp: ask for fewer parameters or "
            f"stations{hint}."
        )
        if rest:
            what = "the rest" if start else "the earlier part"
            text += f" The other {left_out:,} timestamps are left out; {what} is {ask}{after}"
        return text, next_request
    kept_range = f"from {_iso(kept_stamps[0])} to {_iso(kept_stamps[-1])}"
    which = (
        "the start of the window is kept"
        if window
        else f"the {'start' if start else 'end'} is kept, as it is nearest to now"
    )
    text = (
        f"{head}{kept:,} of {total:,} rows are returned, {kept_range} ({count:,} of {total_stamps:,} timestamps; "
        f"{which})."
    )
    if rest:
        what = "the rest" if start else "the earlier part"
        text += f" For {what}, ask again with {ask}{after}"
    return f"{text} {_narrowing(request)}", next_request


def _made(
    result: StationsResult | _SeriesResult,
    request: _ListRequest | _SeriesRequest,
    frame: pl.DataFrame,
    note: str,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    *,
    next_request: NextRequest | None = None,
) -> _Attempt:
    """Make the answer for `frame` of `result`, with `note` in its warnings, and count what a client receives.

    An estimate lists the stations its rows were made from, so one cut down lists those of the rows that are left. The
    report of a search (`metadata.search`) counts the rows that are returned, which are the rows left: what matched
    stays what the options chose (GH-4769).
    """
    cut = replace(result, df=frame)
    if (search := getattr(result, "search", None)) is not None:
        cut = replace(cut, search=search.with_returned(frame))
    if not isinstance(cut, StationsResult):
        cut = cut._with_stations_of_rows()  # noqa: SLF001
    metadata = _noted(cut, request, note, next_request, rows_cut=frame.height < result.df.height)
    content = render(cut, metadata, request)
    return _Attempt(content, metadata, answer_size(content, request, metadata), note, next_request)


def _lists_ids(result: _SeriesResult, frame: pl.DataFrame) -> bool:
    """Tell whether the block of the answer made for `frame` of `result` lists the ids of its stations.

    The block lists them for `MAX_LISTED_STATION_IDS` stations or fewer, so the answer of a cut that crosses that count
    is the smaller by the ids, which `_largest` is told where it falls.
    """
    cut = replace(result, df=frame)._with_stations_of_rows()  # noqa: SLF001
    return len(listed_stations(cut)) <= MAX_LISTED_STATION_IDS


def _lean(request: Any) -> Any:  # noqa: ANN401
    """Give the request without its `with_metadata`: the units, the quality legend and the settings are left out."""
    return request.model_copy(update={"with_metadata": False})


def _flags_sample(df: pl.DataFrame) -> pl.DataFrame:
    """Give the rows that make the block of the whole frame: one for each dataset and each quality flag it has.

    The compact legend lists the flags that occur (GH-4499), so the block is not the same for an empty frame as for
    the answer; a row for each distinct flag text has every flag the whole frame has, at the size of a few rows.
    """
    keys = [column for column in ("resolution", "dataset", "quality_flags") if column in df.columns]
    return df.unique(subset=keys, maintain_order=True) if keys else df.head(0)


def _without_block(
    result: StationsResult | _SeriesResult,
    request: _ListRequest | _SeriesRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    fit: Callable[[Any, int, str], _Attempt] | None,
) -> tuple[_Attempt, Any] | None:
    """Try an answer that is over the budget with its `with_metadata` block again without the block.

    The block (the units, the quality legend and the settings of every dataset asked for) can be tens of thousands of
    characters: with it not even the smallest cut, one timestamp or one station, may fit, although without it many do.
    The request is made without `with_metadata`, the answer is fitted again by `fit(request, size, lead)` (`lead` is
    the note of what was left out) and, where it fits the budget now, given back with that request. None where the
    request has no block, or where leaving it out does not help either, which `fit_*` then tells as it is. Without a
    `fit` the rows are not cut: the answer is the whole one without the block, or none.
    """
    if not getattr(request, "with_metadata", False):
        return None
    sample = _flags_sample(result.df)
    lean = _lean(request)
    block = _made(result, request, sample, "", render).size - _made(result, lean, sample, "", render).size
    lead = _block_left_out(block)
    whole = _made(result, lean, result.df, lead, render)
    fitted = whole if whole.size <= ANSWER_BUDGET or fit is None else fit(lean, whole.size, lead)
    return (fitted, lean) if fitted.size <= ANSWER_BUDGET else None


def _fit_values(
    result: _SeriesResult,
    request: _SeriesRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    size: int,
    *,
    lead: str,
    honest: bool,
) -> _Attempt:
    """Find the longest cut of a `values` result that fits the budget, or the smallest cut where none does."""
    df = result.df
    stamps = df.get_column("timestamp").drop_nulls().unique().sort().to_list()
    window = request.timestamp
    start = True if window or not stamps else _start_is_nearer_now(stamps[0], stamps[-1])
    total = df.height
    count_all = len(stamps)
    selection = _selection_of(result, request)

    def stations_left(count: int) -> list[str]:
        """Give the stations with rows outside the first (`start`) or last `count` timestamps, in the answer's order."""
        if selection is None or count >= count_all:
            return []
        boundary = stamps[count - 1] if start else stamps[count_all - count]
        left = df.filter(pl.col("timestamp") > boundary if start else pl.col("timestamp") < boundary)
        return left.get_column("station_id").unique(maintain_order=True).to_list()

    def attempt(frame: pl.DataFrame, count: int, within: int | None = None) -> _Attempt:
        note, next_request = _values_note(
            request=request,
            kept=frame.height,
            total=total,
            stamps=stamps,
            count=count,
            start=start,
            window=window,
            within=within,
            lead=lead,
            honest=honest,
            selection=selection,
            left_stations=stations_left(count),
        )
        return _made(result, request, frame, note, render, next_request=next_request)

    tried: dict[int, _Attempt] = {}

    def fits(count: int) -> bool:
        tried[count] = attempt(cut_at(count), count)
        return tried[count].size <= ANSWER_BUDGET

    def cut_at(count: int) -> pl.DataFrame:
        boundary = stamps[count - 1] if start else stamps[count_all - count]
        return df.filter(pl.col("timestamp") <= boundary if start else pl.col("timestamp") >= boundary)

    best = (
        _largest(
            1,
            count_all - 1,
            fits,
            max(1, count_all * ANSWER_BUDGET // size),
            listed=lambda count: _lists_ids(result, cut_at(count)),
        )
        if count_all > 1
        else None
    )
    if best is not None:
        return tried[best]
    # one timestamp is more than the budget: cut through it, keeping what fits of its rows. A compact text has a row for
    # each timestamp of a station and dataset, with a cell for each parameter, so it is cut after whole series: the
    # rows a series has at this timestamp are all kept or all left out, and no cell is empty for being cut
    rows = df.filter(pl.col("timestamp") == (stamps[0] if start else stamps[-1]))
    # what a cut keeps for `n` of the `cuts`: the first n rows, or for a compact text the rows of the first n series (a
    # station and a dataset), wherever they stand in the frame
    keys = ["station_id", "resolution", "dataset"]
    series = rows.select(keys).unique(maintain_order=True)
    numbered = rows.with_row_index("_row")
    compact = request.format == "compact"
    cuts = list(range(1, max(2, series.height if compact else rows.height)))
    partial: dict[int, _Attempt] = {}

    def kept_rows(n: int) -> pl.DataFrame:
        if not compact:
            return rows.head(n)
        return numbered.join(series.head(n), on=keys, how="semi").sort("_row").drop("_row")

    def fits_rows(index: int) -> bool:
        partial[index] = attempt(kept_rows(cuts[index - 1]), 1, within=rows.height)
        return partial[index].size <= ANSWER_BUDGET

    kept = _largest(
        1,
        len(cuts),
        fits_rows,
        max(1, len(cuts) * ANSWER_BUDGET // size),
        listed=lambda index: _lists_ids(result, kept_rows(cuts[index - 1])),
    )
    return partial[kept if kept is not None else 1]


def _rows_note(*, result: _SeriesResult, kept: int, total: int, lead: str, honest: bool) -> str:
    """Write the note of an answer of chosen rows (`filter`, `sort`, `first`) cut to its first `kept` of `total` rows.

    The rows are cut in the order of the answer, so what is kept is what `sort` puts first, and the note says how many
    rows matched in all and how many values were searched, so that the cut is not mistaken for the whole.
    """
    search = getattr(result, "search", None)
    options = search.selection.echo() if search is not None else {}
    order = f", in the order of the answer (sort={options['sort']})" if options.get("sort") else ", in their order"
    head = f"{lead} {_head(honest=honest)}" if lead else _head(honest=honest)
    searched = (
        f" {int(search.series.get_column('searched').sum()):,} values were searched."
        if search is not None and search.series.height
        else ""
    )
    matched = search.matched_total if search is not None else total
    if kept == 1 and total == 1:
        returned = "the only row is"
    elif matched > total:
        # `max_rows` cut the answer already (`rows-capped`): `total` is what it returned, `matched` what matched
        returned = (
            f"the first {kept:,} of the {total:,} rows returned ({matched:,} matched; `max_rows` is "
            f"{options['max_rows']}) are"
        )
    else:
        returned = f"the first {kept:,} of {total:,} matched rows are"
    # what would make fewer rows, without advice that cannot work (a `first` of 1 or a `max_rows` of 1 keeps no less)
    ways = []
    if options.get("first") is not None and int(options["first"]) > 1:
        ways.append("a smaller `first`")
    if options.get("max_rows") is None or int(options["max_rows"]) > 1:
        ways.append("a `max_rows`" if options.get("max_rows") is None else "a smaller `max_rows`")
    ways += ["a narrower `filter`" if options.get("filter") else "a `filter`", "fewer parameters and stations"]
    advice = ", ".join(ways[:-1]) + f", or {ways[-1]}"
    return f"{head}{returned} returned{order}; the rest are left out.{searched} For fewer rows ask for {advice}."


def _fit_rows(
    result: _SeriesResult,
    request: _SeriesRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    size: int,
    *,
    lead: str,
    honest: bool,
) -> _Attempt:
    """Find the most rows, from the first, of an answer of chosen rows that fit the budget, or the first one."""
    df = result.df
    total = df.height

    def attempt(count: int) -> _Attempt:
        note = _rows_note(result=result, kept=count, total=total, lead=lead, honest=honest)
        return _made(result, request, df.head(count), note, render)

    tried: dict[int, _Attempt] = {}

    def fits(count: int) -> bool:
        tried[count] = attempt(count)
        return tried[count].size <= ANSWER_BUDGET

    best = (
        _largest(
            1,
            total - 1,
            fits,
            max(1, total * ANSWER_BUDGET // size),
            listed=lambda count: _lists_ids(result, df.head(count)),
        )
        if total > 1
        else None
    )
    if best is not None:
        return tried[best]
    # not even one row fits: the first is kept, which the report of what was searched may be most of
    return tried.get(1) or attempt(1)


def _values_have_room(
    result: _SeriesResult,
    request: _SeriesRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    size: int,
) -> bool:
    """Tell whether the whole answer of a series would also fit with the note of a cut of it (GH-4525).

    The note is that of the cut that leaves one timestamp out (of chosen rows, one row), with the rows of the whole
    answer: a window that adds a timestamp keeps as many as this one did. Of one timestamp it is the longer of the two
    notes the next window can have: the one of a timestamp cut through (`within`), and the one of the first of two
    timestamps, which names the rest to ask for and is the longer by about a hundred characters. `size` is the size of
    the whole answer.
    """
    df = result.df
    if df.height < 2:
        return True
    if getattr(result, "search", None) is not None:
        note = _rows_note(result=result, kept=df.height, total=df.height, lead="", honest=False)
    else:
        stamps = df.get_column("timestamp").drop_nulls().unique().sort().to_list()
        if not stamps:
            return True
        window = request.timestamp
        start = True if window or not stamps else _start_is_nearer_now(stamps[0], stamps[-1])
        selection = _selection_of(result, request)
        # the stations of the whole answer: as many as the next window's note can name
        ids = df.get_column("station_id").unique(maintain_order=True).to_list()

        def note_for(of: list[dt.datetime], *, within: int | None = None) -> str:
            note, next_request = _values_note(
                request=request,
                kept=df.height,
                total=df.height,
                stamps=of,
                count=max(len(of) - 1, 1),
                start=start,
                window=window,
                within=within,
                selection=selection,
                left_stations=ids,
            )
            # the `next` of the warning takes room as the note does
            return note if next_request is None else note + json.dumps(next_request)

        if len(stamps) < 2:
            # the next window has a second timestamp: a stand-in, whose text is as long as any (an ISO timestamp)
            stand_in = [stamps[0], stamps[0] + dt.timedelta(hours=1)]
            note = max(
                (note_for(stand_in), note_for(stamps, within=df.height)),
                key=len,
            )
        else:
            note = note_for(stamps)
    if size + _note_room(note) <= ANSWER_BUDGET:
        return True
    return _made(result, request, df, note, render).size + _ROOM_FOR_DIGITS <= ANSWER_BUDGET


def fit_values(
    result: _SeriesResult,
    request: _SeriesRequest,
    content: str | bytes,
    metadata: ResponseMetadata,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
) -> tuple[str | bytes, ResponseMetadata]:
    """Cut the answer of a `values`, `interpolate` or `summarize` tool call to the budget at a timestamp; say so.

    The answer is unchanged where it fits, with room for the note of a cut of it (GH-4525). The `timestamp` of an
    estimate is required, so the start of its window is the part that is kept and the note's next window continues it.

    Without a `timestamp` from the caller the end nearest to now is kept: the start of a forecast, the latest part of
    a record. With one, its start is kept, so that the next window of the note continues it. At least one whole
    timestamp is kept, and a timestamp is cut through only where one alone is more than the budget.

    Where even the smallest cut (one timestamp) is over the budget with the `with_metadata` block and fits without it
    (the units and the quality legend of a dataset can be 40,000 characters), the block is left out, and the note says
    so. Where it is over without the block too, the note says it is still over. `render` writes the
    answer for a cut result, its block and the request; `content` and `metadata` are the whole answer.
    """
    if request.format not in BUDGETED_FORMATS or result.df.is_empty() or "timestamp" not in result.df.columns:
        return content, metadata
    if getattr(result, "search", None) is None and result.df.get_column("timestamp").drop_nulls().is_empty():
        # no timestamp to cut at: the answer is whole (`_fit_values` takes the first timestamp of the answer)
        return content, metadata
    size = answer_size(content, request, metadata)
    # a whole answer has room for the note of a cut of it, or a longer window would keep fewer timestamps (GH-4525)
    if size <= ANSWER_BUDGET and _values_have_room(result, request, render, size):
        return content, metadata
    asked = request
    # an answer of rows chosen by the request is cut in its own order, the first rows kept, and says how many matched;
    # any other is a series of timestamps and is cut at one
    fit = _fit_rows if getattr(result, "search", None) is not None else _fit_values
    chosen = fit(result, asked, render, size, lead="", honest=False)
    if size <= ANSWER_BUDGET and chosen.size > ANSWER_BUDGET:
        # not even the smallest cut fits with the note: nothing is cut, the whole answer fits as it is
        return content, metadata
    search = getattr(result, "search", None)
    if chosen.size > ANSWER_BUDGET and search is not None and search.listed > 0:
        # the series of the report go before the rows do: the totals stay, and `series_omitted` counts them
        lean_result = replace(result, search=replace(search, listed=0))
        chosen_lean = fit(lean_result, asked, render, size, lead="", honest=False)
        if chosen_lean.size < chosen.size:
            result, chosen = lean_result, chosen_lean
    if chosen.size > ANSWER_BUDGET and (
        dropped := _without_block(
            result,
            request,
            render,
            lambda lean, whole, lead: fit(result, lean, render, whole, lead=lead, honest=False),
        )
    ):
        chosen, asked = dropped
    if chosen.size > ANSWER_BUDGET:
        chosen = fit(result, asked, render, chosen.size, lead="", honest=True)
    record_response_warning(ANSWER_TRUNCATED, chosen.note, next_request=chosen.next_request)
    log.info(
        f"Cut a {request.route} answer of {result.df.height} rows to {chosen.metadata.counts.rows} to stay within the "
        "budget."
    )
    return chosen.content, chosen.metadata


def _stations_note(
    *,
    count: int,
    total: int,
    lead: str,
    honest: bool,
    distance: float | None = None,
    rank: int | None = None,
    farthest: float | None = None,
) -> str:
    """Write the note of a stations answer cut to its first `count` of `total` stations.

    The stations of a `distance` are in the order of their distance, so the ones kept are the nearest: `distance` is
    the one asked for, `farthest` the distance in km of the last station returned, which says what a smaller
    `distance` would still keep. So are the stations of a `rank` (GH-4036), whose note gives the number asked for
    instead of a distance.
    """
    head = f"{lead} {_head(honest=honest)}" if lead else _head(honest=honest)
    if distance is not None or rank is not None:
        returned = (
            "the nearest station is returned, nearest first"
            if count == 1
            else f"the nearest {count:,} of {total:,} stations are returned, nearest first"
        )
        reach = f" (the farthest returned is {farthest:,.1f} km away)" if farthest is not None else ""
        if rank is not None:
            return (
                f"{head}{returned}{reach}. {rank:,} stations were asked for with `rank`; ask again with a smaller "
                "`rank`."
            )
        return (
            f"{head}{returned}{reach}. {total:,} stations lie within {distance:,.10g} km of the point; ask again "
            "with a smaller `distance`, or with `rank` for the nearest few."
        )
    returned = "the first station is" if count == 1 else f"the first {count:,} of {total:,} stations are"
    first = f"{head}{returned} returned, in the provider's list order (usually by "
    return (
        f"{first}station id, not by place, so they are not a sample of the area). {total:,} stations match; narrow "
        "with latitude, longitude and `rank` or `distance`, or `name`."
    )


def _stations_note_of(
    result: StationsResult,
    request: _ListRequest,
    cut: pl.DataFrame,
    *,
    count: int,
    total: int,
    lead: str,
    honest: bool,
) -> str:
    """Write the note of `result` cut to its first `count` stations, whose rows are `cut`."""
    # the nearest stations are the first of a search by distance or by rank, whose rows are in the order of their
    # distance
    distance = (
        getattr(request, "distance", None)
        if result._stations_filter is StationsFilter.BY_DISTANCE  # noqa: SLF001
        else None
    )
    rank = result._rank if result._stations_filter is StationsFilter.BY_RANK else None  # noqa: SLF001
    far = (
        cut.get_column("distance").max()
        if (distance is not None or rank is not None) and "distance" in cut.columns
        else None
    )
    return _stations_note(
        count=count,
        total=total,
        lead=lead,
        honest=honest,
        distance=distance,
        rank=rank,
        farthest=float(far) if isinstance(far, int | float) else None,
    )


def _stations_have_room(
    result: StationsResult,
    request: _ListRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    size: int,
) -> bool:
    """Tell whether the whole answer of stations would also fit with the note of a cut of it (GH-4525).

    The note is that of a cut that leaves one station out: the nearest `count` of `total` stations, the farthest of
    them, the rank or distance asked. Its digits are those of the whole answer, and `_ROOM_FOR_DIGITS` is the room
    for the next rank's. `size` is the size of the whole answer.
    """
    count = result.df.get_column("station_id").n_unique()
    note = _stations_note_of(result, request, result.df, count=count, total=count, lead="", honest=False)
    if size + _note_room(note) <= ANSWER_BUDGET:
        return True
    return _made(result, request, result.df, note, render).size + _ROOM_FOR_DIGITS <= ANSWER_BUDGET


def _fit_stations(
    result: StationsResult,
    request: _ListRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
    size: int,
    *,
    lead: str,
    honest: bool,
) -> _Attempt:
    """Find the most stations of a listing that fit the budget, or the first one where none does."""
    df = result.df
    ids = df.get_column("station_id").unique(maintain_order=True)
    count_all = len(ids)
    tried: dict[int, _Attempt] = {}

    def fits(count: int) -> bool:
        cut = df.filter(pl.col("station_id").is_in(ids.head(count).implode()))
        note = _stations_note_of(result, request, cut, count=count, total=count_all, lead=lead, honest=honest)
        tried[count] = _made(result, request, cut, note, render)
        return tried[count].size <= ANSWER_BUDGET

    # the block lists the ids of the stations kept up to `MAX_LISTED_STATION_IDS`, so the answer of a cut of 101 is
    # smaller than one of 100, which the search is told of (GH-4520)
    best = _largest(
        1,
        count_all - 1,
        fits,
        max(1, count_all * ANSWER_BUDGET // size),
        listed=lambda count: count <= MAX_LISTED_STATION_IDS,
    )
    # where not even one station fits, the first is kept: the probes ended at it
    return tried[best if best is not None else 1]


def _leave_block_out(
    result: StationsResult,
    request: _ListRequest,
    render: Callable[[Any, ResponseMetadata, Any], str | bytes],
) -> tuple[str | bytes, ResponseMetadata] | None:
    """Give a few stations' answer again without its `with_metadata` block, where only that makes it fit the budget.

    A name asks for a few stations, so the rows are never cut; the block (the units and the quality legend of every
    dataset asked for) can be tens of thousands of characters on its own. None where there is
    no block to leave out, or where the answer is over the budget without it as well.
    """
    dropped = _without_block(result, request, render, None)
    if dropped is None:
        return None
    chosen, _ = dropped
    record_response_warning(ANSWER_TRUNCATED, chosen.note)
    log.info(
        f"Left the with_metadata block out of a stations answer of {result.df.height} rows to stay within the budget."
    )
    return chosen.content, chosen.metadata


def fit_stations(
    result: StationsResult,
    request: _ListRequest,
    content: str | bytes,
    metadata: ResponseMetadata,
    render: Callable[[StationsResult, ResponseMetadata, Any], str | bytes],
) -> tuple[str | bytes, ResponseMetadata]:
    """Cut the answer of a `stations` tool call to the budget, keeping the first stations.

    The answer is unchanged where it fits, with room for its note. A name asks for a few stations, and so does one
    station: their rows are left as they are (only a `with_metadata` block that is over the budget on its own is left
    out, with a note). Otherwise (all stations, a bounding box, a distance, a rank, ids) the stations that fit are
    kept, in list order (for a distance or a rank the nearest first, which is its order), and the note says how many
    match (or were asked for) and what narrows them. The block is kept and the stations are cut to make room for it:
    only where even one station is over the budget with the block, and fits without it, is the block left out, and
    the note says so. So a larger `rank` never returns fewer stations (GH-4036), whole answers included: an answer is
    whole only if it would also fit with the note of a cut of it (GH-4525). `render` writes the answer for a cut
    result, its block and the request; `content` and `metadata` are the whole answer.
    """
    if request.format not in BUDGETED_FORMATS:
        return content, metadata
    size = answer_size(content, request, metadata)
    small = result._stations_filter in _SMALL_SELECTIONS or result.df.get_column("station_id").n_unique() < 2  # noqa: SLF001
    if size <= ANSWER_BUDGET and small:
        return content, metadata
    if small:
        return _leave_block_out(result, request, render) or (content, metadata)
    # the stations the selection found stay in the answer's counts when the stations are cut (GH-4472)
    result = replace(result, _matched=metadata.counts.stations_matched)
    # a whole answer has room for the note of a cut of it, or the next rank would keep fewer stations (GH-4525)
    if size <= ANSWER_BUDGET and _stations_have_room(result, request, render, size):
        return content, metadata
    asked = request
    chosen = _fit_stations(result, asked, render, size, lead="", honest=False)
    if size <= ANSWER_BUDGET and chosen.size > ANSWER_BUDGET:
        # not even one station fits with the note: nothing is cut, the whole answer fits as it is
        return content, metadata
    if chosen.size > ANSWER_BUDGET and (
        dropped := _without_block(
            result,
            request,
            render,
            lambda lean, whole, lead: _fit_stations(result, lean, render, whole, lead=lead, honest=False),
        )
    ):
        chosen, asked = dropped
    if chosen.size > ANSWER_BUDGET:
        chosen = _fit_stations(result, asked, render, chosen.size, lead="", honest=True)
    record_response_warning(ANSWER_TRUNCATED, chosen.note)
    log.info(
        f"Cut a stations answer of {result.df.height} rows to {chosen.metadata.counts.stations} stations "
        "to stay within the budget."
    )
    return chosen.content, chosen.metadata


# --- station ids --------------------------------------------------------------------------------------------------


def _station_ids_size(content: str | bytes, fmt: str, metadata: StationIdsMetadata) -> int:
    """Count the characters a client receives of a `station_ids` answer in `fmt`, the sentence of a CSV included."""
    text = _text(content)
    if fmt in _MEDIA_TYPES:
        headers = {name.lower(): value for name, value in station_ids_headers(metadata).items()}
        return structured_size(_MEDIA_TYPES[fmt], text, headers)
    return len(json.dumps(json.loads(text), separators=(",", ":"), ensure_ascii=False)) + _RESULT_WRAPPER


def fit_station_ids(
    result: StationIdSearchResult,
    fmt: str,
    content: str | bytes,
    metadata: StationIdsMetadata,
    render: Callable[[StationIdSearchResult], tuple[str | bytes, StationIdsMetadata]],
) -> tuple[str | bytes, StationIdsMetadata]:
    """Cut the answer of a `station_ids` tool call to the budget, keeping the first stations, with a note.

    The answer is unchanged where it fits, with room for its note (GH-4525). Otherwise the rows that fit are kept, in
    the order of the answer (provider, network, station id), and the `answer-truncated` warning of its block says how
    many there are and to ask again with fewer ids. The block is the part that does not shrink (a few thousand
    characters: each network asked, each provider's licence); where not even one row fits with it the first is kept and
    the note says that the answer is still over the budget. `render` writes the answer for a cut result.
    """
    size = _station_ids_size(content, fmt, metadata)
    total = result.df.height
    tried: dict[int, tuple[str | bytes, StationIdsMetadata, int]] = {}

    def note_of(count: int, *, honest: bool) -> str:
        return (
            f"{_head(honest=honest)}the first {count:,} of {total:,} stations are returned, in the order of the answer "
            "(provider, network, station id). Ask again with fewer ids."
            if count > 1
            else f"{_head(honest=honest)}the first of {total:,} stations is returned. Ask again with fewer ids."
        )

    def noted(count: int, *, honest: bool) -> tuple[str | bytes, StationIdsMetadata, int]:
        note = note_of(count, honest=honest)
        cut = replace(
            result,
            df=result.df.head(count),
            matched=total,
            warnings=[*result.warnings, {"code": ANSWER_TRUNCATED, "message": note}],
        )
        body, block = render(cut)
        return body, block, _station_ids_size(body, fmt, block)

    # a whole answer has room for the note of a cut of it (GH-4525): the answer is not cut where it is that close to
    # the budget. That a longer list keeps no fewer is not promised: an id added can sort before the others and bring
    # its provider's licence and credit line
    if size <= ANSWER_BUDGET and (
        total < 2
        or size + _note_room(note_of(total, honest=False)) <= ANSWER_BUDGET
        or noted(total, honest=False)[2] + _ROOM_FOR_DIGITS <= ANSWER_BUDGET
    ):
        return content, metadata

    def attempt(count: int, *, honest: bool) -> bool:
        tried[count] = noted(count, honest=honest)
        return tried[count][2] <= ANSWER_BUDGET

    best = _largest(1, total - 1, lambda count: attempt(count, honest=False), max(1, total * ANSWER_BUDGET // size))
    if best is None and size <= ANSWER_BUDGET:
        # not even one row fits with the note: nothing is cut, the whole answer fits as it is
        return content, metadata
    if best is None:
        # not even one row fits beside the block: the first is kept, and the note says the answer is still over
        attempt(1, honest=True)
        best = 1
    body, block, _ = tried[best]
    log.info(f"Cut a station_ids answer of {total} rows to {best} to stay within the budget.")
    return body, block


# --- statistics ---------------------------------------------------------------------------------------------------


def _cut_statistics(result: StatisticsResult, groups: int) -> tuple[StatisticsResult, int, int]:
    """Keep the first `groups` groups of the answer (by rank under `per=none`), and the series that hold them.

    A series left with no group is left out (the totals still count it), but with `trend`, whose trends are the answer
    for a series whatever groups it keeps. Gives the cut result, the groups it holds and the series it lists.
    """
    cut = result.head(groups, drop_empty=not result.plan.trend)
    if result.plan.trend:
        # a series with no group and no trend (`month` in `by` gives a trend per month it has) says nothing
        empty = [s for s in cut.series if s.frame.is_empty() and not s.trends]
        if empty:
            kept = [s for s in cut.series if not any(s is e for e in empty)]
            cut = replace(cut, series=kept, left_out=[*cut.left_out, *empty])
    return cut, sum(s.frame.height for s in cut.series), len(cut.series)


def _first_series(result: StatisticsResult, count: int) -> list[SeriesStatistics]:
    """Give the `count` series an answer lists first, in the order the answer has them: those with a group.

    Under `per=none` the series with the best groups, by rank over all parameters (the order `head` cuts groups in), so
    that the series of one parameter are not all taken before another parameter's best; otherwise the first.
    """
    held = [series for series in result.series if series.frame.height or series.trends]
    if result.plan.per_station:
        return held[:count]
    order = {key: n for n, key in enumerate(dict.fromkeys((s.resolution, s.dataset, s.parameter) for s in held))}
    ranked = sorted(
        enumerate(held),
        key=lambda item: (
            # a series with trends and no group comes last
            item[1].frame.get_column("rank").min() if item[1].frame.height else math.inf,
            order[(item[1].resolution, item[1].dataset, item[1].parameter)],
            item[0],
        ),
    )
    chosen = {n for n, _ in ranked[:count]}
    return [series for n, series in enumerate(held) if n in chosen]


#: the most trends a tool's answer lists, by format: they are not cut as groups are, so the series are. A trend is some
#: 90 characters of the compact text and some 200 of JSON
_MAX_TOOL_TRENDS = {"compact": 240, "json": 120}


#: where the totals of a cut answer are, in the JSON and in the compact text (a line of its header)
_TOTALS_IN_JSON = "`metadata.search.totals`"
_TOTALS_IN_COMPACT = "the `search_totals` line"


def _statistics_note(
    plan: StatisticsPlan,
    *,
    shown: int,
    total: int,
    in_base: int,
    series: int,
    listed: int,
    many: bool,
    where: str,
    head: str,
    fmt: str = "json",
) -> str:
    """Say what a tool's answer left out: groups cut to the budget, series capped, or series with no group.

    The totals are `metadata.search.totals` of the JSON and the `search_totals` line of the compact text (`fmt`).
    """
    totals = _TOTALS_IN_COMPACT if fmt == "compact" else _TOTALS_IN_JSON
    if plan.trend:
        said = []
        if shown < in_base:
            # with series left out (`per=none`: not the last ones) these are not the first groups of the whole answer
            which = (
                f"{shown:,} of {total:,} groups are returned, the first of the series listed in the answer's order"
                if series < listed
                else f"the first {shown:,} of {total:,} groups are returned, in the answer's order"
            )
            said.append(f"{head}{which}.")
        said.append("A series' `trends` are of all its groups.")
        if series < listed:
            said.append(
                f"The answer lists {series:,} of {listed:,} series: name fewer stations, parameters or aggregates for "
                "the trends of the others."
            )
        elif shown < in_base and plan.per_station and plan.first is None:
            said.append("For fewer groups, add `first=1` with `sort=year`.")
        elif shown == in_base:
            said.append("The series with no group and no trend are left out.")
        said.append(f"{totals[0].upper()}{totals[1:]} covers all of them.")
        return " ".join(said)
    if shown < in_base:
        return (
            f"{head}the first {shown:,} of {total:,} groups{where} are returned, in the answer's "
            f"order; {totals} covers all of them, and the `over_groups` of a series listed all of its own. "
            "Narrow with `having`, `first` or `filter`."
        )
    if many and plan.per_station:
        return (
            f"The answer lists the first {series:,} of {listed:,} series that have a group, in the order the "
            f"stations were read; `per=none` ranks across the stations. {totals[0].upper()}{totals[1:]} covers all of "
            "them. Name fewer stations or parameters for the others."
        )
    if many:
        return (
            f"The answer lists {series:,} of {listed:,} series that have a group, the series with the best "
            f"groups; {totals} covers all of them. Name fewer stations or parameters for the others."
        )
    if plan.having:
        return f"No group of the series left out met `having`; they are not listed, and {totals} counts them."
    return (
        f"The series with no group are left out of the answer; {totals} counts them. "
        "Name fewer stations or parameters to see the others."
    )


def _restated_warnings(
    plan: StatisticsPlan, cut: StatisticsResult, warnings: Sequence[ResponseWarning]
) -> list[ResponseWarning]:
    """Give the warnings of an answer for a cut of it: those that count its groups say how many are still in it."""
    from wetterdienst.model.group_statistics import (  # noqa: PLC0415
        GAPS_ALLOWED,
        INCOMPLETE_GROUPS,
        _of_windows,
        gaps_allowed_message,
        gaps_allowed_of,
        restate_incomplete,
    )

    shown_incomplete = sum(int(s.frame.get_column("_incomplete").sum()) for s in cut.series)
    allowed = gaps_allowed_of(cut.series)
    restated: list[ResponseWarning] = []
    for warning in warnings:
        w = warning
        if warning["code"] == INCOMPLETE_GROUPS:
            w = ResponseWarning(**{**warning, "message": restate_incomplete(warning["message"], shown_incomplete)})
        elif warning["code"] == GAPS_ALLOWED:
            # the groups that are left in the answer, which may be none of them
            if not allowed[0]:
                continue
            message = gaps_allowed_message(*allowed, plan) + _of_windows(plan)
            w = ResponseWarning(**{**warning, "message": message})
        restated.append(w)
    return restated


def _statistics_have_room(
    result: StatisticsResult,
    fmt: str,
    metadata: StatisticsMetadata,
    render: Callable[[StatisticsResult, StatisticsMetadata], tuple[str | bytes, StatisticsMetadata]],
    *,
    series: int,
    size: int,
) -> bool:
    """Tell whether the whole answer would also fit with the note of a cut that leaves one group out (GH-4525).

    Where the answer lists the groups per station, the cut can leave out the series of its last group, and the note
    then says so (`where`); the note is written with that. `size` is the size of the whole answer.
    """
    groups = sum(s.frame.height for s in result.series)
    if groups < 2:
        return True
    where = f" of the first {series:,} of {series:,} series" if result.plan.per_station else ""
    note = _statistics_note(
        result.plan,
        shown=groups - 1,
        total=groups,
        in_base=groups,
        series=series,
        listed=series,
        many=False,
        where=where,
        head=_head(honest=False),
        fmt=fmt,
    )
    if size + _note_room(note) <= ANSWER_BUDGET:
        return True
    block = metadata.model_copy(
        update={"warnings": [*metadata.warnings, ResponseWarning(code=ANSWER_TRUNCATED, message=note)]}
    )
    body, block = render(result, block)
    return _size_in(body, fmt, block) + _ROOM_FOR_DIGITS <= ANSWER_BUDGET


def fit_statistics(  # noqa: C901
    result: StatisticsResult,
    fmt: str,
    content: str | bytes,
    metadata: StatisticsMetadata,
    render: Callable[[StatisticsResult, StatisticsMetadata], tuple[str | bytes, StatisticsMetadata]],
    *,
    most_series: int | None = None,
) -> tuple[str | bytes, StatisticsMetadata]:
    """Cut the answer of a `statistics` tool call to the budget, keeping the first groups in the order of the answer.

    An answer lists at most `MAX_TOOL_SERIES` series that have a group, each with a header of its own (under `per=none`
    those with the best groups over all parameters), and with `trend` no more than have `_MAX_TOOL_TRENDS` trends
    together; one of more says so, and is not a cut to the budget. Where it fits
    it is otherwise unchanged. Otherwise the first groups that fit are kept, in the order the answer has them (the order
    of `sort`, or the columns of `by`, series by series; by rank under `per=none`), and the `answer-truncated` warning
    of its block says how many of how many are shown (a whole answer has room for it, GH-4525). What the block and each
    series' `over_groups` say covers all the groups: the totals of `metadata.search` (with `groups_returned`, the
    groups shown) and the statistics over the groups are not cut, only the rows. Where not even one group fits beside
    them the first is kept and the note says that the answer is still over the budget. `render` writes the answer for
    a cut result and the block it is given. With `trend`, whose rows are not cut, an answer still over the budget with
    one group is tried again with fewer series (`most_series`).
    """
    size = _size_in(content, fmt, metadata)
    held = [series for series in result.series if series.frame.height or series.trends]
    most = MAX_TOOL_SERIES
    if per_series := max((len(series.trends or []) for series in held), default=0):
        most = min(most, max(1, _MAX_TOOL_TRENDS.get(fmt, _MAX_TOOL_TRENDS["json"]) // per_series))
    if most_series is not None:
        most = min(most, most_series)
    many = len(held) > most
    if (
        size <= ANSWER_BUDGET
        and not many
        and _statistics_have_room(result, fmt, metadata, render, series=len(held), size=size)
    ):
        return content, metadata
    if many:
        chosen = _first_series(result, most)
        base = replace(
            result,
            series=chosen,
            left_out=[*result.left_out, *(s for s in result.series if not any(s is c for c in chosen))],
        )
    else:
        base = result
    total = sum(series.frame.height for series in result.series)
    in_base = sum(series.frame.height for series in base.series)
    tried: dict[int, tuple[str | bytes, StatisticsMetadata, int]] = {}

    def attempt(count: int, *, honest: bool) -> bool:
        cut, shown, series = _cut_statistics(base, count)
        where = f" of the first {series:,} of {len(held):,} series" if series < len(held) else ""
        note = _statistics_note(
            result.plan,
            shown=shown,
            total=total,
            in_base=in_base,
            series=series,
            listed=len(held),
            many=many,
            where=where,
            head=_head(honest=honest),
            fmt=fmt,
        )
        warnings = _restated_warnings(result.plan, cut, metadata.warnings)
        search = metadata.search
        if search is not None:
            search = search.model_copy(update={"totals": search.totals.model_copy(update={"groups_returned": shown})})
        block = metadata.model_copy(
            update={
                "counts": Counts(stations=len({s.station_id for s in cut.series}), rows=shown),
                "search": search,
                "warnings": [*_without_next(warnings), ResponseWarning(code=ANSWER_TRUNCATED, message=note)],
            }
        )
        body, block = render(cut, block)
        tried[count] = (body, block, _size_in(body, fmt, block))
        return tried[count][2] <= ANSWER_BUDGET

    # the groups of the series listed, all of them, where they fit: only the series were cut
    if (many or size > ANSWER_BUDGET) and attempt(in_base, honest=False):
        body, block, _ = tried[in_base]
        return body, block
    best = _largest(1, in_base - 1, lambda count: attempt(count, honest=False), max(1, in_base * ANSWER_BUDGET // size))
    if best is None and not many and size <= ANSWER_BUDGET:
        # not even one group fits with the note: nothing is cut, the whole answer fits as it is
        return content, metadata
    if best is None:
        attempt(1, honest=True)
        best = 1
    body, block, over = tried[best]
    listed = min(len(held), most)
    if result.plan.trend and over > ANSWER_BUDGET and listed > 1:
        # the trends and what heads a series are not cut with the groups: list fewer series
        return fit_statistics(result, fmt, content, metadata, render, most_series=listed * 2 // 3 or 1)
    log.info(f"Cut a statistics answer of {total} groups to {best} to stay within the budget.")
    return body, block


# --- history ------------------------------------------------------------------------------------------------------

#: the sections of a history in the order they are kept, the first that fits: the names and the positions say who and
#: where a station was, the devices and the parameters what it measured with, the missing data is the most and the
#: least asked for. `sections` of the request takes each of them by this name
_HISTORY_KEEP_ORDER = ("name", "geography", "device", "parameter", "missing_data")
#: what the identity of a history is made of: not a section, and kept whatever is cut
_HISTORY_IDENTITY_KEYS = frozenset({"station_id", "resolution", "dataset"})


def _sections_of(histories: Sequence[Mapping[str, Any]]) -> list[str]:
    """List the sections the histories of an answer hold, in the order `_HISTORY_KEEP_ORDER` keeps them."""
    held = {key for history in histories for key in history if key not in _HISTORY_IDENTITY_KEYS}
    return [*(key for key in _HISTORY_KEEP_ORDER if key in held), *sorted(held - set(_HISTORY_KEEP_ORDER))]


def _cut_histories(histories: Sequence[Mapping[str, Any]], sections: Sequence[str], count: int) -> list[dict[str, Any]]:
    """Keep the first `count` histories, each with its identity and the `sections` it holds, in its own order."""
    return [
        {key: value for key, value in history.items() if key in _HISTORY_IDENTITY_KEYS or key in sections}
        for history in histories[:count]
    ]


#: what helps where one history's section is more than the budget: no request through the tool can narrow it (the
#: records of a section are not split by date, and a request for one station and one dataset is the least there is)
_NO_NARROWER_REQUEST = "a request for one station and one dataset cannot be made smaller"


def _history_note(
    *,
    shown: int,
    total: int,
    left_out: Sequence[str],
    honest: bool,
    fmt: str,
    oversized: Sequence[str] = (),
    first: str | None = None,
    stations: tuple[int, int] | None = None,
) -> str:
    """Say what a cut `history` answer leaves out: sections of every history, and the histories after the first few.

    `oversized` are the sections left out that alone, for one station, are more than the budget: a request for them
    ends in the answer that cannot be whole, which the note says where it advises one. `first` is the section of the
    first history that is itself more than the budget, where even that is too much. `stations` is the stations of
    the request that a table of them lists and the stations it was asked for, where the table was cut with the
    histories.
    """
    parts = []
    if left_out:
        names = ", ".join(f"`{name}`" for name in left_out)
        word = "section" if len(left_out) == 1 else "sections"
        one = len(left_out) == 1
        advice = (
            f"the {word} {names} of every history {'is' if one else 'are'} left out; ask for "
            f"{'it' if one else 'them'} with `sections` (`sections={','.join(left_out)}`), a station at a time"
        )
        if oversized:
            big = ", ".join(f"`{name}`" for name in oversized)
            where = f"{big} alone is more than {ANSWER_BUDGET:,} characters for one station" + (
                ": ask for it with `format=compact`, which is smaller"
                if fmt == "json"
                else f", so no request through this tool returns it whole: {_NO_NARROWER_REQUEST}"
            )
            advice += f" ({where})"
        parts.append(advice)
    if shown < total:
        which = (
            f"the first {shown:,} of {total:,} histories are" if shown > 1 else f"the first of {total:,} histories is"
        )
        parts.append(
            f"{which} returned, in the order of the answer; ask for the others with fewer `stations` or `parameters`"
        )
    if stations is not None and stations[0] < stations[1]:
        parts.append(
            f"the table of the stations lists those of the histories returned ({stations[0]:,} of {stations[1]:,}; "
            f"{stations[1] - stations[0]:,} left out)"
        )
    if honest:
        if first is not None:
            parts.append(
                f"the `{first}` of the first history alone is more than that"
                + (
                    "; `format=compact` is smaller"
                    if fmt == "json"
                    else f", and no request through this tool returns it whole: {_NO_NARROWER_REQUEST}"
                )
            )
        else:
            parts.append("the first history with its first section and this note is more than that")
    return f"{_head(honest=honest)}{'; '.join(parts)}."


def fit_history(  # noqa: C901
    answer: Mapping[str, Any],
    fmt: str,
    content: str,
    metadata: ResponseMetadata,
    render: Callable[[Mapping[str, Any], ResponseMetadata], str],
) -> tuple[str, ResponseMetadata]:
    """Cut the answer of a `history` tool call, in JSON or compact, to the budget a section at a time, with a note.

    A history is a few sections, each a list of records, of which the missing data is most of the answer (Kiel-Holtenau:
    400 records of 1,000 in 115,000 characters of JSON). The answer is unchanged where it fits. Otherwise the sections
    that come last in `_HISTORY_KEEP_ORDER` are left out of every history until it fits, and the `answer-truncated`
    warning of its block (a line of the compact header, a warning of the JSON's `metadata`) names them and the
    `sections` that ask for them, and says where a section is itself more than the budget for one station. Where the
    first section alone is still over the budget the first histories that fit are kept, in the order of the answer
    (the table of the stations, where `with_stations` asked for one, lists those of the histories kept), and the note
    says how many of how many. Where not even one history fits the first is kept and the note says that the answer is
    still over the budget, and why. `render` writes the answer in `fmt` for a cut answer and the block it is given.

    The measure is what a client receives (`_size_in`, as for the other cuts): the JSON as the structured content has
    it, or `{"result": text}` for the compact text, with the note in it. The two formats are cut by one rule, and the
    JSON, being larger, keeps fewer sections. Nothing is promised between two answers of different requests, and the
    room that GH-4525 keeps for the note is not kept here: a section is taken from every history, so a longer list of
    stations takes sections from those already returned, and the room would buy no promise, only a section less from an
    answer that fits. `name` and `geography` are kept wherever they fit. (GH-4622)
    """
    histories: Sequence[Mapping[str, Any]] = answer["histories"]
    size = _size_in(content, fmt, metadata)
    if size <= ANSWER_BUDGET:
        return content, metadata
    sections = _sections_of(histories)
    total = len(histories)
    listed: Sequence[Mapping[str, Any]] | None = answer.get("stations")
    alone: dict[str, int] = {}

    def block_of(count: int, note: str) -> ResponseMetadata:
        return metadata.model_copy(
            update={
                "counts": metadata.counts.model_copy(update={"rows": count}),
                "warnings": [*metadata.warnings, ResponseWarning(code=ANSWER_TRUNCATED, message=note)],
            }
        )

    def size_alone(section: str) -> int:
        """Count the answer for the first history with this section alone: what a request for it would return."""
        if section not in alone:
            cut = {**answer, "histories": _cut_histories(histories, [section], 1)}
            if listed is not None:
                cut["stations"] = _stations_of(listed, cut["histories"])
            body = render(cut, block_of(1, ""))
            alone[section] = _size_in(body, fmt, block_of(1, ""))
        return alone[section]

    def attempt(kept: int, count: int, *, honest: bool = False) -> tuple[str, ResponseMetadata, int]:
        cut = {**answer, "histories": _cut_histories(histories, sections[:kept], count)}
        counted = None
        if listed is not None and count < total:
            cut["stations"] = _stations_of(listed, cut["histories"])
            counted = (len(cut["stations"]), len(listed))
        left_out = sections[kept:]
        first = sections[0] if honest and sections and size_alone(sections[0]) > ANSWER_BUDGET else None
        note = _history_note(
            shown=count,
            total=total,
            left_out=left_out,
            honest=honest,
            fmt=fmt,
            oversized=[s for s in left_out if size_alone(s) > ANSWER_BUDGET],
            first=first,
            stations=counted,
        )
        block = block_of(count, note)
        body = render(cut, block)
        return body, block, _size_in(body, fmt, block)

    # fewer sections of every history, the most that fits
    for kept in range(len(sections) - 1, 0, -1):
        body, block, fitted = attempt(kept, total)
        if fitted <= ANSWER_BUDGET:
            log.info(f"Cut a history answer to its first {kept} of {len(sections)} sections to stay within the budget.")
            return body, block
    # the first section alone is over the budget: the first histories that fit
    only = min(len(sections), 1)
    tried: dict[int, tuple[str, ResponseMetadata, int]] = {}

    def fits(count: int) -> bool:
        tried[count] = attempt(only, count)
        return tried[count][2] <= ANSWER_BUDGET

    best = _largest(1, max(total - 1, 1), fits, max(1, total * ANSWER_BUDGET // size)) if total > 1 else None
    if best is None:
        body, block, _ = attempt(only, 1, honest=True)
        return body, block
    log.info(f"Cut a history answer of {total} histories to {best} to stay within the budget.")
    return tried[best][0], tried[best][1]


def _stations_of(
    listed: Sequence[Mapping[str, Any]], histories: Sequence[Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """Keep the rows of the table of the stations that are a station of one of the histories."""
    kept = {str(history["station_id"]) for history in histories}
    return [row for row in listed if str(row["station_id"]) in kept]


# --- storm cells --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StormCellsAsked:
    """What a `storm_cells` request already took, which a note of a cut answer describes and does not advise again.

    `track` and `geometry` (`outline` or `centroid`) are what each returned cell holds, `min_severity` the severity the
    request asked for and above, and `placed` whether it gave a place (a point or a box).
    """

    track: bool = True
    geometry: str = "outline"
    min_severity: int | None = None
    placed: bool = False


#: the highest severity of a cell (0 weak to 3 extreme): a `min_severity` of it cannot be raised
_HIGHEST_CELL_SEVERITY = 3


def _cell_holds(asked: StormCellsAsked) -> str:
    """Say what a returned cell holds beyond its fields, as the request had it: `outline and track`, one or none."""
    parts = [*(["outline"] if asked.geometry == "outline" else []), *(["track"] if asked.track else [])]
    return " and ".join(parts)


def _fewer_cells(asked: StormCellsAsked) -> list[str]:
    """List what would return fewer cells and the request has not taken: a place or a smaller one, a higher severity."""
    place = (
        "a smaller place"
        if asked.placed
        else "a place (`latitude`, `longitude` and `distance`, or `left`, `bottom`, `right` and `top`)"
    )
    if asked.min_severity is None:
        return [place, "`min_severity`"]
    if asked.min_severity < _HIGHEST_CELL_SEVERITY:
        return [place, "a higher `min_severity`"]
    return [place]


def _smaller_cells(asked: StormCellsAsked) -> list[str]:
    """List what would make a cell smaller and the request has not taken: the centre for the outline, no track."""
    return [
        *(["`geometry=centroid`"] if asked.geometry == "outline" else []),
        *(["`track=false`"] if asked.track else []),
    ]


def _join_or(options: list[str]) -> str:
    """Join options with commas and `or`."""
    return options[0] if len(options) == 1 else f"{', '.join(options[:-1])} or {options[-1]}"


def _cells_advice(asked: StormCellsAsked, fmt: str, *, only: bool) -> str:
    """Write how to ask for less, of what the request has not taken. `only` is for one cell: fewer cells do not help."""
    groups = [] if only else [f"{_join_or(_fewer_cells(asked))} for fewer cells"]
    if smaller := _smaller_cells(asked):
        groups.append(f"{_join_or(smaller)} for smaller ones" if groups else _join_or(smaller))
    text = f"ask for {', '.join(groups)}" if groups else "no request through this tool can make it smaller"
    return text + ("" if fmt == "compact" else "; `format=compact` is smaller")


def _severity_left_out(left_out: pl.DataFrame) -> str:
    """Say how severe the cells left out are: ` of severity 0 to 1, and 2 of no stated severity`."""
    severities = left_out["severity"].drop_nulls()
    if severities.is_empty():
        return " of no stated severity"
    low, high = severities.min(), severities.max()
    text = f" of severity {low}" if low == high else f" of severity {low} to {high}"
    unstated = left_out.height - severities.len()
    return text + (f", and {unstated:,} of no stated severity" if unstated else "")


def _storm_cells_note(
    *, shown: int, left_out: pl.DataFrame, fmt: str, asked: StormCellsAsked, honest: bool = False
) -> str:
    """Write the note of a cut `storm_cells` answer: how many cells are returned and what each holds, what is left out.

    `left_out` are the rows of the cells that are not returned: their severity says what is lost. `asked` is what the
    request took already: the note says what a returned cell holds as the request had it, and advises only the options
    that would narrow the answer further (`_cells_advice`).
    """
    total = shown + left_out.height
    head = _head(honest=honest)
    holds = _cell_holds(asked)
    if left_out.is_empty():
        cell = f"the only cell, with its {holds}," if holds else "the only cell"
        return f"{head}{cell} is more than that. To make it smaller, {_cells_advice(asked, fmt, only=True)}."
    which = "the most severe of" if shown == 1 else f"the {shown:,} most severe of"
    text = f"{head}{which} {total:,} cells {'is' if shown == 1 else 'are'} returned"
    if holds:
        text += f", each with its {holds}"
    text += ", and it alone with this note is more than that" if honest else ", in the order of the answer"
    left = left_out.height
    return (
        f"{text}. The {left:,} left out {'is' if left == 1 else 'are'}{_severity_left_out(left_out)}. "
        f"To see them, {_cells_advice(asked, fmt, only=False)}."
    )


def _most_severe_first(df: pl.DataFrame) -> list[int]:
    """Give the positions of the rows of `df`: the most severe cell first, one of no severity last, ties as they are."""
    ranked = (
        df.select("severity")
        .with_row_index("position")
        .sort(["severity", "position"], descending=[True, False], nulls_last=True)
    )
    return ranked["position"].to_list()


def fit_storm_cells(
    result: DwdStormCellsResult,
    fmt: str,
    content: str | bytes,
    metadata: ResponseMetadata,
    render: Callable[[DwdStormCellsResult, ResponseMetadata], str],
    *,
    asked: StormCellsAsked = StormCellsAsked(),
) -> tuple[str | bytes, ResponseMetadata]:
    """Cut a `storm_cells` tool answer to the budget by whole cells, the most severe first, in any format (GH-4622).

    A cell is a row of its own, its outline and its forecast track, which go with it: a real cell is 1,900 characters of
    compact text and 3,900 of JSON, so about 20 and 10 of them fit, and a day of storms has hundreds. The answer is
    unchanged where it fits, with no room kept for a note. Otherwise the most cells that fit are kept, the most severe
    first (cells of one severity in the order of the answer), and returned in the order of the answer: the longest run
    of the most severe cells that fits, so that "the N most severe" is true of what is returned. The `answer-truncated`
    warning of the block (a line of the compact header, a warning of the JSON's `metadata`) says how many of how many
    cells are returned, the severity of those left out and how to ask for less, leaving out what `asked` (the request's
    `track`, `geometry`, `min_severity` and place) took already. Where not even the most severe cell fits, it is kept
    and the note says that the answer is still over the budget. `render` writes the answer of a cut result with the
    block it is given.
    """
    if _size_in(content, fmt, metadata) <= ANSWER_BUDGET or result.df.is_empty():
        return content, metadata
    df = result.df
    order = _most_severe_first(df)
    total = len(order)
    tried: dict[int, tuple[str, ResponseMetadata, int]] = {}

    def attempt(count: int, *, honest: bool = False) -> bool:
        kept = sorted(order[:count])
        left_out = df[sorted(order[count:])]
        note = _storm_cells_note(shown=count, left_out=left_out, fmt=fmt, asked=asked, honest=honest)
        block = metadata.model_copy(
            update={
                "counts": metadata.counts.model_copy(update={"rows": count}),
                "warnings": [*metadata.warnings, ResponseWarning(code=ANSWER_TRUNCATED, message=note)],
            }
        )
        cut = type(result)(df[kept], result.reference_time, data_updated_at=result.data_updated_at)
        body = render(cut, block)
        tried[count] = (body, block, _size_in(body, fmt, block))
        return tried[count][2] <= ANSWER_BUDGET

    best = None
    if total > 1:
        # from the size of the whole answer, which the cells are cut from
        guess = max(1, total * ANSWER_BUDGET // _size_in(content, fmt, metadata))
        best = _largest(1, total - 1, attempt, guess)
    if best is None:
        # not even the most severe cell fits: it is kept, and the note says the answer is still over the budget
        attempt(1, honest=True)
        best = 1
    body, block, _ = tried[best]
    log.info(f"Cut a storm cells answer of {total} cells to {best} to stay within the budget.")
    return body, block


# --- coverage -----------------------------------------------------------------------------------------------------


def coverage_size(answer: Mapping[str, Any]) -> int:
    """Count the characters a client receives of a `coverage` answer: its compact JSON, the structured content."""
    return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False))


def json_coverage_measure(
    provider: str = "provider",
    network: str = "network",
    *,
    resolutions: Sequence[str] | None = None,
    datasets: Sequence[str] | None = None,
) -> CoverageMeasure:
    """Give the measure of the JSON answer of a network: the envelope, its `metadata` block with the note a warning.

    The answer is `{"metadata": ..., "resolutions": ...}` (`coverage_answer`, GH-4890), so what a client receives holds
    the block, and the note of a cut is a warning of it, as for every other answer. The names say what the block says
    of the request, which the size of the answer depends on a little.
    """

    def measure(coverage: Mapping[str, Any], note: str | None, asked: tuple[str, str] | None = None) -> int:
        answer = coverage_answer(
            coverage,
            provider=provider,
            network=network,
            resolutions=[asked[0]] if asked else resolutions,
            datasets=[asked[1]] if asked else datasets,
            note=note,
        )
        # the tool's structured content is `{"result": answer}`: the schema of its answer admits a text as well
        return coverage_size(answer) + _RESULT_WRAPPER

    return measure


def compact_coverage_measure(network: str) -> CoverageMeasure:
    """Give the measure of the compact answer of `network`: what a client receives of its text as `{"result": text}`.

    The text of a cut answer has the note in its header as a warning (`coverage_text`), so the note is passed beside
    the coverage and not put in a `description`.
    """
    from wetterdienst.io.compact import coverage_text  # noqa: PLC0415

    def measure(coverage: Mapping[str, Any], note: str | None, asked: tuple[str, str] | None = None) -> int:  # noqa: ARG001
        return structured_size(COMPACT_MEDIA_TYPE, coverage_text(coverage, network=network, note=note), {})

    return measure


def _without_descriptions(coverage: Mapping[str, Any]) -> dict[str, Any]:
    """Give the coverage with the `description` of every parameter null: the shape stays, the long text goes."""
    return {
        resolution: {
            **body,
            "datasets": {
                name: {
                    **dataset,
                    "parameters": [{**parameter, "description": None} for parameter in dataset["parameters"]],
                }
                for name, dataset in body["datasets"].items()
            },
        }
        for resolution, body in coverage.items()
    }


def _datasets_of(coverage: Mapping[str, Any]) -> list[tuple[str, str]]:
    """List the `(resolution, dataset)` of a coverage in the order the network has them."""
    return [(resolution, name) for resolution, body in coverage.items() for name in body["datasets"]]


def _first_datasets(coverage: Mapping[str, Any], keep: list[tuple[str, str]]) -> dict[str, Any]:
    """Give the coverage with the datasets of `keep` only; a resolution left with none stays, with no datasets."""
    wanted = set(keep)
    return {
        resolution: {**body, "datasets": {n: d for n, d in body["datasets"].items() if (resolution, n) in wanted}}
        for resolution, body in coverage.items()
    }


def _too_big_alone(coverage: Mapping[str, Any], measure: CoverageMeasure | None = None) -> list[tuple[str, str]]:
    """List the datasets whose answer for `datasets=<name>` and `resolutions=<resolution>` is over the budget.

    That is the answer a caller gets by following the advice of the note, so where it is over the budget no advice to
    ask for the dataset can give its descriptions: they do not fit in one answer. `measure` is that of `fit_coverage`.
    """
    return [
        (resolution, name)
        for resolution, body in coverage.items()
        for name, dataset in body["datasets"].items()
        if (measure or json_coverage_measure())(
            {resolution: {**body, "datasets": {name: dataset}}}, None, asked=(resolution, name)
        )
        > ANSWER_BUDGET
    ]


def _ask_for_a_dataset(big: list[tuple[str, str]], *, the_rest: bool) -> str:
    """Write how to get the full detail of one dataset, and which datasets it cannot be had of."""
    text = "Ask for one dataset with `datasets=<name>` and `resolutions=<resolution>` for its full detail" + (
        " (or with `resolutions=` alone for a resolution)" if the_rest else ""
    )
    if not big:
        return f"{text}."
    names = ", ".join(f"{resolution}/{dataset}" for resolution, dataset in big)
    which = "its" if len(big) == 1 else "their"
    each = "" if len(big) == 1 else " each"
    return (
        f"{text}, but not of {names}: the descriptions of {which} parameters are{each} more than that on their own. "
        "`glossary` says what a parameter means."
    )


def _coverage_note(
    *,
    left: list[tuple[str, str]],
    total: int,
    big: list[tuple[str, str]],
    parameters: int = 0,
    within: tuple[str, int, int] | None = None,
    honest: bool = False,
) -> str:
    """Write the note of a `coverage` answer whose parameter descriptions are left out, and whose datasets may be cut.

    `left` are the datasets left out, `total` those of the network (of the filter asked) and `big` those that alone,
    with their descriptions, are over the budget, which asking for the dataset cannot give either. `parameters` is the
    number of those of the one dataset that the answer is, `within` the dataset that alone was more than the budget
    without them, with the parameters returned of it and the number it has.
    """
    text = f"{_head(honest=honest)}the `description` of each parameter is left out (null)"
    if within is not None:
        name, kept, count = within
        returned = "only its first parameter is" if kept == 1 else f"only its first {kept:,} parameters are"
        text += (
            f"; the dataset `{name}` alone is more than that, and {returned} returned, of {count:,}: the others are "
            "not available through this tool"
        )
    if left:
        names = ", ".join(f"{resolution}/{dataset}" for resolution, dataset in left)
        kept_count = total - len(left)
        text += (
            f"; {kept_count:,} of {total:,} datasets {'is' if kept_count == 1 else 'are'} returned, whole and in the "
            f"order of the network. The {len(left):,} left out {'is' if len(left) == 1 else 'are'}: {names}. "
        )
        return text + _ask_for_a_dataset(big, the_rest=True)
    if within is not None:
        return f"{text}. `glossary` says what a parameter means."
    if total == 1:
        # asking for the one dataset again would answer the same
        return (
            f"{text}: the descriptions of its {parameters:,} parameters together are more than that. `glossary` says "
            "what a parameter means."
        )
    return f"{text}. {_ask_for_a_dataset(big, the_rest=False)}"


def fit_coverage(
    coverage: Mapping[str, Any], *, measure: CoverageMeasure | None = None
) -> tuple[Mapping[str, Any], str | None]:
    """Cut a `coverage` tool answer to the budget in steps, each only where the one before is still over it (GH-4024).

    1. The answer as it is, where it fits. 2. The `description` of each parameter null (the long text of a
    parameter is most of a big network), and the note says to ask `datasets=<name>` for the detail of one dataset,
    unless that answer is over the budget too (the answer is that one dataset already, or it alone is over it): the
    note then says so and points to `glossary`. 3. Whole datasets in the order of the network, as many as fit, and the
    note names those left out and how to ask for them. 4. Where the first dataset alone is more than the budget, the
    first of its parameters that fit, and the note says how many and that the others are not available. The shape is
    that of the REST answer: the keys are the same, a `description` is null, a resolution may have no datasets.
    Returns the resolutions as they are cut and the note, None where nothing was cut. The note is not put in the
    answer: the caller writes it as the `answer-truncated` warning of the block, or of the header of the text, and it
    counts toward the size.

    `measure` counts what a client receives of a coverage and the note that goes with it (`json_coverage_measure` of
    the network asked about for the JSON, `compact_coverage_measure` for the compact text); without it the answer is
    measured as the JSON of an unnamed network.
    """
    measured = measure or json_coverage_measure()

    size = measured(coverage, None)
    if size <= ANSWER_BUDGET or not coverage:
        return coverage, None
    lean = _without_descriptions(coverage)
    datasets = _datasets_of(lean)
    total = len(datasets)
    big = _too_big_alone(coverage, measured)
    only = len(lean[datasets[0][0]]["datasets"][datasets[0][1]]["parameters"]) if total == 1 else 0
    note = _coverage_note(left=[], total=total, big=big, parameters=only)
    if measured(lean, note) <= ANSWER_BUDGET:
        return lean, note
    cut: dict[int, tuple[Mapping[str, Any], str]] = {}

    def fits(count: int) -> bool:
        text = _coverage_note(left=datasets[count:], total=total, big=big)
        first = _first_datasets(lean, datasets[:count])
        cut[count] = (first, text)
        return measured(first, text) <= ANSWER_BUDGET

    best = _largest(1, total - 1, fits, max(1, total * ANSWER_BUDGET // size)) if total > 1 else None
    if best is not None:
        return cut[best]
    # the first dataset alone is more than the budget: keep the first of its parameters that fit
    resolution, name = datasets[0]
    parameters = lean[resolution]["datasets"][name]["parameters"]
    partial: dict[int, tuple[Mapping[str, Any], str]] = {}

    def fits_parameters(count: int, *, honest: bool = False) -> bool:
        text = _coverage_note(
            left=datasets[1:],
            total=total,
            big=big,
            within=(f"{resolution}/{name}", count, len(parameters)),
            honest=honest,
        )
        first = _first_datasets(lean, datasets[:1])
        first[resolution]["datasets"][name] = {**first[resolution]["datasets"][name], "parameters": parameters[:count]}
        partial[count] = (first, text)
        return measured(first, text) <= ANSWER_BUDGET

    kept = _largest(1, max(1, len(parameters) - 1), fits_parameters, max(1, len(parameters) * ANSWER_BUDGET // size))
    if kept is None:
        kept = 1
        fits_parameters(kept, honest=True)
    return partial[kept]


# --- glossary -----------------------------------------------------------------------------------------------------


def _glossary_note(
    *, shown: int, total: int, honest: bool = False, compact_fits: bool = False, unit_type_given: bool = False
) -> str:
    """Say what a cut `glossary` answer leaves out and how to ask for it, in the order of what is best to do.

    `compact_fits` (a JSON answer whose request is whole as the compact text, which is smaller) says to ask for
    `format=compact`. Otherwise the rest can only be had by narrowing, as the route has no offset: `parameter` (a text
    of the name) and, where the request has no `unit_type` yet, `unit_type` (a quantity). `limit` keeps a head.
    """
    counted = f"{shown:,} of {total:,} entries returned, {total - shown:,} left out"
    if compact_fits:
        advice = f"the same request is whole with `format=compact`, which is smaller ({total:,} entries)"
    elif unit_type_given:
        advice = (
            "narrow the request with `parameter` (a text the name holds, e.g. radiation), "
            "as `limit` only keeps the first entries"
        )
    else:
        advice = (
            "narrow the request with `parameter` (a text the name holds, e.g. radiation) or `unit_type` (one "
            "quantity), as `limit` only keeps the first entries"
        )
    if honest:
        return f"{_head(honest=True)}the first entry with this note is more than that ({counted}); {advice}."
    which = f"the first {shown:,} of {total:,} entries are" if shown > 1 else f"the first of {total:,} entries is"
    return (
        f"{_head(honest=False)}{which} returned, in the order of the glossary ({total - shown:,} left out); {advice}."
    )


def fit_glossary(
    entries: Sequence[Any],
    fmt: str,
    warnings: Sequence[Mapping[str, Any]] = (),
    *,
    unit_type: str | None = None,
    parameter: str | None = None,
    limit: int | None = None,
) -> tuple[list[Any], list[Mapping[str, Any]]]:
    """Cut the answer of a `glossary` tool call to the budget after whole entries, with a note (GH-4622).

    The entries are the table in its own order, and the answer is unchanged where it fits. Otherwise the first entries
    that fit with the note are kept, the most there are: the answer is whole where it fits, with no room kept for the
    note of a cut of it (a longer list is a larger request, which a longer cut answers; nothing is promised between
    the two). The note is the `answer-truncated` warning, a line of the compact text's header and a warning of the
    `metadata` block of the JSON (`{"metadata": ..., "parameters": [...]}`, GH-4890). It says how many of how many
    entries are returned and how to get the rest: for a JSON answer whose request is whole as the compact text,
    `format=compact`; else narrowing with `parameter`, or `unit_type` where the request (`unit_type`) has none. Where
    not even the first entry fits with its note it is kept and the note says the answer is still over the budget, with
    the counts.

    The measure is what a client receives: `{"result": answer}` for the JSON of the answer, the block included, as the
    structured content has it, or `{"result": text}` for the compact text, the note in it (`_size_in`,
    `structured_size`). `warnings` are those of the request (`recorded_warnings()`); `parameter`, `unit_type` and
    `limit` are what the block says it was asked.

    Returns the entries and the warnings to write, the note among them.
    """
    from wetterdienst.io.compact import glossary_text  # noqa: PLC0415

    total = len(entries)

    def measured(cut: Sequence[Any], extra: Sequence[Mapping[str, Any]]) -> int:
        if fmt == "compact":
            return structured_size(COMPACT_MEDIA_TYPE, glossary_text(cut, [*warnings, *extra]), {})
        answer = glossary_answer(
            cut, parameter=parameter, unit_type=unit_type, limit=limit, warnings=[*warnings, *extra]
        )
        return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False)) + _RESULT_WRAPPER

    size = measured(entries, [])
    if size <= ANSWER_BUDGET or not entries:
        return list(entries), list(warnings)
    compact_fits = fmt == "json" and (
        structured_size(COMPACT_MEDIA_TYPE, glossary_text(entries, warnings), {}) <= ANSWER_BUDGET
    )
    made: dict[int, tuple[list[Any], list[Mapping[str, Any]], int]] = {}

    def attempt(count: int, *, honest: bool = False) -> tuple[list[Any], list[Mapping[str, Any]], int]:
        note = _glossary_note(
            shown=count, total=total, honest=honest, compact_fits=compact_fits, unit_type_given=unit_type is not None
        )
        extra = [ResponseWarning(code=ANSWER_TRUNCATED, message=note)]
        made[count] = (list(entries[:count]), [*warnings, *extra], measured(entries[:count], extra))
        return made[count]

    def fits(count: int) -> bool:
        return attempt(count)[2] <= ANSWER_BUDGET

    best = _largest(1, total - 1, fits, max(1, total * ANSWER_BUDGET // size)) if total > 1 else None
    if best is None:
        kept, written, _ = attempt(1, honest=True)
        return kept, written
    log.info(f"Cut a glossary answer of {total} entries to {best} to stay within the budget.")
    kept, written, _ = made[best]
    return kept, written


# --- alerts -------------------------------------------------------------------------------------------------------

#: how bad a warning is, as CAP words it (`severity`), the worst first; a value that is none of them goes last
_SEVERITIES = ("extreme", "severe", "moderate", "minor")
#: how soon a warning acts (`urgency`), the soonest first
_URGENCIES = ("immediate", "expected", "future", "past")
#: how many of the warnings left out a note names
_NAMED_LEFT_OUT = 8
#: the most areas that match a `name` that are kept for a warning where all of them are too many. A kept area is an
#: area name and its warn cell id, about 40 characters, so 25 are about 1,000 characters: the 1.1 to 1.6 KB of a slimmed
#: warning plus that is 2.5 KB, so 15 warnings of a storm day still fit the budget, where a name that matches 1,500
#: areas of each is 60 KB
AREA_CAP = 25


def _worst_first(df: pl.DataFrame) -> pl.DataFrame:
    """Sort the warnings: the most severe first, then the most urgent, then the earliest onset; ties keep their order.

    Those for the place asked for need no sorting first, since a request for a place holds only them.
    """

    def rank(column: str, order: tuple[str, ...]) -> pl.Expr:
        return (
            pl.col(column)
            .str.to_lowercase()
            .replace_strict({word: index for index, word in enumerate(order)}, default=len(order), return_dtype=pl.Int8)
        )

    return df.sort(
        [rank("severity", _SEVERITIES), rank("urgency", _URGENCIES), pl.col("onset")],
        nulls_last=True,
        maintain_order=True,
    )


def _matching_areas(df: pl.DataFrame, name: str | None) -> tuple[list[list[str]], list[list[str]]]:
    """Give, for each warning, the area names and the warn cell ids that match the `name`; empty lists without one.

    A name that is no id matches the words of an area's name, one of digits the warn cell id.
    """
    from wetterdienst.provider.dwd.alerts.place import names_match  # noqa: PLC0415

    def keep(column: str, *, by_name: bool) -> list[list[str]]:
        return [
            [
                item
                for item in items or []
                if name is not None and (names_match([item], [], name) if by_name else names_match([], [item], name))
            ]
            for items in df.get_column(column).to_list()
        ]

    return keep("area_names", by_name=True), keep("warncell_ids", by_name=False)


def _slimmed(df: pl.DataFrame, areas: tuple[list[list[str]], list[list[str]]], cap: int | None) -> pl.DataFrame:
    """Give the warnings without their polygon and areas: `geometry` null, the lists those of `areas` or empty.

    A warning is mostly those three columns (a warning for a coast lists 1,700 areas). `areas` are those that match the
    name, of which `cap` are kept for each warning where it is given.
    """
    names, cells = ([match[:cap] for match in matches] for matches in areas)
    return df.with_columns(
        pl.lit(None, dtype=pl.String).alias("geometry"),
        pl.Series("area_names", names, dtype=pl.List(pl.String)),
        pl.Series("warncell_ids", cells, dtype=pl.List(pl.String)),
    )


def _cut_result(result: DwdWeatherAlertResult, df: pl.DataFrame) -> DwdWeatherAlertResult:
    """Give the result of the same snapshot with the warnings of `df`: the date of its data is still that of all."""
    return type(result)(
        df=df,
        granularity=result.granularity,
        language=result.language,
        snapshot=result.snapshot,
        snapshot_updated_at=result.data_updated_at,
        name_matched=result.name_matched,
        latitude=result.latitude,
        longitude=result.longitude,
        name=result.name,
        timestamp=result.timestamp,
        no_alerts_for_place=result.no_alerts_for_place,
    )


def _left_out_warnings(df: pl.DataFrame) -> str:
    """Name the warnings left out, `event (severity)`, as many as the note names, and how many more there are."""
    named = [f"{row['event']} ({row['severity']})" for row in df.head(_NAMED_LEFT_OUT).iter_rows(named=True)]
    more = df.height - len(named)
    return ", ".join(named) + (f" and {more:,} more" if more else "")


def _capped_warnings(df: pl.DataFrame, areas: tuple[list[list[str]], list[list[str]]], cap: int) -> str:
    """Name the warnings that have more matching areas than `cap`, `event (n match)`, as many as a note names."""
    counts = [
        (event, max(len(names), len(cells)))
        for event, names, cells in zip(df.get_column("event").to_list(), *areas, strict=True)
    ]
    over = [f"{event} ({count:,} match)" for event, count in counts if count > cap]
    shown = ", ".join(over[:_NAMED_LEFT_OUT])
    return shown + (f" and {len(over) - _NAMED_LEFT_OUT:,} more" if len(over) > _NAMED_LEFT_OUT else "")


def _alerts_note(
    *,
    shown: int,
    left_out: pl.DataFrame,
    name: str | None,
    point: bool,
    capped: str = "",
    cap: int | None = None,
    honest: bool = False,
    compact: bool = False,
) -> str:
    """Write the note of an `alerts` answer cut to the budget: what is left of a warning, which are, how to ask.

    `shown` is the number of warnings returned and `left_out` the rows of the others, `name` the name of the request
    and `point` whether it has a point. `cap` is the number of matching areas kept for each warning where they were
    capped, and `capped` the warnings that have more. `compact` names what is left out as the compact text has it (the
    tables `geometry` and `areas`) and not as the JSON does (`geometry`, `area_names`, `warncell_ids`).
    """
    if cap is not None:
        areas = f"the first {cap:,} of the areas that match the name are kept for each warning, and {capped} have more"
    elif name is not None:
        areas = "the areas that match the name are kept"
    elif point:
        areas = "no area is listed"
    else:
        areas = (
            "no area is listed: these are the warnings in force somewhere in Germany, and the answer does not say where"
        )
    left = (
        "the polygon (the table `geometry`) and the areas (the tables `area_names` and `warncell_ids`)"
        if compact
        else "the polygon (`geometry`) and the lists of areas (`area_names`, `warncell_ids`)"
    )
    text = (
        f"{_head(honest=honest)}{left} of each "
        f"warning are left out ({areas}); they are not available through this tool, the REST API, the command line and "
        "Python give them. "
    )
    placed = point or name is not None
    if left_out.is_empty():
        text += "The warning is returned." if shown == 1 else f"All {shown:,} warnings are returned."
        return (
            text if placed else f"{text} Pass a place (`latitude` and `longitude`, or `name`) for the warnings for it."
        )
    count = left_out.height
    words = "the first warning is" if shown == 1 else f"the first {shown:,} warnings are"
    text += (
        f"Of {shown + count:,} warnings {words} returned, the most severe first (then the most urgent, then the "
        f"earliest onset). The {count:,} left out {'is' if count == 1 else 'are'}: {_left_out_warnings(left_out)}. "
    )
    if name is not None:
        advice = "Ask for a smaller place: a more specific `name`, one area or its warn cell id."
    elif point:
        advice = "Ask for a smaller place: add a `name` of one area to the point (both must hold)."
    else:
        advice = "Pass a place, a point (`latitude` and `longitude`) or a `name`, for the warnings for it alone."
    return text + advice


def fit_alerts(
    result: DwdWeatherAlertResult,
    fmt: str,
    content: str | bytes,
    metadata: ResponseMetadata,
    render: Callable[[DwdWeatherAlertResult, ResponseMetadata], str],
    *,
    name: str | None = None,
    point: bool = False,
) -> tuple[str | bytes, ResponseMetadata]:
    """Cut an `alerts` tool answer to the budget in steps, each only where the one before is still over it (GH-4338).

    A warning is mostly its polygon and the areas it is issued for: one for a coast is 80,000 characters, and the
    answer for Kiel on 2026-11-23 was 184,612 for three warnings, so no warning can be kept with them and the answer
    fit. 1. The answer as it is, where it fits. 2. Every warning without its `geometry` and its lists of areas (for a
    `name`, the areas that match it are kept), everything else of it as it is: a few thousand characters each. 3. For a
    `name` that matches many areas (1,500 in a coast's warning), only the first `AREA_CAP` of them for each warning, the
    note naming the warnings that have more. 4. Where that is still over the budget, as many of those warnings as fit,
    whole, the most severe first (then the most urgent, then the earliest onset). A request for a place holds the
    warnings for it only, so none needs to go first for it. The `answer-truncated` warning of the block says what was
    left out of each warning, names the warnings left out and says how to ask for a narrower answer. Where not even one
    warning fits the worst is kept and the note says that the answer is still over the budget. `render` writes the
    answer of a cut result with the block it is given; `name` is the name of the request and `point` whether it has a
    point.

    The steps are the same in the compact text (GH-4622), measured on it: the text of a warning without its `geometry`
    and area tables, the areas that match the name kept in `area_names` or `warncell_ids`, the cap, the least severe
    warnings dropped; the note, a header warning, names those tables. As for `coverage`, whose answer changes form when
    it is cut, an answer within the budget is not held to room for the note of a cut of it (GH-4525).
    """
    if _size_in(content, fmt, metadata) <= ANSWER_BUDGET or result.df.is_empty():
        return content, metadata
    ordered = _worst_first(result.df)
    areas = _matching_areas(ordered, name)
    total = ordered.height
    # the caps to try: none, then `AREA_CAP` where a warning has more matching areas than that
    caps: list[int | None] = [None]
    if any(len(match) > AREA_CAP for matches in areas for match in matches):
        caps.append(AREA_CAP)
    tried: dict[tuple[int | None, int], tuple[str, ResponseMetadata, int]] = {}

    def attempt(count: int, cap: int | None, *, honest: bool = False) -> bool:
        slim = _slimmed(ordered, areas, cap)
        note = _alerts_note(
            shown=count,
            left_out=slim.slice(count),
            name=name,
            point=point,
            capped=_capped_warnings(ordered, areas, cap) if cap is not None else "",
            cap=cap,
            honest=honest,
            compact=fmt == "compact",
        )
        block = metadata.model_copy(
            update={
                "counts": metadata.counts.model_copy(update={"rows": count}),
                "warnings": [*metadata.warnings, ResponseWarning(code=ANSWER_TRUNCATED, message=note)],
            }
        )
        body = render(_cut_result(result, slim.head(count)), block)
        tried[cap, count] = (body, block, _size_in(body, fmt, block))
        return tried[cap, count][2] <= ANSWER_BUDGET

    # all the warnings first, with the caps in turn; the last cap is the one that drops warnings if it must
    cap = caps[-1]
    best = total if any(attempt(total, each) for each in caps) else None
    if best is not None:
        cap = next(each for each in caps if tried[each, total][2] <= ANSWER_BUDGET)
    elif total > 1:
        # from the size of the slimmed answer, which the warnings are cut from, and not of the unslimmed one, whose
        # polygons and areas would put the first probe near 1
        guess = max(1, total * ANSWER_BUDGET // tried[cap, total][2])
        best = _largest(1, total - 1, lambda count: attempt(count, cap), guess)
    if best is None:
        # not even the worst warning fits, slimmed as it is: it is kept, and the note says the answer is still over
        attempt(1, cap, honest=True)
        best = 1
    body, block, _ = tried[cap, best]
    log.info(f"Cut an alerts answer of {total} warnings to {best} to stay within the budget.")
    return body, block
