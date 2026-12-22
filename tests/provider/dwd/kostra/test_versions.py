# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The versions of KOSTRA-DWD: each one a declaration, read by the same code, and the answer names its version."""

from __future__ import annotations

import json

import polars as pl
import pytest

from wetterdienst.exceptions import LocationOutOfRangeError, MetaFileFormatError, RequestError
from wetterdienst.provider.dwd.kostra import DEFAULT_VERSION, VERSIONS, DwdKostraRequest
from wetterdienst.provider.dwd.kostra.api import _SCHEMA
from wetterdienst.provider.dwd.kostra.grid import Cell
from wetterdienst.provider.dwd.kostra.metadata import KINDS, intensity_of, version_of

from .stubs import (
    BERLIN,
    DWD_EXAMPLE_2010R,
    FILES,
    FRANKFURT,
    HAMBURG,
    MUNICH,
    NORTH_SEA,
    NORTH_SEA_2010R,
    csv_name,
    csv_of,
    serve,
    zipped,
)

#: where a version's cell without values is, and the cells of the stub tables that have values, by version
NO_VALUES = {"2020": NORTH_SEA, "2010R": NORTH_SEA_2010R}
INDEX_OF_BERLIN = {"2020": "105190", "2010R": "35062"}


def test_there_are_two_versions_and_the_current_one_is_the_default() -> None:
    """The versions DWD publishes, the newest first; a request that names none asks for the current one."""
    assert list(VERSIONS) == ["2020", "2010R"]
    assert DEFAULT_VERSION == "2020"
    assert {name: declared.edition for name, declared in VERSIONS.items()} == {
        "2020": "KOSTRA-DWD-2020",
        "2010R": "KOSTRA-DWD-2010R",
    }


@pytest.mark.parametrize("version", list(VERSIONS))
def test_every_version_is_declared_whole(version: str) -> None:
    """What a version declares is what the reader, the grid lookup and the answer need, and nothing is missing."""
    declared = VERSIONS[version]

    assert declared.version == version
    assert declared.edition == f"KOSTRA-DWD-{version}"
    assert declared.base_url.endswith(f"/KOSTRA_DWD_{version}")
    assert set(declared.published) <= set(KINDS)
    assert set(declared.missing_codes) == set(declared.published)
    assert declared.durations == tuple(sorted(declared.durations))
    assert declared.return_periods == (1, 2, 3, 5, 10, 20, 30, 50, 100)
    assert declared.grid.name == declared.edition
    # the address of a table is the one of its directory and carries the duration as DWD writes it
    assert declared.table_url(60).startswith(f"{declared.base_url}/")
    assert csv_name(60, version) + ".zip" == declared.table_url(60).rsplit("/", 1)[-1]
    west, south, east, north = declared.values_bbox
    assert west < east
    assert south < north


@pytest.mark.parametrize("version", list(VERSIONS))
def test_the_stub_tables_are_laid_out_as_the_declaration_says(version: str) -> None:
    """The header of a table is the one the version declares, and every duration has a stub."""
    declared = VERSIONS[version]
    for duration in declared.durations:
        header = csv_of(duration, version).split(b"\n", 1)[0].decode().split(";")
        assert header == declared.header, (version, duration)
    # a stub table has the index as DWD writes it in the version
    row = csv_of(60, version).split(b"\n")[1].decode()
    assert row.split(";")[0] == declared.grid.cell_of_index(row.split(";")[0]).index_rc


@pytest.mark.parametrize("version", list(VERSIONS))
def test_every_version_is_read_by_the_same_code(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """The whole table of a cell of either version: its durations by its return periods, in the answer's columns."""
    declared = VERSIONS[version]
    asked = serve(monkeypatch)

    result = DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], version=version).query()

    assert asked == [declared.table_url(duration) for duration in declared.durations]
    assert result.version == version
    assert result.edition == declared.edition
    assert result.cell.index_rc == INDEX_OF_BERLIN[version]
    assert result.df.schema == pl.Schema(_SCHEMA)
    assert result.df.select("duration_minutes", "return_period_years").rows() == [
        (duration, period) for duration in declared.durations for period in declared.return_periods
    ]
    # what the version publishes is there, in every row, and so is the intensity it derives; the rest is null, by design
    for kind, column in KINDS.items():
        there = kind in declared.published or (kind == "RN" and declared.derives_intensity)
        assert (result.df[column].null_count() == 0) is there, (version, column)


