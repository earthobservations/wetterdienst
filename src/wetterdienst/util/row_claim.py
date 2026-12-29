# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What a reader tells the server's rows budget while it reads (GH-4997).

The REST API sets what takes the claims of the request it serves (`ui.row_budget`); elsewhere they do nothing.

A reader whose files are large calls `start_reading` once it has downloaded them and before it parses them: the request
holds what reading takes from there on, and not while it downloads. The walk over the stations calls `done_reading`
once a station is read and shaped. `claim_rows` is for a reader that knows no sooner how much it holds.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Generator


class Claims(Protocol):
    """What takes the claims of one request."""

    def claim(self, rows: int) -> None:
        """Hold `rows` in all, without waiting."""

    def start_reading(self) -> None:
        """Hold what reading takes, waiting for the room."""

    def done_reading(self) -> None:
        """Give back what reading took."""


_CLAIMS: ContextVar[Claims | None] = ContextVar("wetterdienst_row_claim", default=None)


def claim_rows(rows: int) -> None:
    """Say that the request now holds about `rows` rows of about 1 KB; it never waits."""
    if (claims := _CLAIMS.get()) is not None:
        claims.claim(rows)


def start_reading() -> None:
    """Say that large files are downloaded and are parsed next; it may wait for what others read."""
    if (claims := _CLAIMS.get()) is not None:
        claims.start_reading()


def done_reading() -> None:
    """Say that what was parsed is read and shaped, and only the rows of the answer are kept."""
    if (claims := _CLAIMS.get()) is not None:
        claims.done_reading()


@contextmanager
def claiming(claims: Claims) -> Generator[None]:
    """Hand the claims made inside, and by threads that copy the context, to `claims`."""
    token = _CLAIMS.set(claims)
    try:
        yield
    finally:
        _CLAIMS.reset(token)
