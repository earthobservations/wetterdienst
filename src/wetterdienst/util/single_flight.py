# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""One run at a time of the same work, shared by the threads that ask for it meanwhile (GH-4902).

The first caller for a key runs the work in its own thread; a caller that comes while it runs waits for it and is
handed the same result, or a copy of its failure. Nothing is kept once it is over: a later caller runs it again.

- A waiter whose request is cancelled leaves alone (`util.cancellation`): the work is not its to end.
- Where the work ends without an answer -- the request of the one that ran it was cancelled, an interrupt -- one of
  the waiters takes it over.
- A waiter does not wait for a run longer than `wait`: after that it does the work itself. Where one use is inside
  another, as in a download (`util.network`), that is once for each.
- The lock is held to look at the list of runs, never while one runs or is waited for.
"""

from __future__ import annotations

import copy
import os
import threading
import time
from typing import TYPE_CHECKING, Generic, TypeVar

from wetterdienst.util.cancellation import check as check_cancelled

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable

_T = TypeVar("_T")

#: how often a waiter looks whether its request has been cancelled
_LOOK_SECONDS = 0.1


class _Flight(Generic[_T]):
    def __init__(self) -> None:
        self.owner = threading.get_ident()
        self.done = threading.Event()
        #: whether the work ended with an answer, a result or a failure
        self.answered = False
        self.result: _T
        self.error: Exception | None = None


def copy_of_error(error: Exception) -> Exception:
    """Give an exception of its own that says what `error` says, or `error` where none can be made.

    One instance raised in several threads gathers the tracebacks of all of them, and what one does to it (drop its
    chain, scrub it) the others meet. Made without its `__init__`, whose arguments are not what `args` holds for the
    errors of the HTTP client.
    """
    cls = type(error)
    try:
        made = cls.__new__(cls, *error.args)
        made.__dict__.update(copy.copy(error.__dict__))
        made.args = error.args
        if isinstance(error, OSError):
            # not in `__dict__`, and not set by `__new__` for a subclass with an `__init__` of its own
            for name in ("errno", "strerror", "filename"):
                if (value := getattr(error, name)) is not None:
                    setattr(made, name, value)
    except Exception:  # noqa: BLE001 -- the failure itself is better than one about copying it
        return error
    made.__cause__ = error.__cause__
    made.__context__ = error.__context__
    made.__suppress_context__ = error.__suppress_context__
    return made


def _wait_for(flight: _Flight, until: float) -> bool:
    """Wait for a run to end, False where it has not by `until`; raise where the request of the waiter is cancelled."""
    while not flight.done.wait(max(min(_LOOK_SECONDS, until - time.monotonic()), 0)):
        check_cancelled()
        if time.monotonic() >= until:
            return False
    check_cancelled()
    return True


class Flights:
    """The runs under way, by their key."""

    def __init__(self) -> None:
        """Make one with nothing under way."""
        self._lock = threading.Lock()
        self._flights: dict[Hashable, _Flight] = {}

    def run(self, key: Hashable | None, work: Callable[[], _T], *, wait: float) -> tuple[_T, bool]:
        """Run `work`, or wait for the run of `key` that is under way.

        Returns:
            The result, and whether it is that of another caller's run. A `key` of None shares with nobody.

        """
        if key is None:
            return work(), False
        until = time.monotonic() + wait
        while True:
            with self._lock:
                flight = self._flights.get(key)
                if flight is None:
                    flight = self._flights[key] = _Flight()
                    break
            # no waiting for the work that is asking, nor past `until`
            if flight.owner == threading.get_ident():
                return work(), False
            if not _wait_for(flight, until):
                # one that has run this long is not waited for by the next ones either, which also ends a run that an
                # interrupt left in the list between its entry and its `try`
                self._forget(key, flight)
                return work(), False
            if flight.answered:
                if flight.error is not None:
                    raise copy_of_error(flight.error)
                return flight.result, True
        try:
            flight.result = work()
            flight.answered = True
        except Exception as error:
            # kept without the traceback, whose frames hold what the run read, and taken before the caller of this
            # changes it
            flight.error = copy_of_error(error).with_traceback(None)
            flight.answered = True
            raise
        finally:
            self._forget(key, flight)
            flight.done.set()
        return flight.result, False

    def _forget(self, key: Hashable, flight: _Flight) -> None:
        with self._lock:
            if self._flights.get(key) is flight:
                del self._flights[key]

    def after_fork(self) -> None:
        """Start afresh in a forked process, where no thread runs what was under way."""
        self._lock = threading.Lock()
        self._flights = {}


downloads = Flights()

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=downloads.after_fork)
