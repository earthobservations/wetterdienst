## wetterdienst.model.values

*module*

Core for sources of timeseries where data is related to a station.

### wetterdienst.model.values.merge_duplicate_readings

```python
merge_duplicate_readings(df: pl.DataFrame, subset: Sequence[str]) -> pl.DataFrame
```

Make one row of the rows that share a reading, each column taking its first non-null value (GH-3450).

Rows are one reading when they agree on ``subset`` (for the long form: ``station_id``, ``resolution``, ``dataset``,
``parameter`` and ``timestamp``). Which row of them is kept is the first, in the order the frame has them, that has
a ``value``: a row without one that comes first no longer takes the reading with it, as it did when the first row
was kept whatever it held. Where every row is null the first row is kept, and where two rows have different values
the first of them wins; one debug line says how many readings had such a conflict. A ``value`` that is still a
text (a provider's frame before the core shapes it) has a value where the core reads a finite number from it, as
`shape_provider_frame` does: ``""`` and ``"n/a"`` are none.

The row is kept as it is, the other columns with it: ``quality_flags`` (and any other column) is the one of the row
the value is of, so a value never carries the flag of another row. A reading whose rows are all null keeps the
columns of its first row, ``raw:`` token and all. Nothing else changes: the rows keep the order of their first
appearance, the columns and the dtypes stay, and a frame without a duplicate is handed back as it is.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | a frame with the column ``value`` (and, by ``subset``, the columns that identify a reading). |
| `subset` | Sequence[str] | the columns whose values identify a reading. |

**Returns**

| type | description |
| --- | --- |
| pl.DataFrame | The frame with one row per reading. |

### wetterdienst.model.values.shape_provider_frame

```python
shape_provider_frame(
    df: pl.DataFrame,
    station_id: str,
    dataset: DatasetModel,
    provider: str = 'the provider',
    keep_source_text: bool = False
) -> pl.DataFrame
```

Make the frame a provider handed the core the long form: its columns, their order and their dtypes (GH-2627).

Done once here so that a provider need not: the core writes ``station_id``, ``resolution`` and ``dataset``
(whatever the provider put there is replaced), casts ``parameter`` to String, ``timestamp`` to
``Datetime("us", "UTC")`` and ``value`` to Float64, fills ``quality_flags`` with a String null where the
provider left it out, writes a ``parameter`` in another casing than the metadata's as the metadata declares it
(GH-3595), orders the columns as `LONG_SCHEMA` does and drops any other. A frame that is the long form already
comes out unchanged, unless its ``parameter`` is in another casing than the metadata's.

A frame without a row is no data and is the same answer whatever it holds: a station without data for the
parameter may be handed over as a bare ``pl.DataFrame()``, as a frame with the columns and none of the rows, or
with columns of ``Null`` dtype (what polars makes of an empty list). All of them come out as the empty frame of
`LONG_SCHEMA`, so that nothing downstream has to ask which empty frame it got, and no columns are required of it.

A ``value`` cell that is no number (a text such as ``"n/a"``) is no error: it becomes null, and one debug line per
frame says how many did. A naive ``timestamp`` is read as UTC, a zoned one is converted to it.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `df` | pl.DataFrame | the frame of one call of ``_collect_station_parameter_or_dataset``, with or without rows. |
| `station_id` | str | the station the call was made for. |
| `dataset` | [`DatasetModel`](#wetterdienstmodelmetadatadatasetmodel) | the dataset the call was made for, which names ``resolution`` and ``dataset``. |
| `provider` | str | the name to put in a message, the provider's class. |
| `keep_source_text` | bool | also give the column `SOURCE_TEXT`, the text the source wrote for the value, for the checks of the core to write in the `raw:` token of a value they reject (`model/judge.py`). It is the column `source_text` of the provider's frame where it has one, else its `value` where that is a text, else null, and the core then writes the number as short as it goes. |

**Returns**

| type | description |
| --- | --- |
| pl.DataFrame | The frame with exactly the columns of `LONG_SCHEMA`, in its order and with its dtypes (and `SOURCE_TEXT` last, |
| pl.DataFrame | where asked for); with no row, the empty frame of `LONG_SCHEMA`. |

**Raises**

| type | description |
| --- | --- |
| ProviderContractError | ``parameter``, ``timestamp`` or ``value`` is missing, or has a type that cannot be made the declared one (a ``timestamp`` that is a string or an integer, a ``value`` that is a list). A frame without a row is never one. |

### wetterdienst.model.values.TimeseriesValues

*class* (ABC, Generic[_UnitT])

Core for sources of timeseries where data is related to a station.

Subscript it with the model the provider collects by -- `TimeseriesValues[DatasetModel]` -- so that
`_collect_station_parameter_or_dataset` is declared as the narrow signature the provider implements.

#### wetterdienst.model.values.TimeseriesValues.sr

```python
sr: StationsResult
```

#### wetterdienst.model.values.TimeseriesValues.unit_converter

```python
unit_converter: UnitConverter = field(default_factory=UnitConverter)
```

#### wetterdienst.model.values.TimeseriesValues.from_stations

```python
from_stations(cls, stations: StationsResult) -> TimeseriesValues
```

Create a new instance of the class from a StationsResult object.

#### wetterdienst.model.values.TimeseriesValues.query

```python
query(self, rows: Unpack[RowOptions] = {}) -> Iterator[ValuesResult]
```

Query data for all stations and parameters and return a DataFrame for each station.

For a provider that names the files of a station beforehand (`_files_ahead`) the files of the next stations
are fetched while one is read, as many as `Settings.fetch_ahead` says (GH-3454). Nothing about the answer
depends on it: the stations come in the same order with the same rows, and a failure is the failure of the
station it was met at.

`filter`, `sort`, `first` and `by` choose the rows of each station (`RowSelection`): the readings that meet the
conditions, the first of each group in the order of `sort`. They are applied to a station after it is counted
for a `rank` and for `skip_empty`, so that they change which rows come back and never which stations are read.
Each result carries what was searched of its station (`ValuesResult.search`). A `by` that spans stations needs
the whole answer, and is refused here: use `all`. `max_rows` caps the answer, which `query` has station by
station: each station's rows are cut to it, and the cap of the whole is the caller's (`all` does it).

**Raises**

| type | description |
| --- | --- |
| RowSelectionError | an option whose text cannot be read, when the walk begins and before any station is. |
| RowSelectionRefusedError | a selection that cannot be applied to this request, at the same point. |

#### wetterdienst.model.values.TimeseriesValues.all

```python
all(self, rows: Unpack[RowOptions] = {}) -> ValuesResult
```

Collect all data for all stations and parameters and return a single DataFrame.

`filter`, `sort`, `first` and `by` choose the rows (`RowSelection`; see `query`). Each station is reduced as it
is read, so that only the rows chosen are held, and the whole is finished once: the groups of `by` that span
stations, and the order of `sort` (by series, the sort keys, then station and timestamp). The result says
what was searched, per station and series, in `search`.

**Raises**

| type | description |
| --- | --- |
| RowSelectionError | an option whose text cannot be read, before any station is. |
| RowSelectionRefusedError | a selection that cannot be applied to this request. |

#### wetterdienst.model.values.TimeseriesValues.statistics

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

Count, average, add up or take the extremes of each station's values per year, month, day or hour.

`aggregate` is one to five of `count mean sum min max earliest latest`; `by` the groups besides the series (any
of `year month day hour`); `filter` the conditions (`year month day hour` say which values are looked at,
`value` which of them count); `year_start` the month a `year` begins; `max_missing` how many missing values a
group may have and still get a `mean` and a `sum` (keep it 0 to rank: `gaps-allowed` counts the groups it
lets in); `having` and `sort` choose and order the groups by what was calculated, `first` keeps the first N of
them (exactly N: `ties-not-shown` says how many more tie) per series or, with `per="none"`, over the stations
of a parameter; `max_rows` cuts the answer. See `group_statistics`.

Each station is reduced to its groups as it is read and its rows let go, so that what is held is the groups
and not the readings. A group that is not over yet is incomplete: its `mean` and `sum` are null unless
`max_missing` allows it, and `searched` and `expected` say how many values it has and should have. Series are
never merged.

**Raises**

| type | description |
| --- | --- |
| RowSelectionError | an option whose text cannot be read, before any station is. |
| RowSelectionRefusedError | an option that cannot be applied to this request or to one of its series (a sum of a pressure, `by=hour` of daily values, the wide shape). |
| GroupsOverLimitError | the groups held are more than `_held_rows_limit` allows. |

#### wetterdienst.model.values.TimeseriesValues.to_target

```python
to_target(
    self,
    target: str,
    if_exists: Literal['replace', 'append', 'fail', 'skip'] = 'fail'
) -> None
```

Wrap to_target of all queried results.

`if_exists` is for the first station and defaults to 'fail', where a result's `to_target` defaults to
'replace': this is one table being filled station by station rather than one frame being written, so the
first station must not overwrite a table that already holds data. Every station after it is appended.

**Raises**

| type | description |
| --- | --- |
| ExportRefusedError | `if_exists` is none of the four words, told before any station is downloaded. |

#### wetterdienst.model.values.TimeseriesValues.__init__

```python
__init__(self, sr: StationsResult, unit_converter: UnitConverter = UnitConverter()) -> None
```
