# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | daily |

## Which day a value covers

FMI does not state the hours of a day. These were found by comparing the daily values with shorter ones:

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.

`snow_depth` is one reading for the date, not a value over the day. FMI does not state its hour.

More in [Time zones and reference times](../../../time_reference/fmi.md).

## datasets

### data

#### parameters

| name                            | original name | description                                 | unit |
|---------------------------------|---------------|---------------------------------------------|------|
| {term}`temperature_air_mean_2m` | tday          | Air temperature. Mean over 1 day.           | °C   |
| {term}`temperature_air_max_2m`  | tmax          | Maximum temperature. Maximum over 24 hours. | °C   |
| {term}`temperature_air_min_2m`  | tmin          | Minimum temperature. Minimum over 24 hours. | °C   |
| {term}`precipitation_amount`    | rrday         | Precipitation amount. Sum over 24 hours.    | mm   |
| {term}`snow_depth`              | snow          | Snow depth. Instantaneous value over 1 day. | cm   |
