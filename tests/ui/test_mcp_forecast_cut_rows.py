# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A tool's forecast starts at now before `filter`, `sort`, `first` and `max_rows` choose the rows (GH-4767).

The cut of the hours before now (GH-4025) was made on the answer, after the options had chosen: a row the selection
picked and the cut then left out was never replaced, so `max_rows=3` answered no row for a run that began four hours
ago, and `search` and `rows-capped` counted rows the answer does not have. Now each station's rows are cut before the
options see them.

Offline: the readers of MOSMIX are stood in for with a run of hourly rows (`_serve`), so that the real walk, the real
selection and the real budget answer; the clock is pinned by `test_mcp_forecast_start`.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.ui.test_mcp_forecast_start import _HOUR, _pinned_clock, _rest_client, _tool_client  # noqa: F401
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.mosmix.api import DwdMosmixValues

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

#: a run that began four hours before the current hour (14:00 UTC): its first rows are of 10:00 to 13:00
_RUN_START = _HOUR - dt.timedelta(hours=4)
_PARAMETER = "hourly/large/temperature_air_2m"
_QUERY = {"provider": "dwd", "network": "mosmix", "parameters": _PARAMETER, "stations": "10488", "format": "json"}


def _warnings(answer: dict[str, Any]) -> dict[str, str]:
    return {w["code"]: w["message"] for w in answer["metadata"]["warnings"]}


def _stamps(answer: dict[str, Any]) -> list[dt.datetime]:
    return [dt.datetime.fromisoformat(value["timestamp"]) for value in answer["values"]]


def _hours(first: int, count: int) -> list[dt.datetime]:
    """Give `count` hourly stamps from `first` hours after the current hour (a negative one is before it)."""
    return [_HOUR + dt.timedelta(hours=first + i) for i in range(count)]


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    runs: dict[str, tuple[dt.datetime, int]],
    *,
    value: Callable[[int], float] = lambda hour: 280.0 + hour / 10,
    wind_hours: int | None = None,
) -> None:
    """Serve MOSMIX-L from memory: for each station id the first stamp and the number of hourly rows of its run.

    The readings are in kelvin, as MOSMIX writes them, and a function of the hour of the run, so that a test knows which
    rows an option must choose. `wind_hours` gives the wind speed fewer hours than the run, which are all in the past.
    """
    ids = list(runs)
    stations = pl.DataFrame(
        {
            "resolution": ["hourly"] * len(ids),
            "dataset": ["large"] * len(ids),
            "station_id": ids,
            "start_timestamp": [None] * len(ids),
            "end_timestamp": [None] * len(ids),
            "latitude": [51.1 + i for i in range(len(ids))],
            "longitude": [13.7] * len(ids),
            "elevation": [227.0] * len(ids),
            "name": [f"Station {station_id}" for station_id in ids],
            "state": [None] * len(ids),
        },
        schema_overrides={
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
        },
    )
    monkeypatch.setattr(DwdMosmixRequest, "_all", lambda _self: stations.lazy())

    def collect(self: object, station_id: str, parameter_or_dataset: Any) -> pl.DataFrame:  # noqa: ANN401, ARG001
        start, hours = runs[station_id]
        return pl.DataFrame(
            [
                {
                    "parameter": parameter.name_original,
                    "timestamp": start + dt.timedelta(hours=hour),
                    "value": value(hour) if parameter.name == "temperature_air_2m" else 3.0 + hour / 10,
                    "quality_flags": None,
                }
                for parameter in parameter_or_dataset
                if parameter.name in {"temperature_air_2m", "wind_speed"}
                for hour in range(wind_hours if parameter.name == "wind_speed" and wind_hours else hours)
            ],
            schema_overrides={"timestamp": pl.Datetime("us", "UTC")},
            orient="row",
        )

    monkeypatch.setattr(DwdMosmixValues, "_collect_station_parameter_or_dataset", collect)


def _ask(**options: Any) -> dict[str, Any]:  # noqa: ANN401
    response = _tool_client().get("/api/values", params={**_QUERY, **options})
    assert response.status_code == 200, response.text
    return response.json()


def _series(answer: dict[str, Any]) -> dict[str, Any]:
    (series,) = answer["metadata"]["search"]["series"]
    return series


# --- the options choose among the hours that are left --------------------------------------------------------------


