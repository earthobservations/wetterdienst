# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format: a text of a header and tables, which an assistant reads at a fraction of the JSON (GH-4445).

One writer for every tool that has it, so that the next tool adds a builder and no second grammar. The grammar is
that of `docs/usage/compact.md`; the first line names its version (`# wetterdienst-compact/1 values`), and a reader
ignores a key of the header and a column of a table it does not know. A renamed key or column raises the version.

    # wetterdienst-compact/1 values                 the first line: the format and the tool
    # provider: German Weather Service (dwd/observation)    the header: `# key: value`, one line each
    # warnings: none
                                                    a blank line ends a block
    ## values hourly/temperature_air station=01975  a table: its heading,
    # flags: 1 (all rows)                           its attributes (`# key: value`),
    timestamp,temperature_air_2m(°C)                its column line,
    2026-11-10T00:00Z,4.7                           and a line for each row
                                                    ...
    # end rows=24                                   the last line: how many rows the answer holds

Text is bare where it can be read as it is and a JSON string where it cannot (`quote`, `cell`): that is what keeps a
name, a warning or a licence that holds a line break, a quote or the text of a structural line from being read as
one. An empty cell is no value; an empty text is `""`.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import polars as pl

from wetterdienst.model.plausibility_modes import default_mode

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

#: the version of the grammar, in the first line of every answer: a key or a column that is renamed raises it
FORMAT_VERSION = "wetterdienst-compact/1"
#: the separator of a table's cells
SEPARATOR = ","
#: what a table of flags says of itself: the note after its default (`flags` attribute of a table of values)
FLAGS_ALL_ROWS = "all rows"
FLAGS_DIFFER = "periods that differ are listed after the table"

#: a character outside ASCII that a JSON string may hold as it is but that is a line break for `str.splitlines`
#: (U+0085, U+2028, U+2029, the C1 controls) or no printable character: written as an escape, so that a reader that
#: splits lines the way Python does reads the same lines
_NEEDS_ESCAPE = re.compile(r"[^\x20-\x7e]")


def _escape(match: re.Match[str]) -> str:
    r"""Write a character that is not printable as `\uXXXX`, and leave a printable one as it is."""
    char = match.group()
    if char.isprintable():
        return char
    code = ord(char)
    if code > 0xFFFF:
        code -= 0x10000
        return f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}"
    return f"\\u{code:04x}"


def quote(text: str) -> str:
    """Write a text as a JSON string, UTF-8 kept, and no character a line is split at: one line, whatever it holds."""
    return _NEEDS_ESCAPE.sub(_escape, json.dumps(text, ensure_ascii=False))


def _is_bare(text: str) -> bool:
    """Tell whether a text reads back as written: printable, no backslash, no quote at its start, no edge space."""
    return text != "" and text.isprintable() and "\\" not in text and not text.startswith('"') and text == text.strip()


def text_value(text: str) -> str:
    """Write the value of a header line or of a table's attribute: bare, or a JSON string where it could be misread."""
    return text if _is_bare(text) else quote(text)


def token(text: str) -> str:
    """Write a word of a heading (`values hourly/x station=01975`): bare, or a JSON string if it has a space or more."""
    return text if _is_bare(text) and " " not in text and '"' not in text else quote(text)


def number(value: float) -> str:
    """Write a number as short as it reads back: no `.0` of a whole one."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = repr(float(value))
    return text.removesuffix(".0")


def cell(value: object) -> str:
    """Write one cell of a table: a number, a bare text, or a JSON string where the text could be misread.

    None is an empty cell: no value. A text is quoted where it is empty, holds the separator, a quote, a backslash or a
    character that is not printable (a tab, a line break), has an edge space, or starts with `#` (a line of the answer
    that starts so is no row).
    """
    if value is None:
        return ""
    if isinstance(value, bool | int | float):
        return number(value)
    text = str(value)
    if not _is_bare(text) or SEPARATOR in text or '"' in text or text.startswith("#"):
        return quote(text)
    return text


# ---------------------------------------------------------------------------------------------------------- time


def stamp(value: dt.datetime, *, date_only: bool = False, coarse: bool = False) -> str:
    """Write a timestamp in UTC: a date, or the minute, with the seconds (and a fraction) only where they are not zero.

    `coarse` is for a time the system stamped (when an answer was retrieved): no seconds.
    """
    value = value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)
    if date_only:
        return value.strftime("%Y-%m-%d")
    if coarse:
        return value.strftime("%Y-%m-%dT%H:%MZ")
    text = value.strftime("%Y-%m-%dT%H:%M")
    if value.second or value.microsecond:
        text += value.strftime(":%S")
        if value.microsecond:
            text += f".{value.microsecond:06d}".rstrip("0")
    return f"{text}Z"


def _parse(text: str) -> dt.datetime:
    """Read a timestamp of the metadata block (ISO 8601 with an offset)."""
    return dt.datetime.fromisoformat(text)


def _window_bound(text: str | None) -> str:
    """Write a bound of the window: whole seconds, `..` where it has none (a day ends at 23:59:59.999999)."""
    return ".." if text is None else stamp(_parse(text).replace(microsecond=0))


# ------------------------------------------------------------------------------------------------------ document


@dataclass
class Table:
    """A table: the text after `## `, its attributes, its columns and its rows (the cells written already)."""

    heading: str
    columns: list[str]
    rows: list[list[str]]
    attributes: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Document:
    """An answer: the tool, the header (`(key, text)`, text written as `text_value` does), the tables, the end line."""

    tool: str
    header: list[tuple[str, str]]
    tables: list[Table]
    rows: int


def render(document: Document) -> str:
    """Write a document as text: lines ended by a newline, the last one the `# end` line."""
    lines = [f"# {FORMAT_VERSION} {document.tool}"]
    lines += [f"# {key}: {value}" for key, value in document.header]
    for table in document.tables:
        lines += ["", f"## {table.heading}"]
        lines += [f"# {key}: {value}" for key, value in table.attributes]
        lines.append(SEPARATOR.join(table.columns))
        lines += [SEPARATOR.join(row) for row in table.rows]
    lines += ["", f"# end rows={document.rows}"]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------------ header


def _license_text(provider: Mapping[str, Any]) -> str:
    """Write the licence: its identifier (or its name) and the URL of the terms, or that the provider states none."""
    license_ = provider.get("license")
    if not license_:
        return "not stated by the provider"
    name = license_.get("spdx_id") or license_["name"]
    return f"{name} {license_['url']}" if license_.get("url") else str(name)


def _code(code: str) -> str:
    """Write a warning's code as one word: the codes are `a-z` and `-`, anything else is replaced."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", code) or "_"


def warning_text(warning: Mapping[str, Any]) -> str:
    """Write a warning's message, and what it is about (`parameter`, `stations`) where the message does not say."""
    message = str(warning["message"])
    extra = []
    if warning.get("parameter") and warning["parameter"] not in message:
        extra.append(f"parameter {warning['parameter']}")
    stations = warning.get("stations")
    if stations and not all(station in message for station in stations):
        extra.append("stations " + ",".join(stations))
    return message + (f" [{'; '.join(extra)}]" if extra else "")


def _producer_line(block: Mapping[str, Any]) -> tuple[str, str]:
    """Write the producer of an answer: `wetterdienst <version>, doi <doi>`."""
    producer = block["producer"]
    return "producer", text_value(f"{producer['name']} {producer['version']}, doi {producer['doi']}")


def _retrieved_line(block: Mapping[str, Any]) -> tuple[str, str]:
    """Write when an answer was retrieved (to the minute) and, where the block has it, when the source was updated."""
    retrieved = stamp(_parse(block["retrieved_at"]), coarse=True)
    if block.get("data_updated_at"):
        retrieved += f" (source updated {stamp(_parse(block['data_updated_at']), coarse=True)})"
    return "retrieved", retrieved


def _warning_lines(block: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Write the warnings of a block, one line each (`warning <code>`), or the one line `warnings: none`."""
    warnings = block.get("warnings") or []
    if not warnings:
        return [("warnings", "none")]
    lines = [(f"warning {_code(w['code'])}", text_value(warning_text(w))) for w in warnings]
    # after the warnings, the arguments that ask for what one of them left out (`next`, GH-4780)
    for warning in warnings:
        if following := warning.get("next"):
            parts = [f"timestamp={following['timestamp']}"] if "timestamp" in following else []
            if "stations" in following:
                parts.append("stations=" + ",".join(following["stations"]))
            lines.append(("next", text_value("; ".join(parts))))
    return lines


def header_of(block: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Write the header lines of the `metadata` block of an answer: whose it is, the terms, what was done, the warnings.

    The same for every tool: the provider and network, the licence, the credit line, the source, the processing note,
    the window, the clock, when it was retrieved (and the date the source states for the data), the producer, and the
    warnings, one line each, or `warnings: none`. What the answer's tool adds is the tool's.
    """
    provider = block["provider"]
    request = block["request"]
    lines: list[tuple[str, str]] = [
        ("provider", text_value(f"{provider['name_english']} ({request['provider']}/{request['network']})")),
        ("license", text_value(_license_text(provider))),
        ("attribution", text_value(provider.get("attribution") or "none stated")),
        ("source", text_value(provider["url"])),
        ("processing", text_value(block["processing_note"])),
    ]
    if dois := provider.get("dataset_dois"):
        cited = ", ".join(f"doi:{entry['doi']} ({entry['resolution']}/{entry['dataset']})" for entry in dois)
        lines.insert(3, ("cite", text_value(cited)))
    if request.get("start") is not None or request.get("end") is not None:
        lines.append(("window", f"{_window_bound(request.get('start'))}/{_window_bound(request.get('end'))}"))
    lines.append(("time", "UTC"))
    if timezone := request.get("timezone"):
        lines.append(("timezone", text_value(f"{timezone} (calendar and bare `timestamp`; stamps stay UTC)")))
    lines.append(_retrieved_line(block))
    lines.append(_producer_line(block))
    lines += _warning_lines(block)
    return lines


# ------------------------------------------------------------------------------------------------------- stations


def stations_table(stations: Iterable[Mapping[str, Any]], *, distance: bool = False) -> Table | None:
    """Write the stations of an answer as a table, each once; None where there are none.

    The columns are the id, name, position, elevation and region; a WMO number, WIGOS identifier and ICAO code only
    where some station has one. A station that is listed for several datasets is listed once. With `distance` (the
    stations an estimate was made from) the columns `distance_km` and, where there is one, `elevation_difference_m`.
    """
    seen: OrderedDict[str, Mapping[str, Any]] = OrderedDict()
    for station in stations:
        seen.setdefault(str(station["station_id"]), station)
    rows = list(seen.values())
    if not rows:
        return None
    columns = [
        ("station_id", "station_id"),
        ("name", "name"),
        ("latitude", "latitude"),
        ("longitude", "longitude"),
        ("elevation_m", "elevation"),
        ("region", "region"),
    ]
    columns += [(key, key) for key in ("wmo_id", "wigos_id", "icao_id") if any(row.get(key) for row in rows)]
    if distance:
        # how far each station stands from the point of an estimate, and, where an elevation was asked about, how much
        # higher (+) or lower (-) than the point it stands: the column is there only where some station has one
        columns.append(("distance_km", "distance"))
        if any(row.get("elevation_difference") is not None for row in rows):
            columns.append(("elevation_difference_m", "elevation_difference"))
    return Table(
        "stations", [name for name, _ in columns], [[cell(row.get(key)) for _, key in columns] for row in rows]
    )


# ---------------------------------------------------------------------------------------------------------- values


def _units_of(parameters: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], str]:
    """Map (resolution, dataset, parameter) to the unit symbol of its values, by the name and by the source's own."""
    units: dict[tuple[str, str, str], str] = {}
    for parameter in parameters:
        for name in (parameter["name"], parameter.get("name_original")):
            if name:
                units[(parameter["resolution"], parameter["dataset"], name)] = parameter["unit_symbol"]
    return units


#: the resolutions whose readings are of whole days: only there is a stamp at midnight a date
WHOLE_DAYS = frozenset({"daily", "monthly", "annual"})


def whole_days(resolution: str) -> bool:
    """Tell whether a resolution is one of whole days (daily or coarser), whose midnight stamps are written as dates."""
    return resolution.lower() in WHOLE_DAYS


def _midnight(value: dt.datetime) -> bool:
    return value.hour == 0 and value.minute == 0 and value.second == 0 and value.microsecond == 0


def _stamp_texts(series: pl.Series, *, days: bool) -> tuple[list[str], bool]:
    """Write the timestamps of a column in UTC, and say whether they are dates.

    They are where the resolution is one of whole days (`days`) and every stamp is at midnight: then dates only. An
    hourly table whose rows are all at 00:00 keeps its times, which a date would read as a daily value.
    """
    # a stamp without a zone is read as UTC, as everywhere in the library
    zone = getattr(series.dtype, "time_zone", None)
    zoned = series.dt.convert_time_zone("UTC") if zone else series.dt.replace_time_zone("UTC")
    values = zoned.to_list()
    date_only = days and all(_midnight(v) for v in values)
    if date_only:
        return zoned.dt.strftime("%Y-%m-%d").to_list(), True
    if all(v.second == 0 and v.microsecond == 0 for v in values):
        return zoned.dt.strftime("%Y-%m-%dT%H:%MZ").to_list(), False
    return [stamp(v) for v in values], False


def _label(parameter: str, resolution: str, dataset: str, units: Mapping[tuple[str, str, str], str]) -> str:
    """Write the heading of a column: the parameter and, in brackets, the unit its values are in (`?` if none is known).

    The parameter is the text before the first bracket, which is where the unit begins.
    """
    unit = units.get((resolution, dataset, parameter))
    return cell(f"{parameter}({'?' if unit is None else unit})")


def _flags_default(counts: list[tuple[str | None, int]]) -> str | None:
    """Give the flags most of a series' readings have: the first of those with the most."""
    return max(counts, key=lambda item: item[1])[0] if counts else None


def _mixed_flag(text: str) -> str:
    """Write a name or flags text of a list (`name=flags, name=flags`): bare, or a JSON string if it holds ` ,="`."""
    return text if _is_bare(text) and not re.search(r'[ ,="]', text) else quote(text)


def _runs(
    readings: list[tuple[dt.datetime, str | None]], default: str | None, *, ordered: bool
) -> list[tuple[dt.datetime, dt.datetime, str | None]]:
    """Give the periods of a series whose flags are not the default: (from, to, flags) of the readings it has.

    A reading with the default flags ends a period, a missing reading does not. Readings out of time order (the answer
    was sorted) are a period each.
    """
    runs: list[list[Any]] = []
    for timestamp, flags in readings:
        if flags == default:
            runs.append([None, None, flags])
        elif ordered and runs and runs[-1][0] is not None and runs[-1][2] == flags:
            runs[-1][1] = timestamp
        else:
            runs.append([timestamp, timestamp, flags])
    return [(a, b, f) for a, b, f in runs if a is not None]


