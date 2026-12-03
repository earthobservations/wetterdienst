# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The grids of KOSTRA-DWD: the projections (EPSG:3035 and 3034), the index of a cell and where its centre is."""

from __future__ import annotations

import math

import pytest

from wetterdienst.exceptions import LocationOutOfRangeError
from wetterdienst.provider.dwd.kostra.grid import (
    ETRS89_LAEA,
    ETRS89_LCC,
    GRID_2010R,
    GRID_2020,
    Cell,
    Grid,
    from_laea,
    to_laea,
)

from .stubs import BERLIN, DWD_EXAMPLE_2010R, FRANKFURT, HAMBURG, MUNICH


def locate(latitude: float, longitude: float) -> Cell:
    """Locate a point on the grid of KOSTRA-DWD-2020."""
    return GRID_2020.locate(latitude, longitude)


def index(index_rc: str) -> Cell:
    """Read an `INDEX_RC` of KOSTRA-DWD-2020."""
    return GRID_2020.cell_of_index(index_rc)


#: cells of `KOSTRA-DWD-2020_geog_Bezug.xlsx` of DWD: the index and the latitude and longitude of the centre, as the
#: worksheet gives them (the first and the last cell of the grid, and those of the stub tables)
DWD_CENTRES = [
    ("000000", 56.746962447676303, -1.79415711790058),
    ("000001", 56.754302306653301, -1.7134933821820699),
    ("083144", 53.5501837159091, 10.022628297581599),
    ("105190", 52.512909414598603, 13.4112892444513),
    ("160126", 50.083114101223899, 8.7635449062226094),
    ("203167", 48.144945405345702, 11.5648848928112),
    ("299000", 43.448008457728903, 1.12349361591715),
    ("299299", 43.383765050082999, 19.586740089298299),
]


@pytest.mark.parametrize(("index_rc", "latitude", "longitude"), DWD_CENTRES)
def test_the_centre_of_a_cell_is_where_dwd_puts_it(index_rc: str, latitude: float, longitude: float) -> None:
    """The index is (row * 1000) + column from the north-west, on the grid of EPSG:3035 (to 1e-8 degrees)."""
    centre = index(index_rc).centre

    assert centre[0] == pytest.approx(latitude, abs=1e-8)
    assert centre[1] == pytest.approx(longitude, abs=1e-8)


@pytest.mark.parametrize(("index_rc", "latitude", "longitude"), DWD_CENTRES)
def test_the_centre_of_a_cell_is_in_the_cell(index_rc: str, latitude: float, longitude: float) -> None:
    """The centres DWD published are found in their own cells."""
    assert locate(latitude, longitude).index_rc == index_rc


def test_the_point_of_dwds_example_is_in_the_cell_it_names() -> None:
    """DWD's Anwendungshilfe works out `160126` for 50.089149 N, 8.785514 E, the example of its worksheet."""
    assert locate(*FRANKFURT).index_rc == "160126"


@pytest.mark.parametrize(
    ("point", "index_rc"),
    [(BERLIN, "105190"), (HAMBURG, "083144"), (MUNICH, "203167")],
)
def test_cities_are_in_their_cells(point: tuple[float, float], index_rc: str) -> None:
    """The cell of a city, which the tables hold the values of."""
    assert locate(*point).index_rc == index_rc


def test_the_index_is_the_row_and_column_without_losing_its_padding() -> None:
    """`INDEX_RC` is six digits, `zzzsss`, as DWD writes it: row 0, column 1 is `000001`, row 36, column 34 `036034`."""
    assert Cell(row=0, column=1, grid=GRID_2020).index_rc == "000001"
    assert Cell(row=36, column=34, grid=GRID_2020).index_rc == "036034"
    assert index("102005") == Cell(row=102, column=5, grid=GRID_2020)
    assert index("1") == Cell(row=0, column=1, grid=GRID_2020)


