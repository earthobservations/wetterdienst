# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD DMO API."""

from __future__ import annotations

import calendar
import contextlib
import dataclasses
import datetime as dt
import logging
import math
import re
from dataclasses import dataclass
from enum import Enum
from io import StringIO
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import (
    InvalidEnumerationError,
    InvalidTimeIntervalError,
    IssueNotFoundError,
    NoInternetError,
    ParameterNotCarriedError,
    ProviderRateLimitError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel, ParameterModel, group_parameters_by_dataset
from wetterdienst.model.quality_flags import join_quality_flags, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.dwd.catalogue import correct_station_positions, with_wmo_id_of_station_id
from wetterdienst.provider.dwd.dmo.metadata import DwdDmoMetadata
from wetterdienst.provider.dwd.issue_coverage import warn_if_station_not_covered
from wetterdienst.provider.dwd.mosmix.access import KMLReader, held_at_first
from wetterdienst.provider.dwd.station_names import write_station_names
from wetterdienst.util.datetime import refuse_span_with_offset
from wetterdienst.util.enumeration import parse_enumeration_from_template
from wetterdienst.util.geo import convert_dm_to_dd
from wetterdienst.util.network import download_file, list_remote_directory_fsspec, list_remote_files_fsspec
from wetterdienst.util.polars_util import read_fwf_from_df
from wetterdienst.util.xml import iterparse_xml

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from typing import BinaryIO

    from wetterdienst.metadata.resolution import Resolution
    from wetterdienst.model.group_statistics import StatisticsRun
    from wetterdienst.model.metadata import CoverageResolution, ResolutionModel
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowSelection
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)


class DwdForecastDate(Enum):
    """Enumeration for pointing to different mosmix dates."""

    LATEST = "latest"


class DwdDmoStationGroup(Enum):
    """Enumeration for DWD DMO station groups."""

    SINGLE_STATIONS = "single_stations"
    ALL_STATIONS = "all_stations"


class DwdDmoLeadTime(Enum):
    """Enumeration for DWD DMO lead times."""

    SHORT = 78
    LONG = 168


# the declared elements only one lead time's run carries, by `name_original` (GH-1976). Both runs
# carry the same 16 others, and the 078 run the 1-hourly quantities where the 168 run carries the
# 3-hourly ones. `DatasetModel` has no lead-time axis, so `icon` declares both families, and a
# parameter the requested run does not carry answered with an empty frame -- which reads exactly like
# a station with no data. `test_dmo_the_lead_times_the_refusal_knows_are_the_ones_each_run_carries`
# ties this to the element sets the remote test pins per run
_CARRIED_ONLY_BY = {
    "rad1h": DwdDmoLeadTime.SHORT,
    "rr1": DwdDmoLeadTime.SHORT,
    "rrs1c": DwdDmoLeadTime.SHORT,
    "radl3": DwdDmoLeadTime.LONG,
    "rads3": DwdDmoLeadTime.LONG,
    "rr3": DwdDmoLeadTime.LONG,
    "rrs3c": DwdDmoLeadTime.LONG,
}

# the elements of the precipitation and the radiation of a step, which cannot be negative (GH-3263)
_DMO_NON_NEGATIVE = ("rad1h", "rads3", "rr1", "rr3")

# the lead times each product publishes a run for: `icon_eu` publishes the 078 run alone, so none of
# its parameters is carried by a long run. `discover` reports a parameter's lead times from this and
# `_CARRIED_ONLY_BY` (GH-2256)
_LEAD_TIMES_PUBLISHED = {
    "icon": (DwdDmoLeadTime.SHORT, DwdDmoLeadTime.LONG),
    "icon_eu": (DwdDmoLeadTime.SHORT,),
}
# how `discover` names a lead time, which is how a request does (`lead_time="short"`)
_LEAD_TIME_NAMES: dict[DwdDmoLeadTime, Literal["short", "long"]] = {
    DwdDmoLeadTime.SHORT: "short",
    DwdDmoLeadTime.LONG: "long",
}


def _run_stamp(urls: pl.Expr, lead_time: DwdDmoLeadTime | None = None) -> pl.Expr:
    """Read the ``DDHHMM`` a DMO run is stamped with, or null where the name carries none.

    A run is published as ``ptp_gdmog_<station>_<lead>_<n>_<DDHHMM>.kmz``, and every part of that
    was read by position or by substring before, each wrongly:

    - the lead time was matched as a bare ``"78"`` or ``"168"`` anywhere in the URL, which the
      station id also satisfies. 187 of 5811 ids contain ``78``, so a request for the short lead
      time kept the long one's files too, two rows carried one run, and `.item()` raised.
    - the stamp was the last ``_``-separated part with four characters taken off the end, so a
      ``README`` reached the parse and raised `conversion from str to i64 failed`, and a
      ``..._210000.txt`` sidecar strips to a valid ``210000`` and could be answered with -- handing
      the reader a file that is not a forecast.

    Named as a whole, both stop being possible: the lead time is a field rather than a substring,
    and a name that is not a forecast carries no stamp. Asked without a lead time, as the listing
    of issues is, it reads either.
    """
    leads = f"{lead_time.value:03d}" if lead_time else "|".join(f"{lt.value:03d}" for lt in DwdDmoLeadTime)
    return urls.str.split("/").list.last().str.extract(rf"_(?:{leads})_\d+_(\d{{6}})\.kmz$", 1)


# how far ahead of the clock a run stamp may lie. DWD lists a run about three hours after the time
# it is stamped with (the 00 UTC `078` run of 2026-10-01 at 03:09, its `168` run at 03:29), so by
# DWD's clock no listed stamp is in the future; one is ahead of this clock only when this clock lags
# DWD's. The leeway keeps such a host from dating today's newest run a month back. It can be this
# generous because a listing holds the last two days of runs, and the next reading a stamp has is
# at least 28 days earlier
_RUN_STAMP_LEEWAY = dt.timedelta(days=1)


def _date_of_run_stamp(stamp: str, now: dt.datetime) -> dt.datetime:
    """Date a ``DDHHMM`` run stamp as the latest real date it can name on or before ``now``.

    "On or before" allows `_RUN_STAMP_LEEWAY` ahead of ``now``, and the walk back starts from the
    month that lands in: a clock lagging into the last evening of a month still dates the next
    month's 1st as that 1st. A day the month does not have is the month before's, or the one before
    that for a 31st the month before does not have either.
    """
    day, hour, minute = int(stamp[:2]), int(stamp[2:4]), int(stamp[4:6])
    if not 1 <= day <= 31:
        # no month has it, and the walk back below would never end
        msg = f"{stamp!r} is not a DDHHMM run stamp: there is no day {day}"
        raise ValueError(msg)
    latest = now + _RUN_STAMP_LEEWAY
    year, month = latest.year, latest.month
    while True:
        if day <= calendar.monthrange(year, month)[1]:
            candidate = dt.datetime(year, month, day, hour, minute, tzinfo=now.tzinfo)
            if candidate <= latest:
                return candidate
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)


