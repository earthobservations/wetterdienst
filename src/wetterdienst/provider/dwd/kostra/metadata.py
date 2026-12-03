# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Metadata of KOSTRA-DWD, DWD's heavy-rainfall statistics for Germany, one declaration for each version of it.

KOSTRA-DWD is the extreme-value statistics of the rainfall of Germany, regionalised to a grid of cells: for every cell
the rainfall depth of a rain of a duration that comes once in a return period (1 to 100 years), in the newer version
with its intensity and uncertainty too. DWD publishes it at
https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/
and describes it in the Anwendungshilfe zu KOSTRA-DWD-2020 (https://www.dwd.de/DE/leistungen/kostra_dwd_rasterwerte/
kostra_dwd_rasterwerte.html) and the description of the data set next to the files of each version.

A version is one `KostraVersion` of `VERSIONS`: its grid, the address and the layout of its tables, its durations and
return periods, the columns it publishes and its missing-value codes, and the credit line. What reads the tables,
locates a point or names the answer asks the declaration and does not branch on the version, so that the version DWD
publishes next is one more entry here (and a `Grid` in `grid.py`, on a projection written there).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from wetterdienst.exceptions import RequestError
from wetterdienst.provider.dwd.kostra.grid import GRID_2010R, GRID_2020, Grid

if TYPE_CHECKING:
    from wetterdienst.model.quality_flags import Sentinel

#: DWD's directory of the versions
DWD_KOSTRA_URL = "https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA"

#: DWD's page about the data and its description of it, which the documentation links to
DWD_KOSTRA_INFO_URL = "https://www.dwd.de/DE/leistungen/kostra_dwd_rasterwerte/kostra_dwd_rasterwerte.html"

#: the kinds of value a table has a column of for each return period, and the name each has in an answer
KINDS: dict[str, str] = {"HN": "depth_mm", "RN": "intensity_l_s_ha", "UC": "uncertainty_percent"}


@dataclass(frozen=True)
class KostraVersion:
    """What there is to know of a version of KOSTRA-DWD: where its tables are, how they are laid out, what they hold."""

    #: the name of the version in a request (`2020`)
    version: str
    #: the name DWD gives the version (`KOSTRA-DWD-2020`)
    edition: str
    #: DWD's directory of the version, without a closing slash
    base_url: str
    #: the path of the zipped table of a duration under `base_url`, with `{duration}` in the width DWD writes it in
    table_path: str
    #: the durations DWD publishes a table for, in minutes
    durations: tuple[int, ...]
    #: the return periods of the columns, in years
    return_periods: tuple[int, ...]
    #: the kinds of value (keys of `KINDS`) the tables have a column of: the others are null in an answer, unless
    #: `derives_intensity`
    published: tuple[str, ...]
    #: DWD's missing-value code in the tables, by kind, as it writes it with a decimal point
    missing_codes: dict[str, str]
    grid: Grid
    #: the box in which the cells have values (Germany and a border of about 10 km): west, south, east, north in
    #: degrees, from the corners of the cells of the tables that hold values
    values_bbox: tuple[float, float, float, float]
    #: the rights holder's notice
    copyright: str
    #: what an answer of this version has to say of the columns that are not DWD's per-cell values, in a sentence
    columns_note: str
    #: whether the intensity is not in the tables and is derived from the depth and the duration, as DWD defines it
    #: (`intensity_of`): the answer's note says so
    derives_intensity: bool = False

    def table_url(self, duration: int) -> str:
        """Give the address of the zipped table of a duration, in minutes."""
        return f"{self.base_url}/{self.table_path.format(duration=duration)}"

    @property
    def header(self) -> list[str]:
        """Give the columns of a table in the order DWD writes them: `INDEX_RC`, then each kind by return period."""
        return ["INDEX_RC", *(f"{kind}_{period:03d}A" for kind in self.published for period in self.return_periods)]

    def sentinels(self) -> list[Sentinel]:
        """Give DWD's missing-value codes of the version as sentinels, each for the kinds of value it is written for."""
        # polars is imported where the sentinels are made, not by whoever lists the versions
        import polars as pl  # noqa: PLC0415

        from wetterdienst.model.quality_flags import Sentinel  # noqa: PLC0415

        codes: dict[str, list[str]] = {}
        for kind in self.published:
            codes.setdefault(self.missing_codes[kind], []).append(kind)
        return [Sentinel(code, where=pl.col("kind").is_in(kinds)) for code, kinds in codes.items()]

    @property
    def cell_size(self) -> str:
        """Give the size of a cell as it is told (`5 km`, `8.15 km by 8.20 km`)."""
        width, height = self.grid.cell_width / 1000, self.grid.cell_height / 1000
        return f"{width:g} km" if width == height else f"{width:g} km by {height:.2f} km"

    @property
    def note(self) -> str:
        """Say what wetterdienst did to the values, which the `processing_note` adds to the note every answer has.

        They are DWD's statistics of the cell and no readings, and no unit was converted nor value of DWD's changed;
        what is derived, and what is null, is said after that.
        """
        return (
            f"The values are DWD's {self.edition} statistics of the {self.cell_size} grid cell that holds the point, "
            "not measurements at it: wetterdienst selected the cell and changed no value of DWD's (a cell for which "
            f"DWD writes its missing-value codes is refused, not answered). {self.columns_note}"
        )


