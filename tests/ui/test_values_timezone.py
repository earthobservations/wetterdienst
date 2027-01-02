# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The calendar of `values` by the clock of a time zone (`timezone`, GH-5426)."""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests.model.statistics_stub import serve_custom
from wetterdienst.exceptions import RequestError
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui import restapi
from wetterdienst.ui.cli import cli

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

ID = "01048"
HOURLY = ("hourly", "precipitation", "precipitation_amount")
BERLIN = "Europe/Berlin"


def utc(month: int, day: int, hour: int = 0, minute: int = 0) -> dt.datetime:
    """Give a stamp of 2024."""
    return dt.datetime(2024, month, day, hour, minute, tzinfo=dt.UTC)


def hours(start: dt.datetime, count: int) -> dict[dt.datetime, float]:
    """Give `count` hourly readings from `start`, each with its number."""
    return {start + dt.timedelta(hours=i): i / 1000 for i in range(count)}


def serve(monkeypatch: pytest.MonkeyPatch, values: dict[dt.datetime, float]) -> None:
    """Serve one station with hourly precipitation."""
    serve_custom(monkeypatch, {ID: values}, resolution=HOURLY[0], dataset=HOURLY[1], parameter=HOURLY[2])


def stamps(result_dict: Iterable[dict]) -> list[str]:
    """Give the month, day and hour of the stamps of an answer."""
    return [row["timestamp"][5:16] for row in result_dict]


def get(**params: str) -> dict:
    """Ask the REST API for values and give the answer."""
    query = {"provider": "dwd", "network": "observation", "parameters": "/".join(HOURLY), "stations": ID, **params}
    response = TestClient(restapi.app).get("/api/v1/values", params=query)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("date", "first", "rows"),
    [
        ("2024-06-15", "06-14T22:00", 24),
        # the clock skips 02:00 to 03:00, and shows it twice in October
        ("2024-03-31", "03-30T23:00", 23),
        ("2024-10-27", "10-26T22:00", 25),
    ],
)
def test_a_day_without_an_offset_is_the_local_day(
    monkeypatch: pytest.MonkeyPatch, date: str, first: str, rows: int
) -> None:
    """A date is the day in the zone, of 23 or 25 hours where the clock changes."""
    serve(monkeypatch, hours(utc(3, 29), 24 * 230))
    answer = get(timestamp=date, timezone=BERLIN)
    assert len(answer["values"]) == rows
    assert stamps(answer["values"])[0] == first
    assert answer["metadata"]["request"]["timezone"] == BERLIN
    assert answer["metadata"]["request"]["start"].startswith(f"2024-{first[:5]}T{first[6:]}")
    assert "search" not in answer["metadata"]


@pytest.mark.parametrize(
    ("zone", "first"),
    [("America/New_York", "06-15T04:00"), ("Asia/Kolkata", "06-14T19:00"), ("UTC", "06-15T00:00")],
)
def test_other_zones(monkeypatch: pytest.MonkeyPatch, zone: str, first: str) -> None:
    """West of UTC, and a half hour off it, where the first whole hour of the local day is half past."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    answer = get(timestamp="2024-06-15", timezone=zone)
    assert (stamps(answer["values"])[0], len(answer["values"])) == (first, 24)


def test_a_bound_with_an_offset_keeps_its_instant(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a bound without an offset is read in the zone."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    answer = get(timestamp="2024-06-15T00:00+00:00/2024-06-15T03:00", timezone=BERLIN)
    # 03:00 without an offset is 01:00 UTC
    assert stamps(answer["values"]) == ["06-15T00:00", "06-15T01:00"]


def test_filter_and_hour_are_local(monkeypatch: pytest.MonkeyPatch) -> None:
    """The calendar parts of `filter` are the zone's; the hour skipped has no row, the one shown twice two."""
    serve(monkeypatch, hours(utc(3, 29), 24 * 230))
    answer = get(timestamp="2024-06-15", timezone=BERLIN, filter="day=15,hour>=12,hour<14")
    assert stamps(answer["values"]) == ["06-15T10:00", "06-15T11:00"]
    assert answer["metadata"]["search"]["totals"]["expected"] == 24
    # the spring day has no hour 2, the autumn day two
    assert get(timestamp="2024-03-31", timezone=BERLIN, filter="hour=2")["values"] == []
    autumn = get(timestamp="2024-10-27", timezone=BERLIN, filter="hour=2")
    assert stamps(autumn["values"]) == ["10-27T00:00", "10-27T01:00"]


