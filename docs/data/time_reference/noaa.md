# NOAA timestamps

NOAA's hourly GHCN values are UTC readings, one per hour. A daily value is dated with the station's own observing day.

- An hourly value is the report nearest to the full hour and timestamped with it; precipitation is the closing report of the hour.
- Which hours a daily value covers depends on the station's observing time and is not stated.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## ghcn

| data | reference time |
| --- | --- |
| hourly (readings) | instant: the report nearest the full hour, timestamped with that hour |
| hourly (precipitation) | end: a running total; the hour's closing report is returned |
| daily | not stated by NOAA: the date of the station's observing day |

<details>
<summary>Evidence</summary>

#### hourly

- **ghcn/hourly**: Library: The PSV \`DATE\` column is parsed with \`str.to\_datetime('%Y-%m-%dT%H:%M:%S', time\_zone='UTC')\` and not shifted (src/wetterdienst/provider/noaa/ghcn/api.py), then every parameter is thinned to one reading for each full hour, the one nearest to it (a half hour goes to the later hour), timestamped with that hour: the METAR of 14:53 is 15:00 (GH-3000, \`_one_report\_per\_hour\`). The precipitation is the closing report of its UTC clock hour and is timestamped the same way. No window is sent upstream (whole period-of-record file, api.py).

  Source time zone: UTC. Verified: yes.

  Source: "Each observation is also indexed to a single date-time in ISO 8601 format, plus the Year, Month, Day, Hour and Minute in Coordinated Universal Time (UTC)." and "precipitation = total liquid precipitation (rain or melted snow). Totals are nominally for the hour, but may include intermediate reports within the hour." and "When multiple observations are transmitted within the hour, the precipitation totals represent a running total for that hour. To extract the total precipitation for a particular hour, the last report should be used." (https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf, sections III, IV, IX)

  Rows: readings; precipitation.

  Parameters, readings: relative\_humidity, sea\_level\_pressure, station\_level\_pressure, altimeter, snow\_depth, temperature, dew\_point\_temperature, wet\_bulb\_temperature.

  In full: differs (instant (reports, the one nearest to the full hour and timestamped with it): relative\_humidity, sea\_level\_pressure, station\_level\_pressure, altimeter, snow\_depth, temperature, dew\_point\_temperature, wet\_bulb\_temperature; end: precipitation is a running total up to the report, and the closing report of each hour is the one returned).

#### daily

- **ghcn/daily**: Library: \`DATE\` (YYYYMMDD) is cast to UTC midnight and not shifted, so a day is timestamped at 00:00 UTC of its date whatever the station's zone (src/wetterdienst/provider/noaa/ghcn/api.py).

  Source time zone: local (station's own observing day; docs give no zone except that TAVG from source 'S' runs to 2400 UTC). Verified: partly.

  Source: "TAVG = Average daily temperature (tenths of degrees C) \[Note that TAVG from source 'S' corresponds to an average of hourly readings for the period ending at 2400 UTC rather than local midnight or other Local Standard Time according to a specific Met Service's protocol\]" (https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt, section III); "OBS-TIME = 4-character time of observation in hour-minute format (i.e. 0700 =7:00 am)" (https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_year/readme-by_year.txt).

  Searched the readme for UTC/GMT/local/midnight/observation time: no general statement of the day's zone or of which 24 h a date covers.

  In full: not stated (date of the observing day; COOP stations report at an OBS-TIME, e.g. 0700).

</details>
