# IPMA timestamps

IPMA's documentation states neither the time zone nor the position of its hourly timestamps.

- Live data match UTC and the end of the hour; this comes from comparing the data, not from IPMA.
- Only the last 24 hours or so are published.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| hourly | not stated by IPMA: an hourly mean or sum; live data match the end of the hour, UTC |

<details>
<summary>Evidence</summary>

- **observation/hourly**: Library: src/wetterdienst/provider/ipma/observation/parser.py parses the feed key 'YYYY-mm-ddThh:mi' with '%Y-%m-%dT%H:%M' and replace\_time\_zone('UTC'); no shift. The whole rolling ~24 h feed is read (api.py); Live check 2026-10-10: radiation centroid of 88 mainland stations lies +0.57 h after solar noon (end-of-hour UTC predicts +0.5), and hourly-mean temperature matches METAR means over \[T-1h, T\] UTC best (LPFR MAE 0.37 K vs 1.04/0.87 K at -1h/+1h; LPPR 0.88 vs 1.17/1.33 K).

  Source time zone: not stated (docs silent for observations; live data match UTC). Verified: no.

  Source: observations.json section (Portuguese): "YYYY-mm-ddThh:mi: data/hora da observação" \[date/time of the observation\]; "temperatura: temperatura do ar registada a 1.5 metros de altura, média da hora" \[hourly mean\]; "precAcumulada: precipitação registada a 1.5 metros de altura, valor acumulado da hora" \[hourly total\]; "radiacao: radiação solar (kJ/m2)"; "Taxa de atualização horária." The only UTC sentence on the page is about forecasts: "As previsões são apresentadas em horas UTC. No continente e na Região Autónoma da Madeira a hora legal é igual à UTC, no horário de inverno." \[The forecasts are given in UTC hours ...\]. https://api.ipma.pt/ (searched the whole page for UTC/hora/fuso).

  In full: not stated (docs: hourly mean/sum, timestamp position not stated; live data match end of the hour, UTC).

#### The clock change of 2026-10-25

The clocks of Portugal went back that night. What this provider's feed showed:

**ipma/observation**: not caught. `observations.json` holds 24 hourly keys, and the one served on 26 October (modified 06:35 UTC) starts at 07:00 UTC of 25 October. The 24 keys are consecutive, 227 stations each. Winter time in Portugal is UTC, so these hours cannot tell UTC from local time; the check of 2026-10-10, in summer time, found UTC (see the note of the row). The next chance is 2027-03-28.

</details>
