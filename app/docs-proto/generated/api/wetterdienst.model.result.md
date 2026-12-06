## wetterdienst.model.result

*module*

Result classes for timeseries data.

### wetterdienst.model.result.StationsFilter

*class* (Enum)

Enumeration for stations filter.

This should help determine why only a subset of stations was returned.

#### wetterdienst.model.result.StationsFilter.ALL

```python
ALL = 'all'
```

#### wetterdienst.model.result.StationsFilter.BY_STATION_ID

```python
BY_STATION_ID = 'by_station_id'
```

#### wetterdienst.model.result.StationsFilter.BY_NAME

```python
BY_NAME = 'by_name'
```

#### wetterdienst.model.result.StationsFilter.BY_REGION

```python
BY_REGION = 'by_region'
```

#### wetterdienst.model.result.StationsFilter.BY_WMO_ID

```python
BY_WMO_ID = 'by_wmo_id'
```

#### wetterdienst.model.result.StationsFilter.BY_WIGOS_ID

```python
BY_WIGOS_ID = 'by_wigos_id'
```

#### wetterdienst.model.result.StationsFilter.BY_ICAO_ID

```python
BY_ICAO_ID = 'by_icao_id'
```

#### wetterdienst.model.result.StationsFilter.BY_RANK

```python
BY_RANK = 'by_rank'
```

#### wetterdienst.model.result.StationsFilter.BY_DISTANCE

```python
BY_DISTANCE = 'by_distance'
```

#### wetterdienst.model.result.StationsFilter.BY_BBOX

```python
BY_BBOX = 'by_bbox'
```

#### wetterdienst.model.result.StationsFilter.BY_SQL

```python
BY_SQL = 'by_sql'
```

### wetterdienst.model.result.describe_producer

```python
describe_producer() -> _Producer
```

Give the `producer` block of an answer: this library, its version and where it is documented.

### wetterdienst.model.result.describe_provider

```python
describe_provider(
    terms: _ProviderTerms | ProviderTerms,
    data_updated_at: datetime | None = None,
    derived: bool = False,
    calculated: str | None = None,
    image_note: str | None = None
) -> _Metadata
```

Give the `provider` and `producer` blocks of an answer: who published the data, under which terms, and us.

And `data_updated_at`, the date the source states for the data, where the answer has one, and the
`processing_note` that says what wetterdienst did to it, with `derived` for values that were selected or calculated
(GH-2567); `calculated` adds the sentence of numbers calculated from them besides, and `image_note` what the note
says of an image drawn from them.

### wetterdienst.model.result.StationsResult

