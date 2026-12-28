# FMI timestamps

FMI stamps in UTC. Values at the stamp are instantaneous; for means, maxima and sums FMI does not state the position.

- Observed: the 10 minute and hourly aggregates end at the stamp.
- Observed daily windows: maximum and minimum from 18 UTC the day before to 18 UTC, rain from 06 UTC of the date to 06 UTC the next day.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| hourly | data | UTC | mixed (instant (value at the stamp, t2m 'avg PT1M'): t2m, td, rh, p\_sea, vis; not stated: ws\_10min, wd\_10min, wg\_10min ('PT10M') and r\_1h ('acc PT1H'), stamp position unstated (observed: end, the 10 minutes and the hour before the stamp)) | partly |
| daily | data | UTC | unverified (observed: tmax/tmin the 24 h 18 UTC D-1 to 18 UTC D, rrday 06 UTC D to 06 UTC D+1, labelled D) | partly |

<details>
<summary>Evidence: hourly, data</summary>

- **observation/hourly (data)**: Library: parser.py parses 'Time' (…Z) as UTC.

  Source: "What time zone is used in the open data? UTC time is used in the open data and in the Download observations service as well." (https://en.ilmatieteenlaitos.fi/open-data-questions); ObservableProperty metadata: t2m 'avg' 'PT1M', r\_1h 'acc' 'PT1H', ws\_10min 'avg' 'PT10M', wg\_10min 'max' 'PT10M' (https://opendata.fmi.fi/meta?observableProperty=observation&param=t2m,r\_1h,ws\_10min,wg\_10min&language=eng).

  Searched both FAQ pages, the stored-query descriptions and the WFS manual: no statement whether aggregates are stamped at start or end.

  Data check (not documentation), Helsinki-Vantaa airport 100968, 2025-06-01 to 08, the 10-minute series of the same WFS (timestep=10): r\_1h at H equals the sum of ri\_10min/6 stamped H-50..H in 9 of 9 wet hours (H..H+50: 1 of 9), so the hour is the one before the stamp; t2m of the hourly series against NOAA GHCNh Helsinki-Seutula, 457 hours of 2025-06-01 to 20: mean absolute difference 0.04 K at the stamp, 0.85 K one hour either side.

</details>

<details>
<summary>Evidence: daily, data</summary>

- **observation/daily (data)**: Library: parser.py parses 'Time' (e.g. 2025-03-30T00:00:00Z) as UTC unchanged; bounds astimezone(UTC) (api.py); 365-day windows.

  Source: "What time zone is used in the open data? UTC time is used in the open data and in the Download observations service as well." (https://en.ilmatieteenlaitos.fi/open-data-questions); stored query 'fmi::observations::weather::daily::simple' says only 'Daily weather observations from weather stations.' and the metadata gives tday 'avg P1D', tmax/tmin 'max'/'min' 'PT24H', rrday 'sum' 'PT24H', snow 'instant' 'P1D' — no window. Empirical (Helsinki 100971, 2025-03-29..31,): rrday labelled D equals the 06 UTC D -\> 06 UTC D+1 sum of r\_1h (0.3/0.9~0.8/0.0); tmin labelled 2025-03-31 (4.9) is above the UTC-day 10-min minimum (4.4), so tmin is not a 00-24 UTC value; tday is closest to the UTC-day mean. Not a documented definition.

</details>