@dataclass(frozen=True)
class _Notes:
    """What a table of values says of each reading besides its value, as a default and the periods that differ.

    The quality flags of `values` are one (`flags`); the basis of an estimate (the stations a reading was made from and
    their distance) is the other (`basis`). Both are written the same way: the default of each column under the
    table's heading, and a table of the periods that differ after it.
    """

    #: the column of the long frame that holds the text of each reading
    column: str
    #: the attribute of the table, `flags` or `basis` (with `_by_column` where the columns have different defaults),
    #: and the first word of the heading of the table of exceptions
    name: str


FLAGS = _Notes("quality_flags", "flags")
BASIS = _Notes("basis", "basis")


def _values_tables(
    frame: pl.DataFrame,
    units: Mapping[tuple[str, str, str], str],
    *,
    chronological: bool,
    notes: _Notes | None = None,
) -> list[Table]:
    """Write the values of a long frame as tables: one for each station, resolution and dataset, a column a parameter.

    A row is a timestamp, in time order, and a reading that is not there is an empty cell. The quality flags are the
    default of each parameter, said under the heading, and the periods that differ, in a table of their own after it.

    An answer the request sorted (`sort`) is in the order of its rows, over all its stations, which a table for each
    station cannot keep (the ranking of the stations is the answer). It has a table for each parameter, in the order of
    the answer, with a `station_id` column where it has several stations (`_ranked_tables`).
    """
    tables: list[Table] = []
    if notes is None and "quality_flags" in frame.columns:
        notes = FLAGS
    has_flags = notes is FLAGS
    if chronological:
        for key, group in frame.group_by(["station_id", "resolution", "dataset"], maintain_order=True):
            station, resolution, dataset = (str(part) for part in key)
            typed = group.with_columns(pl.col("value").cast(pl.Float64, strict=False))
            tables += _series_tables(
                typed,
                (station, resolution, dataset),
                "",
                units,
                chronological=True,
                notes=notes,
                subject="point" if notes is BASIS else "station",
            )
        return tables
    for key, group in frame.group_by(["resolution", "dataset"], maintain_order=True):
        resolution, dataset = (str(part) for part in key)
        typed = group.with_columns(pl.col("value").cast(pl.Float64, strict=False))
        several = typed.get_column("parameter").n_unique() > 1
        for name, part in typed.group_by("parameter", maintain_order=True) if several else [((None,), typed)]:
            tail = f" parameter={token(str(name[0]))}" if several else ""
            if part.get_column("station_id").n_unique() == 1:
                station = str(part.get_column("station_id")[0])
                tables += _series_tables(
                    part, (station, resolution, dataset), tail, units, chronological=False, notes=notes
                )
            else:
                tables += _ranked_tables(part, (resolution, dataset), tail, units, has_flags=has_flags)
    return tables


def _ranked_tables(
    group: pl.DataFrame,
    series: tuple[str, str],
    tail: str,
    units: Mapping[tuple[str, str, str], str],
    *,
    has_flags: bool,
) -> list[Table]:
    """Write the readings of one parameter of several stations, in the order of the answer, one row each.

    The columns are `station_id`, `timestamp` and the parameter. The flags are the default of the table, and every
    reading that has other flags is a period of its own, in a table of flags with its station.
    """
    resolution, dataset = series
    parameter = str(group.get_column("parameter")[0])
    texts, _ = _stamp_texts(group.get_column("timestamp"), days=whole_days(resolution))
    numbers = group.get_column("value").cast(pl.String).str.replace(r"\.0$", "").fill_null("").to_list()
    stations = [cell(station) for station in group.get_column("station_id").to_list()]
    where = f"{token(resolution)}/{token(dataset)}{tail}"
    table = Table(
        f"values {where}",
        ["station_id", "timestamp", _label(parameter, resolution, dataset, units)],
        [[station, text, number] for station, text, number in zip(stations, texts, numbers, strict=True)],
    )
    tables = [table]
    if has_flags:
        flags = group.get_column("quality_flags").to_list()
        counts: dict[str | None, int] = {}
        for item in flags:
            counts[item] = counts.get(item, 0) + 1
        default = _flags_default(list(counts.items()))
        exceptions = [
            [station, "all", text, text, cell(item)]
            for station, text, item in zip(stations, texts, flags, strict=True)
            if item != default
        ]
        if default is not None:
            note = FLAGS_DIFFER if exceptions else FLAGS_ALL_ROWS
            table.attributes.append(("flags", text_value(f"{default} ({note})")))
        if exceptions:
            tables.append(
                Table(f"flags {where} (exceptions)", ["station_id", "columns", "from", "to", "flags"], exceptions)
            )
    return tables


def _series_tables(
    group: pl.DataFrame,
    series: tuple[str, str, str],
    tail: str,
    units: Mapping[tuple[str, str, str], str],
    *,
    chronological: bool,
    notes: _Notes | None,
    subject: str = "station",
) -> list[Table]:
    """Write the table of one station, resolution and dataset (and parameter, in `tail`), and its table of flags.

    `subject` is the word of the heading that names what the series is of: a `station`, or for an estimate its `point`.
    """
    station, resolution, dataset = series
    parameters = group.get_column("parameter").unique(maintain_order=True).to_list()
    wide = group.pivot(
        on="parameter", index="timestamp", values="value", aggregate_function="first", maintain_order=True
    )
    if chronological:
        wide = wide.sort("timestamp")
    texts, date_only = _stamp_texts(wide.get_column("timestamp"), days=whole_days(resolution))
    columns = [pl.Series("timestamp", texts)]
    columns += [
        wide.get_column(name).cast(pl.String).str.replace(r"\.0$", "").fill_null("").alias(name) for name in parameters
    ]
    # a cell is a number, which needs no quoting: the separator joins them
    rows = pl.DataFrame(columns).select(pl.concat_str(pl.all(), separator=SEPARATOR)).to_series().to_list()
    where = f"{token(resolution)}/{token(dataset)} {subject}={token(station)}{tail}"
    table = Table(
        f"values {where}",
        ["timestamp", *(_label(p, resolution, dataset, units) for p in parameters)],
        [row.split(SEPARATOR) for row in rows],
    )
    tables = [table]
    if notes is not None:
        flags = _flags_tables(
            group, wide.get_column("timestamp"), parameters, notes, chronological=chronological, date_only=date_only
        )
        if flags is not None:
            default, exceptions = flags
            if default is not None:
                attribute, text = default
                note = FLAGS_DIFFER if exceptions else FLAGS_ALL_ROWS
                table.attributes.append((attribute, text_value(f"{text} ({note})")))
            if exceptions:
                exceptions.heading = f"{notes.name} {where} (exceptions)"
                tables.append(exceptions)
    return tables


def _parameter_runs(
    group: pl.DataFrame,
    parameter: str,
    default: str | None,
    order: Mapping[dt.datetime, int],
    column: str,
    *,
    chronological: bool,
) -> list[tuple[dt.datetime, dt.datetime, str | None]]:
    """Give the periods of one parameter whose flags are not the default, in the order of the table."""
    readings = group.filter(pl.col("parameter") == parameter).select("timestamp", column).rows()
    readings.sort(key=lambda reading: order[reading[0]])
    ordered = chronological or [r[0] for r in readings] == sorted(r[0] for r in readings)
    return _runs(readings, default, ordered=ordered)


def _flags_tables(
    group: pl.DataFrame,
    timestamps: pl.Series,
    parameters: list[str],
    notes: _Notes,
    *,
    chronological: bool,
    date_only: bool,
) -> tuple[tuple[str, str] | None, Table | None] | None:
    """Give the attribute of a table of values that says its default flags, and the table of the periods that differ.

    The attribute is `flags` with the flags every column has by default, or `flags_by_column` with a list of the
    columns that have some (`name=flags, name=flags`, a name or flags with a space, comma or `=` a JSON string); the
    text of it is not written yet. None where no column has flags most of its readings share (those that have some,
    have them now and then); the whole is None where no reading has any.
    """
    counts = group.group_by(["parameter", notes.column], maintain_order=True).len()
    per_parameter: dict[str, list[tuple[str | None, int]]] = {p: [] for p in parameters}
    for parameter, flags, count in counts.iter_rows():
        per_parameter[parameter].append((flags, count))
    defaults = {p: _flags_default(per_parameter[p]) for p in parameters}
    if all(default is None for default in defaults.values()) and all(len(c) == 1 for c in per_parameter.values()):
        return None
    distinct = set(defaults.values())
    attribute: tuple[str, str] | None
    if distinct == {None}:
        attribute = None
    elif len(distinct) == 1:
        (only,) = distinct
        attribute = (notes.name, str(only))
    else:
        listed = ", ".join(f"{_mixed_flag(p)}={_mixed_flag(d)}" for p, d in defaults.items() if d is not None)
        attribute = (f"{notes.name}_by_column", listed)
    order = {value: index for index, value in enumerate(timestamps.to_list())}
    runs_of: dict[str, list[tuple[dt.datetime, dt.datetime, str | None]]] = {}
    for parameter in parameters:
        # a parameter whose readings all have the flags most of them have has no period
        if len(per_parameter[parameter]) > 1 and (
            runs := _parameter_runs(
                group, parameter, defaults[parameter], order, notes.column, chronological=chronological
            )
        ):
            runs_of[parameter] = runs
    if not runs_of:
        return attribute, None
    grouped: OrderedDict[tuple, list[str]] = OrderedDict()
    for parameter, runs in runs_of.items():
        grouped.setdefault(tuple(runs), []).append(parameter)
    rows = []
    for runs, names in grouped.items():
        label = "all" if len(names) == len(parameters) else "|".join(names)
        rows += [
            [cell(label), stamp(a, date_only=date_only), stamp(b, date_only=date_only), cell(flags)]
            for a, b, flags in runs
        ]
    return attribute, Table("", ["columns", "from", "to", notes.name], rows)


# ------------------------------------------------------------------------------------------------- search, settings


def _search_stamp(text: str | None, resolution: str) -> str:
    """Write the first or last timestamp of a series searched as a table of that resolution writes its stamps."""
    if not text:
        return ""
    moment = _parse(text)
    utc = moment.replace(tzinfo=dt.UTC) if moment.tzinfo is None else moment.astimezone(dt.UTC)
    return stamp(moment, date_only=whole_days(resolution) and _midnight(utc))


def _search_header(search: Mapping[str, Any] | None) -> tuple[list[tuple[str, str]], Table | None]:
    """Write what the row options (`filter`, `sort`, `first`, `by`, `max_rows`) searched: header lines, a table."""
    if not search:
        return [], None
    options = " ".join(f"{key}={value}" for key, value in search["options"].items() if value is not None)
    totals = search["totals"]
    summary = f"searched {totals['searched']}"
    if totals.get("expected") is not None:
        summary += f" of {totals['expected']} expected"
    if totals.get("gaps") is not None:
        summary += f", gaps {totals['gaps']}"
    summary += f"; matched {totals['matched']}, returned {totals['returned']}"
    lines = [("search", text_value(options or "none")), ("search_totals", summary)]
    if search.get("series_omitted"):
        lines.append(("series_not_listed", str(search["series_omitted"])))
    if not search.get("series"):
        return lines, None
    columns = ["station_id", "parameter", "first", "last", "searched", "expected", "gaps", "matched", "returned"]
    rows = []
    for series in search["series"]:
        first, last = series.get("first_timestamp"), series.get("last_timestamp")
        rows.append(
            [
                cell(series["station_id"]),
                cell(f"{series['resolution']}/{series['dataset']}/{series['parameter']}"),
                _search_stamp(first, series["resolution"]),
                _search_stamp(last, series["resolution"]),
                *(cell(series.get(name)) for name in columns[4:]),
            ]
        )
    return lines, Table("search series", columns, rows)


def _setting(value: object) -> str:
    """Write the value of a setting: `true`, a number, a word, or the JSON of a mapping."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool | int | float):
        return number(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _settings_header(settings: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """Write the settings the values were read with (`with_metadata`): the unit targets on a line of their own."""
    if not settings:
        return []
    targets = settings.get("unit_targets") or {}
    plain = " ".join(
        f"{key}={_setting(value)}"
        for key, value in settings.items()
        if key != "unit_targets" and value not in (None, {})
    )
    lines = [("settings", text_value(plain))]
    if targets:
        lines.append(("unit_targets", text_value(" ".join(f"{key}={value}" for key, value in targets.items()))))
    return lines


#: how the tokens of `quality_flags` read, in the legend of an answer (the JSON's `format` is a paragraph)
_FLAGS_FORMAT = (
    "comma-separated tokens: the source's own flag as the source writes it, then `kind:code`, `raw:<text>` last"
)

#: the checks a plausibility token can name, as the legend of every network words them
_CHECKS = "`range`, `elevation`, `stuck`, `consistency`, `floor`, `limits`, `source`, `step` or `relations`"

#: the meanings of the kinds every network shares and of the zone, as short as they go while true in every case (the
#: JSON's `meaning` says what each check is; `tests/test_compact.py` holds these to what the checks do). Every other
#: kind is written with the whole meaning its network gives it: a cut would drop what it says of the datasets or
#: sources a code applies to (DWD's levels differ by dataset, and a dataset may have none described).
_SHORT_MEANINGS = {
    "suspect": (
        f"The value is kept, but a plausibility check found it implausible: {_CHECKS}, joined with `+` if several. "
        "The check is in the mode `soft` (on a forecast network every check but `floor` and `limits` is), or it is "
        "`source`, the suspect level of the source's own verdict, which is flagged so in the mode `hard` too."
    ),
    "rejected": (
        "A plausibility check in the mode `hard` rejected the number the source wrote, which `raw` holds: the value is "
        f"null, or for `floor` the floor of its quantity (0). The check is one of {_CHECKS}, joined with `+` if "
        "several; a forecast network has none but `floor` and `limits`."
    ),
    "raw": (
        "What the source wrote in place of the value, as it wrote it: a missing-value marker (the value is null, or "
        "what the source documents the marker to mean, no snow as 0), a number no sensor can have produced, a model "
        "value a little below the floor of its quantity (the value is the floor, 0), or after `rejected:<check>` the "
        "number that check rejected. Always the last token."
    ),
    "zone": (
        "The time zone the source stamped the row in, where it is not UTC; the code says how the stamp was shifted. "
        "Rows stamped in UTC carry no token."
    ),
}


def _meaning(kind: str | None, meaning: str) -> str:
    """Give the meaning of a kind of flag: a shared kind has its short words, any other the network's whole meaning."""
    return _SHORT_MEANINGS.get(kind or "", meaning)


