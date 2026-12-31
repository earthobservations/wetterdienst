# Hourly data

```{provider-resolution} dwd/observation/hourly
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/)

## Datasets

### cloud_type

```{provider-dataset} dwd/observation/hourly/cloud_type
cloud_cover_total: From 0 to 8.
cloud_type_layer1: A code, see below.
cloud_cover_layer1: From 0 to 8.
cloud_type_layer2: A code, see below.
cloud_cover_layer2: From 0 to 8.
cloud_type_layer3: A code, see below.
cloud_cover_layer3: From 0 to 8.
cloud_type_layer4: A code, see below.
cloud_cover_layer4: From 0 to 8.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/cloud_type/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/cloud_type/DESCRIPTION_obsgermany_climate_hourly_cloud_type_en.pdf)

<details>
<summary>Codes of cloud_type</summary>

Codes (cloud_type_layer):

| code | cloud type    |
|------|---------------|
| 0    | cirrus        |
| 1    | cirrocumulus  |
| 2    | cirrostratus  |
| 3    | altocumulus   |
| 4    | altostratus   |
| 5    | nimbostratus  |
| 6    | stratocumulus |
| 7    | stratus       |
| 8    | cumulus       |
| 9    | cumulonimbus  |

</details>

### cloudiness

```{provider-dataset} dwd/observation/hourly/cloudiness
cloud_cover_total_measurement_method: A code, see below.
cloud_cover_total: From 0 to 8.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/cloudiness/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/cloudiness/DESCRIPTION_obsgermany_climate_hourly_cloudiness_en.pdf)

Codes (cloud_cover_total_measurement_method):

| value | source letter | meaning      |
|-------|---------------|--------------|
| 1     | P             | human person |
| 2     | I             | instrument   |

### dew_point

```{provider-dataset} dwd/observation/hourly/dew_point
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/dew_point/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/dew_point/DESCRIPTION_obsgermany_climate_hourly_dew_point_en.pdf)

### moisture

```{provider-dataset} dwd/observation/hourly/moisture
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/moisture/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/moisture/DESCRIPTION_obsgermany_climate_hourly_moisture_en.pdf)

### precipitation

```{provider-dataset} dwd/observation/hourly/precipitation
precipitation_index: A code, see below.
precipitation_form: A code, see below.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/precipitation/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/precipitation/DESCRIPTION_obsgermany_climate_hourly_precipitation_en.pdf)

<details>
<summary>Codes of precipitation</summary>

Codes (precipitation_index):

| code | meaning          |
|------|------------------|
| 0    | no precipitation |
| 1    | precipitation    |

Codes (precipitation_form):

| code | meaning                                                                                                                                                                                         |
|------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 0    | no precipitation, for automatic stations this corresponds to WMO code 10                                                                                                                        |
| 1    | rain only (in historical data before 01.01.1979); the files also hold it after that (station 01048, 4 rows in 2001), where an earlier version of this page read "precipitation height only due to deposition (dew or frost)" |
| 2    | not defined by the current sheet; an earlier version of this page read "precipitation height only due to liquid deposition". In the files of station 01048 (2001 to 2021) it stands at 0.0 to 0.2 mm, mostly at night |
| 3    | not defined by the current sheet; an earlier version of this page read "precipitation height only due to solid precipitation". In the files of station 01048 (2002 to 2010) it stands at 0.0 to 0.2 mm, from October to February |
| 4    | form of precipitation unknown although precipitation was reported; falling and deposited precipitation cannot be told apart by automatic measurement (the English sheet: "form of precipitation unascertainable and depositional precipitation, automatic ascertainment") |
| 6    | liquid precipitation, automatic ascertainment, corresponds to WMO code 11                                                                                                                       |
| 7    | solid precipitation, automatic ascertainment, corresponds to WMO code 12                                                                                                                        |
| 8    | liquid and solid precipitation, automatic ascertainment, corresponds to WMO code 13                                                                                                             |
| 9    | missing value, form of precipitation unascertainable, automatic ascertainment, corresponds to WMO code 15; returned as null, the 9 stays as `raw:9` in `quality_flags` (GH-2703)                  |

</details>

### pressure

```{provider-dataset} dwd/observation/hourly/pressure
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/pressure/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/pressure/DESCRIPTION_obsgermany_climate_hourly_pressure_en.pdf)

### solar

```{provider-dataset} dwd/observation/hourly/solar
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/solar/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/solar/DESCRIPTION_obsgermany_climate_hourly_solar_en.pdf)

### sun

