# LHMT timestamps

LHMT stamps in UTC. Its readings are at the time of observation.

- For the hourly precipitation sum and the hourly maximum gust, LHMT does not say whether the stamp is the start or the end.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| hourly | data | UTC | mixed (instant ('time of observation'): airTemperature, relativeHumidity, windSpeed, windDirection, cloudCover, seaLevelPressure, snowDepth; not stated: precipitation (hourly sum) and windGust (hourly max), start/end unstated) | partly |

<details>
<summary>Evidence: hourly, data</summary>

- **observation/hourly (data)**: Library: parser.py parses observationTimeUtc ('%Y-%m-%d %H:%M:%S') and tags UTC; api.py fetches one file per UTC date in \[start, end\] after astimezone(UTC); Verified 2025-03-30 (vilniaus-ams): 24 unique UTC stamps 00-23, no gap/duplicate.

  Source: Lithuanian: 'observationTimeUtc - atliktų stebėjimų laikas (UTC laiko juosta).' (time of the observations made, UTC time zone); 'date - data, kurios stebėjimų duomenis pateikti, YYYY-MM-DD (naudojama UTC laiko juosta).' (date whose data to return, UTC); 'windGust - vėjo gūsis, m/s. Maksimalus gūsis per valandą.' (maximum gust per hour); 'precipitation - kritulių kiekis, mm. Kritulių suma per valandą.' (precipitation sum per hour) (https://api.meteo.lt/)

</details>
