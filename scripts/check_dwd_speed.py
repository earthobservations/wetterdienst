# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Say at the start of a remote CI job whether this machine gets data from DWD fast enough to test (GH-5285).

Some GitHub runners are served by opendata.dwd.de at a small fraction of the usual speed. The remote tests then run into
their 600 s limit one after the other, and the job is cancelled at its own limit, after 90 minutes and without a
summary. This reads the start of a large file, and ends the job where that is too slow.

Exits 1 after two tries that each were too slow or got no answer at all: a TLS handshake that times out has turned out
to be a sign of such a runner as well. The cost: while DWD answers nobody, a remote job ends here, and the tests of the
other providers do not run either. An answer with an HTTP error, a certificate that does not verify, or a transfer that
breaks off says nothing about the speed: the tests then run, and skip what is down as they always do.

Standard library only: it runs before the project is installed.
"""

import argparse
import http.client
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

#: a file that is always there, about 40 MB, of which the start is read
URL = "https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_S/all_stations/kml/MOSMIX_S_LATEST_240.kmz"
#: how much of it is read, in bytes
SIZE = 8_000_000
#: how long a measurement reads at most, in seconds
SECONDS = 25.0
#: below this many bytes a second the job is ended. In the job logs the test that reads and parses MOSMIX_S (41 MB)
#: takes 3 to 5 s on a usual runner (about 10 MB/s) and 6 to 10 minutes on those of GH-5285 (about 0.1 MB/s). Runners
#: between, at 0.3 to 1 MB/s, have finished most of the suite within the job's limit and are let through
FLOOR = 300_000.0
#: how long the server may be silent, in seconds
TIMEOUT = 15.0
#: how long after an unanswered request the next is made: a refused connection or a failed name lookup returns at once
PAUSE = 15.0


class NoAnswerError(Exception):
    """The host was not reached, or sent no response."""


def measure(url: str, *, size: int = SIZE, seconds: float = SECONDS, timeout: float = TIMEOUT) -> float | None:
    """Read up to `size` bytes for up to `seconds` and return the bytes a second, or None where that says nothing.

    Raises:
        NoAnswerError: there was no response to measure.

    """
    request = urllib.request.Request(url, headers={"Range": f"bytes=0-{size - 1}"})  # noqa: S310
    try:
        response = urllib.request.urlopen(request, timeout=timeout)  # noqa: S310
    except urllib.error.HTTPError as error:
        print(f"answered with an error: {error!r}")
        return None
    except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
        if isinstance(getattr(error, "reason", None), ssl.SSLCertVerificationError):
            # the host answered, and another runner would be refused too
            print(f"the certificate does not verify: {error!r}")
            return None
        raise NoAnswerError(repr(error)) from error
    with response:
        started = time.monotonic()
        received = 0
        broke = False
        try:
            while received < size and time.monotonic() - started < seconds:
                chunk = response.read1(64 * 1024)
                if not chunk:
                    break
                received += len(chunk)
        except TimeoutError:
            # silent for `timeout`: as slow as it gets, and counted over the whole of the reading
            pass
        except (http.client.HTTPException, OSError) as error:
            print(f"the transfer broke off: {error!r}")
            broke = True
        elapsed = max(time.monotonic() - started, 1e-6)
    if broke or (received < size and elapsed < min(seconds, timeout) / 2):
        return None
    return received / elapsed


def report(rates: list[float | None], floor: float) -> tuple[str, str]:
    """Return the title of the error and what the summary of the job says when it is ended; None is a try unanswered."""
    measured = " and ".join("no answer" if rate is None else f"{rate / 1e6:.2f} MB/s" for rate in rates)
    if all(rate is None for rate in rates):
        title = "No answer from DWD to this runner"
        heading = "no answer from this runner"
        found = "opendata.dwd.de gave no answer to two requests (none within the timeout, or no connection)."
    else:
        title = "Runner too slow for DWD"
        heading = "this runner gets data from opendata.dwd.de too slowly"
        found = f"Measured {measured}, below the floor of {floor / 1e6:.2f} MB/s."
    text = (
        f"## Nothing was tested: {heading}\n\n"
        f"{found}\n\n"
        "This is not a failed test. No test of this job was run, those of the other providers included.\n"
        "Run the job again to get another runner (`gh run rerun <run> --failed`).\n"
    )
    return f"{title}, nothing was tested", text


def main(argv: list[str] | None = None) -> int:
    """Measure, say what was measured, and return 1 where the job is to be ended."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=URL)
    parser.add_argument("--floor", type=float, default=FLOOR, help="bytes a second")
    parser.add_argument("--seconds", type=float, default=SECONDS)
    parser.add_argument("--timeout", type=float, default=TIMEOUT)
    parser.add_argument("--pause", type=float, default=PAUSE)
    arguments = parser.parse_args(argv)
    rates: list[float | None] = []
    # a second try, so that one bad moment does not end a job
    for attempt in range(2):
        if attempt and rates[-1] is None:
            time.sleep(arguments.pause)
        try:
            rate = measure(arguments.url, seconds=arguments.seconds, timeout=arguments.timeout)
        except NoAnswerError as error:
            print(f"no answer to measure: {error}")
            rates.append(None)
            continue
        if rate is None:
            print("::warning title=DWD speed not measured::The speed of opendata.dwd.de was not measured.")
            return 0
        print(f"opendata.dwd.de: {rate / 1e6:.2f} MB/s (floor {arguments.floor / 1e6:.2f} MB/s)")
        if rate >= arguments.floor:
            return 0
        rates.append(rate)
    title, text = report(rates, arguments.floor)
    print(f"::error title={title}::This is not a failed test: run the job again.")
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(text)
    return 1


if __name__ == "__main__":
    sys.exit(main())
