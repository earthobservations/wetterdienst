# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests that a window of DWD observation reads the years it needs and answers as the whole file does (GH-5021)."""

import datetime as dt
import logging
import random
from collections.abc import Callable
from io import BytesIO
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests.provider.value_stubs import stations_result
from wetterdienst import Settings
from wetterdienst.metadata.period import Period
from wetterdienst.provider.dwd.observation import DwdObservationMetadata, DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as dwd_observation_api
from wetterdienst.provider.dwd.observation.download import ProductFile
from wetterdienst.provider.dwd.observation.parser import window_cut, window_margin

UTC = ZoneInfo("UTC")
HOUR = dt.timedelta(hours=1)
DAY = dt.timedelta(days=1)


def _stamp(*args: int) -> dt.datetime:
    return dt.datetime(*args, tzinfo=UTC)


@pytest.mark.parametrize(
    ("resolution", "dataset", "margin"),
    [
        # the longest limit of a run of the resolution (`model/persistence.py`), at readings four steps apart, and two
        # days for the neighbours: 480 dew points of 10 minutes, 120 pressures of an hour, 90 snow depths of a day
        ("minute_10", "temperature_air", dt.timedelta(minutes=10 * 4 * 480) + 2 * DAY),
        ("hourly", "pressure", dt.timedelta(hours=4 * 120) + 2 * DAY),
        ("daily", "climate_summary", dt.timedelta(days=4 * 90) + 2 * DAY),
        ("minute_5", "precipitation", 2 * DAY),
        ("minute_1", "precipitation", 2 * DAY),
        ("subdaily", "pressure", 2 * DAY),
    ],
)
def test_window_margin_is_the_longest_run_of_the_resolution(
    resolution: str, dataset: str, margin: dt.timedelta
) -> None:
    """The margin beside a window is the longest run the core judges at the resolution, and no less."""
    assert window_margin(DwdObservationMetadata[resolution][dataset]) == margin


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        # in the middle of a year: that year alone, and a week beside it
        ((_stamp(2015, 6, 1), _stamp(2015, 6, 2)), ("20141225", "20160107", (2015, 2015))),
        # at the start of a year: the year before as well, as far as the 22 days of the hourly margin reach
        ((_stamp(2015, 1, 22), _stamp(2015, 1, 22)), ("20131225", "20160107", (2014, 2015))),
        ((_stamp(2015, 1, 24), _stamp(2015, 12, 20)), ("20141225", "20170107", (2015, 2016))),
        # before any data and after it
        ((_stamp(1850, 1, 1), _stamp(1860, 1, 1)), ("18481225", "18610107", (1849, 1860))),
        ((_stamp(2100, 6, 1), _stamp(9999, 1, 1)), ("20991225", None, (2100, 9999))),
    ],
)
def test_window_cut_reads_whole_years(
    window: tuple[dt.datetime, dt.datetime], expected: tuple[str, str | None, tuple[int, int]]
) -> None:
    """A window reads the calendar years it reaches with its margin, told by the date of the stamp as written."""
    cut = window_cut(DwdObservationMetadata.hourly.pressure, window)
    assert cut is not None
    assert (cut.first, cut.last, cut.years) == expected


@pytest.mark.parametrize(
    ("dataset", "window"),
    [
        (DwdObservationMetadata.monthly.climate_summary, (_stamp(2015, 1, 1), _stamp(2015, 2, 1))),
        (DwdObservationMetadata.annual.climate_summary, (_stamp(2015, 1, 1), _stamp(2016, 1, 1))),
        (DwdObservationMetadata.hourly.pressure, None),
    ],
)
def test_window_cut_leaves_these_whole(dataset: object, window: tuple | None) -> None:
    """The monthly and annual files are not cut, and no request without a window."""
    assert window_cut(dataset, window) is None


Rows = list[tuple[dt.datetime, list[str]]]


def _file(columns: list[str], rows: Rows, form: str) -> str:
    lines = [f"STATIONS_ID;MESS_DATUM;QN;{';'.join(columns)};eor"]
    lines.extend(f"        183;{stamp.strftime(form)};    3;{';'.join(values)};eor" for stamp, values in rows)
    return "\n".join(lines) + "\n"


