# hourly

## metadata

| property      | value  |
|---------------|--------|
| name          | hourly |
| original name | hourly |

## Which hour a value covers

The sunshine, the global irradiance and the 12 hour extremes are stamped at the end of their period (UTC);
SMHI does not state it for any of them, and for the long-wave irradiance the position is not known.

## datasets

### data

#### parameters

| name                                           | original name | description                                                                                                                                                                           | unit |
|------------------------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`temperature_air_2m`                     | 1             | Air temperature at 2 m. Instantaneous value, once per hour.                                                                                                                           | °C   |
| {term}`temperature_dew_point_2m`               | 39            | Dew point temperature at 2 m. Instantaneous value, once per hour.                                                                                                                     | °C   |
| {term}`wind_speed_mean_last_10min`             | 4             | Wind speed at 10 m. Mean over 10 minutes, once per hour.                                                                                                                              | m/s  |
| {term}`wind_direction_mean_last_10min`         | 3             | Wind direction at 10 m. Mean over 10 minutes, once per hour. The source's 0 beside a wind speed of 0 (a calm wind) is null; a 0 beside a wind that blows stays.                       | °    |
| {term}`wind_gust_max`                          | 21            | Wind gust at 10 m. Maximum over the hour, once per hour.                                                                                                                              | m/s  |
| {term}`precipitation_amount`                   | 7             | Precipitation amount. Hourly sum, once per hour.                                                                                                                                      | mm   |
| {term}`humidity_relative`                      | 6             | Relative humidity at 2 m. Instantaneous value, once per hour.                                                                                                                         | %    |
| {term}`pressure_air_sea_level`                 | 9             | Air pressure reduced to sea level. Instantaneous value, once per hour.                                                                                                                | hPa  |
| {term}`cloud_cover_total`                      | 16            | Total cloud amount. Instantaneous value, once per hour.                                                                                                                               | %    |
| {term}`visibility`                             | 12            | Visibility. Instantaneous value, once per hour.                                                                                                                                       | m    |

### solar

Measured at SMHI's radiation stations (names ending in `Sol`), about twenty, long-wave radiation at seven of
them. Most of them measure nothing of `data`.

#### parameters

| name                                           | original name | description                                                                                                                                                                           | unit |
|------------------------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`sunshine_duration`                      | 10            | Sunshine duration, the time the direct radiation exceeds 120 W/m². Sum over the hour ending at the timestamp.                                                                         | s    |
| {term}`radiation_global_intensity_mean`        | 11            | Global irradiance on a horizontal surface. Mean over the hour ending at the timestamp.                                                                                                | W/m² |
| {term}`radiation_sky_long_wave_intensity_mean` | 24            | Long-wave irradiance from the atmosphere onto a horizontal surface. Mean over one hour, once per hour.                                                                                | W/m² |

### cloudiness

The cloud layers, up to four.

#### parameters

| name                                           | original name | description                                                                                                                                                                           | unit |
|------------------------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`cloud_cover_layer1`                     | 29            | Cloud amount of the lowest layer, in eighths. Instantaneous value, once per hour. The source's codes that are no amount (-1 and 9 to 15, such as 9, the sky cannot be seen) are null. | 1/8  |
| {term}`cloud_height_layer1`                    | 28            | Height of the base of the lowest cloud layer. Instantaneous value, once per hour. The source's 0, where it gives no height, is null. A height can stand beside a sky that cannot be seen.                                                  | m    |
| {term}`cloud_cover_layer2`                     | 31            | Cloud amount of the second layer, in eighths. Instantaneous value, once per hour. The source's codes that are no amount (-1 and 9 to 15, such as 9, the sky cannot be seen) are null. | 1/8  |
| {term}`cloud_height_layer2`                    | 30            | Height of the base of the second cloud layer. Instantaneous value, once per hour. The source's 0, where it gives no height, is null.                                                  | m    |
| {term}`cloud_cover_layer3`                     | 33            | Cloud amount of the third layer, in eighths. Instantaneous value, once per hour. The source's codes that are no amount (-1 and 9 to 15, such as 9, the sky cannot be seen) are null.  | 1/8  |
| {term}`cloud_height_layer3`                    | 32            | Height of the base of the third cloud layer. Instantaneous value, once per hour. The source's 0, where it gives no height, is null.                                                   | m    |
| {term}`cloud_cover_layer4`                     | 35            | Cloud amount of the fourth layer, in eighths. Instantaneous value, once per hour. The source's codes that are no amount (-1 and 9 to 15, such as 9, the sky cannot be seen) are null. | 1/8  |
| {term}`cloud_height_layer4`                    | 34            | Height of the base of the fourth cloud layer. Instantaneous value, once per hour. The source's 0, where it gives no height, is null.                                                  | m    |

### temperature_extreme

Read at 06 and 18 UTC, over the 12 hours before.

#### parameters

| name                                           | original name | description                                                                                                                                                                           | unit |
|------------------------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`temperature_air_min_2m_last_12h`        | 26            | Air temperature at 2 m. Minimum over the 12 hours ending at the timestamp, given at 06 and 18 UTC only.                                                                               | °C   |
| {term}`temperature_air_max_2m_last_12h`        | 27            | Air temperature at 2 m. Maximum over the 12 hours ending at the timestamp, given at 06 and 18 UTC only.                                                                               | °C   |
