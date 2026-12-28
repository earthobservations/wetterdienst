# IMGW timestamps

IMGW's timestamps are UTC. Daily values are dated by day, monthly ones by the first of the month.

- Synoptic stations: means cover the UTC day, precipitation runs from 06 UTC to 06 UTC, and the maximum and minimum temperature from 18 UTC the day before to 18 UTC.
- For the climate stations the zone of the observation terms is not stated.
- River stage and discharge: comparing the data shows a mean of the UTC day at automatic stations and a 06 UTC reading elsewhere.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## hydrology

| data | reference time |
| --- | --- |
| daily: hydrology (stage and discharge at automatic stations) | not stated by IMGW; found by comparing the data: the mean over UTC day D |
| daily: hydrology (observer stations, temperature\_water) | not stated by IMGW; found by comparing the data: the reading at 06 UTC of D |
| monthly: hydrology | start of the calendar month; means of daily values, extremes of all observations |

<details>
<summary>Evidence</summary>

#### daily: hydrology

- **hydrology/daily (hydrology)**: Library: hydrology/api.py maps the hydrological year/month index to calendar year/month (Nov=01 -\> year-1, month 11) and builds pl.datetime(year, month, day) 00:00 replace\_time\_zone('UTC'); Mapping checked against the file's own calendar-month field COMSCK: 351,742/351,742 rows agree (codz\_2022\_01, codz\_2024).

  Source time zone: UTC. Verified: partly.

  Source: Rocznik Hydrologiczny 2024 (pl), https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20hydrologiczny/Rocznik%20Hydrologiczny%202024.pdf: 'Dla stacji, w których prowadzona jest automatyczna rejestracja stanów wody wartościami dobowymi są wartości średnie chronologiczne z pomiarów rejestrowanych co 10 minut. 2. Dla stacji, w których pomiary wykonuje wyłącznie obserwator część tabeli z wartościami dobowymi zawiera stany wody z godziny 6 UTC.' / 'wartości dobowe przepływu odpowiadają stanom wody z godziny 6 UTC' / 'dobowych wartości temperatury, które pochodzą z pomiarów wykonywanych o godzinie 6 UTC' \[Translation: automatic stations: daily = chronological mean of 10-min records; observer stations: the 06 UTC reading (discharge from the 06 UTC stage); water temperature: measured at 06 UTC.\] The day bounds of the mean are NOT stated.

  Checked: codz\_2024 March 2024 stage equals the mean of IMGW 10-min telemetry (Arch/Telemetria/Hydro/2024/Hydro\_2024-03.zip) over the telemetry's calendar day in 94.6% of 20,360 station-days, 06-06 UTC 48.6%, Warsaw civil day 82.7%; telemetry clock is UTC: Meteo telemetry B00300S at Warszawa-Okecie matches the UTC s\_t temperatures at offset 0 (mean \|d\| 0.10 K vs 0.68-0.71 at +-1 h), and hydro telemetry has 02:00-02:50 on 2024-03-31 (no Warsaw civil time). Hydrological year: 'Rok hydrologiczny zaczyna się 1 listopada poprzedniego roku kalendarzowego, a kończy 31 października' (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_hydrologiczne/hydrologia_info_ogolne.txt).

  Rows: stage and discharge at automatic stations; observer stations, temperature\_water.

  In full: not stated (found by comparing the data: differs (stage/discharge at automatic stations: mean over the UTC day D; at observer stations and temperature\_water: instant 06 UTC D)).

#### monthly: hydrology

- **hydrology/monthly (hydrology)**: Library: hydrology/api.py hydrological-\>calendar month shift pl.datetime(year, month, 1) replace\_time\_zone('UTC'); extremity 1/2/3 -\> min/mean/max (api.py).

  Source time zone: not stated (daily values UTC-based, see daily row; month bounds not stated). Verified: partly.

  Source: MIES\_publiczne\_format.txt (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_hydrologiczne/miesieczne/MIES_publiczne_format.txt): 'MCWSKEX - Wskaźnik ekstremum (1 - minimum, 2 - średnia, 3 - maksimum)' ... 'MCMSCK - Miesiąc kalendarzowy' \[extremity indicator 1 min/2 mean/3 max; calendar month\]; Rocznik Hydrologiczny 2024 (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20hydrologiczny/Rocznik%20Hydrologiczny%202024.pdf): 'W wyborze stanów ekstremalnych uwzględnione są wszystkie obserwacje wykonane na stacji.' \[all observations at the station are used to select extremes\]. No time zone stated.

  Checked: CHAŁUPKI 149180020 Nov 2023 mean 141 = mean of daily stages 140.67; min 104 / max 179 lie outside the daily range 109..171 (sub-daily extremes).

  In full: start (calendar month; mean = mean of daily values, min/max = extremes of all observations in the month).

