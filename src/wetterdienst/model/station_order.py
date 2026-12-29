# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What a station list says of each record: up to when it is counted, and which of two stations is preferred (GH-4874).

A name often matches several stations equally well ("Frankfurt" has one that reported from 1976 to 1988 next to the
one that reports today). `filter_by_name` orders those by their records (`record_order`), which every surface
selects and lists by. The row estimate of the REST API counts the end of a record by the same rule (`counted_end`,
`ui.limits`).
"""

from __future__ import annotations

import datetime as dt
from typing import cast

import polars as pl

from wetterdienst.metadata.resolution import Resolution

#: how long before now the end in a station list may lie and the station still be counted as reporting (GH-5149).
#: DWD's lists end today or yesterday; a week leaves room for a list that was not renewed over some days off. A month
#: and a year are no fixed span: DWD's monthly list ends with the last full month and its annual one with the last
#: full year
LIST_END_LAG = dt.timedelta(days=7)
LIST_END_LAG_BY_RESOLUTION = {
    Resolution.MONTHLY.value: dt.timedelta(days=62),
    Resolution.ANNUAL.value: dt.timedelta(days=732),
}
#: how many of the other equally good matches of a name a warning names
MAX_OTHER_MATCHES = 5


def counted_end(now: dt.datetime, local_date_ends: frozenset[str] = frozenset()) -> pl.Expr:
    """Give the instant up to which the record of a station is counted, from the end its station list states (GH-5149).

    By the columns `end_timestamp`, `resolution` and, for local dates, `station_id`, as `end_timestamp`. An end at
    midnight UTC is a date, whose whole day holds readings, and so is an hourly one the list wrote as a local date
    (`local_date_ends`, the request's `_local_date_ends`): it is the instant the station's last day begins (GH-5231).
    An end no more than the lag of the resolution (`LIST_END_LAG`) before now may be of a station that is still
    reporting, so it is counted to now, or to the end of its day where that is later. A station the list states no end
    for keeps none.
    """
    end = pl.col("end_timestamp")
    day_end = end + pl.duration(days=1, microseconds=-1)
    is_date = end == end.dt.truncate("1d")
    if local_date_ends:
        # the days of a daily list are stamped at midnight UTC, past which its end holds no other day
        key = pl.concat_str([pl.col("station_id"), end.dt.epoch("us")], separator="@")
        is_date |= (pl.col("resolution") == Resolution.HOURLY.value) & key.is_in(sorted(local_date_ends))
    last = pl.when(is_date).then(day_end).otherwise(end)
    lag = pl.col("resolution").replace_strict(
        LIST_END_LAG_BY_RESOLUTION, default=LIST_END_LAG, return_dtype=pl.Duration("us")
    )
    return pl.when(last + lag >= now).then(pl.max_horizontal(last, pl.lit(now))).otherwise(last).alias("end_timestamp")


def record_order(
    df: pl.DataFrame,
    start: dt.datetime | None,
    end: dt.datetime | None,
    *,
    local_date_ends: frozenset[str] = frozenset(),
    now: dt.datetime | None = None,
) -> dict[str, tuple[int, int, int]]:
    """Give each station of a list the key it is preferred by among equally good matches, the smaller the better.

    In this order: how much of the window (`start` to `end`, where the request has one) the listed record covers,
    then whether the station still reports, then the length of the record. For a window that reaches up to today (its
    `end` is today, later, or no further back than the list-end lag, the shortest of the resolutions listed) whether
    the station still reports comes first, so that a long record that has stopped does not win over the one that
    goes on. A station has a row per dataset; its record
    runs from the earliest of their starts to the latest of their ends. An end the list does not state is that of a
    station still reporting, a start it does not state counts as no length, and neither cuts into the window. A list
    without the columns gives no keys, and one without any date the same key to every station: both keep the order
    they came in.
    """
    if df.is_empty() or not {"station_id", "resolution", "start_timestamp", "end_timestamp"} <= set(df.columns):
        return {}
    now = now or dt.datetime.now(dt.UTC)
    lag = min(LIST_END_LAG_BY_RESOLUTION.get(resolution, LIST_END_LAG) for resolution in df["resolution"].unique())
    # `now - lag` rather than `end + lag`, which overflows for an end near the year 9999
    up_to_today = end is not None and end >= now - lag
    records = (
        df.select("station_id", "resolution", "start_timestamp", counted_end(now, local_date_ends))
        .group_by("station_id")
        .agg(
            pl.col("start_timestamp").min().alias("start"),
            pl.col("end_timestamp").max().alias("end"),
            pl.col("end_timestamp").is_null().any().alias("open"),
        )
    )
    order = {}
    for station_id, first, last, is_open in records.select("station_id", "start", "end", "open").iter_rows():
        # a station that still reports has one end, however far behind its list is: it covers the window to its end,
        # and its record runs to now
        reporting = is_open or last is None or last >= now
        covered = dt.timedelta(0)
        if start is not None and end is not None:
            # negative where the record ends before the window: the further off, the worse
            covered = min(end, end if reporting else last) - max(start, first or start)
        length = (now if reporting else last) - first if first is not None else dt.timedelta(0)
        cover = -(covered // dt.timedelta(microseconds=1))
        first_two = (int(not reporting), cover) if up_to_today else (cover, int(not reporting))
        order[station_id] = (*first_two, -length.days)
    return order


def describe_other_matches(
    df: pl.DataFrame, station_ids: tuple[str, ...], *, local_date_ends: frozenset[str] = frozenset()
) -> str:
    """Name the other stations a name matched as well as the one chosen, with the years of their records.

    Empty where there is none. At most `MAX_OTHER_MATCHES` are named, and how many there are is said, so that the
    text stays short in an answer an assistant reads.
    """
    if not station_ids:
        return ""
    now = dt.datetime.now(dt.UTC)
    shown = station_ids[:MAX_OTHER_MATCHES]
    spans: dict[str, str] = {}
    if {"resolution", "start_timestamp", "end_timestamp"} <= set(df.columns):
        rows = df.filter(pl.col("station_id").is_in(shown)).select(
            "station_id",
            "start_timestamp",
            "end_timestamp",
            # only to tell whether the station reports: a local date end is counted into the next day of UTC, which
            # may be the next year
            counted_end(now, local_date_ends).alias("counted_end"),
        )
        for (station_id,), own in rows.group_by("station_id"):
            first = cast("dt.datetime | None", own.get_column("start_timestamp").min())
            ends = own.get_column("end_timestamp")
            last = cast("dt.datetime | None", ends.max())
            counted = cast("dt.datetime | None", own.get_column("counted_end").max())
            if first is None and last is None:
                continue
            since = f"{first:%Y}" if first is not None else "?"
            if ends.null_count() or last is None or counted is None:
                # no end given, which does not say the station reports
                spans[station_id] = f" (from {since})"
            else:
                spans[station_id] = f" ({since}-{'now' if counted >= now else f'{last:%Y}'})"
    names = ", ".join(f"{station_id}{spans.get(station_id, '')}" for station_id in shown)
    count = len(station_ids)
    if count > len(shown):
        names += f", and {count - len(shown)} more"
    many = count > 1
    return (
        f" {count} other station{'s' if many else ''} match{'' if many else 'es'} the name as well: {names}. "
        f"Ask for {'one' if many else 'it'} by id (`stations`)."
    )
