# MeteoSwiss timestamps

MeteoSwiss timestamps in UTC. A sub-daily value ends at the timestamp; a day, month or year is timestamped at its start.

- Before 2018 hourly values follow the SYNOP schedule: the timestamp 16:00 covers 15:50 to 16:40.
- Daily precipitation and snow run from 06 UTC to 06 UTC the next day.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes | end of the preceding 10 minutes |
| hourly (since 2018) | end of the hour |
| hourly (before 2018) | differs by period: the SYNOP schedule, where 16:00 covers 15:50 to 16:40 |
| daily | start of the day; precipitation and snow from 06:00 UTC to 06:00 UTC |
| monthly | start of the month |
| annual | start of the year |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **observation/10\_minutes**: Library: reference\_timestamp parsed '%d.%m.%Y %H:%M' and labelled UTC unchanged (meteoswiss/observation/api.py).

  Source time zone: UTC. Verified: yes.

  Source: "All reference time stamps at MeteoSwiss are in UTC! Depending on the granularity the time stamp does define different intervals:" "t: The sum, mean or max/min of the last 10 minutes (ReferenceTS 16:00 = 15:50:01 to 16:00:00)" "for granularity t and h the time stamp defines the end of the measurement interval and for higher granularities (d, m and y) the time stamp defines the beginning of the interval!" https://opendatadocs.meteoswiss.ch/general/download

#### hourly

- **observation/hourly**: Library: reference\_timestamp parsed '%d.%m.%Y %H:%M' and labelled UTC unchanged (meteoswiss/observation/api.py); No distinction is made for pre-2018 hourly values.

  Source time zone: UTC. Verified: yes.

  Source: "All reference time stamps at MeteoSwiss are in UTC! Depending on the granularity the time stamp does define different intervals:" "h: The sum, mean or max/min of the last six 10min-values (ReferenceTS 16:00 = 15:10 to 16:00). Please note: Hourly values before 2018 were calculated differently based on the SYNOP schedule (ReferenceTS 16:00 = 15:50 to 16:40)!" "for granularity t and h the time stamp defines the end of the measurement interval and for higher granularities (d, m and y) the time stamp defines the beginning of the interval!" https://opendatadocs.meteoswiss.ch/general/download

  Rows: since 2018; before 2018.

  In full: differs (end of the hour since 2018; before 2018 the SYNOP schedule: timestamp 16:00 covers 15:50 to 16:40).

#### daily

- **observation/daily**: Library: reference\_timestamp parsed '%d.%m.%Y %H:%M' and labelled UTC unchanged (meteoswiss/observation/api.py).

  Source time zone: UTC. Verified: yes.

  Source: "All reference time stamps at MeteoSwiss are in UTC! Depending on the granularity the time stamp does define different intervals:" "d: For most parameters the sum, mean or max/min from 00:00 to 23:50 of the according date. Exception for precipitation and snow (manual measurement times used for consistency) where the interval is 6:00 UTC until 5:50 UTC tomorrow (ReferenceTS 22.6.2023 = 22.6.2023 6:10 UTC to 23.6.2023 6:00 UTC)" "for granularity t and h the time stamp defines the end of the measurement interval and for higher granularities (d, m and y) the time stamp defines the beginning of the interval!" https://opendatadocs.meteoswiss.ch/general/download

  In full: start (of the day; precipitation and snow 06:00 UTC to 06:00 UTC next day).

#### monthly

- **observation/monthly**: Library: reference\_timestamp parsed '%d.%m.%Y %H:%M' and labelled UTC unchanged (meteoswiss/observation/api.py).

  Source time zone: UTC. Verified: yes.

  Source: "All reference time stamps at MeteoSwiss are in UTC! Depending on the granularity the time stamp does define different intervals:" "m: The sum, mean or max/min of the whole month from 1st to last day of month (ReferenceTS 1.6.2023 = 1.6.2023 00:10 UTC to 30.6.2023 24:00 UTC)" "for granularity t and h the time stamp defines the end of the measurement interval and for higher granularities (d, m and y) the time stamp defines the beginning of the interval!" https://opendatadocs.meteoswiss.ch/general/download

#### annual

- **observation/annual**: Library: reference\_timestamp parsed '%d.%m.%Y %H:%M' and labelled UTC unchanged (meteoswiss/observation/api.py).

  Source time zone: UTC. Verified: yes.

  Source: "All reference time stamps at MeteoSwiss are in UTC! Depending on the granularity the time stamp does define different intervals:" "y: The sum, mean or max/min of the whole year (ReferenceTS 1.1.2023 = 1.1.2023 00:10 UTC to 31.12.2023 24:00 UTC)" "for granularity t and h the time stamp defines the end of the measurement interval and for higher granularities (d, m and y) the time stamp defines the beginning of the interval!" https://opendatadocs.meteoswiss.ch/general/download

</details>