def _written(entry: Mapping[str, Any]) -> str:
    """Write how a token of a kind reads: a kind with a set of codes says `<code>`, the table of codes lists them.

    The JSON's `written` names every code of the set (`zone:<mez|mez-1973-75|mez-local-mean-time|woz>`), among them
    those that no reading of the answer has.
    """
    return f"{entry['kind']}:<code>" if entry["kind"] and entry.get("codes") else entry["written"]


def _flags_that_occur(frame: pl.DataFrame, kinds: Iterable[str]) -> set[tuple[str | None, str]]:
    """Give the (kind, code) of every token the `quality_flags` of the frame hold; the kind is None for the plain one.

    A token is `kind:code` where its text before the first colon is a kind of the legend. The first token of a
    reading that is no such token is the source's own flag. Tokens are told apart by commas, which no code holds.
    """
    if "quality_flags" not in frame.columns:
        return set()
    known = set(kinds)
    found: set[tuple[str | None, str]] = set()
    for text in frame.get_column("quality_flags").drop_nulls().unique().to_list():
        for position, token in enumerate(text.split(SEPARATOR)):
            prefix, colon, code = token.partition(":")
            if colon and prefix in known:
                found.add((prefix, code))
            elif position == 0 and token:
                found.add((None, token))
    return found


def _quality_tables(quality: Mapping[str, Any], frame: pl.DataFrame) -> list[Table]:
    """Write what the quality flags that occur in the frame mean: nothing for a kind or a code that does not.

    The JSON keeps the legend of the network whatever the readings hold; here every row costs the reader, and a flag
    that is not in the answer is no use to it. No flag in the answer, no legend.
    """
    kinds = {e["kind"] for e in quality["legend"] if e["kind"] is not None}
    occurring = _flags_that_occur(frame, kinds)
    legend = [e for e in quality["legend"] if any(kind == e["kind"] for kind, _ in occurring)]
    if not legend:
        return []
    attributes = [("column", text_value(f"{quality['column']}: {_FLAGS_FORMAT}"))]
    if quality.get("source_flag_note"):
        # said where this library carries no flag of the source, as the JSON's `source_flag_note` does
        attributes.append(("source_flag_note", text_value(quality["source_flag_note"])))
    tables = [
        Table(
            "quality_flags legend",
            ["kind", "written", "meaning"],
            [[cell(e["kind"]), cell(_written(e)), cell(_meaning(e["kind"], e["meaning"]))] for e in legend],
            attributes,
        )
    ]
    # the codes of a flag the source documents as a closed set (DWD's QN levels): a row for each code that occurs
    codes = [
        [cell(e["kind"]), cell(c["code"]), cell(c["meaning"])]
        for e in legend
        for c in e.get("codes") or ()
        if (e["kind"], c["code"]) in occurring
    ]
    if codes:
        tables.append(Table("quality_flags codes", ["kind", "code", "meaning"], codes))
    # the columns the source's own flag is the code of: only where that flag occurs, and for the datasets of the answer
    if any(kind is None for kind, _ in occurring):
        datasets = {f"{r}/{d}" for r, d in frame.select("resolution", "dataset").unique().rows()}
        source_flags = [e for e in quality.get("source_flags") or () if f"{e['resolution']}/{e['dataset']}" in datasets]
        if source_flags:
            tables.append(
                Table(
                    "source quality flags",
                    ["dataset", "name_original", "description", "levels"],
                    [
                        [
                            cell(f"{e['resolution']}/{e['dataset']}"),
                            cell(e["name_original"]),
                            cell(e["description"]),
                            # the codes of this flag alone, as the dataset's document lists them; the table above has
                            # their words for the ones that occur
                            cell(",".join(c["code"] for c in e["codes"]) if e.get("codes") else None),
                        ]
                        for e in source_flags
                    ],
                )
            )
    return tables


def _metadata_tables(block: Mapping[str, Any], frame: pl.DataFrame) -> list[Table]:
    """Write the heavy parts of the block (`with_metadata`): the parameters, and what the quality flags hold."""
    tables: list[Table] = []
    if parameters := block.get("parameters"):
        tables.append(
            Table(
                "parameters",
                [
                    "dataset",
                    "parameter",
                    "name_original",
                    "unit_type",
                    "unit",
                    "unit_symbol",
                    "aggregation",
                    "timestamp_position",
                ],
                [
                    [
                        cell(f"{p['resolution']}/{p['dataset']}"),
                        cell(p["name"]),
                        cell(p["name_original"]),
                        cell(p["unit_type"]),
                        cell(p["unit"]),
                        cell(p["unit_symbol"]),
                        cell(p["aggregation"]),
                        cell(p["timestamp_position"]),
                    ]
                    for p in parameters
                ],
            )
        )
    if quality := block.get("quality"):
        tables += _quality_tables(quality, frame)
    return tables


def values_document(
    block: Mapping[str, Any],
    frame: pl.DataFrame,
    stations: Iterable[Mapping[str, Any]],
    parameters: Sequence[Mapping[str, Any]],
    *,
    settings: Mapping[str, Any] | None = None,
    tool: str = "values",
) -> Document:
    """Build the answer of a values tool: the header, the stations, a table for each series, what was searched.

    Args:
        block: The `metadata` block of the answer, as its JSON has it (`metadata_to_dict`): the provider, the terms,
            the warnings, the window, the search; its `parameters` and `quality` (`with_metadata`) become tables.
        frame: The values, in the long shape (`station_id`, `resolution`, `dataset`, `parameter`, `timestamp`, `value`,
            `quality_flags`), in the order of the answer.
        stations: The stations the values come from, a row each (as the `stations` of the JSON answer has them).
        parameters: The parameters of the answer with their unit (`name`, `name_original`, `resolution`, `dataset`,
            `unit_symbol`), which the column lines carry.
        settings: What the values were read with, written as header lines (`with_metadata`).
        tool: The tool the answer is of, in the first line.

    """
    search_lines, search_table = _search_header(block.get("search"))
    options = (block.get("search") or {}).get("options") or {}
    tables: list[Table] = []
    if station_table := stations_table(stations):
        tables.append(station_table)
    if not frame.is_empty() and "parameter" in frame.columns:
        tables += _values_tables(frame, _units_of(parameters), chronological=not options.get("sort"))
    if search_table is not None:
        tables.append(search_table)
    tables += _metadata_tables(block, frame)
    header = [*header_of(block), *search_lines, *_settings_header(settings)]
    # the readings of the answer: a row of the long frame each, whatever the shape it was asked in
    return Document(tool, header, tables, frame.height)


def values_text(
    block: Mapping[str, Any],
    frame: pl.DataFrame,
    stations: Iterable[Mapping[str, Any]],
    parameters: Sequence[Mapping[str, Any]],
    *,
    settings: Mapping[str, Any] | None = None,
    tool: str = "values",
) -> str:
    """Write the answer of a values tool as compact text (`values_document`, `render`)."""
    return render(values_document(block, frame, stations, parameters, settings=settings, tool=tool))


# ----------------------------------------------------------------------------------------------------- estimates

#: the tools whose answer is an estimate at a point, made from the stations around it: `interpolate` from those
#: around the point, `summarize` from the nearest that has a reading
ESTIMATE_TOOLS = ("interpolate", "summarize")

#: what the line `basis_format` of an estimate says its `basis` cells hold, which is written once for the answer
BASIS_FORMAT = {
    "interpolate": "<mean distance in km>@<ids of the stations the reading was calculated from, joined by +>",
    "summarize": "<distance in km>@<id of the station the reading was taken from>",
}

_PLAIN_ID = re.compile(r"[A-Za-z0-9_.:-]+")


def _member(station_id: str) -> str:
    """Write a station id inside a `basis` cell: bare where it is plain, a JSON string where it holds `+`, `@` or more.

    A cell holds several of them (`01048+04411`) behind an `@`, so an id that could be read as a separator or as a
    bit of the cell is a JSON string, whatever else the cell makes of it.
    """
    return station_id if _PLAIN_ID.fullmatch(station_id) else quote(station_id)


def basis_text(distance: float | None, stations: Sequence[str]) -> str | None:
    """Write what an estimated reading was made from: its distance and its stations, `11.91@01048+04411`.

    The distance is the mean one of the stations an interpolation used, and that of the station a summary took the
    reading from. None where the reading has neither: the estimate had no station to make it from.
    """
    if distance is None and not stations:
        return None
    return f"{'' if distance is None else number(distance)}@{'+'.join(_member(s) for s in stations)}"


def with_basis(frame: pl.DataFrame, tool: str) -> pl.DataFrame:
    """Give the long frame of an estimate a `basis` column: the text of what each reading was made from.

    A frame without the columns of the tool (a result built by hand from a frame of values) has no basis to tell: every
    reading has none.
    """
    distance_column, taken_column = (
        ("distance_mean", "taken_station_ids")
        if tool == "interpolate"
        else (
            "distance",
            "taken_station_id",
        )
    )
    if distance_column not in frame.columns or taken_column not in frame.columns:
        return frame.with_columns(pl.lit(None, dtype=pl.String).alias("basis"))
    pairs = zip(frame.get_column(distance_column).to_list(), frame.get_column(taken_column).to_list(), strict=True)
    if tool == "interpolate":
        texts = [basis_text(distance, taken or []) for distance, taken in pairs]
    else:
        texts = [basis_text(distance, [] if taken is None else [taken]) for distance, taken in pairs]
    return frame.with_columns(pl.Series("basis", texts, dtype=pl.String))


def _point_line(latlon: tuple[float, float], elevation: float | None) -> str:
    """Write the point of an estimate: its latitude and longitude, and its elevation where there is one."""
    text = f"latitude={number(latlon[0])} longitude={number(latlon[1])}"
    return text if elevation is None else f"{text} elevation_m={number(elevation)}"


def estimate_document(
    block: Mapping[str, Any],
    frame: pl.DataFrame,
    stations: Iterable[Mapping[str, Any]],
    parameters: Sequence[Mapping[str, Any]],
    *,
    tool: str,
    latlon: tuple[float, float],
    settings: Mapping[str, Any] | None = None,
) -> Document:
    """Build the answer of `interpolate` or `summarize`: the header, the stations used, a table for each series.

    The grammar is that of `values`: the same header, the same `stations` table (with the distance of each station from
    the point), the same tables of values (a row a timestamp, a column a parameter, its unit in the column line) and, in
    place of the quality flags, the basis of each reading in the same form: its default under the heading of the table
    and the periods that differ in a table of their own. The series is that of the point, `point=<id>` in the heading,
    not that of a station.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`), with the `elevation` and
            `elevation_corrected` of its request.
        frame: The values of the estimate, long, as the core makes them (`station_id` of the point, `resolution`,
            `dataset`, `parameter`, `timestamp`, `value`; `distance_mean` and `taken_station_ids` of an interpolation,
            `distance` and `taken_station_id` of a summary).
        stations: The stations the estimate was made from, with their `distance` and `elevation_difference`.
        parameters: The parameters of the answer with their unit, which the column lines carry.
        tool: `interpolate` or `summarize`, the tool of the first line.
        latlon: The point the estimate was made for.
        settings: What the estimate was made with, the distances among them, as header lines (`with_metadata`).

    """
    request = block["request"]
    tables: list[Table] = []
    if station_table := stations_table(stations, distance=True):
        tables.append(station_table)
    if not frame.is_empty() and "parameter" in frame.columns:
        tables += _values_tables(with_basis(frame, tool), _units_of(parameters), chronological=True, notes=BASIS)
    tables += _metadata_tables(block, frame)
    estimate = [("point", _point_line(latlon, request.get("elevation")))]
    if request.get("elevation_corrected"):
        estimate.append(("elevation_corrected", text_value(" ".join(request["elevation_corrected"]))))
    if not frame.is_empty():
        estimate.append(("basis_format", BASIS_FORMAT[tool]))
    header = header_of(block)
    # the estimate's own lines go before the warnings, which close the header
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    header[at:at] = estimate
    header += _settings_header(settings)
    return Document(tool, header, tables, frame.height)


def estimate_text(
    block: Mapping[str, Any],
    frame: pl.DataFrame,
    stations: Iterable[Mapping[str, Any]],
    parameters: Sequence[Mapping[str, Any]],
    *,
    tool: str,
    latlon: tuple[float, float],
    settings: Mapping[str, Any] | None = None,
) -> str:
    """Write the answer of `interpolate` or `summarize` as compact text (`estimate_document`, `render`)."""
    return render(estimate_document(block, frame, stations, parameters, tool=tool, latlon=latlon, settings=settings))


# -------------------------------------------------------------------------------------------------------- stations

#: the columns of a station row of the JSON that the listing writes first, in this order; the provider's own columns
#: (`river`, `climate_id`, ...) follow, and `distance` of a search by place last
_LISTING_COLUMNS = (
    "provider",
    "network",
    "station_id",
    "name",
    "latitude",
    "longitude",
    "elevation",
    "region",
    "start_timestamp",
    "end_timestamp",
    "wmo_id",
    "wigos_id",
    "icao_id",
    "resolution",
    "dataset",
    "matched_by",
    "match",
)
#: the key of the JSON that a column of the listing is named by with its unit (`elevation_m`, `distance_km`); every
#: other column has the name of its key
_LISTING_UNITS = {"elevation": "elevation_m", "distance": "distance_km"}
#: the columns that say which station a row is, never lifted into an attribute of the table: a reader looks a station
#: up by them, and two rows of one station listed for two datasets share them
_LISTING_IDENTITY = frozenset({"provider", "network", "station_id", "name", "latitude", "longitude"})
#: the keys of a station row whose text is a timestamp
_LISTING_STAMPS = frozenset({"start_timestamp", "end_timestamp"})
#: the columns that are text whatever they hold (a station's id `00011`, a WMO number `10147`): a text that reads as a
#: number is bare there. Every other column is the provider's own, whose type the text alone does not say: there a text
#: that reads as a number (`climate_id` 1012040) is a JSON string, so that a number is a number and a text is a text
_LISTING_TEXT = frozenset(
    {
        "provider",
        "network",
        "station_id",
        "name",
        "region",
        "wmo_id",
        "wigos_id",
        "icao_id",
        "resolution",
        "dataset",
        "matched_by",
        "match",
    }
    | _LISTING_STAMPS
)


def _finite(value: object) -> bool:
    """Tell whether a value of a station row is a number JSON has, a text or a bool: not null, a NaN or an infinity."""
    if value is None:
        return False
    return not (isinstance(value, float) and not math.isfinite(value))


def _reads_as_number(text: str) -> bool:
    """Tell whether a bare cell with this text would be read as a number or a bool, which a text must not be."""
    if text in ("true", "false"):
        return True
    try:
        float(text)
    except ValueError:
        return False
    return True


def _listing_stamp(text: str) -> str:
    """Write the start or the end of a station's record: a date where it is midnight UTC, else the minute (and more)."""
    moment = _parse(text)
    utc = moment.replace(tzinfo=dt.UTC) if moment.tzinfo is None else moment.astimezone(dt.UTC)
    return stamp(moment, date_only=_midnight(utc))


