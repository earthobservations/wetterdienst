# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The container's health probe, `python -P -m wetterdienst.ui.healthcheck [URL]` (GH-4602).

The image's `HEALTHCHECK` runs it, and so can a platform's command check (Coolify's "Container command" allows only
letters, digits, spaces and ``- _ . / : = @ , +``, so no `python -c` one-liner passes, but this passes):

- with no argument it reads the listening TCP sockets of the container (`/proc/net/tcp` and `/proc/net/tcp6`, state
  `0A`, the port is the hex after the last `:` of the local address), asks `http://localhost:<port>/health` of each,
  from the lowest port up, and exits 0 on the first answer of 2xx, else 1 (also where nothing listens, or the
  tables are not there, as on macOS);
- with a URL (`http` or `https`) it asks that URL only: exit 0 on 2xx, else 1.

Each request has 3 s in all, not 3 s per socket operation (as `curl --max-time 3` has). A redirect is no answer of
health, as for `curl --fail` without `-L`: only a 2xx of the URL itself counts. Exit codes are 0 and 1 only (Docker
reserves 2 for a `HEALTHCHECK`), also for a command line that is none.

Run it with `-P`: `python -m` puts the working directory first on `sys.path`, and the server's own directory, which
it can write to, must not be able to shadow the standard library (a stray `json.py` there) of the probe.

Standard library only, and no import of the package's own models: a probe every 30 s must not pay for polars or
pydantic. It prints nothing on success and one line to stderr on failure.
"""

from __future__ import annotations

import sys
import threading
import urllib.parse
import urllib.request
from http.client import HTTPException
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from contextlib import AbstractContextManager

    Opener = Callable[..., AbstractContextManager[Any]]

#: the time one request may take (s)
TIMEOUT = 3.0
#: where the kernel lists the TCP sockets of the container's network namespace
PROC_TABLES = (Path("/proc/net/tcp"), Path("/proc/net/tcp6"))
#: the state of a socket in `LISTEN`
LISTEN = "0A"


def listening_ports(tables: Iterable[Path] = PROC_TABLES) -> list[int]:
    """Give the ports with a socket in LISTEN, once each, lowest first; a table that cannot be read is skipped."""
    ports: set[int] = set()
    for table in tables:
        try:
            lines = table.read_text(encoding="ascii", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines[1:]:  # the first line is the header
            fields = line.split()
            # sl local_address rem_address st ...
            if len(fields) < 4 or fields[3] != LISTEN:
                continue
            try:
                ports.add(int(fields[1].rsplit(":", 1)[1], 16))
            except (IndexError, ValueError):
                continue
    return sorted(ports)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follow no redirect: the 3xx is raised as an `HTTPError`, which is no health."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:  # noqa: ARG002
        return None


def _direct_open(url: str, *, timeout: float) -> AbstractContextManager[Any]:
    """Open `url` with no proxy (the probe asks the container itself, whatever `HTTP_PROXY` says) and no redirect."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open(url, timeout=timeout)


def _is_2xx(url: str, timeout: float, opener: Opener) -> bool:
    try:
        with opener(url, timeout=timeout) as response:
            status = response.status
            return isinstance(status, int) and 200 <= status < 300
    except (OSError, ValueError, TypeError, HTTPException):  # URLError and HTTPError are OSErrors
        return False


def ok(url: str, *, timeout: float = TIMEOUT, opener: Opener | None = None) -> bool:
    """Tell whether `url` answers 2xx, itself, within `timeout` in all; anything else is no.

    A refusal, an answer that is no HTTP, a redirect, a slower answer than `timeout` (the request runs in a daemon
    thread that the probe stops waiting for) and a URL that is not `http` or `https` (`file:`, `data:`) are no.
    """
    if urllib.parse.urlsplit(url).scheme not in {"http", "https"}:
        return False
    result: list[bool] = []
    thread = threading.Thread(
        target=lambda: result.append(_is_2xx(url, timeout, opener or _direct_open)),
        daemon=True,
    )
    thread.start()
    thread.join(timeout)
    return bool(result) and result[0]


def probe(
    *,
    tables: Iterable[Path] = PROC_TABLES,
    timeout: float = TIMEOUT,
    opener: Opener | None = None,
) -> bool:
    """Tell whether `/health` answers on any listening port of the container, the lowest port first."""
    return any(
        ok(f"http://localhost:{port}/health", timeout=timeout, opener=opener) for port in listening_ports(tables)
    )


def main(
    argv: Sequence[str],
    *,
    tables: Iterable[Path] = PROC_TABLES,
    timeout: float = TIMEOUT,
    opener: Opener | None = None,
) -> int:
    """Run the probe: 0 where healthy, 1 where not, and for a command line that is none."""
    if len(argv) > 1:
        sys.stderr.write("usage: python -P -m wetterdienst.ui.healthcheck [URL]\n")
        return 1
    if argv:
        if ok(argv[0], timeout=timeout, opener=opener):
            return 0
        sys.stderr.write(f"unhealthy: {argv[0]} did not answer 2xx (http or https, no redirect)\n")
        return 1
    if probe(tables=tables, timeout=timeout, opener=opener):
        return 0
    sys.stderr.write("unhealthy: no listening port answered /health\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
