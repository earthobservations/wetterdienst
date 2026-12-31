# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tell that a request ran out of time and is answered with the stations it read (GH-4676).

A `values` or `statistics` request over many stations used to be a 504 when the server's timeout (`WD_RESTAPI_TIMEOUT`)
came first, though the stations read by then held an answer, and the stations downloaded were cached for the next try.
The walk over the stations (`TimeseriesValues._walk`) now looks at the deadline between two stations: where the server
set one (`util.cancellation.answer_is_due`, a margin before the timeout, for the handlers that hold their whole answer
in one body and opt in) and at least one station was read, it stops, and the request is answered with what was read and
this one warning, `timeout-partial`:

- how many of how many stations were read, and that the answer holds only what they returned (for a `rank`, how many
  were read and how many places it has left, with no total, since the stations that fill them are not known);
- the stations not read, as the exact `stations=` that asks for them next (in the order of the walk, which is the order
  of the station list), as many as `Settings.restapi_max_stations` lets one request name, at most `MAX_NAMED`, and how
  many more are left after those. A request that did not select by `stations` is told to ask in place of its own
  selection, which `stations` cannot be combined with (`replaced_selection`);
- as `next` (GH-4780) the same stations, where they are all that is missing: every one not read is named, the rows of
  the two answers are not chosen across stations (`sort` and `first` over all, `max_rows`, a ranking), no `rank` or
  `name` asks for a number of stations, and the network is no forecast, whose next run may land between the two;
- for rows `sort` and `first` chose across stations, or a ranking of `statistics` across stations (`per=none`), that
  they are those of the stations read: a station not read may hold a better row. Per-station groups are the stations
  read's alone and are not told.

The rest of the answer is made of the stations read as it is for any request: the rows, the search (`metadata.search`
counts the stations read), and the warnings about the stations read (`file-skipped`, `source-fallback`,
`other-window-left-out`, `window-not-closed`, `station-without-rows` for a named station that was read and returned
nothing). What only a walk read to its end can say about the whole (`parameter-without-rows` for a parameter no station
had, `no-station-read`) is not said: the stations not read may hold the rows, and the warning names them. A request
whose deadline came before the first station was read is not partial: it goes on to the station in hand and is the 504
if that is not done in time, as it was. The same holds for a station that begins just before the margin and takes
longer than what is left: the deadline is asked between stations only.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from wetterdienst.util.response_warnings import TIMEOUT_PARTIAL, warn_response

if TYPE_CHECKING:
    from collections.abc import Sequence

    from wetterdienst.util.response_warnings import NextRequest

log = logging.getLogger(__name__)

#: the most stations the warning names for the next request, where the server's limit on stations of a request is
#: higher or none
MAX_NAMED = 200
#: what a server that sets no limit on the stations of a request is taken to allow, which the next request is cut to
_NO_LIMIT = MAX_NAMED
#: the longest the note of the warning is in the header `X-Wetterdienst-Timeout-Partial`, which proxies buffer
HEADER_LIMIT = 1000

#: what each selection of the stations is named by in the request, for the ask that replaces it with `stations`
_SELECTION_NAMES = {
    "all": "`all`",
    "by_wmo_id": "`wmo_id`",
    "by_wigos_id": "`wigos_id`",
    "by_icao_id": "`icao_id`",
    "by_name": "`name` (and its `rank`)",
    "by_region": "`region`",
    "by_rank": "`rank` with `latitude` and `longitude`",
    "by_distance": "`distance` with `latitude` and `longitude`",
    "by_bbox": "`left`, `bottom`, `right` and `top`",
    "by_sql": "`sql`",
}


