# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""NOAA GHCN api."""

from __future__ import annotations

import datetime as dt
import logging
import threading
from contextvars import ContextVar
from dataclasses import dataclass, field
from http import HTTPStatus
from io import BytesIO
from typing import TYPE_CHECKING, NamedTuple

import polars as pl
import polars.selectors as cs

from wetterdienst.exceptions import DownloadError, NoInternetError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.judge import longest_run, plan_for, runs_read_alike
from wetterdienst.model.metadata import DatasetModel, group_parameters_by_dataset
from wetterdienst.model.quality_flags import (
    SPEED_BESIDE,
    Sentinel,
    calm,
    join_quality_flags,
    null_sentinels,
    with_speed_beside,
)
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues, grouped_read
from wetterdienst.provider.noaa.ghcn.metadata import (
    DAILY_PARAMETER_MULTIPLICATION_FACTORS,
    NoaaGhcnMetadata,
)
from wetterdienst.util.geo import EARTH_RADIUS_IN_KM
from wetterdienst.util.network import download_file, drop_cached_file, drop_unreadable_download, silence_timeout
from wetterdienst.util.polars_util import read_fwf_from_df
from wetterdienst.util.response_warnings import (
    UNREADABLE_TIMESTAMP,
    UNREADABLE_TIMESTAMP_MESSAGE,
    SkipCause,
    count_response_warning,
    note_skipped_download,
    note_source_fallback,
)
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator, Sequence

    from typing_extensions import Unpack

    from wetterdienst.model.metadata import ParameterModel
    from wetterdienst.model.request import DatasetRead
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowOptions
    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

#: whether the station lists are read without the inventory beside them, which the search for a WMO, WIGOS or ICAO id
#: does (`NoaaGhcnRequest._stations_for_id_search`, GH-4075): it needs the stations file only, and the daily inventory
#: is 36 MB beside the 11 MB of the stations file, the hourly one 93 MB beside 4 MB (GH-4569)
_WITHOUT_INVENTORY: ContextVar[bool] = ContextVar("wetterdienst_ghcn_without_inventory", default=False)

# how far apart the hourly and the daily list may put a station and still be taken to mean one place
MAX_DISTANCE_KM_SAME_STATION = 5.0

# what the hourly files write for a reading they do not have, as text: the reading keeps it as `raw:` (GH-2759)
GHCNH_WIND_DIRECTION_MISSING = "999"
# the documentation: "wind_direction = Wind Direction from true north using compass directions (e.g. 360 = true north,
# ...). Note: A direction of "000" is given for calm winds", which the files write as `0` (GH-2794). Of the 898,935 and
# 221,947 hours with a direction of USW00023174 and ASN00086282 (read 2026-10-12) 565 and 11,347 are 0, of which all but
# one (1.5 m/s, 1985) have a wind speed of 0, and 12,384 and 28,366 are 360. The 0 beside a speed of 0 is null; the
# one beside a wind that blows stays, as in every provider (`calm`, GH-3222), where it was null too
GHCNH_WIND_SPEED_OF_DIRECTION = {"wind_direction": "wind_speed"}
# the speed of the direction of each daily wind direction (the element names of the daily files, lower case): AWDR,
# the average direction, beside AWND, and the readme's "Direction of ..." the fastest or peak wind (WDF1, WDF2, WDF5,
# WDFG, WDFI and WDFM) beside WSF1, WSF2, WSF5, WSFG, WSFI and WSFM, the speed of that wind, in tenths of m/s
GHCND_WIND_SPEED_OF_DIRECTION = {
    "awdr": "awnd",
    "wdf1": "wsf1",
    "wdf2": "wsf2",
    "wdf5": "wsf5",
    "wdfg": "wsfg",
    "wdfi": "wsfi",
    "wdfm": "wsfm",
}
# the daily files are NCEI's `pub/data/ghcn/daily/by_station/<id>.csv.gz` (gzipped, NYC Central Park 1.8 MB for 16 MB
# of text, De Bilt 0.8 MB), current for every station (NYC rewritten 2026-11-18). NCEI's `access/<id>.csv` is no source:
# it answered 403 on 2026-08-04 and 404 on 2026-11-18, and was read until then (GH-4225, GH-4230). When NCEI fails the
# AWS Open Data bucket `noaa-ghcn-pds` that NOAA maintains, which already serves the station list and the inventory, is
# read instead, with the same files in the same layout (`readme-by_station.txt` of the bucket): its block of ids from
# `USR0000CJUA` to `ZI000067991` has not been written since 2025-02-09, so the answer says it is from the mirror
GHCND_BY_STATION_URL = "https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/{station_id}.csv.gz"
GHCND_BY_STATION_MIRROR_URL = "https://noaa-ghcn-pds.s3.amazonaws.com/csv.gz/by_station/{station_id}.csv.gz"
# NCEI is asked once and gives up after 10 seconds of silence (connecting, or waiting for the next bytes), where the
# default is 2 attempts of 30 seconds: the REST API answers a request in 60 seconds (`RESTAPI_TIMEOUT`), which a hanging
# NCEI used up before the mirror was asked, and NCEI's proxy does hang (a 502 after 120 s on a listing, 2026-11-19).
# The mirror, the last resort, keeps the defaults
NCEI_TIMEOUT_SECONDS = 10
GHCND_PRIMARY = "NCEI"
GHCND_SECONDARY = "the AWS mirror of GHCN daily (noaa-ghcn-pds)"
GHCND_BY_STATION_COLUMNS = ("id", "date", "element", "data_value", "m_flag", "q_flag", "s_flag", "obs_time")
# both write a station's file once a day, in the night (UTC), and the list and the inventory beside it are kept as long
# (`METAINDEX`): a file is the whole record of the station, as big as the 12 hours it stands for are long, where the 5
# minutes of the hourly files ask for the whole of it again at every request. The cache is keyed by the URL, so the file
# of the mirror is never served as NCEI's: NCEI is asked first at every request (a failure is not cached), and the
# mirror's copy is only read while NCEI fails
GHCND_BY_STATION_EXPIRY = CacheExpiry.TWELVE_HOURS
# the source flag of Environment Canada, "C" in the readme's list of SFLAG, as `quality_flags` writes it (`source:C`)
GHCND_ENVIRONMENT_CANADA = r"(^|,)source:C(,|$)"
GHCNH_PRECIPITATION_MISSING = "-9999"
GHCND_MISSING = "-9999"
GHCNH_NONE = "-None"
# the reports of Table 4 that are specials, filed between the routine ones: FM16 is a SPECI, SAOSP an airways special
GHCNH_SPECIAL_REPORT_TYPES = ("FM16", "SAOSP")
# the text some sources write in a code column for "no code": 245 at CAMU0019904 (6,191 hours of temperature), 367 at
# UKI0000EGLL (20,623 hours of sea level pressure)
GHCNH_NO_CODE = "Null"

# stations whose longitude `ghcnd-stations.txt` (and `ghcnd-inventory.txt`) and `ghcnh-station-list.csv` list with the
# wrong sign, all 48 listed east of Greenwich where they lie west of it, 6 to 4,571 km off: the list has lost the sign
# (GH-2645, GH-2886, GH-3384). Each was checked against two or more other sources (ECA&D, GHCN hourly and daily
# lists, ISD history, DWD MOSMIX, OpenStreetMap, Wikipedia, AEMET, PacIOOS) that put the same place on the other side
# of the meridian and within 10 km of the mirrored position; the values per station are in the pull requests of those
# issues.
# The value is the (latitude, longitude) the lists gave when the station was checked: the longitude of a row is turned
# only while the row still lists exactly this position (`_turn_sign`, `_restore_lost_signs`), so a list that NOAA has
# corrected, or moved, is read as it is, and an id that the lists use for another station is not touched. One table
# serves both lists; UKW00015015 and UKW00015033 are in both with the same position, and AGUG0060517, CMU55-00161,
# ICM00004102, MOI0000GMMK, RSU025594-5, SPM00008164, SPM00008165, SPM00008166, SPM00008282 and USL000KNOH1 are in the
# hourly list only.
LOST_LONGITUDE_SIGN_STATIONS: dict[str, tuple[float, float]] = {
    "AGE00135039": (35.7297, 0.65),  # ORAN-HOPITAL MILITAIRE
    "AGE00147714": (35.77, 0.8),  # ORAN-CAP FALCON
    "AGE00147717": (35.2, 0.63),  # SIDI-BEL-ABBES
    "AGUG0060517": (35.1, 1.85),  # NEMOURS (GHAZAOUET), hourly list only
    "CMU55-00161": (8.49, 13.15),  # FREETOWN (Sierra Leone, listed under Cameroon's prefix), hourly list only
    "FR000007510": (44.8306, 0.6914),  # BORDEAUX-MERIGNAC
    "FRE00104044": (49.18, 0.4558),  # CAEN-CARPIQUET
    "FRE00104957": (43.2481, 0.155),  # ESPOEY
    "FRE00106203": (43.9094, 0.5003),  # MONT-DE-MARSAN
    "ICM00004102": (63.2993, 20.5995),  # SURTSEY, hourly list only
    "MOI0000GMMK": (32.859, 6.9454),  # KHOURIBGA MILITARY ARPT, hourly list only
    "RSU025594-5": (64.38, 173.23),  # BUHTAPROVIDENJA, hourly list only
    "SP000007038": (37.9769, 0.7106),  # TORREVIEJA
    "SP000008416": (39.4806, 0.3664),  # VALENCIA
    "SPE00101035": (38.2828, 0.5706),  # ALICANTE EL ALTET
    "SPE00101043": (38.3725, 0.4942),  # ALICANTE
    "SPE00119999": (39.95, 0.0714),  # CASTELLON
    "SPE00120008": (39.9892, 0.0406),  # CASTELLON DE LA PLANA
    "SPE00120161": (42.0831, 0.3264),  # HUESCA
    "SPE00120341": (37.7889, 0.8031),  # MURCIA/SAN JAVIER
    "SPE00120584": (39.4867, 0.4731),  # VALENCIA/AEROPUERTO
    "SPM00008164": (41.0578, 0.1414),  # ALCANIZ, hourly list only
    "SPM00008165": (41.5217, 0.1742),  # BUJARALOZ, hourly list only
    "SPM00008166": (40.9467, 0.2378),  # CALANDA, hourly list only
    "SPM00008282": (38.9289, 0.0956),  # OLIVA, hourly list only
    "UK000003377": (53.1658, 0.5239),  # WADDINGTON
    "UKE00100808": (53.7667, 0.3667),  # HULL
    "UKE00105894": (54.105, 0.6417),  # HIGH MOWTHORPE
    "UKE00105900": (51.8067, 0.3581),  # ROTHAMSTED
    "UKE00105915": (51.5608, 0.1789),  # HAMPSTEAD
    "UKE00105919": (50.7808, 0.6758),  # BOGNOR REGIS
    "UKE00105926": (50.7839, 0.9839),  # HAYLING ISLAND
    "UKE00105927": (51.1767, 0.8481),  # ALICE HOLT LODGE
    "UKE00107650": (51.4789, 0.4489),  # HEATHROW
    "UKE00156848": (53.0306, 0.5017),  # CRANWELL
    "UKE00156864": (52.4008, 0.2353),  # MONKS WOOD
    "UKE00156884": (51.3103, 0.4744),  # WISLEY
    "UKE00156888": (52.0142, 0.5942),  # WOBURN
    "UKW00015014": (52.3833, 0.4167),  # MOLESWORTH
    "UKW00015015": (52.3, 0.5333),  # CHELVESTON
    "UKW00015018": (52.1, 0.05),  # BASSINGBOURN
    "UKW00015033": (52.3667, 0.2167),  # HUNTINGTON (RAF Alconbury)
    "UKW00015034": (52.35, 0.1167),  # WYTON
    "UKW00015035": (53.1667, 0.5167),  # WADDINGTON
    "UKW00015041": (53.3667, 0.6833),  # STURGATE
    "USL000KNOH1": (21.2833, 157.8667),  # KILO NALU OBS (WAVE SENSOR), Oahu, hourly list only
    "UV000005503": (12.35, 1.52),  # OUAGADOUGOU
    "UVM00065505": (12.467, 3.483),  # DEDOUGOU
}


