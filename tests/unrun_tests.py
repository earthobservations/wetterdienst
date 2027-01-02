# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Name the tests that did not run when a session is stopped at its deadline (GH-5458).

Only in the controlling process, which is told the collection and every report, with xdist or without.
"""

from __future__ import annotations

import threading
from collections import Counter

#: the tests of this run, in the order of the collection
_COLLECTED: dict[str, None] = {}
#: those that have their last report
_DONE: dict[str, None] = {}
#: those whose attempt is to be run again
_AGAIN: dict[str, None] = {}
#: set once the collection is known
COLLECTION = threading.Event()
#: the most tests named in the log; the job summary takes more, up to its limit of 1 MiB
_MOST_IN_LOG = 500
_MOST_IN_SUMMARY_BYTES = 900_000


def collected(ids: list[str]) -> None:
    """Note the collection of this process or of a worker."""
    _COLLECTED.update(dict.fromkeys(ids))
    COLLECTION.set()


def reported(nodeid: str, when: str, outcome: str) -> None:
    """Note a report: a test is done with its teardown, or with the report of the worker that crashed on it."""
    if when == "???" and outcome == "rerun":
        # a crashed attempt that is run again: it has no teardown
        _AGAIN.pop(nodeid, None)
    elif when == "teardown" and (outcome == "rerun" or nodeid in _AGAIN):
        # the last report of an attempt that is run again
        _AGAIN.pop(nodeid, None)
    elif outcome == "rerun":
        # the teardown of the attempt is still reported, and does not end the test
        _AGAIN[nodeid] = None
    elif when in {"teardown", "???"}:
        _DONE[nodeid] = None


def report() -> tuple[str, str]:
    """Give the tests that are not done, as text for the log and as Markdown for the job summary."""
    if not COLLECTION.is_set():
        text = "The collection had not finished: no test of this run ran."
        return text, f"### Tests that did not run\n\n{text}\n"
    done = set(_DONE)
    unrun = [nodeid for nodeid in list(_COLLECTED) if nodeid not in done]
    head = f"{len(unrun)} of {len(_COLLECTED)} tests did not run or did not finish"
    by_file = Counter(nodeid.split("::")[0] for nodeid in unrun)
    files = [f"{count:6d}  {file}" for file, count in sorted(by_file.items(), key=lambda item: (-item[1], item[0]))]
    names = unrun[:_MOST_IN_LOG]
    if len(unrun) > len(names):
        names.append(f"... and {len(unrun) - len(names)} more (the job summary names them)")
    text = "\n".join([f"{head}, by file:", *files, "", "These are:", *(f"  {name}" for name in names)])
    markdown = "\n".join(["### Tests that did not run", "", head + ".", "", *(f"- `{nodeid}`" for nodeid in unrun)])
    if len(markdown.encode()) > _MOST_IN_SUMMARY_BYTES:
        markdown = markdown.encode()[:_MOST_IN_SUMMARY_BYTES].decode(errors="ignore") + "\n\n(cut)"
    return text, markdown + "\n"
