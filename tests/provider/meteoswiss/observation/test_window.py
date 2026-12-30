# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A window is answered from the columns and rows it needs as from the whole file (GH-4997)."""

from __future__ import annotations

import datetime as dt
import json
from io import BytesIO
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.provider.value_stubs import serve, stations_result
from wetterdienst import Settings
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationRequest, api

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

UTC = dt.UTC
HOUR = dt.timedelta(hours=1)
STEM = "ogd-smn_ber_h_historical_2000-2009.csv"
RECENT = "ogd-smn_ber_h_recent.csv"
COLUMNS = ["tre200h0", "fkl010h0", "dkl010h0", "ure200h0", "prestah0"]
JUNE = dt.datetime(2001, 6, 10, tzinfo=UTC)
# the hourly dataset needs a window: this one holds the whole record
FIRST, LAST = dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2001, 12, 31, 23, tzinfo=UTC)


def _hours(first: dt.datetime, after: dt.datetime) -> Iterator[dt.datetime]:
    while first < after:
        yield first
        first += HOUR


def _csv(rows: list[tuple[dt.datetime, list[str]]], columns: list[str] = COLUMNS) -> bytes:
    lines = [";".join(["station_abbr", "reference_timestamp", *columns])]
    lines += [";".join(["BER", f"{stamp:%d.%m.%Y %H:%M}", *cells]) for stamp, cells in rows]
    return ("\n".join(lines) + "\n").encode("windows-1252")


def _cells(temperature: str, stamp: dt.datetime, pressure: str | None = None) -> list[str]:
    speed, direction = stamp.hour % 3, "0" if stamp.hour % 3 == 0 else f"{stamp.hour * 10}"
    return [temperature, f"{speed}", direction, f"{60 + stamp.hour}", pressure or f"{950 + stamp.hour % 5}.5"]


def _record() -> bytes:
    """Give 2001 to the hour, in tenths, with runs in June that are stuck, and a spike.

    The run of the temperature has 150 readings and that of the pressure 130, where 120 are stuck.
    """
    rows = []
    for stamp in _hours(dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2002, 1, 1, tzinfo=UTC)):
        temperature = f"{10 + stamp.hour % 7}.{stamp.hour % 9 + 1}"
        if JUNE <= stamp < JUNE + 150 * HOUR:
            temperature = "13.3"
        if stamp == dt.datetime(2001, 8, 1, 12, tzinfo=UTC):
            temperature = "45.0"
        pressure = "951.3" if JUNE <= stamp < JUNE + 130 * HOUR else None
        rows.append((stamp, _cells(temperature, stamp, pressure)))
    return _csv(rows)


def _values(
    monkeypatch: pytest.MonkeyPatch,
    parameters: list[str],
    start: dt.datetime,
    end: dt.datetime,
    body: bytes | None = None,
    recent: bytes | None = None,
) -> pl.DataFrame:
    files = {STEM: body or _record()} | ({RECENT: recent} if recent else {})
    item = {"assets": {name: {"href": f"https://data.geo.admin.ch/x/{name}"} for name in files}}
    serve(monkeypatch, api, {"items/ber": json.dumps(item).encode(), **files})
    request = MeteoswissObservationRequest(
        parameters=[("hourly", "data", parameter) for parameter in parameters],
        start=start,
        end=end,
        settings=Settings(cache_disable=True),
    )
    return stations_result(request, "hourly", "data", "BER").values().all().df


ASKED = ["temperature_air_mean_2m", "wind_direction_mean", "pressure_air_site_mean"]


