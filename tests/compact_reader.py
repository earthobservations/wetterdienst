# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A reader of the compact format (GH-4445), written from the grammar of `docs/usage/compact.md` and from nothing else.

It shares no code with `wetterdienst.io.compact`: a writer and a reader that agree on every case of the tests, the
hostile text included, hold the grammar and not one function against itself. `parse` reads the lines (the first
line, the header, the tables, the end line), `values` reads the tables of values back into what they stand for,
`{(station, resolution, dataset, parameter, timestamp): (value, flags)}`, `providers` the answer of that tool back into
its JSON, `estimate` the answer of `interpolate` and `summarize` (GH-4513): the point, the stations it was made
from, and each reading with its distance and stations, and `stations` the answer of that tool (GH-4513): the rows of
its JSON, a column left out or lifted into an attribute put back, and `glossary` the answer of that tool (GH-4622).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field, replace
from typing import Any

from wetterdienst.model.plausibility_modes import CHECKS, default_mode

FIRST = re.compile(r"^# wetterdienst-compact/(\d+) (\S+)$")
#: the notes after the default flags of a table of values
NOTE_ALL = " (all rows)"
NOTE_DIFFER = " (periods that differ are listed after the table)"


class FormatError(ValueError):
    """The text is not in the format."""


@dataclass
class Table:
    """A table: heading, attributes as `(key, text)`, columns, rows (each a list of text, None for an empty cell)."""

    heading: str
    attributes: list[tuple[str, str]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[list[str | None]] = field(default_factory=list)
    #: the attributes and the rows as written, which tell a text from a number that a quote marks (`stations`)
    raw_attributes: list[tuple[str, str]] = field(default_factory=list)
    raw_rows: list[str] = field(default_factory=list)

    def attribute(self, key: str) -> str | None:
        """Give the text of an attribute, None if the table has none."""
        return dict(self.attributes).get(key)


@dataclass
class Parsed:
    """An answer read: the version and tool of its first line, the header, the tables, the text after `# end `."""

    version: int
    tool: str
    header: list[tuple[str, str]]
    tables: list[Table]
    end: str

    def get(self, key: str, default: str | None = None) -> str | None:
        """Give the text of a header key, `default` if there is none."""
        return dict(self.header).get(key, default)

    def warnings(self) -> list[tuple[str, str]]:
        """Give the (code, text) of every warning line."""
        return [(key.removeprefix("warning "), value) for key, value in self.header if key.startswith("warning ")]

    def table(self, prefix: str) -> Table:
        """Give the first table whose heading starts with `prefix`."""
        return next(t for t in self.tables if t.heading.startswith(prefix))


def text_of(raw: str) -> str:
    """Read a header value: a JSON string where it starts with a quote, else the text as it is."""
    return json.loads(raw) if raw.startswith('"') else raw


def cells(line: str) -> list[str | None]:
    """Split a row at its commas: a cell that starts with a quote is a JSON string, an empty one is None."""
    out: list[str | None] = []
    i = 0
    while True:
        if line.startswith('"', i):
            j = i + 1
            while line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            out.append(json.loads(line[i : j + 1]))
            i = j + 1
            if i < len(line) and line[i] != ",":
                msg = f"text after a quoted cell: {line!r}"
                raise FormatError(msg)
        else:
            j = line.find(",", i)
            j = len(line) if j < 0 else j
            out.append(line[i:j] or None)
            i = j
        if i >= len(line):
            return out
        i += 1
        if i == len(line):
            out.append(None)
            return out


def parse(text: str) -> Parsed:  # noqa: C901, PLR0915
    """Read an answer into its parts, refusing what is not in the format."""
    if not text.endswith("\n"):
        msg = "the text does not end with a newline"
        raise FormatError(msg)
    lines = text.split("\n")[:-1]
    # a reader that splits lines the way Python's `splitlines` does must find the same lines
    if text.splitlines() != lines:
        msg = "a character other than the newline breaks a line"
        raise FormatError(msg)
    first = FIRST.match(lines[0])
    if not first:
        msg = f"not the first line of the format: {lines[0]!r}"
        raise FormatError(msg)
    blocks: list[list[str]] = [[]]
    for line in lines[1:]:
        if line == "":
            blocks.append([])
        else:
            blocks[-1].append(line)
    header = [_keyed(line) for line in blocks[0]]
    tables: list[Table] = []
    end = None
    for block in blocks[1:]:
        if not block:
            msg = "two blank lines in a row"
            raise FormatError(msg)
        if block[0].startswith("# end "):
            if len(block) != 1 or end is not None:
                msg = "the end line is alone, and once"
                raise FormatError(msg)
            end = block[0].removeprefix("# end ")
            continue
        if end is not None:
            msg = "a block after the end line"
            raise FormatError(msg)
        if not block[0].startswith("## "):
            msg = f"a block that is no table: {block[0]!r}"
            raise FormatError(msg)
        table = Table(block[0][3:])
        rest = block[1:]
        while rest and rest[0].startswith("# "):
            line = rest.pop(0)
            table.attributes.append(_keyed(line))
            table.raw_attributes.append((line[2:].partition(": ")[0], line[2:].partition(": ")[2]))
        if not rest:
            msg = f"a table without a column line: {table.heading!r}"
            raise FormatError(msg)
        columns = cells(rest[0])
        table.columns = [c or "" for c in columns]
        for row in rest[1:]:
            if row.startswith("#"):
                msg = f"a row that looks like a structural line: {row!r}"
                raise FormatError(msg)
            parsed = cells(row)
            if len(parsed) != len(columns):
                msg = f"a row of {len(parsed)} cells in a table of {len(columns)} columns: {row!r}"
                raise FormatError(msg)
            table.rows.append(parsed)
            table.raw_rows.append(row)
        tables.append(table)
    if end is None:
        msg = "no end line"
        raise FormatError(msg)
    return Parsed(int(first.group(1)), first.group(2), header, tables, end)


def _keyed(line: str) -> tuple[str, str]:
    """Read `# key: value`."""
    if not line.startswith("# "):
        msg = f"a header line that does not start with '# ': {line!r}"
        raise FormatError(msg)
    key, separator, value = line[2:].partition(": ")
    if not separator:
        msg = f"a header line without a colon: {line!r}"
        raise FormatError(msg)
    return key, text_of(value)


# ------------------------------------------------------------------------------------- tables of values


def _word(text: str, i: int) -> tuple[str, int]:
    """Read a word of a heading at `i`: a JSON string, or up to the next space."""
    if text.startswith('"', i):
        j = i + 1
        while text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        return json.loads(text[i : j + 1]), j + 1
    j = text.find(" ", i)
    j = len(text) if j < 0 else j
    return text[i:j], j


def heading_of(heading: str) -> tuple[str, str, str, str | None, str | None, str]:
    """Read `values <resolution>/<dataset>[ station=<id>][ parameter=<name>][ (exceptions)]`.

    Gives (kind, resolution, dataset, station or None, parameter or None, the text after the words). A table has its
    station in its heading, or in a `station_id` column where it ranks the readings of several stations.
    """
    kind, i = _word(heading, 0)
    # the resolution and dataset are one word each, joined by a slash, and either may be quoted
    resolution, i = _slashed(heading, i + 1)
    dataset, i = _word(heading, i)
    station = parameter = None
    if heading.startswith(" station=", i):
        station, i = _word(heading, i + len(" station="))
    if heading.startswith(" parameter=", i):
        parameter, i = _word(heading, i + len(" parameter="))
    return kind, resolution, dataset, station, parameter, heading[i:]


def _slashed(text: str, i: int) -> tuple[str, int]:
    """Read a word that ends at a slash (a quoted one ends at its closing quote, then the slash)."""
    if text.startswith('"', i):
        word, j = _word(text, i)
        return word, j + 1
    j = text.index("/", i)
    return text[i:j], j + 1


def stamp(text: str) -> dt.datetime:
    """Read a timestamp of a table: a date (00:00 UTC) or a time in UTC ending in Z."""
    if len(text) == 10:
        return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC)
    if not text.endswith("Z"):
        msg = f"a timestamp without a Z: {text!r}"
        raise FormatError(msg)
    return dt.datetime.fromisoformat(text.removesuffix("Z") + "+00:00")


def _defaults(table: Table, parameters: list[str], attribute: str = "flags") -> dict[str, str | None]:
    """Read the default flags of a table: `flags` is every column's, `flags_by_column` lists those that have some.

    `attribute` is the attribute: `flags` of a table of values, `basis` of an estimate's.
    """
    out: dict[str, str | None] = dict.fromkeys(parameters)
    for key in (attribute, f"{attribute}_by_column"):
        value = table.attribute(key)
        if value is None:
            continue
        for note in (NOTE_ALL, NOTE_DIFFER):
            if value.endswith(note):
                value = value.removesuffix(note)
                break
        else:
            msg = f"{key} without its note: {value!r}"
            raise FormatError(msg)
        if key == attribute:
            out = dict.fromkeys(parameters, value)
            continue
        word = r'(?:"(?:[^"\\]|\\.)*"|[^\s,="]+)'
        if not re.fullmatch(rf"{word}={word}(?:, {word}={word})*", value):
            msg = f"a list of flags that is none: {value!r}"
            raise FormatError(msg)
        for name, flags in re.findall(rf"({word})=({word})", value):
            out[text_of(name)] = text_of(flags)
    return out


def name_of(label: str) -> str:
    """Read the parameter of a column: the text before the first bracket, where the unit begins."""
    return label.partition("(")[0]


def _tables_of_values(parsed: Parsed) -> list[tuple[Table, str, str, str | None, str | None, Table | None]]:
    """Pair each table of values with its words and its table of flags (resolution, dataset, station, parameter)."""
    flags_of = {}
    for table in parsed.tables:
        if table.heading.startswith("flags "):
            _, resolution, dataset, station, only, rest = heading_of(table.heading)
            if rest != " (exceptions)":
                msg = f"the heading of a table of flags: {table.heading!r}"
                raise FormatError(msg)
            flags_of[(resolution, dataset, station, only)] = table
    found = []
    for table in parsed.tables:
        if not table.heading.startswith("values "):
            continue
        _, resolution, dataset, station, only, rest = heading_of(table.heading)
        if rest:
            msg = f"text after the words of {table.heading!r}"
            raise FormatError(msg)
        found.append((table, resolution, dataset, station, only, flags_of.get((resolution, dataset, station, only))))
    return found


