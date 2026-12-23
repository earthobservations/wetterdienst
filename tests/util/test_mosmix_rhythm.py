# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for `skip_empty` of `dwd/mosmix`: a station is measured against the rhythm of its own values (GH-5023).

The runs are made up: three days of hourly steps from 2026-10-10 00 UTC, of which each station gives some.
"""

from __future__ import annotations

import datetime as dt
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from tests.provider.value_stubs import _settings, stations_result
from wetterdienst import Options
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest, api
from wetterdienst.provider.dwd.mosmix.access import KMLReader

UTC = dt.UTC
_KML = "http://www.opengis.net/kml/2.2"
_DWD_KML = "https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd"
SNOW_RUN = Path(__file__).parents[1] / "provider/dwd/mosmix/MOSMIX-SNOW_S_2026111419_48.kmz"
SNOW_URL = "https://example.invalid/MOSMIX-SNOW_S_2026111419_48.kmz"
STEPS = [dt.datetime(2026, 10, 10, tzinfo=UTC) + dt.timedelta(hours=i) for i in range(120)]

HOURLY = set(range(72))
#: hourly on the first day and every third hour after it
THINNED = set(range(24)) | set(range(24, 72, 3))
#: at 06 and 18 UTC, at 18 UTC alone
TWICE_A_DAY = set(range(6, 72, 12))
ONCE_A_DAY = set(range(18, 72, 24))


def _zipped_run(stations: dict[str, set[int]], element: str = "TTT", beside: str | None = None) -> bytes:
    """Build a zipped run in which each station has the element at the given steps and `-` at the others.

    `beside` is an element that every station gives at every step.
    """
    steps = "".join(f"<dwd:TimeStep>{step:%Y-%m-%dT%H:%M:%S}.000Z</dwd:TimeStep>" for step in STEPS)
    placemarks = "".join(
        f"<kml:Placemark><kml:name>{station_id}</kml:name><kml:ExtendedData>"
        + "".join(
            f'<dwd:Forecast dwd:elementName="{name}"><dwd:value>'
            + " ".join(("280.15" if name == "TTT" else "0.5") if i in steps_of else "-" for i in range(len(STEPS)))
            + "</dwd:value></dwd:Forecast>"
            for name, steps_of in [(element, given), *([(beside, set(range(len(STEPS))))] if beside else [])]
        )
        + "</kml:ExtendedData></kml:Placemark>"
        for station_id, given in stations.items()
    )
    kml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<kml:kml xmlns:kml="{_KML}" xmlns:dwd="{_DWD_KML}"><kml:Document>'
        "<kml:ExtendedData><dwd:ProductDefinition><dwd:Issuer>DWD</dwd:Issuer><dwd:ProductID>MOSMIX</dwd:ProductID>"
        "<dwd:GeneratingProcess>S</dwd:GeneratingProcess><dwd:IssueTime>2026-10-09T23:00:00.000Z</dwd:IssueTime>"
        f"<dwd:ForecastTimeSteps>{steps}</dwd:ForecastTimeSteps></dwd:ProductDefinition></kml:ExtendedData>"
        f"{placemarks}</kml:Document></kml:kml>"
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("run.kml", kml)
    return buffer.getvalue()


def _kept(
    monkeypatch: pytest.MonkeyPatch,
    stations: dict[str, set[int]],
    station_id: str,
    *,
    threshold: float = 0.99,
    window: tuple[dt.datetime, dt.datetime] | None = None,
    dataset: str = "small",
    parameter: str = "ttt",
    beside: str | None = None,
    **kwargs: str,
) -> bool:
    """Tell whether `skip_empty` keeps a station of a run of the given stations."""
    names = {"ttt": "TTT", "sncv": "SnCv"}
    run = _zipped_run(stations, names[parameter], beside and names[beside])
    monkeypatch.setattr(KMLReader, "download", lambda _self, _url: BytesIO(run))
    monkeypatch.setattr(
        api.DwdMosmixValues,
        "get_url_for_date",
        lambda *_args, **_kwargs: "https://example.invalid/MOSMIX_S_2026100923_240.kmz",
    )
    request = DwdMosmixRequest(
        parameters=[("hourly", dataset, name) for name in (parameter, beside) if name],
        start=window[0] if window else None,
        end=window[1] if window else None,
        settings=_settings(),
        options=Options(skip_empty=True, skip_threshold=threshold),
        **kwargs,
    )
    return bool(list(stations_result(request, "hourly", dataset, station_id).values().query()))


@pytest.mark.parametrize(
    "rhythm",
    [HOURLY, THINNED, TWICE_A_DAY, ONCE_A_DAY, set(range(6, 72, 24)) | set(range(7, 72, 24))],
    ids=["hourly", "hourly-then-3-hourly", "twice-a-day", "once-a-day", "two-hours-a-day"],
)
def test_station_with_every_step_of_its_own_rhythm_is_complete(
    monkeypatch: pytest.MonkeyPatch,
    rhythm: set[int],
) -> None:
    """Whatever other stations of the file give: the second gives every hour."""
    assert _kept(monkeypatch, {"A": rhythm, "B": HOURLY}, "A", threshold=1.0)


@pytest.mark.parametrize(
    ("rhythm", "hole"),
    [
        (HOURLY, 40),
        (THINNED, 48),
        (THINNED, 9),
        (TWICE_A_DAY, 6),
        (TWICE_A_DAY, 30),
        (TWICE_A_DAY, 66),
        (ONCE_A_DAY, 42),
    ],
)
def test_a_missing_step_of_the_rhythm_is_a_hole(
    monkeypatch: pytest.MonkeyPatch,
    rhythm: set[int],
    hole: int,
) -> None:
    """One value missing at an hour leaves the hour one of the station's, and the share one step short."""
    assert hole in rhythm
    stations = {"A": rhythm - {hole}, "B": HOURLY}
    share = 1 - 1 / len(rhythm)

    assert not _kept(monkeypatch, stations, "A", threshold=min(share + 0.001, 1.0))
    assert _kept(monkeypatch, stations, "A", threshold=share - 0.001)


