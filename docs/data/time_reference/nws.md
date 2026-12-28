# NWS timestamps

The National Weather Service stamps with a UTC offset in each value.

- An hourly value is the report nearest to the full hour, stamped with that hour.
- Precipitation of the last 1, 3 or 6 hours ends at the stamp.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| hourly | all | UTC offset in each value | mixed (instant (report): temperature, dewpoint, relativehumidity, barometricpressure, sealevelpressure; end: precipitationlasthour, precipitationlast3hours, precipitationlast6hours, the fields named LastHour, Last3Hours and Last6Hours cover the period ending at the stamp by their names) | partly |

<details>
<summary>Evidence: hourly</summary>

- **observation/hourly**: Library: \`timestamp\` parsed with \`%Y-%m-%dT%H:%M:%S%z\` into UTC (src/wetterdienst/provider/nws/observation/api.py); request start/end sent upstream converted to UTC with \`astimezone(utc)\` and widened by 30 minutes on both sides (api.py), window applied again afterwards, both ends inclusive. Of the endpoint's observations (a 5-minute ASOS row at each multiple of five minutes, the METAR at :51 to :54, SPECI) one is kept for each full hour (GH-2857): a METAR or SPECI over a 5-minute row, then the one nearest to the full hour it is nearest to, then the earlier; it is stamped with that full hour, not with its own minute (the METAR of 14:54 is 15:00).

  In full, source time zone: UTC offset carried in each value (ISO 8601 date-time, observed '+00:00')

  Source: OpenAPI Observation schema: "timestamp": \{"type": "string", "format": "date-time"\}; property names "maxTemperatureLast24Hours", "precipitationLastHour", "precipitationLast3Hours", "precipitationLast6Hours" (https://api.weather.gov/openapi.json); a live value reads '2026-10-10T19:45:00+00:00' (KJFK). No prose definition of the reference time found in the spec.

</details>

## The clock change of 2026-10-25

The local hour from 02:00 came twice that night. What this provider's feeds showed:

<details>
<summary>What was read and what it showed</summary>

**nws/observation**: read on 2026-11-07, the last day the endpoint still held the change (about a week). The clocks of the United States went back on 2026-11-01 (02:00 EDT to 01:00 EST, 06:00 UTC for the Eastern zone). Four stations, one for each zone change, over 03:00 to 10:00 UTC: KJFK and KBOS (Eastern, 06:00 UTC), KORD (Central, 07:00 UTC) and KDEN (Mountain, 08:00 UTC). Every `timestamp` of the raw API carries `+00:00` (36 to 43 reports for each station), and the routine METAR runs on through the change with no gap and no repeat (KJFK at :51, KBOS at :54, KORD at :51, KDEN at :53). The library returns 8 rows for each station, 03:00 to 10:00 UTC, every step 1 h, no duplicate, `Datetime(us, UTC)`. No defect. The spring change (2027-03-14 for NWS) is not read; see the next paragraph.

</details>
