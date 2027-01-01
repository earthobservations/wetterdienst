# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""`reference` and `normals` of `statistics`, against hand-worked readings (GH-4797, WMO-No. 1203)."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import pytest

from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst.model.row_selection import RowSelectionError, RowSelectionRefusedError
from wetterdienst.options import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

ID = "01048"
RAIN = "daily/climate_summary/precipitation_amount"


def _days(first: dt.date, last: dt.date) -> Iterable[dt.date]:
    day = first
    while day <= last:
        yield day
        day += dt.timedelta(days=1)


def _series(
    value: Callable[[dt.date], float | None],
    first: dt.date = dt.date(1991, 1, 1),
    last: dt.date = dt.date(2020, 12, 31),
    also: tuple[dt.date, dt.date] | None = (dt.date(2026, 1, 1), dt.date(2026, 12, 31)),
) -> dict[dt.datetime, float]:
    """Make the readings of the reference years and of 2026; a day `value` gives None has no reading."""
    days = [*_days(first, last), *(_days(*also) if also else [])]
    return {at(d.year, d.month, d.day): v for d in days if (v := value(d)) is not None}


def _serve(monkeypatch: pytest.MonkeyPatch, series: dict[dt.datetime, float], parameter: str = DAILY) -> None:
    serve_custom(monkeypatch, {ID: series}, parameter=parameter.rsplit("/", 1)[-1])


def _run(
    aggregate: str,
    *,
    parameter: str = DAILY,
    start: str | None = "2026-07-01",
    end: str | None = "2026-07-31",
    options: Options | None = None,
    periods: str | None = None,
    **kwargs: Any,  # noqa: ANN401
) -> Any:  # noqa: ANN401
    kwargs.setdefault("by", "year,month")
    kwargs.setdefault("reference", "1991/2020")
    request = DwdObservationRequest(
        parameters=parameter, start=start, end=end, options=options, periods=periods
    ).filter_by_station_id(ID)
    return request.values().statistics(aggregate, **kwargs)


def _stations_of(request: Any) -> Any:  # noqa: ANN401
    """Give a station result of a request without asking for a station list."""
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415

    return StationsResult(
        request=request, df=pl.DataFrame(), _df_all=pl.DataFrame(), _stations_filter=StationsFilter.ALL
    )


def _gaps(years: range, days: Iterable[int], month: int = 7) -> set[dt.date]:
    return {dt.date(year, month, day) for year in years for day in days}


@pytest.mark.parametrize(
    ("days", "counted"),
    [
        # ten missing days, no two in a row: the month counts
        (range(1, 20, 2), True),
        # eleven: it does not
        (range(1, 22, 2), False),
        # four in a row: the month counts
        (range(5, 9), True),
        # five: it does not
        (range(5, 10), False),
    ],
)
def test_month_of_a_reference_year_may_lack_ten_days_and_four_in_a_row(
    monkeypatch: pytest.MonkeyPatch, days: range, *, counted: bool
) -> None:
    """Seven Julys with such gaps: 30 years behind the normal where they count, 23 and so none where not."""
    gaps = _gaps(range(1991, 1998), days)
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 10.0))
    result = _run("mean")
    group = result.df.row(0, named=True)
    assert group["reference_years"] == (30 if counted else 23)
    assert group["normal"] == (10.0 if counted else None)
    assert group["anomaly"] == (0.0 if counted else None)
    assert ("reference-incomplete" in [w["code"] for w in result.warnings]) is not counted


@pytest.mark.parametrize(("short_years", "normal"), [(6, 10.0), (7, None)])
def test_normal_needs_twenty_four_of_thirty_years(
    monkeypatch: pytest.MonkeyPatch, short_years: int, normal: float | None
) -> None:
    """Normal needs twenty four of thirty years."""
    gaps = _gaps(range(1991, 1991 + short_years), range(1, 32))
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 10.0))
    result = _run("mean")
    assert result.df["normal"].to_list() == [normal]
    assert result.df["reference_years"].to_list() == [30 - short_years]
    assert result.series[0].reference == {
        "start_year": 1991,
        "end_year": 2020,
        "years_expected": 30,
        "years_needed": 24,
        "years_used_min": 30 - short_years,
        "years_used_max": 30 - short_years,
        "complete": normal is not None,
    }
    if normal is None:
        [warning] = [w for w in result.warnings if w["code"] == "reference-incomplete"]
        assert "24 of the 30 years 1991/2020" in warning["message"]


