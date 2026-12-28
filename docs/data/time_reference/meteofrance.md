# Météo-France timestamps

Météo-France's metropolitan timestamps are UTC. SYNOP reports are UTC everywhere. In the `observation` network the overseas departments timestamp in a fixed local time, which wetterdienst converts to UTC for sub-daily values.

- A daily or monthly value keeps its own date.
- Daily precipitation runs from 06 to 06 the next day. Comparing the data shows: maximum temperature 06 to 06 the next day, minimum temperature 18 the day before to 18.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## synop

| data | reference time |
| --- | --- |
| subdaily (readings) | instant |
| subdaily (dd, ff) | not stated by Météo-France: a 10-minute mean, without its position |
| subdaily (window values) | end of the preceding window, from 10 minutes to 24 hours |

<details>
<summary>Evidence</summary>

#### subdaily, readings; dd, ff

- **synop/subdaily**: Library: synop/api.py parses validity\_time with '%Y-%m-%dT%H:%M:%SZ' and replace\_time\_zone('UTC') (no shift); yearly files picked by UTC year of start/end (synop/api.py); bounds naive-\>UTC, closed both (model/request.py, model/values.py).

  Source time zone: UTC. Verified: partly.

  Source: "validity\_time \| date et heure de la mesure réalisée par le capteur \| car \| ISO 8601/UTC AAAA-MM-DDTHH:MM:SSZ" (French) = "date and time of the measurement made by the sensor, ISO 8601/UTC"; "t température", "dd direction du vent moyen 10 min", "ff vitesse du vent moyen 10 min" (French) = "direction of the mean wind over 10 min", "speed of the mean wind over 10 min": which end of the 10 minutes the timestamp is is not stated (only raf10 says "sur les 10 dernières minutes"). https://static.data.gouv.fr/resources/archive-synop-omm/20260422-141723/observations-descriptif-technique-donnees-synop-omm-20260420.pdf . Cross-check: hourly T/TD/U/PMER/PSTAT/FF/DD of Paris-Montsouris 75114001 equal SYNOP 07156 at lag 0 (mean\|diff\| 0.0-0.03).

  Rows: readings; dd, ff.

  Parameters, readings: t, td, u, vv, n, pres, pmer.

  In full: differs (instant for t/td/u/vv/n/pres/pmer; wind dd/ff: a 10-min mean, its position relative to the timestamp not stated).

#### subdaily, window values

