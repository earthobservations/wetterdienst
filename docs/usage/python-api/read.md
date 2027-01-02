---
file_format: mystnb
kernelspec:
  name: python3
---

# Read the data

`stations.values()` builds a reader for the selected stations. Read all of them at once, or one by one.

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m", "daily/solar"],
    start="2019-01-01",
    end="2020-12-31",
)
stations = request.filter_by_station_id(["01048", "01975"])

df = stations.values().all().df
df.select("station_id", "parameter", "value")
```

For a long record or many stations, `query()` gives one result for each station that has rows and holds one at a time:

```{code-cell}
for result in stations.values().query():
    print(
        result.df.get_column("station_id").first(), result.df.height
    )
```

The library has no row or station limits, unlike the [REST API](../large-requests.md#leave-the-server).

## The frame

One row per reading, the same columns for every provider:

| Column | Type |
| --- | --- |
| `station_id`, `resolution`, `dataset`, `parameter` | `String` |
| `timestamp` | `Datetime("us", "UTC")` |
| `value` | `Float64`, null where there is no reading |
| `quality_flags` | `String`, null where there are none |

Rows whose value is null are left out. `Options(drop_nulls=False)` keeps them, and so does the wide shape.

An empty result has the same columns, so results concatenate and join with `stations.df` on `station_id`. With
`Options(shape="wide")` each parameter is a column, with its flags in `<parameter>_quality_flags`; where you ask for
several datasets the dataset leads the name (`solar_radiation_global`). Only parameters that were delivered get a
column, so concatenate the wide results of `query()` with `pl.concat(..., how="diagonal")`. The schemas are objects to assert against:

| Schema in `wetterdienst.model.schema` | Frame |
| --- | --- |
| `STATIONS_SCHEMA` | `stations.df`; a provider may add columns |
| `LONG_SCHEMA` | `values.df`, long shape |
| `WIDE_SCHEMA`, `wide_schema(names)` | `values.df`, wide shape |
| `INTERPOLATED_SCHEMA`, `SUMMARIZED_SCHEMA` | `interpolate` and `summarize` |

```python
from wetterdienst.model.schema import LONG_SCHEMA

assert df.schema == LONG_SCHEMA
```

`values.filtered_by_date("2020-08")` gives a new result with those dates only: a day (`"2020-08-01"`), a month, a
year, an interval (`"2017-01/2019-12"`) or one instant (`"2020-08-01T12"`).

## Quality flags and checks

`quality_flags` holds the flags the source publishes and the ones the library adds. What a code means differs
between providers: see [quality flags](../../data/quality-flags.md).

The library also checks readings for numbers no sensor can produce. By default most checks make the value null and
keep the number in `quality_flags` (`rejected:range,raw:4021`); such a row is in the result only with
`drop_nulls=False` or in the wide shape. `Options(plausibility="soft")` keeps every value and
flags it `suspect:<check>` instead:

```python
from wetterdienst import Options

request_soft = DwdObservationRequest(
    parameters=["daily/kl/pressure_air_site_mean"],
    start="2023-01-01",
    end="2023-01-31",
    options=Options(plausibility={"range": "soft"}),
)
```

| Check | Mode by default |
| --- | --- |
| `range`, `elevation`, `consistency`, `floor`, `limits` | `hard`: the value is nulled (`floor`: set to 0) |
| `stuck`, `step`, `relations`, `source` | `soft`: the value is kept and flagged |

What each check looks at is on [plausibility checks](../../data/plausibility.md), with the tokens; the rules and the
caveats are on [How each check judges](../../data/plausibility/judging.md).

<details>
<summary>Your own limits, forecasts and other details</summary>

- A check you do not name keeps its mode; `WD_TS_PLAUSIBILITY__RANGE=soft` sets one for a host.
  `plausibility="soft"` sets all, and a check named beside it wins.
- `floor`, `limits` and `source` are checks too. `source` is the source's own verdict (GHCN-Daily `QFLAG`, Frost
  `qualityCode` 7, a Météo-France `2`, DMI `validity:false`): such a value is flagged `suspect:source`,
  or nulled with `rejected:source` in `hard`. The suspect level of a source that has two (GHCNh `Suspect` and source
  382 `R`, CHMI `Suspect`, MADIS `Questioned`, GHCNh `f`) stays flagged.
- On a forecast network (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) every check but `floor`
  and `limits` is soft whatever you set.
- `limits` judges the bounds of your own in `value_limits`, per parameter, in the unit the values come back in:

  ```python
  Options(
      value_limits={
          # every dataset that serves it
          "temperature_air_mean_2m": (-30, 45),
          # one end may be None
          "precipitation_amount": (None, 200),
          # this dataset only, which wins
          "daily/climate_summary/temperature_air_max_2m": (
              -25,
              45,
          ),
      },
      plausibility={"limits": "soft"},
  )
  ```

  An unknown parameter, a `low` above `high`, two `None` ends or a NaN or infinite bound are errors.
  `WD_TS_VALUE_LIMITS` is the JSON form.
- `interpolate` and `summarize` leave out a suspect value in any mode, and `min_coverage` counts unflagged values only.
- Codes a source documents (`-999`, a calm, a trace) are no check and have no mode.

</details>

## Choose the rows

`values().all()` and `query()` take `filter`, `sort`, `first`, `by`, `max_rows` and
[`timezone`](../restapi/choose-the-rows.md#local-time), the same words as the REST API.
They choose rows as the stations are read, so only the chosen rows are held:

```{code-cell}
record = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_min_2m"],
    start="1961",
    end="1990",
)
reader = record.filter_by_station_id("03987").values()

