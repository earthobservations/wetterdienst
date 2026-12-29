# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | daily |

## Which day a value covers

CHMI does not state the hours of a day. These were found by comparing the daily values with the 10-minute values:

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 20 UTC of the day before to 20 UTC of the date.

More in [Time zones and reference times](../../../time_reference/chmi.md).

## datasets

### data

#### parameters

| name                            | original name | description                                                                                                                                                                                 | unit |
|---------------------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`temperature_air_mean_2m` | T             | Air temperature at 2 m, the daily mean: the observations at 06:00, 13:00 and 20:00 UTC, the last counted twice, (T06 + T13 + 2 T20) / 4, not their plain average.                           | °C   |
| {term}`temperature_air_max_2m`  | TMA           | Maximum air temperature at 2 m, the source's 20:00 UTC term: the maximum of the 24 hours up to 20:00 UTC of the day it is dated. The source states no window.                               | °C   |
| {term}`temperature_air_min_2m`  | TMI           | Minimum air temperature at 2 m, the source's 20:00 UTC term: the minimum of the 24 hours up to 20:00 UTC of the day it is dated. The source states no window.                               | °C   |
| {term}`precipitation_amount`    | SRA           | Precipitation, the source's 06:00 UTC term: the total of the 24 hours from 06:00 UTC of the day it is dated to 06:00 UTC of the next day. The source states no window.                      | mm   |
| {term}`humidity_relative_mean`  | H             | Relative humidity at 2 m, the daily mean: the plain average of the observations at 06:00, 13:00 and 20:00 UTC.                                                                              | %    |
| {term}`pressure_air_site_mean`  | P             | Air pressure at station level, the daily mean: the plain average of the observations at 06:00, 13:00 and 20:00 UTC.                                                                         | hPa  |
| {term}`wind_speed_mean`         | F             | Wind speed at 10 m by convention (the source gives each series its own height: 10 m at most stations), the daily mean: the plain average of the observations at 06:00, 13:00 and 20:00 UTC. | m/s  |
| {term}`wind_gust_max`           | Fmax          | Strongest gust of the day it is dated, at 10 m by convention (the source gives each series its own height: 10 m at most stations). The source calls it "Max rychlost", the maximum speed, and states no window; its values are the highest of the day's readings of the finer series of the same element (14 of 14 days at Praha-Ruzyně and Brno-Tuřany, 12 to 18 August 2025), which are above the highest reading of the finer series of the mean wind (`Fprum`) by a factor of 1.4 to 2.2, so it is a gust and no mean. | m/s  |
| {term}`snow_depth`              | SCE           | Snow depth at ground level, a reading at 06:00 UTC.                                                                                                                                         | cm   |
| {term}`sunshine_duration`       | SSV           | Sunshine duration of the day it is dated, published in hours. The source states no window.                                                                                                  | h    |
