## wetterdienst.core.interpolate

*module*

Interpolation for weather data.

### wetterdienst.core.interpolate.place_in_utm

```python
place_in_utm(latitude: float, longitude: float) -> tuple[float, float, int, str]
```

Place a point in UTM, which covers 80 deg S to 84 deg N.

**Raises**

| type | description |
| --- | --- |
| LocationOutOfRangeError | where the point is beyond, which is the caller's to move |

### wetterdienst.core.interpolate.get_interpolated_df

```python
get_interpolated_df(
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    elevation: float | None = None,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None
) -> pl.DataFrame
```

Get the interpolated DataFrame for the given request and location.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `request` | [`TimeseriesRequest`](#wetterdienstmodelrequesttimeseriesrequest) | TimeseriesRequest |
| `latitude` | float | latitude of the point to interpolate |
| `longitude` | float | longitude of the point to interpolate |
| `elevation` | float \| None | elevation of the point in metres, to bring each station's readings to |
| `df_all` | pl.DataFrame \| None | the station list `request.all()` gave, for a caller that has it already; built here where left out |
| `data_updated` | dict[str, dt.datetime] \| None | a dict the date is put into that the source states for the data of each station that gave a value (`data_updated_at` of its values), by `station_id`; the answer has the newest of those it was made of |
| `placements` | dict[str, StationPlacement] \| None | a dict the distance of each station that gave a value, and its elevation against the point's, is put into, by `station_id`; the answer names them for the stations its rows were made of |

**Raises**

| type | description |
| --- | --- |
| NoStationsWithElevationError | where an elevation is asked about and leaving out the stations of unknown elevation leaves nothing that can answer it |

### wetterdienst.core.interpolate.warn_unsurrounded

```python
warn_unsurrounded(
    df: pl.DataFrame,
    param_dict: dict,
    stations_dict: dict,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    utm_x: float,
    utm_y: float,
    options: Options
) -> None
```

Tell (`point-not-surrounded`) of each parameter that took stations and came back null at every timestamp.

Read off the finished frame, as `report_elevation_exclusions` reads it: a parameter some row answered has a value
and nothing to tell. One whose stations were left out for their elevation is that function's to tell, and one
the walk finished is not told: it stops taking stations only once four of its own surround the point (GH-4556), so
the nulls it has are timestamps at which one of them has no reading. Where four of the stations it took do
surround the point, the nulls are such gaps, and this says nothing: the whole hull of the stations decides it, as
`has_valid_station_group` does, which a group search that stopped at its cap cannot contradict.

### wetterdienst.core.interpolate.request_stations

```python
request_stations(
    request: TimeseriesRequest,
    latitude: float,
    longitude: float,
    utm_x: float,
    utm_y: float,
    elevation: float | None = None,
    zone: tuple[int, str] | None = None,
    df_all: pl.DataFrame | None = None,
    data_updated: dict[str, dt.datetime] | None = None,
    placements: dict[str, StationPlacement] | None = None
) -> tuple[dict, dict, dict[tuple[str, str, str], DroppedForElevation], set[tuple[str, str, str]]]
```

Request the stations for the interpolation.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `request` | [`TimeseriesRequest`](#wetterdienstmodelrequesttimeseriesrequest) | TimeseriesRequest object |
| `latitude` | float | latitude of the point to interpolate |
| `longitude` | float | longitude of the point to interpolate |
| `utm_x` | float | longitude in UTM of the point to interpolate |
| `utm_y` | float | latitude in UTM of the point to interpolate |
| `elevation` | float \| None | elevation of the point in metres, to bring each station's readings to |
| `zone` | tuple[int, str] \| None | number and letter of the UTM zone `utm_x` and `utm_y` are in, which every station is placed in as well: each zone has a frame of its own, and a station a few kilometres across a zone boundary would otherwise land hundreds of kilometres from the point. Taken from `latitude` and `longitude` where not given |
| `df_all` | pl.DataFrame \| None | the station list `request.all()` gave, which the ranking reads rather than building it again |
| `data_updated` | dict[str, dt.datetime] \| None | where to put the date the source states for the data of each station that gave a value |
| `placements` | dict[str, StationPlacement] \| None | where to put how far each station that gave a value is from the point, and its elevation against the point's |

**Returns**

| type | description |
| --- | --- |
| dict | the stations dict, the parameter dict, how many stations each parameter lost for |
| dict | having no elevation of its own, and the parameters the ranking proved unanswerable |

### wetterdienst.core.interpolate.own_stations_surround_point

```python
own_stations_surround_point(
    columns: list[str],
    stations_dict: dict,
    point: tuple[float, float],
    asked: dict[tuple[str, ...], bool]
) -> bool
```

Say whether four of the stations a parameter holds (its columns) surround the point.

The stations of its own, not those other parameters took (GH-4556). With fewer than four no group is asked about,
as a station is taken whatever the group. `asked` holds the answers for the sets met at this station, since
parameters of one dataset often hold the same.

### wetterdienst.core.interpolate.apply_station_values_per_parameter

```python
apply_station_values_per_parameter(
    result_df: pl.DataFrame,
    stations_ranked: StationsResult,
    param_dict: dict,
    station: dict,
    elevation: float | None = None,
    dropped_for_elevation: dict[tuple[str, str, str], DroppedForElevation],
    stations_dict: dict,
    point: tuple[float, float]
) -> bool
```

Apply the station values to the parameter data.

A parameter is finished (takes no more stations) only once four stations of its own surround the point, as it
would be asked for on its own (GH-4556): the stations other parameters took do not count, since they are no
stations of its. A parameter whose stations lie on one side of the point therefore keeps taking stations, though
the stations of the others surround the point already.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `result_df` | pl.DataFrame | DataFrame containing the station values |
| `stations_ranked` | [`StationsResult`](#wetterdienstmodelresultstationsresult) | stations_result with stations ranked by distance |
| `param_dict` | dict | dict containing the parameter data |
| `station` | dict | dict containing the station data |
| `elevation` | float \| None | elevation of the point in metres, to bring each station's readings to |
| `dropped_for_elevation` | dict[tuple[str, str, str], DroppedForElevation] | how many stations each parameter lost for having no elevation |
| `min_gain_of_value_pairs` |  | minimum gain of value pairs to add a station |
| `num_additional_stations` |  | number of additional stations to add if the gain is not reached |
| `stations_dict` | dict | the stations taken so far, by id, with their place in the frame of the point and their distance |
| `point` | tuple[float, float] | the point in that frame |

**Returns**

| type | description |
| --- | --- |
| bool | Whether the station gave a value to any parameter; the parameter data is updated in place |

### wetterdienst.core.interpolate.calculate_interpolation

```python
calculate_interpolation(
    utm_x: float,
    utm_y: float,
    stations_dict: dict,
    param_dict: dict,
    use_nearby_station_distance: float | None
) -> pl.DataFrame
```

Calculate the interpolation for the given data.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `utm_x` | float | longitude in UTM |
| `utm_y` | float | latitude in UTM |
| `stations_dict` | dict | dict containing the station data including the location |
| `param_dict` | dict | dict containing the parameter data |
| `use_nearby_station_distance` | float \| None | distance in km to use nearby stations for interpolation |

**Returns**

| type | description |
| --- | --- |
| pl.DataFrame | DataFrame containing the interpolated data |

### wetterdienst.core.interpolate.has_valid_station_group

```python
has_valid_station_group(stations_dict: dict, utm_x: float, utm_y: float) -> bool
```

Say whether any four of the stations surround the given point.

Asked once per station collected, where the groups themselves are not wanted -- only whether
one exists. Enumerating them to find out costs C(N,4) hulls, which is 91390 of them for the 40
stations a wide radius can reach, and seconds per station.

The hull of all the stations answers it outright: if the point lies inside it, some three of
them contain the point (Carathéodory in the plane) and any fourth station only widens the hull
of those three, so a covering group exists. If it lies outside, no subset can cover it, every
subset's hull being contained in the whole's.

### wetterdienst.core.interpolate.get_valid_station_groups

```python
get_valid_station_groups(
    stations_dict: dict,
    utm_x: float,
    utm_y: float,
    max_groups: int = MAX_STATION_GROUPS
) -> Queue
```

Get all valid station groups that cover the given point.

The groups are the combinations of four of the stations, and there are C(N,4) of them. Where that is more
than `max_groups`, only the nearest stations (the smallest distance a station is held with) are grouped,
the most whose combinations fit. Where none of their groups surrounds the point but all the stations do,
the group of the triangle the point lies in, and the nearest other station, is the only one.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `stations_dict` | dict | dict containing the station data including the location |
| `utm_x` | float | longitude in UTM |
| `utm_y` | float | latitude in UTM |
| `max_groups` | int | the most combinations of four stations to look at |

**Returns**

| type | description |
| --- | --- |
| Queue | Queue containing the valid station groups |

### wetterdienst.core.interpolate.get_station_group_ids

```python
get_station_group_ids(valid_station_groups: Queue, vals_index: frozenset) -> list
```

Get the station group ids that are a subset of the given values.

### wetterdienst.core.interpolate.apply_interpolation

```python
apply_interpolation(
    row: dict,
    stations_dict: dict,
    valid_station_groups: Queue,
    resolution: str,
    dataset: str,
    parameter: str,
    utm_x: float,
    utm_y: float,
    nearby_stations: list[str]
) -> tuple[str, str, str, float | None, float | None, list[str]]
```

Apply interpolation to a row of data.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `row` | dict | dict containing the data across collected stations for a specific date |
| `stations_dict` | dict | dict containing the station data including the location |
| `valid_station_groups` | Queue | Queue containing the valid station groups to use for interpolation |
| `resolution` | str | resolution name |
| `dataset` | str | dataset name |
| `parameter` | str | parameter name |
| `utm_x` | float | longitude in UTM |
| `utm_y` | float | latitude in UTM |
| `nearby_stations` | list[str] | list of nearby stations |

**Returns**

| type | description |
| --- | --- |
| str | tuple containing the resolution name, dataset name, parameter name, interpolated value, mean distance of the |
| str | stations used for interpolation and the station ids used for interpolation |
