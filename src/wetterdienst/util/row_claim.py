# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What a reader tells the server's rows budget while it reads, where it knows no sooner how much it holds (GH-4997).

The REST API sets what takes the claim for the request it serves (`ui.row_budget`); elsewhere a claim does nothing.
A claim never waits.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

_CLAIM: ContextVar[Callable[[int], None] | None] = ContextVar("wetterdienst_row_claim", default=None)


def claim_rows(rows: int) -> None:
    """Say that the request now holds about `rows` rows of about 1 KB."""
    if (claim := _CLAIM.get()) is not None:
        claim(rows)


@contextmanager
def claiming(claim: Callable[[int], None]) -> Generator[None]:
    """Hand the claims made inside, and by threads that copy the context, to `claim`."""
    token = _CLAIM.set(claim)
    try:
        yield
    finally:
        _CLAIM.reset(token)