def _listing_cell(key: str, value: object) -> str:
    """Write one cell of the listing: nothing for a null (a NaN and an infinity are null, as in the JSON)."""
    if not _finite(value):
        return ""
    if key in _LISTING_STAMPS:
        return _listing_stamp(str(value))
    if key not in _LISTING_TEXT and isinstance(value, str) and _reads_as_number(value):
        return quote(value)
    if isinstance(value, dt.datetime):
        return stamp(value)
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, str | bool | int | float):
        return cell(value)
    return cell(str(value))


def stations_listing(rows: Sequence[Mapping[str, Any]], *, per_row: frozenset[str] = frozenset()) -> Table | None:
    """Write the stations of a listing as a table, a row for each row of the JSON; None where there are none.

    A row of the JSON is a station of one dataset (`resolution`, `dataset`), so a station of two datasets has two. The
    columns are the keys of the JSON, `elevation` and `distance` with their unit in the name. Said once what repeats:

    - a key that is null in every row is no column: a row that lacks one has null there;
    - a key that has one value in every row of a table of two or more (`resolution`, `dataset`, often `region` or
      `end_timestamp`), but for the keys that say which station it is, is an attribute `# <column>: <value>` under the
      heading, which is that column's value in every row.

    A start and an end are a date where they are midnight UTC, else the minute. A column that is no standard column of
    a station (the provider's own) keeps a text that reads as a number a JSON string. `per_row` names columns that are
    kept in every row, as the identity of a station is, where a caller copies out of the row (the ids of `station_ids`).
    """
    if not rows:
        return None
    keys = list(dict.fromkeys(key for row in rows for key in row))
    present = [key for key in keys if any(_finite(row.get(key)) for row in rows)]
    ordered = [key for key in _LISTING_COLUMNS if key in present]
    ordered += [key for key in present if key not in _LISTING_COLUMNS and key != "distance"]
    ordered += [key for key in ("distance",) if key in present]
    cells = {key: [_listing_cell(key, row.get(key)) for row in rows] for key in ordered}
    never_lifted = _LISTING_IDENTITY | per_row
    lifted = [key for key in ordered if len(rows) > 1 and key not in never_lifted and len(set(cells[key])) == 1]
    shown = [key for key in ordered if key not in lifted]
    return Table(
        "stations",
        [_LISTING_UNITS.get(key, key) for key in shown],
        [[cells[key][i] for key in shown] for i in range(len(rows))],
        [(_LISTING_UNITS.get(key, key), cells[key][0]) for key in lifted],
    )


def _dataset_word(word: str) -> str:
    """Write a resolution or a dataset in a `parameters` line: bare, or a JSON string where `/` or `:` would end it."""
    return quote(word) if "/" in word or ":" in word or token(word) != word else word


def parameters_lines(parameters: Iterable[str]) -> list[tuple[str, str]]:
    """Write the parameters a request asked for as header lines, `parameters: hourly/small: a, b, c`, one for each run.

    The parameters are the JSON's `request.parameters`, `<resolution>/<dataset>/<name>` in their order: a run of one
    dataset is one line, the dataset once and the names after it, so that a reader can write a whole name back
    (`hourly/small/a`). A name is bare, or a JSON string where it holds a comma, a quote or more (`cell`); a line whose
    text could be misread as a line of the format is a JSON string as a whole (`text_value`).
    """
    runs: list[tuple[str, str, list[str]]] = []
    for entry in parameters:
        resolution, dataset, name = entry.split("/", 2)
        if runs and runs[-1][:2] == (resolution, dataset):
            runs[-1][2].append(name)
        else:
            runs.append((resolution, dataset, [name]))
    return [
        ("parameters", text_value(f"{_dataset_word(r)}/{_dataset_word(d)}: " + ", ".join(cell(n) for n in names)))
        for r, d, names in runs
    ]


