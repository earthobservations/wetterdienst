# DMI timestamps

DMI's hourly timestamps are UTC and mostly mark the start of the hour. Its daily, monthly and annual values are local Danish days, months and years, dated at 00:00 UTC.

- 12 and 24 hour values, the wind direction at minute 0 and the cloud cover are timestamped at the end of their window or at the reading.
- In Greenland a few hourly elements may lie up to one hour from their timestamp.
- Daily values of Greenland and the Faroe Islands run from 06:00 UTC of the date to 06:00 UTC of the next day; precipitation measured by hand at a few Greenland stations from 12:00 to 12:00 UTC.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| hourly (values from the timestamp on) | start |
| hourly (12 and 24 hour values, 10-minute wind direction) | end |
| hourly (mean\_cloud\_cover) | instant |
| hourly (pressure, temperature, humidity, wind direction, 3 s gust) | differs by station: pressure is the reading in Greenland and the Faroe Islands, the next hour's mean in Denmark; others may be an hour off in Greenland |
| daily (most parameters) | start of the local day, labelled with its date at 00:00 UTC |
| daily (max\_precip\_30m) | end: the window from 23:31 local time of D-1 to 24:00 of D, labelled D |
| daily (Greenland stations) | start: 06:00 UTC of D to 06:00 UTC of D+1, labelled D |
| monthly | start of the local calendar month, labelled with day 1 at 00:00 UTC |
| annual | start of the local calendar year, labelled 1 January at 00:00 UTC |

<details>
<summary>Evidence</summary>

#### hourly

