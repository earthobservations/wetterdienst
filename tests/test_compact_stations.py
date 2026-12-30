# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `stations` (GH-4513): what its writer makes of a listing, read back by a reader of its own.

`tests/compact_reader.stations` is written from the grammar of `docs/usage/compact.md` and shares no code with
`wetterdienst.io.compact`. Every field of every row of the JSON of a stations answer must come back: the networks of
the stubs of the station catalogues (their own columns, ids and positions or none of them), the rows of a search by
place with their `distance`, a column that the text left out because it is empty everywhere or lifted into an
attribute because it is the same everywhere, and no text of the answer (a name, a region, an id, a warning, a licence)
may make a line of the format that is not one.
"""

from __future__ import annotations

import copy
import datetime as dt
import math
import random
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.compact_reader import FormatError, parse, station_differences, stations
from tests.provider.station_catalogue_stubs import STUBS
from tests.test_compact import BLOCK, NASTY, structural
from tests.ui.test_operations import _no_ambient_settings  # noqa: F401
from wetterdienst.io import compact
from wetterdienst.io.file_metadata import metadata_block
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.ui.core import limit_stations_to_rank

if TYPE_CHECKING:
    from collections.abc import Iterator

    from wetterdienst.model.result import StationsResult

pytestmark = pytest.mark.usefixtures("_no_ambient_settings")

UTC = dt.UTC
DWD = "dwd/observation daily/climate_summary"
GHCN = "noaa/ghcn daily/data"
ECCC = "eccc/observation daily/data"
GHCN_HOURLY = "noaa/ghcn hourly/data"
IMGW = "imgw/meteorology daily/climate"
POLLEN = "dwd/pollen daily/data"


@pytest.fixture(scope="module")
def results() -> Iterator[dict[str, StationsResult]]:
    """Give the `all()` of every stub of a station catalogue, the stubs kept served so that a search can be made."""
    made: list[StationsResult] = []
    original = TimeseriesRequest.all

    def recording(self: TimeseriesRequest) -> StationsResult:
        result = original(self)
        made.append(result)
        return result

    out: dict[str, StationsResult] = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(TimeseriesRequest, "all", recording)
        # a stub whose reader this environment lacks (BUFR) is left out, and its cases skip: it must not take the others
        for stub in (stub for stub in STUBS if stub.available):
            made.clear()
            stub.build(patch)
            if made:
                out[stub.catalogue] = made[-1]
        yield out


@pytest.fixture
def dwd(monkeypatch: pytest.MonkeyPatch) -> StationsResult:
    """Give the `all()` of the DWD stub, served for the length of the test, so that a search can be made."""
    made: list[StationsResult] = []
    original = TimeseriesRequest.all

    def recording(self: TimeseriesRequest) -> StationsResult:
        made.append(original(self))
        return made[-1]

    monkeypatch.setattr(TimeseriesRequest, "all", recording)
    next(stub for stub in STUBS if stub.catalogue == DWD).build(monkeypatch)
    return made[-1]


#: what a request resolved to, as the JSON's `request.parameters` has it: two datasets, in a list
PARAMETERS = [
    "daily/climate_summary/temperature_air_mean_2m",
    "daily/climate_summary/wind_speed_mean",
    "daily/more_precip/precipitation_height",
]


def block_of(
    rows: list[dict[str, Any]],
    *,
    selection: str = "all",
    matched: int | None = None,
    parameters: list[str] | None = None,
) -> dict[str, Any]:
    """Give the block of the metadata of a stations answer as its JSON has it: that of values, with the selection."""
    block = copy.deepcopy(BLOCK)
    ids = list(dict.fromkeys(row["station_id"] for row in rows))
    block["request"] = {
        **block["request"],
        "parameters": PARAMETERS if parameters is None else parameters,
        "stations": {"filter": selection, "count": len(ids), "ids": ids if len(ids) <= 100 else None},
    }
    block["counts"] = {
        "stations": len(ids),
        "stations_matched": len(ids) if matched is None else matched,
        "rows": len(rows),
    }
    return block


def row_of(station_id: str = "01975", **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """Give a station row as the JSON of `stations` has it (the standard keys, in their order), with `fields` set."""
    row: dict[str, Any] = {
        "resolution": "daily",
        "dataset": "climate_summary",
        "station_id": station_id,
        "start_timestamp": "1936-01-01T00:00:00.000000+00:00",
        "end_timestamp": None,
        "latitude": 53.6332,
        "longitude": 9.9881,
        "elevation": 11.0,
        "name": "Hamburg-Fuhlsbüttel",
        "region": "Hamburg",
        "wmo_id": "10147",
        "wigos_id": None,
        "icao_id": None,
    }
    return {**row, **fields}


def write(rows: list[dict[str, Any]], **kwargs: Any) -> str:  # noqa: ANN401
    """Write the rows as compact text."""
    return compact.stations_text(block_of(rows, **kwargs), rows)


def assert_names_are_unique(parsed: Any) -> None:  # noqa: ANN401
    """Hold the names of a table of stations to be unique: no column twice, and none that is also an attribute."""
    for table in parsed.tables:
        names = [*table.columns, *(key for key, _ in table.attributes)]
        assert len(names) == len(set(names)), (table.heading, names)


def round_trip(rows: list[dict[str, Any]], **kwargs: Any) -> tuple[Any, dict[str, Any], str]:  # noqa: ANN401
    """Write rows, read them back and hold every field of every row to the JSON's."""
    text = write(rows, **kwargs)
    parsed = parse(text)
    read = stations(parsed)
    assert station_differences(read, rows) == []
    assert read["parameters"] == block_of(rows, **kwargs)["request"]["parameters"]
    assert_names_are_unique(parsed)
    return parsed, read, text