def add_date_from_filename(df: pl.DataFrame, current_date: dt.datetime) -> pl.DataFrame:
    """Add the date each run's ``date_str`` (``DDHHMM``) stands for as ``timestamp``.

    The stamp names no month or year, so each is dated on its own as the latest real date it can
    name on or before ``current_date`` (see `_date_of_run_stamp`), rather than by rules about the
    listing as a whole, which double-counted the month back once the 1st's first run was listed
    (GH-2203).
    """
    stamps = df.get_column("date_str").drop_nulls().unique().to_list()
    dates = {stamp: _date_of_run_stamp(stamp, current_date) for stamp in stamps}
    # with a `default`, an empty frame gets the datetime dtype too; without one it stays a string
    return df.with_columns(
        pl.col("date_str")
        .replace_strict(dates, default=None, return_dtype=pl.Datetime("us", current_date.tzname()))
        .alias("timestamp"),
    )


# the station id in a single-station path, so one product's empty directory is reported once
# however many stations were asked for
_SINGLE_STATION_PATH = re.compile(r"/single_stations/[^/]+/")


# the spelling upstream publishes each product under, which is not the spelling the metadata names
# it by: `icon_eu` is served from `icon-eu`. Total rather than a pass-through with one special case,
# so a third product cannot inherit the metadata spelling by default and 404 far from the cause --
# `test_every_dmo_product_has_a_directory_upstream` fails the moment one is added without a decision
_DMO_PRODUCT_DIRS = {"icon": "icon", "icon_eu": "icon-eu"}


# distinguishes "not looked up yet" from a lookup that answered None
_UNREAD = object()


_PLACEMARK_COLUMNS = {
    "station_id": pl.String,
    "icao_id": pl.String,
    "name": pl.String,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
    "elevation": pl.String,
}


# Run-only stations whose placemark gives the elevation in feet, each with the exact value it gives
# (GH-2017). DWD's `F9` stations are described by nothing but the run, and 32 of them carry a third
# coordinate 3.1 to 3.5 times the elevation NOAA's isd-history.csv gives for the same airport:
# `F9051` QUERETARO/GUTIERREZ says 6296.0 for an airport at 1919 m, which is 6296 ft. Each is
# converted only while DWD publishes exactly the value recorded here, so the correction stops by
# itself when DWD fixes its data, rather than dividing a corrected value a second time.
_ELEVATION_IN_FEET = {
    "F9023": 254.0,
    "F9032": 354.0,
    "F9034": 1893.0,
    "F9036": 1575.0,
    "F9040": 504.0,
    "F9041": 3671.0,
    "F9042": 799.0,
    "F9044": 1910.0,
    "F9047": 6112.0,
    "F9048": 6100.0,
    "F9049": 627.0,
    "F9051": 6296.0,
    "F9052": 374.0,
    "F9056": 126.0,
    "F9060": 215.0,
    "F9064": 176.0,
    "F9067": 384.0,
    "F9069": 505.0,
    "F9072": 135.0,
    "F9073": 230.0,
    "F9076": 203.0,
    "F9079": 292.0,
    "F9084": 439.0,
    "F9086": 718.0,
    "F9091": 175.0,
    "F9093": 152.0,
    "F9094": 119.0,
    "F9096": 292.0,
    "F9101": 150.0,
    "F9103": 256.0,
    "F9106": 656.0,
    "F9108": 1961.0,
}
_METRES_PER_FOOT = 0.3048


# the stations whose drift from _ELEVATION_IN_FEET has been reported: once per process, as every
# request that describes stations reads the run afresh, and the table is for maintainers to revisit
_REPORTED_DRIFT: set[str] = set()


def _elevation_in_metres(station_id: str, elevation: str) -> tuple[str | None, bool]:
    """Return a placemark's elevation in metres, and whether a listed station gave another value.

    The values GH-2017 found in feet are converted. A listed station giving any other number was
    re-surveyed or corrected by DWD and is taken as metres; the second value says so. Anything
    that is not a finite number is None: the base request casts every station's elevation at once
    and more strictly than `float`, which also takes `' 4806.0'` or `1_000`, so one such placemark
    passed on as given would fail every station.
    """
    try:
        value = float(elevation)
    except ValueError:
        return None, False
    if not math.isfinite(value):
        return None, False
    in_feet = _ELEVATION_IN_FEET.get(station_id)
    if in_feet is None:
        return str(value), False
    if value == in_feet:
        return str(round(value * _METRES_PER_FOOT, 1)), False
    return str(value), True


def _placemark_metadata(handle: BinaryIO) -> pl.DataFrame:
    """Read station id, name and position from the placemarks of one DMO run.

    The run is the only place some stations are described at all: 135 of the stations `icon`
    forecasts for are absent from `dmo_stationsliste_txt.asc`, 72 of them with ids the catalogue
    never carries (`Y0330`, `G431`, `O015`). A placemark gives an id, a name and a position in
    decimal degrees -- better formed than the catalogue, which needs `_dm_degrees` -- but no ICAO id,
    which is why this fills the catalogue's gaps rather than replacing it (GH-1966).
    """
    rows = []
    unreadable = 0
    drifted: list[str] = []
    for _, element in iterparse_xml(handle):
        # a comment or processing instruction carries a callable as its tag rather than a name, so
        # `endswith` on it raises -- and one anywhere in the document would otherwise discard every
        # station the run describes
        if not _is_tag(element, "Placemark"):
            continue
        station_id = name = coordinates = None
        for child in element:
            if _is_tag(child, "name"):
                station_id = child.text
            elif _is_tag(child, "description"):
                name = child.text
            elif _is_tag(child, "Point"):
                point = next((c for c in child if _is_tag(c, "coordinates")), None)
                coordinates = point.text if point is not None else None
        element.clear()
        read = _placemark_row(station_id, name, coordinates)
        if read is None:
            # skipped rather than raised, for the same reason: the stations this run describes are
            # only reachable through it, and one malformed placemark should not cost the rest
            unreadable += 1
            continue
        row, drift = read
        rows.append(row)
        if drift:
            drifted.append(row["station_id"])
    if unreadable:
        log.warning(
            f"{unreadable} placemarks of this DMO run describe no station that could be read; "
            f"any station only they name stays unreachable",
        )
    _report_drift(drifted)
    return pl.DataFrame(rows, schema=_PLACEMARK_COLUMNS, orient="row")


def _report_drift(drifted: list[str]) -> None:
    """Warn of the stations GH-2017 recorded in feet that give another elevation, each once a process."""
    unreported = sorted(set(drifted) - _REPORTED_DRIFT)
    if unreported:
        _REPORTED_DRIFT.update(unreported)
        log.warning(
            f"DMO stations {', '.join(unreported)} give another elevation than the one GH-2017 "
            f"recorded in feet for them; if DWD corrected them, _ELEVATION_IN_FEET should drop them",
        )


