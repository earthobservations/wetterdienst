# Observation

## Overview

The big treasure of the DWD is buried under a clutter of a 
[file server](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/).
The data you find here can reach back to 19th century and is represented by over 1000
stations in Germany according to the report referenced above. The amount of stations
that cover a specific parameter may differ strongly, so don't expect the amount of data
to be that generous for all the parameters.

Available data/parameters on the file server is sorted in different time resolutions:

- **1_minute** - measured every minute
- **5_minute** - measured every 5 minutes
- **10_minutes** - measured every 10 minutes
- **hourly** - measured every hour
- **subdaily** - measured 3 times a day
- **daily** - measured once a day
- **monthly** - measured/summarized once a month
- **annual** - measured/summarized once a year

Depending on the time resolution of the parameter you may find different periods that
the data is offered in:

- **historical** - values covering all the measured data
- **recent** - recent values covering data from latest plus a certain range of historical data
- **now** - current values covering only latest data

The period relates to the amount of data that is measured, so measuring a parameter
every minute obviously results a much bigger amount of data and thus smaller chunks
of data are needed to lower the stress on data transfer, e.g. when updating your
database you probably won't need to stream all the historical data every day. On the
other hand this will also save you a lot of time as the size relates to the processing
time your machine will require.

The table below lists every (useful) dataset on the file server with its combinations
of available resolutions. In general only 1-minute and 10-minute data is offered
in the "now" period, although this may change in the future.

The two dataset strings reflect on how we call a dataset e.g. "PRECIPITATION" and
how the DWD calls the dataset e.g. "precipitation".