def replaced_selection(stations_filter: object) -> str | None:
    """Name the selection that the ask for the stations not read replaces, None for a request that named `stations`.

    `stations` cannot be combined with another selection (a point, a `rank`, a `name`, a box, ...), so an ask built from
    the warning drops it.
    """
    value = str(getattr(stations_filter, "value", stations_filter))
    return _SELECTION_NAMES.get(value)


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
    replaces: str | None = None,
    rank: int | None = None,
    collected: int = 0,
) -> tuple[str, list[str]]:
    """Word the warning, and give the stations it names for the next request.

    `read` is the stations the walk read, `unread` those it did not (the stations it would have read, in the order of
    the walk). `chosen` is rows that `sort` or `first` chose across stations, `ranked_groups` a ranking of `statistics`
    across stations: both are those of the stations read. `replaces` names the selection of the request where it is not
    `stations`, which the ask drops. `rank` is the places of a ranked walk and `collected` those it filled: the stations
    that fill the rest are not known, so no total is given.
    """
    named = stations_named(unread)
    left = len(unread)
    one = left == 1
    text = (
        f"The request ran out of time (the server answers within {limit_seconds:g} seconds), "
        "so this answer is partial: "
    )
    if rank is not None:
        text += (
            f"{read} station{'' if read == 1 else 's'} {'was' if read == 1 else 'were'} read and it holds what "
            f"{'it' if read == 1 else 'they'} returned. The {rank} nearest stations with values were "
            f"asked for and {collected} found. {left} candidate{'' if one else 's'}, nearest first, "
            f"{'was' if one else 'were'} not read: "
        )
    else:
        text += (
            f"{read} of {read + left} stations were read and it holds what they returned. "
            f"{left} station{'' if one else 's'} {'was' if one else 'were'} not read: "
        )
    instead = f", in place of {replaces} (a request takes one selection of stations)," if replaces else ""
    text += f"ask for {'it' if one else 'them'} next{instead} with stations={','.join(named)}"
    if len(named) < left:
        text += (
            f" (the first {len(named)} of them; {left - len(named)} more follow them in the order of the station list)"
        )
    text += "."
    if rank is not None:
        text += (
            f" They may fill fewer than the {max(rank - collected, 0)} places left, since a station without values in "
            "the window does not count."
        )
    if chosen:
        text += (
            " The rows `sort` and `first` chose are the best of the stations read: "
            "a station not read may hold a better one."
        )
    if ranked_groups:
        text += (
            " The ranking of the groups across stations (`per=none`) is that of the stations read: "
            "a station not read may hold a group that ranks higher."
        )
    return text, named


def header_note(message: str, stations: Sequence[str], *, has_block: bool = True) -> str:
    """Give the note of the warning as the header `X-Wetterdienst-Timeout-Partial` is sent: about `HEADER_LIMIT` long.

    A note that is longer keeps the words in front of the stations and the first of them, and says how many more there
    are and where to find them. `has_block` is whether the answer holds the `metadata` block (JSON, GeoJSON, compact,
    NDJSON, Parquet), where the warning names all of them; a CSV and a chart do not, and are told to ask for JSON. The
    cap counts characters of the note, before the header is percent-encoded (a backtick is three), so the header is a
    few characters over it. A tool's answer is not cut: it is carried in process, whole
    (`response_headers(for_tool=True)`).
    """
    if len(message) <= HEADER_LIMIT:
        return message
    joined = ",".join(stations)
    head, found, _ = message.partition(f"stations={joined}")
    if not found:
        return message[: HEADER_LIMIT - 3] + "..."
    head += "stations="
    where = "see the answer's warning" if has_block else "ask for json, which has the whole warning"
    ending = " and {} more: " + where + "."
    everything = f" (the rest of the note: {where})."
    room = HEADER_LIMIT - len(head) - max(len(ending.format(len(stations))), len(everything))
    shown: list[str] = []
    used = 0
    for station in stations:
        used += len(station) + (1 if shown else 0)
        if used > room:
            break
        shown.append(station)
    if len(shown) == len(stations):
        return head + joined + everything
    return head + ",".join(shown) + ending.format(len(stations) - len(shown))


def warn_timeout_partial(
    *,
    read: int,
    unread: Sequence[str],
    limit_seconds: float,
    chosen: bool = False,
    ranked_groups: bool = False,
    replaces: str | None = None,
    rank: int | None = None,
    collected: int = 0,
    continues: bool = False,
) -> None:
    """Record the `timeout-partial` warning of the request being served: what was read, and what to ask for next."""
    message, named = partial_message(
        read=read,
        unread=unread,
        limit_seconds=limit_seconds,
        chosen=chosen,
        ranked_groups=ranked_groups,
        replaces=replaces,
        rank=rank,
        collected=collected,
    )
    # `next` only where asking for `named` gives all that is missing: every station not read fits in one request
    next_request: NextRequest | None = {"stations": named} if continues and len(named) == len(unread) else None
    warn_response(log, TIMEOUT_PARTIAL, message, stations=named, next_request=next_request)
