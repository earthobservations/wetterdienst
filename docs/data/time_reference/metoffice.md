# Met Office timestamps

The Met Office timestamps in UTC (GMT). Hourly readings (temperature, humidity, pressure, soil temperature) are taken at the timestamp; hourly rain, radiation, sunshine and the `wind` dataset end at it; many days end at 09 UTC.

- Daily rain (usually) and temperature cover the 24 hours ending 09 UTC on the date.
- Daily sunshine covers the calendar day.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| daily: rain | end of the 24 hours, usually 09 to 09 UTC, on the stated day |
| daily: temperature | end of the 24 hours to 09 UTC of the date, at every station |
| daily: weather (drv\_24hr\_sun\_dur) | start of the day, 00:00 to 23:59 UTC |
| daily: weather (frsh\_snw\_amt) | end of the 24 hours to 09:00 UTC of the date |
| daily: weather (snow\_depth) | instant: a spot value, usually at 09:00 UTC |
| hourly: rain | end of the hour or hours up to `ob_end_time` |
| hourly: weather (readings) | instant, at `ob_time` |
| hourly: weather (wmo\_hr\_sun\_dur) | end of the hour |
| hourly: weather (wind\_direction, wind\_speed, q10mnt\_mxgst\_spd) | not stated by the Met Office |
| hourly: wind | end: the mean over `ob_hour_count` hours up to `ob_end_time`; 24 hour values share the table |
| hourly: radiation | end of the hour up to `ob_end_time`; 24 hour values share the table |
| hourly: soil\_temperature | instant, at `ob_time` |

<details>
<summary>Evidence</summary>

#### daily: rain

