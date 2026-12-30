---
file_format: mystnb
kernelspec:
  name: python3
---

# Parameters

Each parameter has one name that means the same for every provider. To look one up:

- [the glossary](#glossary): what a name means and its unit type;
- [reading the provider tables](#reading-the-provider-tables): what their columns say;
- [the statistic in a name](#the-statistic-in-a-name): mean, minimum, maximum, sum;
- [renamed parameters](#renamed-parameters): the new name for an old one.

<details>
<summary>Where the names come from</summary>

The data that is provided via `wetterdienst` and its implemented services comes in all kinds of different shapes. Every
provider publishes its own parameter codes, so each one is mapped onto a canonical parameter name that means the same
thing everywhere.

Those names, and the unit type each of them implies, live in a single table (`wetterdienst.metadata.parameter_table`)
that every provider's metadata is tested against, so a name cannot mean two different quantities depending on who
reported it.

The glossary below lists them all. The provider pages link into it, so from any provider's parameter table you can jump
to what the parameter actually is.

The quality marks some sources publish with their readings (`quality`, `quality_wind`, ...) are no parameters, so the
glossary of the REST API, the CLI and the MCP server does not list them and the entries below only name them for the
provider tables to link to: they come back in the `quality_flags` column of the values, which [Quality
flags](quality-flags.md) explains.

</details>

## Metadata Model

Import the provider specific metadata model like:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.provider.dwd.observation import DwdObservationMetadata

metadata = DwdObservationMetadata.model_dump_json(indent=2)
print(metadata)
```

<details>
<summary>What the model carries</summary>

You can inspect the metadata model of the services to see the available parameters and their descriptions. The metadata 
model is a Pydantic model with all its functionality so you can also extract a JSON schema.

Each parameter carries only what the provider itself knows -- the canonical `name`, the provider's own `name_original`
and the `unit` it publishes in. The unit type is not repeated here because it follows from the canonical name; look it
up in the glossary below, or in `wetterdienst.metadata.parameter_table`.

</details>

## Reading the provider tables

The parameter tables of the provider pages have four columns, built from the metadata of each provider:

| Column | What it is |
| --- | --- |
| name | the canonical name, linked to the glossary below |
| description | what the field is, in the provider's words where it has them |
| unit | the unit the provider publishes the value in; empty for a quantity without one. The values come back in the unit of the quantity's target (see [Units](../usage/units.md)) unless conversion is switched off |
| original name | the provider's own name of the field, accepted wherever the canonical name is |

<details>
<summary>What a stated range means, and what the library enforces</summary>

A range or a list of codes that a page states, such as "From 0 to 8.", is information for the reader, not a rule the
library applies. A reading can lie outside the definition of its quantity where the instrument or the water does it: a
snow gauge reads a few centimetres below its zero (MeteoSwiss' gauge at station PLF reads -1 to -5 cm in 11 % of its
hours).

What the library does enforce is another thing. A source writes a missing value as a number
outside every range (`-999`); the provider's reader maps it to null and keeps the text the source wrote in the
`quality_flags` of the reading (`raw:-999`).

Where a source also has values no instrument can produce (4021 degrees for a daily maximum), the values core nulls those
too, against one table of ranges that is the same for every provider and depends on the resolution where the bound grows
with the span, generous since it is there to catch a defect and not a record ([plausibility](plausibility.md)).

Both are told in [Quality flags](quality-flags.md).

</details>

## The statistic in a name

A quantity that has a value at a moment (temperature, humidity, pressure, wind, cloud cover, irradiance, soil
moisture ...) says in its name which statistic the number is, and the rule is the same for all of them:

| name | what the number is | example |
| --- | --- | --- |
| no word | a reading at one moment, or a source that states no statistic | `temperature_air_2m`, `wind_speed` |
| `_mean` | the mean of the row's own interval (the hour of an hourly row, the day of a daily one), as the source states it | `temperature_air_mean_2m`, `wind_speed_mean` |
| `_mean_last_10min` | the mean of a window shorter than the interval, stated by the source | `wind_speed_mean_last_10min` |
| `_max`, `_min` | the largest or smallest value of the interval | `temperature_air_max_2m`, `wind_gust_max` |
| a statistic after the whole name | a statistic of the daily statistics | `temperature_air_max_2m_mean` |
| `_sum` | the sum of the daily values of the period, of a quantity that is a reading at one moment: a sum with a unit of its own (cm times days), no total by nature | `snow_depth_sum` |
| `_net` | the balance of a downward and an upward flux, positive downward into the surface: no incoming radiation | `radiation_short_wave_net_last_3h`, `radiation_long_wave_net_last_3h` |
| a part of the day after the extreme | the extreme within 30 minutes or within the night, where the plain `_max` or `_min` is that of the whole interval | `precipitation_amount_max_30min`, `temperature_air_min_0_05m_night` |

The statistic comes straight after the quantity and before the height, depth or ground cover
(`temperature_soil_mean_loamy_sand_0_05m`), and before a window (`temperature_air_mean_2m_last_24h`).

<details>
<summary>The rest of the rule</summary>

A total over the interval (`precipitation_amount`, `sunshine_duration`, `radiation_global`) carries no word: it is a
total by nature. A source that says nothing about the statistic keeps the plain name, so a plain name never claims a
mean the source does not state. `tests/metadata/test_mean_names.py` holds the rule to the source's own description and
field name.

The rule was applied to temperature first (GH-2651, GH-2657) and to the other quantities with GH-3151; the renames of
that change are listed under [Renamed parameters](#renamed-parameters).

A source states a mean in its own words or in its own field name (`*_mittel`, `średni*`, `*media`, `avg`).

A plain name says nothing about the statistic, so a provider may state it for a row where its source does (GH-3134).
`instant` is a single reading, not a statistic over a window: a mean over at most 5 minutes counts as one, as the
1-minute means of FMI, KNMI and DWD's urban stations do (GH-2660).

The description of the row says when the reading was taken (at 06:00 UTC, at midday), and the `timestamp_position` of
the dataset, where it is `instant`, that it is at the timestamp. A row whose source states nothing, or only where the
timestamp sits (a forecast step, a report time), declares none (null: not stated).

A name that states a statistic (`_mean`, `_max`, `count_`) cannot be overridden by a provider.

A name that was renamed is refused with the new name in the message (`'wind_speed' was renamed to
'wind_speed_mean' in this dataset`), and the plain name stays where the source states no mean. The old names of a
request, of the `parameter` column, of the wide column names and of `Options(estimate_radius=...)` are the
ones to change: a distance given for `wind_speed` applies to the rows that are still plain `wind_speed` and not to
`wind_speed_mean`.

</details>

### Aggregation and timestamp position in the answers

`coverage` gives every parameter an `aggregation` and a `timestamp_position`, and the `metadata` block of every answer
that has one gives them in `metadata.parameters` (with `with_metadata`); `glossary` gives the `aggregation` of the name
only, since it knows no dataset, and `coverage` has the one of each provider.

<details>
<summary>How an answer says it</summary>

Both are always there, and **`null` means the source does not state it**: not a reading, not a mean. The `aggregation`
is the name's value where the name states a statistic, else what the provider declares for the row, and says alone what
the value is. The `timestamp_position` says where the timestamp sits in the row's interval, whatever the value is.

```{aggregation-definitions}
```

```{timestamp-position-definitions}
```

The position of a parameter is its own where its dataset's parameters differ, else its dataset's; it is read from
[Time reference](time_reference.md), which keeps the evidence. The two sets are closed from 1.0.0: a member is not added
to either after that. The definitions above are the ones of the code, rendered at the docs build.

</details>

## Renamed parameters

Names were changed before 1.0 to say what the source's number is, mostly its statistic. A name is renamed only in the
datasets where that applies; a request for the old name there is refused with the new one named, unless it is the
source's own name, which still works and comes back under the new one (NWS's `visibility`, the Met Office's
`wind_speed` and `wind_direction`). The tables start at 0.160.0; for an earlier name, the error of a request names the
new one.

<details>
<summary>Wind</summary>

| old name | new name | since |
| --- | --- | --- |
| `wind_direction` | `wind_direction_mean` | 0.160.0, 0.165.0 |
| `wind_direction` | `wind_direction_mean_last_10min` | 0.160.0 |
| `wind_direction_last_10min` | `wind_direction_mean_last_10min` | 0.160.0 |
| `wind_direction_last_2min` | `wind_direction_mean_last_2min` | 0.160.0 |
| `wind_force_beaufort` | `wind_force_beaufort_mean` | 0.160.0 |
| `wind_gust_max` | `wind_speed_max` | 0.166.0, CHMI daily; taken back in 0.207.0 |
| `wind_speed` | `wind_speed_mean` | 0.160.0, 0.165.0 |
| `wind_speed` | `wind_speed_mean_last_10min` | 0.160.0 |
| `wind_speed_last_10min` | `wind_speed_mean_last_10min` | 0.160.0 |
| `wind_speed_last_2min` | `wind_speed_mean_last_2min` | 0.160.0 |
| `wind_speed_max` | `wind_gust_max` | 0.207.0, CHMI daily |

</details>

<details>
<summary>Humidity, pressure, cloud cover and visibility</summary>

| old name | new name | since |
| --- | --- | --- |
| `cloud_cover_total` | `cloud_cover_total_mean` | 0.160.0 |
| `cloud_cover_total_midnight_to_midnight` | `cloud_cover_total_mean_midnight_to_midnight` | 0.160.0 |
| `cloud_cover_total_midnight_to_midnight_manual` | `cloud_cover_total_mean_midnight_to_midnight_manual` | 0.160.0 |
| `cloud_cover_total_sunrise_to_sunset` | `cloud_cover_total_mean_sunrise_to_sunset` | 0.160.0 |
| `cloud_cover_total_sunrise_to_sunset_manual` | `cloud_cover_total_mean_sunrise_to_sunset_manual` | 0.160.0 |
| `error_absolute_pressure_air_site` | `error_absolute_pressure_air_sea_level` | 0.206.0 |
| `humidity_relative` | `humidity_relative_mean` | 0.160.0, 0.164.0 |
| `humidity_relative_mean` | `humidity_relative` | 0.164.0 |
| `pressure_air_sea_level` | `pressure_air_sea_level_mean` | 0.160.0, 0.164.0, 0.186.0 |
| `pressure_air_site` | `pressure_air_site_mean` | 0.160.0, 0.165.0 |
| `pressure_vapor` | `pressure_vapor_mean` | 0.160.0 |
| `visibility` | `visibility_mean` | 0.160.0 |
| `visibility` | `visibility_mean_last_10min` | 0.186.0 |

</details>

<details>
<summary>Radiation</summary>

| old name | new name | since |
| --- | --- | --- |
| `radiation_global_intensity` | `radiation_global_intensity_mean` | 0.160.0, 0.165.0, 0.186.0 |
| `radiation_global_last_3h` | `radiation_short_wave_net_last_3h` | 0.163.0 |
| `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` | 0.160.0 |
| `radiation_sky_long_wave_last_3h` | `radiation_long_wave_net_last_3h` | 0.163.0 |
| `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` | 0.160.0, 0.165.0, 0.186.0 |
| `radiation_sky_short_wave_direct` | `radiation_sky_short_wave_direct_perpendicular` | 0.173.0 |
| `radiation_sky_short_wave_direct_intensity` | `radiation_sky_short_wave_direct_perpendicular_intensity_mean` | 0.169.0 (`_mean` since 0.186.0) |
| `radiation_sky_short_wave_direct_perpendicular_intensity` | `radiation_sky_short_wave_direct_perpendicular_intensity_mean` | 0.186.0 |

</details>

<details>
<summary>Temperature, soil moisture, evaporation, precipitation, snow and road condition</summary>

| old name | new name | since |
| --- | --- | --- |
| `evaporation_amount_winter_wheat_<soil>` | `evaporation_amount_winter_cereals_<soil>` | 0.166.0 |
| `precipitation_amount_max` | `precipitation_amount_max_30min` | 0.163.0 |
| `precipitation_intensity` | `precipitation_intensity_mean` | 0.160.0 |
| `road_surface_condition` | `road_surface_condition_forecast` | 0.166.0 |
| `snow_depth` | `snow_depth_mean` | 0.160.0, 0.165.0 |
| `snow_depth` | `snow_depth_sum` | 0.163.0 |
| `soil_moisture_corn_loamy_silt_00cm_60cm` | `soil_moisture_mean_corn_loamy_silt_00cm_60cm` | 0.160.0 |
| `soil_moisture_corn_sand_00cm_60cm` | `soil_moisture_mean_corn_sand_00cm_60cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_00cm_10cm` | `soil_moisture_mean_grass_loamy_silt_00cm_10cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_00cm_60cm` | `soil_moisture_mean_grass_loamy_silt_00cm_60cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_10cm_20cm` | `soil_moisture_mean_grass_loamy_silt_10cm_20cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_20cm_30cm` | `soil_moisture_mean_grass_loamy_silt_20cm_30cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_30cm_40cm` | `soil_moisture_mean_grass_loamy_silt_30cm_40cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_40cm_50cm` | `soil_moisture_mean_grass_loamy_silt_40cm_50cm` | 0.160.0 |
| `soil_moisture_grass_loamy_silt_50cm_60cm` | `soil_moisture_mean_grass_loamy_silt_50cm_60cm` | 0.160.0 |
| `soil_moisture_grass_sand_00cm_60cm` | `soil_moisture_mean_grass_sand_00cm_60cm` | 0.160.0 |
| `soil_moisture_mean_winter_wheat_<soil>_00cm_60cm` | `soil_moisture_mean_winter_cereals_<soil>_00cm_60cm` | 0.166.0 |
| `soil_moisture_winter_wheat_<soil>_00cm_60cm` | `soil_moisture_winter_cereals_<soil>_00cm_60cm` | 0.166.0 |
| `soil_moisture_winter_wheat_loamy_silt_00cm_60cm` | `soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm` | 0.160.0 (`winter_cereals` since 0.166.0) |
| `soil_moisture_winter_wheat_sand_00cm_60cm` | `soil_moisture_mean_winter_cereals_sand_00cm_60cm` | 0.160.0 (`winter_cereals` since 0.166.0) |
| `temperature_air_2m` | `temperature_air` | 0.164.0, 0.166.0 |
| `temperature_air_mean_0_1m` | `temperature_air_0_1m` | 0.196.0 |
| `temperature_air_min_0_05m` | `temperature_air_min_0_05m_night` | 0.163.0 |
| `temperature_dew_point_2m` | `temperature_dew_point` | 0.164.0, 0.166.0 |

</details>

<details>
<summary>Why each was renamed, and in which datasets</summary>

### Renamed for the rule

#### Wind

<details>
<summary>The rows by network, resolution and dataset (<code>field</code> is the source's own name)</summary>

| network | resolution/dataset | field | old name | new name |
| --- | --- | --- | --- | --- |
| aemet/observation | daily/data | `velmedia` | `wind_speed` | `wind_speed_mean` |
| aemet/observation | hourly/data | `dv` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| aemet/observation | hourly/data | `vv` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| chmi/observation | daily/data | `F` | `wind_speed` | `wind_speed_mean` |
| dmi/observation | annual/data | `mean_wind_dir` | `wind_direction` | `wind_direction_mean` |
| dmi/observation | annual/data | `mean_wind_speed` | `wind_speed` | `wind_speed_mean` |
| dmi/observation | daily/data | `mean_wind_dir` | `wind_direction` | `wind_direction_mean` |
| dmi/observation | daily/data | `mean_wind_speed` | `wind_speed` | `wind_speed_mean` |
| dmi/observation | hourly/data | `mean_wind_dir` | `wind_direction` | `wind_direction_mean` |
| dmi/observation | hourly/data | `mean_wind_speed` | `wind_speed` | `wind_speed_mean` |
| dmi/observation | monthly/data | `mean_wind_dir` | `wind_direction` | `wind_direction_mean` |
| dmi/observation | monthly/data | `mean_wind_speed` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | 10_minutes/urban_wind | `dd_st_10` | `wind_direction` | `wind_direction_mean` |
| dwd/observation | 10_minutes/urban_wind | `ff_st_10` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | 10_minutes/wind | `dd_10` | `wind_direction` | `wind_direction_mean` |
| dwd/observation | 10_minutes/wind | `ff_10` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | daily/climate_summary | `fm` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | hourly/urban_wind | `windrichtung` | `wind_direction` | `wind_direction_mean` |
| dwd/observation | hourly/urban_wind | `windgeschwindigkeit` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | hourly/wind | `d` | `wind_direction` | `wind_direction_mean` |
| dwd/observation | hourly/wind | `f` | `wind_speed` | `wind_speed_mean` |
| dwd/observation | hourly/wind_synoptic | `ff` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| dwd/poi | hourly/data | `mean_wind_direction_during_last_10 min_at_10_meters_above_ground` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| dwd/poi | hourly/data | `mean_wind_speed_during last_10_min_at_10_meters_above_ground` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| eccc/observation | hourly/data | `wind_direction` | `wind_direction_last_2min` | `wind_direction_mean_last_2min` |
| fmi/observation | hourly/data | `wd_10min` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| fmi/observation | hourly/data | `ws_10min` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| geosphere/observation | daily/data | `vv_mittel` | `wind_speed` | `wind_speed_mean` |
| geosphere/observation | monthly/data | `vv_mittel` | `wind_speed` | `wind_speed_mean` |
| imgw/meteorology | daily/climate | `średnia dobowa prędkość wiatru` | `wind_speed` | `wind_speed_mean` |
| imgw/meteorology | daily/synop | `średnia dobowa prędkość wiatru` | `wind_speed` | `wind_speed_mean` |
| imgw/meteorology | monthly/climate | `średnia miesięczna prędkość wiatru` | `wind_speed` | `wind_speed_mean` |
| imgw/meteorology | monthly/synop | `średnia miesięczna prędkość wiatru` | `wind_speed` | `wind_speed_mean` |
| knmi/observation | 10_minutes/data | `dd` | `wind_direction` | `wind_direction_mean` |
| knmi/observation | 10_minutes/data | `ff` | `wind_speed` | `wind_speed_mean` |
| knmi/observation | daily/data | `FG` | `wind_speed` | `wind_speed_mean` |
| knmi/observation | hourly/data | `DD` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| knmi/observation | hourly/data | `FH` | `wind_speed` | `wind_speed_mean` |
| meteofrance/observation | daily/core | `FFM` | `wind_speed` | `wind_speed_mean` |
| meteofrance/observation | hourly/core | `DD` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| meteofrance/observation | hourly/core | `FF` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| meteofrance/observation | monthly/data | `FFM` | `wind_speed` | `wind_speed_mean` |
| meteofrance/synop | subdaily/data | `dd` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| meteofrance/synop | subdaily/data | `ff` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| meteoswiss/observation | 10_minutes/data | `dkl010z0` | `wind_direction` | `wind_direction_mean` |
| meteoswiss/observation | 10_minutes/data | `fkl010z0` | `wind_speed` | `wind_speed_mean` |
| meteoswiss/observation | annual/data | `fkl010y0` | `wind_speed` | `wind_speed_mean` |
| meteoswiss/observation | daily/data | `dkl010d0` | `wind_direction` | `wind_direction_mean` |
| meteoswiss/observation | daily/data | `fkl010d0` | `wind_speed` | `wind_speed_mean` |
| meteoswiss/observation | hourly/data | `dkl010h0` | `wind_direction` | `wind_direction_mean` |
| meteoswiss/observation | hourly/data | `fkl010h0` | `wind_speed` | `wind_speed_mean` |
| meteoswiss/observation | monthly/data | `fkl010m0` | `wind_speed` | `wind_speed_mean` |
| metno/frost | daily/data | `mean(wind_speed P1D)` | `wind_speed` | `wind_speed_mean` |
| metno/frost | hourly/data | `wind_from_direction` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| metno/frost | hourly/data | `wind_speed` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |
| metno/frost | monthly/data | `mean(wind_speed P1M)` | `wind_speed` | `wind_speed_mean` |
| metoffice/observation | hourly/weather | `wind_direction` | `wind_direction` | `wind_direction_mean_last_10min` |
| metoffice/observation | hourly/weather | `wind_speed` | `wind_speed` | `wind_speed_mean_last_10min` |
| metoffice/observation | hourly/wind | `mean_wind_dir` | `wind_direction` | `wind_direction_mean` |
| metoffice/observation | hourly/wind | `mean_wind_speed` | `wind_speed` | `wind_speed_mean` |
| noaa/ghcn | daily/data | `awnd` | `wind_speed` | `wind_speed_mean` |
| nws/observation | hourly/data | `winddirection` | `wind_direction_last_2min` | `wind_direction_mean_last_2min` |
| nws/observation | hourly/data | `windspeed` | `wind_speed_last_2min` | `wind_speed_mean_last_2min` |
| smhi/observation | 1_minute/data | `48` | `wind_direction` | `wind_direction_mean` |
| smhi/observation | 1_minute/data | `47` | `wind_speed` | `wind_speed_mean` |
| smhi/observation | hourly/data | `3` | `wind_direction_last_10min` | `wind_direction_mean_last_10min` |
| smhi/observation | hourly/data | `4` | `wind_speed_last_10min` | `wind_speed_mean_last_10min` |

</details>

#### Humidity, pressure, cloud cover and visibility

<details>
<summary>The rows by network, resolution and dataset (<code>field</code> is the source's own name)</summary>

| network | resolution/dataset | field | old name | new name |
| --- | --- | --- | --- | --- |
| aemet/observation | daily/data | `hrmedia` | `humidity_relative` | `humidity_relative_mean` |
| aemet/observation | monthly/data | `hr` | `humidity_relative` | `humidity_relative_mean` |
| chmi/observation | daily/data | `H` | `humidity_relative` | `humidity_relative_mean` |
| chmi/observation | daily/data | `P` | `pressure_air_site` | `pressure_air_site_mean` |
| dmi/observation | annual/data | `mean_relative_hum` | `humidity_relative` | `humidity_relative_mean` |
| dmi/observation | annual/data | `mean_pressure` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| dmi/observation | daily/data | `mean_relative_hum` | `humidity_relative` | `humidity_relative_mean` |
| dmi/observation | daily/data | `mean_pressure` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| dmi/observation | hourly/data | `mean_relative_hum` | `humidity_relative` | `humidity_relative_mean` |
| dmi/observation | hourly/data | `mean_pressure` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| dmi/observation | monthly/data | `mean_relative_hum` | `humidity_relative` | `humidity_relative_mean` |
| dmi/observation | monthly/data | `mean_pressure` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| dwd/observation | annual/climate_summary | `ja_n` | `cloud_cover_total` | `cloud_cover_total_mean` |
| dwd/observation | daily/climate_summary | `nm` | `cloud_cover_total` | `cloud_cover_total_mean` |
| dwd/observation | daily/climate_summary | `upm` | `humidity_relative` | `humidity_relative_mean` |
| dwd/observation | daily/climate_summary | `pm` | `pressure_air_site` | `pressure_air_site_mean` |
| dwd/observation | daily/climate_summary | `vpm` | `pressure_vapor` | `pressure_vapor_mean` |
| dwd/observation | monthly/climate_summary | `mo_n` | `cloud_cover_total` | `cloud_cover_total_mean` |
| geosphere/observation | daily/data | `bewm_mittel` | `cloud_cover_total` | `cloud_cover_total_mean` |
| geosphere/observation | daily/data | `rf_mittel` | `humidity_relative` | `humidity_relative_mean` |
| geosphere/observation | daily/data | `p_mittel` | `pressure_air_site` | `pressure_air_site_mean` |
| geosphere/observation | daily/data | `dampf_mittel` | `pressure_vapor` | `pressure_vapor_mean` |
| geosphere/observation | monthly/data | `bewm_mittel` | `cloud_cover_total` | `cloud_cover_total_mean` |
| geosphere/observation | monthly/data | `rf_mittel` | `humidity_relative` | `humidity_relative_mean` |
| geosphere/observation | monthly/data | `dampf_mittel` | `pressure_vapor` | `pressure_vapor_mean` |
| imgw/meteorology | daily/climate | `średnie dobowe zachmurzenie ogólne` | `cloud_cover_total` | `cloud_cover_total_mean` |
| imgw/meteorology | daily/climate | `średnia dobowa wilgotność względna` | `humidity_relative` | `humidity_relative_mean` |
| imgw/meteorology | daily/synop | `średnie dobowe zachmurzenie ogólne` | `cloud_cover_total` | `cloud_cover_total_mean` |
| imgw/meteorology | daily/synop | `średnia dobowa wilgotność względna` | `humidity_relative` | `humidity_relative_mean` |
| imgw/meteorology | daily/synop | `średnie dobowe ciśnienie na pozimie morza` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| imgw/meteorology | daily/synop | `średnia dobowe ciśnienie na poziomie stacji` | `pressure_air_site` | `pressure_air_site_mean` |
| imgw/meteorology | daily/synop | `średnia dobowe ciśnienie pary wodnej` | `pressure_vapor` | `pressure_vapor_mean` |
| imgw/meteorology | monthly/climate | `średnie miesięczne zachmurzenie ogólne` | `cloud_cover_total` | `cloud_cover_total_mean` |
| imgw/meteorology | monthly/climate | `średnia miesięczna wilgotność względna` | `humidity_relative` | `humidity_relative_mean` |
| imgw/meteorology | monthly/synop | `średnie miesięczne zachmurzenie ogólne` | `cloud_cover_total` | `cloud_cover_total_mean` |
| imgw/meteorology | monthly/synop | `średnia miesięczna wilgotność względna` | `humidity_relative` | `humidity_relative_mean` |
| imgw/meteorology | monthly/synop | `średnie miesięczne ciśnienie na pozimie morza` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| imgw/meteorology | monthly/synop | `średnie miesięczne ciśnienie na poziomie stacji` | `pressure_air_site` | `pressure_air_site_mean` |
| imgw/meteorology | monthly/synop | `średnie miesięczne ciśnienie pary wodnej` | `pressure_vapor` | `pressure_vapor_mean` |
| knmi/observation | 10_minutes/data | `vv` | `visibility` | `visibility_mean` |
| knmi/observation | daily/data | `NG` | `cloud_cover_total` | `cloud_cover_total_mean` |
| knmi/observation | daily/data | `UG` | `humidity_relative` | `humidity_relative_mean` |
| knmi/observation | daily/data | `PG` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteofrance/observation | daily/others | `UM` | `humidity_relative` | `humidity_relative_mean` |
| meteofrance/observation | daily/others | `PMERM` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteofrance/observation | daily/others | `TSVM` | `pressure_vapor` | `pressure_vapor_mean` |
| meteofrance/observation | monthly/data | `UMM` | `humidity_relative` | `humidity_relative_mean` |
| meteofrance/observation | monthly/data | `PMERM` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteofrance/observation | monthly/data | `TSVM` | `pressure_vapor` | `pressure_vapor_mean` |
| meteoswiss/observation | annual/data | `ure200y0` | `humidity_relative` | `humidity_relative_mean` |
| meteoswiss/observation | annual/data | `pp0qffy0` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteoswiss/observation | annual/data | `prestay0` | `pressure_air_site` | `pressure_air_site_mean` |
| meteoswiss/observation | annual/data | `pva200y0` | `pressure_vapor` | `pressure_vapor_mean` |
| meteoswiss/observation | daily/data | `ure200d0` | `humidity_relative` | `humidity_relative_mean` |
| meteoswiss/observation | daily/data | `pp0qffd0` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteoswiss/observation | daily/data | `prestad0` | `pressure_air_site` | `pressure_air_site_mean` |
| meteoswiss/observation | daily/data | `pva200d0` | `pressure_vapor` | `pressure_vapor_mean` |
| meteoswiss/observation | hourly/data | `ure200h0` | `humidity_relative` | `humidity_relative_mean` |
| meteoswiss/observation | hourly/data | `pp0qffh0` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteoswiss/observation | hourly/data | `prestah0` | `pressure_air_site` | `pressure_air_site_mean` |
| meteoswiss/observation | hourly/data | `pva200h0` | `pressure_vapor` | `pressure_vapor_mean` |
| meteoswiss/observation | monthly/data | `ure200m0` | `humidity_relative` | `humidity_relative_mean` |
| meteoswiss/observation | monthly/data | `pp0qffm0` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| meteoswiss/observation | monthly/data | `prestam0` | `pressure_air_site` | `pressure_air_site_mean` |
| meteoswiss/observation | monthly/data | `pva200m0` | `pressure_vapor` | `pressure_vapor_mean` |
| metno/frost | annual/data | `mean(cloud_area_fraction P1Y)` | `cloud_cover_total` | `cloud_cover_total_mean` |
| metno/frost | daily/data | `mean(relative_humidity P1D)` | `humidity_relative` | `humidity_relative_mean` |
| metno/frost | daily/data | `mean(air_pressure_at_sea_level P1D)` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| metno/frost | daily/data | `mean(surface_air_pressure P1D)` | `pressure_air_site` | `pressure_air_site_mean` |
| metno/frost | monthly/data | `mean(cloud_area_fraction P1M)` | `cloud_cover_total` | `cloud_cover_total_mean` |
| metno/frost | monthly/data | `mean(relative_humidity P1M)` | `humidity_relative` | `humidity_relative_mean` |
| metno/frost | monthly/data | `mean(air_pressure_at_sea_level P1M)` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` |
| metno/frost | monthly/data | `mean(surface_air_pressure P1M)` | `pressure_air_site` | `pressure_air_site_mean` |
| noaa/ghcn | daily/data | `acmc` | `cloud_cover_total_midnight_to_midnight` | `cloud_cover_total_mean_midnight_to_midnight` |
| noaa/ghcn | daily/data | `acmh` | `cloud_cover_total_midnight_to_midnight_manual` | `cloud_cover_total_mean_midnight_to_midnight_manual` |
| noaa/ghcn | daily/data | `acsc` | `cloud_cover_total_sunrise_to_sunset` | `cloud_cover_total_mean_sunrise_to_sunset` |
| noaa/ghcn | daily/data | `acsh` | `cloud_cover_total_sunrise_to_sunset_manual` | `cloud_cover_total_mean_sunrise_to_sunset_manual` |
| rmi/observation | 10_minutes/data | `humidity_rel_shelter_avg` | `humidity_relative` | `humidity_relative_mean` |
| rmi/observation | daily/data | `humidity_rel_shelter_avg` | `humidity_relative` | `humidity_relative_mean` |
| rmi/observation | hourly/data | `humidity_rel_shelter_avg` | `humidity_relative` | `humidity_relative_mean` |
| smhi/observation | 1_minute/data | `51` | `visibility` | `visibility_mean` |

</details>

#### Irradiance, soil moisture, snow depth, precipitation intensity and Beaufort

<details>
<summary>The rows by network, resolution and dataset (<code>field</code> is the source's own name)</summary>

| network | resolution/dataset | field | old name | new name |
| --- | --- | --- | --- | --- |
| dwd/derived | monthly/soil | `mittel von bfml_ag` | `soil_moisture_corn_loamy_silt_00cm_60cm` | `soil_moisture_mean_corn_loamy_silt_00cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfms_ag` | `soil_moisture_corn_sand_00cm_60cm` | `soil_moisture_mean_corn_sand_00cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfgl01_ag` | `soil_moisture_grass_loamy_silt_00cm_10cm` | `soil_moisture_mean_grass_loamy_silt_00cm_10cm` |
| dwd/derived | monthly/soil | `mittel von bfgl_ag` | `soil_moisture_grass_loamy_silt_00cm_60cm` | `soil_moisture_mean_grass_loamy_silt_00cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfgl02_ag` | `soil_moisture_grass_loamy_silt_10cm_20cm` | `soil_moisture_mean_grass_loamy_silt_10cm_20cm` |
| dwd/derived | monthly/soil | `mittel von bfgl03_ag` | `soil_moisture_grass_loamy_silt_20cm_30cm` | `soil_moisture_mean_grass_loamy_silt_20cm_30cm` |
| dwd/derived | monthly/soil | `mittel von bfgl04_ag` | `soil_moisture_grass_loamy_silt_30cm_40cm` | `soil_moisture_mean_grass_loamy_silt_30cm_40cm` |
| dwd/derived | monthly/soil | `mittel von bfgl05_ag` | `soil_moisture_grass_loamy_silt_40cm_50cm` | `soil_moisture_mean_grass_loamy_silt_40cm_50cm` |
| dwd/derived | monthly/soil | `mittel von bfgl06_ag` | `soil_moisture_grass_loamy_silt_50cm_60cm` | `soil_moisture_mean_grass_loamy_silt_50cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfgs_ag` | `soil_moisture_grass_sand_00cm_60cm` | `soil_moisture_mean_grass_sand_00cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfwl_ag` | `soil_moisture_winter_wheat_loamy_silt_00cm_60cm` | `soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm` |
| dwd/derived | monthly/soil | `mittel von bfws_ag` | `soil_moisture_winter_wheat_sand_00cm_60cm` | `soil_moisture_mean_winter_cereals_sand_00cm_60cm` |
| dwd/observation | annual/climate_summary | `ja_fk` | `wind_force_beaufort` | `wind_force_beaufort_mean` |
| dwd/observation | monthly/climate_summary | `mo_fk` | `wind_force_beaufort` | `wind_force_beaufort_mean` |
| knmi/observation | 10_minutes/data | `rg` | `precipitation_intensity` | `precipitation_intensity_mean` |
| knmi/observation | 10_minutes/data | `qg` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | 10_minutes/data | `gre000z0` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | 10_minutes/data | `oli000z0` | `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` |
| meteoswiss/observation | 10_minutes/data | `ods000z0` | `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` |
| meteoswiss/observation | annual/data | `gre000y0` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | annual/data | `oli000y0` | `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` |
| meteoswiss/observation | daily/data | `gre000d0` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | daily/data | `oli000d0` | `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` |
| meteoswiss/observation | daily/data | `ods000d0` | `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` |
| meteoswiss/observation | hourly/data | `gre000h0` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | hourly/data | `oli000h0` | `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` |
| meteoswiss/observation | hourly/data | `ods000h0` | `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` |
| meteoswiss/observation | monthly/data | `gre000m0` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| meteoswiss/observation | monthly/data | `oli000m0` | `radiation_sky_long_wave_intensity` | `radiation_sky_long_wave_intensity_mean` |
| metno/frost | daily/data | `mean(surface_downwelling_shortwave_flux_in_air P1D)` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| metno/frost | hourly/data | `mean(surface_downwelling_shortwave_flux_in_air PT1H)` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| metno/frost | monthly/data | `mean(surface_snow_thickness P1M)` | `snow_depth` | `snow_depth_mean` |
| rmi/observation | 10_minutes/data | `short_wave_from_sky_avg` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| rmi/observation | daily/data | `short_wave_from_sky_avg` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| rmi/observation | hourly/data | `short_wave_from_sky_avg` | `radiation_global_intensity` | `radiation_global_intensity_mean` |

</details>

#### DWD POI and NWS: a mean the source gives in other words

Two sources state a mean without the word, and had kept the plain name (GH-3134, 0.186.0):

- DWD POI's three irradiances of the preceding hour, `global_radiation_last_hour` ("Globalstrahlung (letzte Stunde)"),
  `diffuse_solar_radiation_last_hour` ("Diffuse Strahlung (letzte Stunde)") and `direct_solar_radiation_last_hour`
  ("Direkte Strahlung (letzte Stunde)"), in W/m2.

  DWD gives the energy of the hour (J/cm2 in the 10-minute data) and the column is that energy over the 3600 s of the
  hour: the global and the diffuse one equal the 10-minute J/cm2 of the hour times 10000 over 3600 within 0.9 W/m2 at
  250 of 250 hourly values of 10 stations.

  An energy over the seconds of the hour is the hour's mean power, so the three take `_mean` like every other irradiance
  of a stated mean. DWD itself does not use the word.

- NWS's `visibility`: the ASOS User's Guide, 4.2.2, "ASOS computes a running 10-minute harmonic mean once per minute"
  of the 1-minute visibilities. It is a mean over a window shorter than the hourly row, so it keeps the window
  (`_mean_last_10min`) as the wind of the same dataset does, and the plain `visibility` stays where a source states
  no statistic.

| network | resolution/dataset | field | old name | new name |
| --- | --- | --- | --- | --- |
| dwd/poi | hourly/data | `global_radiation_last_hour` | `radiation_global_intensity` | `radiation_global_intensity_mean` |
| dwd/poi | hourly/data | `diffuse_solar_radiation_last_hour` | `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` |
| dwd/poi | hourly/data | `direct_solar_radiation_last_hour` | `radiation_sky_short_wave_direct_perpendicular_intensity` | `radiation_sky_short_wave_direct_perpendicular_intensity_mean` |
| nws/observation | hourly/data | `visibility` | `visibility` | `visibility_mean_last_10min` |

Values and units are unchanged. A request for an old POI name is refused with the new one named. `visibility` is also
the field name of the NWS API, so a request for it still selects the row, and the values come back under the new name.

### Renamed for what the number is

GH-2614 asked of each row whether its name says what the source's number is, and not only its statistic.

Four names did not, and then more (below). A name that is no longer declared by a dataset is refused with the new one
named, as above, and a dataset that keeps the old name for another row (`snow_depth` of the daily DWD rows,
`precipitation_amount_max` of the monthly and annual DMI rows) still answers to it there.

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| dwd/dmo | hourly/icon | `rads3` | `radiation_global_last_3h` | `radiation_short_wave_net_last_3h` | DWD: "Short wave radiation balance during the last 3 hours" |
| dwd/dmo | hourly/icon | `radl3` | `radiation_sky_long_wave_last_3h` | `radiation_long_wave_net_last_3h` | DWD: "Long wave radiation balance during the last 3 hours" |
| dwd/observation | monthly/precipitation_more | `mo_sh_s` | `snow_depth` | `snow_depth_sum` | the monthly sum of the daily snow depths, in cm times days |
| dwd/observation | annual/precipitation_more | `ja_sh_s` | `snow_depth` | `snow_depth_sum` | the annual sum of the daily snow depths |
| geosphere/observation | daily/data | `tsmin` | `temperature_air_min_0_05m` | `temperature_air_min_0_05m_night` | Geosphere: "Lufttemperatur 5cm Nachtminimum (18 UTC Vortag bis 6 UTC)" |
| dmi/observation | daily/data | `max_precip_30m` | `precipitation_amount_max` | `precipitation_amount_max_30min` | the largest 30 minutes of the day, counted from 23:31 local time of the previous day |

The two DMO names are net balances, positive downward into the surface.

Read off the 3-hourly ICON run of 2026-10-20 00 UTC (5,894 stations): `RadS3` is 0.87 of the global radiation `Rad3h` at
the median where that is above 50 J/cm² (never more than 0.95), which is the share the surface absorbs, and 99.7 % of
the 182,714 values of `RadL3` are negative, down to -3,573 kJ/m², because the surface emits more long-wave radiation
than the sky returns.

The unit of each stays as it was declared, `rads3` in J/cm² and `radl3` in kJ/m², which differ inside one file; with the
default unit targets both come back in MJ/m². The 10-minute and hourly `tsmin` of Geosphere stay
`temperature_air_min_0_05m`: they are the minimum of their interval.

#### The road stations and IPMA

Three more names say what the number is, and two of them take back a statistic (0.164.0, GH-2614).

The road temperatures lose a height the source never gave, and a plain name stands for a source that states none.

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| dwd/road | 15_minutes/data | `airTemperature` | `temperature_air_2m` | `temperature_air` | BUFR 0 12 101, the sensor height 0 07 032 before it reads 4.0, 4.05 or 5.0 m by station group and none in four |
| dwd/road | 15_minutes/data | `dewpointTemperature` | `temperature_dew_point_2m` | `temperature_dew_point` | BUFR 0 12 103, the same sensor height |
| dwd/road | 15_minutes/data | `relativeHumidity` | `humidity_relative_mean` | `humidity_relative` | BUFR 0 13 003 with no time significance or period before it in any station group: a reading |
| ipma/observation | hourly/data | `humidade` | `humidity_relative` | `humidity_relative_mean` | IPMA: "humidade relativa do ar registada a 1.5 metros de altura, média da hora" |
| ipma/observation | hourly/data | `pressao` | `pressure_air_sea_level` | `pressure_air_sea_level_mean` | IPMA: "pressão atmosférica, reduzida ao nível médio do mar (NMM), média da hora" |

No station group of the road messages states 2 m (read 2026-10-21), and `temperature_air_2m` stays the name of the
screen height. The height is in the provider's description of the two fields, not in the name, and the 0.139.0 names
`temperature_air_mean_2m` and `temperature_dew_point_mean_2m` of the road dataset are answered with the new ones.

The road humidity was `humidity_relative_mean` from 0.160.0 (GH-3151, one of the 27 rows of that rename from `humidity_relative`, now 26): its
description said "mean humidity", the BUFR template states none. Every other dataset keeps the old names for its own
rows.

#### Geosphere: nine means that kept the plain name

The Geosphere descriptions of GH-3136 wrote the source's own words, and nine of them state a mean while their rows
carried the plain name of a reading (0.165.0, GH-2614).

The source is the German `description` of each parameter in `/v1/station/historical/<resource>/metadata` (read
2026-10-21). The `_mean` names are the ones the other providers' means have. The rows of the same fields that state no
mean keep their name (the hourly `p`, `sh`, `ddx` and `ffx`, the 10-minute `p`, `rf` and `ffx`, the daily `sh`).

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| geosphere/observation | 10_minutes/data | `cglo` | `radiation_global_intensity` | `radiation_global_intensity_mean` | "Globalstrahlung, kalibriert, Mittelwert" |
| geosphere/observation | 10_minutes/data | `chim` | `radiation_sky_short_wave_diffuse_intensity` | `radiation_sky_short_wave_diffuse_intensity_mean` | "Diffusstrahlung, nicht geprüft, kalibriert, Mittelwert" |
| geosphere/observation | 10_minutes/data | `dd` | `wind_direction` | `wind_direction_mean` | "Windrichtung [360°], vektorieller 10-Minuten-Mittelwert" |
| geosphere/observation | 10_minutes/data | `ff` | `wind_speed` | `wind_speed_mean` | "Windgeschwindigkeit in 10m Höhe, vektorieller 10-Minuten-Mittelwert" (`ffam`, the arithmetic one, is `wind_speed_arithmetic`) |
| geosphere/observation | 10_minutes/data | `sh` | `snow_depth` | `snow_depth_mean` | "Gesamtschneehöhe aus Schneepegelmessung, 10-Minuten-Mittelwert, Offset korrigiert" |
| geosphere/observation | hourly/data | `cglo` | `radiation_global_intensity` | `radiation_global_intensity_mean` | "Globalstrahlung, kalibrierter Stunden-Mittelwert" |
| geosphere/observation | hourly/data | `dd` | `wind_direction` | `wind_direction_mean` | "Windrichtung [360°], vektorieller Stunden-Mittelwert" |
| geosphere/observation | hourly/data | `ff` | `wind_speed` | `wind_speed_mean` | "Windgeschwindigkeit, vektorieller Stundenmittelwert" |
| geosphere/observation | monthly/data | `p` | `pressure_air_site` | `pressure_air_site_mean` | "Luftdruck, Monatsmittel der Terminwerte" (`pmax` and `pmin` are the extremes of the same values) |

Values and units are unchanged. A request for an old name in these datasets is refused with the new one named, and the
old names stay valid in the datasets whose source states no mean.

#### DWD SWSMOS and DWD derived: names that did not say what the source's number is

Nine names of two networks (DWD SWSMOS, DWD derived) were changed before 1.0 (0.166.0, GH-3263). Values and units are
unchanged, and a request for an old name is refused with the new one named.

- DWD's SWSMOS sheet (`swis_swsmos_beschreibung.pdf`) says "Lufttemperatur" and "Taupunkttemperatur" and states no
  height, so `_2m` was an assumption (MOSMIX's `TTT` is 2 m; SWSMOS's `TL` is not said to be). The 0.139.0 names
  `temperature_air_mean_2m` and `temperature_dew_point_mean_2m` are answered with the new ones too.

- The road condition of SWSMOS (`RC`, from the METRo road model) and that of the road stations (BUFR 0 20 241) are
  different code tables under what was one name: a caller reading `road_surface_condition` = 2 got "moist" from the one
  and "wet" from the other. The SWSMOS forecast is `road_surface_condition_forecast`; `dwd/road` keeps
  `road_surface_condition`.

  The two are different parameters in the glossary, and each description lists its own codes.

- The derived sheets of DWD say "Wintergetreide" ("winter cereals" in English) and no wheat.

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| dwd/swsmos | hourly/data | `TL` | `temperature_air_2m` | `temperature_air` | "Lufttemperatur" with no height stated |
| dwd/swsmos | hourly/data | `TD` | `temperature_dew_point_2m` | `temperature_dew_point` | "Taupunkttemperatur" with no height stated |
| dwd/swsmos | hourly/data | `RC` | `road_surface_condition` | `road_surface_condition_forecast` | "Straßenzustand": 1 dry, 2 moist, 3 snow, 4 hoar frost, 5 freezing wetness, 6 glaze ice |
| dwd/derived | daily/soil | `bfws_ag`, `bfwl_ag` | `soil_moisture_winter_wheat_<soil>_00cm_60cm` | `soil_moisture_winter_cereals_<soil>_00cm_60cm` | "Wintergetreide", `<soil>` is `sand` or `loamy_silt` |
| dwd/derived | daily/soil | `vrws_ag`, `vrwl_ag` | `evaporation_amount_winter_wheat_<soil>` | `evaporation_amount_winter_cereals_<soil>` | the same |
| dwd/derived | monthly/soil | `mittel von bfws_ag`, `mittel von bfwl_ag` | `soil_moisture_mean_winter_wheat_<soil>_00cm_60cm` | `soil_moisture_mean_winter_cereals_<soil>_00cm_60cm` | the same |
| dwd/derived | monthly/soil | `summe von vrws_ag`, `summe von vrwl_ag` | `evaporation_amount_winter_wheat_<soil>` | `evaporation_amount_winter_cereals_<soil>` | the same |

The `winter_wheat` of `dwd/phenology` (the plant of the phenological stations, and the `annual_winter_wheat` and
`immediate_winter_wheat` reporters) is a crop and keeps its name.

CHMI's daily `Fmax` ("Max rychlost", with `Dmax`, "Směr Fmax", its direction) was renamed from `wind_gust_max` to
`wind_speed_max` in 0.166.0 (GH-3264), because the source says "maximum speed" and nothing of a gust, and is
`wind_gust_max` again (GH-4863): the day's value equals the highest of the day's 10-minute `Fmax` readings on 14 of 14
days at Praha-Ruzyně and Brno-Tuřany (12 to 18 August 2025) and is 1.4 to 2.2 times the highest 10-minute mean
(`Fprum`), so it is the day's strongest gust.

The name `wind_speed_max` is refused in the dataset with that hint.

#### DWD POI: the direct radiation is the irradiance perpendicular to the sun's rays

POI's `direct_solar_radiation_last_hour` ("Direkte Strahlung (letzte Stunde)", W/m2) states no surface, and it is not
the component on a horizontal surface: the file of 2026-10-23 shows it above the global radiation of the same hour at
the French stations (07280 Dijon at 09 UTC on 2026-10-22: 603 against 297 W/m2; 07761 Ajaccio: 454 against 373), which a
part of the global radiation cannot be.

Multiplied by the sine of the sun's elevation (20 and 26 degrees on average over the hour) the direct radiation at Dijon and Ajaccio is 209 and 198 W/m2 and
stays below the global value in all six daytime reports of the two stations.

That is the direct normal irradiance, which WMO-No. 8 (chapter 7.2) has a pyrheliometer measure with its receiving
surface "normal to the solar direction". The name says so (0.169.0, GH-3263). The `_normal` of a name is a
climatological normal everywhere else (`sunshine_duration_normal`), so the perpendicular plane is spelt out.

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| dwd/poi | hourly/data | `direct_solar_radiation_last_hour` | `radiation_sky_short_wave_direct_intensity` | `radiation_sky_short_wave_direct_perpendicular_intensity_mean` (`..._intensity` until GH-3134) | "Direkte Strahlung (letzte Stunde)", W/m2, on a plane perpendicular to the sun's rays |

Values and units are unchanged, and a request for the old name is refused with the new one named. To get the component
on a horizontal surface, multiply the values by the cosine of the solar zenith angle.

#### Met Office: the direct radiation is the energy perpendicular to the sun's rays

The MIDAS table `RO` (the radiation observations of the Met Office, read 2026-10-23 at
`artefacts.ceda.ac.uk/badc_datadocs/ukmo-midas/RO_Table.html`, key-less) defines `direct_irad` as "the solar radiation
coming directly from the sun but not from the rest of the sky", "measured using a pyrheliometer, which is like a
pyranometer but with a tube attached to the front of the sensing element", mounted on a tracker, and adds: "The direct
irradiance figure (to complicate things) is however the value coming directly from the sun itself but measured at normal
incidence." Its unit is "Kjoules/ sq metre over the observation period", here the hour.

The global and the diffuse radiation of the same table are those "on a horizontal surface". So the number is the energy
of the hour on a plane perpendicular to the sun's rays, and no component on a horizontal surface. The name says so
(0.173.0, GH-3316). The table also says that MIDAS holds no direct radiation past December 1997 and that only 3 stations
ever reported it.

| network | resolution/dataset | field | old name | new name | what the number is |
| --- | --- | --- | --- | --- | --- |
| metoffice/observation | hourly/radiation | `direct_irad` | `radiation_sky_short_wave_direct` | `radiation_sky_short_wave_direct_perpendicular` | "Direct irradiation amount", kJ/m2 over the hour, on a plane perpendicular to the sun's rays |

Values and units are unchanged, and a request for the old name is refused with the new one named. For the component on a
horizontal surface, multiply the values by the cosine of the solar zenith angle at the middle of the hour; that is only
an approximation, as the sun moves during the hour (the same table warns that the diffuse radiation cannot be calculated
accurately from hourly direct and global figures).

</details>

## Glossary

The unit type is a property of the parameter itself and decides which unit values are returned in;
the unit a given provider publishes is listed per provider under [providers](provider/index.md).

```{parameter-glossary}
```
