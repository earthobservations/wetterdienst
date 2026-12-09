# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tell that a request ran out of time and is answered with the stations it read (GH-4676).

A `values` or `statistics` request over many stations used to be a 504 when the server's timeout (`WD_RESTAPI_TIMEOUT`)
came first, though the stations read by then held an answer, and the stations downloaded were cached for the next try.
The walk over the stations (`TimeseriesValues._walk`) now looks at the deadline between two stations: where the server
set one (`util.cancellation.answer_is_due`, a margin before the timeout, for the handlers that hold their whole answer
in one body and opt in) and at least one station was read, it stops, and the request is answered with what was read and
this one warning, `timeout-partial`:

- how many of how many stations were read, and that the answer holds only what they returned;
- the stations not read, as the exact `stations=` that asks for them next (in the order of the request), as many as
  `Settings.restapi_max_stations` lets one request name, at most `MAX_NAMED`, and how many more are left after those;
- for rows `sort` and `first` chose, or groups `statistics` ranks, that they are those of the stations read: a station
  not read may hold a better row.

The rest of the answer is made of the stations read as it is for any request: the rows, the search (`metadata.search`
counts the stations read), the other warnings of the stations read. What a walk read to its end says about the whole
(`parameter-without-rows` for a parameter no station had, `station-without-rows` for a station asked for that returned
none, `no-station-read`) is not said: the stations not read may hold the rows, and the warning names them. A request
whose deadline came before the first station was read is not partial: it goes on to the station in hand and is the 504
if that is not done in time, as it was.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from wetterdienst.util.response_warnings import TIMEOUT_PARTIAL, warn_response

if TYPE_CHECKING:
    from collections.abc import Sequence

log = logging.getLogger(__name__)

#: the most stations the warning names for the next request, where the server's limit on stations of a request is
#: higher or none
MAX_NAMED = 200
#: what a server that sets no limit on the stations of a request is taken to allow, which the next request is cut to
_NO_LIMIT = MAX_NAMED


def stations_named(unread: Sequence[str]) -> list[str]:
    """Give the stations of `unread`, in order, that the next request names: as many as the server lets one hold."""
    from wetterdienst.settings import Settings  # noqa: PLC0415

    try:
        limit = Settings().restapi_max_stations
    except Exception:  # noqa: BLE001
        # a malformed setting is refused as the server starts
        limit = 0
    return list(unread[: min(limit or _NO_LIMIT, MAX_NAMED)])


def partial_message(
    *,
    read: int,
    unread: Sequence[str],
    limit_seconds: float,
    chosen: bool,
    ranked_groups: bool,
) -> tuple[str, list[str]]:
    """Word the warning, and give the stations it names for the next request.

    `read` is the stations the walk read, `unread` those it did not (the stations it would have read, in the order of
    the request). `chosen` is rows that `sort` or `first` chose, `ranked_groups` the groups that `statistics` chose
    or ranked, over stations: both are those of the stations read.
    """
    named = stations_named(unread)
    total = read + len(unread)
    left = len(unread)
    one = left == 1
    text = (
        f"The request ran out of time (the server answers within {limit_seconds:g} seconds), "
        f"so this answer is partial: {read} of {total} stations were read and it holds what they returned. "
        f"{left} station{'' if one else 's'} {'was' if one else 'were'} not read: "
        f"ask for {'it' if one else 'them'} next with stations={','.join(named)}"
    )
    if len(named) < left:
        text += f" (the first {len(named)} of them; {left - len(named)} more follow them in the order of the request)"
    text += "."
    if chosen:
        text += (
            " The rows `sort` and `first` chose are the best of the stations read: "
            "a station not read may hold a better one."
        )
    if ranked_groups:
        text += (
            " The groups, `over_groups` and any ranking of them (`sort`, `first`, `per`) are those of the stations "
            "read: a station not read may hold a group that ranks higher."
        )
    return text, named


def warn_timeout_partial(
    *,
    read: int,
    unread: Sequence[str],
    limit_seconds: float,
    chosen: bool = False,
    ranked_groups: bool = False,
) -> None:
    """Record the `timeout-partial` warning of the request being served: what was read, and what to ask for next."""
    message, named = partial_message(
        read=read, unread=unread, limit_seconds=limit_seconds, chosen=chosen, ranked_groups=ranked_groups
    )
    warn_response(log, TIMEOUT_PARTIAL, message, stations=named)