def test_the_projection_is_the_lambert_azimuthal_equal_area_of_etrs89() -> None:
    """The centre of the projection (52 N, 10 E) is its false origin, 4321000 / 3210000; a metre is a metre."""
    assert to_laea(52.0, 10.0) == pytest.approx((4_321_000.0, 3_210_000.0), abs=1e-6)
    assert from_laea(4_321_000.0, 3_210_000.0) == pytest.approx((52.0, 10.0))
    # the corner of the grid DWD names in its ASCII headers (`xllcorner` 3600000, `yllcorner` 2300000)
    latitude, longitude = from_laea(3_600_000.0, 2_300_000.0)
    # the series of the inverse is good to a millimetre
    assert to_laea(latitude, longitude) == pytest.approx((3_600_000.0, 2_300_000.0), abs=1e-2)


def test_the_projection_agrees_with_proj() -> None:
    """Held to `pyproj` on a lattice over Europe, where it is installed (it is no dependency of the package)."""
    pyproj = pytest.importorskip("pyproj")
    transformer = pyproj.Transformer.from_crs(4326, 3035, always_xy=True)

    for latitude in range(40, 61, 3):
        for longitude in range(-5, 26, 3):
            x, y = to_laea(latitude, longitude)
            expected_x, expected_y = transformer.transform(longitude, latitude)
            assert math.isclose(x, expected_x, abs_tol=1e-4)
            assert math.isclose(y, expected_y, abs_tol=1e-4)


@pytest.mark.parametrize(
    "point",
    [(40.0, 0.0), (60.0, 10.0), (52.0, 30.0), (-33.9, 18.4), (52.0, -170.0)],
)
def test_a_point_off_the_grid_is_refused(point: tuple[float, float]) -> None:
    """The grid is 300 cells of 5 km a side, and a point outside it is out of range, not clamped to an edge."""
    with pytest.raises(LocationOutOfRangeError, match="outside the area of KOSTRA-DWD-2020"):
        locate(*point)


def test_the_antipode_of_the_projection_is_refused() -> None:
    """The point opposite the centre of the projection has no place in it."""
    with pytest.raises(LocationOutOfRangeError, match="cannot be placed"):
        to_laea(-52.0, -170.0)


@pytest.mark.parametrize("point", [(91.0, 10.0), (50.0, 181.0), (float("nan"), 10.0)])
def test_a_point_that_is_none_is_refused(point: tuple[float, float]) -> None:
    """A latitude beyond the poles, a longitude beyond the antimeridian and NaN are no points on the globe."""
    with pytest.raises(LocationOutOfRangeError, match="outside the range"):
        locate(*point)


def test_the_edges_of_the_grid_are_the_cells_inside() -> None:
    """The cell of the western edge and the northern edge is column 0 and row 0, which is half open."""
    assert (GRID_2020.columns, GRID_2020.rows) == (300, 300)
    assert locate(*from_laea(3_600_000.0 + 1.0, 3_800_000.0 - 1.0)) == Cell(row=0, column=0, grid=GRID_2020)
    assert locate(*from_laea(5_100_000.0 - 1.0, 2_300_000.0 + 1.0)) == Cell(row=299, column=299, grid=GRID_2020)
    # a metre beyond is out
    with pytest.raises(LocationOutOfRangeError):
        locate(*from_laea(3_600_000.0 - 1.0, 3_000_000.0))


# --- KOSTRA-DWD-2010R ------------------------------------------------------------------------------------------------

