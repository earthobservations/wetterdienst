# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Remember a host that refuses or does not accept a connection, and do not ask it for a short while (GH-4902).

A server has a limited number of requests it works on at once, and one whose provider does not accept a connection
keeps its place for two attempts of the client timeout, a minute by default. After `_THRESHOLD` failed connections in
a row the host is **open** for `PAUSE_SECONDS`: a request to it fails at once, as the failure it would have had. Then
one connection is let through (**half open**): it closes the breaker if it is made, and opens it again if it fails in
the same way. The others still fail at once while it is being tried.

Only a connection counts, the TLS handshake and the name lookup of one that runs out of time included. A host that
answers, with whatever status (a 5xx on one address, a 429), or is slow to send its answer is alive, as is one that
refuses a certificate or resets; a name that does not resolve fails at once and is not counted. Failures of
connections that were under way together count as one: a blip that cuts parallel downloads is one blip.

Off unless the server turns it on (`enable`, the lifespan of `ui.restapi`, which serves MCP too): the library and the
command line ask every time, as their caller decides when to ask again. The state is that of the process.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Literal

#: how long a host is not asked
PAUSE_SECONDS = 30.0
#: the failed connections in a row that open it: a download makes two attempts, so one that fails for good does, and a
#: single refused connection, which the second attempt gets past, does not
_THRESHOLD = 2
#: a failure this long ago is not "in a row" with the next one: more than two attempts of the default timeout take.
#: A host whose pause has been over for this long is forgotten too
_FORGET_SECONDS = 90.0
#: the most hosts remembered at once; the oldest goes first
_MAX_HOSTS = 256

Kind = Literal["refused", "timeout"]
#: a host and port, and the proxy the connection goes through, where there is one
Key = tuple[str, int | None, str | None]


@dataclass
class _Host:
    failures: int
    failed_at: float
    kind: Kind
    open_until: float = 0.0
    probing: bool = False


class HostBreaker:
    """The hosts that failed to connect lately, safe to use from several threads."""

    def __init__(self) -> None:
        """Make one that is off and remembers nothing."""
        self.enabled = False
        self._lock = threading.Lock()
        self._hosts: dict[Key, _Host] = {}

    @staticmethod
    def _now() -> float:
        return time.monotonic()

    def enable(self, *, enabled: bool = True) -> None:
        """Turn the breaker on or off, forgetting what it remembered."""
        with self._lock:
            self.enabled = enabled
            self._hosts.clear()

    def admit(self, key: Key) -> tuple[Kind | None, bool]:
        """Ask whether a connection to a host may be tried.

        Returns:
            The kind of failure it is refused with (None: go ahead), and whether it is the one that tries a host
            whose pause is over, which must end with `succeeded`, `failed` or `released`.

        """
        with self._lock:
            host = self._hosts.get(key) if self.enabled else None
            if host is None or host.failures < _THRESHOLD:
                return None, False
            if not host.probing and self._now() >= host.open_until + _FORGET_SECONDS:
                # nobody came to try it: what it did that long ago says nothing about it now
                del self._hosts[key]
                return None, False
            if host.probing or self._now() < host.open_until:
                return host.kind, False
            host.probing = True
            return None, True

    def succeeded(self, key: Key) -> None:
        """Note a connection that was made: the host is asked again like any other."""
        with self._lock:
            self._hosts.pop(key, None)

    def started(self) -> float:
        """Give the time a connection is begun at, which `failed` takes."""
        return self._now()

    def failed(self, key: Key, kind: Kind, *, probe: bool = False, began: float | None = None) -> None:
        """Note a connection that was refused or not accepted in time.

        One that was begun before the last failure of the host was under way with that one and is not counted again.
        """
        with self._lock:
            if not self.enabled:
                return
            now = self._now()
            last = self._hosts.get(key)
            if last is not None and not probe and began is not None and began <= last.failed_at:
                return
            host = self._hosts.pop(key, None)
            if host is None or (host.failures < _THRESHOLD and now - host.failed_at > _FORGET_SECONDS):
                host = _Host(failures=0, failed_at=now, kind=kind)
            host.failures += 1
            host.failed_at, host.kind = now, kind
            if probe:
                host.probing = False
            if host.failures >= _THRESHOLD and (probe or now >= host.open_until):
                host.open_until = now + PAUSE_SECONDS
            while len(self._hosts) >= _MAX_HOSTS:
                del self._hosts[next(iter(self._hosts))]
            self._hosts[key] = host

    def released(self, key: Key) -> None:
        """Give up the try of a host without an answer about it (it was cancelled, or failed for another reason)."""
        with self._lock:
            if host := self._hosts.get(key):
                host.probing = False

    def after_fork(self) -> None:
        """Start afresh in a forked process: the lock may be held by a thread that is not there."""
        self._lock = threading.Lock()
        self._hosts = {}


host_breaker = HostBreaker()

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=host_breaker.after_fork)
