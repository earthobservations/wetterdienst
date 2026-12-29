# AEMET timestamps

AEMET's hourly timestamps are UTC and mark the end of the period. For daily, monthly and annual values AEMET states, for the values served, no time zone and, except for precipitation, no hours.

- Hourly `tamax`, `tamin`, `prec`, `vmax` and `dmax` cover the 60 minutes before the timestamp; the wind `vv` and `dv` are the mean of the last 10 minutes.
- Daily precipitation runs from 07 to 07. AEMET states neither the zone nor whether the date is the first or the second day.
- A daily, monthly or annual value is timestamped at 00:00 UTC of its date, month or year.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| hourly (ta, tpr, hr, pres, pres\_nmar) | instant, at the end of the observation period |
| hourly (tamax, tamin, prec, vmax, dmax) | end of the preceding 60 minutes |
| hourly (vv, dv) | end: the mean of the last 10 minutes before the timestamp |
| daily (prec) | not stated by AEMET: the day runs 07 to 07, but not which date it carries |
| daily (other parameters) | not stated by AEMET: a calendar date, without the day's boundaries |
| monthly | not stated by AEMET: the timestamp names a calendar month ('AAAA-X') |
| annual | not stated by AEMET: the timestamp names a calendar year ('AAAA-13') |

<details>
<summary>Evidence</summary>

#### hourly

- **observation/hourly**: Library: src/wetterdienst/provider/aemet/observation/api.py parses 'fint' with '%Y-%m-%dT%H:%M:%S%z' and converts to UTC; no shift. The endpoint takes no date range (api.py, rolling window); Note: the metadata gives 'fint' as 'AAAA-MM-DDTHH:MM:SS' without an offset; a timestamp without one fails this format (checked: InvalidOperationError) - live format not seen, no API key.

  Source time zone: UTC. Verified: yes.

  Source: fint: "Fecha hora final del período de observación, se trata de datos del periodo de la hora anterior a la indicada por este campo (hora UTC)" \[end date-time of the observation period; the data are of the period of the hour before the one this field gives (UTC hour)\], tipo\_datos "string (AAAA-MM-DDTHH:MM:SS)". ta: "Temperatura instantánea del aire correspondiente a la fecha dada por 'fint'". prec: "Precipitación acumulada, medida por el pluviómetro, durante los 60 minutos anteriores a la hora indicada por el período de observación 'fint'". vv: "Velocidad media del viento, media escalar de las muestras adquiridas cada 0,25 ó 1 segundo en el período de 10 minutos anterior al indicado por 'fint'". tamax: "valor máximo de los 60 valores instantáneos de 'ta' medidos en el período de 60 minutos anteriores a la hora indicada por el período de observación 'fint'". AEMET metadatos, observacion/convencional: the document the `metadatos` link of `/api/observacion/convencional/datos/estacion/{idema}` names, `https://opendata.aemet.es/opendata/sh/55c2971b` when read (Spanish)

  Rows: ta, tpr, hr, pres, pres\_nmar; tamax, tamin, prec, vmax, dmax; vv, dv.

  In full: differs (the timestamp is the end of the observation period; instant: ta, tpr, hr, pres, pres\_nmar; end (of the preceding 60 min): tamax, tamin, prec, vmax, dmax; end (the mean of the last 10 minutes before the timestamp): vv, dv).

#### daily, prec

