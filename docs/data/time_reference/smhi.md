# SMHI timestamps

SMHI stamps in UTC. Which hours a daily value covers depends on the parameter.

- Mean temperature: the UTC day. Precipitation: 06 UTC to 06 UTC the next day. Maximum and minimum: 18 UTC the day before to 18 UTC.
- Snow depth is one reading at 06 UTC of the date.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 1\_minute: data | mixed (instant: temperature\_air\_2m, humidity\_relative, pressure\_air\_sea\_level, snow\_depth; not stated: visibility\_mean, wind\_speed\_mean and wind\_direction\_mean (1-minute means) and precipitation\_amount ('under en minut'), stamp position unstated) |
| hourly: data | mixed (instant: temperature\_air\_2m, temperature\_dew\_point\_2m, humidity\_relative, pressure\_air\_sea\_level, cloud\_cover\_total, visibility; wind (wind\_speed\_mean\_last\_10min, wind\_direction\_mean\_last\_10min): a 10-min mean, its position relative to the stamp not stated; wind\_gust\_max (hourly gust max) and precipitation\_amount (hourly precipitation sum): stamp position unstated (observed: consistent with end)) |
| daily: data | start (temperature\_air\_mean\_2m: UTC day 00:00:01-24:00 labelled with that day) |
| daily: data | start (precipitation\_amount: sum 06:00 UTC D to 06:00 UTC D+1, labelled D) |
| daily: data | end (temperature\_air\_max\_2m, temperature\_air\_min\_2m: 18:00 UTC D-1 to 18:00 UTC D, labelled D) |
| daily: data | instant (snow\_depth: the reading at 06:00 UTC of D, stamped D 00:00 UTC) |
| monthly: data | start (temperature\_air\_mean\_2m: UTC calendar month; precipitation\_amount: 06:00 UTC on the 1st to 06:00 UTC on the 1st of next month) |

<details>
<summary>Evidence: 1 minute, data</summary>

- **observation/1\_minute (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Only the rolling 'latest-day' period is fetched for 1\_minute.

  Source time zone: UTC. Verified: partly.

  Source: Data-file header 'Datum;Tid (UTC);Lufttemperatur;Kvalitet' with description 'Lufttemperatur;momentanvärde varje minut' (Swedish: 'instantaneous value every minute'); parameter list summaries '1 minuts medel varje minut' (wind 47/48, visibility 51) and 'Nederbörd under en minut' (46). The cadence is the station's, whatever the listing says (seen on 2026-12-18, GH-4861): Abisko delivers 1,547 values a day, Stockholm-Bromma 25 (hourly), Umåker one every 5 minutes (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/45/station/98230/period/latest-day/data.csv, https://opendata-download-metobs.smhi.se/api/version/1.0.json). API docs only say: 'All dates in the JSON answers are in Unix time stamp.' (https://opendata.smhi.se/metobs/resources/data)

</details>

<details>
<summary>Evidence: hourly, data</summary>

- **observation/hourly (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift.

  Source time zone: UTC. Verified: partly.

  Source: Header 'Datum;Tid (UTC);Lufttemperatur;Kvalitet' with 'Lufttemperatur;momentanvärde, 1 gång/tim' (instantaneous, once per hour) and 'Nederbördsmängd;summa 1 timme, 1 gång/tim' (sum 1 hour) (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/1/station/98230/period/latest-months/data.csv, https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/7/station/98230/period/latest-months/data.csv). Wind: parameters 3 and 4 read 'Vindriktning' and 'Vindhastighet' with 'medelvärde 10 min, 1 gång/tim' (mean of 10 min, once per hour; https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/3.json and /4.json), which does not say which end of the 10 minutes the stamp is, so it is not filed as an instant. Docs do not say whether a sum/mean is stamped at its start or end; the JSON period of latest-day begins at xx:00:01 and its first value is stamped one hour later (observed 2026-10-10), which fits end-stamping but is not a statement.

</details>

<details>
<summary>Evidence: daily, mean temperature</summary>

- **observation/daily (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Stamped at 00:00 UTC of 'Representativt dygn'.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;medelvärde 1 dygn, 1 gång/dygn, kl 00' and rows 'Från Datum Tid (UTC);Till Datum Tid (UTC);Representativt dygn' -\> '2026-06-02 00:00:01;2026-06-03 00:00:00;2026-06-02' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/2/station/98230/period/latest-months/data.csv)

</details>

<details>
<summary>Evidence: daily, precipitation</summary>

- **observation/daily (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Stamped at 00:00 UTC of 'Representativt dygn' (6 h before the period starts).

  Source time zone: UTC. Verified: yes.

  Source: 'Nederbördsmängd;summa 1 dygn, 1 gång/dygn, kl 06' with row '2026-06-01 06:00:01;2026-06-02 06:00:00;2026-06-01' (Från/Till Datum Tid (UTC); Representativt dygn) (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/5/station/98230/period/latest-months/data.csv)

</details>

<details>
<summary>Evidence: daily, maximum and minimum</summary>

- **observation/daily (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Stamped at 00:00 UTC of 'Representativt dygn' = the day the 24 h window ends.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;min, 1 gång per dygn' with row '2026-06-01 18:00:01;2026-06-02 18:00:00;2026-06-02' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/19/station/98230/period/latest-months/data.csv); same layout for max (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/20/station/98230/period/latest-months/data.csv)

</details>

<details>
<summary>Evidence: daily, snow depth</summary>

- **observation/daily (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. This file has 'Datum'+'Tid (UTC)' and the parser gives the instant of the reading, 06:00 UTC; api.py truncates a daily stamp to the day, so snow\_depth is stamped 00:00 UTC of the date of its reading like the other daily parameters, and a one-day request (start=end=date) returns it (GH-2683, it was dropped while the stamp was 06:00 UTC). The reading of 06:00 UTC on a date belongs to that date.

  Source time zone: UTC. Verified: yes.

  Source: 'Snödjup;momentanvärde, 1 gång/dygn, kl 06' with header 'Datum;Tid (UTC);Snödjup' and row '2026-06-02;06:00:00;0.00' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/8/station/98230/period/latest-months/data.csv)

</details>

<details>
<summary>Evidence: monthly, data</summary>

- **observation/monthly (data)**: Library: parser.py builds the stamp from 'Datum'+'Tid (UTC)' (sub-daily) or 'Representativt dygn' / 'Representativ månad'+'-01' (daily/monthly) and tags it UTC with replace\_time\_zone; no shift. Stamped at 00:00 UTC on day 1 of 'Representativ månad'.

  Source time zone: UTC. Verified: yes.

  Source: 'Lufttemperatur;medel, 1 gång per månad' row '2026-06-01 00:00:01;2026-07-01 00:00:00;2026-06' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/22/station/98230/period/latest-months/data.csv); 'Nederbördsmängd;summa, 1 gång per månad' row '2026-06-01 06:00:01;2026-07-01 06:00:00;2026-06' (https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/23/station/98230/period/latest-months/data.csv)

</details>
