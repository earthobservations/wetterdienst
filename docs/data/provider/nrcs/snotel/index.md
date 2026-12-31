# SNOTEL

Snow depth, snow water equivalent, precipitation and temperatures of the SNOTEL stations in the mountains of the western United States and Alaska.

```{provider-facts} nrcs/snotel
```

## A first request

The daily snow depth of the first week of January 2024 at Red Mountain Pass, Colorado (station `713`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest

request = NrcsSnotelRequest(
    parameters=[
        "daily/snowpack/snow_depth",
    ],
    start="2024-01-01",
    end="2024-01-07",
)
values = request.filter_by_station_id("713").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=nrcs \
  --network=snotel \
  --parameters=daily/snowpack/snow_depth \
  --stations=713 \
  --timestamp=2024-01-01/2024-01-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=nrcs" \
  -d "network=snotel" \
  -d "parameters=daily/snowpack/snow_depth" \
  -d "stations=713" \
  -d "timestamp=2024-01-01/2024-01-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "nrcs",
  "network": "snotel",
  "parameters": "daily/snowpack/snow_depth",
  "stations": "713",
  "timestamp": "2024-01-01/2024-01-07"
}
```

<!-- /tabs -->

## What to watch for

- **A day** is the station's own, in standard time ([time](#time)).
- **Readings** of a day are taken at its start; extremes and increments cover the day.
- **Values are revised:** raw, then provisional, then approved.
- **Units** come back metric; the source writes inches and Fahrenheit.

## Datasets at a glance

```{provider-matrix} nrcs/snotel
```

<details>
<summary>The network, its datasets, units, times and flags</summary>

#### Overview

SNOTEL (SNOwpack TELemetry) is the automated snow and climate network of the NRCS: 934 stations in the station list
(2026-12-17), 919 of them in service, in the
mountains of the western United States and Alaska, which report snow depth, snow water equivalent, accumulated
precipitation, air temperature and, at most of them, soil temperature, and some more elements that are not read here
(wind, humidity, radiation, soil moisture). The values come from the key-less
[AWDB REST API](https://wcc.sc.egov.usda.gov/awdbRestApi/swagger-ui/index.html) of the National Water and Climate
Center, the database behind its [report generator](https://wcc.sc.egov.usda.gov/reportGenerator/). No authentication is
required.

Two endpoints are used: the station list (`/services/v1/stations`: id, name, state, position, elevation, begin and end,
the offset of the station's clock) and the values (`/services/v1/data`) for one station, the elements of one dataset and
a window. The station list holds the 919 stations in service (their end is written as 2100-01-01, the API's "still in service",
and is null here) and 15 that were taken out of service (305 in Colorado in 2013, 678 in New Mexico in 2015, 1038 in Idaho
in 2008, 201 in Alaska in 1986, ...), which keep their end.

A station is named by the number of its triplet (`713` for `713:CO:SNTL`, Red Mountain Pass, Colorado); the 934 numbers
are unique in the network. A request for values asks for it as `713:*:SNTL`.

#### Datasets

| dataset | parameters | daily | hourly |
| --- | --- | --- | --- |
| `snowpack` | snow depth (`SNWD`), snow water equivalent (`WTEQ`) | yes | yes |
| `precipitation` | the increment of the day (`PRCP`), the accumulation of the water year (`PREC`) | both | accumulation only |
| `temperature_air` | observed (`TOBS`), maximum (`TMAX`), minimum (`TMIN`), average (`TAVG`) | all four | observed only |
| `temperature_soil` | observed at 2, 4, 8, 20 and 40 inches below the surface (`STO`) | yes | yes |

Each element of a station has a begin of its own: at Red Mountain Pass the snow water equivalent begins on 1979-10-01 and
the snow depth on 1996-11-05, and the begin of a station in the list (the earliest of the 934 is 1937-10-01) is later
than the first value of some stations: Spratt Creek (778) is listed from 1983-10-01 and has the water equivalent from
1979-10-01. The elements of 131 of the 896 stations of twelve states (California answered a 500) begin before their
station, by up to four years (513 and 778). So the `start_timestamp` of a station is the begin of the list less six years,
which no first value precedes in what was measured: it bounds the stations a search by place reads for a window, and
leaves out no station that has values in it. It is no begin of the station.

- **Precipitation** is two things in the NWCC's database. `PREC` is the *accumulation since the start of the water year*
  (1 October), a running total of 17.7 in at Red Mountain Pass on 2026-12-12; `PRCP` is the *increment of the day*, 0.0 in
  on that day. They are `precipitation_amount_water_year` and `precipitation_amount`, and the accumulation is never
  reported as the precipitation of a day. The source has no hourly increment (`PRCP` is hourly at one station of 919), so
  the hourly data has the accumulation only; the difference of two hours is not an hourly amount, as the accumulation of
  an hour is read at the precision of its gauge, 0.1 in.
- **Soil temperature** is named for the depth of the sensor. The depths are in inches, and the canonical names state a
  depth in metres, so each takes the nearest: 2 in (5.08 cm) is `temperature_soil_0_05m`, 4 in (10.16 cm)
  `temperature_soil_0_1m`, 8 in (20.32 cm) `temperature_soil_0_2m`, 20 in (50.8 cm) `temperature_soil_0_5m` and 40 in
  (101.6 cm) `temperature_soil_1m`. The standard of SNOTEL is 2, 8 and 20 inches; a depth a station lacks has no values.
  Only the first sensor of a depth is read: 15 stations (949 and 2080 in Alaska, 1056 in Utah and 12 in Nevada,
  2026-12-17) have a second one (`ordinal` 2), which is a series of its own and is not returned.
  Soil moisture (`SMS`, percent of the volume at the same depths) is not read: the canonical table has no name for it
  that is not tied to DWD's soil models.
- **Air temperature** has no sensor height in the source, so it is `temperature_air`, `temperature_air_max`,
  `temperature_air_min` and `temperature_air_mean` with no height, not the 2 m names. The NWCC warns that "SNOTEL air
  temperature data contains a known bias. This bias is rooted in the sensor conversion equation and varies through the
  output range." The `C` flag ("a different equation has been applied to the original sensor voltage") marks the values
  it corrected.

#### Units

The API writes every value in US customary units (inches and degrees Fahrenheit; `storedUnitCode` of each element), which
the metadata declares, so that the values come back in millimetres, centimetres and degrees Celsius like any other
network's (`convert_units` off gives the inches). The station elevation is in feet and is read in metres. The inch is a
unit of the source and no target: `unit_targets` offers no `inch`.

Three values checked by hand against the NWCC's report generator for Red Mountain Pass on 2026-12-12 (`daily/start_of_period`,
"Start of Day Values"): snow water equivalent 10.6 in is 269.24 mm, snow depth 40 in is 101.6 cm and the maximum air
temperature 14.5 °F is -9.72 °C.

#### Time

- **A day** is the station's own, in standard time at a fixed offset from UTC, with no change of clocks: the
  `dataTimeZone` of the station list is -8 for the 846 stations of the contiguous states and -9 for the 88 of Alaska
  (2026-12-17); the report generator says the same by drawing its charts "for the Pacific Standard Time timezone". The daily
  stamp is the date of that day at 00:00 UTC, as for every daily stamp of the library.
- **Readings are the reading at the start of the day.** The report generator writes "Report Instantaneous Data As: Start
  of Day" and gives the snow depth, the water equivalent, the accumulation, the observed air temperature and the observed
  soil temperature as "Instantaneous - Start of Day" and the maximum, the minimum, the average and the increment as "Day".
  The API has the parameter `periodRef`, "whether data shall be returned with a timestamp at the START of the period for
  which it was recorded or the END", whose default is the END: the reading of 00:00 a day later is dated with the day it
  ends. The reader asks for START, as the report generator's `start_of_period`, so that the value of a date is the
  reading at 00:00 of that date. Checked against the hourly data: the daily snow depth, accumulation and observed
  temperature of 2026-12-13 to 2026-12-16 at Red Mountain Pass equal the hourly values at 00:00 of those dates, and the
  `periodRef` makes no difference to the day's maximum or to the hourly values.
- **An hour** is a time of the station's standard time, which the reader converts to UTC with the offset of the station
  (`dataTimeZone`): 10:00 at Red Mountain Pass is 18:00 UTC, 10:00 at an Alaskan station 19:00 UTC. The hourly values are
  "Instantaneous" in the report generator. The last hour of a day is available a few hours later: at 19:17 UTC on
  2026-12-17 (11:17 at Red Mountain Pass) the last hour was 10:00.
- The first of the window is also the first reading read: a daily window is asked for by its dates, an hourly one by the
  hours in the station's time, cut into stretches of at most 366 days (a request of six years of two elements, 116,000
  values, took 40 seconds), and the library cuts what is outside the window afterwards.

#### Quality flags and missing values

Each value has two flags, which `quality_flags` carries as the quality control flag, then `qa:` and the quality assurance
flag (`V,qa:P`): the legend of both is in the answer's metadata (`with_metadata`) and on the page of
[quality flags](../../../quality-flags.md). The NWCC states that "the data you have obtained ... are subject to revision
regardless of indicated Quality Assurance level", and a value changes from raw (`R`) to provisional (`P`) to approved
(`A`) as it is reviewed, so the answers are kept for five minutes where they reach into the last three days, for an
hour for the weeks after, and for twelve hours for what is older, never for good. An answer of `[]` (an unknown station,
or a window without data) for a window that ended more than three days ago is not kept at all.

The API writes no sentinel (no `-99.9`) in the 58,000 daily values of 20 stations over a year, nor in the hourly values read:
a value that is missing is an entry with the flag `M` (or `S`) and no `value`, which is null here and has no row unless
`drop_nulls` is off. A day the database has no entry for has no row. The API leaves out the values flagged `S` (suspect)
unless it is asked for them (`returnSuspectData`), which the reader does not do, so no suspect value is returned. The
original value of a day that the database marks missing can be a number no sensor produced (-14,710 °F, flagged `S`
and then `M`): the reader never asks for original values, so such a number never arrives. The library's own plausibility
checks (`range`, `stuck`, `step`, `relations`) apply to the values that do.

</details>

## License

The data is public domain, as the NRCS's catalogue entry states, and comes with the NRCS's warning that it is subject to
revision and released without liability. See [the NRCS page](../index.md#license) for the terms, quoted.

```{toctree}
:hidden:

daily.md
hourly.md
```
