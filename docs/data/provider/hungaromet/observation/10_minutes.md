# 10_minutes

## metadata

| property      | value |
|---------------|-------|
| name          | 10_minutes |
| original name | 10_minutes |

## datasets

### data

#### metadata

| property      | value |
|---------------|-------|
| name          | data |
| original name | 10M |
| description   | 10-minute values of the automatic stations of HungaroMet. |

#### parameters

| name | original name | description | unit |
|------|---------------|-------------|------|
| {term}`precipitation_amount` | r | Precipitation sum of 10 minutes ("tízperces csapadékösszeg"), in mm. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | mm |
| {term}`temperature_air` | t | Instantaneous air temperature ("pillanatnyi hőmérséklet"), in degrees Celsius, at the stamp. | °C |
| {term}`temperature_air_mean` | ta | Mean air temperature of the last 10 minutes ("elmúlt 10 perc átlaghőmérséklete"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_air_min` | tn | Minimum air temperature of the last 10 minutes ("elmúlt 10 perc minimumhőmérséklete"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_air_max` | tx | Maximum air temperature of the last 10 minutes ("elmúlt 10 perc maximumhőmérséklete"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`visibility` | v | Instantaneous horizontal visibility ("pillanatnyi vízszintes látástávolság"), in metres, at the stamp (the largest value seen is 99,990). | m |
| {term}`pressure_air_site` | p | Instantaneous air pressure at the level of the instrument ("pillanatnyi műszerszinti légnyomás"), in hPa, at the stamp. | hPa |
| {term}`humidity_relative` | u | Instantaneous relative humidity ("pillanatnyi relatív nedvesség"), in percent, at the stamp. | % |
| {term}`radiation_global_intensity_mean` | sr | Mean global radiation of the last 10 minutes ("tízperces átlagos globálsugárzás"), in W/m². The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | W/m² |
| {term}`wind_speed_mean` | fs | Mean wind speed of the last 10 minutes ("tízperces átlagos szélsebesség"), in m/s, made from the values taken every 2 seconds. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | m/s |
| {term}`wind_direction` | fsd | Wind direction ("szélirány"), in degrees from which the wind blows, 1 to 360. The description states no statistic; a 0 beside a speed of 0 is a calm and no direction. The 10-minute file never writes a 0: beside a speed of 0 it gives some direction, which is returned as written and is no wind direction. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | ° |
| {term}`wind_gust_max` | fx | Highest gust speed of the last 10 minutes ("tízperces maximális széllökés sebessége"), in m/s. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | m/s |
| {term}`wind_direction_gust_max` | fxd | Direction of the highest gust of the last 10 minutes ("tízperces maximális széllökés iránya"), in degrees. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | ° |
| {term}`temperature_soil_0_05m` | et5 | Soil temperature at 5 cm ("tízperces 5 cm-es talajhőmérséklet"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_soil_0_1m` | et10 | Soil temperature at 10 cm ("tízperces 10 cm-es talajhőmérséklet"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_soil_0_2m` | et20 | Soil temperature at 20 cm ("tízperces 20 cm-es talajhőmérséklet"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_soil_0_5m` | et50 | Soil temperature at 50 cm ("tízperces 50 cm-es talajhőmérséklet"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_soil_1m` | et100 | Soil temperature at 100 cm ("tízperces 100 cm-es talajhőmérséklet"), in degrees Celsius. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |
| {term}`temperature_water` | tviz | Water temperature ("tízperces vízhőmérséklet"), in degrees Celsius, at a few stations only (Siófok, 36100), -999 elsewhere. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | °C |

### wind

#### metadata

| property      | value |
|---------------|-------|
| name          | wind |
| original name | 10MWIND |
| description   | 10-minute wind values of the wind stations of HungaroMet (24, five of them also automatic stations). |

#### parameters

| name | original name | description | unit |
|------|---------------|-------------|------|
| {term}`wind_speed_mean` | fs | Mean wind speed of the last 10 minutes ("tízperces átlagos szélsebesség"), in m/s, made from the values taken every 2 seconds. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | m/s |
| {term}`wind_direction` | fsd | Wind direction ("szélirány"), in degrees from which the wind blows, 1 to 360. The description states no statistic; a 0 beside a speed of 0 is a calm and no direction. The 10-minute file never writes a 0: beside a speed of 0 it gives some direction, which is returned as written and is no wind direction. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | ° |
| {term}`wind_gust_max` | fx | Highest gust speed of the last 10 minutes ("tízperces maximális széllökés sebessége"), in m/s. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | m/s |
| {term}`wind_direction_gust_max` | fxd | Direction of the highest gust of the last 10 minutes ("tízperces maximális széllökés iránya"), in degrees. The stamp is UTC and the end of the 10 minutes it covers (measured against the hourly sums and extremes). | ° |