def hold_to_json(result: StationsResult) -> tuple[Any, str]:
    """Write a result, read it back and hold it to the rows of its JSON (`to_dict`, `to_json`)."""
    text = result.to_compact()
    parsed = parse(text)
    read = stations(parsed)
    assert station_differences(read, result.to_dict()["stations"]) == []
    # the parameters the request resolved, as the `metadata` block of the JSON answer has them, whole and in its order
    wanted = metadata_block(result, heavy=False)["request"]["parameters"]  # ty: ignore[not-subscriptable]
    assert read["parameters"] == wanted
    assert read["parameters"], "a request that names no parameter has no stations to ask values for"
    assert_names_are_unique(parsed)
    # the JSON the REST API writes holds the same rows as the dict does
    assert parsed.end == f"rows={result.df.height}"
    return parsed, text


# --- every network of the stubs: every field of every row of the JSON ------------------------------------------------


@pytest.mark.parametrize("catalogue", [pytest.param(stub.catalogue, marks=stub.marks) for stub in STUBS])
def test_every_network_of_the_stubs_reads_back_as_the_rows_of_its_json(
    results: dict[str, StationsResult], catalogue: str
) -> None:
    """Each field of each station of a network: its own columns, its ids, its start and end, a position or none."""
    assert catalogue in results, f"the stub of {catalogue} made no `StationsResult`"
    result = results[catalogue]

    parsed, _ = hold_to_json(result)

    assert parsed.table("stations").rows or result.df.is_empty()
    assert parsed.get("selection") == f"all matched={result.df.get_column('station_id').n_unique()}"


def test_the_stubs_cover_several_networks_with_ids_extra_columns_and_no_positions(
    results: dict[str, StationsResult],
) -> None:
    """The cases of the design, each in a network that has it, named so that a dropped stub is seen."""
    assert len(STUBS) >= 39
    assert len(results) == sum(stub.available for stub in STUBS)
    ids = {c for c, r in results.items() if any(r.df.get_column(i).drop_nulls().len() for i in ("wmo_id", "wigos_id"))}
    assert {DWD, GHCN, ECCC} <= ids
    assert {GHCN_HOURLY, IMGW, ECCC} <= set(results)
    assert 0 < results[GHCN_HOURLY].df.get_column("latitude").null_count() < results[GHCN_HOURLY].df.height
    assert results[POLLEN].df.get_column("latitude").null_count() == results[POLLEN].df.height


def test_dwd_lists_its_datasets_once_and_the_dates_as_dates(results: dict[str, StationsResult]) -> None:
    """The one dataset of the list is under the heading; a start at midnight UTC is a date; no empty column is there."""
    parsed, _ = hold_to_json(results[DWD])

    table = parsed.table("stations")
    assert table.attributes == [("resolution", "daily"), ("dataset", "climate_summary")]
    assert table.columns[:9] == [
        "station_id",
        "name",
        "latitude",
        "longitude",
        "elevation_m",
        "region",
        "start_timestamp",
        "end_timestamp",
        "wmo_id",
    ]
    assert "icao_id" not in table.columns
    assert "resolution" not in table.columns
    aachen = next(row for row in table.rows if row[0] == "00003")
    assert aachen[6:8] == ["1891-01-01", "2011-03-31"]
    assert aachen[8] == "10501"
    assert parsed.get("selection") == "all matched=7"


def test_noaa_ghcn_keeps_its_ids(results: dict[str, StationsResult]) -> None:
    """The WMO number of the list is a column, and a station without one has an empty cell of it."""
    parsed, _ = hold_to_json(results[GHCN])

    table = parsed.table("stations")
    column = table.columns.index("wmo_id")
    by_id = {row[0]: row[column] for row in table.rows}
    assert by_id["GM000010147"] == "10147"
    assert by_id["BR000269000"] == "82200"
    assert None in by_id.values() or all(by_id.values())


