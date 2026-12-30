# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Keep the requests to a host within the number the host states it allows (GH-5342).

Only a host in `LIMITS` is paced. It takes at most the stated number of requests in any window of the stated length:
the first ones are sent at once, and the next waits for the oldest to leave the window. So a request for a few files
does not wait, and one for many runs in bursts.

- **What counts** is every request `util.network` makes for a file: a first try, a retry, a conditional one. A copy
  the cache holds is no request, and neither is one to a host the server does not ask for now (`util.host_breaker`),
  which fails at once.
- **One count for the process**, shared by its threads. Processes behind one address each count for themselves.
- **A wait** is logged as a warning, once for each pause of a host, and ends with `WorkAbandoned` where the answer of
  the request it is for is gone (`util.cancellation`: the timeout of the REST API).
- **A 429 that comes anyway** is the `ProviderRateLimitError` it always was; nothing is learned from it.

The limits are the providers' own, as quoted in the License section of their pages under `docs/data/provider/`.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from wetterdienst.util.cancellation import check as check_cancelled
from wetterdienst.util.host_breaker import host_breaker

log = logging.getLogger(__name__)

#: by host: the requests it takes, and the seconds they are counted over. The seconds are a little over what the
#: provider states, for a request that is slower on its way than the one a window later
LIMITS: dict[str, tuple[int, float]] = {
    # 180 requests a minute from one address
    "api.meteo.lt": (180, 61.0),
    # the FMI Download Service: 600 requests in 5 minutes
    "opendata.fmi.fi": (600, 301.0),
    # GeoSphere Austria: 5 requests a second (their 240 an hour is not held: it would be a wait of up to an hour)
    "dataset.api.hub.geosphere.at": (5, 1.1),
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
    if not host or host not in LIMITS or host_breaker.shut(url):
        return
    count, seconds = LIMITS[host]
    while True:
        check_cancelled()
        with _lock:
            sent = _sent.setdefault(host, deque())
            now = _now()
            while sent and now - sent[0] >= seconds:
                sent.popleft()
            if len(sent) < count:
                sent.append(now)
                return
            delay = sent[0] + seconds - now
            say = delay >= _SAY_SECONDS and now >= _said.get(host, 0.0)
            if say:
                _said[host] = now + delay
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
