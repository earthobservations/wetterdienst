# Observation

Measurements of the automatic, wind and rain stations in Hungary, from 10-minute to monthly values.

```{provider-facts} hungaromet/observation
```

## A first request

The daily mean temperature of the first week of July 2024 in Budapest (station `44121`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest

request = HungaroMetObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("44121").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=hungaromet \
  --network=observation \
  --parameters=daily/data/temperature_air_mean \
  --stations=44121 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=hungaromet" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean" \
  -d "stations=44121" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "hungaromet",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean",
  "stations": "44121",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **History** begins in 2002.
- **Hourly values before December 2020** differ from later ones ([more](#hourly-values-before-2020-12-01)).
- **Sensor heights** are not stated, so the air temperature is `temperature_air`.

## Datasets

```{provider-matrix} hungaromet/observation
```

<details>
<summary>The products, parameters, missing values and requests</summary>

#### Overview

The observations of the stations of HungaroMet, read from the files of its Meteorological Data Repository,
`https://odp.met.hu/climate/observations_hungary/` (see [the terms of use](../index.md#license), which the data is
under). The repository has six products, each in up to three releases, which are the periods of the library:

| directory | `resolution/dataset` | stations (2026-12-21) | `historical` | `recent` | `now` |
| --- | --- | --- | --- | --- | --- |
| `10_minutes` | `10_minutes/data` | 342 in the list, 296 in service | 2002 to last year | this year to yesterday | yesterday on |
| `10_minutes_wind` | `10_minutes/wind` | 24 (5 also in the list of the automatic stations) | 2002 to last year | this year | yesterday on |
| `hourly` | `hourly/data` | as `10_minutes` | 2002 to last year | this year | yesterday on |
| `daily` | `daily/data` | as `10_minutes` | 2002 to last year | this year | none |
| `monthly` | `monthly/data` | as `10_minutes` | 2002 to last year | this year | none |
| `daily_rain` | `daily/rain` | 1,001 in the list, 426 in service | 2002 to last year | this year, to the end of a month (see below) | none |

A station has an archive for each period, and a station with a long record has several historical ones, each named for
the days it holds (`HABP_1D_13704_20020101_20040317_hist.zip`, `..._13704_20050727_20251231_hist.zip`); a request reads
those that reach into its window. A station is named by its number of five digits (`13711`, Fertőrákos). Each station
list has a row for each period a station was in one place, from which the station gets its first start (no earlier than 2002-01-01, as no archive begins before it: 570 of the 1,001
rain stations opened earlier, 13601 in 1935, and an estimate of the rows of a request would count decades without
data; for the monthly values, whose stamp is the first day of the month, the month of it) and its last end;
the end of a station in service is the day the list was written, which is no end and is null here.

The stations a request lists are those of the list that have an archive in the directories of the periods the window
reaches (a station that closed in 2020 has none in `recent`). Two kinds of archive have no row in the list that they
belong to, and are handled so: the rain gauges of two automatic stations (23201, 56300) have archives of `daily_rain` and
are not in the list of the rain stations, so the stations of `daily/rain` are completed from the list of the automatic
stations (with their position and name, and no start or end, as the dates of the list are those of the automatic station); and two archives of a single day in `daily/historical` (14308, 57612) belong to a station that no list carries,
which is therefore not a station here.

The `recent` archives of the rain gauges are written monthly and end with a month: on 2026-12-21 those of 13600 and 13710 ended on
2026-10-31, so the rain of November and December is not there yet, whereas the automatic stations are written once a day (the daily archives at about 09:50 UTC, so yesterday's
daily value is there from the late morning on) and their monthly archives once a month (on 2026-12-10, ending with 2026-11).
The `recent` archive of a station that has closed stays as it was in its last year and can hold days that its last
`historical` archive lacks (the rain gauge 52312: 2021-07-01 to 2021-09-30; 44625: 2025-01-07 to 09), so a window
after the last `historical` archive of a station reads `recent` too.
Two stations start in their list after their first value: the rain gauge 25823 (list 2026-08-01, first row 2026-07-31, which a window of that day alone does not find) and 46314 (list 2026-01-12, a one-day archive of 2023-08-01, which no window reaches), as the core takes the date of the list for the start of the station.
The `historical` archives of the automatic stations for 2025 were written on 2026-01-02, those of the 10-minute wind
stations on 2026-04-23: if that repeats, the 10-minute wind of a year is in no release from the turn of the year until
the archive is written (`recent` begins again on 1 January), and a window of that time returns no rows for it.
HungaroMet's description states the update by the kind of station (daily for the stations of the automatic network, monthly for
the rain gauges).

#### Parameters

Every column of the files is read except those named below; the name of a parameter is the library's own canonical name
and the original name is the source's column (`t`, `ta`, `rau`, ...). The sensor heights are not stated in the files
(the air temperature is read as `temperature_air`, not `temperature_air_2m`), and the soil depths are those of the
column names, `et5` to `et100` in centimetres. What a daily value covers, as the documentation says it and as it was
measured against the files of the finer resolution, is in the description of each parameter and in the
[time reference](../../../time_reference/hungaromet.md):

- the **daily** values of the automatic stations are those of a fixed UTC+1 day, all year, without daylight saving time
  (23:00 UTC of the day before to 23:00 UTC of the date), except the precipitation `rau`, which covers 05:40 UTC of the
  date to 05:40 UTC of the next day (the documentation says 06:00 to 06:00), and the minimum and maximum temperature
  `tn`, `tx`, which cover 18:00 UTC of the day before to 18:00 UTC of the date (for the potential evaporation `upe` the
  UTC+1 day is assumed: the source states none, and it has no hourly values to compare);
- the **daily precipitation of the rain stations** is that of the day from 06:45 of the date to 06:45 of the next (local
  time), read from a gauge, with the snow depth at 06:45;
- the **monthly** values are the sums, means and extremes of the daily values of the month, and are null where the daily
  files miss a day of that element (measured at 13711 and 13704; the month a station closed in, 13704's 2004-03, has values
  that its daily values do not account for).

Not read, with the reason:

| column | what it is | why it is left out |
| --- | --- | --- |
| `sg` | gamma dose rate, nSv/h | the library has no quantity for it |
| `suv` | UV radiation, MED/h | the library has no unit for it |
| `fxm`, `fxs` | the minute and second of the 10-minute gust (`fxdat` for the hourly one: hour and minute) | a time of day, no value |
| `fud` | the prevailing wind direction of the day, as a text (`NyÉNy`) | a text of the wind rose |
| `fs` (daily, monthly) | the mean wind of the day as the hourly synoptic values | the same wind as `f` |
| `tsn`, `tsn24` | the minimum of the temperature near the surface | the height above the ground is not stated |
| `Q_*` | the quality code of each value | "fejlesztésre fenntartva" (reserved for development): empty in every file |

#### Missing values

A missing value is `-999` in every column, which is null here with the text as the last token of `quality_flags`
(`raw:-999`). In the form of the precipitation a null is normally not a gap: HungaroMet has no code for a dry day, so
on the days checked `rf1` was `-999` only where no precipitation was measured, and `rf2` is `-999` where there is no
second form. The snow depth of the rain stations (`rh`) is a depth in centimetres or a code: `-3` patches of snow, `-2`
under 0.5 cm, `-1` not measurable; these three are null with their text (`raw:-3`), and `0` is no snow (or none known).

#### Hourly values before 2020-12-01

The hourly files hold two kinds of value. The values of the hour (`r`, `ta`, `tn`, `tx`, `fx`, `f` and `sr`) are over
the hour that ends at the stamp at every date. The instantaneous values (`t`, `p`, `u`, `v`, `fs`, `fsd` and the soil
temperatures) are, up to and including 2020-11-30, the 10-minute value that is stamped **20 minutes before** the hourly
stamp, and from the stamp 2020-12-01 00:00 UTC on the 10-minute value of the same stamp (measured at five stations, the
switch is exact at two). The library does not move them: the stamp is HungaroMet's, and the hour an instantaneous value
belongs to is 20 minutes earlier than the stamp for the older data. The sea level pressure `p0` and the water temperature `tviz` are
instantaneous values of the hour too, which could not be measured against the 10-minute files before 2020-12-01 (`p0` has no
10-minute value, `tviz` is read at one station), so the shift is not stated for them. The same holds for `weather`
(`we`), which has no 10-minute value either.

`weather` is HungaroMet's code of the weather picture, from 1 (clear) to 601 (thunder), listed in the parameter's
description. It is not a WMO code table, so its numbers do not mean what those of other providers' `weather` mean.

The form of the precipitation at the rain stations (`rf1`, `rf2`) is `precipitation_form_observer` and
`precipitation_form_secondary_observer`: HungaroMet's own list from 0 (drizzle) to 10 (dry thunderstorm), listed in
the descriptions. Its codes are not those of `precipitation_form`, where 6 is liquid precipitation and here hail.

#### Request pattern

The reader fetches only the
archives of the stations asked for and of the periods the window reaches (and `recent` for a station that has closed,
see above), the oldest first (so that a stamp in two releases is the one of the historical archive, which has the later
checks), with a cache that keeps `historical` for a week, `recent` for an hour and `now`, which the server rewrites every
10 minutes (the 10-minute products) or every hour (the hourly one), for five minutes.

The rows beside the window are read too, as the plausibility checks that look for a run of one value or a jump judge
the series before the window is cut; they are not returned. They reach as far as the longest run that can be `stuck`
and two days more (about 15 days of 10 minutes, 22 of hourly, 362 of daily values; 31 days of monthly ones). Where a run
near the window is long enough to count, the whole calendar years around those days are read, as the step the series is
reported at is that of the year, and where the year cannot tell it, every row of the archives. All of them
are the rows of the archives the window reaches: an archive that holds no day of the window is not read for them, so a
run that crosses from one archive into the next (the turn of the year, or the two archives of a station that left and
came back) is judged on the side the window is on. The listing of the `historical` directory is kept for 12 hours, so
just after the archives are renamed at the turn of the year a window of the new year may skip last year's archive by
its old name and answer empty for up to 12 hours. The closed station whose `recent` archive holds days its last
`historical` one lacks has them for a lookup by its id, not for a lookup by its name, as the end of the station in the
list is the one of the `historical` archive. The stations of a window in a past year are those that have a `historical`
archive: a station that has only a `recent` one (the rain gauges that opened lately have no other) is found for a window
of the current year only. A closed station with only a `recent` archive is not known to exist.

</details>

```{toctree}
:hidden:

10_minutes.md
hourly.md
daily.md
monthly.md
```