def readings_in_order(parsed: Parsed) -> list[tuple[str, str, str, str, dt.datetime]]:
    """List the readings of the tables as the text has them: table by table, row by row, a cell that is not empty."""
    out = []
    for table, resolution, dataset, station, _, _ in _tables_of_values(parsed):
        ranked = table.columns[0] == "station_id"
        for row in table.rows:
            who = row[0] if ranked else station
            moment = stamp(row[1 if ranked else 0] or "")
            for label, cell in zip(table.columns[2 if ranked else 1 :], row[2 if ranked else 1 :], strict=True):
                if cell is not None:
                    out.append((who or "", resolution, dataset, name_of(label), moment))
    return out


def values(parsed: Parsed) -> dict[tuple[str, str, str, str, dt.datetime], tuple[float | None, str | None]]:  # noqa: C901
    """Read the tables of values back into what they stand for: a reading is (value or None, quality flags).

    A cell that is empty is a reading with no value (None); a reading with no row is absent from the result. The
    flags of a reading are the default of its column, or those of the period of the table of flags it is in (of its
    station, in a table that has a `station_id` column).
    """
    out: dict[tuple[str, str, str, str, dt.datetime], tuple[float | None, str | None]] = {}
    for table, resolution, dataset, station, only, flag_table in _tables_of_values(parsed):
        ranked = table.columns[0] == "station_id"
        if (station is None) != ranked:
            msg = f"a station in the heading or a station_id column, and not both or none: {table.heading!r}"
            raise FormatError(msg)
        first = 1 if ranked else 0
        if table.columns[first] != "timestamp":
            msg = "the timestamp is the first column of a table of values, after the station_id"
            raise FormatError(msg)
        names = [name_of(label) for label in table.columns[first + 1 :]]
        if only is not None and names != [only]:
            msg = f"a table of the parameter {only!r} with the columns {names!r}"
            raise FormatError(msg)
        defaults = _defaults(table, names)
        mine: dict[tuple[str, str, dt.datetime], tuple[float | None, str | None]] = {}
        for row in table.rows:
            who = row[0] if ranked else station
            moment = stamp(row[first] or "")
            for name, cell in zip(names, row[first + 1 :], strict=True):
                mine[(who or "", name, moment)] = (None if cell is None else float(cell), defaults[name])
        for row in flag_table.rows if flag_table else []:
            who, label, low_text, high_text, flags = row if ranked else (station, *row)
            applied = names if label == "all" else (label or "").split("|")
            low, high = stamp(low_text or ""), stamp(high_text or "")
            for name in applied:
                for (owner, column, moment), (number, _) in list(mine.items()):
                    if owner == (who or "") and column == name and low <= moment <= high:
                        mine[(owner, column, moment)] = (number, flags)
        out.update(
            {(owner, resolution, dataset, name, moment): reading for (owner, name, moment), reading in mine.items()}
        )
    return out


def truth(frame: Any) -> dict[tuple[str, str, str, str, dt.datetime], tuple[float | None, str | None]]:  # noqa: ANN401
    """Give the readings of a long frame as `values` gives them back."""
    return {
        (r["station_id"], r["resolution"], r["dataset"], r["parameter"], r["timestamp"]): (
            r["value"],
            r.get("quality_flags"),
        )
        for r in frame.to_dicts()
    }


def differences(got: dict, want: dict) -> list[str]:
    """List how what was read differs from the frame: a value, the flags of a reading, a reading that is not there."""
    problems = []
    for key in set(want) | set(got):
        wanted = want.get(key)
        found = got.get(key)
        if wanted is None:
            # a reading the frame has not is an empty cell of a table whose row another parameter has
            if found is not None and found[0] is not None:
                problems.append(f"a value that is not in the frame: {key} {found}")
            continue
        if found is None:
            problems.append(f"a reading that is lost: {key} {wanted}")
        elif (wanted[0] is None) != (found[0] is None) or (
            wanted[0] is not None and found[0] is not None and abs(wanted[0] - found[0]) > 1e-9 * max(1, abs(wanted[0]))
        ):
            problems.append(f"value {key}: {found[0]} != {wanted[0]}")
        elif found[1] != wanted[1]:
            problems.append(f"flags {key}: {found[1]!r} != {wanted[1]!r}")
    return problems


# ------------------------------------------------------------------------------------- the providers answer

#: the default of a network that the table of `credentials` does not list: it needs none, so nothing is missing
CREDENTIALS_DEFAULT = (False, True)


def _column(table: Table, name: str) -> int | None:
    """Find a column of a table by its name, None if it has none: a reader ignores a column it does not know."""
    return table.columns.index(name) if name in table.columns else None


def _records(table: Table | None) -> list[dict[str, str | None]]:
    """Read the rows of a table as records by column name (an empty cell is None); no table is no rows."""
    if table is None:
        return []
    return [dict(zip(table.columns, row, strict=True)) for row in table.rows]


def _find(parsed: Parsed, heading: str) -> Table | None:
    """Find the table with exactly this heading, None where the answer has none (a table without rows is left out)."""
    return next((t for t in parsed.tables if t.heading == heading), None)


def _number(text: str) -> int | float:
    """Read a number as the JSON has it: a whole one is an integer."""
    return int(text) if re.fullmatch(r"-?\d+", text) else float(text)


def _words(text: str | None) -> list[str]:
    """Read a list of words of a closed set (continents, country codes): joined by `|`, an empty cell is none."""
    return text.split("|") if text else []


def _spdx_id_of(record: dict[str, str | None], has_column: bool) -> str | None:  # noqa: FBT001
    """Read the SPDX identifier of a licence: the column where there is one, else the key without its `#2`, or none."""
    if has_column:
        return record["spdx_id"]
    key = record["license"] or ""
    return None if key == record["name"] else re.sub(r"#\d+$", "", key)