</details>

## meteorology

| data | reference time |
| --- | --- |
| daily: synop (daily means) | start: UTC day D, the mean of the 8 terms from 00 to 21 UTC |
| daily: synop (precipitation\_amount) | start: 06:01 UTC of D to 06:00 UTC of D+1, dated D |
| daily: synop (precipitation\_amount\_day, precipitation\_amount\_night) | start: 06 to 18 UTC of D, and 18 UTC of D to 06 UTC of D+1 |
| daily: synop (maximum and minimum temperatures) | end: 18:01 UTC of D-1 to 18:00 UTC of D, dated D |
| daily: synop (snow\_depth) | instant, at 06 UTC of D |
| daily: climate (precipitation\_amount) | start: 06 UTC of D to 06 UTC of D+1, dated D |
| daily: climate (temperature\_air\_mean\_2m) | not stated by IMGW; found by comparing the data: the mean (T06+T18+Tmax+Tmin)/4 of D |
| daily: climate (temperature\_air\_max\_2m, temperature\_air\_min\_2m) | not stated by IMGW: the window of Tmax and Tmin |
| daily: precipitation (precipitation\_amount) | start: 06 UTC of D to 06 UTC of D+1, dated D |
| daily: precipitation (snow\_depth, snow\_depth\_new) | not stated by IMGW: the time of the reading |
| monthly: synop | start of the calendar month, from its daily rows; precipitation runs 06 UTC to 06 UTC |
| monthly: climate, precipitation | not stated by IMGW; found by comparing the data: start of the calendar month |

<details>
<summary>Evidence</summary>

#### daily: synop, daily means

- **meteorology/daily (synop)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift.

  Source time zone: UTC. Verified: yes.

  Source: Rocznik Meteorologiczny 2024 (pl), https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20meteorologiczny/Rocznik%20Meteorologiczny%202024.pdf, sec. 1.1/2.2: 'Do opracowania Rocznika Meteorologicznego wykorzystano dane z 8 terminów pomiarowo-obserwacyjnych, przypadających na godziny: 00, 03, 06, 09, 12, 15, 18 i 21 czasu uniwersalnego UTC.' / 'Wartości średnie dobowe (śr) elementów meteorologicznych wyznaczono jako średnie arytmetyczne z 8 wartości terminowych o godzinie: 00, 03, 06, 09, 12, 15, 18 i 21 UTC' \[Translation: the 8 observation terms are at 00..21 UTC; daily means are the arithmetic mean of these 8 terms.\]

  Checked on the archive files: Warszawa-Okecie 2024 s\_d STD 366/366 and s\_d\_t TEMP 182/182 days equal the mean of the 00..21 UTC terms of the same date in s\_t. Applies to temperature\_air\_mean\_2m, humidity\_relative, wind\_speed, cloud\_cover\_total, pressure\_\*.

  Parameters, daily means: temperature\_air\_mean\_2m, humidity\_relative\_mean, wind\_speed\_mean, cloud\_cover\_total\_mean, pressure\_air\_site\_mean, pressure\_air\_sea\_level\_mean, pressure\_vapor\_mean.

  In full: start (UTC day D 00-24 UTC: daily means = mean of the 8 terms 00..21 UTC; timestamp D 00:00 UTC: temperature\_air\_mean\_2m, humidity\_relative\_mean, wind\_speed\_mean, cloud\_cover\_total\_mean, pressure\_air\_site\_mean, pressure\_air\_sea\_level\_mean, pressure\_vapor\_mean).

#### daily: synop, precipitation\_amount; precipitation\_amount\_day, precipitation\_amount\_night