@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param(JUNE + 100 * HOUR, JUNE + 101 * HOUR, id="inside-the-run"),
        pytest.param(JUNE + 150 * HOUR, JUNE + 160 * HOUR, id="after-the-run"),
        pytest.param(
            dt.datetime(2001, 8, 1, 12, tzinfo=UTC), dt.datetime(2001, 8, 1, 14, tzinfo=UTC), id="from-the-spike"
        ),
        pytest.param(dt.datetime(2000, 12, 31, tzinfo=UTC), dt.datetime(2001, 1, 1, 3, tzinfo=UTC), id="at-the-start"),
    ],
)
def test_a_window_is_judged_as_the_whole_record_is(
    monkeypatch: pytest.MonkeyPatch, start: dt.datetime, end: dt.datetime
) -> None:
    """Values and flags of a window are those of the same hours of the whole record."""
    whole = _values(monkeypatch, ASKED, FIRST, LAST)
    window = _values(monkeypatch, ASKED, start, end)
    assert window.height > 0
    assert window.equals(whole.filter(pl.col("timestamp").is_between(start, end)))


def test_the_record_holds_what_the_windows_are_compared_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run is stuck, the spike a step and the 0 of a calm no direction, or the comparison above would say little."""
    df = _values(monkeypatch, ASKED, FIRST, LAST)
    flags = df["quality_flags"].drop_nulls().to_list()
    assert "suspect:stuck" in flags
    assert "suspect:step" in flags
    # a calm, every third hour, has no direction and so no row
    direction = df.filter(pl.col("parameter") == "wind_direction_mean")
    assert direction.height > 5000
    assert direction.filter(pl.col("timestamp").dt.hour() % 3 == 0).is_empty()


def _run_in_a_year_of_whole_degrees() -> bytes:
    """Give 2001 in whole degrees but for April, with a run of 30 readings there that no whole degrees are stuck at."""
    rows = []
    for stamp in _hours(dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2002, 1, 1, tzinfo=UTC)):
        temperature = f"{10 + stamp.hour % 7}" + (f".{stamp.hour % 9 + 1}" if stamp.month == 4 else "")
        if dt.datetime(2001, 4, 16, tzinfo=UTC) <= stamp < dt.datetime(2001, 4, 17, 6, tzinfo=UTC):
            temperature = "13.3"
        rows.append((stamp, _cells(temperature, stamp)))
    return _csv(rows)


def test_a_run_is_judged_at_the_step_of_its_year(monkeypatch: pytest.MonkeyPatch) -> None:
    """The month around the run is in tenths, the year in whole degrees: the run is not stuck."""
    start = dt.datetime(2001, 4, 16, tzinfo=UTC)
    df = _values(monkeypatch, ["temperature_air_mean_2m"], start, start + 30 * HOUR, _run_in_a_year_of_whole_degrees())
    assert df.height == 31
    assert df["quality_flags"].unique().to_list() == [None]


def test_a_year_that_tells_no_step_is_judged_at_the_step_of_the_whole_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """2001 holds one run of 26 readings and nothing else: the years around it say it is read in whole degrees."""
    run = dt.datetime(2001, 6, 10, tzinfo=UTC)
    stamps = [
        *_hours(dt.datetime(2000, 1, 1, tzinfo=UTC), dt.datetime(2000, 11, 1, tzinfo=UTC)),
        *_hours(dt.datetime(2002, 3, 1, tzinfo=UTC), dt.datetime(2003, 1, 1, tzinfo=UTC)),
    ]
    rows = [(stamp, _cells(f"{10 + stamp.hour % 7}", stamp)) for stamp in stamps]
    rows += [(stamp, _cells("13.3", stamp)) for stamp in _hours(run, run + 26 * HOUR)]
    df = _values(monkeypatch, ["temperature_air_mean_2m"], run, run + 48 * HOUR, _csv(sorted(rows)))
    assert df.height == 26
    assert df["quality_flags"].unique().to_list() == [None]


def test_the_first_reading_of_a_window_is_judged_against_the_one_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A jump from a run that ends an hour before the window is a step: the run is not stuck, so it is a neighbour.

    The run is that of April, 30 hours in a year of whole degrees. Were it judged by the weeks around the window it
    would be stuck, and a stuck reading is no neighbour of a jump.
    """
    first = dt.datetime(2001, 4, 16, tzinfo=UTC)
    jump = first + 30 * HOUR
    rows = []
    for stamp in _hours(dt.datetime(2001, 1, 1, tzinfo=UTC), dt.datetime(2002, 1, 1, tzinfo=UTC)):
        temperature = f"{10 + stamp.hour % 7}" + (".5" if stamp.month == 4 else "")
        if first <= stamp < jump:
            temperature = "13.3"
        elif jump <= stamp < jump + 72 * HOUR:
            temperature = f"{35 + stamp.hour % 2}"
        rows.append((stamp, _cells(temperature, stamp)))
    df = _values(monkeypatch, ["temperature_air_mean_2m"], jump, jump + 2 * HOUR, _csv(rows))
    assert df["quality_flags"].to_list() == ["suspect:step", None, None]


