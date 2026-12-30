# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""An answer and what its `next` asks for are, together, the uncut answer (GH-4780).

A warning `answer-truncated` or `timeout-partial` carries `next`, the arguments to ask with for what was left out,
where one request gives exactly that. The heart of it is followed here: the cut answer of a tool, then `next`, again
and again down to the answer without one, joined and compared row by row with the answer the REST API gives, which is
never cut.

Offline: a stub of the DWD observations, whose stations have daily and hourly data over spans of their own, so that a
shorter window is not served by the same stations as a longer one.
"""

from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.model import partial_answer
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as observation_api
from wetterdienst.provider.dwd.observation.api import DwdObservationValues
from wetterdienst.ui import budget, restapi
from wetterdienst.ui.mcp import _mark_tool_requests
from wetterdienst.util import cancellation

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = dt.UTC
START = dt.datetime(2020, 1, 1, tzinfo=UTC)
#: the days, counted from `START`, each station has data for: the second ends early and the third begins there
DAYS = {"00001": (0, 60), "00002": (0, 20), "00003": (20, 60), "00004": (0, 60)}
PARAMETERS = "daily/climate_summary/temperature_air_mean_2m,hourly/temperature_air/temperature_air_2m"
WINDOW = "2020-01-01/2020-03-31"
KEY = ("station_id", "resolution", "dataset", "parameter", "timestamp")
#: what a request selects its stations by, all of which `stations` of a `next` takes the place of
SELECTORS = ("stations", "name", "rank", "latitude", "longitude", "distance", "left", "bottom", "right", "top", "all")


class Stub:
    """A DWD observation of four stations, whose reads can be made to take time."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """Stand the provider in for the DWD observations, with a cache directory of its own."""
        #: seconds of the clock of the deadline each station takes, and the clock
        self.step = 0.0
        self.seconds = 0.0
        #: hours of a day each hourly reading is given at
        self.hours = range(0, 24, 6)
        self.paced: set[str] = set()
        #: the day the data of the stations begins
        self.start = START
        #: what the station list says other than the rule, by station id and resolution
        self.listed: dict[tuple[str, str], dict[str, Any]] = {}
        stub = self

        class Values(DwdObservationValues):
            def _collect_station_parameter_or_dataset(
                self,
                station_id: str,
                parameter_or_dataset: Any,  # noqa: ANN401
            ) -> pl.DataFrame:
                if station_id not in stub.paced:
                    stub.paced.add(station_id)
                    stub.seconds += stub.step
                hourly = parameter_or_dataset.resolution.name == "hourly"
                first, last = DAYS[station_id]
                stamps = [
                    stub.start + dt.timedelta(days=day, hours=hour)
                    for day in range(first, last)
                    for hour in (stub.hours if hourly else (0,))
                ]
                return pl.DataFrame(
                    {
                        "timestamp": stamps,
                        "parameter": ["tt_tu" if hourly else "tmk"] * len(stamps),
                        "value": [(int(station_id) + index) % 9 / 10 for index in range(len(stamps))],
                    },
                    schema_overrides={"timestamp": pl.Datetime("us", "UTC")},
                )

        ids = list(DAYS)
        datasets = [("daily", "climate_summary"), ("hourly", "temperature_air")]
        stations = pl.DataFrame(
            [
                {
                    "resolution": resolution,
                    "dataset": dataset,
                    "station_id": station_id,
                    "start_timestamp": START - dt.timedelta(days=1),
                    "end_timestamp": START + dt.timedelta(days=400),
                    "latitude": 50.0 + index / 10,
                    "longitude": 8.0 + index / 10,
                    "elevation": 100.0,
                    "name": f"Station {station_id}",
                    "region": "x",
                    "wmo_id": None,
                }
                for resolution, dataset in datasets
                for index, station_id in enumerate(ids)
            ],
            schema_overrides={"wmo_id": pl.String},
        )

        def catalogue(_request: DwdObservationRequest) -> pl.LazyFrame:
            rows = [
                {**row, **stub.listed.get((row["station_id"], row["resolution"]), {})} for row in stations.to_dicts()
            ]
            return pl.DataFrame(rows, schema=stations.schema).lazy()

        monkeypatch.setattr(DwdObservationRequest, "_all", catalogue)
        monkeypatch.setattr(DwdObservationRequest, "_values", Values)
        monkeypatch.setattr(cancellation, "now", lambda: stub.seconds)
        monkeypatch.setenv("WD_CACHE_DIR", str(tmp_path / "cache"))
        monkeypatch.setattr(budget, "ANSWER_BUDGET", 14_000)


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Stub:
    """Give the stub provider."""
    return Stub(monkeypatch, tmp_path)


def _params(**selection: object) -> dict[str, object]:
    return {"provider": "dwd", "network": "observation", "parameters": PARAMETERS, "format": "json", **selection}


def _tool() -> TestClient:
    return TestClient(_mark_tool_requests(restapi.app), raise_server_exceptions=False)


def _get(client: TestClient, params: dict[str, object]) -> dict[str, Any]:
    response = client.get("/api/v1/values", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _rows(answer: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(*(row[key] for key in KEY), row["value"], row["quality_flags"]) for row in answer["values"]]


def _nexts(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [warning["next"] for warning in answer["metadata"]["warnings"] if "next" in warning]


def _apply(params: dict[str, object], following: dict[str, Any]) -> dict[str, object]:
    """Give the request a `next` asks for: the same one, with its arguments replaced."""
    assert set(following) <= {"timestamp", "stations"}
    kept = {k: v for k, v in params.items() if not ("stations" in following and k in SELECTORS)}
    if "timestamp" in following:
        kept["timestamp"] = following["timestamp"]
    if "stations" in following:
        kept["stations"] = ",".join(following["stations"])
    return kept


def _followed(params: dict[str, object]) -> list[dict[str, Any]]:
    """Ask for `params` as a tool and follow every `next` down to the answers without one."""
    client = _tool()
    answers, asks = [], [params]
    while asks:
        ask = asks.pop()
        answer = _get(client, ask)
        answers.append(answer)
        asks += [_apply(ask, following) for following in _nexts(answer)]
        assert len(answers) < 200, "the chain does not end"
    return answers


def _assert_joined_is_uncut(params: dict[str, object], answers: list[dict[str, Any]]) -> None:
    uncut = _get(TestClient(restapi.app, raise_server_exceptions=False), params)
    assert uncut["metadata"]["warnings"] == []
    joined = [row for answer in answers for row in _rows(answer)]
    assert len(joined) == len({row[: len(KEY)] for row in joined}), "a row twice"
    assert sorted(joined, key=str) == sorted(_rows(uncut), key=str)
    # the last answer is whole: no warning says that it was cut
    assert not [w for w in answers[-1]["metadata"]["warnings"] if w["code"] == "answer-truncated"]


def _assert_joined_wide_is_uncut(params: dict[str, object], answers: list[dict[str, Any]]) -> None:
    """Compare wide rows, a row for each timestamp of a station and dataset.

    An answer has the columns of the datasets it holds rows of, so a column that is null is left out of the compare.
    """

    def filled(answer: dict[str, Any]) -> list[dict[str, Any]]:
        return [{k: v for k, v in row.items() if v is not None} for row in answer["values"]]

    uncut = _get(TestClient(restapi.app, raise_server_exceptions=False), params)
    joined = [row for answer in answers for row in filled(answer)]
    assert len(joined) == len({(row["station_id"], row["resolution"], row["timestamp"]) for row in joined}), "twice"
    assert sorted(joined, key=str) == sorted(filled(uncut), key=str)


@pytest.mark.parametrize(
    "selection",
    [
        pytest.param({"stations": "00001,00002,00003", "timestamp": WINDOW}, id="stations-cut-from-the-front"),
        pytest.param({"latitude": 50.0, "longitude": 8.0, "rank": 2, "timestamp": WINDOW}, id="rank"),
        pytest.param({"latitude": 50.0, "longitude": 8.0, "distance": 30, "timestamp": WINDOW}, id="distance"),
        pytest.param({"all": "true", "timestamp": WINDOW}, id="all"),
        pytest.param({"name": "Station 00002", "timestamp": WINDOW}, id="name"),
        pytest.param({"stations": "00001,00003", "timestamp": WINDOW, "shape": "wide"}, id="wide"),
    ],
)
def test_the_answer_and_what_next_asks_for_are_the_uncut_answer(stub: Stub, selection: dict[str, object]) -> None:
    """Every row of the uncut answer is in exactly one of the answers of the chain, over more than two steps."""
    stub.hours = range(0, 24, 2)
    params = _params(**selection)
    answers = _followed(params)
    if selection.get("shape") == "wide":
        _assert_joined_wide_is_uncut(params, answers)
    else:
        _assert_joined_is_uncut(params, answers)
    assert len(answers) > 2


@pytest.mark.usefixtures("stub")
def test_a_rank_names_its_stations_as_a_shorter_window_would_pick_others() -> None:
    """The stations of a `rank` are those with values in the window, so the next window names them, in prose too.

    The second station ends after 20 days: `rank=2` over the rest of the window would take the third in its place,
    whose rows are no part of the uncut answer.
    """
    params = _params(latitude=50.0, longitude=8.0, rank=2, timestamp=WINDOW)
    first = _get(_tool(), params)
    (warning,) = first["metadata"]["warnings"]
    assert warning["next"]["stations"] == ["00001", "00002"]
    assert "and `stations=00001,00002` in place of `rank` with `latitude` and `longitude`" in warning["message"]
    assert f"`timestamp={warning['next']['timestamp']}`" in warning["message"]

    # asked by the window alone the third station comes in
    later = _get(_tool(), {**params, "timestamp": "2020-02-01/2020-03-31"})
    assert "00003" in {row["station_id"] for row in later["values"]}


@pytest.mark.usefixtures("stub")
@pytest.mark.parametrize(
    ("selection", "named"),
    [
        pytest.param({"stations": "00001,00002,00003"}, False, id="stations"),
        pytest.param({"latitude": 50.0, "longitude": 8.0, "rank": 2}, True, id="rank"),
    ],
)
def test_a_cut_without_a_window_has_no_next(selection: dict[str, object], *, named: bool) -> None:
    """The end nearest to now is kept and the whole record was read, which a window for the rest need not read."""
    (warning,) = _get(_tool(), _params(**selection))["metadata"]["warnings"]

    assert "next" not in warning
    assert "For the earlier part, ask again with `timestamp=" in warning["message"]
    assert ("and `stations=" in warning["message"]) is named


def test_a_search_by_place_keeps_its_selection(stub: Stub) -> None:
    """A distance picks the same stations for any window: `next` is the window, and the datasets it held stay.

    The second station's hourly position lies outside the distance: naming it by `stations` would bring those rows in.
    """
    stub.hours = range(0, 24, 2)
    stub.listed[("00002", "hourly")] = {"latitude": 51.5}
    params = _params(latitude=50.0, longitude=8.0, distance=30, timestamp=WINDOW)

    answers = _followed(params)

    assert set(_nexts(answers[0])[0]) == {"timestamp"}
    assert "stations=" not in answers[0]["metadata"]["warnings"][0]["message"]
    _assert_joined_is_uncut(params, answers)


@pytest.mark.parametrize(
    ("selection", "listed"),
    [
        pytest.param(
            {"name": "Station 00002"},
            {("00002", "daily"): {"end_timestamp": START - dt.timedelta(days=5)}},
            id="name-whose-list-end-leaves-a-dataset-out",
        ),
        pytest.param(
            {"all": "true"},
            {
                (station_id, resolution): {"end_timestamp": START - dt.timedelta(days=366)}
                for station_id in ("00001", "00004")
                for resolution in ("daily", "hourly")
            },
            id="a-list-end-that-lags-the-data",
        ),
    ],
)
def test_stations_that_the_next_window_would_read_otherwise_have_no_next(
    stub: Stub, selection: dict[str, object], listed: dict[tuple[str, str], dict[str, Any]]
) -> None:
    """The list's end rules stations out by the start of a window, and `stations` brings every dataset of a station."""
    stub.hours = range(0, 24, 2)
    stub.listed.update(listed)

    answer = _get(_tool(), _params(**selection, timestamp=WINDOW))

    assert "answer-truncated" in [w["code"] for w in answer["metadata"]["warnings"]]
    assert _nexts(answer) == []


