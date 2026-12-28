# Eaufrance timestamps

Hub'Eau's river readings are stamped in UTC, at the instant they were taken.

- wetterdienst reads the last 30 days only.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## hubeau

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| 5\_minutes, 6\_minutes, 10\_minutes, 15\_minutes, hourly | all | UTC | instant | yes |

<details>
<summary>Evidence: 5 minutes, 6 minutes, 10 minutes, 15 minutes, hourly</summary>

- **hubeau/5\_minutes, 6\_minutes, 10\_minutes, 15\_minutes, hourly**: Library: \`date\_obs\` ('...Z') parsed with \`%Y-%m-%dT%H:%M:%SZ\` and labelled UTC (src/wetterdienst/provider/eaufrance/hubeau/api.py). The last 30 days are always fetched in UTC chunks regardless of the request (api.py).

  Source: "date\_obs": "Date d'observation hydro : date, exprimée en TU, d'occurence de la donnée." (French: hydro observation date: date, expressed in UT, of the occurrence of the datum) and date\_debut\_obs/date\_fin\_obs "(exprimée en TU)" (https://hubeau.eaufrance.fr/api/v2/hydrometrie/api-docs, observations\_tr)

</details>

## The clock change of 2026-10-25

The local hour from 02:00 came twice that night. What this provider's feeds showed:

<details>
<summary>What was read and what it showed</summary>

**eaufrance/hubeau**: the API's `observations_tr` stage at 5 minutes for Brest (J334000101, the tide gauge), Le Verdon-sur-Mer (S100001001) and Honfleur (H704011001), and the library's answer for the first two. Stamps end in `Z`, none repeated, 49 values at 5 minutes from 00:00 to 04:00 UTC at each, no gap in that window; the library equals the API (in centimetres where the API says millimetres). The tide agrees with the stamp: a harmonic fit (M2, S2, N2, K2, K1, O1, M4, MS4) of 12 to 24 October (until 22:00 UTC) predicts the following two days to 0.12 m at Brest (tidal range 6.1 m), and to 1.05 m or 1.02 m if the stamps after 01:00 UTC are moved by -1 or +1 hour; Le Verdon 0.21 m against 0.78 and 0.69 m; Honfleur 0.56 m against 1.15 and 1.54 m (a river reach). Nothing is left open.

</details>
