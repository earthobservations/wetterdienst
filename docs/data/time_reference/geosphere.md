# GeoSphere timestamps

GeoSphere Austria timestamps in UTC. A daily value is dated with its day at 00:00 UTC, though its hours differ by parameter.

- Daily precipitation runs from 06:01 UTC of the date to 06:00 UTC of the next day; maximum and minimum temperature from 18:10 UTC the day before to 18:00 UTC; sunshine and radiation from 23 to 23 UTC.
- 10-minute and hourly precipitation ends at the timestamp, as comparing the data shows; for the other elements the position is not stated.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes (rr) | end, found by comparing with the 1 minute values |
| 10\_minutes (other parameters) | not stated by GeoSphere |
| hourly (rr) | end, found by comparing with the 10 minute values |
| hourly (tl, rf, p, cglo, so\_h, ff) | not stated by GeoSphere |
| daily (rr) | start: 06:01 UTC of D to 06:00 UTC of D+1 |
| daily (cglo\_j, so\_h, ffx) | start: 23 UTC of D-1 to 23 UTC of D (0 to 24 local mean time) |
| daily (tlmax, tlmin) | end: 18:10 UTC of D-1 to 18:00 UTC of D |
| daily (sh) | instant, at 06 UTC |
| daily (p, rf, vv, bewm) | differs by term: made of the readings at 06, 13 and 18 UTC |
| monthly | not stated by GeoSphere; found by comparing the data: start |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **observation/10\_minutes**: Library: API 'timestamps' ('2024-10-01T00:00+00:00') parsed with '%Y-%m-%dT%H:%M+%Z' and labelled UTC unchanged (geosphere/observation/api.py).

  Source time zone: UTC. Verified: partly.

  In full: differs (end: rr, found by comparing the data: the daily sum of the 1-minute values 06:01 to 06:00 UTC is the sum of the 10 minute timestamps in (06:00, 06:00 of the next day], 2,731 of 2,733 days at five stations and 1,000 of 1,002 days with rain, against 2,519 and 792 of 1,006 for [06:00, 06:00); the other parameters not stated)

  Source: "Zeitzone: UTC" (dataset page, German) \[time zone: UTC\] https://data.hub.geosphere.at/en/dataset/klima-v2-10min?lang=de ; parameter descriptions (https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-10min/metadata) say e.g. "Lufttemperatur in 2m Höhe, 10-Minuten-Messwert", "Sonnenscheindauer in Sekunden, 10-Minutensumme", no timestamp position. The 1d metadata describes the daily max as "Maximum der Zehnminutenwerte (tlmax) von 18:10 UTC Vortag - 18:00 UTC aktueller Tag" and rr as "06:01 UTC bis 06:00 UTC des Folgetags", which reads as 10-min values labelled by their end.

  Data check (not documentation), station 5904, Oct 2024: daily rr = sum of 10-min rr timestamped (D 06:00, D+1 06:00\] in 10/10 days (\[D 06:00, D+1 06:00): 6/10).

  Searched also DataHub-DE-Informationen-zu-Datenreihen.pdf and -zur-Datenqualität.pdf: no time statement.

  Measured on 2026-11-09 (GH-3134) at Wien Hohe Warte 105, Graz Universität 30, Innsbruck Universität 39, Klagenfurt Flughafen 48 and Linz Stadt 56, 2025-05-01 to 2026-10-31 (the library's values, key-less API): the daily rr ("24-Stundensumme der Einminutenwerte von 06:01 UTC bis 06:00 UTC des Folgetags") equals the sum of the 10 minute rr timestamped in (D 06:00, D+1 06:00] on 2,731 of 2,733 complete days (1,000 of 1,002 days with rain), within 0.05 mm, and the sum of those timestamped in [D 06:00, D+1 06:00) on 2,519 (792 of 1,006), so the 10 minute rr is labelled by the end of its 10 minutes. The other 10 minute parameters have no such 1-minute series to compare with and are not declared. The first test above covers 2025-05 to 2026-10; the same test on 2012 and on 2018 (the same five stations, the full years) fits less well but the same way: 1,690 of 1,818 days (93 %, 621 of 749 with rain) at the end-labelled window against 1,568 (86 %, 504 of 754) for the start-labelled one in 2012, 1,670 of 1,807 (92 %) against 1,537 (85 %) in 2018, and the hourly rr is the sum of the six timestamps ending at the hour in 43,861 of 43,861 hours of 2012 and 43,727 of 43,729 of 2018. The daily text of the source reads the same way ("Maximum der Zehnminutenwerte (tlmax) von 18:10 UTC Vortag - 18:00 UTC aktueller Tag": a 10 minute value is labelled by the end of its 10 minutes), so one answer holds for the years served.

  Rows: rr; other parameters.

#### hourly

- **observation/hourly**: Library: API 'timestamps' ('2024-10-01T00:00+00:00') parsed with '%Y-%m-%dT%H:%M+%Z' and labelled UTC unchanged (geosphere/observation/api.py).

  Source time zone: UTC. Verified: partly.

  In full: differs (end: rr, found by comparing the data: the sum of the six 10 minute timestamps that end at the timestamp, 65,862 of 65,862 hours at five stations and 5,080 of 5,080 with rain; tl, rf, p, cglo, so\_h, ff not stated)

  Source: "Zeitzone: UTC" (dataset page, German) \[time zone: UTC\] https://data.hub.geosphere.at/dataset/klima-v2-1h ; descriptions e.g. "Niederschlag, Stundensumme", "Lufttemperatur in 2m Höhe, Stunden-Messwert" (klima-v2-1h/metadata) - no timestamp position.

  Data check (not documentation), 5904 Oct 2024: hourly rr at H = sum of 10-min rr timestamped H-50..H in 56/56 wet hours (\[H, H+1h): 7); hourly tl at H = 10-min tl at H (385/385).

  Measured on 2026-11-09 (GH-3134) at the five stations of the 10 minute row, 2025-05-01 to 2026-10-31: the hourly rr is the sum of the six 10 minute rr timestamped H-50 to H in 65,862 of 65,862 hours (5,080 of 5,080 with rain, within 0.05 mm; 94 % to 95 % for the window moved by 10 min, the dry hours), so with the 10 minute rr labelled by its end (above) the hour ends at the timestamp. Not declared: tl, rf and p equal the 10 minute value of the same timestamp (59,780 of 59,780, 59,731 of 59,732 within 0.5, 59,607 of 59,607 hours), cglo equals the mean of the six 10 minute cglo (98.8 %), so\_h 83 % of the sum of the 10 minute so and ff 50 % of the mean of the 10 minute ff within 0.05 (the hourly rounding), but the position of the 10 minute value they are taken from is not stated. Hourly tl of Wien Hohe Warte 105 against NOAA GHCNh Wien/Hohe Warte, 448 hours of 2025-06-01 to 20: mean absolute difference 0.23 K at the timestamp, 1.10 K and 0.82 K one hour before and after (so the hourly tl is the value of the timestamp, the 10 minute tl of the same timestamp as measured above, and not a mean over the hour).

  Rows: rr; tl, rf, p, cglo, so\_h, ff.

#### daily

- **observation/daily**: Library: API 'timestamps' ('2024-10-01T00:00+00:00') parsed with '%Y-%m-%dT%H:%M+%Z' and labelled UTC unchanged (geosphere/observation/api.py); The D 00:00 label is kept; no window is rebuilt.

  Source time zone: UTC. Verified: yes.

  Source: "Zeitzone: UTC" (dataset page, German) \[time zone: UTC\] https://data.hub.geosphere.at/en/dataset/klima-v2-1d?lang=de ; parameter descriptions (German) from https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d/metadata : rr "Niederschlag, 24-Stundensumme der Einminutenwerte von 06:01 UTC bis 06:00 UTC des Folgetags" \[from 06:01 UTC to 06:00 UTC of the following day\]; tlmax "Lufttemperatur in 2m Höhe, Maximum der Zehnminutenwerte (tlmax) von 18:10 UTC Vortag - 18:00 UTC aktueller Tag" \[18:10 UTC previous day - 18:00 UTC current day\]; cglo\_j "kalibrierte 24-Stundensumme aus den Stundenwerten 0-24 Uhr MOZ (23 Vortag - 23 Tag UTC)"; p\_mittel "Tagesmittel aus den Beobachtungsterminen I,II,III (06,13,18 UTC)"; tl\_mittel "Mittelwert berechnet aus (tlmax + tlmin)/2".

  Data check: rr matches the 10-min sums over (D 06:00, D+1 06:00\] 10/10, tlmax/tlmin the 10-min extremes over (D-1 18:00, D 18:00\] 15/15 (UTC day 13/15, 8/15).

  Rows: rr; cglo\_j, so\_h, ffx; tlmax, tlmin; sh; p, rf, vv, bewm.

  In full: differs (timestamp D 00:00 UTC names day D; start: rr D 06:01-\>D+1 06:00 UTC, cglo\_j, so\_h, ffx D-1 23-\>D 23 UTC (0-24 MOZ, the source's day D); end: tlmax, tlmin D-1 18:10-\>D 18:00 UTC; instant: sh at 06 UTC; p/rf/vv/bewm terms 06,13,18 UTC).

#### monthly

- **observation/monthly**: Library: API 'timestamps' ('2024-10-01T00:00+00:00') parsed with '%Y-%m-%dT%H:%M+%Z' and labelled UTC unchanged (geosphere/observation/api.py).

  Source time zone: UTC. Verified: partly.

  Source: "Zeitzone: UTC" (dataset page, German) \[time zone: UTC\] https://data.hub.geosphere.at/en/dataset/klima-v2-1m?lang=de ; rr "Niederschlag, Monatssumme aus 24-Stundensummen zum Terminwert I (6 UTC)" (klima-v2-1m/metadata). Docs silent on the timestamp position; data check (not documentation): monthly rr timestamped 2024-09-01 = 242.0 mm = sum of the September daily rr (242.4), 2024-10-01 = 44.0 = October (44.1), so the timestamp is the first day of the month it describes.

</details>