| Dataset \ Granularity                                     | 1_minute | 5_minutes | 10_minutes | hourly | subdaily | daily | monthly | annual |
|-----------------------------------------------------------|----------|-----------|------------|--------|----------|-------|---------|--------|
| `PRECIPITATION = "precipitation"`                         | ✅        | ✅         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |
| `TEMPERATURE_AIR = "air_temperature"`                     | ❌        | ❌         | ✅          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `TEMPERATURE_EXTREME = "extreme_temperature"`             | ❌        | ❌         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |
| `WIND_EXTREME = "extreme_wind"`                           | ❌        | ❌         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |
| `SOLAR = "solar"`                                         | ❌        | ❌         | ✅          | ✅      | ❌        | ✅     | ❌       | ❌      |
| `WIND = "wind"`                                           | ❌        | ❌         | ✅          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `CLOUD_TYPE = "cloud_type"`                               | ❌        | ❌         | ❌          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `CLOUDINESS = "cloudiness"`                               | ❌        | ❌         | ❌          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `DEW_POINT = "dew_point"`                                 | ❌        | ❌         | ❌          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `PRESSURE = "pressure"`                                   | ❌        | ❌         | ❌          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `TEMPERATURE_SOIL = "soil_temperature"`                   | ❌        | ❌         | ❌          | ✅      | ❌        | ✅     | ❌       | ❌      |
| `SUNSHINE_DURATION = "sun"`                               | ❌        | ❌         | ❌          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `VISIBILITY = "visibility"`                               | ❌        | ❌         | ❌          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `WIND_SYNOPTIC = "wind_synop"`                            | ❌        | ❌         | ❌          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `MOISTURE = "moisture"`                                   | ❌        | ❌         | ❌          | ✅      | ✅        | ❌     | ❌       | ❌      |
| `CLIMATE_SUMMARY = "kl"`                                  | ❌        | ❌         | ❌          | ❌      | ✅        | ✅     | ✅       | ✅      |
| `PRECIPITATION_MORE = "more_precip"`                      | ❌        | ❌         | ❌          | ❌      | ❌        | ✅     | ✅       | ✅      |
| `WATER_EQUIVALENT = "water_equiv"`                        | ❌        | ❌         | ❌          | ❌      | ❌        | ✅     | ❌       | ❌      |
| `WEATHER_PHENOMENA = "weather_phenomena"`                 | ❌        | ❌         | ❌          | ❌      | ❌        | ✅     | ✅       | ✅      |
| `URBAN_TEMPERATURE_AIR = "urban_temperature_air"`         | ❌        | ❌         | ✅          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_PRECIPITATION = "urban_precipitation"`             | ❌        | ❌         | ✅          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_PRESSURE = "urban_pressure"`                       | ❌        | ❌         | ✅          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_TEMPERATURE_SOIL = "urban_temperature_soil"`       | ❌        | ❌         | ✅          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_SUN = "urban_sun"`                                 | ❌        | ❌         | ❌          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_WIND = "urban_wind"`                               | ❌        | ❌         | ✅          | ✅      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_SOLAR = "urban_solar"`                             | ❌        | ❌         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_TEMPERATURE_EXTREME = "urban_temperature_extreme"` | ❌        | ❌         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |
| `URBAN_WIND_EXTREME = "urban_wind_extreme"`               | ❌        | ❌         | ✅          | ❌      | ❌        | ❌     | ❌       | ❌      |

This table and subsets of it can be printed with a function call of
``.discover()`` as described in the API section. Furthermore, individual
parameters can be queried.

## WMO numbers of the stations

The station descriptions on the file server carry no WMO number, so `wmo_id` is read from DWD's
[Stationslexikon](https://www.dwd.de/DE/leistungen/klimadatendeutschland/statliste/statlex_html.html), an HTML
table with a row for every station and product (the table itself is the same address with
`?view=nasPublication`, 5.9 MB). Its column `Stationskennung` is the id the station has in the network
of the product: for the products `SY` (synoptic station) and `MN` (the automatic network that took over
the synoptic stations) it is the WMO number (Berlin-Dahlem `00403` is `10381`, Hamburg-Fuhlsbüttel `01975`
is `10147`), for the other products the id of that network (`03319` is the climate station of Berlin-Dahlem,
`46552` its rain gauge), and for most `SY` and `MN` rows an id of DWD's own that is no WMO number (`H808`,
`Q870`). Only a number of five digits of `SY` or `MN` is a `wmo_id`; every other station has `wmo_id` null.

Read 2026-11-16, 314 of the 13,779 stations of the table have one (279 of the 1,284 stations of
`daily/kl`, 22 %: the main stations; 209 of the 573 of its `recent` period, 36 %). A station with the same
number in `SY` and `MN` has it once, and none of the 314 has two different ones; where one did, its `wmo_id`
would be null and a warning in the log would say so. A number may belong to two station ids where the station
moved and kept it (`10427` is Altastenberg `00098` until 1954 and Kahler Asten `02483` after), and a search by
`wmo_id` finds both.

The table is kept for a week in the cache and for a day in the process, so a number is at most eight days old. A
failure to read it is remembered for five minutes, so that a page that is down is not asked for by every request.
The server is waited for ten seconds and asked once, and the requests that ask at the same time share one read. It
is a page and not a data format, so it is read by the names of its headers, and a page that has changed (a header
renamed, no row, no WMO number at all) is an error that names the address. The stations are the answer and the number
an addition: when the page cannot be read or is no longer the table, or no connection can be made to `www.dwd.de` (a
host other than the `opendata.dwd.de` the stations are listed from), the stations come back with `wmo_id` null and the
warning `wmo-ids-unavailable`. A rate limit of the provider (a 429) is still raised, and not remembered.

## WIGOS ids of the stations

DWD publishes no WIGOS station identifier with its stations. WMO's register
[OSCAR/Surface](https://oscar.wmo.int/surface/) lists `0-276-<issue number>-<Stations_ID>` for stations of DWD:
`0-276-3-73` is Aldersbach-Kramersepp, the station `00073`. A station gets that as its `wigos_id`, and
only that: the id is the exact one, the `station_id` is the local part of a WIGOS id of Germany's issuer (`276`),
and no station is matched by its name or its position. The one difference of notation is the zeros that DWD pads its
ids to five digits with (`00073`) and OSCAR does not write (`73`). The issue numbers read are `3` (secondary
stations, 361 ids), `6` (the city climate stations, 6) and `2` (3); the ids of issue numbers `0` and `1` (the radar of
Borkum `0-276-0-10103`, the Taunus Observatory) are not DWD station numbers, whatever they look like, and are not
read. The WMO's own `0-20000-0-<WMO number>` of the main stations is not the id of their `station_id` either, so the
stations of the Stationslexikon with a `wmo_id` have no `wigos_id` from this, but for the four whose national id is
the only one OSCAR lists (`00096` Neuruppin `0-276-2-96`, `00399` Berlin-Alexanderplatz, `15813` Lingen-Baccum,
`19912` Bichl).

Read 2026-11-19, 370 of the 6,422 stations of the network have one (298 of the 1,507 stations of the datasets at
1 minute, 366 of the 6,320 of `daily`; OSCAR lists 366 of them as operational and 4 as closed). Checked against
OSCAR's names, 366 of the 370 are spelled alike and the other four differ in the umlaut (`Großenkneten` and
`GROSSENKNETEN`); `06106` Rechlin is 37.6 km from the position OSCAR gives it, all the others within 10 km. Where OSCAR listed two WIGOS ids with one local part, the station would have
none and a warning in the log would say so; none did. A `wigos_id` that DWD's own list published would be kept.

The register is one request for Germany (2,495 stations, 1.9 MB, no key) and is kept for a week in the cache and for a
day in the process, so an id is at most eight days old. A failure to read it is remembered for five minutes. The
server is waited for ten seconds and asked once (the client's default is 30 s and a second attempt), and the requests
that ask at the same time share one read. The
stations are the answer and the id an addition: when `oscar.wmo.int` cannot be reached, answers a page that is not
the register (a waiting page, an error in a 200, a second page, no WIGOS id at all: never an empty register, and it is
not kept in the cache) or a status that fails, the stations come back with `wigos_id` null and the warning
`wigos-ids-unavailable`. A rate limit (a 429) is raised, and its message names OSCAR, which limits, not DWD.
`dwd/derived` (the datasets with DWD station ids), `fmi/observation` and `dmi/observation` read their `wigos_id` the
same way, with their own issuers.

## Stations that the station list does not carry

The name and the position of a station come from the station description of its dataset and period
(e.g. `KL_Tageswerte_Beschreibung_Stationen.txt`), and the stations that you can request are those that the
description lists and that have a data file. A few stations have data files and no line in the description
of any period. They are not listed and their data cannot be requested, as there is no position and no name to offer
them with. When the stations of a dataset are read for all of its periods, wetterdienst logs a warning that names them,
once for each process, so that a missing station is explained; a request for some periods only does not, as another
period may list the station. The remedy is DWD's, which publishes the files and not the lines. DWD was asked on
2026-11-07 to add the missing lines and has not answered (2026-11-22); until it does, the stations stay unlisted
([GH-3258](https://github.com/earthobservations/wetterdienst/issues/3258)). A late answer is a new issue.

A station that the descriptions of several periods of a request list has the name, position, elevation and region of
the newest, the earliest `start_timestamp` that any of them gives and the latest `end_timestamp` (null where the newest
leaves it out, as the climate_urban lists do for some stations): the dates of the whole record that the request reads.
The `now` directories of the 1 and 5 minute precipitation have a second description, `..._Stationen_partner.txt`, for
the stations of partners. It is read with the main one, which counts for a station that both list.
DWD writes it less often than the main one: read on 2026-12-24 it was of 2026-10-19, and so were the end dates it
gives. With `periods=["now"]` alone, a station that only it lists is therefore left out of a search by name or a listing
for a later window, and is read by its id.

Read on 2026-11-07 against the live server, 24 stations in 20 directories under `observations_germany/climate/`
(`multi_annual` was not read). A station counts only if no station description of the dataset has a line for it, in any
period or year:

| Directories | Stations with files and no line |
|---|---|
| `daily/kl`, `daily/weather_phenomena`, `monthly/kl`, `monthly/weather_phenomena`, `annual/kl`, `annual/weather_phenomena`, `subdaily/air_temperature`, `cloudiness`, `moisture`, `soil`, `visibility`, `wind` | 01018, 02996, 05047 |
| `daily/water_equiv` | 01018, 04167 |
| `daily/more_weather_phenomena` | 00047, 01018, 01315, 02072, 03733, 03802, 04655, 05047, 05171, 05206, 05678 |
| `hourly/wind_synop` | 00991, 02039 |
| `10_minutes/precipitation` | 01315, 02072, 03432, 03704, 04211, 05206, 05678 |
| `10_minutes/solar` | 07432 |
| `10_minutes/extreme_wind` | 03775 |
| `1_minute/precipitation` | 15851 (`recent/1minutenwerte_nieder_15851_akt.zip`) |
| `10_minutes/wind_test` | 00430, 02100, 03023 (a directory wetterdienst does not read) |

03704 and 04211 of `1_minute/precipitation` have a line in the description of another year. `monthly/climate_indices`
and the third `annual` dataset show nothing with this count, but their layout was not looked at further, so the list may
not be complete. The `dwd/derived` soil stations are on [its page](../derived/index.md).

## Parameter details

### Precipitation (5 minutes)

The precipitation dataset contains the following parameters:
- rs_05
- rth_05
- rwh_05
- rs_ind_05

of which only `rs_05` and `rs_ind_05` are available in the `recent` and `now` period.

### Cloud types

| Cloud type      | Code   |
|-----------------|--------|
| Cirrus          | 0      |
| Cirrocumulus    | 1      |
| Cirrostratus    | 2      |
| Altocumulus     | 3      |
| Altostratus     | 4      |
| Nimbostratus    | 5      |
| Stratocumulus   | 6      |
| Stratus         | 7      |
| Cumulus         | 8      |
| Cumulonimbus    | 9      |

DWD's descriptions of the dataset name no cloud type codes and only `-999` as a missing value. The files write `-1` in the
type fields as well, and wetterdienst returns it as null; see below.

### Obscured sky

The hourly cloud cover fields — `cloud_cover_total` (`v_n`) and `cloud_cover_layer1` to
`cloud_cover_layer4` (`v_sN_ns`) — carry `-1` where the sky could not be seen at all, which is
SYNOP's N = 9. It says that no amount could be given, rather than giving one, so wetterdienst
returns it as null.

Left as it stands it would be read as −1 eighths and converted like any other cloud cover, so a
default request would report −12.5 % of the sky covered.

DWD's own dataset description documents only `-999` as a missing value and says nothing about `-1`,
so the reading is from the data: across station 00003's hourly record `-1` stands in 1.2% of
observations, and fog codes (`ww` 40 to 49) accompany 69.1% of those against 0.8% of the rest —
`45` and `47`, "fog, sky invisible", most of all. If you need to tell an obscured sky from a plain
gap in the record, the **hourly weather_phenomena** dataset still carries the weather code for that
hour.

The cloud *type* fields — `cloud_type_layer1` to `cloud_type_layer4` (`v_sN_cs`) — write the same
`-1`, and it is returned as null too, with the text DWD wrote kept as `raw:-1` in `quality_flags`.
It is not a type of cloud and DWD documents no such code: in the hours of stations 00433, 01420,
02014 and 03921 (all periods, read 2026-11-03) that have a type of `-1` in the first layer, 2,633 of
2,641 have an obscured first layer beside it. Before this was read as null, these docs called it
"Automated", which no DWD description says.

### Measurement method indicators

Two DWD parameters say *how* a value was obtained rather than what was measured, and DWD writes
them as letters in files that are otherwise numeric: `P` for a human person, `I` for an instrument.

- `cloud_cover_total_measurement_method` (`v_n_i`) in the **hourly cloud_type** and
  **hourly cloudiness** datasets
- `visibility_measurement_method` (`v_vv_i`) in the **hourly visibility** dataset

Values in wetterdienst are numeric throughout, so a letter has nowhere to go. Both parameters are
therefore decoded on the way in:

| value | source letter | meaning      |
|-------|---------------|--------------|
| 1     | P             | human person |
| 2     | I             | instrument   |

The digits are wetterdienst's, not DWD's. They follow the order DWD lists the letters in, and `0`
is deliberately left unused so that "not measured" stays distinguishable from either method.

Before this decoding both parameters were declared but silently dropped, so a request for them
returned nothing at all.

### Columns that are not parameters

Some columns in the files are not measurements and are not declared as parameters, so they never
appear in a result and cannot be requested:

- **cloud type abbreviations** (`v_s1_csa` - `v_s4_csa`) in **hourly cloud_type** -- the letter form
  of the numeric `cloud_type_layerN` (`v_sN_cs`) code beside each one, matching it exactly across
  the 398,381 records sampled (`0` = CI ... `9` = CB), so nothing would be recovered by decoding
- **weather text** (`ww_text`) in **hourly weather_phenomena** -- German prose spelling out the
  numeric `weather` (`ww`) code beside it. Across 443,827 records every code maps to exactly one
  text, and two codes share a text, so the text says strictly less than the code
- **record markers** (`eor`, `struktur_version`), which close every DWD observation record at every
  resolution, and the radiation temperature diagnostic (`strahlungstemperatur`) in **10 minute
  urban_temperature_air**

`tests/provider/dwd/observation/test_api_metadata.py` keeps the two halves apart, so a parameter
cannot be declared and dropped at the same time -- which is how several came to be advertised while
never returning a value.

### Solar timestamps and true local time

**hourly solar** does not stamp its records on the hour. Each one is stamped with the UTC instant
of a whole hour of *true local solar time*, so the minutes move with the season -- 0 to 20 and 49
to 59 over the year at station 00183. wetterdienst rounds those timestamps to the nearest hour, so
that a solar series lines up with every other hourly series.

The rounding discards the solar correction, so it is offered as a parameter of its own,
`true_local_time_offset`: how far true local solar time runs ahead of the record's timestamp. It is
the longitude correction plus the equation of time, and at station 00183 it runs from 40 to 71
minutes, its monthly mean tracing the equation of time about a 54.7 minute longitude term:

| month | mean offset |
|-------|-------------|
| February | 40.4 min |
| May | 57.6 min |
| November | 69.1 min |

Being a time and not a duration of sunshine or rain, it follows the `time` unit target (not `duration`, which is in
hours), so it arrives in seconds unless you ask for something else.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/solar/true_local_time_offset"],
    start="2023-11-10",
    end="2023-11-10 06:00",
).filter_by_station_id("00183")
```

