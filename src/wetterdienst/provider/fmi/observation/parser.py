# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Parsers for FMI's WFS XML responses (station catalogue and simple observations)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from wetterdienst.model.quality_flags import (
    SPEED_BESIDE,
    Sentinel,
    calm,
    join_quality_flags,
    null_sentinels,
    with_speed_beside,
)
from wetterdienst.util.xml import parse_xml

if TYPE_CHECKING:
    from lxml.etree import _Element

# FMI encodes "no precipitation" / "no snow cover" as the sentinel -1 (rather than 0) for these
# parameter codes; normalise it to 0.0 so aggregations are not corrupted by negative amounts
# (mirroring the KNMI trace-precipitation handling).
_NO_VALUE_SENTINEL_PARAMETERS = ("r_1h", "rrday", "snow_aws", "snow")
_NO_VALUE_SENTINEL = "-1"
# how a missing reading is written
_NAN = "NaN"
# FMI writes a wind direction of 0.0 for a calm wind and north as 360.0: over 15 stations in a week each of January
# 2025, July 2025 and October 2026 (read 2026-10-12), 17 of the 18 hours with a direction of 0 have a 10 minute wind
# speed of 0.0 (the 18th 0.2 m/s), every hour with a speed of 0.0 has a direction of 0, and 13 hours read 360. FMI
# documents neither. The 0 beside a speed of 0 is a calm, and null (GH-2794); the 0 beside a wind that blows stays, as
# in every provider (`calm`, GH-3222), where it was null too.
_WIND_SPEED_OF_DIRECTION = {"wd_10min": "ws_10min"}


def _local_name(tag: object) -> str:
    """Return an element's local name, stripping lxml's ``{namespace}`` prefix.

    lxml yields non-element nodes (comments, processing instructions) with a callable ``tag``
    during iteration; those are reported as an empty local name so callers skip them.
    """
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _parse_operational_period(facility: _Element) -> tuple[str | None, str | None]:
    """Return the ``(begin, end)`` of a facility's operational-activity period.

    Only the first begin/endPosition pair is honoured so a stray later time period cannot
    overwrite it. An ``endPosition`` carrying an ``indeterminatePosition`` attribute (``"now"``)
    marks a still-active station and leaves ``end`` null.
    """
    start = end = None
    start_seen = end_seen = False
    for el in facility.iter():
        tag = _local_name(el.tag)
        if tag == "beginPosition" and not start_seen:
            start_seen = True
            start = (el.text or "").strip() or None
        elif tag == "endPosition" and not end_seen:
            end_seen = True
            if el.get("indeterminatePosition") is None:
                end = (el.text or "").strip() or None
    return start, end


def _parse_facility(facility: _Element) -> dict[str, str | None] | None:
    """Extract one station row from a single ``EnvironmentalMonitoringFacility`` element.

    Returns ``None`` for a facility without a resolvable fmisid.
    """
    station_id = name = region = latitude = longitude = wmo_id = icao_id = None
    for el in facility.iter():
        tag = _local_name(el.tag)
        code_space = el.get("codeSpace", "")
        text = (el.text or "").strip()
        if tag == "identifier" and code_space.endswith("/fmisid"):
            station_id = text or None
        elif tag == "name" and code_space.endswith("/locationcode/name") and name is None:
            name = text or None
        elif tag == "name" and code_space.endswith("/location/region") and region is None:
            region = text or None
        elif tag == "name" and code_space.endswith("/locationcode/wmo") and wmo_id is None:
            wmo_id = text or None
        elif tag == "name" and code_space.endswith("/locationcode/icao") and icao_id is None:
            icao_id = text or None
        elif tag == "pos" and latitude is None:
            parts = text.split()
            if len(parts) >= 2:
                latitude, longitude = parts[0], parts[1]
    if not station_id:
        return None
    start, end = _parse_operational_period(facility)
    return {
        "station_id": station_id,
        "name": name,
        "region": region,
        "wmo_id": wmo_id,
        "icao_id": icao_id,
        "latitude": latitude,
        "longitude": longitude,
        "start_timestamp": start,
        "end_timestamp": end,
    }