*class* (_EqualByFields, [`ExportMixin`](#wetterdienstioexportexportmixin))

Result class for stations.

Built by a request (`all()` and the `filter_by_*` methods), and immutable: a filter gives a new
result, and nothing assigns to one. Callers use `df` (the stations the request selected), the
formats (`to_dict`, `to_json`, `to_geojson`, `to_csv`, ...) and `values()` / `history()`.
`settings`, `options`, `parameters`, `start` and `end` read what the request was given.

`_df_all`, `_stations_filter` and `_rank` say how `df` was selected from the stations of the request.
They are the library's, private fields (GH-3128) that a caller does not read or pass: a caller reads `df`.

#### wetterdienst.model.result.StationsResult.request

```python
request: TimeseriesRequest
```

#### wetterdienst.model.result.StationsResult.df

```python
df: pl.DataFrame
```

#### wetterdienst.model.result.StationsResult.settings

```python
settings: Settings
```

Get settings for the request.

#### wetterdienst.model.result.StationsResult.options

```python
options: Options
```

Get the options of the request: how the values come back and how stations are chosen.

#### wetterdienst.model.result.StationsResult.parameters

```python
parameters: list[ParameterModel]
```

Get parameters from the request.

#### wetterdienst.model.result.StationsResult.values

```python
values(self) -> TimeseriesValues
```

Build the reader of the values of these stations: `values().all()` or `values().query()`.

A new one on every call, so that two readers never share the state of a walk over the stations.

#### wetterdienst.model.result.StationsResult.history

```python
history(self) -> TimeseriesHistory
```

Build the reader of the history of these stations: `history().query()`.

A new one on every call.

**Raises**

| type | description |
| --- | --- |
| NotImplementedError | when the provider has no station history. |

#### wetterdienst.model.result.StationsResult.start

```python
start: datetime | None
```

Get the start of the requested window.

#### wetterdienst.model.result.StationsResult.end

```python
end: datetime | None
```

Get the end of the requested window.

#### wetterdienst.model.result.StationsResult.station_id

```python
station_id: pl.Series
```

Get station IDs from the DataFrame.

#### wetterdienst.model.result.StationsResult.to_dict

```python
to_dict(self, with_metadata: bool = False) -> _StationsDict
```

Format station information as dictionary.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | bool whether to include metadata |

**Returns**

| type | description |
| --- | --- |
| _StationsDict | Dictionary with station information. |

#### wetterdienst.model.result.StationsResult.to_json

```python
to_json(self, with_metadata: bool = False, indent: int | bool | None = 4) -> str
```

Format station information as JSON.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | bool whether to include metadata |
| `indent` | int \| bool \| None | int or bool whether to indent the JSON |

**Returns**

| type | description |
| --- | --- |
| str | JSON string with station information. |

#### wetterdienst.model.result.StationsResult.to_compact

```python
to_compact(self, with_metadata: bool = False) -> str
```

Write the stations as compact text: a header and a table with a row for each station of a dataset (GH-4513).

The header says the provider, the licence, the credit line, what wetterdienst did to the data, how the stations
were selected and how many the selection matched, and the warnings. The table has every field of the rows of
`to_dict()["stations"]`: a column that is null in every row is left out, and one that has the same value in
every row of two or more is an attribute under the heading (`resolution` and `dataset`, often); the grammar
is in `docs/usage/compact.md`. Warnings are those recorded since the request began, as for `to_json`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Add the parameters with what they are relative to, as a table. |

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N` |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The result has no provider to describe (a bare result of a frame). |

#### wetterdienst.model.result.StationsResult.to_ogc_feature_collection

```python
to_ogc_feature_collection(self, with_metadata: bool = False) -> _StationsOgcFeatureCollection
```

Format station information as OGC feature collection.

Will be used by ``.to_geojson()``.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | bool whether to include metadata (information about the provider and producer) |

**Returns**

| type | description |
| --- | --- |
| _StationsOgcFeatureCollection | Dictionary with station information as OGC feature collection. |

#### wetterdienst.model.result.StationsResult.to_plot

```python
to_plot(self) -> alt.TopLevelMixin
```

Create an Altair chart of the stations: points on the borders of the countries, a colour for each dataset.

The stations without a position are left out of the map.

**Raises**

| type | description |
| --- | --- |
| NoStationPositionsError | where stations are listed and none has a position (`dwd/pollen`), so there is nothing to draw; a `RequestError`, which the REST API answers with a 422. |

#### wetterdienst.model.result.StationsResult.__init__

```python
__init__(
    self,
    df: pl.DataFrame,
    request: TimeseriesRequest,
    _df_all: pl.DataFrame,
    _stations_filter: StationsFilter,
    _rank: int | None = None,
    _matched: int | None = None
) -> None
```

### wetterdienst.model.result.ValuesResult

*class* (_ValuesResult[list[_ValuesItemDict] \| list[_ValuesWideItemDict], _ValuesDict])

Result class for values.

`search` is what the options `filter`, `sort`, `first` and `by` looked at, per station and series, where the
values were read with them or `selected_rows` chose the rows; None where no row option was given.

#### wetterdienst.model.result.ValuesResult.stations

```python
stations: StationsResult
```

#### wetterdienst.model.result.ValuesResult.df

```python
df: pl.DataFrame
```

#### wetterdienst.model.result.ValuesResult.search

```python
search: Searched | None = None
```

#### wetterdienst.model.result.ValuesResult.selected_rows

```python
selected_rows(
    self,
    filter: str | None = None,
    sort: str | None = None,
    first: int | str | None = None,
    by: str | None = None,
    max_rows: int | str | None = None
) -> Self
```

Choose the rows of this result as `filter`, `sort`, `first` and `by` say, and return a new result of them.

The same choice as `stations.values().all(filter=..., ...)` makes, over the rows this result holds, by the same
function (`RowSelection`), so the two give the same rows; asked of the reader it is done station by station
as the values arrive and holds only the rows chosen, asked of the result the rows are held already. This
result is left as it is. `search` of the new result counts what this one holds: the values it was read with,
if it was read with options, are counted as that read did.

**Raises**

| type | description |
| --- | --- |
| RowSelectionError | an option whose text cannot be read. |
| RowSelectionRefusedError | `value` in the wide shape, in a condition over parameters of different units, or beside a parameter's name; names with parameters of several resolutions. |

#### wetterdienst.model.result.ValuesResult.statistics

```python
statistics(
    self,
    aggregate: str | Sequence[str],
    by: str | Sequence[str] | None = None,
    filter: str | None = None,
    year_start: int | str | None = None,
    max_missing: int | str | None = None,
    having: str | None = None,
    sort: str | None = None,
    first: int | str | None = None,
    per: str | None = None,
    max_rows: int | str | None = None
) -> StatisticsResult
```

Count, average, add up or take the extremes of the values this result holds per year, month, day or hour.

The same function as `stations.values().statistics(...)` makes (`model/group_statistics.py`, which has the
options and the rules), over the rows this result holds, station by station: asked of the reader it is done as
the values arrive and only the groups are held, asked of the result the rows are held already. This result is
left as it is. The rows must be in the long shape.

**Raises**

| type | description |
| --- | --- |
| RowSelectionError | an option whose text cannot be read. |
| RowSelectionRefusedError | an option that cannot be applied to a series of this result, or rows in the wide shape. |

#### wetterdienst.model.result.ValuesResult.filtered_by_date

```python
filtered_by_date(self, date: str) -> Self
```

Filter values by date or date interval as `_ValuesResult.filtered_by_date` does, without the report.

The rows left are not those `search` counted, so the new result has none.

#### wetterdienst.model.result.ValuesResult.filtered_by_sql

```python
filtered_by_sql(self, sql: str) -> Self
```

Filter the frame with a WHERE clause as `_ValuesResult.filtered_by_sql` does, without the report.

The rows left are not those `search` counted, so the new result has none.

#### wetterdienst.model.result.ValuesResult.to_compact

```python
to_compact(self, with_metadata: bool = False) -> str
```

Write the values as compact text: a header, the stations and a table of values for each series (GH-4445).

The text carries the provider, the licence, the credit line, what wetterdienst did to the data and the
warnings of the answer in its header, the unit of every parameter in its column line and the quality flags as
the default of a column and the periods that differ; the grammar is in `docs/usage/compact.md`. Warnings are
those recorded since the request began, as for `to_json`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Add the settings the values were read with, the parameters with what they are relative to and what the quality flags hold, as tables. |

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N` |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The result has no provider to describe (a bare result of a frame). |

#### wetterdienst.model.result.ValuesResult.to_ogc_feature_collection

```python
to_ogc_feature_collection(self, with_metadata: bool = False) -> _ValuesOgcFeatureCollection
```

Format values as OGC feature collection.

#### wetterdienst.model.result.ValuesResult.to_plot

```python
to_plot(self) -> alt.TopLevelMixin
```

Create an Altair chart of the values: lines and markers, a row for each parameter, a colour for a station.

#### wetterdienst.model.result.ValuesResult.__init__

```python
__init__(
    self,
    df: pl.DataFrame,
    stations: StationsResult,
    data_updated_at: datetime | None = None,
    search: Searched | None = None
) -> None
```

### wetterdienst.model.result.select_history_sections

```python
select_history_sections(
    history: Mapping[str, typing.Any],
    sections: AbstractSet[str] | None
) -> dict[str, typing.Any]
```

Keep the requested sections of a dumped station history, all of them when none are requested.

In the history's own field order rather than the order of `sections`, which is a set, so the
same request always answers the same document. `station_id`, `resolution` and `dataset` say
which station and dataset the history belongs to, are not sections and are always kept.

### wetterdienst.model.result.history_to_dict

```python
history_to_dict(
    stations: StationsResult,
    histories: Iterable[History],
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None
) -> _HistoryDict
```

Format station histories as one dictionary, which is the body REST and the CLI answer with.

### wetterdienst.model.result.history_to_json

```python
history_to_json(
    stations: StationsResult,
    histories: Iterable[History],
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None,
    indent: int | bool | None = 4
) -> str
```

Format station histories as JSON, as `history_to_dict` has them.

### wetterdienst.model.result.history_to_compact

```python
history_to_compact(
    stations: StationsResult,
    histories: Iterable[History],
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None
) -> str
```

Format station histories as compact text, from the dictionary `history_to_dict` has (GH-4622).

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The stations are those of a request that the registry of Wetterdienst does not name, so there is no provider to describe in the header. |

### wetterdienst.model.result.HistoryResult

*class* (_EqualByFields)

Result class for history data: how one station and dataset changed over time.

#### wetterdienst.model.result.HistoryResult.stations

```python
stations: StationsResult
```

#### wetterdienst.model.result.HistoryResult.history

```python
history: History
```

#### wetterdienst.model.result.HistoryResult.to_dict

```python
to_dict(
    self,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None
) -> _HistoryDict
```

Format the history as dictionary, with the one history under `histories`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | whether to include metadata about the provider and producer |
| `with_stations` | bool | whether to include the stations of the request |
| `sections` | AbstractSet[str] \| None | the sections of the history to keep (name, parameter, device, geography, missing_data), all of them when not given |

**Returns**

| type | description |
| --- | --- |
| _HistoryDict | Dictionary with the history, its timestamps as text in the format of the other results. |

#### wetterdienst.model.result.HistoryResult.to_json

```python
to_json(
    self,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None,
    indent: int | bool | None = 4
) -> str
```

Format the history as JSON, as `to_dict` has it.

#### wetterdienst.model.result.HistoryResult.to_compact

```python
to_compact(
    self,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None
) -> str
```

Format the history as compact text, with the one history in its tables (GH-4622).

The header says the provider, the licence, the credit line, what wetterdienst did to the data and the
warnings; the tables hold every field of `to_dict()`: which history it is, and a row for each record of each
section. The grammar is in `docs/usage/compact.md`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Add the parameters with what they are relative to, as a table. |
| `with_stations` | bool | Add the stations of the request as a table. |
| `sections` | AbstractSet[str] \| None | The sections of the history to keep (name, parameter, device, geography, missing_data), all of them when not given. |

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N`, N the histories. |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The result has no provider to describe (a request the registry does not name). |

#### wetterdienst.model.result.HistoryResult.to_format

```python
to_format(self, fmt: str, kwargs: Any = {}) -> str
```

Format the history in the format asked for, which is JSON or the compact text: the two a history has.

Like `to_format` of the other results, it takes the one set of arguments a caller builds for every format and
gives `to_json` or `to_compact` those it takes (`with_metadata`, `with_stations`, `sections`, `indent`).

**Parameters**

| name | type | description |
| --- | --- | --- |
| `fmt` | str | The format, `json` or `compact` in any case |
| `**kwargs` | Any | Arguments for `to_json` or `to_compact`, of which it is given those it takes |

**Returns**

| type | description |
| --- | --- |
| str | The history as JSON, as `to_json` has it, or as compact text, as `to_compact` has it. |

**Raises**

| type | description |
| --- | --- |
| UnknownFormatError | `fmt` is neither; a history is no table, so there is no CSV. It is a `KeyError` and a `ValueError`. |
| TypeError | An argument that is the name of none of the arguments any format takes, and not `sections`. |

#### wetterdienst.model.result.HistoryResult.__init__

```python
__init__(self, stations: StationsResult, history: History) -> None
```

### wetterdienst.model.result.InterpolatedValuesResult

*class* (_ValuesResult[list[_InterpolatedValuesItemDict], _InterpolatedValuesDict])

Result class for interpolated values.

#### wetterdienst.model.result.InterpolatedValuesResult.stations

```python
stations: StationsResult
```

#### wetterdienst.model.result.InterpolatedValuesResult.df

```python
df: pl.DataFrame
```

#### wetterdienst.model.result.InterpolatedValuesResult.latlon

```python
latlon: tuple[float, float]
```

#### wetterdienst.model.result.InterpolatedValuesResult.elevation

```python
elevation: float | None = None
```

#### wetterdienst.model.result.InterpolatedValuesResult.df_stations

```python
df_stations: pl.DataFrame
```

Get the stations the values were interpolated from, which `stations` is already cut down to.

#### wetterdienst.model.result.InterpolatedValuesResult.to_compact

```python
to_compact(self, with_metadata: bool = False) -> str
```

Write the interpolated values as compact text: a header, the stations used and a table of values (GH-4513).

The header says the point, the provider, the licence, the credit line, what wetterdienst did to the data and
the warnings. The stations table says each station's distance from the point; the table of values has a
row for each timestamp, a column for each parameter with its unit in the column line, and `basis`, the
stations each reading was calculated from and their mean distance, as a default and the periods that differ.
The grammar is in `docs/usage/compact.md`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Add what it was made with (the distances among them), the parameters with what they are relative to, as header lines and tables. |

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N` |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The result has no provider to describe (a bare result of a frame). |

#### wetterdienst.model.result.InterpolatedValuesResult.to_ogc_feature_collection

```python
to_ogc_feature_collection(
    self,
    with_metadata: bool = False
) -> _InterpolatedValuesOgcFeatureCollection
```

Format interpolated values as OGC feature collection.

#### wetterdienst.model.result.InterpolatedValuesResult.to_plot

```python
to_plot(self) -> alt.TopLevelMixin
```

Create an Altair chart of the interpolated values: the stations taken are in the tooltip of a marker.

#### wetterdienst.model.result.InterpolatedValuesResult.__init__

```python
__init__(
    self,
    df: pl.DataFrame,
    stations: StationsResult,
    data_updated_at: datetime | None = None,
    latlon: tuple[float, float],
    elevation: float | None = None
) -> None
```

### wetterdienst.model.result.SummarizedValuesResult

*class* (_ValuesResult[list[_SummarizedValuesItemDict], _SummarizedValuesDict])

Calculate summary of stations and parameters.

#### wetterdienst.model.result.SummarizedValuesResult.stations

```python
stations: StationsResult
```

#### wetterdienst.model.result.SummarizedValuesResult.df

```python
df: pl.DataFrame
```

#### wetterdienst.model.result.SummarizedValuesResult.latlon

```python
latlon: tuple[float, float]
```

#### wetterdienst.model.result.SummarizedValuesResult.elevation

```python
elevation: float | None = None
```

#### wetterdienst.model.result.SummarizedValuesResult.df_stations

```python
df_stations: pl.DataFrame
```

Get the stations the values were summarized from, which `stations` is already cut down to.

#### wetterdienst.model.result.SummarizedValuesResult.to_compact

```python
to_compact(self, with_metadata: bool = False) -> str
```

Write the summarized values as compact text: a header, the stations used and a table of values (GH-4513).

The header says the point, the provider, the licence, the credit line, what wetterdienst did to the data and
the warnings. The stations table says each station's distance from the point; the table of values has a
row for each timestamp, a column for each parameter with its unit in the column line, and `basis`, the
station each reading was taken from and its distance, as a default and the periods that differ. The grammar is
in `docs/usage/compact.md`.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `with_metadata` | bool | Add what it was made with (the distances among them), the parameters with what they are relative to, as header lines and tables. |

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N` |

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | The result has no provider to describe (a bare result of a frame). |

#### wetterdienst.model.result.SummarizedValuesResult.to_ogc_feature_collection

```python
to_ogc_feature_collection(
    self,
    with_metadata: bool = False
) -> _SummarizedValuesOgcFeatureCollection
```

Export summarized values as OGC feature collection.

#### wetterdienst.model.result.SummarizedValuesResult.to_plot

```python
to_plot(self) -> alt.TopLevelMixin
```

Create an Altair chart of the summarized values: the station taken is in the tooltip of a marker.

#### wetterdienst.model.result.SummarizedValuesResult.__init__

```python
__init__(
    self,
    df: pl.DataFrame,
    stations: StationsResult,
    data_updated_at: datetime | None = None,
    latlon: tuple[float, float],
    elevation: float | None = None
) -> None
```

### wetterdienst.model.result.FormattableResult

*class* (Protocol)

What the results have in common: their data as a dictionary, as JSON and in a format asked for by name (GH-3449).

`StationsResult`, `ValuesResult`, `InterpolatedValuesResult`, `SummarizedValuesResult`, `HistoryResult` and the
`DwdWeatherAlertResult` of `dwd/alerts` satisfy it without inheriting from it, so a function that writes whatever
a request answered annotates its argument with it. Only these three methods are common to all of them: a history
has no `to_csv` and an alerts result no `to_target`, and `to_format` raises `UnknownFormatError` for a format
the result does not have. `isinstance(result, FormattableResult)` tells whether an object has the three methods.

#### wetterdienst.model.result.FormattableResult.to_dict

```python
to_dict(self, with_metadata: bool = False) -> Mapping[str, object]
```

Give the data as a dictionary, with the `metadata` block where `with_metadata` asks for it.

#### wetterdienst.model.result.FormattableResult.to_json

```python
to_json(self, with_metadata: bool = False, indent: int | bool | None = 4) -> str
```

Give the data as JSON; `indent` is a number of spaces, `True` is 4, `False` or `None` is one line.

#### wetterdienst.model.result.FormattableResult.to_format

```python
to_format(self, fmt: str, kwargs: Any = {}) -> str | bytes
```

Give the data in the format named by `fmt`, in any case, with the arguments the format takes.