# stations whose latitude the lists give with the wrong sign, all 7 listed north of the equator where they lie south of
# it, 160 to 16,800 km off: the list has lost the sign, as it has for the longitudes above (GH-3662). Each was
# checked against two or more other sources (ISD history, OpenStreetMap, Wikipedia, GHCN daily list) that put the same
# place on the other side of the equator and within 15 km of the mirrored position; the values per station are in the
# pull request of that issue. Same guard as above: the value is the (latitude, longitude) the list gave when the
# station was checked, and the latitude of a row is turned only while the row still lists exactly this position.
# GB000004551 and GB000004560 are in the daily list, the other five in the hourly list only.
LOST_LATITUDE_SIGN_STATIONS: dict[str, tuple[float, float]] = {
    "ASU34-00001": (34.92, 138.6),  # AUSTRALIA-ADELAIDE_SBDY, hourly list only
    "GB000004551": (0.72, 10.22),  # LAMBARENE, daily list only
    "GB000004560": (0.83, 12.72),  # LASTOURSVILLE, daily list only
    "GLUHALLEY-2": (75.52, -26.0),  # HALLEY (Antarctica), hourly list only
    "GLUHALLEY-3": (75.5, -26.0),  # HALLEY (Antarctica), hourly list only
    "GLUHALLEY-4": (75.6, -26.0),  # HALLEY (Antarctica), hourly list only
    "TNU55-00239": (21.12, -175.2),  # NUKUALOFA, hourly list only
}


def _turn_sign(df: pl.DataFrame, table: dict[str, tuple[float, float]], column: str) -> pl.DataFrame:
    """Turn the sign of `column` ("latitude" or "longitude") of the rows of `table`, for either list.

    A row is changed only if its id is in the table and its latitude and longitude are what the table recorded, so
    a list in which NOAA has put the sign right, or has moved the station, is read as it is.
    """
    latitude = pl.col("latitude").str.strip_chars().cast(pl.Float64, strict=False)
    longitude = pl.col("longitude").str.strip_chars().cast(pl.Float64, strict=False)
    listed_latitude = pl.col("station_id").replace_strict(
        {station_id: position[0] for station_id, position in table.items()},
        default=None,
        return_dtype=pl.Float64,
    )
    listed_longitude = pl.col("station_id").replace_strict(
        {station_id: position[1] for station_id, position in table.items()},
        default=None,
        return_dtype=pl.Float64,
    )
    value = latitude if column == "latitude" else longitude
    return df.with_columns(
        pl.when(latitude.eq(listed_latitude) & longitude.eq(listed_longitude))
        .then((-value).cast(pl.String))
        .otherwise(pl.col(column))
        .alias(column),
    )


def _restore_lost_signs(df: pl.DataFrame) -> pl.DataFrame:
    """Turn the lost signs of the longitudes (GH-3384) and latitudes (GH-3662) of the two tables, for either list."""
    df = _turn_sign(df, LOST_LONGITUDE_SIGN_STATIONS, "longitude")
    return _turn_sign(df, LOST_LATITUDE_SIGN_STATIONS, "latitude")


#: the form of the `DATE` column of a GHCNh file, an ISO 8601 date and time in UTC
_GHCNH_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"

#: how many of the last rows of a file are looked at for dates that are no time of day
#: (`_without_unreadable_timestamps`)
_RECENT_ROWS = 1000


def _without_unreadable_timestamps(df: pl.DataFrame, station_id: str, url: str) -> pl.DataFrame:
    """Leave out the rows whose `DATE` is no time of day, and say so (GH-4859).

    The file of Tokyo (`JAI0000RJTD`, JMA's BUFR, read 2026-12-17) holds a row dated `2026-04-03T24:00:00` on the third
    of each month from April to December 2026 (9 of its 514,766 rows). `24` is no hour of a day that `%H` reads, and the
    row is not the midnight that ends the day either: the rows of `2026-04-03T23:00:00` and of `2026-04-04T00:00:00`
    stand on both sides of it with their own values (14.75, 15.35 degC), and the row between them reads 0.7 degC (the
    other months' 8.7, 9.6, 10.8, 26.7, 22.6, 16.4 and 1.9 degC beside 15 to 25). Read as the next midnight it would be
    a second reading of the instant, which `_one_report_per_hour` could take over the real one, so it is left out. One
    row of a file must not fail every request of the station (`InvalidOperationError`, a 500), whatever its window.

    A file in which more than half of the rows, or of the last thousand, are no time of day is not a file with a
    stray row but one whose date format has changed, and is a `DownloadError`: an answer of no rows would read as a
    station without data. The count is of the file, which is read whole whatever the window: the warning says so, and
    does not claim the answer lacks them.
    """
    unreadable = pl.col("timestamp").str.to_datetime(_GHCNH_TIMESTAMP_FORMAT, time_zone="UTC", strict=False).is_null()
    left_out = df.filter(unreadable)
    if left_out.is_empty():
        return df
    count = left_out.height
    first = left_out.get_column("timestamp").head(3).to_list()
    # the whole file, and its latest rows: a format that changes from some day on is a file the rest of which is read
    recent = df.tail(_RECENT_ROWS).select(unreadable.sum()).item()
    if count * 2 > df.height or recent * 2 > min(df.height, _RECENT_ROWS):
        reason = (
            f"{count} of its {df.height} rows are dated in a form that is no time of day "
            f"({', '.join(repr(text) for text in first)}, ...): NOAA may have changed the format"
        )
        raise DownloadError(url, reason)
    log.debug(f"The file of station {station_id} has rows whose date is no time of day: {first}")
    count_response_warning(
        UNREADABLE_TIMESTAMP,
        count,
        UNREADABLE_TIMESTAMP_MESSAGE,
        station=station_id,
    )
    return df.filter(~unreadable)


def _closes_its_hour(df: pl.DataFrame) -> pl.Series:
    """Say for each row of a GHCNh file whether its `precipitation` is the one that closes its hour (GH-2841).

    A METAR's precipitation group is the amount since the last routine report, so the reports of an hour repeat a
    growing total, and the file's documentation (section IX) says "to extract the total precipitation for a
    particular hour, the last report should be used", the standard reporting time being "the most common minute
    closest to the end of the hour". The hour is the UTC clock hour of the report, and a report counts if it holds a
    precipitation (a missing value of -9999 is one: the report closing the hour has no amount, and the amount of an
    earlier report is not the hour's). The report kept is, in this order:

    1. the last one at the routine minute of its month, the most common minute of the reports that are not specials
       (`:53` at LAX; a station changes its minute, LAX in 1996 from :00 of the SAO to :50 to :54 of the METAR in
       July; of two equally common minutes the later one is taken, the one closer to the end of the hour). Whatever
       is filed after it in the hour is the amount since that report, which the next hour's routine report holds
       again: a SPECI (`FM16`, `SAOSP`) and, from source 413, `FM15` reports at other minutes that carry no sea level
       pressure either. LAX 2022 has 4 of its 98 hours with several reports end in a SPECI (2022-03-28 17:53 reads
       12.4 mm, 17:57 0.2 mm), and Denver 2026-09-18 23:53 reads 21.6 mm, the `FM15` of 23:59 0.0 mm;
    2. else the last report that is not a special, for an hour whose routine report is missing or late;
    3. else the last report.
    """
    # in steps, each a column of its own: a window over a predicate that is a window itself answered the wrong rows
    reports = df.select(
        pl.col("timestamp").str.to_datetime(_GHCNH_TIMESTAMP_FORMAT, time_zone="UTC").alias("stamp"),
        pl.col("precipitation").is_not_null().alias("reported"),
        ~pl.col("precipitation_Report_Type").is_in(GHCNH_SPECIAL_REPORT_TYPES).fill_null(value=False).alias("plain"),
    ).with_columns(
        pl.col("stamp").dt.truncate("1h").alias("hour"),
        pl.col("stamp").dt.minute().alias("minute"),
        (pl.col("reported") & pl.col("plain")).alias("not_special"),
    )
    reports = reports.with_columns(
        pl.col("minute")
        .filter(pl.col("not_special"))
        .mode()
        .max()
        .over(pl.col("stamp").dt.truncate("1mo"))
        .alias("routine"),
    ).with_columns(
        (pl.col("not_special") & pl.col("minute").eq(pl.col("routine"))).alias("at_routine_minute"),
    )
    closing_stamp = pl.coalesce(
        *(
            pl.when(kept).then(pl.col("stamp")).max().over("hour")
            for kept in ("at_routine_minute", "not_special", "reported")
        )
    )
    return reports.select((pl.col("reported") & pl.col("stamp").eq(closing_stamp)).alias("closing")).to_series()


