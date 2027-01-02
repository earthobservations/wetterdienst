# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The limits of the REST API: what a request may ask for, refused before anything is downloaded (GH-3065).

A request that would return more than the server allows is a 400 problem of the kind `limit-exceeded`, which
names the limit and says how to narrow the request. The limits are the `WD_RESTAPI_*` settings (the defaults are
`RESTAPI_MAX_STATIONS`, `RESTAPI_MAX_ROWS` and `RESTAPI_MAX_STREAM_ROWS` of `wetterdienst.settings`); 0 switches
one off. They hold for the REST API and the MCP tools, which are its routes; the library and the CLI have none.

- **stations**: how many stations one `values` or `history` request may read. Counted from the selection, which
  is a lookup in the station list the server already holds: a `rank` counts as that many. The rows of a `rank` are
  counted from the stations its walk reads as far as the list tells (`_station_ids_read`). For `interpolate` and
  `summarize`, how many stations with a record in the window lie within the widest radius of the request, which
  is the same lookup.
- **rows**: how many rows an answer sent as one body (JSON, GeoJSON, a chart) may have, and, for a streamed answer
  (NDJSON, CSV), a higher number. There is no row to count before the download, so the rows are *estimated*, as an
  upper bound: for each station, the readings its resolution can hold between the start of its record and the end
  of it, within the window of the request, times the parameters asked for. The end a station list states lags the
  data of a station that is still reporting, so one that is recent enough is counted to now (`counted_end`,
  GH-5149), and one that is a date (at midnight UTC, or of a list of local dates, GH-5231) to the end of that day.
  The periods the request reads narrow it as well: `periods=recent` of a provider that reads per period holds what
  that release reaches back
  (`_assumed_start`, with the span the request gives for the dataset), not the whole record of the station
  (GH-3249), and `periods=now` alone the days that release holds, as measured on the real files (`_now_span_of`,
  GH-3271). A station whose record is not published is counted from that assumed start too, so that a request
  without a `timestamp` is held to the limit as well; `drop_nulls` or a station with less data than its record
  makes the answer smaller.

A forecast has no record: a request for it without a `timestamp` is counted as the steps of one run, from now to the
horizon its network states (`TimeseriesRequest._forecast_horizon_of`, GH-4939).

The rows budget (`ui.row_budget`) counts what a request holds while it is built, which for some providers is more than
the rows returned: where one reads whole files (`TimeseriesRequest._reads_whole_files`), the files of the periods read,
parsed whatever the window (GH-4946), and else what the provider says reading a station holds
(`TimeseriesRequest._peak_rows_of`, GH-4997). `estimate_largest_station_rows_read` is that, in rows of the budget; the
rows limit does not count it.

The time span of a request is bounded through the rows: a window of a year of 1-minute readings is half a million
rows for one parameter, a century of daily ones is 36,500.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from pydantic import BaseModel, ConfigDict, Field

from wetterdienst.metadata.period import Period
from wetterdienst.metadata.resolution import Resolution, count_readings
from wetterdienst.ui.problems import ProblemError, ProblemKind

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    import polars as pl

    from wetterdienst.model.metadata import DatasetModel, ParameterModel
    from wetterdienst.model.request import DatasetRead, TimeseriesRequest
    from wetterdienst.model.result import StationsResult
    from wetterdienst.model.values import TimeseriesValues
    from wetterdienst.settings import Settings


class Limits(BaseModel):
    """The limits and the timeout this server holds requests to, 0 meaning none."""

    model_config = ConfigDict(extra="forbid")

    max_stations: int = Field(
        description="The most stations one `values` or `history` request may read; a `rank` counts as that many. "
        "For `interpolate` and `summarize`, the most stations with a record in the window within the radius of "
        "the request.",
    )
    max_rows: int = Field(
        description="The most rows (estimated) of an answer sent as one body: json, geojson, a chart, and the "
        "answer of `interpolate` and `summarize`.",
    )
    max_stream_rows: int = Field(
        description="The most rows (estimated) of an answer streamed as `ndjson` or `csv` by `stations` or `values`.",
    )
    max_files: int = Field(
        description="The most files one request may ask a data provider for, counted before the first is asked for, "
        "where the provider serves its data in many files (a week, a day or a year each); 0 for none.",
    )
    max_groups: int = Field(
        description="The most groups of an answer of `statistics`, held as the stations are read and sent as one body.",
    )
    max_rows_in_flight: int = Field(
        description="The most rows (estimated) that the answers being built hold together, over every request: one "
        "that would pass it waits for the others, up to half the timeout, else a 503 with `Retry-After`; a request "
        "of more rows than this is served alone; 0 for none.",
    )
    timeout: float = Field(
        description="The seconds a request may take until its answer begins, and a streamed answer between "
        "two chunks, else a 504. A `values` or `statistics` request that has read a station by then, a margin "
        "before this, is usually answered with those stations and a `timeout-partial` warning instead.",
    )
    stall_timeout: float = Field(
        description="The seconds a client of a streamed answer (`ndjson`, `csv`), or of another of more than "
        "256 KiB, may take nothing of it, after which its connection is cut and the answer is incomplete; 0 for none.",
    )
    max_concurrent: int = Field(
        description="The most requests under `/api` the server works on at once, else a 503 with `Retry-After`; "
        "0 for none.",
    )


def limits_of(settings: Settings) -> Limits:
    """Give the limits a server with these settings holds requests to."""
    return Limits(
        max_stations=settings.restapi_max_stations,
        max_rows=settings.restapi_max_rows,
        max_stream_rows=settings.restapi_max_stream_rows,
        max_files=settings.restapi_max_files,
        max_groups=settings.restapi_max_groups,
        max_rows_in_flight=settings.restapi_max_rows_in_flight,
        timeout=settings.restapi_timeout,
        stall_timeout=settings.restapi_stall_timeout,
        max_concurrent=settings.restapi_max_concurrent,
    )


