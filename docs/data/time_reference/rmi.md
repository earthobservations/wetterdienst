# RMI timestamps

RMI timestamps in UTC. Its documentation does not settle where a 10-minute or hourly timestamp sits.

- Comparing the data suggests that a 10-minute or hourly value ends at the timestamp; one 10-minute observation against it is open.
- A daily value covers the UTC day of its date.

[How to read the tables and the evidence](../time_reference.md#how-to-read-the-details).

## observation

| data | reference time |
| --- | --- |
| 10\_minutes | not stated clearly by RMI; found by comparing the data: end, though one open observation speaks against it |
| hourly | not stated by RMI; found by comparing the data: end of the hour before |
| daily | start of the UTC day, 00 to 24 |

<details>
<summary>Evidence</summary>

#### 10\_minutes

- **observation/10\_minutes**: Library: Bounds converted to UTC and sent as CQL 'timestamp \>= \<start\>Z AND timestamp \<= \<end\>Z' (inclusive; 'DURING X/X' is a 400) (rmi/observation/api.py); 'Z' timestamps parsed and labelled UTC unchanged (api.py).

  Source time zone: UTC. Verified: partly.

  Source: No timestamp/zone sentence in the 10-min record (https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_10MIN/formatters/xml): only "These weather stations report meteorological paramaters ... every 10 minutes." and the temporal extent "1995-01-01T00:10:00" to "now" (read 2026-10-18), which opens at 00:10, as a series of intervals ending at the timestamp does The WFS timestamps end in 'Z' (e.g. '2024-09-30T00:10:00Z'). Daily record: "Daily AWS data are computed from the RMI 10-min AWS observations available during the considered day from 00:00 to 24:00 UTC." (https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_1DAY/formatters/xml).

  Data check (not documentation), Uccle 6447 Oct 2024: daily precip equals the sum of 10-min values timestamped (D 00:00, D+1 00:00\] (2024-10-09: 24.94 vs 24.91 for \[D 00:00, D+1 00:00); 2024-10-10: 6.19 vs 6.22), i.e. the 10-min timestamp is the end of its interval. Documentation (https://opendata.meteo.be/documentation/?dataset=aws, last updated 29/11/2024, read 2026-10-25): every 10-minute value is defined 'over the last 10 min' (pressure: averaged over the last minute), the hourly data as 'the 10-min values from (H-1):10 to H:00' and the daily data as 'from 00:10 on day D to 00:00 on day D+1', all consistent with a timestamp at the end of the interval; the library reads it so and keeps it. Further checks that agree (2026-10-25): the AWS hourly layer's temperature equals the mean of the 10-minute timestamps (H-50..H] (MAE 0.003); the global radiation of 12 clear days in 2025 fits a clear-sky model with the timestamp at the end (best shift -8 to +2 minutes, median -2.5; a start reading would be +10). Open observation, Uccle 6447: RMI's SYNOP layer value at hour H equals the 10-minute record timestamped H-10 (wind speed and direction to the digit, station pressure within 0.03 hPa, precipitation totals within 0.15 mm in 91 of 91 reports). Either the SYNOP layer is built from the record one step before the hour, or the non-radiation timestamps are interval starts. The first reading fits the documentation and the radiation; the data cannot prove it, only RMI can settle it. RMI has not answered (2026-11-22), so the library keeps the timestamp as the end of the interval, as the documentation reads, and the row stays unverified. If RMI says the timestamp is the start for these parameters, the correction is a shift of the 10-minute timestamps, a data correction announced as Breaking, and comes as a new issue.

  In full: not stated (found by comparing the data: end; the documentation reads as end ('over the last 10 min'), the record opens at 00:10; one open observation against it, see the note).

#### hourly

- **observation/hourly**: Library: Bounds converted to UTC and sent as CQL 'timestamp \>= \<start\>Z AND timestamp \<= \<end\>Z' (inclusive; 'DURING X/X' is a 400) (rmi/observation/api.py); 'Z' timestamps parsed and labelled UTC unchanged (api.py).

  Source time zone: UTC. Verified: partly.

  Source: "Hourly AWS data are computed from the RMI 10-min AWS observations available during the 1-hour period. The hourly data correspond to the sum of the 10-min observations in case of cumulative parameters (e.g., precipitation quantity, sunshine duration) and otherwise to the average of the 10-min observations." https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_1HOUR/formatters/xml (no timestamp position, no zone; WFS timestamps end in 'Z'); the documentation (https://opendata.meteo.be/documentation/?dataset=aws, last updated 29/11/2024) defines the hourly data as 'the 10-min values from (H-1):10 to H:00', i.e. a timestamp at the end (the 10-minute timestamps carry the open question in their note).

  Data check (not documentation), 6447 Sep 30-Oct 15 2024: hourly precip at H = sum of 10-min values timestamped H-50..H in 58/58 wet hours ((H, H+1h\]: 8; \[H, H+1h): 11).

#### daily

- **observation/daily**: Library: Bounds converted to UTC and sent as CQL 'timestamp \>= \<start\>Z AND timestamp \<= \<end\>Z' (inclusive; 'DURING X/X' is a 400) (rmi/observation/api.py); 'Z' timestamps parsed and labelled UTC unchanged (api.py).

  Source time zone: UTC. Verified: partly.

  Source: "Daily AWS data are computed from the RMI 10-min AWS observations available during the considered day from 00:00 to 24:00 UTC. The daily data correspond to the sum of the 10-min observations in case of cumulative parameters (e.g., precipitation quantity, sunshine duration) and otherwise to the average, minimum of maximum of the 10-min observations." https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_1DAY/formatters/xml ; daily timestamps are 'D T00:00:00Z' (timestamp position inferred from the day naming, not stated); the documentation (https://opendata.meteo.be/documentation/?dataset=aws, last updated 29/11/2024) defines the daily data as 'from 00:10 on day D to 00:00 on day D+1', i.e. the window of the 10-minute timestamps (D 00:00, D+1 00:00].

</details>
