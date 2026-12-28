# NRCS timestamps

NRCS keeps its snow sites (SNOTEL) on standard time all year: UTC-8, in Alaska UTC-9. A daily value is timestamped with its date.

- A daily value covers 00:00 to 24:00 of the station's standard time, and its readings are those at 00:00 of the date.
- `PREC` is a total since 1 October up to the reading, `PRCP` the increment of one day.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## snotel

| data | reference time |
| --- | --- |
| daily: snowpack, temperature\_air, temperature\_soil | start of the day, 00 to 24 station standard time; read at 00:00 |
| daily: precipitation (PRCP) | start: the increment of the day, 00 to 24 |
| daily: precipitation (PREC) | end: the total since 1 October up to 00:00 of the date |
| hourly: snowpack, temperature\_air, temperature\_soil | instant |
| hourly: precipitation | end: PREC, the total since 1 October up to that hour's reading |

<details>
<summary>Evidence</summary>

#### daily: snowpack, temperature\_air, temperature\_soil

- **snotel/daily (snowpack, temperature\_air, temperature\_soil)**: Library: the `date` of the answer (`2026-12-12`) is timestamped at 00:00 UTC of that date and not shifted, so a day is the station's own day whatever its offset (src/wetterdienst/provider/nrcs/snotel/parser.py); the API is asked for `periodRef=START` (src/wetterdienst/provider/nrcs/snotel/api.py), so that the value of a date for a reading is the reading at 00:00 of the date, which its default `END` would date with the day before.

  Checked against the hourly values of Red Mountain Pass (713) of 2026-12-13 to 2026-12-16: the daily snow depth (40, 40, 40, 41 in), the accumulation (17.7, 17.7, 17.8, 18.0 in) and the observed temperature (-6.0, 8.2, 9.3, 10.9 °F) equal the hourly values at 00:00 of those dates, and the report generator's "Start of Day Values" of 2026-12-10 to 2026-12-14 (snow water equivalent 10.5, 10.5, 10.6, 10.6, 10.6 in, observed temperature 14.7, 13.6, 14.7, -6.0, 8.2 °F) equal the API with `periodRef=START`.

  Source time zone: UTC-8, Alaska UTC-9 (fixed offset of the station, no daylight saving time). Verified: yes.

  Source: "periodRef Indicates whether data shall be returned with a timestamp at the START of the period for which it was recorded or the END" and "dataTimeZone The timezone offset from GMT of the data for the station" (-8.0 for 846 stations, -9.0 for the 88 of Alaska, 2026-12-17) (https://wcc.sc.egov.usda.gov/awdbRestApi/v3/api-docs); "Report Instantaneous Data As: Start of Day", "Instantaneous - Start of Day" for the snow water equivalent, the snow depth, the accumulation and the observed air and soil temperature, and "Day" for the maximum, the minimum, the average and the increment (the comment lines of https://wcc.sc.egov.usda.gov/reportGenerator/view_csv/customSingleStationReport/daily/start_of_period/713:CO:SNTL%7Cid=%22%22%7Cname/2026-12-10,2026-12-14/WTEQ::value, read 2026-12-17).

  In full: start (the day from 00:00 to 24:00 of the station's standard time, timestamped with its date; the readings are the reading at 00:00 of that date).

#### daily: precipitation

- **snotel/daily (precipitation)**: Library: as the other daily datasets (the `date` is timestamped at 00:00 UTC and not shifted, `periodRef=START`, src/wetterdienst/provider/nrcs/snotel/api.py). `PRCP` is the precipitation of the day, which equals the difference of the accumulations of two consecutive days (713, 2026-09-28 to 2026-10-06, but for 1 October, when the total is reset to 0), so the day is that of its date (start); `PREC` is the total since 1 October at the reading of 00:00 of the date, so it ends at the timestamp (end).

  Source time zone: UTC-8, Alaska UTC-9 (fixed offset of the station, no daylight saving time). Verified: yes.

  Source: "Precipitation Increment ... Day" and "Precipitation Accumulation ... Instantaneous - Start of Day" (the comment lines of https://wcc.sc.egov.usda.gov/reportGenerator/view_csv/customSingleStationReport/daily/start_of_period/713:CO:SNTL%7Cid=%22%22%7Cname/2026-12-10,2026-12-14/PREC::value,PRCP::value, read 2026-12-17).

  Rows: PRCP; PREC.

  In full: differs (start: PRCP, the increment of the day from 00:00 to 24:00; end: PREC, the total since 1 October up to the reading at 00:00 of the date).

#### hourly: snowpack, temperature\_air, temperature\_soil

- **snotel/hourly (snowpack, temperature\_air, temperature\_soil)**: Library: the `date` of the answer (`2026-12-17 10:00`) is the station's standard time; the offset of the station (`dataTimeZone` of the station list) is taken off, so 10:00 at Red Mountain Pass is 18:00 UTC and at an Alaskan station 19:00 UTC (src/wetterdienst/provider/nrcs/snotel/parser.py), and the window is asked for in the station's time (src/wetterdienst/provider/nrcs/snotel/api.py).

  Checked on 2026-12-17: at 19:17 UTC the last hour of Red Mountain Pass was 10:00, and the report generator's hourly values of 00:00 to 03:00 (observed temperature 7.5, 10.9, 7.5, 7.5 °F) are the API's. `periodRef` makes no difference to the hourly values.

  Source time zone: UTC-8, Alaska UTC-9 (fixed offset of the station, no daylight saving time). Verified: yes.

  Source: "Function Duration: Instantaneous" for the snow water equivalent, the observed air temperature and the accumulation of the hourly report (https://wcc.sc.egov.usda.gov/reportGenerator/view_csv/customSingleStationReport/hourly/713:CO:SNTL%7Cid=%22%22%7Cname/-2,0/WTEQ::value, read 2026-12-17), and the chart of the report generator, "the offset for the Pacific Standard Time timezone ... shift to PST" (https://wcc.sc.egov.usda.gov/reportGenerator/).

#### hourly: precipitation

- **snotel/hourly (precipitation)**: Library: as the other hourly datasets (the hour of the station's standard time converted to UTC, src/wetterdienst/provider/nrcs/snotel/parser.py). `PREC` is the total since 1 October up to the reading of the hour, "Water year accumulated precipitation" (element PREC of the hourly report), so it ends at the timestamp.

  Source time zone: UTC-8, Alaska UTC-9 (fixed offset of the station, no daylight saving time). Verified: yes.

  Source: "Precipitation Accumulation ... Instantaneous ... Water year accumulated precipitation" (https://wcc.sc.egov.usda.gov/reportGenerator/view_csv/customSingleStationReport/hourly/713:CO:SNTL%7Cid=%22%22%7Cname/-2,0/PREC::value, read 2026-12-17).

  In full: end (PREC, the total since 1 October up to the reading of the hour).

</details>
