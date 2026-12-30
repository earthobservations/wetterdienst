# CHMI timestamps

CHMI timestamps in UTC. It does not state where a timestamp sits in its period; the positions below were found by comparing the data.

- 10-minute and hourly precipitation ends at the timestamp; the 10-minute temperature is the reading at the timestamp.
- Daily windows found in the data: precipitation from 06 UTC of the date, the maximum and minimum temperature the 24 hours to 20 UTC of the date, the gust the day in UTC+1.
- Monthly and annual timestamps are built by wetterdienst as the first day of the month or year.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes | not stated by CHMI; found by comparing the data: end, and T is the value at the timestamp |
| hourly | not stated by CHMI; found by comparing the data: end of the hour before the timestamp |
| daily (SRA) | not stated by CHMI; found by comparing the data: the 24 hours from 06 UTC of the date |
| daily (TMA, TMI) | not stated by CHMI; found by comparing the data: the 24 hours to 20 UTC of the date |
| daily (Fmax, Dmax) | not stated by CHMI; found by comparing the data: the day in UTC+1, 23 UTC of the day before to 23 UTC of the date |
| daily (other parameters) | not stated by CHMI |
| monthly | not stated by CHMI; wetterdienst sets the first day of the month |
| annual | not stated by CHMI; wetterdienst sets 1 January |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **observation/10\_minutes**: Library: DT parsed '%Y-%m-%dT%H:%MZ' and labelled UTC unchanged (chmi/observation/parser.py); month files (\<prefix\>-\<WSI\>-\<el\>-YYYYMM.csv) chosen from start/end converted to UTC first (api.py).

  Source time zone: UTC. Verified: partly.

  Source: Czech, section "Adresář now" (the historical\_csv section has no time statement): "V čase 00:02 byl 18. 6. 2024 vytvořen poslední soubor za předchozí den (17. 6. 2024) a data pro 18. 6. 2024 jsou postupně každou hodinu přepisována, v příkladu s časem 05:02 obsahují data od 00:00 do 04:50. Časy jsou v UTC." \[At 00:02 on 18.6.2024 the last file for the previous day was created and the data for 18.6.2024 are overwritten hourly; in the example at 05:02 they hold data from 00:00 to 04:50. Times are in UTC.\] https://opendata.chmi.cz/meteorology/climate/Klimatologicka_data_popis.pdf. The CSV timestamps carry a 'Z' (e.g. 2024-10-01T00:00Z).

  Searched the PDF (all 8 pages), metadata/meta1-4.csv: nothing on whether a timestamp is the start or end of its interval nor on the day definition.

  Data check (not documentation), Cheb 0-20000-0-11406, Oct 2024: a month file holds timestamps 01T00:00Z..31T23:50Z (UTC month); hourly SRA1H at H equals the sum of SRA10M timestamped H-50..H (87/88 hours), consistent with 10-min timestamps marking the end of the interval. Air temperature of Praha-Libuš 11520 against NOAA GHCNh Praha-Libuš, 212 full hours of 2025-06-01 to 10: mean absolute difference 0.045 K with the library's timestamp, 0.22 K and 0.24 K with it moved by -10 and +10 minutes, so the value is the instant at the timestamp.

  Wind, data check (not documentation), Praha-Ruzyně, Brno-Tuřany and Cheb, August 2025: `Casmax` of a 10-minute file runs from 1 to 600. On 93 of 93 station days the timestamp of the day's highest `Fmax`, less 10 minutes, plus its `Casmax` in seconds, is the clock time the daily `Casmax` gives in UTC+1 (to the minute); with the timestamp as the start of the 10 minutes, 0 of 93.

#### hourly

- **observation/hourly**: Library: As 10\_minutes: DT labelled UTC unchanged (parser.py), UTC month files (api.py).

  Source time zone: UTC. Verified: partly.

  Source: Czech, section "Adresář now" (the historical\_csv section has no time statement): "V čase 00:02 byl 18. 6. 2024 vytvořen poslední soubor za předchozí den (17. 6. 2024) a data pro 18. 6. 2024 jsou postupně každou hodinu přepisována, v příkladu s časem 05:02 obsahují data od 00:00 do 04:50. Časy jsou v UTC." \[At 00:02 on 18.6.2024 the last file for the previous day was created and the data for 18.6.2024 are overwritten hourly; in the example at 05:02 they hold data from 00:00 to 04:50. Times are in UTC.\] https://opendata.chmi.cz/meteorology/climate/Klimatologicka_data_popis.pdf. The CSV timestamps carry a 'Z' (e.g. 2024-10-01T00:00Z).

  Searched the PDF (all 8 pages), metadata/meta1-4.csv: nothing on whether a timestamp is the start or end of its interval nor on the day definition.

  Data check (not documentation): SRA1H timestamped H = sum of the 10-min SRA10M timestamped H-50..H in 87 of 88 wet hours (start-labelled reading: 11), i.e. the hour ending at H.

