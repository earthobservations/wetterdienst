# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The Thames at Kingston, as the Environment Agency serves its daily minimum flow, from memory (GH-4574).

One station with 15 days of May 1999. The lowest reading is the -135 m3/s of the 17th, which the Environment Agency
flags ``Good`` and ``Incomplete`` (the case of task U7 of GH-4417); the second lowest is a clean 0.02 and the third an
``Estimated`` 0.04, so that a test can ask for the top row alone (flagged), and, with the -135 left out by a
``filter``, for a flagged row that is not the top one (the second of the rest). The numbers are written here and
nowhere else, so a test works its expectation out of them and not out of the code it holds to account.
"""

from __future__ import annotations

import json
from io import BytesIO
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse

from tests.provider.ea.hydrology.test_api import MEASURE_URL, STATION_URL, STATIONS_URL, _measure, _station
from wetterdienst.provider.ea.hydrology import api as ea_api
from wetterdienst.util.network import File

if TYPE_CHECKING:
    import pytest

STATION = "0004"
NOTATION = "flow-min-86400"
PARAMETERS = "daily/data/discharge_min"
WINDOW = "1999-05-10/1999-05-24"
LOW_DAY = "1999-05-17"
ESTIMATED_DAY = "1999-05-12"
CLEAN_LOW_DAY = "1999-05-20"
#: (day of May 1999, value, quality, completeness): the readings, by their days; the lowest is the faulty -135
Readings = tuple[tuple[int, float, str, str | None], ...]
READINGS: Readings = (
    (10, 1.2, "Good", "Complete"),
    (11, 1.1, "Good", "Complete"),
    (12, 0.04, "Estimated", "Complete"),
    (13, 0.9, "Good", "Complete"),
    (14, 0.8, "Good", "Complete"),
    (15, 0.7, "Good", None),
    (16, 0.6, "Good", "Complete"),
    (17, -135.0, "Good", "Incomplete"),
    (18, 0.5, "Good", "Complete"),
    (19, 0.45, "Good", "Complete"),
    (20, 0.02, "Good", "Complete"),
    (21, 0.4, "Good", "Complete"),
    (22, 0.35, "Good", "Complete"),
    (23, 0.3, "Good", "Complete"),
    (24, 0.25, "Good", "Complete"),
)


def _items(readings: Readings) -> list[dict[str, Any]]:
    """Give the readings as the endpoint writes them: dated 09:00 of the day they name."""
    items = []
    for day, value, quality, completeness in readings:
        item: dict[str, Any] = {"dateTime": f"1999-05-{day:02d}T09:00:00", "value": value, "quality": quality}
        if completeness is not None:
            item["completeness"] = completeness
        items.append(item)
    return items


def serve(monkeypatch: pytest.MonkeyPatch, readings: Readings = READINGS) -> None:
    """Serve the station and its readings (`READINGS`, or the ones given) in place of the EA endpoints."""
    listing = json.dumps({"items": [_station(STATION, [NOTATION])]}).encode()
    station = json.dumps({"items": [{"measures": [_measure(STATION, NOTATION)]}]}).encode()
    readings_url = f"{MEASURE_URL.format(notation=f'{STATION}-{NOTATION}-m3s-qualified')}/readings.json"
    items = _items(readings)

    def download(**kwargs: Any) -> File:  # noqa: ANN401
        url = kwargs["url"]
        if url == STATIONS_URL:
            body = listing
        elif url == STATION_URL.format(station_id=STATION):
            body = station
        elif url.startswith(readings_url):
            limit = parse_qs(urlparse(url).query).get("_limit")
            body = json.dumps({"items": items[: int(limit[0])] if limit else items}).encode()
        else:
            msg = f"unexpected request to {url}"
            raise AssertionError(msg)
        return File(url=url, content=BytesIO(body), status=200)

    monkeypatch.setattr(ea_api, "download_file", download)