def _serve(monkeypatch: pytest.MonkeyPatch, content: str, **spans: dict) -> None:
    """Have the request read one historical file that holds `content`."""
    monkeypatch.setattr(dwd_observation_api.DwdObservationValues, "_get_historical_date_ranges", lambda *_, **__: None)
    monkeypatch.setattr(
        dwd_observation_api,
        "create_file_list_for_climate_observations",
        lambda _station, _dataset, period, *_, **__: pl.Series(["file.zip"] if period == Period.HISTORICAL else []),
    )
    monkeypatch.setattr(
        dwd_observation_api,
        "download_climate_observations_data",
        lambda *_, **__: [
            ProductFile(
                url="https://example.invalid/file_hist.zip", content=BytesIO(content.encode()), status=200, **spans
            )
        ],
    )


def _values(settings: Settings, resolution: str, dataset: str, start: dt.datetime, end: dt.datetime) -> pl.DataFrame:
    request = DwdObservationRequest(
        parameters=[(resolution, dataset)], periods={Period.HISTORICAL}, start=start, end=end, settings=settings
    )
    return stations_result(request, resolution, dataset, "00183").values().all().df


def _assert_answers_as_the_whole_file(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    resolution: str,
    dataset: str,
    start: dt.datetime,
    end: dt.datetime,
) -> pl.DataFrame:
    cut = _values(settings, resolution, dataset, start, end)
    with monkeypatch.context() as context:
        context.setattr(dwd_observation_api, "window_cut", lambda *_: None)
        whole = _values(settings, resolution, dataset, start, end)
    assert_frame_equal(cut, whole, check_exact=True)
    return cut


def _flags(df: pl.DataFrame, parameter: str) -> list[str | None]:
    return df.filter(pl.col("parameter") == parameter).get_column("quality_flags").to_list()


def _pressures(first: dt.datetime, count: int, value: Callable[[int], float], step: dt.timedelta = HOUR) -> Rows:
    return [(first + i * step, [f"{value(i):7.1f}", "  -999"]) for i in range(count)]


