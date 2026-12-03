# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The grids of KOSTRA-DWD: which cell a point is in, and where a cell is.

A version of KOSTRA-DWD has a grid of its own, declared once as a `Grid` (a projection, the number and the size of the
cells, where the grid begins, and how DWD writes a cell's index); `Grid.locate` and the cell's `centre` and
`corners` are the same code for every version, and a version that DWD publishes on a projection written here is a new
`Grid` and nothing else:

- KOSTRA-DWD-2020: ETRS89-LAEA (EPSG:3035), 300 by 300 cells of 5 km, the lower left corner at 3,600,000 / 2,300,000
  (DWD's Anwendungshilfe zu KOSTRA-DWD-2020, section 4). The index `INDEX_RC` is "(row * 1000) + column" in six digits
  (section 5.1).
- KOSTRA-DWD-2010R: ETRS89-LCC (EPSG:3034), 79 columns by 107 rows of 8.15 km by 8.20 km. DWD's description of the
  data set gives the projection and the cell size, not where the grid begins: the corner is the one DWD's published
  cell centres (`KOSTRA-DWD-2010R_geog_Bezug.xlsx`) lie on, which they do to a micrometre. The index is the same,
  "(row * 1000) + column", and not padded (`0`, `1`, ..., `106078`).

In both a row is counted from the north and a column from the west. The projections are written out here so that the
lookup needs no projection library: `pyproj` is no dependency of the package.

`tests/provider/dwd/kostra/test_grid.py` holds both to the cell centres, and for 2010R the corners, that DWD published
(to 1e-8 degrees; every cell of the two grids was compared when this was written) and to `pyproj` where it is installed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from wetterdienst.exceptions import LocationOutOfRangeError
from wetterdienst.util.geo import require_location_in_range

# the GRS80 ellipsoid, which ETRS89 is on
_A = 6_378_137.0
_F = 1 / 298.257222101
_E2 = _F * (2 - _F)
_E = math.sqrt(_E2)


class Projection(Protocol):
    """A map projection of ETRS89 (WGS84 degrees are that to the metre), in metres."""

    def forward(self, latitude: float, longitude: float) -> tuple[float, float]:
        """Project a point of the globe: its easting and northing."""
        ...

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """Give the latitude and longitude (degrees) of an easting and a northing."""
        ...


class LambertAzimuthalEqualArea:
    """The Lambert azimuthal equal-area projection on GRS80 (Snyder, Map Projections, 24-27 to 24-31)."""

    def __init__(self, *, latitude_0: float, longitude_0: float, false_x: float, false_y: float) -> None:
        """Set up the projection for its centre and its false origin (the centre as a point of the plane)."""
        self._lon_0 = math.radians(longitude_0)
        lat_0 = math.radians(latitude_0)
        self._false_x = false_x
        self._false_y = false_y
        self._q_pole = self._q(1.0)
        self._beta_0 = math.asin(self._q(math.sin(lat_0)) / self._q_pole)
        self._r_q = _A * math.sqrt(self._q_pole / 2)
        self._d = (
            _A * math.cos(lat_0) / math.sqrt(1 - _E2 * math.sin(lat_0) ** 2) / (self._r_q * math.cos(self._beta_0))
        )
        self._sin_beta_0 = math.sin(self._beta_0)
        self._cos_beta_0 = math.cos(self._beta_0)
        self._lat_0 = lat_0
        # the series of the geodetic latitude of the authalic one (Snyder 3-18)
        self._p2 = _E2 / 3 + 31 * _E**4 / 180 + 517 * _E**6 / 5040
        self._p4 = 23 * _E**4 / 360 + 251 * _E**6 / 3780
        self._p6 = 761 * _E**6 / 45360

    @staticmethod
    def _q(sin_lat: float) -> float:
        """Give the authalic function of Snyder (3-12) for the sine of a latitude."""
        e_sin = _E * sin_lat
        return (1 - _E2) * (sin_lat / (1 - e_sin * e_sin) - math.log((1 - e_sin) / (1 + e_sin)) / (2 * _E))

    def forward(self, latitude: float, longitude: float) -> tuple[float, float]:
        """Project a point (WGS84 degrees, which is ETRS89 to the metre).

        Raises:
            LocationOutOfRangeError: the latitude or longitude is no point on the globe, or the point is the antipode
                of the centre of the projection, which it cannot be placed at.

        """
        require_location_in_range(latitude, longitude)
        lat = math.radians(latitude)
        d_lon = math.radians(longitude) - self._lon_0
        beta = math.asin(max(-1.0, min(1.0, self._q(math.sin(lat)) / self._q_pole)))
        denominator = 1 + self._sin_beta_0 * math.sin(beta) + self._cos_beta_0 * math.cos(beta) * math.cos(d_lon)
        if denominator < 1e-12:
            msg = f"the point {latitude}, {longitude} cannot be placed on the grid"
            raise LocationOutOfRangeError(msg)
        b = self._r_q * math.sqrt(2 / denominator)
        x = b * self._d * math.cos(beta) * math.sin(d_lon)
        y = (b / self._d) * (self._cos_beta_0 * math.sin(beta) - self._sin_beta_0 * math.cos(beta) * math.cos(d_lon))
        return x + self._false_x, y + self._false_y

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """Give the latitude and longitude (degrees) of a point given in metres (good to a millimetre)."""
        x -= self._false_x
        y -= self._false_y
        rho = math.hypot(x / self._d, self._d * y)
        if rho == 0:
            return math.degrees(self._lat_0), math.degrees(self._lon_0)
        c = 2 * math.asin(rho / (2 * self._r_q))
        sin_c, cos_c = math.sin(c), math.cos(c)
        beta = math.asin(cos_c * self._sin_beta_0 + self._d * y * sin_c * self._cos_beta_0 / rho)
        lon = self._lon_0 + math.atan2(
            x * sin_c, self._d * rho * self._cos_beta_0 * cos_c - self._d * self._d * y * self._sin_beta_0 * sin_c
        )
        lat = beta + self._p2 * math.sin(2 * beta) + self._p4 * math.sin(4 * beta) + self._p6 * math.sin(6 * beta)
        return math.degrees(lat), math.degrees(lon)


class LambertConformalConic:
    """The Lambert conformal conic projection with two standard parallels on GRS80 (Snyder 15-1 to 15-9)."""

    def __init__(
        self,
        *,
        latitude_1: float,
        latitude_2: float,
        latitude_0: float,
        longitude_0: float,
        false_x: float,
        false_y: float,
    ) -> None:
        """Set up the projection for its standard parallels, its origin and its false origin."""
        lat_1, lat_2, lat_0 = (math.radians(value) for value in (latitude_1, latitude_2, latitude_0))
        self._lon_0 = math.radians(longitude_0)
        self._false_x = false_x
        self._false_y = false_y
        m_1, m_2 = self._m(lat_1), self._m(lat_2)
        t_1, t_2 = self._t(lat_1), self._t(lat_2)
        self._n = (math.log(m_1) - math.log(m_2)) / (math.log(t_1) - math.log(t_2))
        self._f = m_1 / (self._n * t_1**self._n)
        self._rho_0 = _A * self._f * self._t(lat_0) ** self._n

    @staticmethod
    def _m(lat: float) -> float:
        return math.cos(lat) / math.sqrt(1 - _E2 * math.sin(lat) ** 2)

    @staticmethod
    def _t(lat: float) -> float:
        e_sin = _E * math.sin(lat)
        return math.tan(math.pi / 4 - lat / 2) / ((1 - e_sin) / (1 + e_sin)) ** (_E / 2)

    def forward(self, latitude: float, longitude: float) -> tuple[float, float]:
        """Project a point (WGS84 degrees, which is ETRS89 to the metre).

        Raises:
            LocationOutOfRangeError: the latitude or longitude is no point on the globe.

        """
        require_location_in_range(latitude, longitude)
        rho = _A * self._f * self._t(math.radians(latitude)) ** self._n
        theta = self._n * (math.radians(longitude) - self._lon_0)
        return self._false_x + rho * math.sin(theta), self._false_y + self._rho_0 - rho * math.cos(theta)

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """Give the latitude and longitude (degrees) of a point given in metres (iterated to a nanometre)."""
        x -= self._false_x
        y = self._rho_0 - (y - self._false_y)
        sign = math.copysign(1.0, self._n)
        rho = sign * math.hypot(x, y)
        theta = math.atan2(sign * x, sign * y)
        t = (rho / (_A * self._f)) ** (1 / self._n)
        lat = math.pi / 2 - 2 * math.atan(t)
        for _ in range(20):
            e_sin = _E * math.sin(lat)
            step = math.pi / 2 - 2 * math.atan(t * ((1 - e_sin) / (1 + e_sin)) ** (_E / 2))
            done = abs(step - lat) < 1e-15
            lat = step
            if done:
                break
        return math.degrees(lat), math.degrees(theta / self._n + self._lon_0)


#: ETRS89-LAEA, EPSG:3035: the centre at 52 N, 10 E, false easting and northing 4321000 and 3210000
ETRS89_LAEA = LambertAzimuthalEqualArea(latitude_0=52.0, longitude_0=10.0, false_x=4_321_000.0, false_y=3_210_000.0)
#: ETRS89-LCC, EPSG:3034: the parallels at 35 N and 65 N, the origin at 52 N, 10 E, false easting 4000000 and false
#: northing 2800000
ETRS89_LCC = LambertConformalConic(
    latitude_1=35.0, latitude_2=65.0, latitude_0=52.0, longitude_0=10.0, false_x=4_000_000.0, false_y=2_800_000.0
)

#: the projection of KOSTRA-DWD-2020 in the two directions
to_laea = ETRS89_LAEA.forward
from_laea = ETRS89_LAEA.inverse


@dataclass(frozen=True)
class Grid:
    """The grid of a version of KOSTRA-DWD: a projection and a matrix of equal rectangles on its plane."""

    #: how DWD names the data: what a refusal says the point is outside of
    name: str
    projection: Projection
    columns: int
    rows: int
    #: the width and the height of a cell, in metres
    cell_width: float
    cell_height: float
    #: the easting of the western edge and the northing of the northern edge, in metres: where a row and a column are
    #: counted from
    x_min: float
    y_max: float
    #: the width the `INDEX_RC` of a cell is padded to with zeros in DWD's tables, 0 for no padding
    index_digits: int

    def locate(self, latitude: float, longitude: float) -> Cell:
        """Give the cell of the grid that holds a point.

        Raises:
            LocationOutOfRangeError: the point is not on the globe, or lies outside the cells of the grid (DWD gives
                values only for Germany and a border of about 10 km)

        """
        x, y = self.projection.forward(latitude, longitude)
        column = math.floor((x - self.x_min) / self.cell_width)
        row = math.floor((self.y_max - y) / self.cell_height)
        if not (0 <= column < self.columns and 0 <= row < self.rows):
            msg = (
                f"The point {latitude}, {longitude} is outside the area of {self.name}, which covers Germany and a "
                "border of about 10 km around it."
            )
            raise LocationOutOfRangeError(msg)
        return Cell(row=row, column=column, grid=self)

    def cell_of_index(self, index_rc: str) -> Cell:
        """Read an `INDEX_RC` as DWD writes it: (row * 1000) + column, with or without its padding."""
        number = int(index_rc)
        return Cell(row=number // 1000, column=number % 1000, grid=self)

    def _corner(self, column: float, row: float) -> tuple[float, float]:
        return self.projection.inverse(self.x_min + column * self.cell_width, self.y_max - row * self.cell_height)


@dataclass(frozen=True)
class Cell:
    """A cell of a grid: its row and column, the `INDEX_RC` DWD names it by, and where its centre and corners are."""

    row: int
    column: int
    grid: Grid

    @property
    def index_rc(self) -> str:
        """Give the `INDEX_RC` as DWD writes it in its tables: (row * 1000) + column, padded as the version pads it."""
        return str(self.row * 1000 + self.column).zfill(self.grid.index_digits)

    @property
    def centre(self) -> tuple[float, float]:
        """Give the latitude and longitude of the centre of the cell, in degrees."""
        return self.grid._corner(self.column + 0.5, self.row + 0.5)  # noqa: SLF001

    @property
    def corners(self) -> list[tuple[float, float]]:
        """Give the four corners as latitude and longitude in degrees: north-west, north-east, south-east, south-west.

        The cell is a rectangle of the grid's projection, so on a map it is turned a little and bent, not a box of
        latitudes and longitudes.
        """
        grid = self.grid
        return [
            grid._corner(self.column + dx, self.row + dy)  # noqa: SLF001
            for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))
        ]


#: the grid of KOSTRA-DWD-2020
GRID_2020 = Grid(
    name="KOSTRA-DWD-2020",
    projection=ETRS89_LAEA,
    columns=300,
    rows=300,
    cell_width=5000.0,
    cell_height=5000.0,
    x_min=3_600_000.0,
    y_max=2_300_000.0 + 300 * 5000.0,
    index_digits=6,
)

#: the grid of KOSTRA-DWD-2010R
GRID_2010R = Grid(
    name="KOSTRA-DWD-2010R",
    projection=ETRS89_LCC,
    columns=79,
    rows=107,
    cell_width=8150.0,
    cell_height=8200.0,
    x_min=3_710_675.0,
    y_max=3_149_247.8959,
    index_digits=0,
)