def _is_tag(element: object, name: str) -> bool:
    """Say whether an element is the named KML tag, whatever namespace it carries."""
    tag = getattr(element, "tag", None)
    return isinstance(tag, str) and tag.endswith(f"}}{name}")


def _placemark_row(station_id: str | None, name: str | None, coordinates: str | None) -> tuple[dict, bool] | None:
    """Turn one placemark's parts into a catalogue row, or None where they do not describe a station.

    Given with it is whether the station is one GH-2017 recorded in feet that gives another
    elevation, as `_elevation_in_metres` decides.
    """
    # stripped, as a pretty-printed run pads it, and the table of elevations in feet is looked up by it
    station_id = (station_id or "").strip()
    if not station_id or not coordinates:
        return None
    longitude, latitude, elevation = ([*coordinates.strip().split(","), "", ""])[:3]
    try:
        position = {"latitude": float(latitude), "longitude": float(longitude)}
    except ValueError:
        return None
    in_metres, drift = _elevation_in_metres(station_id, elevation)
    row = {
        "station_id": station_id,
        "icao_id": None,
        "name": (name or "").strip() or None,
        **position,
        # left a string, as the catalogue's is: the base request casts it
        "elevation": in_metres,
    }
    return row, drift


def _dm_degrees(column: str) -> pl.Expr:
    """Read one `dmo_stationsliste_txt.asc` position column, which is degrees and minutes.

    `70.56` is 70 degrees 56 minutes. The whole file is one format, `{degrees}.{minutes:2d}`, and it
    is the degrees rendering empty at zero that makes the rest look irregular -- the minutes are
    right-aligned in two columns, so a lone digit arrives behind a space and a negative one arrives
    behind its own minus sign:

    ===============  ==============  ====================
    as written       means           DWD's own KMZ says
    ===============  ==============  ====================
    ``70.56``        70 deg 56'      70.9333
    ``. 5`` (sic)    0 deg 05'       0.0800
    ``.19``          0 deg 19'       0.3167
    ``.-6``          -0 deg 06'      -0.1000
    ===============  ==============  ====================

    The space is why the spaces come out before the rules below are applied, and it is real: all 14
    one-digit rows are written `. 5` rather than `.5`.

    Read as plain decimals these go wrong two ways. `.5` is 0 deg 50' -- 0.83 rather than 0.08, a
    station put 84 km from where DWD says it is, with nothing raised. `.-6` does raise, with
    `conversion from str to f64 failed` naming neither the column nor the station. Of the file's
    11 622 position fields, 77 carry no degrees and 21 of those need repairing: 14 written with one
    minute digit, 11 of which land 50 to 150 km out while 3 are a harmless zero, and 7 carrying the
    sign on the minutes, which is what the hardcoded station patches were for.

    Normalised to `[-]0.MM` first, so both shapes reach the cast as the decimal the file meant. The
    MOSMIX catalogue is the same format read by the same conversion and has no such row -- every one
    of its 11 298 fields carries its degrees -- so this belongs here rather than in the shared reader.

    What this cannot reach: a degreeless field whose sign is missing rather than misplaced. The file
    writes four, `P0563` (London Luton) as `.22` where DWD's own placemark says -0.37, and `03377`,
    `03768` and `08286` (Waddington, Farnborough, Castellon) as `.31`, `.46` and `. 4` where the placemarks
    say the same as the file. Nothing in the field distinguishes them from the 35 degreeless fields that
    really are positive. They are read as written -- Luton 50 km east of the airport -- and
    `STATION_POSITION_CORRECTIONS` moves each back by id (GH-2897).
    """
    degrees_minutes = (
        pl.col(column)
        .str.replace_all(" ", "")
        # the sign belongs to the value, not to its minutes: `.-6` -> `-.6`
        .str.replace(r"^\.-(\d{1,2})$", "-.${1}")
        # and the minutes are two digits, so a lone one is a leading zero away from being read as ten
        # times itself: `-.6` -> `-0.06`, while `.19` -> `0.19` is the same number written out
        .str.replace(r"^(-?)\.(\d)$", "${1}0.0${2}")
        .str.replace(r"^(-?)\.(\d\d)$", "${1}0.${2}")
        .cast(float)
    )
    return convert_dm_to_dd(degrees_minutes)


def _dmo_product_dir(dataset_name_original: str) -> str:
    """Name the directory one DMO product publishes under, in the spelling upstream uses for it."""
    try:
        dataset_name = _DMO_PRODUCT_DIRS[dataset_name_original]
    except KeyError:
        msg = (
            f"No DMO product directory is known for {dataset_name_original!r}; "
            f"known products are {sorted(_DMO_PRODUCT_DIRS)}"
        )
        raise ValueError(msg) from None
    return f"weather/local_forecasts/dmo/{dataset_name}"


def _dmo_station_dir(dataset_name_original: str) -> str:
    """Name the directory holding one subdirectory per station a DMO product forecasts for.

    Upstream publishes no station list per product -- `dmo_stationsliste_txt.asc` is one list for
    both -- but it publishes this, and for both products the names in here are exactly the
    placemarks that product's `all_stations` run carries (measured 2026-09-24: 5757 for `icon`,
    3688 for `icon_eu`, both sets identical to the placemarks). So it answers which stations a
    product covers for the cost of one directory listing rather than a 20 MB parse.
    """
    return f"{_dmo_product_dir(dataset_name_original)}/{DwdDmoStationGroup.SINGLE_STATIONS.value}"


def _dmo_kmz_path(dataset_name_original: str, station_group: DwdDmoStationGroup, station_id: str | None) -> str:
    """Name the directory one product publishes its runs in.

    One function, because `available_issues` and `get_url_for_date` have to read the *same*
    directory: they were built separately, so the command that says which issues exist listed
    `icon/single_stations/<id>/kmz/` whatever the request would go on to read, and named issues the
    values path then rejected (GH-1956).
    """
    path = f"{_dmo_product_dir(dataset_name_original)}/{station_group.value}"
    if station_group is DwdDmoStationGroup.ALL_STATIONS:
        return f"{path}/kmz"
    return f"{path}/{station_id}/kmz/"