def test_month_of_a_sum_lacks_no_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """One missing day in each of seven Julys leaves 23 years for a sum, 30 for a mean."""
    gaps = _gaps(range(1991, 1998), [12])
    _serve(
        monkeypatch,
        _series(
            lambda d: None if d in gaps else 1.0,
        ),
        RAIN,
    )
    result = _run("sum", parameter=RAIN)
    assert result.df["reference_years"].to_list() == [23]
    assert result.df["normal"].to_list() == [None]
    assert result.df["sum"].to_list() == [31.0]
    assert result.df["anomaly"].to_list() == [None]
    assert _run("mean", parameter=RAIN).df["reference_years"].to_list() == [30]


def test_max_missing_is_about_the_group_not_about_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """Max missing is about the group not about the reference."""
    gaps = _gaps(range(1991, 1998), [12]) | {dt.date(2026, 7, 3)}
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 1.0), RAIN)
    result = _run("sum", parameter=RAIN, max_missing=5)
    assert result.df["sum"].to_list() == [30.0]
    assert result.df["reference_years"].to_list() == [23]
    assert result.df["normal"].to_list() == [None]


def test_anomaly_of_an_incomplete_group_is_null(monkeypatch: pytest.MonkeyPatch) -> None:
    """A month that has not ended lacks days: its normal is given and no anomaly."""
    series = _series(lambda _: 2.0, also=(dt.date(2026, 7, 1), dt.date(2026, 7, 15)))
    _serve(monkeypatch, series, RAIN)
    result = _run("sum", parameter=RAIN, start="2026-07-01", end="2026-07-31")
    group = result.df.row(0, named=True)
    assert group["complete"] is False
    assert group["sum"] is None
    assert group["normal"] == 62.0
    assert group["anomaly"] is None
    assert group["percent_of_normal"] is None
    # a count of a group with gaps is a number, and is compared with no normal either
    counted = _run("count", parameter=RAIN, start="2026-07-01", end="2026-07-31").df.row(0, named=True)
    assert counted["count"] == 15
    assert counted["normal"] == 31.0
    assert counted["anomaly"] is None


def test_zero_normal_has_no_percent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero normal has no percent."""
    _serve(monkeypatch, _series(lambda d: 0.5 if d.year == 2026 else 0.0), RAIN)
    group = _run("sum", parameter=RAIN).df.row(0, named=True)
    assert group["normal"] == 0.0
    assert group["anomaly"] == 15.5
    assert group["percent_of_normal"] is None


def test_percent_of_normal_is_for_a_sum_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Percent of normal is for a sum only."""
    _serve(monkeypatch, _series(lambda d: 2.0 if d.year == 2026 else 1.0), RAIN)
    assert _run("sum", parameter=RAIN).df["percent_of_normal"].to_list() == [200.0]
    assert "percent_of_normal" not in _run("mean", parameter=RAIN).df.columns
    assert "percent_of_normal" not in _run("count", parameter=RAIN).df.columns


def test_anomaly_in_fahrenheit_is_a_difference(monkeypatch: pytest.MonkeyPatch) -> None:
    """A normal of 10 °C is 50 °F, and 1 K above it 1.8 °F, not 33.8 °F."""
    _serve(monkeypatch, _series(lambda d: 11.0 if d.year == 2026 else 10.0))
    options = Options(unit_targets={"temperature": "degree_fahrenheit"})
    group = _run("mean", options=options).df.row(0, named=True)
    assert group["normal"] == pytest.approx(50.0)
    assert group["anomaly"] == pytest.approx(1.8)


