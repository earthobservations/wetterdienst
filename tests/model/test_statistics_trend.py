# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`trend` of `statistics`: Theil-Sen and Mann-Kendall over the yearly groups (GH-4796).

The reference numbers were made once with scipy 1.18.1, which is no dependency: `slope` and `ci` are those of
`scipy.stats.theilslopes(values, years, 0.95)`, per decade. `p` is that of
`scipy.stats.kendalltau(years, values, method="asymptotic")` with the continuity correction scipy leaves out: its
`z = norm.isf(p / 2)` times `(|S| - 1) / |S|`.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from tests import compact_reader
from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst.model.group_statistics import _over, _whole_edges, parse_statistics
from wetterdienst.model.option_grammar import RowSelectionError
from wetterdienst.model.reference import reference_plan
from wetterdienst.model.row_selection import MAX_TRENDS
from wetterdienst.model.trend import lag1_is_large, trend_of
from wetterdienst.options import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.ui.budget import ANSWER_BUDGET, _cut_statistics
from wetterdienst.ui.cli import cli
from wetterdienst.ui.limits import ProblemError, check_trend_count
from wetterdienst.ui.restapi import app

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

ID = "01048"

RISING = [8.1, 8.4, 7.9, 8.8, 9.0, 8.6, 9.3, 8.9, 9.6, 9.1, 9.9, 9.4, 10.2, 9.8, 10.5]
GAPPY_YEARS = [2001, 2002, 2003, 2004, 2006, 2007, 2008, 2009, 2010, 2011, 2012, 2014]
TIED_COUNTS = [3, 5, 3, 6, 5, 5, 8, 6, 9, 8, 8, 11]
#: Helsel et al. 2020 (USGS TM 4-A3), example 8.3: S = 21, Z = 1.79, p = 0.074 with the continuity correction
USGS = [1.22, 2.20, 4.80, 1.28, 1.97, 1.46, 2.64, 2.34, 4.84, 2.96]


@pytest.mark.parametrize(
    ("years", "values", "slope", "ci95", "p"),
    [
        (range(2001, 2016), RISING, 1.5, [1.25, 1.875], 7.52727e-05),
        (GAPPY_YEARS, TIED_COUNTS, 5.0, [3.333333, 7.142857], 0.00160064),
        (range(2000, 2010), USGS, 1.875, [-0.766667, 4.525], 0.0736383),
    ],
    ids=["rising", "ties and gaps", "usgs example 8.3"],
)
def test_slope_range_and_p_are_those_of_the_references(
    years: Iterable[int], values: list[float], slope: float, ci95: list[float], p: float
) -> None:
    """The slope, its range and p are those saved from scipy, and p that of the USGS example."""
    years = list(years)
    trend = trend_of(years, values)
    assert trend["slope_per_decade"] == slope
    assert trend["ci95"] == ci95
    assert trend["p_value"] == pytest.approx(p, rel=1e-5)
    assert trend["n"] == len(values)
    assert trend["missing_years"] == years[-1] - years[0] + 1 - len(values)


@pytest.mark.parametrize(
    ("years", "made"),
    [
        (range(2001, 2010), False),  # 9 years
        (range(2001, 2011), True),  # 10
        # 12 of 15 years are 80 %, which 0.8 * 15 in floats is not
        ([*range(2001, 2012), 2015], True),
        # 79 and 80 of 100 years
        ([*range(1901, 1979), 2000], False),
        ([*range(1901, 1980), 2000], True),
    ],
)
def test_trend_needs_ten_years_and_eighty_percent_of_them(years: Any, *, made: bool) -> None:  # noqa: ANN401
    """Without either the slope, the range, p and lag1 are null, and the years are still said."""
    years = list(years)
    trend = trend_of(years, [float(n % 7) + n for n in range(len(years))])
    for key in ("slope_per_decade", "ci95", "p_value"):
        assert (trend[key] is not None) is made, key
    assert trend["n"] == len(years)
    assert (trend["first_year"], trend["last_year"]) == (years[0], years[-1])


def test_trend_of_no_years() -> None:
    """A series without one complete year has no years to say."""
    assert trend_of([], []) == {
        "slope_per_decade": None,
        "ci95": None,
        "p_value": None,
        "n": 0,
        "first_year": None,
        "last_year": None,
        "missing_years": 0,
        "lag1": None,
    }


