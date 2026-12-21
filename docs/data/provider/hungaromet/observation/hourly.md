# hourly

## metadata

| property      | value |
|---------------|-------|
| name          | hourly |
| original name | hourly |

## datasets

### data

#### metadata

| property      | value |
|---------------|-------|
| name          | data |
| original name | 1H |
| description   | Hourly values of the automatic stations of HungaroMet. |

#### parameters

| name | original name | description | unit |
|------|---------------|-------------|------|
| {term}`precipitation_amount` | r | Precipitation sum of the hour ("órás csapadékösszeg"), in mm: the sum of the six rows of the 10_minutes dataset. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | mm |
| {term}`temperature_air` | t | Hourly instantaneous air temperature ("órás pillanatnyi hőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_air_mean` | ta | Mean air temperature of the last hour ("elmúlt óra átlaghőmérséklete"), in degrees Celsius: the mean over the hour of the six values `ta` of the 10_minutes dataset. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | °C |
| {term}`temperature_air_min` | tn | Minimum air temperature of the last hour ("elmúlt óra minimumhőmérséklete"), in degrees Celsius: the lowest of the six values `tn` of the 10_minutes dataset. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | °C |
| {term}`temperature_air_max` | tx | Maximum air temperature of the last hour ("elmúlt óra maximumhőmérséklete"), in degrees Celsius: the highest of the six values `tx` of the 10_minutes dataset. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | °C |
| {term}`visibility` | v | Hourly instantaneous horizontal visibility ("órás pillanatnyi vízszintes látástávolság"), in metres. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | m |
| {term}`pressure_air_site` | p | Hourly instantaneous air pressure at the level of the instrument ("órás pillanatnyi műszerszinti légnyomás"), in hPa. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | hPa |
| {term}`pressure_air_sea_level` | p0 | Hourly instantaneous air pressure reduced to sea level ("órás pillanatnyi tengerszinti légnyomás"), in hPa. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | hPa |
| {term}`humidity_relative` | u | Hourly instantaneous relative humidity ("órás pillanatnyi relatív nedvesség"), in percent. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | % |
| {term}`radiation_global` | sr | Global radiation of the hour ("órás globálsugárzás összeg"), in J/cm²: 0.36 times the mean over the hour of the six values `sr` of the 10_minutes dataset in W/m² (measured at 13704 over 10,379 hours, median ratio 0.35999). The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | J/cm² |
| {term}`wind_speed_mean_last_10min` | fs | Hourly synoptic wind speed ("órás szinoptikus szélsebesség"), in m/s: the 10-minute mean `fs` of the 10_minutes dataset that ends at the stamp. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | m/s |
| {term}`wind_direction_mean_last_10min` | fsd | Synoptic wind direction ("szinoptikus szélirány"), in degrees: the direction of the same 10-minute wind as `fs`. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | ° |
| {term}`wind_speed_mean` | f | Hourly mean wind speed ("órás átlagos szélsebesség"), in m/s: the mean over the hour of the six values `fs` of the 10_minutes dataset (measured at 3 stations over 28,000 hours). The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | m/s |
| {term}`wind_direction` | fd | Hourly wind direction ("órás szélirány"), in degrees: the direction `fsd` of the 10_minutes dataset at the stamp, which is of that one reading and no aggregate of the hour (measured: they are equal at 13704 in 2002 to 2004, and `fd` equals the hourly `fsd` from 2021 on). | ° |
| {term}`wind_gust_max` | fx | Highest gust speed of the hour ("órás maximális széllökés sebessége"), in m/s: the highest of the six values `fx` of the 10_minutes dataset. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | m/s |
| {term}`wind_direction_gust_max` | fxd | Direction of the highest gust of the hour ("órás maximális széllökés iránya"), in degrees. The stamp is UTC and the end of the hour it covers: the value of stamp 13:00 is that of 12:00 to 13:00 (measured: it equals the combination of the six rows of the 10_minutes dataset stamped 12:10 to 13:00). | ° |
| {term}`temperature_soil_0_05m` | et5 | Hourly instantaneous soil temperature at 5 cm ("órás pillanatnyi 5 cm-es talajhőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_soil_0_1m` | et10 | Hourly instantaneous soil temperature at 10 cm ("órás pillanatnyi 10 cm-es talajhőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_soil_0_2m` | et20 | Hourly instantaneous soil temperature at 20 cm ("órás pillanatnyi 20 cm-es talajhőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_soil_0_5m` | et50 | Hourly instantaneous soil temperature at 50 cm ("órás pillanatnyi 50 cm-es talajhőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_soil_1m` | et100 | Hourly instantaneous soil temperature at 100 cm ("órás pillanatnyi 100 cm-es talajhőmérséklet"), in degrees Celsius. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
| {term}`temperature_water` | tviz | Hourly instantaneous water temperature ("órás pillanatnyi vízhőmérséklet"), in degrees Celsius; -999 in every file read. It is the value of the 10_minutes dataset at the stamp from 2020-12-01 00:00 on, and the one at the stamp 20 minutes before until then (measured at 5 stations: the hourly value of 13:00 equals the one of 12:40 from 2002 to 2020-11, and of 13:00 after). | °C |