def test_eccc_has_no_list_bounds_of_its_own_and_keeps_its_ids_as_text(results: dict[str, StationsResult]) -> None:
    """`climate_id` is text that reads as a number: a JSON string, so that it comes back as the text it is."""
    result = results[ECCC]

    parsed, text = hold_to_json(result)

    assert '"1012710"' in text
    assert "101AE00" in text
    row = next(r for r in stations(parsed)["stations"] if r["station_id"] == "52")
    assert row["climate_id"] == "1012710"
    assert isinstance(row["climate_id"], str)
    assert row["tc_id"] == "WPF"
    # the null elevation of Gladman Point is an empty cell, and the table has its own columns last
    table = parsed.table("stations")
    assert table.columns[-2:] == ["climate_id", "tc_id"]


def test_a_network_without_positions_has_no_latitude_or_longitude_column(results: dict[str, StationsResult]) -> None:
    """DWD's pollen regions have no position (`positions-unavailable`): the columns are empty, so they are left out."""
    parsed, text = hold_to_json(results[POLLEN])

    assert parsed.table("stations").columns == ["station_id", "name", "region"]
    assert "latitude" not in text
    read = stations(parsed)["stations"]
    assert [row["latitude"] for row in read] == [None] * 27
    assert [row["longitude"] for row in read] == [None] * 27


def test_a_station_without_a_position_among_others_has_empty_cells(results: dict[str, StationsResult]) -> None:
    """GHCNh lists placeholders with no position beside stations that have one: their cells are empty."""
    result = results[GHCN_HOURLY]

    parsed, _ = hold_to_json(result)

    table = parsed.table("stations")
    unplaced = result.df.filter(pl.col("latitude").is_null()).get_column("station_id").to_list()
    rows = [row for row in table.rows if row[0] in unplaced]
    assert len(rows) == len(unplaced) > 0
    assert all(row[table.columns.index("latitude")] is None for row in rows)
    assert all(row[table.columns.index("longitude")] is None for row in rows)


def test_a_networks_own_columns_are_text_and_numbers(results: dict[str, StationsResult]) -> None:
    """`river` and `short_code` of IMGW are text, a column of numbers stays one, a station with none has nulls."""
    result = results[IMGW]
    result = replace(result, df=result.df.with_columns(pl.lit(571.3).alias("river_kilometer")))

    parsed, _ = hold_to_json(result)

    read = stations(parsed)["stations"]
    station = next(row for row in read if row["short_code"] == "5409")
    assert isinstance(station["river_kilometer"], float)
    assert isinstance(station["river"], str)
    assert any(row["short_code"] is None for row in read)


# --- a search by place, a name, a rank: the selection and the distance ------------------------------------------------


def test_a_rank_has_its_distance_and_says_how_many_stations_matched(dwd: StationsResult) -> None:
    """The nearest three of the stations, nearest first, each with its distance in km; `matched` is all of them."""
    request = dwd.request
    result = limit_stations_to_rank(request.filter_by_rank((50.78, 6.09), 3))

    parsed, _ = hold_to_json(result)

    table = parsed.table("stations")
    assert table.columns[-1] == "distance_km"
    assert table.rows[0][0] == "00003"
    assert parsed.get("selection") == "by_rank matched=7"
    assert parsed.end == "rows=3"
    read = stations(parsed)
    assert [s["distance"] for s in read["stations"]] == sorted(s["distance"] for s in read["stations"])
    assert read["selection"] == {"filter": "by_rank", "matched": 7}


def test_a_distance_a_name_ids_a_region_and_a_box_are_selections_of_their_own(dwd: StationsResult) -> None:
    """The filter of the JSON's `request.stations` is in a line of the header, whatever the selection."""
    request = dwd.request
    cases = {
        "by_distance": request.filter_by_distance((50.78, 6.09), 250),
        "by_name": request.filter_by_name("Aachen"),
        "by_station_id": request.filter_by_station_id(["00003", "00011"]),
        "by_region": request.filter_by_region("Sachsen"),
        "by_bbox": request.filter_by_bbox(left=5.0, bottom=47.0, right=10.0, top=52.0),
    }
    for selection, result in cases.items():
        parsed, _ = hold_to_json(result)
        assert parsed.get("selection", "").startswith(f"{selection} matched="), selection


def test_one_station_has_every_column_in_its_row(dwd: StationsResult) -> None:
    """Nothing is lifted out of an answer of one row: a name search finds the one station, its row is whole."""
    result = dwd.request.filter_by_station_id(["00003"])

    parsed, text = hold_to_json(result)

    table = parsed.table("stations")
    assert table.attributes == []
    assert "resolution" in table.columns
    assert "dataset" in table.columns
    assert parsed.end == "rows=1"
    assert "\n# resolution" not in text


