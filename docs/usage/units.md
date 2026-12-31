---
file_format: mystnb
kernelspec:
  name: python3
---

# Units

## Overview

Every value comes back in one unit for its quantity, whichever provider it is from: temperatures in degrees Celsius,
precipitation in millimetres, speeds in metres per second. `glossary` gives each parameter's `unit_type` and `unit`.

To get another unit, name it per unit type in the `unit_targets` option of the request (`Options`):

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

options = Options(unit_targets={"temperature": "degree_fahrenheit"})
request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m"],
    options=options
)
stations = request.filter_by_station_id(station_id="1048")
values = stations.values().all()
df = values.df
df
```

A unit type that does not exist, or a unit the type does not have, is refused before anything is fetched. The error
names every such entry of `unit_targets`, not only the first, with the units of its type (or the unit types there are):
a `ValidationError` of `Options`, a 400 of the REST API, a usage error of the command.

## The unit types

| Unit type | The values come in | `unit_targets` also takes |
| --- | --- | --- |
| `angle` | `degree` (°) | `radian`, `gradian` |
| `mass_per_volume` | `gram_per_cubic_meter` (g/m³) | `milligram_per_liter`, `gram_per_liter`, `kilogram_per_cubic_meter` |
| `dimensionless` | `dimensionless` | nothing |
| `duration` | `hour` (h) | `second`, `minute` |
| `energy_per_area` | `megajoule_per_square_meter` (MJ/m²) | `joule_per_square_centimeter`, `joule_per_square_meter`, `kilojoule_per_square_meter` |
| `fraction` | `percent` (%) | `decimal`, `one_eighth` |
| `power_per_area` | `watt_per_square_meter` (W/m²) | `watt_per_square_centimeter`, `kilowatt_per_square_meter` |
| `length_day` | `centimeter_day` (cm·d) | nothing |
| `length_tiny` | `millimeter` (mm) | `centimeter`, `meter`, `kilometer`, `mile`, `nautical_mile` |
| `length_short` | `centimeter` (cm) | `millimeter`, `meter`, `kilometer`, `mile`, `nautical_mile` |
| `length_medium` | `meter` (m) | `millimeter`, `centimeter`, `kilometer`, `mile`, `nautical_mile` |
| `length_long` | `kilometer` (km) | `millimeter`, `centimeter`, `meter`, `mile`, `nautical_mile` |
| `precipitation` | `millimeter` (mm) | `liter_per_square_meter` |
| `precipitation_intensity` | `millimeter_per_hour` (mm/h) | `liter_per_square_meter_per_hour` |
| `pressure` | `hectopascal` (hPa) | `pascal`, `kilopascal` |
| `significant_weather` | `significant_weather` (sign \[0..95\]) | nothing |
| `speed` | `meter_per_second` (m/s) | `kilometer_per_hour`, `knots`, `beaufort` |
| `temperature` | `degree_celsius` (°C) | `degree_kelvin`, `degree_fahrenheit` |
| `temperature_difference` | `degree_kelvin` (K) | nothing |
| `time` | `second` (s) | `minute`, `hour` |
| `wind_scale` | `beaufort` (bft) | nothing |
| `degree_day` | `degree_celsius_day` (°Cd) | `degree_kelvin_day`, `degree_fahrenheit_day` |
| `degree_hour` | `degree_celsius_hour` (°Ch) | `degree_kelvin_hour`, `degree_fahrenheit_hour` |

A few units exist only so that a provider can declare what its source publishes and have the conversion happen. They
are none to report values in, so they are refused as a target: `inch` for `precipitation` and for the four lengths, and
`millimeter_per_second` for `precipitation_intensity` (what BUFR gives a precipitation rate as; converting to it would
round the value away).

<details>
<summary>

### Quantities that look alike and are not under one target

</summary>

- **A temperature difference** (the expected error of a forecast temperature, say) is not a temperature. A reading
  carries an offset (0 K is -273.15 °C), a difference does not: an error of 2 K is 2 K, and calling it -271.15 °C is
  wrong. Its unit type `temperature_difference` has the one unit `degree_kelvin` (`K`), so it is returned in kelvin,
  whatever the target of `temperature` is, and any other target is refused. `glossary` lists these parameters for
  `unit_type="temperature_difference"`.
- **How long something lasted** (sunshine, precipitation, a wet leaf) is a `duration`, returned in hours. The offset of
  solar time is a `time` and stays in seconds.
- **A sum of daily snow depths** is a depth times days, no length: its unit type `length_day` has the one unit
  `centimeter_day` (`cm·d`) and, like `temperature_difference`, no target moves it.
- **Lengths** come in four types: a film of water on a road is a `length_tiny` (`millimeter`); snow, ice and frozen
  ground are `length_short` (`centimeter`); cloud heights and visibility are `length_medium` (`meter`).

</details>

<details>
<summary>

### The unit of a parameter in `coverage`, and the unit the source publishes

</summary>

The `unit` that `coverage` (`discover()`) gives a parameter is the target of its unit type: the unit of its values for a
request that passes no options, as `glossary` lists it, with the environment's `WD_TS_UNIT_TARGETS` and
`WD_TS_CONVERT_UNITS` applied as `values` applies them. `coverage` takes no options, so it does not follow the
`unit_targets` of a request.

The unit the provider publishes the parameter in is `unit_source`, and what the values come in with
`convert_units=False`; it is there only where it differs from `unit` (absent: the same).

</details>