- **observation/daily (rain)**: Library: \`ob\_date\` parsed as UTC and truncated to the day; rows with \`ob\_day\_cnt\` != 1 dropped; max per day (src/wetterdienst/provider/metoffice/observation/parser.py; api.py). Data not fetched: CEDA token not configured.

  Source time zone: UTC (GMT). Verified: yes.

  Source: "This entity contains rainfall amounts measured over one or more 24 hour periods, ending on the stated day." and "Daily rainfall over a 24 hour period - usually 09-09Z." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/RD_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  In full: end (the 24 h, usually 09-09Z, ending on the stated day).

#### daily: temperature

- **observation/daily (temperature)**: Library: \`ob\_end\_time\` parsed as UTC, the day is the 24 hours ending 09Z on the timestamped day (09-09Z) at every station: a 24 h row (\`ob\_hour\_count\` 24) ending 09:00 on D as given; at a 12 h station the max (min for min\_air\_temp/min\_grss\_temp) of the 21-09Z row ending 09:00 on D and the 09-21Z row ending 21:00 on D-1; a day with both kinds of row is the 24 h row; a day with one 12 h half only is left out and told (\`other-window-left-out\`; 1 January after the last MIDAS Open release, whose 21-09Z half the next release brings, is \`window-not-closed\`, and so is that day at a 24 h station, whose 24 h row ending 09:00 the next release brings, and the grass minimum of a 12 h station, whose 21:00 row is an NA). \`min\_grss\_temp\` has no 09-21Z row in the files, so at a 12 h station its day is the 21-09Z row ending 09:00 on D alone, which stands for the 09-09Z window (the maintainer's decision, GH-3137; a 24 h row still wins) (src/wetterdienst/provider/metoffice/observation/parser.py; api.py; GH-3137).

  Read from the files (96 station-years of 2015 and 2025): 64 hold only 12 h rows, 26 only 24 h rows, 6 both. The timestamp D is thus the end of the window, the same for a 12 h and a 24 h station; before, a 12 h station's D was 21Z of D-1 to 21Z of D and a 24 h station's 09Z of D-1 to 09Z of D.

  Source time zone: UTC (GMT). Verified: yes.

  In full: end (the 24 h ending 09Z on the timestamped day, 09-09Z, one window at every station: a 24 h row as given, or the extreme of the 21-09Z and 09-21Z rows of a 12 h station; the grass minimum of a 12 h station is its 21-09Z row)

  Source: "ob\_end\_time and ob\_hour\_count define the observation period." and "For air temperatures, the observation period will usually be one of the following: 09-09Z, 09-21Z, 21-09Z." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/TD_Table.html); "values of rainfall, maximum temperature, run of wind and sunshine are "thrown back" to the previous day \[...\] This practice does not affect the way the data are stored in MIDAS as the database indicates the observation period by the two parameters: observation end time and hour count." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

#### daily: weather

- **observation/daily (weather)**: Library: \`ob\_end\_time\` parsed as UTC and truncated to the day, max per day (src/wetterdienst/provider/metoffice/observation/parser.py; api.py): a 09Z spot value is timestamped 00:00 of its day. `frsh_snw_amt` is the fresh snow of the 24 hours to 0900Z of the timestamped day (read on 2026-11-09, GH-3134; the maintainer's decision of 2026-11-10): the user guide, section 4.5 (the NCM, the 0900 message), lists the quantities with their periods, "Depth of snow 1 cm At 0900 Depth of fresh snow 1 cm 0900-0900", the snow depth being the reading at 0900 and the fresh snow the amount of the 24 hours to 0900. The WD page lists 'fresh snow depth' among the "spot" values with `ob_hour_count = 0`, which is what MIDAS stores, not the observing period. The position was `instant` before: a correction.

  Source time zone: UTC (GMT). Verified: yes.

  Source: "Sunshine duration, snow day, hail day, thunder day and gale day are usually for the period 0000-2359Z, i.e. ob\_end\_time = '2359' and ob\_hour\_count = 24 . Concrete state, lying snow, snow depth, fresh snow depth and fresh mountain snowfall are "spot" values, usually at 0900Z, i.e. ob\_end\_time = 0900 and ob\_hour\_count = 0 ." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/WD%5FTable.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  Rows: drv\_24hr\_sun\_dur; frsh\_snw\_amt; snow\_depth.

  In full: differs (start (the day 0000-2359Z): drv\_24hr\_sun\_dur; end (the 24 h to 0900Z of the timestamped day, 'Depth of fresh snow 1 cm 0900-0900' in the user guide): frsh\_snw\_amt; instant (spot values, usually at 0900Z): snow\_depth).

#### hourly: rain

- **observation/hourly (rain)**: Library: \`ob\_end\_time\` parsed as UTC, truncated to the hour, max per hour; only rows with \`ob\_hour\_count\` 1 are kept, as the 12 h rows (09-21Z, 21-09Z) ending 09:00/21:00 (719 of 9,299 rows of Tyndrum 2023) competed with the 1 h value of that hour and won (src/wetterdienst/provider/metoffice/observation/parser.py; api.py; GH-3137).

  Source time zone: UTC (GMT). Verified: yes.

  Source: "This entity contains rainfall amount (and duration from tilting syphon gauges) during the hour (or hours) ending at the specified time." and "Hourly rainfall ( ob\_hour\_count = 1) 09-21Z or 21-09Z rainfall from NCM and F7113 ( ob\_hour\_count = 12)" (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/RH_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

#### hourly: weather

- **observation/hourly (weather)**: Library: \`ob\_time\` parsed as UTC, truncated to the hour, max per hour (src/wetterdienst/provider/metoffice/observation/parser.py; api.py).

  Source time zone: UTC (GMT). Verified: yes.

  In full: differs (instant (ob\_time, 'Date and time of observation'): air\_temperature, dewpoint, rltv\_hum, msl\_pressure, stn\_pres, visibility, snow\_depth, cld\_ttl\_amt\_id, prst\_wx\_id; end (sunshine of the hour ending at the specified time): wmo\_hr\_sun\_dur; not stated: wind\_direction, wind\_speed (the ten minute winds of SYNOPs and METARs) and q10mnt\_mxgst\_spd (10 minute maximum gust), the 10 minutes' place relative to ob\_time)

  Source: "ob\_time Date and time of observation"; "It also contains sunshine duration measured during the hour ending at the specified time. Hourly sunshine is reported using Metform 3445, and the value is reported as "hour beginning". The MIDAS ingestion software makes the necessary transformation so that the observations are stored at "hour ending", consistent with other hourly data." (wmo\_hr\_sun\_dur: end); "q10mnt\_mxgst\_spd 10 minute maximum gust speed", with nothing on which 10 minutes; the wind of wind\_direction and wind\_speed is, by the WM page, the "Ten minute winds recorded in SYNOPs and METARs" "stored in the UK Hourly Weather table", with nothing on their place relative to ob\_time (these three are not stated) (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/WH_Table.html, https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/WM_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  Rows: readings; wmo\_hr\_sun\_dur; wind\_direction, wind\_speed, q10mnt\_mxgst\_spd.

  Parameters, readings: air\_temperature, dewpoint, rltv\_hum, msl\_pressure, stn\_pres, visibility, snow\_depth, cld\_ttl\_amt\_id, prst\_wx\_id.

#### hourly: wind

- **observation/hourly (wind)**: Library: \`ob\_end\_time\` parsed as UTC, truncated to the hour, max per hour; only rows with \`ob\_hour\_count\` 1 are kept (all 209,010 rows of 25 station-years of 2022 are, so nothing changes) (src/wetterdienst/provider/metoffice/observation/parser.py; api.py).

  Source time zone: UTC (GMT). Verified: yes.

  Source: "ob\_end\_time Data and time at end of observation" and "Mean value of wind speed for a 24 hour period, usually 09-09Z, obtained from run-of-wind." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/WM_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  In full: end (mean over ob\_hour\_count hours ending at ob\_end\_time; hourly and 24 h 09-09Z means in one table).

#### hourly: radiation

- **observation/hourly (radiation)**: Library: \`ob\_end\_time\` parsed as UTC, truncated to the hour, max per hour; only rows with \`ob\_hour\_count\` 1 are kept, as the 24 h totals (364 of 9,084 rows of Kinloss 2023) were timestamped at 23:00 and won (src/wetterdienst/provider/metoffice/observation/parser.py; api.py; GH-3137).

  Source time zone: UTC (GMT). Verified: yes.

  Source: "In all cases, ob\_end\_time and ob\_hour\_count define the observation period. Values are either for an hour or for 24 hours." and "Daily - 24 hour values are usually for 0000-2359Z on the stated day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/RO_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  In full: end (hour ending at ob\_end\_time; 24 h values usually 0000-2359Z in the same table).

#### hourly: soil\_temperature

- **observation/hourly (soil\_temperature)**: Library: \`ob\_time\` parsed as UTC, truncated to the hour, max per hour (src/wetterdienst/provider/metoffice/observation/parser.py; api.py).

  Source time zone: UTC (GMT). Verified: yes.

  Source: "Daily soil temperatures are usually measured at 0900Z." and "Hourly soil temperatures are usually at 10 cm." and "ob\_time Date and time of observation" (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ST_Table.html); "The standard of time for all UK observations is GMT. \[...\] The meteorological convention for midnight is 0000 hours on the new day." (https://artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/ukmo_guide.html, section 2.4)

  In full: instant (ob\_time; daily readings usually at 0900Z, hourly ones usually at 10 cm).

</details>