# a report belongs to the full hour it is nearest to, so an hour reaches half an hour to either side of its full hour
_HALF_HOUR = dt.timedelta(minutes=30)


def _one_report_per_hour(df: pl.DataFrame) -> pl.DataFrame:
    """Keep, for each parameter and full hour, the one reading nearest to the hour, stamped with it (GH-3000).

    The hourly file holds every report of a station: the temperature of Denver 2026 (read 2026-10-17) has 9,146 rows in
    its 6,854 hours, one to seven in an hour. They are the routine METAR at :53 (source 413), the SPECI and the further
    `FM15` reports filed between (:21, :47, :59), and at the synoptic hours a SYNOP at :00 (source 412). The 5-minute
    rows of the file hold the 5-minute precipitation only (`precipitation_5_minute`, source 343), which is not read.
    A reading belongs to the full hour it is nearest to (14:53 to 15:00, 14:20 to 14:00; 14:30 to 15:00). Of the
    readings of a parameter in an hour the one kept is, in this order:

    1. one the file gives a value for, so that a parameter a SPECI does not carry (no sea level pressure) is read
       from the report that has it, rather than the hour reading null;
    2. the one nearest to the full hour, the routine METAR at :51 to :54 unless a report was filed closer;
    3. the earlier of two at the same distance, 14:57 over 15:03.

    The kept reading is stamped with the full hour (15:00 for the METAR of 14:53), as DWD and ECCC stamp their hourly
    readings, the instant ones among them (DWD's are those of about ten minutes before the stamp). On the full-hour
    grid that `interpolate` and `summarize` join on, a reading at :53 would count for nothing, and `min_coverage` counts
    the rows of an hour by its truncated hour. The parameters of an hour come from the reports nearest to it each, so
    they may come from different reports. An hour in which a parameter has no value at all keeps one null for it,
    which only `drop_nulls=False` shows. The precipitation holds one reading an hour already (`_closes_its_hour`), and
    is stamped with the hour that report is nearest to: 15:00 for the report of 14:53, which closes the clock hour 14.
    """
    timestamp = pl.col("timestamp")
    hour = (timestamp + _HALF_HOUR).dt.truncate("1h")
    return (
        df.with_columns(
            hour.alias("_hour"),
            pl.col("value").struct.field("value").is_not_null().alias("_has_value"),
            (timestamp - hour).dt.total_microseconds().abs().alias("_distance"),
        )
        .sort(["_has_value", "_distance", "timestamp"], descending=[True, False, False], maintain_order=True)
        .unique(subset=["station_id", "parameter", "_hour"], keep="first", maintain_order=True)
        .with_columns(pl.col("_hour").alias("timestamp"))
        .drop("_hour", "_has_value", "_distance")
    )


#: what is read beside a window of the hourly files besides the longest run: the neighbours of a jump (GH-4997)
_NEIGHBOURS = dt.timedelta(days=2)
#: the days read before the first and after the last whole year of a cut, so that the runs and jumps of the first days
#: of the year are told from the rows before them
_EDGE = dt.timedelta(days=7)


class _Cut(NamedTuple):
    """The rows that are read of an hourly file, and the calendar years that hold them whole."""

    start: dt.datetime | None
    end: dt.datetime | None
    #: the first and last year, None where every row is read and there is nothing to ask
    years: tuple[int, int] | None


def _months(start: dt.datetime, end: dt.datetime) -> tuple[dt.datetime, dt.datetime]:
    """Widen a span to whole calendar months, which `_closes_its_hour` reads the routine minute of."""
    start, end = start.astimezone(dt.UTC), end.astimezone(dt.UTC)
    first = dt.datetime(start.year, start.month, 1, tzinfo=dt.UTC)
    year, month = divmod(end.year * 12 + end.month, 12)
    if year > dt.MAXYEAR:
        return first, dt.datetime.max.replace(tzinfo=dt.UTC)
    return first, dt.datetime(year, month + 1, 1, tzinfo=dt.UTC) - dt.timedelta(seconds=1)


def _shift(moment: dt.datetime, by: dt.timedelta) -> dt.datetime:
    """Move a moment, to the end of the calendar where it would leave it."""
    try:
        return moment + by
    except OverflowError:
        return (
            dt.datetime.max.replace(tzinfo=dt.UTC) if by > dt.timedelta(0) else dt.datetime.min.replace(tzinfo=dt.UTC)
        )


def _cuts(dataset: DatasetModel, start: dt.datetime | None, end: dt.datetime | None) -> list[_Cut]:
    """Give what to read of an hourly file for a window, from the least to every row (GH-4997).

    The rows beside the window as far as the longest run of the dataset reaches, which say whether a run is long enough
    anywhere near the window: where one is, the reporting step it is judged at is needed, that of the calendar year of
    its first reading, so the whole years are read; and where they cannot tell it either, every row.

    `step` judges a reading against the last one before it that is no spike, and is given the two days of
    `_NEIGHBOURS` to find it: where a series alternates by more than its limit for longer than that up to a window,
    the flags of its first readings can differ from the whole record's.
    """
    everything = _Cut(None, None, None)
    if start is None or end is None:
        return [everything]
    margin = longest_run(dataset) + _NEIGHBOURS
    lower, upper = _months(_shift(start, -margin), _shift(end, margin))
    # the years that the rows beside hold whole, none for a short window (the first is after the last then)
    beside = _Cut(lower, upper, (_shift(lower, _EDGE).year + 1, _shift(upper, -_EDGE).year - 1))
    years = _months(
        _shift(dt.datetime(lower.year, 1, 1, tzinfo=dt.UTC), -_EDGE),
        _shift(dt.datetime(upper.year, 12, 31, 23, 59, 59, tzinfo=dt.UTC), _EDGE),
    )
    return [beside, _Cut(*years, (lower.year, upper.year)), everything]


def _ghcnh_columns(content: BytesIO, parameters: Collection[str]) -> list[str] | None:
    """Name the columns of a GHCNh file that reading the parameters takes, of those the file has (GH-4997).

    Each element with its codes, the speed beside a direction (a 0 beside a speed of 0 is a calm, GH-2794) and, for the
    precipitation, the report type that says which report closes its hour (GH-2841).

    None reads every column, for a body that is not regular: one with a quote, or with a line that does not have the
    header's number of separators. A read of some columns takes a line with too many fields without a word, and loses
    the rows after a quote that is not closed; a read of all refuses them.
    """
    wanted = {"STATION", "DATE"}
    for parameter in parameters:
        wanted |= {parameter, *(f"{parameter}_{code}" for code in ("Quality_Code", "Measurement_Code", "Source_Code"))}
        if speed := GHCNH_WIND_SPEED_OF_DIRECTION.get(parameter):
            wanted.add(speed)
    if "precipitation" in parameters:
        wanted.add("precipitation_Report_Type")
    header = pl.read_csv(content, separator="|", has_header=True, n_rows=0, infer_schema=False).columns
    content.seek(0)
    body = content.getvalue()
    # one line at a time, which `BytesIO` reads off the bytes it was given: a count of the whole body would let a line
    # with too many fields make up for one with too few
    separators = len(header) - 1
    if b'"' in body or any(line.count(b"|") != separators for line in BytesIO(body)):
        return None
    return [column for column in header if column in wanted]


def _judged_differently(
    rows: pl.DataFrame, dataset: DatasetModel, window: tuple[dt.datetime, dt.datetime], years: tuple[int, int]
) -> list[str]:
    """Name the parameters whose rows of a window `stuck` may judge otherwise than in the whole file."""
    start, end = window
    near = (_shift(start, -_NEIGHBOURS), _shift(end, _NEIGHBOURS))
    plan = plan_for("noaa/ghcn", dataset)
    return [
        name
        for (name,), readings in rows.group_by("parameter", maintain_order=True)
        if not runs_read_alike(readings, plan, years=years, near=near)
    ]


