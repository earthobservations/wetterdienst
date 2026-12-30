# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Remember a host that refuses, does not accept or never answers, and do not ask it for a short while (GH-4902).

A server has a limited number of requests it works on at once, and one whose provider does not accept a connection
keeps its place for two attempts of the client timeout, a minute by default. After two failed connections that were
not begun at about the same moment (`_APART_SECONDS`) the host is **open** for `PAUSE_SECONDS`: a request to it fails
at once, as the failure it would have had. Then one connection is let through (**half open**): it closes the breaker
if it is made, and opens it again if it fails in the same way. The others wait for it up to `PROBE_WAIT_SECONDS`, so
that the parallel downloads of a request do not lose files of a host that is up again, and fail if it has not come.

Only a connection counts, the TLS handshake and the name lookup of one that runs out of time included. A host that
answers, with whatever status (a 5xx on one address, a 429), or is slow to send its answer is alive, as is one that
refuses a certificate or resets; a name that does not resolve fails at once and is not counted. Connections begun
close together count as one: a blip that cuts parallel downloads is one blip. So a download that times out twice
opens it, and one that is refused does only where its retry came a second or more later.

A host that takes the connection and never answers is told apart from one slow file: it is open once no response header
came within the whole client timeout (`SILENT_SECONDS` at the least) for two different URLs of it, and no answer of
any status came from it while either was waited for, nor between them. The second wait must begin within
`_FORGET_SECONDS` of the end of the first. A response header and every piece of a body are
an answer, so a host that is sending a file is not shut, and a body that stops half way is no silence: an answer clears
what was noted. So one address asked again never opens it, and a host that answers anything else in the meantime
never does. After the pause one request is let through, and the others fail at once until it is answered or given up:
a connection made says nothing about such a host, so it is not waited for. A try that gets no answer pauses the host
again, unless it asked the address that was noted last: that one may just be slow, so it takes another one again.

