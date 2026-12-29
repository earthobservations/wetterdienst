# MET Norway timestamps

MET Norway timestamps in UTC. For daily and monthly precipitation and mean temperature, and for the daily maximum and minimum temperature, wetterdienst returns one of several series; the other values keep every series Frost returns.

- Daily precipitation is dated with the day it ends: 06 UTC the day before to 06 UTC.
- Daily maximum and minimum temperature cover the 24 hours ending 18 UTC; the mean temperature the calendar day.
- Most hourly values are readings; the wind is the mean of the last 10 minutes. For hourly precipitation and radiation the position is not stated.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## frost

| data | reference time |
| --- | --- |
| 10\_minutes | not stated by MET Norway: whether its 'observation time' ends the 10 minutes |
| hourly (readings) | instant |
| hourly (wind\_speed, wind\_from\_direction) | end: the mean of the last 10 minutes before the timestamp |
| hourly (radiation\_global\_intensity\_mean, precipitation\_amount) | not stated by MET Norway: an hourly mean and sum, without start or end |
| 6\_hours | not stated by MET Norway: a 6-hour precipitation sum, without start or end |
| daily (precipitation\_amount) | end: 06 UTC of the previous date to 06 UTC of the date |
| daily (temperature\_air\_max\_2m, temperature\_air\_min\_2m) | end: the 24 hours to 18 UTC of the date |
| daily (temperature\_air\_mean\_2m) | start of the calendar day |
| daily (snow\_depth) | instant: the reading, timestamped 00:00 of its date |
| daily (other series) | differs by series: start where `timeOffset` is PT0H, else end |
| monthly (precipitation\_amount) | differs from start and end: 06 UTC on month ends, dated day 1 of the month |
| monthly (temperature\_air\_mean\_2m) | start of the calendar month |
| monthly (other series) | differs by series: a `timeOffset` of 0 is the start of the month |
| annual | start of the calendar year; offsets work as for monthly |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **frost/10\_minutes**: Library: api.py parse referenceTime ('...Z') as UTC unchanged; timeOffset is neither requested (no timeoffsets=default) nor read.

  Source time zone: UTC. Verified: partly.

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "Case 1: Observations with timeResolution shorter than 1 day ... The referenceTime is then equal to the observation time, and no timeOffset should be added to referenceTime to get the original observation time." (https://frost.met.no/concepts2.html). Data not fetched: no WD\_AUTH\_\_METNO\_FROST credentials in this sandbox.

  In full: not stated (referenceTime = 'observation time'; whether that is the end of the PT10M max/min/sum is not stated).

#### hourly

- **frost/hourly**: Library: api.py parse referenceTime ('...Z') as UTC unchanged; timeOffset is neither requested (no timeoffsets=default) nor read.

  Source time zone: UTC. Verified: partly.

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "Case 1: Observations with timeResolution shorter than 1 day ... The referenceTime is then equal to the observation time, and no timeOffset should be added to referenceTime to get the original observation time." (https://frost.met.no/concepts2.html). Wind: hourly wind\_speed and wind\_from\_direction are named wind\_speed\_mean\_last\_10min and wind\_direction\_mean\_last\_10min and are Frost's mean over the 10 minutes before the observation time, so the timestamp is the end of their window, not an instant (Frost's element descriptions, as in docs/data/provider/metno/frost/hourly.md: "Mean wind speed is registered as a mean value of the wind speed over the last ten minutes before the observation time."; "Mean wind direction over the last ten minutes before the observation time."). Data not fetched: no credentials.

  Rows: readings; wind\_speed, wind\_from\_direction; radiation\_global\_intensity\_mean, precipitation\_amount.

  Parameters, readings: air\_temperature, dew\_point\_temperature, relative\_humidity, air\_pressure\_at\_sea\_level, surface\_air\_pressure, cloud\_area\_fraction, surface\_snow\_thickness.

  In full: differs (instant: air\_temperature, dew\_point\_temperature, relative\_humidity, air\_pressure\_at\_sea\_level, surface\_air\_pressure, cloud\_area\_fraction, surface\_snow\_thickness; end (the mean of the last 10 minutes before the timestamp): wind\_speed, wind\_from\_direction; not stated: radiation\_global\_intensity\_mean (mean PT1H) and precipitation\_amount (sum PT1H) timestamped at 'observation time', start/end unstated).

#### 6\_hours

- **frost/6\_hours**: Library: api.py parse referenceTime ('...Z') as UTC unchanged; timeOffset is neither requested (no timeoffsets=default) nor read.

  Source time zone: UTC. Verified: partly.

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "Case 1: Observations with timeResolution shorter than 1 day ... The referenceTime is then equal to the observation time, and no timeOffset should be added to referenceTime to get the original observation time." (https://frost.met.no/concepts2.html). Data not fetched: no credentials.

#### daily

- **frost/daily**: Library: api.py parse referenceTime ('...Z') as UTC, a daily timestamp then truncated to the day (see below); timeOffset is not requested (no `timeoffsets`): Frost answers every series of an element that has several by offset, and the rows of sum(precipitation\_amount P1D) with another offset than PT6H are left out, so that the date carries the 06-06 UTC sum and not the 18-18 UTC one it carried before (GH-3832; evidence in docs/data/provider/metno/frost/index.md). The rows of max/min(air\_temperature P1D) with another offset than PT18H are left out, so that a station without PT18H returns no extremes (GH-3843: they had PT0H and PT18H at about 575 stations each and came back as the one that sorts first, PT0H, where a station had both, the calendar day, and PT18H where it was the only one, so the window changed with the station and along the series; the PT18H window was checked against Frost on 2026-11-07: the max/min of the hourly max/min(air\_temperature PT1H) timestamped D-1 19:00 to D 18:00 UTC equals it on 16 of 16 days at two stations, and the timestamps D 00:00 to 23:00 equal the PT0H series, so the two windows are 5 hours apart in the hourly timestamps). The rows of mean(air\_temperature P1D) with another offset than PT0H are left out, so that the mean is the calendar day (the hourly readings timestamped 00:00 to 23:00) alone: it has PT0H and PT6H at 1,063 stations of Frost's listing (609 of the station list) and came back as PT0H, which sorts first, except on the days that only PT6H has (at least 3,694 days at 11 stations of the station list), the window changing along the series (GH-3855; Frost: "For cases not listed above, PT0H is always the preferred offset when multiple offsets are returned", https://frost.met.no/dataclarifications.html). The other elements keep every row. A daily value whose window has not closed at the time of the request is left out and told (GH-3856, `window-not-closed`): the window of the date D closes at D 00:00 + the offset (PT18H the extremes 18:00, PT6H the precipitation sum 06:00) and for PT0H, the calendar day, at 00:00 of D+1; it applies to every daily element but the snow depth (an instant, no window), is read from the timestamp cut to the day, the row's timeOffset (or the one its element names, or PT0H) and the UTC time the answer was fetched, and a window that closes at that time is closed (measured on 2026-11-07: PT18H max/min of the date served at 456 and 461 stations five minutes before 18:00 UTC, 15 % of the minima lower by 18:15; docs/data/provider/metno/frost/index.md). Frost stores the instantaneous snow depth (surface\_snow\_thickness) with the time of its reading as its referenceTime; api.py truncates a daily timestamp to the day, so it is timestamped 00:00 UTC of the date of its reading like the other daily parameters (GH-2729). The reading of the observation time on a date belongs to that date. A request to Frost for daily values ends at 00:00 UTC of the date after the date of its end, as "Intervals in Frost are open-ended: [t0,t1>, i.e. representing times later than or equal to t0 and earlier than t1" (https://frost.met.no/concepts2.html), so a request whose end is 00:00 UTC of a date asks for the whole of that date, the reading of 06:00 UTC included (GH-2729, GH-2746); the framework trims what lies beyond the window. The end of the request follows the documentation (the snow depth read at 06:00 UTC is returned). The 06-06 window of the PT6H precipitation sum was checked against Frost on 2026-11-07: the sum of the hourly precipitation timestamped D-1 07:00 to D 06:00 UTC equals it on 16 of 16 days at two stations, and the timestamps D-1 19:00 to D 18:00 equal the PT18H series.

  Source time zone: UTC. Verified: yes.

  In full: differs (timeOffset PT0H: start, UTC calendar date; timeOffset != PT0H: end date, window ends at date+offset; end (the series returned): precipitation\_amount (sum(precipitation\_amount P1D) PT6H, previous date 06 UTC to the date 06 UTC, the PT18H series is left out (GH-3832)); end: temperature\_air\_max\_2m, temperature\_air\_min\_2m (max/min(air\_temperature P1D) PT18H, the 24 hours ending 18 UTC of the date (the hourly readings timestamped D-1 19:00 to D 18:00; Frost's table calls it 19-18 UTC), the PT0H calendar-day series is left out and a station without PT18H returns no extremes (GH-3843)); start: temperature\_air\_mean\_2m (mean(air\_temperature P1D) PT0H, the calendar day (the hourly readings timestamped 00:00 to 23:00), the PT6H series (06 UTC of the previous date to 06 UTC of the date) is left out and a station without PT0H returns no mean (GH-3855)); instant: snow\_depth (surface\_snow\_thickness): the instant of the reading, timestamped 00:00 UTC of its date)

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "Diurnal data ... are stored with date only in the data storage with a referenceTime of the form \<year\>-\<month\>-\<day\>T00:00. If timeOffset = PT0H, the observation value represents the period from midnight to midnight on the calendar date ... If timeOffset != PT0H, the observation represents the last 24 hr, at the time after midnight equal to timeOffset. E.g. elementId = sum(precipitation\_amount P1D) has timeOffset PT6H. This means that the observation period lasts continuously from the previous date at 06 UTC to current date 06 UTC." "Instantaneous observations with timeResolution ≥ 1 day are stored with date and time ... The referenceTime is equal to the observation time" (https://frost.met.no/concepts2.html); 'max(air\_temperature P1D) P1D PT18H Standard sampling period for temperature extremes is 19-18 UTC', 'sum(precipitation\_amount P1D) P1D PT6H Standard sampling period for precipitation is 07-06 UTC', 'Sometimes multiple timeseries are available at the same station, with the only difference being the timeOffset value.' (https://frost.met.no/dataclarifications.html).

  Rows: precipitation\_amount; temperature\_air\_max\_2m, temperature\_air\_min\_2m; temperature\_air\_mean\_2m; snow\_depth; other series.

#### monthly

- **frost/monthly**: Library: api.py parse referenceTime ('...Z') as UTC unchanged; timeOffset is not requested (no `timeoffsets`) and is read for the precipitation sum and the mean temperature only: the rows of sum(precipitation\_amount P1M) with another offset than PT6H are left out, so that the month carries the sum from the last day of the previous month 06 UTC and not the 18-18 UTC one it carried before (GH-3832). The rows of mean(air\_temperature P1M) with another offset than PT0H are left out too, so that the month is the calendar month alone (GH-3855: it has PT0H and PT6H at 1,054 stations of Frost's listing, 605 of the station list, and came back as PT0H except for 901 months at 179 stations of the station list that only PT6H has). The other elements keep every row. A monthly value whose window has not closed at the time of the request is returned with completeness:Incomplete in its quality\_flags and told (GH-3856, `window-not-closed`): the window closes at 00:00 + the offset on the last day L of the month, so PT0H (the calendar month) at the end of L, PT6H (the precipitation sum) at 06:00 and PT18H (the extremes) at 18:00 of L; the current month is served all month (about 450 to 630 stations on 2026-11-07).

  Source time zone: UTC. Verified: yes.

  In full: differs (timeOffset 0: start of calendar month; neither start nor end: precipitation\_amount (sum(precipitation\_amount P1M) PT6H, the series returned (GH-3832): last day of previous month 06 UTC to last day of month 06 UTC, labelled day 1); start: temperature\_air\_mean\_2m (mean(air\_temperature P1M) PT0H, the calendar month, the series returned, the PT6H series is left out (GH-3855)))

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "If timeOffset = 0, the monthly value represents the calendar month, midnight to midnight. The referenceTime is of the form \<year\>\<month\>-01T00:00, i.e. the start of the observation period. If timeOffset != 0, the monthly value represents the period from p1 to p2 where p1 and p2 are midnight + timeOffset on the last day of the previous and current month respectively." (https://frost.met.no/concepts2.html). The offsets of the precipitation sum were read from Frost on 2026-11-07 (`availableTimeSeries` of every station and the readings, docs/data/provider/metno/frost/index.md); the other monthly rows were not.

  Rows: precipitation\_amount; temperature\_air\_mean\_2m; other series.

#### annual

- **frost/annual**: Library: api.py parse referenceTime ('...Z') as UTC unchanged; timeOffset is not requested (no `timeoffsets`) and is read for the window that has not closed only: a year whose window is open at the time of the request is returned with completeness:Incomplete in its quality\_flags and told (GH-3856, `window-not-closed`), closing at 00:00 + the offset on 31 December (PT0H, the calendar year, at the end of it; PT6H at 06:00, PT18H at 18:00), as Frost's concepts page has annual data follow "the same conventions as for seasonal and monthly data" (no current year was served at SN18700 and SN50540 on 2026-11-07).

  Source time zone: UTC. Verified: yes.

  Source: "The Frost time specification is based on UTC time and ISO-8601." (https://frost.met.no/concepts2.html); "Annual data cover the calendar year. ReferenceTime and timeOffset for annual data follow the same conventions as for seasonal and monthly data." (https://frost.met.no/concepts2.html). Data not fetched: no credentials.

  The row in full: a calendar year, `referenceTime` `<year>-01-01T00:00`; the offset rules are those of monthly.

</details>