def _hourly_readings(df: pl.DataFrame, parameters: list[str]) -> pl.DataFrame:
    """Make the long rows of a GHCNh file of the parameters, one for each full hour, with their codes as flags."""
    # `<element>_Quality_Code` is what the source's own quality control made of the value, a code that Table 3 of
    # the documentation lists per source, and `<element>_Source_Code` is that source (ghcnh-source-list.pdf), which
    # says which list the code is read in. In the legacy sources 313, 314, 315, 322, 335, 343, 344, 346 `2` is
    # "Suspect", `3` "Erroneous" and `1` "Passed all quality control checks"; in 220, 221, 222, 223, 347, 348 `2`
    # and `3` are the same and `1` is "Good"; source 345 has its own (`1` "Issue", `3` "Error"). A letter is a check
    # of the integration on six elements (`c` climatological outlier, `s` spike, `f` frequent value) or a legacy
    # flag (`f` and `o` of a derived humidity, `A`, `P`, `U`, `q`). Sources Table 3 does not list occur too (`0` of
    # source 401). The value stays as the file gives it, suspect or erroneous too (the core's check `source`
    # judges it then), and the code travels with it
    # through the unpivot as the field of a struct, written as the source writes it, case included (`q` and `Q`
    # differ) (GH-2754).
    # `<element>_Measurement_Code` says how the value was made (Table 2, by element and by source): `N` a normal
    # and `C` a calm wind, `D` a derived humidity, `0` to `8` the tendency of the 3-hour pressure change, `T` or `2`
    # a trace of precipitation (`T` is Table 1's wording, Table 2 gives `2` for most sources). Both
    # follow the quality code as the tokens `measurement:` and `source:`, as in daily
    # (`QFLAG,measurement:MFLAG,source:SFLAG`), as the file writes them (GH-2925). Elements this reader does not
    # return write several codes in one cell (`06:4`, `M;N`), none of those returned does (8 stations read on
    # 2026-10-15). `<element>_Report_Type` (`SAO`, `FM15`, ...) and `<element>_Source_Station_ID` are not returned.
    # A code of `Null` is no code (sources 245 and 367 write it): left out.
    # `precipitation` is a METAR's running total, which the reports of an hour repeat with growing amounts; only
    # the report that closes the hour keeps it (`_closes_its_hour`, GH-2841). Every element is then thinned to one
    # reading for each full hour (`_one_report_per_hour`, GH-3000)
    closing = _closes_its_hour(df) if "precipitation" in parameters else False

    def element(parameter: str) -> pl.Expr:
        # the speed of the report travels with its direction, as the thinning below may take the two of an hour
        # from different reports
        speed = GHCNH_WIND_SPEED_OF_DIRECTION.get(parameter)
        fields = pl.struct(
            pl.col(parameter).alias("value"),
            pl.col(f"{parameter}_Quality_Code").replace(GHCNH_NO_CODE, None).alias("quality"),
            pl.col(f"{parameter}_Measurement_Code").replace(GHCNH_NO_CODE, None).alias("measurement"),
            pl.col(f"{parameter}_Source_Code").replace(GHCNH_NO_CODE, None).alias("source"),
            # a file without the speed of a direction fails as one without an element does: a calm is not to be told
            (pl.col(speed) if speed else pl.lit(None, dtype=pl.String)).alias(SPEED_BESIDE),
        )
        return pl.when(closing).then(fields) if parameter == "precipitation" else fields

    df = df.select("station_id", "timestamp", *(element(parameter).alias(parameter) for parameter in parameters))
    df = df.unpivot(
        index=["station_id", "timestamp"],
        on=parameters,
        variable_name="parameter",
        value_name="value",
    )
    # GHCNh provides a ready-made ISO-8601 timestamp column; parse it directly rather than
    # reconstructing from the separate year/month/day/hour/minute fields
    df = df.with_columns(pl.col("timestamp").str.to_datetime(_GHCNH_TIMESTAMP_FORMAT, time_zone="UTC"))
    # the file holds every report of the station, which `hourly` is not: one reading for each parameter and full
    # hour, stamped with the hour (GH-3000)
    df = _one_report_per_hour(df)
    df = df.with_columns(
        pl.col("value").struct.field("quality"),
        pl.col("value").struct.field("measurement"),
        pl.col("value").struct.field("source"),
        pl.col("value").struct.field(SPEED_BESIDE),
        pl.col("value").struct.field("value"),
        pl.col("parameter").str.to_lowercase(),
    )
    # a wind direction is 1 to 360 degrees and 0 for a calm wind ("000" is calm, per the documentation), which
    # is no bearing beside a speed of 0 (GH-2794, GH-3222), yet the older reports write 999, mostly with the
    # measurement code C (calm) but also on an hour with a wind speed of 4.1 m/s: no direction was given
    # (GH-2672). The documentation names -9999 as the missing value of the precipitation value, which is the
    # column "precipitation" (none seen so far)
    value, raw = null_sentinels(
        pl.col("value"),
        Sentinel(GHCNH_NONE),
        Sentinel(GHCNH_WIND_DIRECTION_MISSING, where=pl.col("parameter").eq("wind_direction")),
        calm(pl.col(SPEED_BESIDE), where=pl.col("parameter").eq("wind_direction")),
        Sentinel(GHCNH_PRECIPITATION_MISSING, where=pl.col("parameter").eq("precipitation")),
    )
    return df.with_columns(
        value.alias("value"),
        join_quality_flags(pl.col("quality"), measurement=pl.col("measurement"), source=pl.col("source"), raw=raw),
    ).drop("quality", "measurement", "source", SPEED_BESIDE)


def _with_a_row_for_every_day_and_element(df: pl.DataFrame, elements: list[str]) -> pl.DataFrame:
    """Give each day the station reported anything on a row for each element it ever reports, null where it did not.

    The per-station files of NCEI, which this reader was written for, were one row for each day with a column for each
    element, so a day without an element was a null of it and `drop_nulls=False` returned it. The bucket's file has no
    row for a reading that is missing; the rows are made again here, so that what the core is handed, and what a caller
    who keeps the nulls is returned, is what it was. For every element of the dataset that the file has (the grouped
    dataset is collected whole); the core leaves out the ones that were not asked for.
    """
    # in the order of the file: `metadata.search.series` lists the elements as these rows first name them (GH-5268)
    wanted = df.select("parameter").unique(maintain_order=True).filter(pl.col("parameter").is_in(elements))
    days = df.select("station_id", "timestamp").unique(maintain_order=True)
    return days.join(wanted, how="cross", maintain_order="left_right").join(
        df, on=["station_id", "timestamp", "parameter"], how="left", maintain_order="left"
    )


def _daily_rows(content: BytesIO) -> pl.DataFrame:
    """Read a by_station file into the rows the reader works on: the station, the day, the element, the text, the flags.

    One row for each reading, `ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME` with no header line, the DATE
    as `YYYYMMDD` and the value in the tenths of the readme (read as text: the sentinel and the cells that are no number
    are settled by the reader). Missing readings have no row. polars reads the gzip itself. A header line, which the
    documentation of the mirror describes, is no reading and is left out (`ID` is no station). Raises a `PolarsError`
    for what is no such file (a maintenance page, a body cut short, a day that is no date).
    """
    df = pl.read_csv(
        source=content,
        separator=",",
        has_header=False,
        new_columns=list(GHCND_BY_STATION_COLUMNS),
        infer_schema_length=0,
    ).filter(pl.col("id").ne("ID"))
    # `M_FLAG,Q_FLAG,S_FLAG` are the attributes of readme.txt: the quality flag is a letter naming the check the
    # value failed, blank where it failed none; the measurement and source flags say how the value was made and
    # where it came from. They are written `QFLAG,measurement:MFLAG,source:SFLAG` (GH-2018, GH-2758). The
    # observation time (`OBS_TIME`, set on some elements only: in the NYC file PRCP, TMAX, TMIN and TOBS, not
    # SNOW) is not returned
    return df.select(
        pl.col("id").alias("station_id"),
        pl.col("date").str.to_date("%Y%m%d").alias("timestamp"),
        pl.col("element").str.to_lowercase().alias("parameter"),
        pl.col("data_value").str.strip_chars().alias("value"),
        join_quality_flags(pl.col("q_flag"), measurement=pl.col("m_flag"), source=pl.col("s_flag")),
    )


@dataclass
class _DailyFile:
    """What one source gave for the file of a station: the rows read from it, or why there are none."""

    file: File
    frame: pl.DataFrame | None = None
    #: the body arrived (a 200) and is no by_station file: a maintenance page, a body cut short
    unreadable: bool = False

    @property
    def gone(self) -> bool:
        """Whether the source answered that it has no file of the station (a 404)."""
        return self.frame is None and not self.unreadable and self.file.status == HTTPStatus.NOT_FOUND

    @property
    def answered(self) -> bool:
        """Whether the source answered at all, with a status or a body: not a connection that could not be made."""
        return not isinstance(self.file.content, NoInternetError)

    @property
    def cause(self) -> SkipCause:
        """Why the source gave no rows, as `file-skipped` words it."""
        return SkipCause.MAINTENANCE if self.unreadable else self.file.skip_cause

    def raise_failure(self) -> None:
        """Raise what went wrong: the `DownloadError` or `NoInternetError` of the download, or of the body."""
        if self.unreadable:
            msg = "the file is no table of readings (an error page or a body cut short)"
            raise DownloadError(self.file.url, msg)
        self.file.raise_if_exception()