def test_first_by_local_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """The groups of `first` are the local days."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    answer = get(timestamp="2024-06-15/2024-06-16", timezone=BERLIN, sort="-value", first="1", by="year,month,day")
    assert stamps(answer["values"]) == ["06-16T21:00", "06-15T21:00"]


def test_the_stamps_stay_utc_in_every_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """No format writes a local stamp; a streamed answer names the zone too."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    query = {"provider": "dwd", "network": "observation", "parameters": "/".join(HOURLY), "stations": ID}
    query |= {"timestamp": "2024-06-15", "timezone": BERLIN}
    client = TestClient(restapi.app)
    for extra in (
        {"format": "csv"},
        {"format": "ndjson"},
        {"format": "compact"},
        {"format": "geojson"},
        {"format": "csv", "sort": "timestamp"},
        {"format": "ndjson", "filter": "hour=0"},
    ):
        response = client.get("/api/v1/values", params=query | extra)
        assert response.status_code == 200, (extra, response.text)
        assert "2024-06-14T22:00" in response.text, extra
        assert "2024-06-15T00:00:00.000000+02:00" not in response.text
    assert f"# timezone: {BERLIN}" in client.get("/api/v1/values", params=query | {"format": "compact"}).text
    # a `timezone` alone is streamed without a search to report
    lines = client.get("/api/v1/values", params=query | {"format": "ndjson"}).text.splitlines()
    assert json.loads(lines[0])["metadata"]["request"]["timezone"] == BERLIN


def test_without_timezone_the_block_has_no_member_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The block of any other answer is as it was."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    assert "timezone" not in get(timestamp="2024-06-15")["metadata"]["request"]


@pytest.mark.parametrize(
    ("parameters", "named", "remedy"),
    [
        ("daily/climate_summary/temperature_air_mean_2m", "is a daily value", "Leave `timezone` out, or ask"),
        ("hourly/precipitation,daily/kl", "(and ", "Make two requests"),
        ("monthly/climate_summary/precipitation_amount", "is a monthly value", "Leave `timezone` out, or ask"),
        ("annual/climate_summary/precipitation_amount", "is an annual value", "Leave `timezone` out, or ask"),
    ],
)
def test_a_daily_or_coarser_parameter_refuses_the_whole_request(
    monkeypatch: pytest.MonkeyPatch, parameters: str, named: str, remedy: str
) -> None:
    """One answer never holds two calendars."""
    serve(monkeypatch, hours(utc(6, 13), 24))
    query = {"provider": "dwd", "network": "observation", "parameters": parameters, "stations": ID}
    query |= {"timestamp": "2024-06-15", "timezone": "America/New_York"}
    response = TestClient(restapi.app).get("/api/v1/values", params=query)
    assert response.status_code == 400, response.text
    assert named in response.text
    assert remedy in response.text


def test_daily_values_take_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """UTC moves nothing."""
    serve_custom(monkeypatch, {ID: {utc(6, 15): 1.0}})
    query = {"provider": "dwd", "network": "observation", "stations": ID, "timestamp": "2024-06-15", "timezone": "UTC"}
    response = TestClient(restapi.app).get("/api/v1/values", params=query | {"parameters": "daily/climate_summary"})
    assert response.status_code == 200, response.text


def test_a_name_that_is_no_zone_is_located(monkeypatch: pytest.MonkeyPatch) -> None:
    """The refusal says at which parameter and which name was meant."""
    serve(monkeypatch, hours(utc(6, 13), 24))
    query = {"provider": "dwd", "network": "observation", "parameters": "/".join(HOURLY), "stations": ID}
    response = TestClient(restapi.app).get("/api/v1/values", params=query | {"timezone": "europe/berlin"})
    assert response.status_code == 422, response.text
    assert "Did you mean Europe/Berlin?" in response.text