def _refuse_parameters_the_run_does_not_carry(parameters: list[ParameterModel], lead_time: DwdDmoLeadTime) -> None:
    """Raise where a parameter is asked for by name that the requested lead time's run never carries.

    Such a parameter answered with an empty frame, indistinguishable from a station with no data
    (GH-1976). A request for a whole dataset is left alone: it asks for what the run carries, and
    refusing it would refuse every default `icon` request, the dataset declaring both families.
    Asked of the values rather than of the request, because the stations a product covers do not
    depend on the lead time, and `wetterdienst stations` takes none to change it with.
    """
    refused = []
    for dataset, requested in group_parameters_by_dataset(parameters):
        if len(requested) == len([*dataset]):
            continue
        refused.extend(
            (parameter, carried_by)
            for parameter in requested
            if (carried_by := _CARRIED_ONLY_BY.get(parameter.name_original, lead_time)) is not lead_time
        )
    if refused:
        named = ", ".join(
            f"{parameter.dataset.resolution.name}/{parameter.dataset.name}/{parameter.name} "
            f"(carried by lead_time='{carried_by.name.lower()}')"
            for parameter, carried_by in refused
        )
        msg = f"DWD DMO's {lead_time.value:03d} h run, lead_time='{lead_time.name.lower()}', does not carry {named}"
        raise ParameterNotCarriedError(msg)
    # and a run a product does not publish at all (`icon_eu` has the short one alone) is refused as well, rather than
    # met later as `IndexError: Unable to find a 168 h forecast` (HTTP 500)
    for dataset, _ in group_parameters_by_dataset(parameters):
        _refuse_lead_time_not_published(dataset.name, lead_time)


def _refuse_lead_time_not_published(dataset_name: str, lead_time: DwdDmoLeadTime) -> None:
    """Raise where a product publishes no run of the lead time: `icon_eu` has the short one alone.

    The one rule of `values` and of `available_issues`: listing the runs of a lead time that is not published answered
    an empty list, which reads as "no runs issued" (GH-4552).

    Raises:
        ParameterNotCarriedError: the product publishes no run of the lead time, naming those it does

    """
    published = _LEAD_TIMES_PUBLISHED.get(dataset_name, ())
    if published and lead_time not in published:
        names = ", ".join(_LEAD_TIME_NAMES[time] for time in published)
        msg = (
            f"DWD DMO's {dataset_name} publishes no {lead_time.value:03d} h run, "
            f"lead_time='{lead_time.name.lower()}'; it publishes: {names}"
        )
        raise ParameterNotCarriedError(msg)


