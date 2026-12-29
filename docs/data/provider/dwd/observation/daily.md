# daily

```{provider-resolution} dwd/observation/daily
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/)

## Which day a value covers

A value is dated with its day. The hours of that day depend on the parameter. These are DWD's hours since April 2001; earlier years used others.

- `precipitation_amount`: about 06 UTC of the date to 06 UTC of the next day.
- `temperature_air_max_2m`, `temperature_air_min_2m`: 00 to 24 UTC of the date. Before April 2001 the day could begin on the evening before.
- `snow_depth`: one reading, at about 06 UTC of the date.
- `solar`: the sum of the hourly values of the date. Comparing them shows a day from about 23 UTC of the day before
  to about 23 UTC; the minute differs by station and year.
- `water_equivalent`: the morning reading of the date.
- `weather_phenomena`, `weather_phenomena_more`: the calendar day in UTC. Before April 2001 it was in German
  time at some stations and in some years.
- `temperature_soil`: a mean of the day's readings. DWD states no start or end of the day.

For the other values, see the file `Metadaten_Parameter` in the station's ZIP file at DWD.

More in [Time zones and reference times](../../../time_reference/dwd.md).

## datasets

### climate_summary

#### parameters

```{provider-dataset} dwd/observation/daily/climate_summary
wind_gust_max: >=0
wind_speed_mean: >=0
precipitation_amount: >=0
precipitation_form: ∈ {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
sunshine_duration: >=0
snow_depth: >=0
cloud_cover_total_mean: >=0,<=8
pressure_vapor_mean: >=0
pressure_air_site_mean: >=0
humidity_relative_mean: >=0,<=100
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/DESCRIPTION_obsgermany-climate-daily-kl_en.pdf)

<details>
<summary>Codes of climate_summary</summary>

Codes (precipitation_form):

DWD's sheet of 2021 defined 0, 1, 4, 6, 7, 8 and 9; the current sheet only calls `RSKF` a "numerical code". The
historical files also hold 2, 3 and 5 (all stations, 2026-10-14), which no sheet defines, and no 9; -999 is the
missing value and comes back as null.

| code | meaning                                                                                                              |
|------|----------------------------------------------------------------------------------------------------------------------|
| 0    | no precipitation (conventional or automatic measurement), relates to WMO code 10                                     |
| 1    | only rain (before 1979)                                                                                              |
| 2    | not defined by DWD; 747 rows of the historical files (station 00298, 2007-07-13)                                     |
| 3    | not defined by DWD; 1,730 rows of the historical files (station 00164, 1987-10-25)                                   |
| 4    | unknown form of recorded precipitation                                                                               |
| 5    | not defined by DWD; 4,672 rows of the historical files (station 01048, 1967-03-02, QN 5)                             |
| 6    | only rain; only liquid precipitation at automatic stations, relates to WMO code 11                                   |
| 7    | only snow; only solid precipitation at automatic stations, relates to WMO code 12                                    |
| 8    | rain and snow (and/or "Schneeregen"); liquid and solid precipitation at automatic stations, relates to WMO code 13   |
| 9    | error or missing value or no automatic determination of precipitation form, relates to WMO code 15; not in the files |

</details>

### precipitation_more

#### parameters

```{provider-dataset} dwd/observation/daily/precipitation_more
precipitation_amount: >=0
precipitation_form: ∈ {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
snow_depth: >=0
snow_depth_new: >=0
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_precip/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_precip/DESCRIPTION_obsgermany-climate-daily-more_precip_en.pdf)

<details>
<summary>Codes of precipitation_more</summary>

Codes (precipitation_form):

DWD's sheet of 2021 defined 0, 1, 4, 6, 7, 8 and 9; the current sheet only calls `RSF` a "numerical code". The
historical files also hold 2, 3 and 5 (all stations, 2026-10-14), which no sheet defines, and no 9; -999 is the
missing value and comes back as null.

| code | meaning                                                                                      |
|------|----------------------------------------------------------------------------------------------|
| 0    | no precipitation (conventional or automatic measurement)                                     |
| 1    | only rain (before 1979)                                                                      |
| 2    | not defined by DWD; 6 rows of the historical files (station 00298, 2007-07-13)               |
| 3    | not defined by DWD; 819 rows of the historical files (station 00164, 1987-10-25)             |
| 4    | unknown form of recorded precipitation                                                       |
| 5    | not defined by DWD; 4,064 rows of the historical files (station 01048, 1979-02-13)           |
| 6    | only rain; only liquid precipitation at automatic stations                                   |
| 7    | only snow; only solid precipitation at automatic stations                                    |
| 8    | rain and snow (and/or "Schneeregen")                                                         |
| 9    | error or missing value or no automatic determination of precipitation form; not in the files |

</details>

### solar

#### parameters

```{provider-dataset} dwd/observation/daily/solar
radiation_sky_long_wave: >=0
radiation_sky_short_wave_diffuse: >=0
radiation_global: >=0
sunshine_duration: >=0
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/solar/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/solar/DESCRIPTION_obsgermany-climate-daily-solar_en.pdf)

### temperature_soil

#### parameters

```{provider-dataset} dwd/observation/daily/temperature_soil
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/soil_temperature/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/soil_temperature/DESCRIPTION_obsgermany-climate-daily-soil_temperature_en.pdf)

### water_equivalent

#### parameters

```{provider-dataset} dwd/observation/daily/water_equivalent
snow_depth_sampled: >=0
snow_depth: >=0
water_equivalent_snow_depth: >=0
water_equivalent_snow_depth_sampled: >=0
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/water_equiv/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/water_equiv/DESCRIPTION_f62e277b-00f5-4be8-95a4-0c598d869e5a_en.pdf)

### weather_phenomena

#### parameters

```{provider-dataset} dwd/observation/daily/weather_phenomena
count_weather_type_fog: >=0
count_weather_type_thunder: >=0
count_weather_type_storm_strong_wind: >=0
count_weather_type_storm_stormier_wind: >=0
count_weather_type_dew: >=0
count_weather_type_glaze: >=0
count_weather_type_hoar_frost: >=0
count_weather_type_graupel: >=0
count_weather_type_hail: >=0
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/weather_phenomena/) · [description](https://opendata.dwd.de/climate_environment/CDC/help/Abkuerzung_neu_Spaltenname_CDC_20171128.xlsx)

### weather_phenomena_more

#### parameters

```{provider-dataset} dwd/observation/daily/weather_phenomena_more
count_weather_type_graupel: >=0
count_weather_type_hail: >=0
count_weather_type_fog: >=0
count_weather_type_thunder: >=0
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_weather_phenomena/) · [description](https://opendata.dwd.de/climate_environment/CDC/help/Abkuerzung_neu_Spaltenname_CDC_20171128.xlsx)
