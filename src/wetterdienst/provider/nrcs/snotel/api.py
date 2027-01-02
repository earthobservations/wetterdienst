# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""NRCS SNOTEL (USA) observation provider.

The snow and climate network of the USDA Natural Resources Conservation Service, read through the key-less AWDB REST
API of its National Water and Climate Center (https://wcc.sc.egov.usda.gov/awdbRestApi/): a station list
(``/services/v1/stations``) and, for a station, the values of the elements of a dataset over a window
(``/services/v1/data``), which is asked once per station and dataset, and for the hourly data once per year of the
window.

See ``metadata.py`` for the elements and units and ``parser.py`` for the shape of the answers.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from urllib.parse import quote

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import DatasetModel
from wetterdienst.model.request import TimeseriesRequest, local_date_end_key
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.nrcs.snotel.metadata import NrcsSnotelMetadata
from wetterdienst.provider.nrcs.snotel.parser import (
    DEFAULT_OFFSET,
    local_date_ends,
    parse_awdb_stations,
    parse_awdb_values,
    station_offsets,
)
from wetterdienst.util.network import _without_url_secrets, download_file, drop_cached_file

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from wetterdienst.model.metadata import ParameterModel
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_BASE_URL = "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1"
_STATIONS_URL = f"{_BASE_URL}/stations"
_DATA_URL = f"{_BASE_URL}/data"
#: the network code of the triplet of a station (``713:CO:SNTL``); the state is a wildcard, since an id is the
#: network's own (934 ids for 934 stations, 2026-12-17) and the answer names the triplet it found
_NETWORK = "SNTL"
#: the longest stretch one request of hourly values asks for: a year of one element is 8,760 values, and 6 years of
#: two (116,000 values, 6.6 MB) took 40 s of a request that answered (2026-12-17)
_HOURLY_CHUNK = dt.timedelta(days=366)
#: the longest stretch one request of daily values asks for: a record of 45 years of four elements is 3 MB and took 20 s
#: of a request that answered (2026-12-17), against a read timeout of 30 s
_DAILY_CHUNK = dt.timedelta(days=20 * 366)
#: what is not yet settled: the NWCC revises values (quality assurance from raw to provisional to approved), and the
#: last days are still being filled, so a chunk that reaches into them is read again soon; an older one hourly
_OPEN_AFTER = dt.timedelta(days=3)
_SETTLED_AFTER = dt.timedelta(days=60)


def _now() -> dt.datetime:
    """Give the time the age of a chunk is taken against (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


def _expiry(end: dt.datetime) -> CacheExpiry:
    """Say how long the answer for a window ending at `end` is kept.

    Five minutes where it reaches into the last days, which are still being filled, an hour for the weeks after,
    which the quality assurance still revises, and twelve hours for what is older: the NWCC says that the data "are
    subject to revision regardless of indicated Quality Assurance level", so none is kept for good.
    """
    age = _now() - end
    if age < _OPEN_AFTER:
        return CacheExpiry.FIVE_MINUTES
    if age < _SETTLED_AFTER:
        return CacheExpiry.ONE_HOUR
    return CacheExpiry.TWELVE_HOURS


def _checked(content: bytes, url: str, ttl: CacheExpiry, settings: Settings) -> bytes:
    """Give the answer back if it is the JSON list the API writes, else drop its cached copy and raise.

    A page that is no list (an HTML page of an outage or of a proxy, answered with a 200) is no answer, and read as
    one it would be a network without stations, kept for a day, or a station without values. An unknown station and
    a window without data are a real `[]`, which stays no data.
    """
    try:
        payload = json.loads(content)
    except ValueError:  # a `JSONDecodeError`, or a body that is no text at all
        payload = None
    # the API reports an element it could not read as an `error` of its entry, inside a 200 answer
    failed = (
        [
            str(entry["error"])
            for station in payload
            if isinstance(station, dict)
            for entry in station.get("data") or []
            if isinstance(entry, dict) and entry.get("error")
        ]
        if isinstance(payload, list)
        else []
    )
    if not isinstance(payload, list) or failed:
        drop_cached_file(
            url,
            settings.cache_dir,
            ttl,
            settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        reason = f"the API reports an error: {failed[0]}" if failed else "the answer is no list of stations or values"
        raise DownloadError(_without_url_secrets(url), reason)
    return content


def _floor_to_day(value: dt.datetime) -> dt.datetime:
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _chunks(
    start: dt.datetime, end: dt.datetime, step: dt.timedelta | None
) -> Iterator[tuple[dt.datetime, dt.datetime]]:
    """Cut the window into the stretches asked for one at a time, the first begin to the last end, inclusive."""
    if step is None:
        yield start, end
        return
    cursor = start
    while cursor <= end:
        stop = min(cursor + step - dt.timedelta(hours=1), end)
        yield cursor, stop
        cursor = stop + dt.timedelta(hours=1)


#: the year before which no series begins, for a station the list gives no start: the snow courses of the 1930s
_FIRST_YEAR = 1930


class NrcsSnotelValues(TimeseriesValues):
    """Values class for the NRCS SNOTEL network."""

    # the query of its URLs names stations, time and parameters; its credential, if any, is a header
    _source_query_is_public = True

    _station_offsets_cache: dict[str, float] | None = None

    def _offsets(self, settings: Settings) -> dict[str, float]:
        """Map the id of a station to the offset of its time zone from UTC in hours, from the station list."""
        if self._station_offsets_cache is None:
            self._station_offsets_cache = station_offsets(_download_stations(settings))
        return self._station_offsets_cache

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: dt.datetime | None,
        end: dt.datetime | None,
    ) -> int:
        window = self._read_window(station_id, start, end, first_year=_FIRST_YEAR)
        if window is None:
            return 0
        step = _HOURLY_CHUNK if dataset.resolution.name == "hourly" else _DAILY_CHUNK
        return sum(1 for _ in _chunks(*window, step))

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        dataset = (
            parameter_or_dataset if isinstance(parameter_or_dataset, DatasetModel) else parameter_or_dataset.dataset
        )
        window = self._read_window(station_id, self._sr.start, self._sr.end, first_year=_FIRST_YEAR)
        if window is None:
            return pl.DataFrame()
        settings = cast("Settings", self._sr.request.settings)
        hourly = dataset.resolution.name == "hourly"
        elements = [parameter.name_original for parameter in dataset.parameters]
        if hourly:
            # a station that is not in the list, or that has no offset in it, is read at the offset of nearly all (-8)
            shift = dt.timedelta(hours=self._offsets(settings).get(station_id, DEFAULT_OFFSET))
            # the window in the station's own standard time, which the API asks for and writes its hours in
            start, end = window[0] + shift, window[1] + shift
            windows = _chunks(start.replace(minute=0, second=0, microsecond=0), end, _HOURLY_CHUNK)
            fmt = "%Y-%m-%d %H:%M"
        else:
            shift = dt.timedelta()
            windows = _chunks(_floor_to_day(window[0]), _floor_to_day(window[1]), _DAILY_CHUNK)
            fmt = "%Y-%m-%d"
        frames = []
        for begin, finish in windows:
            content = self._download(
                station_id,
                elements=elements,
                duration="HOURLY" if hourly else "DAILY",
                begin=begin.strftime(fmt),
                end=finish.strftime(fmt),
                settings=settings,
            )
            if content is None:
                continue
            df = parse_awdb_values(content, elements, hourly=hourly, shift=shift)
            if not df.is_empty():
                frames.append(df)
        return pl.concat(frames) if frames else pl.DataFrame()

    def _download(
        self,
        station_id: str,
        *,
        elements: list[str],
        duration: str,
        begin: str,
        end: str,
        settings: Settings,
    ) -> bytes | None:
        query = {
            "stationTriplets": f"{station_id}:*:{_NETWORK}",
            # the name of a parameter has an underscore where the API has the colon of the depth: `STO_-2` is `STO:-2`
            "elements": ",".join(element.replace("_", ":") for element in elements),
            "duration": duration,
            "beginDate": begin,
            "endDate": end,
            "returnFlags": "true",
        }
        if duration == "DAILY":
            # an element that is a reading is the reading at the START of the day ("Instantaneous - Start of Day" of
            # the NWCC's report generator), which the stamp of the date says; the API's default is the END of it, the
            # reading of midnight a day later, which the report generator calls the end of day
            query["periodRef"] = "START"
        url = f"{_DATA_URL}?" + "&".join(f"{key}={quote(value, safe=':,*-')}" for key, value in query.items())
        # the end of a window in the station's time is a stamp of the station, and its age against now is within a
        # day of the UTC one, which the expiry does not need to know
        stop = dt.datetime.strptime(end[:10], "%Y-%m-%d").replace(tzinfo=dt.UTC)
        ttl = _expiry(stop)
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # the API answers an unknown station and a window without values with a 200 and `[]`, so a 404 or a failure
        # is an outage (or a moved path), which swallowed would read as a station without values
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            # narrows the type; `raise_if_exception` has raised for any failed download
            return None
        content = _checked(file.content.read(), url, ttl, settings)
        # `[]` can be an unknown station or a window without data, and nothing tells them from an answer that is
        # filled a moment later, so it is not kept at all (GH-5407)
        if content.strip() == b"[]" and ttl is not CacheExpiry.FIVE_MINUTES:
            drop_cached_file(
                url,
                settings.cache_dir,
                ttl,
                settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
                cooldown=False,
            )
        return content


def _download_stations(settings: Settings) -> bytes:
    """Read the station list of the network, which the NWCC answers in one body and the cache keeps."""
    url = f"{_STATIONS_URL}?stationTriplets=*:*:{_NETWORK}&activeOnly=false"
    file = download_file(
        url=url,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    # the list is one required file, so any failure of it -- a 404 included -- is an outage, which swallowed would
    # read as a network without stations
    file.raise_if_exception()
    if isinstance(file.content, Exception):
        return b"[]"
    return _checked(file.content.read(), url, CacheExpiry.METAINDEX, settings)


@dataclass
class NrcsSnotelRequest(TimeseriesRequest):
    """Request class for the NRCS SNOTEL network."""

    metadata = NrcsSnotelMetadata
    _values = NrcsSnotelValues

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        # the catalogue is provider-wide; the core tags it with every requested (resolution, dataset)
        content = _download_stations(settings)
        # the ends that are dates, whose whole day the row estimate counts (GH-5231)
        self._local_date_ends = frozenset(local_date_end_key(*end) for end in local_date_ends(content))
        return parse_awdb_stations(content).lazy()