def test_the_series_searched_keep_the_order_of_the_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The temperature, read again for its year, stays where its column is in `metadata.search.series`."""
    item = {"assets": {STEM: {"href": f"https://data.geo.admin.ch/x/{STEM}"}}}
    serve(monkeypatch, api, {"items/ber": json.dumps(item).encode(), STEM: _run_in_a_year_of_whole_degrees()})
    start = dt.datetime(2001, 4, 16, tzinfo=UTC)
    request = MeteoswissObservationRequest(
        parameters=[("hourly", "data", parameter) for parameter in ASKED],
        start=start,
        end=start + 30 * HOUR,
        settings=Settings(cache_disable=True),
    )
    result = stations_result(request, "hourly", "data", "BER").values().all(sort="-timestamp", max_rows=10)
    assert result.search is not None
    assert result.search.series["parameter"].to_list() == ASKED


def test_a_file_that_repeats_the_stamps_does_not_hide_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The recent file has other values at April's hours: the historical ones are read, and judged by their year."""
    start = dt.datetime(2001, 4, 16, tzinfo=UTC)
    stamps = _hours(dt.datetime(2001, 4, 1, tzinfo=UTC), dt.datetime(2001, 5, 1, tzinfo=UTC))
    recent = _csv([(stamp, _cells("5.5", stamp)) for stamp in stamps])
    df = _values(
        monkeypatch,
        ["temperature_air_mean_2m"],
        start,
        start + 30 * HOUR,
        _run_in_a_year_of_whole_degrees(),
        recent,
    )
    assert df.height == 31
    assert df["quality_flags"].unique().to_list() == [None]


@pytest.mark.parametrize(
    "rewrite",
    [
        pytest.param(lambda body: body.replace(b"tre200h0", b"TRE200H0"), id="upper-case-column"),
        pytest.param(lambda body: body.replace(b";13.3;", b"; 13.3;"), id="padded-cells"),
    ],
)
def test_a_run_read_again_for_its_year_is_read_as_the_core_reads_it(
    monkeypatch: pytest.MonkeyPatch, rewrite: Callable[[bytes], bytes]
) -> None:
    """A column named in upper case and cells with a space before them are read as they are."""
    start = dt.datetime(2001, 4, 16, tzinfo=UTC)
    body = rewrite(_run_in_a_year_of_whole_degrees())
    df = _values(monkeypatch, ["temperature_air_mean_2m"], start, start + 30 * HOUR, body)
    assert df.height == 31
    assert df["quality_flags"].unique().to_list() == [None]


def test_a_cell_that_is_no_finite_number_does_not_end_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """An ``inf`` in the run is no reading, as to the core: the run around it is judged by its year."""
    start = dt.datetime(2001, 4, 16, tzinfo=UTC)
    lines = _run_in_a_year_of_whole_degrees().split(b"\n")
    at = next(number for number, line in enumerate(lines) if line.startswith(b"BER;16.04.2001 15:00;"))
    lines[at] = lines[at].replace(b";13.3;", b";inf;")
    df = _values(monkeypatch, ["temperature_air_mean_2m"], start, start + 30 * HOUR, b"\n".join(lines))
    assert df.height == 30
    assert df["quality_flags"].unique().to_list() == [None]


