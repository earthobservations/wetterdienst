# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""FMI (Finnish Meteorological Institute) observation provider.

FMI publishes open weather-observation data through a key-less WFS service. Station metadata
comes from the ``fmi::ef::stations`` stored query (INSPIRE EF catalogue); observations come
from the ``fmi::observations::weather::simple`` (sub-daily) and
``fmi::observations::weather::daily::simple`` (daily) stored queries, filtered by ``fmisid``,
``parameters`` and a ``starttime``/``endtime`` window.

See https://en.ilmatieteenlaitos.fi/open-data-manual and
https://en.ilmatieteenlaitos.fi/observation-stations.
"""

from __future__ import annotations

import datetime as dt
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, cast
from urllib.parse import urlencode

import polars as pl

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.metadata import DatasetModel, ParameterModel
from wetterdienst.model.oscar import NationalWigosScheme, with_oscar_wigos_id
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.fmi.observation.metadata import FmiObservationMetadata
from wetterdienst.provider.fmi.observation.parser import (
    extract_exception_codes,
    extract_exception_text,
    is_feature_collection,
    parse_fmi_observations,
    parse_fmi_stations,
)
from wetterdienst.util.cancellation import answer_is_due, check
from wetterdienst.util.network import download_file, drop_cached_file
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from wetterdienst.model.group_statistics import StatisticsRun
    from wetterdienst.model.result import ValuesResult
    from wetterdienst.model.row_selection import RowSelection
    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

_BASE_URL = "https://opendata.fmi.fi/wfs"

#: FMI's `fmisid` is the local part of the national WIGOS ids `0-246-0-<fmisid>` of WMO's OSCAR/Surface (`101520` is
#: `0-246-0-101520`; issue number 3 of the issuer is another scheme: GH-4074)
FMI_WIGOS_SCHEME = NationalWigosScheme(
    territories=("FIN",), issuer=246, issue_numbers=frozenset({0}), provider="fmi/observation"
)

#: the `exceptionCode`s of an OWS exception report that say the request is wrong (a missing or invalid parameter, an
#: operation, option or version the server does not have): asked again, FMI answers the same. The others, which FMI
#: uses for a rate limit and for failures of its own (`OperationProcessingFailed`, `NoApplicableCode`), may be gone
_REQUEST_ERROR_CODES = frozenset(
    {
        "MissingParameterValue",
        "InvalidParameterValue",
        "OperationNotSupported",
        "OptionNotSupported",
        "VersionNegotiationFailed",
        "InvalidUpdateSequence",
    }
)

# The station catalogue does not vary by parameter, so a single stored query covers every
# resolution/dataset (mirroring DMI).
_STATIONS_QUERY = "fmi::ef::stations"

# FMI caps a single observation request's time span (sub-daily queries reject spans over 168
# hours outright); daily queries are not capped in practice but are chunked too for safety on
# multi-decade ranges. Consecutive windows share their boundary timestamp and the result is
# de-duplicated, so no observation is lost regardless of FMI's endtime inclusivity.
_RESOLUTION_CONFIG: dict[Resolution, dict[str, object]] = {
    Resolution.HOURLY: {
        "stored_query_id": "fmi::observations::weather::simple",
        "timestep": "60",
        "window": dt.timedelta(hours=168),
    },
    Resolution.DAILY: {
        "stored_query_id": "fmi::observations::weather::daily::simple",
        "timestep": None,
        "window": dt.timedelta(days=365),
    },
}


#: how long after a window has ended its answer is still fetched again after five minutes. Our choice (GH-5387): FMI
#: checks observations automatically as they arrive and by hand some time later, correcting what is wrong, and states no
#: time by which that is done
_SETTLED_AFTER = dt.timedelta(days=30)


def _now() -> dt.datetime:
    """Give the time the age of a window is taken against (a seam for a test, which pins it)."""
    return dt.datetime.now(dt.UTC)


def _window_expiry(end: dt.datetime) -> CacheExpiry:
    """Say how long the answer for a window is kept: a week once it ended `_SETTLED_AFTER` ago, else five minutes.

    An answer of an old window without observations is dropped after it is read (`_collect_window`).

    FMI sends no `ETag` and, as `Last-Modified`, the time of the answer, so an expired copy is fetched whole again
    (GH-5365). With five minutes, the time over which FMI counts its requests, a request for more than 600 windows
    could not finish when repeated (GH-5387).
    """
    return CacheExpiry.ONE_WEEK if end < _now() - _SETTLED_AFTER else CacheExpiry.FIVE_MINUTES


#: the year the oldest series begins, at most: what is asked from where the station list gives a station no start
_FIRST_YEAR = 1800


#: the pause before an empty answer is asked for once more (GH-5423)
_AGAIN_AFTER_SECONDS = 1.0
#: after so many windows of a walk that were empty the second time too, no other one is asked for twice: they are a gap,
#: and asking twice would double what the gap costs against 600 requests in 5 minutes
_MOST_EMPTY_TWICE = 5


def _pause(seconds: float) -> None:
    """Wait, and leave as soon as the request this is for has been given up."""
    until = time.monotonic() + seconds
    while (left := until - time.monotonic()) > 0:
        check()
        time.sleep(min(left, 0.1))
    check()


def _is_empty_list(content: bytes) -> bool:
    """Tell whether an answer without observations is the list they are answered in, and no error."""
    return is_feature_collection(content) and b"ExceptionReport" not in content


def _time_windows(
    start: dt.datetime,
    end: dt.datetime,
    window: dt.timedelta,
) -> Iterator[tuple[dt.datetime, dt.datetime]]:
    """Split ``[start, end]`` into ``(start, end)`` windows no longer than ``window``.

    Consecutive windows share their boundary timestamp -- the next window restarts at the
    previous window's ``stop`` rather than one step past it -- so an observation lying exactly on
    a boundary is fetched whether FMI treats ``endtime`` as inclusive or exclusive. The caller
    de-duplicates the shared boundary row.
    """
    cursor = start
    while cursor <= end:
        stop = min(cursor + window, end)
        yield cursor, stop
        if stop >= end:
            break
        cursor = stop


class FmiObservationValues(TimeseriesValues):
    """Values class for FMI observation data."""

    #: the windows of the walk in hand that were empty the second time too (`_collect_window`)
    _empty_twice = 0

    def _walk(self, selection: RowSelection | None, statistics: StatisticsRun | None = None) -> Iterator[ValuesResult]:
        """Walk the stations, counting anew the windows that stayed empty."""
        self._begin_or_end_walk()
        yield from super()._walk(selection, statistics)

    def _forget_walk_state(self) -> None:
        self._empty_twice = 0

    def _in_operation(self, station_id: str, start: dt.datetime, end: dt.datetime) -> bool:
        """Tell whether a window meets the station's operating period, as far as the station list has it."""
        if "start_timestamp" not in self._sr.df.columns or "end_timestamp" not in self._sr.df.columns:
            return True
        station = self._sr.df.filter(pl.col("station_id") == station_id)
        began = cast("dt.datetime | None", station.get_column("start_timestamp").min())
        ended = station.get_column("end_timestamp")
        # a station that is still on has no end
        ended = None if ended.null_count() else cast("dt.datetime | None", ended.max())
        return (began is None or end >= began) and (ended is None or start <= ended)

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: dt.datetime | None,
        end: dt.datetime | None,
    ) -> int:
        window = self._read_window(station_id, start, end, first_year=_FIRST_YEAR)
        span = cast("dt.timedelta", _RESOLUTION_CONFIG[dataset.resolution.value]["window"])
        return sum(1 for _ in _time_windows(*window, span)) if window else 0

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

        settings = cast("Settings", self._sr.request.settings)
        window = self._read_window(station_id, self._sr.start, self._sr.end, first_year=_FIRST_YEAR)
        if window is None:
            return pl.DataFrame()
        start_date, end_date = window

        resolution = dataset.resolution.value
        config = _RESOLUTION_CONFIG[resolution]
        # FMI returns every requested parameter in one response, so ask for the whole dataset at
        # once; the raw `parameter` column then holds each parameter's name_original.
        parameter_codes = ",".join(parameter.name_original for parameter in dataset.parameters)

        frames = []
        for window_start, window_end in _time_windows(
            start_date,
            end_date,
            cast("dt.timedelta", config["window"]),
        ):
            df = self._collect_window(
                station_id=station_id,
                parameter_codes=parameter_codes,
                stored_query_id=cast("str", config["stored_query_id"]),
                timestep=cast("str | None", config["timestep"]),
                start=window_start,
                end=window_end,
                settings=settings,
            )
            if not df.is_empty():
                frames.append(df)
        if not frames:
            return pl.DataFrame()

        df = pl.concat(frames)
        # consecutive windows share their boundary timestamp (see _time_windows), so drop the
        # duplicate boundary row -- keep="first" retains the earlier window's copy.
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        return df.unique(subset=["parameter", "timestamp"], keep="first", maintain_order=True)

    def _ask(
        self, url: str, ttl: CacheExpiry, station_id: str, settings: Settings, *, fetch_url: str | None = None
    ) -> tuple[File, bytes, pl.DataFrame] | None:
        """Ask for a window and read the answer; None where the station is one FMI refuses."""
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
            fetch_url=fetch_url,
        )
        # a station reporting no data for a window yields an empty (200) response, so a failure here
        # is a real transport/HTTP one, a 404 included, and is raised: swallowed it read as a station
        # without data (GH-2461). The exception is the 400 "Unknown 'fmisid' value!" that FMI answers
        # for a few stations of its own catalogue, which have no data and are warned about. Any 400
        # is dropped, since the status is all this sees: FMI answers 400 as well for a stored query or
        # parameter it no longer has, which the warning is then the only sign of. A failed
        # connection (NoInternetError) is raised, as any other failure.
        if file.status != 400:
            file.raise_if_exception()
        if isinstance(file.content, Exception):
            note_skipped_download(file.skip_cause)
            log.warning(f"Failed to fetch FMI data for station {station_id}: {file.content}")
            return None
        content = file.content.read()
        return file, content, parse_fmi_observations(content)

    def _collect_window(
        self,
        station_id: str,
        parameter_codes: str,
        stored_query_id: str,
        *,
        timestep: str | None,
        start: dt.datetime,
        end: dt.datetime,
        settings: Settings,
    ) -> pl.DataFrame:
        query = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": stored_query_id,
            "fmisid": station_id,
            "parameters": parameter_codes,
            "starttime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endtime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if timestep is not None:
            query["timestep"] = timestep
        url = f"{_BASE_URL}?{urlencode(query)}"
        ttl = _window_expiry(end)
        answer = self._ask(url, ttl, station_id, settings)
        if answer is None:
            return pl.DataFrame()
        file, content, df = answer
        # FMI now and then answers an empty list for data it has (GH-5423), so such an answer is asked for once more.
        # One from the cache is the second answer already
        if (
            df.is_empty()
            and not file.from_cache
            and _is_empty_list(content)
            and self._in_operation(station_id, start, end)
        ):
            # not kept, whether it is asked again now or not: an unconfirmed answer is asked by the next read
            drop_cached_file(
                url,
                settings.cache_dir,
                ttl,
                settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
                cooldown=False,
            )
            # not after so many windows that stayed empty, and not where the answer in part is due
            if self._empty_twice < _MOST_EMPTY_TWICE and answer_is_due() is None:
                _pause(_AGAIN_AFTER_SECONDS)
                # FMI's gateway keeps an answer for ten minutes: under the same address it may give the empty one
                # again. A parameter the service does not know is ignored; the answer is kept under the address
                # without it
                answer = self._ask(url, ttl, station_id, settings, fetch_url=f"{url}&retry={time.time_ns()}")
                if answer is None:
                    return pl.DataFrame()
                file, content, df = answer
                if df.is_empty() and _is_empty_list(content):
                    self._empty_twice += 1
        # an empty result is normally a station reporting no data; distinguish a genuine server
        # error (returned as an ExceptionReport with HTTP 200, or some other page) so it is not silently swallowed.
        if df.is_empty() and not _is_empty_list(content):
            # a request the server turns down (a parameter or a query it does not have) is the same at the next
            # request; any other exception, a rate limit or a failure of its own, may be gone
            codes = set(extract_exception_codes(content))
            note_skipped_download(SkipCause.REFUSED if codes & _REQUEST_ERROR_CODES else SkipCause.MAINTENANCE)
            said = extract_exception_text(content) or "an answer that is no list of observations"
            log.warning(f"FMI returned an exception for station {station_id}: {said}")
            # the answer is in the cache as any other is, and is not to stay a week. Dropped as any body that cannot
            # be used, at most once in a cooldown, so that FMI is not asked for an error it goes on reporting by every
            # request: a second one within the cooldown stays until a later read, itself answered from it, drops it
            if ttl is not CacheExpiry.FIVE_MINUTES:
                drop_cached_file(
                    url,
                    settings.cache_dir,
                    ttl,
                    settings.fsspec_client_kwargs,
                    cache_disable=settings.cache_disable,
                    use_certifi=settings.use_certifi,
                )
        elif df.is_empty() and ttl is not CacheExpiry.FIVE_MINUTES:
            # FMI has answered a list without observations for a window it had them for minutes later (GH-5406), so
            # such an answer is not kept at all; without a cooldown, which would keep the second one for the week
            drop_cached_file(
                url,
                settings.cache_dir,
                ttl,
                settings.fsspec_client_kwargs,
                cache_disable=settings.cache_disable,
                use_certifi=settings.use_certifi,
                cooldown=False,
            )
        return df


@dataclass(kw_only=True)
class FmiObservationRequest(TimeseriesRequest):
    """Request class for FMI (Finnish Meteorological Institute) observation data."""

    metadata = FmiObservationMetadata
    _values = FmiObservationValues

    _endpoint: ClassVar[str] = f"{_BASE_URL}?" + urlencode(
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": _STATIONS_QUERY,
        },
    )

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=self._endpoint,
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
        # the catalogue is provider-wide; the core copies it across each requested (resolution, dataset)
        # so stations not reporting a requested parameter simply return no values.
        # the catalogue has no WIGOS id; WMO's OSCAR/Surface has one for the stations it knows (GH-4074)
        return with_oscar_wigos_id(parse_fmi_stations(file.content.read()).lazy(), settings, FMI_WIGOS_SCHEME)
