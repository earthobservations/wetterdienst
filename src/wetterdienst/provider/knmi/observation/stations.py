# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The stations of KNMI's network, read from its EDR API (GH-3928).

`GET /collections/{collection}/locations` lists every station, the same 77 for every collection, with its name,
position, height above sea level, type and WMO number, and the WIGOS identifier (`wigos_id`) as its `id`. It has no
dates. What tells a station that has closed from one that is open is another request, and when its data ended more, so
that a listing for a window leaves a closed station out (GH-4008: Soesterberg `06265`, closed in 2008, was in every
listing).

- `/locations?datetime=<instant>/<instant>` lists the stations that were open then (read 2026-11-12: 72 of the 77 for
  2026-01-01 to 2026-02-01, 61 for 2005, 15 for 1960, the same for every collection). The stations that the list of
  every station has and this one has not are closed. It filters by the dates of the station in KNMI's catalogue and not
  by those of its data: Schiphol `06240` is not in the list for 1960, and has daily values from 1951. So it is used to
  tell closed from open, never to cut a window by the start of a station, which stays empty.
- The data of a closed station says when it ended, to the day. Its last monthly value is not it: the last month of a
  station usually has none (a month needs its days), so the monthly collection ends months before the data does
  (Soesterberg: June 2008, its daily values run to 2008-11-16; F16-A: July 2020 and 2020-08-30; Hoorn-A: October 2022
  and 2022-11-27), and a cut there drops a station from a window it has data in, which the files did not. The monthly
  collection holds one value for each month since 1901 (23 parameters, some 35,000 points for a station, so a request
  names as many closed stations as fit under the limit, 8) and gives the month the values stop in; the daily collection
  gives the last day with a value, from that month on (a year, 366 days of 13 parameters: one small request for each
  station). The end is the stamp of that day, the end of it, which is the day and a day.

Two requests for the lists, one for the monthly values of the closed stations and one for the daily values of each, for
the stations of every resolution. Both lists are kept for 12 hours and the ends for a week (a fact that changes when a
station closes, which the list of those that are open shows within the day). A refused request for several stations is
asked for each alone, and a refusal is not kept: while the API refuses a station, every read of the list asks for it
again (two requests where the monthly values are refused, one where the daily ones are).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections import deque
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.knmi.observation import edr
from wetterdienst.provider.knmi.observation.edr import (
    _STAMP_FORMAT,
    COLLECTION_BY_RESOLUTION,
    FIRST_STAMP,
    Chunk,
    client_kwargs,
    fetch,
    raise_if_unanswered,
    request_url,
    stations_per_request,
    to_stamp,
)
from wetterdienst.provider.knmi.observation.grid import advance, floor
from wetterdienst.provider.knmi.observation.metadata import KnmiObservationMetadata
from wetterdienst.provider.knmi.observation.parser import public_station_id
from wetterdienst.util.network import _without_url_secrets, drop_cached_file, drop_unreadable_download
from wetterdienst.util.response_warnings import FILE_SKIPPED, warn_response

if TYPE_CHECKING:
    from collections.abc import Callable
    from io import BytesIO

    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

#: How long the list of the stations and the list of those that are open are kept: a station that is opened or closed is
#: in them within half a day
_LISTING_EXPIRY = CacheExpiry.TWELVE_HOURS

#: How long the date a station closed is kept: it changes when a station closes, which the list of those that are open
#: says within half a day, and the URL that asks for it names the closed stations, so a new one is asked for at once
_ENDS_EXPIRY = CacheExpiry.ONE_WEEK

_SCHEMA = {
    "station_id": pl.String,
    "wigos_id": pl.String,
    "name": pl.String,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
    "elevation": pl.Float64,
    "type": pl.String,
}


