# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""LHMT (Lietuvos hidrometeorologijos tarnyba) observation provider.

LHMT publishes hourly observations from its Lithuanian station network through the key-less
``api.meteo.lt`` JSON REST API: a station list (``/v1/stations``) and per-station, per-day
observation days (``/v1/stations/{code}/observations/{YYYY-MM-DD}``). History reaches back to
roughly 2016.

See ``metadata.py`` for the field/unit background and ``parser.py`` for the response shapes.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import DownloadError, NoInternetError, ProviderRateLimitError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.lhmt.observation.metadata import LhmtObservationMetadata
from wetterdienst.provider.lhmt.observation.parser import parse_lhmt_observations, parse_lhmt_stations
from wetterdienst.util.network import _without_url_secrets, download_file, drop_cached_file

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from io import BytesIO

    from typing_extensions import Unpack

    from wetterdienst.model.metadata import DatasetModel, ParameterModel
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowOptions
    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

_BASE_URL = "https://api.meteo.lt/v1"
_STATIONS_URL = f"{_BASE_URL}/stations"

#: how long after a day has ended its file is still fetched again at the short expiry, before it is kept for good. Our
#: choice (GH-3929): api.meteo.lt states no time at which a day is final, so a late reading that is filed after midnight
#: is given this long to arrive
_DAY_SETTLED_AFTER = dt.timedelta(hours=6)

#: how long a settled day is kept that the API answers without observations (GH-5407). It may be a gap for good, or
#: something that is gone at the next request, which nothing in the answer tells. Not kept at all, a station with years
#: of such days would ask for each of them at every request, against 180 requests a minute and 20,000 a day
_EMPTY_DAY_KEPT = dt.timedelta(days=1)


