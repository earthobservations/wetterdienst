## wetterdienst.util.geo

*module*

Geo utilities for the wetterdienst package.

### wetterdienst.util.geo.require_location_in_range

```python
require_location_in_range(latitude: float, longitude: float) -> None
```

Refuse a latitude outside -90..90 or a longitude outside -180..180, which names no point on the globe.

**Raises**

| type | description |
| --- | --- |
| LocationOutOfRangeError | where either is beyond or is NaN, naming the range allowed |

### wetterdienst.util.geo.derive_nearest_neighbours

```python
derive_nearest_neighbours(
    latitudes: pa.Array,
    longitudes: pa.Array,
    q_lat: float,
    q_lon: float
) -> list[float]
```

Obtain the nearest neighbours using a simple distance computation.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `latitudes` | pa.Array | latitudes in degree |
| `longitudes` | pa.Array | longitudes in degree |
| `q_lat` | float | latitude of the query point |
| `q_lon` | float | longitude of the query point |

**Returns**

| type | description |
| --- | --- |
| list[float] | Tuple of distances and ranks of nearest to most distant station |

### wetterdienst.util.geo.convert_dm_to_dd

```python
convert_dm_to_dd(dm: _SeriesOrExpr) -> _SeriesOrExpr
```

Convert degree minutes (floats) to decimal degree.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `dm` | _SeriesOrExpr | Series or expression with degree minutes as float |

**Returns**

| type | description |
| --- | --- |
| _SeriesOrExpr | Series or expression with decimal degree |

### wetterdienst.util.geo.convert_dms_string_to_dd

```python
convert_dms_string_to_dd(dms: _SeriesOrExpr) -> _SeriesOrExpr
```

Convert degree minutes seconds (string) to decimal degree.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `dms` | _SeriesOrExpr | Series or expression with degree minutes seconds as string |

**Returns**

| type | description |
| --- | --- |
| _SeriesOrExpr | Series or expression with decimal degree |