def test_an_outage_page_as_the_only_file_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """It is no file without readings."""
    page = b"<html>\n<body>maintenance</body>\n</html>\n"
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="reference_timestamp"):
        _values(monkeypatch, ["temperature_air_mean_2m"], JUNE, JUNE + HOUR, page)


def test_a_run_of_readings_hours_apart_is_seen_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run of 40 readings, one every four hours, is stuck to its end: the two days beside it hold only 13."""
    first = dt.datetime(2001, 6, 1, tzinfo=UTC)
    run = [first + 4 * number * HOUR for number in range(40)]
    rows = [(stamp, _cells(f"{10 + stamp.hour % 7}.5", stamp)) for stamp in _hours(FIRST, first)]
    rows += [(stamp, _cells("13.3", stamp)) for stamp in run]
    df = _values(monkeypatch, ["temperature_air_mean_2m"], run[-1], run[-1] + HOUR, _csv(rows))
    assert df["quality_flags"].to_list() == ["suspect:stuck"]


def test_only_the_columns_and_rows_of_what_is_read_are_reshaped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wind direction takes its column and the speed beside it, and the weeks around the window."""
    read, reshaped = [], []
    read_csv, unpivot = pl.read_csv, api.unpivot_with_raw

    def recording_read_csv(*args: object, **kwargs: object) -> pl.DataFrame:
        frame = read_csv(*args, **kwargs)
        if kwargs.get("n_rows") is None:
            read.append(frame.columns)
        return frame

    def recording_unpivot(df: pl.DataFrame, **kwargs: object) -> pl.DataFrame:
        reshaped.append(df.height)
        return unpivot(df, **kwargs)

    monkeypatch.setattr(api.pl, "read_csv", recording_read_csv)
    monkeypatch.setattr(api, "unpivot_with_raw", recording_unpivot)
    df = _values(monkeypatch, ["wind_direction_mean"], JUNE, JUNE + HOUR)
    assert df["value"].to_list() == [10.0]
    assert read == [["reference_timestamp", "fkl010h0", "dkl010h0"]]
    assert max(reshaped) < 24 * 60


def _overfull(body: bytes) -> bytes:
    return body + body.split(b"\n")[1] + b";1\n"


def _overfull_beside_a_short_one(body: bytes) -> bytes:
    return _overfull(body) + body.split(b"\n")[1].rsplit(b";", 1)[0]


@pytest.mark.parametrize("damage", [_overfull, _overfull_beside_a_short_one])
def test_a_line_with_more_fields_than_the_header_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, damage: Callable[[bytes], bytes]
) -> None:
    """A garbled file fails as before, though the column that runs over is not read."""
    with pytest.raises(pl.exceptions.ComputeError, match="more fields"):
        _values(monkeypatch, ["temperature_air_mean_2m"], JUNE, JUNE + HOUR, damage(_record()))


def test_a_quote_that_is_not_closed_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Quotes are left to the read of every column, and one that is not closed fails as before."""
    lines = _record().split(b"\n")
    # before the last value, of a column that is not read
    lines[100] = b';"'.join(lines[100].rsplit(b";", 1))
    with pytest.raises(pl.exceptions.ComputeError):
        _values(monkeypatch, ["temperature_air_mean_2m"], JUNE, JUNE + HOUR, b"\n".join(lines))


def test_the_header_is_read_without_guessing_the_types_of_the_lines() -> None:
    """The oldest supported polars guesses them for a read of no rows too, and refuses a later decimal (GH-4997)."""
    lines = ["station_abbr;reference_timestamp;tre200h0", *["SMA;01.01.2020 00:00;1"] * 200]
    content = BytesIO("\n".join([*lines, "SMA;02.01.2020 00:00;1.5", ""]).encode("windows-1252"))
    assert api._columns(content, ["tre200h0"]) == ["reference_timestamp", "tre200h0"]  # noqa: SLF001