- **observation/hourly**: Library: api.py parses 'from' with its offset and converts to UTC, and timestamps `max_temp_12h`, `min_temperature_12h`, `acc_precip_past12h`, `acc_precip_past24h`, `mean_wind_dir_min0`, `mean_cloud_cover` and, for a station of Greenland or the Faroe Islands by the country of the station list, `mean_pressure` by 'to' instead, so the 12 and 24 hour values are timestamped at the end of their window (the report time), the wind direction at minute 0 at the minute it is the 10-minute mean up to, and the cloud cover at minute 0 at the minute it is read (metObs `cloud_cover`: the record of from 11:00 and to 12:00 at 04250 on 2024-06-03 holds 10, the reading of 12:00, where 11:00 reads 60; over 18 Greenland stations 10,287 of the 10,559 hours in which the readings at from and to differ hold the reading at to, 135 the one at from; the pressure, "pressure_at_sea at minute 0" in Greenland and the Faroe Islands and "average of the 6 underlying values within the hour" in Denmark, is the reading at to in 13,862 of 13,862 hours at 39 stations of the two, the Danish value a mean of the hour timestamped by from). In Greenland `mean_temp`, `mean_relative_hum`, `mean_wind_dir` and `max_wind_speed_3sec` are, by DMI, the value of the past hour or alternatively the one at minute 0 (the gust: `wind_gust_always_past1h`, the highest of the hour, or `wind_max`): the value of the past hour (timestamped by from, its start) at some stations and hours, the reading at minute 0 (the minute of to) at others, with nothing in the record that tells which, so a value may lie up to one hour from its timestamp (04221: of 386 hours 261 equal the mean and 155 the reading); every hourly request is widened by 1 h at the start, so that the values whose `to` is the requested start are fetched (api.py).

  Source time zone: UTC. Verified: yes.

  In full: differs (start (from = start of the hour): max\_temp\_w\_date, min\_temp, acc\_precip, mean\_wind\_speed, max\_wind\_speed\_10min, bright\_sunshine, mean\_radiation, temp\_soil\_10, temp\_grass, leaf\_moisture, vapour\_pressure\_deficit\_mean; end (to = the end of the window of the 12 and 24 hour values, and the minute the 10-minute mean at minute 0 is up to): max\_temp\_12h, min\_temperature\_12h, acc\_precip\_past12h, acc\_precip\_past24h, mean\_wind\_dir\_min0; instant (to = the minute of the reading at minute 0): mean\_cloud\_cover; differ by station (mean\_pressure is the reading at minute 0 timestamped by to in Greenland and the Faroe Islands, a mean of the hour timestamped by from in Denmark, and in Greenland the value of the hour (timestamped by from) or a reading at minute 0 (the minute of to), by station and hour, so up to one hour from its timestamp): mean\_pressure, mean\_temp, mean\_relative\_hum, mean\_wind\_dir, max\_wind\_speed\_3sec)

  Source: "Hourly station values are always in UTC. This avoids any confusion that might arise if summer- and winter time was used." (https://www.dmi.dk/friedata/dokumentation/climate-data); "properties.from ... formatted string with the start time of the time spanned by the station value"; "properties.to ... formatted string with the end time of the time spanned by the station value" (https://www.dmi.dk/friedata/dokumentation/apis/climate-data-api-1).

  Observed: from 2025-03-30T01:00:00+00:00, to 2025-03-30T02:00:00+00:00 (station 06180).

  Rows: values from the timestamp on; 12 and 24 hour values, 10-minute wind direction; mean\_cloud\_cover; pressure, temperature, humidity, wind direction, 3 s gust.

  Parameters, values from the timestamp on: max\_temp\_w\_date, min\_temp, acc\_precip, mean\_wind\_speed, max\_wind\_speed\_10min, bright\_sunshine, mean\_radiation, temp\_soil\_10, temp\_grass, leaf\_moisture, vapour\_pressure\_deficit\_mean.

  Parameters, 12 and 24 hour values, 10-minute wind direction: max\_temp\_12h, min\_temperature\_12h, acc\_precip\_past12h, acc\_precip\_past24h, mean\_wind\_dir\_min0.

  Parameters, pressure, temperature, humidity, wind direction, 3 s gust: mean\_pressure, mean\_temp, mean\_relative\_hum, mean\_wind\_dir, max\_wind\_speed\_3sec.

#### daily, most parameters

- **observation/daily**: Library: api.py takes the civil date from the first 10 characters of 'to' (the end of the day) minus one day and timestamps 00:00 UTC of that date; query widened by +-1 day (api.py) and trimmed by the framework on the nominal timestamp.

  Source time zone: Europe/Copenhagen local time (CET/CEST) for Danish stations. Verified: yes.

  Source: "Local day from/to midnight in local time with changes to summer and winter time" (https://www.dmi.dk/friedata/dokumentation/climate-data); "properties.from ... formatted string with the start time of the time spanned by the station value"; "properties.to ... formatted string with the end time of the time spanned by the station value" (https://www.dmi.dk/friedata/dokumentation/apis/climate-data-api-1).

  Observed: from 2025-03-30T00:00:00.001000+01:00, to 2025-03-31T00:00:00+02:00 (06180, mean\_temp).

  Parameters, most parameters: mean\_temp, max\_temp\_w\_date, min\_temp, mean\_relative\_hum, mean\_pressure, acc\_precip, mean\_wind\_speed, max\_wind\_speed\_10min, max\_wind\_speed\_3sec, mean\_wind\_dir, max\_pressure, min\_pressure, max\_relative\_hum, min\_relative\_hum, bright\_sunshine, mean\_cloud\_cover, mean\_radiation, mean\_vapour\_pressure, temp\_soil\_10, temp\_grass, temp\_soil\_30, leaf\_moisture, vapour\_pressure\_deficit\_mean, no\_clear\_days, no\_cloudy\_days, acc\_heating\_degree\_days\_17.

  In full: start (local civil day, labelled with its date at 00:00 UTC: mean\_temp, max\_temp\_w\_date, min\_temp, mean\_relative\_hum, mean\_pressure, acc\_precip, mean\_wind\_speed, max\_wind\_speed\_10min, max\_wind\_speed\_3sec, mean\_wind\_dir, max\_pressure, min\_pressure, max\_relative\_hum, min\_relative\_hum, bright\_sunshine, mean\_cloud\_cover, mean\_radiation, mean\_vapour\_pressure, temp\_soil\_10, temp\_grass, temp\_soil\_30, leaf\_moisture, vapour\_pressure\_deficit\_mean, no\_clear\_days, no\_cloudy\_days, acc\_heating\_degree\_days\_17).

#### daily, max\_precip\_30m

- **observation/daily**: Library: api.py takes the date from 'to' (the end of the day, minus one day), not from 'from' = 'D-1T23:31:00+01:00', so day D's value is timestamped D 00:00 UTC.

  Source time zone: Europe/Copenhagen local time (CET/CEST). Verified: yes.

  Source: "The exeption to the rule only used by the parameter of maximum precipation in 30 minute intervals. This is defined as the local day, but also includes the 30 minutes before midnight, so the maximum precipation at midnight is included." and max\_precip\_30m "is found by inspecting the period from 23:31 local time to the previous day to 24.00 local time of the respective day" (https://www.dmi.dk/friedata/dokumentation/climate-data).

  Observed: from 2025-03-29T23:31:00+01:00, to 2025-03-31T00:00:00+02:00, value 3.8.

  In full: end (precipitation\_amount\_max = max\_precip\_30m: window 23:31 local D-1 to 24:00 local D, ends on day D and is labelled D).

#### daily, Greenland stations

- **observation/daily**: Library: api.py takes the date of 'to' (D+1) minus one day and timestamps D 00:00 UTC, 6 h before the window starts.

  Source time zone: UTC (Greenland/Faroe 'old meteorological day'). Verified: yes.

  Source: "Old meteorological day a day which covers the hours from 6:00 am to 6:00 am next day in UTC"; "Time resolutions also differ between stations values for Denmark and Greenland/Faroe Islands" (https://www.dmi.dk/friedata/dokumentation/climate-data).

  Observed for Nuuk 04250: every daily parameter from 2025-03-30T06:00:00+00:00 to 2025-03-31T06:00:00+00:00.

  In full: start (Greenland station values: 06:00 UTC D to 06:00 UTC D+1, labelled D).

#### monthly

- **observation/monthly**: Library: api.py timestamps 00:00 UTC on day 1 of the year-month in 'from'.

  Source time zone: Europe/Copenhagen local time (CET/CEST) for Danish stations. Verified: yes.

  Source: "Monthly station values are derived from daily station values. They begin when the first day of the month begins, and end when the last day of the month ends." "The monthly station value for the parameter mean\_temp in March 2018 for a Danish station would represent the time range: 1/3/2018 00:01 CET - 31/3/2018 24:00 CEST." (https://www.dmi.dk/friedata/dokumentation/climate-data)

#### annual

- **observation/annual**: Library: api.py timestamps 00:00 UTC on 1 January of the year in 'from'.

  Source time zone: Europe/Copenhagen local time (CET) for Danish stations. Verified: yes.

  Source: "Yearly station values are derived from daily station values. They begin when the first day in the year begins (January 1st), and end when the last day in the year ends (December 31st)." "...for a Danish station would represent the time range: 1/1/2018 00:01 CET - 31/12/2018 24:00 CET." (https://www.dmi.dk/friedata/dokumentation/climate-data)

</details>