@pytest.mark.parametrize(("days", "share"), [(1, 1 / 3), (2, 2 / 3)])
def test_a_station_that_stops_before_the_run_ends_has_the_rest_as_holes(
    monkeypatch: pytest.MonkeyPatch,
    days: int,
    share: float,
) -> None:
    """An element that ends early at one station, and not in the file, is not covered to its end."""
    stations = {"A": set(range(24 * days)), "B": HOURLY}

    assert not _kept(monkeypatch, stations, "A", threshold=share + 0.001)
    assert _kept(monkeypatch, stations, "A", threshold=share - 0.001)


def test_a_single_value_is_one_step_of_those_at_its_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station with one value is measured against every step at that hour of the day."""
    stations = {"A": {30}, "B": HOURLY}

    assert not _kept(monkeypatch, stations, "A", threshold=0.34)
    assert _kept(monkeypatch, stations, "A", threshold=0.33)


def test_an_element_the_station_never_gives_is_not_covered(monkeypatch: pytest.MonkeyPatch) -> None:
    """No value is no rhythm: the station is measured against every step the file gives."""
    assert not _kept(monkeypatch, {"A": set(), "B": HOURLY}, "A", threshold=0.001)


def test_a_step_no_station_gives_is_no_hole(monkeypatch: pytest.MonkeyPatch) -> None:
    """An element that ends before the run does at every station of the file, as at its horizon."""
    stations = {"A": set(range(48)), "B": set(range(48))}

    assert _kept(monkeypatch, stations, "A", threshold=1.0)


def test_a_window_is_measured_at_the_steps_of_the_rhythm(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rhythm is that of the whole run, though the window has one step of it."""
    stations = {"A": TWICE_A_DAY, "B": HOURLY}
    window = (STEPS[29], STEPS[41])

    assert _kept(monkeypatch, stations, "A", threshold=1.0, window=window)
    assert not _kept(monkeypatch, {"A": TWICE_A_DAY - {30}, "B": HOURLY}, "A", threshold=0.001, window=window)


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"station_group": "all_stations"}],
    ids=["single-station-file", "all-stations-file"],
)
def test_holes_of_mosmix_l_show_in_the_file_of_one_station_too(
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, str],
) -> None:
    """The file of a single station has its own steps only, and none of another to tell a missing one by."""
    complete = {"A": TWICE_A_DAY} if not kwargs else {"A": TWICE_A_DAY, "B": HOURLY}
    holed = {**complete, "A": TWICE_A_DAY - {30}}

    assert _kept(monkeypatch, complete, "A", threshold=1.0, dataset="large", **kwargs)
    assert not _kept(monkeypatch, holed, "A", threshold=1.0, dataset="large", **kwargs)