# the lowest value of the window
reader.all(sort="value", first=1).df.select("timestamp", "value")
```

```python
# the coldest day of every year
reader.all(sort="value", first=1, by="station_id,year")
reader.all(filter="value<=-20", sort="-timestamp")
# keep 20 of the ties at most
reader.all(sort="value", first=1, max_rows=20)
```

A held result takes the same words: `result.selected_rows(sort="value", first=1)`. A name of a parameter is a column
too, so two parameters can be compared:

```python
two = DwdObservationRequest(
    parameters=[
        "daily/kl/temperature_air_min_2m",
        "daily/kl/wind_gust_max",
    ],
    start="1961",
    end="1990",
)
two.filter_by_station_id("03987").values().all(
    filter="temperature_air_min_2m<0,wind_gust_max>=17.2"
)
```

The grammar, the columns and the errors are on [Choose the rows](../restapi/choose-the-rows.md). `values().all()`
also reports what was searched, in `result.search.to_dict()` (`None` without these words).

<details>
<summary>What query() cannot do, and the errors</summary>

- `query()` takes only selections that stay in one station: `by` without `station_id` is refused, use `all()`. Its
  `max_rows` cuts each station, not the whole.
- They are applied after stations are counted for a `rank` and for `min_coverage`: they change which rows come back,
  never which stations are read.
- A text that cannot be read is a `RowSelectionError`; a selection that cannot apply (`value` over two units, the
  wide shape, or beside a parameter's name) is a `RowSelectionRefusedError`. Both come before anything is read.
- They are not options of the request, so a host's environment cannot filter your answers.

</details>

## Statistics

`statistics` counts, averages, adds up or takes the extremes of each station's values per year, month, day or hour,
without keeping the rows:

```{code-cell}
# frost days of each year
frost = reader.statistics("count", by="year", filter="value<0")
frost.df.select("year", "count", "complete").head()
```

```python
# the five years with the most
reader.statistics(
    "count", by="year", filter="value<0", sort="-count", first=5
)
# the statistics over the years
frost.series[0].over_groups["count"]
```

`reference="1991/2020"` puts the normal of those years and the anomaly beside each group, and `normals=True` gives the
normals alone, asked without `start` and `end` (a dataset that needs them takes the reference years, `1991-01-01` to
`2020-12-31`) ([how](../restapi/statistics.md#compared-with-a-reference-period)):

```python
reader.statistics("mean", by="year,month", reference="1991/2020")
```

`trend=True` gives each series its [trend over the years](../restapi/statistics.md#trend-over-the-years) in
`series[].trends`:

```python
reader.statistics("mean", by="year", trend=True).series[0].trends
```

A held result has it too: `values.statistics("count", by="year")`; with a `reference` it must hold the reference
years, which one read without `timestamp` does. The result has `df`, `series` and `to_dict()`,
`to_json()`, `to_csv()`, `to_ndjson()` and `to_compact()`. The aggregates, the options and the completeness rules are
on [Statistics](../restapi/statistics.md).

## A point without a station

`request.interpolate(latlon=(50.0, 8.9))` estimates a series from the stations around a point, and
`request.summarize(...)` takes the nearest station with data. `elevation=1500` brings the readings to that height. See
[Interpolation and summary](../interpolation.md).
