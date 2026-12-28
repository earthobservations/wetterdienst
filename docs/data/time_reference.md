# Time zones and reference times

Every `timestamp` wetterdienst returns is in UTC (`datetime[us, UTC]`), for values, interpolated values and summaries
alike. What it marks differs by provider: the start or the end of a period, or the moment of a reading. Get that wrong
and the result is an hour or a day off, without any error.

## What a timestamp means

The position of a stamp is `timestamp_position`, served by `coverage` and by the `metadata` block of an answer:

| Position | The timestamp is |
| --- | --- |
| `instant` | the moment the value was observed |
| `start` | the start of the period the value covers |
| `end` | the end of that period |
| `middle` | its middle |
| `null` | not stated by the provider |

Within one dataset it can differ by parameter; then each parameter states its own. What the value is, a reading or
an aggregate, is its `aggregation`.

- **Daily:** mostly the date at 00:00 UTC of the provider's own day, whatever hours that day covers and whatever zone
  the provider keeps its days in. A request for one day (`start` and `end` the same date) then returns that day's
  values. The details say where it is not so.
- **Monthly and annual:** mostly 00:00 UTC on the first day of the month, or on 1 January.

## What to watch for

- **A day is not 00 to 24 UTC.** Precipitation from 06 UTC to 06 UTC is common. Every daily data page says which hours
  its values cover.
- **The window picks stamps.** A value is returned only if its stamp lies in the window, both ends included. So
  `timestamp=2023-06` holds no annual value and `2023` does; such an answer says which window to ask.
  (`knmi/observation` starts a request for one daily, monthly or annual resolution at the start of that day, month or
  year.)
