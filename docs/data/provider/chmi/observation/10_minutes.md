# 10_minutes

## metadata

| property      | value      |
|---------------|------------|
| name          | 10_minutes |
| original name | 10_minutes |

## datasets

### data

#### parameters

| name                            | original name | description                                                                                                                                                                                                                                           | unit |
|---------------------------------|---------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`temperature_air_2m`      | T             | Air temperature at 2 m, one value every ten minutes. The source states no statistic; it publishes the 10 minute maximum and minimum separately, as TMA and TMI.                                                                                       | °C   |
| {term}`humidity_relative`       | H             | Relative humidity at 2 m, one value every ten minutes. The source states no statistic.                                                                                                                                                                | %    |
| {term}`pressure_air_site`       | P             | Air pressure at station level (the hourly sea-level pressure is the separate element P_hm), one value every ten minutes. The source states no statistic.                                                                                              | hPa  |
| {term}`wind_speed`              | F             | Wind speed at 10 m by convention (the source gives each series its own height: 10 m at most stations), one value every ten minutes. The source states no statistic; its "Rychlost prům" (prům = průměr) is the separate element Fprum.                | m/s  |
| {term}`wind_speed_mean`         | Fprum         | Mean wind speed of the 10 minutes up to the stamp ("Rychlost prům": prům = průměr, mean), at 10 m by convention. The source does not say how it is averaged, nor how it differs from the element F. Some stations write it in whole m/s (Cheb, 2025). | m/s  |
| {term}`wind_gust_max`           | Fmax          | Strongest gust of the 10 minutes up to the stamp ("Max rychlost", the maximum speed), at 10 m by convention. The source does not say over how many seconds a gust is averaged.                                                                        | m/s  |
| {term}`wind_direction`          | D             | Direction the wind is blowing from ("Směr větru"), in degrees clockwise from north (360), one value every ten minutes. The source states no statistic; its "Směr větru prům" (prům = průměr) is the separate element Dprum.                           | °    |
| {term}`wind_direction_mean`     | Dprum         | Mean direction of the wind of the 10 minutes up to the stamp ("Směr větru prům"), in degrees clockwise from north, which it writes as 360 or 0. The source does not say how it is averaged.                                                           | °    |
| {term}`wind_direction_gust_max` | Dmax          | Direction of the strongest gust of the 10 minutes up to the stamp ("Směr Fmax"), in degrees clockwise from north (360).                                                                                                                               | °    |