### Quality

The DWD designates its data points with specific quality levels expressed as "quality bytes".

- The "recent" data have not completed quality control yet.
- The "historical" data are quality controlled measurements and observations.

The following information has been taken from PDF documents on the DWD open data
server like [data set description for historical hourly station observations of precipitation for Germany](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/precipitation/DESCRIPTION_obsgermany_climate_hourly_precipitation_en.pdf).
Wetterdienst provides convenient access to the relevant details
by using routines to parse specific sections of the PDF documents.

For example, use the `describe_fields` helper to access this information:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

# Historical hourly station observations of precipitation for Germany.
fields = DwdObservationRequest.describe_fields(
    dataset="hourly/precipitation",
    period="historical",
    language="en",  # or "de" for the German descriptions
)
```

or have a look at the example program [dwd_obs_climate_summary_describe_fields.py](https://github.com/earthobservations/wetterdienst/blob/main/examples/provider/dwd/observation/dwd_obs_climate_summary_describe_fields.py).

### Details

#### Validation and uncertainty estimate

Considerations of quality assurance are explained in Kaspar et al., 2013.

Several steps of quality control, including automatic tests for completeness,
temporal and internal consistency, and against statistical thresholds based
on the software QualiMet (see Spengler, 2002) and manual inspection had been
applied.

Data are provided "as observed", no homogenization has been carried out.

The history of instrumental design, observation practice, and possibly changing
representativity has to be considered for the individual stations when interpreting
changes in the statistical properties of the time series. It is strongly suggested
to investigate the records of the station history which are provided together with
the data. Note that in the 1990s many stations had the transition from manual to
automated stations, entailing possible changes in certain statistical properties.

#### Additional information

When data from both directories "historical" and "recent" are used together,
the difference in the quality control procedure should be considered.
There are still issues to be discovered in the historical data.
The DWD welcomes any hints to improve the data basis (see contact).

The periods overlap (the `recent` files reach back about 500 days, the `now` files a day or two). For a
timestamp that several periods hold, the answer takes the reading of the preferred period: historical over
recent over now. That holds even where the preferred file has a missing-value marker (`-999`, null) and
another has a value: 18 readings of 50 million were such in a measurement of 2026-10 (577 station-datasets,
mostly `hourly/solar` before 2024). The value of the other period is not filled in.

### Examples

As an example, these sections display different means of
quality designations related to ``daily``/``hourly`` and
``10_minutes`` resolutions/products.

#### Daily and hourly quality

The quality levels "Qualitätsniveau" (QN) given here
apply for the respective following columns. The values
are the minima of the QN of the respective daily
values. QN denotes the method of quality control,
with which erroneous values are identified and apply
for the whole set of parameters at a certain time.

For the individual parameters there exist quality bytes
in the internal DWD database, which are not published here.
Values identified as wrong are not published.

Various methods of quality control (at different levels) are
employed to decide which value is identified as wrong. In the
past, different procedures have been employed.
The quality procedures are coded as following.

Quality level (column header: ``QN_``):

```text
    1- Only formal control during decoding and import
    2- Controlled with individually defined criteria
    3- ROUTINE control with QUALIMET and QCSY
    5- Historic, subjective procedures
    7- ROUTINE control, not yet corrected
    8- Quality control outside ROUTINE
    9- ROUTINE control, not all parameters corrected
    10- ROUTINE control finished, respective corrections finished
