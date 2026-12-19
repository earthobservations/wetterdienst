# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tell that an extreme an answer puts first is a reading the source or the library doubts (GH-4574).

``sort`` and ``first`` of ``values``, and the ``min`` and ``max`` of ``statistics``, are how a record is found, and a
record is the one place where a faulty reading does the most harm: the lowest flow of the Thames at Kingston is
-135 m3/s, flagged ``Good,completeness:Incomplete`` by the Environment Agency, and an agent that read the answer
headlined it. The flag is in ``quality_flags``, but nothing linked the row at the top to it. The warning
``extreme-flagged`` does: it names the row, its value and its flag, on every surface that carries the warnings of an
answer (the library and the command line log it, as they log every warning; REST and the MCP tools put it in
``metadata.warnings``).

A reading counts as doubtful where its ``quality_flags`` hold one of three things, and the warning says which:

``suspect``
    The token ``suspect:<check>``: the core's own verdict (``model/judge.py``), which writes it in the mode ``soft``,
    the default of the checks ``source``, ``stuck``, ``step`` and ``relations``. ``suspect:source`` is every code a
    provider words as suspect, doubtful, poor or erroneous (``model/source_flags.py`` cites each), so the provider's
    verdicts are read there once, and not copied again here. A ``rejected:<check>`` is a null value and no extreme.
