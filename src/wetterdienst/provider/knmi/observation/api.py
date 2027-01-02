# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""KNMI (Netherlands) observation data provider.

The values are read from KNMI's EDR API (`edr`), which answers a range of several stations in one request. Until GH-3928
they were read from the Open Data API, which serves one NetCDF file for every timestamp and every station at once: a
station's time series was one file for each of its moments, a year of hourly values 8,760 requests of a quota of 1,000
an hour. The EDR API is a separate API with its own key, `WD_AUTH__KNMI_EDR`.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import CredentialMissingError, RequestError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.station_ids import wigos_id_expr
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.knmi.observation import edr
from wetterdienst.provider.knmi.observation.grid import CALENDAR_RESOLUTIONS, floor
from wetterdienst.provider.knmi.observation.metadata import KnmiObservationMetadata
from wetterdienst.provider.knmi.observation.parser import knmi_readings, without_rows_before_the_variable
from wetterdienst.provider.knmi.observation.stations import read_stations, warn_undated
from wetterdienst.settings import Settings
from wetterdienst.util.network import cached_copy_is_held, download_file
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download, records_warnings

if TYPE_CHECKING:
    from collections.abc import Sequence

    from wetterdienst.model.result import StationsResult

log = logging.getLogger(__name__)

#: The types of station of the list (compared stripped and in lower case) that only the 10-minute dataset holds: the
#: four
#: fog stations (Assendelft 06233, Muiden 06236, Nieuw-Vennep 06237 and Nieuwkoop 06238) were in the 10-minute files of
#: 2014 to 2024 and in none of the hourly, daily, monthly and annual ones of 1901 to 2026 (read 2026-11-11).
#: "Fog station/Meteo site" (Voorschoten 06215) is in them all and is not this type.
_TEN_MINUTE_ONLY_TYPES = frozenset({"fog station"})

#: The WMO blocks of the stations a dataset does not hold although the list has them: block 78, the Caribbean
#: Netherlands (Saba 78871, Sint Eustatius 78873, Bonaire 78990), has daily and monthly values (2026) and no annual
#: ones: the annual collection answers 404 for them (read 2026-11-12).
_BLOCKS_NOT_IN_DATASET = {Resolution.ANNUAL: ("78",)}

#: How old the end of the interval a chunk covers must be for its content to be kept long. Before it a chunk is kept for
#: five minutes (GH-3927): the line was drawn at six hours, and it is no measured moment of settling. What was measured
#: (2026-11-11) is that the hourly files were made 5.5 to 78 hours after their hour, at a median of 25.
_SETTLED_AFTER = dt.timedelta(hours=6)

#: How long a check of the key is kept, which only an acceptance is: a key that is revoked stops reading valid within
#: the
#: minute
_PROBE_EXPIRY = CacheExpiry.ONE_MINUTE