def test_trend_of_values_that_are_all_the_same() -> None:
    """No variance: a slope of 0, p of 1 and nothing left to correlate."""
    trend = trend_of(list(range(2001, 2013)), [3.0] * 12)
    assert (trend["slope_per_decade"], trend["ci95"], trend["p_value"], trend["lag1"]) == (0.0, [0.0, 0.0], 1.0, None)
    assert math.copysign(1, trend["slope_per_decade"]) == 1


def test_lag1_is_of_years_that_follow_one_another() -> None:
    """A line leaves nothing; blocks of years leave a large correlation."""
    assert trend_of(list(range(2001, 2013)), [2.0 * n for n in range(12)])["lag1"] is None
    blocks = [float(v) for v in ([0] * 5 + [1] * 5 + [0] * 5 + [1] * 5)]
    together = trend_of(list(range(2001, 2021)), blocks)["lag1"]
    assert lag1_is_large(together, 20)
    assert not lag1_is_large(None, 20)
    assert not lag1_is_large(-0.9, 20)


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    value: Callable[[dt.date], float | None],
    first: int = 2001,
    last: int = 2015,
) -> None:
    """Serve one station with a daily reading for each day `value` gives one."""
    day, series = dt.date(first, 1, 1), {}
    while day <= dt.date(last, 12, 31):
        if (v := value(day)) is not None:
            series[at(day.year, day.month, day.day)] = v
        day += dt.timedelta(days=1)
    serve_custom(monkeypatch, {ID: series})


def _run(aggregate: str = "mean", *, options: Options | None = None, **kwargs: Any) -> Any:  # noqa: ANN401
    kwargs.setdefault("by", "year")
    kwargs.setdefault("trend", True)
    request = DwdObservationRequest(parameters=DAILY, options=options).filter_by_station_id(ID)
    return request.values().statistics(aggregate, **kwargs)


def _codes(result: Any) -> set[str]:  # noqa: ANN401
    return {w["code"] for w in result.warnings if w["code"].startswith("trend-")}


def _rising(day: dt.date) -> float:
    return RISING[day.year - 2001]


def test_trend_is_made_of_the_yearly_means(monkeypatch: pytest.MonkeyPatch) -> None:
    """The trend is of the groups `over_groups` is made of."""
    _serve(monkeypatch, _rising)
    result = _run()
    [series] = result.to_dict()["series"]
    [trend] = series["trends"]
    assert trend == {
        "aggregate": "mean",
        "unit": "degree_celsius",
        "unit_symbol": "°C",
        **trend_of(list(range(2001, 2016)), RISING),
    }
    assert series["over_groups"]["mean"]["usable"] == trend["n"] == 15
    assert _codes(result) == {"trend-not-homogenised"}


def test_no_trend_without_the_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without `trend` nothing is added and nothing is warned."""
    _serve(monkeypatch, _rising)
    result = _run(trend=False)
    assert "trends" not in result.to_dict()["series"][0]
    assert _codes(result) == set()


def test_years_that_are_not_complete_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """A year with a gap is no year of the trend, and the others keep their places."""
    _serve(monkeypatch, lambda d: None if d == dt.date(2005, 3, 1) else _rising(d))
    result = _run()
    [trend] = result.series[0].trends
    years = [y for y in range(2001, 2016) if y != 2005]
    assert (trend["n"], trend["missing_years"]) == (14, 1)
    assert trend["slope_per_decade"] == trend_of(years, [RISING[y - 2001] for y in years])["slope_per_decade"]


def test_trend_in_fahrenheit_is_of_the_difference(monkeypatch: pytest.MonkeyPatch) -> None:
    """A slope in °F is 1.8 times that in °C, without the 32 of the scale."""
    _serve(monkeypatch, _rising)
    [trend] = _run(options=Options(unit_targets={"temperature": "degree_fahrenheit"})).series[0].trends
    assert trend["unit_symbol"] == "°F"
    assert trend["slope_per_decade"] == pytest.approx(1.5 * 1.8)
    assert trend["ci95"] == pytest.approx([1.25 * 1.8, 1.875 * 1.8])


def test_trend_of_winters(monkeypatch: pytest.MonkeyPatch) -> None:
    """`year_start` and `filter` make a winter, named by the year it ends in; the cut winters are no years."""
    _serve(monkeypatch, lambda d: float(d.year - 2000 + (d.month == 12)), first=2000)
    [trend] = _run(filter="month=12|1|2", year_start=12).series[0].trends
    # the winters 2001 to 2015: that of 2000 has no December, that of 2016 has nothing else
    assert (trend["first_year"], trend["last_year"], trend["n"]) == (2001, 2015, 15)
    assert trend["slope_per_decade"] == 10.0


def test_one_trend_for_each_calendar_month(monkeypatch: pytest.MonkeyPatch) -> None:
    """With `month` in `by` each month has its own trend, and a count has no unit."""
    _serve(monkeypatch, lambda d: d.month * (d.year - 2000) / 10)
    trends = _run("mean,count,earliest", by="year,month").series[0].trends
    assert [(t["aggregate"], t["month"]) for t in trends] == [(a, m) for a in ("mean", "count") for m in range(1, 13)]
    assert [t["slope_per_decade"] for t in trends[:12]] == pytest.approx([1.0 * m for m in range(1, 13)])
    assert {t["unit"] for t in trends[12:]} == {None}
    assert {t["n"] for t in trends} == {15}


def test_too_few_years_are_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nine years give no slope and a warning that says why."""
    _serve(monkeypatch, _rising, last=2009)
    result = _run()
    assert result.series[0].trends[0]["slope_per_decade"] is None
    [warning] = [w for w in result.warnings if w["code"] == "trend-unavailable"]
    assert "at least 10 years" in warning["message"]
    assert "80%" in warning["message"]
    assert "01048" in warning["message"]