```{provider-dataset} dwd/observation/hourly/sun
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/sun/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/sun/DESCRIPTION_obsgermany_climate_hourly_sun_en.pdf)

### temperature_air

```{provider-dataset} dwd/observation/hourly/temperature_air
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/air_temperature/DESCRIPTION_obsgermany_climate_hourly_air_temperature_en.pdf)

#### time reference

DWD labels the analog hourly air temperatures of 160 stations (to 2005) as MEZ (UTC+1), but most of their stamps are
UTC. Only the months shown to be MEZ are shifted; the East German `MEZ (MD)` periods are shifted by their label. Shifted
rows carry a flag in `quality_flags`; to read the series as DWD wrote it, read the flagged rows one hour later.

| flag | rows |
|---|---|
| `zone:mez` | stamps taken as MEZ and shifted by -1 h |
| `zone:mez-1973-75` | shifted by -1 h as part of a batch of 1973-01 to 1975-12; about 0.4 h may remain at 8 of its 13 stations |
| `zone:mez-local-mean-time` | shifted by -1 h, but the stamp was mean local time and stays 0.2 to 0.5 h early |

<details>
<summary>Which stamps are shifted, and why a second source</summary>

The stamps of the analog periods that DWD's `Metadaten_Parameter` calls plain `Stundenwerte in MEZ` (160 stations, to
2005) are UTC at most stations and in most months, and MEZ (UTC+1) in some. The label does not tell which, so the values
are shifted only where two methods that do not depend on each other agree
([#3776](https://github.com/earthobservations/wetterdienst/issues/3776)).

**Why a second source.** NOAA ISD holds the SYNOP reports of about 60 West German stations from 1955, three-hourly
(00, 03, ..., 21 UTC) before 1973 and hourly at some stations from 1973; the East German stations are in it too: the
10xxxx files (WMO block 10) hold FM-12 SYNOP at 00, 06, 12 and 18 UTC from 1952 (the 09xxxx files only from 1973 or
1976).

The check of the hourly values against ISD that settled Diepholz, Nürnberg and the others (a month is at lag 0 or lag -1
where at least 85 % of its hours equal ISD's) cannot decide an analog year, as the chart values are not the SYNOP
readings: they are equal in about 20 % of the hours even at the right lag.

</details>

<details>
<summary>The two methods and the rule</summary>

**The two methods**, each a verdict per station-month through a two-state UTC/MEZ forward-backward model:

- the ISD fractional-offset fit: the hourly values interpolated to the time of each ISD report and shifted by an offset
  delta (hours, a 0.1 h grid), the mean absolute difference least. UTC stations sit at delta -0.3 +- 0.2 h, MEZ ones at
  -0.8 to -1.3 h;
- the diurnal-phase test: the hour of the maximum of the first harmonic of the month's mean diurnal cycle against the
  same station's ISD-verified UTC months (or, with none, a pooled absolute profile). A clock shift of 1 h moves it by
  +0.9 to +1.3 h, the analog instrument by 0 to +0.4 h.

**The rule.** The scan of 2026-11-08 read all 160 stations (47,073 station-months, 1941 to 2005).

- Both methods say MEZ in 996 months at 30 stations, 854 of them under each of the six one-at-a-time variants of the
  constants of the model (the base, and one of the MEZ shift 0.8 or 1.2 h instead of 1.0, the probability of a switch
  0.01 or 0.08 instead of 0.03, the posterior threshold 0.8 or 0.97 instead of 0.9 changed at a time; a full grid of all
  27 combinations keeps 748).
- Those 854 are shifted by -1 h and flagged `zone:mez` (or `zone:mez-1973-75` for the batch of 1973-01 to 1975-12): 46 of
  them were shifted already (Nürnberg 1986-02 to 1988-10 and Diepholz 1995-04 to 1996-05), so the new blocks are 808
  station-months at 26 stations.
- `mez_blocks.csv` lists the new blocks (station, first and last month, confidence, ISD delta and phase step; the largest
  are Regensburg 1979-12 to 1985-10, Nürnberg 1968-08 to 1971-11 and Bremen 1973-01 to 1975-12).
- A block is whole UTC days, from the stamp 01 of its first day to the stamp 00 after its last month.
- The first moved row lands on the stamp 00 before the block, which the file has: the row that was moved is kept and
  the other dropped, so a stamp never holds two rows. The hour after the block has no row, as the file has none.
- The humidity is shifted with the temperature: the scan tested the temperature only, and both come from one logger.

</details>

<details>
<summary>The batch of 1973-01 to 1975-12</summary>

The scan, its two methods (the ISD fit and the phase test) and the 996 months that both call MEZ are described in the fold
"The two methods and the rule".

**The batch of 1973-01 to 1975-12.** At 13 stations (Berlin-Alexanderplatz, Bremen, Feldberg/Schwarzwald, Freiburg,
Garmisch-Partenkirchen, Hannover, Kiel-Kronshagen, Lüchow, Norderney, Nürnberg, Osnabrück, Bad Salzuflen and Bocholt)
at least 12 of the 36 months are MEZ by both methods in the base run of the scan (before the cut to the robust core,
which leaves Norderney 9 months and Berlin-Alexanderplatz 12 in three pieces, and six stations all 36). The edges of the
batch fall on calendar boundaries, which looks like a processing batch.

At 8 of the 13 both measures exceed 1 h (ISD delta -1.4 to -1.6 h, phase step +1.2 to +1.5 h); Bad Salzuflen, Osnabrück
and Feldberg sit at about -1.0 h. The clock offset of MEZ is exactly 1 h, so the values are shifted by 1 h like the
others and about 0.4 h remains at those 8: the analog recorder's own lag, which stays in the values as in every other
analog year. The rows are flagged `zone:mez-1973-75` instead of `zone:mez`, so that a caller can leave them out.

</details>

<details>
<summary>What stays as served</summary>

The scan, its two methods (the ISD fit and the phase test) and the 996 months that both call MEZ are described in the fold
"The two methods and the rule".

**What stays as served.** These months are returned as written, UTC:

- the months that one method alone calls MEZ (3,135 months: ISD alone 428, the phase test alone 297 where ISD says UTC
  and 2,145 at 58 stations with no ISD value);
- those that both call MEZ under some variant only (142 of the 996);
- the undecided ones (3,193 months).

ISD alone says MEZ from 1979-09 to 1980-10 at eight stations at once (Bremen, Nürnberg, Hamburg, Ingolstadt, Landsberg,
Frankfurt Stadt, Ulm, Kaufbeuren) where the phase test says UTC or is undecided, probably an ISD artefact.

Winter boundaries (November to February) are uncertain by 1 to 3 months; a month between two blocks that is not in the
table of `mez_blocks.csv` stays as written, so a series can change its clock at such a month. The phase test finds none
of the blocks of one to four months of Frankfurt, Trier and Bremen.

The East German `MEZ (MD)` periods are not in the scan: they are shifted by the label, and that shift is checked against
ISD (see the fold on the East German periods). A caller who wants the series as DWD wrote it reads the rows flagged
`zone:mez`, `zone:mez-1973-75` or `zone:mez-local-mean-time` one hour later.

</details>

<details>
<summary>The East German <code>MEZ (MD)</code> periods before 1962 and mean local time</summary>

**The East German `MEZ (MD)` periods before 1962 and mean local time**
([#3910](https://github.com/earthobservations/wetterdienst/issues/3910)). The question was whether the shift by -1 h of
these periods is right before about 1970. The offset of the raw stamps to the ISD reports, fitted by the ISD
fractional-offset method at 41 stations before 1976 (344 station-years) and at 47 in 1976 to 1991 (557 station-years),
is -1.0 h in every year from 1962 to 1991 at every station with an ISD twin (Potsdam: from 1975-06), and no station-year
is UTC: from 1962 (Potsdam from 1975-06) the shift is right to the whole hour.

The diurnal phase against the station's own MEZ years of 1976 to 1990 (it steps by 0.3 to 0.6 h at 15 stations in 1962,
by 1.0 h at none), the correlation of the first differences with the West German stations that ISD confirms as UTC and
the term files of DWD (from 1967-01 the hourly stamp S+1 equals the term S; at Potsdam from 1975-06) agree.

One exception: in 1952 to 1961 at 16 stations in the west and centre (10.1 to 13.0 degrees east: Brocken,
Kaltennordheim, Sonneberg, Gardelegen, Schwerin, Weimar, Plauen, Rostock-Warnemünde, Halle-Kröllwitz, Wernigerode,
Leipzig-Holzhausen, Magdeburg, Leinefelde, Wittenberg, Chemnitz and Fichtelberg) and at Potsdam from 1973-01 to 1975-05
the offset is -0.5 to -0.8 h, ordered by longitude. The stamps are therefore the mean local time of the station (UTC plus
the longitude over 15, 0.6 to 0.9 h; a slope of -0.096 h per degree against -0.067, no pattern of the equation of time,
so mean and not true solar time), not MEZ.

The regime begins at six stations in 1952-01 or 1952-02 and at the others between 1952-11 and 1957-05, and ends at all of
them but Potsdam on 1962-01-01 (the monthly offset jumps at Brocken, Kaltennordheim and Magdeburg, the phase at 15 more);
ISD ends at most of them in 1960 or 1961, so the table of `local_mean_time_blocks.csv` stops there and the months up to
1961-12 that it does not hold are not flagged.

The shift by -1 h leaves these stamps 0.2 to 0.5 h early (the median is 0.3 h), which an hourly grid cannot correct, and
no shift would be better (0.6 to 0.9 h wrong). Values and timestamps are therefore not changed. The 1,316 station-months
(25 blocks, `local_mean_time_blocks.csv`: station, first and last month, the ISD offset, the phase against the MEZ years
and how early the stamp stays) are flagged `zone:mez-local-mean-time` instead of `zone:mez`.

The months before 1951 at Potsdam, Rostock-Warnemünde and Wahnsdorf were not checked against ISD, and winter boundaries
are uncertain by 1 to 3 months. One block of the research is left out: Gardelegen 1952-01 to 1952-05 (5 months). Its own
evidence is MEZ (the ISD offset is -1.00 h, the stamp is not early, the phase equals that of the MEZ months next to it);
the label "local time" came from the switch penalty of the research's three-state model, and the months are `zone:mez`.
A caller who needs the hour exactly leaves the flagged rows out.

</details>

### temperature_soil

```{provider-dataset} dwd/observation/hourly/temperature_soil
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/soil_temperature/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/soil_temperature/DESCRIPTION_obsgermany_climate_hourly_soil_temperature_en.pdf)

### urban_precipitation

```{provider-dataset} dwd/observation/hourly/urban_precipitation
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/precipitation/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/precipitation/recent/DESCRIPTION_obsgermany_climate_urban_hourly_precipitation_recent_en.pdf)

### urban_pressure

```{provider-dataset} dwd/observation/hourly/urban_pressure
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/pressure/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/pressure/recent/DESCRIPTION_obsgermany_climate_urban_hourly_pressure_recent_en.pdf)

### urban_temperature_air

```{provider-dataset} dwd/observation/hourly/urban_temperature_air
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/air_temperature/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/air_temperature/recent/DESCRIPTION_obsgermany_climate_urban_hourly_tu_recent_en.pdf)

### urban_temperature_soil

```{provider-dataset} dwd/observation/hourly/urban_temperature_soil
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/soil_temperature/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/soil_temperature/recent/DESCRIPTION_obsgermany_climate_urban_hourly_soil_temperature_recent_en.pdf)

### urban_sun

```{provider-dataset} dwd/observation/hourly/urban_sun
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/sun/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/sun/recent/DESCRIPTION_obsgermany_climate_urban_hourly_sun_recent_en.pdf)

### urban_wind

```{provider-dataset} dwd/observation/hourly/urban_wind
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/wind/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate_urban/hourly/wind/recent/DESCRIPTION_obsgermany_climate_urban_hourly_wind_recent_en.pdf)

### visibility

```{provider-dataset} dwd/observation/hourly/visibility
visibility_measurement_method: A code, see below.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/visibility/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/visibility/DESCRIPTION_obsgermany_climate_hourly_visibility_en.pdf)

Codes (visibility_measurement_method):

| value | source letter | meaning         |
|-------|---------------|-----------------|
| 1     | P             | by human person |
| 2     | I             | by instrument   |

### weather_phenomena

```{provider-dataset} dwd/observation/hourly/weather_phenomena
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/weather_phenomena/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/weather_phenomena/DESCRIPTION_obsgermany_climate_hourly_weather_phenomena_en.pdf)

weather codes and descriptions: [here](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/weather_phenomena/recent/Wetter_Beschreibung.txt)

### wind

```{provider-dataset} dwd/observation/hourly/wind
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind/DESCRIPTION_obsgermany_climate_hourly_wind_en.pdf)

### wind_extreme

```{provider-dataset} dwd/observation/hourly/wind_extreme
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/extreme_wind/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/extreme_wind/DESCRIPTION_obsgermany_climate_hourly_extreme_wind_en.pdf)

### wind_synoptic

```{provider-dataset} dwd/observation/hourly/wind_synoptic
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind_synop/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/wind_synop/DESCRIPTION_obsgermany_climate_hourly_wind_synop_en.pdf)
