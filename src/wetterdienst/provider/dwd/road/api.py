# Copyright (c) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD road weather data provider."""

from __future__ import annotations

import contextvars
import hashlib
import logging
import re
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from functools import reduce
from http import HTTPStatus
from typing import TYPE_CHECKING, ClassVar
from urllib.parse import urljoin

import polars as pl

from wetterdienst.exceptions import MetaFileFormatError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.judge import Beside, Rule
from wetterdienst.model.metadata import (
    DATASET_NAME_DEFAULT,
    DatasetModel,
    ParameterModel,
    build_metadata_model,
)
from wetterdienst.model.quality_flags import Sentinel, join_quality_flags, null_sentinels
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.sun import sun_elevation
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.dwd.metadata import _METADATA, EXTENT_GERMANY
from wetterdienst.util.eccodes import bufr_file, require_bufr
from wetterdienst.util.network import (
    File,
    _UnreadableBodyError,
    _without_url_secrets,
    download_file,
    download_files,
    drop_unreadable_download,
    list_remote_directory_fsspec,
    list_remote_files_fsspec,
)
from wetterdienst.util.response_warnings import (
    FILE_SKIPPED,
    SkipCause,
    collecting,
    note_skipped_download,
    warn_response,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable
    from io import BytesIO

    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

#: the stamp a road file carries, exactly as long as `%y%m%d%H%M` reads. Ten and not "ten or
#: more": a longer run anywhere else in the name would otherwise be captured instead of this
DATE_REGEX = r"-(\d{10})-"
#: where the groups publish, a directory each (`<group>/`)
_REPORTS_URL = "https://opendata.dwd.de/weather/weather_reports/road_weather_stations/"
#: a file of no more than this holds no report, see https://github.com/earthobservations/wetterdienst/issues/1526
_EMPTY_REPORT_BYTES = 142
#: the errors of ecCodes that are about the bytes of a file (cut short, no message in them), by their names, so that it
#: is not imported for them; its others are about the installation or its tables, and stay what they are
_BROKEN_FILE_ERRORS = frozenset(
    {
        "EndOfFileError",
        "MessageEndNotFoundError",
        "MessageInvalidError",
        "MessageMalformedError",
        "PrematureEndOfFileError",
        "UnsupportedEditionError",
        "WrongLengthError",
    }
)
#: a group directory, two capitals: the root also holds `quality-assured/`, one file of a day for each station, which
#: has no group and no position and is not read
_GROUP_DIRECTORY = re.compile(r"[A-Z]{2}")
#: the name of a report: the family of files (`DWFN` and `DWNB` are two of the group `FN`), `LATEST` or the stamp
#: `hhmmss-yymmddHHMM`, and the state, as `swis2-ISXD70_DWKK_061700-2612061700-SH---bin`
_REPORT_NAME = re.compile(r"^(?P<family>.+?)_(?:LATEST|(?P<time>\d{6}-(?P<stamp>\d{10})))-(?P<state>.+)$")
#: the reports of a group whose stations are listed: the 12 newest, which is the 3 hours of a report every 15 minutes
#: before the listing of the directory was read. The station list is the stations that reported in them (GH-4633)
_REPORTS_PER_GROUP = 12
#: the ids of the reports decoded, by the digest of their bytes, and how many are kept: the 12 reports of each of 30
#: families are 360, and the next ones come in as the old ones go
_REPORT_IDS: OrderedDict[bytes, tuple[str, ...]] = OrderedDict()
_REPORT_IDS_KEPT = 600
_REPORT_IDS_LOCK = threading.Lock()
TIME_COLUMNS = ("year", "month", "day", "hour", "minute")


_DwdRoadMetadataSpec = {
    **_METADATA,
    "kind": "observation",
    "extent": EXTENT_GERMANY,
    "timezone": "Europe/Berlin",
    "resolutions": [
        {
            "name": "15_minutes",
            "name_original": "15_minutes",
            "date_required": True,
            "datasets": [
                {
                    "name": DATASET_NAME_DEFAULT,
                    "name_original": DATASET_NAME_DEFAULT,
                    "grouped": True,
                    "periods": ["historical"],
                    "parameters": [
                        {
                            "name": "humidity_relative",
                            "name_original": "relativeHumidity",
                            "timestamp_position": "instant",
                            "unit": "percent",
                            "aggregation": "instant",
                        },
                        {
                            # not `precipitation_form`, which every other provider fills with a
                            # single code from a table of its own -- DWD observation with `wrtr`,
                            # whose 0 means no precipitation and 6 liquid. `precipitationType` is
                            # BUFR 0 20 021, a 30-bit *flag* table with a bit per type, so rain
                            # arrives as 33554432 where `wrtr` would say 6. Reported under the same
                            # name the two would be one quantity with two incomparable encodings
                            "name": "precipitation_type_flags",
                            "name_original": "precipitationType",
                            "timestamp_position": "instant",
                            "unit": "dimensionless",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "totalPrecipitationOrTotalWaterEquivalent",
                            "timestamp_position": "end",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_intensity",
                            "name_original": "intensityOfPrecipitation",
                            "timestamp_position": "instant",
                            # BUFR `0 13 055` gives this as `kg m-2 s-1`, a mass flux per area which
                            # for water is millimetres per second, and nothing in this parser
                            # converts. Its own width settles it: 8 bits at a scale of 4, in every
                            # one of the 96 messages a round of the whole network publishes, so read
                            # as mm/h the element could report at most 0.0255 mm/h -- no rain, ever.
                            # (The pair 0.0056 against a reported 5.0 mm is what B338 and B773
                            # write in every reading, a placeholder and no confirmation of the
                            # unit, GH-3771.) It was declared `millimeter_per_hour` until GH-1984
                            "unit": "millimeter_per_second",
                        },
                        {
                            "name": "road_surface_condition",
                            "name_original": "roadSurfaceCondition",
                            "timestamp_position": "instant",
                            "unit": "dimensionless",
                        },
                        {
                            "name": "temperature_air",
                            "name_original": "airTemperature",
                            "timestamp_position": "instant",
                            "unit": "degree_kelvin",
                            "aggregation": "instant",
                        },
                        {
                            "name": "temperature_dew_point",
                            "name_original": "dewpointTemperature",
                            "timestamp_position": "instant",
                            "unit": "degree_kelvin",
                            "aggregation": "instant",
                        },
                        {
                            "name": "temperature_surface",
                            "name_original": "roadSurfaceTemperature",
                            "timestamp_position": "instant",
                            "unit": "degree_kelvin",
                            "aggregation": "instant",
                        },
                        {
                            "name": "visibility",
                            "name_original": "horizontalVisibility",
                            "timestamp_position": "instant",
                            # BUFR 0 20 001 horizontalVisibility is metres, and nothing in this
                            # parser converts; the docs page already said m
                            "unit": "meter",
                        },
                        {
                            "name": "water_film_thickness",
                            "name_original": "waterFilmThickness",
                            "timestamp_position": "instant",
                            # metres whichever descriptor carries it, and nothing in this parser
                            # converts. These files come in two layouts: the road one names the film
                            # with DWD's own local `0 13 241`, metres to a scale of 3, and the WMO
                            # template `3 07 102` the rest arrive under reaches the same key as
                            # `0 13 116`, metres to a scale of 4. All 96 messages of one network-wide
                            # round declare metres, 72 at the one scale and 24 at the other, so the
                            # step is 1 mm for most of the network and 0.1 mm for the remainder. The
                            # delivered values run to 0.002, 2 mm of water on a road, where as
                            # centimetres they would top out at 0.02 mm. It was declared `centimeter`
                            # until GH-1984
                            "unit": "meter",
                        },
                        # The three wind quantities keep the names of an interval, `wind_speed`,
                        # `wind_direction` and `wind_gust_max`, because the BUFR template does not state one
                        # averaging period for them: the time significance and period before the wind of the
                        # `LATEST` file of each station group (read 2026-10-15) are a mean over the last 10
                        # minutes in FN, ER, HL, HV, JO, KA, KO, MC, NI, RH, RP and SD (and the same before the
                        # gust in FN, ER, JO, KA, KO, RH, RP and SD, but over 15 minutes in HL, HV, MC and NI),
                        # a mean over the last 15 in HJ, KK and SH (KK and SH write none in some subsets), and
                        # a mean over a period of 0 in DD, JA, KM, LH, ND, RB, SP and WW (the gust has no period
                        # in those). One name for the dataset cannot be `_last_10min` for all of them (GH-2838)
                        {
                            "name": "wind_direction",
                            "name_original": "windDirection",
                            "unit": "degree",
                        },
                        {
                            "name": "wind_direction_gust_max",
                            "name_original": "maximumWindGustDirection",
                            "unit": "degree",
                        },
                        {
                            "name": "wind_gust_max",
                            "name_original": "maximumWindGustSpeed",
                            "unit": "meter_per_second",
                        },
                        {
                            "name": "wind_speed",
                            "name_original": "windSpeed",
                            "unit": "meter_per_second",
                        },
                    ],
                },
            ],
        },
    ],
}
DwdRoadMetadata = build_metadata_model(_DwdRoadMetadataSpec, "DwdRoadMetadata")


class DwdRoadStationGroup(Enum):
    """Enumeration of DWD road weather station groups: the directories of the reports.

    The members are those that were found in `weather_reports/road_weather_stations/`. A directory that is found there
    and is not a member is still a group (`_missing_`), so a group DWD adds is read at once and named here later.
    """

    DD = "DD"
    # DF, LF, SF and XX are no longer listed in the root (2026-12-06), and stay so that the enum loses no member
    DF = "DF"
    ER = "ER"
    FN = "FN"
    HJ = "HJ"
    HL = "HL"
    HS = "HS"
    HV = "HV"
    JA = "JA"
    JH = "JH"
    JO = "JO"
    JS = "JS"
    KA = "KA"
    KK = "KK"
    KM = "KM"
    KO = "KO"
    LF = "LF"
    LH = "LH"
    LV = "LV"
    LW = "LW"
    MC = "MC"
    MK = "MK"
    NC = "NC"
    ND = "ND"
    NI = "NI"
    RB = "RB"
    RH = "RH"
    RP = "RP"
    SD = "SD"
    SF = "SF"
    SH = "SH"
    SP = "SP"
    WW = "WW"
    XX = "XX"

    @classmethod
    def _missing_(cls, value: object) -> DwdRoadStationGroup | None:
        """Give a directory of two capitals that is no member the group it names, and keep it as one."""
        if not (isinstance(value, str) and _GROUP_DIRECTORY.fullmatch(value)):
            return None
        member = object.__new__(cls)
        member._name_ = value
        member._value_ = value
        known = cls._value2member_map_.setdefault(value, member)
        return known if isinstance(known, cls) else None


# the groups that were found temporarily unavailable, or are no longer listed in the root (DF, LF, SF, XX since
# 2026-12-06): a directory with no report is told as a group that may be unavailable
TEMPORARILY_UNAVAILABLE_STATION_GROUPS = [
    DwdRoadStationGroup.DF,
    DwdRoadStationGroup.LF,
    DwdRoadStationGroup.SF,
    DwdRoadStationGroup.XX,
]


#: `pdbufr`'s flat read names every value by its rank in the message -- `#1#airTemperature`, and
#: for a station carrying two road sensors `#1#roadSurfaceTemperature` beside
#: `#2#roadSurfaceTemperature`. The rank is what names the sensor
_RANKED_KEY = re.compile(r"^#(\d+)#(.+)$")

#: the shape `__parse_dwd_road_weather_data` returns, named so that a file holding nothing can be
#: returned in it and still concatenate with the files that hold something
_PARSED_SCHEMA = {
    "station_id": pl.String,
    "timestamp": pl.Datetime(time_zone="UTC"),
    "parameter": pl.String,
    "value": pl.Float64,
    "quality": pl.Float64,
}


#: the station's own verdict on its sensors, BUFR 0 33 005, last descriptor of every road subset.
#: A 30-bit flag table, and BUFR numbers a flag table's bits from the most significant end, so bit
#: n of a 30-bit field is worth `1 << (30 - n)`
QUALITY_FLAG = "qualityInformationAwsData"


def _flag_bit(bit: int) -> int:
    """Give the value bit `bit` of a 30-bit BUFR flag table takes when it is set."""
    return 1 << (30 - bit)


#: bit 1, "no automated meteorological data checks performed" -- the station saying it did not look
#: rather than that it looked and found nothing. 817 of the 1199 subsets measured say this, so it
#: is the ordinary answer and not an exception, and what it means for a reading is that its quality
#: is unknown. Null, then, and not zero
_QUALITY_UNCHECKED = _flag_bit(1)

#: the top bit of a 30-bit flag table, which is how a BUFR flag table says it has nothing to
#: report -- `0 20 021` spells it out as "ALL 30 MISSING VALUE" and this table's entries simply
#: stop at 23, leaving the bit either that marker or undefined. Read as a verdict it would say the
#: station checked and was satisfied, which is the one answer it certainly does not mean
_QUALITY_MISSING = _flag_bit(30)

#: which bit of the flag speaks for which descriptor. The table is the WMO's generic one for an
#: automatic weather station and DWD writes the road quantities into it: bit 7, "ground temperature
#: data suspect", is the one this was verified against -- the four stations carrying it in a
#: network-wide file are exactly the four whose road surface temperature is impossible (65.6 C,
#: 57.8 C, -0.7 C and 0.0 C against an air temperature near 12 C), and no station within 5 K of its
#: own air temperature carries it. The others follow the table's own wording and are not
#: contradicted by the data, though a single dry night cannot confirm them: nothing was reporting a
#: water film to flag, and only one station flagged its dry bulb.
#:
#: `roadSurfaceCondition` and `waterFilmThickness` are deliberately absent, being quantities this
#: table does not name. Not for want of a WMO descriptor for either: the road layout carries them as
#: DWD's own `0 20 241` and `0 13 241`, and a third of the readings -- 2451 of 7317 station reports
#: in one round -- arrive on the WMO template `3 07 102`, which carries both as `0 13 116` and
#: `0 20 138`. The flag table has no bit for them under either descriptor. Its nearest offers are
#: bit 19, "state of ground", which is about bare earth, and bit 21, "water content", which is the
#: moisture in it. Bit 7 shows DWD does write road quantities into the table, but it is mapped here
#: because the data confirms it and not because the wording is close, and neither of those two has
#: anything to confirm it: bit 19 is set nowhere at all, and the 14 stations setting bit 21 reported
#: the same film as everyone else on a dry night. A wrong `0` there would be worse than a null,
#: telling a caller filtering on quality that a suspect reading was checked and found sound
_QUALITY_BITS = {
    "windDirection": 3,
    "windSpeed": 3,
    "maximumWindGustDirection": 3,
    "maximumWindGustSpeed": 3,
    "airTemperature": 4,
    # the table has no dew point. A road station carries one probe for temperature and humidity and
    # computes the dew point from it, so the humidity's verdict is the dew point's too
    "relativeHumidity": 6,
    "dewpointTemperature": 6,
    "roadSurfaceTemperature": 7,
    "horizontalVisibility": 14,
    "precipitationType": 18,
    "totalPrecipitationOrTotalWaterEquivalent": 18,
    "intensityOfPrecipitation": 18,
}


#: a road surface this many kelvin warmer than the air of the same minute, with the sun below `_NIGHT_BELOW_DEGREES`,
#: is no reading (GH-3624). By night a road radiates and cools to the air above it or below, and what it keeps of the
#: day's heat is a few kelvin: of the 62,895 night readings of 722 stations in the 39 hours from 2026-10-29 20:00 to
#: 2026-10-31 11:30 UTC (every group), 99 % lie within 8.6 K above the air. The stations above 20 K are seven, at that
#: difference for all of their night (a surface of 8 to 90 C beside an air of -29 to 10 C: P925, P034, V064, E237,
#: B545, F053 and M080), and the highest of every other station is 19.2 K (M531), so 20 K lies in the one gap the
#: sample has between a station that runs warm and a sensor that reads a different quantity. The rule compares the
#: surface only to the air beside it, so M080, whose *air* is the sensor that is wrong (-16 to -29 C beside a surface
#: of 8 to 13 C), has its good surface nulled too: no neighbour is asked, which one of the two failed is not told. Only
#: an air that DWD's own flag marks suspect is not held against the surface; one stopped at a plausible value
#: (-25.00 C) is. The rule is one-sided: a surface under the air is an ordinary clear night.
_SURFACE_WARMER_THAN_AIR = 20.0

#: the 198.15 K (-75.00 C) that the stopped sensors of station group KM write for days (GH-1917) is no reading: a
#: working sensor spreads across the decimals and this is the same to the hundredth at every station that has it. It
#: lies inside the table of ranges, which is the same for every provider (-90 to 60 C for the air, -90 to 100 C for the
#: road surface), so it is a code of this source
#: and the reader maps it to null, keeping the number as `raw:198.15`, in kelvin as DWD writes it (GH-3681).
#: GH-1917 read it in the road surface temperature of KM/H659 and KM/H438 (2026-09-16); the air is named by the
#: decision of GH-3681. The dew point shows no sign of it, and -30.00 and -25.00 stay with the run rule, being
#: reachable on a German road in winter
_STOPPED_SENSOR = Sentinel("198.15", where=pl.col("parameter").is_in(["airTemperature", "roadSurfaceTemperature"]))

#: and night is the sun more than 6 degrees below the horizon, the end of civil twilight (`sun_elevation` of
#: `model/sun.py`): the day's heat is out of the road by then in the sample (39 of 5,536 readings between -6 and 0
#: degrees are over 20 K, all of them at six of the seven stations above). The line falls at a time that depends on
#: the place and the date, which no hour of the clock can name.
_NIGHT_BELOW_DEGREES = -6.0


def road_rules(latitude: float | None, longitude: float | None) -> tuple[Beside, ...]:
    """Give the relation of a road surface to the air of its minute, which no range can say (GH-3624).

    The surface is no reading by night where it is warmer than the air by `_SURFACE_WARMER_THAN_AIR`; the check is
    ``consistency``, and the air counts only where it is a reading itself: inside its range, and not marked suspect by
    DWD's own flag. A station without a position has no night, so the rule stands aside for it.
    """
    if latitude is None or longitude is None:
        return ()
    night = sun_elevation(pl.col("timestamp"), latitude, longitude).lt(_NIGHT_BELOW_DEGREES)
    return (
        Beside(
            target="temperature_surface",
            partner="temperature_air",
            when=lambda surface, air: night & (surface - air).gt(_SURFACE_WARMER_THAN_AIR),
            partner_plausible=True,
            partner_usable=lambda: pl.col("quality_flags").str.split(",").list.first().ne("1").fill_null(value=True),
        ),
    )


def _quality(flag: pl.Expr, bit: pl.Expr) -> pl.Expr:
    """Read one reading's quality off the station's flag: 1 suspect, 0 checked and not, null unknown.

    Three answers rather than two, because the flag distinguishes a station that checked and found
    nothing wrong from one that did not check. Collapsing those onto zero would report the second
    as a clean bill of health, which is the opposite of what it says.
    """
    unknown = flag.is_null() | bit.is_null() | (flag & _QUALITY_UNCHECKED).gt(0) | (flag & _QUALITY_MISSING).gt(0)
    return (
        pl.when(unknown)
        .then(pl.lit(None, dtype=pl.Float64))
        .when((flag & bit).gt(0))
        .then(pl.lit(1.0))
        .otherwise(pl.lit(0.0))
    )


def _columns_by_rank(columns: Iterable[str], wanted: Collection[str]) -> dict[str, dict[int, str]]:
    """Group a flat read's columns by the descriptor they carry, keyed by rank.

    `#1#roadSurfaceTemperature` and `#2#roadSurfaceTemperature` become one entry holding both, so
    that what replicates can be told from what does not by asking how many ranks it has.
    """
    by_name: dict[str, dict[int, str]] = {}
    for column in columns:
        match = _RANKED_KEY.match(column)
        if not match:
            continue
        rank, name = int(match.group(1)), match.group(2)
        if name in wanted:
            by_name.setdefault(name, {})[rank] = column
    return by_name


def _identity(columns: dict[int, str]) -> pl.Expr:
    """Read a key that identifies a reading -- its station, or one part of its minute.

    Rank 1 is not promised. A key absent from a file's first subset and present in a later one is
    numbered from where it appears, and a file whose messages do not agree on their structure --
    which is every road file, and what the read's own warning is about -- can carry one subset's
    station at `#1#` and the next one's at `#2#`. Taken from the lowest rank alone, every subset
    numbered otherwise loses its station and is dropped for having none.

    Coalesced instead, because these occur once per subset: whichever rank a row carries it at is
    the one it has, and there is no second value for the coalesce to choose wrongly between.
    """
    return pl.coalesce([pl.col(column) for _rank, column in sorted(columns.items())])


def _station_ids_of_report(content: bytes) -> list[str]:
    """Give the ids of the stations that one road report holds a subset of, each once, in the order of the file.

    The id is `shortStationName`, a field of five characters that some groups fill from the left and `FN` from the
    right (`' V164'`), so it is stripped here and in `values`, or the station would be told by two names.

    Decoding is what a station list costs (about 13 ms of a report, 300 reports), so the ids are kept in process, by
    the digest of the report's bytes: a report never changes under its name, and a name that did would be another
    digest, so a stale answer is not possible (and a test that serves other bytes under a name is not served the ids
    of the bytes before). At most `_REPORT_IDS_KEPT` reports are kept, the longest unused one going first.
    """
    key = hashlib.blake2b(content, digest_size=16).digest()
    with _REPORT_IDS_LOCK:
        known = _REPORT_IDS.get(key)
        if known is not None:
            _REPORT_IDS.move_to_end(key)
            return list(known)
    ids = _decode_station_ids(content)
    with _REPORT_IDS_LOCK:
        _REPORT_IDS[key] = tuple(ids)
        while len(_REPORT_IDS) > _REPORT_IDS_KEPT:
            _REPORT_IDS.popitem(last=False)
    return ids


def _decode_station_ids(content: bytes) -> list[str]:
    """Decode the `shortStationName` of each subset of a report, and nothing else of it (twice as fast as all)."""
    import pdbufr  # noqa: PLC0415

    with bufr_file(content) as path:
        # pdbufr leaves `read_bufr` out of its namespace where its reader cannot import (the ignore below)
        df = pdbufr.read_bufr(path, columns=["shortStationName"])  # ty: ignore[possibly-missing-attribute]
    if df.empty or "shortStationName" not in df.columns:
        return []
    ids = pl.from_pandas(df).get_column("shortStationName").cast(pl.String).str.strip_chars()
    return ids.filter(ids.str.len_chars() > 0).unique(maintain_order=True).to_list()


def _is_dated(url: str) -> bool:
    """Tell a dated report of a group from its `LATEST`."""
    return "_LATEST-" not in url.rsplit("/", 1)[-1]


def _newest_reports(urls: list[str], count: int = _REPORTS_PER_GROUP) -> list[str]:
    """Give the `count` newest dated reports of each family of files in a group directory's listing.

    `LATEST` is the newest dated file again (its bytes are those of it: read on 2026-12-06 for `KK`, both families of
    `FN` and `SD`), so it adds nothing where there is a dated file, and the dated files are what is wanted: they never
    change. A family with no dated file gives its `LATEST`. The families are told by the name (`DWFN` and `DWNB` are
    two of `FN`), a name that is none (a file of another kind) is left out.
    """
    latest: dict[tuple[str, str], str] = {}
    dated: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for url in urls:
        match = _REPORT_NAME.match(url.rsplit("/", 1)[-1])
        if match is None:
            continue
        key = (match["family"], match["state"])
        if match["stamp"] is None:
            latest[key] = url
        else:
            dated.setdefault(key, []).append((match["stamp"], url))
    chosen: list[str] = []
    for key in sorted({*latest, *dated}):
        if key in dated:
            chosen.extend(url for _stamp, url in sorted(dated[key])[-count:])
        else:
            chosen.append(latest[key])
    return chosen


def _contested(columns: dict[int, str]) -> pl.Expr:
    """Whether more than one road sensor reported this descriptor for the row.

    Contested is the only case that needs deciding, and two sensors reporting the same number are
    not deciding anything: of the 36 readings one populated group's file reports twice, 25 are
    identical to the one kept. Counted as contests they would inflate what the log says was
    dropped, and credit a sensor in the choice below for settling a question nobody asked.

    Two sensors reporting different quantities are not a contest either -- the whole of the DD
    group, where one carries the surface temperature and the other the surface condition -- and
    taking both composes a row the way every row in this library is composed, out of the several
    instruments a station is fitted with.
    """
    # cast, as the readings themselves are: a descriptor no subset of the file carries comes back
    # from pandas as a column of nulls typed as strings, and coalescing that beside a float column
    # makes both strings, which will not compare
    order = [pl.col(column).cast(pl.Float64) for _rank, column in sorted(columns.items())]
    reported = pl.sum_horizontal([column.is_not_null().cast(pl.Int32) for column in order])
    # more than one reading, and not all of them the same
    first = pl.coalesce(order)
    differs = pl.any_horizontal([column.ne(first) for column in order])
    return reported.gt(1) & differs.fill_null(value=False)


def _sensor_choice(replicated: dict[str, dict[int, str]], ranks: list[int]) -> pl.Expr:
    """Name the sensor a row is answered from: most contests settled, then most reported.

    Two questions in one order. First, which sensor settles the most of what this row has twice --
    a sensor carrying nothing contested cannot answer a contest, and counting everything it does
    carry would let it win one. Then, among sensors that settle as many, which reported the most
    altogether: where two both answer one contest and only one of them also took a temperature, the
    fuller sensor gives a row that is wholly its own, where the other leaves a reading to be
    fetched from elsewhere.

    The two are weighed as one score rather than in sequence, a contest being worth more than the
    four quantities a sensor can report, so that no amount of the second outweighs the first.

    The first sensor on a tie, which is the ordinary case -- two sensors fitted alike report the
    same three quantities, so neither count separates them and the order DWD encodes them in is the
    only thing left. Arbitrary between the two, but fixed: the same file parses the same way twice,
    and the reading that is dropped is named in the log rather than lost quietly. Fixed within a
    row, that is, and not across them: a station with three sensors can be answered from one at
    noon and another at a quarter past, which a caller reading a series should know.
    """
    contested = {name: _contested(columns) for name, columns in replicated.items()}
    # more than any count of reported quantities can reach, so a contest settled always outweighs
    # a quantity merely reported
    if not replicated or not ranks:
        # nothing in this file is reported twice, so there is no sensor to name
        return pl.lit(None, dtype=pl.Int32)
    contest_weight = len(replicated) + 1
    scores = []
    for rank in ranks:
        mine = [(name, columns[rank]) for name, columns in replicated.items() if rank in columns]
        settles = pl.sum_horizontal(
            [pl.when(contested[name] & pl.col(column).is_not_null()).then(1).otherwise(0) for name, column in mine]
            or [pl.lit(0, dtype=pl.Int32)],
        )
        reported = pl.sum_horizontal(
            [pl.col(column).is_not_null().cast(pl.Int32) for _name, column in mine] or [pl.lit(0, dtype=pl.Int32)],
        )
        scores.append(settles * contest_weight + reported)
    # the best score, then the first rank holding it. Written as one horizontal maximum and a
    # coalesce rather than as a running maximum: carrying the winner so far from rank to rank
    # names it twice per step, once to compare against and once to keep, so the expression doubles
    # with every sensor -- 0.02s to build and run for two of them, 0.14 for four, 13.5 for eight,
    # where a station fitted with eight makes every file of its group pay that. Stations with four
    # are already published
    best = pl.max_horizontal(scores)
    return pl.coalesce(
        [
            pl.when(score.eq(best) & best.gt(0)).then(pl.lit(rank, dtype=pl.Int32))
            for rank, score in zip(ranks, scores, strict=True)
        ],
    )


def _reading(name: str, columns: dict[int, str], chosen: pl.Expr) -> pl.Expr:
    """One descriptor's value for a row.

    From the chosen sensor wherever that sensor reported it, so that what the row has twice is
    settled once and it does not pair one sensor's surface temperature against another's surface
    condition. Where the chosen sensor reported nothing, the first sensor that did stands instead:
    that is the whole of a row with nothing contested, and it is also the only answer left where
    three sensors contest different quantities and the one settling this row's contests never took
    this reading. So the row is one sensor's wherever the question arose, and not a promise that
    every number in it came from the same instrument.
    """
    if not columns:
        return pl.lit(None, dtype=pl.Float64).alias(name)
    if len(columns) == 1:
        return pl.col(next(iter(columns.values()))).cast(pl.Float64).alias(name)
    order = sorted(columns.items())
    from_chosen = pl.coalesce(
        [pl.when(chosen.eq(rank)).then(pl.col(column).cast(pl.Float64)) for rank, column in order]
    )
    as_reported = pl.coalesce([pl.col(column).cast(pl.Float64) for _, column in order])
    # the chosen sensor's reading, falling back to the first that reported one. The fallback is
    # what answers a row with nothing contested, `chosen` being null there and the first reading
    # the only one. It also answers the case that row cannot: with three sensors, the one carrying
    # this row's contests need not carry this descriptor at all, and then there is nothing of the
    # chosen sensor's to pair against -- which is not a reason to lose the reading, only a reason
    # it cannot come from the chosen sensor
    return pl.coalesce([from_chosen, as_reported]).alias(name)


def _flag(columns: dict[int, str]) -> pl.Expr:
    """Take the station's quality flag for the row, as an integer to read bits out of.

    A file whose stations carry no flag at all has no column for it, which is the same to a caller
    as a station that carried one and left it empty: nothing is known about the reading either way.
    """
    if not columns:
        return pl.lit(None, dtype=pl.Int64).alias("_flag")
    return _identity(columns).cast(pl.Int64).alias("_flag")


def _one_row_per_reading(rows: pl.DataFrame, source: str) -> pl.DataFrame:
    """Keep a station and minute to one row, folding a repeat onto the readings it is missing.

    A road file holds one subset per station -- 1199 subsets of fifteen groups, and not one station
    twice -- so this ordinarily does nothing but ask. What it guards is the file that does: the
    batched read folded a station-minute with `first`, which prefers a reading to a null, where one
    row per subset leaves two rows for the caller and the deduplication every provider passes
    through afterwards keeps whichever came first, null or not. A repeat would then cost the
    reading rather than the duplicate, quietly, on the way out.

    Asked with a count rather than answered with a fold, the fold being the per-file cost this
    parse was rewritten to drop and a repeat being something no published file has yet done.
    """
    keys = ["station_id", "timestamp"]
    if rows.height == rows.select(keys).n_unique():
        return rows
    log.warning(
        f"{source} reports {rows.height - rows.select(keys).n_unique()} station-minutes more than "
        f"once, which no road file has been seen to do; folding each onto the first reading of it",
    )
    return rows.group_by(keys, maintain_order=True).agg(pl.exclude(keys).drop_nulls().first())


def _kept_rank(columns: dict[int, str], chosen: pl.Expr) -> pl.Expr:
    """Which sensor a descriptor's reading comes from, mirroring `_reading`'s own answer."""
    order = sorted(columns.items())
    from_chosen = pl.coalesce(
        [
            pl.when(chosen.eq(rank) & pl.col(column).is_not_null()).then(pl.lit(rank, dtype=pl.Int32))
            for rank, column in order
        ],
    )
    as_reported = pl.coalesce(
        [pl.when(pl.col(column).is_not_null()).then(pl.lit(rank, dtype=pl.Int32)) for rank, column in order],
    )
    return pl.coalesce([from_chosen, as_reported])


def _log_dropped_sensors(
    df: pl.DataFrame,
    ranked: dict[str, dict[int, str]],
    replicated: dict[str, dict[int, str]],
    *,
    ranks: list[int],
    chosen: pl.Expr,
    source: str,
) -> None:
    """Say which stations reported one quantity from two road sensors, and how much went.

    At debug, because it is per file and routine -- a tenth of the stations of a populated group
    carry a second sensor, so a month of road data is thousands of these and the CLI logs at info.
    What the choice is and why is in `__parse_dwd_road_weather_data` and in GH-1908, which is where
    someone would look; this is for the run where they want to know which stations, and when.
    """
    contested = {name: _contested(columns) for name, columns in replicated.items()}
    # against the rank the reading actually comes from, which is not always the chosen sensor:
    # where that sensor did not report a descriptor, `_reading` falls back to the first that did,
    # and counting every rank but the chosen one called that fallback lost while it was being kept
    kept = {name: _kept_rank(columns, chosen) for name, columns in replicated.items()}
    lost = pl.sum_horizontal(
        [
            pl.when(contested[name] & pl.col(columns[rank]).is_not_null() & kept[name].ne(rank)).then(1).otherwise(0)
            for name, columns in replicated.items()
            for rank in ranks
            if rank in columns
        ],
    )
    dropped = df.select(
        _identity(ranked["shortStationName"]).cast(pl.String).alias("station"),
        lost.alias("lost"),
    ).filter(pl.col("lost").gt(0) & pl.col("station").is_not_null())
    if dropped.is_empty():
        return
    # distinct stations: a file carries one minute today, so a row is a station -- but the fold
    # above exists because one need not, and then this counted station-minutes and could name the
    # same station twice in the sample
    stations = sorted(dropped.get_column("station").unique().to_list())
    log.debug(
        f"{source}: {len(stations)} stations reported the same quantity from more than one road "
        f"sensor ({', '.join(stations[:5])}{', ...' if len(stations) > 5 else ''}); answered from "
        f"the one carrying most of {', '.join(sorted(replicated))}, dropping "
        f"{dropped.get_column('lost').sum()} readings from the others (GH-1908)",
    )


class DwdRoadValues(TimeseriesValues[DatasetModel]):
    """Values class for DWD road weather data."""

    def __post_init__(self) -> None:
        """Post-initialization of the DwdRoadValues class."""
        super().__post_init__()
        # asked here so the answer comes back with the request rather than out of the middle of a
        # parse. It used to call `ensure_pdbufr()` and throw the answer away, which guarded nothing
        require_bufr("DWD road weather data")
        # the group parsed for the station asked about before this one, and the key it answers for.
        # See `_collect_data_by_station_group`
        # and why a file of the group was let go, if one was, which is every station of it is told again
        self._group_cache: tuple[tuple[str, tuple[str, ...]], pl.DataFrame, tuple[SkipCause, ...]] | None = None

    def _plausibility_rules(self, station_id: str, dataset: DatasetModel) -> tuple[Rule, ...]:  # noqa: ARG002
        """Give the relation of the road surface to the air at night, where the station has a position."""
        stations = getattr(self._sr, "df", None)
        if stations is None:
            return ()
        station = stations.filter(pl.col("station_id").eq(station_id))
        if station.is_empty():
            return ()
        return road_rules(*station.select("latitude", "longitude").row(0))

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel,
    ) -> pl.DataFrame:
        """Collect data from DWD Road Weather stations."""
        station = self._sr.df.filter(pl.col("station_id").eq(station_id))
        station_group = DwdRoadStationGroup(station.get_column("station_group").item())
        # the dataset is `grouped`: it is collected whole, the air temperature with the road surface, and the core
        # leaves out what was not asked for
        parameters = list(parameter_or_dataset)
        df = self._collect_data_by_station_group(station_group, parameters)
        # the group may have published no file for the window, or only files holding nothing: `df` is then a frame of
        # no readings but with the columns, so the filter has a station id to look for. The core makes of any frame
        # without a row the empty long form, and writes `station_id`, `resolution` and `dataset` itself
        df = df.filter(pl.col("station_id").eq(station_id))
        # the date DWD wrote the file of a reading travels with it (`_note_files_with_rows`, GH-2567)
        if UPDATED not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=pl.Datetime("us", "UTC")).alias(UPDATED))
        # no range, no stuck run and no relation between the surface and the air is judged here: the readings go
        # to the core as DWD wrote them (`model/judge.py`), DWD's own 0 / 1 verdict (see `_quality`) being the flag. The
        # one thing mapped is the code of a stopped sensor, the 198.15 K (`_STOPPED_SENSOR`)
        value, raw = null_sentinels(pl.col("value"), _STOPPED_SENSOR, text=False)
        df = df.select(
            "parameter",
            "timestamp",
            value.alias("value"),
            join_quality_flags(pl.col("quality").cast(pl.Int8), raw=raw),
            UPDATED,
        )
        return self._note_files_with_rows(df, parameter_or_dataset)

    def _create_file_index_for_dwd_road_weather_station(
        self,
        road_weather_station_group: DwdRoadStationGroup,
    ) -> pl.DataFrame:
        """Create a file index for DWD Road Weather stations."""
        files = list_remote_files_fsspec(
            reduce(
                urljoin,
                [
                    "https://opendata.dwd.de/weather/weather_reports/road_weather_stations/",
                    road_weather_station_group.value,
                ],
            ),
            settings=self._sr.settings,
        )
        df = (
            pl.DataFrame({"filename": files}, schema={"filename": pl.String})
            .with_columns(
                pl.col("filename").str.split("/").list.last().alias("name"),
            )
            .with_columns(
                pl.col("name")
                .str.extract(DATE_REGEX, 1)
                # not strict: ten digits are not necessarily a date, and `26091319ZZ` or `2699999999`
                # would raise here and take the request with it. A match that will not parse becomes a
                # null and is dropped below beside the entries that never matched -- one rule for what
                # counts as a file, rather than a crash for one kind of not-a-file and a drop for the
                # other
                .str.to_datetime("%y%m%d%H%M", time_zone="UTC", strict=False)
                .alias("timestamp"),
            )
        )
        # what is dropped below and expected to be: the listing of a group that exists and holds
        # nothing is the group itself, which comes back named for the group or not named at all
        # depending on whether the URL it was asked for ended in a slash, and each family a group
        # publishes under keeps a `LATEST` alias duplicating its newest file -- FN publishes two,
        # under `DWFN` and `DWNB`. Left in, either is downloaded and handed to the reader as
        # though it were a file
        expected = pl.col("name").is_in(["", road_weather_station_group.value]) | pl.col("name").str.contains("LATEST")
        unreadable = df.filter(pl.col("timestamp").is_null() & ~expected).get_column("name").to_list()
        if unreadable:
            # a name the index cannot read, which is asked of every listing rather than only of one
            # that came back empty: a group publishing under two families loses half its readings
            # when one of them is renamed, and the drop is as quiet as the alias's -- so the
            # request would simply return less, with nothing said anywhere
            log.warning(
                f"{len(unreadable)} of {df.height} entries listed for "
                f"{road_weather_station_group.value} carry no timestamp the file index reads "
                f"({', '.join(sorted(unreadable)[:3])}); the file names may have changed",
            )
        df = df.drop_nulls("timestamp")
        if df.is_empty():
            log.info(f"No files found for {road_weather_station_group.value}.")
            if road_weather_station_group in TEMPORARILY_UNAVAILABLE_STATION_GROUPS:
                log.info(f"Station group {road_weather_station_group.value} may be temporarily unavailable.")
        return df

    def _collect_data_by_station_group(
        self,
        road_weather_station_group: DwdRoadStationGroup,
        parameters: list[ParameterModel],
    ) -> pl.DataFrame:
        """Collect data from DWD Road Weather stations, once per group rather than per station.

        A road file holds a whole station group, where the collection above it asks for one station
        at a time -- so every file of a group was read, decoded and built into a frame once per
        station of that group, and all but one station's rows thrown away each time. Three stations
        of one group over two hours parsed nine files twenty-seven times. The files themselves come
        from the cache; what was repeated is the BUFR decode, which is the expensive half.

        One group is kept, not all of them. Stations arrive in group order -- 1653 of them across 19
        groups change group 21 times -- so holding the last is worth almost exactly what holding
        every one would be, 22 parses against 19, and it bounds what this keeps to a single group's
        readings rather than to every group a request touches. A month of one group is some
        thirteen million rows, so that difference is the whole of whether a wide request fits in
        memory.

        Keyed by the parameters as well as the group: a caller asking for two datasets would
        otherwise be answered for the second from a frame parsed for the first.
        """
        key = (road_weather_station_group.value, tuple(parameter.name_original for parameter in parameters))
        if self._group_cache is not None and self._group_cache[0] == key:
            # a file of the group that was let go is every station's of it, not only the first one's
            for cause in self._group_cache[2]:
                note_skipped_download(cause)
            return self._group_cache[1]
        let_go: list[SkipCause] = []
        with collecting(lambda _whole_request, cause: let_go.append(cause)):
            df = self.__collect_data_by_station_group(road_weather_station_group, parameters)
        causes = tuple(dict.fromkeys(let_go))
        for cause in causes:
            note_skipped_download(cause)
        self._group_cache = (key, df, causes)
        return df

    def __collect_data_by_station_group(
        self,
        road_weather_station_group: DwdRoadStationGroup,
        parameters: list[ParameterModel],
    ) -> pl.DataFrame:
        """Read every file the group published for the window."""
        df_files = self._create_file_index_for_dwd_road_weather_station(road_weather_station_group)
        if self._sr.start:
            df_files = df_files.filter(
                pl.col("timestamp").is_between(self._sr.start, self._sr.end),
            )
        remote_files = df_files.get_column("filename").to_list()
        files = download_files(
            urls=remote_files,
            cache_dir=self._sr.settings.cache_dir,
            ttl=CacheExpiry.TWELVE_HOURS,
            client_kwargs=self._sr.settings.fsspec_client_kwargs,
            cache_disable=self._sr.settings.cache_disable,
            use_certifi=self._sr.settings.use_certifi,
        )
        # a failed download carries its exception and no bytes, so the size filter below would drop it
        # as it drops an empty file, and a group whose every download failed -- a 403, a timeout --
        # would read as a group with nothing published
        failed = [file for file in files if isinstance(file.content, Exception)]
        # a lost connection is no gap in a window: the readings of the files that arrived would be
        # handed back as if they were the window's (GH-2640)
        # nor is a rate limit a gap: the files after it would meet it too, and the group would be answered from the ones
        # that came in before it
        for file in failed:
            if file.is_no_internet_error or file.is_rate_limited:
                file.raise_if_exception()
        if failed and len(failed) == len(files):
            # a 404 is a file DWD has withdrawn since the listing was read, which is warned about
            # below; any other failure is raised when every file of the group failed
            for file in failed:
                if file.status != HTTPStatus.NOT_FOUND:
                    file.raise_if_exception()
        if failed:
            # the readings of the files that arrived are returned, and those of the others are
            # missing: a gap in the window, which can also keep a stuck sensor below the count of
            # readings that marks it
            for cause in dict.fromkeys(file.skip_cause for file in failed):
                note_skipped_download(cause)
            log.warning(
                f"{len(failed)} of {len(files)} files of {road_weather_station_group.value} could not be "
                f"downloaded and their readings are missing (first: {failed[0].filename}, "
                f"{type(failed[0].content).__name__})",
            )
        return self._parse_dwd_road_weather_data(files, parameters)

    def _parse_dwd_road_weather_data(
        self,
        files: list[File],
        parameters: list[ParameterModel],
    ) -> pl.DataFrame:
        """Parse the road weather station data from the files that arrived and returns a DataFrame.

        A file that is no BUFR file (an error page, a body with nothing in it) would be decoded to no readings, and one
        that is cut short fails in ecCodes: either is dropped from the cache and said to be missing, and where no other
        file of the group could be read it is the source that failed (GH-5315).
        """
        data = []
        broken: list[File] = []
        failure: Exception | None = None
        for file in files:
            if isinstance(file.content, Exception):
                continue
            # files may be empty, see https://github.com/earthobservations/wetterdienst/issues/1526
            # -> those files had only 142 bytes
            # -> skip empty files with equal or less size, but for a page, which is none
            content = file.content.getvalue()
            is_page = content.lstrip().startswith(b"<")
            if 0 < file.nbytes <= _EMPTY_REPORT_BYTES and not is_page:
                continue
            if is_page or b"BUFR" not in content:
                broken.append(file)
                continue
            try:
                df = self.__parse_dwd_road_weather_data(file, parameters)
            except Exception as error:
                if type(error).__name__ not in _BROKEN_FILE_ERRORS:
                    raise
                failure = failure or error
                broken.append(file)
                continue
            # the date DWD wrote a file travels with its readings (`_note_files_with_rows`, GH-2567)
            data.append(df.with_columns(pl.lit(file.last_modified, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)))
        if broken:
            self._drop_broken_files(broken, failure, listed=len(files), others=len(data))
        if not data:
            return pl.DataFrame(schema=_PARSED_SCHEMA)
        return pl.concat(data)

    @staticmethod
    def _drop_broken_files(broken: list[File], failure: Exception | None, *, listed: int, others: int) -> None:
        """Drop the copies of files that are no readable BUFR file, and raise where no other file could be read."""
        error = _UnreadableBodyError(_without_url_secrets(broken[0].url), "what arrived is no readable BUFR file")
        for file in broken:
            drop_unreadable_download(error, file=file)
        if not others:
            raise error from failure
        note_skipped_download(SkipCause.UNPARSEABLE if failure else SkipCause.MAINTENANCE)
        reason = f" ({type(failure).__name__})" if failure else ""
        log.warning(f"{len(broken)} of {listed} road weather files are left out{reason}: {error}")

    @staticmethod
    def __parse_dwd_road_weather_data(
        file: File,
        parameters: list[ParameterModel],
    ) -> pl.DataFrame:
        """Read one road file as one row per station, minute and parameter.

        A road file holds one subset per station -- 1199 subsets across fifteen groups, and no
        station appeared in two of them -- and the road sensors sit inside that subset as a delayed
        replication: `1 09 000` and `0 31 001` wrapping `positionOfRoadSensors`,
        `roadSurfaceTemperature`, the sub-surface temperatures at their depths, `waterFilmThickness`
        and `roadSurfaceCondition`. A station with two sensors carries that group twice, and one
        with four carries it four times.

        Read flat, the replication comes back as the rank on the key -- `#1#roadSurfaceTemperature`
        beside `#2#roadSurfaceTemperature` -- and the rank is what names the sensor. Nothing else
        does: `positionOfRoadSensors` reads 0 or missing in all 1199 subsets, and `road_sector` is
        in the station index, one row per station, so it says where the station is rather than
        which of its sensors spoke.

        So only what is inside that replication can arrive twice. Of the fourteen descriptors this
        dataset maps, three do -- the surface temperature, the surface condition and the water film
        -- and the other eleven, air temperature and dew point and humidity and visibility and the
        wind and the precipitation among them, are outside it and come once per station. A row can
        therefore never hold one sensor's air temperature beside another's road surface temperature,
        there being only ever one air temperature to hold.

        Two sensors are two things, and which of the two a station is doing can be read off what
        they reported. Where they carry the same quantity they are measuring one road twice, from
        different points of it. They mostly agree closely -- of 75 stations whose sensors both
        reported a surface temperature, the median disagreement was 0.3 K and 97 in 100 were inside
        3 K -- so which one answers rarely changes the reading. Two of the 75 were nothing like
        that, at 22 K and 18 K, and both were a broken sensor rather than a property of the road:
        one stuck at 273.14 K for a whole day of readings, the other running some 22 K hot while
        keeping a normal daily swing. The network carries such readings at about one station in
        forty, on stations with one sensor as much as two, and none of that is decided here: a
        sensor has to be chosen, everything contested is then taken from that one so the row is a
        road rather than an average of two, and where the two disagree wildly the choice is the
        rank order and nothing better. The choice of sensor judges nothing: a reading is judged by the core
        (`model/judge.py`, `road_rules`), and marked suspect by DWD's flag.

        Where they carry different quantities they are two instruments of one installation -- the
        whole of the DD group, where the first sensor holds the surface temperature and the second
        the surface condition, for 24 of its 25 stations. Nothing is contested there, so both are
        kept: composing that row is what this library does with every station, whose air temperature
        and wind and humidity are three instruments already.

        What is dropped is only ever a reading that a station reported twice and differently, which
        is 11 of a populated group's file -- the same file reports 36 twice, and 25 of those are
        the same number arriving again, which decides nothing and loses nothing. Each is named in
        the log. Keeping the ones that differ would want an axis this frame has not got, GH-1908.
        """
        import pdbufr  # noqa: PLC0415

        parameter_names = [parameter.name_original for parameter in parameters]
        if isinstance(file.content, Exception):
            raise file.content
        with bufr_file(file.content.read()) as path:
            # pdbufr warns here that the file's subsets do not all carry the same keys, which for
            # this network is every file -- road stations are fitted differently, so one carries a
            # second sensor where the next does not. It warns about the column order it returns
            # them in, and nothing below reads a column by position. It is left to reach the caller
            # rather than filtered: Python shows it once per process whatever the request asks for,
            # and suppressing it means a filter in the process's global warning filters, which
            # would go on suppressing the same warning for anything else reading BUFR alongside it.
            # The eccodes version advice is filtered because it is given once, on import, and a
            # filter left after that hides nothing else unless gribapi is imported afresh; see
            # `quiet_eccodes_version_advice`
            #
            # "data", so the read returns the message's values and not its header too: the
            # twenty-one header keys of a road file are read, converted and dropped again, being
            # none of the fourteen this parse is after
            #
            # and every data key rather than the fourteen: flat, a read that names its columns
            # returns the first rank of each and drops the rest, which is the sensor thrown away
            # before anything can choose between them
            # "data", so the read returns the message's values and not its header too: the
            # twenty-one header keys of a road file are read, converted and dropped again, being
            # none of the fourteen this parse is after
            #
            # and every data key rather than the fourteen: flat, a read that names its columns
            # returns the first rank of each and drops the rest, which is the sensor thrown away
            # before anything can choose between them
            # as above: `pdbufr.read_bufr` is there where its reader imports, which a checker cannot know
            df = pdbufr.read_bufr(path, "data", flat=True)  # ty: ignore[possibly-missing-attribute]
        ranked = _columns_by_rank(df.columns, {*TIME_COLUMNS, "shortStationName", QUALITY_FLAG, *parameter_names})
        # a file whose messages decode to no subsets comes back with no columns at all, and one
        # that decodes to subsets carrying no station is as unreadable. Either is nothing to
        # answer with rather than something to fail on -- the group published, and what it
        # published held no readings
        if df.empty or not {"shortStationName", *TIME_COLUMNS} <= ranked.keys():
            log.info(f"{file.url} holds no readings")
            return pl.DataFrame(schema=_PARSED_SCHEMA)
        df = pl.from_pandas(df)
        replicated = {name: columns for name, columns in ranked.items() if name in parameter_names and len(columns) > 1}
        ranks = sorted({rank for columns in replicated.values() for rank in columns})
        chosen = _sensor_choice(replicated, ranks)
        if replicated:
            # worked out once and held as a column, rather than handed on as an expression for
            # every reading and every log term to carry a copy of. The choice names each rank's
            # score, so re-embedding it once per rank per descriptor cubes it: eight sensors cost
            # 1.2s a file that way against 0.05 held as a column, and the cost falls on every file
            # of the group, not only on the station fitted with them
            df = df.with_columns(_chosen=chosen)
            chosen = pl.col("_chosen")
        if replicated and log.isEnabledFor(logging.DEBUG):
            _log_dropped_sensors(df, ranked, replicated, ranks=ranks, chosen=chosen, source=file.url)
        rows = (
            df.select(
                # stripped, as the station list has it: `FN` pads an id of four characters to the left (`' V164'`)
                _identity(ranked["shortStationName"]).cast(pl.String).str.strip_chars().alias("station_id"),
                pl.concat_str(
                    exprs=[
                        # through `Int64` rather than straight to `String`: a subset that carries
                        # no minute makes the whole of pandas' column a float, and 2026 written as
                        # a float is "2026.0", which takes the timestamp of every station in the
                        # file with it. Not strict, so a key that is somehow not a whole number is
                        # a null date and one dropped reading rather than a failed request
                        _identity(ranked[name])
                        .cast(pl.Int64, strict=False)
                        .cast(pl.String)
                        .str.pad_start(4 if name == "year" else 2, "0")
                        for name in TIME_COLUMNS
                    ],
                )
                .str.to_datetime("%Y%m%d%H%M", time_zone="UTC")
                .alias("timestamp"),
                # the station's verdict on its own sensors, carried through the unpivot so that
                # each reading can be told apart from the others it was reported beside. Outside
                # the sensor replication, so one per station and minute however many sensors it has
                _flag(ranked.get(QUALITY_FLAG, {})),
                # a descriptor no subset in the file carries is not a column of the read at all,
                # and is null here for the same reason a station that did not report it is: absent
                # and unreported are the same thing to a caller
                *(_reading(name, ranked.get(name, {}), chosen) for name in parameter_names),
            )
            # what the read no longer filters: required of nothing but its own structure, a subset
            # that names no station or no minute arrives like any other, and there is nowhere to
            # put a reading that does not say where or when it was taken
            .filter(pl.col("station_id").is_not_null() & pl.col("timestamp").is_not_null())
        )
        return (
            _one_row_per_reading(rows, file.url)
            .unpivot(
                index=["station_id", "timestamp", "_flag"],
                variable_name="parameter",
                value_name="value",
            )
            .with_columns(
                # only where there is a reading to judge: a station that checked its sensors and
                # found nothing wrong says nothing about the twelve quantities it does not report,
                # and answering 0 for those reads as "checked, not suspect"
                pl.when(pl.col("value").is_not_null())
                .then(
                    _quality(
                        pl.col("_flag"),
                        # the bit that speaks for this reading, which for a descriptor the flag table
                        # has no entry for is none at all
                        pl.col("parameter").replace_strict(
                            {name: _flag_bit(bit) for name, bit in _QUALITY_BITS.items()},
                            default=None,
                            return_dtype=pl.Int64,
                        ),
                    ),
                )
                .alias("quality"),
            )
            .drop("_flag")
        )


