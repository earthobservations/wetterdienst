# hourly

## metadata

| property      | value                                                        |
|---------------|--------------------------------------------------------------|
| name          | hourly                                                       |
| original name | hourly                                                       |
| url           | [here](https://opendata.dwd.de/weather/local_forecasts/mos/) |

## Datasets

### Small

#### Metadata

| property         | value                                                                                                |
|------------------|------------------------------------------------------------------------------------------------------|
| name             | small                                                                                                |
| original name    | mosmix_s                                                                                             |
| description      | Local forecast of 40 parameters for worldwide stations, 24 times a day with a lead-time of 240 hours |
| description file | [here](https://opendata.dwd.de/weather/lib/MetElementDefinition.xml)                                 |
| access           | [here](https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_S/)                                |

#### parameters

| name                                                       | original name | description                                                                     | unit  | constraints |
|------------------------------------------------------------|---------------|---------------------------------------------------------------------------------|-------|-------------|
| {term}`cloud_cover_above_7km`                              | nh            | High cloud cover (>7 km)                                                        | %     | >=0,<=100   |
| {term}`cloud_cover_below_500ft`                            | n05           | Cloud cover below 500 ft.                                                       | %     | >=0,<=100   |
| {term}`cloud_cover_below_2km`                              | nl            | Low cloud cover (lower than 2 km)                                               | %     | >=0,<=100   |
| {term}`cloud_cover_between_2km_and_7km`                    | nm            | Midlevel cloud cover (2-7 km)                                                   | %     | >=0,<=100   |
| {term}`cloud_cover_effective`                              | neff          | Effective cloud cover                                                           | %     | >=0,<=100   |
| {term}`cloud_cover_total`                                  | n             | Total cloud cover                                                               | %     | >=0,<=100   |
| {term}`precipitation_amount_significant_weather_last_1h`   | rr1c          | Total precipitation during the last hour consistent with significant weather. At most German lowland stations of the runs measured (2026-11-16/17) it is 0.0 from about +100 to +125 h of the run: real zeros, not missing values, while the 12 and 24 h probabilities (`rh*`, `rd*`) are still above 0. About a quarter of the stations lack the last 3 to 9 h of the run, and some a block of every day. | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_3h`   | rr3c          | Total precipitation during the last 3 hours consistent with significant weather, given at the 00, 03, ..., 21 UTC steps. Often 0.0 late in the run at lowland stations of the runs measured (2026-11-16/17; median last non-zero step +132 h): real zeros, not missing values, while the 12 and 24 h probabilities (`rh*`, `rd*`) are still above 0. About a quarter of the stations lack the last 3 to 9 h of the run, and some a block of every day. | kg/m² | >=0         |
| {term}`pressure_air_sea_level`                             | pppp          | Surface pressure, reduced                                                       | Pa    | >=0         |
| {term}`probability_fog_last_1h`                            | wwm           | Probability for fog within the last hour                                        | %     | >=0,<=100   |
| {term}`probability_fog_last_6h`                            | wwm6          | Probability for fog within the last 6 hours                                     | %     | >=0,<=100   |
| {term}`probability_fog_last_12h`                           | wwmh          | Probability for fog within the last 12 hours                                    | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_0mm_last_12h` | rh00          | Probability of precipitation > 0.0mm during the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_6h`  | r602          | Probability of precipitation > 0.2mm during the last 6 hours                    | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_12h` | rh02          | Probability of precipitation > 0.2mm during the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_24h` | rd02          | Probability of precipitation > 0.2mm during the last 24 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_1mm_last_12h`   | rh10          | Probability of precipitation > 1.0mm during the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_6h`    | r650          | Probability of precipitation > 5.0mm during the last 6 hours                    | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_12h`   | rh50          | Probability of precipitation > 5.0mm during the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_24h`   | rd50          | Probability of precipitation > 5.0mm during the last 24 hours                   | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_25kn_last_12h`             | fxh25         | Probability of wind gusts >= 25kn within the last 12 hours                      | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_40kn_last_12h`             | fxh40         | Probability of wind gusts >= 40kn within the last 12 hours                      | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_55kn_last_12h`             | fxh55         | Probability of wind gusts >= 55kn within the last 12 hours                      | %     | >=0,<=100   |
| {term}`radiation_global`                                   | rad1h         | Global Irradiance, which the source gives in kJ/m2 and so is the energy of the last hour: the values follow the daylight (0 at night, largest around noon).          | kJ/m² | >=0         |
| {term}`sunshine_duration`                                  | sund1         | Sunshine duration during the last Hour                                          | s     | >=0         |
| {term}`temperature_air_max_2m_last_12h`                             | tx            | Maximum temperature - within the last 12 hours, given at the 06 and 18 UTC steps at most stations | K     | -           |
| {term}`temperature_air_0_05m`                              | t5cm          | Temperature 5cm above surface                                                   | K     | -           |
| {term}`temperature_air_2m`                                 | ttt           | Temperature 2m above surface                                                    | K     | -           |
| {term}`temperature_air_min_2m_last_12h`                             | tn            | Minimum temperature - within the last 12 hours, given at the 06 and 18 UTC steps at most stations | K     | -           |
| {term}`temperature_dew_point_2m`                           | td            | Dewpoint 2m above surface                                                       | K     | -           |
| {term}`visibility`                                         | vv            | Visibility                                                                      | m     | >=0         |
| {term}`water_equivalent_snow_depth_new_last_1h`            | rrs1c         | Snow-Rain-Equivalent during the last hour                                       | kg/m² | >=0         |
| {term}`water_equivalent_snow_depth_new_last_3h`            | rrs3c         | Snow-Rain-Equivalent during the last 3 hours                                    | kg/m² | >=0         |
| {term}`weather_last_6h`                                    | w1w2          | Past weather during the last 6 hours, as two digits W1 and W2 (two-digit values from 0 to 99, such as 30, 65 or 86; the tens never below the units), each a class of DWD's list: 9 thunderstorm, 8 shower, 7 snow or rain and snow mixed, 6 rain, 5 drizzle, 4 fog, 3 to 0 the effective cloud cover (at least 7/8, 4.6/8 to 6/8, 1/8 to 4.5/8, below 1/8). DWD says that 0 to 3 are not reliable and mean no thunderstorm, no precipitation and no fog. Given at 00, 06, 12 and 18 UTC. | -     | -           |
| {term}`weather_significant`                                | ww            | Significant Weather, as a code of DWD's list of the codes used in MOSMIX (DWD publishes it as mosmix_element_weather_xls.xlsx): 95 (thunderstorm) has the highest priority, then freezing drizzle and rain, showers, snowfall, rain and snow, drizzle, rain and fog, down to 3 to 0 (cloud development). | -     | -           |
| {term}`wind_direction`                                     | dd            | Wind direction                                                                  | °     | >=0,<=360   |
| {term}`wind_gust_max_last_1h`                              | fx1           | Maximum wind gust within the last hour                                          | m/s   | >=0         |
| {term}`wind_gust_max_last_3h`                              | fx3           | Maximum wind gust within the last 3 hours                                       | m/s   | >=0         |
| {term}`wind_gust_max_last_12h`                             | fxh           | Maximum wind gust within the last 12 hours                                      | m/s   | >=0         |
| {term}`wind_speed`                                         | ff            | Wind speed                                                                      | m/s   | >=0         |

### Large

#### Metadata

| property         | value                                                                                                |
|------------------|------------------------------------------------------------------------------------------------------|
| name             | large                                                                                                |
| original name    | mosmix_l                                                                                             |
| description      | Local forecast of 114 parameters for worldwide stations, 4 times a day with a lead-time of 240 hours. Which elements a station gets, and at which hours, depend on the station: `tx` and `tn` are given at 06 and 18 UTC for Hamburg and Berlin, `tx` at 12 UTC and `tn` at 00 UTC for Tokyo, and not at all for Los Angeles, New York and Honolulu, which have no precipitation amount (`rr1c`, `rrdc`) either, and the probabilities `rd..` come at 06 and 07 UTC for Berlin, 06, 11 and 12 UTC for Los Angeles. An element a station has no value of is an answer with no rows, not an error. The hours in the parameter descriptions are DWD's, for Germany (run of 2026-10-28 09 UTC). |
| description file | [here](https://opendata.dwd.de/weather/lib/MetElementDefinition.xml)                                 |
| access           | [here](https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/)                                |

#### parameters

| name                                                             | original name | description                                                                         | unit  | constraints |
|------------------------------------------------------------------|---------------|-------------------------------------------------------------------------------------|-------|-------------|
| {term}`cloud_cover_above_7km`                                    | nh            | High cloud cover (>7 km)                                                            | %     | >=0,<=100   |
| {term}`cloud_cover_below_500ft`                                  | n05           | Cloud cover below 500 ft.                                                           | %     | >=0,<=100   |
| {term}`cloud_cover_below_2km`                                    | nl            | Low cloud cover (lower than 2 km)                                                   | %     | >=0,<=100   |
| {term}`cloud_cover_between_2km_and_7km`                          | nm            | Midlevel cloud cover (2-7 km)                                                       | %     | >=0,<=100   |
| {term}`cloud_cover_below_7km`                                    | nlm           | Cloud cover low and mid level clouds below 7000 m                                   | %     | >=0,<=100   |
| {term}`cloud_cover_effective`                                    | neff          | Effective cloud cover                                                               | %     | >=0,<=100   |
| {term}`cloud_cover_total`                                        | n             | Total cloud cover                                                                   | %     | >=0,<=100   |
| {term}`error_absolute_pressure_air_sea_level`                    | e_ppp         | Absolute error surface pressure                                                     | Pa    | -           |
| {term}`error_absolute_temperature_air_2m`                        | e_ttt         | Absolute error temperature 2m above surface                                         | K     | -           |
| {term}`error_absolute_temperature_dew_point_2m`                  | e_td          | Absolute error dew point 2m above surface                                           | K     | -           |
| {term}`error_absolute_wind_direction`                            | e_dd          | Absolute error wind direction                                                       | °     | -           |
| {term}`error_absolute_wind_speed`                                | e_ff          | Absolute error wind speed 10m above surface                                         | m/s   | -           |
| {term}`evapotranspiration_potential_last_24h`                    | pevap         | Potential evapotranspiration within the last 24 hours, given at the 06 UTC steps    | kg/m² | >=0         |
| {term}`precipitation_duration`                                   | drr1          | Duration of precipitation within the last hour. 0 for most rainy hours at 10382 (Berlin-Tegel) and not given at all at some stations (10961, Zugspitze), which `min_coverage` then drops. | s     | >=0         |
| {term}`precipitation_amount_liquid_significant_weather_last_1h`  | rrl1c         | Total liquid precipitation during the last hour consistent with significant weather | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_1h`         | rr1c          | Total precipitation during the last hour consistent with significant weather. At most German lowland stations of the runs measured (2026-11-16/17) it is 0.0 from about +100 to +125 h of the run: real zeros, not missing values, while the 12 and 24 h totals (`rrhc`, `rrdc`) and the probabilities still carry rain; the 6 h total (`rr6c`) falls to zero early at some stations. | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_3h`         | rr3c          | Total precipitation during the last 3 hours consistent with significant weather, given at the 00, 03, ..., 21 UTC steps. Often 0.0 late in the run at lowland stations of the runs measured (2026-11-16/17; median last non-zero step +132 h in MOSMIX-S): real zeros, not missing values, while the 12 and 24 h totals (`rrhc`, `rrdc`) still carry rain; the 6 h total (`rr6c`) falls to zero early at some stations. | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_6h`         | rr6c          | Total precipitation during the last 6 hours consistent with significant weather, given at the 00, 06, 12 and 18 UTC steps | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_12h`        | rrhc          | Total precipitation during the last 12 hours consistent with significant weather, given at the 06 and 18 UTC steps | kg/m² | >=0         |
| {term}`precipitation_amount_significant_weather_last_24h`        | rrdc          | Total precipitation during the last 24 hours consistent with significant weather, given at the 06 UTC steps | kg/m² | >=0         |
| {term}`pressure_air_sea_level`                                   | pppp          | Surface pressure, reduced                                                           | Pa    | >=0         |
| {term}`probability_drizzle_last_1h`                              | wwz           | Probability: Occurrence of drizzle within the last hour                             | %     | >=0,<=100   |
| {term}`probability_drizzle_last_6h`                              | wwz6          | Probability: Occurrence of drizzle within the last 6 hours                          | %     | >=0,<=100   |
| {term}`probability_drizzle_last_12h`                             | wwzh          | Probability: Occurrence of drizzle within the last 12 hours                         | %     | >=0,<=100   |
| {term}`probability_fog_last_1h`                                  | wwm           | Probability for fog within the last hour                                            | %     | >=0,<=100   |
| {term}`probability_fog_last_6h`                                  | wwm6          | Probability for fog within the last 6 hours                                         | %     | >=0,<=100   |
| {term}`probability_fog_last_12h`                                 | wwmh          | Probability for fog within the last 12 hours                                        | %     | >=0,<=100   |
| {term}`probability_fog_last_24h`                                 | wwmd          | Probability: Occurrence of fog within the last 24 hours, given at 00 and 12 UTC     | %     | >=0,<=100   |
| {term}`probability_precipitation_convective_last_1h`             | wwc           | Probability: Occurrence of convective precipitation within the last hour            | %     | >=0,<=100   |
| {term}`probability_precipitation_convective_last_6h`             | wwc6          | Probability: Occurrence of convective precipitation within the last 6 hours         | %     | >=0,<=100   |
| {term}`probability_precipitation_convective_last_12h`            | wwch          | Probability: Occurrence of convective precipitation within the last 12 hours        | %     | >=0,<=100   |
| {term}`probability_precipitation_freezing_last_1h`               | wwf           | Probability: Occurrence of freezing rain within the last hour                       | %     | >=0,<=100   |
| {term}`probability_precipitation_freezing_last_6h`               | wwf6          | Probability: Occurrence of freezing rain within the last 6 hours                    | %     | >=0,<=100   |
| {term}`probability_precipitation_freezing_last_12h`              | wwfh          | Probability: Occurrence of freezing rain within the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_0mm_last_6h`        | r600          | Probability of precipitation > 0.0mm during the last 6 hours                        | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_0mm_last_12h`       | rh00          | Probability of precipitation > 0.0mm during the last 12 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_0mm_last_24h`       | rd00          | Probability of precipitation > 0.0mm during the last 24 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_1mm_last_1h`        | r101          | Probability of precipitation > 0.1 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_1h`        | r102          | Probability of precipitation > 0.2 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_6h`        | r602          | Probability of precipitation > 0.2mm during the last 6 hours                        | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_12h`       | rh02          | Probability of precipitation > 0.2mm during the last 12 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_2mm_last_24h`       | rd02          | Probability of precipitation > 0.2mm during the last 24 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_3mm_last_1h`        | r103          | Probability of precipitation > 0.3 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_5mm_last_1h`        | r105          | Probability of precipitation > 0.5 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_0_7mm_last_1h`        | r107          | Probability of precipitation > 0.7 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_1mm_last_1h`          | r110          | Probability of precipitation > 1.0 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_1mm_last_6h`          | r610          | Probability of precipitation > 1.0mm during the last 6 hours                        | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_1mm_last_12h`         | rh10          | Probability of precipitation > 1.0mm during the last 12 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_1mm_last_24h`         | rd10          | Probability of precipitation > 1.0mm during the last 24 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_2mm_last_1h`          | r120          | Probability of precipitation > 2.0mm during the last hour                           | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_3mm_last_1h`          | r130          | Probability of precipitation > 3.0 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_1h`          | r150          | Probability of precipitation > 5.0 mm during the last hour                          | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_6h`          | r650          | Probability of precipitation > 5.0mm during the last 6 hours                        | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_12h`         | rh50          | Probability of precipitation > 5.0mm during the last 12 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_5mm_last_24h`         | rd50          | Probability of precipitation > 5.0mm during the last 24 hours                       | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_10mm_last_1h`         | rr1o1         | Probability of precipitation > 10.0 mm during the last hour                         | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_15mm_last_1h`         | rr1w1         | Probability of precipitation > 15.0 mm during the last hour                         | %     | >=0,<=100   |
| {term}`probability_precipitation_amount_gt_25mm_last_1h`         | rr1u1         | Probability of precipitation > 25.0 mm during the last hour                         | %     | >=0,<=100   |
| {term}`probability_precipitation_last_1h`                        | wwp           | Probability: Occurrence of precipitation within the last hour                       | %     | >=0,<=100   |
| {term}`probability_precipitation_last_6h`                        | wwp6          | Probability: Occurrence of precipitation within the last 6 hours                    | %     | >=0,<=100   |
| {term}`probability_precipitation_last_12h`                       | wwph          | Probability: Occurrence of precipitation within the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_precipitation_last_24h`                       | wwpd          | Probability: Occurrence of any precipitation within the last 24 hours               | %     | >=0,<=100   |
| {term}`probability_precipitation_liquid_last_1h`                 | wwl           | Probability: Occurrence of liquid precipitation within the last hour                | %     | >=0,<=100   |
| {term}`probability_precipitation_liquid_last_6h`                 | wwl6          | Probability: Occurrence of liquid precipitation within the last 6 hours             | %     | >=0,<=100   |
| {term}`probability_precipitation_liquid_last_12h`                | wwlh          | Probability: Occurrence of liquid precipitation within the last 12 hours            | %     | >=0,<=100   |
| {term}`probability_precipitation_solid_last_1h`                  | wws           | Probability: Occurrence of solid precipitation within the last hour                 | %     | >=0,<=100   |
| {term}`probability_precipitation_solid_last_6h`                  | wws6          | Probability: Occurrence of solid precipitation within the last 6 hours              | %     | >=0,<=100   |
| {term}`probability_precipitation_solid_last_12h`                 | wwsh          | Probability: Occurrence of solid precipitation within the last 12 hours             | %     | >=0,<=100   |
| {term}`probability_precipitation_stratiform_last_1h`             | wwd           | Probability: Occurrence of stratiform precipitation within the last hour            | %     | >=0,<=100   |
| {term}`probability_precipitation_stratiform_last_6h`             | wwd6          | Probability: Occurrence of stratiform precipitation within the last 6 hours         | %     | >=0,<=100   |
| {term}`probability_precipitation_stratiform_last_12h`            | wwdh          | Probability: Occurrence of stratiform precipitation within the last 12 hours        | %     | >=0,<=100   |
| {term}`radiation_global_relative_last_1h`                        | rrad1         | Global irradiance within the last hour as a percentage: the source gives % (0..80) and no reference. Rad1h over the extraterrestrial radiation on a horizontal surface in the same hour reproduces it roughly (mean difference under 3 points at 6 stations, single hours up to about 20 points apart), so it is read as a share of that. | %     | >=0,<=100   |
| {term}`probability_sunshine_duration_relative_gt_0pct_last_24h`  | psd00         | Probability: relative sunshine duration > 0 % within 24 hours, given at the 06 UTC steps | %     | >=0,<=100   |
| {term}`probability_sunshine_duration_relative_gt_30pct_last_24h` | psd30         | Probability: relative sunshine duration > 30 % within 24 hours, given at the 06 UTC steps | %     | >=0,<=100   |
| {term}`probability_sunshine_duration_relative_gt_60pct_last_24h` | psd60         | Probability: relative sunshine duration > 60 % within 24 hours, given at the 06 UTC steps | %     | >=0,<=100   |
| {term}`probability_thunder_last_1h`                              | wwt           | Probability: Occurrence of thunderstorms within the last hour                       | %     | >=0,<=100   |
| {term}`probability_thunder_last_6h`                              | wwt6          | Probability: Occurrence of thunderstorms within the last 6 hours                    | %     | >=0,<=100   |
| {term}`probability_thunder_last_12h`                             | wwth          | Probability: Occurrence of thunderstorms within the last 12 hours                   | %     | >=0,<=100   |
| {term}`probability_thunder_last_24h`                             | wwtd          | Probability: Occurrence of thunderstorms within the last 24 hours                   | %     | >=0,<=100   |
| {term}`probability_visibility_below_1000m`                       | vv10          | Probability: Visibility below 1000m                                                 | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_25kn_last_6h`                    | fx625         | Probability of wind gusts >= 25kn within the last 6 hours                           | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_25kn_last_12h`                   | fxh25         | Probability of wind gusts >= 25kn within the last 12 hours                          | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_40kn_last_6h`                    | fx640         | Probability of wind gusts >= 40kn within the last 6 hours                           | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_40kn_last_12h`                   | fxh40         | Probability of wind gusts >= 40kn within the last 12 hours                          | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_55kn_last_6h`                    | fx655         | Probability of wind gusts >= 55kn within the last 6 hours                           | %     | >=0,<=100   |
| {term}`probability_wind_gust_ge_55kn_last_12h`                   | fxh55         | Probability of wind gusts >= 55kn within the last 12 hours                          | %     | >=0,<=100   |
| {term}`radiation_global`                                         | rad1h         | Global Irradiance, which the source gives in kJ/m2 and so is the energy of the last hour: the values follow the daylight (0 at night, largest around noon).          | kJ/m² | >=0         |
| {term}`sunshine_duration`                                        | sund1         | Sunshine duration during the last Hour                                              | s     | >=0         |
| {term}`sunshine_duration_last_3h`                                | sund3         | Sunshine duration during the last 3 hours. Not a sliding 3 hour total: it does not agree with the sum of the last three sund1, not even at the 3-hourly steps, and appears to be interpolated from 3-hourly values. | s     | >=0         |
| {term}`sunshine_duration_relative_last_24h`                      | rsund         | Relative sunshine duration within the last 24 hours, given at the 06 UTC steps      | %     | >=0,<=100   |
| {term}`sunshine_duration_yesterday`                              | sund          | Yesterdays total sunshine duration, given at the 06 UTC steps                       | s     | >=0         |
| {term}`temperature_air_max_2m_last_12h`                                   | tx            | Maximum temperature - within the last 12 hours, given at the 06 and 18 UTC steps at most stations | K     | -           |
| {term}`temperature_air_0_05m`                                    | t5cm          | Temperature 5cm above surface                                                       | K     | -           |
| {term}`temperature_air_2m`                                       | ttt           | Temperature 2m above surface                                                        | K     | -           |
| {term}`temperature_air_mean_2m_last_24h`                         | tm            | Mean temperature during the last 24 hours, given at the 06 UTC steps. Which 24 hours is not stated: against the hourly TTT of the same run it fits the UTC day before the step's date (00 to 24 UTC, ending 6 hours before the step; 0.33 K, 10 stations, 100 values of the run of 2026-10-19) better than the 24 hours ending at the step (0.55 K); unconfirmed by DWD | K     | -           |
| {term}`temperature_air_min_0_05m_last_12h`                       | tg            | Minimum surface temperature at 5cm within the last 12 hours, given at the 06 UTC steps | K     | -           |
| {term}`temperature_air_min_2m_last_12h`                                   | tn            | Minimum temperature - within the last 12 hours, given at the 06 and 18 UTC steps at most stations | K     | -           |
| {term}`temperature_dew_point_2m`                                 | td            | Dewpoint 2m above surface                                                           | K     | -           |
| {term}`visibility`                                               | vv            | Visibility                                                                          | m     | >=0         |
| {term}`water_equivalent_snow_depth_new_last_1h`                  | rrs1c         | Snow-Rain-Equivalent during the last hour                                           | kg/m² | >=0         |
| {term}`water_equivalent_snow_depth_new_last_3h`                  | rrs3c         | Snow-Rain-Equivalent during the last 3 hours                                        | kg/m² | >=0         |
| {term}`weather_last_6h`                                          | w1w2          | Past weather during the last 6 hours, as two digits W1 and W2 (two-digit values from 0 to 99, such as 30, 65 or 86; the tens never below the units), each a class of DWD's list: 9 thunderstorm, 8 shower, 7 snow or rain and snow mixed, 6 rain, 5 drizzle, 4 fog, 3 to 0 the effective cloud cover (at least 7/8, 4.6/8 to 6/8, 1/8 to 4.5/8, below 1/8). DWD says that 0 to 3 are not reliable and mean no thunderstorm, no precipitation and no fog. Given at 00, 06, 12 and 18 UTC. | -     | -           |
| {term}`weather_significant`                                      | ww            | Significant Weather, as a code of DWD's list of the codes used in MOSMIX (DWD publishes it as mosmix_element_weather_xls.xlsx): 95 (thunderstorm) has the highest priority, then freezing drizzle and rain, showers, snowfall, rain and snow, drizzle, rain and fog, down to 3 to 0 (cloud development). | -     | -           |
| {term}`weather_significant_last_3h`                              | ww3           | Significant Weather of the last 3 hours, as a code of the same list as `ww`, given at 00, 03, ... 21 UTC. | -     | -           |
| {term}`weather_significant_optional_last_1h`                     | wpc11         | Optional significant weather (highest priority) during the last hour, as a code of the same list as `ww`. | -     | >=-95,<=0   |
| {term}`weather_significant_optional_last_3h`                     | wpc31         | Optional significant weather (highest priority) during the last 3 hours, as a code of the same list as `ww`, given at 00, 03, ... 21 UTC. | -     | >=-95,<=0   |
| {term}`weather_significant_optional_last_6h`                     | wpc61         | Optional significant weather (highest priority) during the last 6 hours, as a code of the same list as `ww`, given at 00, 03, ... 21 UTC. | -     | >=-95,<=0   |
| {term}`weather_significant_optional_last_12h`                    | wpch1         | Optional significant weather (highest priority) during the last 12 hours, as a code of the same list as `ww`, given at 00, 06, 12 and 18 UTC. | -     | >=-95,<=0   |
| {term}`weather_significant_optional_last_24h`                    | wpcd1         | Optional significant weather (highest priority) during the last 24 hours, as a code of the same list as `ww`, given at 00 and 12 UTC. | -     | >=-95,<=0   |
| {term}`wind_direction`                                           | dd            | Wind direction                                                                      | °     | >=0,<=360   |
| {term}`wind_gust_max_last_1h`                                    | fx1           | Maximum wind gust within the last hour                                              | m/s   | >=0         |
| {term}`wind_gust_max_last_3h`                                    | fx3           | Maximum wind gust within the last 3 hours                                           | m/s   | >=0         |
| {term}`wind_gust_max_last_12h`                                   | fxh           | Maximum wind gust within the last 12 hours                                          | m/s   | >=0         |
| {term}`wind_speed`                                               | ff            | Wind speed                                                                          | m/s   | >=0         |

### Snow

#### Metadata

| property         | value |
|------------------|-------|
| name             | snow |
| original name    | mosmix_snow_s |
| description      | MOSMIX-SNOW: forecast of new snow, the probability of new snow above a depth and snow depth for 15 stations in the Bavarian Alps, 24 times a day with a lead-time of 48 hours. DWD publishes it from November to April only: out of season there is no run and a request for values is a 404. |
| description file | [here](https://opendata.dwd.de/weather/lib/MetElementDefinition.xml) |
| access           | [here](https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX-SNOW_S/) |

#### parameters

| name                                                     | original name | description | unit  | constraints |
|----------------------------------------------------------|---------------|---|-------|-------------|
| {term}`snow_depth_new_last_3h`                           | sa3           | Accumulated new snow amount in 3 hours, in m. Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | m     | >=0         |
| {term}`snow_depth_new_last_6h`                           | sa6           | Accumulated new snow amount in 6 hours (amount of 3h values), in m. Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | m     | >=0         |
| {term}`snow_depth_new_last_12h`                          | sah           | Accumulated new snow amount in 12 hours (amount of 6h values), in m. Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | m     | >=0         |
| {term}`snow_depth_new_last_24h`                          | sad           | Accumulated new snow amount in 24 hours (amount of 12h values), in m. Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | m     | >=0         |
| {term}`snow_depth`                                       | sncv          | Snow depth, in m. Given at the 00, 03, 06, ..., 21 UTC steps only (the run of 2026-11-14 19 UTC). The model writes the last of a melting snow a little below 0 (-0.01 and -0.02 m); that is returned as 0.0, with the number kept as `raw:` in `quality_flags` (the check `floor`: `rejected:floor,raw:`), down to -10 cm (the model wrote -0.07 m in the run of 2026-11-18); a lower value is flagged `suspect:range`. | m     | >=0         |
| {term}`probability_snow_depth_new_gt_5cm_last_6h`        | sa605         | Probability of > 5cm new snow amount in 6 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_10cm_last_6h`       | sa610         | Probability of > 10cm new snow amount in 6 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_20cm_last_6h`       | sa620         | Probability of > 20cm new snow amount in 6 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_5cm_last_12h`       | sah05         | Probability of > 5cm new snow amount in 12 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_10cm_last_12h`      | sah10         | Probability of > 10cm new snow amount in 12 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_30cm_last_12h`      | sah30         | Probability of > 30cm new snow amount in 12 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_10cm_last_24h`      | sad10         | Probability of > 10cm new snow amount in 24 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_30cm_last_24h`      | sad30         | Probability of > 30cm new snow amount in 24 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`probability_snow_depth_new_gt_50cm_last_24h`      | sad50         | Probability of > 50cm new snow amount in 24 hours, in % (0..100). Given at the 00, 03, 06, ..., 21 UTC steps for every station and at further steps for some of them (the run of 2026-11-14 19 UTC). | %     | >=0,<=100   |
| {term}`precipitation_amount_significant_weather_last_1h` | rr1c          | Total precipitation during the last hour consistent with significant weather | kg/m² | >=0         |
| {term}`temperature_air_2m`                               | ttt           | Temperature 2m above surface | K     | -           |
| {term}`temperature_dew_point_2m`                         | td            | Dewpoint 2m above surface | K     | -           |
| {term}`wind_direction`                                   | dd            | Wind direction | °     | >=0,<=360   |
| {term}`wind_gust_max_last_1h`                            | fx1           | Maximum wind gust within the last hour | m/s   | >=0         |
| {term}`wind_speed`                                       | ff            | Wind speed | m/s   | >=0         |