def test_an_hour_given_half_as_often_as_the_fullest_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run of two days: the morning is given on both, the hours after it on one, which is half as often."""
    two_days = set(range(48))
    morning = {i for i in two_days if i % 24 < 12}
    stations = {"A": morning | set(range(12, 24)), "B": two_days}

    # 36 values, and after the last one the 12 steps of the second day at hours that count
    assert not _kept(monkeypatch, stations, "A", threshold=0.751)
    assert _kept(monkeypatch, stations, "A", threshold=0.75)


@pytest.mark.parametrize("kwargs", [{}, {"dataset": "large"}], ids=["all-stations-file", "single-station-file"])
def test_values_outside_the_rhythm_of_the_rest_of_the_run_count_in_their_window(
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, str],
) -> None:
    """Hourly values of the first day of an element that is 3-hourly after it, and a window of two of them."""
    stations = {"A": THINNED, "B": HOURLY} if not kwargs else {"A": THINNED}

    assert _kept(monkeypatch, stations, "A", threshold=1.0, window=(STEPS[4], STEPS[5]), **kwargs)


def test_an_hour_dark_at_the_end_of_a_run_and_not_at_its_start_is_no_hole_in_a_single_station_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """06 to 18 UTC on two days and an hour less at each end on the third, as a daylight element is."""
    daylight = {24 * day + hour for day in (0, 1) for hour in range(6, 19)} | set(range(48 + 7, 48 + 18))

    assert _kept(monkeypatch, {"A": daylight}, "A", threshold=1.0, dataset="large")
    assert not _kept(monkeypatch, {"A": daylight - {36}}, "A", threshold=1.0, dataset="large")


def test_the_fullest_hour_is_that_of_the_most_values_not_of_the_fewest_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that is hourly on its first day only has one step at most hours: one value there is all of them."""
    stations = {"A": set(range(24)) | set(range(24, 48, 3)), "B": set(range(24)) | set(range(24, 120, 3))}

    # 32 values, and every third hour of the three days after them is missing
    assert not _kept(monkeypatch, stations, "A", threshold=32 / 56 + 0.001)
    assert _kept(monkeypatch, stations, "A", threshold=32 / 56 - 0.001)


def test_a_value_missing_beside_the_pause_of_the_night_is_a_hole(monkeypatch: pytest.MonkeyPatch) -> None:
    """06, 12 and 18 UTC, one 12 UTC missing: the gap is as long as the night on either side."""
    given = {24 * day + hour for day in range(3) for hour in (6, 12, 18)}

    assert _kept(monkeypatch, {"A": given, "B": HOURLY}, "A", threshold=1.0)
    assert not _kept(monkeypatch, {"A": given - {36}, "B": HOURLY}, "A", threshold=1.0)


@pytest.mark.parametrize(
    ("parameter", "kept"),
    [("ttt", False), ("sncv", True)],
    ids=["hourly-element", "snow-element"],
)
def test_the_hourly_elements_of_snow_are_measured_at_every_step(
    monkeypatch: pytest.MonkeyPatch,
    parameter: str,
    kept: bool,  # noqa: FBT001
) -> None:
    """Values at every third hour alone are all of a snow element, and a third of the temperature."""
    stations = {"A": set(range(0, 120, 3)), "B": HOURLY}

    assert _kept(monkeypatch, stations, "A", threshold=1.0, dataset="snow", parameter=parameter) is kept


def test_a_snow_element_never_given_is_not_covered_in_a_window_without_a_third_hour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window of 22:00 and 23:00, and the station that never has the element is still without it."""
    window = (STEPS[22], STEPS[23])
    stations = {"A": set(), "B": HOURLY}

    assert not _kept(
        monkeypatch, stations, "A", threshold=0.001, window=window, dataset="snow", parameter="sncv", beside="ttt"
    )


def test_every_station_of_a_snow_run_has_all_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stations go between every third hour and every hour at times of their own, and lack nothing."""
    run = SNOW_RUN.read_bytes()
    monkeypatch.setattr(api.KMLReader, "download", lambda _self, _url: BytesIO(run))
    monkeypatch.setattr(api.DwdMosmixValues, "get_url_for_date", lambda *_args, **_kwargs: SNOW_URL)

    skipped = []
    for station_id in api.MOSMIX_SNOW_STATION_IDS:
        request = DwdMosmixRequest(
            parameters=[("hourly", "snow")], settings=_settings(), options=Options(skip_empty=True)
        )
        if not list(stations_result(request, "hourly", "snow", station_id).values().query()):
            skipped.append(station_id)

    assert skipped == []
