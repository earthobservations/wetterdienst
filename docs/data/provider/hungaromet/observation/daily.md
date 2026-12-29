# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | daily |

## Which day a value covers

Automatic stations (`data`):

- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.
- `precipitation_amount`: HungaroMet states 06 UTC of the date to 06 UTC of the next day. The data show 05:40 to 05:40.
- Other means, sums and gusts: 23 UTC of the day before to 23 UTC of the date. HungaroMet states no hours for them; this
  was found by comparing them with the hourly values.

Rain stations (`rain`), in Hungarian local time:

- `precipitation_amount`: 06:45 of the date to 06:45 of the next day.
- `snow_depth`: one reading, at 06:45 of the date.

More in [Time zones and reference times](../../../time_reference/hungaromet.md).

## datasets

### data

#### metadata

| property      | value |
|---------------|-------|
| name          | data |
| original name | 1D |
| description   | Daily values of the automatic stations of HungaroMet. |

#### parameters

| name | original name | description | unit |
|------|---------------|-------------|------|
| {term}`precipitation_amount` | rau | Daily precipitation sum ("napi csapadékösszeg"), in mm, of the window HungaroMet gives as 06:00 UTC of the date to 06:00 UTC of the next day, which is 05:40 UTC to 05:40 UTC (measured: it equals the sum of the 10-minute values from the stamp 05:50 of the date to 05:40 of the next day at 3 stations, 06:00 equals it in 90 to 95 percent). | mm |
| {term}`temperature_air_mean` | t | Daily mean air temperature ("napi átlaghőmérséklet"), in degrees Celsius: the mean of the 24 hourly means. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_air_min` | tn | Daily minimum air temperature ("napi minimumhőmérséklet"), in degrees Celsius, of the window the description gives: 18:00 UTC of the day before to 18:00 UTC of the date (measured, 100 percent at 3 stations). | °C |
| {term}`temperature_air_max` | tx | Daily maximum air temperature ("napi maximumhőmérséklet"), in degrees Celsius, of the window the description gives: 18:00 UTC of the day before to 18:00 UTC of the date (measured, 100 percent at 3 stations). | °C |
| {term}`visibility_mean` | v | Daily mean of the horizontal visibility ("vízszintes látástávolság napi átlaga"), in metres: the mean of the 24 hourly values. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | m |
| {term}`pressure_air_site_mean` | p | Daily mean air pressure at the level of the instrument ("műszerszinti légnyomás napi átlaga"), in hPa. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | hPa |
| {term}`pressure_air_sea_level_mean` | p0 | Daily mean air pressure reduced to sea level ("tengerszinti légnyomás napi átlaga"), in hPa. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | hPa |
| {term}`humidity_relative_mean` | u | Daily mean relative humidity ("relatív nedvesség napi átlaga"), in percent. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | % |
| {term}`radiation_global` | sr | Daily global radiation sum ("napi globálsugárzás összeg"), in J/cm²: the sum of the 24 hourly sums. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the sum of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | J/cm² |
| {term}`wind_speed_mean` | f | Daily mean wind speed ("szélsebesség napi átlaga"), in m/s. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | m/s |
| {term}`wind_gust_max` | fx | Highest gust speed of the day ("napi maximális széllökés sebessége"), in m/s. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date. | m/s |
| {term}`wind_direction_gust_max` | fxd | Direction of the highest gust of the day ("napi maximális széllökés iránya"), in degrees. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date. | ° |
| {term}`temperature_soil_mean_0_05m` | et5 | Daily mean soil temperature at 5 cm ("napi átlagos 5 cm-es talajhőmérséklet"), in degrees Celsius. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_soil_mean_0_1m` | et10 | Daily mean soil temperature at 10 cm ("napi átlagos 10 cm-es talajhőmérséklet"), in degrees Celsius. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_soil_mean_0_2m` | et20 | Daily mean soil temperature at 20 cm ("napi átlagos 20 cm-es talajhőmérséklet"), in degrees Celsius. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_soil_mean_0_5m` | et50 | Daily mean soil temperature at 50 cm ("napi átlagos 50 cm-es talajhőmérséklet"), in degrees Celsius. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_soil_mean_1m` | et100 | Daily mean soil temperature at 100 cm ("napi átlagos 100 cm-es talajhőmérséklet"), in degrees Celsius. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |
| {term}`temperature_water_mean` | tviz | Daily mean water temperature ("napi átlagos vízhőmérséklet"), in degrees Celsius, at a few stations only (Siófok, 36100), -999 elsewhere. The day is the one of a fixed UTC+1 clock, all year: 23:00 UTC of the day before to 23:00 UTC of the date (measured: it equals the mean of the 24 hourly values stamped 00:00 to 23:00 UTC of the date). | °C |

### rain

#### metadata

| property      | value |
|---------------|-------|
| name          | rain |
| original name | 1RD |
| description   | Daily precipitation and snow depth of the rain gauge stations of HungaroMet, read by hand. |

#### parameters

| name | original name | description | unit |
|------|---------------|-------------|------|
| {term}`precipitation_amount` | r | Daily precipitation sum ("napi csapadékösszeg"), in mm, of the window 06:45 of the date to 06:45 of the next day in local time ("HLT"), from a gauge read by hand (a Hellmann-type Oláh-Csomor double-walled gauge). It matches the sum of the automatic station 13711 beside the rain station 13710 on 65 percent of the wet days to within 0.5 mm. | mm |
| {term}`snow_depth` | rh | Depth of the snow at 06:45 of the date in local time ("pillanatnyi hóvastagság"), in cm, the instantaneous reading of the day. The source writes codes beside the depth: -3 patches of snow (not connected), -2 a film under 0.5 cm, -1 a depth that cannot be measured or is inaccurate (all three are no depth, and read as null with the code as `raw:`), and 0 no snow or unknown (read as 0.0, which is not always no snow). | cm |
