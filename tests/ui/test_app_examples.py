# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the years in the app's climate stripes examples to DWD's records (GH-4789).

An example says "Frankfurt since 1937" (`since` in `app/app/utils/examples.ts`; the app's tests hold the words of every
language to it). The stripes of its link must start in that year, with the annual mean temperature they are drawn from.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from wetterdienst.provider.dwd.observation import DwdObservationRequest

APP = Path(__file__).parents[2] / "app"
EXAMPLES = re.findall(
    r"to: '/stripes\?station=(\d+)', since: (\d{4})",
    (APP / "app" / "utils" / "examples.ts").read_text(encoding="utf-8"),
)


@pytest.mark.remote
def test_the_stripes_start_in_the_year_the_label_says() -> None:
    """The first year with an annual mean temperature is the label's."""
    assert EXAMPLES
    for station_id, since in EXAMPLES:
        request = DwdObservationRequest(
            parameters=("annual", "climate_summary", "temperature_air_mean_2m"),
            periods="historical",
        ).filter_by_station_id(station_id)
        df = request.values().all().df.drop_nulls("value")
        assert df["timestamp"].min().year == int(since), station_id