def test_year_mean_is_weighted_by_days_and_made_of_monthly_normals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Year mean is weighted by days and made of monthly normals."""
    _serve(monkeypatch, _series(lambda d: float(d.month)))
    group = _run("mean", by="year", start="2026-01-01", end="2026-12-31").df.row(0, named=True)
    days = {1: 31, 2: 28.25, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
    weighted = sum(month * count for month, count in days.items()) / sum(days.values())
    assert group["normal"] == pytest.approx(weighted, abs=1e-6)
    assert group["normal"] != pytest.approx(6.5, abs=1e-3)


def test_a_year_lacks_a_normal_where_one_month_lacks_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A year lacks a normal where one month lacks it."""
    gaps = _gaps(range(1991, 1998), range(1, 32), month=3)
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 1.0), RAIN)
    result = _run("sum", parameter=RAIN, by="year", start="2026-01-01", end="2026-12-31")
    assert result.df["normal"].to_list() == [None]
    assert result.df["reference_years"].to_list() == [23]
    assert result.df["sum"].to_list() == [365.0]


def test_winters_are_of_the_years_they_end_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The winters 1991 to 2020 begin in December 1990."""
    series = _series(
        lambda d: 20.0 if d < dt.date(1991, 1, 1) else 5.0,
        first=dt.date(1990, 12, 1),
        also=(dt.date(2025, 12, 1), dt.date(2026, 2, 28)),
    )
    _serve(monkeypatch, series)
    result = _run(
        "mean",
        by="year",
        filter="month=12|1|2",
        year_start=12,
        start="2025-12-01",
        end="2026-02-28",
    )
    group = result.df.row(0, named=True)
    # one December of thirty has 20: the normal December is 5.5
    assert group["normal"] == pytest.approx((5.5 * 31 + 5 * 31 + 5 * 28.25) / 90.25, abs=1e-6)
    assert group["reference_years"] == 30


def test_february_has_twenty_eight_and_a_quarter_days(monkeypatch: pytest.MonkeyPatch) -> None:
    """February has twenty eight and a quarter days."""
    _serve(monkeypatch, _series(lambda _: 1.0), RAIN)
    result = _run("count", parameter=RAIN, normals=True, by="month", start=None, end=None)
    assert result.df["normal"].to_list() == [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    year = _run("count", parameter=RAIN, normals=True, by=None, start=None, end=None)
    assert year.df["normal"].to_list() == [365.25]


@pytest.mark.parametrize(("lost", "normal"), [(1, 2.0), (2, None)])
def test_29_february_needs_80_percent_of_the_leap_years(
    monkeypatch: pytest.MonkeyPatch, lost: int, normal: float | None
) -> None:
    """The years 1992 to 2020 have 8 leap years, of which a normal needs 7."""
    gaps = {dt.date(year, 2, 29) for year in (1992, 1996)[:lost]}
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 2.0))
    result = _run("mean", normals=True, by="month,day", filter="month=2", start=None, end=None)
    last = result.df.row(-1, named=True)
    assert (last["month"], last["day"]) == (2, 29)
    assert last["normal"] == normal
    assert last["reference_years"] == 8 - lost
    # the other days are held to all thirty years, and the summary of the series leaves 29 February out
    assert result.series[0].reference["years_used_min"] == 30


def test_a_day_is_the_average_of_that_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """A day is the average of that day."""
    _serve(monkeypatch, _series(lambda d: float(d.day) + (1.0 if d.year == 2026 else 0.0)))
    result = _run("mean", by="year,month,day", start="2026-07-01", end="2026-07-03")
    assert result.df["normal"].to_list() == [1.0, 2.0, 3.0]
    assert result.df["anomaly"].to_list() == [1.0, 1.0, 1.0]


def test_a_filter_on_value_counts_in_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """Frost days of January: 10 in each reference year, 12 in 2026."""
    _serve(monkeypatch, _series(lambda d: -1.0 if d.month == 1 and d.day <= (12 if d.year == 2026 else 10) else 5.0))
    group = _run("count", filter="value<0", start="2026-01-01", end="2026-01-31").df.row(0, named=True)
    assert (group["count"], group["normal"], group["anomaly"]) == (12, 10.0, 2.0)


def test_part_of_a_month_is_held_to_the_requests_max_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A filter on `day` compares ten days: one missing day excludes a reference year unless it is allowed."""
    gaps = _gaps(range(1991, 1998), [3])
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 1.0))
    assert _run("mean", filter="day<=10").df["reference_years"].to_list() == [23]
    assert _run("mean", filter="day<=10", max_missing=1).df["reference_years"].to_list() == [30]


