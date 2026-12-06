## wetterdienst.model.request

*module*

Core for timeseries information of a source.

### wetterdienst.model.request.limit_to_window

```python
limit_to_window(
    df: pl.DataFrame,
    start: dt.datetime | None,
    end: dt.datetime | None,
    end_buffer_days: int | None = None
) -> pl.DataFrame
```

Keep the rows of a station list whose record overlaps the window.

A row is left out when its `start_timestamp` is after the window, which is a historical fact, or its
`end_timestamp` is before the window by more than the buffer, which is the one thing the index cannot
state exactly for a station that is still reporting (see `TimeseriesValues._begins_after_window`). The
start is compared exactly, as the index publishes the first day with a reading: of DWD's stations with
the latest starts, the first reading of every one was on its `start_timestamp`, at daily, hourly and
monthly resolution. A bound the provider does not publish states nothing either way, so the row is kept.
Without a window (no `start` or no `end`) the list is returned as it is.

The buffer is `end_buffer_days` for every resolution, `0` comparing the end exactly. Where it is None,
the default of the resolution applies: two days, 62 for monthly and 732 for annual (`_END_LAG`).

This is the one rule of "has a record in the window": `filter_by_name` applies it with the
`station_window_end_buffer` option of the request, and so does the stations listing of the command line,
the REST API and MCP (`ui.core.limit_stations_to_window`).

### wetterdienst.model.request.require_window

```python
require_window(
    parameters: Iterable[ParameterModel],
    start: dt.datetime | None,
    end: dt.datetime | None
) -> None
```

Refuse the datasets that are read by a window when the request has none (GH-3562).

A dataset marked `date_required` is asked for by a window. Asked for values without one the library used to answer
an empty frame, or whatever slice the provider chose, which a caller could not tell from a source that has
nothing. This is the one check for the library (`TimeseriesValues`) and for the REST API, the
command line and MCP (`_get_stations_request`), which word the same refusal in terms of their `timestamp`.
Listing the stations of such a dataset needs no window and does not come here.

**Raises**

| type | description |
| --- | --- |
| DateRequiredError | when a dataset of the parameters is `date_required` and `start` or `end` is missing. It names the datasets and what to pass. |

### wetterdienst.model.request.add_resolution_and_dataset

```python
add_resolution_and_dataset(
    df: pl.DataFrame,
    datasets: Sequence[tuple[str, str]],
    provider: str = 'the provider'
) -> pl.DataFrame
```

Give the stations a provider handed the core their ``resolution`` and ``dataset`` (GH-2627).

A provider that has one catalogue for all its datasets hands it over as it is, and a station is then a station
of every requested dataset: the frame is copied once per ``(resolution, dataset)`` of the request, in the order
of the pairs, and each copy gets the two columns as Strings. A provider whose catalogue differs per dataset
(or per resolution) hands frames that carry the two columns already, and they are left alone.

A frame without a row is returned as it is: it is no stations, and tagging it is what polars before 2.0 does
wrongly (a column-less frame given a literal has one row there, none from 2.0 on).

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | what ``_all`` collected. |
| `datasets` | Sequence[tuple[str, str]] | the ``(resolution name, dataset name)`` pairs of the request, each once. |
| `provider` | str | the name to put in a message, the provider's class. |

**Returns**

| type | description |
| --- | --- |
| pl.DataFrame | The frame with the two columns, which the shaping then orders. |

**Raises**

| type | description |
| --- | --- |
| ProviderContractError | the frame has one of ``resolution`` and ``dataset`` but not the other. The core cannot tell which half of a pair is missing, so it does not guess. |

### wetterdienst.model.request.shape_stations_frame

```python
shape_stations_frame(
    df: pl.DataFrame,
    columns: Sequence[str],
    provider: str = 'the provider'
) -> pl.DataFrame
```

Make the frame a provider handed the core as its stations the stations frame (GH-2627).

