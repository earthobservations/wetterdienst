# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Only the columns and rows of an hourly GHCNh file that the answer takes are reshaped, and it is the same (GH-4997).

The reader parses the columns of the parameters that are read and cuts the rows to the months around the window. What a
check says of a reading in the window must be what it says with the whole record, also where the check reads far beyond
the window: `stuck` takes the step a thermometer is read at from the calendar year.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests.provider.value_stubs import ghcnh_psv, serve, stations_result
from wetterdienst import Settings
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest, api

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

UTC = dt.UTC
STATION = "ACM00078861"
#: 30 hours of one temperature, in April, the one month of the year that is written in tenths of a degree
RUN_START = dt.datetime(2001, 4, 16, tzinfo=UTC)
RUN_END = RUN_START + dt.timedelta(hours=29)


def _file() -> bytes:
    """Write a year of hourly readings in whole degrees but for April, with a run of one value and a calm wind."""
    columns = [parameter.name_original for parameter in NoaaGhcnRequest.metadata["hourly"]["data"]]
    rows = []
    stamp = dt.datetime(2001, 1, 1, tzinfo=UTC)
    index = 0
    while stamp.year == 2001:
        temperature = f"{10 + index % 7}" if stamp.month != 4 else f"{10 + index % 7}.{index % 9 + 1}"
        if RUN_START <= stamp <= RUN_END:
            temperature = "13.3"
        calm = stamp.hour == 0
        rows.append(
            (
                f"{stamp:%Y-%m-%dT%H:%M:%S}",
                {
                    "temperature": temperature,
                    "wind_direction": "0" if calm else "90",
                    "wind_speed": "0.0" if calm else "3.1",
                    "precipitation": "0.2",
                },
            )
        )
        stamp += dt.timedelta(hours=1)
        index += 1
    return ghcnh_psv(STATION, columns, rows)


def _values(
    monkeypatch: pytest.MonkeyPatch,
    parameters: Sequence[str],
    start: dt.datetime | None = None,
    end: dt.datetime | None = None,
    body: bytes | None = None,
) -> pl.DataFrame:
    body = body or _file()
    serve(monkeypatch, api, {f"GHCNh_{STATION}": body})
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data", parameter) for parameter in parameters] or [("hourly", "data")],
        start=start,
        end=end,
        settings=Settings(cache_disable=True),
    )
    return stations_result(request, "hourly", "data", STATION).values().all().df


@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param(RUN_START, RUN_END, id="the-run"),
        pytest.param(RUN_START + dt.timedelta(hours=28), RUN_END + dt.timedelta(days=1), id="the-end-of-the-run"),
        pytest.param(dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2001, 1, 2, tzinfo=UTC), id="the-start"),
    ],
)
def test_a_window_is_judged_as_the_whole_record_is(
    monkeypatch: pytest.MonkeyPatch, start: dt.datetime, end: dt.datetime
) -> None:
    """The rows of a window are those of the whole record, values and flags."""
    whole = _values(monkeypatch, [], dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2001, 12, 31, 23, tzinfo=UTC))
    windowed = _values(monkeypatch, [], start, end)
    assert not windowed.is_empty()
    assert_frame_equal(windowed, whole.filter(pl.col("timestamp").is_between(start, end)))


def test_a_run_in_a_year_of_whole_degrees_is_not_stuck_for_the_month_around_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """April alone is in tenths, where 24 hours of one value are stuck; the year is in whole degrees, where 40 are."""
    df = _values(monkeypatch, ["temperature_air_2m"], RUN_START, RUN_END)
    assert df.height == 30
    assert df["quality_flags"].unique().to_list() == [None]


def _hours(first: dt.datetime, after: dt.datetime) -> Iterator[dt.datetime]:
    while first < after:
        yield first
        first += dt.timedelta(hours=1)


def _psv(rows: Sequence[tuple[dt.datetime, dict[str, str]]]) -> bytes:
    columns = [parameter.name_original for parameter in NoaaGhcnRequest.metadata["hourly"]["data"]]
    return ghcnh_psv(STATION, columns, [(f"{stamp:%Y-%m-%dT%H:%M:%S}", row) for stamp, row in rows])