@pytest.mark.parametrize("check", ["step", "stuck", "relations"])
def test_a_hard_check_of_a_series_gives_no_next(stub: Stub, monkeypatch: pytest.MonkeyPatch, check: str) -> None:
    """It judges a reading by those around it, which the window for the rest may not read."""
    stub.hours = range(0, 24, 2)
    monkeypatch.setenv(f"WD_TS_PLAUSIBILITY__{check.upper()}", "hard")

    answer = _get(_tool(), _params(stations="00001,00004", timestamp=WINDOW))

    assert "answer-truncated" in [w["code"] for w in answer["metadata"]["warnings"]]
    assert _nexts(answer) == []


@pytest.mark.usefixtures("stub")
def test_named_stations_are_not_repeated_in_next() -> None:
    """A request by `stations` already names them: `next` is the window, and the prose says no more than before."""
    (warning,) = _get(_tool(), _params(stations="00001,00002", timestamp=WINDOW))["metadata"]["warnings"]

    assert set(warning["next"]) == {"timestamp"}
    assert "stations=" not in warning["message"]


def test_the_compact_text_says_next_in_a_line_of_its_own(stub: Stub) -> None:
    """The header has `# next:` after the warnings, with the arguments as they are given."""
    stub.hours = range(24)
    params = {**_params(latitude=50.0, longitude=8.0, rank=2, timestamp=WINDOW), "format": "compact"}

    text = _tool().get("/api/v1/values", params=params).text

    (line,) = re.findall(r"^# next: (.*)$", text, flags=re.MULTILINE)
    following = dict(part.split("=", 1) for part in line.split("; "))
    assert following["stations"] == "00001,00002"
    assert following["timestamp"].endswith("/2020-03-31")
    assert text.index("# warning answer-truncated") < text.index("# next: ")