def test_the_year_of_a_filter_chooses_the_groups_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """The year of a filter chooses the groups only."""
    _serve(monkeypatch, _series(lambda d: 2.0 if d.year == 2026 else 1.0))
    result = _run("mean", filter="year=2026", start="1991-01-01", end="2026-12-31")
    assert result.df["normal"].to_list() == [1.0] * 12
    assert result.df["anomaly"].to_list() == [1.0] * 12


def test_the_window_of_the_request_is_read_once_where_it_holds_the_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window of the request is read once where it holds the reference."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    reads: list[str] = []
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    collect = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def counted(self: object, station_id: str, parameter_or_dataset: Any) -> Any:  # noqa: ANN401
        reads.append(station_id)
        return collect(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", counted)
    _run("mean", start=None, end=None)
    assert len(reads) == 1
    _run("mean", start="1980-01-01", end="2026-12-31")
    assert len(reads) == 2
    _run("mean", normals=True, by="month", start=None, end=None)
    assert len(reads) == 3
    _run("mean")
    assert len(reads) == 5
    # a request whose periods leave releases out does not hold the reference years, whatever its window
    _run("mean", start=None, end=None, periods="recent")
    assert len(reads) == 7


def test_search_and_warnings_of_the_window_are_not_those_of_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """Search and warnings of the window are not those of the reference."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    result = _run("mean")
    assert result.totals()["searched"] == 31
    assert result.series[0].searched == 31
    assert result.search()["options"]["reference"] == "1991/2020"
    assert result.search()["options"]["normals"] is False


def test_periods_narrow_the_group_and_not_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """Periods narrow the group and not the reference."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    result = _run("mean", periods="recent")
    assert result.df["reference_years"].to_list() == [30]


def test_normals_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Normals alone."""
    _serve(monkeypatch, _series(lambda d: float(d.month)))
    result = _run("mean", normals=True, by="month", start=None, end=None)
    assert result.df.columns == [
        "station_id",
        "resolution",
        "dataset",
        "parameter",
        "month",
        "normal",
        "reference_years",
    ]
    assert result.df["month"].to_list() == list(range(1, 13))
    assert result.df["normal"].to_list() == [float(m) for m in range(1, 13)]
    assert result.totals()["searched"] == 10958
    assert result.to_dict()["series"][0]["groups"][0] == {"month": 1, "normal": 1.0, "reference_years": 30}
    filtered = _run("mean", normals=True, by="month", filter="month=6|7", start=None, end=None)
    assert filtered.df["month"].to_list() == [6, 7]


def test_normals_of_several_parameters_in_one_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """The climate page asks the normals of a place in one request."""
    _serve(monkeypatch, _series(lambda _: 1.0), RAIN)
    result = _run("mean", parameter=[RAIN], normals=True, by="month", start=None, end=None)
    assert len(result.series) == 1
    assert result.df.height == 12


def test_a_held_result_compares_where_it_holds_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """A held result compares where it holds the reference."""
    _serve(monkeypatch, _series(lambda d: 2.0 if d.year == 2026 else 1.0))
    request = DwdObservationRequest(parameters=DAILY).filter_by_station_id(ID)
    held = request.values().all()
    held_result = held.statistics("mean", by="year,month", reference="1991/2020", filter="year=2026")
    assert held_result.df["anomaly"].to_list() == [1.0] * 12
    normals = held.statistics("mean", by="month", reference="1991/2020", normals=True)
    assert normals.df["normal"].to_list() == [1.0] * 12
    assert normals.totals()["searched"] == 10958
    narrow = DwdObservationRequest(parameters=DAILY, start="2026-01-01", end="2026-12-31").filter_by_station_id(ID)
    with pytest.raises(RowSelectionRefusedError, match="does not hold the reference years"):
        narrow.values().all().statistics("mean", by="year", reference="1991/2020")


def test_reference_over_a_window_with_no_readings_keeps_the_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station that starts after the reference period has no normal."""
    _serve(monkeypatch, _series(lambda _: 1.0, first=dt.date(2026, 1, 1), last=dt.date(2026, 12, 31), also=None))
    result = _run("mean")
    assert result.df["normal"].to_list() == [None]
    assert result.df["reference_years"].to_list() == [0]
    assert result.series[0].reference["complete"] is False


@pytest.mark.parametrize(
    ("kwargs", "option", "hint"),
    [
        ({"normals": True, "reference": None}, "normals", "reference=1991/2020"),
        ({"reference": "1991-2020"}, "reference", "reference=1991/2020"),
        ({"reference": "2000/2005"}, "reference", "fewer than 10"),
        ({"reference": "2000/2199"}, "reference", "not over yet"),
        ({"aggregate": "max"}, "aggregate", "without `reference`"),
        ({"aggregate": "mean,sum"}, "aggregate", "exactly one"),
        ({"window": "mean:3d"}, "window", "leave `window`"),
        ({"timezone": "Europe/Berlin"}, "timezone", "leave `timezone`"),
        ({"by": "year,hour"}, "by", "leave `hour`"),
        ({"by": "year,day"}, "by", "by=year,month,day"),
        ({"by": "month"}, "by", "by=year,month"),
        ({"by": None}, "by", "normals=true"),
        ({"by": "year", "filter": "value>0"}, "filter", "add month"),
        ({"normals": True}, "by", "drop `normals`"),
        ({"normals": True, "by": "month", "filter": "year=2026"}, "filter", "which years"),
        ({"normals": True, "by": "month", "max_missing": 3}, "max_missing", "fixed limits"),
        ({"normals": True, "by": "month", "sort": "mean"}, "sort", "mean"),
    ],
)
def test_refusals(monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, Any], option: str, hint: str) -> None:
    """Refusals."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    kwargs = dict(kwargs)
    aggregate = kwargs.pop("aggregate", "mean")
    with pytest.raises(RowSelectionError) as excinfo:
        _run(aggregate, **kwargs)
    assert excinfo.value.option == option
    assert hint.lower() in str(excinfo.value).lower()


def test_normals_refuse_a_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Normals refuse a window."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    with pytest.raises(RowSelectionRefusedError, match="leave `timestamp` out"):
        _run("mean", normals=True, by="month")


def test_hourly_values_have_no_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hourly values have no normal."""
    serve_custom(
        monkeypatch,
        {ID: {at(2026, 1, 1): 1.0}},
        resolution="hourly",
        dataset="air_temperature",
        parameter="temperature_air_2m",
    )
    with pytest.raises(RowSelectionRefusedError, match="daily, monthly and annual"):
        _run("mean", parameter="hourly/air_temperature/temperature_air_2m")