def _now() -> dt.datetime:
    """Give the time the age of a chunk and the end of the data are taken against (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


def _chunk_expiry(end: dt.datetime | None) -> CacheExpiry:
    """Say how long the content of a chunk is kept, by the end of the interval it covers (GH-3927).

    A chunk whose end is younger than `_SETTLED_AFTER` is kept for `CacheExpiry.FIVE_MINUTES`: it is asked again for
    what KNMI has added since. An older one is kept for `CacheExpiry.TWELVE_HOURS`. That is no claim that it is final,
    for no age makes a chunk so (GH-4008, read 2026-11-11): KNMI validates the hourly and the daily values one to four
    weeks after their period and replaces them then, in batches, and corrects older ones now and then, a few at a time.
    So the twelve hours are no longer than a replaced value takes to be read again: the cap, not the age, limits how
    stale
    a copy is. A chunk whose end is not known counts as young.
    """
    if end is None:
        return CacheExpiry.FIVE_MINUTES
    if end.tzinfo is None:
        end = end.replace(tzinfo=dt.UTC)
    if _now() - end < _SETTLED_AFTER:
        return CacheExpiry.FIVE_MINUTES
    return CacheExpiry.TWELVE_HOURS


def _resolution_of(parameter_or_dataset: ParameterModel | DatasetModel) -> Resolution:
    """Return the Resolution enum for a parsed parameter or whole-dataset selection."""
    dataset = parameter_or_dataset.dataset if isinstance(parameter_or_dataset, ParameterModel) else parameter_or_dataset
    return dataset.resolution.value


def _probe_key(settings: Settings) -> bool | None:
    """Ask the API for its landing page (1 KB) with the key: True if it is accepted, False if it is refused, else None.

    A 401 or a 403 is answered by the gateway before the quota, so a refusal costs none; an acceptance costs one request
    and is kept for a minute. One attempt: it is a question about now. None for what says nothing of the key: no
    network, a 429, a 5xx, and a 403 whose body says `Quota exceeded` (the gateway answers a key that is fine and used
    up for the hour with the status of a key it refuses, GH-4046), which is read from the body the download kept
    (`edr.read_quota_exceeded`).
    """
    if not settings.auth.knmi_edr:
        return False
    url = f"{edr.EDR_BASE_URL}/"
    kwargs = edr.client_kwargs(settings)
    file = download_file(
        url=url,
        cache_dir=settings.cache_dir,
        ttl=_PROBE_EXPIRY,
        client_kwargs=kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
        attempts=1,
    )
    if not isinstance(file.content, Exception):
        return True
    if file.status == 403 and edr.read_quota_exceeded(file) is not None:
        log.warning("Could not check the KNMI EDR key: its quota of the hour is used up")
        return None
    if file.status in {401, 403}:
        return False
    log.warning("Could not check the KNMI EDR key (status %s)", file.status)
    return None


@dataclass(frozen=True)
class _EdrRead:
    """What the EDR API gave of a station: the readings of it, as `knmi_readings` makes them, None if it gave none."""

    frame: pl.DataFrame | None


class KnmiObservationValues(TimeseriesValues):
    """Values class for KNMI observation data."""

    # the query of its URLs names stations, time and parameters; its credential, if any, is a header
    _source_query_is_public = True

    def __post_init__(self) -> None:
        """Post-initialization of the KnmiObservationValues class."""
        super().__post_init__()
        # the reader of the API of the query in hand, and what it has read for the stations that follow the one in hand
        # (`_edr_read`): both belong to one walk (`_walk`)
        self._edr: edr.EdrReader | None = None
        self._edr_reads: dict[tuple[str, str], dict[str, edr.Reading]] = {}
        #: the requests `_check_quota` has counted for this walk
        self._requests_counted = 0

    def _check_walk(self) -> None:
        """Refuse a walk that cannot be read within the quota of the key for an hour."""
        self._check_quota()

    def _forget_walk_state(self) -> None:
        self._edr = None
        self._edr_reads.clear()
        self._requests_counted = 0

    def _count_files(self, station_ids: Sequence[str], start: dt.datetime | None, end: dt.datetime | None) -> int:
        """Count the requests, of several stations each, as for the quota of the key (`_check_quota`)."""
        settings = cast("Settings", self._sr.request.settings)
        if not start or not end or "wigos_id" not in self._sr.df.columns:
            return 0
        requests = 0
        for resolution_name, dataset_name in self._sr.df.select("resolution", "dataset").unique().rows():
            dataset = self._sr.request.metadata[resolution_name][dataset_name]
            resolution = dataset.resolution.value
            bounds = edr.stamp_bounds(start, end, resolution, _now())
            if bounds is None:
                continue
            rows = (
                self._sr.df.filter((pl.col("resolution") == resolution_name) & (pl.col("dataset") == dataset_name))
                .filter(pl.col("station_id").is_in(list(station_ids)))
                .select("station_id", "wigos_id")
                .unique(subset="station_id", maintain_order=True)
                .rows()
            )
            rows = [row for row in rows if edr.is_wsi(row[1])]
            if rows:
                requests += self._count_requests(settings, dataset, resolution, bounds, rows, exact=self._walk_held)
        return requests

    def _check_quota(self) -> None:
        """Refuse a walk that takes more requests than the quota of the key for an hour, before anything is asked.

        The requests are counted as the walk makes them (`edr.estimate_requests`, batch by batch), less those whose
        answer the cache holds, and with them those of the reader of the reference years of `statistics`, where it has
        one of its own. A walk that stops where the data says (summary) reads the one station in hand, and a few of
        them, and is left alone.

        Raises:
            RequestError: the walk takes more than `edr.MAX_REQUESTS` requests that are not cached.

        """
        if not self._fetch_ahead_allowed:
            return
        reader = cast("KnmiObservationValues | None", self._reference[1] if self._reference else None)
        # the rounds of an interpolation are one query to the quota
        total = self._requests_counted
        # what is added up has to be exact: what the cache holds is counted out of each part, and a request both
        # readers ask for is one, which the cache answers the second time. Not without a cache, where it is sent twice;
        # an answer with no data is not kept either (GH-5407), which cannot be told before it is asked
        exact = self._walk_held or reader is not None
        cache_disabled = cast("Settings", self._sr.request.settings).cache_disable
        asked: set[str] | None = None if cache_disabled else set()
        total += self._requests_of_walk(exact=exact, asked=asked)
        of_reference = 0 if reader is None else reader._requests_of_walk(exact=exact, asked=asked)  # noqa: SLF001
        total += of_reference
        if total > edr.MAX_REQUESTS:
            shorter = ", or a shorter `reference` period" if of_reference else ""
            msg = (
                f"This query takes {total:,} requests of KNMI's EDR API, which allows {edr.MAX_REQUESTS:,} an hour "
                f"for a key. Ask for a narrower range or fewer stations{shorter} (the stations of one query that are "
                "read together share a request, a shorter range fits more of them in one). An interpolation takes a "
                "shorter range or a smaller station distance."
            )
            raise RequestError(msg)
        self._requests_counted = total - of_reference

    def _requests_of_walk(self, *, exact: bool, asked: set[str] | None) -> int:
        """Count the requests the window of these values takes of the stations the walk reads."""
        settings = cast("Settings", self._sr.request.settings)
        start_date, end_date = self._sr.start, self._sr.end
        if not start_date or not end_date or "wigos_id" not in self._sr.df.columns:
            return 0
        total = 0
        for resolution_name, dataset_name in self._sr.df.select("resolution", "dataset").unique().rows():
            dataset = self._sr.request.metadata[resolution_name][dataset_name]
            resolution = dataset.resolution.value
            bounds = edr.stamp_bounds(start_date, end_date, resolution, _now())
            if bounds is None:
                continue
            rows = (
                self._sr.df.filter((pl.col("resolution") == resolution_name) & (pl.col("dataset") == dataset_name))
                .select("station_id", "wigos_id")
                .unique(subset="station_id", maintain_order=True)
                .rows()
            )
            rows = [row for row in rows if edr.is_wsi(row[1])]
            if self._sr._rank:  # noqa: SLF001
                rows = rows[: self._sr._rank]  # noqa: SLF001
            total += self._count_requests(settings, dataset, resolution, bounds, rows, exact=exact, asked=asked)
        return total

    def _count_requests(
        self,
        settings: Settings,
        dataset: DatasetModel,
        resolution: Resolution,
        bounds: tuple[dt.datetime, dt.datetime],
        rows: list[tuple[str, str]],
        *,
        exact: bool = False,
        asked: set[str] | None = None,
    ) -> int:
        """Count the requests of one dataset that the cache does not hold, in the walk's batches."""
        first, last = bounds
        names = [parameter.name_original for parameter in dataset.parameters]
        batch = edr.room(edr.count_stamps(first, last, resolution), len(names))
        planned = edr.estimate_requests(
            len(rows), first, last, resolution=resolution, now=_now(), parameters=len(names), batch=batch
        )
        if planned <= edr.MAX_REQUESTS and not exact:
            # what the cache holds can only make it fewer. Counts that are added up must be exact
            return planned
        uncached = 0
        kwargs = edr.client_kwargs(settings)
        for start in range(0, len(rows), batch):
            group = rows[start : start + batch]
            for chunk, size in edr.plan_requests(
                len(group), first, last, resolution=resolution, now=_now(), parameters=len(names)
            ):
                for i in range(0, len(group), size):
                    url = edr.request_url(
                        edr.COLLECTION_BY_RESOLUTION[resolution],
                        [wsi for _, wsi in group[i : i + size]],
                        names,
                        chunk,
                        resolution,
                    )
                    held = cached_copy_is_held(
                        url,
                        settings.cache_dir,
                        _chunk_expiry(edr.to_edr_stamp(chunk.last, resolution)),
                        kwargs,
                        cache_disable=settings.cache_disable,
                        use_certifi=settings.use_certifi,
                    )
                    if not held and (asked is None or url not in asked):
                        uncached += 1
                        if asked is not None:
                            asked.add(url)
        return uncached

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, DatasetModel):
            dataset = parameter_or_dataset
        elif isinstance(parameter_or_dataset, ParameterModel):
            dataset = parameter_or_dataset.dataset
        else:
            return pl.DataFrame()
        request = cast("KnmiObservationRequest", self._sr.request)
        if (status := request._refused_dates.get(station_id)) is not None:  # noqa: SLF001
            warn_undated(station_id, status)
        settings = cast("Settings", self._sr.request.settings)
        start_date = self._sr.start
        end_date = self._sr.end
        if not start_date or not end_date or not settings.auth.knmi_edr:
            return pl.DataFrame()
        # the parameters asked of the API are all of the dataset, whichever were requested: the core judges a parameter
        # against its neighbours in the dataset (the maximum of a day against its mean and its minimum), so the frame
        # must hold them, and the same request is the same cached chunk for every parameter
        parameter_names = [parameter.name_original for parameter in dataset.parameters]
        read = self._edr_read(
            station_id, dataset, parameter_names, start_date=start_date, end_date=end_date, settings=settings
        )
        return pl.DataFrame() if read.frame is None else read.frame

    def _edr_read(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameter_names: list[str],
        *,
        start_date: dt.datetime,
        end_date: dt.datetime,
        settings: Settings,
    ) -> _EdrRead:
        """Read a station's range from the EDR API.

        The stations of the result that follow the one in hand are read with it (`_edr_batch`), their readings kept for
        when the walk comes to them. The requests are planned for them together (`edr.plan_requests`).
        """
        resolution = dataset.resolution.value
        bounds = edr.stamp_bounds(start_date, end_date, resolution, _now())
        if bounds is None:
            return _EdrRead(None)
        first, last = bounds
        reader = self._edr
        if reader is None:
            reader = self._edr = edr.EdrReader(settings, _chunk_expiry)
        reads = self._edr_reads.setdefault((dataset.resolution.name, dataset.name), {})
        if station_id not in reads:
            batch = self._edr_batch(
                station_id, dataset, reads, edr.count_stamps(first, last, resolution), len(parameter_names)
            )
            if not batch:
                return _EdrRead(None)
            plan = edr.plan_requests(
                len(batch), first, last, resolution=resolution, now=_now(), parameters=len(parameter_names)
            )
            reads.update(reader.read(batch, resolution, parameter_names, plan))
        reading = reads.pop(station_id, None)
        if station_id in reader.skipped:
            # the API refused the station: that is a request it turned down, and no evidence that it holds nothing
            note_skipped_download(SkipCause.REFUSED)
            return _EdrRead(None)
        if reading is None or not reading.frames:
            return _EdrRead(None)
        # the chunks are whole blocks of the calendar: cut to the stamps of the range
        raw = pl.concat(reading.frames).filter(pl.col("timestamp").is_between(first, last))
        raw = without_rows_before_the_variable(raw, resolution)
        if raw.is_empty():
            return _EdrRead(None)
        return _EdrRead(knmi_readings(raw, trace_codes=resolution not in CALENDAR_RESOLUTIONS))

    def _edr_batch(
        self, station_id: str, dataset: DatasetModel, reads: dict[str, edr.Reading], stamps: int, parameters: int
    ) -> list[tuple[str, str]]:
        """Give the station in hand and those after it in the result for the requests of the EDR API, as (id, WSI).

        Empty if the station in hand has no WIGOS identifier to ask by. As many as fit the memory that is held before
        the first is handed over (`edr.MEMORY_POINTS`: a long range is a station at a time, a day is all of them), and
        no more than `edr.STATIONS_AT_MOST`; only the station in hand where the walk stops where the data says
        (summary), and no more than the rank asked for.
        """
        if "wigos_id" not in self._sr.df.columns:
            return []
        df = self._sr.df.filter((pl.col("resolution") == dataset.resolution.name) & (pl.col("dataset") == dataset.name))
        rows = df.select("station_id", "wigos_id").unique(subset="station_id", maintain_order=True).rows()
        position = next((index for index, (identifier, _) in enumerate(rows) if identifier == station_id), None)
        if position is None or not edr.is_wsi(rows[position][1]):
            return []
        room = edr.room(stamps, parameters) if self._fetch_ahead_allowed else 1
        if self._sr._rank:  # noqa: SLF001
            room = min(room, self._sr._rank)  # noqa: SLF001
        batch = [rows[position]]
        for identifier, wsi in rows[position + 1 :]:
            if len(batch) >= room:
                break
            if (
                identifier not in reads
                and identifier not in (self._edr.skipped if self._edr else ())
                and edr.is_wsi(wsi)
            ):
                batch.append((identifier, wsi))
        return batch