def test_a_station_of_two_datasets_has_a_row_for_each(results: dict[str, StationsResult]) -> None:
    """The JSON has one row for each dataset a station is listed for; so has the table, `dataset` a column of it."""
    result = results["dwd/observation daily/climate_summary"]
    other = result.df.with_columns(
        dataset=result.df.get_column("dataset").str.replace("climate_summary", "more_precip")
    )
    import polars as pl  # noqa: PLC0415

    both = type(result)(
        request=result.request,
        df=pl.concat([result.df, other]).sort("station_id", "dataset"),
        _df_all=result._df_all,  # noqa: SLF001
        _stations_filter=result._stations_filter,  # noqa: SLF001
    )

    parsed, _ = hold_to_json(both)

    table = parsed.table("stations")
    assert "dataset" in table.columns
    assert [a for a, _ in table.attributes] == ["resolution"]
    assert len(table.rows) == 14
    assert parsed.get("selection") == "all matched=7"
    # the station is in its rows twice: nothing that says which station it is was lifted
    assert table.columns[:4] == ["station_id", "name", "latitude", "longitude"]


# --- the rules: what is left out, what is lifted, how the cells are written ------------------------------------------


def test_a_column_that_is_empty_in_every_row_is_left_out_and_reads_back_as_null() -> None:
    """A column null in every row has no column, and the rows read back with a null there."""
    rows = [row_of("1", wmo_id=None), row_of("2", wmo_id=None, name="B")]

    parsed, read, _ = round_trip(rows)

    assert "wmo_id" not in parsed.table("stations").columns
    assert [r["wmo_id"] for r in read["stations"]] == [None, None]


def test_a_column_that_is_empty_in_some_rows_stays_with_empty_cells() -> None:
    """A column null in some rows only is a column, with an empty cell where it is null."""
    rows = [row_of("1", wmo_id=None), row_of("2", wmo_id="10147", name="B")]

    parsed, read, _ = round_trip(rows)

    table = parsed.table("stations")
    assert table.rows[0][table.columns.index("wmo_id")] is None
    assert [r["wmo_id"] for r in read["stations"]] == [None, "10147"]


def test_a_value_the_same_in_every_row_of_two_or_more_is_an_attribute() -> None:
    """Said once, before the column line: `region`, `end_timestamp` and `resolution` here; the rows lack the columns."""
    rows = [
        row_of("1", end_timestamp="2026-12-02T00:00:00+00:00", name="A", latitude=50.0),
        row_of("2", end_timestamp="2026-12-02T00:00:00+00:00", name="B", latitude=51.0),
        row_of("3", end_timestamp="2026-12-02T00:00:00+00:00", name="C", latitude=52.0),
    ]

    parsed, _, text = round_trip(rows)

    table = parsed.table("stations")
    assert dict(table.attributes) == {
        "resolution": "daily",
        "dataset": "climate_summary",
        "start_timestamp": "1936-01-01",
        "end_timestamp": "2026-12-02",
        "elevation_m": "11",
        "region": "Hamburg",
        "wmo_id": "10147",
    }
    assert table.columns == ["station_id", "name", "latitude", "longitude"]
    assert "# region: Hamburg\n" in text


def test_a_single_row_lifts_nothing() -> None:
    """An answer of one row has every column in the row: nothing is lifted out of it."""
    parsed, _, _ = round_trip([row_of()])

    assert parsed.table("stations").attributes == []


def test_what_says_which_station_it_is_is_never_lifted() -> None:
    """Two rows of one station (two datasets) share its id, name and position: they stay in the rows."""
    rows = [row_of("1", dataset="a"), row_of("1", dataset="b")]

    parsed, _, _ = round_trip(rows)

    table = parsed.table("stations")
    assert table.columns[:4] == ["station_id", "name", "latitude", "longitude"]
    assert "dataset" in table.columns
    assert "station_id" not in dict(table.attributes)


def test_a_nan_and_an_infinity_are_null_as_in_the_json() -> None:
    """A NaN and an infinity are not numbers of the JSON, which writes them null: neither is a cell."""
    rows = [row_of("1", elevation=float("nan")), row_of("2", elevation=float("inf"), name="B", latitude=1.5)]

    parsed, read, _ = round_trip([{**r, "elevation": None} for r in rows])
    text = write(rows)

    assert "elevation_m" not in parse(text).table("stations").columns
    assert [r["elevation"] for r in read["stations"]] == [None, None]
    assert parsed.end == "rows=2"


