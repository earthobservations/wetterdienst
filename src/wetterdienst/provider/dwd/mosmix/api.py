# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""API for DWD MOSMIX data."""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import (
    InvalidEnumerationError,
    InvalidTimeIntervalError,
    IssueNotFoundError,
    NoInternetError,
    ProductOutOfSeasonError,
    ProviderRateLimitError,
)
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel
from wetterdienst.model.quality_flags import join_quality_flags, unpivot_with_raw
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.dwd.catalogue import MOSMIX_STATION_CATALOGUE_URL, read_mosmix_station_catalogue
from wetterdienst.provider.dwd.issue_coverage import warn_if_station_not_covered
from wetterdienst.provider.dwd.mosmix.access import KMLReader
from wetterdienst.provider.dwd.mosmix.metadata import DwdMosmixMetadata
from wetterdienst.util.datetime import refuse_span_with_offset
from wetterdienst.util.enumeration import parse_enumeration_from_template
from wetterdienst.util.network import list_remote_files_fsspec

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from wetterdienst.model.group_statistics import StatisticsRun
    from wetterdienst.model.metadata import ParameterModel
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowSelection
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

DWD_MOSMIX_S_PATH = "weather/local_forecasts/mos/MOSMIX_S/all_stations/kml/"
DWD_MOSMIX_L_PATH = "weather/local_forecasts/mos/MOSMIX_L/all_stations/kml/"
DWD_MOSMIX_L_STATIONS_PATH = "weather/local_forecasts/mos/MOSMIX_L/single_stations/"
DWD_MOSMIX_L_SINGLE_PATH = "weather/local_forecasts/mos/MOSMIX_L/single_stations/{station_id}/kml/"
DWD_MOSMIX_SNOW_PATH = "weather/local_forecasts/mos/MOSMIX-SNOW_S/all_stations/kml/"

#: Where the runs of each dataset are listed (`DwdMosmixRequest.available_issues`): MOSMIX-L from the directory of
#: one station, MOSMIX-S and MOSMIX-SNOW from the directory of all stations, which is every station's.
_ISSUE_PATHS = {
    "large": DWD_MOSMIX_L_SINGLE_PATH,
    "small": DWD_MOSMIX_S_PATH,
    "snow": DWD_MOSMIX_SNOW_PATH,
}

#: The 15 stations of the MOSMIX-SNOW run of 2026-11-14 19 UTC (the offline fixture,
#: `tests/provider/dwd/mosmix/MOSMIX-SNOW_S_2026111419_48.kmz`), all in the Bavarian Alps. Not what the stations of the
#: dataset are: those are the stations the newest run names (`DwdMosmixRequest._snow_station_ids`), so that a station
#: DWD adds is reachable. This is the answer only where no run can be read, which is out of season (the directory is
#: empty from May to October) or when it could not be listed or read. The MOSMIX catalogue lists 37 `Z9xx` stations and
#: cannot say which are the run's. `test_dwd_mosmix_snow` holds this list to the live run, so a change is noticed;
#: re-check then the extent of `hourly/snow` in `metadata.py` (national DE; an Austrian station makes it regional
#: DE/AT), which the live catalogue check would not notice, since its box covers Austrian border areas.
MOSMIX_SNOW_STATION_IDS = (
    "Z901",
    "Z905",
    "Z908",
    "Z912",
    "Z914",
    "Z916",
    "Z917",
    "Z919",
    "Z928",
    "Z932",
    "Z934",
    "Z936",
    "Z943",
    "Z944",
    "Z946",
)


class DwdMosmixStationGroup(Enum):
    """Enumeration for pointing to different mosmix station groups."""

    SINGLE_STATIONS = "single_stations"
    ALL_STATIONS = "all_stations"


class DwdForecastDate(Enum):
    """Enumeration for pointing to different mosmix dates."""

    LATEST = "latest"


# what a forecast is called. `.kmz` and not `.km[lz]`, though the directory is named `kml/` and an
# uncompressed forecast would be the plainer thing to publish in it: `KMLReader.fetch` hands every
# download to `ZipFileSystem`, which raises `BadZipFile: File is not a zip file` on a plain KML. So
# accepting `.kml` here would resolve to a file the reader cannot open -- and where DWD published
# both forms during a migration, prefer the one that fails. Widening this means teaching the reader
# first; until then the rule matches what can actually be read
_FORECAST_FILE = r"\.kmz$"
_LATEST_FILE = re.compile(r"LATEST.*" + _FORECAST_FILE, re.IGNORECASE)
# the alias of any product, for what a listing is counted as: MOSMIX-SNOW's is `aktuell`, which no run is read from
_ALIAS_FILE = re.compile(r"(?:LATEST|aktuell).*" + _FORECAST_FILE, re.IGNORECASE)