``incomplete``
    The token ``completeness:Incomplete``: the value rests on incomplete data (the Environment Agency's own flag) or on
    a window that had not closed (Frost and DMI, which the library marks). One token of the shared vocabulary of
    ``quality_flags``, read for every network, and the codes of a network's plain flag in ``EXTREME_FLAGS``.
``estimated``
    The codes a provider words as an estimate (``EXTREME_FLAGS``). Not in the map of ``model/source_flags.py``, which
    holds verdicts against a value: an estimate is a treatment, and no verdict that the value is wrong, but a record
    that was estimated is not one that was measured, which is what a reader of an extreme wants to know.

The map is as conservative as that of ``source_flags``: a code is in it where the provider's documentation words it so,
cited beside it. What a source words as a degree of uncertainty (Frost's "slightly uncertain"), a treatment that
corrects a value (Frost's "corrected", GeoSphere's "verändert"), a measurement code (GHCN-Daily's ``MFLAG``) or a check
the library cannot tell from the source's (ECCC's ``E``, whose documentation this repository does not quote) is not.

The rows an answer is held to are the ones the options put first: with ``first`` every row it keeps (the ties included),
with a ``sort`` alone the first row of each series. Only a ``sort`` that orders by the value counts: by ``value``, or by
the name of a parameter, which orders the timestamps by that parameter's reading there. The module imports no polars
until a frame is read, so that the command line pays nothing for it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Iterable

    import polars as pl

    from wetterdienst.model.group_statistics import StatisticsPlan
    from wetterdienst.model.row_selection import RowSelection

log = logging.getLogger(__name__)

#: how many flagged rows the message names; the others are counted
LISTED: Final = 3
#: the order the reasons are told in
REASONS: Final = ("incomplete", "suspect", "estimated")
Meaning = Literal["incomplete", "estimated"]
#: the first token of ``quality_flags`` is the source's plain flag, a code with no ``kind:`` before it
PLAIN: Final = None
#: the token the core writes for a value its plausibility checks doubt and keep (``model/judge.py``)
_SUSPECT_TOKEN: Final = r"(^|,)suspect:"  # noqa: S105
#: every network
EVERY_NETWORK: Final = "*"


@dataclass(frozen=True)
class FlagRule:
    """Codes of one flag that a provider words as an incomplete or an estimated value, and where it says so.

    Attributes:
        meaning: ``incomplete`` or ``estimated``; what the warning tells.
        codes: the codes as ``quality_flags`` writes them.
        url: the page or file of the provider that words the codes.
        quote: what that document says about them, as it says it.
        kind: the kind of the token that holds the code, ``PLAIN`` for the source's own first flag.
        resolutions: the resolutions of the network whose rows carry the flag; none means all.

    """

    meaning: Meaning
    codes: tuple[str, ...]
    url: str
    quote: str
    kind: str | None = PLAIN
    resolutions: tuple[str, ...] = ()


_EA = "https://environment.data.gov.uk/hydrology/doc/reference"
_EA_COMPLETENESS = "completeness: Whether the value is based on complete data or not. Complete, Incomplete"
_CHMI = "https://opendata.chmi.cz/meteorology/climate/historical_csv/metadata/meta4.csv"
_HUBEAU = "https://hubeau.eaufrance.fr/api/v2/hydrometrie/api-docs"
_ECCC = "https://climate.weather.gc.ca/doc/Technical_Documentation.pdf"
_NRCS = "https://wcc.sc.egov.usda.gov/reportGenerator/"

#: by network, the codes that make an extreme read as incomplete or estimated, each cited with the provider's words.
#: ``EVERY_NETWORK`` is the shared token ``completeness:Incomplete``: the Environment Agency writes it (its own flag),
#: Frost and DMI have it written by the library for a month or a year that had not ended (``model/open_window.py``).
#: ``tests/model/test_extreme_flags.py`` holds the map to the legends of ``model/quality_legend.py``
EXTREME_FLAGS: dict[str, tuple[FlagRule, ...]] = {
    EVERY_NETWORK: (
        FlagRule(
            meaning="incomplete",
            codes=("Incomplete",),
            kind="completeness",
            url=_EA,
            quote=_EA_COMPLETENESS,
        ),
    ),
    "ea/hydrology": (
        FlagRule(
            meaning="estimated",
            codes=("Estimated",),
            url=_EA,
            quote="quality: The quality of this reading: Good, Estimated, Suspect, Unchecked, Missing",
        ),
    ),
    "chmi/observation": (
        FlagRule(
            meaning="estimated",
            codes=("3",),
            resolutions=("10_minutes", "hourly", "daily"),
            url=_CHMI,
            quote="FLAG2,DESCRIPTION 0,Good/Kvalitní hodnota 1,Suspect/Podezřelá hodnota 2,Poor/Hodnota s nízkou "
            "kvalitou, podezřelá, zatím nepoužívat 3,Estimated/Odhadnutá hodnota 4,Missing/Chybějící hodnota "
            "5,Unknown/Kvalita neznámá",
        ),
    ),
    "nrcs/snotel": (
        FlagRule(
            meaning="estimated",
            codes=("K", "B", "X"),
            url=_NRCS,
            quote="Quality Control flags: K Estimate Estimate; B Back Estimate Regression-based estimate for "
            "homogenizing collocated Snow Course and Snow Pillow data sets; X External Estimate External estimate",
        ),
    ),
    "eaufrance/hubeau": (
        FlagRule(
            meaning="estimated",
            codes=("30",),
            resolutions=("5_minutes", "6_minutes", "10_minutes", "15_minutes", "hourly"),
            url=_HUBEAU,
            quote="code_qualification_obs: Qualification de la donnée d'observation hydrométrique. 7 valeurs "
            "possibles : 0, 4, 8, 12, 16, 20, 30 (Neutre, Faible, Forte, Douteuse, Non qualifiée, Bonne, Estimée)",
        ),
    ),
    # the `I` of a monthly value is derived by the library from the counts of valid days of the collection by the rule
    # of the archive's own flag, which the documentation words for the extremes and the totals (`provider/eccc`)
    "eccc/observation": (
        FlagRule(
            meaning="incomplete",
            codes=("I",),
            resolutions=("monthly",),
            url=_ECCC,
            quote="Note 25 (elements 044 extreme maximum temperature, 046 extreme minimum temperature, 048 to 050 "
            'total rainfall, snowfall and precipitation, among others): "one or more missing daily values"; Note 26 '
            '(040 to 042, the mean temperatures): "more than 3 consecutive missing daily values or more than 5 '
            'missing daily values in total"; flagged I (incomplete) "beginning in 1994"',
        ),
    ),
}


def rules_of(network: str) -> tuple[FlagRule, ...]:
    """Give the rules that hold for a network: the shared token's, then its own."""
    return (*EXTREME_FLAGS[EVERY_NETWORK], *EXTREME_FLAGS.get(network, ()))


def reasons(network: str) -> pl.Expr:
    """Give the expression that says why a reading is doubtful: the reasons joined with a comma, null where it is not.

    Over a frame with the columns ``quality_flags`` and ``resolution``. The reasons come in the order of ``REASONS``:
    ``incomplete``, ``suspect``, ``estimated``.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.source_flags import _code_of  # noqa: PLC0415

    flags = pl.col("quality_flags")
    holds: dict[str, list[pl.Expr]] = {
        "incomplete": [],
        "suspect": [flags.str.contains(_SUSPECT_TOKEN)],
        "estimated": [],
    }
    for rule in rules_of(network):
        hit = _code_of(rule.kind).is_in(list(rule.codes))
        if rule.resolutions:
            hit = hit & pl.col("resolution").is_in(list(rule.resolutions))
        holds[rule.meaning].append(hit)
    parts = [
        pl.when(pl.any_horizontal(holds[reason]).fill_null(value=False)).then(pl.lit(reason))
        for reason in REASONS
        if holds[reason]
    ]
    joined = pl.concat_str(parts, separator=", ", ignore_nulls=True)
    return pl.when(joined.str.len_chars() > 0).then(joined)


def flagged(view: pl.DataFrame, network: str) -> pl.DataFrame:
    """Give the rows of a view whose value is flagged, each with its ``reason``; the order is the view's.

    The view has ``quality_flags``, ``resolution`` and ``value``: a row without a value is no extreme.
    """
    import polars as pl  # noqa: PLC0415

    if view.is_empty() or "quality_flags" not in view.columns:
        return view.clear().with_columns(pl.lit(None, pl.String).alias("reason"))
    marked = view.filter(pl.col("value").is_not_null() & pl.col("quality_flags").is_not_null())
    return marked.with_columns(reasons(network).alias("reason")).filter(pl.col("reason").is_not_null())


def number(value: float) -> str:
    """Write a value as it reads best: the digits that count, no exponent for the numbers of the weather."""
    return f"{value:.10g}"


def short_stamp(value: dt.datetime, resolution: str) -> str:
    """Write a date in the shortest ISO form of the series: the day for daily and coarser, the minute for finer."""
    if resolution in ("daily", "monthly", "annual"):
        return value.strftime("%Y-%m-%d")
    return value.strftime("%Y-%m-%dT%H:%MZ")


def _series_of(parameters: Iterable[tuple[str, str, str]]) -> str | None:
    """Give ``resolution/dataset/parameter`` where the rows are of one series, None where they are of several."""
    unique = dict.fromkeys(parameters)
    return "/".join(next(iter(unique))) if len(unique) == 1 else None


def warn(
    items: list[str],
    series: Iterable[tuple[str, str, str]],
    stations: Iterable[str],
    *,
    what: str,
    key: str = "value",
    more: str | None = "look at the next rows (a larger `first`)",
) -> None:
    """Record ``extreme-flagged`` for the answer being served, naming the first of the flagged ``items``.

    ``items`` are the flagged rows or groups, each already told (station, date, value, flag, reason), in the order of
    the answer; ``series`` and ``stations`` are theirs, for the members of the warning; ``what`` says what they are
    (``the rows the options put first``, ``the extremes of the groups``). ``key`` is the column a ``filter`` can leave
    the reading out by: ``value``, or the parameter's name where the answer was sorted by it (a ``filter`` on ``value``
    beside a name is refused). ``more`` is how to see the next rows, or None where the request cannot say.
    """
    from wetterdienst.util.response_warnings import EXTREME_FLAGGED, warn_response  # noqa: PLC0415

    count = len(items)
    shown = "; ".join(items[:LISTED]) + (f"; and {count - LISTED:,} more" if count > LISTED else "")
    verb = "is" if count == 1 else "are"
    advice = f"{more} or leave it out with `filter` on `{key}`" if more else f"leave it out with `filter` on `{key}`"
    warn_response(
        log,
        EXTREME_FLAGGED,
        f"{count:,} of {what} {verb} flagged as doubtful in `quality_flags`: {shown}. A flagged extreme may be a "
        f"faulty, provisional or estimated reading and no record: say so, or {advice}.",
        parameter=_series_of(series),
        stations=list(dict.fromkeys(stations))[:LISTED],
    )


def _leading_key(selection: RowSelection) -> int | None:
    """Give the position of the key of ``sort`` that makes the first rows of a group its extremes, None where none.

    A key that orders by a value (``value``, or a parameter's name) does, if it is the first key, or if only keys that
    are the same for every row of a group come before it (the columns of ``by``, the station by default): the rows of
    a group are then ordered by the value. A key that is not (a time, a column of ``by`` the group does not hold) before
    it orders the rows by it first, and the first rows are the earliest or the first by that key, not the extremes:
    ``sort=timestamp,value&first=3`` is the three earliest days.
    """
    bound = dict(selection.names)
    constant = set(selection.groups)
    for index, key in enumerate(selection.sort):
        if key.column == "value" or key.column in bound:
            return index
        if key.column not in constant:
            return None
    return None


def _view(frame: pl.DataFrame, selection: RowSelection, index: int) -> pl.DataFrame | None:
    """Give the readings the key at ``index`` orders by: rows of the station, the series, the time and the value.

    A long frame has them as rows (those of the named parameter, or all of them under ``value``). A wide frame has the
    named parameter's column and its flags beside it; there is no ``value`` in the wide shape, and a frame without
    flags tells nothing.
    """
    import polars as pl  # noqa: PLC0415

    bound = dict(selection.names)
    column = bound.get(selection.sort[index].column)
    if "parameter" in frame.columns:
        if "quality_flags" not in frame.columns:
            return None
        if column is None:
            return frame
        return frame.filter(
            (pl.col("resolution") == column.resolution)
            & (pl.col("dataset") == column.dataset)
            & (pl.col("parameter") == column.parameter)
        )
    from wetterdienst.model.schema import WIDE_FLAGS_SUFFIX  # noqa: PLC0415

    flags = f"{column.wide}{WIDE_FLAGS_SUFFIX}" if column is not None else None
    if column is None or flags not in frame.columns or column.wide not in frame.columns:
        return None
    dataset = pl.col("dataset") if "dataset" in frame.columns else pl.lit(column.dataset)
    return frame.select(
        "station_id",
        "resolution",
        dataset.fill_null(column.dataset).alias("dataset"),
        pl.lit(column.parameter).alias("parameter"),
        "timestamp",
        pl.col(column.wide).alias("value"),
        pl.col(flags).alias("quality_flags"),
    )


def warn_flagged_rows(frame: pl.DataFrame, selection: RowSelection | None, network: str) -> None:
    """Tell, as ``extreme-flagged``, which of the rows a ``sort`` put first carry a flag that doubts them.

    ``frame`` is the answer, after ``filter``, ``sort``, ``first`` and the cap; ``network`` is ``provider/network``. The
    rows looked at are every row the answer keeps where ``first`` is given, and else the first row of each series. Told
    once, naming the first ``LISTED`` of them in the order of the answer; nothing where none is flagged, where the sort
    is not by a value, or where the frame holds no flags.
    """
    if selection is None or not selection.sort or frame.is_empty():
        return
    index = _leading_key(selection)
    if index is None or (selection.first is None and index != 0):
        return
    view = _view(frame, selection, index)
    if view is None or view.is_empty():
        return
    if selection.first is None:
        view = view.unique(subset=["resolution", "dataset", "parameter"], keep="first", maintain_order=True)
    rows = flagged(view, network)
    if rows.is_empty():
        return
    items = [
        f"station {row['station_id']} at {short_stamp(row['timestamp'], row['resolution'])} "
        f"({row['resolution']}/{row['dataset']}/{row['parameter']}): {number(row['value'])}, flagged "
        f"`{row['quality_flags']}` ({row['reason']})"
        for row in rows.iter_rows(named=True)
    ]
    series = rows.select("resolution", "dataset", "parameter").iter_rows()
    what = "the rows the options put first" if selection.first is None else "the rows the options chose"
    key = selection.sort[index].column
    more = "look at the next rows (a larger `first`)" if selection.first is not None else "read on in the answer"
    warn(items, series, rows.get_column("station_id").to_list(), what=what, key=key, more=more)


def flagged_groups(
    groups: pl.DataFrame,
    plan: StatisticsPlan,
    *,
    network: str,
    series: tuple[str, str, str],
    station_id: str,
) -> list[str]:
    """Give the groups of one series whose ``min`` or ``max`` is attained at a flagged reading, each told.

    ``groups`` is the frame of the series' groups (``reduce_series``), which holds, beside each ``min`` and ``max`` and
    its ``_at``, the ``quality_flags`` of the reading that attained it (``_min_flags``, ``_max_flags``). The ``by``
    columns name the group. The caller records the warning for all the series once (``warn``).
    """
    import polars as pl  # noqa: PLC0415

    resolution, dataset, parameter = series
    told: list[str] = []
    for aggregate in ("min", "max"):
        flags = f"_{aggregate}_flags"
        if aggregate not in plan.aggregate or flags not in groups.columns or groups.is_empty():
            continue
        view = groups.select(
            *plan.by,
            pl.col(aggregate).alias("value"),
            pl.col(f"{aggregate}_at").alias("timestamp"),
            pl.col(flags).alias("quality_flags"),
            pl.lit(resolution).alias("resolution"),
        )
        for row in flagged(view, network).iter_rows(named=True):
            group = ", ".join(f"{column} {row[column]}" for column in plan.by)
            told.append(
                f"station {station_id}{', ' + group if group else ''} ({resolution}/{dataset}/{parameter}): "
                f"{aggregate} {number(row['value'])} at {short_stamp(row['timestamp'], resolution)}, flagged "
                f"`{row['quality_flags']}` ({row['reason']})"
            )
    return told