def test_having_and_sort_by_the_normal_and_anomaly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Having and sort by the normal and anomaly."""
    _serve(monkeypatch, _series(lambda d: float(d.month) * (2.0 if d.year == 2026 else 1.0)), RAIN)
    result = _run(
        "sum",
        parameter=RAIN,
        start="2026-01-01",
        end="2026-12-31",
        having="percent_of_normal>=200",
        sort="-anomaly",
        first=2,
    )
    assert result.df["month"].to_list() == [12, 11]


def test_the_running_month_has_a_normal_and_no_anomaly(monkeypatch: pytest.MonkeyPatch) -> None:
    """The running month has a normal and no anomaly."""
    today = dt.datetime.now(dt.UTC).date()
    first = today.replace(day=1)
    _serve(monkeypatch, _series(lambda _: 2.0, also=(first, first)), RAIN)
    last = (first + dt.timedelta(days=31)).replace(day=1) - dt.timedelta(days=1)
    group = _run("sum", parameter=RAIN, start=f"{first}", end=f"{last}").df.row(0, named=True)
    assert group["complete"] is False
    assert group["normal"] is not None
    assert group["anomaly"] is None


def test_normals_take_all_the_releases_whatever_periods_say(monkeypatch: pytest.MonkeyPatch) -> None:
    """`periods` narrows what is compared and not the reference years, also where the normals are asked alone."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    request = DwdObservationRequest(
        parameters=DAILY, start="1991-01-01", end="2020-12-31", periods="recent"
    ).filter_by_station_id(ID)
    seen: list[object] = []
    from wetterdienst.provider.dwd.observation.api import DwdObservationValues  # noqa: PLC0415

    collect = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def counted(self: Any, station_id: str, parameter_or_dataset: Any) -> Any:  # noqa: ANN401
        seen.append(self._sr.request.periods)
        return collect(self, station_id, parameter_or_dataset)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", counted)
    result = request.values().statistics("mean", reference="1991/2020", by="month", normals=True)
    assert result.df["normal"].to_list() == [1.0] * 12
    [periods] = seen
    assert {period.value for period in periods} >= {"historical"}


