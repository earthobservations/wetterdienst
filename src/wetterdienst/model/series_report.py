# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What a series of readings holds: how many values, of how many expected, from when to when (GH-4411, GH-4412).

The report of every answer that searches a series (`values` with row options, `statistics`): per station and series
the values `searched`, those `expected` in the steps of the resolution, the `gaps` inside its own span and the stamps
of its first and last value. One function (`searched_of`) for every surface, so that the two routes cannot count
differently. The module imports no polars until a frame is counted.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

    import polars as pl

    from wetterdienst.metadata.resolution import Resolution


def latest_complete(resolution: Resolution, now: dt.datetime) -> dt.datetime | None:
    """Give the stamp of the last reading of a resolution that is complete at `now`, None where it has no fixed step.

    The reading of the day, the hour or the month that is still running does not exist yet: for daily data the stamp of
    yesterday, for hourly data that of the hour before this one, for monthly data the first of last month and for annual
    data the first of January of last year. What lies after it is the future, which a window may reach into and no
    series can be missing.
    """
    from wetterdienst.metadata.resolution import Resolution, reading_step  # noqa: PLC0415

    now = now.astimezone(dt.UTC)
    if resolution == Resolution.MONTHLY:
        year, month = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
        return dt.datetime(year, month, 1, tzinfo=dt.UTC)
    if resolution == Resolution.ANNUAL:
        return dt.datetime(now.year - 1, 1, 1, tzinfo=dt.UTC)
    step = reading_step(resolution)
    if step is None:
        return None
    epoch = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)
    return now - (now - epoch) % step - step


def station_names(stations: pl.DataFrame) -> dict[str, str | None]:
    """Give the name of each station of a stations frame by its id, for the report; none where the frame has none."""
    if "name" not in stations.columns or "station_id" not in stations.columns:
        return {}
    rows = stations.select("station_id", "name").unique(subset="station_id", keep="first", maintain_order=True)
    return dict(rows.iter_rows())


def wide_value_columns(frame: pl.DataFrame) -> list[str]:
    """Name the columns of a wide frame that hold a parameter's values: not the keys, not the columns of the flags."""
    keys = {"station_id", "resolution", "dataset", "timestamp"}
    return [c for c in frame.columns if c not in keys and not c.endswith("_quality_flags")]


def _usual_step(resolution: Resolution) -> dt.timedelta | None:
    """Give how far apart the readings of a resolution usually are, for the comparison with a series' own step."""
    from wetterdienst.metadata.resolution import Resolution, reading_step  # noqa: PLC0415

    if resolution == Resolution.MONTHLY:
        return dt.timedelta(days=30)
    if resolution == Resolution.ANNUAL:
        return dt.timedelta(days=365)
    return reading_step(resolution)


def _step_begins(resolution: Resolution, stamp: dt.datetime) -> dt.datetime:
    """Give the start of the step a stamp lies in, for hourly and finer steps; any other stamp as it is."""
    step = _usual_step(resolution)
    if step is None or step > dt.timedelta(hours=1):
        return stamp
    return stamp - (stamp - stamp.replace(minute=0, second=0, microsecond=0)) % step


def first_step(resolution: Resolution | str, stamp: dt.datetime) -> dt.datetime:
    """Give where the steps of a window that begins at `stamp` begin: its first step at or after it.

    The steps are those of the clock, of the UTC day for daily data. A monthly or annual window is counted by its
    calendar and a resolution with no fixed step not at all: both are taken to begin where they say.
    """
    from wetterdienst.metadata.resolution import Resolution, reading_step  # noqa: PLC0415

    step = reading_step(Resolution(resolution))
    if step is None:
        return stamp
    floor = stamp - (stamp - stamp.replace(hour=0, minute=0, second=0, microsecond=0)) % step
    # after the last step there is (31 December 9999) there is no next one to round up to
    if floor == stamp or floor > dt.datetime.max.replace(tzinfo=floor.tzinfo) - step:
        return floor
    return floor + step


def step_of(resolution: Resolution | str, stamp: dt.datetime) -> dt.datetime:
    """Give the start of the step a stamp lies in, of the clock, of the UTC day for daily data."""
    from wetterdienst.metadata.resolution import Resolution, reading_step  # noqa: PLC0415

    step = reading_step(Resolution(resolution))
    if step is None:
        return stamp
    return stamp - (stamp - stamp.replace(hour=0, minute=0, second=0, microsecond=0)) % step