def _refuse(
    limit: str,
    maximum: int,
    requested: int,
    message: str,
    *,
    tool_message: str | None = None,
    extra: dict[str, int] | None = None,
) -> ProblemError:
    return ProblemError(
        400,
        message,
        ProblemKind.LIMIT_EXCEEDED,
        extra={"limit": limit, "maximum": maximum, "requested": requested, **(extra or {})},
        tool_detail=tool_message,
    )


def selected_station_count(stations: StationsResult) -> int:
    """Count the stations a selection reads: those the window leaves, the one rule of `model.station_window` (GH-4426).

    A ranked selection stops at its `rank`, whatever the list holds. Every other selection is counted by the rule the
    walk reads by (`station_ids_read`), so the count is the stations read: a station that closed more than a year
    before the window is not counted, and is not read. A station is counted once, however many of the requested
    datasets it has: the unit is the station, not the dataset read. Stations named by id are exempt from the end of
    the rule and counted unless their list begins after the window, which the walk skips (`named_station_ids_read`);
    every station of a network that opted out of the rule (ECCC) is counted.
    """
    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415
    from wetterdienst.model.station_window import stations_read  # noqa: PLC0415

    count = stations.df.get_column("station_id").n_unique()
    if stations._stations_filter is StationsFilter.BY_RANK and stations._rank:  # noqa: SLF001
        return min(count, stations._rank)  # noqa: SLF001
    if (read := stations_read(stations)) is not None:
        return len(read)
    return count


def cut_to_stations_read(also: StationsResult, stations: StationsResult) -> StationsResult:
    """Give `also`, the same stations over a second window, with those alone whose second window may be read.

    The walk reads it for a station that returned rows in the request's own window, and the window of `also` says
    nothing about that. Left out is a station the walk does not open, one whose list begins after the window, and one
    whose list ends too far before it to have rows there, named or not, by the lag of `model.station_window`; where
    nulls are kept an end says nothing, as null rows are rows. Those kept may be more than are read, which is what a
    limit may count, not fewer.
    """
    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415
    from wetterdienst.model.station_window import can_have_data_in_window  # noqa: PLC0415

    if stations.df.is_empty():
        return also
    # the dates a station's rows lie between, where those of the list do not say it (`eccc/observation`)
    df = stations.request._record_bounds(stations.df)  # noqa: SLF001
    walked, _ = _ids_of_rows_and_files(stations, df)
    ranked = stations._stations_filter is StationsFilter.BY_RANK  # noqa: SLF001
    if ranked and stations._rank:  # noqa: SLF001
        # where the ends of the list leave fewer than `rank` places the longer walk is the whole list, and rows come
        # from `rank` stations at most: as many again are enough for those that turn out closed
        walked = walked.head(_station_ids_read(stations, df).len() + stations._rank)  # noqa: SLF001
    df = df.filter(df.get_column("station_id").is_in(walked.implode()))
    if stations.end is not None and "start_timestamp" in df.columns:
        # where nulls are kept, a station with none but null rows in the window is read for its reference years too
        start = stations.start if stations.options.drop_nulls_effective else None
        df = df.filter(can_have_data_in_window(df, start, stations.end))
    if ranked:
        # these are the stations: a rank over the second window would take others
        also = replace(also, _stations_filter=StationsFilter.ALL, _rank=None)
    ids = df.get_column("station_id").unique()
    return replace(also, df=also.df.filter(also.df.get_column("station_id").is_in(ids.implode())))


def check_station_count(count: int, limits: Limits, *, by_region: bool = False, in_window: bool = False) -> None:
    """Refuse a request that reads more stations than the limit, naming how to read fewer.

    The count is of stations, once each whatever the datasets read for it. `in_window` is whether the window left out
    stations of the selection (`model.station_window.window_cut_stations`), which the text then says (GH-4426).

    A selection by `region` reads every station its provider lists under it, which none of `rank`, `distance` or a box
    narrows: it is told fewer regions or the ids of the stations (GH-4418).
    """
    if limits.max_stations and count > limits.max_stations:
        what = "stations that can have data in the window" if in_window else "stations"
        head = f"This request reads {count} {what}, more than the {limits.max_stations} this server allows for one"
        if by_region:
            message = (
                f"{head} request. A `region` selects every station its provider lists under it: name fewer regions, "
                "or the stations by their ids (`stations`). Request the rest in further calls."
            )
        else:
            message = (
                f"{head} request. Name fewer stations, or narrow the selection: a smaller `rank`, a smaller "
                "`distance` or bounding box. Request the rest in further calls."
            )
        error = _refuse("stations", limits.max_stations, count, message)
        raise error


def check_stations_in_reach(count: int, limits: Limits, *, distance: str) -> None:
    """Refuse an `interpolate` or `summarize` request whose radius reaches more stations than the limit.

    Those are the stations the request may read, as it reads outwards from the point until it has what it needs
    and a station without readings is read as well; `distance` names the field that narrows it.
    """
    if limits.max_stations and count > limits.max_stations:
        message = (
            f"This request reaches {count} stations, more than the {limits.max_stations} this server allows for one "
            f"request. Narrow the radius: a smaller `{distance}`, `{distance}_smooth` or "
            f"`{distance}_patchy`, or fewer parameters."
        )
        error = _refuse("stations", limits.max_stations, count, message)
        raise error


#: earlier than any record read file by file
_EARLIEST = dt.datetime(1800, 1, 1, tzinfo=dt.UTC)


