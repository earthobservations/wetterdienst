# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The trend of `statistics` over its yearly groups: the Theil-Sen slope and the Mann-Kendall test (GH-4796).

A series has one trend for each aggregate, and with `month` in `by` one for each calendar month. It is made of the
groups `over_groups` is made of (complete, with a value) and of nothing else, and `x` is the year a group is named by,
so that a missing year keeps its place.

- `slope_per_decade`: ten times the median of `(y_j - y_i) / (x_j - x_i)` over all pairs of years (Helsel et al. 2020,
  USGS Techniques and Methods 4-A3, p. 268).
- `ci95`: two of those pair slopes, by the ranks `(N - z * sigma) / 2` and `(N + z * sigma) / 2 + 1` of the `N` slopes
  in order (p. 277), rounded to the nearest rank; `sigma` is that of the test below.
- `p_value`: two-sided, from the Mann-Kendall `S` (the number of rising pairs less the falling ones) with the normal
  approximation, the variance corrected for tied values and `S` moved towards 0 by one (continuity correction) (the
  same, p. 218 and 220; US EPA QA/G-9S, 2006, p. 108).
- `lag1`: the correlation of a year with the next in what is left when the slope is taken off. The test takes the years
  to be independent (USGS, p. 332); it is not corrected for, only warned about.

A trend needs `MIN_YEARS` years with a value, and they have to be `MIN_SHARE` of the years from the first to the last.
Pure Python: a series has some hundred years at most, so some ten thousand pairs.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

#: the fewest years with a value a trend is made of: about where the normal approximation of `S` begins to hold
MIN_YEARS: Final = 10
#: the share of the years from the first to the last with a value that have to have one, as a normal asks
MIN_SHARE: Final = 0.8
#: the quantile of the standard normal distribution of a 95 % interval
_Z95: Final = 1.959963984540054
#: `lag1` is warned about where it is larger than this over the square root of the number of years
_LAG1_Z: Final = 1.96


def lag1_is_large(lag1: float | None, n: int) -> bool:
    """Tell whether a year follows the one before more closely than independent years would by chance."""
    return lag1 is not None and lag1 > _LAG1_Z / math.sqrt(n)


def trend_of(years: Sequence[int], values: Sequence[float]) -> dict[str, Any]:
    """Make the trend of the values of some years, each year once and in ascending order.

    `slope_per_decade`, `ci95`, `p_value` and `lag1` are None where the years are too few (`MIN_YEARS`) or too far
    apart (`MIN_SHARE`); `n`, `first_year`, `last_year` and `missing_years` (the years between the first and the last
    without a value) are said either way.
    """
    n = len(years)
    first, last = (int(years[0]), int(years[-1])) if n else (None, None)
    span = int(years[-1] - years[0]) + 1 if n else 0
    answer: dict[str, Any] = {
        "slope_per_decade": None,
        "ci95": None,
        "p_value": None,
        "n": n,
        "first_year": first,
        "last_year": last,
        "missing_years": span - n,
        "lag1": None,
    }
    # in whole numbers: 0.8 * 15 is a hair over 12
    if n < MIN_YEARS or 100 * n < round(100 * MIN_SHARE) * span:
        return answer
    s = 0
    slopes = []
    for i in range(n - 1):
        x, y = years[i], values[i]
        for j in range(i + 1, n):
            rise = values[j] - y
            s += (rise > 0) - (rise < 0)
            slopes.append(rise / (years[j] - x))
    slopes.sort()
    pairs = len(slopes)
    middle = pairs // 2
    slope = slopes[middle] if pairs % 2 else (slopes[middle - 1] + slopes[middle]) / 2
    ties: dict[float, int] = {}
    for value in values:
        ties[value] = ties.get(value, 0) + 1
    variance = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties.values())) / 18
    sigma = math.sqrt(variance)
    z = (s - math.copysign(1, s)) / sigma if s and sigma else 0.0
    low = max(round((pairs - _Z95 * sigma) / 2) - 1, 0)
    high = min(round((pairs + _Z95 * sigma) / 2), pairs - 1)
    answer["slope_per_decade"] = _rounded(slope * 10)
    answer["ci95"] = [_rounded(slopes[low] * 10), _rounded(slopes[high] * 10)]
    # six digits, not six decimals: a p of 4e-13 is not 0
    answer["p_value"] = float(f"{math.erfc(abs(z) / math.sqrt(2)):.6g}")
    answer["lag1"] = _lag1(years, values, slope)
    return answer


def _lag1(years: Sequence[int], values: Sequence[float], slope: float) -> float | None:
    """Correlate each year with the next in what is left of the values without the slope; None where nothing is left.

    Only years that follow one another make a pair: across a missing year there is none.
    """
    rest = [value - slope * (year - years[0]) for year, value in zip(years, values, strict=True)]
    mean = sum(rest) / len(rest)
    rest = [value - mean for value in rest]
    total = sum(value * value for value in rest)
    # what is left of values on a straight line is the noise of the floats
    if total <= 1e-18 * max(1.0, sum(value * value for value in values)):
        return None
    together = sum(rest[i] * rest[i + 1] for i in range(len(rest) - 1) if years[i + 1] - years[i] == 1)
    return round(together / total, 3) + 0.0


def _rounded(value: float) -> float:
    """Round as the aggregates are, and write a zero without a sign."""
    return round(float(value), 6) + 0.0
