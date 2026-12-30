# SMHI timestamps

SMHI timestamps in UTC. Which hours a daily value covers depends on the parameter.

- Mean temperature: the UTC day. Precipitation: 06 UTC to 06 UTC the next day. Maximum and minimum: 18 UTC the day before to 18 UTC.
- Snow depth is one reading at 06 UTC of the date.
- The hourly sunshine, global radiation and 12 hour extremes are stamped at the end of their period.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 1\_minute (readings) | instant |
| 1\_minute (means and sum) | not stated by SMHI: the position of a 1-minute value |
| 15\_minutes | not stated by SMHI; found by comparing the data: consistent with end |
| hourly: data (readings) | instant |
| hourly: data (10-minute wind) | not stated by SMHI: a 10-minute mean, without its position |
| hourly: data (wind\_gust\_max, precipitation\_amount) | not stated by SMHI; found by comparing the data: consistent with end |
| hourly: solar (sunshine and global radiation) | end of the hour; found by comparing the data |
| hourly: solar (long-wave radiation) | not stated by SMHI: an hourly mean, without its position |
| hourly: cloudiness (cloud layers) | instant |
| hourly: temperature\_extreme (12-hour extremes) | end of the twelve hours, at 06 and 18 UTC; found by comparing the data |
| daily (temperature\_air\_mean\_2m) | start of the UTC day, 00:00:01 to 24:00, labelled with it |
| daily (precipitation\_amount) | start: 06 UTC of D to 06 UTC of D+1, labelled D |
| daily (temperature\_air\_max\_2m, temperature\_air\_min\_2m) | end: 18 UTC of D-1 to 18 UTC of D, labelled D |
| daily (snow\_depth) | instant: the reading at 06 UTC of D, timestamped D 00:00 UTC |
| monthly (temperature\_air\_mean\_2m) | start of the UTC calendar month |
| monthly (precipitation\_amount) | start: 06 UTC on the 1st to 06 UTC on the next 1st |

<details>
<summary>Evidence</summary>

#### 1\_minute

- **observation/1\_minute**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Only the rolling 'latest-day' period is fetched for 1\_minute.

  Source time zone: UTC. Verified: partly.

  Source: Data-file header 'Datum;Tid (UTC);Lufttemperatur;Kvalitet' with description 'Lufttemperatur;momentanvärde varje minut' (Swedish: 'instantaneous value every minute'); parameter list summaries '1 minuts medel varje minut' (wind 47/48, visibility 51) and 'Nederbörd under en minut' (46). The cadence is the station's, whatever the listing says (seen on 2026-12-18, GH-4861): Abisko delivers 1,547 values a day, Stockholm-Bromma 25 (hourly), Umåker one every 5 minutes (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/45/station/98230/period/latest-day/data.csv, https://opendata-download-metobs.smhi.se/api/version/1.0.json). API docs only say: 'All dates in the JSON answers are in Unix time stamp.' (https://opendata.smhi.se/metobs/resources/data)

  Rows: readings; means and sum.

  Parameters, readings: temperature\_air\_2m, humidity\_relative, pressure\_air\_sea\_level, snow\_depth.

  Parameters, means and sum: visibility\_mean, wind\_speed\_mean, wind\_direction\_mean, precipitation\_amount.

  In full: differs (instant: temperature\_air\_2m, humidity\_relative, pressure\_air\_sea\_level, snow\_depth; not stated: visibility\_mean, wind\_speed\_mean and wind\_direction\_mean (1-minute means) and precipitation\_amount ('under en minut'), timestamp position unstated).

#### 15\_minutes

- **observation/15\_minutes**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' and tags it UTC; no shift.

  Source time zone: UTC. Verified: partly.

  Source: 'Nederbördsmängd;summa 15 min, 4 gånger/tim' with header 'Datum;Tid (UTC);Nederbördsmängd' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/14/station/188790/period/latest-months/data.csv), which does not say which end of the 15 minutes the timestamp is. Compared with the hourly sum (parameter 7, `latest-months`, read 2026-12-30), the four quarters ending at the hourly stamp match it best: 92 of 171 hours with precipitation at 188790 and 264 of 417 at 71420 to 0.05 mm, mean difference 0.05 and 0.04 mm, against 49 to 119 matches and 0.14 to 0.26 mm one quarter hour earlier or later. It aligns the two series and says nothing of their common stamp, which for the hourly sum is not stated either.

  In full: not stated (found by comparing the data: consistent with end).