def stations_document(block: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> Document:
    """Build the answer of the `stations` tool: the header and the table of the stations the request selected.

    The grammar is that of `values`: the same header (the provider, the licence and the credit line, what wetterdienst
    did, the window, the warnings), the same `stations` table, which here holds every field of the JSON's station rows
    (`stations_listing`). The header adds what the JSON's block says of the selection: `selection: <filter>
    matched=<n>`, how the stations were chosen and how many the request matched, which is more than the table lists
    where a `rank` or the budget of a tool cut it, and `parameters: <resolution>/<dataset>: <name>, ...`, the parameters
    the request resolved (`parameters_lines`), whole, which a `values` call is made of. With `with_metadata` the
    `parameters` table follows.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`).
        rows: The stations of the answer as its JSON has them: `StationsResult.to_dict()["stations"]`, the start and
            end as text.

    """
    table = stations_listing(rows)
    tables = [] if table is None else [table]
    tables += [t for t in _metadata_tables(block, pl.DataFrame()) if t.heading == "parameters"]
    header = header_of(block)
    selected = block["request"].get("stations")
    matched = block["counts"].get("stations_matched")
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    lines = parameters_lines(block["request"].get("parameters") or [])
    if selected is not None:
        words = [selected["filter"]] + ([] if matched is None else [f"matched={matched}"])
        lines.insert(0, ("selection", " ".join(words)))
    header[at:at] = lines
    return Document("stations", header, tables, len(rows))


def stations_text(block: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str:
    """Write the answer of the `stations` tool as compact text (`stations_document`, `render`)."""
    return render(stations_document(block, rows))


# ------------------------------------------------------------------------------------------------------- providers

#: what the table of licences says of its keys, where a key is a `#N` or a name
KEY_NOTE = "the SPDX id; #N tells two licences of one id apart; the name where there is none"
#: what the header says where no network needs credentials, which a table of the networks that do would have said
CREDENTIALS_NONE = "none needed (auth=false, configured=true for every network)"
#: the credentials of a network that needs none: `auth` false, and `configured` true, since nothing is missing. A table
#: lists the networks that differ, which is a handful of the 36
CREDENTIALS_DEFAULT = (False, True)


def _list_cell(items: Iterable[Any]) -> str:
    """Write a list of words of a closed set (continents, country codes) as one cell, joined by `|`."""
    return cell("|".join(str(item) for item in items))


def _license_key(license_: Mapping[str, Any], taken: Mapping[str, Mapping[str, Any]]) -> str:
    """Name a licence in the table of licences: its SPDX identifier or, where it has none, its name; a key is unique.

    Two licences that share an identifier and differ in their name or terms (a provider's own text under a known
    identifier) are told apart by a number, so that a provider's `license` cell is never read as the other's.
    """
    base = str(license_.get("spdx_id") or license_["name"])
    key, count = base, 1
    while key in taken and taken[key] != license_:
        count += 1
        key = f"{base}#{count}"
    return key


def _implied_spdx_id(key: str, license_: Mapping[str, Any]) -> str | None:
    """Give the identifier a reader takes a licence to have without an `spdx_id` column.

    The key without the number that tells it from another licence of the same identifier; none where the key is the
    name, which a licence without an identifier is keyed by.
    """
    return None if key == license_["name"] else re.sub(r"#\d+$", "", key)


def _licenses_table(providers: Sequence[Mapping[str, Any]]) -> tuple[Table | None, list[str | None]]:
    """Write the licences of the providers once each, and give the key of every provider's (None where it has none).

    Most providers publish under the same few licences; a row of each carried the name and the URL of the terms every
    time. A licence's key is its SPDX identifier, and its name where it has none; a second licence of the same
    identifier (a provider's own terms under a known identifier) is told apart by `#2`. The identifier is the key
    without that number, none where the key is the name. A `spdx_id` column is there only where that does not say it
    (an identifier that is also the name, or that ends in a number): the cell is then the identifier, empty for none.
    """
    taken: dict[str, Mapping[str, Any]] = {}
    keys: list[str | None] = []
    for provider in providers:
        license_ = provider.get("license")
        if not license_:
            keys.append(None)
            continue
        key = _license_key(license_, taken)
        taken[key] = license_
        keys.append(key)
    if not taken:
        return None, keys
    columns = ["license", "name", "url"]
    with_id = any(_implied_spdx_id(key, license_) != license_.get("spdx_id") for key, license_ in taken.items())
    if with_id:
        columns.append("spdx_id")
    rows = [
        [cell(key), cell(license_["name"]), cell(license_["url"])]
        + ([cell(license_.get("spdx_id"))] if with_id else [])
        for key, license_ in taken.items()
    ]
    # said only where a key is not the SPDX id as it stands: a `#N`, or a name of a licence that has no identifier
    unusual = any(key != license_.get("spdx_id") for key, license_ in taken.items())
    attributes = [("key", KEY_NOTE)] if unusual else []
    return Table("licenses", columns, rows, attributes), keys


def _networks_table(providers: Sequence[Mapping[str, Any]]) -> tuple[Table | None, Table | None]:
    """Write the networks, a row each, and the credentials of those that differ from the default (none, often).

    The extent is in the row, not in a table of its own that the row names: the question the table answers most is
    which networks reach a place, and a model that reads a row at a time answers it better than one that joins two
    tables. `country_codes` is a column only where some network has any (a national network has none: the provider's
    `country_code` is its).
    """
    rows: list[Mapping[str, Any]] = [
        {**network, "provider": p["provider"]} for p in providers for network in p["networks"]
    ]
    if not rows:
        return None, None
    with_codes = any(row["extent"].get("country_codes") for row in rows)
    columns = ["provider", "network", "kind", "scope", "continents", *(["country_codes"] if with_codes else [])]
    columns += ["bbox", "date_required", "parameters", "url", "copyright"]
    table_rows = [
        [
            cell(row["provider"]),
            cell(row["network"]),
            cell(row["kind"]),
            cell(row["extent"]["scope"]),
            _list_cell(row["extent"]["continents"]),
            *([_list_cell(row["extent"].get("country_codes") or ())] if with_codes else []),
            cell(" ".join(number(value) for value in row["extent"]["bbox"])),
            cell(row["date_required"]),
            cell(row["parameters"]),
            cell(row["url"]),
            cell(row["copyright"]),
        ]
        for row in rows
    ]
    differing = [row for row in rows if (row["auth"], row["configured"]) != CREDENTIALS_DEFAULT]
    if not differing:
        # said by a line of the header instead: an answer that says nothing of keys reads as "not reported"
        return Table("networks", columns, table_rows), None
    credentials = Table(
        "credentials",
        ["provider", "network", "auth", "configured"],
        [
            [cell(row["provider"]), cell(row["network"]), cell(row["auth"]), cell(row["configured"])]
            for row in differing
        ],
        [("default", "auth=false configured=true, for a network not listed here")],
    )
    return Table("networks", columns, table_rows), credentials


def retrieved_text(retrieved_at: str) -> str:
    """Write when an answer was made as the header does, to the minute: the text a cache's entity tag leaves out."""
    return stamp(_parse(retrieved_at), coarse=True)


def catalogue_header(block: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Write the header of an answer about the library, from its `metadata` block (`CatalogueMetadata`).

    The producer, when the answer was made (to the minute), the versions of the API and its schema, what the answer
    counts, and the warnings, one line each. The terms of the data are the providers', in the tables.
    """
    lines: list[tuple[str, str]] = [
        _producer_line(block),
        ("retrieved", retrieved_text(block["retrieved_at"])),
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
        ("counts", text_value(" ".join(f"{key}={value}" for key, value in block["counts"].items()))),
    ]
    return lines + _warning_lines(block)


def providers_document(answer: Mapping[str, Any]) -> Document:
    """Build the answer of the `providers` tool: the header, the providers, their licences, the networks.

    Args:
        answer: The JSON of `/api/providers` as a dict (`ProvidersAnswer.model_dump(mode="json")`): the `metadata`
            block and the `providers`, each with its `networks`. Nothing the JSON has is left out but what the
            header words more shortly (`retrieved_at` to the minute, the producer's repository and documentation).

    The tables: `providers` (a row each, its licence by key), `licenses` (each once, its name and the URL of its
    terms), `networks` (a row each, its provider, kind, extent, source and credit), and `credentials` for the
    networks that need some, which a line of the header (`credentials: none needed`) says instead where there are none.
    The last line counts the networks.

    """
    providers: Sequence[Mapping[str, Any]] = answer["providers"]
    licenses, keys = _licenses_table(providers)
    networks, credentials = _networks_table(providers)
    provider_rows = [
        [
            cell(p["provider"]),
            cell(p["name_short"]),
            cell(p["name_english"]),
            cell(p["name_local"]),
            cell(p["country"]),
            cell(p["country_code"]),
            cell(key),
            cell(p["attribution"]),
        ]
        for p, key in zip(providers, keys, strict=True)
    ]
    tables: list[Table] = []
    if provider_rows:
        tables.append(
            Table(
                "providers",
                [
                    "provider",
                    "name_short",
                    "name_english",
                    "name_local",
                    "country",
                    "country_code",
                    "license",
                    "attribution",
                ],
                provider_rows,
            )
        )
    tables += [table for table in (licenses, networks, credentials) if table is not None]
    header = catalogue_header(answer["metadata"])
    if networks is not None and credentials is None:
        at = next(i for i, (key, _) in enumerate(header) if key == "counts") + 1
        header.insert(at, ("credentials", CREDENTIALS_NONE))
    return Document("providers", header, tables, len(networks.rows) if networks else 0)


def providers_text(answer: Mapping[str, Any]) -> str:
    """Write the answer of the `providers` tool as compact text (`providers_document`, `render`)."""
    return render(providers_document(answer))


# -------------------------------------------------------------------------------------------------------- coverage

#: the columns of a parameter of the JSON that the table of a dataset writes, in this order. `unit_source` and
#: `lead_times` are in the JSON of the parameters that have them only, so a cell of either is empty for the others
_COVERAGE_COLUMNS = (
    "name",
    "name_original",
    "unit_type",
    "unit",
    "unit_source",
    "aggregation",
    "timestamp_position",
    "lead_times",
    "description",
)
#: the columns that say which parameter a row is, never lifted into an attribute of the table (a table of one parameter
#: has no attribute at all): a reader looks a parameter up by them
_COVERAGE_IDENTITY = frozenset({"name", "name_original"})
#: what the header says of how a name of a table is used: the one thing a caller copies out of the answer
COVERAGE_NAMES_NOTE = "write a parameter as <resolution>/<dataset>/<name> (table heading, name column)"
#: the code of the warning that carries the note of a cut answer, as in the answers of the other tools
COVERAGE_CUT_CODE = "answer-truncated"


def _extent_line(extent: Mapping[str, Any]) -> str:
    """Write the extent of a dataset as `scope=... continents=A|B [country_codes=DE|AT] bbox=w,s,e,n`, one text."""
    words = [f"scope={extent['scope']}", "continents=" + "|".join(extent["continents"])]
    if extent.get("country_codes"):
        words.append("country_codes=" + "|".join(extent["country_codes"]))
    words.append("bbox=" + ",".join(number(value) for value in extent["bbox"]))
    return text_value(" ".join(words))


def _coverage_cell(key: str, parameter: Mapping[str, Any]) -> str:
    """Write one cell of a parameter's row: an empty cell for a key it has not (`unit_source`, `lead_times`) or null."""
    value = parameter.get(key)
    if value is None:
        return ""
    return _list_cell(value) if key == "lead_times" else cell(value)


def _coverage_table(resolution: str, name: str, dataset: Mapping[str, Any], extent: str | None) -> Table:
    """Write a dataset as a table of its parameters, a row each.

    The heading is `dataset <resolution>/<dataset>`, the two names as a caller writes them in `parameters`. The
    dataset's own `description` is the attribute `about` (a parameter's is the column `description`), its `extent` an
    attribute where the header does not carry the one every dataset has. As for `stations`, a column null in every row
    is left out, and one with the same value in every row of two or more, but for the identity of a parameter, is an
    attribute `# <column>: <value>`.
    """
    parameters: Sequence[Mapping[str, Any]] = dataset["parameters"]
    cells = {key: [_coverage_cell(key, parameter) for parameter in parameters] for key in _COVERAGE_COLUMNS}
    present = [key for key in _COVERAGE_COLUMNS if any(cells[key])]
    lifted = [
        key for key in present if len(parameters) > 1 and key not in _COVERAGE_IDENTITY and len(set(cells[key])) == 1
    ]
    shown = [key for key in present if key not in lifted]
    attributes: list[tuple[str, str]] = []
    if dataset.get("description") is not None:
        attributes.append(("about", text_value(dataset["description"])))
    if extent is not None:
        attributes.append(("extent", extent))
    attributes += [(key, cells[key][0]) for key in lifted]
    return Table(
        f"dataset {_dataset_word(resolution)}/{_dataset_word(name)}",
        shown,
        [[cells[key][i] for key in shown] for i in range(len(parameters))],
        attributes,
    )


def coverage_document(coverage: Mapping[str, Any], *, network: str, note: str | None = None) -> Document:
    """Build the answer of the `coverage` tool: the header and a table for each dataset of the network asked about.

    Args:
        coverage: What `TimeseriesRequest.discover()` returns, the JSON of `/api/coverage`: resolutions, each with its
            `description` and its `datasets`, each with its `description`, `extent` and `parameters`.
        network: The network as `provider/network`, which the JSON does not name.
        note: The note of an answer that was cut to the budget, which the header says as a warning.

    Everything the JSON holds is here. The header: the network, what it counts, how a name is written into a call
    (`COVERAGE_NAMES_NOTE`), the extent where every dataset has the same one (else each table has its own), the warning
    of a cut, and the `description` of a resolution that has one. The tables are `dataset <resolution>/<dataset>`, the
    parameters of the dataset a row each, in the order of the network (`_coverage_table`). A resolution that has no
    datasets (a cut left it none) has nothing to write. The last line counts the parameters.

    """
    extents = [dataset["extent"] for body in coverage.values() for dataset in body["datasets"].values()]
    shared = extents[0] if extents and all(extent == extents[0] for extent in extents) else None
    tables = [
        _coverage_table(resolution, name, dataset, None if shared is not None else _extent_line(dataset["extent"]))
        for resolution, body in coverage.items()
        for name, dataset in body["datasets"].items()
    ]
    rows = sum(len(table.rows) for table in tables)
    resolutions = sum(1 for body in coverage.values() if body["datasets"])
    header = [
        ("network", text_value(network)),
        ("counts", f"resolutions={resolutions} datasets={len(tables)} parameters={rows}"),
        ("names", COVERAGE_NAMES_NOTE),
    ]
    if shared is not None:
        header.append(("extent", _extent_line(shared)))
    header.append((f"warning {COVERAGE_CUT_CODE}", text_value(note)) if note is not None else ("warnings", "none"))
    header += [
        ("resolution", text_value(f"{_dataset_word(resolution)}: {body['description']}"))
        for resolution, body in coverage.items()
        if body.get("description") is not None and body["datasets"]
    ]
    return Document("coverage", header, tables, rows)


def coverage_text(coverage: Mapping[str, Any], *, network: str, note: str | None = None) -> str:
    """Write the answer of the `coverage` tool as compact text (`coverage_document`, `render`)."""
    return render(coverage_document(coverage, network=network, note=note))


# ------------------------------------------------------------------------------------------------------ statistics

#: the columns of the table of series, in this order: who a series is (`parameter` is `<resolution>/<dataset>/<name>`,
#: the form `parameters` takes), what it was searched over. A column null in every row is left out, as in `stations`
_SERIES_COLUMNS = (
    "station_id",
    "name",
    "parameter",
    "unit",
    "unit_symbol",
    "units",
    "unit_symbols",
    "first",
    "last",
    "searched",
    "expected",
    "gaps",
    "years_needed",
    "years_used_min",
    "years_used_max",
    "reference_complete",
)
#: the columns of the table of series that are an attribute of the table where every row of two or more has the same
_SERIES_LIFTED = frozenset({"parameter", "unit", "unit_symbol", "units", "unit_symbols", "years_needed"})
#: the columns of the table of the statistics over the groups of each series (`over_groups`), one row for each aggregate
_OVER_COLUMNS = ("station_id", "parameter", "aggregate", "groups", "usable", "min", "max", "mean")
_OVER_LIFTED = frozenset({"parameter", "aggregate"})
#: the columns of the table of the trends (`trends`), `ci95` of the JSON as its two ends
_TREND_COLUMNS = (
    "station_id",
    "parameter",
    "aggregate",
    "month",
    "unit",
    "unit_symbol",
    "slope_per_decade",
    "ci95_low",
    "ci95_high",
    "p_value",
    "n",
    "first_year",
    "last_year",
    "missing_years",
    "lag1",
)
_TREND_LIFTED = frozenset({"parameter", "aggregate", "unit", "unit_symbol"})
#: the columns of a table of groups that are an attribute of the table where every row of two or more has the same: the
#: identity of the series and the facts every group has, never an aggregate (a value that happens to repeat is no rule)
_GROUPS_LIFTED = frozenset({"station_id", "year", "month", "day", "hour", "expected", "complete"})
#: the aggregates of a request (`group_statistics.AGGREGATES`), which the columns of a group are named by: each is
#: written with the unit of its values in the column line, `count` (a number of values) with none
AGGREGATE_NAMES = frozenset(
    {"count", "mean", "sum", "min", "max", "earliest", "latest", "longest_run", "median"}
    | {f"p{n}" for n in range(1, 100)}
)


def _stat_cell(value: object) -> str:
    """Write one cell of the statistics: nothing for a null (or a NaN or an infinity, null in the JSON too)."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return ""
    return cell(value)


def _units_text(units: Mapping[str, str] | None) -> str:
    """Write the units of the aggregates that differ from the series' (`sum=degree_celsius_day`), `; ` between them.

    A unit that holds a `;`, a quote, a backslash or more than a bare text can hold is a JSON string, so that the pairs
    are told apart whatever a unit says.
    """
    return "; ".join(
        f"{name}={unit if _is_bare(unit) and ';' not in unit else quote(unit)}" for name, unit in (units or {}).items()
    )


def _parameter_path(entry: Mapping[str, Any]) -> str:
    """Write the parameter of a series as `<resolution>/<dataset>/<name>`, the form `parameters` takes.

    Each of the first two words is a JSON string where it holds a slash or a colon (`_dataset_word`), the name where it
    holds a space, a quote or more (`token`): the words are told apart by the slashes, in a heading and in a cell alike.
    """
    return f"{_dataset_word(entry['resolution'])}/{_dataset_word(entry['dataset'])}/{token(entry['parameter'])}"


def _lifted(
    columns: Sequence[str], cells: Mapping[str, Sequence[str]], rows: int, liftable: frozenset[str]
) -> tuple[list[str], list[tuple[str, str]]]:
    """Split the columns into those a table shows and those it says once as an attribute `# <column>: <value>`.

    A column of the liftable ones that has the same non-empty cell in every row of a table of two or more is the
    attribute; every other column is shown.
    """
    lifted = [
        key for key in columns if key in liftable and rows > 1 and len(set(cells[key])) == 1 and cells[key][0] != ""
    ]
    return [key for key in columns if key not in lifted], [(key, cells[key][0]) for key in lifted]


def _series_table(series: Sequence[Mapping[str, Any]]) -> Table | None:
    """Write the series of the answer, a row each: who it is, from when to when it was searched, how much of it."""
    if not series:
        return None
    cells = {
        "station_id": [cell(s["station_id"]) for s in series],
        "name": [_stat_cell(s.get("name")) for s in series],
        "parameter": [cell(_parameter_path(s)) for s in series],
        "unit": [_stat_cell(s.get("unit")) for s in series],
        "unit_symbol": [_stat_cell(s.get("unit_symbol")) for s in series],
        "units": [cell(_units_text(s.get("units"))) if s.get("units") else "" for s in series],
        "unit_symbols": [cell(_units_text(s.get("unit_symbols"))) if s.get("unit_symbols") else "" for s in series],
        "first": [_search_stamp(s.get("first_timestamp"), s["resolution"]) for s in series],
        "last": [_search_stamp(s.get("last_timestamp"), s["resolution"]) for s in series],
        "searched": [_stat_cell(s.get("searched")) for s in series],
        "expected": [_stat_cell(s.get("expected")) for s in series],
        "gaps": [_stat_cell(s.get("gaps")) for s in series],
        # `series[].reference` of the JSON, but for the years themselves, which `# search:` names
        **{
            key: [_stat_cell((s.get("reference") or {}).get(key)) for s in series]
            for key in ("years_needed", "years_used_min", "years_used_max")
        },
        "reference_complete": [_stat_cell((s.get("reference") or {}).get("complete")) for s in series],
    }
    present = [key for key in _SERIES_COLUMNS if any(cells[key])]
    shown, attributes = _lifted(present, cells, len(series), _SERIES_LIFTED)
    return Table("series", shown, [[cells[key][i] for key in shown] for i in range(len(series))], attributes)


def _over_groups_table(series: Sequence[Mapping[str, Any]]) -> Table | None:
    """Write the statistics over the complete groups of each series (`over_groups`), a row for each aggregate."""
    rows = [(s, name, body) for s in series for name, body in (s.get("over_groups") or {}).items()]
    if not rows:
        return None
    cells = {
        "station_id": [cell(s["station_id"]) for s, _, _ in rows],
        "parameter": [cell(_parameter_path(s)) for s, _, _ in rows],
        "aggregate": [name for _, name, _ in rows],
        **{key: [_stat_cell(body.get(key)) for _, _, body in rows] for key in _OVER_COLUMNS[3:]},
    }
    shown, attributes = _lifted(_OVER_COLUMNS, cells, len(rows), _OVER_LIFTED)
    return Table("over_groups", shown, [[cells[key][i] for key in shown] for i in range(len(rows))], attributes)


def _trends_table(series: Sequence[Mapping[str, Any]]) -> Table | None:
    """Write the trends of each series (`trends`), a row for each aggregate, and calendar month where `by` has it."""
    rows = [(s, trend) for s in series for trend in s.get("trends") or []]
    if not rows:
        return None
    cells = {
        "station_id": [cell(s["station_id"]) for s, _ in rows],
        "parameter": [cell(_parameter_path(s)) for s, _ in rows],
        **{key: [_stat_cell(trend.get(key)) for _, trend in rows] for key in _TREND_COLUMNS[2:]},
    }
    # `ci95` of the JSON is two columns
    for at, key in enumerate(("ci95_low", "ci95_high")):
        cells[key] = [_stat_cell(trend["ci95"][at]) if trend.get("ci95") else "" for _, trend in rows]
    columns = [key for key in _TREND_COLUMNS if key != "month" or any(cells[key])]
    shown, attributes = _lifted(columns, cells, len(rows), _TREND_LIFTED)
    return Table("trends", shown, [[cells[key][i] for key in shown] for i in range(len(rows))], attributes)


def _group_label(key: str, unit: str | None, units: Mapping[str, str], aggregate: str | None = None) -> str:
    """Write the column line of a group's field: an aggregate with its unit symbol, `mean(°C)`, any other as is.

    A `count` has no unit; the unit of a `sum` of temperatures is the degree days of `unit_symbols`. The name is the
    text before the first bracket, which is where the unit begins. The `normal` and the `anomaly` of a `reference`
    are in the unit of its `aggregate`, the one the request has, and `percent_of_normal` in `%`.
    """
    if key == "percent_of_normal":
        return cell(f"{key}(%)")
    if key in ("normal", "anomaly") and aggregate is not None and aggregate != "count":
        unit = units.get(aggregate, unit)
        return cell(f"{key}({unit})" if unit else key)
    if key not in AGGREGATE_NAMES or key in ("count", "longest_run"):
        return cell(key)
    unit = units.get(key, unit)
    return cell(f"{key}({unit})" if unit else key)


def _groups_table(members: Sequence[Mapping[str, Any]], aggregate: str | None = None) -> Table | None:
    """Write the groups of one parameter, a row each, with the station of each: the answer's order, or by rank.

    The order is that of the series and, in each, of its groups; with `per=none` the groups carry the `rank` that
    places them over the stations of the parameter, and they are written in that order, which the series (in the order
    of their best group) and their groups (in the order of `sort`) have in the JSON too. The columns are the keys of a
    group in the order the JSON has them; the unit is in the column line of each aggregate.
    """
    rows = [(s["station_id"], group) for s in members for group in s.get("groups") or []]
    if not rows:
        return None
    if any("rank" in group for _, group in rows):
        rows.sort(key=lambda row: row[1].get("rank", 0))
    keys = list(dict.fromkeys(key for _, group in rows for key in group))
    cells = {"station_id": [cell(station) for station, _ in rows]}
    cells.update({key: [_stat_cell(group.get(key)) for _, group in rows] for key in keys})
    # the JSON writes the date of a `min`, a `max`, an `earliest`, a `latest` or a `longest_run` as every
    # timestamp, to the microsecond with its offset; the text writes it short, as `values` does: a day for whole days,
    # else the minute (GH-4892)
    resolution = members[0]["resolution"]
    for key in keys:
        if key.endswith("_at"):
            cells[key] = [_search_stamp(group.get(key), resolution) for _, group in rows]
    shown, attributes = _lifted(["station_id", *keys], cells, len(rows), _GROUPS_LIFTED)
    unit, units = members[0].get("unit_symbol"), members[0].get("unit_symbols") or {}
    heading = f"groups {_parameter_path(members[0])}"
    columns = [key if key == "station_id" else _group_label(key, unit, units, aggregate) for key in shown]
    return Table(heading, columns, [[cells[key][i] for key in shown] for i in range(len(rows))], attributes)


def _statistics_option(key: str, value: Any) -> str | None:  # noqa: ANN401
    """Write an option of `statistics` as its `search` line has it, None where the line leaves it out.

    Of `plausibility` the line has only the checks that ran in a mode other than their default (`range:soft`).
    """
    if key == "plausibility":
        value = [f"{check}:{mode}" for check, mode in value.items() if mode != default_mode(check)]
    if key in ("normals", "trend"):
        return "true" if value else None
    if value is None or value == []:
        return None
    return ",".join(value) if isinstance(value, list) else str(value)


def _search_lines(block: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Write what `statistics` searched: the options as read, the window where it is not the request's, the totals.

    The totals are the sums over all the series, those the answer does not list included, and where the answer was cut
    `groups_returned` is the groups it holds.
    """
    search = block.get("search")
    if not search:
        return []
    options = " ".join(
        f"{key}={written}"
        for key, value in search["options"].items()
        if key != "value_limits" and (written := _statistics_option(key, value)) is not None
    )
    lines = [("search", text_value(options or "none"))]
    if limits := search["options"].get("value_limits"):
        # a line of its own, as JSON: a key may be a source's name with spaces in it
        lines.append(("search_value_limits", json.dumps(limits, ensure_ascii=False, separators=(",", ":"))))
    window, request = search.get("window") or {}, block["request"]
    if (window.get("start"), window.get("end")) != (request.get("start"), request.get("end")):
        lines.append(("search_window", f"{_window_bound(window.get('start'))}/{_window_bound(window.get('end'))}"))
    totals = " ".join(f"{key}={value}" for key, value in search["totals"].items() if value is not None)
    lines.append(("search_totals", totals))
    return lines


def statistics_document(block: Mapping[str, Any], series: Sequence[Mapping[str, Any]]) -> Document:
    """Build the answer of the `statistics` tool: the header, a table of groups for each parameter, the series.

    The grammar is that of `values`: the same header (the provider, the licence and the credit line, what wetterdienst
    did, the window, the warnings, among them `extreme-flagged`, `incomplete-groups`, `gaps-allowed` and
    `ties-not-shown`),
    with `parameters` (what the request resolved, whole: `parameters_lines`), `selection` (how the stations were chosen
    and how many), `search` (the options as read) and `search_totals` (what the whole answer searched and made).

    The tables, each with every field of the JSON's series (`StatisticsResult.series_dicts()`):

    - `groups <resolution>/<dataset>/<parameter>`, a row for each group with the `station_id` in front, the columns
      of `by` and the aggregates with their unit in the column line, then `searched`, `expected`, `missing_run`
      where asked and `complete`. A null (the `mean` of a group that is not complete) is an empty cell;
      `<aggregate>_at` is the date of a `min`, a `max`, an `earliest`, a `latest` or a
      `longest_run`. With a `reference` the `normal` and `anomaly` follow, with the unit of the aggregate, and
      `percent_of_normal(%)`. A station, a calendar column,
      `expected` or `complete` that is the same in every row of two or more is an attribute `# column: value` under
      the heading;
    - `series`, a row for each station and parameter: its `name`, `unit`, the span searched (`first`, `last`) and how
      much of it (`searched`, `expected`, `gaps`);
    - `over_groups`, the min, max and mean over the complete groups of a series, a row for each aggregate;
    - `trends`, with `trend`: a row for each series and aggregate, and each calendar month where `by` has `month`,
      with the slope per decade, its 95 % range (`ci95_low`, `ci95_high`), `p_value`, the years and `lag1`.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`), with `search`.
        series: The series of the answer as its JSON has them, each with its `groups`.

    """
    # the unit of a `normal` is that of the one aggregate a request with a `reference` has
    options = (block.get("search") or {}).get("options") or {}
    aggregate = options["aggregate"][0] if options.get("reference") else None
    tables = [
        table for table in (_groups_table(members, aggregate) for members in _by_parameter(series)) if table is not None
    ]
    after = (_series_table(series), _over_groups_table(series), _trends_table(series))
    tables += [table for table in after if table is not None]
    header = header_of(block)
    selected = block["request"].get("stations")
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    lines = parameters_lines(block["request"].get("parameters") or [])
    if selected is not None:
        lines.insert(0, ("selection", f"{selected['filter']} count={selected['count']}"))
    header[at:at] = [*lines, *_search_lines(block)]
    rows = sum(len(s.get("groups") or []) for s in series)
    return Document("statistics", header, tables, rows)


def _by_parameter(series: Sequence[Mapping[str, Any]]) -> list[list[Mapping[str, Any]]]:
    """Group the series by parameter (resolution, dataset, name), in the order the answer first has each."""
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for s in series:
        grouped.setdefault((s["resolution"], s["dataset"], s["parameter"]), []).append(s)
    return list(grouped.values())


def statistics_text(block: Mapping[str, Any], series: Sequence[Mapping[str, Any]]) -> str:
    """Write the answer of the `statistics` tool as compact text (`statistics_document`, `render`)."""
    return render(statistics_document(block, series))


# ------------------------------------------------------------------------------------------------------ station ids

#: the columns of a provider of the answer of `station_ids` that its table writes, in this order, `license` by key
_ID_PROVIDER_COLUMNS = (
    "provider",
    "name_english",
    "name_local",
    "country",
    "copyright",
    "url",
    "license",
    "attribution",
)
#: the columns of a network the search asked that its table writes, in this order
_SEARCHED_COLUMNS = ("provider", "network", "resolution", "dataset", "ids", "status", "stations_with_ids", "message")
#: the columns that say which network a row of `searched` is, never lifted into an attribute of the table
_SEARCHED_IDENTITY = frozenset({"provider", "network"})
#: the ids a request gives, in the order its line writes them
_ID_KEYS = ("wmo_id", "wigos_id", "icao_id")


def _id_item(text: str) -> str:
    """Write one id of a list on a header line: bare, or a JSON string where a space, comma or quote would end it."""
    return quote(text) if token(text) != text or "," in text else text


def _id_words(pairs: Iterable[tuple[str, Iterable[str] | str | None]]) -> str:
    """Write `key=a,b key=c` for the keys that have an id or a filter: a list is comma-separated, as a call gives it."""
    words = []
    for key, value in pairs:
        if value is None or value in ([], ""):
            continue
        items = [value] if isinstance(value, str) else list(value)
        words.append(f"{key}=" + ",".join(_id_item(item) for item in items))
    return " ".join(words)


def _searched_table(searched: Sequence[Mapping[str, Any]]) -> Table | None:
    """Write the networks a search for an id asked as a table, a row each, in the order they were asked.

    As for the stations, a column that is null in every row is left out and one with the same value in every row of a
    table of two or more (`status`, mostly) is an attribute `# <column>: <value>`, but for the provider and the network,
    which say which row it is. `ids` is the id columns the network's list fills, joined by `|`.
    """
    if not searched:
        return None
    cells = {
        key: [
            _list_cell(row[key]) if key == "ids" else cell(row.get(key)) if row.get(key) is not None else ""
            for row in searched
        ]
        for key in _SEARCHED_COLUMNS
    }
    present = [key for key in _SEARCHED_COLUMNS if any(cells[key])]
    lifted = [
        key for key in present if len(searched) > 1 and key not in _SEARCHED_IDENTITY and len(set(cells[key])) == 1
    ]
    shown = [key for key in present if key not in lifted]
    return Table(
        "searched",
        shown,
        [[cells[key][i] for key in shown] for i in range(len(searched))],
        [(key, cells[key][0]) for key in lifted],
    )


def _id_providers_tables(providers: Sequence[Mapping[str, Any]]) -> list[Table]:
    """Write the providers that have a station in the answer, with their terms: `providers` and `licenses`.

    The grammar of the `providers` tool: a licence is a key into the table of licences, written once however many
    providers publish under it (`_licenses_table`).
    """
    if not providers:
        return []
    licenses, keys = _licenses_table(providers)
    rows = [
        [
            cell(provider["provider"]),
            cell(provider["name_english"]),
            cell(provider["name_local"]),
            cell(provider["country"]),
            cell(provider["copyright"]),
            cell(provider["url"]),
            cell(key),
            cell(provider["attribution"]),
        ]
        for provider, key in zip(providers, keys, strict=True)
    ]
    tables = [Table("providers", list(_ID_PROVIDER_COLUMNS), rows)]
    return tables + ([licenses] if licenses is not None else [])


def station_ids_document(block: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> Document:
    """Build the answer of the `station_ids` tool: the header, the stations, their providers and the networks asked.

    The grammar is that of `stations` (the same `stations` table, `stations_listing`: a row for each station and network
    with `provider` and `network` first, then `station_id`, the name, the position, the three ids, the `resolution` and
    `dataset` of the list it comes from, and `matched_by` with `match`; what every row has is an attribute, but for the
    ids, which stay in every row, and a column that is null in every row is left out) and of `providers` (the
    `providers` and `licenses` tables, for the providers that have a station). The header says what was asked
    (`request`: the ids and the filters as read, `also_searched`: the ids searched besides, by an equivalence), the
    counts, what wetterdienst did, and every warning, the note of a cut
    answer one of them. The table `searched` lists every network that was asked, with what came of it.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`StationIdsMetadata.model_dump(mode="json")`).
        rows: The stations of the answer as its JSON has them: `StationIdSearchResult.to_dict()`.

    """
    request = block["request"]
    also = request["also_searched"]
    asked = [
        *((key, request[key]) for key in _ID_KEYS),
        ("provider", request["provider"]),
        ("network", request["network"]),
    ]
    header: list[tuple[str, str]] = [("request", text_value(_id_words(asked)))]
    if also["wmo_id"] or also["wigos_id"]:
        searched_too = [("wmo_id", also["wmo_id"]), ("wigos_id", also["wigos_id"])]
        header.append(("also_searched", text_value(_id_words(searched_too))))
    header.append(("counts", text_value(" ".join(f"{key}={value}" for key, value in block["counts"].items()))))
    header += [
        ("processing", text_value(block["processing_note"])),
        _producer_line(block),
        ("retrieved", retrieved_text(block["retrieved_at"])),
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
        *_warning_lines(block),
    ]
    listing = stations_listing(rows, per_row=frozenset(_ID_KEYS))
    tables = [] if listing is None else [listing]
    tables += _id_providers_tables(block["providers"])
    searched = _searched_table(block["searched"])
    tables += [] if searched is None else [searched]
    return Document("station_ids", header, tables, len(rows))


def station_ids_text(block: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str:
    """Write the answer of the `station_ids` tool as compact text (`station_ids_document`, `render`)."""
    return render(station_ids_document(block, rows))


# --------------------------------------------------------------------------------------------------- storm cells

#: the columns of the table `cells`, in this order: the keys of a cell of the JSON, as they are there (the unit is the
#: end of the name: `cell_speed_kmh`), but for `geometry`, which is `outline_lat_lon`. `reference_time` is a column
#: only where some cell is of another time than the scan
_CELL_COLUMNS = (
    "reference_time",
    "cell_id",
    "code",
    "predecessor_code",
    "split_event",
    "merge_event",
    "first_detection",
    "number_detections",
    "severity",
    "severity_label",
    "severity_decimal",
    "hail_flag",
    "heavy_rain_flag",
    "gust_flag",
    "centroid_latitude",
    "centroid_longitude",
    "cell_speed_kmh",
    "direction_degrees",
    "covered_area_km2",
    "echo_top_msl_m",
    "max_reflectivity_dbz",
    "vil_kg_m2",
    "max_estimated_gust_kmh",
    "heavy_rain_potential_mm",
)
#: the name of the column of the outline: its vertices as `latitude longitude` pairs, rings apart
OUTLINE_COLUMN = "outline_lat_lon"
#: the columns that are times (`stamp`), of the cells and of the track
_CELL_TIMES = frozenset({"reference_time", "first_detection", "time"})
#: the columns of the cells that are lifted into an attribute where every cell of a table of two or more has one value:
#: the two flags of the tracking, which are false for most. Every measure and every id stays in every row, so that a
#: model reads a cell's severity, speed and position off its row
_CELL_LIFTABLE = frozenset({"split_event", "merge_event"})
#: the columns of the table `track`: the keys of a position of the forecast, as the JSON has them, after the cell's
_TRACK_COLUMNS = (
    "time",
    "latitude",
    "longitude",
    "uncertainty_major_km",
    "uncertainty_minor_km",
    "uncertainty_angle_degrees",
)
#: the geometry a cell has in the JSON: its outline, or the point of its centre (`geometry=centroid`)
GEOMETRY_OUTLINE = "outline"
GEOMETRY_CENTROID = "centroid"


def _ring_text(ring: Sequence[Sequence[float]]) -> str:
    """Write a ring of GeoJSON (`[longitude, latitude]`, closed) as `latitude longitude` pairs joined by `;`."""
    return ";".join(f"{number(lat)} {number(lon)}" for lon, lat in ring)


def _outline_text(geometry: Mapping[str, Any] | None) -> str:
    """Write the outline of a cell: its rings apart by `|`, each as `_ring_text`; nothing for a point or no outline.

    A `Polygon` of the JSON is one ring and a `MultiPolygon` one polygon of one ring each (the outline of
    `dwd/storm_cells` has no hole), so the number of rings is what tells them apart.
    """
    if geometry is None or geometry["type"] not in ("Polygon", "MultiPolygon"):
        return ""
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return "|".join(_ring_text(ring) for polygon in polygons for ring in polygon)


def _cell_text(key: str, value: object) -> str:
    """Write one value of a cell: nothing for a null (a NaN or an infinity too, as in the JSON); a time `stamp`."""
    if not _finite(value):
        return ""
    if key in _CELL_TIMES:
        return stamp(_parse(str(value)))
    return cell(value)


def _cells_table(cells: Sequence[Mapping[str, Any]], scan_time: str | None) -> Table | None:
    """Write the cells as a table `cells`, a row each in the order of the JSON; None where there are none.

    The columns are the keys of the JSON, in the order of `_CELL_COLUMNS`, and `outline_lat_lon` last. As in the other
    tables, a column that is null in every cell is left out (a column that is missing is null in every row, but
    `cell_id` and `code` are always there), and `split_event` or `merge_event` that has one value in every cell of a
    table of two or more is an attribute `# <column>: <value>`; every other column stays in every row
    (`_CELL_LIFTABLE`). `reference_time` is a column only where a cell is of another time than the scan.
    """
    if not cells:
        return None
    scan = None if scan_time is None else stamp(_parse(scan_time))
    columns = {key: [_cell_text(key, c.get(key)) for c in cells] for key in _CELL_COLUMNS if key != "reference_time"}
    columns[OUTLINE_COLUMN] = [_outline_text(c.get("geometry")) for c in cells]
    times = [_cell_text("reference_time", c.get("reference_time")) for c in cells]
    if any(text != scan for text in times):
        columns = {"reference_time": times, **columns}
    # `cell_id` and `code` are always columns, so that a row of empty cells is a line of commas and never a blank line
    present = [key for key, texts in columns.items() if key in ("cell_id", "code") or any(texts)]
    lifted = [key for key in present if len(cells) > 1 and key in _CELL_LIFTABLE and len(set(columns[key])) == 1]
    shown = [key for key in present if key not in lifted]
    attributes = [(key, columns[key][0]) for key in lifted]
    return Table(
        "cells",
        shown,
        [[columns[key][i] for key in shown] for i in range(len(cells))],
        attributes,
    )


def _track_table(cells: Sequence[Mapping[str, Any]], *, with_time: bool) -> Table | None:
    """Write the forecast positions of the cells as one table `track`: a row for each position, `cell_id` first.

    `reference_time` follows `cell_id` where the table of the cells has it (`with_time`), so that a row says which cell
    it is of. No row, no table: a request without `track`, and a cell whose track is empty, have none.
    """
    rows: list[list[str]] = []
    for c in cells:
        key = [cell(c.get("cell_id"))]
        if with_time:
            key.append(_cell_text("reference_time", c.get("reference_time")))
        rows.extend(
            [*key, *(_cell_text(name, position.get(name)) for name in _TRACK_COLUMNS)]
            for position in c.get("track") or []
        )
    if not rows:
        return None
    return Table("track", ["cell_id", *(["reference_time"] if with_time else []), *_TRACK_COLUMNS], rows)


def _geometry_kind(cells: Iterable[Mapping[str, Any]]) -> str | None:
    """Tell whether the cells have their outline or the point of their centre; None where none has a geometry."""
    for c in cells:
        geometry = c.get("geometry")
        if geometry is not None:
            return GEOMETRY_CENTROID if geometry["type"] == "Point" else GEOMETRY_OUTLINE
    return None


def storm_cells_document(block: Mapping[str, Any], answer: Mapping[str, Any]) -> Document:
    """Build the answer of the `storm_cells` tool: the header of the scan, the table of its cells and their tracks.

    The header is that of `values` (the provider, the licence and the credit line, what wetterdienst did, the clock, the
    producer, the warnings) with three more lines before the warnings: `reference_time` (the scan the cells are of,
    which an empty scan has too, so that no cell says when it was true), `geometry` (`outline` or `centroid`, where some
    cell has one) and `api_version` with `schema_version`. The tables are `cells` (a row for each cell: the fields of
    the JSON, the outline as a column) and `track` (a row for each forecast position of each cell, with the id of the
    cell). The end line counts the cells.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`).
        answer: The cells as `DwdStormCellsResult.to_dict()` has them: `reference_time` and `cells`, the times as text.

    """
    cells: Sequence[Mapping[str, Any]] = answer["cells"]
    scan = answer.get("reference_time")
    header = header_of(block)
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    extra: list[tuple[str, str]] = []
    if scan is not None:
        extra.append(("reference_time", stamp(_parse(scan))))
    if (kind := _geometry_kind(cells)) is not None:
        extra.append(("geometry", kind))
    extra += [
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
    ]
    header[at:at] = extra
    table = _cells_table(cells, scan)
    tables = [] if table is None else [table]
    track = _track_table(cells, with_time="reference_time" in (table.columns if table else ()))
    tables += [] if track is None else [track]
    return Document("storm_cells", header, tables, len(cells))


def storm_cells_text(block: Mapping[str, Any], answer: Mapping[str, Any]) -> str:
    """Write the answer of the `storm_cells` tool as compact text (`storm_cells_document`, `render`)."""
    return render(storm_cells_document(block, answer))


# --------------------------------------------------------------------------------------------------------- history

#: the sections of a station's history in the order the JSON has them, each by the path of its records and with the
#: keys of a record in the order the table writes them (the model's fields, the record's own `station_id` aside: a
#: record has that of its history); the `valid_from` and `valid_to` of a record come first, as the one thing every
#: record of a history says
_HISTORY_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("name.station", ("valid_from", "valid_to", "station_name")),
    ("name.operator", ("valid_from", "valid_to", "operator_name")),
    (
        "parameter",
        (
            "valid_from",
            "valid_to",
            "station_name",
            "parameter",
            "description",
            "unit",
            "data_source",
            "extra_info",
            "special",
            "literature",
        ),
    ),
    (
        "device",
        (
            "valid_from",
            "valid_to",
            "station_name",
            "device_type",
            "method",
            "device_height",
            "station_elevation",
            "latitude",
            "longitude",
        ),
    ),
    ("geography", ("valid_from", "valid_to", "station_name", "station_elevation", "latitude", "longitude")),
    (
        "missing_data.summary",
        ("valid_from", "valid_to", "station_name", "parameter", "missing_count", "description"),
    ),
    (
        "missing_data.periods",
        ("valid_from", "valid_to", "station_name", "parameter", "missing_count", "description"),
    ),
)
#: the keys that say which history a row of a table belongs to; a table of one history for its station has none
_HISTORY_IDENTITY = ("station_id", "resolution", "dataset")
#: the column of a record whose own `station_id` is not that of its history (empty where it is the same)
HISTORY_RECORD_STATION = "record_station_id"
#: the keys of a record that are timestamps
_HISTORY_STAMPS = frozenset({"valid_from", "valid_to"})
#: the heading of the table of the identities of the histories, which is also what names the one history of an answer
HISTORIES_HEADING = "histories"


def _history_cell(key: str, value: object) -> str:
    """Write a cell of a record of a history: nothing for a null, a date for midnight UTC, else as `cell` does."""
    if not _finite(value):
        return ""
    if key in _HISTORY_STAMPS:
        return _listing_stamp(str(value))
    return cell(value)


def _history_records(history: Mapping[str, Any], path: str) -> list[Mapping[str, Any]] | None:
    """Give the records of a section (`name.station`, `parameter`, ...) of a history, None if it has no such section."""
    node: Any = history
    for step in path.split("."):
        if not isinstance(node, dict) or step not in node:
            return None
        node = node[step]
    return node


def _history_table(
    path: str, columns: Sequence[str], histories: Sequence[Mapping[str, Any]], *, identity: bool
) -> Table:
    """Write one section of the histories as a table: a row for each record, the history of each row in front.

    The heading is `history <path>`. Where the answer holds several histories each row says its own (`station_id`,
    `resolution`, `dataset`); where it holds one, that is the one `histories` names and the rows leave it out. A
    column that is empty in every row is left out (a null in every record), and one that has the same cell in every
    row of two or more (the `station_name`, a `special` of `""`) is an attribute `# <column>: <value>` under the
    heading. A table of no rows keeps every column: the section is there and has no records.
    """
    rows = [(history, record) for history in histories for record in _history_records(history, path) or []]
    keys = [*(_HISTORY_IDENTITY if identity else ()), *columns]
    cells: dict[str, list[str]] = {
        key: [
            _history_cell(key, history.get(key) if key in _HISTORY_IDENTITY else record.get(key))
            for history, record in rows
        ]
        for key in keys
    }
    # the record's own station id, written only where it is not its history's: `station_id` is that of the history
    own = [str(record["station_id"]) if record.get("station_id") is not None else "" for _, record in rows]
    differs = [mine != str(history["station_id"]) for mine, (history, _) in zip(own, rows, strict=True)]
    if any(differs):
        keys.append(HISTORY_RECORD_STATION)
        cells[HISTORY_RECORD_STATION] = [cell(mine) if diff else "" for mine, diff in zip(own, differs, strict=True)]
    if rows:
        keys = [key for key in keys if any(cells[key])]
    lifted = [key for key in keys if len(rows) > 1 and len(set(cells[key])) == 1 and cells[key][0] != ""]
    shown = [key for key in keys if key not in lifted]
    return Table(
        f"history {path}",
        shown,
        [[cells[key][i] for key in shown] for i in range(len(rows))],
        [(key, cells[key][0]) for key in lifted],
    )


def _histories_table(histories: Sequence[Mapping[str, Any]]) -> Table:
    """Write which histories the answer holds, a row for each: the station, and the resolution and dataset it is of."""
    columns = [
        key for key in _HISTORY_IDENTITY if key == "station_id" or any(h.get(key) is not None for h in histories)
    ]
    return Table(HISTORIES_HEADING, columns, [[cell(history.get(key)) for key in columns] for history in histories])


def history_document(
    block: Mapping[str, Any],
    histories: Sequence[Mapping[str, Any]],
    stations: Sequence[Mapping[str, Any]] | None = None,
) -> Document:
    """Build the answer of the `history` tool: the header, the stations, which histories it holds, each section.

    The grammar is that of `values`: the same header (the provider, the licence and the credit line, what wetterdienst
    did, the warnings), with `selection` (how the stations were chosen and how many) and `parameters` (what the
    request resolved, whole: `parameters_lines`) as `statistics` has them. The tables:

    - `stations`, the stations of the request (`with_stations`), as in the `stations` tool;
    - `histories`, a row for each history: its `station_id` and the `resolution` and `dataset` it was read for (a
      history of a provider that has it for the station as a whole has neither);
    - `history <section>` for each section the histories hold (`name.station`, `name.operator`, `parameter`, `device`,
      `geography`, `missing_data.summary`, `missing_data.periods`; a request's `sections` leaves the others out, as
      the JSON does), a row for each record, with its `station_id`, `resolution` and `dataset` in front where the
      answer holds more than one history. A section with no records is a table with its columns and no rows.

    Every field of the JSON is there; what is left out is told by a column that is not there (a null in every record),
    an attribute (the same in every row), the one history (its identity is in `histories` alone) or a record's own
    `station_id` that is its history's.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`).
        histories: The histories of the answer as its JSON has them (`TimeseriesHistory.to_dict()["histories"]`), the
            timestamps as text.
        stations: The stations of the request as the JSON's `stations` has them, where `with_stations` asked for them.

    """
    tables: list[Table] = []
    if stations and (listing := stations_listing(stations)) is not None:
        tables.append(listing)
    if histories:
        tables.append(_histories_table(histories))
        identity = len(histories) > 1
        tables += [
            _history_table(path, columns, histories, identity=identity)
            for path, columns in _HISTORY_SECTIONS
            if any(_history_records(history, path) is not None for history in histories)
        ]
    tables += [t for t in _metadata_tables(block, pl.DataFrame()) if t.heading == "parameters"]
    header = header_of(block)
    selected = block["request"].get("stations")
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    lines = parameters_lines(block["request"].get("parameters") or [])
    if selected is not None:
        lines.insert(0, ("selection", f"{selected['filter']} count={selected['count']}"))
    header[at:at] = lines
    return Document("history", header, tables, len(histories))


def history_text(
    block: Mapping[str, Any],
    histories: Sequence[Mapping[str, Any]],
    stations: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """Write the answer of the `history` tool as compact text (`history_document`, `render`)."""
    return render(history_document(block, histories, stations))


# ---------------------------------------------------------------------------------------------------------- kostra

#: the columns of the table of the design rain, in this order: the keys of a row of the JSON, each with its unit in its
#: name (`depth_mm`, `intensity_l_s_ha`), so that no column line needs a second spelling of it
_KOSTRA_COLUMNS = (
    "duration_minutes",
    "return_period_years",
    "depth_mm",
    "intensity_l_s_ha",
    "uncertainty_percent",
)
#: the corners of a cell in the order of the JSON, which lists them north-west, north-east, south-east, south-west
_KOSTRA_CORNERS = ("nw", "ne", "se", "sw")


def _words(pairs: Iterable[tuple[str, str]]) -> str:
    """Write `key=word key=word`: a word with a space or a quote (text of the provider) is a JSON string."""
    return " ".join(f"{key}={token(word)}" for key, word in pairs)


def _kostra_header(block: Mapping[str, Any], answer: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Write the header of the answer of `kostra`: the terms, the version, the cell, what was done, the warnings.

    The terms are those of `values` (`header_of`), with the notice of the version (`copyright`) that the JSON's
    `provider` block has; the version and its edition are what `metadata.request` resolves, the cell is the JSON's
    `cell` with its corners (`latitude,longitude`, WGS 84 degrees). There is no `time` line: the table has no time
    column.
    """
    provider = block["provider"]
    request = block["request"]
    cell_ = answer["cell"]
    corners = " ".join(
        f"{name}={number(lat)},{number(lon)}"
        for name, (lat, lon) in zip(_KOSTRA_CORNERS, cell_["corners"], strict=True)
    )
    return [
        ("provider", text_value(f"{provider['name_english']} ({request['provider']}/{request['network']})")),
        ("license", text_value(_license_text(provider))),
        ("attribution", text_value(provider.get("attribution") or "none stated")),
        ("copyright", text_value(provider["copyright"])),
        ("source", text_value(provider["url"])),
        ("request", text_value(_words([("version", request["version"]), ("edition", request["edition"])]))),
        (
            "cell",
            text_value(
                _words(
                    [
                        ("index_rc", cell_["index_rc"]),
                        ("row", number(cell_["row"])),
                        ("column", number(cell_["column"])),
                        ("latitude", number(cell_["latitude"])),
                        ("longitude", number(cell_["longitude"])),
                    ]
                )
            ),
        ),
        ("corners", text_value(f"{corners} (latitude,longitude)")),
        ("counts", text_value(" ".join(f"{key}={value}" for key, value in block["counts"].items()))),
        ("processing", text_value(block["processing_note"])),
        _retrieved_line(block),
        _producer_line(block),
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
        *_warning_lines(block),
    ]


def kostra_document(block: Mapping[str, Any], answer: Mapping[str, Any]) -> Document:
    """Build the answer of the `kostra` tool: the header and the table of the design rain of one cell.

    The table `values` has a row for each duration and return period, in the order of the JSON, and the keys of the JSON
    as its columns (`duration_minutes`, `return_period_years`, `depth_mm`, `intensity_l_s_ha`, `uncertainty_percent`),
    each with its unit in its name. Nothing is lifted into an attribute (a model reads the value of a duration and a
    return period off one row, with both in it, even where every row has the same duration), and a column that is null
    in every row is left out (the uncertainty of 2010R). A null of another row is an empty cell.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`KostraMetadata.model_dump(mode="json")`).
        answer: The answer as its JSON has it, without the block: `DwdKostraResult.to_dict()`.

    """
    rows = answer["values"]
    columns = [key for key in _KOSTRA_COLUMNS if any(row.get(key) is not None for row in rows)]
    tables = [Table("values", columns, [[cell(row.get(key)) for key in columns] for row in rows])] if rows else []
    return Document("kostra", _kostra_header(block, answer), tables, len(rows))


def kostra_text(block: Mapping[str, Any], answer: Mapping[str, Any]) -> str:
    """Write the answer of the `kostra` tool as compact text (`kostra_document`, `render`)."""
    return render(kostra_document(block, answer))


# -------------------------------------------------------------------------------------------------------- glossary

#: the keys of an entry of the glossary, in the order of the table: the name a call copies first, the long text last
_GLOSSARY_COLUMNS = ("name", "unit_type", "unit", "unit_symbol", "aggregation", "description")
#: the columns that stay in every row, never lifted into an attribute of the table (a table of one row has no attribute
#: at all): the name, which says which parameter a row is, and the quantity with its unit, which a caller copies out of
#: a row (`unit_type` and the unit's name are what `unit_targets` takes), as the ids of `station_ids` are
_GLOSSARY_IDENTITY = frozenset({"name", "unit_type", "unit", "unit_symbol"})


def _glossary_cell(value: object) -> str:
    """Write one cell of the glossary: nothing for a null (`aggregation` of a plain name), else the text.

    Every key of an entry is text, so a text that reads as a number or a bool is a JSON string, as in the provider's own
    columns of `stations`: a cell that is a number is a number, and none here is.
    """
    if value is None:
        return ""
    if isinstance(value, str) and _reads_as_number(value):
        return quote(value)
    return cell(value)


def glossary_document(entries: Sequence[Mapping[str, Any]], warnings: Sequence[Mapping[str, Any]] = ()) -> Document:
    """Build the answer of the `glossary` tool: the header and one table, `parameters`, a row for each entry (GH-4622).

    Args:
        entries: The JSON of `/api/glossary` as a list of dicts (`get_glossary()`): `name`, `unit_type`, `unit`,
            `unit_symbol`, `description` and `aggregation` (null for a plain name).
        warnings: The warnings of the request (`recorded_warnings()`): an old name of a renamed parameter, searched by
            its new name, is told as `deprecated-parameter`. The JSON carries it in a header the tool does not pass on.

    Everything the JSON holds is here, in the grammar of `stations` and `coverage`: a key that is null in every row is
    no column (a row lacks it: null), and a key with one value in every row of two or more, but for the `name` and the
    quantity with its unit (`unit_type`, `unit`, `unit_symbol`: each row keeps them, as a call copies them), is an
    attribute `# <column>: <value>` under the heading, which is that column's value in every row (`aggregation` of
    a search by `unit_type` that holds only means). The header tells every warning, one line each, or `warnings: none`;
    the last line (`# end rows=N`) counts the entries. An answer with no entry has no table.

    The `networks` of an entry are a table of their own, `networks`, under the attribute `# parameter: <name>`, a row
    for each with its resolutions joined by `|`; a parameter no network has is that table with no row.

    """
    cells = {key: [_glossary_cell(entry.get(key)) for entry in entries] for key in _GLOSSARY_COLUMNS}
    present = [key for key in _GLOSSARY_COLUMNS if any(cells[key])]
    lifted = [
        key for key in present if len(entries) > 1 and key not in _GLOSSARY_IDENTITY and len(set(cells[key])) == 1
    ]
    shown = [key for key in present if key not in lifted]
    header = _warning_lines({"warnings": warnings})
    tables = []
    if entries:
        rows = [[cells[key][i] for key in shown] for i in range(len(entries))]
        tables.append(Table("parameters", shown, rows, [(key, cells[key][0]) for key in lifted]))
    for entry in entries:
        if "networks" in entry:
            # one entry has them, the one `parameter` names whole, so the table says which in its heading
            rows = [
                [cell(found["provider"]), cell(found["network"]), _list_cell(found["resolutions"])]
                for found in entry["networks"]
            ]
            attributes = [("parameter", cell(entry["name"]))]
            tables.append(Table("networks", ["provider", "network", "resolutions"], rows, attributes))
    return Document("glossary", header, tables, len(entries))


def glossary_text(entries: Sequence[Mapping[str, Any]], warnings: Sequence[Mapping[str, Any]] = ()) -> str:
    """Write the answer of the `glossary` tool as compact text (`glossary_document`, `render`)."""
    return render(glossary_document(entries, warnings))


# -------------------------------------------------------------------------------------------------------- alerts

#: the columns of a warning of the JSON that the table `alerts` writes, in this order: the short ones first, so that a
#: row reads as a line, and the long free texts last. What the JSON has besides is a table of its own (`area_names`,
#: `warncell_ids`, `parameters`, `translations`, `geometry`)
_ALERT_COLUMNS = (
    "alert_id",
    "event",
    "event_code",
    "severity",
    "urgency",
    "certainty",
    "response_type",
    "status",
    "msg_type",
    "category",
    "groups",
    "effective",
    "onset",
    "expires",
    "sent",
    "language",
    "area_color",
    "sender_name",
    "web",
    "contact",
    "references",
    "headline",
    "description",
    "instruction",
)
#: the columns that are kept in every row, never lifted into an attribute of the table: what a reader of a warning
#: needs from its row (the warning, how bad, how soon, when, what to do)
_ALERT_PER_ROW = frozenset(
    {
        "alert_id",
        "event",
        "severity",
        "urgency",
        "certainty",
        "status",
        "onset",
        "expires",
        "sent",
        "headline",
        "description",
        "instruction",
    }
)
#: the columns of a warning that hold a time, written in UTC to the minute (and the seconds where there are some)
_ALERT_STAMPS = frozenset({"effective", "onset", "expires", "sent"})
#: the texts of a translation that its table always writes (the four that each language has of its own)
_TRANSLATED = ("event", "headline", "description", "instruction")
#: what the header says of the snapshot of a request that gave no `timestamp`
SNAPSHOT_LATEST = "latest"
#: what the table of the polygons says of its text: GeoJSON, in the coordinates of the JSON's `crs` block
GEOMETRY_NOTE = "GeoJSON MultiPolygon in EPSG:4326, coordinates as longitude, latitude"


def _json_text(value: object) -> str:
    """Write a nested value as the JSON text of one cell: compact, UTF-8 kept."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _alert_cell(key: str, value: Any) -> str:  # noqa: ANN401
    """Write one cell of a warning: a time in UTC, a list of words joined by `|`, any other text as text; null is empty.

    A column of the table is text whatever it holds (an event code `51`), so a text that reads as a number is bare
    there, and a reader that knows the column does not read it as one.
    """
    if value is None:
        return ""
    if key in _ALERT_STAMPS:
        return stamp(_parse(str(value)))
    if key == "groups":
        return cell("|".join(str(item) for item in value)) if value else ""
    return cell(str(value))


def _alerts_table(alerts: Sequence[Mapping[str, Any]]) -> Table | None:
    """Write the warnings as a table, a row each, in the order of the JSON; None where there are none.

    A column that is null in every row is no column (a row that lacks one has null there) and one with one value in
    every row of a table of two or more (the sender, the contact, the language, mostly) is an attribute
    `# <column>: <value>` under the heading, but for `_ALERT_PER_ROW`, which stay in every row.
    """
    if not alerts:
        return None
    cells = {key: [_alert_cell(key, alert.get(key)) for alert in alerts] for key in _ALERT_COLUMNS}
    present = [key for key in _ALERT_COLUMNS if any(cells[key])]
    lifted = [key for key in present if len(alerts) > 1 and key not in _ALERT_PER_ROW and len(set(cells[key])) == 1]
    shown = [key for key in present if key not in lifted]
    return Table(
        "alerts",
        shown,
        [[cells[key][i] for key in shown] for i in range(len(alerts))],
        [(key, cells[key][0]) for key in lifted],
    )


def _list_table(kind: str, column: str, number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write a list of areas of a warning (`kind`, its key in the JSON) as a table of its own; None where it is empty.

    The JSON has the area names and the warn cell ids as two lists, and the parser does not pair them (an area with two
    warn cells, or one with no name, shifts the later positions), so neither does the text: each list is a table, in the
    order of the JSON. A cut answer has the ones that match the `name` (names for a name, cells for an id).
    """
    items = alert.get(kind) or []
    if not items:
        return None
    return Table(f"{kind} alert={number}", [column], [[cell(item)] for item in items])


def _area_names_table(number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write the `area_names` of a warning as the table `area_names alert=<n>`, one name a row."""
    return _list_table("area_names", "area_name", number, alert)


def _warncell_ids_table(number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write the `warncell_ids` of a warning as the table `warncell_ids alert=<n>`, one id a row; None if none."""
    return _list_table("warncell_ids", "warncell_id", number, alert)


def _parameters_table(number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write the `parameters` of a warning (DWD's own name and value, a name may repeat) as a table; None if none."""
    parameters = alert.get("parameters") or []
    if not parameters:
        return None
    return Table(
        f"parameters alert={number}",
        ["name", "value"],
        [[cell(entry.get("name")), cell(entry.get("value"))] for entry in parameters],
    )


def _translations_table(number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write the further languages of a warning (`language=mul`) as a table; None where it has one language.

    The columns are `language` and the four texts that differ between the languages (`_TRANSLATED`), each written whole:
    where the JSON leaves one out, since it is the first block's, the text is the warning's own. A field besides those
    four that a translation has (`parameters`, where DWD writes a unit in the language's script) is a column of its own,
    as JSON text, empty where the translation lacks it.
    """
    translations = alert.get("translations") or []
    if not translations:
        return None
    extra = list(dict.fromkeys(key for t in translations for key in t if key != "language" and key not in _TRANSLATED))
    columns = ["language", *_TRANSLATED, *extra]

    def written(translation: Mapping[str, Any], key: str) -> str:
        if key in translation or key in _TRANSLATED:
            value = translation[key] if key in translation else alert.get(key)
            return "" if value is None else cell(_json_text(value) if isinstance(value, dict | list) else value)
        return ""

    return Table(
        f"translations alert={number}",
        columns,
        [[written(t, key) for key in columns] for t in translations],
    )


def _geometry_table(number: int, alert: Mapping[str, Any]) -> Table | None:
    """Write the polygon of a warning as one cell of GeoJSON text; None where it has none (or it was left out)."""
    geometry = alert.get("geometry")
    if not geometry:
        return None
    return Table(
        f"geometry alert={number}",
        ["geometry"],
        [[cell(_json_text(geometry))]],
        [("format", text_value(GEOMETRY_NOTE))],
    )


def _asked_line(asked: Mapping[str, Any]) -> str:
    """Write what the request asked as the call writes it: `granularity=community language=en latitude=54.3 name=Kiel`.

    The `timestamp`, the point and the name only where there are any; a name with a space, a comma or a quote is a JSON
    string.
    """
    words = [f"granularity={asked['granularity']}", f"language={asked['language']}"]
    if asked.get("timestamp") is not None:
        words.append(f"timestamp={stamp(_parse(str(asked['timestamp'])))}")
    if asked.get("latitude") is not None and asked.get("longitude") is not None:
        words += [f"latitude={number(asked['latitude'])}", f"longitude={number(asked['longitude'])}"]
    if asked.get("name") is not None:
        words.append(f"name={_id_item(asked['name'])}")
    return " ".join(words)


def alerts_document(block: Mapping[str, Any], answer: Mapping[str, Any], asked: Mapping[str, Any]) -> Document:
    """Build the answer of the `alerts` tool: the header, the warnings and the tables of what each has.

    The header is that of `values` (`header_of`: the provider, the licence, the credit line, the processing note, the
    clock, the producer; `time: UTC` always, for the `snapshot` and `timestamp` are times too) with the
    versions of the API and its schema, `request` (what was asked: `granularity`, `language`, the `timestamp`, the point
    and the name where the request had them: the JSON has none of it), `snapshot` (the time DWD produced the snapshot,
    or `latest`), and every warning of the answer, a cut to the budget (`answer-truncated`) and `no-area-matched`
    included. The table `alerts` is a row for each warning of the JSON, in its order; `area_names`, `warncell_ids`,
    `parameters`, `translations` and `geometry` follow, each with `alert=<n>` in its heading, the number of the
    warning's row, for the warnings that have any. The last line counts the warnings.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`).
        answer: The warnings as their JSON has them: `DwdWeatherAlertResult.to_dict()`, `snapshot` and `alerts`.
        asked: `granularity`, `language`, `timestamp`, `latitude`, `longitude` and `name` of the request.

    """
    alerts: Sequence[Mapping[str, Any]] = answer["alerts"]
    snapshot = answer.get("snapshot")
    header = header_of(block)
    warnings = header[len(header) - len(_warning_lines(block)) :]
    header = header[: len(header) - len(warnings)]
    header += [
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
        ("request", text_value(_asked_line(asked))),
        ("snapshot", SNAPSHOT_LATEST if snapshot is None else stamp(_parse(str(snapshot)))),
        *warnings,
    ]
    tables = [] if not alerts else [_alerts_table(alerts)]
    for builder in (_area_names_table, _warncell_ids_table, _parameters_table, _translations_table, _geometry_table):
        tables += [table for n, alert in enumerate(alerts, 1) if (table := builder(n, alert)) is not None]
    return Document("alerts", header, [table for table in tables if table is not None], len(alerts))


def alerts_text(block: Mapping[str, Any], answer: Mapping[str, Any], asked: Mapping[str, Any]) -> str:
    """Write the answer of the `alerts` tool as compact text (`alerts_document`, `render`)."""
    return render(alerts_document(block, answer, asked))


# --------------------------------------------------------------------------------------------------------- issues

#: the heading of the table of the runs, and its one column
ISSUES_HEADING = "issues"
ISSUES_COLUMN = "issue"


def issues_document(block: Mapping[str, Any], issues: Sequence[str]) -> Document:
    """Build the answer of the `issues` tool: the header and the table of the runs a forecast network lists.

    The header is that of `values` (`header_of`: the provider, the licence and the credit line, what wetterdienst did,
    the clock and the warnings, one line each), with the `station` the runs were asked for, the `counts` and the
    versions of the API and of its schema before the warnings, as for `station_ids`. The table `issues` has a row for
    each run, in the order of the JSON, in one column: when it was issued, an instant in UTC (the time to the minute,
    with seconds and a fraction only where there are some, as `time: UTC` says). An answer with no run has the table
    with its column and no row.

    Args:
        block: The `metadata` block of the answer as its JSON has it (`metadata_to_dict`).
        issues: The runs as the JSON's `issues` has them: ISO 8601 texts with an offset, `get_issues`' list.

    """
    header = header_of(block)
    ids = (block["request"].get("stations") or {}).get("ids") or []
    extra = [("station", text_value(",".join(ids)))] if ids else []
    extra += [
        ("counts", text_value(" ".join(f"{key}={value}" for key, value in block["counts"].items()))),
        ("api_version", text_value(str(block["api_version"]))),
        ("schema_version", text_value(str(block["schema_version"]))),
    ]
    at = next(i for i, (key, _) in enumerate(header) if key == "warnings" or key.startswith("warning "))
    header[at:at] = extra
    table = Table(ISSUES_HEADING, [ISSUES_COLUMN], [[stamp(_parse(issue))] for issue in issues])
    return Document("issues", header, [table], len(issues))


def issues_text(block: Mapping[str, Any], issues: Sequence[str]) -> str:
    """Write the answer of the `issues` tool as compact text (`issues_document`, `render`)."""
    return render(issues_document(block, issues))