class DwdDmoValues(TimeseriesValues[DatasetModel]):
    """Fetch DWD DMO data."""

    def __post_init__(self) -> None:
        """Post-initialize the DwdDmoValues class."""
        from typing import cast  # noqa: PLC0415

        super().__post_init__()
        stations = cast("DwdDmoRequest", self._sr.request)
        _refuse_parameters_the_run_does_not_carry(
            cast("list[ParameterModel]", stations.parameters),
            stations._resolved_lead_time(),  # noqa: SLF001
        )
        # a single station's file holds that station alone, so there is nothing to leave out of it
        holds_every_station = stations.station_group == DwdDmoStationGroup.ALL_STATIONS
        self.kml = KMLReader(
            # in the order the walk meets them, each once: the stations have a row per dataset
            station_ids=self._sr.station_id.unique(maintain_order=True).to_list(),
            settings=cast("Settings", self._sr.request.settings),
            # one parsed file per dataset, so that `icon` and `icon_eu` are each parsed once and not at every station
            keep_parsed=len(stations._requested_datasets),  # noqa: SLF001
            hold_first=held_at_first(self._sr._rank) if holds_every_station else None,  # noqa: SLF001
        )
        # directories already reported as naming nothing, so one empty listing is one line rather
        # than one per station of an `all_stations` request
        self._listings_warned_about: set[str] = set()

    def _walk(self, selection: RowSelection | None, statistics: StatisticsRun | None = None) -> Iterator[ValuesResult]:
        """Walk the stations, looking up each run anew: a later walk of these values may find a newer one."""
        self._begin_or_end_walk()
        yield from super()._walk(selection, statistics)

    def _forget_walk_state(self) -> None:
        self.kml.forget_runs()

    def get_dwd_dmo_path(self, dataset: DatasetModel, station_id: str | None = None) -> str:
        """Get DWD DMO path."""
        from typing import cast  # noqa: PLC0415

        stations = cast("DwdDmoRequest", self._sr.request)
        return _dmo_kmz_path(
            dataset.name_original,
            cast("DwdDmoStationGroup", stations.station_group),
            station_id,
        )

    @property
    def metadata(self) -> pl.DataFrame:
        """Get metadata DataFrame for DMO."""
        return self._sr.df

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel,
    ) -> pl.DataFrame:
        from typing import cast  # noqa: PLC0415

        issue = cast("dt.datetime | DwdForecastDate", cast("DwdDmoRequest", self._sr.request).issue)
        df = self.read_dmo(station_id=station_id, dataset=parameter_or_dataset, date=issue)
        if df.is_empty():
            return df
        # ICON writes a little below 0 for the precipitation and the radiation of a step now and then (-0.02 mm; 2769
        # of 459,732 values of `RR1` in one run, to -0.10; `Rad1h` to -0.77 J/cm2 at night), which is no rain and no
        # energy: the core sets it to 0.0 and keeps the number as `raw:` (check `floor`, `FLOORS` of `model/judge.py`,
        # GH-3263, GH-3676).
        # The file also writes `-0.00` (308 of the 3077 negative-looking cells), a negative zero that is not below 0 and
        # would still print a minus sign: a zero is written as `0.0`
        df = df.with_columns(
            pl.when(pl.col(column).eq(0)).then(pl.lit(0.0)).otherwise(pl.col(column)).alias(column)
            for column in _DMO_NON_NEGATIVE
            if column in df.columns
        )
        df = unpivot_with_raw(df, index=["timestamp"])
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`); the stamp is a text,
        # which the core rejects, so it is read here, as the UTC its `Z` says
        df = df.select(
            "parameter",
            pl.col("timestamp").str.to_datetime(format="%Y-%m-%dT%H:%M:%S.000Z", time_zone="UTC"),
            "value",
            # the "-" the file writes for a missing value (GH-2759)
            join_quality_flags(None, raw=pl.col("raw")),
        )
        # a forecast is dated by its model run and not by the file it was published in: the `IssueTime` of the run read
        # (GH-2567 asks for the date of the update), for a run that has steps the answer keeps
        issued = self.kml.metadata.get("issue_time")
        return self._note_files_with_rows(
            df.with_columns(pl.lit(issued, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)), parameter_or_dataset
        )

    def read_dmo(self, station_id: str, dataset: DatasetModel, date: dt.datetime | DwdForecastDate) -> pl.DataFrame:
        """Read DMO data."""
        if dataset == DwdDmoMetadata.hourly.icon_eu:
            return self.read_icon_eu(station_id, date)
        return self.read_icon(station_id, date)

    def read_icon_eu(self, station_id: str, date: DwdForecastDate | dt.datetime) -> pl.DataFrame:
        """Read large icon_eu file with all stations."""
        from typing import cast  # noqa: PLC0415

        if cast("DwdDmoRequest", self._sr.request).station_group == DwdDmoStationGroup.ALL_STATIONS:
            dmo_path = self.get_dwd_dmo_path(DwdDmoMetadata.hourly.icon_eu)
        else:
            dmo_path = self.get_dwd_dmo_path(DwdDmoMetadata.hourly.icon_eu, station_id=station_id)
        url = urljoin("https://opendata.dwd.de", dmo_path)
        # once per walk: with `all_stations` every station is read from the one run found here
        file_url = self.kml.run_of((url, date), lambda: self.get_url_for_date(url, date))
        if not file_url:
            return pl.DataFrame()
        self.kml.read(file_url)
        return self.kml.get_station_forecast(station_id)

    def read_icon(self, station_id: str, date: DwdForecastDate | dt.datetime) -> pl.DataFrame:
        """Read either large icon file with all stations or small single station file."""
        from typing import cast  # noqa: PLC0415

        if cast("DwdDmoRequest", self._sr.request).station_group == DwdDmoStationGroup.ALL_STATIONS:
            dmo_path = self.get_dwd_dmo_path(DwdDmoMetadata.hourly.icon)
        else:
            dmo_path = self.get_dwd_dmo_path(DwdDmoMetadata.hourly.icon, station_id=station_id)
        url = urljoin("https://opendata.dwd.de", dmo_path)
        # once per walk: with `all_stations` every station is read from the one run found here
        file_url = self.kml.run_of((url, date), lambda: self.get_url_for_date(url, date))
        if not file_url:
            return pl.DataFrame()
        self.kml.read(file_url)
        return self.kml.get_station_forecast(station_id)

    def get_url_for_date(self, url: str, date: dt.datetime | DwdForecastDate) -> str | None:
        """Get URL for a specific date."""
        from typing import cast  # noqa: PLC0415

        stations = cast("DwdDmoRequest", self._sr.request)
        lead_time = stations._resolved_lead_time()  # noqa: SLF001
        urls = list_remote_files_fsspec(url, cast("Settings", stations.settings), CacheExpiry.NO_CACHE)
        if not urls:
            # said here as well as in `available_issues`, and it matters more here: `read_icon` and
            # `read_icon_eu` turn this `None` into an empty frame, which merges into the result as
            # "this station has no forecast" with no warning, no error and no exit code. The same
            # 404 reaches both. A listing that failed does not: it raises, a connection that could
            # not be made as `NoInternetError` (GH-2640)
            # once per product, not once per station. `all_stations` asks this for every station
            # in the request against one URL, and `single_stations` -- the default -- asks against
            # a URL carrying the station id, so keying on the URL itself deduplicated only half of
            # it. A request for `icon_eu` used to print one line per station of the catalogue,
            # because the catalogue was the one shared by both products and 2255 of its stations
            # have no `icon_eu` directory to list; narrowing it to the product (GH-1964) leaves
            # this for the stations a product drops between two listings
            key = _SINGLE_STATION_PATH.sub("/single_stations/<station>/", url)
            if key not in self._listings_warned_about:
                self._listings_warned_about.add(key)
                log.warning(
                    f"No DMO run listed within {url}; a missing directory lists as empty",
                )
            return None
        df = pl.DataFrame({"url": urls}, orient="col")
        df = df.with_columns(_run_stamp(pl.col("url"), lead_time).alias("date_str"))
        df = df.filter(pl.col("date_str").is_not_null())
        if df.is_empty():
            # the directory named things, none of them a forecast for this lead time. Reported as
            # itself rather than as `Unable to find None file within ...`, which is what the
            # `LATEST` branch below produced once its filter had emptied the frame
            msg = f"Unable to find a {lead_time.value} h forecast within {url}"
            raise IndexError(msg)
        df = add_date_from_filename(df, dt.datetime.now(ZoneInfo("UTC")).replace(tzinfo=None))
        if date == DwdForecastDate.LATEST:
            date = cast("dt.datetime", df.get_column("timestamp").max())
        elif date.tzinfo is not None:
            # `available_issues` hands these out tz-aware, and the column built above is naive, so
            # comparing them raised `could not evaluate comparison between series 'date' of dtype:
            # Datetime('us') and ... Datetime('us', 'UTC')` -- the command that says which issues
            # exist printing them in a form the next command could not accept. Converted only when
            # it carries a zone: a naive datetime is already what this compares in, and
            # `astimezone` would read it as local time
            date = date.astimezone(dt.UTC).replace(tzinfo=None)
        df = df.filter(pl.col("timestamp").eq(date))
        if df.is_empty():
            msg = f"Unable to find {date} file within {url}"
            raise IssueNotFoundError(msg)
        # sorted rather than `.item()`, which raises on two rows instead of answering. Under the
        # lead-anchored rule above, the only field left varying is `n` -- fixed per lead time,
        # `078` with `1` and `168` with `3` -- so two names cannot carry one stamp today and this
        # is a deterministic tiebreak for a case that cannot currently arise, not a policy about
        # which of two files to prefer
        return cast("str", df.get_column("url").sort().first())