def test_max_rows_returns_its_rows_from_now_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """`max_rows=3` was no row and `rows-capped` said 3 of 40: now the first three hours from now, of those left."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    answer = _ask(max_rows=3)

    assert _stamps(answer) == _hours(0, 3)
    warnings = _warnings(answer)
    assert warnings["rows-capped"].startswith("3 of 36 matched rows are returned")
    assert "none is returned" not in warnings["forecast-from-now"]
    assert warnings["forecast-from-now"].startswith("The answer starts at the current hour")
    assert "the 4 earlier timestamps (4 rows)" in warnings["forecast-from-now"]
    totals = answer["metadata"]["search"]["totals"]
    assert (totals["searched"], totals["matched"], totals["returned"]) == (36, 36, 3)
    assert answer["metadata"]["counts"]["rows"] == 3
    # the report starts where the answer does, not at the first hour of the run
    assert dt.datetime.fromisoformat(_series(answer)["first_timestamp"]) == _HOUR


def test_first_of_a_sort_by_time_is_the_next_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    """`sort=timestamp&first=3` was no row for a run of four past hours: the first three hours from now."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    answer = _ask(sort="timestamp", first=3)

    assert _stamps(answer) == _hours(0, 3)
    totals = answer["metadata"]["search"]["totals"]
    assert (totals["searched"], totals["matched"], totals["returned"]) == (36, 3, 3)
    assert "none is returned" not in _warnings(answer)["forecast-from-now"]


def test_a_filter_with_a_cap_keeps_the_rows_it_matched_after_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """`filter=hour=11&max_rows=2`: 11:00 of today is past, so the two rows are the next two days', not one."""
    _serve(monkeypatch, {"10488": (_RUN_START, 100)})

    answer = _ask(filter="hour=11", max_rows=2)

    midday = dt.datetime(2026, 11, 13, 11, tzinfo=dt.UTC)
    assert _stamps(answer) == [midday, midday + dt.timedelta(days=1)]
    warnings = _warnings(answer)
    # the run has 11:00 on the 12th (past), and the 13th to the 16th: four of them are after now
    assert warnings["rows-capped"].startswith("2 of 4 matched rows are returned")
    totals = answer["metadata"]["search"]["totals"]
    assert (totals["matched"], totals["returned"]) == (4, 2)
    assert answer["metadata"]["counts"]["rows"] == 2


def test_a_record_of_the_run_is_not_lost_to_the_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """`sort=-value&first=3` with the highest values in the past hours: the three highest of those left, not none."""
    # falling through the run: the highest values are the first hours, which are before now
    _serve(monkeypatch, {"10488": (_RUN_START, 40)}, value=lambda hour: 290.0 - hour / 10)

    answer = _ask(sort="-value", first=3)

    # the four past hours hold the four highest; of the 36 left, the highest are the first of them
    assert _stamps(answer) == _hours(0, 3)
    assert [round(value["value"], 2) for value in answer["values"]] == [16.45, 16.35, 16.25]
    totals = answer["metadata"]["search"]["totals"]
    assert (totals["searched"], totals["matched"], totals["returned"]) == (36, 3, 3)


