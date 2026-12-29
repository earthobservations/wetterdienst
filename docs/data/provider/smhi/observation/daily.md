# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | daily |

## Which day a value covers

- `temperature_air_mean_2m`: 00 to 24 UTC of the date.
- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.
- `snow_depth`: one reading, at 06 UTC of the date.

More in [Time zones and reference times](../../../time_reference/smhi.md).

## datasets

### data

#### parameters

| name                            | original name | description                                                                                                                                | unit |
|---------------------------------|---------------|--------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`temperature_air_mean_2m` | 2             | Air temperature at 2 m. Daily mean, once per day at 00, over the 24 hours from 00:00 UTC of the day it is dated to 00:00 UTC of the next.  | °C   |
| {term}`temperature_air_max_2m`  | 20            | Air temperature at 2 m. Maximum, once per day, over the 24 hours ending at 18:00 UTC of the day it is dated.                               | °C   |
| {term}`temperature_air_min_2m`  | 19            | Air temperature at 2 m. Minimum, once per day, over the 24 hours ending at 18:00 UTC of the day it is dated.                               | °C   |
| {term}`precipitation_amount`    | 5             | Precipitation amount. Daily sum, once per day at 06, over the 24 hours from 06:00 UTC of the day it is dated to 06:00 UTC of the next day. | mm   |
| {term}`snow_depth`              | 8             | Snow depth. Instantaneous value, once per day at 06 UTC.                                                                                   | m    |
