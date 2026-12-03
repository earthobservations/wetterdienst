# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""DWD KOSTRA-DWD heavy-rainfall statistics by duration and return period, in the versions 2020 and 2010R."""

from wetterdienst.provider.dwd.kostra.api import DwdKostraRequest, DwdKostraResult
from wetterdienst.provider.dwd.kostra.metadata import (
    DEFAULT_VERSION,
    DURATIONS,
    EDITION,
    RETURN_PERIODS,
    VERSIONS,
    KostraVersion,
)

__all__ = [
    "DEFAULT_VERSION",
    "DURATIONS",
    "EDITION",
    "RETURN_PERIODS",
    "VERSIONS",
    "DwdKostraRequest",
    "DwdKostraResult",
    "KostraVersion",
]