#### hourly

- **observation/hourly (data)**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift.

  Source time zone: UTC. Verified: partly.

  Source: Header 'Datum;Tid (UTC);Lufttemperatur;Kvalitet' with 'Lufttemperatur;momentanvärde, 1 gång/tim' (instantaneous, once per hour) and 'Nederbördsmängd;summa 1 timme, 1 gång/tim' (sum 1 hour) (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/1/station/98230/period/latest-months/data.csv, https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/7/station/98230/period/latest-months/data.csv). Wind: parameters 3 and 4 read 'Vindriktning' and 'Vindhastighet' with 'medelvärde 10 min, 1 gång/tim' (mean of 10 min, once per hour; https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/3.json and /4.json), which does not say which end of the 10 minutes the timestamp is, so it is not filed as an instant. Docs do not say whether a sum/mean is timestamped at its start or end; the JSON period of latest-day begins at xx:00:01 and its first value is timestamped one hour later (observed 2026-10-10), which fits end-stamping but is not a statement.

  Rows: readings; 10-minute wind; wind\_gust\_max, precipitation\_amount.

  Parameters, readings: temperature\_air\_2m, temperature\_dew\_point\_2m, humidity\_relative, pressure\_air\_sea\_level, cloud\_cover\_total, visibility.

  Parameters, 10-minute wind: wind\_speed\_mean\_last\_10min, wind\_direction\_mean\_last\_10min.

  In full: differs (instant: temperature\_air\_2m, temperature\_dew\_point\_2m, humidity\_relative, pressure\_air\_sea\_level, cloud\_cover\_total, visibility; wind (wind\_speed\_mean\_last\_10min, wind\_direction\_mean\_last\_10min): a 10-min mean, its position relative to the timestamp not stated; wind\_gust\_max (hourly gust max) and precipitation\_amount (hourly precipitation sum): timestamp position unstated (found by comparing the data: consistent with end)).

- **observation/hourly (solar)**: Library: as for the dataset `data`.

  Source time zone: UTC. Verified: partly.

  Source: 'Solskenstid;summa 1 timme, 1 gång/tim' and 'medelvärde 1 timma, varje timme' (parameters 10, 11 and 24) with the header 'Datum;Tid (UTC)' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/11/station/180025/period/latest-months/data.csv), which do not say which end of the hour the timestamp is. Sunshine and global radiation ('summa 1 timme', 'medelvärde 1 timma'; parameters 10 and 11): the centre of the daily course, summed by hour over March and April, June and September of the whole `corrected-archive` of 180025 (20.4° E) and 86655 (16.1° E), lies at the stamp of solar noon plus half an hour, within 0.15 h, which is that of an end-stamped hour (read 2026-12-30). Long-wave radiation (parameter 24) has no such course.

  Rows: sunshine and global radiation; long-wave radiation.

  Parameters, sunshine and global radiation: sunshine\_duration, radiation\_global\_intensity\_mean.

  Parameters, long-wave radiation: radiation\_sky\_long\_wave\_intensity\_mean.

  In full: differs (end: sunshine\_duration, radiation\_global\_intensity\_mean (found by comparing the data); not stated: radiation\_sky\_long\_wave\_intensity\_mean).

- **observation/hourly (cloudiness)**: Library: as for the dataset `data`.

  Source time zone: UTC. Verified: yes.

  Source: 'Molnbas;lägsta molnlager, momentanvärde, 1 gång/tim' and 'Molnmängd;lägsta molnlager, momentanvärde, 1 gång/tim' (momentary, once per hour), and so for the second to fourth layer (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/28/station/188790/period/latest-months/data.csv, https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/29/station/188790/period/latest-months/data.csv).

  Rows: cloud layers.

  Parameters, cloud layers: cloud\_cover\_layer1, cloud\_cover\_layer2, cloud\_cover\_layer3, cloud\_cover\_layer4, cloud\_height\_layer1, cloud\_height\_layer2, cloud\_height\_layer3, cloud\_height\_layer4.

  In full: instant.