def _download_daily_file(url: str, station_id: str, settings: Settings, *, primary: bool) -> _DailyFile:
    """Download the file of a station from one source and read it. A 429 is raised, never a failure to go round."""
    client_kwargs = settings.fsspec_client_kwargs
    if primary:
        client_kwargs = {**client_kwargs, "timeout": silence_timeout(NCEI_TIMEOUT_SECONDS)}
    # what the download was made with names the cache it went to, which `drop_cached_file` needs again
    address = url.format(station_id=station_id)
    file = download_file(
        url=address,
        cache_dir=settings.cache_dir,
        ttl=GHCND_BY_STATION_EXPIRY,
        client_kwargs=client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
        attempts=1 if primary else 2,
    )
    if isinstance(file.content, Exception):
        if file.is_rate_limited:
            file.raise_if_exception()
        return _DailyFile(file)
    start_reading()
    try:
        return _DailyFile(file, frame=_daily_rows(file.content))
    except (pl.exceptions.PolarsError, ValueError):
        # a 200 that is no file (a maintenance page, a body cut short) was cached for the whole expiry like any
        # other: dropped, so that the next request asks again instead of reading the failure back for 12 hours
        drop_cached_file(
            url=address,
            cache_dir=settings.cache_dir,
            ttl=GHCND_BY_STATION_EXPIRY,
            client_kwargs=client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        return _DailyFile(file, unreadable=True)


def _failed_of(primary: _DailyFile, mirror: _DailyFile) -> _DailyFile:
    """Pick the failure to raise where neither source gave the file and not both said it is not there.

    Where NCEI has no file and the mirror fails the mirror's; where the mirror has none and NCEI fails NCEI's; if both
    failed, the one that answered, NCEI's if both did.
    """
    if primary.gone:
        return mirror
    if mirror.gone or primary.answered or not mirror.answered:
        return primary
    return mirror


def daily_file_exists(station_id: str, settings: Settings) -> bool:
    """Tell whether NCEI or its mirror has the daily file of a station, which the values of the station are read from.

    The file the values reader reads (`NoaaGhcnValues._read_daily_file`: NCEI's `by_station` file, then the AWS
    mirror's), downloaded through the same cache, so that a read of the values that follows finds it held. There is no
    cheaper question: the library's network layer has no HEAD, and the file is 0.1 to 2 MB. False only where both
    sources answer 404; a failure of either (no connection, a 5xx, a body that is no table) is raised as the values
    reader raises it, and a 429 is the `ProviderRateLimitError`.
    """
    primary = _download_daily_file(GHCND_BY_STATION_URL, station_id, settings, primary=True)
    if primary.frame is not None:
        return True
    mirror = _download_daily_file(GHCND_BY_STATION_MIRROR_URL, station_id, settings, primary=False)
    if mirror.frame is not None:
        return True
    if primary.gone and mirror.gone:
        return False
    _failed_of(primary, mirror).raise_failure()
    return False


class NoaaGhcnValues(TimeseriesValues[DatasetModel]):
    """Values class for NOAA GHCN data provider."""

    def _zero_direction_is_no_bearing(self) -> pl.Expr:
        """Have the daily gust direction of 0 of Environment Canada stay with `missing-value-marker` (GH-3696).

        At its stations (source flag `C`) a gust speed of 0 is a gust under 31 km/h that is not reported, and the
        direction beside it is none; at any other source the 0 beside a speed of 0 is a calm, as for `wdf1`.
        """
        return self._rows_of(NoaaGhcnMetadata.daily.data.wind_direction_gust_max) & pl.col(
            "quality_flags"
        ).str.contains(GHCND_ENVIRONMENT_CANADA)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel,
    ) -> pl.DataFrame:
        if parameter_or_dataset.resolution.value == Resolution.HOURLY:
            return self._collect_station_parameter_for_hourly(station_id=station_id, dataset=parameter_or_dataset)
        return self._collect_station_parameter_for_daily(station_id=station_id, dataset=parameter_or_dataset)

    def _collect_station_parameter_for_hourly(self, station_id: str, dataset: DatasetModel) -> pl.DataFrame:
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self._sr.request.settings)
        url = f"https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_{station_id}_por.psv"
        file = url.format(station_id=station_id)
        file = download_file(
            url=file,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.FIVE_MINUTES,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.DataFrame()
        # the files hold every element of the station with five columns of codes each, of which only what is read is
        # parsed: the parameters asked for and those a check reads beside them (GH-4997)
        start_reading()
        read = grouped_read()
        parameters = [
            parameter.name_original for parameter in dataset if read is None or parameter.name_original in read
        ]
        df = pl.read_csv(
            file.content,
            separator="|",
            has_header=True,
            infer_schema_length=0,
            columns=_ghcnh_columns(file.content, parameters),
        )
        # drop last line if it is a repeated header line
        if df.get_column("STATION").last() == "STATION":
            df = df[:-1, :]
        df = df.rename(
            {
                "STATION": "station_id",
                "DATE": "timestamp",
            },
        )
        try:
            df = _without_unreadable_timestamps(df, station_id, url)
        except DownloadError as error:
            # a cut or garbled body as much as a changed format: dropped once in the cooldown (GH-4995). For a changed
            # format, which no drop cures, a file that keeps being asked for is downloaded twice in its five minutes
            drop_unreadable_download(error, file=file)
            raise
        # only the rows the checks read for the window are reshaped, which the core's checks judge as they judge the
        # whole record; where they would not, more is (GH-4997)
        stamp = pl.col("timestamp").str.to_datetime(_GHCNH_TIMESTAMP_FORMAT, time_zone="UTC")

        def readings(cut: _Cut, names: list[str]) -> pl.DataFrame:
            kept = df if cut.start is None else df.filter(stamp.is_between(cut.start, cut.end))
            return _hourly_readings(kept, names)

        start, end = self._sr.start, self._sr.end
        first, *wider = _cuts(dataset, start, end)
        rows = readings(first, parameters)
        judged = parameters
        years = first.years
        for cut in wider:
            if years is None:
                break
            # a request without a window has the one cut of every row, which has no years to ask about
            window = cast("tuple[dt.datetime, dt.datetime]", (start, end))
            judged = _judged_differently(rows.filter(pl.col("parameter").is_in(judged)), dataset, window, years)
            if not judged:
                break
            # read again for these alone, the others are settled
            rows = pl.concat([rows.filter(~pl.col("parameter").is_in(judged)), readings(cut, judged)])
            years = cut.years
        # in the order the dataset declares them, which `metadata.search.series` lists them in: the order the hours were
        # thinned in depends on which rows were read
        order = {name.lower(): position for position, name in enumerate(parameters)}
        df = rows.sort(pl.col("parameter").replace_strict(order, return_dtype=pl.Int32), maintain_order=True)
        # when NCEI last wrote the file of the station travels with its rows (`_note_files_with_rows`, GH-2567)
        return self._note_files_with_rows(
            df.with_columns(pl.lit(file.last_modified, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)), dataset
        )

    #: NCEI's failure that the walk in hand met, which has the rest of the walk go straight to the mirror: an outage
    #: is the same at the next station, and a hanging NCEI costs its timeout at each (`query`)
    _ncei_outage: _DailyFile | None = None

    def query(self, **rows: Unpack[RowOptions]) -> Iterator[ValuesResult]:
        """Query the stations, remembering for as long as the walk runs that NCEI failed (`_read_daily_file`).

        Set and cleared here, on the values of this request: a walk is a generator, and the next request asks NCEI
        again. An estimate (`interpolate`, `summarize`) walks through this too.
        """
        self._begin_or_end_walk()
        try:
            yield from super().query(**rows)
        finally:
            self._begin_or_end_walk()

    def _forget_walk_state(self) -> None:
        self._ncei_outage = None

    def _download_daily(self, url: str, station_id: str, settings: Settings, *, primary: bool) -> _DailyFile:
        """Download the file of a station from one source and read it. A 429 is raised, never a failure to go round."""
        return _download_daily_file(url, station_id, settings, primary=primary)

    def _read_daily_file(self, station_id: str, settings: Settings) -> tuple[pl.DataFrame, File] | None:
        """Read the file of a station from NCEI, from the AWS mirror when NCEI fails; None for a station neither has.

        NCEI first, asked once and for no more than `NCEI_TIMEOUT_SECONDS` of silence. Any failure of it but a 429 (a
        404, a 5xx, a reset, a timeout, no connection, a body that is no by_station file) sends the reader to the
        mirror, and the walk tells it (`source-fallback`, once for the request, with the stations and that the values
        may be older). A failure that is no 404 stays for the rest of the walk, which goes straight to the mirror. A
        429 is never a reason to go to the other host: it is raised as the `ProviderRateLimitError` it is, as a 429 of
        the mirror is.

        Only a 404 of both is a station without a file, let go with a warning as a file withdrawn since the list is.
        Where the mirror cannot help a failure of NCEI that is no 404 (it has no file, or fails too) that failure is
        raised, and where NCEI has no file and the mirror fails the mirror's; if both fail, the one that answered,
        NCEI's if both did.
        """
        primary = self._ncei_outage
        if primary is None:
            primary = self._download_daily(GHCND_BY_STATION_URL, station_id, settings, primary=True)
            if primary.frame is not None:
                return primary.frame, primary.file
            if not primary.gone:
                self._ncei_outage = primary
        mirror = self._download_daily(GHCND_BY_STATION_MIRROR_URL, station_id, settings, primary=False)
        if mirror.frame is not None:
            note_source_fallback(station_id, primary.cause, primary=GHCND_PRIMARY, secondary=GHCND_SECONDARY)
            return mirror.frame, mirror.file
        if primary.gone and mirror.gone:
            note_skipped_download(SkipCause.WITHDRAWN)
            log.warning(f"GHCN daily has no file for station {station_id}: {primary.file.url}, {mirror.file.url}")
            return None
        _failed_of(primary, mirror).raise_failure()
        return None

    def _collect_station_parameter_for_daily(self, station_id: str, dataset: DatasetModel) -> pl.DataFrame:
        """Collect station parameter for daily resolution."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self._sr.request.settings)
        read = self._read_daily_file(station_id, settings)
        if read is None:
            return pl.DataFrame()
        df, file = read
        # AWDR, the average daily wind direction, is 0 beside an AWND of 0 (a calm day) as much as it is a bearing
        # beside a wind that blows: at USS0054K01S (read 2026-10-30) 2 of its 11 directions of 0 have a speed of 0 and 5
        # have one above, besides the 360 of 2025-06-30. So are the directions of the fastest and peak winds (9 station
        # files read 2026-10-30): of the 1,799 zeros of WDFG 1,798 have a WSFG of 0. 1,789 of them are at CAN03031640
        # (source flag C), where every WSFG of 0 sits beside a WDFG of 0 and the smallest WSFG above 0 is 8.6 m/s
        # (31 km/h): the gust below 31 km/h that Environment Canada does not report (`_GUST_NOT_REPORTED` of
        # eccc/observation), no calm. There 0 and 0 are no wind and no direction either. At USW00014755 123 zeros of
        # WDF5 (1998 to 2002) are beside a WSF5 of 4.0 to 59.0 m/s, besides its 360 for north. WDF1, WDF2 and WDF5
        # have 2 of 3, 8 of 23 and 11 of 134 zeros beside a speed of 0, WDFI and WDFM none in 8,410 and 28,815
        # directions. The readme gives no code for a day without a direction. The 0 beside a speed of exactly 0 is no
        # direction, a calm or a gust not reported, and is null with `raw:0` in `quality_flags` (GH-3222); the 0 beside
        # a wind that blows stays (GH-3648)
        # The speed of that gust is no reading either, when Environment Canada wrote it. Of 14 CAN stations read
        # (2026-10-31; the inventory has WSFG and no other speed at the 1,472 CAN stations) 13 have 212 to 7,878
        # zeros in WSFG, all flag C and each beside a WDFG of 0 (but for 100 of CAN02300902 beside none); the 14th
        # has none, and at all 14 the smallest WSFG above 0 is 8.6 or 8.9 m/s (31 or 32 km/h), ECCC's "do not report
        # if less than 31 km/h". A 0 of another source is a reading: 1 to 11 zeros of WSFG (smallest above 0: 0.5 to
        # 2.6 m/s) at 5 US stations, and 55 of WSF5 at USW00094728. It is null with `raw:0`
        # (`_GUST_NOT_REPORTED` of eccc/observation, GH-3655); the direction beside it reads the speed as the file
        # wrote it, so it is null by the rule above as well
        df = with_speed_beside(df, GHCND_WIND_SPEED_OF_DIRECTION, on=["station_id", "timestamp"])
        # The readme gives -9999 for a missing value in the `.dly` files, which the per-station files are made from and
        # leave out as a row; none of the 1.3 million values of 7 files read (2026-11-18) is -9999, and it is no
        # reading in any element, so a row that wrote it is null and keeps it as `raw:-9999`
        value, raw = null_sentinels(
            pl.col("value"),
            Sentinel(GHCND_MISSING),
            Sentinel(
                "0",
                where=pl.col("parameter").eq("wsfg") & pl.col("quality_flags").str.contains(GHCND_ENVIRONMENT_CANADA),
            ),
            calm(pl.col(SPEED_BESIDE), where=pl.col("parameter").is_in(list(GHCND_WIND_SPEED_OF_DIRECTION))),
        )
        df = df.with_columns(value.alias("value"), join_quality_flags(pl.col("quality_flags"), raw=raw)).drop(
            SPEED_BESIDE
        )
        df = _with_a_row_for_every_day_and_element(df, [parameter.name_original for parameter in dataset])
        # A daily value is stamped at 00:00 UTC of the date the file gives it, whichever time zone the station is in:
        # the date is handed over as it is, which the core reads as midnight UTC. The date is the station's own
        # observing day, which the readme gives no zone for, and a stamp shifted by the station's offset (Tokyo 15:00
        # UTC the day before) was dropped by a request for that one day, whose bounds are 00:00 UTC (GH-2683).
        # when the bucket last wrote the file of the station travels with its rows (`_note_files_with_rows`, GH-2567)
        df = self._note_files_with_rows(
            df.with_columns(pl.lit(file.last_modified, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)), dataset
        )
        return self._apply_daily_factors(df)

    @staticmethod
    def _apply_daily_factors(df: pl.DataFrame) -> pl.DataFrame:
        """Apply given factors on parameters that have been converted to integers.

        Make their unit one tenth e.g. 2.0 [°C] becomes 20 [1/10 °C]

        The value is the text the file wrote and is read as a number here only because it is multiplied: a cell that
        is no number is null, as the core makes of it, so no value of the file raises.
        """
        factor = pl.col("parameter").replace_strict(
            DAILY_PARAMETER_MULTIPLICATION_FACTORS, default=1.0, return_dtype=pl.Float64
        )
        return df.with_columns((pl.col("value").cast(pl.Float64, strict=False) * factor).alias("value"))


def read_daily_inventory(settings: Settings) -> pl.DataFrame:
    """Read `ghcnd-inventory.txt`: one row per station and element with the first and last year of its record.

    The columns are `station_id`, `element` (as the file writes it, `TAVG`, `TMAX`, `TMIN`, `PRCP`, ...),
    `start_timestamp` and `end_timestamp`, both the year as an integer. A file that cannot be read is raised, as the
    `NoInternetError` or `DownloadError` of its download: a station list that is filtered by it must never turn into
    an unfiltered or an empty one (GH-4270).
    """
    from typing import cast  # noqa: PLC0415

    inventory_url = "https://noaa-ghcn-pds.s3.amazonaws.com/ghcnd-inventory.txt"
    inventory_file = download_file(
        url=inventory_url,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.TWELVE_HOURS,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    # a download that failed is raised here, as the `NoInternetError` or `DownloadError` of it
    inventory_file.raise_if_exception()
    inventory_df = pl.read_csv(cast("BytesIO", inventory_file.content), has_header=False, truncate_ragged_lines=True)
    column_specs = ((0, 10), (31, 34), (36, 39), (41, 44))
    inventory_df = read_fwf_from_df(inventory_df, column_specs)
    inventory_df.columns = ["station_id", "element", "start_timestamp", "end_timestamp"]
    return inventory_df.with_columns(
        pl.col("start_timestamp").cast(pl.Int64),
        pl.col("end_timestamp").cast(pl.Int64),
    )


def daily_element_spans(inventory: pl.DataFrame, elements: Iterable[str] | None = None) -> pl.DataFrame:
    """Give the first and last year of the record each station has of `elements`, the stations that have none left out.

    The columns are `station_id`, `first_year` and `last_year`, as integers. A station is listed where it has at least
    one of the elements (any, where none are named), and its span runs from the earliest first year to the latest last
    year of those it has. It is the span the record can reach, not the years with a value.
    """
    if elements is not None:
        inventory = inventory.filter(pl.col("element").is_in(sorted(set(elements))))
    return inventory.group_by("station_id").agg(
        pl.col("start_timestamp").min().alias("first_year"), pl.col("end_timestamp").max().alias("last_year")
    )


#: the daily inventory states years only, and no station has a report of a new year on 1 January: until the end of this
#: month, a station whose last year is the one before still counts as reporting (GH-5438)
_OPEN_UNTIL_MONTH = 3


def _utc_now() -> dt.datetime:
    """Give the current instant in UTC, which a test pins."""
    return dt.datetime.now(dt.UTC)


def _years_to_timestamps(df: pl.DataFrame, start: str, end: str) -> pl.DataFrame:
    """Turn the first and last year of a record into `start_timestamp` and `end_timestamp`.

    The record starts on 1 January of its first year. The inventory gives the year of the last observation, so a
    station whose last year is this one is still reporting as far as the list can tell: its end is not 31 December,
    which has not come yet, but empty, as for a station the provider has not closed (GH-2643). From January to March
    that holds for the year before as well (`_OPEN_UNTIL_MONTH`). Any other ends on 31 December of its last year.
    """
    now = _utc_now()
    first_open_year = now.year - 1 if now.month <= _OPEN_UNTIL_MONTH else now.year
    return df.with_columns(
        pl.col(start).cast(pl.String).str.to_datetime("%Y").alias("start_timestamp"),
        pl.when(pl.col(end) < first_open_year)
        .then(pl.col(end).add(1).cast(pl.String).str.to_datetime("%Y").dt.offset_by("-1d"))
        .alias("end_timestamp"),
    )


_HOURLY_INVENTORY_URL = (
    "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-inventory.txt"
)

_INVENTORY_SLICE_ROWS = 100_000
#: the numbers of a row of the inventory (the year and the twelve months), the fields of a line (with the id)
_INVENTORY_NUMBERS = 13
_INVENTORY_FIELDS = 14


def _first_months(lines: pl.DataFrame) -> pl.DataFrame:
    """Give the first month with reports of the stations in some lines of `ghcnh-inventory.txt`.

    The columns are `station_id` and `first_month`, the latter as the number of months since year 0 (the year times
    twelve and the month from 0 to 11): the lines of a station may be in another slice, so they are joined before they
    are turned into dates.
    """
    # the year and the twelve counts of a row, which the header and a ragged line do not have
    numbers = pl.col("line").str.slice(12).str.extract_all(r"\d+").list.eval(pl.element().cast(pl.Int64))
    rows = (
        lines.select(pl.col("line").str.slice(0, 11).str.strip_chars().alias("station_id"), numbers.alias("numbers"))
        .filter(pl.col("numbers").list.len() == _INVENTORY_NUMBERS)
        .select(
            "station_id",
            pl.col("numbers").list.first().cast(pl.Int32).alias("year"),
            pl.col("numbers").list.slice(1).alias("reports"),
        )
        .filter(pl.col("reports").list.max() > 0)
    )
    # the month of the year as 0 to 11, counted from the first with a report
    first = pl.col("reports").list.eval(pl.element().gt(0).arg_max()).list.first()
    return rows.group_by("station_id").agg((pl.col("year") * 12 + first).min().alias("first_month"))


#: the parsed starts of the hourly inventory by the address of the file, for as long as the cached copy is the same
#: one: the file is parsed again for every station list built (about 0.8 s, and 370 MB more at the peak), and a
#: request builds one for each rank, name and values call. One entry, since there is one inventory.
_HOURLY_STARTS: dict[str, tuple[tuple[object, ...], pl.DataFrame]] = {}
_HOURLY_STARTS_LOCK = threading.Lock()


def _check_inventory_body(body: BytesIO) -> None:
    """Refuse a body that ends in the middle of a line, which no HTTP layer has to refuse for us.

    aiohttp raises where the body is shorter than its `Content-Length`, but a response with no length (chunked,
    compressed in transit) that stops early arrives as a file, and a million rows with the last one cut parse as a
    list whose last station has the wrong start. The file ends with a newline, and its last line is a row of 14 fields
    (the header has 14 as well).
    """
    body.seek(0, 2)
    size = body.tell()
    body.seek(max(0, size - 512))
    tail = body.read()
    body.seek(0)
    last = tail.rstrip(b"\n").rsplit(b"\n", 1)[-1]
    if not tail.endswith(b"\n") or len(last.split()) != _INVENTORY_FIELDS:
        msg = "the inventory is cut off: its last line is not a whole row"
        raise DownloadError(_HOURLY_INVENTORY_URL, msg)


def _inventory_starts(body: BytesIO, slice_rows: int) -> pl.DataFrame:
    """Read the inventory body into a row of its first month for each station, or raise it as a `DownloadError`."""
    # one column, so that nothing is split: the separator is a byte that the file does not hold
    try:
        lines = pl.read_csv(
            body,
            has_header=False,
            separator="\x1f",
            quote_char=None,
            new_columns=["line"],
            schema_overrides={"line": pl.String},
        )
    except pl.exceptions.NoDataError as error:
        msg = "the inventory is empty"
        raise DownloadError(_HOURLY_INVENTORY_URL, msg) from error
    if lines.is_empty() or not lines.item(0, "line").startswith("GHCNh_ID"):
        msg = "the body is no inventory: it does not begin with the header `GHCNh_ID YEAR JAN ...`"
        raise DownloadError(_HOURLY_INVENTORY_URL, msg)
    _check_inventory_body(body)
    # in slices, so that the numbers of the million rows are never all in memory at once
    firsts = (
        pl.concat(_first_months(chunk) for chunk in lines.iter_slices(slice_rows))
        .group_by("station_id")
        .agg(pl.col("first_month").min())
    )
    if firsts.is_empty():
        msg = "the inventory has no row with a report"
        raise DownloadError(_HOURLY_INVENTORY_URL, msg)
    return firsts.select(
        "station_id",
        pl.date(pl.col("first_month") // 12, pl.col("first_month") % 12 + 1, 1).alias("first_month"),
    ).sort("station_id")


def read_hourly_inventory(settings: Settings, *, slice_rows: int = _INVENTORY_SLICE_ROWS) -> pl.DataFrame:
    """Read `ghcnh-inventory.txt`: one row per station with its first month with reports (GH-4569).

    The file has a row per station and year, with the number of reports of each month (`AFI0000OAGN 2012  687 709 ...`,
    93 MB, a million rows). It names no element, so it gives a station's start and nothing about its parameters. Its
    last month is not read: the file lags by source, by up to 3.5 years, so it says when a station began and not
    when it stopped. The columns are `station_id` and `first_month`, the first day of the first month in which the
    station has at least one report, whatever the count. A year with no report in any month has no part in it. The
    numbers of a row are read as numbers, not at a position, so a wider count moves nothing, and a line that is not a
    station's row is left out.

    A file that cannot be read is raised, as the `NoInternetError` or `DownloadError` of its download: a station list
    that is given its starts by it must never be given none by a failure. So is a body that is no inventory, an empty
    one, a page of an outage (200, HTML), a file with no header or no row, or one that is cut off in its last line: a
    `DownloadError` that names the URL.

    The result is kept for as long as the cached copy of the file is the one it was read from (`File.cached_at`), so a
    list built again in the process does not parse the file again. With the cache off nothing is kept.
    """
    from typing import cast  # noqa: PLC0415

    inventory_file = download_file(
        url=_HOURLY_INVENTORY_URL,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    inventory_file.raise_if_exception()
    key = (str(settings.cache_dir), inventory_file.cached_at, inventory_file.last_modified)
    if inventory_file.cached_at is not None:
        with _HOURLY_STARTS_LOCK:
            kept = _HOURLY_STARTS.get(_HOURLY_INVENTORY_URL)
        if kept is not None and kept[0] == key:
            return kept[1]
    body = cast("BytesIO", inventory_file.content)
    try:
        starts = _inventory_starts(body, slice_rows)
    except DownloadError as error:
        # GH-4957: a body that arrived and is no inventory would be served for the whole of METAINDEX, and every station
        # list of the network would fail the same way until it expired; dropped once in five minutes, as it is 93 MB
        drop_unreadable_download(error, file=inventory_file)
        raise
    if inventory_file.cached_at is not None:
        # the key is the address, so this replaces the entry of an older copy
        with _HOURLY_STARTS_LOCK:
            _HOURLY_STARTS[_HOURLY_INVENTORY_URL] = (key, starts)
    return starts


#: the first month the inventory gives a USW station that is no first month: 99 of the 2,966 USW stations begin there
#: (2026-12-01) and 71 of them have reports in their `_por.psv` file from 2001 to 2004 (USW00094060 WOLF POINT 29 ENE,
#: from 2001-12-20), where the inventory has nothing before 2005-01. None of the 1,487 stations of the 8 other kinds of
#: id that were read, nor of the other 256 USW stations (the 106 of 2004-05 among them), starts before its inventory.
_USW_INVENTORY_FLOOR = dt.date(2005, 1, 1)


def _starts_to_timestamps(df: pl.DataFrame) -> pl.DataFrame:
    """Turn the first month with reports into `start_timestamp`: the first day of that month.

    A USW station whose first month is January 2005 has no start: the inventory begins there for them, and their
    files hold reports from 2001 on (see `_USW_INVENTORY_FLOOR`), so a start would leave them out of the windows
    before 2005 although they have values. They count for every window, as before the inventory was read.

    There is no `end_timestamp`. The inventory lags by source, not alike, and by as much as 3.5 years: none of the
    1,949 USC (COOP) stations has a row after December 2025 although their files run to October 2026, 153 USW stations
    stop in June 2023 (USW00003047 MONAHANS 6 ENE reports continuously to November 2026), and some USC stations resume
    after gaps. No rule on its last month kept stations that still report, so a station is never ended by it (GH-4569).
    """
    floor = pl.col("station_id").str.starts_with("USW") & (pl.col("first_month") == _USW_INVENTORY_FLOOR)
    return df.select(
        "station_id",
        pl.when(~floor).then(pl.col("first_month")).cast(pl.Datetime("us")).alias("start_timestamp"),
    )


@dataclass(kw_only=True)
class NoaaGhcnRequest(TimeseriesRequest):
    """Request class for NOAA GHCN data provider."""

    metadata = NoaaGhcnMetadata
    _values = NoaaGhcnValues
    #: the first and last year of each daily station's file, over all elements, as the inventory of the list has it:
    #: `daily_element_spans` sorted by station. A frame, as a result keeps its request: as a dict it holds about 30 MB
    _years_of_files: pl.DataFrame | None = field(default=None, init=False, repr=False, compare=False)
    #: whether the daily list of some parameters was narrowed from one that holds stations, which may leave none
    _narrowed_a_list: bool = field(default=False, init=False, repr=False, compare=False)

    def _years_of_file(self, station_id: str) -> tuple[int, int] | None:
        """Give the first and last year of a daily station's file, None where the inventory has no line for it."""
        of_files = self._years_of_files
        if of_files is None:
            return None
        ids = of_files.get_column("station_id")
        index = ids.search_sorted(station_id, side="left")
        if index == of_files.height or ids[index] != station_id:
            return None
        _, first, last = of_files.row(index)
        return first, last

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],
        now: dt.datetime,
    ) -> int:
        """Estimate what reading the file of a station holds (GH-4997).

        Measured, peak over idle: an hourly file of 20 years for one parameter of one day about 170 MB and for the
        dataset about 420 MB, for the whole record about 260 to 420 MB for one parameter: the file is read by the
        columns asked for, and the rows of the window come on top. A daily file of New York, 157 years, about 900 MB for
        one parameter or all, whatever the window, as every element is read and laid out by day. An hourly record is
        sparse in its early years (a station listed from 1893 holds 91,000 rows), so no more than 20 years of it are
        counted.
        """
        rows = 0.0
        for read in reads:
            if read.parameters[0].dataset.resolution.value == Resolution.HOURLY:
                per_reading = min(1.0 + 0.1 * (len(read.parameters) - 1), 2.4)
                of_window = read.window_years(window, now, at_most=20) * len(read.parameters)
                rows += (read.years(now, at_most=20) * per_reading + of_window) * 8760
            else:
                if (years := self._years_of_file(read.station_id)) is not None:
                    first, last = years
                    start = dt.datetime(first, 1, 1, tzinfo=dt.UTC)
                    # a station that reports this year is counted to now
                    end = dt.datetime(last, 12, 31, tzinfo=dt.UTC) if last < now.year else None
                    read = read._replace(start=start, end=end)  # noqa: PLW2901
                rows += read.years(now, at_most=200) * 4000
        return round(rows)

    def _all(self) -> pl.LazyFrame:
        from typing import cast  # noqa: PLC0415

        data = []
        self._narrowed_a_list = False
        for dataset, parameters in group_parameters_by_dataset(cast("Iterable[ParameterModel]", self.parameters)):
            if dataset.resolution.value == Resolution.HOURLY:
                data.append(self._create_metaindex_for_ghcn_hourly())
            elif dataset.resolution.value == Resolution.DAILY:
                data.append(self._create_metaindex_for_ghcn_daily(parameters, dataset))
            else:
                msg = f"Resolution {dataset.resolution.value} is not supported."
                raise ValueError(msg)
        data = [d for d in data if d.collect_schema().names()]
        if not data:
            return pl.LazyFrame()
        # the daily list has start_timestamp and end_timestamp, from its inventory by element; the hourly one has the
        # start only, from its inventory by station (null for a station it has no row for), and no end (GH-4569)
        df = pl.concat(data, how="diagonal")
        # a request for one resolution has no pairs to settle
        if len(data) > 1:
            df = self._take_daily_elevation(df)
        # the list holds 147 stations (of 133,039) that the inventory has no line for, because they have no data in
        # any element: 146 have no data file either, and one has a file whose rows are all quality flagged
        # (USC00144840). Their daily rows are left out, as dwd/observation leaves out a station without a file, but
        # only now: their hourly rows are still given the daily list's elevation above (GH-3260)
        if "start_timestamp" not in df.collect_schema().names():
            return df
        return df.filter(~(pl.col("resolution").eq("daily") & pl.col("start_timestamp").is_null()))

    def _expects_stations(self) -> bool:
        """Expect none where a list with stations was narrowed to elements that no station has (GH-5360).

        Many of the soil temperatures are measured nowhere. An empty file of stations or inventory narrows nothing, and
        so still raises, and so does a request that asks for the hourly list too, which is never narrowed.
        """
        hourly = any(resolution == Resolution.HOURLY.value for resolution, _ in self._requested_datasets)
        return super()._expects_stations() and (hourly or not self._narrowed_a_list)

    def _stations_for_id_search(self) -> pl.DataFrame:
        """Build the stations of the id search without the inventory, which holds no id (GH-4075).

        The daily list is the file of the stations and the inventory of their elements joined, and the join only gives
        each station its span. The search reads the stations file alone (11 of the 47 MB), and so lists the 147
        stations the inventory has no line for, which `all()` leaves out: 146 of them have no data file, so a search
        may find a station nobody can read values of, and the answer names the list it came from.
        """
        token = _WITHOUT_INVENTORY.set(True)
        try:
            return super()._stations_for_id_search()
        finally:
            _WITHOUT_INVENTORY.reset(token)

    _checks_station_files = True

    def _station_file_exists(self, station_id: str) -> bool:
        """Tell whether the daily file of a station exists, for the hits of the id search (GH-4075).

        The id search lists GHCN's stations without the inventory, so it lists stations that have no file (146 of the
        147 that the inventory has no line for): a hit is checked with `daily_file_exists`.
        """
        from typing import cast  # noqa: PLC0415

        return daily_file_exists(station_id, cast("Settings", self.settings))

    def _knows_station_outside_parameters(self, station_id: str) -> bool:
        """Tell whether the inventory has a line for a station that this request's daily list leaves out (GH-4272).

        A request for some of the daily parameters lists the stations that have one of them, so a station with only
        other elements is not in it, and the caller changes the parameters. A station with no line in the inventory has
        no element at all (147 of 133,039 stations): no other parameters would find it, so it is not found, as it is
        for the whole dataset. The hourly list is the same for every parameter, so only a daily dataset is asked.

        The inventory is read once, and only where a daily dataset is requested. `read_daily_inventory` downloads it
        through the cache, which holds it for twelve hours: with `cache_disable` or an expired entry this is a download
        of the file again, on the path of a station that was not found only. Where it cannot be read
        the error is raised, as it is for the list.
        """
        from typing import cast  # noqa: PLC0415

        daily = any(
            dataset.resolution.value == Resolution.DAILY
            for dataset, _ in group_parameters_by_dataset(cast("Iterable[ParameterModel]", self.parameters))
        )
        if not daily:
            return False
        inventory = read_daily_inventory(cast("Settings", self.settings))
        return inventory.get_column("station_id").is_in([station_id]).any()

    @staticmethod
    def _take_daily_elevation(df: pl.LazyFrame) -> pl.LazyFrame:
        """Give a station's hourly row the daily list's elevation, where both lists mean one place.

        Then every reader of the station gets one elevation, whichever row it takes (GH-2336). Only
        where the two lists put the station within 5 km of each other: for some ids they name
        different stations (MXM00076840 is ARRIAGA on the Chiapas coast in the hourly list and its
        data, TEMOSACHI 2000 km away and 1900 m higher in the daily one), and there each row keeps
        its own list's height. Nor does a daily 0.0 replace a height the hourly list gives
        (GH-2362); both rows then keep their own as well. A daily list giving none leaves the
        hourly one.
        """
        is_daily = pl.col("resolution").eq("daily")

        def daily(column: str) -> pl.Expr:
            return pl.col(column).filter(is_daily).first().over("station_id")

        lat, lon = pl.col("latitude").cast(pl.Float64).radians(), pl.col("longitude").cast(pl.Float64).radians()
        lat_daily = daily("latitude").cast(pl.Float64).radians()
        lon_daily = daily("longitude").cast(pl.Float64).radians()
        haversine = ((lat_daily - lat) / 2).sin().pow(2) + lat.cos() * lat_daily.cos() * (
            (lon_daily - lon) / 2
        ).sin().pow(2)
        distance_km = 2 * EARTH_RADIUS_IN_KM * haversine.sqrt().arcsin()
        elevation_daily = daily("elevation")
        return df.with_columns(
            pl.when(
                ~is_daily
                & distance_km.le(MAX_DISTANCE_KM_SAME_STATION)
                # with no daily elevation the row keeps its own: this is null, or the hourly one was too
                & (elevation_daily.cast(pl.Float64).ne(0.0) | pl.col("elevation").is_null())
            )
            .then(elevation_daily)
            .otherwise(pl.col("elevation"))
            .alias("elevation"),
        )

    def _create_metaindex_for_ghcn_hourly(self) -> pl.LazyFrame:
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        file = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-station-list.csv"
        file = download_file(
            url=file,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        df = pl.read_csv(
            file.content,
            has_header=True,
            infer_schema_length=0,
        )
        df = df.select(
            [
                "GHCN_ID",
                "LATITUDE",
                "LONGITUDE",
                "ELEVATION",
                "STATE",
                "NAME",
                "WMO_ID",
                "ICAO",
            ]
        )
        df = df.rename(
            {
                "GHCN_ID": "station_id",
                "LATITUDE": "latitude",
                "LONGITUDE": "longitude",
                "ELEVATION": "elevation",
                "STATE": "region",
                "NAME": "name",
                "WMO_ID": "wmo_id",
                "ICAO": "icao_id",
            }
        )
        df = df.with_columns(
            pl.lit("hourly", dtype=pl.String).alias("resolution"),
            pl.lit("data", dtype=pl.String).alias("dataset"),
            cs.string().str.strip_chars().replace("", None),
        )
        # `ICAO` is on 6505 of 38870 stations, 6181 of them four letters (324 hold a digit and are nulled by the
        # notation of `icao_id`; GH-4070). A WMO number is five digits, as the daily list writes it. The hourly list
        # also has `400` on 445 Spanish stations such as SPN00000293 BEGUR (CAP), and `of`, `unkno`, `resol`, `260` and
        # `open` on a dozen more: not numbers of a station
        df = df.with_columns(
            pl.when(pl.col("wmo_id").str.contains(r"^\d{5}$")).then(pl.col("wmo_id")).alias("wmo_id"),
        )
        # the documentation marks a missing elevation as -999.9. The list also carries 9999.0 and
        # 8191.0, undocumented, on rows such as the North Sea lightship GMMU0010434 ELBE NO. 1 and
        # DNEPRODZERJINSK, which the daily list puts at 148.0 m: placeholders, not heights. So is
        # -999.0, on rows such as BOGUS ALGERIAN, about 570 m below the lowest dry land (GH-2352), and
        # -99.0, on GJBAKKI near Thingvellir in southwestern Iceland (GH-2377). Real stations also lie
        # below sea level, such as SALTON SEA NAAF at -68.9, so only these exact values are nulled
        df = df.with_columns(
            pl.col("elevation").replace(["-999.9", "-999.0", "-99.0", "9999.0", "8191.0"], None),
        )
        df = _restore_lost_signs(df)
        # 0.0, 0.0 is no position either: BOGUS ARGENTINEAN and NAME AND LOC UNKN are listed there,
        # and their data rows repeat it. A station named BOGUS, such as BOGUS AUSTRIAN or the ten
        # BOGUS CHINESE, is a placeholder whose identity, so whose position, was not established. Both
        # stay in the list and can be fetched by id, but without a position no distance search,
        # interpolation or summary picks them (GH-2380). Only this list: every name in it starting
        # BOGUS is such a placeholder, while the daily list's BOGUS CREEK is a real place in Idaho.
        # Nor is a position off the globe one: the historic Russian CHABAROWKA and IRKUTSK (RUU71-) are
        # listed at latitude 135.117 and 104.367, with their latitude and longitude swapped. They are
        # given no position rather than a guessed one
        latitude, longitude = pl.col("latitude").cast(pl.Float64), pl.col("longitude").cast(pl.Float64)
        no_position = (
            (latitude.eq(0.0) & longitude.eq(0.0))
            | pl.col("name").str.starts_with("BOGUS ")
            | (latitude.abs() > 90)
            | (longitude.abs() > 180)
        )
        df = df.with_columns(
            pl.when(no_position).then(None).otherwise(pl.col(column)).alias(column)
            for column in ("latitude", "longitude")
        )
        if _WITHOUT_INVENTORY.get():
            return df.lazy()
        # a left join: a station the inventory has no row for (it has no report in any year) keeps no start, so that it
        # counts for every window, as every hourly station did before (GH-4569)
        inventory_df = _starts_to_timestamps(read_hourly_inventory(settings))
        return df.join(inventory_df, how="left", on="station_id", maintain_order="left").lazy()

    def _create_metaindex_for_ghcn_daily(self, parameters: list[ParameterModel], dataset: DatasetModel) -> pl.LazyFrame:
        """Acquire station listing for ghcn daily.

        The whole dataset (every parameter of it) lists every station the inventory has a line for, with the span of all
        its elements. A request for some of its parameters lists the stations whose inventory has at
        least one of them, with the span of those (`daily_element_spans`, GH-4270); the inventory is read for it as it
        is for the whole dataset, and a failure to read it is raised, never an unfiltered list.

        station listing
        | Variable     | Columns | Type      | Example     |
        |--------------|---------|-----------|-------------|
        | ID           | 1-11    | Character | EI000003980 |
        | LATITUDE     | 13-20   | Real      | 55.3717     |
        | LONGITUDE    | 22-30   | Real      | -7.3400     |
        | ELEVATION    | 32-37   | Real      | 21.0        |
        | STATE        | 39-40   | Character |             |
        | NAME         | 42-71   | Character | MALIN HEAD  |
        | GSN FLAG     | 73-75   | Character | GSN         |
        | HCN/CRN FLAG | 77-79   | Character |             |
        | WMO ID       | 81-85   | Character | 03980       |

        inventory listing
        | Variable  | Columns | Type      |
        |-----------|---------|-----------|
        | ID        | 1-11    | CHARACTER |
        | LATITUDE  | 13-20   | REAL      |
        | LONGITUDE | 22-30   | REAL      |
        | ELEMENT   | 32-35   | CHARACTER |
        | FIRSTYEAR | 37-40   | INTEGER   |
        | LASTYEAR  | 42-45   | INTEGER   |
        """
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        listings_url = "https://noaa-ghcn-pds.s3.amazonaws.com/ghcnd-stations.txt"
        listings_file = download_file(
            url=listings_url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.TWELVE_HOURS,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        listings_file.raise_if_exception()
        if isinstance(listings_file.content, Exception):
            return pl.LazyFrame()
        lines = listings_file.content.read().decode("utf8").splitlines()
        df = pl.DataFrame(lines)
        column_specs = ((0, 10), (12, 19), (21, 29), (31, 36), (38, 39), (41, 70), (80, 84))
        df = read_fwf_from_df(df, column_specs)
        df.columns = [
            "station_id",
            "latitude",
            "longitude",
            "elevation",
            "region",
            "name",
            "wmo_id",
        ]
        # the readme marks a missing elevation as -999.9. The Brazilian network (BR0...) also lists 912
        # stations at 0.0, inland ones on the plateau among them, such as ALFENAS at about 880 m: a
        # placeholder there, while a 0.0 elsewhere, on a coast or in the Netherlands, is a height,
        # see GH-2362. -100.0 is a placeholder too, on QOORNOQ and ARSUK on the coast of Greenland and on
        # SORFJORD_KRV and SKJOMEN_SLETTJORD by the fjords near Narvik, where no land lies 100 m below
        # sea level (GH-2418). Real stations also lie below sea level, such as SALTON SEA NAAF at -68.9,
        # so -100.0 is matched exactly rather than every height below sea level being nulled
        df = df.with_columns(
            pl.when(pl.col("station_id").str.starts_with("BR0") & pl.col("elevation").eq("0.0"))
            .then(None)
            .otherwise(pl.col("elevation").replace(["-999.9", "-100.0"], None))
            .alias("elevation"),
        )

        df = _restore_lost_signs(df)

        if _WITHOUT_INVENTORY.get():
            # no span, hence no `start_timestamp` and no `end_timestamp` column, which `_all` then does not use to leave
            # out the stations that have no element
            return df.with_columns(pl.lit("daily").alias("resolution"), pl.lit("data").alias("dataset")).lazy()

        inventory_df = read_daily_inventory(settings)
        # the list states the span of the elements asked for, but a station's file is read whole (`_peak_rows_of`)
        self._years_of_files = daily_element_spans(inventory_df).sort("station_id")
        elements = None
        if {p.name for p in parameters} != {p.name for p in dataset.parameters}:
            elements = {p.name_original.upper() for p in parameters}
            self._narrowed_a_list = not df.join(self._years_of_files, on="station_id", how="semi").is_empty()
        inventory_df = daily_element_spans(inventory_df, elements)
        inventory_df = _years_to_timestamps(inventory_df, "first_year", "last_year").select(
            "station_id", "start_timestamp", "end_timestamp"
        )
        # always a left join: a station with no element asked for has no span, which `_all` leaves out once the
        # hourly rows of the same station have been given its elevation (GH-3260)
        df = df.join(other=inventory_df, how="left", on=["station_id"], maintain_order="left").lazy()
        df = df.with_columns(
            pl.lit("daily").alias("resolution"),
            pl.lit("data").alias("dataset"),
        )
        return df.lazy()
