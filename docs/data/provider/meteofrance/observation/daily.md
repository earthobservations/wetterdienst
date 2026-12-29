# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | quot |

## Which day a value covers

A value is dated with its day. In mainland France:

- `precipitation_amount`, `snow_depth_new`: 06 UTC of the date to 06 UTC of the next day.
- `snow_depth`: one reading, at 06 UTC.

Météo-France states no hours for these. They were found by comparing values:

- `temperature_air_max_2m`: 06 UTC of the date to 06 UTC of the next day.
- `temperature_air_min_2m`: 18 UTC of the day before to 18 UTC of the date.
- `temperature_air_mean_2m`: 00 to 24 UTC.

Each overseas department has its own fixed offset from UTC, without daylight saving time. The hours of the other values are not verified.

More in [Time zones and reference times](../../../time_reference/meteofrance.md).

## datasets

### core

#### metadata

| property      | value |
|---------------|-------|
| name          | core |
| original name | RR-T-Vent |
| grouped       | True |
| periods       | historical, recent |

#### parameters

| name                            | original name | description                                           | unit             |
|---------------------------------|---------------|-------------------------------------------------------|------------------|
| {term}`precipitation_amount` | RR | Precipitation amount over 24 hours, from 06h FU on day J to 06h FU on day J+1 (the source writes its hours in UTC for metropolitan France and in FU overseas). The value recorded at J+1 is attributed to day J. | millimeter |
| {term}`temperature_air_min_2m` | TN | Minimum air temperature under shelter. | degree_celsius |
| {term}`temperature_air_max_2m` | TX | Maximum air temperature under shelter. | degree_celsius |
| {term}`temperature_air_mean_2m` | TM | Daily mean of the hourly air temperatures under shelter. | degree_celsius |
| {term}`wind_speed_mean` | FFM | Daily mean of the wind force averaged over 10 minutes, at 10 m. | meter_per_second |
| {term}`wind_gust_max` | FXI | Daily maximum of the hourly maximum instantaneous wind force, at 10 m. | meter_per_second |
| {term}`wind_direction_gust_max` | DXI | Direction of FXI, on the 360 degree compass. The source's 999 (probably variable) is null, and its 0 beside an FXI of 0 (a calm wind); a 0 beside a wind that blows stays. | degree |

### others

#### metadata

| property      | value |
|---------------|-------|
| name          | others |
| original name | autres-parametres |
| grouped       | True |
| periods       | historical, recent |

#### parameters

| name                           | original name | description                                                                                   | unit                        |
|--------------------------------|---------------|-----------------------------------------------------------------------------------------------|-----------------------------|
| {term}`pressure_air_sea_level_mean` | PMERM | Daily mean of the hourly sea level pressures. | hectopascal |
| {term}`pressure_vapor_mean` | TSVM | Mean vapour pressure. | hectopascal |
| {term}`sunshine_duration` | INST | Daily sunshine duration. | minute |
| {term}`radiation_global` | GLOT | Daily global radiation. | joule_per_square_centimeter |
| {term}`humidity_relative_mean` | UM | Daily mean of the hourly relative humidities. | percent |
| {term}`snow_depth` | NEIGETOT06 | Total depth of snow on the ground measured at 06h. | centimeter |
| {term}`snow_depth_new` | HNEIGEF | Depth of fresh snow fallen over 24 hours, from 06h FU on day J to 06h FU on day J+1, that remains on the ground at 06h FU (the source writes its hours in UTC for metropolitan France and in FU overseas). The value recorded at J+1 is attributed to day J. | centimeter |

