# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which stations a summary reads (GH-5169).

A summary takes, at each timestamp, the value of the nearest station that has one, so it needs no more stations once
every timestamp of every parameter has a value. While one is missing it reads at least what it read before GH-5169
(`collection_is_done`, which `geo_num_additional_stations` and `geo_min_gain_of_value_pairs` move), and further only
while a station not yet read may fill one going by the dates of the station list. A station is never passed over for
its dates alone: a list's dates can lag what the station holds, and the value of a timestamp is the nearest station's.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, NamedTuple

import polars as pl

from wetterdienst.core.util import (
    can_answer_at_elevation,
    collection_is_done,
    height_correction_for,
    parameters_awaiting_a_station,
    parameters_out_of_range,
)
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.metadata import ParameterModel

if TYPE_CHECKING:
    from collections.abc import Callable

    from wetterdienst.core.util import HeightCorrection, StationsInReach, _ParameterData
    from wetterdienst.model.result import StationsResult
    from wetterdienst.options import Options

ParameterKey = tuple[str, str, str]

#: a timestamp this recent, and newer than every value read, is taken as not published yet and is read for no further,
#: since a list can say a station reports up to today (GHCN gives a year) while the source lags. Counted from the
#: timestamp, which is the start of its month or year, so longer for those: they are published once they are over
_PUBLICATION_LAG = dt.timedelta(days=30)
_PUBLICATION_LAG_OF = {Resolution.MONTHLY.value: dt.timedelta(days=62), Resolution.ANNUAL.value: dt.timedelta(days=457)}


class _Listed(NamedTuple):
    """The dates a station list gives a station for one dataset; None for a side it does not state."""

    start: dt.datetime | None
    end: dt.datetime | None


def _listed_dates(df_stations_ranked: pl.DataFrame, *, bounds_hold: bool) -> dict[tuple[str, str, str], _Listed]:
    """Give the dates of each station and dataset, widened to whole periods; none where the list's bounds state nothing.

    A station can have several rows for a dataset (one for each period): the widest counts, and a row that states no
    date leaves that side open.
    """
    listed: dict[tuple[str, str, str], _Listed] = {}
    dated = bounds_hold and {"start_timestamp", "end_timestamp"} <= set(df_stations_ranked.columns)
    for row in df_stations_ranked.iter_rows(named=True):
        key = (row["station_id"], row["resolution"], row["dataset"])
        start = row["start_timestamp"] if dated else None
        end = row["end_timestamp"] if dated else None
        if start is not None:
            start = start.replace(hour=0, minute=0, second=0, microsecond=0)
            if row["resolution"] == Resolution.MONTHLY.value:
                start = start.replace(day=1)
            elif row["resolution"] == Resolution.ANNUAL.value:
                start = start.replace(month=1, day=1)
        if end is not None:
            end = end.replace(hour=23, minute=59, second=59, microsecond=999999)
        if (seen := listed.get(key)) is not None:
            start = None if start is None or seen.start is None else min(start, seen.start)
            end = None if end is None or seen.end is None else max(end, seen.end)
        listed[key] = _Listed(start, end)
    return listed