def test_window_cut_keeps_a_run_that_began_before_the_new_year(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A barometer that stopped in December is stuck on 3 January: 120 readings, four hours apart.

    The run is as long as the limit only with the readings of 14 December on, which the margin of 22 days reads: a
    window of 3 January cut with less of one would hold too few of them to be a run at all.
    """
    stuck = _pressures(_stamp(2019, 12, 14, 4), 120, lambda _: 1013.0, 4 * HOUR)
    end = stuck[-1][0]
    assert end == _stamp(2020, 1, 3)
    before = _pressures(_stamp(2019, 1, 1), 24 * 340, lambda i: 1000.0 + i % 7)
    after = _pressures(end + HOUR, 24 * 30, lambda i: 1000.0 + i % 7)
    _serve(monkeypatch, _file(["P", "P0"], [*before, *stuck, *after], "%Y%m%d%H"))
    df = _assert_answers_as_the_whole_file(monkeypatch, default_settings, "hourly", "pressure", end, end)
    assert _flags(df, "pressure_air_sea_level") == ["3,suspect:stuck"]


def test_window_cut_reads_all_where_the_year_does_not_tell_the_step(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """A year of few changes is judged at the step of the whole series, which the years of the window do not tell.

    Five years of whole hectopascals, then a year of one value written 80 times and a few readings in tenths: 80
    readings are a stopped sensor at tenths (limit 72), not in a series of whole numbers (limit 120).
    """
    whole = _pressures(_stamp(2012, 1, 1), 24 * 365 * 3, lambda i: 1000.0 + i % 7)
    stuck = _pressures(_stamp(2019, 3, 1), 80, lambda _: 1013.0)
    tenths = _pressures(_stamp(2019, 3, 6), 4, lambda i: 1000.1 + i / 10)
    _serve(monkeypatch, _file(["P", "P0"], [*whole, *stuck, *tenths], "%Y%m%d%H"))
    with caplog.at_level(logging.INFO, logger="wetterdienst.provider.dwd.observation.api"):
        df = _assert_answers_as_the_whole_file(
            monkeypatch, default_settings, "hourly", "pressure", _stamp(2019, 3, 1), _stamp(2019, 3, 2)
        )
    assert set(_flags(df, "pressure_air_sea_level")) == {"3"}
    assert "reading all" in caplog.text


def test_window_cut_reads_all_for_a_run_longer_than_the_margin(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """A run that began before the years read is judged at the step of the year it began in."""
    whole = _pressures(_stamp(2016, 1, 1), 24 * 365, lambda i: 1000.0 + i % 7)
    # one value for two years, from the middle of 2017 on
    stuck = _pressures(_stamp(2017, 6, 1), 24 * 700, lambda _: 1013.0)
    tenths = _pressures(_stamp(2019, 6, 1), 2000, lambda i: 1000.0 + (i % 17) / 10)
    _serve(monkeypatch, _file(["P", "P0"], [*whole, *stuck, *tenths], "%Y%m%d%H"))
    with caplog.at_level(logging.INFO, logger="wetterdienst.provider.dwd.observation.api"):
        _assert_answers_as_the_whole_file(
            monkeypatch, default_settings, "hourly", "pressure", _stamp(2019, 3, 1), _stamp(2019, 3, 2)
        )
    assert "reading all" in caplog.text


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (_stamp(1, 1, 1), _stamp(2019, 2, 1)),
        (_stamp(2019, 6, 1), _stamp(9999, 12, 31)),
    ],
)
def test_window_cut_answers_a_window_open_to_an_end_of_the_calendar(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, start: dt.datetime, end: dt.datetime
) -> None:
    """The first and the last day there is are bounds like any other."""
    _serve(monkeypatch, _file(["P", "P0"], _pressures(_stamp(2019, 1, 1), 9000, lambda i: 1000.0 + i % 7), "%Y%m%d%H"))
    df = _assert_answers_as_the_whole_file(monkeypatch, default_settings, "hourly", "pressure", start, end)
    assert not df.is_empty()


def test_window_cut_judges_the_stamps_the_core_judges(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """A run that a shift from MEZ moves into the year before is judged by the series as a whole.

    Air temperature in MEZ: 30 readings of 0.0 from the stamp 1980-01-01 00, which is 23:00 of 1979. That year has no
    reading beside it, so the step is that of the whole series, in tenths for the most part (limit 24), which the years
    of the window, in whole degrees, do not tell.
    """
    run = [(_stamp(1980, 1, 1) + i * HOUR, ["0.0", "80"]) for i in range(30)]
    degrees = [(run[-1][0] + (i + 1) * HOUR, [f"{i % 7 + 1}.0", "80"]) for i in range(8000)]
    tenths = [(_stamp(1985, 1, 1) + i * HOUR, [f"{i % 97 / 10:.1f}", "80"]) for i in range(30000)]
    spans = {"tt_tu": ((_stamp(1980, 1, 1), _stamp(1984, 12, 31, 23)),)}
    _serve(monkeypatch, _file(["TT_TU", "RF_TU"], [*run, *degrees, *tenths], "%Y%m%d%H"), mez_md_spans=spans)
    with caplog.at_level(logging.INFO, logger="wetterdienst.provider.dwd.observation.api"):
        df = _assert_answers_as_the_whole_file(
            monkeypatch, default_settings, "hourly", "temperature_air", _stamp(1980, 1, 1), _stamp(1980, 1, 3)
        )
    assert "3,zone:mez,suspect:stuck" in _flags(df, "temperature_air_2m")
    assert "reading all" in caplog.text


def test_window_cut_parses_a_period_before_the_next_is_downloaded(
    monkeypatch: pytest.MonkeyPatch, default_settings: Settings
) -> None:
    """A file that cannot be parsed is the last one taken from the cache, whose copy is then dropped (GH-4957)."""
    content = _file(["P", "P0"], _pressures(_stamp(2019, 1, 1), 100, lambda i: 1000.0 + i % 7), "%Y%m%d%H")
    _serve(monkeypatch, content)
    events = []
    parse = dwd_observation_api.parse_climate_observations_data
    monkeypatch.setattr(
        dwd_observation_api,
        "create_file_list_for_climate_observations",
        lambda *_, **__: pl.Series(["file.zip"]),
    )
    monkeypatch.setattr(
        dwd_observation_api,
        "download_climate_observations_data",
        lambda _files, _settings, _dataset, period: (
            events.append(("download", period))
            or [ProductFile(url="https://example.invalid/file.zip", content=BytesIO(content.encode()), status=200)]
        ),
    )
    monkeypatch.setattr(
        dwd_observation_api,
        "parse_climate_observations_data",
        lambda files, dataset, period, *args: events.append(("parse", period)) or parse(files, dataset, period, *args),
    )
    request = DwdObservationRequest(
        parameters=[("hourly", "pressure")],
        periods={Period.HISTORICAL, Period.RECENT},
        start=_stamp(2019, 1, 2),
        end=_stamp(2019, 1, 3),
        settings=default_settings,
    )
    stations_result(request, "hourly", "pressure", "00183").values().all()
    assert events == [(kind, period) for period in (Period.HISTORICAL, Period.RECENT) for kind in ("download", "parse")]


def _series(rng: random.Random, first: dt.datetime, last: dt.datetime, step: dt.timedelta) -> list[tuple]:
    """Make the stamps and values of a series with gaps, stopped stretches, jumps and coarse and fine years."""
    stamp, value, rows = first, 1000.0, []
    while stamp <= last:
        draw = rng.random()
        if draw < 0.004:
            # a sensor that stops, for a few readings or for many months
            count = rng.choice([30, 80, 130, 500, 3000 if rng.random() < 0.2 else 100])
            gap = rng.choice([1, 1, 4, 6])
            for _ in range(count):
                rows.append((stamp, value))
                stamp += step * (gap if rng.random() < 0.3 else 1)
            continue
        if draw < 0.006:
            stamp += step * rng.choice([3, 6, 50, 1000])
        fine = stamp.year % 3 != 0
        value += rng.choice([-1, 1]) * rng.choice([0.1, 0.3, 1.0]) if fine else rng.choice([-2.0, -1.0, 1.0, 2.0])
        value = round(min(max(value, 970.0), 1040.0), 1 if fine else 0)
        rows.append((stamp, value + 70 if rng.random() < 0.001 else value))
        stamp += step
    return rows


@pytest.mark.parametrize(
    ("resolution", "dataset", "columns", "form", "step", "last"),
    [
        ("hourly", "pressure", ["P", "P0"], "%Y%m%d%H", HOUR, _stamp(2003, 1, 10)),
        ("daily", "climate_summary", ["TMK", "SHK_TAG"], "%Y%m%d", DAY, _stamp(2012, 12, 31)),
    ],
)
def test_window_cut_answers_as_the_whole_file_in_random_windows(
    monkeypatch: pytest.MonkeyPatch,
    default_settings: Settings,
    resolution: str,
    dataset: str,
    columns: list[str],
    form: str,
    step: dt.timedelta,
    last: dt.datetime,
) -> None:
    """Twenty windows, many over a year's end, give the same values, flags and order as the whole file."""
    rng = random.Random(5021)  # noqa: S311
    first = _stamp(1999, 1, 1)
    series = _series(rng, first, last, step)
    offset = 1000 if resolution == "daily" else 0
    rows = [(stamp, [f"{value - offset:8.1f}", f"{value:8.1f}"]) for stamp, value in series]
    _serve(monkeypatch, _file(columns, rows, form))
    for _ in range(20):
        if rng.random() < 0.5:
            start = _stamp(rng.randrange(1999, last.year), 12, rng.randrange(10, 32)) + rng.randrange(40) * DAY
        else:
            start = first + (last - first) * rng.random()
        start = start.replace(minute=0, second=0, microsecond=0)
        length = rng.choice([0, 1, 30, 200]) * step + rng.choice([0, 0, 40]) * DAY
        _assert_answers_as_the_whole_file(monkeypatch, default_settings, resolution, dataset, start, start + length)
