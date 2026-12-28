# DWD timestamps

DWD's timestamps are served in UTC. Where a timestamp sits and which hours a day covers differ by product, parameter and year.

- Forecasts (MOSMIX, DMO, SWSMOS): a value over a window is timestamped at the window's **end**, except `Rad1h` (MOSMIX and DMO) and MOSMIX `SunD` and `TM`, whose window is not stated.
- Before 2000 the 1, 5 and 10 minute files are in MEZ (UTC+1) and are shifted to UTC. Some older hourly periods in MEZ are shifted too, and flagged `zone:mez`.
- Hourly sunshine timestamps marked WOZ (local solar time) are returned unshifted and flagged `zone:woz`.
- The clock of some older subdaily temperature terms is not shown. See the known deviations below.
- A daily value's hours depend on the parameter and the period; the station's `Metadaten_Parameter` file states them for most.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## Known deviations

Where a timestamp needs care:

- [#3029](https://github.com/earthobservations/wetterdienst/issues/3029): Some hourly periods in MEZ are not marked as such. The library shifts those it knows of and flags them `zone:mez`; a few are not settled.
- [#3776](https://github.com/earthobservations/wetterdienst/issues/3776): Months of analog hourly air temperature and humidity found to be in MEZ are shifted and flagged `zone:mez` or `zone:mez-1973-75`.
- [#3910](https://github.com/earthobservations/wetterdienst/issues/3910): Some East German periods, mostly 1952 to 1961, are timestamped in local mean time. After the shift they stay 0.2 to 0.5 h early, and are flagged `zone:mez-local-mean-time`.
- [#2711](https://github.com/earthobservations/wetterdienst/issues/2711): For some subdaily air temperature stations the clock is not shown. Nothing is shifted.
- [#2816](https://github.com/earthobservations/wetterdienst/issues/2816): Hourly sunshine timestamps in local solar time (`WOZ`) are returned unshifted and flagged `zone:woz`.
- [#3938](https://github.com/earthobservations/wetterdienst/issues/3938): Fixed: hourly solar timestamps are rounded to the nearest hour; of two rows in the same hour one is dropped, with a warning.

<details>
<summary>The evidence behind each deviation</summary>

- [#3029](https://github.com/earthobservations/wetterdienst/issues/3029): hourly values timestamped in MEZ that no `Zusatz-Info` marks: the soil temperature of the eMD periods and the air temperature of Diepholz from 1995-02-01 to 1996-05-31, Nürnberg from 1986-01-01 to 1988-10-31, Frankfurt/Main in 1990-05, Trier-Petrisberg in 1989-08 and Bremen from 1990-11-01 to 1991-02-28 were returned one hour late and are shifted to UTC with `zone:mez` (the other plain MEZ periods of 111 stations with an ISD twin are UTC in 6,021 of the months ISD tells apart; 86 months at Regensburg-Oberhub, Stötten, Lübeck-Blankensee, Großer Arber and Bad Hersfeld it reads as MEZ, and they are not settled, but for the months of the second source of #3776); the plain MEZ periods of Regensburg-Oberhub and Stötten change their clock inside the label and are not settled, and the hourly wind at Bückeburg and Celle is right as written (NOAA ISD is the one an hour off there)
- [#3776](https://github.com/earthobservations/wetterdienst/issues/3776): the analog plain MEZ periods of the hourly air temperature and humidity at 160 stations were scanned month by month with two methods, an ISD offset fit and a diurnal-phase test (ISD exists from 1955, three-hourly before 1973); 808 station-months at 26 stations (1955 to 1997, almost all before 1991) that both call MEZ under each of the six one-at-a-time variants of the scan's constants (a full grid of all combinations keeps 748) are shifted to UTC and flagged `zone:mez`, those of the 1973-01 to 1975-12 batch at 13 stations `zone:mez-1973-75`; the other months, the ones one method alone calls MEZ among them, are returned as written (the table is `mez_blocks.csv`, the method and the batch are on the page of dwd/observation hourly)
- [#3910](https://github.com/earthobservations/wetterdienst/issues/3910): the -1 h shift of the East German `MEZ (MD)` hourly periods was checked against NOAA ISD, whose 10xxxx files (WMO block 10) hold the East German SYNOP from 1952 (the 09xxxx files only from 1973 or 1976): it is right to the whole hour in every year from 1962 to 1991 (at Potsdam from 1975-06), and in 1952 to 1961 at 16 stations and at Potsdam 1973-01 to 1975-05 the timestamps are in mean local time (UTC + 0.6 to 0.9 h), which the shift leaves 0.2 to 0.5 h early; the values and timestamps stay and the 1,316 station-months are flagged `zone:mez-local-mean-time` (the table is `local_mean_time_blocks.csv`, the method on the page of dwd/observation hourly)
- [#2711](https://github.com/earthobservations/wetterdienst/issues/2711): the MEZ and MOZ periods of the subdaily and daily observations were compared with NOAA ISD and GHCN-daily on samples, and the daily datasets besides `climate_summary` with the hourly ones and with ISD's present weather (the notes of `dwd` give the results). Subdaily air temperature, 53 stations compared, 41 of them judged for 1987 to 2001-03-31: the terms of 27 (Lahr from 1995 on) equal ISD's report of the timestamp's UTC hour in every year compared, whatever the label (99 % of the values); those of 13 (and Lahr in 1989) do not, and their clock is not shown, except at the secular station Potsdam, which reads local mean time up to 1991-10; other stations were not measured. At the West German stations compared the reading precedes the timestamp hour by a fraction of an hour in the MEZ periods of 1947 to 1986 (median 0.1 to 0.4 h, near local mean time in some years and near the UTC hour in others) and by about 1 h up to 1946 (3-hourly ISD only, one source); the East German MOZ periods of 1964 to 1966 fit local mean time at 14 and 21. Nothing is shifted. No daily timestamp of the parameters compared is a day off
- [#2816](https://github.com/earthobservations/wetterdienst/issues/2816): the hourly sun timestamps of the periods DWD calls `Stundenwerte in WOZ` (local true solar time, not UTC) are returned as written, unshifted, and the rows are flagged `zone:woz` in `quality_flags`
- [#3938](https://github.com/earthobservations/wetterdienst/issues/3938) (fixed): the hourly solar `MESS_DATUM`, a minute-resolution UTC timestamp that ends the hour (the minute differs by station and date: :00 to :59 at Potsdam and Dresden, :09 to :40 at Frankfurt, :16 to :26 at Hamburg in recent years), is rounded to the nearest hour, so each row is timestamped with the hour it ends nearest to, up to 30 min from its raw end. Where the minute drifts across :30, two source hours round to one hour (12:30 and 13:29 at Frankfurt; about once a year per station: 7 rows at Frankfurt in 2022 to 2026, 22 at Hamburg in 2005 to 2026); the row nearer the hour (13:29) is kept, the earlier on an exact tie, and the other is dropped, with one logged warning for each station and file that names the dropped rows (raw `MESS_DATUM`, hour, values) of the request's window (the others only at debug level). Before, the one that was dropped was arbitrary and silent. A `raw_end` token in `quality_flags` that carries the raw minute is an option not taken (it would change what the rows carry)

A deviation that is suspected but was not reproduced, for want of credentials or of a second source, says so in the note of its row.

</details>

## observation

### Minute values

| data | reference time |
| --- | --- |
| 1\_minute | end of the 1-minute interval for rain\[e\]H3; Pluvio Ott is delayed about 5 minutes |
| 5\_minutes | end of the previous 5 minutes |
| 10\_minutes: temperature\_air (TT\_10, TM5\_10) | instant |
| 10\_minutes: temperature\_air (RF\_10, PP\_10, TD\_10) | not stated by DWD |
| 10\_minutes: precipitation, solar, wind, wind\_extreme, temperature\_extreme | end (of the previous 10 minutes) |
| 10\_minutes: urban\_temperature\_air | instant |
| 10\_minutes: urban\_temperature\_extreme, urban\_wind\_extreme, urban\_precipitation, urban\_pressure, urban\_temperature\_soil, urban\_solar, urban\_wind | not stated by DWD |

<details>
<summary>Evidence</summary>

#### 1\_minute

- **observation/1\_minute**: Library: historical: MESS\_DATUM\_BEGINN/ENDE parsed as UTC and exploded to one row per minute (src/wetterdienst/provider/dwd/observation/parser.py); recent/now: MESS\_DATUM parsed as UTC (parser.py); then -1 h for the historical files whose name begins before 2000, as a whole (parser.py).

  Source time zone: UTC (recent/, now/); MEZ (UTC+1, no DST) before 2000 in historical/. Verified: yes.

  Source: "The measurements are assigned to a time stamp in MEZ before the year 2000, and to a time stamp in UTC from the year 2000 dedicated." (historical/) and "The time stamp is given in UTC." (recent/, now/); "The meaning of the time stamp is instrument dependent. For the instrument rain\[e\]H3, the time stamp denotes the end of the measurement inverval. In case of instrument Pluvio Ott a time delay of approximately 5 minutes is introduced due to the inertia of the instrument response." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/DESCRIPTION_obsgermany-climate-1min-rr_en.pdf

  In full: end (of the 1-minute interval for rain\[e\]H3; Pluvio Ott delayed ~5 min).

#### 5\_minutes

- **observation/5\_minutes**: Library: Parsed '%Y%m%d%H%M' as UTC (src/wetterdienst/provider/dwd/observation/parser.py); then the parser subtracts 1 h from every timestamp of a historical file whose name begins before 2000 (parser.py, `_mez_to_utc`), i.e. reads the files up to 1999 as MEZ = UTC+1 without DST and those from 2000 as UTC, whatever the year of a timestamp in them (the December 1999 file holds a row timestamped 200001010000, which is not a reading of that file and is dropped: it is the 00:00 UTC row made of the 23:56 to 23:59 UTC minutes the file has, checked against the 1-minute precipitation of 136 stations, and the January file holds it whole; the file has no 199912312355 row, and the 5-minute data of 22:55 to 23:55 UTC does not exist).

  Source time zone: UTC (recent/, now/); MEZ (UTC+1, no DST) before 2000 in historical/. Verified: yes.

  Source: "The measurements are assigned to a time stamp in MEZ before the year 2000, and to a time stamp in UTC from the year 2000 dedicated." (historical/) and "The time stamp is given in UTC." (recent/, now/); "RS\_05 \[\\Sum of the precipitation height of the previous 5 minutes"; "For the instrument rain\[e\]H3, the time stamp denotes the end of the measurement inverval." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/5_minutes/precipitation/DESCRIPTION_obsgermany-climate-5min-rr_en.pdf

#### 10\_minutes: temperature\_air

- **observation/10\_minutes (temperature\_air)**: Library: Parsed '%Y%m%d%H%M' as UTC (src/wetterdienst/provider/dwd/observation/parser.py); then the parser subtracts 1 h from every timestamp of a historical file whose name begins before 2000 (parser.py, `_mez_to_utc`), i.e. reads the files up to 1999 as MEZ = UTC+1 without DST and those from 2000 as UTC, whatever the year of a timestamp in them (the 10-minute wind file of 1999 holds MEZ timestamps up to 2000-01-01 00:50).

  Checked at 01048: after the correction, NOAA ISD SYNOP of hour HH in 1992 equals library tt\_10 at HH-20min in 80% of 7319 hours, and library hourly-vs-10-minute offsets are the same in 1999 (corrected) and 2000 (UTC, uncorrected), so no 1 h step at the switch.

  Source time zone: UTC (recent/, now/); MEZ (UTC+1, no DST) before 2000 in historical/. Verified: yes.

  Source: "The measurements are assigned to a time stamp in MEZ before the year 2000, and to a time stamp in UTC from the year 2000 dedicated." (historical/) and "The time stamp is given in UTC." (recent/, now/); "TT\_10 \[\\air temperature 2 m above ground\\,\\instant\\,\\missing\_value=-999\\\]"; de: "Die Messungen sind vor dem Jahr 2000 einem Zeitstempel in MEZ und ab dem Jahr 2000 einem Zeitstempel in UTC zugeordnet." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/air_temperature/DESCRIPTION_obsgermany_climate_10min_air_temperature_en.pdf and .../BESCHREIBUNG\_obsgermany\_climate\_10min\_air\_temperature\_de.pdf

  Rows: TT\_10, TM5\_10; RF\_10, PP\_10, TD\_10.

#### 10\_minutes: precipitation, solar, wind, wind\_extreme, temperature\_extreme

- **observation/10\_minutes (precipitation, solar, wind, wind\_extreme, temperature\_extreme)**: Library: Parsed '%Y%m%d%H%M' as UTC (src/wetterdienst/provider/dwd/observation/parser.py); then the parser subtracts 1 h from every timestamp of a historical file whose name begins before 2000 (parser.py, `_mez_to_utc`), i.e. reads the files up to 1999 as MEZ = UTC+1 without DST and those from 2000 as UTC, whatever the year of a timestamp in them (the 10-minute wind file of 1999 holds MEZ timestamps up to 2000-01-01 00:50). The file of 1999 of precipitation, extreme\_temperature and extreme\_wind lists each of 199912312300 to 199912312350 twice: one row is the reading at 23:xx MEZ, the other a copy of the reading at 00:xx MEZ of 2000-01-01, which the file of 2000 holds as 199912312300 to 199912312350 UTC (of 226 timestamps with two different rows, exactly one equals the row of the file of 2000; the 1-minute rain at 00:19, 00:27 and 00:46 MEZ is in the copy of the timestamps 00:20, 00:30 and 00:50). The parser keeps the row that is not a copy (parser.py, `_drop_mez_copies_of_utc_rows`), which is why a request touching 22:00 UTC on that day also reads the file of 2000.

  Source time zone: UTC (recent/, now/); MEZ (UTC+1, no DST) before 2000 in historical/. Verified: yes.

  Source: "The measurements are assigned to a time stamp in MEZ before the year 2000, and to a time stamp in UTC from the year 2000 dedicated." (historical/) and "The time stamp is given in UTC." (recent/, now/) (same sentence in each); precipitation: "RWS\_10 \[\\Sum of the precipitation height of the previous 10 minutes" + "For the instrument rain\[e\]H3, the time stamp denotes the end of the measurement inverval"; solar: "GS\_10 \[\\sum of global radiation during the previous 10 minutes"; wind: "FF\_10 \[\\mean wind speed during the previous 10 minutes"; extreme\_wind: "FX\_10 \[\\maximum of wind speed during the previous 10 minutes"; extreme\_temperature: "TX\_10 \[\\maximum of air temperature at 2 m height during the last 10 minutes" -- `https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/{precipitation/DESCRIPTION_obsgermany-climate-10min-precipitation_en.pdf, solar/DESCRIPTION_obsgermany_climate_10min_solar_en.pdf, wind/DESCRIPTION_obsgermany_climate_10min_wind_en.pdf, extreme_wind/DESCRIPTION_obsgermany_climate_10min_extreme_wind_en.pdf, extreme_temperature/DESCRIPTION_obsgermany_climate_10min_extreme_temperature_en.pdf}`

#### 10\_minutes: urban\_temperature\_air

- **observation/10\_minutes (urban\_temperature\_air)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py); no shift (urban data start 2015).

  Source time zone: UTC. Verified: yes.

  Source: Metadaten\_Parameter\_zehn\_st\_min\_tu\_00399.txt: "TT\_ST\_10;momentane Lufttemperatur in 2m Hoehe;...;in UTC" (de: momentary air temperature, in UTC) -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/10_minutes/air_temperature/recent/10minutenwerte_TU_STADT_00399_akt.zip (no description PDF in that directory)

#### 10\_minutes: urban\_temperature\_extreme, urban\_wind\_extreme, urban\_precipitation, urban\_pressure, urban\_temperature\_soil, urban\_solar, urban\_wind

- **observation/10\_minutes (urban\_temperature\_extreme, urban\_wind\_extreme, urban\_precipitation, urban\_pressure, urban\_temperature\_soil, urban\_solar, urban\_wind)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift (urban data start 2015).

  Source time zone: not stated. Verified: no.

  Source: Not read: only the urban 10-minute air\_temperature metadata was fetched (throttling); climate\_urban/10\_minutes/air\_temperature/recent/ has no description PDF.

</details>

### Hourly

| data | reference time |
| --- | --- |
| temperature\_air (East German 'MEZ (MD)' periods) | not stated by DWD; found by comparing the data: the reading of the shifted timestamp's hour |
| temperature\_air (UTC periods) | instant: the value of hour HH is read at HH-10 min UTC |
| temperature\_air (analog MEZ periods) | not stated by DWD |
| precipitation (R1) | end, found by comparing the data: the hour ends 10 minutes before the timestamp from 2001-04, 30 before that |
| precipitation (RS\_IND) | differs by period |
| precipitation (WRTR) | not stated by DWD |
| solar (FG\_LBERG, SD\_LBERG, ZENIT) | end, found by comparing the data: the hour ends at the timestamp, at the minute of MESS\_DATUM |
| solar (FD\_LBERG, ATMO\_LBERG, MESS\_DATUM\_WOZ) | not stated by DWD |
| wind (SYNOP report periods, 1967 to 1991) | not stated by DWD: the 10 minute mean at the full hour, without its position |
| wind (analog, MIRIAM and AMDA periods) | not stated by DWD: an hourly mean, without its position in the hour |
| wind (F, from 1991) | differs by period; found by comparing the data: the hour ends at the timestamp to 2001-03, 10 minutes before from 2001-04 |
| dew\_point, moisture, pressure (from 2001-04) | end, found by comparing the data: a reading 10 minutes before the timestamp |
| dew\_point, moisture, pressure (1994 to 2001-03) | end, found by comparing the data: a reading 30 minutes before; pressure 20 from 1995, varying before |
| dew\_point, moisture, pressure (1991 to 1993) | end, found by comparing the data: a reading before the timestamp, by varying amounts |
| dew\_point, moisture, pressure (before 1991) | end, found by comparing the data: the SYNOP report of the timestamp's hour |
| wind\_extreme | not stated by DWD; found by comparing the data: the gust of the hour ending 10 minutes before the timestamp, from 2001-04 |
| wind\_synoptic | end, found by comparing the data: FF and DD are 10 minute values ending before the timestamp, by 10 minutes from 2001-04 |
| cloud\_type, cloudiness, visibility, weather\_phenomena | not stated by DWD; found by comparing the data: V\_VV and V\_N match SYNOP in 1976, 1985 and 1990; the others were not compared |
| sun | not stated by DWD: an hourly sum; found by comparing the data: from 2001-04 the hour ending 10 minutes earlier |
| temperature\_soil | not stated by DWD |
| urban\_temperature\_air | end: the 1 minute mean 10 minutes before the timestamp (10:50 for 11) |
| urban\_precipitation | end of the preceding hour |
| urban\_pressure | end: the reading 10 minutes before the timestamp (10:50 for 11) |
| urban\_temperature\_soil | not stated by DWD consistently: its sheet says 10 minutes before; the data at Berlin-Alexanderplatz show 50 after |
| urban\_sun, urban\_wind | not stated by DWD |

<details>
<summary>Evidence</summary>

#### temperature\_air, East German 'MEZ (MD)' periods

- **observation/hourly (temperature\_air)**: Library: MESS\_DATUM 'YYYYMMDDHH' padded to '%Y%m%d%H%M' and parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py). For a period that Metadaten\_Parameter calls 'Stundenwerte in MEZ (MD)' (the eMD archive of the DDR's meteorological service: 80 of the 637 historical zips, up to 1991) the timestamp is MEZ, the fixed UTC+1, and is shifted by -1 h to UTC; the rows carry `zone:mez` in `quality_flags` (GH-2709, download.py `_read_mez_md_spans`, parser.py, api.py `_tidy_up_df`). The shift is made per parameter, as TT\_TU and RF\_TU share one MESS\_DATUM column but have different period tables in 42 of 637 zips (Aue 00222: MD from 1982 for TT\_TU, from 1991 for RF\_TU), and only for this label: the plain 'MEZ' and the 'UTC' periods, and a zip without Metadaten\_Parameter, are returned as written. The periods are dates, and in 38 cases (TT\_TU) an MD period ends on the day the next period begins (36 of them on 1991-11-01, Fichtelberg 1991-05-02, Berlin Brandenburg 1991-07-01; three MD periods begin on a day the period before ends: Fichtelberg 1991-05-11, Harzgerode 1991-10-02, Berlin-Alexanderplatz 1975-04-01), so the clock changes inside that day at an hour the metadata does not give.

  Against NOAA ISD (minute-00 reports, 2026-10-16) the change is after the timestamp 00 of that day: the timestamp 00 is still MEZ in 18 of 18 cases (it is the 23 UTC report of the day before), the timestamps 01 to 03 are UTC in 11 of 11 readings at 10 stations (Fichtelberg 1991-05-02, Chemnitz, Leinefelde and Oschatz on 1991-11-01 among them), and 75 of the 88 later timestamps of the day agree with UTC, 13 with MEZ (Ummendorf 05158 reads MEZ at the timestamps 09 to 12 of 1991-11-01 and again on 1991-11-04). Treating the shared day as MEZ throughout would mislabel 21 to 23 timestamps per case. The rule is therefore: the timestamp 00 of a shared day belongs to the period that ends on it, the timestamps 01 to 23 to the period that begins on it, so an MD period that ends on a shared day ends at its timestamp 00 and one that begins on it starts at its timestamp 01; any other MD period runs from the first timestamp of its first day to the last of its last day. Where the shift puts a row on a timestamp that is there already (30 timestamps at 26 stations, at the beginning of an MD period; 28 hold the same value, null included, on both) the row that was not moved is kept.

  Checked against NOAA ISD (UTC, one year inside the period per station, the reader's output at the same UTC hour, 2026-10-16): 95.3 to 99.9 % of the values are identical in tenths of a degree at 38 of the 39 stations with a twin that reports in an MD period (5.0 to 15.7 % before the shift), e.g. 01048 (ISD 09488) 1985 96.0 % of 8727 hours (8.4 % before) and Fichtelberg 1991 99.7 % (12.2 % before); Cottbus is the exception at 50.8 % (6.6 % before); no station contradicts, and the other stations follow from the label alone. The reference time of these periods is not stated; the SYNOP sentence quoted in the next note is for the UTC periods.

  Source time zone: per station and period in Metadaten\_Parameter: MEZ (UTC+1, no DST) where the period says 'MEZ (MD)' (80 East German stations, up to 1991), shifted to UTC by the library (confirmed against NOAA ISD at 38 of the 39 stations with a twin, 01048 in 1985 among them; the label alone for the others; checked against the ISD files of block 10 from 1952 in [#3910](https://github.com/earthobservations/wetterdienst/issues/3910): right to the whole hour from 1962, at Potsdam from 1975-06, but 1,316 months (1952 to 1961 at 16 stations, Potsdam 1973-01 to 1975-05) have timestamps in mean local time, UTC + 0.6 to 0.9 h, which the shift leaves 0.2 to 0.5 h early and which carry `zone:mez-local-mean-time` instead of `zone:mez`). Verified: partly.

  In full: not stated (found by comparing the data: instant, the value of the shifted timestamp HH equals the minute-00 ISD report of HH UTC; the SYNOP 10 min offset of the UTC periods is not stated for these periods)

  Source: Metadaten\_Parameter\_tu\_stunde\_01048.txt: "1048;19730101;19911101;Dresden-Klotzsche;TT\_TU;Lufttemperatur;°C;Daten der Temperatur und relativen Feuchte (Stundenwerte) aus dem Archiv des eMD (EMDS) bis 1991;Stundenwerte in MEZ (MD)" and "1048;20010401;20260418;...;TT\_TU;...generiert aus SYNOP-Meldungen (nach dem 01.04.2001);Stundenwerte in UTC" (de: hourly values in MEZ / in UTC) -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/historical/stundenwerte_TU_01048_19730101_20251231_hist.zip. The dataset PDF https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/DESCRIPTION_obsgermany_climate_hourly_air_temperature_en.pdf (and \_de) states no time zone. Second source for the analog plain MEZ periods ([#3776](https://github.com/earthobservations/wetterdienst/issues/3776), read 2026-11-08, key-less DWD open data and the public NOAA ISD bucket `noaa-global-hourly-pds`): ISD exists before 1973. `<year>/<usaf>99999.csv` holds three-hourly SYNOP reports (00, 03, ..., 21 UTC, `SY-SA`) for about 60 West German stations from 1955 (Nürnberg 107630 from 1955, hourly-ish from 1973); the East German stations are in ISD too: the 10xxxx files (WMO block 10: Angermünde, Brocken, Chemnitz, Cottbus, Fichtelberg, Gardelegen, Görlitz, Halle-Kröllwitz, Kaltennordheim, Leinefelde, Lindenberg, Magdeburg, Plauen, Rostock-Warnemünde, Schwerin, Sonneberg, Ueckermünde, Wahnsdorf, Weimar, Wernigerode, Wittenberg and others) hold FM-12 SYNOP at 00, 06, 12 and 18 UTC from 1952, the 09xxxx files only from 1973 or 1976. The identity criterion of the scans above (85 % of the hours equal at one lag) cannot decide an analog year, as the chart values are not the SYNOP readings (equal in about 20 % of the hours at the right lag), which is why those years stayed untold; a fit of the offset does. Two methods, each a verdict per station-month through a two-state UTC/MEZ forward-backward model (a posterior of at least 0.9 is MEZ, at most 0.1 is UTC): (1) the ISD fractional-offset fit, the hourly values interpolated to the time of the ISD report and shifted by delta, the mean absolute difference least on a 0.1 h grid (UTC analog stations sit at delta -0.3 +- 0.2 h, Hamburg -0.3 to -0.4 in every year, MEZ blocks at -0.8 to -1.3 h); at the 106 stations with an ISD twin within 6 km; (2) the phase of the first harmonic of the month's mean diurnal cycle against the station's own ISD-verified UTC months, or, with none, against a station offset on the pooled absolute profile (UTC analog stations 1990-92: the hour of the summer maximum is 3.15 h +- 0.30 after local solar noon, MEZ would be 4.15), which a 1 h clock shift moves by +0.9 to +1.3 h and the analog instrument by 0 to +0.4 h; the 54 stations with no ISD month have the absolute profile alone. Agreement rule: a month is shifted only where both methods say MEZ, under each of the six one-at-a-time variants of the constants of the model, the base and one constant changed at a time (the MEZ shift 0.8 or 1.2 h instead of 1.0, the probability of a switch 0.01 or 0.08 instead of 0.03, the posterior threshold 0.8 or 0.97 instead of 0.9); a full grid of all 27 combinations keeps 748 of the 854. Scan of the 160 stations (323 periods, 47,073 station-months, 1941 to 2005, read raw): both say MEZ in 996 months at 30 stations (896 to 1,066 across the variants), 854 under each of the six variants; of those 46 were shifted already (Nürnberg 1986-02 to 1988-10, Diepholz 1995-04 to 1996-05), so 808 station-months at 26 stations are new, in 84 blocks, 1955 to 1997 and almost all before 1991: `mez_blocks.csv` next to `download.py` lists them (station, name, first and last month, months, confidence, batch, ISD delta, phase step; the largest are Regensburg 1979-12 to 1985-10, 71 months, Nürnberg 1968-08 to 1971-11, 40, and the batch below). The library shifts them by -1 h, both parameters, and flags them `zone:mez` (`MEZ_BY_COMPARISON` in download.py, only inside the period the metadata calls plain MEZ), as whole UTC days from the timestamp 01 of the first day of the first month to the timestamp 00 after the last month; the first moved row lands on the timestamp 00 before the block and is kept (as in the blocks of #3029), so no timestamp holds two rows, and the hour after the block has no row, as the file has none. The scan tested the temperature; the humidity is shifted with it, as one logger writes both. The batch: at 13 stations (Berlin-Alexanderplatz, Bremen, Feldberg/Schwarzwald, Freiburg, Garmisch-Partenkirchen, Hannover, Kiel-Kronshagen, Lüchow, Norderney, Nürnberg, Osnabrück, Bad Salzuflen, Bocholt) each has at least 12 of the 36 months of 1973-01 to 1975-12 that both methods call MEZ in the base run (the wider set of the 996 months, before the cut to the robust core: Norderney keeps 9 of them, Berlin-Alexanderplatz 12 in three pieces, six stations all 36), with edges on calendar boundaries, which looks like a processing batch; Bad Salzuflen, Osnabrück and Feldberg sit at about -1.0 h; at 8 of the 13 both numbers exceed 1 h (ISD delta -1.4 to -1.6 h, phase step +1.2 to +1.5 h). The clock offset of MEZ is exactly 1 h, so those months are shifted by 1 h like the others (363 station-months, 21 blocks), and the remaining 0.4 h at those 8 is the analog recorder's lag, which stays as in every other analog year; their rows carry `zone:mez-1973-75`. Stay as served and documented: the one-method months (3,135 months in 434 runs: ISD alone 428 months, the phase test alone 297 where ISD says UTC and 2,145 at 58 stations without an ISD value), the months that both call MEZ in some variant only (142), the undecided (629 runs, 3,193 months), and the 77 stations without a MEZ month by either method. ISD alone says MEZ from 1979-09 to 1980-10 at eight stations at once (Bremen, Nürnberg, Hamburg, Ingolstadt, Landsberg, Frankfurt Stadt, Ulm, Kaufbeuren), where the phase test says UTC at seven and is undecided at Kaufbeuren: probably an ISD artefact, and why the rule needs both. At 23 stations with a run of at least 6 months the methods contradict each other (ISD MEZ and phase UTC: Karlsruhe 1959-66, Ansbach 1973-75, Bad Hersfeld, Maisach, Stuttgart-Hohenheim 1955-60; phase MEZ and ISD UTC: Zugspitze 82 months, Berlin-Tempelhof, Freiburg, Feldberg, Wendelstein, Helgoland). Limits: the phase references inherit any ISD error of the UTC months they are built from; the phase test gives a false MEZ in 297 months where ISD says UTC (1.5 % of the ISD-UTC months); winter boundaries (November to February) are uncertain by 1 to 3 months; Berlin-Alexanderplatz and Bocholt use the absolute phase form against an ISD twin about 5 km away (low or medium confidence); a month between two blocks that is not in the table stays as written. The phase test finds the blocks of Nürnberg and Diepholz that the library shifts and cannot see the ones of one to four months (Frankfurt 1990-05, Trier 1989-08, Bremen 1990-11 to 1991-02), which ISD finds. Unlike the neighbour check above, neither method needs the East German `MEZ (MD)` stations as a reference; their shift was checked against ISD in GH-3910 (below). A caller who wants the series as DWD wrote it reads the flagged rows one hour later. Check of the East German `MEZ (MD)` periods against ISD ([#3910](https://github.com/earthobservations/wetterdienst/issues/3910), 2026-11-09, the 10xxxx files from 1952, the raw timestamps without the library's shift, the method of the fit above, 344 station-years at 41 stations before 1976 and 557 at 47 stations in 1976 to 1991): the fitted offset is -1.0 h in every year from 1962 to 1991 at every station with a twin (Potsdam: from 1975-06), in no station-year UTC, so from 1962 (Potsdam from 1975-06) the -1 h is right to the whole hour; the diurnal phase against the station's own MEZ years, the lags against the West German UTC stations and the DWD term files (from 1967-01, at Potsdam from 1975-06) agree. In 1952 to 1961 at 16 stations in the west and centre (10.1 to 13.0 degrees east) the offset is -0.5 to -0.8 h, ordered by longitude (-0.096 h per degree, mean local time -0.067), and at Potsdam -0.7 h from 1973-01 to 1975-05: the timestamps are the mean local time, UTC + 0.6 to 0.9 h, which the shift leaves 0.2 to 0.5 h early (median 0.3 h). The regime ends at all stations but Potsdam on 1962-01-01. The values and timestamps stay as shifted, as no whole-hour shift is better, and the 1,316 station-months (25 blocks, `local_mean_time_blocks.csv` next to `download.py`) carry `zone:mez-local-mean-time` instead of `zone:mez`. One block of the research, Gardelegen 1952-01 to 1952-05, is left out: its own evidence is MEZ (offset -1.00 h) and the local-time label came from the model's switch penalty.

#### temperature\_air, UTC periods; analog MEZ periods

- **observation/hourly (temperature\_air)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift, for the UTC periods and for the plain 'MEZ' periods. The plain 'MEZ' label does not predict a shift.

  Against NOAA ISD (UTC): Hamburg-Fuhlsbüttel 01975 (ISD 10147) 1990 to 1992, labelled MEZ until 1995-08-31, equals ISD at lag 0 in 99.2 % of 25679 hours and at lag -1 in 6.8 %, so its values are UTC; 27 more stations with a MEZ period match at lag 0 with 97 % or more in the year compared (Trier-Petrisberg is one, and MEZ in 1989-08, below) (Aachen, Altenstadt, Bad Marienberg, Bamberg, Bonn-Friesdorf, Bremerhaven, Cuxhaven, Deuselbach, Emden, Hannover, Ingolstadt-Manching, Karlsruhe, Kassel, Köln-Bonn, Lingen, Michelstadt, Münster-Osnabrück, Nürburg, Oldenburg, Osnabrück-Atterheide, Straubing, Stuttgart-Echterdingen, Tegel, Tholey, Trier-Petrisberg, Wasserkuppe, Zugspitze). Three match at lag -1 instead (Diepholz 1995 92.0 %, Regensburg-Oberhub 1983 87.1 %, Stötten 1983 85.3 %; the library shifts Diepholz and not the other two, below). Day by day against ISD (minute-00 reports, read 2026-10-17; a day is told apart when its mean absolute difference at one lag is under 0.25 K and at the other more than twice that plus 0.2 K) the timestamps change clock inside the labelled periods, not where the label does. Diepholz 00963 (ISD 103210; label MEZ 1994-04-01 to 1996-06-01) is UTC up to the timestamps of 1995-01-31 (24 of 24 hours identical at lag 0 on that day, 99 % in 1994) and MEZ from the timestamp 1995-02-01 00 to 1996-05-31 (24 of 24 hours identical at lag -1 on both days, 99 to 100 % in each month between), then UTC again from 1996-06-01. A source that does not depend on ISD agrees (read 2026-10-23): the first differences of the hourly values against the mean of the 8 nearest stations within 130 km that DWD labels UTC for the whole time (Bremen, Hannover and Soltau among them) correlate best at lag 0 in each month from 1994-04 to 1995-01 and in 1996-06 and 1996-07, and at lag -1 in each of the 16 months from 1995-02 to 1996-05 (relative humidity: lag -1 beats lag 0 in 14 of the 16 months, lag 0 before and after). Over the whole MEZ span 11,374 of 11,397 hours equal ISD at lag -1 against 1,075 at lag 0; before it 729 of 735 equal it at lag 0 against 68 at lag -1, after it (to 1996-12-31) 4,668 of 4,745 against 345. The library therefore shifts the timestamps of Diepholz from 1995-02-01 00 to 1996-05-31 23 by -1 h, both parameters, and flags them `zone:mez` (`MEZ_BY_COMPARISON` in download.py, only inside the period the metadata still calls plain MEZ); the timestamp 1995-02-01 00 is the report of the timestamp 1995-01-31 23, which the file has; the moved row is kept and the row written 1995-01-31 23 is dropped (humidity 72, it was 68 before the maintainer's decision of 2026-11-03). Regensburg 04104 (ISD 107760; label MEZ 1948-01-01 to 1994-03-31, and MEZ in alternate months of 1998 to 2004): every day told apart from 1980-01-13 to 1985-12-31 is MEZ, from 1986-01-03 to 1986-05-31 UTC, from 1986-06-01 to 1987-11-26 MEZ, from 1987-12-01 to 1988-02-12 UTC, from 1988-02-13 to 1988-03-27 mixed (MEZ, UTC, MEZ) and from 1988-03-28 to the end of ISD in 1992 UTC; before 1980 the days are not told apart, and ISD has no 1993 or 1994. Stötten 04887 (ISD 108360; label MEZ 1948 to 1994-12-31): every day told apart from 1979-09-04 to 1985-04-14 is MEZ, 1985-04-15 to 1985-07-15 mixed, and 1985-07-16 to the end of ISD in 1992 UTC. The periods that are MEZ in the values can therefore be read off neither the label nor a year per station; the library returns every plain MEZ period as written except the blocks below and those of the second source (the notes on GH-3776 below), which settle part of the months of Regensburg-Oberhub and Stötten ([#3029](https://github.com/earthobservations/wetterdienst/issues/3029)). Against the mean of the 8 nearest stations labelled UTC or plain MEZ (2026-10-23) Regensburg is at lag -1 in 1986-06 to 1987-11 and at lag 0 in 1987-12 to 1988-01 and from 1988-04 (August aside), as ISD has it, but at lag 0 in 1985-04 to 1985-08 where ISD has MEZ, and Stötten is at lag 0 in 1983 and 1984 and at lag +1 from 1985-04 to 1986-12, which fits ISD (MEZ to 1985-04-14, UTC from 1985-07-16) only if those neighbours are MEZ all the time; they are plain MEZ stations whose own clock is not known, ISD ends in 1992 (none for 1993 and 1994), and before 1980 the days are not told apart, so no list of timestamps is made for them. Scan of the 160 stations with a plain MEZ period (read 2026-11-03, key-less DWD open data and NOAA ISD, minute-00 reports, a twin within 6 km): 111 have a twin, 39,827 station-months, of which 22,949 have fewer than 300 compared hours (ISD has hourly reports from 1973, mostly from 1986, and three-hourly SYNOP reports of about 60 West German stations from 1955). A month is told apart when at one lag at least 85 % of its hours equal ISD and at each other lag fewer than 30 %: 6,021 months at 81 stations are at lag 0 (UTC: 724 in 1980-84, 2,851 in 1985-89, 2,285 in 1990-94, 161 from 1995), 141 at 10 stations at lag -1 (Nürnberg 34, Regensburg 60, Stötten 20, Diepholz 16, Lübeck-Blankensee 4, Bremen 3, Frankfurt/Main 1, Trier-Petrisberg 1, Großer Arber 1, Bad Hersfeld 1) and none at lag +1; 41 months at 6 stations are between 50 and 85 % at lag -1 (among them Bad Hersfeld 18, Stötten 13, Regensburg 7). Day by day, the new blocks at lag -1 that equal ISD are whole UTC days timestamped 01 to 24 (the 24 as 00 of the next day) that begin and end on a day boundary (the timestamps next to them are at lag 0, or equal no ISD report): Nürnberg 03668 from the timestamp 1986-01-01 01 to the timestamp 1988-11-01 00, i.e. the UTC days 1986-01-01 to 1988-10-31 (at the start the moved row, -6.6 °C, the report of 00 UTC in ISD, lands on the timestamp 00 of 1986-01-01, which holds -7.0 °C that equals no ISD report at any lag: inside a block of `MEZ_BY_COMPARISON` the moved row is kept and the one it lands on is dropped, by the maintainer's decision of 2026-11-03, where everywhere else the row that was not moved is kept; at Frankfurt, Trier and Bremen both rows are equal, at Diepholz the humidity of 1995-01-31 23 is 72, the moved row, where it was 68 before) (24,212 of 24,435 hours equal ISD 107630 at lag -1, 99.1 %, against 1,892 at lag 0, 7.7 %; ISD has no report of 23 UTC on 1988-10-31, so the last timestamp is the 24 of the day by the pattern of the other blocks; relative humidity within 3 % in 98.9 % against 56.9 %; the days vote for lag -1 against the mean of the nearest UTC stations in 529 of 730 days of 1986 and 1987 and in 224 of 305 days of 1988-01 to 10, for lag 0 in 256 of 426 days from 1988-11 to 1989-12), Frankfurt/Main 01420 from the timestamp 1990-05-01 01 to the timestamp 1990-06-01 00 (734 of 743 hours, 98.8 %, against 21 at lag 0; neighbours 21 of 31 days at lag -1 against 10 at lag 0, where 57 of the 89 days of 1990-02 to 04 are at lag 0), Trier-Petrisberg 05100 from the timestamp 1989-08-01 01 to the timestamp 1989-09-01 00 (715 of 722 hours, 99.0 %, against 25 at lag 0; neighbours 28 of 31 days at lag -1 against 3 at lag 0). Relative humidity has the same clock (within 3 % of the ISD value computed from the temperature and the dew point at lag -1: Frankfurt 98.4 %, Trier 96.3 %, at lag 0 42.4 % and 44.5 %). The library shifts these three blocks by -1 h like Diepholz, both parameters, flagged `zone:mez` (`MEZ_BY_COMPARISON` in download.py), and a fourth, Bremen 00691 from the timestamp 1990-11-01 01 to the timestamp 1991-03-01 00, which is below the 98.8 to 99.1 % of the other three and was shifted by the maintainer's decision of 2026-11-03 on the other measures: 2,491 of 2,825 hours equal ISD 102240 at lag -1 (88.2 %), against 296 at lag 0 (10.5 %); mean absolute difference 0.028 K against 0.447 K, 93.5 % within 0.15 K; relative humidity within 3 % in 98.7 % (lag 0: 71.9 %); the days vote 77 of 120 for lag -1 against 30 at lag 0, where 180 of the 304 days of 1990-01 to 10 are at lag 0. One block is left as written: Lübeck-Blankensee 03086 from the timestamp 1985-08-01 01 to the timestamp 1986-01-01 00 (2,631 of 3,331 hours, 79.0 %, against 465 at lag 0, 14.0 %; 1985-11 only 41.8 %; the days vote 93 of 153 for lag -1 against 58 of 153 of 1985-03 to 07), by the maintainer's decision. By the mean absolute difference, over all months with at least 300 compared hours (16,878, the identity classes above included), a lag decides when its value is at most 2/3 of the others and 0.15 K below them: 10,365 months at lag 0, 924 at 41 stations at lag -1 (1973-75 at Bremen, Freiburg, Norderney, Osnabrück, Salzuflen, Lüchow; 1979-81 at Bad Hersfeld, Ingolstadt-Manching, Landsberg, Kaufbeuren; Berlin-Tempelhof 1953-63 and 1981-85, Stuttgart-Hohenheim 1951-60), 8 at lag +1, 5,581 undecided; ISD has stretches an hour off by itself (the wind of Celle and Bückeburg above), so this is not taken as the clock of the values. Against the mean of up to 8 nearest stations that are UTC (label UTC, MEZ (MD) shifted, or a plain MEZ month with at least 90 % of its hours equal at lag 0; first differences, correlation by lag; 21,229 station-months at 121 stations, 7,729 where the best lag leads by 0.05) the best lag is -1 in 2,257 of 2,544 months of 1951-72 (26 stations; the references there are the MEZ (MD) stations, which ISD can check only from 1976, when its East German files begin), 953 of 1,658 of 1973-85, 155 of 2,358 of 1986-92 and 150 of 1,169 of 1993-2004; in the months ISD told apart the check gives the same lag in 1,651 of 1,818 (90.8 %). That would make the plain MEZ label real at many West German stations before 1986, but for 1951-72 it rests on this one check and its references are few: the second source of [#3776](https://github.com/earthobservations/wetterdienst/issues/3776) (the notes below) puts 85 % of the West station-years of 1951-72 at UTC, and nothing of that check is shifted. The 38 stations of the neighbour scan (those with a month it tells apart) that have no strong lag-0 month against ISD are decided by it alone; Jena (Sternwarte) 02444 (52 of 62 months at lag -1), Mallersdorf-Pfaffenberg-Oberlindhart 03147 (57 of 68), Rottenburg-Kiebingen 04294 (37 of 53), Aulendorf-Haslach 07135 (20 of 32) and Lahr 02812 (1995-01 to 1996-03: 12 of 13; ISD 108050 agrees in 10 months by the mean absolute difference) lean to lag -1 on that check and are returned as written. In many other station-years (about 40 stations in at least one year) no ISD series agrees with the values at any lag (a different observation system), so those periods are unverified.

  Source time zone: per station and period in Metadaten\_Parameter: UTC (e.g. 01048 from 1991-11-19, 01975 from 1995-09-01); a plain 'MEZ' (UTC+1, no DST) period (160 stations, analog Thermohygrograph; observed against ISD: UTC in 6,021 of the months it tells apart (81 of the 111 stations with a twin), e.g. 01975 in 1990 to 1992, but MEZ in 141 months at 10 stations, at Diepholz from 1995-02-01 to 1996-05-31, at Nürnberg from 1986-01-01 to 1988-10-31, Frankfurt/Main in 1990-05, Trier-Petrisberg in 1989-08 and Bremen 1990-11 to 1991-02, which the library shifts, and at Regensburg-Oberhub and Stötten in 1983 and Lübeck-Blankensee 1985-08 to 1985-12, which the comparison with ISD alone did not settle (the months a second source confirms are shifted, below); the analog months that two methods both find in MEZ (ISD offset fit and diurnal phase, 808 station-months at 26 stations, 1955 to 1997, [#3776](https://github.com/earthobservations/wetterdienst/issues/3776)) are shifted too, flagged `zone:mez` (`zone:mez-1973-75` for the batch of 1973 to 1975). Verified: partly.

  Source: Metadaten\_Parameter\_tu\_stunde\_01048.txt: "1048;20010401;20260418;...;TT\_TU;...generiert aus SYNOP-Meldungen (nach dem 01.04.2001);Stundenwerte in UTC" (de: hourly values in UTC) and Metadaten\_Parameter\_tu\_stunde\_01975.txt: "1975;19490101;19950831;Hamburg-Fuhlsbüttel;TT\_TU;...(Thermohygrograph);Stundenwerte in MEZ" and "1975;19950901;20010401;...;Stundenwerte in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/historical/stundenwerte_TU_01975_19490101_20251231_hist.zip; reference time from the urban sibling: "Hourly air temperature and humidity are given following the SYNOP conventions. The hour x corresponds to the measurement from 10min before, (e.g., at UTC 11, the mean value of the 1 minute interval ending UTC 10:50 is given)." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/air_temperature/recent/DESCRIPTION_obsgermany_climate_urban_hourly_tu_recent_en.pdf. The dataset PDF states no time zone. Data: 2025-04..2026-10 TT\_TU(HH) == TT\_10(HH-10min) in 100% of 13197 hours.

  Measured on 2026-11-09 at six stations, as in the note of dew\_point, moisture and pressure: TT\_TU equals TT\_10 at the timestamp minus 10 min in 99.96 % of 984,505 hours from 2001-04 to 2019 and 100 % of 357,984 from 2020 (within 0.05 K), RF\_TU equals RF\_10 within 0.5 % in 87.6 % of 984,563 and 99.1 % of 357,825; in 1991 to 2001-03 at the timestamp minus 30 min (TT\_TU 98.2 % of 371,372, RF\_TU 97.2 %). Not declared (GH-3134): the UTC periods are a reading at the timestamp minus 10 min (above, 99.96 %, and the urban sibling's sentence), but the analog plain MEZ periods (160 stations, Thermohygrograph) are chart values that equal ISD's reading in about 20 % of the hours even at the right lag (the time reference of this page for hourly temperature\_air), with a recorder lag of about 0.4 h at some stations, so the position of the whole dataset is not one answer and TT\_TU and RF\_TU stay `null` at both levels.

  Rows: UTC periods; analog MEZ periods.

  In full: differs (UTC periods: instant, the SYNOP convention that the value of hour HH is the reading at HH-10 min UTC; analog MEZ periods: not stated).

#### precipitation

- **observation/hourly (precipitation)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: UTC (every period of all 1494 stations, per Metadaten\_Parameter; e.g. 01048 from 1995-09-01). Verified: partly.

  In full: differs (end: R1, found by comparing the data: the sum of the six RWS\_10 of the hour that ends 10 min before the timestamp from 2001-04 and 30 min before it earlier, 98.6 % of 979,150 hours from 2001-04 to 2019 and 98.0 % of 359,566 from 2020, see the note; RS\_IND differs by period; WRTR not stated)

  Source: every period of the Metadaten\_Parameter files of all 1494 historical zips reads 'in UTC' (or '01,02,04,...,23 UTC=1h Bezugszeitraum'); Metadaten\_Parameter\_rr\_stunde\_01048.txt: "19950901;20010331;R1;stdl. Niederschlagshoehe;in UTC" and "20010401;20260419;R1;stdl. Niederschlagshoehe;in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/precipitation/historical/stundenwerte_RR_01048_19950901_20251231_hist.zip. Reference time not stated in the documents read (the dataset description says 'time series, hourly sum').

  Measured on 2026-11-09 against the same station's 10 minute series (opendata.dwd.de, the library's values without unit conversion) at six stations: Dresden-Klotzsche 01048, Hamburg-Fuhlsbüttel 01975, Potsdam 03987, Frankfurt/Main 01420, Stuttgart-Echterdingen 04931 and Bremen 00691, in three spans: 1991 to 2001-03-31, 2001-04-01 to 2019 and 2020 to 2026-11 (the 10 minute data begin in 1991 to 1995; its timestamps before 2000 are the library's, MEZ shifted to UTC). R1 equals the sum of the six RWS\_10 timestamps that end 10 min before the timestamp (within 0.05 mm, the resolution of R1): 98.6 % of 979,150 hours from 2001-04 to 2019 (87.5 % of the 108,985 hours with rain) and 98.0 % of 359,566 from 2020 (83.3 % of 43,506), against 93 % for the window that ends 20 min before, which is the dry hours; in 1991 to 2001-03 the window ends 30 min before the timestamp (99.7 % of 266,035 hours, 97.2 % of 27,652 with rain). The timestamp is therefore the end of the hour, as for the derived radiation (`end`). RS\_IND (the precipitation index) follows the same window from 2001-04 (99.4 % of 937,902 hours to 2019, 99.9 % of 359,386 from 2020) but not before (80.8 % of 266,031 at its best shift), so it differs by period and is not declared; WRTR (the form) has no 10 minute counterpart and is not declared. The script is described in the pull request of GH-3134 (PR 7).

  Rows: R1; RS\_IND; WRTR.

#### solar

- **observation/hourly (solar)**: Library: MESS\_DATUM 'YYYYMMDDHH:MM' parsed as UTC and rounded to the nearest hour, :30 up (src/wetterdienst/provider/dwd/observation/parser.py); of two rows of a station that round to the same hour the one whose raw end is nearer the hour is kept (the earlier on a tie) and the other is dropped, and the dropped rows of the request's window are in one logged warning for each station, [#3938](https://github.com/earthobservations/wetterdienst/issues/3938); true\_local\_time\_offset kept as minutes between the two timestamps (parser.py).

  Source time zone: not stated (observed: UTC, the ZENIT of the timestamp is the solar zenith angle at the timestamp minus 30 minutes, see the note). Verified: partly.

  Source: "MESS\_DATUM reference date VARCHAR2 YYYYMMDDHH24:mm"; "MESS\_DATUM\_WOZ local true solar time"; "ZENIT \[\\solar zenith angle at mid of interval" -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/solar/DESCRIPTION_obsgermany_climate_hourly_solar_en.pdf (no time zone stated).

  Measured on 2026-11-09 with the raw MESS\_DATUM (the minute of the timestamp, which the library rounds to the hour and which varies by station and date, with the modes :01 at Dresden, :04 at Potsdam, :16 to :26 at Hamburg and :22 at Frankfurt: the timestamp the library returns lies up to 19, 22, 30 and 30 min from the end of the hour, and 35 %, 40 %, 81 % and 92 % of the hours are more than 10 min away; the column true\_local\_time\_offset is the minutes from the raw timestamp to MESS\_DATUM\_WOZ, 60 minus the raw minute at these stations (58 for :02, 34 for :26), and is not the rounding itself; where two source hours round to the same hour one is dropped, the nearer kept, [#3938](https://github.com/earthobservations/wetterdienst/issues/3938)): (1) the hour is the 60 min that end at the raw timestamp: the sum of the 10 minute GS\_10 over (T-60, T] differs from FG\_LBERG by 0.8 to 2.0 J/cm² on average (6,000 sampled daylight hours per span, Dresden, Hamburg, Potsdam, Frankfurt, 2001-04 to 2026), against 3.6 to 4.7 J/cm² if the window is moved by 5 minutes either way, and SD\_LBERG against SD\_10 by 0.4 to 0.9 min against 1.1 to 1.7 (but at Dresden and Potsdam in 2020 to 2026 the best window of SD\_LBERG ends 10 min before the raw timestamp: 0.69 and 0.78 min at -10 against 1.60 and 1.71 at the timestamp and 1.08 and 1.19 at 5 min; Hamburg and Frankfurt fit the timestamp, 0.92 and 0.89), so the hour ends at the timestamp within 10 min; FD\_LBERG against DS\_10 (5 to 9 J/cm²) and ATMO\_LBERG against LS\_10 (10 to 20 J/cm², 174 at Hamburg in 2001-04 to 2019) do not tell a window of 5 min from the next (the 10 minute series differs from the hourly one by more than the shift moves it), so they are not declared; before 2001-04 only Dresden and Potsdam have 10 minute data and Potsdam does not tell the windows apart (9.2 against 9.6 J/cm²); (2) ZENIT is the solar zenith angle at the middle of that hour, as the description says: the mean absolute difference between ZENIT and the angle computed for the raw timestamp minus 30 min is 0.05 degrees (0.06 at Dresden from 2000) in every 5-year span, from 1945 at Potsdam, 1995 at Dresden and 2005 at Hamburg to 2026 (400 hours sampled per span; Frankfurt from 2020: 0.04), against 1.4 to 1.8 degrees for the timestamp minus 15 or 45 min and 2.9 to 3.3 degrees for the timestamp itself, which also shows that MESS\_DATUM is in UTC. The zenith check does not need a 10 minute series, so it holds for every period the stations serve, the 1945 to 1995 part of Potsdam included: the timestamp is the end of the hour in all of them. The row is `partly`: the reference time follows from the quoted "Solar zenith angle at mid of interval" (the description of ZENIT, which the source gives and the model keeps) together with the measured angle, and the zone is not stated.

  Rows: FG\_LBERG, SD\_LBERG, ZENIT; FD\_LBERG, ATMO\_LBERG, MESS\_DATUM\_WOZ.

  In full: differs (end: FG\_LBERG, SD\_LBERG, ZENIT, found by comparing the data: the hour ends at the timestamp, the minute of MESS\_DATUM; FD\_LBERG, ATMO\_LBERG not stated; MESS\_DATUM\_WOZ not stated).

#### wind

- **observation/hourly (wind)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no correction for MEZ periods.

  Source time zone: per station and period in Metadaten\_Parameter: MEZ (368 of 453 stations carry MEZ periods) or UTC (observed: UTC also where the period says MEZ, in 2,409 of 2,523 station-years at 225 stations compared with NOAA ISD, and at Bückeburg and Celle in 1990, where NOAA ISD is an hour off, not the DWD timestamps; none is shown to be MEZ in the values). Verified: partly.

  In full: differs (periods generated from SYNOP reports, 1967 to 1991 in the eMD archive: the 10 minute mean at the full hour, 'keine Stundenmittel'; periods from analog registrations, MIRIAM and AMDA: hourly mean, 'Stundenmittel', whose position in the hour is not stated; measured with a 10 minute series, for F: the mean of the six FF\_10 of the hour that ends at the timestamp in 1991 to 2001-03 and 10 min before it from 2001-04, 96.1 % of 364,462 and 90.8 % of 981,752 hours, the analog and SYNOP periods before 1991 were not settled, see the note)

  Source: 368 of the 453 stations have a MEZ period in their Metadaten\_Parameter file, the newer periods read UTC, e.g. Artern: "198;19911107;20030831;Artern;F;Windgeschwindigkeit Messnetz 3;m/sec;Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus 10-Minutenmittel von automatischen Stationen der 1.Generation (MIRIAM/AFMS2), Richtungsangaben in 36-teiliger Windrose;Stundenwerte in MEZ" and "198;20030901;20260418;...;Winddaten (Stundenmittel, maximale Windspitze 23:51-23:50 UTC) generiert aus 10-Minutenmittel von automatischen Stationen der 2. Generation (AMDA), Richtungsangaben in 36-teiliger Windrose;Stundenwerte in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind/historical/stundenwerte_FF_00198_19610101_20251231_hist.zip.

  Observed against NOAA ISD (UTC), correlation of F with the ISD wind speed by lag in one or two years per station: highest at lag 0 almost everywhere, also inside MEZ periods, e.g. at Brocken 0.999, Erfurt-Bindersleben 0.998, Artern 0.997 and Berlin-Schönefeld 0.996 (East Germany, 1983 and 1991) and Bremen 0.978; only Bückeburg 00769 and Celle 00850 peak at lag -1, in 1979 to 1981 and 1988 to 1990 (1990: 0.971 against 0.927 at lag 0 for Bückeburg, 0.971 against 0.929 for Celle, about 1900 hours each; 1979: 0.975 against 0.914 and 0.976 against 0.909), and at lag 0 from 1993 (and in 1982 to 1987 and 1991 to 1992 on 50 to 140 hours a year). It is NOAA ISD that is an hour off there, not the DWD timestamps (read 2026-10-23, GH-3029): the hourly F of Celle correlates best with that of DWD Hannover 02014 at lag 0 in 1980, 1985, 1989, 1990 and 1995 alike (1990: 0.860 at lag -1, 0.871 at 0, 0.848 at +1; the same with Braunschweig 00662 and Soltau 04745), so the DWD series is not shifted in 1990 against its neighbours, and the peak of Bückeburg against the same four neighbours sits at lag 0 to +1 in 1980, 1985, 1989, 1990 and 1995 alike; ISD Celle and ISD Bückeburg against ISD Hannover peak at lag +1 in 1989 and 1990 (Celle 1990: 0.818 at +1 against 0.809 at 0; Bückeburg 1989: 0.775 against 0.749), while DWD Celle against ISD Hannover peaks at lag 0 (0.846 against 0.836 at -1). The MEZ label is therefore not applied. Scan of all stations with a plain MEZ wind period and an ISD twin within 4 km (read 2026-11-03: the years of the labelled periods for which an ISD file was at hand, every 3rd year from 1973 and all years of the air temperature scan for the stations in both, 2,523 station-years at 225 stations, r of `F` against the ISD speed at minute 00): lag 0 is best in 2,409 (95.5 %) and beats both others by at least 0.03 in 2,172; lag -1 is best in 85 and lag +1 in 29, by less than 0.12. Lag -1 wins in 1979 to 1981 and 1988 to 1990 at ISD's airfield stations (Ingolstadt-Manching, Bergen, Schleswig-Jagel, Idar-Oberstein, Rotenburg (Wümme), Celle, Bückeburg, Neuhausen ob Eck, Nordholz, Rheine-Bentlage, Kümmersbruck, Kaufbeuren, Laupheim, Roth, Helgoland, Landsberg 02829), the years in which ISD is an hour off at Celle and Bückeburg, and is read as ISD's there too; Landsberg has it in 1992 to 2003 as well (14 of 29 years sampled, r 0.76 to 0.85 only), which is not settled. Lag +1 wins at Zugspitze in 1986 to 1991 (0.995 against 0.872 at lag 0 in 1990) and at Hamburg-Fuhlsbüttel in 1952 to 1968 (17 of 43 years), which no MEZ explains and which is not settled either. No wind period is shifted. Reference time: the Artern eMD periods read "Winddaten (Stundenwerte als 10-Minutenmittel) generiert aus SYNOP-Meldungen" and the F remark "Im Zeitraum 01.04.1972 bis 31.10.1991 wurden die Werte der Windgeschwindigkeiten zur Stunde (keine Stundenmittel) in ganzen m/s erhoben"; the periods generated from analog registrations (e.g. Artern 1961 to 1966, Bremen to 1991) and from the MIRIAM and AMDA automatic stations read "Stundenmittel", with no position in the hour. The dataset description gives no zone.

  Measured on 2026-11-09 (the hourly wind F against the mean of the six FF\_10 that end at T+k, six stations, tolerance 0.05 m/s): in 1991 to 2001-03 the window ends at the timestamp (k = 0, 96.1 % of 364,462 hours, 32 % at k = -10), from 2001-04 it ends 10 min before it (k = -10, 90.8 % of 981,752 hours to 2019, 100 % of 358,498 from 2020, 37 % at k = 0). The direction D is not the mean of the 10 minute directions (56 % to 65 % equal DD\_10 within 0.5 degrees at its best shift). Before 1991 there is no 10 minute series, and ISD has the 10 minute mean at minute 00 only: the correlation of F with the mean of the ISD reports at T+k and T+k+1 hours is higher for k = -1 (the hour that ends at the timestamp) than for k = 0 in all seven station-years compared (Hamburg 1985 and 1990, Frankfurt 1976, 1985 and 1990, Stuttgart 1985 and 1990; by 0.005 to 0.011, as at Frankfurt in 1998, 0.9205 against 0.9131, where the 10 minute series puts the window at the timestamp), which fits an hour ending at the timestamp and does not tell it from one ending 10 min before. The East German SYNOP periods (10 minute mean at the full hour) could not be compared: ISD has no file for those stations in the years. The answer is that the hour of the Stundenmittel ends at the timestamp or 10 min before it where it could be measured, and that nothing was measured for the SYNOP periods, so the dataset stays unverified at its level, and F and D with it.

  Rows: SYNOP report periods, 1967 to 1991; analog, MIRIAM and AMDA periods; F, from 1991.

#### dew\_point, moisture, pressure

- **observation/hourly (dew\_point, moisture, pressure)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no MEZ period was found in the sample, so no correction is applied.

  Source time zone: UTC in the sampled Metadaten\_Parameter files (every 7th station; the others were not read). Verified: partly.

  In full: end (found by comparing the data: the value is a reading taken at or before the timestamp, at the timestamp minus 10 min from 2001-04 (99.96 % of 984,449 hours of TT to 2019, 100 % of 357,984 from 2020), at the timestamp minus 30 min from 1994 to 2001-03 (20 to 30 min in 1991-1993; pressure minus 20 min from 1995, not one offset in 1991-1994) and the SYNOP report of the timestamp hour before 1991 (NOAA ISD, 1976, 1985, 1990), so the timestamp ends the hour and the value is aggregation `instant`; see the note)

  Source: the Metadaten\_Parameter files of the zips of every 7th station of each of these datasets (44 to 103 files per dataset) name UTC for every period and none names MEZ -- e.g. https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/dew_point/historical/, .../moisture/historical/ and .../pressure/historical/. The dataset descriptions say 'hourly value, time series' (dew\_point, moisture: 'computed hourly value' for ABSF\_STD, VP\_STD and TF\_STD) and name no position (https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/moisture/DESCRIPTION_obsgermany_climate_hourly_moisture_en.pdf).

  Measured on 2026-11-09 against the same station's 10 minute series (opendata.dwd.de, the library's values without unit conversion) at six stations: Dresden-Klotzsche 01048, Hamburg-Fuhlsbüttel 01975, Potsdam 03987, Frankfurt/Main 01420, Stuttgart-Echterdingen 04931 and Bremen 00691, in three spans: 1991 to 2001-03-31, 2001-04-01 to 2019 and 2020 to 2026-11 (the 10 minute data begin in 1991 to 1995; its timestamps before 2000 are the library's, MEZ shifted to UTC). The timestamp's value is a reading, the 10 minute value of the timestamp minus 10 min: TT (dew\_point TT, moisture TT\_STD, TT\_TU of temperature\_air alike) equals TT\_10 in 99.96 % of 984,449 hours from 2001-04 to 2019 and 100 % of 357,984 from 2020 (within 0.05 K; 24.6 % and 21.8 % at the window 20 min before), TD and TD\_STD equal TD\_10 in 96.8 % of 943,448 and 100 % of 357,825, P\_STD and P0 equal PP\_10 in 99.97 % of 984,288 and 100 % of 355,974 (P0: 984,116 of 984,434 and 360,208 of 360,208), RF\_STD equals RF\_10 within 0.5 % in 93.0 % of 984,363 and 100 % of 355,865 (the hourly humidity is rounded); in 1991 to 2001-03 the same reading is the 10 minute value of the timestamp minus 30 min from 1994 (TT 99.8 % to 99.95 % in each year 1994 to 2000; over 1991 to 2001-03 TT 95.2 % of 370,649, TD 94.3 %, RF 77.8 %) and, for the pressure, minus 20 min from 1995 (P0 95.6 % in 1995, 99.8 % or more after; over 1991 to 2001-03 83.2 % of 367,363); in 1991-1993 the temperature is at minus 20 min at Dresden (77 % to 80 %) and at Potsdam in 1992 (2,232 of 2,233) and at best 38 % at Frankfurt in 1993, P0 holds in 22 % to 61 % in 1991-1994 and equals PP\_10 at the timestamp at Potsdam in 1992 (2,231 of 2,231), so the offset to the timestamp is not the same in every span, and not one number in 1991-1994, while the value is one 10 minute value (an independent ISD check of 1997 and 1998 at Frankfurt and Bremen has the reading about 30 min before the timestamp and puts the library's MEZ-shifted 10 minute timestamps right to within about 5 min); the computed ABSF\_STD, VP\_STD and TF\_STD follow from the TT\_STD, RF\_STD and P\_STD of the same row (100 %, 100 % and 99.2 % of 70,109 hours of 2012 to 2019 at Hamburg, 100 %, 100 % and 98.6 % of 70,110 at Potsdam, within 0.15 g/m³, 0.15 hPa and 0.2 K, against 36 % to 51 % for the inputs of the row an hour earlier or later), and the sea level pressure P follows from P0 and TT of the same row (the residual of P/P0 against TT is 1/17 of that for the neighbouring rows). Before 1991, NOAA ISD's minute-00 reports equal the timestamp's values at the timestamp hour (TT, TD, sea level pressure P of Hamburg, Frankfurt and Stuttgart in 1976, 1985 and 1990: 95.2 % to 99.8 % of 2,700 to 8,600 hours (88.3 % for TT and TD at Frankfurt in 1990), against at most 58 % for the neighbouring hours), so the value is a reading in every span, and the reading is taken at or before the timestamp: 10 min from 2001-04, 30 min from 1994 (pressure 20 min from 1995) to 2001-03 and not one offset in 1991-1993 (pressure 1991-1994) (the 10 minute series before 2001 is the library's, MEZ shifted), at the report of the timestamp hour before 1991 (which is the SYNOP report at that hour, whose own reading precedes it). A reading taken before the timestamp is not `instant` (the timestamp is not when it was observed): the timestamp is the end of the hour the row stands for, so the dataset is `end` and the parameters TT, TD, TT\_STD, TD\_STD, RF\_STD, P\_STD, P0 and P declare aggregation `instant` (the maintainer's decision of 2026-11-10, GH-3134); the descriptions say when the reading was taken. The computed ABSF\_STD, VP\_STD and TF\_STD are not declared. The urban hourly sheets say the same of their timestamp, below. The ISD files are `https://www.ncei.noaa.gov/pub/data/noaa/YYYY/USAF-99999-YYYY.gz` (101470, 106370, 107380).

  Rows: from 2001-04; 1994 to 2001-03; 1991 to 1993; before 1991.

#### wind\_extreme

- **observation/hourly (wind\_extreme)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no MEZ period was found in the sample, so no correction is applied.

  Source time zone: UTC in the sampled Metadaten\_Parameter files (every 7th station; the others were not read). Verified: partly.

  In full: not stated (found by comparing the data: the maximum of the six FX\_10 that end 10 min before the timestamp, 99.96 % of 982,619 hours from 2001-04 to 2019 and 99.99 % of 358,492 from 2020, and about 20 min before in 1991 to 2001-03 (93.2 % of 17,282; not one offset before 1995 for FF); NOAA ISD holds the gust of the hour in 118 of 8,655 hours at Frankfurt in 1990 (115 equal) and in none of the other years compared, so nothing settles the years from 1970 to 1990; see the note)

  Source: the Metadaten\_Parameter files of the zips of every 7th station name UTC for every period and none names MEZ -- e.g. https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/extreme_wind/historical/. The dataset description says 'time series, hourly maximum' and names no position (https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/extreme_wind/DESCRIPTION_obsgermany_climate_hourly_extreme_wind_en.pdf).

  Measured on 2026-11-09 against the same station's 10 minute series (opendata.dwd.de, the library's values without unit conversion) at six stations: Dresden-Klotzsche 01048, Hamburg-Fuhlsbüttel 01975, Potsdam 03987, Frankfurt/Main 01420, Stuttgart-Echterdingen 04931 and Bremen 00691, in three spans: 1991 to 2001-03-31, 2001-04-01 to 2019 and 2020 to 2026-11 (the 10 minute data begin in 1991 to 1995; its timestamps before 2000 are the library's, MEZ shifted to UTC). FX\_911 equals the maximum of the six FX\_10 that end at the timestamp minus 10 min within 0.5 m/s (the hourly gust is rounded) in 99.96 % of 982,619 hours from 2001-04 to 2019 and 99.99 % of 358,492 from 2020 (85 % to 87 % at the neighbouring window), and at the timestamp minus 20 min in 1991 to 2001-03 (93.2 % of 17,282). The gust is served from 1970-04. Before 1991 there is no 10 minute series, and NOAA ISD (minute-00 reports of Hamburg 101470, Frankfurt 106370 and Stuttgart 107380, 1960, 1966, 1976, 1985, 1990) carries the gust (OC1) in 118 of 8,655 hours of Frankfurt 1990 (115 equal within 0.5 m/s) and in too few hours of the other years to compare, so the position of the gust is measured from 1991 only and the dataset stays unverified (the decision of 2026-11-10: declared `end` only if ISD confirms it).

#### wind\_synoptic

- **observation/hourly (wind\_synoptic)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no MEZ period was found in the sample, so no correction is applied.

  Source time zone: UTC in the sampled Metadaten\_Parameter files (every 7th station; the others were not read). Verified: partly.

  In full: end (found by comparing the data: FF and DD are the 10 minute values of the timestamp minus 10 min from 2001-04 (99.96 % of 984,041 hours of FF to 2019, 100 % of 358,795 from 2020) and of the timestamp minus 20 min from 1995 to 2001-03 (not one offset in 1991-1994), and equal the report of the timestamp hour in NOAA ISD where ISD holds DWD's report (1950 to 1990 at Hamburg and Frankfurt, 1966 to 1990 at Stuttgart; identical in 1950, 1955 and 1959, FF within 0.5 m/s in 95.6 % to 100 % of 2,500 to 8,800 hours in 1960 to 1990); the 10 minute mean ends before the timestamp; see the note)

  Source: the Metadaten\_Parameter files of the zips of every 7th station name UTC for every period and none names MEZ -- e.g. https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind_synop/historical/. Wind\_synoptic (wind\_speed\_mean\_last\_10min = FF, wind\_direction = DD): Metadaten\_Parameter\_f\_stunde\_00011.txt "FF;10-Min-Mittel der Windgeschwindigkeit;m/sec;Daten aus SYNOP-Meldungen ...;in UTC" (de: 10-minute mean of the wind speed, data from SYNOP reports); neither it nor the dataset PDF ('time series, hourly value') says where the 10 minutes sit relative to the timestamp.

  Measured on 2026-11-09 against the same station's 10 minute series (opendata.dwd.de, the library's values without unit conversion) at six stations: Dresden-Klotzsche 01048, Hamburg-Fuhlsbüttel 01975, Potsdam 03987, Frankfurt/Main 01420, Stuttgart-Echterdingen 04931 and Bremen 00691, in three spans: 1991 to 2001-03-31, 2001-04-01 to 2019 and 2020 to 2026-11 (the 10 minute data begin in 1991 to 1995; its timestamps before 2000 are the library's, MEZ shifted to UTC). FF equals FF\_10 at the timestamp minus 10 min within 0.5 m/s (the hourly value is rounded) in 99.96 % of 984,041 hours from 2001-04 to 2019 and 100 % of 358,795 from 2020 (74 % to 76 % at the window 20 min before), DD equals DD\_10 within 0.5 degrees in 98.1 % of 979,749 and 99.5 % of 358,395; from 1995 to 2001-03 the same relation holds at the timestamp minus 20 min (FF 95.6 % in 1995, 99.9 % after; over 1991 to 2001-03 FF 92.4 % of 368,888, DD 89.0 % of 359,216), and in 1991-1994 FF at minus 20 min is 33.6 %, 57.0 %, 67.8 % and 82.9 %, so it is not one offset. Before 1991 (the dataset is served from 1949): in 1950, 1955 and 1959 the ISD file is DWD's report itself, identical at Hamburg 1950 and 1955 (mean absolute difference 0.00 m/s, r 1.0) and at Frankfurt 1955 and 1959 (0.1 and 0.007), and Frankfurt 1950 is an independent USAF record that fits at a shift of 0.0 h (r 0.92); FF equals NOAA ISD's minute-00 wind speed of the timestamp hour (the SYNOP 10 minute mean) within 0.5 m/s in 99.0 % to 99.3 % of 2,575 to 2,723 hours at Hamburg in 1960 and 1966, 99.7 % and 100 % of 8,784 and 8,760 at Frankfurt in 1960 and 1966, 100 % of 8,760 at Stuttgart in 1966, 99.6 % to 99.8 % of 2,761 to 8,734 in 1976 and 1985 at all three, and 99.8 % and 95.6 % of 8,557 and 8,655 in 1990 at Hamburg and Frankfurt (99.8 % at Stuttgart), against at most 60 % at the neighbouring hours; DD within 5 degrees in 98.6 % to 100 % (90.5 % at Frankfurt in 1990; 42.8 % at Frankfurt in 1960 is coding, ISD gives 16 compass points, and within 12 degrees the match is 99.8 %). Stuttgart before 1966 does not match, and that is the source, not the timestamp: ISD 107380 for 1950 to 1960 is a USAF SAO record (EDDS, 48.683/9.217), not DWD's report, and DWD's mast stood about 2 km away until 1965, so the values are independent; a fractional fit puts DWD's FF 0.5 h (1955 to 1960) to 0.8 h (1950) before the USAF timestamp; from 1966 the ISD file is DWD's own report and matches 100 %. The 10 minute mean is the SYNOP report's, which ends before the timestamp: 10 min from 2001-04 and 20 min from 1995 to 2001-03 by the 10 minute series (not one offset in 1991-1994), and the report of the timestamp hour before 1991. The identities with ISD tie the timestamp to the report hour; they do not show where the 10 minutes sit before 1991, which comes from the SYNOP rule that the mean is that of the 10 minutes before the report. The timestamp is therefore the end of the 10 minutes the value is the mean of, `end`, as for the derived radiation.

#### cloud\_type, cloudiness, visibility, weather\_phenomena

- **observation/hourly (cloud\_type, cloudiness, visibility, weather\_phenomena)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no MEZ period was found in the sample, so no correction is applied.

  Source time zone: UTC in the sampled Metadaten\_Parameter files (every 7th station; the others were not read). Verified: partly.

  In full: not stated (found by comparing the data: the visibility V\_VV and the cloud cover V\_N equal the NOAA ISD report of the timestamp hour in 1976, 1985 and 1990, 98.6 % to 99.9 % of the hours at three stations, and are not comparable with ISD's half-hourly reports of 2015 and 2023; cloud\_type and weather\_phenomena were not compared)

  Source: the Metadaten\_Parameter files of the zips of every 7th station of each of these datasets (44 to 103 files per dataset) name UTC for every period and none names MEZ -- e.g. https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/cloudiness/historical/, .../cloud\_type/, .../visibility/ and .../weather\_phenomena/historical/. The dataset PDFs were not read for a reference time, except wind\_synop's. Wind\_synoptic (wind\_speed\_mean\_last\_10min = FF, wind\_direction = DD): Metadaten\_Parameter\_f\_stunde\_00011.txt "FF;10-Min-Mittel der Windgeschwindigkeit;m/sec;Daten aus SYNOP-Meldungen ...;in UTC" (de: 10-minute mean of the wind speed, data from SYNOP reports); neither it nor the dataset PDF ("time series, hourly value") says where the 10 minutes sit relative to the timestamp, so that is unverified.

  Compared with NOAA ISD's reports (minute 00, 2026-11-09): the hourly visibility V\_VV and cloud cover V\_N (not the layers of cloud\_type, not weather\_phenomena) equal ISD's VIS and GF1 total coverage of the timestamp hour in 98.6 % to 99.9 % of 2,700 to 8,700 hours of 1976, 1985 and 1990 at Hamburg, Frankfurt and Stuttgart (88.6 % for the visibility at Frankfurt in 1990), against at most 61 % for the neighbouring hours; ISD's reports of 2015 and 2023 are METAR at minute 20 and 50 and agree with the hourly values at no shift (at most 27 % of the visibility, METAR's coding differing from the SYNOP's), so the position of the present values is not settled and the datasets stay unverified.

#### sun

- **observation/hourly (sun)**: Library: Parsed as written and labelled UTC (src/wetterdienst/provider/dwd/observation/parser.py); a WOZ period is not shifted, as the true solar hour of a station is no whole hour from UTC (longitude over 15 plus the equation of time: about +35 min at Aachen, +20 at Hamburg, 0 at Görlitz, plus or minus 16 min over the year), but its rows carry `zone:woz` in `quality_flags` ([#2816](https://github.com/earthobservations/wetterdienst/issues/2816)). The periods are read per station from the Metadaten\_Parameter file of the same archive (download.py), not taken from one date: of the 636 historical archives (read 2026-10-15) 140 of the 528 stations with a WOZ period have their last one end on 2001-03-31, 172 have one that runs past it, to 2006 (249,640 station days), and some change between WOZ and UTC by the month (00769 in 2004). The deviation is confirmed against the timestamps of the sunshine profile, not against a second source of the duration: the midpoint of the sunshine of a June day is 12.0 to 12.15 at six stations from 6.1 E to 15.0 E in the WOZ periods (true solar noon) and follows the longitude gradient (12.15 to 12.93) in the UTC ones.

  Source time zone: per station and period in Metadaten\_Parameter: WOZ (local true solar time) for the older periods (528 of 636 stations; most end on 2001-03-31, those of 172 stations run on, to 2006), UTC for the SYNOP-based periods (the WOZ timestamps are returned unshifted and flagged `zone:woz`, [#2816](https://github.com/earthobservations/wetterdienst/issues/2816)). Verified: partly.

  In full: not stated (hourly sum; the window is not stated; found by comparing the data: the hour that ends 10 min before the timestamp from 2001-04, 98.4 % of 735,774 hours to 2019 and 100 % of 249,456 from 2020, and no common window before 2001-04, see the note)

  Source: Metadaten\_Parameter\_sd\_stunde\_00198.txt: "198;19580401;19921130;Artern;SD\_SO;stdl. Sonnenscheindauer;;Daten der Sonnenscheindauer (Stundensummen) aus analogen Registrierungen (Campbell-Stokes);Stundenwerte in WOZ" and "198;20010401;20220122;...;generiert aus stündlichen SYNOP-Meldungen (nach 01.04.2001);Stundenwerte in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/sun/historical/stundenwerte_SD_00198_19580401_20220122_hist.zip. 528 of the 636 stations have a WOZ period, 328 a UTC one. The dataset's description PDF was not read.

#### temperature\_soil

- **observation/hourly (temperature\_soil)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py). For a period whose source `Metadaten_Parameter` gives as the archive of the eMD ("Daten der Erdbodentemperatur aus dem Archiv des eMD": 408 period lines, 74 East German stations, up to 1991) the timestamp is MEZ, the fixed UTC+1, and is shifted by -1 h to UTC, per parameter (depth), the rows carrying `zone:mez` in `quality_flags` (GH-3029, download.py `_read_mez_md_spans`, parser.py, api.py `_tidy_up_df`). The rule is the source text, as the `Zusatz-Info` of these periods is only `Stundenwerte`; the other periods (the climate terms, the SYNOP bulletin, the MIRIAM automatic stations, the Potsdam secular station) are returned as written. Evidence (read 2026-10-23, all 491 historical archives): (1) the description says the terms are MEZ ('3,4 Terminwerte:01,07,13,19 MEZ und synoptische Haupttermine:01,04,07,10,13,16,19,22 MEZ'); (2) in the eMD periods of all 74 stations (605,757 station days) the timestamps are 01, 04, 07, 10, 13, 16, 19 and 22 only, never 00, 03, ..., 21, which are the synoptic main terms in UTC; the SYNOP periods of the same stations (from 2001-04-01) have all 24 hours and the subdaily files of the same stations hold the terms of those years at 00, 06, 12 and 18 UTC (01048: soil state EK\_TER, and the air temperature, which equals NOAA ISD at the same UTC hour, #2711); (3) the diurnal cycle of the soil temperature: for the 56 stations with an eMD and a SYNOP period, the time of the maximum of the 24 h harmonic (days of June to August with the four terms 01, 07, 13, 19, the mean of the four removes the harmonic's offset exactly) behind the maximum of the harmonic of the hourly air temperature of the same days (all 24 hours, UTC after the MEZ (MD) shift) is, with the timestamps as written, 1.4 h larger in the eMD periods than in the SYNOP periods (UTC) at 5 cm (median of the stations; quartiles 1.1 and 1.7 h; 53 of 56 above 0.5 h, none negative), 1.2 h at 10 cm and 1.1 h at 20 cm; a timestamp that is UTC would give 0, MEZ gives 1. The excess over 1 h at 5 cm is not explained (a different sensor and exposure in the eMD years is likely). No second source with soil temperature at the terms was found: NOAA ISD has none. The later period (1991-11-02 to 2004-12-31, 'Klimaterminen') has timestamps at 07, 14 and 21 (01048 in 1995) for terms the description gives as 07:30, 14:30 and 21:30 MEZ, which would be 06:30, 13:30 and 20:30 UTC; that was not compared and the timestamps are returned as written (unverified). The Potsdam secular station 03988 ('4 Termine: 01, 07, 13, 19 MOZ', 1949 to 2019, timestamps 01, 07, 13, 19) is returned as written too: its diurnal cycle (5 cm) is 1.8 to 1.9 h behind the air temperature in 1976 to 1990 and in 2001 to 2019 alike, where the eMD periods of the other stations show 1.9 h (median) with the timestamps as written and their SYNOP periods 0.6 h, so it sits where the eMD timestamps do, but MOZ is local mean time at 13.1 degrees east (UTC+0.9 h) and no whole hour, so it was not shifted.

  Source time zone: per station and period in Metadaten\_Parameter, by the source text (it has no zone column): MEZ (UTC+1, no DST) where the source is the eMD archive (74 East German stations, up to 1991: '01,07,13,19 MEZ und synoptische Haupttermine 01,04,...,22 MEZ'; observed: timestamps 01,04,...,22 only, a diurnal cycle about 1.4 h ahead of the SYNOP periods), shifted to UTC by the library; the later climate terms ('07, 14, 21 MOZ, ab 01.01.1987 um 07:30,14:30,21:30 MEZ') and the SYNOP periods (24 UTC hours) as written. Verified: partly.

  Source: Metadaten\_Parameter\_eb\_stunde\_01048.txt: "1048;19760409;19911031;Dresden-Klotzsche;V\_TE005;Temperatur im Erdboden in 5 cm Tiefe;°C;Daten der Erdbodentemperatur aus dem Archiv des eMD (EMDS) von 1951-1991 (3,4 Terminwerte:01,07,13,19 MEZ und synoptische Haupttermine:01,04,07,10,13,16,19,22 MEZ);Stundenwerte" and "1048;19911102;20041231;...;Erdbodentemperaturen an den drei Klimaterminen ( 07, 14, 21 MOZ, ab 01.01.1987 um 07:30,14:30,21:30 MEZ) ;Stundenwerte" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/soil_temperature/historical/stundenwerte_EB_01048_19760409_20251231_hist.zip.

#### urban\_temperature\_air

- **observation/hourly (urban\_temperature\_air)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: UTC. Verified: yes.

  Source: "Hourly air temperature and humidity are given following the SYNOP conventions. The hour x corresponds to the measurement from 10min before, (e.g., at UTC 11, the mean value of the 1 minute interval ending UTC 10:50 is given)." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/air_temperature/recent/DESCRIPTION_obsgermany_climate_urban_hourly_tu_recent_en.pdf The value is a reading taken 10 min before the timestamp, so the timestamp is not when it was observed: the position is `end` and the aggregation `instant` (it was declared `instant` until the maintainer's decision of 2026-11-10, GH-3134: a correction).

  In full: end (the reading 10 min before the timestamp, the 1 minute mean ending 10:50 at the timestamp 11; aggregation `instant`).

#### urban\_precipitation

- **observation/hourly (urban\_precipitation)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: UTC. Verified: yes.

  Source: "Hourly precipitation is given as sum of the six 10min intervals measured in the previous hour (e.g., at UTC 11, the sum of precipitation during UTC10-UTC11 is given)." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/precipitation/recent/DESCRIPTION_obsgermany_climate_urban_hourly_precipitation_recent_en.pdf

#### urban\_pressure

- **observation/hourly (urban\_pressure)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: UTC. Verified: yes.

  Source: "Hourly pressure at station height is given following the SYNOP conventions. The hour x corresponds to the measurement from 10min before, (e.g., at UTC 11, the value from UTC 10:50 is given)." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/pressure/recent/DESCRIPTION_obsgermany_climate_urban_hourly_pressure_recent_en.pdf (fetched 2026-11-10). The German sheet, https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/pressure/recent/BESCHREIBUNG_obsgermany_climate_urban_hourly_pressure_recent_de.pdf, says it for all pressure values, not for the station height only: "Stündliche Druckwerte sind entsprechend den SYNOP-Konventionen abgelegt. Dabei wird der Stunde x der Messwert von 10 min vorher zugeordnet (Beispiel: unter UTC 11 ist der Wert von UTC 10:50 abgelegt)." It lists LUFTDRUCK\_STATIONSHOEHE only as a column, and the file holds LUFTDRUCK\_NN as well, so the sentence covers it. The value is a reading taken 10 min before the timestamp, so the position is `end` and the aggregation `instant`, as for the air temperature. Confirmed against the 10-minute series (2026-11-10, Berlin-Alexanderplatz 00399, the network's only station; hourly 2015-08-20 to 2026-11-10, 10-minute 2015-07-01 to 2026-11-09, historical and recent files; equal within 0.05 hPa): LUFTDRUCK\_STATIONSHOEHE equals P0\_ST\_10 at the timestamp minus 10 min in 93,898 of 93,898 hours (36 % at lag 0, 37 % at -20 min), LUFTDRUCK\_NN equals PP\_ST\_10 ("momentaner Luftdruck Normal Null") at the timestamp minus 10 min in the same 93,898 of 93,898 hours (35 % at lag 0), every year from 2015 to 2026 at 100 %, and the air temperature, the control, equals TT\_ST\_10 at -10 min in 97,011 of 97,011 hours.

  In full: end (the reading 10 min before the timestamp, at the timestamp 11 the value of 10:50; aggregation `instant`).

#### urban\_temperature\_soil

- **observation/hourly (urban\_temperature\_soil)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: UTC. Verified: partly.

  In full: not stated (the sheet states the 1 minute mean ending 10 min before the timestamp, as for the air temperature; observed at the one station, Berlin-Alexanderplatz, the value timestamped H equals the 10-minute series' value of H:50, 50 min after the timestamp, see the note)

  Source: "Hourly soil temperature and humidity are given following the SYNOP conventions. The hour x corresponds to the measurement from 10min before, (e.g., at UTC 11, the mean value of the 1 minute interval ending UTC 10:50 is given)." -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/soil_temperature/recent/DESCRIPTION_obsgermany_climate_urban_hourly_soil_temperature_recent_en.pdf (fetched 2026-11-10; the German sheet says the same: "Dabei wird der Stunde x der Messwert von 10min vorher zugeordnet (Beispiel: unter UTC 11 ist das 1min-Mittel von UTC 10:50 abgelegt)"). The position stays `unverified` because the data contradict the sheet.

  Measured (2026-11-10, Berlin-Alexanderplatz 00399, the network's only station, hourly 2015-08-20 to 2026-11-10 against its 10-minute series 2015-07-01 to 2026-11-09, historical and recent files, TE\_ST\_01M\_10 to TE\_ST\_10M\_10, which are 10, 20, 50 and 100 cm, the instantaneous values "momentane Erdbodentemperatur"; the hourly 5 cm has no 10-minute counterpart): the hourly value timestamped H equals the 10-minute value timestamped H+50 min in 93,038 of 93,038 hours at each of the four depths (exact), every year from 2015 to 2026 at 100 %, and no other lag does (at H-10 min, where the sheet puts it, the values are within 0.05 K in 16 % of the hours at 10 cm, 24 % at 20 cm, 67 % at 50 cm and 93 % at 100 cm; at H+60 min 46 %, 68 %, 94 % and 98 %). The same comparison for the air temperature and the pressure of the same station gives the sheet's H-10 min exactly. So the soil timestamp is 60 min away from what the sheet says, and a reading after its timestamp is not covered by the maintainer's basis of 2026-11-10 (GH-3134, item 2): the position stays null, and the contradiction is to be raised with DWD (GH-3263). The descriptions of the five depths say so. GH-3939.

#### urban\_sun, urban\_wind

- **observation/hourly (urban\_sun, urban\_wind)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no shift.

  Source time zone: not stated. Verified: no.

  Source: Their DESCRIPTION PDFs (climate\_urban/hourly/\<dataset\>/recent/) were not fetched (throttling).

</details>

### Subdaily

| data | reference time |
| --- | --- |
| temperature\_air (1987 to 2001-03 and UTC periods) | instant: the reading of the timestamp's UTC hour (27 stations compared) |
| temperature\_air (12 West German stations, 1947 to 1986) | instant; found by comparing the data: read a little before the timestamp |
| temperature\_air (up to 1946 and East German 1964 to 1966) | not stated by DWD; found by comparing the data: the reading comes before the timestamp's hour |
| temperature\_air (other stations) | not stated by DWD; found by comparing the data: no common position within the hour |
| cloudiness, moisture, pressure, soil, visibility, wind | not stated by DWD: observation terms, with no common position within the hour |
| wind\_extreme (FX\_911\_3) | end: the highest gust of the last 3 hours, at 03, 09, 15 and 21 |
| wind\_extreme (FX\_911\_6) | end: the highest gust of the last 6 hours, at 00, 06, 12 and 18 |

<details>
<summary>Evidence</summary>

#### temperature\_air, 1987 to 2001-03 and UTC periods

- **observation/subdaily (temperature\_air)**: Library: MESS\_DATUM 'YYYYMMDDHH' parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py); no correction for MEZ/MOZ periods, which is right where the label is wrong, and unproven where it is real (below).

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-10-16, TT\_TER and RF\_TER of the subdaily zips against NOAA ISD, the key-less S3 bucket noaa-global-hourly-pds, minute-00 reports, nearest ISD station within 4 km; the DWD timestamp HH against ISD at HH+lag; a station-year is determinate at the lag where at least 85 % of the values are within 0.5 K, and 10 points more than at any other lag; a random sample of up to 10 station-years per label and era): UTC 1947-1972 6 of 6 and 1973-1990 10 of 10 at lag 0, UTC 2001+ 9 of 10; MEZ 1991-2000 9 of 10 at lag 0 (the 07/14/21 terms of 01048 for 1991-2001, labelled MEZ there, equal ISD at 07/14/21 UTC, MAE 0.02 K; the 00/06/12/18 terms of 1985, labelled UTC, equal ISD at the same UTC hour, MAE 0.004 K), MEZ 1973-1990 4 of 10 at lag 0 and none at lag -1, MEZ 1947-1972 none determinate (best lag 0 in 7 of 10), MEZ 2001+ 1 of 7 at lag 0, MEZ up to 1946 3 of 8 at lag -1 (5 indeterminate); MOZ 1947-1972 4 of 10 at lag -1 (the other 6 have lag -1 as their best), MOZ up to 1946 2 of 10 at lag -1 and 2 at lag -2, MOZ 1991-2000 (the East German periods from 1991-11-01) 1 of 2 at lag 0 (Carlsfeld 1992: 100 % within 0.5 K). Relative humidity (RF\_TER from ISD T and dew point, within 3 %, 8 station-years per cell): MEZ 1973-2000 10 of 16 determinate at lag 0 and none at another lag, MOZ 1947-1972 8 of 8 with best lag -1 but none determinate, UTC 2001+ 6 of 8 at lag 0. So at the stations of this sample the plain MEZ label of 1973 to 2000 is no whole-hour shift (a correction keyed on it would move values that are UTC already), and labels flip inside a station. The time zone audit (GH-2678, 516 station-years at 226 stations) found the same split. Second review ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05). Method: the ISD twin within 4 km of the DWD station (both ISD ids where ISD renumbered the station in 1991), its minute-00 reports from the public S3 bucket; the DWD timestamp is read at lag -1, 0 and +1 hours against ISD, and as an offset: delta, in hours from -3 to +1 in steps of 0.1, is where the mean absolute difference (MAE) between the DWD value and the linear interpolation of ISD's reports (at most 3 h apart) is smallest. Delta 0 is the timestamp hour read as UTC, -1 the MEZ hour, -lon/15 (-0.4 to -1.0 h at 6 to 15 degrees east) the local mean time hour; a negative delta means that the reading precedes the timestamp hour. 229 station-years were compared at 53 stations (2,676 station-months), and the stations are split here by what was measured, the share of their values that equal ISD's report of the timestamp hour, not by what DWD publishes. In 1987 to 2001-03-31 (labelled MEZ, in the East MOZ from 1991-11), 83 station-years at 41 stations could be judged: 54 station-years at 27 stations (Bamberg 00282, Berlin-Dahlem FU 00403, Braunlage 00656, Bremen 00691, Brocken 00722, Carlsfeld 00840, Chemnitz 00853, Diepholz 00963, Dresden-Klotzsche 01048, Fichtelberg 01358, Frankfurt/Main 01420, Freiburg 01443, Garmisch-Partenkirchen 01550, Görlitz 01684, Hamburg-Fuhlsbüttel 01975, Hannover 02014, Helgoland 02115, Hohenpeißenberg 02290, Leipzig/Halle 02932, Lindenberg 03015, Magdeburg 03126, Marienberg 03166, Marnitz 03196, Nürnberg 03668, Potsdam 03987, Trier-Petrisberg 05100, Ulm 05155) and Lahr from 1995 on have at least 90 % equal values (this row), 29 station-years at 13 stations and Lahr in 1989 less than 20 % (the fourth row), and none lies in between. For the first group the timestamp is the UTC hour and the value is ISD's report of that hour. West German, 41 station-years at 16 stations (472 station-months, 38,567 pairs at 07, 14 and 21 that exist at all three lags): 99 % of the values equal ISD's at lag 0 (100 % within 0.5 K, MAE 0.01 K) against 8 % at lag -1 and +1 (56 % and 54 % within 0.5 K), delta 0.0; East German stations labelled MEZ, 12 station-years at 11 stations (133 station-months, 11,413 pairs): 99 % equal at lag 0; East German periods labelled MOZ (Carlsfeld and Marnitz, 1992), 2 station-years (23 station-months, 1,806 pairs): 99 % equal. The description's '07:30, 14:30, 21:30 MEZ' (06:30, 13:30, 20:30 UTC, delta -0.5: MAE 0.28 to 0.44 K) does not describe the timestamp at these stations, whose ISD twins report every hour. Whether DWD publishes an hourly air temperature for the station today does not decide which group it is in: Berlin-Dahlem FU has one from 2002 only and its terms equal ISD's in 1990 (100 %), Lahr has one from 1995 and equals ISD from 1995 on but not in 1989, while Ulm (hourly from 1948) equals it in 1990 and 1992. In this sample, and not tested beyond it, the stations of the second group (13 of 41) had no hourly series in the years compared. Against the DWD hourly air temperature of 10 stations without an ISD twin the term of timestamp H equals the hourly value timestamped H (1987-2000: MAE 0.00 to 0.04 K at Mannheim 05906, Gießen 01639, Konstanz 02712, Soltau 04745, Göttingen 01691, Braunschweig 00662, Kaisheim 02488 and Möhrendorf 01279, 0.08 to 0.11 K at Mallersdorf-Pfaffenberg 03147, 0.16 to 0.22 K at Altomünster-Pipinsried 00142), so the term has the clock of the hourly archive (UTC where ISD tells it, [#3029](https://github.com/earthobservations/wetterdienst/issues/3029), [#3776](https://github.com/earthobservations/wetterdienst/issues/3776)), and that is no independent check of it. The five stretches in which the hourly air temperature is MEZ in the values (Diepholz 1995-02 to 1996-05, Nürnberg 1986-01 to 1988-11, Frankfurt/Main 1990-05, Trier-Petrisberg 1989-08, Bremen 1990-11 to 1991-03; the library shifts the hourly values) are no case for the terms: inside them the terms equal ISD at lag 0 in 97 to 100 % of the pairs (about 1,010 per hour at Nürnberg, 475 at Diepholz, 118 at Bremen, 31 at Frankfurt, 30 at Trier) and at lag -1 in 0 to 14 %, so the terms are not the hourly rows and need no shift there. The East German UTC periods (00, 06, 12, 18) at the 12 stations compared (Angermünde 00164, Brocken, Chemnitz, Cottbus 00880, Dresden-Klotzsche, Fichtelberg, Görlitz, Leipzig/Halle, Lindenberg, Magdeburg, Marnitz, Potsdam 03987): 1987 to 1990, 13 station-years (156 station-months, 17,997 pairs): 100 % equal at lag 0, delta 0.0; 1973 to 1986, 23 station-years (276 station-months, 29,582 pairs): 98 % within 0.5 K (MAE 0.14 K; 59 % equal, ISD being in whole degrees in 1976) against 55 % and 58 % at lag -1 and +1, delta between -0.3 and +0.4 h at every timestamp hour except Cottbus 1976 (+0.3 to +0.7) and 1984 (+1.0 at 00), whose ISD twins (0.8 to 1.5 km away) fit no lag well (best MAE 0.36 to 0.67 K); Dresden 1962 and 1970 (ISD every 3 hours): +0.2, -0.2, +0.2 and +0.1 h at 00, 06, 12 and 18. From 2001-04-01 (06, 12, 18 UTC): Lahr 2001-04 to 2002, 2 station-years (18 station-months, 1,389 pairs), and Frankfurt, Hamburg and Dresden 2003 (thinner ISD, 413 pairs): 100 % equal at lag 0, and the timestamps 07, 14, 21 of Lahr 2001-01 to 03 (268 pairs) are at lag 0 too, so the change of the term hours on 2001-04-01 changes nothing in the clock. This row is limited to the stations named; for the stations of the fourth row and for stations not measured nothing follows from it, and for the periods before 1987 see the next two rows.

  Source time zone: per station and period in Metadaten\_Parameter (UTC, MEZ, MOZ). The 27 stations compared whose terms equal ISD's report of the timestamp hour in every year compared from 1987 to 2001-03-31 (Lahr from 1995; named in the note), and the UTC periods: against NOAA ISD the timestamp is the UTC hour of the reading in the periods labelled MEZ, or MOZ in the East from 1991 to 1995 (99 % of the values equal ISD's at that hour, the description's 07:30 MEZ notwithstanding), and in the UTC periods (East German 1960-1990, from 2001-04-01). Verified: partly.

  In full: instant (observation term, 'Terminwert'; at these stations the reading of the timestamp's UTC hour)

  Source: Metadaten\_Parameter\_tu\_termin\_01048.txt: "1048;19910101;20010331;...;TT\_TER;...(3 Termine: um 07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ)...;Terminwerte in MEZ"; "1048;19600102;19901231;...synoptischen Haupttermine (00,06,12,18 UTC)...;Terminwerte in UTC"; "1048;19340101;19450228;...(3 Termine: 07, 14, 21 MOZ und Tageswerte);Terminwerte in MOZ"; "1048;20010401;20260418;...(3 Termine 06, 12, 18 UTC ...);Terminwerte in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/air_temperature/historical/terminwerte_TU_01048_19340101_20251231_hist.zip (the subdaily directories hold no description PDF).

#### temperature\_air, 12 West German stations, 1947 to 1986

- **observation/subdaily (temperature\_air)**: Library: As in the first row of temperature\_air: parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no correction.

  Source time zone: per station and period in Metadaten\_Parameter. The 12 West German stations compared, periods labelled MEZ from 1947 to 1986 (the description: '07, 14, 21 MOZ'; named in the note): the reading precedes the timestamp hour read as UTC by a fraction of an hour that changes with the year (median 0.1 to 0.4 h; 0.4 to 0.6 h in 1980, near local mean time, and 0.1 to 0.2 h in 1982 and 1984, near the UTC hour), no whole hour. Verified: partly.

  In full: instant (observation term, 'Terminwert'; the position inside the timestamp hour is not stated, found by comparing the data: a median of 0.1 to 0.4 h before it, single station-years from 1.5 h before to 0.5 h after)

  Source: the Metadaten\_Parameter of the first row, e.g. Frankfurt/Main: "1420;19490101;20010331;...;TT\_TER;...;Klimadaten aus Klimaroutine des DWD (3 Termine: um 07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK);Terminwerte in MEZ" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/air_temperature/historical/terminwerte_TU_01420_19350701_20251231_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05, method as in the first row; the 12 West German stations compared with periods labelled MEZ from 1947 to 1986: Bamberg 00282, Braunlage 00656, Bremen 00691, Frankfurt/Main 01420, Freiburg 01443, Garmisch-Partenkirchen 01550, Hamburg-Fuhlsbüttel 01975, Hannover 02014, Helgoland 02115, Hohenpeißenberg 02290, Lahr 02812 and Nürnberg 03668, whose terms equal ISD's report of the timestamp hour in 1987 to 2001-03, Lahr from 1995 on). Lag table, only the ISD years that report every hour (with a 3-hourly ISD each lag compares a different term: lag 0 only the 21, lag -1 only the 07, lag +1 only the 14): 1947-72, 9 station-years at 3 stations (108 station-months, 9,517 pairs): 67 %, 53 % and 42 % within 0.5 K at lag 0, -1 and +1 (MAE 0.54, 0.74 and 1.03 K, 9 % equal at lag 0); 1973-86, 25 station-years at 9 stations (300 station-months, 25,082 pairs): 80 %, 59 % and 47 % (MAE 0.36, 0.62 and 0.89 K, 27 % equal; ISD is in whole degrees up to the early 1980s). Offset, all ISD years (interpolated across the 3 hours where ISD is 3-hourly, which is why the extremes are less certain): median delta at 07, 14 and 21 of -0.4, -0.1 and -0.1 h in 1947-72 (33 station-years at 8 stations at 07; range -1.5 to +0.5 h, the -1.5 at Hamburg and Hannover in 1949, below) and -0.2 h at all three in 1973-86 (30 station-years at 12 stations at 07; range -0.7 to +0.3 h, except -1.7 h at 21 at Lahr 1984). It changes with the year: the medians over the stations at 07, 14 and 21 are -0.3, -0.1, +0.2 in 1950, -0.4, -0.3, +0.1 in 1955, -0.4, -0.2, -0.1 in 1958, -0.5, +0.1, -0.2 in 1960, -0.3, -0.2, -0.2 in 1962, -0.4, -0.1, -0.2 in 1965, -0.2, -0.1, -0.2 in 1970, -0.3, -0.3, -0.2 in 1976, **-0.4, -0.6, -0.5 in 1980** (7 stations; at Bremen, Frankfurt, Hamburg and Hannover -0.3 to -0.7 against -0.57 to -0.67 for local mean time), -0.2, -0.1, -0.2 in 1982, -0.2, -0.2, -0.2 in 1984 and 0.0 in 1986. The three hypotheses compared on the 110 station-year-hours of 12 stations with hourly ISD (38,507 pairs; 7.8 to 11.1 degrees east, so -lon/15 is -0.52 to -0.74 h): MAE 0.40 K for the UTC hour, 0.45 K for local mean time and 0.65 K for the MEZ hour; the UTC hour is the closest in 65, local mean time in 41 and MEZ in 4; the best delta rises with the longitude by 0.3 h per hour of -lon/15 where local mean time says 1, over a range of 0.2 h, which cannot settle it. So the timestamp is mixed: at the median closer to the UTC hour, near local mean time in some years (1980) and near the UTC hour in others (1982, 1984), and the MEZ hour is the closest in only 4 of the 110, so it is not the clock in general. Summer time (legal in 1980, 1982, 1984 and 1986) is in none of these years: the half-years Nov-Feb and May-Aug differ by -0.2 to +0.1 h (medians over the stations, each hour); before 1980 they differ by -0.2 to +0.5 h (no summer time). 1949, a year of legal summer time, has one difference of the size of an hour: Hamburg and Hannover read -0.5 to 0.0 h in Nov-Feb and -1.5 to -1.9 h in May-Aug at 07 and 14 (-0.9 h at 21), while Frankfurt and Hohenpeißenberg read -0.5 to +0.3 h in the same summer; summer time (UTC+2) is a candidate, the two stations that do not show it say it is not the whole story, and ISD's own clock there is not established. Not shifted.

#### temperature\_air, up to 1946 and East German 1964 to 1966

- **observation/subdaily (temperature\_air)**: Library: As in the first row of temperature\_air: parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no correction.

  Source time zone: per station and period in Metadaten\_Parameter. The stations compared up to 1946 (MEZ at Hamburg, Hannover, Hohenpeißenberg; MOZ at Frankfurt/Main up to 1948-12-31, Kahler Asten and Dresden) and the East German MOZ periods of 1964 to 1966 (Brocken, Görlitz, Magdeburg): up to 1946 the reading precedes the timestamp hour read as UTC by about 1 h (3-hourly ISD, one source); in 1964 to 1966 by 0.5 to 0.9 h at 14 and 21, as for local mean time (0.7 to 1.0 h), and by 1.2 h at 07. Verified: partly.

  In full: not stated (observation term, 'Terminwert'; found by comparing the data: the reading precedes the timestamp hour)

  Source: Metadaten\_Parameter\_tu\_termin\_01048.txt: "1048;19340101;19450228;...;TT\_TER;...;KLIDADIGI: Klimadaten nacherfasst (3 Termine: 07, 14, 21 MOZ und Tageswerte);Terminwerte in MOZ" and the Frankfurt/Main lines "1420;19350701;19481231;...;Terminwerte in MOZ", "1420;19490101;20010331;...;Terminwerte in MEZ" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/air_temperature/historical/terminwerte_TU_01048_19340101_20251231_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05, method as in the first row): (a) up to 1946, 07, 14, 21 labelled MEZ at Hamburg, Hannover and Hohenpeißenberg and MOZ at Frankfurt/Main, Kahler Asten and Dresden: ISD reports only every 3 hours (00, 03, ... 21 UTC) and, being military, is no copy of the climate readings (9 % to 10 % equal at the best lag), so the delta is read from an interpolation over 3 hours and the timestamp hours 07 and 21 fall on both sides of -1.0 h: MEZ, 6 station-years per hour (Hamburg 1938, 1941, 1943, Hannover 1938, 1943, Hohenpeißenberg 1938 and 1941; 1,583, 1,383 and 1,405 pairs at 07, 14, 21): median delta -1.2, -1.5 and -0.8 h, MAE at delta 0 1.11, 0.86 and 0.96 K against 0.36, 0.63 and 0.57 K at -1 h; MOZ at Frankfurt/Main (1938, 1941, 1943): -1.2, -1.2 and -0.5 h, at Dresden (1938, 1941): -1.8, -1.4 and -0.9 h; Nov-Feb and May-Aug of 1938, 1941 and 1943 alike (07: -0.8 to -1.8 against -1.1 to -2.1 h), in spite of the summer time of 1940 to 1945. (b) The clock then changes by about 1 h between the early 1940s and 1949 at the stations ISD covers: at Frankfurt/Main exactly where the label changes from MOZ to MEZ on 1949-01-01 (Oct-Dec 1948: -1.5, -1.3, -1.5 h; Jan-Mar 1949: -0.3, -0.4, -0.2 h), at Hamburg and Hannover (labelled MEZ from 1936 to 2001 in one period) somewhere between 1943 and 1949, where the one year 1949 is described with the previous row. (c) East German periods labelled MOZ in 1964 to 1966 (Brocken 1966, Görlitz 1966, Magdeburg 1964 and 1966; ISD every 3 hours; 1,114, 1,221 and 1,282 pairs at 07, 14, 21): median delta -1.2, -0.6 and -0.6 h (range -0.9 to -0.5 at 14 and -0.7 to -0.5 at 21) against -0.71, -1.0 and -0.77 h of local mean time at the three stations: as local mean time at 14 and 21 within 0.3 h, and an hour at 07, where the 3-hourly interpolation is least reliable. Nothing is shifted: the up-to-1946 offset of about 1 h rests on 3-hourly ISD alone (14 station-years at 6 stations, Kahler Asten fitting poorly with MAE 0.6 to 0.8 K), the date of the change is known at one station only, and the MEZ-labelled and the MOZ-labelled periods behave alike; the East German MOZ of 1964 to 1966 fits local mean time at 14 and 21 (not at 07), which has no fixed offset, so it is documented and not turned into a shift.

#### temperature\_air, other stations

- **observation/subdaily (temperature\_air)**: Library: As in the first row of temperature\_air: parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), no correction.

  Source time zone: per station and period in Metadaten\_Parameter. The stations compared whose terms do not equal ISD's report of the timestamp hour (13 stations in every year compared from 1987 to 2001-03, Lahr in 1989; at most 18 % equal; and eight stations compared only before 1987; named in the note): no clock is shown except at the secular station Potsdam 03988 (one period labelled MOZ from 1893 to 2019), which reads local mean time up to 1991-10 (0.3 to 1.0 h before the timestamp hour, local mean time 0.87 h) and about 07:30, 14:30, 21:30 MEZ from 1991-11 (0.2 to 0.5 h); at the others delta scatters (+0.1 to -2.4 h at 07, +0.3 to -2.6 h at 21) and is left unsettled; stations not measured are not covered. Verified: partly.

  In full: not stated (observation term, 'Terminwert'; observed at the stations compared: no common position inside the timestamp hour, from 2.6 h before it to 0.6 h after)

  Source: Metadaten\_Parameter\_tu\_termin\_03988.txt, the secular station Potsdam: one period "3988;18930101;20191231;Potsdam (Säkularstation);TT\_TER;...;Klimadaten der Säkularstation Potsdam und Hohenpeißenberg (3 ...);Terminwerte in MOZ" (the Metadaten of Neumünster 03537 label its terms MEZ from 1936 and those of Roth 04278 from 1951) -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/air_temperature/historical/terminwerte_TU_03988_18930101_20191231_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05, method as in the first row): the stations whose terms do not equal ISD's report of the timestamp hour, which are the stations measured and no statement about the others. In 1987 to 2001-03-31 they are 13 of the 41 stations judged, in every year compared (Bremervörde-Niederochtenhausen 00705, Eschbach 00706, Celle 00850, Fulda-Horas 01526, Heidelberg 02080, Kitzingen 02600, Neuhausen ob Eck 03518, Neumünster 03537, Potsdam secular station 03988, Rotenburg 04275, Roth 04278, Wangerooge 05344, Pirmasens 15951), and Lahr in 1989 (29 station-years): 1 to 17 % of the values equal ISD's (Celle 1990 6 % and Rotenburg 1990 17 %, with thin ISD of 1,840 and 1,348 reports; Heidelberg 6 %, Kitzingen 5 %, Fulda-Horas 8 % in 1990). Eight more stations were compared only before 1987 (Altastenberg 00098, Berlin-Rudow 00425, Freiburg-Herdern 01447, Nürnberg-Buchenbühl 03666, Oberschleißheim 03722, Schleswig-Stadtfeld 04468, Tübingen 05120, Wertheim-Eichel 05498; at most 11 % equal where the share could be formed). With ISD every hour and all three lags present: 1987 to 2001-03, West German, 25 station-years at 13 stations (220 station-months, 12,817 pairs): 6 % equal and 46 % within 0.5 K at lag 0, against 5 % and 44 % at lag -1 and 4 % and 32 % at lag +1; Potsdam 03988 (a MOZ station, 4 station-years 1989 to 1992, 48 station-months, 4,135 pairs): 10 % equal, 67 % within 0.5 K at lag 0 and 80 % at lag -1. Potsdam secular station 03988 (twin 0.3 km away, ISD every hour; the paired Potsdam 03987, a SYNOP station, equals the same ISD files in 100 % at lag 0): delta -0.6, -0.6, -0.4 h at 07, 14, 21 in 1976, -0.9, -0.7, -0.6 in 1980, -0.8, -0.7, -0.3 in 1984, -0.9, -0.7, -1.0 in 1989 and -0.8, -0.7, -0.9 in 1990 against -0.87 h of local mean time (best MAE 0.16 to 0.40 K against 0.35 to 0.98 K at delta 0; by quarter -0.2 to -1.1 h in 1989 to 1991 Q3), and -0.4, -0.4, -0.2 h in 1991 Q4 and -0.3, -0.3, -0.4 h in 1992, which is the 07:30, 14:30 and 21:30 MEZ of the description (-0.5 h) from the East German change of 1991-11; 1976 to 1984 (3 station-years, 36 station-months, 2,857 pairs): 8 % equal, 61 % within 0.5 K at lag 0 and 70 % at lag -1. Here the label MOZ is the clock, and it is not the UTC hour; a whole-hour shift would be wrong and the local mean time hour has no fixed shift (-0.87 h at 13.1 degrees east). The MEZ-labelled stations differ by station and by hour; delta at 07, 14, 21: Neumünster 03537 (0.5 km away) -0.1, -0.4, -1.2 h in 1988, 0.0, -0.2, -0.8 in 1990, -0.2, -0.4, -1.3 in 1991; Bremervörde-Niederochtenhausen +0.1, -0.2, +0.3 in 1991 and +0.1, -0.3, -0.8 in 1992; Roth -0.7 to -0.8, -0.3 to -0.4, -1.4 to -1.6 in 1993 to 1997 and -1.8, -1.1, -2.4 in 1989 (5,550 ISD reports); Neuhausen ob Eck -1.7, -1.4, -1.2 in 1989 (5,608 reports); in 1990 Heidelberg -0.4, -2.3, +0.3, Kitzingen no delta at 07 and 21 and -0.6 at 14 (ISD of 3,257 reports), Fulda-Horas -0.8, +0.3 and none at 21, Celle -1.7, -1.3, -1.4 and Rotenburg -2.4, -1.0, -1.4 (thin ISD); Freiburg-Herdern 01447 (1.6 km) -0.4, +0.2, +0.6 in 1976 and -0.5, -0.3, +0.5 in 1984; Berlin-Rudow -0.5, -0.7, -0.7 in 1976. The best MAE is 0.4 to 0.9 K (at delta 0: 0.4 to 2.2 K), with ISD twins 0.5 to 3.7 km away, so that differences of site and cooling in the evening and the morning bias delta. The three hours disagree (0.0, -0.2, -0.8 at Neumünster; -0.8, -0.4, -1.5 at Roth), which neither 07:30, 14:30 and 21:30 MEZ (-0.5 for all three) nor a UTC hour explains: unsettled. The 3-hourly years before 1987 (Freiburg-Herdern 1950 to 1970, Nürnberg-Buchenbühl 1960 and 1970, Schleswig-Stadtfeld 1960 to 1970, Altastenberg 1938) give -0.6 to +0.1 h at 07, -0.3 to +0.4 at 14 and -0.8 to +1.0 at 21, in no pattern. Taken together, for the stations measured only: the terms of the first row's stations are the SYNOP reading of the timestamp's UTC hour from 1987 on; the terms of the stations named here are not, the secular station Potsdam reads local mean time until 1991-10 and about the half-hour MEZ terms after it, and at the others nothing was settled with an ISD twin 0.5 to 3.7 km away. Which of the other archives behaves one way or the other is not known: a second source (a station with hourly data inside a few kilometres, or DWD's records of the observation hours) is needed. Not shifted.

#### cloudiness, moisture, pressure, soil, visibility, wind

- **observation/subdaily (cloudiness, moisture, pressure, soil, visibility, wind)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py), as temperature\_air.

  Source time zone: per station and period in Metadaten\_Parameter, the same periods, hours and labels as temperature\_air (read for 01420, 01975, 02014, 01048, 00853 and 00282); the pressure of the timestamp agrees with NOAA ISD's at lag 0 as the air temperature does at these six stations (Frankfurt, Hamburg, Hannover, Dresden, Chemnitz, Bamberg), whose terms equal ISD's report in 1987 to 2001-03. Verified: partly.

  In full: not stated (observation term, 'Terminwerte'; the position inside the timestamp hour is that of temperature\_air, which is not common to its stations; found by comparing the data: the pressure of the timestamp agrees with ISD's at lag 0 at the six stations, the other parameters not compared; whether the wind is a reading or a mean of the term is not stated, DWD's hourly wind of SYNOP reports is the 10 minute mean at the full hour)

  Source: the Metadaten\_Parameter of the zips of 01420, 01975, 02014, 01048, 00853 and 00282 (read 2026-11-05): in each dataset (PP, N, TF, VK, FK, EK) the periods, the timestamp hours and the zone labels are those of temperature\_air at the same station (07, 14, 21 until 2001-03-31, labelled MOZ or MEZ; 06, 12, 18 UTC from 2001-04-01; East German stations 00, 06, 12, 18 UTC in 1960 to 1990; the cloud density CD\_TER only 1949 to 1985, the ground state EK\_TER only 06, 12, 18 from 2001-04-01), e.g. PP\_TER of Frankfurt/Main: "1420;19490101;20010331;...;Terminwerte des Luftdrucks in Stationshoehe;hpa;Klimadaten aus Klimaroutine des DWD (3 Termine: um 07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) ...;Terminwerte in MEZ" and "20010401;20260418;...(3 Termine 06, 12, 18 UTC ...);Terminwerte in UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/pressure/historical/terminwerte_PP_01420_19350701_20251231_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05): the pressure was compared with NOAA ISD's sea level pressure (minute-00 reports): the spread of PP\_TER minus ISD's value around its median is smallest at lag 0 in 25 of 30 station-years of 1950 to 1997 and within 0.05 hPa of lag -1 in the other 5 (the details in the second air temperature row); at Hamburg and Hannover in 1989 to 1992 it is 0.05 to 0.30 hPa, the report of the same UTC hour. The relative humidity RF\_TER sits in the file and on the timestamp of TT\_TER. Not compared: cloudiness, the vapour pressure and wet bulb temperature of moisture, soil, visibility and wind, which DWD codes in classes or ISD does not hold at the terms; their timestamps rest on the periods above. The pressure sample of the time zone audit (20 stations, not re-run: UTC 2001+ 15 of 15, MEZ 1991-2000 5 of 6, MEZ 1973-1990 3 of 3 at lag 0) agrees.

#### wind\_extreme

- **observation/subdaily (wind\_extreme)**: Library: Parsed as UTC (src/wetterdienst/provider/dwd/observation/parser.py); wind\_extreme joins the FX3 and FX6 files on the parsed timestamp (parser.py).

  Source time zone: UTC ('in UTC' in every period, 1990 to 2026). Verified: yes.

  Source: Metadaten\_Parameter\_fx3\_termin\_01420.txt, read 2026-11-05: "1420;19900627;20010329;Frankfurt/Main;FX\_911\_3;hoechste Windspitze der letzten 3 Stunden (>12,5 m/s);m/sec;Daten aus SYNOP-Meldungen (FM 12 1981-31.03.2001);in UTC" \[highest gust of the last 3 hours\], the same line from 20010401 on, and for FX\_911\_6 "hoechste Windspitze der letzten 6 Stunden", at 01420 and 01975 -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/extreme_wind/historical/terminwerte_FX3_01420_19900627_20251231_hist.zip. The timestamp hours in the files are 03, 09, 15, 21 (FX3) and 00, 06, 12, 18 (FX6) in both periods (Frankfurt/Main 1990-06 to 2001-03: 154, 287, 608 and 273 values of FX3, 343, 233, 553 and 745 of FX6). Not compared with a second source ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711)): ISD holds gusts only in some reports.

  Rows: FX\_911\_3; FX\_911\_6.

  In full: end (the highest gust of the last 3 hours, FX\_911\_3, timestamped 03, 09, 15, 21, or of the last 6 hours, FX\_911\_6, timestamped 00, 06, 12, 18).

</details>

### Daily

| data | reference time |
| --- | --- |
| climate\_summary (RSK) | start: 05:50 UTC of D to 05:50 UTC of D+1 |
| climate\_summary (SHK\_TAG) | instant, at 06 UTC |
| climate\_summary (TXK, TNK) | differs by period: 00 to 24 UTC from 2001 |
| precipitation\_more (RS) | start: from the morning term of D to the next morning's |
| precipitation\_more (SH\_TAG) | instant: the reading at the morning term of D |
| precipitation\_more (NSH\_TAG, RSF) | not stated by DWD |
| solar | start: the sum of the 24 hourly values whose raw timestamps lie on UTC date D |
| temperature\_soil | not stated by DWD: the mean of the date's observation terms, without the day's boundaries |
| water\_equivalent | not stated by DWD: the reading of D's morning term; compared in the data for SH\_TAG only |
| weather\_phenomena, weather\_phenomena\_more | start of calendar day D, 00 to 24 in the period's time zone |

<details>
<summary>Evidence</summary>

#### climate\_summary

- **observation/daily (climate\_summary)**: Library: MESS\_DATUM 'YYYYMMDD' padded and parsed as 00:00 UTC of D (src/wetterdienst/provider/dwd/observation/parser.py); no per-parameter window.

  Data check (windows.py, 2025-04..2026-10): RSK(D) == sum of hourly R1 timestamped D 07..D+1 06 in 549/549 days; TXK/TNK fit 00-24 UTC best.

  Source time zone: differs per parameter and period (Metadaten\_Parameter): UTC since 2001-04-01 at 01048; MEZ/MOZ windows 1991-2001 and before 1945; UTC windows 1960-1990 (GDR). Verified: partly.

  Source: Metadaten\_Parameter\_klima\_tag\_01048.txt: RSK "06:00 - 06:00 FT. UTC (05:51-05:50 FT.UTC)" (2001-04-01..), "07:30 - 07:30 FT. MEZ (bis 1986 MOZ)" (1991-2001), "06:00 -06:00 FT. UTC" (1960-1990); TXK/TNK "00:00 - 24:00 UTC gemessen" (2001-04-01..), "21:30 VT. - 21:30 MEZ (bis 1986 MOZ)" (1991-2001), "18:00 VT. - 18:00 UTC" (1960-1990); SHK\_TAG "06 UTC"; FX "23:51 - 23:50 UTC"; legend "FT = Folgetag" (de: FT = following day, VT = previous day) -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/tageswerte_KL_01048_19340101_20251231_hist.zip. The dataset PDFs https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/DESCRIPTION_obsgermany-climate-daily-kl_en.pdf (and \_de) state no day definition.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-10-16): RSK(D) against the 24 h precipitation of NOAA ISD (AA1 to AA4, period 24 h, minute-00 reports) at 06 UTC, 28 station-years at 15 stations: for every label the date D is the window that closes at 06 UTC of D+1 (ISD of D+1 equals RSK(D), the other days 1 to 2 % exact): '06:00 - 06:00 FT. UTC' 2001+ 88 % exact (2 stations, 248 wet days), '07:30 - 07:30 FT. MEZ' 1987-1990 43 % exact and 73 % within 0.25 mm (3 stations), 1991-2000 39 % and 59 % (12 stations, 2835 wet days), and the same label in periods from 2001 66 % and 81 % (5 stations); the window starts 30 minutes after ISD's, so it is not exact, and there is no whole day or hour shift. GHCN-daily (key-less, noaa-ghcn-pds) is no second source for most stations: the series of the stations 'GME...' (ECA&D, flag E) are DWD's own values (identical at lag 0 in 95 to 100 % of the days of every label, TXK and TNK one day off in 5 to 9 %); the series of the stations 'GM...' (flag S, 3 to 10 stations per label) put TXK and TNK of every label on the same date (28 to 82 % within 0.15 K at lag 0, 4 to 11 % one day off) and RSK of the labels '06:00 - 06:00 FT. UTC' from 2001 and '07:30 - 07:30 FT. MEZ' on the next day (PRCP of D+1 88 % and 55 % within 0.15 mm, of D 36 % and 34 %). The timestamp of a daily value is therefore the date D of the window, whichever label it has ('FT' windows begin on D, 'VT' windows end on D), and no timestamp of the parameters compared (RSK, TXK, TNK) is a day off; the window itself is as the label says to within the 0.5 h that these checks resolve (the time zone audit, not re-run: the start of the TXK/TNK window at -6.0 and -5.5 h for '18:00 VT. - 18:00 UTC', -3.0 and -2.5 h for '21:30 VT. - 21:30 MEZ', 0.0 and +0.5 h for '00:00 - 24:00 UTC'). Not compared: the daily datasets other than climate\_summary.

  Rows: RSK; SHK\_TAG; TXK, TNK.

  In full: differs (date label; start: RSK, the window 05:50 UTC D -\> 05:50 UTC D+1; instant: SHK\_TAG, 06 UTC; TXK, TNK differ by period, 00-24 UTC from 2001).

#### precipitation\_more

- **observation/daily (precipitation\_more)**: Library: Parsed as 00:00 UTC of the date (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: per parameter and period in Metadaten\_Parameter: 'GZ' (gesetzliche Zeit) until 2001-03-31 (07:00 at the East German stations up to 1990, else 07:30), UTC from 2001-04-01; RS is the climate\_summary RSK (equal on 92,469 of 92,470 days at 01048, 01420, 01975), checked there. Verified: partly.

  In full: differs (start: RS, the 24 h window that starts at the morning term of the timestamp's date and ends at the next morning's, 'FT.' = Folgetag; instant: SH\_TAG, the reading of that morning term, observed at the start of the window; NSH\_TAG, RSF not stated (not compared))

  Source: Metadaten\_Parameter\_nieder\_tag\_01048.txt (read 2026-11-05): RS "NBL:07:00-07:00 FT. GZ (bis 1990) sonst 07:30 - 07:30 FT. GZ" (1926 to 1966 and 1991 to 2001-03-31; in 1967 to 1990 "NBL:07:00 GZ (bis 1990) sonst 07:30 GZ", no window), "06:00 - 06 FT. UTC (05:51-05:50 FT.UTC)" from 2001-04-01; SH\_TAG and NSH\_TAG "NBL:07:00 GZ (bis 1990) sonst 07:30 GZ" and from 2001-04-01 "06:00 UTC"; legend "FT = Folgetag; GZ = Gesetzliche Zeit" \[FT = following day; GZ = legal time\] -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_precip/historical/tageswerte_RR_01048_19260425_20251231_hist.zip.

  Data checks ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05, 01048, 01420, 01975): RS equals RSK of climate\_summary on 92,469 of 92,470 days and SH\_TAG equals SHK\_TAG on 91,868 of 91,873, so what was measured for RSK (the timestamp D is the window that closes on D+1 at 06 UTC, none a day off; no summer-time shift of the 'GZ') holds for RS. Which morning SH\_TAG belongs to: on winter days (November to March) with RS of at least 1 mm the snow depth rose by at least 1 cm from the timestamp's date to the next (SH(D+1) - SH(D)) on 663 of 3,714 days in 1967 to 1990, 161 of 1,465 in 1991 to 2000 and 368 of 2,924 in 2001 to 2020, and from the day before to the timestamp's date (SH(D) - SH(D-1)) on 434, 79 and 211, so the reading of the timestamp's date is the one taken before the snow of that day's window fell, at its start, as 'FT.' says of the rain; the two counts overlap in long snow spells (134 of 1,216 days at 01048 in 1967 to 1990). Not compared: NSH\_TAG, RSF (a code).

  Rows: RS; SH\_TAG; NSH\_TAG, RSF.

#### solar

- **observation/daily (solar)**: Library: Parsed as 00:00 UTC of the date (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: UTC ('00:00 UTC bis 23:00 UTC' in every period, from 1996-09-01 at 01048). Verified: yes.

  In full: start (the day of the timestamp's date: the sum of the 24 hourly values whose raw timestamps lie on that UTC date, each closing its hour, so the day runs about 23:22 UTC of the day before to 23:22 UTC at Frankfurt/Main; the library rounds the hourly timestamps)

  Source: Metadaten\_Parameter\_st\_tag\_01420.txt (read 2026-11-05): "1420;20220511;20260930;Frankfurt/Main;FG\_STRAHL;Tagessume der kurzwelligen Globalstrahlung;J/cm²;Strahlungsmessnetz, nur Gerätetyp Pyranometer (früher wissenschaftliches Messnetz des MOL);00:00 UTC bis 23:00 UTC" \[daily sum of the short-wave global radiation, 00:00 UTC to 23:00 UTC\], the same for ATMO\_STRAHL, FD\_STRAHL and SD\_STRAHL, and at 01048 from 1996-09-01 (ATMO\_STRAHL from 1997-09-01) -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/solar/tageswerte_ST_01420_row.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05, against the hourly solar values of the same stations, which are DWD's own and no second source): ATMO\_STRAHL(D) equals the sum of the hourly ATMO\_LBERG values whose raw MESS\_DATUM lies on the UTC date D (24 values) within 0.5 % on 1,212 of 1,212 days at Frankfurt/Main (2022 to 2026) and 5,544 of 5,544 at Dresden-Klotzsche (1997 to 2026), and a window moved by 1 h only on 68 to 72 % of the 125 days on which the 24 timestamps sit at one minute (by 2 h on 48 to 55 %). The hourly timestamp closes its interval (the solar zenith angle of the file's ZENIT column fits the time 30 minutes before MESS\_DATUM, median difference 0.15 degrees at Frankfurt/Main against 1.9 at 15 and 45 minutes), and the minute of the timestamps drifts over the years (:22, :32, :31, :23, :09 ... at Frankfurt/Main, :01, :11, :10, :02, :48 ... at Dresden), so the day of the daily value is the 24 hourly intervals closed by the timestamps of the UTC date D, at Frankfurt/Main about 23:22 UTC of D-1 to 23:22 UTC of D, and not the UTC day itself. This holds for the raw timestamps: wetterdienst rounds the timestamps of the hourly solar values to the nearest hour (parser.py), and a sum over the returned timestamps of the UTC date matches on 1,065 of 1,176 days (90.6 %) at Frankfurt/Main and 5,069 of 5,536 (91.6 %) at Dresden, because a timestamp at :30 or later moves to the next hour and sometimes the next date. Global radiation, diffuse radiation and sunshine duration are zero in the hours 00 to 02 and 22 to 23 UTC, so FG\_STRAHL(D) is the same sum for any window moved by up to 2 h (on every one of the 84 to 96 days of Frankfurt/Main on which each of five windows from -2 to +2 h could be summed): the choice of the day window hardly matters for them, the rounding of the timestamps does for ATMO\_STRAHL.

#### temperature\_soil

- **observation/daily (temperature\_soil)**: Library: Parsed as 00:00 UTC of the date (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: per period in Metadaten\_Parameter: MEZ (the terms 01, 07, 13, 19 and the synoptic main terms, 1976 to 1991 at 01048), the climate terms '07, 14, 21 MOZ, ab 01.01.1987 um 07:30,14:30,21:30 MEZ' (1991 to 2001-03), UTC (hourly SYNOP values, from 2001-04-02). Verified: partly.

  Source: Metadaten\_Parameter\_erdbo\_tag\_01048.txt (read 2026-11-05): V\_TE005M, V\_TE010M, V\_TE020M and V\_TE050M "Daten der Erdbodentemperatur aus dem Archiv des eMD (EMDS) von 1951-1991 (3,4 Terminwerte:01,07,13,19 MEZ und synoptische Haupttermine:01,04,07,10,13,16,19,22 MEZ)" (1976-04-09 to 1991-10-31), "Erdbodentemperaturen an den drei Klimaterminen ( 07, 14, 21 MOZ, ab 01.01.1987 um 07:30,14:30,21:30 MEZ)" (1991-11-07 to 2001-03-31), "Erdbodentemperaturen generiert aus dem stündlichen BOT-Teil des SYNOP-Bulletins (ab  01.04.2001). Tageswerte berechnet aus stündlichen Beobachtungen." (from 2001-04-02), Besonderheiten "arithm.Mittel" \[arithmetic mean\] -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/soil_temperature/historical/tageswerte_EB_01048_19760409_20251231_hist.zip. Not compared with a second source ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711)): ISD holds no soil temperature, and the hourly soil temperature of the eMD periods is the MEZ case that [#3029](https://github.com/earthobservations/wetterdienst/issues/3029) shifted, so its terms are no independent reference for the day. The daily value is a mean of terms and states no window; by the description of 1976 to 1991 the date is that of the MEZ day.

  In full: not stated (the daily value is the arithmetic mean of the terms of the date, 'arithm.Mittel'; the day's boundaries are not stated).

#### water\_equivalent

- **observation/daily (water\_equivalent)**: Library: Parsed as 00:00 UTC of the date (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: per parameter and period in Metadaten\_Parameter: 'GZ' until 2001-03-31 (07:00 at the East German stations up to 1990, else 07:30), UTC from 2001-04-01 (ASH\_6, WAAS\_6, WASH\_6 from 2001-12-24: '05:50 UTC'); SH\_TAG is the snow depth of precipitation\_more. Verified: partly.

  Source: Metadaten\_Parameter\_waequi\_tag\_01048.txt (read 2026-11-05): ASH\_6 "Hoehe ausgestochener Schnee", WAAS\_6 and WASH\_6 "Wasseraequivalent Gesamtschneehoehe": "NBL:07:00 GZ (bis 1990) sonst 07:30 GZ" (WASH\_6 from 1979-01-01, ASH\_6 and WAAS\_6 from 1991-02-11) and, from 2001-12-24, "05:50 UTC"; SH\_TAG "NBL:07:00 GZ (bis 1990) sonst 07:30 GZ" and "06:00 UTC" from 2001-04-01 -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/water_equiv/historical/tageswerte_Wa_01048_19790101_20210217_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05): SH\_TAG of this file equals SH\_TAG of precipitation\_more on all of 73,792 days at 01048, 01420, 01975, so what the snow depth test there found (the reading of the timestamp's date, before the snow of its window) holds for it. Not compared: ASH\_6, WAAS\_6 and WASH\_6, for which ISD has no counterpart.

  In full: not stated (the reading of the morning term of the timestamp's date; observed for SH\_TAG, at the start of RS's window, see precipitation\_more; ASH\_6, WAAS\_6, WASH\_6 not compared).

#### weather\_phenomena, weather\_phenomena\_more

- **observation/daily (weather\_phenomena, weather\_phenomena\_more)**: Library: Parsed as 00:00 UTC of the date (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: per station, parameter and period in Metadaten\_Parameter, e.g. Dresden-Klotzsche 01048 GEWITTER: UTC in 1967 to 1990 and from 2001-04-01 ('00:00 - 24:00 UTC'), MEZ (MOZ up to 1986) in 1991 to 2001-03-31 ('00:00-24:00 MEZ (bis 1986 MOZ)'); Frankfurt/Main 01420 and Hamburg-Fuhlsbüttel 01975 GEWITTER: MEZ (MOZ up to 1986) from 1949-01-01 and 1946-01-01 to 2001-03-31, UTC from 2001-04-01; weather\_phenomena\_more '00:00 - 23:59 UTC' from 2001-04-01 and 'GZ' before. Verified: yes.

  In full: start (the calendar day of the timestamp's date, 00:00 to 24:00 in the zone of the period; observed at three stations: the day of the timestamp, to within what counts of days resolve)

  Source: Metadaten\_Parameter\_wetter\_tag\_01048.txt (read 2026-11-05): GEWITTER, GLATTEIS, NEBEL, REIF, STURM\_6, STURM\_8, TAU "00:00 - 24:00 UTC" (1967 to 1990 and from 2001-04-01) and "00:00-24:00 MEZ (bis 1986 MOZ)" (1991 to 2001-03-31); GRAUPEL and HAGEL also back to 1934 "00:00-24:00 MEZ (bis 1986 MOZ)"; Metadaten\_Parameter\_rr\_wetter\_tag\_01048.txt: RR\_GEWITTER, RR\_GRAUPEL, RR\_HAGEL, RR\_NEBEL "NBL:00:00-24:00 GZ (bis 1990) sonst 00:00 - 24:00 GZ" and, from 2001-04-01, "00:00 - 23:59 UTC" -- inside https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/weather_phenomena/historical/wetter_tageswerte_01048_19340101_20220731_hist.zip and https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_weather_phenomena/historical/wetter_tageswerte_RR_01048_19260425_20220731_hist.zip.

  Data check ([#2711](https://github.com/earthobservations/wetterdienst/issues/2711), 2026-11-05): GEWITTER against the thunder reports of NOAA ISD (present weather MW1 17, 29, 95 to 99 in any report of the UTC date) at Frankfurt/Main, Hamburg and Dresden, 30 station-years of 1950 to 2003: of 740 days with GEWITTER, 552 (75 %) have an ISD thunder report on the UTC date of the timestamp, 152 on the day before and 142 on the day after (thunder going on over midnight); per period 1950-72 181 of 274 days on the date, 56 before and 46 after, 1973-90 206 of 225, 57 and 55, 1991-2003 165 of 241, 39 and 41. For GEWITTER the timestamp is the date of the day and none is a day off; the hour between a UTC window and a MEZ or 'GZ' one cannot be told apart with counts of days, so the zone of the window is as the Metadaten say and not measured. Not compared: the other phenomena and the stations other than these three.

</details>

### Monthly and annual

| data | reference time |
| --- | --- |
| monthly: climate\_summary | start: the first day of the month (MESS\_DATUM\_BEGINN) |
| monthly: climate\_indices, precipitation\_indices, precipitation\_more, weather\_phenomena | not stated by DWD |
| annual | start: 1 January (MESS\_DATUM\_BEGINN) |

<details>
<summary>Evidence</summary>

#### monthly: climate\_summary

- **observation/monthly (climate\_summary)**: Library: MESS\_DATUM\_BEGINN renamed to timestamp, MESS\_DATUM\_ENDE dropped (src/wetterdienst/provider/dwd/observation/parser.py), parsed as 00:00 UTC of the 1st (parser.py).

  Source time zone: not stated (aggregates of daily values; inherits the daily windows). Verified: partly.

  Source: "MESS\_DATUM\_BEGINN begin of interval NUMBER YYYYMMDD"; "MESS\_DATUM\_ENDE end of interval NUMBER YYYYMMDD" -- https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/monthly/kl/DESCRIPTION_obsgermany-climate-monthly-kl_en.pdf; Metadaten\_Parameter\_klima\_monat\_01048.txt: "MO\_RR;Monatssumme der Niederschlagshoehe;Summe aus Tagessummen" (de: sum of the daily sums). No zone stated.

#### monthly: climate\_indices, precipitation\_indices, precipitation\_more, weather\_phenomena

- **observation/monthly (climate\_indices, precipitation\_indices, precipitation\_more, weather\_phenomena)**: Library: Same code path as climate\_summary (src/wetterdienst/provider/dwd/observation/parser.py).

  Source time zone: not stated. Verified: no.

  Source: Their description PDFs were not fetched (throttling).

#### annual

- **observation/annual**: Library: MESS\_DATUM\_BEGINN renamed to timestamp, MESS\_DATUM\_ENDE dropped (src/wetterdienst/provider/dwd/observation/parser.py), parsed as 00:00 UTC (parser.py).

  Source time zone: not stated. Verified: partly.

  Source: No description PDF found in https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/annual/kl/ or annual/kl/historical/ (listings fetched). The data file header reads "STATIONS\_ID;MESS\_DATUM\_BEGINN;MESS\_DATUM\_ENDE;QN\_4;JA\_N;..." with rows "1048;19340101;19341231" (produkt\_klima\_jahr\_19340101\_20251231\_01048.txt); the monthly PDF defines MESS\_DATUM\_BEGINN as "begin of interval". Only kl was looked at.

</details>

## mosmix

| data | reference time |
| --- | --- |
| hourly (readings) | instant: the forecast's point in time |
| hourly (window values) | end of the preceding 1, 3, 6, 12 or 24 hours |
| hourly (SunD, large only) | not stated by DWD: 'yesterday', at the 06 UTC step, without the day's boundary |
| hourly (TM, large only) | not stated by DWD: 'during the last 24 hours', without saying which |
| hourly (Rad1h) | not stated by DWD: global irradiance, without its window |

<details>
<summary>Evidence</summary>

#### hourly, readings

- **mosmix/hourly**: Library: TimeStep strings parsed with to\_datetime('%Y-%m-%dT%H:%M:%S%.fZ', time\_zone='UTC'), no shift (provider/dwd/mosmix/api.py; steps read in mosmix/access.py). issue: naive=UTC, aware converted to UTC then floored to the hour (api.py), MOSMIX-L floored to 03/09/15/21 (api.py).

  Source time zone: UTC. Verified: partly.

  Source: \[de\] KML-Formatbeschreibung, https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/kml_formatbeschreibung.pdf?__blob=publicationFile&v=16: "\<dwd:IssueTime\>2017-04-10T04:00:00.000Z\</dwd:IssueTime\> \<!--Der Herstellungszeitpunkt des Produkts „Lauf“ --\>" ... "\<dwd:TimeStep\>2017-04-10T04:00:00.000Z\</dwd:TimeStep\>" ... "TimeStep: Angabe eines Vorhersagezeitpunkts." (= "statement of a forecast point in time"; the zone is given only by the ISO 8601 'Z' designator, not in words). Real file MOSMIX\_L\_LATEST\_10637.kmz (2026-10-10): "\<dwd:IssueTime\>2026-10-10T15:00:00.000Z\</dwd:IssueTime\>", "\<dwd:TimeStep\>2026-10-10T16:00:00.000Z\</dwd:TimeStep\>". Element table, https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/mosmix_elemente_xls.xlsx?__blob=publicationFile&v=7: "TTT \| Kelvin \| Temperature 2m above surface", "FF \| m/s \| Wind speed" (no averaging window stated).

  Parameters, readings: TTT, Td, T5cm, DD, FF, PPPP, N\*, VV, ww, SnCv ....

  In full: instant (forecast point in time: TTT, Td, T5cm, DD, FF, PPPP, N\*, VV, ww, SnCv ...).

#### hourly, window values

- **mosmix/hourly**: Library: Same as instant elements: the TimeStep is used unchanged as the UTC timestamp, so a window value carries the timestamp of its end (api.py).

  Verified offline on a real file: RRdc/PEvap/RSunD carry values only at 06 UTC, TX/TN/FXh at 06 and 18 UTC; library returns them at those UTC instants.

  Source time zone: UTC. Verified: partly.

  Source: \[de\] KML-Formatbeschreibung, https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/kml_formatbeschreibung.pdf?__blob=publicationFile&v=16: "\<dwd:IssueTime\>2017-04-10T04:00:00.000Z\</dwd:IssueTime\> \<!--Der Herstellungszeitpunkt des Produkts „Lauf“ --\>" ... "\<dwd:TimeStep\>2017-04-10T04:00:00.000Z\</dwd:TimeStep\>" ... "TimeStep: Angabe eines Vorhersagezeitpunkts." (= "statement of a forecast point in time"; the zone is given only by the ISO 8601 'Z' designator, not in words). Real file MOSMIX\_L\_LATEST\_10637.kmz (2026-10-10): "\<dwd:IssueTime\>2026-10-10T15:00:00.000Z\</dwd:IssueTime\>", "\<dwd:TimeStep\>2026-10-10T16:00:00.000Z\</dwd:TimeStep\>". Element table https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/mosmix_elemente_xls.xlsx?__blob=publicationFile&v=7 (also https://opendata.dwd.de/weather/lib/MetElementDefinition.xml): "RR1c \| kg/m2 \| Total precipitation during the last hour consistent with significant weather", "TX \| Kelvin \| Maximum temperature - within the last 12 hours", "PEvap \| kg / m2 \| Potential evapotranspiration within the last 24 hours". The elements named in the end cell one by one (the descriptions of the library's source table): RRL1c "Total liquid precipitation during the last hour consistent with significant weather", RRS1c and RRS3c "Snow-Rain-Equivalent during the last hour" and "during the last 3 hours", RRad1 "Global irradiance within the last hour" (a percentage), WW3 "Significant Weather of the last 3 hours". The `snow` dataset (MOSMIX-SNOW): the new snow Sa3, Sa6, Sah, Sad and its probabilities Sa6??, Sah??, Sad?? are the window that ends at the timestamp, SnCv the snow depth at it; MetElementDefinition.xml: "Sa3 \| m \| Accumulated new snow amount in 3 hours", "Sa605 \| % (0..100) \| Probability of > 5cm new snow amount in 6 hours", "SnCv \| m \| Snow depth". In the real file MOSMIX-SNOW\_S\_2026111419\_48.kmz (run of 2026-11-14 19 UTC, 48 steps from 20 UTC to 19 UTC two days later) Sa3, Sa6, Sah and Sad have a value at the last step (lead +48 h, 2026-11-16 19 UTC) at Z901 (and Z916, Z936, Z944 and Z946), so a window timestamped at its start would run past the horizon of the run; that is the reason for `end`, as for the window elements of MOSMIX-S and MOSMIX-L. The windows are not all on the 3-hourly UTC steps (Z901 has Sa6 at 02 UTC on the 15th, and 14 of the 15 stations have Sa3 or Sad at other hours), so the timestamps carry no other reading. DWD gives the length of the window and not its position, so this is a reading, which DWD has not confirmed.

  Parameters, window values: RR1c, RR3c, RR6c, RRhc, RRdc, RRL1c, RRS1c, RRS3c, RRad1, FX1, FX3, FXh, TX, TN, TG, SunD1, SunD3, RSunD, PEvap, WW3, W1W2, R1??, R6??, RH??, RD??, RR1?1, WW?, WW?? probabilities; snow only: Sa3, Sa6, Sah, Sad and the probabilities Sa6??, Sah??, Sad??.

  In full: end (of the preceding 1/3/6/12/24 h: RR1c, RR3c, RR6c, RRhc, RRdc, RRL1c, RRS1c, RRS3c, RRad1, FX1, FX3, FXh, TX, TN, TG, SunD1, SunD3, RSunD, PEvap, WW3, W1W2, R1??, R6??, RH??, RD??, RR1?1, WW?, WW?? probabilities; snow only: Sa3, Sa6, Sah, Sad and the probabilities Sa6??, Sah??, Sad??).

#### hourly, SunD, large only; TM, large only; Rad1h

- **mosmix/hourly**: Library: SunD is timestamped at the 06:00 UTC TimeStep it appears at (api.py), mapped to sunshine\_duration\_yesterday; TM is timestamped likewise, at the 06 UTC TimeStep it carries a value at, and Rad1h at the TimeStep of each of its hourly values, both unchanged (api.py).

  Source time zone: UTC. Verified: partly.

  Source: https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/mosmix_elemente_xls.xlsx?__blob=publicationFile&v=7: "SunD \| s \| Yesterdays total sunshine duration \| \| x \| Sonnenscheindauer Vortag insgesamt"; searched the element table, MetElementDefinition.xml and the KML format PDF: no definition of the day boundary. Rad1h (both datasets) is only "Global Irradiance" (window not stated). TM (large) is "Mean temperature during the last 24 hours"; which 24 hours it covers is not stated and is unconfirmed: against the hourly TTT of the same file, the run of 2026-10-19 at 10 stations (100 values) fits the UTC day before the step's date (00 to 24 UTC, ending 6 hours before the step) with a mean absolute difference of 0.33 K, the 24 hours ending at the step with 0.55 K and the UTC day of the step with 1.1 K; the name `temperature_air_mean_2m_last_24h` follows the second reading (GH-3137).

  Rows: SunD, large only; TM, large only; Rad1h.

  In full: not stated (SunD, large only: 'yesterday', carried at the 06 UTC step, which day boundary is not stated; TM, large only: 'during the last 24 hours', which 24 hours is unconfirmed, it fits the UTC day before the step; Rad1h: 'Global Irradiance', the window is not stated).

#### The clock change of 2026-10-25

The clocks went back that night, and the local hour from 02:00 came twice. What this provider's feeds showed:

**dwd/mosmix**: the MOSMIX-L runs of Frankfurt/Main (10637) issued 24 October 09, 15, 21 UTC and 25 October 03, 09 UTC, the listing of the 48 MOSMIX-S runs (24 October 07 UTC to 26 October 06 UTC), and the library's answer for the runs of 21 UTC and 03 UTC. `IssueTime` and every `TimeStep` end in `Z`; each run holds 247 hourly steps, none missing or repeated; the runs before and after the change give the same curve at the same UTC steps (the minimum of 25 October at 23:00 UTC is 8.2, 7.9, 7.6, 8.2 and 8.1 °C, the maximum about 13 °C between 12:00 and 14:00 UTC in all five). MOSMIX-S has one run for every hour from 00:00 to 04:00 UTC of 25 October, the file names and the server's modification times in UTC. The library returns the same steps and values (kelvin as °C). No offset such as `+01:00` occurs anywhere in these files. Not checked: MOSMIX-S values (37 MB a run).

**dwd/dmo**: the ICON runs of 10637, the 78 h run (hourly) and the 168 h run (every 3 hours), issued 24 October 12 UTC and 25 October 00 and 12 UTC, and the library's answer for the first two. `Z` timestamps only; 78 and 31 steps, unique and evenly spaced; the runs agree across the change (the minimum of 25 October at 23:00 UTC is 13.1, 13.7 and 13.4 °C, the maximum is 20.1, 20.7 and 19.6 °C between 13:00 and 14:00 UTC); the library returns the steps and values of the file.

**dwd/alerts**: five district snapshots (the German-language ones) of 24 October 23:59 UTC to 25 October 03:00 UTC, two of 25 October 12:01 and 18:00 UTC, and the library's answer for four timestamps. The CAP timestamps are local time with their offset: `onset` has `2026-10-25T02:00:00+02:00` (00:00 UTC) and `2026-10-25T02:00:00+01:00` (01:00 UTC) as different values, no `03:xx+02:00` or `01:xx+01:00` occurs, `sent` after the change carries `+01:00` and lies within a minute of the snapshot's UTC name. The library returns every timestamp as `Datetime(us, UTC)` and the doubled hour as two instants. A request for `02:05+01:00` is served the snapshot of 01:03:58 UTC, one for `02:05+02:00` that of 23:59:48 UTC, one for `03:05+01:00` that of 01:56:48 UTC. Not checked: a `sent` timestamp between 00:00 and 03:00 UTC of that day, as no alert was issued then (the last `sent` before the change is 22:26 UTC).

**dwd/poi**: not caught. The `10637-BEOB.csv` holds the last 24 hours, and the one served on 26 October (modified 06:38 UTC) starts at 06:00 UTC of 25 October, after the change. Its 25 rows are hourly, unique and in UTC. The next chance is the spring change on 2027-03-28 (01:00 UTC), when the file holds it for 24 hours.

</details>

## dmo

| data | reference time |
| --- | --- |
| hourly (readings) | instant |
| hourly (window values) | end of the preceding 1, 3, 6 or 12 hours |

<details>
<summary>Evidence</summary>

#### hourly, readings

- **dmo/hourly**: Library: Same KML reader as mosmix; TimeStep parsed with to\_datetime('%Y-%m-%dT%H:%M:%S.000Z', time\_zone='UTC') (provider/dwd/dmo/api.py). Run timestamp DDHHMM from the file name dated as the latest real UTC date \<= now+1 d (api.py); issue naive=UTC/aware converted, floored to 00/12 UTC (api.py).

  Source time zone: UTC. Verified: partly.

  Source: \[de\] KML-Formatbeschreibung, https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/kml_formatbeschreibung.pdf?__blob=publicationFile&v=16: "\<dwd:IssueTime\>2017-04-10T04:00:00.000Z\</dwd:IssueTime\> \<!--Der Herstellungszeitpunkt des Produkts „Lauf“ --\>" ... "\<dwd:TimeStep\>2017-04-10T04:00:00.000Z\</dwd:TimeStep\>" ... "TimeStep: Angabe eines Vorhersagezeitpunkts." (= "statement of a forecast point in time"; the zone is given only by the ISO 8601 'Z' designator, not in words). Real file MOSMIX file (2026-10-10): "\<dwd:IssueTime\>2026-10-10T15:00:00.000Z\</dwd:IssueTime\>", "\<dwd:TimeStep\>2026-10-10T16:00:00.000Z\</dwd:TimeStep\>". Real DMO file ptp\_gdmog\_10637\_078\_1\_101200.kmz: "\<dwd:IssueTime\>2026-10-10T12:00:00.000Z\</dwd:IssueTime\>", "\<dwd:TimeStep\>2026-10-10T13:00:00.000Z\</dwd:TimeStep\>" (run timestamp 101200 = day 10, 12:00 UTC). No DMO-specific documentation found (the dmo/ directory holds only icon/ and icon-eu/).

  Parameters, readings: ttt, td, t5cm, dd, ff, pppp, n, nh, nl, nm, neff, ww.

  In full: instant (ttt, td, t5cm, dd, ff, pppp, n, nh, nl, nm, neff, ww).

#### hourly, window values

- **dmo/hourly**: Library: TimeStep used unchanged as UTC timestamp (dmo/api.py). Real 078 run: TX only at 18 UTC, TN only at 06 UTC, returned at those UTC instants.

  Source time zone: UTC. Verified: partly.

  Source: https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/kml/mosmix_elemente_xls.xlsx?__blob=publicationFile&v=7 (rows outside the MOSMIX columns) and https://opendata.dwd.de/weather/lib/MetElementDefinition.xml: "RR1 \| kg/m2 \| Total precipitation during the last hour", "RR3 \| kg/m2 \| Total precipitation during the last 3 hours", "RadS3 ... Short wave radiation balance during the last 3 hours", "TX ... Maximum temperature - within the last 12 hours". Zone as in the KML format PDF ('Z' designator), https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/kml_formatbeschreibung.pdf?__blob=publicationFile&v=16.

  Parameters, window values: rr1, rr3, rrs1c, rrs3c, fx3, rads3, radl3, tx, tn, w1w2.

  In full: end (of the preceding 1/3/6/12 h: rr1, rr3, rrs1c, rrs3c, fx3, rads3, radl3, tx, tn, w1w2).

</details>

## road

| data | reference time |
| --- | --- |
| 15\_minutes (readings) | instant |
| 15\_minutes (precipitation) | end of the preceding 15 minutes |
| 15\_minutes (wind speed and direction) | not stated by DWD consistently: documented as a 10-minute mean, but the file says 0 minutes |
| 15\_minutes (gust) | not stated by DWD: the period, 'In minutes', is missing in the file |

<details>
<summary>Evidence</summary>

#### 15\_minutes, readings

- **road/15\_minutes**: Library: BUFR year/month/day/hour/minute concatenated and parsed '%Y%m%d%H%M' with time\_zone='UTC', no shift (provider/dwd/road/api.py); file index timestamp '-YYMMDDhhmm-' parsed '%y%m%d%H%M' UTC (api.py) and files cut is\_between(start, end) (api.py), then rows again closed='both' (model/values.py); naive start/end = UTC (model/request.py).

  Source time zone: not stated. Verified: partly.

  Source: \[de\] https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/bufr/bufr_templates_sws_national_pdf.pdf?__blob=publicationFile&v=3: "3 01 011 0 04 001 Jahr ... 3 01 012 0 04 004 Stunde ... 0 04 005 Minute" and "Dabei ist die Datum/Zeitangabe die “Most typical time for the BUFR message content“"; https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/bufr/bufr_templates_sws_international_pdf.pdf?__blob=publicationFile&v=5: "3 01 011 Year, month, day / 3 01 012 Hour, minute". Neither template states UTC (searched both for UTC/time zone). Empirical: KM file swis2-ISXD70\_DWKM\_102000-2610102000-NW---bin, HTTP Last-Modified 'Sat, 10 Oct 2026 20:00:18 GMT', BUFR time 2026-10-10 20:00 in all 253 subsets -\> consistent with UTC only (CEST would be 18:00 UTC).

  Parameters, readings: airTemperature, dewpointTemperature, relativeHumidity, horizontalVisibility, roadSurfaceTemperature, roadSurfaceCondition, waterFilmThickness, precipitationType, intensityOfPrecipitation.

  In full: instant (airTemperature, dewpointTemperature, relativeHumidity, horizontalVisibility, roadSurfaceTemperature, roadSurfaceCondition, waterFilmThickness, precipitationType, intensityOfPrecipitation).

#### 15\_minutes, precipitation

- **road/15\_minutes**: Library: Message time used unchanged as the UTC timestamp (road/api.py); the 0 04 025 time period is not read, so a longer-than-standard period (flag bit 4 of 0 02 243) would go unnoticed.

  Source time zone: not stated. Verified: partly.

  Source: \[de\] https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/bufr/bufr_templates_sws_national_pdf.pdf?__blob=publicationFile&v=3: "0 04 025 Zeitperiode (in der Regel = - 15 Minuten)" before "0 13 011 Niederschlagsmenge / Wasseräquivalent"; "Standardmäßig beträgt die Zeitperiode einer Meldung 15 Minuten." https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/bufr/bufr_templates_sws_international_pdf.pdf?__blob=publicationFile&v=5: "0 04 025 Time period or displacement = –15 minutes". Real KM file: #1#timePeriod = -15 in all 253 subsets.

  Parameters, precipitation: totalPrecipitationOrTotalWaterEquivalent.

#### 15\_minutes, wind speed and direction; gust

- **road/15\_minutes**: Library: Message time used unchanged as UTC timestamp (road/api.py); time periods not read.

  Source time zone: not stated. Verified: no.

  Source: https://www.dwd.de/DE/leistungen/opendata/help/schluessel_datenformate/bufr/bufr_templates_sws_international_pdf.pdf?__blob=publicationFile&v=5: "0 08 021 Time significance = 2 Time averaged / 0 04 025 Time period or displacement = –10 minutes / 0 11 001 Wind direction / 0 11 002 Wind speed" and "Maximum wind gust / 0 04 025 Time period or displacement In minutes". Real KM file 2610102000: #2#timePeriod = 0 and #3#timePeriod = missing in all 253 subsets.

  Rows: wind speed and direction; gust.

  Parameters, wind speed and direction: windSpeed, windDirection.

  Parameters, gust: maximumWindGust\*.

  In full: not stated (windSpeed/windDirection documented as 10-min mean ending at the timestamp, but the real file states 0 min; maximumWindGust\* period 'In minutes', missing in the real file).

</details>

## swsmos

| data | reference time |
| --- | --- |
| hourly (readings) | instant, at the forecast time |
| hourly (window values) | end of the preceding 1 hour (RRL1c) or 6 hours (RR6, WWL6, R650) |

<details>
<summary>Evidence</summary>

#### hourly, readings

- **swsmos/hourly**: Library: YYYYMMDDHHmm parsed '%Y%m%d%H%M' and labelled UTC with replace\_time\_zone('UTC'), no shift (provider/dwd/swsmos/api.py). issue naive=UTC/aware converted, floored to the hour (api.py); run file names swsmos\_\<YYYYMMDDHH0000\> read as UTC (api.py).

  Source time zone: UTC. Verified: yes.

  Source: \[de\] https://www.dwd.de/DE/leistungen/swis_swsmos/swis_swsmos_beschreibung.pdf?__blob=publicationFile&v=2: "2) YYYYMMDDHHm: Datum + Vorhersagezeitpunkt \[UTC\]" (= date + forecast time \[UTC\]); "3) TL: Lufttemperatur \[°C\]", "13) TS: Temperatur der Fahrbahnoberfläche \[°C\]". Real run swsmos\_20261010190000: line 2 '202610101900', first row 'A006;...;202610102000;9.2;...', Last-Modified 19:57:01 GMT.

  Parameters, readings: TL, TD, TS, RC.

#### hourly, window values

- **swsmos/hourly**: Library: Same timestamp used unchanged (swsmos/api.py), so window values carry their end.

  Source time zone: UTC. Verified: yes.

  Source: \[de\] https://www.dwd.de/DE/leistungen/swis_swsmos/swis_swsmos_beschreibung.pdf?__blob=publicationFile&v=2: "2) YYYYMMDDHHm: Datum + Vorhersagezeitpunkt \[UTC\]"; "5) RRL1c: Niederschlag flüssig der letzten Stunde \[mm\]" (= liquid precipitation of the last hour); "7) RR6: Niederschlag flüssig der letzten 6 Stunden akkumuliert \[mm\]"; "11) R650: Niederschlag flüssig+fest mehr als 5mm der letzten 6 Stunden Wahrscheinlichkeit \[%\]".

  In full: end (of the preceding 1 h: RRL1c; 6 h: RR6, WWL6, R650).

</details>

## poi

| data | reference time |
| --- | --- |
| hourly (readings) | instant, at the report time |
| hourly (10-minute wind) | end: the mean of the last 10 minutes before the timestamp |
| hourly (other readings) | not stated by DWD |
| hourly (window values) | end of the preceding 1, 3, 6, 12 or 24 hours |
| hourly (previous-day values) | not stated by DWD: in the 06:00 UTC report, without the day's boundary |

<details>
<summary>Evidence</summary>

#### hourly, readings; 10-minute wind; other readings

- **poi/hourly**: Library: Columns 1+2 'DD.MM.YY HH:MM' parsed and labelled UTC with replace\_time\_zone('UTC'), no shift (provider/dwd/poi/api.py).

  Verified offline on the real file: 25 hourly rows 09.10.26 19:00 .. 10.10.26 19:00 -\> 2026-10-09 19:00 .. 2026-10-10 19:00 UTC, Datetime(us, UTC).

  Source time zone: UTC. Verified: partly.

  Source: File header itself (https://opendata.dwd.de/weather/weather_reports/poi/10637-BEOB.csv (fetched 2026-10-10 ~19:40 UTC); no POI format document found on the DWD help page besides the present-weather code table): line 1 "surface observations;Parameter description;...", line 3 \[de\] "Datum;Uhrzeit (UTC);...;Temperatur (2m);..." (= date; time (UTC)). Wind: the English header names the columns "mean\_wind\_speed\_during last\_10\_min\_at\_10\_meters\_above\_ground" and "mean\_wind\_direction\_during\_last\_10 min\_at\_10\_meters\_above\_ground" (the German header says only "Windgeschwindigkeit" and "Windrichtung"), the mean over the last 10 minutes of the report, so the timestamp ends their window and they are not instants. Instant nature of the other columns is not stated: the instants of the cell are an inference, from reading the columns as those of a synoptic report, where the 2 m "dry\_bulb\_temperature", the dew point, the relative humidity, the reduced pressure, the cloud cover, the visibility, the total snow depth and the present weather are values of the report time (none of the column names says a kind of value or a time). Left null, because that reading does not hold or the time is not stated: "temperature\_at\_5\_cm\_above\_ground" (the 5 cm value of a SYNOP is often the 12 hour minimum at the ground, not a reading), "sea/water\_temperature", the cloud base height and "depth\_of\_new\_snow" (no time stated; new snow is that of a period).

  Rows: readings; 10-minute wind; other readings.

  Parameters, readings: temperature\_air\_2m, temperature\_dew\_point\_2m, humidity\_relative, pressure\_air\_sea\_level, cloud\_cover\_total, visibility, snow\_depth, weather.

  Parameters, 10-minute wind: wind\_speed\_mean\_last\_10min, wind\_direction\_mean\_last\_10min.

  Parameters, other readings: temperature\_air\_0\_05m, temperature\_water, cloud\_height\_layer1, snow\_depth\_new.

  In full: differs (instant at the report time: temperature\_air\_2m, temperature\_dew\_point\_2m, humidity\_relative, pressure\_air\_sea\_level, cloud\_cover\_total, visibility, snow\_depth, weather; end for wind: wind\_speed\_mean\_last\_10min, wind\_direction\_mean\_last\_10min, the mean of the last 10 minutes before the timestamp; temperature\_air\_0\_05m, temperature\_water, cloud\_height\_layer1, snow\_depth\_new not stated).

#### hourly, window values

- **poi/hourly**: Library: Report time used unchanged as UTC timestamp (poi/api.py). Real file: TX12h at 06 and 18 UTC, RR24h at 06 UTC, and the column "Maximalwind (vergangener Tag)" (`maximum_of_10_minutes_mean_of_wind_speed_for_previous_day`) at 00, 06, 12 and 18 UTC with a value equal to the maximum of the 6 hourly values of "Maximalwind (letzte Stunde)" up to the timestamp, the report's own hour included (read 2026-10-15 20:29 UTC: 13 km/h at 18:00 against 13, 13, 11, 8, 7, 3 at 13:00 to 18:00; 12 km/h at 12:00 against 4, 5, 6, 9, 9, 12 at 07:00 to 12:00, where 06:00 to 11:00 would give 9; 7 and 6 at 06 and 00 likewise), so it is named wind\_speed\_rolling\_mean\_max\_last\_6h (GH-2817). The hourly column of the same kind, "Maximalwind (letzte Stunde)" (English header "maximum\_wind\_speed\_as\_10\_minutes\_mean\_during\_last\_hour"), is the maximum of the preceding hour, as "Windboen (letzte Stunde)" is, and is read as `end` by the same wording. past\_weather\_1 and past\_weather\_2 are the WMO past weather W1 and W2 (code table 4561, BUFR 0 20 004 and 0 20 005), the weather of the period that precedes the report time, so they are `end` by that definition, not by DWD's file, which gives the names only.

  Source time zone: UTC. Verified: yes.

  In full: end (of the preceding 1/3/6/12/24 h: precipitation\_amount\_last\_\*, precipitation\_last\_12\_hours, maximum\_temperature\_last\_12\_hours\*, minimum\_temperature\_last\_12\_hours\*, maximum\_wind\_speed\_last\_hour, maximum\_wind\_speed\_during\_last\_6\_hours, maximum\_wind\_speed\_as\_10\_minutes\_mean\_during\_last\_hour, maximum\_of\_10\_minutes\_mean\_of\_wind\_speed\_for\_previous\_day (wind\_speed\_rolling\_mean\_max\_last\_6h, carried at 00, 06, 12 and 18 UTC), \*\_radiation\_last\_hour, total\_time\_of\_sunshine\_during\_last\_hour, evapotranspiration\_last\_24\_hours, past\_weather\_1, past\_weather\_2 at 3-hourly synoptic hours)

  Source: https://opendata.dwd.de/weather/weather_reports/poi/10637-BEOB.csv (fetched 2026-10-10 ~19:40 UTC), line 3 \[de\]: "Uhrzeit (UTC)", "Niederschlag (letzte Stunde)", "Niederschlag (letzte 24 Stunden)", "Maximumtemperatur (letzte 12 Stunden, 2m)", "Windboen (letzte 6 Stunden)", "Globalstrahlung (letzte Stunde)" (letzte = last).

  Parameters, window values: precipitation\_amount\_last\_\*, precipitation\_last\_12\_hours, maximum\_temperature\_last\_\*, minimum\_temperature\_last\_\*, maximum\_wind\_speed\_last\_\*, maximum\_wind\_speed\_during\_\*, maximum\_wind\_speed\_as\_\*, maximum\_of\_10\_\*, \*\_radiation\_last\_hour, total\_time\_of\_sunshine\_during\_\*, evapotranspiration\_last\_\*, past\_weather\_1, past\_weather\_2.

#### hourly, previous-day values

- **poi/hourly**: Library: Timestamped at the 06:00 UTC report row (poi/api.py) under \*\_yesterday names; real file: daily\_mean\_of\_temperature\_previous\_day only at 10.10.26 06:00 -\> 2026-10-10 06:00 UTC.

  Source time zone: UTC. Verified: partly.

  Source: https://opendata.dwd.de/weather/weather_reports/poi/10637-BEOB.csv (fetched 2026-10-10 ~19:40 UTC), line 3 \[de\]: "mittlere Temperatur (vergangener Tag, 2m)", "Maximumtemperatur (vergangener Tag, 2m)", "Sonnenscheindauer (vergangener Tag)", "Windboen (vergangener Tag)" (vergangener Tag = previous day).

  Searched the DWD opendata help page for a POI description: none besides poi\_present\_weather\_zuordnung\_pdf.pdf.

  In full: not stated (previous-day values, carried only in the 06:00 UTC report, except the wind maximum, which is a 6-hour maximum, see the row above; day boundary not stated).

</details>

## pollen

| data | reference time |
| --- | --- |
| daily | start of the day forecast (today, tomorrow, the day after), at 00:00 UTC |

<details>
<summary>Evidence</summary>

- **pollen/daily**: Library: the date of `last_update` read as the day `today` is of, and the three levels of a region timestamped at 00:00 UTC of that date and of the two days after it, `today`, `tomorrow` and `dayafter_to` (provider/dwd/pollen/api.py).

  Source time zone: not stated (the German calendar date of `last_update`; the description states no zone). Verified: partly.

  Source: \[de\] https://opendata.dwd.de/climate_environment/health/alerts/Beschreibung_pollen_s31fg.pdf: "Vorhergesagt werden die Pollenarten: Hasel, Erle, Esche, Birke, Gräser, Roggen, Beifuß und Ambrosia für heute, morgen und übermorgen" (= the pollen types are forecast for today, tomorrow and the day after tomorrow); "last\_update: Letzte Aktualisierung" (2017-11-27 11:00 Uhr in the example). The description states no zone and no hours of the day, so the day is read as the German date, which is an expectation and not a finding. That `last_update` is the day `today` is of rests on the live file and not on DWD's description, which has no `forecast_day` as the file of `dwd/uvi` has: the real file of 2026-11-17 has `last_update` 2026-11-17 11:00 Uhr and `next_update` 2026-11-18 11:00 Uhr, written (Last-Modified) 09:58:06 GMT, so the update is 11:00 local time of the day and the zone of `last_update` is not stated (the library reads its date and not its time; `data_updated_at` is the Last-Modified).

  In full: start (of the day the load is forecast for: today, tomorrow, the day after, timestamped at 00:00 UTC of their date).

</details>

## uvi

| data | reference time |
| --- | --- |
| daily | start of the day whose highest UV index the value is (today, tomorrow, the day after), 00:00 UTC |

<details>
<summary>Evidence</summary>

- **uvi/daily**: Library: `forecast_day` read as a date, and the three values of a city timestamped at 00:00 UTC of that date and of the two days after it, `today`, `tomorrow` and `dayafter_to` (provider/dwd/uvi/api.py).

  Source time zone: not stated (the German calendar date of `forecast_day`; the description states no zone). Verified: partly.

  Source: \[de\] https://opendata.dwd.de/climate_environment/health/alerts/Beschreibung_uvi.pdf: "Vorhergesagt wird die maximal zu erwartete UV-Strahlung für ausgewählte Stationen, für heute, morgen und übermorgen" (= the maximum UV radiation to be expected is forecast for selected stations, for today, tomorrow and the day after tomorrow); "forecast\_day: Vorhersagetag" (2017-11-30 in the example). The description states no zone and no hours of the day, so the day is read as the German date, which is an expectation and not a finding. That `forecast_day` is the day `today` is of rests on the live file and not on DWD's description: the real file of 2026-11-17 has `forecast_day` 2026-11-17 and `last_update` 2026-11-17T07:30:00, but the description's example has `forecast_day` 2017-11-30 with `last_update` 2017-11-27T10:00:00, three days earlier, so the description alone would not tell `today` from the day of the update. `last_update` has no zone either, while the server dates the file Last-Modified 05:31:08 GMT, so its zone is not derivable (the library does not read it; `data_updated_at` is the Last-Modified).

  In full: start (of the day the value is the highest UV index of: today, tomorrow, the day after, timestamped at 00:00 UTC of their date).

</details>

## phenology

| data | reference time |
| --- | --- |
| annual | not stated by DWD; wetterdienst sets the start of the reference year; the phase's day is the value (day of the year) |

<details>
<summary>Evidence</summary>

- **phenology/annual**: Library: timestamp = pl.datetime(Referenzjahr, 1, 1, time\_zone='UTC'), value = Jultag (provider/dwd/phenology/api.py); station end date '%d.%m.%Y' as UTC midnight (api.py).

  Source time zone: not stated. Verified: no.

  Source: https://opendata.dwd.de/climate_environment/CDC/observations_germany/phenology/annual_reporters/fruit/recent/DESCRIPTION_obsgermany-phenology-annual_reporters-fruit-recent_en.pdf: "Referenzjahr \| year corresponding to phase", "Eintrittsdatum \| date of observation \| yyyymmdd", "Jultag \| date of observation \| day of the year". No time zone stated (dates only). Real PH\_Jahresmelder\_Landwirtschaft\_Kulturpflanze\_Winterweizen\_akt.txt: in 2023/2025/2026 Jultag == day-of-year of Eintrittsdatum; in 2024 Jultag == day-of-year - 1 for 3359 rows dated March-December (0 for 5 Jan/Feb rows); 2 rows (Referenzjahr 2024) have Eintrittsdatum in 2023.

  In full: not stated (wetterdienst sets: start (of the Referenzjahr, a library choice; the phase itself is a calendar day, Eintrittsdatum, which is dropped; value = Jultag)).

</details>

## radar

| data | reference time |
| --- | --- |
| n/a (measurements and accumulations) | differs by product: the measurement time; where an accumulation window sits is not stated |
| n/a (RADVOR) | differs by product: the forecast's base time; it is valid VV minutes later |

<details>
<summary>Evidence</summary>

- **radar/n/a**: Library: File-name timestamps (YYMMDDhhmm / YYYYMMDDhhmm\[ss\] / YYYYMM) parsed and labelled UTC (provider/dwd/radar/index.py; api.py), the run of a composite written YYYYMMDD\_HHMM and that of KONRAD3D YYYYMMDDThhmm\[ss\], its lead time not added. start/end: naive = UTC, aware converted to UTC (api.py), snapped to the product cadence, RADOLAN\_CDC to hh:50 (api.py), file index cut is\_between(start, end, closed='both') (api.py). The lead time of a forecast file (RV, WN, RS) is not added: every lead-time file of one run carries the base time.

  Source time zone: UTC. Verified: partly.

  Source: \[de\] https://www.dwd.de/DE/leistungen/radolan/radolan_info/radolan_radvor_op_komposit_format_pdf.pdf?__blob=publicationFile&v=26: "3I2 Zeitpunkt der Messung: Tag, Stunde und Minute (ddhhmm) in UTC" (= time of measurement ... in UTC); "Bei diesen Vorhersageprodukten wird mit der Datum-Zeit-Gruppe YYMMDDhhmm die Zeit angegeben, von dem Produkt die Vorhersage aus berechnet wird. Mit der Headerkennung VV bzw. des Dateinamensbestandteils vvv wird das Ende der vorhergesagten Zeit in Minuten nach der in der Datum-Zeit-Gruppe angegebenen Zeit definiert." (= for these forecast products the date-time group gives the time from which the forecast is computed; VV/vvv defines the end of the forecast time in minutes after it); RH: "auf eine Stunde aufsummiert" (summed over one hour), SF: "24h-aufsummiertes Endergebnis" -- start/end of the window vs the timestamp not stated. KONRAD3D (Kurzdokumentation, https://www.dwd.de/DE/leistungen/radarprodukte/konrad3d_kurzbeschreibung.pdf?__blob=publicationFile): "Jedem Lauf ist eine Referenzzeit t zugeordnet, die auch im Zeitstempel im Dateinamen enthalten ist" (= each run has a reference time t, which is also the time stamp in the file name) and "Der Referenzzeitstempel von KONRAD3D bezieht sich also per Definition auf den Beginn des Radarscanzyklus" (= the reference time refers by definition to the start of the radar scan cycle).

  Rows: measurements and accumulations; RADVOR.

  In full: differs (measurement time; accumulations over INT minutes: window position relative to the timestamp not stated in the quoted text; RADVOR: timestamp = forecast base time, valid time = timestamp + VV minutes).

</details>

## alerts

| data | reference time |
| --- | --- |
| n/a | instant: sent and effective are the issue time, onset the start, expires the end |

<details>
<summary>Evidence</summary>

- **alerts/n/a**: Library: CAP timestamps parsed with datetime.fromisoformat and converted with astimezone(UTC) (provider/dwd/alerts/parser.py), so the offset decides; columns Datetime(us, UTC) (alerts/api.py). Snapshot names Z\_CAP\_C\_EDZW\_\<yyyyMMddHHmmss\> read as UTC (api.py) and the newest one \<= the requested timestamp chosen (api.py); a naive request timestamp is taken as UTC (api.py).

  Source time zone: Europe/Berlin local time (CET/CEST) with explicit UTC offset in every timestamp. Verified: yes.

  Source: https://www.dwd.de/DE/leistungen/opendata/help/warnungen/cap_dwd_profile_en_pdf_2_1_14.pdf?__blob=publicationFile&v=3: "2.2.2.10 \<onset\> (ASSURED) Info The expected time of the beginning of the event Format \<A\> + \<B\> \<A\> Date and time (in CET/CEST) \<yyyy\>-\<MM\>-\<dd\>T\<HH\>:\<mm\>:\<ss\> \<B\> Time offset to UTC (UTC: +00:00; CET: +01:00; CEST: +02:00) Example 2010-05-18T12:24:18+02:00 (= 2010-05-18T10:24:18+00:00)"; "2.2.2.11 \<expires\> ... The expected end of the event"; "2.2.2.9 \<effective\> ... Time at which the warning was issued". Snapshot file name zone not documented (https://www.dwd.de/DE/leistungen/opendata/help/warnungen/dwd_warnings_products_overview_en_pdf.pdf?__blob=publicationFile&v=4: "Z\_CAP\_C\_EDZW\_\<yyyyMMddHHmmss\>\_PVW\_STATUS\_"); empirically UTC: Z\_CAP\_C\_EDZW\_20261010200500\_...\_DISTRICT\_DE.zip listed with mtime 10-Oct-2026 20:05:01 (server listing in GMT).

  In full: instant (sent/effective = issue time, onset = start, expires = end of the event).

</details>

## storm_cells

| data | reference time |
| --- | --- |
| n/a | start of the radar scan cycle; `track` positions are 5 to 60 minutes later |

<details>
<summary>Evidence</summary>

- **storm\_cells/n/a**: Library: the `reference_time` and `first_detection` of a cell and the `time` of every point of its `track` are ISO 8601 timestamps with `Z`, read as UTC (provider/dwd/storm\_cells/parser.py); the file for a `timestamp` is the newest whose name `KONRAD3D_YYYYMMDDThhmmss.xml`, read as UTC, is at or before it (api.py); a naive request timestamp is taken as UTC; columns Datetime(us, UTC).

  Source time zone: UTC (every timestamp of the file ends in `Z`; the names of the files carry no zone). Verified: partly.

  Source: https://www.dwd.de/EN/ourservices/radar_products/konrad3d_documentation.pdf?__blob=publicationFile&v=3: "By definition, the KONRAD3D reference timestamp refers to the start of the radar scan cycle. However, the procedure takes ALL radar measurements from the five-minute cycle into account." and "Predictions of cell position up to +1 hour forecast time in steps of five minutes are provided." The zone is not stated in the text read: the timestamps carry `Z`, which makes it `partly`.

  In full: start (of the radar scan cycle, by definition: the cells are those of the scan that began at the timestamp; the forecast positions of `track` are timestamped reference time + 5 to 60 minutes).

</details>

## derived

| data | reference time |
| --- | --- |
| hourly: radiation\_global | end of the synoptic hour: the window is (HH-2):50 to (HH-1):50 UTC |
| hourly: sunshine\_duration | end of the synoptic hour: the window is (HH-2):50 to (HH-1):50 |
| daily: soil | not stated by DWD |
| monthly: soil | not stated by DWD |
| monthly: heating\_degreedays, cooling\_degreehours\_13, cooling\_degreehours\_16, cooling\_degreehours\_18 | start of the month the file names ('Monat yyyymm') |
| monthly: climate\_correction\_factor | start of the 12-month window KF\_\<begin\>\_\<end\> |

<details>
<summary>Evidence</summary>

#### hourly: radiation\_global

- **derived/hourly (radiation\_global)**: Library: MESS\_DATUM 'YYYYMMDDHH' + '00' parsed as UTC and rounded to the hour (a no-op) (src/wetterdienst/provider/dwd/derived/parser.py); FG and FG\_UN files joined on it (parser.py).

  Source time zone: UTC. Verified: yes.

  Source: "The specified MESS\_DATUM describes the end of the synoptic hour for which the data apply. The synoptic hour HH:00 denotes the hour from (HH-2):50 to (HH-1):50." -- https://opendata.dwd.de/climate_environment/CDC/derived_germany/climate/hourly/duett/DESCRIPTION_derived_germany-climate-hourly-duett_en.pdf; Metadaten\_Parameter\_fg\_duett\_18088.txt: "FG\_DUETT;stdl. Globalstrahlung (berechnet DUETT-Raster);...;in UTC". Data: FG\_DUETT(HH) vs station GS\_10 summed over the hour ending HH-10min corr 0.9924/MAE 4.6 J/cm2, ending HH 0.9899/5.9.

  In full: end (of the synoptic hour, window (HH-2):50..(HH-1):50 UTC, i.e. ending 10 min before the timestamp).

#### hourly: sunshine\_duration

- **derived/hourly (sunshine\_duration)**: Library: As radiation\_global (src/wetterdienst/provider/dwd/derived/parser.py).

  Source time zone: not stated (UTC stated for radiation\_global only). Verified: partly.

  Source: Same DUETT PDF: "The synoptic hour HH:00 denotes the hour from (HH-2):50 to (HH-1):50." -- https://opendata.dwd.de/climate_environment/CDC/derived_germany/climate/hourly/duett/DESCRIPTION_derived_germany-climate-hourly-duett_en.pdf

#### daily: soil

- **derived/daily (soil)**: Library: 'datum' parsed '%Y%m%d' as 00:00 UTC (src/wetterdienst/provider/dwd/derived/parser.py); periods/unique (src/wetterdienst/provider/dwd/derived/api.py).

  Source time zone: not stated. Verified: no.

  Source: Silent: https://opendata.dwd.de/climate_environment/CDC/derived_germany/soil/daily/historical/BESCHREIBUNG_derived_ermany_soil_daily_historical_de_v2.pdf ("Statistische Verarbeitung Tageswert, Zeitreihe, Tagessumme, Tagesmittel"; no zone or day definition).

#### monthly: soil

- **derived/monthly (soil)**: Library: 'monat' parsed '%Y%m' as 00:00 UTC of the 1st (src/wetterdienst/provider/dwd/derived/parser.py).

  Source time zone: not stated. Verified: no.

  Source: Silent: https://opendata.dwd.de/climate_environment/CDC/derived_germany/soil/monthly/historical/DESCRIPTION_derived_germany-soil-monthly-historical-v2_en.pdf

#### monthly: heating\_degreedays, cooling\_degreehours\_13, cooling\_degreehours\_16, cooling\_degreehours\_18

- **derived/monthly (heating\_degreedays, cooling\_degreehours\_13, cooling\_degreehours\_16, cooling\_degreehours\_18)**: Library: Month list = the UTC calendar months from the one the request's start falls in to the one its end falls in, each as its first day at 00:00 UTC, stepped '1mo' (src/wetterdienst/provider/dwd/derived/api.py, \_first\_day\_of\_month\_in\_utc); each value is timestamped with that datetime (api.py) and the file month is its strftime('%Y%m') (api.py). The window cut (src/wetterdienst/model/values.py) keeps a month only if its timestamp lies within start and end, so a start of 2025-01-01T06:30 does not return January, and a start of 2025-01-01T00:00+01:00 (2024-12-31 23:00 UTC) fetches December but returns January on.

  Source time zone: not stated. Verified: partly.

  Source: "Monat Year and month yyyymm" -- https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/heating_degreedays/hdd_3807/recent/DESCRIPTION_derivgermany_techn_monthly_heating_degreedays_hdd_3807_recent_en.pdf and https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/cooling_degreehours/DESCRIPTION_derivgermany_techn_monthly_cooling_degreehours_cdh_recent_en.pdf; file header "#Auswertezeitraum 01-JAN-2025 bis 31-JAN-2025" (gradtage\_202501.csv). No zone stated.

#### monthly: climate\_correction\_factor

- **derived/monthly (climate\_correction\_factor)**: Library: As heating\_degreedays: timestamped with the first day of the month at 00:00 UTC that names its file (src/wetterdienst/provider/dwd/derived/api.py); file KF\_\<start\>\_\<start+1y-1d\>.csv (api.py).

  Source time zone: not stated. Verified: partly.

  Source: Directory listing https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/climate_correction_factor/recent/ (e.g. KF\_20250801\_20260731.csv); DESCRIPTION\_derivgermany\_techn\_monthly\_climate\_correction\_factor\_recent\_en.pdf states neither zone nor window semantics beyond 'calculation period'.

</details>