def _listing(url: str, settings: Settings) -> dict:
    """Read a listing of the API as GeoJSON, a `DownloadError` for one that is gone or is none.

    Raises:
        CredentialRejectedError: the key is refused. ProviderRateLimitError: its quota is used up.
        NoInternetError, DownloadError: no answer, or no list of stations in it (GH-5312, GH-5313).

    """
    file = fetch(url, settings, _LISTING_EXPIRY)
    raise_if_unanswered(file)
    if isinstance(file.content, Exception):
        msg = f"KNMI's EDR API has no list of stations (status {file.status})"
        raise DownloadError(_without_url_secrets(url), msg)
    try:
        listing = json.load(file.content)
        listing["features"][0]["id"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        # a 200 that is no listing would be kept as one for the whole expiry
        drop_cached_file(
            url,
            settings.cache_dir,
            _LISTING_EXPIRY,
            client_kwargs(settings),
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        msg = "KNMI's EDR API answered with no list of stations"
        raise DownloadError(_without_url_secrets(url), msg) from error
    return listing


def _station_id(feature: dict) -> str:
    properties = feature["properties"]
    wmo = properties.get("wmoId")
    return wmo if isinstance(wmo, str) and wmo else public_station_id(feature["id"])


def _last_stamps(file: File, url: str) -> dict[str, dt.datetime]:
    """Read the last stamp with a value of each station of an answer of the API (none for a station without one)."""
    ends: dict[str, dt.datetime] = {}
    try:
        document = json.load(cast("BytesIO", file.content))
        # a request of one station may be answered with its coverage alone, as the values reader allows
        for coverage in [document] if document.get("type") == "Coverage" else document["coverages"]:
            times = coverage["domain"]["axes"]["t"]["values"]
            held = [
                index
                for index in range(len(times))
                if any(series["values"][index] is not None for series in coverage["ranges"].values())
            ]
            if held:
                ends[public_station_id(coverage["eumetnet:locationId"])] = dt.datetime.strptime(
                    times[held[-1]], _STAMP_FORMAT
                ).replace(tzinfo=dt.UTC)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        drop_unreadable_download(error, file=file)
        msg = "KNMI's EDR API answered with something that is no CoverageJSON"
        raise DownloadError(_without_url_secrets(url), msg) from error
    return ends


def _parameters(resolution: str) -> list[str]:
    return [parameter.name_original for dataset in KnmiObservationMetadata[resolution] for parameter in dataset]


def _fetch_dates(url: str, settings: Settings) -> File:
    """Ask for values that date stations.

    Returns the answer, a 404 (the API has no data) or a refusal (400, 413, 422) for the caller to tell apart. Any
    other failure raises (`raise_if_unanswered`).
    """
    file = fetch(url, settings, _ENDS_EXPIRY)
    raise_if_unanswered(file)
    return file


def _last_months(
    settings: Settings, wsis: list[str], now: dt.datetime, refuse: Callable[[str, int, str], None]
) -> dict[str, dt.datetime]:
    """Read the month the monthly values of closed stations stop in, the first step of `_last_data`."""
    monthly = _parameters("monthly")
    chunk = Chunk(FIRST_STAMP[Resolution.MONTHLY], to_stamp(floor(now, Resolution.MONTHLY), Resolution.MONTHLY))
    size = stations_per_request(chunk, Resolution.MONTHLY, len(monthly))
    months: dict[str, dt.datetime] = {}
    groups = deque(wsis[start : start + size] for start in range(0, len(wsis), size))
    while groups:
        group = groups.popleft()
        url = request_url(COLLECTION_BY_RESOLUTION[Resolution.MONTHLY], group, monthly, chunk, Resolution.MONTHLY)
        file = _fetch_dates(url, settings)
        if not isinstance(file.content, Exception):
            months.update(_last_stamps(file, url))
        elif file.status == HTTPStatus.NOT_FOUND:
            continue
        elif len(group) > 1:
            # a refusal names no station: each is asked for alone
            groups.extend([wsi] for wsi in group)
        else:
            refuse(public_station_id(group[0]), file.status, url)
    return months


def _last_data(
    settings: Settings, wsis: list[str], now: dt.datetime, refused: dict[str, int]
) -> dict[str, dt.datetime]:
    """Read when the data of closed stations ends: the end of the last day with a value (see the module).

    The last monthly value of each station names the month the values stop in, and the daily values from then to a
    year after (366 days) name the last day. A station without a monthly value, or one the API has no data for (a 404),
    has no end that is known; one without a daily value after its last monthly one ends with that.

    A station whose dates the API refuses when asked for alone has no end either, and is put into `refused` with the
    status (`warn_undated` says so). Where that is most of the closed stations, it is not the stations, and the list is
    a `DownloadError` (GH-5313).
    """

    def refuse(station: str, status: int, url: str) -> None:
        refused[station] = status
        if 2 * len(refused) > len(wsis):
            msg = f"KNMI's EDR API answered {status} for the dates of most of the closed stations"
            raise DownloadError(_without_url_secrets(url), msg)

    months = _last_months(settings, wsis, now, refuse)
    daily = _parameters("daily")
    ended = to_stamp(floor(now, Resolution.DAILY), Resolution.DAILY)
    ends = dict(months)
    by_wsi = {public_station_id(wsi): wsi for wsi in wsis}
    for station, month in months.items():
        # the daily stamp of the first day after the month that has its last value
        last = min(advance(month, Resolution.DAILY, 366), ended)
        if month > last:
            continue
        url = request_url(
            COLLECTION_BY_RESOLUTION[Resolution.DAILY], [by_wsi[station]], daily, Chunk(month, last), Resolution.DAILY
        )
        file = _fetch_dates(url, settings)
        if not isinstance(file.content, Exception):
            ends[station] = max(month, _last_stamps(file, url).get(station, month))
        elif file.status != HTTPStatus.NOT_FOUND:
            refuse(station, file.status, url)
            del ends[station]
    return ends


def warn_undated(station_id: str, status: int) -> None:
    """Say that the API refused the request for a station's dates, so that its end is not known."""
    warn_response(
        log,
        FILE_SKIPPED,
        f"KNMI's EDR API refused the request for the dates of the station {station_id} (status {status}), which is "
        "listed without an end_timestamp, as if still open",
        stations=[station_id],
    )


def read_stations(settings: Settings, now: dt.datetime, refused: dict[str, int] | None = None) -> pl.DataFrame:
    """Read the stations of KNMI's network, one row each, with `end_timestamp` for those that have closed.

    `end_timestamp` is the end of the last day with a value, and empty for a station that is open, which is still
    reporting, and for a closed one that has no value or whose dates the API refuses (such a station is put into
    `refused`, with the status, and the caller warns). `start_timestamp` is empty: the start of a station in KNMI's
    catalogue is not that of its data (Schiphol's data begins in 1951 and its station in 1990, 15 of the 77 stations
    are such), so none is stated.

    Raises:
        CredentialRejectedError: the key is refused. ProviderRateLimitError: its quota is used up.
        NoInternetError, DownloadError: no answer, or no list of stations, of all or of those that are open, or
            no dates of the closed stations: an unreadable body, or most of them refused (GH-5312, GH-5313).

    """
    url = f"{edr.EDR_BASE_URL}/collections/{COLLECTION_BY_RESOLUTION[Resolution.DAILY]}/locations"
    all_stations = _listing(url, settings)
    features = all_stations["features"]
    df = pl.DataFrame(
        {
            "station_id": [_station_id(feature) for feature in features],
            "wigos_id": [feature["id"] for feature in features],
            "name": [feature["properties"].get("name", "").strip() for feature in features],
            "latitude": [feature["geometry"]["coordinates"][1] for feature in features],
            "longitude": [feature["geometry"]["coordinates"][0] for feature in features],
            "elevation": [feature["properties"].get("height_above_mean_sea_level") for feature in features],
            "type": [feature["properties"].get("type", "") for feature in features],
        },
        schema=_SCHEMA,
    )
    today = floor(now, Resolution.DAILY).strftime(_STAMP_FORMAT)
    open_now = _listing(f"{url}?datetime={today}/{today}", settings)
    closed = sorted({f["id"] for f in features} - {f["id"] for f in open_now["features"]})
    ends = _last_data(settings, closed, now, {} if refused is None else refused) if closed else {}
    end = (
        pl.col("station_id").replace_strict(ends, default=None, return_dtype=pl.Datetime("us", "UTC"))
        if ends
        else pl.lit(None, dtype=pl.Datetime("us", "UTC"))
    )
    return df.with_columns(end.alias("end_timestamp"))
