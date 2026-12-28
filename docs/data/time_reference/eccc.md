# ECCC timestamps

ECCC's hourly values come in the station's standard time and are converted to UTC. A daily or monthly value is stamped with its date at 00:00 UTC.

- A daily value at a principal station covers the climatological day from 06:01 UTC of the date to 06:00 UTC of the next day; a station reporting once a day uses the calendar day.
- Hourly precipitation covers minutes 00 to 60 of an hour; how that hour relates to the stamp is not stated.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| hourly | all | local standard time (fixed offset, no DST) | mixed (instant (hourly observations): temp, dew\_point\_temp, relative\_humidity, station\_pressure, humidex; not stated: precip\_amount covers 'minutes 00 through 60' of an hour whose relation to the stamp the docs do not state) | partly |
| daily | all | UTC-bounded day or calendar day | start (the date names the climatological day beginning 0601 UTC that date) | partly |
| monthly | all | unverified (months of daily values; the daily day definition applies) | start (month label) | partly |

<details>
<summary>Evidence: hourly</summary>

- **observation/hourly**: Library: stamped from the \`UTC\_DATE\` field of the row (\`LOCAL\_DATE\` plus the station's standard offset all year, so Toronto is +5 h in July as well), read as UTC (src/wetterdienst/provider/eccc/observation/api.py); \`LOCAL\_DATE\` is not read for this resolution. The station list's \`HLY\_FIRST\_DATE\`/\`HLY\_LAST\_DATE\` (the station's \`start\_timestamp\`/\`end\_timestamp\` for this resolution, GH-2747; a station without a \`HLY\_FIRST\_DATE\` is not listed for hourly, GH-2867) are read as LST too: \`HLY\_FIRST\_DATE\` of Toronto Intl A, '2013-06-11 09:00:00', is the \`LOCAL\_DATE\` of its first hourly row, \`UTC\_DATE\` 14:00; the catalogue's \`HLY\_FIRST\_DATE\`/\`HLY\_LAST\_DATE\` of four more stations and \`LAST\_DATE\` of one closed station (Tasiujaq) match the first and last hourly \`LOCAL\_DATE\` the same way, while \`HLY\_LAST\_DATE\` (and \`LAST\_DATE\`) of an active station is a catalogue refresh stamp ('2026-10-10 12:30:12' for 918 of them) whose clock is not established. The dates are converted with the fixed offset of the \`TIMEZONE\` code (EST -5 h, CST -6, MST -7, PST -8, AST -4, NST -3:30) (GH-2693). A year is requested as \`UTC\_YEAR=\<year\>\`, the year of the stamps (api.py), the request window is applied afterwards, both ends inclusive. A request without start and end asks for the years from that of the first hourly row (\`sortby=UTC\_DATE&limit=1\`) to that of the last (\`sortby=-UTC\_DATE\`), as the station list's dates follow the temperature and not every series (GH-2820, GH-2864). The \`datetime\` filter of the API applies to \`LOCAL\_DATE\` and is not used for this resolution.

  Source: "The Local Standard Time(LST) is used for observation purposes and is that of the standard time zone in which the station is located, whether or not "daylight saving time" is adopted for other purposes. In Canada, Local Standard Time is commonly used for archiving surface weather observations." and "Hourly: indicates data values for observations taken on an hourly basis." and "The total hourly precipitation (element 262) is the total precipitation amount for minutes 00 through 60, inclusive, computed as the sum of the four 15-minute precipitation amounts." (https://climate.weather.gc.ca/glossary\_e.html); bulk CSV header "Date/Time (LST)" (https://climate.weather.gc.ca/climate\_data/bulk\_data\_e.html?format=csv&stationID=51459&Year=2025&Month=7&Day=1&timeframe=1); the API returns LOCAL\_DATE '2025-07-01 12:00:00' with UTC\_DATE '2025-07-01T17:00:00' for TORONTO INTL A in July (https://api.weather.gc.ca/collections/climate-hourly/items?STN\_ID=51459&datetime=2025-07-01T10:00:00/2025-07-01T12:00:00&f=json).

</details>

<details>
<summary>Evidence: daily</summary>

- **observation/daily**: Library: \`LOCAL\_DATE\` ('YYYY-MM-DD 00:00:00') is a calendar date and is stamped at 00:00 UTC of it, whatever the station's zone (src/wetterdienst/provider/eccc/observation/api.py); A year is requested as the calendar year of \`LOCAL\_DATE\` (api.py).

  In full, source time zone: UTC-bounded climatological day (06:01 UTC to 06:00 UTC) at principal stations; calendar day at once-daily stations

  Source: "The climatological day tends to start and end at the same hour of two consecutive days. For example, the climatological day begins at the 0601 UTC observations on Day 1 and ends at the 0600 UTC observation on Day 2." and "For sites reporting only once per day, the calendar day rather than climatological day applies." and "At most principal stations the maximum and minimum temperatures are for a day beginning at 0601 Greenwich (or Universal) Mean Time, which is within a few hours of midnight local standard time in Canada." (https://climate.weather.gc.ca/glossary\_e.html)

</details>

<details>
<summary>Evidence: monthly</summary>

- **observation/monthly**: Library: \`LOCAL\_DATE\` ('YYYY-MM') is parsed as the 1st 00:00 and stamped at 00:00 UTC of it, whatever the station's zone (src/wetterdienst/provider/eccc/observation/api.py).

  Source: "Monthly: are averages for each month, derived from daily data values." (https://climate.weather.gc.ca/glossary\_e.html). No statement of a zone for the month boundaries found in the glossary.

</details>