def test_a_surplus_reading_does_not_remove_the_normals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two readings of one day leave how many a month should have unknown for the series, not for the normals."""
    series = _series(lambda _: 1.0)
    series[at(1995, 3, 4, 18)] = 99.0
    _serve(monkeypatch, series)
    result = _run("mean")
    assert result.df["normal"].to_list() == [1.0]
    assert result.df["reference_years"].to_list() == [30]
    march = _run("mean", normals=True, by="month", start=None, end=None)
    assert march.df["normal"].to_list() == [1.0] * 12


def test_a_filter_that_leaves_29_february_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Held to the leap years, as the day itself is."""
    _serve(monkeypatch, _series(lambda _: 3.0, also=(dt.date(2024, 1, 1), dt.date(2024, 12, 31))))
    result = _run("mean", by="year", filter="day>=29", start="2024-01-01", end="2024-12-31")
    assert result.df["normal"].to_list() == [3.0]
    assert result.df["anomaly"].to_list() == [0.0]
    february = _run("mean", normals=True, by="month", filter="day>=29", start=None, end=None)
    assert february.df["normal"].to_list() == [3.0] * 12


def test_a_sum_of_temperatures_has_no_percent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A share of a temperature says nothing."""
    _serve(monkeypatch, _series(lambda d: 2.0 if d.year == 2026 else 1.0))
    group = _run("sum").df.row(0, named=True)
    assert (group["normal"], group["anomaly"], group["percent_of_normal"]) == (31.0, 31.0, None)


def test_normals_say_what_was_expected_of_the_readings(monkeypatch: pytest.MonkeyPatch) -> None:
    """A record with holes does not look complete: `expected` is that of the days of the reference years."""
    gaps = _gaps(range(2000, 2001), range(1, 32))
    _serve(monkeypatch, _series(lambda d: None if d in gaps else 1.0))
    result = _run("mean", normals=True, by="month", start=None, end=None)
    assert (result.series[0].searched, result.series[0].expected, result.series[0].gaps) == (10927, 10958, 31)


@pytest.mark.parametrize("aggregate", ["sum", "count"])
def test_29_february_among_other_months_counts_one_year_in_four(
    monkeypatch: pytest.MonkeyPatch, aggregate: str
) -> None:
    """The 29th of every month: 11 days a year and a 12th in a leap year; February alone is a day of leap years."""
    _serve(monkeypatch, _series(lambda _: 1.0, also=(dt.date(2024, 1, 1), dt.date(2024, 12, 31))), RAIN)
    year = _run(aggregate, parameter=RAIN, by="year", filter="day=29", start="2024-01-01", end="2024-12-31")
    assert year.df["normal"].to_list() == [11.25]
    february = _run(aggregate, parameter=RAIN, filter="day=29", start="2024-02-01", end="2024-02-29")
    assert february.df["normal"].to_list() == [1.0]
    assert february.df["anomaly"].to_list() == [0.0]


def test_periods_that_reach_the_reference_years_are_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A held result whose `periods` hold every release of the reference years compares."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    held = DwdObservationRequest(
        parameters=DAILY, start="1991-01-01", end="2020-12-31", periods="historical"
    ).filter_by_station_id(ID)
    result = held.values().all().statistics("mean", by="month", reference="1991/2020", normals=True)
    assert result.df["normal"].to_list() == [1.0] * 12


@pytest.mark.parametrize("normals", [False, True])
def test_a_condition_by_the_parameters_name_is_one_on_value(monkeypatch: pytest.MonkeyPatch, *, normals: bool) -> None:
    """The yearly mean of chosen values has no normal, however the condition is written."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    window = {"start": None, "end": None} if normals else {}
    with pytest.raises(RowSelectionError, match="Add month"):
        _run(
            "mean",
            by=None if normals else "year",
            normals=normals,
            filter="temperature_air_mean_2m>0",
            **window,
        )


