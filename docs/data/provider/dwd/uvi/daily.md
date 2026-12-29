# daily

## metadata

| property      | value                                                                      |
|---------------|----------------------------------------------------------------------------|
| name          | daily                                                                      |
| original name | daily                                                                      |
| url           | [here](https://opendata.dwd.de/climate_environment/health/alerts/uvi.json) |

## Which day a value covers

A value is the highest UV index forecast for the day of its date. DWD states no time zone or hours; the German calendar
day is assumed.

More in [Time zones and reference times](../../../time_reference.md#dwd).

## datasets

### data

#### metadata

| property      | value                                                                      |
|---------------|----------------------------------------------------------------------------|
| name          | data                                                                       |
| original name | data                                                                       |
| access        | [here](https://opendata.dwd.de/climate_environment/health/alerts/uvi.json) |

#### parameters

| name                 | original name | description                                                                                                                                                   | unit |
|----------------------|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|------|
| {term}`uv_index_max` | uv_index      | Highest UV index of the day, the WHO's scale of the sunburn-effective UV radiation at the ground (0 to 2 low, 3 to 5 moderate, 6 to 7 high, 8 to 10 very high, 11 and above extreme). | -    |
