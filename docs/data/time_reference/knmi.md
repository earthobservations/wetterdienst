# KNMI timestamps

KNMI timestamps in UTC. A 10-minute or hourly value is timestamped at the end of its period; a day, month or year at its start.

- KNMI's own NetCDF time is the end of the day, month or year; wetterdienst labels it with the start.
- Wind `dd` and `ff` at some stations are partly centred on the timestamp.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes (most parameters) | end of the preceding 10 minutes; ta, td, rh, p0, pp and tg average its last minute |
| 10\_minutes (dd, ff) | differs by station: partly 'middle' at listed stations |
| hourly | end of the preceding hour; T/TD/U/P 'past 1 minute' values at that end |
| daily | start: the UTC day 00 to 24, labelled with its date |
| monthly | start: the calendar month, labelled with its first day |
| annual | start: the calendar year, labelled with 1 January |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **observation/10\_minutes**: Library: the file name is the timestamp (`_stamp`): the file `KMDS__OPER_P___10M_OBS_L2_202610140900.nc` has the time coordinate 09:00 (long_name 'Time (in UTC) indicating the end of the 10-minute measurement interval') and `ta` 14.7 degC at De Bilt, the temperature NOAA GHCNh De Bilt reads at 09:00 UTC (the files named 08:50 and 09:10 hold 14.6 and 15.2).

  Read from real files with a key, 2026-10-18; the timestamp is computed from the name, the time coordinate is not read. The dataset page's example table (a file named 2350 with the timestamp 00:00) does not hold for these files. Bounds converted to UTC (src/wetterdienst/model/request.py).

  Source time zone: UTC. Verified: yes.

  In full: differs (end (of the preceding 10 minutes, and ta, td, rh, p0, pp and tg are the 'past minute mean' at that end): ta, td, rh, p0, pp, tg, tb, fx, qg, ss, n, vv, rg, dr; differ by station: dd, ff partly 'middle' at listed stations; the library timestamps the end (the file name))

  Source: "Timestamps in the file and filename are stored in UTC. ... The timestamp in the files indicates the end of the measuring interval preceding that timestamp. The filenames use an abbreviated timestamp indicating the total interval." Example table: '10-minute \| 2025-01-02T23:50:00Z 2025-01-03T00:00:00Z \| KMDS\_\_OPER\_P\_\_\_10M\_OBS\_L2\_202501022350.nc \| 2025-01-03T00:00:00Z' (https://dataplatform.knmi.nl/dataset/docs/10-minute-in-situ-meteorological-observations-1-0; same table on the hourly/daily docs pages); ta: 'Past minute mean air temperature at 1.50 meters'.

  Rows: most parameters; dd, ff.

  Parameters, most parameters: ta, td, rh, p0, pp, tg, tb, fx, qg, ss, n, vv, rg, dr.

#### hourly

- **observation/hourly**: Library: the file is named for the START of the hour and its values are timestamped with the END, name + 1 h (`_stamp`, GH-2824; before it the values were timestamped one hour early, T, TD, U, P at the start of the hour before their instant).

  Read from real files with a key, 2026-10-18: `hourly-observations-validated-20261014-08.nc` has the time coordinate 09:00 ('Time (in UTC) indicating the end of the hourly measurement interval') and `T` 14.7 degC at De Bilt, the value of the 10-minute file named 09:00 and of NOAA GHCNh at 09:00; over the five hours 08 to 12 the mean absolute difference to GHCNh is 0.0 K at the time coordinate and 1.2 K at the name. Key-less export (daggegevens.knmi.nl, De Bilt, June 2024, 718 hours) against GHCNh, hour-ending slot HH read as HH:00: T 0.04 K, TD 0.03 K, P 0.0 hPa, against 0.77 K, 0.58 K, 0.32 hPa one hour off.

  Source time zone: UTC. Verified: yes.

  Source: "Timestamps in the file and filename are stored in UTC. ... The timestamp in the files indicates the end of the measuring interval preceding that timestamp. The filenames use an abbreviated timestamp indicating the total interval." Example table: 'Hourly \| 2025-01-02T23:00:00Z 2025-01-03T00:00:00Z \| hourly-observations-20250102-23.nc \| 2025-01-03T00:00:00Z' (https://dataplatform.knmi.nl/dataset/docs/hourly-in-situ-meteorological-observations-validated-1-0; same table on the hourly/daily docs pages); 'T Past 1 minute air temperature at 1.50 meters'. Legacy key-less service: 'HH : tijd (HH=uur; UT.12 UT=13 MET; 14 MEZT. Uurvak 05 loopt van 04.00 UT tot 5.00 UT' (Dutch: hour slot 05 runs from 04.00 UT to 5.00 UT) (https://www.daggegevens.knmi.nl/klimatologie/uurgegevens).

  FH, FX, RH, DR, SQ and Q are hourly aggregates. The library timestamps the end (file name + 1 h).

#### daily

- **observation/daily**: Library: parser.py timestamps the requested date (filename date = start of the UTC day) at 00:00 UTC, ignoring the end-of-day time coordinate; start floored to the day for single-resolution requests (api.py).

  Source time zone: UTC. Verified: yes.

  Source: "Timestamps in the file and filename are stored in UTC. ... The timestamp in the files indicates the end of the measuring interval preceding that timestamp. The filenames use an abbreviated timestamp indicating the total interval." Example table: 'Daily \| 2025-01-02T00:00:00Z 2025-01-03T00:00:00Z \| daily-observations-20250102.nc \| 2025-01-03T00:00:00Z' (https://dataplatform.knmi.nl/dataset/docs/daily-in-situ-meteorological-observations-validated-1-0; same table on the hourly/daily docs pages); "Daily mean pressure is calculated as a mean of the 24 pressure values of that day (midnight to midnight UTC)."

  Read from a real file with a key, 2026-10-18: `daily-observations-validated-20261014.nc` has the time coordinate 2026-10-15 00:00 ('the end of the daily measurement interval') and De Bilt `TG` 11.5, `TN` 6.1, `TX` 17.8, `RH` 0.0, the values of 20261014 in the legacy export.

  In full: start (UTC day 00-24 labelled with its date; KNMI's NetCDF time is the end).

#### monthly

- **observation/monthly**: Library: api.py `_stamp` timestamps the first day of the month of the file name at 00:00 UTC (`monthly-observations-validated-YYYYMM.nc`), ignoring the end-of-month time coordinate; start floored to the month for single-resolution requests.

  Source time zone: UTC. Verified: yes.

  Source: the time coordinate of the files has the long_name 'Time (in UTC) indicating the end of the monthly measurement interval' (read from the real files with a key, 2026-11-11: `monthly-observations-validated-202609.nc` has the time 2026-10-01 00:00 and `monthly-observations-validated-190101.nc` 1901-02-01, `annual-observations-validated-2024.nc` 2025-01-01 and `annual-observations-validated-1901.nc` 1902-01-01; the values are those of the period of the name: September 2026 at De Bilt has a mean of 16.7 degC against 12.1 degC for October, and the January 1901 file a minimum of -12.2 degC). The dataset page says only that the dataset 'contains meteorological observations since 1901-01-01 at a monthly interval' and, for the monthly one, that 'daily observations have been aggregated to monthly intervals' (https://dataplatform.knmi.nl/dataset/monthly-in-situ-meteorological-observations-validated-1-0).

  In full: start (calendar month labelled with its first day; KNMI's NetCDF time is the end).

#### annual

- **observation/annual**: Library: api.py `_stamp` timestamps 1 January of the year of the file name at 00:00 UTC (`annual-observations-validated-YYYY.nc`), ignoring the end-of-year time coordinate; start floored to the year for single-resolution requests.

  Source time zone: UTC. Verified: yes.

  Source: the time coordinate of the files has the long_name 'Time (in UTC) indicating the end of the annual measurement interval' (read from the real files with a key, 2026-11-11: `annual-observations-validated-2024.nc` has the time 2025-01-01 00:00 and `annual-observations-validated-1901.nc` 1902-01-01; the values are those of the year of the name: the 1901 file has a minimum of -13.1 degC at De Bilt and the 2024 file a precipitation of 1064.3 mm). The dataset page says only that the dataset 'contains meteorological observations since 1901-01-01 at an annual interval' and that 'monthly observations have been aggregated to annual intervals', and states no timestamp position (https://dataplatform.knmi.nl/dataset/annual-in-situ-meteorological-observations-validated-1-0).

  In full: start (calendar year labelled with 1 January; KNMI's NetCDF time is the end).

</details>
