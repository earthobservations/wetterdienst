# FMI timestamps

FMI timestamps in UTC. Values at the timestamp are instantaneous; for means, maxima and sums FMI does not state the position.

- Comparing the data shows that the 10 minute and hourly aggregates end at the timestamp.
- Daily windows found in the data: maximum and minimum from 18 UTC the day before to 18 UTC, rain from 06 UTC of the date to 06 UTC the next day.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| hourly (t2m, td, rh, p\_sea, vis) | instant: the value at the timestamp |
| hourly (ws\_10min, wd\_10min, wg\_10min, r\_1h) | not stated by FMI; found by comparing the data: the 10 minutes or the hour before the timestamp |
| daily (tmax, tmin) | not stated by FMI; found by comparing the data: 18 UTC of D-1 to 18 UTC of D, labelled D |
| daily (rrday) | not stated by FMI; found by comparing the data: 06 UTC of D to 06 UTC of D+1, labelled D |
| daily (other parameters) | not stated by FMI |

<details>
<summary>Evidence</summary>

#### hourly

- **observation/hourly**: Library: parser.py parses 'Time' (…Z) as UTC.

  Source time zone: UTC. Verified: partly.

  Source: "What time zone is used in the open data? UTC time is used in the open data and in the Download observations service as well." (https://en.ilmatieteenlaitos.fi/open-data-questions); ObservableProperty metadata: t2m 'avg' 'PT1M', r\_1h 'acc' 'PT1H', ws\_10min 'avg' 'PT10M', wg\_10min 'max' 'PT10M' (https://opendata.fmi.fi/meta?observableProperty=observation&param=t2m,r_1h,ws_10min,wg_10min&language=eng).

  Searched both FAQ pages, the stored-query descriptions and the WFS manual: no statement whether aggregates are timestamped at start or end.

  Data check (not documentation), Helsinki-Vantaa airport 100968, 2025-06-01 to 08, the 10-minute series of the same WFS (timestep=10): r\_1h at H equals the sum of ri\_10min/6 timestamped H-50..H in 9 of 9 wet hours (H..H+50: 1 of 9), so the hour is the one before the timestamp; t2m of the hourly series against NOAA GHCNh Helsinki-Seutula, 457 hours of 2025-06-01 to 20: mean absolute difference 0.04 K at the timestamp, 0.85 K one hour either side.

  Rows: t2m, td, rh, p\_sea, vis; ws\_10min, wd\_10min, wg\_10min, r\_1h.

  In full: differs (instant (value at the timestamp, t2m 'avg PT1M'): t2m, td, rh, p\_sea, vis; not stated: ws\_10min, wd\_10min, wg\_10min ('PT10M') and r\_1h ('acc PT1H'), timestamp position unstated (found by comparing the data: end, the 10 minutes and the hour before the timestamp)).

#### daily

- **observation/daily**: Library: parser.py parses 'Time' (e.g. 2025-03-30T00:00:00Z) as UTC unchanged; bounds astimezone(UTC) (api.py); 365-day windows.

  Source time zone: UTC. Verified: partly.

  Source: "What time zone is used in the open data? UTC time is used in the open data and in the Download observations service as well." (https://en.ilmatieteenlaitos.fi/open-data-questions); stored query 'fmi::observations::weather::daily::simple' says only 'Daily weather observations from weather stations.' and the metadata gives tday 'avg P1D', tmax/tmin 'max'/'min' 'PT24H', rrday 'sum' 'PT24H', snow 'instant' 'P1D' — no window. Empirical (Helsinki 100971, 2025-03-29..31,): rrday labelled D equals the 06 UTC D -\> 06 UTC D+1 sum of r\_1h (0.3/0.9~0.8/0.0); tmin labelled 2025-03-31 (4.9) is above the UTC-day 10-min minimum (4.4), so tmin is not a 00-24 UTC value; tday is closest to the UTC-day mean. Not a documented definition.

  Rows: tmax, tmin; rrday; other parameters.

  In full: not stated (found by comparing the data: tmax/tmin the 24 h 18 UTC D-1 to 18 UTC D, rrday 06 UTC D to 06 UTC D+1, labelled D).

</details>