```

#### 10 minutes quality

The quality level "Qualitätsniveau" (QN) given here
applies for the following columns. QN describes
the method of quality control applied to a complete
set of parameters, reported at a common time.

The individual parameters of the set are connected with
individual quality bytes in the DWD database, which are
not given here. Values marked as wrong are not given here.

Different quality control procedures (and at different
levels) have been applied to detect which values are
identified as erroneous or suspicious. Over time,
these procedures have changed.

Quality level (column header: ``QN``):

```text
    1- Only formal control during decoding and import
    2- Controlled with individually defined criteria
    3- ROUTINE automatic control and correction with QUALIMET
```

## Plausibility checks

Five [checks](../../../plausibility.md) judge values of this network. `range` (hard by default): the one table of
bounds of every provider, such as a wind speed below 0 or above 115 m/s, and a station pressure outside 300 to 1100 hPa or
a sea level pressure outside 850 to 1100 hPa. `elevation` (hard): a `pressure_air_site`, `pressure_air_site_mean`,
`_min` or `_max` that the standard atmosphere does not allow at the elevation of the station in the station list, from 870/1013.25 of it
(143 hPa below at sea level) to 75 hPa above it (`rejected:elevation,raw:1093.3`: the hourly `pressure` of 00433, 48 m,
where 1007.5 hPa are expected). Three of the 19 readings of 00433 and 03032 beyond 75 hPa of the standard atmosphere (909.5, 910.1 and 908.5 hPa) lie between the
margins and stay, for the check `step`, which flags them. `stuck` (**soft** by default):
a run of consecutive readings of one value as long as the table of [the limit of a run](../../../plausibility/judging.md#the-limit-of-a-run)
says for the parameter, the resolution and the step the series is written at: of `pressure_air_site` and
`pressure_air_site_mean` 72 hourly readings (5 days; 36 readings at 10 minutes, a limit the research for GH-3681 derives
and no source publishes), the constant a station without a barometer writes; and, since GH-3681, of the air temperature,
the dew point and the mean wind speed of the hourly and 10-minute datasets (24 hourly readings of a temperature at tenths
of a degree, 40 at whole degrees, the years until 1981 of the hourly `moisture` and `dew_point`; 144 at 10 minutes) and of
the daily climate summary (5 days of a temperature or a pressure, the rain above 1 mm, the gust, the snow depth); the
value is kept and flagged `suspect:stuck`, and null with `rejected:stuck,raw:997.3` where the check is hard
(`plausibility={"stuck": "hard"}`). The relative humidity and the wind direction are not judged: no source gives a
limit, and DWD's hold one value for hundreds of hours in the weather. `step` (**soft** by default): a reading that differs
from the one before it by more than the table of [the limits of a jump](../../../plausibility/judging.md#the-limits-of-a-jump-step)
says (the later reading is flagged), or that jumps away from both neighbours and back (the middle one), for the air
temperature and the dew point (hourly and 10 minutes: a spike of 8 K, a step of 20 K; daily: a spike of 25 K), the
`pressure_air_site`, `pressure_air_site_mean` and sea level pressure (60 hPa) and the mean wind speed (a spike of 10 m/s,
a step of 15 m/s). The relative humidity, the gusts and the soil temperature are not judged: their limits would flag
fog, thunderstorms and the sun. The first reading of a series is never flagged, and a null or a missing hour between two
readings leaves them unjudged. `relations` (**soft** by default): two readings of one dataset that contradict each other, **both** flagged
`suspect:relations` ([the table](../../../plausibility/judging.md#the-relations-of-one-row-relations)): in `climate_summary` the
daily maximum is not below the mean nor the mean below the minimum of the air temperature, and the daily gust is not
below the mean wind; the dew point is at most 0.2 K above the air temperature in the hourly `dew_point` and `moisture`
and the 10-minute `temperature_air`; the 10-minute `temperature_extreme` has the maximum at 2 m and at 5 cm not below the
minimum, and `wind_extreme` the highest rolling mean not below the lowest; and the sunshine of a `climate_summary`
day, an hour (`sun`, `solar`) or 10 minutes is at most the longest day length at the station, and 5 % more, at its
elevation. A relation across two datasets (the hourly gust of `wind_extreme` and the mean of `wind`) is not judged. In
the 10 stations' whole histories it flags 398 hourly dew points, 925 at 10 minutes, 42 maxima at 2 m below the minimum, 2 gusts
below the mean and 1 sunshine, none of the daily temperatures. The run of `stuck` is judged in the series of the periods read, the historical archive before the recent file, so a
station whose historical file is constant and whose recent one is not is flagged for the stretch that is; a gap of more
than four times the interval ends a run. The `-999` of every dataset and the other codes of the files are no check: they
are null with `raw:` alone. The datasets each check covers are in the [table of the plausibility
page](../../../plausibility/judging.md#where-each-check-runs).

```{toctree}
:hidden:

1_minute.md
5_minutes.md
10_minutes.md
hourly.md
subdaily.md
daily.md
monthly.md
annual.md
```