#: KOSTRA-DWD-2020 and KOSTRA-DWD-2010R by the name of the version, the current one first
VERSIONS: dict[str, KostraVersion] = {
    "2020": KostraVersion(
        version="2020",
        edition="KOSTRA-DWD-2020",
        base_url=f"{DWD_KOSTRA_URL}/KOSTRA_DWD_2020",
        table_path="tab/StatRR_KOSTRA-DWD-2020_D{duration:05d}.csv.zip",
        # 5 minutes to 7 days
        durations=(
            5,
            10,
            15,
            20,
            30,
            45,
            60,
            90,
            120,
            180,
            240,
            360,
            540,
            720,
            1080,
            1440,
            2880,
            4320,
            5760,
            7200,
            8640,
            10080,
        ),
        # DWD's nine standard ones (`T001` ... `T100`)
        return_periods=(1, 2, 3, 5, 10, 20, 30, 50, 100),
        published=("HN", "RN", "UC"),
        # `-99,9` of the depth and the intensity, `-99` of the uncertainty (the decimal comma is turned to a point
        # before, as a comma is the separator of the tokens of `raw`)
        missing_codes={"HN": "-99.9", "RN": "-99.9", "UC": "-99"},
        grid=GRID_2020,
        values_bbox=(5.7, 47.18, 15.16, 55.14),
        copyright="© Deutscher Wetterdienst (DWD), KOSTRA-DWD-2020",
        columns_note=("The uncertainty is DWD's tolerance in plus-minus percent, for the depth and for the intensity."),
    ),
    "2010R": KostraVersion(
        version="2010R",
        edition="KOSTRA-DWD-2010R",
        base_url=f"{DWD_KOSTRA_URL}/KOSTRA_DWD_2010R",
        table_path="asc/StatRR_KOSTRA-DWD-2010R_D{duration:04d}.csv.zip",
        # 5 minutes to 72 hours
        durations=(5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 540, 720, 1080, 1440, 2880, 4320),
        return_periods=(1, 2, 3, 5, 10, 20, 30, 50, 100),
        # the tables hold the depth `HN` alone
        published=("HN",),
        missing_codes={"HN": "-99.9"},
        grid=GRID_2010R,
        values_bbox=(5.83, 47.23, 15.15, 55.09),
        copyright="© Deutscher Wetterdienst (DWD), KOSTRA-DWD-2010R",
        derives_intensity=True,
        columns_note=(
            "DWD publishes the depth alone for this version: the intensity is DERIVED by wetterdienst from the depth "
            "and the duration (depth / duration, in l/(s ha), to 0.1, as DWD's tables of 2020 give it) and the "
            "uncertainty is null (DWD states a tolerance of 10 % for return periods up to 5 years, 15 % up to 50 "
            "years and 20 % up to 100 years, for all cells alike)."
        ),
    ),
}

#: the version that is the current one, and the one a request without a version asks for
DEFAULT_VERSION = "2020"

#: the edition of the default version, as DWD names it
EDITION = VERSIONS[DEFAULT_VERSION].edition
#: the durations of the default version, in minutes
DURATIONS: tuple[int, ...] = VERSIONS[DEFAULT_VERSION].durations
#: the return periods of the default version, in years
RETURN_PERIODS: tuple[int, ...] = VERSIONS[DEFAULT_VERSION].return_periods
#: the durations of any version, in minutes, which a route lists as the values of its `duration`
ALL_DURATIONS: tuple[int, ...] = tuple(sorted({duration for v in VERSIONS.values() for duration in v.durations}))
#: the return periods of any version, in years
ALL_RETURN_PERIODS: tuple[int, ...] = tuple(sorted({period for v in VERSIONS.values() for period in v.return_periods}))


#: l/(s ha) of a rain of 1 mm in 1 minute: 1 mm is 10 l/m2, which is 100,000 l/ha, over 60 s
LITRES_PER_SECOND_HECTARE_OF_MM_PER_MINUTE = 10_000 / 60


def intensity_of(depth_mm: float, duration_minutes: int) -> float:
    """Give the intensity of a rain in l/(s ha) from its depth in mm and its duration in minutes, to 0.1.

    It is the relation DWD's tables of 2020 hold between their `HN` and `RN` (`HN / D * 10000 / 60`, to 0.1), which
    `tests/provider/dwd/kostra/test_versions.py` holds to the stub tables of 2020.
    """
    return round(depth_mm / duration_minutes * LITRES_PER_SECOND_HECTARE_OF_MM_PER_MINUTE, 1)


def version_of(version: str) -> KostraVersion:
    """Give the declaration of a version by its name (`2020`, `2010R`, in any case).

    Raises:
        RequestError: no version of that name; the message names the ones there are.

    """
    declared = VERSIONS.get(str(version)) or {name.lower(): v for name, v in VERSIONS.items()}.get(str(version).lower())
    if declared is None:
        msg = f"version {version!r} is not one DWD publishes, use one of {', '.join(VERSIONS)}"
        raise RequestError(msg)
    return declared
