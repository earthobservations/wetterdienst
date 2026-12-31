# HungaroMet timestamps

HungaroMet timestamps in UTC. 10-minute and hourly sums and means end at the timestamp; the daily day runs from 23 UTC the day before to 23 UTC, all year.

- Daily precipitation runs from about 06 UTC to 06 UTC, maximum and minimum temperature from 18 UTC the day before to 18 UTC.
- The rain-gauge network (`rain`) keeps local Hungarian time: its day starts at 06:45.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes: data (interval values) | end, found by comparing with the hourly values |
| 10\_minutes: data (t, v, p, u) | instant |
| 10\_minutes: wind | end, found by comparing with the hourly values: the 10 minutes before the timestamp (fs, fsd, fx, fxd) |
| hourly (interval values) | end |
| hourly (instantaneous values) | instant; before 2020-12 the reading 20 minutes before the timestamp |
| daily: data (rau) | start: 05:40 UTC of D to 05:40 UTC of D+1 |
| daily: data (tn, tx) | end: 18:00 UTC of D-1 to 18:00 UTC of D |
| daily: data (other parameters) | start of the CET day D |
| daily: rain (r, rf1, rf2) | start: the 24 hours from 06:45 of date D |
| daily: rain (rh) | instant: the snow depth at 06:45 of date D |
| monthly | start of the month, at 00:00 UTC of its first day; aggregates its days |

<details>
<summary>Evidence</summary>

#### 10\_minutes: data

