# Special values

The sources do not write a missing reading, a calm, a trace of rain or an obscured sky the same way. `wetterdienst`
reads each source's way to one rule per situation, so that the same situation comes back the same from every provider.

| You meet | You get |
| --- | --- |
| a missing value | null |
| a calm (wind direction 0 beside speed 0) | a null direction |
| a trace of precipitation | 0.0 |
| an obscured sky | null |
| an implausible value | null, or the value with a mark ([plausibility check](plausibility.md)) |

Where the library maps what the source wrote, the value keeps that text as the last token of `quality_flags`,
`raw:<text>` ([quality flags](quality-flags.md) lists the tokens provider by provider).

<details>
<summary>Where the token shows, checks against source codes, and how the rules are tested</summary>

One source writes `-999`, the next `---`, a third a 0 that looks like a reading. This page lists the rules and the
providers that apply them. The long shape drops the rows without a value by default, so the token shows with
`drop_nulls=False` or in the wide shape.

What the library finds implausible, rather than what the source writes as a code, is a
[plausibility check](plausibility.md) with a mode of its own: the rows of the table "Missing values and texts" that
name a range, an elevation, a stuck sensor, a jump between readings, a reading another contradicts (`consistency`, or
both readings of a pair, `relations`) or a floor are such checks.

They write `rejected:<check>,raw:<number>` (`hard`, which sets the value to null, and for `floor` to 0.0; the default but for `stuck`, `step`,
`source` and `relations`) or keep the value as `suspect:<check>` (`soft`). The codes of a source (`-999`, a calm, a
trace) are no check and have no mode.

The tests hold the rules to what each source writes: `tests/provider/value_stubs.py` serves a reading and the special
values of every provider through its own reader. `tests/provider/test_value_stubs.py` checks that no sentinel (a
number or text written in place of a value) reaches the values, that each keeps its `raw:` token, and that every wind
direction follows one of the two rules below: the calm, or the no-direction code.

</details>

## Wind

A wind direction of 0 is null beside a speed of 0 (a **calm**), or where the source means "no direction" by it or its data shows it is no bearing (a
**no-direction code**). Any other 0 beside a wind that blows stays, as a source may write north as 0.

| situation | rule | providers |
| --- | --- | --- |
| a direction of 0 beside a speed of 0 of the same reading (a calm) | null, `raw:0` (as the source writes it, `raw:0.0`) | every provider whose source writes one (listed below) |
| a direction of 0 beside a speed above 0 | the value 0, as a source may write north as 0 too; most write it 360 | the same providers, but see below for Geosphere, NWS and KNMI |
| a direction of 0 beside a speed the source does not give | the value 0 | the providers that read the speed beside the direction, all of the first row but Geosphere, KNMI and NWS |
| a no-direction code: a code of a variable or indeterminate direction | null, with the code | DWD observation, KNMI, Météo-France, AEMET, NOAA GHCN hourly, NWS, MET Norway Frost (codes below) |
| a no-direction code: a 0 the source names a code | null, `raw:0`, whatever the speed | DWD observation hourly `wind_synoptic`, IPMA |
| a no-direction code: a 0 that is neither a calm nor north | null, `raw:0`, whatever the speed | DWD observation hourly `urban_wind` |
| north | 360, as written; a 0 beside a wind that blows stays 0 | all; IPMA's codes 1 and 9 for north are read as 360 |
| a direction on a scale of points | read in degrees: DWD subdaily (32 points, 11.25 degrees each), IPMA (8 points, 45 degrees, north 360) | DWD subdaily, IPMA |
| a direction in tens of degrees | read in degrees | AEMET daily, ECCC |

<details>
<summary>The two rules, the providers of each row, and the evidence</summary>

Two rules decide a wind direction of 0. The **calm**: a 0 beside a speed of 0 of the same reading is null, and a 0
beside a wind that blows stays, as a source may write north as 0.

The **no-direction code**: a direction the source writes as a code of a variable wind or of no direction, or a 0 that
its data shows is neither a calm nor north, is null whatever the speed. The second is the one exception to the first,
and applies only where the source names the value a code or its data rules out a bearing; a 0 that may be north is
always the business of the calm.

**Providers whose source writes a calm**