def test_min_coverage_is_of_the_local_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The local day is held whole; the UTC day of the same date lacks two hours."""
    serve(monkeypatch, hours(utc(6, 14, 22), 24))
    assert len(get(timestamp="2024-06-15", timezone=BERLIN, min_coverage="1")["values"]) == 24
    assert get(timestamp="2024-06-15", min_coverage="1")["values"] == []


def test_python_reader_and_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reader, `query` and a held result read the calendar alike."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    request = DwdObservationRequest(parameters=[HOURLY], start=utc(6, 14, 22), end=utc(6, 15, 21))
    stations = request.filter_by_station_id(ID)
    expected = [utc(6, 14, 22)]
    assert stations.values().all(filter="hour=0", timezone=BERLIN).df["timestamp"].to_list() == expected
    assert stations.values().all().selected_rows(filter="hour=0", timezone=BERLIN).df["timestamp"].to_list() == expected
    [result] = stations.values().query(filter="hour=0", timezone=BERLIN)
    assert result.df["timestamp"].to_list() == expected
    assert stations.values().all(timezone=BERLIN).df.height == 24
    daily = DwdObservationRequest(parameters=[("daily", "climate_summary")], start=utc(6, 15), end=utc(6, 15))
    for call in (
        lambda: daily.filter_by_station_id(ID).values().all(timezone=BERLIN),
        lambda: daily.filter_by_station_id(ID).values().query(timezone=BERLIN),
    ):
        with pytest.raises(RequestError, match="cannot be moved"):
            call()


def test_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--timezone` reads a bare `--timestamp` in the zone."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    arguments = ["values", "--provider=dwd", "--network=observation", f"--parameters={'/'.join(HOURLY)}"]
    arguments += [f"--stations={ID}", "--timestamp=2024-06-15", f"--timezone={BERLIN}", "--format=json"]
    result = CliRunner().invoke(cli, arguments)
    assert result.exit_code == 0, result.output
    assert stamps(json.loads(result.stdout)["values"])[0] == "06-14T22:00"


def test_the_next_timestamp_of_a_cut_tool_answer_continues_the_local_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The window of the note starts with a stamp with its offset and ends as the caller wrote it, in the zone."""
    from wetterdienst.ui.mcp import _mark_tool_requests  # noqa: PLC0415

    serve(monkeypatch, hours(utc(5, 1), 24 * 100))
    client = TestClient(_mark_tool_requests(restapi.app))
    query = {"provider": "dwd", "network": "observation", "parameters": "/".join(HOURLY), "stations": ID}
    query |= {"timezone": BERLIN, "format": "json"}
    window, seen = "2024-06-01/2024-06-30", []
    for _ in range(10):
        answer = client.get("/api/values", params=query | {"timestamp": window}).json()
        seen += [row["timestamp"] for row in answer["values"]]
        notes = [w["message"] for w in answer["metadata"]["warnings"] if w["code"] == "answer-truncated"]
        if not notes:
            break
        window = re.search(r"`timestamp=([^`]+)`", notes[0]).group(1)  # ty: ignore[possibly-missing-attribute]
    assert len(seen) == len(set(seen)) == 30 * 24
    assert (min(seen)[:16], max(seen)[:16]) == ("2024-05-31T22:00", "2024-06-30T21:00")


def test_a_forecast_of_a_tool_starts_with_the_local_day() -> None:
    """A day asked for in a zone is cut from the start of today there, not in UTC."""
    from wetterdienst.ui import forecast_start  # noqa: PLC0415
    from wetterdienst.ui.core import ValuesRequest  # noqa: PLC0415

    query = {"provider": "dwd", "network": "mosmix", "parameters": "hourly/large", "stations": ID}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(forecast_start, "_now", lambda: utc(6, 15, 23, 30))
        local = ValuesRequest.model_validate(query | {"timestamp": "2024-06-16", "timezone": BERLIN})
        assert forecast_start.lower_bound(local) == utc(6, 15, 22)
        assert forecast_start.lower_bound(local.model_copy(update={"timezone": None})) == utc(6, 15)


def test_the_library_and_a_written_file_name_the_zone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The result keeps the zone, so that a block made without the request has it too."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    request = DwdObservationRequest(parameters=[HOURLY], start=utc(6, 14, 22), end=utc(6, 15, 21))
    stations = request.filter_by_station_id(ID)
    for result in (
        stations.values().all(timezone=BERLIN),
        stations.values().all(filter="hour=0", timezone=BERLIN),
        stations.values().all().selected_rows(filter="hour=0", timezone=BERLIN),
        stations.values().all().selected_rows(timezone=BERLIN),
        next(stations.values().query(timezone=BERLIN)),
    ):
        assert result.to_dict(with_metadata=True)["metadata"]["request"]["timezone"] == BERLIN
        assert f"# timezone: {BERLIN}" in result.to_compact(with_metadata=True)
    assert "timezone" not in stations.values().all().to_dict(with_metadata=True)["metadata"]["request"]
    target = tmp_path / "values.csv"
    arguments = ["values", "--provider=dwd", "--network=observation", f"--parameters={'/'.join(HOURLY)}"]
    arguments += [f"--stations={ID}", "--timestamp=2024-06-15", f"--timezone={BERLIN}", "--with-metadata"]
    result = CliRunner().invoke(cli, [*arguments, f"--target=file://{target}"])
    assert result.exit_code == 0, result.output
    block = json.loads((tmp_path / "values.csv.metadata.json").read_text(encoding="utf-8"))
    assert block["request"]["timezone"] == BERLIN


def test_a_stream_with_progress_takes_a_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    """The walk tells the stations read between the results, which are not results."""
    serve(monkeypatch, hours(utc(6, 13), 24 * 5))
    query = {"provider": "dwd", "network": "observation", "parameters": "/".join(HOURLY), "stations": ID}
    query |= {"timestamp": "2024-06-15", "format": "ndjson", "with_progress": "true"}
    for extra in ({"timezone": BERLIN}, {"timezone": "UTC"}, {"timezone": BERLIN, "filter": "hour=0"}):
        response = TestClient(restapi.app).get("/api/v1/values", params=query | extra)
        assert response.status_code == 200, response.text
        assert '"progress"' in response.text
        assert '"error"' not in response.text