#: cells of `KOSTRA-DWD-2010R_geog_Bezug.xlsx` of DWD: the index, the centre and the four corners (north-west,
#: south-west, south-east, north-east, as the worksheet orders them), all as latitude and longitude as the worksheet
#: gives them: the corners of the grid and the cells of the stub tables. Every one of its 8,453 cells was compared
#: when this was written: the centres agree to 3e-10 degrees
DWD_CENTRES_2010R = [
    (
        "0",
        55.124543747,
        5.3798422591,
        [
            (55.1601178195, 5.309806375),
            (55.0842101634, 5.3182172374),
            (55.0889297531, 5.4497605019),
            (55.1648453262, 5.4415847414),
        ],
    ),
    (
        "78",
        55.0824562529,
        15.672433463,
        [
            (55.1232601979, 15.6117596979),
            (55.0474142231, 15.6017078455),
            (55.0416212475, 15.7329904885),
            (55.1174575186, 15.7432760411),
        ],
    ),
    (
        "22035",
        53.5322382501,
        10.0,
        [
            (53.5703284674, 9.9363735765),
            (53.4941139788, 9.9364836296),
            (53.4941139788, 10.0635163704),
            (53.5703284674, 10.0636264235),
        ],
    ),
    (
        "35062",
        52.4945261651,
        13.3549896194,
        [
            (52.5343331286, 13.2957294356),
            (52.4581274507, 13.2901616244),
            (52.4546891638, 13.4141452492),
            (52.5308892065, 13.419922285),
        ],
    ),
    (
        "67025",
        50.0926938761,
        8.8205621973,
        [
            (50.1302372603, 8.7606060036),
            (50.0539093103, 8.7625945721),
            (50.0551193183, 8.8804237246),
            (50.1314492175, 8.878624452),
        ],
    ),
    (
        "68024",
        50.0150956093,
        8.7047214163,
        [
            (50.0525783371, 8.6447717125),
            (49.9762528622, 8.64694257),
            (49.9775816959, 8.7645767702),
            (50.0539093103, 8.7625945721),
        ],
    ),
    (
        "93049",
        48.1030418423,
        11.5849177361,
        [
            (48.1419758843, 11.5295086419),
            (48.0657058202, 11.5271531158),
            (48.0640809763, 11.6402396946),
            (48.1403484559, 11.6427695378),
        ],
    ),
    (
        "106000",
        47.0533944464,
        6.1185350975,
        [
            (47.089449774, 6.0602180888),
            (47.0133344514, 6.0661568932),
            (47.0173089223, 6.1767688621),
            (47.0934305224, 6.1709964387),
        ],
    ),
    (
        "106078",
        47.0179499272,
        14.7664259038,
        [
            (47.0584112082, 14.7147065228),
            (46.9823448111, 14.7076054107),
            (46.9774654731, 14.8180625104),
            (47.0535241703, 14.825329303),
        ],
    ),
]


@pytest.mark.parametrize(("index_rc", "latitude", "longitude", "corners"), DWD_CENTRES_2010R)
def test_the_centre_and_corners_of_a_2010r_cell_are_where_dwd_puts_them(
    index_rc: str, latitude: float, longitude: float, corners: list[tuple[float, float]]
) -> None:
    """The grid of EPSG:3034 with cells of 8.15 km by 8.20 km: centres and corners to 1e-8 degrees."""
    cell = GRID_2010R.cell_of_index(index_rc)

    assert cell.centre == pytest.approx((latitude, longitude), abs=1e-8)
    north_west, north_east, south_east, south_west = cell.corners
    # the worksheet gives them north-west, south-west, south-east and north-east
    ours = [value for corner in (north_west, south_west, south_east, north_east) for value in corner]
    assert ours == pytest.approx([value for corner in corners for value in corner], abs=1e-8)
    assert GRID_2010R.locate(latitude, longitude).index_rc == index_rc


def test_the_2010r_index_is_the_row_and_column_and_is_not_padded() -> None:
    """DWD's tables of 2010R write `INDEX_RC` as `0`, `1` and `106078`: row * 1000 + column, no padding."""
    assert (GRID_2010R.columns, GRID_2010R.rows) == (79, 107)
    assert Cell(row=0, column=1, grid=GRID_2010R).index_rc == "1"
    assert Cell(row=68, column=24, grid=GRID_2010R).index_rc == "68024"
    assert GRID_2010R.cell_of_index("106078") == Cell(row=106, column=78, grid=GRID_2010R)


def test_the_point_of_the_worksheet_of_dwd_is_in_the_cell_it_names() -> None:
    """The worksheet of KOSTRA-DWD-2010R works out row 68, column 24, `68024`, for 50 N, 8.7 E."""
    cell = GRID_2010R.locate(*DWD_EXAMPLE_2010R)

    assert (cell.row, cell.column, cell.index_rc) == (68, 24, "68024")