- AEMET (hourly), DMI, DWD POI, FMI, Geosphere, KNMI (hourly), Met Office (hourly), Météo-France observation and
  synop, MeteoSwiss, NOAA GHCN hourly, NWS, SMHI.
- DWD observation (10 minute and hourly `wind`, 10 minute `wind_extreme` beside the gust, the urban 10 minute `wind`,
  subdaily `wind` beside a force of 0).
- ECCC (hourly; daily beside a gust of 0).
- HungaroMet (the direction of the highest gust beside the gust, the synoptic and the hourly direction beside the
  synoptic speed).
- MET Norway Frost (hourly).

**Evidence**

- HungaroMet: 56300 on 2003-11-15 has a gust of 0.0 and a direction of 0, and 104 of the 108 hours with an hourly
  direction of 0 a speed of 0.0; of the other 4 two are a calm that the hourly speed of 20 minutes before the stamp
  does not show, and stay 0; the 10-minute file never writes a 0 beside a speed of 0 but some direction, which stays.
- MET Norway Frost: 359 of 372 zeros at the foreign stations, 1,014 of 1,068 at 20 Norwegian ones, beside the speed of
  the same height (GH-3833).
- Geosphere and NWS write their 0 beside a speed of 0 only (every 0 of the files read), and null every 0 of the column.

**Codes of a variable or indeterminate direction**

- DWD observation `990`.
- KNMI `990` (hourly) and `0` ("0=calm/variable", the monthly and annual vector mean direction).
- Météo-France observation `999` and daily `400`, Météo-France synop `400`.
- AEMET daily `99` (variable direction) and `88` ("sin dato", no data).
- NOAA GHCN hourly `999`, NWS `VRB` (null from the source).
- MET Norway Frost `-3` ("No unique wind direction is given when winds are weak").

**A 0 that is a code, or neither a calm nor north**

- DWD observation hourly `wind_synoptic`: the sheet's "Windrichtung uml.,windstill DD=00", a variable or calm wind.
- IPMA: the point 0 of eight, "no direction", where north is 1 or 9.
- DWD observation hourly `urban_wind`: 1,288 zeros in 295,005 hours, never beside a speed of 0, and the six 10 minute
  directions of such an hour are spread over the compass (GH-2809); north is written 360.

**KNMI**

KNMI's hourly direction `DD` is the mean of the last 10 minutes of the hour ("0=windstil"), and the speed of those
10 minutes (`FF`) is no parameter of the library, which serves the hourly mean `FH`. Every 0 of `DD` is null: in
KNMI's hourly files of 2023 at stations 260, 240, 344 and 270 all 354 zeros are beside an `FF` of 0, which is the
rule of a calm with the speed it needs, and 223 of them beside an `FH` of 1 to 2 m/s, so `FH` cannot stand in for it.

</details>

## Not measured

A 0 the source writes for a quantity it did not measure is no reading, and is null with `raw:0`.

- ECCC's daily `wind_gust_max` is 0 below the 31 km/h the stations report gusts from, and `wind_direction_gust_max`
  beside it is null too.
- So is NOAA GHCN daily's `wind_gust_max` of 0 with source flag C (Environment Canada); a 0 of any other source is a
  gust of 0.

## Precipitation and snow

A trace (less than the gauge reads) comes back as 0.0 in one of two shapes, as the source writes it. Where the source writes 0 and a flag, the flag says it, as for
any other reading; where it writes a code in place of the value, the library maps the code to 0.0 and keeps it as
`raw:<code>`.

| situation | rule | providers |
| --- | --- | --- |
| a trace written as a code in the value | 0.0, `raw:<code>` | AEMET `Ip`, KNMI `-1` (also a trace of sunshine), Météo-France synop `-0.1` |
| a trace written as 0 and flagged | 0.0, the source's flag | CHMI `element:T`, ECCC `T`, NOAA GHCN `measurement:T`, NWS (`P0000`, quality `C`) |
| a value a model writes a little below 0 (check `floor`) | hard: 0.0, `rejected:floor,raw:<number>`; soft: the value, `suspect:floor` | DWD DMO, DWD MOSMIX-SNOW |
| a trace written as a plain 0 | 0.0 | Geosphere daily ("0=weniger als 1/10 mm"), Météo-France observation |
| no precipitation or no snow written as a code | 0.0, `raw:<code>` | FMI `-1.0`, Geosphere daily `-1.0` and `-1`, MET Norway Frost `-1` (snow depth; 6-hourly and hourly precipitation from 1982 on, null before it) |
| no precipitation written as a status | 0, the status as the quality flag | IMGW meteorology `9` |
| a dry hour the source leaves out | null: a METAR without a precipitation group, or an empty cell, cannot be told from a station without a gauge | NWS, NOAA GHCN hourly |