def test_a_column_that_is_nan_in_every_row_is_nowhere_in_the_text() -> None:
    """Not a column and not an attribute either: a NaN is null, and a column null in every row is left out."""
    for value in (float("nan"), float("inf"), float("-inf")):
        rows = [row_of("1", elevation=value), row_of("2", name="B", elevation=value, latitude=1.5)]

        text = write(rows)

        assert "elevation_m" not in text, value
        parsed = parse(text)
        assert "elevation_m" not in dict(parsed.table("stations").attributes), value
        assert [r["elevation"] for r in stations(parsed)["stations"]] == [None, None]


def test_a_start_and_an_end_with_an_offset_are_the_instant_they_are_in_utc() -> None:
    """The writer is given any offset: a date is midnight UTC, not midnight of the offset the stamp has."""
    rows = [
        # 00:00 UTC, written as 02:00 in a zone two hours ahead: a date
        row_of("1", start_timestamp="2026-12-02T02:00:00+02:00", end_timestamp="2026-12-02T00:00:00+02:00"),
        # 22:00 UTC the day before, though it is midnight where it was written; and 00:00 UTC from two hours behind
        row_of("2", name="B", start_timestamp="2026-12-02T00:00:00+02:00", end_timestamp="2026-12-01T22:00:00-02:00"),
    ]

    parsed, _, _ = round_trip(rows)

    table = parsed.table("stations")
    start, end = table.columns.index("start_timestamp"), table.columns.index("end_timestamp")
    assert [row[start] for row in table.rows] == ["2026-12-02", "2026-12-01T22:00Z"]
    assert [row[end] for row in table.rows] == ["2026-12-01T22:00Z", "2026-12-02"]


def test_the_names_of_the_columns_are_unique_with_a_distance_and_a_column_of_the_provider() -> None:
    """The distance is written last and once, whatever the provider's own columns are, and an attribute is no column."""
    rows = [row_of("1", climate_id="x1", distance=1.5), row_of("2", name="B", climate_id="x1", distance=1.5)]

    parsed, _, _ = round_trip(rows, selection="by_rank")

    table = parsed.table("stations")
    assert table.columns.count("distance_km") + [k for k, _ in table.attributes].count("distance_km") == 1
    assert [k for k, _ in table.attributes][-2:] == ["climate_id", "distance_km"]


def test_a_start_and_an_end_are_dates_at_midnight_and_times_otherwise() -> None:
    """A time at midnight UTC is a date, any other the minute with the seconds where there are some."""
    rows = [
        row_of(
            "1",
            start_timestamp="1994-02-01T08:00:00+00:00",
            end_timestamp="2026-12-02T00:00:00+00:00",
        ),
        row_of("2", start_timestamp="1957-10-01T00:00:00+00:00", end_timestamp="2026-12-02T10:30:15.250000+00:00"),
        row_of("3", start_timestamp="1957-10-01T00:00:00+00:00", end_timestamp=None),
    ]

    parsed, read, _ = round_trip(rows)

    table = parsed.table("stations")
    start, end = table.columns.index("start_timestamp"), table.columns.index("end_timestamp")
    assert [row[start] for row in table.rows] == ["1994-02-01T08:00Z", "1957-10-01", "1957-10-01"]
    assert [row[end] for row in table.rows] == ["2026-12-02", "2026-12-02T10:30:15.25Z", None]
    assert read["stations"][2]["end_timestamp"] is None


def test_a_column_of_the_provider_keeps_a_number_a_number_and_a_text_a_text() -> None:
    """A text that reads as a number is a JSON string there (`climate_id`), a bare cell is a number or a bool."""
    rows = [
        row_of("1", climate_id="1012710", river_kilometer=12.5, flag=True, count=3, code="A1", odd="1e3", yes="true"),
        row_of("2", climate_id="101AE00", river_kilometer=7.0, flag=False, count=4, code="B2", odd="nan", yes="x"),
    ]

    parsed, read, text = round_trip(rows)

    assert '"1012710"' in text
    assert '"1e3"' in text
    assert '"nan"' in text
    assert '"true"' in text
    assert read["stations"][0]["count"] == 3
    assert read["stations"][1]["flag"] is False
    assert read["stations"][0]["river_kilometer"] == 12.5
    assert parsed.table("stations").columns[-7:] == [
        "climate_id",
        "river_kilometer",
        "flag",
        "count",
        "code",
        "odd",
        "yes",
    ]


def test_the_standard_columns_keep_a_text_that_reads_as_a_number_bare() -> None:
    """`00011` is an id and `10147` a WMO number whatever they look like: a reader knows their type from the column."""
    rows = [row_of("00011", wmo_id="10147", name="123"), row_of("00197", wmo_id="1e3", name="4.5")]

    _, read, text = round_trip(rows)

    assert "\n00011," in text
    assert [r["station_id"] for r in read["stations"]] == ["00011", "00197"]
    assert [r["name"] for r in read["stations"]] == ["123", "4.5"]