def _stations_of(df: pl.DataFrame, resolution: Resolution) -> pl.DataFrame:
    """Give the stations of the list that have data at a resolution: without those that cannot."""
    first = edr.FIRST_STAMP[resolution]
    df = df.filter(pl.col("end_timestamp").is_null() | (pl.col("end_timestamp") >= first))
    if resolution in (Resolution.MINUTE_10, Resolution.HOURLY):
        # the end is that of the last day with a value of the daily collection, and the finer data runs past it: F16-A
        # has 10-minute values 12 hours after its last day, Hoorn-A about 40 hours, Soesterberg hourly ones 24 hours
        # (read 2026-11-12). The two days of the window buffer cover that; a day more keeps it with a buffer of 0
        df = df.with_columns(pl.col("end_timestamp") + pl.duration(days=1))
    if resolution != Resolution.MINUTE_10:
        kind = pl.col("type").str.strip_chars().str.to_lowercase()
        df = df.filter(~kind.is_in(_TEN_MINUTE_ONLY_TYPES))
    for block in _BLOCKS_NOT_IN_DATASET.get(resolution, ()):
        df = df.filter(~pl.col("station_id").str.starts_with(block))
    return df.drop("type")


@dataclass(kw_only=True)
class KnmiObservationRequest(TimeseriesRequest):
    """Request class for KNMI observation data."""

    metadata = KnmiObservationMetadata
    _values = KnmiObservationValues
    # each station is a request of the EDR API key's quota, 1,000 an hour (`edr.MAX_REQUESTS`)
    _station_read_costs_quota = True

    @classmethod
    def is_configured(cls) -> bool:  # noqa: D102
        return bool(Settings().auth.knmi_edr)

    @classmethod
    def is_valid(cls, settings: Settings | None = None) -> bool | None:  # noqa: D102
        return _probe_key(settings or Settings())

    def __post_init__(self) -> None:  # noqa: D105
        super().__post_init__()
        settings = cast("Settings", self.settings)
        if not settings.auth.knmi_edr:
            msg = (
                "KNMI Data Platform reads from its EDR API, which requires a key of that API. "
                f"Request one in the API Catalog at {edr.EDR_KEY_URL} "
                "(a key of the Open Data API does not work) "
                "and set WD_AUTH__KNMI_EDR=<api_key> (env var) "
                "or Settings(auth={'knmi_edr': '<api_key>'}) (Python)."
            )
            if settings.open_data_key_set:
                msg = (
                    "WD_AUTH__KNMI holds the key of KNMI's Open Data API, which wetterdienst no longer reads, and "
                    "the EDR API refuses it. " + msg
                )
            raise CredentialMissingError(msg)
        #: the stations whose dates the API refused in the last read of the list, with the status
        self._refused_dates: dict[str, int] = {}
        # When the whole request targets the daily resolution, snap start down to the day: a daily value is stamped
        # with its date, so a query beginning mid-day should include that day, and flooring start here (the one
        # filter the framework shares across resolutions) keeps the stamp on the date AND the day in range. The
        # 10-minute and the hourly values are stamped with the END of their interval, so an unaligned start
        # correctly excludes the interval that ends before it (the framework's [start, end] filter does
        # that). A mixed-resolution request has no single boundary and is left as-is.
        resolutions = {
            _resolution_of(parameter_or_dataset)
            for parameter_or_dataset in self.parameters
            if isinstance(parameter_or_dataset, (ParameterModel, DatasetModel))
        }
        # the same for a month and a year, which are stamped with their first day
        for resolution in (Resolution.DAILY, *CALENDAR_RESOLUTIONS):
            if self.start and resolutions == {resolution}:
                self.start = floor(cast("dt.datetime", self.start), resolution)

    @records_warnings()
    def all(self) -> StationsResult:
        """Get all stations, with a warning for each whose dates the API refused (GH-5313).

        A selection of them does not warn (`_stations_to_select_among`): a values request says it where it reads such a
        station, and not for one that nobody asked for. So a filtered station list does not say it.
        """
        result = super().all()
        # a resolution does not list every station of KNMI's list (`_stations_of`)
        listed = set(result.df.get_column("station_id"))
        for station_id, status in self._refused_dates.items():
            if station_id in listed:
                warn_undated(station_id, status)
        return result

    def _stations_to_select_among(self) -> pl.DataFrame:
        """Build the stations to select among: those `all()` lists, without its warnings of refused dates."""
        return super().all().df

    def _all(self) -> pl.LazyFrame:
        """Enumerate stations per requested resolution, from the list of the stations of KNMI's EDR API.

        The list is one for every resolution (`stations.read_stations`), of which a resolution lists the stations that
        have data in its dataset (`_stations_of`): the 10-minute network holds the fog stations that the other four do
        not, and no station of the 10-minute data closed before it.
        """
        settings = cast("Settings", self.settings)
        # in the order the request names them (a set would give the stations in the order of the hash seed of the
        # process, GH-3551)
        requested = dict.fromkeys(
            (parameter.dataset.resolution.value, parameter.dataset.resolution.name, parameter.dataset.name)
            for parameter in self.parameters
            if isinstance(parameter, ParameterModel)
        )
        if not requested:
            return pl.LazyFrame()
        self._refused_dates = {}
        stations = read_stations(settings, _now(), self._refused_dates)
        data = [
            _stations_of(stations, resolution).with_columns(
                pl.lit(resolution_name, dtype=pl.String).alias("resolution"),
                pl.lit(dataset, dtype=pl.String).alias("dataset"),
                # the id of a KNMI station is its WMO number only where its WIGOS identifier says so: the issuer
                # 20000 is the WMO's own, `0-20000-0-<WMO number>`. A station of the issuer 528 (Assendelft `06233`,
                # Horst `06392`) has a number of the Dutch scheme that only looks like one, so it has none
                pl.when(wigos_id_expr("wigos_id") == pl.format("0-20000-0-{}", pl.col("station_id")))
                .then(pl.col("station_id"))
                .alias("wmo_id")
                if "wigos_id" in stations.columns
                else pl.lit(None, dtype=pl.String).alias("wmo_id"),
            )
            for resolution, resolution_name, dataset in requested
        ]
        return pl.concat(data, how="diagonal").lazy()