<details>
<summary>Which model values the check <code>floor</code> reads</summary>

It is for a precipitation, radiation, snow depth or duration a model writes a little below 0, to the tolerance of its
quantity; a value further below is the range's.

- DWD DMO `rr1` and `rr3` (ICON, to -0.10 mm), `rad1h` and `rads3` (to -0.77 and -0.46 J/cm2).
- DWD MOSMIX-SNOW `sncv` (the snow depth of a melting snow, -0.01 and -0.02 m).

</details>

## Cloud cover

Cloud cover is a share of the sky in percent; an obscured sky is null, never an amount.

| situation | rule | providers |
| --- | --- | --- |
| the sky obscured or not visible | null, `raw:<code>`, never an amount (9 oktas would read 112.5 %) | DWD observation `-1`, DWD POI `113` and `126`, KNMI `9`, Met Office `9`, Météo-France observation `9`, Météo-France synop `101`, MET Norway Frost `9` and `-3`, SMHI `113` |
| an obscured sky the source writes as no value | null, without a token | LHMT |
| oktas and percent | a share of the sky in percent: an okta is 12.5 %, a percent stays as the source writes it (Météo-France synop writes 1 okta as 10 %, the others as 12 or 13 %) | all |

## Missing values and texts

A missing value is null. A `raw:<text>` token goes only with a text the source documents (`---`, `-`, `NA`, `Ip`, a
sentinel number), where the reader maps it itself. A check in `soft` mode keeps the value and marks it `suspect:`; in
`hard` mode the value is null (the check `floor` sets 0.0).

