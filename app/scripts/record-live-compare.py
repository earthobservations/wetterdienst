# Copyright (c) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
# ruff: noqa: INP001, T201
"""Record what the live example's comparison of a station is held to (GH-5196).

For each case, into `app/tests/fixtures/live-compare.json`: the answer of `GET /api/values` the app asks for, and what
the backend's interpolation gives at the station with the station, and every one that would answer for it, taken out of
the station list. It reads DWD's open data:

    uv run python app/scripts/record-live-compare.py

`app/tests/unit/live-compare.test.ts` holds the browser to the fixture, and
`tests/core/test_interpolate_leave_one_out.py` holds the fixture to the backend's rules, offline.
"""

import json
import re
from pathlib import Path

import polars as pl
from fastapi.testclient import TestClient

from wetterdienst import Options
from wetterdienst.core.interpolate import get_interpolated_df
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui.restapi import app

FIXTURE = Path(__file__).parents[1] / "tests" / "fixtures" / "live-compare.json"
#: the search radius of daily values, which the app asks for (`ESTIMATE_REACH_KM`)
REACH_KM = 40

#: name, parameter, station id, whether the station's height is given, first and last day
CASES = [
    ("Offenbach near Frankfurt", "temperature_air_mean_2m", "07341", True, "2022-01-01", "2022-01-31"),
    ("Brocken at its height", "temperature_air_mean_2m", "00722", True, "2022-01-01", "2022-01-31"),
    ("Brocken without a height", "temperature_air_mean_2m", "00722", False, "2022-01-01", "2022-01-31"),
    ("Frankfurt airport, rain", "precipitation_amount", "01420", False, "2022-01-01", "2022-01-31"),
    ("Wernigerode, pressure", "pressure_air_site_mean", "05490", True, "2022-01-01", "2022-01-31"),
    ("Kahl with a gap", "temperature_air_mean_2m", "02480", True, "2009-02-01", "2009-02-28"),
    ("Offenbach with a neighbour's gap", "temperature_air_mean_2m", "07341", True, "2009-02-01", "2009-02-28"),
    # pressure is measured at too few stations for 40 km to surround one: a wider search radius, to hold the formula
    ("Harzgerode, pressure within 120 km", "pressure_air_site_mean", "02044", True, "2022-01-01", "2022-01-31", 120),
    ("Arkona at the coast, not surrounded", "temperature_air_mean_2m", "00183", True, "2022-01-01", "2022-01-31"),
    ("List on Sylt, no station near", "temperature_air_mean_2m", "03032", True, "2022-01-01", "2022-01-31"),
]


def record(  # noqa: PLR0917
    client: TestClient,
    name: str,
    parameter: str,
    station_id: str,
    with_height: bool,  # noqa: FBT001
    start: str,
    end: str,
    reach: int = REACH_KM,
) -> dict:
    """Give one case: the request, the answer the app reads and the estimate without the station."""
    request = DwdObservationRequest(
        parameters=("daily", "climate_summary", parameter),
        start=start,
        end=end,
        options=Options(estimate_radius_smooth=reach),
    )
    stations = request.all().df
    station = stations.filter(pl.col("station_id") == station_id).row(0, named=True)
    latitude, longitude = station["latitude"], station["longitude"]
    elevation = station["elevation"] if with_height else None
    query = {
        "provider": "dwd",
        "network": "observation",
        "parameters": f"daily/climate_summary/{parameter}",
        "timestamp": f"{start}/{end}",
        "latitude": re.sub(r"\.0$", "", str(latitude)),
        "longitude": re.sub(r"\.0$", "", str(longitude)),
        "distance": str(reach),
        "with_stations": "true",
        # with it the parameters, which name the unit
        "with_metadata": "true",
    }
    response = client.get("/api/values", params=query)
    response.raise_for_status()
    answer = response.json()

    near = request.filter_by_distance((latitude, longitude), 1).df
    left_out = {station_id, *near.filter(pl.col("distance") < 1).get_column("station_id")}
    left_out |= set(stations.filter(pl.col("name") == station["name"]).get_column("station_id"))
    df = get_interpolated_df(
        request, latitude, longitude, elevation, df_all=stations.filter(~pl.col("station_id").is_in(left_out))
    )
    keys = ("station_id", "name", "latitude", "longitude", "elevation", "distance", "start_timestamp", "end_timestamp")
    metadata = answer["metadata"]
    return {
        "name": name,
        "request": {
            "mode": "interpolation",
            "parameter": parameter,
            "latitude": latitude,
            "longitude": longitude,
            "elevation": elevation,
            "start": start,
            "end": end,
        },
        "station": {
            "id": station_id,
            "name": station["name"],
            "latitude": latitude,
            "longitude": longitude,
            "elevation": station["elevation"],
            "distance": 0,
        },
        "query": query,
        "answer": {
            "metadata": {
                "parameters": [{"unit_symbol": p["unit_symbol"]} for p in metadata["parameters"]],
                "warnings": [{"code": w["code"]} for w in metadata.get("warnings", [])],
            },
            "stations": [{key: row[key] for key in keys} for row in answer["stations"]],
            "values": [
                {"station_id": row["station_id"], "timestamp": row["timestamp"][:10], "value": row["value"]}
                | ({"quality_flags": row["quality_flags"]} if "suspect:" in (row["quality_flags"] or "") else {})
                for row in answer["values"]
            ],
        },
        "expected": [
            {"date": row["timestamp"].date().isoformat(), "value": row["value"], "taken": row["taken_station_ids"]}
            for row in df.iter_rows(named=True)
        ],
    }


def main() -> None:
    """Write the fixture, one row to a line."""
    client = TestClient(app)
    cases = [record(client, *case) for case in CASES]
    text = json.dumps(cases, indent=1, ensure_ascii=False)
    # an object or a list of ids to a line
    text = re.sub(r"\[[^\[\]{}]*\]", lambda m: re.sub(r"\n\s*", "", m.group()).replace(",", ", "), text)
    text = re.sub(r"\{[^{}]*\}", lambda m: re.sub(r"\n\s*", " ", m.group()), text)
    FIXTURE.write_text(f"{text}\n", encoding="utf-8")
    for case in cases:
        values = [row["value"] for row in case["expected"]]
        print(
            case["name"],
            f"{len(case['answer']['stations'])} stations,",
            f"{sum(v is not None for v in values)}/{len(values)} days",
        )


if __name__ == "__main__":
    main()
