# GHCN (Global Historical Climatology Network)

Daily and hourly observations of more than 100,000 stations around the globe, gathered from many weather services.

```{provider-facts} noaa/ghcn
```

## A first request

The daily maximum temperature of the first week of July 2024 in New York's Central Park (station `USW00094728`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest

request = NoaaGhcnRequest(
    parameters=[
        "daily/data/temperature_air_max_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("USW00094728").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=noaa \
  --network=ghcn \
  --parameters=daily/data/temperature_air_max_2m \
  --stations=USW00094728 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=noaa" \
  -d "network=ghcn" \
  -d "parameters=daily/data/temperature_air_max_2m" \
  -d "stations=USW00094728" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "noaa",
  "network": "ghcn",
  "parameters": "daily/data/temperature_air_max_2m",
  "stations": "USW00094728",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Station ids** are GHCN's 11 characters, such as `USW00094728`.
- **Hourly** returns one reading per full hour ([more](#one-reading-an-hour)).
- **Elevation 0.0** is often written for an unknown height, and is read as unknown ([more](#elevation-00-is-no-elevation)).
- **Quality:** `quality_flags` holds NCEI's verdict ([more](#the-sources-own-verdict-source)).

## Datasets

```{provider-matrix} noaa/ghcn
```

<details>
<summary>Station lists, files, hours and quality flags</summary>

#### Overview

NOAA Global Historical Climatology Network is a collection of **hourly** and **daily** weather data put together from multiple weather
services around the world, even those where at this moment no data is publicly offered. Resolution is fixed on daily,
because this is the most common and maintainable resolution with most observations practiced all over the world.

The GHCN-Hourly dataset represents the previously existing ISD (Integrated Surface Database).

Each station's `wmo_id` is the WMO station number the lists give it, null for the many stations that
have none.

#### Elevation 0.0 is no elevation

GHCN writes `elevation` 0.0 for a station of which it knows no elevation: 54 of the 271 stations
at 0.0 in the hourly list stand between 150 and 4,329 m (CHM00052940 reads 500.2 to 998 hPa), and
BRM00083566 of the daily list is inland at about 827 m. The stations frame keeps the 0.0 as GHCN
writes it, so that a station on a coast at 0.0 m is not lost. Where the elevation is used, 0.0 is
read as unknown (`ELEVATION_ZERO_IS_UNKNOWN`): the plausibility check `elevation` of the station
pressure does not judge a station at 0.0, and `interpolate` and `summarize` asked about an elevation
leave such a station out, as they do a station with no elevation, instead of bringing its readings
from a height of 0 m ([interpolation at an elevation](../../../../usage/interpolation/method.md#height-and-pressure),
GH-3708). A station at 12.0 m is a height and is corrected.

#### Lost signs in the station lists

Both station lists have lost the sign of some stations' coordinates: 48 stations (UK, Spain, France, Algeria, Burkina
Faso and others) are listed east of Greenwich where they lie west of it, 6 to 4,571 km off, and 7 are listed north of
the equator where they lie south of it. The daily list (`ghcnd-stations.txt`) and the hourly list
(`ghcnh-station-list.csv`) have it, sometimes the same station in only one of them. Each was checked against two or
more other sources (ECA&D, the other GHCN list, ISD history, DWD MOSMIX, OpenStreetMap, Wikipedia, AEMET); ECA&D's
key-less station lists carry the true west position of the UKE, SPE and FRE ids.

NOAA NCEI was sent a report of every position corrected here on 2026-11-01 and has not answered (2026-11-22). The
reader corrects them from a table in `provider/noaa/ghcn/api.py` (`LOST_LONGITUDE_SIGN_STATIONS`,
`LOST_LATITUDE_SIGN_STATIONS`). A row is changed only while the list still gives exactly the position the table
recorded when the station was checked, so a list that NOAA corrects, or moves, is read as NOAA gives it, and an id the
list uses for another station is not touched. The table stays until NOAA has fixed its lists. The [full migration guide](https://github.com/earthobservations/wetterdienst/blob/v0.211.0/docs/usage/migrating.md#which-rows-are-returned)
lists the corrections up to 0.211.0 with their release, the [changelog](../../../../changelog.md) any later ones.

The table is not complete. A station was found by comparing the daily with the hourly list (a latitude within 0.06
degree and a longitude that agrees only with the sign reversed), which finds only a station that has a partner in the
other list within a few km. Three more were seen and are not corrected, as two independent sources do not yet agree on
them: Gecitkale, Yulinu/Takokagyn (RSM00025187) and Shemya. Check a position that looks wrong against a second source,
and report it as an issue.

#### `TAXN` is not served

The readme of GHCN-Daily (v3.35) defines `TAXN` as "Average daily temperature computed as (TMAX+TMIN)/2.0". Nothing is
published under it: `ghcnd-inventory.txt` has no `TAXN` row among its 144 elements, and the whole of
`by_year/2026.csv.gz` (27.2 million rows) has none (read 2026-11-08). So there is nothing to serve, and
`temperature_air_mean_2m` (`TAVG`) is the daily mean the files hold. A mean of the two extremes you can compute from the
`TMAX` and `TMIN` that are served ([GH-3762](https://github.com/earthobservations/wetterdienst/issues/3762)).

#### The daily station list for some parameters

The daily list reads `ghcnd-inventory.txt`, which gives the first and last year of each element of each station. A
request for the whole `daily/data` lists every station the inventory has a line for, from the first year of any of its
elements to the last. A request that names some parameters (`daily/data/precipitation_amount`) lists only the stations
whose inventory has at least one of their elements (`name_original`: `PRCP`), and `start_timestamp` and `end_timestamp`
are the span of those: 1 January of the first year, and 31 December of the last, or none where the last year is the one
running or, from January to March, the one before: the inventory states years only, and no
station has a report of the new year when it begins. With several parameters a station is listed for any of them, and the span runs from the earliest first year to
the latest last year of the elements it has; no element counts with another. A station asked for by id that has none
of the named elements is no station of the request: `values` answers empty with the `unknown-station` warning, and
`interpolate` and `summarize` by its id raise a 404. The whole dataset has no such filter, and a latitude and longitude
need no id.

#### The hourly station list and its start

The hourly list (`ghcnh-station-list.csv`) has no record span. `ghcnh-inventory.txt`, beside it (93 MB, a row for each
station and year with the number of reports of each month), gives a start: `start_timestamp` is the first day of the
first month in which the station has a report, so a window before it neither counts the station nor reads its file.
The file names no element, so it cannot filter the stations of a parameter, and a month with a single report counts.
A station of the list that the inventory has no row for has no start and counts for every window; the real list has
none. So have the 99 USW stations (of 2,966) whose first month is January 2005: for them the inventory begins there,
and 71 of the 99 have reports in their `_por.psv` file from 2001 to 2004 (USW00094060 WOLF POINT 29 ENE from 2001-12-20),
so a start of 2005-01 would leave them out of a window before 2005 even when they are named by id. The first line of
the files of 1,842 stations of all 9 kinds of id was read (2026-12-01): none of the 1,487 stations of the 8 other kinds
and none of the other 256 USW stations (the 106 that begin in 2004-05 among them) has data before its inventory
start. The other 38,771 stations have a start.

There is no `end_timestamp`. The inventory lags by source, not alike, and by as much as 3.5 years: on 2026-12-01 it was
last modified 2026-10-21 and its newest month with reports was February 2026, none of the 1,949 USC (COOP) stations has
a row after December 2025 although their `_por.psv` files run to October 2026, 153 USW stations stop in June 2023
(USW00003047, MONAHANS 6 ENE, reports continuously to November 2026), and some USC stations resume after gaps. Of 1,588
stations that an end at the last month with a row (a threshold of two years before the newest month) would have
ended, 217 had data after it, 201 of them in November 2026 (the review of the pull request). So the last month is not
read, and no rule on it was found that does not end stations that still report.

The inventory is read with the list (cached as long as the list is) and parsed once per cached copy, in under a second
and with about 260 MB more at the peak than the 93 MB body held; a list built again in the process reuses the result
(38,870 rows), so the second parse that every rank, name or values call made is gone. The cached body is still read from
disk for each list. A body that is no inventory (an empty one, a page of an outage with a 200, a file with no header or
no row) or is cut off in its last line is a `DownloadError` that names the URL, never a list without starts. The search
for a WMO, WIGOS or ICAO id does not read it.

#### Where the daily files are read

`daily` reads the per-station files of NCEI, `https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/<id>.csv.gz`
(gzipped, one row for each reading, none for a reading that is missing), which are current for every station. A file is
kept for 12 hours. NCEI's `access/<id>.csv` files are not read: they answered 403 (2026-08-04) and 404 (2026-11-18).

**The AWS mirror, as a fallback.** When NCEI fails for a station (any failure but a 429: a 404, a 5xx, a reset or a
timeout, no connection, a body that is no by_station file), its file is read from the AWS Open Data bucket
`noaa-ghcn-pds` (`csv.gz/by_station/<id>.csv.gz`), which NOAA maintains and which serves the station list and the
inventory too. The answer carries one warning for the request, `source-fallback`, that gives how many stations were read
so (and the first ten) and says their values come from the mirror and may be older; those stations are not told to have
no values (`parameter-without-rows`, `station-without-rows`), as the mirror's file may only end earlier. A 429 is never a
reason to fall back: it is raised as the `ProviderRateLimitError`. Where the mirror does not help, only a 404 of both is
a station without a file, left out with a `file-skipped` warning; any other failure is raised, NCEI's if it answered.

NCEI is asked once and for no more than 10 seconds of silence, so that the mirror is read inside the 60 seconds of a REST
request even when NCEI hangs; once NCEI failed (but for a 404, which is one station's) the rest of the walk goes straight
to the mirror, and the next request asks NCEI again. The cache is keyed by the URL, so the copy of the mirror is a file
of its own and is not served once NCEI answers again.

The mirror's files are not all up to date: those of an alphabetical block of ids, from `USR0000CJUA` to `ZI000067991`
(4,650 files, of which 4,533 were written on 2025-02-09 and 117 on 2023-12-27), have not been rewritten since, so they
end on or before that date (USW00094728, New York City Central Park, on 2025-02-05; USS0054K01S, McNeil River, on
2025-02-06). The block is not only the United States: it holds all `USW` and `USS` stations and others such as `UZM`
(Uzbekistan), `VMM` (Vietnam), `VQ1` and `VQC` (Virgin Islands) and `UV` (Burkina Faso). The later days exist in the
mirror's `by_year` and `parquet` files, which the library does not read (read 2026-11-18).

**Environment Canada.** GHCNd v3.35 (2026-10-01) indexes Environment Canada's stations with network code `N`
(`CAN01012475`) where network `0` (`CA001012475`) was used. The rules of the reader for these stations (a peak gust
WSFG of 0 below 31 km/h is not reported, and the direction beside it) read the source flag `C` of the row, not the id.

#### Rows whose date is no time of day

A row of an hourly file whose `DATE` is no time of day is not read, and the answer carries one
`unreadable-timestamp` warning with how many rows of the files read there were, whatever the window
(GH-4859). A file in which more than half of the rows, or of the last thousand, are such is a 502 (`DownloadError`): its
format has changed, and an answer of no rows would read as a station without data.

The file of Tokyo (`JAI0000RJTD`, read 2026-12-17) has nine, `2026-04-03T24:00:00` to
`2026-12-03T24:00:00`, on the third of each month. They are not the midnight that ends the day:
the rows of 23:00 and of the next 00:00 stand on both sides of them with values of their own
(14.75 and 15.35 degC on 3 April), and the row between reads 0.7 degC. Read as a second reading of
that midnight, one could replace the real one.

#### One reading an hour

The hourly files hold every report of a station, and `hourly` returns one reading for each parameter
and full hour, stamped with the hour (GH-3000). The temperature of Denver in 2026 (read
2026-10-17) has 9,146 rows in 6,854 hours, one to seven in an hour: the routine METAR at :53
(source 413), the SPECI and further `FM15` reports filed between, and at the synoptic hours a SYNOP
at :00 (source 412). The 5-minute rows of the file (source 343) hold `precipitation_5_minute` and
none of the elements `hourly` reads. For each parameter:

1. a reading belongs to the full hour it is nearest to: 14:53 to 15:00, 14:20 to 14:00, and 14:30
   to 15:00 (a half hour goes to the later hour);
2. of the readings of an hour the one kept is the one the file gives a value for, so that a
   parameter a SPECI does not carry (a SPECI has no sea level pressure) is read from the report that
   has it;
3. then the one nearest to the full hour, which is the routine METAR at :51 to :54 unless a report
   was filed closer, a SYNOP at :00 included; then the earlier of two at the same distance.

The kept reading is stamped with the full hour (15:00 for the METAR of 14:53), as DWD and ECCC stamp
their hourly readings, so that `interpolate`, `summarize` and `min_coverage`, which count the readings
of an hour on the full-hour grid, find them. The parameters of an hour may come from different
reports (temperature from the SPECI of 22:59, sea level pressure from the METAR of 22:53), and the
`source:` token of `quality_flags` says which source a reading is from. The minute of the report is
no longer returned; read the file for it. An hour in which a parameter has no value in any report
has one null for it, which only `drop_nulls=False` shows.

#### Hourly precipitation

The `precipitation` column of GHCNh holds the amount of a METAR's precipitation group, which is the
amount since the last routine report: the reports of an hour repeat a growing total, and the
file's documentation (section IX) says to take the last report of the hour for the hour's total.
`hourly` returns it as `precipitation_amount_since_last_routine_report` (called
`precipitation_amount` until GH-2841), one report for each UTC clock hour, stamped with the full
hour that report is nearest to like every other parameter (15:00 for the routine METAR of 14:53 at
LAX, which closes the clock hour 14):

1. the last report of the hour that holds a precipitation and was filed at the station's routine
   minute, the most common minute of its reports that are no SPECI in that month (`:53` at LAX and
   Denver; of two equally common minutes the later one; the documentation: "the most common minute
   closest to the end of the hour"). A station changes its minute: LAX in 1996 reports at :00 (SAO)
   until June and at :50 to :54 (METAR) from July;
2. else the last report that is no SPECI (`FM16`, `SAOSP`), for an hour whose routine report is
   missing or late;
3. else the last report.

What is filed after the routine report is passed over, because its amount is what fell since that
report, which the routine report of the next hour holds again. At LAX in 2022, 4 of the 98 hours
with several reports end in a SPECI: 17:00 UTC on 2022-03-28 reads 12.4 mm at :53 and 0.2 mm at
:57. From source 413 `FM15` reports at other minutes follow too: Denver 2026-09-18 23:00 UTC reads
21.6 mm at :53 and 0.0 mm at :59. A missing value (`-9999`) of the report kept is the hour's, and
the amount of an earlier report of the hour does not stand in for it.

This still is the total of a closing report, as the source gives it: at LAX the amounts of one
hour are not always monotonic (2022-03-28 18:00 UTC reads 2.5, 3.3 and 3.5 mm in SPECI of another
source, then 2.8 mm in the METAR).

##### Precipitation of source 412 (GH-3016)

At Denver, since April 2026, the `precipitation` of the METAR rows at the hours 02, 05, 08, 11, 14,
17, 20 and 23 UTC (:53, one hour before the 3-hourly synoptic terms) comes from source 412,
"SYNOP/FM12 or BUFR Surface Land Observations decoded by NOAA/NCEI" (`precipitation_Report_Type`
`FM94_1`, the station as `WMO-72565`), not from the METAR (source 413, `ICAO-KDEN`) as before and as
in the other hours. Of the 1,418 precipitation values of Denver in 2026 (read 2026-10-17) 672 are
source 412, at those hours and six at 00:00. Chicago O'Hare and Boston have source 412 too, from the
same month. The documentation names no period for them, and they do not agree with the station's own
gauge: the GHCN-daily PRCP of Denver is 0.0 for 2026-04-02 to 2026-04-04, while source 412 reads 2.0
mm at 05:53 and 13.0 mm at 11:53 of 2026-04-02, and 52.0 mm at 14:53 on 2026-06-22, when the daily
total is 0.0. Of the 95 non-zero amounts at Denver 46 lie in a window of three days of which the
daily total is 0.0 on each (Chicago O'Hare 25 of 63, Boston 4 of 33). The largest amount a day of
source 413 reads is close to the daily total (Denver 2026-09-20: 3.0 mm and 3.0 mm), and the 24-hour
total that source 412 files too is (`precipitation_amount_last_24h`: 2.8 mm at 11:53 on 2026-06-22, the
2.8 mm of the METARs of 03:38 to 03:53 that day).

`hourly` returns the source 412 amounts as they are, with `source:412` as the mark, because what
they are is not known. A caller that needs the precipitation of an hour should leave out the
readings with `source:412` (`quality_flags` containing `source:412`) and take the `daily`
resolution for longer spans.

#### The source's own verdict (`source`)

The check `source` reads the quality flag NCEI returns with the value and flags the codes its documentation words as a
failed check, an erroneous or a suspect value.

**Daily.** The first token of `quality_flags` is `QFLAG`, blank (left out) for a value that "did not fail any quality
assurance check". The [GHCN-Daily readme](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt) says: "QFLAG1 is the
quality flag for the first day of the month. There are fourteen possible values: Blank = did not fail any quality
assurance check", and words the others as follows. All of them are read: `D` failed duplicate check; `G` failed gap check;
`I` failed internal consistency check; `K` failed streak/frequent-value check; `L` failed check on length of multiday
period; `M` failed megaconsistency check; `N` failed naught check; `O` failed climatological outlier check; `R` failed
lagged range check; `S` failed spatial consistency check; `T` failed temporal consistency check; `W` temperature too warm
for snow; `X` failed bounds check; `Z` flagged as a result of an official Datzilla investigation. The CSV returns such a
value (the `TMAX` of Central Park of 1869-06-22 is 172, tenths of a degree, with `QFLAG` `I`; read 2026-11-02), and so does
the reader: `I,source:Z,suspect:source`. (The token `source:Z` is the data source of the value, the SFLAG, and has nothing to
do with the check of that name, whose token is `suspect:source` or `rejected:source`.)

**Hourly.** The first token is `<element>_Quality_Code`, whose meaning depends on the source of the element (the `source:`
token), as Table 3 of the [GHCNh documentation](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf)
lists it. The codes read are the ones it words as a verdict. `Suspect` is the milder level: `hard` flags it
`suspect:source` and nulls `Erroneous`; so it does for every code of the daily `QFLAG`, which has one level, and of source
382 but its `R`, "suspect with regard to the times or period of occurrence", which is the milder level.

| `source:` | codes read, as the documentation words them |
| --- | --- |
| 313, 314, 315, 322, 335, 343, 344, 346 ("Legacy Codes for Sources 313, 314, 315, 322, 335, 343, 344, 346 include") | suspect level: `2` "Suspect"; `6` "Suspect, data originate from an NCEI data source"; erroneous level: `3` "Erroneous"; `7` "Erroneous, data originate from an NCEI data source" |
| 220, 221, 222, 223, 347, 348 ("Legacy Codes for Sources: 220, 221, 222, 223, 347, 348 include") | suspect level: `2` "Suspect"; erroneous level: `3` "Erroneous" |
| 382 ("Legacy Codes for Source 382 for precipitation (as given in C-HPD documentation)") | suspect level: `R` "Indicates data values are suspect with regard to the times or period of occurrence"; erroneous level: `X` "failed global extreme exceedance check"; `N` "failed negative precipitation check"; `Y` "failed state extreme exceedance check (performed on daily totals)"; `K` "failed streak/frequent-value check"; `G` "failed gap check"; `O` "failed climatological outlier check"; `Z` "flagged as a result of an official Datzilla investigation"; `Q` "Indicates value failed an extreme value test (value will be present)" |
| 345 ("Legacy Codes for Source 345 (for relative humidity and wind speed only)"), for `humidity_relative` and `wind_speed` only | erroneous level: `3` "Error (erroneous data)" |
| 220, 221, 222, 223, 313, 314, 315, 322, 335, 343, 344, 346, 347, 348 ("For these sources, relative humidity and wet-bulb temperature are not directly measured, but rather derived from other measured variables. These can have the following QC flags"), for `humidity_relative` only | suspect level: `f` "Suspect or Error flags for 1 or more of the input measurements"; erroneous level: `o` "Out of range (relative humidity only - with values < 1 or > 100)" |
| the same sources, for `temperature_wet_2m` only | suspect level: `f` "Suspect or Error flags for 1 or more of the input measurements" |

The letters `o` and `f` of the derived humidity occur: the file of station `USW00014755`
(`GHCNh_USW00014755_por.psv`, read 2026-11-02) has 2,479 `f` and 14 `o` of source 223 on `relative_humidity`. They are read
for those two parameters alone, as the same letters are the integration's own "Odd cluster" and "Frequent value" on the
temperature, the dew point, both pressures, the wind direction and the wind speed (a check of the dataset's own
processing, not read).

Not read: the `0`, `1`, `4`, `5` and `9` of those lists (not checked, good, calculated, removed, passed), the `1` of source
345 ("Issue (field-length overflow)", a fault of the record, no verdict on the value) and its `0` "Good", the letters of the
integration's own checks (`c` climatological outlier, `s` spike, `l` failed logistical consistency, ... of Table 3: they
name the check of the dataset's own processing, and `o` and `f` on the six elements it checks), the letters `A`, `P`,
`U`, `I`, `M`, `R` of the legacy lists that say a value was accepted, replaced, inserted or edited, and `D`, `M` and `A`
of source 382 (deleted, missing, an accumulation).

With `plausibility={"source": "hard"}` the value is null and the token is `rejected:source,raw:<text>`, except
for the milder level (`Suspect`, `R` of source 382 and `f` of a derived humidity), which stays `suspect:source`; the default is `soft`, which keeps the value and writes
`suspect:source` for both, so interpolation, summaries and `min_coverage` leave it out. See [the check `source`](../../../plausibility/judging.md#the-sources-own-verdict-source).

</details>

## License

The NOAA GHCN incorporates data of multiple weather services across the globe. The 
[NOAA GHCN description](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861) page
includes more information on the usage, references, qualities etc.

<details>
<summary>The terms in detail</summary>

NOAA waives its rights in the data under the
[Creative Commons Zero 1.0 Universal Public Domain Dedication (CC0-1.0)](https://creativecommons.org/publicdomain/zero/1.0/):
the [GHCNh record](https://data.noaa.gov/onestop/collections/details/76ca9a6c-a4d4-45a8-b4a9-a336d474ba55) says so,
and [NOAA's Open Data Dissemination program](https://registry.opendata.aws/noaa-ghcn/) says it of GHCN-Daily (NCEI's
own record of GHCN-Daily states a citation and no licence). Attribution is requested, not required; do not state or
imply that NOAA endorses you, or that modified data is NOAA's original. Cite the product as its record asks.

</details>

```{toctree}
:hidden:

hourly.md
daily.md
```