@pytest.mark.usefixtures("stub")
def test_a_whole_answer_has_no_next() -> None:
    """An answer within the budget is not cut and has neither."""
    params = _params(stations="00001", timestamp="2020-01-01")

    assert _get(_tool(), params)["metadata"]["warnings"] == []
    assert "# next" not in _tool().get("/api/v1/values", params={**params, "format": "compact"}).text


@pytest.mark.parametrize(
    "more",
    [
        pytest.param({"sort": "-value"}, id="sort"),
        pytest.param({"filter": "value>=0"}, id="filter"),
        pytest.param({"max_rows": 500}, id="max_rows"),
    ],
)
def test_chosen_rows_have_no_next(stub: Stub, more: dict[str, object]) -> None:
    """Rows chosen by the request are cut in their own order, which no argument continues."""
    stub.hours = range(24)
    answer = _get(_tool(), _params(stations="00001,00002", timestamp=WINDOW, **more))

    assert "answer-truncated" in [w["code"] for w in answer["metadata"]["warnings"]]
    assert _nexts(answer) == []


@pytest.mark.usefixtures("stub")
def test_a_forecast_has_no_next(monkeypatch: pytest.MonkeyPatch) -> None:
    """A new run may land between the two requests; the prose still names the window."""
    monkeypatch.setattr(DwdObservationRequest.metadata, "kind", "forecast")

    answer = _get(_tool(), _params(stations="00001,00002", timestamp=WINDOW))

    (warning,) = [w for w in answer["metadata"]["warnings"] if w["code"] == "answer-truncated"]
    assert "next" not in warning
    assert "`timestamp=" in warning["message"]