@dataclass(kw_only=True)
class DwdRoadRequest(TimeseriesRequest):
    """Request class for DWD road weather data."""

    metadata = DwdRoadMetadata
    _values = DwdRoadValues

    _base_columns: ClassVar = (
        *TimeseriesRequest._base_columns,  # noqa: SLF001
        "station_group",
        "road_name",
        "road_sector",
        "road_type",
        "road_surface_type",
        "road_surroundings_type",
    )
    _endpoint = (
        "https://www.dwd.de/DE/leistungen/opendata/help/stationen/sws_stations_xls.xlsx?__blob=publicationFile&v=11"
    )
    # the layout of the sheet `Tabelle1`, which DWD published until 2026-12-03 and again since 2026-12-07. It has the
    # station's group and a flag for one out of operation (GH-4633, GH-4644)
    _column_mapping: ClassVar = {
        "Kennung": "station_id",
        "GMA-Name": "name",
        "Bundesland  ": "region",
        "Straße / Fahrtrichtung": "road_name",
        "Strecken-kilometer 100 m": "road_sector",
        """Streckentyp (Register "Typen")""": "road_type",
        """Streckenlage (Register "Typen")""": "road_surroundings_type",
        """Streckenbelag (Register "Typen")""": "road_surface_type",
        "Breite (Dezimalangabe)": "latitude",
        "Länge (Dezimalangabe)": "longitude",
        "Höhe in m über NN": "elevation",
        "GDS-Verzeichnis": "station_group",
        "außer Betrieb (gemeldet)": "has_file",
    }
    # the layout of the sheet `Gesamt` of the workbook DWD published on 2026-12-04. It has no group (taken from the
    # latest report of each group directory, `_station_groups`), no flag for a station out of operation, no
    # `Streckenlage` and no kilometre: `road_surroundings_type` and `road_sector` are null. Its coordinates are
    # written with a decimal point or a comma, row by row. The sheet `Export` of the same workbook has a copy of the
    # `Tabelle1` header as its first row and no `Streckenbelag`, so it is not taken for it
    _column_mapping_gesamt: ClassVar = {
        "Kennung": "station_id",
        "Name": "name",
        "Bundesland  ": "region",
        "Straße / Fahrtrichtung": "road_name",
        "Streckentyp": "road_type",
        "Streckenbelag": "road_surface_type",
        "Breite": "latitude",
        "Länge": "longitude",
        "Höhe": "elevation",
    }
    # the dtypes of the columns the stations schema does not have: the sheet is read as text, and the codes of the
    # road, which are the network's own columns, are the numbers in it
    _dtypes: ClassVar = {
        "road_name": pl.String,
        "road_sector": pl.Utf8,
        "road_type": pl.Int64,
        "road_surroundings_type": pl.Int64,
        "road_surface_type": pl.Int64,
        "station_group": pl.Utf8,
        "has_file": pl.Utf8,
    }

    def _station_sheet(self, workbook: BytesIO) -> tuple[pl.DataFrame, dict[str, str]]:
        """Give the sheet of the workbook that holds the stations, whatever DWD calls it, and its column mapping.

        DWD has named it `Tabelle1`, and a rename of the sheet (GH-4633) took the network down, so the sheet is the
        first one whose header has every column of one of the two layouts, the 2026-12-04 layout first, then
        `Tabelle1` (published until 2026-12-03 and again since 2026-12-07). A workbook with no such sheet is a
        `MetaFileFormatError` that names the sheets and the columns that are missing from the nearest of them.
        """
        # a sheet with nothing in it (a legend that was cleared) is a frame with no column, not an error
        sheets = pl.read_excel(source=workbook, sheet_id=0, infer_schema_length=0, raise_if_empty=False)
        layouts = (self._column_mapping_gesamt, self._column_mapping)
        for layout in layouts:
            for sheet in sheets.values():
                if set(layout) <= set(sheet.columns):
                    return sheet, layout
        msg = f"the workbook of the road weather stations has no sheet with the expected header: sheets {list(sheets)}"
        if sheets:
            nearest_name, nearest, layout = max(
                ((name, sheet, layout) for name, sheet in sheets.items() for layout in layouts),
                key=lambda item: len(set(item[2]) & set(item[1].columns)),
            )
            missing = [column for column in layout if column not in nearest.columns]
            msg += f"; the nearest, {nearest_name!r}, lacks the columns {missing}"
        raise MetaFileFormatError(msg)

    def _group_directories(self) -> list[str]:
        """Give the group directories of the root, by name: the directories of two capitals, `quality-assured` not.

        Found from the root and not from `DwdRoadStationGroup`, which DWD has outgrown (GH-4633): a group is what the
        root lists. One that the enum has no member of is read all the same and named in the log.
        """
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        entries = list_remote_directory_fsspec(_REPORTS_URL, settings, CacheExpiry.FILEINDEX)
        found = (entry["name"].rstrip("/").rsplit("/", 1)[-1] for entry in entries if entry.get("type") == "directory")
        names = sorted(name for name in found if _GROUP_DIRECTORY.fullmatch(name))
        if not names:
            log.warning(f"No group directory is listed in {_REPORTS_URL}, so no road weather station is listed")
        unknown = [name for name in names if name not in DwdRoadStationGroup.__members__]
        if unknown:
            log.info(f"The groups {unknown} are no member of DwdRoadStationGroup; their stations are read all the same")
        return names

    def _station_groups(self) -> pl.DataFrame:
        """Give the group of each station that reported lately, from the newest reports of each group directory.

        Only the workbook of 2026-12-04 has no group (`Tabelle1` has it), which names the directory a station's
        reports are read from. The groups are the directories of the root (`_group_directories`). A directory holds
        its reports every 15 minutes and a `LATEST` alias of the newest one, the files of `FN` in two families (`DWFN`
        and `DWNB`). The stations of a group are those in its 12 newest dated reports of each family
        (`_newest_reports`): the 3 hours before the listing, which is read afresh every 5 minutes, so a station that
        missed one report is still listed. A station belongs to the directory its report was read from, whatever the
        file is called (`HJ` holds `DWKK_LATEST-HH`). A directory with no report lists no station.
        """
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        groups = self._group_directories()
        # a context runs one task at a time, so each task has a copy of the caller's (its settings, its cancellation)
        tasks = [(group, contextvars.copy_context()) for group in groups]
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="dwd-road-groups") as pool:
            listings = list(
                pool.map(
                    lambda task: task[1].run(
                        list_remote_files_fsspec,
                        urljoin(_REPORTS_URL, f"{task[0]}/"),
                        settings,
                        CacheExpiry.FILEINDEX,
                    ),
                    tasks,
                ),
            )
        reports: list[tuple[str, str]] = []
        for group, files in zip(groups, listings, strict=True):
            urls = _newest_reports(files)
            if not urls:
                unavailable = DwdRoadStationGroup(group) in TEMPORARILY_UNAVAILABLE_STATION_GROUPS
                note = " (it may be temporarily unavailable)" if unavailable else ""
                log.info(f"No report in {group}, so it lists no station{note}")
            reports.extend((group, url) for url in urls)
        # a dated report never changes, so it is kept as long as the station list is; a `LATEST` that stands alone
        # (a family with no dated file) is the newest report and is asked again as the listings are
        files: dict[str, File] = {}
        for dated, ttl in ((True, CacheExpiry.METAINDEX), (False, CacheExpiry.FILEINDEX)):
            urls = [url for _group, url in reports if _is_dated(url) is dated]
            if not urls:
                continue
            files.update(
                zip(
                    urls,
                    download_files(
                        urls=urls,
                        cache_dir=settings.cache_dir,
                        ttl=ttl,
                        client_kwargs=settings.fsspec_client_kwargs,
                        cache_disable=settings.cache_disable,
                        use_certifi=settings.use_certifi,
                    ),
                    strict=True,
                ),
            )
        rows: list[dict[str, str]] = []
        for group, url in reports:
            file = files[url]
            if isinstance(file.content, Exception):
                # a file DWD has withdrawn since it listed it is told, and the others are read; anything else is an
                # outage (a 429 is the `ProviderRateLimitError`) and no group missing from the list
                if file.status == HTTPStatus.NOT_FOUND:
                    warn_response(
                        log,
                        FILE_SKIPPED,
                        f"The report {url} of the group {group} was withdrawn since it was listed, so the stations "
                        "that only it holds are not in the list of road weather stations. Try again later.",
                    )
                    continue
                file.raise_if_exception()
                continue
            # as `values` has it: a file of no more than 142 bytes holds no report (GH-1526)
            if file.nbytes <= _EMPTY_REPORT_BYTES:
                log.warning(f"The report {url} of the group {group} holds no report ({file.nbytes} bytes), skipped")
                continue
            rows.extend(
                {"station_id": station_id, "station_group": group}
                for station_id in _station_ids_of_report(file.content.read())
            )
        df = pl.DataFrame(rows, schema={"station_id": pl.String, "station_group": pl.String})
        df = df.unique(maintain_order=True)
        twice = df.filter(pl.col("station_id").is_duplicated()).get_column("station_id").unique()
        if not twice.is_empty():
            log.warning(
                f"{twice.len()} stations report in more than one group, the first is taken: {twice.head(5).to_list()}",
            )
        return df.unique(subset="station_id", keep="first", maintain_order=True)

    def _all(self) -> pl.LazyFrame:
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        file = download_file(
            url=self._endpoint,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        sheet, layout = self._station_sheet(file.content)
        df = sheet.rename(mapping=layout)
        df = df.select(pl.col(col) for col in layout.values())
        # a cell may hold blanks round the id, the position or the height (`' 50,361077'` of two stations)
        df = df.with_columns(pl.col("station_id", "latitude", "longitude", "elevation").str.strip_chars())
        if layout is self._column_mapping:
            df = df.filter(
                pl.col("has_file").ne("x") & pl.col("station_group").ne("0") & pl.col("station_id").is_not_null(),
            )
        else:
            # the group is what the reports say: a station that reports in none is not listed, nor is one that reports
            # and is not in the sheet (named in the log: the sheet gives the position)
            require_bufr("The station list of the DWD road weather stations")
            groups = self._station_groups()
            df = df.filter(pl.col("station_id").is_not_null())
            unlisted = groups.filter(~pl.col("station_id").is_in(df.get_column("station_id").implode()))
            if not unlisted.is_empty():
                log.info(
                    f"{unlisted.height} stations report and are not in the station list of DWD, which gives their "
                    f"position, so they are not listed: {unlisted.get_column('station_id').head(10).to_list()}",
                )
            df = df.join(groups, on="station_id", how="inner").with_columns(
                pl.lit(None, dtype=pl.String).alias("road_sector"),
                pl.lit(None, dtype=pl.String).alias("road_surroundings_type"),
            )
        df = df.with_columns(
            pl.col("longitude").str.replace(",", "."),
            pl.col("latitude").str.replace(",", "."),
            # the sheet pads some names with a trailing blank (`Darup `),
            # which an exact comparison of the name then misses
            pl.col("name").str.strip_chars(),
            pl.when(~pl.col("road_type").str.contains("x")).then(pl.col("road_type")),
            pl.when(~pl.col("road_surroundings_type").str.contains("x")).then(
                pl.col("road_surroundings_type"),
            ),
            pl.when(~pl.col("road_surface_type").str.contains("x")).then(
                pl.col("road_surface_type"),
            ),
        )
        df = df.with_columns(pl.col(col).cast(dtype) for col, dtype in self._dtypes.items() if col in df.columns)
        # the flag only filtered the rows above; it is no station column
        return df.drop("has_file", strict=False).lazy()
