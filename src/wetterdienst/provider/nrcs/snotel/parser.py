# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Parsers for the answers of the AWDB REST API of the NRCS (the station list and the values of a station)."""

from __future__ import annotations

import datetime as dt
import json

import polars as pl

from wetterdienst.model.quality_flags import join_quality_flags

#: the elevation of a station is written in feet
_METERS_PER_FOOT = 0.3048
#: the API gives 2100-01-01 as the end of a station, or of an element, that is still in service
_STILL_IN_SERVICE = 2100
#: the offset of the standard time of a station that states none, in hours: that of 846 of the 934 stations
DEFAULT_OFFSET = -8.0
#: how much earlier than the begin of its station in the list a station can have values: the begin is when the station
#: was put into service, and the elements of 131 of the 896 stations of 12 states have an earlier begin (the
#: snow water equivalent of Spratt Creek, 778, from 1979-10-01 where the station is listed from 1983-10-01), by up to 4
#: years (513 and 778; California not measured: its list answered a 500, 2026-12-17). The `start_timestamp` is that
#: begin less six years, so that it bounds the first value of a station and no window with values is left out
_BEGIN_MARGIN = dt.timedelta(days=6 * 366)


def _load(content: bytes) -> list[dict]:
    """Read an answer, which is a JSON list of objects; anything else is no answer and has no rows."""
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [entry for entry in payload if isinstance(entry, dict)]


def _local(value: object, offset: float | None) -> dt.datetime | None:
    """Read a time of the station list, written in the station's own standard time, as the instant it is in UTC."""
    if not isinstance(value, str):
        return None
    try:
        stamp = dt.datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC)
    except ValueError:
        return None
    return stamp - dt.timedelta(hours=DEFAULT_OFFSET if offset is None else offset)


def _shifted_back(begin: dt.datetime | None) -> dt.datetime | None:
    """Give the begin of a station less `_BEGIN_MARGIN`: the instant before which no station has values."""
    return None if begin is None else begin - _BEGIN_MARGIN


def station_offsets(content: bytes) -> dict[str, float]:
    """Map the id of each station to the offset of its standard time from UTC in hours (-8, -9 in Alaska)."""
    return {
        str(entry["stationId"]): float(entry["dataTimeZone"])
        for entry in _load(content)
        if entry.get("stationId") is not None and isinstance(entry.get("dataTimeZone"), int | float)
    }


def local_date_ends(content: bytes) -> list[tuple[str, dt.datetime]]:
    """Give the id and the end, in UTC, of the stations of `/stations` whose end is a date (written at midnight)."""
    ends = []
    for entry in _load(content):
        station_id, value, offset = entry.get("stationId"), entry.get("endDate"), entry.get("dataTimeZone")
        end = _local(value, float(offset) if isinstance(offset, int | float) else None)
        if station_id is not None and end is not None and str(value).endswith(" 00:00"):
            ends.append((str(station_id), end))
    return ends


def parse_awdb_stations(content: bytes) -> pl.DataFrame:
    """Parse ``/stations`` into one row per station.

    The id is the number of the triplet (``713`` of ``713:CO:SNTL``), the region its state, the elevation is turned
    from feet into metres, and the begin and the end are the station's own standard time turned into UTC. A station
    still in service is written as ending in 2100, which is no end and is null here. The start is the begin of the
    station less six years (`_BEGIN_MARGIN`). An entry without an id or a position is left out.
    """
    rows = []
    for entry in _load(content):
        station_id, latitude, longitude = entry.get("stationId"), entry.get("latitude"), entry.get("longitude")
        if station_id is None or latitude is None or longitude is None:
            continue
        offset = entry.get("dataTimeZone")
        offset = float(offset) if isinstance(offset, int | float) else None
        elevation = entry.get("elevation")
        end = _local(entry.get("endDate"), offset)
        rows.append(
            {
                "station_id": str(station_id),
                "name": entry.get("name"),
                "region": entry.get("stateCode"),
                "latitude": latitude,
                "longitude": longitude,
                "elevation": elevation * _METERS_PER_FOOT if isinstance(elevation, int | float) else None,
                "start_timestamp": _shifted_back(_local(entry.get("beginDate"), offset)),
                "end_timestamp": None if end is None or end.year >= _STILL_IN_SERVICE else end,
            },
        )
    schema = {
        "station_id": pl.String,
        "name": pl.String,
        "region": pl.String,
        "latitude": pl.Float64,
        "longitude": pl.Float64,
        "elevation": pl.Float64,
        "start_timestamp": pl.Datetime("us", "UTC"),
        "end_timestamp": pl.Datetime("us", "UTC"),
    }
    return pl.DataFrame(rows, schema=schema)


def _name_original(element: dict) -> str | None:
    """Give the name of a station element as the metadata writes it: ``WTEQ``, or ``STO_-2`` for a depth of 2 inches."""
    code = element.get("elementCode")
    if not isinstance(code, str):
        return None
    depth = element.get("heightDepth")
    return code if depth is None else f"{code}_{depth}"


def parse_awdb_values(content: bytes, elements: list[str], *, hourly: bool, shift: dt.timedelta) -> pl.DataFrame:
    """Parse ``/data`` into long ``(timestamp, parameter, value, quality_flags)`` rows of the elements asked for.

    The answer is a list of stations, each with the elements it has (an element it lacks is not in it) and for each
    the dated values. A day is a date, which is midnight UTC of it as for every daily stamp of the library; an hour is
    a time of the station's standard time, which `shift` (the offset in hours, as a time) carries to UTC. A value the
    source has none of is a row without ``value``, with the quality flag ``M`` (missing) or ``S`` (suspect, which the
    API leaves out unless it is asked to return it), and is null. The second sensor of an element (``ordinal`` 2) is
    not read: it is a series of its own that 15 stations have for the soil temperature (949 and 2080 in Alaska, 1056 in
    Utah and 12 in Nevada, 2026-12-17), and the values of the first sensor are the station's.

    ``quality_flags`` is the quality control flag of the source, then ``qa:`` and its quality assurance flag.
    """
    wanted = set(elements)
    frames = []
    for station in _load(content):
        for element in station.get("data") or []:
            if not isinstance(element, dict):
                continue
            info = element.get("stationElement")
            name = _name_original(info) if isinstance(info, dict) else None
            if name not in wanted or info.get("ordinal", 1) != 1:
                continue
            values = element.get("values") or []
            if not values:
                continue
            frames.append(
                pl.DataFrame(
                    {
                        "date": [value.get("date") for value in values],
                        # the number as the source writes it, which the core reads: a number or null
                        "value": [value.get("value") for value in values],
                        "qc": [value.get("qcFlag") for value in values],
                        "qa": [value.get("qaFlag") for value in values],
                    },
                    schema={"date": pl.String, "value": pl.Float64, "qc": pl.String, "qa": pl.String},
                ).with_columns(pl.lit(name).alias("parameter")),
            )
    if not frames:
        return pl.DataFrame()
    df = pl.concat(frames)
    if hourly:
        # the hour is the station's own standard time; the offset (-8) is the one to subtract to get UTC
        stamp = pl.col("date").str.to_datetime("%Y-%m-%d %H:%M", strict=False, time_zone="UTC") - shift
    else:
        stamp = pl.col("date").str.to_datetime("%Y-%m-%d", strict=False, time_zone="UTC")
    return df.select(
        stamp.alias("timestamp"),
        "parameter",
        "value",
        join_quality_flags(pl.col("qc"), qa=pl.col("qa")).alias("quality_flags"),
    ).drop_nulls("timestamp")