def parse_fmi_stations(content: bytes) -> pl.DataFrame:
    """Parse FMI's ``fmi::ef::stations`` INSPIRE EF catalogue into a station DataFrame.

    Each ``EnvironmentalMonitoringFacility`` carries its FMI station id (fmisid) as a
    ``gml:identifier`` in the ``.../stationcode/fmisid`` code space, human-readable name and
    region as ``gml:name`` entries in the ``.../locationcode/name`` and ``.../location/region``
    code spaces, its WMO number (``.../locationcode/wmo``, five digits with the leading zero, on 183 of 437 facilities)
    and ICAO code (``.../locationcode/icao``, on 24) as ``gml:name`` entries too (GH-4070), its position as a
    ``gml:pos`` (``lat lon``), and its operational period as a ``gml:beginPosition``/``gml:endPosition`` pair.
    Elevation is not exposed by this catalogue, so ``elevation`` is left for the core to fill with null. The
    coordinates are the text of the catalogue and the stamps are naive: the core reads them as numbers and as UTC
    (``shape_stations_frame``). A catalogue without a facility is a frame without a row.
    """
    root = parse_xml(content)
    rows = [
        row
        for facility in root.iter()
        if _local_name(facility.tag) == "EnvironmentalMonitoringFacility"
        and (row := _parse_facility(facility)) is not None
    ]
    if not rows:
        return pl.DataFrame()
    return pl.DataFrame(rows, infer_schema_length=None).with_columns(
        # cast to String first: when every station is still active (or the field is absent) the
        # column is inferred as Null dtype, which str.to_datetime rejects.
        pl.col("start_timestamp").cast(pl.String).str.to_datetime("%Y-%m-%dT%H:%M:%SZ", time_unit="us"),
        pl.col("end_timestamp").cast(pl.String).str.to_datetime("%Y-%m-%dT%H:%M:%SZ", time_unit="us"),
    )


def extract_exception_text(content: bytes) -> str | None:
    """Return the text of an OWS ``ExceptionReport`` in ``content``, else ``None``.

    FMI returns an ``ows:ExceptionReport`` (with HTTP 200) for server-side errors such as an
    invalid stored query or rate limiting; those otherwise parse as an empty observation frame
    and would be indistinguishable from a station legitimately reporting no data.
    """
    root = parse_xml(content)
    if _local_name(root.tag) != "ExceptionReport":
        return None
    texts = [text for el in root.iter() if _local_name(el.tag) == "ExceptionText" and (text := (el.text or "").strip())]
    return "; ".join(texts) or "unknown FMI exception"


def is_feature_collection(content: bytes) -> bool:
    """Tell whether `content` is what the stored queries answer with, with or without readings in it."""
    return _local_name(parse_xml(content).tag) == "FeatureCollection"


def extract_exception_codes(content: bytes) -> list[str]:
    """Return the `exceptionCode` of each exception of an OWS ``ExceptionReport`` in ``content``; none if it is none."""
    root = parse_xml(content)
    if _local_name(root.tag) != "ExceptionReport":
        return []
    return [el.get("exceptionCode", "") for el in root.iter() if _local_name(el.tag) == "Exception"]


def parse_fmi_observations(content: bytes) -> pl.DataFrame:
    """Parse an FMI ``...::simple`` WFS response into a (timestamp, parameter, value) DataFrame.

    The simple stored queries return a flat list of ``BsWfsElement`` features, each holding a
    single ``Time`` / ``ParameterName`` / ``ParameterValue`` triple. Missing readings are
    emitted as ``NaN`` and normalised to null here.
    """
    root = parse_xml(content)
    times: list[str] = []
    names: list[str] = []
    values: list[str | None] = []
    for el in root.iter():
        if _local_name(el.tag) != "BsWfsElement":
            continue
        time = name = value = None
        for child in el:
            tag = _local_name(child.tag)
            if tag == "Time":
                time = child.text
            elif tag == "ParameterName":
                name = child.text
            elif tag == "ParameterValue":
                value = child.text
        if time and name:
            times.append(time)
            names.append(name)
            values.append(value)
    if not times:
        return pl.DataFrame()
    # the readings are text; the `NaN` of a missing one is null, a -1 of the four parameters is 0.0, the 0 of a wind
    # direction beside a speed of 0 is null, and each keeps the text FMI wrote as `raw:` in `quality_flags` (GH-2759,
    # GH-2794, GH-3222). A text that is no number is null with its text as well
    value, raw = null_sentinels(
        pl.col("value"),
        Sentinel(_NO_VALUE_SENTINEL, where=pl.col("parameter").is_in(_NO_VALUE_SENTINEL_PARAMETERS), to=0.0),
        Sentinel(_NAN),
        calm(pl.col(SPEED_BESIDE)),
        non_numeric=True,
    )
    frame = pl.DataFrame(
        {"timestamp": times, "parameter": names, "value": values},
        schema={"timestamp": pl.String, "parameter": pl.String, "value": pl.String},
    )
    frame = with_speed_beside(frame, _WIND_SPEED_OF_DIRECTION, on=["timestamp"])
    return frame.select(
        pl.col("timestamp").str.to_datetime("%Y-%m-%dT%H:%M:%SZ", time_unit="us").dt.replace_time_zone("UTC"),
        pl.col("parameter").cast(pl.String),
        value.alias("value"),
        join_quality_flags(None, raw=raw),
    )