@pytest.mark.usefixtures("stub")
def test_a_timestamp_cut_through_has_no_next(monkeypatch: pytest.MonkeyPatch) -> None:
    """One timestamp alone over the budget is cut inside, and the rest of it is no window."""
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 2_000)

    answer = _get(_tool(), _params(all="true", timestamp=WINDOW))

    (warning,) = answer["metadata"]["warnings"]
    assert "one timestamp" in warning["message"]
    assert "next" not in warning


@pytest.mark.usefixtures("stub")
def test_more_stations_than_a_request_may_name_have_no_next(monkeypatch: pytest.MonkeyPatch) -> None:
    """`stations` of a `next` is a request the server takes; where the stations do not fit one, there is none."""
    monkeypatch.setenv("WD_RESTAPI_MAX_STATIONS", "1")

    # a limit of one station, which a rank of one keeps to
    answer = _get(_tool(), _params(latitude=50.0, longitude=8.0, rank=1, timestamp=WINDOW))
    assert _nexts(answer)[0]["stations"] == ["00001"]

    monkeypatch.setattr(budget, "MAX_NAMED", 1)
    monkeypatch.delenv("WD_RESTAPI_MAX_STATIONS")
    answer = _get(_tool(), _params(latitude=50.0, longitude=8.0, rank=2, timestamp=WINDOW))
    assert _nexts(answer) == []
    assert "A shorter window may select other stations" in answer["metadata"]["warnings"][0]["message"]