def check_files(
    stations: StationsResult, limits: Limits, *, nearest: int | None = None, also: StationsResult | None = None
) -> None:
    """Refuse a request that would ask the provider for more files than the limit, before the first (GH-5316).

    Counted are the stations the request reads, or the `nearest` of a ranking around a point, which an interpolation
    or a summary needs at least: which further ones it reads is known only as it reads. A reader that cannot count
    its files beforehand (`TimeseriesValues._files_of`) counts as none and is not refused. The refusal names the
    longest window, ending where the request's does, that would fit. `also` are the same stations over a second window
    the request reads (the reference years of `statistics`), with the stations read over it (`cut_to_stations_read`),
    whose files are counted with these.
    """
    if not limits.max_files or stations.df.is_empty():
        return
    if nearest is None:
        station_ids = _station_ids_read(stations, stations.df).to_list()
    else:
        station_ids = stations.df.get_column("station_id").unique(maintain_order=True).head(nearest).to_list()
    # a stand-in for a result, as the tests of the other limits hand in, counts no files
    reader = getattr(stations, "values", None)
    values = reader() if reader is not None else None
    if not hasattr(values, "_count_files"):
        return
    start = stations.start
    end = stations.end
    files = values._count_files(station_ids, start, end)  # noqa: SLF001
    if also is not None and files <= limits.max_files:
        ids = also.df.get_column("station_id").unique(maintain_order=True).to_list()
        of_also = also.values()._count_files(ids, also.start, also.end)  # noqa: SLF001
        if files + of_also > limits.max_files:
            msg = (
                f"This request would ask the data provider for about {files + of_also:,} files, {of_also:,} of them "
                f"for the reference years, more than the {limits.max_files:,} this server asks for in one request. Ask "
                "for fewer stations or datasets, or a shorter `reference` period."
            )
            error = _refuse("files", limits.max_files, files + of_also, msg)
            raise error
    if files <= limits.max_files:
        return
    head = (
        f"This request would ask the data provider for about {files:,} files, more than the {limits.max_files:,} "
        "this server asks for in one request."
    )
    days = _days_that_fit(values, stations, station_ids, limits.max_files)
    # a point request names no stations, and a file holds a whole dataset for most readers
    named = ["stations"] if nearest is None else []
    named += ["datasets", "parameters"] if values._files_by_parameter else ["datasets"]  # noqa: SLF001
    fewer = f"fewer {' or '.join(named)}"
    if days:
        advice = f"Ask for a `timestamp` window of at most {days:,} days, or {fewer}."
    else:
        # a file that holds the whole record is asked for whatever the window is, which is then no way to fewer
        last = min(end or dt.datetime.now(dt.UTC), dt.datetime.now(dt.UTC))
        a_day = values._count_files(station_ids, last - dt.timedelta(days=1), last)  # noqa: SLF001
        window = "a shorter `timestamp` window, or " if a_day <= limits.max_files else ""
        advice = f"Ask for {window}{fewer}."
    message = f"{head} {advice}"
    extra = {"fits_days": days} if days else {}
    error = _refuse("files", limits.max_files, files, message, extra=extra)
    raise error


def _days_that_fit(
    values: TimeseriesValues,
    stations: StationsResult,
    station_ids: list[str],
    maximum: int,
) -> int:
    """Give the days of the longest window that fits, ending where the request's does, 0 for none.

    A request without dates reads the whole record: its window ends at the latest end the list states, now at most.
    """
    now = dt.datetime.now(dt.UTC)
    if stations.end is not None:
        last = min(stations.end, now)
    else:
        ended = stations.df.filter(stations.df.get_column("station_id").is_in(station_ids))
        last = min(cast("dt.datetime | None", ended.get_column("end_timestamp").max()) or now, now)
    start = stations.start or _EARLIEST
    if last <= start:
        return 0
    fits, too_long = 0, (last - start).days + 1
    while too_long - fits > 1:
        days = (fits + too_long) // 2
        if values._count_files(station_ids, last - dt.timedelta(days=days), last) <= maximum:  # noqa: SLF001
            fits = days
        else:
            too_long = days
    return fits


def check_rows(
    rows: int,
    limits: Limits,
    *,
    streamed: bool,
    holds: bool = False,
    reads: bool = False,
    read_maximum: int | None = None,
    reference_rows: int = 0,
) -> None:
    """Refuse an answer of more rows than the limit of its kind, saying what to change.

    An answer sent as one body that would fit a stream is told to stream. An MCP tool is told the three ways that
    work through a tool (a shorter window, fewer parameters, fewer stations) and not to stream: a tool's answer is
    one body that an assistant reads whole, so a longer one is no help to it (GH-3464).

    `reads` is a request that chooses its rows (`filter`, `first`, `statistics`): the rows are what it reads and not
    what it returns, so it is told so, and the way to fewer is a narrower request (GH-4436). `read_maximum` is the
    limit of such a read where it is not the stream limit alone: a request whose answer is one body reads as many as the
    larger of the two (`rows` where that is the larger). A request that `holds` every row it reads (a `sort` with
    nothing to cut) is told to add a `first` or a `filter`, which read the whole record and keep the rows chosen, or to
    drop `sort`. `reference_rows` of the rows are those of the reference years of `statistics`, which no `timestamp`
    narrows.
    """
    maximum = limits.max_stream_rows if streamed else limits.max_rows
    name = "stream_rows" if streamed else "rows"
    if read_maximum is not None:
        maximum, name = read_maximum, "stream_rows" if read_maximum == limits.max_stream_rows else "rows"
    if not maximum or rows <= maximum:
        return
    narrow = "Ask for a shorter `timestamp` window, fewer `parameters` or fewer stations"
    if reference_rows:
        narrow = (
            f"About {reference_rows:,} of them are the reference years': ask for a shorter `reference` period or "
            "`timestamp` window, fewer `parameters` or fewer stations"
        )
    keeps = f"{narrow}, add `first` or a `filter` to choose rows from the whole record, or drop `sort`."
    if reads:
        what, advice = "this server reads for one request", f"{narrow}."
    elif streamed:
        what, advice = "this server streams", f"{narrow}."
    else:
        what = "this server sends as one answer"
        streamable = not limits.max_stream_rows or rows <= limits.max_stream_rows
        advice = (
            f"{narrow}, or use `format=ndjson` or `format=csv`, which are streamed and allow more."
            if streamable
            else f"{narrow}."
        )
        if holds:
            # a `sort` holds every row it reads, in a stream too: the way out is to choose fewer rows from the record
            advice = keeps
    verb = "read" if reads else "return"
    head = f"This request would {verb} about {rows:,} rows, more than the {maximum:,} {what}."
    tool_advice = keeps if holds and not reads else f"{narrow}."
    error = _refuse(name, maximum, rows, f"{head} {advice}", tool_message=f"{head} {tool_advice}")
    raise error


