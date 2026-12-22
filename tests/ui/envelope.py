# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The envelope of the catalogue answers `coverage` and `glossary` (GH-4890), for the tests that compare two of them."""

from __future__ import annotations

from typing import Any


def without_time(answer: dict[str, Any]) -> dict[str, Any]:
    """Give the answer as it is but for the time it was made, which differs between two asks of the same thing."""
    return {**answer, "metadata": {**answer["metadata"], "retrieved_at": None}}