def providers(parsed: Parsed) -> dict[str, Any]:
    """Read the answer of `providers` back into the JSON it stands for, but for what the header words more shortly.

    The `metadata` has `api_version`, `schema_version`, `retrieved_at` (to the minute, in the text of the header), the
    producer's `name`, `version` and `doi`, the `counts` and the `warnings` as `(code, text)`. A provider is its row of
    `providers`, its `license` read from the table of `licenses` by key, and its `networks`: the rows of the table of
    `networks` that name it, in order, each with `auth` and `configured` of the table of `credentials` or the default.
    """
    if parsed.tool != "providers":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    producer = re.fullmatch(r"(\S+) (\S+), doi (\S+)", parsed.get("producer") or "")
    if producer is None:
        msg = "the producer line is not '<name> <version>, doi <doi>'"
        raise FormatError(msg)
    counts = {}
    for item in (parsed.get("counts") or "").split():
        key, _, value = item.partition("=")
        counts[key] = int(value)
    license_table = _find(parsed, "licenses")
    has_spdx_column = license_table is not None and "spdx_id" in license_table.columns
    licenses = {
        record["license"]: {
            "spdx_id": _spdx_id_of(record, has_spdx_column),
            "name": record["name"],
            "url": record["url"],
        }
        for record in _records(license_table)
    }
    credential_table = _find(parsed, "credentials")
    has_networks = _find(parsed, "networks") is not None
    if has_networks and credential_table is not None and credential_table.attribute("default") is None:
        msg = "a table `credentials` without its default"
        raise FormatError(msg)
    # no network differs: the header says none needs credentials, with the default's two values
    none_needed = parsed.get("credentials") == "none needed (auth=false, configured=true for every network)"
    if has_networks and credential_table is None and not none_needed:
        msg = "an answer with networks says what credentials they need: a header line or a table `credentials`"
        raise FormatError(msg)
    credentials = {
        (record["provider"], record["network"]): (record["auth"] == "true", record["configured"] == "true")
        for record in _records(credential_table)
    }
    networks: dict[str | None, list[dict[str, Any]]] = {}
    for record in _records(_find(parsed, "networks")):
        extent: dict[str, Any] = {
            "scope": record["scope"],
            "continents": _words(record["continents"]),
            "bbox": [_number(part) for part in (record["bbox"] or "").split(" ")],
        }
        if record.get("country_codes"):
            extent["country_codes"] = _words(record["country_codes"])
        auth, configured = credentials.get((record["provider"], record["network"]), CREDENTIALS_DEFAULT)
        networks.setdefault(record["provider"], []).append(
            {
                "network": record["network"],
                "kind": record["kind"],
                "extent": extent,
                "url": record["url"],
                "copyright": record["copyright"],
                "auth": auth,
                "configured": configured,
                "date_required": record["date_required"] == "true",
                "parameters": int(record["parameters"] or "0"),
            }
        )
    rows = []
    for record in _records(_find(parsed, "providers")):
        key = record["license"]
        rows.append(
            {
                "provider": record["provider"],
                "name_short": record["name_short"],
                "name_local": record["name_local"],
                "name_english": record["name_english"],
                "country": record["country"],
                "country_code": record["country_code"],
                "license": None if key is None else licenses[key],
                "attribution": record["attribution"],
                "networks": networks.get(record["provider"], []),
            }
        )
    return {
        "metadata": {
            "api_version": parsed.get("api_version"),
            "schema_version": parsed.get("schema_version"),
            "retrieved_at": parsed.get("retrieved"),
            "producer": {"name": producer.group(1), "version": producer.group(2), "doi": producer.group(3)},
            "counts": counts,
            "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        },
        "providers": rows,
    }


# ------------------------------------------------------------------------------------ the estimate answers

#: the lines of the grammar that say what a `basis` cell holds, which an answer with readings has once
ESTIMATE_TOOLS = ("interpolate", "summarize")


def _estimate_heading(heading: str) -> tuple[str, str, str, str, str]:
    """Read `values|basis <resolution>/<dataset> point=<id>[ (exceptions)]`: the kind, the words and the rest."""
    kind, i = _word(heading, 0)
    resolution, i = _slashed(heading, i + 1)
    dataset, i = _word(heading, i)
    if not heading.startswith(" point=", i):
        msg = f"the heading of a table of an estimate has no point: {heading!r}"
        raise FormatError(msg)
    point, i = _word(heading, i + len(" point="))
    return kind, resolution, dataset, point, heading[i:]


def basis_of(text: str | None) -> tuple[float | None, list[str]]:
    """Read a `basis` cell, `<distance>@<ids joined by +>`: the distance (empty is None) and the ids.

    An id that is not plain is a JSON string. No text is no distance and no ids.
    """
    if text is None:
        return None, []
    distance, at, rest = text.partition("@")
    if not at:
        msg = f"a basis without its @: {text!r}"
        raise FormatError(msg)
    ids: list[str] = []
    i = 0
    while i < len(rest):
        if rest.startswith('"', i):
            j = i + 1
            while rest[j] != '"':
                j += 2 if rest[j] == "\\" else 1
            ids.append(json.loads(rest[i : j + 1]))
            i = j + 1
        else:
            j = rest.find("+", i)
            j = len(rest) if j < 0 else j
            if j == i:
                msg = f"an empty id in a basis (it is written as a JSON string): {text!r}"
                raise FormatError(msg)
            ids.append(rest[i:j])
            i = j
        if i < len(rest):
            if rest[i] != "+" or i + 1 == len(rest):
                msg = f"ids that are not joined by + in a basis: {text!r}"
                raise FormatError(msg)
            i += 1
    return (float(distance) if distance else None), ids


def _point_of(parsed: Parsed) -> dict[str, float | None]:
    """Read the `point` line: `latitude=<number> longitude=<number>` and `elevation_m=<number>` where there is one."""
    line = parsed.get("point")
    if line is None:
        msg = "an estimate has no point line"
        raise FormatError(msg)
    pairs = dict(item.split("=", 1) for item in line.split(" "))
    if not {"latitude", "longitude"} <= set(pairs):
        msg = f"a point without its latitude and longitude: {line!r}"
        raise FormatError(msg)
    return {
        "latitude": float(pairs["latitude"]),
        "longitude": float(pairs["longitude"]),
        "elevation": float(pairs["elevation_m"]) if "elevation_m" in pairs else None,
    }


def _station_records(parsed: Parsed) -> list[dict[str, Any]]:
    """Read the table `stations` of an estimate back into the stations of the JSON (a column it lacks is None)."""
    table = _find(parsed, "stations")
    return [
        {
            "station_id": record["station_id"],
            "name": record["name"],
            "latitude": None if record["latitude"] is None else float(record["latitude"]),
            "longitude": None if record["longitude"] is None else float(record["longitude"]),
            "elevation": None if record["elevation_m"] is None else float(record["elevation_m"]),
            "region": record["region"],
            "wmo_id": record.get("wmo_id"),
            "wigos_id": record.get("wigos_id"),
            "icao_id": record.get("icao_id"),
            "distance": None if record["distance_km"] is None else float(record["distance_km"]),
            "elevation_difference": (
                None if record.get("elevation_difference_m") is None else float(record["elevation_difference_m"])
            ),
        }
        for record in _records(table)
    ]


def estimate(parsed: Parsed) -> dict[str, Any]:  # noqa: C901
    """Read the answer of `interpolate` or `summarize` back into what it stands for.

    Gives `tool`, the `point` (latitude, longitude, elevation), the `elevation_corrected` parameters, the `stations`
    (a record of the JSON's fields each, with `distance` and `elevation_difference`, listed once) and the `readings`:
    `{(point, resolution, dataset, parameter, timestamp): {"value", "distance", "taken"}}`, where `taken` is the list of
    station ids of an interpolation and the id (or None) of the station a summary took the reading from. A reading is
    its cell, with the `basis` of its column's default or of the period of the table of exceptions it is in.
    """
    if parsed.tool not in ESTIMATE_TOOLS:
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    readings: dict[tuple[str, str, str, str, dt.datetime], dict[str, Any]] = {}
    exceptions = {}
    for table in parsed.tables:
        if table.heading.startswith("basis "):
            _, resolution, dataset, point, rest = _estimate_heading(table.heading)
            if rest != " (exceptions)":
                msg = f"the heading of a table of exceptions: {table.heading!r}"
                raise FormatError(msg)
            exceptions[(resolution, dataset, point)] = table
        elif table.heading.startswith("flags "):
            msg = "an estimate has no quality flags"
            raise FormatError(msg)
    seen = set()
    for table in parsed.tables:
        if not table.heading.startswith("values "):
            continue
        _, resolution, dataset, point, rest = _estimate_heading(table.heading)
        if rest:
            msg = f"text after the words of {table.heading!r}"
            raise FormatError(msg)
        seen.add((resolution, dataset, point))
        if table.columns[0] != "timestamp":
            msg = "the timestamp is the first column of a table of values"
            raise FormatError(msg)
        names = [name_of(label) for label in table.columns[1:]]
        defaults = _defaults(table, names, "basis")
        mine: dict[tuple[str, dt.datetime], tuple[float | None, str | None]] = {}
        for row in table.rows:
            moment = stamp(row[0] or "")
            for name, cell in zip(names, row[1:], strict=True):
                mine[(name, moment)] = (None if cell is None else float(cell), defaults[name])
        for row in exceptions.get((resolution, dataset, point), Table("")).rows:
            label, low_text, high_text, basis = row
            applied = names if label == "all" else (label or "").split("|")
            low, high = stamp(low_text or ""), stamp(high_text or "")
            for name in applied:
                for (column, moment), (number, _) in list(mine.items()):
                    if column == name and low <= moment <= high:
                        mine[(column, moment)] = (number, basis)
        for (name, moment), (number, basis) in mine.items():
            distance, ids = basis_of(basis)
            taken: Any = ids if parsed.tool == "interpolate" else (ids[0] if ids else None)
            readings[(point, resolution, dataset, name, moment)] = {
                "value": number,
                "distance": distance,
                "taken": taken,
            }
    for key in exceptions:
        if key not in seen:
            msg = f"a table of exceptions of no table of values: {key}"
            raise FormatError(msg)
    corrected = parsed.get("elevation_corrected")
    return {
        "tool": parsed.tool,
        "point": _point_of(parsed),
        "elevation_corrected": corrected.split(" ") if corrected else [],
        "stations": _station_records(parsed),
        "readings": readings,
    }


def estimate_differences(got: dict[str, Any], rows: list[dict[str, Any]], tool: str) -> list[str]:
    """List how the readings read from the text differ from the rows of the JSON answer.

    A value, a distance, the stations, a row that is lost, a value that has no row. An empty cell of a row that the JSON
    lacks is no value.
    """
    want: dict[tuple, dict[str, Any]] = {}
    for row in rows:
        key = (
            row["station_id"],
            row["resolution"],
            row["dataset"],
            row["parameter"],
            dt.datetime.fromisoformat(row["timestamp"]),
        )
        if tool == "interpolate":
            want[key] = {
                "value": row["value"],
                "distance": row["distance_mean"],
                "taken": list(row["taken_station_ids"]),
            }
        else:
            want[key] = {"value": row["value"], "distance": row["distance"], "taken": row["taken_station_id"]}
    problems = []
    readings = got["readings"]
    for key in set(want) | set(readings):
        wanted, found = want.get(key), readings.get(key)
        if wanted is None:
            if found is not None and found["value"] is not None:
                problems.append(f"a value that is not in the JSON: {key} {found}")
            continue
        if found is None:
            problems.append(f"a reading that is lost: {key} {wanted}")
            continue
        for column in ("value", "distance"):
            a, b = wanted[column], found[column]
            if (a is None) != (b is None) or (a is not None and abs(a - b) > 1e-9 * max(1, abs(a))):
                problems.append(f"{column} {key}: {b} != {a}")
        if wanted["taken"] != found["taken"]:
            problems.append(f"taken {key}: {found['taken']!r} != {wanted['taken']!r}")
    return problems


# ------------------------------------------------------------------------------------------------------- stations

#: the keys of a station row of the JSON that are text whatever they hold, and so are bare where they read as a number
_TEXT_KEYS = frozenset(
    {"station_id", "name", "region", "wmo_id", "wigos_id", "icao_id", "resolution", "dataset"}
    | {"provider", "network", "matched_by", "match"}
    | {"start_timestamp", "end_timestamp"}
)
_STAMP_KEYS = frozenset({"start_timestamp", "end_timestamp"})
_NUMBER_KEYS = frozenset({"latitude", "longitude", "elevation", "distance"})
#: the keys whose column is named with its unit
_UNITS = {"elevation_m": "elevation", "distance_km": "distance"}


def raw_cells(line: str) -> list[tuple[str | None, bool]]:
    """Split a row at its commas into `(text, quoted)`: an empty cell is None, a quoted one is a JSON string."""
    out: list[tuple[str | None, bool]] = []
    i = 0
    while True:
        if line.startswith('"', i):
            j = i + 1
            while line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            out.append((json.loads(line[i : j + 1]), True))
            i = j + 1
        else:
            j = line.find(",", i)
            j = len(line) if j < 0 else j
            out.append((line[i:j] or None, False))
            i = j
        if i >= len(line):
            return out
        i += 1
        if i == len(line):
            out.append((None, False))
            return out


def _value_of(key: str, text: str | None, *, quoted: bool) -> Any:  # noqa: ANN401
    """Read a cell of the listing as the JSON's field: a number, a UTC time, a text, or (the provider's own) either."""
    if text is None:
        return None
    if key in _NUMBER_KEYS:
        return float(text)
    if key in _STAMP_KEYS:
        return stamp(text)
    if key in _TEXT_KEYS or quoted:
        return text
    if text in ("true", "false"):
        return text == "true"
    try:
        return int(text) if re.fullmatch(r"-?\d+", text) else float(text)
    except ValueError:
        return text


def _parameter_word(text: str, i: int, end: str) -> tuple[str, int]:
    """Read a word of a `parameters` line at `i`: a JSON string, or the text up to the first `end`."""
    if text.startswith('"', i):
        return _word(text, i)
    j = text.index(end, i)
    return text[i:j], j


def _parameter_names(text: str, i: int) -> list[str]:
    """Read the names after `<resolution>/<dataset>: `: bare, or JSON strings, joined by a comma and a space."""
    names: list[str] = []
    while True:
        if text.startswith('"', i):
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            names.append(json.loads(text[i : j + 1]))
            i = j + 1
        else:
            j = text.find(",", i)
            j = len(text) if j < 0 else j
            names.append(text[i:j])
            i = j
        if i >= len(text):
            return names
        if not text.startswith(", ", i):
            msg = f"a name that is not followed by a comma and a space: {text!r}"
            raise FormatError(msg)
        i += 2


def request_parameters(parsed: Parsed) -> list[str]:
    """Read the lines `parameters: <resolution>/<dataset>: <name>, ...` back into the JSON's `request.parameters`.

    Each line is a dataset (a word each for the resolution and the dataset, a JSON string where it holds `/` or `:`) and
    its names; the lines are in the order of the JSON's list, which a name is `<resolution>/<dataset>/<name>` of.
    """
    out: list[str] = []
    for key, text in parsed.header:
        if key != "parameters":
            continue
        resolution, i = _parameter_word(text, 0, "/")
        dataset, i = _parameter_word(text, i + 1, ": ")
        if not text.startswith(": ", i):
            msg = f"no colon after the dataset of {text!r}"
            raise FormatError(msg)
        out += [f"{resolution}/{dataset}/{name}" for name in _parameter_names(text, i + 2)]
    return out


def _listing_records(table: Table) -> list[dict[str, Any]]:
    """Read the rows of a `stations` table into the JSON's fields: the columns and what the table lifted.

    A number is a float, a text is a text, a start and an end are UTC datetimes; of the provider's own columns a cell is
    a number or a bool where it is bare and reads as one, and a text where it is a JSON string. A key the table left
    out (null in every row) is not in the record.
    """
    columns = [_UNITS.get(name, name) for name in table.columns]
    lifted = {_UNITS.get(key, key): raw for key, raw in table.raw_attributes}
    if set(lifted) & set(columns):
        msg = "a column that is also an attribute"
        raise FormatError(msg)
    records: list[dict[str, Any]] = []
    for line in table.raw_rows:
        cells_of = raw_cells(line)
        if len(cells_of) != len(columns):
            msg = f"a row of {len(cells_of)} cells in a table of {len(columns)} columns: {line!r}"
            raise FormatError(msg)
        record = {
            key: _value_of(key, text, quoted=quoted) for key, (text, quoted) in zip(columns, cells_of, strict=True)
        }
        for key, raw in lifted.items():
            record[key] = _value_of(key, text_of(raw), quoted=raw.startswith('"'))
        records.append(record)
    return records


def stations(parsed: Parsed) -> dict[str, Any]:
    """Read the answer of `stations` back into the rows of its JSON.

    Gives `tool`, `selection` (`filter` and `matched`, None where the header has no such line), `parameters` (the JSON's
    `request.parameters`, `request_parameters`) and `stations`: a record for each row of the table with the keys the
    table has, a column that the table lifted into an attribute in every row, and a key it left out (null in every row)
    as None for each of `STATION_KEYS`. The start and the end are UTC datetimes, a number is a float, a text is a text;
    of the provider's own columns a cell is a number or a bool where it is bare and reads as one, and a text where it is
    a JSON string.
    """
    if parsed.tool != "stations":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    tables = [t for t in parsed.tables if t.heading == "stations"]
    if len(tables) > 1:
        msg = "two tables of stations"
        raise FormatError(msg)
    selection = None
    if (line := parsed.get("selection")) is not None:
        words = line.split(" ")
        matched = [w.removeprefix("matched=") for w in words[1:] if w.startswith("matched=")]
        selection = {"filter": words[0], "matched": int(matched[0]) if matched else None}
    records = _listing_records(tables[0]) if tables else []
    for record in records:
        for key in STATION_KEYS:
            record.setdefault(key, None)
    return {
        "tool": "stations",
        "selection": selection,
        "stations": records,
        "parameters": request_parameters(parsed),
        "rows": int(parsed.end.removeprefix("rows=")),
    }


#: the keys of a station row of the JSON that a listing always has (a null where the answer leaves the column out)
STATION_KEYS = (
    "resolution",
    "dataset",
    "station_id",
    "start_timestamp",
    "end_timestamp",
    "latitude",
    "longitude",
    "elevation",
    "name",
    "region",
    "wmo_id",
    "wigos_id",
    "icao_id",
)


def _differs(key: str, want: Any, have: Any) -> bool:  # noqa: ANN401
    """Tell whether a field read from the text is not the JSON's: by type for a text or a bool, by value if a number."""
    if key in _STAMP_KEYS and want is not None:
        want = dt.datetime.fromisoformat(want)
    if isinstance(want, float) and want != want:  # noqa: PLR0124
        want = None
    if isinstance(want, bool | str) or isinstance(have, bool | str):
        return want != have or type(want) is not type(have)
    if isinstance(want, int | float) and isinstance(have, int | float):
        return abs(want - have) > 1e-9 * max(1, abs(want))
    return bool(want != have)


def station_differences(got: dict[str, Any], rows: list[dict[str, Any]]) -> list[str]:
    """List how the stations read from the text differ from the rows of the JSON answer (`[]`: the same).

    A row, a key and a value must come back: a start or an end is compared as the instant it is, a number to a part in a
    billion, a number of the provider's own as the number it is (5 is 5.0) and a text as a text. The text may have
    no key the JSON lacks; a key the JSON has and the text left out is null in every row of the JSON.
    """
    problems: list[str] = []
    found = got["stations"]
    if len(found) != len(rows):
        problems.append(f"{len(found)} rows read, {len(rows)} in the JSON")
    if got["rows"] != len(rows):
        problems.append(f"the end line counts {got['rows']}, the JSON {len(rows)}")
    for i, (record, row) in enumerate(zip(found, rows, strict=False)):
        problems += [
            f"row {i} {key}: {record.get(key)!r} != {row.get(key)!r}"
            for key in sorted(set(record) | set(row))
            if _differs(key, row.get(key), record.get(key))
        ]
    return problems


# ------------------------------------------------------------------------------------------------------ coverage

_COVERAGE_REQUIRED = ("name", "name_original", "unit_type", "unit", "description", "aggregation", "timestamp_position")
#: the keys a parameter of the JSON has only where it has something to say: an empty cell is no key
_COVERAGE_OPTIONAL = ("unit_source", "lead_times")


def _extent_of(text: str) -> dict[str, Any]:
    """Read `scope=<s> continents=<a|b> [country_codes=<DE|AT>] bbox=<w,s,e,n>` back into the JSON's extent."""
    words = dict(word.split("=", 1) for word in text.split(" "))
    out: dict[str, Any] = {"scope": words["scope"], "continents": words["continents"].split("|")}
    if "country_codes" in words:
        out["country_codes"] = words["country_codes"].split("|")
    out["bbox"] = [_number(part) for part in words["bbox"].split(",")]
    return out


def coverage(parsed: Parsed) -> dict[str, Any]:  # noqa: C901
    """Read the answer of `coverage` back into the JSON of `/api/coverage`, and what the header says besides.

    Gives `network`, `counts` (the three numbers of its line), `note` (the text of the `answer-truncated` warning, None
    where the warnings are none), `rows` (the end line), `names` (the line that says how a name is written), and
    `coverage`: resolutions in order, each with its `description` (null, or the header's `resolution` line) and
    its datasets in order, each with its `description` (the attribute `about`, else null), its `extent` (the table's own
    attribute, else the header's) and its `parameters`: the keys of the JSON for each row, where a column of the table
    or an attribute of it that is the column's value in every row has them, and `unit_source` and `lead_times` only
    where a row has a cell (an empty cell is no key; a column that is left out is null in every row).
    """
    if parsed.tool != "coverage":
        msg = f"not an answer of coverage: {parsed.tool!r}"
        raise FormatError(msg)
    counts = dict(word.split("=", 1) for word in (parsed.get("counts") or "").split(" ") if word)
    shared = parsed.get("extent")
    notes = [text for key, text in parsed.header if key == "warning answer-truncated"]
    if len(notes) > 1 or (notes and parsed.get("warnings") is not None):
        msg = "a cut is told once, and not beside `warnings: none`"
        raise FormatError(msg)
    if not notes and parsed.get("warnings") != "none":
        msg = "no warnings line"
        raise FormatError(msg)
    described: dict[str, str] = {}
    for key, text in parsed.header:
        if key == "resolution":
            # `<resolution>: <text>`, the resolution a JSON string where it holds a space or a quote
            resolution, i = _parameter_word(text, 0, ": ")
            described[resolution] = text[i + 2 :]
    out: dict[str, Any] = {}
    for table in parsed.tables:
        kind, resolution, dataset, *_ = heading_of(table.heading)
        if kind != "dataset":
            msg = f"a table that is no dataset: {table.heading!r}"
            raise FormatError(msg)
        body = out.setdefault(resolution, {"description": described.get(resolution), "datasets": {}})
        if dataset in body["datasets"]:
            msg = f"a dataset twice: {table.heading!r}"
            raise FormatError(msg)
        attributes = dict(table.attributes)
        extent_text = attributes.get("extent", shared)
        if extent_text is None:
            msg = f"a dataset without an extent: {table.heading!r}"
            raise FormatError(msg)
        parameters = []
        for row in _records(table):
            record: dict[str, Any] = {}
            for key in (*_COVERAGE_REQUIRED, *_COVERAGE_OPTIONAL):
                text = row[key] if key in row else attributes.get(key)
                if key in _COVERAGE_OPTIONAL and text is None:
                    continue
                record[key] = _words(text) if key == "lead_times" else text
            parameters.append(record)
        body["datasets"][dataset] = {
            "description": attributes.get("about"),
            "parameters": parameters,
            "extent": _extent_of(extent_text),
        }
    return {
        "network": parsed.get("network"),
        "counts": {key: int(value) for key, value in counts.items()},
        "names": parsed.get("names"),
        "note": notes[0] if notes else None,
        "rows": int(parsed.end.removeprefix("rows=")),
        "coverage": out,
    }


# ---------------------------------------------------------------------------------------------------- statistics

#: the keys of a group of the JSON that are whole numbers, and the one that is a bool; a key ending in `_at` is a date
#: (a text), every other key is an aggregate, a number or null
_STATISTICS_INTEGERS = frozenset(
    {"rank", "year", "month", "day", "hour", "count", "searched", "expected", "missing_run", "longest_run"}
)
_STATISTICS_OPTION_INTEGERS = frozenset({"first", "year_start", "max_missing", "max_rows", "max_missing_run"})
_STATISTICS_OPTION_LISTS = frozenset({"aggregate", "by"})
_STATISTICS_OPTION_KEYS = (
    "aggregate",
    "filter",
    "by",
    "per",
    "having",
    "sort",
    "first",
    "year_start",
    "max_missing",
    "max_rows",
    "max_missing_run",
    "window",
    "timezone",
    "reference",
    "normals",
    "trend",
    "plausibility",
    "value_limits",
)
_STATISTICS_TOTAL_KEYS = (
    "stations_read",
    "stations_with_values",
    "series",
    "searched",
    "expected",
    "gaps",
    "groups",
    "groups_not_listed",
    "groups_incomplete",
    "groups_matched",
    "groups_returned",
)


def _group_value(key: str, text: str | None) -> Any:  # noqa: ANN401
    """Read a cell of a table of groups as the JSON's field: an integer, a bool, a date as text, or a number."""
    if text is None:
        return None
    if key == "complete":
        return {"true": True, "false": False}[text]
    if key.endswith("_at"):
        return text
    if key in _STATISTICS_INTEGERS:
        return int(text)
    return _number(text)


def _statistics_words(line: str) -> dict[str, str]:
    """Read `key=value key=value` (the options, the totals): words are told apart by a space."""
    return dict(word.partition("=")[::2] for word in line.split(" ") if word)


def _parameter_triple(text: str) -> tuple[str, str, str]:
    """Read `<resolution>/<dataset>/<name>` of a cell or a heading: the first two words may be JSON strings."""
    resolution, i = _slashed(text, 0)
    dataset, i = _slashed(text, i)
    return resolution, dataset, _word(text, i)[0] if text.startswith('"', i) else text[i:]


def _units_of_series(text: str | None) -> dict[str, str]:
    """Read `sum=degree_celsius_day; mean=degree_kelvin` into the JSON's `units` (or `unit_symbols`)."""
    units: dict[str, str] = {}
    i = 0
    while text and i < len(text):
        name, _, _rest = text[i:].partition("=")
        i += len(name) + 1
        if text.startswith('"', i):
            unit, i = _word(text, i)
        else:
            j = text.find("; ", i)
            j = len(text) if j < 0 else j
            unit, i = text[i:j], j
        units[name] = unit
        if i < len(text):
            if not text.startswith("; ", i):
                msg = f"a unit that is not followed by a semicolon and a space: {text!r}"
                raise FormatError(msg)
            i += 2
    return units


def statistics(parsed: Parsed) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Read the answer of `statistics` back into what its JSON holds.

    Gives `selection` (`filter` and `count`), `parameters` (the JSON's `request.parameters`), `search` (`options`,
    `window` as the two texts of the header, `totals`: a key the line leaves out is None), `warnings`, `rows` (the end
    line) and `series`: the JSON's list, in the order of the table `series`, each with its `unit`, `units`, the span and
    counts searched, its `over_groups` and its `groups` (the rows of the tables `groups ...` that have its station and
    parameter, in the order of the table, a column that the table lifted into an attribute put back, a key it has no
    column for left out). A series of the answer that has no row of a table has none of that table's.
    """
    if parsed.tool != "statistics":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    selection = None
    if (line := parsed.get("selection")) is not None:
        words = line.split(" ")
        selection = {"filter": words[0], "count": int(_statistics_words(" ".join(words[1:]))["count"])}
    options: dict[str, Any] = dict.fromkeys(_STATISTICS_OPTION_KEYS)
    options["by"] = []
    options["normals"] = False
    options["trend"] = False
    options["plausibility"] = {check: default_mode(check) for check in CHECKS}
    for key, text in _statistics_words(parsed.get("search") or "").items():
        if key == "plausibility":
            options[key].update(word.split(":") for word in text.split(","))
        elif key in _STATISTICS_OPTION_LISTS:
            options[key] = text.split(",")
        elif key in ("normals", "trend"):
            options[key] = text == "true"
        elif key in _STATISTICS_OPTION_INTEGERS:
            options[key] = int(text)
        else:
            options[key] = text
    if (line := parsed.get("search_value_limits")) is not None:
        options["value_limits"] = json.loads(line)
    totals = dict.fromkeys(_STATISTICS_TOTAL_KEYS)
    totals.update({key: int(text) for key, text in _statistics_words(parsed.get("search_totals") or "").items()})
    window = parsed.get("search_window") or parsed.get("window") or "../.."
    start, _, end = window.partition("/")
    series: list[dict[str, Any]] = []
    index: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    tables = [t for t in parsed.tables if t.heading == "series"]
    if len(tables) > 1:
        msg = "two tables of series"
        raise FormatError(msg)
    for table in tables:
        lifted = dict(table.attributes)
        for row in _records(table):
            record = {**lifted, **{key: value for key, value in row.items() if value is not None}}
            resolution, dataset, name = _parameter_triple(record["parameter"])
            entry = {
                "station_id": record["station_id"],
                "name": record.get("name"),
                "resolution": resolution,
                "dataset": dataset,
                "parameter": name,
                "unit": record["unit"],
                "unit_symbol": record["unit_symbol"],
            }
            if record.get("units"):
                entry["units"] = _units_of_series(record["units"])
                entry["unit_symbols"] = _units_of_series(record["unit_symbols"])
            entry.update(
                {
                    "first_timestamp": record.get("first"),
                    "last_timestamp": record.get("last"),
                    "searched": int(record["searched"]),
                    "expected": int(record["expected"]) if record.get("expected") is not None else None,
                    "gaps": int(record["gaps"]) if record.get("gaps") is not None else None,
                    "over_groups": {},
                    **({"trends": []} if options["trend"] else {}),
                    "groups": [],
                }
            )
            if record.get("years_needed") is not None:
                first_year, last_year = (int(year) for year in options["reference"].split("/"))
                entry["reference"] = {
                    "start_year": first_year,
                    "end_year": last_year,
                    "years_expected": last_year - first_year + 1,
                    "years_needed": int(record["years_needed"]),
                    "years_used_min": int(record["years_used_min"]),
                    "years_used_max": int(record["years_used_max"]),
                    "complete": record["reference_complete"] == "true",
                }
            series.append(entry)
            if (key := (entry["station_id"], resolution, dataset, name)) in index:
                msg = f"a series twice: {key}"
                raise FormatError(msg)
            index[key] = entry
    over = [t for t in parsed.tables if t.heading == "over_groups"]
    for table in over:
        lifted = dict(table.attributes)
        for row in _records(table):
            record = {**lifted, **{key: value for key, value in row.items() if value is not None}}
            resolution, dataset, name = _parameter_triple(record["parameter"])
            index[(record["station_id"], resolution, dataset, name)]["over_groups"][record["aggregate"]] = {
                key: _number(record[key]) if record.get(key) is not None else None
                for key in ("groups", "usable", "min", "max", "mean")
            }
    for table in [t for t in parsed.tables if t.heading == "trends"]:
        lifted = dict(table.attributes)
        for row in _records(table):
            record = {**lifted, **{key: value for key, value in row.items() if value is not None}}
            resolution, dataset, name = _parameter_triple(record["parameter"])
            low, high = record.get("ci95_low"), record.get("ci95_high")
            trend: dict[str, Any] = {"aggregate": record["aggregate"]}
            if record.get("month") is not None:
                trend["month"] = int(record["month"])
            trend.update({key: record.get(key) for key in ("unit", "unit_symbol")})
            for key in ("slope_per_decade", "ci95", "p_value", "n", "first_year", "last_year", "missing_years", "lag1"):
                if key == "ci95":
                    trend[key] = None if low is None else [_number(low), _number(str(high))]
                else:
                    text = record.get(key)
                    trend[key] = None if text is None else _number(text)
            index[(record["station_id"], resolution, dataset, name)]["trends"].append(trend)
    for table in parsed.tables:
        if not table.heading.startswith("groups "):
            continue
        resolution, dataset, name = _parameter_triple(table.heading.removeprefix("groups "))
        lifted = dict(table.attributes)
        for row in table.rows:
            record: dict[str, str | None] = dict(lifted)
            record.update(zip(table.columns, row, strict=True))
            station = record["station_id"]
            group = {
                name_of(column): _group_value(name_of(column), text)
                for column, text in record.items()
                if column != "station_id"
            }
            index[(str(station), resolution, dataset, name)]["groups"].append(group)
    return {
        "tool": "statistics",
        "selection": selection,
        "parameters": request_parameters(parsed),
        "search": {"options": options, "window": {"start": start, "end": end}, "totals": totals},
        "warnings": parsed.warnings(),
        "rows": int(parsed.end.removeprefix("rows=")),
        "series": series,
    }


# ---------------------------------------------------------------------------------------------------- station ids

#: the keys of a row of the JSON of `station_ids`: a column that the table left out is null in every row of the JSON
STATION_ID_KEYS = (
    "provider",
    "network",
    "resolution",
    "dataset",
    "station_id",
    "name",
    "latitude",
    "longitude",
    "elevation",
    "wmo_id",
    "wigos_id",
    "icao_id",
    "matched_by",
    "match",
)
_ID_COLUMNS = ("wmo_id", "wigos_id", "icao_id")


def _id_list_items(text: str, i: int) -> tuple[list[str], int]:
    """Read the ids of `key=a,b` from `i`: bare words or JSON strings joined by a comma, up to a space or the end."""
    items: list[str] = []
    while True:
        if text.startswith('"', i):
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            items.append(json.loads(text[i : j + 1]))
            i = j + 1
        else:
            j = i
            while j < len(text) and text[j] not in ", ":
                j += 1
            items.append(text[i:j])
            i = j
        if i < len(text) and text[i] == ",":
            i += 1
            continue
        return items, i


def id_words(text: str) -> dict[str, list[str]]:
    """Read a line of `key=a,b key=c` (the `request` and `also_searched` lines of `station_ids`) into lists by key."""
    out: dict[str, list[str]] = {}
    i = 0
    while i < len(text):
        j = text.index("=", i)
        key = text[i:j]
        if key in out:
            msg = f"a key twice in {text!r}"
            raise FormatError(msg)
        out[key], i = _id_list_items(text, j + 1)
        if i < len(text):
            if text[i] != " ":
                msg = f"a word that is not followed by a space: {text!r}"
                raise FormatError(msg)
            i += 1
    return out


def _counts_of(text: str | None) -> dict[str, int]:
    """Read `a=1 b=2` into integers."""
    return {key: int(value) for key, _, value in (word.partition("=") for word in (text or "").split(" ") if word)}


_WARNING_EXTRA = re.compile(
    r"^(?P<message>.*) \[(?:parameter (?P<parameter>[^;\]]*))?(?:; )?(?:stations (?P<stations>[^\]]*))?\]$", re.DOTALL
)


def warning_parts(text: str) -> tuple[str, str | None, list[str]]:
    """Split the text of a warning line into its message, the `parameter` it names and the `stations` it names.

    A warning that names a parameter or stations the message does not say has them after it, in brackets:
    `message [parameter p; stations a,b]`. A text without that tail is the message alone.
    """
    found = _WARNING_EXTRA.match(text)
    if found is None or not (found["parameter"] or found["stations"]):
        return text, None, []
    return found["message"], found["parameter"], found["stations"].split(",") if found["stations"] else []


def station_ids(parsed: Parsed) -> dict[str, Any]:  # noqa: C901
    """Read the answer of `station_ids` back into the JSON it stands for, but for what the header words more shortly.

    Gives `request` (the three id lists, `provider` and `network` as the text or None, as the JSON's `request`) and its
    `also_searched`, `counts`, the `processing` note, `retrieved` (to the minute), `api_version`, `schema_version`,
    the `producer`, the `warnings` as
    `(code, text)`, the `stations` (each of `STATION_ID_KEYS`, a key the table left out null), the `providers` (each
    with its `license` read from the table of licences by key) and `searched` (the table's own columns and the lifted
    attributes; a column that is left out is null), and `rows`, the end line.
    """
    if parsed.tool != "station_ids":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    words = id_words(parsed.get("request") or "")
    request: dict[str, Any] = {key: words.pop(key, []) for key in _ID_COLUMNS}
    for key in ("provider", "network"):
        (request[key],) = words.pop(key, [None])
    if words:
        msg = f"a word of the request that is no id or filter: {sorted(words)}"
        raise FormatError(msg)
    also = id_words(parsed.get("also_searched") or "")
    producer = re.fullmatch(r"(\S+) (\S+), doi (\S+)", parsed.get("producer") or "")
    if producer is None:
        msg = "the producer line is not '<name> <version>, doi <doi>'"
        raise FormatError(msg)
    tables = [t for t in parsed.tables if t.heading == "stations"]
    if len(tables) > 1:
        msg = "two tables of stations"
        raise FormatError(msg)
    stations_found = _listing_records(tables[0]) if tables else []
    for record in stations_found:
        for key in STATION_ID_KEYS:
            record.setdefault(key, None)
        extra = set(record) - set(STATION_ID_KEYS)
        if extra:
            msg = f"a column of a station that the JSON does not have: {sorted(extra)}"
            raise FormatError(msg)
    license_table = _find(parsed, "licenses")
    has_spdx_column = license_table is not None and "spdx_id" in license_table.columns
    licenses = {
        record["license"]: {
            "spdx_id": _spdx_id_of(record, has_spdx_column),
            "name": record["name"],
            "url": record["url"],
        }
        for record in _records(license_table)
    }
    providers_found = []
    for record in _records(_find(parsed, "providers")):
        key = record["license"]
        providers_found.append(
            {
                "provider": record["provider"],
                "name_local": record["name_local"],
                "name_english": record["name_english"],
                "country": record["country"],
                "copyright": record["copyright"],
                "url": record["url"],
                "license": None if key is None else licenses[key],
                "attribution": record["attribution"],
            }
        )
    searched: list[dict[str, Any]] = []
    searched_table = _find(parsed, "searched")
    if searched_table is not None:
        lifted = {key: text_of(raw) for key, raw in searched_table.raw_attributes}
        if set(lifted) & set(searched_table.columns):
            msg = "a column of `searched` that is also an attribute"
            raise FormatError(msg)
        for record in _records(searched_table):
            row = {**dict.fromkeys(("resolution", "dataset", "status", "stations_with_ids", "message"))}
            row.update(lifted)
            row.update(record)
            searched.append(
                {
                    "provider": row["provider"],
                    "network": row["network"],
                    "resolution": row["resolution"],
                    "dataset": row["dataset"],
                    "ids": _words(record.get("ids") if "ids" in record else lifted.get("ids")),
                    "status": row["status"],
                    "stations_with_ids": None if row["stations_with_ids"] is None else int(row["stations_with_ids"]),
                    "message": row["message"],
                }
            )
    return {
        "request": request,
        "also_searched": {key: also.get(key, []) for key in ("wmo_id", "wigos_id")},
        "counts": _counts_of(parsed.get("counts")),
        "processing": parsed.get("processing"),
        "retrieved": parsed.get("retrieved"),
        "api_version": parsed.get("api_version"),
        "schema_version": parsed.get("schema_version"),
        "producer": {"name": producer.group(1), "version": producer.group(2), "doi": producer.group(3)},
        "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        "stations": stations_found,
        "providers": providers_found,
        "searched": searched,
        "rows": int(parsed.end.removeprefix("rows=")),
    }


# ------------------------------------------------------------------------------------------------- storm cells

#: the columns of the table `cells` by what they hold, from `docs/usage/compact.md` (a column that is not here is
#: a float): a text is a text whatever it looks like, so `1` is the cell `"1"`
_CELL_TEXTS = frozenset({"cell_id", "code", "predecessor_code", "severity_label"})
_CELL_BOOLS = frozenset({"split_event", "merge_event"})
_CELL_INTS = frozenset({"number_detections", "severity", "hail_flag", "heavy_rain_flag", "gust_flag"})
_CELL_TIMES = frozenset({"reference_time", "first_detection"})
#: every key a cell of the JSON has but `geometry` and `track`, which the other tables and columns give back
CELL_KEYS = (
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
TRACK_KEYS = (
    "time",
    "latitude",
    "longitude",
    "uncertainty_major_km",
    "uncertainty_minor_km",
    "uncertainty_angle_degrees",
)


def _cell_value(key: str, text: str | None) -> Any:  # noqa: ANN401
    """Read one cell of the table `cells` or `track` by the column it is in."""
    if text is None:
        return None
    if key in _CELL_TEXTS:
        return text
    if key in _CELL_BOOLS:
        if text not in ("true", "false"):
            msg = f"a flag that is neither true nor false: {text!r}"
            raise FormatError(msg)
        return text == "true"
    if key in _CELL_INTS:
        return int(text)
    if key in _CELL_TIMES or key == "time":
        return stamp(text)
    return float(text)


def _outline_of(text: str | None) -> dict[str, Any] | None:
    """Read `lat lon;lat lon|lat lon;...` into the GeoJSON of the JSON: one ring a `Polygon`, more a `MultiPolygon`."""
    if text is None:
        return None
    rings = [
        [[float(lon), float(lat)] for lat, lon in (pair.split(" ") for pair in ring.split(";"))]
        for ring in text.split("|")
    ]
    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": rings}
    return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


def storm_cells(parsed: Parsed) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Read the answer of `storm_cells` back into the JSON it stands for, but for what the header words more shortly.

    Gives `reference_time` (a datetime or None), `geometry` (`outline`, `centroid` or None), `api_version`,
    `schema_version`, the header's `provider`, `license`, `attribution`, `source`, `processing`, `retrieved` and
    `producer` as the text of the lines, the `warnings` as `(code, text)`, the `cells` (every key of `CELL_KEYS`, the
    `geometry` as GeoJSON and the `track` as a list of positions, the times as datetimes) and `rows`, the end line.
    """
    if parsed.tool != "storm_cells":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    scan_text = parsed.get("reference_time")
    scan = None if scan_text is None else stamp(scan_text)
    geometry = parsed.get("geometry")
    if geometry not in (None, "outline", "centroid"):
        msg = f"a geometry that is neither outline nor centroid: {geometry!r}"
        raise FormatError(msg)
    cells_tables = [t for t in parsed.tables if t.heading == "cells"]
    track_tables = [t for t in parsed.tables if t.heading == "track"]
    if len(cells_tables) > 1 or len(track_tables) > 1:
        msg = "two tables of cells or of tracks"
        raise FormatError(msg)
    cells: list[dict[str, Any]] = []
    if cells_tables:
        table = cells_tables[0]
        lifted = {key: text_of(raw) for key, raw in table.raw_attributes}
        unknown = set(lifted) - _CELL_BOOLS
        if unknown or set(lifted) & set(table.columns):
            msg = f"an attribute of the cells that is none of the flags, or is also a column: {sorted(lifted)}"
            raise FormatError(msg)
        extra = set(table.columns) - set(CELL_KEYS) - {"outline_lat_lon"}
        if extra:
            msg = f"a column of the cells that the JSON does not have: {sorted(extra)}"
            raise FormatError(msg)
        for row in table.rows:
            record = dict(zip(table.columns, row, strict=True))
            cell: dict[str, Any] = {key: _cell_value(key, record.get(key, lifted.get(key))) for key in CELL_KEYS}
            if "reference_time" not in table.columns:
                cell["reference_time"] = scan
            if geometry == "outline":
                cell["geometry"] = _outline_of(record.get("outline_lat_lon"))
            elif geometry == "centroid":
                point = (cell["centroid_longitude"], cell["centroid_latitude"])
                cell["geometry"] = None if None in point else {"type": "Point", "coordinates": list(point)}
            else:
                cell["geometry"] = None
            cell["track"] = []
            cells.append(cell)
    if track_tables:
        table = track_tables[0]
        wanted = ["cell_id", *(["reference_time"] if "reference_time" in table.columns else []), *TRACK_KEYS]
        if table.columns != wanted:
            msg = f"the columns of the track are {table.columns}, not {wanted}"
            raise FormatError(msg)
        tracks: dict[tuple[str | None, Any], list[dict[str, Any]]] = {}
        for row in table.rows:
            record = dict(zip(table.columns, row, strict=True))
            when = _cell_value("reference_time", record["reference_time"]) if "reference_time" in record else scan
            tracks.setdefault((record["cell_id"], when), []).append(
                {key: _cell_value(key, record[key]) for key in TRACK_KEYS}
            )
        for cell in cells:
            cell["track"] = tracks.pop((cell["cell_id"], cell["reference_time"]), [])
        if tracks:
            msg = f"positions of cells that are not in the table of cells: {sorted(tracks)}"
            raise FormatError(msg)
    return {
        "reference_time": scan,
        "geometry": geometry,
        "api_version": parsed.get("api_version"),
        "schema_version": parsed.get("schema_version"),
        "provider": parsed.get("provider"),
        "license": parsed.get("license"),
        "attribution": parsed.get("attribution"),
        "source": parsed.get("source"),
        "processing": parsed.get("processing"),
        "time": parsed.get("time"),
        "retrieved": parsed.get("retrieved"),
        "producer": parsed.get("producer"),
        "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        "cells": cells,
        "rows": int(parsed.end.removeprefix("rows=")),
    }


# ------------------------------------------------------------------------------------------------------- history

#: the sections of a history of the JSON and the keys of a record of each, in the JSON's order, and what its cells are
_HISTORY_RECORDS: dict[str, tuple[str, ...]] = {
    "name.station": ("station_id", "station_name", "valid_from", "valid_to"),
    "name.operator": ("station_id", "operator_name", "valid_from", "valid_to"),
    "parameter": (
        "station_id",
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
    "device": (
        "device_type",
        "station_id",
        "station_name",
        "longitude",
        "latitude",
        "station_elevation",
        "device_height",
        "valid_from",
        "valid_to",
        "method",
    ),
    "geography": (
        "station_id",
        "station_elevation",
        "latitude",
        "longitude",
        "valid_from",
        "valid_to",
        "station_name",
    ),
    "missing_data.summary": (
        "station_id",
        "station_name",
        "parameter",
        "valid_from",
        "valid_to",
        "missing_count",
        "description",
    ),
    "missing_data.periods": (
        "station_id",
        "station_name",
        "parameter",
        "valid_from",
        "valid_to",
        "missing_count",
        "description",
    ),
}
_HISTORY_NUMBERS = frozenset({"longitude", "latitude", "station_elevation", "device_height"})
_HISTORY_STAMPS = frozenset({"valid_from", "valid_to"})
_HISTORY_IDENTITY = ("station_id", "resolution", "dataset")


def _history_value(key: str, text: str | None) -> Any:  # noqa: ANN401
    """Read a cell of a record of a history as the JSON's field: a number, a time as the library writes it, a text."""
    if text is None:
        return None
    if key in _HISTORY_STAMPS:
        return stamp(text).isoformat(timespec="microseconds")
    if key == "missing_count":
        return int(text)
    if key in _HISTORY_NUMBERS:
        return float(text)
    return text


def history(parsed: Parsed) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Read the answer of `history` back into what its JSON holds.

    Gives `selection` (`filter` and `count`), `parameters` (the JSON's `request.parameters`), `stations` (the rows of
    the JSON's `stations`, [] where the answer has none), `warnings`, `rows` (the end line) and `histories`: the JSON's
    list, in the order of the table `histories`, each with its identity (`station_id`, and `resolution` and `dataset`,
    None where the table has no such column) and, for each section some table `history <section>` names, its records:
    the rows of the table that are that history's (a table of an answer of one history has no identity column, and
    every row is that history's), a column a table lifted into an attribute put back, a column it left out null, and the
    `station_id` of a record the history's, but for a table that has a `record_station_id` with a cell.
    """
    if parsed.tool != "history":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    selection = None
    if (line := parsed.get("selection")) is not None:
        words = line.split(" ")
        selection = {"filter": words[0], "count": int(words[1].removeprefix("count="))}
    identities = [t for t in parsed.tables if t.heading == "histories"]
    if len(identities) > 1:
        msg = "two tables of histories"
        raise FormatError(msg)
    histories: list[dict[str, Any]] = []
    if identities:
        histories.extend({key: row.get(key) for key in _HISTORY_IDENTITY} for row in _records(identities[0]))
    by_identity = {tuple(h[key] for key in _HISTORY_IDENTITY): h for h in histories}
    if len(by_identity) != len(histories):
        msg = "a history twice"
        raise FormatError(msg)
    for table in parsed.tables:
        if not table.heading.startswith("history "):
            continue
        path = table.heading.removeprefix("history ")
        keys = _HISTORY_RECORDS[path]
        lifted = dict(table.attributes)
        for row in _records(table):
            cells_of = {**lifted, **{key: value for key, value in row.items() if value is not None}}
            if "station_id" in cells_of:
                identity = tuple(cells_of.get(key) for key in _HISTORY_IDENTITY)
            elif len(histories) == 1:
                identity = tuple(histories[0][key] for key in _HISTORY_IDENTITY)
            else:
                msg = f"a row of {table.heading!r} that belongs to no one history"
                raise FormatError(msg)
            history_ = by_identity[identity]
            record = {key: _history_value(key, cells_of.get(key)) for key in keys}
            record["station_id"] = cells_of.get("record_station_id", history_["station_id"])
            head, _, tail = path.partition(".")
            if tail:
                history_.setdefault(head, {}).setdefault(tail, []).append(record)
            else:
                history_.setdefault(head, []).append(record)
    for table in parsed.tables:
        # a table says the section is there for every history, and one it has no row of has no records in it
        if not table.heading.startswith("history "):
            continue
        path = table.heading.removeprefix("history ")
        head, _, tail = path.partition(".")
        for history_ in histories:
            if tail:
                history_.setdefault(head, {}).setdefault(tail, [])
            else:
                history_.setdefault(head, [])
    for history_ in histories:
        # a section of two lists has both where it has one
        for head in ("name", "missing_data"):
            if head in history_:
                for tail in {"name": ("station", "operator"), "missing_data": ("summary", "periods")}[head]:
                    history_[head].setdefault(tail, [])
    stations_ = (
        stations(replace(parsed, tool="stations"))["stations"]
        if any(t.heading == "stations" for t in parsed.tables)
        else []
    )
    return {
        "tool": "history",
        "selection": selection,
        "parameters": request_parameters(parsed),
        "stations": stations_,
        "warnings": parsed.warnings(),
        "rows": int(parsed.end.removeprefix("rows=")),
        "histories": histories,
    }


# --------------------------------------------------------------------------------------------------------- kostra

_KOSTRA_VALUE_KEYS = ("duration_minutes", "return_period_years", "depth_mm", "intensity_l_s_ha", "uncertainty_percent")
_KOSTRA_CORNERS = ("nw", "ne", "se", "sw")


def keyed_words(text: str) -> dict[str, str]:
    """Read a line of `key=word key=word` (`request` and `cell` of `kostra`): a word is bare or a JSON string."""
    out: dict[str, str] = {}
    i = 0
    while i < len(text):
        j = text.index("=", i)
        key = text[i:j]
        if key in out:
            msg = f"a key twice in {text!r}"
            raise FormatError(msg)
        out[key], i = _word(text, j + 1)
        if i < len(text):
            if text[i] != " ":
                msg = f"a word that is not followed by a space: {text!r}"
                raise FormatError(msg)
            i += 1
    return out


def _corners(text: str) -> list[list[float]]:
    """Read `nw=lat,lon ne=lat,lon se=lat,lon sw=lat,lon (latitude,longitude)` into `[[lat, lon], ...]`."""
    suffix = " (latitude,longitude)"
    if not text.endswith(suffix):
        msg = f"the corners do not say their order: {text!r}"
        raise FormatError(msg)
    words = keyed_words(text.removesuffix(suffix))
    if tuple(words) != _KOSTRA_CORNERS:
        msg = f"the corners are not {_KOSTRA_CORNERS}: {sorted(words)}"
        raise FormatError(msg)
    return [[float(part) for part in words[name].split(",")] for name in _KOSTRA_CORNERS]


def kostra(parsed: Parsed) -> dict[str, Any]:
    """Read the answer of `kostra` back into the JSON it stands for, but for what the header words more shortly.

    Gives `request` (the `version` and `edition` of the JSON's `metadata.request`), `cell` (the JSON's, `index_rc` a
    text, with the `corners` as `[latitude, longitude]`), the terms as the header words them (`provider`, `license`
    as the text `<identifier> <url>`, `attribution`, `copyright`, `source`), `counts`, `processing`, `retrieved` (to
    the minute, with the date of the source where there is one), the `producer`, `api_version`, `schema_version`, the
    `warnings` as `(code, text)`, the `values` (each of the five keys of the JSON, a column that is left out null) and
    `rows`, the end line.
    """
    if parsed.tool != "kostra":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    if parsed.get("time") is not None:
        msg = "a time line in an answer that has no time column"
        raise FormatError(msg)
    request = keyed_words(parsed.get("request") or "")
    if set(request) != {"version", "edition"}:
        msg = f"the request line holds {sorted(request)}"
        raise FormatError(msg)
    cell_words = keyed_words(parsed.get("cell") or "")
    if set(cell_words) != {"index_rc", "row", "column", "latitude", "longitude"}:
        msg = f"the cell line holds {sorted(cell_words)}"
        raise FormatError(msg)
    cell = {
        "index_rc": cell_words["index_rc"],
        "row": int(cell_words["row"]),
        "column": int(cell_words["column"]),
        "latitude": float(cell_words["latitude"]),
        "longitude": float(cell_words["longitude"]),
        "corners": _corners(parsed.get("corners") or ""),
    }
    producer = re.fullmatch(r"(\S+) (\S+), doi (\S+)", parsed.get("producer") or "")
    if producer is None:
        msg = "the producer line is not '<name> <version>, doi <doi>'"
        raise FormatError(msg)
    tables = [t for t in parsed.tables if t.heading == "values"]
    if len(tables) != len(parsed.tables) or len(tables) > 1:
        msg = f"the tables are {[t.heading for t in parsed.tables]}, not one `values`"
        raise FormatError(msg)
    values: list[dict[str, Any]] = []
    if tables:
        unknown = set(tables[0].columns) - set(_KOSTRA_VALUE_KEYS)
        if unknown:
            msg = f"a column that the JSON does not have: {sorted(unknown)}"
            raise FormatError(msg)
        if tables[0].attributes:
            msg = "an attribute of the table: nothing is lifted"
            raise FormatError(msg)
        values.extend(
            {key: None if record.get(key) is None else _number(record[key]) for key in _KOSTRA_VALUE_KEYS}
            for record in _records(tables[0])
        )
    return {
        "request": request,
        "cell": cell,
        "provider": parsed.get("provider"),
        "license": parsed.get("license"),
        "attribution": parsed.get("attribution"),
        "copyright": parsed.get("copyright"),
        "source": parsed.get("source"),
        "counts": _counts_of(parsed.get("counts")),
        "processing": parsed.get("processing"),
        "retrieved": parsed.get("retrieved"),
        "api_version": parsed.get("api_version"),
        "schema_version": parsed.get("schema_version"),
        "producer": {"name": producer.group(1), "version": producer.group(2), "doi": producer.group(3)},
        "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        "values": values,
        "rows": int(parsed.end.removeprefix("rows=")),
    }


# ------------------------------------------------------------------------------------------------------ glossary

#: the keys of an entry of the glossary's JSON, all text but `aggregation`, which is null for a plain name
_GLOSSARY_KEYS = ("name", "unit_type", "unit", "unit_symbol", "description", "aggregation")


def _reads_as_a_number(text: str) -> bool:
    """Tell whether a bare cell would be read as a number or a bool, which no cell of the glossary may be (all text)."""
    if text in ("true", "false"):
        return True
    try:
        float(text)
    except ValueError:
        return False
    return True


def _glossary_warnings(parsed: Parsed) -> list[tuple[str, str]]:
    """Read the warnings of a glossary answer: the lines, or `warnings: none`, never both and never neither."""
    warnings = parsed.warnings()
    if bool(warnings) == (parsed.get("warnings") is not None):
        msg = "`warnings: none` or the warning lines, never both and never neither"
        raise FormatError(msg)
    if parsed.get("warnings") not in (None, "none"):
        msg = "the warnings line says something other than none"
        raise FormatError(msg)
    return warnings


def _refuse_bare_numbers(table: Table) -> None:
    """Refuse a bare cell or attribute of the table that reads as a number or a bool: every key is text."""
    for key, raw in table.raw_attributes:
        if not raw.startswith('"') and _reads_as_a_number(raw):
            msg = f"a bare attribute that reads as a number: {key}: {raw}"
            raise FormatError(msg)
    for line in table.raw_rows:
        for text, quoted in raw_cells(line):
            if text is not None and not quoted and _reads_as_a_number(text):
                msg = f"a bare cell that reads as a number: {line!r}"
                raise FormatError(msg)


def glossary(parsed: Parsed) -> dict[str, Any]:
    """Read the answer of `glossary` back into the JSON of `/api/glossary`, and what the header says besides.

    Gives `warnings` as `(code, text)` (none where the line says `warnings: none`), `rows` (the end line) and `entries`:
    for each row of the table `parameters` the keys of the JSON, a key that is an attribute of the table being the same
    in every row and one that is neither a column nor an attribute null in every row. Every key is text: a bare cell
    that reads as a number or a bool is a text that was written wrong. The table `networks` is the `networks` of the
    entry its attribute `parameter` names, the resolutions joined by `|`.
    """
    if parsed.tool != "glossary":
        msg = f"not an answer of glossary: {parsed.tool!r}"
        raise FormatError(msg)
    warnings = _glossary_warnings(parsed)
    tables = [t for t in parsed.tables if t.heading == "parameters"]
    networks = [t for t in parsed.tables if t.heading == "networks"]
    if len(tables) + len(networks) != len(parsed.tables) or len(tables) > 1 or len(networks) > 1:
        msg = "an answer of glossary has a table `parameters` and at most one `networks`, or neither"
        raise FormatError(msg)
    entries: list[dict[str, Any]] = []
    for table in tables:
        attributes = dict(table.attributes)
        if set(attributes) & set(table.columns):
            msg = "a column that is also an attribute"
            raise FormatError(msg)
        _refuse_bare_numbers(table)
        entries = [
            {key: record[key] if key in record else attributes.get(key) for key in _GLOSSARY_KEYS}
            for record in _records(table)
        ]
    for table in networks:
        (named,) = [entry for entry in entries if entry["name"] == dict(table.attributes)["parameter"]]
        named["networks"] = [
            {
                "provider": record["provider"],
                "network": record["network"],
                "resolutions": record["resolutions"].split("|"),
            }
            for record in _records(table)
        ]
    return {"warnings": warnings, "rows": int(parsed.end.removeprefix("rows=")), "entries": entries}


# --------------------------------------------------------------------------------------------------------- alerts

#: the columns of the table `alerts` that hold a time (UTC, to the minute and the seconds where there are some)
_ALERT_TIMES = ("effective", "onset", "expires", "sent")
#: the keys of a warning of the JSON: a column the table left out is null in every row (`groups`: an empty list)
ALERT_KEYS = (
    "alert_id",
    "status",
    "msg_type",
    "category",
    "event",
    "event_code",
    "groups",
    "response_type",
    "urgency",
    "severity",
    "certainty",
    "effective",
    "onset",
    "expires",
    "sent",
    "headline",
    "description",
    "instruction",
    "sender_name",
    "web",
    "contact",
    "area_color",
    "references",
    "language",
)
#: the four texts a translation of the JSON may differ in; its table writes each whole
_TRANSLATED_TEXTS = ("event", "headline", "description", "instruction")


def _alert_value(key: str, text: str | None) -> Any:  # noqa: ANN401
    """Read a cell of the table `alerts`: a UTC time, the words of `groups` joined by `|`, any other column text."""
    if key in _ALERT_TIMES:
        return None if text is None else stamp(text)
    if key == "groups":
        return _words(text)
    return text


def _number_of_alert(heading: str, kind: str) -> int:
    """Read the number of the warning in `<kind> alert=<n>`."""
    prefix = f"{kind} alert="
    if not heading.startswith(prefix):
        msg = f"not a table of {kind}: {heading!r}"
        raise FormatError(msg)
    return int(heading.removeprefix(prefix))


def _alert_tables(parsed: Parsed, kind: str) -> dict[int, Table]:
    """Find the tables `<kind> alert=<n>` of an answer by the number of the warning, each at most once."""
    found: dict[int, Table] = {}
    for table in parsed.tables:
        if table.heading.startswith(f"{kind} alert="):
            number = _number_of_alert(table.heading, kind)
            if number in found:
                msg = f"two tables of {kind} for the warning {number}"
                raise FormatError(msg)
            found[number] = table
    return found


def alerts(parsed: Parsed) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Read the answer of `alerts` back into the JSON it stands for, but for what the header words more shortly.

    Gives `asked` (`granularity` and `language` as text, `timestamp` as a UTC datetime, `latitude` and `longitude` as
    floats and `name` as text, None for what the request did not ask), `snapshot` (a UTC datetime, None for `latest`),
    `processing`, `retrieved` and `source_updated` (the minute of each, the second None where the source states no
    date), `api_version`, `schema_version`, the `producer`, the `warnings` as `(code, text)`, the `alerts` (every key of
    `ALERT_KEYS` and `warncell_ids`, `area_names`, `parameters`, `translations`, `geometry`; a column the table left
    out, null in every row, is None, and `groups` an empty list) and `rows`, the end line.
    """
    if parsed.tool != "alerts":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    words = id_words(parsed.get("request") or "")
    asked: dict[str, Any] = {key: words.pop(key, [None])[0] for key in ("granularity", "language", "name")}
    for key in ("latitude", "longitude"):
        found = words.pop(key, [None])[0]
        asked[key] = None if found is None else float(found)
    moment = words.pop("timestamp", [None])[0]
    asked["timestamp"] = None if moment is None else stamp(moment)
    if words:
        msg = f"a word of the request that is no option of the tool: {sorted(words)}"
        raise FormatError(msg)
    snapshot_text = parsed.get("snapshot")
    producer = re.fullmatch(r"(\S+) (\S+), doi (\S+)", parsed.get("producer") or "")
    if producer is None:
        msg = "the producer line is not '<name> <version>, doi <doi>'"
        raise FormatError(msg)
    table = _find(parsed, "alerts")
    records: list[dict[str, Any]] = []
    if table is not None:
        lifted = {key: text_of(raw) for key, raw in table.raw_attributes}
        if set(lifted) & set(table.columns):
            msg = "a column of `alerts` that is also an attribute"
            raise FormatError(msg)
        for row in _records(table):
            merged = {**lifted, **row}
            records.append({key: _alert_value(key, merged.get(key)) for key in ALERT_KEYS})
    area_names = _alert_tables(parsed, "area_names")
    warncell_ids = _alert_tables(parsed, "warncell_ids")
    parameters = _alert_tables(parsed, "parameters")
    translations = _alert_tables(parsed, "translations")
    geometries = _alert_tables(parsed, "geometry")
    for found in (area_names, warncell_ids, parameters, translations, geometries):
        if not set(found) <= set(range(1, len(records) + 1)):
            msg = "a table of a warning that is not in the table `alerts`"
            raise FormatError(msg)
    for number, record in enumerate(records, 1):
        record["warncell_ids"] = [row["warncell_id"] for row in _records(warncell_ids.get(number))]
        record["area_names"] = [row["area_name"] for row in _records(area_names.get(number))]
        record["parameters"] = [
            {"name": row["name"], "value": row["value"]} for row in _records(parameters.get(number))
        ]
        record["translations"] = []
        for row in _records(translations.get(number)):
            translation: dict[str, Any] = {"language": row["language"]}
            for key, text in row.items():
                if key == "language":
                    continue
                # a text that the translation has as the warning has it is the first block's, which the JSON leaves out
                if key in _TRANSLATED_TEXTS:
                    if text != record[key]:
                        translation[key] = text
                elif text is not None:
                    translation[key] = text
            record["translations"].append(translation)
        (geometry_row,) = _records(geometries.get(number)) or [{"geometry": None}]
        record["geometry"] = None if geometry_row["geometry"] is None else json.loads(geometry_row["geometry"])
    retrieved = re.fullmatch(r"(\S+)(?: \(source updated (\S+)\))?", parsed.get("retrieved") or "")
    if retrieved is None:
        msg = "the retrieved line is not '<time>' or '<time> (source updated <time>)'"
        raise FormatError(msg)
    return {
        "asked": asked,
        "snapshot": None if snapshot_text == "latest" else stamp(snapshot_text or ""),
        "processing": parsed.get("processing"),
        "retrieved": retrieved.group(1),
        "source_updated": retrieved.group(2),
        "api_version": parsed.get("api_version"),
        "schema_version": parsed.get("schema_version"),
        "producer": {"name": producer.group(1), "version": producer.group(2), "doi": producer.group(3)},
        "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        "alerts": records,
        "rows": int(parsed.end.removeprefix("rows=")),
    }


# --------------------------------------------------------------------------------------------------------- issues


def issues(parsed: Parsed) -> dict[str, Any]:
    """Read the answer of `issues` back into the JSON it stands for, but for what the header words more shortly.

    Gives the `station` the runs were asked for, the terms as the header words them (`provider`, `license` as the text
    `<identifier> <url>`, `attribution`, `source`), `counts`, `processing`, `retrieved` (to the minute), the `producer`,
    `api_version`, `schema_version`, the `warnings` as `(code, text)`, `rows` (the end line) and `issues`: the JSON's
    list, in the order of the rows, each time as the library writes it (UTC, microseconds, `+00:00`).
    """
    if parsed.tool != "issues":
        msg = f"the answer is of the tool {parsed.tool!r}"
        raise FormatError(msg)
    # the table holds instants, so the answer says in which zone
    if parsed.get("time") != "UTC":
        msg = f"an answer of instants that does not say `time: UTC`: {parsed.get('time')!r}"
        raise FormatError(msg)
    producer = re.fullmatch(r"(\S+) (\S+), doi (\S+)", parsed.get("producer") or "")
    if producer is None:
        msg = "the producer line is not '<name> <version>, doi <doi>'"
        raise FormatError(msg)
    if [t.heading for t in parsed.tables] != ["issues"]:
        msg = f"the tables are {[t.heading for t in parsed.tables]}, not one `issues`"
        raise FormatError(msg)
    (table,) = parsed.tables
    if table.columns != ["issue"] or table.attributes:
        msg = f"the table holds the columns {table.columns} and the attributes {table.attributes}, not one `issue`"
        raise FormatError(msg)
    runs: list[str] = []
    for (text,) in table.rows:
        if text is None:
            msg = "a run with no time"
            raise FormatError(msg)
        runs.append(stamp(text).isoformat(timespec="microseconds"))
    return {
        "station": parsed.get("station"),
        "provider": parsed.get("provider"),
        "license": parsed.get("license"),
        "attribution": parsed.get("attribution"),
        "source": parsed.get("source"),
        "counts": _counts_of(parsed.get("counts")),
        "processing": parsed.get("processing"),
        "retrieved": parsed.get("retrieved"),
        "api_version": parsed.get("api_version"),
        "schema_version": parsed.get("schema_version"),
        "producer": {"name": producer.group(1), "version": producer.group(2), "doi": producer.group(3)},
        "warnings": [] if parsed.get("warnings") == "none" else parsed.warnings(),
        "rows": int(parsed.end.removeprefix("rows=")),
        "issues": runs,
    }