Done once here so that a provider need not: the columns are the ones named, in their order (a column the
provider left out is null, typed where `STATIONS_SCHEMA` declares it, and any other is dropped, with a debug
line naming it); a column of `STATIONS_SCHEMA` is cast to its dtype, a naive ``start_timestamp`` or
``end_timestamp`` being read as UTC and a zoned one converted to it, and a column the schema does not know (a
provider's own) is kept as it is handed. A frame that is the stations frame already comes out unchanged.

A frame without a row is no stations and is the same answer whatever it holds: a bare ``pl.DataFrame()``, a
frame with the columns and none of the rows, or with columns of ``Null`` dtype (what polars makes of an empty
list). All of them come out as the empty frame of the columns, whose dtypes are those of `STATIONS_SCHEMA`
(a String for a column that is not in it), and no columns are required of it.

A cell of ``latitude``, ``longitude`` or ``elevation`` that is no number (a text such as ``"n/a"``) is no error:
it becomes null, and one debug line per column says how many did.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | what ``_all`` collected, with or without rows. |
| `columns` | Sequence[str] | the columns of the stations frame, which are the request's ``_base_columns``. |
| `provider` | str | the name to put in a message, the provider's class. |

**Returns**

| type | description |
| --- | --- |
| pl.DataFrame | The frame with exactly the named columns, in their order. |

**Raises**

| type | description |
| --- | --- |
| ProviderContractError | ``resolution``, ``dataset`` or ``station_id`` is missing (`all()` has added the first two to a frame that has neither, see `add_resolution_and_dataset`), or a column of `STATIONS_SCHEMA` has a type that cannot be made the declared one (a timestamp that is a string or an integer, a latitude that is a list). A frame without a row is never one. |

### wetterdienst.model.request.answer_cut_to_window

```python
answer_cut_to_window() -> Iterator[None]
```

Say, while the stations of an answer are selected, that the answer is cut to the window of the request.

Stations a provider lists without a position are warned about where the answer holds them or a search by place had
to leave them out (`TimeseriesRequest._warn_unplaced`); for an answer cut to the window, only the stations that
survive the cut count. A stations listing, the values of stations and an interpolation or a summary are cut
that way: the user interfaces select their stations in this context (`ui.core.get_stations`), and
`interpolate` and `summarize` rank theirs in it.

### wetterdienst.model.request.TimeseriesRequest

*class*

Core class for timeseries information of a source.

#### wetterdienst.model.request.TimeseriesRequest.metadata

```python
metadata: MetadataModel
```

#### wetterdienst.model.request.TimeseriesRequest.parameters

```python
parameters: _PARAMETER_TYPE
```

#### wetterdienst.model.request.TimeseriesRequest.start

```python
start: _DATETIME_TYPE = None
```

#### wetterdienst.model.request.TimeseriesRequest.end

```python
end: _DATETIME_TYPE = None
```

#### wetterdienst.model.request.TimeseriesRequest.settings

```python
settings: Settings | dict[str, Any] = field(default_factory=Settings)
```

#### wetterdienst.model.request.TimeseriesRequest.periods

```python
periods: _PERIODS_TYPE = None
```

#### wetterdienst.model.request.TimeseriesRequest.options

```python
options: Options | dict[str, Any] | None = field(default=None, kw_only=True)
```

#### wetterdienst.model.request.TimeseriesRequest.on_unknown

```python
on_unknown: Literal['raise', 'warn'] = field(default='raise', kw_only=True)
```

#### wetterdienst.model.request.TimeseriesRequest.stations_have_positions

```python
stations_have_positions: bool = True
```

#### wetterdienst.model.request.TimeseriesRequest.datasets_without_positions

```python
datasets_without_positions: frozenset[str] = frozenset()
```

#### wetterdienst.model.request.TimeseriesRequest.datasets_without_names

```python
datasets_without_names: frozenset[str] = frozenset()
```

#### wetterdienst.model.request.TimeseriesRequest.station_list_bounds_hold

```python
station_list_bounds_hold: bool = True
```

#### wetterdienst.model.request.TimeseriesRequest.station_list_bounds_note

```python
station_list_bounds_note: str | None = None
```

#### wetterdienst.model.request.TimeseriesRequest.interpolatable_parameters

```python
interpolatable_parameters: ClassVar = INTERPOLATABLE_PARAMETERS
```

#### wetterdienst.model.request.TimeseriesRequest.available_periods

```python
available_periods(cls) -> set[Period]
```

Periods the provider publishes, across all of its datasets.

#### wetterdienst.model.request.TimeseriesRequest.published_periods

```python
published_periods: set[Period]
```

Periods published for the datasets this request resolved to.

#### wetterdienst.model.request.TimeseriesRequest.convert_timestamps

```python
convert_timestamps(
    start: _DATETIME_TYPE,
    end: _DATETIME_TYPE
) -> tuple[None, None] | tuple[dt.datetime, dt.datetime]
```

Convert timestamps to datetime objects in UTC.

A naive bound is read as UTC and an aware one is converted to it, whatever its zone: a named
zone (``ZoneInfo("Europe/Vilnius")``) or a fixed offset keeps its instant and loses its zone.
The values are UTC, so a bound in any other zone could not be compared with them, and a
provider that formats or floors a bound -- by its year, its date -- would do so in the
caller's zone rather than the one the values are in.

A bound that names a span and nothing finer is the whole span, as the ``timestamp`` of the REST API,
the command line and MCP reads it (`parse_date_window`, GH-3133): a `datetime.date` or a string such
as ``"2026-01-31"`` is the day, ``"2026-01"`` the month and ``"2026"`` the year. ``start`` is the
first instant of the span and ``end`` the last, ``23:59:59.999999`` UTC, so ``end="2026-01-31"``
includes the readings of the 31st and ``end="2026-01"`` those of the whole of January. A `datetime`,
or a string with a time (``"2026-01-31T00:00"``), is that instant and no more.

A bound given alone is the whole window, ``start`` as much as ``end``: an instant is a window of
one instant (``start == end``) and a date, month or year is the whole span. It is not an open end.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `start` | _DATETIME_TYPE | Start of the request, an ISO 8601 string, a date or a datetime. |
| `end` | _DATETIME_TYPE | End of the request, an ISO 8601 string, a date or a datetime. |

**Returns**

| type | description |
| --- | --- |
| tuple[None, None] \\| tuple[dt.datetime, dt.datetime] | tuple[None, None] \| tuple[dt.datetime, dt.datetime]: Start and end of the request. |

**Raises**

| type | description |
| --- | --- |
| TypeError | a bound is neither a string, a date nor a datetime, an int such as ``2020`` among them. |
| InvalidTimeIntervalError | a string is no day, month, year or time (a `ValueError`). |

#### wetterdienst.model.request.TimeseriesRequest.is_configured

```python
is_configured(cls) -> bool
```

Return True if this provider's required credentials are present (env var / settings).

This is a cheap, offline check. Override in subclasses that require authentication.

#### wetterdienst.model.request.TimeseriesRequest.is_valid

```python
is_valid(cls, settings: Settings | None = None) -> bool | None
```

Tell whether the provider accepts its credentials.

Returns True if the provider accepted them, False if it rejected them, and None if the
probe could not tell (no network, a timeout, a rate limit, an outage): only an answer
that says the credentials are refused makes them invalid.

This may perform a lightweight network probe and should cache the result.
Only called when is_configured() is True. Override in auth-requiring subclasses.
The optional `settings` argument lets callers pass a custom Settings instance;
implementations that ignore it fall back to Settings() internally.

#### wetterdienst.model.request.TimeseriesRequest.discover

```python
discover(
    cls,
    resolutions: str | Resolution | ResolutionModel | Sequence[str | Resolution | ResolutionModel] | None = None,
    datasets: str | DatasetModel | Sequence[str | DatasetModel] | None = None
) -> dict[str, CoverageResolution]
```

Discover metadata for the given resolutions and datasets.

Each level carries its own description, so the shape has a place for one::

    {resolution: {"description": ..., "datasets": {dataset: {"description": ...,
     "parameters": [{"name": ..., "name_original": ..., "unit_type": ..., "unit": ...,
     "description": ...}]}}}}

`unit` is the unit the values come back in for a caller who passes no options: the target of the
`unit_type` in the unit converter `values` and `glossary` build from the environment
(`WD_TS_UNIT_TARGETS`, `WD_TS_CONVERT_UNITS`), so `dwd/road` reports `degree_celsius` and
`millimeter_per_hour`. `unit_source` is the unit the provider publishes the parameter in
(`degree_kelvin`, `millimeter_per_second`), which the values come in with `convert_units` off. It is
there only where it differs from `unit`: absent means the same, which keeps the answer from repeating
itself for the parameters nothing converts. A `unit_targets` a caller passes to `values` is not followed,
this taking no options.

Names are matched by either name of a resolution or dataset, in any case.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `resolutions` | str \| Resolution \| [`ResolutionModel`](#wetterdienstmodelmetadataresolutionmodel) \| Sequence[str \| Resolution \| [`ResolutionModel`](#wetterdienstmodelmetadataresolutionmodel)] \| None | Resolutions to discover metadata for. |
| `datasets` | str \| [`DatasetModel`](#wetterdienstmodelmetadatadatasetmodel) \| Sequence[str \| [`DatasetModel`](#wetterdienstmodelmetadatadatasetmodel)] \| None | Datasets to discover metadata for. |

**Returns**

| type | description |
| --- | --- |
| dict[str, [`CoverageResolution`](#wetterdienstmodelmetadatacoverageresolution)] | Metadata for the given resolutions and datasets. |

**Raises**

| type | description |
| --- | --- |
| MetadataNotFoundError | a resolution or dataset the network does not have, a dataset being looked for in the resolutions asked for. |

#### wetterdienst.model.request.TimeseriesRequest.all

```python
all(self) -> StationsResult
```

Get all stations.

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | All stations. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_station_id

```python
filter_by_station_id(self, station_id: str | tuple[str, ...] | list[str]) -> StationsResult
```

Filter stations by station_id.

The stations come back in the order of the catalogue, not in the order the ids are given
(``["00003", "00001"]`` is ``00001`` then ``00003``): sort the frame for another order.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `station_id` | str \| tuple[str, ...] \| list[str] | Station id or list of station ids. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Filtered stations, in catalogue order. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_wmo_id

```python
filter_by_wmo_id(self, wmo_id: str | int | Sequence[str | int]) -> StationsResult
```

Filter stations by the WMO number they report under (the ``wmo_id`` column).

Every station that has the number comes back, with a row for each requested dataset: one number may be
on several stations (NOAA lists the same station under more than one id), so a search is not one answer.
The stations come back in the order of the catalogue. A number the request has no station for is left out
and named in an ``unknown-station`` warning, and the result may be empty; a provider that publishes no WMO
numbers (the column is null) has none to find.

As `filter_by_station_id`, it selects among the whole list, whatever the window of the request.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `wmo_id` | str \| int \| Sequence[str \| int] | One WMO number or several, as text or as numbers. One to five digits are read as the number with its leading zeros: ``1001`` and ``"01001"`` are Jan Mayen. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | The stations that have a number, in catalogue order. |

**Raises**

| type | description |
| --- | --- |
| ValueError | a number is no WMO number (not digits, or more than five). |
| TypeError | a number is neither a text nor a number. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_wigos_id

```python
filter_by_wigos_id(self, wigos_id: str | Sequence[str]) -> StationsResult
```

Filter stations by their WIGOS station identifier (the ``wigos_id`` column).

As `filter_by_wmo_id`, for ``<series>-<issuer>-<issue number>-<local id>``. The identifier is read as the
column writes it, with the issuer and the numbers without leading zeros: ``0-056-101-01002`` finds
``0-56-101-01002``.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `wigos_id` | str \| Sequence[str] | One identifier or several. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | The stations that have an identifier, in catalogue order. |

**Raises**

| type | description |
| --- | --- |
| ValueError | an identifier is no WIGOS station identifier. |
| TypeError | an identifier is not a text. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_icao_id

```python
filter_by_icao_id(self, icao_id: str | Sequence[str]) -> StationsResult
```

Filter stations by their ICAO location indicator (the ``icao_id`` column).

As `filter_by_wmo_id`, for the four letters of an aerodrome. The case does not matter: ``eddh`` finds
``EDDH``. One code may be on several stations (DWD lists five of its MOSMIX codes twice).

**Parameters**

| name | type | description |
| --- | --- | --- |
| `icao_id` | str \| Sequence[str] | One code or several. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | The stations that have a code, in catalogue order. |

**Raises**

| type | description |
| --- | --- |
| ValueError | a code is not four letters. |
| TypeError | a code is not a text. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_region

```python
filter_by_region(self, region: str | Sequence[str]) -> StationsResult
```

Filter stations by the ``region`` their provider lists them under (GH-4418).

The region is the source's, not a place: DWD's ``Hamburg`` is the nine stations of the city and also a
lightship, a platform and a buoy in the North Sea, each with the position the answer holds. Every station of
the region comes back, with a row for each requested dataset, in the order of the catalogue. The list says
what a region is called (the ``region`` column of `all`): ``Hamburg`` on ``dwd/observation``, ``HH`` on
``dwd/road``.

A region is compared as a name is, whole: without regard to case, accents or transliteration, and with a
hyphen or a space counting as one (``hamburg``, ``baden wuerttemberg`` and ``COTES D'ARMOR`` are regions). Not
fuzzily, and no table of other languages' names is behind it: ``Hesse`` is no ``Hessen``.

As `filter_by_station_id` it selects among the whole list, whatever the window of the request, so that a
region with no station in the window is an empty result, not an unknown region.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `region` | str \| Sequence[str] | One region or several, as the list writes them (a text is one region, a comma in it is no separator). |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | The stations of the regions, in catalogue order. |

**Raises**

| type | description |
| --- | --- |
| UnknownRegionError | a region is none of the list's. It names them, the closest regions of the list and the regions there are. |
| NoRegionsError | the stations of the requested parameters have no region (the column is null). An `UnknownRegionError` as well. |
| RegionListingIncompleteError | no region was found, the list is empty or none of its stations has a region, and the lookup of the stations went without a listing that may hold it (`dwd/observation`, `dwd/derived`; a directory whose files name stations that are all in the list cannot), so it is not known to be unknown: an `UpstreamError`, as for a station asked for by its id. |
| ValueError | no region is named, or one is blank. |
| TypeError | a region is not a text. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_name

```python
filter_by_name(
    self,
    name: str,
    rank: int = DEFAULT_NAME_RANK,
    threshold: float = 0.8,
    df_all: pl.DataFrame | None = None
) -> StationsResult
```

Filter stations by name.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `name` | str | Name of the station. |
| `rank` | int | Maximum number of stations to return (default `DEFAULT_NAME_RANK`, the best match). The `stations` listing of the command line and the REST API takes the best `DEFAULT_NAME_RANK_LISTING` (5) instead: pass `rank=5` for the same. A station is one match however many datasets (rows) it has, and two stations that share a name are two. The rows come back best match first: a name that holds the whole query as a run of whole words first (matching at any threshold below 1), then the others; within each, equal scores the closer whole name first, a tie on both ordered by `station_id`. |
| `threshold` | float | Threshold for the fuzzy search. The name and the station names are compared without regard to case and diacritics, an umlaut written out counting as the umlaut: "koeln", "Koln" and "Köln" all find "Köln" (`wetterdienst.util.names`). |
| `df_all` | pl.DataFrame \| None | The stations to match the name against, where not every station of the request. Default: all of them. Whichever the frame, the window of the request (`start` and `end`) is applied to it first, by the rule of `limit_to_window`: a station whose record ends before the window or begins after it is not matched, so that the best match is a station that can have a reading in it and not one that closed long ago (GH-3026). The end a catalogue publishes lags a station that is still reporting, so a station is kept until the end is that far before the window: two days, 62 for monthly and 732 for annual, or the `station_window_end_buffer` option (days, 0 for the exact end) for every resolution. The start is compared exactly. A frame that has been through the window already is left as it is by a second pass. The other filters (`filter_by_station_id`, `filter_by_rank`, `filter_by_distance`, `filter_by_bbox`, `filter_by_sql`) select among the whole list, whatever the window. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Filtered stations. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_rank

```python
filter_by_rank(
    self,
    latlon: tuple[float, float],
    rank: int,
    df_all: pl.DataFrame | None = None
) -> StationsResult
```

Filter stations by rank.

Rank is defined by distance to the requested point. The resulting
``StationsResult.df`` holds **all** stations with a position sorted by
distance, not just ``rank`` rows; a station without a latitude or longitude
has no distance and is left out (a provider whose end timestamps are exact may cut the list to the stations
with a record in the window first, see ``_stations_to_search``). Because we cannot know upfront which
stations actually carry data for the request, the ``rank`` limit is applied
lazily while collecting values. Value collection walks the distance-sorted
stations and stops once ``rank`` stations that returned anything have been
consumed. The stations that ended up contributing values are then exposed via
``ValuesResult.df_stations``.

In other words, use ``stations.values().all().df_stations`` (not
``stations.df``) to see the ``rank`` closest stations that actually returned
data. Enable the option ``skip_empty`` to walk past a station that returned data but
too little of it, as ``skip_threshold`` and ``skip_criteria`` define.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `latlon` | tuple[float, float] | Latitude and longitude for the requested point, within -90..90 and -180..180 degrees. |
| `rank` | int | Number of stations requested. |
| `df_all` | pl.DataFrame \| None | This request's own ``all().df``, for a caller that has it already; built here where left out. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Stations sorted by distance (see note above on ``rank``). |

**Raises**

| type | description |
| --- | --- |
| LocationOutOfRangeError | Where the latitude or the longitude is outside that range, or is NaN. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_distance

```python
filter_by_distance(
    self,
    latlon: tuple[float, float],
    distance: float,
    unit: str = 'km',
    df_all: pl.DataFrame | None = None
) -> StationsResult
```

Filter stations by distance.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `latlon` | tuple[float, float] | Latitude and longitude for the requested point, within -90..90 and -180..180 degrees. |
| `distance` | float | Maximum distance to the requested point. |
| `unit` | str | Unit of the distance. |
| `df_all` | pl.DataFrame \| None | This request's own ``all().df``, for a caller that has it already; built here where left out. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Filtered stations. |

**Raises**

| type | description |
| --- | --- |
| LocationOutOfRangeError | Where the latitude or the longitude is outside that range, or is NaN. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_bbox

```python
filter_by_bbox(self, left: float, bottom: float, right: float, top: float) -> StationsResult
```

Filter stations by bounding box.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `left` | float | Left border of the bounding box. |
| `bottom` | float | Bottom border of the bounding box. |
| `right` | float | Right border of the bounding box. |
| `top` | float | Top border of the bounding box. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Filtered stations. |

#### wetterdienst.model.request.TimeseriesRequest.filter_by_sql

```python
filter_by_sql(self, sql: str) -> StationsResult
```

Filter stations by SQL query.

The condition runs in DuckDB on a restricted connection (see `wetterdienst.io.sql_filter.filter_by_sql`);
the restrictions are defence in depth, not a sandbox: never pass text from someone you do not trust. The time
a condition runs, memory outside DuckDB's limit and the process itself are not protected.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `sql` | str | SQL query to filter stations by. |

**Returns**

| type | description |
| --- | --- |
| [`StationsResult`](#wetterdienstmodelresultstationsresult) | Filtered stations. |

#### wetterdienst.model.request.TimeseriesRequest.interpolate

```python
interpolate(
    self,
    latlon: tuple[float, float],
    elevation: float | None = None
) -> InterpolatedValuesResult
```

Interpolate values across multiple stations.

Interpolation means we interpolate the values of the closest available stations to the requested point.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `latlon` | tuple[float, float] | Latitude and longitude for the requested point. |
| `elevation` | float \| None | Elevation of the requested point in metres above sea level. Given, the quantities that fall with elevation -- air temperature, dew point -- are brought from each station's altitude to this one before being interpolated, which is what tells a valley reading from a summit one. Left out, the readings are interpolated as they come. |

**Returns**

| type | description |
| --- | --- |
| [`InterpolatedValuesResult`](#wetterdienstmodelresultinterpolatedvaluesresult) | Interpolated values. |

**Raises**

| type | description |
| --- | --- |
| NoStationsWithElevationError | Where an elevation is asked about and leaving out the stations whose elevation the provider does not report leaves nothing that can answer it. A few providers report no elevation for any station. |
| RequestError | Where the elevation is NaN or infinite. |

#### wetterdienst.model.request.TimeseriesRequest.interpolate_by_station_id

```python
interpolate_by_station_id(
    self,
    station_id: str,
    elevation: float | None = None
) -> InterpolatedValuesResult
```

Use .interpolate with station_id instead of latlon.

Answers at the station's own altitude unless told another: naming a point by a station
names its elevation as well, and it is the one case where an interpolation knows the elevation
of its target without being told. For the reading uncorrected, pass the station's
coordinates to `interpolate` instead.

**Raises**

| type | description |
| --- | --- |
| NoStationsWithElevationError | Where leaving out the stations of unknown elevation leaves nothing that can answer at this station's altitude. There is no elevation to omit here, so the reading as it came is asked for by coordinates: pass the station's own to `interpolate`. |
| LocationOutOfRangeError | Where the station has no position, such as a NOAA GHCN hourly station listed at 0.0, 0.0 or named BOGUS. |

#### wetterdienst.model.request.TimeseriesRequest.summarize

```python
summarize(
    self,
    latlon: tuple[float, float],
    elevation: float | None = None
) -> SummarizedValuesResult
```

Summarize values across multiple stations.

Summarize means we take any available data of the closest station as representative for the timestamp.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `latlon` | tuple[float, float] | Latitude and longitude for the requested point, within -90..90 and -180..180 degrees as on the REST API; the poles are allowed, since the nearest station is picked with no projection. |
| `elevation` | float \| None | Elevation of the requested point in metres above sea level. Given, a reading of a quantity that falls with height is brought from the station's altitude to this one -- which matters more here than in an interpolation, one station's reading standing for the point with nothing to soften the difference. |

**Returns**

| type | description |
| --- | --- |
| [`SummarizedValuesResult`](#wetterdienstmodelresultsummarizedvaluesresult) | Summarized values. |

**Raises**

| type | description |
| --- | --- |
| LocationOutOfRangeError | Where the latitude or the longitude is outside that range, or is NaN. |
| NoStationsWithElevationError | Where an elevation is asked about and leaving out the stations whose elevation the provider does not report leaves nothing that can answer it. A few providers report no elevation for any station. |
| RequestError | Where the elevation is NaN or infinite. |
| LocationOutOfRangeError | Where the latitude or longitude is NaN or infinite. |

#### wetterdienst.model.request.TimeseriesRequest.summarize_by_station_id

```python
summarize_by_station_id(
    self,
    station_id: str,
    elevation: float | None = None
) -> SummarizedValuesResult
```

Use .summarize with station_id instead of latlon.

Answers at the station's own altitude unless told another, as `interpolate_by_station_id`
does.

**Raises**

| type | description |
| --- | --- |
| NoStationsWithElevationError | Where leaving out the stations of unknown elevation leaves nothing that can answer at this station's altitude. There is no elevation to omit here, so the reading as it came is asked for by coordinates: pass the station's own to `summarize`. |
| LocationOutOfRangeError | Where the station has no position, as `interpolate_by_station_id` says, or one outside -90..90 and -180..180 degrees, as `summarize` says. |

#### wetterdienst.model.request.TimeseriesRequest.__init__

```python
__init__(
    self,
    parameters: _PARAMETER_TYPE,
    start: _DATETIME_TYPE = None,
    end: _DATETIME_TYPE = None,
    settings: Settings | dict[str, Any] = Settings(),
    periods: _PERIODS_TYPE = None,
    _base_columns: ClassVar = tuple(STATIONS_SCHEMA),
    interpolatable_parameters: ClassVar = INTERPOLATABLE_PARAMETERS,
    options: Options | dict[str, Any] | None = None,
    on_unknown: Literal['raise', 'warn'] = 'raise'
) -> None
```