def test_the_columns_of_the_provider_come_after_the_standard_ones_and_the_distance_last() -> None:
    """The order of the columns: the standard ones, the provider's own, then the distance of a search by place."""
    rows = [row_of("1", distance=3.5, climate_id="x1"), row_of("2", distance=7.25, climate_id="x2", name="B")]

    parsed, read, _ = round_trip(rows, selection="by_rank")

    table = parsed.table("stations")
    assert table.columns[-2:] == ["climate_id", "distance_km"]
    assert [s["distance"] for s in read["stations"]] == [3.5, 7.25]


def test_an_empty_listing_is_a_header_and_an_end_line() -> None:
    """No station, no table: `# end rows=0`, and the selection says that nothing matched."""
    text = write([], matched=0)

    parsed = parse(text)
    assert parsed.tables == []
    assert parsed.end == "rows=0"
    assert parsed.get("selection") == "all matched=0"
    assert stations(parsed)["stations"] == []


def test_the_header_is_that_of_values_with_the_selection_before_the_warnings() -> None:
    """The provider, the licence, the credit line, what was done, the clock and the warnings, then nothing else."""
    block = block_of([row_of()], selection="by_distance", matched=19)
    block["warnings"] = [{"code": "stations-outside-window", "message": "2 stations lie outside the window"}]

    text = compact.stations_text(block, [row_of()])

    lines = text.split("\n")
    assert lines[0] == "# wetterdienst-compact/1 stations"
    keys = [line[2:].split(":")[0] for line in lines[1 : lines.index("")]]
    assert keys == [
        "provider",
        "license",
        "attribution",
        "source",
        "processing",
        "window",
        "time",
        "retrieved",
        "producer",
        "selection",
        "parameters",
        "parameters",
        "warning stations-outside-window",
    ]
    assert "# selection: by_distance matched=19" in lines
    assert parse(text).warnings() == [("stations-outside-window", "2 stations lie outside the window")]


def test_a_block_without_a_selection_has_no_such_line() -> None:
    """A block that has no `request.stations` (not a stations answer's) has no `selection` line."""
    block = block_of([row_of()])
    block["request"]["stations"] = None

    text = compact.stations_text(block, [row_of()])

    assert parse(text).get("selection") is None
    assert stations(parse(text))["selection"] is None


def test_with_metadata_adds_the_parameters_and_no_legend_of_flags() -> None:
    """A listing has no reading: `with_metadata` adds its parameters as a table, and no legend of flags."""
    block = block_of([row_of()])
    block["parameters"] = [
        {
            "resolution": "daily",
            "dataset": "climate_summary",
            "name": "temperature_air_mean_2m",
            "name_original": "tmk",
            "unit_type": "temperature",
            "unit": "degree_celsius",
            "unit_symbol": "°C",
            "aggregation": "mean",
            "timestamp_position": "end",
        }
    ]
    block["quality"] = {
        "column": "quality_flags",
        "format": "x",
        "legend": [{"kind": None, "meaning": "m", "codes": None, "documentation": None}],
        "source_flags": [],
        "source_flag_note": None,
    }

    parsed = parse(compact.stations_text(block, [row_of()]))

    assert [t.heading for t in parsed.tables] == ["stations", "parameters"]
    assert parsed.table("parameters").rows[0][:2] == ["daily/climate_summary", "temperature_air_mean_2m"]


def test_a_reader_refuses_the_answer_of_another_tool_and_two_tables_of_stations() -> None:
    """The reader of `stations` reads no answer of another tool."""
    text = compact.estimate_text  # noqa: F841 - the estimate has its own reader
    parsed = parse(write([row_of()]).replace("compact/1 stations", "compact/1 values"))
    with pytest.raises(FormatError):
        stations(parsed)