- **observation/10\_minutes (data)**: Library: `Time` (`YYYYMMDDHHmm`) is read as UTC and not shifted, so a row is timestamped with the end of the ten minutes it covers (hungaromet/observation/parser.py).

  Source time zone: UTC. Verified: yes.

  In full: differs (end: r, ta, tn, tx, sr, fs, fsd, fx, fxd, et5, et10, et20, et50, et100, tviz; instant: t, v, p, u; found by comparing the data: the hourly r and ta of the timestamp H are the sum and the mean of the six 10 minute values timestamped H-50 to H, 8,495 of 8,495 hours at 13711 in 2026)

  Source: "Time mérési időpont (UTC) YYYYMMDDHHmm" \[Time: time of the measurement (UTC)\], "r tízperces csapadékösszeg" \[ten-minute precipitation total\], "ta elmúlt 10 perc átlaghőmérséklete" \[mean temperature of the last 10 minutes\], "t pillanatnyi hőmérséklet" \[instantaneous temperature\] (https://odp.met.hu/climate/observations_hungary/10_minutes/historical/Leiras_automata_10perces-HABP_10M_hist-hu.pdf, read 2026-12-21). The position of the timestamp is not stated; measured on 2026-12-21 at 13711 (2026-01-01 to 2026-12-20, 8,495 hours with all six values): the hourly `r` timestamped H is the sum of the six 10 minute `r` timestamped H-50 to H and the hourly `ta` their mean in every hour, so a 10 minute timestamp ends its interval; the stations and years of the note of the hourly data show the same. `sr` is the mean power over the ten minutes in W/m². `et5` to `et100` and `tviz` are "tízperces" values of the depth and are taken as the ten minutes before the timestamp; the documentation states no statistic for them. The `Q_` columns are "fejlesztésre fenntartva" \[reserved for development\] and empty.

  Rows: interval values; t, v, p, u.

  Parameters, interval values: r, ta, tn, tx, sr, fs, fsd, fx, fxd, et5, et10, et20, et50, et100, tviz.

#### 10\_minutes: wind

- **observation/10\_minutes (wind)**: Library: as the other 10 minute data (`Time` is UTC and is the end of the interval, hungaromet/observation/parser.py).

  Source time zone: UTC. Verified: yes.

  In full: end (the 10 minutes before the timestamp: fs, fsd, fx, fxd; found by comparing the data: the hourly f of H is the mean of the six fs timestamped H-50 to H and the hourly fx their maximum, 8,495 of 8,495 hours at 36100 in 2026)

  Source: "tízperces átlagos szélsebesség", "tízperces maximális széllökés" \[ten-minute mean wind speed, ten-minute maximum gust\] (https://odp.met.hu/climate/observations_hungary/10_minutes_wind/historical/Leiras_automata_10perces_szel-HABP_10MWIND_hist-hu.pdf, read 2026-12-21).

  Measured on 2026-12-21 at 36100 (a station of both products, whose `fs` of the wind product equals the `fs` of the other at 50,976 of 50,976 timestamps), 2026-01-01 to 2026-12-20: the hourly `f` of the timestamp H is the mean of the six `fs` timestamped H-50 to H and the hourly `fx` is the maximum of the six `fx`, 8,495 of 8,495 hours, so the 10 minute timestamp ends the interval.

#### hourly

- **observation/hourly**: Library: `Time` is read as UTC and not shifted (hungaromet/observation/parser.py).

  Source time zone: UTC. Verified: yes.

  In full: differs (end: r, ta, tn, tx, sr, fs, fsd, f, fd, fx, fxd; instant: t, v, p, p0, u, et5, et10, et20, et50, et100, tviz, we; found by comparing the data: r, ta, tn, tx, f, sr and fx are over the hour (H-1 h, H] at every date, 13704, 13711, 14805, 38605; the instant values equal the 10 minute value of the timestamp from 2020-12-01 00:00 UTC and that of the timestamp minus 20 minutes before it)

  Source: "Time mérési időpont (UTC)", "r órás csapadékösszeg" \[hourly precipitation total\], "ta elmúlt óra átlaghőmérséklete" \[mean temperature of the last hour\], "t órás pillanatnyi hőmérséklet" \[hourly instantaneous temperature\], "p órás pillanatnyi műszerszinti légnyomás" \[hourly instantaneous station pressure\] (https://odp.met.hu/climate/observations_hungary/hourly/historical/Leiras_automata_oras-HABP_1H_hist-hu.pdf, read 2026-12-21).

  Measured on 2026-12-21 against the 10 minute files of 13704 (2002 to 2004), 38605 (2002 to 2025), 14805 (2014 to 2025), 55502 and 46303 (2004): `r`, `ta`, `tn`, `tx`, `fx`, `f` and `sr` (0.36 times the mean of the six W/m² values) are over the hour that ends at the timestamp, at every date. The instantaneous values (`t`, `p`, `u`, `v`, `fs`, `fsd`, `et5` to `et100`) equal the 10 minute value of the same timestamp from the timestamp 2020-12-01 00:00 UTC on and, before it, the 10 minute value timestamped 20 minutes before the timestamp (the last day with the shift is 2020-11-30 at 14805 and 38605); the library does not move them, so before that date an hourly instant value is the one of 20 minutes earlier than its timestamp says. `we` ("pillanatnyi időkép kódja") has no 10 minute value, so whether it lags in the same way is not known.

  Rows: interval values; instantaneous values.

  Parameters, interval values: r, ta, tn, tx, sr, fs, fsd, f, fd, fx, fxd.

  Parameters, instantaneous values: t, v, p, p0, u, et5, et10, et20, et50, et100, tviz, we.

#### daily: data

- **observation/daily (data)**: Library: `Time` (`YYYYMMDD`) is the date, timestamped at 00:00 UTC (hungaromet/observation/parser.py).

  Source time zone: UTC. Verified: partly.

  In full: differs (start: rau, t, v, p, p0, u, sr, f, fx, fxd, upe, et5, et10, et20, et50, et100, tviz; end: tn, tx; the day D of the timestamp is the CET day (D-1 23:00, D 23:00] UTC for the means, sums and gusts, the window of rau is D 05:40 to D+1 05:40 UTC, and the window of tn and tx is D-1 18:00 to D 18:00 UTC)

  Source: the table lists the "vonatkozási időszak (UTC)" \[period of reference (UTC)\] of the columns: "rau napi csapadékösszeg: adott nap 06 óra - következő nap 06 óra", "tn napi minimumhőmérséklet: előző nap 18 óra - adott nap 18 óra", "tx napi maximumhőmérséklet: előző nap 18 óra - adott nap 18 óra" \[rau: 06 of the day to 06 of the next day; tn, tx: 18 of the day before to 18 of the day\] (https://odp.met.hu/climate/observations_hungary/daily/historical/Leiras_automata_napi-HABP_1D_hist-hu.pdf, read 2026-12-21); the other columns state no window.

  Measured on 2026-12-21 at 13704 (2005 to 2025) against the hourly files: `t` is the mean of the 24 hourly `ta` timestamped 00:00 to 23:00 UTC of the date and `p`, `p0`, `u`, `et5` are the means of the 24 hourly values of those timestamps (100 %, `v` 98.7 %); `sg`, `fs`, `f`, `fx` and `tsn24` cover (D-1 23:00, D 23:00] UTC, a CET day without daylight saving time, so the day D is the source's own and the date is its start; `upe` (potential evaporation) has no hourly column to measure its day against and is taken as the others; `sr` is the sum of the 24 hourly values. `rau` covers D 05:40 to D+1 05:40 UTC, not the 06:00 of the documentation (06:00 matches 90 to 95 % of the days, 05:40 all of them), so it starts on the date. `tn` and `tx` cover D-1 18:00 to D 18:00 UTC and end on the date.

  Rows: rau; tn, tx; other parameters.

  Parameters, other parameters: t, v, p, p0, u, sr, f, fx, fxd, upe, et5, et10, et20, et50, et100, tviz.

#### daily: rain

- **observation/daily (rain)**: Library: `Time` (`YYYYMMDD`) is the date, timestamped at 00:00 UTC (hungaromet/observation/parser.py).

  Source time zone: local time (HLT). Verified: yes.

  Source: "vonatkozási időszak (HLT)" \[period of reference (HLT, the local time)\], "r napi csapadékösszeg: adott nap 06:45 - következő nap 06:45", "rh pillanatnyi hóvastagság: adott nap 06:45", "rf1 napi csapadékalak: adott nap 06:45 - következő nap 06:45", "rf2 napi másodlagos csapadékalak: adott nap 06:45 - következő nap 06:45" \[r: daily total from 06:45 of the day to 06:45 of the next; rh: snow depth now, at 06:45 of the day; rf1, rf2: form and secondary form of the precipitation of the same window\] (https://odp.met.hu/climate/observations_hungary/daily_rain/historical/Leiras_napi_csapakekmero-HABP_1RD_hist-hu.pdf, read 2026-12-21). The window is given in local time (the documentation does not say whether it follows daylight saving time) and is kept as the date's own. `rh` is a depth in centimetres or a code (-3 patches, -2 under 0.5 cm, -1 not measurable), which is null with its text in `quality_flags`.

  Rows: r, rf1, rf2; rh.

  In full: differs (start: r, rf1, rf2, the 24 hours from 06:45 of the date; instant: rh, the snow depth at 06:45 of the date).

#### monthly

- **observation/monthly**: Library: `Time` (`YYYYMM`) is read as the first day of the month at 00:00 UTC (hungaromet/observation/parser.py).

  Source time zone: UTC. Verified: partly.

  Source: "Time mérési időpont YYYYMM", "rau havi csapadékösszeg" \[monthly precipitation total\], "t havi átlaghőmérséklet" \[monthly mean temperature\] (https://odp.met.hu/climate/observations_hungary/monthly/historical/Leiras_automata_havi-HABP_1MO_hist-hu.pdf, read 2026-12-21).

  Measured on 2026-12-21 at 13711 (2026-01 to 2026-04): the monthly `rau` and `t` are the sum and the mean of the daily values of the days of that month (2026-01: 22.8 mm, the sum of 31 days, and -1.6 degC, the mean of the 31 daily values, -1.63), and a month for which the daily files miss a day of an element has no value of it (all 2026 months of 13711 and 2002-01 to 2004-02 of 13704 agree with the daily files; the closing month of 13704, 2004-03, is the one exception: it has values that its 16 daily values do not account for, e.g. `rau` 46.5 mm against 14.6 mm).

  In full: start (the month of the timestamp, as the aggregate of its days: the first day of the month at 00:00 UTC).

</details>
