# WSV timestamps

WSV (PEGELONLINE) stamps in local German time with its offset; wetterdienst converts to UTC.

- The documentation does not say whether a value is a reading or a mean.
- A request reaches back 31 days at most.

[How to read the table and the evidence](../time_reference.md#how-to-read-the-details).

## pegel

| resolution | datasets | source time zone | reference time | verified |
| --- | --- | --- | --- | --- |
| 1\_minute, 5\_minutes, 10\_minutes, 15\_minutes, hourly | all | Europe/Berlin, offset in each value | unverified (raw measurements; docs do not say instant or mean) | partly |

<details>
<summary>Evidence: 1 minute, 5 minutes, 10 minutes, 15 minutes, hourly</summary>

- **pegel/1\_minute, 5\_minutes, 10\_minutes, 15\_minutes, hourly**: Library: \`timestamp\` parsed with \`%Y-%m-%dT%H:%M:%S%z\` into UTC, so the offset decides and the repeated autumn hour stays distinct (src/wetterdienst/provider/wsv/pegel/api.py). The measurements URL carries `start=P<n>D` (api.py), the days the request's window reaches back plus a margin of two hours, 31 at most (31 for no window), since upstream returns its default of the last 10 days unless asked for more; a window that ended before the 31 days is not downloaded.

  In full, source time zone: Europe/Berlin local legal time (CET/CEST) with explicit UTC offset in each value

  Source: "timestamp Alle Zeitangaben erfolgen in lokaler gesetzlicher Zeit (MEZ/MESZ mit Sommerzeitumstellung): JSON-Format: Zeitstempel werden vollqualifiziert nach ISO 8601 mit explizitem Zeitzonenoffset zu UTC kodiert. Beispiel: 2025-09-25T10:00:00+02:00" (German: all times are in local legal time (CET/CEST with DST change); JSON: timestamps fully qualified ISO 8601 with explicit offset to UTC) and "Wasserstandsrohdaten des Pegels Bonn der letzten 10 Tage (Standardzeitraum)." (raw water-level data of the last 10 days (default period)) (https://www.pegelonline.wsv.de/webservice/dokuRestapi).

  Searched for Momentan/Mittelwert/Rohdaten: no statement of instant vs. mean.

</details>

## The clock change of 2026-10-25

The local hour from 02:00 came twice that night. What this provider's feeds showed:

<details>
<summary>What was read and what it showed</summary>

**wsv/pegel**: the `measurements.json` of the raw API and the library's answer for it: stage every 15 minutes at BONN and DRESDEN, air temperature every 15 minutes at UELZEN and every hour at LÜNEBURG and PASSAU DONAU, stage every minute at CUXHAVEN STEUBENHÖFT and HELGOLAND BINNENHAFEN. The stamps carry their offset, and the local 02:00 to 02:45 is there twice, as `+02:00` (00:00 to 00:45 UTC) and as `+01:00` (01:00 to 01:45 UTC); the library turns them into two different UTC stamps. Continuous in UTC at every station, none repeated or missing (33 values at 15 minutes from 22:00 UTC to 06:00 UTC, 9 hourly, 240 at one minute from 00:00 to 04:00 UTC), and every library value equals the source's at its UTC stamp. The value pattern fits UTC too (read on 2026-11-08): a tide fit with a surge spline over 30 days of the raw 1-minute stage, with the stamps after the change shifted by -60, 0 and +60 minutes, has the least error at no shift at Cuxhaven (rms 37.3, 33.8 and 39.6 cm), Helgoland, Wittdün and Büsum, and the M2 phase moves by 2 to 5 degrees across the change (an hour is 29 degrees). The air temperature of Waren, Potsdam and Uelzen fits a DWD 10-minute station 0.8 to 6.6 km away with the same lag before and after the change, within 10 minutes; Schwerin's fit is flat between 0 and +60 minutes, so it decides nothing.

</details>
