# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Say that a station is not covered by a forecast product, where `issues` finds no runs for it (GH-4566).

DMO and MOSMIX-L publish the runs of a station in a directory of its own, named by its id, under one directory per
product. A station the product does not cover has no such directory, and a missing directory lists as empty, which is
the answer of a station that has none of the runs left: `[]`, which reads as "no runs were issued". `values` of that
station answers empty with an `unknown-station` warning; `issues` says it the same way.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from wetterdienst.exceptions import UpstreamError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.util.network import list_remote_directory_fsspec
from wetterdienst.util.response_warnings import warn_response

if TYPE_CHECKING:
    from collections.abc import Callable

    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)


def station_directory_names(
    url: str, settings: Settings, lister: Callable[..., list[dict[str, Any]]] | None = None
) -> set[str]:
    """Name the subdirectories of `url`, one per station: the stations a product publishes runs for.

    Raises:
        NoInternetError: no connection could be made.
        ProviderRateLimitError: DWD limited the requests.
        Exception: whatever else the listing raised (a directory that is not there, an outage page).

    """
    entries = (lister or list_remote_directory_fsspec)(url, settings, CacheExpiry.METAINDEX)
    names = {entry["name"].rstrip("/").rsplit("/", 1)[-1] for entry in entries}
    names.discard("")
    return names


def warn_if_station_not_covered(
    station_id: str,
    product: str,
    url: str,
    settings: Settings,
    lister: Callable[..., list[dict[str, Any]]] | None = None,
) -> bool:
    """Warn `unknown-station` where the directory `url` holds no directory of `station_id`, and say whether it did.

    Asked only where the listing of the station's own runs came back empty, so a station with runs costs nothing.
    Answers False, and says nothing, where the listing of the stations cannot be told (the directory is not there, or
    it names nothing: a reorganised tree is no list of stations) or holds the station, whose directory is then empty
    or has no run. A listing that failed upstream (`UpstreamError`: no connection, a limit, an outage) is raised, as
    the next request meets it too.

    Args:
        station_id: The station `issues` was asked for.
        product: The name of the product, as the message gives it (`DWD DMO's icon_eu`).
        url: The directory with one subdirectory per station.
        settings: The settings to list with.
        lister: The directory listing, which the caller's module names so that it is the one that module is held to.

    """
    try:
        covered = station_directory_names(url, settings, lister)
    except UpstreamError:
        # no connection, a limit, an outage, a page that is no listing: the next request meets it too, and `[]` would
        # read as a fact about the station. Only a directory that is not there leaves the station untold
        raise
    except Exception as ex:  # noqa: BLE001
        log.warning(f"Unable to list the stations {product} covers within {url} ({ex!r})")
        return False
    if not covered or station_id in covered:
        return False
    warn_response(
        log,
        "unknown-station",
        f"No station with station_id {station_id} for {product}, which does not cover it, so there are no runs "
        f"to list. `stations` lists the stations it covers.",
        stations=[station_id],
    )
    return True
