# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Keep the requests to a host within the number the host states it allows (GH-5342).

Only a host in `LIMITS` is paced. It takes at most the stated number of requests in any window of the stated length:
the first ones are sent at once, and the next waits for the oldest to leave the window. So a request for a few files
does not wait, and one for many runs in bursts.

- **What counts** is every request `util.network` makes for a file: a first try, a retry, a conditional one. A copy
  the cache holds is no request. One that `util.host_breaker` refuses is counted like any other, which errs on the side
  of asking less: with the window full it waits before it fails.
- **One count for the process**, shared by its threads. Processes behind one address each count for themselves.
- **A wait** of 2 seconds or more is logged as a warning, once for each pause of a host, and ends with `WorkAbandoned`
  where the answer of the request it is for is gone (`util.cancellation`: the timeout of the REST API).
- **A 429 that comes anyway** is the `ProviderRateLimitError` it always was; nothing is learned from it.

The limits are the providers' own, as quoted in the License section of their pages under `docs/data/provider/`.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from typing import NamedTuple
from urllib.parse import urlsplit

from wetterdienst.util.cancellation import check as check_cancelled
from wetterdienst.util.cancellation import current as current_cancellation

log = logging.getLogger(__name__)


class RateLimit(NamedTuple):
    """What a host states it takes."""

    #: the requests it takes, and the seconds they are counted over. The seconds are a little over what the provider
    #: states, for a request that is slower on its way than the one a window later
    requests: int
    seconds: float
    #: who states it, and the limit in its words, for the answer of a request that ran out of time waiting for it
    provider: str
    stated: str
    #: what a repeat of such a request can count on, empty where its copies expire before a window is over
    repeat: str = ""


_GETS_FURTHER = "What was read is cached, so the same request usually gets further when it is made again"


LIMITS: dict[str, RateLimit] = {
    "api.meteo.lt": RateLimit(180, 61.0, "LHMT (api.meteo.lt)", "180 requests a minute", f"{_GETS_FURTHER}."),
    # the FMI Download Service. Its answers for recent days are kept 5 minutes, less than the window, so no promise is
    # made that a repeat gets further: only those for windows that ended long ago are kept (GH-5387)
    "opendata.fmi.fi": RateLimit(
        600,
        301.0,
        "FMI (opendata.fmi.fi)",
        "600 requests in 5 minutes",
        "What was read of times over 30 days ago is kept for a week, so a repeat need not ask for it again.",
    ),
    # their 240 an hour is not held: it would be a wait of up to an hour
    "dataset.api.hub.geosphere.at": RateLimit(
        5, 1.1, "GeoSphere Austria", "5 requests a second", f"{_GETS_FURTHER} within 5 minutes."
    ),
}

#: how long a waiting thread sleeps before it looks again whether its request has been given up
_LOOK_SECONDS = 0.1
#: a wait shorter than this is not worth a word
_SAY_SECONDS = 2.0

_lock = threading.Lock()
#: when the requests of the window of a host were sent, the oldest first
_sent: dict[str, deque[float]] = {}
#: until when a wait for a host has been said
_said: dict[str, float] = {}


def _now() -> float:
    """Read the clock the windows are counted on; a test replaces this one, and `_sleep`."""
    return time.monotonic()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def wait(url: str) -> None:
    """Return when a request to the host of `url` may be sent, and count it; at once for a host with no limit."""
    host = urlsplit(url).hostname
    if not host or host not in LIMITS:
        return
    count, seconds = LIMITS[host][:2]
    cancellation = current_cancellation()
    while True:
        check_cancelled()
        with _lock:
            sent = _sent.setdefault(host, deque())
            now = _now()
            while sent and now - sent[0] >= seconds:
                sent.popleft()
            if len(sent) < count:
                sent.append(now)
                if cancellation is not None:
                    cancellation.waits_for = None
                return
            delay = sent[0] + seconds - now
            say = delay >= _SAY_SECONDS and now >= _said.get(host, 0.0)
            if say:
                _said[host] = now + delay
        if cancellation is not None:
            # read by the server where the time of the request runs out meanwhile (GH-5383)
            cancellation.waits_for = host
        if say:
            log.warning(
                f"{host} takes {count} requests in {int(seconds)} seconds: waiting about {round(delay)} s before the "
                "next"
            )
        _sleep(min(delay, _LOOK_SECONDS))


def forget() -> None:
    """Forget what was sent: for a test."""
    with _lock:
        _sent.clear()
        _said.clear()


def _after_fork_in_child() -> None:
    """Give a forked process a lock that no thread of the parent holds (GH-5075); it keeps the count."""
    global _lock  # noqa: PLW0603
    _lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)
