# Services

The core of wetterdienst is to provide data but as we don't collect the data ourselves we rely on consuming data of
already existing services - mostly governmental services.

To simplify the implementation of weather services we created
data models, enumerations and classes that should be used in order to adapt whatever API is offered by a service to the
general scheme of wetterdienst with some handful of attributes to define each API and streamline internal workflows.

The following paragraphs describe how we can/may/should implement a new weather service in wetterdienst as far as our
own experience goes. We'll give examples based on the `DwdObservationRequest` implementation. How the pieces fit
together is in the [Architecture](architecture.md).

## The short path

Copy an existing provider (`src/wetterdienst/provider/<provider>/[<network>/]`: `api.py`, `metadata.py`, ...), then
work through it in this order:

1. [Declare the metadata](#step-1-metadata) of the provider and its datasets.
2. [Write the request class](#step-2-request-class), which lists the stations.
3. [Write the values class](#step-3-values-class), which reads the data of a station.
4. Register the request class in `Wetterdienst.registry` (`src/wetterdienst/api.py`).
5. [Add what a new provider brings with it](#step-4-what-a-new-provider-brings-with-it): docs, stubs, tests,
   snapshots and a changelog entry.

Check it from the root of the repository, after `uv sync --all-extras`:

```bash
uv run poe format                 # ruff format and lint --fix
uv run poe lint
uv run poe typecheck
uv run poe "frames:snapshot"      # after adding offline provider tests; read the diff
uv run poe "contracts:snapshot"   # includes metadata:snapshot; read the diff
uv run poe "test:offline"
```

## Step 1: Metadata

In `metadata.py`, declare the provider and its datasets, and build the model with `build_metadata_model()`.

The basis for the implementation of a new service is the extensive metadata model. The metadata model is a layered
abstraction of inheritance looking roughly like resolutions -> datasets -> parameters which means that the uppermost
layer is the resolution, which contains one or more datasets, which in turn contain one or more parameters. The
following example reflects this structure for the `precipitation` dataset of the `1_minute` resolution of
`DwdObservationRequest`.

```python
from wetterdienst.model.metadata import build_metadata_model
from wetterdienst.provider.dwd.metadata import _METADATA, EXTENT_GERMANY

_DwdObservationMetadataSpec = {
    **_METADATA,  # what the provider is, shared by its networks, see below
    "kind": "observation",
    "extent": EXTENT_GERMANY,  # where its stations are: scope, continents, country codes and bbox
    "timezone": "Europe/Berlin",
    "resolutions": [
        {
            "name": "1_minute",
            "name_original": "1_minute",
            "periods": ["historical", "recent", "now"],
            "date_required": False,
            "datasets": [
                {
                    "name": "precipitation",
                    "name_original": "precipitation",
                    "grouped": True,
                    "parameters": [
                        {
                            "name": "quality",
                            "name_original": "qn",
                            "unit": "dimensionless",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "rs_01",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_droplet",
                            "name_original": "rth_01",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_rocker",
                            "name_original": "rwh_01",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_index",
                            "name_original": "rs_ind_01",
                            "unit": "dimensionless",
                        },
                    ],
                }
            ],
        }
    ]
}
DwdObservationMetadata = build_metadata_model(_DwdObservationMetadataSpec, "DwdObservationMetadata")
```

The fields above `resolutions` say what the provider is, and none can be left out:

| Field | What it holds |
| --- | --- |
| `name_short`, `name_english`, `name_local`, `country` | what the provider is called and its country |
| `country_code` | the ISO 3166-1 alpha-2 code, or `None` for a provider of several countries |
| `copyright` | the copyright notice |
| `license` | a `LicenseModel`, or `None` where the provider states no terms |
| `attribution` | the credit line, or `None` |
| `url`, `kind` | the page the data comes from, and the kind of data |
| `extent` | where its stations are: `scope`, `continents`, `country_codes` and the `bbox` `[west, south, east, north]` |
| `timezone` | the time zone |
| `auth` | only for a network that needs credentials |

<details>
<summary>The extent, shared fields and where they are reported</summary>

The station-catalogue tests hold the `bbox` to the station list; the continents are declared by hand as the areas the
network is meant to serve, see [Extent](../usage/restapi/providers.md#extent).

A provider with several networks declares what they share
once in a `_METADATA` dict of its own (DWD's is `provider/dwd/metadata.py`) and spreads it into each network's spec, as
above. The fields above `resolutions` are what the REST API's [`metadata` block](../usage/restapi/answers.md) and the
[providers](../usage/restapi/providers.md) listing report, so a provider that omits one fails validation instead of
answering a null.

The dict has a name of its own and the public name is bound to the model alone, which is what a type checker
reads (mypy takes the first assignment of a name for its type).

</details>

A dataset adds:

| Field | What it says |
| --- | --- |
| `periods`, `date_required` | required for each dataset; if equal for all datasets of a resolution, they can be defined on the resolution level instead, saving you some lines of code |
| `grouped` | `True`: the data is provided as one for the whole dataset, and `_collect_station_parameter_or_dataset` expects a `DatasetModel`. `False`: for each parameter separately, and it expects a `ParameterModel` |

A parameter declares only what the service itself knows:

| Field | What it holds |
| --- | --- |
| `name` | the canonical name, which has to exist in the [canonical parameter table](../data/parameters.md) |
| `name_original` | the service's own name |
| `unit` | the unit the service publishes the values in (mandatory) |

Take the statistic in the name from the service's own definition of the field, never from the nearest name in the
table.

<details>
<summary>No <code>unit_type</code> on a parameter</summary>

A parameter does **not** declare a
`unit_type` -- that is a property of the measured quantity rather than of the service, so it is read
from the [canonical parameter table](../data/parameters.md)
(`wetterdienst.metadata.parameter_table`) via the canonical `name`. Declaring one is rejected,
because a service overriding it would let a single name mean two different unit types and so return
two different units.

</details>

<details>
<summary>A quantity the table does not have yet, or a similar but different one</summary>

The canonical `name` you pick has to already exist in the [canonical parameter table](../data/parameters.md). If your service reports
a quantity that is not in it yet, add it there first. If it reports something that looks like an
existing name but is a *different* physical quantity, give it its own name rather than reusing the
existing one -- see the `radiation_global` and `radiation_global_intensity_mean` pair, which are
irradiation (accumulated energy per area) and irradiance (power per area) and are not convertible
into one another without the accumulation interval.

</details>

<details>
<summary>Which statistic a name carries: maxima, means, spot readings</summary>

The canonical name also carries the *statistic* of the value, and that is read from the service's
own definition of the field, never from the nearest name in the table. The same quantity has a
name for the maximum or minimum over the dataset's own interval (`temperature_air_max_2m`), for the
mean of the daily maxima (`temperature_air_max_2m_mean`), and for an extreme over a window that is
not that interval (`temperature_air_max_2m_last_12h`, `_yesterday`, `_multiday`). Check, for each
field, what the service says it is, over which interval, and whether that interval ends at the
timestamp or starts there. A monthly file that holds the mean of the daily maxima and a daily file
that holds the day's maximum are different parameters even though both are called `TMA`, and a
service that does not say which statistic a field is must be asked rather than guessed. Where the
service's description states the statistic or the window,
`tests/metadata/test_parameter_statistics.py` holds the name to it.

That includes a reading at one
moment against the mean over the interval: a temperature the service calls an instant or current
value takes the spot name (`temperature_air_2m`, `temperature_dew_point_2m`,
`temperature_soil_0_05m`), and one it calls a mean or an average takes the `_mean_` name. Where the
service says neither, a temperature below daily resolution takes the spot name and one at daily or
coarser resolution keeps the `_mean_` name (GH-2651, GH-2657).

A mean the service computes from
the day's two extremes, `(max + min) / 2`, as ECCC and Geosphere's daily mean do, is neither: it
takes `temperature_air_mean_minmax_2m` and not `temperature_air_mean_2m`, which is a mean of
readings through the day and can differ from the midrange of the extremes by a degree or more
(GH-2839).

</details>

<details>
<summary>The unit, and a parser that transforms values</summary>

`unit` stays mandatory even where a service already publishes canonical units, since silently
defaulting it is how values end up wrong by a factor of ten with nothing to catch it. Note that it is
the unit at the point of declaration: if the parser transforms values before they are returned, the
declared unit is the one *after* that transformation.

</details>

<details>
<summary>Requesting what you declared</summary>

Given the metadata model above you can request either the whole dataset or a specific parameter of the dataset.

Requesting the whole dataset:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest, DwdObservationMetadata

DwdObservationRequest(
    parameters=[DwdObservationMetadata.minute_1.precipitation]
)
```

or equally

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

DwdObservationRequest(
    parameters=["minute_1/precipitation"]
)
```

Requesting a specific parameter of the dataset:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest, DwdObservationMetadata

DwdObservationRequest(
    parameters=[DwdObservationMetadata.minute_1.precipitation.precipitation_amount]
)
```

or equally

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

DwdObservationRequest(
    parameters=["minute_1/precipitation/precipitation_amount"]
)
```

</details>

## Step 2: Request class

The request class represents a request and carries all the required attributes as well as the values class that is
responsible for acquiring the data later on. The implementation is based on `TimeseriesRequest` from `wetterdienst.model.request`.

```python
from dataclasses import dataclass

from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata
from wetterdienst.provider.dwd.observation.api import DwdObservationHistory, DwdObservationValues


@dataclass
class DwdObservationRequest(TimeseriesRequest):
    metadata = DwdObservationMetadata  # the metadata model of Step 1
    _values = DwdObservationValues  # the values class of Step 3, the class itself
    _history = DwdObservationHistory  # optional: the class that reads the station history
```

`TimeseriesRequest` has one abstract method that has to be implemented: the `_all` which manages to get a listing of
stations for the requested datasets/parameters, as a `pl.LazyFrame`. A row is a station of a dataset, so a station
that has two of the datasets has two rows. The listing has the columns of `STATIONS_SCHEMA`
(`wetterdienst.model.schema`):

| Column | Type | |
| --- | --- | --- |
| `resolution`, `dataset` | String | both or neither: the values step finds the datasets of a station by them, and the core adds them to a frame that has neither |
| `station_id` | String | required: the id the values are collected by, and the station filters key on it |
| `start_timestamp`, `end_timestamp` | Datetime (UTC) | may be left out; a missing start says nothing about when the station began |
| `latitude`, `longitude`, `elevation` | Float64 | may be left out; a station without a position is listed but no distance filter reaches it |
| `name`, `region` | String | may be left out |
| `wmo_id`, `wigos_id`, `icao_id` | String | may be left out (null): the other ids of a station, which the three `filter_by_*_id` search by (see below) |

<details>
<summary>What goes into the WMO, WIGOS and ICAO id columns</summary>

The three id columns may be left out (null): the ids a station has besides its `station_id`, which the core brings into
the notation of `wetterdienst.model.station_ids` (a value that is none of it is null) and the three `filter_by_*_id`
search by.

A provider hands over what its list publishes, or the `station_id` where that is the WMO number, and pads a number its
source writes without the leading zero.

Where the `station_id` is the local part of a WIGOS id of the country's own issuer, WMO OSCAR/Surface has the id:
`with_oscar_wigos_id` (`wetterdienst.model.oscar`, with a `NationalWigosScheme`) fills it for `dwd/observation`,
`dwd/derived`, `fmi/observation` and `dmi/observation`, exact ids only (a scheme may name more than one territory).

</details>

Hand over the stations of your catalogue and the core shapes them. `station_id` is the one column every frame must
have.

<details>
<summary>How the core shapes the stations, and what it refuses</summary>

The provider hands over the stations of its catalogue and the core shapes them (`add_resolution_and_dataset` and
`shape_stations_frame` in `wetterdienst.model.request`, GH-2627):

- `station_id` is the one column every frame must have. A provider with one catalogue for all its datasets leaves
  `resolution` and `dataset` out, and the core copies the frame once per requested resolution and dataset, in the order
  of the request. A provider whose stations differ per dataset (their bounds, a catalogue per product) hands a frame
  with both, one row per station and dataset, and it is left as it is. A frame with only one of the two is a
  `ProviderContractError`: the core cannot tell which half of a pair is missing.
- A column that is left out is filled with null, and the others are cast to their types (a naive datetime is read as
  UTC, a zoned one is converted to it). A coordinate or elevation that is a text and no number is null, and the core
  logs one debug line per column with the count; a timestamp that is a string or an integer, or a missing `station_id`,
  is a `ProviderContractError`.
- A column the request does not list in `_base_columns` is dropped, with a debug line naming it. A provider's own
  columns (IMGW's `short_code`) are kept only if the request lists them there, and a reader may not build one that
  `_base_columns` leaves out: the `station_column_findings` fixture of `tests/provider/conftest.py` fails the provider
  tests for it (a column the reader keeps on purpose and drops itself is named in `INTERMEDIATE_STATION_COLUMNS`).
  A column of a provider also gets its row in the table of
  [columns of a provider](../usage/python-api/select.md#columns-of-a-provider), which a test holds to the classes.
- A frame with no rows is no stations, and a bare `pl.DataFrame()` is right: the core makes of it the empty frame of the
  columns. A provider whose catalogue can come back empty still returns early with an empty frame, because on polars
  before 2.0 a frame without columns given a `pl.lit` column has one row, not none. The core raises a `DownloadError`
  for a list without a station and drops the files it was made of from the cache, so a reader does neither
  (`_expects_stations` of `TimeseriesRequest` names where none is expected).

</details>

## Step 3: Values class

The values class is based on `TimeseriesValues` and manages the acquisition of actual data. The
request class refers to it in its `_values` attribute. It has to implement the
`_collect_station_parameter_or_dataset` method that takes care of getting values of a parameter/dataset for a station id.

The frame it returns is the long form of the readings of that station for the parameter (or, for a `grouped`
dataset, the dataset), and it is all the core asks of a provider: the docstring of
`_collect_station_parameter_or_dataset` is the contract, and these are its rules.

| Column | Type | |
| --- | --- | --- |
| `parameter` | String | required: the source's own name, `name_original`; a `grouped` dataset's frame is cut to the requested parameters by an exact match, after a name in another casing is written as the metadata declares it (GH-3595) |
| `timestamp` | Datetime | required: the instant of the reading, not null on a row that has a value; the core casts it to Datetime(us, UTC) |
| `value` | Float64 | required: in the unit the metadata declares, null where the source has no reading |
| `quality_flags` | String | optional: a provider that publishes none leaves the column out |
| `resolution`, `dataset`, `station_id` | String | not the provider's: the core writes them (`dataset.resolution.name`, `dataset.name.lower()`, the id the values were asked for) and replaces whatever the provider put there |

A sketch of a reader, where `_read` stands for your download and parsing, with every column as text:

```python
import polars as pl

from wetterdienst.model.quality_flags import Sentinel, join_quality_flags, null_sentinels
from wetterdienst.model.values import TimeseriesValues


class MyProviderValues(TimeseriesValues):
    def _collect_station_parameter_or_dataset(self, station_id, parameter_or_dataset):
        df = self._read(station_id, parameter_or_dataset)
        value, raw = null_sentinels(pl.col("value"), Sentinel("-999"))
        return df.select(
            pl.col("element").alias("parameter"),
            pl.col("date").str.to_datetime("%Y-%m-%dT%H:%M").alias("timestamp"),
            value.alias("value"),
            join_quality_flags(pl.col("flag"), raw=raw),
        )
```

The core casts, orders and completes the frame you hand over.

<details>
<summary>Casting, time zones, numbers and <code>ProviderContractError</code></summary>

A provider hands over its rows and nothing else; the core shapes the frame (`shape_provider_frame` in
`wetterdienst.model.values`, GH-2627). It writes the identity columns, casts `parameter` to String, `timestamp` to
Datetime(us, UTC) and `value` to Float64, fills `quality_flags` with a null where it is missing, orders the columns as
the long form does and drops any other, and does so before the units are converted and the duplicates removed.

A naive
timestamp is read as UTC and a zoned one is converted to it, so a source that writes local time is converted by
the provider, which knows the zone. A `value` that is no number (a text such as `n/a`) is not an error: it becomes
null, and the core logs one debug line per frame with the count. (A provider that reads its numbers through a declared
schema, such as `pl.read_json(schema=...)` with Float64 in ECCC and NWS, raises at the read on a text,
before the core sees it.)

What cannot be made to fit is an error, `ProviderContractError`: a frame without
`parameter`, `timestamp` or `value`, a `timestamp` that is a string or an integer, a `value` that is a list. Parse the
text of a time stamp in the provider.

</details>

<details>
<summary>Empty frames, connection errors, duplicates and the frame snapshot</summary>

A frame with no rows is a station without data, and a bare `pl.DataFrame()` is the right way to say so: whatever columns
it has or lacks, the core makes of it the empty frame of `LONG_SCHEMA` and no rows follow from it, so a provider builds
no empty schema of its own. A connection that cannot be made is an error, never an empty frame. Rows may come in any
order, more than once (of the rows that share `resolution`, `dataset`, `parameter` and `timestamp`, the first that has a
`value` is kept, with its `quality_flags`, or the first row where none has one) and outside the requested window (the
core cuts it). A column that is not in the table is not part of the contract and is dropped.

`tests/provider/frames.snapshot.json` holds what the core hands out for every offline test of a
provider (`uv run poe frames:snapshot`), so that a change to what a provider hands over shows in its diff.

</details>

<details>
<summary>Fetching the files of the next station ahead</summary>

A provider whose files are one set per station can also have them fetched while the station before is parsed, by
implementing `_files_ahead(station_id, datasets)`, which names the URLs its collection downloads and the expiry it
downloads them with (`FilesAhead`); see [Fetch-ahead](architecture.md#request-stations-values). The URLs must be the ones
the collection asks for with that expiry, or what is fetched ahead is not found again. Files that every station reads
(a file of the whole network) are fetched once, by whoever asks first. The hook is held to the collection by a test that
records the URLs and the expiry the collection really downloads with (`tests/model/test_files_ahead_hooks.py`).

</details>

<details>
<summary>Quality flags and their legend</summary>

A source that publishes a quality flag for a reading adds the string column `quality_flags`,
built with `join_quality_flags` from `wetterdienst.model.quality_flags`: the source's ordinary quality
flag as the first argument, written as the plain code, and every further kind it publishes as
`kind=expression`, which is written `kind:code` after it, comma-separated and in the order given
(`join_quality_flags(pl.col("QFLAG"), measurement=pl.col("MFLAG"), source=pl.col("SFLAG"))` gives
`G,measurement:T,source:7`). A blank flag is left out and a reading without a flag is null. A provider
that publishes none leaves the column out, and the base class fills it with a null.

Document each
code of the source next to the provider's page and quote its documentation in the test.

Tell what each
kind of token means in `LEGENDS` of `wetterdienst.model.quality_legend`, under `provider/network`: the answers
of `with_metadata` carry it as `metadata.quality.legend`, and `tests/model/test_quality_legend.py` fails until
the kinds the reader passes to `join_quality_flags` are the kinds listed there. Give `codes` only for a set the
source documents, in its words, with the document in `documentation`; for the others say in the `meaning` where
the source tells them. A network with no flag of the source has only the tokens of the core in its legend, and its
answers say in `metadata.quality.source_flag_note` that the library carries none (`SOURCE_FLAG_NOTES` names a source
that publishes one that is not read yet).

</details>

<details>
<summary>Missing-value sentinels</summary>

A source that writes a number or a text for a value it does not have (`-999`, `99.9`, `NaN`, `---`, a wind
direction `0`) is mapped to null in the reader, before the unit conversion, and its text is not lost: map it
with `null_sentinels` from `wetterdienst.model.quality_flags`, which returns the cleaned value and the `raw` text together, and
pass the text as the last kind of the flags, `join_quality_flags(plain_flag, raw=raw)`, which writes
`raw:-999` after the plain flag. Declare the text as the source writes it (`Sentinel("-999")`, not
`-999.0`); a value read from text keeps the text of its own cell. `Sentinel(..., where=...)` limits it to a
parameter, `to=0.0` makes it a value the source documents (no precipitation), and `non_numeric=True` takes
every text that is no number for one. A wide frame keeps the text beside each column with `clear_sentinels` and
`unpivot_with_raw`.

A value no sensor can have produced (4021 degrees) is no sentinel and is not the reader's to
judge, see below. Add a stub of the source with the sentinel written as the source writes it to
`tests/provider/value_stubs.py` and name each `raw:` token it must carry in `tokens`.

</details>

**A reader judges nothing.** The values core judges what no sensor can have produced. The reader decodes the codes
its source documents (`Sentinel`), hands the numbers over in the unit of its source, and:

- **hands the text beside the number** where it converts or interprets a text before the core sees it;
- **declares no bounds**, as the plausibility ranges are the same for every provider;
- **hands over what only it knows** as rules of `wetterdienst.model.judge`.

<details>
<summary>What the core judges</summary>

What no sensor can have produced (a number outside the physical range of its parameter, a
station pressure the elevation does not allow, a sensor that did not move for hours, a reading its neighbour contradicts,
an amount a little below its floor) is judged by the values core, in canonical units, with the mode the request chose
for each of the [plausibility checks](../data/plausibility.md) (GH-3676), and the bounds the caller sets per parameter
(`limits`, GH-3687), and the verdict of the source's own quality flag (`source`, GH-3677, a map of the codes a
provider documents as wrong, in `model/source_flags.py`); the core writes `rejected:<check>,raw:<text>`
(hard) or `suspect:<check>` (soft) itself.

</details>

<details>
<summary>The text beside the number</summary>

A reader hands the text beside the number where it reads a text and converts or interprets it before the core sees it: a
column `source_text` of the frame next to `value`. The core writes it in the `raw:` token of a value it rejects
(`raw:-0.80`, not `raw:-0.8`). A reader whose `value` is a text needs nothing (its `value` is the text), one whose
`value` is a number gets the number as short as it goes, and one that converts the number itself hands the text it
read.

</details>

<details>
<summary>Bounds and the other checks</summary>

A reader declares no bounds: the table `wetterdienst/model/plausibility_ranges.py` is the same for every provider, by
canonical parameter name and, where the quantity grows with the span, by resolution, in the canonical unit (°C, hPa,
m/s, mm, MJ/m², a fraction in percent, a duration in hours), and judges a new network's
parameters as soon as they have a canonical name (`tests/test_docs_plausibility.py` holds the coverage table of
[the page](../data/plausibility/judging.md) to it).

A parameter the table has no bound for gets the one of its family, or of
its unit type; a new quantity with a record is added to the table with its source (the WMO record rounded outward, then
the definition, then a named source), once for all networks, and `tests/provider/physical_ranges.py` reads the same
table for the provider tests. A bound a provider alone would want is not an entry: the rules it hands over (see
"Rules only the provider knows" below) are, and `Bound` is the one narrow case.

The other checks are declared in `model/judge.py`: the station pressure held to the elevation of the station
(`ELEVATION_PRESSURE`, for every network that has an elevation; a list that writes 0.0 for an elevation it does not
know is named in `ELEVATION_ZERO_IS_UNKNOWN`), the amounts a model writes below zero (`FLOORS`), the runs of one
value that `stuck` takes for a stopped sensor (the table `RULES` of `model/persistence.py`, with the source of each limit), the road's run rule (`RUNS`), and
the jumps that `step` takes for a reading that is none (the table `RULES` of `model/rate_of_change.py`, a spike and a step per parameter and resolution, with the source of each limit), and the relations that `relations` holds two readings of one file to (the table of `model/relations.py`: a maximum, a mean and a minimum, a dew point, a gust, and the sunshine of a day against the day length of `model/sun.py`; a provider that collects a dataset whole, `grouped`, gets them without a line of its own, and a rule only it knows is a `Beside` of `consistency`).

</details>

<details>
<summary>Rules only the provider knows</summary>

A provider hands over what only it knows by overriding `TimeseriesValues._plausibility_rules(station_id, dataset)` and
returning rules of `wetterdienst.model.judge`, in canonical names and units: `Bound` (a range for one station, such as
the stations without frost), `Beside` (a reading that the reading of another parameter at the same timestamp
contradicts: it is given both values and says whether the first is no reading), and `StuckPeriod` (a sensor of one
station that did not work in a span of days). A relation needs its second parameter in the frame, so the dataset is
`grouped`; the core never downloads one. Name the number each stub's reader rejects in `verdicts` (and the soft ones
in `suspects`), and add the network and its datasets to `COVERAGE` in `wetterdienst/model/plausibility.py` and to the
table of `docs/data/plausibility/judging.md`, which `tests/test_docs_plausibility.py` holds to what the core is told.

</details>

## Step 4: What a new provider brings with it

The tests hold every provider to the same rules, and fail until a new one has what they look for:

| Add | Where |
| --- | --- |
| a provider page and an overview entry | `docs/data/provider/<provider>/`, [overview](../data/overview.md) |
| licence and credit line | `license` and `attribution` in the metadata ([Step 1](#step-1-metadata)) |
| what the terms test asks | the provider page and [the page on the data](../data/provider/data-use.md) |
| a stub of the station catalogue | `tests/provider/station_catalogue_stubs.py` |
| a station-id list, if the list fills `wmo_id`, `wigos_id` or `icao_id` | `station_id_list` in the metadata |
| a stub of the values, or the reason for none yet | `tests/provider/value_stubs.py` (`NO_STUB`) |
| an offline test of the request | `tests/provider` |
| the snapshots | `frames:snapshot`, `contracts:snapshot` |
| a changelog entry for what a caller can observe | a file of `changelog.d/backend/` |

Record the snapshots once the tests are there, and read the diff:

```bash
uv run poe "frames:snapshot"
uv run poe "contracts:snapshot"
```

<details>
<summary>The provider page and its generated tables</summary>

A provider page goes under `docs/data/provider/<provider>/`, with its resolutions and datasets, and an entry in the
[overview](../data/overview.md).

The key facts, the matrix of datasets and the parameter tables are not written by hand: a page asks for them with the
directives `{provider-facts}`, `{provider-matrix}`, `{provider-resolution}` and `{provider-dataset}`
(`docs/_gen/provider_pages.py`; copy an existing page), and a network that needs a key also needs its setting in
`AUTH_FIELDS` there. The names, units and order of the parameters in the `{provider-dataset}` tables are stored in
`tests/metadata/generated_tables.snapshot.json`: after an intended change run `uv run poe metadata:snapshot`.
`tests/test_docs.py` compares the pages with the metadata and the registry, and the README states how many services
there are.

</details>

<details>
<summary>Licence and credit line</summary>

`license` and `attribution` in the metadata (Step 1). A provider that states no
terms declares `"license": None` and is named with the reason in `LICENSE_NOT_STATED` of
`tests/ui/test_response_metadata.py`. The provider is listed on the
[licences and credit lines](../data/provider/licenses.md) page by itself, which is built from these fields. The
answers carry the note of what wetterdienst did to the data on their own (`model/processing_note.py`), the same for
every provider.

</details>

<details>
<summary>What the terms test asks</summary>

`tests/test_provider_terms.py` asks of the terms of a provider:

- a `## License` section in the provider page that links the licence each network declares;
- a row in [the page on the data](../data/provider/data-use.md), under "How it asks the provider", that links that
  section;
- for a network that needs a key: a row under "Keys and credentials" on the same page, and the provider in the list
  of keyed providers in the test;
- an `attribution` in the metadata, or an entry in `ATTRIBUTION_NOT_ASKED` with the words of the terms;
- for each new directory of `tests/provider` that holds data files: its name under "The repository's own files".

</details>

<details>
<summary>The station catalogue stub</summary>

A stub of the station catalogue goes in `tests/provider/station_catalogue_stubs.py`: rows of the real list, served
through the provider's own reader. The rules of `tests/provider/station_catalogue.py` apply to it, and to the live
list in `test_station_catalogues_live.py` (marker `remote`). A provider of one country adds its bounding box to
`COUNTRY_BBOX` there, so that a station outside the country is found.

</details>

<details>
<summary>The station-id list</summary>

A network declares its station-id list, if the station list fills `wmo_id`, `wigos_id` or `icao_id`, as
`station_id_list` in its metadata (`StationIdList`: the resolution, the dataset and the id columns), which is what
[`station-ids`](../usage/station_ids.md#the-lists) asks. `tests/metadata/test_station_id_list.py` holds the
declaration to the stub of that list (a stub that fills an id of an undeclared network, or a declaration that names a
column its stub does not fill, fails) and to the table of that page. The test also lists the networks that declare
one, so add the new network there (and to the keyed ones, if it needs a key).

DWD observation declares:

```python
_DwdObservationMetadataSpec = {
    # ... the other fields of Step 1
    "station_id_list": {"resolution": "daily", "dataset": "climate_summary", "ids": ["wmo_id", "wigos_id"]},
}
```

</details>

<details>
<summary>The values stub and the offline test</summary>

A stub of the values goes in `tests/provider/value_stubs.py`, or the network and the reason it has none yet in
`NO_STUB` (Step 3).

An offline test of the request is built from a response of the source as it is served, so that it runs without
the network (`uv run poe "test:offline"` runs the selection on its own; a test that reaches upstream carries the
`remote` marker).

A test under `tests/provider` that goes through `TimeseriesValues` is held to the generous
ranges of `tests/provider/physical_ranges.py`; one that serves numbers that are no readings carries
`@pytest.mark.synthetic_values`, and `Options(plausibility="soft")` where the test wants those numbers returned, as the
core would reject them. A network with no offline fixture is named with the reason in
`NO_VALUES_FIXTURE` or `NO_STATIONS_FIXTURE` of `tests/provider/test_frames_snapshot.py`.

</details>

<details>
<summary>Snapshots and changelog</summary>

`uv run poe "frames:snapshot"` records the frames the core handed out for the new tests, and
`uv run poe "contracts:snapshot"` the Python surface, which lists the request class, and the OpenAPI document and
the command line help where the provider adds an option. The diff of both is read in the pull request.

A changelog entry records what a caller can observe, with the issue number: a file of `changelog.d/backend/`.

</details>
