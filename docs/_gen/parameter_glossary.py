# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The canonical parameter table as the glossary of ``docs/data/parameters.md``.

The ``parameter-glossary`` directive of that page is the text of ``parameter_glossary_markdown``, made from
``wetterdienst.metadata.parameter_table``: a heading for each canonical name, which is the target the ``{term}`` links
of the provider metadata tables go to. ``aggregation_definitions_markdown`` and ``timestamp_position_definitions_markdown``
write the one-line definition of every member of the two closed sets of the answers (``AGGREGATION_DEFINITIONS``,
``TIMESTAMP_POSITION_DEFINITIONS``) as the tables of the same page, so that the page says what the code says.

The generator of the app's pages (``docs/_gen/generate.py``, GH-3419) writes them to ``.docs-generated/``; nothing
generated is committed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from wetterdienst.metadata.parameter_table import AGGREGATION_DEFINITIONS, PARAMETER_TABLE
from wetterdienst.model.metadata import TIMESTAMP_POSITION_DEFINITIONS
from wetterdienst.model.unit import UnitConverter
from wetterdienst.options import (
    _STATION_DISTANCE_HETEROGENEOUS,
    _STATION_DISTANCE_HOMOGENEOUS,
    _STATION_DISTANCE_RESOLUTION_FACTORS,
    _build_geo_station_distance,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


@dataclass(frozen=True)
class GlossaryEntry:
    """One canonical parameter: its name and the paragraphs of its definition."""

    name: str
    paragraphs: tuple[str, ...]


def glossary_entries() -> list[GlossaryEntry]:
    """Collect every canonical parameter of the table, as the paragraphs the glossary says of it."""
    unit_converter = UnitConverter()
    # the built-in default radii rather than `Options()`, which would read WD_* env vars and a
    # .env from wherever the docs are built and so document the builder's configuration
    station_distance = _build_geo_station_distance(
        _STATION_DISTANCE_HOMOGENEOUS,
        _STATION_DISTANCE_HETEROGENEOUS,
        {},
    )
    # the radius of a heterogeneous parameter follows the resolution, so the sentence names the
    # span rather than one number that would only be right at hourly resolution
    factors = _STATION_DISTANCE_RESOLUTION_FACTORS.values()
    span = (_STATION_DISTANCE_HETEROGENEOUS * min(factors), _STATION_DISTANCE_HETEROGENEOUS * max(factors))
    entries: list[GlossaryEntry] = []
    for parameter in PARAMETER_TABLE:
        target = unit_converter.targets[parameter.unit_type]
        paragraphs = [parameter.description]
        if parameter.quality_flag:
            # a term for the provider tables to link to, but no parameter: `/api/glossary` leaves it out and
            # a reader of this page is sent to the page that tells what the column holds
            paragraphs.append(
                "Not a parameter, and not in the `glossary` of the REST API, the CLI and the MCP server: "
                "it is the `quality_flags` column of the values. See [Quality flags](quality-flags.md).",
            )
            entries.append(GlossaryEntry(parameter.name, tuple(paragraphs)))
            continue
        paragraphs.append(f"Unit type `{parameter.unit_type}`, returned in `{target.name}` ({target.symbol}).")
        if parameter.aggregation:
            # the canonical value, which `glossary` gives; a provider's `coverage` has its own for a plain name
            paragraphs.append(f"Aggregation `{parameter.aggregation}`.")
        if not parameter.interpolation:
            if parameter.summary:
                # the nearest station's value answers where no blend of stations does (GH-4812)
                reach = (
                    f"up to {station_distance[parameter.name]:g} km from the target point at hourly resolution, "
                    f"{span[0]:g} km at the finest and {span[1]:g} km at the coarsest"
                    if parameter.summary == "heterogeneous"
                    else f"up to {station_distance[parameter.name]:g} km from the target point, at every resolution"
                )
                paragraphs.append(
                    f"Not interpolatable, but summarizable: the value of the nearest station {reach} is taken as "
                    "it is, never blended."
                )
            else:
                paragraphs.append("Not interpolatable or summarizable.")
        else:
            if parameter.interpolation == "heterogeneous":
                sentence = (
                    f"Interpolatable, using stations up to {station_distance[parameter.name]:g} km from the "
                    f"target point at hourly resolution, {span[0]:g} km at the finest and {span[1]:g} km at the "
                    f"coarsest -- the radius follows the accumulation period."
                )
            else:
                sentence = (
                    f"Interpolatable, using stations up to {station_distance[parameter.name]:g} km from the "
                    f"target point, at every resolution."
                )
            if parameter.zero_inflated:
                sentence += " Interpolated values are thresholded on occurrence."
            if parameter.barometric:
                sentence += (
                    " Falls with height by the barometric formula, which an interpolation or summary corrects for "
                    "when given an elevation."
                )
            if parameter.lapse_rate:
                sentence += (
                    f" Falls with height at {parameter.lapse_rate * 100:g} per 100 m, which an "
                    f"interpolation or summary corrects for when given an elevation."
                )
            paragraphs.append(sentence)
        entries.append(GlossaryEntry(parameter.name, tuple(paragraphs)))
    return entries


def parameter_glossary_markdown(entries: Sequence[GlossaryEntry] | None = None) -> str:
    """Write the entries as Markdown, a heading for each name (the anchor the ``{term}`` links of the app go to)."""
    lines: list[str] = []
    for entry in glossary_entries() if entries is None else entries:
        lines += [f"### {entry.name}", ""]
        for paragraph in entry.paragraphs:
            lines += [paragraph, ""]
    return "\n".join(lines).rstrip() + "\n"


def definitions_table(header: str, definitions: Mapping[str, str]) -> str:
    """Make a table of a member and its definition, in the order of the set."""
    lines = [f"| `{header}` | meaning |", "| --- | --- |"]
    lines += [f"| `{member}` | {definition} |" for member, definition in definitions.items()]
    return "\n".join(lines)


def aggregation_definitions_markdown() -> str:
    """Write the members of `aggregation` with their definitions, as a Markdown table."""
    return definitions_table("aggregation", AGGREGATION_DEFINITIONS) + "\n"


def timestamp_position_definitions_markdown() -> str:
    """Write the members of `timestamp_position` with their definitions, as a Markdown table."""
    return definitions_table("timestamp_position", TIMESTAMP_POSITION_DEFINITIONS) + "\n"