@pytest.mark.usefixtures("stub")
def test_a_server_that_holds_stations_to_a_share_of_the_window_gives_no_next(monkeypatch: pytest.MonkeyPatch) -> None:
    """`min_coverage` judges a station by the window, so a shorter one may leave out other stations."""
    monkeypatch.setenv("WD_TS_MIN_COVERAGE", "0.01")

    answer = _get(_tool(), _params(stations="00001,00002", timestamp=WINDOW))

    assert [w["code"] for w in answer["metadata"]["warnings"]].count("answer-truncated") == 1
    assert _nexts(answer) == []


@pytest.mark.parametrize("end", ["9999-12-31T22:00:00Z", "9999-12-31T23:59:59Z", "9999-12-31T23:59:59"])
def test_a_window_to_the_last_hour_of_all_is_cut_and_continued(stub: Stub, end: str) -> None:
    """The request holds its end within the bounds it reads, which the question for the releases leaves alone."""
    stub.hours = range(0, 24, 2)
    params = _params(stations="00001,00004", timestamp=f"2020-01-01/{end}")

    answers = _followed(params)

    assert _nexts(answers[0])
    _assert_joined_is_uncut(params, answers)


def _set_clock(monkeypatch: pytest.MonkeyPatch, now: dt.datetime) -> None:
    """Have the DWD observations infer the releases of a window as on `now`."""

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> dt.datetime:
            return now.astimezone(tz)

    monkeypatch.setattr(observation_api, "dt", SimpleNamespace(datetime=Clock, timedelta=dt.timedelta, UTC=dt.UTC))


@pytest.mark.parametrize(
    ("first_day", "continued"),
    [
        pytest.param(dt.datetime(2020, 12, 31, 12, tzinfo=UTC), False, id="turn-of-the-year"),
        pytest.param(dt.datetime(2020, 6, 1, tzinfo=UTC), True, id="a-day-in-june"),
    ],
)
def test_a_rest_that_begins_as_a_release_ends_has_no_next(
    stub: Stub, monkeypatch: pytest.MonkeyPatch, first_day: dt.datetime, *, continued: bool
) -> None:
    """In the first days of January the rows of the last hour of the year are in `historical`, by their stamps.

    A request from such a stamp on reads `recent` alone: it is 1 January in the provider's timezone.
    """
    _set_clock(monkeypatch, dt.datetime(2021, 1, 3, 12, tzinfo=UTC))
    stub.start = first_day
    stub.hours = range(24)
    params = _params(stations="00001,00004", timestamp=f"{first_day:%Y-%m-%d}/2021-01-31")

    (warning,) = [w for w in _get(_tool(), params)["metadata"]["warnings"] if w["code"] == "answer-truncated"]

    assert "`timestamp=" in warning["message"]
    assert ("next" in warning) is continued
    if continued:
        assert warning["next"]["timestamp"].startswith("2020-06-")
    else:
        assert re.search(r"`timestamp=2020-12-31T2|`timestamp=2021-01-01T", warning["message"])