- **synop/subdaily**: Library: Same as above: validity\_time parsed as UTC, no shift (synop/api.py).

  Source time zone: UTC. Verified: partly.

  Source: "rr1 précipitations sur la dernière heure", "rr3 précipitations dans les 3 dernières heures" ... "rr24 précipitations dans les 24 dernières heures", "raf10 rafales sur les 10 dernières minutes", "tn24 température minimale sur 24 heures", "tx24 température maximale sur 24 heures" (French) = "precipitation over the last hour / last 3 ... 24 hours", "gusts over the last 10 minutes", "min/max temperature over 24 hours" (https://static.data.gouv.fr/resources/archive-synop-omm/20260422-141723/observations-descriptif-technique-donnees-synop-omm-20260420.pdf). The PDF does not say tn24/tx24 end at the timestamp; established by comparison: Embrun 07591 tn24/tx24/rr24 equal min/max/sum of hourly TN/TX/RR1 of 05046001 over (t-24h, t\] in 447/447 cases (Jun-Jul 2025), 352/447 with a 3 h offset. "tn12 température minimale sur 12 heures", "tx12 température maximale sur 12 heures" (same PDF) name no hour and no timestamp position either; data check (not documentation), synop_2026.csv.gz read 2026-10-28: 98 % of the values are at 06 and 18 UTC, and where the four 3-hourly steps ending at the timestamp are all present, tx12 is at or above the highest t of the 12 hours before the timestamp in 43372 of 43372 rows at 06 UTC and 43825 of 43825 at 18 UTC, and tn12 at or below the lowest t in 43371 of 43372 and 43825 of 43825, which fits a window that ends at the timestamp (the counts leave out the 1296 rows where tn12 repeats tx12: Cayenne-Matoury 81405 at 00 UTC, Le Raizet 78897 and Lamentin 78925 at 00 and 18 UTC (1116 in the file of 2025); the library reads that tn12 as null and keeps its text as `raw:`; Kerguelen 61998 has 28 rows with tx12 below or tn12 above its t, up to 3.5 K, not investigated and not mapped).

  Parameters, window values: rr1, rr3, rr6, rr12, rr24, raf10, tn12, tx12, tn24, tx24.

  In full: end (of the preceding 1/3/6/12/24 h for rr1, rr3, rr6, rr12, rr24, 10 min for raf10, 12 h for tn12, tx12, 24 h for tn24, tx24).

</details>

## observation

| data | reference time |
| --- | --- |
| daily: core (RR) | start: 06 UTC of J to 06 UTC of J+1 in mainland France (06 local time overseas) |
| daily: core (TX) | not stated by Météo-France; found by comparing the data: 06 UTC of J to 06 UTC of J+1 |
| daily: core (TN) | not stated by Météo-France; found by comparing the data: 18 UTC of J-1 to 18 UTC of J |
| daily: core (TM, FFM, FXI, DXI) | not stated by Météo-France; found by comparing the data: TM covers day J, 00 to 24 UTC |
| daily: others (HNEIGEF) | start: 06 UTC of J to 06 UTC of J+1 in mainland France (06 local time overseas) |
| daily: others (NEIGETOT06) | instant, at 06 h |
| daily: others (PMERM, TSVM, INST, GLOT, UM) | not stated by Météo-France: the window |
| 6\_minutes | not stated by Météo-France; found by comparing the data: end of the preceding 6 minutes |
| hourly: core, others (readings) | instant |
| hourly: core, others (FF, DD) | not stated by Météo-France: a 10-minute mean, without its position |
| hourly: core (RR1, TN, TX, FXY) | not stated by Météo-France; found by comparing the data: end of the preceding hour |
| hourly: others (GLO, INS) | not stated by Météo-France: whether an hourly sum starts or ends at the timestamp |
| monthly | start of the calendar month; RR runs from 06 UTC on the 1st to the next |

<details>
<summary>Evidence</summary>

#### daily: core, RR

- **observation/daily (core)**: Library: AAAAMMJJ parsed '%Y%m%d' as J 00:00 UTC (observation/api.py); the 06 h offset of the window is not represented: end=J includes the value whose RR runs to J+1 06 UTC; observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: yes.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "RR : quantité de précipitation tombée en 24 heures (de 06h FU le jour J à 06h FU le jour J+1). La valeur relevée à J+1 est affectée au jour J" (French) = "precipitation fallen in 24 hours (from 06 FU on day J to 06 FU on day J+1). The value read on J+1 is assigned to day J" https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/QUOT/Q_descriptif_champs_RR-T-Vent.csv ; https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes (dataset 6569b51ae64326786e4e8e1a). Comparison: daily RR == sum of hourly RR1 timestamped (J 06, J+1 06\] UTC 217/217 (Paris); Réunion matches 06-06 in its own FU timestamps 195/217. Overseas, the daily file is on the hourly file's FU clock: RR equals the sum of the hourly RR1 timestamped (J 06, J+1 06] in the file's own timestamps, not (J 00, J+1 00], in every department (e.g. 97301001: 369 of 370 wet days against 62; 98403001: 105 of 105 against 26), so the date J is the FU date.

  In full: start (date label J; RR window 06 FU J -\> 06 FU J+1, i.e. 06 UTC in metropole).

#### daily: core, TX

- **observation/daily (core)**: Library: Timestamped J 00:00 UTC (observation/api.py); observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "TX : température maximale sous abri (en °C et 1/10)", "HTX : heure de TX (hhmm)" (Q\_descriptif\_champs\_RR-T-Vent.csv and climatologie-donnees-quotidiennes-descriptif-20260603.pdf): no window stated. Comparison (Paris 75114001, Apr-Oct 2025): TX == max hourly TX over (J 06, J+1 06\] 215/215, over 00-24 212/216, over 18-18 175/214. (https://www.data.gouv.fr/datasets/6569b51ae64326786e4e8e1a/)

  In full: not stated (found by comparing the data: start (date label J; TX window 06 UTC J -\> 06 UTC J+1)).

#### daily: core, TN

- **observation/daily (core)**: Library: Timestamped J 00:00 UTC although the TN window starts 6 h before and ends 18 h after the timestamp (observation/api.py); observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "TN : température minimale sous abri (en °C et 1/10)" (Q\_descriptif\_champs\_RR-T-Vent.csv): no window stated. Comparison (Paris): TN == min hourly TN over (J-1 18, J 18\] 214/214, over 00-24 175/216, over 06-06 24/215; Réunion: 18-18 in FU timestamps 215/217. (https://www.data.gouv.fr/datasets/6569b51ae64326786e4e8e1a/)

  In full: not stated (found by comparing the data: differs (date label J; TN window 18 UTC J-1 -\> 18 UTC J)).

#### daily: core, TM, FFM, FXI, DXI

- **observation/daily (core)**: Library: Timestamped J 00:00 UTC (observation/api.py); observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "TM : moyenne quotidienne des températures horaires sous abri", "FFM : moyenne quotidienne de la force du vent moyenné sur 10 mn, à 10 m", "FXI : maximum quotidien de la force maximale horaire du vent instantané, à 10 m" (French) = "daily mean of hourly screen temperatures", "daily mean of 10-min wind", "daily max of hourly max instantaneous wind" (Q\_descriptif\_champs\_RR-T-Vent.csv). Day not defined. Comparison: TM == mean of hourly T timestamped J 01..J+1 00 UTC 208/217 (vs 81/217 for 00..23); FFM/FXI not compared. (https://www.data.gouv.fr/datasets/6569b51ae64326786e4e8e1a/)

  In full: not stated (found by comparing the data: start (calendar day J 00-24 UTC for TM; FFM/FXI/DXI window not stated)).

#### daily: others

- **observation/daily (others)**: Library: Timestamped J 00:00 UTC (observation/api.py); the 06 h reading of NEIGETOT06 and the 06-06 window of HNEIGEF are not represented; observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "HNEIGEF : hauteur de neige fraîche tombée en 24 heures (de 06h FU le jour J à 06h FU le jour J+1) qui reste au sol à 06h FU. La valeur relevée à J+1 est affectée au jour J", "NEIGETOT06 : épaisseur totale de neige au sol mesurée à 6h (NEIGETOT de 6h)", "PMERM : moyenne quotidienne des pressions mer horaires", "INST : durée d'insolation quotidienne" (French) = "fresh snow fallen in 24 h (06 FU day J to 06 FU day J+1) remaining at 06 FU; value read on J+1 assigned to J", "total snow depth measured at 6h", "daily mean of hourly sea-level pressures", "daily sunshine duration" https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/QUOT/Q_descriptif_champs_autres-parametres.csv ; https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes (dataset 6569b51ae64326786e4e8e1a). Not compared against a second source.

  Rows: HNEIGEF; NEIGETOT06; PMERM, TSVM, INST, GLOT, UM.

  In full: differs (date label J; start: HNEIGEF 06 FU J -\> 06 FU J+1; instant: NEIGETOT06 at 06 h; PMERM/TSVM/INST/GLOT/UM window not stated).

#### 6\_minutes

- **observation/6\_minutes**: Library: AAAAMMJJHHMN parsed '%Y%m%d%H%M' (observation/api.py); observation/api.py converts the timestamps of the overseas departments from FU to UTC with the offsets of \_FU\_HOURS\_BY\_DEPARTMENT and \_FU\_HOURS\_BY\_STATION (GH-2677), and takes the timestamps of the other stations as UTC.

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): converted to UTC by the library. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. Field: "AAAAMMJJHHMN : date de la mesure (année mois jour heure minute)", "RR : quantité de précipitation tombée en 6 minutes" (French) = "date of the measurement", "precipitation fallen in 6 minutes" https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/MIN/MN_descriptif_champs.csv ; https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-6-minutes (dataset 6569ad61106d1679c93cdf77). Docs do not say start/end. Comparison: hourly RR1(H) == sum of 6-min timestamps in (H-1h, H\] for 299/299 wet hours (Paris 75114001, Apr-Oct 2025), vs 25/431 for \[H, H+1h).

#### hourly: core, others

- **observation/hourly (core, others)**: Library: AAAAMMJJHH + '00' parsed '%Y%m%d%H%M' (observation/api.py); observation/api.py converts the timestamps of the overseas departments from FU to UTC with the offsets of \_FU\_HOURS\_BY\_DEPARTMENT and \_FU\_HOURS\_BY\_STATION (GH-2677), and takes the timestamps of the other stations as UTC.

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): converted to UTC by the library. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. Field: "AAAAMMJJHH : date de la mesure (année mois jour heure)", "T : température sous abri instantanée", "FF : force du vent moyenné sur 10 mn" (French) = "date of the measurement", "instantaneous screen temperature", "wind speed averaged over 10 min" https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/HOR/H_descriptif_champs.csv ; https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-horaires (dataset 6569b4473bedf2e7abad3b72). Docs say 'instantanée' only for T; FF and DD are 'moyenné sur 10 mn' (DD: 'direction de FF') and neither the field list nor the dataset description says which end of those 10 minutes the timestamp is, so the wind is not filed as an instant and its position is unstated. Comparison: Paris 75114001 T/TD/U/PMER/PSTAT/FF/DD == SYNOP 07156 (UTC) at lag 0. Réunion 97418110 T == SYNOP 61980 only at hourly(t) = synop(t-4h), which is the FU offset converted. Overseas, FU is not defined in any file and the offsets are measured, not documented: T of every station that has a SYNOP station on the same site (postes\_synop.geojson, UTC) equals SYNOP t at hourly(t) = synop(t - offset) with a mean absolute difference of 0.000 over 816 to 3,563 pairs per station in 2025 (each month with enough readings for 971-975, 984 and 985, so no DST there) and of at most 0.12 in 1997, 2005, 2008, 2012 and 2015 for 971-975, 984 and 985: 971 and 972 -4 h (Le Raizet, La Désirade, Saint-Barthélemy, Lamentin, Trinité-Caravelle), 973 -3 h (Cayenne, Saint-Laurent, Maripasoula, Saint-Georges), 974 +4 h (Gillot), 975 -4 h (Saint-Pierre, each month of 2025), 985 +3 h (Pamandzi), 986 +12 h (Hihifo), 987 -10 h (Faa'a, Bora-Bora, Hao, Hiva-Oa, Mangareva, Rapa, Takaroa, Taiarapu-Est), 988 +11 h (Nouméa, Koumac, La Tontouta, Surprise, Chesterfield); 984 differs by station: Glorieuses, Juan de Nova and Europa +3 h, Tromelin +4 h, Kerguelen and Nouvelle-Amsterdam +5 h, Dumont d'Urville +9 h, Crozet +5 h up to 2003-09-15 and +4 h from 2003-11-07 (the SYNOP archive has no reading of it in between; the library switches on 2003-10-01, so the timestamps of those weeks may be an hour off). FU is thus not the legal time: 975 is -4 h (legally -3 h, -2 h in summer), Crozet +4 h (legally +5 h), Dumont d'Urville +9 h (legally +10 h), and the Marquesas and the Gambier are -10 h like Tahiti. SYNOP has 986-988 only since September 2025, so they are measured on September to December 2025; their mean diurnal cycle in the files of the 1990s to 2020-2024 stays within an hour of the 2025 one. The other stations of a department stay within one hour of its reference station's mean diurnal cycle (2025-2026 file, every station with a full set of hours: 49, 46, 30, 55, 50 and 60 stations in 971, 972, 973, 974, 987 and 988), so the department's offset is applied to all of them. Before 1996 nothing independent exists: the 3-hourly timestamps of the 1960s to 1980s fall on the synoptic hours shifted by the offset (02, 05, 08 ... h in 971, 975, 987 and 988), which fits but proves nothing, and Port Martin (98404006, 1950 to 1952) has no SYNOP station to compare with and is not converted (a warning says so). The 6-minute files are on the hourly clock: in every department the hourly RR1 equals the sum of the 6-minute RR timestamped in the hour before it, in the file's own timestamps, for the stations compared (e.g. 97502001: 1,138 of 1,138 wet hours).

  Rows: readings; FF, DD.

  Parameters, readings: T, TD, U, PMER, PSTAT, N, VV.

  In full: differs (instant for T/TD/U/PMER/PSTAT/N/VV; wind FF/DD: a 10-min mean, its position relative to the timestamp not stated).

#### hourly: core

- **observation/hourly (core)**: Library: Same parse as the instant row (observation/api.py), no shift of the hour; observation/api.py converts the timestamps of the overseas departments from FU to UTC with the offsets of \_FU\_HOURS\_BY\_DEPARTMENT and \_FU\_HOURS\_BY\_STATION (GH-2677), and takes the timestamps of the other stations as UTC.

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): converted to UTC by the library. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. Fields: "RR1 : quantité de précipitation tombée en 1 heure", "TN : température minimale sous abri dans l'heure", "TX : température maximale sous abri dans l'heure", "FXY : valeur maximale de FF dans l'heure" (French) = "precipitation fallen in 1 hour", "min/max screen temperature within the hour", "max of FF within the hour" (H\_descriptif\_champs.csv). Which hour is not stated. Comparison: RR1(H) == SYNOP 07156 rr1 ('sur la dernière heure') at lag 0 (mean\|diff\| 0.005) and == sum of 6-min timestamps (H-1h, H\]; SYNOP tn24/tx24/rr24 == hourly over (t-24h, t\] 447/447. (https://www.data.gouv.fr/datasets/6569b4473bedf2e7abad3b72/)

  In full: not stated (found by comparing the data: end (of the preceding hour: RR1, TN, TX, FXY)).

#### hourly: others

- **observation/hourly (others)**: Library: Same parse (observation/api.py), no shift of the hour; observation/api.py converts the timestamps of the overseas departments from FU to UTC with the offsets of \_FU\_HOURS\_BY\_DEPARTMENT and \_FU\_HOURS\_BY\_STATION (GH-2677), and takes the timestamps of the other stations as UTC.

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): converted to UTC by the library, GLO/INS too although the source calls them 'en heure UTC' (TSV variants GLO2/INS2 not read; see the note). Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. Fields: "GLO : rayonnement global horaire en heure UTC", "INS : insolation horaire en heure UTC" (French) = "hourly global radiation in UTC hour", "hourly sunshine in UTC hour" (H\_descriptif\_champs.csv and https://static.data.gouv.fr/resources/donnees-climatologiques-de-base-horaires/20260603-085646/climatologie-donnees-horaires-descriptif-20260603.pdf).

  Searched both files and the Confluence page linked from the dataset for start/end: silent; no second source compared. Overseas, GLO is on the FU clock, not in UTC as the source says: the mean GLO of the three stations with most readings per department peaks at the timestamp hour 11 to 13 everywhere (Pierrefonds 97416463 at 12 where solar noon is 08:20 UTC, Saint-Pierre 97502001 at 12 where it is 15:40 UTC, Faa'a 98715002 at 12 where it is 22:00 UTC), so it is converted with the other columns.

  In full: not stated (GLO, INS hourly sums: start or end of the hour not stated).

#### monthly

- **observation/monthly**: Library: AAAAMM parsed '%Y%m' as day 1 00:00 UTC (observation/api.py); closed end bound means end=YYYY-MM-01 returns that whole month; observation/api.py parses the date column with a naive strptime and labels it 00:00 UTC for every department incl. 97x/98x; the FU date of an overseas station is kept, as a daily or monthly timestamp names its day or month (GH-2677).

  Source time zone: UTC for metropolitan France; 'FU' for overseas departments 971-975/984-988, a fixed offset per territory without DST (measured against SYNOP, see the hourly note): the date is the FU date and is kept. Verified: partly.

  Source: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer" (French; dataset description on data.gouv.fr, identical for the 6-minute, hourly, daily and monthly datasets) = "Hours are expressed in UTC for metropolitan France and in FU \[local time zone, "fuseau"\] for overseas territories". FU is not defined further in any file fetched. "AAAAMM : mois", "RR : cumul mensuel des hauteurs de précipitation", "TX : moyenne mensuelle des températures maximales (TX) quotidiennes", "TMM : moyenne mensuelle des températures moyennes (TM) quotidiennes" (French) = "month", "monthly total precipitation", "monthly mean of daily TX", "monthly mean of daily TM" https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/MENS/MENSQ_descriptif_champs.csv ; https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-mensuelles (dataset 6569b3d7d193b4daf2b43edc). Comparison: monthly RR == sum of daily RR of the calendar month for Apr-Oct 2025 (7/7, Paris).

  In full: start (calendar month label; aggregates of the daily values of days 1..last, so RR runs 06 UTC on the 1st -\> 06 UTC on the 1st of the next month).

</details>