def check_chosen_rows(
    rows: int,
    limits: Limits,
    *,
    so_far: bool = False,
    first: bool = True,
    sort: bool = False,
    max_rows: int | None = None,
) -> None:
    """Refuse an answer whose rows chosen by `first` or `filter` are more than the limit of one body.

    A request with `first` or a `filter` reads more than `rows` whatever its format, so that a record can be searched,
    and the rows it chooses are held before they are sent, so they are held to `rows`, the limit of an answer sent as
    one body, in every format. They are known only as the values are read, so this is told then, and names what makes
    them fewer. `so_far` is for a walk stopped at the limit: the rows are those held when it was stopped.

    `first` is whether the request has one. Without it (a `filter` alone, or with a `sort`) the way out is a tighter
    `filter`, a `first` (after a `sort`, which it needs; one the request has is not asked for again), a `max_rows` (a
    smaller one where the request has one above `rows`), and, over REST for a `filter` alone, a stream, which sends the
    rows as they are read and holds none. An MCP tool has no stream, so its text leaves that out (GH-4436).
    """
    maximum = limits.max_rows
    if not maximum or rows <= maximum:
        return
    count = f"{rows:,} rows so far" if so_far else f"{rows:,} rows"
    head = f"The options chose {count}, more than the {maximum:,} this server holds and sends as one answer."
    tool_message = None
    if first:
        message = (
            f"{head} Ask for a smaller `first`, add a `filter`, name fewer parameters and stations, or, where rows "
            "tie over many stations, add `timestamp` to `sort` to tell them apart."
        )
    else:
        ways = ["Tighten the `filter`"]
        ways.append(
            "add `first` to keep the first rows of each station"
            if sort
            else "add `sort` and `first` to keep the first rows of each station"
        )
        if max_rows is None:
            ways.append("cut the answer with `max_rows`")
        elif max_rows > maximum:
            ways.append("ask for a smaller `max_rows`")
        ways += ["ask for a shorter `timestamp` window", "or name fewer parameters and stations"]
        message = f"{head} {', '.join(ways)}."
        if not sort and (not limits.max_stream_rows or limits.max_stream_rows > maximum):
            tool_message = message
            message += " Or stream it: `format=ndjson` and `format=csv` send the rows as they are read and hold none."
    error = _refuse("rows", maximum, rows, message, tool_message=tool_message)
    raise error


def check_chosen_groups(groups: int, limits: Limits, *, so_far: bool = False) -> None:
    """Refuse a `statistics` answer whose groups are more than the limit of one body, saying what to change.

    The groups are held as the stations are read, and an answer is one body, so they are held to `max_groups`
    (`groups`), in every format. They are known only as the values are read, so this is told then. `so_far` is for a
    walk stopped at the limit: the groups are those held when it was stopped.
    """
    maximum = limits.max_groups
    if not maximum or groups <= maximum:
        return
    count = f"{groups:,} groups so far" if so_far else f"{groups:,} groups"
    head = f"The statistics made {count}, more than the {maximum:,} this server holds and sends as one answer."
    message = (
        f"{head} Drop a column of `by`, add `having`, or `sort` with `first`, or narrow the request with `filter`, a "
        "shorter `timestamp` window, or fewer parameters and stations."
    )
    error = _refuse("groups", maximum, groups, message)
    raise error


def check_series_count(series: int, maximum: int) -> None:
    """Refuse a `statistics` request of more series (stations times parameters) than an answer reports.

    A series has a header of its own (its report and the statistics over its groups), so the series of an answer are
    bounded, as the series of the report of `values` are: the totals count all of them, the answer lists these.
    """
    if series <= maximum:
        return
    message = (
        f"This request has {series} series, more than the {maximum} an answer reports: name fewer stations or "
        "parameters, or ask in several requests."
    )
    error = _refuse("series", maximum, series, message)
    raise error


def check_trend_count(trends: int, maximum: int) -> None:
    """Refuse a `statistics` request with `trend` that asks for more trends than the server computes in one request."""
    if trends <= maximum:
        return
    message = (
        f"This request asks for {trends:,} trends, more than the {maximum:,} computed in one: name fewer stations, "
        "parameters or aggregates, leave `month` out of `by`, or ask in several requests."
    )
    error = _refuse("trends", maximum, trends, message)
    raise error


def check_point_rows(rows: int, limits: Limits) -> None:
    """Refuse an `interpolate` or `summarize` answer of more rows than `rows`, saying what to change.

    The answer is one body, and a point request names no stations (the radius chooses them), so the advice is a
    shorter window or fewer parameters, the same over REST and through a tool (the CLI has no limits). Not fewer
    stations, and not `format=ndjson` or `format=csv`: these routes have no ndjson and their csv is not streamed, it
    is one body held to this same limit (GH-3576).
    """
    if not limits.max_rows or rows <= limits.max_rows:
        return
    head = (
        f"This request would return about {rows:,} rows, more than the {limits.max_rows:,} "
        "this server sends as one answer."
    )
    message = f"{head} Ask for a shorter `timestamp` window or fewer `parameters`."
    error = _refuse("rows", limits.max_rows, rows, message)
    raise error