def _now() -> dt.datetime:
    """Give the time the age of a day is taken against (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


def _day_settled_at(day: dt.date) -> dt.datetime:
    """Give the moment the file of a UTC day is kept for good: `_DAY_SETTLED_AFTER` after the day ended.

    A day ends at 00:00 UTC of the next one.
    """
    return dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tzinfo=dt.UTC) + _DAY_SETTLED_AFTER


def _day_expiry(day: dt.date) -> CacheExpiry:
    """Say how long the file of a UTC day is kept: five minutes until its grace is over, then for good.

    A day without observations is asked for again after `_EMPTY_DAY_KEPT` all the same.
    """
    return CacheExpiry.FIVE_MINUTES if _now() < _day_settled_at(day) else CacheExpiry.INFINITE


#: the archive reaches back to roughly 2016, with a margin. The station list has no start dates, and a day before the
#: record is a 404, which is asked for again at every request
_FIRST_YEAR = 2014


def _days(start: dt.datetime, end: dt.datetime) -> Iterator[dt.date]:
    """Yield each UTC calendar date in ``[start, end]`` inclusive.

    Observation days are UTC, the zone of the request's bounds, so the bounds' dates are the days.
    """
    day = start.date()
    last = end.date()
    while day <= last:
        yield day
        day += dt.timedelta(days=1)


class LhmtObservationValues(TimeseriesValues):
    """Values class for LHMT observation data."""

    #: whether a day without observations could not be fetched again in this walk, after which no other one is tried:
    #: a host that is down would be waited for once a day
    _refetch_failed = False

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,  # noqa: ARG002
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: dt.datetime | None,
        end: dt.datetime | None,
    ) -> int:
        window = self._read_window(station_id, start, end, first_year=_FIRST_YEAR)
        return (window[1].date() - window[0].date()).days + 1 if window else 0

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,  # noqa: ARG002
    ) -> pl.DataFrame:
        # the per-day endpoint requires a date range to address the days to fetch
        window = self._read_window(station_id, self._sr.start, self._sr.end, first_year=_FIRST_YEAR)
        if window is None:
            return pl.DataFrame()

        settings = cast("Settings", self._sr.request.settings)
        frames = []
        for day in _days(*window):
            df = self._read_day(station_id, day, settings)
            if not df.is_empty():
                frames.append(df)
        return pl.concat(frames) if frames else pl.DataFrame()

    def query(self, **rows: Unpack[RowOptions]) -> Iterator[ValuesResult]:
        """Query the stations, remembering for as long as the walk runs that a day could not be fetched again."""
        self._begin_or_end_walk()
        try:
            yield from super().query(**rows)
        finally:
            self._begin_or_end_walk()

    def _forget_walk_state(self) -> None:
        self._refetch_failed = False

    def _read_day(self, station_id: str, day: dt.date, settings: Settings) -> pl.DataFrame:
        file, ttl = self._download_day(station_id, day, settings)
        if file is None:
            return pl.DataFrame()
        try:
            df = self._parse_day(file, ttl, settings)
        except DownloadError:
            if not file.from_cache:
                raise
            # a copy an older version kept for good: it is gone now, and LHMT has not been asked yet
            file, ttl = self._download_day(station_id, day, settings)
            return pl.DataFrame() if file is None else self._parse_day(file, ttl, settings)
        if df.is_empty() and ttl is CacheExpiry.INFINITE and file.from_cache and file.cached_at is not None:
            # no day without observations is kept for good: an old copy of one is fetched again
            kept_since = (_now() - _EMPTY_DAY_KEPT).timestamp()
            if file.cached_at < kept_since and not self._refetch_failed:
                return self._read_empty_day_again(station_id, day, kept_since, settings)
        return df

    def _read_empty_day_again(
        self, station_id: str, day: dt.date, kept_since: float, settings: Settings
    ) -> pl.DataFrame:
        """Fetch a day again whose copy has no observations; where that fails, the day stays without them."""
        try:
            file, ttl = self._download_day(station_id, day, settings, fetched_since=kept_since)
            return pl.DataFrame() if file is None else self._parse_day(file, ttl, settings)
        except ProviderRateLimitError:
            raise
        except (DownloadError, NoInternetError) as error:
            self._refetch_failed = True
            log.warning(f"LHMT could not be asked again ({error}): days without observations stay as they were")
            return pl.DataFrame()

    def _download_day(
        self, station_id: str, day: dt.date, settings: Settings, *, fetched_since: float | None = None
    ) -> tuple[File | None, CacheExpiry]:
        """Download the file of a day, None where there is none, and say how long it is kept."""
        url = f"{_BASE_URL}/stations/{station_id}/observations/{day.isoformat()}"
        # a settled past day is immutable, so it can be cached indefinitely; the current (still filling) day, and
        # the one that ended not long ago, need a short cache. This keeps repeated historical queries off the network
        # and well under the api.meteo.lt request-rate limit.
        ttl = _day_expiry(day)
        # a copy that went into the directory of what is kept for good before the grace was over (by a version without
        # it, or inside what is the grace now) may lack what was filed late: it is fetched once more
        refetch_before = _day_settled_at(day).timestamp() if ttl is CacheExpiry.INFINITE else None
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
            refetch_before=refetch_before if fetched_since is None else fetched_since,
            # the address is built without a listing
            retry_missing=False,
        )
        # a day before the station's record is a 404 and simply contributes no rows; any other
        # failure -- a timeout, a 5xx after the retries -- is an outage, which swallowed would read as
        # a day without observations (GH-2461). A failed connection raises at the first day, so that
        # the request does not wait for the connection to fail once per remaining day (GH-2620, GH-2640)
        if file.status != 404:
            file.raise_if_exception()
        if isinstance(file.content, Exception):
            log.debug(f"No LHMT data at {url}: {file.content}")
            return None, ttl
        return file, ttl

    def _parse_day(self, file: File, ttl: CacheExpiry, settings: Settings) -> pl.DataFrame:
        try:
            return parse_lhmt_observations(cast("BytesIO", file.content).read())
        except ValueError as error:
            # a 200 that is no day of observations (an HTML page of an outage or of a proxy) is no answer: its copy
            # would else be read for good. Without a cooldown, which would keep the second one
            drop_cached_file(
                file.url,
                settings.cache_dir,
                ttl,
                settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
                cooldown=False,
            )
            raise DownloadError(
                _without_url_secrets(file.url), f"LHMT's answer is no day of observations ({error})"
            ) from None


@dataclass(kw_only=True)
class LhmtObservationRequest(TimeseriesRequest):
    """Request class for LHMT (Lietuvos hidrometeorologijos tarnyba) observation data."""

    metadata = LhmtObservationMetadata
    _values = LhmtObservationValues

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=_STATIONS_URL,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # the catalogue is one required file, so any failure of it -- a 404 included -- is an outage,
        # which swallowed would read as a network without stations (GH-2519). A failed connection
        # (NoInternetError) is raised as well (GH-2640)
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        # the catalogue is provider-wide; the core tags it with the single (resolution, dataset)
        return parse_lhmt_stations(file.content.read()).lazy()