- **A bound without a time zone is UTC.**
- **Hours:** most hourly sums end at the stamp, but DMI's mostly start there.
- **Old data:** some DWD stamps were not in UTC; some are still returned unshifted, and not all of those are flagged. See [DWD's known deviations](time_reference/dwd.md#known-deviations).
- **Not stated stays not stated:** wetterdienst does not guess a position. The details say where the data suggest one.

## Providers at a glance

Providers state their stamps in UTC, except these, whose stamps wetterdienst converts or takes as they are:

- **Local time:** DMI (daily and coarser, Danish time), ECCC (standard time, sub-daily), NRCS (UTC-8, Alaska UTC-9),
  WSV (with an offset in each value), Météo-France's overseas observations, HungaroMet's rain gauges, NOAA's daily values,
  DWD alerts and some older DWD data.
- **Not stated:** the Environment Agency, IPMA and some DWD, AEMET and IMGW data.

"Daily" is what a value dated D covers. Follow the link for every resolution and parameter.

| Provider | Sub-daily stamp | Daily value of D |
| --- | --- | --- |
| [AEMET](time_reference/aemet.md) | end | precipitation 07 to 07, zone not stated |
| [CHMI](time_reference/chmi.md) | end (observed) | precipitation from 06 UTC of D (observed) |
| [DMI](time_reference/dmi.md) | mostly start | local day; Greenland and Faroe Islands 06 to 06 UTC |
| [DWD](time_reference/dwd.md) | end, instant or not stated | differs by parameter and year |
| [Environment Agency](time_reference/ea.md) | instant | 09:00 of D to 09:00 of D+1 (observed) |
| [Eaufrance](time_reference/eaufrance.md) | instant | none served |
| [ECCC](time_reference/eccc.md) | instant; precipitation not stated | max/min: mostly 06:01 UTC of D to 06:00 of D+1; calendar day at once-a-day stations |
| [FMI](time_reference/fmi.md) | instant; aggregates not stated | rain 06 to 06 UTC (observed) |
| [GeoSphere](time_reference/geosphere.md) | end (precipitation) | precipitation 06:01 UTC to 06:00 next day |
| [HungaroMet](time_reference/hungaromet.md) | end or instant | 23 to 23 UTC; precipitation about 06 to 06 UTC |
| [IMGW](time_reference/imgw.md) | none served | precipitation 06 to 06 UTC |
| [IPMA](time_reference/ipma.md) | not stated | none served |
| [KNMI](time_reference/knmi.md) | end | UTC day |
| [LHMT](time_reference/lhmt.md) | instant; sums not stated | none served |
| [Météo-France](time_reference/meteofrance.md) | instant or end | precipitation 06 to 06 |
| [MeteoSwiss](time_reference/meteoswiss.md) | end | 00 to 24 UTC; precipitation 06 to 06 |
| [MET Norway](time_reference/metno.md) | instant or not stated | mean: calendar day; precipitation: 24 h to 06 UTC of D |
| [Met Office](time_reference/metoffice.md) | end or instant | mostly the 24 h to 09 UTC of D |
| [NOAA](time_reference/noaa.md) | instant; precipitation end | the station's observing day |
| [NRCS](time_reference/nrcs.md) | instant; totals end | 00 to 24 standard time |
| [NWS](time_reference/nws.md) | instant; precipitation end | none served |
| [RMI](time_reference/rmi.md) | end (observed) | UTC day |
| [SMHI](time_reference/smhi.md) | instant or not stated | differs by parameter |
| [WSV](time_reference/wsv.md) | not stated | none served |

<details>
<summary>How to read the details</summary>

### How to read the details

Each provider page has tables of the data (resolutions, and the datasets where a row is not about all of them) with
their reference time, and under each table the evidence, folded.

- **source time zone** (in the evidence): the zone in which the provider states its stamps.
- **reference time**: where the stamp sits in the row's period (`timestamp_position`). `mixed` means that the datasets,
  parameters or periods of the row differ; the brackets say how. A row that answers for some parameters only is `mixed`.
- For a daily stamp, `start` and `end` say that the day's window begins or ends on that date. The day is the source's
  own, in its local time or MOZ (mean local time), not the UTC date: a window of 0 to 24 MOZ, 23 UTC of the day before
  to 23 UTC, is `start`, as a CET day is.
- **`measured:`** is a verdict from comparing the data with a finer or an independent series (the 10 minute series of
  the same station, NOAA ISD, the daily sum of 1-minute values), not a sentence of the provider. The evidence gives
  stations, span, hours compared and matches. A position is declared in the metadata only where the match is clear in
  every span. Such a row is `partly` verified at most.
- **`unverified`** means the provider's documentation does not state it, or states what the data contradict (DWD urban
  hourly soil, [GH-3939](https://github.com/earthobservations/wetterdienst/issues/3939)). The cell holds no guess; an
  observation stands in brackets.
- **verified** (in the evidence): `yes` if the quoted text defines both zone and reference time as shown, `partly` if it defines one of
  them or one rests on the stamp's format or the field names alone, `no` if the documentation defines neither.
- The evidence gives what the library does with the stamp and the provider's sentences the row rests on, with their
  addresses. German, French, Polish and Spanish quotations are in the original.

What the readers do with a request's window in the code is in
[Timestamps in the providers' code](../contribution/time-stamps.md).

</details>

## The change of clocks

In the night of 2026-10-25 the clocks of Germany, France and the other countries on CEST went back at 01:00 UTC, so the local hour 02:00 to 02:59 came twice, first at
+02:00, then at +01:00. Feeds that stamp in UTC or with an offset show ordinary hours. The short-window feeds were read on 2026-10-26
([#3137](https://github.com/earthobservations/wetterdienst/issues/3137)), with the library and, where it matters, the
raw file.

| Feed | Result |
| --- | --- |
| [WSV](time_reference/wsv.md#the-clock-change-of-2026-10-25) | no stamp repeated or missing |
| [Hub'Eau](time_reference/eaufrance.md#the-clock-change-of-2026-10-25) | no defect |
| [DWD MOSMIX, DMO, alerts](time_reference/dwd.md#the-clock-change-of-2026-10-25) | no defect |
| [DWD POI](time_reference/dwd.md#the-clock-change-of-2026-10-25) | not caught: the file no longer held the change |
| [IPMA](time_reference/ipma.md#the-clock-change-of-2026-10-25) | not caught |
| [NWS](time_reference/nws.md#the-clock-change-of-2026-10-25) | no defect (clocks went back on 2026-11-01; read on 2026-11-07) |

The spring change, with the missing local hour, can be read only on the day, from a copy of each short-window file
taken before it rolls over: 2027-03-28 at 01:00 UTC for the European feeds and 2027-03-14 for NWS. Nothing is read of
it yet, and the table cells that depend on it stay as they are.

<details>
<summary>Where the old sections went</summary>

#### aemet

[AEMET timestamps](time_reference/aemet.md)

#### chmi

[CHMI timestamps](time_reference/chmi.md)

#### dmi

[DMI timestamps](time_reference/dmi.md)

#### dwd

[DWD timestamps](time_reference/dwd.md)

#### eccc

[ECCC timestamps](time_reference/eccc.md)

#### fmi

[FMI timestamps](time_reference/fmi.md)

#### imgw

[IMGW timestamps](time_reference/imgw.md)

#### ipma

[IPMA timestamps](time_reference/ipma.md)

#### knmi

[KNMI timestamps](time_reference/knmi.md)

#### lhmt

[LHMT timestamps](time_reference/lhmt.md)

#### noaa

[NOAA timestamps](time_reference/noaa.md)

#### nrcs

[NRCS timestamps](time_reference/nrcs.md)

#### rmi

[RMI timestamps](time_reference/rmi.md)

#### wsv

[WSV timestamps](time_reference/wsv.md)

#### ea

[Environment Agency timestamps](time_reference/ea.md)

#### nws

[NWS timestamps](time_reference/nws.md)

#### eaufrance

[Eaufrance timestamps](time_reference/eaufrance.md)

#### geosphere

[GeoSphere timestamps](time_reference/geosphere.md)

#### hungaromet

[HungaroMet timestamps](time_reference/hungaromet.md)

#### meteofrance

[Météo-France timestamps](time_reference/meteofrance.md)

#### meteoswiss

[MeteoSwiss timestamps](time_reference/meteoswiss.md)

#### metno

[MET Norway timestamps](time_reference/metno.md)

#### metoffice

[Met Office timestamps](time_reference/metoffice.md)

#### smhi

[SMHI timestamps](time_reference/smhi.md)

</details>

```{toctree}
:hidden:

AEMET <time_reference/aemet.md>
CHMI <time_reference/chmi.md>
DMI <time_reference/dmi.md>
DWD <time_reference/dwd.md>
Environment Agency <time_reference/ea.md>
Eaufrance <time_reference/eaufrance.md>
ECCC <time_reference/eccc.md>
FMI <time_reference/fmi.md>
GeoSphere <time_reference/geosphere.md>
HungaroMet <time_reference/hungaromet.md>
IMGW <time_reference/imgw.md>
IPMA <time_reference/ipma.md>
KNMI <time_reference/knmi.md>
LHMT <time_reference/lhmt.md>
Météo-France <time_reference/meteofrance.md>
MeteoSwiss <time_reference/meteoswiss.md>
MET Norway <time_reference/metno.md>
Met Office <time_reference/metoffice.md>
NOAA <time_reference/noaa.md>
NRCS <time_reference/nrcs.md>
NWS <time_reference/nws.md>
RMI <time_reference/rmi.md>
SMHI <time_reference/smhi.md>
WSV <time_reference/wsv.md>
```