# the stations a ranked request reads a file for at first (`KMLReader(hold_first=...)`), or four times the `rank` where
# that is more: the walk of the nearest stations goes this far only where it passes over most of those it meets
_HELD_AT_FIRST = 100
# the share of the steps at an hour of the day a station has to have a value at, as a part of what it has at its fullest
# hour, for the hour to be one it gives an element at (`DwdMosmixValues._given_timestamps`)
_RHYTHM_HOUR_SHARE = 0.5


def _run_stamp_of(url: str) -> str | None:
    """Read the run a single URL is named for, or None -- `_run_stamp`'s rule, one name at a time."""
    match = re.search(rf"(?i)_(\d{{10}})(?:_[^.]*)?{_FORECAST_FILE}", url.rsplit("/", 1)[-1])
    return match.group(1) if match else None


def _run_stamp(urls: pl.Expr) -> pl.Expr:
    """Read the run a forecast file is named for, or null where the name does not carry one.

    The name says the run in three layouts -- ``MOSMIX_L_2026092203_01001.kmz`` for one station,
    ``MOSMIX_L_2026092203.kmz`` for all of them, ``MOSMIX_S_2026092205_240.kmz`` for S -- and taking
    the third ``_``-separated part read the first as a run, the second as ``2026092203.kmz`` with
    the extension still on it, and the ``LATEST`` alias of the second as ``LATEST.kmz``, which the
    filter written to drop ``LATEST`` does not match. Every row then met `conversion from str to
    datetime failed`, so the all-stations layout could not be asked for a run at all.

    Reading the ten digits DWD stamps a run with covers all three, and says null for a name that
    does not carry one: the ``LATEST`` alias of any layout, a README. Case-insensitive, as the
    alias rule beside it is -- DWD is consistently lowercase, and two rules that claim to be one
    rule should not differ in a dimension neither of them cares about.

    The forecast's own extension is part of the rule rather than "a name with ten digits in it
    somewhere", so that a companion file *carrying* the run stamp is dropped too. A
    ``MOSMIX_L_2026092203_01001.kmz.sha256`` beside its forecast would otherwise survive, two rows
    would match one run: a second lead time in one directory, `..._120.kmz` beside `..._240.kmz`.
    The callers sort and take the last, all of them, rather than the
    `IndexError` written for a run with no file. DWD publishes no such sidecar today, which is what
    makes this the kind of thing to settle while the rule is being written rather than after.
    """
    return urls.str.split("/").list.last().str.extract(rf"(?i)_(\d{{10}})(?:_[^.]*)?{_FORECAST_FILE}", 1)


def out_of_season_message(url: str, month: int) -> str:
    """Say why no MOSMIX-SNOW run is listed within `url`, in the month it is asked in.

    DWD publishes it from November to April only, and while there is snow: from May to October the season is the
    reason and says when to come back, from November to April the season is no reason and the message only says that
    no run is listed (and that DWD publishes it only while there is snow).
    """
    if 5 <= month <= 10:
        return (
            f"No MOSMIX-SNOW run is listed within {url}: DWD publishes it from November to April only, so there is "
            "no snow forecast to read until the winter."
        )
    return f"No MOSMIX-SNOW run is listed within {url}: DWD publishes it only while there is snow."


def _newest_run(urls: list[str]) -> str | None:
    """Give the newest run of a listing by the stamp its name carries, or None where it names no run."""
    runs = sorted((stamp, url) for url, stamp in ((u, _run_stamp_of(u)) for u in urls) if stamp is not None)
    return runs[-1][1] if runs else None