Off unless the server turns it on (`enable`, the lifespan of `ui.restapi`, which serves MCP too): the library and the
command line ask every time, as their caller decides when to ask again. The state is that of the process.
"""

from __future__ import annotations

import itertools
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Literal, TypeVar
from urllib.parse import urlsplit

#: how long a host is not asked
PAUSE_SECONDS = 30.0
#: how long a connection waits for the try of a half open host: more than a connection takes to a host that is up
PROBE_WAIT_SECONDS = 2.0
#: the failed connections that open it
_THRESHOLD = 2
#: a connection begun sooner than this after the last one counted as failed was begun is of the same blip
_APART_SECONDS = 1.0
#: a connection begun this long after the last failure is not "in a row" with it. A host whose pause has been over
#: for this long is forgotten too, and a try that has not ended in this long leaves the next to try
_FORGET_SECONDS = 90.0
#: the wait for a response header that says something about a host: a caller that gives up sooner (a probe, NCEI before
#: its mirror) may be asking one that is only slow
SILENT_SECONDS = 25.0
#: the most hosts remembered at once; the one heard of longest ago goes first
_MAX_HOSTS = 256

Kind = Literal["refused", "timeout", "silent"]
#: a host and port, and the proxy the connection goes through, where there is one
Key = tuple[str, int | None, str | None]
_T = TypeVar("_T")


@dataclass
class _Host:
    failures: int = 0
    failed_at: float = -math.inf
    #: when the last connection counted as failed was begun
    failed_began: float = -math.inf
    kind: Kind = "refused"
    open_until: float = 0.0
    #: the try of the half open host that is under way, and since when
    probe: int | None = None
    probe_since: float = 0.0
    #: when a connection to it was last made
    made_at: float = -math.inf


@dataclass
class _Silence:
    """What is known of the answers of a host."""

    #: when the last response header or piece of a body came from it
    answered_at: float = -math.inf
    #: a URL (by its hash: it may carry a credential) that was not answered, and when that was noted
    url: int | None = None
    failed_at: float = -math.inf
    #: 0 while it is not open
    open_until: float = 0.0
    probe: int | None = None
    probe_since: float = 0.0


class HostBreaker:
    """The hosts that failed to connect or to answer lately, safe to use from several threads."""

    def __init__(self) -> None:
        """Make one that is off and remembers nothing."""
        self.enabled = False
        self._lock = threading.Lock()
        self._hosts: dict[Key, _Host] = {}
        self._silences: dict[Key, _Silence] = {}
        self._probes = itertools.count(1)

    @staticmethod
    def _now() -> float:
        return time.monotonic()

    def enable(self, *, enabled: bool = True) -> None:
        """Turn the breaker on or off, forgetting what it remembered."""
        with self._lock:
            self.enabled = enabled
            self._hosts.clear()
            self._silences.clear()

    def admit(self, key: Key) -> tuple[Kind | None, int | None]:
        """Ask whether a connection to a host may be tried.

        Returns:
            The kind of failure it is refused with (None: go ahead), and, for the one that tries a host whose pause
            is over, the number of that try, which must end with `succeeded`, `failed` or `released`.

        """
        with self._lock:
            host = self._hosts.get(key) if self.enabled else None
            if host is None or host.failures < _THRESHOLD:
                return None, None
            now = self._now()
            if now < host.open_until or (host.probe is not None and now - host.probe_since < _FORGET_SECONDS):
                return host.kind, None
            if host.probe is None and now >= host.open_until + _FORGET_SECONDS:
                # nobody came to try it: what it did that long ago says nothing about it now
                del self._hosts[key]
                return None, None
            host.probe, host.probe_since = next(self._probes), now
            return None, host.probe

    def admit_request(self, key: Key) -> tuple[bool, int | None]:
        """Ask whether a request may be sent to a host that may not be answering.

        Returns:
            Whether it may, and, for the one that tries a host whose pause is over, the number of that try, which
            must end with `answered`, `silent` or `released`.

        """
        with self._lock:
            silence = self._silences.get(key) if self.enabled else None
            if silence is None or not silence.open_until:
                return True, None
            now = self._now()
            if now < silence.open_until or (silence.probe is not None and now - silence.probe_since < _FORGET_SECONDS):
                return False, None
            if silence.probe is None and now >= silence.open_until + _FORGET_SECONDS:
                del self._silences[key]
                return True, None
            silence.probe, silence.probe_since = next(self._probes), now
            return True, silence.probe

    def answered(self, key: Key) -> None:
        """Note a response header from a host, of whatever status: it answers, and nothing before counts."""
        with self._lock:
            if self.enabled:
                self._remember(self._silences, key, _Silence(answered_at=self._now()))

    def silent(self, key: Key, url: str, *, began: float, probe: int | None = None) -> None:
        """Note a request, begun at `began`, that got no response header within the whole client timeout."""
        with self._lock:
            if not self.enabled:
                return
            silence = self._silences.get(key) or _Silence()
            tried = probe is not None and silence.probe == probe
            if tried:
                silence.probe = None
            # it answered something while this one was waited for
            if silence.answered_at >= began:
                return
            now = self._now()
            if tried:
                # the address that was tried last may just be slow: only another one says it is the host still
                same = silence.url == hash(url)
                silence.url, silence.failed_at = hash(url), now
                silence.open_until = 0.0 if same else now + PAUSE_SECONDS
            elif now >= silence.open_until:
                # one that is open, or being tried, is not forgotten by a late failure
                if silence.url is None or (not silence.open_until and began - silence.failed_at > _FORGET_SECONDS):
                    silence.url, silence.failed_at, silence.open_until = hash(url), now, 0.0
                elif silence.url == hash(url):
                    silence.failed_at = now
                else:
                    silence.open_until = now + PAUSE_SECONDS
            self._remember(self._silences, key, silence)

    def shut(self, url: str) -> bool:
        """Tell whether the host of a url is one that is not asked now, or by one try at a time.

        A download of it is not waited for by the next (`util.single_flight`): that try may take the client's whole
        timeout, where one that asks for itself is refused at once or after `PROBE_WAIT_SECONDS`. The price is that a
        host that has just come back can be asked for one file by each who waited for that try.
        """
        if not self.enabled:
            return False
        try:
            parsed = urlsplit(url)
            host_of_url = parsed.hostname
            port = parsed.port or {"http": 80, "https": 443}.get(parsed.scheme)
        except ValueError:
            # no url a connection is made to
            return False
        with self._lock:
            now = self._now()
            if any(
                (key[0].lower(), key[1]) == (host_of_url, port)
                and silence.open_until
                and (silence.probe is not None or now < silence.open_until + _FORGET_SECONDS)
                for key, silence in self._silences.items()
            ):
                return True
            return any(
                # the key holds the host as the connector has it, whose case may be the url's
                (key[0].lower(), key[1]) == (host_of_url, port)
                and host.failures >= _THRESHOLD
                # one that `admit` would forget says nothing about the host now
                and (host.probe is not None or now < host.open_until + _FORGET_SECONDS)
                for key, host in self._hosts.items()
            )

    def trying(self, key: Key) -> bool:
        """Tell whether a try of a half open host is under way, whose result is worth waiting for.

        One that has been under way for `PROBE_WAIT_SECONDS` is not: the host is likely still not there, and a request
        would pay that wait for each file.
        """
        with self._lock:
            host = self._hosts.get(key)
            return host is not None and host.probe is not None and self._now() - host.probe_since < PROBE_WAIT_SECONDS

    def started(self) -> float:
        """Give the time a connection is begun at, which `failed` takes."""
        return self._now()

    def succeeded(self, key: Key) -> None:
        """Note a connection that was made: the host is asked again like any other."""
        with self._lock:
            if self.enabled:
                self._remember(self._hosts, key, _Host(made_at=self._now()))

    def failed(self, key: Key, kind: Kind, *, began: float, probe: int | None = None) -> None:
        """Note a connection, begun at `began`, that was refused or not accepted in time."""
        with self._lock:
            if not self.enabled:
                return
            host = self._hosts.get(key) or _Host()
            # one that was under way when a later connection was made says nothing new
            if began <= host.made_at:
                return
            # one of the same blip as the last counted is not counted again, the try of a half open host always is
            if probe is None and began < host.failed_began + _APART_SECONDS:
                return
            now = self._now()
            if host.failures < _THRESHOLD and began - host.failed_at > _FORGET_SECONDS:
                host.failures = 0
            host.failures += 1
            host.failed_at, host.failed_began, host.kind = now, began, kind
            if probe is not None:
                host.probe = None
            if host.failures >= _THRESHOLD and (probe is not None or now >= host.open_until):
                host.open_until = now + PAUSE_SECONDS
            self._remember(self._hosts, key, host)

    def released(self, key: Key, probe: int) -> None:
        """Give up a try of a host without an answer about it (it was cancelled, or failed for another reason)."""
        with self._lock:
            for known in (self._hosts, self._silences):
                if (host := known.get(key)) and host.probe == probe:
                    host.probe = None

    @staticmethod
    def _remember(known: dict[Key, _T], key: Key, host: _T) -> None:
        """Keep what is known of a host as the latest, the caller holding the lock."""
        known.pop(key, None)
        while len(known) >= _MAX_HOSTS:
            del known[next(iter(known))]
        known[key] = host

    def after_fork(self) -> None:
        """Start afresh in a forked process: the lock may be held by a thread that is not there."""
        self._lock = threading.Lock()
        self._hosts = {}
        self._silences = {}


host_breaker = HostBreaker()

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=host_breaker.after_fork)