def test_the_years_of_a_year_are_not_those_of_its_29_february(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 29th of each month has thirty years, February's eight leap years aside."""
    _serve(monkeypatch, _series(lambda _: 1.0, also=(dt.date(2024, 1, 1), dt.date(2024, 12, 31))))
    result = _run("mean", by="year", filter="day=29", start="2024-01-01", end="2024-12-31")
    assert result.df["reference_years"].to_list() == [30]


def test_the_hints_of_the_normals_name_a_column_they_have(monkeypatch: pytest.MonkeyPatch) -> None:
    """`sort=-normal`, and not the aggregate, which the normals alone have no column of."""
    _serve(monkeypatch, _series(lambda _: 1.0))
    with pytest.raises(RowSelectionError, match="sort=-normal&first=3"):
        _run("mean", normals=True, by="month", first=3, start=None, end=None)


def test_a_held_result_without_the_reference_years_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station that started after them has its months, no normal and the warning."""
    series = _series(lambda _: 1.0, first=dt.date(2022, 1, 1), last=dt.date(2026, 12, 31), also=None)
    _serve(monkeypatch, series)
    held = DwdObservationRequest(parameters=DAILY).filter_by_station_id(ID).values().all()
    result = held.statistics("mean", by="month", reference="1991/2020", normals=True)
    assert result.df["normal"].to_list() == [None] * 12
    assert result.df["reference_years"].to_list() == [0] * 12
    assert "reference-incomplete" in [w["code"] for w in result.warnings]


def test_a_reader_with_a_late_start_of_its_own_reads_the_reference_years(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a window a reader that begins in 2000 does not hold 1991 to 2020."""
    from wetterdienst.model.reference import covers_window  # noqa: PLC0415
    from wetterdienst.provider.dwd.derived import DwdDerivedRequest  # noqa: PLC0415

    window = (at(1991, 1, 1), at(2020, 12, 31))
    derived = DwdDerivedRequest(parameters="monthly/heating_degreedays/heating_degree_day")
    stations = _stations_of(derived)
    assert not covers_window(stations, window)
    _serve(monkeypatch, _series(lambda _: 1.0))
    assert covers_window(DwdObservationRequest(parameters=DAILY).filter_by_station_id(ID), window)


@pytest.mark.parametrize(("max_missing", "normal"), [(30, None), (107, None), (108, 10.0)])
def test_the_months_of_a_group_share_its_allowance(
    monkeypatch: pytest.MonkeyPatch, max_missing: int, normal: float | None
) -> None:
    """A month of ten days that lacks nine counts where the year may lack 108, and not where it may lack 30."""
    _serve(monkeypatch, _series(lambda d: float(d.day) if d.year == 2026 or d.day >= 10 else None))
    result = _run("mean", by="year", filter="day<=10", max_missing=max_missing, start="2026-01-01", end="2026-12-31")
    assert result.df["normal"].to_list() == [normal]


def test_one_month_has_the_whole_allowance(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the groups are months, `max_missing` is each month's."""
    _serve(monkeypatch, _series(lambda d: float(d.day) if d.year == 2026 or d.day >= 10 else None))
    result = _run("mean", by="year,month", filter="day<=10", max_missing=9, start="2026-01-01", end="2026-01-31")
    assert result.df["normal"].to_list() == [10.0]


def test_the_warning_says_that_the_months_share_the_allowance(monkeypatch: pytest.MonkeyPatch) -> None:
    """A July that lacks one day of ten does not count where `max_missing=5` is shared among twelve months."""
    _serve(monkeypatch, _series(lambda d: None if d.year < 1998 and (d.month, d.day) == (7, 5) else 1.0))
    result = _run("sum", by="year", filter="day<=10", max_missing=5, start="2026-01-01", end="2026-12-31")
    assert result.df["normal"].to_list() == [None]
    assert "share" in next(w["message"] for w in result.warnings if w["code"] == "reference-incomplete")