@dataclass(frozen=True)
class WindowSteps:
    """The steps whose value a window holds (`window_steps`): from `low` to `high`, each the start of a step.

    `unsure_low` and `unsure_high` name a step beyond them that the window may or may not hold the value of, where the
    values of the series sit at different places in their steps and that step has none: None where there is none.
    """

    low: dt.datetime | None
    high: dt.datetime | None
    unsure_low: dt.datetime | None = None
    unsure_high: dt.datetime | None = None

    @property
    def sure(self) -> bool:
        """Tell whether the window holds a known number of values."""
        return self.unsure_low is None and self.unsure_high is None


def window_steps(
    resolution: Resolution | str,
    window: tuple[dt.datetime | None, dt.datetime | None],
    stamps: pl.Series,
    *,
    latest: dt.datetime | None = None,
) -> WindowSteps | None:
    """Give the steps whose value a window holds, going by where in their steps the values of a series sit.

    `stamps` are those of the values of the series found in the window; see `steps_of_places`. None where the
    resolution has no fixed step or there is no stamp: nothing says where a value would sit.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.metadata.resolution import Resolution, reading_interval  # noqa: PLC0415

    every = reading_interval(Resolution(resolution))
    if every is None or stamps.is_empty() or Resolution(resolution) in (Resolution.MONTHLY, Resolution.ANNUAL):
        return None
    places = pl.select(pl.lit(stamps) - pl.lit(stamps).dt.truncate(every)).to_series()
    first, last, nearest, farthest = stamps.min(), stamps.max(), places.min(), places.max()
    return steps_of_places(
        resolution,
        window,
        (cast("dt.datetime", first), cast("dt.datetime", last)),
        (cast("dt.timedelta", nearest), cast("dt.timedelta", farthest)),
        latest=latest,
    )


def steps_of_places(
    resolution: Resolution | str,
    window: tuple[dt.datetime | None, dt.datetime | None],
    found: tuple[dt.datetime, dt.datetime],
    places: tuple[dt.timedelta, dt.timedelta],
    *,
    latest: dt.datetime | None = None,
) -> WindowSteps:
    """Give the steps whose value a window holds, for a resolution with a fixed step.

    `found` are the first and the last stamp of the values in the window, `places` the nearest and the farthest a
    value sits from the start of its step. Values stamped off the step (00:53 in hourly data, 06:00 UTC in daily data)
    are in a window by their stamp, not by where their step begins: a step is counted where its value, at the place the
    series' values sit at, lies inside. Where that place varies (hourly at :53 and :56), a step without a value that
    the window holds for one place and not for another is `unsure_low` or `unsure_high`, and no number is the right
    one. `latest` is the last step that is over, which none is counted past.
    """
    first, last = (step_of(resolution, stamp) for stamp in found)
    nearest, farthest = places
    start, end = window

    def moved(stamp: dt.datetime, place: dt.timedelta) -> dt.datetime:
        return max(stamp, dt.datetime.min.replace(tzinfo=stamp.tzinfo) + place) - place

    low = high = unsure_low = unsure_high = None
    if start is not None:
        low = min(first_step(resolution, moved(start, nearest)), first)
        maybe = first_step(resolution, moved(start, farthest))
        unsure_low = maybe if maybe < low else None
    if end is not None:
        high, maybe = (step_of(resolution, moved(end, place)) for place in (farthest, nearest))
        if latest is not None:
            high, maybe = min(high, latest), min(maybe, latest)
        high = max(high, last)
        unsure_high = maybe if maybe > high else None
    return WindowSteps(low, high, unsure_low, unsure_high)


def counted_from(resolution: Resolution | str, start: dt.datetime, first: dt.datetime | None) -> dt.datetime:
    """Give where the readings of a window that begins at `start` are counted from.

    Its first step (`first_step`), or `first`, the first reading found, where that lies before it: a value stamped
    between two steps, in the step the window begins in. A monthly or annual window is counted from where it begins.
    """
    from wetterdienst.metadata.resolution import Resolution, reading_step  # noqa: PLC0415

    if reading_step(Resolution(resolution)) is None:
        return start
    since = first_step(resolution, start)
    return since if first is None else min(first, since)


def _counted_by_step(
    resolution: Resolution,
    row: Mapping[str, Any],
    window: tuple[dt.datetime | None, dt.datetime | None],
    *,
    latest: dt.datetime,
) -> tuple[int | None, int | None]:
    """Count a series of a resolution with a fixed step: over its own span, and over the window where it has one.

    The span is from the step of the first value to that of the last, wherever in them the values sit. A window that
    begins after `latest`, the last step that is over, has no past to be missing. The second count is None where the
    window may or may not hold a step (`steps_of_places`).
    """
    from wetterdienst.metadata.resolution import count_readings, reading_step  # noqa: PLC0415

    span = count_readings(resolution, step_of(resolution, row["first"]), step_of(resolution, row["last"]))
    start, end = window
    if start is None:
        return span, span
    # without an end, every place of the last step that is over
    until = end or latest + cast("dt.timedelta", reading_step(resolution))
    places = (row["nearest"], row["farthest"])
    held = steps_of_places(resolution, (start, until), (row["first"], row["last"]), places, latest=latest)
    if (held.unsure_low or held.low or latest) > latest:
        return span, span
    if not held.sure or held.low is None or held.high is None:
        return span, None
    return span, count_readings(resolution, held.low, held.high)


def _place_in_step() -> pl.Expr:
    """Give how far each stamp of a frame lies from the start of the step of its resolution, null without one."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.metadata.resolution import Resolution, reading_interval, reading_step  # noqa: PLC0415

    stamp = pl.col("timestamp")
    return pl.coalesce(
        [
            pl.when(pl.col("resolution") == resolution.value).then(
                stamp - stamp.dt.truncate(cast("str", reading_interval(resolution)))
            )
            for resolution in Resolution
            if reading_step(resolution) is not None
        ]
    )


