# LHMT timestamps

LHMT timestamps in UTC. Its readings are at the time of observation.

- For the hourly precipitation sum and the hourly maximum gust, LHMT does not say whether the timestamp is the start or the end.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| hourly (readings) | instant: the 'time of observation' |
| hourly (precipitation, windGust) | not stated by LHMT: an hourly sum and maximum, without start or end |

<details>
<summary>Evidence</summary>

- **observation/hourly**: Library: parser.py parses observationTimeUtc ('%Y-%m-%d %H:%M:%S') and tags UTC; api.py fetches one file per UTC date in \[start, end\] after astimezone(UTC); Verified 2025-03-30 (vilniaus-ams): 24 unique UTC timestamps 00-23, no gap/duplicate.

  Source time zone: UTC. Verified: partly.

  Source: Lithuanian: 'observationTimeUtc - atliktų stebėjimų laikas (UTC laiko juosta).' (time of the observations made, UTC time zone); 'date - data, kurios stebėjimų duomenis pateikti, YYYY-MM-DD (naudojama UTC laiko juosta).' (date whose data to return, UTC); 'windGust - vėjo gūsis, m/s. Maksimalus gūsis per valandą.' (maximum gust per hour); 'precipitation - kritulių kiekis, mm. Kritulių suma per valandą.' (precipitation sum per hour) (https://api.meteo.lt/)

  Rows: readings; precipitation, windGust.

  Parameters, readings: airTemperature, relativeHumidity, windSpeed, windDirection, cloudCover, seaLevelPressure, snowDepth.

  In full: differs (instant ('time of observation'): airTemperature, relativeHumidity, windSpeed, windDirection, cloudCover, seaLevelPressure, snowDepth; not stated: precipitation (hourly sum) and windGust (hourly max), start/end unstated).

</details>