#### daily

- **observation/daily**: Library: Row picked by TIMEFUNC (AVG/06:00/20:00/00:00 per element, api.py); DT labelled UTC and truncated to 00:00 of its UTC date (parser.py), e.g. SRA '2024-10-02T06:00Z' -\> 2024-10-02 00:00 UTC.

  Source time zone: UTC. Verified: partly.

  Source: Czech, section "Adresář now" (the historical\_csv section has no time statement): "V čase 00:02 byl 18. 6. 2024 vytvořen poslední soubor za předchozí den (17. 6. 2024) a data pro 18. 6. 2024 jsou postupně každou hodinu přepisována, v příkladu s časem 05:02 obsahují data od 00:00 do 04:50. Časy jsou v UTC." \[At 00:02 on 18.6.2024 the last file for the previous day was created and the data for 18.6.2024 are overwritten hourly; in the example at 05:02 they hold data from 00:00 to 04:50. Times are in UTC.\] https://opendata.chmi.cz/meteorology/climate/Klimatologicka_data_popis.pdf. The CSV timestamps carry a 'Z' (e.g. 2024-10-01T00:00Z).

  Searched the PDF (all 8 pages), metadata/meta1-4.csv: nothing on whether a timestamp is the start or end of its interval nor on the day definition. meta2.csv SCHEDULE column only lists the terms, e.g. 'T,Teplota,°C,2.08,"AVG,06:00,13:00,20:00"'.

  Data checks (not documentation), Cheb Oct 2024: SRA (DT D 06:00Z) = sum of 10-min SRA10M over (D 06:00, D+1 06:00\] UTC in 10/10 wet days (the preceding 24 h: 0/10); TMA/TMI (DT D 20:00Z) = 10-min extremes over (D-1 20:00, D 20:00\] UTC (29/29, 24/29) better than the UTC day (27/29, 19/29); T AVG = (T06 + T13 + 2\*T20)/4 (2025-12-31: (-7.1-2.1-0.8)/4 = -2.5).

  Wind, data check (not documentation), Praha-Ruzyně, Brno-Tuřany and Cheb, 2 to 30 August 2025: the daily `Fmax` is the highest 10-minute `Fmax` of the day in UTC+1 on 29 of 29 days at each, and `Dmax` the 10-minute `Dmax` beside it; with the UTC day 28, 26 and 29 of 29.

  Rows: SRA; TMA, TMI; Fmax, Dmax; other parameters.

  In full: not stated (found by comparing the data: SRA the 24 h from 06 UTC of the timestamp's date, TMA/TMI the 24 h to 20 UTC of the timestamp's date, Fmax/Dmax the day in UTC+1, 23 UTC of the day before to 23 UTC of the date).

#### monthly

- **observation/monthly**: Library: Row picked by TIMEFUNCTION+MDFUNCTION; timestamp built as YEAR-MONTH-01 00:00 UTC from the YEAR/MONTH columns (parser.py), i.e. the library names the month by its first day.

  Source time zone: UTC. Verified: partly.

  Source: Czech: "Měsíční klimatologické charakteristiky (průměr, úhrn, maximum, minimum, počet charakteristických dní) odvozeny z denních klimatologických charakteristik jsou dostupná v adresáři /monthly/" \[monthly characteristics (mean, total, max, min, count of characteristic days) derived from the daily characteristics are in /monthly/\] https://opendata.chmi.cz/meteorology/climate/Klimatologicka_data_popis.pdf. The file has YEAR,MONTH columns, no timestamp; a month is the set of its daily values, whose day definition is unverified (see daily).

#### annual

- **observation/annual**: Library: Row picked by TIMEFUNCTION+MDFUNCTION; timestamp built as YEAR-01-01 00:00 UTC (parser.py).

  Source time zone: UTC. Verified: partly.

  Source: Czech: "Roční klimatologické charakteristiky (průměr, úhrn, maximum, minimum, počet charakteristických dní) jsou dostupná v adresáři /yearly/ v adresářích po charakteristikách" \[annual characteristics ... are in /yearly/\] https://opendata.chmi.cz/meteorology/climate/Klimatologicka_data_popis.pdf. File has a YEAR column only; no time zone/period definition stated.

</details>
