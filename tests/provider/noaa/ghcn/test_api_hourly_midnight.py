# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A row of a GHCNh file whose `DATE` is `T24:00:00` is left out and told, never a 500 (GH-4859)."""

from __future__ import annotations

import datetime as dt

import pytest

from tests.provider.value_stubs import ghcnh_inventory, ghcnh_psv, serve
from wetterdienst import Options, Settings
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest, api
from wetterdienst.util.response_warnings import UNREADABLE_TIMESTAMP, begin_response, recorded_warnings

_STATIONS = (
    b"GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
    b"JAI0000RJTD,35.6833,139.7667,36.0,,TOKYO,,,,RJTD,JP\n"
)


def _read(monkeypatch: pytest.MonkeyPatch, rows: list[tuple[str, dict[str, str]]]) -> object:
    columns = [
        parameter.name_original
        for parameter in NoaaGhcnRequest(
            parameters=[("hourly", "data")], settings=Settings(cache_disable=True)
        ).metadata["hourly"]["data"]
    ]
    body = ghcnh_psv("JAI0000RJTD", columns, rows)
    serve(
        monkeypatch,
        api,
        {"ghcnh-station-list": _STATIONS, "ghcnh-inventory": ghcnh_inventory(_STATIONS), "GHCNh_JAI0000RJTD": body},
    )
    begin_response()
    return (
        NoaaGhcnRequest(
            parameters=[("hourly", "data", "temperature_air_2m")],
            start=dt.datetime(2026, 4, 3, tzinfo=dt.UTC),
            end=dt.datetime(2026, 4, 4, 6, tzinfo=dt.UTC),
            settings=Settings(cache_disable=True),
            options=Options(drop_nulls=False),
        )
        .filter_by_station_id("JAI0000RJTD")
        .values()
        .all()
    )


# the rows around the third of April 2026 in `GHCNh_JAI0000RJTD_por.psv` (read 2026-12-17, line 509268): the row of
# `T24:00:00` stands between 23:00 and the next 00:00, which have their own rows, and it reads 0.7 degC beside 14.75
# and 15.35
_TOKYO = [
    ("2026-04-03T22:00:00", {"temperature": "14.55", "temperature_Source_Code": "412"}),
    ("2026-04-03T23:00:00", {"temperature": "14.75", "temperature_Source_Code": "412"}),
    ("2026-04-03T24:00:00", {"temperature": "0.7", "temperature_Source_Code": "412"}),
    ("2026-04-04T00:00:00", {"temperature": "15.35", "temperature_Source_Code": "412"}),
    ("2026-04-04T01:00:00", {"temperature": "15.95", "temperature_Source_Code": "412"}),
]


def test_a_row_at_hour_24_does_not_fail_the_request_and_is_not_taken_for_the_next_midnight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The row is left out: the real readings of 23:00 and 00:00 are the ones in the answer, not the 0.7 beside them."""
    df = _read(monkeypatch, _TOKYO).df
    values = dict(zip(df.get_column("timestamp").to_list(), df.get_column("value").to_list(), strict=True))
    assert values == {
        dt.datetime(2026, 4, 3, 22, tzinfo=dt.UTC): pytest.approx(14.55),
        dt.datetime(2026, 4, 3, 23, tzinfo=dt.UTC): pytest.approx(14.75),
        dt.datetime(2026, 4, 4, 0, tzinfo=dt.UTC): pytest.approx(15.35),
        dt.datetime(2026, 4, 4, 1, tzinfo=dt.UTC): pytest.approx(15.95),
    }


def test_a_row_at_hour_24_is_told_once_with_its_station_and_its_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer has one warning that counts the rows and names the station and the dates as the file wrote them."""
    _read(monkeypatch, _TOKYO)
    (warning,) = [w for w in recorded_warnings() if w["code"] == UNREADABLE_TIMESTAMP]
    assert warning["stations"] == ["JAI0000RJTD"]
    assert "1 row" in warning["message"]
    assert "2026-04-03T24:00:00" in warning["message"]


def test_a_file_without_such_a_row_tells_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """No warning where every date is a time of day."""
    _read(monkeypatch, [row for row in _TOKYO if "T24" not in row[0]])
    assert [w for w in recorded_warnings() if w["code"] == UNREADABLE_TIMESTAMP] == []


def test_text_that_is_no_date_is_left_out_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not only `24`: a date that cannot be read at all is left out and counted, and the rest is read."""
    rows = [*_TOKYO, ("not-a-date", {"temperature": "1.0"}), ("2026-04-03T25:00:00", {"temperature": "2.0"})]
    df = _read(monkeypatch, rows).df
    assert df.height == 4
    (warning,) = [w for w in recorded_warnings() if w["code"] == UNREADABLE_TIMESTAMP]
    assert "3 rows" in warning["message"]