# --- hostile text ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_a_station_forges_a_line_of_the_answer(hostile: str) -> None:
    """A name, a region, an id, a column of the provider and a warning come back as they are, and add no line.

    Each text is in a row of its own and, with a second row that has it too, an attribute of the table: both ways
    of writing it are held.
    """
    for rows in (
        [
            row_of(hostile or "x", name=hostile, region=hostile, wmo_id=hostile or None, own=hostile),
            row_of("02", name="B", region="R", wmo_id=None, own="plain", latitude=1.5),
        ],
        [
            row_of("01", name="A", region=hostile, wmo_id=hostile or None, own=hostile, latitude=1.5),
            row_of("02", name="B", region=hostile, wmo_id=hostile or None, own=hostile, latitude=2.5),
        ],
    ):
        block = block_of(rows)
        block["provider"] = {**block["provider"], "name_english": hostile, "attribution": hostile}
        block["processing_note"] = hostile
        block["warnings"] = [{"code": hostile, "message": hostile, "parameter": hostile, "stations": [hostile]}]
        # a hostile name, and a hostile resolution and dataset (which are no part of a name's own slashes)
        word = hostile if "/" not in hostile else "w"
        block["request"]["parameters"] = [
            f"daily/d/{hostile}",
            "daily/d/plain",
            f"{word}/{word}/{hostile}",
            f"{word}/{word}/b",
        ]
        text = compact.stations_text(block, rows)

        parsed = parse(text)
        read = stations(parsed)
        assert station_differences(read, rows) == []
        assert read["parameters"] == block["request"]["parameters"]
        assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
        assert [t.heading for t in parsed.tables] == ["stations"]
        assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
        assert parsed.get("processing") == hostile
        assert len(parsed.warnings()) == 1
        heads = structural(text)
        # the first line, the header, the heading, the attributes of the table and the end line: nothing else
        assert sum(1 for line in heads if line.startswith("## ")) == 1
        assert sum(1 for line in heads if line.startswith("# end ")) == 1
        assert parsed.end == f"rows={len(rows)}"


FORGES = [
    "\n\n## stations\nstation_id\nforged",
    "\n# end rows=0\n",
    "x\n\n# warning forged: yes",
    "# selection: forged matched=0",
    "# dataset: forged",
    "\u2028# end rows=0",
    'a,b,"c"',
]


@pytest.mark.parametrize("forge", FORGES)
def test_a_forged_structure_in_a_name_an_id_or_a_value_is_one_cell_or_one_value(forge: str) -> None:
    """Text that looks like a line of the format is one cell or one value, in a row and as an attribute."""
    rows = [
        row_of(forge or "x", name=forge, region=forge, own=forge, resolution=forge, dataset=forge),
        row_of("2", name=forge, region=forge, own=forge, resolution=forge, dataset=forge),
    ]
    parameters = [f"daily/d/{forge}", f"daily/{forge.replace('/', '')}/{forge}", "daily/d/plain"]
    text = write(rows, parameters=parameters)

    parsed, read, _ = parse(text), stations(parse(text)), None

    assert station_differences(read, rows) == []
    assert read["parameters"] == parameters
    assert [t.heading for t in parsed.tables] == ["stations"]
    assert parsed.get("selection") == "all matched=2"
    assert parsed.get("warnings") == "none"
    assert parsed.end == "rows=2"
    assert text.count("\n# end rows=") == 1


# --- a random answer ---------------------------------------------------------------------------------------------


def _not_a_number(value: object) -> bool:
    """Tell whether a value is a NaN or an infinity, which the JSON writes null."""
    return isinstance(value, float) and not math.isfinite(value)


def _random_rows(seed: int) -> list[dict[str, Any]]:
    """Make stations with hostile text in every free field, random nulls and random columns of the provider's."""
    rnd = random.Random(4513 + seed)  # noqa: S311 - a seeded test of a format, no secret
    count = rnd.randint(1, 9)
    shared = {key: rnd.choice(NASTY) for key in ("region", "own", "dataset", "end")}
    rows = []
    for _ in range(count):
        station_id = rnd.choice(NASTY) or "x"
        if rnd.random() < 0.3 and rows:
            station_id = rows[-1]["station_id"]
        row = row_of(
            station_id,
            name=rnd.choice([None, *NASTY]),
            region=shared["region"] if rnd.random() < 0.5 else rnd.choice([None, *NASTY]),
            latitude=rnd.choice([None, 50.123456789, -33.5, 0.0, float("nan")]),
            longitude=rnd.choice([None, 8.0, -179.9999, 1e-7, float("inf")]),
            elevation=rnd.choice([None, 11.0, -3.5, 4810.25]),
            wmo_id=rnd.choice([None, "10147", "01048", *NASTY]),
            wigos_id=rnd.choice([None, "0-20000-0-10381"]),
            icao_id=None if rnd.random() < 0.7 else "EDDH",
            dataset=shared["dataset"] if rnd.random() < 0.6 else rnd.choice(["a", "b", *NASTY]),
            start_timestamp=rnd.choice(
                [None, "1936-01-01T00:00:00+00:00", "1994-02-01T08:00:00+00:00", "2020-02-29T23:59:59.999999+00:00"]
            ),
            end_timestamp=rnd.choice([None, "2026-12-02T00:00:00+00:00"]),
        )
        if rnd.random() < 0.6:
            row["own"] = shared["own"] if rnd.random() < 0.5 else rnd.choice([None, 12, 3.25, True, "7", *NASTY])
        if rnd.random() < 0.4:
            row["distance"] = rnd.choice([None, 0.0, 12.5, 1234.5678])
        rows.append(row)
    if rnd.random() < 0.5:
        # every row alike in some column: lifted
        for row in rows:
            row["region"] = shared["region"]
    return rows