# --- a request that ran out of time ---------------------------------------------------------------------------------


def _slow(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """Have two stations fit in the time of a request: 30 of 54 seconds each."""
    stub.step = 30
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "60")


def test_next_of_a_timeout_and_of_the_cut_are_together_the_uncut_answer(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tool answer may be both: the cut names the stations read, the timeout those not read, over the whole window."""
    params = _params(latitude=50.0, longitude=8.0, distance=100, timestamp=WINDOW)
    stub.hours = range(0, 24, 2)
    _slow(stub, monkeypatch)
    client = _tool()
    answers, asks = [], [params]
    while asks:
        ask = asks.pop()
        stub.paced.clear()
        answer = _get(client, ask)
        answers.append(answer)
        asks += [_apply(ask, following) for following in _nexts(answer)]
    first = {w["code"]: w for w in answers[0]["metadata"]["warnings"]}
    assert first["answer-truncated"]["next"]["stations"] == ["00001", "00002"]
    assert first["timeout-partial"]["next"] == {"stations": ["00003", "00004"]}
    monkeypatch.setenv("WD_RESTAPI_TIMEOUT", "0")
    _assert_joined_is_uncut(params, answers)


@pytest.mark.parametrize(
    "selection",
    [
        pytest.param({"latitude": 50.0, "longitude": 8.0, "rank": 3}, id="rank"),
        pytest.param({"all": "true", "sort": "-value", "first": 1, "by": "month"}, id="chosen-across-stations"),
        pytest.param({"all": "true", "max_rows": 100}, id="max_rows"),
    ],
)
def test_a_timeout_that_no_stations_complete_has_no_next(
    stub: Stub, monkeypatch: pytest.MonkeyPatch, selection: dict[str, object]
) -> None:
    """Where the two answers would not be the whole one, the warning keeps to its `stations`."""
    _slow(stub, monkeypatch)

    response = TestClient(restapi.app).get("/api/v1/values", params=_params(timestamp=WINDOW, **selection))

    (warning,) = [w for w in response.json()["metadata"]["warnings"] if w["code"] == "timeout-partial"]
    assert warning["stations"]
    assert "next" not in warning


def test_a_cut_without_a_next_takes_that_of_the_timeout(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The stations not read complete only what was read, of which this cut left out what nothing asks for."""
    stub.hours = range(24)
    _slow(stub, monkeypatch)

    answer = _get(_tool(), _params(all="true", timestamp=WINDOW, filter="value>=0"))

    codes = [w["code"] for w in answer["metadata"]["warnings"]]
    assert {"timeout-partial", "answer-truncated"} <= set(codes)
    assert _nexts(answer) == []


def test_a_timeout_of_a_search_whose_stations_hold_one_dataset_has_no_next(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`stations` would read the hourly data of a station too, whose hourly position the distance left out."""
    stub.listed[("00003", "hourly")] = {"latitude": 51.5}
    _slow(stub, monkeypatch)
    params = _params(latitude=50.0, longitude=8.0, distance=50, timestamp=WINDOW)

    answer = _get(TestClient(restapi.app), params)

    (warning,) = [w for w in answer["metadata"]["warnings"] if w["code"] == "timeout-partial"]
    assert "00003" in warning["stations"]
    assert "next" not in warning


@pytest.mark.parametrize("room", [1_000_000, 14_000], ids=["timeout", "timeout-and-cut"])
def test_an_id_that_holds_a_station_for_one_dataset_has_no_next(
    stub: Stub, monkeypatch: pytest.MonkeyPatch, room: int
) -> None:
    """A WMO id can name a station by the rows of one dataset (`dwd/derived`), which `stations` would widen."""
    stub.hours = range(24)
    monkeypatch.setattr(budget, "ANSWER_BUDGET", room)
    for station_id in DAYS:
        stub.listed[(station_id, "daily")] = {"wmo_id": f"1{station_id[1:]}"}
    _slow(stub, monkeypatch)
    params = _params(wmo_id="10001,10002,10003,10004", timestamp=WINDOW)

    answer = _get(_tool(), params)

    codes = [w["code"] for w in answer["metadata"]["warnings"]]
    assert "timeout-partial" in codes
    assert ("answer-truncated" in codes) == (room == 14_000)
    assert _nexts(answer) == []


def test_all_stations_give_next_where_one_lacks_a_dataset(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """`all` holds every dataset the list has of a station, so naming it by `stations` widens nothing."""
    stub.listed[("00003", "hourly")] = {"dataset": "precipitation"}
    _slow(stub, monkeypatch)

    answer = _get(TestClient(restapi.app), _params(all="true", timestamp=WINDOW))

    assert _nexts(answer) == [{"stations": ["00003", "00004"]}]


def test_a_block_left_out_of_a_whole_answer_keeps_the_next_of_the_timeout(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No row is cut, so the stations not read are all that is missing."""
    monkeypatch.setattr(budget, "ANSWER_BUDGET", 13_000)
    _slow(stub, monkeypatch)
    params = _params(all="true", timestamp="2020-01-01/2020-01-05", with_metadata="true")

    answer = _get(_tool(), params)

    warnings = {w["code"]: w for w in answer["metadata"]["warnings"]}
    assert "block" in warnings["answer-truncated"]["message"]
    assert warnings["timeout-partial"]["next"] == {"stations": ["00003", "00004"]}


@pytest.mark.parametrize(
    ("selection", "pins"),
    [
        pytest.param({"latitude": 50.0, "longitude": 8.0, "distance": 30}, True, id="distance"),
        pytest.param({"left": 7.0, "bottom": 49.0, "right": 9.0, "top": 51.0}, True, id="box"),
        pytest.param({"all": "true"}, False, id="all"),
    ],
)
def test_a_network_that_searches_by_window_names_the_stations_of_a_search_by_place(
    stub: Stub, monkeypatch: pytest.MonkeyPatch, selection: dict[str, object], *, pins: bool
) -> None:
    """Met Norway's Frost leaves closed stations out of a distance or a box, so a shorter window may pick others."""
    stub.hours = range(0, 24, 2)
    monkeypatch.setattr(DwdObservationRequest, "_stations_to_search", lambda _self, df: df)
    params = _params(**selection, timestamp=WINDOW)

    answers = _followed(params)

    assert ("stations" in _nexts(answers[0])[0]) is pins
    assert ("may select other stations" in answers[0]["metadata"]["warnings"][0]["message"]) is pins
    _assert_joined_is_uncut(params, answers)


def test_a_timeout_with_more_stations_left_than_a_request_may_name_has_no_next(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `next` that named the first of them would lose the others."""
    _slow(stub, monkeypatch)
    monkeypatch.setattr(partial_answer, "MAX_NAMED", 1)

    response = TestClient(restapi.app).get("/api/v1/values", params=_params(timestamp=WINDOW, all="true"))

    (warning,) = [w for w in response.json()["metadata"]["warnings"] if w["code"] == "timeout-partial"]
    assert warning["stations"] == ["00003"]
    assert "next" not in warning


def test_statistics_of_each_station_that_run_out_of_time_give_next(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """Groups of a station are that station's alone, so those of the stations left complete the answer."""
    params = {**_params(all="true", timestamp=WINDOW), "by": "month", "aggregate": "mean"}
    params.pop("format")
    client = TestClient(restapi.app, raise_server_exceptions=False)
    uncut = client.get("/api/v1/statistics", params=params).json()
    _slow(stub, monkeypatch)
    stub.paced.clear()

    first = client.get("/api/v1/statistics", params=params).json()
    (following,) = _nexts(first)
    stub.paced.clear()
    second = client.get("/api/v1/statistics", params=_apply(params, following)).json()

    assert _nexts(second) == []
    assert sorted([*first["series"], *second["series"]], key=str) == sorted(uncut["series"], key=str)