@pytest.mark.parametrize("version", list(VERSIONS))
def test_the_answer_names_its_version_and_the_block_does(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """The result and the `metadata` block say which version the values are from, and the credit line is its own."""
    declared = VERSIONS[version]
    serve(monkeypatch)
    result = DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60, version=version).query()

    answer = result.to_dict(with_metadata=True)

    assert (answer["version"], answer["edition"]) == (version, declared.edition)
    assert answer["metadata"]["provider"]["copyright"] == declared.copyright
    assert declared.edition in answer["metadata"]["processing_note"]
    assert answer["metadata"]["processing_note"].endswith(declared.note)
    assert answer["metadata"]["provider"]["attribution"] == "Source: Deutscher Wetterdienst"
    assert answer["metadata"]["provider"]["license"]["spdx_id"] == "CC-BY-4.0"
    assert answer["metadata"]["provider"]["url"] == declared.base_url
    assert DwdKostraRequest.terms_of(declared).extent.bbox == declared.values_bbox


def test_the_values_of_2010r_are_those_of_dwds_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """Berlin, 60 minutes, once in 100 years: 55.1 mm in the table of 2010R (the depth alone), so 153.1 l/(s ha)."""
    serve(monkeypatch)

    result = DwdKostraRequest(
        latitude=BERLIN[0], longitude=BERLIN[1], duration=60, return_period=100, version="2010R"
    ).query()

    assert result.df.to_dicts() == [
        {
            "duration_minutes": 60,
            "return_period_years": 100,
            "depth_mm": 55.1,
            "intensity_l_s_ha": 153.1,
            "uncertainty_percent": None,
        }
    ]


@pytest.mark.parametrize(
    ("point", "duration", "return_period", "depth", "intensity"),
    [
        # by hand: depth / duration * 10000 / 60, to 0.1. 55.1 mm in 60 min is 55.1 / 3.6 = 153.06
        pytest.param(BERLIN, 60, 100, 55.1, 153.1, id="berlin-1h-100a"),
        # 14.3 mm in 60 min is 39.72
        pytest.param(HAMBURG, 60, 1, 14.3, 39.7, id="hamburg-1h-1a"),
        # 5.3 mm in 5 min is 5.3 * 33.33 = 176.67 and 17.9 mm is 596.67
        pytest.param(DWD_EXAMPLE_2010R, 5, 1, 5.3, 176.7, id="dwd-example-5min-1a"),
        pytest.param(DWD_EXAMPLE_2010R, 5, 100, 17.9, 596.7, id="dwd-example-5min-100a"),
        # 44.0 mm in 4320 min is 44 / 259.2 = 1.6975 and 132.5 mm is 5.1118
        pytest.param(DWD_EXAMPLE_2010R, 4320, 1, 44.0, 1.7, id="dwd-example-3d-1a"),
        pytest.param(DWD_EXAMPLE_2010R, 4320, 100, 132.5, 5.1, id="dwd-example-3d-100a"),
    ],
)
def test_the_intensity_of_2010r_is_the_depth_over_the_duration_in_l_s_ha(
    monkeypatch: pytest.MonkeyPatch,
    point: tuple[float, float],
    duration: int,
    return_period: int,
    depth: float,
    intensity: float,
) -> None:
    """2010R holds no intensity: it is derived from the depth, worked out here by hand, and the uncertainty is null."""
    serve(monkeypatch)

    result = DwdKostraRequest(
        latitude=point[0], longitude=point[1], duration=duration, return_period=return_period, version="2010R"
    ).query()

    assert result.df.select("depth_mm", "intensity_l_s_ha", "uncertainty_percent").rows() == [(depth, intensity, None)]


