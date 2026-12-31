# Mosmix elements: windows and steps

DWD's [element table](https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/mosmix_elemente_xls.xlsx?__blob=publicationFile&v=3)
does not say at which steps a window ends or how far into the run an element goes. This page is what the files give,
measured on 2026-11-17.

<details>
<summary>What DWD states, and how this page was measured</summary>

What DWD's element table (`mosmix_elemente_xls.xlsx`, as of 2020-05-25) gives for each element is its unit, its window
("Total precipitation during the last 3 hours") and the product that carries it. It does not say at which steps a window
ends, how far into the run an element goes, or what an element does late in a run. The only statement about range is the
product's, on DWD's [MOSMIX page](https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/met_verfahren_mosmix.html):
"MOSMIX_S (24x täglich, 40 Parameter, bis +240h), MOSMIX_L (4x täglich, ca. 115 Parameter, bis +240h)".

The measurement was key-less and read-only, on MOSMIX-L of the stations `10382` (Berlin-Tegel), `10147` (Hamburg),
`P0489` and `10961` (Zugspitze) for the runs of 2026-11-16 09 and 15 UTC and 2026-11-17 03 UTC, and on MOSMIX-S of all
5,648 stations for the run of 2026-11-17 03 UTC.

The files are DWD's, so a change of the product changes this page's truth;
`tests/provider/dwd/mosmix/test_element_cadence.py` holds the table to two trimmed runs of those files, and the table and
its columns are built from the metadata when these docs are built.

</details>

## What the table says

- Every value is the window that **ends** at its timestamp (see the [time reference](../../../../time_reference/dwd.md)), so a
  value of `RR6c` at 06 UTC is the 6 hours from 00 to 06 UTC.
- Each element keeps **one cadence for the whole run** (1, 3, 6, 12 or 24 h). There is no "hourly for the first days,
  then 3-hourly" any more: every precipitation element reaches the last step of its cadence, like `TTT` and `FF`.
- The steps fall at fixed **UTC clock hours**, not at fixed distances from the run: `RR6c` is given at 00, 06, 12 and 18
  UTC, `RRhc` at 06 and 18 UTC, `RRdc` at 06 UTC. A run at 09 UTC has its first `RR6c` at 12 UTC, 3 h after the issue.
- The UTC hours of the steps are the same in every run; only the offsets change. The table gives the first and last step
  for the run of 03 UTC, as measured.
- The first step is the next of an element's listed UTC hours after the issue (except `WPch1` and `WPcd1`, which start
  later), the last the last listed hour within +247 h (+246 h for some hourly elements; see the table) in MOSMIX-L or
  +240 h in MOSMIX-S.
- A step an element is not given at is a `-` in the file (a null with `raw:-` in `quality_flags`, and no row by
  default).
- Which elements a station gets, and at which hours, depends on the station. MOSMIX-S carries 40 of the 114 elements,
  and a quarter of its stations lack some steps of `RR1c`.

<details>
<summary>TX and TN by station</summary>

`TX` and `TN` are at 06 and 18 UTC at about 70 % of the MOSMIX-S stations (run of 03 UTC: `TX` 4,022, `TN` 3,948 of
5,648); at the others at one of them (687 `TX` at 18 only, 766 `TN` at 06 only), at all four of 00/06/12/18 (307, 290),
or at 00 or 12 UTC (166 at 12 only for `TX`, 34 at 00 only).

</details>

```{mosmix-elements}
```

## `RR1c` and `RR3c` are zero late in the run

At most German lowland stations of the runs measured (2026-11-16/17) `RR1c` is exactly `0.0` from about +100 to +125 h,
and `RR3c` often is too. These zeros are **real values, not missing ones**, so they are returned as `0.0` and no option
drops them.

- A forecast for the coming days that sums or plots `precipitation_amount_significant_weather_last_1h` therefore shows
  the days from the sixth on as dry where DWD's own 24 h total has rain.
- Use {term}`precipitation_amount_significant_weather_last_12h` or
  {term}`precipitation_amount_significant_weather_last_24h` for those days (and
  {term}`precipitation_amount_significant_weather_last_6h` where it still has rain).
- They are stamped at 06/18 and 06 UTC (00/06/12/18 for the 6 h total; see the table) and so do not line up with a
  local day.

<details>
<summary>Where the zeros start, by station group and element</summary>

The figures for `RR1c` are of MOSMIX-S: at stations below 300 m the last non-zero step is at +125 h or sooner at 85 % of
the German stations and 39 % of the others. For `RR3c` the shares are 65 % and 36 %, and the median last non-zero step
is +132 h.

The 12 and 24 h totals (`RRhc`, `RRdc`) and the probabilities (`R101` to `R150`, `R602`, `Rd02`) still carry rain; the
6 h total (`RR6c`) falls to zero early at some stations (at `10147` its last non-zero step is +117 h in the run of 03 UTC
of the 17th, and in the run of 09 UTC of the 16th its 6 h sums are 0.0 on 4 of 6 late days where `RRdc` is 0.5 to
1.3 mm).

</details>

<details>
<summary>The evidence</summary>

DWD describes `RR1c` as "consistent with significant weather". That the hourly amounts are quantised to 0.1 mm, or
set to zero where the hourly weather is dry, would explain the zeros, but DWD documents neither. The evidence, measured
on 2026-11-17:

- The last step with a non-zero value, hours after the issue, run of 03 UTC, MOSMIX-L:

  | station | `RR1c` | `RR3c` | `RR6c` | `RRhc` | `RRdc` | `R101` |
  |---|---|---|---|---|---|---|
  | `10382` Berlin-Tegel | +111 | +123 | +231 | +243 | +243 | +247 |
  | `10147` Hamburg | +110 | +111 | +117 | +243 | +243 | +247 |
  | `P0489` | +110 | +228 | +243 | +243 | +243 | +247 |
  | `10961` Zugspitze | +241 | +246 | +243 | +243 | +243 | +247 |