class SummaryWalk:
    """Tell for each station of the ranking, in its order, whether a summary reads it."""

    def __init__(
        self,
        stations_ranked: StationsResult,
        stations_by_id: dict[str, dict],
        counts: dict[ParameterKey, StationsInReach],
        param_dict: dict[ParameterKey, _ParameterData],
        *,
        grid: Callable[[str], pl.Series],
        elevation: float | None,
    ) -> None:
        """Hold the ranking and the parameter data the walk fills, which is read anew at each station.

        Args:
            stations_ranked: the stations the walk reads, ranked by distance
            stations_by_id: one row per station, in the order the walk reads them
            counts: what each parameter has in its radius (`count_stations_in_reach`)
            param_dict: the columns each parameter took so far
            grid: gives the timestamps the answer has for a resolution name; asked once a station has given values
            elevation: the elevation asked about

        """
        request = stations_ranked.request
        self._options: Options = stations_ranked.options
        self._stations_by_id = stations_by_id
        # the order of `values().query()`: the stations as the ranking first names them
        self._order = stations_ranked.df.get_column("station_id").unique(maintain_order=True).to_list()
        self._position = {station_id: position for position, station_id in enumerate(self._order)}
        self._counts = counts
        self._param_dict = param_dict
        self._grid = grid
        self._elevation = elevation
        self._dates = _listed_dates(stations_ranked.df, bounds_hold=request._station_list_bounds_hold)  # noqa: SLF001
        unit_converter = stations_ranked.values()._unit_converter  # noqa: SLF001
        self._corrections: dict[ParameterKey, HeightCorrection] = {
            (parameter.dataset.resolution.name, parameter.dataset.name, parameter.name): height_correction_for(
                parameter, unit_converter, convert_units=self._options.convert_units
            )
            for parameter in request.parameters
            if isinstance(parameter, ParameterModel)
        }
        self._now = dt.datetime.now(dt.UTC)
        #: no station from here on can fill a missing timestamp; nothing more is read, so it stays so
        self._exhausted = False

    def passes_over(self, station_id: str) -> bool:
        """Say whether the walk leaves the station unread, going by what the stations before it gave."""
        if self._exhausted:
            return True
        distance = self._stations_by_id[station_id]["distance"]
        # the parameters a station this far out can still be taken for
        wanted = [
            key
            for key, in_reach in self._counts.items()
            # as the walk asks it: nothing is beyond a radius that is NaN
            if in_reach.total and not distance > self._options.geo_station_distance_for(key[2], key[0])
        ]
        if all(key in self._param_dict and self._missing(key).is_empty() for key in wanted):
            return True
        awaiting = parameters_awaiting_a_station(
            self._counts, self._param_dict, self._options, self._elevation, distance
        )
        out_of_range = parameters_out_of_range(self._param_dict, self._options, distance)
        if not collection_is_done(self._param_dict, awaiting, out_of_range):
            return False
        gaps = {key: missing for key in wanted if not (missing := self._missing(key)).is_empty()}
        if not any(self._could_give(station_id, key) for key in gaps):
            return True
        for key, gap in gaps.items():
            timestamps = self._reportable(key, gap)
            first, last = self._values_span(key)
            if any(
                self._listed_over(later, key, timestamps, first, last)
                for later in self._order[self._position[station_id] :]
            ):
                return False
        # once, and not again for each station left, which would cost the square of their number
        self._exhausted = True
        return True

    def _missing(self, key: ParameterKey) -> pl.Series:
        """Give the timestamps of the answer that have no value for the parameter yet, in order."""
        grid = self._grid(key[0])
        param_data = self._param_dict.get(key)
        if param_data is None or param_data.values.width < 2:
            return grid
        columns = param_data.values.drop("timestamp")
        return grid.filter(columns.select(pl.all_horizontal(pl.all().is_null())).to_series())

    def _reportable(self, key: ParameterKey, missing: pl.Series) -> pl.Series:
        """Where the grid is finer than the source, leave the missing timestamps at a time of day that has a value.

        It is hourly for `subdaily`, which DWD reports three times a day, and a list without dates is a forecast's, where
        MOSMIX gives some elements every three to twenty-four hours. No station fills the hours between, and reading on
        for them would read every station in reach. Elsewhere, and while there is no value yet, every one is left.
        """
        dataset_dates = (self._dates.get((station_id, key[0], key[1])) for station_id in self._order)
        if key[0] != Resolution.SUBDAILY.value and any(d and (d.start or d.end) for d in dataset_dates):
            return missing
        param_data = self._param_dict.get(key)
        if param_data is None or param_data.values.width < 2:
            return missing
        columns = param_data.values.drop("timestamp")
        seen = param_data.values.get_column("timestamp").filter(
            columns.select(pl.any_horizontal(pl.all().is_not_null())).to_series()
        )
        if seen.is_empty():
            return missing
        return missing.filter(missing.dt.time().is_in(seen.dt.time().unique().to_list()))

    def _could_give(self, station_id: str, key: ParameterKey) -> bool:
        """Say whether the station has the parameter's dataset within its radius and can answer at the elevation."""
        station = self._stations_by_id[station_id]
        if (station_id, key[0], key[1]) not in self._dates:
            return False
        if station["distance"] > self._options.geo_station_distance_for(key[2], key[0]):
            return False
        return can_answer_at_elevation(station.get("elevation"), self._corrections[key], self._elevation)

    def _listed_over(
        self,
        station_id: str,
        key: ParameterKey,
        missing: pl.Series,
        first: dt.datetime | None,
        last: dt.datetime | None,
    ) -> bool:
        """Say whether the list's dates let the station fill one of the missing timestamps (in order).

        `first` and `last` are the first and the last timestamp the parameter has a value at. Where the list states no
        date, only a timestamp between them can be filled. Otherwise it is one the dates cover that is neither in the
        future nor so recent that no station has shown it.
        """
        if not self._could_give(station_id, key):
            return False
        listed = self._dates[(station_id, key[0], key[1])]
        if listed.start is None and listed.end is None:
            if first is None or last is None:
                return False
            position = missing.search_sorted(first, side="right")
            return position < len(missing) and missing[position] < last
        latest = self._now - _PUBLICATION_LAG_OF.get(key[0], _PUBLICATION_LAG)
        if last is not None:
            latest = max(latest, min(last, self._now))
        if listed.end is not None:
            latest = min(latest, listed.end)
        position = 0 if listed.start is None else missing.search_sorted(listed.start, side="left")
        return position < len(missing) and missing[position] <= latest

    def _values_span(self, key: ParameterKey) -> tuple[dt.datetime | None, dt.datetime | None]:
        """Give the first and the last timestamp the parameter has a value at."""
        param_data = self._param_dict.get(key)
        if param_data is None or param_data.values.width < 2:
            return None, None
        columns = param_data.values.drop("timestamp")
        with_value = param_data.values.get_column("timestamp").filter(
            columns.select(pl.any_horizontal(pl.all().is_not_null())).to_series()
        )
        if with_value.is_empty():
            return None, None
        return with_value.item(0), with_value.item(-1)
