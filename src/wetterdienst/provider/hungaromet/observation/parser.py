# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Parsers for the files of the Meteorological Data Repository of HungaroMet (station lists and the zipped CSVs).

Both are ``;``-separated text, UTF-8 (some archives pure ASCII) with CRLF line ends, and padded with spaces, so every
name and cell is stripped. The missing value is ``-999``, the one sentinel of every file read; the ``Q_*`` columns
beside each parameter are "reserved for development" and empty.
"""

from __future__ import annotations

import datetime as dt
import io
import lzma
import zipfile
import zlib
from typing import TYPE_CHECKING

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.model.quality_flags import Sentinel, calm, clear_sentinels, join_quality_flags, unpivot_with_raw
from wetterdienst.util.archive import check_zip, read_unpacked

if TYPE_CHECKING:
    from collections.abc import Sequence

#: the one value the files write for "no value"
MISSING = Sentinel("-999")
#: the codes of the depth of the snow `rh` of a rain station, which are no depth (the description of the product): -3
#: patches of snow, -2 less than 0.5 cm, -1 not measurable or inaccurate
SNOW_DEPTH_CODES = Sentinel("-1", "-2", "-3")

#: the speed a wind direction is of, whose 0 beside a speed of 0 is a calm: the direction of the highest gust beside
#: the gust, and that of the synoptic wind (and, from 2020-12-01, of the hourly wind) beside the synoptic speed
_SPEED_OF_DIRECTION = {"fxd": "fx", "fsd": "fs", "fd": "fs"}
#: the stamp from which the hourly direction `fd` and the synoptic speed `fs` are one reading: before it `fs` and `fsd`
#: are taken 20 minutes before the stamp and `fd` at the stamp (measured: they differ in 94 to 97 % of the hours), so a
#: speed of 0 beside `fd` says nothing about it
_FD_OF_THE_SPEED_FROM = dt.datetime(2020, 12, 1, tzinfo=dt.UTC)

#: how the `Time` column of each resolution is written
_TIME_FORMATS = {
    "10_minutes": "%Y%m%d%H%M",
    "hourly": "%Y%m%d%H%M",
    "daily": "%Y%m%d",
    "monthly": "%Y%m%d",
}
#: the longest a zip may unpack to, which no file of the repository comes near (the 10-minute archive of a station
#: with 24 years unpacks to 370 MB): a bound against an archive that is no HungaroMet file
_MAX_UNPACKED = 2_000_000_000

_STATION_SCHEMA = {
    "station_id": pl.String,
    "name": pl.String,
    "region": pl.String,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
    "elevation": pl.Float64,
    "start_timestamp": pl.Datetime("us", "UTC"),
    "end_timestamp": pl.Datetime("us", "UTC"),
}


def _text(content: bytes) -> bytes:
    """Give a file of the repository as UTF-8: it is that, bar the Latin-2 of the oldest files."""
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("iso-8859-2").encode("utf-8")
    return content


def _table(content: bytes, *, wanted: Sequence[str] | None = None) -> pl.DataFrame:
    """Read the table of a file, which begins at the line that begins with ``StationNumber``, every cell as text.

    The data files have four lines of meta information (``##Meta``, ``#StationNumber...``, ``#13711;...``,
    ``##Meta END``) and an empty line before the header, which the station lists do not have. The names of the columns
    are padded with spaces in the files, and so are the cells: both are stripped. Only the ``wanted`` columns are
    read (all where None), since an archive of the 10-minute record of a station unpacks to 370 MB.
    """
    marker = b"StationNumber"
    start = 0 if content.startswith(marker) else content.find(b"\n" + marker) + 1
    if start <= 0 and not content.startswith(marker):
        return pl.DataFrame()
    # nothing of the file is copied (it unpacks to 370 MB for 24 years of 10 minutes): the header is cut out of the
    # bytes, and the lines before it are skipped by the reader
    header = content[start : content.find(b"\n", start)].decode("utf-8", errors="replace").rstrip("\r").split(";")
    by_name = {name.strip(): name for name in header}
    columns = None if wanted is None else [by_name[name] for name in wanted if name in by_name]
    if columns is not None and not columns:
        return pl.DataFrame()
    frame = pl.read_csv(
        content,
        skip_lines=content.count(b"\n", 0, start),
        separator=";",
        infer_schema=False,
        truncate_ragged_lines=True,
        quote_char=None,
        columns=columns,
        encoding="utf8-lossy",
    )
    return frame.rename(lambda column: column.strip()).with_columns(pl.all().str.strip_chars())


def _date(column: str) -> pl.Expr:
    """Read a column of ``YYYYMMDD`` as midnight UTC."""
    return pl.col(column).str.to_datetime("%Y%m%d", time_zone="UTC", strict=False)


def parse_stations(content: bytes) -> pl.DataFrame:
    """Parse a station list (``meta/station_meta_*.csv``) into one row per station.

    A list has one row for each period a station was in one place (the rain stations 1,387 rows for 1,001 stations),
    none of which disagree on the name, position or elevation of the station, so the rows are made one: the start is
    the earliest, the end the latest. The lists are written on the day the files are, and a station in service has that
    day as its end, so an end that is the latest of the list is no end and is null. A row without an id or a position is
    left out.
    """
    table = _table(_text(content))
    if table.is_empty() or "StationNumber" not in table.columns:
        return pl.DataFrame(schema=_STATION_SCHEMA)
    rows = table.select(
        pl.col("StationNumber").alias("station_id"),
        pl.col("StationName").alias("name"),
        pl.col("RegioName").alias("region")
        if "RegioName" in table.columns
        else pl.lit(None, pl.String).alias("region"),
        pl.col("Latitude").cast(pl.Float64, strict=False).alias("latitude"),
        pl.col("Longitude").cast(pl.Float64, strict=False).alias("longitude"),
        pl.col("Elevation").cast(pl.Float64, strict=False).alias("elevation"),
        _date("StartDate").alias("start_timestamp"),
        _date("EndDate").alias("end_timestamp"),
    ).filter(
        pl.col("station_id").str.len_chars() > 0, pl.col("latitude").is_not_null(), pl.col("longitude").is_not_null()
    )
    if rows.is_empty():
        return pl.DataFrame(schema=_STATION_SCHEMA)
    latest = rows["end_timestamp"].max()
    stations = rows.group_by("station_id", maintain_order=True).agg(
        pl.col("name").last(),
        pl.col("region").last(),
        pl.col("latitude").last(),
        pl.col("longitude").last(),
        pl.col("elevation").last(),
        pl.col("start_timestamp").min(),
        pl.col("end_timestamp").max(),
    )
    return stations.with_columns(
        pl.when(pl.col("end_timestamp") >= latest).then(None).otherwise(pl.col("end_timestamp")).alias("end_timestamp")
    ).select(list(_STATION_SCHEMA))


class UnreadableArchiveError(Exception):
    """An archive that is no zip of a file of the repository: an error page, a body cut short, no CSV in it."""


def _csv_of(archive: bytes) -> bytes:
    """Give the CSV of a zip, the one file the archives hold.

    Raises:
        UnreadableArchiveError: if the body is no zip (a page of an outage answered with a 200, a body cut short or
            flipped, a compression or an encryption the reader does not know), holds no CSV, or one that unpacks to
            more than any file of the repository does.

    """
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            members = [info for info in zipped.infolist() if info.filename.lower().endswith(".csv")]
            if not members:
                msg = "the archive holds no CSV"
                raise UnreadableArchiveError(msg)
            # stored or deflated only, and read in chunks up to the bound: the size a member claims bounds nothing
            check_zip(zipped, url="the archive", limit=_MAX_UNPACKED)
            with zipped.open(members[0]) as member:
                return read_unpacked(member, url="the archive", limit=_MAX_UNPACKED)
    except DownloadError as error:
        msg = f"the archive is not read: {error}"
        raise UnreadableArchiveError(msg) from error
    except (
        zipfile.BadZipFile,
        zlib.error,
        lzma.LZMAError,
        EOFError,
        NotImplementedError,
        RuntimeError,
        ValueError,
        OSError,
    ) as error:
        msg = f"the body is no readable zip archive: {error}"
        raise UnreadableArchiveError(msg) from error


def parse_values(
    archive: bytes,
    columns: Sequence[str],
    *,
    resolution: str,
    start: dt.datetime | None = None,
    end: dt.datetime | None = None,
    snow_depth_codes: Sequence[str] = (),
) -> pl.DataFrame:
    """Parse the zip of a station into long ``(timestamp, parameter, value, quality_flags)`` rows.

    Args:
        archive: the zip, which holds one CSV.
        columns: the parameters (as the source names them) to read; one that the file lacks is left out.
        resolution: ``10_minutes``, ``hourly``, ``daily`` or ``monthly``, which says how the ``Time`` is written
            (``YYYYMMDDHHmm``, ``YYYYMMDD`` or ``YYYYMM``). It is UTC for the first two and a date for the others.
        start: the first stamp to keep, with a margin of a day (month) the core cuts exactly, or None for all.
        end: the last stamp to keep, or None for all.
        snow_depth_codes: the parameters whose negative codes ``-1``, ``-2`` and ``-3`` are no value (the snow depth
            of the rain stations).

    Returns:
        The long frame, ``timestamp`` in UTC. The value is the number, or null where the file wrote ``-999`` (or a code
        of the snow depth) with that text as the last token of ``quality_flags`` (``raw:-999``). An empty frame where
        the file holds none of the columns or no row of the window.

    Raises:
        UnreadableArchiveError: if the archive is no zip of a CSV, or the CSV has no header with a ``Time``.

    """
    content = _csv_of(archive)
    # the speed beside a direction is read for the calm, whether it was asked for or not
    beside = {_SPEED_OF_DIRECTION[column] for column in columns if column in _SPEED_OF_DIRECTION} - set(columns)
    table = _table(content, wanted=["Time", *columns, *sorted(beside)])
    del content  # the table holds the columns read, the file is not needed any more
    if "Time" not in table.columns:
        msg = "the CSV has no header with a Time column"
        raise UnreadableArchiveError(msg)
    present = [column for column in columns if column in table.columns]
    if not present:
        return pl.DataFrame()
    time = pl.col("Time") + "01" if resolution == "monthly" else pl.col("Time")
    stamp = time.str.to_datetime(_TIME_FORMATS[resolution], time_zone="UTC", strict=False).alias("timestamp")
    wide = table.select(stamp, *present, *(column for column in sorted(beside) if column in table.columns)).drop_nulls(
        "timestamp"
    )
    if start is not None:
        wide = wide.filter(pl.col("timestamp") >= start)
    if end is not None:
        wide = wide.filter(pl.col("timestamp") <= end)
    if wide.is_empty():
        return pl.DataFrame()
    # a 0 beside a speed of 0 of the same reading is a calm and no direction (GH-3222), judged on the text of the file
    for direction, speed in _SPEED_OF_DIRECTION.items():
        if direction in present and speed in wide.columns:
            where = pl.col("timestamp") >= _FD_OF_THE_SPEED_FROM if direction == "fd" else None
            wide = clear_sentinels(wide, [direction], calm(pl.col(speed), where=where))
    wide = clear_sentinels(wide, [column for column in present if column not in snow_depth_codes], MISSING)
    wide = clear_sentinels(
        wide, [column for column in present if column in snow_depth_codes], MISSING, SNOW_DEPTH_CODES
    )
    long = unpivot_with_raw(wide, index=["timestamp"], on=present)
    return long.select(
        "parameter",
        "timestamp",
        "value",
        join_quality_flags(None, raw=pl.col("raw")).alias("quality_flags"),
    )