def _places_of(places: pl.Expr) -> tuple[pl.Expr, pl.Expr]:
    """Aggregate the nearest and the farthest place in their steps of a series' values."""
    return places.min().alias("nearest"), places.max().alias("farthest")


def searched_of(  # noqa: C901
    frame: pl.DataFrame,
    window: tuple[dt.datetime | None, dt.datetime | None] = (None, None),
    now: dt.datetime | None = None,
    *,
    names: Mapping[str, str | None] | None = None,
    forecast: bool = False,
    stamped_on_the_day: bool = False,
    zone: bool = False,
) -> pl.DataFrame:
    """Count what a frame of values holds per station and series, before any selection: the report's raw rows.

    The frame is long (a row a value) or wide (a column a parameter, whose `parameter` is then the name of the column).
    `searched` counts the readings with a value; `first` and `last` are the stamps of the first and the last of them;
    `name` is the station's, from `names`. `expected` is what the request covers, counted in the steps of the
    resolution (calendar months and years for the monthly and annual data), null where the resolution has none or more
    readings were found than the step allows (a source with a finer step than its resolution says):

    - with a window, from its start to its end or to the last complete reading at `now`, whichever is earlier, so that
      a window that begins before the data, a series that ended before the window does, and a year that is not over
      are incomplete, as they are; never narrower than the values found. A window that begins after the last complete
      reading (a forecast's) has no past to be missing: the span of the values is counted. A series with no value is
      counted over the window too, so that it reads as all missing;
    - without one, from the first value to the last.

    A window of daily or finer data holds the steps whose value it holds (`steps_of_places`), as the groups of
    `statistics` count it; `expected` is null where it may or may not hold one. `zone` says that those are of a time
    zone, whose windows begin at their first step (`first_step`).

    `gaps` is what the series lacks inside its own span, from its first value to its last, whatever the window says.

    Both are null for a `forecast` and where the series is coarser than its resolution: almost none of its steps is as
    short as the resolution's (the 5 % quantile of the steps is above one and a half times it). A maximum of the last
    12 hours in an hourly dataset has a value every 12 hours, so 11 of 12 hours are no gap; a series that misses half
    its hours, or that was read at 7, 14 and 21 h for twenty years and then every hour, is not coarser: its gaps
    count. A series with no value has no gaps to count, and its `expected` is the window.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.metadata.resolution import Resolution, count_readings, reading_step  # noqa: PLC0415

    now = now or dt.datetime.now(dt.UTC)
    keys = ["station_id", "resolution", "dataset", "parameter"]
    frame = frame.with_columns(_place_in_step().alias("_place"))
    if "parameter" in frame.columns:
        valued = pl.col("value").is_not_null()
        grouped = frame.group_by(keys, maintain_order=True).agg(
            valued.sum().alias("searched"),
            pl.col("timestamp").filter(valued).min().alias("first"),
            pl.col("timestamp").filter(valued).max().alias("last"),
            pl.col("timestamp").filter(valued).sort().diff().quantile(0.05, interpolation="lower").alias("usual"),
            *_places_of(pl.col("_place").filter(valued)),
        )
    else:
        parts = [
            frame.group_by(keys[:3], maintain_order=True)
            .agg(
                pl.col(column).is_not_null().sum().alias("searched"),
                pl.col("timestamp").filter(pl.col(column).is_not_null()).min().alias("first"),
                pl.col("timestamp").filter(pl.col(column).is_not_null()).max().alias("last"),
                pl.col("timestamp")
                .filter(pl.col(column).is_not_null())
                .sort()
                .diff()
                .quantile(0.05, interpolation="lower")
                .alias("usual"),
                *_places_of(pl.col("_place").filter(pl.col(column).is_not_null())),
            )
            .with_columns(pl.lit(column).alias("parameter"))
            for column in wide_value_columns(frame.drop("_place"))
        ]
        grouped = (
            pl.concat(parts).select([*keys, "searched", "first", "last", "usual", "nearest", "farthest"])
            if parts
            else pl.DataFrame(
                schema={
                    **dict.fromkeys(keys, pl.String),
                    "searched": pl.UInt32,
                    "first": pl.Datetime("us", "UTC"),
                    "last": pl.Datetime("us", "UTC"),
                    "usual": pl.Duration("us"),
                    "nearest": pl.Duration("us"),
                    "farthest": pl.Duration("us"),
                }
            )
        )
    known = {resolution.value for resolution in Resolution}
    start, end = window
    expected: list[int | None] = []
    gaps: list[int | None] = []
    for row in grouped.iter_rows(named=True):
        span = covered = None
        if row["resolution"] in known and not forecast:
            resolution = Resolution(row["resolution"])
            nominal = _usual_step(resolution)
            coarser = row["usual"] is not None and nominal is not None and row["usual"] > nominal * 1.5
            latest = latest_complete(resolution, now)
            since = None if start is None else first_step(resolution, start)
            has_window = since is not None and latest is not None and since <= latest
            if coarser:
                pass
            elif row["first"] is not None and reading_step(resolution) is not None and not zone:
                span, covered = _counted_by_step(resolution, row, (start, end), latest=cast("dt.datetime", latest))
            elif row["first"] is not None:
                # for statistics a record begins with the step its first value is in, as its groups count it
                # with a time zone an hourly value off the step counts from its own stamp, as its groups do not bring
                # in the step before (`reduce_series`)
                as_stamped = not stamped_on_the_day or (zone and resolution == Resolution.HOURLY)
                begins = row["first"] if as_stamped else _step_begins(resolution, row["first"])
                span = count_readings(resolution, begins, row["last"], own_stamp=stamped_on_the_day)
                covered = span
                if has_window:
                    until = min(end or latest, latest)
                    covered = count_readings(
                        resolution,
                        min(begins, since),
                        max(until, row["last"]),
                        own_stamp=stamped_on_the_day and row["first"] <= since,
                    )
            elif has_window:
                covered = count_readings(resolution, since, min(end or latest, latest))
            if span is not None and row["searched"] > span:
                span = covered = None
            if covered is not None and row["searched"] > covered:
                covered = None
        expected.append(covered)
        gaps.append(None if span is None else span - row["searched"])
    name = (
        pl.col("station_id").replace_strict(dict(names), default=None, return_dtype=pl.String)
        if names
        else pl.lit(None, pl.String)
    )
    return grouped.with_columns(
        name.alias("name"),
        pl.Series("expected", expected, dtype=pl.UInt32),
        pl.Series("gaps", gaps, dtype=pl.UInt32),
        pl.col("searched").cast(pl.UInt32),
    ).select(["station_id", "name", *keys[1:], "searched", "expected", "gaps", "first", "last"])