- 24 h sums (06 to 06 UTC) of the hourly and the 6 and 12 h amounts against `RRdc`, mean of 12 station-runs: on the days
  1 to 4 `RRdc` is 8.4 to 11.0 mm and the sum of `RR1c` 98 to 103 % of it (`RR6c` and `RRhc` 100 %); on day 6 `RRdc` is
  2.38 mm and the sums are 1.68 (`RR1c`), 2.20 (`RR6c`) and 2.37 (`RRhc`); on day 8, 2.23 against 1.40, 1.92 and 2.23;
  on day 10, 3.38 against 2.42, 2.82 and 3.38.
- At `10382` (run of 09 UTC of the 16th) the days 6 to 10 have `RRdc` of 1.5, 0.9, 0.5, 1.2 and 1.3 mm, and the sum of
  `RR1c` is 0.0 mm on every one of them. Of 90 day windows with `RRdc` of at least 1 mm, 23 have a sum of `RR1c` below
  0.1 mm.
- The hourly `ww` codes of those days are 2 or 3, no precipitation.
- The mountain station `10961` is the exception: its `RR1c` carries rain to +241 h.
- MOSMIX-S has `RR1c` and `RR3c` only (no `RR6c`, `RRhc` or `RRdc`): its median last non-zero `RR1c` is +105 h over
  the stations, and it has `R602`, `Rd02` and the `Rh*` probabilities for the late days.

</details>

## MOSMIX-S: `RR1c` stops early at about a quarter of the stations

A missing hour is a null with `raw:-` in `quality_flags`, which is no rain: count the hours given before summing a day.
In the run of 03 UTC of 2026-11-17:

- `RR1c` runs to +240 h at 4,009 of the 5,310 MOSMIX-S stations that carry it.
- The other 1,301 (25 %) lack hours: every one of them the last 3 h (+238 to +240 h), about 1,260 +22 to +24 h as well,
  and 489 the last 9 h (+232 to +240 h) of the run.
- Some lack a block of every day, 97 of them the hours +4 to +9 of each day.
- `RRS1c` has the same gaps as `RR1c`; `RR3c` and `RRS3c` are complete at 3,835 stations and have them at the others.

## `DRR1`, the duration of precipitation

`DRR1` (MOSMIX-L only, in seconds) is 0 for most rainy hours at `10382`, and at the Zugspitze (`10961`) it is not given
at all.

- At `10382`, in the run of 03 UTC all of its 247 hourly values are 0 while `RR1c` is above zero in 75 of them (in the
  run of 09 UTC of the 16th 10 values are above zero). At `10147` and `P0489` 239 and 241 of the 247 values are above
  zero.
- At `10961` the file has a `-` at every step. With `min_coverage=0.95` a station whose requested parameter is given at
  no step counts as having no values and is skipped, so asking for {term}`precipitation_duration` with
  `min_coverage=0.95` drops `10961`; the default returns its nulls.

## `min_coverage` and the rhythm of a station

`min_coverage` measures a station against its own rhythm, not against every hour and not against what other stations of
the file give (GH-5023).

- The steps are those at which some station of the file has a value (GH-4093).
- A step the station has a value at always counts.
- A step without one is a hole only if it is at one of the station's hours of the day: one at which the station has a
  value at least half as often as at the hour it has the most values at.
- So `TX` at 18 UTC alone is complete with one value a day, though other stations give it at 06 and 18 UTC, and one value
  missing is a hole.
- An element the station never gives is not covered at all, and with `min_coverage_by="min"` (the default) the station is
  skipped: of the 5,648 MOSMIX-S stations of the run of 2026-12-23 09 UTC, 2,727 give every element, and 2,724 are kept
  for the whole dataset.

<details>
<summary>MOSMIX-SNOW</summary>

MOSMIX-SNOW is read differently, as its 48 hours say nothing of a day's rhythm. `TTT`, `Td`, `DD`, `FF`, `FX1` and
`RR1c` it gives every hour, so there every step without a value is a hole. Its snow elements (`Sa*`, `Sah*`, `Sad*`,
`SnCv`) go at a station between every third hour and every hour within a run, so of them a step without a value is a
hole only at an hour divisible by three.

</details>

<details>
<summary>What cannot be told from the values alone</summary>

Read from the values alone, some things cannot be told apart:

- A step that is missing on more than half of the days at its hour is none of the station's. Some stations lack `RR1c`
  from +4 to +9 h of every day and are complete without it; in a window inside those hours `RR1c` has no say, and a
  request for more elements is judged by the others. An element given hourly at first and 3-hourly after is measured
  by the three-hourly hours, so a value missing from the hourly days between them is not seen.
- An element that ends before the run does at every station of the file cannot be told from one that is given so: its
  last step is whichever the file last gives. One that ends early at one station only has the rest as holes.
- A value missing from an hourly stretch of a snow element of MOSMIX-SNOW, at an hour not divisible by three, is not
  seen.

</details>

<details>
<summary>The single-station file of MOSMIX-L</summary>

The file of a single station of MOSMIX-L has no other station to say at which steps the element is given: it is
measured, at each hour of the day, from the first to the last value it has at that hour. So a value missing between two
others at its hour counts, and one before the first or after the last does not, which also keeps an hour that is light
at the start of the run and dark at its end (`RRad1`) from counting as holes. How often an hour is given is taken over
those steps too, not over the whole run.

The two `station_group` settings can so answer differently: an element that ends early at a station counts against it in
the file of all stations only, and at an hour the station gives now and then, a step missing between two values can
count against it in its single file only.

</details>
