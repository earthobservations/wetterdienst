# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Parser for DWD Common Alerting Protocol (CAP) v1.2 warning documents.

Each CAP file holds exactly one ``<alert>`` with one or more ``<info>`` blocks (one per language)
and one or more ``<area>`` blocks. We flatten a single alert into one row: the alert/info fields
of the first ``<info>`` plus the union of all polygon areas as a GeoJSON ``MultiPolygon`` geometry, and the
list of the entity areas' ``WARNCELLID`` geocodes and names. The further ``<info>`` blocks (the other languages
of the ``MUL`` product) are the row's ``translations``. See the official "CAP DWD Profile" for the schema.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from wetterdienst.provider.dwd.alerts.place import OUTSIDE, locate
from wetterdienst.util.datetime import format_timestamp
from wetterdienst.util.xml import parse_xml

if TYPE_CHECKING:
    from lxml.etree import _Element


def _local_name(tag: object) -> str:
    """Return an element's local name, stripping lxml's ``{namespace}`` prefix.

    lxml yields non-element nodes (comments, processing instructions) with a callable ``tag``
    during iteration; those are reported as an empty local name so callers skip them.
    """
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _text(element: _Element | None) -> str | None:
    """Return the stripped text of an element, or ``None`` if empty/absent."""
    if element is None or element.text is None:
        return None
    return element.text.strip() or None


def _parse_datetime(text: str | None) -> dt.datetime | None:
    """Parse a CAP timestamp (local time with offset, e.g. ``2026-07-26T09:23:00+02:00``) to UTC."""
    if not text:
        return None
    parsed = dt.datetime.fromisoformat(text)
    return parsed.astimezone(ZoneInfo("UTC"))


def _parse_polygon(text: str) -> list[list[float]]:
    """Parse a CAP polygon (whitespace-delimited ``lat,lon`` pairs) into a GeoJSON ring.

    CAP orders coordinates as ``latitude,longitude`` while GeoJSON expects ``[longitude, latitude]``,
    so the pair is swapped here.
    """
    ring = []
    for pair in text.split():
        lat, lon = pair.split(",")
        ring.append([float(lon), float(lat)])
    return ring


def _collect_key_values(info: _Element, container: str) -> list[tuple[str, str]]:
    """Return the ``(valueName, value)`` pairs of every ``container`` child of ``info``.

    Used for both ``<eventCode>`` and ``<parameter>`` elements, which share the same
    ``<valueName>``/``<value>`` layout.
    """
    pairs = []
    for element in info:
        if _local_name(element.tag) != container:
            continue
        name = value = None
        for child in element:
            tag = _local_name(child.tag)
            if tag == "valueName":
                name = _text(child)
            elif tag == "value":
                value = _text(child)
        if name is not None:
            pairs.append((name, value or ""))
    return pairs


def _parse_area(area: _Element) -> dict[str, Any]:  # noqa: C901
    """Parse a single ``<area>`` block.

    Returns its ``areaDesc``, the exterior polygon rings it defines, the ``EXCLUDE_POLYGON`` holes,
    and any ``WARNCELLID`` geocodes. A DWD area is either polygon-based (``areaDesc`` = "polygonal
    event area") or entity-based (a named Gemeinde/Landkreis carrying a ``WARNCELLID``).
    """
    area_desc = None
    polygons: list[list[list[float]]] = []
    holes: list[list[list[float]]] = []
    warncell_ids: list[str] = []
    for element in area:
        tag = _local_name(element.tag)
        if tag == "areaDesc":
            area_desc = _text(element)
        elif tag == "polygon":
            text = _text(element)
            if text:
                polygons.append(_parse_polygon(text))
        elif tag == "geocode":
            name = value = None
            for child in element:
                child_tag = _local_name(child.tag)
                if child_tag == "valueName":
                    name = _text(child)
                elif child_tag == "value":
                    value = _text(child)
            if name == "WARNCELLID" and value:
                warncell_ids.append(value)
            elif name == "EXCLUDE_POLYGON" and value:
                holes.append(_parse_polygon(value))
    return {
        "area_desc": area_desc,
        "polygons": polygons,
        "holes": holes,
        "warncell_ids": warncell_ids,
    }


def _attach_holes(polygons: list[list[list[float]]], holes: list[list[list[float]]]) -> list[list[list[list[float]]]]:
    """Give each polygon its rings: the exterior, then the holes (`EXCLUDE_POLYGON`) that lie in it.

    A hole belongs to the polygon that has most of its vertices (an edge counts), so that the hole of a district that
    surrounds an enclave (the Baden-Baden hole of Kreis Rastatt, with a polygon of its own in the hole) is not taken by
    that polygon, and a hole that touches its exterior is not lost to a vertex that rounds to the outside (its first
    vertex, in the sea east of Rügen). A hole in none of the polygons is left out. A tie, which no real message has
    (the polygons of an area do not overlap, so a hole lies in one), goes to the first polygon, so the geometry does
    not depend on anything but the message.
    """
    rings: list[list[list[list[float]]]] = [[polygon] for polygon in polygons]
    for hole in holes:
        vertices = hole[:-1] or hole
        scores = [sum(locate(polygon, x, y) != OUTSIDE for x, y in vertices) for polygon in polygons]
        best = max(scores)
        if best > 0:
            rings[scores.index(best)].append(hole)
    return rings


