# daily

## metadata

| property      | value                                                                               |
|---------------|-------------------------------------------------------------------------------------|
| name          | daily                                                                               |
| original name | daily                                                                               |
| url           | [here](https://www.ncei.noaa.gov/pub/data/ghcn/daily/)                              |

## Which day a value covers

A value is dated with the station's own observing day. NOAA states no time zone for it, except for some mean temperatures (source `S`), which end at 24 UTC. Many stations read once a day, for example at 07:00, so the value can cover parts of two days.

More in [Time zones and reference times](../../../time_reference.md#noaa).

## datasets

### data

#### metadata

| property      | value                                                                                                                                                                                                   |
|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| name          | data                                                                                                                                                                                                    |
| original name | data                                                                                                                                                                                                    |
| description   | Historical daily weather data from the Global Historical Climatology Network (GHCN) ([details](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt)) |
| access        | [here](https://www.ncei.noaa.gov/pub/data/ghcn/daily/)                                                                                                                     |

#### parameters

| name                                                       | original name | description                                                                                                                     | unit | constraints |
|------------------------------------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------|------|-------------|
| {term}`precipitation_amount` | prcp | Precipitation (mm; the file has tenths of mm) | mm | >=0 |
| {term}`snow_depth_new` | snow | Snowfall (mm) | mm | >=0 |
| {term}`snow_depth` | snwd | Snow depth (mm) | mm | >=0 |
| {term}`temperature_air_max_2m` | tmax | Maximum temperature (°C; the file has tenths of degrees) | °C | - |
| {term}`temperature_air_min_2m` | tmin | Minimum temperature (°C; the file has tenths of degrees) | °C | - |
| {term}`temperature_air_mean_2m` | tavg | Average daily temperature (°C; the file has tenths of degrees). From source 'S' an average of hourly readings for the period ending at 2400 UTC rather than local midnight; from other sources computed in a variety of ways, including traditional fixed hours of the day, whereas TAXN (not served here) is solely the average of TMAX and TMIN. | °C | - |
| {term}`cloud_cover_total_mean_midnight_to_midnight` | acmc | Average cloudiness midnight to midnight from 30-second ceilometer data (percent) | % | >=0,<=100 |
| {term}`cloud_cover_total_mean_midnight_to_midnight_manual` | acmh | Average cloudiness midnight to midnight from manual observations (percent) | % | >=0,<=100 |
| {term}`cloud_cover_total_mean_sunrise_to_sunset` | acsc | Average cloudiness sunrise to sunset from 30-second ceilometer data (percent) | % | >=0,<=100 |
| {term}`cloud_cover_total_mean_sunrise_to_sunset_manual` | acsh | Average cloudiness sunrise to sunset from manual observations (percent) | % | >=0,<=100 |
| {term}`wind_speed_mean` | awnd | Average daily wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`temperature_dew_point_mean_2m` | adpt | Average dew point temperature for the day (°C; the file has tenths of degrees) | °C | - |
| {term}`pressure_air_sea_level_mean` | aslp | Average sea level pressure for the day (hPa; the file has tenths of hPa) | hPa | >=0 |
| {term}`pressure_air_site_mean` | astp | Average station level pressure for the day (hPa; the file has tenths of hPa) | hPa | >=0 |
| {term}`temperature_wet_mean_2m` | awbt | Average wet bulb temperature for the day (°C; the file has tenths of degrees) | °C | - |
| {term}`wind_direction_mean` | awdr | Average daily wind direction (degrees). A 0 beside an average wind speed of 0 (a calm day) is null. | ° | >=0,<=360 |
| {term}`count_days_multiday_evaporation` | daev | Number of days included in the multiday evaporation total (MDEV) | - | >=0 |
| {term}`count_days_multiday_precipitation` | dapr | Number of days included in the multiday precipitation total (MDPR) | - | >=0 |
| {term}`count_days_multiday_snow_depth_new` | dasf | Number of days included in the multiday snowfall total (MDSF) | - | >=0 |
| {term}`count_days_multiday_temperature_air_min_2m` | datn | Number of days included in the multiday minimum temperature (MDTN) | - | >=0 |
| {term}`count_days_multiday_temperature_air_max_2m` | datx | Number of days included in the multiday maximum temperature (MDTX) | - | >=0 |
| {term}`count_days_multiday_wind_movement` | dawm | Number of days included in the multiday wind movement (MDWM) | - | >=0 |
| {term}`count_days_multiday_precipitation_amount_gt_0mm` | dwpr | Number of days with non-zero precipitation included in multiday precipitation total (MDPR) | - | >=0 |
| {term}`evaporation_amount` | evap | Evaporation of water from evaporation pan (mm; the file has tenths of mm) | mm | >=0 |
| {term}`frozen_ground_layer_base` | frgb | Base of frozen ground layer (cm) | cm | >=0 |
| {term}`frozen_ground_layer_top` | frgt | Top of frozen ground layer (cm) | cm | >=0 |
| {term}`frozen_ground_layer_thickness` | frth | Thickness of frozen ground layer (cm) | cm | >=0 |
| {term}`distance_river_gauge_height` | gaht | Difference between river and gauge height (cm) | cm | >=0 |
| {term}`evaporation_amount_multiday` | mdev | Multiday evaporation total (mm; the file has tenths of mm; use with DAEV) | mm | >=0 |
| {term}`precipitation_amount_multiday` | mdpr | Multiday precipitation total (mm; the file has tenths of mm; use with DAPR and DWPR, if available) | mm | >=0 |
| {term}`snow_depth_new_multiday` | mdsf | Multiday snowfall total (mm, like SNOW; the readme names no unit) | mm | >=0 |
| {term}`temperature_air_min_2m_multiday` | mdtn | Multiday minimum temperature (°C; the file has tenths of degrees; use with DATN) | °C | - |
| {term}`temperature_air_max_2m_multiday` | mdtx | Multiday maximum temperature (°C; the file has tenths of degrees; use with DATX) | °C | - |
| {term}`wind_movement_multiday` | mdwm | Multiday wind movement (km) | km | >=0 |
| {term}`temperature_water_evaporation_pan_min` | mnpn | Daily minimum temperature of water in an evaporation pan (°C; the file has tenths of degrees) | °C | - |
| {term}`temperature_water_evaporation_pan_max` | mxpn | Daily maximum temperature of water in an evaporation pan (°C; the file has tenths of degrees) | °C | - |
| {term}`sunshine_duration_relative` | psun | Daily percent of possible sunshine (percent) | % | >=0,<=100 |
| {term}`humidity_relative_mean` | rhav | Average relative humidity for the day (percent) | % | >=0,<=100 |
| {term}`humidity_relative_min` | rhmn | Minimum relative humidity for the day (percent) | % | >=0,<=100 |
| {term}`humidity_relative_max` | rhmx | Maximum relative humidity for the day (percent) | % | >=0,<=100 |
| {term}`temperature_soil_min_unknown_0_05m` | sn01 | Minimum soil temperature of unknown ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_unknown_0_1m` | sn02 | Minimum soil temperature of unknown ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_unknown_0_2m` | sn03 | Minimum soil temperature of unknown ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_unknown_0_5m` | sn04 | Minimum soil temperature of unknown ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_unknown_1m` | sn05 | Minimum soil temperature of unknown ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_unknown_1_5m` | sn06 | Minimum soil temperature of unknown ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_unknown_1_8m` | sn07 | Minimum soil temperature of unknown ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_unknown_0_05m` | sx01 | Maximum soil temperature of unknown ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_unknown_0_1m` | sx02 | Maximum soil temperature of unknown ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_unknown_0_2m` | sx03 | Maximum soil temperature of unknown ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_unknown_0_5m` | sx04 | Maximum soil temperature of unknown ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_unknown_1m` | sx05 | Maximum soil temperature of unknown ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_unknown_1_5m` | sx06 | Maximum soil temperature of unknown ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_unknown_1_8m` | sx07 | Maximum soil temperature of unknown ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_grass_0_05m` | sn11 | Minimum soil temperature of grass ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_grass_0_1m` | sn12 | Minimum soil temperature of grass ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_grass_0_2m` | sn13 | Minimum soil temperature of grass ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_grass_0_5m` | sn14 | Minimum soil temperature of grass ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_grass_1m` | sn15 | Minimum soil temperature of grass ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_grass_1_5m` | sn16 | Minimum soil temperature of grass ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_grass_1_8m` | sn17 | Minimum soil temperature of grass ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_grass_0_05m` | sx11 | Maximum soil temperature of grass ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_grass_0_1m` | sx12 | Maximum soil temperature of grass ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_grass_0_2m` | sx13 | Maximum soil temperature of grass ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_grass_0_5m` | sx14 | Maximum soil temperature of grass ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_grass_1m` | sx15 | Maximum soil temperature of grass ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_grass_1_5m` | sx16 | Maximum soil temperature of grass ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_grass_1_8m` | sx17 | Maximum soil temperature of grass ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_fallow_0_05m` | sn21 | Minimum soil temperature of fallow ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_fallow_0_1m` | sn22 | Minimum soil temperature of fallow ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_fallow_0_2m` | sn23 | Minimum soil temperature of fallow ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_fallow_0_5m` | sn24 | Minimum soil temperature of fallow ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_fallow_1m` | sn25 | Minimum soil temperature of fallow ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_fallow_1_5m` | sn26 | Minimum soil temperature of fallow ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_fallow_1_8m` | sn27 | Minimum soil temperature of fallow ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_fallow_0_05m` | sx21 | Maximum soil temperature of fallow ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_fallow_0_1m` | sx22 | Maximum soil temperature of fallow ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_fallow_0_2m` | sx23 | Maximum soil temperature of fallow ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_fallow_0_5m` | sx24 | Maximum soil temperature of fallow ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_fallow_1m` | sx25 | Maximum soil temperature of fallow ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_fallow_1_5m` | sx26 | Maximum soil temperature of fallow ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_fallow_1_8m` | sx27 | Maximum soil temperature of fallow ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_0_05m` | sn31 | Minimum soil temperature of bare_ground ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_0_1m` | sn32 | Minimum soil temperature of bare_ground ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_0_2m` | sn33 | Minimum soil temperature of bare_ground ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_0_5m` | sn34 | Minimum soil temperature of bare_ground ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_1m` | sn35 | Minimum soil temperature of bare_ground ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_1_5m` | sn36 | Minimum soil temperature of bare_ground ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_bare_ground_1_8m` | sn37 | Minimum soil temperature of bare_ground ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_0_05m` | sx31 | Maximum soil temperature of bare_ground ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_0_1m` | sx32 | Maximum soil temperature of bare_ground ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_0_2m` | sx33 | Maximum soil temperature of bare_ground ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_0_5m` | sx34 | Maximum soil temperature of bare_ground ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_1m` | sx35 | Maximum soil temperature of bare_ground ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_1_5m` | sx36 | Maximum soil temperature of bare_ground ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_bare_ground_1_8m` | sx37 | Maximum soil temperature of bare_ground ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_0_05m` | sn41 | Minimum soil temperature of brome_grass ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_0_1m` | sn42 | Minimum soil temperature of brome_grass ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_0_2m` | sn43 | Minimum soil temperature of brome_grass ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_0_5m` | sn44 | Minimum soil temperature of brome_grass ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_1m` | sn45 | Minimum soil temperature of brome_grass ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_1_5m` | sn46 | Minimum soil temperature of brome_grass ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_brome_grass_1_8m` | sn47 | Minimum soil temperature of brome_grass ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_0_05m` | sx41 | Maximum soil temperature of brome_grass ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_0_1m` | sx42 | Maximum soil temperature of brome_grass ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_0_2m` | sx43 | Maximum soil temperature of brome_grass ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_0_5m` | sx44 | Maximum soil temperature of brome_grass ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_1m` | sx45 | Maximum soil temperature of brome_grass ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_1_5m` | sx46 | Maximum soil temperature of brome_grass ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_brome_grass_1_8m` | sx47 | Maximum soil temperature of brome_grass ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_sod_0_05m` | sn51 | Minimum soil temperature of sod ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_sod_0_1m` | sn52 | Minimum soil temperature of sod ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_sod_0_2m` | sn53 | Minimum soil temperature of sod ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_sod_0_5m` | sn54 | Minimum soil temperature of sod ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_sod_1m` | sn55 | Minimum soil temperature of sod ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_sod_1_5m` | sn56 | Minimum soil temperature of sod ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_sod_1_8m` | sn57 | Minimum soil temperature of sod ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_sod_0_05m` | sx51 | Maximum soil temperature of sod ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_sod_0_1m` | sx52 | Maximum soil temperature of sod ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_sod_0_2m` | sx53 | Maximum soil temperature of sod ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_sod_0_5m` | sx54 | Maximum soil temperature of sod ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_sod_1m` | sx55 | Maximum soil temperature of sod ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_sod_1_5m` | sx56 | Maximum soil temperature of sod ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_sod_1_8m` | sx57 | Maximum soil temperature of sod ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_0_05m` | sn61 | Minimum soil temperature of straw_mulch ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_0_1m` | sn62 | Minimum soil temperature of straw_mulch ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_0_2m` | sn63 | Minimum soil temperature of straw_mulch ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_0_5m` | sn64 | Minimum soil temperature of straw_mulch ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_1m` | sn65 | Minimum soil temperature of straw_mulch ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_1_5m` | sn66 | Minimum soil temperature of straw_mulch ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_straw_mulch_1_8m` | sn67 | Minimum soil temperature of straw_mulch ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_0_05m` | sx61 | Maximum soil temperature of straw_mulch ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_0_1m` | sx62 | Maximum soil temperature of straw_mulch ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_0_2m` | sx63 | Maximum soil temperature of straw_mulch ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_0_5m` | sx64 | Maximum soil temperature of straw_mulch ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_1m` | sx65 | Maximum soil temperature of straw_mulch ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_1_5m` | sx66 | Maximum soil temperature of straw_mulch ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_straw_mulch_1_8m` | sx67 | Maximum soil temperature of straw_mulch ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_0_05m` | sn71 | Minimum soil temperature of grass_muck ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_0_1m` | sn72 | Minimum soil temperature of grass_muck ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_0_2m` | sn73 | Minimum soil temperature of grass_muck ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_0_5m` | sn74 | Minimum soil temperature of grass_muck ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_1m` | sn75 | Minimum soil temperature of grass_muck ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_1_5m` | sn76 | Minimum soil temperature of grass_muck ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_grass_muck_1_8m` | sn77 | Minimum soil temperature of grass_muck ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_0_05m` | sx71 | Maximum soil temperature of grass_muck ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_0_1m` | sx72 | Maximum soil temperature of grass_muck ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_0_2m` | sx73 | Maximum soil temperature of grass_muck ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_0_5m` | sx74 | Maximum soil temperature of grass_muck ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_1m` | sx75 | Maximum soil temperature of grass_muck ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_1_5m` | sx76 | Maximum soil temperature of grass_muck ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_grass_muck_1_8m` | sx77 | Maximum soil temperature of grass_muck ground at 180cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_0_05m` | sn81 | Minimum soil temperature of bare_muck ground at 5cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_0_1m` | sn82 | Minimum soil temperature of bare_muck ground at 10cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_0_2m` | sn83 | Minimum soil temperature of bare_muck ground at 20cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_0_5m` | sn84 | Minimum soil temperature of bare_muck ground at 50cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_1m` | sn85 | Minimum soil temperature of bare_muck ground at 100cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_1_5m` | sn86 | Minimum soil temperature of bare_muck ground at 150cm depth | °C | - |
| {term}`temperature_soil_min_bare_muck_1_8m` | sn87 | Minimum soil temperature of bare_muck ground at 180cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_0_05m` | sx81 | Maximum soil temperature of bare_muck ground at 5cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_0_1m` | sx82 | Maximum soil temperature of bare_muck ground at 10cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_0_2m` | sx83 | Maximum soil temperature of bare_muck ground at 20cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_0_5m` | sx84 | Maximum soil temperature of bare_muck ground at 50cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_1m` | sx85 | Maximum soil temperature of bare_muck ground at 100cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_1_5m` | sx86 | Maximum soil temperature of bare_muck ground at 150cm depth | °C | - |
| {term}`temperature_soil_max_bare_muck_1_8m` | sx87 | Maximum soil temperature of bare_muck ground at 180cm depth | °C | - |
| {term}`ice_on_water_thickness` | thic | Thickness of ice on water (mm; the file has tenths of mm) | mm | >=0 |
| {term}`temperature_air_2m` | tobs | Temperature at the time of observation (°C; the file has tenths of degrees) | °C | - |
| {term}`sunshine_duration` | tsun | Daily total sunshine (minutes) | min | >=0 |
| {term}`wind_direction_gust_max_5sec` | wdf5 | Direction of fastest 5-second wind (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_direction_gust_max_1min` | wdf1 | Direction of fastest 1-minute wind (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_direction_gust_max_2min` | wdf2 | Direction of fastest 2-minute wind (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_direction_gust_max` | wdfg | Direction of peak wind gust (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_direction_gust_max_instant` | wdfi | Direction of highest instantaneous wind (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_direction_gust_max_1mile` | wdfm | Fastest mile wind direction (degrees). A 0 beside a speed of exactly 0 (a calm, or a gust the source did not report) is null. | ° | >=0,<=360 |
| {term}`wind_movement` | wdmv | 24-hour wind movement (km) | km | >=0 |
| {term}`water_equivalent_snow_depth` | wesd | Water equivalent of snow on the ground (mm; the file has tenths of mm) | mm | >=0 |
| {term}`water_equivalent_snow_depth_new` | wesf | Water equivalent of snowfall (mm; the file has tenths of mm) | mm | >=0 |
| {term}`wind_gust_max_5sec` | wsf5 | Fastest 5-second wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`wind_gust_max_1min` | wsf1 | Fastest 1-minute wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`wind_gust_max_2min` | wsf2 | Fastest 2-minute wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`wind_gust_max` | wsfg | Peak gust wind speed (m/s; the file has tenths of m/s). A 0 of source C (Environment Canada) is a gust below 31 km/h that it does not report, and is null. | m/s | >=0 |
| {term}`wind_gust_max_instant` | wsfi | Highest instantaneous wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`wind_gust_max_1mile` | wsfm | Fastest mile wind speed (m/s; the file has tenths of m/s) | m/s | >=0 |
| {term}`weather_type_fog` | wt01 | Fog, ice fog, or freezing fog (may include heavy fog) | - | - |
| {term}`weather_type_heavy_fog` | wt02 | Heavy fog or heaving freezing fog (not always distinguished from fog) | - | - |
| {term}`weather_type_thunder` | wt03 | Thunder | - | - |
| {term}`weather_type_ice_sleet_snow_hail` | wt04 | Ice pellets, sleet, snow pellets, or small hail | - | - |
| {term}`weather_type_hail` | wt05 | Hail (may include small hail) | - | - |
| {term}`weather_type_glaze_rime` | wt06 | Glaze or rime | - | - |
| {term}`weather_type_dust_ash_sand` | wt07 | Dust, volcanic ash, blowing dust, blowing sand, or blowing obstruction | - | - |
| {term}`weather_type_smoke_haze` | wt08 | Smoke or haze | - | - |
| {term}`weather_type_blowing_drifting_snow` | wt09 | Blowing or drifting snow | - | - |
| {term}`weather_type_tornado_waterspout` | wt10 | Tornado, waterspout, or funnel cloud | - | - |
| {term}`weather_type_high_damaging_winds` | wt11 | High or damaging winds | - | - |
| {term}`weather_type_blowing_spray` | wt12 | Blowing spray | - | - |
| {term}`weather_type_mist` | wt13 | Mist | - | - |
| {term}`weather_type_drizzle` | wt14 | Drizzle | - | - |
| {term}`weather_type_freezing_drizzle` | wt15 | Freezing drizzle | - | - |
| {term}`weather_type_rain` | wt16 | Rain (may include freezing rain, drizzle, and freezing drizzle) | - | - |
| {term}`weather_type_freezing_rain` | wt17 | Freezing rain | - | - |
| {term}`weather_type_snow_pellets_snow_grains_ice_crystals` | wt18 | Snow, snow pellets, snow grains, or ice crystals | - | - |
| {term}`weather_type_precipitation_unknown_source` | wt19 | Unknown source of precipitation | - | - |
| {term}`weather_type_ground_fog` | wt21 | Ground fog | - | - |
| {term}`weather_type_ice_fog_freezing_fog` | wt22 | Ice fog or freezing fog | - | - |
| {term}`weather_type_vicinity_fog_any` | wv01 | Fog, ice fog, or freezing fog (may include heavy fog) in the Vicinity | - | - |
| {term}`weather_type_vicinity_thunder` | wv03 | Thunder in the Vicinity | - | - |
| {term}`weather_type_vicinity_dust_ash_sand` | wv07 | Ash, dust, sand, or other blowing obstruction in the Vicinity | - | - |
| {term}`weather_type_vicinity_snow_ice_crystals` | wv18 | Snow or ice crystals in the Vicinity | - | - |
| {term}`weather_type_vicinity_rain_snow_shower` | wv20 | Rain or snow shower in the Vicinity | - | - |