- **meteorology/daily (synop)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift. The timestamp D 00:00 UTC lies 6 h before the period begins (same calendar date; no day shift).

  Source time zone: UTC. Verified: yes.

  Source: Rocznik Meteorologiczny 2024 (pl), https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20meteorologiczny/Rocznik%20Meteorologiczny%202024.pdf: 'Sumy dobowe opadu odnoszą się do umownej doby opadowej, trwającej od godziny 06.01 UTC dnia bieżącego do godziny 06.00 UTC dnia następnego.' \[Translation: daily precipitation sums refer to the conventional precipitation day from 06:01 UTC of the current day to 06:00 UTC of the next day.\]

  Checked: s\_d SMDB equals the sum of the 6-h amounts at 12,18 UTC D and 00,06 UTC D+1 on 145/145 wet days (end-day dating: 5/145); s\_d\_t WODZ = 12+18 UTC D 63/63, WONO = 00+06 UTC D+1 59/60.

  Rows: precipitation\_amount; precipitation\_amount\_day, precipitation\_amount\_night.

  In full: start (precipitation\_amount: 06:01 UTC D to 06:00 UTC D+1, dated D; precipitation\_amount\_day 06-18 UTC D, precipitation\_amount\_night 18 UTC D-06 UTC D+1, dated D).

#### daily: synop, maximum and minimum temperatures

- **meteorology/daily (synop)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift. The timestamp D 00:00 UTC lies inside the period (which began 18:01 UTC D-1).

  Source time zone: UTC. Verified: yes.

  Source: Rocznik Meteorologiczny 2024 (pl), https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20meteorologiczny/Rocznik%20Meteorologiczny%202024.pdf: 'Maksima i minima dobowe odnoszą się do umownej doby termicznej, trwającej od godziny 18.01 UTC dnia poprzedniego do godziny 18.00 UTC dnia bieżącego.' and for Tg 'Odnosi się ona do zdefiniowanej wyżej doby termicznej.' \[Translation: daily maxima/minima refer to the thermal day from 18:01 UTC of the previous day to 18:00 UTC of the current day; the ground minimum refers to the same day.\]

  Checked: s\_d TMAX/TMIN = max/min of the 12-h extremes reported at 06 and 18 UTC D on 366/366 days.

  Parameters, maximum and minimum temperatures: temperature\_air\_max\_2m, temperature\_air\_min\_2m, temperature\_air\_min\_0\_05m.

  In full: end (temperature\_air\_max\_2m, temperature\_air\_min\_2m, temperature\_air\_min\_0\_05m: 18:01 UTC D-1 to 18:00 UTC D, dated D).

#### daily: synop, snow\_depth

- **meteorology/daily (synop)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift. Timestamp D 00:00 UTC is 6 h before the reading.

  Source time zone: UTC. Verified: yes.

  Source: Rocznik Meteorologiczny 2024 (pl), https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20meteorologiczny/Rocznik%20Meteorologiczny%202024.pdf: 'Dobowa jej grubość (Sh) jest warstwą skumulowanej pokrywy śnieżnej, mierzonej codziennie o godzinie 06 UTC.' \[Translation: the daily snow depth is measured every day at 06 UTC.\]

  Checked: s\_d PKSN equals the 06 UTC s\_t PKSN of the same date on 22/23 snow days.

#### daily: climate

- **meteorology/daily (climate)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift.

  Source time zone: not stated (terms GG 06/12/18 in k\_t; their zone is not stated in k\_t\_format.txt or Opis.txt). Verified: partly.

  Source: IMGW Informator Meteorologiczny 2025-06A (pl), https://cmm.imgw.pl/wp-content/uploads/production/informator/202506A.pdf: '\*Pomiar opadu wykonywany jest o godz. 6:00 UTC (dla Polski lokalny czas zimowy +1 godz., lokalny czas letni +2 godz.) i obejmuje 24 godz. okres – od godz. 6:00 UTC dnia poprzedzającego pomiar do godz. 6:00 UTC w dniu wykonania pomiaru. Po wykonaniu pomiaru opadu jego wysokość zapisana zostaje pod datą dnia poprzedzającego' \[Translation: precipitation is measured at 06:00 UTC and covers 06:00 UTC of the previous day to 06:00 UTC of the measurement day; it is recorded under the previous day's date.\] NB the same bulletin elsewhere says a daily sum 'zapisywana jest pod datą końcową okresu sumowania' (recorded under the END date) -- contradictory. Format files k\_d\_format.txt / k\_d\_t\_format.txt / Opis.txt (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/) are silent on time zone and day bounds.

  Checked: k\_d\_t TEMP and k\_d STD = (T06+T18+TMAX+TMIN)/4 from k\_t on 1488/1488 station-days (March 2024); 2024 daily precipitation of LEGIONOWO (27 km) correlates with the Warszawa-Okecie synop at lag 0 r=0.90 vs 0.05/0.01 at lag -1/+1, 5 of 6 climate stations at 51-52N 20-21E peak at lag 0.

  Rows: precipitation\_amount; temperature\_air\_mean\_2m; temperature\_air\_max\_2m, temperature\_air\_min\_2m.

  In full: differs (start: precipitation\_amount 06 UTC D to 06 UTC D+1 dated D; temperature\_air\_mean\_2m = (T06+T18+Tmax+Tmin)/4 of D; temperature\_air\_max\_2m and temperature\_air\_min\_2m (Tmax/Tmin) window not stated).