def test_the_note_does_not_say_none_is_returned_when_the_options_match_nothing_after_now(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A selection that matches nothing in the hours left is an empty answer of a forecast that did not end."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    answer = _ask(filter="value>100")

    assert answer["values"] == []
    note = _warnings(answer)["forecast-from-now"]
    assert note.startswith("The answer starts at the current hour")
    assert "none is returned" not in note
    assert "rows-capped" not in _warnings(answer)
    assert answer["metadata"]["search"]["totals"]["searched"] == 36
    assert answer["metadata"]["search"]["totals"]["matched"] == 0


def test_a_run_that_is_over_answers_no_row_with_row_options_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every hour of the run is before now: no row, the note of an ended forecast, and no cap that was never reached."""
    _serve(monkeypatch, {"10488": (_HOUR - dt.timedelta(hours=30), 24)})

    answer = _ask(max_rows=3)

    assert answer["values"] == []
    warnings = _warnings(answer)
    assert "The forecast ends before the current hour" in warnings["forecast-from-now"]
    assert "none is returned" in warnings["forecast-from-now"]
    assert "rows-capped" not in warnings
    assert answer["metadata"]["data_updated_at"] is None
    assert answer["metadata"]["counts"] == {"stations": 0, "rows": 0}


# --- what the cut tells ---------------------------------------------------------------------------------------------


def test_the_note_adds_up_what_every_station_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two stations that began at 10:00 and at 12:00: the hours left out are 10 to 13 (4 stamps), 6 rows in all."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40), "10381": (_RUN_START + dt.timedelta(hours=2), 40)})

    answer = _ask(stations="10488,10381", max_rows=100)

    assert len(answer["values"]) == 36 + 38
    note = _warnings(answer)["forecast-from-now"]
    assert "the 4 earlier timestamps (6 rows)" in note
    assert "`timestamp=2026-11-12T10:00:00+00:00/2026-11-12T13:00:00+00:00`" in note


def test_the_wide_shape_counts_the_rows_it_leaves_out_as_the_answer_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wide row holds both parameters: four hours left out are 4 rows, not 8, as without the row options."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})
    parameters = f"{_PARAMETER},hourly/large/wind_speed"

    answer = _ask(parameters=parameters, shape="wide", max_rows=3)

    assert len(answer["values"]) == 3
    note = _warnings(answer)["forecast-from-now"]
    assert "the 4 earlier timestamps (4 rows)" in note
    assert "none is returned" not in note


def test_a_wide_answer_keeps_the_columns_of_a_parameter_with_no_hour_left(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wind speed of the run is all before now: its columns stay, null, as they did when the cut came last."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)}, wind_hours=3)

    answer = _ask(parameters=f"{_PARAMETER},hourly/large/wind_speed", shape="wide", max_rows=3)

    assert len(answer["values"]) == 3
    for row in answer["values"]:
        assert row["temperature_air_2m"] is not None
        assert row["wind_speed"] is None
        assert "wind_speed_quality_flags" in row
    assert "the 4 earlier timestamps (4 rows)" in _warnings(answer)["forecast-from-now"]


def test_the_note_is_the_same_without_a_row_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """No option, the rows are the same as the walk cut them, and the note the one `forecast_from_now` always wrote."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    answer = _ask()

    assert _stamps(answer) == _hours(0, 36)
    assert _warnings(answer)["forecast-from-now"].endswith(
        "ask again with `timestamp=2026-11-12T10:00:00+00:00/2026-11-12T13:00:00+00:00`."
    )


def test_a_day_window_with_a_cap_keeps_the_days_before_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """The floor is the start of today: yesterday's rows are what the caller named, today's hours before now are cut."""
    _serve(monkeypatch, {"10488": (dt.datetime(2026, 11, 11, 22, tzinfo=dt.UTC), 40)})

    answer = _ask(timestamp="2026-11-11/2026-11-12", max_rows=4)

    # 22:00 and 23:00 of yesterday stay; today's 00:00 to 13:00 are before now and go
    assert _stamps(answer) == [
        dt.datetime(2026, 11, 11, 22, tzinfo=dt.UTC),
        dt.datetime(2026, 11, 11, 23, tzinfo=dt.UTC),
        _HOUR,
        _HOUR + dt.timedelta(hours=1),
    ]
    assert "the 14 earlier timestamps (14 rows)" in _warnings(answer)["forecast-from-now"]


def test_a_window_with_a_time_is_served_as_asked_with_its_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `timestamp` with a time is exact: no cut, no note, and the options choose among the hours asked for."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    answer = _ask(timestamp="2026-11-12T10:00/2026-11-12T20:00", max_rows=3)

    assert _stamps(answer) == _hours(-4, 3)
    assert "forecast-from-now" not in _warnings(answer)


def test_the_rest_api_chooses_among_the_whole_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not a tool's request: the options choose among every hour of the run, the past ones included."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    response = _rest_client().get("/api/values", params={**_QUERY, "max_rows": 3})

    answer = response.json()
    assert _stamps(answer) == _hours(-4, 3)
    assert "forecast-from-now" not in _warnings(answer)
    assert answer["metadata"]["search"]["totals"]["searched"] == 40


def test_the_compact_text_of_a_capped_answer_counts_the_rows_left(monkeypatch: pytest.MonkeyPatch) -> None:
    """The text a tool answers by default has the same search and the same note as the JSON."""
    _serve(monkeypatch, {"10488": (_RUN_START, 40)})

    response = _tool_client().get("/api/values", params={**_QUERY, "format": "compact", "max_rows": 3})

    assert response.status_code == 200
    text = response.text
    assert "searched 36; matched 36, returned 3" in text
    assert "# end rows=3" in text
    assert "none is returned" not in text
