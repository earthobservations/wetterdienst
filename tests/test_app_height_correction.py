# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The app's copy of the quantities brought to an elevation (GH-5204) is the backend's."""

import json
from pathlib import Path

from wetterdienst.metadata.parameter_table import PARAMETERS
from wetterdienst.model.judge import STATION_ELEVATIONS, standard_station_pressure

APP = Path(__file__).parents[1] / "app" / "app" / "utils"


def test_app_corrects_what_the_backend_corrects() -> None:
    """Hold the app's rates and barometric quantities to the parameter table."""
    table = json.loads((APP / "height-correction.json").read_text(encoding="utf-8"))
    assert table["lapse_rates"] == {name: p.lapse_rate for name, p in PARAMETERS.items() if p.lapse_rate}
    assert table["barometric"] == sorted(name for name, p in PARAMETERS.items() if p.barometric)


def test_app_uses_the_backends_barometric_formula() -> None:
    """Hold the app's formula to the backend's standard atmosphere."""
    code = (APP / "height-correction.ts").read_text(encoding="utf-8")
    assert "(1 - 2.25577e-5 * elevation) ** 5.25588" in code
    assert STATION_ELEVATIONS == (-500.0, 9000.0)
    assert round(standard_station_pressure(1000) / standard_station_pressure(0), 6) == round(
        (1 - 2.25577e-5 * 1000) ** 5.25588, 6
    )
