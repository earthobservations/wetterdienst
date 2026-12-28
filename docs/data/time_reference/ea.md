# Environment Agency timestamps

The Environment Agency does not state the time zone of its timestamps; the data match UTC.

- 15 minute values are readings. Comparing the data shows that a daily value covers 09:00 of its date to 09:00 of the next day.
- A daily value is timestamped 00:00 UTC of its day.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## hydrology

| data | reference time |
| --- | --- |
| 15\_minutes | instant |
| daily | not stated by the Environment Agency; found by comparing the data: 09:00 of D to 09:00 of D+1, timestamped D |

<details>
<summary>Evidence</summary>

#### 15\_minutes

- **hydrology/15\_minutes**: Library: Zone-less \`dateTime\` parsed as UTC (src/wetterdienst/provider/ea/hydrology/api.py).

  Source time zone: not stated. Verified: partly.

  Source: Table of the reference: "Flow 15min instantaneous m3/s" / "Level 15min instantaneous m"; "dateTime The date and time of the reading xsd:dateTime"; "When filtering on a range of date-times, to ensure accurate comparison, you should include the timezone on the timestamp that you want to compare values to." (https://environment.data.gov.uk/hydrology/doc/reference).

  Searched for UTC/GMT/BST/time zone: the zone of returned values is not stated. Data: 96 readings with no gap or duplicate on 2025-03-30 and 2025-10-26 (Felsted), and the 2026-10-01 (BST) levels match the flood-monitoring API's '...Z' timestamps exactly at +0 h (96/96), so the values are UTC.

#### daily

- **hydrology/daily**: Library: Zone-less \`dateTime\` parsed as UTC; the day D is taken from the timestamp 9 hours earlier and the value is timestamped 00:00 UTC of D (src/wetterdienst/provider/ea/hydrology/api.py). The mean is dated D 09:00:00, the maximum and minimum at the instant of the extreme inside the 24 h from D 09:00 to D+1 09:00 (flow-max-86400, station 052d0819-2a32-47df-9b99-c243c9c8235b: 2025-06-04T03:30 is the maximum of 2025-06-03, 2025-06-05T07:00 that of 2025-06-04, 2025-06-05T13:30 that of 2025-06-05), so all of them are filed under D (the \`date\` field of a reading is the calendar date of its instant and is not used). Where the endpoint answers a day twice, with an unchecked or incomplete reading or a null beside the complete one, the one with a value is kept, then the complete one, then the one of quality Good, and of equal standing the later one.

  Source time zone: not stated. Verified: no.

  Source: "Flow daily mean, min, max m3/s" / "Level daily min, max m" and "date The date of the reading" (https://environment.data.gov.uk/hydrology/doc/reference); no statement of the daily window or zone found.

  Data (Felsted flow-m-86400): the value timestamped D 09:00 equals the mean of the 15-min readings in \[D 09:00, D+1 09:00) (mean abs error 0.0002 m3/s in Jan 2025, 0.0003 in Jul 2024, against 0.025 for windows shifted by 1 h).

  In full: not stated (data: start, the 24 h from 09:00 D to 09:00 D+1, timestamped D 00:00 UTC; the mean is dated D 09:00, the maximum and minimum at the instant of the extreme).

</details>