#: where the record of a station is assumed to begin if its provider publishes none and the dataset has historical
#: data, or the request has no span to give for its recent data (`_recent_span_of`): before the oldest archive of that
#: kind the library reads (IMGW's begins in 1951). It matters for the datasets
#: that need no date, as a request for the others has the window of its `timestamp`; a station list that
#: publishes its record is not estimated from this. From 1950, daily readings are about 27,000 rows a parameter
_ASSUMED_RECORD_START = dt.datetime(1950, 1, 1, tzinfo=dt.UTC)
#: how far back a dataset of recent data reaches (DWD's `recent` holds about 500 days) and one of current data (a day
#: or so), as a margin over what they hold
_ASSUMED_RECENT_SPAN = dt.timedelta(days=731)
_ASSUMED_NOW_SPAN = dt.timedelta(days=2)


def _assumed_start(
    periods: Iterable[Period], end: dt.datetime, recent_span: dt.timedelta = _ASSUMED_RECENT_SPAN
) -> dt.datetime | None:
    """Give where the data of the periods is assumed to begin, to count what a request reads from them.

    The widest period counts: historical data from `_ASSUMED_RECORD_START`, recent data `recent_span` (two years,
    unless the provider says otherwise) and current data two days before `end`. Forecasts (`future`) have no record,
    so None: they are counted from the horizon of their run (`_span_returned`).
    """
    periods = set(periods)
    if Period.HISTORICAL in periods:
        return _ASSUMED_RECORD_START
    if Period.RECENT in periods:
        return end - recent_span
    if Period.NOW in periods:
        return end - _ASSUMED_NOW_SPAN
    return None


def _start_of_periods_read(
    request: TimeseriesRequest, dataset: DatasetModel, periods: set[Period], end: dt.datetime
) -> dt.datetime | None:
    """Give where what a request reads from the periods begins, if they hold less than the record of a station.

    The release of `recent` reaches back as far as the request says for the dataset (`_recent_span_of`), that of `now`
    as far as it says for that (`_now_span_of`; `now` is the periods read only when it is alone, `recent` having the
    wider reach). None where `historical` is read, or the request has no span to give: the record is counted.
    """
    if Period.HISTORICAL in periods:
        return None
    if Period.RECENT in periods:
        span = request._recent_span_of(dataset)  # noqa: SLF001
    elif Period.NOW in periods:
        span = request._now_span_of(dataset)  # noqa: SLF001
    else:
        span = None
    return end - span if span is not None else None