#### daily: precipitation

- **meteorology/daily (precipitation)**: Library: src/wetterdienst/provider/imgw/meteorology/api.py builds the timestamp with pl.datetime(year, month, day) (00:00, naive) replace\_time\_zone('UTC') -- no zone conversion, no shift. Absent days are filled as 0 with `quality_flags` `11` on naive dates (meteorology/api.py) -- no zone involved.

  Source time zone: UTC (06 UTC reading, per IMGW bulletin). Verified: partly.

  Source: IMGW Informator Meteorologiczny 2025-06A (pl), https://cmm.imgw.pl/wp-content/uploads/production/informator/202506A.pdf: '\*Pomiar opadu wykonywany jest o godz. 6:00 UTC ... i obejmuje 24 godz. okres – od godz. 6:00 UTC dnia poprzedzającego pomiar do godz. 6:00 UTC w dniu wykonania pomiaru. Po wykonaniu pomiaru opadu jego wysokość zapisana zostaje pod datą dnia poprzedzającego' \[Translation: measured at 06 UTC over the preceding 24 h and recorded under the previous day's date\] (same bulletin contradicts this on another page, see climate row). o\_d\_format.txt is silent on time.

  Checked: all 22 o\_d stations at 51-52N 20-21E with \>=300 days in 2024 have their peak correlation with the Warszawa-Okecie synop SMDB (verified 06-06 UTC, dated D) at lag 0.

  Rows: precipitation\_amount; snow\_depth, snow\_depth\_new.

  In full: differs (start: precipitation\_amount 06 UTC D to 06 UTC D+1, dated D; snow\_depth/snow\_depth\_new reading time not stated).

#### monthly: synop

- **meteorology/monthly (synop)**: Library: meteorology/api.py timestamps pl.datetime(year, month, 1) 00:00 replace\_time\_zone('UTC').

  Source time zone: UTC. Verified: partly.

  Source: s\_m\_d\_format.txt / s\_m\_t\_format.txt (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/miesieczne/synop/) only say 'MC Miesiąc' \[month\]; Rocznik Meteorologiczny 2024 (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/Roczniki/Rocznik%20meteorologiczny/Rocznik%20Meteorologiczny%202024.pdf): 'wyrażone w \[°C\] i wyznaczone jako średnie arytmetyczne z wartości dobowych' \[monthly Tmax/Tmin means computed as arithmetic means of the daily values\].

  Checked: Warszawa-Okecie 2024-01..06 s\_m\_d SUMM/TMAX/TMIN/STM equal sum/max/min/mean of the s\_d rows dated in the month, 6/6 months.

  In full: start (calendar month = aggregate of the daily rows dated in the month; precipitation thus 06 UTC on the 1st to 06 UTC on the 1st of the next month).

#### monthly: climate, precipitation

- **meteorology/monthly (climate, precipitation)**: Library: meteorology/api.py timestamps pl.datetime(year, month, 1) 00:00 replace\_time\_zone('UTC').

  Source time zone: not stated. Verified: no.

  Source: k\_m\_d\_format.txt, k\_m\_t\_format.txt, o\_m\_format.txt (https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/miesieczne/) define 'MC Miesiąc' and 'Miesięczna suma opadów' without time zone or period bounds; searched Opis.txt, UWAGA!.txt, lista\_zmian.txt: silent. Not checked against daily data for these datasets.

  In full: not stated (found by comparing the data: start (calendar month; month bounds of the underlying days as in the daily rows -- not stated for these datasets)).

</details>
