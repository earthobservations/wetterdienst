# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The metadata history of Kiel-Holtenau (02564) and Hamburg-Fuhlsbüttel (01975), as DWD serves it (GH-4622).

The counts are those of Kiel-Holtenau's `daily/climate_summary` history as `tests/ui/cli/test_cli_history.py` reads it
from the server (4 operators, 30 parameter records, 49 devices, 8 geography records, a missing-data summary and about
400 missing periods); the texts are DWD's own wording (`Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3`), and the
dates and the missing periods are made up by a fixed rule, so that a history is the same on every run. Hamburg has the
few records of `tests/provider/dwd/observation/test_api_history.py`. The station lookup is stood in for with DWD's
description file, and `_collect_station_history` of the provider yields these histories: everything between (the
station lookup, the metadata block, the serialisation, the route, the tool) is the real one. Nothing reaches the
network.
"""

from __future__ import annotations

import datetime as dt
import io
from typing import TYPE_CHECKING

from wetterdienst.model.history import (
    History,
    _DeviceHistory,
    _GeographyHistory,
    _MissingDataHistory,
    _MissingPeriod,
    _MissingSummary,
    _NameHistory,
    _OperatorName,
    _ParameterHistory,
    _StationName,
)
from wetterdienst.provider.dwd.observation import api, fileindex, metaindex
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import pytest

    from wetterdienst.model.metadata import DatasetModel

UTC = dt.UTC
DESCRIPTION = (
    b"Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe\r\n"
    b"----------- --------- --------- ------------- --------- --------- ----------------------------------------- "
    b"---------- ------\r\n"
    b"01975 19340801 20261110            11     53.6332    9.9881 Hamburg-Fuhlsb\xfcttel                    "
    b"Hamburg                                  Frei\r\n"
    b"02564 19270201 20261110            28     54.3767   10.1601 Kiel-Holtenau                            "
    b"Schleswig-Holstein                      Frei\r\n"
    b"00044 19710301 20261110            44     52.9336    8.2370 Grossenkneten                            "
    b"Niedersachsen                            Frei\r\n"
    b"00071 19861101 20191231           759     48.2156    8.9784 Albstadt-Badkap                          "
    b"Baden-Wuerttemberg                       Frei\r\n"
    b"00073 19790501 20261110           374     48.6159   13.0506 Aldersbach-Kriestorf                     "
    b"Bayern                                   Frei\r\n"
)
#: three stations that are given a history of Kiel's size, for a request that is more than the budget of a tool
BIG = ("00044", "00071", "00073")
FILES = [
    "tageswerte_KL_01975_19360101_20251231_hist.zip",
    "tageswerte_KL_02564_19740101_20251231_hist.zip",
    *(f"tageswerte_KL_{station}_19740101_20251231_hist.zip" for station in BIG),
    "KL_Tageswerte_Beschreibung_Stationen.txt",
]
#: what a request for the daily climate summary of these stations is made of
REQUEST = {
    "provider": "dwd",
    "network": "observation",
    "parameters": "daily/climate_summary",
}
KIEL = "02564"
HAMBURG = "01975"

#: DWD's code, its description and its unit, as the parameter file of a daily station gives them
_PARAMETERS = (
    ("FM", "Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3", "m/sec"),
    ("FX", "Maximum der Windspitze Messnetz 3", "m/sec"),
    ("RSK", "Tagessumme der Niederschlagshoehe mm  Messnetz 3", "mm"),
    ("RSKF", "Niederschlagsform  (0 kein Niederschlag, 1 nur Regen)", "numerischer Code"),
    ("SDK", "Tagessumme der Sonnenscheindauer h", "Stunden"),
    ("NM", "Tagesmittel des Bedeckungsgrades in Achtel", "Achtel"),
    ("VPM", "Tagesmittel des Dampfdruckes hPa", "hPa"),
    ("PM", "Tagesmittel des Luftdruckes hPa", "hPa"),
    ("TMK", "Tagesmittel der Lufttemperatur in 2m Hoehe °C", "°C"),
    ("UPM", "Tagesmittel der Relativen Feuchte %", "%"),
)
_SOURCES = (
    (
        "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 32-teiligen Windrose."
    ),
    (
        "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 36-teiligen Windrose."
    ),
    (
        "Winddaten (Stundenmittel, maximale Windspitze 23:51-23:50 UTC) generiert aus 10-Minutenmittel von "
        "automatischen Stationen der 2. Generation (AMDA), Richtungsangaben in 36-teiliger Windrose"
    ),
)
_EXTRA = (
    "arithm.Mittel aus mind. 21 Stundenwerten",
    "00:00 - 24:00 MEZ",
    "Beobachtungstermine 07:30, 14:30, 21:30 MEZ",
)
_DEVICES = (
    ("Stationsbarometer", "Luftdruckmessung, konv."),
    ("Psychrometerthermometer (trocken)", "Temperatur/Feuchtemessung, konv."),
    ("Haarhygrometer", "Temperatur/Feuchtemessung, konv."),
    ("Niederschlagsmesser (Hellmann)", "Niederschlagsmessung, konv."),
    ("Sonnenscheinautograph Campbell-Stokes", "Sonnenscheindauer, konv."),
    ("Schalensternanemometer", "Windmessung, konv."),
    ("Thermometer (trocken) Pt100", "Temperatur/Feuchtemessung, autom."),
)


def _day(year: int, month: int, day: int) -> dt.datetime:
    return dt.datetime(year, month, day, tzinfo=UTC)


def kiel(station_id: str = KIEL) -> History:
    """Give the `daily/climate_summary` history of Kiel-Holtenau, with the counts of the real one.

    Another `station_id` gives a station of the same history, the name apart: the size of a history of 115,000
    characters of JSON, which a request for several of them is more than the budget of a tool.
    """
    station = "Kiel-Holtenau" if station_id == KIEL else f"Station {station_id}"
    parameters = [
        _ParameterHistory(
            station_id=station_id,
            valid_from=_day(first, 1, 1),
            valid_to=_day(last, 12, 31),
            station_name=station,
            parameter=code,
            description=description,
            unit=unit,
            data_source=_SOURCES[version],
            extra_info=_EXTRA[version],
            special="",
            literature="",
        )
        for code, description, unit in _PARAMETERS
        for version, (first, last) in enumerate(((1974, 1974), (1975, 2007), (2008, 2026)))
    ]
    devices = []
    for number in range(49):
        kind, method = _DEVICES[number % len(_DEVICES)]
        first = 1986 + (number * 3) % 36
        devices.append(
            _DeviceHistory(
                device_type=kind,
                station_id=station_id,
                station_name=station,
                longitude=10.14 if first < 2009 else 10.1601,
                latitude=54.38 if first < 2009 else 54.3767,
                station_elevation=27.0 if first < 2009 else 28.41,
                device_height=[31.0, 2.0, 1.0, 1.5, 10.0][number % 5],
                valid_from=_day(first, 6, 1),
                valid_to=_day(first + 1 + number % 7, 11, 17),
                method=method,
            )
        )
    elevations = [(4.0, 54.3767, 10.1601), (4.3, 54.3767, 10.1601), (5.0, 54.38, 10.15), (6.0, 54.38, 10.15)]
    elevations += [(27.0, 54.38, 10.14), (27.5, 54.38, 10.14), (28.0, 54.3767, 10.1601), (28.41, 54.3767, 10.1601)]
    starts = [(1927, 2, 1), (1935, 4, 1), (1951, 1, 17), (1974, 1, 1), (1986, 6, 1), (2002, 1, 1), (2009, 11, 18)]
    geography = [
        _GeographyHistory(
            station_id=station_id,
            station_elevation=height,
            latitude=latitude,
            longitude=longitude,
            valid_from=_day(*(starts[n] if n < len(starts) else (2013, 1, 1))),
            valid_to=_day(*starts[n + 1]) - dt.timedelta(days=1) if n + 1 < len(starts) else None,
            station_name=station,
        )
        for n, (height, latitude, longitude) in enumerate(elevations)
    ]
    periods = []
    for number in range(398):
        start = _day(1974, 1, 1) + dt.timedelta(days=(number * 37) % 18000)
        periods.append(
            _MissingPeriod(
                station_id=station_id,
                station_name=station,
                parameter=("TMK", "RSK", "SDK", "UPM", "PM")[number % 5],
                valid_from=start,
                valid_to=start + dt.timedelta(days=number % 4),
                missing_count=1 + number % 4,
                description="",
            )
        )
    summary = [
        _MissingSummary(
            station_id=station_id,
            station_name=station,
            parameter=code,
            valid_from=_day(1974, 1, 1),
            valid_to=_day(2026, 6, 16),
            missing_count=147 + n,
            description="Gesamt_Messzeitraum",
        )
        for n, code in enumerate(("TMK", "RSK"))
    ]
    return History(
        station_id=station_id,
        resolution="daily",
        dataset="climate_summary",
        name=_NameHistory(
            station=[
                _StationName(station_id=station_id, station_name=station, valid_from=_day(1927, 2, 1), valid_to=None)
            ],
            operator=[
                _OperatorName(
                    station_id=station_id, operator_name=name, valid_from=_day(*first), valid_to=last and _day(*last)
                )
                for name, first, last in (
                    ("Wetterdienst", (1927, 2, 1), (1951, 1, 16)),
                    ("GeophysBdBw", (1951, 1, 17), (2002, 12, 31)),
                    ("GeoInfoDBw", (2003, 1, 1), (2012, 12, 31)),
                    ("DWD", (2013, 1, 1), None),
                )
            ],
        ),
        parameter=parameters,
        device=devices,
        geography=geography,
        missing_data=_MissingDataHistory(summary=summary, periods=periods),
    )


def hamburg() -> History:
    """Give the `daily/climate_summary` history of Hamburg-Fuhlsbüttel: the few records of the file it is read from."""
    station = "Hamburg-Fuhlsbüttel"
    return History(
        station_id=HAMBURG,
        resolution="daily",
        dataset="climate_summary",
        name=_NameHistory(
            station=[
                _StationName(station_id=HAMBURG, station_name=station, valid_from=_day(1934, 8, 1), valid_to=None)
            ],
            operator=[
                _OperatorName(
                    station_id=HAMBURG,
                    operator_name="Wetterdienst",
                    valid_from=_day(1934, 8, 1),
                    valid_to=_day(1952, 11, 10),
                ),
                _OperatorName(station_id=HAMBURG, operator_name="DWD", valid_from=_day(1952, 11, 11), valid_to=None),
            ],
        ),
        parameter=[
            _ParameterHistory(
                station_id=HAMBURG,
                valid_from=_day(1950, 1, 1),
                valid_to=_day(1974, 12, 31),
                station_name=station,
                parameter="FM",
                description=_PARAMETERS[0][1],
                unit="m/sec",
                data_source=_SOURCES[0],
                extra_info=_EXTRA[0],
                special="",
                literature="",
            )
        ],
        device=[
            _DeviceHistory(
                device_type="Psychrometerthermometer (trocken)",
                station_id=HAMBURG,
                station_name=station,
                longitude=10.0,
                latitude=53.63,
                station_elevation=12.0,
                device_height=2.0,
                valid_from=_day(1936, 1, 1),
                valid_to=_day(1946, 10, 31),
                method="Temperatur/Feuchtemessung, konv.",
            )
        ],
        geography=[
            _GeographyHistory(
                station_id=HAMBURG,
                station_elevation=11.7,
                latitude=53.638,
                longitude=9.9994,
                valid_from=_day(1934, 8, 1),
                valid_to=_day(1935, 12, 31),
                station_name=station,
            ),
            _GeographyHistory(
                station_id=HAMBURG,
                station_elevation=10.65,
                latitude=53.6332,
                longitude=9.9881,
                valid_from=_day(2008, 6, 1),
                valid_to=None,
                station_name=station,
            ),
        ],
        missing_data=_MissingDataHistory(
            summary=[
                _MissingSummary(
                    station_id=HAMBURG,
                    station_name=station,
                    parameter="TMK",
                    valid_from=_day(1936, 1, 1),
                    valid_to=_day(2026, 4, 18),
                    missing_count=1,
                    description="Gesamt_Messzeitraum",
                )
            ],
            periods=[
                _MissingPeriod(
                    station_id=HAMBURG,
                    station_name=station,
                    parameter="TMK",
                    valid_from=_day(2026, 1, 9),
                    valid_to=_day(2026, 1, 9),
                    missing_count=1,
                    description="",
                )
            ],
        ),
    )


HISTORIES = {KIEL: kiel, HAMBURG: hamburg, **{station: (lambda s=station: kiel(s)) for station in BIG}}


def install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stand in for DWD's server and for the reading of a history file: Kiel and Hamburg, each with its history."""

    def listing(url: str, settings: object, cache_expiry: object = None) -> list[str]:  # noqa: ARG001
        return [f"{url}{name}" for name in FILES]

    def collect(self: object, station_id: str, available_datasets: list[DatasetModel]) -> Iterator[History]:  # noqa: ARG001
        if station_id in HISTORIES:
            yield HISTORIES[station_id]()

    monkeypatch.setattr(fileindex, "list_remote_files_fsspec", listing)
    monkeypatch.setattr(
        metaindex, "download_file", lambda url, **_: File(url=url, content=io.BytesIO(DESCRIPTION), status=200)
    )
    monkeypatch.setattr(api.DwdObservationHistory, "_collect_station_history", collect)
    monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path / "cache"))