def test_the_derived_intensity_is_in_the_unit_and_to_the_precision_of_the_tables_of_2020(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Applied to the depth of 2020, the derivation gives DWD's own intensity of 2020 (l/(s ha), to 0.1)."""
    serve(monkeypatch)
    for point in (BERLIN, HAMBURG, MUNICH, FRANKFURT):
        df = DwdKostraRequest(latitude=point[0], longitude=point[1]).query().df
        assert df.height == 198
        for row in df.iter_rows(named=True):
            derived = intensity_of(row["depth_mm"], row["duration_minutes"])
            assert derived == pytest.approx(row["intensity_l_s_ha"], abs=0.1 + 1e-9), row


def test_2010r_says_in_its_note_that_the_intensity_is_derived_and_the_uncertainty_is_not_given() -> None:
    """The processing note of 2010R says what was calculated; the note of 2020 has nothing derived."""
    assert "DERIVED" in VERSIONS["2010R"].note
    assert "uncertainty is null" in VERSIONS["2010R"].note
    assert "DERIVED" not in VERSIONS["2020"].note
    assert VERSIONS["2010R"].derives_intensity
    assert not VERSIONS["2020"].derives_intensity


def test_the_values_bbox_of_a_version_is_the_box_of_its_cells_with_values() -> None:
    """The declared box holds the corners of the cells with values and is within 0.1 degrees of them.

    `files/valued_cells.json` is a summary of the table of 60 minutes of each version as DWD wrote it: for every row
    that has cells with values, its first and its last column. The extremes of the box are at those cells.
    """
    summary = json.loads((FILES / "valued_cells.json").read_text(encoding="utf-8"))
    for version, declared in VERSIONS.items():
        corners = [
            corner
            for row, first, last in summary[version]
            for column in (first, last)
            for corner in Cell(row=row, column=column, grid=declared.grid).corners
        ]
        south = min(lat for lat, _ in corners)
        north = max(lat for lat, _ in corners)
        west = min(lon for _, lon in corners)
        east = max(lon for _, lon in corners)
        d_west, d_south, d_east, d_north = declared.values_bbox
        assert d_west <= west, version
        assert d_south <= south, version
        assert d_east >= east, version
        assert d_north >= north, version
        assert west - d_west < 0.1, version
        assert south - d_south < 0.1, version
        assert d_east - east < 0.1, version
        assert d_north - north < 0.1, version


def test_the_cell_of_dwds_worksheet_has_the_values_of_its_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """The worksheet of 2010R names `68024` for 50 N, 8.7 E, and that row of the table of 60 minutes is read."""
    serve(monkeypatch)

    result = DwdKostraRequest(
        latitude=DWD_EXAMPLE_2010R[0], longitude=DWD_EXAMPLE_2010R[1], duration=60, version="2010R"
    ).query()

    assert result.cell.index_rc == "68024"
    assert result.df["depth_mm"].to_list() == [15.6, 21.4, 24.8, 29.1, 34.8, 40.6, 44.0, 48.3, 54.1]


def test_the_cell_of_2010r_is_named_and_placed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The index is DWD's, not padded; the centre and the corners are those of the grid of 2010R."""
    serve(monkeypatch)

    result = DwdKostraRequest(latitude=HAMBURG[0], longitude=HAMBURG[1], duration=60, version="2010R").query()
    cell = result.to_dict()["cell"]

    assert (cell["index_rc"], cell["row"], cell["column"]) == ("22035", 22, 35)
    assert (cell["latitude"], cell["longitude"]) == (53.532238, 10.0)
    # the corners DWD publishes for the cell (north-west first), to the 6 decimals of the answer
    assert cell["corners"][0] == [53.570328, 9.936374]
    assert cell["corners"][2] == [53.494114, 10.063516]


def test_a_cell_of_the_two_versions_is_not_the_same_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same point is in a cell of each grid, with its own index and its own values."""
    serve(monkeypatch)

    old = DwdKostraRequest(latitude=MUNICH[0], longitude=MUNICH[1], duration=60, version="2010R").query()
    new = DwdKostraRequest(latitude=MUNICH[0], longitude=MUNICH[1], duration=60, version="2020").query()

    assert (old.cell.index_rc, new.cell.index_rc) == ("93049", "203167")
    assert old.df["depth_mm"].to_list() != new.df["depth_mm"].to_list()


def test_a_request_without_a_version_asks_for_the_current_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """2020 is the default, as before the version was a choice."""
    asked = serve(monkeypatch)

    result = DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60).query()

    assert result.version == "2020"
    assert asked == [VERSIONS["2020"].table_url(60)]
    assert "version='2020'" in repr(DwdKostraRequest(latitude=52.52, longitude=13.4))


@pytest.mark.parametrize("version", ["2010r", "2010R", " 2010R"])
def test_the_name_of_a_version_is_read_in_any_case(version: str) -> None:
    """`2010r` is the version `2010R` DWD names it (a link and a command line are typed in lower case)."""
    assert DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], version=version.strip()).version == "2010R"
    assert version_of(version.strip()).edition == "KOSTRA-DWD-2010R"


@pytest.mark.parametrize("version", ["2030", "2010", "", "latest", "2020R"])
def test_a_version_dwd_does_not_publish_is_refused_naming_the_ones_it_does(version: str) -> None:
    """The refusal lists the versions there are, and asks DWD for nothing."""
    with pytest.raises(RequestError, match=r"use one of 2020, 2010R"):
        DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], version=version)


def test_the_durations_are_those_of_the_version() -> None:
    """2020 has 22 durations, to 7 days; 2010R has 18, to 72 hours: a duration of the one is not of the other."""
    assert len(VERSIONS["2020"].durations) == 22
    assert len(VERSIONS["2010R"].durations) == 18
    assert VERSIONS["2010R"].durations[-1] == 3 * 24 * 60
    assert DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=5760, version="2020").duration == 5760
    with pytest.raises(RequestError, match=r"not one DWD publishes for KOSTRA-DWD-2010R.*4320 \(minutes\)"):
        DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=5760, version="2010R")


def test_a_point_off_the_grid_of_one_version_is_refused_by_that_grid() -> None:
    """The 2010R grid is smaller than the 2020 one: a point in the one and out of the other is refused with its name."""
    # in the grid of 2020 (it reaches 1.8 W) and beyond the western edge of the 2010R one
    point = (47.0, 2.0)
    assert DwdKostraRequest(latitude=point[0], longitude=point[1]).cell.index_rc
    with pytest.raises(LocationOutOfRangeError, match="outside the area of KOSTRA-DWD-2010R"):
        DwdKostraRequest(latitude=point[0], longitude=point[1], version="2010R")


@pytest.mark.parametrize("version", list(VERSIONS))
def test_a_cell_without_values_is_refused_in_each_version(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """DWD writes its missing-value code for the sea: a refusal naming the version, not a table of nulls."""
    serve(monkeypatch)
    latitude, longitude = NO_VALUES[version]

    with pytest.raises(LocationOutOfRangeError, match=rf"no KOSTRA-DWD-{version} values"):
        DwdKostraRequest(latitude=latitude, longitude=longitude, duration=60, version=version).query()
    with pytest.raises(LocationOutOfRangeError):
        DwdKostraRequest(latitude=latitude, longitude=longitude, version=version).query()


def test_a_2010r_cell_with_some_of_its_values_missing_is_a_format_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """All or none of a cell holds in 2010R too: a code in one of nine depths is refused, not read as a null."""
    lines = []
    for line in csv_of(60, "2010R").rstrip(b"\n").split(b"\n"):
        if line.startswith(b"35062;"):
            fields = line.split(b";")
            fields[5] = b"-99.9"
            lines.append(b";".join(fields))
        else:
            lines.append(line)
    serve(monkeypatch, {f"{csv_name(60, '2010R')}.zip": zipped(b"\n".join(lines) + b"\n", csv_name(60, "2010R"))})

    with pytest.raises(MetaFileFormatError, match=r"cell 35062 has 1 of its 9 values missing.*KOSTRA-DWD-2010R"):
        DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60, version="2010R").query()


def test_a_table_of_the_other_version_is_not_read_as_this_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """A table with the columns of 2020 where 2010R is asked for is a change of DWD's layout, not data."""
    other = zipped(csv_of(60, "2020"), csv_name(60, "2010R"))
    serve(monkeypatch, {f"{csv_name(60, '2010R')}.zip": other})

    with pytest.raises(MetaFileFormatError, match="not those DWD describes"):
        DwdKostraRequest(latitude=BERLIN[0], longitude=BERLIN[1], duration=60, version="2010R").query()


def test_the_sentinels_of_a_version_are_the_codes_it_declares() -> None:
    """2020 has `-99.9` for the depth and the intensity and `-99` for the uncertainty; 2010R `-99.9` for the depth."""
    codes = {name: [s.texts for s in declared.sentinels()] for name, declared in VERSIONS.items()}

    assert codes == {"2020": [("-99.9",), ("-99",)], "2010R": [("-99.9",)]}


def test_the_terms_of_each_version_are_dwds_with_its_own_notice() -> None:
    """The licence and the credit line are DWD's for both; the notice and the directory are the version's."""
    for declared in VERSIONS.values():
        terms = DwdKostraRequest.terms_of(declared)
        assert terms.license == DwdKostraRequest.terms.license
        assert terms.attribution == DwdKostraRequest.terms.attribution
        assert terms.copyright.endswith(declared.edition)
        assert terms.url == declared.base_url
    assert DwdKostraRequest.terms == DwdKostraRequest.terms_of(VERSIONS[DEFAULT_VERSION])