def _utc(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo else value.replace(tzinfo=dt.UTC)


def _ids_of_rows_and_files(stations: StationsResult, df: pl.DataFrame) -> tuple[pl.Series, set[str] | None]:
    """Give the stations of `df` whose files a request reads, and of a rank those that return rows, else None.

    A station that takes a place for its lagging end may have closed, and the walk then reads on: the files are those of
    the longer of the two walks. Of a rank's stations, those that take no place are read and return no rows: by the list
    they have none.
    """
    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415

    ids = _station_ids_read(stations, df)
    if stations._stations_filter is not StationsFilter.BY_RANK:  # noqa: SLF001
        return ids, None
    longer = _station_ids_read(stations, df, by_list_end=True)
    walked = df.filter(df.get_column("station_id").is_in(ids.implode()))
    return (longer if longer.len() > ids.len() else ids), set(_ids_taking_a_place(stations, walked))


def _station_ids_read(stations: StationsResult, df: pl.DataFrame, *, by_list_end: bool = False) -> pl.Series:
    """Give the ids of the stations the estimate counts, in the order of the list `df`: the window's, or a rank's.

    A ranked walk reads outwards until `rank` stations have returned data, so it reads past a station that has none.
    Counted are the stations up to the `rank`-th that takes a place (`_ids_taking_a_place`), those before it
    included, as the walk reads them; all of them where fewer than `rank` take one (GH-5002). A station that takes a
    place and is empty all the same is not known before it is read: the walk reads one more then, which this does not
    count.

    With `by_list_end` the places are those the ends of the list give as they stand: a station that ended some days ago
    then takes none, and the walk that finds it closed reads on to these.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter  # noqa: PLC0415
    from wetterdienst.model.station_window import stations_read  # noqa: PLC0415

    ids = df.get_column("station_id").unique(maintain_order=True)
    if stations._stations_filter is StationsFilter.BY_RANK and stations._rank:  # noqa: SLF001
        places = ids.filter(ids.is_in(_ids_taking_a_place(stations, df, by_list_end=by_list_end).implode()))
        if places.len() < stations._rank:  # noqa: SLF001
            return ids
        last = places[stations._rank - 1]  # noqa: SLF001
        return ids.head(cast("int", (ids == last).arg_max()) + 1)
    if (read := stations_read(stations)) is not None:
        return pl.Series(ids.name, read, dtype=ids.dtype)
    return ids


def _ids_taking_a_place(stations: StationsResult, df: pl.DataFrame, *, by_list_end: bool = False) -> pl.Series:
    """Give the ids of the stations of `df` that the list leaves data for in what a ranked request reads.

    That is the window, else what the releases read hold where `historical` is not one of them. The end of a station
    is the one its rows are counted to (`counted_end`). A list without bounds, or a request with no such start,
    leaves every station its place. With `by_list_end` the end of a station is compared exactly, but for one that the
    lag of `limit_to_window` before now still keeps.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.request import limit_to_window  # noqa: PLC0415
    from wetterdienst.model.station_order import counted_end  # noqa: PLC0415

    ids = df.get_column("station_id")
    if not {"start_timestamp", "end_timestamp"} <= set(df.columns):
        return ids
    now = dt.datetime.now(dt.UTC)
    start, end = stations.start, stations.end
    if start is None or end is None:
        start, end = _start_of_releases(stations, now), now
    if start is None:
        return ids
    if by_list_end:
        ending_in_it = limit_to_window(df, start, end, end_buffer_days=0)
        still_reporting = limit_to_window(df, now, end)
        return pl.concat([ending_in_it, still_reporting]).get_column("station_id")
    local_date_ends = stations.request._local_date_ends  # noqa: SLF001
    return limit_to_window(
        df.with_columns(counted_end(now, local_date_ends)), start, end, end_buffer_days=0
    ).get_column("station_id")


def _start_of_releases(stations: StationsResult, now: dt.datetime) -> dt.datetime | None:
    """Give where what a request without a window reads begins, None where it reads a record from its start."""
    request = stations.request
    if not request._selects_by_period:  # noqa: SLF001
        return None
    requested = set(cast("set[Period]", request.periods))
    starts = []
    for parameter in stations.parameters:
        dataset = parameter.dataset
        periods = requested & set(dataset.periods) or set(dataset.periods)
        start = _start_of_periods_read(request, dataset, periods, now)
        if start is None:
            return None
        starts.append(start)
    return min(starts, default=None)


#: the rows of the budget below which what a provider says it holds (`_peak_rows_of`) is not reserved: about 100 MB
UNCOUNTED_PEAK_ROWS = 100_000
#: what a cell of a wide row weighs next to a row of the long shape, measured once (GH-4899): a wide row of 14
#: parameters, with every quality flag, built as dicts and their JSON, took about 5.4 KB, a long row about 1 KB
WIDE_CELL_WEIGHT = 0.4
#: what a cell of a file that is read whole weighs while it is parsed, next to a row of the long shape (about 1 KB),
#: measured once (GH-4946, macOS, DWD, 20 requests at once for a week of one parameter of station 01975, peak over the
#: start divided by 20): `daily/kl` 39 MB for 33,000 readings of 14 parameters (86 bytes a cell), `10_minutes/
#: temperature_air` 244 MB for the decade file of about 525,000 readings of 6 (77), `hourly/temperature_air` 205 MB for
#: 675,000 readings of 3 (100). 0.12 is 120 bytes a cell, a fifth over the largest
READ_CELL_WEIGHT = 0.12


def estimate_rows(stations: StationsResult, *, held: bool = False) -> int:
    """Estimate, as an upper bound, the rows `values` returns for the stations selected, see this module's docstring.

    With `held` the rows are the weight of what the answer holds while it is built (`ui.row_budget`), where a wide row
    holds a cell for each parameter: it is no limit of the rows an answer may have.
    """
    return sum(_rows_by_station(stations, held=held).values())


def estimate_largest_station_rows(stations: StationsResult, *, held: bool = False) -> int:
    """Estimate, as an upper bound, the rows of the largest station: what a read one station at a time holds at once.

    A stream, `first`, `filter` and `statistics` read so; `estimate_rows` is what an answer of one body holds.
    `held` weighs a wide row by its cells as `estimate_rows` does.
    """
    return max(_rows_by_station(stations, held=held).values(), default=0)


def estimate_largest_station_rows_read(stations: StationsResult) -> int:
    """Estimate, in rows of the budget, what the largest station's files hold while they are read (GH-4946).

    A provider that reads a station's files whole (`TimeseriesRequest._reads_whole_files`) holds the record its files
    cover while it parses them, which is more than the rows of a window: a week of one parameter of a station of 33,000
    daily readings is counted by the whole file, not by 7 rows. The unit is the budget's: a row of the long shape,
    about 1 KB, and a cell of a file `READ_CELL_WEIGHT` of it. Another provider says what a read holds
    (`_peak_rows_of`), which counts from `UNCOUNTED_PEAK_ROWS` up. 0 where neither says anything, so that
    `max(returned, read)` is the rows returned. The rows limit does not count this: it is what an answer returns.
    """
    return max(_estimate_by_station(stations)[1].values(), default=0)


def estimate_point_rows_read(stations: StationsResult, *, interpolated: bool) -> int:
    """Estimate, in rows of the budget, what `interpolate` or `summarize` holds of the station files it reads (GH-4998).

    The stations of `stations` are those in reach of the point, nearest first. The walk reads them one at a time and
    keeps little of each, so it is the largest of the first few that is held, not their sum: a summary ends at the
    first stations with data, an interpolation at those that surround the point. The walk goes on until every
    parameter has its stations, so the first few are those of each dataset: a dense network does not push a sparser
    one out of sight. Measured for DWD with 6 files read: 1.2 times the estimate of one hourly station, under it for
    daily data.
    """
    import polars as pl  # noqa: PLC0415

    nearest = (
        stations.df.unique(["station_id", "resolution", "dataset"], keep="first", maintain_order=True)
        .filter(pl.int_range(pl.len()).over("resolution", "dataset") < (9 if interpolated else 3))
        .get_column("station_id")
    )
    ids = nearest.unique(maintain_order=True)
    near = replace(stations, df=stations.df.filter(stations.df.get_column("station_id").is_in(ids.implode())))
    largest = estimate_largest_station_rows_read(near)
    return math.ceil(largest * 1.25) if interpolated and ids.len() > 1 else largest


def _rows_by_station(stations: StationsResult, *, held: bool = False) -> dict[str, int]:
    """Estimate the rows of each station the request reads, all its datasets together: `estimate_rows` is their sum."""
    return _estimate_by_station(stations, held=held)[0]


def _estimate_by_station(stations: StationsResult, *, held: bool = False) -> tuple[dict[str, int], dict[str, int]]:
    """Estimate for each station the rows the answer returns and the rows its files hold while they are read.

    The second is what reading the station holds, in the rows of the budget
    (`estimate_largest_station_rows_read`), and nothing where the provider does not say (its rows are the first). A
    dataset of `future` periods alone, which has no record, is counted from the horizon of its forecast where the
    request names no window (`_forecast_horizon_of`, GH-4939).
    """
    from wetterdienst.model.request import DatasetRead  # noqa: PLC0415
    from wetterdienst.model.station_order import counted_end  # noqa: PLC0415

    df = stations.df
    if df.is_empty() or not stations.parameters:
        return {}, {}
    # the dates a station's rows lie between, where those of the list do not say it (`eccc/observation`)
    df = stations.request._record_bounds(df)  # noqa: SLF001
    ids_read, returning = _ids_of_rows_and_files(stations, df)
    df = df.filter(df.get_column("station_id").is_in(ids_read.implode()))
    parameters_of: dict[tuple[str, str], list[ParameterModel]] = {}
    for parameter in stations.parameters:
        key = (parameter.dataset.resolution.name, parameter.dataset.name.lower())
        parameters_of.setdefault(key, []).append(parameter)
    tidy = stations.options.tidy
    window_start = _utc(stations.start) if stations.start else None
    window_end = _utc(stations.end) if stations.end else None
    request = stations.request
    # resolved to the set of periods the request reads, by its __post_init__
    requested_periods = set(cast("set[Period]", request.periods)) if request._selects_by_period else set()  # noqa: SLF001
    has_bounds = {"start_timestamp", "end_timestamp"} <= set(df.columns)
    rows: dict[str, int] = {}
    read: dict[str, int] = {}
    # the datasets read at each station, for a provider that says what that holds (`_peak_rows_of`, GH-4997)
    reads: dict[str, list[DatasetRead]] = {}
    now = dt.datetime.now(dt.UTC)
    if has_bounds:
        df = df.with_columns(counted_end(now, request._local_date_ends).alias("counted_end"))  # noqa: SLF001
    # the walk asks no file of a station whose record begins after the window (`values._begins_after_window`)
    unread = _ids_beginning_after(df, window_end)
    for row in df.select(
        "station_id",
        "resolution",
        "dataset",
        *(["start_timestamp", "end_timestamp", "counted_end"] if has_bounds else []),
    ).iter_rows(named=True):
        parameters = parameters_of.get((row["resolution"], row["dataset"]))
        if not parameters:
            continue
        record_start = _utc(row["start_timestamp"]) if row.get("start_timestamp") else None
        record_end = _utc(row["end_timestamp"]) if row.get("end_timestamp") else None
        dataset = parameters[0].dataset
        stated_end = _utc(row["counted_end"]) if row.get("counted_end") else None
        starts, end = _span_returned(request, dataset, (window_start, window_end), (record_start, stated_end), now)
        # the periods the request reads, where the provider reads per period, hold less than the record of a station
        # if `historical` is not among them (`recent`, `now`): bound by what they hold
        read_periods = requested_periods & set(dataset.periods) or set(dataset.periods)
        narrowed = _start_of_periods_read(request, dataset, read_periods, end) if requested_periods else None
        if narrowed is not None:
            starts.append(narrowed)
        station_id = row["station_id"]
        record, window = (record_start, record_end), (window_start, window_end)
        read_rows = 0 if station_id in unread else _rows_read_of(request, parameters, record, window, now=now)
        if read_rows:
            read[station_id] = read.get(station_id, 0) + read_rows
        if station_id not in unread and not request._reads_whole_files:  # noqa: SLF001
            reads.setdefault(station_id, []).append(DatasetRead(station_id, parameters, record_start, record_end))
        if not starts or (returning is not None and station_id not in returning):
            continue
        readings = count_readings(dataset.resolution.value, max(starts), end)
        per_reading = len(parameters) if tidy else (max(1, round(len(parameters) * WIDE_CELL_WEIGHT)) if held else 1)
        rows[station_id] = rows.get(station_id, 0) + (readings or 0) * per_reading
    _add_peaks(read, request, reads, (window_start, window_end), now)
    return rows, read


def _add_peaks(
    read: dict[str, int],
    request: TimeseriesRequest,
    reads: dict[str, list[DatasetRead]],
    window: tuple[dt.datetime | None, dt.datetime | None],
    now: dt.datetime,
) -> None:
    """Add what the provider says reading each station holds to `read`; under about 100 MB is not counted."""
    for station_id, of_station in reads.items():
        peak = request._peak_rows_of(of_station, window, now)  # noqa: SLF001
        if peak >= UNCOUNTED_PEAK_ROWS:
            read[station_id] = peak


def _span_returned(
    request: TimeseriesRequest,
    dataset: DatasetModel,
    window: tuple[dt.datetime | None, dt.datetime | None],
    record: tuple[dt.datetime | None, dt.datetime | None],
    now: dt.datetime,
) -> tuple[list[dt.datetime], dt.datetime]:
    """Give the starts (the latest counts) and the end of the readings a station and dataset may return.

    The window and the record of the station bound them. A station whose record is not published, in a request with
    no start, is counted from the start its dataset assumes (from its record if the request has no span to give for its
    recent data). A dataset of `future` periods alone has no record: a request that names no window is counted from now
    to the horizon of its forecast (GH-4939).
    """
    window_start, window_end = window
    record_start, record_end = record
    dataset_periods = set(dataset.periods)
    if dataset_periods == {Period.FUTURE} and window_start is None:
        first, last = _forecast_span(request, dataset, now)
        return [first], last
    starts = [t for t in (window_start, record_start) if t]
    end = min([t for t in (window_end, record_end) if t] or [now])
    if not starts:
        span = request._recent_span_of(dataset)  # noqa: SLF001
        assumed = _assumed_start(dataset_periods, end, span or _ASSUMED_RECENT_SPAN)
        if assumed is not None:
            starts.append(assumed if span is not None else _ASSUMED_RECORD_START)
    return starts, end


def _ids_beginning_after(df: pl.DataFrame, window_end: dt.datetime | None) -> set[str]:
    """Give the stations whose record begins after the window in every row, a row for each of its datasets.

    A row without a start says nothing about its dataset, so its station is not one of them.
    """
    if window_end is None or "start_timestamp" not in df.columns:
        return set()
    began: dict[str, bool] = {}
    for station_id, start in df.select("station_id", "start_timestamp").iter_rows():
        began[station_id] = began.get(station_id, True) and start is not None and _utc(start) > window_end
    return {station_id for station_id, after in began.items() if after}


def _rows_read_of(
    request: TimeseriesRequest,
    parameters: list[ParameterModel],
    record: tuple[dt.datetime | None, dt.datetime | None],
    window: tuple[dt.datetime | None, dt.datetime | None],
    *,
    now: dt.datetime,
) -> int:
    """Estimate, in rows of the budget, what the files of a station and dataset hold while they are parsed, 0 if none.

    A provider that reads whole files (`_reads_whole_files`) reads the files of the periods it reads for the dataset
    (`_periods_of`) whatever the window: the record of the station, from where the release of the periods begins
    (`_recent_read_start_of`, else `_start_of_periods_read`; for a station whose record is not published, from the
    start its dataset assumes, as the rows returned count it) to its end. Where `historical` is read and the provider
    cuts it into files (`_historical_files_of`), only those that overlap the window, and the files of the other
    periods read, which are counted whole as well. A cell of a file weighs `READ_CELL_WEIGHT`, the cells being the
    readings times the columns of readings of the dataset (`_read_columns_of`: the files hold all of them, whichever
    were asked for). Reading `historical` adds what finding its files holds (`_file_index_rows_of`).
    """
    if not request._reads_whole_files:  # noqa: SLF001
        return 0
    dataset = parameters[0].dataset
    periods: set[Period] = set()
    if request._selects_by_period:  # noqa: SLF001
        periods = request._periods_of(dataset)  # noqa: SLF001
        if not periods:
            # the window reaches no release: nothing is read
            return 0
    record_start, record_end = record
    end = record_end or now
    start = record_start
    if start is None:
        span = request._recent_span_of(dataset)  # noqa: SLF001
        assumed = _assumed_start(set(dataset.periods), end, span or _ASSUMED_RECENT_SPAN)
        start = None if assumed is None else (assumed if span is not None else _ASSUMED_RECORD_START)
    if start is None:
        return 0
    spans = _spans_read(request, dataset, periods, (start, end), window, now=now)
    # `subdaily` names no interval (three readings a day, four of the extreme wind): counted at 6 hours
    resolution = dataset.resolution.value
    resolution = Resolution.HOUR_6 if resolution is Resolution.SUBDAILY else resolution
    readings = sum(count_readings(resolution, first, last) or 0 for first, last in spans)
    # a dataset with no release of its own (the solar and hourly urban data) has one file under every period, which is
    # parsed once for each period read
    if len(spans) == 1 and request._recent_span_of(dataset) is None:  # noqa: SLF001
        readings *= max(len(periods & set(dataset.periods)), 1)
    # found once for a request that reads `historical`, whether its window narrows the files or not (GH-5004)
    index = request._file_index_rows_of(dataset) if Period.HISTORICAL in periods else 0  # noqa: SLF001
    return math.ceil(readings * request._read_columns_of(dataset, parameters) * READ_CELL_WEIGHT) + index  # noqa: SLF001


def _spans_read(
    request: TimeseriesRequest,
    dataset: DatasetModel,
    periods: set[Period],
    record: tuple[dt.datetime, dt.datetime],
    window: tuple[dt.datetime | None, dt.datetime | None],
    *,
    now: dt.datetime,
) -> list[tuple[dt.datetime, dt.datetime]]:
    """Give the spans of time the files of the periods read cover: one, or the cut `historical` files and the rest."""

    def since_release(read: set[Period]) -> tuple[dt.datetime, dt.datetime]:
        start, end = record
        # where the release of `recent` is measured, it begins there and no `_recent_span_of` back from the end
        if Period.RECENT in read and Period.HISTORICAL not in read:
            begins = request._recent_read_start_of(dataset)  # noqa: SLF001
            if begins is not None:
                # a station that closed before it has no file of it: an empty span
                return (now, end) if end < begins else (max(start, begins), end)
        narrowed = _start_of_periods_read(request, dataset, read, end) if read else None
        if narrowed is None:
            return start, end
        # a station that closed before the release reaches back from now has no file of it: an empty span
        if now - end > end - narrowed:
            return now, end
        return max(start, narrowed), end

    window_start, window_end = window
    if Period.HISTORICAL not in periods or window_start is None or window_end is None:
        return [since_release(periods)]
    # the window brought into the record: a window may reach any year, which the bounds of a file cannot, and a station
    # named by id is read whatever its record says, so one outside of it counts the file at that end
    start, end = record
    first = min(max(start, window_start), end)
    last = max(min(end, window_end), first)
    files = request._historical_files_of(dataset, first, last)  # noqa: SLF001
    if files is None:
        return [since_release(periods)]
    spans = [(max(start, files[0]), min(end, files[1]))]
    if others := periods - {Period.HISTORICAL}:
        spans.append(since_release(others))
    return spans


def _forecast_span(
    request: TimeseriesRequest, dataset: DatasetModel, now: dt.datetime
) -> tuple[dt.datetime, dt.datetime]:
    """Give the steps a forecast run holds, where the request names no window: from now to the horizon (GH-4939)."""
    return now, now + request._forecast_horizon_of(dataset)  # noqa: SLF001


def estimate_point_rows(
    parameters: Sequence[ParameterModel], start: dt.datetime | None, end: dt.datetime | None
) -> int:
    """Estimate the rows of an answer for one point (`interpolate`, `summarize`): the readings of the window."""
    if start is None or end is None:
        return 0
    return sum(
        count_readings(parameter.dataset.resolution.value, _utc(start), _utc(end)) or 0 for parameter in parameters
    )