class DwdMosmixValues(TimeseriesValues[DatasetModel]):
    """Fetch weather mosmix data (KML/MOSMIX_S dataset)."""

    def __post_init__(self) -> None:
        """Post-initialization of the DwdMosmixValues class."""
        from typing import cast  # noqa: PLC0415

        super().__post_init__()
        rank = self._sr._rank  # noqa: SLF001
        datasets = self._sr.request._requested_datasets  # noqa: SLF001
        # a single station's file of MOSMIX-L holds that station alone, so there is nothing to leave out of it
        holds_every_station = cast("DwdMosmixRequest", self._sr.request).station_group == (
            DwdMosmixStationGroup.ALL_STATIONS
        ) or any(name != DwdMosmixMetadata.hourly.large.name for _, name in datasets)
        # one parsed file per dataset of the request, so that small + large (+ snow) parse each file once and not
        # the other dataset's again at every station (GH-4093)
        self.kml = KMLReader(
            # in the order the walk meets them, each once: the stations have a row per dataset
            station_ids=self._sr.station_id.unique(maintain_order=True).to_list(),
            settings=cast("Settings", self._sr.request.settings),
            keep_parsed=len(datasets),
            hold_first=None if rank is None or not holds_every_station else max(4 * rank, _HELD_AT_FIRST),
        )
        # the run of each file that holds every station, as looked up for the walk in hand (`_run_of_all_stations`)
        self._runs: dict[tuple[str, dt.datetime | DwdForecastDate], str] = {}
        # the station in hand and the files read for it, by dataset (`_collect_station_data` starts them afresh)
        self._station_id: str | None = None
        self._file_urls: dict[str, str] = {}

    def _walk(self, selection: RowSelection | None, statistics: StatisticsRun | None = None) -> Iterator[ValuesResult]:
        """Walk the stations, looking up each run anew: a later walk of these values may find a newer one."""
        self._runs.clear()
        yield from super()._walk(selection, statistics)

    def _run_of_all_stations(self, url: str, date: dt.datetime | DwdForecastDate, *, seasonal: bool = False) -> str:
        """Look up the run of a file that holds every station, once per walk (GH-5020).

        Looked up at each station, a run that is published during the walk would give the stations after it another
        run than those before it. A failed lookup is not kept: it raises.
        """
        from typing import cast  # noqa: PLC0415

        key = (url, date)
        if key not in self._runs:
            # `one_station_only=False` raises rather than answering `None`
            file_url = self.get_url_for_date(url, date, one_station_only=False, seasonal=seasonal)
            self._runs[key] = cast("str", file_url)
        return self._runs[key]

    def _collect_station_data(self, station_id: str, available_datasets: list[DatasetModel]) -> pl.DataFrame:
        """Collect the station's data, forgetting the files of the station before it.

        A dataset that is not available for this station is never read, and would keep the file of the station before
        it for `_given_timestamps`.
        """
        self._station_id = station_id
        self._file_urls.clear()
        return super()._collect_station_data(station_id, available_datasets)

    def _read_run(self, file_url: str, dataset: DatasetModel) -> None:
        """Read the run of a dataset and remember it as the file of the station in hand (`_given_timestamps`)."""
        steps_of = self._steps_of(dataset)
        if steps_of is None:
            self.kml.read(file_url)
        else:
            self.kml.read(file_url, steps_of)
        self._file_urls[dataset.name] = file_url

    def _steps_of(self, dataset: DatasetModel) -> list[str] | None:
        """Name the elements of a dataset whose steps `skip_empty` needs from the file, or None for none."""
        from typing import cast  # noqa: PLC0415

        if not self._sr.options.skip_empty:
            return None
        return [p.name_original for p in cast("Iterable[ParameterModel]", self._sr.parameters) if p.dataset == dataset]

    def _given_timestamps(self, parameter: ParameterModel) -> pl.Series | None:
        """Name the steps at which the station in hand is to give an element: those it has, and its real holes.

        MOSMIX gives some elements at some steps only, and at which differs by element and station: `TX` every 12th hour
        at one station, every 24th at another, `Rd02` at 06 and 07 UTC at many, `Sah` every 3rd hour and hourly while
        snow falls, and writes `-` for such a step as for a value that is missing. So that `skip_empty` measures a
        station against its own rhythm (GH-5023), a step without a value is a hole only where both hold:

        - it is at one of the station's hours of the day: one at which it has a value at least half as often (of the
          steps of the run) as at its fullest hour, so that the hours of a stretch it gives more often are not missed
          outside it;
        - the gap between the values around it is longer than the gap before and the gap after, so that a spacing the
          station keeps, however coarse, is its rhythm. Before the first value and after the last, it is at least as
          far from that value as the two values at that end are from each other.

        The steps are those at which some station of the file has a value (GH-4093), so that the run's horizon is no
        hole. A station that has a value at none of them (an element it never gives) is to give all of them. The file
        of a single station has no other to say which steps there are: they are the run's, at each hour of the day
        from the first to the last the station has a value at, so that an hour that is dark at the end of the run and
        not at its start (`RRad1`) is no hole.
        """
        url = self._file_urls.get(parameter.dataset.name)
        if url is None or self._station_id is None:
            return None
        given = self.kml.given_timesteps(url, parameter.name_original)
        if given is None:
            return None
        run_steps, own = self.kml.station_timesteps(url, self._station_id, parameter.name_original)
        single = bool(given) and self._reads_single_station_files(parameter.dataset)
        steps = pl.DataFrame({"timestamp": run_steps if single else given}, schema={"timestamp": pl.String}).select(
            pl.col("timestamp").str.to_datetime(format="%Y-%m-%dT%H:%M:%S%.fZ", time_zone="UTC"),
            pl.col("timestamp").is_in(own).alias("own"),
        )
        hour = pl.col("timestamp").dt.hour()
        if single:
            at_value = pl.when("own").then("timestamp")
            steps = steps.filter(pl.col("timestamp").is_between(at_value.min().over(hour), at_value.max().over(hour)))
        values = steps.filter("own").get_column("timestamp")
        if values.is_empty():
            return steps.get_column("timestamp")
        share = pl.col("own").mean().over(hour)
        # per value of the station, whether the gap to its next one is longer than the gaps beside it
        gap = pl.col("timestamp").shift(-1) - pl.col("timestamp")
        holes = steps.filter("own").select(
            "timestamp",
            ((gap > gap.shift(1)).fill_null(value=True) & (gap > gap.shift(-1)).fill_null(value=True)).alias("hole"),
        )
        # before the first value and after the last, a whole spacing of those beside it has to be missing; a single
        # value has none
        first, last = values[0], values[-1]
        no_spacing = dt.timedelta(0)
        first_gap, last_gap = (values[1] - first, last - values[-2]) if len(values) > 1 else (no_spacing, no_spacing)
        missed = (
            pl.when(pl.col("timestamp") < first)
            .then(first - pl.col("timestamp") >= first_gap)
            .when(pl.col("timestamp") > last)
            .then(pl.col("timestamp") - last >= last_gap)
            .otherwise(pl.col("hole"))
        )
        expected = pl.col("own") | ((share >= share.max() * _RHYTHM_HOUR_SHARE) & missed)
        return steps.join_asof(holes, on="timestamp").filter(expected).get_column("timestamp")

    def _reads_single_station_files(self, dataset: DatasetModel) -> bool:
        """Tell whether a dataset is read from a file for each station, as MOSMIX-L is by default."""
        from typing import cast  # noqa: PLC0415

        station_group = cast("DwdMosmixRequest", self._sr.request).station_group
        return dataset.name == DwdMosmixMetadata.hourly.large.name and station_group != (
            DwdMosmixStationGroup.ALL_STATIONS
        )

    @property
    def metadata(self) -> pl.DataFrame:
        """Get metadata DataFrame for the MOSMIX data."""
        return self._sr.df

    @staticmethod
    def adjust_datetime(datetime_: dt.datetime) -> dt.datetime:
        """Adjust datetime to MOSMIX release frequency.

        This is required for MOSMIX-L that is only released very 6 hours (3, 9, 15, 21).
        Datetime is floored to closest release time e.g. if hour is 14, it will be rounded to 9

        """
        regular_date = dt.datetime.fromordinal(datetime_.date().toordinal()).replace(hour=3, tzinfo=datetime_.tzinfo)
        if regular_date > datetime_:
            regular_date -= dt.timedelta(hours=6)
        delta_hours = (datetime_.hour - regular_date.hour) % 6
        return datetime_ - dt.timedelta(hours=delta_hours)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel,
    ) -> pl.DataFrame:
        """Collect MOSMIX data for a given station and parameter or dataset."""
        from typing import cast  # noqa: PLC0415

        stations = cast("DwdMosmixRequest", self._sr.request)
        # Shift issue date to 3, 9, 15, 21 hour format
        # After __post_init__, issue is always dt.datetime | DwdForecastDate (str is resolved)
        issue = cast("dt.datetime | DwdForecastDate", stations.issue)
        if issue is not DwdForecastDate.LATEST and parameter_or_dataset == DwdMosmixMetadata.hourly.large:
            issue = self.adjust_datetime(issue)
        df = self.read_mosmix(station_id=station_id, dataset=parameter_or_dataset, date=issue)
        if df is None or df.is_empty():
            return pl.DataFrame()
        df = unpivot_with_raw(df, index=["timestamp"])
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`); the stamp is a text,
        # which the core rejects, so it is read here, as the UTC its `Z` says
        df = df.select(
            "parameter",
            pl.col("timestamp").str.to_datetime(format="%Y-%m-%dT%H:%M:%S%.fZ", time_zone="UTC"),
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

    def read_mosmix(self, station_id: str, dataset: DatasetModel, date: dt.datetime | DwdForecastDate) -> pl.DataFrame:
        """Read MOSMIX data from the DWD server."""
        if dataset == DwdMosmixMetadata.hourly.small:
            return self.read_mosmix_small(station_id, date)
        if dataset == DwdMosmixMetadata.hourly.large:
            return self.read_mosmix_large(station_id, date)
        if dataset == DwdMosmixMetadata.hourly.snow:
            return self.read_mosmix_snow(station_id, date)
        msg = f"Dataset {dataset} not supported"
        raise KeyError(msg)

    def read_mosmix_small(self, station_id: str, date: DwdForecastDate | dt.datetime) -> pl.DataFrame:
        """Read single MOSMIX-S file for all stations or multiple files for single stations."""
        url = urljoin("https://opendata.dwd.de", DWD_MOSMIX_S_PATH)
        # MOSMIX-S publishes every station in one file, so an empty listing is never one station's
        # and there is no empty-frame branch here where `read_mosmix_large` has one
        file_url = self._run_of_all_stations(url, date)
        self._read_run(file_url, DwdMosmixMetadata.hourly.small)
        return self.kml.get_station_forecast(station_id)

    def read_mosmix_large(
        self,
        station_id: str,
        date: DwdForecastDate | dt.datetime,
    ) -> pl.DataFrame:
        """Read single MOSMIX-L file for all stations or multiple files for single stations."""
        from typing import cast  # noqa: PLC0415

        all_stations = cast("DwdMosmixRequest", self._sr.request).station_group == DwdMosmixStationGroup.ALL_STATIONS
        if all_stations:
            url = urljoin("https://opendata.dwd.de", DWD_MOSMIX_L_PATH)
        else:
            url = urljoin("https://opendata.dwd.de", DWD_MOSMIX_L_SINGLE_PATH).format(station_id=station_id)
        if all_stations:
            file_url = self._run_of_all_stations(url, date)
        else:
            file_url = self.get_url_for_date(url, date, one_station_only=True)
        if not file_url:
            return pl.DataFrame()
        self._read_run(file_url, DwdMosmixMetadata.hourly.large)
        return self.kml.get_station_forecast(station_id)

    def read_mosmix_snow(self, station_id: str, date: DwdForecastDate | dt.datetime) -> pl.DataFrame:
        """Read single MOSMIX-SNOW-S file for all stations.

        The product is published in the cadence and the KML layout of MOSMIX-S, an hour's run of 15 stations being
        10 KB. DWD publishes it from November to April only, and the directory is empty in the other months.
        """
        url = urljoin("https://opendata.dwd.de", DWD_MOSMIX_SNOW_PATH)
        file_url = self._run_of_all_stations(url, date, seasonal=True)
        self._read_run(file_url, DwdMosmixMetadata.hourly.snow)
        return self.kml.get_station_forecast(station_id)

    def get_url_for_date(
        self,
        url: str,
        date: dt.datetime | DwdForecastDate,
        *,
        one_station_only: bool,
        seasonal: bool = False,
    ) -> str | None:
        """Get the URL for a given date, or None where one station's directory names nothing.

        `None` rather than a raise, and only for a directory that names nothing, and only where
        that directory belongs to one station: DWD empties or retires a station's directory without
        warning, and a single one of those used to end a request for fifty stations, since nothing
        between here and `values.all()` catches. The other forty-nine have forecasts and are the
        answer the caller asked for. `dwd/dmo` has always made this split; mosmix raised because its
        return type said it must (GH-1949).

        The all-stations products have no such reading. One empty listing there is every station at
        once, so it cannot mean a station retired -- it means the listing failed or DWD moved the
        product, and `fs.find` swallowing an `OSError` makes those look identical to an empty
        directory. Answering `None` would turn a connection reset into an empty result for the
        whole request, exit 0 and HTTP 200. Those still raise.

        A directory that names files but no forecast still raises, being a statement about the
        product rather than about one station: it means what is published there is not what this
        knows how to read, which is worth a request ending over.

        A `seasonal` product (MOSMIX-SNOW, published from November to April) is empty for half the year,
        and an empty listing there is what the season says rather than a product that moved, so it is
        answered as what it is: an `IssueNotFoundError`, a 404 that names the season and the directory.
        It is no `StopIteration` and no cryptic `IndexError`, and an `IndexError` still, as before.
        """
        from typing import cast  # noqa: PLC0415

        urls = list_remote_files_fsspec(url, cast("Settings", self._sr.request.settings), CacheExpiry.NO_CACHE)
        if not urls:
            # answered before either branch reads the listing: an empty one fails differently in
            # each, and both in a way that names neither the directory nor what was looked for.
            #
            # A listing that failed raises -- a connection that could not be made as `NoInternetError`
            # (GH-2640) -- so what is empty here is a directory that holds nothing or that does not
            # exist, as the 404 of a station id that does not exist
            if seasonal:
                raise ProductOutOfSeasonError(out_of_season_message(url, dt.datetime.now(dt.UTC).month))
            message = f"No file listed within {url}; a missing directory lists as empty"
            if not one_station_only:
                raise IndexError(message)
            log.warning(message)
            return None

        if date == DwdForecastDate.LATEST:
            # the newest run the listing names, rather than the `LATEST` alias beside it. The two
            # are the same bytes -- the server answers one ETag, one content-length and one
            # Last-Modified for both, which is also what says the newest name is safe to read: one
            # inode under two names is a link made when the upload finished, not a name that
            # appears while 36 MB is still arriving. `dwd/road` and `dwd/dmo` have indexed the
            # named files on that basis for as long as they have existed -- but a run named
            # by its timestamp is that run for good, where the alias is a name whose content DWD
            # replaces every hour. Only the named one can be held, and `MOSMIX_S` is 36 MB
            # (GH-1945). `dwd/road` and `dwd/dmo` both index the named files and skip the alias.
            #
            # Newest by stamp, and by name after it -- `sorted` falls through to the URL where two
            # names carry one stamp, and `[-1]` takes the last of them. Every path here takes that
            # same end: the dated branch below, and the alias fallback, so asking for a run by name
            # and asking for the newest run cannot answer with different files. Only one file per
            # run exists today, `_run_stamp` matching `.kmz` alone, so either end is that file --
            # but a second lead time in one directory would make it matter
            runs = sorted((stamp, url_) for url_, stamp in ((u, _run_stamp_of(u)) for u in urls) if stamp is not None)
            if runs:
                return runs[-1][1]
            aliases = sorted(url_ for url_ in urls if _LATEST_FILE.search(url_.rsplit("/", 1)[-1]))
            if aliases:
                # the same end as every other path, so two alias forms -- a second lead time, which
                # `dwd/dmo` already publishes -- cannot answer differently from the run paths
                return aliases[-1]
            msg = f"Unable to find LATEST file within {url}"
            raise IndexError(msg)

        if date.tzinfo is not None:
            # converted only when it carries a zone, as in `dwd/dmo`: a naive date is UTC already,
            # which the run stamps compared below are, and `astimezone` would read it as the
            # host's local time (GH-2275)
            date = date.astimezone(dt.UTC).replace(tzinfo=None)

        df = pl.DataFrame({"url": urls}, orient="col")

        df = df.with_columns(_run_stamp(pl.col("url")).alias("timestamp"))

        df = df.filter(pl.col("timestamp").is_not_null())

        df = df.with_columns(
            pl.concat_str(
                [
                    pl.col("timestamp"),
                    pl.lit("00"),
                ]
            ).str.to_datetime("%Y%m%d%H%M"),
        )

        # the caller's only where the listing held forecasts, none of them of this issue: one holding
        # no forecast at all is the product's state, whichever issue was asked for
        listed = not df.is_empty()
        df = df.filter(pl.col("timestamp").eq(date))

        if df.is_empty():
            msg = f"Unable to find {date} file within {url}"
            if not listed:
                raise IndexError(msg)
            raise IssueNotFoundError(msg)

        # `.item()` raises on two rows rather than answering, and two rows are possible: a second
        # lead time in one directory (`..._120.kmz` beside `..._240.kmz`) carries one run stamp on
        # two names. Not `.kml` beside `.kmz`, which `_FORECAST_FILE` excludes a line above -- the
        # comment used to say that, and it was wrong.
        #
        # Last of the sort, which is what the `LATEST` branch takes, so asking for a run by name
        # and asking for the newest run answer with the same file rather than with different ones
        return cast("str", df.get_column("url").sort().last())


@dataclass(kw_only=True)
class DwdMosmixRequest(TimeseriesRequest):
    """Request MOSMIX data from the DWD server."""

    metadata = DwdMosmixMetadata
    _values = DwdMosmixValues
    # parameters
    issue: str | dt.datetime | DwdForecastDate = DwdForecastDate.LATEST
    station_group: DwdMosmixStationGroup = DwdMosmixStationGroup.SINGLE_STATIONS

    _url = MOSMIX_STATION_CATALOGUE_URL

    def _forecast_horizon_of(self, dataset: DatasetModel) -> dt.timedelta:
        """Give how far a run reaches: MOSMIX-L to +247 h, MOSMIX-S to +240 h, MOSMIX-SNOW to +48 h (GH-4939)."""
        return dt.timedelta(hours={"small": 240, "snow": 48}.get(dataset.name.lower(), 247))

    # per request, not per class: the stations of the newest MOSMIX-SNOW run, read once (`_snow_station_ids`); the
    # request sets it, so it is no constructor argument (`init=False`)
    _snow_stations: set[str] | None = dataclasses.field(default=None, init=False, repr=False, compare=False)

    @classmethod
    def available_issues(cls, station_id: str, settings: Settings, *, dataset: str = "large") -> list[dt.datetime]:
        """Return datetimes for which the files of a MOSMIX product exist on DWD's server.

        `dataset` names the product, as the datasets of the network do: `large` (MOSMIX-L, the default), `small`
        (MOSMIX-S) or `snow` (MOSMIX-SNOW). MOSMIX-L is listed from the directory of the one station, which is what a
        request reads by default (`DwdMosmixStationGroup.SINGLE_STATIONS`). MOSMIX-S and MOSMIX-SNOW are published as
        one file of all stations per run, so their runs are the same whatever `station_id` is, as for SWSMOS.

        The list is sorted in ascending order and contains only unique UTC datetimes.
        The LATEST symlink is excluded.

        Raises:
            InvalidEnumerationError: `dataset` is none of the three.

        """
        if dataset not in _ISSUE_PATHS:
            msg = f"dataset must be one of {', '.join(_ISSUE_PATHS)} for DWD MOSMIX issues (got {dataset!r})"
            raise InvalidEnumerationError(msg)
        url = urljoin("https://opendata.dwd.de", _ISSUE_PATHS[dataset].format(station_id=station_id))
        urls = list_remote_files_fsspec(url, settings, CacheExpiry.NO_CACHE)
        if not urls:
            if dataset == "snow":
                # empty from May to October, which is the season and no product that moved
                log.warning(out_of_season_message(url, dt.datetime.now(dt.UTC).month))
                return []
            # a directory that exists and holds nothing has no issues to name, which is an answer
            # rather than the `invalid series dtype: expected String, got null` an empty frame used
            # to raise here. Reached by a station whose directory DWD has emptied or retired, and
            # by a path that no longer exists, which `fs.find` answers with no entries.
            #
            # Warned about rather than simply answered, because a path that no longer exists lists as
            # empty too, as does the 404 of a station id that does not exist. A listing that failed
            # is not that: it raises, and offline it raises `NoInternetError` (GH-2640).
            #
            # a station MOSMIX-L does not cover has no directory at all: told as `values` tells it, `unknown-station`,
            # rather than left to read as no runs issued (GH-4566)
            if dataset == "large" and warn_if_station_not_covered(
                station_id,
                "DWD MOSMIX-L",
                urljoin("https://opendata.dwd.de", DWD_MOSMIX_L_STATIONS_PATH),
                settings,
            ):
                return []
            log.warning(f"No MOSMIX run listed within {url}; a missing directory lists as empty")
            return []
        df = pl.DataFrame({"url": urls}, orient="col")
        df = df.with_columns(_run_stamp(pl.col("url")).alias("timestamp"))
        df = df.filter(pl.col("timestamp").is_not_null())
        if df.is_empty():
            # the directory named things and none of them is a dated run, answered with `[]` that
            # reads as "this station publishes no runs" exactly as the empty listing did.
            #
            # Counted rather than diagnosed. An alias is a forecast and only a dated run is what
            # this lists, so a directory pruned back to its alias is not the renaming this warning
            # otherwise means -- but "every entry is an alias" stops being true the moment a
            # checksum sits beside it, and naming the wrong cause is worse than naming none. The
            # counts say which shape it is without guessing why
            #
            # A warning and not an `info` because a directory holding sixteen dated runs today and
            # only its alias tomorrow is a retention change worth seeing -- not because `info`
            # would go unheard, which it would not: `setup_logging` runs `basicConfig(level=INFO)`
            # for both the CLI and the REST API, so `info` reaches exactly those two
            # MOSMIX-SNOW names its alias `..._aktuell_48.kmz`, MOSMIX-S and -L `..._LATEST_...`
            aliases = sum(1 for listed in urls if _ALIAS_FILE.search(listed.rsplit("/", 1)[-1]))
            log.warning(
                f"No dated run listed within {url} ({len(urls)} entries, {aliases} of them the LATEST alias)",
            )
            return []
        df = df.with_columns(
            pl.concat_str([pl.col("timestamp"), pl.lit("00")])
            .str.to_datetime("%Y%m%d%H%M")
            .dt.replace_time_zone("UTC"),
        )
        return df.get_column("timestamp").unique().sort().to_list()

    def __post_init__(self) -> None:
        """Post-initialization of the DwdMosmixRequest class."""
        super().__post_init__()
        self.station_group = (
            parse_enumeration_from_template(self.station_group, DwdMosmixStationGroup)
            or DwdMosmixStationGroup.SINGLE_STATIONS
        )
        issue = self.issue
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
            # in UTC before it is floored, as `dwd/dmo` does: DWD stamps its runs in UTC. A naive
            # issue kept naive was read as the server's local time by `get_url_for_date`'s
            # `astimezone`, and one with an offset was floored in its own wall-clock hours -- to
            # 08:30 UTC for 14:30+05:30, and for MOSMIX-L to 07:00 UTC for 11:00+02:00 -- each a run
            # DWD never published (GH-2275)
            issue = issue.astimezone(ZoneInfo("UTC")) if issue.tzinfo else issue.replace(tzinfo=ZoneInfo("UTC"))
            issue = dt.datetime(issue.year, issue.month, issue.day, issue.hour, tzinfo=ZoneInfo("UTC"))
        self.issue = issue

    def _narrowed_by(self, dataset: DatasetModel) -> list[tuple[str, str | None]]:
        """Add what the request asks of the run to what it is held to (`parameter-without-rows`)."""
        narrowed = super()._narrowed_by(dataset)
        if isinstance(self.issue, dt.datetime):
            narrowed.append((f"the run issued {self.issue:%Y-%m-%d %H} UTC", None))
        return narrowed

    def _snow_station_ids(self, catalogue_ids: list[str]) -> set[str]:
        """Give the stations MOSMIX-SNOW forecasts for: those the newest run names that the catalogue lists.

        The run is 10 KB, read once per request (the listing for five minutes, a named run for twelve hours, as every
        MOSMIX run is held). Where no run is listed, as from May to October, or it could not be listed or read, the 15
        stations of `MOSMIX_SNOW_STATION_IDS` are the answer, with a warning for a failure: the dataset has stations
        out of season, and a request for values then says why it has no run. A station the run names that the
        catalogue does not list has no position and is none of the stations.
        """
        from typing import cast  # noqa: PLC0415

        if self._snow_stations is not None:
            return self._snow_stations
        settings = cast("Settings", self.settings)
        url = urljoin("https://opendata.dwd.de", DWD_MOSMIX_SNOW_PATH)
        named: set[str] = set()
        try:
            newest = _newest_run(list_remote_files_fsspec(url, settings, CacheExpiry.FILEINDEX))
            if newest is not None:
                reader = KMLReader(station_ids=catalogue_ids, settings=settings)
                reader.read(newest)
                named = set(reader.data)
        except (NoInternetError, ProviderRateLimitError):
            raise
        except Exception as ex:  # noqa: BLE001
            log.warning(
                f"Unable to read the stations the newest MOSMIX-SNOW run names within {url} ({ex!r}); "
                "listing the 15 stations known from the run of 2026-11-14"
            )
        self._snow_stations = named or set(MOSMIX_SNOW_STATION_IDS)
        return self._snow_stations

    def _all(self) -> pl.LazyFrame:
        """Read the MOSMIX station catalog from the DWD server and return a DataFrame."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        catalogue = read_mosmix_station_catalogue(settings, self._url)
        if catalogue.is_empty() or DwdMosmixMetadata.hourly.snow.name not in {
            name for _, name in self._requested_datasets
        }:
            # one catalogue for every dataset: the core copies it over the request's datasets
            return catalogue.lazy()
        # MOSMIX-SNOW forecasts for a few of the stations, which the catalogue does not say (`_snow_station_ids`), so
        # its stations are those and not the 5,000 of the catalogue that can only answer with no rows. A frame per
        # dataset, as a provider whose stations differ per dataset hands them (`TimeseriesRequest._all`)
        snow_stations = self._snow_station_ids(catalogue.get_column("station_id").to_list())
        frames = [
            (catalogue.filter(pl.col("station_id").is_in(snow_stations)) if name == "snow" else catalogue).with_columns(
                pl.lit(resolution, pl.String).alias("resolution"), pl.lit(name, pl.String).alias("dataset")
            )
            for resolution, name in self._requested_datasets
        ]
        return pl.concat(frames).lazy()
