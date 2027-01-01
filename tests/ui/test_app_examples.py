# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the years in the app's climate stripes examples to DWD's records (GH-4789).

A label says "Frankfurt since 1937" (`app/i18n/locales/*.json`, `toolExamples.stripes`); the stripes of its link
(`app/app/utils/examples.ts`) must start in that year, with the annual mean temperature they are drawn from.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from wetterdienst.provider.dwd.observation import DwdObservationRequest

APP = Path(__file__).parents[2] / "app"
EXAMPLES = dict(
    re.findall(
        r"\{ key: '(\w+)', to: '/stripes\?station=(\d+)' \}",
        (APP / "app" / "utils" / "examples.ts").read_text(encoding="utf-8"),
    )
)


def _years(locale: Path) -> dict[str, int]:
    labels = json.loads(locale.read_text(encoding="utf-8"))["toolExamples"]["stripes"]
    return {key: int(re.search(r"\d{4}", label).group()) for key, label in labels.items()}


def test_every_language_names_the_same_years() -> None:
    """The years are written out in each language, and are the same in all of them."""
    english = _years(APP / "i18n" / "locales" / "en.json")
    assert set(english) == set(EXAMPLES)
    for locale in (APP / "i18n" / "locales").glob("*.json"):
        assert _years(locale) == english, locale.name


@pytest.mark.remote
def test_the_stripes_start_in_the_year_the_label_says() -> None:
    """The first year with an annual mean temperature is the label's."""
    labelled = _years(APP / "i18n" / "locales" / "en.json")
    for key, station_id in EXAMPLES.items():
        request = DwdObservationRequest(
            parameters=("annual", "climate_summary", "temperature_air_mean_2m"),
            periods="historical",
        ).filter_by_station_id(station_id)
        df = request.values().all().df.drop_nulls("value")
        assert df["timestamp"].min().year == labelled[key], key