def test_zero_slope_is_given_with_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """A count that is mostly 0 has a slope of 0, and says so."""
    # a day of 20 in three years of 15, the later ones
    _serve(monkeypatch, lambda d: 20.0 if d.year > 2012 and (d.month, d.day) == (7, 1) else 10.0)
    result = _run("count", filter="value>=20")
    [trend] = result.series[0].trends
    assert (trend["slope_per_decade"], trend["n"]) == (0.0, 15)
    assert trend["p_value"] < 0.05
    [warning] = [w for w in result.warnings if w["code"] == "trend-zero-slope"]
    assert "same number" in warning["message"]


def test_serial_correlation_is_warned_and_not_corrected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Blocks of warm and cold years are warned about, and p stays that of the test."""
    values = [0.0] * 5 + [1.0] * 5 + [0.0] * 5 + [1.0] * 5
    _serve(monkeypatch, lambda d: values[d.year - 2001], last=2020)
    result = _run()
    assert result.series[0].trends[0]["p_value"] == trend_of(list(range(2001, 2021)), values)["p_value"]
    assert "trend-autocorrelated" in _codes(result)


@pytest.mark.parametrize(
    ("aggregate", "options", "message", "hint"),
    [
        ("mean", {"by": None}, "`by` has no `year`", "Add by=year"),
        ("mean", {"by": "month"}, "`by` has no `year`", "Add by=year"),
        ("mean", {"by": "year,month,day"}, "`by` has finer groups", "filter=month=12,day=24"),
        ("earliest,latest", {}, "are dates", "aggregate=count"),
        ("mean", {"by": "month", "reference": "1991/2020", "normals": True}, "gives no years", "Leave `normals` out"),
    ],
)
def test_refusals_say_what_to_write(
    monkeypatch: pytest.MonkeyPatch, aggregate: str, options: dict[str, Any], message: str, hint: str
) -> None:
    """A `trend` the options give no years for, or no number, is refused before anything is read."""
    _serve(monkeypatch, _rising)
    with pytest.raises(RowSelectionError) as refusal:
        _run(aggregate, **options)
    assert refusal.value.option == "trend"
    assert message in str(refusal.value)
    assert hint in str(refusal.value)


_QUERY = {
    "provider": "dwd",
    "network": "observation",
    "parameters": DAILY,
    "stations": ID,
    "aggregate": "mean",
    "by": "year",
    "trend": "true",
}


def _rest(**params: str) -> Any:  # noqa: ANN401
    return TestClient(app).get("/api/v1/statistics", params={**_QUERY, **params})


def test_rest_answers_the_trends_and_the_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """REST has `series[].trends` and echoes `trend`; NDJSON carries them in its last line."""
    _serve(monkeypatch, _rising)
    answer = _rest().json()
    assert answer["metadata"]["search"]["options"]["trend"] is True
    assert answer["series"][0]["trends"][0]["slope_per_decade"] == 1.5
    assert "trend-not-homogenised" in [w["code"] for w in answer["metadata"]["warnings"]]
    end = json.loads(_rest(format="ndjson").text.splitlines()[-1])["end"]
    assert end["series"][0]["trends"] == answer["series"][0]["trends"]


def test_rest_refuses_csv_which_has_no_place_for_a_trend(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CSV would drop the trend without a word."""
    _serve(monkeypatch, _rising)
    response = _rest(format="csv")
    assert response.status_code == 422
    assert "format=json" in response.text