- **observation/daily**: Library: Applies to prec (precipitation\_amount). src/wetterdienst/provider/aemet/observation/api.py parses 'fecha' ('%Y-%m-%d') to 00:00 and replace\_time\_zone('UTC'): the timestamp is 00:00 UTC of 'fecha', 7 h before a 07-07 window that starts on 'fecha' (or 17 h after one that ends on it).

  Source time zone: not stated (prec day '07 a 07' with no zone named). Verified: no.

  Source: prec: "Precipitación diaria de 07 a 07" \[daily precipitation from 07 to 07\]; fecha: "fecha del dia (AAAA-MM-DD)" \[date of the day\]. The zone of '07' and whether 'fecha' is the day the window starts or ends on are not stated (the mensualesanuales metadata states its wind run as "Recorrido medio diario (de 07 a 07 UTC)", which is a different field). AEMET metadatos for climatologicos/diarios: the document the `metadatos` link of `/api/valores/climatologicos/diarios/datos/fechaini/{fechaIniStr}/fechafin/{fechaFinStr}/estacion/{idema}` names, `https://opendata.aemet.es/opendata/sh/b3aa9d28` when read (this address is the 'metadatos' of the diarios example call in https://opendata.aemet.es/centrodedescargas/docs/FAQs170621.pdf p.26; Spanish); also searched the OpenAPI spec https://opendata.aemet.es/AEMET_OpenData_specification.json and the FAQ PDF for UTC/07: nothing more.

  In full: not stated (prec: day 07-07; which date 'fecha' carries not stated).

#### daily, other parameters

- **observation/daily**: Library: Applies to all parameters except prec (tmed, tmax, tmin, dir, velmedia, racha, presmax, presmin, hrmedia, hrmax, hrmin). src/wetterdienst/provider/aemet/observation/api.py turns 'fecha' into 00:00 UTC of that date (start of a UTC day).

  Source time zone: not stated (only the hora\* times of day are stated as UTC). Verified: no.

  Source: fecha: "fecha del dia (AAAA-MM-DD)"; tmax: "Temperatura Máxima del día"; horatmax: "Hora y minuto de la temperatura máxima" with unidad "UTC" (same 'UTC' unidad for horatmin, horaracha, horapresmax, horapresmin, horahrmax, horahrmin, horapintmax). The day's boundaries/zone themselves are not stated. AEMET metadatos for climatologicos/diarios: the document the `metadatos` link of `/api/valores/climatologicos/diarios/datos/fechaini/{fechaIniStr}/fechafin/{fechaFinStr}/estacion/{idema}` names, `https://opendata.aemet.es/opendata/sh/b3aa9d28` when read (this address is the 'metadatos' of the diarios example call in https://opendata.aemet.es/centrodedescargas/docs/FAQs170621.pdf p.26; Spanish)

  In full: not stated (timestamp is a calendar date; day boundaries not stated).

#### monthly

- **observation/monthly**: Library: src/wetterdienst/provider/aemet/observation/api.py extracts year and X from 'fecha' (^YYYY-M\{1,2\}$), keeps X != 13 and builds the 1st of month X; api.py casts to Datetime UTC (00:00 UTC, start of the month).

  Source time zone: not stated. Verified: no.

  Source: fecha: "año y mes (AAAA-X) donde X es un número del 1 aa 13, indicando el mes y el valor 13 indica valor anual" \[year and month (AAAA-X) where X is a number from 1 to 13 giving the month, 13 meaning the annual value\]; p\_mes "Precipitación total mensual/anual"; w\_rec "Recorrido medio diario (de 07 a 07 UTC) del mes/año". No zone for the month boundaries or for the daily values summed into p\_mes. AEMET metadatos, climatologicos/mensualesanuales: the document the `metadatos` link of `/api/valores/climatologicos/mensualesanuales/datos/anioini/{anioIniStr}/aniofin/{anioFinStr}/estacion/{idema}` names, `https://opendata.aemet.es/opendata/sh/997c0034` when read (Spanish)

#### annual

- **observation/annual**: Library: src/wetterdienst/provider/aemet/observation/api.py keeps fecha 'YYYY-13' and builds January 1 of YYYY; api.py casts to Datetime UTC (00:00 UTC Jan 1, start of the year).

  Source time zone: not stated. Verified: no.

  Source: fecha: "año y mes (AAAA-X) donde X es un número del 1 aa 13, indicando el mes y el valor 13 indica valor anual". No zone for the year boundaries. AEMET metadatos, climatologicos/mensualesanuales: the document the `metadatos` link of `/api/valores/climatologicos/mensualesanuales/datos/anioini/{anioIniStr}/aniofin/{anioFinStr}/estacion/{idema}` names, `https://opendata.aemet.es/opendata/sh/997c0034` when read (Spanish)

</details>