def test_the_2010r_projection_agrees_with_proj() -> None:
    """Held to `pyproj` on a lattice over Europe, where it is installed (it is no dependency of the package)."""
    pyproj = pytest.importorskip("pyproj")
    transformer = pyproj.Transformer.from_crs(4326, 3034, always_xy=True)

    for latitude in range(40, 61, 3):
        for longitude in range(-5, 26, 3):
            x, y = ETRS89_LCC.forward(latitude, longitude)
            expected_x, expected_y = transformer.transform(longitude, latitude)
            assert math.isclose(x, expected_x, abs_tol=1e-4)
            assert math.isclose(y, expected_y, abs_tol=1e-4)
            assert ETRS89_LCC.inverse(x, y) == pytest.approx((latitude, longitude), abs=1e-9)


def test_the_2010r_projection_has_its_origin_at_its_false_origin() -> None:
    """EPSG:3034: 52 N, 10 E is 4000000 / 2800000."""
    assert ETRS89_LCC.forward(52.0, 10.0) == pytest.approx((4_000_000.0, 2_800_000.0), abs=1e-6)
    assert ETRS89_LCC.inverse(4_000_000.0, 2_800_000.0) == pytest.approx((52.0, 10.0))


@pytest.mark.parametrize(
    "point", [(40.0, 0.0), (60.0, 10.0), (52.0, 30.0), (-33.9, 18.4), (52.0, -170.0), (-90.0, 0.0)]
)
def test_a_point_off_the_2010r_grid_is_refused(point: tuple[float, float]) -> None:
    """The grid is 79 by 107 cells, and a point outside it is out of range, not clamped to an edge."""
    with pytest.raises(LocationOutOfRangeError, match="outside the area of KOSTRA-DWD-2010R"):
        GRID_2010R.locate(*point)


def test_the_edges_of_the_2010r_grid_are_the_cells_inside() -> None:
    """The western and northern edges are column 0 and row 0 (half open); a metre beyond is out."""
    west, north = GRID_2010R.x_min, GRID_2010R.y_max
    east = west + 79 * GRID_2010R.cell_width
    south = north - 107 * GRID_2010R.cell_height
    assert GRID_2010R.locate(*ETRS89_LCC.inverse(west + 1, north - 1)) == Cell(row=0, column=0, grid=GRID_2010R)
    assert GRID_2010R.locate(*ETRS89_LCC.inverse(east - 1, south + 1)) == Cell(row=106, column=78, grid=GRID_2010R)
    with pytest.raises(LocationOutOfRangeError):
        GRID_2010R.locate(*ETRS89_LCC.inverse(west - 1, north - 4000))


@pytest.mark.parametrize("grid", [GRID_2020, GRID_2010R], ids=["2020", "2010R"])
def test_a_point_just_north_of_a_grid_is_refused_not_put_in_its_first_row(grid: Grid) -> None:
    """A row is counted down from the northern edge with a floor: a point a metre above it is row -1, not row 0."""
    x_middle = grid.x_min + grid.columns * grid.cell_width / 2

    assert grid.locate(*grid.projection.inverse(x_middle, grid.y_max - 1)).row == 0
    with pytest.raises(LocationOutOfRangeError):
        grid.locate(*grid.projection.inverse(x_middle, grid.y_max + 1))


def test_the_two_grids_are_two_declarations_of_one_kind() -> None:
    """The lookup is one piece of code: a grid differs by what it is declared with."""
    assert type(GRID_2020) is type(GRID_2010R)
    assert GRID_2020.projection is ETRS89_LAEA
    assert GRID_2010R.projection is ETRS89_LCC
    # the same point is in a cell of each, and the cell is where the point is
    for grid in (GRID_2020, GRID_2010R):
        cell = grid.locate(*BERLIN)
        latitude, longitude = cell.centre
        assert abs(latitude - BERLIN[0]) < 0.1
        assert abs(longitude - BERLIN[1]) < 0.15