def test_compact_text_has_the_trends_of_the_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """The table `trends` reads back into `series[].trends`, months and nulls included."""
    _serve(monkeypatch, lambda d: None if d.month == 2 and d.year > 2006 else d.month * (d.year - 2000) / 10)
    asked = {"by": "year,month", "aggregate": "mean,count"}
    answer = _rest(**asked).json()
    trends = answer["series"][0]["trends"]
    assert any(t["slope_per_decade"] is None for t in trends)
    read = compact_reader.statistics(compact_reader.parse(_rest(format="compact", **asked).text))
    assert read["series"][0]["trends"] == trends
    assert read["search"]["options"]["trend"] is True


def test_cli_has_a_trend_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--trend` on the command line."""
    _serve(monkeypatch, _rising)
    arguments = ["statistics", "--provider=dwd", "--network=observation", f"--parameters={DAILY}", f"--stations={ID}"]
    result = CliRunner().invoke(cli, [*arguments, "--aggregate=mean", "--by=year", "--trend"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["series"][0]["trends"][0]["slope_per_decade"] == 1.5


def _ask_tool(monkeypatch: pytest.MonkeyPatch, stations: int, **arguments: Any) -> str:  # noqa: ANN401
    """Call the MCP tool for the trends of five aggregates by month of `stations` stations."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client  # noqa: PLC0415

    from wetterdienst.ui.mcp import build_mcp_server  # noqa: PLC0415

    ids = [f"{n:05d}" for n in range(1, stations + 1)]
    one = {at(year, month, 1): float(year - 2000 + month) for year in range(2001, 2016) for month in range(1, 13)}
    serve_custom(monkeypatch, dict.fromkeys(ids, one), parameter="precipitation_amount")
    call_arguments = {
        **_QUERY,
        "stations": ",".join(ids),
        "aggregate": "mean,max,min,count,sum",
        "by": "year,month",
        "trend": True,
        "max_missing": 31,
        "parameters": "daily/climate_summary/precipitation_amount",
        **arguments,
    }

    async def call() -> Any:  # noqa: ANN401
        async with Client(build_mcp_server(app)) as client:
            return await client.call_tool("statistics", call_arguments)

    return asyncio.run(call()).content[0].text


def test_tool_answer_of_many_trends_keeps_within_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """Trends are not cut as groups are, so a tool lists no more series than have 240 of them."""
    text = _ask_tool(monkeypatch, 12)
    assert len(text) <= ANSWER_BUDGET
    read = compact_reader.statistics(compact_reader.parse(text))
    assert 1 <= len(read["series"]) <= 4
    assert all(len(s["trends"]) == 60 for s in read["series"])
    assert "answer-truncated" in [code for code, _ in read["warnings"]]


@pytest.mark.parametrize(
    "option",
    [{"first": 3, "sort": "year"}, {"max_rows": 3}, {"having": "mean<5"}],
)
def test_gaps_in_the_trends_are_said_whatever_rows_are_left(monkeypatch: pytest.MonkeyPatch, option: dict) -> None:
    """A year that `max_missing` lets in is in the trend, so `gaps-allowed` says it without the row."""
    _serve(monkeypatch, lambda d: None if d == dt.date(2015, 7, 1) else float(d.year - 2000))
    result = _run(max_missing=1, **option)
    assert result.series[0].trends[0]["last_year"] == 2015
    [warning] = [w for w in result.warnings if w["code"] == "gaps-allowed"]
    assert "1 group lacks 1 value and is taken as complete because" in warning["message"]


def test_a_running_year_of_unknown_completeness_is_no_year_of_the_trend() -> None:
    """Without an expected count every group is complete, so a year has to have ended."""
    now = dt.datetime(2027, 3, 1, tzinfo=dt.UTC)
    plan = parse_statistics("mean", by="year", trend=True)
    years = pl.DataFrame({"year": [2025, 2026, 2027]})
    assert _over(plan, years, now).to_list() == [True, True, False]
    winters = parse_statistics("mean", by="year", trend=True, year_start=12)
    assert _over(winters, pl.DataFrame({"year": [2027, 2028]}), now).to_list() == [False, False]
    months = parse_statistics("mean", by="year,month", trend=True)
    frame = pl.DataFrame({"year": [2026, 2027, 2027, 2027], "month": [12, 1, 2, 3]})
    assert _over(months, frame, now).to_list() == [True, True, True, False]


def test_the_tool_gives_the_trend_of_every_station_it_can(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cut of the groups takes no trend with it, and `having` no group meets takes none either."""
    _serve(monkeypatch, lambda d: float(d.year - 2000))
    result = _run(by="year,month", having="mean>100000")
    assert result.series[0].frame.height == 0
    cut, _, listed = _cut_statistics(result, 0)
    assert (listed, len(cut.series[0].trends)) == (1, 12)


def test_more_trends_than_a_request_computes_are_refused() -> None:
    """The limit names what to leave out."""
    check_trend_count(MAX_TRENDS, MAX_TRENDS)
    with pytest.raises(ProblemError, match="leave `month` out of `by`"):
        check_trend_count(MAX_TRENDS + 1, MAX_TRENDS)


@pytest.mark.parametrize("option", [{}, {"having": "mean>100000"}])
def test_per_none_keeps_the_trends_of_every_station(monkeypatch: pytest.MonkeyPatch, option: dict) -> None:
    """`first` and `having` rank or choose groups across stations; no trend goes with them."""
    one = {at(year, month, 1): float(year - 2000 + month) for year in range(2001, 2016) for month in range(1, 13)}
    serve_custom(monkeypatch, {"01048": one, "04411": one})
    request = DwdObservationRequest(parameters=DAILY).filter_by_station_id(("01048", "04411"))
    result = request.values().statistics(
        "mean", by="year", per="none", first=1, sort="year", trend=True, max_missing=366, **option
    )
    assert [len(series.trends) for series in result.series] == [1, 1]


def test_a_year_cut_short_is_no_year_of_unknown_completeness() -> None:
    """The first and the last year are left out where they hold far fewer values than the others."""
    plan = parse_statistics("mean", by="year", trend=True)
    frame = pl.DataFrame({"year": list(range(2001, 2008)), "searched": [19, 120, 40, 0, 122, 121, 15]})
    assert _whole_edges(plan, frame).to_list() == [False, True, True, True, True, True, False]


def test_the_reference_years_make_no_trends() -> None:
    """They are not answered, and the limit does not count them."""
    plan = parse_statistics("mean", by="year", trend=True, reference="1991/2020")
    assert not reference_plan(plan, "daily").trend


@pytest.mark.parametrize("fmt", ["json", "ndjson", "compact"])
@pytest.mark.parametrize("stations", [3, 12])
def test_tool_answer_with_trends_keeps_within_the_budget_in_every_format(
    monkeypatch: pytest.MonkeyPatch, fmt: str, stations: int
) -> None:
    """A trend takes twice the room in JSON, so fewer series are listed there."""
    answer = _ask_tool(monkeypatch, stations, format=fmt, having="mean>100000")
    assert len(answer) <= ANSWER_BUDGET
    assert "No group of the series left out" not in answer


@pytest.mark.parametrize("fmt", ["json", "ndjson"])
def test_tool_answer_of_many_series_with_trends_is_brought_within_the_budget(
    monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """What heads a series is as long as its trends, so fewer series are listed where their cap is not enough."""
    text = _ask_tool(monkeypatch, 20, format=fmt, by="year", first=1, sort="year", aggregate="mean,median,min,max,p90")
    assert len(text) <= ANSWER_BUDGET
    # ndjson is carried as a string, its quotes escaped, and does not fit with the 20 series JSON fits with
    assert fmt == "json" or "name fewer stations" in text


def test_one_value_fewer_cuts_no_year() -> None:
    """Of three readings in a February, two is no cut year."""
    plan = parse_statistics("mean", by="year", trend=True)
    frame = pl.DataFrame({"year": [2001, 2002, 2003], "searched": [2, 3, 3]})
    assert _whole_edges(plan, frame).to_list() == [True, True, True]


def test_a_tool_lists_no_series_with_neither_group_nor_trend(monkeypatch: pytest.MonkeyPatch) -> None:
    """A trend per month is of the months a series has, so one with no group has none and takes no room."""
    _serve(monkeypatch, lambda d: float(d.year - 2000))
    result = _run(by="year,month", filter="month=2,day=30")
    assert result.series[0].trends == []
    cut, _, listed = _cut_statistics(result, 0)
    assert (listed, [s.station_id for s in cut.left_out]) == (0, [ID])


def test_the_note_of_a_cut_says_of_which_series_the_groups_are(monkeypatch: pytest.MonkeyPatch) -> None:
    """With series left out, the groups shown are not the first of the whole answer."""
    answer = _ask_tool(monkeypatch, 5, format="json", per="none", sort="-mean", first=200)
    assert "the first of the series listed in the answer's order" in answer