- **observation/hourly (temperature\_extreme)**: Library: as for the dataset `data`.

  Source time zone: UTC. Verified: partly.

  Source: 'Lufttemperatur;min, 2 gånger per dygn, kl 06 och 18' and 'Samplingstid = 12 timmar' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/26/station/188790/period/latest-months/data.csv), which does not say which 12 hours. 12 hour extremes ('min/max, 2 gånger per dygn, kl 06 och 18', 'Samplingstid = 12 timmar'; parameters 26 and 27): at 188790, 71420 and 180940 (`latest-months`, read 2026-12-30) no minimum lay above and no maximum below the hourly readings of the 12 hours before the stamp (0 of 251 to 260 each), against 101 to 118 for the 12 hours after it.

  Rows: 12-hour extremes.

  Parameters, 12-hour extremes: temperature\_air\_min\_2m\_last\_12h, temperature\_air\_max\_2m\_last\_12h.

  In full: end (found by comparing the data).

#### daily, temperature\_air\_mean\_2m

- **observation/daily**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Timestamped at 00:00 UTC of 'Representativt dygn'.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;medelvärde 1 dygn, 1 gång/dygn, kl 00' and rows 'Från Datum Tid (UTC);Till Datum Tid (UTC);Representativt dygn' -\> '2026-06-02 00:00:01;2026-06-03 00:00:00;2026-06-02' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/2/station/98230/period/latest-months/data.csv)

#### daily, precipitation\_amount

- **observation/daily**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Timestamped at 00:00 UTC of 'Representativt dygn' (6 h before the period starts).

  Source time zone: UTC. Verified: yes.

  Source: 'Nederbördsmängd;summa 1 dygn, 1 gång/dygn, kl 06' with row '2026-06-01 06:00:01;2026-06-02 06:00:00;2026-06-01' (Från/Till Datum Tid (UTC); Representativt dygn) (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/5/station/98230/period/latest-months/data.csv)

  In full: start (precipitation\_amount: sum 06:00 UTC D to 06:00 UTC D+1, labelled D).

#### daily, temperature\_air\_max\_2m, temperature\_air\_min\_2m

- **observation/daily**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Timestamped at 00:00 UTC of 'Representativt dygn' = the day the 24 h window ends.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;min, 1 gång per dygn' with row '2026-06-01 18:00:01;2026-06-02 18:00:00;2026-06-02' (`https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/19/station/98230/period/latest-months/data.csv`); same layout for max (`https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/20/station/98230/period/latest-months/data.csv`)

  In full: end (temperature\_air\_max\_2m, temperature\_air\_min\_2m: 18:00 UTC D-1 to 18:00 UTC D, labelled D).

#### daily, snow\_depth

- **observation/daily**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. This file has 'Datum'+'Tid (UTC)' and the parser gives the instant of the reading, 06:00 UTC; api.py truncates a daily timestamp to the day, so snow\_depth is timestamped 00:00 UTC of the date of its reading like the other daily parameters, and a one-day request (start=end=date) returns it (GH-2683, it was dropped while the timestamp was 06:00 UTC). The reading of 06:00 UTC on a date belongs to that date.

  Source time zone: UTC. Verified: yes.

  Source: 'Snödjup;momentanvärde, 1 gång/dygn, kl 06' with header 'Datum;Tid (UTC);Snödjup' and row '2026-06-02;06:00:00;0.00' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/8/station/98230/period/latest-months/data.csv)

  In full: instant (snow\_depth: the reading at 06:00 UTC of D, timestamped D 00:00 UTC).

#### monthly

- **observation/monthly**: Library: parser.py builds the timestamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Timestamped at 00:00 UTC on day 1 of 'Representativ månad'.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;medel, 1 gång per månad' row '2026-06-01 00:00:01;2026-07-01 00:00:00;2026-06' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/22/station/98230/period/latest-months/data.csv); 'Nederbördsmängd;summa, 1 gång per månad' row '2026-06-01 06:00:01;2026-07-01 06:00:00;2026-06' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/23/station/98230/period/latest-months/data.csv)

  Rows: temperature\_air\_mean\_2m; precipitation\_amount.

  In full: start (temperature\_air\_mean\_2m: UTC calendar month; precipitation\_amount: 06:00 UTC on the 1st to 06:00 UTC on the 1st of next month).

</details>