def _build_multipolygon(areas: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Combine all polygon areas into a single GeoJSON ``MultiPolygon`` (or ``None`` if there are none).

    An area with one ``<polygon>`` keeps all its holes (``EXCLUDE_POLYGON``) on it. An area with several polygons has
    each hole attached to the polygon it lies in (`_attach_holes`): a district with an enclave, or islands in a
    polygon of the sea, has more than one of each.
    """
    coordinates: list[list[list[list[float]]]] = []
    for area in areas:
        polygons = area["polygons"]
        holes = area["holes"]
        if not polygons:
            continue
        if len(polygons) == 1:
            coordinates.append([polygons[0], *holes])
        else:
            coordinates.extend(_attach_holes(polygons, holes))
    if not coordinates:
        return None
    return {"type": "MultiPolygon", "coordinates": coordinates}


# The `<info>` children that are one text each, by the column they are in; the languages of a message differ in these
# (event, headline, description, instruction) and, in every feed measured, in these alone (GH-3801).
_SIMPLE_FIELDS = {
    "language": "language",
    "category": "category",
    "event": "event",
    "responseType": "response_type",
    "urgency": "urgency",
    "severity": "severity",
    "certainty": "certainty",
    "senderName": "sender_name",
    "headline": "headline",
    "description": "description",
    "instruction": "instruction",
    "web": "web",
    "contact": "contact",
}
_DATETIME_FIELDS = {"effective": "effective", "onset": "onset", "expires": "expires"}


def _parse_info(info: _Element) -> dict[str, Any]:
    """Parse one ``<info>`` block into the alert fields it carries: its texts, times, codes, parameters and areas."""
    fields: dict[str, Any] = dict.fromkeys((*_SIMPLE_FIELDS.values(), *_DATETIME_FIELDS.values()))
    areas: list[dict[str, Any]] = []
    for element in info:
        tag = _local_name(element.tag)
        if tag in _SIMPLE_FIELDS:
            fields[_SIMPLE_FIELDS[tag]] = _text(element)
        elif tag in _DATETIME_FIELDS:
            fields[_DATETIME_FIELDS[tag]] = _parse_datetime(_text(element))
        elif tag == "area":
            areas.append(_parse_area(element))

    event_codes = _collect_key_values(info, "eventCode")
    event_code_map = dict(event_codes)
    fields["event_code"] = event_code_map.get("II")
    fields["groups"] = [value for name, value in event_codes if name == "GROUP"]
    fields["area_color"] = event_code_map.get("AREA_COLOR")
    # Kept as an ordered list of {name, value} rather than a dict: the DWD profile allows a
    # <parameter> valueName to repeat within one alert (e.g. a veering "wind direction" given
    # several times), which a dict would silently collapse to the last value.
    fields["parameters"] = [{"name": name, "value": value} for name, value in _collect_key_values(info, "parameter")]
    fields["warncell_ids"] = [warncell_id for area in areas for warncell_id in area["warncell_ids"]]
    fields["area_names"] = [
        area["area_desc"] for area in areas if area["warncell_ids"] and area["area_desc"] is not None
    ]
    fields["geometry"] = _build_multipolygon(areas)
    return fields


def _translation(info: dict[str, Any], first: dict[str, Any]) -> dict[str, Any]:
    """Give a further ``<info>`` as its ``language`` and the fields in which it differs from the first one.

    The languages of a ``mul`` message differ in four texts (event, headline, description, instruction) and now and then
    in ``parameters``, where DWD writes a unit in the language's script (``<2 [см]`` for hail in Russian); the times,
    codes and areas are the same in each. Keeping only what differs keeps an answer small and drops no field an alert
    has, since one that is not here is the first one's. A field that differs is given whole, the list of all
    ``parameters`` included. What the parser does not read of a block (an
    ``altitude``, the ``audience``, the ``LICENSE`` code, the description of a polygon area) is not compared, and in
    DWD's messages is the same in each. A time is written as the library writes it.
    """
    translation: dict[str, Any] = {"language": info["language"]}
    for key, value in info.items():
        if key != "language" and value != first[key]:
            translation[key] = format_timestamp(value) if isinstance(value, dt.datetime) else value
    return translation


def parse_cap_alert(content: bytes) -> dict[str, Any] | None:
    """Parse one CAP XML document into a flat alert row, or ``None`` if it is not an alert.

    The fields of the row are those of the first ``<info>`` block, which for the single-language products is the only
    one and for the ``MUL`` product is the first bundled language. The further blocks are ``translations``: each its
    ``language`` and the fields that differ from the first block's (``[]`` for one block), so no language is dropped.
    """
    root = parse_xml(content)
    if _local_name(root.tag) != "alert":
        return None

    alert: dict[str, Any] = {
        "alert_id": None,
        "status": None,
        "msg_type": None,
        "references": None,
        "translations": [],
    }
    infos: list[_Element] = []
    for element in root:
        tag = _local_name(element.tag)
        if tag == "identifier":
            alert["alert_id"] = _text(element)
        elif tag == "status":
            alert["status"] = _text(element)
        elif tag == "msgType":
            alert["msg_type"] = _text(element)
        elif tag == "sent":
            alert["sent"] = _parse_datetime(_text(element))
        elif tag == "references":
            alert["references"] = _text(element)
        elif tag == "info":
            infos.append(element)

    if not infos:
        return alert

    first, *others = (_parse_info(info) for info in infos)
    alert.update(first)
    alert["translations"] = [_translation(info, first) for info in others]
    return alert
