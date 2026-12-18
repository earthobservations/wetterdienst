# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A product named by its text is the product (GH-4857): `start` is read for the parameter, not for the argument."""

from __future__ import annotations

import datetime as real
from unittest import mock

import pytest

from wetterdienst.provider.dwd.radar import DwdRadarDate, DwdRadarParameter, DwdRadarValues
from wetterdienst.provider.dwd.radar import api as radar_api


class _Clock(real.datetime):
    """A `datetime` whose `now` is 19:10 UTC on 2026-12-17."""

    @classmethod
    def now(cls, tz: real.tzinfo | None = None) -> _Clock:
        return cls(2026, 12, 17, 19, 10, tzinfo=tz)


def _at_1910() -> mock._patch:
    clock = mock.Mock(wraps=real)
    clock.datetime = _Clock
    clock.timedelta = real.timedelta
    return mock.patch.object(radar_api, "dt", clock)


@pytest.mark.parametrize("parameter", [DwdRadarParameter.RADOLAN_CDC, "radolan_cdc", "RADOLAN_CDC"])
def test_current_radolan_before_minute_20_asks_for_the_hour_before(parameter: object) -> None:
    """RADOLAN of an hour is published after minute 20: at 19:10 the hour is the one before, as for the enum."""
    with _at_1910():
        request = DwdRadarValues(parameter=parameter, resolution="hourly", start=DwdRadarDate.CURRENT)
        wanted = DwdRadarValues(
            parameter=DwdRadarParameter.RADOLAN_CDC, resolution="hourly", start=DwdRadarDate.CURRENT
        )
    assert request.start == wanted.start
    # and it is the hour before 19:10, not the one asked for at the time of the request
    assert request.start < real.datetime(2026, 12, 17, 18, 30, tzinfo=real.UTC)


@pytest.mark.parametrize("parameter", [DwdRadarParameter.RADOLAN_CDC, "radolan_cdc"])
def test_most_recent_radolan_is_a_time_whatever_the_parameter_is_spelled_as(parameter: object) -> None:
    """`start` was left the enum for the text, which matched no file and gave an empty answer."""
    with _at_1910():
        request = DwdRadarValues(parameter=parameter, resolution="hourly", start=DwdRadarDate.MOST_RECENT)
    assert isinstance(request.start, real.datetime)


@pytest.mark.parametrize("parameter", [DwdRadarParameter.RW_REFLECTIVITY, "rw_reflectivity", "sf_reflectivity"])
def test_most_recent_of_a_binary_product_is_refused_and_not_an_empty_answer(parameter: object) -> None:
    """A binary product has no slot to go back to, so the enum stayed in `start` and nothing was ever found."""
    with pytest.raises(ValueError, match="MOST_RECENT"):
        DwdRadarValues(parameter=parameter, start=DwdRadarDate.MOST_RECENT)