@dataclass(kw_only=True)
class DwdDmoRequest(TimeseriesRequest):
    """Implementation of sites for dmo sites."""

    metadata = DwdDmoMetadata
    _values = DwdDmoValues
    # required parameters
    issue: str | dt.datetime | DwdForecastDate = DwdForecastDate.LATEST
    station_group: Literal["single_stations", "all_stations"] | DwdDmoStationGroup | None = None
    lead_time: Literal["short", "long"] | DwdDmoLeadTime | None = None

    # per request, not per class: a listing read once should not outlive the settings it was read with. The request
    # sets these itself, so none is a constructor argument (`init=False`, GH-4142)
    _coverage_cache: dict[str, set[str] | None] = dataclasses.field(default_factory=dict, init=False, repr=False)
    _placemark_cache: dict[str, pl.DataFrame | None] = dataclasses.field(default_factory=dict, init=False, repr=False)

    _url = (
        "https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/"
        "dmo_stationsliste_txt.asc?__blob=publicationFile&v=1"
    )

    def _forecast_horizon_of(self, dataset: DatasetModel) -> dt.timedelta:
        """Give how long the run the request reads is: 78 h, or 90 h for the long run of `icon` (GH-4939).

        The long run is a file of its own, 3-hourly from +78 to +168 h: its 31 steps are fewer than 91 hourly ones.

        A lead time the product publishes no run of (`icon_eu` has the short one alone) is refused before this is asked,
        and counts as the longest it publishes.
        """
        published = _LEAD_TIMES_PUBLISHED.get(dataset.name, (DwdDmoLeadTime.LONG,))
        lead_time = self._resolved_lead_time()
        lead_time = lead_time if lead_time in published else published[-1]
        if lead_time is DwdDmoLeadTime.LONG:
            return dt.timedelta(hours=DwdDmoLeadTime.LONG.value - DwdDmoLeadTime.SHORT.value)
        return dt.timedelta(hours=lead_time.value)

    @staticmethod
    def adjust_datetime(datetime_: dt.datetime) -> dt.datetime:
        """Adjust datetime to DMO's release hours, which are 00 and 12 UTC.

        Datetime is floored to closest release time e.g. if hour is 14, it will be rounded to 12

        """
        # floored, as the line above says and as this did not do: `hour % 12` is non-zero for 1
        # through 11 as well as for 13 through 23, and sending both to 12 rounds the morning *up*.
        # Asking for the 03:00 run returned the 12:00 one, issued nine hours later, or raised where
        # 12:00 was not published yet while 00:00 sat there unasked for.
        #
        # Unreachable until now, which is why it stood: every non-`LATEST` issue is stamped
        # tz-aware and was compared against a naive column, so it raised `SchemaError` before any
        # of this decided anything. Fixing that comparison is what made this live
        adjusted_date = datetime_.replace(minute=0, second=0, microsecond=0)
        return adjusted_date.replace(hour=adjusted_date.hour // 12 * 12)

    @classmethod
    def discover(
        cls,
        *,
        resolutions: str | Resolution | ResolutionModel | Sequence[str | Resolution | ResolutionModel] | None = None,
        datasets: str | DatasetModel | Sequence[str | DatasetModel] | None = None,
    ) -> dict[str, CoverageResolution]:
        """Discover metadata as `TimeseriesRequest.discover` does, with each parameter's lead times.

        `lead_times` lists the lead times whose run carries the parameter, `short` before `long`,
        so a caller can offer only what the `lead_time` it sends will answer: values refuse a
        parameter asked for by name that the run does not carry (GH-1976). An added key, the others
        are as they were (GH-2256).
        """
        data = super().discover(resolutions=resolutions, datasets=datasets)
        for resolution in data.values():
            for dataset_name, dataset in resolution["datasets"].items():
                for parameter in dataset["parameters"]:
                    only = _CARRIED_ONLY_BY.get(parameter["name_original"])
                    parameter["lead_times"] = [
                        _LEAD_TIME_NAMES[lead_time]
                        for lead_time in _LEAD_TIMES_PUBLISHED[dataset_name]
                        if only in (None, lead_time)
                    ]
        return data

    @classmethod
    def available_issues(
        cls,
        station_id: str,
        settings: Settings,
        *,
        dataset: DatasetModel | str = "icon",
        station_group: DwdDmoStationGroup | str | None = None,
        lead_time: DwdDmoLeadTime | str | None = DwdDmoLeadTime.SHORT,
    ) -> list[dt.datetime]:
        """Return the run start times DWD publishes for one product, in ascending UTC order.

        Answers for a particular product, because the values path reads a particular product: this
        listed `icon/single_stations/<id>/kmz/` whatever the request was for, and named issues that
        the request would then reject (GH-1956). Two ways, both measured against the live server:
        `icon_eu`'s `all_stations` publishes only the `078` lead time, so an issue advertised from a
        `168` file met `IndexError: Unable to find a 168 h forecast within ...`; and a station the
        shared catalogue listed for `icon_eu` without `icon_eu` covering it has no single-station
        directory, so every issue this advertised for it resolved to an empty frame -- GH-1964, which
        narrowed the catalogue to the product. The directory comes from `_dmo_kmz_path` now, which is
        the one the values path reads.

        The defaults are `DwdDmoRequest`'s own, so what this answers with no arguments is what a
        request built with no arguments accepts. `lead_time` defaulted to `None` until GH-2009, and
        so pooled the runs of both lead times: `wetterdienst issues` named runs of the `168` file
        that the default `values` request then rejected. Pass `lead_time=None` to list the runs of
        every lead time together, which is a question about the directory rather than about anything
        that can be asked for.

        Args:
            station_id: The station to answer for, where the product is published per station.
            settings: The settings to list with.
            dataset: The DMO product -- `icon` or `icon_eu`, or the `DatasetModel` itself.
            station_group: `single_stations` (the default) or `all_stations`.
            lead_time: `short` (078, the default) or `long` (168); `None` lists every lead time.

        Returns:
            The run start times, tz-aware UTC, deduplicated and ascending.

        Raises:
            ParameterNotCarriedError: the product publishes no run of `lead_time` (`icon_eu` has the short one alone),
                as `values` refuses it, rather than an empty list that reads as no runs (GH-4552).

        """
        group = parse_enumeration_from_template(station_group, DwdDmoStationGroup) or DwdDmoStationGroup.SINGLE_STATIONS
        lead = parse_enumeration_from_template(lead_time, DwdDmoLeadTime) if lead_time is not None else None
        name_original = dataset.name_original if isinstance(dataset, DatasetModel) else str(dataset)
        if lead is not None:
            _refuse_lead_time_not_published(name_original, lead)
        url = urljoin("https://opendata.dwd.de", _dmo_kmz_path(name_original, group, station_id))
        urls = list_remote_files_fsspec(url, settings, CacheExpiry.NO_CACHE)
        if not urls:
            # a directory that exists and holds nothing has no issues to name. Built into a frame
            # it is a `url` column of dtype Null, and the split below raises `invalid series dtype:
            # expected String, got null` out of `wetterdienst issues` -- the same fault fixed for
            # `dwd/mosmix`, which GH-1946 fixes there -- though in that provider
            # `get_url_for_date` raises where the one above returns `None`, which is its contract
            # rather than a disagreement.
            #
            # Warned about rather than simply answered, because a directory that does not exist lists
            # as empty too, and an unremarked `[]` would make that a fact about the station. A listing
            # that failed is not that: it raises, offline as `NoInternetError` (GH-2640)
            #
            # a station the product does not cover has no directory at all, and that is told as `values` tells it
            # (`unknown-station`) rather than left to read as no runs issued (GH-4566)
            if group is DwdDmoStationGroup.SINGLE_STATIONS and warn_if_station_not_covered(
                station_id,
                f"DWD DMO's {name_original}",
                urljoin("https://opendata.dwd.de", _dmo_station_dir(name_original)),
                settings,
                list_remote_directory_fsspec,
            ):
                return []
            log.warning(f"No DMO run listed within {url}; a missing directory lists as empty")
            return []
        df = pl.DataFrame({"url": urls}, orient="col")
        # the same rule `get_url_for_date` reads by, and for the same lead time, so what is
        # advertised is what it will accept. A name that is not a forecast carries no stamp and is
        # dropped
        df = df.with_columns(_run_stamp(pl.col("url"), lead).alias("date_str"))
        df = df.filter(pl.col("date_str").is_not_null())
        if df.is_empty():
            what = "a forecast file" if lead is None else f"a {lead.value} h forecast"
            log.warning(f"None of the {len(urls)} entries listed within {url} is {what}")
            return []
        now_utc = dt.datetime.now(ZoneInfo("UTC")).replace(tzinfo=None)
        df = add_date_from_filename(df, now_utc)
        return df.get_column("timestamp").dt.replace_time_zone("UTC").unique().sort().to_list()

    def _resolved_lead_time(self) -> DwdDmoLeadTime:
        """Give the lead time the request reads: the one asked for, or the short one where none was."""
        from typing import cast  # noqa: PLC0415

        return cast("DwdDmoLeadTime", self.lead_time) if self.lead_time is not None else DwdDmoLeadTime.SHORT

    def __post_init__(self) -> None:
        """Post-initialize the DwdDmoRequest class."""
        super().__post_init__()
        self.station_group = (
            parse_enumeration_from_template(self.station_group, DwdDmoStationGroup)
            or DwdDmoStationGroup.SINGLE_STATIONS
        )
        # `lead_time` keeps what the caller passed: None is no asking (`parameter-without-rows` says what was asked
        # for), and the short run is read where it is None (`_resolved_lead_time`)
        if self.lead_time is not None:
            self.lead_time = parse_enumeration_from_template(self.lead_time, DwdDmoLeadTime)
        issue: str | dt.datetime | DwdForecastDate = self.issue
        # a datetime names no member of the enumeration, so only a string or a member is looked up
        if not isinstance(issue, dt.datetime):
            with contextlib.suppress(InvalidEnumerationError):
                issue = parse_enumeration_from_template(issue, DwdForecastDate)
        if issue is not DwdForecastDate.LATEST:
            if isinstance(issue, str):
                refuse_span_with_offset(issue, "issue")
                try:
                    issue = dt.datetime.fromisoformat(issue)
                except ValueError as e:
                    raise InvalidTimeIntervalError(str(e)) from e
            # converted, not relabelled: taking the wall-clock hour and stamping UTC on it read
            # `13:00+02:00` as 13:00 UTC, so an issue given in any other zone floored to the wrong
            # release -- 11:00 UTC asked for, 12:00 UTC answered, which at 11:00 is a run not yet
            # published and so an `IndexError` where the 00:00 run was sitting there. A naive issue
            # is taken as UTC, which is what it has always meant here
            issue = issue.astimezone(ZoneInfo("UTC")) if issue.tzinfo else issue.replace(tzinfo=ZoneInfo("UTC"))
            issue = dt.datetime(issue.year, issue.month, issue.day, issue.hour, tzinfo=ZoneInfo("UTC"))
            # Shift issue date to 0, 12 hour format
            issue = self.adjust_datetime(issue)
        self.issue = issue

    def _with_stations_the_catalogue_omits(
        self,
        df_dataset: pl.DataFrame,
        covered: set[str],
        dataset_name_original: str,
    ) -> pl.DataFrame:
        """Add the stations a product forecasts for that `dmo_stationsliste_txt.asc` does not list.

        135 of them for `icon`, 132 for `icon_eu` (measured 2026-09-24), and they could not be asked
        for at all: absent from the catalogue, they were filtered out of every request even though
        their forecasts are published and fetch with HTTP 200. The catalogue is the only source of an
        ICAO id, so it stays the source for the stations it does list, and these are described from
        the run instead -- with no ICAO id, which is already a value the catalogue produces for the
        stations it writes as `----` (GH-1966).
        """
        missing = covered - set(df_dataset.get_column("station_id"))
        if not missing:
            return df_dataset
        described = self._station_metadata_from_placemarks(dataset_name_original)
        if described is None:
            return df_dataset
        extra = described.filter(pl.col("station_id").is_in(missing))
        if extra.is_empty():
            return df_dataset
        log.debug(
            f"{len(extra)} stations {dataset_name_original} forecasts for are not in the shared DMO catalogue; "
            f"describing them from its newest run instead",
        )
        return pl.concat([df_dataset, extra.select(df_dataset.columns)])

    @staticmethod
    def _narrows_rather_than_empties(covered: set[str], df_raw: pl.DataFrame, dataset_name_original: str) -> bool:
        """Say whether a coverage listing names stations this catalogue has, so filtering by it narrows.

        `_covered_station_ids` reads directory names, and a directory tree that stops being one
        directory per station still yields names: were `single_stations/` reorganised into a
        subdirectory per lead time, the listing would come back as `{"078", "168"}`, pass the
        emptiness check, and filter every station in the catalogue out. The result is an empty
        stations frame with nothing raised and nothing logged -- the same indistinguishable silence
        GH-1964 and GH-1947 are about, arriving through the very change that was meant to end it.

        One station in common is enough: the products genuinely cover different subsets, so anything
        stricter would fire on the real disagreement this exists to represent.
        """
        if not covered.isdisjoint(df_raw.get_column("station_id")):
            return True
        log.warning(
            f"None of the {len(covered)} entries listed for {dataset_name_original} names a station in the "
            f"catalogue, so they are not a station listing; keeping the catalogue shared by both DMO products",
        )
        return False

    def _station_metadata_from_placemarks(self, dataset_name_original: str) -> pl.DataFrame | None:
        """Describe the stations a product forecasts for, from its newest `all_stations` run.

        Read only when the catalogue is missing a station the product covers, so that a catalogue
        DWD completes stops costing anything, and cached per request for the same reason
        `_covered_station_ids` is.
        """
        from typing import cast  # noqa: PLC0415

        cached = self._placemark_cache.get(dataset_name_original, _UNREAD)
        if cached is not _UNREAD:
            return cast("pl.DataFrame | None", cached)
        frame = self._read_station_metadata_from_placemarks(dataset_name_original)
        self._placemark_cache[dataset_name_original] = frame
        return frame

    def _read_station_metadata_from_placemarks(self, dataset_name_original: str) -> pl.DataFrame | None:
        """Do the fetch `_station_metadata_from_placemarks` caches, or None if it could not be done."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        url = urljoin(
            "https://opendata.dwd.de",
            _dmo_kmz_path(dataset_name_original, DwdDmoStationGroup.ALL_STATIONS, station_id=None),
        )
        try:
            urls = list_remote_files_fsspec(url, settings, CacheExpiry.FILEINDEX)
            if not urls:
                # said before the frame is built, because an empty list gives a null-dtype column and
                # `_run_stamp`'s `str.split` raises `SchemaError` on it -- which the handler below
                # would report as a failure to read the directory rather than as an empty one
                log.warning(f"No DMO run listed within {url}, so the stations it describes cannot be read")
                return None
            runs = pl.DataFrame({"url": urls}, orient="col").with_columns(
                # the same rule the values path reads runs by, asked without a lead time: for
                # station metadata either lead time will do, both carrying the same placemarks
                _run_stamp(pl.col("url")).alias("date_str"),
            )
            runs = runs.filter(pl.col("date_str").is_not_null())
            if runs.is_empty():
                log.warning(f"Nothing within {url} is a DMO run, so the stations it describes cannot be read")
                return None
            # by the date the stamp stands for, not by the stamp: `DDHHMM` is a day of the month, so
            # sorting it as text puts the 31st after the 1st and would answer with the oldest run in
            # the directory for the first hours of every month. `add_date_from_filename` is what the
            # values path reconstructs the month and year with, rollover included
            runs = add_date_from_filename(runs, dt.datetime.now(ZoneInfo("UTC")).replace(tzinfo=None))
            newest = cast("str", runs.sort("timestamp").get_column("url").last())
            reader = KMLReader(station_ids=[], settings=settings)
            # the reader owns the open archive; parsing finishes before it goes out of scope
            with reader.naming_unreadable_run(newest):
                return _placemark_metadata(reader.fetch(newest))
        except (NoInternetError, ProviderRateLimitError):
            # a limit is no reading that failed: the next request meets it too (GH-4053)
            raise
        except Exception as ex:  # noqa: BLE001
            log.warning(
                f"Unable to read the stations {dataset_name_original} describes within {url} ({ex!r}); "
                f"the ones its catalogue omits stay unreachable",
            )
            return None

    def _covered_station_ids(self, dataset_name_original: str) -> set[str] | None:
        """Read which stations one DMO product forecasts for, or None if that could not be read.

        The catalogue at `_url` is one list for both products and matches neither. Of its 5811
        stations `icon` covers 5622 and `icon_eu` 3556 (measured 2026-09-24), so a request for
        `icon_eu` advertised 2255 stations that can only ever answer with an empty frame -- which
        from the caller's side is indistinguishable from a station whose forecast is merely missing
        right now, and from the swallowed listing GH-1947 was about (GH-1964).

        None rather than an empty set when the listing cannot be read, because the two mean opposite
        things: the caller keeps the whole catalogue for a listing it could not read, rather than
        answering that a product has no stations at all.
        """
        from typing import cast  # noqa: PLC0415

        # once per product per request, not once per `all()`. `TimeseriesRequest.all()` is not
        # memoized and a request calls it once per filter and again per lookup, so with
        # `cache_disable` set, which turns fsspec's listings cache off too, that would fetch this
        # 640 KB index again each time per product
        cached = self._coverage_cache.get(dataset_name_original, _UNREAD)
        if cached is not _UNREAD:
            return cast("set[str] | None", cached)
        covered = self._read_covered_station_ids(dataset_name_original)
        self._coverage_cache[dataset_name_original] = covered
        return covered

    def _read_covered_station_ids(self, dataset_name_original: str) -> set[str] | None:
        """Do the listing `_covered_station_ids` caches."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        url = urljoin("https://opendata.dwd.de", _dmo_station_dir(dataset_name_original))
        try:
            entries = list_remote_directory_fsspec(url, settings, CacheExpiry.METAINDEX)
        except (NoInternetError, ProviderRateLimitError):
            # a limit is no reading that failed: the next request meets it too (GH-4053)
            raise
        except Exception as ex:  # noqa: BLE001
            # degraded audibly rather than silently: falling back to the shared catalogue is the
            # behaviour this method exists to correct, so a caller getting it back has to hear why
            log.warning(
                f"Unable to list the stations {dataset_name_original} covers within {url} ({ex!r}); "
                f"falling back to the catalogue shared by both DMO products, which is wider than "
                f"either of them",
            )
            return None
        station_ids = {entry["name"].rstrip("/").rsplit("/", 1)[-1] for entry in entries}
        station_ids.discard("")
        if not station_ids:
            log.warning(
                f"No station listed within {url}; falling back to the catalogue shared by both DMO products",
            )
            return None
        return station_ids

    def _narrowed_by(self, dataset: DatasetModel) -> list[tuple[str, str | None]]:
        """Add what the request asks of the run to what it is held to (`parameter-without-rows`)."""
        narrowed = super()._narrowed_by(dataset)
        if isinstance(self.issue, dt.datetime):
            narrowed.append((f"the run issued {self.issue:%Y-%m-%d %H} UTC", None))
        if self.lead_time is not None:
            lead_time = self._resolved_lead_time().name.lower()
            # the other lead time is a hint only where the product publishes a run for it (`icon_eu` has one)
            other = len(_LEAD_TIMES_PUBLISHED.get(dataset.name, ())) > 1
            narrowed.append((f"the lead time asked for ({lead_time})", "try the other `lead_time`" if other else None))
        return narrowed

    def _all(self) -> pl.LazyFrame:
        """Get all stations from DMO."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        file = download_file(
            url=self._url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        text = StringIO(file.content.read().decode(encoding="latin-1"))
        lines = text.readlines()
        header = lines.pop(0)
        if not lines[1:]:
            # a list of the header and the rule alone: a column without a row is Null, `str.slice` raises on it
            return pl.LazyFrame()
        df_raw = pl.DataFrame({"column_0": lines[1:]})
        df_raw.columns = [header]
        column_specs = ((0, 4), (5, 9), (10, 30), (31, 38), (39, 46), (48, 56))
        df_raw = read_fwf_from_df(df_raw, column_specs)
        df_raw.columns = [
            "station_id",
            "icao_id",
            "name",
            "latitude",
            "longitude",
            "elevation",
        ]
        df_raw = df_raw.with_columns(
            pl.col("icao_id").replace("----", None),
            _dm_degrees("latitude").alias("latitude"),
            _dm_degrees("longitude").alias("longitude"),
        )
        # combinations of resolution and dataset
        from wetterdienst.model.metadata import ParameterModel  # noqa: PLC0415

        # in the order the request names them (a set would give the stations in the order of the hash seed of the
        # process, GH-3551)
        resolutions_and_datasets = dict.fromkeys(
            (parameter.dataset.resolution.name, parameter.dataset.name, parameter.dataset.name_original)
            for parameter in self.parameters
            if isinstance(parameter, ParameterModel)
        )
        data = []
        # for each combination of resolution and dataset create a new DataFrame with the columns,
        # narrowed to the stations that combination's product actually forecasts for
        for resolution, dataset, dataset_original in resolutions_and_datasets:
            df_dataset = df_raw
            covered = self._covered_station_ids(dataset_original)
            if covered is not None and self._narrows_rather_than_empties(covered, df_dataset, dataset_original):
                df_dataset = df_dataset.filter(pl.col("station_id").is_in(covered))
                df_dataset = self._with_stations_the_catalogue_omits(df_dataset, covered, dataset_original)
            data.append(
                df_dataset.with_columns(
                    pl.lit(resolution, pl.String).alias("resolution"),
                    pl.lit(dataset, pl.String).alias("dataset"),
                ),
            )
        # after the stations the catalogue omits are added: Tripoli is described by the run alone (GH-2646)
        # the names are written properly last: `WMO_ID_CORRECTIONS` knows the stations by the catalogue's spelling
        return write_station_names(with_wmo_id_of_station_id(correct_station_positions(pl.concat(data)))).lazy()