def test_a_year_that_tells_no_step_is_judged_at_the_step_of_the_whole_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """2001 holds one run of 26 readings and nothing else: the years around it say it is read in whole degrees."""
    run = dt.datetime(2001, 6, 10, tzinfo=UTC)
    stamps = [
        *_hours(dt.datetime(2000, 1, 1, tzinfo=UTC), dt.datetime(2000, 11, 1, tzinfo=UTC)),
        *_hours(dt.datetime(2002, 3, 1, tzinfo=UTC), dt.datetime(2003, 1, 1, tzinfo=UTC)),
    ]
    rows = [(stamp, {"temperature": f"{10 + stamp.hour % 7}"}) for stamp in stamps]
    rows += [(stamp, {"temperature": "13.3"}) for stamp in _hours(run, run + dt.timedelta(hours=26))]
    df = _values(monkeypatch, ["temperature_air_2m"], run, run + dt.timedelta(days=2), body=_psv(sorted(rows)))
    assert df.height == 26
    assert df["quality_flags"].unique().to_list() == [None]


def test_the_routine_minute_is_that_of_the_whole_month(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reports of the first days, far before the window, say that :20 is the routine one of January and not :50."""
    day = dt.timedelta(days=1)
    january = dt.datetime(2001, 1, 1, tzinfo=UTC)
    reports = {20: [*_hours(january, january + 9 * day)], 50: [*_hours(january + 25 * day, january + 40 * day)]}
    reports[20] += _hours(january + 29 * day, january + 30 * day)
    rows = [
        (
            stamp.replace(minute=minute),
            {"precipitation": "1.0" if minute == 20 else "2.0", "precipitation_Report_Type": "FM15"},
        )
        for minute, stamps in reports.items()
        for stamp in stamps
    ]
    df = _values(
        monkeypatch,
        ["precipitation_amount_since_last_routine_report"],
        january + 29 * day + dt.timedelta(hours=1),
        january + 29 * day + dt.timedelta(hours=5),
        body=_psv(sorted(rows, key=lambda row: row[0])),
    )
    assert df["value"].to_list() == [1.0] * 5


def test_the_first_reading_of_a_window_is_judged_against_the_one_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A jump from a run that ends an hour before the window is a step: the run is not stuck, so it is a neighbour.

    The run is that of April, 30 hours in a year of whole degrees. Were it judged by the months around the window it
    would be stuck, and a stuck reading is no neighbour of a jump.
    """
    jump = RUN_END + dt.timedelta(hours=1)
    rows = [
        (stamp, {"temperature": f"{10 + stamp.hour % 7}" if stamp.month != 4 else f"{10 + stamp.hour % 7}.5"})
        for stamp in _hours(dt.datetime(2001, 1, 1, tzinfo=UTC), RUN_START)
    ]
    rows += [(stamp, {"temperature": "13.3"}) for stamp in _hours(RUN_START, jump)]
    rows += [(stamp, {"temperature": f"{35 + stamp.hour % 2}"}) for stamp in _hours(jump, jump + dt.timedelta(days=3))]
    rows += [
        (stamp, {"temperature": f"{10 + stamp.hour % 7}"})
        for stamp in _hours(dt.datetime(2001, 6, 1, tzinfo=UTC), dt.datetime(2002, 1, 1, tzinfo=UTC))
    ]
    df = _values(monkeypatch, ["temperature_air_2m"], jump, jump + dt.timedelta(hours=2), body=_psv(rows))
    assert df["quality_flags"].to_list() == ["suspect:step", None, None]


def test_the_series_searched_are_in_the_order_the_dataset_declares(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whichever rows were read, `metadata.search.series` lists the parameters in one order."""
    serve(monkeypatch, api, {f"GHCNh_{STATION}": _file()})
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data")], start=RUN_START, end=RUN_END, settings=Settings(cache_disable=True)
    )
    result = stations_result(request, "hourly", "data", STATION).values().all(sort="-timestamp", max_rows=10)
    assert result.search is not None
    declared = [parameter.name for parameter in NoaaGhcnRequest.metadata["hourly"]["data"]]
    listed = result.search.series["parameter"].to_list()
    assert len(listed) > 3
    assert listed == sorted(listed, key=declared.index)


@pytest.mark.parametrize(
    "parameter",
    ["temperature_air_2m", "wind_direction", "wind_speed", "precipitation_amount_since_last_routine_report"],
)
def test_one_parameter_answers_as_in_the_whole_dataset(monkeypatch: pytest.MonkeyPatch, parameter: str) -> None:
    """A parameter read alone has the values and flags it has beside the others, the calm wind among them."""
    start, end = RUN_START, RUN_END
    alone = _values(monkeypatch, [parameter], start, end)
    together = _values(monkeypatch, [], start, end).filter(pl.col("parameter") == parameter)
    assert not alone.is_empty()
    assert_frame_equal(alone, together)


def test_only_the_columns_of_what_is_read_are_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wind direction takes its codes and the speed beside it, and no other element."""
    read: list[list[str]] = []
    read_csv = pl.read_csv

    def keep(*args: object, **kwargs: object) -> pl.DataFrame:
        df = read_csv(*args, **kwargs)  # type: ignore[arg-type]
        read.append(df.columns)
        return df

    monkeypatch.setattr(api.pl, "read_csv", keep)
    _values(monkeypatch, ["wind_direction"], RUN_START, RUN_END)
    columns = [columns for columns in read if "wind_direction" in columns][-1]
    assert sorted(columns) == [
        "DATE",
        "STATION",
        "wind_direction",
        "wind_direction_Measurement_Code",
        "wind_direction_Quality_Code",
        "wind_direction_Source_Code",
        "wind_speed",
    ]


def _overfull_and_cut(body: bytes) -> bytes:
    line = body.split(b"\n")[1]
    return body + b"\n" + line + b"|1|2|3\n" + line[:30]


def _open_quote(body: bytes) -> bytes:
    head, first, rest = body.split(b"\n", 2)
    fields = first.split(b"|")
    # a column that a request for the temperature does not read
    fields[head.split(b"|").index(b"visibility")] = b'"1'
    return b"\n".join([head, b"|".join(fields), rest])


@pytest.mark.parametrize(
    "garble",
    [
        pytest.param(lambda body: body + b"\n" + body.split(b"\n")[1] + b"|1|2", id="a-line-too-long"),
        pytest.param(_overfull_and_cut, id="beside-a-cut-line"),
        # as many separators in the whole body as the header asks for, and two lines that do not hold it
        pytest.param(
            lambda body: body + b"\n" + body.split(b"\n")[1] + b"|1\n" + body.split(b"\n")[1].rsplit(b"|", 1)[0],
            id="beside-a-short-line",
        ),
    ],
)
def test_a_line_with_more_fields_than_the_header_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, garble: Callable[[bytes], bytes]
) -> None:
    """A garbled body is no file to read some columns of: it is refused, as when every column was read."""
    serve(monkeypatch, api, {f"GHCNh_{STATION}": garble(_file())})
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data", "temperature_air_2m")],
        start=RUN_START,
        end=RUN_END,
        settings=Settings(cache_disable=True),
    )
    with pytest.raises(pl.exceptions.ComputeError, match="more fields"):
        stations_result(request, "hourly", "data", STATION).values().all()


def test_a_quote_that_is_not_closed_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows after it are not left out without a word."""
    serve(monkeypatch, api, {f"GHCNh_{STATION}": _open_quote(_file())})
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data", "temperature_air_2m")],
        start=RUN_START,
        end=RUN_END,
        settings=Settings(cache_disable=True),
    )
    with pytest.raises(pl.exceptions.ComputeError):
        stations_result(request, "hourly", "data", STATION).values().all()


def test_a_direction_without_the_speed_beside_it_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that lost the wind speed would have the 0 of a calm read as a bearing."""
    body = _psv([(RUN_START, {"wind_direction": "0"})]).replace(b"|wind_speed|", b"|wind_sped|")
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="wind_speed"):
        _values(monkeypatch, ["wind_direction"], RUN_START, RUN_END, body=body)
