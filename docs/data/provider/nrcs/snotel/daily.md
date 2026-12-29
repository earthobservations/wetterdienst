# daily

## metadata

| property      | value |
|---------------|-------|
| name          | daily |
| original name | DAILY |
| url           | [here](https://wcc.sc.egov.usda.gov/awdbRestApi/swagger-ui/index.html) |

## Which day a value covers

A day is that of the station's standard time, without daylight saving time.

- `precipitation_amount`, and the maximum, minimum and mean temperature: 00 to 24 of the date.
- Snow, `precipitation_amount_water_year` and the observed temperatures: one reading, at 00:00 of the date.

More in [Time zones and reference times](../../../time_reference/nrcs.md).

## datasets

### snowpack

#### metadata

| property      | value |
|---------------|-------|
| name          | snowpack |
| original name | snowpack |
| description   | Snow depth and snow water equivalent of the snow telemetry stations. |
| access        | [here](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data) |

#### parameters

| name | original name | description | unit | constraints |
|------|---------------|-------------|------|-------------|
| {term}`snow_depth` | SNWD | Total snow depth (element SNWD, "Total Snow Depth"), in whole inches. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | in | - |
| {term}`water_equivalent_snow_depth` | WTEQ | Snow water equivalent (element WTEQ), in inches: the depth of water that would theoretically result if the entire snowpack were melted instantaneously. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | in | - |

### precipitation

#### metadata

| property      | value |
|---------------|-------|
| name          | precipitation |
| original name | precipitation |
| description   | Precipitation of the snow telemetry stations. |
| access        | [here](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data) |

#### parameters

| name | original name | description | unit | constraints |
|------|---------------|-------------|------|-------------|
| {term}`precipitation_amount` | PRCP | Precipitation increment (element PRCP, "Total Precipitation"), in inches: the precipitation of the day, which the NWCC derives from the accumulation (`PREC`; the API marks the element as derived) and edits where it falls (at Red Mountain Pass on 2026-12-12 the original -0.1 is given as 0.0 with the flag `E`). The NWCC's report generator gives it as "Day": the day from 00:00 to 24:00 in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | in | - |
| {term}`precipitation_amount_water_year` | PREC | Precipitation accumulation (element PREC, "Water Year Accumulated Precipitation"), in inches: the total since the start of the water year on 1 October, a running total that is no precipitation of the day (that is `PRCP`). The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | in | - |

### temperature_air

#### metadata

| property      | value |
|---------------|-------|
| name          | temperature_air |
| original name | temperature_air |
| description   | Air temperature of the snow telemetry stations. |
| access        | [here](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data) |

#### parameters

| name | original name | description | unit | constraints |
|------|---------------|-------------|------|-------------|
| {term}`temperature_air` | TOBS | Observed air temperature (element TOBS, "Instantaneously Observed Air Temperature"), in degrees Fahrenheit. The source states no height of the sensor. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_air_max` | TMAX | Maximum air temperature of the day (element TMAX, "Maximum Air Temperature - Sub-Hourly Sampling Frequency"), in degrees Fahrenheit. The NWCC's report generator gives it as "Day": the day from 00:00 to 24:00 in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_air_min` | TMIN | Minimum air temperature of the day (element TMIN, "Minimum Air Temperature - Sub-Hourly Sampling Frequency"), in degrees Fahrenheit. The NWCC's report generator gives it as "Day": the day from 00:00 to 24:00 in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_air_mean` | TAVG | Average air temperature of the day (element TAVG, "Average Air Temperature - Sub-Hourly Sampling Frequency"), in degrees Fahrenheit. The NWCC's report generator gives it as "Day": the day from 00:00 to 24:00 in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |

### temperature_soil

#### metadata

| property      | value |
|---------------|-------|
| name          | temperature_soil |
| original name | temperature_soil |
| description   | Soil temperature of the snow telemetry stations at the depths of their sensors. |
| access        | [here](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data) |

#### parameters

| name | original name | description | unit | constraints |
|------|---------------|-------------|------|-------------|
| {term}`temperature_soil_0_05m` | STO_-2 | Observed soil temperature (element STO, "Observed Soil Temperature"), in whole degrees Fahrenheit. The sensor is 2 inches (5.08 cm) below the surface, which the name rounds to 5 cm. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_soil_0_1m` | STO_-4 | Observed soil temperature (element STO, "Observed Soil Temperature"), in whole degrees Fahrenheit. The sensor is 4 inches (10.16 cm) below the surface, which the name rounds to 10 cm. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_soil_0_2m` | STO_-8 | Observed soil temperature (element STO, "Observed Soil Temperature"), in whole degrees Fahrenheit. The sensor is 8 inches (20.32 cm) below the surface, which the name rounds to 20 cm. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_soil_0_5m` | STO_-20 | Observed soil temperature (element STO, "Observed Soil Temperature"), in whole degrees Fahrenheit. The sensor is 20 inches (50.80 cm) below the surface, which the name rounds to 50 cm. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
| {term}`temperature_soil_1m` | STO_-40 | Observed soil temperature (element STO, "Observed Soil Temperature"), in whole degrees Fahrenheit. The sensor is 40 inches (101.60 cm) below the surface, which the name rounds to 1 m. The NWCC's report generator gives it as "Instantaneous - Start of Day": the reading at 00:00 of the day, in the station's standard time (UTC-8; Alaska UTC-9; no daylight saving time), stamped with that date. | °F | - |
