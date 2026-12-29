# Quality flags

Every reading has one string column, `quality_flags` (in the wide shape `<parameter>_quality_flags`),
holding the flags its source publishes for it, and what wetterdienst itself found doubtful about the value.

- The meaning of a code differs from provider to provider, so a code from one says nothing about one from another;
  none is a scale of better and worse unless the table says so.
- The column is null where the source gives no flag, which is the case for every provider not listed below (the `suspect:`,
  `rejected:` and `raw:` tokens apart).
- Interpolated and summarized results have no such column, as they are made of several stations' readings.

## What you see

| Token | What it says |
| --- | --- |
| `T`, `Good`, `3` | the source's quality flag, as it writes it |
| `kind:code` (`measurement:T`) | a further kind of flag, of the source or (`zone:`, some `completeness:`) of this library |
| `suspect:<check>` | a check of wetterdienst, or the source's own verdict, doubts the value; it is kept (the mode `soft`) |
| `rejected:<check>,raw:<number>` | the value is set to null (the mode `hard`; the check `floor` sets 0.0) |
| `raw:<text>` | the text the source wrote for a missing or special value |

The checks are [plausibility checks](plausibility.md). Take the tokens apart with `str.split(",")`; where a numeric
code was used before, cast it. The codes of each provider are in [the table below](#codes-by-provider), the `raw:`
tokens in [the second one](#sentinels-in-quality_flags).

<details>
<summary>The tokens in full</summary>

- A source with one flag: its plain code as the source writes it, only trimmed (`T`, `Good`, `3`).
- A source with several kinds of flag: the ordinary quality flag first as a plain code, then every other
  kind as `kind:code`, comma-separated, in a fixed order per provider (`G,measurement:T,source:7`,
  `3,element:E`). A blank flag is left out, so a plain token is always the quality flag, and
  `measurement:T` alone is a reading whose quality flag is blank.

**Missing-value sentinels** (a number or text a source writes in place of a value):

- A value the provider maps from a missing-value sentinel carries the text the source wrote for it as the
  last token, `raw:<text>`, after the quality flag and the other kinds (`3,raw:-999`, `raw:-99.0`,
  `raw:NaN`). The value is null, or what the source documents the code to stand for (`0.0` for a
  precipitation of `-1.0`), and the text stays beside it.
- It is the cell as the source writes it, `-999.0` where the source writes that; where the value comes as a JSON
  number the text is the one the provider declares.
- The long shape drops the rows without a value by default, so the token shows with `drop_nulls=False` or in the
  wide shape; a filter on a null `quality_flags` as "no flag" meets these rows then.

**Plausibility checks:**

- A number no sensor can have produced that is no code (4021 degrees for a daily maximum, 17,802 mm for a month of
  rain, a barometer that held one value for a month) is judged by a [plausibility check](plausibility.md), and its
  token comes before `raw:`.
- Where the check is `hard` the value is null and the token is `rejected:<check>,raw:<number>`, the number as short
  as it can be written (`rejected:range,raw:4021`, `rejected:range,raw:110.26`; the text the source wrote where it
  gives one, `raw:-0.80`).
- Where it is `soft` the value is kept and the token is `suspect:<check>`, with no `raw:` of its own (a hard `floor`
  keeps the value as 0.0, and a soft check that also finds it is written before `rejected:floor,raw:`).
- The checks are `range`, `elevation`, `stuck`, `consistency`, `floor`, `limits` (the bounds you set), `source` (the
  source's own verdict), `step` (a jump between consecutive readings) and `relations` (two readings of one file that
  contradict each other), several joined with `+` (`suspect:range+stuck`).
- The `plausibility` option sets the mode of each, and every check is hard but `stuck`, `step`, `source` and
  `relations`.
- The ranges are generous and, for the rain and the sunshine of a span, grow with the resolution (what is no reading
  of a minute is one of a day), so a value that is only odd stays.
- `raw:` without `rejected:` before it is the source's own code (`-999`, `---`), which no check judged.

**The source's own verdict:**

- A code of a source's own flag that the documentation words as erroneous, suspect or doubtful (`QFLAG` `X`, Frost
  `7`, an Environment Agency `Suspect`, DMI `validity:false`, ...) is judged by the check `source`, which is `soft`
  by default: the value is kept and the token is `suspect:source` after the source's own flags
  (`X,measurement:T,source:0,suspect:source`).
- Where it is `hard` the value is null and the token `rejected:source,raw:<text>`, but for the milder level of a source that has
  two (GHCNh `Suspect` and source 382 `R`, CHMI `Suspect`, MADIS `Questioned`, GHCNh `f`), which stays `suspect:source`.
- The codes of each provider, with the wording of its documentation, are on the
  [plausibility page](plausibility/judging.md#the-sources-own-verdict-source).

**Reading the tokens** (polars):

- `str.split(",")` takes the tokens apart; where a numeric code was used before, cast it:
  `pl.col("quality_flags").cast(pl.Int64, strict=False)`.
- A code that is no number (IMGW's `Z`) and a value with several tokens become null, so take the first token of a
  code that can be followed by `raw:` or a further kind:
  `pl.col("quality_flags").str.split(",").list.first().cast(pl.Int64, strict=False)`.
- The sentinel of a reading is `pl.col("quality_flags").str.extract(r"raw:([^,]*)$")`.

</details>

## Codes by provider

The first table lists the plain codes and the further kinds; the `raw:` tokens are in the second one,
[below it](#sentinels-in-quality_flags).

| Provider | codes in `quality_flags` |
| --- | --- |
| DWD observation | `QN`, the quality control level of the file's row: [the levels below](#dwds-quality-levels-qn); hourly `sun` and `temperature_air` can add `zone:` tokens |
| DWD derived | hourly `radiation_global` and `sunshine_duration` (`QN_952`): `500` to `503`; the other derived datasets: null |
| DWD phenology | `Qualitaetsniveau`: `1` only formal control, `7` second control done, before correction, `10` quality control finished, all corrections finished |
| DWD road | the station's own verdict: `1` suspect, `0` checked and not found suspect, null unknown ([details](provider/dwd/road/15_minutes.md)) |
| DWD mosmix, dmo, poi, swsmos, radar and the other DWD networks | null (apart from the `suspect:`/`rejected:` and `raw:` tokens) |
| Met Office observation | the MIDAS `*_q` flag `MESQL`, a five digit compound code; not a scale |
| RMI | the validation of the value in `qc_flags`: `1` validated, `0` not validated |
| IMGW meteorology | `8` no measurement (value null), `9` the phenomenon did not occur (value 0), `Z` a collective total (`o_d` only), `11` a day absent from a month (value 0, this library's own); blank is null |
| HungaroMet | null (apart from the `raw:` tokens) |
| IMGW hydrology, WSV, FMI, KNMI, IPMA, LHMT, MeteoSwiss, AEMET, Météo-France synop | null (apart from the `suspect:`/`rejected:` and `raw:` tokens) |
| Geosphere | the `<parameter>_flag`, code list q21: `0` unchecked, `10` to `12` checked automatically, `20` to `22` checked manually. Not a scale |
| DMI | `qcStatus` (`manual`, `none`), then `validity:`, `n:<count>` and `completeness:Incomplete` |
| Hubeau (Eaufrance) | `code_qualification_obs`: `0` neutre, `4` faible, `8` forte, `12` douteuse, `16` non qualifiée, `20` bonne, `30` estimée |
| MET Norway Frost | `qualityCode` `0` to `7`, then `completeness:Incomplete` |
| ECCC | the `*_FLAG` letter of the value: `M` missing, `E` estimated, `T` trace, ... (null for monthly) |
| EA hydrology | `Good`, `Estimated`, `Suspect`, `Unchecked`, `Missing`, then `completeness:` |
| Météo-France observation | the `Q<parameter>` code: `9` filtered, `0` protected, `1` validated, `2` doubtful |
| NOAA GHCN daily | `QFLAG,measurement:MFLAG,source:SFLAG` |
| NOAA GHCN hourly (GHCNh) | `QUALITY,measurement:MEASUREMENT,source:SOURCE` |
| CHMI | daily, 10 minutes, hourly: `QUALITY` `0` to `5`, then `element:FLAG`; monthly and annual: `interrupted:I` |
| NRCS SNOTEL | `qcFlag`, then `qa:` and `qaFlag` (`V,qa:P`) |
| NWS | the MADIS `qualityControl` flag: `Z`, `C`, `S`, `V`, `X`, `Q`, `G`, `B`, `T` |
| SMHI | `Kvalitet`: `G` checked and approved, `Y` not checked, suspect or aggregated |

<details>
<summary>Each provider's codes in full, with the sources</summary>

The sources call the field by many names (DWD `QN`, MIDAS `MESQL`, ECCC `Flag`, SMHI `Kvalitet`, GHCN `QFLAG`, NWS
`qualityControl`, Frost `qualityCode`, Hubeau `code_qualification_obs`, Météo-France `Q<parameter>`).

**DWD observation**

- `QN`, the quality control level of the file's row, as DWD writes it and words it
  (`with_metadata` lists those of the datasets read).
- Hourly, daily and monthly station data list `1` to `3`, `5`, `7`, `8`, `9` and `10` (data up to and including 1980
  reach `5` at best); the 1, 5 and 10 minute data `1` to `3`; the description of the hourly urban data lists `1` and
  `2`, and their data carry `3` as well; for other datasets DWD describes none.
- Hourly `sun` adds `zone:woz` for a stamp of a period in the station's local true solar time, not UTC
  (`10,zone:woz`).
- Hourly `temperature_air` adds `zone:mez` for a stamp that was MEZ, UTC+1, in a period DWD's Metadaten_Parameter
  calls "Stundenwerte in MEZ (MD)" and is returned shifted to UTC (`3,zone:mez`).
- It adds `zone:mez-1973-75` for the batch of 1973 to 1975 whose analog recorder still lags by about 0.4 h, and
  `zone:mez-local-mean-time` for the East German months (1952 to 1961, Potsdam 1973 to 1975-05) whose stamps were in
  mean local time and are still 0.2 to 0.5 h early after the shift.
- `DwdObservationRequest.describe_fields` prints the table of a dataset.

**DWD derived**

- Hourly `radiation_global` and `sunshine_duration` (DUETT, `QN_952`): the scope of the input data used for merging,
  `500` DUETT data without station and satellite data, `501` DUETT data based on station data only,
  `502` DUETT data based on satellite data only, `503` DUETT data based on (max 42) station and satellite data
  ([DWD's description](https://opendata.dwd.de/climate_environment/CDC/derived_germany/climate/hourly/duett/DESCRIPTION_derived_germany-climate-hourly-duett_en.pdf)).

**DWD phenology**

- The wording above is DWD's English description; its German one words `7` as "geprüft, nicht korrigiert", and DWD's
  [German table of the phenology levels](https://opendata.dwd.de/climate_environment/CDC/help/PH_Beschreibung_Phaenologie_Qualitaetsniveau.txt)
  as "in ROUTINE geprüft, aber keine Korrekturen (z.B. RR_UN vor Korrektur)".

**DWD road**

- The verdict is read from `qualityInformationAwsData`. The 198.15 K a stopped sensor writes is null with
  `raw:198.15`, and a sensor that holds any other value is the check `stuck`, `suspect:stuck`.

**Met Office observation**

- The flag is written by the file as an integer so that its leading zeros are missing (`2576` is `02576`;
  `str.zfill(5)` restores them) (marker, estimate, status, query, level:
  [QC flags](https://dap.ceda.ac.uk/badc/ukmo-midas/metadata/doc/QC_J_flags.html)).

**IMGW meteorology**

- The codes are the status column beside the value. Blank status is null. `11` is this library's own, for a day absent from a month that
  is present (`daily/precipitation`, value 0).

**HungaroMet**

- The `Q_<parameter>` column beside each value is "fejlesztésre fenntartva" (reserved for development) and empty in
  every file.

**Geosphere**

- The `<parameter>_flag` of the klima-v2 datasets (10 minutes, hourly, daily, monthly), code list q21 in the
  [datasets' metadata](https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d/metadata), written as a
  whole number (the source writes `20.0` in a column that has gaps).
- `0` ungeprüfte Daten, `10` automatisch geprüft, `11` automatisch geprüft (verändert), `12` automatisch geprüft
  (original), `20` manuell geprüft (unbekannt), `21` manuell geprüft (verändert), `22` manuell geprüft (original).
- Null where the source's flag is empty ("undefiniert"), so a value without one has no such token.
- The flag of the reduced air pressure (`pred`) of the hourly dataset is not documented with a code list: its value
  is written as the source gives it.

**DMI**

- `qcStatus`: `manual` quality controlled by DMI's climatologists, `none` not controlled.
- Then `validity:true` or `validity:false`, whether the climatologists consider the value valid ("Invalid data is
  generally not correct"; mostly Greenland).
- Then `n:<count>`, the number of readings the value was computed from (`noValuesInCalculation`; a daily value of
  fewer than 4, a monthly of fewer than 14 and a yearly of fewer than 183 is `suspect:source`, unless the period had
  not ended).
- Then `completeness:Incomplete` for a monthly or annual value of the month or year still running (the readings so
  far; DMI marks none); a daily value of a day that has not ended is not returned.

**Hubeau (Eaufrance)**

- These are the seven values of the
  [Hub'Eau API documentation](https://hubeau.eaufrance.fr/api/v2/hydrometrie/api-docs).

**MET Norway Frost**

- `qualityCode`: `0` controlled and found O.K., `1` controlled and corrected or interpolated, `2` slightly uncertain,
  not controlled, `4` slightly uncertain, not corrected, `5` very uncertain, not corrected, `6` very uncertain, model
  data, `7` erroneous, not corrected.
- Then `completeness:Incomplete` on a monthly value whose window had not closed when it was served (the month so far,
  partial: the calendar month closes at its end, the `PT6H` sum at 06 UTC and the `PT18H` extremes at 18 UTC of its
  last day, [details](provider/metno/frost/index.md#windows-that-have-not-closed)).
- Frost marks no such value, so this library does; a closed window has no token, and a daily value of an open window
  is not returned.

**EA hydrology**

- The codes are the reading's `quality`; then `completeness:Complete` or `completeness:Incomplete`, whether the value
  is based on complete data (`Good,completeness:Complete`).
- Only daily readings carry it, and not all of them; a reading without one has the quality alone.

**NOAA GHCN daily**

- `QFLAG,measurement:MFLAG,source:SFLAG` of the value's attributes: the check it failed (`X` bounds, `G` gap, ...), how the value was made (`T` trace, ...) and
  where it came from (`0` U.S. Cooperative Summary of the Day, ...), as in the GHCN-Daily `readme.txt`.

**NOAA GHCN hourly (GHCNh)**

- The `<element>_Quality_Code` of the value as the file writes it, case included (`q` and `Q` differ), kept for a
  suspect or erroneous value too.
- Then its `<element>_Measurement_Code` (how the value was made, by element and by source as Table 2 of the
  documentation lists it: `N` a normal and `C` a calm wind, `D` a derived relative humidity or wet bulb, `0` to `8`
  the tendency of the 3-hour pressure change, `T` or `2` a trace of precipitation, `1` and `2` of a snow depth, ...)
- and its `<element>_Source_Code` (the data source, `335`, `223`, ... as `ghcnh-source-list.pdf` lists it); a code
  the file leaves blank, or writes `Null` (sources 245 and 367), is left out, so `4,source:335` has no measurement
  code.
- The meaning of the quality code (and of the measurement code) depends on the element's source, as Table 3 of the
  [GHCNh documentation](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf)
  lists it.
- Sources 313, 314, 315, 322, 335, 343, 344, 346: `0` passed gross limits, `1` passed all checks, `2` suspect, `3`
  erroneous, `4` to `7` the same four from an NCEI data source, `9` passed gross limits if the element is present.
- Sources 220, 221, 222, 223, 347, 348: `0` not checked, `1` good, `2` suspect, `3` erroneous, `4` calculated, `5`
  removed.
- Sources 345 and 382 have codes of their own, and some sources have codes Table 3 does not list (`0` and `1` of
  source 401).
- A letter is mostly a check of the integration run on temperature, dew point, station and sea level pressure, wind
  direction and wind speed (`c` climatological outlier, `s` spike, `f` frequent value, `o` odd cluster, ...); on a
  derived humidity or wet bulb `f` is a suspect input and `o` a relative humidity out of range; `A`, `P`, `U` and the
  `q` of source 382 are legacy letters.

**CHMI**

- Daily, 10 minutes, hourly: `QUALITY`, then `element:FLAG`: `0` good, `1` suspect, `2` poor, `3` estimated, `4`
  missing, `5` unknown (`meta4.csv`), and the letter of the element's own table (`meta3.csv`: SRA `T` an amount too
  small to measure, ...).
- Monthly and annual (no `QUALITY`, no `FLAG`): `interrupted:I`, the value is computed although daily values of the
  period are missing (`FLAG_INTERRUPTED`).
- `repeat:*` (`FLAG_REPEAT`, a `MAX` or `MIN` reached on more than one day) is read too but sits on `MAX`/`MIN` rows
  only, which no monthly or annual parameter is, so it does not show today.
- CHMI documents neither flag; the meaning is read from the files against their daily files.

**NRCS SNOTEL**

- The quality control flag `qcFlag`, then `qa:` and the quality assurance flag `qaFlag`: `V` valid, `N` no profile,
  `E` edit, `K` estimate, `C` correction, `B` back estimate, `X` external estimate, `S` suspect, `M` missing.
- The `qa:` codes are `U` unknown, `R` raw, `P` provisional and `A` approved
  ([the flags of the NWCC](https://wcc.sc.egov.usda.gov/reportGenerator/)).
- The API leaves out the values flagged `S` unless asked for them, which the reader does not do, so the verdict
  `source` has no code of it to read.

**SMHI**

- `Y` is not checked, or marked suspect by at least one control, or aggregated (SMHI's definition:
  [SMHI `Y`](provider/smhi/observation/index.md#quality-flag)); not a verdict, so `source` does not read it.

</details>

## DWD's quality levels (QN)

A level names the quality control procedure the values went through, not a measure of error. `with_metadata` gives
the wording per dataset in `metadata.quality.legend`.

| `QN` | DWD's words |
| --- | --- |
| `1` | only formal control |
| `2` | controlled with individually defined criteria |
| `3` | automatic control and correction |
| `5` | historic, subjective procedures |
| `7` | second control done, before correction |
| `8` | quality control outside ROUTINE |
| `9` | not all parameters corrected |
| `10` | quality control finished, all corrections finished |

Which levels a product lists differs, and a level is never carried over from another product.

<details>
<summary>Where the wording is from, levels per product, and the columns in the metadata</summary>

DWD documents the levels of `QN` under "Quality Information" in the `DESCRIPTION_*.pdf` (English) of each product's
directory on its [climate data centre](https://opendata.dwd.de/climate_environment/CDC/observations_germany/). The
wording above is that of those English descriptions; `with_metadata` gives it per dataset in
`metadata.quality.legend`, with the description the dataset's levels are from.

The descriptions say that `QN` "shows the quality control procedure applied for a data report (of several
parameters) for a certain reporting time", so a level names the procedure the values went through, not a measure of
error, and that data up to and including 1980 can reach `5` at best and later data `10`.

- Hourly, daily and monthly station data (`hourly/*` but the urban datasets, `daily/climate_summary`,
  `daily/precipitation_more`, `daily/solar`, `daily/temperature_soil`, `daily/water_equivalent`,
  `monthly/climate_summary`, `monthly/precipitation_more`): all eight.
- 1 minute, 5 minutes and 10 minutes station data (`10_minutes/*` but the urban datasets): `1`, `2` and `3`.
  DWD adds that data of the level `1` may contain significant errors.
- Hourly urban data (`hourly/urban_*`): the description lists `1` and `2` only, but the data carry `3` as well (read
  2026-11-26: every row of the air temperature and sun files of station 13667 has `QN` 3, the wind files `2`). The
  legend tells `3` in the wording of the station network's descriptions and says that the urban description lists
  no such level; `{1, 2}` are the levels described, not the levels in use.
- DWD publishes no description of the levels of the 10 minutes urban datasets, the sub-daily datasets, the daily
  `weather_phenomena` and `weather_phenomena_more`, the monthly `climate_indices`, `precipitation_indices` and
  `weather_phenomena`, and the annual datasets. The legend says so for them and tells no level.

In an answer of datasets that list different levels the legend says which dataset lists which, and the sentence on
1980 stands only for the datasets that list `5` and `10`.

`metadata.quality.source_flags` names the `QN` columns of the answer, one entry for each, with the `codes` (the
levels) of that entry's own dataset: the `legend`'s codes are their union. `codes` is `null` for a dataset DWD
describes no levels of.

Where a dataset has more than one `QN` column (the daily, monthly and annual `climate_summary`: `QN_3` for the wind
gust and mean wind speed, `QN_4` for the rest of the daily one, `QN_4` and `QN_6` of the other two; the sub-daily
`wind_extreme`: `QN_8_3` and `QN_8_6`) a parameter belongs to the `QN` column before it in DWD's file, and an answer
of single parameters lists only the columns of those it reads. A request for the whole dataset lists them all.

The German descriptions word `7` differently: "geprüft, gepflegt, nicht korrigiert" (checked, maintained, not
corrected; daily `kl` and hourly air temperature), where the English ones say "second control done, before
correction". The German words of the others are the same as the English ones in meaning ("nur formale Prüfung",
"nach individuellen Kriterien geprüft", "automatische Prüfung und Korrektur", "historische, subjektive Verfahren",
"Qualitätsicherung ausserhalb ROUTINE", "nicht alle Parameter korrigiert", "Qualitätsprüfung und Korrektur
beendet"; translated here, DWD's English text is the reference). The list is held to a transcript of the
descriptions by `tests/model/test_dwd_qn_levels.py`.

</details>

## Which providers state what their flags mean

An answer's legend (`metadata.quality.legend`) says what the codes mean, as far as the source does.

| The legend | Providers |
| --- | --- |
| lists the codes, in the source's words | DWD, Hub'Eau, MET Norway Frost, CHMI, DMI, the Environment Agency, IMGW, Météo-France, RMI, the NWS (MADIS), SMHI, GeoSphere, NRCS SNOTEL |
| says whose codes they are, and lists no closed set | GHCN, ECCC, the Met Office |
| has no code of the source: `metadata.quality.source_flag_note` says so | `dwd/mosmix`, `dwd/dmo`, `dwd/poi`, `dwd/pollen`, `dwd/swsmos`, `dwd/uvi`, AEMET, FMI, HungaroMet, IMGW hydrology, IPMA, KNMI, LHMT, MeteoSwiss, Météo-France synop, WSV |

<details>
<summary>The documents behind the legends, and what was read</summary>

Where the source documents a closed set of codes the legend lists them, in the source's words: DWD (the levels
above, with the description they are from; the DUETT levels of `dwd/derived`; the phenology levels, from the annual
reporters' description), Hub'Eau (`code_qualification_obs`) and MET Norway Frost (`qualityCode`), each with its
document, and CHMI, DMI, the Environment Agency, IMGW, Météo-France, RMI, the NWS (MADIS) and SMHI. For GHCN, ECCC
and the Met Office the legend says whose codes they are (for MIDAS it names the document and says the five-digit flag
is no scale) and lists no closed set, since the meaning depends on the element or the source, or is the five digits
of a compound code.

The networks of the last row have no quality flag of the source in this library, so the first token of their
`quality_flags` is never one of its codes, and `metadata.quality.source_flag_note` says so, as a fact about the
library. Whether the source publishes a flag is checked separately.

- Read on 2026-11-26 and found without one: FMI's WFS `timevaluepair` (time and value only), IMGW's daily hydrology
  files (stage, discharge and temperature, with `9999`/`NULL` for no data), IPMA's observation JSON, LHMT's
  observation JSON, Météo-France's `synop` CSV, WSV's PEGELONLINE measurements and HungaroMet's data files (a
  `Q_<parameter>` column beside each value, empty in every file read); MeteoSwiss OGD has none.
- AEMET and KNMI need a key and were not read again, and the DWD forecast, report and warning-like products
  (`mosmix`, `dmo`, `poi`, `pollen`, `swsmos`, `uvi`) were not read again either; for them the note says only what
  the library carries.

A source that publishes a flag the library does not read yet would be named in `SOURCE_FLAG_NOTES` of
`wetterdienst.model.quality_legend`, and its note would say so; none is, since Geosphere's flag is read.
(`tests/model/test_dwd_qn_levels.py` holds the note to the networks whose legend has no flag of the source.)

</details>

## A flagged extreme

A record is the one place where a faulty reading does the most harm, so an answer that puts a flagged reading first
says so with the warning `extreme-flagged`.

- It is in the `metadata` block (REST and the MCP tools); the command line also logs it, and Python logs it.
- It names the station, the date, the value and the `quality_flags` of the reading, and why it counts.
- Told for the rows `sort` and `first` of [`values`](../usage/restapi/choose-the-rows.md) put first, and for the
  `min` and `max` of the groups of [`statistics`](../usage/restapi/statistics.md).

A reading counts where its `quality_flags` hold one of:

| Why | The token or code |
| --- | --- |
| `suspect` | `suspect:<check>` |
| `incomplete` | `completeness:Incomplete`, any network |
| `incomplete` | ECCC `I`, monthly data |
| `estimated` | Environment Agency `Estimated` |
| `estimated` | CHMI `3`, in the 10 minute, hourly and daily files |
| `estimated` | Hub'Eau `30` |

The warning does not judge: a flagged extreme may still be the true one, and an extreme that is not flagged may be
wrong.

<details>
<summary>Which rows count, where each flag comes from, and what is left out</summary>

The rows told are every row `first` keeps, ties included; with a `sort` alone the first row of each series; only
where `sort` orders by `value` or by a parameter's name.

- `suspect:<check>` is the core's own verdict, in the mode `soft` (the default of `source`, `stuck`, `step` and
  `relations`). `suspect:source` is every code a provider words as suspect, doubtful, poor or erroneous (the
  [plausibility page](plausibility/judging.md#the-sources-own-verdict-source) cites each), so those are not listed again
  here. A `rejected:<check>` is a null value and no extreme.
- `completeness:Incomplete` is the Environment Agency's own flag (the
  [Hydrology API](https://environment.data.gov.uk/hydrology/doc/reference): "completeness: Whether the value is based
  on complete data or not. Complete, Incomplete"); the month or year that had not ended, which the library marks for
  Frost and DMI.
- ECCC `I` is the archive's flag for a month with missing days (Notes 25 and 26 of ECCC's
  [Technical Documentation](https://climate.weather.gc.ca/doc/Technical_Documentation.pdf)), which the library
  derives from the collection's counts of valid days.
- Environment Agency `Estimated`: "quality: The quality of this reading: Good, Estimated, Suspect, Unchecked,
  Missing".
- CHMI `3`: `meta4.csv`: "3,Estimated/Odhadnutá hodnota".
- Hub'Eau `30`: `code_qualification_obs`: "(Neutre, Faible, Forte, Douteuse, Non qualifiée, Bonne, Estimée)", the
  seventh value.

The map is as conservative as that of the check `source`: a code is in it where the provider's documentation words it
so. Not in it:

- what a source words as a degree of uncertainty (Frost's "slightly uncertain", `2`, `4`, `5`),
- a treatment that corrects a value (Frost's `1` and `6`, "controlled and corrected, or value is missing and
  interpolated"; GeoSphere's "verändert"),
- a measurement code (GHCN's `MFLAG`),
- the Met Office's MIDAS estimates (whose document could not be read when this was written) and ECCC's `E`, which
  this repository does not quote from ECCC's documentation.

The list is `EXTREME_FLAGS` in `wetterdienst.model.extreme_flags`, and `tests/model/test_extreme_flags.py` holds it
to the legends. The warning is told independently of the completeness rules of `statistics`: a group with missing
values has no `mean` and no `sum`, but its `min` and `max` are reported, so `incomplete-groups` and `extreme-flagged`
are both told for it.

</details>

## Sentinels in `quality_flags`

A sentinel is the number or text a source writes in place of a value. The rules behind them, one per situation and
the same for every provider, are on [special values](special_values.md).

A text with `rejected:<check>` before it is a number a [plausibility check](plausibility.md) rejected (the mode
`hard`); the others are the codes of the source, the same in both modes.

| Provider | `raw:` text (value) |
| --- | --- |
| DWD observation | `-999` in every dataset (null) |
| DWD observation | a value outside the one table of ranges, every quantity of the network (a humidity above 100 %, 4021 °C), such as a wind speed below 0 or above 115 m/s like the `-0.80` of the hourly urban wind, and `pressure_air_site`, `pressure_air_site_mean` (daily `PM`) outside 300 to 1100 hPa or `pressure_air_sea_level` outside 850 to 1100 hPa (null) |
| DWD observation | `pressure_air_site` or `pressure_air_site_mean` further from the pressure of the standard atmosphere at the elevation of the station in the station list than the margins allow (143 hPa below at sea level, 75 hPa above), such as the `1093.3` of 00433 (48 m) or the `968.6` of the Zugspitze (null) |
| DWD observation | `-1` in the hourly cloud cover and in the four cloud types of `cloud_type`, where the sky was not visible (null) |
| DWD observation | `-99.9` in the five hourly `moisture` columns (null) |
| DWD observation | `-1` in the hourly `weather_phenomena` `weather`, "not reported" (null) |
| DWD observation | `990` in the wind direction of hourly and 10 minute `wind`, a variable direction (null) |
| DWD observation | `0` in a wind direction beside a speed of 0 (10 minute and hourly `wind`, 10 minute `wind_extreme` beside the gust, 10 minute `urban_wind`, subdaily `wind` beside a force of 0), a calm (null), and every `0` of hourly `wind_synoptic` (a calm or variable wind) and hourly `urban_wind` (null) |
| DWD derived | `-999` and `-9999` (null) |
| DWD mosmix | `-` for a value the run does not have (null) |
| DWD dmo | `-` for a value the run does not have (null) |
| DWD dmo | the number ICON wrote below 0 in `rr1`, `rr3`, `rad1h` and `rads3`, such as `-0.1` (0.0) |
| DWD poi | `---`, and any text that is no number (null) |
| DWD poi | `113` and `126` in `cloud_cover_total`, no amount (null) |
| DWD poi | `0` in the wind direction beside a speed of 0, a calm (null) |
| DWD swsmos | any text that is no number (null); none is in the run file read on 2026-10-12 |
| DWD road | a value outside the range of its quantity, in DWD's unit, such as a temperature below -90 °C or a dew point below -100 °C (null) |
| DWD road | the 198.15 K (-75 °C) of the stopped sensors (seen in station group KM) in the air and road surface temperature (null, `raw:198.15`: a code of the source) |
| DWD road | a `humidity_relative` below 1 %, such as `0.1` (null, by the range of every network) |
| DWD road | a `temperature_surface` more than 20 K above the `temperature_air` of the same minute with the sun more than 6 degrees below the horizon, such as `338.75` (null) |
| AEMET | `99` (variable) and `88` ("sin dato", no data) in the wind direction of the daily maximum gust (null) |
| AEMET | `Ip` in the precipitation of the daily, monthly and annual values, a trace (0.0) |
| AEMET | any other text that is no number in the daily, monthly and annual values (null) |
| DMI | `0` in the mean wind direction beside a mean wind speed of 0, calm (null) |
| DMI | a value outside the range of its parameter at the resolution, such as the 17,802 mm of a month of rain or the 1978 mm of a day (null) |
| FMI | `NaN` (null) |
| FMI | `-1.0` in `precipitation_amount` and `snow_depth`, none (0.0) |
| FMI | `0.0` in the wind direction beside a speed of 0, a calm (null) |
| FMI | any text that is no number (null) |
| ECCC | `0` in the daily `wind_gust_max`, a gust below the 31 km/h the stations report from, and in `wind_direction_gust_max` beside it (null) |
| ECCC | `0` in the hourly wind direction beside a speed of 0, a calm (null) |
| Geosphere | `0` in the wind direction `dd`, a calm, all of them beside a speed of 0 (null) |
| Geosphere | `-1` in the daily `precipitation_amount`, `snow_depth`, `snow_depth_manual` and `snow_depth_new`, none (0.0); the token is the text the response wrote, `raw:-1` or `raw:-1.0`, `raw:0` or `raw:0.0` (station 5904 writes `-1` in its 1991 rain and `-1.0` in 2024) |
| Geosphere | `-1` of rain or new snow outside the daily layer is outside the range (null, `rejected:range,raw:-1`) |
| Geosphere | a trace is written 0 and has no token |
| HungaroMet | `-999` in every column (null) |
| HungaroMet | `-1`, `-2` and `-3` in the `snow_depth` of `daily/rain`, no depth (null) |
| HungaroMet | `0` in a wind direction beside a speed of 0, a calm (null) |
| IMGW hydrology | `9999` in the stage, `99999.999` in the discharge, `99.9` and `9999` in the water temperature (null) |
| IPMA | `-99.0` (null) |
| IPMA | `0` in the wind direction, the code "no direction", whatever the speed, or a code the eight points do not have (null) |
| KNMI | `NaN`, the fill value (null) |
| KNMI | `-1` in `precipitation_amount` and `sunshine_duration`, a trace (0.0); the `-1` trace is read in the hourly and daily files only |
| KNMI | `0` and `990` in the hourly wind direction, calm and variable (null) |
| KNMI | `9` in the hourly `cloud_cover_total` and the daily, monthly and annual `cloud_cover_total_mean`, the sky is invisible (null) |
| KNMI | `0` in the monthly and annual `wind_direction_mean`, calm or variable (null) |
| Met Office observation | `NA`, and any text that is no number (null); a day with an `NA` beside readings has the value of the readings |
| Met Office observation | `0` in the hourly wind directions beside a speed of 0, a calm (null) |
| Met Office observation | `9` in the hourly `cloud_cover_total`, the sky is obscured (null) |
| MET Norway Frost | `-1` in `snow_depth`, no snow (0.0) |
| MET Norway Frost | `-1` in the 6-hourly `precipitation_amount`, no precipitation (0.0 from 1982 on, null before it: the year is ours), and in the hourly one (the same, our reading: Frost's table lists the sum over an undefined period) |
| MET Norway Frost | `-1` in the daily `precipitation_amount`, no precipitation (0.0 in every year, as Frost states; null for SN81930 up to 1993, a weekly reader whose `-1` is a day nobody read, GH-3820) |
| MET Norway Frost | `-3` and `9` in `cloud_cover_total`, not estimated (null) |
| MET Norway Frost | `-3` in `snow_depth`, not possible to measure (null) |
| MET Norway Frost | `-3` in `wind_direction_mean_last_10min`, no unique direction when winds are weak (null); the code as Frost documents it |
| MET Norway Frost | `0` in `wind_direction_mean_last_10min` beside a speed of 0 of the same height, a calm (null) |
| Météo-France observation | an hourly `PSTAT` that the standard atmosphere does not allow at the elevation of the station (null) |
| Météo-France observation | a temperature below 0 C at a station of Guadeloupe, Martinique, Guyane, Mayotte, Wallis-et-Futuna, French Polynesia or the Îles Éparses, such as the `-20.0` of a Martinique hour, and the hourly `U` of an hour whose `TD` is such a dew point, the same hygrometer (null) |
| Météo-France observation | `9` in the hourly cloud cover, the sky is invisible (null) |
| Météo-France observation | `999` in the wind directions `DD` (hourly) and `DXI` (daily) and `400` in `DXI`, no direction (null) |
| Météo-France observation | `0` in the wind directions `DD` and `DXI` beside an `FF` or `FXI` of 0, a calm (null) |
| Météo-France observation | any text that is no number (null) |
| Météo-France synop | a temperature or dew point below 0 C at a station of Guadeloupe, Martinique, Guyane, Mayotte, Wallis-et-Futuna, French Polynesia or the Îles Éparses, and the `u` of a row whose `td` is such a dew point, the same hygrometer (null) |
| Météo-France synop | a pressure, temperature, dew point or amount of rain beyond the records, such as the `369.15` K of a temperature or the `11170` Pa of a station pressure (null) |
| Météo-France synop | a `pres` that the standard atmosphere does not allow at the elevation of the station in the station list, from 870/1013.25 of it to 7,500 Pa above it (null) |
| Météo-France synop | `-0.1` in the precipitation, a trace (0.0) |
| Météo-France synop | `101` in the cloud cover, the sky is obscured (null) |
| Météo-France synop | `0` in the wind direction beside an `ff` of 0, a calm, and `400` (null) |
| Météo-France synop | any text that is no number (null) |
| SMHI | `0` in the wind directions beside a speed of 0, a calm wind (null) |
| SMHI | `113` in the hourly cloud cover, the sky is obscured (null) |
| RMI | a value outside the range of its parameter at the resolution, such as the 4021 degrees of a daily maximum or the 569.7 m/s of an hourly gust (null; the 81.5 m/s of a daily gust is inside the range and stays) |
| MeteoSwiss | `0` in the wind directions beside a speed of 0, a calm (null) |
| NWS | `0` in the wind direction, a calm, all of them beside a speed of 0 (null) |
| NOAA GHCN hourly | `999` in `wind_direction`; `0` in `wind_direction` beside a speed of 0, a calm; `-9999` in `precipitation`; `-None` in any column (null) |

<details>
<summary>Traces, providers without a <code>raw:</code> token, and what rejects a number</summary>

A number is rejected for a value outside a range, a station pressure the elevation does not allow, a stuck sensor, a
reading another one contradicts, or a model value below its floor.

A trace of precipitation or snow, an amount below what the gauge reads, is 0.0 in every provider whose source
documents a trace code. Where the source writes it as a code in the value (KNMI `-1`, Météo-France synop `-0.1`,
AEMET `Ip`) the code is the `raw:` token; where the source writes 0 and flags it, the flag stays the source's own
(ECCC `T`, GHCN `measurement:T`, CHMI `element:T`).

Geosphere writes the trace as a plain 0 in the daily `precipitation_amount` ("0=weniger als 1/10 mm" in the
description of `rr` in the dataset's metadata, read on 2026-10-19) and sets no flag, so it cannot be told from a
day without precipitation; its `-1` is "kein Niederschlag", none, and not a trace. Met Office was not checked, as
the MIDAS Open archive needs a CEDA login. For the other providers the readers and field lists have no trace code;
that is what the code says, and not every source's documentation was read for one.

The other providers write their missing values as an empty field, a JSON null or a status that the plain code
already carries (IMGW meteorology: `8`), and have no `raw:` token. DWD road decodes BUFR, which has no text of a
missing value.

CHMI, MeteoSwiss, DWD phenology, IPMA, LHMT and the real-time values of AEMET read a text that is
no number, or a `NaN`, as null without a token, which the core counts in a debug line; none was found in their
files, and DWD observation does the same for a letter outside `P` and `I` in a measurement method.

</details>