| situation | rule | providers |
| --- | --- | --- |
| a missing-value sentinel (`-999`, `-9999`, `-99.0`, `-99.9`, `9999`, `99.9`, `99999.999`, `-None`, `---`, `-`, `NA`, `NaN`) | null, `raw:<sentinel>` | DWD observation and derived, DWD mosmix, dmo, POI and swsmos, FMI, HungaroMet, IMGW hydrology, IPMA, KNMI, Met Office, NOAA GHCN hourly |
| a code in a column of snow depths (`-3`, `-2`, `-1`) | null, `raw:<code>`, never a depth of -3 cm | HungaroMet `daily/rain` |
| the 198.15 K (-75.00 °C) a stopped sensor writes, exactly (GH-3681) | null, `raw:198.15` (kelvin, as DWD writes it) | DWD road (air and road surface temperature, seen in station group KM) |
| a value that is missing, written as an entry without `value` and with the flag `M` | null, with the flag as the source writes it (`M,qa:P`); no sentinel is written | NRCS SNOTEL |
| an empty field or a JSON null | null, without a token | every other provider |
| a value cell that is a text and no number, or a JSON `NaN` | null and counted by the core; a reader that knows the text keeps it as `raw:<text>` | all; `raw:` in AEMET, DWD POI, swsmos, mosmix and dmo, FMI, Met Office, Météo-France |
| a number padded with blanks | read | all (the core) |
| a value outside the physical range of its parameter that is no code (check `range`) | hard: null, `rejected:range,raw:<number>` as the source wrote it, in its unit; soft: the value, `suspect:range` | every network that has a quantity in the one table of ranges |
| a station pressure that does not fit the station's elevation (check `elevation`) | hard: null, `rejected:elevation,raw:<number>` as the source wrote it; soft: the value, `suspect:elevation` | every network that serves a station pressure |
| a temperature below 0 C in the French territories without frost (listed below) (check `range`; the humidity beside such a dew point is `consistency`) | hard: null, `rejected:range,raw:<number>` (humidity: `rejected:consistency,raw:<number>`); soft: the value, `suspect:range` or `suspect:consistency` | Météo-France observation and synop |
| a sensor stuck or dead over a period (check `stuck`, soft by default) | soft: the value, `suspect:stuck`; hard: null, `rejected:stuck,raw:<value>` | every observation network |
| a jump from the reading before, or away from both neighbours and back (check `step`, soft by default) | soft: the value, `suspect:step`; hard: null, `rejected:step,raw:<value>` | every observation network |
| a value inside every range that is no reading, beside another of its minute (check `consistency`) | hard: null, `rejected:consistency,raw:<value>`; soft: the value, `suspect:consistency` | DWD road (a road surface temperature more than 20 K above the air temperature of its minute with the sun more than 6 degrees below the horizon) |
| a sensor that holds one value for six hours (check `stuck`) | soft: the value, `suspect:stuck`; hard: null, `rejected:stuck,raw:<value>` | DWD road (air, dew point and road surface temperature; a precipitation intensity of one value above zero) |
| a value the source flags missing | null, the flag | CHMI `4`, EA `Missing`, ECCC `M`, IMGW meteorology `8` |
| a value the source's own flag marks erroneous or doubtful (check `source`, soft by default) | soft: the value, `suspect:source`; hard: null, `rejected:source,raw:<text>` (a suspect level stays `suspect:source`, see below) | GHCN `QFLAG` and GHCNh, Frost `7`, CHMI `1` and `2`, EA `Suspect`, Météo-France `2`, DMI `validity:false`, NWS `X`, `Q` and `B`, Hub'Eau `12`, DWD road `1`, MIDAS status `1`, GHCNh `o`, `f` and source 345's `3` |
| a value the source flags suspect or invalid, with no check yet | the value, with the flag | RMI `validated`, SMHI `Y` (neither is a verdict, see [what is not read](plausibility/judging.md#the-sources-own-verdict-source)) |

<details>
<summary>What the core counts, and which readings each check takes</summary>

The core reads every value as a number. A value cell that is a text and no number (`nan` and `inf` among them) is
null there, and one debug line per frame says how many: that count is the floor every provider gets.

**Sentinels and the source's flags**

- HungaroMet: the snow depth of the rain stations is a depth in centimetres, or `-3` patches of snow, `-2` under
  0.5 cm, `-1` not measurable.
- Check `source`: the suspect level, GHCNh `Suspect` and 382 `R`, CHMI `Suspect`, MADIS `Questioned`, GHCNh `f`,
  stays `suspect:source`.

**Range**

- The one table of ranges is `wetterdienst.model.plausibility_ranges`, the same for every provider.
- Examples of what it finds:
  - at DMI and RMI: 4021 °C, a rain beyond the records;
  - a relative humidity below 1 % (an exact 0.0 of DWD's urban 10-minute data, 0.1 of DWD road);
  - at DWD observation: a wind speed below 0 or above 115 m/s; `pressure_air_site` outside 300 to 1100 hPa,
    `pressure_air_sea_level` outside 850 to 1100 hPa;
  - at Météo-France synop: `pres`, `pmer`, the temperatures and the dew point, and `rr1` to `rr24` beyond the records;
  - at Geosphere: a `-1` of rain outside the daily code.

**Elevation**

- The standard atmosphere does not allow the pressure at the elevation of the station in the station list (143 hPa
  below it at sea level, 75 hPa above it): a reading inside the bounds of the world that is mistyped (1093.3 hPa at
  48 m) or is the pressure of another height (968.6 hPa at the Zugspitze, 2,956 m).
- Every network that serves `pressure_air_site`, `_mean`, `_min` or `_max` (DWD observation, Météo-France observation
  and synop, MeteoSwiss, Geosphere, ...).
- A station without an elevation in the list is held to the bounds of the world only, and so is a `noaa/ghcn` station
  listed at 0.0 m (its lists write 0.0 for an unknown height).

**Frost where there is none**

- The parameters are air at 2 m, its extremes and the dew point of Guadeloupe (971), Martinique (972), Guyane (973),
  Mayotte (985), Wallis-et-Futuna (986), French Polynesia (987) and the Îles Éparses (984: Glorieuses, Juan de Nova,
  Europa, Tromelin).
- The 24 synop stations are named in `synop/api.py`. The relative humidity of the row whose dew point is nulled is
  included (the same hygrometer failed, `raw:<number>`).
- Not La Réunion, where frost occurs at altitude, nor Saint-Pierre-et-Miquelon, the southern territories (Kerguelen,
  Crozet, Nouvelle-Amsterdam, Dumont d'Urville) or New Caledonia.

**Stuck sensors**

- A run of one value of the air temperature, the dew point, the pressure, the mean wind speed, and of a day the rain,
  the gust and the snow, as long as the table of [the limit of a run](plausibility/judging.md#the-limit-of-a-run) says.
- For example 72 hourly readings of a pressure, 5 days, 36 at 10 minutes, which is the pressure of a station without a
  barometer, and 24 hourly readings of a temperature at tenths of a degree; also RMI (sunshine of station 6477).

**Jumps**

- A reading that differs from the one before it by more than the weather does in that time, or that jumps away from
  both neighbours and back.
- It reads the air temperature and the dew point (a spike of 8 K in an hour, a step of 20 K; a day: a spike of 25 K),
  the pressure (60 hPa) and the mean wind speed (a spike of 10 m/s, a step of 15 m/s), as the table of
  [the limits of a jump](plausibility/judging.md#the-limits-of-a-jump-step) says.

</details>

## As published

These values are returned as the source writes them, with no token:

- visibility at the top of the sensor's range: a lower bound, not the visibility;
- a radiation of 0 at night, and a long wave radiation balance that is negative (DWD DMO `radl3`);
- a snow depth below 0 that no source documents (MeteoSwiss);
- a monthly mean relative humidity that is implausibly low for its station but not under 1 % (GH-3773);
- a sunshine duration longer than the daylight but within its span plus 5 %.

<details>
<summary>The sensors, numbers and reasons behind each</summary>

**Visibility**

- The tops are DWD 75,000 m, SMHI 75,000, 99,999 and, at one 1 minute station, 50,000 m, FMI 50,000 m, NWS and NOAA
  GHCN 16,093 m, ECCC 24.1 km, Météo-France synop 60,000 to 80,000 m. A visibility at that value says only that it was
  at least that far.
- The DWD readings of 1949 to 1953 end their scale at 99,990 m (25 readings at three of eight stations read, alone or
  in runs of up to three, beside readings of 50,000, 60,000 and 80,000 m): it marks a visibility beyond the last step
  of the scale, 80,000 m, and is no code; the description names `-999` only.

**Snow depth**

- MeteoSwiss' automatic gauge `htoautd0` reads -1 to -5 cm on warm days (11 % of the hours at PLF), a spread around a
  bare ground and not a code.

**Humidity**

- Météo-France's Crozet (98404004, sub-Antarctic) has 6.0 % (1997-07) and 20.0 % (2002-08), both validated (code 1),
  and 48.0 % (2009-06, code 9), against a median of 83 % over its 326 months.
- The sources document no code for them and no floor that spares the deserts (1 % at the hourly data of Death Valley,
  Tamanrasset and Atacama) reaches them, so they are a judgement call: kept, as published, with no token.

**Sunshine**

- A duration above the span plus 5 % is rejected by `range`; a station's sensor known to be stuck, RMI, is `stuck`'s.

</details>

## Checked late against the live source

The special values of AEMET, KNMI and the Met Office were checked later, as they need a key or a login. A code that a
source documents and the library does not map shows as a value: report it as an issue.

<details>
<summary>What was read, on 2026-11-22 and 2026-11-23</summary>

[GH-3137](https://github.com/earthobservations/wetterdienst/issues/3137) listed three providers whose special values
and descriptions needed a key or a login to check. Read on 2026-11-22 and 2026-11-23
([GH-4321](https://github.com/earthobservations/wetterdienst/issues/4321)):

- `aemet`: the reader against a live answer (Madrid Retiro, daily, monthly, annual and the latest hourly: the values
  equal the raw rows), and its 39 descriptions against the `metadatos` of each answer. The units text of the daily
  `dir` words the `88` ("sin dato") that the reader maps beside the `99`;
- `knmi`: the descriptions against the collections' metadata of the EDR API (10-minute, monthly and annual) and the
  headers of the daily and hourly text exports. The 10-minute `n` carries a 9 (fog, the sky invisible), which the
  reader maps as the hourly one;
- `metoffice/observation`: the descriptions against the MIDAS tables. The stub serves the `NA` text only; a wind
  direction of 0 and the cloud code 9 are mapped as the page above says, from the files read, and the MIDAS tables
  word no code 9 for the cloud.

</details>