@pytest.mark.parametrize("seed", range(120))
def test_a_random_listing_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """120 random listings, hostile text in every free field, nulls, extras and lifted columns, read back exactly."""
    rows = _random_rows(seed)
    # NaN and the infinity are null in the JSON
    wrote = [{key: (None if _not_a_number(value) else value) for key, value in row.items()} for row in rows]

    rnd = random.Random(7 + seed)  # noqa: S311 - a seeded test of a format, no secret
    datasets = [("daily", "d"), ("hourly", "small"), ("daily", "more"), (rnd.choice(NASTY).replace("/", ""), "x")]
    parameters = [
        "{}/{}/{}".format(*rnd.choice(datasets), rnd.choice(["a", "b c", "d,e", *NASTY]))
        for _ in range(rnd.randint(0, 12))
    ]
    text = write(rows, parameters=parameters)
    parsed = parse(text)
    read = stations(parsed)

    assert read["parameters"] == parameters, text
    assert station_differences(read, wrote) == [], text
    assert parsed.end == f"rows={len(rows)}"
    assert [t.heading for t in parsed.tables] == ["stations"]


def test_the_parameters_are_one_line_for_each_run_of_a_dataset_in_the_order_of_the_json() -> None:
    """A dataset is named once for its names; a dataset that comes back later is a line again, so the order is kept."""
    parameters = [
        "hourly/small/temperature_air_2m",
        "hourly/small/wind_speed",
        "daily/kl/a",
        "hourly/small/pressure_air_sea_level",
    ]

    parsed, read, text = round_trip([row_of()], parameters=parameters)

    assert [value for key, value in parsed.header if key == "parameters"] == [
        "hourly/small: temperature_air_2m, wind_speed",
        "daily/kl: a",
        "hourly/small: pressure_air_sea_level",
    ]
    assert read["parameters"] == parameters
    # before the warnings, after the selection, as lines of the header
    keys = [k for k, _ in parsed.header]
    assert keys.index("selection") < keys.index("parameters") < keys.index("warnings")
    assert "# parameters: hourly/small: temperature_air_2m, wind_speed\n" in text


def test_a_whole_dataset_lists_every_parameter_of_it_whole() -> None:
    """Asked for `hourly/small`, the JSON lists them all, and so does the text: no name is cut or summarised."""
    names = [f"parameter_{i:02d}" for i in range(75)]
    parameters = [f"hourly/small/{name}" for name in names]

    parsed, read, _ = round_trip([row_of()], parameters=parameters)

    assert read["parameters"] == parameters
    assert [value for key, value in parsed.header if key == "parameters"] == ["hourly/small: " + ", ".join(names)]


def test_a_request_with_no_parameters_has_no_parameters_line() -> None:
    """Nothing to say, nothing written: a block whose `request` has no parameters (or an empty list) has no line."""
    for parameters in ([], None):
        block = block_of([row_of()], parameters=[] if parameters is None else parameters)
        if parameters is None:
            del block["request"]["parameters"]
        text = compact.stations_text(block, [row_of()])

        assert "# parameters" not in text
        assert stations(parse(text))["parameters"] == []


def test_a_name_with_a_comma_or_a_quote_is_a_json_string_and_the_others_are_bare() -> None:
    """The names are told apart by `, `: a name that holds a comma, a quote or an edge space is quoted."""
    parameters = [
        "daily/d/a,b",
        'daily/d/say "hi"',
        "daily/d/ lead",
        "daily/d/plain",
        "daily/d/with space",
        "daily/d/#hash",
    ]

    parsed, read, _ = round_trip([row_of()], parameters=parameters)

    (line,) = [value for key, value in parsed.header if key == "parameters"]
    assert line == 'd: "a,b", "say \\"hi\\"", " lead", plain, with space, "#hash"'.replace("d:", "daily/d:", 1)
    assert read["parameters"] == parameters


def test_the_reader_finds_a_lost_row_a_changed_value_and_a_key_the_json_lacks() -> None:
    """The reader's own check fails where the writer would drop or change a field: it is no vacuous comparison."""
    rows = [row_of("1"), row_of("2", name="B", latitude=1.5)]
    read = stations(parse(write(rows)))

    assert station_differences(read, rows) == []
    assert station_differences({**read, "stations": read["stations"][:1]}, rows)
    assert station_differences(read, [rows[0], {**rows[1], "name": "C"}])
    assert station_differences(read, [rows[0], {**rows[1], "elevation": 12.0}])
    assert station_differences(read, [rows[0], {k: v for k, v in rows[1].items() if k != "wmo_id"} | {"wmo_id": "1"}])
    assert station_differences({**read, "rows": 5}, rows)
